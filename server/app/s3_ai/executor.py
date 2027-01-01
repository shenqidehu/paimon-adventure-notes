"""服务端 AI 受控执行（OpenAI 兼容 ``chat/completions``，非流式）与用量记录。

设计边界
--------
- **只用管理员已配置的 provider**：按 ``ai_model_routes`` 中该任务的路由选择 provider 与
  模型；不预置任何 provider、密钥或默认云端地址，也不静默切换供应商（无路由 → 409
  ``AI_ROUTE_NOT_CONFIGURED``；provider 停用 → 409 ``AI_PROVIDER_DISABLED``）。
- **受控出网**：provider 的 ``egress_allowlist`` 非空时，只有主机匹配白名单才发起请求
  （精确主机名或 ``*.domain`` 子域通配，不匹配 → 409 ``AI_EGRESS_BLOCKED``）；不跟随
  HTTP 重定向（避免 ``Authorization`` 被带到其他主机）；超时取路由参数 ``timeout_s``，
  缺省用 provider 的 ``timeout_s``；只对超时/连接错误/HTTP 429/5xx 做有限重试（最多 2 次，
  即使 ``max_retries`` 配置更大）。
- **密钥只在内存中**：``env:NAME`` 或 ``enc:v1:...`` 引用经 :func:`resolve_api_key`
  解析后只放进 ``Authorization`` 请求头，绝不写入响应、用量表、审计、异常消息或日志。
- **不记录原文**：用量表只写任务、provider/model、token 计数、延迟与状态；错误审计只写
  任务、模型、错误码、延迟、HTTP 状态与用量记录 ID，不含消息内容、上游响应体或请求头。
- 错误统一映射（:class:`AiExecutionError`，由 ``app.main`` 转为统一错误体）：路由未配置
  409 ``AI_ROUTE_NOT_CONFIGURED``；provider 停用 409 ``AI_PROVIDER_DISABLED``；密钥缺失
  409 ``AI_KEY_MISSING``；出网白名单拒绝 409 ``AI_EGRESS_BLOCKED``；超时 504
  ``AI_PROVIDER_TIMEOUT``；不可达 503 ``AI_PROVIDER_UNREACHABLE``；上游非 2xx 502
  ``AI_PROVIDER_HTTP_ERROR``（``details={"status": 上游状态码}``）；响应非法 502
  ``AI_PROVIDER_BAD_RESPONSE``。
- 每次执行尝试（成功或失败）都写一条 ``ai_usage_logs``；失败时在同一事务写一条
  ``audit_logs``（``target_type="ai_provider_config"``、``action="chat_completion_failed"``，
  复用既有审计目标类型，不新增枚举）。
"""

from __future__ import annotations

import http.client
import json
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from app import __version__
from app.db.transaction import transaction
from app.errors import AppError
from app.repositories.knowledge import now_utc_iso
from app.s3_ai.crypto import resolve_api_key

#: 上游响应体读取上限（字节）；超过视为非法响应（不把超大响应读进内存）。
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024
#: 单次调用最多重试次数（与 provider.max_retries 取小）。
_MAX_RETRY_ATTEMPTS = 2
#: 重试前的短暂退避基数（秒）。
_RETRY_BACKOFF_S = 0.05

_ROUTE_COLUMNS = "task, provider_id, model, params, enabled"
_PROVIDER_COLUMNS = (
    "id, base_url, api_key_ref, default_model, timeout_s, max_retries, enabled, proxy, "
    "egress_allowlist"
)
_USAGE_COLUMNS = (
    "id, account_id, task, provider_id, model, prompt_version, baseline_version, "
    "tokens_in, tokens_out, latency_ms, status, error_code, created_at"
)

#: 用量状态枚举（与 ``ai_usage_logs.status`` CHECK 一致）。
USAGE_STATUSES: tuple[str, ...] = ("ok", "error", "degraded")


class AiExecutionError(AppError):
    """受控执行入口的错误：显式 HTTP 状态码 + 安全短句 + 结构化 ``details``。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(code, message, details)
        self.status_code = status_code


class _Failure(Exception):
    """内部失败信号：携带对外错误码/状态/短句与详情（不含任何敏感内容）。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details: dict[str, object] = dict(details) if details is not None else {}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """拒绝跟随 HTTP 重定向：3xx 按 HTTP 错误处理（不把认证头带到新位置）。"""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _build_opener(proxy: str | None) -> urllib.request.OpenerDirector:
    """构造 urllib opener：默认禁用环境代理；provider 配置了代理时只走该代理。"""
    handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _json_object(raw: object) -> dict[str, Any]:
    """解析数据库中的 JSON 对象列；非对象/坏值回退空对象。"""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        if isinstance(parsed, dict):
            return parsed
    return {}


