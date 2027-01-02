"""题库题目（questions）仓储层：参数化 SQL、显式事务、内容哈希去重与变式关系查询。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI；所有 SQL
参数化，写操作都在 :func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE`` 事务内
完成。列清单 :data:`QUESTION_COLUMNS`（24 列）与 :data:`QUESTION_UPDATABLE_COLUMNS`
（19 列）与 ``0002_business_core`` 迁移建出的 ``questions`` 表一致；JSON 列以
``ensure_ascii=False`` 序列化，读取时反序列化；``variation`` 可为 SQL NULL（无变式关系）。

内容哈希口径（服务端权威，:func:`compute_content_hash`）
------------------------------------------------------
参与哈希的字段固定为五项：``subject``、``question_form``、``stem``、``options``、``answer``。

1. 取这五项组成字典 ``{"subject", "question_form", "stem", "options", "answer"}``；
2. 以 ``json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))``
   生成规范化 JSON（UTF-8 原文、键按字典序、无多余空白、中文不转成 ``\\uXXXX``）；
3. 对 UTF-8 编码后的字节串做 SHA-256，取 64 位小写十六进制 ``hexdigest()``。

``stem`` 含补全后的 ``text``/``latex``/``figure_refs`` 全量；``options`` 按数组顺序参与
（顺序不同视为不同题），每项为补全后的 ``key``/``content``；``answer`` 为原文；
``subject`` 与 ``question_form`` 参与。``knowledge_points``/``question_types``/
``thinking_methods``/``literacies``/``difficulty``/``sources``/``variation``/``ai_info``/
``status``/``ownership``/``owner_account_id``/``original_image_refs`` 不参与哈希。

去重规则
--------
- 创建：:func:`create_question_checked` 在单个 ``BEGIN IMMEDIATE`` 事务内先算哈希并查重
  （``SELECT id FROM questions WHERE content_hash = ? ORDER BY id LIMIT 1``），命中即抛
  :class:`app.errors.ConflictError`（409 ``QUESTION_DUPLICATE``，``details={"existing_id": id}``）；
  未命中才调用校验回调并 INSERT。
- PATCH：:func:`update_question_checked` 在单个 ``BEGIN IMMEDIATE`` 事务内基于“最新现有行
  + patch”合并；仅当 patch 含任一哈希输入字段时重算哈希，并与 ``id <> 当前题目`` 的其他
  题目比对，重复即抛 409 ``QUESTION_DUPLICATE`` 并整体回滚；与自身相同不报；未改哈希输入
  字段时哈希不变。成功更新时 ``version = version + 1``、``updated_at`` 刷新为当前 UTC 毫秒。
- 数据库 ``sqlite3.IntegrityError`` 由 :func:`_translate_integrity_error` 兜底转译为稳定的
  :class:`app.errors.AppError`（UNIQUE → 409 ``QUESTION_DUPLICATE``；CHECK/NOT NULL → 422
  ``VALIDATION_ERROR``；其余 → 500 ``INTERNAL_ERROR``），不向调用方泄漏 SQL 细节。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from app.db.transaction import transaction
from app.errors import AppError, ConflictError, UnprocessableError

#: ``questions`` 表的全部列，顺序与 ``0002_business_core.up.sql`` 一致（24 列）。
QUESTION_COLUMNS: tuple[str, ...] = (
    "id",
    "subject",
    "question_form",
    "stem",
    "options",
    "answer",
    "analysis",
    "rubric",
    "knowledge_points",
    "question_types",
    "thinking_methods",
    "literacies",
    "difficulty",
    "sources",
    "variation",
    "ai_info",
    "status",
    "ownership",
    "owner_account_id",
    "content_hash",
    "original_image_refs",
    "version",
    "created_at",
    "updated_at",
)

#: 题目 PATCH 允许更新的列（白名单；SET 片段只从这些固定列名生成）。
#: 服务端管理的 ``id``/``content_hash``/``version``/``created_at``/``updated_at`` 不在其中；
#: ``content_hash`` 只在 patch 含哈希输入字段时由 :func:`update_question_checked` 重算写入。
QUESTION_UPDATABLE_COLUMNS: tuple[str, ...] = (
    "subject",
    "question_form",
    "stem",
    "options",
    "answer",
    "analysis",
    "rubric",
    "knowledge_points",
    "question_types",
    "thinking_methods",
    "literacies",
    "difficulty",
    "sources",
    "variation",
    "ai_info",
    "status",
    "ownership",
    "owner_account_id",
    "original_image_refs",
)

#: 参与内容哈希的字段（顺序即规格列出的口径顺序；实际序列化时 ``sort_keys=True`` 再排序）。
QUESTION_HASH_FIELDS: tuple[str, ...] = ("subject", "question_form", "stem", "options", "answer")

#: 题目表中以 TEXT 存储 JSON、读出时反序列化、写入时序列化的列（``variation`` 可为 NULL）。
_QUESTION_JSON_COLUMNS: frozenset[str] = frozenset(
    {
        "stem",
        "options",
        "analysis",
        "rubric",
        "knowledge_points",
        "question_types",
        "thinking_methods",
        "literacies",
        "sources",
        "variation",
        "ai_info",
        "original_image_refs",
    }
)

#: 沿 ``variation.parent_id`` 链向上查找的默认深度上限（防异常数据成环时死循环）。
VARIATION_CHAIN_MAX_DEPTH: int = 1000

#: 内容重复（409 ``QUESTION_DUPLICATE``）的固定英文短句。
_DUPLICATE_MESSAGE = "Question content already exists"
#: 有变式子题引用时删除父题（409 ``QUESTION_HAS_VARIANTS``）的固定英文短句。
_HAS_VARIANTS_MESSAGE = "Question has variants and cannot be deleted"

_QUESTION_COLUMN_LIST: str = ", ".join(QUESTION_COLUMNS)
_QUESTION_PLACEHOLDERS: str = ", ".join("?" for _ in QUESTION_COLUMNS)
_SELECT_QUESTION_SQL: str = f"SELECT {_QUESTION_COLUMN_LIST} FROM questions"
_INSERT_QUESTION_SQL: str = (
    f"INSERT INTO questions ({_QUESTION_COLUMN_LIST}) VALUES ({_QUESTION_PLACEHOLDERS})"
)
_VARIATION_PARENT_SQL: str = (
    "SELECT json_extract(variation, '$.parent_id') AS parent_id FROM questions WHERE id = ?"
)
_VARIANTS_EXIST_SQL: str = (
    "SELECT 1 FROM questions WHERE json_extract(variation, '$.parent_id') = ? LIMIT 1"
)

#: 创建校验回调：接收连接与创建数据，不通过时抛出 :class:`app.errors.AppError`。
QuestionCreateCheck = Callable[[sqlite3.Connection, dict[str, object]], None]
#: 更新校验回调：接收连接、当前题目 ID 与“现有行 + patch”合并后的完整字段字典。
QuestionUpdateCheck = Callable[[sqlite3.Connection, str, dict[str, object]], None]
#: 删除校验回调：接收连接与待删除题目 ID（可选；变式保护由仓储内置）。
QuestionDeleteCheck = Callable[[sqlite3.Connection, str], None]


def new_question_id() -> str:
    """生成不可猜测的题目 ID：``q_`` 加 32 位小写十六进制（uuid4）。"""
    return f"q_{uuid.uuid4().hex}"


def now_utc_iso() -> str:
    """返回当前 UTC 时间，ISO 8601 毫秒精度（如 ``2026-12-29T01:23:45.678+00:00``）。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def compute_content_hash(data: Mapping[str, object]) -> str:
    """按规范化口径计算题目内容哈希（SHA-256 小写十六进制，64 位）。

    取 ``data`` 中 ``subject``/``question_form``/``stem``/``options``/``answer`` 五项组成
    payload，以 ``json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))``
    生成 canonical JSON，UTF-8 编码后取 ``hashlib.sha256(...).hexdigest()``。其余字段不参与。

    参数:
        data: 含上述五个键的映射（通常为已校验的创建数据或“现有行 + patch”合并结果；
            ``stem``/``options`` 为补全后的 Python 对象，枚举为字符串值）。

    返回:
        64 位小写十六进制内容哈希。

    异常:
        ``KeyError``：缺少任一参与哈希的字段。
    """
    payload: dict[str, object] = {
        "subject": data["subject"],
        "question_form": data["question_form"],
        "stem": data["stem"],
        "options": data["options"],
        "answer": data["answer"],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _json_dump(value: object, column: str) -> str:
    """把 JSON 列的值序列化为文本（``ensure_ascii=False`` 保留中文，不转成 ``\\uXXXX``）。"""
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"列 {column} 的值无法序列化为 JSON") from exc


