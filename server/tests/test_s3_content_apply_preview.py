"""TASK-S3-01-A（s3-content）：教学路径 apply 只读预览（apply-preview）离线测试。

全部数据库文件落在 tmp_path（``s3-content-preview-test.db``）；不读写真实 ``server/data/``。
节点通过既有知识库 API 创建（公开写，S1 口径）；教学路径通过既有教学路径 API 创建（Bearer）；
测试 helper 直接 SQL 写测试用户与会话（token 仅测试占位，库中只存 SHA-256 摘要）。

覆盖：
- 新模型 ``ApplyPreviewNodeChange`` / ``ApplyPreviewOut`` 严格性（extra=forbid、字段恰好）；
  既有 ``ApplyNodeChange`` / ``ApplyResultOut`` 字段不变。
- 预览成功：空范围、册次规则（后覆盖先）、覆盖优先于册次、未匹配覆盖忽略、note-only 变更、
  同 subject+stage 范围隔离、节点 id 升序、计数 would_change/unchanged、version 为当前版本。
- 只读：预览前后 knowledge_nodes 整行（含 version/updated_at）、teaching_paths 整行、
  audit_logs 整行/计数完全不变；不写审计；不开启写事务（仓储直调 in_transaction=False）。
- 权限与语义：预览公开（无需 Bearer，带无效 Bearer 也可）；apply 仍要求 Bearer（401）；
  apply 返回/行为不变（applied/unchanged/version/nodes 6 字段、审计、幂等、version+1）；
  preview 结果与随后 apply 的 applied/unchanged 一致；apply 后 preview 显示 would_change=0。
- 错误：配置不存在（含畸形/注入形态 id）→ 404 TEACHING_PATH_NOT_FOUND（details={}）；
  未找到不写审计、不建行。
- 运行时 OpenAPI：新增 apply-preview 操作、200 引用 ApplyPreviewOut、422 引用 ErrorResponse；
  既有 apply 操作仍在。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db import apply_migrations, connect
from app.db.transaction import transaction
from app.errors import NotFoundError
from app.repositories import teaching_paths as tp_repo
from app.schemas.teaching_paths import (
    ApplyNodeChange,
    ApplyPreviewNodeChange,
    ApplyPreviewOut,
    ApplyResultOut,
)

_DB_FILE = "s3-content-preview-test.db"
_TIMESTAMP = "2026-12-31T00:00:00.000+00:00"
_OLD_TIMESTAMP = "2020-01-01T00:00:00.000+00:00"
_ADMIN_ID = "usr_s3prev_admin"
_MEMBER_ID = "usr_s3prev_member"

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
TP_ID_RE = re.compile(r"^tp_[0-9a-f]{32}$")

_PREVIEW_KEYS = {"id", "version", "would_change", "unchanged", "nodes"}
_PREVIEW_NODE_KEYS = {
    "node_id",
    "name",
    "volume",
    "from_path",
    "to_path",
    "from_note",
    "to_note",
    "changed",
}
_APPLY_KEYS = {"id", "applied", "unchanged", "version", "nodes"}
_APPLY_NODE_KEYS = {"node_id", "name", "volume", "from_path", "to_path", "changed"}


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


def _open_db(db_path: Path) -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用迁移（幂等）。"""
    conn = connect(db_path)
    apply_migrations(conn)
    return conn


