"""S3 AI 受控执行（``POST /api/v1/ai/chat``）与用量查询（``GET /api/v1/admin/ai/usage``）测试。

全部数据库在 ``tmp_path``；外部 HTTP 用 127.0.0.1 临时端口上的本地 mock 服务器（线程内
``http.server.ThreadingHTTPServer``），绝不访问外网。测试用密钥均为明显的假值
（``sk-test-...``），不是真实凭据；测试断言密钥不出现在任何响应/用量/审计/日志/异常消息中。
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.s3_ai.crypto import MASTER_KEY_ENV
from tests.s3_ai_support import (
    assert_error,
    audit_rows,
    query_all,
    query_scalar,
    seed_user,
    table_dump_contains,
)

BASE = "/api/v1"
FAKE_KEY = "sk-test-chat-0000000000000000000000000000000000"
FAKE_INLINE_KEY = "sk-test-inline-111111111111111111111111111111"
FAKE_MASTER_KEY = "q1-test-master-key-0123456789abcdef0123456789abcdef"
KEY_ENV = "Q1_AI_TEST_CHAT_KEY"
SECRET_PROMPT = "SECRET-PROMPT-TEXT-不应写入用量或审计"
SECRET_REPLY = "mock-reply-内容"
SECRET_UPSTREAM_BODY = "upstream-secret-body-不应回显"
USAGE_ID_RE = re.compile(r"^ul_[0-9a-f]{32}$")
_USAGE_FIELDS = {
    "id",
    "account_id",
    "task",
    "provider_id",
    "model",
    "prompt_version",
    "baseline_version",
    "tokens_in",
    "tokens_out",
    "latency_ms",
    "status",
    "error_code",
    "created_at",
}


# ---------------------------------------------------------------------------
# 本地 mock OpenAI 兼容服务器
# ---------------------------------------------------------------------------


@dataclass
class MockState:
    """mock 服务器状态：收到的请求与待返回的响应队列。"""

    requests: list[dict[str, Any]] = field(default_factory=list)
    responses: list[dict[str, Any]] = field(default_factory=list)


def _completion(
    content: str = SECRET_REPLY,
    *,
    prompt_tokens: int = 10,
    completion_tokens: int = 4,
) -> dict[str, Any]:
    """构造一个 OpenAI 兼容 chat completion 响应体。"""
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "model": "mock-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


class _MockHandler(BaseHTTPRequestHandler):
    """记录请求并按队列返回响应的本地 mock。"""

    server_version = "Q1Mock/1.0"

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定命名
        state: MockState = self.server.state  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            parsed = None
        state.requests.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "content_type": self.headers.get("Content-Type"),
                "body": parsed,
            }
        )
        spec = state.responses.pop(0) if state.responses else {"status": 200, "body": _completion()}
        delay = float(spec.get("delay", 0))
        if delay > 0:
            time.sleep(delay)
        body = spec.get("raw")
        if body is None:
            body = json.dumps(spec.get("body", {}), ensure_ascii=False).encode("utf-8")
        self.send_response(int(spec.get("status", 200)))
        self.send_header("Content-Type", spec.get("content_type", "application/json"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - 不打日志
        return


@pytest.fixture()
def mock_server() -> Iterator[SimpleNamespace]:
    """127.0.0.1 临时端口上的本地 mock（每用例独立、线程内、不联网外部）。"""
    state = MockState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    server.daemon_threads = True
    server.state = state  # type: ignore[attr-defined]
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    port = int(server.server_address[1])
    try:
        yield SimpleNamespace(
            state=state,
            host="127.0.0.1",
            port=port,
            base_url=f"http://127.0.0.1:{port}/v1",
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


# ---------------------------------------------------------------------------
# 夹具与辅助
# ---------------------------------------------------------------------------


@pytest.fixture()
def env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[SimpleNamespace]:
    """指向 tmp_path 独立库与资产目录的 TestClient（不碰仓库 server/data）。"""
    db_path = tmp_path / "s3-ai-chat.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.delenv(MASTER_KEY_ENV, raising=False)
    monkeypatch.delenv(KEY_ENV, raising=False)
    from app.main import create_app

    with TestClient(create_app()) as client:
        yield SimpleNamespace(client=client, db_path=db_path, tmp_path=tmp_path)


@pytest.fixture()
def admin(env: SimpleNamespace) -> dict[str, str]:
    return seed_user(env.db_path, "usr_admin", role="admin")


@pytest.fixture()
def member(env: SimpleNamespace) -> dict[str, str]:
    return seed_user(env.db_path, "usr_member", role="member")


def _provider_payload(base_url: str, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": "mock-openai-compatible",
        "base_url": base_url,
        "default_model": "mock-model",
        "models": ["mock-model"],
        "timeout_s": 5,
        "max_retries": 0,
        "concurrency": 2,
        "stream": False,
        "egress_allowlist": ["127.0.0.1"],
        "api_key_env": KEY_ENV,
    }
    payload.update(overrides)
    return payload


def _create_provider(env: SimpleNamespace, admin: dict[str, str], payload: dict[str, Any]) -> str:
    response = env.client.post(f"{BASE}/admin/ai/providers", json=payload, headers=admin)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _put_route(
    env: SimpleNamespace,
    admin: dict[str, str],
    provider_id: str,
    *,
    task: str = "assistant_chat",
    model: str = "mock-model",
    params: dict[str, Any] | None = None,
    enabled: bool = True,
) -> None:
    route: dict[str, Any] = {
        "task": task,
        "provider_id": provider_id,
        "model": model,
        "enabled": enabled,
    }
    if params is not None:
        route["params"] = params
    response = env.client.put(f"{BASE}/admin/ai/routes", json={"routes": [route]}, headers=admin)
    assert response.status_code == 200, response.text


def _chat_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "task": "assistant_chat",
        "messages": [
            {"role": "system", "content": "你是测试助手。"},
            {"role": "user", "content": SECRET_PROMPT},
        ],
    }
    body.update(overrides)
    return body


def _usage_rows(env: SimpleNamespace) -> list[dict[str, Any]]:
    return query_all(env.db_path, "SELECT * FROM ai_usage_logs ORDER BY created_at, id")


def _chat_audits(env: SimpleNamespace) -> list[dict[str, Any]]:
    return [row for row in audit_rows(env.db_path) if row["action"] == "chat_completion_failed"]


def _configure(
    env: SimpleNamespace,
    admin: dict[str, str],
    mock: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
    *,
    provider_overrides: dict[str, Any] | None = None,
    route_params: dict[str, Any] | None = None,
    set_key: bool = True,
) -> str:
    """设环境变量密钥 → 建 provider → 设 assistant_chat 路由，返回 provider_id。"""
    if set_key:
        monkeypatch.setenv(KEY_ENV, FAKE_KEY)
    payload = _provider_payload(mock.base_url, **(provider_overrides or {}))
    provider_id = _create_provider(env, admin, payload)
    _put_route(env, admin, provider_id, params=route_params)
    return provider_id


# ---------------------------------------------------------------------------
# 认证 / 请求体校验
# ---------------------------------------------------------------------------


def test_chat_requires_auth_and_validates_request_body(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
) -> None:
    """未认证/伪造凭证 → 401；请求体非法 → 422；均不发起任何网络请求。"""
    body = _chat_body()
    assert_error(env.client.post(f"{BASE}/ai/chat", json=body), 401, "UNAUTHENTICATED")
    assert_error(
        env.client.post(
            f"{BASE}/ai/chat", json=body, headers={"Authorization": "Bearer forged-token"}
        ),
        401,
        "UNAUTHENTICATED",
    )
    # 请求体非法（已认证）：无路由也先报 422（校验在路由解析之前）。
    bad_bodies: list[dict[str, Any]] = [
        {},
        {"messages": []},
        {"messages": [{"role": "user", "content": SECRET_PROMPT}], "task": "bogus_task"},
        {"messages": [{"role": "tool", "content": "x"}]},
        {"messages": [{"role": "user", "content": ""}]},
        {"messages": [{"role": "user", "content": "x"}], "provider_id": "aip_x"},
        {"messages": [{"role": "user", "content": "x"}], "temperature": 3},
        {"messages": [{"role": "user", "content": "x"}], "max_tokens": 0},
        {"messages": [{"role": "user", "content": "x"}] * 51},
        {"messages": [{"role": "user", "content": "x" * 32001}]},
    ]
    for bad in bad_bodies:
        response = env.client.post(f"{BASE}/ai/chat", json=bad, headers=member)
        assert_error(response, 422, "VALIDATION_ERROR")
        assert SECRET_PROMPT not in response.text
    assert mock_server.state.requests == []
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM ai_usage_logs") == 0
    assert _chat_audits(env) == []


# ---------------------------------------------------------------------------
# 配置缺失/停用的可读错误（409）与拒绝出网
# ---------------------------------------------------------------------------


def test_chat_configuration_errors_are_readable_and_audited(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """无路由 / 路由停用 / provider 停用 / 密钥缺失 / 出网白名单拒绝 → 409，不发起网络请求。"""
    # 1) 全新实例：无路由。
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    error = assert_error(response, 409, "AI_ROUTE_NOT_CONFIGURED")
    assert error["details"] == {"task": "assistant_chat"}
    assert mock_server.state.requests == []

    # 2) 有 provider 但无路由：仍 409；provider 存在但未被任何路由引用。
    monkeypatch.setenv(KEY_ENV, FAKE_KEY)
    provider_id = _create_provider(env, admin, _provider_payload(mock_server.base_url))
    assert_error(
        env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member),
        409,
        "AI_ROUTE_NOT_CONFIGURED",
    )

    # 3) 路由停用 → 409 AI_ROUTE_NOT_CONFIGURED。
    _put_route(env, admin, provider_id, enabled=False)
    assert_error(
        env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member),
        409,
        "AI_ROUTE_NOT_CONFIGURED",
    )
    _put_route(env, admin, provider_id, enabled=True)

    # 4) provider 停用 → 409 AI_PROVIDER_DISABLED。
    disabled = env.client.put(
        f"{BASE}/admin/ai/providers/{provider_id}", json={"enabled": False}, headers=admin
    )
    assert disabled.status_code == 200, disabled.text
    assert_error(
        env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member),
        409,
        "AI_PROVIDER_DISABLED",
    )
    enabled = env.client.put(
        f"{BASE}/admin/ai/providers/{provider_id}", json={"enabled": True}, headers=admin
    )
    assert enabled.status_code == 200, enabled.text

    # 5) 环境变量缺失 → 409 AI_KEY_MISSING（不发起请求，也不回显变量名以外的信息）。
    monkeypatch.delenv(KEY_ENV, raising=False)
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    assert_error(response, 409, "AI_KEY_MISSING")
    assert KEY_ENV not in response.text

    # 6) 出网白名单不匹配 → 409 AI_EGRESS_BLOCKED（即使密钥已设置）。
    monkeypatch.setenv(KEY_ENV, FAKE_KEY)
    blocked = env.client.put(
        f"{BASE}/admin/ai/providers/{provider_id}",
        json={"egress_allowlist": ["api.example.invalid", "*.example.invalid"]},
        headers=admin,
    )
    assert blocked.status_code == 200, blocked.text
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    error = assert_error(response, 409, "AI_EGRESS_BLOCKED")
    assert "127.0.0.1" not in response.text
    assert mock_server.state.requests == []

    # 每次失败都写一条用量（error）与一条脱敏审计；不含密钥/原文。
    usages = _usage_rows(env)
    assert [row["error_code"] for row in usages] == [
        "AI_ROUTE_NOT_CONFIGURED",
        "AI_ROUTE_NOT_CONFIGURED",
        "AI_ROUTE_NOT_CONFIGURED",
        "AI_PROVIDER_DISABLED",
        "AI_KEY_MISSING",
        "AI_EGRESS_BLOCKED",
    ]
    assert all(row["status"] == "error" and row["account_id"] == "usr_member" for row in usages)
    assert all(row["tokens_in"] == 0 and row["tokens_out"] == 0 for row in usages)
    assert usages[0]["provider_id"] is None and usages[0]["model"] is None
    assert usages[3]["provider_id"] == provider_id
    audits = _chat_audits(env)
    assert [json.loads(row["details"])["error_code"] for row in audits] == [
        "AI_ROUTE_NOT_CONFIGURED",
        "AI_ROUTE_NOT_CONFIGURED",
        "AI_ROUTE_NOT_CONFIGURED",
        "AI_PROVIDER_DISABLED",
        "AI_KEY_MISSING",
        "AI_EGRESS_BLOCKED",
    ]
    assert all(row["target_type"] == "ai_provider_config" for row in audits)
    assert all(row["submitted_by"] == "usr_member" for row in audits)
    assert all(row["decision"] == "not_applicable" for row in audits)
    for row in audits:
        assert FAKE_KEY not in str(row)
        assert SECRET_PROMPT not in str(row)
    assert not table_dump_contains(env.db_path, "ai_usage_logs", FAKE_KEY)
    assert not table_dump_contains(env.db_path, "audit_logs", FAKE_KEY)
    assert not table_dump_contains(env.db_path, "ai_usage_logs", SECRET_PROMPT)
    assert not table_dump_contains(env.db_path, "audit_logs", SECRET_PROMPT)


# ---------------------------------------------------------------------------
# 成功调用：请求构造、响应解析、用量落库、密钥不泄露
# ---------------------------------------------------------------------------


def test_chat_success_with_env_key_records_usage_and_never_leaks_secret(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """环境变量引用密钥：正确 Authorization、请求体参数、响应解析、用量落库、全程不泄密。"""
    caplog.set_level(logging.DEBUG)
    provider_id = _configure(
        env,
        admin,
        mock_server,
        monkeypatch,
        route_params={"temperature": 0.3, "top_p": 0.9, "max_tokens": 128, "timeout_s": 5},
    )
    body = _chat_body(temperature=0.1, max_tokens=64)
    response = env.client.post(f"{BASE}/ai/chat", json=body, headers=member)
    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {
        "task",
        "provider_id",
        "model",
        "content",
        "finish_reason",
        "usage",
        "usage_log_id",
        "latency_ms",
    }
    assert data["task"] == "assistant_chat"
    assert data["provider_id"] == provider_id
    assert data["model"] == "mock-model"
    assert data["content"] == SECRET_REPLY
    assert data["finish_reason"] == "stop"
    assert data["usage"] == {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
    assert USAGE_ID_RE.fullmatch(data["usage_log_id"])
    assert isinstance(data["latency_ms"], int) and data["latency_ms"] >= 0

    # mock 收到一次正确请求：路径、Authorization、JSON 体（请求级参数覆盖路由参数）。
    assert len(mock_server.state.requests) == 1
    received = mock_server.state.requests[0]
    assert received["path"] == "/v1/chat/completions"
    assert received["authorization"] == f"Bearer {FAKE_KEY}"
    assert str(received["content_type"]).startswith("application/json")
    sent = received["body"]
    assert sent["model"] == "mock-model"
    assert sent["stream"] is False
    assert sent["messages"] == body["messages"]
    assert sent["temperature"] == 0.1
    assert sent["top_p"] == 0.9
    assert sent["max_tokens"] == 64

    # 用量落库（一次调用一行；含账号、provider、模型、tokens、状态）。
    usages = _usage_rows(env)
    assert len(usages) == 1
    usage = usages[0]
    assert usage["id"] == data["usage_log_id"]
    assert usage["account_id"] == "usr_member"
    assert usage["task"] == "assistant_chat"
    assert usage["provider_id"] == provider_id
    assert usage["model"] == "mock-model"
    assert usage["prompt_version"] is None and usage["baseline_version"] is None
    assert usage["tokens_in"] == 10 and usage["tokens_out"] == 4
    assert usage["latency_ms"] >= 0
    assert usage["status"] == "ok" and usage["error_code"] is None
    assert "T" in usage["created_at"]
    # 成功调用不写失败审计。
    assert _chat_audits(env) == []

    # 第二次：不带请求级参数 → 路由 params 生效（temperature 0.3 / max_tokens 128）。
    response = env.client.post(
        f"{BASE}/ai/chat",
        json={"messages": [{"role": "user", "content": SECRET_PROMPT}]},
        headers=member,
    )
    assert response.status_code == 200, response.text
    assert response.json()["task"] == "assistant_chat"
    assert len(mock_server.state.requests) == 2
    second = mock_server.state.requests[1]["body"]
    assert second["temperature"] == 0.3
    assert second["max_tokens"] == 128
    assert second["top_p"] == 0.9
    usages = _usage_rows(env)
    assert len(usages) == 2
    assert all(row["status"] == "ok" for row in usages)

    # 密钥/提示原文/回复原文：不进响应、不进库、不进日志。
    assert FAKE_KEY not in response.text
    assert SECRET_PROMPT not in response.text
    for table in ("ai_providers", "ai_usage_logs", "audit_logs"):
        assert not table_dump_contains(env.db_path, table, FAKE_KEY), table
    assert not table_dump_contains(env.db_path, "ai_usage_logs", SECRET_PROMPT)
    assert not table_dump_contains(env.db_path, "audit_logs", SECRET_PROMPT)
    assert not table_dump_contains(env.db_path, "ai_usage_logs", SECRET_REPLY)
    messages = [record.getMessage() for record in caplog.records]
    assert all(FAKE_KEY not in message for message in messages)
    assert all(SECRET_PROMPT not in message for message in messages)


def test_chat_with_encrypted_inline_key(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """内联密钥经主密钥加密存储；执行时只在内存解密并放入 Authorization，绝不回显。"""
    monkeypatch.setenv(MASTER_KEY_ENV, FAKE_MASTER_KEY)
    payload = _provider_payload(mock_server.base_url)
    payload.pop("api_key_env")
    payload["api_key"] = FAKE_INLINE_KEY
    provider_id = _create_provider(env, admin, payload)
    stored = query_all(
        env.db_path,
        "SELECT api_key_ref, api_key_masked FROM ai_providers WHERE id = ?",
        (provider_id,),
    )[0]
    assert str(stored["api_key_ref"]).startswith("enc:v1:")
    assert FAKE_INLINE_KEY not in str(stored["api_key_ref"])
    _put_route(env, admin, provider_id)

    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    assert response.status_code == 200, response.text
    assert response.json()["content"] == SECRET_REPLY
    assert mock_server.state.requests[0]["authorization"] == f"Bearer {FAKE_INLINE_KEY}"
    assert FAKE_INLINE_KEY not in response.text
    for table in ("ai_providers", "ai_usage_logs", "audit_logs"):
        assert not table_dump_contains(env.db_path, table, FAKE_INLINE_KEY), table
    assert _usage_rows(env)[0]["status"] == "ok"


def test_chat_routes_by_task_and_separates_providers(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """任务路由决定 provider/model/端点：grading 走另一 provider，未配置任务 → 409。"""
    monkeypatch.setenv(KEY_ENV, FAKE_KEY)
    port = mock_server.port
    provider_a = _create_provider(
        env, admin, _provider_payload(f"http://127.0.0.1:{port}/a/v1", name="provider-a")
    )
    provider_b = _create_provider(
        env,
        admin,
        _provider_payload(f"http://127.0.0.1:{port}/b/v1", name="provider-b", models=["model-b"]),
    )
    routes = {
        "routes": [
            {
                "task": "assistant_chat",
                "provider_id": provider_a,
                "model": "model-a",
                "enabled": True,
            },
            {"task": "grading", "provider_id": provider_b, "model": "model-b", "enabled": True},
        ]
    }
    response = env.client.put(f"{BASE}/admin/ai/routes", json=routes, headers=admin)
    assert response.status_code == 200, response.text

    grading = env.client.post(
        f"{BASE}/ai/chat",
        json={"task": "grading", "messages": [{"role": "user", "content": SECRET_PROMPT}]},
        headers=member,
    )
    assert grading.status_code == 200, grading.text
    assert grading.json()["provider_id"] == provider_b
    assert grading.json()["model"] == "model-b"
    assert mock_server.state.requests[0]["path"] == "/b/v1/chat/completions"
    assert mock_server.state.requests[0]["body"]["model"] == "model-b"
    usage = _usage_rows(env)[0]
    assert usage["task"] == "grading" and usage["provider_id"] == provider_b

    # 未配置路由的对话类任务 → 409（不静默回落到其他 provider）。
    missing = env.client.post(
        f"{BASE}/ai/chat",
        json={"task": "explain_text", "messages": [{"role": "user", "content": "x"}]},
        headers=member,
    )
    assert_error(missing, 409, "AI_ROUTE_NOT_CONFIGURED")
    assert len(mock_server.state.requests) == 1

    # provider 停用后其路由任务 → 409 AI_PROVIDER_DISABLED。
    assert (
        env.client.put(
            f"{BASE}/admin/ai/providers/{provider_b}", json={"enabled": False}, headers=admin
        ).status_code
        == 200
    )
    disabled = env.client.post(
        f"{BASE}/ai/chat",
        json={"task": "grading", "messages": [{"role": "user", "content": "x"}]},
        headers=member,
    )
    assert_error(disabled, 409, "AI_PROVIDER_DISABLED")


# ---------------------------------------------------------------------------
# 上游错误映射、重试、审计
# ---------------------------------------------------------------------------


def test_chat_upstream_errors_are_mapped_and_audited_without_leaking(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP 500/400 → 502；坏 JSON/缺 choices → 502；超时 → 504；统一错误体 + 用量 + 审计。"""
    _configure(env, admin, mock_server, monkeypatch)
    mock_server.state.responses.extend(
        [
            {"status": 500, "body": {"error": SECRET_UPSTREAM_BODY}},
            {"status": 400, "body": {"error": SECRET_UPSTREAM_BODY}},
            {"status": 200, "raw": b"not-json-" + SECRET_UPSTREAM_BODY.encode("utf-8")},
            {"status": 200, "body": {"choices": []}},
            {"status": 200, "body": {"choices": [{"message": {"content": 123}}]}},
        ]
    )
    expected: list[tuple[int, str, dict[str, Any]]] = [
        (502, "AI_PROVIDER_HTTP_ERROR", {"status": 500}),
        (502, "AI_PROVIDER_HTTP_ERROR", {"status": 400}),
        (502, "AI_PROVIDER_BAD_RESPONSE", {}),
        (502, "AI_PROVIDER_BAD_RESPONSE", {}),
        (502, "AI_PROVIDER_BAD_RESPONSE", {}),
    ]
    for index, (status, code, details) in enumerate(expected):
        response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
        error = assert_error(response, status, code)
        assert error["details"] == details
        assert FAKE_KEY not in response.text
        assert SECRET_UPSTREAM_BODY not in response.text
        assert SECRET_PROMPT not in response.text
        usages = _usage_rows(env)
        assert len(usages) == index + 1
        assert usages[-1]["status"] == "error" and usages[-1]["error_code"] == code
        assert usages[-1]["tokens_in"] == 0 and usages[-1]["tokens_out"] == 0
        if code == "AI_PROVIDER_HTTP_ERROR":
            assert usages[-1]["provider_id"] is not None
    # 非 2xx 响应体永不进入响应/审计/用量。
    for table in ("ai_usage_logs", "audit_logs"):
        assert not table_dump_contains(env.db_path, table, SECRET_UPSTREAM_BODY), table

    audits = _chat_audits(env)
    assert len(audits) == 5
    details = [json.loads(row["details"]) for row in audits]
    assert [item["error_code"] for item in details] == [code for _s, code, _d in expected]
    assert details[0]["http_status"] == 502
    assert details[0]["task"] == "assistant_chat" and details[0]["model"] == "mock-model"
    assert all(FAKE_KEY not in str(row) and SECRET_UPSTREAM_BODY not in str(row) for row in audits)
    assert len(mock_server.state.requests) == 5

    # 超时：provider timeout_s=1，mock 延迟 1.5s → 504 AI_PROVIDER_TIMEOUT。
    timeout_provider = _create_provider(
        env,
        admin,
        _provider_payload(
            mock_server.base_url, name="timeout-provider", timeout_s=1, max_retries=0
        ),
    )
    _put_route(env, admin, timeout_provider, params={"timeout_s": 1})
    mock_server.state.responses.append({"status": 200, "body": _completion(), "delay": 1.5})
    started = time.monotonic()
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    elapsed = time.monotonic() - started
    assert_error(response, 504, "AI_PROVIDER_TIMEOUT")
    assert elapsed < 4.0
    usages = _usage_rows(env)
    assert usages[-1]["status"] == "error" and usages[-1]["error_code"] == "AI_PROVIDER_TIMEOUT"
    timed_out = _chat_audits(env)[-1]
    timed_out_details = json.loads(timed_out["details"])
    assert timed_out_details["error_code"] == "AI_PROVIDER_TIMEOUT"
    assert timed_out_details["http_status"] == 504
    assert FAKE_KEY not in response.text


