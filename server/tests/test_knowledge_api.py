"""TASK-S1-D4-01：知识库节点/关系数据层、校验与 API 的离线测试。

全部数据库文件都落在 pytest 的 ``tmp_path``；不使用 conftest 的默认 ``client``
夹具写库，避免在仓库内生成 ``server/data/q1.db``。覆盖：仓储层事务/回滚/约束、
节点创建默认值与全字段往返、非法创建 422、父子层级与环检测、列表过滤与分页、
节点 PATCH 逐字段/显式 null/版本自增、DELETE 保护与级联删边、关系 CRUD 与错误码、
教学路径物理样例、与 sources 共存及回归、SQL 注入/畸形 ID/错误格式。
"""

from __future__ import annotations

import json
import re
import sqlite3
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
from pydantic import ValidationError

from app import __version__
from app.api import knowledge as knowledge_api
from app.api.knowledge import (
    PARENT_CHAIN_MAX_DEPTH,
    _translate_edge_integrity_error,
    _translate_node_integrity_error,
)
from app.config import REPO_ROOT
from app.db import apply_migrations, connect
from app.errors import AppError, ConflictError, NotFoundError, UnprocessableError
from app.repositories import knowledge as knowledge_repo
from app.repositories.knowledge import (
    EDGE_COLUMNS,
    EDGE_UPDATABLE_COLUMNS,
    NODE_COLUMNS,
    NODE_UPDATABLE_COLUMNS,
    create_edge,
    create_edge_checked,
    create_node,
    create_node_checked,
    delete_edge,
    delete_node,
    edge_exists,
    get_edge,
    get_node,
    list_edges,
    list_nodes,
    new_edge_id,
    new_node_id,
    node_exists,
    parent_chain_contains,
    update_edge,
    update_edge_checked,
    update_node,
    update_node_checked,
)
from app.schemas.knowledge import (
    KnowledgeEdgeOut,
    KnowledgeEdgeUpdate,
    KnowledgeNodeOut,
    KnowledgeNodeUpdate,
    default_node_description,
)

NODE_SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "knowledge_node.schema.json"
EDGE_SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "knowledge_edge.schema.json"
NODE_SCHEMA: dict[str, Any] = json.loads(NODE_SCHEMA_PATH.read_text(encoding="utf-8"))
EDGE_SCHEMA: dict[str, Any] = json.loads(EDGE_SCHEMA_PATH.read_text(encoding="utf-8"))
NODE_VALIDATOR = Draft202012Validator(NODE_SCHEMA)
EDGE_VALIDATOR = Draft202012Validator(EDGE_SCHEMA)
NODE_FIELDS: tuple[str, ...] = tuple(NODE_SCHEMA["required"])
EDGE_FIELDS: tuple[str, ...] = tuple(EDGE_SCHEMA["required"])
DESCRIPTION_FIELDS: tuple[str, ...] = tuple(NODE_SCHEMA["properties"]["description"]["required"])
TEXTBOOK_FIELDS: tuple[str, ...] = tuple(
    NODE_SCHEMA["properties"]["textbook_mapping"]["items"]["required"]
)
SUPPLEMENTARY_FIELDS: tuple[str, ...] = tuple(
    NODE_SCHEMA["properties"]["supplementary_mapping"]["items"]["required"]
)

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
NODE_ID_RE = re.compile(r"^kn_[0-9a-f]{32}$")
EDGE_ID_RE = re.compile(r"^ke_[0-9a-f]{32}$")

Q1_ENV_VARS: tuple[str, ...] = ("Q1_INSTANCE_ROLE", "Q1_UPSTREAM_PUBLISH", "Q1_DB_PATH")

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    "knowledge-test.db",
    "persist-knowledge-test.db",
    "SELECT ",
    "INSERT ",
    "UPDATE ",
    "DELETE FROM",
    "DROP TABLE",
    'File "',
    "knowledge_nodes",
    "knowledge_edges",
    "UNIQUE constraint",
    "FOREIGN KEY",
    "CHECK constraint",
)

_FULL_DESCRIPTION: dict[str, Any] = {
    "concept": "系统不受外力或所受外力之和为零时，系统总动量保持不变。",
    "formula": "p1 + p2 = p1' + p2'",
    "applicable_conditions": "系统所受合外力为零",
    "common_mistakes": ["忽略矢量方向", "把内力当作外力"],
    "note": "测试数据",
}

_DEFAULT_DESCRIPTION: dict[str, Any] = {
    "concept": "",
    "formula": None,
    "applicable_conditions": None,
    "common_mistakes": [],
    "note": None,
}

_FULL_TEXTBOOK_MAPPING: dict[str, Any] = {
    "textbook": "人教版高中物理（测试数据）",
    "volume": "选择性必修第一册",
    "chapter": "第一章 动量守恒定律",
    "section": "第2节 动量守恒定律",
    "page_hint": "P12-P15",
}

_FULL_SUPPLEMENTARY_MAPPING: dict[str, Any] = {
    "guide": "5·3高中同步物理（测试数据）",
    "volume": "选择性必修第一册",
    "chapter": "第一章",
    "page_hint": "P8",
}

_BASE_NODE: dict[str, Any] = {
    "name": "平面向量（测试数据）",
    "subject": "math",
    "node_type": "knowledge_point",
}

#: 用于测试路径参数鲁棒性的畸形/恶意知识节点 ID（不含 ``/``，避免改变路径段数）。
SPECIAL_NODE_IDS: tuple[str, ...] = (
    "kn_missing",
    "not-a-node-id",
    "kn_中文标识",
    "kn_' OR '1'='1",
    'kn_"; DROP TABLE knowledge_nodes; --',
    "kn_%27%20OR%201=1--",
    "kn_()*!~<script>alert(1)",
    "kn_emoji_😀",
    "kn_" + "a" * 4096,
)

