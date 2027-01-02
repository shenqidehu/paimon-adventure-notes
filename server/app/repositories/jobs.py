"""任务队列（jobs）仓储层：参数化 SQL、显式事务、幂等创建、状态流转与原子认领。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI，也不
依赖 worker；API 路由与 :mod:`app.worker` 共用这里的函数。``jobs`` 表沿用
``0002_business_core`` 的 15 列（无 ``available_at`` 列）：失败退避由 worker 在进程内
``await sleep(backoff)`` 实现，不持久化调度时间。

列清单 :data:`JOB_COLUMNS`（15 列，顺序与表一致）::

    id, type, status, attempts, payload_ref, result_ref, error, model,
    prompt_version, tokens, idempotency_key, created_at, started_at,
    finished_at, updated_at

状态机
------
- 创建：固定 ``status='queued'``、``attempts=0``、``tokens=0``、
  ``created_at=updated_at=now``；``started_at``/``finished_at``/``result_ref``/``error`` 为 NULL。
- 认领（worker 专用 :func:`claim_next_job`）：``queued`` → ``running``，``attempts+1``、
  ``started_at=now``、``updated_at=now``；在 ``BEGIN IMMEDIATE`` 写锁内完成 SELECT+UPDATE。
- 成功（worker 专用 :func:`mark_done`）：仅当 ``status='running'`` 时 → ``done``，
  写 ``result_ref``/``tokens``/``finished_at=now``/``updated_at=now``，并把 ``error`` 置为
  NULL（成功即清空此前失败尝试留下的错误信息）；任务若已被取消则不改。
- 失败（worker 专用 :func:`mark_failed_attempt`）：仅当 ``status='running'`` 时，若
  ``attempts < max_attempts`` → 回 ``queued``（记录 ``error``、``finished_at=NULL``、
  ``updated_at=now``、保留 ``attempts``/``started_at``）；否则 → ``failed``（记录 ``error``、
  ``finished_at=now``、``updated_at=now``）。任务若已被取消则不改，保持 ``cancelled``。
- 取消（:func:`cancel_job`）：``queued``/``running`` → ``cancelled``，``finished_at=now``、
  ``updated_at=now``；终态（``done``/``failed``/``cancelled``）抛 409 ``JOB_NOT_CANCELLABLE``。
- 重试（:func:`retry_job`）：仅 ``failed`` → ``queued``，重置 ``attempts=0``、``error``/
  ``started_at``/``finished_at`` 为 NULL、``updated_at=now``；其余状态抛 409
  ``JOB_NOT_RETRYABLE``。

幂等键
------
:func:`create_job` 在单个 ``BEGIN IMMEDIATE`` 事务内按 ``idempotency_key`` 是否非 NULL
查重：非 NULL（包括直调仓储时的空串）命中返回 ``(existing_row, False)`` 且不修改已有行
（不重置状态）；未命中才 INSERT 并回读返回 ``(row, True)``。无键（NULL）的任务各自新建。
并发同键由写锁串行化，``UNIQUE(idempotency_key)`` 作为数据库层兜底。API 层 ``JobCreate``
的 ``min_length=1`` 会拒绝空串（422），空串只可能来自仓储直调。

数据库约束兜底
--------------
写入时的 ``sqlite3.IntegrityError`` 由 :func:`_translate_integrity_error` 转译为稳定的
:class:`app.errors.AppError`：UNIQUE → 409 ``JOB_DUPLICATE``（:func:`create_job` 对非 NULL
幂等键会先重查并返回已有行）；CHECK/NOT NULL → 422 ``VALIDATION_ERROR``；其余 → 500
``INTERNAL_ERROR``（通用文案，不透传 SQL 细节）。

S1 骨架不保证 exactly-once 执行：handler 失败重试可能重复执行，只保证认领原子与状态机。
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Mapping

from app.db.transaction import transaction
from app.errors import AppError, ConflictError, UnprocessableError
from app.repositories.sources import now_utc_iso

#: ``jobs`` 表的全部列（15 列，顺序与 ``0002_business_core.up.sql`` 一致）。
JOB_COLUMNS: tuple[str, ...] = (
    "id",
    "type",
    "status",
    "attempts",
    "payload_ref",
    "result_ref",
    "error",
    "model",
    "prompt_version",
    "tokens",
    "idempotency_key",
    "created_at",
    "started_at",
    "finished_at",
    "updated_at",
)

#: 可取消的当前状态（→ ``cancelled``）。
CANCELLABLE_STATUSES: frozenset[str] = frozenset({"queued", "running"})
#: 可重试的当前状态（仅 ``failed`` → ``queued``）。
RETRYABLE_STATUSES: frozenset[str] = frozenset({"failed"})
#: 终态（不可取消、不可重试）。
TERMINAL_STATUSES: frozenset[str] = frozenset({"done", "failed", "cancelled"})

#: ``mark_failed_attempt`` 的默认最大尝试次数（与 :class:`app.worker.JobWorker` 默认一致）。
DEFAULT_MAX_ATTEMPTS: int = 3
#: SQLite INTEGER 最大值（``2**63 - 1``）：``jobs.tokens`` 的合法上限。
MAX_SQLITE_INTEGER: int = 2**63 - 1

_JOB_COLUMN_LIST: str = ", ".join(JOB_COLUMNS)
_SELECT_JOB_SQL: str = f"SELECT {_JOB_COLUMN_LIST} FROM jobs"
_INSERT_JOB_SQL: str = (
    "INSERT INTO jobs (id, type, status, attempts, payload_ref, result_ref, error, model, "
    "prompt_version, tokens, idempotency_key, created_at, started_at, finished_at, updated_at) "
    "VALUES (?, ?, 'queued', 0, ?, NULL, NULL, ?, ?, 0, ?, ?, NULL, NULL, ?)"
)
_SELECT_BY_IDEMPOTENCY_KEY_SQL: str = f"{_SELECT_JOB_SQL} WHERE idempotency_key = ?"
_SELECT_NEXT_QUEUED_SQL: str = (
    f"{_SELECT_JOB_SQL} WHERE status = 'queued' ORDER BY created_at ASC, id ASC LIMIT 1"
)

_NOT_FOUND_MESSAGE = "Job not found"
_NOT_CANCELLABLE_MESSAGE = "Job cannot be cancelled in its current status"
_NOT_RETRYABLE_MESSAGE = "Job cannot be retried in its current status"
_DUPLICATE_MESSAGE = "Job already exists"
_VALIDATION_ERROR_MESSAGE = "Validation error"
_INTERNAL_ERROR_MESSAGE = "Internal server error"


def new_job_id() -> str:
    """生成不可猜测的任务 ID：``job_`` 加 32 位小写十六进制（uuid4）。"""
    return f"job_{uuid.uuid4().hex}"


def _decode_row(row: sqlite3.Row) -> dict[str, object]:
    """把 ``jobs`` 行按 :data:`JOB_COLUMNS` 固定顺序转换为字典（值原样保留）。"""
    return {column: row[column] for column in JOB_COLUMNS}


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把写入时的 ``IntegrityError`` 转译为稳定错误码（兜底，不得 500 泄露 SQL 细节）。

    UNIQUE 失败 → 409 ``JOB_DUPLICATE``；CHECK/NOT NULL 失败 → 422 ``VALIDATION_ERROR``
    （模型层已前置校验，正常请求不会触发）；其余约束失败 → 500 ``INTERNAL_ERROR``
    （通用文案，不透传 SQL 细节）。
    """
    text = str(exc)
    if "UNIQUE constraint failed" in text:
        return ConflictError("JOB_DUPLICATE", _DUPLICATE_MESSAGE)
    if "CHECK constraint failed" in text or "NOT NULL constraint failed" in text:
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def create_job(
    conn: sqlite3.Connection, data: Mapping[str, object]
) -> tuple[dict[str, object], bool]:
    """创建任务（幂等键查重 + 新建 + 回读），返回 ``(row, created)``。

    在单个 ``BEGIN IMMEDIATE`` 事务内：``idempotency_key`` 非 NULL 时先按该键查已有行，存在
    则直接返回 ``(existing_row, False)``（不新建、不重置已有行状态、不刷新时间戳）；否则
    INSERT 一行（``status='queued'``、``attempts=0``、``tokens=0``、
    ``created_at=updated_at=now``，``started_at``/``finished_at``/``result_ref``/``error``
    为 NULL，``type``/``payload_ref``/``model``/``prompt_version``/``idempotency_key`` 取
    ``data``）并回读返回 ``(row, True)``。``idempotency_key`` 为 NULL 时每次都新建，多个
    NULL 键互不冲突；空串在仓储直调时与普通键一样按值幂等（第一次新建、第二次返回已有行；
    API 模型层 ``min_length=1`` 会拒绝空串 422，API 不可达）。

    并发同键请求由 ``BEGIN IMMEDIATE`` 写锁串行化：后到者在写锁内看到已有行并返回
    ``False``；``UNIQUE(idempotency_key)`` 作为兜底，若仍触发 UNIQUE 且该非 NULL 键能重查到
    已有行则返回 ``(existing_row, False)``，否则抛 409 ``JOB_DUPLICATE``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 创建字段映射；使用 ``type``（必填）、``payload_ref``、``idempotency_key``、
            ``model``、``prompt_version``（其余键忽略）。

    返回:
        ``(row, created)``：完整行字典；``created`` 为 True 表示本次新建，False 表示
        命中已有幂等键并返回已有行。

    异常:
        :class:`app.errors.ConflictError`：UNIQUE 兜底且无法重查到已有行（409
            ``JOB_DUPLICATE``）。
        :class:`app.errors.UnprocessableError`：CHECK/NOT NULL 约束失败（422
            ``VALIDATION_ERROR``）。
        :class:`app.errors.AppError`：其他约束失败（500 ``INTERNAL_ERROR``）。
    """
    job_id = new_job_id()
    now = now_utc_iso()
    idempotency_key = data.get("idempotency_key")
    values = (
        job_id,
        data.get("type"),
        data.get("payload_ref"),
        data.get("model"),
        data.get("prompt_version"),
        idempotency_key,
        now,
        now,
    )
    try:
        with transaction(conn):
            if idempotency_key is not None:
                existing = conn.execute(
                    _SELECT_BY_IDEMPOTENCY_KEY_SQL, (idempotency_key,)
                ).fetchone()
                if existing is not None:
                    return _decode_row(existing), False
            conn.execute(_INSERT_JOB_SQL, values)
            row = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        if idempotency_key is not None and "UNIQUE constraint failed" in str(exc):
            existing = conn.execute(_SELECT_BY_IDEMPOTENCY_KEY_SQL, (idempotency_key,)).fetchone()
            if existing is not None:
                return _decode_row(existing), False
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的任务回读失败")
    return _decode_row(row), True


