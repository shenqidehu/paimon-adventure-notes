"""TASK-S1-D3-01：出处簿（sources）数据层、许可校验与 API 的离线测试。

全部数据库文件都落在 pytest 的 ``tmp_path``；不使用 conftest 的默认 ``client``
夹具写库，避免在仓库内生成 ``server/data/q1.db``。
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app import __version__
from app.api.sources import validate_usage_scope
from app.config import REPO_ROOT, load_settings
from app.db import apply_migrations, connect
from app.db.transaction import transaction
from app.errors import (
    AppError,
    BadRequestError,
    ConflictError,
    NotFoundError,
    UnprocessableError,
)
from app.repositories.sources import (
    SOURCE_COLUMNS,
    create_source,
    get_source,
    update_source,
    update_source_checked,
)
from app.schemas.sources import SourceOut

SOURCE_SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "source.schema.json"
SOURCE_SCHEMA: dict[str, Any] = json.loads(SOURCE_SCHEMA_PATH.read_text(encoding="utf-8"))
SOURCE_VALIDATOR = Draft202012Validator(SOURCE_SCHEMA)
SOURCE_FIELDS: tuple[str, ...] = tuple(SOURCE_SCHEMA["required"])
LOCATOR_FIELDS: tuple[str, ...] = tuple(SOURCE_SCHEMA["properties"]["locator"]["required"])
AI_INFO_FIELDS: tuple[str, ...] = tuple(SOURCE_SCHEMA["properties"]["ai_info"]["required"])

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
SOURCE_ID_RE = re.compile(r"^src_[0-9a-f]{32}$")

Q1_ENV_VARS: tuple[str, ...] = ("Q1_INSTANCE_ROLE", "Q1_UPSTREAM_PUBLISH", "Q1_DB_PATH")

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    "sources-test.db",
    "persist-test.db",
    "SELECT ",
    "INSERT ",
    "DROP TABLE",
    'File "',
)

_FULL_LOCATOR: dict[str, str | None] = {
    "page": "P1",
    "question_no": None,
    "chapter": None,
    "section": None,
    "clause": None,
    "note": None,
}

_FULL_AI_INFO: dict[str, Any] = {
    "generated": False,
    "model": None,
    "prompt_version": None,
    "generated_at": None,
    "validated": None,
    "notes": None,
}

VALID_VERIFICATION: dict[str, Any] = {
    "method": "manual_review",
    "verified_by": "acc_reviewer",
    "result": "核对通过",
}

#: 用于测试路径参数鲁棒性的畸形/恶意出处条目 ID（不含 ``/``，避免改变路径段数）。
SPECIAL_IDS: tuple[str, ...] = (
    "src_missing",
    "not-a-source-id",
    "src_中文标识",
    "src_' OR '1'='1",
    'src_"; DROP TABLE sources; --',
    "src_%27%20OR%201=1--",
    "src_()*!~<script>alert(1)",
    "src_emoji_😀",
    "src_" + "a" * 4096,
)


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


def _use_temp_db(monkeypatch: pytest.MonkeyPatch, db_path: Path) -> None:
    """清空 Q1_* 环境变量后把 ``Q1_DB_PATH`` 指向临时目录中的数据库。"""
    for name in Q1_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))


@pytest.fixture()
def api_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[TestClient]:
    """指向 tmp_path 独立数据库的 TestClient（每条用例独立 DB，不碰仓库 server/data）。"""
    from app.main import create_app

    _use_temp_db(monkeypatch, tmp_path / "sources-test.db")
    with TestClient(create_app()) as test_client:
        yield test_client


def _parse_utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析后的时间。"""
    assert isinstance(value, str), value
    assert UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _assert_source_schema(payload: dict[str, Any]) -> None:
    """用 ``source.schema.json`` 校验响应 JSON，并核对 17 个字段齐全。"""
    errors = sorted(SOURCE_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    assert not errors, errors
    assert set(payload) == set(SOURCE_FIELDS)
    assert len(SOURCE_FIELDS) == 17
    assert set(payload) == set(SOURCE_COLUMNS)


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径或框架内部路径。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error(response: httpx.Response, status_code: int, code: str) -> dict[str, Any]:
    """断言统一错误格式、状态码、错误码与无内部信息泄露，返回 ``error`` 字典。"""
    assert response.status_code == status_code, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)
    _assert_no_internal_leak(response)
    return error


def _encoded_source_path(source_id: str) -> str:
    """把任意 ID 编码为 ``/api/v1/sources/{id}`` 路径（保留为单个路径段）。"""
    return "/api/v1/sources/" + quote(source_id, safe="")


