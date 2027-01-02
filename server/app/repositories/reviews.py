"""把关台审核（reviews）仓储层：状态机、身份/权限校验与审计留痕。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI。

设计要点
--------
- **目标表白名单**：:data:`REVIEW_TARGETS` 把 6 类可审核目标映射到硬编码表名
  （``source``→``sources``、``knowledge_node``→``knowledge_nodes``、``question``→
  ``questions``、``question_type``→``question_types``、``rubric``→``rubrics``）。
  SQL 中的表名只来自该映射；所有值一律通过 ``?`` 参数绑定；未知 ``target_type`` 抛
  422 ``INVALID_REVIEW_TARGET_TYPE``（``details={"field": "target_type"}``）。
- **状态机（仅以下合法）**：

  ==========  ==============================================  ====================
  action      允许的当前状态                                   目标状态
  ==========  ==============================================  ====================
  submit      ``draft`` / ``rejected`` / ``archived``          ``pending_review``
  decide      ``pending_review``                               ``decision`` 三选一
  archive     ``approved`` / ``approved_with_changes``         ``archived``
  withdraw    ``pending_review``                               ``draft``
  ==========  ==============================================  ====================

  其余转换抛 409 ``INVALID_STATUS_TRANSITION``（``details={"from": 当前, "to": 目标}``）。
- **单事务**：:func:`apply_transition` 在同一个 ``BEGIN IMMEDIATE`` 事务内完成
  “读身份 → 权限/自审 → 读目标 → 状态机校验 → UPDATE → INSERT audit_logs → 回读”；
  任何失败由 :func:`app.db.transaction.transaction` 整体回滚，不改状态、不写审计。
- **``source`` 的审核版本号（与任务卡口径的差异登记）**：``knowledge_nodes``/``questions``/
  ``question_types``/``rubrics`` 的 ``version`` 是整数内容版本列（``INTEGER NOT NULL
  DEFAULT 1 CHECK (version >= 1)``），流转时直接 ``version = version + 1``。但 ``sources``
  表的 ``version`` 是 D3 已交付的 **TEXT 版次字符串**（如教材版次，可为 NULL，见
  ``0002_business_core.up.sql`` 与 ``source.schema.json``），不能当整数版本号自增或覆盖。
  因此本模块对 ``source`` 的审核版本号由审计链维护：取该目标在 ``audit_logs`` 中的
  ``MAX(target_version)``，无流转记录时初值为 1，每次流转 ``+1`` 并写入新审计行的
  ``target_version``；``UPDATE sources`` 只改 ``status`` 与 ``updated_at``，保持
  ``sources.version`` 版次字符串不变。``get_target``/``list_pending`` 对 ``source`` 返回的
  ``version`` 同样是该整数审核版本号。
- **身份与权限**：HTTP 层由 :func:`app.deps.get_current_user` 解析
  ``Authorization: Bearer <token>`` 并校验会话，把当前登录用户的 ``users.id`` 作为
  ``actor_id`` 传入本模块；权限一律以事务内从 ``users`` 表读到的 ``role`` 为准
  （``admin`` / ``member``），不信任调用方声明的 ``actor_role``（该参数仅为签名兼容
  保留）。仓储直调时 ``actor_id`` 为 None/空白仍抛 401 ``UNAUTHENTICATED``，``users``
  表查不到该 id 抛 401 ``UNKNOWN_ACTOR``（不回显 actor id）。
- **权限顺序**（固定口径，测试依赖；HTTP 层先由 ``get_current_user`` 完成认证，缺失/
  无效 Bearer → 401 ``UNAUTHENTICATED``，通过后才进入仓储）：422 目标类型 → 401 身份
  → 403 角色越权（``decide``/``archive`` 非 admin）→ 404 目标不存在 → 403 动作级权限
  （``withdraw`` 非提交人且非 admin → ``FORBIDDEN``；``decide`` 自审 →
  ``SELF_REVIEW_FORBIDDEN``）→ 409 状态机非法。
- **审计字段**：每次成功流转插入一条 ``audit_logs``（11 列）；``action`` 为
  ``submit_review`` / ``approve`` / ``approve_with_changes`` / ``reject`` / ``archive`` /
  ``withdraw``；``decision`` 为 ``pending`` / 目标状态 / ``archived`` / ``not_applicable``；
  ``submitted_by`` 在 submit/withdraw 时为 actor，在 decide/archive 时为最近一次
  ``submit_review`` 的提交人（无提交记录时用 actor 兜底）；``reviewed_by`` 在
  decide/archive 时为 actor，其余为 NULL；``details`` 固定为
  ``{"from": 旧状态, "to": 新状态}``；``target_version`` 为流转后的新 ``version``；
  ``created_at`` 为 UTC ISO 8601 毫秒字符串。
- **数据库约束兜底**：写入时的 ``sqlite3.IntegrityError`` 由
  :func:`_translate_integrity_error` 转译为稳定的 ``AppError``（CHECK/NOT NULL → 422
  ``VALIDATION_ERROR``；其余 → 500 ``INTERNAL_ERROR``），不向调用方泄漏 SQL 细节。
"""

