"""S3-D 功能闭环仓储层：回响四阶 / 练习会话 / 批阅台 / 选题单 / 新题型落库。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI；所有 SQL
参数化，列名/表名只来自本模块的硬编码常量，写操作都在
:func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE`` 事务内完成。

约定
----
- 个人数据（echo / practice / grading / selection）按 ``user_id`` 归属账号：仓储层读/写
  函数都要求传入 ``user_id``；不存在与不属于该账号在仓储层返回 ``None`` / 不命中，由
  API 层区分 404 与 403。
- 新题型（``new_question_types``）是总库内容：公开只读，Bearer 写草稿；``status`` 只由
  服务端固定为 ``draft``，本模块不提供状态流转入口（留给把关台）。公开读只返回审核
  通过类状态（:data:`NQT_PUBLIC_STATUSES`：``approved``/``approved_with_changes``）；
  草稿/待审/驳回/下架仅创建者本人与管理员可见（列表过滤与详情判定由 API 层传参）。
- 列表函数统一返回 ``(items, next_cursor, total)``：``total`` 是满足过滤条件的全量计数
  （``SELECT COUNT(*)``，不受 ``cursor``/``limit`` 分页影响），供客户端显示真实总数。
- 时间统一用 :func:`app.repositories.knowledge.now_utc_iso`（UTC 毫秒 ISO 8601）。
- 本模块不写日志，也不把用户输入原文放进异常消息；业务错误码见各函数文档。
"""

from __future__ import annotations

import json
import sqlite3
import unicodedata
import uuid
from datetime import datetime
from typing import Any

from app.db.transaction import transaction
from app.errors import AppError, ConflictError, NotFoundError, UnprocessableError
from app.repositories.knowledge import now_utc_iso
from app.repositories.questions import get_question
from app.repositories.rubrics import get_rubric
from app.schemas.questions import default_question_ai_info

# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------

_INTERNAL_ERROR_MESSAGE = "Internal server error"
_VALIDATION_ERROR_MESSAGE = "Validation error"
_QUESTION_NOT_FOUND_MESSAGE = "Question not found"


def _validation_error(field: str) -> UnprocessableError:
    """构造业务校验失败的 422 异常（只暴露安全的字段名，不回显输入原文）。"""
    return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE, {"field": field})


def _question_not_found(details: dict[str, object] | None = None) -> NotFoundError:
    """构造统一的题目 404 异常（``QUESTION_NOT_FOUND``）。"""
    return NotFoundError("QUESTION_NOT_FOUND", _QUESTION_NOT_FOUND_MESSAGE, details)


def _json_dump(value: object) -> str:
    """把 JSON 值序列化为文本（``ensure_ascii=False`` 保留中文，禁止 NaN/Infinity）。"""
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("值无法序列化为 JSON") from exc


def _json_load(raw: object) -> Any:
    """把库中 JSON 文本解析为 Python 对象；已是对象或 NULL 时原样返回。"""
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def _new_id(prefix: str) -> str:
    """生成不可猜测的 ID：``prefix`` 加 32 位小写十六进制（uuid4）。"""
    return f"{prefix}_{uuid.uuid4().hex}"


def new_echo_item_id() -> str:
    """回响条目 ID（``ei_`` + uuid4 hex）。"""
    return _new_id("ei")


def new_echo_event_id() -> str:
    """回响流转事件 ID（``ee_`` + uuid4 hex）。"""
    return _new_id("ee")


def new_practice_session_id() -> str:
    """练习会话 ID（``ps_`` + uuid4 hex）。"""
    return _new_id("ps")


def new_practice_answer_id() -> str:
    """练习作答 ID（``pa_`` + uuid4 hex）。"""
    return _new_id("pa")


def new_grading_session_id() -> str:
    """批阅会话 ID（``gs_`` + uuid4 hex）。"""
    return _new_id("gs")


def new_grading_point_id() -> str:
    """批阅采分点 ID（``gp_`` + uuid4 hex）。"""
    return _new_id("gp")


def new_selection_sheet_id() -> str:
    """选题单 ID（``ss_`` + uuid4 hex）。"""
    return _new_id("ss")


def new_new_question_type_id() -> str:
    """新题型 ID（``nqt_`` + uuid4 hex）。"""
    return _new_id("nqt")


def new_audit_id() -> str:
    """审计记录 ID（``al_`` + uuid4 hex，与把关台/内容写接口同口径）。"""
    return _new_id("al")


# ===========================================================================
# 一、回响四阶
# ===========================================================================

ECHO_ITEM_COLUMNS: tuple[str, ...] = (
    "id",
    "user_id",
    "question_id",
    "source",
    "stage",
    "status",
    "reason",
    "created_at",
    "updated_at",
)

_ECHO_ITEM_COLUMN_LIST: str = ", ".join(ECHO_ITEM_COLUMNS)
_SELECT_ECHO_ITEM_SQL: str = f"SELECT {_ECHO_ITEM_COLUMN_LIST} FROM echo_items"
_INSERT_ECHO_ITEM_SQL: str = (
    f"INSERT INTO echo_items ({_ECHO_ITEM_COLUMN_LIST}) "
    f"VALUES ({', '.join('?' for _ in ECHO_ITEM_COLUMNS)})"
)

_ECHO_EVENT_COLUMNS: tuple[str, ...] = (
    "id",
    "item_id",
    "user_id",
    "event_type",
    "from_stage",
    "to_stage",
    "from_status",
    "to_status",
    "passed",
    "note",
    "created_at",
)
_INSERT_ECHO_EVENT_SQL: str = (
    f"INSERT INTO echo_events ({', '.join(_ECHO_EVENT_COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in _ECHO_EVENT_COLUMNS)})"
)

ECHO_STATUSES: tuple[str, ...] = ("pending", "doing", "mastered", "dropped")
ECHO_ACTIVE_STATUSES: tuple[str, ...] = ("pending", "doing", "mastered")


def _decode_echo_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``echo_items`` 行转换为字典。"""
    return {column: row[column] for column in ECHO_ITEM_COLUMNS}


def get_echo_item(conn: sqlite3.Connection, item_id: str) -> dict[str, object] | None:
    """按 ID 读取回响条目（含 ``user_id``，不做归属判断）；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_ECHO_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    return _decode_echo_row(row) if row is not None else None


def find_active_echo_item(
    conn: sqlite3.Connection, user_id: str, question_id: str
) -> dict[str, object] | None:
    """查找账号在某题上的 active（未 dropped）回响条目；没有返回 ``None``。"""
    row = conn.execute(
        f"{_SELECT_ECHO_ITEM_SQL} WHERE user_id = ? AND question_id = ? AND status <> 'dropped'",
        (user_id, question_id),
    ).fetchone()
    return _decode_echo_row(row) if row is not None else None


def _insert_echo_event(
    conn: sqlite3.Connection,
    *,
    item_id: str,
    user_id: str,
    event_type: str,
    now: str,
    from_stage: int | None = None,
    to_stage: int | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    passed: bool | None = None,
    note: str | None = None,
) -> None:
    """在调用方事务内追加一条回响流转事件。"""
    conn.execute(
        _INSERT_ECHO_EVENT_SQL,
        (
            new_echo_event_id(),
            item_id,
            user_id,
            event_type,
            from_stage,
            to_stage,
            from_status,
            to_status,
            None if passed is None else (1 if passed else 0),
            note,
            now,
        ),
    )


def _upsert_echo_in_tx(
    conn: sqlite3.Connection,
    user_id: str,
    question_id: str,
    source: str,
    reason: str | None,
    now: str,
) -> tuple[dict[str, object], bool]:
    """在调用方事务内“取或建”active 回响条目，返回 ``(row, created)``。

    同账号同题已有 active（``status <> 'dropped'``）条目时直接返回已有条目（``created=False``，
    不改动任何字段）；否则新建 ``stage=1/status=pending`` 条目并写一条 ``created`` 事件。
    调用方负责保证题目存在（外键失败会抛 ``IntegrityError``）。
    """
    existing = find_active_echo_item(conn, user_id, question_id)
    if existing is not None:
        return existing, False
    item_id = new_echo_item_id()
    conn.execute(
        _INSERT_ECHO_ITEM_SQL,
        (item_id, user_id, question_id, source, 1, "pending", reason, now, now),
    )
    _insert_echo_event(
        conn,
        item_id=item_id,
        user_id=user_id,
        event_type="created",
        to_stage=1,
        to_status="pending",
        note=reason,
        now=now,
    )
    row = conn.execute(f"{_SELECT_ECHO_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的回响条目回读失败")
    return _decode_echo_row(row), True


def create_or_get_echo_item(
    conn: sqlite3.Connection,
    user_id: str,
    question_id: str,
    source: str,
    reason: str | None,
) -> tuple[dict[str, object], bool]:
    """加入回响（幂等）：同账号同题已有 active 条目时返回已有条目，不重复建。

    题目不存在 → 404 ``QUESTION_NOT_FOUND``；并发插入命中部分唯一索引
    ``uq_echo_items_active`` 时回读已有 active 条目（仍幂等）。

    返回:
        ``(row, created)``：``created=True`` 表示本次新建。
    """
    try:
        with transaction(conn):
            if get_question(conn, question_id) is None:
                raise _question_not_found()
            return _upsert_echo_in_tx(conn, user_id, question_id, source, reason, now_utc_iso())
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed" in str(exc):
            existing = find_active_echo_item(conn, user_id, question_id)
            if existing is not None:
                return existing, False
            raise ConflictError("ECHO_CONFLICT", "Echo item conflicts with existing data") from exc
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc


def list_echo_items(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    status: str | None = None,
    stage: int | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出指定账号的回响条目（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    过滤：``status``/``stage`` 精确匹配（None 不过滤）；``cursor`` 为上一页最后一项的
    ``id``，下一页取 ``id > cursor``；``LIMIT limit + 1`` 判断是否还有下一页；``total``
    为满足过滤条件的总条数（不含 ``cursor``/``limit`` 约束，``SELECT COUNT(*)``）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = ["user_id = ?"]
    params: list[object] = [user_id]
    if status is not None:
        filters.append("status = ?")
        params.append(status)
    if stage is not None:
        filters.append("stage = ?")
        params.append(stage)
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM echo_items WHERE {' AND '.join(filters)}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    sql = f"{_SELECT_ECHO_ITEM_SQL} WHERE {' AND '.join(filters)} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_echo_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def update_echo_item(
    conn: sqlite3.Connection,
    item_id: str,
    user_id: str,
    patch: dict[str, object],
) -> dict[str, object] | None:
    """在写事务内更新回响条目的 ``status``/``reason`` 并回读；不属于该账号返回 ``None``。

    只允许 ``status``/``reason``（白名单）；``stage`` 只能经 :func:`advance_echo_item` 改变。
    状态变化时写事件（``mastered`` 或 ``status_changed``）；仅备注变化写 ``updated``。
    把 ``dropped`` 条目恢复为 active 时若同题已有另一条 active 条目，部分唯一索引冲突 →
    409 ``ECHO_CONFLICT``（不修改任何数据）。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - {"status", "reason"}:
        raise ValueError("patch 含不可更新的列")
    try:
        with transaction(conn):
            current = get_echo_item(conn, item_id)
            if current is None or str(current["user_id"]) != user_id:
                return None
            old_status = str(current["status"])
            old_stage = int(str(current["stage"]))
            old_reason = current["reason"]
            new_status = str(patch["status"]) if "status" in patch else old_status
            new_reason = patch["reason"] if "reason" in patch else old_reason
            now = now_utc_iso()
            conn.execute(
                "UPDATE echo_items SET status = ?, reason = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (new_status, new_reason, now, item_id, user_id),
            )
            if new_status != old_status:
                event_type = "mastered" if new_status == "mastered" else "status_changed"
                _insert_echo_event(
                    conn,
                    item_id=item_id,
                    user_id=user_id,
                    event_type=event_type,
                    from_stage=old_stage,
                    to_stage=old_stage,
                    from_status=old_status,
                    to_status=new_status,
                    now=now,
                )
            elif new_reason != old_reason:
                _insert_echo_event(
                    conn,
                    item_id=item_id,
                    user_id=user_id,
                    event_type="updated",
                    from_stage=old_stage,
                    to_stage=old_stage,
                    from_status=old_status,
                    to_status=new_status,
                    note=new_reason if isinstance(new_reason, str) else None,
                    now=now,
                )
            row = conn.execute(f"{_SELECT_ECHO_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ConflictError(
                "ECHO_CONFLICT",
                "Another active echo item exists for this question",
                {"field": "status"},
            ) from exc
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc
    return _decode_echo_row(row) if row is not None else None


def advance_echo_item(
    conn: sqlite3.Connection,
    item_id: str,
    user_id: str,
    passed: bool,
    note: str | None = None,
) -> dict[str, object] | None:
    """在写事务内推进一阶并回读；不属于该账号返回 ``None``。

    流转规则（仅 ``pending``/``doing`` 可推进，``mastered``/``dropped`` → 409
    ``ECHO_NOT_ADVANCEABLE``）：

    - ``passed=True`` 且 ``stage < 4``：``stage+1``，状态置 ``doing``（事件 ``advanced``）；
    - ``passed=True`` 且 ``stage == 4``：``stage`` 保持 4，状态置 ``mastered``（事件
      ``mastered``）；
    - ``passed=False``：回落一阶 ``stage = max(1, stage - 1)``，状态置 ``doing``（事件
      ``regressed``；stage 1 不通过保持 stage 1）。

    ``note`` 非 None 时覆盖 ``reason``；事件里记录本次 ``passed`` 与 ``note``。
    """
    with transaction(conn):
        current = get_echo_item(conn, item_id)
        if current is None or str(current["user_id"]) != user_id:
            return None
        status = str(current["status"])
        stage = int(str(current["stage"]))
        if status not in ("pending", "doing"):
            raise ConflictError(
                "ECHO_NOT_ADVANCEABLE",
                "Echo item cannot be advanced in its current status",
                {"status": status},
            )
        if passed:
            if stage >= 4:
                new_stage = 4
                new_status = "mastered"
                event_type = "mastered"
            else:
                new_stage = stage + 1
                new_status = "doing"
                event_type = "advanced"
        else:
            new_stage = max(1, stage - 1)
            new_status = "doing"
            event_type = "regressed"
        new_reason = note if note is not None else current["reason"]
        now = now_utc_iso()
        conn.execute(
            "UPDATE echo_items SET stage = ?, status = ?, reason = ?, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (new_stage, new_status, new_reason, now, item_id, user_id),
        )
        _insert_echo_event(
            conn,
            item_id=item_id,
            user_id=user_id,
            event_type=event_type,
            from_stage=stage,
            to_stage=new_stage,
            from_status=status,
            to_status=new_status,
            passed=passed,
            note=note,
            now=now,
        )
        row = conn.execute(f"{_SELECT_ECHO_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    return _decode_echo_row(row) if row is not None else None


def echo_summary(conn: sqlite3.Connection, user_id: str) -> dict[str, object]:
    """统计指定账号的回响分布：各 stage/status 计数与 ``to_redo``（待重做 = pending+doing）。

    ``by_stage`` 只统计未 dropped 的条目（含 mastered）；``by_status`` 统计全部状态；
    ``active`` = 未 dropped 条目数。
    """
    rows = conn.execute(
        "SELECT status, stage, COUNT(*) AS n FROM echo_items WHERE user_id = ? "
        "GROUP BY status, stage",
        (user_id,),
    ).fetchall()
    by_status: dict[str, int] = {name: 0 for name in ECHO_STATUSES}
    by_stage: dict[str, int] = {str(stage): 0 for stage in range(1, 5)}
    for row in rows:
        status = str(row["status"])
        stage = int(row["stage"])
        count = int(row["n"])
        by_status[status] = by_status.get(status, 0) + count
        if status != "dropped":
            by_stage[str(stage)] = by_stage.get(str(stage), 0) + count
    total = sum(by_status.values())
    active = total - by_status["dropped"]
    return {
        "total": total,
        "active": active,
        "to_redo": by_status["pending"] + by_status["doing"],
        "pending": by_status["pending"],
        "doing": by_status["doing"],
        "mastered": by_status["mastered"],
        "dropped": by_status["dropped"],
        "by_stage": by_stage,
        "by_status": by_status,
    }


# ===========================================================================
# 二、练习会话 / 热身小练
# ===========================================================================

PRACTICE_SESSION_COLUMNS: tuple[str, ...] = (
    "id",
    "user_id",
    "mode",
    "title",
    "question_ids",
    "status",
    "created_at",
    "finished_at",
)
_PRACTICE_SESSION_COLUMN_LIST: str = ", ".join(PRACTICE_SESSION_COLUMNS)
_SELECT_PRACTICE_SESSION_SQL: str = f"SELECT {_PRACTICE_SESSION_COLUMN_LIST} FROM practice_sessions"
_INSERT_PRACTICE_SESSION_SQL: str = (
    f"INSERT INTO practice_sessions ({_PRACTICE_SESSION_COLUMN_LIST}) "
    f"VALUES ({', '.join('?' for _ in PRACTICE_SESSION_COLUMNS)})"
)

PRACTICE_ANSWER_COLUMNS: tuple[str, ...] = (
    "id",
    "session_id",
    "question_id",
    "answer_json",
    "is_correct",
    "submitted_at",
    "order_index",
)
_PRACTICE_ANSWER_COLUMN_LIST: str = ", ".join(PRACTICE_ANSWER_COLUMNS)
_SELECT_PRACTICE_ANSWER_SQL: str = f"SELECT {_PRACTICE_ANSWER_COLUMN_LIST} FROM practice_answers"
_INSERT_PRACTICE_ANSWER_SQL: str = (
    f"INSERT INTO practice_answers ({_PRACTICE_ANSWER_COLUMN_LIST}) "
    f"VALUES ({', '.join('?' for _ in PRACTICE_ANSWER_COLUMNS)})"
)

#: 各模式默认标题（创建时未显式给 title 时使用）。
PRACTICE_DEFAULT_TITLES: dict[str, str] = {
    "warmup": "热身小练",
    "echo": "回响练习",
    "focus": "专注练习",
}

#: 练习抽题的题量下限/上限与默认值。
PRACTICE_MIN_QUESTIONS: int = 5
PRACTICE_MAX_QUESTIONS: int = 10
PRACTICE_DEFAULT_COUNT: int = 5

#: 主观题作答形式（不自动判分，``is_correct=None``）。
_SUBJECTIVE_FORMS: frozenset[str] = frozenset({"solution", "experiment"})


def _decode_practice_session_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``practice_sessions`` 行转换为字典（``question_ids`` 反序列化为列表）。"""
    item = {column: row[column] for column in PRACTICE_SESSION_COLUMNS}
    raw_ids = item["question_ids"]
    parsed = _json_load(raw_ids)
    item["question_ids"] = [str(qid) for qid in parsed] if isinstance(parsed, list) else []
    return item