def _decode_row(row: sqlite3.Row) -> dict[str, object]:
    """把题目行转换为字典：JSON 列解析为 Python 对象（``variation`` 为 NULL 时保持 None）。"""
    item: dict[str, object] = {column: row[column] for column in QUESTION_COLUMNS}
    for column in _QUESTION_JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    return item


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把题目写入时数据库约束的 ``IntegrityError`` 转译为稳定错误码（并发兜底，不得 500 泄漏）。

    UNIQUE 失败 → 409 ``QUESTION_DUPLICATE``；CHECK/NOT NULL 失败 → 422 ``VALIDATION_ERROR``
    （模型层已前置校验，正常请求不会触发）；其余约束失败 → 500 ``INTERNAL_ERROR``
    （不透传 SQL 细节）。
    """
    text = str(exc)
    if "UNIQUE constraint failed" in text:
        return ConflictError("QUESTION_DUPLICATE", _DUPLICATE_MESSAGE)
    if "CHECK constraint failed" in text or "NOT NULL constraint failed" in text:
        return UnprocessableError("VALIDATION_ERROR", "Validation error")
    return AppError("INTERNAL_ERROR", "Internal server error")


def find_duplicate_question_id(
    conn: sqlite3.Connection,
    content_hash: str,
    *,
    exclude_id: str | None = None,
) -> str | None:
    """查找已占用指定内容哈希的题目 ID；没有则返回 ``None``。

    ``exclude_id`` 非空时忽略该 ID 自身（供 PATCH 重算哈希后与“其他题目”比对）。
    多个同哈希行（仅可能由外部直插产生）时按 ``id`` 升序取第一条。
    """
    if exclude_id is None:
        row = conn.execute(
            "SELECT id FROM questions WHERE content_hash = ? ORDER BY id LIMIT 1",
            (content_hash,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM questions WHERE content_hash = ? AND id <> ? ORDER BY id LIMIT 1",
            (content_hash, exclude_id),
        ).fetchone()
    if row is None:
        return None
    return str(row["id"])


def question_exists(conn: sqlite3.Connection, question_id: str) -> bool:
    """判断指定 ID 的题目是否存在。"""
    row = conn.execute("SELECT 1 FROM questions WHERE id = ? LIMIT 1", (question_id,)).fetchone()
    return row is not None


def get_question(conn: sqlite3.Connection, question_id: str) -> dict[str, object] | None:
    """按 ID 读取题目；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_QUESTION_SQL} WHERE id = ?", (question_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def count_variants(conn: sqlite3.Connection, question_id: str) -> int:
    """返回以 ``question_id`` 为父题（``variation.parent_id``）的直接子题数量。"""
    row = conn.execute(
        "SELECT COUNT(*) AS variant_count FROM questions "
        "WHERE json_extract(variation, '$.parent_id') = ?",
        (question_id,),
    ).fetchone()
    if row is None:  # pragma: no cover - COUNT(*) 查询总有一行
        return 0
    return int(row["variant_count"])