def _utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析结果。"""
    assert isinstance(value, str), value
    assert UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _seed_user(db_path: Path, user_id: str, *, role: str) -> dict[str, str]:
    """直接 SQL 写测试用户与确定性会话，返回 Bearer 请求头（token 仅测试占位）。"""
    token = "test-token-" + user_id
    expires_at = "2099-01-01T00:00:00.000+00:00"
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        with transaction(conn):
            conn.execute(
                "INSERT INTO users (id, username, password_hash, role, display_name, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, user_id, "test-only-password-hash", role, None, _TIMESTAMP, _TIMESTAMP),
            )
            conn.execute(
                "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, "
                "revoked_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (
                    "ses_" + user_id,
                    user_id,
                    hashlib.sha256(token.encode("utf-8")).hexdigest(),
                    expires_at,
                    _TIMESTAMP,
                ),
            )
    finally:
        conn.close()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> Iterator[SimpleNamespace]:
    """指向 tmp_path 独立数据库的 TestClient，并预置 admin/member 测试用户。"""
    from app.main import create_app

    db_path = tmp_path / _DB_FILE
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "files"))
    admin_headers = _seed_user(db_path, _ADMIN_ID, role="admin")
    member_headers = _seed_user(db_path, _MEMBER_ID, role="member")
    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client,
            db_path=db_path,
            admin=admin_headers,
            member=member_headers,
        )


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径、表名或框架内部路径。"""
    for marker in (
        "Traceback",
        "sqlite3",
        "site-packages",
        _DB_FILE,
        "SELECT ",
        "INSERT ",
        "UPDATE ",
        "DELETE FROM",
        "DROP TABLE",
        'File "',
        "UNIQUE constraint",
        "CHECK constraint",
        "NOT NULL constraint",
        "teaching_paths",
        "knowledge_nodes",
        "audit_logs",
    ):
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error(
    response: httpx.Response,
    status_code: int,
    code: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """断言统一错误格式、状态码/错误码、英文短句与无内部泄露。"""
    assert response.status_code == status_code, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert set(payload) == {"error"}
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"] and error["message"].isascii()
    assert isinstance(error["details"], dict)
    if details is not None:
        assert error["details"] == details
    _assert_no_internal_leak(response)
    return error


def _make_node(
    env: SimpleNamespace,
    *,
    name: str,
    subject: str = "physics",
    stage: str = "senior",
    volume: str | None = None,
    teaching_path: str | None = None,
    teaching_path_note: str | None = None,
) -> dict[str, Any]:
    """通过公开知识库 API 创建自建节点，返回响应 JSON（默认 normal/note=None）。"""
    payload: dict[str, Any] = {
        "name": name,
        "subject": subject,
        "stage": stage,
        "node_type": "knowledge_point",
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
    assert isinstance(data["id"], str) and data["id"]
    return data


def _create_path(
    env: SimpleNamespace, headers: dict[str, str] | None, **overrides: Any
) -> dict[str, Any]:
    """通过既有教学路径 API 创建配置，断言 201 并返回 JSON。"""
    payload: dict[str, Any] = {
        "name": "自建教学路径预览配置",
        "subject": "physics",
        "stage": "senior",
    }
    payload.update(overrides)
    response = env.client.post("/api/v1/teaching-paths", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    assert TP_ID_RE.match(data["id"]), data["id"]
    return data


def _preview(
    env: SimpleNamespace, path_id: str, headers: dict[str, str] | None = None
) -> httpx.Response:
    """POST apply-preview 并返回原始响应。"""
    return env.client.post(f"/api/v1/teaching-paths/{path_id}/apply-preview", headers=headers)


def _preview_json(
    env: SimpleNamespace, path_id: str, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    """POST apply-preview，断言 200 与外层字段，返回 JSON。"""
    response = _preview(env, path_id, headers)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    _assert_preview_payload(payload)
    return payload


def _assert_preview_payload(payload: dict[str, Any]) -> None:
    """断言 ApplyPreviewOut 字段恰好、节点字段恰好、类型与 UTC 约束。"""
    ApplyPreviewOut.model_validate(payload)
    assert set(payload) == _PREVIEW_KEYS
    assert isinstance(payload["version"], int) and payload["version"] >= 1
    assert isinstance(payload["would_change"], int) and payload["would_change"] >= 0
    assert isinstance(payload["unchanged"], int) and payload["unchanged"] >= 0
    assert len(payload["nodes"]) == payload["would_change"] + payload["unchanged"]
    node_ids = [node["node_id"] for node in payload["nodes"]]
    assert node_ids == sorted(node_ids)
    changed_count = 0
    for node in payload["nodes"]:
        assert set(node) == _PREVIEW_NODE_KEYS
        assert isinstance(node["changed"], bool)
        changed_count += int(node["changed"])
        assert node["from_path"] in ("normal", "skip", "pending")
        assert node["to_path"] in ("normal", "skip", "pending")
        assert node["volume"] is None or isinstance(node["volume"], str)
        assert node["from_note"] is None or isinstance(node["from_note"], str)
        assert node["to_note"] is None or isinstance(node["to_note"], str)
    assert changed_count == payload["would_change"]


def _apply(env: SimpleNamespace, path_id: str, headers: dict[str, str] | None) -> httpx.Response:
    """POST apply 并返回原始响应。"""
    return env.client.post(f"/api/v1/teaching-paths/{path_id}/apply", headers=headers)


def _all_node_rows(db_path: Path) -> dict[str, dict[str, Any]]:
    """读取全部知识节点的关键列（按 id 排序的字典，用于只读/写后断言）。"""
    conn = _open_db(db_path)
    try:
        rows = conn.execute(
            "SELECT id, name, volume, teaching_path, teaching_path_note, version, updated_at "
            "FROM knowledge_nodes ORDER BY id ASC"
        ).fetchall()
        return {str(row["id"]): dict(row) for row in rows}
    finally:
        conn.close()


def _node_row(db_path: Path, node_id: str) -> dict[str, Any]:
    """读取单个知识节点的关键列。"""
    rows = _all_node_rows(db_path)
    assert node_id in rows
    return rows[node_id]


def _config_row(db_path: Path, path_id: str) -> dict[str, Any]:
    """读取教学路径配置原始行（JSON 列保持文本，is_default 保持 0/1）。"""
    conn = _open_db(db_path)
    try:
        row = conn.execute("SELECT * FROM teaching_paths WHERE id = ?", (path_id,)).fetchone()
        assert row is not None
        return dict(row)
    finally:
        conn.close()


def _audit_rows(db_path: Path, target_id: str) -> list[dict[str, Any]]:
    """读取某配置的审计记录（按插入顺序，details 已反序列化）。"""
    conn = _open_db(db_path)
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


def _snapshot(db_path: Path, path_id: str) -> dict[str, Any]:
    """快照全部节点行、配置行与审计行（工整比较用）。"""
    return {
        "nodes": _all_node_rows(db_path),
        "config": _config_row(db_path, path_id),
        "audit": _audit_rows(db_path, path_id),
    }


def _backdate_nodes(db_path: Path, node_ids: list[str]) -> None:
    """把测试节点 updated_at 统一改成旧时间，便于断言写操作只刷新变更节点。"""
    conn = _open_db(db_path)
    try:
        with transaction(conn):
            for node_id in node_ids:
                conn.execute(
                    "UPDATE knowledge_nodes SET updated_at = ? WHERE id = ?",
                    (_OLD_TIMESTAMP, node_id),
                )
    finally:
        conn.close()


def _expected_preview_nodes(
    rows: list[tuple[dict[str, Any], str, str | None, str, str | None, bool]],
) -> list[dict[str, Any]]:
    """按 id 升序生成期望的预览节点列表。

    每项为 ``(node, from_path, from_note, to_path, to_note, changed)`` 六元组。
    """
    nodes = [
        {
            "node_id": node["id"],
            "name": node["name"],
            "volume": node["volume"],
            "from_path": from_path,
            "to_path": to_path,
            "from_note": from_note,
            "to_note": to_note,
            "changed": changed,
        }
        for node, from_path, from_note, to_path, to_note, changed in rows
    ]
    return sorted(nodes, key=lambda item: item["node_id"])


# ---------------------------------------------------------------------------
# A. 模型严格性与既有模型不变
# ---------------------------------------------------------------------------


def test_preview_schema_models_strict_and_apply_models_unchanged() -> None:
    """新模型 extra=forbid、字段恰好；既有 apply 模型字段保持 5/6 不变。"""
    assert set(ApplyPreviewOut.model_fields) == _PREVIEW_KEYS
    assert set(ApplyPreviewNodeChange.model_fields) == _PREVIEW_NODE_KEYS
    assert set(ApplyResultOut.model_fields) == _APPLY_KEYS
    assert set(ApplyNodeChange.model_fields) == _APPLY_NODE_KEYS
    assert ApplyPreviewOut.model_config["extra"] == "forbid"
    assert ApplyPreviewNodeChange.model_config["extra"] == "forbid"

    node = {
        "node_id": "kn_demo",
        "name": "自建节点",
        "volume": None,
        "from_path": "normal",
        "to_path": "skip",
        "from_note": None,
        "to_note": "先修跳过",
        "changed": True,
    }
    preview = {
        "id": "tp_demo",
        "version": 1,
        "would_change": 1,
        "unchanged": 0,
        "nodes": [node],
    }
    model = ApplyPreviewOut.model_validate(preview)
    assert model.model_dump(mode="json") == preview
    ApplyPreviewNodeChange.model_validate(node)

    with pytest.raises(ValidationError):
        ApplyPreviewOut.model_validate({**preview, "extra": 1})
    with pytest.raises(ValidationError):
        ApplyPreviewNodeChange.model_validate({**node, "extra": 1})
    missing = dict(node)
    missing.pop("to_note")
    with pytest.raises(ValidationError):
        ApplyPreviewNodeChange.model_validate(missing)
    with pytest.raises(ValidationError):
        ApplyPreviewNodeChange.model_validate({**node, "changed": "maybe"})
    with pytest.raises(ValidationError):
        ApplyPreviewNodeChange.model_validate({**node, "to_path": "bogus"})
    preview_missing = dict(preview)
    preview_missing.pop("would_change")
    with pytest.raises(ValidationError):
        ApplyPreviewOut.model_validate(preview_missing)


# ---------------------------------------------------------------------------
# B. 空范围、404、公开只读
# ---------------------------------------------------------------------------


def test_preview_empty_scope_and_public_read_only(env: SimpleNamespace) -> None:
    """无匹配节点：nodes=[]、计数为 0、version=当前版本；预览公开且不写库。"""
    path = _create_path(env, env.member)
    path_id = path["id"]
    before = _snapshot(env.db_path, path_id)

    for headers in (None, env.member, env.admin, {"Authorization": "Bearer bogus-token"}):
        payload = _preview_json(env, path_id, headers)
        assert payload == {
            "id": path_id,
            "version": 1,
            "would_change": 0,
            "unchanged": 0,
            "nodes": [],
        }
        assert _snapshot(env.db_path, path_id) == before
        assert _audit_rows(env.db_path, path_id) == []


@pytest.mark.parametrize(
    "path_id",
    [
        "tp_missing",
        "not-a-path-id",
        "tp_中文标识",
        "tp_' OR '1'='1",
        'tp_"; DROP TABLE teaching_paths; --',
        "tp_%27%20OR%201=1--",
        "tp_" + "a" * 1024,
    ],
)
def test_preview_missing_path_returns_404_without_side_effects(
    env: SimpleNamespace, path_id: str
) -> None:
    """配置不存在（含畸形/注入形态 id）→ 404 TEACHING_PATH_NOT_FOUND；不写审计/不建行。"""
    conn = _open_db(env.db_path)
    try:
        before_paths = int(conn.execute("SELECT COUNT(*) FROM teaching_paths").fetchone()[0])
        before_audit = int(conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0])
    finally:
        conn.close()

    response = _preview(env, path_id)
    _assert_error(response, 404, "TEACHING_PATH_NOT_FOUND", details={})

    conn = _open_db(env.db_path)
    try:
        assert (
            int(conn.execute("SELECT COUNT(*) FROM teaching_paths").fetchone()[0]) == before_paths
        )
        assert int(conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]) == before_audit
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# C. 规则计算、范围隔离、只读
# ---------------------------------------------------------------------------


def test_preview_rules_unchanged_nodes_and_read_only(env: SimpleNamespace) -> None:
    """册次规则（后覆盖先）、节点覆盖优先、未匹配覆盖忽略、note-only 变更；只读不改库。"""
    node_a = _make_node(env, name="自建节点A", volume="自建册一")
    node_b = _make_node(
        env,
        name="自建节点B",
        volume="自建册一",
        teaching_path="skip",
        teaching_path_note="册次跳过",
    )
    node_c = _make_node(
        env,
        name="自建节点C",
        volume="自建册二",
        teaching_path="pending",
        teaching_path_note="旧备注",
    )
    node_d = _make_node(env, name="自建节点D", volume="自建册一")
    node_math = _make_node(env, name="自建数学节点", subject="math", volume="自建册一")
    node_junior = _make_node(env, name="自建低学段节点", stage="junior", volume="自建册一")
    all_ids = [
        node_a["id"],
        node_b["id"],
        node_c["id"],
        node_d["id"],
        node_math["id"],
        node_junior["id"],
    ]
    _backdate_nodes(env.db_path, all_ids)

    path = _create_path(
        env,
        env.member,
        volume_rules=[
            {"volume": "自建册一", "teaching_path": "pending", "note": "先出现规则"},
            {"volume": "自建册一", "teaching_path": "skip", "note": "册次跳过"},
            {"volume": "自建册二", "teaching_path": "pending", "note": None},
        ],
        node_overrides=[
            {"node_id": node_d["id"], "teaching_path": "skip", "note": "先出现覆盖"},
            {"node_id": node_d["id"], "teaching_path": "pending", "note": "单独覆盖"},
            {"node_id": "kn_never_matched", "teaching_path": "skip", "note": "未匹配"},
        ],
    )
    path_id = path["id"]
    before = _snapshot(env.db_path, path_id)

    payload = _preview_json(env, path_id)
    expected_nodes = _expected_preview_nodes(
        [
            (node_a, "normal", None, "skip", "册次跳过", True),
            (node_b, "skip", "册次跳过", "skip", "册次跳过", False),
            (node_c, "pending", "旧备注", "pending", None, True),
            (node_d, "normal", None, "pending", "单独覆盖", True),
        ]
    )
    assert payload == {
        "id": path_id,
        "version": 1,
        "would_change": 3,
        "unchanged": 1,
        "nodes": expected_nodes,
    }
    # 范围隔离：math / junior 节点完全不出现在预览里
    assert node_math["id"] not in {node["node_id"] for node in payload["nodes"]}
    assert node_junior["id"] not in {node["node_id"] for node in payload["nodes"]}

    # 只读：节点/配置/审计全部不变（含旧 updated_at、version 不变）
    after = _snapshot(env.db_path, path_id)
    assert after == before
    assert _node_row(env.db_path, node_a["id"])["teaching_path"] == "normal"
    assert _node_row(env.db_path, node_a["id"])["teaching_path_note"] is None
    assert _node_row(env.db_path, node_a["id"])["version"] == 1
    assert _node_row(env.db_path, node_a["id"])["updated_at"] == _OLD_TIMESTAMP
    assert _config_row(env.db_path, path_id)["version"] == 1
    assert _config_row(env.db_path, path_id)["updated_at"] != _OLD_TIMESTAMP  # 创建时的时间
    assert _audit_rows(env.db_path, path_id) == []

    # 再预览两次结果稳定（仍只读）
    assert _preview_json(env, path_id) == payload
    assert _snapshot(env.db_path, path_id) == before

    # 仅当 apply 才落库（对照，确保预览与 apply 不是同一写入路径）
    applied = _apply(env, path_id, env.member)
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied"] == payload["would_change"]
    assert applied.json()["unchanged"] == payload["unchanged"]


def test_preview_scope_only_same_subject_and_stage(env: SimpleNamespace) -> None:
    """预览只覆盖配置 subject+stage 的节点；其他学科/学段节点不变且不出现。"""
    same = _make_node(env, name="自建同学科同学段", volume="自建册")
    math = _make_node(env, name="自建数学节点", subject="math", volume="自建册")
    junior = _make_node(env, name="自建初中节点", stage="junior", volume="自建册")
    path = _create_path(
        env,
        env.member,
        volume_rules=[{"volume": "自建册", "teaching_path": "skip", "note": "统一跳过"}],
    )
    before = _snapshot(env.db_path, path["id"])

    payload = _preview_json(env, path["id"])
    assert payload["nodes"] == [
        {
            "node_id": same["id"],
            "name": "自建同学科同学段",
            "volume": "自建册",
            "from_path": "normal",
            "to_path": "skip",
            "from_note": None,
            "to_note": "统一跳过",
            "changed": True,
        }
    ]
    assert payload["would_change"] == 1 and payload["unchanged"] == 0
    assert _snapshot(env.db_path, path["id"]) == before
    assert _node_row(env.db_path, math["id"])["teaching_path"] == "normal"
    assert _node_row(env.db_path, junior["id"])["teaching_path"] == "normal"


# ---------------------------------------------------------------------------
# D. 预览与 apply 的对应关系、apply 语义不变（权限/幂等/审计）
# ---------------------------------------------------------------------------


def test_preview_matches_apply_and_apply_semantics_unchanged(env: SimpleNamespace) -> None:
    """预览计数/节点与随后 apply 对应一致；apply 仍 Bearer、写库、写审计、幂等。"""
    n1 = _make_node(env, name="自建节点1", volume="自建册一")
    n2 = _make_node(
        env,
        name="自建节点2",
        volume="自建册二",
        teaching_path="skip",
        teaching_path_note="已满足",
    )
    n3 = _make_node(env, name="自建节点3", volume="自建册二")
    n4 = _make_node(
        env,
        name="自建节点4",
        volume="自建册三",
        teaching_path="pending",
        teaching_path_note="旧备注",
    )
    _backdate_nodes(env.db_path, [n1["id"], n2["id"], n3["id"], n4["id"]])

    path = _create_path(
        env,
        env.admin,
        volume_rules=[
            {"volume": "自建册一", "teaching_path": "skip", "note": "先修跳过"},
            {"volume": "自建册二", "teaching_path": "skip", "note": "已满足"},
            {"volume": "自建册三", "teaching_path": "pending", "note": None},
            {"volume": "自建册四", "teaching_path": "pending", "note": "无匹配节点"},
        ],
    )
    path_id = path["id"]
    initial = _snapshot(env.db_path, path_id)

    # 1) 预览（无 Authorization 也可）：只读
    preview = _preview_json(env, path_id)
    expected_nodes = _expected_preview_nodes(
        [
            (n1, "normal", None, "skip", "先修跳过", True),
            (n2, "skip", "已满足", "skip", "已满足", False),
            (n3, "normal", None, "skip", "已满足", True),
            (n4, "pending", "旧备注", "pending", None, True),
        ]
    )
    assert preview == {
        "id": path_id,
        "version": 1,
        "would_change": 3,
        "unchanged": 1,
        "nodes": expected_nodes,
    }
    assert _snapshot(env.db_path, path_id) == initial

    # 2) apply 仍要求 Bearer：无凭证 → 401，不写任何数据
    response = _apply(env, path_id, None)
    _assert_error(response, 401, "UNAUTHENTICATED", details={})
    response = _apply(env, path_id, {"Authorization": "Bearer forged-token"})
    _assert_error(response, 401, "UNAUTHENTICATED", details={})
    assert _snapshot(env.db_path, path_id) == initial

    # 3) member 执行 apply（既有语义：任何登录用户可 apply）→ 200，结构与行为不变
    response = _apply(env, path_id, env.member)
    assert response.status_code == 200, response.text
    applied = response.json()
    assert set(applied) == _APPLY_KEYS
    assert {key: applied[key] for key in ("id", "applied", "unchanged", "version")} == {
        "id": path_id,
        "applied": preview["would_change"],
        "unchanged": preview["unchanged"],
        "version": 2,
    }
    assert len(applied["nodes"]) == len(preview["nodes"])
    for apply_node, preview_node in zip(applied["nodes"], preview["nodes"], strict=True):
        assert set(apply_node) == _APPLY_NODE_KEYS
        assert apply_node == {
            key: preview_node[key]
            for key in ("node_id", "name", "volume", "from_path", "to_path", "changed")
        }

    # 4) 写库结果：仅 changed 节点被更新（version+1、updated_at 刷新、目标标记/备注落地）
    after_apply = _all_node_rows(env.db_path)
    for node_id, to_path, to_note in (
        (n1["id"], "skip", "先修跳过"),
        (n3["id"], "skip", "已满足"),
        (n4["id"], "pending", None),
    ):
        row = after_apply[node_id]
        assert row["teaching_path"] == to_path
        assert row["teaching_path_note"] == to_note
        assert row["version"] == 2
        assert row["updated_at"] != _OLD_TIMESTAMP
        _utc_iso(row["updated_at"])
    unchanged_row = after_apply[n2["id"]]
    assert unchanged_row["teaching_path"] == "skip"
    assert unchanged_row["teaching_path_note"] == "已满足"
    assert unchanged_row["version"] == 1
    assert unchanged_row["updated_at"] == _OLD_TIMESTAMP

    # 5) 配置 version+1、审计一行（既有结构）
    config = _config_row(env.db_path, path_id)
    assert config["version"] == 2
    audit = _audit_rows(env.db_path, path_id)
    assert len(audit) == 1
    row = audit[0]
    assert row["target_type"] == "other"
    assert row["target_id"] == path_id
    assert row["action"] == "apply_teaching_path"
    assert row["submitted_by"] == _MEMBER_ID
    assert row["reviewed_by"] is None
    assert row["decision"] == "not_applicable"
    assert row["comment"] is None
    assert row["details"] == {"applied": 3, "unchanged": 1}
    assert row["target_version"] == 2
    _utc_iso(row["created_at"])

    # 6) apply 后再次预览：would_change=0，全部 changed=false、from==to；只读
    after_apply_snapshot = _snapshot(env.db_path, path_id)
    second_preview = _preview_json(env, path_id)
    assert second_preview["id"] == path_id
    assert second_preview["version"] == 2
    assert second_preview["would_change"] == 0
    assert second_preview["unchanged"] == 4
    for node in second_preview["nodes"]:
        assert node["changed"] is False
        assert node["from_path"] == node["to_path"]
        assert node["from_note"] == node["to_note"]
    assert [node["node_id"] for node in second_preview["nodes"]] == sorted(
        [n1["id"], n2["id"], n3["id"], n4["id"]]
    )
    assert _snapshot(env.db_path, path_id) == after_apply_snapshot

    # 7) 再次 apply 幂等（applied=0、unchanged=4、version=3、审计追加一行）；节点不再变化
    response = _apply(env, path_id, env.admin)
    assert response.status_code == 200, response.text
    again = response.json()
    assert set(again) == _APPLY_KEYS
    assert again["id"] == path_id
    assert again["applied"] == 0 and again["unchanged"] == 4 and again["version"] == 3
    assert len(again["nodes"]) == 4 and all(node["changed"] is False for node in again["nodes"])
    assert _all_node_rows(env.db_path) == after_apply
    audit = _audit_rows(env.db_path, path_id)
    assert len(audit) == 2
    assert audit[1]["details"] == {"applied": 0, "unchanged": 4}
    assert audit[1]["target_version"] == 3
    assert audit[1]["submitted_by"] == _ADMIN_ID
    assert _config_row(env.db_path, path_id)["version"] == 3


def test_preview_note_only_change_reports_note_fields(env: SimpleNamespace) -> None:
    """路径标记不变但备注被规则清空：changed=True、from_note 有值、to_note=None（预览准确区分）。"""
    node = _make_node(
        env,
        name="自建备注节点",
        volume="自建册一",
        teaching_path="pending",
        teaching_path_note="旧备注",
    )
    path = _create_path(
        env,
        env.member,
        volume_rules=[{"volume": "自建册一", "teaching_path": "pending", "note": None}],
    )
    before = _snapshot(env.db_path, path["id"])
    payload = _preview_json(env, path["id"])
    assert payload["would_change"] == 1 and payload["unchanged"] == 0
    assert payload["nodes"] == [
        {
            "node_id": node["id"],
            "name": "自建备注节点",
            "volume": "自建册一",
            "from_path": "pending",
            "to_path": "pending",
            "from_note": "旧备注",
            "to_note": None,
            "changed": True,
        }
    ]
    assert _snapshot(env.db_path, path["id"]) == before


# ---------------------------------------------------------------------------
# E. 仓储直调（只读连接状态、错误类型）与运行时 OpenAPI
# ---------------------------------------------------------------------------


def test_preview_repository_direct_is_read_only(env: SimpleNamespace) -> None:
    """仓储直调：preview 不开启事务、不改连接 in_transaction、不改行；缺失抛 NotFoundError。"""
    node = _make_node(env, name="自建直调节点", volume="自建册直调")
    path = _create_path(
        env,
        env.member,
        volume_rules=[{"volume": "自建册直调", "teaching_path": "skip", "note": "直调跳过"}],
    )
    path_id = path["id"]
    before = _snapshot(env.db_path, path_id)
    conn = _open_db(env.db_path)
    try:
        first = tp_repo.preview(conn, path_id)
        assert conn.in_transaction is False
        _assert_preview_payload(first)
        assert first["would_change"] == 1 and first["unchanged"] == 0
        assert first["nodes"][0]["node_id"] == node["id"]
        second = tp_repo.preview(conn, path_id)
        assert second == first
        assert conn.in_transaction is False
        assert _snapshot(env.db_path, path_id) == before

        with pytest.raises(NotFoundError) as excinfo:
            tp_repo.preview(conn, "tp_missing")
        assert excinfo.value.code == "TEACHING_PATH_NOT_FOUND"
        assert excinfo.value.status_code == 404
        assert excinfo.value.details == {}
        assert conn.in_transaction is False
        assert _snapshot(env.db_path, path_id) == before

        # 既有 apply 仓储返回结构不变（5 字段；节点 6 字段）
        applied = tp_repo.apply(conn, path_id, _MEMBER_ID)
        assert set(applied) == _APPLY_KEYS
        assert applied["applied"] == 1 and applied["version"] == 2
        for item in applied["nodes"]:
            assert set(item) == _APPLY_NODE_KEYS
    finally:
        conn.close()


def test_runtime_openapi_exposes_apply_preview_and_keeps_apply(env: SimpleNamespace) -> None:
    """运行时 OpenAPI：含 apply-preview（200→ApplyPreviewOut，422→ErrorResponse），apply 仍在。"""
    response = env.client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    base = "/api/v1/teaching-paths/{path_id}"
    assert f"{base}/apply" in paths and "post" in paths[f"{base}/apply"]
    assert f"{base}/apply-preview" in paths
    assert "post" in paths[f"{base}/apply-preview"]
    operation = paths[f"{base}/apply-preview"]["post"]
    responses = operation["responses"]
    assert "200" in responses and "422" in responses
    ok_ref = responses["200"]["content"]["application/json"]["schema"]["$ref"]
    assert ok_ref == "#/components/schemas/ApplyPreviewOut"
    bad_ref = responses["422"]["content"]["application/json"]["schema"]["$ref"]
    assert bad_ref == "#/components/schemas/ErrorResponse"
    components = schema["components"]["schemas"]
    assert "ApplyPreviewOut" in components and "ApplyPreviewNodeChange" in components
    assert set(components["ApplyPreviewOut"]["properties"]) == _PREVIEW_KEYS
    assert set(components["ApplyPreviewNodeChange"]["properties"]) == _PREVIEW_NODE_KEYS
