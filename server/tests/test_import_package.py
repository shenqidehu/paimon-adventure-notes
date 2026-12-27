"""TASK-S1-W2-01-D：导入模板（JSON 纯文本 + 题目图像）、校验脚本、通用导入器与自建示例包测试。

全部使用 ``tmp_path``；示例包只读仓库内自建样例 ``shared/import-templates/sample-import``，
不读取 ``corpus/`` 或 ``tools/data_prep/``。覆盖：

- 校验脚本：示例包通过；缺字段/坏枚举/坏类型/断引用/错哈希/缺图/坏 manifest/坏 JSONL 等
  各报错且退出码 1；错误报告不含题目原文。
- 导入器：示例包导入临时 SQLite + 临时资产目录后的各表行数、列清单与 SQL 一致、图像内容寻址
  落盘哈希一致、重复导入幂等、dry-run 不写、坏包退出 1 不落库、同 id 冲突整体回滚并清理
  本次新写的资产文件、``--entities-dir/--root`` 模式、audit_logs 导入。
- 示例数据经服务端 API：创建 sources/nodes/edges/questions（来自示例实体）→ 注册两个用户
  （首个 admin、后续 member）→ member 提交审核、admin 审核 approved →
  ``GET /questions?status=approved`` 可查、审计记录含 submit_review 与 approve。
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import create_app
from app.repositories.questions import compute_content_hash as server_compute_content_hash

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools" / "import_template"
SAMPLE_DIR = REPO_ROOT / "shared" / "import-templates" / "sample-import"
MANIFEST_SCHEMA_PATH = REPO_ROOT / "shared" / "import-templates" / "manifest.schema.json"
VALIDATE_SCRIPT = TOOLS_DIR / "validate_import_package.py"
IMPORT_SCRIPT = TOOLS_DIR / "import_entities.py"

SAMPLE_COUNTS: dict[str, int] = {
    "sources": 3,
    "knowledge_nodes": 4,
    "knowledge_edges": 3,
    "questions": 3,
    "audit_logs": 0,
    "figures": 1,
}
IMPORT_KEYS: tuple[str, ...] = (
    "assets",
    "figures",
    "sources",
    "knowledge_nodes",
    "knowledge_edges",
    "questions",
    "audit_logs",
)
SAMPLE_IMPORTED: dict[str, int] = {
    "assets": 1,
    "figures": 1,
    "sources": 3,
    "knowledge_nodes": 4,
    "knowledge_edges": 3,
    "questions": 3,
    "audit_logs": 0,
}
SAMPLE_SKIPPED: dict[str, int] = {key: 0 for key in IMPORT_KEYS}
EMPTY_STATS: dict[str, int] = {key: 0 for key in IMPORT_KEYS}
PNG_REL = "figures/ticker-tape-sample.png"
STEM_LEAK_PROBE = "初速度为零的匀加速直线运动"
ANSWER_LEAK_PROBE = "0.1 s；1.6 m/s²"


def _load_tool(name: str) -> ModuleType:
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    return importlib.import_module(name)


validate_import_package: ModuleType = _load_tool("validate_import_package")
import_entities: ModuleType = _load_tool("import_entities")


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


def _copy_sample(tmp_path: Path) -> Path:
    dest = tmp_path / "pkg"
    shutil.copytree(SAMPLE_DIR, dest)
    return dest


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    lines = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")


def _edit_jsonl(path: Path, edit: Any) -> None:
    rows = _read_jsonl(path)
    edit(rows)
    _write_jsonl(path, rows)


def _read_manifest(pkg: Path) -> dict[str, Any]:
    return json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))


def _write_manifest(pkg: Path, manifest: dict[str, Any]) -> None:
    (pkg / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )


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
    assert report["ok"] is False
    matches = [
        error
        for error in report["errors"]
        if error["code"] == code
        and (file is None or error["file"] == file)
        and (line is None or error["line"] == line)
        and (message_contains is None or message_contains in error["message"])
    ]
    assert matches, f"expected error {code} (file={file}, line={line}); got {report['errors']}"
    return matches[0]


def _run_import_cli(
    pkg: Path,
    db: Path,
    files: Path,
    *,
    dry_run: bool = False,
    rehash: bool = False,
) -> subprocess.CompletedProcess[str]:
    args = ["--package", str(pkg), "--db", str(db), "--files-dir", str(files)]
    if dry_run:
        args.append("--dry-run")
    if rehash:
        args.append("--rehash")
    return _run_cli(IMPORT_SCRIPT, *args)


def _rows(db: Path, table: str) -> list[sqlite3.Row]:
    assert table in import_entities.TABLE_COLUMNS
    conn = connect(db)
    try:
        return list(conn.execute(f"SELECT * FROM {table} ORDER BY id"))
    finally:
        conn.close()


def _table_counts(db: Path) -> dict[str, int]:
    conn = connect(db)
    try:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in IMPORT_KEYS
        }
    finally:
        conn.close()


def _blob_path(files: Path, sha256: str) -> Path:
    return files / "sha256" / sha256[:2] / sha256


def _json_value(raw: Any) -> Any:
    assert isinstance(raw, str)
    return json.loads(raw)


def _legacy_content_hash(row: dict[str, Any]) -> str:
    """旧版产出脚本口径：stem 用纯文本、没有 question_form（仅用于测试 --rehash 兼容开关）。"""
    payload = {
        "subject": row["subject"],
        "stem": row["stem"]["text"],
        "options": row["options"],
        "answer": row["answer"],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 校验脚本：示例包通过
# ---------------------------------------------------------------------------


def test_sample_package_passes_validation_via_cli() -> None:
    proc = _run_cli(VALIDATE_SCRIPT, str(SAMPLE_DIR))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    assert report == {"ok": True, "errors": [], "counts": SAMPLE_COUNTS}


def test_sample_manifest_matches_json_schema() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(MANIFEST_SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    manifest = _read_manifest(SAMPLE_DIR)
    assert list(validator.iter_errors(manifest)) == []
    # 坏 format_version 与未知顶层字段在 schema 层同样被拒绝
    bad = dict(manifest, format_version="q1-import-v0", extra=1)
    assert list(validator.iter_errors(bad)) != []


def test_sample_package_content_is_self_authored_and_consistent() -> None:
    manifest = _read_manifest(SAMPLE_DIR)
    assert manifest["format_version"] == "q1-import-v1"
    assert manifest["subject"] == "physics"
    questions = _read_jsonl(SAMPLE_DIR / "questions.jsonl")
    assert [row["question_form"] for row in questions] == ["choice", "solution", "experiment"]
    for row in questions:
        payload = {
            "subject": row["subject"],
            "question_form": row["question_form"],
            "stem": row["stem"],
            "options": row["options"],
            "answer": row["answer"],
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        assert row["content_hash"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        assert row["status"] == "draft"
    nodes = _read_jsonl(SAMPLE_DIR / "knowledge_nodes.jsonl")
    assert len(nodes) == 4
    assert sum(1 for node in nodes if node["parent_id"] is None) == 1
    # 子节点故意排在章节点之前，用于验证拓扑排序
    assert nodes[0]["parent_id"] is not None and nodes[-2]["parent_id"] is None
    png = (SAMPLE_DIR / PNG_REL).read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    entry = manifest["figures"][0]
    assert entry["sha256"] == hashlib.sha256(png).hexdigest()
    assert entry["size_bytes"] == len(png)
    assert _read_jsonl(SAMPLE_DIR / "audit_logs.jsonl") == []


# ---------------------------------------------------------------------------
# 校验脚本：实体字段、引用、哈希
# ---------------------------------------------------------------------------


def test_missing_field_reports_error_without_leaking_text(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)

    def _drop_answer(rows: list[dict[str, Any]]) -> None:
        del rows[0]["answer"]

    _edit_jsonl(pkg / "questions.jsonl", _drop_answer)
    proc = _run_cli(VALIDATE_SCRIPT, str(pkg))
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    error = _assert_error(
        report, "MISSING_FIELD", file="questions.jsonl", line=1, message_contains="'answer'"
    )
    assert set(error) == {"file", "line", "code", "message"}
    assert STEM_LEAK_PROBE not in proc.stdout
    assert STEM_LEAK_PROBE not in json.dumps(report, ensure_ascii=False)
    assert ANSWER_LEAK_PROBE not in proc.stdout


def test_unknown_field_and_bad_enum_and_bad_types(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    _edit_jsonl(pkg / "questions.jsonl", lambda rows: rows[0].update({"hint": "extra"}))
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "UNKNOWN_FIELD", file="questions.jsonl", line=1, message_contains="hint")

    pkg = _copy_sample(tmp_path / "enum")
    _edit_jsonl(pkg / "sources.jsonl", lambda rows: rows[0].update({"level": "Z"}))
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "INVALID_VALUE", file="sources.jsonl", line=1, message_contains="level")

    pkg = _copy_sample(tmp_path / "bool_as_int")
    _edit_jsonl(pkg / "knowledge_nodes.jsonl", lambda rows: rows[0].update({"difficulty": True}))
    report = validate_import_package.validate_package(pkg)
    _assert_error(
        report, "INVALID_TYPE", file="knowledge_nodes.jsonl", line=1, message_contains="difficulty"
    )

    pkg = _copy_sample(tmp_path / "range")
    _edit_jsonl(pkg / "knowledge_nodes.jsonl", lambda rows: rows[0].update({"difficulty": 9}))
    report = validate_import_package.validate_package(pkg)
    _assert_error(
        report, "INVALID_VALUE", file="knowledge_nodes.jsonl", line=1, message_contains="difficulty"
    )

    pkg = _copy_sample(tmp_path / "nested")
    _edit_jsonl(pkg / "questions.jsonl", lambda rows: rows[0]["stem"].pop("figure_refs"))
    report = validate_import_package.validate_package(pkg)
    _assert_error(
        report,
        "MISSING_FIELD",
        file="questions.jsonl",
        line=1,
        message_contains="stem.figure_refs",
    )

    pkg = _copy_sample(tmp_path / "nested_step")
    _edit_jsonl(pkg / "questions.jsonl", lambda rows: rows[0]["analysis"]["steps"][0].pop("basis"))
    report = validate_import_package.validate_package(pkg)
    _assert_error(
        report,
        "MISSING_FIELD",
        file="questions.jsonl",
        line=1,
        message_contains="analysis.steps[0].basis",
    )

    pkg = _copy_sample(tmp_path / "figures_unknown")
    _edit_jsonl(pkg / "figures.jsonl", lambda rows: rows[0].update({"asset_id": "ast_forbidden"}))
    report = validate_import_package.validate_package(pkg)
    _assert_error(
        report, "UNKNOWN_FIELD", file="figures.jsonl", line=1, message_contains="asset_id"
    )


@pytest.mark.parametrize(
    ("scenario", "expected_file", "expected_line"),
    [
        ("question_source", "questions.jsonl", 1),
        ("question_knowledge_point", "questions.jsonl", 1),
        ("question_figure_ref", "questions.jsonl", 1),
        ("question_original_image_ref", "questions.jsonl", 1),
        ("edge_from_node", "knowledge_edges.jsonl", 1),
        ("edge_to_node", "knowledge_edges.jsonl", 1),
        ("edge_source", "knowledge_edges.jsonl", 1),
        ("node_parent", "knowledge_nodes.jsonl", 1),
        ("node_source", "knowledge_nodes.jsonl", 1),
    ],
)
def test_broken_references_report_error(
    tmp_path: Path, scenario: str, expected_file: str, expected_line: int
) -> None:
    pkg = _copy_sample(tmp_path)
    if scenario == "question_source":
        _edit_jsonl(
            pkg / "questions.jsonl", lambda rows: rows[0].update({"sources": ["missing_src"]})
        )
    elif scenario == "question_knowledge_point":
        _edit_jsonl(
            pkg / "questions.jsonl",
            lambda rows: rows[0].update({"knowledge_points": ["missing_node"]}),
        )
    elif scenario == "question_figure_ref":
        _edit_jsonl(
            pkg / "questions.jsonl",
            lambda rows: rows[0]["stem"].update({"figure_refs": ["missing_fig"]}),
        )
    elif scenario == "question_original_image_ref":
        _edit_jsonl(
            pkg / "questions.jsonl",
            lambda rows: rows[0].update({"original_image_refs": ["missing_fig"]}),
        )
    elif scenario == "edge_from_node":
        _edit_jsonl(
            pkg / "knowledge_edges.jsonl",
            lambda rows: rows[0].update({"from_node_id": "missing_node"}),
        )
    elif scenario == "edge_to_node":
        _edit_jsonl(
            pkg / "knowledge_edges.jsonl",
            lambda rows: rows[0].update({"to_node_id": "missing_node"}),
        )
    elif scenario == "edge_source":
        _edit_jsonl(
            pkg / "knowledge_edges.jsonl", lambda rows: rows[0].update({"sources": ["missing_src"]})
        )
    elif scenario == "node_parent":
        _edit_jsonl(
            pkg / "knowledge_nodes.jsonl",
            lambda rows: rows[0].update({"parent_id": "missing_parent"}),
        )
    elif scenario == "node_source":
        _edit_jsonl(
            pkg / "knowledge_nodes.jsonl",
            lambda rows: rows[0].update({"sources": ["missing_src"]}),
        )
    else:  # pragma: no cover - 参数表已穷尽
        raise AssertionError(scenario)
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "BROKEN_REF", file=expected_file, line=expected_line)


def test_audit_log_target_must_resolve_for_package_entities(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    audit = {
        "id": "sample_audit_submit_01",
        "target_type": "question",
        "target_id": "sample_q_choice_01",
        "action": "submit_review",
        "submitted_by": "sample-member",
        "reviewed_by": None,
        "decision": "pending",
        "comment": None,
        "details": {"from": "draft", "to": "pending_review"},
        "target_version": 2,
        "created_at": "2027-01-01T00:00:00.000+00:00",
    }
    _write_jsonl(pkg / "audit_logs.jsonl", [audit])
    report = validate_import_package.validate_package(pkg)
    assert report["ok"] is True, report["errors"]
    assert report["counts"]["audit_logs"] == 1

    # 其余 target_type 不要求在包内闭合
    other = dict(audit, id="sample_audit_other_01", target_type="other", target_id="external_ref")
    _write_jsonl(pkg / "audit_logs.jsonl", [audit, other])
    assert validate_import_package.validate_package(pkg)["ok"] is True

    # 包内实体类型断引用 → BROKEN_REF
    broken = dict(audit, id="sample_audit_broken_01", target_id="missing_question")
    _write_jsonl(pkg / "audit_logs.jsonl", [audit, broken])
    report = validate_import_package.validate_package(pkg)
    _assert_error(
        report, "BROKEN_REF", file="audit_logs.jsonl", line=2, message_contains="target_id"
    )


def test_content_hash_mismatch_reports_error(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    _edit_jsonl(pkg / "questions.jsonl", lambda rows: rows[0].update({"content_hash": "0" * 64}))
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "CONTENT_HASH_MISMATCH", file="questions.jsonl", line=1)

    # 改哈希输入字段但保留旧哈希 → 同样不一致；改非哈希字段仍通过
    pkg2 = _copy_sample(tmp_path / "answer_changed")
    _edit_jsonl(pkg2 / "questions.jsonl", lambda rows: rows[0].update({"answer": "D"}))
    report2 = validate_import_package.validate_package(pkg2)
    _assert_error(report2, "CONTENT_HASH_MISMATCH", file="questions.jsonl", line=1)

    pkg3 = _copy_sample(tmp_path / "non_hash_changed")
    _edit_jsonl(pkg3 / "questions.jsonl", lambda rows: rows[0].update({"difficulty": "extension"}))
    report3 = validate_import_package.validate_package(pkg3)
    assert report3["ok"] is True, report3["errors"]


def test_duplicate_ids_edges_self_loop_and_parent_cycle(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path / "dup_id")
    _edit_jsonl(pkg / "sources.jsonl", lambda rows: rows.append(dict(rows[0])))
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "DUPLICATE_ID", file="sources.jsonl", line=4, message_contains="id")

    pkg = _copy_sample(tmp_path / "dup_edge")
    _edit_jsonl(
        pkg / "knowledge_edges.jsonl",
        lambda rows: rows.append(dict(rows[0], id="sample_ke_duplicate")),
    )
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "DUPLICATE_EDGE", file="knowledge_edges.jsonl", line=4)

    pkg = _copy_sample(tmp_path / "self_loop")
    _edit_jsonl(
        pkg / "knowledge_edges.jsonl",
        lambda rows: rows[0].update({"to_node_id": rows[0]["from_node_id"]}),
    )
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "SELF_LOOP_EDGE", file="knowledge_edges.jsonl", line=1)

    pkg = _copy_sample(tmp_path / "cycle")
    _edit_jsonl(
        pkg / "knowledge_nodes.jsonl",
        lambda rows: rows[2].update({"parent_id": "sample_kn_uniform_accel"}),
    )
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "PARENT_CYCLE", file="knowledge_nodes.jsonl", line=1)
    _assert_error(report, "PARENT_CYCLE", file="knowledge_nodes.jsonl", line=3)


def test_jsonl_syntax_errors(tmp_path: Path) -> None:
    cases = {
        "INVALID_JSON": '{"id": "broken"',
        "INVALID_OBJECT": "[1, 2, 3]",
        "DUPLICATE_KEY": '{"id": "dup_key_1", "id": "dup_key_2"}',
    }
    for code, bad_line in cases.items():
        pkg = _copy_sample(tmp_path / code)
        path = pkg / "sources.jsonl"
        path.write_text(
            path.read_text(encoding="utf-8") + bad_line + "\n", encoding="utf-8", newline="\n"
        )
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, code, file="sources.jsonl", line=4)
        assert report["counts"]["sources"] == 3

    # NaN/Infinity 不是合法 JSON
    pkg = _copy_sample(tmp_path / "nan")
    path = pkg / "sources.jsonl"
    path.write_text(
        path.read_text(encoding="utf-8") + '{"id": "nan_case", "x": NaN}\n',
        encoding="utf-8",
        newline="\n",
    )
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "INVALID_JSON", file="sources.jsonl", line=4)

    # 空行跳过
    pkg = _copy_sample(tmp_path / "blank_lines")
    path = pkg / "sources.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + "\n   \n", encoding="utf-8", newline="\n")
    assert validate_import_package.validate_package(pkg)["ok"] is True


# ---------------------------------------------------------------------------
# 校验脚本：manifest 与图像
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "scenario",
    [
        "missing_manifest",
        "bad_json",
        "not_object",
        "missing_format_version",
        "bad_format_version",
        "missing_name",
        "bad_subject",
        "missing_entities",
        "missing_entity_key",
        "entity_file_missing",
        "entity_path_traversal",
        "unknown_top_field",
        "unknown_entity_key",
    ],
)
def test_bad_manifest_reports_error(tmp_path: Path, scenario: str) -> None:
    pkg = _copy_sample(tmp_path)
    manifest = _read_manifest(pkg)
    expected_code: str
    if scenario == "missing_manifest":
        (pkg / "manifest.json").unlink()
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "MANIFEST_MISSING", file="manifest.json")
        return
    if scenario == "bad_json":
        (pkg / "manifest.json").write_text("{not json", encoding="utf-8")
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "MANIFEST_INVALID_JSON", file="manifest.json")
        return
    if scenario == "not_object":
        (pkg / "manifest.json").write_text("[1, 2]", encoding="utf-8")
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "MANIFEST_NOT_OBJECT", file="manifest.json")
        return
    if scenario == "missing_format_version":
        del manifest["format_version"]
        expected_code = "MISSING_FIELD"
    elif scenario == "bad_format_version":
        manifest["format_version"] = "q1-import-v0"
        expected_code = "UNSUPPORTED_FORMAT_VERSION"
    elif scenario == "missing_name":
        del manifest["name"]
        expected_code = "MISSING_FIELD"
    elif scenario == "bad_subject":
        manifest["subject"] = "astrology"
        expected_code = "INVALID_VALUE"
    elif scenario == "missing_entities":
        del manifest["entities"]
        expected_code = "MISSING_FIELD"
    elif scenario == "missing_entity_key":
        del manifest["entities"]["sources"]
        expected_code = "MISSING_FIELD"
    elif scenario == "entity_file_missing":
        manifest["entities"]["sources"] = "missing_sources.jsonl"
        expected_code = "ENTITY_FILE_MISSING"
    elif scenario == "entity_path_traversal":
        manifest["entities"]["sources"] = "../outside.jsonl"
        expected_code = "INVALID_PATH"
    elif scenario == "unknown_top_field":
        manifest["extra"] = True
        expected_code = "UNKNOWN_FIELD"
    elif scenario == "unknown_entity_key":
        manifest["entities"]["rubrics"] = "rubrics.jsonl"
        expected_code = "UNKNOWN_FIELD"
    else:  # pragma: no cover
        raise AssertionError(scenario)
    _write_manifest(pkg, manifest)
    report = validate_import_package.validate_package(pkg)
    if expected_code == "ENTITY_FILE_MISSING":
        _assert_error(report, expected_code, file="missing_sources.jsonl")
    else:
        _assert_error(report, expected_code, file="manifest.json")
        assert report["errors"], report


@pytest.mark.parametrize("scenario", ["bad_enum", "broken_ref", "wrong_hash", "bad_manifest"])
def test_validation_cli_exits_1_for_error_kinds(tmp_path: Path, scenario: str) -> None:
    pkg = _copy_sample(tmp_path)
    if scenario == "bad_enum":
        _edit_jsonl(pkg / "sources.jsonl", lambda rows: rows[0].update({"level": "Z"}))
        expected_code = "INVALID_VALUE"
    elif scenario == "broken_ref":
        _edit_jsonl(
            pkg / "knowledge_edges.jsonl",
            lambda rows: rows[0].update({"to_node_id": "missing_node"}),
        )
        expected_code = "BROKEN_REF"
    elif scenario == "wrong_hash":
        _edit_jsonl(
            pkg / "questions.jsonl", lambda rows: rows[0].update({"content_hash": "f" * 64})
        )
        expected_code = "CONTENT_HASH_MISMATCH"
    elif scenario == "bad_manifest":
        manifest = _read_manifest(pkg)
        manifest["format_version"] = "q1-import-v0"
        _write_manifest(pkg, manifest)
        expected_code = "UNSUPPORTED_FORMAT_VERSION"
    else:  # pragma: no cover
        raise AssertionError(scenario)
    proc = _run_cli(VALIDATE_SCRIPT, str(pkg))
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    assert expected_code in _error_codes(report)
    assert STEM_LEAK_PROBE not in proc.stdout


def test_missing_figure_file_reports_error(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    (pkg / PNG_REL).unlink()
    proc = _run_cli(VALIDATE_SCRIPT, str(pkg))
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    _assert_error(report, "FIGURE_FILE_MISSING", file="figures.jsonl", line=1)
    _assert_error(report, "FIGURE_FILE_MISSING", file="manifest.json", line=0)


@pytest.mark.parametrize(
    "scenario",
    [
        "empty_file",
        "wrong_sha256",
        "wrong_size",
        "wrong_media_type",
        "image_path_traversal",
        "unsupported_extension",
        "manifest_figure_unknown",
        "file_mismatch",
    ],
)
def test_figure_integrity_errors(tmp_path: Path, scenario: str) -> None:
    pkg = _copy_sample(tmp_path)
    manifest = _read_manifest(pkg)
    png_path = pkg / PNG_REL
    png_bytes = png_path.read_bytes()
    if scenario == "empty_file":
        png_path.write_bytes(b"")
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "FIGURE_FILE_EMPTY", file="figures.jsonl", line=1)
        _assert_error(report, "FIGURE_FILE_EMPTY", file="manifest.json", line=0)
    elif scenario == "wrong_sha256":
        manifest["figures"][0]["sha256"] = "0" * 64
        _write_manifest(pkg, manifest)
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "FIGURE_SHA256_MISMATCH", file="figures.jsonl", line=1)
        _assert_error(report, "FIGURE_SHA256_MISMATCH", file="manifest.json", line=0)
    elif scenario == "wrong_size":
        manifest["figures"][0]["size_bytes"] = len(png_bytes) + 1
        _write_manifest(pkg, manifest)
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "FIGURE_SIZE_MISMATCH", file="figures.jsonl", line=1)
        _assert_error(report, "FIGURE_SIZE_MISMATCH", file="manifest.json", line=0)
    elif scenario == "wrong_media_type":
        manifest["figures"][0]["media_type"] = "image/jpeg"
        _write_manifest(pkg, manifest)
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "FIGURE_TYPE_MISMATCH", file="figures.jsonl", line=1)
        _assert_error(report, "FIGURE_TYPE_MISMATCH", file="manifest.json", line=0)
    elif scenario == "image_path_traversal":
        _edit_jsonl(
            pkg / "figures.jsonl",
            lambda rows: rows[0].update({"image_file": "../escape.png"}),
        )
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "INVALID_PATH", file="figures.jsonl", line=1)
    elif scenario == "unsupported_extension":
        other = pkg / "figures" / "ticker.bmp"
        other.write_bytes(png_bytes)
        _edit_jsonl(
            pkg / "figures.jsonl", lambda rows: rows[0].update({"image_file": "figures/ticker.bmp"})
        )
        manifest["figures"][0]["file"] = "figures/ticker.bmp"
        _write_manifest(pkg, manifest)
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "FIGURE_TYPE_UNSUPPORTED", file="figures.jsonl", line=1)
        _assert_error(report, "FIGURE_TYPE_UNSUPPORTED", file="manifest.json", line=0)
    elif scenario == "manifest_figure_unknown":
        ghost = dict(manifest["figures"][0], figure_id="sample_fig_ghost")
        manifest["figures"].append(ghost)
        _write_manifest(pkg, manifest)
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "MANIFEST_FIGURE_UNKNOWN", file="manifest.json", line=0)
    elif scenario == "file_mismatch":
        (pkg / "figures" / "other.png").write_bytes(png_bytes)
        manifest["figures"][0]["file"] = "figures/other.png"
        _write_manifest(pkg, manifest)
        report = validate_import_package.validate_package(pkg)
        _assert_error(report, "FIGURE_FILE_MISMATCH", file="figures.jsonl", line=1)
    else:  # pragma: no cover
        raise AssertionError(scenario)


def test_entities_dir_mode_validates_without_manifest(tmp_path: Path) -> None:
    report = validate_import_package.validate_entities_dir(SAMPLE_DIR, SAMPLE_DIR)
    assert report == {"ok": True, "errors": [], "counts": SAMPLE_COUNTS}

    # --entities-dir 模式同样校验图像引用与断引用（无需 manifest）
    root = tmp_path / "root"
    shutil.copytree(SAMPLE_DIR, root)
    (root / "manifest.json").unlink()
    entities = root / "entities"
    entities.mkdir()
    for name in (
        "sources.jsonl",
        "knowledge_nodes.jsonl",
        "knowledge_edges.jsonl",
        "questions.jsonl",
        "audit_logs.jsonl",
        "figures.jsonl",
    ):
        (root / name).rename(entities / name)
    report = validate_import_package.validate_entities_dir(entities, root)
    assert report["ok"] is True, report["errors"]
    assert report["counts"] == SAMPLE_COUNTS
    proc = _run_cli(VALIDATE_SCRIPT, "--entities-dir", str(entities), "--root", str(root))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["ok"] is True


# ---------------------------------------------------------------------------
# 导入器
# ---------------------------------------------------------------------------


def test_import_sample_package_cli_rows_and_asset_blob(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    proc = _run_import_cli(pkg, db, files)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    stats = json.loads(proc.stdout)
    assert stats == {
        "ok": True,
        "dry_run": False,
        "imported": SAMPLE_IMPORTED,
        "skipped": SAMPLE_SKIPPED,
        "assets_written": 1,
        "rehashed": 0,
    }
    assert list(stats["imported"]) == list(IMPORT_KEYS)
    assert list(stats["skipped"]) == list(IMPORT_KEYS)
    assert _table_counts(db) == SAMPLE_IMPORTED

    png_bytes = (pkg / PNG_REL).read_bytes()
    png_sha = hashlib.sha256(png_bytes).hexdigest()

    assets = _rows(db, "assets")
    assert len(assets) == 1
    asset = assets[0]
    assert asset["id"].startswith("ast_") and len(asset["id"]) == 36
    assert asset["kind"] == "crop"
    assert asset["sha256"] == png_sha
    assert asset["size_bytes"] == len(png_bytes) == 486
    assert asset["media_type"] == "image/png"
    assert asset["width"] == 320 and asset["height"] == 120
    assert asset["original_filename"] == "ticker-tape-sample.png"
    assert asset["created_at"]
    blob = _blob_path(files, png_sha)
    assert blob.is_file()
    assert blob.read_bytes() == png_bytes
    assert blob.parent.name == png_sha[:2]

    figures = _rows(db, "figures")
    assert len(figures) == 1
    figure = figures[0]
    assert figure["id"] == "sample_fig_ticker_tape"
    assert figure["asset_id"] == asset["id"]
    assert figure["image_bytes"] == len(png_bytes)
    assert figure["image_px"] == "320x120"
    assert figure["question_refs"] == '["sample_q_experiment_01"]'
    assert figure["source_refs"] == '["sample_src_self_questions"]'
    assert isinstance(_json_value(figure["drawing_spec"]), dict)
    assert _json_value(figure["drawing_spec"])["type"] == "schematic"
    assert figure["original_bbox_px"] is None
    assert figure["created_at"]

    # 列清单与迁移 SQL 一致（sources 17、knowledge_nodes 25、knowledge_edges 9、questions 24、
    # audit_logs 11、figures 18、assets 9）
    expected_columns = {
        "assets": 9,
        "figures": 18,
        "sources": 17,
        "knowledge_nodes": 25,
        "knowledge_edges": 9,
        "questions": 24,
        "audit_logs": 11,
    }
    conn = connect(db)
    try:
        for table, count in expected_columns.items():
            pragma = tuple(str(row["name"]) for row in conn.execute(f"PRAGMA table_info({table})"))
            assert len(pragma) == count, table
            assert pragma == import_entities.TABLE_COLUMNS[table], table
    finally:
        conn.close()
    assert "drawing_spec" in import_entities.TABLE_COLUMNS["figures"]
    assert "image_file" not in import_entities.TABLE_COLUMNS["figures"]

    # sources：3 行，JSON 列落库为合法 JSON 文本
    sources = _rows(db, "sources")
    assert len(sources) == 3
    outline = next(row for row in sources if row["id"] == "sample_src_textbook_outline")
    assert isinstance(_json_value(outline["locator"]), dict)
    records = _json_value(outline["verification_records"])
    assert isinstance(records, list) and records[0]["method"] == "manual_review"
    assert isinstance(_json_value(outline["ai_info"]), dict)
    assert outline["level"] == "B" and outline["usage_scope"] == "local_only"

    # knowledge_nodes：4 行，布尔落 0/1，description 为对象
    nodes = _rows(db, "knowledge_nodes")
    assert len(nodes) == 4
    displacement = next(row for row in nodes if row["id"] == "sample_kn_displacement")
    assert displacement["key_point"] == 1 and displacement["difficult_point"] == 1
    assert displacement["parent_id"] == "sample_kn_motion_chapter"
    assert _json_value(displacement["aliases"]) == ["位移时间关系"]
    assert _json_value(displacement["description"])["formula"] == "x = v_0 t + (1/2) a t^2"
    chapter = next(row for row in nodes if row["id"] == "sample_kn_motion_chapter")
    assert chapter["parent_id"] is None and chapter["key_point"] == 0
    assert isinstance(_json_value(chapter["textbook_mapping"]), list)

    # knowledge_edges：3 行
    edges = _rows(db, "knowledge_edges")
    assert len(edges) == 3
    assert {row["relation_type"] for row in edges} == {"contains", "prerequisite"}

    # questions：3 行，content_hash 与包内一致，JSON 列语义一致，variation NULL
    sample_questions = {row["id"]: row for row in _read_jsonl(pkg / "questions.jsonl")}
    questions = _rows(db, "questions")
    assert len(questions) == 3
    for row in questions:
        source = sample_questions[row["id"]]
        assert row["content_hash"] == source["content_hash"]
        assert row["status"] == "draft" and row["version"] == 1
        assert row["ownership"] == "local" and row["owner_account_id"] is None
        assert row["variation"] is None
        assert _json_value(row["stem"]) == source["stem"]
        assert _json_value(row["options"]) == source["options"]
        assert _json_value(row["rubric"]) == source["rubric"]
        assert _json_value(row["ai_info"]) == source["ai_info"]
        assert _json_value(row["original_image_refs"]) == source["original_image_refs"]
    experiment = next(row for row in questions if row["id"] == "sample_q_experiment_01")
    assert _json_value(experiment["stem"])["figure_refs"] == ["sample_fig_ticker_tape"]
    assert _json_value(experiment["rubric"])["total_points"] == 6.0

    assert _rows(db, "audit_logs") == []


def test_reimport_is_idempotent(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    first = _run_import_cli(pkg, db, files)
    assert first.returncode == 0, first.stdout + first.stderr
    blob = _blob_path(files, hashlib.sha256((pkg / PNG_REL).read_bytes()).hexdigest())
    blob_bytes_before = blob.read_bytes()
    asset_id_before = _rows(db, "assets")[0]["id"]

    second = _run_import_cli(pkg, db, files)
    assert second.returncode == 0, second.stdout + second.stderr
    stats = json.loads(second.stdout)
    expected_skipped = {
        "assets": 1,
        "figures": 1,
        "sources": 3,
        "knowledge_nodes": 4,
        "knowledge_edges": 3,
        "questions": 3,
        "audit_logs": 0,
    }
    assert stats == {
        "ok": True,
        "dry_run": False,
        "imported": EMPTY_STATS,
        "skipped": expected_skipped,
        "assets_written": 0,
        "rehashed": 0,
    }
    assert _table_counts(db) == SAMPLE_IMPORTED
    assert _rows(db, "assets")[0]["id"] == asset_id_before
    assert blob.read_bytes() == blob_bytes_before


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    db = tmp_path / "not-created" / "q1.db"
    files = tmp_path / "not-created" / "files"
    proc = _run_import_cli(pkg, db, files, dry_run=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    stats = json.loads(proc.stdout)
    assert stats == {
        "ok": True,
        "dry_run": True,
        "imported": EMPTY_STATS,
        "skipped": EMPTY_STATS,
        "assets_written": 0,
        "rehashed": 0,
    }
    assert not db.exists()
    assert not db.parent.exists()
    assert not files.exists()


def test_invalid_package_exits_1_without_touching_database_or_files(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    (pkg / PNG_REL).unlink()
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    proc = _run_import_cli(pkg, db, files)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    assert _error_codes(report) >= {"FIGURE_FILE_MISSING"}
    assert not db.exists()
    assert not files.exists()
    assert STEM_LEAK_PROBE not in proc.stdout


def test_conflict_rolls_back_and_cleans_new_blobs(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    first = _run_import_cli(pkg, db, files)
    assert first.returncode == 0, first.stdout + first.stderr
    original_sha = hashlib.sha256((pkg / PNG_REL).read_bytes()).hexdigest()
    original_blob = _blob_path(files, original_sha)
    assert original_blob.is_file()
    original_source_name = next(
        row["name"] for row in _rows(db, "sources") if row["id"] == "sample_src_self_questions"
    )

    # 变异 1：新增一条新 source（排在文件最前，本次会被先插入）；
    # 变异 2：把原有第一条 source 的 name 改掉（同 id 内容不同 → 冲突）；
    # 变异 3：新增一张不同字节的新图（本次会先写新 blob 与 assets 行）。
    new_png = (pkg / PNG_REL).read_bytes() + b"\x00"
    (pkg / "figures" / "second.png").write_bytes(new_png)
    new_sha = hashlib.sha256(new_png).hexdigest()

    def _mutate_sources(rows: list[dict[str, Any]]) -> None:
        extra = dict(rows[0], id="sample_src_extra", name="示例：新增出处（应被回滚）")
        rows.insert(0, extra)
        rows[1]["name"] = "示例：被改名的出处（触发冲突）"

    _edit_jsonl(pkg / "sources.jsonl", _mutate_sources)
    manifest = _read_manifest(pkg)
    manifest["figures"].append(
        {
            "figure_id": "sample_fig_second",
            "file": "figures/second.png",
            "media_type": "image/png",
            "sha256": new_sha,
            "size_bytes": len(new_png),
        }
    )
    _write_manifest(pkg, manifest)

    def _add_figure(rows: list[dict[str, Any]]) -> None:
        rows.append(
            {
                "id": "sample_fig_second",
                "image_file": "figures/second.png",
                "image_bytes": len(new_png),
                "question_refs": [],
                "source_refs": [],
            }
        )

    _edit_jsonl(pkg / "figures.jsonl", _add_figure)
    assert validate_import_package.validate_package(pkg)["ok"] is True

    proc = _run_import_cli(pkg, db, files)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    error = next(item for item in report["errors"] if item["code"] == "CONFLICT_EXISTING_ROW")
    assert "sources" in error["message"] and "name" in error["message"]
    assert "被改名" not in proc.stdout and "新增出处" not in proc.stdout
    assert "questions" not in proc.stdout

    # 数据库整体回滚：新 source 不存在、旧 source 仍是原名、新资产行不存在、行数不变
    assert _table_counts(db) == SAMPLE_IMPORTED
    assert "sample_src_extra" not in {row["id"] for row in _rows(db, "sources")}
    names = {row["id"]: row["name"] for row in _rows(db, "sources")}
    assert names["sample_src_self_questions"] == original_source_name
    assert names["sample_src_self_questions"] != "示例：被改名的出处（触发冲突）"
    assert len(_rows(db, "assets")) == 1
    assert _rows(db, "assets")[0]["sha256"] == original_sha
    assert _rows(db, "figures")[0]["id"] == "sample_fig_ticker_tape"
    # 本次新写的资产文件被清理，原有 blob 保留
    assert not _blob_path(files, new_sha).exists()
    assert original_blob.read_bytes() == (pkg / PNG_REL).read_bytes()


def test_question_conflict_on_non_hash_field_rolls_back(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    first = _run_import_cli(pkg, db, files)
    assert first.returncode == 0, first.stdout + first.stderr

    _edit_jsonl(pkg / "questions.jsonl", lambda rows: rows[0].update({"difficulty": "extension"}))
    assert validate_import_package.validate_package(pkg)["ok"] is True
    proc = _run_import_cli(pkg, db, files)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    error = report["errors"][0]
    assert error["code"] == "CONFLICT_EXISTING_ROW"
    assert "questions" in error["message"] and "difficulty" in error["message"]
    assert _table_counts(db) == SAMPLE_IMPORTED
    stored = next(row for row in _rows(db, "questions") if row["id"] == "sample_q_choice_01")
    assert stored["difficulty"] == "basic"


def test_legacy_content_hash_requires_rehash_flag(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    rows = _read_jsonl(pkg / "questions.jsonl")
    original_rows = [dict(row) for row in rows]
    new_hash = rows[0]["content_hash"]
    old_hash = _legacy_content_hash(rows[0])
    assert old_hash != new_hash
    rows[0]["content_hash"] = old_hash
    _write_jsonl(pkg / "questions.jsonl", rows)

    # 默认严格：校验函数、校验 CLI 都报 CONTENT_HASH_MISMATCH
    report = validate_import_package.validate_package(pkg)
    _assert_error(report, "CONTENT_HASH_MISMATCH", file="questions.jsonl", line=1)
    cli = _run_cli(VALIDATE_SCRIPT, str(pkg))
    assert cli.returncode == 1
    assert "CONTENT_HASH_MISMATCH" in _error_codes(json.loads(cli.stdout))
    assert validate_import_package.validate_package(pkg, allow_legacy_content_hash=True)["ok"]

    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    # 默认导入（不带 --rehash）：校验阶段失败，不写库不写文件，不泄漏题目原文
    plain = _run_import_cli(pkg, db, files)
    assert plain.returncode == 1
    plain_report = json.loads(plain.stdout)
    assert plain_report["ok"] is False
    assert "CONTENT_HASH_MISMATCH" in _error_codes(plain_report)
    assert not db.exists() and not files.exists()
    assert STEM_LEAK_PROBE not in plain.stdout

    # dry-run + --rehash：执行重算与包内重复检测但不写库不写文件；rehashed 为计划重算数 1
    dry = _run_import_cli(pkg, db, files, dry_run=True, rehash=True)
    assert dry.returncode == 0, dry.stdout + dry.stderr
    dry_stats = json.loads(dry.stdout)
    assert dry_stats == {
        "ok": True,
        "dry_run": True,
        "imported": EMPTY_STATS,
        "skipped": EMPTY_STATS,
        "assets_written": 0,
        "rehashed": 1,
    }
    assert not db.exists() and not files.exists()

    # 真实 --rehash 导入：成功；库中 content_hash 为现行口径（与服务端 compute_content_hash 一致）
    proc = _run_import_cli(pkg, db, files, rehash=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    stats = json.loads(proc.stdout)
    assert stats == {
        "ok": True,
        "dry_run": False,
        "imported": SAMPLE_IMPORTED,
        "skipped": SAMPLE_SKIPPED,
        "assets_written": 1,
        "rehashed": 1,
    }
    assert _table_counts(db) == SAMPLE_IMPORTED
    stored = {row["id"]: row for row in _rows(db, "questions")}
    rehashed_row = stored["sample_q_choice_01"]
    assert rehashed_row["content_hash"] == new_hash
    assert rehashed_row["content_hash"] == server_compute_content_hash(original_rows[0])
    assert rehashed_row["content_hash"] != old_hash
    # 只覆盖 content_hash，不改写其他字段
    assert rehashed_row["answer"] == original_rows[0]["answer"]
    assert _json_value(rehashed_row["stem"]) == original_rows[0]["stem"]
    assert _json_value(rehashed_row["options"]) == original_rows[0]["options"]
    assert _json_value(rehashed_row["rubric"]) == original_rows[0]["rubric"]
    assert rehashed_row["difficulty"] == original_rows[0]["difficulty"]
    assert rehashed_row["version"] == 1
    assert rehashed_row["created_at"] == original_rows[0]["created_at"]
    assert rehashed_row["updated_at"] == original_rows[0]["updated_at"]
    # 其余两题本来就是现行口径：哈希保持原值，不计入 rehashed
    assert stored["sample_q_solution_01"]["content_hash"] == original_rows[1]["content_hash"]
    assert stored["sample_q_experiment_01"]["content_hash"] == original_rows[2]["content_hash"]

    # 重复导入（同一旧口径包 + --rehash）：全部 skipped、imported 全 0、rehashed 0、哈希不变
    expected_skipped = {
        "assets": 1,
        "figures": 1,
        "sources": 3,
        "knowledge_nodes": 4,
        "knowledge_edges": 3,
        "questions": 3,
        "audit_logs": 0,
    }
    again = _run_import_cli(pkg, db, files, rehash=True)
    assert again.returncode == 0, again.stdout + again.stderr
    assert json.loads(again.stdout) == {
        "ok": True,
        "dry_run": False,
        "imported": EMPTY_STATS,
        "skipped": expected_skipped,
        "assets_written": 0,
        "rehashed": 0,
    }
    assert _table_counts(db) == SAMPLE_IMPORTED
    assert {row["id"]: row["content_hash"] for row in _rows(db, "questions")}[
        "sample_q_choice_01"
    ] == new_hash

    # 默认仍严格：对同一旧口径包不带 --rehash 再导入 → CONTENT_HASH_MISMATCH，库不变
    strict_again = _run_import_cli(pkg, db, files)
    assert strict_again.returncode == 1
    assert "CONTENT_HASH_MISMATCH" in _error_codes(json.loads(strict_again.stdout))
    assert _table_counts(db) == SAMPLE_IMPORTED

    # --entities-dir 模式同样支持 --rehash（dry-run：重算但不写库不写文件）
    root = tmp_path / "dir_root"
    shutil.copytree(pkg, root)
    (root / "manifest.json").unlink()
    entities = root / "entities"
    entities.mkdir()
    for name in (
        "sources.jsonl",
        "knowledge_nodes.jsonl",
        "knowledge_edges.jsonl",
        "questions.jsonl",
        "audit_logs.jsonl",
        "figures.jsonl",
    ):
        (root / name).rename(entities / name)
    dir_db = tmp_path / "dir.db"
    dir_files = tmp_path / "dir-files"
    dir_dry = _run_cli(
        IMPORT_SCRIPT,
        "--entities-dir",
        str(entities),
        "--root",
        str(root),
        "--db",
        str(dir_db),
        "--files-dir",
        str(dir_files),
        "--dry-run",
        "--rehash",
    )
    assert dir_dry.returncode == 0, dir_dry.stdout + dir_dry.stderr
    dir_stats = json.loads(dir_dry.stdout)
    assert dir_stats["ok"] is True and dir_stats["dry_run"] is True
    assert dir_stats["rehashed"] == 1 and dir_stats["imported"] == EMPTY_STATS
    assert not dir_db.exists() and not dir_files.exists()


def test_rehash_duplicate_content_hash_in_package_rolls_back(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    rows = _read_jsonl(pkg / "questions.jsonl")
    duplicate = dict(rows[0])
    duplicate["id"] = "sample_q_dup_01"
    duplicate["content_hash"] = _legacy_content_hash(duplicate)
    rows.append(duplicate)
    _write_jsonl(pkg / "questions.jsonl", rows)

    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    # dry-run + --rehash 同样执行重算校验：包内两题重算后 content_hash 相同 → 报错退出 1
    dry = _run_import_cli(pkg, db, files, dry_run=True, rehash=True)
    assert dry.returncode == 1
    dry_report = json.loads(dry.stdout)
    error = _assert_error(dry_report, "DUPLICATE_CONTENT_HASH", file="questions.jsonl", line=4)
    assert "questions" in error["message"] and "content_hash" in error["message"]
    assert "sample_q_dup_01" not in dry.stdout and STEM_LEAK_PROBE not in dry.stdout
    assert not db.exists() and not files.exists()

    # 真实导入：重算后重复 → DUPLICATE_CONTENT_HASH，整体回滚（预检在任何写入之前，全表 0 行）
    proc = _run_import_cli(pkg, db, files, rehash=True)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    error = _assert_error(report, "DUPLICATE_CONTENT_HASH", file="questions.jsonl", line=4)
    assert "questions" in error["message"] and "content_hash" in error["message"]
    assert "sample_q_dup_01" not in proc.stdout and STEM_LEAK_PROBE not in proc.stdout
    assert _table_counts(db) == {key: 0 for key in IMPORT_KEYS}
    assert not files.exists()


def test_rehash_duplicate_content_hash_against_database_rolls_back(tmp_path: Path) -> None:
    base = _copy_sample(tmp_path)
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    first = _run_import_cli(base, db, files)
    assert first.returncode == 0, first.stdout + first.stderr
    original_png = (base / PNG_REL).read_bytes()
    original_sha = hashlib.sha256(original_png).hexdigest()
    original_blob = _blob_path(files, original_sha)
    assert original_blob.is_file()

    # 变异包：新增一个 source 与一张新图（在 questions 之前写入，用于验证整体回滚）；
    # 把原选择题替换为“同内容、不同 id”的新题（包内不重复，但重算后与库中已有题重复）。
    (tmp_path / "variant").mkdir()
    pkg = _copy_sample(tmp_path / "variant")
    new_png = original_png + b"\x01"
    (pkg / "figures" / "probe.png").write_bytes(new_png)
    new_sha = hashlib.sha256(new_png).hexdigest()
    manifest = _read_manifest(pkg)
    manifest["figures"].append(
        {
            "figure_id": "sample_fig_probe",
            "file": "figures/probe.png",
            "media_type": "image/png",
            "sha256": new_sha,
            "size_bytes": len(new_png),
        }
    )
    _write_manifest(pkg, manifest)

    def _add_figure(rows: list[dict[str, Any]]) -> None:
        rows.append(
            {
                "id": "sample_fig_probe",
                "image_file": "figures/probe.png",
                "question_refs": [],
                "source_refs": [],
            }
        )

    _edit_jsonl(pkg / "figures.jsonl", _add_figure)

    def _add_source(rows: list[dict[str, Any]]) -> None:
        rows.append(dict(rows[0], id="sample_src_probe", name="示例：回滚探针出处"))

    _edit_jsonl(pkg / "sources.jsonl", _add_source)

    def _replace_choice(rows: list[dict[str, Any]]) -> None:
        rows[0] = dict(rows[0], id="sample_q_extra_01", content_hash=_legacy_content_hash(rows[0]))

    _edit_jsonl(pkg / "questions.jsonl", _replace_choice)
    loaded = validate_import_package.load_package(pkg, allow_legacy_content_hash=True)
    assert loaded.ok, loaded.errors
    assert validate_import_package.validate_package(pkg)["ok"] is False

    proc = _run_import_cli(pkg, db, files, rehash=True)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    error = _assert_error(report, "DUPLICATE_CONTENT_HASH", file="questions.jsonl", line=1)
    assert "questions" in error["message"] and "content_hash" in error["message"]
    assert "sample_q_extra_01" not in proc.stdout and STEM_LEAK_PROBE not in proc.stdout

    # 整体回滚：新增 source / figure / asset 均不存在，行数不变；本次新写的 blob 被清理
    assert _table_counts(db) == SAMPLE_IMPORTED
    assert "sample_src_probe" not in {row["id"] for row in _rows(db, "sources")}
    assert "sample_fig_probe" not in {row["id"] for row in _rows(db, "figures")}
    assert len(_rows(db, "assets")) == 1
    assert _rows(db, "assets")[0]["sha256"] == original_sha
    assert {row["id"] for row in _rows(db, "questions")} == {
        "sample_q_choice_01",
        "sample_q_solution_01",
        "sample_q_experiment_01",
    }
    assert not _blob_path(files, new_sha).exists()
    assert original_blob.read_bytes() == original_png


def test_entities_dir_mode_imports_and_audit_logs(tmp_path: Path) -> None:
    root = tmp_path / "root"
    shutil.copytree(SAMPLE_DIR, root)
    (root / "manifest.json").unlink()
    entities = root / "entities"
    entities.mkdir()
    for name in (
        "sources.jsonl",
        "knowledge_nodes.jsonl",
        "knowledge_edges.jsonl",
        "questions.jsonl",
        "audit_logs.jsonl",
        "figures.jsonl",
    ):
        (root / name).rename(entities / name)
    # 相对 --root 的 figures.jsonl.image_file
    assert _read_jsonl(entities / "figures.jsonl")[0]["image_file"] == PNG_REL
    audit = {
        "id": "sample_audit_submit_01",
        "target_type": "question",
        "target_id": "sample_q_choice_01",
        "action": "submit_review",
        "submitted_by": "sample-member",
        "reviewed_by": None,
        "decision": "pending",
        "comment": None,
        "details": {"from": "draft", "to": "pending_review"},
        "target_version": 2,
        "created_at": "2027-01-01T00:00:00.000+00:00",
    }
    _write_jsonl(entities / "audit_logs.jsonl", [audit])

    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    args = [
        "--entities-dir",
        str(entities),
        "--root",
        str(root),
        "--db",
        str(db),
        "--files-dir",
        str(files),
    ]
    proc = _run_cli(IMPORT_SCRIPT, *args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    stats = json.loads(proc.stdout)
    expected_imported = dict(SAMPLE_IMPORTED, audit_logs=1)
    assert stats["imported"] == expected_imported
    assert stats["skipped"] == SAMPLE_SKIPPED
    assert stats["assets_written"] == 1
    counts = _table_counts(db)
    assert counts == expected_imported
    rows = _rows(db, "audit_logs")
    assert len(rows) == 1
    assert rows[0]["id"] == "sample_audit_submit_01"
    assert rows[0]["action"] == "submit_review" and rows[0]["decision"] == "pending"
    assert rows[0]["reviewed_by"] is None and rows[0]["comment"] is None
    assert _json_value(rows[0]["details"]) == {"from": "draft", "to": "pending_review"}
    assert rows[0]["target_version"] == 2
    png_sha = hashlib.sha256((root / PNG_REL).read_bytes()).hexdigest()
    assert _blob_path(files, png_sha).is_file()

    again = _run_cli(IMPORT_SCRIPT, *args)
    assert again.returncode == 0, again.stdout + again.stderr
    stats2 = json.loads(again.stdout)
    assert stats2["imported"] == EMPTY_STATS
    assert stats2["skipped"] == dict(expected_imported)
    assert stats2["assets_written"] == 0
    assert _table_counts(db) == expected_imported


def test_import_package_rejects_path_traversal_in_image_without_writing(tmp_path: Path) -> None:
    pkg = _copy_sample(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes((pkg / PNG_REL).read_bytes())
    _edit_jsonl(
        pkg / "figures.jsonl", lambda rows: rows[0].update({"image_file": "../outside.png"})
    )
    db = tmp_path / "q1.db"
    files = tmp_path / "files"
    proc = _run_import_cli(pkg, db, files)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    _assert_error(report, "INVALID_PATH", file="figures.jsonl", line=1)
    assert not db.exists()
    assert not files.exists()


# ---------------------------------------------------------------------------
# 示例数据经 API：入库 → 提交审核 → 审核通过 → approved 可查 + 审计两条
# ---------------------------------------------------------------------------

SOURCE_SERVER_FIELDS = frozenset(
    {"id", "reviewed_by", "status", "verification_records", "created_at", "updated_at"}
)
NODE_SERVER_FIELDS = frozenset({"id", "status", "version", "created_at", "updated_at"})
EDGE_SERVER_FIELDS = frozenset({"id", "version", "created_at", "updated_at"})
QUESTION_SERVER_FIELDS = frozenset(
    {"id", "status", "version", "content_hash", "created_at", "updated_at"}
)


@pytest.fixture
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """用 tmp_path 的独立 DB 与资产目录创建应用实例（不触碰仓库默认 DB）。"""
    monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "api.db"))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "api-files"))
    with TestClient(create_app()) as client:
        yield client


def _api_post(
    client: TestClient, path: str, payload: dict[str, Any], token: str | None = None
) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = client.post(path, json=payload, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_sample_entities_flow_through_api_to_approved(api_client: TestClient) -> None:
    client = api_client
    sources = _read_jsonl(SAMPLE_DIR / "sources.jsonl")
    nodes = _read_jsonl(SAMPLE_DIR / "knowledge_nodes.jsonl")
    edges = _read_jsonl(SAMPLE_DIR / "knowledge_edges.jsonl")
    questions = _read_jsonl(SAMPLE_DIR / "questions.jsonl")

    # 1) 出处：示例实体去掉服务端管理字段后创建（新条目固定 draft，id 由服务端生成）
    source_ids: dict[str, str] = {}
    for row in sources:
        payload = {key: value for key, value in row.items() if key not in SOURCE_SERVER_FIELDS}
        created = _api_post(client, "/api/v1/sources", payload)
        assert created["status"] == "draft"
        assert created["id"] and created["id"] != row["id"]
        assert created["name"] == row["name"]
        assert created["usage_scope"] == "local_only"
        source_ids[row["id"]] = created["id"]
    assert len(set(source_ids.values())) == 3

    # 2) 知识节点：按拓扑序（章节点先，子节点后）创建，parent_id/sources 映射为服务端 id
    node_ids: dict[str, str] = {}
    ordered_nodes = sorted(nodes, key=lambda node: node["parent_id"] is not None)
    for row in ordered_nodes:
        payload = {key: value for key, value in row.items() if key not in NODE_SERVER_FIELDS}
        payload["sources"] = [source_ids[ref] for ref in row["sources"]]
        if row["parent_id"] is not None:
            payload["parent_id"] = node_ids[row["parent_id"]]
        created = _api_post(client, "/api/v1/knowledge-nodes", payload)
        assert created["status"] == "draft" and created["version"] == 1
        assert created["parent_id"] == payload["parent_id"]
        assert created["sources"] == payload["sources"]
        node_ids[row["id"]] = created["id"]
    assert len(set(node_ids.values())) == 4
    assert nodes[0]["parent_id"] is not None  # 示例文件确实把子节点排在章节点之前

    # 3) 知识关系：端点与 sources 映射
    edge_ids: set[str] = set()
    for row in edges:
        payload = {key: value for key, value in row.items() if key not in EDGE_SERVER_FIELDS}
        payload["from_node_id"] = node_ids[row["from_node_id"]]
        payload["to_node_id"] = node_ids[row["to_node_id"]]
        payload["sources"] = [source_ids[ref] for ref in row["sources"]]
        created = _api_post(client, "/api/v1/knowledge-edges", payload)
        assert created["version"] == 1
        assert created["from_node_id"] == payload["from_node_id"]
        assert created["to_node_id"] == payload["to_node_id"]
        edge_ids.add(created["id"])
    assert len(edge_ids) == 3

    # 4) 题目：knowledge_points/sources 映射；content_hash 由服务端重算且与示例一致
    question_ids: dict[str, str] = {}
    for row in questions:
        payload = {key: value for key, value in row.items() if key not in QUESTION_SERVER_FIELDS}
        payload["knowledge_points"] = [node_ids[ref] for ref in row["knowledge_points"]]
        payload["sources"] = [source_ids[ref] for ref in row["sources"]]
        created = _api_post(client, "/api/v1/questions", payload)
        assert created["status"] == "draft" and created["version"] == 1
        assert created["content_hash"] == row["content_hash"]
        assert created["knowledge_points"] == payload["knowledge_points"]
        assert created["sources"] == payload["sources"]
        assert created["stem"] == row["stem"]
        question_ids[row["id"]] = created["id"]
    assert len(set(question_ids.values())) == 3

    # 5) 注册两个用户：首个 admin、后续 member；登录拿 Bearer token
    password = "SampleImportPassw0rd!"
    admin = _api_post(
        client,
        "/api/v1/auth/register",
        {"username": "import_admin", "password": password, "display_name": "导入示例管理员"},
    )
    assert admin["role"] == "admin" and admin["id"].startswith("usr_")
    assert "password_hash" not in admin and "token_hash" not in admin
    member = _api_post(
        client,
        "/api/v1/auth/register",
        {"username": "import_member", "password": password, "display_name": "导入示例成员"},
    )
    assert member["role"] == "member"
    admin_login = _api_post(
        client, "/api/v1/auth/login", {"username": "import_admin", "password": password}
    )
    member_login = _api_post(
        client, "/api/v1/auth/login", {"username": "import_member", "password": password}
    )
    assert admin_login["token_type"] == "bearer" and member_login["token_type"] == "bearer"
    admin_token = admin_login["token"]
    member_token = member_login["token"]
    assert admin_login["user"]["id"] == admin["id"]
    assert member_login["user"]["id"] == member["id"]

    # 未带 Bearer 不能提交审核（把关台写路由已切 Bearer）
    no_auth = client.post(f"/api/v1/reviews/question/{question_ids['sample_q_choice_01']}/submit")
    assert no_auth.status_code == 401

    # 6) member 提交 3 道题；admin 审核 approved；核对每题审计两条（submit_review / approve）
    for question_id in question_ids.values():
        submitted = _api_post(
            client, f"/api/v1/reviews/question/{question_id}/submit", {}, token=member_token
        )
        assert submitted["status"] == "pending_review"
        assert submitted["version"] == 2
        submit_log = submitted["audit_log"]
        assert submit_log["action"] == "submit_review"
        assert submit_log["decision"] == "pending"
        assert submit_log["submitted_by"] == member["id"]
        assert submit_log["reviewed_by"] is None
        assert submit_log["target_id"] == question_id and submit_log["target_version"] == 2

        decided = _api_post(
            client,
            f"/api/v1/reviews/question/{question_id}/decide",
            {"decision": "approved", "comment": "自建示例审核通过"},
            token=admin_token,
        )
        assert decided["status"] == "approved"
        assert decided["version"] == 3
        approve_log = decided["audit_log"]
        assert approve_log["action"] == "approve"
        assert approve_log["decision"] == "approved"
        assert approve_log["submitted_by"] == member["id"]
        assert approve_log["reviewed_by"] == admin["id"]
        assert approve_log["target_id"] == question_id and approve_log["target_version"] == 3
        assert approve_log["comment"] == "自建示例审核通过"

        logs_response = client.get(
            "/api/v1/reviews/audit-logs",
            params={"target_type": "question", "target_id": question_id, "limit": 200},
        )
        assert logs_response.status_code == 200, logs_response.text
        logs = logs_response.json()["items"]
        actions = [item["action"] for item in logs]
        assert sorted(actions) == ["approve", "submit_review"]
        by_action = {item["action"]: item for item in logs}
        assert by_action["submit_review"]["decision"] == "pending"
        assert by_action["approve"]["decision"] == "approved"
        assert by_action["approve"]["reviewed_by"] == admin["id"]

    # 7) GET /questions?status=approved 可查；content_hash 与示例一致；draft 不再出现在 pending
    approved_response = client.get("/api/v1/questions", params={"status": "approved", "limit": 200})
    assert approved_response.status_code == 200, approved_response.text
    approved_items = approved_response.json()["items"]
    approved_ids = {item["id"] for item in approved_items}
    assert approved_ids == set(question_ids.values())
    sample_hash_by_id = {row["id"]: row["content_hash"] for row in questions}
    for item in approved_items:
        sample_id = next(key for key, value in question_ids.items() if value == item["id"])
        assert item["status"] == "approved"
        assert item["content_hash"] == sample_hash_by_id[sample_id]
        assert item["version"] == 3

    pending_response = client.get(
        "/api/v1/reviews/pending", params={"target_type": "question", "limit": 200}
    )
    assert pending_response.status_code == 200
    assert pending_response.json()["items"] == []
