"""任务队列 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、请求体/查询参数模型校验与响应模型转换；幂等键查重、状态流转、
事务与 ``IntegrityError`` 兜底转译都在 :mod:`app.repositories.jobs` 中完成。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST /jobs                    201 / 200  创建任务（幂等键已存在时 200 返回已有任务）
    GET  /jobs                    200        任务列表（过滤 status/type + id 升序游标分页）
    GET  /jobs/{job_id}           200 / 404
    POST /jobs/{job_id}/cancel    200 / 404 / 409
    POST /jobs/{job_id}/retry     200 / 404 / 409

状态语义：``cancel`` 允许 ``queued``/``running`` → ``cancelled``（终态 409
``JOB_NOT_CANCELLABLE``）；``retry`` 仅允许 ``failed`` → ``queued``（重置 ``attempts=0``
与 ``error``/``started_at``/``finished_at``；其他状态 409 ``JOB_NOT_RETRYABLE``）。不存在
统一 404 ``JOB_NOT_FOUND``。错误 ``message`` 均为稳定英文短句，``details`` 为 ``{}``，
不回显请求 ID、SQL 或内部细节。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.deps import get_db
from app.errors import NotFoundError
from app.repositories import jobs as repo
from app.schemas.jobs import JobCreate, JobListOut, JobOut, JobStatus

router = APIRouter(tags=["jobs"])

_JOB_NOT_FOUND_MESSAGE = "Job not found"


def _job_not_found() -> NotFoundError:
    """构造统一的任务 404 异常（``details={}``，不回显请求 ID 或内部细节）。"""
    return NotFoundError("JOB_NOT_FOUND", _JOB_NOT_FOUND_MESSAGE)


@router.post(
    "/jobs",
    status_code=201,
    response_model=JobOut,
    summary="创建任务（支持幂等键）",
)
def create_job(
    body: JobCreate,
    response: Response,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> JobOut:
    """创建任务：新建返回 201 ``JobOut``；``idempotency_key`` 已存在返回 200 已有任务。

    新任务固定 ``status="queued"``、``attempts=0``、``tokens=0``、``created_at==updated_at``
    （UTC 毫秒），其余服务端字段为 null。同一 ``idempotency_key`` 再次 POST 不新建、不重置
    已有任务状态，直接返回已有 ``JobOut`` 并置状态码 200；不带 ``idempotency_key``（或为
    null）时每次新建 201。请求体含未知字段、超长或缺失 ``type`` 等由模型层返回 422
    ``VALIDATION_ERROR``。
    """
    payload: dict[str, object] = body.model_dump(mode="json")
    row, created = repo.create_job(db, payload)
    response.status_code = 201 if created else 200
    return JobOut.model_validate(row)


@router.get("/jobs", response_model=JobListOut, summary="列出任务")
def list_jobs(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    status: Annotated[JobStatus | None, Query(description="按状态过滤（5 项枚举）")] = None,
    type: Annotated[str | None, Query(description="按任务类型精确过滤（自由字符串）")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> JobListOut:
    """按可选过滤条件列出任务：``id`` 升序、游标分页（``limit`` 默认 50，范围 1..200）。

    ``status`` 为 5 项枚举（非法值 422 ``VALIDATION_ERROR``）；``type`` 为自由字符串精确
    过滤；多个过滤条件同时给出时取交集。``cursor`` 为上一页返回的 ``next_cursor``
    （上一页最后一项的 ``id``），下一页取 ``id > cursor``；末页 ``next_cursor`` 为 null。
    """
    rows, next_cursor, total = repo.list_jobs(
        db,
        status=status.value if status is not None else None,
        type=type,
        limit=limit,
        cursor=cursor,
    )
    return JobListOut(
        items=[JobOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/jobs/{job_id}", response_model=JobOut, summary="获取任务")
def get_job(
    job_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> JobOut:
    """按 ID 获取任务；不存在返回 404 ``JOB_NOT_FOUND``（``details={}``）。"""
    row = repo.get_job(db, job_id)
    if row is None:
        raise _job_not_found()
    return JobOut.model_validate(row)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut, summary="取消任务")
def cancel_job(
    job_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> JobOut:
    """取消任务（200）：``queued``/``running`` → ``cancelled``，``finished_at``/``updated_at``
    刷新为当前 UTC 毫秒，``attempts``/``started_at`` 等保持原值。

    不存在返回 404 ``JOB_NOT_FOUND``；已处于终态（``done``/``failed``/``cancelled``）返回
    409 ``JOB_NOT_CANCELLABLE``（``details={}``），数据不变。
    """
    row = repo.cancel_job(db, job_id)
    if row is None:
        raise _job_not_found()
    return JobOut.model_validate(row)


@router.post("/jobs/{job_id}/retry", response_model=JobOut, summary="重试失败任务")
def retry_job(
    job_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> JobOut:
    """重试任务（200）：仅 ``failed`` → ``queued``，重置 ``attempts=0``、``error``/
    ``started_at``/``finished_at`` 为 null，``updated_at`` 刷新为当前 UTC 毫秒。

    不存在返回 404 ``JOB_NOT_FOUND``；``queued``/``running``/``done``/``cancelled`` 返回
    409 ``JOB_NOT_RETRYABLE``（``details={}``），数据不变。重试后任务可被 worker 再次认领
    （``attempts`` 从 1 重新计数）。
    """
    row = repo.retry_job(db, job_id)
    if row is None:
        raise _job_not_found()
    return JobOut.model_validate(row)


__all__ = ["router"]
