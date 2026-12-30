"""导入 q1-content-v1 内容补全包到目标 SQLite（标准库 + sqlite3）。

用法::

    python tools/content_pack/import_content_pack.py --package <dir> --db <sqlite> [--dry-run]

行为要点：

- 先复用 :func:`content_pack.common.load_package` 做完整校验（含 ``--db`` 只读引用/冲突校验）；
  有任何错误直接退出 1，不触碰数据库。
- ``--dry-run``：只校验 + 计划计数（只读连接计算 imported/skipped/updated_questions），
  不迁移、不建库/文件、不写库。
- 真实导入：``connect(db)`` + ``apply_migrations(conn)``（复用 ``server/app/db``，不复制迁移逻辑）；
  用 ``PRAGMA table_info`` 核对 ``rubrics``（10 列）、``question_types``（19 列）、
  ``questions``（24 列）、``audit_logs``（11 列）与迁移完全一致，不一致 ``SCHEMA_MISMATCH``。
- 单个 ``BEGIN IMMEDIATE`` 事务内导入：
  * rubrics / question_types：按 ``id`` 查已有行，内容一致 → skip；不同 → ``CONFLICT_EXISTING_ROW``
    整体回滚；不存在 → INSERT（JSON 列 ``json.dumps(..., ensure_ascii=False, allow_nan=False)``，
    ``status`` 原样保留 ``draft``/``pending_review``，不触发审核流转）。
  * question_links：题须存在且 ``approved``（否则 ``TARGET_NOT_APPROVED``）；题已有不同
    ``rubric_id`` → ``CONFLICT_EXISTING_RUBRIC`` 回滚；已有相同 ``rubric_id`` 且 ``question_types``
    去重保序后一致 → skip（不改 version、不写审计）；否则 UPDATE ``questions`` 的 ``rubric``、
    ``question_types``、``version+1``、``updated_at``（UTC 毫秒），不改题干/选项/答案/解析/
    ``content_hash``/``status``，并 INSERT 一条 ``audit_logs``（``action="link_content"``、
    ``submitted_by="content-pack"``、``decision="not_applicable"``）。
  * 事务内断言被关联题的 ``content_hash``/``status`` 与导入前一致、关联与预期一致、审计已写；
    失败 ``IMPORT_FAILED`` 整体回滚。
- 只写 ``--db`` 指定的 SQLite，不写仓库文件、不写 files-dir、不写其他库。
- 输出一行 JSON：成功 ``{"ok": true, "dry_run": bool, "imported": {...}, "skipped": {...},
  "updated_questions": n}``；失败 ``{"ok": false, "errors": [{file, line, code, message}]}``，
  退出码 1。不输出 SQL、堆栈、内部路径或原文。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

if __package__:
    from .common import (
        AUDIT_COLUMNS,
        QUESTION_COLUMNS,
        QUESTION_TYPE_COLUMNS,
        QUESTION_TYPE_JSON_COLUMNS,
        RUBRIC_COLUMNS,
        RUBRIC_JSON_COLUMNS,
        LoadedPackage,
        dedupe_strings,
        load_package,
        make_error,
        parse_json_object,
        parse_json_string_array,
        rows_equal,
    )
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import (
        AUDIT_COLUMNS,
        QUESTION_COLUMNS,
        QUESTION_TYPE_COLUMNS,
        QUESTION_TYPE_JSON_COLUMNS,
        RUBRIC_COLUMNS,
        RUBRIC_JSON_COLUMNS,
        LoadedPackage,
        dedupe_strings,
        load_package,
        make_error,
        parse_json_object,
        parse_json_string_array,
        rows_equal,
    )

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / "server"

#: 报告 imported 的键顺序。
IMPORTED_KEYS: tuple[str, ...] = ("rubrics", "question_types", "question_links", "audit_logs")
#: 报告 skipped 的键顺序。
SKIPPED_KEYS: tuple[str, ...] = ("rubrics", "question_types", "question_links")

#: 允许写入/核对的表与完整列清单（顺序与迁移 SQL 一致；SQL 中的表名/列名只来自这些常量）。
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "rubrics": RUBRIC_COLUMNS,
    "question_types": QUESTION_TYPE_COLUMNS,
    "questions": QUESTION_COLUMNS,
    "audit_logs": AUDIT_COLUMNS,
}

#: 以 TEXT 存 JSON、写入前需 json.dumps 的列。
JSON_COLUMNS: dict[str, frozenset[str]] = {
    "rubrics": RUBRIC_JSON_COLUMNS,
    "question_types": QUESTION_TYPE_JSON_COLUMNS,
}

_AUDIT_INSERT_SQL = (
    f"INSERT INTO audit_logs ({', '.join(AUDIT_COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in AUDIT_COLUMNS)})"
)
_QUESTION_SNAPSHOT_SQL = (
    "SELECT id, status, rubric, question_types, version, content_hash FROM questions WHERE id = ?"
)
_QUESTION_VERIFY_SQL = (
    "SELECT content_hash, status, version, rubric, question_types FROM questions WHERE id = ?"
)
_QUESTION_UPDATE_SQL = (
    "UPDATE questions SET rubric = ?, question_types = ?, version = ?, updated_at = ? "
    "WHERE id = ? AND status = 'approved'"
)


class ImportFailure(Exception):
    """导入失败（带稳定错误码与安全说明，不含用户原文、SQL 或内部路径）。"""

    def __init__(self, code: str, message: str, *, file: str = "", line: int = 0) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.file = file
        self.line = line

    def as_error(self) -> dict[str, object]:
        return make_error(self.file, self.line, self.code, self.message)


@dataclass
class ImportStats:
    """导入统计：每类实体 imported / skipped 计数与更新题数。"""

    imported: dict[str, int] = field(default_factory=lambda: {key: 0 for key in IMPORTED_KEYS})
    skipped: dict[str, int] = field(default_factory=lambda: {key: 0 for key in SKIPPED_KEYS})
    updated_questions: int = 0


def now_utc_ms() -> str:
    """当前 UTC 时间，ISO 8601 毫秒精度（与示例包时间格式一致）。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _load_server_db() -> tuple[Any, Any, type[Exception]]:
    """把仓库 ``server/`` 加入 sys.path 后导入 app.db 的 connect / apply_migrations。"""
    server_dir = str(SERVER_DIR)
    if server_dir not in sys.path:
        sys.path.insert(0, server_dir)
    from app.db import apply_migrations, connect
    from app.db.migrations import MigrationError

    return connect, apply_migrations, MigrationError