def _decode_route(row: sqlite3.Row) -> dict[str, Any]:
    """把 ``ai_model_routes`` 行解码为字典（``params`` 为对象）。"""
    return {
        "task": str(row["task"]),
        "provider_id": str(row["provider_id"]),
        "model": str(row["model"]),
        "params": _json_object(row["params"]),
        "enabled": bool(row["enabled"]),
    }


def _load_route(conn: sqlite3.Connection, task: str) -> dict[str, Any]:
    """读取任务的启用路由；不存在或停用 → 409 ``AI_ROUTE_NOT_CONFIGURED``。"""
    row = conn.execute(
        f"SELECT {_ROUTE_COLUMNS} FROM ai_model_routes WHERE task = ?", (task,)
    ).fetchone()
    if row is None or not bool(row["enabled"]):
        raise _Failure(
            409,
            "AI_ROUTE_NOT_CONFIGURED",
            "No enabled AI task route is configured for this task",
            {"task": task},
        )
    return _decode_route(row)


def _load_provider(conn: sqlite3.Connection, provider_id: str) -> dict[str, Any]:
    """读取路由指向的 provider；不存在 → 409 ``AI_PROVIDER_NOT_FOUND``；停用 → 409。"""
    row = conn.execute(
        f"SELECT {_PROVIDER_COLUMNS} FROM ai_providers WHERE id = ?", (provider_id,)
    ).fetchone()
    if row is None:
        raise _Failure(409, "AI_PROVIDER_NOT_FOUND", "The configured AI provider does not exist")
    if not bool(row["enabled"]):
        raise _Failure(409, "AI_PROVIDER_DISABLED", "The configured AI provider is disabled")
    return {
        "id": str(row["id"]),
        "base_url": str(row["base_url"]),
        "api_key_ref": str(row["api_key_ref"] or ""),
        "timeout_s": int(row["timeout_s"]),
        "max_retries": int(row["max_retries"]),
        "proxy": row["proxy"] if isinstance(row["proxy"], str) and row["proxy"] else None,
        "egress_allowlist": row["egress_allowlist"],
    }


def _chat_endpoint(base_url: str) -> tuple[str, str]:
    """由 provider 的 ``base_url`` 构造 chat completions 端点与主机名（校验 http/https）。"""
    parts = urlsplit(base_url)
    scheme = parts.scheme.lower()
    host = parts.hostname
    if (
        scheme not in ("http", "https")
        or not host
        or parts.username is not None
        or parts.password is not None
    ):
        raise _Failure(409, "AI_PROVIDER_INVALID_URL", "The configured AI provider URL is invalid")
    return base_url.rstrip("/") + "/chat/completions", host.lower()


def _host_allowed(host: str, pattern: str) -> bool:
    """主机是否匹配白名单项：精确主机名，或 ``*.domain`` 匹配任意子域（不含裸域）。"""
    normalized = pattern.strip().lower()
    if not normalized:
        return False
    if normalized.startswith("*."):
        suffix = normalized[2:]
        return bool(suffix) and host.endswith("." + suffix) and len(host) > len(suffix) + 1
    return host == normalized


def _egress_allowed(provider: Mapping[str, Any], host: str) -> bool:
    """出网白名单：列表为空表示允许；非空时必须有一项匹配主机；坏值保守拒绝。"""
    raw = provider.get("egress_allowlist")
    try:
        allowlist = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return False
    if not isinstance(allowlist, list):
        return False
    if not allowlist:
        return True
    return any(isinstance(item, str) and _host_allowed(host, item) for item in allowlist)