def make_source(client: TestClient, **overrides: Any) -> dict[str, Any]:
    """用最小合法请求创建出处条目（overrides 覆盖或补充字段），断言 201 并返回 JSON。"""
    payload: dict[str, Any] = {
        "level": "A",
        "source_type": "textbook",
        "name": "人教版高中数学教材（测试数据）",
        "entered_by": "acc_tester",
    }
    payload.update(overrides)
    response = client.post("/api/v1/sources", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_source_schema(data)
    return data


_BASE_CREATE: dict[str, Any] = {
    "level": "A",
    "source_type": "textbook",
    "name": "及格来源（测试数据）",
    "entered_by": "acc_tester",
}


def _create_payload(**changes: Any) -> dict[str, Any]:
    """以最小合法创建体为底，覆盖指定字段。"""
    payload: dict[str, Any] = dict(_BASE_CREATE)
    payload.update(changes)
    return payload


def _without(payload: dict[str, Any], *keys: str) -> dict[str, Any]:
    """返回去掉指定键的浅拷贝（用于构造缺字段的非法请求体）。"""
    copied: dict[str, Any] = dict(payload)
    for key in keys:
        copied.pop(key, None)
    return copied


def _rich_create_payload() -> dict[str, Any]:
    """返回字段尽量填满的合法创建请求体（用于 PATCH/核验/持久化测试）。"""
    return {
        "level": "B",
        "source_type": "study_guide",
        "name": "初始名称（测试数据）",
        "version": "2019年版",
        "locator": {
            "page": "P1",
            "question_no": "T1",
            "chapter": "第一章",
            "section": "第一节",
            "clause": "1.1",
            "note": "初始定位",
        },
        "url": "https://example.com/initial",
        "retrieved_at": "2026-12-20T08:00:00+08:00",
        "entered_by": "acc_author",
        "license_note": "初始许可备注",
        "usage_scope": "personal",
        "ai_info": {
            "generated": True,
            "model": "local-model-a",
            "prompt_version": "v1",
            "generated_at": "2026-12-20T01:00:00Z",
            "validated": False,
            "notes": "初始 AI 备注",
        },
    }


def _list(client: TestClient, **params: Any) -> dict[str, Any]:
    """请求列表并断言 200、结构、id 升序与每个条目符合 source 契约。"""
    response = client.get("/api/v1/sources", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    for item in payload["items"]:
        _assert_source_schema(item)
    return payload


def _set_source_status(client: TestClient, source_id: str, status: str) -> None:
    """测试夹具：直接 SQL 把出处条目的审核状态置为 ``status``（仅用于准备/验证数据）。

    ``status`` 已从 PATCH 请求模型移除，只能经把关台流转改变；本函数绕开 HTTP 只为在
    实体测试里快速造出非 ``draft`` 行（如 ``approved`` 行用于 ``usage_scope=global``
    许可矩阵），不改 ``version`` 版次字符串、``updated_at`` 等其它列。
    """
    conn = connect(client.app.state.settings.db_path)  # type: ignore[attr-defined]
    try:
        cursor = conn.execute("UPDATE sources SET status = ? WHERE id = ?", (status, source_id))
        assert cursor.rowcount == 1
    finally:
        conn.close()


def _seed_catalog(client: TestClient) -> dict[str, dict[str, Any]]:
    """创建 6 条覆盖不同 level/source_type/usage_scope/status 的条目并返回命名映射。

    非 ``draft`` 状态由测试夹具直接 SQL 置位（PATCH 已不接受 ``status``）；``usage_scope``
    仍走 PATCH：``global`` 行先置为 ``approved``/``approved_with_changes`` 再提升范围。
    """
    specs: dict[str, tuple[str, str, str, str]] = {
        "a_textbook_global": ("A", "textbook", "approved", "global"),
        "a_textbook_personal": ("A", "textbook", "approved", "personal"),
        "b_study_global": ("B", "study_guide", "approved", "global"),
        "c_web_draft": ("C", "web", "draft", "local_only"),
        "b_gaokao_global_changed": ("B", "gaokao_real", "approved_with_changes", "global"),
        "b_study_pending": ("B", "study_guide", "pending_review", "local_only"),
    }
    items: dict[str, dict[str, Any]] = {}
    for key, (level, source_type, target_status, target_scope) in specs.items():
        created = make_source(
            client,
            name=f"列表样本-{key}（测试数据）",
            level=level,
            source_type=source_type,
            usage_scope="personal",
        )
        if target_status != "draft":
            _set_source_status(client, created["id"], target_status)
        if target_scope != "personal":
            response = client.patch(
                f"/api/v1/sources/{created['id']}", json={"usage_scope": target_scope}
            )
            assert response.status_code == 200, response.text
        fetched = client.get(f"/api/v1/sources/{created['id']}")
        assert fetched.status_code == 200, fetched.text
        created = fetched.json()
        _assert_source_schema(created)
        assert created["level"] == level and created["source_type"] == source_type
        assert created["status"] == target_status and created["usage_scope"] == target_scope
        items[key] = created
    return items


# ---------------------------------------------------------------------------
# 底层单元：errors、transaction、validate_usage_scope 纯函数
# ---------------------------------------------------------------------------


def test_app_error_hierarchy_and_public_fields() -> None:
    not_found = NotFoundError("SOURCE_NOT_FOUND", "Source not found")
    assert isinstance(not_found, AppError)
    assert isinstance(not_found, Exception)
    assert not_found.status_code == 404
    assert not_found.code == "SOURCE_NOT_FOUND"
    assert not_found.message == "Source not found"
    assert not_found.details == {}

    details = {"field": "usage_scope"}
    unprocessable = UnprocessableError("USAGE_SCOPE_NOT_ALLOWED", "Not allowed", details)
    assert unprocessable.status_code == 422
    assert unprocessable.code == "USAGE_SCOPE_NOT_ALLOWED"
    assert unprocessable.message == "Not allowed"
    assert unprocessable.details == details
    assert unprocessable.details is not details

    assert BadRequestError("EMPTY_UPDATE", "Empty update").status_code == 400
    assert ConflictError("CONFLICT", "Conflict").status_code == 409
    assert AppError("BOOM", "Boom").status_code == 500


def test_transaction_commits_rolls_back_and_rejects_nested(tmp_path: Path) -> None:
    conn = connect(tmp_path / "tx.db")
    try:
        conn.execute("CREATE TABLE tx_probe (value INTEGER PRIMARY KEY)")
        assert conn.in_transaction is False

        with transaction(conn) as tx_conn:
            assert tx_conn is conn
            assert conn.in_transaction is True
            conn.execute("INSERT INTO tx_probe (value) VALUES (?)", (1,))
        assert conn.in_transaction is False

        with pytest.raises(ValueError, match="boom"):
            with transaction(conn):
                conn.execute("INSERT INTO tx_probe (value) VALUES (?)", (2,))
                raise ValueError("boom")
        assert conn.in_transaction is False

        with pytest.raises(RuntimeError):
            with transaction(conn):
                with transaction(conn):
                    pass
        assert conn.in_transaction is False

        conn.execute("INSERT INTO tx_probe (value) VALUES (?)", (3,))
        rows = [row[0] for row in conn.execute("SELECT value FROM tx_probe ORDER BY value")]
        assert rows == [1, 3]
    finally:
        conn.close()


def test_source_columns_match_actual_table(tmp_path: Path) -> None:
    """仓储层列清单 SOURCE_COLUMNS 的顺序与 0002 迁移建出的 sources 表完全一致。"""
    conn = connect(tmp_path / "columns.db")
    try:
        applied = apply_migrations(conn)
        assert {1, 2, 3} <= set(applied)
        actual = tuple(row["name"] for row in conn.execute("PRAGMA table_info(sources)"))
    finally:
        conn.close()
    assert actual == SOURCE_COLUMNS
    assert len(actual) == 17


@pytest.mark.parametrize(
    ("level", "source_type", "status", "usage_scope"),
    [
        ("A", "textbook", "approved", "global"),
        ("B", "study_guide", "approved", "global"),
        ("A", "curriculum_standard", "approved_with_changes", "global"),
        ("B", "gaokao_real", "approved_with_changes", "global"),
        ("A", "self_authored", "approved", "global"),
        ("A", "ai_generated", "approved_with_changes", "global"),
        ("C", "web", "draft", "local_only"),
        ("C", "user_upload", "rejected", "personal"),
        ("A", "textbook", "archived", "personal"),
    ],
)
def test_validate_usage_scope_allows_valid_combinations(
    level: str, source_type: str, status: str, usage_scope: str
) -> None:
    validate_usage_scope(level, source_type, status, usage_scope)


@pytest.mark.parametrize(
    ("level", "source_type", "status", "usage_scope"),
    [
        ("A", "textbook", "draft", "global"),
        ("A", "textbook", "pending_review", "global"),
        ("A", "textbook", "rejected", "global"),
        ("A", "textbook", "archived", "global"),
        ("C", "textbook", "approved", "global"),
        ("C", "curriculum_standard", "approved_with_changes", "global"),
        ("A", "user_upload", "approved", "global"),
        ("B", "web", "approved_with_changes", "global"),
        ("C", "user_upload", "approved", "global"),
    ],
)
def test_validate_usage_scope_rejects_disallowed_global_combinations(
    level: str, source_type: str, status: str, usage_scope: str
) -> None:
    with pytest.raises(UnprocessableError) as excinfo:
        validate_usage_scope(level, source_type, status, usage_scope)
    error = excinfo.value
    assert error.status_code == 422
    assert error.code == "USAGE_SCOPE_NOT_ALLOWED"
    assert error.details == {"field": "usage_scope"}


# ---------------------------------------------------------------------------
# 1–2. 创建：最小默认值与全字段往返
# ---------------------------------------------------------------------------


def test_create_minimal_source_returns_defaults(api_client: TestClient) -> None:
    before = datetime.now(UTC)
    response = api_client.post("/api/v1/sources", json=_BASE_CREATE)
    after = datetime.now(UTC)

    assert response.status_code == 201, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    _assert_source_schema(payload)
    SourceOut.model_validate(payload)

    assert SOURCE_ID_RE.match(payload["id"])
    assert len(payload["id"]) == 36
    assert payload["level"] == "A"
    assert payload["source_type"] == "textbook"
    assert payload["name"] == "及格来源（测试数据）"
    assert payload["entered_by"] == "acc_tester"
    assert payload["status"] == "draft"
    assert payload["usage_scope"] == "local_only"
    assert payload["verification_records"] == []

    locator = payload["locator"]
    assert set(locator) == set(LOCATOR_FIELDS)
    assert all(value is None for value in locator.values())

    ai_info = payload["ai_info"]
    assert set(ai_info) == set(AI_INFO_FIELDS)
    assert ai_info["generated"] is False
    assert all(ai_info[key] is None for key in AI_INFO_FIELDS if key != "generated")

    for field in ("version", "url", "retrieved_at", "reviewed_by", "license_note"):
        assert payload[field] is None, field

    created_at = _parse_utc_iso(payload["created_at"])
    updated_at = _parse_utc_iso(payload["updated_at"])
    assert created_at == updated_at
    assert before - timedelta(seconds=1) <= created_at <= after + timedelta(seconds=1)


def test_create_full_source_roundtrips_all_fields(api_client: TestClient) -> None:
    payload: dict[str, Any] = {
        "level": "B",
        "source_type": "study_guide",
        "name": "五年高考三年模拟·高中数学（测试数据）",
        "version": "2020年修订",
        "locator": {
            "page": "P12",
            "question_no": "例3",
            "chapter": "第六章",
            "section": "平面向量及其应用",
            "clause": "6.1",
            "note": "公开目录信息（测试数据）",
        },
        "url": "https://example.com/books/math?edition=2020&lang=zh",
        "retrieved_at": "2026-12-26T23:30:00+08:00",
        "entered_by": "acc_author",
        "license_note": "公开目录信息；正文仅本地使用",
        "usage_scope": "personal",
        "ai_info": {
            "generated": True,
            "model": "local-model-placeholder",
            "prompt_version": "v3",
            "generated_at": "2026-12-26T15:00:00Z",
            "validated": True,
            "notes": "AI 辅助整理（测试数据）",
        },
    }
    response = api_client.post("/api/v1/sources", json=payload)
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_source_schema(created)

    assert SOURCE_ID_RE.match(created["id"])
    assert created["level"] == "B"
    assert created["source_type"] == "study_guide"
    assert created["name"] == payload["name"]
    assert created["version"] == "2020年修订"
    assert created["locator"] == payload["locator"]
    assert created["url"] == payload["url"]
    assert created["retrieved_at"] == "2026-12-26T15:30:00.000+00:00"
    assert created["entered_by"] == "acc_author"
    assert created["reviewed_by"] is None
    assert created["status"] == "draft"
    assert created["verification_records"] == []
    assert created["license_note"] == payload["license_note"]
    assert created["usage_scope"] == "personal"
    assert created["ai_info"] == {
        **payload["ai_info"],
        "generated_at": "2026-12-26T15:00:00.000+00:00",
    }
    _parse_utc_iso(created["created_at"])
    _parse_utc_iso(created["updated_at"])

    fetched = api_client.get(f"/api/v1/sources/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-12-26T15:30:00Z", "2026-12-26T15:30:00.000+00:00"),
        ("2026-12-26T15:30:00+00:00", "2026-12-26T15:30:00.000+00:00"),
        ("2026-12-26T23:30:00+08:00", "2026-12-26T15:30:00.000+00:00"),
        ("2026-12-26T10:30:00.123456-05:00", "2026-12-26T15:30:00.123+00:00"),
        ("2026-12-26T15:30:00.5Z", "2026-12-26T15:30:00.500+00:00"),
    ],
)
def test_create_converts_retrieved_at_to_utc_milliseconds(
    api_client: TestClient, raw: str, expected: str
) -> None:
    created = make_source(api_client, retrieved_at=raw)
    assert created["retrieved_at"] == expected
    fetched = api_client.get(f"/api/v1/sources/{created['id']}").json()
    assert fetched["retrieved_at"] == expected


def test_create_accepts_z_and_offsets_for_ai_generated_at(api_client: TestClient) -> None:
    ai_info = {
        "generated": True,
        "model": "local-model-placeholder",
        "prompt_version": "v1",
        "generated_at": "2026-12-26T23:30:00.25+08:00",
        "validated": None,
        "notes": None,
    }
    created = make_source(api_client, ai_info=ai_info)
    assert created["ai_info"]["generated_at"] == "2026-12-26T15:30:00.250+00:00"
    assert created["ai_info"]["generated"] is True
    assert created["ai_info"]["validated"] is None


# ---------------------------------------------------------------------------
# 3. 创建校验 422
# ---------------------------------------------------------------------------

INVALID_CREATE_PAYLOADS: list[tuple[str, dict[str, Any]]] = [
    ("missing-entered-by", _without(_BASE_CREATE, "entered_by")),
    ("missing-name", _without(_BASE_CREATE, "name")),
    ("missing-level", _without(_BASE_CREATE, "level")),
    ("missing-source-type", _without(_BASE_CREATE, "source_type")),
    ("empty-body", {}),
    ("empty-name", _create_payload(name="")),
    ("blank-name", _create_payload(name="   ")),
    ("name-too-long", _create_payload(name="长" * 501)),
    ("empty-entered-by", _create_payload(entered_by="")),
    ("blank-entered-by", _create_payload(entered_by="\t\n")),
    ("invalid-level", _create_payload(level="D")),
    ("lowercase-level", _create_payload(level="a")),
    ("null-level", _create_payload(level=None)),
    ("invalid-source-type", _create_payload(source_type="blog")),
    ("invalid-usage-scope", _create_payload(usage_scope="public")),
    ("null-usage-scope", _create_payload(usage_scope=None)),
    ("url-javascript", _create_payload(url="javascript:alert(1)")),
    ("url-ftp", _create_payload(url="ftp://example.com/file")),
    ("url-data", _create_payload(url="data:text/plain;base64,SGVsbG8=")),
    ("url-no-scheme", _create_payload(url="example.com/path")),
    ("url-relative", _create_payload(url="/api/v1/sources")),
    ("url-empty", _create_payload(url="")),
    ("url-blank", _create_payload(url="   ")),
    ("url-leading-space", _create_payload(url=" https://example.com/path")),
    ("url-trailing-space", _create_payload(url="https://example.com/path ")),
    ("url-inner-space", _create_payload(url="https://example.com/a b")),
    ("url-no-host", _create_payload(url="https://")),
    ("url-broken-ipv6", _create_payload(url="http://[::1")),
    ("retrieved-at-naive", _create_payload(retrieved_at="2026-12-27T01:00:00")),
    ("retrieved-at-date-only", _create_payload(retrieved_at="2026-12-27")),
    ("retrieved-at-garbage", _create_payload(retrieved_at="not-a-date")),
    ("locator-null", _create_payload(locator=None)),
    ("locator-empty-object", _create_payload(locator={})),
    ("locator-missing-subfields", _create_payload(locator={"page": "1"})),
    ("locator-extra-subfield", _create_payload(locator={**_FULL_LOCATOR, "extra": "x"})),
    ("locator-subfield-wrong-type", _create_payload(locator={**_FULL_LOCATOR, "page": 12})),
    ("ai-info-null", _create_payload(ai_info=None)),
    ("ai-info-empty-object", _create_payload(ai_info={})),
    ("ai-info-missing-subfields", _create_payload(ai_info={"generated": True})),
    ("ai-info-missing-generated", _create_payload(ai_info=_without(_FULL_AI_INFO, "generated"))),
    ("ai-info-extra-subfield", _create_payload(ai_info={**_FULL_AI_INFO, "extra": "x"})),
    (
        "ai-info-generated-at-naive",
        _create_payload(ai_info={**_FULL_AI_INFO, "generated_at": "2026-12-27T01:00:00"}),
    ),
    ("unknown-top-level-field", _create_payload(foo="bar")),
    ("server-managed-id", _create_payload(id="src_0123456789abcdef0123456789abcdef")),
    ("server-managed-status", _create_payload(status="approved")),
    ("server-managed-reviewed-by", _create_payload(reviewed_by="acc_reviewer")),
    ("server-managed-verification-records", _create_payload(verification_records=[])),
    ("server-managed-created-at", _create_payload(created_at="2026-12-27T01:00:00Z")),
    ("server-managed-updated-at", _create_payload(updated_at="2026-12-27T01:00:00Z")),
]