def verify_schema(conn: sqlite3.Connection) -> None:
    """逐表核对实际列清单与迁移一致；不一致或表缺失抛 ``SCHEMA_MISMATCH``。"""
    for table, expected in TABLE_COLUMNS.items():
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        columns = tuple(str(row["name"]) for row in rows)
        if not columns:
            raise ImportFailure(
                "SCHEMA_MISMATCH", f"table '{table}' is missing from the database schema"
            )
        if columns != expected:
            missing = [name for name in expected if name not in columns]
            extra = [name for name in columns if name not in expected]
            details: list[str] = []
            if missing:
                details.append("missing columns: " + ", ".join(missing))
            if extra:
                details.append("unexpected columns: " + ", ".join(extra))
            if not details:
                details.append("column order differs")
            raise ImportFailure(
                "SCHEMA_MISMATCH",
                f"table '{table}' columns do not match the expected schema ({'; '.join(details)})",
            )


def _insert_or_skip(
    conn: sqlite3.Connection,
    table: str,
    row: dict[str, Any],
    stats: ImportStats,
    *,
    file: str,
    line: int,
) -> None:
    """按 id 幂等写入一行：已存在且内容一致 → skip；不同 → 冲突；否则 INSERT。"""
    if table not in TABLE_COLUMNS or table not in JSON_COLUMNS:
        raise ImportFailure("IMPORT_FAILED", "table is not in the import whitelist")
    columns = TABLE_COLUMNS[table]
    json_columns = JSON_COLUMNS[table]
    values: list[Any] = []
    for column in columns:
        value = row[column]
        if column in json_columns:
            value = json.dumps(value, ensure_ascii=False, allow_nan=False)
        values.append(value)
    existing = conn.execute(
        f"SELECT {', '.join(columns)} FROM {table} WHERE id = ?", (row["id"],)
    ).fetchone()
    if existing is not None:
        same, column = rows_equal(dict(existing), row, columns, json_columns)
        if same:
            stats.skipped[table] += 1
            return
        raise ImportFailure(
            "CONFLICT_EXISTING_ROW",
            f"table '{table}': existing row with the same id has different content "
            f"(column '{column}')",
            file=file,
            line=line,
        )
    if table == "rubrics":
        other = conn.execute(
            "SELECT id FROM rubrics WHERE question_id = ? AND version = ? AND id <> ?",
            (row["question_id"], row["version"], row["id"]),
        ).fetchone()
        if other is not None:
            raise ImportFailure(
                "CONFLICT_EXISTING_ROW",
                "table 'rubrics': a row with the same (question_id, version) already exists",
                file=file,
                line=line,
            )
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
        tuple(values),
    )
    stats.imported[table] += 1


