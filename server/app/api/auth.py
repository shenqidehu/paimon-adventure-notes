"""账户/会话 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST /auth/register    201          注册本地用户（首个用户为 admin，其后为 member）
    POST /auth/login       200 / 401    登录并签发 Bearer 会话令牌
    POST /auth/logout      204 / 401    撤销当前 Bearer 会话（无响应体）
    GET  /auth/me          200 / 401    获取当前登录用户

密码哈希、令牌摘要、会话签发/解析/撤销与事务都在 :mod:`app.repositories.auth` 与
:mod:`app.auth`；本模块只做请求模型校验、身份依赖、响应模型转换与会话有效期读取。
错误响应统一 ``{"error": {"code", "message", "details"}}``；登录失败统一 401
``INVALID_CREDENTIALS``（不区分“用户不存在”与“密码错误”），认证失败统一 401
``UNAUTHENTICATED``。任何响应都不包含 ``password_hash``/``token_hash``。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.auth import extract_bearer_token
from app.config import Settings
from app.deps import get_current_user, get_db
from app.errors import UnauthorizedError
from app.repositories import auth as repo
from app.schemas.auth import LoginRequest, RegisterRequest, SessionOut, UserOut

router = APIRouter(tags=["auth"])

_INVALID_CREDENTIALS_MESSAGE = "Invalid username or password"
_UNAUTHENTICATED_MESSAGE = "Authentication required"


def _session_ttl_hours(request: Request) -> int:
    """从应用配置读取会话有效期（小时）；配置缺失或类型不符时抛 ``RuntimeError``。"""
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise RuntimeError("服务端配置尚未初始化")
    return settings.session_ttl_hours


@router.post("/auth/register", status_code=201, response_model=UserOut, summary="注册本地用户")
def register(
    body: RegisterRequest,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> UserOut:
    """注册本地用户（201 ``UserOut``）。

    请求体：``username``（3..64，正则 ``^[A-Za-z0-9_.-]+$``）、``password``（8..128）、
    可选 ``display_name``（≤100）。首个注册用户获得 ``role="admin"``，其后为
    ``role="member"``；用户名重复返回 409 ``USERNAME_TAKEN``；非法请求体返回 422
    ``VALIDATION_ERROR``。响应只含 ``UserOut`` 五字段，绝不返回密码或哈希。
    """
    row = repo.register_user(
        db,
        username=body.username,
        password=body.password,
        display_name=body.display_name,
    )
    return UserOut.model_validate(row)


@router.post("/auth/login", response_model=SessionOut, summary="登录并签发 Bearer 会话")
def login(
    body: LoginRequest,
    request: Request,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> SessionOut:
    """校验用户名与密码并签发会话（200 ``SessionOut``）。

    成功时明文 ``token`` 只在本次响应中出现一次，数据库只保存其 SHA-256 摘要；
    ``expires_at = now + settings.session_ttl_hours``（UTC 毫秒字符串）。用户名不存在
    或密码错误统一返回 401 ``INVALID_CREDENTIALS``（相同文案，不区分原因，也不创建会话）。
    """
    user = repo.authenticate_user(db, body.username, body.password)
    if user is None:
        raise UnauthorizedError("INVALID_CREDENTIALS", _INVALID_CREDENTIALS_MESSAGE)
    session = repo.create_session(db, str(user["id"]), _session_ttl_hours(request))
    return SessionOut.model_validate(session)


@router.post("/auth/logout", status_code=204, summary="退出登录（撤销当前会话）")
def logout(
    request: Request,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> Response:
    """撤销当前 Bearer 令牌对应的会话（204，无响应体）。

    需要有效的 ``Authorization: Bearer <token>``（由 :func:`app.deps.get_current_user`
    校验，失败 401 ``UNAUTHENTICATED``）。只撤销当前这一个令牌，同一用户的其他会话
    不受影响；撤销后该令牌访问任何需要认证的路由都会 401。``user`` 依赖仅用于强制
    认证，本身不参与撤销逻辑。
    """
    del user
    token = extract_bearer_token(request.headers.get("authorization"))
    if token is None:  # pragma: no cover - get_current_user 已保证 Bearer 格式合法
        raise UnauthorizedError("UNAUTHENTICATED", _UNAUTHENTICATED_MESSAGE)
    repo.revoke_session(db, token)
    return Response(status_code=204)


@router.get("/auth/me", response_model=UserOut, summary="获取当前登录用户")
def me(user: Annotated[dict[str, object], Depends(get_current_user)]) -> UserOut:
    """返回当前 Bearer 令牌对应的用户（200 ``UserOut``）；无效凭证 401 ``UNAUTHENTICATED``。"""
    return UserOut.model_validate(user)


__all__ = ["router"]
