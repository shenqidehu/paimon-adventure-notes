"""S3-01-A 个人笔记与版本历史（notes / note_versions）HTTP 路由离线测试。

全部数据库与文件目录落在 pytest 的 ``tmp_path``（``Q1_DB_PATH``/``Q1_FILES_DIR`` 指向
临时目录）；不读写真实 ``server/data``、``corpus/``，不访问网络、不写真实密钥。账号经
真实的 ``/auth/register`` 与 ``/auth/login`` 创建（首个注册用户为 admin，其后为 member），
节点经公开的 ``POST /api/v1/knowledge-nodes`` 创建（自建测试数据）。

覆盖：
- 认证：全部 8 个笔记路由无凭证/伪造凭证/非 Bearer → 401 ``UNAUTHENTICATED``；退出登录后
  令牌失效 → 401；失败请求无副作用；
- CRUD：创建（最小/完整/默认值/关联节点/节点不存在 404 且不落库）、读取、列表（仅本人、
  node_id/status/source 过滤、游标分页）、更新（逐字段、显式 null、空更新 400、未知字段
  422、节点不存在回滚）、删除（204、级联版本、再次删除 404、不影响节点）；
- 账号隔离：两个用户互相不可见/不可改/不可删/不可看历史/不可恢复；管理员也不能读他人
  笔记原文（403 ``NOTE_FORBIDDEN``）；越权响应不泄露笔记正文；
- 版本历史：创建即 v1；每次 PATCH 追加版本（update/ai_edit/confirm）；版本列表降序 +
  游标分页；读取指定版本；恢复历史版本（作为新版本 restore，不删历史）；版本不存在 404；
- 草稿/确认语义：AI 来源默认草稿；AI 显式 confirmed → 422 ``AI_DRAFT_CONFIRM_REQUIRED``；
  AI 修改已确认笔记自动降级回 draft；用户确认 → source=manual/status=confirmed/confirm；
- 安全：响应/错误不含密码、令牌、password_hash、token_hash、数据库路径或堆栈；笔记正文
  原样存取（SQL 注入式字符串不执行）；响应不含 owner_id；数据库行 owner_id 正确；
- 迁移 0006：up 建表与约束、down 回滚、再 up 幂等往返；
- 节点删除时笔记保留且 node_id 置 NULL；并发 PATCH 不丢版本。
"""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect
from app.db.migrations import MIGRATIONS_DIR, Migration, load_migrations, rollback_last

API = "/api/v1"
AUTH = f"{API}/auth"
NOTES = f"{API}/notes"
_DB_FILE = "s3-notes-test.db"
#: 测试夹具自建口令（非真实凭据；仅用于本地 tmp_path 测试账号）。
_PASSWORD = "S3-notes-test-passw0rd"
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
_NOTE_ID_RE = re.compile(r"^nt_[0-9a-f]{32}$")
_VERSION_ID_RE = re.compile(r"^nv_[0-9a-f]{32}$")
_NOTE_FIELDS = {
    "id",
    "node_id",
    "title",
    "content",
    "source",
    "status",
    "version",
    "created_at",
    "updated_at",
}
_VERSION_FIELDS = {
    "id",
    "note_id",
    "version",
    "title",
    "content",
    "source",
    "status",
    "operation",
    "created_at",
}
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
    """用 tmp_path 独立数据库新建应用实例的 TestClient。"""
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


def _register(client: TestClient, username: str) -> dict[str, Any]:
    response = client.post(f"{AUTH}/register", json={"username": username, "password": _PASSWORD})
    assert response.status_code == 201, response.text
    payload: dict[str, Any] = response.json()
    return payload


def _account(client: TestClient, username: str) -> dict[str, Any]:
    """注册并登录一个测试账号，返回 id/role/token/headers。"""
    registered = _register(client, username)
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
    account = _account(client, "s3_notes_alice")
    assert account["role"] == "admin"
    return account


@pytest.fixture()
def bob(client: TestClient, alice: dict[str, Any]) -> dict[str, Any]:
    """第二个注册用户（member）。"""
    del alice
    account = _account(client, "s3_notes_bob")
    assert account["role"] == "member"
    return account