@pytest.mark.parametrize(
    "payload",
    [pytest.param(payload, id=case) for case, payload in INVALID_CREATE_PAYLOADS],
)
def test_create_rejects_invalid_payload_with_unified_422(
    api_client: TestClient, payload: dict[str, Any]
) -> None:
    response = api_client.post("/api/v1/sources", json=payload)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    listed = api_client.get("/api/v1/sources")
    assert listed.status_code == 200
    assert listed.json() == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "ftp://example.com/file",
        "example.com/path",
        " https://example.com/path",
    ],
)
def test_create_url_error_does_not_echo_input(api_client: TestClient, bad_url: str) -> None:
    response = api_client.post("/api/v1/sources", json=_create_payload(url=bad_url))
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert bad_url not in response.text
    assert "alert" not in response.text


def test_create_rejects_non_object_body(api_client: TestClient) -> None:
    for body in ([], "text", 123):
        response = api_client.post("/api/v1/sources", json=body)
        _assert_error(response, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/sources").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


# ---------------------------------------------------------------------------
# 4. 许可规则（global 仅 A/B 且非 user_upload/web 且已通过/修改后通过）
# ---------------------------------------------------------------------------


def test_create_global_scope_on_draft_is_rejected(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/sources", json=_create_payload(usage_scope="global"))
    error = _assert_error(response, 422, "USAGE_SCOPE_NOT_ALLOWED")
    assert error["details"] == {"field": "usage_scope"}
    assert api_client.get("/api/v1/sources").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_create_global_scope_rejected_even_for_level_a(api_client: TestClient) -> None:
    payload = _create_payload(level="A", source_type="curriculum_standard", usage_scope="global")
    response = api_client.post("/api/v1/sources", json=payload)
    error = _assert_error(response, 422, "USAGE_SCOPE_NOT_ALLOWED")
    assert error["details"] == {"field": "usage_scope"}


@pytest.mark.parametrize(
    ("level", "source_type", "usage_scope"),
    [
        ("C", "web", "personal"),
        ("C", "user_upload", "personal"),
        ("C", "ai_generated", "local_only"),
        ("C", "user_upload", "local_only"),
        ("A", "textbook", "personal"),
        ("B", "web", "local_only"),
        ("A", "user_upload", "personal"),
    ],
)
def test_create_personal_and_local_only_allowed_for_any_level_and_type(
    api_client: TestClient, level: str, source_type: str, usage_scope: str
) -> None:
    created = make_source(api_client, level=level, source_type=source_type, usage_scope=usage_scope)
    assert created["level"] == level
    assert created["source_type"] == source_type
    assert created["usage_scope"] == usage_scope
    assert created["status"] == "draft"


@pytest.mark.parametrize(
    ("level", "source_type"),
    [
        ("A", "textbook"),
        ("B", "study_guide"),
        ("A", "curriculum_standard"),
        ("B", "gaokao_real"),
        ("A", "self_authored"),
        ("A", "ai_generated"),
    ],
)
def test_patch_to_global_allowed_for_approved_a_or_b_sources(
    api_client: TestClient, level: str, source_type: str
) -> None:
    created = make_source(api_client, level=level, source_type=source_type)
    _set_source_status(api_client, created["id"], "approved")
    response = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"usage_scope": "global"},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    _assert_source_schema(updated)
    assert updated["status"] == "approved"
    assert updated["usage_scope"] == "global"
    assert updated["level"] == level and updated["source_type"] == source_type
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == updated


def test_global_allowed_with_approved_with_changes(api_client: TestClient) -> None:
    created = make_source(api_client)
    rejected = api_client.patch(f"/api/v1/sources/{created['id']}", json={"usage_scope": "global"})
    _assert_error(rejected, 422, "USAGE_SCOPE_NOT_ALLOWED")
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == created

    _set_source_status(api_client, created["id"], "approved_with_changes")
    response = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"usage_scope": "global"},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["status"] == "approved_with_changes"
    assert updated["usage_scope"] == "global"


def test_global_allowed_after_status_then_scope_in_two_steps(api_client: TestClient) -> None:
    created = make_source(api_client)
    _set_source_status(api_client, created["id"], "approved")
    approved = api_client.get(f"/api/v1/sources/{created['id']}")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["usage_scope"] == "local_only"

    promoted = api_client.patch(f"/api/v1/sources/{created['id']}", json={"usage_scope": "global"})
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["usage_scope"] == "global"
    assert promoted.json()["status"] == "approved"
    assert promoted.json()["level"] == "A"


@pytest.mark.parametrize(
    ("level", "source_type"),
    [
        ("C", "textbook"),
        ("C", "curriculum_standard"),
        ("A", "user_upload"),
        ("B", "web"),
        ("C", "web"),
        ("C", "user_upload"),
    ],
)
def test_patch_global_rejected_for_disallowed_level_or_type(
    api_client: TestClient, level: str, source_type: str
) -> None:
    created = make_source(
        api_client, level=level, source_type=source_type, name="待驳回许可的条目（测试数据）"
    )
    _set_source_status(api_client, created["id"], "approved")
    before = api_client.get(f"/api/v1/sources/{created['id']}").json()
    assert before["status"] == "approved"

    response = api_client.patch(f"/api/v1/sources/{created['id']}", json={"usage_scope": "global"})
    error = _assert_error(response, 422, "USAGE_SCOPE_NOT_ALLOWED")
    assert error["details"] == {"field": "usage_scope"}
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == before


def test_global_record_guards_level_type_and_status(api_client: TestClient) -> None:
    created = make_source(api_client, level="A", source_type="textbook")
    _set_source_status(api_client, created["id"], "approved")
    promoted = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"usage_scope": "global"},
    )
    assert promoted.status_code == 200, promoted.text
    before = promoted.json()
    assert before["status"] == "approved"

    bad_patches: list[dict[str, Any]] = [
        {"level": "C"},
        {"source_type": "web"},
        {"source_type": "user_upload"},
        {"license_note": "看似无害的备注", "source_type": "web"},
    ]
    for bad_patch in bad_patches:
        response = api_client.patch(f"/api/v1/sources/{created['id']}", json=bad_patch)
        error = _assert_error(response, 422, "USAGE_SCOPE_NOT_ALLOWED")
        assert error["details"] == {"field": "usage_scope"}
        assert api_client.get(f"/api/v1/sources/{created['id']}").json() == before

    # status 已从 PATCH 模型移除：直接改审核状态一律 422 VALIDATION_ERROR，且不落库
    status_patches: list[dict[str, Any]] = [
        {"status": "draft"},
        {"status": "pending_review"},
        {"status": "rejected"},
        {"status": "archived"},
        {"level": "C", "status": "draft"},
        {"usage_scope": "personal", "status": "draft"},
    ]
    for status_patch in status_patches:
        response = api_client.patch(f"/api/v1/sources/{created['id']}", json=status_patch)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
        assert api_client.get(f"/api/v1/sources/{created['id']}").json() == before


def test_global_record_can_return_to_personal_scope(api_client: TestClient) -> None:
    created = make_source(api_client)
    _set_source_status(api_client, created["id"], "approved")
    promoted = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"usage_scope": "global"},
    )
    assert promoted.status_code == 200, promoted.text

    relaxed = api_client.patch(f"/api/v1/sources/{created['id']}", json={"usage_scope": "personal"})
    assert relaxed.status_code == 200, relaxed.text
    assert relaxed.json()["usage_scope"] == "personal"

    downgraded = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"level": "C", "source_type": "web"},
    )
    assert downgraded.status_code == 200, downgraded.text
    payload = downgraded.json()
    assert payload["level"] == "C"
    assert payload["source_type"] == "web"
    assert payload["usage_scope"] == "personal"
    # 审核状态只能经把关台流转：降级 level/source_type 不会把 approved 改回 draft
    assert payload["status"] == "approved"


def test_patch_non_scope_fields_on_global_record_is_allowed(api_client: TestClient) -> None:
    created = make_source(api_client)
    _set_source_status(api_client, created["id"], "approved")
    promoted = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"usage_scope": "global"},
    )
    assert promoted.status_code == 200, promoted.text
    response = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"name": "更名（测试数据）", "license_note": "备注更新（测试数据）"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["name"] == "更名（测试数据）"
    assert payload["license_note"] == "备注更新（测试数据）"
    assert payload["usage_scope"] == "global"
    assert payload["status"] == "approved"
    assert payload["level"] == "A"
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == payload


# ---------------------------------------------------------------------------
# 5. GET 单个与畸形 ID
# ---------------------------------------------------------------------------