#: 用于测试路径参数鲁棒性的畸形/恶意知识关系 ID。
SPECIAL_EDGE_IDS: tuple[str, ...] = (
    "ke_missing",
    "not-an-edge-id",
    "ke_中文标识",
    "ke_' OR '1'='1",
    'ke_"; DROP TABLE knowledge_edges; --',
    "ke_%27%20OR%201=1--",
    "ke_()*!~<script>alert(1)",
    "ke_emoji_😀",
    "ke_" + "a" * 4096,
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

    _use_temp_db(monkeypatch, tmp_path / "knowledge-test.db")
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


def _assert_node_schema(payload: dict[str, Any]) -> None:
    """用 ``knowledge_node.schema.json`` 校验响应 JSON，并核对 25 个字段与子结构齐全。"""
    errors = sorted(NODE_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    assert not errors, errors
    assert set(payload) == set(NODE_FIELDS)
    assert len(NODE_FIELDS) == 25
    assert set(payload) == set(NODE_COLUMNS)
    assert set(payload["description"]) == set(DESCRIPTION_FIELDS)
    for mapping in payload["textbook_mapping"]:
        assert set(mapping) == set(TEXTBOOK_FIELDS)
    for mapping in payload["supplementary_mapping"]:
        assert set(mapping) == set(SUPPLEMENTARY_FIELDS)
    _parse_utc_iso(payload["created_at"])
    _parse_utc_iso(payload["updated_at"])


def _assert_edge_schema(payload: dict[str, Any]) -> None:
    """用 ``knowledge_edge.schema.json`` 校验响应 JSON，并核对 9 个字段齐全。"""
    errors = sorted(EDGE_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    assert not errors, errors
    assert set(payload) == set(EDGE_FIELDS)
    assert len(EDGE_FIELDS) == 9
    assert set(payload) == set(EDGE_COLUMNS)
    _parse_utc_iso(payload["created_at"])
    _parse_utc_iso(payload["updated_at"])


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径、表名或框架内部路径。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error(response: httpx.Response, status_code: int, code: str) -> dict[str, Any]:
    """断言统一错误格式、状态码、错误码、英文短句与无内部信息泄露，返回 ``error`` 字典。"""
    assert response.status_code == status_code, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert error["message"].isascii()
    assert isinstance(error["details"], dict)
    _assert_no_internal_leak(response)
    return error


def _encoded_node_path(node_id: str) -> str:
    """把任意 ID 编码为 ``/api/v1/knowledge-nodes/{id}`` 路径（保留为单个路径段）。"""
    return "/api/v1/knowledge-nodes/" + quote(node_id, safe="")


def _encoded_edge_path(edge_id: str) -> str:
    """把任意 ID 编码为 ``/api/v1/knowledge-edges/{id}`` 路径（保留为单个路径段）。"""
    return "/api/v1/knowledge-edges/" + quote(edge_id, safe="")


def make_node(client: TestClient, **overrides: Any) -> dict[str, Any]:
    """用最小合法请求创建知识节点（overrides 覆盖或补充字段），断言 201 并返回 JSON。"""
    payload: dict[str, Any] = dict(_BASE_NODE)
    payload.update(overrides)
    response = client.post("/api/v1/knowledge-nodes", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_node_schema(data)
    return data


def make_edge(
    client: TestClient,
    from_node_id: str,
    to_node_id: str,
    relation_type: str = "prerequisite",
    **overrides: Any,
) -> dict[str, Any]:
    """创建知识关系（默认 prerequisite），断言 201 并返回 JSON。"""
    payload: dict[str, Any] = {
        "from_node_id": from_node_id,
        "to_node_id": to_node_id,
        "relation_type": relation_type,
    }
    payload.update(overrides)
    response = client.post("/api/v1/knowledge-edges", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_edge_schema(data)
    return data


def _list_nodes(client: TestClient, **params: Any) -> dict[str, Any]:
    """请求节点列表并断言 200、结构、id 升序与每个条目符合 knowledge_node 契约。"""
    response = client.get("/api/v1/knowledge-nodes", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    for item in payload["items"]:
        _assert_node_schema(item)
    return payload


def _list_edges(client: TestClient, **params: Any) -> dict[str, Any]:
    """请求关系列表并断言 200、结构、id 升序与每个条目符合 knowledge_edge 契约。"""
    response = client.get("/api/v1/knowledge-edges", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    for item in payload["items"]:
        _assert_edge_schema(item)
    return payload


def _rich_node_payload(**changes: Any) -> dict[str, Any]:
    """返回字段尽量填满的合法节点创建请求体（每个嵌套对象都是新实例）。"""
    payload: dict[str, Any] = {
        "name": "动量守恒定律（测试数据）",
        "aliases": ["动量守恒", "动量守恒定律"],
        "subject": "physics",
        "stage": "senior",
        "module": "选择性必修",
        "volume": "人教版选择性必修第一册",
        "node_type": "knowledge_point",
        "curriculum_basis": ["课标条目：动量守恒定律（测试数据）"],
        "textbook_mapping": [dict(_FULL_TEXTBOOK_MAPPING)],
        "supplementary_mapping": [dict(_FULL_SUPPLEMENTARY_MAPPING)],
        "key_point": True,
        "difficult_point": True,
        "literacy_tags": ["物理观念", "科学思维"],
        "exam_frequency": "high",
        "difficulty": 4,
        "description": {
            **_FULL_DESCRIPTION,
            "common_mistakes": list(_FULL_DESCRIPTION["common_mistakes"]),
        },
        "teaching_path": "normal",
        "teaching_path_note": "常规教学（测试数据）",
        "sources": ["src_0123456789abcdef0123456789abcdef"],
    }
    payload.update(changes)
    return payload


def _without(payload: dict[str, Any], *keys: str) -> dict[str, Any]:
    """返回去掉指定键的浅拷贝（用于构造缺字段的非法请求体）。"""
    copied: dict[str, Any] = dict(payload)
    for key in keys:
        copied.pop(key, None)
    return copied


# ---------------------------------------------------------------------------
# A. 仓储层与模型单元（不经过 HTTP）
# ---------------------------------------------------------------------------


def test_node_columns_match_actual_table(tmp_path: Path) -> None:
    """仓储层列清单 NODE_COLUMNS 的顺序与 0002 迁移建出的 knowledge_nodes 表完全一致。"""
    conn = connect(tmp_path / "node-columns.db")
    try:
        applied = apply_migrations(conn)
        assert {1, 2, 3} <= set(applied)
        actual = tuple(row["name"] for row in conn.execute("PRAGMA table_info(knowledge_nodes)"))
    finally:
        conn.close()
    assert actual == NODE_COLUMNS
    assert len(actual) == 25


def test_edge_columns_match_actual_table(tmp_path: Path) -> None:
    """仓储层列清单 EDGE_COLUMNS 的顺序与 0002 迁移建出的 knowledge_edges 表完全一致。"""
    conn = connect(tmp_path / "edge-columns.db")
    try:
        applied = apply_migrations(conn)
        assert {1, 2, 3} <= set(applied)
        actual = tuple(row["name"] for row in conn.execute("PRAGMA table_info(knowledge_edges)"))
    finally:
        conn.close()
    assert actual == EDGE_COLUMNS
    assert len(actual) == 9


def test_updatable_column_whitelists_exclude_server_managed_columns() -> None:
    """可更新列白名单不含 id/version/created_at/updated_at；边不可改端点。"""
    assert len(NODE_UPDATABLE_COLUMNS) == 21
    for forbidden in ("id", "version", "created_at", "updated_at"):
        assert forbidden not in NODE_UPDATABLE_COLUMNS
    assert set(NODE_UPDATABLE_COLUMNS) | {"id", "version", "created_at", "updated_at"} == set(
        NODE_COLUMNS
    )
    assert EDGE_UPDATABLE_COLUMNS == ("relation_type", "description", "sources")
    for forbidden in ("id", "from_node_id", "to_node_id", "version", "created_at", "updated_at"):
        assert forbidden not in EDGE_UPDATABLE_COLUMNS


def test_new_ids_use_prefix_and_uuid_hex() -> None:
    """节点 ID 为 ``kn_``+32 位小写十六进制；边 ID 为 ``ke_``+32 位小写十六进制；不重复。"""
    node_ids = {new_node_id() for _ in range(30)}
    edge_ids = {new_edge_id() for _ in range(30)}
    assert len(node_ids) == 30
    assert len(edge_ids) == 30
    for node_id in node_ids:
        assert NODE_ID_RE.match(node_id), node_id
        assert len(node_id) == 35
    for edge_id in edge_ids:
        assert EDGE_ID_RE.match(edge_id), edge_id
        assert len(edge_id) == 35
    assert node_ids.isdisjoint(edge_ids)


def test_repo_create_get_list_node_roundtrip(tmp_path: Path) -> None:
    """仓储 create_node 的默认值、get_node/node_exists/count_children/list_nodes 行为。"""
    conn = connect(tmp_path / "repo-node.db")
    try:
        apply_migrations(conn)
        created = create_node(
            conn,
            {"name": "仓储节点（测试数据）", "subject": "math", "node_type": "chapter"},
        )
        assert NODE_ID_RE.match(str(created["id"]))
        assert created["status"] == "draft"
        assert created["version"] == 1
        assert created["stage"] == "senior"
        assert created["module"] is None
        assert created["volume"] is None
        assert created["parent_id"] is None
        assert created["aliases"] == []
        assert created["curriculum_basis"] == []
        assert created["textbook_mapping"] == []
        assert created["supplementary_mapping"] == []
        assert created["key_point"] is False
        assert created["difficult_point"] is False
        assert created["literacy_tags"] == []
        assert created["exam_frequency"] == "unknown"
        assert created["difficulty"] == 1
        assert created["description"] == _DEFAULT_DESCRIPTION
        assert created["teaching_path"] == "normal"
        assert created["teaching_path_note"] is None
        assert created["sources"] == []
        assert created["created_at"] == created["updated_at"]
        _parse_utc_iso(created["created_at"])

        assert get_node(conn, str(created["id"])) == created
        assert get_node(conn, "kn_missing") is None
        assert node_exists(conn, str(created["id"])) is True
        assert node_exists(conn, "kn_missing") is False
        assert node_exists(conn, "kn_' OR '1'='1") is False
        assert knowledge_repo.count_children(conn, str(created["id"])) == 0

        items, next_cursor, _total = list_nodes(conn, limit=10)
        assert items == [created]
        assert next_cursor is None
        root_items, root_cursor, _total = list_nodes(conn, root_only=True, limit=10)
        assert root_items == [created]
        assert root_cursor is None
        assert list_nodes(conn, parent_id=str(created["id"]), limit=10) == ([], None, 0)
        assert list_nodes(conn, subject="physics", limit=10) == ([], None, 0)
        filtered, _, _total = list_nodes(
            conn,
            subject="math",
            stage="senior",
            node_type="chapter",
            teaching_path="normal",
            status="draft",
            limit=10,
        )
        assert filtered == [created]

        with pytest.raises(ValueError):
            list_nodes(conn, root_only=True, parent_id=str(created["id"]), limit=10)
        with pytest.raises(ValueError):
            list_nodes(conn, limit=0)
    finally:
        conn.close()


def test_repo_update_node_unchecked_increments_version(tmp_path: Path) -> None:
    """update_node 不做业务校验：白名单列更新、version 自增、updated_at 刷新、不存在返回 None。"""
    conn = connect(tmp_path / "repo-update.db")
    try:
        apply_migrations(conn)
        created = create_node(
            conn, {"name": "原始名称（测试数据）", "subject": "math", "node_type": "chapter"}
        )
        node_id = str(created["id"])
        time.sleep(0.02)
        updated = update_node(
            conn,
            node_id,
            {
                "name": "更新名称（测试数据）",
                "key_point": True,
                "aliases": ["别名一"],
                "module": None,
                "description": dict(_FULL_DESCRIPTION),
            },
        )
        assert updated is not None
        assert updated["name"] == "更新名称（测试数据）"
        assert updated["key_point"] is True
        assert updated["aliases"] == ["别名一"]
        assert updated["module"] is None
        assert updated["description"] == _FULL_DESCRIPTION
        assert updated["version"] == 2
        assert updated["created_at"] == created["created_at"]
        assert _parse_utc_iso(updated["updated_at"]) > _parse_utc_iso(created["updated_at"])
        assert updated["status"] == "draft"

        again = update_node(conn, node_id, {"difficulty": 5})
        assert again is not None
        assert again["version"] == 3
        assert again["difficulty"] == 5
        assert again["name"] == "更新名称（测试数据）"

        assert update_node(conn, "kn_missing", {"name": "x"}) is None
        with pytest.raises(ValueError):
            update_node(conn, node_id, {})
        with pytest.raises(ValueError):
            update_node(conn, node_id, {"id": "kn_other"})
        with pytest.raises(ValueError):
            update_node(conn, node_id, {"version": 9})
        with pytest.raises(ValueError):
            update_node(conn, node_id, {"aliases": None})
        with pytest.raises(ValueError):
            update_node(conn, node_id, {"key_point": 1})
        assert get_node(conn, node_id) == again
    finally:
        conn.close()


def test_repo_update_node_checked_rolls_back_when_check_raises(tmp_path: Path) -> None:
    """update_node_checked 回调抛错时整体回滚、数据不变；不存在节点返回 None 且不调用回调。"""
    conn = connect(tmp_path / "repo-update-checked.db")
    try:
        apply_migrations(conn)
        created = create_node(
            conn, {"name": "回滚节点（测试数据）", "subject": "math", "node_type": "chapter"}
        )
        node_id = str(created["id"])
        calls: list[dict[str, object]] = []

        def _reject(_conn: sqlite3.Connection, merged: dict[str, object]) -> None:
            calls.append(dict(merged))
            raise UnprocessableError("PARENT_CYCLE", "Parent assignment would create a cycle")

        with pytest.raises(UnprocessableError):
            update_node_checked(conn, node_id, {"name": "不应写入", "difficulty": 3}, _reject)
        assert len(calls) == 1
        assert calls[0]["id"] == node_id
        assert calls[0]["name"] == "不应写入"
        assert calls[0]["difficulty"] == 3
        assert calls[0]["version"] == 1
        assert get_node(conn, node_id) == created
        assert conn.in_transaction is False

        calls.clear()
        assert update_node_checked(conn, "kn_missing", {"name": "x"}, _reject) is None
        assert calls == []

        def _accept(_conn: sqlite3.Connection, merged: dict[str, object]) -> None:
            calls.append(dict(merged))

        updated = update_node_checked(conn, node_id, {"name": "校验后更新"}, _accept)
        assert updated is not None
        assert updated["name"] == "校验后更新"
        assert updated["version"] == 2
        assert len(calls) == 1

        with pytest.raises(ValueError):
            update_node_checked(conn, node_id, {}, _accept)
        with pytest.raises(ValueError):
            update_node_checked(conn, node_id, {"id": "kn_x"}, _accept)
    finally:
        conn.close()


def test_repo_create_node_checked_rolls_back_when_check_raises(tmp_path: Path) -> None:
    """create_node_checked 回调抛错时不留下节点；回调通过后正常写入。"""
    conn = connect(tmp_path / "repo-create-checked.db")
    try:
        apply_migrations(conn)

        def _reject(_conn: sqlite3.Connection, data: dict[str, object]) -> None:
            raise NotFoundError("KNOWLEDGE_NODE_NOT_FOUND", "Knowledge node not found")

        with pytest.raises(NotFoundError):
            create_node_checked(
                conn,
                {"name": "不应落库", "subject": "math", "node_type": "chapter"},
                _reject,
            )
        assert list_nodes(conn, limit=10) == ([], None, 0)
        assert conn.in_transaction is False

        created = create_node_checked(
            conn,
            {"name": "校验后落库", "subject": "math", "node_type": "chapter"},
            lambda _conn, _data: None,
        )
        assert created["name"] == "校验后落库"
        items, _, _total = list_nodes(conn, limit=10)
        assert [item["id"] for item in items] == [created["id"]]
    finally:
        conn.close()


def test_repo_parent_chain_contains_handles_chain_cycle_and_depth_limit(tmp_path: Path) -> None:
    """parent_chain_contains：沿 parent_id 链查找、深度上限与异常环数据不死循环。"""
    conn = connect(tmp_path / "repo-chain.db")
    try:
        apply_migrations(conn)

        def _node(name: str, parent_id: str | None) -> dict[str, object]:
            return create_node(
                conn,
                {
                    "name": name,
                    "subject": "math",
                    "node_type": "chapter",
                    "parent_id": parent_id,
                },
            )

        node_a = _node("A（测试数据）", None)
        node_b = _node("B（测试数据）", str(node_a["id"]))
        node_c = _node("C（测试数据）", str(node_b["id"]))
        node_d = _node("D（测试数据）", str(node_c["id"]))
        a_id, b_id, c_id, d_id = (str(node["id"]) for node in (node_a, node_b, node_c, node_d))

        assert PARENT_CHAIN_MAX_DEPTH == 1000
        assert parent_chain_contains(conn, d_id, a_id) is True
        assert parent_chain_contains(conn, d_id, b_id) is True
        assert parent_chain_contains(conn, d_id, d_id) is True
        assert parent_chain_contains(conn, a_id, d_id) is False
        assert parent_chain_contains(conn, "kn_missing", a_id) is False
        assert parent_chain_contains(conn, a_id, "kn_missing") is False
        assert parent_chain_contains(conn, d_id, a_id, max_depth=2) is False
        assert parent_chain_contains(conn, d_id, a_id, max_depth=3) is True
        assert parent_chain_contains(conn, c_id, a_id, max_depth=2) is True
        with pytest.raises(ValueError):
            parent_chain_contains(conn, d_id, a_id, max_depth=0)

        # 制造异常数据：A.parent=C、C.parent=B、B.parent=A（A→B→C→A 成环）。
        conn.execute("UPDATE knowledge_nodes SET parent_id = ? WHERE id = ?", (c_id, a_id))
        assert parent_chain_contains(conn, a_id, b_id, max_depth=50) is True
        assert parent_chain_contains(conn, a_id, "kn_missing", max_depth=50) is False
        assert parent_chain_contains(conn, a_id, "kn_missing") is False
    finally:
        conn.close()


def test_repo_edge_roundtrip_checked_rollback_and_constraints(tmp_path: Path) -> None:
    """仓储边：create/get/list/update/delete、checked 回滚、唯一与自环 CHECK 约束。"""
    conn = connect(tmp_path / "repo-edge.db")
    try:
        apply_migrations(conn)
        node_a = create_node(conn, {"name": "边端点 A", "subject": "math", "node_type": "chapter"})
        node_b = create_node(conn, {"name": "边端点 B", "subject": "math", "node_type": "chapter"})
        a_id, b_id = str(node_a["id"]), str(node_b["id"])

        def _reject(_conn: sqlite3.Connection, _data: dict[str, object]) -> None:
            raise ConflictError("KNOWLEDGE_EDGE_EXISTS", "Knowledge edge already exists")

        data: dict[str, object] = {
            "from_node_id": a_id,
            "to_node_id": b_id,
            "relation_type": "prerequisite",
        }
        with pytest.raises(ConflictError):
            create_edge_checked(conn, data, _reject)
        assert list_edges(conn, limit=10) == ([], None, 0)
        assert conn.in_transaction is False

        created = create_edge(conn, data)
        edge_id = str(created["id"])
        assert EDGE_ID_RE.match(edge_id)
        assert created["version"] == 1
        assert created["description"] is None
        assert created["sources"] == []
        assert created["created_at"] == created["updated_at"]
        assert get_edge(conn, edge_id) == created
        assert get_edge(conn, "ke_missing") is None
        assert edge_exists(conn, a_id, b_id, "prerequisite") is True
        assert edge_exists(conn, a_id, b_id, "successor") is False
        assert edge_exists(conn, a_id, b_id, "prerequisite", exclude_edge_id=edge_id) is False
        assert edge_exists(conn, b_id, a_id, "prerequisite") is False
        items, next_cursor, _total = list_edges(conn, from_node_id=a_id, to_node_id=b_id, limit=10)
        assert items == [created]
        assert next_cursor is None
        assert list_edges(conn, relation_type="successor", limit=10) == ([], None, 0)

        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
            create_edge(conn, data)
        assert list_edges(conn, limit=10)[0] == [created]
        assert conn.in_transaction is False

        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            create_edge(
                conn, {"from_node_id": a_id, "to_node_id": a_id, "relation_type": "contains"}
            )
        assert len(list_edges(conn, limit=10)[0]) == 1

        calls: list[tuple[str, dict[str, object]]] = []

        def _reject_update(
            _conn: sqlite3.Connection, target_id: str, merged: dict[str, object]
        ) -> None:
            calls.append((target_id, dict(merged)))
            raise ConflictError("KNOWLEDGE_EDGE_EXISTS", "Knowledge edge already exists")

        with pytest.raises(ConflictError):
            update_edge_checked(conn, edge_id, {"description": "不应写入"}, _reject_update)
        assert len(calls) == 1
        assert calls[0][0] == edge_id
        assert calls[0][1]["description"] == "不应写入"
        assert calls[0][1]["relation_type"] == "prerequisite"
        assert get_edge(conn, edge_id) == created

        calls.clear()
        assert update_edge_checked(conn, "ke_missing", {"description": "x"}, _reject_update) is None
        assert calls == []

        time.sleep(0.02)
        updated = update_edge(
            conn, edge_id, {"description": "新说明（测试数据）", "sources": ["src_a", "src_b"]}
        )
        assert updated is not None
        assert updated["description"] == "新说明（测试数据）"
        assert updated["sources"] == ["src_a", "src_b"]
        assert updated["version"] == 2
        assert updated["created_at"] == created["created_at"]
        assert _parse_utc_iso(updated["updated_at"]) > _parse_utc_iso(created["updated_at"])

        cleared = update_edge(conn, edge_id, {"description": None})
        assert cleared is not None
        assert cleared["description"] is None
        assert cleared["version"] == 3
        assert update_edge(conn, "ke_missing", {"description": "x"}) is None
        with pytest.raises(ValueError):
            update_edge(conn, edge_id, {})
        with pytest.raises(ValueError):
            update_edge(conn, edge_id, {"from_node_id": a_id})
        with pytest.raises(ValueError):
            update_edge(conn, edge_id, {"sources": None})

        assert delete_edge(conn, edge_id) is True
        assert delete_edge(conn, edge_id) is False
        assert get_edge(conn, edge_id) is None
        assert list_edges(conn, limit=10) == ([], None, 0)
    finally:
        conn.close()


def test_repo_delete_node_with_children_conflict_and_leaf_delete(tmp_path: Path) -> None:
    """delete_node：有子节点抛 ConflictError 且不删除；先删子节点再删父节点成功。"""
    conn = connect(tmp_path / "repo-delete.db")
    try:
        apply_migrations(conn)
        parent = create_node(conn, {"name": "父节点", "subject": "math", "node_type": "chapter"})
        child = create_node(
            conn,
            {
                "name": "子节点",
                "subject": "math",
                "node_type": "knowledge_point",
                "parent_id": parent["id"],
            },
        )
        parent_id, child_id = str(parent["id"]), str(child["id"])
        assert knowledge_repo.count_children(conn, parent_id) == 1
        assert knowledge_repo.count_children(conn, child_id) == 0

        with pytest.raises(ConflictError) as excinfo:
            delete_node(conn, parent_id)
        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "KNOWLEDGE_NODE_HAS_CHILDREN"
        assert get_node(conn, parent_id) == parent
        assert get_node(conn, child_id) == child
        assert conn.in_transaction is False

        assert delete_node(conn, child_id) is True
        assert get_node(conn, child_id) is None
        assert delete_node(conn, parent_id) is True
        assert get_node(conn, parent_id) is None
        assert delete_node(conn, parent_id) is False
        assert delete_node(conn, "kn_missing") is False
    finally:
        conn.close()


def test_translate_integrity_errors_to_stable_codes() -> None:
    """数据库 IntegrityError 兜底转译为固定错误码，不透传 SQL 细节。"""
    unique = sqlite3.IntegrityError(
        "UNIQUE constraint failed: knowledge_edges.from_node_id, knowledge_edges.to_node_id, "
        "knowledge_edges.relation_type"
    )
    edge_unique = _translate_edge_integrity_error(unique)
    assert isinstance(edge_unique, ConflictError)
    assert edge_unique.status_code == 409
    assert edge_unique.code == "KNOWLEDGE_EDGE_EXISTS"
    assert "UNIQUE" not in edge_unique.message

    edge_check = _translate_edge_integrity_error(
        sqlite3.IntegrityError("CHECK constraint failed: from_node_id <> to_node_id")
    )
    assert isinstance(edge_check, UnprocessableError)
    assert edge_check.status_code == 422
    assert edge_check.code == "SELF_LOOP_EDGE"

    edge_fk = _translate_edge_integrity_error(
        sqlite3.IntegrityError("FOREIGN KEY constraint failed")
    )
    assert isinstance(edge_fk, NotFoundError)
    assert edge_fk.status_code == 404
    assert edge_fk.code == "KNOWLEDGE_NODE_NOT_FOUND"
    assert edge_fk.details == {}

    edge_other = _translate_edge_integrity_error(sqlite3.IntegrityError("disk I/O error"))
    assert type(edge_other) is AppError
    assert edge_other.status_code == 500
    assert edge_other.code == "INTERNAL_ERROR"
    assert "disk" not in edge_other.message

    node_fk = _translate_node_integrity_error(
        sqlite3.IntegrityError("FOREIGN KEY constraint failed")
    )
    assert isinstance(node_fk, NotFoundError)
    assert node_fk.status_code == 404
    assert node_fk.code == "KNOWLEDGE_NODE_NOT_FOUND"
    assert node_fk.details == {"field": "parent_id"}

    node_other = _translate_node_integrity_error(sqlite3.IntegrityError("CHECK constraint failed"))
    assert type(node_other) is AppError
    assert node_other.status_code == 500
    assert node_other.code == "INTERNAL_ERROR"


def test_update_models_distinguish_unset_and_explicit_null() -> None:
    """PATCH 模型用 model_fields_set 区分未提供与显式 null；不可空字段显式 null 被拒绝。"""
    empty = KnowledgeNodeUpdate.model_validate({})
    assert empty.model_fields_set == set()

    for field in ("module", "volume", "parent_id", "teaching_path_note"):
        model = KnowledgeNodeUpdate.model_validate({field: None})
        assert model.model_fields_set == {field}
        assert getattr(model, field) is None

    for field in (
        "name",
        "aliases",
        "subject",
        "stage",
        "node_type",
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
        "sources",
    ):
        with pytest.raises(ValidationError):
            KnowledgeNodeUpdate.model_validate({field: None})

    for forbidden in ("id", "version", "created_at", "updated_at", "unknown"):
        with pytest.raises(ValidationError):
            KnowledgeNodeUpdate.model_validate({forbidden: "x"})
    # status 是服务端管理的审核状态，已从 PATCH 模型移除：合法枚举值与 null 均被拒绝
    for status_value in (
        "draft",
        "pending_review",
        "approved",
        "approved_with_changes",
        "rejected",
        "archived",
        None,
    ):
        with pytest.raises(ValidationError):
            KnowledgeNodeUpdate.model_validate({"status": status_value})

    edge_empty = KnowledgeEdgeUpdate.model_validate({})
    assert edge_empty.model_fields_set == set()
    edge_desc = KnowledgeEdgeUpdate.model_validate({"description": None})
    assert edge_desc.model_fields_set == {"description"}
    assert edge_desc.description is None
    for field in ("relation_type", "sources"):
        with pytest.raises(ValidationError):
            KnowledgeEdgeUpdate.model_validate({field: None})
    for forbidden in ("id", "from_node_id", "to_node_id", "version", "created_at", "updated_at"):
        with pytest.raises(ValidationError):
            KnowledgeEdgeUpdate.model_validate({forbidden: "x"})


def test_default_node_description_factory_returns_fresh_objects() -> None:
    """default_node_description 每次返回新对象（common_mistakes 不共享可变列表）。"""
    first = default_node_description()
    second = default_node_description()
    assert first.model_dump() == _DEFAULT_DESCRIPTION
    assert first is not second
    first.common_mistakes.append("局部修改")
    assert second.common_mistakes == []


# ---------------------------------------------------------------------------
# B. 节点创建：最小默认值、全字段往返、枚举覆盖与非法 422
# ---------------------------------------------------------------------------


def test_create_minimal_node_returns_defaults(api_client: TestClient) -> None:
    before = datetime.now(UTC)
    response = api_client.post("/api/v1/knowledge-nodes", json=_BASE_NODE)
    after = datetime.now(UTC)

    assert response.status_code == 201, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    _assert_node_schema(payload)
    KnowledgeNodeOut.model_validate(payload)

    assert NODE_ID_RE.match(payload["id"])
    assert len(payload["id"]) == 35
    assert payload["name"] == "平面向量（测试数据）"
    assert payload["subject"] == "math"
    assert payload["node_type"] == "knowledge_point"
    assert payload["aliases"] == []
    assert payload["stage"] == "senior"
    assert payload["module"] is None
    assert payload["volume"] is None
    assert payload["parent_id"] is None
    assert payload["curriculum_basis"] == []
    assert payload["textbook_mapping"] == []
    assert payload["supplementary_mapping"] == []
    assert payload["key_point"] is False
    assert payload["difficult_point"] is False
    assert payload["literacy_tags"] == []
    assert payload["exam_frequency"] == "unknown"
    assert payload["difficulty"] == 1
    assert payload["description"] == _DEFAULT_DESCRIPTION
    assert set(payload["description"]) == set(DESCRIPTION_FIELDS)
    assert payload["teaching_path"] == "normal"
    assert payload["teaching_path_note"] is None
    assert payload["status"] == "draft"
    assert payload["version"] == 1
    assert payload["sources"] == []

    created_at = _parse_utc_iso(payload["created_at"])
    updated_at = _parse_utc_iso(payload["updated_at"])
    assert created_at == updated_at
    assert before - timedelta(seconds=1) <= created_at <= after + timedelta(seconds=1)

    fetched = api_client.get(f"/api/v1/knowledge-nodes/{payload['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == payload


def test_create_full_node_roundtrips_all_fields(api_client: TestClient) -> None:
    parent = make_node(
        api_client,
        name="物理·选择性必修第一册（测试数据）",
        subject="physics",
        node_type="chapter",
    )
    payload = _rich_node_payload(parent_id=parent["id"])
    response = api_client.post("/api/v1/knowledge-nodes", json=payload)
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_node_schema(created)
    KnowledgeNodeOut.model_validate(created)

    assert NODE_ID_RE.match(created["id"])
    assert created["parent_id"] == parent["id"]
    for field, value in payload.items():
        assert created[field] == value, field
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["created_at"] == created["updated_at"]
    assert created["textbook_mapping"] == [dict(_FULL_TEXTBOOK_MAPPING)]
    assert set(created["textbook_mapping"][0]) == set(TEXTBOOK_FIELDS)
    assert created["supplementary_mapping"] == [dict(_FULL_SUPPLEMENTARY_MAPPING)]
    assert set(created["supplementary_mapping"][0]) == set(SUPPLEMENTARY_FIELDS)
    assert created["description"] == _FULL_DESCRIPTION

    fetched = api_client.get(f"/api/v1/knowledge-nodes/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created
    listed = _list_nodes(api_client)
    assert {item["id"] for item in listed["items"]} == {parent["id"], created["id"]}
    children = _list_nodes(api_client, parent_id=parent["id"])
    assert [item["id"] for item in children["items"]] == [created["id"]]


@pytest.mark.parametrize(
    "subject",
    [
        "chinese",
        "math",
        "english",
        "physics",
        "chemistry",
        "biology",
        "politics",
        "history",
        "geography",
        "other",
    ],
)
def test_create_node_accepts_each_subject(api_client: TestClient, subject: str) -> None:
    created = make_node(api_client, subject=subject)
    assert created["subject"] == subject
    assert _list_nodes(api_client, subject=subject)["items"] == [created]


@pytest.mark.parametrize("stage", ["junior", "senior", "other"])
def test_create_node_accepts_each_stage(api_client: TestClient, stage: str) -> None:
    created = make_node(api_client, stage=stage)
    assert created["stage"] == stage


@pytest.mark.parametrize(
    "node_type",
    ["theme", "chapter", "knowledge_point", "method", "experiment", "question_type_anchor"],
)
def test_create_node_accepts_each_node_type(api_client: TestClient, node_type: str) -> None:
    created = make_node(api_client, node_type=node_type)
    assert created["node_type"] == node_type


@pytest.mark.parametrize("exam_frequency", ["high", "medium", "low", "unknown"])
def test_create_node_accepts_each_exam_frequency(
    api_client: TestClient, exam_frequency: str
) -> None:
    created = make_node(api_client, exam_frequency=exam_frequency)
    assert created["exam_frequency"] == exam_frequency


@pytest.mark.parametrize("teaching_path", ["normal", "skip", "pending"])
def test_create_node_accepts_each_teaching_path(api_client: TestClient, teaching_path: str) -> None:
    created = make_node(api_client, teaching_path=teaching_path)
    assert created["teaching_path"] == teaching_path


@pytest.mark.parametrize("difficulty", [1, 2, 3, 4, 5])
def test_create_node_accepts_each_difficulty(api_client: TestClient, difficulty: int) -> None:
    created = make_node(api_client, difficulty=difficulty)
    assert created["difficulty"] == difficulty


def test_create_node_allows_empty_string_item_in_common_mistakes(api_client: TestClient) -> None:
    """Schema 对 common_mistakes 的项只要求 string（无 minLength），空串允许并原样读回。"""
    description = {
        "concept": "概念（测试数据）",
        "formula": None,
        "applicable_conditions": None,
        "common_mistakes": ["", "忽略方向"],
        "note": None,
    }
    created = make_node(api_client, description=description)
    assert created["description"] == description
    assert created["description"]["common_mistakes"] == ["", "忽略方向"]
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


def test_create_node_accepts_explicit_empty_optional_lists(api_client: TestClient) -> None:
    created = make_node(
        api_client,
        aliases=[],
        curriculum_basis=[],
        textbook_mapping=[],
        supplementary_mapping=[],
        literacy_tags=[],
        sources=[],
    )
    for field in (
        "aliases",
        "curriculum_basis",
        "textbook_mapping",
        "supplementary_mapping",
        "literacy_tags",
        "sources",
    ):
        assert created[field] == [], field


def test_create_node_accepts_explicit_null_for_optional_nullable_fields(
    api_client: TestClient,
) -> None:
    description = {
        "concept": "",
        "formula": None,
        "applicable_conditions": None,
        "common_mistakes": [],
        "note": None,
    }
    created = make_node(
        api_client,
        module=None,
        volume=None,
        parent_id=None,
        teaching_path_note=None,
        description=description,
    )
    assert created["module"] is None
    assert created["volume"] is None
    assert created["parent_id"] is None
    assert created["teaching_path_note"] is None
    assert created["description"] == description


def test_create_node_accepts_unicode_and_special_characters_verbatim(
    api_client: TestClient,
) -> None:
    name = "平面向量 · 数量积 😀 \"引号\" '单引号' <script>alert(1)</script> 换行\n第二行"
    description = {
        "concept": "概念含 <b>标签</b>、&amp;、反斜杠 \\ 与换行\n第二行",
        "formula": "a·b = |a||b|cosθ",
        "applicable_conditions": "两向量均为非零向量",
        "common_mistakes": ["忽略夹角范围", "混淆数量积与数乘"],
        "note": "备注：emoji 🧭 与制表符\t结束",
    }
    created = make_node(
        api_client,
        name=name,
        aliases=["别名 😀", "别名\n第二行"],
        module="必修",
        volume="人教A版必修第二册",
        teaching_path_note="说明含 <script>alert(1)</script> 与 ' 引号",
        description=description,
    )
    assert created["name"] == name
    assert created["aliases"] == ["别名 😀", "别名\n第二行"]
    assert created["description"] == description
    assert created["teaching_path_note"] == "说明含 <script>alert(1)</script> 与 ' 引号"
    fetched = api_client.get(f"/api/v1/knowledge-nodes/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created


def _invalid_node_create_payloads() -> list[tuple[str, dict[str, Any]]]:
    """构造缺字段、类型错、枚举非法、子结构不完整、未知/服务端管理字段等非法创建体。"""
    base = _BASE_NODE
    tb = _FULL_TEXTBOOK_MAPPING
    sup = _FULL_SUPPLEMENTARY_MAPPING
    desc = _FULL_DESCRIPTION
    cases: list[tuple[str, dict[str, Any]]] = [
        ("missing-name", _without(base, "name")),
        ("missing-subject", _without(base, "subject")),
        ("missing-node-type", _without(base, "node_type")),
        ("empty-name", {**base, "name": ""}),
        ("name-not-string", {**base, "name": 123}),
        ("name-null", {**base, "name": None}),
        ("invalid-subject", {**base, "subject": "art"}),
        ("uppercase-subject", {**base, "subject": "Math"}),
        ("subject-not-string", {**base, "subject": 1}),
        ("subject-null", {**base, "subject": None}),
        ("invalid-stage", {**base, "stage": "college"}),
        ("stage-null", {**base, "stage": None}),
        ("invalid-node-type", {**base, "node_type": "section"}),
        ("node-type-null", {**base, "node_type": None}),
        ("invalid-exam-frequency", {**base, "exam_frequency": "very_high"}),
        ("exam-frequency-null", {**base, "exam_frequency": None}),
        ("invalid-teaching-path", {**base, "teaching_path": "skipped"}),
        ("teaching-path-null", {**base, "teaching_path": None}),
        ("teaching-path-note-not-string", {**base, "teaching_path_note": 123}),
        ("module-not-string", {**base, "module": 123}),
        ("volume-not-list-of-string", {**base, "volume": ["第一册"]}),
        ("parent-id-not-string", {**base, "parent_id": 123}),
        ("difficulty-zero", {**base, "difficulty": 0}),
        ("difficulty-six", {**base, "difficulty": 6}),
        ("difficulty-negative", {**base, "difficulty": -1}),
        ("difficulty-string", {**base, "difficulty": "hard"}),
        ("difficulty-float", {**base, "difficulty": 1.5}),
        ("difficulty-null", {**base, "difficulty": None}),
        ("aliases-empty-item", {**base, "aliases": [""]}),
        ("aliases-not-list", {**base, "aliases": "别名"}),
        ("aliases-null", {**base, "aliases": None}),
        ("aliases-non-string-item", {**base, "aliases": ["别名", 1]}),
        ("curriculum-basis-empty-item", {**base, "curriculum_basis": [""]}),
        ("literacy-tags-empty-item", {**base, "literacy_tags": [""]}),
        ("sources-empty-item", {**base, "sources": [""]}),
        ("sources-not-list", {**base, "sources": "src_x"}),
        ("key-point-maybe", {**base, "key_point": "maybe"}),
        ("key-point-int-two", {**base, "key_point": 2}),
        ("key-point-null", {**base, "key_point": None}),
        ("difficult-point-maybe", {**base, "difficult_point": "maybe"}),
        ("difficult-point-int-two", {**base, "difficult_point": 2}),
        ("difficult-point-null", {**base, "difficult_point": None}),
        ("textbook-mapping-empty-object", {**base, "textbook_mapping": [{}]}),
        (
            "textbook-mapping-missing-textbook",
            {**base, "textbook_mapping": [_without(tb, "textbook")]},
        ),
        (
            "textbook-mapping-missing-volume",
            {**base, "textbook_mapping": [_without(tb, "volume")]},
        ),
        (
            "textbook-mapping-missing-chapter",
            {**base, "textbook_mapping": [_without(tb, "chapter")]},
        ),
        (
            "textbook-mapping-missing-section",
            {**base, "textbook_mapping": [_without(tb, "section")]},
        ),
        (
            "textbook-mapping-missing-page-hint",
            {**base, "textbook_mapping": [_without(tb, "page_hint")]},
        ),
        (
            "textbook-mapping-empty-textbook",
            {**base, "textbook_mapping": [{**tb, "textbook": ""}]},
        ),
        (
            "textbook-mapping-empty-chapter",
            {**base, "textbook_mapping": [{**tb, "chapter": ""}]},
        ),
        (
            "textbook-mapping-extra-field",
            {**base, "textbook_mapping": [{**tb, "extra": "x"}]},
        ),
        ("textbook-mapping-not-list", {**base, "textbook_mapping": dict(tb)}),
        ("textbook-mapping-null", {**base, "textbook_mapping": None}),
        ("supplementary-mapping-empty-object", {**base, "supplementary_mapping": [{}]}),
        (
            "supplementary-mapping-missing-guide",
            {**base, "supplementary_mapping": [_without(sup, "guide")]},
        ),
        (
            "supplementary-mapping-missing-volume",
            {**base, "supplementary_mapping": [_without(sup, "volume")]},
        ),
        (
            "supplementary-mapping-missing-chapter",
            {**base, "supplementary_mapping": [_without(sup, "chapter")]},
        ),
        (
            "supplementary-mapping-missing-page-hint",
            {**base, "supplementary_mapping": [_without(sup, "page_hint")]},
        ),
        (
            "supplementary-mapping-empty-guide",
            {**base, "supplementary_mapping": [{**sup, "guide": ""}]},
        ),
        (
            "supplementary-mapping-extra-field",
            {**base, "supplementary_mapping": [{**sup, "extra": "x"}]},
        ),
        ("supplementary-mapping-not-list", {**base, "supplementary_mapping": dict(sup)}),
        ("supplementary-mapping-null", {**base, "supplementary_mapping": None}),
        ("description-empty-object", {**base, "description": {}}),
        ("description-missing-concept", {**base, "description": _without(desc, "concept")}),
        ("description-missing-formula", {**base, "description": _without(desc, "formula")}),
        (
            "description-missing-applicable-conditions",
            {**base, "description": _without(desc, "applicable_conditions")},
        ),
        (
            "description-missing-common-mistakes",
            {**base, "description": _without(desc, "common_mistakes")},
        ),
        ("description-missing-note", {**base, "description": _without(desc, "note")}),
        ("description-extra-field", {**base, "description": {**desc, "extra": "x"}}),
        ("description-null", {**base, "description": None}),
        ("description-concept-not-string", {**base, "description": {**desc, "concept": 1}}),
        ("description-formula-not-string", {**base, "description": {**desc, "formula": 1}}),
        ("description-note-not-string", {**base, "description": {**desc, "note": 1}}),
        (
            "description-common-mistakes-not-list",
            {**base, "description": {**desc, "common_mistakes": "忽略方向"}},
        ),
        (
            "description-common-mistakes-non-string-item",
            {**base, "description": {**desc, "common_mistakes": [1]}},
        ),
        ("unknown-top-level-field", {**base, "foo": "bar"}),
        ("server-managed-id", {**base, "id": "kn_" + "0" * 32}),
        ("server-managed-status", {**base, "status": "approved"}),
        ("server-managed-version", {**base, "version": 1}),
        ("server-managed-created-at", {**base, "created_at": "2026-12-28T00:00:00Z"}),
        ("server-managed-updated-at", {**base, "updated_at": "2026-12-28T00:00:00Z"}),
    ]
    return cases


INVALID_NODE_CREATE_PAYLOADS: list[tuple[str, dict[str, Any]]] = _invalid_node_create_payloads()


def test_invalid_node_create_payload_table_is_large_enough() -> None:
    """非法创建用例表至少 49 组且用例 id 不重复。"""
    ids = [case for case, _ in INVALID_NODE_CREATE_PAYLOADS]
    assert len(ids) >= 49
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize(
    "payload",
    [pytest.param(payload, id=case) for case, payload in INVALID_NODE_CREATE_PAYLOADS],
)
def test_create_node_rejects_invalid_payload_with_unified_422(
    api_client: TestClient, payload: dict[str, Any]
) -> None:
    response = api_client.post("/api/v1/knowledge-nodes", json=payload)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    listed = api_client.get("/api/v1/knowledge-nodes")
    assert listed.status_code == 200
    assert listed.json() == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param([], id="list"),
        pytest.param("text", id="string"),
        pytest.param(123, id="int"),
        pytest.param(True, id="bool"),
    ],
)
def test_create_node_rejects_non_object_body(api_client: TestClient, body: Any) -> None:
    response = api_client.post("/api/v1/knowledge-nodes", json=body)
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_create_node_rejects_empty_body(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/knowledge-nodes")
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


# ---------------------------------------------------------------------------
# C. 父子层级：父节点存在性、重挂、清除父节点、自父与环检测
# ---------------------------------------------------------------------------


def _patch_node_ok(client: TestClient, node_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    """PATCH 节点并断言 200、契约通过，返回更新后的 JSON。"""
    response = client.patch(f"/api/v1/knowledge-nodes/{node_id}", json=patch)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    _assert_node_schema(data)
    return data


def _set_node_status(client: TestClient, node_id: str, status: str) -> None:
    """测试夹具：直接 SQL 把知识节点的审核状态置为 ``status``（仅用于准备/验证数据）。

    ``status`` 已从 PATCH 请求模型移除，只能经把关台流转改变；本函数绕开 HTTP 只为在
    实体测试里快速造出非 ``draft`` 行（如列表过滤所需的 approved/pending_review 行），
    不改 ``version``/``updated_at`` 等其它列。
    """
    conn = connect(client.app.state.settings.db_path)  # type: ignore[attr-defined]
    try:
        cursor = conn.execute(
            "UPDATE knowledge_nodes SET status = ? WHERE id = ?", (status, node_id)
        )
        assert cursor.rowcount == 1
    finally:
        conn.close()


def _ids(items: list[dict[str, Any]]) -> list[str]:
    """提取列表中每个条目的 id。"""
    return [str(item["id"]) for item in items]


def _make_tree(client: TestClient) -> dict[str, dict[str, Any]]:
    """创建两棵独立的树：根→章→节 与 另一根→另一章，返回命名映射。"""
    root = make_node(client, name="根节点（测试数据）", node_type="theme")
    chapter = make_node(
        client, name="章节点（测试数据）", node_type="chapter", parent_id=root["id"]
    )
    section = make_node(
        client,
        name="节节点（测试数据）",
        node_type="knowledge_point",
        parent_id=chapter["id"],
    )
    other_root = make_node(
        client, name="另一根节点（测试数据）", subject="physics", node_type="theme"
    )
    other_child = make_node(
        client,
        name="另一章节点（测试数据）",
        subject="physics",
        node_type="chapter",
        parent_id=other_root["id"],
    )
    return {
        "root": root,
        "chapter": chapter,
        "section": section,
        "other_root": other_root,
        "other_child": other_child,
    }


def test_create_node_with_missing_parent_returns_404(api_client: TestClient) -> None:
    missing = "kn_" + "0" * 32
    response = api_client.post("/api/v1/knowledge-nodes", json={**_BASE_NODE, "parent_id": missing})
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "parent_id"}
    assert missing not in response.text
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_create_node_with_hostile_parent_id_returns_404_without_echo(
    api_client: TestClient,
) -> None:
    for bad_parent in ("kn_' OR '1'='1", 'kn_"; DROP TABLE knowledge_nodes; --', "kn_中文父节点"):
        response = api_client.post(
            "/api/v1/knowledge-nodes", json={**_BASE_NODE, "parent_id": bad_parent}
        )
        error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
        assert error["details"] == {"field": "parent_id"}
        assert bad_parent not in response.text
    assert _list_nodes(api_client)["items"] == []


def test_create_node_with_empty_string_parent_id_is_treated_as_missing(
    api_client: TestClient,
) -> None:
    response = api_client.post("/api/v1/knowledge-nodes", json={**_BASE_NODE, "parent_id": ""})
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "parent_id"}
    assert _list_nodes(api_client)["items"] == []


def test_create_multi_level_tree_and_filter_children(api_client: TestClient) -> None:
    tree = _make_tree(api_client)
    root, chapter, section = tree["root"], tree["chapter"], tree["section"]
    other_root, other_child = tree["other_root"], tree["other_child"]
    assert root["parent_id"] is None
    assert chapter["parent_id"] == root["id"]
    assert section["parent_id"] == chapter["id"]
    assert other_root["parent_id"] is None
    assert other_child["parent_id"] == other_root["id"]

    assert _ids(_list_nodes(api_client, parent_id=root["id"])["items"]) == [chapter["id"]]
    assert _ids(_list_nodes(api_client, parent_id=chapter["id"])["items"]) == [section["id"]]
    assert _list_nodes(api_client, parent_id=section["id"])["items"] == []
    assert _ids(_list_nodes(api_client, parent_id=other_root["id"])["items"]) == [other_child["id"]]
    assert _list_nodes(api_client, parent_id="kn_missing_parent")["items"] == []

    root_items = _list_nodes(api_client, root_only=True)["items"]
    assert sorted(_ids(root_items)) == sorted([root["id"], other_root["id"]])
    assert _list_nodes(api_client, root_only=False)["items"] == _list_nodes(api_client)["items"]
    assert sorted(_ids(_list_nodes(api_client)["items"])) == sorted(
        [root["id"], chapter["id"], section["id"], other_root["id"], other_child["id"]]
    )


def test_list_root_only_and_parent_id_combined_returns_422_invalid_filter(
    api_client: TestClient,
) -> None:
    tree = _make_tree(api_client)
    root = tree["root"]
    for params in (
        {"root_only": "true", "parent_id": root["id"]},
        {"root_only": "true", "parent_id": ""},
        {"root_only": "1", "parent_id": root["id"]},
        {"root_only": "yes", "parent_id": root["id"]},
        {"root_only": "true", "parent_id": root["id"], "subject": "math"},
    ):
        response = api_client.get("/api/v1/knowledge-nodes", params=params)
        error = _assert_error(response, 422, "INVALID_FILTER")
        assert error["details"] == {"field": "root_only"}
        assert root["id"] not in response.text
    # root_only=false 与 parent_id 可共存：按父节点过滤直接子节点。
    ok = _list_nodes(api_client, root_only="false", parent_id=root["id"])
    assert _ids(ok["items"]) == [tree["chapter"]["id"]]


def test_patch_node_reparent_to_another_valid_node(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="节点 A（测试数据）")
    node_b = make_node(api_client, name="节点 B（测试数据）")
    assert node_a["parent_id"] is None

    updated = _patch_node_ok(api_client, node_a["id"], {"parent_id": node_b["id"]})
    assert updated["parent_id"] == node_b["id"]
    assert updated["version"] == 2
    assert updated["name"] == node_a["name"]
    assert updated["status"] == "draft"
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_a['id']}").json() == updated

    assert _ids(_list_nodes(api_client, root_only=True)["items"]) == [node_b["id"]]
    assert _ids(_list_nodes(api_client, parent_id=node_b["id"])["items"]) == [node_a["id"]]


def test_patch_node_clear_parent_makes_root(api_client: TestClient) -> None:
    parent = make_node(api_client, name="父节点（测试数据）", node_type="chapter")
    child = make_node(
        api_client,
        name="子节点（测试数据）",
        parent_id=parent["id"],
    )
    updated = _patch_node_ok(api_client, child["id"], {"parent_id": None})
    assert updated["parent_id"] is None
    assert updated["version"] == 2
    assert updated["name"] == child["name"]
    assert api_client.get(f"/api/v1/knowledge-nodes/{child['id']}").json() == updated

    assert sorted(_ids(_list_nodes(api_client, root_only=True)["items"])) == sorted(
        [parent["id"], child["id"]]
    )
    assert _list_nodes(api_client, parent_id=parent["id"])["items"] == []


def test_patch_node_self_parent_returns_422(api_client: TestClient) -> None:
    node = make_node(api_client, name="自父节点（测试数据）")
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{node['id']}", json={"parent_id": node["id"]}
    )
    error = _assert_error(response, 422, "SELF_PARENT")
    assert error["details"] == {"field": "parent_id"}
    assert node["id"] not in response.text
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_patch_node_parent_to_nonexistent_returns_404(api_client: TestClient) -> None:
    node = make_node(api_client, name="待挂接节点（测试数据）")
    missing = "kn_" + "0" * 32
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{node['id']}", json={"parent_id": missing}
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "parent_id"}
    assert missing not in response.text
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_patch_node_parent_cycle_direct_child_returns_422(api_client: TestClient) -> None:
    parent = make_node(api_client, name="环父节点（测试数据）", node_type="chapter")
    child = make_node(
        api_client,
        name="环子节点（测试数据）",
        node_type="knowledge_point",
        parent_id=parent["id"],
    )
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{parent['id']}", json={"parent_id": child["id"]}
    )
    error = _assert_error(response, 422, "PARENT_CYCLE")
    assert error["details"] == {"field": "parent_id"}
    assert parent["id"] not in response.text
    assert api_client.get(f"/api/v1/knowledge-nodes/{parent['id']}").json() == parent
    assert api_client.get(f"/api/v1/knowledge-nodes/{child['id']}").json() == child


def test_patch_node_parent_cycle_deep_descendant_returns_422(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="链 A（测试数据）")
    node_b = make_node(api_client, name="链 B（测试数据）", parent_id=node_a["id"])
    node_c = make_node(api_client, name="链 C（测试数据）", parent_id=node_b["id"])
    node_d = make_node(api_client, name="链 D（测试数据）", parent_id=node_c["id"])
    before = {node["id"]: node for node in (node_a, node_b, node_c, node_d)}

    # 把任意节点挂到自己的后代（直接子节点、孙节点、曾孙节点）都会成环。
    for ancestor, new_parent in (
        (node_a, node_b),
        (node_a, node_c),
        (node_a, node_d),
        (node_b, node_c),
        (node_b, node_d),
        (node_c, node_d),
    ):
        response = api_client.patch(
            f"/api/v1/knowledge-nodes/{ancestor['id']}",
            json={"parent_id": new_parent["id"]},
        )
        error = _assert_error(response, 422, "PARENT_CYCLE")
        assert error["details"] == {"field": "parent_id"}
        assert new_parent["id"] not in response.text
        assert (
            api_client.get(f"/api/v1/knowledge-nodes/{ancestor['id']}").json()
            == before[ancestor["id"]]
        )

    # 祖先作为父节点不是环：把最深节点重挂到根上合法。
    reattached = _patch_node_ok(api_client, node_d["id"], {"parent_id": node_a["id"]})
    assert reattached["parent_id"] == node_a["id"]
    assert reattached["version"] == 2
    assert reattached["name"] == node_d["name"]


def test_patch_node_parent_cycle_mixed_with_other_fields_is_atomic(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="原子链 A（测试数据）")
    node_b = make_node(api_client, name="原子链 B（测试数据）", parent_id=node_a["id"])
    node_c = make_node(api_client, name="原子链 C（测试数据）", parent_id=node_b["id"])
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{node_a['id']}",
        json={"name": "不应写入（测试数据）", "difficulty": 2, "parent_id": node_c["id"]},
    )
    _assert_error(response, 422, "PARENT_CYCLE")
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_a['id']}").json() == node_a
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_b['id']}").json() == node_b
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_c['id']}").json() == node_c


