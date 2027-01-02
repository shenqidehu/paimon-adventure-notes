"""TASK-S1-W2-01-C：教学路径配置 API 与样板配置的离线测试。

全部数据库文件与资产目录都落在 pytest 的 ``tmp_path``（``Q1_DB_PATH``、``Q1_FILES_DIR``），
不触碰仓库 ``server/data``。写路由用真实 Bearer 会话（测试 helper 直接 SQL 写入
``users`` + ``sessions``：token 为 ``test-token-<user_id>``、库中只存 SHA-256 摘要、
``expires_at`` 远期）。覆盖：模型约束、CRUD、鉴权 401、404/422、分页过滤、``is_default``
互斥、apply（册次规则/覆盖/unchanged/版本/审计/幂等/范围/并发）、两份样板 JSON、
SQL 注入与畸形 ID、统一错误格式、仓储层直接调用。
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import REPO_ROOT
from app.db import apply_migrations, connect
from app.db.transaction import transaction
from app.errors import NotFoundError
from app.repositories import teaching_paths as tp_repo
from app.schemas.knowledge import Stage, Subject, TeachingPath
from app.schemas.teaching_paths import (
    ApplyNodeChange,
    ApplyResultOut,
    NodeOverride,
    TeachingPathCreate,
    TeachingPathKind,
    TeachingPathOut,
    TeachingPathStatus,
    TeachingPathUpdate,
    VolumeRule,
)

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
TP_ID_RE = re.compile(r"^tp_[0-9a-f]{32}$")
AUDIT_ID_RE = re.compile(r"^al_[0-9a-f]{32}$")

PHYSICS_SAMPLE_PATH = REPO_ROOT / "shared" / "samples" / "teaching-paths" / "physics-senior.json"
MATH_SAMPLE_PATH = REPO_ROOT / "shared" / "samples" / "teaching-paths" / "math-senior.json"

OUT_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "name",
        "subject",
        "stage",
        "description",
        "volume_rules",
        "node_overrides",
        "is_default",
        "status",
        "version",
        "created_by",
        "created_at",
        "updated_at",
    }
)

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    "teaching-paths-test.db",
    "SELECT ",
    "INSERT ",
    "UPDATE ",
    "DELETE FROM",
    "DROP TABLE",
    'File "',
    "teaching_paths",
    "knowledge_nodes",
    "audit_logs",
    "UNIQUE constraint",
    "FOREIGN KEY",
    "CHECK constraint",
)

#: 畸形/注入形态的配置 ID（不含 ``/``，避免改变路径段数）。
SPECIAL_PATH_IDS: tuple[str, ...] = (
    "tp_missing",
    "not-a-path-id",
    "tp_中文标识",
    "tp_' OR '1'='1",
    'tp_"; DROP TABLE teaching_paths; --',
    "tp_%27%20OR%201=1--",
    "tp_()*!~<script>alert(1)",
    "tp_emoji_😀",
    "tp_" + "a" * 4096,
)


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> Iterator[SimpleNamespace]:
    """指向 tmp_path 独立数据库与资产目录的 TestClient（不碰仓库 server/data）。"""
    db_path = tmp_path / "teaching-paths-test.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    from app.main import create_app

    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client,
            db_path=db_path,
            files_dir=files_dir,
            tmp_path=tmp_path,
        )


def _seed_user(db_path: Path, user_id: str, *, role: str = "admin") -> dict[str, str]:
    """直接 SQL 写入一个测试用户与确定性会话，返回 Bearer 请求头。

    token = ``test-token-<user_id>``；库中只存 SHA-256 十六进制摘要；``expires_at`` 为远期。
    与 ``app.auth`` 的哈希口径一致，但本 helper 不依赖 auth 路由实现。
    """
    token = "test-token-" + user_id
    now = "2026-12-27T00:00:00.000+00:00"
    expires_at = "2099-01-01T00:00:00.000+00:00"
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        with transaction(conn):
            conn.execute(
                "INSERT INTO users (id, username, password_hash, role, display_name, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, user_id, "test-only-password-hash", role, None, now, now),
            )
            conn.execute(
                "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, "
                "revoked_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (
                    "ses_" + user_id,
                    user_id,
                    hashlib.sha256(token.encode("utf-8")).hexdigest(),
                    expires_at,
                    now,
                ),
            )
    finally:
        conn.close()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin(env: SimpleNamespace) -> dict[str, str]:
    """在独立测试库中 seed 管理员用户并返回 Bearer 头。"""
    return _seed_user(env.db_path, "usr_admin", role="admin")


@pytest.fixture()
def member(env: SimpleNamespace) -> dict[str, str]:
    """在独立测试库中 seed 普通成员用户并返回 Bearer 头。"""
    return _seed_user(env.db_path, "usr_member", role="member")


def _assert_utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析后的时间。"""
    assert isinstance(value, str), value
    assert UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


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


def _assert_config(data: dict[str, Any]) -> None:
    """断言配置响应符合 ``TeachingPathOut`` 与 13 个对外字段。"""
    TeachingPathOut.model_validate(data)
    assert set(data) == OUT_FIELDS
    assert TP_ID_RE.match(data["id"]), data["id"]
    assert isinstance(data["is_default"], bool)
    assert isinstance(data["version"], int) and data["version"] >= 1
    _assert_utc_iso(data["created_at"])
    _assert_utc_iso(data["updated_at"])


def _base_payload(**overrides: Any) -> dict[str, Any]:
    """最小合法创建请求体（overrides 覆盖或补充字段）。"""
    payload: dict[str, Any] = {
        "name": "测试配置（自建）",
        "subject": "physics",
        "stage": "senior",
    }
    payload.update(overrides)
    return payload


def _create(
    env: SimpleNamespace,
    headers: dict[str, str] | None,
    **overrides: Any,
) -> dict[str, Any]:
    """POST 创建配置，断言 201 并返回校验过的 JSON。"""
    response = env.client.post(
        "/api/v1/teaching-paths", json=_base_payload(**overrides), headers=headers
    )
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_config(data)
    return data


