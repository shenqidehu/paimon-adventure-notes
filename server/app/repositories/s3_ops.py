"""S3 运维仓储：``print_jobs`` 表的幂等创建、列表、渲染结果写回与取消。

幂等键按 ``(created_by, idempotency_key)`` 唯一（NULL 键不参与）；同一用户重复提交
相同键返回已有任务且不重置状态。列表只查询摘要列（不含 payload/result 大字段）。
所有 SQL 参数化，写操作在 ``BEGIN IMMEDIATE`` 事务内完成。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping
from typing import Any

from app.db.transaction import transaction
from app.errors import AppError, ConflictError, UnprocessableError
from app.repositories.sources import now_utc_iso

#: ``print_jobs`` 表全部列（13 列，与 0008 迁移一致，payload/result 为解码后的字段）。
PRINT_JOB_COLUMNS: tuple[str, ...] = (
    "id",
    "template_id",
    "target",
    "status",
    "payload_json",
    "result_json",
    "error",
    "idempotency_key",
    "created_by",
    "created_at",
    "started_at",
    "finished_at",
    "updated_at",
)
#: 列表摘要列（不含 payload_json/result_json，避免读取大字段）。
PRINT_JOB_SUMMARY_COLUMNS: tuple[str, ...] = (
    "id",
    "template_id",
    "target",
    "status",
    "error",
    "idempotency_key",
    "created_by",
    "created_at",
    "started_at",
    "finished_at",
    "updated_at",
)

_SELECT_SQL = f"SELECT {', '.join(PRINT_JOB_COLUMNS)} FROM print_jobs"
_SELECT_SUMMARY_SQL = f"SELECT {', '.join(PRINT_JOB_SUMMARY_COLUMNS)} FROM print_jobs"
_RENDERABLE_STATUSES: frozenset[str] = frozenset({"queued", "failed"})

_NOT_FOUND_MESSAGE = "Print job not found"
_NOT_CANCELLABLE_MESSAGE = "Print job cannot be cancelled in its current status"
_NOT_RENDERABLE_MESSAGE = "Print job cannot be rendered in its current status"
_DUPLICATE_MESSAGE = "Print job already exists"
_VALIDATION_ERROR_MESSAGE = "Validation error"
_INTERNAL_ERROR_MESSAGE = "Internal server error"


def new_print_job_id() -> str:
    """生成不可猜测的打印任务 ID：``pjob_`` 加 32 位小写十六进制（uuid4）。"""
    return f"pjob_{uuid.uuid4().hex}"


def _decode_payload(raw: object) -> dict[str, Any]:
    if raw is None or raw == "":
        return {}
    if not isinstance(raw, str):
        raise ValueError("print job payload is corrupted")
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("print job payload is corrupted") from exc
    if not isinstance(parsed, dict):
        raise ValueError("print job payload is corrupted")
    return parsed


def _decode_row(row: sqlite3.Row) -> dict[str, Any]:
    """把完整 ``print_jobs`` 行解码为 API 字典（payload/result 转对象）。"""
    item: dict[str, Any] = {column: row[column] for column in PRINT_JOB_COLUMNS}
    item["payload"] = _decode_payload(item.pop("payload_json"))
    result_raw = item.pop("result_json")
    if result_raw is None:
        item["result"] = None
    else:
        try:
            parsed = json.loads(result_raw) if isinstance(result_raw, str) else None
        except (TypeError, ValueError):
            parsed = None
        item["result"] = parsed if isinstance(parsed, dict) else None
    return item


def _decode_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {column: row[column] for column in PRINT_JOB_SUMMARY_COLUMNS}


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把写入时的 ``IntegrityError`` 转译为稳定错误码（兜底，不泄露 SQL 细节）。"""
    text = str(exc)
    if "UNIQUE constraint failed" in text:
        return ConflictError("PRINT_JOB_DUPLICATE", _DUPLICATE_MESSAGE)
    if "CHECK constraint failed" in text or "NOT NULL constraint failed" in text:
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def _can_access(job: Mapping[str, Any], user_id: str, is_admin: bool) -> bool:
    return bool(is_admin) or str(job.get("created_by")) == user_id