def test_patch_node_parent_nonexistent_mixed_with_other_fields_is_atomic(
    api_client: TestClient,
) -> None:
    node = make_node(api_client, name="原子节点（测试数据）")
    missing = "kn_" + "0" * 32
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{node['id']}",
        json={"name": "不应写入（测试数据）", "difficulty": 5, "parent_id": missing},
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "parent_id"}
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_patch_node_self_parent_mixed_with_other_fields_is_atomic(
    api_client: TestClient,
) -> None:
    node = make_node(api_client, name="自父原子节点（测试数据）")
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{node['id']}",
        json={"difficulty": 3, "teaching_path": "skip", "parent_id": node["id"]},
    )
    error = _assert_error(response, 422, "SELF_PARENT")
    assert error["details"] == {"field": "parent_id"}
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_patch_node_parent_unchanged_value_is_allowed(api_client: TestClient) -> None:
    parent = make_node(api_client, name="不变父节点（测试数据）", node_type="chapter")
    child = make_node(api_client, name="不变子节点（测试数据）", parent_id=parent["id"])
    updated = _patch_node_ok(api_client, child["id"], {"parent_id": parent["id"]})
    assert updated["parent_id"] == parent["id"]
    assert updated["version"] == 2
    assert updated["name"] == child["name"]
    assert updated["created_at"] == child["created_at"]


def test_patch_node_reparent_deep_chain_works(api_client: TestClient) -> None:
    nodes = [make_node(api_client, name="深链节点-0（测试数据）")]
    for index in range(1, 15):
        nodes.append(
            make_node(
                api_client,
                name=f"深链节点-{index}（测试数据）",
                parent_id=nodes[index - 1]["id"],
            )
        )
    first, last = nodes[0], nodes[-1]

    detached = _patch_node_ok(api_client, last["id"], {"parent_id": None})
    assert detached["parent_id"] is None
    assert detached["version"] == 2

    reattached = _patch_node_ok(api_client, last["id"], {"parent_id": first["id"]})
    assert reattached["parent_id"] == first["id"]
    assert reattached["version"] == 3

    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{first['id']}", json={"parent_id": last["id"]}
    )
    error = _assert_error(response, 422, "PARENT_CYCLE")
    assert error["details"] == {"field": "parent_id"}
    assert api_client.get(f"/api/v1/knowledge-nodes/{first['id']}").json() == first


def test_patch_parent_check_terminates_on_corrupted_cycle_with_depth_limit(
    api_client: TestClient, tmp_path: Path
) -> None:
    """库中已存在异常 parent 环时，环检测在深度上限内结束（不死循环）并允许挂接无关节点。"""
    node_a = make_node(api_client, name="异常环 A（测试数据）")
    node_b = make_node(api_client, name="异常环 B（测试数据）", parent_id=node_a["id"])
    outsider = make_node(api_client, name="环外节点（测试数据）")
    assert PARENT_CHAIN_MAX_DEPTH == 1000

    conn = connect(tmp_path / "knowledge-test.db")
    try:
        conn.execute(
            "UPDATE knowledge_nodes SET parent_id = ? WHERE id = ?",
            (node_b["id"], node_a["id"]),
        )
        conn.execute(
            "UPDATE knowledge_nodes SET parent_id = ? WHERE id = ?",
            (node_a["id"], node_b["id"]),
        )
        corrupted = tuple(
            conn.execute(
                "SELECT parent_id FROM knowledge_nodes WHERE id IN (?, ?) ORDER BY id",
                (node_a["id"], node_b["id"]),
            ).fetchall()
        )
    finally:
        conn.close()
    assert {row["parent_id"] for row in corrupted} == {node_a["id"], node_b["id"]}

    updated = _patch_node_ok(api_client, outsider["id"], {"parent_id": node_a["id"]})
    assert updated["parent_id"] == node_a["id"]
    assert updated["version"] == 2


# ---------------------------------------------------------------------------
# D. 列表过滤与分页
# ---------------------------------------------------------------------------

