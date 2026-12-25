"""显式事务上下文管理器，与 :func:`app.db.connect` 的自动提交模式配套。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """在 ``BEGIN IMMEDIATE`` 写事务中执行一段数据库操作。

    :func:`app.db.connect` 返回的连接 ``isolation_level=None``（自动提交），
    不会隐式开启事务；需要原子写入的仓储函数用本上下文管理器显式开启。
    进入时若连接已处于事务中则抛 ``RuntimeError``（不允许嵌套，也不接管调用方
    的事务）。块正常结束时 ``COMMIT``；块内抛出任何异常（含 ``BaseException``）
    时，若连接仍在事务中则 ``ROLLBACK`` 后原样重新抛出原始异常。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接。

    产出:
        同一个连接对象，供调用方在块内执行参数化 SQL。

    异常:
        ``RuntimeError``：连接已有未结束的事务。
        ``sqlite3.Error``：``BEGIN IMMEDIATE`` 或 ``COMMIT`` 失败。
    """
    if conn.in_transaction:
        raise RuntimeError("连接已有未结束的事务；transaction() 不支持嵌套或接管外部事务")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                # 回滚只用于清理失败事务，不掩盖触发回滚的原始异常。
                pass
        raise
