"""通用导入器：把校验通过的 Q1 导入包写入 SQLite 与内容寻址资产目录（纯标准库 + sqlite3）。

用法::

    python tools/import_template/import_entities.py --package <包目录> --db <sqlite>
        --files-dir <资产目录> [--dry-run] [--rehash]
    python tools/import_template/import_entities.py --entities-dir <dir> --root <dir>
        --db <sqlite> --files-dir <资产目录> [--dry-run] [--rehash]

行为要点：

- 先复用 :mod:`validate_import_package` 做完整校验；有任何错误直接退出 1，不触碰数据库与文件。
- 通过后把仓库 ``server/`` 加入 ``sys.path``，调用 ``app.db.connect`` 与 ``app.db.apply_migrations``
  （不复制迁移逻辑）；随后校验表列与预期清单一致。
- 单个 ``BEGIN IMMEDIATE`` 事务内按 ``assets → figures → sources → knowledge_nodes（按 parent_id
  拓扑排序）→ knowledge_edges → questions → audit_logs`` 顺序导入；全部 SQL 参数化，表名与列名
  只来自本模块的白名单常量（列清单以 ``PRAGMA table_info`` 实际结果为准并逐表核对）。
- 幂等：同 id 且内容相同 → 计入 skipped；同 id 但内容不同 → 报冲突、整体回滚、退出 1。
  资产按图像字节 SHA-256 内容寻址落盘 ``<files-dir>/sha256/<前2位>/<sha256>``，同一内容复用
  同一 assets 行（``ast_<uuid4 hex>``、``kind='crop'``）；重复导入不重复写文件。
- ``--dry-run`` 只做校验，不连接数据库、不写库、不写文件。
- ``--rehash``（默认关闭，兼容旧口径的显式开关）：开启后不再因旧口径 ``content_hash`` 与现行
  口径重算值不同而报 ``CONTENT_HASH_MISMATCH``；在写入任何行之前，对每道题调用
  ``app.repositories.questions.compute_content_hash(row)`` 重算并覆盖 ``content_hash``
  （不改其他字段）。重算后包内重复、或与库中其他题目（不同 id）重复 → 报
  ``DUPLICATE_CONTENT_HASH``，整体回滚、退出 1。默认（不带 ``--rehash``）严格校验，
  旧口径哈希仍报 ``CONTENT_HASH_MISMATCH``。
- 输出一行 JSON：成功 ``{"ok": true, "dry_run": false, "imported": {...}, "skipped": {...},
  "assets_written": n, "rehashed": n}``；
  失败 ``{"ok": false, "errors": [{file, line, code, message}]}``。
  错误信息只含表名/列名/文件/行号/错误码，不含题目原文、答案或图片内容。
  ``rehashed`` 关闭时为 0；真实运行计本次新建写入且 ``content_hash`` 被重算改写的题目数
  （已存在同 id 被跳过的不计，故重复导入为 0）；``--dry-run`` 不写库，计按现行口径重算后
  哈希发生变化的包内题目行数（即首次导入将改写的计划数）。
"""

from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import os
import sqlite3
import struct
import sys
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

if __package__:
    from .validate_import_package import (
        LoadedPackage,
        load_entities_dir,
        load_package,
    )
else:
    from validate_import_package import (
        LoadedPackage,
        load_entities_dir,
        load_package,
    )

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / "server"