@pytest.fixture()
def node_id(client: TestClient) -> str:
    """经公开创建接口新建一个知识节点，返回节点 ID。"""
    response = client.post(
        f"{API}/knowledge-nodes",
        json={
            "name": "示例：动量守恒定律",
            "subject": "physics",
            "stage": "senior",
            "node_type": "knowledge_point",
            "description": {
                "concept": "系统不受外力时总动量保持不变。",
                "formula": "p_1 + p_2 = p_1' + p_2'",
                "applicable_conditions": "合外力为零",
                "common_mistakes": ["忽略方向"],
                "note": "自建示例，仅用于笔记接口测试。",
            },
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _note_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "示例笔记标题",
        "content": "自建示例笔记正文：动量守恒的条件。",
    }
    body.update(overrides)
    return body


def _create_note(client: TestClient, account: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    response = client.post(NOTES, headers=account["headers"], json=_note_body(**overrides))
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def _get_json(client: TestClient, path: str, account: dict[str, Any], **params: Any) -> Any:
    response = client.get(path, headers=account["headers"], params=params or None)
    assert response.status_code == 200, response.text
    return response.json()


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


def _assert_no_account_leak(response: httpx.Response, *accounts: dict[str, Any]) -> None:
    """响应文本不得包含测试账号的令牌或口令。"""
    for account in accounts:
        assert account["token"] not in response.text
    assert _PASSWORD not in response.text


def _parse_utc_iso(value: Any) -> datetime:
    assert isinstance(value, str) and _UTC_ISO_RE.match(value), value
    return datetime.fromisoformat(value)


def _assert_note(item: dict[str, Any]) -> None:
    """校验一条笔记响应的字段集合与类型（不含 owner_id 等内部字段）。"""
    assert set(item) == _NOTE_FIELDS
    assert isinstance(item["id"], str) and _NOTE_ID_RE.match(item["id"])
    assert item["node_id"] is None or isinstance(item["node_id"], str)
    assert item["title"] is None or isinstance(item["title"], str)
    assert isinstance(item["content"], str) and item["content"]
    assert item["source"] in {"manual", "ai"}
    assert item["status"] in {"draft", "confirmed"}
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    created_at = _parse_utc_iso(item["created_at"])
    updated_at = _parse_utc_iso(item["updated_at"])
    assert updated_at >= created_at


def _assert_version(item: dict[str, Any]) -> None:
    """校验一条版本快照响应的字段集合与类型。"""
    assert set(item) == _VERSION_FIELDS
    assert isinstance(item["id"], str) and _VERSION_ID_RE.match(item["id"])
    assert isinstance(item["note_id"], str) and _NOTE_ID_RE.match(item["note_id"])
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    assert item["title"] is None or isinstance(item["title"], str)
    assert isinstance(item["content"], str) and item["content"]
    assert item["source"] in {"manual", "ai"}
    assert item["status"] in {"draft", "confirmed"}
    assert item["operation"] in {"create", "update", "ai_edit", "confirm", "restore"}
    _parse_utc_iso(item["created_at"])


def _open_db(env: dict[str, Path]) -> sqlite3.Connection:
    conn = connect(env["db_path"])
    apply_migrations(conn)
    return conn


# ---------------------------------------------------------------------------
# A. 认证
# ---------------------------------------------------------------------------


def test_all_note_routes_require_bearer(client: TestClient, alice: dict[str, Any]) -> None:
    """全部 8 个笔记路由无凭证/伪造凭证/非 Bearer → 401 UNAUTHENTICATED，且无副作用。"""
    created = _create_note(client, alice)
    note_path = f"{NOTES}/{created['id']}"
    requests: list[tuple[str, str, dict[str, Any] | None]] = [
        ("POST", NOTES, _note_body()),
        ("GET", NOTES, None),
        ("GET", note_path, None),
        ("PATCH", note_path, {"title": "越权修改"}),
        ("DELETE", note_path, None),
        ("GET", f"{note_path}/versions", None),
        ("GET", f"{note_path}/versions/1", None),
        ("POST", f"{note_path}/versions/1/restore", None),
    ]
    bad_headers: list[dict[str, str] | None] = [
        None,
        {"Authorization": "Bearer not-a-real-token"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer "},
        {"Authorization": f"Bearer {alice['token']}x"},
    ]
    for method, path, body in requests:
        for headers in bad_headers:
            response = client.request(method, path, headers=headers, json=body)
            _assert_error(response, 401, "UNAUTHENTICATED")
            _assert_no_account_leak(response, alice)

    # 失败请求没有任何副作用：仍只有 1 条笔记、版本仍为 1。
    fetched = _get_json(client, note_path, alice)
    assert fetched["version"] == 1
    assert fetched["content"] == created["content"]
    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [item["version"] for item in versions["items"]] == [1]


def test_logout_revokes_note_access(client: TestClient, alice: dict[str, Any]) -> None:
    """退出登录后令牌失效：笔记路由 401（撤销会话）。"""
    created = _create_note(client, alice)
    logout = client.post(f"{AUTH}/logout", headers=alice["headers"])
    assert logout.status_code == 204, logout.text
    response = client.get(f"{NOTES}/{created['id']}", headers=alice["headers"])
    _assert_error(response, 401, "UNAUTHENTICATED")
    listed = client.get(NOTES, headers=alice["headers"])
    _assert_error(listed, 401, "UNAUTHENTICATED")


# ---------------------------------------------------------------------------
# B. 创建 / 读取 / 列表
# ---------------------------------------------------------------------------


def test_create_note_minimal_defaults(client: TestClient, alice: dict[str, Any]) -> None:
    """最小创建：只有 content，默认 title/node_id 为 null、manual 来源、draft 状态、version=1。"""
    response = client.post(NOTES, headers=alice["headers"], json={"content": "自建示例正文。"})
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_note(created)
    assert created["node_id"] is None
    assert created["title"] is None
    assert created["content"] == "自建示例正文。"
    assert created["source"] == "manual"
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["created_at"] == created["updated_at"]
    assert "owner_id" not in created
    # 读取读回一致。
    assert _get_json(client, f"{NOTES}/{created['id']}", alice) == created


def test_create_note_with_node_and_full_fields(
    client: TestClient, alice: dict[str, Any], node_id: str
) -> None:
    """完整创建：关联已存在节点、标题、人工来源、可直接 confirmed。"""
    created = _create_note(
        client,
        alice,
        node_id=node_id,
        title="动量守恒 · 我的笔记",
        content="人工整理的笔记正文。",
        source="manual",
        status="confirmed",
    )
    _assert_note(created)
    assert created["node_id"] == node_id
    assert created["title"] == "动量守恒 · 我的笔记"
    assert created["source"] == "manual"
    assert created["status"] == "confirmed"
    assert created["version"] == 1


def test_create_note_ai_source_defaults_to_draft(client: TestClient, alice: dict[str, Any]) -> None:
    """AI 来源创建：不显式给 status 时默认草稿，版本 operation 记为 create、source=ai。"""
    created = _create_note(client, alice, content="AI 起草的笔记草稿。", source="ai")
    _assert_note(created)
    assert created["source"] == "ai"
    assert created["status"] == "draft"
    versions = _get_json(client, f"{NOTES}/{created['id']}/versions", alice)
    assert len(versions["items"]) == 1
    version = versions["items"][0]
    _assert_version(version)
    assert version["version"] == 1
    assert version["source"] == "ai"
    assert version["status"] == "draft"
    assert version["operation"] == "create"


def test_create_note_ai_confirmed_rejected(client: TestClient, alice: dict[str, Any]) -> None:
    """AI 来源显式要求 confirmed → 422 AI_DRAFT_CONFIRM_REQUIRED，不落库。"""
    response = client.post(
        NOTES,
        headers=alice["headers"],
        json={"content": "AI 不能自行确认。", "source": "ai", "status": "confirmed"},
    )
    _assert_error(response, 422, "AI_DRAFT_CONFIRM_REQUIRED")
    assert _get_json(client, NOTES, alice) == {"items": [], "next_cursor": None, "total": 0}


def test_create_note_missing_node_returns_404(
    client: TestClient, alice: dict[str, Any], env: dict[str, Path]
) -> None:
    """关联不存在的节点 → 404 KNOWLEDGE_NODE_NOT_FOUND，笔记与版本均不落库。"""
    response = client.post(
        NOTES, headers=alice["headers"], json=_note_body(node_id="kn_missing_node")
    )
    _assert_error(response, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert _get_json(client, NOTES, alice) == {"items": [], "next_cursor": None, "total": 0}
    conn = _open_db(env)
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM notes").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM note_versions").fetchone()["c"] == 0
    finally:
        conn.close()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"content": ""},
        {"content": None},
        {"content": "x" * 20001},
        {"content": 123},
        {"content": "ok", "title": "x" * 201},
        {"content": "ok", "title": 123},
        {"content": "ok", "source": "robot"},
        {"content": "ok", "status": "published"},
        {"content": "ok", "node_id": ""},
        {"content": "ok", "owner_id": "usr_other"},
        {"content": "ok", "id": "nt_manual"},
        {"content": "ok", "version": 99},
        {"content": "ok", "created_at": "2026-01-01T00:00:00.000+00:00"},
        {"content": "ok", "unknown_field": True},
    ],
)
def test_create_note_validation(
    client: TestClient, alice: dict[str, Any], body: dict[str, Any]
) -> None:
    """非法创建请求体一律 422 VALIDATION_ERROR，且不落库。"""
    response = client.post(NOTES, headers=alice["headers"], json=body)
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert _get_json(client, NOTES, alice) == {"items": [], "next_cursor": None, "total": 0}