from __future__ import annotations

import base64
import json
import sqlite3
import uuid
from typing import Literal

from app.db.transaction import transaction
from app.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    UnprocessableError,
)
from app.repositories.rubric_writeback import APPROVED_DECISIONS, sync_inline_rubric
from app.repositories.sources import now_utc_iso

#: 可审核目标类型 → 表名（硬编码白名单；SQL 表名只来自此映射）。
#: 共 6 类：5 个既有内容实体 + S3-D 新题型落库（``new_question_type``）。
REVIEW_TARGETS: dict[str, str] = {
    "source": "sources",
    "knowledge_node": "knowledge_nodes",
    "question": "questions",
    "question_type": "question_types",
    "rubric": "rubrics",
    "new_question_type": "new_question_types",
}

#: ``audit_logs`` 表的全部列（11 列，顺序与 ``0002_business_core.up.sql`` 一致）。
AUDIT_COLUMNS: tuple[str, ...] = (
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

#: ``audit_logs.target_type`` 的 14 项枚举（与 ``audit_log.schema.json`` 一致）。
AUDIT_TARGET_TYPES: tuple[str, ...] = (
    "source",
    "knowledge_node",
    "knowledge_edge",
    "question",
    "question_type",
    "rubric",
    "ai_provider_config",
    "model_route",
    "prompt_template",
    "prompt_version",
    "memory_item",
    "ai_baseline_package",
    "new_question_type",
    "other",
)

#: ``audit_logs.decision`` 的 8 项枚举（与 ``audit_log.schema.json`` 一致）。
AUDIT_DECISIONS: tuple[str, ...] = (
    "pending",
    "approved",
    "approved_with_changes",
    "rejected",
    "published",
    "rolled_back",
    "archived",
    "not_applicable",
)

#: 把关台流转动作（4 项）。
REVIEW_ACTIONS: tuple[str, ...] = ("submit", "decide", "archive", "withdraw")

#: 把关台流转动作的字面量类型。
ReviewAction = Literal["submit", "decide", "archive", "withdraw"]

#: ``submit`` 允许的当前状态（→ ``pending_review``）。
_SUBMIT_ALLOWED_FROM: frozenset[str] = frozenset({"draft", "rejected", "archived"})
#: ``archive`` 允许的当前状态（→ ``archived``）。
_ARCHIVE_ALLOWED_FROM: frozenset[str] = frozenset({"approved", "approved_with_changes"})
#: ``decide`` 的三种决定 → 审计 ``action`` 值。
_DECISION_AUDIT_ACTIONS: dict[str, str] = {
    "approved": "approve",
    "approved_with_changes": "approve_with_changes",
    "rejected": "reject",
}

_AUDIT_COLUMN_LIST: str = ", ".join(AUDIT_COLUMNS)
_AUDIT_PLACEHOLDERS: str = ", ".join("?" for _ in AUDIT_COLUMNS)
_SELECT_AUDIT_SQL: str = f"SELECT {_AUDIT_COLUMN_LIST} FROM audit_logs"

_TARGET_NOT_FOUND_MESSAGE = "Review target not found"
_INVALID_TARGET_TYPE_MESSAGE = "Invalid review target type"
_INVALID_TRANSITION_MESSAGE = "Invalid status transition"
_UNAUTHENTICATED_MESSAGE = "Authentication required"
_UNKNOWN_ACTOR_MESSAGE = "Unknown actor"
_FORBIDDEN_MESSAGE = "Forbidden"
_SELF_REVIEW_MESSAGE = "Cannot review your own submission"
_VALIDATION_ERROR_MESSAGE = "Validation error"
_INTERNAL_ERROR_MESSAGE = "Internal server error"


def new_audit_id() -> str:
    """生成不可猜测的审计记录 ID：``al_`` 加 32 位小写十六进制（uuid4）。"""
    return f"al_{uuid.uuid4().hex}"


def _invalid_target_type() -> UnprocessableError:
    """构造未知审核目标类型的 422 异常（``details={"field": "target_type"}``）。"""
    return UnprocessableError(
        "INVALID_REVIEW_TARGET_TYPE",
        _INVALID_TARGET_TYPE_MESSAGE,
        {"field": "target_type"},
    )


def _table_for(target_type: str) -> str:
    """按白名单映射返回目标表名；未知类型抛 422 ``INVALID_REVIEW_TARGET_TYPE``。"""
    table = REVIEW_TARGETS.get(target_type)
    if table is None:
        raise _invalid_target_type()
    return table


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把写入时的 ``IntegrityError`` 转译为稳定错误码（兜底，不得 500 泄露 SQL 细节）。

    CHECK / NOT NULL 失败 → 422 ``VALIDATION_ERROR``（模型层与状态机已前置校验，正常请求
    不会触发）；其余约束失败 → 500 ``INTERNAL_ERROR``（通用文案，不透传 SQL 细节）。
    """
    text = str(exc)
    if "CHECK constraint failed" in text or "NOT NULL constraint failed" in text:
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def _decode_audit_row(row: sqlite3.Row) -> dict[str, object]:
    """把审计行转换为字典：``details`` 从 JSON 文本解析为 Python 对象。"""
    item: dict[str, object] = {column: row[column] for column in AUDIT_COLUMNS}
    raw_details = item["details"]
    if isinstance(raw_details, str):
        decoded = json.loads(raw_details)
        item["details"] = decoded if isinstance(decoded, dict) else {}
    return item


def _source_review_version(conn: sqlite3.Connection, target_id: str) -> int:
    """返回 ``source`` 的整数审核版本号（见模块 docstring 的差异登记）。

    取 ``audit_logs`` 中该目标已有的最大 ``target_version``；尚无把关台流转记录时初值为 1。
    必须在写事务内调用，保证与随后写入的审计行一致。
    """
    row = conn.execute(
        "SELECT MAX(target_version) AS max_version FROM audit_logs "
        "WHERE target_type = 'source' AND target_id = ?",
        (target_id,),
    ).fetchone()
    if row is None or row["max_version"] is None:
        return 1
    return int(row["max_version"])


def get_target(
    conn: sqlite3.Connection, target_type: str, target_id: str
) -> dict[str, object] | None:
    """读取可审核目标的当前状态/审核版本号/更新时间；不存在时返回 ``None``。

    表名只来自 :data:`REVIEW_TARGETS` 白名单映射，``target_id`` 参数化绑定。未知
    ``target_type`` 抛 422 ``INVALID_REVIEW_TARGET_TYPE``。``source`` 的 ``version`` 为
    审计链维护的整数审核版本号（不读取其 TEXT 版次字符串列）；其余 5 表读取表内整数
    ``version``。
    """
    table = _table_for(target_type)
    if target_type == "source":
        row = conn.execute(
            "SELECT status, updated_at FROM sources WHERE id = ?",
            (target_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "status": row["status"],
            "version": _source_review_version(conn, target_id),
            "updated_at": row["updated_at"],
        }
    row = conn.execute(
        f"SELECT status, version, updated_at FROM {table} WHERE id = ?",
        (target_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "status": row["status"],
        "version": int(row["version"]),
        "updated_at": row["updated_at"],
    }


def latest_submitter(conn: sqlite3.Connection, target_type: str, target_id: str) -> str | None:
    """返回该目标最近一次提交审核（``action='submit_review'``）的 ``submitted_by``。

    按 ``rowid DESC`` 取最后插入的一条（审计记录只追加；同一毫秒内的多次提交也能取到
    真正最后写入的那条）；无提交记录时返回 ``None``。``target_type``/``target_id``
    均参数化绑定；本函数不校验 ``target_type`` 白名单，调用方（如
    :func:`apply_transition`）负责先校验。
    """
    row = conn.execute(
        "SELECT submitted_by FROM audit_logs "
        "WHERE target_type = ? AND target_id = ? AND action = 'submit_review' "
        "ORDER BY rowid DESC LIMIT 1",
        (target_type, target_id),
    ).fetchone()
    if row is None:
        return None
    value = row["submitted_by"]
    return value if isinstance(value, str) else None


def _next_status(action: ReviewAction, current_status: str, decision: str | None) -> str:
    """按状态机计算目标状态；非法转换抛 409 ``INVALID_STATUS_TRANSITION``。

    ``details`` 固定为 ``{"from": 当前状态, "to": 期望目标状态}``。``decision`` 对
    ``decide`` 必须是 :data:`ReviewDecision` 三值之一（其余动作忽略）。
    """
    if action == "submit":
        target_status = "pending_review"
        allowed_from = _SUBMIT_ALLOWED_FROM
    elif action == "decide":
        if decision not in _DECISION_AUDIT_ACTIONS:
            raise ValueError(f"invalid decision for decide: {decision!r}")
        target_status = decision
        allowed_from = frozenset({"pending_review"})
    elif action == "archive":
        target_status = "archived"
        allowed_from = _ARCHIVE_ALLOWED_FROM
    elif action == "withdraw":
        target_status = "draft"
        allowed_from = frozenset({"pending_review"})
    else:  # pragma: no cover - ReviewAction 字面量已约束，防御直接调用
        raise ValueError(f"unknown review action: {action!r}")
    if current_status not in allowed_from:
        raise ConflictError(
            "INVALID_STATUS_TRANSITION",
            _INVALID_TRANSITION_MESSAGE,
            {"from": current_status, "to": target_status},
        )
    return target_status


def _audit_action_for(action: ReviewAction, new_status: str) -> str:
    """由流转动作与目标状态得到审计 ``action`` 字段。"""
    if action == "submit":
        return "submit_review"
    if action == "decide":
        return _DECISION_AUDIT_ACTIONS[new_status]
    if action == "archive":
        return "archive"
    return "withdraw"


def _audit_decision_for(action: ReviewAction, new_status: str) -> str:
    """由流转动作与目标状态得到审计 ``decision`` 字段。"""
    if action == "submit":
        return "pending"
    if action == "decide":
        return new_status
    if action == "archive":
        return "archived"
    return "not_applicable"


def apply_transition(
    conn: sqlite3.Connection,
    target_type: str,
    target_id: str,
    *,
    actor_id: str | None,
    action: ReviewAction,
    decision: str | None = None,
    comment: str | None = None,
    actor_role: str | None = None,
) -> dict[str, object]:
    """在单个 ``BEGIN IMMEDIATE`` 事务内完成一次把关台流转并写审计留痕。

    固定校验顺序（失败即回滚，不改状态、不写审计）：

    1. ``target_type`` 不在 :data:`REVIEW_TARGETS` → 422 ``INVALID_REVIEW_TARGET_TYPE``；
    2. 身份：``actor_id`` 为 None/空白 → 401 ``UNAUTHENTICATED``；``users`` 表无此 id
       → 401 ``UNKNOWN_ACTOR``（``details={}``，不回显 actor id）；
    3. 角色：``decide``/``archive`` 仅 ``admin``，否则 403 ``FORBIDDEN``；
    4. 目标存在性：读 ``status``/``version``，不存在 → 404 ``REVIEW_TARGET_NOT_FOUND``；
    5. 动作级权限：``withdraw`` 要求 actor 是最近一次提交人（``audit_logs`` 中该目标最新
       一条 ``action='submit_review'`` 的 ``submitted_by``）或 ``admin``，否则 403
       ``FORBIDDEN``；``decide`` 若 actor 等于最近提交人 → 403 ``SELF_REVIEW_FORBIDDEN``
       （admin 也不能审自己提交的条目；无提交记录时不判自审）；``archive`` 不要求提交人
       不同；
    6. 状态机（见模块 docstring）→ 非法 409 ``INVALID_STATUS_TRANSITION``。

    通过后在同一事务内 ``UPDATE <表> SET status = ?, version = version + 1, updated_at = ?``、
    ``INSERT INTO audit_logs``（11 列）并回读目标与审计行，返回::

        {"target_type", "target_id", "status", "version", "audit_log": {...11 字段...}}

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        target_type: 目标类型字符串（必须在 :data:`REVIEW_TARGETS` 白名单内）。
        target_id: 目标主键值（参数化绑定）。
        actor_id: 当前已认证用户的 ``users.id``（HTTP 层取自 ``get_current_user``）；
            None/空白 → 401 ``UNAUTHENTICATED``。
        action: 流转动作 ``submit`` / ``decide`` / ``archive`` / ``withdraw``。
        decision: ``decide`` 时的决定（``approved``/``approved_with_changes``/``rejected``）；
            其余动作忽略（审计中不使用）。
        comment: ``decide`` 时的审核意见（可为 None/空串）；其余动作审计中恒为 NULL。
        actor_role: 仅作签名兼容保留，不参与权限判定；权限一律以事务内 ``users.role``
            为准，防止调用方伪造角色。

    返回:
        流转后的目标状态/版本与完整审计记录字典（``audit_log.details`` 已反序列化）。

    异常:
        :class:`app.errors.UnprocessableError`：422 ``INVALID_REVIEW_TARGET_TYPE``。
        :class:`app.errors.UnauthorizedError`：401 ``UNAUTHENTICATED``/``UNKNOWN_ACTOR``。
        :class:`app.errors.ForbiddenError`：403 ``FORBIDDEN``/``SELF_REVIEW_FORBIDDEN``。
        :class:`app.errors.NotFoundError`：404 ``REVIEW_TARGET_NOT_FOUND``。
        :class:`app.errors.ConflictError`：409 ``INVALID_STATUS_TRANSITION``。
        :class:`app.errors.AppError`：数据库约束失败的兜底转译。
        ``ValueError``：内部调用传入了未知 action 或非法 decision。
    """
    table = _table_for(target_type)
    if action not in REVIEW_ACTIONS:
        raise ValueError(f"unknown review action: {action!r}")
    if action == "decide" and decision not in _DECISION_AUDIT_ACTIONS:
        raise ValueError(f"invalid decision for decide: {decision!r}")
    if actor_id is None or not actor_id.strip():
        raise UnauthorizedError("UNAUTHENTICATED", _UNAUTHENTICATED_MESSAGE)

    try:
        with transaction(conn):
            actor_row = conn.execute(
                "SELECT id, username, role FROM users WHERE id = ?", (actor_id,)
            ).fetchone()
            if actor_row is None:
                raise UnauthorizedError("UNKNOWN_ACTOR", _UNKNOWN_ACTOR_MESSAGE)
            role = str(actor_row["role"])
            is_admin = role == "admin"

            if action in ("decide", "archive") and not is_admin:
                raise ForbiddenError("FORBIDDEN", _FORBIDDEN_MESSAGE)

            if target_type == "source":
                # sources.version 是 TEXT 版次字符串（D3 契约），不能自增；审核版本号走审计链。
                target_row = conn.execute(
                    "SELECT status FROM sources WHERE id = ?",
                    (target_id,),
                ).fetchone()
                if target_row is None:
                    raise NotFoundError("REVIEW_TARGET_NOT_FOUND", _TARGET_NOT_FOUND_MESSAGE)
                current_status = str(target_row["status"])
                current_version = _source_review_version(conn, target_id)
            else:
                target_row = conn.execute(
                    f"SELECT status, version FROM {table} WHERE id = ?",
                    (target_id,),
                ).fetchone()
                if target_row is None:
                    raise NotFoundError("REVIEW_TARGET_NOT_FOUND", _TARGET_NOT_FOUND_MESSAGE)
                current_status = str(target_row["status"])
                current_version = int(target_row["version"])

            submitter: str | None = None
            if action in ("decide", "archive", "withdraw"):
                submitter = latest_submitter(conn, target_type, target_id)

            if action == "withdraw" and not is_admin and submitter != actor_id:
                raise ForbiddenError("FORBIDDEN", _FORBIDDEN_MESSAGE)
            if action == "decide" and submitter is not None and submitter == actor_id:
                raise ForbiddenError("SELF_REVIEW_FORBIDDEN", _SELF_REVIEW_MESSAGE)

            new_status = _next_status(action, current_status, decision)
            audit_action = _audit_action_for(action, new_status)
            audit_decision = _audit_decision_for(action, new_status)
            if action in ("submit", "withdraw"):
                submitted_by = actor_id
                reviewed_by: str | None = None
            else:
                submitted_by = submitter if submitter is not None else actor_id
                reviewed_by = actor_id
            audit_comment = comment if action == "decide" else None
            new_version = current_version + 1
            now = now_utc_iso()
            audit_id = new_audit_id()
            details_json = json.dumps(
                {"from": current_status, "to": new_status},
                ensure_ascii=False,
                allow_nan=False,
            )

            if target_type == "source":
                updated = conn.execute(
                    "UPDATE sources SET status = ?, updated_at = ? WHERE id = ?",
                    (new_status, now, target_id),
                )
            else:
                updated = conn.execute(
                    f"UPDATE {table} SET status = ?, version = version + 1, updated_at = ? "
                    "WHERE id = ?",
                    (new_status, now, target_id),
                )
            if updated.rowcount != 1:  # pragma: no cover - 写锁下目标已确认存在
                raise RuntimeError("审核目标更新失败")
            conn.execute(
                f"INSERT INTO audit_logs ({_AUDIT_COLUMN_LIST}) VALUES ({_AUDIT_PLACEHOLDERS})",
                (
                    audit_id,
                    target_type,
                    target_id,
                    audit_action,
                    submitted_by,
                    reviewed_by,
                    audit_decision,
                    audit_comment,
                    details_json,
                    new_version,
                    now,
                ),
            )
            # rubric 审核通过（approved / approved_with_changes）：同一事务内把采分点/总分
            # 回写到引用该 rubric 的题目的内联 rubric（幂等；不触发回退/驳回；不改题干等）。
            if target_type == "rubric" and action == "decide" and new_status in APPROVED_DECISIONS:
                sync_inline_rubric(conn, target_id, actor_id=actor_id, now=now, decision=new_status)
            if target_type == "source":
                updated_target = conn.execute(
                    "SELECT status, updated_at FROM sources WHERE id = ?",
                    (target_id,),
                ).fetchone()
            else:
                updated_target = conn.execute(
                    f"SELECT status, version, updated_at FROM {table} WHERE id = ?",
                    (target_id,),
                ).fetchone()
            audit_row = conn.execute(f"{_SELECT_AUDIT_SQL} WHERE id = ?", (audit_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc

    if updated_target is None or audit_row is None:  # pragma: no cover - 同事务刚写入
        raise RuntimeError("审核流转回读失败")
    audit_log = _decode_audit_row(audit_row)
    if target_type == "source":
        final_version = int(audit_log["target_version"])
    else:
        final_version = int(updated_target["version"])
    return {
        "target_type": target_type,
        "target_id": target_id,
        "status": str(updated_target["status"]),
        "version": final_version,
        "audit_log": audit_log,
    }


def get_audit_log(conn: sqlite3.Connection, log_id: str) -> dict[str, object] | None:
    """按 ID 读取一条审计记录（``details`` 已反序列化）；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_AUDIT_SQL} WHERE id = ?", (log_id,)).fetchone()
    return _decode_audit_row(row) if row is not None else None


