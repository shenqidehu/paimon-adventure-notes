"""评分细则（rubrics）仓储层：只读查询、全参数化 SQL 与 id 升序游标分页。

列清单 :data:`RUBRIC_COLUMNS`（10 列）与 ``0002_business_core`` 迁移建出的 ``rubrics``
表列顺序一致；JSON 列（``scoring_points``/``basis_sources``/``ai_info``）读取时反序列化为
Python 对象（``question_id`` 可为 SQL NULL，保持 ``None``）。过滤片段只由固定白名单列名
（:data:`RUBRIC_FILTER_COLUMNS`）生成，值一律通过 ``?`` 绑定。

本模块只提供读查询（:func:`get_rubric`、:func:`list_rubrics`），不写库、不开启事务；
写入由 q1-content-v1 内容补全包导入器负责，审核流转走把关台。
"""

from __future__ import annotations

import json
import sqlite3

#: ``rubrics`` 表的全部列，顺序与 ``0002_business_core.up.sql`` 一致（10 列）。
RUBRIC_COLUMNS: tuple[str, ...] = (
    "id",
    "question_id",
    "scoring_points",
    "total_points",
    "basis_sources",
    "status",
    "version",
    "ai_info",
    "created_at",
    "updated_at",
)

#: 列表查询允许的过滤列（白名单；SQL 片段只由这些固定列名生成）。
RUBRIC_FILTER_COLUMNS: tuple[str, ...] = ("question_id", "status")

#: 以 TEXT 存储 JSON、读出时反序列化的列。
_RUBRIC_JSON_COLUMNS: frozenset[str] = frozenset({"scoring_points", "basis_sources", "ai_info"})

_RUBRIC_COLUMN_LIST: str = ", ".join(RUBRIC_COLUMNS)
_SELECT_RUBRIC_SQL: str = f"SELECT {_RUBRIC_COLUMN_LIST} FROM rubrics"


def _decode_row(row: sqlite3.Row) -> dict[str, object]:
    """把评分细则行转换为字典：JSON 列解析为 Python 对象（``question_id`` 为 NULL 时保持 None）。"""
    item: dict[str, object] = {column: row[column] for column in RUBRIC_COLUMNS}
    for column in _RUBRIC_JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    return item


def get_rubric(conn: sqlite3.Connection, rubric_id: str) -> dict[str, object] | None:
    """按 ID 读取评分细则；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_RUBRIC_SQL} WHERE id = ?", (rubric_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def list_rubrics(
    conn: sqlite3.Connection,
    *,
    question_id: str | None = None,
    status: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出评分细则（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    过滤条件（均取精确匹配，多个条件同时给出时取交集）：

    - ``question_id``：``question_id = ?``；None 不过滤。
    - ``status``：``status = ?``；None 不过滤（枚举合法性由 API 层 Query 校验）。
    - ``cursor``：上一页返回的 ``next_cursor``（上一页最后一项的 ``id``），下一页取
      ``id > cursor``；None 表示第一页。
    - ``limit``：每页条数，必须 >= 1；SQL 取 ``LIMIT limit + 1`` 判断是否还有下一页，
      只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``，末页为 ``None``。

    参数:
        conn: SQLite 连接（只读查询，不开启事务、不写库）。
        question_id: 按题目 ID 精确过滤；None 不过滤。
        status: 按审核状态精确过滤；None 不过滤。
        limit: 每页条数，必须 >= 1。
        cursor: 可选游标（上一页最后一项的 id）。

    返回:
        ``(items, next_cursor, total)``；无匹配项时为 ``([], None, 0)``；``total`` 为满足
        过滤条件的总条数（``COUNT(*)``，不受 ``cursor``/``limit`` 影响）。

    异常:
        ``ValueError``：``limit`` 小于 1。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filter_values: dict[str, str | None] = {"question_id": question_id, "status": status}
    filters: list[str] = []
    params: list[object] = []
    for column in RUBRIC_FILTER_COLUMNS:
        value = filter_values[column]
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(f"SELECT COUNT(*) AS n FROM rubrics{count_where}", params).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_RUBRIC_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


__all__ = [
    "RUBRIC_COLUMNS",
    "RUBRIC_FILTER_COLUMNS",
    "get_rubric",
    "list_rubrics",
]
