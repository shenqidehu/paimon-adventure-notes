"""S3 内容写接口仓储层：rubrics / question_types 草稿创建、更新、版本与审计。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI；所有 SQL
参数化（表名/列名只来自本模块与读仓储的硬编码常量），写操作都在
:func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE`` 事务内完成。

规则：

- **创建**（:func:`create_rubric` / :func:`create_question_type`）：服务端生成不可猜测主键
  （``rb_``/``qt_`` + uuid4 hex），固定 ``status="draft"``、``version=1``，写入同一 UTC 毫秒
  时刻的 ``created_at``/``updated_at``，并在同一事务写一条审计（``action="create_rubric"`` /
  ``"create_question_type"``、``decision="not_applicable"``、``target_version=1``）。
- **更新**（:func:`update_rubric` / :func:`update_question_type`）：只有 ``draft``/``rejected``
  可编辑；其余状态（``pending_review``/``approved``/``approved_with_changes``/``archived``）
  抛 409 ``CONTENT_NOT_EDITABLE``，不修改任何数据。可编辑时在事务内读取当前行、合并 patch、
  校验合并后的业务规则、``version+1``、刷新 ``updated_at``，并写审计
  （``action="update_rubric"`` / ``"update_question_type"``，``details`` 含
  ``changed_fields`` 与 ``from_version``，``target_version`` 为新版本）。
- **状态只能经把关台流转**：本模块不提供修改 ``status`` 的入口，更新白名单不含 ``status``；
  提交/审核/下架/撤回仍由 :mod:`app.repositories.reviews` 处理（流转同样 ``version+1``）。
- **版本冲突**：``rubrics`` 有 ``UNIQUE (question_id, version)``。写入路径在事务内先检查
  同题其他评分细则；正常调用不会触发唯一约束，并发兜底命中时转译为 409
  ``RUBRIC_CONFLICT``。
- **跨字段业务规则**（与 ``tools/content_pack/common.py`` 的校验口径一致，违反抛 422
  ``VALIDATION_ERROR``，``details={"field": ...}``，不写任何数据）：

  - rubric：采分点 ``id`` 不得重复；``total_points`` 必须等于各采分点 ``points`` 之和
    （``math.isclose``，``rel_tol=abs_tol=1e-9``）。
  - question_type：``solution_flow`` 的 ``step`` 必须是从 1 连续递增；``difficulty_range.min``
    不得高于 ``max``（按 basic < medium < gaokao_final < qiangji_reference < extension）。
- **引用校验**：rubric 的 ``question_id`` 非 null 时必须是已存在题目（否则 422
  ``VALIDATION_ERROR``，``details={"field": "question_id"}``）；且一个题目在本写入路径下
  只能绑定一条评分细则（否则 409 ``RUBRIC_ALREADY_EXISTS``）。``question_id=null`` 的通用
  评分细则可有多条（SQLite 的 UNIQUE 不约束 NULL）。question_type 的
  ``knowledge_points``/``typical_question_ids`` 等是 JSON 文本引用，不做存在性校验（与内容包
  导入器一致）。
"""

from __future__ import annotations

import json
import math
import sqlite3
import uuid

from app.db.transaction import transaction
from app.errors import AppError, ConflictError, UnprocessableError
from app.repositories.question_types import QUESTION_TYPE_COLUMNS, get_question_type
from app.repositories.rubrics import RUBRIC_COLUMNS, get_rubric
from app.repositories.sources import now_utc_iso
from app.schemas.s3_content import DIFFICULTY_ORDER

#: rubric PATCH 允许更新的列（白名单；SET 片段只从这些固定列名生成）。
RUBRIC_UPDATABLE_COLUMNS: tuple[str, ...] = (
    "question_id",
    "scoring_points",
    "total_points",
    "basis_sources",
    "ai_info",
)

#: question_type PATCH 允许更新的列（白名单；SET 片段只从这些固定列名生成）。
QUESTION_TYPE_UPDATABLE_COLUMNS: tuple[str, ...] = (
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
    "sources",
    "ai_info",
)