def _import_in_transaction(
    conn: sqlite3.Connection, loaded: LoadedPackage, stats: ImportStats
) -> None:
    """在调用方已开启的 BEGIN IMMEDIATE 事务内完成全部写入与导入后断言。"""
    rubrics = loaded.records["rubrics"]
    rubric_files = loaded.files["rubrics"]
    rubric_lines = loaded.lines["rubrics"]
    types = loaded.records["question_types"]
    type_files = loaded.files["question_types"]
    type_lines = loaded.lines["question_types"]
    links = loaded.records["question_links"]
    link_files = loaded.files["question_links"]
    link_lines = loaded.lines["question_links"]
    rubrics_by_id = {row["id"]: row for row in rubrics}

    # 1) 任何写入前：读取被关联题的基线快照并预检（存在、approved、已有 rubric_id 冲突）。
    snapshots: dict[str, dict[str, Any]] = {}
    for index, link in enumerate(links):
        qid = link["question_id"]
        if qid in snapshots:
            continue
        row = conn.execute(_QUESTION_SNAPSHOT_SQL, (qid,)).fetchone()
        if row is None:
            raise ImportFailure(
                "TARGET_NOT_APPROVED",
                "question_links: question does not exist or is not approved",
                file=link_files[index],
                line=link_lines[index],
            )
        if row["status"] != "approved":
            raise ImportFailure(
                "TARGET_NOT_APPROVED",
                "question_links: question is not approved",
                file=link_files[index],
                line=link_lines[index],
            )
        snapshots[qid] = {
            "content_hash": str(row["content_hash"]),
            "status": str(row["status"]),
            "version": int(row["version"]),
            "rubric": parse_json_object(row["rubric"]),
            "question_types": parse_json_string_array(row["question_types"]),
        }
    for index, link in enumerate(links):
        snapshot = snapshots[link["question_id"]]
        existing_rid = snapshot["rubric"].get("rubric_id")
        if isinstance(existing_rid, str) and existing_rid and existing_rid != link["rubric_id"]:
            raise ImportFailure(
                "CONFLICT_EXISTING_RUBRIC",
                "question_links: question already has a different rubric_id",
                file=link_files[index],
                line=link_lines[index],
            )

    # 2) rubrics / question_types：按 id 幂等插入。
    for index, row in enumerate(rubrics):
        _insert_or_skip(
            conn, "rubrics", row, stats, file=rubric_files[index], line=rubric_lines[index]
        )
    for index, row in enumerate(types):
        _insert_or_skip(
            conn,
            "question_types",
            row,
            stats,
            file=type_files[index],
            line=type_lines[index],
        )

    # 3) question_links：更新题目关联并写 link_content 审计。
    expected_updates: dict[str, dict[str, Any]] = {}
    for index, link in enumerate(links):
        qid = link["question_id"]
        snapshot = snapshots[qid]
        rubric = rubrics_by_id[link["rubric_id"]]
        new_types = dedupe_strings(link["question_types"])
        existing_rid = snapshot["rubric"].get("rubric_id")
        if existing_rid == link["rubric_id"] and (
            dedupe_strings(snapshot["question_types"]) == new_types
        ):
            stats.skipped["question_links"] += 1
            continue
        now = now_utc_ms()
        new_version = snapshot["version"] + 1
        rubric_payload = {
            "rubric_id": rubric["id"],
            "total_points": rubric["total_points"],
            "scoring_points": rubric["scoring_points"],
        }
        rubric_json = json.dumps(rubric_payload, ensure_ascii=False, allow_nan=False)
        types_json = json.dumps(new_types, ensure_ascii=False, allow_nan=False)
        cursor = conn.execute(
            _QUESTION_UPDATE_SQL, (rubric_json, types_json, new_version, now, qid)
        )
        if cursor.rowcount != 1:
            raise ImportFailure(
                "IMPORT_FAILED",
                "question update did not affect exactly one approved row",
                file=link_files[index],
                line=link_lines[index],
            )
        details = {"rubric_id": rubric["id"], "question_types": new_types}
        conn.execute(
            _AUDIT_INSERT_SQL,
            (
                "aud-" + uuid.uuid4().hex,
                "question",
                qid,
                "link_content",
                "content-pack",
                None,
                "not_applicable",
                None,
                json.dumps(details, ensure_ascii=False, allow_nan=False),
                new_version,
                now,
            ),
        )
        stats.imported["question_links"] += 1
        stats.imported["audit_logs"] += 1
        stats.updated_questions += 1
        expected_updates[qid] = {
            "version": new_version,
            "rubric": rubric_payload,
            "question_types": new_types,
        }

    # 4) 事务内断言：受保护字段未变、关联与预期一致、本次审计已写；失败整体回滚。
    for qid, snapshot in snapshots.items():
        row = conn.execute(_QUESTION_VERIFY_SQL, (qid,)).fetchone()
        if (
            row is None
            or str(row["content_hash"]) != snapshot["content_hash"]
            or str(row["status"]) != snapshot["status"]
        ):
            raise ImportFailure(
                "IMPORT_FAILED",
                "post-import verification failed: protected question fields changed",
            )
        expected = expected_updates.get(qid)
        if expected is None:
            version_ok = int(row["version"]) == snapshot["version"]
            rubric_ok = parse_json_object(row["rubric"]) == snapshot["rubric"]
            types_ok = parse_json_string_array(row["question_types"]) == snapshot["question_types"]
        else:
            version_ok = int(row["version"]) == expected["version"]
            rubric_ok = parse_json_object(row["rubric"]) == expected["rubric"]
            types_ok = parse_json_string_array(row["question_types"]) == expected["question_types"]
        if not (version_ok and rubric_ok and types_ok):
            raise ImportFailure(
                "IMPORT_FAILED",
                "post-import verification failed: question linkage does not match the "
                "expected state",
            )
    for qid, expected in expected_updates.items():
        audit = conn.execute(
            "SELECT COUNT(*) AS total FROM audit_logs WHERE target_type = 'question' "
            "AND target_id = ? AND action = 'link_content' AND target_version = ?",
            (qid, expected["version"]),
        ).fetchone()
        if audit is None or int(audit["total"]) < 1:
            raise ImportFailure(
                "IMPORT_FAILED", "post-import verification failed: link_content audit is missing"
            )