def test_get_source_returns_created_record(api_client: TestClient) -> None:
    created = make_source(api_client, version="2021年版", license_note="备注（测试数据）")
    response = api_client.get(f"/api/v1/sources/{created['id']}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == created
    _assert_source_schema(response.json())


@pytest.mark.parametrize(
    "bad_id",
    SPECIAL_IDS,
    ids=[f"special-id-{index}" for index in range(len(SPECIAL_IDS))],
)
def test_get_source_with_unknown_or_hostile_id_returns_404(
    api_client: TestClient, bad_id: str
) -> None:
    response = api_client.get(_encoded_source_path(bad_id))
    error = _assert_error(response, 404, "SOURCE_NOT_FOUND")
    assert error["details"] == {}
    assert bad_id not in response.text
    assert api_client.get("/api/v1/sources").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


# ---------------------------------------------------------------------------
# 6. 列表与分页
# ---------------------------------------------------------------------------


def test_list_sources_empty_returns_empty_items_and_null_cursor(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/sources")
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}


def test_list_sources_default_returns_all_sorted_by_id(api_client: TestClient) -> None:
    seeded = _seed_catalog(api_client)
    assert len(seeded) == 6
    expected_ids = sorted(item["id"] for item in seeded.values())
    payload = _list(api_client)
    assert [item["id"] for item in payload["items"]] == expected_ids
    assert payload["next_cursor"] is None
    assert len(payload["items"]) == 6
    assert len(set(expected_ids)) == 6


FILTER_CASES: list[tuple[str, dict[str, str], set[str]]] = [
    ("level-A", {"level": "A"}, {"a_textbook_global", "a_textbook_personal"}),
    (
        "level-B",
        {"level": "B"},
        {"b_study_global", "b_gaokao_global_changed", "b_study_pending"},
    ),
    ("level-C", {"level": "C"}, {"c_web_draft"}),
    (
        "status-approved",
        {"status": "approved"},
        {"a_textbook_global", "a_textbook_personal", "b_study_global"},
    ),
    (
        "status-approved-with-changes",
        {"status": "approved_with_changes"},
        {"b_gaokao_global_changed"},
    ),
    ("status-pending-review", {"status": "pending_review"}, {"b_study_pending"}),
    (
        "source-type-textbook",
        {"source_type": "textbook"},
        {"a_textbook_global", "a_textbook_personal"},
    ),
    (
        "source-type-study-guide",
        {"source_type": "study_guide"},
        {"b_study_global", "b_study_pending"},
    ),
    (
        "usage-scope-global",
        {"usage_scope": "global"},
        {"a_textbook_global", "b_study_global", "b_gaokao_global_changed"},
    ),
    ("usage-scope-personal", {"usage_scope": "personal"}, {"a_textbook_personal"}),
    ("usage-scope-local-only", {"usage_scope": "local_only"}, {"c_web_draft", "b_study_pending"}),
    (
        "level-A-and-status-approved",
        {"level": "A", "status": "approved"},
        {"a_textbook_global", "a_textbook_personal"},
    ),
    ("level-B-and-status-approved", {"level": "B", "status": "approved"}, {"b_study_global"}),
    (
        "level-B-and-usage-scope-global",
        {"level": "B", "usage_scope": "global"},
        {"b_study_global", "b_gaokao_global_changed"},
    ),
    (
        "source-type-textbook-and-status-approved",
        {"source_type": "textbook", "status": "approved"},
        {"a_textbook_global", "a_textbook_personal"},
    ),
    (
        "all-four-filters",
        {"level": "A", "status": "approved", "source_type": "textbook", "usage_scope": "global"},
        {"a_textbook_global"},
    ),
    ("no-match-level-C-global", {"level": "C", "usage_scope": "global"}, set()),
    ("no-match-source-type-web-approved", {"source_type": "web", "status": "approved"}, set()),
]


@pytest.mark.parametrize(
    ("params", "expected_keys"),
    [pytest.param(params, keys, id=name) for name, params, keys in FILTER_CASES],
)
def test_list_sources_filters_single_and_combined(
    api_client: TestClient, params: dict[str, str], expected_keys: set[str]
) -> None:
    seeded = _seed_catalog(api_client)
    expected_ids = {seeded[key]["id"] for key in expected_keys}
    payload = _list(api_client, **params)
    returned_ids = {item["id"] for item in payload["items"]}
    assert returned_ids == expected_ids
    assert payload["next_cursor"] is None
    for item in payload["items"]:
        for key, value in params.items():
            assert item[key] == value, key


def test_list_pagination_walks_all_pages_without_gaps_or_duplicates(
    api_client: TestClient,
) -> None:
    created = [make_source(api_client, name=f"分页样本-{index}（测试数据）") for index in range(5)]
    all_ids = sorted(item["id"] for item in created)
    assert len(set(all_ids)) == 5

    collected: list[str] = []
    page_sizes: list[int] = []
    seen_cursors: set[str] = set()
    cursor: str | None = None
    for _ in range(10):
        params: dict[str, Any] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list(api_client, **params)
        page_ids = [item["id"] for item in payload["items"]]
        collected.extend(page_ids)
        page_sizes.append(len(page_ids))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert len(page_ids) == 2
        assert cursor == page_ids[-1]
        assert cursor not in seen_cursors
        seen_cursors.add(cursor)
    else:
        pytest.fail("分页在 10 页内没有结束")

    assert page_sizes == [2, 2, 1]
    assert collected == all_ids
    assert len(collected) == len(set(collected)) == 5
    assert collected == sorted(collected)


def test_list_pagination_with_filter_and_limit_bounds(api_client: TestClient) -> None:
    seeded = _seed_catalog(api_client)
    approved_ids = sorted(
        seeded[key]["id"] for key in ("a_textbook_global", "a_textbook_personal", "b_study_global")
    )

    first = _list(api_client, status="approved", limit=1)
    assert [item["id"] for item in first["items"]] == approved_ids[:1]
    assert first["next_cursor"] == approved_ids[0]

    second = _list(api_client, status="approved", limit=1, cursor=first["next_cursor"])
    assert [item["id"] for item in second["items"]] == approved_ids[1:2]
    assert second["next_cursor"] == approved_ids[1]

    third = _list(api_client, status="approved", limit=1, cursor=second["next_cursor"])
    assert [item["id"] for item in third["items"]] == approved_ids[2:3]
    assert third["next_cursor"] is None

    max_page = _list(api_client, limit=200)
    assert len(max_page["items"]) == 6
    assert max_page["next_cursor"] is None


def test_list_cursor_beyond_all_ids_returns_empty_page(api_client: TestClient) -> None:
    _seed_catalog(api_client)
    assert _list(api_client, cursor="zzzz-大于所有-id-的游标") == {
        "items": [],
        "next_cursor": None,
        "total": 6,
    }
    assert _list(api_client, cursor="src_ffffffffffffffffffffffffffffffff") == {
        "items": [],
        "next_cursor": None,
        "total": 6,
    }


def test_list_cursor_with_sql_injection_is_treated_as_literal(api_client: TestClient) -> None:
    created = make_source(api_client)
    # ``~``（0x7E）大于 ``s``（0x73）：作为字面量游标比所有 ``src_...`` ID 都大，故无结果；
    # 若游标被拼进 SQL 导致注入生效，则应返回已有记录。
    assert _list(api_client, cursor="~~~' OR '1'='1") == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }
    assert _list(api_client, cursor="~~~'; DROP TABLE sources; --") == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }
    remaining = _list(api_client)
    assert [item["id"] for item in remaining["items"]] == [created["id"]]


INVALID_LIST_QUERIES: list[tuple[str, dict[str, Any]]] = [
    ("limit-zero", {"limit": 0}),
    ("limit-negative", {"limit": -1}),
    ("limit-too-large", {"limit": 201}),
    ("limit-not-int", {"limit": "abc"}),
    ("limit-injection", {"limit": "1; DROP TABLE sources"}),
    ("invalid-level", {"level": "D"}),
    ("lowercase-level", {"level": "a"}),
    ("invalid-status", {"status": "published"}),
    ("invalid-source-type", {"source_type": "blog"}),
    ("invalid-usage-scope", {"usage_scope": "public"}),
    ("level-injection", {"level": "A' OR '1'='1"}),
]


@pytest.mark.parametrize(
    "params",
    [pytest.param(params, id=name) for name, params in INVALID_LIST_QUERIES],
)
def test_list_rejects_invalid_query_params_with_422(
    api_client: TestClient, params: dict[str, Any]
) -> None:
    make_source(api_client)
    response = api_client.get("/api/v1/sources", params=params)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert "DROP TABLE" not in response.text


# ---------------------------------------------------------------------------
# 7. PATCH 部分更新
# ---------------------------------------------------------------------------

PATCH_FIELD_CASES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    ("name", {"name": "更新后的名称（2026）"}, {"name": "更新后的名称（2026）"}),
    ("version", {"version": "2021年修订"}, {"version": "2021年修订"}),
    ("level", {"level": "A"}, {"level": "A"}),
    ("source_type", {"source_type": "textbook"}, {"source_type": "textbook"}),
    ("usage_scope", {"usage_scope": "local_only"}, {"usage_scope": "local_only"}),
    ("license_note", {"license_note": "更新后的许可备注"}, {"license_note": "更新后的许可备注"}),
    ("reviewed_by", {"reviewed_by": "acc_reviewer"}, {"reviewed_by": "acc_reviewer"}),
    (
        "url",
        {"url": "https://example.org/updated?a=1&b=2"},
        {"url": "https://example.org/updated?a=1&b=2"},
    ),
    (
        "retrieved_at",
        {"retrieved_at": "2026-12-27T08:00:00+08:00"},
        {"retrieved_at": "2026-12-27T00:00:00.000+00:00"},
    ),
    (
        "locator",
        {
            "locator": {
                "page": "P99",
                "question_no": "例9",
                "chapter": "第九章",
                "section": "平面向量",
                "clause": "9.9",
                "note": "更新后的定位",
            }
        },
        {
            "locator": {
                "page": "P99",
                "question_no": "例9",
                "chapter": "第九章",
                "section": "平面向量",
                "clause": "9.9",
                "note": "更新后的定位",
            }
        },
    ),
    (
        "ai_info",
        {
            "ai_info": {
                "generated": False,
                "model": None,
                "prompt_version": "v2",
                "generated_at": "2026-12-27T02:30:00+09:00",
                "validated": True,
                "notes": "人工复核（测试数据）",
            }
        },
        {
            "ai_info": {
                "generated": False,
                "model": None,
                "prompt_version": "v2",
                "generated_at": "2026-12-26T17:30:00.000+00:00",
                "validated": True,
                "notes": "人工复核（测试数据）",
            }
        },
    ),
]