def _get_config(env: SimpleNamespace, path_id: str) -> dict[str, Any]:
    """GET 单条配置（公开），断言 200 并返回 JSON。"""
    response = env.client.get(f"/api/v1/teaching-paths/{path_id}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    _assert_config(data)
    return data


def _list_configs(env: SimpleNamespace, **params: Any) -> dict[str, Any]:
    """GET 列表，断言 200、结构、id 升序与每个条目符合模型。"""
    response = env.client.get("/api/v1/teaching-paths", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    for item in payload["items"]:
        _assert_config(item)
    return payload


def _patch(
    env: SimpleNamespace,
    headers: dict[str, str] | None,
    path_id: str,
    body: dict[str, Any],
) -> httpx.Response:
    """PATCH 配置并返回原始响应（由调用方断言状态码与格式）。"""
    return env.client.patch(f"/api/v1/teaching-paths/{path_id}", json=body, headers=headers)


def _apply(env: SimpleNamespace, headers: dict[str, str] | None, path_id: str) -> httpx.Response:
    """POST apply 并返回原始响应（由调用方断言状态码与格式）。"""
    return env.client.post(f"/api/v1/teaching-paths/{path_id}/apply", headers=headers)


def _make_node(
    env: SimpleNamespace,
    *,
    name: str,
    subject: str = "physics",
    stage: str = "senior",
    volume: str | None = None,
    teaching_path: str | None = None,
    teaching_path_note: str | None = None,
    node_type: str = "knowledge_point",
) -> dict[str, Any]:
    """通过公开的知识库 API 创建节点（默认 teaching_path=normal、note=None）。"""
    payload: dict[str, Any] = {
        "name": name,
        "subject": subject,
        "stage": stage,
        "node_type": node_type,
    }
    if volume is not None:
        payload["volume"] = volume
    if teaching_path is not None:
        payload["teaching_path"] = teaching_path
    if teaching_path_note is not None:
        payload["teaching_path_note"] = teaching_path_note
    response = env.client.post("/api/v1/knowledge-nodes", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


_OLD_TIME = "2020-01-01T00:00:00.000+00:00"


def _backdate_nodes(db_path: Path, node_ids: list[str]) -> None:
    """把测试节点的 updated_at 统一改成旧时间，便于断言 apply 是否刷新。"""
    conn = connect(db_path)
    try:
        with transaction(conn):
            for node_id in node_ids:
                conn.execute(
                    "UPDATE knowledge_nodes SET updated_at = ? WHERE id = ?", (_OLD_TIME, node_id)
                )
    finally:
        conn.close()


def _node_row(db_path: Path, node_id: str) -> dict[str, Any]:
    """直接 SQL 读取节点的教学路径相关列（测试断言用）。"""
    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT id, name, volume, teaching_path, teaching_path_note, version, updated_at "
            "FROM knowledge_nodes WHERE id = ?",
            (node_id,),
        ).fetchone()
        assert row is not None
        return dict(row)
    finally:
        conn.close()


def _audit_rows(db_path: Path, target_id: str) -> list[dict[str, Any]]:
    """直接 SQL 读取某配置的审计记录（按插入顺序），``details`` 已反序列化。"""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE target_id = ? ORDER BY rowid ASC", (target_id,)
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item["details"])
            result.append(item)
        return result
    finally:
        conn.close()


def _config_row(db_path: Path, path_id: str) -> dict[str, Any]:
    """直接 SQL 读取配置表原始行（``is_default`` 保持 0/1，JSON 保持文本）。"""
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT * FROM teaching_paths WHERE id = ?", (path_id,)).fetchone()
        assert row is not None
        return dict(row)
    finally:
        conn.close()


def _set_config_status(db_path: Path, path_id: str, status: str) -> None:
    """仅测试 fixture：直接 SQL 改配置状态（当前 API 没有状态流转路由）。"""
    conn = connect(db_path)
    try:
        with transaction(conn):
            conn.execute("UPDATE teaching_paths SET status = ? WHERE id = ?", (status, path_id))
    finally:
        conn.close()


def _load_sample(path: Path) -> dict[str, Any]:
    """读取 UTF-8 JSON 样板并断言顶层为对象。"""
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


# ---------------------------------------------------------------------------
# A. 模型层约束
# ---------------------------------------------------------------------------


def test_schema_enums_and_defaults() -> None:
    assert [item.value for item in TeachingPathStatus] == ["draft", "active", "archived"]
    assert [item.value for item in TeachingPathKind] == ["normal", "skip", "pending"]
    assert TeachingPathKind is TeachingPath
    assert TeachingPathKind.SKIP is TeachingPath.SKIP
    assert Subject.PHYSICS.value == "physics"
    assert Stage.SENIOR.value == "senior"

    rule = VolumeRule.model_validate({"volume": "V", "teaching_path": "skip"})
    assert rule.volume == "V"
    assert rule.teaching_path is TeachingPathKind.SKIP
    assert rule.note is None

    override = NodeOverride.model_validate({"node_id": "kn_1", "teaching_path": "pending"})
    assert override.note is None

    created = TeachingPathCreate.model_validate(
        {"name": "配置", "subject": "physics", "stage": "senior"}
    )
    assert created.description is None
    assert created.volume_rules == []
    assert created.node_overrides == []
    assert created.is_default is False

    update = TeachingPathUpdate.model_validate({})
    assert update.model_fields_set == set()
    assert update.name is None and update.description is None
    cleared = TeachingPathUpdate.model_validate({"description": None})
    assert cleared.model_fields_set == {"description"}
    assert cleared.description is None
    partial = TeachingPathUpdate.model_validate({"name": "新名称", "is_default": True})
    assert partial.model_fields_set == {"name", "is_default"}
    assert partial.is_default is True

    change = ApplyNodeChange.model_validate(
        {
            "node_id": "kn_1",
            "name": "节点",
            "volume": None,
            "from_path": "normal",
            "to_path": "skip",
            "changed": True,
        }
    )
    assert change.from_path is TeachingPathKind.NORMAL
    assert change.to_path is TeachingPathKind.SKIP
    assert change.volume is None


def test_schema_models_forbid_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        VolumeRule.model_validate({"volume": "V", "teaching_path": "skip", "extra": 1})
    with pytest.raises(ValidationError):
        NodeOverride.model_validate({"node_id": "kn_1", "teaching_path": "skip", "x": 1})
    with pytest.raises(ValidationError):
        TeachingPathCreate.model_validate(
            {"name": "n", "subject": "physics", "stage": "senior", "status": "active"}
        )
    with pytest.raises(ValidationError):
        TeachingPathCreate.model_validate(
            {"name": "n", "subject": "physics", "stage": "senior", "version": 1}
        )
    with pytest.raises(ValidationError):
        TeachingPathCreate.model_validate(
            {"name": "n", "subject": "physics", "stage": "senior", "id": "tp_x"}
        )
    with pytest.raises(ValidationError):
        TeachingPathUpdate.model_validate({"status": "active"})
    with pytest.raises(ValidationError):
        TeachingPathUpdate.model_validate({"unknown": 1})
    with pytest.raises(ValidationError):
        ApplyNodeChange.model_validate(
            {
                "node_id": "kn_1",
                "name": "节点",
                "volume": None,
                "from_path": "normal",
                "to_path": "skip",
                "changed": False,
                "note": "多余",
            }
        )
    with pytest.raises(ValidationError):
        ApplyResultOut.model_validate(
            {"id": "tp_x", "applied": 0, "unchanged": 0, "version": 2, "nodes": [], "extra": 1}
        )


@pytest.mark.parametrize(
    "field_name",
    ["name", "subject", "stage", "volume_rules", "node_overrides", "is_default"],
)
def test_schema_update_rejects_explicit_null_for_non_nullable(field_name: str) -> None:
    with pytest.raises(ValidationError):
        TeachingPathUpdate.model_validate({field_name: None})


def test_schema_length_boundaries() -> None:
    # name: 1..200
    assert (
        TeachingPathCreate.model_validate({"name": "n", "subject": "math", "stage": "other"}).name
        == "n"
    )
    assert (
        len(
            TeachingPathCreate.model_validate(
                {"name": "n" * 200, "subject": "math", "stage": "other"}
            ).name
        )
        == 200
    )
    for bad_name in ("", "n" * 201):
        with pytest.raises(ValidationError):
            TeachingPathCreate.model_validate(
                {"name": bad_name, "subject": "math", "stage": "other"}
            )
    # description: <= 2000
    assert (
        len(
            TeachingPathCreate.model_validate(
                {"name": "n", "subject": "math", "stage": "other", "description": "d" * 2000}
            ).description
            or ""
        )
        == 2000
    )
    with pytest.raises(ValidationError):
        TeachingPathCreate.model_validate(
            {"name": "n", "subject": "math", "stage": "other", "description": "d" * 2001}
        )
    # volume: 1..100；note: <= 500
    assert VolumeRule.model_validate({"volume": "v", "teaching_path": "normal"}).volume == "v"
    assert (
        len(VolumeRule.model_validate({"volume": "v" * 100, "teaching_path": "normal"}).volume)
        == 100
    )
    for bad_rule in (
        {"volume": "", "teaching_path": "normal"},
        {"volume": "v" * 101, "teaching_path": "normal"},
        {"volume": "v", "teaching_path": "normal", "note": "x" * 501},
        {"volume": "v", "teaching_path": "unknown"},
        {"volume": "v"},
        {"teaching_path": "normal"},
    ):
        with pytest.raises(ValidationError):
            VolumeRule.model_validate(bad_rule)
    assert (
        VolumeRule.model_validate(
            {"volume": "v", "teaching_path": "normal", "note": "x" * 500}
        ).note
        == "x" * 500
    )
    # node_id: 1..200；note: <= 500
    assert NodeOverride.model_validate({"node_id": "k", "teaching_path": "skip"}).node_id == "k"
    assert (
        len(NodeOverride.model_validate({"node_id": "k" * 200, "teaching_path": "skip"}).node_id)
        == 200
    )
    for bad_override in (
        {"node_id": "", "teaching_path": "skip"},
        {"node_id": "k" * 201, "teaching_path": "skip"},
        {"node_id": "k", "teaching_path": "skip", "note": "x" * 501},
        {"node_id": "k", "teaching_path": "bogus"},
        {"node_id": "k"},
        {"teaching_path": "skip"},
    ):
        with pytest.raises(ValidationError):
            NodeOverride.model_validate(bad_override)


def test_schema_rejects_invalid_enums() -> None:
    for bad in (
        {"name": "n", "subject": "astrology", "stage": "senior"},
        {"name": "n", "subject": "physics", "stage": "college"},
        {"name": "", "subject": "physics", "stage": "senior"},
        {"name": "n", "subject": "physics", "stage": "senior", "volume_rules": "not-a-list"},
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "V", "teaching_path": "paused"}],
        },
    ):
        with pytest.raises(ValidationError):
            TeachingPathCreate.model_validate(bad)


# ---------------------------------------------------------------------------
# B. 鉴权与基础 CRUD
# ---------------------------------------------------------------------------


def test_write_routes_require_bearer(env: SimpleNamespace, admin: dict[str, str]) -> None:
    config = _create(env, admin, name="需鉴权的配置")
    path_id = config["id"]
    node = _make_node(env, name="未受影响的节点", volume="V", teaching_path="normal")
    _backdate_nodes(env.db_path, [node["id"]])

    bad_headers: tuple[dict[str, str] | None, ...] = (
        None,
        {},
        {"Authorization": "Bearer not-a-real-token"},
        {"Authorization": "Bearer "},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "test-token-usr_admin"},
    )
    for headers in bad_headers:
        post = env.client.post("/api/v1/teaching-paths", json=_base_payload(), headers=headers)
        _assert_error(post, 401, "UNAUTHENTICATED")
        patch = _patch(env, headers, path_id, {"name": "被拒绝的改名"})
        _assert_error(patch, 401, "UNAUTHENTICATED")
        delete = env.client.delete(f"/api/v1/teaching-paths/{path_id}", headers=headers)
        _assert_error(delete, 401, "UNAUTHENTICATED")
        apply = _apply(env, headers, path_id)
        _assert_error(apply, 401, "UNAUTHENTICATED")

    # 401 不产生任何副作用。
    after = _get_config(env, path_id)
    assert after == config
    row = _node_row(env.db_path, node["id"])
    assert row["teaching_path"] == "normal"
    assert row["version"] == 1
    assert row["updated_at"] == _OLD_TIME
    assert _audit_rows(env.db_path, path_id) == []
    assert len(_list_configs(env)["items"]) == 1

    # 读路由公开：不带 Authorization 也能读。
    public_get = env.client.get(f"/api/v1/teaching-paths/{path_id}")
    assert public_get.status_code == 200
    assert public_get.json() == config
    public_list = env.client.get("/api/v1/teaching-paths")
    assert public_list.status_code == 200
    assert [item["id"] for item in public_list.json()["items"]] == [path_id]


