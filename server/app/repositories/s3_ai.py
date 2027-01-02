"""S3 AI 基础仓储层：服务端 AI provider/任务路由、提示词版本、内置 MemoryStore 与项目级基线。

约定
----
- 只依赖 ``sqlite3.Connection``、应用异常、事务上下文与 :mod:`app.s3_ai` 纯逻辑，不依赖 FastAPI。
- 所有写操作在 ``BEGIN IMMEDIATE`` 事务内完成（读取→校验→写入→审计→回读）。
- 审计记录只写标识、动作、字段名与计数；**不写** API Key（明文/密文/掩码以外的任何值）、
  提示词正文、样例值、记忆原文。
- Provider 的 ``api_key_ref`` 只存 ``env:<NAME>`` 或 ``enc:v1:<密文>``；对外视图输出
  逻辑引用（``env:...`` 或 ``server_credential:aip_xxx``）、掩码与 ``has_key``，绝不返回
  密文或明文。``resolve_provider_secret`` 仅供服务端运行期内部使用，不挂任何路由。
- 记忆表沿用 0003 的 ``memories`` / ``memories_fts``（trigram + 三触发器，删除/更新自动
  同步索引）；0007 新增 ``memory_confirmations`` 记录写入确认状态（无记录按 confirmed
  兼容旧数据）。``memory_confirmations`` 的写入与清理在本层显式完成，不依赖 FK 级联。
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections.abc import Mapping
from typing import Any

from app.db.transaction import transaction
from app.errors import (
    AppError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
)
from app.repositories.sources import now_utc_iso
from app.s3_ai.baseline import (
    BASELINE_OVERRIDE_WHITELIST,
    SEED_TYPE_TO_MEMORY_TYPE,
    BaselineError,
    load_bundled_baseline,
    validate_baseline_overrides,
)
from app.s3_ai.crypto import (
    MASTER_KEY_ENV,
    SecretCryptoError,
    encrypt_secret,
    env_ref_name,
    is_encrypted_ref,
    is_env_ref,
    mask_api_key,
    resolve_api_key,
)
from app.s3_ai.prompts import (
    TemplateSyntaxError,
    extract_template_variables,
    render_prompt_mock,
)

# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------


def _new_id(prefix: str) -> str:
    """生成不可猜测的资源 ID：``<prefix>_`` + 32 位十六进制（uuid4）。"""
    return f"{prefix}_{uuid.uuid4().hex}"


def _json_dumps(value: object) -> str:
    """稳定 JSON 序列化（中文不转义，键排序）。"""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_loads(text: str, default: object) -> Any:
    """解析 JSON 列；坏数据回退默认值（不把原文带进错误）。"""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _insert_audit(
    conn: sqlite3.Connection,
    *,
    target_type: str,
    target_id: str,
    action: str,
    actor_id: str,
    decision: str = "not_applicable",
    details: Mapping[str, object] | None = None,
    target_version: int = 1,
) -> None:
    """在当前事务内写一条脱敏审计（``details`` 只允许标识/字段名/计数）。"""
    conn.execute(
        "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, reviewed_by, "
        "decision, comment, details, target_version, created_at) "
        "VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, ?, ?, ?)",
        (
            _new_id("aud"),
            target_type,
            target_id,
            action,
            actor_id,
            decision,
            _json_dumps(dict(details or {})),
            max(1, int(target_version)),
            now_utc_iso(),
        ),
    )


# ---------------------------------------------------------------------------
# 1. Provider
# ---------------------------------------------------------------------------

_PROVIDER_COLUMNS: str = (
    "id, scope, name, kind, base_url, api_key_ref, api_key_masked, default_model, models, "
    "timeout_s, max_retries, concurrency, stream, proxy, egress_allowlist, enabled, "
    "created_at, updated_at"
)
_PROVIDER_SELECT: str = f"SELECT {_PROVIDER_COLUMNS} FROM ai_providers"

_PROVIDER_NOT_FOUND_MESSAGE = "AI provider not found"
_KEY_ENCRYPTION_UNAVAILABLE_MESSAGE = (
    "Inline API key cannot be stored: server master key is unavailable; "
    "configure it or use an environment variable reference"
)


def _provider_key_state(ref: str, masked_column: str | None) -> dict[str, Any]:
    """把库中 ``api_key_ref`` 转换为对外安全视图，不泄露密文或明文。"""
    if is_env_ref(ref):
        try:
            name = env_ref_name(ref)
        except ValueError:
            name = ""
        return {
            "api_key_ref": f"env:{name}" if name else "unset",
            "api_key_env": name or None,
            "key_source": "env",
            "has_key": False,
            "api_key_masked": None,
        }
    if is_encrypted_ref(ref):
        return {
            "api_key_ref": "",  # 由调用方填 server_credential:<provider_id>
            "api_key_env": None,
            "key_source": "encrypted",
            "has_key": True,
            "api_key_masked": masked_column or "****",
        }
    return {
        "api_key_ref": "unset",
        "api_key_env": None,
        "key_source": "unset",
        "has_key": False,
        "api_key_masked": None,
    }


def _decode_provider_row(row: sqlite3.Row, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """把 provider 行解码为对外视图（掩码、has_key、逻辑引用）。"""
    source = _env(env)
    state = _provider_key_state(row["api_key_ref"] or "", row["api_key_masked"])
    if state["key_source"] == "env" and state["api_key_env"]:
        secret_value = source.get(state["api_key_env"])
        has_key = isinstance(secret_value, str) and secret_value.strip() != ""
        state["has_key"] = has_key
        state["api_key_masked"] = mask_api_key(secret_value) if has_key else None
    elif state["key_source"] == "encrypted":
        state["api_key_ref"] = f"server_credential:{row['id']}"
    return {
        "id": row["id"],
        "scope": "server",
        "name": row["name"],
        "kind": row["kind"],
        "base_url": row["base_url"],
        "api_key_ref": state["api_key_ref"],
        "api_key_masked": state["api_key_masked"],
        "has_key": state["has_key"],
        "key_source": state["key_source"],
        "api_key_env": state["api_key_env"],
        "default_model": row["default_model"],
        "models": _json_loads(row["models"], []),
        "timeout_s": int(row["timeout_s"]),
        "max_retries": int(row["max_retries"]),
        "concurrency": int(row["concurrency"]),
        "stream": bool(row["stream"]),
        "proxy": row["proxy"],
        "egress_allowlist": _json_loads(row["egress_allowlist"], []),
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _provider_row_or_404(conn: sqlite3.Connection, provider_id: str) -> sqlite3.Row:
    row = conn.execute(f"{_PROVIDER_SELECT} WHERE id = ?", (provider_id,)).fetchone()
    if row is None:
        raise NotFoundError("AI_PROVIDER_NOT_FOUND", _PROVIDER_NOT_FOUND_MESSAGE)
    return row


def create_provider(
    conn: sqlite3.Connection,
    payload: Mapping[str, Any],
    *,
    actor_id: str,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """创建 provider；API Key 只允许环境变量引用或主密钥加密存储。"""
    source = _env(env)
    api_key = payload.get("api_key")
    api_key_env = payload.get("api_key_env")
    if api_key is not None and api_key_env is not None:
        raise UnprocessableError("VALIDATION_ERROR", "Provide only one of api_key or api_key_env")
    if api_key_env is not None:
        ref = f"env:{api_key_env}"
        env_secret = source.get(str(api_key_env))
        masked = mask_api_key(env_secret) if isinstance(env_secret, str) else None
        key_source = "env"
    elif api_key is not None:
        try:
            ref = encrypt_secret(str(api_key), source.get(MASTER_KEY_ENV))
        except SecretCryptoError as exc:
            message = (
                _KEY_ENCRYPTION_UNAVAILABLE_MESSAGE
                if exc.code == "AI_KEY_ENCRYPTION_UNAVAILABLE"
                else "API key could not be stored securely"
            )
            raise UnprocessableError(exc.code, message) from None
        masked = mask_api_key(str(api_key))
        key_source = "encrypted"
    else:
        raise UnprocessableError(
            "AI_KEY_MISSING", "An API key or environment variable reference is required"
        )

    provider_id = _new_id("aip")
    now = now_utc_iso()
    audit_fields = [
        "name",
        "base_url",
        "default_model",
        "models",
        "timeout_s",
        "max_retries",
        "concurrency",
        "stream",
        "proxy",
        "egress_allowlist",
        "enabled",
        "api_key" if api_key is not None else "api_key_env",
    ]
    with transaction(conn):
        conn.execute(
            "INSERT INTO ai_providers (id, scope, name, kind, base_url, api_key_ref, "
            "api_key_masked, default_model, models, timeout_s, max_retries, concurrency, "
            "stream, proxy, egress_allowlist, enabled, created_at, updated_at) "
            "VALUES (?, 'server', ?, 'openai_compatible', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, ?, ?)",
            (
                provider_id,
                payload["name"],
                payload["base_url"],
                ref,
                masked,
                payload["default_model"],
                _json_dumps(payload.get("models", [])),
                int(payload["timeout_s"]),
                int(payload["max_retries"]),
                int(payload["concurrency"]),
                1 if payload["stream"] else 0,
                payload.get("proxy"),
                _json_dumps(payload.get("egress_allowlist", [])),
                1 if payload["enabled"] else 0,
                now,
                now,
            ),
        )
        _insert_audit(
            conn,
            target_type="ai_provider_config",
            target_id=provider_id,
            action="create",
            actor_id=actor_id,
            details={"fields": sorted(audit_fields), "key_source": key_source},
        )
        row = _provider_row_or_404(conn, provider_id)
    return _decode_provider_row(row, source)


def list_providers(
    conn: sqlite3.Connection, *, env: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """列出全部 provider（不预置；全新库为空列表）。"""
    rows = conn.execute(f"{_PROVIDER_SELECT} ORDER BY id ASC").fetchall()
    return [_decode_provider_row(row, env) for row in rows]


def get_provider(
    conn: sqlite3.Connection, provider_id: str, *, env: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """按 ID 获取 provider 视图；不存在 404 ``AI_PROVIDER_NOT_FOUND``。"""
    return _decode_provider_row(_provider_row_or_404(conn, provider_id), env)


def update_provider(
    conn: sqlite3.Connection,
    provider_id: str,
    payload: Mapping[str, Any],
    *,
    actor_id: str,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """部分更新 provider；``payload`` 只包含请求显式提供的字段。

    ``api_key`` / ``api_key_env``（非 null）替换密钥引用；省略则保留原引用。
    审计只记字段名与密钥来源，不记任何密钥值/密文。
    """
    source = _env(env)
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", "At least one updatable field must be provided")

    updates: list[str] = []
    values: list[Any] = []
    touched: list[str] = []
    key_source: str | None = None
    new_api_key = payload.get("api_key")
    new_api_key_env = payload.get("api_key_env")
    if new_api_key is not None and new_api_key_env is not None:
        raise UnprocessableError("VALIDATION_ERROR", "Provide only one of api_key or api_key_env")
    if new_api_key_env is not None:
        ref = f"env:{new_api_key_env}"
        env_secret = source.get(str(new_api_key_env))
        updates.extend(["api_key_ref = ?", "api_key_masked = ?"])
        values.extend([ref, mask_api_key(env_secret) if isinstance(env_secret, str) else None])
        touched.append("api_key_env")
        key_source = "env"
    elif new_api_key is not None:
        try:
            ref = encrypt_secret(str(new_api_key), source.get(MASTER_KEY_ENV))
        except SecretCryptoError as exc:
            message = (
                _KEY_ENCRYPTION_UNAVAILABLE_MESSAGE
                if exc.code == "AI_KEY_ENCRYPTION_UNAVAILABLE"
                else "API key could not be stored securely"
            )
            raise UnprocessableError(exc.code, message) from None
        updates.extend(["api_key_ref = ?", "api_key_masked = ?"])
        values.extend([ref, mask_api_key(str(new_api_key))])
        touched.append("api_key")
        key_source = "encrypted"

    simple_columns = {
        "name": ("name", lambda value: value),
        "base_url": ("base_url", lambda value: value),
        "default_model": ("default_model", lambda value: value),
        "timeout_s": ("timeout_s", lambda value: int(value)),
        "max_retries": ("max_retries", lambda value: int(value)),
        "concurrency": ("concurrency", lambda value: int(value)),
        "stream": ("stream", lambda value: 1 if value else 0),
        "proxy": ("proxy", lambda value: value),
        "enabled": ("enabled", lambda value: 1 if value else 0),
    }
    for field, (column, convert) in simple_columns.items():
        if field in payload:
            updates.append(f"{column} = ?")
            values.append(convert(payload[field]))
            touched.append(field)
    for field, column in (("models", "models"), ("egress_allowlist", "egress_allowlist")):
        if field in payload:
            updates.append(f"{column} = ?")
            values.append(_json_dumps(payload[field] or []))
            touched.append(field)

    with transaction(conn):
        row = _provider_row_or_404(conn, provider_id)
        if not updates:
            return _decode_provider_row(row, source)
        now = now_utc_iso()
        updates.append("updated_at = ?")
        values.append(now)
        values.append(provider_id)
        conn.execute(f"UPDATE ai_providers SET {', '.join(updates)} WHERE id = ?", values)
        details: dict[str, object] = {"fields": sorted(touched)}
        if key_source is not None:
            details["key_source"] = key_source
        _insert_audit(
            conn,
            target_type="ai_provider_config",
            target_id=provider_id,
            action="update",
            actor_id=actor_id,
            details=details,
        )
        updated = _provider_row_or_404(conn, provider_id)
    return _decode_provider_row(updated, source)


def delete_provider(conn: sqlite3.Connection, provider_id: str, *, actor_id: str) -> None:
    """删除 provider；被任务路由引用时 409 ``AI_PROVIDER_IN_USE``。"""
    with transaction(conn):
        row = _provider_row_or_404(conn, provider_id)
        state = _provider_key_state(row["api_key_ref"] or "", row["api_key_masked"])
        in_use = conn.execute(
            "SELECT COUNT(*) AS total FROM ai_model_routes WHERE provider_id = ?", (provider_id,)
        ).fetchone()
        if int(in_use["total"]) > 0:
            raise ConflictError(
                "AI_PROVIDER_IN_USE",
                "Provider is referenced by task routes; remove those routes first",
            )
        conn.execute("DELETE FROM ai_providers WHERE id = ?", (provider_id,))
        _insert_audit(
            conn,
            target_type="ai_provider_config",
            target_id=provider_id,
            action="delete",
            actor_id=actor_id,
            details={"key_source": state["key_source"]},
        )


def test_provider(
    conn: sqlite3.Connection,
    provider_id: str,
    *,
    actor_id: str,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Mock 测试 provider（不联网、不发送密钥）；返回结构化检查结果并写审计。"""
    source = _env(env)
    with transaction(conn):
        row = _provider_row_or_404(conn, provider_id)
        view = _decode_provider_row(row, source)
        ok = bool(view["has_key"] and view["enabled"])
        _insert_audit(
            conn,
            target_type="ai_provider_config",
            target_id=provider_id,
            action="test_mock",
            actor_id=actor_id,
            details={"mock": True, "has_key": view["has_key"], "enabled": view["enabled"]},
        )
    return {
        "provider_id": provider_id,
        "ok": ok,
        "mock": True,
        "network_called": False,
        "has_key": bool(view["has_key"]),
        "message": "Mock provider check only; no network request was made.",
    }