@pytest.mark.parametrize(
    ("patch", "expected"),
    [pytest.param(patch, expected, id=name) for name, patch, expected in PATCH_FIELD_CASES],
)
def test_patch_each_field_is_applied_and_others_unchanged(
    api_client: TestClient, patch: dict[str, Any], expected: dict[str, Any]
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    assert created.status_code == 201, created.text
    before = created.json()
    _assert_source_schema(before)
    time.sleep(0.02)

    response = api_client.patch(f"/api/v1/sources/{before['id']}", json=patch)
    assert response.status_code == 200, response.text
    after = response.json()
    _assert_source_schema(after)

    for field, value in expected.items():
        assert after[field] == value, field
    skip_fields = {"updated_at", *patch.keys()}
    for field, value in before.items():
        if field in skip_fields:
            continue
        assert after[field] == value, field
    assert after["id"] == before["id"]
    assert after["created_at"] == before["created_at"]
    assert after["entered_by"] == before["entered_by"]
    assert after["verification_records"] == []

    created_at = _parse_utc_iso(after["created_at"])
    updated_at = _parse_utc_iso(after["updated_at"])
    assert updated_at > created_at
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == after


@pytest.mark.parametrize(
    "status_value",
    [
        "draft",
        "pending_review",
        "approved",
        "approved_with_changes",
        "rejected",
        "archived",
        "published",
        None,
    ],
)
def test_patch_status_is_rejected_with_422_and_row_unchanged(
    api_client: TestClient, status_value: Any
) -> None:
    """PATCH 不再接受 ``status``（合法枚举值/非法值/null 均 422），状态与版本不变、不落库。"""
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    assert created.status_code == 201, created.text
    before = created.json()
    assert before["status"] == "draft"
    assert before["version"] == "2019年版"

    response = api_client.patch(f"/api/v1/sources/{before['id']}", json={"status": status_value})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


def test_patch_status_mixed_with_valid_fields_is_rejected_atomically(
    api_client: TestClient,
) -> None:
    """合法字段与 ``status`` 混传：整个请求 422，合法字段也不落库（状态/版本不变）。"""
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    response = api_client.patch(
        f"/api/v1/sources/{before['id']}",
        json={
            "name": "不应写入的名称（测试数据）",
            "license_note": "不应写入的备注",
            "status": "approved",
        },
    )
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


@pytest.mark.parametrize("field", ["version", "url", "retrieved_at", "reviewed_by", "license_note"])
def test_patch_single_nullable_field_explicit_null_clears_it(
    api_client: TestClient, field: str
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    assert created.status_code == 201
    before = created.json()
    if field == "reviewed_by":
        reviewed = api_client.patch(
            f"/api/v1/sources/{before['id']}", json={"reviewed_by": "acc_reviewer"}
        )
        assert reviewed.status_code == 200
        before = reviewed.json()
    assert before[field] is not None

    response = api_client.patch(f"/api/v1/sources/{before['id']}", json={field: None})
    assert response.status_code == 200, response.text
    after = response.json()
    assert after[field] is None
    for other_field, value in before.items():
        if other_field in (field, "updated_at"):
            continue
        assert after[other_field] == value, other_field
    _assert_source_schema(after)
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == after


def test_patch_explicit_null_clears_all_nullable_fields_together(api_client: TestClient) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    reviewed = api_client.patch(
        f"/api/v1/sources/{before['id']}", json={"reviewed_by": "acc_reviewer"}
    )
    assert reviewed.status_code == 200
    before = reviewed.json()

    response = api_client.patch(
        f"/api/v1/sources/{before['id']}",
        json={
            "version": None,
            "url": None,
            "retrieved_at": None,
            "reviewed_by": None,
            "license_note": None,
        },
    )
    assert response.status_code == 200, response.text
    after = response.json()
    for field in ("version", "url", "retrieved_at", "reviewed_by", "license_note"):
        assert after[field] is None, field
    for field, value in before.items():
        if field in ("updated_at", "version", "url", "retrieved_at", "reviewed_by", "license_note"):
            continue
        assert after[field] == value, field
    _assert_source_schema(after)


_NON_NULLABLE_FIELDS: tuple[str, ...] = (
    "level",
    "source_type",
    "name",
    "locator",
    "usage_scope",
    "ai_info",
)


@pytest.mark.parametrize("field", _NON_NULLABLE_FIELDS)
def test_patch_rejects_explicit_null_for_non_nullable_fields(
    api_client: TestClient, field: str
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    response = api_client.patch(f"/api/v1/sources/{before['id']}", json={field: None})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


def test_patch_with_mixed_null_and_valid_fields_is_rejected_atomically(
    api_client: TestClient,
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    response = api_client.patch(
        f"/api/v1/sources/{before['id']}",
        json={"name": None, "license_note": "不应写入（测试数据）"},
    )
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


@pytest.mark.parametrize(
    "patch",
    [
        pytest.param({"id": "src_0123456789abcdef0123456789abcdef"}, id="id"),
        pytest.param({"entered_by": "acc_other"}, id="entered_by"),
        pytest.param({"created_at": "2026-12-27T00:00:00Z"}, id="created_at"),
        pytest.param({"updated_at": "2026-12-27T00:00:00Z"}, id="updated_at"),
        pytest.param({"verification_records": []}, id="verification_records"),
        pytest.param({"status": "approved"}, id="status"),
        pytest.param({"status": None}, id="status-null"),
        pytest.param({"name": "合法字段", "status": "approved"}, id="valid-plus-status"),
        pytest.param({"unknown": 1}, id="unknown"),
        pytest.param({"license_note": "合法字段", "id": "src_x"}, id="valid-plus-forbidden"),
    ],
)
def test_patch_rejects_immutable_and_unknown_fields(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    response = api_client.patch(f"/api/v1/sources/{before['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


def test_patch_empty_object_returns_400_empty_update_without_changes(
    api_client: TestClient,
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    response = api_client.patch(f"/api/v1/sources/{before['id']}", json={})
    error = _assert_error(response, 400, "EMPTY_UPDATE")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


def test_patch_missing_source_returns_404_before_route_level_checks(
    api_client: TestClient,
) -> None:
    missing = "src_" + "0" * 32
    for patch in (
        {"name": "新名字"},
        {},
        {"usage_scope": "global"},
        {"license_note": "备注（测试数据）"},
    ):
        response = api_client.patch(f"/api/v1/sources/{missing}", json=patch)
        error = _assert_error(response, 404, "SOURCE_NOT_FOUND")
        assert error["details"] == {}
        assert missing not in response.text
    # 模型层校验先于路由存在性检查：不可空字段显式 null、已移除的 status 字段 → 422
    # （即使目标不存在也先返回 422）
    for invalid_patch in (
        {"name": None},
        {"status": "approved"},
        {"status": None},
        {"status": "approved", "usage_scope": "global"},
    ):
        response = api_client.patch(f"/api/v1/sources/{missing}", json=invalid_patch)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    assert api_client.get("/api/v1/sources").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


INVALID_PATCHES: list[tuple[str, dict[str, Any]]] = [
    ("empty-name", {"name": ""}),
    ("blank-name", {"name": "   "}),
    ("name-too-long", {"name": "名" * 501}),
    ("invalid-level", {"level": "D"}),
    ("lowercase-level", {"level": "a"}),
    ("invalid-source-type", {"source_type": "blog"}),
    ("status-unknown-field", {"status": "published"}),
    ("invalid-usage-scope", {"usage_scope": "public"}),
    ("url-javascript", {"url": "javascript:alert(1)"}),
    ("url-ftp", {"url": "ftp://example.com"}),
    ("url-empty", {"url": ""}),
    ("url-no-host", {"url": "https://"}),
    ("retrieved-at-naive", {"retrieved_at": "2026-12-27T01:00:00"}),
    ("retrieved-at-garbage", {"retrieved_at": "yesterday"}),
    ("locator-empty", {"locator": {}}),
    ("locator-incomplete", {"locator": {"page": "1"}}),
    ("locator-extra", {"locator": {**_FULL_LOCATOR, "extra": "x"}}),
    ("ai-info-empty", {"ai_info": {}}),
    ("ai-info-incomplete", {"ai_info": {"generated": True}}),
    ("ai-info-extra", {"ai_info": {**_FULL_AI_INFO, "extra": "x"}}),
    ("ai-info-naive-date", {"ai_info": {**_FULL_AI_INFO, "generated_at": "2026-12-27T01:00:00"}}),
]


@pytest.mark.parametrize(
    "patch",
    [pytest.param(patch, id=name) for name, patch in INVALID_PATCHES],
)
def test_patch_rejects_invalid_field_values_with_422(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    created = api_client.post("/api/v1/sources", json=_rich_create_payload())
    before = created.json()
    response = api_client.patch(f"/api/v1/sources/{before['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{before['id']}").json() == before


def test_patch_sequential_updates_keep_valid_timestamps(api_client: TestClient) -> None:
    created = make_source(api_client)
    previous_updated = created["updated_at"]
    for index in range(3):
        time.sleep(0.02)
        response = api_client.patch(
            f"/api/v1/sources/{created['id']}", json={"license_note": f"第{index + 1}次更新"}
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert _parse_utc_iso(payload["updated_at"]) > _parse_utc_iso(previous_updated)
        assert _parse_utc_iso(payload["updated_at"]) >= _parse_utc_iso(payload["created_at"])
        assert payload["created_at"] == created["created_at"]
        previous_updated = payload["updated_at"]


# ---------------------------------------------------------------------------
# 8. 核验记录追加
# ---------------------------------------------------------------------------


def test_append_verification_without_time_fills_server_utc_now(api_client: TestClient) -> None:
    created = make_source(api_client)
    before = datetime.now(UTC)
    response = api_client.post(
        f"/api/v1/sources/{created['id']}/verifications",
        json={
            "method": "manual_review",
            "verified_by": "acc_reviewer",
            "result": "人工核对教材页码一致",
        },
    )
    after = datetime.now(UTC)

    assert response.status_code == 201, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    _assert_source_schema(payload)
    SourceOut.model_validate(payload)
    assert payload["id"] == created["id"]

    records = payload["verification_records"]
    assert len(records) == 1
    record = records[0]
    assert set(record) == {"method", "verified_at", "verified_by", "result", "note"}
    assert record["method"] == "manual_review"
    assert record["verified_by"] == "acc_reviewer"
    assert record["result"] == "人工核对教材页码一致"
    assert record["note"] is None
    verified_at = _parse_utc_iso(record["verified_at"])
    assert before - timedelta(seconds=1) <= verified_at <= after + timedelta(seconds=1)

    for field, value in created.items():
        if field in ("updated_at", "verification_records"):
            continue
        assert payload[field] == value, field
    assert _parse_utc_iso(payload["updated_at"]) >= _parse_utc_iso(created["updated_at"])
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == payload


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-12-27T09:30:00.5+08:00", "2026-12-27T01:30:00.500+00:00"),
        ("2026-12-27T01:30:00Z", "2026-12-27T01:30:00.000+00:00"),
        ("2026-12-26T20:30:00-05:00", "2026-12-27T01:30:00.000+00:00"),
        ("2026-12-27T01:30:00+00:00", "2026-12-27T01:30:00.000+00:00"),
    ],
)
def test_append_verification_with_explicit_time_converts_to_utc(
    api_client: TestClient, raw: str, expected: str
) -> None:
    created = make_source(api_client)
    response = api_client.post(
        f"/api/v1/sources/{created['id']}/verifications",
        json={
            "method": "independent_recalculation",
            "verified_at": raw,
            "verified_by": "acc_checker",
            "result": "独立验算一致",
            "note": "逐项复核",
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    _assert_source_schema(payload)
    record = payload["verification_records"][0]
    assert record["verified_at"] == expected
    assert record["note"] == "逐项复核"
    assert record["method"] == "independent_recalculation"
    assert record["verified_by"] == "acc_checker"
    assert record["result"] == "独立验算一致"
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == payload


def test_append_multiple_verifications_preserve_order_and_accept_all_methods(
    api_client: TestClient,
) -> None:
    created = make_source(api_client)
    methods = [
        "independent_recalculation",
        "cross_source_agreement",
        "textbook_cross_check",
        "manual_review",
        "other",
    ]
    expected_records: list[dict[str, Any]] = []
    for index, method in enumerate(methods):
        response = api_client.post(
            f"/api/v1/sources/{created['id']}/verifications",
            json={
                "method": method,
                "verified_by": f"acc_checker_{index}",
                "result": f"第{index + 1}次核验通过",
                "note": None if index % 2 else f"核验备注 {index + 1}",
            },
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        records = payload["verification_records"]
        assert len(records) == index + 1
        expected_records.append(records[-1])
        assert records == expected_records
        assert _parse_utc_iso(payload["updated_at"]) >= _parse_utc_iso(created["updated_at"])

    fetched = api_client.get(f"/api/v1/sources/{created['id']}").json()
    _assert_source_schema(fetched)
    assert [record["method"] for record in fetched["verification_records"]] == methods
    assert [record["result"] for record in fetched["verification_records"]] == [
        f"第{index + 1}次核验通过" for index in range(len(methods))
    ]
    assert fetched["verification_records"] == expected_records
    for record in fetched["verification_records"]:
        _parse_utc_iso(record["verified_at"])
    for field, value in created.items():
        if field in ("updated_at", "verification_records"):
            continue
        assert fetched[field] == value, field


INVALID_VERIFICATION_PAYLOADS: list[tuple[str, dict[str, Any]]] = [
    ("missing-method", _without(VALID_VERIFICATION, "method")),
    ("invalid-method", {**VALID_VERIFICATION, "method": "guess"}),
    ("null-method", {**VALID_VERIFICATION, "method": None}),
    ("missing-verified-by", _without(VALID_VERIFICATION, "verified_by")),
    ("empty-verified-by", {**VALID_VERIFICATION, "verified_by": ""}),
    ("blank-verified-by", {**VALID_VERIFICATION, "verified_by": "  "}),
    ("missing-result", _without(VALID_VERIFICATION, "result")),
    ("empty-result", {**VALID_VERIFICATION, "result": ""}),
    ("blank-result", {**VALID_VERIFICATION, "result": " \t"}),
    ("naive-verified-at", {**VALID_VERIFICATION, "verified_at": "2026-12-27T09:30:00"}),
    ("bad-verified-at", {**VALID_VERIFICATION, "verified_at": "not-a-time"}),
    ("unknown-field", {**VALID_VERIFICATION, "extra": "x"}),
    ("note-wrong-type", {**VALID_VERIFICATION, "note": 123}),
    ("empty-object", {}),
]


@pytest.mark.parametrize(
    "payload",
    [pytest.param(payload, id=name) for name, payload in INVALID_VERIFICATION_PAYLOADS],
)
def test_append_verification_rejects_invalid_payload_with_422(
    api_client: TestClient, payload: dict[str, Any]
) -> None:
    created = make_source(api_client)
    response = api_client.post(f"/api/v1/sources/{created['id']}/verifications", json=payload)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == created


def test_append_verification_to_missing_source_returns_404(api_client: TestClient) -> None:
    missing = "src_" + "f" * 32
    response = api_client.post(f"/api/v1/sources/{missing}/verifications", json=VALID_VERIFICATION)
    error = _assert_error(response, 404, "SOURCE_NOT_FOUND")
    assert error["details"] == {}
    assert missing not in response.text
    assert api_client.get("/api/v1/sources").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


# ---------------------------------------------------------------------------
# 9. DELETE
# ---------------------------------------------------------------------------


def test_delete_source_returns_204_without_body_and_removes_record(
    api_client: TestClient,
) -> None:
    first = make_source(api_client, name="待删除一（测试数据）")
    second = make_source(api_client, name="保留二（测试数据）")

    response = api_client.delete(f"/api/v1/sources/{first['id']}")
    assert response.status_code == 204
    assert response.content == b""
    assert "json" not in response.headers.get("content-type", "")

    gone = api_client.get(f"/api/v1/sources/{first['id']}")
    error = _assert_error(gone, 404, "SOURCE_NOT_FOUND")
    assert error["details"] == {}
    again = api_client.delete(f"/api/v1/sources/{first['id']}")
    _assert_error(again, 404, "SOURCE_NOT_FOUND")

    listed = _list(api_client)
    assert [item["id"] for item in listed["items"]] == [second["id"]]
    assert listed["next_cursor"] is None
    remaining = api_client.get(f"/api/v1/sources/{second['id']}")
    assert remaining.status_code == 200
    assert remaining.json() == second


def test_delete_missing_or_hostile_source_id_returns_404(api_client: TestClient) -> None:
    for missing in ("src_missing", "src_' OR '1'='1", "中文不存在的id"):
        response = api_client.delete(_encoded_source_path(missing))
        error = _assert_error(response, 404, "SOURCE_NOT_FOUND")
        assert error["details"] == {}
        assert missing not in response.text
    make_source(api_client)
    assert len(_list(api_client)["items"]) == 1


# ---------------------------------------------------------------------------
# 10. 持久化与隔离
# ---------------------------------------------------------------------------


def test_posted_data_persists_across_app_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    db_path = tmp_path / "persist-test.db"
    _use_temp_db(monkeypatch, db_path)
    rich = _rich_create_payload()
    rich["name"] = "跨实例持久化（测试数据）"

    with TestClient(create_app()) as first_client:
        created_response = first_client.post("/api/v1/sources", json=rich)
        assert created_response.status_code == 201, created_response.text
        created = created_response.json()
        verified = first_client.post(
            f"/api/v1/sources/{created['id']}/verifications",
            json=VALID_VERIFICATION,
        )
        assert verified.status_code == 201, verified.text
        before_close = first_client.get(f"/api/v1/sources/{created['id']}").json()

    assert db_path.exists()
    assert db_path.stat().st_size > 0

    with TestClient(create_app()) as second_client:
        fetched = second_client.get(f"/api/v1/sources/{created['id']}")
        assert fetched.status_code == 200
        assert fetched.json() == before_close
        assert fetched.json()["name"] == "跨实例持久化（测试数据）"
        assert fetched.json()["locator"]["chapter"] == "第一章"
        assert len(fetched.json()["verification_records"]) == 1
        patched = second_client.patch(
            f"/api/v1/sources/{created['id']}", json={"license_note": "第二次会话更新（测试数据）"}
        )
        assert patched.status_code == 200, patched.text
        updated = patched.json()
        assert updated["license_note"] == "第二次会话更新（测试数据）"

    with TestClient(create_app()) as third_client:
        final = third_client.get(f"/api/v1/sources/{created['id']}").json()
        assert final == updated
        assert final["license_note"] == "第二次会话更新（测试数据）"
        assert [item["id"] for item in _list(third_client)["items"]] == [created["id"]]

    raw_conn = sqlite3.connect(str(db_path))
    try:
        row = raw_conn.execute(
            "SELECT locator, ai_info FROM sources WHERE id = ?", (created["id"],)
        ).fetchone()
    finally:
        raw_conn.close()
    assert row is not None
    locator_raw, ai_info_raw = row
    assert "第一章" in locator_raw
    assert "\\u" not in locator_raw
    assert "local-model-a" in ai_info_raw
    assert "初始 AI 备注" in ai_info_raw
    assert "\\u" not in ai_info_raw


def test_health_and_capabilities_never_create_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    default_db = load_settings().db_path
    assert default_db == REPO_ROOT / "server" / "data" / "q1.db"
    existed_before = default_db.exists()
    with TestClient(create_app()) as meta_client:
        assert meta_client.get("/api/v1/health").status_code == 200
        capabilities = meta_client.get("/api/v1/capabilities")
        assert capabilities.status_code == 200
        assert capabilities.json() == {
            "instance_role": "self_hosted",
            "upstream_publish": False,
            "features": [],
        }
    assert default_db.exists() == existed_before, "health/capabilities 不得创建默认数据库"

    lazy_db = tmp_path / "lazy" / "q1.db"
    _use_temp_db(monkeypatch, lazy_db)
    with TestClient(create_app()) as lazy_client:
        assert not lazy_db.exists()
        assert not lazy_db.parent.exists()
        listed = lazy_client.get("/api/v1/sources")
        assert listed.status_code == 200
        assert listed.json() == {"items": [], "next_cursor": None, "total": 0}
    assert lazy_db.exists()
    assert lazy_db.stat().st_size > 0
    assert default_db.exists() == existed_before


def test_meta_routes_unchanged_with_sources_router_mounted(api_client: TestClient) -> None:
    health = api_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": __version__}
    capabilities = api_client.get("/api/v1/capabilities")
    assert capabilities.status_code == 200
    assert capabilities.json() == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }


def test_openapi_lists_source_routes(api_client: TestClient) -> None:
    response = api_client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert {"get", "post"} <= set(paths["/api/v1/sources"])
    assert {"get", "patch", "delete"} <= set(paths["/api/v1/sources/{source_id}"])
    assert "post" in paths["/api/v1/sources/{source_id}/verifications"]
    list_params = {param["name"]: param for param in paths["/api/v1/sources"]["get"]["parameters"]}
    assert {"level", "status", "source_type", "usage_scope", "limit", "cursor"} == set(list_params)
    limit_schema = list_params["limit"]["schema"]
    assert limit_schema["default"] == 50
    assert limit_schema["minimum"] == 1
    assert limit_schema["maximum"] == 200


# ---------------------------------------------------------------------------
# 11. SQL 注入字符串与畸形输入鲁棒性
# ---------------------------------------------------------------------------


def test_sql_injection_strings_are_stored_and_read_back_verbatim(api_client: TestClient) -> None:
    payload: dict[str, Any] = {
        "level": "C",
        "source_type": "web",
        "name": "x'); DROP TABLE sources; -- 中文注入样本",
        "version": "1'; UPDATE sources SET level='A'; --",
        "locator": {
            "page": "P1'); DELETE FROM sources; --",
            "question_no": "1 OR 1=1",
            "chapter": "第六章",
            "section": "'; SELECT * FROM sqlite_master; --",
            "clause": '" OR ""="',
            "note": "'); DROP TABLE sources; --",
        },
        "url": "https://example.com/search?q='%20OR%201=1--&x=%27",
        "entered_by": "acc' OR '1'='1",
        "license_note": "'; UPDATE sources SET usage_scope='global'; --",
        "usage_scope": "local_only",
    }
    response = api_client.post("/api/v1/sources", json=payload)
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_source_schema(created)
    for field in ("name", "version", "locator", "url", "entered_by", "license_note"):
        assert created[field] == payload[field], field
    assert created["level"] == "C"
    assert created["status"] == "draft"
    assert created["usage_scope"] == "local_only"

    fetched = api_client.get(f"/api/v1/sources/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created
    listed = _list(api_client)
    assert [item["id"] for item in listed["items"]] == [created["id"]]

    other = make_source(api_client, name="表仍可写（测试数据）")
    deleted = api_client.delete(f"/api/v1/sources/{created['id']}")
    assert deleted.status_code == 204
    remaining = _list(api_client)
    assert [item["id"] for item in remaining["items"]] == [other["id"]]
    assert api_client.get(f"/api/v1/sources/{other['id']}").status_code == 200


def test_sql_injection_in_patch_verification_and_delete_stays_inert(api_client: TestClient) -> None:
    created = make_source(api_client)
    injection_result = "核验'); DELETE FROM sources; --"
    response = api_client.post(
        f"/api/v1/sources/{created['id']}/verifications",
        json={
            "method": "other",
            "verified_by": "acc' OR '1'='1",
            "result": injection_result,
            "note": "'); UPDATE sources SET level='A'; --",
        },
    )
    assert response.status_code == 201, response.text
    record = response.json()["verification_records"][0]
    assert record["result"] == injection_result
    assert record["verified_by"] == "acc' OR '1'='1"
    assert record["note"] == "'); UPDATE sources SET level='A'; --"

    patched = api_client.patch(
        f"/api/v1/sources/{created['id']}",
        json={"name": "更新'); DROP TABLE sources; --", "reviewed_by": "acc'; --"},
    )
    assert patched.status_code == 200, patched.text
    payload = patched.json()
    assert payload["name"] == "更新'); DROP TABLE sources; --"
    assert payload["reviewed_by"] == "acc'; --"
    assert payload["level"] == created["level"]
    assert payload["verification_records"] == [record]
    assert _list(api_client)["items"][0]["id"] == created["id"]
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == payload

    hostile_delete = api_client.delete(_encoded_source_path("src_'; DROP TABLE sources; --"))
    _assert_error(hostile_delete, 404, "SOURCE_NOT_FOUND")
    assert api_client.get(f"/api/v1/sources/{created['id']}").json() == payload
    assert api_client.get("/api/v1/sources").status_code == 200


@pytest.mark.parametrize(
    "bad_id",
    SPECIAL_IDS,
    ids=[f"special-id-{index}" for index in range(len(SPECIAL_IDS))],
)
def test_hostile_source_id_is_a_404_for_every_source_route(
    api_client: TestClient, bad_id: str
) -> None:
    path = _encoded_source_path(bad_id)
    for response in (
        api_client.get(path),
        api_client.patch(path, json={"name": "改名"}),
        api_client.delete(path),
        api_client.post(f"{path}/verifications", json=VALID_VERIFICATION),
    ):
        error = _assert_error(response, 404, "SOURCE_NOT_FOUND")
        assert error["details"] == {}
        assert bad_id not in response.text

    invalid_body = api_client.patch(path, json={"name": None})
    _assert_error(invalid_body, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/sources").status_code == 200


def test_oversized_source_id_returns_404_not_500(api_client: TestClient) -> None:
    oversized = "src_" + "b" * 10000
    response = api_client.get(_encoded_source_path(oversized))
    error = _assert_error(response, 404, "SOURCE_NOT_FOUND")
    assert error["details"] == {}
    assert oversized not in response.text
    patched = api_client.patch(_encoded_source_path(oversized), json={"name": "改名"})
    _assert_error(patched, 404, "SOURCE_NOT_FOUND")
    deleted = api_client.delete(_encoded_source_path(oversized))
    _assert_error(deleted, 404, "SOURCE_NOT_FOUND")


# ---------------------------------------------------------------------------
# 12. 并发与原子性（D3-01 补充加固：PATCH 的读取→合并→校验→更新必须原子）
# ---------------------------------------------------------------------------


def _repo_create_data() -> dict[str, object]:
    """直接调用仓储层 ``create_source`` 时使用的最小完整数据（字段已按存储格式准备）。"""
    return {
        "level": "A",
        "source_type": "textbook",
        "name": "仓储层直接测试（测试数据）",
        "version": None,
        "locator": {key: None for key in LOCATOR_FIELDS},
        "url": None,
        "retrieved_at": None,
        "entered_by": "acc_tester",
        "license_note": None,
        "usage_scope": "local_only",
        "ai_info": {**{key: None for key in AI_INFO_FIELDS}, "generated": False},
    }


def test_update_source_legacy_function_keeps_unchecked_semantics(tmp_path: Path) -> None:
    """保留既有 ``update_source`` 语义：显式事务内更新并回读，不做许可等业务校验。"""
    conn = connect(tmp_path / "legacy-update.db")
    try:
        applied = apply_migrations(conn)
        assert {1, 2, 3} <= set(applied)
        created = create_source(conn, _repo_create_data())
        before = get_source(conn, created["id"])
        assert before is not None

        renamed = update_source(conn, created["id"], {"name": "旧函数更新（测试数据）"})
        assert renamed is not None
        assert renamed["name"] == "旧函数更新（测试数据）"
        assert renamed["id"] == created["id"]
        assert renamed["created_at"] == created["created_at"]
        assert _parse_utc_iso(renamed["updated_at"]) >= _parse_utc_iso(created["updated_at"])
        assert conn.in_transaction is False
        assert get_source(conn, created["id"]) == renamed

        # 既有入参校验与“不存在返回 None”语义不变，且不留下打开的事务
        with pytest.raises(ValueError):
            update_source(conn, created["id"], {})
        with pytest.raises(ValueError):
            update_source(conn, created["id"], {"entered_by": "acc_other"})
        assert conn.in_transaction is False
        assert update_source(conn, "src_missing", {"name": "无此条目"}) is None
        assert conn.in_transaction is False
        assert get_source(conn, created["id"]) == renamed
    finally:
        conn.close()


def test_update_source_checked_rolls_back_when_check_raises(tmp_path: Path) -> None:
    """原子函数：``check`` 抛 ``AppError`` 时整个事务回滚、数据不变、连接无残留事务。"""
    conn = connect(tmp_path / "checked-update.db")
    try:
        apply_migrations(conn)
        created = create_source(conn, _repo_create_data())
        before = get_source(conn, created["id"])
        assert before is not None
        seen: list[dict[str, object]] = []

        def reject(merged: dict[str, object]) -> None:
            seen.append(merged)
            assert merged["level"] == "A"
            assert merged["usage_scope"] == "local_only"
            assert merged["name"] == "不应写入（测试数据）"
            raise UnprocessableError(
                "USAGE_SCOPE_NOT_ALLOWED", "Not allowed", {"field": "usage_scope"}
            )

        with pytest.raises(UnprocessableError) as excinfo:
            update_source_checked(conn, created["id"], {"name": "不应写入（测试数据）"}, reject)
        assert excinfo.value.status_code == 422
        assert excinfo.value.code == "USAGE_SCOPE_NOT_ALLOWED"
        assert excinfo.value.details == {"field": "usage_scope"}
        assert len(seen) == 1
        assert conn.in_transaction is False
        assert get_source(conn, created["id"]) == before

        # 校验通过：同一事务内写入并回读
        accepted = update_source_checked(
            conn, created["id"], {"name": "校验通过（测试数据）"}, lambda merged: None
        )
        assert accepted is not None
        assert accepted["name"] == "校验通过（测试数据）"
        assert accepted["id"] == created["id"]
        assert conn.in_transaction is False
        assert get_source(conn, created["id"]) == accepted

        # 条目不存在：返回 None、不调用 check、不留下事务
        called: list[dict[str, object]] = []

        def marker(merged: dict[str, object]) -> None:
            called.append(merged)

        assert update_source_checked(conn, "src_missing", {"name": "x"}, marker) is None
        assert called == []
        assert conn.in_transaction is False

        # patch 入口校验先于事务；check 不可调用时抛 TypeError
        with pytest.raises(ValueError):
            update_source_checked(conn, created["id"], {}, marker)
        with pytest.raises(ValueError):
            update_source_checked(conn, created["id"], {"entered_by": "acc_other"}, marker)
        with pytest.raises(TypeError):
            update_source_checked(conn, created["id"], {"name": "x"}, None)  # type: ignore[arg-type]
        assert conn.in_transaction is False
        assert get_source(conn, created["id"]) == accepted
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("downgrade_patch", "downgrade_field", "downgrade_value"),
    [
        pytest.param({"level": "C"}, "level", "C", id="level-to-C"),
        pytest.param({"source_type": "web"}, "source_type", "web", id="source-type-to-web"),
    ],
)
def test_patch_rechecks_license_on_latest_row_under_concurrent_downgrade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
    downgrade_patch: dict[str, str],
    downgrade_field: str,
    downgrade_value: str,
) -> None:
    """并发交错：降级 PATCH 先提交后，另一连接上的 global PATCH 必须按最新行重新校验。

    确定性制造交错：包装仓储 ``get_source``，让 global 请求（线程 A）拿到旧快照
    （``level=A``、已 ``approved``、``local_only``）后暂停；通知降级请求（线程 B，独立
    TestClient/连接）把 ``level`` 改为 ``C`` 或把 ``source_type`` 改为 ``web`` 并提交；
    随后放行 A。加固前，A 会按旧快照通过许可校验再另起事务写入，最终出现
    ``global`` + 非法等级/类型；加固后，A 在写事务内重新读取到降级后的行，抛
    ``USAGE_SCOPE_NOT_ALLOWED``（422）回滚，最终保持降级后的合法状态。
    """
    from app.main import create_app
    from app.repositories import sources as source_repo

    _use_temp_db(monkeypatch, tmp_path / "concurrent-license.db")
    with TestClient(create_app()) as setup_client:
        created = make_source(setup_client, level="A", source_type="textbook")
        _set_source_status(setup_client, created["id"], "approved")
        approved = setup_client.get(f"/api/v1/sources/{created['id']}")
        assert approved.status_code == 200, approved.text
        seed = approved.json()
    assert seed["status"] == "approved"
    assert seed["usage_scope"] == "local_only"
    source_id = seed["id"]

    snapshot_taken = threading.Event()
    downgrade_finished = threading.Event()
    original_get_source = source_repo.get_source
    results: dict[str, Any] = {}
    first_snapshot_pending = True

    def delayed_get_source(conn: sqlite3.Connection, wanted_id: str) -> dict[str, object] | None:
        """首个快照读取（global PATCH）暂停到降级请求完成；后续调用直接走原函数。

        同步路由运行在 FastAPI/AnyIO 线程池的工作线程里，不能用 ``threading.local`` 标记
        调用线程；改用“只暂停第一次命中目标 ID 的快照读取”保证确定性：降级请求线程只有
        等 ``snapshot_taken`` 置位后才发起请求，不会抢在首个快照读取之前。
        """
        nonlocal first_snapshot_pending
        snapshot = original_get_source(conn, wanted_id)
        if first_snapshot_pending and wanted_id == source_id:
            first_snapshot_pending = False
            snapshot_taken.set()
            if not downgrade_finished.wait(timeout=15):
                raise TimeoutError("等待并发降级 PATCH 完成超时")
        return snapshot

    monkeypatch.setattr(source_repo, "get_source", delayed_get_source)

    def worker_global_patch() -> None:
        try:
            with TestClient(create_app()) as client:
                response = client.patch(
                    f"/api/v1/sources/{source_id}", json={"usage_scope": "global"}
                )
                results["a_status"] = response.status_code
                results["a_body"] = response.json()
        except Exception as exc:  # pragma: no cover - 仅记录意外异常供断言报告
            results["a_error"] = f"{type(exc).__name__}: {exc}"

    def worker_downgrade_patch() -> None:
        try:
            if not snapshot_taken.wait(timeout=15):
                raise TimeoutError("等待 global PATCH 取得旧快照超时")
            with TestClient(create_app()) as client:
                response = client.patch(f"/api/v1/sources/{source_id}", json=downgrade_patch)
                results["b_status"] = response.status_code
                results["b_body"] = response.json()
        except Exception as exc:  # pragma: no cover - 仅记录意外异常供断言报告
            results["b_error"] = f"{type(exc).__name__}: {exc}"
        finally:
            downgrade_finished.set()

    thread_a = threading.Thread(target=worker_global_patch, name="patch-global", daemon=True)
    thread_b = threading.Thread(target=worker_downgrade_patch, name="patch-downgrade", daemon=True)
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=30)
    thread_b.join(timeout=30)

    monkeypatch.setattr(source_repo, "get_source", original_get_source)
    assert not thread_a.is_alive(), "global PATCH 线程未在 30 秒内结束"
    assert not thread_b.is_alive(), "降级 PATCH 线程未在 30 秒内结束"
    assert "a_error" not in results, results.get("a_error")
    assert "b_error" not in results, results.get("b_error")
    assert results["b_status"] == 200, results
    assert results["b_body"][downgrade_field] == downgrade_value
    assert results["b_body"]["usage_scope"] == "local_only"
    assert results["a_status"] == 422, results
    error = results["a_body"]["error"]
    assert error["code"] == "USAGE_SCOPE_NOT_ALLOWED"
    assert error["details"] == {"field": "usage_scope"}
    assert isinstance(error["message"], str) and error["message"]

    with TestClient(create_app()) as verify_client:
        final_response = verify_client.get(f"/api/v1/sources/{source_id}")
        assert final_response.status_code == 200
        final = final_response.json()
    _assert_source_schema(final)
    # 被拒绝的 global 请求没有落库：最终状态就是降级请求提交后的状态
    assert final == results["b_body"]
    assert final[downgrade_field] == downgrade_value
    assert final["usage_scope"] == "local_only"
    assert final["status"] == "approved"
    # 最终状态绝不出现 global + 不满足许可的组合
    if final["usage_scope"] == "global":
        assert final["level"] in ("A", "B")
        assert final["source_type"] not in ("user_upload", "web")
        assert final["status"] in ("approved", "approved_with_changes")


def test_patch_after_concurrent_delete_returns_404_without_dirty_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """并发交错：PATCH 取得存在性快照后，另一连接 DELETE 提交；PATCH 必须 404 而非 500/误更新。

    ``update_source_checked`` 在写事务内重新读取时发现行已不存在并返回 ``None``，路由抛
    ``SOURCE_NOT_FOUND``；随后数据库与连接仍处于干净状态，可以正常创建、校验与删除。
    """
    from app.main import create_app
    from app.repositories import sources as source_repo

    _use_temp_db(monkeypatch, tmp_path / "concurrent-delete.db")
    with TestClient(create_app()) as setup_client:
        created = make_source(setup_client, name="并发删除样本（测试数据）")
    source_id = created["id"]

    snapshot_taken = threading.Event()
    delete_finished = threading.Event()
    original_get_source = source_repo.get_source
    results: dict[str, Any] = {}
    first_snapshot_pending = True

    def delayed_get_source(conn: sqlite3.Connection, wanted_id: str) -> dict[str, object] | None:
        """首个快照读取（PATCH 的存在性检查）暂停到 DELETE 提交完成；后续调用直接走原函数。"""
        nonlocal first_snapshot_pending
        snapshot = original_get_source(conn, wanted_id)
        if first_snapshot_pending and wanted_id == source_id:
            first_snapshot_pending = False
            snapshot_taken.set()
            if not delete_finished.wait(timeout=15):
                raise TimeoutError("等待并发 DELETE 完成超时")
        return snapshot

    monkeypatch.setattr(source_repo, "get_source", delayed_get_source)

    def worker_patch() -> None:
        try:
            with TestClient(create_app()) as client:
                response = client.patch(
                    f"/api/v1/sources/{source_id}", json={"name": "不应写入（测试数据）"}
                )
                results["patch_status"] = response.status_code
                results["patch_body"] = response.json()
        except Exception as exc:  # pragma: no cover - 仅记录意外异常供断言报告
            results["patch_error"] = f"{type(exc).__name__}: {exc}"

    def worker_delete() -> None:
        try:
            if not snapshot_taken.wait(timeout=15):
                raise TimeoutError("等待 PATCH 取得快照超时")
            with TestClient(create_app()) as client:
                response = client.delete(f"/api/v1/sources/{source_id}")
                results["delete_status"] = response.status_code
                results["delete_body"] = response.content
        except Exception as exc:  # pragma: no cover - 仅记录意外异常供断言报告
            results["delete_error"] = f"{type(exc).__name__}: {exc}"
        finally:
            delete_finished.set()

    patch_thread = threading.Thread(target=worker_patch, name="patch-after-snapshot", daemon=True)
    delete_thread = threading.Thread(
        target=worker_delete, name="delete-after-snapshot", daemon=True
    )
    patch_thread.start()
    delete_thread.start()
    patch_thread.join(timeout=30)
    delete_thread.join(timeout=30)

    monkeypatch.setattr(source_repo, "get_source", original_get_source)
    assert not patch_thread.is_alive(), "PATCH 线程未在 30 秒内结束"
    assert not delete_thread.is_alive(), "DELETE 线程未在 30 秒内结束"
    assert "patch_error" not in results, results.get("patch_error")
    assert "delete_error" not in results, results.get("delete_error")
    assert results["delete_status"] == 204
    assert results["delete_body"] == b""
    assert results["patch_status"] == 404, results
    assert results["patch_body"]["error"]["code"] == "SOURCE_NOT_FOUND"
    assert results["patch_body"]["error"]["details"] == {}

    with TestClient(create_app()) as client:
        assert client.get(f"/api/v1/sources/{source_id}").status_code == 404
        assert client.get("/api/v1/sources").json() == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }
        # 连接与数据库处于干净、未残留事务的状态：同一应用可继续写入、许可校验与删除
        other = make_source(client, name="删除交错后新建（测试数据）")
        _set_source_status(client, other["id"], "approved")
        promoted = client.patch(
            f"/api/v1/sources/{other['id']}",
            json={"usage_scope": "global"},
        )
        assert promoted.status_code == 200, promoted.text
        assert promoted.json()["usage_scope"] == "global"
        assert client.delete(f"/api/v1/sources/{other['id']}").status_code == 204
        assert client.get("/api/v1/sources").json() == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }


def test_concurrent_patch_and_delete_race_only_yields_allowed_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """多轮真正同时发起的 PATCH 与 DELETE：每轮 PATCH 只能是 200（先提交）或 404（删除已提交）。

    两个线程各自持有独立 TestClient/连接，用 ``threading.Barrier`` 在每一轮同时放行。
    DELETE 始终 204，最终所有条目都不存在；全程不得出现 500，随后数据库仍可正常读写。
    """
    from app.main import create_app

    _use_temp_db(monkeypatch, tmp_path / "concurrent-race.db")
    rounds = 8
    barrier = threading.Barrier(2, timeout=15)
    errors: list[str] = []
    patch_statuses: list[int] = []
    delete_statuses: list[int] = []

    with TestClient(create_app()) as setup_client:
        source_ids = [
            make_source(setup_client, name=f"竞速样本-{index}（测试数据）")["id"]
            for index in range(rounds)
        ]

    def patch_worker() -> None:
        try:
            with TestClient(create_app()) as client:
                for index, source_id in enumerate(source_ids):
                    barrier.wait()
                    response = client.patch(
                        f"/api/v1/sources/{source_id}",
                        json={"name": f"竞速更新-{index}（测试数据）"},
                    )
                    patch_statuses.append(response.status_code)
        except Exception as exc:  # pragma: no cover - 仅记录意外异常供断言报告
            errors.append(f"patch: {type(exc).__name__}: {exc}")
            barrier.abort()

    def delete_worker() -> None:
        try:
            with TestClient(create_app()) as client:
                for source_id in source_ids:
                    barrier.wait()
                    response = client.delete(f"/api/v1/sources/{source_id}")
                    delete_statuses.append(response.status_code)
        except Exception as exc:  # pragma: no cover - 仅记录意外异常供断言报告
            errors.append(f"delete: {type(exc).__name__}: {exc}")
            barrier.abort()

    patch_thread = threading.Thread(target=patch_worker, name="race-patch", daemon=True)
    delete_thread = threading.Thread(target=delete_worker, name="race-delete", daemon=True)
    patch_thread.start()
    delete_thread.start()
    patch_thread.join(timeout=30)
    delete_thread.join(timeout=30)

    assert not patch_thread.is_alive(), "PATCH 线程未在 30 秒内结束"
    assert not delete_thread.is_alive(), "DELETE 线程未在 30 秒内结束"
    assert errors == []
    assert len(patch_statuses) == rounds
    assert len(delete_statuses) == rounds
    for patch_status, delete_status in zip(patch_statuses, delete_statuses, strict=True):
        assert delete_status == 204
        assert patch_status in (200, 404), patch_statuses

    with TestClient(create_app()) as verify_client:
        assert verify_client.get("/api/v1/sources").json() == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }
        for source_id in source_ids:
            assert verify_client.get(f"/api/v1/sources/{source_id}").status_code == 404
        probe = make_source(verify_client, name="竞速后探针（测试数据）")
        assert verify_client.delete(f"/api/v1/sources/{probe['id']}").status_code == 204