_CATALOG_ALL_KEYS: tuple[str, ...] = (
    "root",
    "math_senior_kp_normal_draft",
    "math_senior_method_skip_approved",
    "physics_senior_kp_pending",
    "physics_senior_experiment_normal",
    "physics_junior_kp_normal",
    "chemistry_senior_kp_normal",
    "physics_senior_kp_skip_approved",
    "physics_senior_kp_normal_pending_review",
)


def _seed_nodes_catalog(client: TestClient) -> dict[str, dict[str, Any]]:
    """创建 9 个覆盖各过滤维度的节点，用测试夹具直接 SQL 置部分审核状态后返回最新映射。"""
    root = make_node(
        client,
        name="物理根（测试数据）",
        subject="physics",
        stage="senior",
        node_type="chapter",
    )
    catalog: dict[str, dict[str, Any]] = {
        "root": root,
        "math_senior_kp_normal_draft": make_node(
            client,
            name="数学知识点-草稿（测试数据）",
            subject="math",
            stage="senior",
            node_type="knowledge_point",
            teaching_path="normal",
        ),
        "math_senior_method_skip_approved": make_node(
            client,
            name="数学方法-跳过（测试数据）",
            subject="math",
            stage="senior",
            node_type="method",
            teaching_path="skip",
            teaching_path_note="学校教学跳过（测试数据）",
        ),
        "physics_senior_kp_pending": make_node(
            client,
            name="物理知识点-待补（测试数据）",
            subject="physics",
            stage="senior",
            node_type="knowledge_point",
            teaching_path="pending",
            teaching_path_note="需先补修（测试数据）",
            parent_id=root["id"],
        ),
        "physics_senior_experiment_normal": make_node(
            client,
            name="物理实验-正常（测试数据）",
            subject="physics",
            stage="senior",
            node_type="experiment",
            teaching_path="normal",
            parent_id=root["id"],
        ),
        "physics_junior_kp_normal": make_node(
            client,
            name="物理初中知识点-正常（测试数据）",
            subject="physics",
            stage="junior",
            node_type="knowledge_point",
            teaching_path="normal",
        ),
        "chemistry_senior_kp_normal": make_node(
            client,
            name="化学知识点-正常（测试数据）",
            subject="chemistry",
            stage="senior",
            node_type="knowledge_point",
            teaching_path="normal",
        ),
        "physics_senior_kp_skip_approved": make_node(
            client,
            name="物理知识点-跳过-通过（测试数据）",
            subject="physics",
            stage="senior",
            node_type="knowledge_point",
            teaching_path="skip",
        ),
        "physics_senior_kp_normal_pending_review": make_node(
            client,
            name="物理知识点-正常-待审（测试数据）",
            subject="physics",
            stage="senior",
            node_type="knowledge_point",
            teaching_path="normal",
        ),
    }
    _set_node_status(client, catalog["math_senior_method_skip_approved"]["id"], "approved")
    _set_node_status(client, catalog["physics_senior_kp_skip_approved"]["id"], "approved")
    _set_node_status(
        client, catalog["physics_senior_kp_normal_pending_review"]["id"], "pending_review"
    )
    for key, node in list(catalog.items()):
        fetched = client.get(f"/api/v1/knowledge-nodes/{node['id']}")
        assert fetched.status_code == 200
        catalog[key] = fetched.json()
    return catalog


_FILTER_CASES: list[tuple[str, dict[str, Any], tuple[str, ...]]] = [
    (
        "subject-physics",
        {"subject": "physics"},
        (
            "root",
            "physics_senior_kp_pending",
            "physics_senior_experiment_normal",
            "physics_junior_kp_normal",
            "physics_senior_kp_skip_approved",
            "physics_senior_kp_normal_pending_review",
        ),
    ),
    (
        "subject-math",
        {"subject": "math"},
        ("math_senior_kp_normal_draft", "math_senior_method_skip_approved"),
    ),
    ("subject-chemistry", {"subject": "chemistry"}, ("chemistry_senior_kp_normal",)),
    ("subject-other-empty", {"subject": "other"}, ()),
    ("stage-junior", {"stage": "junior"}, ("physics_junior_kp_normal",)),
    ("stage-other-empty", {"stage": "other"}, ()),
    (
        "node-type-experiment",
        {"node_type": "experiment"},
        ("physics_senior_experiment_normal",),
    ),
    ("node-type-method", {"node_type": "method"}, ("math_senior_method_skip_approved",)),
    ("node-type-theme-empty", {"node_type": "theme"}, ()),
    (
        "teaching-path-skip",
        {"teaching_path": "skip"},
        ("math_senior_method_skip_approved", "physics_senior_kp_skip_approved"),
    ),
    ("teaching-path-pending", {"teaching_path": "pending"}, ("physics_senior_kp_pending",)),
    (
        "teaching-path-normal",
        {"teaching_path": "normal"},
        (
            "root",
            "math_senior_kp_normal_draft",
            "physics_senior_experiment_normal",
            "physics_junior_kp_normal",
            "chemistry_senior_kp_normal",
            "physics_senior_kp_normal_pending_review",
        ),
    ),
    (
        "status-approved",
        {"status": "approved"},
        ("math_senior_method_skip_approved", "physics_senior_kp_skip_approved"),
    ),
    (
        "status-pending-review",
        {"status": "pending_review"},
        ("physics_senior_kp_normal_pending_review",),
    ),
    (
        "status-draft",
        {"status": "draft"},
        (
            "root",
            "math_senior_kp_normal_draft",
            "physics_senior_kp_pending",
            "physics_senior_experiment_normal",
            "physics_junior_kp_normal",
            "chemistry_senior_kp_normal",
        ),
    ),
    ("status-archived-empty", {"status": "archived"}, ()),
    (
        "parent-id-root",
        {"parent_id": "ROOT"},
        ("physics_senior_kp_pending", "physics_senior_experiment_normal"),
    ),
    (
        "root-only-true",
        {"root_only": "true"},
        (
            "root",
            "math_senior_kp_normal_draft",
            "math_senior_method_skip_approved",
            "physics_junior_kp_normal",
            "chemistry_senior_kp_normal",
            "physics_senior_kp_skip_approved",
            "physics_senior_kp_normal_pending_review",
        ),
    ),
    ("root-only-false-all", {"root_only": "false"}, _CATALOG_ALL_KEYS),
    (
        "subject-physics+teaching-path-skip",
        {"subject": "physics", "teaching_path": "skip"},
        ("physics_senior_kp_skip_approved",),
    ),
    (
        "subject-physics+stage-senior+kp",
        {"subject": "physics", "stage": "senior", "node_type": "knowledge_point"},
        (
            "physics_senior_kp_pending",
            "physics_senior_kp_skip_approved",
            "physics_senior_kp_normal_pending_review",
        ),
    ),
    (
        "subject-physics+status-approved",
        {"subject": "physics", "status": "approved"},
        ("physics_senior_kp_skip_approved",),
    ),
    (
        "subject-physics+status-draft",
        {"subject": "physics", "status": "draft"},
        (
            "root",
            "physics_senior_kp_pending",
            "physics_senior_experiment_normal",
            "physics_junior_kp_normal",
        ),
    ),
    (
        "parent+node-type",
        {"parent_id": "ROOT", "node_type": "experiment"},
        ("physics_senior_experiment_normal",),
    ),
    (
        "parent+subject+path",
        {"parent_id": "ROOT", "subject": "physics", "teaching_path": "pending"},
        ("physics_senior_kp_pending",),
    ),
    (
        "math+senior+method+skip+approved",
        {
            "subject": "math",
            "stage": "senior",
            "node_type": "method",
            "teaching_path": "skip",
            "status": "approved",
        },
        ("math_senior_method_skip_approved",),
    ),
    ("chemistry+skip-empty", {"subject": "chemistry", "teaching_path": "skip"}, ()),
    ("pending+junior-empty", {"teaching_path": "pending", "stage": "junior"}, ()),
    ("parent-leaf-empty", {"parent_id": "LEAF"}, ()),
    ("parent-missing-id-empty", {"parent_id": "kn_does_not_exist"}, ()),
]


@pytest.mark.parametrize(
    ("params", "expected_keys"),
    [pytest.param(params, keys, id=case) for case, params, keys in _FILTER_CASES],
)
def test_list_nodes_filters_single_and_combined(
    api_client: TestClient, params: dict[str, Any], expected_keys: tuple[str, ...]
) -> None:
    catalog = _seed_nodes_catalog(api_client)
    query: dict[str, Any] = dict(params)
    if query.get("parent_id") == "ROOT":
        query["parent_id"] = catalog["root"]["id"]
    elif query.get("parent_id") == "LEAF":
        query["parent_id"] = catalog["math_senior_kp_normal_draft"]["id"]
    payload = _list_nodes(api_client, **query)
    expected_ids = sorted(catalog[key]["id"] for key in expected_keys)
    assert _ids(payload["items"]) == expected_ids
    assert payload["next_cursor"] is None


def test_list_nodes_empty_returns_empty_items_and_null_cursor(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _list_nodes(api_client, root_only=True) == {"items": [], "next_cursor": None, "total": 0}
    assert _list_nodes(api_client, subject="physics") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_nodes_default_returns_all_sorted_by_id(api_client: TestClient) -> None:
    created = [
        make_node(api_client, name=f"默认列表节点-{index}（测试数据）") for index in range(6)
    ]
    payload = _list_nodes(api_client)
    assert _ids(payload["items"]) == sorted(node["id"] for node in created)
    assert payload["next_cursor"] is None
    assert len(payload["items"]) == 6


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"subject": "art"}, id="subject-invalid"),
        pytest.param({"subject": "Physics"}, id="subject-wrong-case"),
        pytest.param({"subject": ""}, id="subject-empty"),
        pytest.param({"stage": "college"}, id="stage-invalid"),
        pytest.param({"stage": "Senior"}, id="stage-wrong-case"),
        pytest.param({"node_type": "section"}, id="node-type-invalid"),
        pytest.param({"node_type": ""}, id="node-type-empty"),
        pytest.param({"teaching_path": "skipped"}, id="teaching-path-invalid"),
        pytest.param({"teaching_path": "Normal"}, id="teaching-path-wrong-case"),
        pytest.param({"status": "published"}, id="status-invalid"),
        pytest.param({"status": "DRAFT"}, id="status-wrong-case"),
        pytest.param({"limit": "0"}, id="limit-zero"),
        pytest.param({"limit": "201"}, id="limit-too-large"),
        pytest.param({"limit": "-1"}, id="limit-negative"),
        pytest.param({"limit": "abc"}, id="limit-not-int"),
        pytest.param({"limit": "1.5"}, id="limit-float"),
        pytest.param({"limit": ""}, id="limit-empty"),
        pytest.param({"root_only": "maybe"}, id="root-only-invalid"),
        pytest.param({"subject": "art", "stage": "college"}, id="two-invalid-enums"),
    ],
)
def test_list_nodes_rejects_invalid_query_params_with_422(
    api_client: TestClient, params: dict[str, Any]
) -> None:
    make_node(api_client, name="合法节点（测试数据）")
    response = api_client.get("/api/v1/knowledge-nodes", params=params)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize("page_size", [1, 2, 3, 7, 10, 50, 200])
def test_list_nodes_pagination_walks_all_pages_without_gaps_or_duplicates(
    api_client: TestClient, page_size: int
) -> None:
    created = [make_node(api_client, name=f"分页节点-{index}（测试数据）") for index in range(7)]
    expected_ids = sorted(node["id"] for node in created)
    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": page_size}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_nodes(api_client, **params)
        pages += 1
        assert len(payload["items"]) <= page_size
        collected.extend(_ids(payload["items"]))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert cursor == payload["items"][-1]["id"]
        assert pages <= 10
    assert collected == expected_ids
    assert len(collected) == len(set(collected)) == 7
    assert pages == (7 + page_size - 1) // page_size


def test_list_nodes_pagination_with_filters(api_client: TestClient) -> None:
    physics: list[dict[str, Any]] = []
    for index in range(8):
        subject = "physics" if index % 2 == 0 else "math"
        node = make_node(api_client, name=f"过滤分页-{index}（测试数据）", subject=subject)
        if subject == "physics":
            physics.append(node)
    expected = sorted(node["id"] for node in physics)
    collected: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"subject": "physics", "limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_nodes(api_client, **params)
        assert len(payload["items"]) == 1
        assert payload["items"][0]["subject"] == "physics"
        collected.extend(_ids(payload["items"]))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert collected == expected
    assert len(collected) == 4


def test_list_nodes_cursor_beyond_all_ids_returns_empty_page(api_client: TestClient) -> None:
    for index in range(3):
        make_node(api_client, name=f"游标节点-{index}（测试数据）")
    assert _list_nodes(api_client, cursor="zzzz") == {"items": [], "next_cursor": None, "total": 3}
    assert _list_nodes(api_client, cursor="kn_" + "f" * 32) == {
        "items": [],
        "next_cursor": None,
        "total": 3,
    }


def test_list_nodes_cursor_equal_to_last_id_returns_empty_page(api_client: TestClient) -> None:
    created = [make_node(api_client, name=f"末页节点-{index}（测试数据）") for index in range(3)]
    last_id = max(node["id"] for node in created)
    assert _list_nodes(api_client, cursor=last_id) == {"items": [], "next_cursor": None, "total": 3}
    first_id = min(node["id"] for node in created)
    remaining = _list_nodes(api_client, cursor=first_id)
    assert _ids(remaining["items"]) == sorted(node["id"] for node in created)[1:]


def test_list_nodes_cursor_with_sql_injection_is_treated_as_literal(
    api_client: TestClient,
) -> None:
    created = [make_node(api_client, name=f"注入游标节点-{index}") for index in range(2)]
    all_ids = sorted(node["id"] for node in created)
    assert _list_nodes(api_client, cursor="kn_zzz' OR '1'='1") == {
        "items": [],
        "next_cursor": None,
        "total": 2,
    }
    injected_prefix = _list_nodes(api_client, cursor="' OR '1'='1")
    assert _ids(injected_prefix["items"]) == all_ids
    special_prefix = _list_nodes(api_client, cursor="' OR 1=1 -- 中文😀")
    assert special_prefix["next_cursor"] is None
    assert _ids(special_prefix["items"]) == all_ids
    beyond = _list_nodes(api_client, cursor="kn_中文😀' OR 1=1 --")
    assert beyond == {"items": [], "next_cursor": None, "total": 2}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created[0]['id']}").json() == created[0]


def test_list_nodes_default_limit_50_and_cursor_continuation(api_client: TestClient) -> None:
    created = [make_node(api_client, name=f"默认分页-{index}（测试数据）") for index in range(52)]
    expected_ids = sorted(node["id"] for node in created)
    first = _list_nodes(api_client)
    assert len(first["items"]) == 50
    assert first["next_cursor"] == first["items"][-1]["id"]
    second = _list_nodes(api_client, cursor=first["next_cursor"])
    assert len(second["items"]) == 2
    assert second["next_cursor"] is None
    assert _ids(first["items"]) + _ids(second["items"]) == expected_ids


def test_list_nodes_limit_bounds_one_and_two_hundred_accepted(api_client: TestClient) -> None:
    node = make_node(api_client, name="边界条数节点（测试数据）")
    assert _ids(_list_nodes(api_client, limit=1)["items"]) == [node["id"]]
    assert _ids(_list_nodes(api_client, limit=200)["items"]) == [node["id"]]


# ---------------------------------------------------------------------------
# E. 节点 PATCH：逐字段更新、显式 null、不可空 null、版本自增、空更新与 404
# ---------------------------------------------------------------------------

_UPDATED_DESCRIPTION: dict[str, Any] = {
    "concept": "更新后的概念（测试数据）",
    "formula": None,
    "applicable_conditions": "更新后的适用条件",
    "common_mistakes": ["更新后的易错点"],
    "note": "更新后的备注",
}

_UPDATED_TEXTBOOK_MAPPING: dict[str, Any] = {
    "textbook": "人教版高中化学（更新，测试数据）",
    "volume": "必修第二册",
    "chapter": "第五章 化工生产中的重要非金属元素",
    "section": "第一节 硫及其化合物",
    "page_hint": "P20-P24",
}

_UPDATED_SUPPLEMENTARY_MAPPING: dict[str, Any] = {
    "guide": "5·3高中同步化学（更新，测试数据）",
    "volume": "必修第二册",
    "chapter": "第五章",
    "page_hint": "P10",
}

_NODE_FIELD_UPDATES: list[tuple[str, Any]] = [
    ("name", "动量定理（更新后，测试数据）"),
    ("aliases", ["动量定理", "冲量定理"]),
    ("subject", "chemistry"),
    ("stage", "junior"),
    ("module", "必修"),
    ("volume", "人教版必修第二册"),
    ("node_type", "method"),
    ("curriculum_basis", ["课标条目 A（更新）", "课标条目 B（更新）"]),
    ("textbook_mapping", [dict(_UPDATED_TEXTBOOK_MAPPING)]),
    ("supplementary_mapping", [dict(_UPDATED_SUPPLEMENTARY_MAPPING)]),
    ("key_point", False),
    ("difficult_point", False),
    ("literacy_tags", ["科学探究", "证据推理"]),
    ("exam_frequency", "low"),
    ("difficulty", 2),
    ("description", {**_UPDATED_DESCRIPTION, "common_mistakes": ["更新后的易错点"]}),
    ("teaching_path", "pending"),
    ("teaching_path_note", "需先补修（更新后，测试数据）"),
    ("sources", ["src_aaa", "src_bbb"]),
]

_NON_NULLABLE_NODE_PATCH_FIELDS: tuple[str, ...] = (
    "name",
    "aliases",
    "subject",
    "stage",
    "node_type",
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
    "sources",
)


def test_node_field_update_table_covers_all_updatable_fields() -> None:
    """逐字段更新表覆盖 PATCH 模型可更新的 19 个字段。

    ``parent_id`` 另有父子规则测试覆盖；``status`` 已从 PATCH 模型移除，只能经把关台流转。
    """
    fields = [field for field, _ in _NODE_FIELD_UPDATES]
    assert len(fields) == len(set(fields)) == 19
    assert set(fields) == set(NODE_UPDATABLE_COLUMNS) - {"parent_id", "status"}
    assert len(_NON_NULLABLE_NODE_PATCH_FIELDS) == 16
    assert set(_NON_NULLABLE_NODE_PATCH_FIELDS) == set(NODE_UPDATABLE_COLUMNS) - {
        "module",
        "volume",
        "parent_id",
        "teaching_path_note",
        "status",
    }


@pytest.mark.parametrize(
    ("field", "new_value"),
    [pytest.param(field, value, id=field) for field, value in _NODE_FIELD_UPDATES],
)
def test_patch_node_each_field_is_applied_and_others_unchanged(
    api_client: TestClient, field: str, new_value: Any
) -> None:
    created = make_node(api_client, **_rich_node_payload())
    updated = _patch_node_ok(api_client, created["id"], {field: new_value})
    assert updated[field] == new_value
    for other in NODE_FIELDS:
        if other in (field, "version", "updated_at"):
            continue
        assert updated[other] == created[other], other
    assert updated["version"] == created["version"] + 1 == 2
    assert updated["created_at"] == created["created_at"]
    assert _parse_utc_iso(updated["updated_at"]) >= _parse_utc_iso(created["updated_at"])
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == updated


def test_patch_node_sequential_updates_increment_version_and_refresh_updated_at(
    api_client: TestClient,
) -> None:
    created = make_node(api_client)
    previous = created
    patches: tuple[dict[str, Any], ...] = (
        {"name": "第一次更新（测试数据）"},
        {"difficulty": 3},
        {"teaching_path": "skip", "teaching_path_note": "学校教学跳过（测试数据）"},
    )
    for index, patch in enumerate(patches, start=1):
        time.sleep(0.02)
        current = _patch_node_ok(api_client, created["id"], patch)
        assert current["version"] == 1 + index
        assert _parse_utc_iso(current["updated_at"]) > _parse_utc_iso(previous["updated_at"])
        assert current["created_at"] == created["created_at"]
        assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == current
        previous = current
    assert previous["name"] == "第一次更新（测试数据）"
    assert previous["difficulty"] == 3
    assert previous["teaching_path"] == "skip"
    assert previous["teaching_path_note"] == "学校教学跳过（测试数据）"
    assert previous["status"] == "draft"
    assert previous["version"] == 4
    assert previous["created_at"] == created["created_at"]


@pytest.mark.parametrize("field", ["module", "volume", "teaching_path_note", "parent_id"])
def test_patch_node_nullable_field_explicit_null_clears_it(
    api_client: TestClient, field: str
) -> None:
    parent = make_node(api_client, name="可空字段父节点（测试数据）", node_type="chapter")
    created = make_node(api_client, **_rich_node_payload(parent_id=parent["id"]))
    assert created[field] is not None
    updated = _patch_node_ok(api_client, created["id"], {field: None})
    assert updated[field] is None
    for other in NODE_FIELDS:
        if other in (field, "version", "updated_at"):
            continue
        assert updated[other] == created[other], other
    assert updated["version"] == 2
    assert updated["created_at"] == created["created_at"]
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == updated
    if field == "parent_id":
        assert sorted(_ids(_list_nodes(api_client, root_only=True)["items"])) == sorted(
            [parent["id"], created["id"]]
        )
        assert _list_nodes(api_client, parent_id=parent["id"])["items"] == []