def test_get_note_not_found_and_list_isolation(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any], node_id: str
) -> None:
    """读取不存在 → 404；列表只返回本人笔记，支持 node_id/status/source 过滤与游标分页。"""
    first = _create_note(client, alice, node_id=node_id, content="笔记一", title="一")
    second = _create_note(
        client, alice, node_id=node_id, content="笔记二（AI 草稿）", source="ai", title=None
    )
    third = _create_note(
        client, alice, content="笔记三（人工确认）", status="confirmed", title="三"
    )
    missing = client.get(f"{NOTES}/nt_missing_note", headers=alice["headers"])
    _assert_error(missing, 404, "NOTE_NOT_FOUND")

    listed = _get_json(client, NOTES, alice)
    assert set(listed) == {"items", "next_cursor", "total"}
    assert listed["next_cursor"] is None
    ids = [item["id"] for item in listed["items"]]
    assert ids == sorted(ids)
    assert set(ids) == {first["id"], second["id"], third["id"]}
    for item in listed["items"]:
        _assert_note(item)
        assert "owner_id" not in item

    # 过滤：node_id / status / source 及组合。
    by_node = _get_json(client, NOTES, alice, node_id=node_id)
    assert {item["id"] for item in by_node["items"]} == {first["id"], second["id"]}
    by_status = _get_json(client, NOTES, alice, status="confirmed")
    assert [item["id"] for item in by_status["items"]] == [third["id"]]
    by_source = _get_json(client, NOTES, alice, source="ai")
    assert [item["id"] for item in by_source["items"]] == [second["id"]]
    combined = _get_json(client, NOTES, alice, node_id=node_id, source="manual")
    assert [item["id"] for item in combined["items"]] == [first["id"]]
    assert _get_json(client, NOTES, alice, node_id="kn_other") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }

    # 分页：limit=2 两页覆盖全部且按 id 升序、无重复。
    page1 = _get_json(client, NOTES, alice, limit=2)
    assert len(page1["items"]) == 2
    assert page1["next_cursor"] == page1["items"][-1]["id"]
    page2 = _get_json(client, NOTES, alice, limit=2, cursor=page1["next_cursor"])
    assert len(page2["items"]) == 1
    assert page2["next_cursor"] is None
    collected = [item["id"] for item in page1["items"] + page2["items"]]
    assert collected == sorted(ids)

    # 账号隔离：bob 的列表看不到 alice 的任何笔记（含按 node_id 过滤）。
    assert _get_json(client, NOTES, bob) == {"items": [], "next_cursor": None, "total": 0}
    assert _get_json(client, NOTES, bob, node_id=node_id) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }

    # 非法查询参数 → 422。
    for params in (
        {"status": "published"},
        {"source": "robot"},
        {"limit": 0},
        {"limit": 201},
        {"limit": "abc"},
    ):
        response = client.get(NOTES, headers=alice["headers"], params=params)
        _assert_error(response, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# C. 更新
# ---------------------------------------------------------------------------


def test_patch_note_fields_and_version(
    client: TestClient, alice: dict[str, Any], node_id: str
) -> None:
    """PATCH 逐字段更新：version 自增、created_at 不变、显式 null 清空 title/node_id。"""
    created = _create_note(client, alice)
    note_path = f"{NOTES}/{created['id']}"

    response = client.patch(
        note_path,
        headers=alice["headers"],
        json={"title": "新标题", "content": "新正文", "node_id": node_id},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    _assert_note(updated)
    assert updated["id"] == created["id"]
    assert updated["title"] == "新标题"
    assert updated["content"] == "新正文"
    assert updated["node_id"] == node_id
    assert updated["version"] == 2
    assert updated["created_at"] == created["created_at"]
    assert _parse_utc_iso(updated["updated_at"]) >= _parse_utc_iso(created["updated_at"])
    assert _get_json(client, note_path, alice) == updated

    cleared = client.patch(
        note_path, headers=alice["headers"], json={"title": None, "node_id": None}
    )
    assert cleared.status_code == 200, cleared.text
    cleared_note = cleared.json()
    assert cleared_note["title"] is None
    assert cleared_note["node_id"] is None
    assert cleared_note["content"] == "新正文"
    assert cleared_note["version"] == 3


def test_patch_note_empty_update_returns_400(client: TestClient, alice: dict[str, Any]) -> None:
    """空 PATCH ``{}`` → 400 EMPTY_UPDATE，不产生新版本。"""
    created = _create_note(client, alice)
    response = client.patch(f"{NOTES}/{created['id']}", headers=alice["headers"], json={})
    _assert_error(response, 400, "EMPTY_UPDATE")
    fetched = _get_json(client, f"{NOTES}/{created['id']}", alice)
    assert fetched["version"] == 1
    assert fetched["updated_at"] == created["updated_at"]


@pytest.mark.parametrize(
    "body",
    [
        {"content": None},
        {"source": None},
        {"status": None},
        {"content": ""},
        {"content": "x" * 20001},
        {"title": "x" * 201},
        {"title": 123},
        {"source": "robot"},
        {"status": "published"},
        {"node_id": ""},
        {"owner_id": "usr_other"},
        {"id": "nt_other"},
        {"version": 99},
        {"created_at": "2026-01-01T00:00:00.000+00:00"},
        {"updated_at": "2026-01-01T00:00:00.000+00:00"},
        {"unknown_field": 1},
    ],
)
def test_patch_note_validation(
    client: TestClient, alice: dict[str, Any], body: dict[str, Any]
) -> None:
    """非法 PATCH 请求体一律 422 VALIDATION_ERROR，笔记与版本不变。"""
    created = _create_note(client, alice)
    response = client.patch(f"{NOTES}/{created['id']}", headers=alice["headers"], json=body)
    _assert_error(response, 422, "VALIDATION_ERROR")
    fetched = _get_json(client, f"{NOTES}/{created['id']}", alice)
    assert fetched == created


def test_patch_note_missing_and_missing_node_rolls_back(
    client: TestClient, alice: dict[str, Any]
) -> None:
    """PATCH 不存在笔记 → 404；PATCH 指向不存在节点 → 404 且整体回滚（内容/版本/历史不变）。"""
    missing = client.patch(
        f"{NOTES}/nt_missing_note", headers=alice["headers"], json={"title": "x"}
    )
    _assert_error(missing, 404, "NOTE_NOT_FOUND")

    created = _create_note(client, alice)
    note_path = f"{NOTES}/{created['id']}"
    bad = client.patch(
        note_path,
        headers=alice["headers"],
        json={"content": "不应落库的新内容", "node_id": "kn_missing_node"},
    )
    _assert_error(bad, 404, "KNOWLEDGE_NODE_NOT_FOUND")
    assert _get_json(client, note_path, alice) == created
    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [item["version"] for item in versions["items"]] == [1]


def test_patch_note_ai_edit_and_confirm_semantics(
    client: TestClient, alice: dict[str, Any]
) -> None:
    """AI 修改只能落草稿、显式确认 422；人工确认记 confirm；AI 改已确认自动降级回草稿。"""
    created = _create_note(client, alice, content="人工初稿", title="标题一")
    note_path = f"{NOTES}/{created['id']}"

    # 1) AI 改写（不显式给 status）：source=ai、status=draft、operation=ai_edit。
    ai_edit = client.patch(
        note_path, headers=alice["headers"], json={"content": "AI 改写后的正文", "source": "ai"}
    )
    assert ai_edit.status_code == 200, ai_edit.text
    edited = ai_edit.json()
    assert edited["source"] == "ai"
    assert edited["status"] == "draft"
    assert edited["version"] == 2
    assert edited["title"] == "标题一"

    # 2) AI 显式要求 confirmed → 422，不产生新版本。
    rejected = client.patch(
        note_path,
        headers=alice["headers"],
        json={"content": "AI 想直接确认", "source": "ai", "status": "confirmed"},
    )
    _assert_error(rejected, 422, "AI_DRAFT_CONFIRM_REQUIRED")
    assert _get_json(client, note_path, alice) == edited

    # 3) 用户本人确认（不传 source → manual）：内容不变 → operation=confirm。
    confirmed = client.patch(note_path, headers=alice["headers"], json={"status": "confirmed"})
    assert confirmed.status_code == 200, confirmed.text
    confirmed_note = confirmed.json()
    assert confirmed_note["source"] == "manual"
    assert confirmed_note["status"] == "confirmed"
    assert confirmed_note["version"] == 3
    assert confirmed_note["content"] == "AI 改写后的正文"

    # 4) AI 修改已确认笔记：自动降级回 draft（不会保留 confirmed）。
    ai_again = client.patch(
        note_path,
        headers=alice["headers"],
        json={"content": "AI 再次修改", "source": "ai"},
    )
    assert ai_again.status_code == 200, ai_again.text
    again = ai_again.json()
    assert again["source"] == "ai"
    assert again["status"] == "draft"
    assert again["version"] == 4

    # 5) 用户本人同时改内容并确认：内容有变化 → operation=update，source=manual、status=confirmed。
    human = client.patch(
        note_path,
        headers=alice["headers"],
        json={"content": "人工改写并确认", "status": "confirmed"},
    )
    assert human.status_code == 200, human.text
    human_note = human.json()
    assert human_note["source"] == "manual"
    assert human_note["status"] == "confirmed"
    assert human_note["version"] == 5

    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [
        (v["version"], v["operation"], v["source"], v["status"]) for v in versions["items"]
    ] == [
        (5, "update", "manual", "confirmed"),
        (4, "ai_edit", "ai", "draft"),
        (3, "confirm", "manual", "confirmed"),
        (2, "ai_edit", "ai", "draft"),
        (1, "create", "manual", "draft"),
    ]
    assert versions["items"][0]["content"] == "人工改写并确认"
    assert versions["items"][1]["content"] == "AI 再次修改"
    assert versions["items"][2]["content"] == "AI 改写后的正文"
    assert versions["items"][3]["content"] == "AI 改写后的正文"
    assert versions["items"][4]["content"] == "人工初稿"
    assert versions["items"][4]["title"] == "标题一"


# ---------------------------------------------------------------------------
# D. 账号隔离
# ---------------------------------------------------------------------------


def test_notes_are_isolated_between_accounts(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any], node_id: str
) -> None:
    """两个账号互相不可见/不可改/不可删/不可看历史/不可恢复；管理员读他人笔记也 403。"""
    assert alice["role"] == "admin" and bob["role"] == "member"
    secret_content = "alice 的私密笔记正文：不应被 bob 读到。"
    created = _create_note(client, alice, content=secret_content, node_id=node_id)
    note_path = f"{NOTES}/{created['id']}"
    patch_ok = client.patch(
        note_path, headers=alice["headers"], json={"content": "alice 的第二版正文"}
    )
    assert patch_ok.status_code == 200, patch_ok.text
    before = _get_json(client, note_path, alice)
    assert before["version"] == 2

    # bob 对 alice 笔记的全部越权操作 → 403 NOTE_FORBIDDEN，且不泄露内容。
    forbidden_requests: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", note_path, None),
        ("PATCH", note_path, {"content": "bob 越权修改", "title": "越权"}),
        ("PATCH", note_path, {"status": "confirmed"}),
        ("DELETE", note_path, None),
        ("GET", f"{note_path}/versions", None),
        ("GET", f"{note_path}/versions/1", None),
        ("POST", f"{note_path}/versions/1/restore", None),
    ]
    for method, path, body in forbidden_requests:
        response = client.request(method, path, headers=bob["headers"], json=body)
        _assert_error(response, 403, "NOTE_FORBIDDEN")
        assert secret_content not in response.text
        assert "alice 的第二版正文" not in response.text
        assert created["title"] not in response.text
        _assert_no_account_leak(response, alice, bob)

    # alice 的笔记完全未变：内容、版本、历史。
    after = _get_json(client, note_path, alice)
    assert after == before
    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [item["version"] for item in versions["items"]] == [2, 1]
    assert versions["items"][0]["content"] == "alice 的第二版正文"

    # bob 创建自己的笔记（关联同一节点）；alice 也看不到 bob 的笔记。
    bob_note = _create_note(client, bob, content="bob 自己的笔记。", node_id=node_id)
    bob_path = f"{NOTES}/{bob_note['id']}"
    assert [item["id"] for item in _get_json(client, NOTES, bob)["items"]] == [bob_note["id"]]
    assert [item["id"] for item in _get_json(client, NOTES, alice)["items"]] == [created["id"]]
    # 管理员 alice 读 member bob 的笔记同样 403（管理员无读他人笔记原文特权）。
    response = client.get(bob_path, headers=alice["headers"])
    _assert_error(response, 403, "NOTE_FORBIDDEN")
    assert "bob 自己的笔记" not in response.text
    # bob 自己的读取正常。
    assert _get_json(client, bob_path, bob)["content"] == "bob 自己的笔记。"
    # 不存在的笔记对任何账号都是 404（不误报 403）。
    missing = client.get(f"{NOTES}/nt_missing_note", headers=bob["headers"])
    _assert_error(missing, 404, "NOTE_NOT_FOUND")


