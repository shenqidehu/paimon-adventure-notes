"""FastAPI 依赖：每请求一个 SQLite 连接（懒迁移，请求结束关闭）与 Bearer 会话认证。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from app.auth import extract_bearer_token
from app.config import Settings
from app.db import apply_migrations, connect
from app.errors import UnauthorizedError
from app.repositories.auth import resolve_session


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    """为使用数据库的路由建立连接、按需应用迁移，并在请求结束后关闭连接。

    配置取自 ``request.app.state.settings``（由 ``create_app()`` 绑定）；缺失或类型
    不符时抛 ``RuntimeError``。每次请求调用 :func:`app.db.connect` 建立连接，并在
    产出连接前调用幂等的 :func:`app.db.apply_migrations`（迁移失败时
    ``MigrationError`` 原样抛出，连接仍会被关闭）。

    只有依赖本函数的数据库路由才会触发连接与迁移；``health``/``capabilities``
    不依赖它，因此启动或这些请求不会在磁盘上创建数据库文件。

    参数:
        request: 当前请求，用于读取 ``app.state.settings``。

    产出:
        已配置且已迁移完成的 ``sqlite3.Connection``；请求结束时在 ``finally`` 中关闭。

    异常:
        ``RuntimeError``：应用未绑定 ``Settings``。
        ``MigrationError``：迁移注册表非法或迁移执行失败。
    """
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise RuntimeError("服务端配置尚未初始化")
    conn = connect(settings.db_path)
    try:
        apply_migrations(conn)
        yield conn
    finally:
        conn.close()


#: 未认证统一文案（缺失/格式错误/未知/已撤销/已过期的 Bearer 凭证都用它，不区分原因）。
_UNAUTHENTICATED_MESSAGE = "Authentication required"


def get_current_user(
    request: Request,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> dict[str, object]:
    """认证依赖：解析 ``Authorization: Bearer <token>`` 并返回当前登录用户。

    规则：scheme ``Bearer`` 大小写不敏感；token 去除首尾空白；缺失、非 Bearer、
    空白/伪造/已撤销/已过期令牌一律抛 :class:`app.errors.UnauthorizedError`
    （401 ``UNAUTHENTICATED``，``details={}``，不回显 token 或请求头原文）。
    解析与校验委托 :func:`app.auth.extract_bearer_token` 与
    :func:`app.repositories.auth.resolve_session`；数据库连接复用 :func:`get_db`
    （FastAPI 依赖缓存保证同一请求内只建立一次连接）。

    参数:
        request: 当前请求，用于读取 ``Authorization`` 头。
        db: 每请求一个的 SQLite 连接（``Annotated[..., Depends(get_db)]``，与仓库其余
            路由同风格；直接调用时传 ``sqlite3.Connection`` 即可）。

    返回:
        ``{"id", "username", "role", "display_name", "created_at"}``。

    异常:
        :class:`app.errors.UnauthorizedError`：认证失败（401 ``UNAUTHENTICATED``）。
    """
    token = extract_bearer_token(request.headers.get("authorization"))
    if token is None:
        raise UnauthorizedError("UNAUTHENTICATED", _UNAUTHENTICATED_MESSAGE)
    user = resolve_session(db, token)
    if user is None:
        raise UnauthorizedError("UNAUTHENTICATED", _UNAUTHENTICATED_MESSAGE)
    return user


def get_optional_user(
    request: Request,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> dict[str, object] | None:
    """可选认证依赖：带有效 Bearer 会话时返回当前用户，否则返回 ``None``（不抛 401）。

    用于「公开读 + 登录后按身份扩展可见范围」的接口（例如新题型：匿名也能读公开状态，
    创建者本人可读自己的草稿，管理员可读全部）。缺失 ``Authorization``、非 Bearer、
    空白/伪造/已撤销/已过期的令牌一律视为匿名（不区分原因，也不回显令牌）；
    读接口不因无效凭证报错。写接口仍必须使用 :func:`get_current_user`。
    """
    token = extract_bearer_token(request.headers.get("authorization"))
    if token is None:
        return None
    return resolve_session(db, token)