#: 允许写入的表与每张表的完整列清单（顺序与迁移 SQL 一致；只允许这些表名）。
#: 运行时还会用 ``PRAGMA table_info`` 逐表核对，列清单不一致直接拒绝导入。
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "assets": (
        "id",
        "sha256",
        "media_type",
        "size_bytes",
        "kind",
        "width",
        "height",
        "original_filename",
        "created_at",
    ),
    "figures": (
        "id",
        "asset_id",
        "book_id",
        "pdf_page",
        "printed_page",
        "label",
        "caption",
        "kind",
        "description_md",
        "drawing_spec",
        "image_type",
        "image_bytes",
        "image_px",
        "original_bbox_px",
        "question_refs",
        "source_refs",
        "status",
        "created_at",
    ),
    "sources": (
        "id",
        "level",
        "source_type",
        "name",
        "version",
        "locator",
        "url",
        "retrieved_at",
        "entered_by",
        "reviewed_by",
        "status",
        "verification_records",
        "license_note",
        "usage_scope",
        "ai_info",
        "created_at",
        "updated_at",
    ),
    "knowledge_nodes": (
        "id",
        "name",
        "aliases",
        "subject",
        "stage",
        "module",
        "volume",
        "node_type",
        "parent_id",
        "curriculum_basis",
        "textbook_mapping",
        "supplementary_mapping",
        "key_point",
        "difficult_point",
        "literacy_tags",
        "exam_frequency",
        "difficulty",
        "description",
        "teaching_path",
        "teaching_path_note",
        "status",
        "version",
        "sources",
        "created_at",
        "updated_at",
    ),
    "knowledge_edges": (
        "id",
        "from_node_id",
        "to_node_id",
        "relation_type",
        "description",
        "version",
        "sources",
        "created_at",
        "updated_at",
    ),
    "questions": (
        "id",
        "subject",
        "question_form",
        "stem",
        "options",
        "answer",
        "analysis",
        "rubric",
        "knowledge_points",
        "question_types",
        "thinking_methods",
        "literacies",
        "difficulty",
        "sources",
        "variation",
        "ai_info",
        "status",
        "ownership",
        "owner_account_id",
        "content_hash",
        "original_image_refs",
        "version",
        "created_at",
        "updated_at",
    ),
    "audit_logs": (
        "id",
        "target_type",
        "target_id",
        "action",
        "submitted_by",
        "reviewed_by",
        "decision",
        "comment",
        "details",
        "target_version",
        "created_at",
    ),
}

#: 统计输出中的表顺序（即导入顺序）。
IMPORT_TABLES: tuple[str, ...] = (
    "assets",
    "figures",
    "sources",
    "knowledge_nodes",
    "knowledge_edges",
    "questions",
    "audit_logs",
)

#: 以 TEXT 存 JSON、写入前需 json.dumps 的列（None 仅对可空列合法）。
JSON_COLUMNS: dict[str, frozenset[str]] = {
    "assets": frozenset(),
    "figures": frozenset({"drawing_spec", "original_bbox_px", "question_refs", "source_refs"}),
    "sources": frozenset({"locator", "verification_records", "ai_info"}),
    "knowledge_nodes": frozenset(
        {
            "aliases",
            "curriculum_basis",
            "textbook_mapping",
            "supplementary_mapping",
            "literacy_tags",
            "description",
            "sources",
        }
    ),
    "knowledge_edges": frozenset({"sources"}),
    "questions": frozenset(
        {
            "stem",
            "options",
            "analysis",
            "rubric",
            "knowledge_points",
            "question_types",
            "thinking_methods",
            "literacies",
            "sources",
            "variation",
            "ai_info",
            "original_image_refs",
        }
    ),
    "audit_logs": frozenset({"details"}),
}

#: SQLite 中存 0/1 的布尔列。
BOOLEAN_COLUMNS: dict[str, frozenset[str]] = {
    "knowledge_nodes": frozenset({"key_point", "difficult_point"}),
}

#: figures.jsonl 缺省键的默认值（与 SQL DEFAULT 对齐；其余缺省为 None）。
FIGURE_DEFAULTS: dict[str, Any] = {"question_refs": [], "source_refs": []}

#: 导入器生成、不参与“同 id 内容比较”的列。
GENERATED_COLUMNS: dict[str, frozenset[str]] = {"figures": frozenset({"created_at"})}


class ImportFailure(Exception):
    """导入失败（带稳定错误码与安全说明，不含用户原文或 SQL 细节）。"""

    def __init__(self, code: str, message: str, *, file: str = "", line: int = 0) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.file = file
        self.line = line

    def as_error(self) -> dict[str, object]:
        return {"file": self.file, "line": self.line, "code": self.code, "message": self.message}


@dataclass
class ImportStats:
    """导入统计：每张表的 imported / skipped 计数与实际写入的资产文件数。"""

    imported: dict[str, int] = field(default_factory=lambda: {table: 0 for table in IMPORT_TABLES})
    skipped: dict[str, int] = field(default_factory=lambda: {table: 0 for table in IMPORT_TABLES})
    assets_written: int = 0
    rehashed: int = 0