def list_audit_logs(
    conn: sqlite3.Connection,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    action: str | None = None,
    decision: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出审计记录（``id`` 升序，游标分页），返回 ``(items, next_cursor, total)``。

    过滤列只来自固定白名单列名，值一律通过 ``?`` 绑定；``cursor`` 为上一页最后一项的
    ``id``（空串视为未提供），下一页取 ``id > cursor``；``LIMIT limit + 1`` 判断是否还有
    下一页，只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (
        ("target_type", target_type),
        ("target_id", target_id),
        ("action", action),
        ("decision", decision),
    ):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM audit_logs{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_AUDIT_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_audit_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def _encode_pending_cursor(target_type: str, target_id: str) -> str:
    """把合并待审列表的游标编码为不透明字符串（base64url(JSON)，无 ``=`` 填充）。"""
    raw = json.dumps(
        {"target_type": target_type, "target_id": target_id},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_pending_cursor(cursor: str) -> tuple[str, str]:
    """解码合并待审列表游标；格式非法抛 422 ``VALIDATION_ERROR``（不泄露内部细节）。"""
    invalid = UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        decoded = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
        payload = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeError):
        raise invalid from None
    if not isinstance(payload, dict):
        raise invalid
    target_type = payload.get("target_type")
    target_id = payload.get("target_id")
    if not isinstance(target_type, str) or target_type not in REVIEW_TARGETS:
        raise invalid
    if not isinstance(target_id, str) or not target_id:
        raise invalid
    return target_type, target_id


#: 待审摘要 ``title`` 的最大字符数（超出截断并追加省略号）。
_PENDING_TITLE_MAX_LENGTH = 80
#: 待审摘要 ``summary`` 的最大字符数（超出截断并追加省略号）。
_PENDING_SUMMARY_MAX_LENGTH = 200


def _collapse_pending_text(value: object, max_length: int) -> str | None:
    """把待审摘要源文本折叠空白并截断到 ``max_length``；非字符串或空白返回 None。"""
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split())
    if not normalized:
        return None
    if len(normalized) <= max_length:
        return normalized
    return normalized[: max_length - 1].rstrip() + "…"


def _decode_pending_json(raw: object) -> object:
    """把 JSON 文本列解析为 Python 对象；非文本原样返回，坏 JSON 返回 None。"""
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _attach_pending_meta(conn: sqlite3.Connection, items: list[dict[str, object]]) -> None:
    """为待审列表项只读附加 ``title``/``summary``（原地写入字典，不写库）。

    按 ``target_type`` 分组后用参数化 ``IN (...)`` 批量读取对应实体的标题/摘要来源；
    表名与列名只来自本模块硬编码分支，值一律通过 ``?`` 绑定。各类型摘要来源：

    - ``source``：``title=name``，``summary="{level} 级 · {source_type}"``。
    - ``knowledge_node``：``title=name``，``summary=description.concept``。
    - ``question``：``title``/``summary`` 均取 ``stem.text``（分别截断到 80/200 字符）。
    - ``question_type``：``title=name``，``summary`` 依次尝试
      ``similarity_points.stem_structure`` → ``question_signals[0]`` → ``thinking_methods`` 拼接。
    - ``rubric``：``title="评分细则 · {question_id}"``（无绑定为“通用评分细则”），
      ``summary="{n} 个采分点 · 总分 {total_points:g} · {第一个采分点描述}"``。

    读取不到的项或无法提取的字段为 ``None``；摘要文本只做空白折叠与截断，不改原表数据。
    """
    if not items:
        return
    grouped: dict[str, list[str]] = {}
    for item in items:
        grouped.setdefault(str(item["target_type"]), []).append(str(item["target_id"]))
    meta: dict[tuple[str, str], tuple[str | None, str | None]] = {}
    for target_type_name, ids in grouped.items():
        placeholders = ", ".join("?" for _ in ids)
        if target_type_name == "source":
            rows = conn.execute(
                f"SELECT id, name, level, source_type FROM sources WHERE id IN ({placeholders})",
                ids,
            ).fetchall()
            for row in rows:
                title = _collapse_pending_text(row["name"], _PENDING_TITLE_MAX_LENGTH)
                summary = _collapse_pending_text(
                    f"{row['level']} 级 · {row['source_type']}", _PENDING_SUMMARY_MAX_LENGTH
                )
                meta[("source", str(row["id"]))] = (title, summary)
        elif target_type_name == "knowledge_node":
            rows = conn.execute(
                f"SELECT id, name, description FROM knowledge_nodes WHERE id IN ({placeholders})",
                ids,
            ).fetchall()
            for row in rows:
                description = _decode_pending_json(row["description"])
                concept = description.get("concept") if isinstance(description, dict) else None
                title = _collapse_pending_text(row["name"], _PENDING_TITLE_MAX_LENGTH)
                summary = _collapse_pending_text(concept, _PENDING_SUMMARY_MAX_LENGTH)
                meta[("knowledge_node", str(row["id"]))] = (title, summary)
        elif target_type_name == "question":
            rows = conn.execute(
                f"SELECT id, stem FROM questions WHERE id IN ({placeholders})", ids
            ).fetchall()
            for row in rows:
                stem = _decode_pending_json(row["stem"])
                text = stem.get("text") if isinstance(stem, dict) else None
                meta[("question", str(row["id"]))] = (
                    _collapse_pending_text(text, _PENDING_TITLE_MAX_LENGTH),
                    _collapse_pending_text(text, _PENDING_SUMMARY_MAX_LENGTH),
                )
        elif target_type_name == "question_type":
            rows = conn.execute(
                "SELECT id, name, thinking_methods, question_signals, similarity_points "
                f"FROM question_types WHERE id IN ({placeholders})",
                ids,
            ).fetchall()
            for row in rows:
                summary = None
                similarity = _decode_pending_json(row["similarity_points"])
                if isinstance(similarity, dict):
                    summary = _collapse_pending_text(
                        similarity.get("stem_structure"), _PENDING_SUMMARY_MAX_LENGTH
                    )
                if summary is None:
                    signals = _decode_pending_json(row["question_signals"])
                    if isinstance(signals, list) and signals:
                        summary = _collapse_pending_text(signals[0], _PENDING_SUMMARY_MAX_LENGTH)
                if summary is None:
                    methods = _decode_pending_json(row["thinking_methods"])
                    if isinstance(methods, list):
                        joined = " · ".join(method for method in methods if isinstance(method, str))
                        summary = _collapse_pending_text(joined, _PENDING_SUMMARY_MAX_LENGTH)
                meta[("question_type", str(row["id"]))] = (
                    _collapse_pending_text(row["name"], _PENDING_TITLE_MAX_LENGTH),
                    summary,
                )
        elif target_type_name == "rubric":
            rows = conn.execute(
                "SELECT id, question_id, scoring_points, total_points FROM rubrics "
                f"WHERE id IN ({placeholders})",
                ids,
            ).fetchall()
            for row in rows:
                question_id = row["question_id"]
                raw_title = (
                    f"评分细则 · {question_id}"
                    if isinstance(question_id, str) and question_id
                    else "通用评分细则"
                )
                title = _collapse_pending_text(raw_title, _PENDING_TITLE_MAX_LENGTH)
                scoring_points = _decode_pending_json(row["scoring_points"])
                total_points = row["total_points"]
                has_total = isinstance(total_points, (int, float)) and not isinstance(
                    total_points, bool
                )
                summary = None
                if isinstance(scoring_points, list):
                    parts = [f"{len(scoring_points)} 个采分点"]
                    if has_total:
                        parts.append(f"总分 {float(total_points):g}")
                    first = scoring_points[0] if scoring_points else None
                    if isinstance(first, dict) and isinstance(first.get("description"), str):
                        parts.append(str(first["description"]))
                    summary = _collapse_pending_text(" · ".join(parts), _PENDING_SUMMARY_MAX_LENGTH)
                elif has_total:
                    summary = _collapse_pending_text(
                        f"总分 {float(total_points):g}", _PENDING_SUMMARY_MAX_LENGTH
                    )
                meta[("rubric", str(row["id"]))] = (title, summary)
        elif target_type_name == "new_question_type":
            rows = conn.execute(
                "SELECT id, title, category, how_to_solve, test_what, new_where "
                f"FROM new_question_types WHERE id IN ({placeholders})",
                ids,
            ).fetchall()
            for row in rows:
                title = _collapse_pending_text(row["title"], _PENDING_TITLE_MAX_LENGTH)
                summary = None
                for column in ("category", "how_to_solve", "test_what", "new_where"):
                    summary = _collapse_pending_text(row[column], _PENDING_SUMMARY_MAX_LENGTH)
                    if summary is not None:
                        break
                meta[("new_question_type", str(row["id"]))] = (title, summary)
    for item in items:
        key = (str(item["target_type"]), str(item["target_id"]))
        title, summary = meta.get(key, (None, None))
        item["title"] = title
        item["summary"] = summary


def _attach_pending_submitters(conn: sqlite3.Connection, items: list[dict[str, object]]) -> None:
    """为待审列表项附加最近提交人（``submitted_by``）与显示名（``submitted_by_name``）。

    ``submitted_by`` 取该目标最近一次 ``action='submit_review'`` 审计的 ``submitted_by``
    （无提交记录为 ``None``）；``submitted_by_name`` 取 ``users.display_name``（用户不存在
    或未设置显示名时为 ``None``）。只读，不修改任何表数据。
    """
    if not items:
        return
    submitters: dict[tuple[str, str], str | None] = {}
    for item in items:
        key = (str(item["target_type"]), str(item["target_id"]))
        submitters[key] = latest_submitter(conn, key[0], key[1])
    user_ids = sorted({value for value in submitters.values() if isinstance(value, str)})
    names: dict[str, str | None] = {}
    if user_ids:
        placeholders = ", ".join("?" for _ in user_ids)
        rows = conn.execute(
            f"SELECT id, display_name FROM users WHERE id IN ({placeholders})", user_ids
        ).fetchall()
        for row in rows:
            display_name = row["display_name"]
            names[str(row["id"])] = display_name if isinstance(display_name, str) else None
    for item in items:
        key = (str(item["target_type"]), str(item["target_id"]))
        submitter = submitters.get(key)
        item["submitted_by"] = submitter
        item["submitted_by_name"] = names.get(submitter) if submitter is not None else None


def list_pending(
    conn: sqlite3.Connection,
    target_type: str | None = None,
    *,
    limit: int,
    cursor: str | None = None,
    include_meta: bool = False,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出待审（``status='pending_review'``）的可审核目标，返回
    ``(items, next_cursor, total)``。

    - 给定 ``target_type``：只查对应白名单表，按 ``target_id``（即主键 ``id``）升序；
      ``cursor`` 为上一页最后一项的 ``target_id``（空串视为未提供）；``next_cursor`` 为
      本页最后一项的 ``target_id``。
    - 未给定 ``target_type``：合并全部可审核目标表（表名只来自 :data:`REVIEW_TARGETS`），按
      ``(target_type, target_id)`` 字典序升序；``cursor`` 为不透明字符串
      （:func:`_encode_pending_cursor` 生成的 base64url(JSON)），非法游标抛 422
      ``VALIDATION_ERROR``；``next_cursor`` 同格式，末页为 ``None``。
    - 未知 ``target_type`` 抛 422 ``INVALID_REVIEW_TARGET_TYPE``（``details={"field":
      "target_type"}``）。

    每一项为 ``{"target_type", "target_id", "status", "version", "updated_at",
    "submitted_by", "submitted_by_name"}``；``include_meta=True`` 时每项额外带 ``title``
    与 ``summary``（S3 待审摘要，可为 None，从对应实体的标题/题干/描述等字段只读提取并
    按字符数截断；不改变原表数据）。``total`` 为满足条件（可选 ``target_type`` 过滤）的
    待审条目总数（``COUNT(*)``，不受 ``cursor``/``limit`` 分页影响）。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    # sources.version 是 TEXT 版次字符串，审核版本号取审计链（见模块 docstring）。
    _source_version_expr = (
        "COALESCE((SELECT MAX(a.target_version) FROM audit_logs a "
        "WHERE a.target_type = 'source' AND a.target_id = s.id), 1)"
    )
    if target_type is not None:
        table = _table_for(target_type)
        params: list[object] = []
        count_row = conn.execute(
            f"SELECT COUNT(*) AS n FROM {table} WHERE status = 'pending_review'"
        ).fetchone()
        total = int(count_row["n"]) if count_row is not None else 0
        if target_type == "source":
            cursor_clause = ""
            if cursor:
                cursor_clause = " AND s.id > ?"
                params.append(cursor)
            sql = (
                "SELECT s.id AS id, s.status AS status, s.updated_at AS updated_at, "
                f"{_source_version_expr} AS version "
                "FROM sources s WHERE s.status = 'pending_review'"
                f"{cursor_clause} ORDER BY s.id ASC LIMIT ?"
            )
        else:
            filters = ["status = 'pending_review'"]
            if cursor:
                filters.append("id > ?")
                params.append(cursor)
            sql = (
                f"SELECT id, status, version, updated_at FROM {table} "
                f"WHERE {' AND '.join(filters)} ORDER BY id ASC LIMIT ?"
            )
        params.append(limit + 1)
        rows = conn.execute(sql, params).fetchall()
        items = [
            {
                "target_type": target_type,
                "target_id": row["id"],
                "status": row["status"],
                "version": int(row["version"]),
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]
        if len(items) <= limit:
            page, next_cursor = items, None
        else:
            page = items[:limit]
            next_cursor = str(page[-1]["target_id"])
        _attach_pending_submitters(conn, page)
        if include_meta:
            _attach_pending_meta(conn, page)
        return page, next_cursor, total

    branches: list[str] = []
    params = []
    for type_value, table_name in REVIEW_TARGETS.items():
        if type_value == "source":
            branches.append(
                "SELECT ? AS target_type, s.id AS target_id, s.status AS status, "
                f"{_source_version_expr} AS version, s.updated_at AS updated_at "
                "FROM sources s WHERE s.status = ?"
            )
        else:
            branches.append(
                f"SELECT ? AS target_type, id AS target_id, status, version, updated_at "
                f"FROM {table_name} WHERE status = ?"
            )
        params.extend([type_value, "pending_review"])
    merged_sql = " UNION ALL ".join(branches)
    count_branches = [
        f"SELECT 1 AS one FROM {table_name} WHERE status = 'pending_review'"
        for table_name in REVIEW_TARGETS.values()
    ]
    total_row = conn.execute(
        "SELECT COUNT(*) AS n FROM (" + " UNION ALL ".join(count_branches) + ")"
    ).fetchone()
    total = int(total_row["n"]) if total_row is not None else 0
    after: tuple[str, str] | None = None
    if cursor:
        after = _decode_pending_cursor(cursor)
    where_clause = ""
    if after is not None:
        where_clause = " WHERE (target_type > ? OR (target_type = ? AND target_id > ?))"
        params.extend([after[0], after[0], after[1]])
    sql = (
        "SELECT target_type, target_id, status, version, updated_at "
        f"FROM ({merged_sql}){where_clause} ORDER BY target_type ASC, target_id ASC LIMIT ?"
    )
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [
        {
            "target_type": row["target_type"],
            "target_id": row["target_id"],
            "status": row["status"],
            "version": int(row["version"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]
    if len(items) <= limit:
        page, next_cursor = items, None
    else:
        page = items[:limit]
        last = page[-1]
        next_cursor = _encode_pending_cursor(str(last["target_type"]), str(last["target_id"]))
    _attach_pending_submitters(conn, page)
    if include_meta:
        _attach_pending_meta(conn, page)
    return page, next_cursor, total


__all__ = [
    "AUDIT_COLUMNS",
    "AUDIT_DECISIONS",
    "AUDIT_TARGET_TYPES",
    "REVIEW_ACTIONS",
    "REVIEW_TARGETS",
    "ReviewAction",
    "apply_transition",
    "get_audit_log",
    "get_target",
    "latest_submitter",
    "list_audit_logs",
    "list_pending",
    "new_audit_id",
    "now_utc_iso",
]
