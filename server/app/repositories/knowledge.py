"""知识库节点（knowledge_nodes）与关系（knowledge_edges）仓储层。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI；所有 SQL
参数化，写操作都在 :func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE``
事务内完成。列清单 :data:`NODE_COLUMNS`（25 列）与 :data:`EDGE_COLUMNS`（9 列）与
``0002_business_core`` 迁移建出的表一致；JSON 列以 ``ensure_ascii=False`` 序列化，
读取时反序列化；``key_point``/``difficult_point`` 在库中为 0/1 整数，读出时转为布尔。

除基础的 :func:`create_node`/:func:`update_node`/:func:`create_edge`/:func:`update_edge`
（不做业务校验）外，本模块提供 ``*_checked`` 变体：把“读取现有行 → 合并 → 业务校验
回调 → 写入 → 回读”收进同一个写事务，使父节点存在性、环检测与边唯一性校验基于写锁下
的最新状态，回调抛出的任何异常都会回滚整个事务。业务错误码由调用方（API 层）在回调
里抛出 :class:`app.errors.AppError` 子类。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.db.transaction import transaction
from app.errors import ConflictError

#: ``knowledge_nodes`` 表的全部列，顺序与 ``0002_business_core.up.sql`` 一致。
NODE_COLUMNS: tuple[str, ...] = (
    "id",
    "name",
    "aliases",
    "subject",
    "stage",
    "module",
    "volume",
    "node_type",
    "parent_id",
    "curriculum_basis",
    "textbook_mapping",
    "supplementary_mapping",
    "key_point",
    "difficult_point",
    "literacy_tags",
    "exam_frequency",
    "difficulty",
    "description",
    "teaching_path",
    "teaching_path_note",
    "status",
    "version",
    "sources",
    "created_at",
    "updated_at",
)

#: ``knowledge_edges`` 表的全部列，顺序与 ``0002_business_core.up.sql`` 一致。
EDGE_COLUMNS: tuple[str, ...] = (
    "id",
    "from_node_id",
    "to_node_id",
    "relation_type",
    "description",
    "version",
    "sources",
    "created_at",
    "updated_at",
)

#: 节点表中以 TEXT 存储 JSON、读出时反序列化、写入时序列化的列。
_NODE_JSON_COLUMNS: frozenset[str] = frozenset(
    {
        "aliases",
        "curriculum_basis",
        "textbook_mapping",
        "supplementary_mapping",
        "literacy_tags",
        "description",
        "sources",
    }
)

#: 节点表中以 0/1 整数存储、Python 侧使用布尔值的列。
_NODE_BOOL_COLUMNS: frozenset[str] = frozenset({"key_point", "difficult_point"})

#: 边表中以 TEXT 存储 JSON 的列。
_EDGE_JSON_COLUMNS: frozenset[str] = frozenset({"sources"})

#: 节点 PATCH 允许更新的列（白名单；SET 片段只从这些固定列名生成）。
NODE_UPDATABLE_COLUMNS: tuple[str, ...] = (
    "name",
    "aliases",
    "subject",
    "stage",
    "module",
    "volume",
    "node_type",
    "parent_id",
    "curriculum_basis",
    "textbook_mapping",
    "supplementary_mapping",
    "key_point",
    "difficult_point",
    "literacy_tags",
    "exam_frequency",
    "difficulty",
    "description",
    "teaching_path",
    "teaching_path_note",
    "status",
    "sources",
)

#: 边 PATCH 允许更新的列（白名单；端点与版本、时间不可改）。
EDGE_UPDATABLE_COLUMNS: tuple[str, ...] = ("relation_type", "description", "sources")

#: 沿 ``parent_id`` 链向上查找的默认深度上限（防异常数据成环时死循环）。
PARENT_CHAIN_MAX_DEPTH: int = 1000

_NODE_COLUMN_LIST: str = ", ".join(NODE_COLUMNS)
_NODE_PLACEHOLDERS: str = ", ".join("?" for _ in NODE_COLUMNS)
_SELECT_NODE_SQL: str = f"SELECT {_NODE_COLUMN_LIST} FROM knowledge_nodes"

_EDGE_COLUMN_LIST: str = ", ".join(EDGE_COLUMNS)
_EDGE_PLACEHOLDERS: str = ", ".join("?" for _ in EDGE_COLUMNS)
_SELECT_EDGE_SQL: str = f"SELECT {_EDGE_COLUMN_LIST} FROM knowledge_edges"

#: 检查回调类型：接收连接与“创建数据 / 合并后的完整行”，不通过时抛出异常。
CreateCheck = Callable[[sqlite3.Connection, dict[str, object]], None]
#: 节点更新检查回调类型：接收连接与“现有行 + patch”合并后的完整字段字典。
NodeUpdateCheck = Callable[[sqlite3.Connection, dict[str, object]], None]
#: 边更新检查回调类型：接收连接、边 ID 与合并后的完整字段字典。
EdgeUpdateCheck = Callable[[sqlite3.Connection, str, dict[str, object]], None]


def new_node_id() -> str:
    """生成不可猜测的知识节点 ID：``kn_`` 加 32 位小写十六进制（uuid4）。"""
    return f"kn_{uuid.uuid4().hex}"


def new_edge_id() -> str:
    """生成不可猜测的知识关系 ID：``ke_`` 加 32 位小写十六进制（uuid4）。"""
    return f"ke_{uuid.uuid4().hex}"


def now_utc_iso() -> str:
    """返回当前 UTC 时间，ISO 8601 毫秒精度（如 ``2026-12-28T01:23:45.678+00:00``）。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _json_dump(value: object, column: str) -> str:
    """把 JSON 列的值序列化为文本（``ensure_ascii=False`` 保留中文，不转成 ``\\uXXXX``）。"""
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"列 {column} 的值无法序列化为 JSON") from exc


