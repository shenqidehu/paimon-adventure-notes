"""S3-D 功能闭环（回响四阶 / 练习会话 / 批阅台 / 选题单 / 新题型落库）HTTP 离线测试。

全部数据库与文件目录落在 pytest 的 ``tmp_path``（``Q1_DB_PATH``/``Q1_FILES_DIR``）；不读写
真实 ``server/data``、``corpus/``，不访问网络，不写真实密钥。账号经真实
``/auth/register`` 与 ``/auth/login`` 创建（首个 admin、其后 member）；题目/节点/题型卡经
公开或既有写接口自建（测试用种子数据），再按需用 SQL 置为 ``approved``。

应用实例用 ``create_app()`` 新建（``s3_d`` router 已由 ``main.create_app`` 挂载）。覆盖：
认证与账号隔离（401/403/404）、回响幂等/流转/
回落/汇总、练习抽题/答题/自动判分/交卷/错题写回响、批阅 pending 定夺/finalize/无 rubric
降级/写回幂等、选题单 CRUD/条目顺序/组卷分组与总分估计、新题型草稿创建/可编辑状态门禁/
引用校验/审计、运行时 OpenAPI 暴露路由与统一 422。
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect

API = "/api/v1"
AUTH = f"{API}/auth"
_DB_FILE = "s3-d-test.db"
#: 测试夹具自建口令（非真实凭据；仅用于本地 tmp_path 测试账号）。
_PASSWORD = "S3-d-test-passw0rd"
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
_ECHO_ID_RE = re.compile(r"^ei_[0-9a-f]{32}$")
_PRACTICE_ID_RE = re.compile(r"^ps_[0-9a-f]{32}$")
_ANSWER_ID_RE = re.compile(r"^pa_[0-9a-f]{32}$")
_GRADING_ID_RE = re.compile(r"^gs_[0-9a-f]{32}$")
_SHEET_ID_RE = re.compile(r"^ss_[0-9a-f]{32}$")
_NQT_ID_RE = re.compile(r"^nqt_[0-9a-f]{32}$")
_ECHO_FIELDS = {
    "id",
    "question_id",
    "source",
    "stage",
    "status",
    "reason",
    "created_at",
    "updated_at",
}
_LEAK_MARKERS: tuple[str, ...] = (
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
    "password_hash",
    "token_hash",
    "scrypt$",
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
    """用 tmp_path 独立数据库新建应用实例的 TestClient（s3_d 由 main.create_app 挂载）。"""
    from app.main import create_app

    application = create_app()
    with TestClient(application) as test_client:
        yield test_client


def _db(env: dict[str, Path]) -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用迁移（幂等；供测试直查/直改）。"""
    conn = connect(env["db_path"])
    apply_migrations(conn)
    return conn


def _fetchall(env: dict[str, Path], sql: str, params: tuple[object, ...] = ()) -> list[sqlite3.Row]:
    """执行 SELECT 并返回全部行（连接用后即关）。"""
    conn = _db(env)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _execute(env: dict[str, Path], sql: str, params: tuple[object, ...] = ()) -> None:
    """执行单条写 SQL（自动提交连接）。"""
    conn = _db(env)
    try:
        conn.execute(sql, params)
    finally:
        conn.close()


def _assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    """断言统一错误响应：状态码、错误码、details 为对象，且不泄露内部细节。"""
    assert response.status_code == status, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"error"}, payload
    error = payload["error"]
    assert set(error) == {"code", "message", "details"}, error
    assert error["code"] == code, error
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)
    text = response.text
    for marker in _LEAK_MARKERS:
        assert marker not in text, f"响应泄露内部标记 {marker!r}: {text}"
    return error