def variation_parent_chain_contains(
    conn: sqlite3.Connection,
    start_id: str,
    target_id: str,
    *,
    max_depth: int = VARIATION_CHAIN_MAX_DEPTH,
) -> bool:
    """判断从 ``start_id`` 沿 ``variation.parent_id`` 链向上走能否到达 ``target_id``。

    起点 ``start_id`` 本身等于 ``target_id`` 时返回 ``True``；题目不存在或链在
    ``parent_id`` 为 NULL（或非字符串）处终止时返回 ``False``。最多向上走 ``max_depth`` 条
    父边（默认 :data:`VARIATION_CHAIN_MAX_DEPTH`），超过上限仍未到达时返回 ``False``，
    从而在异常数据（如库中已存在环）下也能在有限步内结束。

    参数:
        conn: SQLite 连接。
        start_id: 链的起点题目 ID（例如待设为父题的题目）。
        target_id: 要查找的祖先题目 ID（例如当前被更新的题目）。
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
        row = conn.execute(_VARIATION_PARENT_SQL, (current,)).fetchone()
        if row is None:
            return False
        parent = row["parent_id"]
        current = parent if isinstance(parent, str) else None
        steps += 1
    return current == target_id


def _question_insert_values(
    question_id: str,
    now: str,
    data: Mapping[str, object],
    content_hash: str,
) -> tuple[object, ...]:
    """按 :data:`QUESTION_COLUMNS` 顺序组装 INSERT 参数（``status='draft'``、``version=1``）。"""
    variation = data.get("variation")
    return (
        question_id,
        data["subject"],
        data["question_form"],
        _json_dump(data["stem"], "stem"),
        _json_dump(data.get("options", []), "options"),
        data["answer"],
        _json_dump(data.get("analysis", {}), "analysis"),
        _json_dump(data.get("rubric", {}), "rubric"),
        _json_dump(data.get("knowledge_points", []), "knowledge_points"),
        _json_dump(data.get("question_types", []), "question_types"),
        _json_dump(data.get("thinking_methods", []), "thinking_methods"),
        _json_dump(data.get("literacies", []), "literacies"),
        data.get("difficulty", "basic"),
        _json_dump(data.get("sources", []), "sources"),
        _json_dump(variation, "variation") if variation is not None else None,
        _json_dump(data.get("ai_info", {}), "ai_info"),
        "draft",
        data.get("ownership", "local"),
        data.get("owner_account_id"),
        content_hash,
        _json_dump(data.get("original_image_refs", []), "original_image_refs"),
        1,
        now,
        now,
    )


def create_question_checked(
    conn: sqlite3.Connection,
    data: dict[str, object],
    check: QuestionCreateCheck,
) -> dict[str, object]:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“算哈希 → 去重 → 校验回调 → 新建 → 回读”。

    顺序：先按 :func:`compute_content_hash` 计算哈希；再在同一写事务内查询
    ``content_hash`` 是否已被占用（按 ``id`` 升序取第一条），命中即抛
    :class:`app.errors.ConflictError`（409 ``QUESTION_DUPLICATE``，
    ``details={"existing_id": 已有题目 id}``）；未命中才调用 ``check(conn, data)`` 做变式关系
    等业务校验；通过后 INSERT（``status='draft'``、``version=1``、``created_at=updated_at=now``）
    并回读。``BEGIN IMMEDIATE`` 写锁使并发相同内容创建串行化，后到者看到已有行并得到 409。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已校验的创建字段字典（枚举用字符串值，JSON 列用 Python 对象）。
        check: 校验回调，接收连接与创建数据；不通过时抛出 :class:`app.errors.AppError`，
            事务整体回滚、不写入任何行。

    返回:
        完整的题目行字典（JSON 列已反序列化）。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：JSON 列无法序列化。
        :class:`app.errors.ConflictError`：内容哈希已存在（409 ``QUESTION_DUPLICATE``）。
        :class:`app.errors.AppError`：回调抛出的业务错误，或数据库约束失败的兜底转译。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    content_hash = compute_content_hash(data)
    question_id = new_question_id()
    now = now_utc_iso()
    values = _question_insert_values(question_id, now, data, content_hash)
    try:
        with transaction(conn):
            existing_id = find_duplicate_question_id(conn, content_hash)
            if existing_id is not None:
                raise ConflictError(
                    "QUESTION_DUPLICATE",
                    _DUPLICATE_MESSAGE,
                    {"existing_id": existing_id},
                )
            check(conn, data)
            conn.execute(_INSERT_QUESTION_SQL, values)
            row = conn.execute(f"{_SELECT_QUESTION_SQL} WHERE id = ?", (question_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的题目回读失败")
    return _decode_row(row)


def _build_question_assignments(patch: Mapping[str, object]) -> tuple[str, list[object]]:
    """校验题目 ``patch`` 并生成 UPDATE 的 SET 片段与参数列表。

    ``patch`` 必须非空且键全部属于 :data:`QUESTION_UPDATABLE_COLUMNS`；SET 片段只由白名单
    列名生成，值放进参数列表。JSON 列写入前序列化（``variation`` 的 None 原样绑定为
    SQL NULL，其余 JSON 列不可为 None）；``owner_account_id`` 的 None 原样绑定为 SQL NULL。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列，或列值不合法。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(QUESTION_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    assignments: list[str] = []
    values: list[object] = []
    for column in QUESTION_UPDATABLE_COLUMNS:
        if column not in patch:
            continue
        value = patch[column]
        if column in _QUESTION_JSON_COLUMNS:
            if value is None:
                if column != "variation":
                    raise ValueError(f"列 {column} 不可为 null")
                values.append(None)
            else:
                values.append(_json_dump(value, column))
        else:
            values.append(value)
        assignments.append(f"{column} = ?")
    return ", ".join(assignments), values


def update_question_checked(
    conn: sqlite3.Connection,
    question_id: str,
    patch: dict[str, object],
    check: QuestionUpdateCheck,
) -> dict[str, object] | None:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成“读取 → 合并 → 重算/去重 → 校验 → 更新 → 回读”。

    事务内先按主键读取**最新已提交行**；题目不存在时不调用 ``check``，直接返回 ``None``。
    合并 ``merged = {现有行, patch}`` 后：

    - 若 ``patch`` 含任一哈希输入字段（:data:`QUESTION_HASH_FIELDS`），按
      :func:`compute_content_hash` 重算哈希，并在同一事务内与 ``id <> 当前题目`` 的其他题目
      比对；重复即抛 409 ``QUESTION_DUPLICATE``（``details={"existing_id": 对方 id}``）并
      整体回滚、数据不变；与自身哈希相同不报。未改哈希输入字段时哈希保持不变。
    - 调用 ``check(conn, question_id, merged)`` 做变式关系等业务校验；抛出的任何异常都会让
      整个事务回滚、数据不变，然后原样传播。
    - 写入：白名单列 UPDATE，必要时附带重算的 ``content_hash``；``updated_at`` 刷新为当前
      UTC 毫秒、``version = version + 1``；最后回读整行。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        question_id: 题目 ID。
        patch: 仅含要修改的列（None 表示清空可空列 ``variation``/``owner_account_id``）。
        check: 校验回调，接收连接、当前题目 ID 与合并后的完整字段字典；不通过时抛出
            :class:`app.errors.AppError`，事务回滚。

    返回:
        更新后的完整行字典；题目不存在时为 ``None``。

    异常:
        ``TypeError``：``check`` 不可调用。
        ``ValueError``：``patch`` 为空、含白名单之外的列或列值不合法。
        :class:`app.errors.ConflictError`：重算后的内容哈希与其他题目重复（409
            ``QUESTION_DUPLICATE``）。
        :class:`app.errors.AppError`：回调抛出的业务错误，或数据库约束失败的兜底转译。
    """
    if not callable(check):
        raise TypeError("check 必须是可调用对象")
    set_clause, values = _build_question_assignments(patch)
    recompute_hash = any(field in patch for field in QUESTION_HASH_FIELDS)
    try:
        with transaction(conn):
            current = conn.execute(
                f"{_SELECT_QUESTION_SQL} WHERE id = ?", (question_id,)
            ).fetchone()
            if current is None:
                return None
            existing = _decode_row(current)
            merged: dict[str, object] = {**existing, **patch}
            assignments = set_clause
            assignment_values: list[object] = list(values)
            if recompute_hash:
                new_hash = compute_content_hash(merged)
                duplicate_id = find_duplicate_question_id(conn, new_hash, exclude_id=question_id)
                if duplicate_id is not None:
                    raise ConflictError(
                        "QUESTION_DUPLICATE",
                        _DUPLICATE_MESSAGE,
                        {"existing_id": duplicate_id},
                    )
                assignments += ", content_hash = ?"
                assignment_values.append(new_hash)
            check(conn, question_id, merged)
            now = now_utc_iso()
            conn.execute(
                f"UPDATE questions SET {assignments}, updated_at = ?, version = version + 1 "
                "WHERE id = ?",
                (*assignment_values, now, question_id),
            )
            row = conn.execute(f"{_SELECT_QUESTION_SQL} WHERE id = ?", (question_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    return _decode_row(row) if row is not None else None


def delete_question_checked(
    conn: sqlite3.Connection,
    question_id: str,
    check: QuestionDeleteCheck | None = None,
) -> bool:
    """在单个 ``BEGIN IMMEDIATE`` 事务内删除题目（有变式子题引用时拒绝），返回是否删到行。

    事务内先确认题目存在（不存在返回 ``False``，不调用 ``check``）；再执行可选的
    ``check(conn, question_id)``；随后检查是否有其他题目的 ``variation.parent_id`` 等于该
    ID（``json_extract(variation, '$.parent_id') = ?``）：存在即抛
    :class:`app.errors.ConflictError`（409 ``QUESTION_HAS_VARIANTS``、``details={}``）并
    回滚，父题与子题都保持不变；否则执行 DELETE。清除子题的变式关系（``variation: null``）
    或先删除子题后，父题才可删除。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        question_id: 题目 ID。
        check: 可选校验回调，接收连接与题目 ID；不通过时抛出 :class:`app.errors.AppError`，
            事务回滚。

    返回:
        删除成功为 ``True``；题目不存在为 ``False``。

    异常:
        ``TypeError``：``check`` 非空且不可调用。
        :class:`app.errors.ConflictError`：仍有其他题目以它为父题（409 ``QUESTION_HAS_VARIANTS``）。
        :class:`app.errors.AppError`：回调抛出的业务错误，或数据库约束失败的兜底转译。
    """
    if check is not None and not callable(check):
        raise TypeError("check 必须是可调用对象")
    try:
        with transaction(conn):
            exists = conn.execute(
                "SELECT 1 FROM questions WHERE id = ? LIMIT 1", (question_id,)
            ).fetchone()
            if exists is None:
                return False
            if check is not None:
                check(conn, question_id)
            child = conn.execute(_VARIANTS_EXIST_SQL, (question_id,)).fetchone()
            if child is not None:
                raise ConflictError("QUESTION_HAS_VARIANTS", _HAS_VARIANTS_MESSAGE)
            conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    return True


def list_questions(
    conn: sqlite3.Connection,
    *,
    subject: str | None = None,
    question_form: str | None = None,
    difficulty: str | None = None,
    status: str | None = None,
    ownership: str | None = None,
    knowledge_point: str | None = None,
    content_hash: str | None = None,
    parent_id: str | None = None,
    variation_type: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出题目（``id`` 升序，游标分页），返回 ``(items, next_cursor, total)``。

    过滤片段只由固定白名单列名/固定 SQL 模板生成，值一律通过 ``?`` 绑定：

    - 标量列 ``subject``/``question_form``/``difficulty``/``status``/``ownership``/
      ``content_hash`` 用 ``列 = ?``；
    - ``knowledge_point`` 用 ``EXISTS (SELECT 1 FROM json_each(questions.knowledge_points)
      WHERE value = ?)`` 精确匹配数组元素（不做前缀/子串匹配）；
    - ``parent_id`` 用 ``json_extract(variation, '$.parent_id') = ?``；
    - ``variation_type`` 用 ``json_extract(variation, '$.variation_type') = ?``；
    - ``cursor`` 为上一页返回的最后一项 ID，下一页取 ``id > cursor``；``LIMIT limit + 1``
      用于判断是否还有下一页，只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``。

    参数:
        conn: SQLite 连接。
        subject: 按学科过滤；None 不过滤。
        question_form: 作答形式过滤；None 不过滤。
        difficulty: 难度标签过滤；None 不过滤。
        status: 审核状态过滤；None 不过滤。
        ownership: 归属过滤；None 不过滤。
        knowledge_point: 知识点 ID 过滤（``knowledge_points`` 数组包含该元素才命中）。
        content_hash: 按内容哈希精确过滤；None 不过滤。
        parent_id: 按变式父题 ID 过滤（直接子题）；None 不过滤。
        variation_type: 按变式类型过滤（匹配 ``variation.variation_type``）；None 不过滤。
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
        ("subject", subject),
        ("question_form", question_form),
        ("difficulty", difficulty),
        ("status", status),
        ("ownership", ownership),
        ("content_hash", content_hash),
    ):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    if knowledge_point is not None:
        filters.append(
            "EXISTS (SELECT 1 FROM json_each(questions.knowledge_points) WHERE value = ?)"
        )
        params.append(knowledge_point)
    if parent_id is not None:
        filters.append("json_extract(variation, '$.parent_id') = ?")
        params.append(parent_id)
    if variation_type is not None:
        filters.append("json_extract(variation, '$.variation_type') = ?")
        params.append(variation_type)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(f"SELECT COUNT(*) AS n FROM questions{count_where}", params).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_QUESTION_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


__all__ = [
    "QUESTION_COLUMNS",
    "QUESTION_HASH_FIELDS",
    "QUESTION_UPDATABLE_COLUMNS",
    "VARIATION_CHAIN_MAX_DEPTH",
    "compute_content_hash",
    "count_variants",
    "create_question_checked",
    "delete_question_checked",
    "find_duplicate_question_id",
    "get_question",
    "list_questions",
    "new_question_id",
    "now_utc_iso",
    "question_exists",
    "update_question_checked",
    "variation_parent_chain_contains",
]


def create_question_in_transaction(
    conn: sqlite3.Connection,
    data: Mapping[str, object],
) -> dict[str, object]:
    """在调用方已开启的事务内新建一道草稿题（按内容哈希去重）并回读。

    供录入管线“提交审核”等需要把建题与其他写入放进同一事务的调用方复用；本函数自身
    不开启/提交/回滚事务（不调用 :func:`transaction`），异常由调用方的事务上下文回滚。

    流程：按 :func:`compute_content_hash` 计算哈希 → :func:`find_duplicate_question_id`
    查重（命中即抛 409 ``QUESTION_DUPLICATE``，``details={"existing_id": 已有题目 id}``）→
    用 :func:`_question_insert_values` 组装 INSERT（``status='draft'``、``version=1``、
    ``created_at=updated_at=now``）→ 回读并解码整行。

    参数:
        conn: 处于事务中的 SQLite 连接（由调用方负责 ``BEGIN IMMEDIATE``/提交/回滚）。
        data: 已校验的创建字段字典（枚举用字符串值，JSON 列用 Python 对象；口径同
            :func:`create_question_checked`）。

    返回:
        完整的题目行字典（JSON 列已反序列化）。

    异常:
        :class:`app.errors.ConflictError`：内容哈希已存在（409 ``QUESTION_DUPLICATE``）。
        :class:`app.errors.AppError`：数据库约束失败的兜底转译（不泄漏 SQL 细节）。
        ``ValueError``：JSON 列无法序列化。
    """
    content_hash = compute_content_hash(data)
    existing_id = find_duplicate_question_id(conn, content_hash)
    if existing_id is not None:
        raise ConflictError(
            "QUESTION_DUPLICATE",
            _DUPLICATE_MESSAGE,
            {"existing_id": existing_id},
        )
    question_id = new_question_id()
    now = now_utc_iso()
    values = _question_insert_values(question_id, now, data, content_hash)
    try:
        conn.execute(_INSERT_QUESTION_SQL, values)
        row = conn.execute(f"{_SELECT_QUESTION_SQL} WHERE id = ?", (question_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的题目回读失败")
    return _decode_row(row)