def resolve_provider_secret(
    conn: sqlite3.Connection,
    provider_id: str,
    *,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """运行期解析 provider 的 API Key 明文（仅供服务端内部调用，不挂路由、不写日志）。"""
    row = conn.execute(
        "SELECT api_key_ref FROM ai_providers WHERE id = ?", (provider_id,)
    ).fetchone()
    if row is None:
        return None
    return resolve_api_key(row["api_key_ref"] or "", _env(env))


# ---------------------------------------------------------------------------
# 2. 任务路由
# ---------------------------------------------------------------------------

_ROUTE_COLUMNS: str = "task, provider_id, model, params, enabled, updated_at"


def _decode_route_row(row: sqlite3.Row) -> dict[str, Any]:
    params = _json_loads(row["params"], {})
    if not isinstance(params, dict):
        params = {}
    return {
        "task": row["task"],
        "provider_id": row["provider_id"],
        "model": row["model"],
        "params": params,
        "enabled": bool(row["enabled"]),
        "updated_at": row["updated_at"],
    }


def list_routes(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """列出全部任务路由（全新库为空：不预置任务路由）。"""
    rows = conn.execute(
        f"SELECT {_ROUTE_COLUMNS} FROM ai_model_routes ORDER BY task ASC"
    ).fetchall()
    return [_decode_route_row(row) for row in rows]


def replace_routes(
    conn: sqlite3.Connection,
    routes: list[Mapping[str, Any]],
    *,
    actor_id: str,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """整体替换任务路由表（单事务）；每个 provider 必须存在且启用状态自定。"""
    del env  # 路由本身不含密钥；保留参数以与其他写函数签名一致
    for route in routes:
        exists = conn.execute(
            "SELECT 1 FROM ai_providers WHERE id = ?", (route["provider_id"],)
        ).fetchone()
        if exists is None:
            raise NotFoundError("AI_PROVIDER_NOT_FOUND", _PROVIDER_NOT_FOUND_MESSAGE)
    now = now_utc_iso()
    with transaction(conn):
        # 事务内复核 provider（防止检查后被并发删除）。
        for route in routes:
            exists = conn.execute(
                "SELECT 1 FROM ai_providers WHERE id = ?", (route["provider_id"],)
            ).fetchone()
            if exists is None:
                raise NotFoundError("AI_PROVIDER_NOT_FOUND", _PROVIDER_NOT_FOUND_MESSAGE)
        conn.execute("DELETE FROM ai_model_routes")
        for route in routes:
            params = {
                key: value
                for key, value in dict(route.get("params") or {}).items()
                if value is not None
            }
            conn.execute(
                "INSERT INTO ai_model_routes (task, provider_id, model, params, enabled, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    route["task"],
                    route["provider_id"],
                    route["model"],
                    _json_dumps(params),
                    1 if route.get("enabled", True) else 0,
                    now,
                ),
            )
        _insert_audit(
            conn,
            target_type="model_route",
            target_id="routes",
            action="replace",
            actor_id=actor_id,
            details={
                "tasks": sorted(str(route["task"]) for route in routes),
                "count": len(routes),
                "providers": sorted({str(route["provider_id"]) for route in routes}),
            },
        )
    return list_routes(conn)


# ---------------------------------------------------------------------------
# 3. 提示词模板与版本
# ---------------------------------------------------------------------------

_PROMPT_TEMPLATE_COLUMNS: str = (
    "t.id, t.task, t.name, t.variables, t.active_version, t.created_at, t.updated_at, "
    "(SELECT MAX(v.version) FROM prompt_versions AS v WHERE v.template_id = t.id) AS latest_version"
)
_PROMPT_VERSION_COLUMNS: str = (
    "id, template_id, version, template, status, changelog, created_by, created_at, published_at"
)
_PROMPT_NOT_FOUND_MESSAGE = "Prompt template not found"
_PROMPT_VERSION_NOT_FOUND_MESSAGE = "Prompt version not found"
_PROMPT_VERSION_CONFLICT_MESSAGE = "Prompt version cannot be changed in its current state"


def _decode_template_row(row: sqlite3.Row) -> dict[str, Any]:
    variables = _json_loads(row["variables"], [])
    return {
        "id": row["id"],
        "task": row["task"],
        "name": row["name"],
        "variables": variables if isinstance(variables, list) else [],
        "active_version": row["active_version"],
        "latest_version": row["latest_version"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _decode_version_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "template_id": row["template_id"],
        "version": int(row["version"]),
        "template": row["template"],
        "status": row["status"],
        "changelog": row["changelog"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "published_at": row["published_at"],
    }


def _parse_template_or_422(template: str) -> list[str]:
    try:
        return extract_template_variables(template)
    except TemplateSyntaxError:
        raise UnprocessableError(
            "AI_PROMPT_INVALID_TEMPLATE", "Prompt template placeholders are invalid"
        ) from None


def _template_row_or_404(conn: sqlite3.Connection, template_id: str) -> sqlite3.Row:
    row = conn.execute(
        f"SELECT {_PROMPT_TEMPLATE_COLUMNS} FROM prompt_templates AS t WHERE t.id = ?",
        (template_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError("AI_PROMPT_NOT_FOUND", _PROMPT_NOT_FOUND_MESSAGE)
    return row


def _version_row_or_404(conn: sqlite3.Connection, template_id: str, version: int) -> sqlite3.Row:
    row = conn.execute(
        f"SELECT {_PROMPT_VERSION_COLUMNS} FROM prompt_versions "
        "WHERE template_id = ? AND version = ?",
        (template_id, version),
    ).fetchone()
    if row is None:
        raise NotFoundError("AI_PROMPT_VERSION_NOT_FOUND", _PROMPT_VERSION_NOT_FOUND_MESSAGE)
    return row


def list_prompt_templates(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """列出提示词模板（按 id 升序，不含版本正文）。"""
    rows = conn.execute(
        f"SELECT {_PROMPT_TEMPLATE_COLUMNS} FROM prompt_templates AS t ORDER BY t.id ASC"
    ).fetchall()
    return [_decode_template_row(row) for row in rows]


def get_prompt_template(conn: sqlite3.Connection, template_id: str) -> dict[str, Any]:
    """提示词模板详情 + 全部版本（按 version 升序）；不存在 404 ``AI_PROMPT_NOT_FOUND``。"""
    template = _decode_template_row(_template_row_or_404(conn, template_id))
    rows = conn.execute(
        f"SELECT {_PROMPT_VERSION_COLUMNS} FROM prompt_versions "
        "WHERE template_id = ? ORDER BY version ASC",
        (template_id,),
    ).fetchall()
    template["versions"] = [_decode_version_row(row) for row in rows]
    return template


def get_prompt_version(conn: sqlite3.Connection, template_id: str, version: int) -> dict[str, Any]:
    """读取单个版本（含正文）；模板/版本不存在分别 404。"""
    _template_row_or_404(conn, template_id)
    return _decode_version_row(_version_row_or_404(conn, template_id, version))


def list_prompt_versions(conn: sqlite3.Connection, template_id: str) -> list[dict[str, Any]]:
    """列出一个模板的全部版本（按 version 升序，含正文）。"""
    _template_row_or_404(conn, template_id)
    rows = conn.execute(
        f"SELECT {_PROMPT_VERSION_COLUMNS} FROM prompt_versions "
        "WHERE template_id = ? ORDER BY version ASC",
        (template_id,),
    ).fetchall()
    return [_decode_version_row(row) for row in rows]


def create_prompt_template(
    conn: sqlite3.Connection, payload: Mapping[str, Any], *, actor_id: str
) -> dict[str, Any]:
    """创建提示词模板并生成 v1 草稿；task+name 唯一冲突 409。"""
    template_text = str(payload["template"])
    parsed = _parse_template_or_422(template_text)
    requested_variables = payload.get("variables")
    if requested_variables is not None and list(requested_variables) != parsed:
        raise UnprocessableError(
            "AI_PROMPT_VARIABLES_MISMATCH",
            "Prompt variables must match placeholders declared in the template",
        )
    template_id = _new_id("pt")
    version_id = _new_id("pv")
    now = now_utc_iso()
    changelog = str(payload.get("changelog") or "")
    with transaction(conn):
        exists = conn.execute(
            "SELECT 1 FROM prompt_templates WHERE task = ? AND name = ?",
            (payload["task"], payload["name"]),
        ).fetchone()
        if exists is not None:
            raise ConflictError(
                "AI_PROMPT_TEMPLATE_EXISTS",
                "A prompt template with this task and name already exists",
            )
        conn.execute(
            "INSERT INTO prompt_templates (id, task, name, variables, active_version, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, NULL, ?, ?)",
            (template_id, payload["task"], payload["name"], _json_dumps(parsed), now, now),
        )
        conn.execute(
            "INSERT INTO prompt_versions (id, template_id, version, template, status, changelog, "
            "created_by, created_at, published_at) VALUES (?, ?, 1, ?, 'draft', ?, ?, ?, NULL)",
            (version_id, template_id, template_text, changelog, actor_id, now),
        )
        _insert_audit(
            conn,
            target_type="prompt_template",
            target_id=template_id,
            action="create",
            actor_id=actor_id,
            details={
                "task": payload["task"],
                "name": payload["name"],
                "version": 1,
                "variables": parsed,
                "template_length": len(template_text),
            },
            target_version=1,
        )
    return get_prompt_template(conn, template_id)


def create_prompt_version(
    conn: sqlite3.Connection,
    template_id: str,
    payload: Mapping[str, Any],
    *,
    actor_id: str,
) -> dict[str, Any]:
    """为模板新建草稿版本（version = max + 1）；模板变量声明必须与正文占位符一致。"""
    template_text = str(payload["template"])
    parsed = _parse_template_or_422(template_text)
    now = now_utc_iso()
    new_version_id = _new_id("pv")
    with transaction(conn):
        template_row = _template_row_or_404(conn, template_id)
        declared = _json_loads(template_row["variables"], [])
        if not isinstance(declared, list) or set(declared) != set(parsed):
            raise UnprocessableError(
                "AI_PROMPT_VARIABLES_MISMATCH",
                "Prompt version variables must match the template's declared variables",
            )
        requested_variables = payload.get("variables")
        if requested_variables is not None and list(requested_variables) != parsed:
            raise UnprocessableError(
                "AI_PROMPT_VARIABLES_MISMATCH",
                "Prompt variables must match placeholders declared in the template",
            )
        max_row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS max_version FROM prompt_versions "
            "WHERE template_id = ?",
            (template_id,),
        ).fetchone()
        new_version = int(max_row["max_version"]) + 1
        changelog = str(payload.get("changelog") or "")
        conn.execute(
            "INSERT INTO prompt_versions (id, template_id, version, template, status, changelog, "
            "created_by, created_at, published_at) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, NULL)",
            (new_version_id, template_id, new_version, template_text, changelog, actor_id, now),
        )
        conn.execute("UPDATE prompt_templates SET updated_at = ? WHERE id = ?", (now, template_id))
        _insert_audit(
            conn,
            target_type="prompt_template",
            target_id=template_id,
            action="version_create",
            actor_id=actor_id,
            details={
                "version": new_version,
                "variables": parsed,
                "template_length": len(template_text),
            },
            target_version=new_version,
        )
    return get_prompt_version(conn, template_id, new_version)


def update_prompt_version(
    conn: sqlite3.Connection,
    template_id: str,
    version: int,
    payload: Mapping[str, Any],
    *,
    actor_id: str,
) -> dict[str, Any]:
    """修改草稿版本；已发布/已归档版本一律 409 ``AI_PROMPT_VERSION_CONFLICT``。"""
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", "At least one updatable field must be provided")
    updates: list[str] = []
    values: list[Any] = []
    details: dict[str, object] = {"template_id": template_id, "version": version}
    new_template = payload.get("template")
    if new_template is not None:
        template_text = str(new_template)
        parsed = _parse_template_or_422(template_text)
        updates.append("template = ?")
        values.append(template_text)
        details["template_length"] = len(template_text)
        details["variables"] = parsed
    if "changelog" in payload and payload["changelog"] is not None:
        updates.append("changelog = ?")
        values.append(str(payload["changelog"]))
    details["fields"] = sorted(str(key) for key in payload)
    now = now_utc_iso()
    with transaction(conn):
        template_row = _template_row_or_404(conn, template_id)
        version_row = _version_row_or_404(conn, template_id, version)
        if version_row["status"] != "draft":
            raise ConflictError("AI_PROMPT_VERSION_CONFLICT", _PROMPT_VERSION_CONFLICT_MESSAGE)
        if new_template is not None:
            declared = _json_loads(template_row["variables"], [])
            if not isinstance(declared, list) or set(declared) != set(
                extract_template_variables(str(new_template))
            ):
                raise UnprocessableError(
                    "AI_PROMPT_VARIABLES_MISMATCH",
                    "Prompt version variables must match the template's declared variables",
                )
        if not updates:
            return _decode_version_row(version_row)
        values.append(str(version_row["id"]))
        conn.execute(f"UPDATE prompt_versions SET {', '.join(updates)} WHERE id = ?", values)
        conn.execute("UPDATE prompt_templates SET updated_at = ? WHERE id = ?", (now, template_id))
        _insert_audit(
            conn,
            target_type="prompt_version",
            target_id=str(version_row["id"]),
            action="update_draft",
            actor_id=actor_id,
            details=details,
            target_version=version,
        )
    return get_prompt_version(conn, template_id, version)


def publish_prompt_version(
    conn: sqlite3.Connection, template_id: str, version: int | None, *, actor_id: str
) -> dict[str, Any]:
    """发布草稿版本并把模板 ``active_version`` 指向它；旧启用版本归档。

    ``version`` 省略时取最新草稿；重复发布当前启用版本幂等返回（不重复写审计）。
    """
    now = now_utc_iso()
    with transaction(conn):
        template_row = _template_row_or_404(conn, template_id)
        previous_active = template_row["active_version"]
        if version is None:
            target_row = conn.execute(
                "SELECT * FROM prompt_versions WHERE template_id = ? AND status = 'draft' "
                "ORDER BY version DESC LIMIT 1",
                (template_id,),
            ).fetchone()
            if target_row is None:
                raise ConflictError(
                    "AI_PROMPT_VERSION_CONFLICT", "No draft prompt version is available to publish"
                )
        else:
            target_row = _version_row_or_404(conn, template_id, version)
            if target_row["status"] == "published" and previous_active == version:
                return _decode_version_row(target_row)
            if target_row["status"] != "draft":
                raise ConflictError(
                    "AI_PROMPT_VERSION_CONFLICT",
                    "Only draft prompt versions can be published; use rollback for old versions",
                )
        target_version = int(target_row["version"])
        if previous_active is not None and int(previous_active) != target_version:
            conn.execute(
                "UPDATE prompt_versions SET status = 'archived' "
                "WHERE template_id = ? AND version = ? AND status = 'published'",
                (template_id, previous_active),
            )
        conn.execute(
            "UPDATE prompt_versions SET status = 'published', published_at = ? "
            "WHERE id = ? AND status = 'draft'",
            (now, target_row["id"]),
        )
        conn.execute(
            "UPDATE prompt_templates SET active_version = ?, updated_at = ? WHERE id = ?",
            (target_version, now, template_id),
        )
        _insert_audit(
            conn,
            target_type="prompt_version",
            target_id=str(target_row["id"]),
            action="publish",
            actor_id=actor_id,
            decision="published",
            details={
                "template_id": template_id,
                "version": target_version,
                "previous_active_version": previous_active,
                "template_length": len(str(target_row["template"])),
            },
            target_version=target_version,
        )
        published = _version_row_or_404(conn, template_id, target_version)
    return _decode_version_row(published)


def rollback_prompt_version(
    conn: sqlite3.Connection, template_id: str, version: int, *, actor_id: str
) -> dict[str, Any]:
    """回滚：把历史已发布/已归档版本重新设为当前启用版本（内容不可改，仅状态与指针变化）。"""
    now = now_utc_iso()
    with transaction(conn):
        template_row = _template_row_or_404(conn, template_id)
        target_row = _version_row_or_404(conn, template_id, version)
        current = template_row["active_version"]
        if current is not None and int(current) == version:
            return _decode_version_row(target_row)
        if target_row["status"] == "draft":
            raise ConflictError(
                "AI_PROMPT_VERSION_CONFLICT",
                "Draft prompt versions cannot be rolled back to; publish them first",
            )
        if current is not None:
            conn.execute(
                "UPDATE prompt_versions SET status = 'archived' "
                "WHERE template_id = ? AND version = ? AND status = 'published'",
                (template_id, current),
            )
        conn.execute(
            "UPDATE prompt_versions SET status = 'published' WHERE id = ?", (target_row["id"],)
        )
        if target_row["published_at"] is None:
            conn.execute(
                "UPDATE prompt_versions SET published_at = ? WHERE id = ?",
                (now, target_row["id"]),
            )
        conn.execute(
            "UPDATE prompt_templates SET active_version = ?, updated_at = ? WHERE id = ?",
            (version, now, template_id),
        )
        _insert_audit(
            conn,
            target_type="prompt_version",
            target_id=str(target_row["id"]),
            action="rollback",
            actor_id=actor_id,
            decision="rolled_back",
            details={
                "template_id": template_id,
                "to_version": version,
                "from_version": current,
                "template_length": len(str(target_row["template"])),
            },
            target_version=version,
        )
        reverted = _version_row_or_404(conn, template_id, version)
    return _decode_version_row(reverted)


def test_prompt_version(
    conn: sqlite3.Connection,
    template_id: str,
    version: int | None,
    sample: Mapping[str, Any],
    *,
    actor_id: str,
) -> dict[str, Any]:
    """测试沙盒：mock 渲染 + 估算 token；不联网、不调用 provider、不存样例值。"""
    with transaction(conn):
        template_row = _template_row_or_404(conn, template_id)
        if version is None:
            chosen = template_row["active_version"]
            if chosen is None:
                chosen = template_row["latest_version"]
        else:
            chosen = version
        if chosen is None:
            raise NotFoundError("AI_PROMPT_VERSION_NOT_FOUND", _PROMPT_VERSION_NOT_FOUND_MESSAGE)
        version_row = _version_row_or_404(conn, template_id, int(chosen))
        declared = _json_loads(template_row["variables"], [])
        if not isinstance(declared, list):
            declared = []
        result = render_prompt_mock(str(version_row["template"]), list(declared), sample)
        _insert_audit(
            conn,
            target_type="prompt_version",
            target_id=str(version_row["id"]),
            action="test_mock",
            actor_id=actor_id,
            details={
                "template_id": template_id,
                "version": int(version_row["version"]),
                "supplied": result["supplied_variables"],
                "unresolved": result["unresolved_variables"],
                "extra": result["extra_variables"],
                "estimated_tokens": result["estimated_tokens"],
                "mock": True,
            },
            target_version=int(version_row["version"]),
        )
    return {
        "template_id": template_id,
        "version": int(version_row["version"]),
        "mock": True,
        "network_called": False,
        "rendered": result["rendered"],
        "estimated_tokens": result["estimated_tokens"],
        "variables": result["variables"],
        "supplied_variables": result["supplied_variables"],
        "unresolved_variables": result["unresolved_variables"],
        "extra_variables": result["extra_variables"],
    }


# ---------------------------------------------------------------------------
# 4. MemoryStore（SQLite + FTS5）
# ---------------------------------------------------------------------------

_MEMORY_COLUMNS: str = (
    "m.id, m.owner_account_id, m.scope, m.type, m.content, m.source, m.confidence, m.status, "
    "m.created_at, m.updated_at, m.expires_at, "
    "COALESCE(c.state, 'confirmed') AS confirmation_state, c.confirmed_at AS confirmed_at"
)
_MEMORY_FROM: str = " FROM memories AS m LEFT JOIN memory_confirmations AS c ON c.memory_id = m.id"
_MEMORY_SELECT: str = f"SELECT {_MEMORY_COLUMNS}{_MEMORY_FROM}"
#: 可见范围：本人的账号/会话记忆 + 项目级种子（只读，对所有人可见）。
_MEMORY_VISIBLE: str = "(m.owner_account_id = ? OR (m.scope = 'project' AND m.source = 'baseline'))"
_MEMORY_NOT_FOUND_MESSAGE = "Memory not found"
_MEMORY_READONLY_MESSAGE = "Project seed memories are read-only"
_MEMORY_LIMIT_MESSAGE = "Memory item limit reached for this account"

_MEMORY_SETTINGS_COLUMNS: str = (
    "enabled, provider, auto_extract, require_confirmation, retention_days, max_items, top_k, "
    "inject_token_budget, vector_enabled, embedding_provider_id, sensitive_filter, updated_at"
)
_MEMORY_SETTINGS_SIMPLE: dict[str, str] = {
    "enabled": "enabled",
    "provider": "provider",
    "auto_extract": "auto_extract",
    "require_confirmation": "require_confirmation",
    "retention_days": "retention_days",
    "max_items": "max_items",
    "top_k": "top_k",
    "inject_token_budget": "inject_token_budget",
    "vector_enabled": "vector_enabled",
    "embedding_provider_id": "embedding_provider_id",
}


def _decode_memory_row(row: sqlite3.Row) -> dict[str, Any]:
    readonly = row["scope"] == "project" and row["source"] == "baseline"
    return {
        "id": row["id"],
        "owner_account_id": row["owner_account_id"],
        "scope": row["scope"],
        "type": row["type"],
        "content": row["content"],
        "source": row["source"],
        "confidence": float(row["confidence"]),
        "status": row["status"],
        "confirmation_state": row["confirmation_state"],
        "confirmed_at": row["confirmed_at"],
        "readonly": readonly,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "expires_at": row["expires_at"],
    }


def _memory_row_view_or_404(
    conn: sqlite3.Connection, owner_account_id: str, memory_id: str
) -> sqlite3.Row:
    row = conn.execute(
        f"{_MEMORY_SELECT} WHERE m.id = ? AND {_MEMORY_VISIBLE}",
        (memory_id, owner_account_id),
    ).fetchone()
    if row is None:
        raise NotFoundError("AI_MEMORY_NOT_FOUND", _MEMORY_NOT_FOUND_MESSAGE)
    return row


def _decode_settings_row(row: sqlite3.Row) -> dict[str, Any]:
    filter_values = _json_loads(row["sensitive_filter"], [])
    return {
        "enabled": bool(row["enabled"]),
        "provider": row["provider"],
        "auto_extract": bool(row["auto_extract"]),
        "require_confirmation": bool(row["require_confirmation"]),
        "retention_days": int(row["retention_days"]),
        "max_items": int(row["max_items"]),
        "top_k": int(row["top_k"]),
        "inject_token_budget": int(row["inject_token_budget"]),
        "vector_enabled": bool(row["vector_enabled"]),
        "embedding_provider_id": row["embedding_provider_id"],
        "sensitive_filter": filter_values if isinstance(filter_values, list) else [],
        "updated_at": row["updated_at"],
    }


def _memory_settings_row(conn: sqlite3.Connection) -> sqlite3.Row:
    row = conn.execute(
        f"SELECT {_MEMORY_SETTINGS_COLUMNS} FROM memory_settings WHERE id = 1"
    ).fetchone()
    if row is None:
        raise AppError("INTERNAL_ERROR", "Internal server error")
    return row


def get_memory_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """读取实例级记忆策略（迁移默认行）。"""
    return _decode_settings_row(_memory_settings_row(conn))


def update_memory_settings(
    conn: sqlite3.Connection, payload: Mapping[str, Any], *, actor_id: str
) -> dict[str, Any]:
    """更新实例记忆策略（仅管理员可调用，权限在 API 层校验）。

    MVP 只实现内置 SQLite+FTS5：``provider`` 只接受 ``builtin``、``vector_enabled=true`` 拒绝；
    ``auto_extract`` 作为策略保存，但本版本没有自动提取执行器（见交接说明）。
    """
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", "At least one updatable field must be provided")
    if "provider" in payload and payload["provider"] != "builtin":
        raise UnprocessableError(
            "AI_MEMORY_PROVIDER_UNAVAILABLE",
            "Only the builtin memory provider is available in this build",
        )
    if payload.get("vector_enabled") is True:
        raise UnprocessableError(
            "AI_MEMORY_VECTOR_UNAVAILABLE", "Vector memory search is not available in this build"
        )
    updates: list[str] = []
    values: list[Any] = []
    for field, column in _MEMORY_SETTINGS_SIMPLE.items():
        if field not in payload:
            continue
        value = payload[field]
        if field in ("enabled", "auto_extract", "require_confirmation", "vector_enabled"):
            value = 1 if value else 0
        elif field in ("retention_days", "max_items", "top_k", "inject_token_budget"):
            value = int(value)
        updates.append(f"{column} = ?")
        values.append(value)
    if "sensitive_filter" in payload:
        updates.append("sensitive_filter = ?")
        values.append(_json_dumps(list(payload["sensitive_filter"])))
    now = now_utc_iso()
    with transaction(conn):
        if "embedding_provider_id" in payload and payload["embedding_provider_id"] is not None:
            exists = conn.execute(
                "SELECT 1 FROM ai_providers WHERE id = ?", (payload["embedding_provider_id"],)
            ).fetchone()
            if exists is None:
                raise NotFoundError("AI_PROVIDER_NOT_FOUND", _PROVIDER_NOT_FOUND_MESSAGE)
        updates.append("updated_at = ?")
        values.append(now)
        conn.execute(f"UPDATE memory_settings SET {', '.join(updates)} WHERE id = 1", values)
        _insert_audit(
            conn,
            target_type="other",
            target_id="memory_settings",
            action="update",
            actor_id=actor_id,
            details={"fields": sorted(str(key) for key in payload)},
        )
    return get_memory_settings(conn)


def memory_add(
    conn: sqlite3.Connection,
    owner_account_id: str,
    payload: Mapping[str, Any],
    *,
    actor_id: str,
) -> dict[str, Any]:
    """新增本人记忆；默认写入为 pending，等待 :func:`memory_confirm` 确认后才参与检索。"""
    scope = str(payload.get("scope", "account"))
    source = str(payload.get("source", "user"))
    confidence = float(payload.get("confidence", 0.8))
    expires_at = payload.get("expires_at")
    with transaction(conn):
        settings = _decode_settings_row(_memory_settings_row(conn))
        if not settings["enabled"]:
            raise UnprocessableError("AI_MEMORY_DISABLED", "Memory is disabled for this instance")
        count_row = conn.execute(
            "SELECT COUNT(*) AS total FROM memories WHERE owner_account_id = ? "
            "AND scope IN ('account', 'session')",
            (owner_account_id,),
        ).fetchone()
        if int(count_row["total"]) >= int(settings["max_items"]):
            raise UnprocessableError("AI_MEMORY_LIMIT_REACHED", _MEMORY_LIMIT_MESSAGE)
        confirmed = bool(payload.get("confirm")) or not settings["require_confirmation"]
        state = "confirmed" if confirmed else "pending"
        memory_id = _new_id("mem")
        now = now_utc_iso()
        conn.execute(
            "INSERT INTO memories (id, owner_account_id, scope, type, content, source, confidence, "
            "status, created_at, updated_at, expires_at, embedding) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, NULL)",
            (
                memory_id,
                owner_account_id,
                scope,
                payload["type"],
                payload["content"],
                source,
                confidence,
                now,
                now,
                expires_at,
            ),
        )
        conn.execute(
            "INSERT INTO memory_confirmations (memory_id, state, created_at, confirmed_at) "
            "VALUES (?, ?, ?, ?)",
            (memory_id, state, now, now if confirmed else None),
        )
        _insert_audit(
            conn,
            target_type="memory_item",
            target_id=memory_id,
            action="create",
            actor_id=actor_id,
            details={
                "scope": scope,
                "type": payload["type"],
                "source": source,
                "confirmation_state": state,
            },
        )
        row = _memory_row_view_or_404(conn, owner_account_id, memory_id)
    return _decode_memory_row(row)


def memory_get(conn: sqlite3.Connection, owner_account_id: str, memory_id: str) -> dict[str, Any]:
    """读取本人记忆或项目级只读种子；不存在/非本人 404 ``AI_MEMORY_NOT_FOUND``。"""
    return _decode_memory_row(_memory_row_view_or_404(conn, owner_account_id, memory_id))


def memory_list(
    conn: sqlite3.Connection,
    owner_account_id: str,
    *,
    scope: str | None = None,
    mtype: str | None = None,
    status: str | None = None,
    confirmation: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, int]:
    """列出本人记忆 + 项目级种子（``id`` 升序游标分页），返回 ``(items, next_cursor, total)``。"""
    clauses = [_MEMORY_VISIBLE]
    params: list[Any] = [owner_account_id]
    if scope is not None:
        clauses.append("m.scope = ?")
        params.append(scope)
    if mtype is not None:
        clauses.append("m.type = ?")
        params.append(mtype)
    if status is not None:
        clauses.append("m.status = ?")
        params.append(status)
    if confirmation is not None:
        clauses.append("COALESCE(c.state, 'confirmed') = ?")
        params.append(confirmation)
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n{_MEMORY_FROM} WHERE {' AND '.join(clauses)}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        clauses.append("m.id > ?")
        params.append(cursor)
    sql = f"{_MEMORY_SELECT} WHERE {' AND '.join(clauses)} ORDER BY m.id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_memory_row(row) for row in rows[:limit]]
    next_cursor = items[-1]["id"] if len(rows) > limit and items else None
    return items, next_cursor, total


def memory_confirm(
    conn: sqlite3.Connection, owner_account_id: str, memory_id: str, *, actor_id: str
) -> dict[str, Any]:
    """用户确认一条 pending 记忆；已确认则幂等返回；种子记忆只读拒绝。"""
    with transaction(conn):
        row = _memory_row_view_or_404(conn, owner_account_id, memory_id)
        decoded = _decode_memory_row(row)
        if decoded["readonly"]:
            raise ForbiddenError("AI_MEMORY_READONLY", _MEMORY_READONLY_MESSAGE)
        if decoded["confirmation_state"] == "confirmed":
            return decoded
        now = now_utc_iso()
        conn.execute(
            "INSERT INTO memory_confirmations (memory_id, state, created_at, confirmed_at) "
            "VALUES (?, 'confirmed', ?, ?) "
            "ON CONFLICT(memory_id) DO UPDATE SET state = 'confirmed', "
            "confirmed_at = excluded.confirmed_at",
            (memory_id, now, now),
        )
        _insert_audit(
            conn,
            target_type="memory_item",
            target_id=memory_id,
            action="confirm",
            actor_id=actor_id,
            details={"scope": decoded["scope"], "type": decoded["type"]},
        )
        updated = _memory_row_view_or_404(conn, owner_account_id, memory_id)
    return _decode_memory_row(updated)


def memory_update(
    conn: sqlite3.Connection,
    owner_account_id: str,
    memory_id: str,
    payload: Mapping[str, Any],
    *,
    actor_id: str,
) -> dict[str, Any]:
    """编辑本人记忆（不改确认状态、不改 readonly 种子）；内容变更由触发器同步 FTS。"""
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", "At least one updatable field must be provided")
    updates: list[str] = []
    values: list[Any] = []
    for field, column in (
        ("content", "content"),
        ("type", "type"),
        ("status", "status"),
        ("confidence", "confidence"),
        ("expires_at", "expires_at"),
    ):
        if field in payload:
            value = payload[field]
            if field == "confidence" and value is not None:
                value = float(value)
            updates.append(f"{column} = ?")
            values.append(value)
    with transaction(conn):
        row = _memory_row_view_or_404(conn, owner_account_id, memory_id)
        decoded = _decode_memory_row(row)
        if decoded["readonly"]:
            raise ForbiddenError("AI_MEMORY_READONLY", _MEMORY_READONLY_MESSAGE)
        if not updates:
            return decoded
        now = now_utc_iso()
        updates.append("updated_at = ?")
        values.append(now)
        values.extend([memory_id, owner_account_id])
        conn.execute(
            f"UPDATE memories SET {', '.join(updates)} WHERE id = ? AND owner_account_id = ?",
            values,
        )
        _insert_audit(
            conn,
            target_type="memory_item",
            target_id=memory_id,
            action="update",
            actor_id=actor_id,
            details={
                "fields": sorted(str(key) for key in payload),
                "scope": decoded["scope"],
                "type": decoded["type"],
            },
        )
        updated = _memory_row_view_or_404(conn, owner_account_id, memory_id)
    return _decode_memory_row(updated)


def memory_delete(
    conn: sqlite3.Connection, owner_account_id: str, memory_id: str, *, actor_id: str
) -> None:
    """删除本人记忆并同步清理确认行与 FTS 索引（触发器）；种子/他人记忆拒绝或隐藏。"""
    with transaction(conn):
        row = conn.execute(
            "SELECT id, owner_account_id, scope, source, type FROM memories WHERE id = ?",
            (memory_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("AI_MEMORY_NOT_FOUND", _MEMORY_NOT_FOUND_MESSAGE)
        if row["scope"] == "project" and row["source"] == "baseline":
            raise ForbiddenError("AI_MEMORY_READONLY", _MEMORY_READONLY_MESSAGE)
        if row["owner_account_id"] != owner_account_id:
            raise NotFoundError("AI_MEMORY_NOT_FOUND", _MEMORY_NOT_FOUND_MESSAGE)
        conn.execute("DELETE FROM memory_confirmations WHERE memory_id = ?", (memory_id,))
        conn.execute(
            "DELETE FROM memories WHERE id = ? AND owner_account_id = ?",
            (memory_id, owner_account_id),
        )
        _insert_audit(
            conn,
            target_type="memory_item",
            target_id=memory_id,
            action="delete",
            actor_id=actor_id,
            details={"scope": row["scope"], "type": row["type"]},
        )


def memory_clear(
    conn: sqlite3.Connection, owner_account_id: str, scope: str, *, actor_id: str
) -> int:
    """清空本人账号级/会话级记忆（``scope='all'`` 时两者都清）；不触碰项目级种子。"""
    if scope == "all":
        scope_clause = "scope IN ('account', 'session')"
        params: tuple[object, ...] = (owner_account_id,)
    elif scope == "account":
        scope_clause = "scope = 'account'"
        params = (owner_account_id,)
    elif scope == "session":
        scope_clause = "scope = 'session'"
        params = (owner_account_id,)
    else:
        raise BadRequestError("VALIDATION_ERROR", "Invalid memory scope")
    with transaction(conn):
        conn.execute(
            "DELETE FROM memory_confirmations WHERE memory_id IN "
            f"(SELECT id FROM memories WHERE owner_account_id = ? AND {scope_clause})",
            params,
        )
        cursor = conn.execute(
            f"DELETE FROM memories WHERE owner_account_id = ? AND {scope_clause}", params
        )
        deleted = int(cursor.rowcount) if cursor.rowcount is not None and cursor.rowcount > 0 else 0
        _insert_audit(
            conn,
            target_type="memory_item",
            target_id=owner_account_id,
            action="clear",
            actor_id=actor_id,
            details={"scope": scope, "deleted": deleted},
        )
    return deleted


def memory_export(
    conn: sqlite3.Connection, owner_account_id: str, *, actor_id: str
) -> list[dict[str, Any]]:
    """导出本人全部账号/会话记忆（不含他人、不含只读种子）；审计只记条数。"""
    rows = conn.execute(
        f"{_MEMORY_SELECT} WHERE m.owner_account_id = ? ORDER BY m.id ASC",
        (owner_account_id,),
    ).fetchall()
    items = [_decode_memory_row(row) for row in rows]
    with transaction(conn):
        _insert_audit(
            conn,
            target_type="memory_item",
            target_id=owner_account_id,
            action="export",
            actor_id=actor_id,
            details={"count": len(items)},
        )
    return items


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_like(
    conn: sqlite3.Connection, owner_account_id: str, query: str, limit: int
) -> list[sqlite3.Row]:
    pattern = f"%{_escape_like(query)}%"
    return conn.execute(
        f"{_MEMORY_SELECT} WHERE m.content LIKE ? ESCAPE '\\' AND m.status = 'active' "
        "AND COALESCE(c.state, 'confirmed') = 'confirmed' "
        f"AND {_MEMORY_VISIBLE} ORDER BY m.id ASC LIMIT ?",
        (pattern, owner_account_id, limit),
    ).fetchall()


def _search_fts(
    conn: sqlite3.Connection, owner_account_id: str, query: str, limit: int
) -> list[sqlite3.Row]:
    match = '"' + query.replace('"', '""') + '"'
    return conn.execute(
        f"SELECT {_MEMORY_COLUMNS}, bm25(memories_fts) AS rank "
        "FROM memories_fts JOIN memories AS m ON m.rowid = memories_fts.rowid "
        "LEFT JOIN memory_confirmations AS c ON c.memory_id = m.id "
        "WHERE memories_fts MATCH ? AND m.status = 'active' "
        "AND COALESCE(c.state, 'confirmed') = 'confirmed' "
        f"AND {_MEMORY_VISIBLE} ORDER BY rank, m.id LIMIT ?",
        (match, owner_account_id, limit),
    ).fetchall()


def memory_search(
    conn: sqlite3.Connection, owner_account_id: str, query: str, *, limit: int = 6
) -> list[dict[str, Any]]:
    """检索本人已确认、启用的记忆与项目级种子（FTS5 trigram；短查询回退 LIKE）。

    pending / disabled / expired 不参与检索；不返回他人记忆。
    """
    cleaned = query.strip()
    if not cleaned:
        raise BadRequestError("EMPTY_QUERY", "Search query must not be blank")
    if len(cleaned) < 3:
        rows = _search_like(conn, owner_account_id, cleaned, limit)
    else:
        try:
            rows = _search_fts(conn, owner_account_id, cleaned, limit)
        except sqlite3.OperationalError:
            # FTS5 查询语法/分词边界异常时回退到 LIKE（不把 SQL 错误带出）。
            rows = _search_like(conn, owner_account_id, cleaned, limit)
    return [_decode_memory_row(row) for row in rows]


def memory_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    """记忆健康统计：只含计数与分布，不含任何记忆原文或账号标识。"""

    def grouped(expression: str, alias: str) -> dict[str, int]:
        rows = conn.execute(
            f"SELECT {expression} AS bucket, COUNT(*) AS total FROM memories AS m "
            "LEFT JOIN memory_confirmations AS c ON c.memory_id = m.id "
            f"GROUP BY {expression}"
        ).fetchall()
        return {str(row[alias]): int(row["total"]) for row in rows}

    total = int(conn.execute("SELECT COUNT(*) AS total FROM memories").fetchone()["total"])
    project_seed = int(
        conn.execute(
            "SELECT COUNT(*) AS total FROM memories WHERE scope = 'project' AND source = 'baseline'"
        ).fetchone()["total"]
    )
    owners = int(
        conn.execute(
            "SELECT COUNT(DISTINCT owner_account_id) AS total FROM memories "
            "WHERE owner_account_id IS NOT NULL"
        ).fetchone()["total"]
    )
    return {
        "total_items": total,
        "project_seed_items": project_seed,
        "account_items": total - project_seed,
        "owners_with_items": owners,
        "by_scope": grouped("m.scope", "bucket"),
        "by_status": grouped("m.status", "bucket"),
        "by_confirmation": grouped("COALESCE(c.state, 'confirmed')", "bucket"),
    }


# ---------------------------------------------------------------------------
# 5. 项目级基线的种子记忆物化与实例覆盖
# ---------------------------------------------------------------------------


class SqliteMemoryStore:
    """内置 MemoryStore 适配层（SQLite + FTS5）：契约 2.3 的统一接口。

    默认核心实现，零额外依赖；按 ``owner_account_id`` 隔离。所有方法委托给本模块的
    ``memory_*`` 仓储函数，语义与 HTTP 接口一致：写入默认 pending（实例策略关闭确认时
    除外）、确认后才参与检索、种子只读、编辑/删除同步 FTS。``actor_id`` 省略时用
    ``owner_account_id`` 写审计（用户本人操作）。``backend`` 恒为 ``"builtin"``。
    """

    backend: str = "builtin"

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(
        self,
        owner_account_id: str,
        payload: Mapping[str, Any],
        *,
        actor_id: str | None = None,
    ) -> dict[str, Any]:
        """新增记忆并返回视图（默认 pending，需用户确认）。"""
        return memory_add(
            self._conn, owner_account_id, payload, actor_id=actor_id or owner_account_id
        )

    def get(self, owner_account_id: str, memory_id: str) -> dict[str, Any]:
        """读取本人记忆或只读种子；不存在/非本人 404 ``AI_MEMORY_NOT_FOUND``。"""
        return memory_get(self._conn, owner_account_id, memory_id)

    def search(self, owner_account_id: str, query: str, *, limit: int = 6) -> list[dict[str, Any]]:
        """检索本人已确认且 active 的记忆与项目级种子（FTS5 trigram；短词回退 LIKE）。"""
        return memory_search(self._conn, owner_account_id, query, limit=limit)

    def update(
        self,
        owner_account_id: str,
        memory_id: str,
        patch: Mapping[str, Any],
        *,
        actor_id: str | None = None,
    ) -> dict[str, Any]:
        """编辑本人记忆（种子/他人记忆被拒绝）；内容变更由触发器同步 FTS。"""
        return memory_update(
            self._conn,
            owner_account_id,
            memory_id,
            patch,
            actor_id=actor_id or owner_account_id,
        )

    def delete(self, owner_account_id: str, memory_id: str, *, actor_id: str | None = None) -> None:
        """删除本人记忆并同步移除确认行与 FTS 索引。"""
        memory_delete(
            self._conn, owner_account_id, memory_id, actor_id=actor_id or owner_account_id
        )

    def list(
        self,
        owner_account_id: str,
        *,
        scope: str | None = None,
        mtype: str | None = None,
        status: str | None = None,
        confirmation: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None, int]:
        """列出本人记忆与项目种子（``id`` 升序游标分页），返回 ``(items, next_cursor, total)``。"""
        return memory_list(
            self._conn,
            owner_account_id,
            scope=scope,
            mtype=mtype,
            status=status,
            confirmation=confirmation,
            limit=limit,
            cursor=cursor,
        )

    def clear(
        self, owner_account_id: str, *, scope: str = "all", actor_id: str | None = None
    ) -> int:
        """清空本人账号/会话记忆（不触碰项目种子）；返回删除条数。"""
        return memory_clear(
            self._conn, owner_account_id, scope, actor_id=actor_id or owner_account_id
        )

    def confirm(
        self, owner_account_id: str, memory_id: str, *, actor_id: str | None = None
    ) -> dict[str, Any]:
        """确认本人 pending 记忆（确认后才参与检索）。"""
        return memory_confirm(
            self._conn, owner_account_id, memory_id, actor_id=actor_id or owner_account_id
        )

    def export(self, owner_account_id: str, *, actor_id: str | None = None) -> list[dict[str, Any]]:
        """导出本人全部账号/会话记忆（不含他人与项目种子）。"""
        return memory_export(self._conn, owner_account_id, actor_id=actor_id or owner_account_id)


def sync_baseline_seeds(
    conn: sqlite3.Connection, package: Mapping[str, Any], *, actor_id: str
) -> dict[str, Any]:
    """把基线 ``seed_memories`` 幂等物化为只读项目级记忆（``scope=project``、``source=baseline``）。

    - 种子类型按 :data:`SEED_TYPE_TO_MEMORY_TYPE` 映射到 ``memories.type``；
    - 已存在的种子按新基线更新 type/content（只读、不写 owner、status 恒 active）；
    - 新基线移除的旧种子一并删除（触发器同步 FTS）；
    - 若某 seed id 与已有非基线记忆冲突 → 409 ``AI_BASELINE_SEED_CONFLICT``（不覆盖用户数据）；
    - 写入审计（只含计数与版本，不含种子正文）。
    """
    seeds = list(package["seed_memories"])
    version = str(package["version"])
    now = now_utc_iso()
    inserted = 0
    updated = 0
    unchanged = 0
    removed = 0
    with transaction(conn):
        existing_rows = conn.execute(
            "SELECT id, type, content, source, scope, status FROM memories "
            "WHERE scope = 'project' OR source = 'baseline'"
        ).fetchall()
        existing = {str(row["id"]): row for row in existing_rows}
        # 种子 id 可能撞上用户的账号/会话记忆（不在上面的查询范围里）：
        # 预先取出这些行，命中即 409 冲突，绝不覆盖用户数据。
        for seed in seeds:
            seed_id = str(seed["id"])
            if seed_id in existing:
                continue
            colliding = conn.execute(
                "SELECT id, type, content, source, scope, status FROM memories WHERE id = ?",
                (seed_id,),
            ).fetchone()
            if colliding is not None:
                existing[seed_id] = colliding
        seed_ids: set[str] = set()
        for seed in seeds:
            seed_id = str(seed["id"])
            seed_ids.add(seed_id)
            memory_type = SEED_TYPE_TO_MEMORY_TYPE[str(seed["type"])]
            content = str(seed["content"])
            current = existing.get(seed_id)
            if current is None:
                conn.execute(
                    "INSERT INTO memories (id, owner_account_id, scope, type, content, source, "
                    "confidence, status, created_at, updated_at, expires_at, embedding) "
                    "VALUES (?, NULL, 'project', ?, ?, 'baseline', 1.0, 'active', ?, ?, "
                    "NULL, NULL)",
                    (seed_id, memory_type, content, now, now),
                )
                inserted += 1
            elif current["scope"] != "project" or current["source"] != "baseline":
                raise ConflictError(
                    "AI_BASELINE_SEED_CONFLICT",
                    "A baseline seed id conflicts with an existing memory",
                )
            elif (
                current["type"] != memory_type
                or current["content"] != content
                or current["status"] != "active"
            ):
                conn.execute(
                    "UPDATE memories SET type = ?, content = ?, status = 'active', "
                    "confidence = 1.0, updated_at = ? WHERE id = ? AND scope = 'project' "
                    "AND source = 'baseline'",
                    (memory_type, content, now, seed_id),
                )
                updated += 1
            else:
                unchanged += 1
        for existing_id, existing_row in existing.items():
            if (
                existing_row["scope"] == "project"
                and existing_row["source"] == "baseline"
                and existing_id not in seed_ids
            ):
                conn.execute("DELETE FROM memory_confirmations WHERE memory_id = ?", (existing_id,))
                conn.execute(
                    "DELETE FROM memories WHERE id = ? AND scope = 'project' "
                    "AND source = 'baseline'",
                    (existing_id,),
                )
                removed += 1
        _insert_audit(
            conn,
            target_type="ai_baseline_package",
            target_id=version,
            action="load_seeds",
            actor_id=actor_id,
            decision="approved",
            details={
                "inserted": inserted,
                "updated": updated,
                "unchanged": unchanged,
                "removed": removed,
            },
        )
    return {
        "version": version,
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "removed": removed,
    }


def ensure_bundled_baseline_seeded(
    conn: sqlite3.Connection, *, actor_id: str, env: Mapping[str, str] | None = None
) -> None:
    """懒加载：库中尚无项目级种子记忆时，把内置基线种子幂等物化一次。

    种子同步失败不阻塞记忆接口（版权/校验问题由管理员显式加载接口暴露）。
    """
    existing = conn.execute(
        "SELECT 1 FROM memories WHERE scope = 'project' AND source = 'baseline' LIMIT 1"
    ).fetchone()
    if existing is not None:
        return
    try:
        loaded = load_bundled_baseline(env=env)
        sync_baseline_seeds(conn, loaded.to_dict(), actor_id=actor_id)
    except (BaselineError, AppError, sqlite3.Error):
        return


def load_bundled_baseline_seeds(
    conn: sqlite3.Connection, *, actor_id: str, env: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """显式加载内置项目级基线并把种子记忆同步进 ``memories``（管理员接口用）。"""
    try:
        loaded = load_bundled_baseline(env=env)
    except BaselineError as exc:
        status_message = exc.message
        raise UnprocessableError(exc.code, status_message) from None
    return sync_baseline_seeds(conn, loaded.to_dict(), actor_id=actor_id)


def get_baseline_overrides(conn: sqlite3.Connection) -> dict[str, Any]:
    """读取本实例对项目级基线的白名单覆盖（未合并，不回写项目级）。"""
    row = conn.execute("SELECT payload FROM ai_baseline_overrides WHERE id = 1").fetchone()
    if row is None:
        return {}
    payload = _json_loads(row["payload"], {})
    return payload if isinstance(payload, dict) else {}


def set_baseline_overrides(
    conn: sqlite3.Connection,
    overrides: Mapping[str, Any],
    *,
    actor_id: str,
    baseline_version: str,
) -> dict[str, Any]:
    """更新实例覆盖（仅白名单键）；安全红线/种子记忆等一律 422 拒绝。"""
    try:
        payload = validate_baseline_overrides(dict(overrides))
    except BaselineError as exc:
        raise UnprocessableError(exc.code, exc.message) from None
    now = now_utc_iso()
    with transaction(conn):
        conn.execute(
            "INSERT INTO ai_baseline_overrides (id, payload, updated_by, updated_at) "
            "VALUES (1, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, "
            "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
            (_json_dumps(payload), actor_id, now),
        )
        _insert_audit(
            conn,
            target_type="ai_baseline_package",
            target_id=baseline_version,
            action="set_overrides",
            actor_id=actor_id,
            decision="approved",
            details={
                "keys": sorted(payload.keys()),
                "editable_keys": list(BASELINE_OVERRIDE_WHITELIST),
            },
        )
    return payload