def create_print_job(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    template_id: str,
    target: str,
    payload: Mapping[str, Any],
    idempotency_key: str | None,
) -> tuple[dict[str, Any], bool]:
    """创建打印任务（按创建者 + 幂等键查重），返回 ``(row, created)``。

    幂等命中时返回已有任务原样（不重置状态/时间戳）且 ``created=False``；不带键或
    ``idempotency_key=None`` 时每次新建。新任务固定 ``status="queued"``、attempts 等
    不适用（无该列）、``created_at == updated_at``。并发同键由写锁 + 部分唯一索引保证。
    """
    job_id = new_print_job_id()
    now = now_utc_iso()
    try:
        payload_json = json.dumps(
            dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise UnprocessableError("PRINT_PAYLOAD_INVALID", "Print payload is invalid") from exc
    select_by_key = f"{_SELECT_SQL} WHERE created_by = ? AND idempotency_key = ?"
    try:
        with transaction(conn):
            if idempotency_key is not None:
                existing = conn.execute(select_by_key, (user_id, idempotency_key)).fetchone()
                if existing is not None:
                    return _decode_row(existing), False
            conn.execute(
                "INSERT INTO print_jobs (id, template_id, target, status, payload_json, "
                "created_by, idempotency_key, created_at, updated_at) "
                "VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?)",
                (job_id, template_id, target, payload_json, user_id, idempotency_key, now, now),
            )
            row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        if idempotency_key is not None and "UNIQUE constraint failed" in str(exc):
            existing = conn.execute(select_by_key, (user_id, idempotency_key)).fetchone()
            if existing is not None:
                return _decode_row(existing), False
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的打印任务回读失败")
    return _decode_row(row), True


def get_print_job(conn: sqlite3.Connection, job_id: str) -> dict[str, Any] | None:
    """按 ID 读取完整任务（含 payload/result）；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def get_print_job_for_user(
    conn: sqlite3.Connection, job_id: str, *, user_id: str, is_admin: bool
) -> dict[str, Any] | None:
    """按 ID 读取任务并做归属检查；不存在或不可见统一返回 ``None``。"""
    row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    job = _decode_row(row)
    if not _can_access(job, user_id, is_admin):
        return None
    return job


def list_print_jobs(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    is_admin: bool,
    status: str | None = None,
    template_id: str | None = None,
    target: str | None = None,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, int]:
    """列出打印任务摘要（``id`` 升序、游标分页）；member 仅见自己创建的任务。"""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    filters: list[str] = []
    params: list[object] = []
    if not is_admin:
        filters.append("created_by = ?")
        params.append(user_id)
    if status is not None:
        filters.append("status = ?")
        params.append(status)
    if template_id is not None:
        filters.append("template_id = ?")
        params.append(template_id)
    if target is not None:
        filters.append("target = ?")
        params.append(target)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM print_jobs{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    params.append(limit + 1)
    rows = conn.execute(
        f"{_SELECT_SUMMARY_SQL}{where_clause} ORDER BY id ASC LIMIT ?", params
    ).fetchall()
    items = [_decode_summary(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


def cancel_print_job(
    conn: sqlite3.Connection, job_id: str, *, user_id: str, is_admin: bool
) -> dict[str, Any] | None:
    """取消任务：仅 ``queued`` → ``cancelled``；已取消幂等返回；其余状态 409。

    不存在或不可见（非创建者且非 admin）返回 ``None``。已完成/失败的任务不可取消
    （``PRINT_JOB_NOT_CANCELLABLE``）。
    """
    with transaction(conn):
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        current = _decode_row(row)
        if not _can_access(current, user_id, is_admin):
            return None
        status = str(current["status"])
        if status == "cancelled":
            return current
        if status != "queued":
            raise ConflictError("PRINT_JOB_NOT_CANCELLABLE", _NOT_CANCELLABLE_MESSAGE)
        now = now_utc_iso()
        conn.execute(
            "UPDATE print_jobs SET status = 'cancelled', finished_at = ?, updated_at = ? "
            "WHERE id = ? AND status = 'queued'",
            (now, now, job_id),
        )
        updated = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
    return _decode_row(updated) if updated is not None else None


def finish_print_job(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    user_id: str,
    is_admin: bool,
    result: Mapping[str, Any] | None = None,
    error: str | None = None,
) -> dict[str, Any] | None:
    """写回渲染结果：``queued``/``failed`` → ``done``（或 ``failed``）。

    ``result`` 非空表示成功（``error`` 置 NULL、写 ``result_json``、刷新
    ``started_at``/``finished_at``/``updated_at``）；``result`` 为空表示失败（写安全
    短码到 ``error``）。仅对仍处于 ``queued``/``failed`` 的任务生效；并发下若任务已
    被取消或已完成，原样返回当前行（不改字段）。不存在或不可见返回 ``None``。
    """
    result_json: str | None = None
    if result is not None:
        try:
            result_json = json.dumps(
                dict(result), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
        except (TypeError, ValueError) as exc:
            raise UnprocessableError(
                "PRINT_RENDER_FAILED", "Print job result is not serializable"
            ) from exc
    safe_error = (error or "render_error")[:64]
    with transaction(conn):
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        current = _decode_row(row)
        if not _can_access(current, user_id, is_admin):
            return None
        if str(current["status"]) not in _RENDERABLE_STATUSES:
            return current
        now = now_utc_iso()
        if result_json is not None:
            conn.execute(
                "UPDATE print_jobs SET status = 'done', result_json = ?, error = NULL, "
                "started_at = COALESCE(started_at, ?), finished_at = ?, updated_at = ? "
                "WHERE id = ? AND status IN ('queued', 'failed')",
                (result_json, now, now, now, job_id),
            )
        else:
            conn.execute(
                "UPDATE print_jobs SET status = 'failed', result_json = NULL, error = ?, "
                "started_at = COALESCE(started_at, ?), finished_at = ?, updated_at = ? "
                "WHERE id = ? AND status IN ('queued', 'failed')",
                (safe_error, now, now, now, job_id),
            )
        updated = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (job_id,)).fetchone()
    return _decode_row(updated) if updated is not None else None


__all__ = [
    "PRINT_JOB_COLUMNS",
    "PRINT_JOB_SUMMARY_COLUMNS",
    "cancel_print_job",
    "create_print_job",
    "finish_print_job",
    "get_print_job",
    "get_print_job_for_user",
    "list_print_jobs",
    "new_print_job_id",
]