def run_import(loaded: LoadedPackage, db_path: str | Path) -> ImportStats:
    """连接数据库、应用迁移并在单事务内导入；任何失败回滚并抛 :class:`ImportFailure`。"""
    if not loaded.ok or not loaded.db_checked:
        raise ImportFailure("IMPORT_FAILED", "package has not passed validation")
    connect, apply_migrations, migration_error = _load_server_db()
    stats = ImportStats()
    conn: sqlite3.Connection | None = None
    try:
        conn = connect(db_path)
        apply_migrations(conn)
    except migration_error as exc:
        if conn is not None:
            conn.close()
        raise ImportFailure("IMPORT_FAILED", "database migration failed") from exc
    except (sqlite3.Error, OSError) as exc:
        if conn is not None:
            conn.close()
        raise ImportFailure("IMPORT_FAILED", "cannot open or migrate the database") from exc
    try:
        verify_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            _import_in_transaction(conn, loaded, stats)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            raise
    except ImportFailure:
        raise
    except sqlite3.Error as exc:
        raise ImportFailure(
            "IMPORT_FAILED", "database error while importing; transaction rolled back"
        ) from exc
    except OSError as exc:
        raise ImportFailure(
            "IMPORT_FAILED", "file system error while importing; transaction rolled back"
        ) from exc
    except Exception as exc:  # noqa: BLE001 - 兜底：任何内部错误都转为稳定错误码并已回滚
        raise ImportFailure("IMPORT_FAILED", "import failed; transaction rolled back") from exc
    finally:
        conn.close()
    return stats