def now_utc_iso() -> str:
    """当前 UTC 时间，ISO 8601 毫秒精度（与 ``app.repositories.questions.now_utc_iso`` 同口径）。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _png_dimensions(data: bytes) -> tuple[int, int] | None:
    """从 PNG 的 IHDR 读取宽高；非 PNG 或结构异常返回 None。"""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        if width > 0 and height > 0:
            return int(width), int(height)
    return None


def _to_db_value(table: str, column: str, value: Any) -> Any:
    """把包内 Python 值转换成 sqlite3 可绑定的值（JSON 列序列化、布尔转 0/1）。"""
    if column in JSON_COLUMNS[table]:
        if value is None:
            return None
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    if column in BOOLEAN_COLUMNS.get(table, frozenset()):
        return 1 if value else 0
    return value


def _load_server_db() -> tuple[Any, Any, type[Exception]]:
    """把仓库 ``server/`` 加入 sys.path 后导入 app.db 的 connect / apply_migrations。"""
    server_dir = str(SERVER_DIR)
    if server_dir not in sys.path:
        sys.path.insert(0, server_dir)
    from app.db import apply_migrations, connect
    from app.db.migrations import MigrationError

    return connect, apply_migrations, MigrationError


def _load_content_hash() -> Any:
    """把仓库 ``server/`` 加入 sys.path 后导入现行口径的 ``compute_content_hash``。"""
    server_dir = str(SERVER_DIR)
    if server_dir not in sys.path:
        sys.path.insert(0, server_dir)
    try:
        from app.repositories.questions import compute_content_hash
    except Exception as exc:  # noqa: BLE001 - 依赖不可用时给稳定错误码，不泄漏堆栈
        raise ImportFailure(
            "REHASH_UNAVAILABLE", "cannot load the server content hash function"
        ) from exc
    return compute_content_hash


def _read_actual_columns(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    """从 PRAGMA table_info 读取实际列清单（表名只来自白名单常量）。"""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return tuple(str(row["name"]) for row in rows)


def verify_schema(conn: sqlite3.Connection) -> dict[str, tuple[str, ...]]:
    """逐表核对实际列清单与预期完全一致；返回实际列清单（后续 INSERT 以它为准）。"""
    actual: dict[str, tuple[str, ...]] = {}
    for table, expected in TABLE_COLUMNS.items():
        columns = _read_actual_columns(conn, table)
        if not columns:
            raise ImportFailure(
                "SCHEMA_MISMATCH", f"table '{table}' is missing from the database schema"
            )
        if columns != expected:
            missing = [name for name in expected if name not in columns]
            extra = [name for name in columns if name not in expected]
            detail_parts: list[str] = []
            if missing:
                detail_parts.append("missing columns: " + ", ".join(missing))
            if extra:
                detail_parts.append("unexpected columns: " + ", ".join(extra))
            if not detail_parts:
                detail_parts.append("column order differs")
            raise ImportFailure(
                "SCHEMA_MISMATCH",
                f"table '{table}' columns do not match the expected schema ("
                + "; ".join(detail_parts)
                + ")",
            )
        actual[table] = columns
    return actual


def _put_blob(files_dir: Path, sha256: str, data: bytes, created_blobs: list[Path]) -> bool:
    """内容寻址落盘；返回是否本次新写入/替换了文件（已存在且哈希一致则复用）。"""
    target = files_dir / "sha256" / sha256[:2] / sha256
    if target.is_file():
        try:
            existing = target.read_bytes()
        except OSError:
            existing = b""
        if len(existing) == len(data) and hashlib.sha256(existing).hexdigest() == sha256:
            return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_name(f".{sha256}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temp_path, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target)
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
    created_blobs.append(target)
    return True


def _cleanup_blobs(created_blobs: list[Path]) -> None:
    """回滚时删除本次新写入的资产文件（已存在的文件不在此列）。"""
    for path in created_blobs:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _rows_equal(
    table: str,
    existing: sqlite3.Row,
    db_values: tuple[Any, ...],
    columns: tuple[str, ...],
    generated: frozenset[str],
) -> tuple[bool, str]:
    """比较已存在行与待写入值（JSON 列按语义比较）；返回 (是否一致, 首个不同列名)。"""
    json_columns = JSON_COLUMNS[table]
    for column, new_value in zip(columns, db_values, strict=True):
        if column in generated:
            continue
        old_value = existing[column]
        if column in json_columns:
            if old_value is None or new_value is None:
                if old_value is not new_value:
                    return False, column
                continue
            try:
                old_parsed = json.loads(old_value)
                new_parsed = json.loads(new_value)
            except (TypeError, ValueError):
                return False, column
            if old_parsed != new_parsed:
                return False, column
        elif old_value != new_value:
            return False, column
    return True, ""


def _insert_or_skip(
    conn: sqlite3.Connection,
    table: str,
    values: dict[str, Any],
    columns: tuple[str, ...],
    stats: ImportStats,
) -> bool:
    """按 id 幂等写入一行：已存在且内容一致 → skipped；内容不同 → 冲突；否则 INSERT。"""
    if table not in TABLE_COLUMNS:
        raise ImportFailure("UNKNOWN_TABLE", "table is not in the import whitelist")
    db_values = tuple(_to_db_value(table, column, values.get(column)) for column in columns)
    column_list = ", ".join(columns)
    placeholders = ", ".join("?" for _ in columns)
    existing = conn.execute(
        f"SELECT {column_list} FROM {table} WHERE id = ?", (values["id"],)
    ).fetchone()
    if existing is not None:
        same, column = _rows_equal(
            table, existing, db_values, columns, GENERATED_COLUMNS.get(table, frozenset())
        )
        if same:
            stats.skipped[table] += 1
            return False
        raise ImportFailure(
            "CONFLICT_EXISTING_ROW",
            f"table '{table}': existing row with the same id has different content "
            f"(column '{column}')",
        )
    conn.execute(f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})", db_values)
    stats.imported[table] += 1
    return True


def _topological_nodes(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 parent_id 拓扑排序（父先于子）；同层保持文件原顺序；有环报错。"""
    index_of: dict[str, int] = {}
    by_id: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(records):
        node_id = row["id"]
        if node_id in by_id:
            raise ImportFailure(
                "DUPLICATE_ID", "table 'knowledge_nodes': duplicate id in import data"
            )
        index_of[node_id] = index
        by_id[node_id] = row
    indegree: dict[str, int] = {node_id: 0 for node_id in by_id}
    children: dict[str, list[str]] = {node_id: [] for node_id in by_id}
    for node_id, row in by_id.items():
        parent_id = row.get("parent_id")
        if isinstance(parent_id, str) and parent_id in by_id:
            if parent_id == node_id:
                raise ImportFailure(
                    "PARENT_CYCLE", "table 'knowledge_nodes': parent_id forms a cycle"
                )
            indegree[node_id] += 1
            children[parent_id].append(node_id)
    heap: list[tuple[int, str]] = [
        (index_of[node_id], node_id) for node_id, degree in indegree.items() if degree == 0
    ]
    heapq.heapify(heap)
    ordered: list[dict[str, Any]] = []
    while heap:
        _, node_id = heapq.heappop(heap)
        ordered.append(by_id[node_id])
        for child_id in children[node_id]:
            indegree[child_id] -= 1
            if indegree[child_id] == 0:
                heapq.heappush(heap, (index_of[child_id], child_id))
    if len(ordered) != len(records):
        raise ImportFailure("PARENT_CYCLE", "table 'knowledge_nodes': parent_id forms a cycle")
    return ordered


