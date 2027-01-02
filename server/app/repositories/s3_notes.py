"""S3-01-A 个人笔记与版本历史（``notes`` / ``note_versions``）仓储层。

本模块只依赖 ``sqlite3.Connection``、事务上下文与 :func:`app.repositories.knowledge.now_utc_iso`，
不依赖 FastAPI；所有 SQL 参数化、列名走白名单，写操作都在
:func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE`` 事务内完成。

账号隔离与个人数据边界
----------------------
- ``notes.owner_id`` 与 ``note_versions.owner_id`` 均指向 ``users(id)``（``ON DELETE
  CASCADE``）；所有读写函数都要求传入 ``owner_id``，只命中属于该账号的行。不存在与
  不属于该账号在仓储层都返回 ``None`` / 不命中，由 API 层区分 404 与 403。
- 笔记是个人数据：本模块只写 ``notes`` / ``note_versions``，不写 ``knowledge_nodes``
  等总库表；``notes.node_id`` 只是可选的只读关联（外键 ``ON DELETE SET NULL``，
  节点删除时置 NULL、不删除笔记）。
- 每次成功写入（创建 / 更新 / 恢复）都在同一事务内向 ``note_versions`` 追加一条
  完整快照（``version`` 自增、``UNIQUE(note_id, version)``），历史版本只读。
- 本模块不写日志，也不把笔记正文、标题或令牌放进异常消息。
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable

from app.db.transaction import transaction
from app.repositories.knowledge import now_utc_iso

#: ``notes`` 表的全部列，顺序与 ``0006_s3_notes.up.sql`` 一致。
NOTE_COLUMNS: tuple[str, ...] = (
    "id",
    "owner_id",
    "node_id",
    "title",
    "content",
    "source",
    "status",
    "version",
    "created_at",
    "updated_at",
)

#: ``note_versions`` 表的全部列，顺序与 ``0006_s3_notes.up.sql`` 一致。
NOTE_VERSION_COLUMNS: tuple[str, ...] = (
    "id",
    "note_id",
    "owner_id",
    "version",
    "title",
    "content",
    "source",
    "status",
    "operation",
    "created_at",
)

#: 笔记 PATCH 允许更新的列（白名单；SET 片段只从这些固定列名生成）。
NOTE_UPDATABLE_COLUMNS: tuple[str, ...] = ("node_id", "title", "content", "source", "status")

#: 可空列：显式 None 原样绑定为 SQL NULL；其余可更新列不可为 None。
_NOTE_NULLABLE_COLUMNS: frozenset[str] = frozenset({"node_id", "title"})

_NOTE_COLUMN_LIST: str = ", ".join(NOTE_COLUMNS)
_NOTE_PLACEHOLDERS: str = ", ".join("?" for _ in NOTE_COLUMNS)
_SELECT_NOTE_SQL: str = f"SELECT {_NOTE_COLUMN_LIST} FROM notes"

_NOTE_VERSION_COLUMN_LIST: str = ", ".join(NOTE_VERSION_COLUMNS)
_NOTE_VERSION_PLACEHOLDERS: str = ", ".join("?" for _ in NOTE_VERSION_COLUMNS)
_SELECT_NOTE_VERSION_SQL: str = f"SELECT {_NOTE_VERSION_COLUMN_LIST} FROM note_versions"

#: 创建/更新前的校验回调类型：接收连接与“创建数据 / 合并后的完整行”，不通过时抛异常。
NoteCheck = Callable[[sqlite3.Connection, dict[str, object]], None]


def new_note_id() -> str:
    """生成不可猜测的笔记 ID：``nt_`` 加 32 位小写十六进制（uuid4）。"""
    return f"nt_{uuid.uuid4().hex}"


def new_note_version_id() -> str:
    """生成不可猜测的版本快照 ID：``nv_`` 加 32 位小写十六进制（uuid4）。"""
    return f"nv_{uuid.uuid4().hex}"


def _decode_note_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``notes`` 行转换为字典（列顺序与 :data:`NOTE_COLUMNS` 一致）。"""
    return {column: row[column] for column in NOTE_COLUMNS}


