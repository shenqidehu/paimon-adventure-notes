"""把关台审核 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、请求体/查询参数模型校验与响应模型转换；身份解析、权限/自审校验、
状态机、事务、审计写入与 ``IntegrityError`` 兜底转译都在 :mod:`app.repositories.reviews`
中完成。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST /reviews/{target_type}/{target_id}/submit    200  提交审核
    POST /reviews/{target_type}/{target_id}/decide    200  审核决定（仅 admin、禁自审）
    POST /reviews/{target_type}/{target_id}/archive   200  下架（仅 admin）
    POST /reviews/{target_type}/{target_id}/withdraw  200  撤回（提交者本人或 admin）
    GET  /reviews/audit-logs                          200  审计记录列表（过滤 + 游标分页）
    GET  /reviews/audit-logs/{log_id}                 200 / 404
    GET  /reviews/pending                             200  待审列表（可选类型/摘要，见下）

状态机：``submit`` 为 ``draft|rejected|archived`` → ``pending_review``；``decide`` 为
``pending_review`` → ``approved|approved_with_changes|rejected``；``archive`` 为
``approved|approved_with_changes`` → ``archived``；``withdraw`` 为 ``pending_review`` →
``draft``。其余 409 ``INVALID_STATUS_TRANSITION``。

所有写路由要求已认证用户：``Authorization: Bearer <token>`` 由
:func:`app.deps.get_current_user` 解析并校验会话，缺失/无效凭证 → 401
``UNAUTHENTICATED``；流转的 ``actor_id`` 取当前登录用户的 ``users.id``。读路由不要求
身份（不读取 ``Authorization``，带无效凭证也不报错）。错误 ``message`` 均为稳定英文短句，
不回显 actor id、token、SQL 或内部细节。静态路径（``/audit-logs``、``/audit-logs/{log_id}``、
``/pending``）先于带路径参数的写路由注册，避免被 ``/{target_type}/...`` 模式误匹配。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.deps import get_current_user, get_db
from app.errors import NotFoundError
from app.repositories import reviews as repo
from app.schemas.reviews import (
    AuditDecision,
    AuditLogListOut,
    AuditLogOut,
    AuditTargetType,
    PendingItemOut,
    PendingListOut,
    ReviewActionOut,
    ReviewDecideRequest,
)

router = APIRouter(tags=["reviews"])

_AUDIT_LOG_NOT_FOUND_MESSAGE = "Audit log not found"


@router.get("/reviews/audit-logs", response_model=AuditLogListOut, summary="查询审计记录")
def list_audit_logs(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    target_type: Annotated[
        AuditTargetType | None, Query(description="按对象类型过滤（14 项枚举）")
    ] = None,
    target_id: Annotated[str | None, Query(description="按对象 ID 精确过滤")] = None,
    action: Annotated[str | None, Query(description="按动作精确过滤（自由字符串）")] = None,
    decision: Annotated[AuditDecision | None, Query(description="按结论过滤（8 项枚举）")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> AuditLogListOut:
    """按过滤条件列出审计记录：``id`` 升序、游标分页（``limit`` 默认 50，范围 1..200）。

    ``target_type``（14 项）、``decision``（8 项）与越界 ``limit`` 非法时由请求校验返回
    422 ``VALIDATION_ERROR``；``action`` 为自由字符串精确过滤；多个过滤条件同时给出时取
    交集。``cursor`` 为上一页返回的 ``next_cursor``（上一页最后一条的 ``id``）。
    """
    rows, next_cursor, total = repo.list_audit_logs(
        db,
        target_type=target_type.value if target_type is not None else None,
        target_id=target_id,
        action=action,
        decision=decision.value if decision is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return AuditLogListOut(
        items=[AuditLogOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/reviews/audit-logs/{log_id}", response_model=AuditLogOut, summary="获取单条审计记录")
def get_audit_log(
    log_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> AuditLogOut:
    """按 ID 获取单条审计记录；不存在返回 404 ``AUDIT_LOG_NOT_FOUND``（``details={}``）。"""
    row = repo.get_audit_log(db, log_id)
    if row is None:
        raise NotFoundError("AUDIT_LOG_NOT_FOUND", _AUDIT_LOG_NOT_FOUND_MESSAGE)
    return AuditLogOut.model_validate(row)


@router.get(
    "/reviews/pending",
    response_model=PendingListOut,
    response_model_exclude_unset=True,
    summary="待审列表",
)
def list_pending(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    target_type: Annotated[
        str | None,
        Query(description="按对象类型过滤（可选 6 类可审核对象，见路由说明）"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
    include_meta: Annotated[
        bool,
        Query(description="是否附加 title/summary 摘要字段（默认 false，保持旧响应结构）"),
    ] = False,
) -> PendingListOut:
    """列出待审（``pending_review``）目标；读路由不要求身份（不读取 ``Authorization``）。

    - 给定 ``target_type``：只查该表，按 ``target_id`` 升序；``cursor``/``next_cursor``
      为上一页最后一项的 ``target_id``。非法 ``target_type`` → 422
      ``INVALID_REVIEW_TARGET_TYPE``（``details={"field": "target_type"}``）。
    - 未给定 ``target_type``：合并 6 张可审核表，按 ``(target_type, target_id)`` 字典序
      升序；``cursor``/``next_cursor`` 为不透明字符串（base64url(JSON)），非法游标 → 422
      ``VALIDATION_ERROR``。
    - 越界 ``limit`` → 422 ``VALIDATION_ERROR``。

    - S3 摘要：``include_meta=true`` 时每一项额外返回 ``title``/``summary``（可为 null，
      从对应实体只读提取并截断，供批阅台待审列表显示）；默认 ``false`` 时响应项仍只有
      5 个既有字段（``response_model_exclude_unset`` 不输出未设置的摘要字段），保持向后
      兼容。摘要字段不影响排序、游标分页、``version`` 或任何数据库内容。
    """
    rows, next_cursor, total = repo.list_pending(
        db, target_type, limit=limit, cursor=cursor, include_meta=include_meta
    )
    return PendingListOut(
        items=[PendingItemOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


def _run_transition(
    db: sqlite3.Connection,
    target_type: str,
    target_id: str,
    actor_id: str,
    action: repo.ReviewAction,
    *,
    decision: str | None = None,
    comment: str | None = None,
) -> ReviewActionOut:
    """调用仓储执行单事务流转并把结果字典转换为 :class:`ReviewActionOut`。"""
    payload = repo.apply_transition(
        db,
        target_type,
        target_id,
        actor_id=actor_id,
        action=action,
        decision=decision,
        comment=comment,
    )
    return ReviewActionOut.model_validate(payload)


@router.post(
    "/reviews/{target_type}/{target_id}/submit",
    response_model=ReviewActionOut,
    summary="提交审核",
)
def submit_review(
    target_type: str,
    target_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> ReviewActionOut:
    """提交审核（200）：``draft``/``rejected``/``archived`` → ``pending_review``。

    写路由需 Bearer 会话（缺失/无效 → 401 ``UNAUTHENTICATED``）；``member`` 与 ``admin``
    均可提交，审计 ``submitted_by`` 记当前登录用户的 ``users.id``；未知 ``target_type``
    → 422 ``INVALID_REVIEW_TARGET_TYPE``；目标不存在 → 404 ``REVIEW_TARGET_NOT_FOUND``；
    其余状态 → 409 ``INVALID_STATUS_TRANSITION``（``details={"from": 当前, "to":
    "pending_review"}``）。成功时 ``version`` 自增并写入一条 ``action="submit_review"``、
    ``decision="pending"`` 的审计记录。
    """
    return _run_transition(db, target_type, target_id, str(user["id"]), "submit")


@router.post(
    "/reviews/{target_type}/{target_id}/decide",
    response_model=ReviewActionOut,
    summary="审核决定",
)
def decide_review(
    target_type: str,
    target_id: str,
    body: ReviewDecideRequest,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> ReviewActionOut:
    """审核决定（200）：仅 ``admin``；仅 ``pending_review`` → ``decision`` 三选一。

    写路由需 Bearer 会话（缺失/无效 → 401 ``UNAUTHENTICATED``）；``member`` → 403
    ``FORBIDDEN``；审核人等于最近一次提交人 → 403
    ``SELF_REVIEW_FORBIDDEN``（admin 也不能审自己提交的条目；无提交记录时不判自审）；
    目标不存在 → 404 ``REVIEW_TARGET_NOT_FOUND``；非 ``pending_review`` → 409
    ``INVALID_STATUS_TRANSITION``（``details={"from": 当前, "to": decision}``）。请求体
    ``decision`` 非法 → 422 ``VALIDATION_ERROR``；``comment`` 可为 null/省略/空串（最长
    2000 字符），仅写入审计记录。
    """
    return _run_transition(
        db,
        target_type,
        target_id,
        str(user["id"]),
        "decide",
        decision=body.decision.value,
        comment=body.comment,
    )


@router.post(
    "/reviews/{target_type}/{target_id}/archive",
    response_model=ReviewActionOut,
    summary="下架",
)
def archive_review(
    target_type: str,
    target_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> ReviewActionOut:
    """下架（200）：仅 ``admin``；``approved``/``approved_with_changes`` → ``archived``。

    写路由需 Bearer 会话（缺失/无效 → 401 ``UNAUTHENTICATED``）；``archive`` 不要求
    审核人与提交人不同（下架可由任意 admin 执行）；``member`` → 403
    ``FORBIDDEN``；非 ``approved``/``approved_with_changes`` → 409
    ``INVALID_STATUS_TRANSITION``（``details={"from": 当前, "to": "archived"}``）。审计
    ``action="archive"``、``decision="archived"``、``reviewed_by`` 为 actor。
    """
    return _run_transition(db, target_type, target_id, str(user["id"]), "archive")


@router.post(
    "/reviews/{target_type}/{target_id}/withdraw",
    response_model=ReviewActionOut,
    summary="撤回审核",
)
def withdraw_review(
    target_type: str,
    target_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> ReviewActionOut:
    """撤回（200）：仅 ``pending_review`` → ``draft``；提交者本人或 ``admin`` 可撤回。

    写路由需 Bearer 会话（缺失/无效 → 401 ``UNAUTHENTICATED``）；非提交人且非 admin →
    403 ``FORBIDDEN``；目标不存在 → 404；非 ``pending_review`` → 409
    ``INVALID_STATUS_TRANSITION``（``details={"from": 当前, "to": "draft"}``）。审计
    ``action="withdraw"``、``decision="not_applicable"``、``submitted_by`` 为当前登录
    用户的 ``users.id``、``reviewed_by=null``。
    """
    return _run_transition(db, target_type, target_id, str(user["id"]), "withdraw")


__all__ = ["router"]
