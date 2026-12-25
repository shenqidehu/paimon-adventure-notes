"""FastAPI 依赖：每请求一个 SQLite 连接（懒迁移，请求结束关闭）。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from fastapi import Request

from app.config import Settings
from app.db import apply_migrations, connect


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