def _decode_version_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``note_versions`` 行转换为字典（列顺序与 :data:`NOTE_VERSION_COLUMNS` 一致）。"""
    return {column: row[column] for column in NOTE_VERSION_COLUMNS}


def _insert_version(
    conn: sqlite3.Connection,
    *,
    note_id: str,
    owner_id: str,
    version: int,
    title: object,
    content: object,
    source: object,
    status: object,
    operation: str,
    now: str,
) -> None:
    """在调用方事务内追加一条版本快照（调用方保证版本号唯一且自增）。"""
    conn.execute(
        f"INSERT INTO note_versions ({_NOTE_VERSION_COLUMN_LIST}) "
        f"VALUES ({_NOTE_VERSION_PLACEHOLDERS})",
        (
            new_note_version_id(),
            note_id,
            owner_id,
            version,
            title,
            content,
            source,
            status,
            operation,
            now,
        ),
    )


def create_note_checked(
    conn: sqlite3.Connection,
    owner_id: str,
    data: dict[str, object],
    check: NoteCheck | None = None,
) -> dict[str, object]:
    """在单个 ``BEGIN IMMEDIATE`` 事务内新建个人笔记并写入首个版本快照（``version=1``）。

    ``data`` 必须含 ``content``；``node_id``/``title`` 默认 None；``source`` 默认
    ``manual``、``status`` 默认 ``draft``。``check(conn, data)`` 在 INSERT 之前、同一
    写事务内调用（例如校验关联节点存在），抛出的任何异常都会回滚事务、不留下笔记或
    版本行，然后原样传播。新笔记的 ``version=1``、``created_at=updated_at=now``，
    并在 ``note_versions`` 写入 ``operation="create"`` 的完整快照。

    返回:
        新建笔记的完整行字典（含 ``owner_id``，由 API 层裁剪后再返回客户端）。
    """
    note_id = new_note_id()
    now = now_utc_iso()
    title = data.get("title")
    content = str(data["content"])
    source = str(data.get("source", "manual"))
    status = str(data.get("status", "draft"))
    node_id = data.get("node_id")
    with transaction(conn):
        if check is not None:
            check(conn, data)
        conn.execute(
            f"INSERT INTO notes ({_NOTE_COLUMN_LIST}) VALUES ({_NOTE_PLACEHOLDERS})",
            (note_id, owner_id, node_id, title, content, source, status, 1, now, now),
        )
        _insert_version(
            conn,
            note_id=note_id,
            owner_id=owner_id,
            version=1,
            title=title,
            content=content,
            source=source,
            status=status,
            operation="create",
            now=now,
        )
        row = conn.execute(f"{_SELECT_NOTE_SQL} WHERE id = ?", (note_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的个人笔记回读失败")
    return _decode_note_row(row)


def get_note(conn: sqlite3.Connection, note_id: str) -> dict[str, object] | None:
    """按 ID 读取笔记行（含 ``owner_id``，不做归属判断）；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_NOTE_SQL} WHERE id = ?", (note_id,)).fetchone()
    return _decode_note_row(row) if row is not None else None