def test_chat_retries_transient_errors_but_not_client_errors(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """5xx/429 有限重试（max_retries=2 → 最多 3 次尝试）；成功后只记一行用量；4xx 不重试。"""
    _configure(env, admin, mock_server, monkeypatch, provider_overrides={"max_retries": 2})
    mock_server.state.responses.extend(
        [
            {"status": 503, "body": {"error": "unavailable"}},
            {"status": 429, "body": {"error": "rate limited"}},
            {"status": 200, "body": _completion(content="重试后成功")},
        ]
    )
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    assert response.status_code == 200, response.text
    assert response.json()["content"] == "重试后成功"
    assert len(mock_server.state.requests) == 3
    usages = _usage_rows(env)
    assert len(usages) == 1 and usages[0]["status"] == "ok"
    assert _chat_audits(env) == []

    # 全部尝试都 500：3 次后返回 502，只记一行 error 用量 + 一条审计。
    mock_server.state.responses.extend(
        [{"status": 500, "body": {}}, {"status": 500, "body": {}}, {"status": 500, "body": {}}]
    )
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    error = assert_error(response, 502, "AI_PROVIDER_HTTP_ERROR")
    assert error["details"] == {"status": 500}
    assert len(mock_server.state.requests) == 6
    usages = _usage_rows(env)
    assert len(usages) == 2 and usages[-1]["status"] == "error"
    assert len(_chat_audits(env)) == 1

    # 400 客户端错误不重试（一次请求、立即 502）。
    mock_server.state.responses.append({"status": 400, "body": {"error": "bad"}})
    response = env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member)
    assert_error(response, 502, "AI_PROVIDER_HTTP_ERROR")
    assert len(mock_server.state.requests) == 7
    assert len(_usage_rows(env)) == 3