def test_patch_node_explicit_null_clears_all_nullable_fields_together(
    api_client: TestClient,
) -> None:
    parent = make_node(api_client, name="全部可空父节点（测试数据）", node_type="chapter")
    created = make_node(api_client, **_rich_node_payload(parent_id=parent["id"]))
    updated = _patch_node_ok(
        api_client,
        created["id"],
        {"module": None, "volume": None, "teaching_path_note": None, "parent_id": None},
    )
    assert updated["module"] is None
    assert updated["volume"] is None
    assert updated["teaching_path_note"] is None
    assert updated["parent_id"] is None
    assert updated["version"] == 2
    for other in NODE_FIELDS:
        if other in (
            "module",
            "volume",
            "teaching_path_note",
            "parent_id",
            "version",
            "updated_at",
        ):
            continue
        assert updated[other] == created[other], other
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == updated
    assert sorted(_ids(_list_nodes(api_client, root_only=True)["items"])) == sorted(
        [parent["id"], created["id"]]
    )


@pytest.mark.parametrize("field", _NON_NULLABLE_NODE_PATCH_FIELDS)
def test_patch_node_non_nullable_field_explicit_null_rejected(
    api_client: TestClient, field: str
) -> None:
    created = make_node(api_client, **_rich_node_payload())
    response = api_client.patch(f"/api/v1/knowledge-nodes/{created['id']}", json={field: None})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


@pytest.mark.parametrize(
    "patch",
    [
        pytest.param(
            {"name": "不应写入（测试数据）", "difficulty": None}, id="name-and-difficulty"
        ),
        pytest.param(
            {"teaching_path": "skip", "description": None}, id="teaching-path-and-description"
        ),
        pytest.param({"key_point": False, "aliases": None}, id="key-point-and-aliases"),
        pytest.param({"sources": [], "parent_id": None, "status": None}, id="mixed-status-unknown"),
    ],
)
def test_patch_node_mixed_valid_and_non_nullable_null_rejected_atomically(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    created = make_node(api_client, **_rich_node_payload())
    response = api_client.patch(f"/api/v1/knowledge-nodes/{created['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


@pytest.mark.parametrize(
    "patch",
    [
        pytest.param({"id": "kn_" + "0" * 32}, id="id"),
        pytest.param({"version": 99}, id="version"),
        pytest.param({"created_at": "2026-12-28T00:00:00Z"}, id="created_at"),
        pytest.param({"updated_at": "2026-12-28T00:00:00Z"}, id="updated_at"),
        pytest.param({"status": "approved"}, id="status"),
        pytest.param({"status": None}, id="status-null"),
        pytest.param(
            {"name": "合法字段（测试数据）", "status": "approved"}, id="valid-plus-status"
        ),
        pytest.param({"unknown": 1}, id="unknown"),
        pytest.param({"name": "合法字段（测试数据）", "id": "kn_other"}, id="valid-plus-forbidden"),
    ],
)
def test_patch_node_rejects_immutable_and_unknown_fields(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    created = make_node(api_client, **_rich_node_payload())
    response = api_client.patch(f"/api/v1/knowledge-nodes/{created['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


def test_patch_node_empty_object_returns_400_empty_update_without_changes(
    api_client: TestClient,
) -> None:
    created = make_node(api_client, **_rich_node_payload())
    response = api_client.patch(f"/api/v1/knowledge-nodes/{created['id']}", json={})
    error = _assert_error(response, 400, "EMPTY_UPDATE")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


def test_patch_missing_node_returns_404_before_route_level_checks(
    api_client: TestClient,
) -> None:
    missing = "kn_" + "0" * 32
    for patch in (
        {},
        {"name": "新名字（测试数据）"},
        {"parent_id": missing},
        {"parent_id": None, "difficulty": 5},
    ):
        response = api_client.patch(f"/api/v1/knowledge-nodes/{missing}", json=patch)
        error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
        assert error["details"] == {}
        assert missing not in response.text
    # 模型层校验先于路由层存在性检查：不可空字段显式 null 仍为 422。
    invalid_body = api_client.patch(f"/api/v1/knowledge-nodes/{missing}", json={"name": None})
    _assert_error(invalid_body, 422, "VALIDATION_ERROR")
    # status 已从 PATCH 模型移除：即使目标不存在也先在模型层 422（不落库、不泄露存在性）
    for status_patch in ({"status": "approved"}, {"status": None}, {"status": "draft"}):
        rejected = api_client.patch(f"/api/v1/knowledge-nodes/{missing}", json=status_patch)
        error = _assert_error(rejected, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


_INVALID_NODE_PATCHES: list[tuple[str, dict[str, Any]]] = [
    ("empty-name", {"name": ""}),
    ("name-not-string", {"name": 123}),
    ("aliases-empty-item", {"aliases": [""]}),
    ("aliases-not-list", {"aliases": "别名"}),
    ("curriculum-basis-empty-item", {"curriculum_basis": [""]}),
    ("literacy-tags-empty-item", {"literacy_tags": [""]}),
    ("sources-empty-item", {"sources": [""]}),
    ("sources-not-list", {"sources": "src_x"}),
    ("invalid-subject", {"subject": "art"}),
    ("invalid-stage", {"stage": "college"}),
    ("invalid-node-type", {"node_type": "section"}),
    ("invalid-exam-frequency", {"exam_frequency": "extreme"}),
    ("invalid-teaching-path", {"teaching_path": "skipped"}),
    ("status-unknown-field", {"status": "published"}),
    ("difficulty-zero", {"difficulty": 0}),
    ("difficulty-six", {"difficulty": 6}),
    ("difficulty-string", {"difficulty": "hard"}),
    ("key-point-maybe", {"key_point": "maybe"}),
    ("difficult-point-int-two", {"difficult_point": 2}),
    ("module-not-string", {"module": 123}),
    ("volume-not-string", {"volume": 123}),
    ("parent-id-not-string", {"parent_id": 123}),
    ("teaching-path-note-not-string", {"teaching_path_note": 123}),
    ("description-empty-object", {"description": {}}),
    ("description-missing-subfields", {"description": {"concept": "只有概念"}}),
    ("description-extra-field", {"description": {**_FULL_DESCRIPTION, "extra": "x"}}),
    (
        "textbook-mapping-incomplete",
        {"textbook_mapping": [{"textbook": "教材", "chapter": "第一章"}]},
    ),
    (
        "textbook-mapping-extra-field",
        {"textbook_mapping": [{**_FULL_TEXTBOOK_MAPPING, "extra": "x"}]},
    ),
    (
        "textbook-mapping-empty-textbook",
        {"textbook_mapping": [{**_FULL_TEXTBOOK_MAPPING, "textbook": ""}]},
    ),
    ("supplementary-mapping-incomplete", {"supplementary_mapping": [{"guide": "教辅"}]}),
    (
        "supplementary-mapping-empty-guide",
        {"supplementary_mapping": [{**_FULL_SUPPLEMENTARY_MAPPING, "guide": ""}]},
    ),
    (
        "supplementary-mapping-extra-field",
        {"supplementary_mapping": [{**_FULL_SUPPLEMENTARY_MAPPING, "extra": "x"}]},
    ),
]


@pytest.mark.parametrize(
    "patch",
    [pytest.param(patch, id=case) for case, patch in _INVALID_NODE_PATCHES],
)
def test_patch_node_rejects_invalid_field_values_with_422(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    created = make_node(api_client, **_rich_node_payload())
    response = api_client.patch(f"/api/v1/knowledge-nodes/{created['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


def test_patch_node_common_mistakes_allows_empty_string_item(api_client: TestClient) -> None:
    description = {
        "concept": "概念（测试数据）",
        "formula": None,
        "applicable_conditions": None,
        "common_mistakes": [""],
        "note": None,
    }
    created = make_node(api_client)
    updated = _patch_node_ok(api_client, created["id"], {"description": description})
    assert updated["description"] == description
    assert updated["description"]["common_mistakes"] == [""]
    assert updated["version"] == 2


def test_patch_node_replaces_lists_and_description_wholesale(api_client: TestClient) -> None:
    created = make_node(api_client, **_rich_node_payload())
    new_description = {
        "concept": "全新概念（测试数据）",
        "formula": None,
        "applicable_conditions": None,
        "common_mistakes": [],
        "note": None,
    }
    updated = _patch_node_ok(
        api_client,
        created["id"],
        {"aliases": ["唯一新别名"], "description": new_description},
    )
    assert updated["aliases"] == ["唯一新别名"]
    assert updated["description"] == new_description
    assert updated["description"]["formula"] is None
    assert updated["description"]["common_mistakes"] == []
    assert updated["version"] == 2
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == updated


@pytest.mark.parametrize(
    "status",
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
def test_patch_node_status_is_rejected_with_422_and_row_unchanged(
    api_client: TestClient, status: Any
) -> None:
    """PATCH 不再接受 ``status``（合法枚举值/非法值/null 均 422），状态与版本不变、不落库。"""
    created = make_node(api_client)
    assert created["status"] == "draft"
    assert created["version"] == 1
    response = api_client.patch(f"/api/v1/knowledge-nodes/{created['id']}", json={"status": status})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    after = api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json()
    assert after == created
    assert after["status"] == "draft"
    assert after["version"] == 1


def test_patch_node_status_mixed_with_valid_fields_is_rejected_atomically(
    api_client: TestClient,
) -> None:
    """合法字段与 ``status`` 混传：整个请求 422，合法字段也不落库（状态/版本不变）。"""
    created = make_node(api_client, **_rich_node_payload())
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{created['id']}",
        json={"name": "不应写入的名称（测试数据）", "difficulty": 5, "status": "approved"},
    )
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created


@pytest.mark.parametrize(
    "status",
    ["draft", "pending_review", "approved", "approved_with_changes", "rejected", "archived"],
)
def test_list_nodes_status_filter_accepts_each_review_enum_value(
    api_client: TestClient, status: str
) -> None:
    """列表的 ``status`` 过滤仍接受全部 6 个审核枚举值（状态由测试夹具直接置库）。"""
    created = make_node(api_client)
    other = make_node(api_client, name="另一状态节点（测试数据）")
    _set_node_status(api_client, created["id"], status)
    # 另一节点置为不同的审核状态，确保过滤结果只命中目标节点
    _set_node_status(api_client, other["id"], "archived" if status != "archived" else "rejected")
    listed = _list_nodes(api_client, status=status)
    assert _ids(listed["items"]) == [created["id"]]
    assert listed["items"][0]["status"] == status
    assert other["id"] not in _ids(listed["items"])


def test_patch_node_subject_change_is_reflected_in_filters(api_client: TestClient) -> None:
    created = make_node(api_client, subject="math")
    updated = _patch_node_ok(api_client, created["id"], {"subject": "physics"})
    assert updated["subject"] == "physics"
    assert _list_nodes(api_client, subject="math")["items"] == []
    assert _ids(_list_nodes(api_client, subject="physics")["items"]) == [created["id"]]


# ---------------------------------------------------------------------------
# F. 节点 DELETE：204、404、有子节点 409、级联删边
# ---------------------------------------------------------------------------


def test_delete_node_returns_204_without_body_and_removes_record(api_client: TestClient) -> None:
    node = make_node(api_client, name="待删除节点（测试数据）")
    response = api_client.delete(f"/api/v1/knowledge-nodes/{node['id']}")
    assert response.status_code == 204, response.text
    assert response.content == b""
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").status_code == 404
    again = api_client.delete(f"/api/v1/knowledge-nodes/{node['id']}")
    error = _assert_error(again, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {}
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_delete_missing_or_hostile_node_id_returns_404(api_client: TestClient) -> None:
    for missing in ("kn_missing", "kn_' OR '1'='1", "中文不存在的id", "kn_" + "0" * 32):
        response = api_client.delete(_encoded_node_path(missing))
        error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
        assert error["details"] == {}
        assert missing not in response.text
    node = make_node(api_client, name="仍存在的节点（测试数据）")
    assert _ids(_list_nodes(api_client)["items"]) == [node["id"]]


def test_delete_node_with_children_returns_409_and_keeps_subtree(api_client: TestClient) -> None:
    root = make_node(api_client, name="删除保护根（测试数据）", node_type="theme")
    chapter = make_node(
        api_client, name="删除保护章（测试数据）", node_type="chapter", parent_id=root["id"]
    )
    section = make_node(
        api_client,
        name="删除保护节（测试数据）",
        node_type="knowledge_point",
        parent_id=chapter["id"],
    )

    for node in (root, chapter):
        response = api_client.delete(f"/api/v1/knowledge-nodes/{node['id']}")
        error = _assert_error(response, 409, "KNOWLEDGE_NODE_HAS_CHILDREN")
        assert error["details"] == {}
        assert node["id"] not in response.text
        assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node
    assert len(_list_nodes(api_client)["items"]) == 3

    assert api_client.delete(f"/api/v1/knowledge-nodes/{section['id']}").status_code == 204
    assert api_client.get(f"/api/v1/knowledge-nodes/{section['id']}").status_code == 404
    assert api_client.get(f"/api/v1/knowledge-nodes/{chapter['id']}").status_code == 200

    assert api_client.delete(f"/api/v1/knowledge-nodes/{chapter['id']}").status_code == 204
    assert api_client.get(f"/api/v1/knowledge-nodes/{chapter['id']}").status_code == 404
    assert api_client.get(f"/api/v1/knowledge-nodes/{root['id']}").status_code == 200

    assert api_client.delete(f"/api/v1/knowledge-nodes/{root['id']}").status_code == 204
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_delete_node_with_children_409_keeps_related_edges(api_client: TestClient) -> None:
    parent = make_node(api_client, name="带边父节点（测试数据）", node_type="chapter")
    child = make_node(api_client, name="带边子节点（测试数据）", parent_id=parent["id"])
    edge_down = make_edge(api_client, parent["id"], child["id"], "contains")
    edge_up = make_edge(api_client, child["id"], parent["id"], "method_related")

    response = api_client.delete(f"/api/v1/knowledge-nodes/{parent['id']}")
    error = _assert_error(response, 409, "KNOWLEDGE_NODE_HAS_CHILDREN")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-nodes/{parent['id']}").status_code == 200
    assert api_client.get(f"/api/v1/knowledge-nodes/{child['id']}").status_code == 200
    assert api_client.get(f"/api/v1/knowledge-edges/{edge_down['id']}").json() == edge_down
    assert api_client.get(f"/api/v1/knowledge-edges/{edge_up['id']}").json() == edge_up
    assert len(_list_edges(api_client)["items"]) == 2


def test_delete_node_cascades_edges_from_and_to(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="级联 A（测试数据）")
    node_b = make_node(api_client, name="级联 B（测试数据）")
    node_c = make_node(api_client, name="级联 C（测试数据）")
    edge_ab = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    edge_ca = make_edge(api_client, node_c["id"], node_a["id"], "prerequisite")
    edge_ac = make_edge(api_client, node_a["id"], node_c["id"], "successor")
    edge_bc = make_edge(api_client, node_b["id"], node_c["id"], "contains")

    deleted = api_client.delete(f"/api/v1/knowledge-nodes/{node_a['id']}")
    assert deleted.status_code == 204, deleted.text
    assert deleted.content == b""
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_a['id']}").status_code == 404
    for edge in (edge_ab, edge_ca, edge_ac):
        response = api_client.get(f"/api/v1/knowledge-edges/{edge['id']}")
        error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
        assert error["details"] == {}
        assert edge["id"] not in response.text
    remaining = _list_edges(api_client)
    assert _ids(remaining["items"]) == [edge_bc["id"]]
    assert api_client.get(f"/api/v1/knowledge-edges/{edge_bc['id']}").json() == edge_bc
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_b['id']}").json() == node_b
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_c['id']}").json() == node_c
    assert _list_edges(api_client, from_node_id=node_a["id"])["items"] == []
    assert _list_edges(api_client, to_node_id=node_a["id"])["items"] == []

    assert api_client.delete(f"/api/v1/knowledge-nodes/{node_b['id']}").status_code == 204
    assert api_client.get(f"/api/v1/knowledge-edges/{edge_bc['id']}").status_code == 404
    assert _list_edges(api_client)["items"] == []
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_c['id']}").json() == node_c


def test_delete_parent_after_clearing_child_parent_id_succeeds(api_client: TestClient) -> None:
    parent = make_node(api_client, name="清除后可删父节点（测试数据）", node_type="chapter")
    child = make_node(api_client, name="清除后子节点（测试数据）", parent_id=parent["id"])
    _patch_node_ok(api_client, child["id"], {"parent_id": None})
    response = api_client.delete(f"/api/v1/knowledge-nodes/{parent['id']}")
    assert response.status_code == 204, response.text
    assert api_client.get(f"/api/v1/knowledge-nodes/{parent['id']}").status_code == 404
    fetched = api_client.get(f"/api/v1/knowledge-nodes/{child['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["parent_id"] is None
    assert fetched.json()["version"] == 2


def test_delete_node_then_recreate_same_name_gets_new_id(api_client: TestClient) -> None:
    first = make_node(api_client, name="同名重建节点（测试数据）")
    assert api_client.delete(f"/api/v1/knowledge-nodes/{first['id']}").status_code == 204
    second = make_node(api_client, name="同名重建节点（测试数据）")
    assert second["id"] != first["id"]
    assert second["name"] == first["name"]
    assert _ids(_list_nodes(api_client)["items"]) == [second["id"]]


# ---------------------------------------------------------------------------
# G. 知识关系 CRUD：创建、唯一性、列表、PATCH、DELETE 与全部错误码
# ---------------------------------------------------------------------------


def _patch_edge_ok(client: TestClient, edge_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    """PATCH 关系并断言 200、契约通过，返回更新后的 JSON。"""
    response = client.patch(f"/api/v1/knowledge-edges/{edge_id}", json=patch)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    _assert_edge_schema(data)
    return data


def test_create_edge_minimal_returns_defaults(api_client: TestClient) -> None:
    node_from = make_node(api_client, name="边起点（测试数据）")
    node_to = make_node(api_client, name="边终点（测试数据）")
    before = datetime.now(UTC)
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": node_from["id"],
            "to_node_id": node_to["id"],
            "relation_type": "prerequisite",
        },
    )
    after = datetime.now(UTC)
    assert response.status_code == 201, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    _assert_edge_schema(payload)
    KnowledgeEdgeOut.model_validate(payload)

    assert EDGE_ID_RE.match(payload["id"])
    assert len(payload["id"]) == 35
    assert payload["from_node_id"] == node_from["id"]
    assert payload["to_node_id"] == node_to["id"]
    assert payload["relation_type"] == "prerequisite"
    assert payload["description"] is None
    assert payload["sources"] == []
    assert payload["version"] == 1
    created_at = _parse_utc_iso(payload["created_at"])
    updated_at = _parse_utc_iso(payload["updated_at"])
    assert created_at == updated_at
    assert before - timedelta(seconds=1) <= created_at <= after + timedelta(seconds=1)

    fetched = api_client.get(f"/api/v1/knowledge-edges/{payload['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == payload


def test_create_edge_all_fields_roundtrip(api_client: TestClient) -> None:
    node_from = make_node(api_client, name="全字段边起点（测试数据）")
    node_to = make_node(api_client, name="全字段边终点（测试数据）")
    payload: dict[str, Any] = {
        "from_node_id": node_from["id"],
        "to_node_id": node_to["id"],
        "relation_type": "easily_confused",
        "description": "两个知识点容易混淆（测试数据）",
        "sources": ["src_aaa", "src_bbb"],
    }
    response = api_client.post("/api/v1/knowledge-edges", json=payload)
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_edge_schema(created)
    KnowledgeEdgeOut.model_validate(created)
    for field, value in payload.items():
        assert created[field] == value, field
    assert created["version"] == 1
    assert created["created_at"] == created["updated_at"]
    assert api_client.get(f"/api/v1/knowledge-edges/{created['id']}").json() == created


@pytest.mark.parametrize(
    "relation_type",
    [
        "contains",
        "prerequisite",
        "successor",
        "easily_confused",
        "cross_chapter_same_origin",
        "method_related",
    ],
)
def test_create_edge_accepts_each_relation_type(api_client: TestClient, relation_type: str) -> None:
    node_from = make_node(api_client, name="关系类型起点（测试数据）")
    node_to = make_node(api_client, name="关系类型终点（测试数据）")
    edge = make_edge(api_client, node_from["id"], node_to["id"], relation_type)
    assert edge["relation_type"] == relation_type
    assert _ids(_list_edges(api_client, relation_type=relation_type)["items"]) == [edge["id"]]


def test_create_edge_self_loop_returns_422_self_loop_edge(api_client: TestClient) -> None:
    node = make_node(api_client, name="自环节点（测试数据）")
    for relation_type in ("prerequisite", "contains", "method_related"):
        response = api_client.post(
            "/api/v1/knowledge-edges",
            json={
                "from_node_id": node["id"],
                "to_node_id": node["id"],
                "relation_type": relation_type,
            },
        )
        error = _assert_error(response, 422, "SELF_LOOP_EDGE")
        assert error["details"] == {}
        assert node["id"] not in response.text
    assert _list_edges(api_client)["items"] == []
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_create_edge_self_loop_checked_before_node_existence(api_client: TestClient) -> None:
    missing = "kn_" + "0" * 32
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={"from_node_id": missing, "to_node_id": missing, "relation_type": "contains"},
    )
    error = _assert_error(response, 422, "SELF_LOOP_EDGE")
    assert error["details"] == {}
    assert missing not in response.text
    assert _list_edges(api_client)["items"] == []


def test_create_edge_missing_from_node_returns_404(api_client: TestClient) -> None:
    node_to = make_node(api_client, name="存在终点（测试数据）")
    missing = "kn_" + "0" * 32
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": missing,
            "to_node_id": node_to["id"],
            "relation_type": "prerequisite",
        },
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "from_node_id"}
    assert missing not in response.text
    assert _list_edges(api_client)["items"] == []
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_to['id']}").json() == node_to


def test_create_edge_missing_to_node_returns_404(api_client: TestClient) -> None:
    node_from = make_node(api_client, name="存在起点（测试数据）")
    missing = "kn_" + "0" * 32
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": node_from["id"],
            "to_node_id": missing,
            "relation_type": "prerequisite",
        },
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "to_node_id"}
    assert missing not in response.text
    assert _list_edges(api_client)["items"] == []
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_from['id']}").json() == node_from