def list_notes(
    conn: sqlite3.Connection,
    *,
    owner_id: str,
    node_id: str | None = None,
    status: str | None = None,
    source: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出指定账号的笔记（只命中 ``owner_id`` 自己的行；``id`` 升序、游标分页）。

    过滤片段只由固定白名单列名生成，值一律通过 ``?`` 绑定；``cursor`` 为上一页返回的
    最后一项 ``id``，下一页取 ``id > cursor``；``LIMIT limit + 1`` 用于判断是否还有
    下一页。``limit < 1`` 抛 ``ValueError``。

    返回:
        ``(items, next_cursor, total)``；无匹配项时为 ``([], None, 0)``；``total`` 为满足
        过滤条件的总条数（不受 ``cursor``/``limit`` 影响）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = ["owner_id = ?"]
    params: list[object] = [owner_id]
    for column, value in (("node_id", node_id), ("status", status), ("source", source)):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM notes WHERE {' AND '.join(filters)}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    sql = f"{_SELECT_NOTE_SQL} WHERE {' AND '.join(filters)} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_note_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def _build_note_assignments(patch: dict[str, object]) -> tuple[str, list[object]]:
    """校验笔记 ``patch`` 并生成 UPDATE 的 SET 片段与参数列表。

    ``patch`` 必须非空且键全部属于 :data:`NOTE_UPDATABLE_COLUMNS`；SET 片段只由白名单
    列名生成，值放进参数列表。``node_id``/``title`` 的 None 原样绑定为 SQL NULL；
    ``content``/``source``/``status`` 不可为 None。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列，或不可空列为 None。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(NOTE_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    assignments: list[str] = []
    values: list[object] = []
    for column in NOTE_UPDATABLE_COLUMNS:
        if column not in patch:
            continue
        value = patch[column]
        if value is None and column not in _NOTE_NULLABLE_COLUMNS:
            raise ValueError(f"列 {column} 不可为 null")
        assignments.append(f"{column} = ?")
        values.append(value)
    return ", ".join(assignments), values


def update_note_checked(
    conn: sqlite3.Connection,
    note_id: str,
    owner_id: str,
    patch: dict[str, object],
    operation: str,
    check: NoteCheck | None = None,
) -> dict[str, object] | None:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“读取 → 归属校验 → 合并 → 校验 → 更新 → 写版本 → 回读”。

    只命中 ``id = note_id AND owner_id = owner_id`` 的笔记：笔记不存在或不属于该账号时
    返回 ``None``（不更新、不写版本行、不调用 ``check``）。``check(conn, merged)`` 接收
    当前完整行与 ``patch`` 合并后的字典（如校验新 ``node_id`` 存在）；抛出的任何异常
    都会回滚整个事务、数据不变，然后原样传播。

    校验通过后在同一事务内刷新 ``updated_at``、自增 ``version``、按白名单列 UPDATE，
    并以新的版本号追加一条 ``operation`` 指定的完整快照（``source``/``status`` 取合并
    后的值），最后回读整行。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        note_id: 笔记 ID。
        owner_id: 当前账号的 ``users.id``。
        patch: 仅含要修改的列（``node_id``/``title`` 的 None 表示清空）。
        operation: 版本操作类型（``update``/``ai_edit``/``confirm``）。
        check: 可选的校验回调。

    返回:
        更新后的完整笔记行字典；不存在或不属于该账号时为 ``None``。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列或不可空列为 None。
        回调抛出的异常：原样传播，事务已回滚。
    """
    set_clause, values = _build_note_assignments(patch)
    with transaction(conn):
        row = conn.execute(f"{_SELECT_NOTE_SQL} WHERE id = ?", (note_id,)).fetchone()
        if row is None:
            return None
        current = _decode_note_row(row)
        if str(current["owner_id"]) != owner_id:
            return None
        merged: dict[str, object] = {**current, **patch}
        if check is not None:
            check(conn, merged)
        now = now_utc_iso()
        new_version = int(str(current["version"])) + 1
        conn.execute(
            f"UPDATE notes SET {set_clause}, version = ?, updated_at = ? "
            "WHERE id = ? AND owner_id = ?",
            (*values, new_version, now, note_id, owner_id),
        )
        _insert_version(
            conn,
            note_id=note_id,
            owner_id=owner_id,
            version=new_version,
            title=merged.get("title"),
            content=merged["content"],
            source=merged["source"],
            status=merged["status"],
            operation=operation,
            now=now,
        )
        updated = conn.execute(f"{_SELECT_NOTE_SQL} WHERE id = ?", (note_id,)).fetchone()
    return _decode_note_row(updated) if updated is not None else None


def delete_note(conn: sqlite3.Connection, note_id: str, owner_id: str) -> bool:
    """在单个写事务内删除属于 ``owner_id`` 的笔记；版本行由外键 ``ON DELETE CASCADE`` 一并删除。

    只命中 ``id = note_id AND owner_id = owner_id`` 的行：不存在或不属于该账号时返回
    ``False``（不删除任何数据）。
    """
    with transaction(conn):
        cursor = conn.execute(
            "DELETE FROM notes WHERE id = ? AND owner_id = ?", (note_id, owner_id)
        )
        deleted = cursor.rowcount > 0
    return deleted


def list_note_versions(
    conn: sqlite3.Connection,
    note_id: str,
    *,
    limit: int,
    cursor: int | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出一条笔记的历史版本（``version`` 降序，最新在前；游标分页）。

    ``cursor`` 为上一页最后一项的 ``version``（整数），下一页取 ``version < cursor``；
    ``LIMIT limit + 1`` 用于判断是否还有下一页。只按 ``note_id`` 过滤，调用方（API 层）
    必须先确认该笔记属于当前账号。``limit < 1`` 抛 ``ValueError``。

    返回:
        ``(items, next_cursor, total)``；无版本时 ``([], None, 0)``；``next_cursor`` 为
        字符串化的最后一项 ``version`` 或 ``None``；``total`` 为该笔记的版本总数（不受
        分页影响）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = ["note_id = ?"]
    params: list[object] = [note_id]
    total_row = conn.execute(
        "SELECT COUNT(*) AS n FROM note_versions WHERE note_id = ?", (note_id,)
    ).fetchone()
    total = int(total_row["n"]) if total_row is not None else 0
    if cursor is not None:
        filters.append("version < ?")
        params.append(cursor)
    sql = f"{_SELECT_NOTE_VERSION_SQL} WHERE {' AND '.join(filters)} ORDER BY version DESC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_version_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["version"]), total


def get_note_version(
    conn: sqlite3.Connection, note_id: str, version: int
) -> dict[str, object] | None:
    """读取一条笔记的指定历史版本快照；不存在时返回 ``None``。"""
    row = conn.execute(
        f"{_SELECT_NOTE_VERSION_SQL} WHERE note_id = ? AND version = ?", (note_id, version)
    ).fetchone()
    return _decode_version_row(row) if row is not None else None


def restore_note_version(
    conn: sqlite3.Connection,
    note_id: str,
    owner_id: str,
    version: int,
    check: NoteCheck | None = None,
) -> dict[str, object] | None:
    """在单个 ``BEGIN IMMEDIATE`` 事务内把笔记恢复到指定历史版本（作为新版本写入）。

    只命中属于 ``owner_id`` 的笔记；笔记不存在/不属于该账号、或目标版本不存在时返回
    ``None``（不修改任何数据）。恢复内容为该版本的 ``title``/``content``/``source``/
    ``status``；当前 ``version`` 自增 1、``updated_at`` 刷新，并追加一条
    ``operation="restore"`` 的完整快照。``node_id`` 不变（恢复不改变笔记的节点关联）。
    ``check(conn, merged)`` 若提供，在 UPDATE 之前以合并后的完整行调用。

    返回:
        恢复后的完整笔记行字典；失败条件见上。
    """
    with transaction(conn):
        row = conn.execute(f"{_SELECT_NOTE_SQL} WHERE id = ?", (note_id,)).fetchone()
        if row is None:
            return None
        current = _decode_note_row(row)
        if str(current["owner_id"]) != owner_id:
            return None
        target_row = conn.execute(
            f"{_SELECT_NOTE_VERSION_SQL} WHERE note_id = ? AND version = ?", (note_id, version)
        ).fetchone()
        if target_row is None:
            return None
        target = _decode_version_row(target_row)
        merged: dict[str, object] = {
            **current,
            "title": target["title"],
            "content": target["content"],
            "source": target["source"],
            "status": target["status"],
        }
        if check is not None:
            check(conn, merged)
        now = now_utc_iso()
        new_version = int(str(current["version"])) + 1
        conn.execute(
            "UPDATE notes SET title = ?, content = ?, source = ?, status = ?, version = ?, "
            "updated_at = ? WHERE id = ? AND owner_id = ?",
            (
                target["title"],
                target["content"],
                target["source"],
                target["status"],
                new_version,
                now,
                note_id,
                owner_id,
            ),
        )
        _insert_version(
            conn,
            note_id=note_id,
            owner_id=owner_id,
            version=new_version,
            title=target["title"],
            content=target["content"],
            source=target["source"],
            status=target["status"],
            operation="restore",
            now=now,
        )
        restored = conn.execute(f"{_SELECT_NOTE_SQL} WHERE id = ?", (note_id,)).fetchone()
    return _decode_note_row(restored) if restored is not None else None


__all__ = [
    "NOTE_COLUMNS",
    "NOTE_UPDATABLE_COLUMNS",
    "NOTE_VERSION_COLUMNS",
    "NoteCheck",
    "create_note_checked",
    "delete_note",
    "get_note",
    "get_note_version",
    "list_note_versions",
    "list_notes",
    "new_note_id",
    "new_note_version_id",
    "restore_note_version",
    "update_note_checked",
]