# ---------------------------------------------------------------------------
# 用量查询（仅管理员）
# ---------------------------------------------------------------------------


def test_usage_endpoint_admin_only_filters_pagination_total_and_summary(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """管理员查询用量：只 admin；total/summary 用 COUNT/SUM（与分页无关）；脱敏。"""
    usage_url = f"{BASE}/admin/ai/usage"
    assert_error(env.client.get(usage_url), 401, "UNAUTHENTICATED")
    assert_error(env.client.get(usage_url, headers=member), 403, "FORBIDDEN")

    # 无路由 → 1 条 error。
    assert_error(
        env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member),
        409,
        "AI_ROUTE_NOT_CONFIGURED",
    )
    provider_id = _configure(env, admin, mock_server, monkeypatch)
    # 两次成功（10/4、20/8 tokens）。
    mock_server.state.responses.extend(
        [
            {"status": 200, "body": _completion(prompt_tokens=10, completion_tokens=4)},
            {"status": 200, "body": _completion(prompt_tokens=20, completion_tokens=8)},
        ]
    )
    for _ in range(2):
        assert (
            env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member).status_code == 200
        )
    # 一次上游 500 → 1 条 error。
    mock_server.state.responses.append({"status": 500, "body": {"error": SECRET_UPSTREAM_BODY}})
    assert_error(
        env.client.post(f"{BASE}/ai/chat", json=_chat_body(), headers=member),
        502,
        "AI_PROVIDER_HTTP_ERROR",
    )

    all_rows = env.client.get(usage_url, headers=admin)
    assert all_rows.status_code == 200, all_rows.text
    body = all_rows.json()
    assert set(body) == {"items", "next_cursor", "total", "summary"}
    assert body["total"] == 4 and body["next_cursor"] is None
    assert body["summary"] == {
        "requests": 4,
        "ok": 2,
        "error": 2,
        "degraded": 0,
        "tokens_in": 30,
        "tokens_out": 12,
    }
    assert len(body["items"]) == 4
    for item in body["items"]:
        assert set(item) == _USAGE_FIELDS
        assert item["account_id"] == "usr_member"
        assert item["task"] == "assistant_chat"
        assert item["latency_ms"] >= 0
        assert item["status"] in ("ok", "error", "degraded")
    assert FAKE_KEY not in all_rows.text
    assert SECRET_PROMPT not in all_rows.text
    assert SECRET_REPLY not in all_rows.text
    assert SECRET_UPSTREAM_BODY not in all_rows.text

    # 分页：limit=1 → 页内 1 条，但 total/summary 仍是全量；逐页取完不重不漏。
    seen: list[str] = []
    cursor: str | None = None
    for _ in range(5):
        params: dict[str, Any] = {"limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        page = env.client.get(usage_url, headers=admin, params=params).json()
        assert page["total"] == 4
        assert page["summary"]["requests"] == 4
        assert len(page["items"]) == 1
        seen.append(page["items"][0]["id"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 4 and len(set(seen)) == 4
    assert seen == [item["id"] for item in body["items"]]

    # 过滤：status=error（2 条，tokens 全 0）；status=ok + limit=1；task / provider_id。
    errors = env.client.get(usage_url, headers=admin, params={"status": "error"}).json()
    assert errors["total"] == 2 and len(errors["items"]) == 2
    assert errors["summary"] == {
        "requests": 2,
        "ok": 0,
        "error": 2,
        "degraded": 0,
        "tokens_in": 0,
        "tokens_out": 0,
    }
    ok_page = env.client.get(usage_url, headers=admin, params={"status": "ok", "limit": 1}).json()
    assert ok_page["total"] == 2 and len(ok_page["items"]) == 1
    assert ok_page["summary"]["tokens_in"] == 30 and ok_page["summary"]["ok"] == 2
    by_task = env.client.get(usage_url, headers=admin, params={"task": "grading"}).json()
    assert by_task["total"] == 0 and by_task["items"] == [] and by_task["next_cursor"] is None
    assert by_task["summary"]["requests"] == 0 and by_task["summary"]["tokens_in"] == 0
    by_provider = env.client.get(
        usage_url, headers=admin, params={"provider_id": provider_id}
    ).json()
    assert by_provider["total"] == 3
    by_other = env.client.get(usage_url, headers=admin, params={"provider_id": "aip_other"}).json()
    assert by_other["total"] == 0

    # 非法参数 → 422。
    for bad_params in (
        {"task": "bogus"},
        {"status": "bogus"},
        {"limit": 0},
        {"limit": 201},
    ):
        assert_error(
            env.client.get(usage_url, headers=admin, params=bad_params), 422, "VALIDATION_ERROR"
        )


def test_member_cannot_change_ai_config_or_use_admin_ai_endpoints(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    mock_server: SimpleNamespace,
) -> None:
    """非管理员不能改 AI 配置，也不能读/写任何 admin AI 接口（含用量查询）。"""
    payload = _provider_payload(mock_server.base_url)
    calls: list[tuple[str, str, dict[str, Any]]] = [
        ("get", "/admin/ai/providers", {}),
        ("post", "/admin/ai/providers", {"json": payload}),
        ("get", "/admin/ai/providers/aip_missing", {}),
        ("put", "/admin/ai/providers/aip_missing", {"json": {"name": "x"}}),
        ("delete", "/admin/ai/providers/aip_missing", {}),
        ("post", "/admin/ai/providers/aip_missing/test", {}),
        ("get", "/admin/ai/routes", {}),
        ("put", "/admin/ai/routes", {"json": {"routes": []}}),
        ("get", "/admin/ai/usage", {}),
        ("get", "/admin/ai/prompts", {}),
        ("get", "/admin/ai/memory/settings", {}),
        ("put", "/admin/ai/memory/settings", {"json": {"top_k": 3}}),
        ("get", "/admin/ai/memory/stats", {}),
        ("get", "/admin/ai/baseline", {}),
        ("put", "/admin/ai/baseline", {"json": {"overrides": {}}}),
        ("post", "/admin/ai/baseline/load", {}),
    ]
    for method, path, kwargs in calls:
        response = getattr(env.client, method)(f"{BASE}{path}", headers=member, **kwargs)
        assert_error(response, 403, "FORBIDDEN")
        unauthenticated = getattr(env.client, method)(f"{BASE}{path}", **kwargs)
        assert_error(unauthenticated, 401, "UNAUTHENTICATED")
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM ai_providers") == 0
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM ai_model_routes") == 0
    assert mock_server.state.requests == []