def get_job(conn: sqlite3.Connection, job_id: str) -> dict[str, object] | None:
    """按 ID 读取任务完整行；不存在时返回 ``None``（``job_id`` 参数化绑定）。"""
    row = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def list_jobs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    type: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按可选过滤条件列出任务（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。

    ``status``/``type`` 均为可选精确过滤（``None`` 表示不过滤；列名是固定白名单，值一律
    通过 ``?`` 绑定）；多个条件同时给出时取交集。``cursor`` 为上一页最后一项的 ``id``
    （空串视为未提供），下一页取 ``id > cursor``。``LIMIT limit + 1`` 判断是否还有下一页：
    只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``，末页为 ``None``。

    异常:
        ``ValueError``：``limit`` 小于 1。
    """
    if limit < 1:
        raise ValueError("limit 必须 >= 1")
    filters: list[str] = []
    params: list[object] = []
    if status is not None:
        filters.append("status = ?")
        params.append(status)
    if type is not None:
        filters.append("type = ?")
        params.append(type)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(f"SELECT COUNT(*) AS n FROM jobs{count_where}", params).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_JOB_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def cancel_job(conn: sqlite3.Connection, job_id: str) -> dict[str, object] | None:
    """取消任务：``queued``/``running`` → ``cancelled`` 并回读；不存在返回 ``None``。

    在单个 ``BEGIN IMMEDIATE`` 事务内读取最新行：不存在返回 ``None``；``queued`` 或
    ``running`` 时 ``UPDATE jobs SET status='cancelled', finished_at=now, updated_at=now``
    （``attempts``/``started_at``/``result_ref``/``tokens``/``error`` 保持原值）并回读返回；
    终态（``done``/``failed``/``cancelled``）抛 409 ``JOB_NOT_CANCELLABLE``（``details={}``），
    数据不变。

    异常:
        :class:`app.errors.ConflictError`：任务已处于终态（409 ``JOB_NOT_CANCELLABLE``）。
    """
    with transaction(conn):
        row = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        if str(row["status"]) not in CANCELLABLE_STATUSES:
            raise ConflictError("JOB_NOT_CANCELLABLE", _NOT_CANCELLABLE_MESSAGE)
        now = now_utc_iso()
        conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ?, updated_at = ? WHERE id = ?",
            (now, now, job_id),
        )
        updated = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    if updated is None:  # pragma: no cover - 写锁下刚更新的行必定可读
        raise RuntimeError("取消任务后回读失败")
    return _decode_row(updated)


def retry_job(conn: sqlite3.Connection, job_id: str) -> dict[str, object] | None:
    """重试失败任务：仅 ``failed`` → ``queued`` 并重置尝试字段；不存在返回 ``None``。

    在单个 ``BEGIN IMMEDIATE`` 事务内读取最新行：不存在返回 ``None``；仅当
    ``status == 'failed'`` 时 ``UPDATE jobs SET status='queued', attempts=0, error=NULL,
    started_at=NULL, finished_at=NULL, updated_at=now`` 并回读返回（``result_ref``/``tokens``/
    ``payload_ref``/``model``/``prompt_version``/``idempotency_key`` 保持原值）；``queued``/
    ``running``/``done``/``cancelled`` 抛 409 ``JOB_NOT_RETRYABLE``（``details={}``），数据不变。

    异常:
        :class:`app.errors.ConflictError`：任务当前状态不可重试（409 ``JOB_NOT_RETRYABLE``）。
    """
    with transaction(conn):
        row = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        if str(row["status"]) not in RETRYABLE_STATUSES:
            raise ConflictError("JOB_NOT_RETRYABLE", _NOT_RETRYABLE_MESSAGE)
        now = now_utc_iso()
        conn.execute(
            "UPDATE jobs SET status = 'queued', attempts = 0, error = NULL, started_at = NULL, "
            "finished_at = NULL, updated_at = ? WHERE id = ?",
            (now, job_id),
        )
        updated = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    if updated is None:  # pragma: no cover - 写锁下刚更新的行必定可读
        raise RuntimeError("重试任务后回读失败")
    return _decode_row(updated)


def claim_next_job(conn: sqlite3.Connection, now: str) -> dict[str, object] | None:
    """worker 专用：原子认领下一个 ``queued`` 任务并置为 ``running``，无任务返回 ``None``。

    单个 ``BEGIN IMMEDIATE`` 事务内：``SELECT ... WHERE status='queued' ORDER BY created_at
    ASC, id ASC LIMIT 1``；无行返回 ``None``；有行则 ``UPDATE jobs SET status='running',
    attempts=attempts+1, started_at=?, updated_at=? WHERE id=? AND status='queued'`` 并回读
    返回。写锁使并发 worker 的“选行 + 改状态”串行化，同一任务只会被一个 worker 认领；
    认领后的 ``attempts`` 即本次尝试序号（从 1 开始）。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        now: 本次认领时间（UTC ISO 8601 毫秒字符串），写入 ``started_at`` 与 ``updated_at``。

    异常:
        ``RuntimeError``：写锁下 UPDATE 未命中（防御性检查，触发事务回滚）。
    """
    with transaction(conn):
        row = conn.execute(_SELECT_NEXT_QUEUED_SQL).fetchone()
        if row is None:
            return None
        job_id = str(row["id"])
        updated_rows = conn.execute(
            "UPDATE jobs SET status = 'running', attempts = attempts + 1, started_at = ?, "
            "updated_at = ? WHERE id = ? AND status = 'queued'",
            (now, now, job_id),
        ).rowcount
        if updated_rows != 1:  # pragma: no cover - 写锁下刚读到的 queued 行必定可更新
            raise RuntimeError("认领任务时状态更新失败")
        claimed = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    if claimed is None:  # pragma: no cover - 同一事务内刚更新的行必定可读
        raise RuntimeError("认领任务后回读失败")
    return _decode_row(claimed)


def mark_done(
    conn: sqlite3.Connection,
    job_id: str,
    result_ref: str | None,
    tokens: int,
    now: str,
) -> dict[str, object] | None:
    """worker 专用：把仍为 ``running`` 的任务标记为 ``done`` 并回读（不存在返回 ``None``）。

    仅当 ``status='running'`` 时生效：``status='done'``、``result_ref``、``tokens``、
    ``error=NULL``、``finished_at=now``、``updated_at=now``。成功即清空此前失败尝试留下的
    错误信息（失败历史由 ``attempts`` 计数体现；与手动 ``retry`` 清空 ``error`` 后成功的
    语义一致）。任务若已被取消（或已处于其他非 ``running`` 状态），UPDATE 不命中、任何
    字段都不改（包括 ``error``），回读返回当前行（例如保持 ``cancelled``、``error`` 保持
    取消前的值、``result_ref`` 仍为 NULL、``tokens`` 保持原值）。

    ``tokens`` 必须为 ``0..2**63 - 1``（SQLite INTEGER 范围）的整数：bool、非整数、负值或
    超过 :data:`MAX_SQLITE_INTEGER` 的值由前置校验拒绝（422 ``VALIDATION_ERROR``，不写库、
    不触发 SQLite 绑定溢出）。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        job_id: 任务 ID。
        result_ref: 执行结果引用（可为 None）。
        tokens: 本次消耗的 token 数（0..2**63 - 1 的整数；非法值 422 ``VALIDATION_ERROR``）。
        now: 完成时间（UTC ISO 8601 毫秒字符串）。

    返回:
        更新后回读的完整行字典；任务不存在时返回 ``None``。

    异常:
        :class:`app.errors.UnprocessableError`：``tokens`` 超出范围/类型非法（前置校验）或
            数据库 CHECK/NOT NULL 约束失败，422 ``VALIDATION_ERROR``。
    """
    if (
        isinstance(tokens, bool)
        or not isinstance(tokens, int)
        or tokens < 0
        or tokens > MAX_SQLITE_INTEGER
    ):
        raise UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE jobs SET status = 'done', result_ref = ?, tokens = ?, error = NULL, "
                "finished_at = ?, updated_at = ? WHERE id = ? AND status = 'running'",
                (result_ref, tokens, now, now, job_id),
            )
            row = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    return _decode_row(row) if row is not None else None


def mark_failed_attempt(
    conn: sqlite3.Connection,
    job_id: str,
    error: str,
    now: str,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> dict[str, object] | None:
    """worker 专用：记录一次失败尝试并按 ``max_attempts`` 决定回 ``queued`` 还是 ``failed``。

    在单个 ``BEGIN IMMEDIATE`` 事务内读取最新行：不存在返回 ``None``；仅当
    ``status == 'running'`` 时更新，否则原样返回当前行（例如已被取消则保持 ``cancelled``，
    不写 ``error``、不改时间戳）：

    - ``attempts < max_attempts``：``status='queued'``、``error=error``、``finished_at=NULL``、
      ``updated_at=now``（保留 ``attempts`` 与 ``started_at``）；
    - ``attempts >= max_attempts``：``status='failed'``、``error=error``、``finished_at=now``、
      ``updated_at=now``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        job_id: 任务 ID。
        error: 写入 ``jobs.error`` 的错误摘要（worker 负责截断为 500 字符以内）。
        now: 本次失败处理时间（UTC ISO 8601 毫秒字符串）。
        max_attempts: 最大尝试次数（>= 1，默认 3，与 worker 默认一致）。

    返回:
        更新后回读的完整行字典；任务不存在时返回 ``None``。

    异常:
        ``ValueError``：``max_attempts`` 不是 >= 1 的整数。
    """
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise ValueError("max_attempts must be an integer >= 1")
    with transaction(conn):
        row = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        if str(row["status"]) != "running":
            return _decode_row(row)
        attempts = int(row["attempts"])
        if attempts < max_attempts:
            new_status = "queued"
            finished_at: str | None = None
        else:
            new_status = "failed"
            finished_at = now
        conn.execute(
            "UPDATE jobs SET status = ?, error = ?, finished_at = ?, updated_at = ? "
            "WHERE id = ? AND status = 'running'",
            (new_status, error, finished_at, now, job_id),
        )
        updated = conn.execute(f"{_SELECT_JOB_SQL} WHERE id = ?", (job_id,)).fetchone()
    return _decode_row(updated) if updated is not None else None


def is_cancelled(conn: sqlite3.Connection, job_id: str) -> bool:
    """判断任务当前是否处于 ``cancelled`` 状态（任务不存在时返回 ``False``）。"""
    row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return row is not None and str(row["status"]) == "cancelled"


__all__ = [
    "CANCELLABLE_STATUSES",
    "DEFAULT_MAX_ATTEMPTS",
    "JOB_COLUMNS",
    "MAX_SQLITE_INTEGER",
    "RETRYABLE_STATUSES",
    "TERMINAL_STATUSES",
    "cancel_job",
    "claim_next_job",
    "create_job",
    "get_job",
    "is_cancelled",
    "list_jobs",
    "mark_done",
    "mark_failed_attempt",
    "new_job_id",
    "now_utc_iso",
    "retry_job",
]
