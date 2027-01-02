"""出处簿（sources）仓储层：参数化 SQL、显式事务与 JSON 列编解码。

本模块只依赖 ``sqlite3.Connection``，不依赖 FastAPI；所有写操作都在
:func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE`` 事务内完成。
列清单 :data:`SOURCE_COLUMNS` 与 ``0002_business_core`` 的 ``sources`` 表一致。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from app.db.transaction import transaction

#: ``sources`` 表的全部列，顺序与 ``0002_business_core.up.sql`` 一致。
SOURCE_COLUMNS: tuple[str, ...] = (
    "id",
    "level",
    "source_type",
    "name",
    "version",
    "locator",
    "url",
    "retrieved_at",
    "entered_by",
    "reviewed_by",
    "status",
    "verification_records",
    "license_note",
    "usage_scope",
    "ai_info",
    "created_at",
    "updated_at",
)

#: 在 SQLite 中以 TEXT 存储 JSON、读出时反序列化、写入时序列化的列。
_JSON_COLUMNS: frozenset[str] = frozenset({"locator", "verification_records", "ai_info"})

#: PATCH 允许更新的列（白名单；SQL 的 SET 片段只从这些固定列名生成）。
_UPDATABLE_COLUMNS: tuple[str, ...] = (
    "name",
    "version",
    "level",
    "source_type",
    "locator",
    "url",
    "retrieved_at",
    "reviewed_by",
    "status",
    "license_note",
    "usage_scope",
    "ai_info",
)

_COLUMN_LIST: str = ", ".join(SOURCE_COLUMNS)
_PLACEHOLDERS: str = ", ".join("?" for _ in SOURCE_COLUMNS)
_SELECT_SQL: str = f"SELECT {_COLUMN_LIST} FROM sources"


def new_source_id() -> str:
    """生成不可猜测的出处条目 ID：``src_`` 加 32 位小写十六进制。"""
    return f"src_{uuid.uuid4().hex}"


def now_utc_iso() -> str:
    """返回当前 UTC 时间，ISO 8601 毫秒精度（如 ``2026-12-27T01:23:45.678+00:00``）。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _json_dump(value: object, column: str) -> str:
    """把 JSON 列的值序列化为文本（``ensure_ascii=False`` 保留中文，不转成 ``\\uXXXX``）。"""
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"列 {column} 的值无法序列化为 JSON") from exc


def _decode_row(row: sqlite3.Row) -> dict[str, object]:
    """把数据库行转换为字典，并把 JSON 列解析回 Python 对象。"""
    item: dict[str, object] = {column: row[column] for column in SOURCE_COLUMNS}
    for column in _JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    return item