def test_create_edge_both_nodes_missing_reports_from_field(api_client: TestClient) -> None:
    missing_from = "kn_" + "0" * 32
    missing_to = "kn_" + "1" * 32
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": missing_from,
            "to_node_id": missing_to,
            "relation_type": "prerequisite",
        },
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "from_node_id"}
    assert missing_from not in response.text
    assert missing_to not in response.text


def test_create_edge_hostile_node_ids_return_404_without_echo(api_client: TestClient) -> None:
    node = make_node(api_client, name="恶意端点对照节点（测试数据）")
    hostile = "kn_' OR '1'='1"
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={"from_node_id": hostile, "to_node_id": node["id"], "relation_type": "contains"},
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "from_node_id"}
    assert hostile not in response.text

    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={"from_node_id": node["id"], "to_node_id": hostile, "relation_type": "contains"},
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "to_node_id"}
    assert hostile not in response.text
    assert _list_edges(api_client)["items"] == []


def test_create_edge_duplicate_returns_409(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="重复边 A（测试数据）")
    node_b = make_node(api_client, name="重复边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": node_a["id"],
            "to_node_id": node_b["id"],
            "relation_type": "prerequisite",
        },
    )
    error = _assert_error(response, 409, "KNOWLEDGE_EDGE_EXISTS")
    assert error["details"] == {}
    assert edge["id"] not in response.text
    assert _ids(_list_edges(api_client)["items"]) == [edge["id"]]


def test_create_edge_same_pair_different_types_allowed(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="多类型边 A（测试数据）")
    node_b = make_node(api_client, name="多类型边 B（测试数据）")
    relation_types = [
        "contains",
        "prerequisite",
        "successor",
        "easily_confused",
        "cross_chapter_same_origin",
        "method_related",
    ]
    created = [
        make_edge(api_client, node_a["id"], node_b["id"], relation_type)
        for relation_type in relation_types
    ]
    assert sorted(edge["relation_type"] for edge in created) == sorted(relation_types)
    listed = _list_edges(api_client)
    assert _ids(listed["items"]) == sorted(edge["id"] for edge in created)
    assert len({edge["id"] for edge in created}) == 6


def test_create_edge_reverse_same_type_allowed(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="反向边 A（测试数据）")
    node_b = make_node(api_client, name="反向边 B（测试数据）")
    forward = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    backward = make_edge(api_client, node_b["id"], node_a["id"], "prerequisite")
    forward_successor = make_edge(api_client, node_a["id"], node_b["id"], "successor")
    backward_successor = make_edge(api_client, node_b["id"], node_a["id"], "successor")
    listed = _list_edges(api_client)
    assert _ids(listed["items"]) == sorted(
        [forward["id"], backward["id"], forward_successor["id"], backward_successor["id"]]
    )


def test_create_edge_same_type_different_pairs_allowed(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="多对边 A（测试数据）")
    node_b = make_node(api_client, name="多对边 B（测试数据）")
    node_c = make_node(api_client, name="多对边 C（测试数据）")
    edges = [
        make_edge(api_client, node_a["id"], node_b["id"], "prerequisite"),
        make_edge(api_client, node_a["id"], node_c["id"], "prerequisite"),
        make_edge(api_client, node_b["id"], node_c["id"], "prerequisite"),
    ]
    listed = _list_edges(api_client, relation_type="prerequisite")
    assert _ids(listed["items"]) == sorted(edge["id"] for edge in edges)


_INVALID_EDGE_CREATE_PAYLOADS: list[tuple[str, dict[str, Any]]] = [
    ("missing-from-node-id", {"to_node_id": "kn_to", "relation_type": "prerequisite"}),
    ("missing-to-node-id", {"from_node_id": "kn_from", "relation_type": "prerequisite"}),
    ("missing-relation-type", {"from_node_id": "kn_from", "to_node_id": "kn_to"}),
    ("from-empty", {"from_node_id": "", "to_node_id": "kn_to", "relation_type": "contains"}),
    ("to-empty", {"from_node_id": "kn_from", "to_node_id": "", "relation_type": "contains"}),
    ("from-not-string", {"from_node_id": 123, "to_node_id": "kn_to", "relation_type": "contains"}),
    ("to-null", {"from_node_id": "kn_from", "to_node_id": None, "relation_type": "contains"}),
    (
        "relation-type-invalid",
        {"from_node_id": "kn_from", "to_node_id": "kn_to", "relation_type": "depends_on"},
    ),
    (
        "relation-type-wrong-case",
        {"from_node_id": "kn_from", "to_node_id": "kn_to", "relation_type": "PREREQUISITE"},
    ),
    (
        "relation-type-empty",
        {"from_node_id": "kn_from", "to_node_id": "kn_to", "relation_type": ""},
    ),
    (
        "description-not-string",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "description": 123,
        },
    ),
    (
        "sources-empty-item",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "sources": [""],
        },
    ),
    (
        "sources-not-list",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "sources": "src_x",
        },
    ),
    (
        "sources-non-string-item",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "sources": [1],
        },
    ),
    (
        "sources-null",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "sources": None,
        },
    ),
    (
        "unknown-top-level-field",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "foo": "bar",
        },
    ),
    (
        "server-managed-id",
        {
            "id": "ke_" + "0" * 32,
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
        },
    ),
    (
        "server-managed-version",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "version": 1,
        },
    ),
    (
        "server-managed-created-at",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "created_at": "2026-12-28T00:00:00Z",
        },
    ),
    (
        "server-managed-updated-at",
        {
            "from_node_id": "kn_from",
            "to_node_id": "kn_to",
            "relation_type": "contains",
            "updated_at": "2026-12-28T00:00:00Z",
        },
    ),
]