def _default_description() -> dict[str, object]:
    """返回省略 ``description`` 时的默认描述字典（每次返回新对象）。"""
    return {
        "concept": "",
        "formula": None,
        "applicable_conditions": None,
        "common_mistakes": [],
        "note": None,
    }


def _decode_node_row(row: sqlite3.Row) -> dict[str, object]:
    """把节点行转换为字典：JSON 列解析为 Python 对象，布尔列由 0/1 转为 bool。"""
    item: dict[str, object] = {column: row[column] for column in NODE_COLUMNS}
    for column in _NODE_JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    for column in _NODE_BOOL_COLUMNS:
        item[column] = bool(item[column])
    return item


def _decode_edge_row(row: sqlite3.Row) -> dict[str, object]:
    """把关系行转换为字典：``sources`` JSON 列解析回 Python 列表。"""
    item: dict[str, object] = {column: row[column] for column in EDGE_COLUMNS}
    for column in _EDGE_JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    return item


def _node_insert_values(node_id: str, now: str, data: dict[str, object]) -> tuple[object, ...]:
    """按 :data:`NODE_COLUMNS` 顺序组装节点 INSERT 的参数（``status='draft'``、``version=1``）。"""
    description = data.get("description")
    if description is None:
        description = _default_description()
    return (
        node_id,
        data["name"],
        _json_dump(data.get("aliases", []), "aliases"),
        data["subject"],
        data.get("stage", "senior"),
        data.get("module"),
        data.get("volume"),
        data["node_type"],
        data.get("parent_id"),
        _json_dump(data.get("curriculum_basis", []), "curriculum_basis"),
        _json_dump(data.get("textbook_mapping", []), "textbook_mapping"),
        _json_dump(data.get("supplementary_mapping", []), "supplementary_mapping"),
        1 if data.get("key_point", False) else 0,
        1 if data.get("difficult_point", False) else 0,
        _json_dump(data.get("literacy_tags", []), "literacy_tags"),
        data.get("exam_frequency", "unknown"),
        data.get("difficulty", 1),
        _json_dump(description, "description"),
        data.get("teaching_path", "normal"),
        data.get("teaching_path_note"),
        "draft",
        1,
        _json_dump(data.get("sources", []), "sources"),
        now,
        now,
    )