# ---------------------------------------------------------------------------
# E. 删除
# ---------------------------------------------------------------------------


def test_delete_note_cascades_versions_and_keeps_node(
    client: TestClient, alice: dict[str, Any], node_id: str, env: dict[str, Path]
) -> None:
    """删除笔记 204、版本级联删除、再读 404；关联节点与总库内容不受影响。"""
    created = _create_note(client, alice, node_id=node_id)
    note_path = f"{NOTES}/{created['id']}"
    patched = client.patch(note_path, headers=alice["headers"], json={"content": "第二版"})
    assert patched.status_code == 200, patched.text

    conn = _open_db(env)
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM note_versions").fetchone()["c"] == 2
    finally:
        conn.close()

    node_before = client.get(f"{API}/knowledge-nodes/{node_id}").json()

    response = client.delete(note_path, headers=alice["headers"])
    assert response.status_code == 204, response.text
    assert response.content == b""

    for method, path, body in (
        ("GET", note_path, None),
        ("DELETE", note_path, None),
        ("GET", f"{note_path}/versions", None),
        ("GET", f"{note_path}/versions/1", None),
        ("POST", f"{note_path}/versions/1/restore", None),
    ):
        result = client.request(method, path, headers=alice["headers"], json=body)
        _assert_error(result, 404, "NOTE_NOT_FOUND")

    conn = _open_db(env)
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM notes").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM note_versions").fetchone()["c"] == 0
    finally:
        conn.close()

    # 总库节点仍在、内容与版本未变。
    node_after = client.get(f"{API}/knowledge-nodes/{node_id}")
    assert node_after.status_code == 200, node_after.text
    assert node_after.json() == node_before