def _decode_practice_answer_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``practice_answers`` 行转换为字典（``answer`` 为 JSON 值，``order`` 为提交顺序）。"""
    raw_correct = row["is_correct"]
    return {
        "id": row["id"],
        "session_id": row["session_id"],
        "question_id": row["question_id"],
        "answer": _json_load(row["answer_json"]),
        "is_correct": None if raw_correct is None else bool(raw_correct),
        "submitted_at": row["submitted_at"],
        "order": int(row["order_index"]),
    }


def _normalize_answer_text(value: str) -> str:
    """作答文本标准化：NFKC、小写、去掉空白与常见分隔符（,，;；、）。"""
    text = unicodedata.normalize("NFKC", value).lower()
    return "".join(ch for ch in text if not ch.isspace() and ch not in ",，;；、")


def judge_practice_answer(
    question_form: str, correct_answer: str, submitted: object
) -> bool | None:
    """自动判分（纯函数）：客观题返回 True/False，主观题或无法判定返回 ``None``。

    规则：``solution``/``experiment`` 不自动判分；``dict`` 作答无法判定；其余把提交值与
    参考答案做标准化比较（NFKC、小写、去空白与分隔符）。提交为数组时逐项标准化后排序
    拼接再比较（多选）；``None`` 视为空作答（错）；参考答案标准化后为空时返回 ``None``。
    """
    if question_form in _SUBJECTIVE_FORMS:
        return None
    if isinstance(submitted, dict):
        return None
    expected = _normalize_answer_text(correct_answer)
    if expected == "":
        return None
    if isinstance(submitted, list):
        pieces: list[str] = []
        for entry in submitted:
            if isinstance(entry, (dict, list)):
                return None
            pieces.append(_normalize_answer_text(str(entry)))
        actual = "".join(sorted(pieces))
    elif isinstance(submitted, bool):
        actual = "true" if submitted else "false"
    elif submitted is None:
        actual = ""
    elif isinstance(submitted, (str, int, float)):
        actual = _normalize_answer_text(str(submitted))
    else:
        return None
    return actual == expected


def create_practice_session(
    conn: sqlite3.Connection,
    user_id: str,
    *,
    mode: str,
    count: int,
    question_ids: list[str] | None,
    title: str | None,
) -> dict[str, object]:
    """在写事务内创建练习会话并回读。

    - ``question_ids`` 非 None：去重保序（1..10 题），逐题校验存在（404
      ``QUESTION_NOT_FOUND``）且 ``status=approved``（否则 422
      ``PRACTICE_QUESTION_NOT_APPROVED``）；忽略 ``count``。
    - ``question_ids`` 为 None：从 ``questions`` 表随机抽 ``count`` 道 approved 题；不足 →
      409 ``PRACTICE_INSUFFICIENT_QUESTIONS``（``details={"available", "requested"}``）。
    - ``title`` 省略时按模式取默认标题（热身小练 / 回响练习 / 专注练习）。
    """
    with transaction(conn):
        now = now_utc_iso()
        if question_ids is not None:
            selected: list[str] = []
            for qid in question_ids:
                if qid not in selected:
                    selected.append(qid)
            if not selected or len(selected) > PRACTICE_MAX_QUESTIONS:
                raise _validation_error("question_ids")
            for qid in selected:
                question = get_question(conn, qid)
                if question is None:
                    raise _question_not_found({"field": "question_ids"})
                if str(question["status"]) != "approved":
                    raise UnprocessableError(
                        "PRACTICE_QUESTION_NOT_APPROVED",
                        "Practice questions must be approved",
                        {"field": "question_ids"},
                    )
        else:
            rows = conn.execute(
                "SELECT id FROM questions WHERE status = 'approved' ORDER BY RANDOM() LIMIT ?",
                (count,),
            ).fetchall()
            selected = [str(row["id"]) for row in rows]
            if len(selected) < count:
                raise ConflictError(
                    "PRACTICE_INSUFFICIENT_QUESTIONS",
                    "Not enough approved questions",
                    {"available": len(selected), "requested": count},
                )
        session_id = new_practice_session_id()
        title_value = title if title else PRACTICE_DEFAULT_TITLES.get(mode, "练习")
        conn.execute(
            _INSERT_PRACTICE_SESSION_SQL,
            (
                session_id,
                user_id,
                mode,
                title_value,
                _json_dump(selected),
                "active",
                now,
                None,
            ),
        )
        row = conn.execute(f"{_SELECT_PRACTICE_SESSION_SQL} WHERE id = ?", (session_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的练习会话回读失败")
    return _decode_practice_session_row(row)


def get_practice_session(conn: sqlite3.Connection, session_id: str) -> dict[str, object] | None:
    """按 ID 读取练习会话（含 ``user_id``，不做归属判断）；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_PRACTICE_SESSION_SQL} WHERE id = ?", (session_id,)).fetchone()
    return _decode_practice_session_row(row) if row is not None else None