def _import_assets(
    conn: sqlite3.Connection,
    loaded: LoadedPackage,
    files_dir: Path,
    stats: ImportStats,
    created_blobs: list[Path],
    now: str,
) -> dict[str, str]:
    """处理 figures 图像：按 SHA-256 复用/新建 assets 行并落盘；返回 sha256 → asset_id。"""
    asset_by_sha: dict[str, str] = {}
    for row in loaded.records["figures"]:
        figure_id = row["id"]
        info = loaded.figure_files.get(figure_id)
        if info is None:
            raise ImportFailure(
                "FIGURE_FILE_MISSING", "figures: image file was not resolved during validation"
            )
        sha256 = str(info["sha256"])
        if sha256 in asset_by_sha:
            continue
        size_bytes = int(info["size_bytes"])
        try:
            data = Path(info["path"]).read_bytes()
        except OSError as exc:
            raise ImportFailure(
                "FIGURE_FILE_MISSING", "figures: image file is not readable"
            ) from exc
        if len(data) != size_bytes or hashlib.sha256(data).hexdigest() != sha256:
            raise ImportFailure(
                "FIGURE_FILE_CHANGED", "figures: image file changed after validation"
            )
        existing = conn.execute("SELECT * FROM assets WHERE sha256 = ?", (sha256,)).fetchone()
        if existing is not None:
            if int(existing["size_bytes"]) != size_bytes:
                raise ImportFailure(
                    "CONFLICT_EXISTING_ROW",
                    "table 'assets': existing row with the same sha256 has different size_bytes",
                )
            asset_id = str(existing["id"])
            if _put_blob(files_dir, sha256, data, created_blobs):
                stats.assets_written += 1
            stats.skipped["assets"] += 1
            asset_by_sha[sha256] = asset_id
            continue
        if _put_blob(files_dir, sha256, data, created_blobs):
            stats.assets_written += 1
        dimensions = _png_dimensions(data)
        asset_id = f"ast_{uuid.uuid4().hex}"
        values: dict[str, Any] = {
            "id": asset_id,
            "sha256": sha256,
            "media_type": info["media_type"],
            "size_bytes": size_bytes,
            "kind": "crop",
            "width": dimensions[0] if dimensions is not None else None,
            "height": dimensions[1] if dimensions is not None else None,
            "original_filename": PurePosixPath(str(info["rel"])).name[:200],
            "created_at": now,
        }
        columns = TABLE_COLUMNS["assets"]
        conn.execute(
            f"INSERT INTO assets ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
            tuple(_to_db_value("assets", column, values.get(column)) for column in columns),
        )
        stats.imported["assets"] += 1
        asset_by_sha[sha256] = asset_id
    return asset_by_sha