def test_delete_note_forbidden_for_other_account(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """bob 删除 alice 的笔记 → 403 且不删除；bob 删除不存在 → 404。"""
    created = _create_note(client, alice)
    note_path = f"{NOTES}/{created['id']}"
    forbidden = client.delete(note_path, headers=bob["headers"])
    _assert_error(forbidden, 403, "NOTE_FORBIDDEN")
    assert _get_json(client, note_path, alice) == created
    missing = client.delete(f"{NOTES}/nt_missing_note", headers=bob["headers"])
    _assert_error(missing, 404, "NOTE_NOT_FOUND")


def test_deleting_node_keeps_note_and_sets_node_id_null(
    client: TestClient, alice: dict[str, Any], node_id: str
) -> None:
    """总库节点被删除时：个人笔记保留，node_id 由外键 ON DELETE SET NULL 置空，版本不变。"""
    created = _create_note(client, alice, node_id=node_id)
    note_path = f"{NOTES}/{created['id']}"
    assert created["node_id"] == node_id

    delete_node = client.delete(f"{API}/knowledge-nodes/{node_id}")
    assert delete_node.status_code == 204, delete_node.text

    fetched = _get_json(client, note_path, alice)
    assert fetched["node_id"] is None
    assert fetched["content"] == created["content"]
    assert fetched["version"] == 1
    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [item["version"] for item in versions["items"]] == [1]


# ---------------------------------------------------------------------------
# F. 版本历史
# ---------------------------------------------------------------------------


def test_note_versions_list_get_and_pagination(client: TestClient, alice: dict[str, Any]) -> None:
    """版本历史：降序列表、完整快照、指定版本读取、游标分页、不存在/非法版本号。"""
    created = _create_note(client, alice, title="版本一标题", content="版本一正文")
    note_path = f"{NOTES}/{created['id']}"
    for body in (
        {"title": "版本二标题", "content": "版本二正文"},
        {"content": "版本三正文", "source": "ai"},
        {"status": "confirmed"},
    ):
        response = client.patch(note_path, headers=alice["headers"], json=body)
        assert response.status_code == 200, response.text

    listed = _get_json(client, f"{note_path}/versions", alice)
    assert set(listed) == {"items", "next_cursor", "total"}
    assert listed["next_cursor"] is None
    items = listed["items"]
    assert [item["version"] for item in items] == [4, 3, 2, 1]
    for item in items:
        _assert_version(item)
        assert item["note_id"] == created["id"]
        assert "owner_id" not in item
    assert [(item["operation"], item["source"], item["status"]) for item in items] == [
        ("confirm", "manual", "confirmed"),
        ("ai_edit", "ai", "draft"),
        ("update", "manual", "draft"),
        ("create", "manual", "draft"),
    ]

    # 读取指定版本：内容为该版本快照。
    v1 = _get_json(client, f"{note_path}/versions/1", alice)
    _assert_version(v1)
    assert v1["version"] == 1
    assert v1["title"] == "版本一标题"
    assert v1["content"] == "版本一正文"
    v2 = _get_json(client, f"{note_path}/versions/2", alice)
    assert v2["title"] == "版本二标题"
    assert v2["content"] == "版本二正文"
    v3 = _get_json(client, f"{note_path}/versions/3", alice)
    assert v3["content"] == "版本三正文"
    assert v3["source"] == "ai"
    v4 = _get_json(client, f"{note_path}/versions/4", alice)
    assert v4["content"] == "版本三正文"
    assert v4["status"] == "confirmed"

    # 分页：limit=2 → [4,3] 与 [2,1]。
    page1 = _get_json(client, f"{note_path}/versions", alice, limit=2)
    assert [item["version"] for item in page1["items"]] == [4, 3]
    assert page1["next_cursor"] == "3"
    page2 = _get_json(client, f"{note_path}/versions", alice, limit=2, cursor="3")
    assert [item["version"] for item in page2["items"]] == [2, 1]
    assert page2["next_cursor"] is None
    # 无匹配（cursor=1 → version < 1）返回空列表。
    empty = _get_json(client, f"{note_path}/versions", alice, cursor="1")
    assert empty == {"items": [], "next_cursor": None, "total": 4}

    # 不存在的版本 → 404；非法版本号/游标/limit → 422。
    missing_version = client.get(f"{note_path}/versions/999", headers=alice["headers"])
    _assert_error(missing_version, 404, "NOTE_VERSION_NOT_FOUND")
    for bad_version in ("0", "-1", "abc", "1.5"):
        response = client.get(f"{note_path}/versions/{bad_version}", headers=alice["headers"])
        _assert_error(response, 422, "VALIDATION_ERROR")
    for params in (
        {"cursor": "0"},
        {"cursor": "-2"},
        {"cursor": "abc"},
        {"limit": 0},
        {"limit": 201},
    ):
        response = client.get(f"{note_path}/versions", headers=alice["headers"], params=params)
        _assert_error(response, 422, "VALIDATION_ERROR")


def test_restore_note_version(client: TestClient, alice: dict[str, Any], node_id: str) -> None:
    """恢复历史版本：作为新版本写入（operation=restore），历史不删，node_id 不变。"""
    created = _create_note(client, alice, title="初版标题", content="初版正文", node_id=node_id)
    note_path = f"{NOTES}/{created['id']}"
    second = client.patch(
        note_path,
        headers=alice["headers"],
        json={"title": "二版标题", "content": "二版正文", "status": "confirmed"},
    )
    assert second.status_code == 200, second.text
    third = client.patch(
        note_path, headers=alice["headers"], json={"content": "AI 三版草稿", "source": "ai"}
    )
    assert third.status_code == 200, third.text
    assert third.json()["version"] == 3

    # 恢复到 v1：内容/标题/来源/状态取 v1，version=4，operation=restore。
    restore = client.post(f"{note_path}/versions/1/restore", headers=alice["headers"])
    assert restore.status_code == 200, restore.text
    restored = restore.json()
    _assert_note(restored)
    assert restored["id"] == created["id"]
    assert restored["node_id"] == node_id
    assert restored["title"] == "初版标题"
    assert restored["content"] == "初版正文"
    assert restored["source"] == "manual"
    assert restored["status"] == "draft"
    assert restored["version"] == 4
    assert _get_json(client, note_path, alice) == restored

    # 历史未被删除，最新版本为 restore 快照。
    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [item["version"] for item in versions["items"]] == [4, 3, 2, 1]
    latest = versions["items"][0]
    assert latest["operation"] == "restore"
    assert latest["content"] == "初版正文"
    assert latest["title"] == "初版标题"
    assert latest["source"] == "manual"
    assert latest["status"] == "draft"

    # 恢复到 AI 草稿版本 v3：恢复后仍为 source=ai/status=draft（AI 内容不会变成已确认）。
    ai_restore = client.post(f"{note_path}/versions/3/restore", headers=alice["headers"])
    assert ai_restore.status_code == 200, ai_restore.text
    ai_restored = ai_restore.json()
    assert ai_restored["content"] == "AI 三版草稿"
    assert ai_restored["source"] == "ai"
    assert ai_restored["status"] == "draft"
    assert ai_restored["version"] == 5

    # 恢复不存在的版本 → 404，笔记不变。
    before = _get_json(client, note_path, alice)
    missing = client.post(f"{note_path}/versions/999/restore", headers=alice["headers"])
    _assert_error(missing, 404, "NOTE_VERSION_NOT_FOUND")
    assert _get_json(client, note_path, alice) == before
    # 非法版本号 → 422。
    bad = client.post(f"{note_path}/versions/0/restore", headers=alice["headers"])
    _assert_error(bad, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# G. 安全、数据库与迁移
# ---------------------------------------------------------------------------


def test_no_secret_leak_and_content_stored_verbatim(
    client: TestClient, alice: dict[str, Any], bob: dict[str, Any], env: dict[str, Path]
) -> None:
    """笔记正文原样存取（SQL 注入式/XSS 字符串不执行）；响应不含凭据、密码哈希、数据库路径。"""
    payload_content = "自建正文：'; DROP TABLE notes; -- <script>alert(1)</script> 动量守恒"
    payload_title = "标题 <b>不是 HTML</b> ' OR 1=1 --"
    created = _create_note(client, alice, content=payload_content, title=payload_title)
    assert created["content"] == payload_content
    assert created["title"] == payload_title
    fetched = _get_json(client, f"{NOTES}/{created['id']}", alice)
    assert fetched["content"] == payload_content
    assert fetched["title"] == payload_title

    # notes 表未被注入破坏：仍可正常读写、列表正常。
    assert [item["id"] for item in _get_json(client, NOTES, alice)["items"]] == [created["id"]]

    # 正常响应不含凭据/内部字段。
    responses: list[httpx.Response] = [
        client.get(NOTES, headers=alice["headers"]),
        client.get(f"{NOTES}/{created['id']}", headers=alice["headers"]),
        client.get(f"{NOTES}/{created['id']}/versions", headers=alice["headers"]),
        client.get(f"{NOTES}/{created['id']}/versions/1", headers=alice["headers"]),
    ]
    # 错误响应（403/404/422/401）同样不含凭据或笔记正文。
    responses.extend(
        [
            client.get(f"{NOTES}/{created['id']}", headers=bob["headers"]),
            client.get(f"{NOTES}/nt_missing_note", headers=alice["headers"]),
            client.patch(f"{NOTES}/{created['id']}", headers=alice["headers"], json={}),
            client.get(NOTES),
        ]
    )
    for response in responses:
        text = response.text
        for account in (alice, bob):
            assert account["token"] not in text
            assert account["id"] not in text
        assert _PASSWORD not in text
        for marker in _INTERNAL_LEAK_MARKERS:
            assert marker not in text, f"response leaked internal marker: {marker!r}"
        assert str(env["db_path"]) not in text

    # 越权响应不含笔记正文/标题。
    forbidden = client.get(f"{NOTES}/{created['id']}", headers=bob["headers"])
    assert payload_content not in forbidden.text
    assert payload_title not in forbidden.text

    # 数据库直查：notes/note_versions 只有个人数据列，无密码/令牌列；owner_id 正确。
    conn = _open_db(env)
    try:
        note_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notes)")}
        version_cols = {row["name"] for row in conn.execute("PRAGMA table_info(note_versions)")}
        assert note_cols == {
            "id",
            "owner_id",
            "node_id",
            "title",
            "content",
            "source",
            "status",
            "version",
            "created_at",
            "updated_at",
        }
        assert version_cols == {
            "id",
            "note_id",
            "owner_id",
            "version",
            "title",
            "content",
            "source",
            "status",
            "operation",
            "created_at",
        }
        assert not any("password" in col or "token" in col for col in note_cols | version_cols)
        note_row = conn.execute(
            "SELECT owner_id, content FROM notes WHERE id = ?", (created["id"],)
        ).fetchone()
        assert note_row["owner_id"] == alice["id"]
        assert note_row["content"] == payload_content
        version_row = conn.execute(
            "SELECT owner_id, content FROM note_versions WHERE note_id = ?", (created["id"],)
        ).fetchone()
        assert version_row["owner_id"] == alice["id"]
        assert version_row["content"] == payload_content
    finally:
        conn.close()


def _migrations_0006_subset() -> list[Migration]:
    """取 0001～0004 与 0006 的迁移子集（跳过其他并行任务的编号，0006 只依赖 0002）。"""
    subset = [migration for migration in load_migrations() if migration.version in {1, 2, 3, 4, 6}]
    assert [migration.version for migration in subset] == [1, 2, 3, 4, 6]
    return subset


def test_migration_0006_up_down_roundtrip(tmp_path: Path) -> None:
    """0006 up 建 notes/note_versions 与约束；down 回滚两表；再 up 幂等往返。"""
    db_path = tmp_path / "migration-0006.db"
    conn = connect(db_path)
    try:
        subset = _migrations_0006_subset()
        assert apply_migrations(conn, migrations=subset) == [1, 2, 3, 4, 6]
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"notes", "note_versions"} <= tables
        indexes = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")
        }
        assert {
            "idx_notes_owner",
            "idx_notes_owner_node",
            "idx_notes_owner_status",
            "idx_note_versions_owner",
        } <= indexes

        # 直接 SQL 验证 CHECK/UNIQUE/外键约束生效。
        now = "2026-12-31T00:00:00.000+00:00"
        conn.execute(
            "INSERT INTO users (id, username, password_hash, role, display_name, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("usr_mig_test", "mig_test_user", "REPLACE_ME", "member", None, now, now),
        )
        conn.execute(
            "INSERT INTO knowledge_nodes (id, name, subject, stage, node_type, exam_frequency, "
            "difficulty, teaching_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "kn_mig_test",
                "迁移测试节点",
                "physics",
                "senior",
                "knowledge_point",
                "unknown",
                1,
                "normal",
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO notes (id, owner_id, node_id, title, content, source, status, version, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "nt_mig_test",
                "usr_mig_test",
                "kn_mig_test",
                None,
                "迁移测试正文",
                "manual",
                "draft",
                1,
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO note_versions (id, note_id, owner_id, version, title, content, source, "
            "status, operation, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "nv_mig_test",
                "nt_mig_test",
                "usr_mig_test",
                1,
                None,
                "迁移测试正文",
                "manual",
                "draft",
                "create",
                now,
            ),
        )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO notes (id, owner_id, content, source, status, version, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("nt_bad_source", "usr_mig_test", "x", "robot", "draft", 1, now, now),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO notes (id, owner_id, content, source, status, version, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("nt_bad_content", "usr_mig_test", "", "manual", "draft", 1, now, now),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO notes (id, owner_id, content, source, status, version, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("nt_bad_owner", "usr_missing", "x", "manual", "draft", 1, now, now),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO note_versions (id, note_id, owner_id, version, title, content, "
                "source, status, operation, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "nv_dup",
                    "nt_mig_test",
                    "usr_mig_test",
                    1,
                    None,
                    "重复版本",
                    "manual",
                    "draft",
                    "update",
                    now,
                ),
            )

        # down：回滚 0006，两表消失、记录删除，其他表仍在。
        assert rollback_last(conn, migrations=subset) == 6
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "notes" not in tables
        assert "note_versions" not in tables
        assert "knowledge_nodes" in tables
        assert "users" in tables
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        assert applied == {1, 2, 3, 4}

        # 再 up：幂等往返（表重新创建）。
        assert apply_migrations(conn, migrations=subset) == [6]
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"notes", "note_versions"} <= tables
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_concurrent_patch_does_not_lose_versions(client: TestClient, alice: dict[str, Any]) -> None:
    """两个线程并发 PATCH 同一笔记：都成功、version 从 1 增至 3、版本历史无丢失。"""
    created = _create_note(client, alice, content="并发初稿")
    note_path = f"{NOTES}/{created['id']}"
    results: list[int] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def _worker(content: str) -> None:
        try:
            # 每个线程用独立的 TestClient（共享同一个 app）：单个 TestClient 的 portal/SQLite 连接
            # 不能跨线程复用（会偶发 sqlite3.ProgrammingError：
            # SQLite objects created in a thread…）。
            local_client = TestClient(client.app)
            response = local_client.patch(
                note_path, headers=alice["headers"], json={"content": content}
            )
            with lock:
                results.append(response.status_code)
        except BaseException as exc:  # pragma: no cover - 仅记录并发异常
            with lock:
                errors.append(exc)

    threads = [
        threading.Thread(target=_worker, args=("并发修改 A",)),
        threading.Thread(target=_worker, args=("并发修改 B",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors, errors
    assert results == [200, 200]
    fetched = _get_json(client, note_path, alice)
    assert fetched["version"] == 3
    assert fetched["content"] in {"并发修改 A", "并发修改 B"}
    versions = _get_json(client, f"{note_path}/versions", alice)
    assert [item["version"] for item in versions["items"]] == [3, 2, 1]
    assert {versions["items"][0]["content"], versions["items"][1]["content"]} == {
        "并发修改 A",
        "并发修改 B",
    }
    assert versions["items"][2]["content"] == "并发初稿"


def test_schema_models_reject_unknown_fields_and_match_fields() -> None:
    """Pydantic 模型：extra=forbid、NoteOut/NoteVersionOut 字段集与响应一致、枚举值固定。"""
    from pydantic import ValidationError

    from app.schemas.s3_notes import (
        NoteCreate,
        NoteOut,
        NoteSource,
        NoteStatus,
        NoteUpdate,
        NoteVersionOperation,
        NoteVersionOut,
    )

    assert set(NoteOut.model_fields) == _NOTE_FIELDS
    assert set(NoteVersionOut.model_fields) == _VERSION_FIELDS
    assert [item.value for item in NoteSource] == ["manual", "ai"]
    assert [item.value for item in NoteStatus] == ["draft", "confirmed"]
    assert [item.value for item in NoteVersionOperation] == [
        "create",
        "update",
        "ai_edit",
        "confirm",
        "restore",
    ]
    with pytest.raises(ValidationError):
        NoteCreate.model_validate({"content": "x", "owner_id": "usr_other"})
    with pytest.raises(ValidationError):
        NoteUpdate.model_validate({"unknown": 1})
    with pytest.raises(ValidationError):
        NoteUpdate.model_validate({"content": None})
    assert NoteUpdate.model_validate({}).model_fields_set == set()
    assert MIGRATIONS_DIR.is_dir()
