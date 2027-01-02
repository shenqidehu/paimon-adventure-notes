"""题型卡（question_types）仓储层：只读查询、全参数化 SQL 与 id 升序游标分页。

列清单 :data:`QUESTION_TYPE_COLUMNS`（19 列）与 ``0002_business_core`` 迁移建出的
``question_types`` 表列顺序一致；JSON 列（``applicable_forms``/``knowledge_points``/
``thinking_methods``/``question_signals``/``similarity_points``/``solution_flow``/
``pitfalls_and_norms``/``difficulty_range``/``typical_question_ids``/``sources``/
``ai_info``）读取时反序列化为 Python 对象。过滤片段只由固定白名单列名
（:data:`QUESTION_TYPE_FILTER_COLUMNS`）生成，值一律通过 ``?`` 绑定。

本模块只提供读查询（:func:`get_question_type`、:func:`list_question_types`），不写库、
不开启事务；写入由 q1-content-v1 内容补全包导入器负责，审核流转走把关台。
"""

from __future__ import annotations

import json
import sqlite3

#: ``question_types`` 表的全部列，顺序与 ``0002_business_core.up.sql`` 一致（19 列）。
QUESTION_TYPE_COLUMNS: tuple[str, ...] = (
    "id",
    "name",
    "subject",
    "applicable_forms",
    "knowledge_points",
    "thinking_methods",
    "question_signals",
    "similarity_points",
    "solution_flow",
    "pitfalls_and_norms",
    "difficulty_range",
    "exam_frequency",
    "typical_question_ids",
    "status",
    "version",
    "sources",
    "ai_info",
    "created_at",
    "updated_at",
)

#: 列表查询允许的过滤列（白名单；SQL 片段只由这些固定列名生成）。
QUESTION_TYPE_FILTER_COLUMNS: tuple[str, ...] = ("status",)

#: 以 TEXT 存储 JSON、读出时反序列化的列。
_QUESTION_TYPE_JSON_COLUMNS: frozenset[str] = frozenset(
    {
        "applicable_forms",
        "knowledge_points",
        "thinking_methods",
        "question_signals",
        "similarity_points",
        "solution_flow",
        "pitfalls_and_norms",
        "difficulty_range",
        "typical_question_ids",
        "sources",
        "ai_info",
    }
)

_QUESTION_TYPE_COLUMN_LIST: str = ", ".join(QUESTION_TYPE_COLUMNS)
_SELECT_QUESTION_TYPE_SQL: str = f"SELECT {_QUESTION_TYPE_COLUMN_LIST} FROM question_types"


def _decode_row(row: sqlite3.Row) -> dict[str, object]:
    """把题型卡行转换为字典：JSON 列解析为 Python 对象。"""
    item: dict[str, object] = {column: row[column] for column in QUESTION_TYPE_COLUMNS}
    for column in _QUESTION_TYPE_JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    return item


def get_question_type(conn: sqlite3.Connection, question_type_id: str) -> dict[str, object] | None:
    """按 ID 读取题型卡；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_QUESTION_TYPE_SQL} WHERE id = ?", (question_type_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def list_question_types(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出题型卡（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    过滤条件（均取精确匹配，多个条件同时给出时取交集）：

    - ``status``：``status = ?``；None 不过滤（枚举合法性由 API 层 Query 校验）。
    - ``cursor``：上一页返回的 ``next_cursor``（上一页最后一项的 ``id``），下一页取
      ``id > cursor``；None 表示第一页。
    - ``limit``：每页条数，必须 >= 1；SQL 取 ``LIMIT limit + 1`` 判断是否还有下一页，
      只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``，末页为 ``None``。

    参数:
        conn: SQLite 连接（只读查询，不开启事务、不写库）。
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
    filter_values: dict[str, str | None] = {"status": status}
    filters: list[str] = []
    params: list[object] = []
    for column in QUESTION_TYPE_FILTER_COLUMNS:
        value = filter_values[column]
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM question_types{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_QUESTION_TYPE_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


__all__ = [
    "QUESTION_TYPE_COLUMNS",
    "QUESTION_TYPE_FILTER_COLUMNS",
    "get_question_type",
    "list_question_types",
]
