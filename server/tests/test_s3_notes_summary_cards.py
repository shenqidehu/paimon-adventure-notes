"""S3-01-A 知识总结卡正文接口（只读：单节点 / 聚合列表 / 批量查询）离线测试。

全部数据库与文件目录落在 pytest 的 ``tmp_path``（``Q3_DB_PATH``/``Q1_FILES_DIR`` 指向
临时目录）；不读写真实 ``server/data``、``corpus/``，不访问网络。节点通过公开的
``POST /api/v1/knowledge-nodes`` 创建（自建测试数据）。

覆盖：
- 单节点 ``GET /api/v1/knowledge-nodes/{node_id}/summary-card``：description 五字段
  （concept/formula/applicable_conditions/common_mistakes/note）、只读元信息
  （name/node_type/subject/stage/status/version/sources/updated_at）、默认 description、
  404 统一错误、节点更新后反映新内容与新版本；
- 聚合 ``GET /api/v1/knowledge-summary-cards``：全量、subject/node_type/parent_id/
  root_only 过滤、id 升序、游标分页、非法过滤 422、越界 limit 422；
- 批量 ``POST /api/v1/knowledge-summary-cards/query``：保留请求顺序、去重、missing_ids、
  空数组/超 200/空串/未知字段 422；
- 路由不冲突：``GET /knowledge-nodes/summary-cards`` 仍被既有动态路由匹配（404
  ``KNOWLEDGE_NODE_NOT_FOUND``），批量接口走独立静态前缀；既有 ``GET /knowledge-nodes``
  与 ``GET /knowledge-nodes/{id}`` 行为不变；
- 只读性：总结卡路由不接受写方法（405），批量查询不改节点 version/updated_at；
- 安全：错误响应统一格式、不含堆栈/SQL/数据库路径等内部细节；响应不含密码/令牌字段；
- OpenAPI：三个新路径与参数存在，响应模型字段与契约一致。
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect

API = "/api/v1"
_DB_FILE = "s3-summary-cards-test.db"
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
_CARD_FIELDS = {
    "node_id",
    "name",
    "node_type",
    "subject",
    "stage",
    "status",
    "version",
    "description",
    "sources",
    "updated_at",
}
_DESCRIPTION_FIELDS = {"concept", "formula", "applicable_conditions", "common_mistakes", "note"}
_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    _DB_FILE,
    "SELECT ",
    "INSERT ",
    "UPDATE ",
    "DELETE FROM",
    'File "',
    "sqlite_master",
    "PRAGMA",
    "password",
    "token",
)


# ---------------------------------------------------------------------------
# 夹具与辅助函数
# ---------------------------------------------------------------------------


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> dict[str, Path]:
    """把 Q1_DB_PATH/Q1_FILES_DIR 指向 tmp_path，返回路径。"""
    db_path = tmp_path / _DB_FILE
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    return {"db_path": db_path, "files_dir": files_dir}


@pytest.fixture()
def client(env: dict[str, Path]) -> Iterator[TestClient]:
    """用 tmp_path 独立数据库新建应用实例的 TestClient。"""
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


def _node_payload(name: str = "示例：匀变速直线运动的速度公式", **overrides: Any) -> dict[str, Any]:
    """自建节点创建请求体（五字段 description 全给）。"""
    payload: dict[str, Any] = {
        "name": name,
        "subject": "physics",
        "stage": "senior",
        "node_type": "knowledge_point",
        "description": {
            "concept": "加速度恒定的直线运动叫匀变速直线运动，速度与时间成一次函数关系。",
            "formula": "v = v_0 + a t",
            "applicable_conditions": "加速度恒定；直线运动",
            "common_mistakes": ["把加速度方向与速度方向混为一谈", "漏写单位"],
            "note": "自建示例，仅用于总结卡接口测试。",
        },
    }
    payload.update(overrides)
    return payload


def _create_node(client: TestClient, name: str = "示例节点", **overrides: Any) -> dict[str, Any]:
    """经公开创建接口新建节点并返回响应 JSON（断言 201）。"""
    response = client.post(f"{API}/knowledge-nodes", json=_node_payload(name, **overrides))
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def _get_json(client: TestClient, path: str, **params: Any) -> dict[str, Any]:
    response = client.get(path, params=params or None)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    return payload


def _assert_error(
    response: httpx.Response,
    status_code: int,
    code: str,
    details: dict[str, Any] | None = None,
) -> None:
    """断言统一错误格式、状态码、错误码、ASCII 短句与 details，且不泄露内部细节。"""
    assert response.status_code == status_code, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert error["message"].isascii()
    assert error["details"] == ({} if details is None else details)
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _parse_utc_iso(value: Any) -> datetime:
    assert isinstance(value, str) and _UTC_ISO_RE.match(value), value
    return datetime.fromisoformat(value)


def _assert_card(item: dict[str, Any]) -> None:
    """校验一张总结卡的字段集合与类型（只读投影，不含 owner/密码等字段）。"""
    assert set(item) == _CARD_FIELDS
    assert isinstance(item["node_id"], str) and item["node_id"]
    assert isinstance(item["name"], str) and item["name"]
    assert item["node_type"] in {
        "theme",
        "chapter",
        "knowledge_point",
        "method",
        "experiment",
        "question_type_anchor",
    }
    assert item["subject"] in {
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
    }
    assert item["stage"] in {"junior", "senior", "other"}
    assert item["status"] in {
        "draft",
        "pending_review",
        "approved",
        "approved_with_changes",
        "rejected",
        "archived",
    }
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    assert isinstance(item["description"], dict)
    assert set(item["description"]) == _DESCRIPTION_FIELDS
    assert isinstance(item["description"]["concept"], str)
    assert item["description"]["formula"] is None or isinstance(item["description"]["formula"], str)
    assert item["description"]["applicable_conditions"] is None or isinstance(
        item["description"]["applicable_conditions"], str
    )
    assert isinstance(item["description"]["common_mistakes"], list)
    assert all(isinstance(entry, str) for entry in item["description"]["common_mistakes"])
    assert item["description"]["note"] is None or isinstance(item["description"]["note"], str)
    assert isinstance(item["sources"], list)
    assert all(isinstance(entry, str) for entry in item["sources"])
    _parse_utc_iso(item["updated_at"])


# ---------------------------------------------------------------------------
# A. 单节点总结卡
# ---------------------------------------------------------------------------


def test_summary_card_single_node_returns_description_fields(client: TestClient) -> None:
    """单节点总结卡返回 description 五字段原文与只读元信息。"""
    created = _create_node(client, sources=["src_demo_self"], difficulty=3)
    response = client.get(f"{API}/knowledge-nodes/{created['id']}/summary-card")
    assert response.status_code == 200, response.text
    card = response.json()
    _assert_card(card)
    assert card["node_id"] == created["id"]
    assert card["name"] == created["name"]
    assert card["node_type"] == "knowledge_point"
    assert card["subject"] == "physics"
    assert card["stage"] == "senior"
    assert card["status"] == "draft"
    assert card["version"] == 1
    assert card["description"] == {
        "concept": "加速度恒定的直线运动叫匀变速直线运动，速度与时间成一次函数关系。",
        "formula": "v = v_0 + a t",
        "applicable_conditions": "加速度恒定；直线运动",
        "common_mistakes": ["把加速度方向与速度方向混为一谈", "漏写单位"],
        "note": "自建示例，仅用于总结卡接口测试。",
    }
    assert card["sources"] == ["src_demo_self"]
    assert card["updated_at"] == created["updated_at"]
    # 总结卡是只读投影：不返回完整节点的内部/无关字段。
    assert "owner_id" not in card
    assert "content_hash" not in card


def test_summary_card_single_node_default_description(client: TestClient) -> None:
    """省略 description 创建节点时，总结卡返回完整的默认五字段对象。"""
    response = client.post(
        f"{API}/knowledge-nodes",
        json={"name": "示例：默认描述节点", "subject": "math", "node_type": "chapter"},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    card = _get_json(client, f"{API}/knowledge-nodes/{created['id']}/summary-card")
    _assert_card(card)
    assert card["description"] == {
        "concept": "",
        "formula": None,
        "applicable_conditions": None,
        "common_mistakes": [],
        "note": None,
    }
    assert card["sources"] == []
    assert card["subject"] == "math"
    assert card["node_type"] == "chapter"


def test_summary_card_single_node_not_found_unified_error(client: TestClient) -> None:
    """不存在的节点返回 404 KNOWLEDGE_NODE_NOT_FOUND（统一错误格式、无内部泄露）。"""
    response = client.get(f"{API}/knowledge-nodes/kn_missing_node/summary-card")
    _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")


def test_summary_card_reflects_node_update_and_version(client: TestClient) -> None:
    """PATCH 节点 description 后，总结卡返回新正文、新版本号与刷新后的 updated_at。"""
    created = _create_node(client)
    new_description = {
        "concept": "更新后的概念：动量守恒。",
        "formula": "p_1 + p_2 = p_1' + p_2'",
        "applicable_conditions": "系统不受外力或合外力为零",
        "common_mistakes": ["忽略矢量方向"],
        "note": None,
    }
    patch_response = client.patch(
        f"{API}/knowledge-nodes/{created['id']}", json={"description": new_description}
    )
    assert patch_response.status_code == 200, patch_response.text
    patched = patch_response.json()
    assert patched["version"] == 2

    card = _get_json(client, f"{API}/knowledge-nodes/{created['id']}/summary-card")
    assert card["description"] == new_description
    assert card["version"] == 2
    assert card["updated_at"] == patched["updated_at"]

    # 既有单节点读接口仍返回完整节点（未被总结卡路由影响）。
    full = _get_json(client, f"{API}/knowledge-nodes/{created['id']}")
    assert full["id"] == created["id"]
    assert full["version"] == 2
    assert full["description"] == new_description
    assert set(full) >= {"aliases", "parent_id", "teaching_path", "status", "created_at"}


# ---------------------------------------------------------------------------
# B. 聚合列表
# ---------------------------------------------------------------------------


def test_summary_card_list_aggregates_and_filters(client: TestClient) -> None:
    """聚合列表返回全部节点总结卡，并支持 subject/node_type/parent_id/root_only 过滤。"""
    parent = _create_node(client, "示例：机械振动（章）", node_type="chapter", subject="physics")
    child = _create_node(
        client,
        "示例：简谐运动",
        node_type="knowledge_point",
        subject="physics",
        parent_id=parent["id"],
    )
    math_node = _create_node(client, "示例：平面向量", node_type="knowledge_point", subject="math")

    all_cards = _get_json(client, f"{API}/knowledge-summary-cards")
    assert set(all_cards) == {"items", "next_cursor", "total"}
    assert all_cards["next_cursor"] is None
    items = all_cards["items"]
    assert [item["node_id"] for item in items] == sorted(item["node_id"] for item in items)
    assert {item["node_id"] for item in items} == {parent["id"], child["id"], math_node["id"]}
    for item in items:
        _assert_card(item)

    physics = _get_json(client, f"{API}/knowledge-summary-cards", subject="physics")
    assert {item["node_id"] for item in physics["items"]} == {parent["id"], child["id"]}

    chapters = _get_json(client, f"{API}/knowledge-summary-cards", node_type="chapter")
    assert {item["node_id"] for item in chapters["items"]} == {parent["id"]}

    children = _get_json(client, f"{API}/knowledge-summary-cards", parent_id=parent["id"])
    assert [item["node_id"] for item in children["items"]] == [child["id"]]

    roots = _get_json(client, f"{API}/knowledge-summary-cards", root_only="true")
    assert {item["node_id"] for item in roots["items"]} == {parent["id"], math_node["id"]}

    # 过滤条件组合取交集；无匹配返回空列表。
    none_match = _get_json(
        client, f"{API}/knowledge-summary-cards", subject="math", node_type="chapter"
    )
    assert none_match == {"items": [], "next_cursor": None, "total": 0}


def test_summary_card_list_matches_single_card_projection(client: TestClient) -> None:
    """聚合列表中的每一项与单节点总结卡内容一致。"""
    created = _create_node(client)
    single = _get_json(client, f"{API}/knowledge-nodes/{created['id']}/summary-card")
    listed = _get_json(client, f"{API}/knowledge-summary-cards")
    assert listed["items"] == [single]


def test_summary_card_list_pagination_and_invalid_filters(client: TestClient) -> None:
    """游标分页覆盖全部节点且无重复；root_only+parent_id 与越界 limit 返回 422。"""
    ids = {_create_node(client, f"示例节点 {index}")["id"] for index in range(5)}

    first = _get_json(client, f"{API}/knowledge-summary-cards", limit=2)
    assert len(first["items"]) == 2
    assert first["next_cursor"] == first["items"][-1]["node_id"]
    second = _get_json(
        client, f"{API}/knowledge-summary-cards", limit=2, cursor=first["next_cursor"]
    )
    assert len(second["items"]) == 2
    assert second["next_cursor"] == second["items"][-1]["node_id"]
    third = _get_json(
        client, f"{API}/knowledge-summary-cards", limit=2, cursor=second["next_cursor"]
    )
    assert len(third["items"]) == 1
    assert third["next_cursor"] is None

    collected = [item["node_id"] for page in (first, second, third) for item in page["items"]]
    assert len(collected) == len(set(collected)) == 5
    assert collected == sorted(collected)
    assert set(collected) == ids

    bad_filter = client.get(
        f"{API}/knowledge-summary-cards", params={"root_only": "true", "parent_id": "kn_x"}
    )
    _assert_error(bad_filter, 422, "INVALID_FILTER", {"field": "root_only"})

    for params in ({"limit": 0}, {"limit": 201}, {"limit": "abc"}, {"subject": "not-a-subject"}):
        response = client.get(f"{API}/knowledge-summary-cards", params=params)
        _assert_error(response, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# C. 批量查询
# ---------------------------------------------------------------------------


def test_summary_card_batch_query_preserves_order_and_reports_missing(
    client: TestClient,
) -> None:
    """批量查询按请求顺序（去重）返回，缺失 ID 放入 missing_ids，且不改节点状态。"""
    first = _create_node(client, "示例节点 A")
    second = _create_node(client, "示例节点 B")
    before = _get_json(client, f"{API}/knowledge-nodes/{first['id']}")

    response = client.post(
        f"{API}/knowledge-summary-cards/query",
        json={"node_ids": [second["id"], "kn_missing", first["id"], second["id"]]},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"items", "missing_ids"}
    assert [item["node_id"] for item in payload["items"]] == [second["id"], first["id"]]
    assert payload["missing_ids"] == ["kn_missing"]
    for item in payload["items"]:
        _assert_card(item)

    after = _get_json(client, f"{API}/knowledge-nodes/{first['id']}")
    assert after == before

    only_missing = client.post(
        f"{API}/knowledge-summary-cards/query", json={"node_ids": ["kn_missing"]}
    )
    assert only_missing.status_code == 200, only_missing.text
    assert only_missing.json() == {"items": [], "missing_ids": ["kn_missing"]}


def test_summary_card_batch_query_validation(client: TestClient) -> None:
    """批量查询请求体校验：空数组、超 200、空串、未知字段、非数组均 422。"""
    invalid_bodies: list[dict[str, Any]] = [
        {"node_ids": []},
        {"node_ids": ["kn_ok"] * 201},
        {"node_ids": [""]},
        {"node_ids": ["kn_ok"], "unexpected": 1},
        {"node_ids": "kn_ok"},
        {"node_ids": None},
    ]
    for body in invalid_bodies:
        response = client.post(f"{API}/knowledge-summary-cards/query", json=body)
        _assert_error(response, 422, "VALIDATION_ERROR")

    missing_body = client.post(f"{API}/knowledge-summary-cards/query")
    _assert_error(missing_body, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# D. 路由顺序与只读性
# ---------------------------------------------------------------------------


def test_summary_card_routes_do_not_shadow_existing_dynamic_route(client: TestClient) -> None:
    """既有动态路由 /knowledge-nodes/{node_id} 行为不变；批量接口走独立静态前缀。"""
    created = _create_node(client)
    # /knowledge-nodes/summary-cards 仍被既有的 {node_id} 动态路由匹配（不是我们的批量接口）。
    shadowed = client.get(f"{API}/knowledge-nodes/summary-cards")
    _assert_error(shadowed, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    # 我们的批量/聚合接口使用不冲突的独立路径，正常工作。
    aggregated = client.get(f"{API}/knowledge-summary-cards")
    assert aggregated.status_code == 200, aggregated.text
    assert [item["node_id"] for item in aggregated.json()["items"]] == [created["id"]]
    batch = client.post(f"{API}/knowledge-summary-cards/query", json={"node_ids": [created["id"]]})
    assert batch.status_code == 200, batch.text
    assert [item["node_id"] for item in batch.json()["items"]] == [created["id"]]
    # 既有列表接口仍正常。
    listed = _get_json(client, f"{API}/knowledge-nodes")
    assert [item["id"] for item in listed["items"]] == [created["id"]]


def test_summary_card_routes_are_read_only(client: TestClient) -> None:
    """总结卡路由不接受写方法；批量查询不修改节点 version/updated_at。"""
    created = _create_node(client)
    single_path = f"{API}/knowledge-nodes/{created['id']}/summary-card"
    for method in ("post", "put", "patch", "delete"):
        response = client.request(method.upper(), single_path)
        _assert_error(response, 405, "METHOD_NOT_ALLOWED")
    for method, path in (
        ("post", f"{API}/knowledge-summary-cards"),
        ("get", f"{API}/knowledge-summary-cards/query"),
    ):
        response = client.request(method.upper(), path)
        _assert_error(response, 405, "METHOD_NOT_ALLOWED")

    client.post(f"{API}/knowledge-summary-cards/query", json={"node_ids": [created["id"]]})
    after = _get_json(client, f"{API}/knowledge-nodes/{created['id']}")
    assert after["version"] == 1
    assert after["updated_at"] == created["updated_at"]


# ---------------------------------------------------------------------------
# E. 安全与 OpenAPI
# ---------------------------------------------------------------------------


def test_summary_card_errors_do_not_leak_internal_details(client: TestClient) -> None:
    """404/422/405 错误响应均为统一格式，不含堆栈、SQL、数据库路径或凭据字段。"""
    for response in (
        client.get(f"{API}/knowledge-nodes/kn_missing/summary-card"),
        client.get(f"{API}/knowledge-summary-cards", params={"limit": 999}),
        client.post(f"{API}/knowledge-summary-cards/query", json={"node_ids": []}),
        client.delete(f"{API}/knowledge-nodes/kn_missing/summary-card"),
    ):
        assert response.status_code in {404, 405, 422}
        payload = response.json()
        assert set(payload) == {"error"}
        assert set(payload["error"]) == {"code", "message", "details"}
        for marker in _INTERNAL_LEAK_MARKERS:
            assert marker not in response.text

    # 正常响应同样不含密码/令牌/内部字段。
    created = _create_node(client)
    for path in (
        f"{API}/knowledge-nodes/{created['id']}/summary-card",
        f"{API}/knowledge-summary-cards",
    ):
        text = client.get(path).text
        for marker in ("password", "token", _DB_FILE, "Traceback", "sqlite3"):
            assert marker not in text


def test_openapi_lists_summary_card_routes(client: TestClient) -> None:
    """OpenAPI 含三个总结卡路径与参数；响应模型字段与只读投影一致。"""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]

    single = paths[f"{API}/knowledge-nodes/{{node_id}}/summary-card"]
    assert set(single) == {"get"}
    aggregated = paths[f"{API}/knowledge-summary-cards"]
    assert set(aggregated) == {"get"}
    params = {param["name"] for param in aggregated["get"]["parameters"]}
    assert params == {
        "subject",
        "stage",
        "node_type",
        "status",
        "parent_id",
        "root_only",
        "limit",
        "cursor",
    }
    batch = paths[f"{API}/knowledge-summary-cards/query"]
    assert set(batch) == {"post"}

    schemas = response.json()["components"]["schemas"]
    card_props = set(schemas["KnowledgeSummaryCardOut"]["properties"])
    assert card_props == _CARD_FIELDS
    assert set(schemas["KnowledgeSummaryCardOut"]["required"]) == _CARD_FIELDS
    assert set(schemas["KnowledgeSummaryCardBatchOut"]["properties"]) == {"items", "missing_ids"}


def test_summary_card_db_has_no_writes_from_reads(env: dict[str, Path], client: TestClient) -> None:
    """读接口不写库：调用前后 notes/节点相关表行数与节点 version 不变。"""
    created = _create_node(client)
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        before = conn.execute("SELECT COUNT(*) AS c FROM knowledge_nodes").fetchone()["c"]
        client.get(f"{API}/knowledge-nodes/{created['id']}/summary-card")
        client.get(f"{API}/knowledge-summary-cards")
        client.post(f"{API}/knowledge-summary-cards/query", json={"node_ids": [created["id"]]})
        after = conn.execute("SELECT COUNT(*) AS c FROM knowledge_nodes").fetchone()["c"]
        row = conn.execute(
            "SELECT version FROM knowledge_nodes WHERE id = ?", (created["id"],)
        ).fetchone()
    finally:
        conn.close()
    assert before == after == 1
    assert int(row["version"]) == 1