def _import_figures(
    conn: sqlite3.Connection,
    loaded: LoadedPackage,
    asset_by_sha: dict[str, str],
    stats: ImportStats,
    columns: tuple[str, ...],
    now: str,
) -> None:
    for row in loaded.records["figures"]:
        info = loaded.figure_files[row["id"]]
        asset_id = asset_by_sha[str(info["sha256"])]
        values: dict[str, Any] = {}
        for column in columns:
            if column == "asset_id":
                values[column] = asset_id
            elif column == "created_at":
                values[column] = now
            else:
                default = FIGURE_DEFAULTS.get(column)
                values[column] = row[column] if column in row else default
        _insert_or_skip(conn, "figures", values, columns, stats)


def _import_records(
    conn: sqlite3.Connection,
    table: str,
    records: list[dict[str, Any]],
    stats: ImportStats,
    actual_columns: dict[str, tuple[str, ...]],
) -> None:
    columns = actual_columns[table]
    for row in records:
        values = {column: row.get(column) for column in columns}
        _insert_or_skip(conn, table, values, columns, stats)


def prepare_questions(
    loaded: LoadedPackage, *, rehash: bool
) -> tuple[list[dict[str, Any]], list[bool]]:
    """返回待写入的题目行与“content_hash 被重算改写”标志（与行等长）。

    ``rehash=False`` 时原样返回（浅拷贝列表，不重算）。``rehash=True`` 时对每道题调用现行
    口径 ``app.repositories.questions.compute_content_hash(row)`` 重算并覆盖 ``content_hash``
    （不修改其他字段），并在任何写入前检查包内重算后是否出现重复 ``content_hash``
    （重复 → ``DUPLICATE_CONTENT_HASH``）。与库中其他题目（不同 id）的重复在写库阶段检查。
    """
    records = loaded.records["questions"]
    if not rehash:
        return list(records), [False] * len(records)
    compute = _load_content_hash()
    labels = loaded.files["questions"]
    lines = loaded.lines["questions"]
    prepared: list[dict[str, Any]] = []
    changed: list[bool] = []
    seen: dict[str, str] = {}
    for index, row in enumerate(records):
        new_hash = str(compute(row))
        final_row = dict(row)
        final_row["content_hash"] = new_hash
        prepared.append(final_row)
        changed.append(new_hash != row.get("content_hash"))
        first_id = seen.get(new_hash)
        if first_id is not None and first_id != str(final_row.get("id", "")):
            raise ImportFailure(
                "DUPLICATE_CONTENT_HASH",
                "table 'questions': recomputed content_hash duplicates another question "
                "in the package",
                file=labels[index],
                line=lines[index],
            )
        seen.setdefault(new_hash, str(final_row.get("id", "")))
    return prepared, changed