def create_source(conn: sqlite3.Connection, data: dict[str, object]) -> dict[str, object]:
    """在显式事务内新建一条出处条目并回读完整行。

    初始状态固定为 ``status='draft'``、``reviewed_by=NULL``、
    ``verification_records=[]``；``created_at`` 与 ``updated_at`` 取同一 UTC 毫秒时刻。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已通过校验的创建字段：``level``、``source_type``、``name``、``version``、
            ``locator``（JSON 对象）、``url``、``retrieved_at``（UTC ISO 字符串或 None）、
            ``entered_by``、``license_note``、``usage_scope``、``ai_info``（JSON 对象）。

    返回:
        完整的行字典（``locator``/``verification_records``/``ai_info`` 已反序列化）。
    """
    source_id = new_source_id()
    now = now_utc_iso()
    values = (
        source_id,
        data["level"],
        data["source_type"],
        data["name"],
        data.get("version"),
        _json_dump(data["locator"], "locator"),
        data.get("url"),
        data.get("retrieved_at"),
        data["entered_by"],
        None,
        "draft",
        "[]",
        data.get("license_note"),
        data["usage_scope"],
        _json_dump(data["ai_info"], "ai_info"),
        now,
        now,
    )
    with transaction(conn):
        conn.execute(
            f"INSERT INTO sources ({_COLUMN_LIST}) VALUES ({_PLACEHOLDERS})",
            values,
        )
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (source_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的出处条目回读失败")
    return _decode_row(row)


def get_source(conn: sqlite3.Connection, source_id: str) -> dict[str, object] | None:
    """按 ID 读取一条出处条目；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (source_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def list_sources(
    conn: sqlite3.Connection,
    *,
    level: str | None = None,
    status: str | None = None,
    source_type: str | None = None,
    usage_scope: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出出处条目（``id`` 升序，游标分页），返回 ``(items, next_cursor, total)``。

    过滤片段只由固定白名单列名生成，值一律通过 ``?`` 绑定。``cursor`` 为上一页
    返回的最后一项 ID，下一页取 ``id > cursor``；``LIMIT limit + 1`` 用于判断是否
    还有下一页。只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``，否则
    为 ``None``。

    参数:
        conn: SQLite 连接。
        level: 按来源等级过滤；None 不过滤。
        status: 按审核状态过滤；None 不过滤。
        source_type: 按来源类型过滤；None 不过滤。
        usage_scope: 按使用范围过滤；None 不过滤。
        limit: 每页条数，必须 >= 1。
        cursor: 可选游标（上一页最后一项的 id）。

    返回:
        ``(items, next_cursor, total)``；无匹配项时为 ``([], None, 0)``；``total`` 为满足
        过滤条件的总条数（不受 ``cursor``/``limit`` 影响）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (
        ("level", level),
        ("status", status),
        ("source_type", source_type),
        ("usage_scope", usage_scope),
    ):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(f"SELECT COUNT(*) AS n FROM sources{count_where}", params).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


def _build_update_assignments(patch: dict[str, object]) -> tuple[str, list[object]]:
    """校验 ``patch`` 并生成 UPDATE 的 SET 片段与对应参数列表。

    ``patch`` 必须非空且键全部属于 :data:`_UPDATABLE_COLUMNS`；SET 片段只由白名单
    列名生成，值放进参数列表。JSON 列（``locator``/``ai_info``）在写入前序列化。

    异常:
        ``ValueError``：``patch`` 为空或含白名单之外的列。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    assignments: list[str] = []
    values: list[object] = []
    for column in _UPDATABLE_COLUMNS:
        if column not in patch:
            continue
        value = patch[column]
        if column in _JSON_COLUMNS:
            value = _json_dump(value, column)
        assignments.append(f"{column} = ?")
        values.append(value)
    return ", ".join(assignments), values


def _update_source_in_transaction(
    conn: sqlite3.Connection,
    source_id: str,
    patch: dict[str, object],
    *,
    check: Callable[[dict[str, object]], None] | None,
) -> dict[str, object] | None:
    """PATCH 的公共实现：在单个 ``BEGIN IMMEDIATE`` 事务内读取、可选校验、更新并回读。

    事务内先按主键读取**当前完整行**；条目不存在时返回 ``None``（不调用 ``check``、不更新）。
    ``check`` 非空时以“当前行 + patch”合并后的完整字段字典调用它；``check`` 抛出的任何
    异常都会传播到 :func:`app.db.transaction.transaction`，使整个事务回滚、数据不变，然后
    原样重新抛出。校验通过后在同一事务内刷新 ``updated_at``、执行白名单列 UPDATE 并回读。
    """
    set_clause, values = _build_update_assignments(patch)
    with transaction(conn):
        current = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (source_id,)).fetchone()
        if current is None:
            return None
        if check is not None:
            existing = _decode_row(current)
            check({**existing, **patch})
        now = now_utc_iso()
        conn.execute(
            f"UPDATE sources SET {set_clause}, updated_at = ? WHERE id = ?",
            (*values, now, source_id),
        )
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (source_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def update_source(
    conn: sqlite3.Connection, source_id: str, patch: dict[str, object]
) -> dict[str, object] | None:
    """在显式事务内部分更新出处条目并回读整行（不做业务校验）。

    ``patch`` 的键必须属于可更新列白名单且非空；``SET`` 片段只由白名单列名生成，
    值一律参数化。事务内先确认条目存在（不存在返回 ``None``、不执行 UPDATE），
    再刷新 ``updated_at``、执行 UPDATE 并回读。JSON 列（``locator``/``ai_info``）
    在写入前序列化。

    本函数只保证单条 UPDATE 与存在性检查在同一事务内，不评估许可等业务规则；要求
    “读取现有行 → 合并 → 校验 → 更新”在并发写之间保持原子时，使用
    :func:`update_source_checked`。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        source_id: 出处条目 ID。
        patch: 已由上层过滤的更新字段（仅含要修改的列；None 表示清空可空列）。

    返回:
        更新后的完整行字典；条目不存在时为 ``None``。

    异常:
        ``ValueError``：``patch`` 为空或含白名单之外的列。
    """
    return _update_source_in_transaction(conn, source_id, patch, check=None)


def update_source_checked(
    conn: sqlite3.Connection,
    source_id: str,
    patch: dict[str, object],
    check: Callable[[dict[str, object]], None],
) -> dict[str, object] | None:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“读取 → 合并 → 校验 → 更新 → 回读”。

    与 :func:`update_source` 不同，本函数在同一写事务内重新读取条目当前完整行，与
    ``patch`` 合并成 ``merged``，再调用 ``check(merged)`` 执行许可等业务校验。
    ``check`` 抛出的任何异常（例如 :class:`app.errors.UnprocessableError`）都会让整个
    事务回滚、数据保持不变，然后原样传播。因此并发的 PATCH 不会出现“基于旧快照校验
    通过、却按另一请求已修改后的状态写入”的交错结果。

    ``BEGIN IMMEDIATE`` 在事务开始时取得写锁，其他连接在提交前不能修改该行；校验看到的
    是最新的已提交状态。条目不存在时不调用 ``check``，直接返回 ``None``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        source_id: 出处条目 ID。
        patch: 已由上层过滤的更新字段（仅含要修改的列；None 表示清空可空列）。
        check: 校验回调，接收“表中当前行 + patch”合并后的完整字段字典；校验不通过时
            抛出异常（如 ``UnprocessableError``），事务回滚。

    返回:
        更新后的完整行字典；条目不存在时为 ``None``。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：``patch`` 为空或含白名单之外的列。
        回调抛出的异常：原样传播，事务已回滚。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    return _update_source_in_transaction(conn, source_id, patch, check=check)


def delete_source(conn: sqlite3.Connection, source_id: str) -> bool:
    """在显式事务内删除出处条目，返回是否删到了存在的行。"""
    with transaction(conn):
        cursor = conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        deleted = cursor.rowcount > 0
    return deleted


def append_verification(
    conn: sqlite3.Connection, source_id: str, record: dict[str, object]
) -> dict[str, object] | None:
    """在显式事务内向 ``verification_records`` 数组追加一条记录并回读整行。

    条目不存在时返回 ``None``（不修改任何行）。已有数组原样保留、新记录追加在末尾；
    若已有值不是合法的 JSON 数组则抛错并回滚，不覆盖历史记录。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        source_id: 出处条目 ID。
        record: 已通过校验的核验记录字典（``method``、``verified_at`` UTC ISO 字符串、
            ``verified_by``、``result``、``note``）。

    返回:
        更新后的完整行字典；条目不存在时为 ``None``。
    """
    with transaction(conn):
        row = conn.execute(
            "SELECT verification_records FROM sources WHERE id = ?", (source_id,)
        ).fetchone()
        if row is None:
            return None
        existing: object = json.loads(row["verification_records"])
        if not isinstance(existing, list):
            raise ValueError("verification_records 不是 JSON 数组")
        existing.append(dict(record))
        conn.execute(
            "UPDATE sources SET verification_records = ?, updated_at = ? WHERE id = ?",
            (json.dumps(existing, ensure_ascii=False), now_utc_iso(), source_id),
        )
        updated = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (source_id,)).fetchone()
    return _decode_row(updated) if updated is not None else None