def _insert_node(
    conn: sqlite3.Connection,
    data: dict[str, object],
    *,
    check: CreateCheck | None,
) -> dict[str, object]:
    """节点创建的公共实现：单个写事务内可选校验、INSERT 并回读。"""
    node_id = new_node_id()
    now = now_utc_iso()
    values = _node_insert_values(node_id, now, data)
    with transaction(conn):
        if check is not None:
            check(conn, data)
        conn.execute(
            f"INSERT INTO knowledge_nodes ({_NODE_COLUMN_LIST}) VALUES ({_NODE_PLACEHOLDERS})",
            values,
        )
        row = conn.execute(f"{_SELECT_NODE_SQL} WHERE id = ?", (node_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的知识节点回读失败")
    return _decode_node_row(row)


def create_node(conn: sqlite3.Connection, data: dict[str, object]) -> dict[str, object]:
    """在显式事务内新建知识节点并回读完整行（不做父节点等业务校验）。

    初始 ``status='draft'``、``version=1``、``created_at=updated_at=now``。
    ``data`` 必须含 ``name``、``subject``、``node_type``；其余创建字段省略时按 Schema
    默认值补齐（``description`` 省略时为完整默认对象）。JSON 列在写入前序列化。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已校验的创建字段字典（枚举用字符串值，布尔用 bool，JSON 列用 Python 对象）。

    返回:
        完整的节点行字典（JSON 列已反序列化、布尔列已转为 bool）。

    异常:
        ``ValueError``：JSON 列无法序列化。
        ``sqlite3.IntegrityError``：违反数据库约束（如父节点不存在的外键、非法枚举）。
    """
    return _insert_node(conn, data, check=None)


def create_node_checked(
    conn: sqlite3.Connection, data: dict[str, object], check: CreateCheck
) -> dict[str, object]:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“校验 → 新建节点 → 回读”。

    ``check(conn, data)`` 在 INSERT 之前、同一写事务内调用；抛出任何异常都会回滚事务、
    不留下节点，然后原样传播。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已校验的创建字段字典。
        check: 校验回调，接收连接与创建数据；不通过时抛出 :class:`app.errors.AppError`。

    返回:
        完整的节点行字典。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：JSON 列无法序列化。
        回调抛出的异常：原样传播，事务已回滚。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    return _insert_node(conn, data, check=check)


def get_node(conn: sqlite3.Connection, node_id: str) -> dict[str, object] | None:
    """按 ID 读取知识节点；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_NODE_SQL} WHERE id = ?", (node_id,)).fetchone()
    return _decode_node_row(row) if row is not None else None


def get_nodes_by_ids(
    conn: sqlite3.Connection, node_ids: Sequence[str]
) -> dict[str, dict[str, object]]:
    """按 ID 批量读取知识节点（只读），返回 ``id -> 行字典`` 映射。

    重复 ID 只查询一次；不存在的 ID 不出现在结果中（由调用方决定如何报告缺失）。
    ID 列表为空时不执行查询、返回空字典。SQL 只用 ``?`` 占位符绑定，调用方应控制
    单次 ID 数量（API 层限制为 1..200，远低于 SQLite 变量上限）。
    """
    unique_ids = list(dict.fromkeys(node_ids))
    if not unique_ids:
        return {}
    placeholders = ", ".join("?" for _ in unique_ids)
    rows = conn.execute(f"{_SELECT_NODE_SQL} WHERE id IN ({placeholders})", unique_ids).fetchall()
    return {str(row["id"]): _decode_node_row(row) for row in rows}


def node_exists(conn: sqlite3.Connection, node_id: str) -> bool:
    """判断指定 ID 的知识节点是否存在。"""
    row = conn.execute("SELECT 1 FROM knowledge_nodes WHERE id = ? LIMIT 1", (node_id,)).fetchone()
    return row is not None


def count_children(conn: sqlite3.Connection, node_id: str) -> int:
    """返回以 ``node_id`` 为父节点的直接子节点数量。"""
    row = conn.execute(
        "SELECT COUNT(*) AS child_count FROM knowledge_nodes WHERE parent_id = ?",
        (node_id,),
    ).fetchone()
    if row is None:  # pragma: no cover - COUNT(*) 查询总有一行
        return 0
    return int(row["child_count"])


def parent_chain_contains(
    conn: sqlite3.Connection,
    start_id: str,
    target_id: str,
    *,
    max_depth: int = PARENT_CHAIN_MAX_DEPTH,
) -> bool:
    """判断从 ``start_id`` 沿 ``parent_id`` 链向上走能否到达 ``target_id``。

    起点 ``start_id`` 本身等于 ``target_id`` 时返回 ``True``；节点不存在或链在
    ``parent_id IS NULL`` 处终止时返回 ``False``。最多向上走 ``max_depth`` 条
    ``parent_id`` 边（默认 :data:`PARENT_CHAIN_MAX_DEPTH`），超过上限仍未到达时返回
    ``False``，从而在异常数据（如库中已存在环）下也能在有限步内结束。

    参数:
        conn: SQLite 连接。
        start_id: 链的起点节点 ID（例如待设为父节点的节点）。
        target_id: 要查找的祖先节点 ID（例如当前被更新的节点）。
        max_depth: 最多向上走的边数，必须 >= 1。

    异常:
        ``ValueError``：``max_depth`` 小于 1。
    """
    if max_depth < 1:
        raise ValueError("max_depth 必须 >= 1")
    current: str | None = start_id
    steps = 0
    while current is not None and steps < max_depth:
        if current == target_id:
            return True
        row = conn.execute(
            "SELECT parent_id FROM knowledge_nodes WHERE id = ?", (current,)
        ).fetchone()
        if row is None:
            return False
        parent = row["parent_id"]
        current = parent if isinstance(parent, str) else None
        steps += 1
    return current == target_id


def list_nodes(
    conn: sqlite3.Connection,
    *,
    subject: str | None = None,
    stage: str | None = None,
    node_type: str | None = None,
    teaching_path: str | None = None,
    status: str | None = None,
    parent_id: str | None = None,
    root_only: bool = False,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出知识节点（``id`` 升序，游标分页），返回 ``(items, next_cursor, total)``。

    过滤片段只由固定白名单列名生成，值一律通过 ``?`` 绑定。``parent_id`` 过滤直接
    子节点；``root_only=True`` 过滤 ``parent_id IS NULL`` 的根节点（不能与 ``parent_id``
    同时使用）。``cursor`` 为上一页返回的最后一项 ID，下一页取 ``id > cursor``；
    ``LIMIT limit + 1`` 用于判断是否还有下一页，只有存在下一页时 ``next_cursor`` 才是
    本页最后一项的 ``id``。

    参数:
        conn: SQLite 连接。
        subject: 按学科过滤；None 不过滤。
        stage: 按学段过滤；None 不过滤。
        node_type: 按节点类型过滤；None 不过滤。
        teaching_path: 按教学路径标记过滤；None 不过滤。
        status: 按审核状态过滤；None 不过滤。
        parent_id: 按父节点 ID 过滤；None 不过滤。
        root_only: 为 True 时只返回根节点（``parent_id IS NULL``）。
        limit: 每页条数，必须 >= 1。
        cursor: 可选游标（上一页最后一项的 id）。

    返回:
        ``(items, next_cursor, total)``；无匹配项时为 ``([], None, 0)``；``total`` 为满足
        过滤条件的总条数（不受 ``cursor``/``limit`` 影响）。

    异常:
        ``ValueError``：``limit`` 小于 1，或 ``root_only`` 与 ``parent_id`` 同时给出。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    if root_only and parent_id is not None:
        raise ValueError("root_only 与 parent_id 不能同时使用")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (
        ("subject", subject),
        ("stage", stage),
        ("node_type", node_type),
        ("teaching_path", teaching_path),
        ("status", status),
    ):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    if parent_id is not None:
        filters.append("parent_id = ?")
        params.append(parent_id)
    elif root_only:
        filters.append("parent_id IS NULL")
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM knowledge_nodes{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_NODE_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_node_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


def _build_node_assignments(patch: dict[str, object]) -> tuple[str, list[object]]:
    """校验节点 ``patch`` 并生成 UPDATE 的 SET 片段与参数列表。

    ``patch`` 必须非空且键全部属于 :data:`NODE_UPDATABLE_COLUMNS`；SET 片段只由白名单
    列名生成，值放进参数列表。JSON 列写入前序列化（不可为 None）；布尔列必须是 bool
    并转为 0/1；可空文本列（``module``/``volume``/``parent_id``/``teaching_path_note``）
    的 None 原样绑定为 SQL NULL。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列，或列值类型不合法。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(NODE_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    assignments: list[str] = []
    values: list[object] = []
    for column in NODE_UPDATABLE_COLUMNS:
        if column not in patch:
            continue
        value = patch[column]
        if column in _NODE_JSON_COLUMNS:
            if value is None:
                raise ValueError(f"列 {column} 不可为 null")
            value = _json_dump(value, column)
        elif column in _NODE_BOOL_COLUMNS:
            if not isinstance(value, bool):
                raise ValueError(f"列 {column} 必须是布尔值")
            value = 1 if value else 0
        assignments.append(f"{column} = ?")
        values.append(value)
    return ", ".join(assignments), values


def _update_node_in_transaction(
    conn: sqlite3.Connection,
    node_id: str,
    patch: dict[str, object],
    *,
    check: NodeUpdateCheck | None,
) -> dict[str, object] | None:
    """节点 PATCH 的公共实现：单个写事务内读取、可选校验、更新并回读。

    事务内先按主键读取当前完整行；节点不存在时返回 ``None``（不调用 ``check``、不更新）。
    ``check`` 非空时以“当前行 + patch”合并后的完整字段字典调用；抛出的任何异常都会
    使整个事务回滚、数据不变，然后原样传播。校验通过后在同一事务内刷新 ``updated_at``、
    自增 ``version``、执行白名单列 UPDATE 并回读。
    """
    set_clause, values = _build_node_assignments(patch)
    with transaction(conn):
        current = conn.execute(f"{_SELECT_NODE_SQL} WHERE id = ?", (node_id,)).fetchone()
        if current is None:
            return None
        if check is not None:
            existing = _decode_node_row(current)
            check(conn, {**existing, **patch})
        now = now_utc_iso()
        conn.execute(
            f"UPDATE knowledge_nodes SET {set_clause}, updated_at = ?, version = version + 1 "
            "WHERE id = ?",
            (*values, now, node_id),
        )
        row = conn.execute(f"{_SELECT_NODE_SQL} WHERE id = ?", (node_id,)).fetchone()
    return _decode_node_row(row) if row is not None else None


def update_node(
    conn: sqlite3.Connection, node_id: str, patch: dict[str, object]
) -> dict[str, object] | None:
    """在显式事务内部分更新知识节点并回读整行（不做父节点/环等业务校验）。

    ``patch`` 的键必须属于 :data:`NODE_UPDATABLE_COLUMNS` 且非空；``SET`` 片段只由
    白名单列名生成，值一律参数化。事务内先确认节点存在（不存在返回 ``None``、不执行
    UPDATE），再刷新 ``updated_at``、自增 ``version``、执行 UPDATE 并回读。

    本函数只保证存在性检查与 UPDATE 在同一事务内，不评估父节点存在性或环等业务规则；
    要求“读取现有行 → 合并 → 校验 → 更新”在并发写之间保持原子时，使用
    :func:`update_node_checked`。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        node_id: 知识节点 ID。
        patch: 仅含要修改的列（None 表示清空可空列）。

    返回:
        更新后的完整行字典；节点不存在时为 ``None``。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列或列值类型不合法。
    """
    return _update_node_in_transaction(conn, node_id, patch, check=None)


def update_node_checked(
    conn: sqlite3.Connection,
    node_id: str,
    patch: dict[str, object],
    check: NodeUpdateCheck,
) -> dict[str, object] | None:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“读取 → 合并 → 校验 → 更新 → 回读”。

    ``BEGIN IMMEDIATE`` 在事务开始时取得写锁，校验看到的是最新已提交状态；节点不存在时
    不调用 ``check``，直接返回 ``None``。``check(conn, merged)`` 中 ``merged`` 是表中
    当前完整行与 ``patch`` 合并后的字段字典；回调可继续用同一连接读取父节点链等数据。
    回调抛出的任何异常都会让整个事务回滚、数据不变，然后原样传播。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        node_id: 知识节点 ID。
        patch: 仅含要修改的列（None 表示清空可空列）。
        check: 校验回调，接收连接与合并后的完整字段字典；不通过时抛出
            :class:`app.errors.AppError`，事务回滚。

    返回:
        更新后的完整行字典；节点不存在时为 ``None``。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：``patch`` 为空、含白名单之外的列或列值类型不合法。
        回调抛出的异常：原样传播，事务已回滚。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    return _update_node_in_transaction(conn, node_id, patch, check=check)


def delete_node(conn: sqlite3.Connection, node_id: str) -> bool:
    """在单个写事务内删除知识节点（无子节点时才允许），返回是否删到了存在的行。

    事务内先确认节点存在（不存在返回 ``False``），再检查是否存在以它为父节点的直接
    子节点：存在则抛出 :class:`app.errors.ConflictError`（错误码
    ``KNOWLEDGE_NODE_HAS_CHILDREN``、HTTP 409）并回滚，节点与子节点都保持不变；否则
    执行 DELETE，相关关系边由外键 ``ON DELETE CASCADE`` 自动删除。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        node_id: 知识节点 ID。

    返回:
        删除成功为 ``True``；节点不存在为 ``False``。

    异常:
        :class:`app.errors.ConflictError`：节点仍有直接子节点。
        ``sqlite3.IntegrityError``：数据库外键未启用等异常情况下的删除失败。
    """
    with transaction(conn):
        exists = conn.execute(
            "SELECT 1 FROM knowledge_nodes WHERE id = ? LIMIT 1", (node_id,)
        ).fetchone()
        if exists is None:
            return False
        child = conn.execute(
            "SELECT 1 FROM knowledge_nodes WHERE parent_id = ? LIMIT 1", (node_id,)
        ).fetchone()
        if child is not None:
            raise ConflictError(
                "KNOWLEDGE_NODE_HAS_CHILDREN",
                "Knowledge node has children and cannot be deleted",
            )
        conn.execute("DELETE FROM knowledge_nodes WHERE id = ?", (node_id,))
    return True


def _edge_insert_values(edge_id: str, now: str, data: dict[str, object]) -> tuple[object, ...]:
    """按 :data:`EDGE_COLUMNS` 顺序组装关系 INSERT 的参数（``version=1``）。"""
    return (
        edge_id,
        data["from_node_id"],
        data["to_node_id"],
        data["relation_type"],
        data.get("description"),
        1,
        _json_dump(data.get("sources", []), "sources"),
        now,
        now,
    )


def _insert_edge(
    conn: sqlite3.Connection,
    data: dict[str, object],
    *,
    check: CreateCheck | None,
) -> dict[str, object]:
    """关系创建的公共实现：单个写事务内可选校验、INSERT 并回读。"""
    edge_id = new_edge_id()
    now = now_utc_iso()
    values = _edge_insert_values(edge_id, now, data)
    with transaction(conn):
        if check is not None:
            check(conn, data)
        conn.execute(
            f"INSERT INTO knowledge_edges ({_EDGE_COLUMN_LIST}) VALUES ({_EDGE_PLACEHOLDERS})",
            values,
        )
        row = conn.execute(f"{_SELECT_EDGE_SQL} WHERE id = ?", (edge_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的知识关系回读失败")
    return _decode_edge_row(row)


def create_edge(conn: sqlite3.Connection, data: dict[str, object]) -> dict[str, object]:
    """在显式事务内新建知识关系并回读完整行（不做自环/节点存在/重复等业务校验）。

    ``data`` 必须含 ``from_node_id``、``to_node_id``、``relation_type``；``description``
    默认 None、``sources`` 默认空数组。初始 ``version=1``、``created_at=updated_at=now``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已校验的创建字段字典。

    返回:
        完整的关系行字典。

    异常:
        ``ValueError``：JSON 列无法序列化。
        ``sqlite3.IntegrityError``：违反唯一约束、自环 CHECK 或外键约束。
    """
    return _insert_edge(conn, data, check=None)


def create_edge_checked(
    conn: sqlite3.Connection, data: dict[str, object], check: CreateCheck
) -> dict[str, object]:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“校验 → 新建关系 → 回读”。

    ``check(conn, data)`` 在 INSERT 之前、同一写事务内调用；抛出任何异常都会回滚事务、
    不留下关系边，然后原样传播。数据库唯一/CHECK/外键约束仍作为并发兜底，违反时抛
    ``sqlite3.IntegrityError`` 并回滚。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已校验的创建字段字典。
        check: 校验回调，接收连接与创建数据；不通过时抛出 :class:`app.errors.AppError`。

    返回:
        完整的关系行字典。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：JSON 列无法序列化。
        回调抛出的异常或 ``sqlite3.IntegrityError``：原样传播，事务已回滚。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    return _insert_edge(conn, data, check=check)


def get_edge(conn: sqlite3.Connection, edge_id: str) -> dict[str, object] | None:
    """按 ID 读取知识关系；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_EDGE_SQL} WHERE id = ?", (edge_id,)).fetchone()
    return _decode_edge_row(row) if row is not None else None


def edge_exists(
    conn: sqlite3.Connection,
    from_node_id: str,
    to_node_id: str,
    relation_type: str,
    *,
    exclude_edge_id: str | None = None,
) -> bool:
    """判断 ``(from_node_id, to_node_id, relation_type)`` 组合是否已存在关系边。

    ``exclude_edge_id`` 非空时忽略该 ID 自身（供 PATCH 检查改类型后是否与“另一条边”
    冲突）。
    """
    sql = (
        "SELECT 1 FROM knowledge_edges "
        "WHERE from_node_id = ? AND to_node_id = ? AND relation_type = ?"
    )
    params: list[object] = [from_node_id, to_node_id, relation_type]
    if exclude_edge_id is not None:
        sql += " AND id <> ?"
        params.append(exclude_edge_id)
    sql += " LIMIT 1"
    return conn.execute(sql, params).fetchone() is not None


def list_edges(
    conn: sqlite3.Connection,
    *,
    from_node_id: str | None = None,
    to_node_id: str | None = None,
    relation_type: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出知识关系（``id`` 升序，游标分页），返回 ``(items, next_cursor, total)``。

    过滤片段只由固定白名单列名生成，值一律通过 ``?`` 绑定；``cursor`` 为上一页返回的
    最后一项 ID，下一页取 ``id > cursor``；``LIMIT limit + 1`` 用于判断是否还有下一页。

    参数:
        conn: SQLite 连接。
        from_node_id: 按起点节点 ID 过滤；None 不过滤。
        to_node_id: 按终点节点 ID 过滤；None 不过滤。
        relation_type: 按关系类型过滤；None 不过滤。
        limit: 每页条数，必须 >= 1。
        cursor: 可选游标（上一页最后一项的 id）。

    返回:
        ``(items, next_cursor, total)``；无匹配项时为 ``([], None, 0)``；``total`` 为满足
        过滤条件的总条数（不受 ``cursor``/``limit`` 影响）。

    异常:
        ``ValueError``：``limit`` 小于 1。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (
        ("from_node_id", from_node_id),
        ("to_node_id", to_node_id),
        ("relation_type", relation_type),
    ):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM knowledge_edges{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_EDGE_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_edge_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


def _build_edge_assignments(patch: dict[str, object]) -> tuple[str, list[object]]:
    """校验关系 ``patch`` 并生成 UPDATE 的 SET 片段与参数列表。

    ``patch`` 必须非空且键全部属于 :data:`EDGE_UPDATABLE_COLUMNS`；SET 片段只由白名单
    列名生成，值放进参数列表。``sources`` 写入前序列化（不可为 None）；``description``
    的 None 原样绑定为 SQL NULL。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列，或列值类型不合法。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(EDGE_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    assignments: list[str] = []
    values: list[object] = []
    for column in EDGE_UPDATABLE_COLUMNS:
        if column not in patch:
            continue
        value = patch[column]
        if column in _EDGE_JSON_COLUMNS:
            if value is None:
                raise ValueError(f"列 {column} 不可为 null")
            value = _json_dump(value, column)
        assignments.append(f"{column} = ?")
        values.append(value)
    return ", ".join(assignments), values


def _update_edge_in_transaction(
    conn: sqlite3.Connection,
    edge_id: str,
    patch: dict[str, object],
    *,
    check: EdgeUpdateCheck | None,
) -> dict[str, object] | None:
    """关系 PATCH 的公共实现：单个写事务内读取、可选校验、更新并回读。"""
    set_clause, values = _build_edge_assignments(patch)
    with transaction(conn):
        current = conn.execute(f"{_SELECT_EDGE_SQL} WHERE id = ?", (edge_id,)).fetchone()
        if current is None:
            return None
        if check is not None:
            existing = _decode_edge_row(current)
            check(conn, edge_id, {**existing, **patch})
        now = now_utc_iso()
        conn.execute(
            f"UPDATE knowledge_edges SET {set_clause}, updated_at = ?, version = version + 1 "
            "WHERE id = ?",
            (*values, now, edge_id),
        )
        row = conn.execute(f"{_SELECT_EDGE_SQL} WHERE id = ?", (edge_id,)).fetchone()
    return _decode_edge_row(row) if row is not None else None


def update_edge(
    conn: sqlite3.Connection, edge_id: str, patch: dict[str, object]
) -> dict[str, object] | None:
    """在显式事务内部分更新知识关系并回读整行（不做重复组合等业务校验）。

    ``patch`` 的键必须属于 :data:`EDGE_UPDATABLE_COLUMNS` 且非空；事务内先确认关系存在
    （不存在返回 ``None``、不执行 UPDATE），再刷新 ``updated_at``、自增 ``version``、
    执行 UPDATE 并回读。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        edge_id: 知识关系 ID。
        patch: 仅含要修改的列（``description`` 的 None 表示清空）。

    返回:
        更新后的完整行字典；关系不存在时为 ``None``。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列或列值类型不合法。
    """
    return _update_edge_in_transaction(conn, edge_id, patch, check=None)


def update_edge_checked(
    conn: sqlite3.Connection,
    edge_id: str,
    patch: dict[str, object],
    check: EdgeUpdateCheck,
) -> dict[str, object] | None:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“读取 → 合并 → 校验 → 更新 → 回读”。

    关系不存在时不调用 ``check``，直接返回 ``None``。``check(conn, edge_id, merged)``
    中 ``merged`` 是表中当前完整行与 ``patch`` 合并后的字段字典；回调抛出的任何异常
    都会让整个事务回滚、数据不变，然后原样传播。数据库唯一约束仍作为并发兜底。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        edge_id: 知识关系 ID。
        patch: 仅含要修改的列（``description`` 的 None 表示清空）。
        check: 校验回调，接收连接、边 ID 与合并后的完整字段字典；不通过时抛出
            :class:`app.errors.AppError`，事务回滚。

    返回:
        更新后的完整行字典；关系不存在时为 ``None``。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：``patch`` 为空、含白名单之外的列或列值类型不合法。
        回调抛出的异常或 ``sqlite3.IntegrityError``：原样传播，事务已回滚。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    return _update_edge_in_transaction(conn, edge_id, patch, check=check)


def delete_edge(conn: sqlite3.Connection, edge_id: str) -> bool:
    """在显式事务内删除知识关系，返回是否删到了存在的行。"""
    with transaction(conn):
        cursor = conn.execute("DELETE FROM knowledge_edges WHERE id = ?", (edge_id,))
        deleted = cursor.rowcount > 0
    return deleted


__all__ = [
    "EDGE_COLUMNS",
    "EDGE_UPDATABLE_COLUMNS",
    "NODE_COLUMNS",
    "NODE_UPDATABLE_COLUMNS",
    "PARENT_CHAIN_MAX_DEPTH",
    "count_children",
    "create_edge",
    "create_edge_checked",
    "create_node",
    "create_node_checked",
    "delete_edge",
    "delete_node",
    "edge_exists",
    "get_edge",
    "get_node",
    "get_nodes_by_ids",
    "list_edges",
    "list_nodes",
    "new_edge_id",
    "new_node_id",
    "node_exists",
    "now_utc_iso",
    "parent_chain_contains",
    "update_edge",
    "update_edge_checked",
    "update_node",
    "update_node_checked",
]