#: 允许直接编辑内容的状态（其余状态只能经把关台流转，不可直接 PATCH 内容）。
EDITABLE_STATUSES: frozenset[str] = frozenset({"draft", "rejected"})

_RUBRIC_JSON_COLUMNS: frozenset[str] = frozenset({"scoring_points", "basis_sources", "ai_info"})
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

_RUBRIC_PLACEHOLDERS: str = ", ".join("?" for _ in RUBRIC_COLUMNS)
_INSERT_RUBRIC_SQL: str = (
    f"INSERT INTO rubrics ({', '.join(RUBRIC_COLUMNS)}) VALUES ({_RUBRIC_PLACEHOLDERS})"
)
_QUESTION_TYPE_PLACEHOLDERS: str = ", ".join("?" for _ in QUESTION_TYPE_COLUMNS)
_INSERT_QUESTION_TYPE_SQL: str = (
    f"INSERT INTO question_types ({', '.join(QUESTION_TYPE_COLUMNS)}) "
    f"VALUES ({_QUESTION_TYPE_PLACEHOLDERS})"
)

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

_VALIDATION_ERROR_MESSAGE = "Validation error"
_INTERNAL_ERROR_MESSAGE = "Internal server error"
_NOT_EDITABLE_MESSAGE = "Content is not editable in its current status"
_RUBRIC_EXISTS_MESSAGE = "A rubric already exists for this question"
_RUBRIC_CONFLICT_MESSAGE = "Rubric conflicts with existing data"


def new_rubric_id() -> str:
    """生成不可猜测的评分细则 ID：``rb_`` 加 32 位小写十六进制（uuid4）。"""
    return f"rb_{uuid.uuid4().hex}"


def new_question_type_id() -> str:
    """生成不可猜测的题型卡 ID：``qt_`` 加 32 位小写十六进制（uuid4）。"""
    return f"qt_{uuid.uuid4().hex}"


def new_audit_id() -> str:
    """生成不可猜测的审计记录 ID：``al_`` 加 32 位小写十六进制（uuid4，与把关台同口径）。"""
    return f"al_{uuid.uuid4().hex}"


def _json_dump(value: object, column: str) -> str:
    """把 JSON 列的值序列化为文本（``ensure_ascii=False`` 保留中文，禁止 NaN/Infinity）。"""
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"列 {column} 的值无法序列化为 JSON") from exc


def _validation_error(field: str) -> UnprocessableError:
    """构造业务校验失败的 422 异常（只暴露安全的字段名，不回显输入原文）。"""
    return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE, {"field": field})


def _not_editable(target_type: str, status: str) -> ConflictError:
    """构造 409 ``CONTENT_NOT_EDITABLE`` 异常（携带目标类型与当前状态）。"""
    return ConflictError(
        "CONTENT_NOT_EDITABLE",
        _NOT_EDITABLE_MESSAGE,
        {"target_type": target_type, "status": status},
    )


def validate_rubric_data(data: dict[str, object]) -> None:
    """校验合并后的评分细则业务规则；违反抛 422 ``VALIDATION_ERROR``。

    检查：``scoring_points`` 为非空列表且每个采分点 ``id`` 非空、不重复；``total_points``
    等于全部采分点 ``points`` 之和（``math.isclose(rel_tol=1e-9, abs_tol=1e-9)``）。
    字段类型/范围已由 Pydantic 请求模型与数据库约束保证，本函数只做跨字段业务校验。
    """
    points = data.get("scoring_points")
    if not isinstance(points, list) or not points:
        raise _validation_error("scoring_points")
    seen_ids: set[str] = set()
    total_of_points = 0.0
    for item in points:
        if not isinstance(item, dict):
            raise _validation_error("scoring_points")
        point_id = item.get("id")
        if not isinstance(point_id, str) or not point_id or point_id in seen_ids:
            raise _validation_error("scoring_points")
        seen_ids.add(point_id)
        value = item.get("points")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _validation_error("scoring_points")
        total_of_points += float(value)
    total = data.get("total_points")
    if isinstance(total, bool) or not isinstance(total, (int, float)):
        raise _validation_error("total_points")
    if not math.isclose(total_of_points, float(total), rel_tol=1e-9, abs_tol=1e-9):
        raise _validation_error("total_points")