def list_practice_sessions(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    status: str | None = None,
    mode: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出指定账号的练习会话（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不含分页约束）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = ["user_id = ?"]
    params: list[object] = [user_id]
    if status is not None:
        filters.append("status = ?")
        params.append(status)
    if mode is not None:
        filters.append("mode = ?")
        params.append(mode)
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM practice_sessions WHERE {' AND '.join(filters)}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    sql = f"{_SELECT_PRACTICE_SESSION_SQL} WHERE {' AND '.join(filters)} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_practice_session_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def _practice_question_view(question: dict[str, object]) -> dict[str, object]:
    """把题目行裁剪为练习会话中的题目摘要（不含答案/解析/评分细则）。"""
    return {
        "id": question["id"],
        "subject": question["subject"],
        "question_form": question["question_form"],
        "stem": question["stem"],
        "options": question["options"],
        "difficulty": question["difficulty"],
        "knowledge_points": question["knowledge_points"],
        "question_types": question["question_types"],
        "status": question["status"],
    }


def get_practice_detail(
    conn: sqlite3.Connection, session: dict[str, object]
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """读取练习会话的题目摘要列表与作答列表（作答按 ``order`` 升序）。"""
    questions: list[dict[str, object]] = []
    raw_ids = session.get("question_ids")
    for qid in raw_ids if isinstance(raw_ids, list) else []:
        question = get_question(conn, str(qid))
        if question is not None:
            questions.append(_practice_question_view(question))
    rows = conn.execute(
        f"{_SELECT_PRACTICE_ANSWER_SQL} WHERE session_id = ? ORDER BY order_index ASC",
        (session["id"],),
    ).fetchall()
    answers = [_decode_practice_answer_row(row) for row in rows]
    return questions, answers


def submit_practice_answer(
    conn: sqlite3.Connection,
    session_id: str,
    user_id: str,
    question_id: str,
    answer: object,
) -> dict[str, object] | None:
    """在写事务内提交/覆盖一题作答并回读；会话不存在或不属于该账号返回 ``None``。

    规则：会话必须 ``active``（否则 409 ``PRACTICE_SESSION_FINISHED``）；``question_id``
    必须属于会话（否则 422 ``PRACTICE_QUESTION_NOT_IN_SESSION``）；同一题重复作答覆盖
    原答案并重新判分（``order`` 不变）；新题按提交顺序追加 ``order = max + 1``。
    自动判分见 :func:`judge_practice_answer`。
    """
    try:
        with transaction(conn):
            row = conn.execute(
                f"{_SELECT_PRACTICE_SESSION_SQL} WHERE id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            session = _decode_practice_session_row(row)
            if str(session["user_id"]) != user_id:
                return None
            if str(session["status"]) != "active":
                raise ConflictError(
                    "PRACTICE_SESSION_FINISHED",
                    "Practice session is already finished",
                    {"status": str(session["status"])},
                )
            member_ids = session["question_ids"]
            if not isinstance(member_ids, list) or question_id not in member_ids:
                raise UnprocessableError(
                    "PRACTICE_QUESTION_NOT_IN_SESSION",
                    "Question is not part of this practice session",
                    {"field": "question_id"},
                )
            question = get_question(conn, question_id)
            if question is None:
                raise _question_not_found()
            is_correct = judge_practice_answer(
                str(question["question_form"]), str(question["answer"]), answer
            )
            correct_value = None if is_correct is None else (1 if is_correct else 0)
            now = now_utc_iso()
            existing = conn.execute(
                "SELECT id FROM practice_answers WHERE session_id = ? AND question_id = ?",
                (session_id, question_id),
            ).fetchone()
            if existing is not None:
                answer_id = str(existing["id"])
                conn.execute(
                    "UPDATE practice_answers SET answer_json = ?, is_correct = ?, "
                    "submitted_at = ? WHERE id = ?",
                    (_json_dump(answer), correct_value, now, answer_id),
                )
            else:
                answer_id = new_practice_answer_id()
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(order_index), 0) AS m FROM practice_answers "
                    "WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                next_order = int(max_row["m"]) + 1 if max_row is not None else 1
                conn.execute(
                    _INSERT_PRACTICE_ANSWER_SQL,
                    (
                        answer_id,
                        session_id,
                        question_id,
                        _json_dump(answer),
                        correct_value,
                        now,
                        next_order,
                    ),
                )
            out = conn.execute(
                f"{_SELECT_PRACTICE_ANSWER_SQL} WHERE id = ?", (answer_id,)
            ).fetchone()
    except sqlite3.IntegrityError as exc:
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc
    if out is None:  # pragma: no cover - 同一事务内刚写入的行必定可读
        raise RuntimeError("练习作答回读失败")
    return _decode_practice_answer_row(out)


def finish_practice_session(
    conn: sqlite3.Connection,
    session_id: str,
    user_id: str,
    echo_wrong: bool = False,
) -> dict[str, object] | None:
    """在写事务内交卷（幂等）并回读；会话不存在或不属于该账号返回 ``None``。

    首次交卷：``status`` 置 ``finished``、写 ``finished_at``；``echo_wrong=True`` 时把
    ``is_correct=0`` 的作答写入回响（``source="practice"``、错因默认「练习错题」；按
    user+question active 幂等，不重复建）。已交卷的会话直接返回当前行（不改
    ``finished_at``、不重复写回响）。
    """
    with transaction(conn):
        row = conn.execute(f"{_SELECT_PRACTICE_SESSION_SQL} WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            return None
        session = _decode_practice_session_row(row)
        if str(session["user_id"]) != user_id:
            return None
        if str(session["status"]) == "finished":
            return session
        now = now_utc_iso()
        conn.execute(
            "UPDATE practice_sessions SET status = 'finished', finished_at = ? "
            "WHERE id = ? AND user_id = ?",
            (now, session_id, user_id),
        )
        if echo_wrong:
            wrong_rows = conn.execute(
                "SELECT question_id FROM practice_answers WHERE session_id = ? "
                "AND is_correct = 0 ORDER BY order_index ASC",
                (session_id,),
            ).fetchall()
            for wrong_row in wrong_rows:
                _upsert_echo_in_tx(
                    conn,
                    user_id,
                    str(wrong_row["question_id"]),
                    "practice",
                    "练习错题",
                    now,
                )
        updated = conn.execute(
            f"{_SELECT_PRACTICE_SESSION_SQL} WHERE id = ?", (session_id,)
        ).fetchone()
    return _decode_practice_session_row(updated) if updated is not None else None


def build_practice_summary(
    session: dict[str, object], answers: list[dict[str, object]]
) -> dict[str, object]:
    """由会话与作答列表构造交卷汇总（纯函数）：对错/得分/用时。

    每题 1 分（``score`` = 正确数，``max_score`` = 总题数）；``accuracy = score / max_score``
    （总题数为 0 时为 None）；``duration_seconds`` 为 ``created_at`` 到 ``finished_at`` 的
    整数秒（未交卷时为 0）。
    """
    raw_ids = session.get("question_ids")
    total = len(raw_ids) if isinstance(raw_ids, list) else 0
    answered = len(answers)
    correct = sum(1 for item in answers if item.get("is_correct") is True)
    wrong = sum(1 for item in answers if item.get("is_correct") is False)
    pending = sum(1 for item in answers if item.get("is_correct") is None)
    unanswered = max(0, total - answered)
    duration_seconds = 0
    finished_at = session.get("finished_at")
    if finished_at:
        try:
            start = datetime.fromisoformat(str(session.get("created_at")))
            end = datetime.fromisoformat(str(finished_at))
            duration_seconds = max(0, int((end - start).total_seconds()))
        except ValueError:
            duration_seconds = 0
    accuracy = round(correct / total, 4) if total > 0 else None
    return {
        "session_id": session["id"],
        "status": session["status"],
        "total": total,
        "answered": answered,
        "correct": correct,
        "wrong": wrong,
        "pending": pending,
        "unanswered": unanswered,
        "score": float(correct),
        "max_score": float(total),
        "accuracy": accuracy,
        "started_at": session["created_at"],
        "finished_at": finished_at,
        "duration_seconds": duration_seconds,
    }


# ===========================================================================
# 三、批阅台（阅笺）
# ===========================================================================

GRADING_SESSION_COLUMNS: tuple[str, ...] = (
    "id",
    "user_id",
    "question_id",
    "rubric_id",
    "asset_id",
    "recognized_text",
    "status",
    "has_rubric",
    "score",
    "full_score",
    "summary",
    "echo_item_id",
    "writeback_at",
    "created_at",
    "updated_at",
    "finalized_at",
)
_GRADING_SESSION_COLUMN_LIST: str = ", ".join(GRADING_SESSION_COLUMNS)
_SELECT_GRADING_SESSION_SQL: str = f"SELECT {_GRADING_SESSION_COLUMN_LIST} FROM grading_sessions"
_INSERT_GRADING_SESSION_SQL: str = (
    f"INSERT INTO grading_sessions ({_GRADING_SESSION_COLUMN_LIST}) "
    f"VALUES ({', '.join('?' for _ in GRADING_SESSION_COLUMNS)})"
)

GRADING_POINT_COLUMNS: tuple[str, ...] = (
    "id",
    "session_id",
    "point_id",
    "order_index",
    "name",
    "max_score",
    "awarded_score",
    "status",
    "note",
    "basis",
    "updated_at",
)
_GRADING_POINT_COLUMN_LIST: str = ", ".join(GRADING_POINT_COLUMNS)
_SELECT_GRADING_POINT_SQL: str = f"SELECT {_GRADING_POINT_COLUMN_LIST} FROM grading_points"
_INSERT_GRADING_POINT_SQL: str = (
    f"INSERT INTO grading_points ({_GRADING_POINT_COLUMN_LIST}) "
    f"VALUES ({', '.join('?' for _ in GRADING_POINT_COLUMNS)})"
)

_GRADING_NOT_FINALIZED_MESSAGE = "Grading session must be finalized before writeback"
_GRADING_FINALIZED_MESSAGE = "Grading session is finalized and cannot be modified"
_GRADING_NO_RUBRIC_MESSAGE = "Grading session has no rubric"


def _decode_grading_session_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``grading_sessions`` 行转换为字典（``summary`` 反序列化，``has_rubric`` 转布尔）。"""
    item: dict[str, object] = {column: row[column] for column in GRADING_SESSION_COLUMNS}
    raw_summary = _json_load(item["summary"])
    item["summary"] = raw_summary if isinstance(raw_summary, dict) else {}
    item["has_rubric"] = bool(item["has_rubric"])
    return item


def _decode_grading_point_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``grading_points`` 行转换为字典（``order_index`` → ``order``）。"""
    return {
        "id": row["id"],
        "session_id": row["session_id"],
        "point_id": row["point_id"],
        "order": int(row["order_index"]),
        "name": row["name"],
        "max_score": float(row["max_score"]),
        "awarded_score": None if row["awarded_score"] is None else float(row["awarded_score"]),
        "status": row["status"],
        "note": row["note"],
        "basis": row["basis"],
        "updated_at": row["updated_at"],
    }


def get_grading_session(conn: sqlite3.Connection, session_id: str) -> dict[str, object] | None:
    """按 ID 读取批阅会话（含 ``user_id``，不做归属判断）；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_GRADING_SESSION_SQL} WHERE id = ?", (session_id,)).fetchone()
    return _decode_grading_session_row(row) if row is not None else None


def get_grading_points(conn: sqlite3.Connection, session_id: str) -> list[dict[str, object]]:
    """读取批阅会话的采分点列表（按 ``order`` 升序）。"""
    rows = conn.execute(
        f"{_SELECT_GRADING_POINT_SQL} WHERE session_id = ? ORDER BY order_index ASC",
        (session_id,),
    ).fetchall()
    return [_decode_grading_point_row(row) for row in rows]


def list_grading_sessions(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    status: str | None = None,
    question_id: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出指定账号的批阅会话（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不含分页约束）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = ["user_id = ?"]
    params: list[object] = [user_id]
    if status is not None:
        filters.append("status = ?")
        params.append(status)
    if question_id is not None:
        filters.append("question_id = ?")
        params.append(question_id)
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM grading_sessions WHERE {' AND '.join(filters)}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    sql = f"{_SELECT_GRADING_SESSION_SQL} WHERE {' AND '.join(filters)} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_grading_session_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def _resolve_grading_rubric(
    conn: sqlite3.Connection, question: dict[str, object], rubric_id: str | None
) -> tuple[str | None, list[dict[str, object]], float | None, bool]:
    """确定批阅会话使用的评分细则，返回 ``(rubric_id, scoring_points, full_score, has_rubric)``。

    - 显式 ``rubric_id``：必须存在（404 ``RUBRIC_NOT_FOUND``）；已绑定其他题 → 422
      ``GRADING_RUBRIC_MISMATCH``；使用其 ``scoring_points`` 与 ``total_points``。
    - 未给 ``rubric_id``：使用题目内联评分细则（``questions.rubric.scoring_points`` 非空）；
      若其 ``rubric_id`` 指向库中存在的细则则记录该 ID；``total_points`` 缺失/非法时按采分点
      分值求和。内联采分点为空 → 无细则降级（``has_rubric=False``，不给分）。
    """
    if rubric_id is not None:
        rubric = get_rubric(conn, rubric_id)
        if rubric is None:
            raise NotFoundError("RUBRIC_NOT_FOUND", "Rubric not found")
        bound = rubric.get("question_id")
        if bound is not None and str(bound) != str(question["id"]):
            raise UnprocessableError(
                "GRADING_RUBRIC_MISMATCH",
                "Rubric is bound to another question",
                {"field": "rubric_id"},
            )
        points = rubric.get("scoring_points")
        if not isinstance(points, list):
            raise _validation_error("rubric_id")
        return rubric_id, list(points), float(str(rubric["total_points"])), True
    inline = question.get("rubric")
    if isinstance(inline, dict):
        inline_points = inline.get("scoring_points")
        if isinstance(inline_points, list) and inline_points:
            effective_id: str | None = None
            inline_rubric_id = inline.get("rubric_id")
            if isinstance(inline_rubric_id, str) and inline_rubric_id:
                if get_rubric(conn, inline_rubric_id) is not None:
                    effective_id = inline_rubric_id
            inline_total = inline.get("total_points")
            if (
                isinstance(inline_total, (int, float))
                and not isinstance(inline_total, bool)
                and float(inline_total) >= 0
            ):
                full_score = float(inline_total)
            else:
                full_score = 0.0
                for entry in inline_points:
                    if isinstance(entry, dict):
                        value = entry.get("points")
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            full_score += float(value)
            return effective_id, list(inline_points), full_score, True
    return None, [], None, False


def create_grading_session(
    conn: sqlite3.Connection,
    user_id: str,
    *,
    question_id: str,
    rubric_id: str | None,
    asset_id: str | None,
    recognized_text: str | None,
) -> dict[str, object]:
    """在写事务内新建批阅会话并回读（草稿）。

    - 题目不存在 → 404 ``QUESTION_NOT_FOUND``；``asset_id`` 非空但不存在 → 404
      ``ASSET_NOT_FOUND``。
    - 评分细则解析见 :func:`_resolve_grading_rubric`；有 rubric 时按采分点顺序初始化
      ``grading_points``（``status=pending``、``awarded_score=NULL``），``full_score`` 为
      细则总分（无 rubric 时 ``has_rubric=False``、``full_score=NULL``、无采分点）。
    - 同一题的评分细则 ``scoring_points`` 的 ``id`` 重复 → 422 ``VALIDATION_ERROR``。
    """
    try:
        with transaction(conn):
            question = get_question(conn, question_id)
            if question is None:
                raise _question_not_found()
            if asset_id is not None:
                asset = conn.execute("SELECT 1 FROM assets WHERE id = ?", (asset_id,)).fetchone()
                if asset is None:
                    raise NotFoundError("ASSET_NOT_FOUND", "Asset not found")
            effective_rubric_id, points, full_score, has_rubric = _resolve_grading_rubric(
                conn, question, rubric_id
            )
            now = now_utc_iso()
            session_id = new_grading_session_id()
            conn.execute(
                _INSERT_GRADING_SESSION_SQL,
                (
                    session_id,
                    user_id,
                    question_id,
                    effective_rubric_id,
                    asset_id,
                    recognized_text,
                    "draft",
                    1 if has_rubric else 0,
                    None,
                    full_score if has_rubric else None,
                    "{}",
                    None,
                    None,
                    now,
                    now,
                    None,
                ),
            )
            for index, entry in enumerate(points, start=1):
                if not isinstance(entry, dict):
                    raise _validation_error("rubric_id")
                point_id = entry.get("id")
                name = entry.get("description")
                max_score = entry.get("points")
                if (
                    not isinstance(point_id, str)
                    or not point_id
                    or not isinstance(name, str)
                    or not name
                    or isinstance(max_score, bool)
                    or not isinstance(max_score, (int, float))
                    or float(max_score) < 0
                ):
                    raise _validation_error("rubric_id")
                conn.execute(
                    _INSERT_GRADING_POINT_SQL,
                    (
                        new_grading_point_id(),
                        session_id,
                        point_id,
                        index,
                        name,
                        float(max_score),
                        None,
                        "pending",
                        None,
                        None,
                        now,
                    ),
                )
            row = conn.execute(
                f"{_SELECT_GRADING_SESSION_SQL} WHERE id = ?", (session_id,)
            ).fetchone()
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise _validation_error("rubric_id") from exc
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的批阅会话回读失败")
    return _decode_grading_session_row(row)


def update_grading_session(
    conn: sqlite3.Connection,
    session_id: str,
    user_id: str,
    patch: dict[str, object],
) -> dict[str, object] | None:
    """在写事务内更新草稿批阅会话的 ``recognized_text``/``summary`` 并回读。

    只允许 ``recognized_text``/``summary``；不属于该账号返回 ``None``；已定稿 → 409
    ``GRADING_FINALIZED``。``summary`` 传 dict（序列化为 JSON 对象存储）。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - {"recognized_text", "summary"}:
        raise ValueError("patch 含不可更新的列")
    with transaction(conn):
        current = get_grading_session(conn, session_id)
        if current is None or str(current["user_id"]) != user_id:
            return None
        if str(current["status"]) != "draft":
            raise ConflictError("GRADING_FINALIZED", _GRADING_FINALIZED_MESSAGE)
        assignments: list[str] = []
        values: list[object] = []
        if "recognized_text" in patch:
            assignments.append("recognized_text = ?")
            values.append(patch["recognized_text"])
        if "summary" in patch:
            assignments.append("summary = ?")
            values.append(_json_dump(patch["summary"]))
        now = now_utc_iso()
        conn.execute(
            f"UPDATE grading_sessions SET {', '.join(assignments)}, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (*values, now, session_id, user_id),
        )
        row = conn.execute(f"{_SELECT_GRADING_SESSION_SQL} WHERE id = ?", (session_id,)).fetchone()
    return _decode_grading_session_row(row) if row is not None else None


def judge_grading_point(
    conn: sqlite3.Connection,
    session_id: str,
    user_id: str,
    point_id: str,
    *,
    requested_status: str | None,
    is_pending: bool | None,
    awarded_provided: bool,
    awarded_score: float | None,
    note: str | None,
    note_provided: bool,
    basis: str | None,
    basis_provided: bool,
) -> dict[str, object] | None:
    """逐采分点人工定夺（写事务内更新并回读）；会话不存在/不属于该账号返回 ``None``。

    规则（详见 ``GradingPointJudge`` 文档）：``pending`` 清空得分；``miss`` 固定 0 分；
    ``hit`` 必须 > 0 且 ≤ max_score；只给 ``awarded_score`` 时 0 → miss、>0 → hit；
    ``is_pending=False`` 离开 pending 必须给出得分或显式 status。错误：已定稿 409
    ``GRADING_FINALIZED``；无 rubric 409 ``GRADING_NO_RUBRIC``；采分点不存在 404
    ``GRADING_POINT_NOT_FOUND``；hit 缺少得分 422 ``GRADING_AWARDED_REQUIRED``；
    其余非法组合 422 ``VALIDATION_ERROR``（``details.field``）。
    """
    with transaction(conn):
        current = get_grading_session(conn, session_id)
        if current is None or str(current["user_id"]) != user_id:
            return None
        if str(current["status"]) != "draft":
            raise ConflictError("GRADING_FINALIZED", _GRADING_FINALIZED_MESSAGE)
        if not current["has_rubric"]:
            raise ConflictError("GRADING_NO_RUBRIC", _GRADING_NO_RUBRIC_MESSAGE)
        row = conn.execute(
            f"{_SELECT_GRADING_POINT_SQL} WHERE session_id = ? AND point_id = ?",
            (session_id, point_id),
        ).fetchone()
        if row is None:
            raise NotFoundError("GRADING_POINT_NOT_FOUND", "Grading point not found")
        point = _decode_grading_point_row(row)
        existing_status = str(point["status"])
        existing_awarded = point["awarded_score"]
        max_score = float(str(point["max_score"]))

        if awarded_provided and awarded_score is not None:
            if awarded_score < 0 or awarded_score > max_score:
                raise _validation_error("awarded_score")
        if is_pending is True and requested_status is not None and requested_status != "pending":
            raise _validation_error("status")
        if is_pending is False and requested_status == "pending":
            raise _validation_error("status")

        target_status = requested_status
        if is_pending is True:
            target_status = "pending"

        new_awarded: float | None
        if target_status == "pending":
            if awarded_provided and awarded_score is not None:
                raise _validation_error("awarded_score")
            new_status = "pending"
            new_awarded = None
        elif target_status == "miss":
            if awarded_provided and awarded_score not in (None, 0, 0.0):
                raise _validation_error("awarded_score")
            new_status = "miss"
            new_awarded = 0.0
        elif target_status == "hit":
            if awarded_provided:
                if awarded_score is None or awarded_score <= 0:
                    raise _validation_error("awarded_score")
                new_awarded = float(awarded_score)
            else:
                if existing_awarded is None or float(str(existing_awarded)) <= 0:
                    raise UnprocessableError(
                        "GRADING_AWARDED_REQUIRED",
                        "Awarded score is required for a hit point",
                        {"field": "awarded_score"},
                    )
                new_awarded = float(str(existing_awarded))
            new_status = "hit"
        elif awarded_provided:
            if awarded_score is None:
                if is_pending is False:
                    raise _validation_error("awarded_score")
                new_status = "pending"
                new_awarded = None
            elif awarded_score == 0:
                new_status = "miss"
                new_awarded = 0.0
            else:
                new_status = "hit"
                new_awarded = float(awarded_score)
        elif is_pending is False and existing_status == "pending":
            raise UnprocessableError(
                "GRADING_AWARDED_REQUIRED",
                "Awarded score is required to leave pending",
                {"field": "awarded_score"},
            )
        else:
            new_status = existing_status
            new_awarded = existing_awarded

        new_note = note if note_provided else point["note"]
        new_basis = basis if basis_provided else point["basis"]
        now = now_utc_iso()
        conn.execute(
            "UPDATE grading_points SET awarded_score = ?, status = ?, note = ?, basis = ?, "
            "updated_at = ? WHERE id = ?",
            (new_awarded, new_status, new_note, new_basis, now, point["id"]),
        )
        conn.execute("UPDATE grading_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        out = conn.execute(f"{_SELECT_GRADING_POINT_SQL} WHERE id = ?", (point["id"],)).fetchone()
    if out is None:  # pragma: no cover - 同一事务内刚更新的行必定可读
        raise RuntimeError("批阅采分点回读失败")
    return _decode_grading_point_row(out)


def finalize_grading_session(
    conn: sqlite3.Connection, session_id: str, user_id: str
) -> dict[str, object] | None:
    """定稿批阅会话（幂等）并回读；会话不存在/不属于该账号返回 ``None``。

    - 已定稿：直接返回当前行（幂等，不改 ``finalized_at``）。
    - 仍有 ``pending`` 采分点 → 409 ``GRADING_PENDING_UNRESOLVED``（
      ``details={"pending_point_ids": [...]}``）。
    - 有 rubric：``score`` = 已判定采分点得分之和，``full_score`` = 各采分点满分之和。
    - 无 rubric（``has_rubric=False``）：降级，不给分（``score=None``、``full_score=None``）。
    """
    with transaction(conn):
        current = get_grading_session(conn, session_id)
        if current is None or str(current["user_id"]) != user_id:
            return None
        if str(current["status"]) == "finalized":
            return current
        points = get_grading_points(conn, session_id)
        pending_ids = [str(p["point_id"]) for p in points if str(p["status"]) == "pending"]
        if pending_ids:
            raise ConflictError(
                "GRADING_PENDING_UNRESOLVED",
                "Grading points are still pending",
                {"pending_point_ids": pending_ids},
            )
        now = now_utc_iso()
        if current["has_rubric"]:
            score = round(sum(float(str(p["awarded_score"] or 0.0)) for p in points), 6)
            full_score = round(sum(float(str(p["max_score"])) for p in points), 6)
        else:
            score = None
            full_score = None
        conn.execute(
            "UPDATE grading_sessions SET status = 'finalized', score = ?, full_score = ?, "
            "finalized_at = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (score, full_score, now, now, session_id, user_id),
        )
        row = conn.execute(f"{_SELECT_GRADING_SESSION_SQL} WHERE id = ?", (session_id,)).fetchone()
    return _decode_grading_session_row(row) if row is not None else None


def _default_writeback_reason(session: dict[str, object]) -> str:
    """写回回响的默认错因/备注：摘要的 ``error_categories`` 拼接，否则固定文案。"""
    summary = session.get("summary")
    if isinstance(summary, dict):
        categories = summary.get("error_categories")
        if isinstance(categories, list) and categories:
            return ("错因：" + "、".join(str(item) for item in categories))[:2000]
    return "批阅台回写"


def writeback_grading_session(
    conn: sqlite3.Connection,
    session_id: str,
    user_id: str,
    reason: str | None = None,
) -> dict[str, object] | None:
    """把已定稿的批阅会话写入回响（幂等）；会话不存在/不属于该账号返回 ``None``。

    返回 ``{"echo_item": row, "created": bool, "already_written": bool}``：

    - 未定稿 → 409 ``GRADING_NOT_FINALIZED``；
    - 此前已写回且回响条目仍 active（未 dropped）→ ``already_written=True``、``created=False``，
      返回同一条目，不重复建；
    - 否则按 user+question active 幂等“取或建”回响条目（``source="grading"``；``reason``
      省略时用 :func:`_default_writeback_reason`），记录 ``echo_item_id``/``writeback_at``，
      返回 ``already_written=False``（``created`` 表示本次是否新建了回响条目）。
    """
    try:
        with transaction(conn):
            current = get_grading_session(conn, session_id)
            if current is None or str(current["user_id"]) != user_id:
                return None
            if str(current["status"]) != "finalized":
                raise ConflictError("GRADING_NOT_FINALIZED", _GRADING_NOT_FINALIZED_MESSAGE)
            existing_id = current["echo_item_id"]
            if existing_id is not None:
                existing_item = get_echo_item(conn, str(existing_id))
                if existing_item is not None and str(existing_item["status"]) != "dropped":
                    return {
                        "echo_item": existing_item,
                        "created": False,
                        "already_written": True,
                    }
            now = now_utc_iso()
            effective_reason = reason if reason is not None else _default_writeback_reason(current)
            item, created = _upsert_echo_in_tx(
                conn,
                user_id,
                str(current["question_id"]),
                "grading",
                effective_reason,
                now,
            )
            conn.execute(
                "UPDATE grading_sessions SET echo_item_id = ?, writeback_at = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (item["id"], now, now, session_id, user_id),
            )
            return {"echo_item": item, "created": created, "already_written": False}
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ConflictError("ECHO_CONFLICT", "Echo item conflicts with existing data") from exc
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc


# ===========================================================================
# 四、卷轴工坊：选题单 / 组卷
# ===========================================================================

SELECTION_SHEET_COLUMNS: tuple[str, ...] = (
    "id",
    "user_id",
    "title",
    "status",
    "created_at",
    "updated_at",
)
_SELECT_SELECTION_SHEET_SQL: str = (
    "SELECT s.id, s.user_id, s.title, s.status, s.created_at, s.updated_at, "
    "(SELECT COUNT(*) FROM selection_sheet_items i WHERE i.sheet_id = s.id) AS item_count "
    "FROM selection_sheets s"
)
_INSERT_SELECTION_SHEET_SQL: str = (
    "INSERT INTO selection_sheets (id, user_id, title, status, created_at, updated_at) "
    "VALUES (?, ?, ?, 'draft', ?, ?)"
)

SELECTION_ITEM_COLUMNS: tuple[str, ...] = ("sheet_id", "question_id", "order_index", "added_at")
_SELECT_SELECTION_ITEM_SQL: str = (
    "SELECT sheet_id, question_id, order_index, added_at FROM selection_sheet_items"
)
_INSERT_SELECTION_ITEM_SQL: str = (
    "INSERT INTO selection_sheet_items (sheet_id, question_id, order_index, added_at) "
    "VALUES (?, ?, ?, ?)"
)

#: 选题单默认标题（创建时未显式给 title 时使用）。
DEFAULT_SELECTION_SHEET_TITLE: str = "未命名选题单"

#: 题目无内联细则总分时的按题型分值估计。
DEFAULT_FORM_SCORES: dict[str, float] = {
    "choice": 5.0,
    "fill_blank": 5.0,
    "solution": 10.0,
    "experiment": 10.0,
}

#: 组卷难度分组的显示名。
DIFFICULTY_LABELS: dict[str, str] = {
    "basic": "基础",
    "medium": "中档",
    "gaokao_final": "高考压轴",
    "qiangji_reference": "强基·清北参考",
    "extension": "拓展",
}

#: 未分类（无知识点/无题型）分组的 key 与显示名。
UNCLASSIFIED_KEY: str = "unclassified"
UNCLASSIFIED_LABEL: str = "未分类"


def _decode_selection_sheet_row(row: sqlite3.Row) -> dict[str, object]:
    """把选题单查询行转换为字典（含 ``user_id`` 与 ``item_count``）。"""
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "title": row["title"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "item_count": int(row["item_count"]),
    }


def _decode_selection_item_row(row: sqlite3.Row) -> dict[str, object]:
    """把选题单条目行转换为字典（``order_index`` → ``order``）。"""
    return {
        "sheet_id": row["sheet_id"],
        "question_id": row["question_id"],
        "order": int(row["order_index"]),
        "added_at": row["added_at"],
    }


def estimate_question_score(question: dict[str, object]) -> float:
    """分值估计（纯函数）：优先题目内联细则总分（>0），否则按题型默认分值。"""
    rubric = question.get("rubric")
    if isinstance(rubric, dict):
        total = rubric.get("total_points")
        if isinstance(total, (int, float)) and not isinstance(total, bool) and float(total) > 0:
            return float(total)
    return DEFAULT_FORM_SCORES.get(str(question.get("question_form")), 5.0)


def get_selection_sheet(conn: sqlite3.Connection, sheet_id: str) -> dict[str, object] | None:
    """按 ID 读取选题单（含 ``user_id``/``item_count``，不做归属判断）；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_SELECTION_SHEET_SQL} WHERE s.id = ?", (sheet_id,)).fetchone()
    return _decode_selection_sheet_row(row) if row is not None else None


def create_selection_sheet(
    conn: sqlite3.Connection, user_id: str, title: str | None
) -> dict[str, object]:
    """在写事务内新建选题单（默认标题「未命名选题单」）并回读。"""
    with transaction(conn):
        now = now_utc_iso()
        sheet_id = new_selection_sheet_id()
        conn.execute(
            _INSERT_SELECTION_SHEET_SQL,
            (sheet_id, user_id, title if title else DEFAULT_SELECTION_SHEET_TITLE, now, now),
        )
        row = conn.execute(f"{_SELECT_SELECTION_SHEET_SQL} WHERE s.id = ?", (sheet_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的选题单回读失败")
    return _decode_selection_sheet_row(row)


def list_selection_sheets(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    status: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出指定账号的选题单（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不含分页约束）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = ["s.user_id = ?"]
    params: list[object] = [user_id]
    if status is not None:
        filters.append("s.status = ?")
        params.append(status)
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM selection_sheets AS s WHERE {' AND '.join(filters)}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("s.id > ?")
        params.append(cursor)
    sql = f"{_SELECT_SELECTION_SHEET_SQL} WHERE {' AND '.join(filters)} ORDER BY s.id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_selection_sheet_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def update_selection_sheet(
    conn: sqlite3.Connection,
    sheet_id: str,
    user_id: str,
    patch: dict[str, object],
) -> dict[str, object] | None:
    """在写事务内更新选题单 ``title``/``status`` 并回读；不存在/不属于该账号返回 ``None``。"""
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - {"title", "status"}:
        raise ValueError("patch 含不可更新的列")
    with transaction(conn):
        current = get_selection_sheet(conn, sheet_id)
        if current is None or str(current["user_id"]) != user_id:
            return None
        assignments: list[str] = []
        values: list[object] = []
        for column in ("title", "status"):
            if column in patch:
                assignments.append(f"{column} = ?")
                values.append(patch[column])
        now = now_utc_iso()
        conn.execute(
            f"UPDATE selection_sheets SET {', '.join(assignments)}, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (*values, now, sheet_id, user_id),
        )
        row = conn.execute(f"{_SELECT_SELECTION_SHEET_SQL} WHERE s.id = ?", (sheet_id,)).fetchone()
    return _decode_selection_sheet_row(row) if row is not None else None


def delete_selection_sheet(conn: sqlite3.Connection, sheet_id: str, user_id: str) -> bool:
    """在写事务内删除属于 ``user_id`` 的选题单（条目由外键级联删除）；未命中返回 ``False``。"""
    with transaction(conn):
        cursor = conn.execute(
            "DELETE FROM selection_sheets WHERE id = ? AND user_id = ?", (sheet_id, user_id)
        )
        return cursor.rowcount > 0


def add_selection_sheet_item(
    conn: sqlite3.Connection,
    sheet_id: str,
    user_id: str,
    question_id: str,
    order: int | None,
) -> tuple[dict[str, object], bool] | None:
    """在写事务内向选题单加入题目，返回 ``(item_row, created)``；选题单不存在/非本人返回 ``None``。

    - 题目不存在 → 404 ``QUESTION_NOT_FOUND``；
    - 同一题重复加入幂等：返回已有条目（``created=False``，不改顺序）；
    - ``order`` 省略追加末尾；给出时钳制到 ``1..max+1`` 并插入该位置（其余条目后移）。
    """
    try:
        with transaction(conn):
            sheet = get_selection_sheet(conn, sheet_id)
            if sheet is None or str(sheet["user_id"]) != user_id:
                return None
            question = get_question(conn, question_id)
            if question is None:
                raise _question_not_found()
            existing = conn.execute(
                f"{_SELECT_SELECTION_ITEM_SQL} WHERE sheet_id = ? AND question_id = ?",
                (sheet_id, question_id),
            ).fetchone()
            if existing is not None:
                return _decode_selection_item_row(existing), False
            now = now_utc_iso()
            max_row = conn.execute(
                "SELECT COALESCE(MAX(order_index), 0) AS m FROM selection_sheet_items "
                "WHERE sheet_id = ?",
                (sheet_id,),
            ).fetchone()
            max_order = int(max_row["m"]) if max_row is not None else 0
            if order is None:
                target = max_order + 1
            else:
                target = min(max(int(order), 1), max_order + 1)
                if target <= max_order:
                    conn.execute(
                        "UPDATE selection_sheet_items SET order_index = order_index + 1 "
                        "WHERE sheet_id = ? AND order_index >= ?",
                        (sheet_id, target),
                    )
            conn.execute(_INSERT_SELECTION_ITEM_SQL, (sheet_id, question_id, target, now))
            conn.execute("UPDATE selection_sheets SET updated_at = ? WHERE id = ?", (now, sheet_id))
            row = conn.execute(
                f"{_SELECT_SELECTION_ITEM_SQL} WHERE sheet_id = ? AND question_id = ?",
                (sheet_id, question_id),
            ).fetchone()
    except sqlite3.IntegrityError as exc:
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("选题单条目回读失败")
    return _decode_selection_item_row(row), True


def remove_selection_sheet_item(
    conn: sqlite3.Connection, sheet_id: str, user_id: str, question_id: str
) -> bool | None:
    """在写事务内移除选题单条目并压缩后续顺序。

    返回：``None`` 表示选题单不存在或不属于该账号；``False`` 表示条目不存在；``True``
    表示已移除（其后条目 ``order`` 各减 1，保持 1..n 连续）。
    """
    with transaction(conn):
        sheet = get_selection_sheet(conn, sheet_id)
        if sheet is None or str(sheet["user_id"]) != user_id:
            return None
        item = conn.execute(
            "SELECT order_index FROM selection_sheet_items WHERE sheet_id = ? AND question_id = ?",
            (sheet_id, question_id),
        ).fetchone()
        if item is None:
            return False
        removed_order = int(item["order_index"])
        conn.execute(
            "DELETE FROM selection_sheet_items WHERE sheet_id = ? AND question_id = ?",
            (sheet_id, question_id),
        )
        conn.execute(
            "UPDATE selection_sheet_items SET order_index = order_index - 1 "
            "WHERE sheet_id = ? AND order_index > ?",
            (sheet_id, removed_order),
        )
        conn.execute(
            "UPDATE selection_sheets SET updated_at = ? WHERE id = ?",
            (now_utc_iso(), sheet_id),
        )
        return True


def _selection_question_view(question: dict[str, object]) -> dict[str, object]:
    """把题目行裁剪为选题单中的题目摘要（含分值估计）。"""
    return {
        "id": question["id"],
        "subject": question["subject"],
        "question_form": question["question_form"],
        "difficulty": question["difficulty"],
        "status": question["status"],
        "stem": question["stem"],
        "knowledge_points": question["knowledge_points"],
        "question_types": question["question_types"],
        "estimated_score": estimate_question_score(question),
    }


def get_selection_sheet_items(conn: sqlite3.Connection, sheet_id: str) -> list[dict[str, object]]:
    """读取选题单条目（按 ``order`` 升序，``order`` 重排为 1..n 连续），含题目摘要。"""
    rows = conn.execute(
        f"{_SELECT_SELECTION_ITEM_SQL} WHERE sheet_id = ? ORDER BY order_index ASC",
        (sheet_id,),
    ).fetchall()
    items: list[dict[str, object]] = []
    for row in rows:
        question = get_question(conn, str(row["question_id"]))
        if question is None:
            continue
        items.append(
            {
                "question_id": row["question_id"],
                "order": len(items) + 1,
                "added_at": row["added_at"],
                "question": _selection_question_view(question),
            }
        )
    return items


def _lookup_labels(conn: sqlite3.Connection, table: str, ids: list[str]) -> dict[str, str]:
    """查询 ID → 名称映射（``table`` 只来自本模块硬编码的调用）。"""
    if not ids:
        return {}
    placeholders = ", ".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT id, name FROM {table} WHERE id IN ({placeholders})", ids
    ).fetchall()
    return {str(row["id"]): str(row["name"]) for row in rows}


def _build_groups(
    mapping: dict[str, list[str]],
    scores: dict[str, float],
    labels: dict[str, str],
) -> list[dict[str, object]]:
    """把分组映射整理为稳定顺序（key 升序）的响应列表。"""
    groups: list[dict[str, object]] = []
    for key in sorted(mapping):
        question_ids = mapping[key]
        if key == UNCLASSIFIED_KEY:
            label = UNCLASSIFIED_LABEL
        else:
            label = labels.get(key, key)
        groups.append(
            {
                "key": key,
                "label": label,
                "question_ids": question_ids,
                "count": len(question_ids),
                "estimated_score": round(scores.get(key, 0.0), 6),
            }
        )
    return groups


def assemble_selection_sheet(
    conn: sqlite3.Connection, sheet_id: str, user_id: str
) -> dict[str, object] | None:
    """组卷（只读，不落新表）：按知识点 / 题型 / 难度分组并给出题量与总分估计。

    选题单不存在或不属于该账号返回 ``None``。同一题可属于多个知识点/题型，因此各组
    题量之和可大于总题量；无知识点/无题型的题归入 ``unclassified``（未分类）。分组按
    key 升序；题目按选题单顺序。``estimated_total_score`` 为各题分值估计之和（估计规则
    见 :func:`estimate_question_score`）。空选题单返回 0 题、空分组。
    """
    sheet = get_selection_sheet(conn, sheet_id)
    if sheet is None or str(sheet["user_id"]) != user_id:
        return None
    items = get_selection_sheet_items(conn, sheet_id)
    questions_out: list[dict[str, object]] = []
    kp_map: dict[str, list[str]] = {}
    qt_map: dict[str, list[str]] = {}
    diff_map: dict[str, list[str]] = {}
    kp_scores: dict[str, float] = {}
    qt_scores: dict[str, float] = {}
    diff_scores: dict[str, float] = {}
    total_score = 0.0
    for index, item in enumerate(items, start=1):
        question = item["question"]
        if not isinstance(question, dict):
            continue
        question_id = str(question["id"])
        score = float(str(question["estimated_score"]))
        total_score += score
        knowledge_points = question.get("knowledge_points")
        question_types = question.get("question_types")
        kp_keys = (
            list(dict.fromkeys(str(k) for k in knowledge_points))
            if isinstance(knowledge_points, list) and knowledge_points
            else [UNCLASSIFIED_KEY]
        )
        qt_keys = (
            list(dict.fromkeys(str(k) for k in question_types))
            if isinstance(question_types, list) and question_types
            else [UNCLASSIFIED_KEY]
        )
        for key in kp_keys:
            kp_map.setdefault(key, []).append(question_id)
            kp_scores[key] = kp_scores.get(key, 0.0) + score
        for key in qt_keys:
            qt_map.setdefault(key, []).append(question_id)
            qt_scores[key] = qt_scores.get(key, 0.0) + score
        difficulty_key = str(question["difficulty"])
        diff_map.setdefault(difficulty_key, []).append(question_id)
        diff_scores[difficulty_key] = diff_scores.get(difficulty_key, 0.0) + score
        questions_out.append(
            {
                "id": question_id,
                "order": index,
                "question_form": question["question_form"],
                "difficulty": question["difficulty"],
                "knowledge_points": knowledge_points if isinstance(knowledge_points, list) else [],
                "question_types": question_types if isinstance(question_types, list) else [],
                "estimated_score": score,
            }
        )
    kp_ids = [key for key in kp_map if key != UNCLASSIFIED_KEY]
    qt_ids = [key for key in qt_map if key != UNCLASSIFIED_KEY]
    kp_labels = _lookup_labels(conn, "knowledge_nodes", kp_ids)
    qt_labels = _lookup_labels(conn, "question_types", qt_ids)
    return {
        "sheet_id": sheet["id"],
        "title": sheet["title"],
        "question_count": len(questions_out),
        "estimated_total_score": round(total_score, 6),
        "groups": {
            "by_knowledge_point": _build_groups(kp_map, kp_scores, kp_labels),
            "by_question_type": _build_groups(qt_map, qt_scores, qt_labels),
            "by_difficulty": _build_groups(diff_map, diff_scores, DIFFICULTY_LABELS),
        },
        "questions": questions_out,
    }


# ===========================================================================
# 五、新题型落库
# ===========================================================================

NEW_QUESTION_TYPE_COLUMNS: tuple[str, ...] = (
    "id",
    "title",
    "chapter",
    "category",
    "source_question_ids",
    "new_where",
    "test_what",
    "how_to_solve",
    "related_question_type_ids",
    "sources",
    "status",
    "version",
    "ai_info",
    "created_by",
    "created_at",
    "updated_at",
)
_NQT_COLUMN_LIST: str = ", ".join(NEW_QUESTION_TYPE_COLUMNS)
_SELECT_NQT_SQL: str = f"SELECT {_NQT_COLUMN_LIST} FROM new_question_types"
_INSERT_NQT_SQL: str = (
    f"INSERT INTO new_question_types ({_NQT_COLUMN_LIST}) "
    f"VALUES ({', '.join('?' for _ in NEW_QUESTION_TYPE_COLUMNS)})"
)
_NQT_JSON_COLUMNS: frozenset[str] = frozenset(
    {"source_question_ids", "related_question_type_ids", "sources", "ai_info"}
)
NQT_UPDATABLE_COLUMNS: tuple[str, ...] = (
    "title",
    "chapter",
    "category",
    "source_question_ids",
    "new_where",
    "test_what",
    "how_to_solve",
    "related_question_type_ids",
    "sources",
    "ai_info",
)
#: 允许直接编辑的新题型状态（与 s3_content 的草稿门禁一致）。
NQT_EDITABLE_STATUSES: frozenset[str] = frozenset({"draft", "rejected"})
#: 新题型公开可见的审核状态（审核通过类）：匿名与普通用户只能看到这些状态以及
#: 自己创建的条目；``draft``/``pending_review``/``rejected``/``archived`` 不公开。
NQT_PUBLIC_STATUSES: tuple[str, ...] = ("approved", "approved_with_changes")

_AUDIT_COLUMNS: tuple[str, ...] = (
    "id",
    "target_type",
    "target_id",
    "action",
    "submitted_by",
    "reviewed_by",
    "decision",
    "comment",
    "details",
    "target_version",
    "created_at",
)
_INSERT_AUDIT_SQL: str = (
    f"INSERT INTO audit_logs ({', '.join(_AUDIT_COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in _AUDIT_COLUMNS)})"
)
_NQT_NOT_EDITABLE_MESSAGE = "Content is not editable in its current status"


def _decode_nqt_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``new_question_types`` 行转换为字典（JSON 列反序列化）。"""
    item: dict[str, object] = {column: row[column] for column in NEW_QUESTION_TYPE_COLUMNS}
    for column in _NQT_JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    ai_info = item.get("ai_info")
    if not isinstance(ai_info, dict) or not ai_info:
        item["ai_info"] = default_question_ai_info().model_dump(mode="json")
    return item


def _insert_nqt_audit(
    conn: sqlite3.Connection,
    *,
    nqt_id: str,
    action: str,
    actor_id: str,
    details: dict[str, object],
    target_version: int,
    now: str,
) -> None:
    """在调用方事务内写一条新题型审计（``audit_logs.target_type='new_question_type'``）。

    迁移 ``0010_review_new_question_type`` 起 ``audit_logs.target_type`` 的 CHECK 已含
    ``new_question_type``，新题型审计与把关台流转审计共用同一目标类型（可经
    ``GET /api/v1/reviews/audit-logs?target_type=new_question_type`` 查到）。
    """
    conn.execute(
        _INSERT_AUDIT_SQL,
        (
            new_audit_id(),
            "new_question_type",
            nqt_id,
            action,
            actor_id,
            None,
            "not_applicable",
            None,
            _json_dump(details),
            target_version,
            now,
        ),
    )


def _validate_nqt_refs(conn: sqlite3.Connection, data: dict[str, object]) -> None:
    """校验新题型的引用：来源题已 approved；关联题型卡已 approved；否则 422。"""
    source_ids = data.get("source_question_ids")
    if not isinstance(source_ids, list) or not source_ids:
        raise _validation_error("source_question_ids")
    for qid in source_ids:
        row = conn.execute("SELECT status FROM questions WHERE id = ?", (str(qid),)).fetchone()
        if row is None or str(row["status"]) != "approved":
            raise _validation_error("source_question_ids")
    related = data.get("related_question_type_ids")
    if related is None:
        related = []
    if not isinstance(related, list):
        raise _validation_error("related_question_type_ids")
    for qt_id in related:
        row = conn.execute(
            "SELECT status FROM question_types WHERE id = ?", (str(qt_id),)
        ).fetchone()
        if row is None or str(row["status"]) != "approved":
            raise _validation_error("related_question_type_ids")


def get_new_question_type(conn: sqlite3.Connection, nqt_id: str) -> dict[str, object] | None:
    """按 ID 读取新题型；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_NQT_SQL} WHERE id = ?", (nqt_id,)).fetchone()
    return _decode_nqt_row(row) if row is not None else None


def list_new_question_types(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    chapter: str | None = None,
    category: str | None = None,
    limit: int,
    cursor: str | None = None,
    include_all: bool = False,
    viewer_id: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出新题型（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    可见性（``include_all``/``viewer_id`` 由 API 层按当前身份给出）：

    - ``include_all=True``（管理员）：全部状态可见；
    - 否则匿名（``viewer_id=None``）：只返回 :data:`NQT_PUBLIC_STATUSES`；
    - 否则登录的非管理员：公开状态 + ``created_by = viewer_id`` 的本人条目（草稿/待审等）。

    可按 ``status``/``chapter``/``category`` 精确过滤（与可见性条件取交集：匿名按非公开
    状态过滤自然得到空列表）。``total`` 是满足全部过滤条件的总条数（``SELECT COUNT(*)``，
    不受 ``cursor``/``limit`` 分页影响）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = []
    params: list[object] = []
    if not include_all:
        placeholders = ", ".join("?" for _ in NQT_PUBLIC_STATUSES)
        if viewer_id is None:
            filters.append(f"status IN ({placeholders})")
            params.extend(NQT_PUBLIC_STATUSES)
        else:
            filters.append(f"(status IN ({placeholders}) OR created_by = ?)")
            params.extend(NQT_PUBLIC_STATUSES)
            params.append(viewer_id)
    for column, value in (("status", status), ("chapter", chapter), ("category", category)):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM new_question_types{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_NQT_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_nqt_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def create_new_question_type(
    conn: sqlite3.Connection, data: dict[str, object], actor_id: str
) -> dict[str, object]:
    """在写事务内新建新题型草稿（``status=draft``、``version=1``）并写审计。

    引用校验见 :func:`_validate_nqt_refs`（来源题/关联题型卡不存在或未 approved → 422
    ``VALIDATION_ERROR``，``details.field`` 指明字段）。审计 ``target_type="new_question_type"``、
    ``action="create_new_question_type"``。
    """
    try:
        with transaction(conn):
            _validate_nqt_refs(conn, data)
            now = now_utc_iso()
            nqt_id = new_new_question_type_id()
            conn.execute(
                _INSERT_NQT_SQL,
                (
                    nqt_id,
                    data["title"],
                    data.get("chapter"),
                    data.get("category"),
                    _json_dump(data["source_question_ids"]),
                    data["new_where"],
                    data["test_what"],
                    data["how_to_solve"],
                    _json_dump(data.get("related_question_type_ids", [])),
                    _json_dump(data.get("sources", [])),
                    "draft",
                    1,
                    _json_dump(data["ai_info"]),
                    actor_id,
                    now,
                    now,
                ),
            )
            _insert_nqt_audit(
                conn,
                nqt_id=nqt_id,
                action="create_new_question_type",
                actor_id=actor_id,
                details={"target": "new_question_type", "version": 1},
                target_version=1,
                now=now,
            )
            row = conn.execute(f"{_SELECT_NQT_SQL} WHERE id = ?", (nqt_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的新题型回读失败")
    return _decode_nqt_row(row)


def update_new_question_type(
    conn: sqlite3.Connection,
    nqt_id: str,
    patch: dict[str, object],
    actor_id: str,
) -> dict[str, object] | None:
    """在写事务内部分更新新题型（仅 ``draft``/``rejected`` 可改）并写审计。

    不存在返回 ``None``；状态不可编辑 → 409 ``CONTENT_NOT_EDITABLE``
    （``details={"target_type": "new_question_type", "status": status}``）；引用校验失败 →
    422 ``VALIDATION_ERROR``（整体回滚）；成功则 ``version+1``、刷新 ``updated_at`` 并写
    审计 ``action="update_new_question_type"``。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(NQT_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    try:
        with transaction(conn):
            current = get_new_question_type(conn, nqt_id)
            if current is None:
                return None
            status = str(current["status"])
            if status not in NQT_EDITABLE_STATUSES:
                raise ConflictError(
                    "CONTENT_NOT_EDITABLE",
                    _NQT_NOT_EDITABLE_MESSAGE,
                    {"target_type": "new_question_type", "status": status},
                )
            merged = {**current, **patch}
            _validate_nqt_refs(conn, merged)
            old_version = int(str(current["version"]))
            new_version = old_version + 1
            assignments: list[str] = []
            values: list[object] = []
            for column in NQT_UPDATABLE_COLUMNS:
                if column not in patch:
                    continue
                value = patch[column]
                if column in _NQT_JSON_COLUMNS:
                    value = _json_dump(value)
                assignments.append(f"{column} = ?")
                values.append(value)
            now = now_utc_iso()
            cursor = conn.execute(
                f"UPDATE new_question_types SET {', '.join(assignments)}, version = ?, "
                "updated_at = ? WHERE id = ? AND status = ? AND version = ?",
                (*values, new_version, now, nqt_id, status, old_version),
            )
            if cursor.rowcount != 1:  # pragma: no cover - 写锁下已确认行存在且版本一致
                raise RuntimeError("新题型更新失败")
            _insert_nqt_audit(
                conn,
                nqt_id=nqt_id,
                action="update_new_question_type",
                actor_id=actor_id,
                details={
                    "target": "new_question_type",
                    "changed_fields": sorted(str(key) for key in patch),
                    "from_version": old_version,
                },
                target_version=new_version,
                now=now,
            )
            row = conn.execute(f"{_SELECT_NQT_SQL} WHERE id = ?", (nqt_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE) from exc
    return _decode_nqt_row(row) if row is not None else None


__all__ = [
    "DEFAULT_FORM_SCORES",
    "DEFAULT_SELECTION_SHEET_TITLE",
    "DIFFICULTY_LABELS",
    "ECHO_ACTIVE_STATUSES",
    "ECHO_ITEM_COLUMNS",
    "ECHO_STATUSES",
    "GRADING_POINT_COLUMNS",
    "GRADING_SESSION_COLUMNS",
    "NEW_QUESTION_TYPE_COLUMNS",
    "NQT_EDITABLE_STATUSES",
    "NQT_PUBLIC_STATUSES",
    "NQT_UPDATABLE_COLUMNS",
    "PRACTICE_ANSWER_COLUMNS",
    "PRACTICE_DEFAULT_COUNT",
    "PRACTICE_DEFAULT_TITLES",
    "PRACTICE_MAX_QUESTIONS",
    "PRACTICE_MIN_QUESTIONS",
    "PRACTICE_SESSION_COLUMNS",
    "SELECTION_ITEM_COLUMNS",
    "SELECTION_SHEET_COLUMNS",
    "UNCLASSIFIED_KEY",
    "UNCLASSIFIED_LABEL",
    "add_selection_sheet_item",
    "advance_echo_item",
    "assemble_selection_sheet",
    "build_practice_summary",
    "create_grading_session",
    "create_new_question_type",
    "create_or_get_echo_item",
    "create_practice_session",
    "create_selection_sheet",
    "delete_selection_sheet",
    "echo_summary",
    "estimate_question_score",
    "finalize_grading_session",
    "find_active_echo_item",
    "finish_practice_session",
    "get_echo_item",
    "get_grading_points",
    "get_grading_session",
    "get_new_question_type",
    "get_practice_detail",
    "get_practice_session",
    "get_selection_sheet",
    "get_selection_sheet_items",
    "judge_grading_point",
    "judge_practice_answer",
    "list_echo_items",
    "list_grading_sessions",
    "list_new_question_types",
    "list_practice_sessions",
    "list_selection_sheets",
    "new_audit_id",
    "new_echo_event_id",
    "new_echo_item_id",
    "new_grading_point_id",
    "new_grading_session_id",
    "new_new_question_type_id",
    "new_practice_answer_id",
    "new_practice_session_id",
    "new_selection_sheet_id",
    "remove_selection_sheet_item",
    "submit_practice_answer",
    "update_echo_item",
    "update_grading_session",
    "update_new_question_type",
    "update_selection_sheet",
    "writeback_grading_session",
]