def build_plan(loaded: LoadedPackage) -> dict[str, Any]:
    """基于校验阶段取得的只读数据库快照计算导入计划（dry-run 用，不写库）。"""
    state = loaded.db_state
    if state is None:
        raise ImportFailure("DATABASE_ERROR", "database state is unavailable")
    imported = {key: 0 for key in IMPORTED_KEYS}
    skipped = {key: 0 for key in SKIPPED_KEYS}
    updated = 0
    for row in loaded.records["rubrics"]:
        if row["id"] in state.rubrics:
            skipped["rubrics"] += 1
        else:
            imported["rubrics"] += 1
    for row in loaded.records["question_types"]:
        if row["id"] in state.question_types:
            skipped["question_types"] += 1
        else:
            imported["question_types"] += 1
    for link in loaded.records["question_links"]:
        question = state.questions.get(link["question_id"])
        if question is None or question["status"] != "approved":
            raise ImportFailure(
                "TARGET_NOT_APPROVED", "question_links: question does not exist or is not approved"
            )
        new_types = dedupe_strings(link["question_types"])
        existing_rid = question["rubric"].get("rubric_id")
        if existing_rid == link["rubric_id"] and (
            dedupe_strings(question["question_types"]) == new_types
        ):
            skipped["question_links"] += 1
        else:
            imported["question_links"] += 1
            imported["audit_logs"] += 1
            updated += 1
    return {
        "ok": True,
        "dry_run": True,
        "imported": imported,
        "skipped": skipped,
        "updated_questions": updated,
    }


def _success_report(stats: ImportStats, *, dry_run: bool) -> dict[str, object]:
    return {
        "ok": True,
        "dry_run": dry_run,
        "imported": {key: int(stats.imported[key]) for key in IMPORTED_KEYS},
        "skipped": {key: int(stats.skipped[key]) for key in SKIPPED_KEYS},
        "updated_questions": int(stats.updated_questions),
    }


def _failure_report(error: dict[str, object]) -> dict[str, object]:
    return {"ok": False, "errors": [error]}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_content_pack.py",
        description="先校验再把 q1-content-v1 内容补全包幂等导入目标 SQLite（单事务）。",
    )
    parser.add_argument("--package", required=True, help="内容补全包目录（含 manifest.json）")
    parser.add_argument("--db", required=True, help="目标 SQLite 数据库路径（须已存在）")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只校验并输出计划计数，不迁移、不建库、不写库、不写文件",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        loaded = load_package(args.package, db_path=args.db)
    except Exception:  # noqa: BLE001 - 兜底：不向调用方泄漏堆栈、SQL 或路径
        print(
            json.dumps(
                _failure_report(make_error("", 0, "IMPORT_FAILED", "import failed")),
                ensure_ascii=False,
            )
        )
        return 1
    if not loaded.ok:
        print(json.dumps({"ok": False, "errors": list(loaded.errors)}, ensure_ascii=False))
        return 1
    if args.dry_run:
        try:
            plan = build_plan(loaded)
        except ImportFailure as exc:
            print(json.dumps(_failure_report(exc.as_error()), ensure_ascii=False))
            return 1
        except Exception:  # noqa: BLE001 - 兜底：不泄漏堆栈、SQL 或路径
            print(
                json.dumps(
                    _failure_report(make_error("", 0, "IMPORT_FAILED", "dry-run planning failed")),
                    ensure_ascii=False,
                )
            )
            return 1
        print(json.dumps(plan, ensure_ascii=False))
        return 0
    try:
        stats = run_import(loaded, args.db)
    except ImportFailure as exc:
        print(json.dumps(_failure_report(exc.as_error()), ensure_ascii=False))
        return 1
    except Exception:  # noqa: BLE001 - 兜底：不向调用方泄漏堆栈、SQL 或路径
        print(
            json.dumps(
                _failure_report(make_error("", 0, "IMPORT_FAILED", "import failed")),
                ensure_ascii=False,
            )
        )
        return 1
    print(json.dumps(_success_report(stats, dry_run=False), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