def _non_negative_int(value: object) -> int:
    """安全取非负整数（bool/负数/其他类型 → 0）。"""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def _parse_chat_response(raw: bytes) -> tuple[str, str | None, int, int]:
    """解析 OpenAI 兼容响应：返回 ``(content, finish_reason, prompt_tokens, completion_tokens)``。

    任何结构不符合预期（非 JSON、无 ``choices[0].message.content`` 字符串等）→ 502
    ``AI_PROVIDER_BAD_RESPONSE``；不回显上游响应体。
    """
    bad = _Failure(502, "AI_PROVIDER_BAD_RESPONSE", "AI provider returned an invalid response")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise bad from None
    if not isinstance(data, dict):
        raise bad
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise bad
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise bad
    content = message.get("content")
    if not isinstance(content, str):
        raise bad
    finish_reason = choices[0].get("finish_reason")
    if not isinstance(finish_reason, str):
        finish_reason = None
    tokens_in = 0
    tokens_out = 0
    usage = data.get("usage")
    if isinstance(usage, dict):
        tokens_in = _non_negative_int(usage.get("prompt_tokens"))
        tokens_out = _non_negative_int(usage.get("completion_tokens"))
    return content, finish_reason, tokens_in, tokens_out


def _post_chat(
    opener: urllib.request.OpenerDirector,
    *,
    endpoint: str,
    api_key: str,
    payload: Mapping[str, object],
    timeout_s: float,
    attempts: int,
) -> tuple[str, str | None, int, int]:
    """发起一次（可有限重试的）chat completions 请求并解析响应。

    密钥只出现在 ``Authorization`` 请求头；所有底层异常都转换成不含底层细节的
    :class:`_Failure`（超时/不可达/HTTP 错误/非法响应），避免把 URL、密钥或上游响应体
    带入错误消息。
    """
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"q1-server/{__version__}",
    }
    last_failure: _Failure | None = None
    for attempt in range(attempts):
        if attempt > 0:
            time.sleep(_RETRY_BACKOFF_S * attempt)
        request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        try:
            with opener.open(request, timeout=timeout_s) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            exc.close()
            last_failure = _Failure(
                502,
                "AI_PROVIDER_HTTP_ERROR",
                "AI provider returned an HTTP error",
                {"status": status},
            )
            if (status == 429 or 500 <= status <= 599) and attempt + 1 < attempts:
                continue
            raise last_failure from None
        except TimeoutError:
            last_failure = _Failure(504, "AI_PROVIDER_TIMEOUT", "AI provider request timed out")
            if attempt + 1 < attempts:
                continue
            raise last_failure from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                last_failure = _Failure(504, "AI_PROVIDER_TIMEOUT", "AI provider request timed out")
            else:
                last_failure = _Failure(
                    503, "AI_PROVIDER_UNREACHABLE", "AI provider is unreachable"
                )
            if attempt + 1 < attempts:
                continue
            raise last_failure from None
        except (http.client.HTTPException, OSError):
            last_failure = _Failure(503, "AI_PROVIDER_UNREACHABLE", "AI provider is unreachable")
            if attempt + 1 < attempts:
                continue
            raise last_failure from None
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise _Failure(
                502, "AI_PROVIDER_BAD_RESPONSE", "AI provider returned an invalid response"
            )
        return _parse_chat_response(raw)
    if last_failure is not None:  # pragma: no cover - 循环末次必已 raise
        raise last_failure
    raise _Failure(503, "AI_PROVIDER_UNREACHABLE", "AI provider is unreachable")  # pragma: no cover


def _record_usage(
    conn: sqlite3.Connection,
    *,
    account_id: str,
    task: str,
    provider_id: str | None,
    model: str | None,
    tokens_in: int,
    tokens_out: int,
    latency_ms: int,
    status: str,
    error_code: str | None,
    failure_http_status: int | None = None,
) -> str:
    """写入一条用量日志（失败时同一事务写一条脱敏审计）并返回用量记录 ID。

    只写标识、计数与状态：不含用户消息原文、上游响应体、请求头或密钥。
    """
    usage_id = f"ul_{uuid.uuid4().hex}"
    now = now_utc_iso()
    with transaction(conn):
        conn.execute(
            "INSERT INTO ai_usage_logs (id, account_id, task, provider_id, model, "
            "prompt_version, baseline_version, tokens_in, tokens_out, latency_ms, status, "
            "error_code, created_at) VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?)",
            (
                usage_id,
                account_id,
                task,
                provider_id,
                model,
                tokens_in,
                tokens_out,
                latency_ms,
                status,
                error_code,
                now,
            ),
        )
        if status != "ok":
            details: dict[str, object] = {
                "task": task,
                "model": model,
                "error_code": error_code,
                "usage_log_id": usage_id,
                "latency_ms": latency_ms,
            }
            if failure_http_status is not None:
                details["http_status"] = failure_http_status
            conn.execute(
                "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, "
                "reviewed_by, decision, comment, details, target_version, created_at) "
                "VALUES (?, 'ai_provider_config', ?, 'chat_completion_failed', ?, NULL, "
                "'not_applicable', NULL, ?, 1, ?)",
                (
                    f"aud_{uuid.uuid4().hex}",
                    provider_id if provider_id is not None else f"task:{task}",
                    account_id,
                    json.dumps(details, ensure_ascii=False, sort_keys=True),
                    now,
                ),
            )
    return usage_id


