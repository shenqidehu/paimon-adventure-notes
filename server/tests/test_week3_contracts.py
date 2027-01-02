"""TASK-S1-W3-01-B：契约补齐测试（静态 OpenAPI、统一 422、manifest Schema、V3 实现状态）。

只读 shared/ 契约与运行时 ``create_app().openapi()``；不读写数据库，不读写 server/data。
静态 YAML 使用 PyYAML 解析（已加入 server/pyproject.toml 的 dev 依赖）。
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.schemas.teaching_paths import TeachingPathCreate

ROOT = Path(__file__).resolve().parents[2]
OPENAPI_FILE = ROOT / "shared" / "openapi" / "q1-server-v1.yaml"
CONTRACTS_V3_FILE = ROOT / "shared" / "contracts-v3.md"
MANIFEST_SCHEMA_FILE = ROOT / "shared" / "import-templates" / "manifest.schema.json"
SAMPLE_IMPORT_MANIFEST = ROOT / "shared" / "import-templates" / "sample-import" / "manifest.json"
TEACHING_PATHS_DIR = ROOT / "shared" / "samples" / "teaching-paths"

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
EXPECTED_OPERATION_COUNT = 158
EXPECTED_PATH_COUNT = 109
EXPECTED_VALIDATION_ERROR_OPERATIONS = 143
ERROR_RESPONSE_REF = "#/components/schemas/ErrorResponse"
EXPECTED_GROUP_COUNTS = {
    "system": 2,
    "sources": 6,
    "knowledge": 13,
    "questions": 5,
    "rubrics": 4,
    "question-types": 4,
    "reviews": 7,
    "jobs": 5,
    "auth": 6,
    "ingest": 14,
    "teaching-paths": 7,
    "notes": 8,
    "backups": 4,
    "print": 7,
    "ai": 36,
    "echo": 6,
    "practice": 5,
    "grading": 7,
    "selection-sheets": 8,
    "new-question-types": 4,
}


# ---------- 辅助函数与夹具 ----------


@pytest.fixture(scope="module")
def static_schema() -> dict[str, Any]:
    loaded: Any = yaml.safe_load(OPENAPI_FILE.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


@pytest.fixture()
def runtime_schema() -> dict[str, Any]:
    from app.main import create_app

    return create_app().openapi()


def _operations(schema: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """返回 ``{(METHOD, path): operation}``；只取 HTTP 方法键。"""
    operations: dict[tuple[str, str], dict[str, Any]] = {}
    for path, path_item in schema["paths"].items():
        assert isinstance(path_item, dict), path
        for method, operation in path_item.items():
            if method in HTTP_METHODS:
                assert isinstance(operation, dict), (method, path)
                operations[(method.upper(), path)] = operation
    return operations


def _route_group(path: str) -> str:
    if path in ("/api/v1/health", "/api/v1/capabilities"):
        return "system"
    if path.startswith("/api/v1/sources"):
        return "sources"
    if path.startswith(
        ("/api/v1/knowledge-nodes", "/api/v1/knowledge-edges", "/api/v1/knowledge-summary-cards")
    ):
        return "knowledge"
    if path.startswith("/api/v1/questions"):
        return "questions"
    if path.startswith("/api/v1/rubrics"):
        return "rubrics"
    if path.startswith("/api/v1/question-types"):
        return "question-types"
    if path.startswith("/api/v1/reviews"):
        return "reviews"
    if path.startswith("/api/v1/jobs"):
        return "jobs"
    if path.startswith(("/api/v1/auth", "/api/v1/admin/users")):
        return "auth"
    if path.startswith(("/api/v1/assets", "/api/v1/figures", "/api/v1/ingest")):
        return "ingest"
    if path.startswith("/api/v1/teaching-paths"):
        return "teaching-paths"
    if path.startswith("/api/v1/notes"):
        return "notes"
    if path.startswith("/api/v1/backups"):
        return "backups"
    if path.startswith("/api/v1/print"):
        return "print"
    if path.startswith(("/api/v1/admin/ai", "/api/v1/ai/", "/api/v1/me/")):
        return "ai"
    if path.startswith("/api/v1/echo"):
        return "echo"
    if path.startswith("/api/v1/practice"):
        return "practice"
    if path.startswith("/api/v1/grading"):
        return "grading"
    if path.startswith("/api/v1/selection-sheets"):
        return "selection-sheets"
    if path.startswith("/api/v1/new-question-types"):
        return "new-question-types"
    raise AssertionError(f"unexpected path: {path}")


def _json_response_schema_ref(response: dict[str, Any]) -> str | None:
    content = response.get("content")
    if not isinstance(content, dict):
        return None
    json_content = content.get("application/json")
    if not isinstance(json_content, dict):
        return None
    schema = json_content.get("schema")
    if not isinstance(schema, dict):
        return None
    ref = schema.get("$ref")
    return ref if isinstance(ref, str) else None


def _collect_refs(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            found.append(ref)
        for value in node.values():
            found.extend(_collect_refs(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_collect_refs(value))
    return found


def _resolve_ref(schema: dict[str, Any], ref: str) -> Any:
    assert ref.startswith("#/"), ref
    target: Any = schema
    for part in ref[2:].split("/"):
        target = target[part]
    return target


def _validation_response_ref(schema: dict[str, Any], response: Any) -> str | None:
    assert isinstance(response, dict)
    if "$ref" in response:
        ref = response["$ref"]
        assert isinstance(ref, str)
        resolved = _resolve_ref(schema, ref)
        assert isinstance(resolved, dict)
        return _json_response_schema_ref(resolved)
    return _json_response_schema_ref(response)


def _assert_uniform_422(schema: dict[str, Any]) -> int:
    """断言文档中所有 422 响应都引用 ErrorResponse，返回 422 数量。"""
    count = 0
    for (method, path), operation in _operations(schema).items():
        responses = operation.get("responses")
        assert isinstance(responses, dict) and responses, (method, path)
        if "422" not in responses:
            continue
        assert _validation_response_ref(schema, responses["422"]) == ERROR_RESPONSE_REF, (
            method,
            path,
        )
        count += 1
    component_responses = schema.get("components", {}).get("responses", {})
    for key, response in component_responses.items():
        if str(key) == "422":
            assert _validation_response_ref(schema, response) == ERROR_RESPONSE_REF, key
            count += 1
    return count


# ---------- 静态 OpenAPI 与运行时一致 ----------


def test_static_openapi_file_is_utf8_lf_without_tabs() -> None:
    raw = OPENAPI_FILE.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw
    text = raw.decode("utf-8")
    assert "\t" not in text
    assert text.startswith("openapi: 3.1.0\n")


def test_openapi_version_and_info_match_runtime(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    assert static_schema["openapi"] == "3.1.0"
    assert runtime_schema["openapi"] == "3.1.0"
    assert static_schema["info"]["title"] == runtime_schema["info"]["title"]
    assert static_schema["info"]["version"] == runtime_schema["info"]["version"]
    assert static_schema["info"]["title"]
    assert static_schema["info"]["version"]
    assert static_schema["info"].get("description")
    assert static_schema["servers"][0]["url"] == "http://127.0.0.1:8000"
    static_tags = {tag["name"] for tag in static_schema["tags"]}
    runtime_tags = {tag for op in _operations(runtime_schema).values() for tag in op["tags"]}
    assert static_tags == runtime_tags


def test_static_paths_and_methods_match_runtime_exactly(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    static_ops = _operations(static_schema)
    runtime_ops = _operations(runtime_schema)
    assert set(static_ops) == set(runtime_ops)
    assert len(static_ops) == EXPECTED_OPERATION_COUNT
    assert len(runtime_ops) == EXPECTED_OPERATION_COUNT
    assert len(static_schema["paths"]) == EXPECTED_PATH_COUNT
    assert len(runtime_schema["paths"]) == EXPECTED_PATH_COUNT
    static_ids = [op["operationId"] for op in static_ops.values()]
    runtime_ids = [op["operationId"] for op in runtime_ops.values()]
    assert len(set(static_ids)) == len(static_ids)
    assert set(static_ids) == set(runtime_ids)
    for key, static_op in static_ops.items():
        runtime_op = runtime_ops[key]
        assert static_op["summary"] == runtime_op["summary"]
        assert static_op["tags"] == runtime_op["tags"]
        assert static_op["operationId"] == runtime_op["operationId"]
        assert set(static_op["responses"]) == set(runtime_op["responses"]) | {"404"}
        assert ("422" in static_op["responses"]) == ("422" in runtime_op["responses"])


def test_static_covers_fifteen_route_groups_with_124_operations(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    for schema in (static_schema, runtime_schema):
        ops = _operations(schema)
        counts = Counter(_route_group(path) for _method, path in ops)
        assert dict(counts) == EXPECTED_GROUP_COUNTS
        assert sum(counts.values()) == EXPECTED_OPERATION_COUNT
        assert all(path.startswith("/api/v1/") for _method, path in ops)
    static_paths = list(_operations(static_schema))
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/knowledge-nodes")) == 6
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/knowledge-edges")) == 5
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/assets")) == 3
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/figures")) == 1
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/ingest")) == 10
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/rubrics")) == 4
    assert sum(1 for _, path in static_paths if path.startswith("/api/v1/question-types")) == 4


def test_every_operation_has_summary_tags_operation_id_and_responses(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    for label, schema in (("static", static_schema), ("runtime", runtime_schema)):
        for key, operation in _operations(schema).items():
            assert isinstance(operation.get("summary"), str) and operation["summary"], (
                label,
                key,
            )
            assert isinstance(operation.get("operationId"), str) and operation["operationId"]
            assert isinstance(operation.get("tags"), list) and operation["tags"], (label, key)
            responses = operation.get("responses")
            assert isinstance(responses, dict) and responses, (label, key)
    for key, operation in _operations(static_schema).items():
        responses = operation["responses"]
        assert {"200", "201", "204"} & set(responses), key
        assert responses["404"] == {"$ref": "#/components/responses/NotFound"}, key
    not_found = static_schema["components"]["responses"]["NotFound"]
    assert _json_response_schema_ref(not_found) == ERROR_RESPONSE_REF


def test_all_422_responses_reference_error_response(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    static_count = _assert_uniform_422(static_schema)
    runtime_count = _assert_uniform_422(runtime_schema)
    assert static_count == runtime_count == EXPECTED_VALIDATION_ERROR_OPERATIONS
    static_422 = {key for key, op in _operations(static_schema).items() if "422" in op["responses"]}
    runtime_422 = {
        key for key, op in _operations(runtime_schema).items() if "422" in op["responses"]
    }
    assert static_422 == runtime_422
    no_validation = {("GET", "/api/v1/health"), ("GET", "/api/v1/capabilities")}
    assert no_validation.isdisjoint(static_422)
    assert no_validation.isdisjoint(runtime_422)


def test_no_http_validation_error_in_static_or_runtime(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    static_text = OPENAPI_FILE.read_text(encoding="utf-8")
    runtime_text = json.dumps(runtime_schema, ensure_ascii=False)
    assert "HTTPValidationError" not in static_text
    assert "HTTPValidationError" not in runtime_text
    for schema in (static_schema, runtime_schema):
        schemas = schema["components"]["schemas"]
        assert "ErrorResponse" in schemas
        assert "HTTPValidationError" not in schemas
        assert "ValidationError" not in schemas
        refs = _collect_refs(schema)
        assert refs
        for ref in refs:
            assert ref.startswith("#/"), ref
            assert "HTTPValidationError" not in ref
            assert "ValidationError" not in ref
            _resolve_ref(schema, ref)


def test_static_component_schemas_match_runtime(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    assert static_schema["components"]["schemas"] == runtime_schema["components"]["schemas"]


def test_error_response_schema_structure_matches_contract(
    static_schema: dict[str, Any], runtime_schema: dict[str, Any]
) -> None:
    static_error = static_schema["components"]["schemas"]["ErrorResponse"]
    runtime_error = runtime_schema["components"]["schemas"]["ErrorResponse"]
    assert static_error == runtime_error
    Draft202012Validator.check_schema(static_error)
    assert static_error["type"] == "object"
    assert static_error["additionalProperties"] is False
    assert "error" in static_error["required"]
    assert set(static_error["properties"]) == {"error"}
    body = static_error["properties"]["error"]
    assert body["type"] == "object"
    assert body["additionalProperties"] is False
    assert set(body["required"]) == {"code", "message", "details"}
    assert set(body["properties"]) == {"code", "message", "details"}
    assert body["properties"]["code"]["type"] == "string"
    assert body["properties"]["code"]["minLength"] == 1
    assert body["properties"]["message"]["type"] == "string"
    assert body["properties"]["message"]["minLength"] == 1
    assert body["properties"]["details"]["type"] == "object"

    validator = Draft202012Validator(static_error)
    valid = {
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "Validation error",
            "details": {},
        }
    }
    assert not list(validator.iter_errors(valid))
    broken = [
        {"error": {"code": "X", "message": "Y"}},
        {"error": {"code": "", "message": "Y", "details": {}}},
        {"error": {"code": "X", "message": "Y", "details": []}},
        {"error": {"code": "X", "message": "Y", "details": {}}, "extra": True},
        {"error": {"code": "X", "message": "Y", "details": {}, "extra": True}},
        {},
    ]
    for candidate in broken:
        assert list(validator.iter_errors(candidate)), candidate


def test_runtime_openapi_endpoint_serves_unified_contract(
    runtime_schema: dict[str, Any],
) -> None:
    from app.main import create_app

    application = create_app()
    with TestClient(application) as client:
        response = client.get("/openapi.json")
    assert response.status_code == 200
    payload = response.json()
    assert len(_operations(payload)) == EXPECTED_OPERATION_COUNT
    assert set(_operations(payload)) == set(_operations(runtime_schema))
    assert _assert_uniform_422(payload) == EXPECTED_VALIDATION_ERROR_OPERATIONS
    assert "HTTPValidationError" not in response.text
    assert payload["components"]["schemas"]["ErrorResponse"]["required"] == ["error"]


def test_runtime_openapi_is_cached_and_stays_unified() -> None:
    from app.main import create_app

    application = create_app()
    first = application.openapi()
    second = application.openapi()
    assert first is second
    assert "ErrorResponse" in first["components"]["schemas"]
    assert "HTTPValidationError" not in first["components"]["schemas"]
    assert _assert_uniform_422(first) == EXPECTED_VALIDATION_ERROR_OPERATIONS


def test_gen_openapi_script_is_idempotent() -> None:
    script = ROOT / "tools" / "gen_openapi.py"
    result = subprocess.run(
        [sys.executable, str(script), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OpenAPI check passed" in result.stdout


# ---------- manifest.schema.json 契约 ----------


@pytest.fixture(scope="module")
def manifest_validator() -> Draft202012Validator:
    schema = json.loads(MANIFEST_SCHEMA_FILE.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _sample_manifest() -> dict[str, Any]:
    loaded: Any = json.loads(SAMPLE_IMPORT_MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_manifest_schema_is_meta_valid_and_contract_shape() -> None:
    schema = json.loads(MANIFEST_SCHEMA_FILE.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == "urn:q1:import:manifest:v1"
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"format_version", "name", "subject", "entities"}
    assert schema["properties"]["format_version"]["const"] == "q1-import-v1"
    entities = schema["properties"]["entities"]
    assert entities["additionalProperties"] is False
    assert set(entities["required"]) == {
        "sources",
        "knowledge_nodes",
        "knowledge_edges",
        "questions",
        "audit_logs",
    }
    assert "figures" in entities["properties"]
    assert set(schema["$defs"]["subject"]["enum"]) >= {"math", "physics", "other"}
    assert "figures" in schema["properties"]


def test_sample_import_manifest_passes_manifest_schema(
    manifest_validator: Draft202012Validator,
) -> None:
    sample = _sample_manifest()
    assert sample["format_version"] == "q1-import-v1"
    assert sample["subject"] == "physics"
    assert sample["entities"]["sources"] == "sources.jsonl"
    assert sample["figures"] and sample["figures"][0]["figure_id"] == "sample_fig_ticker_tape"
    errors = list(manifest_validator.iter_errors(sample))
    assert not errors, [error.message for error in errors]


def _broken_manifests() -> dict[str, dict[str, Any]]:
    base = _sample_manifest()
    cases: dict[str, dict[str, Any]] = {}

    missing_format = copy.deepcopy(base)
    missing_format.pop("format_version")
    cases["missing_format_version"] = missing_format

    wrong_format = copy.deepcopy(base)
    wrong_format["format_version"] = "q1-import-v2"
    cases["wrong_format_version"] = wrong_format

    missing_entities = copy.deepcopy(base)
    missing_entities.pop("entities")
    cases["missing_entities"] = missing_entities

    entities_wrong_type = copy.deepcopy(base)
    entities_wrong_type["entities"] = ["sources.jsonl"]
    cases["entities_wrong_type"] = entities_wrong_type

    missing_source_entity = copy.deepcopy(base)
    missing_source_entity["entities"].pop("sources")
    cases["entities_missing_sources"] = missing_source_entity

    name_wrong_type = copy.deepcopy(base)
    name_wrong_type["name"] = 123
    cases["name_wrong_type"] = name_wrong_type

    name_empty = copy.deepcopy(base)
    name_empty["name"] = ""
    cases["name_empty"] = name_empty

    subject_not_in_enum = copy.deepcopy(base)
    subject_not_in_enum["subject"] = "astrology"
    cases["subject_not_in_enum"] = subject_not_in_enum

    unknown_field = copy.deepcopy(base)
    unknown_field["unexpected_field"] = True
    cases["unknown_top_level_field"] = unknown_field

    figures_wrong_type = copy.deepcopy(base)
    figures_wrong_type["figures"] = {}
    cases["figures_wrong_type"] = figures_wrong_type

    figure_sha_invalid = copy.deepcopy(base)
    figure_sha_invalid["figures"][0]["sha256"] = "ABC"
    cases["figure_sha256_invalid"] = figure_sha_invalid

    figure_media_invalid = copy.deepcopy(base)
    figure_media_invalid["figures"][0]["media_type"] = "image/gif"
    cases["figure_media_type_invalid"] = figure_media_invalid

    figure_size_zero = copy.deepcopy(base)
    figure_size_zero["figures"][0]["size_bytes"] = 0
    cases["figure_size_not_positive"] = figure_size_zero

    entity_path_absolute = copy.deepcopy(base)
    entity_path_absolute["entities"]["sources"] = "/abs/sources.jsonl"
    cases["entity_path_absolute"] = entity_path_absolute

    entity_path_backslash = copy.deepcopy(base)
    entity_path_backslash["entities"]["questions"] = "entities\\questions.jsonl"
    cases["entity_path_backslash"] = entity_path_backslash

    return cases


@pytest.mark.parametrize(
    ("case_name", "manifest"),
    sorted(_broken_manifests().items()),
)
def test_bad_manifest_is_rejected(
    manifest_validator: Draft202012Validator,
    case_name: str,
    manifest: dict[str, Any],
) -> None:
    errors = list(manifest_validator.iter_errors(manifest))
    assert errors, f"{case_name} should be rejected by manifest.schema.json"


# ---------- 教学路径样板可被 TeachingPathCreate 校验 ----------


def test_teaching_path_samples_validate_with_teaching_path_create() -> None:
    sample_files = sorted(TEACHING_PATHS_DIR.glob("*.json"))
    names = {path.name for path in sample_files}
    assert {"physics-senior.json", "math-senior.json"} <= names
    parsed: dict[str, TeachingPathCreate] = {}
    for path in sample_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        model = TeachingPathCreate.model_validate(data)
        assert model.name
        assert model.stage == "senior"
        assert model.volume_rules
        assert model.node_overrides == []
        round_trip = TeachingPathCreate.model_validate(model.model_dump())
        assert round_trip.model_dump() == model.model_dump()
        parsed[path.name] = model
    physics_paths = {str(rule.teaching_path) for rule in parsed["physics-senior.json"].volume_rules}
    assert {"normal", "skip", "pending"} <= physics_paths
    math_paths = {str(rule.teaching_path) for rule in parsed["math-senior.json"].volume_rules}
    assert math_paths == {"normal"}
    assert parsed["physics-senior.json"].subject == "physics"
    assert parsed["math-senior.json"].subject == "math"


# ---------- contracts-v3.md 实现状态注记 ----------


def test_contracts_v3_top_note_lists_implementation_status() -> None:
    text = CONTRACTS_V3_FILE.read_text(encoding="utf-8")
    title = "# V3 契约草案（数据包、无账号、AI Agent、客户端 Agent、打印）\n"
    assert text.startswith(title)
    head, marker, body = text.partition("## 0. 通用约定")
    assert marker == "## 0. 通用约定"
    assert "实现状态（2026-12-29" in head
    assert "S1 第三周" in head
    assert "草案语义未改" in head
    for keyword in (
        "已实现",
        "未实现",
        "health/capabilities",
        "sources",
        "knowledge-nodes",
        "knowledge-edges",
        "questions",
        "reviews",
        "jobs",
        "auth",
        "ingest",
        "teaching-paths",
        "59",
    ):
        assert keyword in head, f"contracts-v3 status note missing {keyword!r}"
    for v3_keyword in (
        "LibraryManifest",
        "SyncState",
        "ExportPackage",
        "ImportJob",
        "BackupPackage",
        "LocalProfile",
        "MergeRequest",
        "PersonalOverride",
        "Share",
        "Contribution",
        "AIProviderConfig",
        "AssistantSession",
        "AssistantToolCall",
        "AssistantSuggestion",
        "AgentTask",
        "Printer",
        "PrintJob",
    ):
        assert v3_keyword in head, (
            f"contracts-v3 status note missing unimplemented item {v3_keyword!r}"
        )
    assert body.lstrip("\n").startswith("- 所有接口前缀")
    for heading in (
        "## 1. 数据包",
        "## 2. 无账号本地档案与合并",
        "## 3. 个性化覆盖与 AI 修改",
        "## 4. 分享与主库贡献",
        "## 5. 问派蒙 AI Agent 与本地 API 配置",
        "## 6. 客户端 Agent（设备代理）",
        "## 7. 打印机与打印任务",
        "## 8. 实现顺序（S1 起）",
    ):
        assert heading in body, f"contracts-v3 draft body missing {heading!r}"
    for snippet in (
        '"instance_role": "official"',
        "POST /api/v1/agents/pair/start",
        "POST /api/v1/admin/imports",
        "POST /api/v1/admin/backups/restore",
        "POST /api/v1/personal-overrides/batch-upload",
        "POST /api/v1/print-jobs",
    ):
        assert snippet in body, f"contracts-v3 draft body missing {snippet!r}"