def _utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串并返回解析结果。"""
    assert isinstance(value, str), value
    assert _UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _account(client: TestClient, username: str) -> dict[str, Any]:
    """注册并登录一个测试账号，返回 id/role/token/headers。"""
    response = client.post(f"{AUTH}/register", json={"username": username, "password": _PASSWORD})
    assert response.status_code == 201, response.text
    registered: dict[str, Any] = response.json()
    response = client.post(f"{AUTH}/login", json={"username": username, "password": _PASSWORD})
    assert response.status_code == 200, response.text
    token = str(response.json()["token"])
    return {
        "id": registered["id"],
        "username": username,
        "role": registered["role"],
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest.fixture()
def alice(client: TestClient) -> dict[str, Any]:
    """首个注册用户（admin）。"""
    account = _account(client, "s3d_alice")
    assert account["role"] == "admin"
    return account


@pytest.fixture()
def bob(client: TestClient, alice: dict[str, Any]) -> dict[str, Any]:
    """第二个注册用户（member）。"""
    del alice
    account = _account(client, "s3d_bob")
    assert account["role"] == "member"
    return account


def _make_question(
    client: TestClient,
    *,
    form: str = "choice",
    answer: str = "A",
    difficulty: str = "basic",
    knowledge_points: list[str] | None = None,
    question_types: list[str] | None = None,
    rubric: dict[str, Any] | None = None,
    stem_text: str | None = None,
) -> str:
    """经公开的 POST /api/v1/questions 新建一道自建题，返回题目 ID（draft）。"""
    payload: dict[str, Any] = {
        "subject": "physics",
        "question_form": form,
        "stem": {
            "text": stem_text or f"自建示例题 {uuid.uuid4().hex[:12]}",
            "latex": [],
            "figure_refs": [],
        },
        "options": (
            [{"key": "A", "content": "选项 A"}, {"key": "B", "content": "选项 B"}]
            if form == "choice"
            else []
        ),
        "answer": answer,
        "difficulty": difficulty,
        "knowledge_points": knowledge_points or [],
        "question_types": question_types or [],
    }
    if rubric is not None:
        payload["rubric"] = rubric
    response = client.post(f"{API}/questions", json=payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _approve_question(env: dict[str, Path], question_id: str) -> None:
    """把自建题置为 approved（绕过把关台，仅测试种子用）。"""
    _execute(env, "UPDATE questions SET status = 'approved' WHERE id = ?", (question_id,))


def _make_approved(client: TestClient, env: dict[str, Path], **kwargs: Any) -> str:
    """新建并置 approved 的自建题，返回题目 ID。"""
    question_id = _make_question(client, **kwargs)
    _approve_question(env, question_id)
    return question_id


def _scoring_point(point_id: str, points: float, description: str) -> dict[str, Any]:
    """构造一个完整的评分细则采分点（六子字段齐全）。"""
    return {
        "id": point_id,
        "description": description,
        "points": points,
        "award_conditions": f"满足 {description} 的得分条件",
        "deduction_conditions": None,
        "norm_requirements": None,
    }


def _inline_rubric(
    point_id: str, total_points: float, description: str = "关键步骤"
) -> dict[str, Any]:
    """构造题目内联评分细则（rubric_id/total_points/scoring_points 三子字段齐全）。"""
    return {
        "rubric_id": None,
        "total_points": total_points,
        "scoring_points": [_scoring_point(point_id, total_points, description)],
    }


def _make_rubric(
    client: TestClient,
    headers: dict[str, str],
    *,
    question_id: str | None,
    points: list[tuple[str, float]],
    total_points: float | None = None,
) -> str:
    """经 POST /api/v1/rubrics 新建评分细则，返回 rubric_id。"""
    scoring_points = [
        _scoring_point(point_id, value, f"采分点 {point_id}") for point_id, value in points
    ]
    body: dict[str, Any] = {
        "scoring_points": scoring_points,
        "total_points": (
            total_points if total_points is not None else sum(value for _, value in points)
        ),
    }
    if question_id is not None:
        body["question_id"] = question_id
    response = client.post(f"{API}/rubrics", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _make_approved_question_type(
    client: TestClient, env: dict[str, Path], headers: dict[str, str]
) -> str:
    """新建题型卡草稿并置 approved，返回题型卡 ID。"""
    response = client.post(
        f"{API}/question-types",
        headers=headers,
        json={
            "name": f"自建题型卡 {uuid.uuid4().hex[:8]}",
            "subject": "physics",
            "similarity_points": {
                "stem_structure": "题干结构",
                "known_asked": "已知与所求",
                "key_conditions": "关键条件",
                "asking_style": "设问方式",
                "common_traps": [],
            },
            "pitfalls_and_norms": {
                "common_mistakes": ["易错点"],
                "normative_requirements": ["规范要求"],
            },
            "difficulty_range": {"min": "basic", "max": "medium"},
            "exam_frequency": "medium",
        },
    )
    assert response.status_code == 201, response.text
    question_type_id = str(response.json()["id"])
    _execute(env, "UPDATE question_types SET status = 'approved' WHERE id = ?", (question_type_id,))
    return question_type_id


def _make_knowledge_node(client: TestClient, name: str) -> str:
    """经公开创建接口新建知识节点，返回节点 ID。"""
    response = client.post(
        f"{API}/knowledge-nodes",
        json={
            "name": name,
            "subject": "physics",
            "stage": "senior",
            "node_type": "knowledge_point",
            "description": {
                "concept": "自建示例概念",
                "formula": None,
                "applicable_conditions": None,
                "common_mistakes": [],
                "note": "仅用于 S3-D 测试。",
            },
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


# ---------------------------------------------------------------------------
# 认证 / OpenAPI
# ---------------------------------------------------------------------------


def test_auth_required_on_personal_routes(client: TestClient) -> None:
    """个人数据路由缺凭证/伪造凭证 → 401 UNAUTHENTICATED；公开读接口不要求登录。"""
    routes: list[tuple[str, str, dict[str, Any] | None]] = [
        ("POST", "/echo/items", {"question_id": "q_x"}),
        ("GET", "/echo/items", None),
        ("GET", "/echo/items/ei_x", None),
        ("PATCH", "/echo/items/ei_x", {"status": "doing"}),
        ("POST", "/echo/items/ei_x/advance", {"passed": True}),
        ("GET", "/echo/summary", None),
        ("POST", "/practice/sessions", {"mode": "warmup"}),
        ("GET", "/practice/sessions", None),
        ("GET", "/practice/sessions/ps_x", None),
        ("POST", "/practice/sessions/ps_x/answers", {"question_id": "q_x", "answer": "A"}),
        ("POST", "/practice/sessions/ps_x/finish", None),
        ("POST", "/grading/sessions", {"question_id": "q_x"}),
        ("GET", "/grading/sessions", None),
        ("GET", "/grading/sessions/gs_x", None),
        ("POST", "/grading/sessions/gs_x/points/p1", {"awarded_score": 1}),
        ("PATCH", "/grading/sessions/gs_x", {"recognized_text": "x"}),
        ("POST", "/grading/sessions/gs_x/finalize", None),
        ("POST", "/grading/sessions/gs_x/writeback", None),
        ("POST", "/selection-sheets", {"title": "t"}),
        ("GET", "/selection-sheets", None),
        ("GET", "/selection-sheets/ss_x", None),
        ("PATCH", "/selection-sheets/ss_x", {"title": "t"}),
        ("DELETE", "/selection-sheets/ss_x", None),
        ("POST", "/selection-sheets/ss_x/items", {"question_id": "q_x"}),
        ("DELETE", "/selection-sheets/ss_x/items/q_x", None),
        ("POST", "/selection-sheets/ss_x/assemble", None),
        ("POST", "/new-question-types", {"title": "t"}),
        ("PATCH", "/new-question-types/nqt_x", {"title": "t"}),
    ]
    for method, path, body in routes:
        response = client.request(method, f"{API}{path}", json=body)
        _assert_error(response, 401, "UNAUTHENTICATED")
        response = client.request(
            method,
            f"{API}{path}",
            json=body,
            headers={"Authorization": "Bearer forged-token"},
        )
        _assert_error(response, 401, "UNAUTHENTICATED")
    # 新题型读接口公开（无需登录）：空列表 200，未知 ID 404。
    response = client.get(f"{API}/new-question-types")
    assert response.status_code == 200, response.text
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}
    _assert_error(
        client.get(f"{API}/new-question-types/nqt_missing"), 404, "NEW_QUESTION_TYPE_NOT_FOUND"
    )


def test_openapi_exposes_s3d_routes_and_tags(client: TestClient) -> None:
    """运行时 OpenAPI 暴露全部 S3-D 路由、tag 与统一 422 ErrorResponse。"""
    schema: dict[str, Any] = client.get("/openapi.json").json()
    expected: dict[str, list[str]] = {
        "/api/v1/echo/items": ["get", "post"],
        "/api/v1/echo/items/{item_id}": ["get", "patch"],
        "/api/v1/echo/items/{item_id}/advance": ["post"],
        "/api/v1/echo/summary": ["get"],
        "/api/v1/practice/sessions": ["get", "post"],
        "/api/v1/practice/sessions/{session_id}": ["get"],
        "/api/v1/practice/sessions/{session_id}/answers": ["post"],
        "/api/v1/practice/sessions/{session_id}/finish": ["post"],
        "/api/v1/grading/sessions": ["get", "post"],
        "/api/v1/grading/sessions/{session_id}": ["get", "patch"],
        "/api/v1/grading/sessions/{session_id}/points/{point_id}": ["post"],
        "/api/v1/grading/sessions/{session_id}/finalize": ["post"],
        "/api/v1/grading/sessions/{session_id}/writeback": ["post"],
        "/api/v1/selection-sheets": ["get", "post"],
        "/api/v1/selection-sheets/{sheet_id}": ["get", "patch", "delete"],
        "/api/v1/selection-sheets/{sheet_id}/items": ["post"],
        "/api/v1/selection-sheets/{sheet_id}/items/{question_id}": ["delete"],
        "/api/v1/selection-sheets/{sheet_id}/assemble": ["post"],
        "/api/v1/new-question-types": ["get", "post"],
        "/api/v1/new-question-types/{nqt_id}": ["get", "patch"],
    }
    paths = schema["paths"]
    for path, methods in expected.items():
        assert path in paths, path
        for method in methods:
            assert method in paths[path], (path, method)
    tags_by_path = {
        "/api/v1/echo/items": "echo",
        "/api/v1/practice/sessions": "practice",
        "/api/v1/grading/sessions": "grading",
        "/api/v1/selection-sheets": "selection-sheets",
        "/api/v1/new-question-types": "new-question-types",
    }
    for path, tag in tags_by_path.items():
        for operation in paths[path].values():
            if isinstance(operation, dict) and "tags" in operation:
                assert operation["tags"] == [tag], (path, operation["tags"])
    # 有请求体的路由 422 统一引用 ErrorResponse。
    response_422 = paths["/api/v1/echo/items"]["post"]["responses"]["422"]
    assert response_422["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorResponse"
    }
    assert "ErrorResponse" in schema["components"]["schemas"]


# ---------------------------------------------------------------------------
# 回响四阶
# ---------------------------------------------------------------------------


def test_echo_add_idempotent_and_owner_isolation(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """加入回响幂等（同账号同题 active 不重复建）；按账号隔离（403/404）；题目不存在 404。"""
    q1 = _make_question(client)
    q2 = _make_question(client)

    first = client.post(
        f"{API}/echo/items",
        headers=alice["headers"],
        json={"question_id": q1, "reason": "计算错误"},
    )
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["created"] is True
    item = payload["item"]
    assert set(item) == _ECHO_FIELDS
    assert _ECHO_ID_RE.match(item["id"])
    assert item["question_id"] == q1
    assert item["source"] == "manual"
    assert item["stage"] == 1
    assert item["status"] == "pending"
    assert item["reason"] == "计算错误"
    created_at = _utc_iso(item["created_at"])
    _utc_iso(item["updated_at"])
    assert item["created_at"] == item["updated_at"]

    # 幂等：再次加入（不同 source/reason）返回同一条目，不重复建、不改已有字段。
    again = client.post(
        f"{API}/echo/items",
        headers=alice["headers"],
        json={"question_id": q1, "source": "practice", "reason": "另一个原因"},
    )
    assert again.status_code == 200, again.text
    assert again.json()["created"] is False
    assert again.json()["item"] == item
    rows = _fetchall(env, "SELECT COUNT(*) AS n FROM echo_items WHERE user_id = ?", (alice["id"],))
    assert rows[0]["n"] == 1
    events = _fetchall(env, "SELECT event_type FROM echo_events WHERE item_id = ?", (item["id"],))
    assert [row["event_type"] for row in events] == ["created"]

    # 另一账号可对同一题建立自己的回响（按账号隔离，不同条目）。
    bob_add = client.post(f"{API}/echo/items", headers=bob["headers"], json={"question_id": q1})
    assert bob_add.status_code == 200, bob_add.text
    assert bob_add.json()["created"] is True
    bob_item = bob_add.json()["item"]
    assert bob_item["id"] != item["id"]
    assert bob_item["reason"] is None

    # 隔离：bob 读/改/推进 alice 的条目 → 403；不存在 → 404。
    _assert_error(
        client.get(f"{API}/echo/items/{item['id']}", headers=bob["headers"]),
        403,
        "ECHO_FORBIDDEN",
    )
    _assert_error(
        client.patch(
            f"{API}/echo/items/{item['id']}", headers=bob["headers"], json={"status": "doing"}
        ),
        403,
        "ECHO_FORBIDDEN",
    )
    _assert_error(
        client.post(
            f"{API}/echo/items/{item['id']}/advance",
            headers=bob["headers"],
            json={"passed": True},
        ),
        403,
        "ECHO_FORBIDDEN",
    )
    _assert_error(
        client.get(f"{API}/echo/items/ei_missing", headers=alice["headers"]),
        404,
        "ECHO_ITEM_NOT_FOUND",
    )
    _assert_error(
        client.patch(
            f"{API}/echo/items/ei_missing",
            headers=alice["headers"],
            json={"status": "doing"},
        ),
        404,
        "ECHO_ITEM_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{API}/echo/items/ei_missing/advance",
            headers=alice["headers"],
            json={"passed": True},
        ),
        404,
        "ECHO_ITEM_NOT_FOUND",
    )
    # 越权响应不泄露条目内容。
    forbidden = client.get(f"{API}/echo/items/{item['id']}", headers=bob["headers"])
    assert "计算错误" not in forbidden.text
    assert q1 not in forbidden.text

    # 列表只含本人条目。
    alice_list = client.get(f"{API}/echo/items", headers=alice["headers"])
    assert alice_list.status_code == 200, alice_list.text
    assert [row["id"] for row in alice_list.json()["items"]] == [item["id"]]
    bob_list = client.get(f"{API}/echo/items", headers=bob["headers"])
    assert [row["id"] for row in bob_list.json()["items"]] == [bob_item["id"]]

    # 题目不存在 → 404 QUESTION_NOT_FOUND（不落库）。
    _assert_error(
        client.post(
            f"{API}/echo/items", headers=alice["headers"], json={"question_id": q2 + "_missing"}
        ),
        404,
        "QUESTION_NOT_FOUND",
    )
    rows = _fetchall(env, "SELECT COUNT(*) AS n FROM echo_items")
    assert rows[0]["n"] == 2
    assert created_at.tzinfo is not None


def test_echo_list_filters_and_pagination(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """回响列表：status/stage 过滤、id 升序、游标分页；非法过滤值 422。"""
    qs = [_make_question(client) for _ in range(3)]
    items: list[dict[str, Any]] = []
    for qid in qs:
        response = client.post(
            f"{API}/echo/items", headers=alice["headers"], json={"question_id": qid}
        )
        assert response.status_code == 200, response.text
        items.append(response.json()["item"])
    ids = sorted(item["id"] for item in items)
    # 第 2 条置 doing；第 3 条推进到 stage 2/doing。
    second = next(item for item in items if item["question_id"] == qs[1])
    third = next(item for item in items if item["question_id"] == qs[2])
    r = client.patch(
        f"{API}/echo/items/{second['id']}", headers=alice["headers"], json={"status": "doing"}
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"{API}/echo/items/{third['id']}/advance",
        headers=alice["headers"],
        json={"passed": True},
    )
    assert r.status_code == 200, r.text

    def list_items(**params: Any) -> dict[str, Any]:
        response = client.get(f"{API}/echo/items", headers=alice["headers"], params=params)
        assert response.status_code == 200, response.text
        return response.json()

    all_items = list_items()
    assert [row["id"] for row in all_items["items"]] == ids
    assert all_items["next_cursor"] is None

    doing = list_items(status="doing")
    assert {row["question_id"] for row in doing["items"]} == {qs[1], qs[2]}
    pending = list_items(status="pending")
    assert [row["question_id"] for row in pending["items"]] == [qs[0]]
    stage2 = list_items(stage=2)
    assert [row["question_id"] for row in stage2["items"]] == [qs[2]]
    stage1 = list_items(stage=1)
    assert {row["question_id"] for row in stage1["items"]} == {qs[0], qs[1]}

    # 分页：limit=1 逐页取完，id 升序。
    collected: list[str] = []
    cursor: str | None = None
    for _ in range(5):
        page = list_items(limit=1, cursor=cursor) if cursor else list_items(limit=1)
        collected.extend(row["id"] for row in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert collected == ids
    # 空页（游标之后无数据）返回空列表 + null。
    tail = list_items(limit=1, cursor=ids[-1])
    assert tail == {"items": [], "next_cursor": None, "total": 3}

    # 过滤只影响本人：bob 仍为空。
    bob_items = client.get(f"{API}/echo/items", headers=bob["headers"]).json()
    assert bob_items == {"items": [], "next_cursor": None, "total": 0}

    _assert_error(
        client.get(f"{API}/echo/items", headers=alice["headers"], params={"status": "bogus"}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.get(f"{API}/echo/items", headers=alice["headers"], params={"stage": 0}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.get(f"{API}/echo/items", headers=alice["headers"], params={"stage": 5}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.get(f"{API}/echo/items", headers=alice["headers"], params={"limit": 0}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.get(f"{API}/echo/items", headers=alice["headers"], params={"limit": 201}),
        422,
        "VALIDATION_ERROR",
    )


def test_echo_advance_flow_regression_and_mastered(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """推进规则：通过 stage+1；stage 4 通过 → mastered；不通过回落一阶并置 doing；事件留痕。"""
    qid = _make_question(client)
    item = client.post(
        f"{API}/echo/items", headers=alice["headers"], json={"question_id": qid}
    ).json()["item"]
    item_id = item["id"]

    def advance(passed: bool, **extra: Any) -> dict[str, Any]:
        response = client.post(
            f"{API}/echo/items/{item_id}/advance",
            headers=alice["headers"],
            json={"passed": passed, **extra},
        )
        assert response.status_code == 200, response.text
        return response.json()

    # pending stage1 通过 → stage2 doing。
    step = advance(True, note="第一步通过")
    assert (step["stage"], step["status"]) == (2, "doing")
    assert step["reason"] == "第一步通过"
    # stage2 → stage3；再通过 → stage4（仍 doing，尚未登顶）。
    step = advance(True)
    assert (step["stage"], step["status"]) == (3, "doing")
    step = advance(True)
    assert (step["stage"], step["status"]) == (4, "doing")

    # 不通过：stage4 → stage3、status doing；stage3 → stage2；stage2 → stage1；stage1 保持。
    step = advance(False)
    assert (step["stage"], step["status"]) == (3, "doing")
    step = advance(False)
    assert (step["stage"], step["status"]) == (2, "doing")
    step = advance(False)
    assert (step["stage"], step["status"]) == (1, "doing")
    step = advance(False)
    assert (step["stage"], step["status"]) == (1, "doing")

    # 重新登顶 → mastered 后不可再推进（409 ECHO_NOT_ADVANCEABLE）。
    for _ in range(4):
        step = advance(True)
    assert (step["stage"], step["status"]) == (4, "mastered")
    error = _assert_error(
        client.post(
            f"{API}/echo/items/{item_id}/advance",
            headers=alice["headers"],
            json={"passed": True},
        ),
        409,
        "ECHO_NOT_ADVANCEABLE",
    )
    assert error["details"] == {"status": "mastered"}

    # dropped 条目也不可推进。
    dropped = client.patch(
        f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": "dropped"}
    )
    assert dropped.status_code == 200, dropped.text
    _assert_error(
        client.post(
            f"{API}/echo/items/{item_id}/advance",
            headers=alice["headers"],
            json={"passed": False},
        ),
        409,
        "ECHO_NOT_ADVANCEABLE",
    )

    # 事件留痕：created / advanced / mastered / regressed / status_changed。
    rows = _fetchall(
        env,
        "SELECT event_type, from_stage, to_stage, from_status, to_status, passed "
        "FROM echo_events WHERE item_id = ? ORDER BY rowid",
        (item_id,),
    )
    events = [dict(row) for row in rows]
    assert events[0] == {
        "event_type": "created",
        "from_stage": None,
        "to_stage": 1,
        "from_status": None,
        "to_status": "pending",
        "passed": None,
    }
    advanced = [e for e in events if e["event_type"] == "advanced"]
    assert len(advanced) == 6  # 3 次到 stage4 + 重新登顶前 3 次通过（第 4 次通过记 mastered）
    assert advanced[0]["from_stage"] == 1 and advanced[0]["to_stage"] == 2
    assert advanced[0]["passed"] == 1
    regressed = [e for e in events if e["event_type"] == "regressed"]
    assert len(regressed) == 4
    assert regressed[0]["from_stage"] == 4 and regressed[0]["to_stage"] == 3
    assert regressed[0]["passed"] == 0
    mastered = [e for e in events if e["event_type"] == "mastered"]
    assert len(mastered) == 1  # 仅重新登顶那一次
    assert mastered[0]["to_status"] == "mastered" and mastered[0]["passed"] == 1
    assert events[-1]["event_type"] == "status_changed"
    assert events[-1]["to_status"] == "dropped"


def test_echo_patch_status_reason_and_conflict(client: TestClient, alice: dict[str, Any]) -> None:
    """PATCH：改 status/错因备注；空 PATCH 400；未知字段/status null 422。

    另覆盖 dropped 后可重新加入、恢复冲突 409。
    """
    qid = _make_question(client)
    item = client.post(
        f"{API}/echo/items",
        headers=alice["headers"],
        json={"question_id": qid, "reason": "原错因"},
    ).json()["item"]
    item_id = item["id"]

    # 只改 reason（显式 null 清空）。
    r = client.patch(
        f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"reason": "审题不清"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["reason"] == "审题不清"
    assert r.json()["stage"] == 1 and r.json()["status"] == "pending"
    r = client.patch(f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"reason": None})
    assert r.status_code == 200 and r.json()["reason"] is None
    # 只改 status。
    r = client.patch(
        f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": "mastered"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "mastered"
    assert r.json()["stage"] == 1  # PATCH 不改 stage

    _assert_error(
        client.patch(f"{API}/echo/items/{item_id}", headers=alice["headers"], json={}),
        400,
        "EMPTY_UPDATE",
    )
    _assert_error(
        client.patch(
            f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": None}
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"stage": 3}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(
            f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": "bogus"}
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(
            f"{API}/echo/items/{item_id}",
            headers=alice["headers"],
            json={"reason": "x" * 2001},
        ),
        422,
        "VALIDATION_ERROR",
    )

    # dropped 后可再次加入回响 → 新建一条 active（旧条目保留）。
    r = client.patch(
        f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": "dropped"}
    )
    assert r.status_code == 200 and r.json()["status"] == "dropped"
    again = client.post(f"{API}/echo/items", headers=alice["headers"], json={"question_id": qid})
    assert again.status_code == 200, again.text
    assert again.json()["created"] is True
    new_item = again.json()["item"]
    assert new_item["id"] != item_id
    assert new_item["stage"] == 1 and new_item["status"] == "pending"

    # 已有另一条 active 时把旧 dropped 恢复为 active → 409 ECHO_CONFLICT（整体回滚）。
    _assert_error(
        client.patch(
            f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": "pending"}
        ),
        409,
        "ECHO_CONFLICT",
    )
    current = client.get(f"{API}/echo/items/{item_id}", headers=alice["headers"]).json()
    assert current["status"] == "dropped"

    # 新条目 dropped 后，旧条目可恢复为 active。
    client.patch(
        f"{API}/echo/items/{new_item['id']}", headers=alice["headers"], json={"status": "dropped"}
    )
    restored = client.patch(
        f"{API}/echo/items/{item_id}", headers=alice["headers"], json={"status": "doing"}
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "doing"


def test_echo_summary_counts(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """回响汇总：各 stage/status 计数与 to_redo；按账号隔离。"""
    qs = [_make_question(client) for _ in range(4)]
    items = [
        client.post(
            f"{API}/echo/items", headers=alice["headers"], json={"question_id": qid}
        ).json()["item"]
        for qid in qs
    ]
    # items[0] 保持 pending stage1；items[1] doing stage1；items[2] mastered（直接 PATCH）；
    # items[3] dropped。
    client.patch(
        f"{API}/echo/items/{items[1]['id']}", headers=alice["headers"], json={"status": "doing"}
    )
    client.patch(
        f"{API}/echo/items/{items[2]['id']}", headers=alice["headers"], json={"status": "mastered"}
    )
    client.patch(
        f"{API}/echo/items/{items[3]['id']}", headers=alice["headers"], json={"status": "dropped"}
    )
    # items[1] 再推进到 stage2（doing）。
    client.post(
        f"{API}/echo/items/{items[1]['id']}/advance",
        headers=alice["headers"],
        json={"passed": True},
    )

    summary = client.get(f"{API}/echo/summary", headers=alice["headers"])
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["total"] == 4
    assert data["active"] == 3
    assert data["to_redo"] == 2  # pending 1 + doing 1
    assert data["pending"] == 1
    assert data["doing"] == 1
    assert data["mastered"] == 1
    assert data["dropped"] == 1
    assert data["by_stage"] == {"1": 2, "2": 1, "3": 0, "4": 0}
    assert data["by_status"] == {"pending": 1, "doing": 1, "mastered": 1, "dropped": 1}

    # 空账号：全 0。
    empty = client.get(f"{API}/echo/summary", headers=bob["headers"]).json()
    assert empty["total"] == 0 and empty["active"] == 0 and empty["to_redo"] == 0
    assert empty["by_stage"] == {"1": 0, "2": 0, "3": 0, "4": 0}
    # bob 加入一条不影响 alice。
    client.post(f"{API}/echo/items", headers=bob["headers"], json={"question_id": qs[0]})
    after = client.get(f"{API}/echo/summary", headers=alice["headers"]).json()
    assert after == data
    bob_summary = client.get(f"{API}/echo/summary", headers=bob["headers"]).json()
    assert bob_summary["total"] == 1 and bob_summary["to_redo"] == 1


# ---------------------------------------------------------------------------
# 练习会话 / 热身小练
# ---------------------------------------------------------------------------


def test_practice_random_requires_enough_approved(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """随机抽题只取 approved；不足明确 409；count 范围 5..10；默认标题按模式。"""
    _assert_error(
        client.post(f"{API}/practice/sessions", headers=alice["headers"], json={"mode": "warmup"}),
        409,
        "PRACTICE_INSUFFICIENT_QUESTIONS",
    )
    # 自建 4 道 approved + 2 道 draft。
    approved = [_make_approved(client, env, form="choice") for _ in range(4)]
    drafts = [_make_question(client, form="choice") for _ in range(2)]
    error = _assert_error(
        client.post(f"{API}/practice/sessions", headers=alice["headers"], json={}),
        409,
        "PRACTICE_INSUFFICIENT_QUESTIONS",
    )
    assert error["details"] == {"available": 4, "requested": 5}
    _assert_error(
        client.post(f"{API}/practice/sessions", headers=alice["headers"], json={"count": 4}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(f"{API}/practice/sessions", headers=alice["headers"], json={"count": 11}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(f"{API}/practice/sessions", headers=alice["headers"], json={"mode": "bogus"}),
        422,
        "VALIDATION_ERROR",
    )

    # 再补 2 道 approved（共 6 道）→ count 5 可抽，全为 approved。
    approved += [_make_approved(client, env, form="choice") for _ in range(2)]
    response = client.post(f"{API}/practice/sessions", headers=alice["headers"], json={})
    assert response.status_code == 201, response.text
    session = response.json()
    assert _PRACTICE_ID_RE.match(session["id"])
    assert session["mode"] == "warmup"
    assert session["title"] == "热身小练"
    assert session["status"] == "active"
    assert session["finished_at"] is None
    assert len(session["question_ids"]) == 5
    assert len(set(session["question_ids"])) == 5
    assert set(session["question_ids"]) <= set(approved)
    assert not set(session["question_ids"]) & set(drafts)
    _utc_iso(session["created_at"])

    # count=10 但只有 6 道 approved → 409 available 6 requested 10。
    error = _assert_error(
        client.post(f"{API}/practice/sessions", headers=alice["headers"], json={"count": 10}),
        409,
        "PRACTICE_INSUFFICIENT_QUESTIONS",
    )
    assert error["details"] == {"available": 6, "requested": 10}

    # 其他模式可自定义标题。
    for mode in ("echo", "focus"):
        r = client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"mode": mode, "count": 5, "title": f"自定义{mode}"},
        )
        assert r.status_code == 201, r.text
        assert r.json()["mode"] == mode
        assert r.json()["title"] == f"自定义{mode}"
    r = client.post(
        f"{API}/practice/sessions", headers=alice["headers"], json={"mode": "focus", "count": 5}
    )
    assert r.status_code == 201 and r.json()["title"] == "专注练习"


def test_practice_create_with_question_ids_validation(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """显式 question_ids：去重保序、忽略 count；不存在 404、未 approved 422、空/超 10 → 422。"""
    approved = [_make_approved(client, env, form="choice") for _ in range(6)]
    draft = _make_question(client, form="choice")
    chosen = [approved[2], approved[0], approved[1], approved[0], approved[3], approved[4]]
    response = client.post(
        f"{API}/practice/sessions",
        headers=alice["headers"],
        json={"mode": "echo", "count": 5, "question_ids": chosen, "title": "自选五题"},
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["question_ids"] == [
        approved[2],
        approved[0],
        approved[1],
        approved[3],
        approved[4],
    ]
    assert session["title"] == "自选五题"

    _assert_error(
        client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"question_ids": []},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"question_ids": [draft]},
        ),
        422,
        "PRACTICE_QUESTION_NOT_APPROVED",
    )
    _assert_error(
        client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"question_ids": ["q_missing"]},
        ),
        404,
        "QUESTION_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"question_ids": approved + approved},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"question_ids": [approved[0]], "title": ""},
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_practice_detail_answers_finish_flow(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """练习详情/答题自动判分/覆盖作答/交卷汇总/幂等/交卷后拒绝作答。"""
    q_choice = _make_approved(client, env, form="choice", answer="A")
    q_fill = _make_approved(client, env, form="fill_blank", answer="42")
    q_solution = _make_approved(client, env, form="solution", answer="v1+v2")
    q_experiment = _make_approved(client, env, form="experiment", answer="步骤完整")
    q_choice2 = _make_approved(client, env, form="choice", answer="B")
    session = client.post(
        f"{API}/practice/sessions",
        headers=alice["headers"],
        json={
            "mode": "warmup",
            "question_ids": [
                q_choice,
                q_fill,
                q_solution,
                q_experiment,
                q_choice2,
            ],
        },
    ).json()
    session_id = session["id"]

    detail = client.get(f"{API}/practice/sessions/{session_id}", headers=alice["headers"])
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert [q["id"] for q in data["questions"]] == session["question_ids"]
    assert data["answers"] == []
    for question in data["questions"]:
        # 题目摘要不含答案/解析/评分细则。
        assert "answer" not in question and "analysis" not in question and "rubric" not in question
        assert set(question) == {
            "id",
            "subject",
            "question_form",
            "stem",
            "options",
            "difficulty",
            "knowledge_points",
            "question_types",
            "status",
        }

    def submit(qid: str, answer: Any) -> dict[str, Any]:
        response = client.post(
            f"{API}/practice/sessions/{session_id}/answers",
            headers=alice["headers"],
            json={"question_id": qid, "answer": answer},
        )
        assert response.status_code == 200, response.text
        return response.json()

    # 客观题自动判分：大小写/空白/分隔符不敏感。
    a1 = submit(q_choice, " a ")
    assert a1["is_correct"] is True and a1["order"] == 1
    assert _ANSWER_ID_RE.match(a1["id"])
    assert a1["answer"] == " a "
    _utc_iso(a1["submitted_at"])
    a2 = submit(q_fill, "42")
    assert a2["is_correct"] is True and a2["order"] == 2
    # 主观题不自动判分。
    a3 = submit(q_solution, "m1v1+m2v2")
    assert a3["is_correct"] is None and a3["order"] == 3
    a4 = submit(q_experiment, {"text": "步骤完整"})
    assert a4["is_correct"] is None and a4["order"] == 4
    # 答错。
    a5 = submit(q_choice2, "A")
    assert a5["is_correct"] is False and a5["order"] == 5

    # 覆盖作答：第 5 题重答为 B → 判对，order 不变、不新增记录。
    a5b = submit(q_choice2, ["b"])
    assert a5b["is_correct"] is True and a5b["order"] == 5
    assert a5b["id"] == a5["id"]

    # 不属于会话的题 → 422；不存在题 → 422（不在会话中优先）。
    _assert_error(
        client.post(
            f"{API}/practice/sessions/{session_id}/answers",
            headers=alice["headers"],
            json={"question_id": "q_not_in_session", "answer": "A"},
        ),
        422,
        "PRACTICE_QUESTION_NOT_IN_SESSION",
    )

    detail = client.get(f"{API}/practice/sessions/{session_id}", headers=alice["headers"]).json()
    assert [a["order"] for a in detail["answers"]] == [1, 2, 3, 4, 5]
    assert len(detail["answers"]) == 5

    # 交卷（无 body）：total 5, answered 5, correct 4（1/2/5 三题客观对 + 覆盖后第 5 题对 = 3）…
    finish = client.post(f"{API}/practice/sessions/{session_id}/finish", headers=alice["headers"])
    assert finish.status_code == 200, finish.text
    result = finish.json()
    summary = result["summary"]
    assert summary["session_id"] == session_id
    assert summary["status"] == "finished"
    assert summary["total"] == 5
    assert summary["answered"] == 5
    assert summary["correct"] == 3  # q_choice、q_fill、q_choice2
    assert summary["wrong"] == 0
    assert summary["pending"] == 2  # 两道主观题未判分
    assert summary["unanswered"] == 0
    assert summary["score"] == 3.0
    assert summary["max_score"] == 5.0
    assert summary["accuracy"] == 0.6
    assert summary["duration_seconds"] >= 0
    assert summary["started_at"] == session["created_at"]
    finished_at = _utc_iso(summary["finished_at"])
    assert finished_at >= _utc_iso(session["created_at"])
    assert result["session"]["status"] == "finished"
    assert result["session"]["finished_at"] == summary["finished_at"]

    # 交卷幂等：再次交卷返回同一份汇总与 finished_at。
    finish2 = client.post(f"{API}/practice/sessions/{session_id}/finish", headers=alice["headers"])
    assert finish2.status_code == 200, finish2.text
    assert finish2.json() == result

    # 交卷后不可再作答 → 409。
    _assert_error(
        client.post(
            f"{API}/practice/sessions/{session_id}/answers",
            headers=alice["headers"],
            json={"question_id": q_choice, "answer": "B"},
        ),
        409,
        "PRACTICE_SESSION_FINISHED",
    )
    # 列表显示 finished。
    listed = client.get(
        f"{API}/practice/sessions", headers=alice["headers"], params={"status": "finished"}
    ).json()
    assert [row["id"] for row in listed["items"]] == [session_id]


def test_practice_finish_echo_wrong_and_idempotent(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """交卷 echo_wrong=true 把错题写入回响（source=practice）；重复交卷不重复写。

    已有 active 回响条目的题不重复建（保持原 source）。
    """
    q_wrong = _make_approved(client, env, form="choice", answer="A")
    q_right = _make_approved(client, env, form="choice", answer="A")
    q_wrong2 = _make_approved(client, env, form="choice", answer="A")
    q_solution = _make_approved(client, env, form="solution", answer="x")
    q_unanswered = _make_approved(client, env, form="choice", answer="A")
    # 先手动把 q_wrong2 加入回响（source=manual）。
    manual = client.post(
        f"{API}/echo/items", headers=alice["headers"], json={"question_id": q_wrong2}
    ).json()["item"]
    session = client.post(
        f"{API}/practice/sessions",
        headers=alice["headers"],
        json={
            "mode": "warmup",
            "question_ids": [q_wrong, q_right, q_wrong2, q_solution, q_unanswered],
        },
    ).json()
    session_id = session["id"]
    for qid, answer in ((q_wrong, "B"), (q_right, "A"), (q_wrong2, "C"), (q_solution, "y")):
        r = client.post(
            f"{API}/practice/sessions/{session_id}/answers",
            headers=alice["headers"],
            json={"question_id": qid, "answer": answer},
        )
        assert r.status_code == 200, r.text

    finish = client.post(
        f"{API}/practice/sessions/{session_id}/finish",
        headers=alice["headers"],
        json={"echo_wrong": True},
    )
    assert finish.status_code == 200, finish.text
    summary = finish.json()["summary"]
    assert summary["total"] == 5
    assert summary["answered"] == 4
    assert summary["correct"] == 1
    assert summary["wrong"] == 2
    assert summary["pending"] == 1
    assert summary["unanswered"] == 1
    assert summary["score"] == 1.0
    assert summary["max_score"] == 5.0
    assert summary["accuracy"] == 0.2

    # 回响：q_wrong 新建（source practice）；q_wrong2 沿用已有 manual 条目（不重复建）。
    items = client.get(f"{API}/echo/items", headers=alice["headers"]).json()["items"]
    by_question = {item["question_id"]: item for item in items}
    assert set(by_question) == {q_wrong, q_wrong2}
    assert by_question[q_wrong]["source"] == "practice"
    assert by_question[q_wrong]["reason"] == "练习错题"
    assert by_question[q_wrong]["status"] == "pending"
    assert by_question[q_wrong2]["id"] == manual["id"]
    assert by_question[q_wrong2]["source"] == "manual"

    # 重复交卷（echo_wrong=true）：不重复写回响、汇总不变。
    finish2 = client.post(
        f"{API}/practice/sessions/{session_id}/finish",
        headers=alice["headers"],
        json={"echo_wrong": True},
    )
    assert finish2.status_code == 200, finish2.text
    assert finish2.json() == finish.json()
    items2 = client.get(f"{API}/echo/items", headers=alice["headers"]).json()["items"]
    assert len(items2) == 2


def test_practice_owner_isolation_and_pagination(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """练习会话按账号隔离（403/404）；列表过滤与游标分页。"""
    approved = [_make_approved(client, env, form="choice") for _ in range(5)]
    created: list[dict[str, Any]] = []
    for _ in range(3):
        r = client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"mode": "warmup", "question_ids": approved},
        )
        assert r.status_code == 201, r.text
        created.append(r.json())
    ids = sorted(item["id"] for item in created)
    bob_session = client.post(
        f"{API}/practice/sessions",
        headers=bob["headers"],
        json={"mode": "focus", "question_ids": approved},
    ).json()

    # 隔离：bob 读/答/交卷 alice 的会话 → 403。
    alice_session = created[0]["id"]
    _assert_error(
        client.get(f"{API}/practice/sessions/{alice_session}", headers=bob["headers"]),
        403,
        "PRACTICE_FORBIDDEN",
    )
    _assert_error(
        client.post(
            f"{API}/practice/sessions/{alice_session}/answers",
            headers=bob["headers"],
            json={"question_id": approved[0], "answer": "A"},
        ),
        403,
        "PRACTICE_FORBIDDEN",
    )
    _assert_error(
        client.post(f"{API}/practice/sessions/{alice_session}/finish", headers=bob["headers"]),
        403,
        "PRACTICE_FORBIDDEN",
    )
    _assert_error(
        client.get(f"{API}/practice/sessions/ps_missing", headers=alice["headers"]),
        404,
        "PRACTICE_SESSION_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{API}/practice/sessions/ps_missing/answers",
            headers=alice["headers"],
            json={"question_id": approved[0], "answer": "A"},
        ),
        404,
        "PRACTICE_SESSION_NOT_FOUND",
    )
    _assert_error(
        client.post(f"{API}/practice/sessions/ps_missing/finish", headers=alice["headers"]),
        404,
        "PRACTICE_SESSION_NOT_FOUND",
    )

    # 列表只含本人；分页 id 升序。
    bob_list = client.get(f"{API}/practice/sessions", headers=bob["headers"]).json()
    assert [row["id"] for row in bob_list["items"]] == [bob_session["id"]]
    collected: list[str] = []
    cursor: str | None = None
    for _ in range(5):
        params: dict[str, Any] = {"limit": 1}
        if cursor:
            params["cursor"] = cursor
        page = client.get(
            f"{API}/practice/sessions", headers=alice["headers"], params=params
        ).json()
        collected.extend(row["id"] for row in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert collected == ids
    # 过滤：mode=warmup 三条；status=active 三条；bob 的 focus 不影响 alice。
    warm = client.get(
        f"{API}/practice/sessions", headers=alice["headers"], params={"mode": "warmup"}
    ).json()
    assert len(warm["items"]) == 3
    focus = client.get(
        f"{API}/practice/sessions", headers=alice["headers"], params={"mode": "focus"}
    ).json()
    assert focus["items"] == []
    # 交卷后按 status 过滤。
    client.post(f"{API}/practice/sessions/{alice_session}/finish", headers=alice["headers"])
    finished = client.get(
        f"{API}/practice/sessions", headers=alice["headers"], params={"status": "finished"}
    ).json()
    assert [row["id"] for row in finished["items"]] == [alice_session]
    _assert_error(
        client.get(
            f"{API}/practice/sessions", headers=alice["headers"], params={"status": "bogus"}
        ),
        422,
        "VALIDATION_ERROR",
    )


# ---------------------------------------------------------------------------
# 批阅台（阅笺）
# ---------------------------------------------------------------------------


def _grading_session(client: TestClient, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    """创建批阅会话并返回详情 JSON。"""
    response = client.post(f"{API}/grading/sessions", headers=headers, json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def test_grading_rubric_pending_judge_finalize_flow(
    client: TestClient, alice: dict[str, Any]
) -> None:
    """批阅：按 rubric 初始化 pending → 逐点定夺 → finalize；pending 未决 409；定稿后只读。"""
    qid = _make_question(client, form="solution", answer="v=gt")
    rubric_id = _make_rubric(
        client, alice["headers"], question_id=qid, points=[("sp1", 4), ("sp2", 6)]
    )
    created = _grading_session(
        client,
        alice["headers"],
        question_id=qid,
        rubric_id=rubric_id,
        recognized_text="识别文本：v = g t",
    )
    session_id = created["id"]
    assert _GRADING_ID_RE.match(session_id)
    assert created["question_id"] == qid
    assert created["rubric_id"] == rubric_id
    assert created["asset_id"] is None
    assert created["recognized_text"] == "识别文本：v = g t"
    assert created["status"] == "draft"
    assert created["has_rubric"] is True
    assert created["score"] is None
    assert created["full_score"] == 10.0
    assert created["summary"] == {
        "error_categories": [],
        "nonstandard_points": [],
        "suggested_solution": None,
        "comment": None,
    }
    assert created["echo_item_id"] is None and created["writeback_at"] is None
    assert created["finalized_at"] is None
    _utc_iso(created["created_at"])
    _utc_iso(created["updated_at"])
    points = created["points"]
    assert [(p["point_id"], p["order"], p["max_score"]) for p in points] == [
        ("sp1", 1, 4.0),
        ("sp2", 2, 6.0),
    ]
    for point in points:
        assert point["status"] == "pending"
        assert point["awarded_score"] is None
        assert point["note"] is None and point["basis"] is None
        assert point["name"] == f"采分点 {point['point_id']}"
        assert point["session_id"] == session_id
        _utc_iso(point["updated_at"])

    # 有 pending → finalize 409 GRADING_PENDING_UNRESOLVED（列出 pending 采分点）。
    error = _assert_error(
        client.post(f"{API}/grading/sessions/{session_id}/finalize", headers=alice["headers"]),
        409,
        "GRADING_PENDING_UNRESOLVED",
    )
    assert error["details"] == {"pending_point_ids": ["sp1", "sp2"]}
    still = client.get(f"{API}/grading/sessions/{session_id}", headers=alice["headers"]).json()
    assert still["status"] == "draft" and still["score"] is None and still["finalized_at"] is None

    def judge(point_id: str, body: dict[str, Any], status: int = 200, code: str = "") -> Any:
        response = client.post(
            f"{API}/grading/sessions/{session_id}/points/{point_id}",
            headers=alice["headers"],
            json=body,
        )
        if status != 200:
            return _assert_error(response, status, code)
        assert response.status_code == 200, response.text
        return response.json()

    # 人工判定 sp1：hit 4 分，附 note/basis。
    p1 = judge("sp1", {"status": "hit", "awarded_score": 4, "note": "结果正确", "basis": "公式"})
    assert p1["status"] == "hit" and p1["awarded_score"] == 4.0
    assert p1["note"] == "结果正确" and p1["basis"] == "公式"
    # 只给 awarded_score（部分得分 3）→ 自动推导 hit。
    p2 = judge("sp2", {"awarded_score": 3})
    assert p2["status"] == "hit" and p2["awarded_score"] == 3.0

    # 非法组合 → 422；空 body 400；不存在采分点 404。
    judge("sp1", {"awarded_score": 99}, 422, "VALIDATION_ERROR")
    judge("sp1", {"awarded_score": -1}, 422, "VALIDATION_ERROR")
    judge("sp1", {"status": "hit", "awarded_score": 0}, 422, "VALIDATION_ERROR")
    judge("sp1", {"status": "miss", "awarded_score": 2}, 422, "VALIDATION_ERROR")
    judge("sp1", {"status": "pending", "awarded_score": 1}, 422, "VALIDATION_ERROR")
    judge("sp1", {"is_pending": True, "status": "hit"}, 422, "VALIDATION_ERROR")
    judge("sp1", {"is_pending": False, "status": "pending"}, 422, "VALIDATION_ERROR")
    judge("sp1", {}, 400, "EMPTY_UPDATE")
    judge("nope", {"awarded_score": 1}, 404, "GRADING_POINT_NOT_FOUND")
    # 失败不改变数据。
    mid = client.get(f"{API}/grading/sessions/{session_id}", headers=alice["headers"]).json()
    assert [(p["status"], p["awarded_score"]) for p in mid["points"]] == [
        ("hit", 4.0),
        ("hit", 3.0),
    ]

    # pending 可再定夺；miss 固定 0；is_pending=true 清空得分；hit 缺省沿用已有得分。
    p2 = judge("sp2", {"status": "pending"})
    assert p2["status"] == "pending" and p2["awarded_score"] is None
    p2 = judge("sp2", {"status": "miss"})
    assert p2["status"] == "miss" and p2["awarded_score"] == 0.0
    p2 = judge("sp2", {"is_pending": True})
    assert p2["status"] == "pending" and p2["awarded_score"] is None
    # 离开 pending 未给分 → 422 GRADING_AWARDED_REQUIRED。
    judge("sp2", {"is_pending": False}, 422, "GRADING_AWARDED_REQUIRED")
    judge("sp2", {"status": "hit"}, 422, "GRADING_AWARDED_REQUIRED")
    p2 = judge("sp2", {"awarded_score": 5, "note": "部分正确"})
    assert p2["status"] == "hit" and p2["awarded_score"] == 5.0
    # 只改 note（显式 null 清空 note，basis 保留）。
    p1 = judge("sp1", {"note": None})
    assert p1["note"] is None and p1["basis"] == "公式" and p1["awarded_score"] == 4.0
    # 显式 status=hit 不给分：沿用已有得分。
    p1 = judge("sp1", {"status": "hit"})
    assert p1["status"] == "hit" and p1["awarded_score"] == 4.0

    # 草稿 PATCH：识别文本 + 阅笺摘要；空 PATCH 400；summary 显式 null 422。
    patch = client.patch(
        f"{API}/grading/sessions/{session_id}",
        headers=alice["headers"],
        json={
            "recognized_text": "修订后的识别文本",
            "summary": {
                "error_categories": ["公式错误", "单位缺失"],
                "nonstandard_points": ["未写单位"],
                "suggested_solution": "先写公式再代入",
                "comment": "订正后重做",
            },
        },
    )
    assert patch.status_code == 200, patch.text
    updated = patch.json()
    assert updated["recognized_text"] == "修订后的识别文本"
    assert updated["summary"] == {
        "error_categories": ["公式错误", "单位缺失"],
        "nonstandard_points": ["未写单位"],
        "suggested_solution": "先写公式再代入",
        "comment": "订正后重做",
    }
    assert updated["status"] == "draft"
    _assert_error(
        client.patch(f"{API}/grading/sessions/{session_id}", headers=alice["headers"], json={}),
        400,
        "EMPTY_UPDATE",
    )
    _assert_error(
        client.patch(
            f"{API}/grading/sessions/{session_id}",
            headers=alice["headers"],
            json={"summary": None},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(
            f"{API}/grading/sessions/{session_id}",
            headers=alice["headers"],
            json={"recognized_text": "x" * 50001},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(
            f"{API}/grading/sessions/{session_id}",
            headers=alice["headers"],
            json={"score": 10},
        ),
        422,
        "VALIDATION_ERROR",
    )

    # 定稿：score = 4 + 5 = 9，full_score = 10。
    final = client.post(f"{API}/grading/sessions/{session_id}/finalize", headers=alice["headers"])
    assert final.status_code == 200, final.text
    done = final.json()
    assert done["status"] == "finalized"
    assert done["score"] == 9.0
    assert done["full_score"] == 10.0
    finalized_at = _utc_iso(done["finalized_at"])
    assert done["summary"]["error_categories"] == ["公式错误", "单位缺失"]
    assert [(p["status"], p["awarded_score"]) for p in done["points"]] == [
        ("hit", 4.0),
        ("hit", 5.0),
    ]
    # finalize 幂等。
    final2 = client.post(f"{API}/grading/sessions/{session_id}/finalize", headers=alice["headers"])
    assert final2.status_code == 200 and final2.json() == done
    # 定稿后只读：PATCH / 判定 → 409 GRADING_FINALIZED。
    _assert_error(
        client.patch(
            f"{API}/grading/sessions/{session_id}",
            headers=alice["headers"],
            json={"recognized_text": "再改"},
        ),
        409,
        "GRADING_FINALIZED",
    )
    _assert_error(
        client.post(
            f"{API}/grading/sessions/{session_id}/points/sp1",
            headers=alice["headers"],
            json={"status": "miss"},
        ),
        409,
        "GRADING_FINALIZED",
    )
    assert finalized_at.tzinfo is not None


def test_grading_no_rubric_degrade_and_inline_rubric(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """无 rubric 降级：has_rubric=false、无采分点、不给分；内联 rubric 自动采用；错误码。"""
    # 1) 无 rubric 题（choice 无内联细则）→ 降级。
    plain = _make_question(client, form="choice")
    session = _grading_session(client, alice["headers"], question_id=plain)
    session_id = session["id"]
    assert session["has_rubric"] is False
    assert session["rubric_id"] is None
    assert session["full_score"] is None
    assert session["points"] == []
    assert session["score"] is None
    _assert_error(
        client.post(
            f"{API}/grading/sessions/{session_id}/points/anything",
            headers=alice["headers"],
            json={"awarded_score": 1},
        ),
        409,
        "GRADING_NO_RUBRIC",
    )
    # 无 rubric 也可记录识别文本与摘要。
    patched = client.patch(
        f"{API}/grading/sessions/{session_id}",
        headers=alice["headers"],
        json={
            "recognized_text": "手写识别文本",
            "summary": {"error_categories": ["概念不清"], "suggested_solution": "回归定义"},
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["recognized_text"] == "手写识别文本"
    # 无 rubric finalize → 成功但 score/full_score 为 null。
    final = client.post(f"{API}/grading/sessions/{session_id}/finalize", headers=alice["headers"])
    assert final.status_code == 200, final.text
    done = final.json()
    assert done["status"] == "finalized"
    assert done["score"] is None and done["full_score"] is None
    assert done["has_rubric"] is False
    assert done["points"] == []
    _utc_iso(done["finalized_at"])

    # 2) 内联 rubric（题自带 scoring_points）→ 自动采用。
    inline = _make_question(
        client,
        form="solution",
        rubric=_inline_rubric("ip1", 8.0, "列动量守恒式"),
    )
    inline_session = _grading_session(client, alice["headers"], question_id=inline)
    assert inline_session["has_rubric"] is True
    assert inline_session["rubric_id"] is None  # 内联 rubric_id 为 null 且库中无对应细则
    assert inline_session["full_score"] == 8.0
    assert len(inline_session["points"]) == 1
    assert inline_session["points"][0]["point_id"] == "ip1"
    assert inline_session["points"][0]["max_score"] == 8.0
    assert inline_session["points"][0]["name"] == "列动量守恒式"

    # 3) rubric 绑定其他题 → 422 GRADING_RUBRIC_MISMATCH。
    other = _make_question(client, form="solution")
    bound_rubric = _make_rubric(client, alice["headers"], question_id=inline, points=[("rp1", 5)])
    _assert_error(
        client.post(
            f"{API}/grading/sessions",
            headers=alice["headers"],
            json={"question_id": other, "rubric_id": bound_rubric},
        ),
        422,
        "GRADING_RUBRIC_MISMATCH",
    )
    # 不存在的 rubric / asset / question。
    _assert_error(
        client.post(
            f"{API}/grading/sessions",
            headers=alice["headers"],
            json={"question_id": other, "rubric_id": "rb_missing"},
        ),
        404,
        "RUBRIC_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{API}/grading/sessions",
            headers=alice["headers"],
            json={"question_id": other, "asset_id": "asset_missing"},
        ),
        404,
        "ASSET_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{API}/grading/sessions",
            headers=alice["headers"],
            json={"question_id": "q_missing"},
        ),
        404,
        "QUESTION_NOT_FOUND",
    )
    # 4) 通用 rubric（question_id=null）可用于任意题。
    generic = _make_rubric(
        client, alice["headers"], question_id=None, points=[("g1", 2), ("g2", 3)]
    )
    generic_session = _grading_session(
        client, alice["headers"], question_id=other, rubric_id=generic
    )
    assert generic_session["has_rubric"] is True
    assert generic_session["rubric_id"] == generic
    assert generic_session["full_score"] == 5.0
    assert [p["point_id"] for p in generic_session["points"]] == ["g1", "g2"]
    # 未定稿写回 → 409 GRADING_NOT_FINALIZED。
    _assert_error(
        client.post(
            f"{API}/grading/sessions/{generic_session['id']}/writeback",
            headers=alice["headers"],
        ),
        409,
        "GRADING_NOT_FINALIZED",
    )
    assert (
        _fetchall(env, "SELECT COUNT(*) AS n FROM echo_items WHERE user_id = ?", (alice["id"],))[0][
            "n"
        ]
        == 0
    )


def test_grading_writeback_idempotent(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """批阅定稿写回回响：source=grading；重复写回幂等；默认错因取摘要；dropped 后可重新写回。"""
    qid = _make_question(client, form="solution")
    rubric_id = _make_rubric(client, alice["headers"], question_id=qid, points=[("p1", 10)])
    session = _grading_session(client, alice["headers"], question_id=qid, rubric_id=rubric_id)
    session_id = session["id"]
    client.post(
        f"{API}/grading/sessions/{session_id}/points/p1",
        headers=alice["headers"],
        json={"awarded_score": 6, "note": "部分正确"},
    )
    client.patch(
        f"{API}/grading/sessions/{session_id}",
        headers=alice["headers"],
        json={"summary": {"error_categories": ["审题不清", "公式错"], "suggested_solution": "x"}},
    )
    client.post(f"{API}/grading/sessions/{session_id}/finalize", headers=alice["headers"])

    first = client.post(
        f"{API}/grading/sessions/{session_id}/writeback",
        headers=alice["headers"],
        json={"reason": "批阅错因：公式错"},
    )
    assert first.status_code == 200, first.text
    wb = first.json()
    assert wb["session_id"] == session_id
    assert wb["created"] is True
    assert wb["already_written"] is False
    echo_item = wb["echo_item"]
    assert wb["echo_item_id"] == echo_item["id"]
    assert echo_item["question_id"] == qid
    assert echo_item["source"] == "grading"
    assert echo_item["reason"] == "批阅错因：公式错"
    assert echo_item["stage"] == 1 and echo_item["status"] == "pending"

    # 幂等：再次写回返回同一条目，不重复建。
    second = client.post(f"{API}/grading/sessions/{session_id}/writeback", headers=alice["headers"])
    assert second.status_code == 200, second.text
    wb2 = second.json()
    assert wb2["echo_item_id"] == echo_item["id"]
    assert wb2["created"] is False
    assert wb2["already_written"] is True
    assert wb2["echo_item"] == echo_item
    items = client.get(f"{API}/echo/items", headers=alice["headers"]).json()["items"]
    assert [row["id"] for row in items] == [echo_item["id"]]
    session_after = client.get(
        f"{API}/grading/sessions/{session_id}", headers=alice["headers"]
    ).json()
    assert session_after["echo_item_id"] == echo_item["id"]
    assert _utc_iso(session_after["writeback_at"]).tzinfo is not None

    # 回响被 dropped 后再次写回 → 重新建 active 条目并更新关联。
    client.patch(
        f"{API}/echo/items/{echo_item['id']}",
        headers=alice["headers"],
        json={"status": "dropped"},
    )
    third = client.post(f"{API}/grading/sessions/{session_id}/writeback", headers=alice["headers"])
    assert third.status_code == 200, third.text
    wb3 = third.json()
    assert wb3["already_written"] is False
    assert wb3["created"] is True
    assert wb3["echo_item_id"] != echo_item["id"]
    assert wb3["echo_item"]["status"] == "pending"
    active = client.get(
        f"{API}/echo/items", headers=alice["headers"], params={"status": "pending"}
    ).json()["items"]
    assert [row["id"] for row in active] == [wb3["echo_item_id"]]

    # 默认 reason：取摘要 error_categories 拼接。
    q2 = _make_question(client, form="solution")
    rubric2 = _make_rubric(client, alice["headers"], question_id=q2, points=[("p1", 5)])
    s2 = _grading_session(client, alice["headers"], question_id=q2, rubric_id=rubric2)
    client.post(
        f"{API}/grading/sessions/{s2['id']}/points/p1",
        headers=alice["headers"],
        json={"status": "miss"},
    )
    client.patch(
        f"{API}/grading/sessions/{s2['id']}",
        headers=alice["headers"],
        json={"summary": {"error_categories": ["审题不清", "公式错"]}},
    )
    client.post(f"{API}/grading/sessions/{s2['id']}/finalize", headers=alice["headers"])
    wb_default = client.post(
        f"{API}/grading/sessions/{s2['id']}/writeback", headers=alice["headers"]
    )
    assert wb_default.status_code == 200, wb_default.text
    assert wb_default.json()["echo_item"]["reason"] == "错因：审题不清、公式错"

    # 已存在 manual active 回响时写回：不重复建，created=false、already_written=false。
    q3 = _make_question(client, form="solution")
    manual_item = client.post(
        f"{API}/echo/items", headers=alice["headers"], json={"question_id": q3}
    ).json()["item"]
    s3 = _grading_session(client, alice["headers"], question_id=q3)
    client.post(f"{API}/grading/sessions/{s3['id']}/finalize", headers=alice["headers"])
    wb3b = client.post(f"{API}/grading/sessions/{s3['id']}/writeback", headers=alice["headers"])
    assert wb3b.status_code == 200, wb3b.text
    assert wb3b.json()["echo_item_id"] == manual_item["id"]
    assert wb3b.json()["created"] is False
    assert wb3b.json()["already_written"] is False
    rows = _fetchall(
        env,
        "SELECT COUNT(*) AS n FROM echo_items WHERE user_id = ? AND question_id = ? "
        "AND status <> 'dropped'",
        (alice["id"], q3),
    )
    assert rows[0]["n"] == 1


def test_grading_owner_isolation_and_listing(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """批阅会话按账号隔离（403/404）；列表过滤与分页。"""
    qid = _make_question(client, form="solution")
    rubric_id = _make_rubric(client, alice["headers"], question_id=qid, points=[("p1", 10)])
    s1 = _grading_session(client, alice["headers"], question_id=qid, rubric_id=rubric_id)
    s2 = _grading_session(client, alice["headers"], question_id=qid)
    bob_s = _grading_session(client, bob["headers"], question_id=qid)
    _assert_error(
        client.get(f"{API}/grading/sessions/{s1['id']}", headers=bob["headers"]),
        403,
        "GRADING_FORBIDDEN",
    )
    _assert_error(
        client.patch(
            f"{API}/grading/sessions/{s1['id']}",
            headers=bob["headers"],
            json={"recognized_text": "x"},
        ),
        403,
        "GRADING_FORBIDDEN",
    )
    _assert_error(
        client.post(
            f"{API}/grading/sessions/{s1['id']}/points/p1",
            headers=bob["headers"],
            json={"status": "miss"},
        ),
        403,
        "GRADING_FORBIDDEN",
    )
    _assert_error(
        client.post(f"{API}/grading/sessions/{s1['id']}/finalize", headers=bob["headers"]),
        403,
        "GRADING_FORBIDDEN",
    )
    _assert_error(
        client.post(f"{API}/grading/sessions/{s1['id']}/writeback", headers=bob["headers"]),
        403,
        "GRADING_FORBIDDEN",
    )
    _assert_error(
        client.get(f"{API}/grading/sessions/gs_missing", headers=alice["headers"]),
        404,
        "GRADING_SESSION_NOT_FOUND",
    )
    _assert_error(
        client.post(f"{API}/grading/sessions/gs_missing/finalize", headers=alice["headers"]),
        404,
        "GRADING_SESSION_NOT_FOUND",
    )

    # 列表：只本人；id 升序分页；question_id/status 过滤。
    bob_list = client.get(f"{API}/grading/sessions", headers=bob["headers"]).json()
    assert [row["id"] for row in bob_list["items"]] == [bob_s["id"]]
    collected: list[str] = []
    cursor: str | None = None
    for _ in range(5):
        params: dict[str, Any] = {"limit": 1}
        if cursor:
            params["cursor"] = cursor
        page = client.get(f"{API}/grading/sessions", headers=alice["headers"], params=params).json()
        collected.extend(row["id"] for row in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert collected == sorted([s1["id"], s2["id"]])
    by_question = client.get(
        f"{API}/grading/sessions",
        headers=alice["headers"],
        params={"question_id": qid},
    ).json()
    assert len(by_question["items"]) == 2
    none = client.get(
        f"{API}/grading/sessions",
        headers=alice["headers"],
        params={"question_id": "q_other"},
    ).json()
    assert none["items"] == []
    # 定稿 s1 后按 status 过滤。
    client.post(
        f"{API}/grading/sessions/{s1['id']}/points/p1",
        headers=alice["headers"],
        json={"status": "miss"},
    )
    client.post(f"{API}/grading/sessions/{s1['id']}/finalize", headers=alice["headers"])
    finalized = client.get(
        f"{API}/grading/sessions", headers=alice["headers"], params={"status": "finalized"}
    ).json()
    assert [row["id"] for row in finalized["items"]] == [s1["id"]]
    drafts = client.get(
        f"{API}/grading/sessions", headers=alice["headers"], params={"status": "draft"}
    ).json()
    assert [row["id"] for row in drafts["items"]] == [s2["id"]]
    _assert_error(
        client.get(f"{API}/grading/sessions", headers=alice["headers"], params={"status": "bogus"}),
        422,
        "VALIDATION_ERROR",
    )


# ---------------------------------------------------------------------------
# 卷轴工坊：选题单 / 组卷
# ---------------------------------------------------------------------------


def _sheet(client: TestClient, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    """创建选题单并返回 JSON。"""
    response = client.post(f"{API}/selection-sheets", headers=headers, json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def test_selection_sheet_crud_and_isolation(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """选题单 CRUD：默认标题、PATCH 校验、DELETE 级联、按账号隔离（403/404）。"""
    created = _sheet(client, alice["headers"])
    assert _SHEET_ID_RE.match(created["id"])
    assert created["title"] == "未命名选题单"
    assert created["status"] == "draft"
    assert created["item_count"] == 0
    _utc_iso(created["created_at"])
    _utc_iso(created["updated_at"])
    assert set(created) == {
        "id",
        "title",
        "status",
        "created_at",
        "updated_at",
        "item_count",
    }
    titled = _sheet(client, alice["headers"], title="动量专题卷")
    assert titled["title"] == "动量专题卷"
    _assert_error(
        client.post(f"{API}/selection-sheets", headers=alice["headers"], json={"title": ""}),
        422,
        "VALIDATION_ERROR",
    )

    # 列表只本人、id 升序。
    listed = client.get(f"{API}/selection-sheets", headers=alice["headers"]).json()
    assert [row["id"] for row in listed["items"]] == sorted([created["id"], titled["id"]])
    assert listed["next_cursor"] is None
    bob_list = client.get(f"{API}/selection-sheets", headers=bob["headers"]).json()
    assert bob_list == {"items": [], "next_cursor": None, "total": 0}

    # PATCH：标题/状态；空 400；显式 null 422；未知字段 422。
    patched = client.patch(
        f"{API}/selection-sheets/{created['id']}",
        headers=alice["headers"],
        json={"title": "改名后的卷", "status": "assembled"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "改名后的卷"
    assert patched.json()["status"] == "assembled"
    assert patched.json()["item_count"] == 0
    _assert_error(
        client.patch(f"{API}/selection-sheets/{created['id']}", headers=alice["headers"], json={}),
        400,
        "EMPTY_UPDATE",
    )
    _assert_error(
        client.patch(
            f"{API}/selection-sheets/{created['id']}",
            headers=alice["headers"],
            json={"title": None},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(
            f"{API}/selection-sheets/{created['id']}",
            headers=alice["headers"],
            json={"status": "bogus"},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.patch(
            f"{API}/selection-sheets/{created['id']}",
            headers=alice["headers"],
            json={"user_id": alice["id"]},
        ),
        422,
        "VALIDATION_ERROR",
    )
    archived = client.patch(
        f"{API}/selection-sheets/{created['id']}",
        headers=alice["headers"],
        json={"status": "archived"},
    )
    assert archived.status_code == 200 and archived.json()["status"] == "archived"

    # 隔离：bob 读/改/删/加条目/组卷 alice 的选题单 → 403。
    sid = titled["id"]
    _assert_error(
        client.get(f"{API}/selection-sheets/{sid}", headers=bob["headers"]),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.patch(f"{API}/selection-sheets/{sid}", headers=bob["headers"], json={"title": "x"}),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.delete(f"{API}/selection-sheets/{sid}", headers=bob["headers"]),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.post(
            f"{API}/selection-sheets/{sid}/items",
            headers=bob["headers"],
            json={"question_id": "q_x"},
        ),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.delete(f"{API}/selection-sheets/{sid}/items/q_x", headers=bob["headers"]),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.post(f"{API}/selection-sheets/{sid}/assemble", headers=bob["headers"]),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.get(f"{API}/selection-sheets/ss_missing", headers=alice["headers"]),
        404,
        "SELECTION_SHEET_NOT_FOUND",
    )

    # 删除：204、再次删除 404、条目级联删除。
    qid = _make_question(client)
    added = client.post(
        f"{API}/selection-sheets/{sid}/items",
        headers=alice["headers"],
        json={"question_id": qid},
    )
    assert added.status_code == 200, added.text
    assert added.json()["item_count"] == 1
    deleted = client.delete(f"{API}/selection-sheets/{sid}", headers=alice["headers"])
    assert deleted.status_code == 204 and deleted.content == b""
    _assert_error(
        client.get(f"{API}/selection-sheets/{sid}", headers=alice["headers"]),
        404,
        "SELECTION_SHEET_NOT_FOUND",
    )
    _assert_error(
        client.delete(f"{API}/selection-sheets/{sid}", headers=alice["headers"]),
        404,
        "SELECTION_SHEET_NOT_FOUND",
    )
    rows = _fetchall(
        env, "SELECT COUNT(*) AS n FROM selection_sheet_items WHERE sheet_id = ?", (sid,)
    )
    assert rows[0]["n"] == 0
    # 题目本身不受删除影响。
    assert client.get(f"{API}/questions/{qid}").status_code == 200


def test_selection_sheet_items_order_and_idempotent(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """选题单条目：幂等加入、可选插入位置、移除后顺序压缩、题目不存在 404、按账号隔离。"""
    sheet = _sheet(client, alice["headers"], title="条目顺序测试")
    sheet_id = sheet["id"]
    qs = [_make_question(client) for _ in range(4)]
    q1, q2, q3, q4 = qs

    def add(qid: str, **extra: Any) -> dict[str, Any]:
        response = client.post(
            f"{API}/selection-sheets/{sheet_id}/items",
            headers=alice["headers"],
            json={"question_id": qid, **extra},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def orders(detail: dict[str, Any]) -> list[tuple[str, int]]:
        return [(item["question_id"], item["order"]) for item in detail["items"]]

    detail = add(q1)
    assert detail["item_count"] == 1
    assert orders(detail) == [(q1, 1)]
    item = detail["items"][0]
    assert item["added_at"] and _utc_iso(item["added_at"])
    assert item["question"]["id"] == q1
    assert "answer" not in item["question"]
    assert item["question"]["estimated_score"] == 5.0  # choice 默认 5 分
    # 幂等：重复加入返回已有条目，不改顺序、不新增。
    again = add(q1, order=1)
    assert orders(again) == [(q1, 1)] and again["item_count"] == 1
    detail = add(q2)
    assert orders(detail) == [(q1, 1), (q2, 2)]
    # 插入到首位：q3 order=1 → q1/q2 后移。
    detail = add(q3, order=1)
    assert orders(detail) == [(q3, 1), (q1, 2), (q2, 3)]
    # order 超出范围钳制到末尾。
    detail = add(q4, order=99)
    assert orders(detail) == [(q3, 1), (q1, 2), (q2, 3), (q4, 4)]
    assert detail["item_count"] == 4
    # order 小于 1 被模型拒绝 422。
    _assert_error(
        client.post(
            f"{API}/selection-sheets/{sheet_id}/items",
            headers=alice["headers"],
            json={"question_id": q1, "order": 0},
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/selection-sheets/{sheet_id}/items",
            headers=alice["headers"],
            json={"question_id": "q_missing"},
        ),
        404,
        "QUESTION_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{API}/selection-sheets/{sheet_id}/items",
            headers=bob["headers"],
            json={"question_id": q1},
        ),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )

    # 移除 q3（order 1）→ 后续顺序压缩为 1..3。
    removed = client.delete(
        f"{API}/selection-sheets/{sheet_id}/items/{q3}", headers=alice["headers"]
    )
    assert removed.status_code == 204 and removed.content == b""
    detail = client.get(f"{API}/selection-sheets/{sheet_id}", headers=alice["headers"]).json()
    assert orders(detail) == [(q1, 1), (q2, 2), (q4, 3)]
    assert detail["item_count"] == 3
    # 移除中间项 q2 → q4 前移。
    client.delete(f"{API}/selection-sheets/{sheet_id}/items/{q2}", headers=alice["headers"])
    detail = client.get(f"{API}/selection-sheets/{sheet_id}", headers=alice["headers"]).json()
    assert orders(detail) == [(q1, 1), (q4, 2)]
    # 移除不存在条目 → 404 SELECTION_ITEM_NOT_FOUND。
    _assert_error(
        client.delete(f"{API}/selection-sheets/{sheet_id}/items/{q2}", headers=alice["headers"]),
        404,
        "SELECTION_ITEM_NOT_FOUND",
    )
    # bob 移除 alice 的条目 → 403（不删数据）。
    _assert_error(
        client.delete(f"{API}/selection-sheets/{sheet_id}/items/{q1}", headers=bob["headers"]),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    detail = client.get(f"{API}/selection-sheets/{sheet_id}", headers=alice["headers"]).json()
    assert orders(detail) == [(q1, 1), (q4, 2)]
    # 删除后条目仍可重新加入（追加末尾）。
    detail = add(q3)
    assert orders(detail) == [(q1, 1), (q4, 2), (q3, 3)]


def test_selection_sheet_assemble_groups_and_score(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """组卷：按知识点/题型/难度分组（label 查名称、未分类）、题量、总分估计；只读不改状态。"""
    kp1 = _make_knowledge_node(client, "自建知识点：动量守恒")
    kp2 = _make_knowledge_node(client, "自建知识点：机械能")
    q1 = _make_question(
        client,
        form="choice",
        difficulty="basic",
        knowledge_points=[kp1],
        question_types=["qt-custom-a"],
        rubric=_inline_rubric("a1", 8.0),
    )
    q2 = _make_question(
        client,
        form="solution",
        difficulty="medium",
        knowledge_points=[kp1, kp2],
        question_types=["qt-custom-b"],
    )
    q3 = _make_question(client, form="fill_blank", difficulty="basic")

    sheet = _sheet(client, alice["headers"], title="组卷测试")
    sheet_id = sheet["id"]
    for qid in (q1, q2, q3):
        r = client.post(
            f"{API}/selection-sheets/{sheet_id}/items",
            headers=alice["headers"],
            json={"question_id": qid},
        )
        assert r.status_code == 200, r.text

    assembled = client.post(f"{API}/selection-sheets/{sheet_id}/assemble", headers=alice["headers"])
    assert assembled.status_code == 200, assembled.text
    data = assembled.json()
    assert data["sheet_id"] == sheet_id
    assert data["title"] == "组卷测试"
    assert data["question_count"] == 3
    # 8（内联细则总分）+ 10（solution 默认）+ 5（fill_blank 默认）= 23。
    assert data["estimated_total_score"] == 23.0
    assert [(q["id"], q["order"], q["estimated_score"]) for q in data["questions"]] == [
        (q1, 1, 8.0),
        (q2, 2, 10.0),
        (q3, 3, 5.0),
    ]
    assert data["questions"][1]["knowledge_points"] == [kp1, kp2]
    assert data["questions"][0]["question_types"] == ["qt-custom-a"]

    groups = data["groups"]
    kp_groups = {g["key"]: g for g in groups["by_knowledge_point"]}
    assert set(kp_groups) == {kp1, kp2, "unclassified"}
    assert kp_groups[kp1] == {
        "key": kp1,
        "label": "自建知识点：动量守恒",
        "question_ids": [q1, q2],
        "count": 2,
        "estimated_score": 18.0,
    }
    assert kp_groups[kp2]["question_ids"] == [q2]
    assert kp_groups[kp2]["label"] == "自建知识点：机械能"
    assert kp_groups[kp2]["count"] == 1
    assert kp_groups[kp2]["estimated_score"] == 10.0
    assert kp_groups["unclassified"] == {
        "key": "unclassified",
        "label": "未分类",
        "question_ids": [q3],
        "count": 1,
        "estimated_score": 5.0,
    }
    # 分组按 key 升序。
    assert [g["key"] for g in groups["by_knowledge_point"]] == sorted(kp_groups)

    qt_groups = {g["key"]: g for g in groups["by_question_type"]}
    assert set(qt_groups) == {"qt-custom-a", "qt-custom-b", "unclassified"}
    assert qt_groups["qt-custom-a"]["question_ids"] == [q1]
    assert qt_groups["qt-custom-a"]["label"] == "qt-custom-a"  # 不存在的题型卡：label 回退 key
    assert qt_groups["qt-custom-b"]["question_ids"] == [q2]
    assert qt_groups["qt-custom-b"]["count"] == 1
    assert qt_groups["qt-custom-b"]["estimated_score"] == 10.0
    assert qt_groups["unclassified"]["question_ids"] == [q3]

    diff_groups = {g["key"]: g for g in groups["by_difficulty"]}
    assert diff_groups["basic"] == {
        "key": "basic",
        "label": "基础",
        "question_ids": [q1, q3],
        "count": 2,
        "estimated_score": 13.0,
    }
    assert diff_groups["medium"] == {
        "key": "medium",
        "label": "中档",
        "question_ids": [q2],
        "count": 1,
        "estimated_score": 10.0,
    }

    # 组卷只读：不改选题单状态与条目。
    sheet_after = client.get(f"{API}/selection-sheets/{sheet_id}", headers=alice["headers"]).json()
    assert sheet_after["status"] == "draft"
    assert sheet_after["item_count"] == 3
    # 重复组卷结果一致。
    again = client.post(f"{API}/selection-sheets/{sheet_id}/assemble", headers=alice["headers"])
    assert again.json() == data

    # 空选题单：0 题、空分组、0 分。
    empty = _sheet(client, alice["headers"])
    empty_result = client.post(
        f"{API}/selection-sheets/{empty['id']}/assemble", headers=alice["headers"]
    )
    assert empty_result.status_code == 200, empty_result.text
    assert empty_result.json() == {
        "sheet_id": empty["id"],
        "title": "未命名选题单",
        "question_count": 0,
        "estimated_total_score": 0.0,
        "groups": {
            "by_knowledge_point": [],
            "by_question_type": [],
            "by_difficulty": [],
        },
        "questions": [],
    }
    # 隔离与不存在。
    _assert_error(
        client.post(f"{API}/selection-sheets/{sheet_id}/assemble", headers=bob["headers"]),
        403,
        "SELECTION_SHEET_FORBIDDEN",
    )
    _assert_error(
        client.post(f"{API}/selection-sheets/ss_missing/assemble", headers=alice["headers"]),
        404,
        "SELECTION_SHEET_NOT_FOUND",
    )


# ---------------------------------------------------------------------------
# 新题型落库
# ---------------------------------------------------------------------------


def _nqt_body(source_ids: list[str], **overrides: Any) -> dict[str, Any]:
    """构造新题型创建请求体（自建示例）。"""
    body: dict[str, Any] = {
        "title": "自建新题型：情境建模",
        "chapter": "ch1",
        "category": "新情境",
        "source_question_ids": source_ids,
        "new_where": "以真实情境包装动量守恒。",
        "test_what": "考查守恒条件与过程分析。",
        "how_to_solve": "先选系统，再判守恒，最后列式。",
        "related_question_type_ids": [],
        "sources": ["src-self-1"],
    }
    body.update(overrides)
    return body


def test_new_question_types_public_read_and_create(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """新题型：公开读、Bearer 写草稿、status 固定 draft、引用校验、默认 ai_info、审计留痕。"""
    approved_q1 = _make_approved(client, env, form="choice")
    approved_q2 = _make_approved(client, env, form="choice")
    draft_q = _make_question(client, form="choice")
    approved_qt = _make_approved_question_type(client, env, alice["headers"])

    # 公开读（匿名）。
    assert client.get(f"{API}/new-question-types").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    _assert_error(
        client.get(f"{API}/new-question-types/nqt_missing"), 404, "NEW_QUESTION_TYPE_NOT_FOUND"
    )

    created = client.post(
        f"{API}/new-question-types",
        headers=alice["headers"],
        json=_nqt_body(
            [approved_q1, approved_q2],
            related_question_type_ids=[approved_qt],
        ),
    )
    assert created.status_code == 201, created.text
    data = created.json()
    assert _NQT_ID_RE.match(data["id"])
    assert data["title"] == "自建新题型：情境建模"
    assert data["chapter"] == "ch1"
    assert data["category"] == "新情境"
    assert data["source_question_ids"] == [approved_q1, approved_q2]
    assert data["new_where"] == "以真实情境包装动量守恒。"
    assert data["test_what"] == "考查守恒条件与过程分析。"
    assert data["how_to_solve"] == "先选系统，再判守恒，最后列式。"
    assert data["related_question_type_ids"] == [approved_qt]
    assert data["sources"] == ["src-self-1"]
    assert data["status"] == "draft"
    assert data["version"] == 1
    assert data["ai_info"] == {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }
    _utc_iso(data["created_at"])
    assert data["created_at"] == data["updated_at"]
    assert "created_by" not in data

    # 草稿不公开：匿名与未创建者读不到（列表不含、详情 404），创建者本人可读自己的草稿。
    anonymous_list = client.get(f"{API}/new-question-types")
    assert anonymous_list.status_code == 200, anonymous_list.text
    assert anonymous_list.json() == {"items": [], "next_cursor": None, "total": 0}
    _assert_error(
        client.get(f"{API}/new-question-types/{data['id']}"),
        404,
        "NEW_QUESTION_TYPE_NOT_FOUND",
    )
    own_detail = client.get(f"{API}/new-question-types/{data['id']}", headers=alice["headers"])
    assert own_detail.status_code == 200 and own_detail.json() == data
    own_list = client.get(f"{API}/new-question-types", headers=alice["headers"]).json()
    assert [row["id"] for row in own_list["items"]] == [data["id"]]
    assert own_list["total"] == 1

    # member 也可创建草稿（与 s3_content 一致）。
    bob_created = client.post(
        f"{API}/new-question-types",
        headers=bob["headers"],
        json=_nqt_body([approved_q1], title="自建新题型：member 草稿", chapter=None, category=None),
    )
    assert bob_created.status_code == 201, bob_created.text
    assert bob_created.json()["chapter"] is None and bob_created.json()["category"] is None
    assert bob_created.json()["status"] == "draft"

    # 请求校验与引用校验。
    _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved_q1], status="approved"),
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved_q1], id="nqt_hack"),
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved_q1], version=9),
        ),
        422,
        "VALIDATION_ERROR",
    )
    bad = _nqt_body([approved_q1])
    bad.pop("title")
    _assert_error(
        client.post(f"{API}/new-question-types", headers=alice["headers"], json=bad),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved_q1], title=""),
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved_q1], new_where=""),
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([]),
        ),
        422,
        "VALIDATION_ERROR",
    )
    error = _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([draft_q]),
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert error["details"] == {"field": "source_question_ids"}
    error = _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body(["q_missing"]),
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert error["details"] == {"field": "source_question_ids"}
    error = _assert_error(
        client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved_q1], related_question_type_ids=["qt_missing"]),
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert error["details"] == {"field": "related_question_type_ids"}
    # 失败不落库：仅 2 条（alice + bob）。
    rows = _fetchall(env, "SELECT COUNT(*) AS n FROM new_question_types")
    assert rows[0]["n"] == 2
    # 审计：create_new_question_type 两条，target_type='new_question_type'，submitted_by 正确。
    audits = _fetchall(
        env,
        "SELECT target_type, target_id, action, submitted_by, decision, target_version "
        "FROM audit_logs WHERE action = 'create_new_question_type' ORDER BY created_at",
    )
    assert len(audits) == 2
    assert {row["submitted_by"] for row in audits} == {alice["id"], bob["id"]}
    assert {row["target_id"] for row in audits} == {data["id"], bob_created.json()["id"]}
    for row in audits:
        assert row["target_type"] == "new_question_type"
        assert row["decision"] == "not_applicable"
        assert row["target_version"] == 1


def test_new_question_types_patch_status_gate_and_audit(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """新题型 PATCH：字段替换、version 递增、引用校验回滚、可编辑状态门禁、审计、列表过滤。"""
    approved_q = _make_approved(client, env, form="choice")
    draft_q = _make_question(client, form="choice")
    approved_qt = _make_approved_question_type(client, env, alice["headers"])
    created = client.post(
        f"{API}/new-question-types",
        headers=alice["headers"],
        json=_nqt_body([approved_q], related_question_type_ids=[approved_qt]),
    ).json()
    nqt_id = created["id"]

    patched = client.patch(
        f"{API}/new-question-types/{nqt_id}",
        headers=alice["headers"],
        json={
            "title": "改后的标题",
            "chapter": None,
            "category": "建模",
            "new_where": "改后的新在哪",
            "how_to_solve": "改后的怎么做",
        },
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()
    assert updated["title"] == "改后的标题"
    assert updated["chapter"] is None
    assert updated["category"] == "建模"
    assert updated["new_where"] == "改后的新在哪"
    assert updated["how_to_solve"] == "改后的怎么做"
    assert updated["test_what"] == created["test_what"]  # 未提供字段不变
    assert updated["source_question_ids"] == [approved_q]
    assert updated["related_question_type_ids"] == [approved_qt]
    assert updated["version"] == 2
    assert updated["status"] == "draft"
    assert _utc_iso(updated["updated_at"]) >= _utc_iso(created["updated_at"])

    # 空 PATCH 400；显式 null 不可空字段 422；未知字段 422；空列表 422。
    _assert_error(
        client.patch(f"{API}/new-question-types/{nqt_id}", headers=alice["headers"], json={}),
        400,
        "EMPTY_UPDATE",
    )
    for bad_body in (
        {"title": None},
        {"new_where": None},
        {"source_question_ids": None},
        {"source_question_ids": []},
        {"ai_info": None},
        {"status": "approved"},
        {"version": 5},
        {"id": "nqt_hack"},
        {"title": ""},
        {"test_what": "x" * 5001},
    ):
        _assert_error(
            client.patch(
                f"{API}/new-question-types/{nqt_id}", headers=alice["headers"], json=bad_body
            ),
            422,
            "VALIDATION_ERROR",
        )
    _assert_error(
        client.patch(
            f"{API}/new-question-types/nqt_missing",
            headers=alice["headers"],
            json={"title": "x"},
        ),
        404,
        "NEW_QUESTION_TYPE_NOT_FOUND",
    )

    # 引用校验失败 → 422 且整体回滚（version/title 不变）。
    error = _assert_error(
        client.patch(
            f"{API}/new-question-types/{nqt_id}",
            headers=alice["headers"],
            json={"title": "不应写入", "source_question_ids": [draft_q]},
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert error["details"] == {"field": "source_question_ids"}
    unchanged = client.get(f"{API}/new-question-types/{nqt_id}", headers=alice["headers"]).json()
    assert unchanged["version"] == 2
    assert unchanged["title"] == "改后的标题"
    error = _assert_error(
        client.patch(
            f"{API}/new-question-types/{nqt_id}",
            headers=alice["headers"],
            json={"related_question_type_ids": ["qt_missing"]},
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert error["details"] == {"field": "related_question_type_ids"}

    # 状态门禁：pending_review/approved/archived 不可改（409 CONTENT_NOT_EDITABLE）；rejected 可改。
    for locked in ("pending_review", "approved", "approved_with_changes", "archived"):
        _execute(env, "UPDATE new_question_types SET status = ? WHERE id = ?", (locked, nqt_id))
        error = _assert_error(
            client.patch(
                f"{API}/new-question-types/{nqt_id}",
                headers=alice["headers"],
                json={"title": "锁定后不应写入"},
            ),
            409,
            "CONTENT_NOT_EDITABLE",
        )
        assert error["details"] == {"target_type": "new_question_type", "status": locked}
        row = _fetchall(
            env, "SELECT title, version FROM new_question_types WHERE id = ?", (nqt_id,)
        )
        assert row[0]["title"] == "改后的标题" and row[0]["version"] == 2

    _execute(env, "UPDATE new_question_types SET status = 'rejected' WHERE id = ?", (nqt_id,))
    rejected = client.patch(
        f"{API}/new-question-types/{nqt_id}",
        headers=alice["headers"],
        json={"test_what": "驳回后修订"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["version"] == 3
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["test_what"] == "驳回后修订"

    # 审计：2 次成功更新（version 2、3），失败不写。
    audits = _fetchall(
        env,
        "SELECT action, target_type, target_id, submitted_by, details, target_version "
        "FROM audit_logs WHERE action = 'update_new_question_type' AND target_id = ? "
        "ORDER BY target_version",
        (nqt_id,),
    )
    assert [row["target_version"] for row in audits] == [2, 3]
    assert all(row["target_type"] == "new_question_type" for row in audits)
    assert all(row["submitted_by"] == alice["id"] for row in audits)
    first_details = json.loads(audits[0]["details"])
    assert first_details["target"] == "new_question_type"
    assert first_details["from_version"] == 1
    assert "title" in first_details["changed_fields"]

    # 列表过滤（status/chapter/category）与分页：管理员（alice）可见全部状态（含 draft）。
    _execute(env, "UPDATE new_question_types SET status = 'draft' WHERE id = ?", (nqt_id,))
    second = client.post(
        f"{API}/new-question-types",
        headers=alice["headers"],
        json=_nqt_body([approved_q], title="另一条", chapter="ch2", category="开放性"),
    ).json()
    _execute(env, "UPDATE new_question_types SET status = 'approved' WHERE id = ?", (second["id"],))
    by_status = client.get(
        f"{API}/new-question-types", params={"status": "approved"}, headers=alice["headers"]
    ).json()
    assert [row["id"] for row in by_status["items"]] == [second["id"]]
    assert by_status["total"] == 1
    by_chapter = client.get(
        f"{API}/new-question-types", params={"chapter": "ch2"}, headers=alice["headers"]
    ).json()
    assert [row["id"] for row in by_chapter["items"]] == [second["id"]]
    no_chapter = client.get(
        f"{API}/new-question-types", params={"chapter": "ch1"}, headers=alice["headers"]
    ).json()
    assert no_chapter["items"] == []  # 第一条的 chapter 已被 PATCH 清空
    by_category = client.get(
        f"{API}/new-question-types", params={"category": "开放性"}, headers=alice["headers"]
    ).json()
    assert [row["id"] for row in by_category["items"]] == [second["id"]]
    # 匿名只见 approved 的第二条；管理员按 limit=1 逐页取到两条，total 恒为 2（全量计数）。
    anon_page = client.get(f"{API}/new-question-types", params={"limit": 1}).json()
    assert [row["id"] for row in anon_page["items"]] == [second["id"]]
    assert anon_page["next_cursor"] is None and anon_page["total"] == 1
    page1 = client.get(
        f"{API}/new-question-types", params={"limit": 1}, headers=alice["headers"]
    ).json()
    assert len(page1["items"]) == 1 and page1["next_cursor"] == page1["items"][0]["id"]
    assert page1["total"] == 2
    page2 = client.get(
        f"{API}/new-question-types",
        params={"limit": 1, "cursor": page1["next_cursor"]},
        headers=alice["headers"],
    ).json()
    assert len(page2["items"]) == 1 and page2["next_cursor"] is None
    assert page2["total"] == 2
    assert [page1["items"][0]["id"], page2["items"][0]["id"]] == sorted([nqt_id, second["id"]])
    _assert_error(
        client.get(f"{API}/new-question-types", params={"status": "bogus"}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.get(f"{API}/new-question-types", params={"limit": 0}),
        422,
        "VALIDATION_ERROR",
    )


def test_new_question_types_visibility_by_role_and_status(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """新题型读可见性：非公开状态匿名/普通用户不可见；创建者见本人草稿；管理员见全部。"""
    carol = _account(client, "s3d_carol")
    assert carol["role"] == "member"
    approved_q = _make_approved(client, env, form="choice")

    def create_nqt(headers: dict[str, str], title: str) -> str:
        response = client.post(
            f"{API}/new-question-types",
            headers=headers,
            json=_nqt_body([approved_q], title=title),
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    nqt_bob = create_nqt(bob["headers"], "bob 的草稿")
    nqt_alice = create_nqt(alice["headers"], "alice 的草稿")

    def listed_ids(
        params: dict[str, str] | None = None, headers: dict[str, str] | None = None
    ) -> tuple[list[str], int]:
        response = client.get(
            f"{API}/new-question-types", params=params or {}, headers=headers or {}
        )
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return [str(row["id"]) for row in body["items"]], int(body["total"])

    forged = {"Authorization": "Bearer forged-token"}
    # 匿名（含带无效 Bearer 的请求，读接口不报 401）：看不到 draft；详情一律 404。
    assert listed_ids() == ([], 0)
    assert listed_ids(headers=forged) == ([], 0)
    _assert_error(
        client.get(f"{API}/new-question-types/{nqt_bob}"), 404, "NEW_QUESTION_TYPE_NOT_FOUND"
    )
    _assert_error(
        client.get(f"{API}/new-question-types/{nqt_bob}", headers=forged),
        404,
        "NEW_QUESTION_TYPE_NOT_FOUND",
    )

    # bob（member，创建者）：只见自己的草稿；看不到 alice 的草稿。
    assert listed_ids(headers=bob["headers"]) == ([nqt_bob], 1)
    assert listed_ids({"status": "draft"}, headers=bob["headers"]) == ([nqt_bob], 1)
    assert listed_ids({"status": "approved"}, headers=bob["headers"]) == ([], 0)
    assert (
        client.get(f"{API}/new-question-types/{nqt_bob}", headers=bob["headers"]).status_code == 200
    )
    _assert_error(
        client.get(f"{API}/new-question-types/{nqt_alice}", headers=bob["headers"]),
        404,
        "NEW_QUESTION_TYPE_NOT_FOUND",
    )

    # carol（member，非创建者）：两条草稿都不可见。
    assert listed_ids(headers=carol["headers"]) == ([], 0)
    _assert_error(
        client.get(f"{API}/new-question-types/{nqt_bob}", headers=carol["headers"]),
        404,
        "NEW_QUESTION_TYPE_NOT_FOUND",
    )

    # alice（admin）：可见全部状态（含 bob 的草稿）。
    both = sorted([nqt_bob, nqt_alice])
    assert listed_ids(headers=alice["headers"]) == (both, 2)
    assert listed_ids({"status": "draft"}, headers=alice["headers"]) == (both, 2)
    assert (
        client.get(f"{API}/new-question-types/{nqt_bob}", headers=alice["headers"]).status_code
        == 200
    )

    # 待审 / 驳回 / 下架：匿名、其他 member 列表不含、详情 404；创建者与管理员可见。
    for locked in ("pending_review", "rejected", "archived"):
        _execute(env, "UPDATE new_question_types SET status = ? WHERE id = ?", (locked, nqt_bob))
        assert listed_ids() == ([], 0)
        assert listed_ids({"status": locked}) == ([], 0)
        assert listed_ids(headers=carol["headers"]) == ([], 0)
        _assert_error(
            client.get(f"{API}/new-question-types/{nqt_bob}"), 404, "NEW_QUESTION_TYPE_NOT_FOUND"
        )
        assert listed_ids(headers=bob["headers"]) == ([nqt_bob], 1)
        assert listed_ids({"status": locked}, headers=bob["headers"]) == ([nqt_bob], 1)
        assert (
            client.get(f"{API}/new-question-types/{nqt_bob}", headers=bob["headers"]).status_code
            == 200
        )
        assert listed_ids(headers=alice["headers"]) == (both, 2)

    # 审核通过类状态（approved / approved_with_changes）公开可见，并可被状态过滤命中。
    for public in ("approved", "approved_with_changes"):
        _execute(env, "UPDATE new_question_types SET status = ? WHERE id = ?", (public, nqt_bob))
        assert listed_ids() == ([nqt_bob], 1)
        assert listed_ids({"status": public}) == ([nqt_bob], 1)
        assert listed_ids(headers=carol["headers"]) == ([nqt_bob], 1)
        detail = client.get(f"{API}/new-question-types/{nqt_bob}")
        assert detail.status_code == 200
        assert detail.json()["id"] == nqt_bob and detail.json()["status"] == public
        # bob 仍看不到 alice 的草稿；管理员始终看到两条。
        assert listed_ids(headers=bob["headers"]) == ([nqt_bob], 1)
        assert listed_ids(headers=alice["headers"]) == (both, 2)
    # 已非 draft 的 nqt_bob 不再出现在 draft 过滤里（bob 也看不到 alice 的 draft）。
    assert listed_ids({"status": "draft"}) == ([], 0)
    assert listed_ids({"status": "draft"}, headers=bob["headers"]) == ([], 0)
    assert listed_ids({"status": "draft"}, headers=alice["headers"]) == ([nqt_alice], 1)


def test_list_total_is_full_count_not_page_size(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """五个列表接口的 total 是满足过滤条件的 COUNT(*)（不受 limit/cursor 影响），不是页内条数。"""
    approved = [_make_approved(client, env, form="choice") for _ in range(3)]

    # 回响：3 条（2 pending + 1 doing）。
    echo_ids: list[str] = []
    for qid in approved:
        response = client.post(
            f"{API}/echo/items", headers=alice["headers"], json={"question_id": qid}
        )
        assert response.status_code == 200, response.text
        echo_ids.append(str(response.json()["item"]["id"]))
    # 把第二题对应的回响置 doing（回响 id 随机，按题目 ID 定位）。
    echo_items = client.get(
        f"{API}/echo/items", headers=alice["headers"], params={"limit": 200}
    ).json()["items"]
    doing_item = next(row for row in echo_items if row["question_id"] == approved[1])
    doing_id = str(doing_item["id"])
    assert (
        client.patch(
            f"{API}/echo/items/{doing_id}", headers=alice["headers"], json={"status": "doing"}
        ).status_code
        == 200
    )
    echo_page = client.get(
        f"{API}/echo/items", headers=alice["headers"], params={"limit": 1}
    ).json()
    assert len(echo_page["items"]) == 1 and echo_page["total"] == 3
    assert echo_page["next_cursor"] == echo_page["items"][0]["id"]
    echo_tail = client.get(
        f"{API}/echo/items",
        headers=alice["headers"],
        params={"limit": 1, "cursor": max(echo_ids)},
    ).json()
    assert echo_tail["items"] == [] and echo_tail["total"] == 3
    echo_pending = client.get(
        f"{API}/echo/items",
        headers=alice["headers"],
        params={"status": "pending", "limit": 1},
    ).json()
    assert echo_pending["total"] == 2 and len(echo_pending["items"]) == 1
    echo_dropped = client.get(
        f"{API}/echo/items", headers=alice["headers"], params={"status": "dropped"}
    ).json()
    assert echo_dropped["total"] == 0 and echo_dropped["items"] == []
    assert client.get(f"{API}/echo/items", headers=bob["headers"]).json()["total"] == 0

    # 练习会话：2 个（warmup 1 + focus 1）。
    for mode, qids in (("warmup", approved[:1]), ("focus", approved[:2])):
        response = client.post(
            f"{API}/practice/sessions",
            headers=alice["headers"],
            json={"mode": mode, "question_ids": qids},
        )
        assert response.status_code == 201, response.text
    practice_page = client.get(
        f"{API}/practice/sessions", headers=alice["headers"], params={"limit": 1}
    ).json()
    assert len(practice_page["items"]) == 1 and practice_page["total"] == 2
    focus = client.get(
        f"{API}/practice/sessions",
        headers=alice["headers"],
        params={"mode": "focus", "limit": 1},
    ).json()
    assert focus["total"] == 1 and len(focus["items"]) == 1
    assert client.get(f"{API}/practice/sessions", headers=bob["headers"]).json()["total"] == 0

    # 批阅会话：同一题（内联细则）2 个草稿。
    rubric_q = _make_question(client, form="solution", rubric=_inline_rubric("p1", 4.0))
    for _ in range(2):
        response = client.post(
            f"{API}/grading/sessions", headers=alice["headers"], json={"question_id": rubric_q}
        )
        assert response.status_code == 201, response.text
    grading_page = client.get(
        f"{API}/grading/sessions", headers=alice["headers"], params={"limit": 1}
    ).json()
    assert len(grading_page["items"]) == 1 and grading_page["total"] == 2
    grading_draft = client.get(
        f"{API}/grading/sessions",
        headers=alice["headers"],
        params={"status": "draft", "limit": 1},
    ).json()
    assert grading_draft["total"] == 2 and len(grading_draft["items"]) == 1
    grading_final = client.get(
        f"{API}/grading/sessions", headers=alice["headers"], params={"status": "finalized"}
    ).json()
    assert grading_final["total"] == 0 and grading_final["items"] == []
    assert client.get(f"{API}/grading/sessions", headers=bob["headers"]).json()["total"] == 0

    # 选题单：3 个，其中 1 个归档。
    sheet_ids: list[str] = []
    for index in range(3):
        response = client.post(
            f"{API}/selection-sheets", headers=alice["headers"], json={"title": f"选题单 {index}"}
        )
        assert response.status_code == 201, response.text
        sheet_ids.append(str(response.json()["id"]))
    assert (
        client.patch(
            f"{API}/selection-sheets/{sheet_ids[0]}",
            headers=alice["headers"],
            json={"status": "archived"},
        ).status_code
        == 200
    )
    sheets_page = client.get(
        f"{API}/selection-sheets", headers=alice["headers"], params={"limit": 1}
    ).json()
    assert len(sheets_page["items"]) == 1 and sheets_page["total"] == 3
    sheets_draft = client.get(
        f"{API}/selection-sheets",
        headers=alice["headers"],
        params={"status": "draft", "limit": 1},
    ).json()
    assert sheets_draft["total"] == 2 and len(sheets_draft["items"]) == 1
    sheets_archived = client.get(
        f"{API}/selection-sheets", headers=alice["headers"], params={"status": "archived"}
    ).json()
    assert sheets_archived["total"] == 1
    assert client.get(f"{API}/selection-sheets", headers=bob["headers"]).json()["total"] == 0

    # 新题型：3 条（2 approved + 1 draft）：匿名 total=2，管理员 total=3（页内 limit=1）。
    nqt_ids: list[str] = []
    for index in range(3):
        response = client.post(
            f"{API}/new-question-types",
            headers=alice["headers"],
            json=_nqt_body([approved[0]], title=f"新题型 {index}"),
        )
        assert response.status_code == 201, response.text
        nqt_ids.append(str(response.json()["id"]))
    _execute(
        env,
        "UPDATE new_question_types SET status = 'approved' WHERE id IN (?, ?)",
        (nqt_ids[0], nqt_ids[1]),
    )
    anon_nqt = client.get(f"{API}/new-question-types", params={"limit": 1}).json()
    assert len(anon_nqt["items"]) == 1 and anon_nqt["total"] == 2
    admin_nqt = client.get(
        f"{API}/new-question-types", headers=alice["headers"], params={"limit": 1}
    ).json()
    assert len(admin_nqt["items"]) == 1 and admin_nqt["total"] == 3
    approved_cursor = max(nqt_ids[:2])
    anon_tail = client.get(
        f"{API}/new-question-types", params={"limit": 1, "cursor": approved_cursor}
    ).json()
    assert anon_tail["items"] == [] and anon_tail["total"] == 2