def validate_question_type_data(data: dict[str, object]) -> None:
    """校验合并后的题型卡业务规则；违反抛 422 ``VALIDATION_ERROR``。

    检查：``solution_flow`` 的 ``step`` 从 1 开始连续递增（空数组允许）；
    ``difficulty_range.min`` 不高于 ``difficulty_range.max``（按
    :data:`app.schemas.s3_content.DIFFICULTY_ORDER` 的顺序）。
    """
    flow = data.get("solution_flow")
    if not isinstance(flow, list):
        raise _validation_error("solution_flow")
    for index, item in enumerate(flow):
        if not isinstance(item, dict):
            raise _validation_error("solution_flow")
        step = item.get("step")
        if isinstance(step, bool) or not isinstance(step, int) or step != index + 1:
            raise _validation_error("solution_flow")
    difficulty = data.get("difficulty_range")
    if not isinstance(difficulty, dict):
        raise _validation_error("difficulty_range")
    low = difficulty.get("min")
    high = difficulty.get("max")
    order: tuple[str, ...] = tuple(item.value for item in DIFFICULTY_ORDER)
    if low not in order or high not in order or order.index(str(low)) > order.index(str(high)):
        raise _validation_error("difficulty_range")


def _translate_rubric_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把 rubric 写入的 ``IntegrityError`` 转译为稳定错误码（不透传 SQL 细节）。"""
    text = str(exc)
    if "UNIQUE constraint failed" in text:
        return ConflictError("RUBRIC_CONFLICT", _RUBRIC_CONFLICT_MESSAGE)
    if (
        "CHECK constraint failed" in text
        or "NOT NULL constraint failed" in text
        or "FOREIGN KEY constraint failed" in text
    ):
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def _translate_question_type_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把 question_type 写入的 ``IntegrityError`` 转译为稳定错误码（不透传 SQL 细节）。"""
    text = str(exc)
    if (
        "CHECK constraint failed" in text
        or "NOT NULL constraint failed" in text
        or "FOREIGN KEY constraint failed" in text
    ):
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def _insert_audit(
    conn: sqlite3.Connection,
    *,
    target_type: str,
    target_id: str,
    action: str,
    actor_id: str,
    details: dict[str, object],
    target_version: int,
    now: str,
) -> None:
    """在调用方事务内插入一条 ``audit_logs``（``decision`` 固定 ``not_applicable``）。"""
    conn.execute(
        _INSERT_AUDIT_SQL,
        (
            new_audit_id(),
            target_type,
            target_id,
            action,
            actor_id,
            None,
            "not_applicable",
            None,
            json.dumps(details, ensure_ascii=False, allow_nan=False),
            target_version,
            now,
        ),
    )


def _check_question_exists(conn: sqlite3.Connection, question_id: str) -> None:
    """确认绑定的题目存在；不存在抛 422 ``VALIDATION_ERROR``（``field=question_id``）。"""
    row = conn.execute("SELECT 1 FROM questions WHERE id = ?", (question_id,)).fetchone()
    if row is None:
        raise _validation_error("question_id")


def _rubric_insert_values(rubric_id: str, now: str, data: dict[str, object]) -> tuple[object, ...]:
    """按 :data:`app.repositories.rubrics.RUBRIC_COLUMNS` 顺序组装 INSERT 参数。"""
    return (
        rubric_id,
        data.get("question_id"),
        _json_dump(data["scoring_points"], "scoring_points"),
        data["total_points"],
        _json_dump(data.get("basis_sources", []), "basis_sources"),
        "draft",
        1,
        _json_dump(data["ai_info"], "ai_info"),
        now,
        now,
    )


