"""TASK-S1-D6-01 / TASK-S1-W2-01-A2：把关台状态机、Bearer 会话身份与审计留痕的离线测试。

全部数据库文件都落在 pytest 的 ``tmp_path``（文件名 ``reviews-test.db`` 等）；不使用
conftest 的默认 ``client`` 夹具写库，避免在仓库内生成 ``server/data/q1.db``。用户行由
``seed_user`` 用直接 SQL 插入（``password_hash`` 为占位符 ``REPLACE_ME``，不含真实密钥），
同时为每个用户写入确定性测试会话（令牌 ``test-token-<user_id>``，库中只存其 SHA-256
摘要，远期过期、未撤销）；把关台写路由以 ``Authorization: Bearer <token>`` 认证。

覆盖：模型/常量契约、source/knowledge_node/question 全流程、decide 三种决定与 comment、
withdraw、非法流转 409 矩阵（数据/审计不变）、身份/越权/自审（401/403）、审计查询过滤
与分页、待审列表、5 类目标（question_types/rubrics 直接 SQL 插入）、并发 decide/submit
恰一成功、事务回滚（审计写入失败不留状态/版本/审计）、既有 CRUD/health/capabilities
回归、跨 TestClient 重启持久化、SQL 注入与特殊 ID、未捕获 500 通用文案。

**与任务卡口径的差异登记（source 的 version）**：``sources.version`` 是 D3 已交付的 TEXT
版次字符串（如教材版次，可为 null），不是整数内容版本号；只有 ``knowledge_nodes``/
``questions``/``question_types``/``rubrics`` 的 ``version`` 是整数列。因此本实现中
``source`` 的审核版本号由审计链 ``audit_logs.target_version`` 维护（初值 1，每次流转
+1，第一次 submit 后为 2），``UPDATE sources`` 只改 ``status``/``updated_at``，不覆盖
版次字符串。测试对 source 断言 ``GET /sources/{id}`` 的 ``version`` 保持版次字符串不变、
``status``/``updated_at`` 与流转一致；对 knowledge_node/question 额外断言读回 ``version``
等于流转后的整数版本。
"""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app.auth import hash_session_token
from app.db import apply_migrations, connect
from app.errors import (
    AppError,
    ForbiddenError,
    UnauthorizedError,
    UnprocessableError,
)
from app.repositories import reviews as reviews_repo
from app.repositories.reviews import (
    AUDIT_COLUMNS,
    AUDIT_DECISIONS,
    AUDIT_TARGET_TYPES,
    REVIEW_ACTIONS,
    REVIEW_TARGETS,
    apply_transition,
    get_audit_log,
    get_target,
    latest_submitter,
    list_audit_logs,
    list_pending,
    new_audit_id,
    now_utc_iso,
)
from app.schemas.reviews import (
    REVIEW_COMMENT_MAX_LENGTH,
    AuditDecision,
    AuditLogOut,
    AuditTargetType,
    PendingItemOut,
    PendingListOut,
    ReviewActionOut,
    ReviewDecideRequest,
    ReviewDecision,
    ReviewStatus,
    ReviewTargetType,
)

AUDIT_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "shared" / "schemas" / "audit_log.schema.json"
)
AUDIT_SCHEMA: dict[str, Any] = json.loads(AUDIT_SCHEMA_PATH.read_text(encoding="utf-8"))
AUDIT_VALIDATOR = Draft202012Validator(AUDIT_SCHEMA)
AUDIT_FIELDS: tuple[str, ...] = tuple(AUDIT_SCHEMA["required"])

_DB_FILE = "reviews-test.db"
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
_AUDIT_ID_RE = re.compile(r"^al_[0-9a-f]{32}$")

_ADMIN_1 = "u_admin_1"
_ADMIN_2 = "u_admin_2"
_MEMBER_1 = "u_member_1"
_MEMBER_2 = "u_member_2"

#: 测试会话的确定性令牌前缀与远期过期时间（保证用例运行期间永不过期）。
_TEST_TOKEN_PREFIX = "test-token-"
_TEST_SESSION_EXPIRES_AT = "2099-01-01T00:00:00.000+00:00"

Q1_ENV_VARS: tuple[str, ...] = ("Q1_INSTANCE_ROLE", "Q1_UPSTREAM_PUBLISH", "Q1_DB_PATH")

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    "reviews-test.db",
    "reviews-persist.db",
    "reviews-bulk.db",
    "concurrent-decide.db",
    "concurrent-submit.db",
    "concurrent-withdraw.db",
    "SELECT ",
    "INSERT ",
    "UPDATE ",
    "DELETE FROM",
    "DROP TABLE",
    'File "',
    "sqlite_master",
    "PRAGMA",
    "UNIQUE constraint",
    "CHECK constraint",
    "NOT NULL constraint",
)

#: 合法 target_type 之外、容易被误当作可审核对象的字符串。
UNKNOWN_TARGET_TYPES: tuple[str, ...] = (
    "audit_log",
    "other",
    "knowledge_edge",
    "ai_provider_config",
    "foo",
    "sources",
    "Source",
)

#: 特殊/恶意审计 ID（不含 ``/``，避免改变路径段数）。
SPECIAL_LOG_IDS: tuple[str, ...] = (
    "al_missing",
    "not-an-audit-id",
    "al_中文标识",
    "al_' OR '1'='1",
    'al_"; DROP TABLE audit_logs; --',
    "al_%27%20OR%201=1--",
    "al_()*!~<script>alert(1)",
    "al_emoji_😀",
    "al_" + "a" * 4096,
)

#: 特殊/恶意目标 ID。
SPECIAL_TARGET_IDS: tuple[str, ...] = (
    "missing",
    "not-an-id",
    "src_中文标识",
    "src_' OR '1'='1",
    'src_"; DROP TABLE sources; --',
    "src_%27%20OR%201=1--",
    "src_()*!~<script>alert(1)",
    "src_emoji_😀",
    "src_" + "a" * 4096,
)

_INJECTION_STRINGS: tuple[str, ...] = (
    "' OR '1'='1",
    "'; DROP TABLE audit_logs; --",
    '" OR 1=1 --',
    "1; DELETE FROM audit_logs",
    "x' UNION SELECT id, action FROM audit_logs --",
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
def review_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[TestClient]:
    """指向 tmp_path 独立数据库的 TestClient（每条用例独立 DB，不碰仓库 server/data）。"""
    from app.main import create_app

    _use_temp_db(monkeypatch, tmp_path / _DB_FILE)
    with TestClient(create_app()) as test_client:
        yield test_client


def seed_user(
    db_path: Path,
    user_id: str,
    role: str = "member",
    username: str | None = None,
) -> None:
    """用直接 SQL 插入测试账号及其确定性会话（幂等迁移；占位符密码哈希）。

    会话令牌为 ``test-token-<user_id>``，库中只存 ``SHA-256(token)`` 的 hex 摘要；
    ``expires_at`` 取远期时间、``revoked_at`` 为 NULL，供 ``_headers`` 直接构造 Bearer 头。
    """
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        now = now_utc_iso()
        conn.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at, updated_at) "
            "VALUES (?, ?, 'REPLACE_ME', ?, ?, ?)",
            (user_id, username or user_id, role, now, now),
        )
        token = f"{_TEST_TOKEN_PREFIX}{user_id}"
        conn.execute(
            "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, revoked_at) "
            "VALUES (?, ?, ?, ?, ?, NULL)",
            (
                f"ses_{user_id}",
                user_id,
                hash_session_token(token),
                _TEST_SESSION_EXPIRES_AT,
                now,
            ),
        )
    finally:
        conn.close()


@pytest.fixture()
def seeded_client(review_client: TestClient, tmp_path: Path) -> TestClient:
    """已插入两位 admin 与两位 member 的 TestClient（每用例独立 DB）。"""
    db_path = tmp_path / _DB_FILE
    seed_user(db_path, _ADMIN_1, "admin")
    seed_user(db_path, _ADMIN_2, "admin")
    seed_user(db_path, _MEMBER_1, "member")
    seed_user(db_path, _MEMBER_2, "member")
    return review_client


def _headers(actor_id: str | None) -> dict[str, str] | None:
    """构造 ``Authorization: Bearer`` 请求头；None 表示不发送该头（模拟未认证请求）。"""
    return None if actor_id is None else {"Authorization": f"Bearer {_TEST_TOKEN_PREFIX}{actor_id}"}


def _review_path(target_type: str, target_id: str, action: str) -> str:
    """构造把关台写路由路径（target_id 编码为单个路径段）。"""
    return f"/api/v1/reviews/{quote(target_type, safe='')}/{quote(target_id, safe='')}/{action}"


def _transition(
    client: TestClient,
    target_type: str,
    target_id: str,
    action: str,
    actor_id: str | None,
    body: dict[str, Any] | None = None,
) -> httpx.Response:
    """向把关台写路由发送 POST 请求（无 body 时 json=None）。"""
    return client.post(
        _review_path(target_type, target_id, action),
        headers=_headers(actor_id),
        json=body,
    )


def _parse_utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析后的时间。"""
    assert isinstance(value, str), value
    assert _UTC_ISO_RE.match(value), value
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


def _assert_audit_schema(payload: dict[str, Any]) -> None:
    """用 ``audit_log.schema.json`` 校验审计记录，并核对 11 个字段与附加约束。"""
    errors = sorted(AUDIT_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    assert not errors, errors
    assert len(AUDIT_FIELDS) == 11
    assert set(payload) == set(AUDIT_FIELDS)
    assert set(payload) == set(AUDIT_COLUMNS)
    assert _AUDIT_ID_RE.match(payload["id"]), payload["id"]
    assert payload["target_type"] in AUDIT_TARGET_TYPES
    assert isinstance(payload["target_id"], str) and payload["target_id"]
    assert isinstance(payload["action"], str) and payload["action"]
    assert isinstance(payload["submitted_by"], str) and payload["submitted_by"]
    assert payload["reviewed_by"] is None or isinstance(payload["reviewed_by"], str)
    assert payload["decision"] in AUDIT_DECISIONS
    assert payload["comment"] is None or isinstance(payload["comment"], str)
    assert isinstance(payload["details"], dict)
    assert isinstance(payload["target_version"], int) and not isinstance(
        payload["target_version"], bool
    )
    assert payload["target_version"] >= 1
    _parse_utc_iso(payload["created_at"])


def _assert_action_out(
    response: httpx.Response,
    *,
    target_type: str,
    target_id: str,
    status: str,
    version: int,
    action: str,
    decision: str,
    submitted_by: str,
    reviewed_by: str | None,
    comment: str | None,
    from_status: str,
    to_status: str,
) -> dict[str, Any]:
    """断言一次成功流转的响应结构、目标状态/版本与审计字段，返回响应 JSON。"""
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"target_type", "target_id", "status", "version", "audit_log"}
    assert payload["target_type"] == target_type
    assert payload["target_id"] == target_id
    assert payload["status"] == status
    assert payload["version"] == version
    audit = payload["audit_log"]
    _assert_audit_schema(audit)
    assert audit["target_type"] == target_type
    assert audit["target_id"] == target_id
    assert audit["action"] == action
    assert audit["decision"] == decision
    assert audit["submitted_by"] == submitted_by
    assert audit["reviewed_by"] == reviewed_by
    assert audit["comment"] == comment
    assert audit["details"] == {"from": from_status, "to": to_status}
    assert audit["target_version"] == version
    return payload


def make_source(client: TestClient, **overrides: Any) -> dict[str, Any]:
    """经出处簿 API 创建 draft 来源（可带版次字符串 version）。"""
    payload: dict[str, Any] = {
        "level": "A",
        "source_type": "textbook",
        "name": "把关台测试来源（测试数据）",
        "version": "人教版 2019 版",
        "entered_by": _MEMBER_1,
    }
    payload.update(overrides)
    response = client.post("/api/v1/sources", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    assert data["status"] == "draft"
    return data


def make_node(client: TestClient, **overrides: Any) -> dict[str, Any]:
    """经知识库 API 创建 draft 知识节点。"""
    payload: dict[str, Any] = {
        "name": "把关台测试节点（测试数据）",
        "subject": "math",
        "node_type": "knowledge_point",
    }
    payload.update(overrides)
    response = client.post("/api/v1/knowledge-nodes", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    assert data["status"] == "draft"
    assert data["version"] == 1
    return data


def make_question(client: TestClient, index: int = 0, **overrides: Any) -> dict[str, Any]:
    """经题库 API 创建 draft 题目（不同 index 题干/答案不同，避免内容哈希重复）。"""
    payload: dict[str, Any] = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": f"把关台测试题干 {index}", "latex": [], "figure_refs": []},
        "answer": f"把关台测试答案 {index}",
    }
    payload.update(overrides)
    response = client.post("/api/v1/questions", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    assert data["status"] == "draft"
    assert data["version"] == 1
    return data


def _create_target(client: TestClient, target_type: str, index: int = 0) -> dict[str, Any]:
    """按目标类型经既有 CRUD API 创建 draft 目标并返回响应 JSON。"""
    if target_type == "source":
        return make_source(client)
    if target_type == "knowledge_node":
        return make_node(client)
    if target_type == "question":
        return make_question(client, index=index)
    raise AssertionError(f"unsupported API target type: {target_type}")


def _target_read_path(target_type: str, target_id: str) -> str:
    """既有实体 GET 路由路径（用于读回目标状态/版本/更新时间）。"""
    if target_type == "source":
        return f"/api/v1/sources/{quote(target_id, safe='')}"
    if target_type == "knowledge_node":
        return f"/api/v1/knowledge-nodes/{quote(target_id, safe='')}"
    if target_type == "question":
        return f"/api/v1/questions/{quote(target_id, safe='')}"
    raise AssertionError(target_type)


def _reach_state(client: TestClient, target_type: str, target_id: str, state: str) -> None:
    """把目标从 draft 推进到指定状态（所有请求断言 200）。"""
    if state == "draft":
        return
    response = _transition(client, target_type, target_id, "submit", _MEMBER_1)
    assert response.status_code == 200, response.text
    if state == "pending_review":
        return
    if state in ("approved", "approved_with_changes", "rejected"):
        response = _transition(
            client, target_type, target_id, "decide", _ADMIN_1, {"decision": state}
        )
        assert response.status_code == 200, response.text
        return
    if state == "archived":
        response = _transition(
            client, target_type, target_id, "decide", _ADMIN_1, {"decision": "approved"}
        )
        assert response.status_code == 200, response.text
        response = _transition(client, target_type, target_id, "archive", _ADMIN_2)
        assert response.status_code == 200, response.text
        return
    raise AssertionError(f"unsupported state: {state}")


def _open_db(db_path: Path) -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用迁移（供测试直查/直插）。"""
    conn = connect(db_path)
    apply_migrations(conn)
    return conn