def _import_questions(
    conn: sqlite3.Connection,
    loaded: LoadedPackage,
    rows: list[dict[str, Any]],
    changed_flags: list[bool],
    stats: ImportStats,
    columns: tuple[str, ...],
    *,
    rehash: bool,
) -> None:
    """写入题目；``rehash=True`` 时先检查重算后的 content_hash 与库中其他题目是否重复。"""
    labels = loaded.files["questions"]
    lines = loaded.lines["questions"]
    for index, row in enumerate(rows):
        if rehash:
            duplicate = conn.execute(
                "SELECT id FROM questions WHERE content_hash = ? AND id <> ? LIMIT 1",
                (row["content_hash"], row["id"]),
            ).fetchone()
            if duplicate is not None:
                raise ImportFailure(
                    "DUPLICATE_CONTENT_HASH",
                    "table 'questions': recomputed content_hash duplicates another question "
                    "in the database",
                    file=labels[index],
                    line=lines[index],
                )
        values = {column: row.get(column) for column in columns}
        inserted = _insert_or_skip(conn, "questions", values, columns, stats)
        if inserted and changed_flags[index]:
            stats.rehashed += 1


def import_loaded(
    conn: sqlite3.Connection,
    loaded: LoadedPackage,
    files_dir: Path,
    stats: ImportStats,
    created_blobs: list[Path],
    *,
    rehash: bool = False,
) -> None:
    """在调用方已开启的事务内按依赖顺序导入全部实体。

    ``rehash=True`` 时题目行先经 :func:`prepare_questions` 重算覆盖 ``content_hash``，并在写库
    阶段检查与库中其他题目（不同 id）的重复（``DUPLICATE_CONTENT_HASH``）。
    """
    actual_columns = verify_schema(conn)
    question_rows, changed_flags = prepare_questions(loaded, rehash=rehash)
    now = now_utc_iso()
    asset_by_sha = _import_assets(conn, loaded, files_dir, stats, created_blobs, now)
    _import_figures(conn, loaded, asset_by_sha, stats, actual_columns["figures"], now)
    _import_records(conn, "sources", loaded.records["sources"], stats, actual_columns)
    ordered_nodes = _topological_nodes(loaded.records["knowledge_nodes"])
    _import_records(conn, "knowledge_nodes", ordered_nodes, stats, actual_columns)
    _import_records(
        conn, "knowledge_edges", loaded.records["knowledge_edges"], stats, actual_columns
    )
    _import_questions(
        conn,
        loaded,
        question_rows,
        changed_flags,
        stats,
        actual_columns["questions"],
        rehash=rehash,
    )
    _import_records(conn, "audit_logs", loaded.records["audit_logs"], stats, actual_columns)