def _question_type_insert_values(
    question_type_id: str, now: str, data: dict[str, object]
) -> tuple[object, ...]:
    """按 :data:`app.repositories.question_types.QUESTION_TYPE_COLUMNS` 顺序组装 INSERT 参数。"""
    values: dict[str, object] = {
        "id": question_type_id,
        "name": data["name"],
        "subject": data["subject"],
        "applicable_forms": _json_dump(data.get("applicable_forms", []), "applicable_forms"),
        "knowledge_points": _json_dump(data.get("knowledge_points", []), "knowledge_points"),
        "thinking_methods": _json_dump(data.get("thinking_methods", []), "thinking_methods"),
        "question_signals": _json_dump(data.get("question_signals", []), "question_signals"),
        "similarity_points": _json_dump(data["similarity_points"], "similarity_points"),
        "solution_flow": _json_dump(data.get("solution_flow", []), "solution_flow"),
        "pitfalls_and_norms": _json_dump(data["pitfalls_and_norms"], "pitfalls_and_norms"),
        "difficulty_range": _json_dump(data["difficulty_range"], "difficulty_range"),
        "exam_frequency": data["exam_frequency"],
        "typical_question_ids": _json_dump(
            data.get("typical_question_ids", []), "typical_question_ids"
        ),
        "status": "draft",
        "version": 1,
        "sources": _json_dump(data.get("sources", []), "sources"),
        "ai_info": _json_dump(data["ai_info"], "ai_info"),
        "created_at": now,
        "updated_at": now,
    }
    return tuple(values[column] for column in QUESTION_TYPE_COLUMNS)


def create_rubric(
    conn: sqlite3.Connection, data: dict[str, object], actor_id: str
) -> dict[str, object]:
    """在单个写事务内新建评分细则草稿并回读完整行。

    ``data`` 为已校验的创建字段（``question_id``、``scoring_points``、``total_points``、
    ``basis_sources``、``ai_info``）。新行固定 ``status="draft"``、``version=1``，
    ``id="rb_"+uuid4().hex``；同一事务写审计 ``action="create_rubric"``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已通过请求模型校验的创建字段字典（JSON 列为 Python 对象）。
        actor_id: 当前登录用户 ID（写入审计 ``submitted_by``）。

    返回:
        新建评分细则的完整行字典（JSON 列已反序列化）。

    异常:
        :class:`app.errors.UnprocessableError`：422 ``VALIDATION_ERROR``（跨字段规则或
            ``question_id`` 引用不存在）。
        :class:`app.errors.ConflictError`：409 ``RUBRIC_ALREADY_EXISTS``（该题已有评分细则）
            或 ``RUBRIC_CONFLICT``（并发唯一约束兜底）。
    """
    validate_rubric_data(data)
    question_id = data.get("question_id")
    try:
        with transaction(conn):
            if question_id is not None:
                _check_question_exists(conn, str(question_id))
                existing = conn.execute(
                    "SELECT id FROM rubrics WHERE question_id = ? LIMIT 1", (question_id,)
                ).fetchone()
                if existing is not None:
                    raise ConflictError(
                        "RUBRIC_ALREADY_EXISTS",
                        _RUBRIC_EXISTS_MESSAGE,
                        {"field": "question_id"},
                    )
            now = now_utc_iso()
            rubric_id = new_rubric_id()
            conn.execute(_INSERT_RUBRIC_SQL, _rubric_insert_values(rubric_id, now, data))
            _insert_audit(
                conn,
                target_type="rubric",
                target_id=rubric_id,
                action="create_rubric",
                actor_id=actor_id,
                details={"version": 1, "question_id": question_id},
                target_version=1,
                now=now,
            )
            row = get_rubric(conn, rubric_id)
    except sqlite3.IntegrityError as exc:
        raise _translate_rubric_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的评分细则回读失败")
    return row


