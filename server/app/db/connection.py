"""SQLite 连接工厂。

本模块只负责建立连接并设置通用 PRAGMA，不定义任何业务表；业务表由
``app.db.migrations`` 读取的 SQL 迁移脚本创建。
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

MEMORY_DB = ":memory:"
DEFAULT_BUSY_TIMEOUT_MS = 5000


def connect(path: str | os.PathLike[str]) -> sqlite3.Connection:
    """建立并配置一个 SQLite 连接。

    参数:
        path: 数据库文件路径。传入 ``":memory:"`` 时创建内存数据库，不在文件系统
            上创建目录或文件。

    返回:
        配置完成的 ``sqlite3.Connection``：

        - 文件路径的父目录不存在时先递归创建；
        - 执行 ``PRAGMA busy_timeout = 5000``、``PRAGMA journal_mode = WAL``、
          ``PRAGMA foreign_keys = ON``（内存数据库的 journal_mode 保持 ``memory``）；
        - ``row_factory = sqlite3.Row``，查询结果为可按列名访问的行对象；
        - 连接处于自动提交模式（``isolation_level = None``），需要事务时由调用方
          显式执行 ``BEGIN IMMEDIATE`` / ``COMMIT`` / ``ROLLBACK``。

    异常:
        ``OSError``：父目录无法创建；``sqlite3.Error``：连接或 PRAGMA 设置失败。
        初始化失败时会关闭已打开的连接后再抛出。
    """
    db_path = os.fspath(path)
    if db_path != MEMORY_DB:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        conn.execute(f"PRAGMA busy_timeout = {DEFAULT_BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
    except Exception:
        conn.close()
        raise
    return conn