def execute_chat(
    conn: sqlite3.Connection,
    account_id: str,
    *,
    task: str,
    messages: list[dict[str, str]],
    temperature: float | None = None,
    max_tokens: int | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """按任务路由执行一次非流式 chat completion，并写入用量（失败时写审计）。

    参数:
        conn: 每请求一个的 SQLite 连接（用于读路由/provider 与写用量/审计）。
        account_id: 发起调用的登录用户 ID（写入用量 ``account_id`` 与审计 ``submitted_by``）。
        task: 对话类任务名（已由请求模型限定为 6 项之一）。
        messages: 已校验的 ``[{"role", "content"}]`` 列表。
        temperature: 可选的请求级温度覆盖（0..2）；省略用路由参数。
        max_tokens: 可选的请求级输出上限覆盖；省略用路由参数。
        env: 解析密钥引用的环境变量映射（默认 ``os.environ``；测试可注入）。

    返回:
        ``{"task", "provider_id", "model", "content", "finish_reason", "usage",
        "usage_log_id", "latency_ms"}``；``usage`` 含 ``prompt_tokens``/
        ``completion_tokens``/``total_tokens``。

    异常:
        :class:`AiExecutionError`：路由未配置/停用、密钥缺失、出网被拒（409）、超时（504）、
        不可达（503）、上游 HTTP 错误或响应非法（502）；均已写入用量与审计。
    """
    started = time.monotonic()
    provider_id_for_log: str | None = None
    model = ""
    tokens_in = 0
    tokens_out = 0
    try:
        route = _load_route(conn, task)
        model = str(route["model"])
        # 路由指向的 provider 若存在（即使已停用）就记录到用量里；不存在时不写悬挂外键。
        if (
            conn.execute(
                "SELECT 1 FROM ai_providers WHERE id = ?", (str(route["provider_id"]),)
            ).fetchone()
            is not None
        ):
            provider_id_for_log = str(route["provider_id"])
        provider = _load_provider(conn, str(route["provider_id"]))
        provider_id_for_log = str(provider["id"])
        endpoint, host = _chat_endpoint(str(provider["base_url"]))
        if not _egress_allowed(provider, host):
            raise _Failure(
                409,
                "AI_EGRESS_BLOCKED",
                "AI provider host is not allowed by the egress allowlist",
            )
        api_key = resolve_api_key(str(provider["api_key_ref"]), env)
        if api_key is None:
            raise _Failure(409, "AI_KEY_MISSING", "The AI provider API key is not available")
        params: dict[str, Any] = route["params"]
        body: dict[str, object] = {"model": model, "messages": messages, "stream": False}
        top_p = params.get("top_p")
        if isinstance(top_p, (int, float)) and not isinstance(top_p, bool):
            body["top_p"] = float(top_p)
        effective_temperature = (
            temperature if temperature is not None else params.get("temperature")
        )
        if isinstance(effective_temperature, (int, float)) and not isinstance(
            effective_temperature, bool
        ):
            body["temperature"] = float(effective_temperature)
        effective_max_tokens = max_tokens if max_tokens is not None else params.get("max_tokens")
        if isinstance(effective_max_tokens, int) and not isinstance(effective_max_tokens, bool):
            body["max_tokens"] = effective_max_tokens
        route_timeout = params.get("timeout_s")
        if (
            isinstance(route_timeout, int)
            and not isinstance(route_timeout, bool)
            and 1 <= route_timeout <= 600
        ):
            timeout_s = route_timeout
        else:
            timeout_s = int(provider["timeout_s"])
        retries = int(provider["max_retries"])
        attempts = 1 + max(0, min(retries, _MAX_RETRY_ATTEMPTS))
        opener = _build_opener(provider["proxy"])
        content, finish_reason, tokens_in, tokens_out = _post_chat(
            opener,
            endpoint=endpoint,
            api_key=api_key,
            payload=body,
            timeout_s=float(timeout_s),
            attempts=attempts,
        )
    except _Failure as exc:
        latency_ms = max(0, int((time.monotonic() - started) * 1000))
        _record_usage(
            conn,
            account_id=account_id,
            task=task,
            provider_id=provider_id_for_log,
            model=model or None,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            status="error",
            error_code=exc.code,
            failure_http_status=exc.status_code,
        )
        raise AiExecutionError(exc.status_code, exc.code, exc.message, exc.details) from None
    latency_ms = max(0, int((time.monotonic() - started) * 1000))
    usage_log_id = _record_usage(
        conn,
        account_id=account_id,
        task=task,
        provider_id=provider_id_for_log,
        model=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_ms=latency_ms,
        status="ok",
        error_code=None,
    )
    return {
        "task": task,
        "provider_id": provider_id_for_log,
        "model": model,
        "content": content,
        "finish_reason": finish_reason,
        "usage": {
            "prompt_tokens": tokens_in,
            "completion_tokens": tokens_out,
            "total_tokens": tokens_in + tokens_out,
        },
        "usage_log_id": usage_log_id,
        "latency_ms": latency_ms,
    }


def _decode_usage_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``ai_usage_logs`` 行解码为响应字典（不含任何原文/密钥）。"""
    return {
        "id": str(row["id"]),
        "account_id": row["account_id"],
        "task": row["task"],
        "provider_id": row["provider_id"],
        "model": row["model"],
        "prompt_version": row["prompt_version"],
        "baseline_version": row["baseline_version"],
        "tokens_in": int(row["tokens_in"]),
        "tokens_out": int(row["tokens_out"]),
        "latency_ms": int(row["latency_ms"]),
        "status": row["status"],
        "error_code": row["error_code"],
        "created_at": row["created_at"],
    }


def list_usage(
    conn: sqlite3.Connection,
    *,
    task: str | None = None,
    status: str | None = None,
    provider_id: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int, dict[str, int]]:
    """列出用量日志（``id`` 升序、游标分页）并返回全量汇总。

    返回 ``(items, next_cursor, total, summary)``：``total`` 与 ``summary``
    （``requests``/``ok``/``error``/``degraded``/``tokens_in``/``tokens_out``）按过滤条件
    用 ``COUNT``/``SUM`` 聚合，与 ``limit``/``cursor`` 分页无关。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (("task", task), ("status", status), ("provider_id", provider_id)):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    summary_row = conn.execute(
        "SELECT COUNT(*) AS requests, "
        "COALESCE(SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END), 0) AS ok, "
        "COALESCE(SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END), 0) AS error, "
        "COALESCE(SUM(CASE WHEN status = 'degraded' THEN 1 ELSE 0 END), 0) AS degraded, "
        "COALESCE(SUM(tokens_in), 0) AS tokens_in, "
        f"COALESCE(SUM(tokens_out), 0) AS tokens_out FROM ai_usage_logs{where_clause}",
        params,
    ).fetchone()
    summary: dict[str, int] = {
        "requests": 0,
        "ok": 0,
        "error": 0,
        "degraded": 0,
        "tokens_in": 0,
        "tokens_out": 0,
    }
    if summary_row is not None:
        for key in summary:
            summary[key] = int(summary_row[key])
    total = summary["requests"]
    page_filters = list(filters)
    page_params = list(params)
    if cursor is not None:
        page_filters.append("id > ?")
        page_params.append(cursor)
    page_where = f" WHERE {' AND '.join(page_filters)}" if page_filters else ""
    rows = conn.execute(
        f"SELECT {_USAGE_COLUMNS} FROM ai_usage_logs{page_where} ORDER BY id ASC LIMIT ?",
        [*page_params, limit + 1],
    ).fetchall()
    items = [_decode_usage_row(row) for row in rows]
    next_cursor: str | None = None
    if len(items) > limit:
        items = items[:limit]
        next_cursor = str(items[-1]["id"])
    return items, next_cursor, total, summary


__all__ = [
    "USAGE_STATUSES",
    "AiExecutionError",
    "execute_chat",
    "list_usage",
]