def update_rubric(
    conn: sqlite3.Connection, rubric_id: str, patch: dict[str, object], actor_id: str
) -> dict[str, object] | None:
    """在单个写事务内部分更新评分细则草稿并回读整行。

    只有 ``status in EDITABLE_STATUSES``（``draft``/``rejected``）允许编辑；其余状态抛
    409 ``CONTENT_NOT_EDITABLE``。事务内读取当前行、检查状态、合并 patch、校验合并后的
    业务规则、``version+1``、刷新 ``updated_at``、写审计 ``action="update_rubric"`` 并回读。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        rubric_id: 评分细则 ID。
        patch: 仅含要替换的列（键必须属于 :data:`RUBRIC_UPDATABLE_COLUMNS`；``question_id``
            的 None 表示解绑为通用评分细则）。
        actor_id: 当前登录用户 ID（写入审计 ``submitted_by``）。

    返回:
        更新后的完整行字典；评分细则不存在时返回 ``None``（不写审计）。

    异常:
        ``ValueError``：``patch`` 为空或含白名单之外的列。
        :class:`app.errors.ConflictError`：409 ``CONTENT_NOT_EDITABLE``、
            ``RUBRIC_ALREADY_EXISTS`` 或 ``RUBRIC_CONFLICT``。
        :class:`app.errors.UnprocessableError`：422 ``VALIDATION_ERROR``（跨字段规则或
            ``question_id`` 引用不存在）。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(RUBRIC_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    try:
        with transaction(conn):
            current = get_rubric(conn, rubric_id)
            if current is None:
                return None
            status = str(current["status"])
            if status not in EDITABLE_STATUSES:
                raise _not_editable("rubric", status)
            merged = {**current, **patch}
            validate_rubric_data(merged)
            new_question_id = merged.get("question_id")
            if "question_id" in patch and patch["question_id"] != current["question_id"]:
                if new_question_id is not None:
                    _check_question_exists(conn, str(new_question_id))
                    other = conn.execute(
                        "SELECT id FROM rubrics WHERE question_id = ? AND id <> ? LIMIT 1",
                        (new_question_id, rubric_id),
                    ).fetchone()
                    if other is not None:
                        raise ConflictError(
                            "RUBRIC_ALREADY_EXISTS",
                            _RUBRIC_EXISTS_MESSAGE,
                            {"field": "question_id"},
                        )
            old_version = int(current["version"])
            new_version = old_version + 1
            if new_question_id is not None:
                conflict = conn.execute(
                    "SELECT 1 FROM rubrics WHERE question_id = ? AND version = ? AND id <> ? "
                    "LIMIT 1",
                    (new_question_id, new_version, rubric_id),
                ).fetchone()
                if conflict is not None:
                    raise ConflictError("RUBRIC_CONFLICT", _RUBRIC_CONFLICT_MESSAGE)
            assignments: list[str] = []
            values: list[object] = []
            for column in RUBRIC_UPDATABLE_COLUMNS:
                if column not in patch:
                    continue
                value = patch[column]
                if column in _RUBRIC_JSON_COLUMNS:
                    value = _json_dump(value, column)
                assignments.append(f"{column} = ?")
                values.append(value)
            now = now_utc_iso()
            cursor = conn.execute(
                f"UPDATE rubrics SET {', '.join(assignments)}, version = ?, updated_at = ? "
                "WHERE id = ? AND status = ? AND version = ?",
                (*values, new_version, now, rubric_id, status, old_version),
            )
            if cursor.rowcount != 1:  # pragma: no cover - 写锁下已确认行存在且版本一致
                raise RuntimeError("评分细则更新失败")
            _insert_audit(
                conn,
                target_type="rubric",
                target_id=rubric_id,
                action="update_rubric",
                actor_id=actor_id,
                details={
                    "changed_fields": sorted(str(key) for key in patch),
                    "from_version": old_version,
                },
                target_version=new_version,
                now=now,
            )
            row = get_rubric(conn, rubric_id)
    except sqlite3.IntegrityError as exc:
        raise _translate_rubric_integrity_error(exc) from exc
    return row


def create_question_type(
    conn: sqlite3.Connection, data: dict[str, object], actor_id: str
) -> dict[str, object]:
    """在单个写事务内新建题型卡草稿并回读完整行。

    ``data`` 为已校验的创建字段；新行固定 ``status="draft"``、``version=1``，
    ``id="qt_"+uuid4().hex``；同一事务写审计 ``action="create_question_type"``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已通过请求模型校验的创建字段字典（JSON 列为 Python 对象）。
        actor_id: 当前登录用户 ID（写入审计 ``submitted_by``）。

    返回:
        新建题型卡的完整行字典（JSON 列已反序列化）。

    异常:
        :class:`app.errors.UnprocessableError`：422 ``VALIDATION_ERROR``（跨字段规则）。
    """
    validate_question_type_data(data)
    try:
        with transaction(conn):
            now = now_utc_iso()
            question_type_id = new_question_type_id()
            conn.execute(
                _INSERT_QUESTION_TYPE_SQL,
                _question_type_insert_values(question_type_id, now, data),
            )
            _insert_audit(
                conn,
                target_type="question_type",
                target_id=question_type_id,
                action="create_question_type",
                actor_id=actor_id,
                details={"version": 1},
                target_version=1,
                now=now,
            )
            row = get_question_type(conn, question_type_id)
    except sqlite3.IntegrityError as exc:
        raise _translate_question_type_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的题型卡回读失败")
    return row


def update_question_type(
    conn: sqlite3.Connection, question_type_id: str, patch: dict[str, object], actor_id: str
) -> dict[str, object] | None:
    """在单个写事务内部分更新题型卡草稿并回读整行。

    只有 ``status in EDITABLE_STATUSES``（``draft``/``rejected``）允许编辑；其余状态抛
    409 ``CONTENT_NOT_EDITABLE``。事务内读取当前行、检查状态、合并 patch、校验合并后的
    业务规则、``version+1``、刷新 ``updated_at``、写审计 ``action="update_question_type"``
    并回读。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        question_type_id: 题型卡 ID。
        patch: 仅含要替换的列（键必须属于 :data:`QUESTION_TYPE_UPDATABLE_COLUMNS`）。
        actor_id: 当前登录用户 ID（写入审计 ``submitted_by``）。

    返回:
        更新后的完整行字典；题型卡不存在时返回 ``None``（不写审计）。

    异常:
        ``ValueError``：``patch`` 为空或含白名单之外的列。
        :class:`app.errors.ConflictError`：409 ``CONTENT_NOT_EDITABLE``。
        :class:`app.errors.UnprocessableError`：422 ``VALIDATION_ERROR``（跨字段规则）。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(QUESTION_TYPE_UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    try:
        with transaction(conn):
            current = get_question_type(conn, question_type_id)
            if current is None:
                return None
            status = str(current["status"])
            if status not in EDITABLE_STATUSES:
                raise _not_editable("question_type", status)
            merged = {**current, **patch}
            validate_question_type_data(merged)
            old_version = int(current["version"])
            new_version = old_version + 1
            assignments: list[str] = []
            values: list[object] = []
            for column in QUESTION_TYPE_UPDATABLE_COLUMNS:
                if column not in patch:
                    continue
                value = patch[column]
                if column in _QUESTION_TYPE_JSON_COLUMNS:
                    value = _json_dump(value, column)
                assignments.append(f"{column} = ?")
                values.append(value)
            now = now_utc_iso()
            cursor = conn.execute(
                f"UPDATE question_types SET {', '.join(assignments)}, version = ?, "
                "updated_at = ? WHERE id = ? AND status = ? AND version = ?",
                (*values, new_version, now, question_type_id, status, old_version),
            )
            if cursor.rowcount != 1:  # pragma: no cover - 写锁下已确认行存在且版本一致
                raise RuntimeError("题型卡更新失败")
            _insert_audit(
                conn,
                target_type="question_type",
                target_id=question_type_id,
                action="update_question_type",
                actor_id=actor_id,
                details={
                    "changed_fields": sorted(str(key) for key in patch),
                    "from_version": old_version,
                },
                target_version=new_version,
                now=now,
            )
            row = get_question_type(conn, question_type_id)
    except sqlite3.IntegrityError as exc:
        raise _translate_question_type_integrity_error(exc) from exc
    return row


__all__ = [
    "EDITABLE_STATUSES",
    "QUESTION_TYPE_UPDATABLE_COLUMNS",
    "RUBRIC_UPDATABLE_COLUMNS",
    "create_question_type",
    "create_rubric",
    "new_audit_id",
    "new_question_type_id",
    "new_rubric_id",
    "update_question_type",
    "update_rubric",
    "validate_question_type_data",
    "validate_rubric_data",
]