@pytest.mark.parametrize(
    "payload",
    [pytest.param(payload, id=case) for case, payload in _INVALID_EDGE_CREATE_PAYLOADS],
)
def test_create_edge_rejects_invalid_payload_with_unified_422(
    api_client: TestClient, payload: dict[str, Any]
) -> None:
    response = api_client.post("/api/v1/knowledge-edges", json=payload)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert _list_edges(api_client) == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param([], id="list"),
        pytest.param("text", id="string"),
        pytest.param(123, id="int"),
        pytest.param(True, id="bool"),
    ],
)
def test_create_edge_rejects_non_object_body(api_client: TestClient, body: Any) -> None:
    response = api_client.post("/api/v1/knowledge-edges", json=body)
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert _list_edges(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_create_edge_rejects_empty_body(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/knowledge-edges")
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert _list_edges(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_create_edge_unique_integrity_error_fallback(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """业务预检查被绕过（模拟并发窗口）时，数据库 UNIQUE 约束兜底为 409。"""
    node_a = make_node(api_client, name="唯一兜底 A（测试数据）")
    node_b = make_node(api_client, name="唯一兜底 B（测试数据）")
    first = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    monkeypatch.setattr(knowledge_repo, "edge_exists", lambda *args, **kwargs: False)
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": node_a["id"],
            "to_node_id": node_b["id"],
            "relation_type": "prerequisite",
        },
    )
    error = _assert_error(response, 409, "KNOWLEDGE_EDGE_EXISTS")
    assert error["details"] == {}
    assert _ids(_list_edges(api_client)["items"]) == [first["id"]]


def test_create_edge_check_integrity_error_fallback(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """业务自环检查被绕过时，数据库 CHECK (from <> to) 兜底为 422 SELF_LOOP_EDGE。"""
    node = make_node(api_client, name="自环兜底节点（测试数据）")
    monkeypatch.setattr(knowledge_api, "_check_edge_create", lambda _conn, _data: None)
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={"from_node_id": node["id"], "to_node_id": node["id"], "relation_type": "contains"},
    )
    error = _assert_error(response, 422, "SELF_LOOP_EDGE")
    assert error["details"] == {}
    assert _list_edges(api_client)["items"] == []


def test_create_edge_foreign_key_integrity_error_fallback(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """业务端点检查被绕过（模拟并发删除）时，外键约束兜底为 404 KNOWLEDGE_NODE_NOT_FOUND。"""
    node = make_node(api_client, name="外键兜底起点（测试数据）")
    missing = "kn_" + "0" * 32
    monkeypatch.setattr(knowledge_api, "_check_edge_create", lambda _conn, _data: None)
    response = api_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": node["id"],
            "to_node_id": missing,
            "relation_type": "prerequisite",
        },
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {}
    assert missing not in response.text
    assert _list_edges(api_client)["items"] == []


def test_create_node_foreign_key_integrity_error_fallback(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """父节点存在性检查被绕过（模拟并发删除）时，外键约束兜底为 404。"""
    missing = "kn_" + "0" * 32
    monkeypatch.setattr(knowledge_api, "_check_node_create_parent", lambda _conn, _data: None)
    response = api_client.post("/api/v1/knowledge-nodes", json={**_BASE_NODE, "parent_id": missing})
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "parent_id"}
    assert missing not in response.text
    assert _list_nodes(api_client)["items"] == []


def test_patch_node_foreign_key_integrity_error_fallback(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PATCH 父节点检查被绕过时，外键约束兜底为 404 且版本不变。"""
    node = make_node(api_client, name="更新外键兜底节点（测试数据）")
    missing = "kn_" + "0" * 32
    monkeypatch.setattr(knowledge_api, "_check_node_update_parent", lambda _conn, _merged: None)
    response = api_client.patch(
        f"/api/v1/knowledge-nodes/{node['id']}",
        json={"name": "不应写入（测试数据）", "parent_id": missing},
    )
    error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert error["details"] == {"field": "parent_id"}
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_patch_edge_unique_integrity_error_fallback(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PATCH 关系的重复检查被绕过时，数据库 UNIQUE 约束兜底为 409 且数据不变。"""
    node_a = make_node(api_client, name="更新唯一兜底 A（测试数据）")
    node_b = make_node(api_client, name="更新唯一兜底 B（测试数据）")
    make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    target = make_edge(api_client, node_a["id"], node_b["id"], "successor")
    monkeypatch.setattr(knowledge_repo, "edge_exists", lambda *args, **kwargs: False)
    response = api_client.patch(
        f"/api/v1/knowledge-edges/{target['id']}",
        json={"description": "不应写入（测试数据）", "relation_type": "prerequisite"},
    )
    error = _assert_error(response, 409, "KNOWLEDGE_EDGE_EXISTS")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-edges/{target['id']}").json() == target


def test_get_edge_returns_created_record_and_404(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="读取边 A（测试数据）")
    node_b = make_node(api_client, name="读取边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "method_related")
    fetched = api_client.get(f"/api/v1/knowledge-edges/{edge['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == edge

    missing = "ke_" + "0" * 32
    response = api_client.get(f"/api/v1/knowledge-edges/{missing}")
    error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
    assert error["details"] == {}
    assert missing not in response.text


def test_list_edges_empty_returns_empty_items_and_null_cursor(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/knowledge-edges").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _list_edges(api_client, relation_type="prerequisite") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_edges_default_returns_all_sorted_by_id(api_client: TestClient) -> None:
    nodes = [make_node(api_client, name=f"默认边列表节点-{index}") for index in range(4)]
    edges = [
        make_edge(api_client, nodes[0]["id"], nodes[1]["id"], "contains"),
        make_edge(api_client, nodes[1]["id"], nodes[2]["id"], "prerequisite"),
        make_edge(api_client, nodes[2]["id"], nodes[3]["id"], "successor"),
        make_edge(api_client, nodes[3]["id"], nodes[0]["id"], "method_related"),
        make_edge(api_client, nodes[0]["id"], nodes[2]["id"], "easily_confused"),
    ]
    payload = _list_edges(api_client)
    assert _ids(payload["items"]) == sorted(edge["id"] for edge in edges)
    assert payload["next_cursor"] is None
    assert len(payload["items"]) == 5


def _seed_edges_catalog(client: TestClient) -> dict[str, Any]:
    """创建 4 个节点与 6 条不同 from/to/type 的边，返回节点、边与命名映射。"""
    node_a = make_node(client, name="边目录 A（测试数据）")
    node_b = make_node(client, name="边目录 B（测试数据）")
    node_c = make_node(client, name="边目录 C（测试数据）")
    node_d = make_node(client, name="边目录 D（测试数据）")
    edges = {
        "ab_prerequisite": make_edge(client, node_a["id"], node_b["id"], "prerequisite"),
        "ab_successor": make_edge(client, node_a["id"], node_b["id"], "successor"),
        "ac_prerequisite": make_edge(client, node_a["id"], node_c["id"], "prerequisite"),
        "bc_contains": make_edge(client, node_b["id"], node_c["id"], "contains"),
        "ca_prerequisite": make_edge(client, node_c["id"], node_a["id"], "prerequisite"),
        "da_method_related": make_edge(client, node_d["id"], node_a["id"], "method_related"),
    }
    return {
        "nodes": {"a": node_a, "b": node_b, "c": node_c, "d": node_d},
        "edges": edges,
    }


_EDGE_FILTER_CASES: list[tuple[str, dict[str, Any], tuple[str, ...]]] = [
    (
        "from-a",
        {"from_node_id": "a"},
        ("ab_prerequisite", "ab_successor", "ac_prerequisite"),
    ),
    ("from-b", {"from_node_id": "b"}, ("bc_contains",)),
    ("from-d", {"from_node_id": "d"}, ("da_method_related",)),
    ("from-missing-empty", {"from_node_id": "kn_missing"}, ()),
    ("to-a", {"to_node_id": "a"}, ("ca_prerequisite", "da_method_related")),
    ("to-b", {"to_node_id": "b"}, ("ab_prerequisite", "ab_successor")),
    ("to-c", {"to_node_id": "c"}, ("ac_prerequisite", "bc_contains")),
    ("to-missing-empty", {"to_node_id": "kn_missing"}, ()),
    (
        "type-prerequisite",
        {"relation_type": "prerequisite"},
        ("ab_prerequisite", "ac_prerequisite", "ca_prerequisite"),
    ),
    ("type-contains", {"relation_type": "contains"}, ("bc_contains",)),
    ("type-successor", {"relation_type": "successor"}, ("ab_successor",)),
    ("type-easily-confused-empty", {"relation_type": "easily_confused"}, ()),
    ("from-a+to-b", {"from_node_id": "a", "to_node_id": "b"}, ("ab_prerequisite", "ab_successor")),
    (
        "from-a+to-b+type",
        {"from_node_id": "a", "to_node_id": "b", "relation_type": "prerequisite"},
        ("ab_prerequisite",),
    ),
    (
        "from-a+type",
        {"from_node_id": "a", "relation_type": "prerequisite"},
        ("ab_prerequisite", "ac_prerequisite"),
    ),
    (
        "to-c+type",
        {"to_node_id": "c", "relation_type": "contains"},
        ("bc_contains",),
    ),
    (
        "from-b+to-c+wrong-type-empty",
        {"from_node_id": "b", "to_node_id": "c", "relation_type": "prerequisite"},
        (),
    ),
    (
        "all",
        {},
        (
            "ab_prerequisite",
            "ab_successor",
            "ac_prerequisite",
            "bc_contains",
            "ca_prerequisite",
            "da_method_related",
        ),
    ),
]


@pytest.mark.parametrize(
    ("params", "expected_keys"),
    [pytest.param(params, keys, id=case) for case, params, keys in _EDGE_FILTER_CASES],
)
def test_list_edges_filters_single_and_combined(
    api_client: TestClient, params: dict[str, Any], expected_keys: tuple[str, ...]
) -> None:
    catalog = _seed_edges_catalog(api_client)
    nodes = catalog["nodes"]
    edges = catalog["edges"]
    query: dict[str, Any] = {}
    for key, value in params.items():
        if key in ("from_node_id", "to_node_id") and value in nodes:
            query[key] = nodes[value]["id"]
        else:
            query[key] = value
    payload = _list_edges(api_client, **query)
    expected_ids = sorted(edges[key]["id"] for key in expected_keys)
    assert _ids(payload["items"]) == expected_ids
    assert payload["next_cursor"] is None


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"relation_type": "depends_on"}, id="relation-type-invalid"),
        pytest.param({"relation_type": "PREREQUISITE"}, id="relation-type-wrong-case"),
        pytest.param({"relation_type": ""}, id="relation-type-empty"),
        pytest.param({"limit": "0"}, id="limit-zero"),
        pytest.param({"limit": "201"}, id="limit-too-large"),
        pytest.param({"limit": "-1"}, id="limit-negative"),
        pytest.param({"limit": "abc"}, id="limit-not-int"),
        pytest.param({"limit": "1.5"}, id="limit-float"),
        pytest.param({"limit": ""}, id="limit-empty"),
    ],
)
def test_list_edges_rejects_invalid_query_params_with_422(
    api_client: TestClient, params: dict[str, Any]
) -> None:
    node_a = make_node(api_client, name="边查询非法参数 A（测试数据）")
    node_b = make_node(api_client, name="边查询非法参数 B（测试数据）")
    make_edge(api_client, node_a["id"], node_b["id"], "contains")
    response = api_client.get("/api/v1/knowledge-edges", params=params)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize("page_size", [1, 2, 4, 6, 10, 50])
def test_list_edges_pagination_walks_all_pages_without_gaps_or_duplicates(
    api_client: TestClient, page_size: int
) -> None:
    node_a = make_node(api_client, name="边分页 A（测试数据）")
    node_b = make_node(api_client, name="边分页 B（测试数据）")
    node_c = make_node(api_client, name="边分页 C（测试数据）")
    created = [
        make_edge(api_client, node_a["id"], node_b["id"], "prerequisite"),
        make_edge(api_client, node_a["id"], node_b["id"], "successor"),
        make_edge(api_client, node_a["id"], node_b["id"], "contains"),
        make_edge(api_client, node_a["id"], node_c["id"], "prerequisite"),
        make_edge(api_client, node_b["id"], node_a["id"], "prerequisite"),
        make_edge(api_client, node_b["id"], node_c["id"], "prerequisite"),
        make_edge(api_client, node_c["id"], node_a["id"], "contains"),
    ]
    expected_ids = sorted(edge["id"] for edge in created)
    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": page_size}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_edges(api_client, **params)
        pages += 1
        assert len(payload["items"]) <= page_size
        collected.extend(_ids(payload["items"]))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert cursor == payload["items"][-1]["id"]
        assert pages <= 10
    assert collected == expected_ids
    assert len(collected) == len(set(collected)) == 7
    assert pages == (7 + page_size - 1) // page_size


def test_list_edges_pagination_with_filters(api_client: TestClient) -> None:
    catalog = _seed_edges_catalog(api_client)
    edges = catalog["edges"]
    expected = sorted(
        edges[key]["id"] for key in ("ab_prerequisite", "ac_prerequisite", "ca_prerequisite")
    )
    collected: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"relation_type": "prerequisite", "limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_edges(api_client, **params)
        assert len(payload["items"]) == 1
        assert payload["items"][0]["relation_type"] == "prerequisite"
        collected.extend(_ids(payload["items"]))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert collected == expected


def test_list_edges_cursor_beyond_all_ids_returns_empty_page(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="边游标 A（测试数据）")
    node_b = make_node(api_client, name="边游标 B（测试数据）")
    make_edge(api_client, node_a["id"], node_b["id"], "contains")
    assert _list_edges(api_client, cursor="zzzz") == {"items": [], "next_cursor": None, "total": 1}
    assert _list_edges(api_client, cursor="ke_" + "f" * 32) == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }


def test_list_edges_cursor_with_sql_injection_is_treated_as_literal(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="边注入游标 A（测试数据）")
    node_b = make_node(api_client, name="边注入游标 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "contains")
    assert _list_edges(api_client, cursor="ke_zzz' OR '1'='1") == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }
    injected_prefix = _list_edges(api_client, cursor="' OR '1'='1")
    assert _ids(injected_prefix["items"]) == [edge["id"]]
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


def test_patch_edge_description_and_sources(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="更新边 A（测试数据）")
    node_b = make_node(api_client, name="更新边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    updated = _patch_edge_ok(
        api_client,
        edge["id"],
        {"description": "关系说明（测试数据）", "sources": ["src_a", "src_b"]},
    )
    assert updated["description"] == "关系说明（测试数据）"
    assert updated["sources"] == ["src_a", "src_b"]
    assert updated["version"] == 2
    assert updated["relation_type"] == "prerequisite"
    assert updated["from_node_id"] == node_a["id"]
    assert updated["to_node_id"] == node_b["id"]
    assert updated["created_at"] == edge["created_at"]
    assert _parse_utc_iso(updated["updated_at"]) >= _parse_utc_iso(edge["updated_at"])
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == updated


def test_patch_edge_description_explicit_null_clears(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="清空说明边 A（测试数据）")
    node_b = make_node(api_client, name="清空说明边 B（测试数据）")
    edge = make_edge(
        api_client,
        node_a["id"],
        node_b["id"],
        "contains",
        description="初始说明（测试数据）",
        sources=["src_a"],
    )
    assert edge["description"] == "初始说明（测试数据）"
    cleared = _patch_edge_ok(api_client, edge["id"], {"description": None})
    assert cleared["description"] is None
    assert cleared["sources"] == ["src_a"]
    assert cleared["relation_type"] == "contains"
    assert cleared["version"] == 2
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == cleared

    reset = _patch_edge_ok(api_client, edge["id"], {"description": "再次说明（测试数据）"})
    assert reset["description"] == "再次说明（测试数据）"
    assert reset["version"] == 3


def test_patch_edge_relation_type_changes_and_frees_old_combination(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="换类型边 A（测试数据）")
    node_b = make_node(api_client, name="换类型边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    updated = _patch_edge_ok(api_client, edge["id"], {"relation_type": "successor"})
    assert updated["relation_type"] == "successor"
    assert updated["version"] == 2
    assert updated["from_node_id"] == node_a["id"]
    assert updated["to_node_id"] == node_b["id"]
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == updated

    old_combination = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    assert old_combination["id"] != edge["id"]
    assert _ids(_list_edges(api_client)["items"]) == sorted([edge["id"], old_combination["id"]])


def test_patch_edge_relation_type_conflict_returns_409(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="冲突边 A（测试数据）")
    node_b = make_node(api_client, name="冲突边 B（测试数据）")
    first = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    second = make_edge(api_client, node_a["id"], node_b["id"], "successor")
    response = api_client.patch(
        f"/api/v1/knowledge-edges/{second['id']}", json={"relation_type": "prerequisite"}
    )
    error = _assert_error(response, 409, "KNOWLEDGE_EDGE_EXISTS")
    assert error["details"] == {}
    assert first["id"] not in response.text
    assert second["id"] not in response.text
    assert api_client.get(f"/api/v1/knowledge-edges/{second['id']}").json() == second
    assert api_client.get(f"/api/v1/knowledge-edges/{first['id']}").json() == first
    assert len(_list_edges(api_client)["items"]) == 2


def test_patch_edge_conflict_mixed_with_description_is_atomic(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="原子冲突边 A（测试数据）")
    node_b = make_node(api_client, name="原子冲突边 B（测试数据）")
    make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    second = make_edge(api_client, node_a["id"], node_b["id"], "successor")
    response = api_client.patch(
        f"/api/v1/knowledge-edges/{second['id']}",
        json={
            "description": "不应写入（测试数据）",
            "sources": ["src_x"],
            "relation_type": "prerequisite",
        },
    )
    _assert_error(response, 409, "KNOWLEDGE_EDGE_EXISTS")
    assert api_client.get(f"/api/v1/knowledge-edges/{second['id']}").json() == second


def test_patch_edge_relation_type_same_value_does_not_conflict_with_itself(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="同值边 A（测试数据）")
    node_b = make_node(api_client, name="同值边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    updated = _patch_edge_ok(api_client, edge["id"], {"relation_type": "prerequisite"})
    assert updated["relation_type"] == "prerequisite"
    assert updated["version"] == 2
    assert _ids(_list_edges(api_client)["items"]) == [edge["id"]]


def test_patch_edge_relation_type_to_type_existing_on_other_pair_allowed(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="跨对边 A（测试数据）")
    node_b = make_node(api_client, name="跨对边 B（测试数据）")
    node_c = make_node(api_client, name="跨对边 C（测试数据）")
    node_d = make_node(api_client, name="跨对边 D（测试数据）")
    make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    other = make_edge(api_client, node_c["id"], node_d["id"], "successor")

    to_prerequisite = _patch_edge_ok(api_client, other["id"], {"relation_type": "prerequisite"})
    assert to_prerequisite["relation_type"] == "prerequisite"
    assert to_prerequisite["version"] == 2
    back_to_successor = _patch_edge_ok(api_client, other["id"], {"relation_type": "successor"})
    assert back_to_successor["relation_type"] == "successor"
    assert back_to_successor["version"] == 3


@pytest.mark.parametrize(
    "patch",
    [
        pytest.param({"from_node_id": "kn_other"}, id="from-node-id"),
        pytest.param({"to_node_id": "kn_other"}, id="to-node-id"),
        pytest.param({"from_node_id": None}, id="from-node-id-null"),
        pytest.param({"to_node_id": None}, id="to-node-id-null"),
        pytest.param(
            {"from_node_id": "kn_other", "description": "合法说明（测试数据）"},
            id="valid-plus-from",
        ),
        pytest.param({"to_node_id": "kn_other", "sources": ["src_a"]}, id="valid-plus-to"),
    ],
)
def test_patch_edge_rejects_endpoint_changes(api_client: TestClient, patch: dict[str, Any]) -> None:
    node_a = make_node(api_client, name="端点不可改 A（测试数据）")
    node_b = make_node(api_client, name="端点不可改 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    response = api_client.patch(f"/api/v1/knowledge-edges/{edge['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


@pytest.mark.parametrize(
    "patch",
    [
        pytest.param({"id": "ke_" + "0" * 32}, id="id"),
        pytest.param({"version": 9}, id="version"),
        pytest.param({"created_at": "2026-12-28T00:00:00Z"}, id="created_at"),
        pytest.param({"updated_at": "2026-12-28T00:00:00Z"}, id="updated_at"),
        pytest.param({"unknown": 1}, id="unknown"),
        pytest.param(
            {"description": "合法说明（测试数据）", "version": 2}, id="valid-plus-version"
        ),
    ],
)
def test_patch_edge_rejects_immutable_and_unknown_fields(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    node_a = make_node(api_client, name="边不可改字段 A（测试数据）")
    node_b = make_node(api_client, name="边不可改字段 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    response = api_client.patch(f"/api/v1/knowledge-edges/{edge['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


@pytest.mark.parametrize(
    "patch",
    [
        pytest.param({"relation_type": None}, id="relation-type-null"),
        pytest.param({"sources": None}, id="sources-null"),
        pytest.param({"description": "合法说明（测试数据）", "relation_type": None}, id="mixed"),
    ],
)
def test_patch_edge_rejects_explicit_null_for_non_nullable(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    node_a = make_node(api_client, name="边空值 A（测试数据）")
    node_b = make_node(api_client, name="边空值 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    response = api_client.patch(f"/api/v1/knowledge-edges/{edge['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


_INVALID_EDGE_PATCHES: list[tuple[str, dict[str, Any]]] = [
    ("relation-type-invalid", {"relation_type": "depends_on"}),
    ("relation-type-wrong-case", {"relation_type": "PREREQUISITE"}),
    ("relation-type-empty", {"relation_type": ""}),
    ("sources-empty-item", {"sources": [""]}),
    ("sources-not-list", {"sources": "src_x"}),
    ("sources-non-string-item", {"sources": [1]}),
    ("description-not-string", {"description": 123}),
]


@pytest.mark.parametrize(
    "patch",
    [pytest.param(patch, id=case) for case, patch in _INVALID_EDGE_PATCHES],
)
def test_patch_edge_rejects_invalid_values_with_422(
    api_client: TestClient, patch: dict[str, Any]
) -> None:
    node_a = make_node(api_client, name="边非法值 A（测试数据）")
    node_b = make_node(api_client, name="边非法值 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    response = api_client.patch(f"/api/v1/knowledge-edges/{edge['id']}", json=patch)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


def test_patch_edge_empty_object_returns_400_empty_update(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="边空更新 A（测试数据）")
    node_b = make_node(api_client, name="边空更新 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    response = api_client.patch(f"/api/v1/knowledge-edges/{edge['id']}", json={})
    error = _assert_error(response, 400, "EMPTY_UPDATE")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


def test_patch_missing_edge_returns_404_before_route_level_checks(
    api_client: TestClient,
) -> None:
    missing = "ke_" + "0" * 32
    for patch in (
        {},
        {"description": "新说明（测试数据）"},
        {"description": None},
        {"sources": []},
    ):
        response = api_client.patch(f"/api/v1/knowledge-edges/{missing}", json=patch)
        error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
        assert error["details"] == {}
        assert missing not in response.text
    invalid_body = api_client.patch(
        f"/api/v1/knowledge-edges/{missing}", json={"relation_type": None}
    )
    _assert_error(invalid_body, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/knowledge-edges").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_patch_edge_version_and_updated_at_refresh(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="边版本 A（测试数据）")
    node_b = make_node(api_client, name="边版本 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    previous = edge
    patches: tuple[dict[str, Any], ...] = (
        {"description": "第一次更新（测试数据）"},
        {"sources": ["src_first"], "relation_type": "successor"},
        {"description": None},
    )
    for index, patch in enumerate(patches, start=1):
        time.sleep(0.02)
        current = _patch_edge_ok(api_client, edge["id"], patch)
        assert current["version"] == 1 + index
        assert _parse_utc_iso(current["updated_at"]) > _parse_utc_iso(previous["updated_at"])
        assert current["created_at"] == edge["created_at"]
        assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == current
        previous = current
    assert previous["version"] == 4
    assert previous["relation_type"] == "successor"
    assert previous["sources"] == ["src_first"]
    assert previous["description"] is None


def test_delete_edge_returns_204_without_body_and_removes_record(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="删除边 A（测试数据）")
    node_b = make_node(api_client, name="删除边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "contains")
    response = api_client.delete(f"/api/v1/knowledge-edges/{edge['id']}")
    assert response.status_code == 204, response.text
    assert response.content == b""
    response = api_client.get(f"/api/v1/knowledge-edges/{edge['id']}")
    error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
    assert error["details"] == {}
    again = api_client.delete(f"/api/v1/knowledge-edges/{edge['id']}")
    _assert_error(again, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
    assert _list_edges(api_client)["items"] == []
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_a['id']}").json() == node_a
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_b['id']}").json() == node_b


def test_delete_missing_or_hostile_edge_id_returns_404(api_client: TestClient) -> None:
    for missing in ("ke_missing", "ke_' OR '1'='1", "中文不存在的id", "ke_" + "0" * 32):
        response = api_client.delete(_encoded_edge_path(missing))
        error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
        assert error["details"] == {}
        assert missing not in response.text
    node_a = make_node(api_client, name="仍存在的边 A（测试数据）")
    node_b = make_node(api_client, name="仍存在的边 B（测试数据）")
    edge = make_edge(api_client, node_a["id"], node_b["id"], "contains")
    assert _ids(_list_edges(api_client)["items"]) == [edge["id"]]


def test_delete_edge_then_recreate_same_tuple_allowed(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="重建边 A（测试数据）")
    node_b = make_node(api_client, name="重建边 B（测试数据）")
    first = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    assert api_client.delete(f"/api/v1/knowledge-edges/{first['id']}").status_code == 204
    second = make_edge(api_client, node_a["id"], node_b["id"], "prerequisite")
    assert second["id"] != first["id"]
    assert second["version"] == 1
    assert _ids(_list_edges(api_client)["items"]) == [second["id"]]


def test_delete_edge_does_not_affect_other_edges(api_client: TestClient) -> None:
    node_a = make_node(api_client, name="边隔离 A（测试数据）")
    node_b = make_node(api_client, name="边隔离 B（测试数据）")
    node_c = make_node(api_client, name="边隔离 C（测试数据）")
    first = make_edge(api_client, node_a["id"], node_b["id"], "contains")
    second = make_edge(api_client, node_b["id"], node_c["id"], "prerequisite")
    third = make_edge(api_client, node_c["id"], node_a["id"], "method_related")
    assert api_client.delete(f"/api/v1/knowledge-edges/{second['id']}").status_code == 204
    remaining = _list_edges(api_client)
    assert _ids(remaining["items"]) == sorted([first["id"], third["id"]])
    assert api_client.get(f"/api/v1/knowledge-edges/{first['id']}").json() == first
    assert api_client.get(f"/api/v1/knowledge-edges/{third['id']}").json() == third
    assert api_client.get(f"/api/v1/knowledge-edges/{second['id']}").status_code == 404


# ---------------------------------------------------------------------------
# H. 教学路径样例（物理）：必修三 skip、选必二 pending、选必一 normal 且前置不挂必修三
# ---------------------------------------------------------------------------


def _seed_physics_teaching_path_sample(client: TestClient) -> dict[str, Any]:
    """构造一阶段物理教学路径样例并返回节点与前置边映射。

    关系方向按契约：``prerequisite`` 的 from 是 to 的前置（from 先学、to 后学），
    因此“选必一的前置”是 from=必修一力学/必修二力学/初中光学 → to=选必一；
    “选必二需先补修必修三”是 from=必修三 → to=选必二。
    """
    root = make_node(
        client,
        name="物理·选择性必修第一册",
        subject="physics",
        stage="senior",
        module="选择性必修",
        volume="人教版选择性必修第一册",
        node_type="chapter",
        teaching_path="normal",
    )
    req3 = make_node(
        client,
        name="必修第三册（学校跳过）",
        subject="physics",
        stage="senior",
        module="必修",
        volume="人教版必修第三册",
        node_type="chapter",
        teaching_path="skip",
        teaching_path_note="学校教学跳过",
    )
    req1_mechanics = make_node(
        client,
        name="必修第一册·牛顿运动定律",
        subject="physics",
        stage="senior",
        module="必修",
        volume="人教版必修第一册",
        node_type="knowledge_point",
        teaching_path="normal",
    )
    req2_mechanics = make_node(
        client,
        name="必修第二册·机械能守恒定律",
        subject="physics",
        stage="senior",
        module="必修",
        volume="人教版必修第二册",
        node_type="knowledge_point",
        teaching_path="normal",
    )
    junior_optics = make_node(
        client,
        name="初中物理·光的折射基础",
        subject="physics",
        stage="junior",
        node_type="knowledge_point",
        teaching_path="normal",
    )
    sel1 = make_node(
        client,
        name="选择性必修第一册·动量守恒定律",
        subject="physics",
        stage="senior",
        module="选择性必修",
        volume="人教版选择性必修第一册",
        node_type="knowledge_point",
        parent_id=root["id"],
        teaching_path="normal",
    )
    sel2 = make_node(
        client,
        name="选择性必修第二册·电磁感应（需补修必修三）",
        subject="physics",
        stage="senior",
        module="选择性必修",
        volume="人教版选择性必修第二册",
        node_type="knowledge_point",
        teaching_path="pending",
        teaching_path_note="需先补修必修三",
    )
    edges = {
        "req1_to_sel1": make_edge(client, req1_mechanics["id"], sel1["id"], "prerequisite"),
        "req2_to_sel1": make_edge(client, req2_mechanics["id"], sel1["id"], "prerequisite"),
        "junior_optics_to_sel1": make_edge(client, junior_optics["id"], sel1["id"], "prerequisite"),
        "req3_to_sel2": make_edge(client, req3["id"], sel2["id"], "prerequisite"),
    }
    return {
        "root": root,
        "req3": req3,
        "req1_mechanics": req1_mechanics,
        "req2_mechanics": req2_mechanics,
        "junior_optics": junior_optics,
        "sel1": sel1,
        "sel2": sel2,
        "edges": edges,
    }


def test_physics_sample_teaching_path_marks_and_filters(api_client: TestClient) -> None:
    sample = _seed_physics_teaching_path_sample(api_client)
    root, req3, sel1, sel2 = sample["root"], sample["req3"], sample["sel1"], sample["sel2"]
    req1_mechanics = sample["req1_mechanics"]
    req2_mechanics = sample["req2_mechanics"]
    junior_optics = sample["junior_optics"]

    assert root["teaching_path"] == "normal"
    assert root["teaching_path_note"] is None
    assert req3["teaching_path"] == "skip"
    assert req3["teaching_path_note"] == "学校教学跳过"
    assert sel2["teaching_path"] == "pending"
    assert sel2["teaching_path_note"] == "需先补修必修三"
    assert sel1["teaching_path"] == "normal"
    assert sel1["teaching_path_note"] is None
    assert sel1["parent_id"] == root["id"]

    skipped = _list_nodes(api_client, subject="physics", teaching_path="skip")
    assert _ids(skipped["items"]) == [req3["id"]]
    assert skipped["next_cursor"] is None

    pending = _list_nodes(api_client, subject="physics", teaching_path="pending")
    assert _ids(pending["items"]) == [sel2["id"]]
    assert pending["next_cursor"] is None

    normal = _list_nodes(api_client, subject="physics", teaching_path="normal")
    assert _ids(normal["items"]) == sorted(
        [root["id"], req1_mechanics["id"], req2_mechanics["id"], junior_optics["id"], sel1["id"]]
    )
    assert req3["id"] not in _ids(normal["items"])
    assert sel2["id"] not in _ids(normal["items"])

    all_physics = _list_nodes(api_client, subject="physics")
    assert _ids(all_physics["items"]) == sorted(
        [
            root["id"],
            req3["id"],
            req1_mechanics["id"],
            req2_mechanics["id"],
            junior_optics["id"],
            sel1["id"],
            sel2["id"],
        ]
    )
    assert api_client.get(f"/api/v1/knowledge-nodes/{req3['id']}").json() == req3


def test_physics_sample_sel1_prerequisites_exclude_skipped_req3(
    api_client: TestClient,
) -> None:
    sample = _seed_physics_teaching_path_sample(api_client)
    req3 = sample["req3"]
    sel1 = sample["sel1"]
    req1_mechanics = sample["req1_mechanics"]
    req2_mechanics = sample["req2_mechanics"]
    junior_optics = sample["junior_optics"]
    edges = sample["edges"]

    prerequisites = _list_edges(api_client, to_node_id=sel1["id"], relation_type="prerequisite")
    assert _ids(prerequisites["items"]) == sorted(
        [
            edges["req1_to_sel1"]["id"],
            edges["req2_to_sel1"]["id"],
            edges["junior_optics_to_sel1"]["id"],
        ]
    )
    assert prerequisites["next_cursor"] is None
    for edge in prerequisites["items"]:
        assert edge["to_node_id"] == sel1["id"]
        assert edge["relation_type"] == "prerequisite"
    from_ids = {edge["from_node_id"] for edge in prerequisites["items"]}
    assert from_ids == {
        req1_mechanics["id"],
        req2_mechanics["id"],
        junior_optics["id"],
    }
    assert req3["id"] not in from_ids
    assert sel1["id"] not in from_ids

    # 选必一不是任何节点的前置，也没有任何指向选必一的前置来自必修三。
    assert _list_edges(api_client, from_node_id=sel1["id"])["items"] == []
    assert (
        _list_edges(
            api_client, from_node_id=req3["id"], to_node_id=sel1["id"], relation_type="prerequisite"
        )["items"]
        == []
    )
    req3_edges = _list_edges(api_client, from_node_id=req3["id"])
    assert _ids(req3_edges["items"]) == [edges["req3_to_sel2"]["id"]]
    assert req3_edges["items"][0]["to_node_id"] == sample["sel2"]["id"]


def test_physics_sample_sel2_requires_req3_prerequisite(api_client: TestClient) -> None:
    sample = _seed_physics_teaching_path_sample(api_client)
    req3 = sample["req3"]
    sel2 = sample["sel2"]
    prerequisites = _list_edges(api_client, to_node_id=sel2["id"], relation_type="prerequisite")
    assert _ids(prerequisites["items"]) == [sample["edges"]["req3_to_sel2"]["id"]]
    assert prerequisites["items"][0]["from_node_id"] == req3["id"]
    assert prerequisites["items"][0]["to_node_id"] == sel2["id"]
    assert sel2["teaching_path"] == "pending"
    assert sel2["teaching_path_note"] == "需先补修必修三"


def test_physics_sample_all_prerequisite_edges_direction_and_membership(
    api_client: TestClient,
) -> None:
    sample = _seed_physics_teaching_path_sample(api_client)
    req3 = sample["req3"]
    sel1 = sample["sel1"]
    sel2 = sample["sel2"]
    all_prerequisites = _list_edges(api_client, relation_type="prerequisite")
    assert len(all_prerequisites["items"]) == 4
    assert {edge["from_node_id"] for edge in all_prerequisites["items"]} == {
        sample["req1_mechanics"]["id"],
        sample["req2_mechanics"]["id"],
        sample["junior_optics"]["id"],
        req3["id"],
    }
    assert {edge["to_node_id"] for edge in all_prerequisites["items"]} == {
        sel1["id"],
        sel2["id"],
    }
    # 没有任何前置边以必修三为终点（必修三不是别人等待补修的后继），也没有选必一指向必修三的边。
    assert (
        _list_edges(api_client, to_node_id=req3["id"], relation_type="prerequisite")["items"] == []
    )
    assert _list_edges(api_client, from_node_id=sel1["id"], to_node_id=req3["id"])["items"] == []
    assert _list_edges(api_client, to_node_id=req3["id"])["items"] == []
    # 所有节点仍然存在且数量正确（边不影响节点）。
    assert len(_list_nodes(api_client, subject="physics")["items"]) == 7


def test_physics_sample_teaching_path_is_marker_only_not_hardcoded_rule(
    api_client: TestClient,
) -> None:
    """教学路径只是可配置标记：改标记不会自动删边，skip 节点也能作为前置参与关系。"""
    sample = _seed_physics_teaching_path_sample(api_client)
    sel1 = sample["sel1"]
    req3 = sample["req3"]
    before_edges = _list_edges(api_client, to_node_id=sel1["id"], relation_type="prerequisite")
    assert len(before_edges["items"]) == 3

    changed = _patch_node_ok(
        api_client,
        sel1["id"],
        {"teaching_path": "skip", "teaching_path_note": "临时调整（测试数据）"},
    )
    assert changed["teaching_path"] == "skip"
    assert changed["version"] == 2
    after_edges = _list_edges(api_client, to_node_id=sel1["id"], relation_type="prerequisite")
    assert after_edges == before_edges
    assert _ids(_list_nodes(api_client, teaching_path="skip")["items"]) == sorted(
        [req3["id"], sel1["id"]]
    )
    restored = _patch_node_ok(api_client, sel1["id"], {"teaching_path": "normal"})
    assert restored["teaching_path"] == "normal"
    assert restored["version"] == 3
    assert _list_edges(api_client, to_node_id=sel1["id"], relation_type="prerequisite") == (
        before_edges
    )
    # 必修三（skip）作为选必二前置的边在标记变更前后始终存在。
    sel2_prerequisites = _list_edges(
        api_client, to_node_id=sample["sel2"]["id"], relation_type="prerequisite"
    )
    assert _ids(sel2_prerequisites["items"]) == [sample["edges"]["req3_to_sel2"]["id"]]


# ---------------------------------------------------------------------------
# I. 与 sources 共存、回归、SQL 注入、特殊/超长 ID、错误格式与持久化
# ---------------------------------------------------------------------------


def test_node_and_edge_can_reference_existing_source_id(api_client: TestClient) -> None:
    source_response = api_client.post(
        "/api/v1/sources",
        json={
            "level": "A",
            "source_type": "textbook",
            "name": "人教版高中物理教材（测试数据）",
            "entered_by": "acc_tester",
        },
    )
    assert source_response.status_code == 201, source_response.text
    source = source_response.json()
    node = make_node(
        api_client,
        name="引用出处签的节点（测试数据）",
        sources=[source["id"], "src_not_created_but_allowed"],
    )
    assert node["sources"] == [source["id"], "src_not_created_but_allowed"]
    other = make_node(api_client, name="出处签引用终点（测试数据）")
    edge = make_edge(
        api_client,
        node["id"],
        other["id"],
        "method_related",
        sources=[source["id"]],
    )
    assert edge["sources"] == [source["id"]]

    fetched_source = api_client.get(f"/api/v1/sources/{source['id']}")
    assert fetched_source.status_code == 200
    assert fetched_source.json() == source
    sources_list = api_client.get("/api/v1/sources")
    assert sources_list.status_code == 200
    assert [item["id"] for item in sources_list.json()["items"]] == [source["id"]]
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge

    assert api_client.delete(f"/api/v1/knowledge-edges/{edge['id']}").status_code == 204
    assert api_client.delete(f"/api/v1/knowledge-nodes/{node['id']}").status_code == 204
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").status_code == 404
    assert api_client.get(f"/api/v1/sources/{source['id']}").json() == source
    assert api_client.get(f"/api/v1/knowledge-nodes/{other['id']}").status_code == 200


def test_sources_field_does_not_require_existence(api_client: TestClient) -> None:
    node = make_node(api_client, name="引用不存在出处的节点（测试数据）", sources=["src_missing"])
    assert node["sources"] == ["src_missing"]
    other = make_node(api_client, name="引用不存在出处的终点（测试数据）")
    edge = make_edge(
        api_client, node["id"], other["id"], "contains", sources=["src_missing", "src_other"]
    )
    assert edge["sources"] == ["src_missing", "src_other"]
    assert api_client.get("/api/v1/sources").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert api_client.get("/api/v1/sources/src_missing").status_code == 404
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node


def test_health_and_capabilities_unchanged_with_knowledge_router(
    api_client: TestClient,
) -> None:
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


def test_health_and_capabilities_never_create_database_with_knowledge_router(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    db_path = tmp_path / "meta-only-knowledge.db"
    _use_temp_db(monkeypatch, db_path)
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/capabilities").status_code == 200
        assert not db_path.exists()
        listed = client.get("/api/v1/knowledge-nodes")
        assert listed.status_code == 200
        assert listed.json() == {"items": [], "next_cursor": None, "total": 0}
    assert db_path.exists()


def test_openapi_lists_knowledge_routes(api_client: TestClient) -> None:
    response = api_client.get("/openapi.json")
    assert response.status_code == 200
    openapi = response.json()
    paths = openapi["paths"]
    assert {"get", "post"} <= set(paths["/api/v1/knowledge-nodes"])
    assert {"get", "patch", "delete"} <= set(paths["/api/v1/knowledge-nodes/{node_id}"])
    assert {"get", "post"} <= set(paths["/api/v1/knowledge-edges"])
    assert {"get", "patch", "delete"} <= set(paths["/api/v1/knowledge-edges/{edge_id}"])

    node_list_params = {
        param["name"]: param for param in paths["/api/v1/knowledge-nodes"]["get"]["parameters"]
    }
    assert set(node_list_params) == {
        "subject",
        "stage",
        "node_type",
        "teaching_path",
        "status",
        "parent_id",
        "root_only",
        "limit",
        "cursor",
    }
    limit_schema = node_list_params["limit"]["schema"]
    assert limit_schema["default"] == 50
    assert limit_schema["minimum"] == 1
    assert limit_schema["maximum"] == 200
    assert node_list_params["root_only"]["schema"]["default"] is False
    teaching_path_schema = node_list_params["teaching_path"]["schema"]
    assert {"$ref": "#/components/schemas/TeachingPath"} in teaching_path_schema["anyOf"]
    schemas = openapi["components"]["schemas"]
    assert set(schemas["TeachingPath"]["enum"]) == {"normal", "skip", "pending"}
    assert set(schemas["RelationType"]["enum"]) == {
        "contains",
        "prerequisite",
        "successor",
        "easily_confused",
        "cross_chapter_same_origin",
        "method_related",
    }

    edge_list_params = {
        param["name"]: param for param in paths["/api/v1/knowledge-edges"]["get"]["parameters"]
    }
    assert set(edge_list_params) == {
        "from_node_id",
        "to_node_id",
        "relation_type",
        "limit",
        "cursor",
    }
    edge_limit_schema = edge_list_params["limit"]["schema"]
    assert edge_limit_schema["default"] == 50
    assert edge_limit_schema["minimum"] == 1
    assert edge_limit_schema["maximum"] == 200


def test_sql_injection_strings_in_node_fields_are_stored_verbatim(
    api_client: TestClient,
) -> None:
    payload: dict[str, Any] = {
        "name": "x'); DROP TABLE knowledge_nodes; -- 中文注入样本",
        "aliases": ["'; DELETE FROM knowledge_nodes; --", "1 OR 1=1"],
        "subject": "physics",
        "stage": "senior",
        "module": "'; UPDATE knowledge_nodes SET status='approved'; --",
        "volume": "1' UNION SELECT * FROM knowledge_nodes --",
        "node_type": "knowledge_point",
        "curriculum_basis": ["'); DROP TABLE knowledge_edges; --"],
        "literacy_tags": ['" OR ""="'],
        "teaching_path_note": "'); DELETE FROM knowledge_edges; --",
        "sources": ["src_' OR '1'='1"],
        "description": {
            "concept": "x'); DROP TABLE knowledge_nodes; --",
            "formula": "1' OR '1'='1",
            "applicable_conditions": "'; SELECT * FROM sqlite_master; --",
            "common_mistakes": ["'); DROP TABLE knowledge_nodes; --"],
            "note": '" OR ""="',
        },
    }
    response = api_client.post("/api/v1/knowledge-nodes", json=payload)
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_node_schema(created)
    for field, value in payload.items():
        assert created[field] == value, field
    assert created["status"] == "draft"
    assert api_client.get(f"/api/v1/knowledge-nodes/{created['id']}").json() == created
    assert _ids(_list_nodes(api_client)["items"]) == [created["id"]]

    patched = _patch_node_ok(
        api_client,
        created["id"],
        {
            "name": "更新'); DROP TABLE knowledge_nodes; --",
            "teaching_path_note": "'; DELETE FROM knowledge_edges; --",
        },
    )
    assert patched["name"] == "更新'); DROP TABLE knowledge_nodes; --"
    assert patched["version"] == 2

    other = make_node(api_client, name="表仍可写（测试数据）")
    assert sorted(_ids(_list_nodes(api_client)["items"])) == sorted([created["id"], other["id"]])
    assert api_client.delete(f"/api/v1/knowledge-nodes/{created['id']}").status_code == 204
    remaining = _list_nodes(api_client)
    assert _ids(remaining["items"]) == [other["id"]]
    assert api_client.get(f"/api/v1/knowledge-nodes/{other['id']}").json() == other
    assert api_client.get("/api/v1/knowledge-edges").status_code == 200


def test_sql_injection_in_node_patch_and_queries_stays_inert(api_client: TestClient) -> None:
    node = make_node(api_client, name="注入查询节点（测试数据）")
    patched = _patch_node_ok(
        api_client,
        node["id"],
        {"name": "更新'); DROP TABLE knowledge_nodes; --", "difficulty": 2},
    )
    assert patched["name"] == "更新'); DROP TABLE knowledge_nodes; --"
    assert patched["difficulty"] == 2

    assert _list_nodes(api_client, parent_id="kn_' OR '1'='1")["items"] == []
    assert _list_nodes(api_client, parent_id="' OR '1'='1")["items"] == []
    literal_cursor = _list_nodes(api_client, cursor="' OR '1'='1")
    assert _ids(literal_cursor["items"]) == [node["id"]]
    assert _list_nodes(api_client, cursor="kn_zzz' OR '1'='1") == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }
    hostile_delete = api_client.delete(_encoded_node_path("kn_'; DROP TABLE knowledge_nodes; --"))
    _assert_error(hostile_delete, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == patched
    assert api_client.get("/api/v1/knowledge-nodes").status_code == 200


def test_sql_injection_strings_in_edge_fields_are_stored_verbatim(
    api_client: TestClient,
) -> None:
    node_a = make_node(api_client, name="边注入起点（测试数据）")
    node_b = make_node(api_client, name="边注入终点（测试数据）")
    description = "x'); DROP TABLE knowledge_edges; -- 中文注入样本"
    sources = ["src_'; DELETE FROM knowledge_edges; --", "src_1 OR 1=1"]
    edge = make_edge(
        api_client,
        node_a["id"],
        node_b["id"],
        "prerequisite",
        description=description,
        sources=sources,
    )
    assert edge["description"] == description
    assert edge["sources"] == sources
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge
    assert _ids(_list_edges(api_client)["items"]) == [edge["id"]]

    patched_description = "更新'); DELETE FROM knowledge_edges; --"
    patched = _patch_edge_ok(
        api_client,
        edge["id"],
        {
            "description": patched_description,
            "sources": ["src_'; UPDATE knowledge_edges SET version=99; --"],
        },
    )
    assert patched["description"] == patched_description
    assert patched["sources"] == ["src_'; UPDATE knowledge_edges SET version=99; --"]
    assert patched["version"] == 2
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == patched
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_a['id']}").json() == node_a
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_b['id']}").json() == node_b
    assert _list_edges(api_client, from_node_id="ke_' OR '1'='1")["items"] == []
    assert _ids(_list_edges(api_client, from_node_id=node_a["id"])["items"]) == [edge["id"]]


@pytest.mark.parametrize(
    "bad_id",
    SPECIAL_NODE_IDS,
    ids=[f"special-node-id-{index}" for index in range(len(SPECIAL_NODE_IDS))],
)
def test_hostile_node_id_is_404_for_every_node_route(api_client: TestClient, bad_id: str) -> None:
    path = _encoded_node_path(bad_id)
    for response in (
        api_client.get(path),
        api_client.patch(path, json={"name": "改名（测试数据）"}),
        api_client.delete(path),
    ):
        error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
        assert error["details"] == {}
        assert bad_id not in response.text

    invalid_body = api_client.patch(path, json={"name": None})
    _assert_error(invalid_body, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/knowledge-nodes").status_code == 200
    assert api_client.get("/api/v1/knowledge-nodes").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


@pytest.mark.parametrize(
    "bad_id",
    SPECIAL_EDGE_IDS,
    ids=[f"special-edge-id-{index}" for index in range(len(SPECIAL_EDGE_IDS))],
)
def test_hostile_edge_id_is_404_for_every_edge_route(api_client: TestClient, bad_id: str) -> None:
    path = _encoded_edge_path(bad_id)
    for response in (
        api_client.get(path),
        api_client.patch(path, json={"description": "改名（测试数据）"}),
        api_client.delete(path),
    ):
        error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
        assert error["details"] == {}
        assert bad_id not in response.text

    invalid_body = api_client.patch(path, json={"relation_type": None})
    _assert_error(invalid_body, 422, "VALIDATION_ERROR")
    assert api_client.get("/api/v1/knowledge-edges").status_code == 200
    assert api_client.get("/api/v1/knowledge-edges").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_oversized_node_id_returns_404_not_500(api_client: TestClient) -> None:
    oversized = "kn_" + "b" * 10000
    path = _encoded_node_path(oversized)
    for response in (
        api_client.get(path),
        api_client.patch(path, json={"name": "改名（测试数据）"}),
        api_client.delete(path),
    ):
        error = _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
        assert error["details"] == {}
        assert oversized not in response.text


def test_oversized_edge_id_returns_404_not_500(api_client: TestClient) -> None:
    oversized = "ke_" + "b" * 10000
    path = _encoded_edge_path(oversized)
    for response in (
        api_client.get(path),
        api_client.patch(path, json={"description": "改名（测试数据）"}),
        api_client.delete(path),
    ):
        error = _assert_error(response, 404, "KNOWLEDGE_EDGE_NOT_FOUND")
        assert error["details"] == {}
        assert oversized not in response.text


def test_error_responses_use_unified_format_without_internal_leaks(
    api_client: TestClient,
) -> None:
    missing_node = "kn_" + "0" * 32
    missing_edge = "ke_" + "0" * 32
    parent = make_node(api_client, name="错误格式父节点（测试数据）", node_type="chapter")
    child = make_node(api_client, name="错误格式子节点（测试数据）", parent_id=parent["id"])
    edge = make_edge(api_client, parent["id"], child["id"], "contains")

    scenarios: list[tuple[httpx.Response, int, str]] = [
        (
            api_client.get(f"/api/v1/knowledge-nodes/{missing_node}"),
            404,
            "KNOWLEDGE_NODE_NOT_FOUND",
        ),
        (
            api_client.patch(f"/api/v1/knowledge-nodes/{missing_node}", json={"name": "x"}),
            404,
            "KNOWLEDGE_NODE_NOT_FOUND",
        ),
        (
            api_client.delete(f"/api/v1/knowledge-nodes/{missing_node}"),
            404,
            "KNOWLEDGE_NODE_NOT_FOUND",
        ),
        (
            api_client.get(f"/api/v1/knowledge-edges/{missing_edge}"),
            404,
            "KNOWLEDGE_EDGE_NOT_FOUND",
        ),
        (
            api_client.patch(f"/api/v1/knowledge-edges/{missing_edge}", json={"description": "x"}),
            404,
            "KNOWLEDGE_EDGE_NOT_FOUND",
        ),
        (
            api_client.delete(f"/api/v1/knowledge-edges/{missing_edge}"),
            404,
            "KNOWLEDGE_EDGE_NOT_FOUND",
        ),
        (
            api_client.post("/api/v1/knowledge-nodes", json={"name": ""}),
            422,
            "VALIDATION_ERROR",
        ),
        (
            api_client.post(
                "/api/v1/knowledge-edges",
                json={"from_node_id": "", "to_node_id": "", "relation_type": "contains"},
            ),
            422,
            "VALIDATION_ERROR",
        ),
        (
            api_client.get(
                "/api/v1/knowledge-nodes",
                params={"root_only": "true", "parent_id": missing_node},
            ),
            422,
            "INVALID_FILTER",
        ),
        (
            api_client.patch(
                f"/api/v1/knowledge-nodes/{parent['id']}", json={"parent_id": parent["id"]}
            ),
            422,
            "SELF_PARENT",
        ),
        (
            api_client.patch(
                f"/api/v1/knowledge-nodes/{parent['id']}", json={"parent_id": child["id"]}
            ),
            422,
            "PARENT_CYCLE",
        ),
        (
            api_client.post(
                "/api/v1/knowledge-edges",
                json={
                    "from_node_id": parent["id"],
                    "to_node_id": parent["id"],
                    "relation_type": "contains",
                },
            ),
            422,
            "SELF_LOOP_EDGE",
        ),
        (
            api_client.post(
                "/api/v1/knowledge-edges",
                json={
                    "from_node_id": parent["id"],
                    "to_node_id": child["id"],
                    "relation_type": "contains",
                },
            ),
            409,
            "KNOWLEDGE_EDGE_EXISTS",
        ),
        (
            api_client.delete(f"/api/v1/knowledge-nodes/{parent['id']}"),
            409,
            "KNOWLEDGE_NODE_HAS_CHILDREN",
        ),
        (
            api_client.patch(f"/api/v1/knowledge-nodes/{child['id']}", json={}),
            400,
            "EMPTY_UPDATE",
        ),
        (
            api_client.patch(f"/api/v1/knowledge-edges/{edge['id']}", json={}),
            400,
            "EMPTY_UPDATE",
        ),
    ]
    expected_details_by_code: dict[str, dict[str, Any]] = {
        "INVALID_FILTER": {"field": "root_only"},
        "SELF_PARENT": {"field": "parent_id"},
        "PARENT_CYCLE": {"field": "parent_id"},
    }
    for response, status_code, code in scenarios:
        error = _assert_error(response, status_code, code)
        assert error["details"] == expected_details_by_code.get(code, {})
        assert missing_node not in response.text
        assert missing_edge not in response.text
        assert "password" not in response.text.lower()


def test_wrong_methods_return_405_unified(api_client: TestClient) -> None:
    node = make_node(api_client, name="方法检查节点（测试数据）")
    other = make_node(api_client, name="方法检查终点（测试数据）")
    edge = make_edge(api_client, node["id"], other["id"], "contains")
    for response in (
        api_client.put("/api/v1/knowledge-nodes"),
        api_client.delete("/api/v1/knowledge-nodes"),
        api_client.post(f"/api/v1/knowledge-nodes/{node['id']}", json={}),
        api_client.put(f"/api/v1/knowledge-nodes/{node['id']}", json={}),
        api_client.put("/api/v1/knowledge-edges"),
        api_client.delete("/api/v1/knowledge-edges"),
        api_client.post(f"/api/v1/knowledge-edges/{edge['id']}", json={}),
        api_client.put(f"/api/v1/knowledge-edges/{edge['id']}", json={}),
    ):
        _assert_error(response, 405, "METHOD_NOT_ALLOWED")
    assert api_client.get(f"/api/v1/knowledge-nodes/{node['id']}").json() == node
    assert api_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge


def test_unknown_knowledge_subpath_returns_404_not_found(api_client: TestClient) -> None:
    for path in (
        "/api/v1/knowledge-nodes/kn_x/extra",
        "/api/v1/knowledge-edges/ke_x/extra",
        "/api/v1/knowledge-nodes-extra",
        "/api/v1/knowledge-edges-extra",
    ):
        response = api_client.get(path)
        error = _assert_error(response, 404, "NOT_FOUND")
        assert error["details"] == {}


def test_knowledge_data_persists_across_app_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    db_path = tmp_path / "persist-knowledge-test.db"
    _use_temp_db(monkeypatch, db_path)
    with TestClient(create_app()) as first_client:
        parent = make_node(first_client, name="跨实例父节点（测试数据）", node_type="chapter")
        child = make_node(
            first_client,
            name="跨实例子节点（测试数据）",
            node_type="knowledge_point",
            parent_id=parent["id"],
            teaching_path="skip",
            teaching_path_note="学校教学跳过（测试数据）",
        )
        edge = make_edge(
            first_client,
            parent["id"],
            child["id"],
            "contains",
            description="跨实例关系说明（测试数据）",
            sources=["src_persist"],
        )
    assert db_path.exists()
    assert db_path.stat().st_size > 0

    with TestClient(create_app()) as second_client:
        assert second_client.get(f"/api/v1/knowledge-nodes/{parent['id']}").json() == parent
        assert second_client.get(f"/api/v1/knowledge-nodes/{child['id']}").json() == child
        assert second_client.get(f"/api/v1/knowledge-edges/{edge['id']}").json() == edge
        assert _ids(_list_nodes(second_client, parent_id=parent["id"])["items"]) == [child["id"]]
        assert _ids(_list_edges(second_client, to_node_id=child["id"])["items"]) == [edge["id"]]
        updated = _patch_node_ok(second_client, child["id"], {"difficulty": 5})
        assert updated["version"] == 2

    with TestClient(create_app()) as third_client:
        assert third_client.get(f"/api/v1/knowledge-nodes/{child['id']}").json() == updated
        assert _ids(_list_nodes(third_client)["items"]) == sorted([parent["id"], child["id"]])
        assert _ids(_list_edges(third_client)["items"]) == [edge["id"]]
        assert third_client.delete(f"/api/v1/knowledge-nodes/{child['id']}").status_code == 204
        assert third_client.get(f"/api/v1/knowledge-edges/{edge['id']}").status_code == 404


def test_boolean_fields_are_json_booleans_and_stored_as_zero_one(
    api_client: TestClient, tmp_path: Path
) -> None:
    response = api_client.post(
        "/api/v1/knowledge-nodes",
        json={**_BASE_NODE, "key_point": True, "difficult_point": True},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["key_point"] is True
    assert payload["difficult_point"] is True
    assert isinstance(payload["key_point"], bool)
    assert isinstance(payload["difficult_point"], bool)

    conn = connect(tmp_path / "knowledge-test.db")
    try:
        row = conn.execute(
            "SELECT key_point, difficult_point FROM knowledge_nodes WHERE id = ?",
            (payload["id"],),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert (row["key_point"], row["difficult_point"]) == (1, 1)

    updated = _patch_node_ok(api_client, payload["id"], {"key_point": False})
    assert updated["key_point"] is False
    assert updated["difficult_point"] is True
    assert isinstance(updated["key_point"], bool)
    assert api_client.get(f"/api/v1/knowledge-nodes/{payload['id']}").json() == updated