def test_member_can_create_update_and_apply(env: SimpleNamespace, member: dict[str, str]) -> None:
    created = _create(
        env,
        member,
        name="成员创建的配置",
        volume_rules=[{"volume": "V", "teaching_path": "skip", "note": "成员规则"}],
        is_default=True,
    )
    assert created["created_by"] == "usr_member"
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["is_default"] is True

    patched = _patch(env, member, created["id"], {"description": "成员补充的说明"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["description"] == "成员补充的说明"
    assert patched.json()["version"] == 2

    node = _make_node(env, name="成员应用的节点", volume="V", teaching_path="normal")
    applied = _apply(env, member, created["id"])
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result["applied"] == 1
    assert result["unchanged"] == 0
    node_after = _node_row(env.db_path, node["id"])
    assert node_after["teaching_path"] == "skip"
    assert node_after["teaching_path_note"] == "成员规则"
    assert node_after["version"] == 2
    audit = _audit_rows(env.db_path, created["id"])
    assert len(audit) == 1
    assert audit[0]["submitted_by"] == "usr_member"

    deleted = env.client.delete(f"/api/v1/teaching-paths/{created['id']}", headers=member)
    assert deleted.status_code == 204
    assert deleted.content == b""


def test_create_returns_defaults_and_server_fields(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    before = datetime.now(UTC) - timedelta(seconds=5)
    created = _create(env, admin, name="默认值配置")
    after = datetime.now(UTC) + timedelta(seconds=5)

    assert TP_ID_RE.match(created["id"])
    assert created["name"] == "默认值配置"
    assert created["subject"] == "physics"
    assert created["stage"] == "senior"
    assert created["description"] is None
    assert created["volume_rules"] == []
    assert created["node_overrides"] == []
    assert created["is_default"] is False
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["created_by"] == "usr_admin"
    assert created["created_at"] == created["updated_at"]
    created_at = _assert_utc_iso(created["created_at"])
    assert before <= created_at <= after

    # 落库原始值：is_default 存 0、status=draft、version=1、JSON 列为数组文本。
    raw = _config_row(env.db_path, created["id"])
    assert raw["is_default"] == 0
    assert raw["status"] == "draft"
    assert raw["version"] == 1
    assert raw["created_by"] == "usr_admin"
    assert json.loads(raw["volume_rules"]) == []
    assert json.loads(raw["node_overrides"]) == []
    assert raw["created_at"] == created["created_at"]

    assert _get_config(env, created["id"]) == created
    listed = _list_configs(env)
    assert listed["items"] == [created]
    assert listed["next_cursor"] is None


def test_create_roundtrips_full_payload(env: SimpleNamespace, admin: dict[str, str]) -> None:
    volume_rules = [
        {"volume": "人教版 必修第三册", "teaching_path": "skip", "note": "学校教学跳过"},
        {"volume": "选择性必修第二册", "teaching_path": "pending", "note": "需先补修必修三"},
        {"volume": "选择性必修第一册", "teaching_path": "normal"},
    ]
    node_overrides = [
        {"node_id": "kn_manual_1", "teaching_path": "skip", "note": "个别跳过"},
        {"node_id": "kn_manual_2", "teaching_path": "normal"},
    ]
    created = _create(
        env,
        admin,
        name="完整配置（自建）",
        subject="math",
        stage="junior",
        description="含中文与符号：<平面向量> & 'quote'",
        volume_rules=volume_rules,
        node_overrides=node_overrides,
        is_default=True,
    )
    assert created["subject"] == "math"
    assert created["stage"] == "junior"
    assert created["description"] == "含中文与符号：<平面向量> & 'quote'"
    # 响应模型对省略的 note 规范化为 null（字段齐全）。
    expected_rules = [{**rule, "note": rule.get("note")} for rule in volume_rules]
    expected_overrides = [{**item, "note": item.get("note")} for item in node_overrides]
    assert created["volume_rules"] == expected_rules
    assert created["node_overrides"] == expected_overrides
    assert created["is_default"] is True
    assert created["status"] == "draft"
    assert created["version"] == 1

    # 落库 JSON 文本保留中文（ensure_ascii=False），顺序与内容一致。
    raw = _config_row(env.db_path, created["id"])
    assert raw["is_default"] == 1
    assert "人教版 必修第三册" in raw["volume_rules"]
    assert "\\u" not in raw["volume_rules"]
    assert json.loads(raw["volume_rules"]) == expected_rules
    assert json.loads(raw["node_overrides"]) == expected_overrides

    assert _get_config(env, created["id"]) == created


def test_create_rejects_client_supplied_server_fields(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    for extra in (
        {"status": "active"},
        {"status": "draft"},
        {"version": 9},
        {"id": "tp_client_supplied"},
        {"created_by": "usr_other"},
        {"created_at": "2026-01-01T00:00:00.000+00:00"},
        {"updated_at": "2026-01-01T00:00:00.000+00:00"},
        {"unknown_field": 1},
    ):
        response = env.client.post(
            "/api/v1/teaching-paths", json=_base_payload(**extra), headers=admin
        )
        _assert_error(response, 422, "VALIDATION_ERROR")
    assert _list_configs(env)["items"] == []


def test_create_validation_errors(env: SimpleNamespace, admin: dict[str, str]) -> None:
    long_name = "n" * 201
    long_desc = "d" * 2001
    bad_payloads: list[dict[str, Any]] = [
        {"subject": "physics", "stage": "senior"},
        {"name": "n", "stage": "senior"},
        {"name": "n", "subject": "physics"},
        {"name": "", "subject": "physics", "stage": "senior"},
        {"name": long_name, "subject": "physics", "stage": "senior"},
        {"name": "n", "subject": "astrology", "stage": "senior"},
        {"name": "n", "subject": "physics", "stage": "college"},
        {"name": "n", "subject": "physics", "stage": "senior", "description": long_desc},
        {"name": "n", "subject": "physics", "stage": "senior", "volume_rules": "V"},
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "", "teaching_path": "skip"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "v" * 101, "teaching_path": "skip"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "V", "teaching_path": "unknown"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "V", "teaching_path": "skip", "note": "x" * 501}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "V", "teaching_path": "skip", "extra": 1}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "volume_rules": [{"volume": "V"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "node_overrides": [{"node_id": "", "teaching_path": "skip"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "node_overrides": [{"node_id": "k" * 201, "teaching_path": "skip"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "node_overrides": [{"node_id": "kn_1", "teaching_path": "bogus"}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "node_overrides": [{"node_id": "kn_1", "teaching_path": "skip", "note": "x" * 501}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "node_overrides": [{"node_id": "kn_1", "teaching_path": "skip", "x": 1}],
        },
        {
            "name": "n",
            "subject": "physics",
            "stage": "senior",
            "node_overrides": [{"teaching_path": "skip"}],
        },
        {"name": "n", "subject": "physics", "stage": "senior", "is_default": "maybe"},
        {"name": 123, "subject": "physics", "stage": "senior"},
    ]
    for payload in bad_payloads:
        response = env.client.post("/api/v1/teaching-paths", json=payload, headers=admin)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    # 非对象请求体同样 422 统一格式。
    for raw_body in ("[]", '"text"', "{bad json"):
        response = env.client.post(
            "/api/v1/teaching-paths",
            content=raw_body,
            headers={**admin, "Content-Type": "application/json"},
        )
        _assert_error(response, 422, "VALIDATION_ERROR")
    assert _list_configs(env)["items"] == []


def test_get_missing_config_returns_404(env: SimpleNamespace) -> None:
    for path_id in ("tp_missing", "tp_" + "0" * 32, "not-a-path-id"):
        response = env.client.get(f"/api/v1/teaching-paths/{path_id}")
        error = _assert_error(response, 404, "TEACHING_PATH_NOT_FOUND")
        assert error["details"] == {}
        assert error["message"] == "Teaching path not found"


def test_patch_updates_fields_and_increments_version(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    created = _create(env, admin, name="待更新配置")
    path_id = created["id"]

    response = _patch(env, admin, path_id, {"name": "改名后的配置"})
    assert response.status_code == 200, response.text
    first = response.json()
    _assert_config(first)
    assert first["name"] == "改名后的配置"
    assert first["version"] == 2
    assert first["status"] == "draft"
    assert first["created_by"] == "usr_admin"
    assert first["created_at"] == created["created_at"]
    _assert_utc_iso(first["updated_at"])
    for field_name in ("subject", "stage", "description", "volume_rules", "node_overrides"):
        assert first[field_name] == created[field_name]

    # 修改说明、规则、覆盖、is_default、subject、stage。
    response = _patch(
        env,
        admin,
        path_id,
        {
            "description": "新的说明",
            "volume_rules": [{"volume": "V", "teaching_path": "skip", "note": "跳过"}],
            "node_overrides": [{"node_id": "kn_x", "teaching_path": "normal", "note": "覆盖"}],
            "is_default": True,
            "subject": "math",
            "stage": "junior",
        },
    )
    assert response.status_code == 200, response.text
    second = response.json()
    _assert_config(second)
    assert second["version"] == 3
    assert second["description"] == "新的说明"
    assert second["volume_rules"] == [{"volume": "V", "teaching_path": "skip", "note": "跳过"}]
    assert second["node_overrides"] == [
        {"node_id": "kn_x", "teaching_path": "normal", "note": "覆盖"}
    ]
    assert second["is_default"] is True
    assert second["subject"] == "math"
    assert second["stage"] == "junior"
    assert second["name"] == "改名后的配置"
    assert _get_config(env, path_id) == second

    # description 显式 null 表示清空，version 继续自增。
    response = _patch(env, admin, path_id, {"description": None})
    assert response.status_code == 200, response.text
    third = response.json()
    assert third["description"] is None
    assert third["version"] == 4
    assert third["name"] == "改名后的配置"
    assert third["volume_rules"] == second["volume_rules"]
    assert _get_config(env, path_id) == third


def test_patch_empty_body_and_missing_config(env: SimpleNamespace, admin: dict[str, str]) -> None:
    created = _create(env, admin, name="空更新测试")
    path_id = created["id"]

    response = _patch(env, admin, path_id, {})
    error = _assert_error(response, 400, "EMPTY_UPDATE")
    assert error["details"] == {}
    assert _get_config(env, path_id) == created
    assert _config_row(env.db_path, path_id)["version"] == 1

    # 不存在的配置：即使 body 为空也先 404；合法 body 同样 404。
    for path_id_missing, body in (
        ("tp_missing", {}),
        ("tp_missing", {"name": "不会生效"}),
        ("tp_" + "f" * 32, {"description": None}),
    ):
        response = _patch(env, admin, path_id_missing, body)
        error = _assert_error(response, 404, "TEACHING_PATH_NOT_FOUND")
        assert error["details"] == {}


def test_patch_validation_errors_leave_data_unchanged(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    created = _create(
        env,
        admin,
        name="不可被非法 PATCH 修改",
        description="原说明",
        volume_rules=[{"volume": "V", "teaching_path": "skip", "note": "原备注"}],
    )
    path_id = created["id"]
    bad_bodies: list[dict[str, Any]] = [
        {"status": "active"},
        {"version": 99},
        {"id": "tp_other"},
        {"created_by": "usr_other"},
        {"created_at": "2026-01-01T00:00:00.000+00:00"},
        {"updated_at": "2026-01-01T00:00:00.000+00:00"},
        {"unknown_field": "x"},
        {"name": None},
        {"subject": None},
        {"stage": None},
        {"volume_rules": None},
        {"node_overrides": None},
        {"is_default": None},
        {"name": ""},
        {"name": "n" * 201},
        {"subject": "astrology"},
        {"stage": "college"},
        {"description": "d" * 2001},
        {"volume_rules": [{"volume": "", "teaching_path": "skip"}]},
        {"volume_rules": [{"volume": "V", "teaching_path": "paused"}]},
        {"volume_rules": [{"volume": "V", "teaching_path": "skip", "note": "x" * 501}]},
        {"volume_rules": "V"},
        {"node_overrides": [{"node_id": "", "teaching_path": "skip"}]},
        {"node_overrides": [{"node_id": "k" * 201, "teaching_path": "skip"}]},
        {"node_overrides": [{"node_id": "kn_1", "teaching_path": "paused"}]},
        {"is_default": "maybe"},
    ]
    for body in bad_bodies:
        response = _patch(env, admin, path_id, body)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    after = _get_config(env, path_id)
    assert after == created
    assert _config_row(env.db_path, path_id)["version"] == 1


def test_delete_config_and_missing(env: SimpleNamespace, admin: dict[str, str]) -> None:
    first = _create(env, admin, name="配置一")
    second = _create(env, admin, name="配置二")
    response = env.client.delete(f"/api/v1/teaching-paths/{first['id']}", headers=admin)
    assert response.status_code == 204
    assert response.content == b""
    _assert_error(
        env.client.get(f"/api/v1/teaching-paths/{first['id']}"),
        404,
        "TEACHING_PATH_NOT_FOUND",
    )
    listed = _list_configs(env)
    assert [item["id"] for item in listed["items"]] == [second["id"]]
    _assert_error(
        env.client.delete(f"/api/v1/teaching-paths/{first['id']}", headers=admin),
        404,
        "TEACHING_PATH_NOT_FOUND",
    )
    _assert_error(
        env.client.delete("/api/v1/teaching-paths/tp_missing", headers=admin),
        404,
        "TEACHING_PATH_NOT_FOUND",
    )
    assert _list_configs(env)["items"] == [second]


def test_delete_does_not_revert_applied_marks(env: SimpleNamespace, admin: dict[str, str]) -> None:
    created = _create(
        env,
        admin,
        name="应用后删除",
        volume_rules=[{"volume": "V", "teaching_path": "skip", "note": "跳过"}],
    )
    node = _make_node(env, name="已应用节点", volume="V", teaching_path="normal")
    applied = _apply(env, admin, created["id"])
    assert applied.status_code == 200
    assert _node_row(env.db_path, node["id"])["teaching_path"] == "skip"

    deleted = env.client.delete(f"/api/v1/teaching-paths/{created['id']}", headers=admin)
    assert deleted.status_code == 204
    row = _node_row(env.db_path, node["id"])
    assert row["teaching_path"] == "skip"
    assert row["teaching_path_note"] == "跳过"
    assert row["version"] == 2
    # 配置删除后，已写审计仍保留。
    assert len(_audit_rows(env.db_path, created["id"])) == 1


# ---------------------------------------------------------------------------
# C. 列表分页、过滤与 is_default 互斥
# ---------------------------------------------------------------------------


def test_list_pagination_is_stable_id_ascending(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    created_ids: list[str] = []
    for index in range(5):
        item = _create(env, admin, name=f"分页配置-{index}")
        created_ids.append(item["id"])

    full = _list_configs(env)
    assert [item["id"] for item in full["items"]] == sorted(created_ids)
    assert full["next_cursor"] is None

    for page_size in (1, 2, 3):
        collected: list[str] = []
        cursor: str | None = None
        pages = 0
        while True:
            params: dict[str, Any] = {"limit": page_size}
            if cursor is not None:
                params["cursor"] = cursor
            page = _list_configs(env, **params)
            assert len(page["items"]) <= page_size
            collected.extend(item["id"] for item in page["items"])
            pages += 1
            if page["next_cursor"] is None:
                break
            assert page["next_cursor"] == page["items"][-1]["id"]
            cursor = page["next_cursor"]
        assert collected == sorted(created_ids)
        assert pages == (5 + page_size - 1) // page_size

    # 末页之后：cursor 为最后一条 id → 空列表、next_cursor None。
    tail = _list_configs(env, cursor=sorted(created_ids)[-1])
    assert tail == {"items": [], "next_cursor": None, "total": 5}
    # limit 上下界：1 与 200 合法。
    assert len(_list_configs(env, limit=1)["items"]) == 1
    assert len(_list_configs(env, limit=200)["items"]) == 5


def test_list_filters_subject_stage_status(env: SimpleNamespace, admin: dict[str, str]) -> None:
    p_senior_a = _create(env, admin, name="物理高中A", subject="physics", stage="senior")
    m_senior = _create(env, admin, name="数学高中", subject="math", stage="senior")
    p_senior_b = _create(env, admin, name="物理高中B", subject="physics", stage="senior")
    p_junior = _create(env, admin, name="物理初中", subject="physics", stage="junior")
    c_senior = _create(env, admin, name="化学高中", subject="chemistry", stage="senior")

    _set_config_status(env.db_path, p_senior_a["id"], "active")
    _set_config_status(env.db_path, m_senior["id"], "archived")
    _set_config_status(env.db_path, p_junior["id"], "active")

    def ids(**params: Any) -> list[str]:
        return [item["id"] for item in _list_configs(env, **params)["items"]]

    assert ids(subject="physics") == sorted([p_senior_a["id"], p_senior_b["id"], p_junior["id"]])
    assert ids(subject="math") == [m_senior["id"]]
    assert ids(stage="junior") == [p_junior["id"]]
    assert ids(subject="physics", stage="senior") == sorted([p_senior_a["id"], p_senior_b["id"]])
    assert ids(status="draft") == sorted([p_senior_b["id"], c_senior["id"]])
    assert ids(status="active") == sorted([p_senior_a["id"], p_junior["id"]])
    assert ids(status="archived") == [m_senior["id"]]
    assert ids(subject="physics", status="active") == sorted([p_senior_a["id"], p_junior["id"]])
    assert ids(subject="physics", stage="junior", status="draft") == []
    assert ids(subject="biology") == []

    # 过滤 + 分页：物理高中两条，limit=1 翻页。
    first = _list_configs(env, subject="physics", stage="senior", limit=1)
    assert len(first["items"]) == 1
    assert first["next_cursor"] == first["items"][0]["id"]
    second = _list_configs(
        env, subject="physics", stage="senior", limit=1, cursor=first["next_cursor"]
    )
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {
        p_senior_a["id"],
        p_senior_b["id"],
    }
    # 返回对象完整、状态为 SQL 设置的过滤值。
    active_items = _list_configs(env, status="active")["items"]
    assert all(item["status"] == "active" for item in active_items)


def test_list_query_validation_and_cursor_injection(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    kept = _create(env, admin, name="游标注入下的配置")
    bad_params: tuple[dict[str, Any], ...] = (
        {"subject": "astrology"},
        {"subject": "physics' OR '1'='1"},
        {"stage": "college"},
        {"stage": "senior'; DROP TABLE teaching_paths; --"},
        {"status": "published"},
        {"status": "draft' OR '1'='1"},
        {"limit": 0},
        {"limit": 201},
        {"limit": -1},
        {"limit": "abc"},
    )
    for params in bad_params:
        response = env.client.get("/api/v1/teaching-paths", params=params)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    # 非法游标只是普通字符串比较：200、结构正常、不执行 SQL、表仍在。
    for cursor in ("' OR '1'='1", '"; DROP TABLE teaching_paths; --', "tp_%27", "中文游标"):
        response = env.client.get("/api/v1/teaching-paths", params={"cursor": cursor})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert set(payload) == {"items", "next_cursor", "total"}
        for item in payload["items"]:
            _assert_config(item)
    assert _get_config(env, kept["id"]) == kept


def test_is_default_is_mutually_exclusive_within_subject_and_stage(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    a = _create(
        env, admin, name="物理高中默认A", subject="physics", stage="senior", is_default=True
    )
    assert a["is_default"] is True
    b = _create(
        env, admin, name="物理高中默认B", subject="physics", stage="senior", is_default=True
    )
    assert b["is_default"] is True
    # 同组旧默认被置 0；只改标记，不动旧行 version。
    a_after = _get_config(env, a["id"])
    assert a_after["is_default"] is False
    assert a_after["version"] == 1
    assert _config_row(env.db_path, a["id"])["is_default"] == 0
    assert _config_row(env.db_path, b["id"])["is_default"] == 1

    # 不同学科 / 不同学段互不影响。
    c = _create(env, admin, name="数学高中默认", subject="math", stage="senior", is_default=True)
    d = _create(env, admin, name="物理初中默认", subject="physics", stage="junior", is_default=True)
    e = _create(
        env, admin, name="物理高中非默认", subject="physics", stage="senior", is_default=False
    )
    assert _get_config(env, b["id"])["is_default"] is True
    assert _get_config(env, c["id"])["is_default"] is True
    assert _get_config(env, d["id"])["is_default"] is True
    assert _get_config(env, e["id"])["is_default"] is False

    # PATCH 显式 is_default=true：同组其他行置 0，自身 version+1。
    response = _patch(env, admin, a["id"], {"is_default": True})
    assert response.status_code == 200, response.text
    a_patched = response.json()
    assert a_patched["is_default"] is True
    assert a_patched["version"] == 2
    assert _get_config(env, b["id"])["is_default"] is False
    assert _get_config(env, d["id"])["is_default"] is True
    assert _get_config(env, c["id"])["is_default"] is True
    assert _get_config(env, e["id"])["is_default"] is False

    # PATCH 普通字段（is_default=false 的行）不应误清同组默认。
    response = _patch(env, admin, e["id"], {"name": "只改名字"})
    assert response.status_code == 200
    assert response.json()["is_default"] is False
    assert _get_config(env, a["id"])["is_default"] is True

    # PATCH 显式 is_default=false：只取消自身，不提升/不改其他行。
    response = _patch(env, admin, a["id"], {"is_default": False})
    assert response.status_code == 200
    assert response.json()["is_default"] is False
    assert _get_config(env, a["id"])["version"] == 3
    assert _get_config(env, b["id"])["is_default"] is False
    assert _get_config(env, d["id"])["is_default"] is True
    assert _get_config(env, c["id"])["is_default"] is True

    # PATCH c is_default=true（已是 true）：version+1，不波及其他学科组。
    response = _patch(env, admin, c["id"], {"is_default": True})
    assert response.status_code == 200
    assert response.json()["is_default"] is True
    assert response.json()["version"] == 2
    assert _get_config(env, d["id"])["is_default"] is True
    assert _get_config(env, a["id"])["is_default"] is False

    # 把默认配置 c 改到 physics/senior：合并后仍为默认，按新组互斥。
    response = _patch(env, admin, c["id"], {"subject": "physics"})
    assert response.status_code == 200, response.text
    moved = response.json()
    assert moved["subject"] == "physics"
    assert moved["stage"] == "senior"
    assert moved["is_default"] is True
    assert moved["version"] == 3
    for other_id in (a["id"], b["id"], e["id"]):
        assert _get_config(env, other_id)["is_default"] is False
    # math/senior 组已无默认行；physics/junior 的 d 不受影响。
    assert _get_config(env, d["id"])["is_default"] is True

    # 删除默认配置不会自动提升其他行；再建默认仍正常互斥。
    deleted = env.client.delete(f"/api/v1/teaching-paths/{c['id']}", headers=admin)
    assert deleted.status_code == 204
    assert all(
        item["is_default"] is False
        for item in _list_configs(env, subject="physics", stage="senior")["items"]
    )
    f = _create(
        env, admin, name="物理高中默认F", subject="physics", stage="senior", is_default=True
    )
    assert f["is_default"] is True
    assert _get_config(env, d["id"])["is_default"] is True


# ---------------------------------------------------------------------------
# D. apply：册次规则、覆盖优先级、unchanged、版本、审计、幂等、范围与并发
# ---------------------------------------------------------------------------


def test_apply_physics_sample_real_volume_and_d4_variants(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    sample = _load_sample(PHYSICS_SAMPLE_PATH)
    created = _create(env, admin, **sample)
    assert created["volume_rules"] == [
        {**rule, "note": rule.get("note")} for rule in sample["volume_rules"]
    ]

    # (key, subject, stage, volume, 初始 path, 初始 note, 期望 path, 期望 note, 是否在范围内)
    specs: list[tuple[str, str, str, str | None, str, str | None, str, str | None, bool]] = [
        (
            "req3_real",
            "physics",
            "senior",
            "人教版 必修第三册",
            "normal",
            None,
            "skip",
            "学校教学跳过",
            True,
        ),
        (
            "sel1_real",
            "physics",
            "senior",
            "人教版 选择性必修第一册",
            "skip",
            "旧备注",
            "normal",
            None,
            True,
        ),
        (
            "sel2_real",
            "physics",
            "senior",
            "人教版 选择性必修第二册",
            "normal",
            None,
            "pending",
            "需先补修必修三",
            True,
        ),
        (
            "req3_plain",
            "physics",
            "senior",
            "必修第三册",
            "pending",
            "旧备注",
            "skip",
            "学校教学跳过",
            True,
        ),
        (
            "sel1_plain",
            "physics",
            "senior",
            "选择性必修第一册",
            "skip",
            "旧备注",
            "normal",
            None,
            True,
        ),
        (
            "sel2_plain",
            "physics",
            "senior",
            "选择性必修第二册",
            "normal",
            None,
            "pending",
            "需先补修必修三",
            True,
        ),
        (
            "req3_nospace",
            "physics",
            "senior",
            "人教版必修第三册",
            "normal",
            None,
            "skip",
            "学校教学跳过",
            True,
        ),
        (
            "sel1_nospace",
            "physics",
            "senior",
            "人教版选择性必修第一册",
            "skip",
            "旧备注",
            "normal",
            None,
            True,
        ),
        (
            "sel2_nospace",
            "physics",
            "senior",
            "人教版选择性必修第二册",
            "normal",
            None,
            "pending",
            "需先补修必修三",
            True,
        ),
        (
            "req1",
            "physics",
            "senior",
            "人教版必修第一册",
            "normal",
            None,
            "normal",
            None,
            True,
        ),
        (
            "req2",
            "physics",
            "senior",
            "人教版必修第二册",
            "normal",
            None,
            "normal",
            None,
            True,
        ),
        ("no_volume", "physics", "senior", None, "normal", None, "normal", None, True),
        (
            "other_volume",
            "physics",
            "senior",
            "其他册次",
            "pending",
            "保留备注",
            "pending",
            "保留备注",
            True,
        ),
        (
            "math_same_volume",
            "math",
            "senior",
            "人教版 必修第三册",
            "normal",
            None,
            "normal",
            None,
            False,
        ),
        (
            "junior_same_volume",
            "physics",
            "junior",
            "人教版 必修第三册",
            "normal",
            None,
            "normal",
            None,
            False,
        ),
    ]
    nodes: dict[str, dict[str, Any]] = {}
    for key, subject, stage, volume, initial_path, initial_note, _, _, _ in specs:
        nodes[key] = _make_node(
            env,
            name=f"物理样板节点-{key}",
            subject=subject,
            stage=stage,
            volume=volume,
            teaching_path=initial_path,
            teaching_path_note=initial_note,
        )
    _backdate_nodes(env.db_path, [node["id"] for node in nodes.values()])

    response = _apply(env, admin, created["id"])
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    ApplyResultOut.model_validate(result)
    assert set(result) == {"id", "applied", "unchanged", "version", "nodes"}
    assert result["id"] == created["id"]
    assert result["applied"] == 9
    assert result["unchanged"] == 4
    assert result["version"] == 2

    in_scope = [spec for spec in specs if spec[8]]
    assert len(result["nodes"]) == len(in_scope) == 13
    node_ids = [entry["node_id"] for entry in result["nodes"]]
    assert node_ids == sorted(node_ids)
    assert set(node_ids) == {nodes[spec[0]]["id"] for spec in in_scope}
    by_id = {entry["node_id"]: entry for entry in result["nodes"]}
    for spec in specs:
        (
            key,
            _,
            _,
            volume,
            initial_path,
            initial_note,
            expected_path,
            expected_note,
            scope_member,
        ) = spec
        expected_changed = initial_path != expected_path or expected_note != initial_note
        if scope_member:
            entry = by_id[nodes[key]["id"]]
            ApplyNodeChange.model_validate(entry)
            assert set(entry) == {
                "node_id",
                "name",
                "volume",
                "from_path",
                "to_path",
                "changed",
            }
            assert entry["node_id"] == nodes[key]["id"]
            assert entry["name"] == nodes[key]["name"]
            assert entry["volume"] == volume
            assert entry["from_path"] == initial_path
            assert entry["to_path"] == expected_path
            assert entry["changed"] is expected_changed

        row = _node_row(env.db_path, nodes[key]["id"])
        if scope_member and expected_changed:
            assert row["teaching_path"] == expected_path
            assert row["teaching_path_note"] == expected_note
            assert row["version"] == 2
            _assert_utc_iso(row["updated_at"])
            assert row["updated_at"] != _OLD_TIME
        else:
            # 初始值与目标一致（req1/req2/no_volume/other_volume）或范围外节点：不写。
            assert row["teaching_path"] == initial_path
            assert row["teaching_path_note"] == (expected_note if scope_member else None)
            assert row["version"] == 1
            assert row["updated_at"] == _OLD_TIME

    # 范围外节点明确不被改写（同册次字符串也不生效）。
    for key in ("math_same_volume", "junior_same_volume"):
        row = _node_row(env.db_path, nodes[key]["id"])
        assert row["teaching_path"] == "normal"
        assert row["teaching_path_note"] is None
        assert row["version"] == 1
        assert row["updated_at"] == _OLD_TIME

    # 审计：11 列齐全、固定字段、details 计数与 target_version。
    audits = _audit_rows(env.db_path, created["id"])
    assert len(audits) == 1
    audit = audits[0]
    assert AUDIT_ID_RE.match(audit["id"])
    assert set(audit) == {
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
    }
    assert audit["target_type"] == "other"
    assert audit["target_id"] == created["id"]
    assert audit["action"] == "apply_teaching_path"
    assert audit["submitted_by"] == "usr_admin"
    assert audit["reviewed_by"] is None
    assert audit["decision"] == "not_applicable"
    assert audit["comment"] is None
    assert audit["details"] == {"applied": 9, "unchanged": 4}
    assert audit["target_version"] == 2
    _assert_utc_iso(audit["created_at"])

    # 配置行 version+1、updated_at 刷新，其余字段不变。
    after_config = _get_config(env, created["id"])
    assert after_config["version"] == 2
    assert after_config["updated_at"] == audit["created_at"]
    assert after_config["status"] == "draft"
    assert after_config["is_default"] is True
    assert after_config["volume_rules"] == created["volume_rules"]
    assert after_config["node_overrides"] == created["node_overrides"]
    assert after_config["created_at"] == created["created_at"]

    # 重复 apply 幂等：节点不再写，配置版本与审计仍推进。
    first_updated = {key: _node_row(env.db_path, nodes[key]["id"])["updated_at"] for key in nodes}
    first_versions = {key: _node_row(env.db_path, nodes[key]["id"])["version"] for key in nodes}
    again = _apply(env, admin, created["id"])
    assert again.status_code == 200, again.text
    second: dict[str, Any] = again.json()
    ApplyResultOut.model_validate(second)
    assert second["id"] == created["id"]
    assert second["applied"] == 0
    assert second["unchanged"] == 13
    assert second["version"] == 3
    assert len(second["nodes"]) == 13
    for entry in second["nodes"]:
        assert entry["changed"] is False
        assert entry["from_path"] == entry["to_path"]
    for spec in in_scope:
        key = spec[0]
        entry = {item["node_id"]: item for item in second["nodes"]}[nodes[key]["id"]]
        assert entry["to_path"] == spec[6]
        assert _node_row(env.db_path, nodes[key]["id"])["version"] == first_versions[key]
        assert _node_row(env.db_path, nodes[key]["id"])["updated_at"] == first_updated[key]
    audits = _audit_rows(env.db_path, created["id"])
    assert len(audits) == 2
    assert [item["target_version"] for item in audits] == [2, 3]
    assert audits[1]["details"] == {"applied": 0, "unchanged": 13}
    assert _get_config(env, created["id"])["version"] == 3


def test_apply_math_sample_only_affects_math_senior(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    math_sample = _load_sample(MATH_SAMPLE_PATH)
    math_config = _create(env, admin, **math_sample)
    physics_config = _create(env, admin, **_load_sample(PHYSICS_SAMPLE_PATH))
    # 两份样板各自是所属 subject 的默认配置，互不干扰。
    assert math_config["is_default"] is True
    assert physics_config["is_default"] is True
    assert _get_config(env, math_config["id"])["is_default"] is True
    assert _get_config(env, physics_config["id"])["is_default"] is True

    a = _make_node(
        env,
        name="数学·人教A版必修第二册",
        subject="math",
        volume="人教A版必修第二册",
        teaching_path="skip",
        teaching_path_note="旧备注",
    )
    b = _make_node(
        env,
        name="数学·必修第二册",
        subject="math",
        volume="必修第二册",
        teaching_path="pending",
    )
    c = _make_node(
        env,
        name="数学·必修第一册（不在规则内）",
        subject="math",
        volume="人教A版必修第一册",
        teaching_path="skip",
        teaching_path_note="保留备注",
    )
    d = _make_node(
        env,
        name="数学·无册次节点",
        subject="math",
        volume=None,
        teaching_path="normal",
    )
    physics_same_volume = _make_node(
        env,
        name="物理·同册次字符串",
        subject="physics",
        volume="人教A版必修第二册",
        teaching_path="skip",
        teaching_path_note="旧备注",
    )
    math_junior = _make_node(
        env,
        name="数学·初中同册次",
        subject="math",
        stage="junior",
        volume="必修第二册",
        teaching_path="skip",
        teaching_path_note="旧备注",
    )
    all_nodes = [a, b, c, d, physics_same_volume, math_junior]
    _backdate_nodes(env.db_path, [node["id"] for node in all_nodes])

    response = _apply(env, admin, math_config["id"])
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    ApplyResultOut.model_validate(result)
    assert result["id"] == math_config["id"]
    assert result["applied"] == 2
    assert result["unchanged"] == 2
    assert result["version"] == 2
    assert [entry["node_id"] for entry in result["nodes"]] == sorted(
        [a["id"], b["id"], c["id"], d["id"]]
    )
    entries = {entry["node_id"]: entry for entry in result["nodes"]}
    assert entries[a["id"]]["from_path"] == "skip"
    assert entries[a["id"]]["to_path"] == "normal"
    assert entries[a["id"]]["changed"] is True
    assert entries[b["id"]]["from_path"] == "pending"
    assert entries[b["id"]]["to_path"] == "normal"
    assert entries[b["id"]]["changed"] is True
    assert entries[c["id"]]["changed"] is False
    assert entries[d["id"]]["changed"] is False

    row_a = _node_row(env.db_path, a["id"])
    assert row_a["teaching_path"] == "normal"
    assert row_a["teaching_path_note"] == "第六章 平面向量及其应用"
    assert row_a["version"] == 2
    _assert_utc_iso(row_a["updated_at"])
    assert row_a["updated_at"] != _OLD_TIME
    row_b = _node_row(env.db_path, b["id"])
    assert row_b["teaching_path"] == "normal"
    assert row_b["teaching_path_note"] == "第六章 平面向量及其应用"
    assert row_b["version"] == 2
    row_c = _node_row(env.db_path, c["id"])
    assert row_c["teaching_path"] == "skip"
    assert row_c["teaching_path_note"] == "保留备注"
    assert row_c["version"] == 1
    assert row_c["updated_at"] == _OLD_TIME
    row_d = _node_row(env.db_path, d["id"])
    assert row_d["teaching_path"] == "normal"
    assert row_d["teaching_path_note"] is None
    assert row_d["version"] == 1
    assert row_d["updated_at"] == _OLD_TIME

    # 其他学科 / 其他学段节点不被数学样板改写。
    for node in (physics_same_volume, math_junior):
        row = _node_row(env.db_path, node["id"])
        assert row["teaching_path"] == "skip"
        assert row["teaching_path_note"] == "旧备注"
        assert row["version"] == 1
        assert row["updated_at"] == _OLD_TIME

    audit = _audit_rows(env.db_path, math_config["id"])
    assert len(audit) == 1
    assert audit[0]["details"] == {"applied": 2, "unchanged": 2}
    assert audit[0]["target_version"] == 2
    assert audit[0]["submitted_by"] == "usr_admin"

    # 再应用物理样板：只查 physics/senior 节点；该节点册次不在物理规则内 → 0 改写。
    physics_apply = _apply(env, admin, physics_config["id"])
    assert physics_apply.status_code == 200, physics_apply.text
    physics_result: dict[str, Any] = physics_apply.json()
    assert physics_result["applied"] == 0
    assert physics_result["unchanged"] == 1
    assert [entry["node_id"] for entry in physics_result["nodes"]] == [physics_same_volume["id"]]
    assert physics_result["version"] == 2
    row_physics = _node_row(env.db_path, physics_same_volume["id"])
    assert row_physics["teaching_path"] == "skip"
    assert row_physics["teaching_path_note"] == "旧备注"
    assert row_physics["version"] == 1
    assert row_physics["updated_at"] == _OLD_TIME
    # 数学节点不受物理样板影响。
    assert _node_row(env.db_path, a["id"])["teaching_path"] == "normal"
    assert _node_row(env.db_path, a["id"])["version"] == 2
    assert len(_audit_rows(env.db_path, physics_config["id"])) == 1


def test_apply_rule_order_and_override_precedence(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    n_v1 = _make_node(env, name="节点V1带覆盖", volume="V1", teaching_path="normal")
    n_v2 = _make_node(
        env,
        name="节点V2带覆盖",
        volume="V2",
        teaching_path="normal",
        teaching_path_note="旧备注",
    )
    n_v3 = _make_node(
        env,
        name="节点V1仅册次规则",
        volume="V1",
        teaching_path="skip",
        teaching_path_note="旧备注",
    )
    n_v4 = _make_node(
        env,
        name="节点V2仅册次规则",
        volume="V2",
        teaching_path="pending",
        teaching_path_note="旧备注",
    )
    n_v5 = _make_node(
        env,
        name="节点V3不命中",
        volume="V3",
        teaching_path="skip",
        teaching_path_note="保留备注",
    )
    n_v6 = _make_node(env, name="节点无册次", volume=None, teaching_path="normal")
    n_math = _make_node(
        env,
        name="数学节点（覆盖指向它但不在范围）",
        subject="math",
        volume="V1",
        teaching_path="normal",
    )
    all_nodes = [n_v1, n_v2, n_v3, n_v4, n_v5, n_v6, n_math]
    _backdate_nodes(env.db_path, [node["id"] for node in all_nodes])

    volume_rules = [
        {"volume": "V1", "teaching_path": "skip", "note": "先"},
        {"volume": "V1", "teaching_path": "pending"},
        {"volume": "V2", "teaching_path": "pending", "note": "待补"},
        {"volume": "V2", "teaching_path": "skip", "note": "后"},
    ]
    node_overrides = [
        {"node_id": n_v1["id"], "teaching_path": "normal", "note": "覆盖1"},
        {"node_id": n_v1["id"], "teaching_path": "pending", "note": "覆盖2"},
        {"node_id": n_v2["id"], "teaching_path": "normal"},
        {"node_id": "kn_missing_override", "teaching_path": "skip", "note": "不存在的节点"},
        {"node_id": n_math["id"], "teaching_path": "skip", "note": "其他学科节点"},
    ]
    created = _create(
        env,
        admin,
        name="规则顺序与覆盖优先级",
        volume_rules=volume_rules,
        node_overrides=node_overrides,
    )

    response = _apply(env, admin, created["id"])
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    ApplyResultOut.model_validate(result)
    assert result["applied"] == 4
    assert result["unchanged"] == 2
    assert result["version"] == 2
    assert len(result["nodes"]) == 6
    in_scope_ids = sorted(node["id"] for node in (n_v1, n_v2, n_v3, n_v4, n_v5, n_v6))
    assert [entry["node_id"] for entry in result["nodes"]] == in_scope_ids
    entries = {entry["node_id"]: entry for entry in result["nodes"]}
    # n_v1：同 node_id 后一条 override（pending/覆盖2）覆盖先一条与册次规则。
    assert entries[n_v1["id"]]["from_path"] == "normal"
    assert entries[n_v1["id"]]["to_path"] == "pending"
    assert entries[n_v1["id"]]["changed"] is True
    # n_v2：override（normal，无 note）优先于册次规则（skip/后），并把原备注清空。
    assert entries[n_v2["id"]]["from_path"] == "normal"
    assert entries[n_v2["id"]]["to_path"] == "normal"
    assert entries[n_v2["id"]]["changed"] is True
    # n_v3：册次 V1 后一条规则覆盖先一条 → pending，note 缺省 → null。
    assert entries[n_v3["id"]]["from_path"] == "skip"
    assert entries[n_v3["id"]]["to_path"] == "pending"
    assert entries[n_v3["id"]]["changed"] is True
    # n_v4：册次 V2 后一条规则覆盖先一条 → skip/后。
    assert entries[n_v4["id"]]["from_path"] == "pending"
    assert entries[n_v4["id"]]["to_path"] == "skip"
    assert entries[n_v4["id"]]["changed"] is True
    assert entries[n_v5["id"]]["changed"] is False
    assert entries[n_v6["id"]]["changed"] is False

    row_v1 = _node_row(env.db_path, n_v1["id"])
    assert row_v1["teaching_path"] == "pending"
    assert row_v1["teaching_path_note"] == "覆盖2"
    assert row_v1["version"] == 2
    assert row_v1["updated_at"] != _OLD_TIME
    row_v2 = _node_row(env.db_path, n_v2["id"])
    assert row_v2["teaching_path"] == "normal"
    assert row_v2["teaching_path_note"] is None
    assert row_v2["version"] == 2
    row_v3 = _node_row(env.db_path, n_v3["id"])
    assert row_v3["teaching_path"] == "pending"
    assert row_v3["teaching_path_note"] is None
    assert row_v3["version"] == 2
    row_v4 = _node_row(env.db_path, n_v4["id"])
    assert row_v4["teaching_path"] == "skip"
    assert row_v4["teaching_path_note"] == "后"
    assert row_v4["version"] == 2
    row_v5 = _node_row(env.db_path, n_v5["id"])
    assert row_v5["teaching_path"] == "skip"
    assert row_v5["teaching_path_note"] == "保留备注"
    assert row_v5["version"] == 1
    assert row_v5["updated_at"] == _OLD_TIME
    row_v6 = _node_row(env.db_path, n_v6["id"])
    assert row_v6["teaching_path"] == "normal"
    assert row_v6["teaching_path_note"] is None
    assert row_v6["version"] == 1
    assert row_v6["updated_at"] == _OLD_TIME
    # 其他学科节点：即使被 override 点名也不在本次范围，完全不变。
    row_math = _node_row(env.db_path, n_math["id"])
    assert row_math["teaching_path"] == "normal"
    assert row_math["teaching_path_note"] is None
    assert row_math["version"] == 1
    assert row_math["updated_at"] == _OLD_TIME
    # 不存在的 override 被忽略：不产生节点条目、不影响计数。
    assert "kn_missing_override" not in entries
    assert n_math["id"] not in entries

    audit = _audit_rows(env.db_path, created["id"])
    assert len(audit) == 1
    assert audit[0]["details"] == {"applied": 4, "unchanged": 2}
    assert audit[0]["target_version"] == 2

    # 重复 apply：全部 unchanged（含 note-only 变化已被吸收）。
    again = _apply(env, admin, created["id"])
    assert again.status_code == 200
    second: dict[str, Any] = again.json()
    assert second["applied"] == 0
    assert second["unchanged"] == 6
    assert second["version"] == 3
    assert all(entry["changed"] is False for entry in second["nodes"])


def test_apply_note_only_and_path_only_changes(env: SimpleNamespace, admin: dict[str, str]) -> None:
    n_note = _make_node(
        env,
        name="仅备注变化",
        volume="V",
        teaching_path="skip",
        teaching_path_note="旧备注",
    )
    n_path = _make_node(
        env,
        name="仅路径变化",
        volume="W",
        teaching_path="normal",
        teaching_path_note="相同备注",
    )
    n_same = _make_node(
        env,
        name="完全一致",
        volume="X",
        teaching_path="pending",
        teaching_path_note="一致",
    )
    n_null_same = _make_node(env, name="备注同为空", volume="Y", teaching_path="normal")
    n_note_to_null = _make_node(
        env,
        name="备注被规则清空",
        volume="Z",
        teaching_path="normal",
        teaching_path_note="要被清空",
    )
    nodes = [n_note, n_path, n_same, n_null_same, n_note_to_null]
    _backdate_nodes(env.db_path, [node["id"] for node in nodes])
    created = _create(
        env,
        admin,
        name="仅备注或路径变化",
        volume_rules=[
            {"volume": "V", "teaching_path": "skip", "note": "新备注"},
            {"volume": "W", "teaching_path": "pending", "note": "相同备注"},
            {"volume": "X", "teaching_path": "pending", "note": "一致"},
            {"volume": "Y", "teaching_path": "normal"},
            {"volume": "Z", "teaching_path": "normal"},
        ],
    )
    response = _apply(env, admin, created["id"])
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    ApplyResultOut.model_validate(result)
    assert result["applied"] == 3
    assert result["unchanged"] == 2
    entries = {entry["node_id"]: entry for entry in result["nodes"]}
    assert entries[n_note["id"]]["changed"] is True
    assert entries[n_path["id"]]["changed"] is True
    assert entries[n_note_to_null["id"]]["changed"] is True
    assert entries[n_same["id"]]["changed"] is False
    assert entries[n_null_same["id"]]["changed"] is False

    row_note = _node_row(env.db_path, n_note["id"])
    assert row_note["teaching_path"] == "skip"
    assert row_note["teaching_path_note"] == "新备注"
    assert row_note["version"] == 2
    row_path = _node_row(env.db_path, n_path["id"])
    assert row_path["teaching_path"] == "pending"
    assert row_path["teaching_path_note"] == "相同备注"
    assert row_path["version"] == 2
    row_cleared = _node_row(env.db_path, n_note_to_null["id"])
    assert row_cleared["teaching_path"] == "normal"
    assert row_cleared["teaching_path_note"] is None
    assert row_cleared["version"] == 2
    for node in (n_same, n_null_same):
        row = _node_row(env.db_path, node["id"])
        assert row["version"] == 1
        assert row["updated_at"] == _OLD_TIME
    assert _node_row(env.db_path, n_same["id"])["teaching_path_note"] == "一致"
    assert _node_row(env.db_path, n_null_same["id"])["teaching_path_note"] is None
    audit = _audit_rows(env.db_path, created["id"])
    assert len(audit) == 1
    assert audit[0]["details"] == {"applied": 3, "unchanged": 2}


def test_apply_with_no_matching_nodes_and_no_rules(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    math_node = _make_node(
        env, name="其他学科节点", subject="math", volume="不存在的册", teaching_path="normal"
    )
    _backdate_nodes(env.db_path, [math_node["id"]])
    no_target = _create(
        env,
        admin,
        name="没有匹配节点",
        subject="physics",
        stage="senior",
        volume_rules=[{"volume": "不存在的册", "teaching_path": "skip", "note": "跳过"}],
    )
    response = _apply(env, admin, no_target["id"])
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    ApplyResultOut.model_validate(result)
    assert result["applied"] == 0
    assert result["unchanged"] == 0
    assert result["version"] == 2
    assert result["nodes"] == []
    audit = _audit_rows(env.db_path, no_target["id"])
    assert len(audit) == 1
    assert audit[0]["details"] == {"applied": 0, "unchanged": 0}
    assert audit[0]["target_version"] == 2
    row_math = _node_row(env.db_path, math_node["id"])
    assert row_math["version"] == 1
    assert row_math["updated_at"] == _OLD_TIME

    physics_node = _make_node(env, name="空规则下的物理节点", volume="V", teaching_path="normal")
    _backdate_nodes(env.db_path, [physics_node["id"]])
    empty_rules = _create(env, admin, name="无任何规则", subject="physics", stage="senior")
    response = _apply(env, admin, empty_rules["id"])
    assert response.status_code == 200, response.text
    second: dict[str, Any] = response.json()
    assert second["applied"] == 0
    assert second["unchanged"] == 1
    assert second["version"] == 2
    assert len(second["nodes"]) == 1
    assert second["nodes"][0]["node_id"] == physics_node["id"]
    assert second["nodes"][0]["from_path"] == "normal"
    assert second["nodes"][0]["to_path"] == "normal"
    assert second["nodes"][0]["changed"] is False
    row_physics = _node_row(env.db_path, physics_node["id"])
    assert row_physics["version"] == 1
    assert row_physics["updated_at"] == _OLD_TIME
    audit_empty = _audit_rows(env.db_path, empty_rules["id"])
    assert len(audit_empty) == 1
    assert audit_empty[0]["details"] == {"applied": 0, "unchanged": 1}


def test_apply_missing_config_returns_404_without_audit(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    for path_id in ("tp_missing", "tp_" + "0" * 32, "not-a-path-id"):
        response = _apply(env, admin, path_id)
        error = _assert_error(response, 404, "TEACHING_PATH_NOT_FOUND")
        assert error["details"] == {}
    conn = connect(env.db_path)
    try:
        count = conn.execute("SELECT COUNT(*) AS n FROM audit_logs").fetchone()["n"]
    finally:
        conn.close()
    assert count == 0
    assert _list_configs(env)["items"] == []


def test_apply_concurrently_only_one_run_changes_nodes(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    created = _create(
        env,
        admin,
        name="并发应用配置",
        volume_rules=[{"volume": "V", "teaching_path": "skip", "note": "跳过"}],
    )
    node_ids = [
        _make_node(env, name=f"并发节点-{index}", volume="V", teaching_path="normal")["id"]
        for index in range(5)
    ]
    _backdate_nodes(env.db_path, node_ids)
    barrier = threading.Barrier(2)

    def worker() -> dict[str, Any]:
        conn = connect(env.db_path)
        try:
            barrier.wait(timeout=10)
            return tp_repo.apply(conn, created["id"], "usr_admin")
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(int(result["applied"]) for result in results) == [0, 5]
    assert sorted(int(result["unchanged"]) for result in results) == [0, 5]
    # 两个写事务串行：配置版本各 +1，返回 2 与 3。
    assert sorted(int(result["version"]) for result in results) == [2, 3]
    for result in results:
        assert result["id"] == created["id"]
        assert len(result["nodes"]) == 5
        assert [entry["node_id"] for entry in result["nodes"]] == sorted(node_ids)

    # 节点只被改写一次：version 只增 1，updated_at 只刷新一次。
    for node_id in node_ids:
        row = _node_row(env.db_path, node_id)
        assert row["teaching_path"] == "skip"
        assert row["teaching_path_note"] == "跳过"
        assert row["version"] == 2
        _assert_utc_iso(row["updated_at"])
        assert row["updated_at"] != _OLD_TIME
    assert _get_config(env, created["id"])["version"] == 3
    audits = _audit_rows(env.db_path, created["id"])
    assert len(audits) == 2
    assert sorted(audit["target_version"] for audit in audits) == [2, 3]
    assert sorted(
        (audit["details"]["applied"], audit["details"]["unchanged"]) for audit in audits
    ) == [(0, 5), (5, 0)]


# ---------------------------------------------------------------------------
# E. 样板配置 JSON
# ---------------------------------------------------------------------------


def test_sample_json_files_validate_against_teaching_path_create() -> None:
    physics_text = PHYSICS_SAMPLE_PATH.read_text(encoding="utf-8")
    math_text = MATH_SAMPLE_PATH.read_text(encoding="utf-8")
    physics = _load_sample(PHYSICS_SAMPLE_PATH)
    math = _load_sample(MATH_SAMPLE_PATH)

    physics_model = TeachingPathCreate.model_validate(physics)
    math_model = TeachingPathCreate.model_validate(math)
    # 直接按 JSON 文本校验也必须通过（UTF-8、无 BOM、无注释、无多余字段）。
    TeachingPathCreate.model_validate_json(physics_text)
    TeachingPathCreate.model_validate_json(math_text)

    assert set(physics) == {
        "name",
        "subject",
        "stage",
        "description",
        "volume_rules",
        "node_overrides",
        "is_default",
    }
    assert physics_model.name == "高中物理（学校教学路径：跳过必修三）"
    assert physics_model.subject is Subject.PHYSICS
    assert physics_model.stage is Stage.SENIOR
    assert physics_model.is_default is True
    assert physics_model.node_overrides == []
    rules_physics = {
        (rule.volume, rule.teaching_path.value, rule.note) for rule in physics_model.volume_rules
    }
    assert rules_physics == {
        ("人教版 必修第三册", "skip", "学校教学跳过"),
        ("人教版 选择性必修第一册", "normal", None),
        ("人教版 选择性必修第二册", "pending", "需先补修必修三"),
        ("必修第三册", "skip", "学校教学跳过"),
        ("选择性必修第一册", "normal", None),
        ("选择性必修第二册", "pending", "需先补修必修三"),
        ("人教版必修第三册", "skip", "学校教学跳过"),
        ("人教版选择性必修第一册", "normal", None),
        ("人教版选择性必修第二册", "pending", "需先补修必修三"),
    }
    assert len(physics_model.volume_rules) == 9
    assert physics_model.description is not None
    assert "不把必修三设为前置" in physics_model.description
    assert "必修一/必修二力学" in physics_model.description
    assert "初中光学基础" in physics_model.description

    assert set(math) == {
        "name",
        "subject",
        "stage",
        "description",
        "volume_rules",
        "node_overrides",
        "is_default",
    }
    assert math_model.name == "高中数学（人教 A 版必修第二册 平面向量）"
    assert math_model.subject is Subject.MATH
    assert math_model.stage is Stage.SENIOR
    assert math_model.is_default is True
    assert math_model.node_overrides == []
    rules_math = [
        (rule.volume, rule.teaching_path.value, rule.note) for rule in math_model.volume_rules
    ]
    assert rules_math == [
        ("人教A版必修第二册", "normal", "第六章 平面向量及其应用"),
        ("必修第二册", "normal", "第六章 平面向量及其应用"),
    ]
    for path, text in ((PHYSICS_SAMPLE_PATH, physics_text), (MATH_SAMPLE_PATH, math_text)):
        assert path.exists()
        assert "corpus" not in text
        assert "D:\\" not in text
        assert "\\u" not in text


def test_samples_can_be_created_via_api_and_are_mutually_independent(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    physics = _create(env, admin, **_load_sample(PHYSICS_SAMPLE_PATH))
    math = _create(env, admin, **_load_sample(MATH_SAMPLE_PATH))
    assert physics["subject"] == "physics"
    assert physics["stage"] == "senior"
    assert physics["is_default"] is True
    assert physics["status"] == "draft"
    assert physics["version"] == 1
    assert physics["created_by"] == "usr_admin"
    assert len(physics["volume_rules"]) == 9
    assert math["subject"] == "math"
    assert math["stage"] == "senior"
    assert math["is_default"] is True
    assert math["status"] == "draft"
    assert math["version"] == 1
    assert math["created_by"] == "usr_admin"
    assert len(math["volume_rules"]) == 2

    listed_physics = _list_configs(env, subject="physics")
    listed_math = _list_configs(env, subject="math")
    assert [item["id"] for item in listed_physics["items"]] == [physics["id"]]
    assert [item["id"] for item in listed_math["items"]] == [math["id"]]
    # 中文名称原样存取（ensure_ascii=False）。
    assert _get_config(env, physics["id"])["name"] == "高中物理（学校教学路径：跳过必修三）"
    assert _get_config(env, math["id"])["name"] == "高中数学（人教 A 版必修第二册 平面向量）"
    raw_physics = _config_row(env.db_path, physics["id"])
    assert "高中物理（学校教学路径：跳过必修三）" in raw_physics["name"]
    assert "不把必修三设为前置" in (raw_physics["description"] or "")


# ---------------------------------------------------------------------------
# F. SQL 注入、畸形 ID 与统一错误格式
# ---------------------------------------------------------------------------


def test_malformed_and_injection_ids_return_404(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    kept = _create(env, admin, name="注入测试保留配置")
    node = _make_node(env, name="注入测试保留节点", volume="V", teaching_path="normal")
    _backdate_nodes(env.db_path, [node["id"]])

    for bad_id in SPECIAL_PATH_IDS:
        encoded = quote(bad_id, safe="")
        base = f"/api/v1/teaching-paths/{encoded}"
        _assert_error(env.client.get(base), 404, "TEACHING_PATH_NOT_FOUND")
        _assert_error(
            env.client.patch(base, json={"name": "被注入的改名"}, headers=admin),
            404,
            "TEACHING_PATH_NOT_FOUND",
        )
        _assert_error(
            env.client.delete(base, headers=admin),
            404,
            "TEACHING_PATH_NOT_FOUND",
        )
        _assert_error(
            env.client.post(base + "/apply", headers=admin),
            404,
            "TEACHING_PATH_NOT_FOUND",
        )

    # 表和既有数据仍在；未产生任何审计或节点改写。
    assert _get_config(env, kept["id"]) == kept
    row = _node_row(env.db_path, node["id"])
    assert row["teaching_path"] == "normal"
    assert row["teaching_path_note"] is None
    assert row["version"] == 1
    assert row["updated_at"] == _OLD_TIME
    assert _audit_rows(env.db_path, kept["id"]) == []
    assert _list_configs(env)["items"] == [kept]


def test_sql_injection_in_body_and_query_is_literal(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    injection_name = "x' OR '1'='1; DROP TABLE teaching_paths; --"
    injection_note = "<script>alert(1)</script> ' OR 1=1 --"
    injection_volume = "' OR '1'='1"
    created = _create(
        env,
        admin,
        name=injection_name,
        description="说明 '; DELETE FROM knowledge_nodes; -- <b>x</b>",
        volume_rules=[
            {"volume": injection_volume, "teaching_path": "skip", "note": injection_note}
        ],
    )
    assert created["name"] == injection_name
    assert created["description"] == "说明 '; DELETE FROM knowledge_nodes; -- <b>x</b>"
    assert created["volume_rules"][0]["volume"] == injection_volume
    assert created["volume_rules"][0]["note"] == injection_note

    # 普通节点 volume 是字面量 "正常册"，不匹配注入串规则 → 不被改动。
    normal_node = _make_node(
        env, name="普通节点 ' OR 1=1 --", volume="正常册", teaching_path="normal"
    )
    _backdate_nodes(env.db_path, [normal_node["id"]])
    response = _apply(env, admin, created["id"])
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    assert result["applied"] == 0
    assert result["unchanged"] == 1
    assert result["nodes"][0]["name"] == "普通节点 ' OR 1=1 --"
    row_normal = _node_row(env.db_path, normal_node["id"])
    assert row_normal["teaching_path"] == "normal"
    assert row_normal["teaching_path_note"] is None
    assert row_normal["version"] == 1
    assert row_normal["updated_at"] == _OLD_TIME

    # 节点 volume 与注入串逐字相同 → 按字面量精确匹配命中（不是 SQL 语义）。
    literal_node = _make_node(
        env, name="字面量匹配节点", volume=injection_volume, teaching_path="normal"
    )
    second = _apply(env, admin, created["id"])
    assert second.status_code == 200, second.text
    second_result: dict[str, Any] = second.json()
    assert second_result["applied"] == 1
    assert second_result["unchanged"] == 1
    row_literal = _node_row(env.db_path, literal_node["id"])
    assert row_literal["teaching_path"] == "skip"
    assert row_literal["teaching_path_note"] == injection_note
    assert row_literal["version"] == 2
    row_normal = _node_row(env.db_path, normal_node["id"])
    assert row_normal["teaching_path"] == "normal"
    assert row_normal["version"] == 1

    # 表、数据、审计都未被注入破坏。
    assert _get_config(env, created["id"])["name"] == injection_name
    assert _get_config(env, created["id"])["volume_rules"][0]["note"] == injection_note
    listed = _list_configs(env)
    assert [item["id"] for item in listed["items"]] == [created["id"]]
    audits = _audit_rows(env.db_path, created["id"])
    assert len(audits) == 2
    assert audits[0]["details"] == {"applied": 0, "unchanged": 1}
    assert audits[1]["details"] == {"applied": 1, "unchanged": 1}

    # 查询参数注入：枚举过滤 422；cursor 只当普通字符串比较。
    for params in (
        {"subject": "physics' OR '1'='1"},
        {"stage": "senior' --"},
        {"status": "draft'; DROP TABLE teaching_paths; --"},
    ):
        response = env.client.get("/api/v1/teaching-paths", params=params)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    cursor_response = env.client.get("/api/v1/teaching-paths", params={"cursor": "' OR '1'='1"})
    assert cursor_response.status_code == 200, cursor_response.text
    cursor_payload = cursor_response.json()
    assert set(cursor_payload) == {"items", "next_cursor", "total"}
    for item in cursor_payload["items"]:
        _assert_config(item)
    assert _get_config(env, created["id"])["name"] == injection_name


def test_http_method_and_unknown_subroute_errors_are_uniform(
    env: SimpleNamespace, admin: dict[str, str]
) -> None:
    created = _create(env, admin, name="路由错误格式")
    response = env.client.put(f"/api/v1/teaching-paths/{created['id']}", json={"name": "x"})
    error = _assert_error(response, 405, "METHOD_NOT_ALLOWED")
    assert error["details"] == {}
    response = env.client.get(f"/api/v1/teaching-paths/{created['id']}/unknown")
    error = _assert_error(response, 404, "NOT_FOUND")
    assert error["details"] == {}
    response = env.client.post(f"/api/v1/teaching-paths/{created['id']}/apply/extra", headers=admin)
    _assert_error(response, 404, "NOT_FOUND")
    assert _get_config(env, created["id"]) == created


# ---------------------------------------------------------------------------
# G. 仓储层直接调用
# ---------------------------------------------------------------------------


def test_repository_direct_operations(tmp_path: Path) -> None:
    conn = connect(tmp_path / "repo-test.db")
    try:
        apply_migrations(conn)
        data: dict[str, object] = {
            "name": "仓储直建",
            "subject": Subject.PHYSICS,
            "stage": Stage.SENIOR,
            "description": None,
            "volume_rules": [{"volume": "V", "teaching_path": "skip", "note": "跳过"}],
            "node_overrides": [],
            "is_default": False,
        }
        created = tp_repo.create(conn, data, "usr_direct")
        assert TP_ID_RE.match(created["id"])
        assert created["status"] == "draft"
        assert created["version"] == 1
        assert created["subject"] == "physics"
        assert created["stage"] == "senior"
        assert created["is_default"] is False
        assert created["volume_rules"] == [{"volume": "V", "teaching_path": "skip", "note": "跳过"}]
        assert created["node_overrides"] == []
        assert created["created_by"] == "usr_direct"
        _assert_utc_iso(created["created_at"])
        _assert_utc_iso(created["updated_at"])
        assert tp_repo.get(conn, created["id"]) == created
        assert tp_repo.get(conn, "tp_missing") is None

        second = tp_repo.create(
            conn, {**data, "name": "仓储直建2", "is_default": True}, "usr_direct"
        )
        assert second["is_default"] is True
        third = tp_repo.create(
            conn, {**data, "name": "仓储直建3", "is_default": True}, "usr_direct"
        )
        assert third["is_default"] is True
        assert tp_repo.get(conn, second["id"])["is_default"] is False
        assert tp_repo.get(conn, created["id"])["is_default"] is False

        items, next_cursor, _total = tp_repo.list(conn, limit=2)
        assert len(items) == 2
        assert next_cursor == items[-1]["id"]
        page2, cursor2, _total = tp_repo.list(conn, limit=2, cursor=next_cursor)
        assert len(page2) == 1
        assert cursor2 is None
        all_items, all_cursor, _total = tp_repo.list(
            conn, subject="physics", stage="senior", status="draft", limit=50
        )
        assert [item["id"] for item in all_items] == sorted(
            [created["id"], second["id"], third["id"]]
        )
        assert all_cursor is None
        assert tp_repo.list(conn, subject="math") == ([], None, 0)
        for bad_limit in (0, -1, 201):
            with pytest.raises(ValueError):
                tp_repo.list(conn, limit=bad_limit)

        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {})
        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {"status": "active"})
        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {"id": "tp_other"})
        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {"is_default": 1})
        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {"volume_rules": {1, 2}})
        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {"description": 123})
        with pytest.raises(ValueError):
            tp_repo.update(conn, created["id"], {"name": None})
        assert tp_repo.update(conn, "tp_missing", {"name": "x"}) is None

        updated = tp_repo.update(conn, created["id"], {"name": "仓储改名", "description": "说明"})
        assert updated is not None
        assert updated["version"] == 2
        assert updated["name"] == "仓储改名"
        assert updated["description"] == "说明"
        assert updated["volume_rules"] == created["volume_rules"]
        assert tp_repo.get(conn, created["id"]) == updated
        cleared = tp_repo.update(conn, created["id"], {"description": None})
        assert cleared is not None
        assert cleared["description"] is None
        assert cleared["version"] == 3

        # 仅测试 fixture：直接 SQL 置状态，验证 list 的 status 过滤。
        conn.execute("UPDATE teaching_paths SET status = 'active' WHERE id = ?", (created["id"],))
        active, _, _total = tp_repo.list(conn, status="active", limit=10)
        assert [item["id"] for item in active] == [created["id"]]
        assert tp_repo.list(conn, status="archived") == ([], None, 0)

        with pytest.raises(NotFoundError) as exc_info:
            tp_repo.apply(conn, "tp_missing", "usr_direct")
        assert exc_info.value.code == "TEACHING_PATH_NOT_FOUND"
        assert exc_info.value.status_code == 404
        assert exc_info.value.message == "Teaching path not found"
        assert exc_info.value.details == {}

        assert tp_repo.delete(conn, created["id"]) is True
        assert tp_repo.delete(conn, created["id"]) is False
        assert tp_repo.get(conn, created["id"]) is None
    finally:
        conn.close()
