"""q1-content-v1 内容补全包校验器与导入器的离线测试（全部使用 tmp_path，不读写真实库）。

夹具：先用 ``tools/import_template/import_entities.py`` 把自建示例 ``sample-import``
的 3 道题导入临时库（初始 ``draft``），再通过把关台 API（member 提交 → admin 审核）
把 3 道题变为 ``approved``，然后校验/导入自建示例 ``sample-content-pack``。
不读取 ``server/data``、``corpus/`` 或仓库外资料目录。
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
CONTENT_PACK_TOOLS = TOOLS_DIR / "content_pack"
SAMPLE_IMPORT_DIR = REPO_ROOT / "shared" / "import-templates" / "sample-import"
SAMPLE_CONTENT_DIR = (
    REPO_ROOT / "shared" / "import-templates" / "content-pack-v1" / "sample-content-pack"
)
MANIFEST_SCHEMA_PATH = (
    REPO_ROOT / "shared" / "import-templates" / "content-pack-v1" / "manifest.schema.json"
)
RUBRIC_SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "rubric.schema.json"
QUESTION_TYPE_SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "question_type.schema.json"
VALIDATE_SCRIPT = CONTENT_PACK_TOOLS / "validate_content_pack.py"
IMPORT_SCRIPT = CONTENT_PACK_TOOLS / "import_content_pack.py"
IMPORT_TEMPLATE_SCRIPT = TOOLS_DIR / "import_template" / "import_entities.py"

ENTITY_KEYS: tuple[str, ...] = ("rubrics", "question_types", "question_links")
DEFAULT_FILES: dict[str, str] = {
    "rubrics": "entities/rubrics.jsonl",
    "question_types": "entities/question_types.jsonl",
    "question_links": "entities/question_links.jsonl",
}
SAMPLE_QUESTION_IDS: tuple[str, ...] = (
    "sample_q_choice_01",
    "sample_q_solution_01",
    "sample_q_experiment_01",
)
LINKED_QUESTION_IDS: tuple[str, ...] = ("sample_q_solution_01", "sample_q_experiment_01")
SAMPLE_TYPE_ID = "qt-sample-phy-uniform-accel-solution"
EMPTY_COUNTS: dict[str, int] = {"rubrics": 0, "question_types": 0, "question_links": 0}
EMPTY_IMPORTED: dict[str, int] = {
    "rubrics": 0,
    "question_types": 0,
    "question_links": 0,
    "audit_logs": 0,
}
FULL_SKIPPED: dict[str, int] = {"rubrics": 2, "question_types": 1, "question_links": 2}
COUNTED_TABLES: tuple[str, ...] = (
    "questions",
    "rubrics",
    "question_types",
    "audit_logs",
    "sources",
    "knowledge_nodes",
    "knowledge_edges",
    "users",
    "sessions",
)
#: 错误输出不得出现的题干/答案探针（取自 sample-import 的自建题）。
STEM_PROBE = "初速度为零的匀加速直线运动"
ANSWER_PROBE = "0.1 s；1.6 m/s²"


def _load_tool(name: str) -> ModuleType:
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    return importlib.import_module(name)


validate_content_pack: ModuleType = _load_tool("content_pack.validate_content_pack")
import_content_pack: ModuleType = _load_tool("content_pack.import_content_pack")


# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------


def _run_cli(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )


def _single_json_line(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 1, result.stdout + "\n" + result.stderr
    payload: dict[str, Any] = json.loads(lines[0])
    return payload


def _validate_cli(pkg: Path, db: Path | None = None) -> tuple[int, dict[str, Any]]:
    args = [str(pkg)]
    if db is not None:
        args += ["--db", str(db)]
    result = _run_cli(VALIDATE_SCRIPT, *args)
    return result.returncode, _single_json_line(result)


def _import_cli(pkg: Path, db: Path, *, dry_run: bool = False) -> tuple[int, dict[str, Any]]:
    args = ["--package", str(pkg), "--db", str(db)]
    if dry_run:
        args.append("--dry-run")
    result = _run_cli(IMPORT_SCRIPT, *args)
    return result.returncode, _single_json_line(result)


def _validate(pkg: Path, db: Path | None = None) -> dict[str, Any]:
    report: dict[str, Any] = validate_content_pack.validate_package(pkg, db_path=db)
    return report


def _copy_pack(tmp_path: Path, name: str = "pack") -> Path:
    dest = tmp_path / name
    shutil.copytree(SAMPLE_CONTENT_DIR, dest)
    return dest


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    lines = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")


def _edit_rows(pkg: Path, entity: str, edit: Callable[[list[dict[str, Any]]], None]) -> None:
    path = pkg / DEFAULT_FILES[entity]
    rows = _read_jsonl(path)
    edit(rows)
    _write_jsonl(path, rows)


def _set_fields(pkg: Path, entity: str, index: int, **changes: Any) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[index].update(changes)

    _edit_rows(pkg, entity, edit)


def _read_manifest(pkg: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = _read_json(pkg / "manifest.json")
    return manifest


def _write_manifest(pkg: Path, manifest: dict[str, Any]) -> None:
    (pkg / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )


def _edit_manifest(pkg: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    manifest = _read_manifest(pkg)
    edit(manifest)
    _write_manifest(pkg, manifest)


def _error_codes(report: dict[str, Any]) -> set[str]:
    return {str(error["code"]) for error in report["errors"]}


def _assert_error(
    report: dict[str, Any],
    code: str,
    *,
    file: str | None = None,
    line: int | None = None,
    message_contains: str | None = None,
) -> dict[str, Any]:
    assert report["ok"] is False, report
    matches = [
        error
        for error in report["errors"]
        if error["code"] == code
        and (file is None or error["file"] == file)
        and (line is None or error["line"] == line)
        and (message_contains is None or message_contains in error["message"])
    ]
    assert matches, f"expected error {code} (file={file}, line={line}); got {report['errors']}"
    result: dict[str, Any] = matches[0]
    return result


# ---------------------------------------------------------------------------
# 数据库辅助
# ---------------------------------------------------------------------------


def _copy_db(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(src)
    try:
        target = sqlite3.connect(dst)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def _query(db: Path, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _execute(db: Path, sql: str, params: tuple[Any, ...] = ()) -> None:
    conn = sqlite3.connect(db)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def _table_rows(db: Path, table: str, order_by: str = "id") -> list[dict[str, Any]]:
    assert table in (*COUNTED_TABLES, "assets", "figures")
    return _query(db, f"SELECT * FROM {table} ORDER BY {order_by}")


def _readonly_counts(db: Path) -> dict[str, int]:
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in COUNTED_TABLES
        }
    finally:
        conn.close()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _db_fingerprint(db: Path) -> tuple[str, str | None, dict[str, int]]:
    """库文件与非空 WAL 的字节哈希 + 各表行数（只读计算，不触发 checkpoint）。"""
    wal = db.with_name(db.name + "-wal")
    main_hash = _file_sha256(db)
    wal_hash = _file_sha256(wal) if wal.exists() and wal.stat().st_size > 0 else None
    return main_hash, wal_hash, _readonly_counts(db)


def _visible_names(directory: Path) -> list[str]:
    """目录下的可见文件名（忽略 SQLite 自动创建/清理的 -wal、-shm 伴随文件）。"""
    return sorted(
        path.name for path in directory.iterdir() if not path.name.endswith(("-wal", "-shm"))
    )


def _insert_row(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    columns = import_content_pack.TABLE_COLUMNS[table]
    json_columns = import_content_pack.JSON_COLUMNS[table]
    values = [
        json.dumps(row[column], ensure_ascii=False) if column in json_columns else row[column]
        for column in columns
    ]
    placeholders = ", ".join("?" for _ in columns)
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        values,
    )


def _questions(db: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in _table_rows(db, "questions"):
        item = dict(row)
        for column in (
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
        ):
            raw = item[column]
            item[column] = json.loads(raw) if isinstance(raw, str) else raw
        result[str(item["id"])] = item
    return result


def _rubric_rows(db: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in _table_rows(db, "rubrics"):
        item = dict(row)
        for column in ("scoring_points", "basis_sources", "ai_info"):
            item[column] = json.loads(item[column])
        result[str(item["id"])] = item
    return result


QUESTION_TYPE_JSON_COLUMNS: tuple[str, ...] = (
    "applicable_forms",
    "knowledge_points",
    "thinking_methods",
    "question_signals",
    "similarity_points",
    "solution_flow",
    "pitfalls_and_norms",
    "difficulty_range",
    "typical_question_ids",
    "sources",
    "ai_info",
)


def _question_type_rows(db: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in _table_rows(db, "question_types"):
        item = dict(row)
        for column in QUESTION_TYPE_JSON_COLUMNS:
            item[column] = json.loads(item[column])
        result[str(item["id"])] = item
    return result


def _audit_rows(db: Path) -> list[dict[str, Any]]:
    rows = _table_rows(db, "audit_logs", order_by="created_at, id")
    for item in rows:
        item["details"] = json.loads(item["details"])
    return rows


# ---------------------------------------------------------------------------
# 夹具：自建示例导入（draft）→ 把关台 API 审批（approved）
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def draft_base_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """sample-import 的 3 道自建题导入临时库（status=draft）。"""
    base = tmp_path_factory.mktemp("content_pack_draft")
    db = base / "draft.db"
    result = _run_cli(
        IMPORT_TEMPLATE_SCRIPT,
        "--package",
        str(SAMPLE_IMPORT_DIR),
        "--db",
        str(db),
        "--files-dir",
        str(base / "files"),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _single_json_line(result)
    assert payload["ok"] is True and payload["imported"]["questions"] == 3
    return db


def _api_post(
    client: TestClient, path: str, payload: dict[str, Any], *, token: str | None = None
) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = client.post(path, json=payload, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


@pytest.fixture(scope="module")
def approved_base_db(tmp_path_factory: pytest.TempPathFactory, draft_base_db: Path) -> Path:
    """在 draft 基库副本上走把关台 API：注册 admin/member → member 提交 → admin 审核通过。"""
    base = tmp_path_factory.mktemp("content_pack_approved")
    db = base / "approved.db"
    _copy_db(draft_base_db, db)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("Q1_DB_PATH", str(db))
        mp.setenv("Q1_FILES_DIR", str(base / "files"))
        with TestClient(create_app()) as client:
            password = "ContentPackTestPassw0rd!"
            admin = _api_post(
                client,
                "/api/v1/auth/register",
                {"username": "cp_admin", "password": password, "display_name": "内容包管理员"},
            )
            member = _api_post(
                client,
                "/api/v1/auth/register",
                {"username": "cp_member", "password": password, "display_name": "内容包成员"},
            )
            assert admin["role"] == "admin" and member["role"] == "member"
            admin_token = _api_post(
                client, "/api/v1/auth/login", {"username": "cp_admin", "password": password}
            )["token"]
            member_token = _api_post(
                client, "/api/v1/auth/login", {"username": "cp_member", "password": password}
            )["token"]
            for question_id in SAMPLE_QUESTION_IDS:
                submitted = _api_post(
                    client,
                    f"/api/v1/reviews/question/{question_id}/submit",
                    {},
                    token=member_token,
                )
                assert submitted["status"] == "pending_review"
                decided = _api_post(
                    client,
                    f"/api/v1/reviews/question/{question_id}/decide",
                    {"decision": "approved", "comment": "自建示例审核通过"},
                    token=admin_token,
                )
                assert decided["status"] == "approved"
    return db


@pytest.fixture
def approved_db(tmp_path: Path, approved_base_db: Path) -> Path:
    db = tmp_path / "q1.db"
    _copy_db(approved_base_db, db)
    return db


@pytest.fixture
def draft_db(tmp_path: Path, draft_base_db: Path) -> Path:
    db = tmp_path / "q1.db"
    _copy_db(draft_base_db, db)
    return db


# ---------------------------------------------------------------------------
# 正例：示例包校验
# ---------------------------------------------------------------------------


def test_sample_pack_validates_without_db_via_cli() -> None:
    code, report = _validate_cli(SAMPLE_CONTENT_DIR)
    assert code == 0
    assert report == {
        "ok": True,
        "errors": [],
        "counts": {"rubrics": 2, "question_types": 1, "question_links": 2},
        "db_checked": False,
    }


def test_sample_pack_validates_with_db_via_cli(approved_db: Path) -> None:
    code, report = _validate_cli(SAMPLE_CONTENT_DIR, approved_db)
    assert code == 0
    assert report["ok"] is True and report["errors"] == []
    assert report["counts"] == {"rubrics": 2, "question_types": 1, "question_links": 2}
    assert report["db_checked"] is True


def test_sample_pack_matches_shared_json_schemas() -> None:
    Draft202012Validator(_read_json(MANIFEST_SCHEMA_PATH)).validate(
        _read_manifest(SAMPLE_CONTENT_DIR)
    )
    rubric_validator = Draft202012Validator(_read_json(RUBRIC_SCHEMA_PATH))
    rubrics = _read_jsonl(SAMPLE_CONTENT_DIR / DEFAULT_FILES["rubrics"])
    assert len(rubrics) == 2
    for row in rubrics:
        rubric_validator.validate(row)
        assert len(row) == 10
    type_validator = Draft202012Validator(_read_json(QUESTION_TYPE_SCHEMA_PATH))
    types = _read_jsonl(SAMPLE_CONTENT_DIR / DEFAULT_FILES["question_types"])
    assert len(types) == 1
    for row in types:
        type_validator.validate(row)
        assert len(row) == 19
    links = _read_jsonl(SAMPLE_CONTENT_DIR / DEFAULT_FILES["question_links"])
    assert len(links) == 2
    for row in links:
        assert set(row) == {"question_id", "rubric_id", "question_types"}


def test_validate_with_db_is_read_only(approved_db: Path) -> None:
    before = _db_fingerprint(approved_db)
    names_before = _visible_names(approved_db.parent)
    code, report = _validate_cli(SAMPLE_CONTENT_DIR, approved_db)
    assert code == 0 and report["ok"] is True and report["db_checked"] is True
    assert _db_fingerprint(approved_db) == before
    assert _visible_names(approved_db.parent) == names_before


def test_validate_missing_db_file_reports_error_and_creates_nothing(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    code, report = _validate_cli(SAMPLE_CONTENT_DIR, missing)
    assert code == 1 and report["ok"] is False and report["db_checked"] is False
    _assert_error(report, "DATABASE_ERROR")
    assert not missing.exists()
    assert list(tmp_path.iterdir()) == []


def test_validate_empty_database_reports_schema_mismatch(tmp_path: Path) -> None:
    empty = tmp_path / "empty.db"
    empty.write_bytes(b"")
    report = _validate(SAMPLE_CONTENT_DIR, empty)
    _assert_error(report, "SCHEMA_MISMATCH")
    assert report["db_checked"] is True
    assert empty.read_bytes() == b""


def test_validate_corrupt_database_reports_database_error(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.db"
    content = b"this is not a sqlite database" * 16
    corrupt.write_bytes(content)
    report = _validate(SAMPLE_CONTENT_DIR, corrupt)
    _assert_error(report, "DATABASE_ERROR")
    assert report["db_checked"] is False
    assert corrupt.read_bytes() == content


def test_cli_stdout_is_a_single_json_line(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    result = _run_cli(VALIDATE_SCRIPT, str(pkg), "--db", str(approved_db))
    assert result.returncode == 0 and result.stderr.strip() == ""
    assert len(result.stdout.strip().splitlines()) == 1
    result = _run_cli(IMPORT_SCRIPT, "--package", str(pkg), "--db", str(approved_db), "--dry-run")
    assert result.returncode == 0 and result.stderr.strip() == ""
    assert len(result.stdout.strip().splitlines()) == 1


# ---------------------------------------------------------------------------
# 正例：导入、幂等、dry-run、事务
# ---------------------------------------------------------------------------


def test_import_sample_pack_updates_questions_and_writes_audit(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    pack_rubrics = {row["id"]: row for row in _read_jsonl(pkg / DEFAULT_FILES["rubrics"])}
    pack_types = {row["id"]: row for row in _read_jsonl(pkg / DEFAULT_FILES["question_types"])}
    before_questions = _questions(approved_db)
    before_audit = _audit_rows(approved_db)
    before_counts = _readonly_counts(approved_db)
    assert before_counts["rubrics"] == 0 and before_counts["question_types"] == 0
    assert before_counts["audit_logs"] == 6
    assert len(before_audit) == 6
    for qid in LINKED_QUESTION_IDS:
        assert before_questions[qid]["status"] == "approved"
        assert before_questions[qid]["rubric"]["rubric_id"] is None
        assert before_questions[qid]["question_types"] == []

    code, report = _import_cli(pkg, approved_db)
    assert code == 0
    assert report == {
        "ok": True,
        "dry_run": False,
        "imported": {
            "rubrics": 2,
            "question_types": 1,
            "question_links": 2,
            "audit_logs": 2,
        },
        "skipped": {"rubrics": 0, "question_types": 0, "question_links": 0},
        "updated_questions": 2,
    }

    # rubrics：2 行，10 列与包内一致，status 原样 draft、version=1。
    after_rubrics = _rubric_rows(approved_db)
    assert set(after_rubrics) == set(pack_rubrics)
    assert len(_table_rows(approved_db, "rubrics")) == 2
    for rid, pack_row in pack_rubrics.items():
        stored = after_rubrics[rid]
        for column in (
            "id",
            "question_id",
            "scoring_points",
            "total_points",
            "basis_sources",
            "status",
            "version",
            "ai_info",
            "created_at",
            "updated_at",
        ):
            assert stored[column] == pack_row[column], column
        assert stored["status"] == "draft" and stored["version"] == 1

    # question_types：1 行，19 列与包内一致。
    after_types = _question_type_rows(approved_db)
    assert set(after_types) == set(pack_types)
    assert len(_table_rows(approved_db, "question_types")) == 1
    for tid, pack_row in pack_types.items():
        stored = after_types[tid]
        for column in (
            "id",
            "name",
            "subject",
            "applicable_forms",
            "knowledge_points",
            "thinking_methods",
            "question_signals",
            "similarity_points",
            "solution_flow",
            "pitfalls_and_norms",
            "difficulty_range",
            "exam_frequency",
            "typical_question_ids",
            "status",
            "version",
            "sources",
            "ai_info",
            "created_at",
            "updated_at",
        ):
            assert stored[column] == pack_row[column], column

    # questions：两题更新 rubric/question_types/version，其余列（含 content_hash/status）不变。
    after_questions = _questions(approved_db)
    assert set(after_questions) == set(before_questions)
    for qid in LINKED_QUESTION_IDS:
        old = before_questions[qid]
        new = after_questions[qid]
        rubric = pack_rubrics[f"rb-{qid}-v1"]
        expected_inline = {
            "rubric_id": rubric["id"],
            "total_points": rubric["total_points"],
            "scoring_points": rubric["scoring_points"],
        }
        assert new["rubric"] == expected_inline
        assert new["rubric"]["scoring_points"] == rubric["scoring_points"]
        assert (
            new["rubric"]["total_points"]
            == rubric["total_points"]
            == sum(point["points"] for point in rubric["scoring_points"])
        )
        assert new["question_types"] == [SAMPLE_TYPE_ID]
        assert new["version"] == old["version"] + 1
        assert new["status"] == old["status"] == "approved"
        assert new["content_hash"] == old["content_hash"]
        datetime.fromisoformat(new["updated_at"])
        assert new["updated_at"].endswith("+00:00")
        assert new["updated_at"] >= old["updated_at"]
        for column in (
            "subject",
            "question_form",
            "stem",
            "options",
            "answer",
            "analysis",
            "knowledge_points",
            "thinking_methods",
            "literacies",
            "difficulty",
            "sources",
            "variation",
            "ai_info",
            "ownership",
            "owner_account_id",
            "original_image_refs",
            "created_at",
        ):
            assert new[column] == old[column], column
    # 未关联的选择题整行不变。
    assert after_questions["sample_q_choice_01"] == before_questions["sample_q_choice_01"]
    assert (
        after_questions["sample_q_choice_01"]["version"]
        == before_questions["sample_q_choice_01"]["version"]
    )
    assert after_questions["sample_q_choice_01"]["rubric"]["rubric_id"] is None

    # audit_logs：+2 条 link_content，字段与关联一致。
    after_audit = _audit_rows(approved_db)
    assert len(after_audit) == len(before_audit) + 2
    link_logs = [log for log in after_audit if log["action"] == "link_content"]
    assert len(link_logs) == 2
    by_target = {str(log["target_id"]): log for log in link_logs}
    assert set(by_target) == set(LINKED_QUESTION_IDS)
    for qid, log in by_target.items():
        rubric = pack_rubrics[f"rb-{qid}-v1"]
        assert re.fullmatch(r"aud-[0-9a-f]{32}", str(log["id"]))
        assert log["target_type"] == "question" and log["target_id"] == qid
        assert log["action"] == "link_content"
        assert log["submitted_by"] == "content-pack"
        assert log["reviewed_by"] is None and log["comment"] is None
        assert log["decision"] == "not_applicable"
        assert log["details"] == {
            "rubric_id": rubric["id"],
            "question_types": [SAMPLE_TYPE_ID],
        }
        assert log["target_version"] == after_questions[qid]["version"]
        assert log["created_at"] == after_questions[qid]["updated_at"]
        datetime.fromisoformat(log["created_at"])
        assert log["created_at"].endswith("+00:00")
    assert [log for log in after_audit if log["action"] != "link_content"] == before_audit

    # 其他表不变；不新增题、不改 sources/节点/用户/会话。
    after_counts = _readonly_counts(approved_db)
    assert after_counts["rubrics"] == 2 and after_counts["question_types"] == 1
    assert after_counts["audit_logs"] == 8 and after_counts["questions"] == 3
    for table in (
        "questions",
        "sources",
        "knowledge_nodes",
        "knowledge_edges",
        "users",
        "sessions",
    ):
        assert after_counts[table] == before_counts[table], table


def test_reimport_is_idempotent(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["ok"] is True and first["updated_questions"] == 2
    questions_after_first = _questions(approved_db)
    audit_after_first = _audit_rows(approved_db)
    rubrics_after_first = _rubric_rows(approved_db)
    types_after_first = _question_type_rows(approved_db)

    code, second = _import_cli(pkg, approved_db)
    assert code == 0
    assert second == {
        "ok": True,
        "dry_run": False,
        "imported": {
            "rubrics": 0,
            "question_types": 0,
            "question_links": 0,
            "audit_logs": 0,
        },
        "skipped": {"rubrics": 2, "question_types": 1, "question_links": 2},
        "updated_questions": 0,
    }
    assert _questions(approved_db) == questions_after_first
    assert _audit_rows(approved_db) == audit_after_first
    assert _rubric_rows(approved_db) == rubrics_after_first
    assert _question_type_rows(approved_db) == types_after_first
    assert len(audit_after_first) == 8
    assert questions_after_first["sample_q_solution_01"]["version"] == 4
    assert questions_after_first["sample_q_experiment_01"]["version"] == 4

    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True and report["db_checked"] is True


def test_dry_run_reports_plan_and_writes_nothing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    before = _db_fingerprint(approved_db)
    names_before = _visible_names(tmp_path)
    code, report = _import_cli(pkg, approved_db, dry_run=True)
    assert code == 0
    assert report == {
        "ok": True,
        "dry_run": True,
        "imported": {
            "rubrics": 2,
            "question_types": 1,
            "question_links": 2,
            "audit_logs": 2,
        },
        "skipped": {"rubrics": 0, "question_types": 0, "question_links": 0},
        "updated_questions": 2,
    }
    assert _db_fingerprint(approved_db) == before
    assert _visible_names(tmp_path) == names_before
    assert _readonly_counts(approved_db)["rubrics"] == 0


def test_dry_run_after_import_reports_all_skipped(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["ok"] is True
    before = _db_fingerprint(approved_db)
    code, report = _import_cli(pkg, approved_db, dry_run=True)
    assert code == 0 and report["ok"] is True and report["dry_run"] is True
    assert report["imported"] == EMPTY_IMPORTED
    assert report["skipped"] == FULL_SKIPPED
    assert report["updated_questions"] == 0
    assert _db_fingerprint(approved_db) == before


def test_dry_run_missing_database_creates_nothing(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    missing = tmp_path / "missing.db"
    code, report = _import_cli(pkg, missing, dry_run=True)
    assert code == 1 and report["ok"] is False
    _assert_error(report, "DATABASE_ERROR")
    assert not missing.exists()


def test_import_missing_database_creates_nothing(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    missing = tmp_path / "missing.db"
    code, report = _import_cli(pkg, missing)
    assert code == 1 and report["ok"] is False
    _assert_error(report, "DATABASE_ERROR")
    assert not missing.exists()


def test_import_invalid_package_does_not_touch_database(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _set_fields(pkg, "rubrics", 0, status="approved")
    before = _db_fingerprint(approved_db)
    code, report = _import_cli(pkg, approved_db)
    assert code == 1 and report["ok"] is False
    assert set(report) == {"ok", "errors"}
    _assert_error(report, "INVALID_STATUS", file=DEFAULT_FILES["rubrics"], line=1)
    assert _db_fingerprint(approved_db) == before


def test_empty_pack_is_valid_and_imports_nothing(tmp_path: Path, approved_db: Path) -> None:
    pkg = tmp_path / "empty-pack"
    (pkg / "entities").mkdir(parents=True)
    for entity in ENTITY_KEYS:
        (pkg / "entities" / f"{entity}.jsonl").write_text("", encoding="utf-8")
    _write_manifest(
        pkg,
        {
            "format_version": "q1-content-v1",
            "name": "空包（自建）",
            "subject": "physics",
            "entities": {entity: f"entities/{entity}.jsonl" for entity in ENTITY_KEYS},
            "counts": dict(EMPTY_COUNTS),
        },
    )
    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True and report["counts"] == EMPTY_COUNTS
    before = _db_fingerprint(approved_db)
    code, report = _import_cli(pkg, approved_db)
    assert code == 0
    assert report == {
        "ok": True,
        "dry_run": False,
        "imported": EMPTY_IMPORTED,
        "skipped": {"rubrics": 0, "question_types": 0, "question_links": 0},
        "updated_questions": 0,
    }
    assert _db_fingerprint(approved_db) == before


def test_question_types_are_deduped_and_order_preserved(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    second_id = "qt-sample-phy-uniform-accel-solution-alt"

    def add_type(rows: list[dict[str, Any]]) -> None:
        clone = json.loads(json.dumps(rows[0]))
        clone["id"] = second_id
        clone["name"] = rows[0]["name"] + "（变式）"
        rows.append(clone)

    _edit_rows(pkg, "question_types", add_type)

    def set_types(rows: list[dict[str, Any]]) -> None:
        rows[0]["question_types"] = [second_id, SAMPLE_TYPE_ID, second_id]
        rows[1]["question_types"] = [SAMPLE_TYPE_ID]

    _edit_rows(pkg, "question_links", set_types)
    _edit_manifest(pkg, lambda manifest: manifest["counts"].update(question_types=2))
    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True
    assert report["counts"] == {"rubrics": 2, "question_types": 2, "question_links": 2}
    code, report = _import_cli(pkg, approved_db)
    assert code == 0
    assert report["imported"] == {
        "rubrics": 2,
        "question_types": 2,
        "question_links": 2,
        "audit_logs": 2,
    }
    questions = _questions(approved_db)
    assert questions["sample_q_solution_01"]["question_types"] == [second_id, SAMPLE_TYPE_ID]
    assert questions["sample_q_experiment_01"]["question_types"] == [SAMPLE_TYPE_ID]
    logs = {
        log["target_id"]: log for log in _audit_rows(approved_db) if log["action"] == "link_content"
    }
    assert logs["sample_q_solution_01"]["details"]["question_types"] == [second_id, SAMPLE_TYPE_ID]
    assert logs["sample_q_experiment_01"]["details"]["question_types"] == [SAMPLE_TYPE_ID]
    code, report = _import_cli(pkg, approved_db)
    assert code == 0 and report["updated_questions"] == 0
    assert report["skipped"] == {"rubrics": 2, "question_types": 2, "question_links": 2}
    assert report["imported"] == EMPTY_IMPORTED


def test_empty_question_types_list_is_allowed_and_updates_link(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(pkg, "question_links", lambda rows: rows[0].__setitem__("question_types", []))
    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True
    code, report = _import_cli(pkg, approved_db)
    assert code == 0 and report["updated_questions"] == 2
    questions = _questions(approved_db)
    assert questions["sample_q_solution_01"]["question_types"] == []
    assert questions["sample_q_experiment_01"]["question_types"] == [SAMPLE_TYPE_ID]
    assert questions["sample_q_solution_01"]["rubric"]["rubric_id"] == "rb-sample_q_solution_01-v1"
    logs = {
        log["target_id"]: log for log in _audit_rows(approved_db) if log["action"] == "link_content"
    }
    assert logs["sample_q_solution_01"]["details"] == {
        "rubric_id": "rb-sample_q_solution_01-v1",
        "question_types": [],
    }


def test_pending_review_status_is_stored_as_is(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _set_fields(pkg, "rubrics", 0, status="pending_review")
    _set_fields(pkg, "question_types", 0, status="pending_review")
    code, report = _import_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True
    rubrics = _rubric_rows(approved_db)
    types = _question_type_rows(approved_db)
    assert rubrics["rb-sample_q_solution_01-v1"]["status"] == "pending_review"
    assert types[SAMPLE_TYPE_ID]["status"] == "pending_review"
    assert rubrics["rb-sample_q_solution_01-v1"]["version"] == 1
    assert types[SAMPLE_TYPE_ID]["version"] == 1
    logs = _audit_rows(approved_db)
    assert [log["action"] for log in logs if log["action"] != "link_content"] == [
        "submit_review",
        "approve",
    ] * 3
    assert all(log["target_type"] == "question" for log in logs)


def test_link_may_reference_question_type_already_in_database(
    tmp_path: Path, approved_db: Path
) -> None:
    # 先用只含题型卡的空包把一张“库中已有”题型卡写入库中。
    type_pack = tmp_path / "type-pack"
    (type_pack / "entities").mkdir(parents=True)
    pack_type = _read_jsonl(SAMPLE_CONTENT_DIR / DEFAULT_FILES["question_types"])[0]
    external_id = "qt-library-existing-type"
    external = json.loads(json.dumps(pack_type))
    external["id"] = external_id
    external["name"] = "库中已有题型卡（自建）"
    _write_jsonl(type_pack / "entities" / "question_types.jsonl", [external])
    (type_pack / "entities" / "rubrics.jsonl").write_text("", encoding="utf-8")
    (type_pack / "entities" / "question_links.jsonl").write_text("", encoding="utf-8")
    _write_manifest(
        type_pack,
        {
            "format_version": "q1-content-v1",
            "name": "题型卡增量（自建）",
            "subject": "physics",
            "entities": {entity: f"entities/{entity}.jsonl" for entity in ENTITY_KEYS},
            "counts": {"rubrics": 0, "question_types": 1, "question_links": 0},
        },
    )
    code, report = _import_cli(type_pack, approved_db)
    assert code == 0 and report["imported"]["question_types"] == 1

    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_links",
        lambda rows: rows[0].__setitem__("question_types", [external_id, SAMPLE_TYPE_ID]),
    )
    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True
    code, report = _import_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True
    questions = _questions(approved_db)
    assert questions["sample_q_solution_01"]["question_types"] == [external_id, SAMPLE_TYPE_ID]
    assert _question_type_rows(approved_db)[external_id]["name"] == "库中已有题型卡（自建）"
    assert SAMPLE_TYPE_ID in _question_type_rows(approved_db)


def test_import_reports_schema_mismatch_without_writing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _execute(approved_db, "ALTER TABLE questions ADD COLUMN extra_col TEXT")
    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True  # 只读校验只读取所需的列
    before = _readonly_counts(approved_db)
    code, result = _import_cli(pkg, approved_db)
    assert code == 1 and result["ok"] is False
    _assert_error(result, "SCHEMA_MISMATCH")
    assert _readonly_counts(approved_db) == before
    assert before["rubrics"] == 0 and before["audit_logs"] == 6


# ---------------------------------------------------------------------------
# 坏例：manifest / 路径 / counts / 实体文件
# ---------------------------------------------------------------------------


def test_package_not_found(tmp_path: Path) -> None:
    code, report = _validate_cli(tmp_path / "no-such-pack")
    assert code == 1 and report["ok"] is False and report["db_checked"] is False
    _assert_error(report, "PACKAGE_NOT_FOUND", file="manifest.json", line=0)
    assert report["counts"] == EMPTY_COUNTS


def test_package_path_is_a_file(tmp_path: Path) -> None:
    file_path = tmp_path / "not-a-dir.txt"
    file_path.write_text("x", encoding="utf-8")
    report = _validate(file_path)
    _assert_error(report, "PACKAGE_NOT_FOUND", file="manifest.json", line=0)


def test_manifest_missing(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    (pkg / "manifest.json").unlink()
    report = _validate(pkg)
    _assert_error(report, "MANIFEST_INVALID", file="manifest.json", line=0)
    assert report["counts"] == EMPTY_COUNTS


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        '"text"',
        "null",
        '{"format_version": "q1-content-v1", "format_version": "q1-content-v1"}',
        '{"format_version": NaN}',
    ],
)
def test_manifest_invalid_json_or_shape(tmp_path: Path, text: str) -> None:
    pkg = _copy_pack(tmp_path)
    (pkg / "manifest.json").write_text(text, encoding="utf-8")
    report = _validate(pkg)
    _assert_error(report, "MANIFEST_INVALID", file="manifest.json", line=0)


def test_manifest_not_utf8(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    (pkg / "manifest.json").write_bytes(b"\xff\xfe\x00\x01")
    report = _validate(pkg)
    _assert_error(report, "MANIFEST_INVALID", file="manifest.json", line=0)


@pytest.mark.parametrize(
    ("edit", "expected_code"),
    [
        pytest.param(
            lambda m: m.__setitem__("format_version", "q1-import-v1"),
            "UNSUPPORTED_FORMAT_VERSION",
            id="format-version-wrong",
        ),
        pytest.param(
            lambda m: m.__setitem__("format_version", 1),
            "MANIFEST_INVALID",
            id="format-version-type",
        ),
        pytest.param(lambda m: m.pop("format_version"), "MANIFEST_INVALID", id="missing-format"),
        pytest.param(lambda m: m.pop("name"), "MANIFEST_INVALID", id="missing-name"),
        pytest.param(lambda m: m.__setitem__("name", ""), "MANIFEST_INVALID", id="empty-name"),
        pytest.param(lambda m: m.__setitem__("name", "   "), "MANIFEST_INVALID", id="blank-name"),
        pytest.param(lambda m: m.__setitem__("name", 123), "MANIFEST_INVALID", id="name-type"),
        pytest.param(lambda m: m.pop("subject"), "MANIFEST_INVALID", id="missing-subject"),
        pytest.param(
            lambda m: m.__setitem__("subject", "bogus"),
            "MANIFEST_INVALID",
            id="subject-enum",
        ),
        pytest.param(lambda m: m.__setitem__("subject", 1), "MANIFEST_INVALID", id="subject-type"),
        pytest.param(
            lambda m: m.__setitem__("description", 123),
            "MANIFEST_INVALID",
            id="description-type",
        ),
        pytest.param(lambda m: m.__setitem__("extra", 1), "UNKNOWN_FIELD", id="unknown-top"),
        pytest.param(lambda m: m.pop("entities"), "MANIFEST_INVALID", id="missing-entities"),
        pytest.param(
            lambda m: m.__setitem__("entities", "x"), "MANIFEST_INVALID", id="entities-type"
        ),
        pytest.param(
            lambda m: m["entities"].pop("question_links"),
            "MANIFEST_INVALID",
            id="entities-missing-key",
        ),
        pytest.param(
            lambda m: m["entities"].__setitem__("figures", "figures.jsonl"),
            "UNKNOWN_FIELD",
            id="entities-unknown-key",
        ),
        pytest.param(
            lambda m: m["entities"].__setitem__("rubrics", ""),
            "MANIFEST_INVALID",
            id="entity-path-empty",
        ),
        pytest.param(
            lambda m: m["entities"].__setitem__("rubrics", 123),
            "MANIFEST_INVALID",
            id="entity-path-type",
        ),
        pytest.param(lambda m: m.__setitem__("counts", []), "MANIFEST_INVALID", id="counts-type"),
        pytest.param(
            lambda m: m["counts"].pop("question_links"),
            "MANIFEST_INVALID",
            id="counts-missing-key",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("rubrics", -1),
            "MANIFEST_INVALID",
            id="counts-negative",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("rubrics", 2.0),
            "MANIFEST_INVALID",
            id="counts-float",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("rubrics", True),
            "MANIFEST_INVALID",
            id="counts-bool",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("extra", 0),
            "UNKNOWN_FIELD",
            id="counts-unknown-key",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("rubrics", 3),
            "COUNTS_MISMATCH",
            id="counts-rubrics-mismatch",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("question_types", 0),
            "COUNTS_MISMATCH",
            id="counts-types-mismatch",
        ),
        pytest.param(
            lambda m: m["counts"].__setitem__("question_links", 1),
            "COUNTS_MISMATCH",
            id="counts-links-mismatch",
        ),
    ],
)
def test_manifest_field_rules(
    tmp_path: Path, edit: Callable[[dict[str, Any]], None], expected_code: str
) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_manifest(pkg, edit)
    report = _validate(pkg)
    _assert_error(report, expected_code, file="manifest.json", line=0)


@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside.jsonl",
        "entities/../../outside.jsonl",
        "entities\\rubrics.jsonl",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "C:rubrics.jsonl",
        "entities//rubrics.jsonl",
        "./entities/rubrics.jsonl",
        "entities/./rubrics.jsonl",
        "entities/rubrics.jsonl/",
        "entities/rubrics.jsonl\x00.txt",
        "entities/rubrics.jsonl:stream",
    ],
)
def test_manifest_rejects_unsafe_entity_paths(tmp_path: Path, bad_path: str) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_manifest(pkg, lambda m: m["entities"].__setitem__("rubrics", bad_path))
    report = _validate(pkg)
    _assert_error(report, "UNSAFE_PATH", file="manifest.json", line=0)


@pytest.mark.parametrize("entity", ENTITY_KEYS)
def test_missing_entity_file(tmp_path: Path, entity: str) -> None:
    pkg = _copy_pack(tmp_path)
    (pkg / DEFAULT_FILES[entity]).unlink()
    report = _validate(pkg)
    _assert_error(report, "ENTITY_FILE_MISSING", file=DEFAULT_FILES[entity], line=0)


def test_entity_path_pointing_to_directory_is_missing(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_manifest(pkg, lambda m: m["entities"].__setitem__("rubrics", "entities"))
    report = _validate(pkg)
    _assert_error(report, "ENTITY_FILE_MISSING", file="entities", line=0)


def test_custom_entity_paths_and_error_file_labels(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    data = pkg / "data"
    data.mkdir()
    for entity in ENTITY_KEYS:
        shutil.move(str(pkg / DEFAULT_FILES[entity]), str(data / f"{entity}.jsonl"))
    _edit_manifest(
        pkg, lambda m: m.__setitem__("entities", {e: f"data/{e}.jsonl" for e in ENTITY_KEYS})
    )
    code, report = _validate_cli(pkg)
    assert code == 0 and report["ok"] is True
    path = data / "question_types.jsonl"
    rows = _read_jsonl(path)
    rows[0]["status"] = "approved"
    _write_jsonl(path, rows)
    report = _validate(pkg)
    _assert_error(report, "INVALID_STATUS", file="data/question_types.jsonl", line=1)


# ---------------------------------------------------------------------------
# 坏例：JSONL 语法（坏 JSON / 重复键 / NaN / 非对象 / BOM / 行号）
# ---------------------------------------------------------------------------


def test_jsonl_syntax_errors_and_physical_line_numbers(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    path = pkg / DEFAULT_FILES["rubrics"]
    valid_first = path.read_text(encoding="utf-8").splitlines()[0]
    lines = [
        "",
        valid_first,
        "{not json",
        '{"id": "x", "id": "y"}',
        '{"id": "z", "total_points": NaN}',
        "[1, 2]",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    report = _validate(pkg)
    _assert_error(report, "INVALID_JSON", file=DEFAULT_FILES["rubrics"], line=3)
    _assert_error(report, "DUPLICATE_KEY", file=DEFAULT_FILES["rubrics"], line=4)
    _assert_error(report, "INVALID_JSON", file=DEFAULT_FILES["rubrics"], line=5)
    _assert_error(report, "SCHEMA_INVALID", file=DEFAULT_FILES["rubrics"], line=6)
    assert report["counts"]["rubrics"] == 5
    _assert_error(report, "COUNTS_MISMATCH", file="manifest.json", line=0)


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_jsonl_rejects_non_finite_numbers(tmp_path: Path, token: str) -> None:
    pkg = _copy_pack(tmp_path)
    path = pkg / DEFAULT_FILES["rubrics"]
    rows = path.read_text(encoding="utf-8").splitlines()
    rows[1] = '{"id": "x", "total_points": ' + token + "}"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    report = _validate(pkg)
    _assert_error(report, "INVALID_JSON", file=DEFAULT_FILES["rubrics"], line=2)


@pytest.mark.parametrize("entity", ENTITY_KEYS)
def test_jsonl_non_object_lines_are_rejected(tmp_path: Path, entity: str) -> None:
    pkg = _copy_pack(tmp_path)
    path = pkg / DEFAULT_FILES[entity]
    text = path.read_text(encoding="utf-8")
    start = len([line for line in text.splitlines() if line.strip()]) + 1
    path.write_text(text + "123\n" + '"text"\n' + "null\n", encoding="utf-8", newline="\n")
    report = _validate(pkg)
    for line in (start, start + 1, start + 2):
        _assert_error(report, "SCHEMA_INVALID", file=DEFAULT_FILES[entity], line=line)


def test_jsonl_non_utf8_is_rejected(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    (pkg / DEFAULT_FILES["question_links"]).write_bytes(b"\xff\xfe\x00\x01")
    report = _validate(pkg)
    _assert_error(report, "INVALID_JSON", file=DEFAULT_FILES["question_links"], line=0)


def test_bom_blank_lines_and_crlf_are_tolerated(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    for entity in ENTITY_KEYS:
        path = pkg / DEFAULT_FILES[entity]
        lines = path.read_text(encoding="utf-8").splitlines()
        new_lines = ["", *lines[:1], "   ", *lines[1:], ""]
        path.write_bytes(("\r\n".join(new_lines) + "\r\n").encode("utf-8-sig"))
    code, report = _validate_cli(pkg)
    assert code == 0 and report["ok"] is True
    assert report["counts"] == {"rubrics": 2, "question_types": 1, "question_links": 2}


def test_bom_with_broken_line_reports_physical_line_number(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    path = pkg / DEFAULT_FILES["question_types"]
    valid = path.read_text(encoding="utf-8").splitlines()[0]
    broken = valid.replace('"status": "draft"', '"status": "approved"')
    assert broken != valid
    path.write_bytes(("\ufeff" + valid + "\r\n\r\n" + broken + "\r\n").encode("utf-8"))
    report = _validate(pkg)
    _assert_error(report, "INVALID_STATUS", file=DEFAULT_FILES["question_types"], line=3)


# ---------------------------------------------------------------------------
# 坏例：rubrics
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("edit", "expected_code"),
    [
        pytest.param(lambda r: r[0].__setitem__("extra", 1), "UNKNOWN_FIELD", id="unknown-field"),
        pytest.param(lambda r: r[0].pop("ai_info"), "SCHEMA_INVALID", id="missing-ai-info"),
        pytest.param(
            lambda r: r[0]["ai_info"].pop("notes"), "SCHEMA_INVALID", id="ai-info-missing-key"
        ),
        pytest.param(
            lambda r: r[0]["ai_info"].__setitem__("extra", 1),
            "UNKNOWN_FIELD",
            id="ai-info-unknown-key",
        ),
        pytest.param(
            lambda r: r[0]["ai_info"].update({"generated": True, "validated": True}),
            "SCHEMA_INVALID",
            id="ai-generated-without-model",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("status", "approved"), "INVALID_STATUS", id="status-approved"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("status", "bogus"), "INVALID_STATUS", id="status-unknown"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("status", 1), "SCHEMA_INVALID", id="status-not-string"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("total_points", 7.0),
            "POINTS_MISMATCH",
            id="total-not-sum",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("total_points", -1),
            "POINTS_MISMATCH",
            id="total-negative",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][1].__setitem__("id", "sp-03"),
            "POINTS_MISMATCH",
            id="sp-gap",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][1].__setitem__("id", "sp-01"),
            "POINTS_MISMATCH",
            id="sp-duplicate",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("id", "sp-1"),
            "POINTS_MISMATCH",
            id="sp-format",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][1].__setitem__("points", -1),
            "POINTS_MISMATCH",
            id="points-negative",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("points", "2"),
            "SCHEMA_INVALID",
            id="points-string",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("points", True),
            "SCHEMA_INVALID",
            id="points-bool",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("scoring_points", []),
            "SCHEMA_INVALID",
            id="scoring-points-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("scoring_points", {}),
            "SCHEMA_INVALID",
            id="scoring-points-not-array",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].pop("description"),
            "SCHEMA_INVALID",
            id="point-missing-description",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("description", ""),
            "SCHEMA_INVALID",
            id="point-empty-description",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("award_conditions", ""),
            "SCHEMA_INVALID",
            id="point-empty-award",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("extra", 1),
            "UNKNOWN_FIELD",
            id="point-unknown-field",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("deduction_conditions", 1),
            "SCHEMA_INVALID",
            id="point-deduction-type",
        ),
        pytest.param(
            lambda r: r[0]["scoring_points"][0].__setitem__("norm_requirements", 1),
            "SCHEMA_INVALID",
            id="point-norm-type",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("basis_sources", []),
            "SCHEMA_INVALID",
            id="basis-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("basis_sources", [""]),
            "SCHEMA_INVALID",
            id="basis-empty-item",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("basis_sources", "sample_src_self_questions"),
            "SCHEMA_INVALID",
            id="basis-not-array",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("id", "rb-wrong-v1"), "SCHEMA_INVALID", id="id-pattern"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_id", None),
            "SCHEMA_INVALID",
            id="question-id-null",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_id", ""),
            "SCHEMA_INVALID",
            id="question-id-empty",
        ),
        pytest.param(lambda r: r[0].__setitem__("version", 0), "SCHEMA_INVALID", id="version-zero"),
        pytest.param(
            lambda r: r[0].__setitem__("version", 1.0), "SCHEMA_INVALID", id="version-float"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("created_at", ""), "SCHEMA_INVALID", id="created-at-empty"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("updated_at", "yesterday"),
            "SCHEMA_INVALID",
            id="updated-at-invalid",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("created_at", 123), "SCHEMA_INVALID", id="created-at-type"
        ),
        pytest.param(lambda r: r[0].pop("updated_at"), "SCHEMA_INVALID", id="missing-updated-at"),
    ],
)
def test_rubric_rule_violations(
    tmp_path: Path, edit: Callable[[list[dict[str, Any]]], None], expected_code: str
) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(pkg, "rubrics", edit)
    report = _validate(pkg)
    _assert_error(report, expected_code, file=DEFAULT_FILES["rubrics"], line=1)


def test_rubric_duplicate_id(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(pkg, "rubrics", lambda rows: rows.append(json.loads(json.dumps(rows[0]))))
    _edit_manifest(pkg, lambda m: m["counts"].__setitem__("rubrics", 3))
    report = _validate(pkg)
    _assert_error(report, "DUPLICATE_ID", file=DEFAULT_FILES["rubrics"], line=3)


def test_rubric_duplicate_question_version_pair(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit(rows: list[dict[str, Any]]) -> None:
        clone = json.loads(json.dumps(rows[0]))
        # 与 version=1 不一致（id 规则违规），但 (question_id, version) 重复。
        clone["id"] = "rb-sample_q_solution_01-v2"
        rows.append(clone)

    _edit_rows(pkg, "rubrics", edit)
    _edit_manifest(pkg, lambda m: m["counts"].__setitem__("rubrics", 3))
    report = _validate(pkg)
    _assert_error(
        report,
        "DUPLICATE_ID",
        file=DEFAULT_FILES["rubrics"],
        line=3,
        message_contains="(question_id, version)",
    )
    _assert_error(report, "SCHEMA_INVALID", file=DEFAULT_FILES["rubrics"], line=3)


def test_rubric_multi_version_and_ai_generated_are_valid(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["ai_info"] = {
            "generated": True,
            "model": "self-test-model",
            "prompt_version": "prompt-v1",
            "generated_at": "2027-01-14T00:00:00.000+00:00",
            "validated": True,
            "notes": "自建测试：AI 起草后人工复核",
        }
        clone = json.loads(json.dumps(rows[0]))
        clone["id"] = "rb-sample_q_solution_01-v2"
        clone["version"] = 2
        clone["status"] = "pending_review"
        rows.append(clone)

    _edit_rows(pkg, "rubrics", edit)
    _edit_manifest(pkg, lambda m: m["counts"].__setitem__("rubrics", 3))
    code, report = _validate_cli(pkg)
    assert code == 0 and report["ok"] is True and report["counts"]["rubrics"] == 3


# ---------------------------------------------------------------------------
# 坏例：question_types
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("edit", "expected_code"),
    [
        pytest.param(lambda r: r[0].__setitem__("extra", 1), "UNKNOWN_FIELD", id="unknown-field"),
        pytest.param(lambda r: r[0].__setitem__("id", "type-x"), "SCHEMA_INVALID", id="id-prefix"),
        pytest.param(lambda r: r[0].__setitem__("name", ""), "SCHEMA_INVALID", id="empty-name"),
        pytest.param(
            lambda r: r[0].__setitem__("subject", "math"),
            "SCHEMA_INVALID",
            id="subject-mismatch",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("subject", "bogus"),
            "SCHEMA_INVALID",
            id="subject-enum",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("applicable_forms", []),
            "SCHEMA_INVALID",
            id="forms-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("applicable_forms", ["essay"]),
            "SCHEMA_INVALID",
            id="forms-enum",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("knowledge_points", ["sample_kn_displacement"]),
            "SCHEMA_INVALID",
            id="knowledge-too-few",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("knowledge_points", []),
            "SCHEMA_INVALID",
            id="knowledge-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_signals", ["only one signal"]),
            "SCHEMA_INVALID",
            id="signals-too-few",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("thinking_methods", []),
            "SCHEMA_INVALID",
            id="methods-empty",
        ),
        pytest.param(
            lambda r: r[0]["similarity_points"].pop("asking_style"),
            "SCHEMA_INVALID",
            id="similarity-missing-key",
        ),
        pytest.param(
            lambda r: r[0]["similarity_points"].__setitem__("extra", "x"),
            "UNKNOWN_FIELD",
            id="similarity-unknown-key",
        ),
        pytest.param(
            lambda r: r[0]["similarity_points"].__setitem__("common_traps", []),
            "SCHEMA_INVALID",
            id="common-traps-empty",
        ),
        pytest.param(
            lambda r: r[0]["similarity_points"].__setitem__("stem_structure", ""),
            "SCHEMA_INVALID",
            id="similarity-empty-text",
        ),
        pytest.param(
            lambda r: r[0]["similarity_points"].__setitem__("common_traps", "not-a-list"),
            "SCHEMA_INVALID",
            id="common-traps-not-array",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("solution_flow", r[0]["solution_flow"][:2]),
            "SCHEMA_INVALID",
            id="flow-too-short",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][2].__setitem__("step", 4),
            "SCHEMA_INVALID",
            id="flow-step-gap",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][1].__setitem__("step", 1),
            "SCHEMA_INVALID",
            id="flow-step-duplicate",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][0].__setitem__("step", 0),
            "SCHEMA_INVALID",
            id="flow-step-zero",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][0].__setitem__("action", ""),
            "SCHEMA_INVALID",
            id="flow-empty-action",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][0].__setitem__("basis", ""),
            "SCHEMA_INVALID",
            id="flow-empty-basis",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][0].__setitem__("pitfall", 1),
            "SCHEMA_INVALID",
            id="flow-pitfall-type",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][0].pop("basis"),
            "SCHEMA_INVALID",
            id="flow-missing-basis",
        ),
        pytest.param(
            lambda r: r[0]["solution_flow"][0].__setitem__("extra", 1),
            "UNKNOWN_FIELD",
            id="flow-unknown-field",
        ),
        pytest.param(
            lambda r: r[0]["pitfalls_and_norms"].__setitem__("common_mistakes", []),
            "SCHEMA_INVALID",
            id="common-mistakes-empty",
        ),
        pytest.param(
            lambda r: r[0]["pitfalls_and_norms"].__setitem__("normative_requirements", []),
            "SCHEMA_INVALID",
            id="norms-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("difficulty_range", {"min": "medium", "max": "basic"}),
            "SCHEMA_INVALID",
            id="difficulty-reversed",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("difficulty_range", {"min": "basic", "max": "insane"}),
            "SCHEMA_INVALID",
            id="difficulty-enum",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("exam_frequency", "often"),
            "SCHEMA_INVALID",
            id="exam-frequency-enum",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("typical_question_ids", []),
            "SCHEMA_INVALID",
            id="typical-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("sources", []), "SCHEMA_INVALID", id="sources-empty"
        ),
        pytest.param(
            lambda r: r[0].__setitem__("status", "approved"),
            "INVALID_STATUS",
            id="status-approved",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("status", "archived"), "INVALID_STATUS", id="status-archived"
        ),
        pytest.param(lambda r: r[0].__setitem__("version", 0), "SCHEMA_INVALID", id="version-zero"),
        pytest.param(lambda r: r[0].pop("ai_info"), "SCHEMA_INVALID", id="missing-ai-info"),
        pytest.param(
            lambda r: r[0]["ai_info"].update({"generated": True}),
            "SCHEMA_INVALID",
            id="ai-generated-without-model",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("created_at", ""), "SCHEMA_INVALID", id="created-at-empty"
        ),
        pytest.param(lambda r: r[0].pop("updated_at"), "SCHEMA_INVALID", id="missing-updated-at"),
    ],
)
def test_question_type_rule_violations(
    tmp_path: Path, edit: Callable[[list[dict[str, Any]]], None], expected_code: str
) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(pkg, "question_types", edit)
    report = _validate(pkg)
    _assert_error(report, expected_code, file=DEFAULT_FILES["question_types"], line=1)


def test_question_type_duplicate_id(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit(rows: list[dict[str, Any]]) -> None:
        clone = json.loads(json.dumps(rows[0]))
        clone["name"] = rows[0]["name"] + "（重复 id）"
        rows.append(clone)

    _edit_rows(pkg, "question_types", edit)
    _edit_manifest(pkg, lambda m: m["counts"].__setitem__("question_types", 2))
    report = _validate(pkg)
    _assert_error(
        report,
        "DUPLICATE_ID",
        file=DEFAULT_FILES["question_types"],
        line=2,
        message_contains="'id'",
    )


def test_question_type_duplicate_name(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit(rows: list[dict[str, Any]]) -> None:
        clone = json.loads(json.dumps(rows[0]))
        clone["id"] = "qt-sample-phy-uniform-accel-solution-copy"
        rows.append(clone)

    _edit_rows(pkg, "question_types", edit)
    _edit_manifest(pkg, lambda m: m["counts"].__setitem__("question_types", 2))
    report = _validate(pkg)
    _assert_error(
        report,
        "DUPLICATE_ID",
        file=DEFAULT_FILES["question_types"],
        line=2,
        message_contains="'name'",
    )


def test_question_type_subject_and_difficulty_edge_cases(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_types",
        lambda rows: rows[0].__setitem__("difficulty_range", {"min": "medium", "max": "medium"}),
    )
    code, report = _validate_cli(pkg)
    assert code == 0 and report["ok"] is True
    # manifest.subject=math 时，题型卡 subject 为 physics 或 math 均允许。
    _edit_manifest(pkg, lambda m: m.__setitem__("subject", "math"))
    code, report = _validate_cli(pkg)
    assert code == 0 and report["ok"] is True
    _edit_rows(pkg, "question_types", lambda rows: rows[0].__setitem__("subject", "math"))
    code, report = _validate_cli(pkg)
    assert code == 0 and report["ok"] is True
    _edit_rows(pkg, "question_types", lambda rows: rows[0].__setitem__("subject", "chemistry"))
    report = _validate(pkg)
    _assert_error(report, "SCHEMA_INVALID", file=DEFAULT_FILES["question_types"], line=1)


# ---------------------------------------------------------------------------
# 坏例：question_links（包内规则）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("edit", "expected_code"),
    [
        pytest.param(lambda r: r[0].__setitem__("extra", 1), "UNKNOWN_FIELD", id="unknown-field"),
        pytest.param(lambda r: r[0].pop("rubric_id"), "SCHEMA_INVALID", id="missing-rubric-id"),
        pytest.param(
            lambda r: r[0].__setitem__("question_types", SAMPLE_TYPE_ID),
            "SCHEMA_INVALID",
            id="types-not-array",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_types", [SAMPLE_TYPE_ID, 1]),
            "SCHEMA_INVALID",
            id="types-item-not-string",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_types", [""]),
            "SCHEMA_INVALID",
            id="types-item-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_id", ""),
            "SCHEMA_INVALID",
            id="question-id-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("rubric_id", ""),
            "SCHEMA_INVALID",
            id="rubric-id-empty",
        ),
        pytest.param(
            lambda r: r[0].__setitem__("question_id", 1),
            "SCHEMA_INVALID",
            id="question-id-type",
        ),
    ],
)
def test_question_link_rule_violations(
    tmp_path: Path, edit: Callable[[list[dict[str, Any]]], None], expected_code: str
) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(pkg, "question_links", edit)
    report = _validate(pkg)
    _assert_error(report, expected_code, file=DEFAULT_FILES["question_links"], line=1)


def test_question_link_duplicate_question_id(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit(rows: list[dict[str, Any]]) -> None:
        rows[1]["question_id"] = rows[0]["question_id"]
        rows[1]["rubric_id"] = rows[0]["rubric_id"]

    _edit_rows(pkg, "question_links", edit)
    report = _validate(pkg)
    _assert_error(report, "DUPLICATE_ID", file=DEFAULT_FILES["question_links"], line=2)


def test_question_link_rubric_not_in_package(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg, "question_links", lambda rows: rows[0].__setitem__("rubric_id", "rb-missing-v1")
    )
    report = _validate(pkg)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_links"],
        line=1,
        message_contains="does not reference a rubric",
    )


def test_question_link_rubric_bound_to_other_question(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_links",
        lambda rows: rows[1].__setitem__("rubric_id", rows[0]["rubric_id"]),
    )
    report = _validate(pkg)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_links"],
        line=2,
        message_contains="different question_id",
    )


# ---------------------------------------------------------------------------
# 坏例：--db 引用校验（存在、approved、冲突）
# ---------------------------------------------------------------------------


def test_db_rubric_question_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit_rubrics(rows: list[dict[str, Any]]) -> None:
        rows[0]["question_id"] = "sample_q_missing"
        rows[0]["id"] = "rb-sample_q_missing-v1"

    def edit_links(rows: list[dict[str, Any]]) -> None:
        rows[0]["question_id"] = "sample_q_missing"
        rows[0]["rubric_id"] = "rb-sample_q_missing-v1"

    _edit_rows(pkg, "rubrics", edit_rubrics)
    _edit_rows(pkg, "question_links", edit_links)
    report = _validate(pkg, approved_db)
    assert report["db_checked"] is True
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["rubrics"],
        line=1,
        message_contains="'question_id'",
    )
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_links"],
        line=1,
        message_contains="'question_id'",
    )


def test_db_rubric_question_not_approved(tmp_path: Path, draft_db: Path) -> None:
    code, report = _validate_cli(SAMPLE_CONTENT_DIR, draft_db)
    assert code == 1 and report["ok"] is False and report["db_checked"] is True
    for line in (1, 2):
        _assert_error(report, "TARGET_NOT_APPROVED", file=DEFAULT_FILES["rubrics"], line=line)
    _assert_error(report, "TARGET_NOT_APPROVED", file=DEFAULT_FILES["question_types"], line=1)
    for line in (1, 2):
        _assert_error(
            report, "TARGET_NOT_APPROVED", file=DEFAULT_FILES["question_links"], line=line
        )
    # 未 approved 的题：导入同样被拒，且不写库。
    before = _db_fingerprint(draft_db)
    code, result = _import_cli(SAMPLE_CONTENT_DIR, draft_db)
    assert code == 1 and result["ok"] is False
    assert "TARGET_NOT_APPROVED" in _error_codes(result)
    assert _db_fingerprint(draft_db) == before


def test_db_basis_source_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(pkg, "rubrics", lambda rows: rows[0]["basis_sources"].append("sample_src_missing"))
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["rubrics"],
        line=1,
        message_contains="basis_sources[1]",
    )


def test_db_question_type_knowledge_point_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_types",
        lambda rows: rows[0]["knowledge_points"].append("sample_kn_missing"),
    )
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_types"],
        line=1,
        message_contains="knowledge_points[2]",
    )


def test_db_typical_question_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_types",
        lambda rows: rows[0]["typical_question_ids"].append("sample_q_missing"),
    )
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_types"],
        line=1,
        message_contains="typical_question_ids[2]",
    )


def test_db_typical_question_not_approved(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_types",
        lambda rows: rows[0]["typical_question_ids"].append("sample_q_choice_01"),
    )
    _execute(
        approved_db, "UPDATE questions SET status = ? WHERE id = ?", ("draft", "sample_q_choice_01")
    )
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "TARGET_NOT_APPROVED",
        file=DEFAULT_FILES["question_types"],
        line=1,
        message_contains="typical_question_ids[2]",
    )


def test_db_question_type_source_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_types",
        lambda rows: rows[0]["sources"].append("sample_src_missing"),
    )
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_types"],
        line=1,
        message_contains="sources[2]",
    )


def test_db_link_question_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)

    def edit_rubrics(rows: list[dict[str, Any]]) -> None:
        rows[1]["question_id"] = "sample_q_missing"
        rows[1]["id"] = "rb-sample_q_missing-v1"

    def edit_links(rows: list[dict[str, Any]]) -> None:
        rows[1]["question_id"] = "sample_q_missing"
        rows[1]["rubric_id"] = "rb-sample_q_missing-v1"

    _edit_rows(pkg, "rubrics", edit_rubrics)
    _edit_rows(pkg, "question_links", edit_links)
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_links"],
        line=2,
        message_contains="'question_id'",
    )


def test_db_link_question_not_approved(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _execute(
        approved_db,
        "UPDATE questions SET status = ? WHERE id = ?",
        ("draft", "sample_q_experiment_01"),
    )
    before = _db_fingerprint(approved_db)
    report = _validate(pkg, approved_db)
    _assert_error(report, "TARGET_NOT_APPROVED", file=DEFAULT_FILES["question_links"], line=2)
    _assert_error(report, "TARGET_NOT_APPROVED", file=DEFAULT_FILES["rubrics"], line=2)
    _assert_error(report, "TARGET_NOT_APPROVED", file=DEFAULT_FILES["question_types"], line=1)
    code, result = _import_cli(pkg, approved_db)
    assert code == 1 and result["ok"] is False
    assert "TARGET_NOT_APPROVED" in _error_codes(result)
    assert _db_fingerprint(approved_db) == before
    assert _readonly_counts(approved_db)["rubrics"] == 0


def test_db_link_question_type_missing(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    _edit_rows(
        pkg,
        "question_links",
        lambda rows: rows[0]["question_types"].append("qt-not-exist-anywhere"),
    )
    report = _validate(pkg, approved_db)
    _assert_error(
        report,
        "BROKEN_REF",
        file=DEFAULT_FILES["question_links"],
        line=1,
        message_contains="question_types[1]",
    )
    # 无 --db 时只做包内校验：不在本包的题型卡可能来自目标库，不报错。
    report_without_db = _validate(pkg)
    assert report_without_db["ok"] is True and report_without_db["db_checked"] is False


def test_db_link_existing_rubric_conflict(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    other = {"rubric_id": "rb-other-v1", "total_points": 3.0, "scoring_points": []}
    _execute(
        approved_db,
        "UPDATE questions SET rubric = ? WHERE id = ?",
        (json.dumps(other, ensure_ascii=False), "sample_q_solution_01"),
    )
    before = _db_fingerprint(approved_db)
    report = _validate(pkg, approved_db)
    assert _error_codes(report) == {"CONFLICT_EXISTING_RUBRIC"}
    _assert_error(report, "CONFLICT_EXISTING_RUBRIC", file=DEFAULT_FILES["question_links"], line=1)
    code, result = _import_cli(pkg, approved_db)
    assert code == 1 and result["ok"] is False
    assert _error_codes(result) == {"CONFLICT_EXISTING_RUBRIC"}
    _assert_error(result, "CONFLICT_EXISTING_RUBRIC", file=DEFAULT_FILES["question_links"], line=1)
    assert _db_fingerprint(approved_db) == before
    assert _readonly_counts(approved_db)["rubrics"] == 0


def test_db_conflict_existing_rubric_row(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["ok"] is True

    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["scoring_points"][1]["points"] = 5.0
        rows[0]["total_points"] = 7.0

    _edit_rows(pkg, "rubrics", edit)
    before = _db_fingerprint(approved_db)
    code, report = _validate_cli(pkg, approved_db)
    assert code == 1 and report["ok"] is False
    assert _error_codes(report) == {"CONFLICT_EXISTING_ROW"}
    _assert_error(report, "CONFLICT_EXISTING_ROW", file=DEFAULT_FILES["rubrics"], line=1)
    code, result = _import_cli(pkg, approved_db)
    assert code == 1 and result["ok"] is False
    assert _error_codes(result) == {"CONFLICT_EXISTING_ROW"}
    assert _db_fingerprint(approved_db) == before


def test_db_conflict_existing_question_type_row(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["ok"] is True
    _set_fields(pkg, "question_types", 0, exam_frequency="high")
    before = _db_fingerprint(approved_db)
    report = _validate(pkg, approved_db)
    assert _error_codes(report) == {"CONFLICT_EXISTING_ROW"}
    _assert_error(report, "CONFLICT_EXISTING_ROW", file=DEFAULT_FILES["question_types"], line=1)
    code, result = _import_cli(pkg, approved_db)
    assert code == 1 and result["ok"] is False
    assert _error_codes(result) == {"CONFLICT_EXISTING_ROW"}
    assert _db_fingerprint(approved_db) == before


def test_db_idempotent_ignores_json_key_order(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["ok"] is True
    conn = sqlite3.connect(approved_db)
    try:
        row = conn.execute(
            "SELECT ai_info FROM question_types WHERE id = ?", (SAMPLE_TYPE_ID,)
        ).fetchone()
        parsed = json.loads(row[0])
        reordered = {key: parsed[key] for key in reversed(list(parsed))}
        conn.execute(
            "UPDATE question_types SET ai_info = ? WHERE id = ?",
            (json.dumps(reordered, ensure_ascii=False), SAMPLE_TYPE_ID),
        )
        conn.commit()
    finally:
        conn.close()
    code, report = _validate_cli(pkg, approved_db)
    assert code == 0 and report["ok"] is True
    code, report = _import_cli(pkg, approved_db)
    assert code == 0 and report["updated_questions"] == 0
    assert report["skipped"] == FULL_SKIPPED and report["imported"] == EMPTY_IMPORTED


def test_incremental_import_adds_new_link_and_skips_existing(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["updated_questions"] == 2

    def add_rubric(rows: list[dict[str, Any]]) -> None:
        clone = json.loads(json.dumps(rows[0]))
        clone["question_id"] = "sample_q_choice_01"
        clone["id"] = "rb-sample_q_choice_01-v1"
        rows.append(clone)

    def add_link(rows: list[dict[str, Any]]) -> None:
        rows.append(
            {
                "question_id": "sample_q_choice_01",
                "rubric_id": "rb-sample_q_choice_01-v1",
                "question_types": [SAMPLE_TYPE_ID],
            }
        )

    _edit_rows(pkg, "rubrics", add_rubric)
    _edit_rows(pkg, "question_links", add_link)
    _edit_manifest(pkg, lambda m: m["counts"].update(rubrics=3, question_links=3))
    before_questions = _questions(approved_db)
    code, report = _import_cli(pkg, approved_db)
    assert code == 0
    assert report == {
        "ok": True,
        "dry_run": False,
        "imported": {"rubrics": 1, "question_types": 0, "question_links": 1, "audit_logs": 1},
        "skipped": {"rubrics": 2, "question_types": 1, "question_links": 2},
        "updated_questions": 1,
    }
    after_questions = _questions(approved_db)
    old = before_questions["sample_q_choice_01"]
    new = after_questions["sample_q_choice_01"]
    assert new["rubric"]["rubric_id"] == "rb-sample_q_choice_01-v1"
    assert new["question_types"] == [SAMPLE_TYPE_ID]
    assert new["version"] == old["version"] + 1
    assert new["content_hash"] == old["content_hash"]
    assert new["status"] == old["status"] == "approved"
    for column in ("stem", "options", "answer", "analysis", "created_at"):
        assert new[column] == old[column], column
    for qid in LINKED_QUESTION_IDS:
        assert after_questions[qid] == before_questions[qid]
    logs = [log for log in _audit_rows(approved_db) if log["action"] == "link_content"]
    assert len(logs) == 3
    choice_log = [log for log in logs if log["target_id"] == "sample_q_choice_01"]
    assert len(choice_log) == 1
    assert choice_log[0]["target_version"] == new["version"]
    assert choice_log[0]["details"] == {
        "rubric_id": "rb-sample_q_choice_01-v1",
        "question_types": [SAMPLE_TYPE_ID],
    }


def test_same_rubric_with_different_question_types_updates_question(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    code, first = _import_cli(pkg, approved_db)
    assert code == 0 and first["ok"] is True
    _edit_rows(pkg, "question_links", lambda rows: rows[0].__setitem__("question_types", []))
    before_questions = _questions(approved_db)
    code, report = _import_cli(pkg, approved_db)
    assert code == 0
    assert report == {
        "ok": True,
        "dry_run": False,
        "imported": {"rubrics": 0, "question_types": 0, "question_links": 1, "audit_logs": 1},
        "skipped": {"rubrics": 2, "question_types": 1, "question_links": 1},
        "updated_questions": 1,
    }
    after_questions = _questions(approved_db)
    assert after_questions["sample_q_solution_01"]["question_types"] == []
    assert (
        after_questions["sample_q_solution_01"]["version"]
        == before_questions["sample_q_solution_01"]["version"] + 1
    )
    assert (
        after_questions["sample_q_solution_01"]["rubric"]
        == before_questions["sample_q_solution_01"]["rubric"]
    )
    assert after_questions["sample_q_experiment_01"] == before_questions["sample_q_experiment_01"]


# ---------------------------------------------------------------------------
# 事务回滚与导入后断言
# ---------------------------------------------------------------------------


def test_transaction_rolls_back_when_question_type_conflicts_after_validation(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    loaded = validate_content_pack.load_package(pkg, db_path=approved_db)
    assert loaded.ok and loaded.db_checked
    # 校验通过后、导入前，库里出现同 id 不同内容的 question_type（模拟并发写入）。
    conflicting = json.loads(json.dumps(_read_jsonl(pkg / DEFAULT_FILES["question_types"])[0]))
    conflicting["exam_frequency"] = "high"
    conn = sqlite3.connect(approved_db)
    try:
        _insert_row(conn, "question_types", conflicting)
        conn.commit()
    finally:
        conn.close()
    before_counts = _readonly_counts(approved_db)
    before_questions = _questions(approved_db)
    assert before_counts["rubrics"] == 0 and before_counts["question_types"] == 1
    with pytest.raises(import_content_pack.ImportFailure) as excinfo:
        import_content_pack.run_import(loaded, approved_db)
    assert excinfo.value.code == "CONFLICT_EXISTING_ROW"
    assert excinfo.value.file == DEFAULT_FILES["question_types"] and excinfo.value.line == 1
    after_counts = _readonly_counts(approved_db)
    assert after_counts["rubrics"] == 0  # 先写入的 rubrics 也随事务回滚
    assert after_counts["question_types"] == 1
    assert after_counts["audit_logs"] == before_counts["audit_logs"] == 6
    assert _questions(approved_db) == before_questions


def test_transaction_rolls_back_when_linked_question_not_approved_after_validation(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    loaded = validate_content_pack.load_package(pkg, db_path=approved_db)
    assert loaded.ok
    _execute(
        approved_db,
        "UPDATE questions SET status = ? WHERE id = ?",
        ("pending_review", "sample_q_experiment_01"),
    )
    before = _db_fingerprint(approved_db)
    with pytest.raises(import_content_pack.ImportFailure) as excinfo:
        import_content_pack.run_import(loaded, approved_db)
    assert excinfo.value.code == "TARGET_NOT_APPROVED"
    assert excinfo.value.file == DEFAULT_FILES["question_links"] and excinfo.value.line == 2
    assert _db_fingerprint(approved_db) == before
    assert _readonly_counts(approved_db)["rubrics"] == 0


def test_transaction_rolls_back_when_rubric_id_conflicts_after_validation(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    loaded = validate_content_pack.load_package(pkg, db_path=approved_db)
    assert loaded.ok
    other = {"rubric_id": "rb-other-v1", "total_points": 3.0, "scoring_points": []}
    _execute(
        approved_db,
        "UPDATE questions SET rubric = ? WHERE id = ?",
        (json.dumps(other, ensure_ascii=False), "sample_q_experiment_01"),
    )
    before = _db_fingerprint(approved_db)
    with pytest.raises(import_content_pack.ImportFailure) as excinfo:
        import_content_pack.run_import(loaded, approved_db)
    assert excinfo.value.code == "CONFLICT_EXISTING_RUBRIC"
    assert excinfo.value.file == DEFAULT_FILES["question_links"] and excinfo.value.line == 2
    assert _db_fingerprint(approved_db) == before
    assert _readonly_counts(approved_db)["rubrics"] == 0


def test_transaction_rolls_back_when_rubric_row_conflicts_after_validation(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    loaded = validate_content_pack.load_package(pkg, db_path=approved_db)
    assert loaded.ok
    conflicting = json.loads(json.dumps(_read_jsonl(pkg / DEFAULT_FILES["rubrics"])[0]))
    conflicting["scoring_points"][1]["points"] = 5.0
    conflicting["total_points"] = 7.0
    conn = sqlite3.connect(approved_db)
    try:
        _insert_row(conn, "rubrics", conflicting)
        conn.commit()
    finally:
        conn.close()
    before_counts = _readonly_counts(approved_db)
    before_questions = _questions(approved_db)
    assert before_counts["rubrics"] == 1
    with pytest.raises(import_content_pack.ImportFailure) as excinfo:
        import_content_pack.run_import(loaded, approved_db)
    assert excinfo.value.code == "CONFLICT_EXISTING_ROW"
    assert excinfo.value.file == DEFAULT_FILES["rubrics"] and excinfo.value.line == 1
    assert _readonly_counts(approved_db) == before_counts
    assert _questions(approved_db) == before_questions


def test_post_import_assertion_failure_rolls_back(tmp_path: Path, approved_db: Path) -> None:
    pkg = _copy_pack(tmp_path)
    loaded = validate_content_pack.load_package(pkg, db_path=approved_db)
    assert loaded.ok
    before_questions = _questions(approved_db)
    conn = sqlite3.connect(approved_db)
    try:
        zeros = "0" * 64
        conn.execute(
            "CREATE TRIGGER tamper_content_hash AFTER UPDATE OF rubric ON questions "
            f"BEGIN UPDATE questions SET content_hash = '{zeros}' WHERE id = NEW.id; END"
        )
        conn.commit()
    finally:
        conn.close()
    try:
        with pytest.raises(import_content_pack.ImportFailure) as excinfo:
            import_content_pack.run_import(loaded, approved_db)
        assert excinfo.value.code == "IMPORT_FAILED"
        assert _questions(approved_db) == before_questions
        counts = _readonly_counts(approved_db)
        assert counts["rubrics"] == 0 and counts["question_types"] == 0
        assert counts["audit_logs"] == 6
    finally:
        conn = sqlite3.connect(approved_db)
        try:
            conn.execute("DROP TRIGGER IF EXISTS tamper_content_hash")
            conn.commit()
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# 输出安全：不回显题干/答案/字段值/内部路径/SQL/堆栈
# ---------------------------------------------------------------------------


def test_error_output_never_echoes_question_answer_or_field_values(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    probes = [
        STEM_PROBE,
        ANSWER_PROBE,
        "SECRET_DESCRIPTION_9f3a",
        "SECRET_NOTES_7c1d",
        "SECRET_SOURCE_5b2e",
        "SECRET_QUESTION_ID_2a90",
    ]

    def edit_rubrics(rows: list[dict[str, Any]]) -> None:
        rows[0]["status"] = "approved"
        rows[0]["extra_probe_field"] = probes[2]
        rows[0]["scoring_points"][0]["description"] = probes[2]
        rows[0]["ai_info"]["notes"] = probes[3]
        rows[0]["basis_sources"] = ["sample_src_self_questions", probes[4]]

    _edit_rows(pkg, "rubrics", edit_rubrics)
    _edit_rows(
        pkg,
        "question_types",
        lambda rows: rows[0]["typical_question_ids"].append(probes[5]),
    )
    _edit_manifest(pkg, lambda m: m.__setitem__("name", probes[2]))
    report = _validate(pkg, approved_db)
    assert report["ok"] is False
    assert {"INVALID_STATUS", "UNKNOWN_FIELD", "BROKEN_REF"} <= _error_codes(report)
    text = json.dumps(report, ensure_ascii=False)
    for probe in probes:
        assert probe not in text
    code, result = _import_cli(pkg, approved_db)
    assert code == 1 and result["ok"] is False
    text = json.dumps(result, ensure_ascii=False)
    for probe in probes:
        assert probe not in text
    assert _readonly_counts(approved_db)["rubrics"] == 0


def test_error_messages_do_not_include_field_values(tmp_path: Path) -> None:
    pkg = _copy_pack(tmp_path)
    secret = "SECRET_VALUE_42"
    _edit_rows(pkg, "rubrics", lambda rows: rows[0].__setitem__("status", secret))
    _edit_rows(pkg, "question_types", lambda rows: rows[0].__setitem__("exam_frequency", secret))
    _edit_manifest(pkg, lambda m: m.__setitem__("subject", secret))
    report = _validate(pkg)
    text = json.dumps(report, ensure_ascii=False)
    assert secret not in text
    assert {"INVALID_STATUS", "SCHEMA_INVALID", "MANIFEST_INVALID"} <= _error_codes(report)


def test_error_output_has_no_internal_paths_sql_or_traceback(
    tmp_path: Path, approved_db: Path
) -> None:
    pkg = _copy_pack(tmp_path)
    _set_fields(pkg, "rubrics", 0, status="approved")
    code, report = _import_cli(pkg, approved_db)
    assert code == 1
    text = json.dumps(report, ensure_ascii=False)
    assert str(tmp_path) not in text and str(REPO_ROOT) not in text
    for forbidden in ("Traceback", "SELECT ", "INSERT ", "UPDATE ", "PRAGMA "):
        assert forbidden not in text