def _audit_count(db_path: Path) -> int:
    """返回 audit_logs 当前总条数。"""
    conn = _open_db(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM audit_logs").fetchone()
        return int(row["n"])
    finally:
        conn.close()


def _audit_rows_for(db_path: Path, target_type: str, target_id: str) -> list[dict[str, Any]]:
    """按插入顺序（rowid）返回某目标的全部审计行（details 已解析）。"""
    conn = _open_db(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE target_type = ? AND target_id = ? ORDER BY rowid",
            (target_type, target_id),
        ).fetchall()
    finally:
        conn.close()
    items: list[dict[str, Any]] = []
    for row in rows:
        item = {column: row[column] for column in AUDIT_COLUMNS}
        item["details"] = json.loads(item["details"])
        items.append(item)
    return items


def _db_target_row(db_path: Path, table: str, target_id: str) -> dict[str, Any]:
    """直接查询目标表行的 status/version/updated_at（table 仅测试内固定常量）。"""
    assert table in set(REVIEW_TARGETS.values())
    conn = _open_db(db_path)
    try:
        row = conn.execute(
            f"SELECT status, version, updated_at FROM {table} WHERE id = ?", (target_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    return {"status": row["status"], "version": row["version"], "updated_at": row["updated_at"]}


def _list_audit_logs(client: TestClient, **params: Any) -> dict[str, Any]:
    """请求审计列表并断言 200、结构、id 升序与每条通过 schema 校验。"""
    response = client.get("/api/v1/reviews/audit-logs", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    for item in payload["items"]:
        _assert_audit_schema(item)
    if payload["next_cursor"] is not None:
        assert payload["items"] and payload["next_cursor"] == ids[-1]
    return payload


def _list_pending(client: TestClient, **params: Any) -> dict[str, Any]:
    """请求待审列表并断言 200、结构、排序与条目字段约束。"""
    response = client.get("/api/v1/reviews/pending", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    keys = [(item["target_type"], item["target_id"]) for item in payload["items"]]
    assert keys == sorted(keys)
    for item in payload["items"]:
        assert set(item) == {
            "target_type",
            "target_id",
            "status",
            "version",
            "updated_at",
            "submitted_by",
            "submitted_by_name",
        }
        assert item["status"] == "pending_review"
        assert isinstance(item["version"], int) and item["version"] >= 1
        _parse_utc_iso(item["updated_at"])
    return payload


def _insert_question_type(
    db_path: Path, qtype_id: str, name: str = "把关台题型卡（测试数据）"
) -> None:
    """直接 SQL 插入一条最小合法 draft question_types 行（其余列走默认值）。"""
    now = now_utc_iso()
    conn = _open_db(db_path)
    try:
        conn.execute(
            "INSERT INTO question_types "
            "(id, name, subject, exam_frequency, created_at, updated_at) "
            "VALUES (?, ?, 'math', 'unknown', ?, ?)",
            (qtype_id, name, now, now),
        )
    finally:
        conn.close()


def _insert_rubric(
    db_path: Path,
    rubric_id: str,
    *,
    question_id: str | None = None,
    total_points: float = 5.0,
) -> None:
    """直接 SQL 插入一条最小合法 draft rubrics 行（scoring_points 非空数组）。"""
    now = now_utc_iso()
    scoring_points = json.dumps(
        [{"id": "sp_1", "description": "采分点（测试数据）", "points": total_points}],
        ensure_ascii=False,
    )
    conn = _open_db(db_path)
    try:
        conn.execute(
            "INSERT INTO rubrics "
            "(id, question_id, scoring_points, total_points, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (rubric_id, question_id, scoring_points, total_points, now, now),
        )
    finally:
        conn.close()


def _insert_pending_source(db_path: Path, source_id: str) -> None:
    """直接 SQL 插入一条 status=pending_review 的最小合法 sources 行（无审计记录）。"""
    now = now_utc_iso()
    conn = _open_db(db_path)
    try:
        conn.execute(
            "INSERT INTO sources "
            "(id, level, source_type, name, entered_by, status, usage_scope, "
            "created_at, updated_at) "
            "VALUES (?, 'A', 'textbook', ?, ?, 'pending_review', 'local_only', ?, ?)",
            (source_id, f"批量待审来源 {source_id}", _MEMBER_1, now, now),
        )
    finally:
        conn.close()


def _insert_bulk_audit_row(db_path: Path, log_id: str, index: int) -> None:
    """直接 SQL 插入一条合法审计行（用于默认 limit=50 分页测试）。"""
    now = now_utc_iso()
    conn = _open_db(db_path)
    try:
        conn.execute(
            "INSERT INTO audit_logs "
            "(id, target_type, target_id, action, submitted_by, reviewed_by, decision, comment, "
            "details, target_version, created_at) "
            "VALUES (?, 'source', ?, 'update', ?, NULL, 'pending', NULL, ?, 1, ?)",
            (log_id, f"src_bulk_{index:03d}", _MEMBER_1, '{"note":"bulk"}', now),
        )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# A. 模型、枚举与常量契约
# ---------------------------------------------------------------------------


def test_review_targets_whitelist_mapping() -> None:
    """REVIEW_TARGETS 是 6 类目标到表的硬编码映射（顺序固定；S3-D 增 new_question_type）。"""
    assert REVIEW_TARGETS == {
        "source": "sources",
        "knowledge_node": "knowledge_nodes",
        "question": "questions",
        "question_type": "question_types",
        "rubric": "rubrics",
        "new_question_type": "new_question_types",
    }
    assert list(REVIEW_TARGETS) == [
        "source",
        "knowledge_node",
        "question",
        "question_type",
        "rubric",
        "new_question_type",
    ]
    assert len(set(REVIEW_TARGETS.values())) == 6


def test_review_target_type_enum_has_six_values() -> None:
    assert [item.value for item in ReviewTargetType] == [
        "source",
        "knowledge_node",
        "question",
        "question_type",
        "rubric",
        "new_question_type",
    ]


def test_review_decision_enum_has_three_values() -> None:
    assert [item.value for item in ReviewDecision] == [
        "approved",
        "approved_with_changes",
        "rejected",
    ]


def test_review_status_enum_has_six_values() -> None:
    assert [item.value for item in ReviewStatus] == [
        "draft",
        "pending_review",
        "approved",
        "approved_with_changes",
        "rejected",
        "archived",
    ]


def test_audit_enums_and_columns_match_schema() -> None:
    """审计查询用的 14 项类型 / 8 项结论 / 11 列与 JSON Schema 一致。"""
    schema_props = AUDIT_SCHEMA["properties"]
    assert list(AUDIT_TARGET_TYPES) == schema_props["target_type"]["enum"]
    assert len(AUDIT_TARGET_TYPES) == 14
    assert list(AUDIT_DECISIONS) == schema_props["decision"]["enum"]
    assert len(AUDIT_DECISIONS) == 8
    assert list(AUDIT_COLUMNS) == list(AUDIT_FIELDS)
    assert len(AUDIT_COLUMNS) == 11
    assert [item.value for item in AuditTargetType] == list(AUDIT_TARGET_TYPES)
    assert [item.value for item in AuditDecision] == list(AUDIT_DECISIONS)
    assert set(REVIEW_TARGETS) < set(AUDIT_TARGET_TYPES)
    assert REVIEW_ACTIONS == ("submit", "decide", "archive", "withdraw")


def test_new_audit_id_format_and_uniqueness() -> None:
    ids = {new_audit_id() for _ in range(200)}
    assert len(ids) == 200
    for audit_id in ids:
        assert _AUDIT_ID_RE.match(audit_id), audit_id
        assert len(audit_id) == 35


def test_now_utc_iso_format() -> None:
    first = _parse_utc_iso(now_utc_iso())
    second = _parse_utc_iso(now_utc_iso())
    assert second >= first
    assert abs((datetime.now(UTC) - second).total_seconds()) < 30


@pytest.mark.parametrize("decision", ["approved", "approved_with_changes", "rejected"])
def test_review_decide_request_accepts_three_decisions(decision: str) -> None:
    request = ReviewDecideRequest.model_validate({"decision": decision})
    assert request.decision.value == decision
    assert request.comment is None


def test_review_decide_request_comment_rules() -> None:
    """comment 省略/null → None；空串允许原样保留；2000 字符允许；2001 拒绝。"""
    assert ReviewDecideRequest(decision="approved").comment is None
    assert ReviewDecideRequest(decision="approved", comment=None).comment is None
    assert ReviewDecideRequest(decision="approved", comment="").comment == ""
    assert ReviewDecideRequest(decision="approved", comment="   ").comment == "   "
    longest = "审" * REVIEW_COMMENT_MAX_LENGTH
    assert len(longest) == 2000
    assert ReviewDecideRequest(decision="approved", comment=longest).comment == longest
    with pytest.raises(ValidationError):
        ReviewDecideRequest(decision="approved", comment="审" * 2001)


def test_review_decide_request_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ReviewDecideRequest.model_validate({"decision": "approved", "extra": 1})
    with pytest.raises(ValidationError):
        ReviewDecideRequest.model_validate({"decision": "approved", "comment": None, "x": "y"})


@pytest.mark.parametrize("decision", ["archived", "pending", "approve", "APPROVED", "", None, 1])
def test_review_decide_request_rejects_invalid_decisions(decision: Any) -> None:
    with pytest.raises(ValidationError):
        ReviewDecideRequest.model_validate({"decision": decision})


def test_review_decide_request_requires_decision() -> None:
    with pytest.raises(ValidationError):
        ReviewDecideRequest.model_validate({})
    with pytest.raises(ValidationError):
        ReviewDecideRequest.model_validate({"comment": "只给意见不给决定"})


@pytest.mark.parametrize("comment", [123, {"text": "x"}, ["x"], True])
def test_review_decide_request_rejects_non_string_comment(comment: Any) -> None:
    with pytest.raises(ValidationError):
        ReviewDecideRequest.model_validate({"decision": "approved", "comment": comment})


def test_audit_log_out_rejects_unknown_fields_and_bad_time() -> None:
    valid: dict[str, Any] = {
        "id": new_audit_id(),
        "target_type": "source",
        "target_id": "src_1",
        "action": "submit_review",
        "submitted_by": _MEMBER_1,
        "reviewed_by": None,
        "decision": "pending",
        "comment": None,
        "details": {"from": "draft", "to": "pending_review"},
        "target_version": 2,
        "created_at": "2026-12-30T01:02:03.456+00:00",
    }
    model = AuditLogOut.model_validate(valid)
    dumped = model.model_dump(mode="json")
    assert dumped["created_at"] == "2026-12-30T01:02:03.456+00:00"
    assert set(dumped) == set(AUDIT_FIELDS)
    with pytest.raises(ValidationError):
        AuditLogOut.model_validate({**valid, "extra": "x"})
    with pytest.raises(ValidationError):
        AuditLogOut.model_validate({**valid, "created_at": "not-a-time"})
    with pytest.raises(ValidationError):
        AuditLogOut.model_validate({**valid, "created_at": "2026-12-30T01:02:03"})
    missing = {key: value for key, value in valid.items() if key != "comment"}
    with pytest.raises(ValidationError):
        AuditLogOut.model_validate(missing)


def test_response_models_forbid_unknown_fields() -> None:
    pending = {
        "target_type": "source",
        "target_id": "src_1",
        "status": "pending_review",
        "version": 2,
        "updated_at": "2026-12-30T01:02:03.456+00:00",
    }
    item = PendingItemOut.model_validate(pending)
    assert item.target_type is ReviewTargetType.SOURCE
    assert item.status is ReviewStatus.PENDING_REVIEW
    with pytest.raises(ValidationError):
        PendingItemOut.model_validate({**pending, "extra": "x"})
    with pytest.raises(ValidationError):
        PendingListOut.model_validate({"items": [pending], "next_cursor": None, "extra": 1})
    with pytest.raises(ValidationError):
        ReviewActionOut.model_validate(
            {
                "target_type": "source",
                "target_id": "src_1",
                "status": "pending_review",
                "version": 2,
                "audit_log": {},
                "extra": 1,
            }
        )


# ---------------------------------------------------------------------------
# B. 正常全流程（source / knowledge_node / question 各一遍）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target_type", ["source", "knowledge_node", "question"])
def test_full_review_flow_for_api_targets(
    seeded_client: TestClient, tmp_path: Path, target_type: str
) -> None:
    """draft→submit→approved→archive→resubmit→approved_with_changes→再 decide 409。"""
    db_path = tmp_path / _DB_FILE
    created = _create_target(seeded_client, target_type)
    target_id = created["id"]
    table = REVIEW_TARGETS[target_type]
    initial_version = created["version"]

    # 1) member 提交：draft → pending_review，version 2
    submitted = _assert_action_out(
        _transition(seeded_client, target_type, target_id, "submit", _MEMBER_1),
        target_type=target_type,
        target_id=target_id,
        status="pending_review",
        version=2,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    submit_audit = submitted["audit_log"]
    readback = seeded_client.get(_target_read_path(target_type, target_id))
    assert readback.status_code == 200
    target_json = readback.json()
    assert target_json["status"] == "pending_review"
    assert target_json["updated_at"] == submit_audit["created_at"]
    if target_type == "source":
        # source.version 是 TEXT 版次字符串，审核流转不改写它。
        assert target_json["version"] == initial_version == "人教版 2019 版"
    else:
        assert target_json["version"] == 2
        assert _db_target_row(db_path, table, target_id) == {
            "status": "pending_review",
            "version": 2,
            "updated_at": submit_audit["created_at"],
        }

    # 2) 另一 admin 审核通过：pending_review → approved，version 3
    decided = _assert_action_out(
        _transition(
            seeded_client,
            target_type,
            target_id,
            "decide",
            _ADMIN_1,
            {"decision": "approved", "comment": "审核通过（测试）"},
        ),
        target_type=target_type,
        target_id=target_id,
        status="approved",
        version=3,
        action="approve",
        decision="approved",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment="审核通过（测试）",
        from_status="pending_review",
        to_status="approved",
    )

    # 3) admin 下架：approved → archived，version 4
    archived = _assert_action_out(
        _transition(seeded_client, target_type, target_id, "archive", _ADMIN_2),
        target_type=target_type,
        target_id=target_id,
        status="archived",
        version=4,
        action="archive",
        decision="archived",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_2,
        comment=None,
        from_status="approved",
        to_status="archived",
    )

    # 4) 原提交人重新提交：archived → pending_review，version 5
    resubmitted = _assert_action_out(
        _transition(seeded_client, target_type, target_id, "submit", _MEMBER_1),
        target_type=target_type,
        target_id=target_id,
        status="pending_review",
        version=5,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="archived",
        to_status="pending_review",
    )

    # 5) admin 修改后通过：pending_review → approved_with_changes，version 6
    approved_changes = _assert_action_out(
        _transition(
            seeded_client,
            target_type,
            target_id,
            "decide",
            _ADMIN_1,
            {"decision": "approved_with_changes", "comment": None},
        ),
        target_type=target_type,
        target_id=target_id,
        status="approved_with_changes",
        version=6,
        action="approve_with_changes",
        decision="approved_with_changes",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment=None,
        from_status="pending_review",
        to_status="approved_with_changes",
    )

    # 6) 已是 approved_with_changes，再 decide → 409，数据与审计不变
    rejected_attempt = _transition(
        seeded_client,
        target_type,
        target_id,
        "decide",
        _ADMIN_1,
        {"decision": "rejected", "comment": "不应写入"},
    )
    error = _assert_error(rejected_attempt, 409, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": "approved_with_changes", "to": "rejected"}
    assert error["message"] == "Invalid status transition"

    # 7) 最终读回：状态/版本/更新时间一致；审计恰 6 条且与各步对应
    final_read = seeded_client.get(_target_read_path(target_type, target_id)).json()
    assert final_read["status"] == "approved_with_changes"
    assert final_read["updated_at"] == approved_changes["audit_log"]["created_at"]
    if target_type == "source":
        assert final_read["version"] == "人教版 2019 版"
        final_row = _db_target_row(db_path, table, target_id)
        assert final_row["status"] == "approved_with_changes"
        assert final_row["version"] == "人教版 2019 版"
        assert final_row["updated_at"] == approved_changes["audit_log"]["created_at"]
    else:
        assert final_read["version"] == 6
        assert _db_target_row(db_path, table, target_id) == {
            "status": "approved_with_changes",
            "version": 6,
            "updated_at": approved_changes["audit_log"]["created_at"],
        }

    rows = _audit_rows_for(db_path, target_type, target_id)
    # 5 次成功流转各一条审计；第 6 步失败的 decide 不写审计。
    assert len(rows) == 5
    assert [row["action"] for row in rows] == [
        "submit_review",
        "approve",
        "archive",
        "submit_review",
        "approve_with_changes",
    ]
    assert [row["target_version"] for row in rows] == [2, 3, 4, 5, 6]
    assert rows[0]["decision"] == "pending"
    assert rows[1]["decision"] == "approved"
    assert rows[2]["decision"] == "archived"
    assert rows[3]["decision"] == "pending"
    assert rows[4]["decision"] == "approved_with_changes"
    assert rows[0]["submitted_by"] == _MEMBER_1 and rows[0]["reviewed_by"] is None
    assert rows[1]["submitted_by"] == _MEMBER_1 and rows[1]["reviewed_by"] == _ADMIN_1
    assert rows[2]["submitted_by"] == _MEMBER_1 and rows[2]["reviewed_by"] == _ADMIN_2
    assert rows[1]["comment"] == "审核通过（测试）"
    assert rows[4]["comment"] is None
    for row in rows:
        assert set(row["details"]) == {"from", "to"}
        _assert_audit_schema(row)

    # 8) 审计查询：该目标 5 条，id 升序；单条读取与列表一致
    listed = _list_audit_logs(
        seeded_client, target_type=target_type, target_id=target_id, limit=200
    )
    assert len(listed["items"]) == 5
    assert listed["next_cursor"] is None
    assert {item["id"] for item in listed["items"]} == {row["id"] for row in rows}
    for item in listed["items"]:
        single = seeded_client.get(f"/api/v1/reviews/audit-logs/{item['id']}")
        assert single.status_code == 200
        assert single.json() == item
    # 响应中带出的审计 ID 与数据库一致
    assert submit_audit["id"] in {row["id"] for row in rows}
    assert decided["audit_log"]["id"] in {row["id"] for row in rows}
    assert archived["audit_log"]["id"] in {row["id"] for row in rows}
    assert resubmitted["audit_log"]["id"] in {row["id"] for row in rows}


# ---------------------------------------------------------------------------
# C. decide 三种决定与 comment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("decision", "expected_action"),
    [
        ("approved", "approve"),
        ("approved_with_changes", "approve_with_changes"),
        ("rejected", "reject"),
    ],
)
def test_decide_three_decisions_with_comment(
    seeded_client: TestClient, tmp_path: Path, decision: str, expected_action: str
) -> None:
    """三种决定均从 pending_review 流转成功，action/decision/comment 正确入审计。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "pending_review")
    comment = f"审核意见：{decision}（含中文与符号 <>&\"'）"
    response = _transition(
        seeded_client,
        "source",
        target_id,
        "decide",
        _ADMIN_1,
        {"decision": decision, "comment": comment},
    )
    _assert_action_out(
        response,
        target_type="source",
        target_id=target_id,
        status=decision,
        version=3,
        action=expected_action,
        decision=decision,
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment=comment,
        from_status="pending_review",
        to_status=decision,
    )
    rows = _audit_rows_for(tmp_path / _DB_FILE, "source", target_id)
    assert len(rows) == 2
    assert rows[1]["action"] == expected_action
    assert rows[1]["decision"] == decision
    assert rows[1]["comment"] == comment
    assert rows[1]["details"] == {"from": "pending_review", "to": decision}
    assert rows[1]["target_version"] == 3
    assert seeded_client.get(f"/api/v1/sources/{target_id}").json()["status"] == decision


def test_rejected_can_be_resubmitted_and_approved(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """rejected → submit → pending_review → decide approved。"""
    node = make_node(seeded_client)
    target_id = node["id"]
    _reach_state(seeded_client, "knowledge_node", target_id, "pending_review")
    rejected = _transition(
        seeded_client,
        "knowledge_node",
        target_id,
        "decide",
        _ADMIN_1,
        {"decision": "rejected", "comment": "需要补充来源"},
    )
    _assert_action_out(
        rejected,
        target_type="knowledge_node",
        target_id=target_id,
        status="rejected",
        version=3,
        action="reject",
        decision="rejected",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment="需要补充来源",
        from_status="pending_review",
        to_status="rejected",
    )
    resubmitted = _transition(seeded_client, "knowledge_node", target_id, "submit", _MEMBER_1)
    _assert_action_out(
        resubmitted,
        target_type="knowledge_node",
        target_id=target_id,
        status="pending_review",
        version=4,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="rejected",
        to_status="pending_review",
    )
    approved = _transition(
        seeded_client,
        "knowledge_node",
        target_id,
        "decide",
        _ADMIN_2,
        {"decision": "approved"},
    )
    _assert_action_out(
        approved,
        target_type="knowledge_node",
        target_id=target_id,
        status="approved",
        version=5,
        action="approve",
        decision="approved",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_2,
        comment=None,
        from_status="pending_review",
        to_status="approved",
    )
    assert len(_audit_rows_for(tmp_path / _DB_FILE, "knowledge_node", target_id)) == 4
    read = seeded_client.get(f"/api/v1/knowledge-nodes/{target_id}").json()
    assert read["status"] == "approved"
    assert read["version"] == 5


@pytest.mark.parametrize(
    ("body", "expected_comment"),
    [
        ({"decision": "approved"}, None),
        ({"decision": "approved", "comment": None}, None),
        ({"decision": "approved", "comment": ""}, ""),
        ({"decision": "approved", "comment": "   "}, "   "),
        ({"decision": "approved", "comment": "审" * 2000}, "审" * 2000),
        (
            {"decision": "approved", "comment": "line1\nline2\t\"quoted\" 'single'"},
            "line1\nline2\t\"quoted\" 'single'",
        ),
    ],
)
def test_decide_comment_variants_persisted_verbatim(
    seeded_client: TestClient, tmp_path: Path, body: dict[str, Any], expected_comment: str | None
) -> None:
    """comment 省略/null → NULL；空串/空白/长文本原样存入审计（固定口径：空串允许）。"""
    question = make_question(seeded_client, index=0)
    target_id = question["id"]
    _reach_state(seeded_client, "question", target_id, "pending_review")
    response = _transition(seeded_client, "question", target_id, "decide", _ADMIN_1, body)
    _assert_action_out(
        response,
        target_type="question",
        target_id=target_id,
        status="approved",
        version=3,
        action="approve",
        decision="approved",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment=expected_comment,
        from_status="pending_review",
        to_status="approved",
    )
    rows = _audit_rows_for(tmp_path / _DB_FILE, "question", target_id)
    assert rows[-1]["comment"] == expected_comment


def test_decide_comment_too_long_rejected_without_side_effects(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """comment 超过 2000 字符 → 422 VALIDATION_ERROR，状态/版本/审计不变。"""
    question = make_question(seeded_client, index=0)
    target_id = question["id"]
    _reach_state(seeded_client, "question", target_id, "pending_review")
    before = _db_target_row(tmp_path / _DB_FILE, "questions", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    response = _transition(
        seeded_client,
        "question",
        target_id,
        "decide",
        _ADMIN_1,
        {"decision": "approved", "comment": "x" * 2001},
    )
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert _db_target_row(tmp_path / _DB_FILE, "questions", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"comment": "缺 decision"},
        {"decision": "archived"},
        {"decision": "pending"},
        {"decision": "approve"},
        {"decision": "APPROVED"},
        {"decision": ""},
        {"decision": None},
        {"decision": "approved", "extra": 1},
        {"decision": "approved", "comment": 123},
        {"decision": "approved", "comment": {"text": "x"}},
        {"decision": "approved", "comment": ["x"]},
    ],
)
def test_decide_invalid_body_rejected_without_side_effects(
    seeded_client: TestClient, tmp_path: Path, body: dict[str, Any]
) -> None:
    """非法 decide 请求体 → 422 VALIDATION_ERROR，状态/版本/审计不变。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "pending_review")
    before = _db_target_row(tmp_path / _DB_FILE, "sources", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    response = _transition(seeded_client, "source", target_id, "decide", _ADMIN_1, body)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert _db_target_row(tmp_path / _DB_FILE, "sources", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


def test_decide_missing_or_malformed_json_body_rejected(seeded_client: TestClient) -> None:
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "pending_review")
    headers = _headers(_ADMIN_1)
    assert headers is not None
    no_body = seeded_client.post(_review_path("source", target_id, "decide"), headers=headers)
    _assert_error(no_body, 422, "VALIDATION_ERROR")
    malformed = seeded_client.post(
        _review_path("source", target_id, "decide"),
        headers={**headers, "Content-Type": "application/json"},
        content=b"{not-json",
    )
    _assert_error(malformed, 422, "VALIDATION_ERROR")
    wrong_type = seeded_client.post(
        _review_path("source", target_id, "decide"),
        headers=headers,
        json=["approved"],
    )
    _assert_error(wrong_type, 422, "VALIDATION_ERROR")
    assert seeded_client.get(f"/api/v1/sources/{target_id}").json()["status"] == "pending_review"


# ---------------------------------------------------------------------------
# D. withdraw（撤回）
# ---------------------------------------------------------------------------


def test_withdraw_by_submitter_returns_to_draft(seeded_client: TestClient, tmp_path: Path) -> None:
    """member 提交后本人 withdraw → draft、action=withdraw、decision=not_applicable。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "pending_review")
    response = _transition(seeded_client, "source", target_id, "withdraw", _MEMBER_1)
    _assert_action_out(
        response,
        target_type="source",
        target_id=target_id,
        status="draft",
        version=3,
        action="withdraw",
        decision="not_applicable",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="pending_review",
        to_status="draft",
    )
    assert seeded_client.get(f"/api/v1/sources/{target_id}").json()["status"] == "draft"
    # 撤回后可再次提交
    resubmitted = _transition(seeded_client, "source", target_id, "submit", _MEMBER_1)
    _assert_action_out(
        resubmitted,
        target_type="source",
        target_id=target_id,
        status="pending_review",
        version=4,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    rows = _audit_rows_for(tmp_path / _DB_FILE, "source", target_id)
    assert [row["action"] for row in rows] == ["submit_review", "withdraw", "submit_review"]
    assert rows[1]["decision"] == "not_applicable"
    assert rows[1]["comment"] is None
    assert rows[1]["details"] == {"from": "pending_review", "to": "draft"}


def test_withdraw_by_other_member_forbidden_without_side_effects(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """其他 member withdraw → 403 FORBIDDEN；状态/版本/审计不变。"""
    node = make_node(seeded_client)
    target_id = node["id"]
    _reach_state(seeded_client, "knowledge_node", target_id, "pending_review")
    before = _db_target_row(tmp_path / _DB_FILE, "knowledge_nodes", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    response = _transition(seeded_client, "knowledge_node", target_id, "withdraw", _MEMBER_2)
    error = _assert_error(response, 403, "FORBIDDEN")
    assert error["details"] == {}
    assert error["message"] == "Forbidden"
    assert _MEMBER_2 not in response.text
    assert _db_target_row(tmp_path / _DB_FILE, "knowledge_nodes", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


def test_withdraw_by_admin_on_behalf_of_member(seeded_client: TestClient, tmp_path: Path) -> None:
    """admin withdraw 他人提交的条目 → 200；submitted_by 为 actor（admin），reviewed_by=null。"""
    question = make_question(seeded_client, index=0)
    target_id = question["id"]
    _reach_state(seeded_client, "question", target_id, "pending_review")
    response = _transition(seeded_client, "question", target_id, "withdraw", _ADMIN_2)
    _assert_action_out(
        response,
        target_type="question",
        target_id=target_id,
        status="draft",
        version=3,
        action="withdraw",
        decision="not_applicable",
        submitted_by=_ADMIN_2,
        reviewed_by=None,
        comment=None,
        from_status="pending_review",
        to_status="draft",
    )
    rows = _audit_rows_for(tmp_path / _DB_FILE, "question", target_id)
    assert rows[-1]["submitted_by"] == _ADMIN_2
    assert rows[-1]["reviewed_by"] is None
    assert seeded_client.get(f"/api/v1/questions/{target_id}").json()["status"] == "draft"


def test_admin_can_withdraw_own_submission(seeded_client: TestClient) -> None:
    """admin 自己提交后自己 withdraw → 200。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _assert_action_out(
        _transition(seeded_client, "source", target_id, "submit", _ADMIN_1),
        target_type="source",
        target_id=target_id,
        status="pending_review",
        version=2,
        action="submit_review",
        decision="pending",
        submitted_by=_ADMIN_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    _assert_action_out(
        _transition(seeded_client, "source", target_id, "withdraw", _ADMIN_1),
        target_type="source",
        target_id=target_id,
        status="draft",
        version=3,
        action="withdraw",
        decision="not_applicable",
        submitted_by=_ADMIN_1,
        reviewed_by=None,
        comment=None,
        from_status="pending_review",
        to_status="draft",
    )


def test_withdraw_only_original_submitter_after_resubmission(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """最新提交人决定 withdraw 权限：A 提交→驳回→B 重新提交后，A 不能撤回、B 能撤回。"""
    node = make_node(seeded_client)
    target_id = node["id"]
    _reach_state(seeded_client, "knowledge_node", target_id, "pending_review")
    rejected = _transition(
        seeded_client, "knowledge_node", target_id, "decide", _ADMIN_1, {"decision": "rejected"}
    )
    assert rejected.status_code == 200
    # B 重新提交：最新提交人变为 B
    resubmitted = _transition(seeded_client, "knowledge_node", target_id, "submit", _MEMBER_2)
    assert resubmitted.status_code == 200
    assert resubmitted.json()["audit_log"]["submitted_by"] == _MEMBER_2
    # A 是旧提交人，不再是最近提交人 → 403
    denied = _transition(seeded_client, "knowledge_node", target_id, "withdraw", _MEMBER_1)
    error = _assert_error(denied, 403, "FORBIDDEN")
    assert error["details"] == {}
    # B 本人可撤回
    withdrawn = _transition(seeded_client, "knowledge_node", target_id, "withdraw", _MEMBER_2)
    _assert_action_out(
        withdrawn,
        target_type="knowledge_node",
        target_id=target_id,
        status="draft",
        version=5,
        action="withdraw",
        decision="not_applicable",
        submitted_by=_MEMBER_2,
        reviewed_by=None,
        comment=None,
        from_status="pending_review",
        to_status="draft",
    )


def test_admin_withdraw_then_other_member_submit_updates_latest_submitter(
    seeded_client: TestClient,
) -> None:
    """admin 撤回他人提交后 draft 可被另一 member 提交，最新提交人随之更新。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "pending_review")
    assert _transition(seeded_client, "source", target_id, "withdraw", _ADMIN_1).status_code == 200
    resubmitted = _transition(seeded_client, "source", target_id, "submit", _MEMBER_2)
    assert resubmitted.status_code == 200
    assert resubmitted.json()["audit_log"]["submitted_by"] == _MEMBER_2
    # 原提交人 member1 现在不能撤回（最近提交人是 member2）
    denied = _transition(seeded_client, "source", target_id, "withdraw", _MEMBER_1)
    _assert_error(denied, 403, "FORBIDDEN")
    # admin 仍可撤回
    assert _transition(seeded_client, "source", target_id, "withdraw", _ADMIN_2).status_code == 200


@pytest.mark.parametrize(
    ("state", "expected_to"),
    [
        ("draft", "draft"),
        ("approved", "draft"),
        ("approved_with_changes", "draft"),
        ("rejected", "draft"),
        ("archived", "draft"),
    ],
)
def test_withdraw_non_pending_returns_409(
    seeded_client: TestClient, tmp_path: Path, state: str, expected_to: str
) -> None:
    """非 pending_review 时 withdraw → 409 INVALID_STATUS_TRANSITION，数据/审计不变。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, state)
    before = _db_target_row(tmp_path / _DB_FILE, "sources", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    response = _transition(seeded_client, "source", target_id, "withdraw", _ADMIN_1)
    error = _assert_error(response, 409, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": state, "to": expected_to}
    assert error["message"] == "Invalid status transition"
    assert _db_target_row(tmp_path / _DB_FILE, "sources", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


# ---------------------------------------------------------------------------
# E. 非法流转 409 矩阵（数据/审计不变）
# ---------------------------------------------------------------------------

#: (当前状态, 尝试的动作, decide 的 decision)；每项都是从当前状态出发的非法流转。
_ILLEGAL_TRANSITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("draft", "decide", "approved"),
    ("draft", "archive", None),
    ("draft", "withdraw", None),
    ("pending_review", "archive", None),
    ("pending_review", "submit", None),
    ("approved", "submit", None),
    ("approved", "decide", "approved"),
    ("approved", "decide", "rejected"),
    ("approved", "withdraw", None),
    ("approved_with_changes", "submit", None),
    ("approved_with_changes", "decide", "approved"),
    ("approved_with_changes", "withdraw", None),
    ("rejected", "decide", "approved"),
    ("rejected", "archive", None),
    ("rejected", "withdraw", None),
    ("archived", "decide", "approved"),
    ("archived", "archive", None),
    ("archived", "withdraw", None),
)

_ACTION_TARGET_STATUS: dict[str, str] = {
    "submit": "pending_review",
    "archive": "archived",
    "withdraw": "draft",
}


@pytest.mark.parametrize("target_type", ["source", "knowledge_node", "question"])
@pytest.mark.parametrize(("state", "action", "decision"), _ILLEGAL_TRANSITIONS)
def test_illegal_transition_returns_409_and_leaves_data_and_audit_unchanged(
    seeded_client: TestClient,
    tmp_path: Path,
    target_type: str,
    state: str,
    action: str,
    decision: str | None,
) -> None:
    """非法流转 → 409 INVALID_STATUS_TRANSITION（details from/to）；状态/版本/审计不变。"""
    db_path = tmp_path / _DB_FILE
    created = _create_target(seeded_client, target_type)
    target_id = created["id"]
    _reach_state(seeded_client, target_type, target_id, state)
    table = REVIEW_TARGETS[target_type]
    before = _db_target_row(db_path, table, target_id)
    before_count = _audit_count(db_path)

    body = None if decision is None else {"decision": decision}
    # submit 由 member1 发起（角色允许）；decide / archive / withdraw 由 admin1 发起（角色与
    # 自审检查通过；admin 撤回不受提交人限制），确保请求都走到状态机并被 409 拒绝。
    actor = _MEMBER_1 if action == "submit" else _ADMIN_1
    response = _transition(seeded_client, target_type, target_id, action, actor, body)

    expected_to = decision if action == "decide" else _ACTION_TARGET_STATUS[action]
    error = _assert_error(response, 409, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": state, "to": expected_to}
    assert error["message"] == "Invalid status transition"
    assert _db_target_row(db_path, table, target_id) == before
    assert _audit_count(db_path) == before_count
    readback = seeded_client.get(_target_read_path(target_type, target_id)).json()
    assert readback["status"] == state


# ---------------------------------------------------------------------------
# F. Bearer 会话身份、角色越权与自审禁止
# ---------------------------------------------------------------------------

_WRITE_ACTIONS: tuple[tuple[str, dict[str, Any] | None], ...] = (
    ("submit", None),
    ("decide", {"decision": "approved"}),
    ("archive", None),
    ("withdraw", None),
)


@pytest.mark.parametrize(("action", "body"), _WRITE_ACTIONS)
def test_missing_bearer_returns_401_without_side_effects(
    seeded_client: TestClient, tmp_path: Path, action: str, body: dict[str, Any] | None
) -> None:
    """缺 Authorization（无 Bearer）→ 401 UNAUTHENTICATED（details={}）；状态/版本/审计不变。"""
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    target_id = source["id"]
    if action != "submit":
        _reach_state(seeded_client, "source", target_id, "pending_review")
    before = _db_target_row(db_path, "sources", target_id)
    before_count = _audit_count(db_path)
    response = _transition(seeded_client, "source", target_id, action, None, body)
    error = _assert_error(response, 401, "UNAUTHENTICATED")
    assert error["details"] == {}
    assert error["message"] == "Authentication required"
    assert "REPLACE_ME" not in response.text
    assert _db_target_row(db_path, "sources", target_id) == before
    assert _audit_count(db_path) == before_count


@pytest.mark.parametrize(
    "raw_header",
    [
        "",
        " ",
        "   ",
        "Bearer",
        "Bearer ",
        "Bearer    ",
        "Basic test-token-u_member_1",
        "test-token-u_member_1",
        "Bearer test-token-u_member_1 extra",
    ],
)
def test_malformed_authorization_header_returns_401(
    seeded_client: TestClient, tmp_path: Path, raw_header: str
) -> None:
    """坏格式 Authorization（空白/非 Bearer/缺令牌/多段）→ 401 UNAUTHENTICATED；不写审计。"""
    source = make_source(seeded_client)
    response = seeded_client.post(
        _review_path("source", source["id"], "submit"),
        headers={"Authorization": raw_header},
    )
    error = _assert_error(response, 401, "UNAUTHENTICATED")
    assert error["details"] == {}
    assert error["message"] == "Authentication required"
    assert _audit_count(tmp_path / _DB_FILE) == 0
    assert seeded_client.get(f"/api/v1/sources/{source['id']}").json()["status"] == "draft"


@pytest.mark.parametrize(("action", "body"), _WRITE_ACTIONS)
def test_unknown_token_returns_401_without_echoing_token(
    seeded_client: TestClient, tmp_path: Path, action: str, body: dict[str, Any] | None
) -> None:
    """不存在的会话令牌 → 401 UNAUTHENTICATED（details={}，不回显令牌）。"""
    db_path = tmp_path / _DB_FILE
    ghost = "ghost_actor_does_not_exist"
    ghost_token = f"{_TEST_TOKEN_PREFIX}{ghost}"
    source = make_source(seeded_client)
    target_id = source["id"]
    if action != "submit":
        _reach_state(seeded_client, "source", target_id, "pending_review")
    before = _db_target_row(db_path, "sources", target_id)
    before_count = _audit_count(db_path)
    response = _transition(seeded_client, "source", target_id, action, ghost, body)
    error = _assert_error(response, 401, "UNAUTHENTICATED")
    assert error["details"] == {}
    assert error["message"] == "Authentication required"
    assert ghost not in response.text
    assert ghost_token not in response.text
    assert _db_target_row(db_path, "sources", target_id) == before
    assert _audit_count(db_path) == before_count


@pytest.mark.parametrize(
    "raw_token",
    [
        "' OR '1'='1",
        "u_member_1' --",
        "u_member_1 OR 1=1",
        "'; DROP TABLE users; --",
        "u_admin_1\x00",
    ],
)
def test_forged_token_is_rejected_and_session_lookup_is_parameterized(
    seeded_client: TestClient, tmp_path: Path, raw_token: str
) -> None:
    """SQL 注入风格/伪造 Bearer 令牌不会绕过会话校验（401 UNAUTHENTICATED），users 表完好。"""
    source = make_source(seeded_client)
    response = seeded_client.post(
        _review_path("source", source["id"], "submit"),
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    error = _assert_error(response, 401, "UNAUTHENTICATED")
    assert error["details"] == {}
    assert error["message"] == "Authentication required"
    assert raw_token not in response.text
    assert _audit_count(tmp_path / _DB_FILE) == 0
    # 表未被破坏：正常 member 仍能提交
    ok = _transition(seeded_client, "source", source["id"], "submit", _MEMBER_1)
    assert ok.status_code == 200, ok.text


def test_member_decide_forbidden_without_side_effects(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """member decide → 403 FORBIDDEN（details={}），即使该 member 是提交人也不返回自审码。"""
    db_path = tmp_path / _DB_FILE
    question = make_question(seeded_client, index=0)
    target_id = question["id"]
    _reach_state(seeded_client, "question", target_id, "pending_review")
    before = _db_target_row(db_path, "questions", target_id)
    before_count = _audit_count(db_path)
    # member2 不是提交人
    response = _transition(
        seeded_client, "question", target_id, "decide", _MEMBER_2, {"decision": "approved"}
    )
    error = _assert_error(response, 403, "FORBIDDEN")
    assert error["details"] == {}
    assert error["message"] == "Forbidden"
    assert _MEMBER_2 not in response.text
    assert _db_target_row(db_path, "questions", target_id) == before
    assert _audit_count(db_path) == before_count
    # 提交人 member1 自己 decide：角色检查先于自审检查 → 仍是 FORBIDDEN（固定口径）
    own = _transition(
        seeded_client, "question", target_id, "decide", _MEMBER_1, {"decision": "approved"}
    )
    own_error = _assert_error(own, 403, "FORBIDDEN")
    assert own_error["details"] == {}
    assert _db_target_row(db_path, "questions", target_id) == before
    assert _audit_count(db_path) == before_count


def test_member_archive_forbidden_without_side_effects(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """member archive → 403 FORBIDDEN（即使目标是 approved、即使 member 是提交人）。"""
    db_path = tmp_path / _DB_FILE
    node = make_node(seeded_client)
    target_id = node["id"]
    _reach_state(seeded_client, "knowledge_node", target_id, "approved")
    before = _db_target_row(db_path, "knowledge_nodes", target_id)
    before_count = _audit_count(db_path)
    response = _transition(seeded_client, "knowledge_node", target_id, "archive", _MEMBER_1)
    error = _assert_error(response, 403, "FORBIDDEN")
    assert error["details"] == {}
    assert error["message"] == "Forbidden"
    assert _MEMBER_1 not in response.text
    assert _db_target_row(db_path, "knowledge_nodes", target_id) == before
    assert _audit_count(db_path) == before_count


def test_admin_submit_allowed_and_reviewed_by_other_admin(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """admin 可提交（member 与 admin 均可）；另一位 admin 审核通过。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _assert_action_out(
        _transition(seeded_client, "source", target_id, "submit", _ADMIN_1),
        target_type="source",
        target_id=target_id,
        status="pending_review",
        version=2,
        action="submit_review",
        decision="pending",
        submitted_by=_ADMIN_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    _assert_action_out(
        _transition(
            seeded_client,
            "source",
            target_id,
            "decide",
            _ADMIN_2,
            {"decision": "approved", "comment": "另一位管理员审核"},
        ),
        target_type="source",
        target_id=target_id,
        status="approved",
        version=3,
        action="approve",
        decision="approved",
        submitted_by=_ADMIN_1,
        reviewed_by=_ADMIN_2,
        comment="另一位管理员审核",
        from_status="pending_review",
        to_status="approved",
    )
    rows = _audit_rows_for(tmp_path / _DB_FILE, "source", target_id)
    assert [row["submitted_by"] for row in rows] == [_ADMIN_1, _ADMIN_1]
    assert [row["reviewed_by"] for row in rows] == [None, _ADMIN_2]


@pytest.mark.parametrize("target_type", ["source", "knowledge_node", "question"])
@pytest.mark.parametrize("decision", ["approved", "approved_with_changes", "rejected"])
def test_self_review_forbidden_even_for_admin(
    seeded_client: TestClient, tmp_path: Path, target_type: str, decision: str
) -> None:
    """admin 审自己提交的条目 → 403 SELF_REVIEW_FORBIDDEN；状态仍 pending、无审计新增。"""
    db_path = tmp_path / _DB_FILE
    created = _create_target(seeded_client, target_type)
    target_id = created["id"]
    table = REVIEW_TARGETS[target_type]
    submitted = _transition(seeded_client, target_type, target_id, "submit", _ADMIN_1)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending_review"
    before = _db_target_row(db_path, table, target_id)
    before_count = _audit_count(db_path)
    assert before_count == 1

    response = _transition(
        seeded_client,
        target_type,
        target_id,
        "decide",
        _ADMIN_1,
        {"decision": decision, "comment": "自己审自己"},
    )
    error = _assert_error(response, 403, "SELF_REVIEW_FORBIDDEN")
    assert error["details"] == {}
    assert error["message"] == "Cannot review your own submission"
    assert _ADMIN_1 not in response.text
    assert _db_target_row(db_path, table, target_id) == before
    assert _audit_count(db_path) == before_count
    assert seeded_client.get(_target_read_path(target_type, target_id)).json()["status"] == (
        "pending_review"
    )

    # 另一位 admin 审核 → 200；submitted_by 仍是原提交人 admin1
    approved = _transition(
        seeded_client, target_type, target_id, "decide", _ADMIN_2, {"decision": decision}
    )
    _assert_action_out(
        approved,
        target_type=target_type,
        target_id=target_id,
        status=decision,
        version=3,
        action={
            "approved": "approve",
            "approved_with_changes": "approve_with_changes",
            "rejected": "reject",
        }[decision],
        decision=decision,
        submitted_by=_ADMIN_1,
        reviewed_by=_ADMIN_2,
        comment=None,
        from_status="pending_review",
        to_status=decision,
    )
    rows = _audit_rows_for(db_path, target_type, target_id)
    assert len(rows) == 2
    assert rows[1]["submitted_by"] == _ADMIN_1
    assert rows[1]["reviewed_by"] == _ADMIN_2


def test_admin_cannot_archive_via_decide_self_review_after_withdraw_cycle(
    seeded_client: TestClient,
) -> None:
    """admin1 提交 → admin2 撤回 → admin1 再次提交后，admin1 仍不能审自己。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    assert _transition(seeded_client, "source", target_id, "submit", _ADMIN_1).status_code == 200
    assert _transition(seeded_client, "source", target_id, "withdraw", _ADMIN_2).status_code == 200
    resubmitted = _transition(seeded_client, "source", target_id, "submit", _ADMIN_1)
    assert resubmitted.status_code == 200
    assert resubmitted.json()["version"] == 4
    denied = _transition(
        seeded_client, "source", target_id, "decide", _ADMIN_1, {"decision": "approved"}
    )
    _assert_error(denied, 403, "SELF_REVIEW_FORBIDDEN")
    allowed = _transition(
        seeded_client, "source", target_id, "decide", _ADMIN_2, {"decision": "approved"}
    )
    assert allowed.status_code == 200
    assert allowed.json()["audit_log"]["submitted_by"] == _ADMIN_1
    assert allowed.json()["audit_log"]["reviewed_by"] == _ADMIN_2


def test_archive_does_not_require_different_submitter(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """archive 不要求提交人不同：admin1 提交 → admin2 通过 → admin1 可 archive。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    assert _transition(seeded_client, "source", target_id, "submit", _ADMIN_1).status_code == 200
    assert (
        _transition(
            seeded_client, "source", target_id, "decide", _ADMIN_2, {"decision": "approved"}
        ).status_code
        == 200
    )
    archived = _transition(seeded_client, "source", target_id, "archive", _ADMIN_1)
    _assert_action_out(
        archived,
        target_type="source",
        target_id=target_id,
        status="archived",
        version=4,
        action="archive",
        decision="archived",
        submitted_by=_ADMIN_1,
        reviewed_by=_ADMIN_1,
        comment=None,
        from_status="approved",
        to_status="archived",
    )
    rows = _audit_rows_for(tmp_path / _DB_FILE, "source", target_id)
    assert rows[-1]["reviewed_by"] == _ADMIN_1
    assert rows[-1]["submitted_by"] == _ADMIN_1


def test_member_cannot_withdraw_admin_submission(seeded_client: TestClient) -> None:
    """admin 提交的条目：其他 member 不能 withdraw（403）；另一位 admin 可以。"""
    node = make_node(seeded_client)
    target_id = node["id"]
    assert (
        _transition(seeded_client, "knowledge_node", target_id, "submit", _ADMIN_1).status_code
        == 200
    )
    denied = _transition(seeded_client, "knowledge_node", target_id, "withdraw", _MEMBER_1)
    _assert_error(denied, 403, "FORBIDDEN")
    assert (
        _transition(seeded_client, "knowledge_node", target_id, "withdraw", _ADMIN_2).status_code
        == 200
    )


def test_member_submission_cannot_be_withdrawn_by_other_member_but_admin_can(
    seeded_client: TestClient,
) -> None:
    """member1 提交：member2 withdraw → 403；admin withdraw → 200。"""
    question = make_question(seeded_client, index=0)
    target_id = question["id"]
    assert _transition(seeded_client, "question", target_id, "submit", _MEMBER_1).status_code == 200
    _assert_error(
        _transition(seeded_client, "question", target_id, "withdraw", _MEMBER_2),
        403,
        "FORBIDDEN",
    )
    ok = _transition(seeded_client, "question", target_id, "withdraw", _ADMIN_1)
    assert ok.status_code == 200
    assert ok.json()["status"] == "draft"


@pytest.mark.parametrize(
    "header_name", ["Authorization", "authorization", "AUTHORIZATION", "aUtHoRiZaTiOn"]
)
def test_authorization_header_name_is_case_insensitive(
    seeded_client: TestClient, header_name: str
) -> None:
    """HTTP 头名大小写不敏感：Authorization 的各种大小写写法均能识别。"""
    source = make_source(seeded_client)
    response = seeded_client.post(
        _review_path("source", source["id"], "submit"),
        headers={header_name: f"Bearer {_TEST_TOKEN_PREFIX}{_MEMBER_1}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["audit_log"]["submitted_by"] == _MEMBER_1


def test_authorization_order_is_fixed(seeded_client: TestClient) -> None:
    """固定校验顺序：先认证；通过后依次 422 类型 → 403 角色 → 404 目标 → 403 动作级 → 409。"""
    missing = "target_that_does_not_exist"
    # 1) HTTP 层认证依赖先于一切：未知类型 + 缺 Bearer → 401 UNAUTHENTICATED
    r = _transition(seeded_client, "foo", missing, "submit", None)
    _assert_error(r, 401, "UNAUTHENTICATED")
    # 2) 认证通过后，未知类型先于角色（member submit/decide 仍 422）
    r = _transition(seeded_client, "foo", missing, "submit", _MEMBER_1)
    assert _assert_error(r, 422, "INVALID_REVIEW_TARGET_TYPE")["details"] == {
        "field": "target_type"
    }
    r = _transition(seeded_client, "foo", missing, "decide", _MEMBER_1, {"decision": "approved"})
    assert _assert_error(r, 422, "INVALID_REVIEW_TARGET_TYPE")["details"] == {
        "field": "target_type"
    }
    # 3) 认证先于目标存在性：合法类型 + 不存在目标 + 缺 Bearer → 401 UNAUTHENTICATED
    r = _transition(seeded_client, "source", missing, "submit", None)
    _assert_error(r, 401, "UNAUTHENTICATED")
    # 4) 未知令牌先于目标存在性 → 401 UNAUTHENTICATED
    r = _transition(seeded_client, "source", missing, "submit", "ghost")
    _assert_error(r, 401, "UNAUTHENTICATED")
    # 5) 角色先于目标存在性：member decide/archive 不存在目标 → 403 FORBIDDEN
    r = _transition(seeded_client, "source", missing, "decide", _MEMBER_1, {"decision": "approved"})
    assert _assert_error(r, 403, "FORBIDDEN")["details"] == {}
    r = _transition(seeded_client, "source", missing, "archive", _MEMBER_2)
    assert _assert_error(r, 403, "FORBIDDEN")["details"] == {}
    # 6) admin 对不存在目标 → 404 REVIEW_TARGET_NOT_FOUND
    r = _transition(seeded_client, "source", missing, "decide", _ADMIN_1, {"decision": "approved"})
    error = _assert_error(r, 404, "REVIEW_TARGET_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Review target not found"
    r = _transition(seeded_client, "source", missing, "archive", _ADMIN_1)
    _assert_error(r, 404, "REVIEW_TARGET_NOT_FOUND")
    # 7) member withdraw 角色允许 → 目标不存在返回 404（先于“非提交人”判断）
    r = _transition(seeded_client, "source", missing, "withdraw", _MEMBER_1)
    _assert_error(r, 404, "REVIEW_TARGET_NOT_FOUND")
    # 8) member submit 不存在目标 → 404
    r = _transition(seeded_client, "source", missing, "submit", _MEMBER_1)
    _assert_error(r, 404, "REVIEW_TARGET_NOT_FOUND")
    # 9) 请求体校验先于仓储内角色/身份检查：有效 member Bearer + 非法 decision → 422
    r = _transition(seeded_client, "source", missing, "decide", _MEMBER_1, {"decision": "archived"})
    _assert_error(r, 422, "VALIDATION_ERROR")
    # 10) 认证依赖先于请求体校验：缺 Bearer + 非法 decision → 401 UNAUTHENTICATED
    r = _transition(seeded_client, "source", missing, "decide", None, {"decision": "archived"})
    _assert_error(r, 401, "UNAUTHENTICATED")
    assert _audit_count_from_client(seeded_client) == 0


def _audit_count_from_client(client: TestClient) -> int:
    """经审计列表接口统计全部审计条数（用于不持有 db_path 的顺序测试）。"""
    response = client.get("/api/v1/reviews/audit-logs", params={"limit": 200})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["next_cursor"] is None
    return len(payload["items"])


def test_self_review_permission_precedes_state_machine(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """admin1 提交 → 被驳回 → admin1 再 decide：先命中自审 403，而非状态机 409。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    assert _transition(seeded_client, "source", target_id, "submit", _ADMIN_1).status_code == 200
    rejected = _transition(
        seeded_client, "source", target_id, "decide", _ADMIN_2, {"decision": "rejected"}
    )
    assert rejected.status_code == 200
    before = _db_target_row(tmp_path / _DB_FILE, "sources", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    response = _transition(
        seeded_client, "source", target_id, "decide", _ADMIN_1, {"decision": "approved"}
    )
    error = _assert_error(response, 403, "SELF_REVIEW_FORBIDDEN")
    assert error["details"] == {}
    assert _db_target_row(tmp_path / _DB_FILE, "sources", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


def test_withdraw_permission_precedes_state_machine(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """member1 提交→被驳回后：member2 withdraw 先命中 403；admin withdraw 走状态机 409。"""
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "rejected")
    before = _db_target_row(tmp_path / _DB_FILE, "sources", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    # 非提交人 member2：动作级权限先于状态机 → 403
    denied = _transition(seeded_client, "source", target_id, "withdraw", _MEMBER_2)
    error = _assert_error(denied, 403, "FORBIDDEN")
    assert error["details"] == {}
    assert _db_target_row(tmp_path / _DB_FILE, "sources", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count
    # 提交人 member1 本人：权限通过，状态机拒绝 → 409
    conflict = _transition(seeded_client, "source", target_id, "withdraw", _MEMBER_1)
    conflict_error = _assert_error(conflict, 409, "INVALID_STATUS_TRANSITION")
    assert conflict_error["details"] == {"from": "rejected", "to": "draft"}
    assert _db_target_row(tmp_path / _DB_FILE, "sources", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count
    # admin：权限通过，状态机拒绝 → 409
    admin_conflict = _transition(seeded_client, "source", target_id, "withdraw", _ADMIN_1)
    assert _assert_error(admin_conflict, 409, "INVALID_STATUS_TRANSITION")["details"] == {
        "from": "rejected",
        "to": "draft",
    }
    assert _db_target_row(tmp_path / _DB_FILE, "sources", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


def test_non_submitter_withdraw_on_approved_is_403_not_409(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """非提交人 member 对 approved 目标 withdraw → 403（权限先于状态机）；提交人本人 → 409。"""
    question = make_question(seeded_client, index=0)
    target_id = question["id"]
    _reach_state(seeded_client, "question", target_id, "approved")
    before = _db_target_row(tmp_path / _DB_FILE, "questions", target_id)
    before_count = _audit_count(tmp_path / _DB_FILE)
    denied = _transition(seeded_client, "question", target_id, "withdraw", _MEMBER_2)
    _assert_error(denied, 403, "FORBIDDEN")
    conflict = _transition(seeded_client, "question", target_id, "withdraw", _MEMBER_1)
    error = _assert_error(conflict, 409, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": "approved", "to": "draft"}
    assert _db_target_row(tmp_path / _DB_FILE, "questions", target_id) == before
    assert _audit_count(tmp_path / _DB_FILE) == before_count


# ---------------------------------------------------------------------------
# G. 审计查询：过滤、分页、单条读取
# ---------------------------------------------------------------------------


def _seed_mixed_audit(client: TestClient) -> dict[str, dict[str, Any]]:
    """造 9 条审计：source 2 条、knowledge_node 2 条、question1 2 条、question2 3 条。"""
    source = make_source(client)
    node = make_node(client)
    question_1 = make_question(client, index=0)
    question_2 = make_question(client, index=1)
    assert _transition(client, "source", source["id"], "submit", _MEMBER_1).status_code == 200
    assert (
        _transition(
            client, "source", source["id"], "decide", _ADMIN_1, {"decision": "approved"}
        ).status_code
        == 200
    )
    assert _transition(client, "knowledge_node", node["id"], "submit", _MEMBER_2).status_code == 200
    assert (
        _transition(client, "knowledge_node", node["id"], "withdraw", _MEMBER_2).status_code == 200
    )
    assert _transition(client, "question", question_1["id"], "submit", _MEMBER_1).status_code == 200
    assert (
        _transition(
            client, "question", question_1["id"], "decide", _ADMIN_2, {"decision": "rejected"}
        ).status_code
        == 200
    )
    assert _transition(client, "question", question_2["id"], "submit", _ADMIN_1).status_code == 200
    assert (
        _transition(
            client, "question", question_2["id"], "decide", _ADMIN_2, {"decision": "approved"}
        ).status_code
        == 200
    )
    assert _transition(client, "question", question_2["id"], "archive", _ADMIN_1).status_code == 200
    return {
        "source": source,
        "node": node,
        "question_1": question_1,
        "question_2": question_2,
    }


def _encode_cursor(payload: object) -> str:
    """把任意 JSON 值编码为无填充 base64url（用于构造非法游标）。"""
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def test_audit_logs_empty_database_returns_empty_list_without_actor(
    review_client: TestClient,
) -> None:
    """空库：GET /reviews/audit-logs 不要求身份，返回 items=[]、next_cursor=None。"""
    response = review_client.get("/api/v1/reviews/audit-logs")
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}


def test_audit_logs_lists_all_records_sorted_by_id(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """默认返回全部 9 条，按 id 升序，每条通过 audit_log.schema.json 校验。"""
    _seed_mixed_audit(seeded_client)
    payload = _list_audit_logs(seeded_client)
    assert len(payload["items"]) == 9
    assert payload["next_cursor"] is None
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    assert len(set(ids)) == 9
    # 与数据库全部行一致
    conn = _open_db(tmp_path / _DB_FILE)
    try:
        db_rows = conn.execute("SELECT * FROM audit_logs ORDER BY id ASC").fetchall()
    finally:
        conn.close()
    assert [row["id"] for row in db_rows] == ids
    for item, row in zip(payload["items"], db_rows, strict=True):
        assert item["action"] == row["action"]
        assert item["decision"] == row["decision"]
        assert item["submitted_by"] == row["submitted_by"]
        assert item["reviewed_by"] == row["reviewed_by"]
        assert item["details"] == json.loads(row["details"])
        assert item["target_version"] == row["target_version"]
        assert item["created_at"] == row["created_at"]


_FILTER_CASES: tuple[tuple[dict[str, str], int], ...] = (
    ({"target_type": "source"}, 2),
    ({"target_type": "knowledge_node"}, 2),
    ({"target_type": "question"}, 5),
    ({"target_type": "rubric"}, 0),
    ({"target_type": "other"}, 0),
    ({"target_type": "knowledge_edge"}, 0),
    ({"target_id": "source"}, 2),
    ({"target_id": "node"}, 2),
    ({"target_id": "question_1"}, 2),
    ({"target_id": "question_2"}, 3),
    ({"action": "submit_review"}, 4),
    ({"action": "approve"}, 2),
    ({"action": "approve_with_changes"}, 0),
    ({"action": "reject"}, 1),
    ({"action": "archive"}, 1),
    ({"action": "withdraw"}, 1),
    ({"action": "publish"}, 0),
    ({"decision": "pending"}, 4),
    ({"decision": "approved"}, 2),
    ({"decision": "approved_with_changes"}, 0),
    ({"decision": "rejected"}, 1),
    ({"decision": "archived"}, 1),
    ({"decision": "not_applicable"}, 1),
    ({"decision": "published"}, 0),
    ({"decision": "rolled_back"}, 0),
    ({"target_type": "question", "action": "submit_review"}, 2),
    ({"target_type": "question", "decision": "approved"}, 1),
    ({"target_type": "question", "decision": "rejected"}, 1),
    ({"target_type": "source", "decision": "approved"}, 1),
    ({"target_type": "source", "decision": "rejected"}, 0),
    ({"target_type": "source", "target_id": "source", "action": "submit_review"}, 1),
    ({"action": "approve", "decision": "approved"}, 2),
    ({"action": "submit_review", "decision": "pending"}, 4),
    ({"target_type": "question", "action": "archive"}, 1),
    ({"target_type": "question", "action": "withdraw"}, 0),
)


@pytest.mark.parametrize(("params", "expected_count"), _FILTER_CASES)
def test_audit_logs_filters_single_and_combined(
    seeded_client: TestClient, params: dict[str, str], expected_count: int
) -> None:
    """target_type/target_id/action/decision 单用与组合过滤，结果条数与字段匹配。"""
    seeded = _seed_mixed_audit(seeded_client)
    resolved = dict(params)
    if resolved.get("target_id") == "source":
        resolved["target_id"] = seeded["source"]["id"]
    elif resolved.get("target_id") == "node":
        resolved["target_id"] = seeded["node"]["id"]
    elif resolved.get("target_id") == "question_1":
        resolved["target_id"] = seeded["question_1"]["id"]
    elif resolved.get("target_id") == "question_2":
        resolved["target_id"] = seeded["question_2"]["id"]
    payload = _list_audit_logs(seeded_client, limit=200, **resolved)
    assert len(payload["items"]) == expected_count, resolved
    assert payload["next_cursor"] is None
    for item in payload["items"]:
        for key in ("target_type", "target_id", "action", "decision"):
            if key in resolved:
                assert item[key] == resolved[key]


def test_audit_logs_default_limit_is_50_and_paginates(
    review_client: TestClient, tmp_path: Path
) -> None:
    """默认 limit=50：直接插入 55 条合法审计行，第一页 50 条、第二页 5 条，无重复无遗漏。"""
    db_path = tmp_path / _DB_FILE
    for index in range(1, 56):
        _insert_bulk_audit_row(db_path, f"al_{index:032x}", index)
    first = _list_audit_logs(review_client)
    assert len(first["items"]) == 50
    assert first["items"][0]["id"] == f"al_{1:032x}"
    assert first["items"][-1]["id"] == f"al_{50:032x}"
    assert first["next_cursor"] == f"al_{50:032x}"
    second = _list_audit_logs(review_client, cursor=first["next_cursor"])
    assert len(second["items"]) == 5
    assert second["items"][0]["id"] == f"al_{51:032x}"
    assert second["items"][-1]["id"] == f"al_{55:032x}"
    assert second["next_cursor"] is None
    ids = [item["id"] for item in first["items"] + second["items"]]
    assert ids == sorted(ids)
    assert len(ids) == len(set(ids)) == 55


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 8])
def test_audit_logs_cursor_pagination_no_duplicates_or_gaps(
    seeded_client: TestClient, limit: int
) -> None:
    """不同 limit 逐页翻完 9 条：无重复、无遗漏、末页 next_cursor 为 None。"""
    _seed_mixed_audit(seeded_client)
    all_items = _list_audit_logs(seeded_client, limit=200)["items"]
    assert len(all_items) == 9
    collected: list[dict[str, Any]] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        page = _list_audit_logs(seeded_client, **params)
        assert len(page["items"]) <= limit
        collected.extend(page["items"])
        cursor = page["next_cursor"]
        pages += 1
        if cursor is None:
            break
        assert pages < 20
    assert pages == (9 + limit - 1) // limit
    assert [item["id"] for item in collected] == [item["id"] for item in all_items]
    assert len({item["id"] for item in collected}) == 9


@pytest.mark.parametrize("limit", [1, 2])
def test_audit_logs_filtered_pagination(seeded_client: TestClient, limit: int) -> None:
    """过滤与分页组合：target_type=question 的 5 条逐页翻完。"""
    _seed_mixed_audit(seeded_client)
    all_items = _list_audit_logs(seeded_client, target_type="question", limit=200)["items"]
    assert len(all_items) == 5
    collected: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"target_type": "question", "limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        page = _list_audit_logs(seeded_client, **params)
        assert all(item["target_type"] == "question" for item in page["items"])
        collected.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert [item["id"] for item in collected] == [item["id"] for item in all_items]


def test_audit_logs_cursor_beyond_last_returns_empty(seeded_client: TestClient) -> None:
    """cursor 为最后一条 id 或不存在的更大 id → 空列表、next_cursor=None。"""
    _seed_mixed_audit(seeded_client)
    all_items = _list_audit_logs(seeded_client, limit=200)["items"]
    last_id = all_items[-1]["id"]
    assert _list_audit_logs(seeded_client, cursor=last_id) == {
        "items": [],
        "next_cursor": None,
        "total": 9,
    }
    assert _list_audit_logs(seeded_client, cursor="al_zzzz") == {
        "items": [],
        "next_cursor": None,
        "total": 9,
    }


def test_audit_logs_empty_cursor_treated_as_no_cursor(seeded_client: TestClient) -> None:
    _seed_mixed_audit(seeded_client)
    page = _list_audit_logs(seeded_client, cursor="")
    assert len(page["items"]) == 9
    assert page["next_cursor"] is None


@pytest.mark.parametrize("limit", [0, -1, 201, 1000, "abc", "1.5"])
def test_audit_logs_invalid_limit_returns_422(seeded_client: TestClient, limit: Any) -> None:
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"limit": limit})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize("limit", [1, 200])
def test_audit_logs_limit_boundaries_accepted(seeded_client: TestClient, limit: int) -> None:
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"limit": limit})
    assert response.status_code == 200
    assert set(response.json()) == {"items", "next_cursor", "total"}


@pytest.mark.parametrize("target_type", list(AUDIT_TARGET_TYPES))
def test_audit_logs_accepts_all_13_target_types(
    seeded_client: TestClient, target_type: str
) -> None:
    """审计查询的 target_type 允许 13 项枚举（含非 5 类可审核对象）。"""
    _seed_mixed_audit(seeded_client)
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"target_type": target_type})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    for item in payload["items"]:
        assert item["target_type"] == target_type
        _assert_audit_schema(item)


@pytest.mark.parametrize("decision", list(AUDIT_DECISIONS))
def test_audit_logs_accepts_all_8_decisions(seeded_client: TestClient, decision: str) -> None:
    """审计查询的 decision 允许 8 项枚举。"""
    _seed_mixed_audit(seeded_client)
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"decision": decision})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    for item in payload["items"]:
        assert item["decision"] == decision
        _assert_audit_schema(item)


@pytest.mark.parametrize(
    "value", ["audit_log", "foo", "", "SOURCE", "knowledge-edge", "ai_provider", "prompt_version "]
)
def test_audit_logs_invalid_target_type_query_returns_422(
    seeded_client: TestClient, value: str
) -> None:
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"target_type": value})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize(
    "value", ["approve", "pending_review", "APPROVED", "", "unknown", "archived ", "publishedd"]
)
def test_audit_logs_invalid_decision_query_returns_422(
    seeded_client: TestClient, value: str
) -> None:
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"decision": value})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


def test_get_audit_log_by_id_matches_list_and_schema(seeded_client: TestClient) -> None:
    """单条审计读取 200，与列表项完全一致，并通过 audit_log.schema.json 校验。"""
    _seed_mixed_audit(seeded_client)
    listed = _list_audit_logs(seeded_client, limit=200)["items"]
    assert len(listed) == 9
    for item in listed:
        response = seeded_client.get(f"/api/v1/reviews/audit-logs/{item['id']}")
        assert response.status_code == 200, response.text
        assert response.json() == item
        _assert_audit_schema(response.json())


def test_get_audit_log_missing_returns_404(seeded_client: TestClient) -> None:
    response = seeded_client.get("/api/v1/reviews/audit-logs/al_missing")
    error = _assert_error(response, 404, "AUDIT_LOG_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Audit log not found"


@pytest.mark.parametrize("log_id", SPECIAL_LOG_IDS)
def test_get_audit_log_special_ids_return_404_not_500(
    seeded_client: TestClient, log_id: str
) -> None:
    """特殊/超长审计 ID：参数化查询返回 404 AUDIT_LOG_NOT_FOUND，不 500、不回显。"""
    response = seeded_client.get("/api/v1/reviews/audit-logs/" + quote(log_id, safe=""))
    error = _assert_error(response, 404, "AUDIT_LOG_NOT_FOUND")
    assert error["details"] == {}
    if len(log_id) < 100:
        assert log_id not in response.text


@pytest.mark.parametrize("value", _INJECTION_STRINGS + ("", "APPROVE", "submit"))
def test_audit_logs_action_filter_is_parameterized(
    seeded_client: TestClient, tmp_path: Path, value: str
) -> None:
    """action 过滤为自由字符串精确匹配；注入风格字符串安全返回空列表，表不变。"""
    _seed_mixed_audit(seeded_client)
    response = seeded_client.get("/api/v1/reviews/audit-logs", params={"action": value})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert all(item["action"] == value for item in payload["items"])
    assert _audit_count(tmp_path / _DB_FILE) == 9


@pytest.mark.parametrize("value", _INJECTION_STRINGS)
def test_audit_logs_target_id_filter_is_parameterized(
    seeded_client: TestClient, tmp_path: Path, value: str
) -> None:
    _seed_mixed_audit(seeded_client)
    page = _list_audit_logs(seeded_client, target_id=value)
    assert page["items"] == []
    assert _audit_count(tmp_path / _DB_FILE) == 9


def test_audit_details_only_contain_from_and_to(seeded_client: TestClient) -> None:
    """审计 details 只含 from/to 两个安全字段，不含原文、答案、密码占位符等。"""
    _seed_mixed_audit(seeded_client)
    payload = _list_audit_logs(seeded_client, limit=200)
    allowed_states = {item.value for item in ReviewStatus}
    for item in payload["items"]:
        assert set(item["details"]) == {"from", "to"}
        assert set(item["details"].values()) <= allowed_states
        assert item["details"]["from"] != item["details"]["to"] or item["action"] == "withdraw"
    text = json.dumps(payload, ensure_ascii=False)
    for forbidden in (
        "REPLACE_ME",
        "把关台测试答案",
        "把关台测试题干",
        "把关台测试来源",
        "把关台测试节点",
        "把关台测试题型卡",
        "采分点",
    ):
        assert forbidden not in text


def test_read_routes_do_not_require_authorization(seeded_client: TestClient) -> None:
    """读路由（audit-logs/pending/单条审计）不要求 Authorization，带无效凭证也不报错。"""
    _seed_mixed_audit(seeded_client)
    first_log = _list_audit_logs(seeded_client)["items"][0]
    for headers in (
        None,
        {"Authorization": "Bearer ghost_reader"},
        {"Authorization": "Bearer    "},
        {"Authorization": "Basic abc"},
    ):
        logs = seeded_client.get("/api/v1/reviews/audit-logs", headers=headers)
        assert logs.status_code == 200
        assert seeded_client.get("/api/v1/reviews/pending", headers=headers).status_code == 200
        single = seeded_client.get(f"/api/v1/reviews/audit-logs/{first_log['id']}", headers=headers)
        assert single.status_code == 200


# ---------------------------------------------------------------------------
# H. 待审列表（pending）
# ---------------------------------------------------------------------------


def test_pending_empty_database_returns_empty_list(review_client: TestClient) -> None:
    """空库：GET /reviews/pending 不要求身份；合并与按类型均为空。"""
    assert review_client.get("/api/v1/reviews/pending").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert review_client.get(
        "/api/v1/reviews/pending", params={"target_type": "source"}
    ).json() == {"items": [], "next_cursor": None, "total": 0}


def test_pending_lists_three_api_targets_sorted(seeded_client: TestClient, tmp_path: Path) -> None:
    """提交 source/knowledge_node/question 后合并列表 3 条，按 (target_type, target_id) 升序。"""
    source = make_source(seeded_client)
    node = make_node(seeded_client)
    question = make_question(seeded_client, index=0)
    submit_audits: dict[str, str] = {}
    for kind, target in (
        ("source", source),
        ("knowledge_node", node),
        ("question", question),
    ):
        response = _transition(seeded_client, kind, target["id"], "submit", _MEMBER_1)
        assert response.status_code == 200, response.text
        submit_audits[target["id"]] = response.json()["audit_log"]["created_at"]

    payload = _list_pending(seeded_client)
    assert len(payload["items"]) == 3
    assert payload["next_cursor"] is None
    expected_keys = sorted(
        [
            ("source", source["id"]),
            ("knowledge_node", node["id"]),
            ("question", question["id"]),
        ]
    )
    assert [(item["target_type"], item["target_id"]) for item in payload["items"]] == expected_keys
    assert [item["target_type"] for item in payload["items"]] == [
        "knowledge_node",
        "question",
        "source",
    ]
    for item in payload["items"]:
        assert item["status"] == "pending_review"
        assert item["version"] == 2
        assert item["updated_at"] == submit_audits[item["target_id"]]

    for kind, target in (
        ("source", source),
        ("knowledge_node", node),
        ("question", question),
    ):
        filtered = _list_pending(seeded_client, target_type=kind)
        assert len(filtered["items"]) == 1
        assert filtered["items"][0]["target_type"] == kind
        assert filtered["items"][0]["target_id"] == target["id"]
        assert filtered["items"][0]["version"] == 2
        assert filtered["next_cursor"] is None
    # 尚未有待审的其余类型为空
    for kind in ("question_type", "rubric"):
        assert _list_pending(seeded_client, target_type=kind)["items"] == []


def test_pending_excludes_approved_rejected_withdrawn(seeded_client: TestClient) -> None:
    """已 approve / reject / withdraw 的目标不再出现在待审列表。"""
    approved_source = make_source(seeded_client, name="待审-通过")
    rejected_source = make_source(seeded_client, name="待审-驳回")
    withdrawn_source = make_source(seeded_client, name="待审-撤回")
    for source in (approved_source, rejected_source, withdrawn_source):
        assert (
            _transition(seeded_client, "source", source["id"], "submit", _MEMBER_1).status_code
            == 200
        )
    assert len(_list_pending(seeded_client)["items"]) == 3
    assert (
        _transition(
            seeded_client,
            "source",
            approved_source["id"],
            "decide",
            _ADMIN_1,
            {"decision": "approved"},
        ).status_code
        == 200
    )
    assert (
        _transition(
            seeded_client,
            "source",
            rejected_source["id"],
            "decide",
            _ADMIN_1,
            {"decision": "rejected"},
        ).status_code
        == 200
    )
    assert (
        _transition(
            seeded_client, "source", withdrawn_source["id"], "withdraw", _MEMBER_1
        ).status_code
        == 200
    )
    assert _list_pending(seeded_client)["items"] == []
    assert _list_pending(seeded_client, target_type="source")["items"] == []


def test_pending_reappears_after_archived_resubmission(seeded_client: TestClient) -> None:
    """archived 后重新 submit：重新出现在待审列表且 version 更新。"""
    node = make_node(seeded_client)
    target_id = node["id"]
    _reach_state(seeded_client, "knowledge_node", target_id, "archived")
    assert _list_pending(seeded_client)["items"] == []
    resubmitted = _transition(seeded_client, "knowledge_node", target_id, "submit", _MEMBER_1)
    assert resubmitted.status_code == 200
    payload = _list_pending(seeded_client)
    assert len(payload["items"]) == 1
    item = payload["items"][0]
    assert item["target_type"] == "knowledge_node"
    assert item["target_id"] == target_id
    assert item["status"] == "pending_review"
    assert item["version"] == 5
    assert item["updated_at"] == resubmitted.json()["audit_log"]["created_at"]


def test_pending_only_contains_pending_review_targets(seeded_client: TestClient) -> None:
    """draft/pending_review/approved/rejected/archived 五态中只有 pending_review 出现。"""
    targets: list[tuple[str, str]] = []
    for state in ("draft", "pending_review", "approved", "rejected", "archived"):
        source = make_source(seeded_client, name=f"状态来源 {state}")
        _reach_state(seeded_client, "source", source["id"], state)
        targets.append((state, source["id"]))
    payload = _list_pending(seeded_client)
    assert [item["target_id"] for item in payload["items"]] == [targets[1][1]]
    assert payload["items"][0]["status"] == "pending_review"
    assert payload["items"][0]["version"] == 2


def test_pending_single_type_cursor_pagination(seeded_client: TestClient) -> None:
    """?target_type=source&limit=1 逐页翻完 3 条：无重复无遗漏，cursor 为本页最后 target_id。"""
    sources = [make_source(seeded_client, name=f"分页来源 {i}") for i in range(3)]
    for source in sources:
        assert (
            _transition(seeded_client, "source", source["id"], "submit", _MEMBER_1).status_code
            == 200
        )
    expected_ids = sorted(source["id"] for source in sources)
    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"target_type": "source", "limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        page = _list_pending(seeded_client, **params)
        assert len(page["items"]) == 1
        assert page["items"][0]["target_type"] == "source"
        collected.append(page["items"][0]["target_id"])
        if page["next_cursor"] is not None:
            assert page["next_cursor"] == page["items"][-1]["target_id"]
        cursor = page["next_cursor"]
        pages += 1
        if cursor is None:
            break
        assert pages < 10
    assert pages == 3
    assert collected == expected_ids


def test_pending_merged_cursor_pagination_with_five_types(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """5 类目标共 7 条合并分页（limit=2）：按 (target_type, target_id) 升序，cursor 不透明。"""
    db_path = tmp_path / _DB_FILE
    sources = [make_source(seeded_client, name=f"合并来源 {i}") for i in range(2)]
    node = make_node(seeded_client)
    questions = [make_question(seeded_client, index=i) for i in range(2)]
    _insert_question_type(db_path, "qt_merged_001")
    _insert_rubric(db_path, "rub_merged_001")
    pending_targets: list[tuple[str, str]] = (
        [("source", source["id"]) for source in sources]
        + [("knowledge_node", node["id"])]
        + [("question", question["id"]) for question in questions]
        + [("question_type", "qt_merged_001"), ("rubric", "rub_merged_001")]
    )
    for kind, target_id in pending_targets:
        response = _transition(seeded_client, kind, target_id, "submit", _MEMBER_1)
        assert response.status_code == 200, response.text

    all_items = _list_pending(seeded_client, limit=200)["items"]
    assert len(all_items) == 7
    assert all_items == sorted(all_items, key=lambda item: (item["target_type"], item["target_id"]))
    assert {item["target_type"] for item in all_items} == {
        "source",
        "knowledge_node",
        "question",
        "question_type",
        "rubric",
    }
    assert [item["target_type"] for item in all_items] == [
        "knowledge_node",
        "question",
        "question",
        "question_type",
        "rubric",
        "source",
        "source",
    ]
    plaintext_ids = {target_id for _, target_id in pending_targets}
    collected: list[dict[str, Any]] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        page = _list_pending(seeded_client, **params)
        assert len(page["items"]) <= 2
        if page["next_cursor"] is not None:
            assert page["next_cursor"] not in plaintext_ids
            assert len(page["next_cursor"]) > 8
        collected.extend(page["items"])
        cursor = page["next_cursor"]
        pages += 1
        if cursor is None:
            break
        assert pages < 10
    assert pages == 4
    assert collected == all_items


def test_pending_default_limit_is_50_and_paginates(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """默认 limit=50：直接插入 55 条 pending source 行，第一页 50 条、第二页 5 条。"""
    db_path = tmp_path / _DB_FILE
    for index in range(55):
        _insert_pending_source(db_path, f"src_bulk_{index:03d}")
    first = _list_pending(seeded_client)
    assert len(first["items"]) == 50
    assert first["items"][0]["target_id"] == "src_bulk_000"
    assert first["items"][-1]["target_id"] == "src_bulk_049"
    assert first["next_cursor"] is not None
    assert all(item["target_type"] == "source" for item in first["items"])
    # 无审计记录的异常数据：source 审核版本号回退初值 1（COALESCE）
    assert all(item["version"] == 1 for item in first["items"])
    second = _list_pending(seeded_client, cursor=first["next_cursor"])
    assert [item["target_id"] for item in second["items"]] == [
        f"src_bulk_{index:03d}" for index in range(50, 55)
    ]
    assert second["next_cursor"] is None
    assert len(first["items"]) + len(second["items"]) == 55


@pytest.mark.parametrize(
    "value",
    [
        "foo",
        "audit_log",
        "knowledge_edge",
        "other",
        "ai_provider_config",
        "Source",
        "SOURCE",
        "",
        "sources",
    ],
)
def test_pending_invalid_target_type_returns_422_invalid_review_target_type(
    seeded_client: TestClient, value: str
) -> None:
    response = seeded_client.get("/api/v1/reviews/pending", params={"target_type": value})
    error = _assert_error(response, 422, "INVALID_REVIEW_TARGET_TYPE")
    assert error["details"] == {"field": "target_type"}
    assert error["message"] == "Invalid review target type"


@pytest.mark.parametrize("limit", [0, -1, 201, 1000, "abc"])
def test_pending_invalid_limit_returns_422(seeded_client: TestClient, limit: Any) -> None:
    response = seeded_client.get("/api/v1/reviews/pending", params={"limit": limit})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize("limit", [1, 200])
def test_pending_limit_boundaries_accepted(seeded_client: TestClient, limit: int) -> None:
    response = seeded_client.get("/api/v1/reviews/pending", params={"limit": limit})
    assert response.status_code == 200
    assert set(response.json()) == {"items", "next_cursor", "total"}


@pytest.mark.parametrize(
    "cursor",
    [
        "not-a-cursor",
        "%%%%",
        "e30",
        base64.urlsafe_b64encode(b"[]").decode("ascii").rstrip("="),
        base64.urlsafe_b64encode(b"not-json").decode("ascii").rstrip("="),
        _encode_cursor({"target_type": "audit_log", "target_id": "x"}),
        _encode_cursor({"target_type": "source", "target_id": ""}),
        _encode_cursor({"target_type": "source", "target_id": 123}),
        _encode_cursor({"target_type": "source"}),
        _encode_cursor(["source", "x"]),
    ],
)
def test_pending_invalid_merged_cursor_returns_422_validation_error(
    seeded_client: TestClient, cursor: str
) -> None:
    """合并列表的非法不透明游标 → 422 VALIDATION_ERROR（不 500、不泄露内部细节）。"""
    response = seeded_client.get("/api/v1/reviews/pending", params={"cursor": cursor})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


def test_pending_single_type_cursor_passthrough_and_empty_cursor(
    seeded_client: TestClient,
) -> None:
    """单类型游标为上一页最后 target_id；空串游标视为未提供（合并与单类型一致）。"""
    sources = [make_source(seeded_client, name=f"游标来源 {i}") for i in range(2)]
    for source in sources:
        assert (
            _transition(seeded_client, "source", source["id"], "submit", _MEMBER_1).status_code
            == 200
        )
    ids = sorted(source["id"] for source in sources)
    page = _list_pending(seeded_client, target_type="source", cursor=ids[0])
    assert [item["target_id"] for item in page["items"]] == [ids[1]]
    assert page["next_cursor"] is None
    assert _list_pending(seeded_client, target_type="source", cursor="zzzz") == {
        "items": [],
        "next_cursor": None,
        "total": 2,
    }
    assert [
        item["target_id"]
        for item in _list_pending(seeded_client, target_type="source", cursor="")["items"]
    ] == ids
    assert [item["target_id"] for item in _list_pending(seeded_client, cursor="")["items"]] == ids


def test_pending_accepts_target_type_with_invalid_authorization(
    review_client: TestClient,
) -> None:
    response = review_client.get(
        "/api/v1/reviews/pending",
        params={"target_type": "rubric"},
        headers={"Authorization": "Bearer ghost_reader"},
    )
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}


# ---------------------------------------------------------------------------
# I. 5 类目标（question_types / rubrics 直接 SQL 插入）、未知类型、缺失目标与注入
# ---------------------------------------------------------------------------


def test_question_type_full_flow_via_direct_sql_insert(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """question_types 无 CRUD API：直接 SQL 插入最小合法 draft 行后走 submit/decide/archive。"""
    db_path = tmp_path / _DB_FILE
    qtype_id = "qt_review_flow_001"
    _insert_question_type(db_path, qtype_id)
    assert _list_pending(seeded_client, target_type="question_type")["items"] == []

    _assert_action_out(
        _transition(seeded_client, "question_type", qtype_id, "submit", _MEMBER_1),
        target_type="question_type",
        target_id=qtype_id,
        status="pending_review",
        version=2,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    pending = _list_pending(seeded_client, target_type="question_type")
    assert len(pending["items"]) == 1
    assert pending["items"][0]["target_id"] == qtype_id
    assert pending["items"][0]["version"] == 2
    assert pending["items"][0]["status"] == "pending_review"

    _assert_action_out(
        _transition(
            seeded_client,
            "question_type",
            qtype_id,
            "decide",
            _ADMIN_1,
            {"decision": "approved_with_changes", "comment": "题型卡修改后通过"},
        ),
        target_type="question_type",
        target_id=qtype_id,
        status="approved_with_changes",
        version=3,
        action="approve_with_changes",
        decision="approved_with_changes",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment="题型卡修改后通过",
        from_status="pending_review",
        to_status="approved_with_changes",
    )
    archived = _assert_action_out(
        _transition(seeded_client, "question_type", qtype_id, "archive", _ADMIN_2),
        target_type="question_type",
        target_id=qtype_id,
        status="archived",
        version=4,
        action="archive",
        decision="archived",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_2,
        comment=None,
        from_status="approved_with_changes",
        to_status="archived",
    )
    assert _db_target_row(db_path, "question_types", qtype_id) == {
        "status": "archived",
        "version": 4,
        "updated_at": archived["audit_log"]["created_at"],
    }
    rows = _audit_rows_for(db_path, "question_type", qtype_id)
    assert [row["action"] for row in rows] == ["submit_review", "approve_with_changes", "archive"]
    assert [row["target_version"] for row in rows] == [2, 3, 4]
    assert [row["submitted_by"] for row in rows] == [_MEMBER_1, _MEMBER_1, _MEMBER_1]
    assert [row["reviewed_by"] for row in rows] == [None, _ADMIN_1, _ADMIN_2]
    for row in rows:
        _assert_audit_schema(row)
    listed = _list_audit_logs(seeded_client, target_type="question_type", target_id=qtype_id)
    assert len(listed["items"]) == 3
    assert _list_pending(seeded_client)["items"] == []


def test_rubric_full_flow_via_direct_sql_insert(seeded_client: TestClient, tmp_path: Path) -> None:
    """rubrics 直接 SQL 插入（scoring_points 非空、total_points 合法）后走完整流转。"""
    db_path = tmp_path / _DB_FILE
    rubric_id = "rub_review_flow_001"
    _insert_rubric(db_path, rubric_id, total_points=8.5)
    assert _list_pending(seeded_client, target_type="rubric")["items"] == []

    _assert_action_out(
        _transition(seeded_client, "rubric", rubric_id, "submit", _MEMBER_1),
        target_type="rubric",
        target_id=rubric_id,
        status="pending_review",
        version=2,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    pending = _list_pending(seeded_client, target_type="rubric")
    assert [item["target_id"] for item in pending["items"]] == [rubric_id]
    assert pending["items"][0]["version"] == 2

    _assert_action_out(
        _transition(
            seeded_client,
            "rubric",
            rubric_id,
            "decide",
            _ADMIN_2,
            {"decision": "approved", "comment": "评分细则通过"},
        ),
        target_type="rubric",
        target_id=rubric_id,
        status="approved",
        version=3,
        action="approve",
        decision="approved",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_2,
        comment="评分细则通过",
        from_status="pending_review",
        to_status="approved",
    )
    archived = _assert_action_out(
        _transition(seeded_client, "rubric", rubric_id, "archive", _ADMIN_1),
        target_type="rubric",
        target_id=rubric_id,
        status="archived",
        version=4,
        action="archive",
        decision="archived",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment=None,
        from_status="approved",
        to_status="archived",
    )
    assert _db_target_row(db_path, "rubrics", rubric_id) == {
        "status": "archived",
        "version": 4,
        "updated_at": archived["audit_log"]["created_at"],
    }
    conn = _open_db(db_path)
    try:
        db_row = conn.execute(
            "SELECT scoring_points, total_points FROM rubrics WHERE id = ?", (rubric_id,)
        ).fetchone()
    finally:
        conn.close()
    assert db_row["total_points"] == 8.5
    assert json.loads(db_row["scoring_points"]) == [
        {"id": "sp_1", "description": "采分点（测试数据）", "points": 8.5}
    ]
    rows = _audit_rows_for(db_path, "rubric", rubric_id)
    assert [row["action"] for row in rows] == ["submit_review", "approve", "archive"]
    assert [row["target_version"] for row in rows] == [2, 3, 4]
    for row in rows:
        _assert_audit_schema(row)
    listed = _list_audit_logs(seeded_client, target_type="rubric", target_id=rubric_id)
    assert len(listed["items"]) == 3


def test_question_type_reject_resubmit_and_rubric_withdraw(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """question_type 驳回后重新提交并通过；rubric 由提交人本人撤回。"""
    db_path = tmp_path / _DB_FILE
    _insert_question_type(db_path, "qt_reject_001")
    _insert_rubric(db_path, "rub_withdraw_001")
    assert (
        _transition(
            seeded_client, "question_type", "qt_reject_001", "submit", _MEMBER_1
        ).status_code
        == 200
    )
    rejected = _transition(
        seeded_client,
        "question_type",
        "qt_reject_001",
        "decide",
        _ADMIN_1,
        {"decision": "rejected", "comment": "补充题型卡内容"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["version"] == 3
    assert rejected.json()["audit_log"]["action"] == "reject"
    resubmitted = _transition(seeded_client, "question_type", "qt_reject_001", "submit", _MEMBER_2)
    assert resubmitted.status_code == 200
    assert resubmitted.json()["version"] == 4
    assert resubmitted.json()["audit_log"]["submitted_by"] == _MEMBER_2
    approved = _transition(
        seeded_client,
        "question_type",
        "qt_reject_001",
        "decide",
        _ADMIN_2,
        {"decision": "approved"},
    )
    assert approved.status_code == 200
    assert approved.json()["version"] == 5
    assert approved.json()["audit_log"]["submitted_by"] == _MEMBER_2
    assert approved.json()["audit_log"]["reviewed_by"] == _ADMIN_2
    assert _db_target_row(db_path, "question_types", "qt_reject_001")["status"] == "approved"

    assert (
        _transition(seeded_client, "rubric", "rub_withdraw_001", "submit", _MEMBER_1).status_code
        == 200
    )
    withdrawn = _transition(seeded_client, "rubric", "rub_withdraw_001", "withdraw", _MEMBER_1)
    _assert_action_out(
        withdrawn,
        target_type="rubric",
        target_id="rub_withdraw_001",
        status="draft",
        version=3,
        action="withdraw",
        decision="not_applicable",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="pending_review",
        to_status="draft",
    )
    assert _db_target_row(db_path, "rubrics", "rub_withdraw_001")["status"] == "draft"
    assert _list_pending(seeded_client)["items"] == []


@pytest.mark.parametrize("target_type", UNKNOWN_TARGET_TYPES)
@pytest.mark.parametrize(("action", "body"), _WRITE_ACTIONS)
def test_unknown_target_type_returns_422_for_all_actions(
    seeded_client: TestClient,
    tmp_path: Path,
    target_type: str,
    action: str,
    body: dict[str, Any] | None,
) -> None:
    """未知 target_type（含 audit_log/other/表名/大小写变体）→ 422 INVALID_REVIEW_TARGET_TYPE。"""
    db_path = tmp_path / _DB_FILE
    before_count = _audit_count(db_path)
    response = _transition(seeded_client, target_type, "some_target_id", action, _ADMIN_1, body)
    error = _assert_error(response, 422, "INVALID_REVIEW_TARGET_TYPE")
    assert error["details"] == {"field": "target_type"}
    assert error["message"] == "Invalid review target type"
    assert _audit_count(db_path) == before_count


def test_unknown_target_type_rejected_even_with_existing_target(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """即使目标 id 真实存在，未知类型/表名仍被 422 拒绝，且不会跨表命中。"""
    source = make_source(seeded_client)
    for wrong_type in (
        "audit_log",
        "other",
        "knowledge_edge",
        "ai_provider_config",
        "sources",
        "questions",
        "knowledge_nodes",
        "rubrics",
        "question_types",
    ):
        response = _transition(seeded_client, wrong_type, source["id"], "submit", _MEMBER_1)
        error = _assert_error(response, 422, "INVALID_REVIEW_TARGET_TYPE")
        assert error["details"] == {"field": "target_type"}
    assert _audit_count(tmp_path / _DB_FILE) == 0
    assert seeded_client.get(f"/api/v1/sources/{source['id']}").json()["status"] == "draft"


_MISSING_TARGET_CASES: tuple[tuple[str, dict[str, Any] | None, str], ...] = (
    ("submit", None, _MEMBER_1),
    ("decide", {"decision": "approved"}, _ADMIN_1),
    ("archive", None, _ADMIN_1),
    ("withdraw", None, _MEMBER_1),
)


@pytest.mark.parametrize("target_type", list(REVIEW_TARGETS))
@pytest.mark.parametrize(("action", "body", "actor"), _MISSING_TARGET_CASES)
def test_missing_target_returns_404_for_all_types_and_actions(
    seeded_client: TestClient,
    tmp_path: Path,
    target_type: str,
    action: str,
    body: dict[str, Any] | None,
    actor: str,
) -> None:
    """5 类合法类型 × 4 个动作：目标不存在 → 404 REVIEW_TARGET_NOT_FOUND（details={}）。"""
    db_path = tmp_path / _DB_FILE
    before_count = _audit_count(db_path)
    response = _transition(seeded_client, target_type, "missing_target_id", action, actor, body)
    error = _assert_error(response, 404, "REVIEW_TARGET_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Review target not found"
    assert _audit_count(db_path) == before_count


@pytest.mark.parametrize("target_id", SPECIAL_TARGET_IDS)
def test_special_target_ids_return_404_not_500(
    seeded_client: TestClient, tmp_path: Path, target_id: str
) -> None:
    """特殊/超长目标 ID：参数化查询返回 404 REVIEW_TARGET_NOT_FOUND，不 500、不写审计。"""
    db_path = tmp_path / _DB_FILE
    before_count = _audit_count(db_path)
    response = _transition(seeded_client, "source", target_id, "submit", _MEMBER_1)
    error = _assert_error(response, 404, "REVIEW_TARGET_NOT_FOUND")
    assert error["details"] == {}
    assert _audit_count(db_path) == before_count


def test_target_id_is_looked_up_only_in_mapped_table(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """source 的 id 以其他目标类型提交 → 404（只查该类型映射的表，不跨表）。"""
    source = make_source(seeded_client)
    for other_type in ("knowledge_node", "question", "question_type", "rubric"):
        response = _transition(seeded_client, other_type, source["id"], "submit", _MEMBER_1)
        error = _assert_error(response, 404, "REVIEW_TARGET_NOT_FOUND")
        assert error["details"] == {}
    assert _audit_count(tmp_path / _DB_FILE) == 0
    assert seeded_client.get(f"/api/v1/sources/{source['id']}").json()["status"] == "draft"


@pytest.mark.parametrize("injected", _INJECTION_STRINGS)
def test_sql_injection_comment_stored_verbatim_and_tables_intact(
    seeded_client: TestClient, tmp_path: Path, injected: str
) -> None:
    """注入风格 comment 原样存入审计（参数化绑定），不破坏表、不影响后续查询。"""
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    target_id = source["id"]
    _reach_state(seeded_client, "source", target_id, "pending_review")
    response = _transition(
        seeded_client,
        "source",
        target_id,
        "decide",
        _ADMIN_1,
        {"decision": "approved", "comment": injected},
    )
    payload = _assert_action_out(
        response,
        target_type="source",
        target_id=target_id,
        status="approved",
        version=3,
        action="approve",
        decision="approved",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment=injected,
        from_status="pending_review",
        to_status="approved",
    )
    rows = _audit_rows_for(db_path, "source", target_id)
    assert rows[-1]["comment"] == injected
    got = seeded_client.get(f"/api/v1/reviews/audit-logs/{payload['audit_log']['id']}")
    assert got.status_code == 200
    assert got.json()["comment"] == injected
    assert _audit_count(db_path) == 2
    assert seeded_client.get(f"/api/v1/sources/{target_id}").json()["status"] == "approved"


@pytest.mark.parametrize("injected", _INJECTION_STRINGS)
def test_sql_injection_target_id_returns_404_and_tables_intact(
    seeded_client: TestClient, tmp_path: Path, injected: str
) -> None:
    """注入风格 target_id 不改变 SQL 语义：404、无审计、表完好可继续写入。"""
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    response = _transition(seeded_client, "source", injected, "submit", _MEMBER_1)
    error = _assert_error(response, 404, "REVIEW_TARGET_NOT_FOUND")
    assert error["details"] == {}
    assert _audit_count(db_path) == 0
    assert seeded_client.get(f"/api/v1/sources/{source['id']}").status_code == 200
    ok = _transition(seeded_client, "source", source["id"], "submit", _MEMBER_1)
    assert ok.status_code == 200, ok.text
    assert _audit_count(db_path) == 1


def test_sql_injection_rubric_id_is_stored_and_transitioned_verbatim(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """含注入片段的 rubric id 直接入库后，可经把关台正常流转，审计 target_id 原样保存。"""
    db_path = tmp_path / _DB_FILE
    injected_id = "rub'; DROP TABLE rubrics; --"
    _insert_rubric(db_path, injected_id)
    _assert_action_out(
        _transition(seeded_client, "rubric", injected_id, "submit", _MEMBER_1),
        target_type="rubric",
        target_id=injected_id,
        status="pending_review",
        version=2,
        action="submit_review",
        decision="pending",
        submitted_by=_MEMBER_1,
        reviewed_by=None,
        comment=None,
        from_status="draft",
        to_status="pending_review",
    )
    pending = _list_pending(seeded_client, target_type="rubric")
    assert [item["target_id"] for item in pending["items"]] == [injected_id]
    decided = _transition(
        seeded_client, "rubric", injected_id, "decide", _ADMIN_1, {"decision": "approved"}
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["target_id"] == injected_id
    assert decided.json()["status"] == "approved"
    rows = _audit_rows_for(db_path, "rubric", injected_id)
    assert [row["target_id"] for row in rows] == [injected_id, injected_id]
    assert _db_target_row(db_path, "rubrics", injected_id)["status"] == "approved"
    assert (
        seeded_client.get("/api/v1/reviews/pending", params={"target_type": "rubric"}).json()[
            "items"
        ]
        == []
    )


# ---------------------------------------------------------------------------
# J. 并发（确定性：Barrier 同步 + 超时保护 + 线程专属 TestClient）
# ---------------------------------------------------------------------------


def _join_threads(threads: list[threading.Thread], timeout: float = 30.0) -> None:
    """在超时内等待全部线程结束；仍有存活线程则判定失败。"""
    for thread in threads:
        thread.join(timeout=timeout)
    assert all(not thread.is_alive() for thread in threads), "并发线程未在超时内结束"


def _assert_error_payload(payload: dict[str, Any], code: str) -> dict[str, Any]:
    """对已解析的错误 JSON 断言统一格式、英文短句与无内部信息泄露。"""
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"] and error["message"].isascii()
    assert isinstance(error["details"], dict)
    dumped = json.dumps(payload, ensure_ascii=False)
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in dumped, f"error payload leaked internal marker: {marker!r}"
    return error


def _run_concurrent_posts(
    clients: list[TestClient],
    specs: list[tuple[str, dict[str, str] | None, dict[str, Any] | None]],
) -> list[tuple[int, dict[str, Any], dict[str, Any] | None]]:
    """多线程各用专属 TestClient 在同一 Barrier 后并发 POST，返回 (状态码, JSON, 请求体)。"""
    assert len(clients) == len(specs)
    barrier = threading.Barrier(len(specs), timeout=10)
    results: list[tuple[int, dict[str, Any], dict[str, Any] | None]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker(
        client: TestClient,
        path: str,
        headers: dict[str, str] | None,
        body: dict[str, Any] | None,
    ) -> None:
        try:
            barrier.wait()
            response = client.post(path, headers=headers, json=body)
            with lock:
                results.append((response.status_code, response.json(), body))
        except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
            with lock:
                errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(client, path, headers, body), daemon=True)
        for client, (path, headers, body) in zip(clients, specs, strict=True)
    ]
    for thread in threads:
        thread.start()
    _join_threads(threads)
    assert errors == []
    return results


@pytest.mark.parametrize(
    ("decision_a", "decision_b"),
    [
        ("approved", "rejected"),
        ("approved", "approved"),
        ("approved_with_changes", "rejected"),
    ],
)
def test_concurrent_decide_exactly_one_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
    decision_a: str,
    decision_b: str,
) -> None:
    """两 admin 同时 decide 同一 pending 目标：恰 1×200 + 1×409，审计只有一条 decide。"""
    from app.main import create_app

    db_path = tmp_path / "concurrent-decide.db"
    _use_temp_db(monkeypatch, db_path)
    seed_user(db_path, _ADMIN_1, "admin")
    seed_user(db_path, _ADMIN_2, "admin")
    seed_user(db_path, _MEMBER_1, "member")
    with TestClient(create_app()) as setup_client:
        source = make_source(setup_client)
        target_id = source["id"]
        assert (
            _transition(setup_client, "source", target_id, "submit", _MEMBER_1).status_code == 200
        )
    path = _review_path("source", target_id, "decide")
    specs: list[tuple[str, dict[str, str] | None, dict[str, Any] | None]] = [
        (path, _headers(_ADMIN_1), {"decision": decision_a, "comment": "并发 A"}),
        (path, _headers(_ADMIN_2), {"decision": decision_b, "comment": "并发 B"}),
    ]
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in specs]
        for client in clients:
            assert client.get("/api/v1/reviews/pending").status_code == 200
        results = _run_concurrent_posts(clients, specs)
    assert sorted(status for status, _, _ in results) == [200, 409]
    _, ok, ok_body = next(item for item in results if item[0] == 200)
    _, conflict, conflict_body = next(item for item in results if item[0] == 409)
    assert ok_body is not None and conflict_body is not None
    _assert_audit_schema(ok["audit_log"])
    assert ok["status"] == ok_body["decision"]
    assert ok["version"] == 3
    assert ok["audit_log"]["reviewed_by"] in (_ADMIN_1, _ADMIN_2)
    assert ok["audit_log"]["comment"] == ok_body["comment"]
    error = _assert_error_payload(conflict, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": ok["status"], "to": conflict_body["decision"]}
    rows = _audit_rows_for(db_path, "source", target_id)
    assert len(rows) == 2
    assert rows[0]["action"] == "submit_review"
    assert rows[1]["id"] == ok["audit_log"]["id"]
    assert rows[1]["decision"] == ok["status"]
    assert rows[1]["reviewed_by"] == ok["audit_log"]["reviewed_by"]
    assert rows[1]["comment"] == ok_body["comment"]
    with TestClient(create_app()) as verifier:
        readback = verifier.get(f"/api/v1/sources/{target_id}")
        assert readback.status_code == 200
        assert readback.json()["status"] == ok["status"]
        assert verifier.get("/api/v1/reviews/pending").json() == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }


def test_concurrent_decide_with_submitter_admin_yields_200_and_self_review_403(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """admin1 提交后 admin1（自审）与 admin2 同时 decide：admin2 200、admin1 403，审计仅 1 条。"""
    from app.main import create_app

    db_path = tmp_path / "concurrent-decide.db"
    _use_temp_db(monkeypatch, db_path)
    seed_user(db_path, _ADMIN_1, "admin")
    seed_user(db_path, _ADMIN_2, "admin")
    with TestClient(create_app()) as setup_client:
        node = make_node(setup_client)
        target_id = node["id"]
        assert (
            _transition(setup_client, "knowledge_node", target_id, "submit", _ADMIN_1).status_code
            == 200
        )
    path = _review_path("knowledge_node", target_id, "decide")
    specs: list[tuple[str, dict[str, str] | None, dict[str, Any] | None]] = [
        (path, _headers(_ADMIN_1), {"decision": "approved", "comment": "自己审自己"}),
        (path, _headers(_ADMIN_2), {"decision": "rejected", "comment": "另一管理员驳回"}),
    ]
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in specs]
        for client in clients:
            assert client.get("/api/v1/reviews/pending").status_code == 200
        results = _run_concurrent_posts(clients, specs)
    assert sorted(status for status, _, _ in results) == [200, 403]
    _, ok, _ = next(item for item in results if item[0] == 200)
    _, denied, _ = next(item for item in results if item[0] == 403)
    assert ok["status"] == "rejected"
    assert ok["audit_log"]["reviewed_by"] == _ADMIN_2
    assert ok["audit_log"]["submitted_by"] == _ADMIN_1
    assert ok["audit_log"]["action"] == "reject"
    error = _assert_error_payload(denied, "SELF_REVIEW_FORBIDDEN")
    assert error["details"] == {}
    rows = _audit_rows_for(db_path, "knowledge_node", target_id)
    assert len(rows) == 2
    assert [row["action"] for row in rows] == ["submit_review", "reject"]
    assert rows[1]["reviewed_by"] == _ADMIN_2
    with TestClient(create_app()) as verifier:
        readback = verifier.get(f"/api/v1/knowledge-nodes/{target_id}").json()
        assert readback["status"] == "rejected"
        assert readback["version"] == 3


@pytest.mark.parametrize(
    ("actor_a", "actor_b"),
    [(_MEMBER_1, _MEMBER_2), (_MEMBER_1, _ADMIN_1), (_ADMIN_1, _ADMIN_2)],
)
def test_concurrent_submit_exactly_one_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
    actor_a: str,
    actor_b: str,
) -> None:
    """两请求同时 submit 同一 draft 目标：恰 1×200 + 1×409，审计只有一条 submit_review。"""
    from app.main import create_app

    db_path = tmp_path / "concurrent-submit.db"
    _use_temp_db(monkeypatch, db_path)
    for user_id, role in (
        (_ADMIN_1, "admin"),
        (_ADMIN_2, "admin"),
        (_MEMBER_1, "member"),
        (_MEMBER_2, "member"),
    ):
        seed_user(db_path, user_id, role)
    with TestClient(create_app()) as setup_client:
        question = make_question(setup_client, index=0)
        target_id = question["id"]
    path = _review_path("question", target_id, "submit")
    specs: list[tuple[str, dict[str, str] | None, dict[str, Any] | None]] = [
        (path, _headers(actor_a), None),
        (path, _headers(actor_b), None),
    ]
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in specs]
        for client in clients:
            assert client.get("/api/v1/reviews/pending").status_code == 200
        results = _run_concurrent_posts(clients, specs)
    assert sorted(status for status, _, _ in results) == [200, 409]
    _, ok, _ = next(item for item in results if item[0] == 200)
    _, conflict, _ = next(item for item in results if item[0] == 409)
    assert ok["status"] == "pending_review"
    assert ok["version"] == 2
    assert ok["audit_log"]["action"] == "submit_review"
    assert ok["audit_log"]["decision"] == "pending"
    assert ok["audit_log"]["reviewed_by"] is None
    assert ok["audit_log"]["submitted_by"] in (actor_a, actor_b)
    error = _assert_error_payload(conflict, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": "pending_review", "to": "pending_review"}
    rows = _audit_rows_for(db_path, "question", target_id)
    assert len(rows) == 1
    assert rows[0]["id"] == ok["audit_log"]["id"]
    assert rows[0]["submitted_by"] == ok["audit_log"]["submitted_by"]
    with TestClient(create_app()) as verifier:
        readback = verifier.get(f"/api/v1/questions/{target_id}").json()
        assert readback["status"] == "pending_review"
        assert readback["version"] == 2
        pending = verifier.get("/api/v1/reviews/pending").json()
        assert [item["target_id"] for item in pending["items"]] == [target_id]


def test_concurrent_withdraw_exactly_one_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """提交人 member1 与 admin1 同时 withdraw 同一 pending 目标：恰 1×200 + 1×409。"""
    from app.main import create_app

    db_path = tmp_path / "concurrent-withdraw.db"
    _use_temp_db(monkeypatch, db_path)
    seed_user(db_path, _ADMIN_1, "admin")
    seed_user(db_path, _MEMBER_1, "member")
    with TestClient(create_app()) as setup_client:
        source = make_source(setup_client)
        target_id = source["id"]
        assert (
            _transition(setup_client, "source", target_id, "submit", _MEMBER_1).status_code == 200
        )
    path = _review_path("source", target_id, "withdraw")
    specs: list[tuple[str, dict[str, str] | None, dict[str, Any] | None]] = [
        (path, _headers(_MEMBER_1), None),
        (path, _headers(_ADMIN_1), None),
    ]
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in specs]
        for client in clients:
            assert client.get("/api/v1/reviews/pending").status_code == 200
        results = _run_concurrent_posts(clients, specs)
    assert sorted(status for status, _, _ in results) == [200, 409]
    _, ok, _ = next(item for item in results if item[0] == 200)
    _, conflict, _ = next(item for item in results if item[0] == 409)
    assert ok["status"] == "draft"
    assert ok["version"] == 3
    assert ok["audit_log"]["action"] == "withdraw"
    assert ok["audit_log"]["decision"] == "not_applicable"
    assert ok["audit_log"]["submitted_by"] in (_MEMBER_1, _ADMIN_1)
    error = _assert_error_payload(conflict, "INVALID_STATUS_TRANSITION")
    assert error["details"] == {"from": "draft", "to": "draft"}
    rows = _audit_rows_for(db_path, "source", target_id)
    assert len(rows) == 2
    assert [row["action"] for row in rows] == ["submit_review", "withdraw"]
    with TestClient(create_app()) as verifier:
        readback = verifier.get(f"/api/v1/sources/{target_id}").json()
        assert readback["status"] == "draft"


# ---------------------------------------------------------------------------
# K. 回归：既有 CRUD / health / capabilities / 错误格式 / 持久化 / 500 / 路由注册
# ---------------------------------------------------------------------------


def test_health_and_capabilities_unchanged(seeded_client: TestClient) -> None:
    health = seeded_client.get("/api/v1/health")
    assert health.status_code == 200
    health_payload = health.json()
    assert health_payload["status"] == "ok"
    assert health_payload["version"] == "0.1.0"
    caps = seeded_client.get("/api/v1/capabilities")
    assert caps.status_code == 200
    assert caps.json() == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }


def test_regression_sources_crud_and_usage_scope(seeded_client: TestClient) -> None:
    """出处簿 CRUD 正常；许可规则抽查：draft 不可 global，经把关台通过后 A/textbook 可 global。"""
    created = make_source(seeded_client)
    source_id = created["id"]
    assert created["status"] == "draft"
    assert created["version"] == "人教版 2019 版"
    got = seeded_client.get(f"/api/v1/sources/{source_id}")
    assert got.status_code == 200
    assert got.json()["id"] == source_id
    patched = seeded_client.patch(f"/api/v1/sources/{source_id}", json={"name": "改名后的来源"})
    assert patched.status_code == 200
    assert patched.json()["name"] == "改名后的来源"
    assert patched.json()["version"] == "人教版 2019 版"
    listed = seeded_client.get("/api/v1/sources", params={"status": "draft"})
    assert listed.status_code == 200
    assert source_id in [item["id"] for item in listed.json()["items"]]
    denied = seeded_client.patch(f"/api/v1/sources/{source_id}", json={"usage_scope": "global"})
    error = _assert_error(denied, 422, "USAGE_SCOPE_NOT_ALLOWED")
    assert error["details"] == {"field": "usage_scope"}
    assert _transition(seeded_client, "source", source_id, "submit", _MEMBER_1).status_code == 200
    assert (
        _transition(
            seeded_client, "source", source_id, "decide", _ADMIN_1, {"decision": "approved"}
        ).status_code
        == 200
    )
    ok = seeded_client.patch(f"/api/v1/sources/{source_id}", json={"usage_scope": "global"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["usage_scope"] == "global"
    assert ok.json()["status"] == "approved"
    assert ok.json()["version"] == "人教版 2019 版"
    deleted = seeded_client.delete(f"/api/v1/sources/{source_id}")
    assert deleted.status_code == 204
    _assert_error(seeded_client.get(f"/api/v1/sources/{source_id}"), 404, "SOURCE_NOT_FOUND")


def test_regression_knowledge_nodes_crud(seeded_client: TestClient) -> None:
    node = make_node(seeded_client)
    node_id = node["id"]
    assert seeded_client.get(f"/api/v1/knowledge-nodes/{node_id}").status_code == 200
    patched = seeded_client.patch(f"/api/v1/knowledge-nodes/{node_id}", json={"name": "改名节点"})
    assert patched.status_code == 200
    assert patched.json()["name"] == "改名节点"
    assert patched.json()["version"] == 2
    listed = seeded_client.get("/api/v1/knowledge-nodes")
    assert listed.status_code == 200
    assert node_id in [item["id"] for item in listed.json()["items"]]
    submitted = _transition(seeded_client, "knowledge_node", node_id, "submit", _MEMBER_1)
    assert submitted.status_code == 200
    assert submitted.json()["version"] == 3
    deleted = seeded_client.delete(f"/api/v1/knowledge-nodes/{node_id}")
    assert deleted.status_code == 204
    _assert_error(
        seeded_client.get(f"/api/v1/knowledge-nodes/{node_id}"),
        404,
        "KNOWLEDGE_NODE_NOT_FOUND",
    )


def test_regression_questions_crud_and_duplicate(seeded_client: TestClient) -> None:
    question = make_question(seeded_client, index=0)
    question_id = question["id"]
    assert seeded_client.get(f"/api/v1/questions/{question_id}").status_code == 200
    patched = seeded_client.patch(f"/api/v1/questions/{question_id}", json={"difficulty": "medium"})
    assert patched.status_code == 200
    assert patched.json()["difficulty"] == "medium"
    assert patched.json()["version"] == 2
    duplicate = seeded_client.post(
        "/api/v1/questions",
        json={
            "subject": "math",
            "question_form": "solution",
            "stem": {"text": "把关台测试题干 0", "latex": [], "figure_refs": []},
            "answer": "把关台测试答案 0",
        },
    )
    error = _assert_error(duplicate, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": question_id}
    submitted = _transition(seeded_client, "question", question_id, "submit", _MEMBER_1)
    assert submitted.status_code == 200
    assert submitted.json()["version"] == 3
    deleted = seeded_client.delete(f"/api/v1/questions/{question_id}")
    assert deleted.status_code == 204
    _assert_error(seeded_client.get(f"/api/v1/questions/{question_id}"), 404, "QUESTION_NOT_FOUND")


def test_error_format_consistent_for_existing_and_new_routes(seeded_client: TestClient) -> None:
    _assert_error(seeded_client.get("/api/v1/nope"), 404, "NOT_FOUND")
    _assert_error(seeded_client.post("/api/v1/reviews/pending"), 405, "METHOD_NOT_ALLOWED")
    _assert_error(
        seeded_client.get("/api/v1/questions", params={"limit": 0}), 422, "VALIDATION_ERROR"
    )
    _assert_error(seeded_client.get("/api/v1/sources/src_missing"), 404, "SOURCE_NOT_FOUND")
    _assert_error(
        seeded_client.get("/api/v1/knowledge-nodes/kn_missing"), 404, "KNOWLEDGE_NODE_NOT_FOUND"
    )
    _assert_error(seeded_client.get("/api/v1/questions/q_missing"), 404, "QUESTION_NOT_FOUND")
    _assert_error(
        seeded_client.get("/api/v1/reviews/pending", params={"limit": 0}),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        seeded_client.get("/api/v1/reviews/audit-logs/al_missing"), 404, "AUDIT_LOG_NOT_FOUND"
    )
    _assert_error(seeded_client.post("/api/v1/reviews/audit-logs"), 405, "METHOD_NOT_ALLOWED")
    _assert_error(seeded_client.delete("/api/v1/reviews/pending"), 405, "METHOD_NOT_ALLOWED")


def test_unhandled_exception_still_generic_500(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """未捕获异常仍统一为 500 INTERNAL_ERROR，不泄露内部细节（新增 reviews 路由后不变）。"""
    from app.main import create_app

    _use_temp_db(monkeypatch, tmp_path / "reviews-500.db")
    application = create_app()

    @application.get("/api/v1/_test/reviews_boom")
    def _boom() -> None:
        raise RuntimeError("sensitive internal detail: C:/private/reviews.db")

    with TestClient(application, raise_server_exceptions=False) as error_client:
        response = error_client.get("/api/v1/_test/reviews_boom")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Internal server error", "details": {}}
    }
    assert "sensitive" not in response.text
    assert "Traceback" not in response.text
    assert "reviews-500.db" not in response.text


def test_persistence_across_testclient_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """跨 TestClient（应用实例）重启：目标状态与审计保留，可继续流转。"""
    from app.main import create_app

    db_path = tmp_path / "reviews-persist.db"
    _use_temp_db(monkeypatch, db_path)
    seed_user(db_path, _ADMIN_1, "admin")
    seed_user(db_path, _ADMIN_2, "admin")
    seed_user(db_path, _MEMBER_1, "member")
    with TestClient(create_app()) as first_client:
        source = make_source(first_client)
        target_id = source["id"]
        submitted = _transition(first_client, "source", target_id, "submit", _MEMBER_1)
        assert submitted.status_code == 200
        decided = _transition(
            first_client,
            "source",
            target_id,
            "decide",
            _ADMIN_1,
            {"decision": "approved", "comment": "重启前通过"},
        )
        assert decided.status_code == 200
        first_logs = first_client.get("/api/v1/reviews/audit-logs").json()
        assert len(first_logs["items"]) == 2
    with TestClient(create_app()) as second_client:
        readback = second_client.get(f"/api/v1/sources/{target_id}")
        assert readback.status_code == 200
        assert readback.json()["status"] == "approved"
        assert readback.json()["version"] == "人教版 2019 版"
        assert second_client.get("/api/v1/reviews/audit-logs").json() == first_logs
        archived = _transition(second_client, "source", target_id, "archive", _ADMIN_2)
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"
        assert archived.json()["version"] == 4
        assert archived.json()["audit_log"]["submitted_by"] == _MEMBER_1
        assert archived.json()["audit_log"]["reviewed_by"] == _ADMIN_2
        assert second_client.get("/api/v1/reviews/pending").json() == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }
        final_logs = second_client.get("/api/v1/reviews/audit-logs").json()
        assert len(final_logs["items"]) == 3
        first_ids = {item["id"] for item in first_logs["items"]}
        final_ids = {item["id"] for item in final_logs["items"]}
        assert first_ids < final_ids


def test_openapi_includes_reviews_routes(seeded_client: TestClient) -> None:
    spec = seeded_client.get("/openapi.json").json()
    paths = spec["paths"]
    expected = {
        "/api/v1/reviews/{target_type}/{target_id}/submit": {"post"},
        "/api/v1/reviews/{target_type}/{target_id}/decide": {"post"},
        "/api/v1/reviews/{target_type}/{target_id}/archive": {"post"},
        "/api/v1/reviews/{target_type}/{target_id}/withdraw": {"post"},
        "/api/v1/reviews/audit-logs": {"get"},
        "/api/v1/reviews/audit-logs/{log_id}": {"get"},
        "/api/v1/reviews/pending": {"get"},
    }
    for path, methods in expected.items():
        assert path in paths, path
        assert methods <= set(paths[path]), path
    for path in (
        "/api/v1/health",
        "/api/v1/capabilities",
        "/api/v1/sources",
        "/api/v1/knowledge-nodes",
        "/api/v1/questions",
    ):
        assert path in paths


def test_static_review_routes_are_not_shadowed(seeded_client: TestClient) -> None:
    """/reviews/audit-logs 与 /reviews/pending 是静态路由，不会被路径参数模式吞掉。"""
    assert seeded_client.get("/api/v1/reviews/audit-logs").status_code == 200
    assert seeded_client.get("/api/v1/reviews/pending").status_code == 200
    _assert_error(
        seeded_client.get("/api/v1/reviews/audit-logs/audit-logs"), 404, "AUDIT_LOG_NOT_FOUND"
    )
    _assert_error(
        seeded_client.get("/api/v1/reviews/audit-logs/pending"), 404, "AUDIT_LOG_NOT_FOUND"
    )


# ---------------------------------------------------------------------------
# L. 仓储层直调：校验顺序、数据库角色、事务回滚、IntegrityError 转译、最新提交人排序
# ---------------------------------------------------------------------------


def test_repo_apply_transition_argument_validation(tmp_path: Path) -> None:
    db_path = tmp_path / "repo-reviews.db"
    conn = _open_db(db_path)
    try:
        with pytest.raises(UnprocessableError) as unknown_type:
            apply_transition(conn, "foo", "x", actor_id=_ADMIN_1, action="submit")
        assert unknown_type.value.status_code == 422
        assert unknown_type.value.code == "INVALID_REVIEW_TARGET_TYPE"
        assert unknown_type.value.details == {"field": "target_type"}

        with pytest.raises(ValueError):
            apply_transition(conn, "source", "x", actor_id=_ADMIN_1, action="delete")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            apply_transition(
                conn, "source", "x", actor_id=_ADMIN_1, action="decide", decision="archived"
            )
        with pytest.raises(ValueError):
            apply_transition(conn, "source", "x", actor_id=_ADMIN_1, action="decide", decision=None)
        for actor in (None, "", "   ", "\t"):
            with pytest.raises(UnauthorizedError) as unauthenticated:
                apply_transition(conn, "source", "x", actor_id=actor, action="submit")
            assert unauthenticated.value.status_code == 401
            assert unauthenticated.value.code == "UNAUTHENTICATED"
            assert unauthenticated.value.details == {}
        with pytest.raises(UnauthorizedError) as unknown_actor:
            apply_transition(conn, "source", "x", actor_id="ghost", action="submit")
        assert unknown_actor.value.code == "UNKNOWN_ACTOR"
        assert unknown_actor.value.status_code == 401
        assert unknown_actor.value.details == {}
        assert conn.in_transaction is False
    finally:
        conn.close()


def test_repo_apply_transition_uses_database_role_not_declared_role(
    seeded_client: TestClient, tmp_path: Path
) -> None:
    """权限以事务内 users.role 为准：声明 actor_role=admin 的 member 仍被拒；反之放行。"""
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    target_id = source["id"]
    assert _transition(seeded_client, "source", target_id, "submit", _MEMBER_1).status_code == 200
    conn = connect(db_path)
    try:
        with pytest.raises(ForbiddenError) as denied:
            apply_transition(
                conn,
                "source",
                target_id,
                actor_id=_MEMBER_1,
                actor_role="admin",
                action="decide",
                decision="approved",
            )
        assert denied.value.status_code == 403
        assert denied.value.code == "FORBIDDEN"
        assert denied.value.details == {}
        assert conn.in_transaction is False
        result = apply_transition(
            conn,
            "source",
            target_id,
            actor_id=_ADMIN_2,
            actor_role="member",
            action="decide",
            decision="approved",
            comment="直调仓储",
        )
        assert result["status"] == "approved"
        assert result["version"] == 3
        audit_log = result["audit_log"]
        assert isinstance(audit_log, dict)
        assert audit_log["reviewed_by"] == _ADMIN_2
        assert audit_log["submitted_by"] == _MEMBER_1
        assert audit_log["comment"] == "直调仓储"
        assert audit_log["details"] == {"from": "pending_review", "to": "approved"}
        _assert_audit_schema(audit_log)
        assert conn.in_transaction is False
    finally:
        conn.close()


def test_repo_get_target_and_query_helpers(seeded_client: TestClient, tmp_path: Path) -> None:
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    target_id = source["id"]
    conn = connect(db_path)
    try:
        initial = get_target(conn, "source", target_id)
        assert initial is not None
        assert initial["status"] == "draft"
        # source 的审核版本号初值为 1（不读取 TEXT 版次字符串）
        assert initial["version"] == 1
        _parse_utc_iso(initial["updated_at"])
        assert get_target(conn, "source", "missing") is None
        with pytest.raises(UnprocessableError) as bad_type:
            get_target(conn, "foo", target_id)
        assert bad_type.value.code == "INVALID_REVIEW_TARGET_TYPE"
        assert latest_submitter(conn, "source", target_id) is None
        assert get_audit_log(conn, "al_missing") is None

        result = apply_transition(conn, "source", target_id, actor_id=_MEMBER_1, action="submit")
        audit_log = result["audit_log"]
        assert isinstance(audit_log, dict)
        assert get_audit_log(conn, audit_log["id"]) == audit_log
        assert latest_submitter(conn, "source", target_id) == _MEMBER_1
        after = get_target(conn, "source", target_id)
        assert after is not None
        assert after["status"] == "pending_review"
        assert after["version"] == 2
        assert after["updated_at"] == audit_log["created_at"]
        assert _audit_count(db_path) == 1

        with pytest.raises(ValueError):
            list_audit_logs(conn, limit=0)
        with pytest.raises(ValueError):
            list_pending(conn, limit=0)
        with pytest.raises(UnprocessableError) as bad_pending:
            list_pending(conn, "foo", limit=10)
        assert bad_pending.value.code == "INVALID_REVIEW_TARGET_TYPE"
        items, next_cursor, _total = list_pending(conn, "source", limit=10)
        assert len(items) == 1
        assert items[0]["target_id"] == target_id
        assert items[0]["version"] == 2
        assert next_cursor is None
        audit_items, audit_next, _total = list_audit_logs(conn, target_id=target_id, limit=10)
        assert len(audit_items) == 1
        assert audit_items[0]["id"] == audit_log["id"]
        assert audit_next is None
    finally:
        conn.close()


def test_repo_latest_submitter_orders_by_insertion_not_id(tmp_path: Path) -> None:
    """latest_submitter 按插入顺序（rowid DESC）取最后一条 submit_review，且忽略非提交动作。"""
    db_path = tmp_path / "repo-reviews.db"
    conn = _open_db(db_path)
    try:
        now = now_utc_iso()
        details = '{"from":"draft","to":"pending_review"}'
        insert_sql = (
            "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, "
            "reviewed_by, decision, comment, details, target_version, created_at) "
            "VALUES (?, 'source', ?, ?, ?, NULL, ?, NULL, ?, ?, ?)"
        )
        # 先插入 id 字典序较大的一条，再插入较小的一条：按 rowid DESC 应取后插入者。
        conn.execute(
            insert_sql,
            (
                "al_" + "f" * 32,
                "src_order",
                "submit_review",
                "u_first_inserted",
                "pending",
                details,
                2,
                now,
            ),
        )
        conn.execute(
            insert_sql,
            (
                "al_" + "0" * 32,
                "src_order",
                "submit_review",
                "u_second_inserted",
                "pending",
                details,
                3,
                now,
            ),
        )
        assert latest_submitter(conn, "source", "src_order") == "u_second_inserted"
        # 非 submit_review 行（withdraw）不影响“最近提交人”
        conn.execute(
            insert_sql,
            (
                "al_" + "9" * 32,
                "src_order",
                "withdraw",
                "u_withdrawer",
                "not_applicable",
                '{"from":"pending_review","to":"draft"}',
                4,
                now,
            ),
        )
        assert latest_submitter(conn, "source", "src_order") == "u_second_inserted"
        assert latest_submitter(conn, "source", "src_other") is None
    finally:
        conn.close()


def test_repo_translate_integrity_error_maps_to_stable_errors() -> None:
    """IntegrityError 兜底：CHECK/NOT NULL → 422 VALIDATION_ERROR；其余 → 500 INTERNAL_ERROR。"""
    check_error = reviews_repo._translate_integrity_error(
        sqlite3.IntegrityError("CHECK constraint failed: status")
    )
    assert isinstance(check_error, UnprocessableError)
    assert check_error.status_code == 422
    assert check_error.code == "VALIDATION_ERROR"
    assert check_error.message == "Validation error"
    assert "CHECK" not in check_error.message
    not_null_error = reviews_repo._translate_integrity_error(
        sqlite3.IntegrityError("NOT NULL constraint failed: audit_logs.created_at")
    )
    assert isinstance(not_null_error, UnprocessableError)
    assert not_null_error.status_code == 422
    other_error = reviews_repo._translate_integrity_error(
        sqlite3.IntegrityError("database disk image is malformed")
    )
    assert type(other_error) is AppError
    assert other_error.status_code == 500
    assert other_error.code == "INTERNAL_ERROR"
    assert other_error.message == "Internal server error"
    assert "malformed" not in other_error.message


def test_audit_insert_failure_rolls_back_target_update(
    seeded_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """审计插入失败（主键冲突）：整体回滚，状态/版本/审计不变；返回统一 500，不泄露 SQL。"""
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    target_id = source["id"]
    submitted = _transition(seeded_client, "source", target_id, "submit", _MEMBER_1)
    assert submitted.status_code == 200
    existing_audit_id = submitted.json()["audit_log"]["id"]
    before = _db_target_row(db_path, "sources", target_id)
    assert before["status"] == "pending_review"
    assert before["version"] == "人教版 2019 版"
    before_count = _audit_count(db_path)
    assert before_count == 1

    original_new_audit_id = reviews_repo.new_audit_id
    monkeypatch.setattr(reviews_repo, "new_audit_id", lambda: existing_audit_id)
    response = _transition(
        seeded_client, "source", target_id, "decide", _ADMIN_1, {"decision": "approved"}
    )
    error = _assert_error(response, 500, "INTERNAL_ERROR")
    assert error["details"] == {}
    assert error["message"] == "Internal server error"
    assert _db_target_row(db_path, "sources", target_id) == before
    assert _audit_count(db_path) == before_count
    assert seeded_client.get(f"/api/v1/sources/{target_id}").json()["status"] == "pending_review"
    # 恢复后可正常流转（version 3）
    monkeypatch.setattr(reviews_repo, "new_audit_id", original_new_audit_id)
    retried = _transition(
        seeded_client, "source", target_id, "decide", _ADMIN_1, {"decision": "approved"}
    )
    _assert_action_out(
        retried,
        target_type="source",
        target_id=target_id,
        status="approved",
        version=3,
        action="approve",
        decision="approved",
        submitted_by=_MEMBER_1,
        reviewed_by=_ADMIN_1,
        comment=None,
        from_status="pending_review",
        to_status="approved",
    )
    assert _audit_count(db_path) == before_count + 1


def test_audit_not_null_failure_rolls_back_with_422(
    seeded_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """写库时 NOT NULL 失败（模拟时间戳异常）：回滚并转译为 422 VALIDATION_ERROR，不 500。"""
    db_path = tmp_path / _DB_FILE
    source = make_source(seeded_client)
    target_id = source["id"]
    before = _db_target_row(db_path, "sources", target_id)
    before_count = _audit_count(db_path)
    original_now = reviews_repo.now_utc_iso
    monkeypatch.setattr(reviews_repo, "now_utc_iso", lambda: None)
    response = _transition(seeded_client, "source", target_id, "submit", _MEMBER_1)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert error["message"] == "Validation error"
    assert _db_target_row(db_path, "sources", target_id) == before
    assert _audit_count(db_path) == before_count
    assert seeded_client.get(f"/api/v1/sources/{target_id}").json()["status"] == "draft"
    monkeypatch.setattr(reviews_repo, "now_utc_iso", original_now)
    retried = _transition(seeded_client, "source", target_id, "submit", _MEMBER_1)
    assert retried.status_code == 200, retried.text
    assert retried.json()["version"] == 2
    assert _audit_count(db_path) == 1