def run_import(
    loaded: LoadedPackage,
    *,
    db_path: str | os.PathLike[str],
    files_dir: str | os.PathLike[str],
    rehash: bool = False,
) -> ImportStats:
    """连接数据库、应用迁移并在单事务内导入；任何失败回滚并清理本次新写的资产文件。

    ``rehash=True`` 时对题目按现行口径重算并覆盖 ``content_hash``（不改其他字段）；
    重算后重复报 ``DUPLICATE_CONTENT_HASH`` 并整体回滚。默认关闭。
    """
    connect, apply_migrations, migration_error = _load_server_db()
    stats = ImportStats()
    created_blobs: list[Path] = []
    conn: sqlite3.Connection | None = None
    try:
        conn = connect(db_path)
        apply_migrations(conn)
    except migration_error as exc:
        if conn is not None:
            conn.close()
        raise ImportFailure("MIGRATION_FAILED", "database migration failed") from exc
    except (sqlite3.Error, OSError) as exc:
        if conn is not None:
            conn.close()
        raise ImportFailure("DATABASE_ERROR", "cannot open or migrate the database") from exc
    try:
        verify_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            import_loaded(conn, loaded, Path(files_dir), stats, created_blobs, rehash=rehash)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            _cleanup_blobs(created_blobs)
            raise
    except ImportFailure:
        raise
    except sqlite3.Error as exc:
        raise ImportFailure(
            "DATABASE_ERROR", "database error while importing; transaction rolled back"
        ) from exc
    except OSError as exc:
        raise ImportFailure(
            "IO_ERROR", "file system error while importing; transaction rolled back"
        ) from exc
    finally:
        conn.close()
    return stats


def _success_report(stats: ImportStats, *, dry_run: bool) -> dict[str, object]:
    return {
        "ok": True,
        "dry_run": dry_run,
        "imported": dict(stats.imported),
        "skipped": dict(stats.skipped),
        "assets_written": stats.assets_written,
        "rehashed": stats.rehashed,
    }


def _failure_report(error: dict[str, object]) -> dict[str, object]:
    return {"ok": False, "errors": [error]}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_entities.py",
        description="把 Q1 导入包（或 entities 目录）幂等导入 SQLite 与内容寻址资产目录。",
    )
    parser.add_argument("--package", help="导入包目录（含 manifest.json）")
    parser.add_argument(
        "--entities-dir", help="直接读取 <dir>/*.jsonl 的实体目录（与 --package 二选一）"
    )
    parser.add_argument(
        "--root", help="--entities-dir 模式的根目录（figures.jsonl.image_file 相对它解析）"
    )
    parser.add_argument("--db", required=True, help="目标 SQLite 数据库路径")
    parser.add_argument(
        "--files-dir", required=True, help="内容寻址资产目录（sha256/<前2位>/<sha256>）"
    )
    parser.add_argument("--dry-run", action="store_true", help="只校验，不写数据库、不写文件")
    parser.add_argument(
        "--rehash",
        action="store_true",
        help="兼容旧口径：按现行口径重算并覆盖 questions.content_hash（默认关闭，严格校验）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.package and args.entities_dir:
        parser.error("--package 与 --entities-dir 不能同时给出")
    if args.entities_dir:
        if not args.root:
            parser.error("--entities-dir 需要同时给出 --root")
        loaded = load_entities_dir(
            args.entities_dir, args.root, allow_legacy_content_hash=args.rehash
        )
    elif args.package:
        if args.root:
            parser.error("--root 只能与 --entities-dir 一起使用")
        loaded = load_package(args.package, allow_legacy_content_hash=args.rehash)
    else:
        parser.error("需要给出 --package <包目录> 或 --entities-dir <dir> --root <dir>")
    if not loaded.ok:
        print(json.dumps({"ok": False, "errors": loaded.errors}, ensure_ascii=False))
        return 1
    if args.dry_run:
        dry_stats = ImportStats()
        try:
            _rows, changed_flags = prepare_questions(loaded, rehash=args.rehash)
        except ImportFailure as exc:
            print(json.dumps(_failure_report(exc.as_error()), ensure_ascii=False))
            return 1
        if args.rehash:
            dry_stats.rehashed = sum(1 for flag in changed_flags if flag)
        print(json.dumps(_success_report(dry_stats, dry_run=True), ensure_ascii=False))
        return 0
    try:
        stats = run_import(loaded, db_path=args.db, files_dir=args.files_dir, rehash=args.rehash)
    except ImportFailure as exc:
        print(json.dumps(_failure_report(exc.as_error()), ensure_ascii=False))
        return 1
    except Exception:  # noqa: BLE001 - 兜底：不向调用方泄漏堆栈、SQL 或路径
        print(
            json.dumps(
                _failure_report(
                    {"file": "", "line": 0, "code": "IMPORT_FAILED", "message": "import failed"}
                ),
                ensure_ascii=False,
            )
        )
        return 1
    print(json.dumps(_success_report(stats, dry_run=False), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
