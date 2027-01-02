"""教学路径配置 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、请求体/查询参数模型校验、鉴权依赖与响应模型转换；互斥默认项、
事务、规则计算、节点更新与审计留痕都在 :mod:`app.repositories.teaching_paths` 中完成。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST   /teaching-paths              201  Bearer   创建配置（status=draft，version=1）
    GET    /teaching-paths              200  公开     列表（过滤 + id 升序游标分页）
    GET    /teaching-paths/{id}         200  公开     获取单条；不存在 404
    PATCH  /teaching-paths/{id}         200  Bearer   部分更新；空 {} → 400 EMPTY_UPDATE
    DELETE /teaching-paths/{id}         204  Bearer   删除；不存在 404
    POST   /teaching-paths/{id}/apply   200  Bearer   应用到同 subject+stage 的知识节点并写审计
    POST   /teaching-paths/{id}/apply-preview  200  公开  只读预览 apply 结果（不写库）

写路由统一使用 ``app.deps.get_current_user`` 做 Bearer 鉴权（缺失/无效凭证 → 401
``UNAUTHENTICATED``，由依赖抛出）；``created_by`` 与审计 ``submitted_by`` 一律取当前
登录用户的 ``id``，不信任请求体。错误响应统一为 ``{"error": {"code", "message", "details"}}``：
配置不存在 → 404 ``TEACHING_PATH_NOT_FOUND``；空 PATCH → 400 ``EMPTY_UPDATE``；模型校验
失败 → 422 ``VALIDATION_ERROR``；错误 ``message`` 均为稳定英文短句，不回显请求 ID、SQL、
路径或用户输入原文。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.deps import get_current_user, get_db
from app.errors import AppError, BadRequestError, NotFoundError
from app.repositories import teaching_paths as repo
from app.schemas.knowledge import Stage, Subject
from app.schemas.teaching_paths import (
    ApplyPreviewOut,
    ApplyResultOut,
    TeachingPathCreate,
    TeachingPathListOut,
    TeachingPathOut,
    TeachingPathStatus,
    TeachingPathUpdate,
)

router = APIRouter(tags=["teaching-paths"])

_PATH_NOT_FOUND_MESSAGE = "Teaching path not found"
_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"


def _path_not_found() -> NotFoundError:
    """构造统一的教学路径配置 404 异常（``details={}``，不回显请求 ID 或内部细节）。"""
    return NotFoundError("TEACHING_PATH_NOT_FOUND", _PATH_NOT_FOUND_MESSAGE)


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把写入时数据库约束的 ``IntegrityError`` 转译为稳定错误码（不透传 SQL 细节）。"""
    return AppError("INTERNAL_ERROR", "Internal server error")


@router.post(
    "/teaching-paths",
    status_code=201,
    response_model=TeachingPathOut,
    summary="创建教学路径配置",
)
def create_teaching_path(
    body: TeachingPathCreate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> TeachingPathOut:
    """新建教学路径配置（201）：需 Bearer 登录。

    新配置固定 ``status="draft"``、``version=1``，``created_by`` 为当前用户 ID；
    ``is_default=true`` 时同 ``subject`` + ``stage`` 的其他配置被置为非默认（互斥）。
    未知字段（如 ``status``/``version``/``id``）由模型层拒绝（422 ``VALIDATION_ERROR``）。
    """
    payload: dict[str, object] = body.model_dump(mode="json")
    try:
        row = repo.create(db, payload, str(user["id"]))
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    return TeachingPathOut.model_validate(row)


@router.get("/teaching-paths", response_model=TeachingPathListOut, summary="列出教学路径配置")
def list_teaching_paths(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    subject: Annotated[Subject | None, Query(description="按学科过滤")] = None,
    stage: Annotated[Stage | None, Query(description="按学段过滤")] = None,
    status: Annotated[TeachingPathStatus | None, Query(description="按配置状态过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> TeachingPathListOut:
    """按可选过滤条件列出教学路径配置：``id`` 升序、游标分页（公开，无需登录）。

    ``subject``/``stage``/``status`` 为枚举过滤（非法值 422 ``VALIDATION_ERROR``）；
    ``limit`` 范围 1..200（默认 50）；``cursor`` 为上一页返回的 ``next_cursor``
    （上一页最后一项的 ``id``），下一页取 ``id > cursor``；末页 ``next_cursor`` 为 null。
    """
    rows, next_cursor, total = repo.list(
        db,
        subject=subject.value if subject is not None else None,
        stage=stage.value if stage is not None else None,
        status=status.value if status is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return TeachingPathListOut(
        items=[TeachingPathOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/teaching-paths/{path_id}", response_model=TeachingPathOut, summary="获取教学路径配置")
def get_teaching_path(
    path_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> TeachingPathOut:
    """按 ID 获取教学路径配置（公开）；不存在返回 404 ``TEACHING_PATH_NOT_FOUND``。"""
    row = repo.get(db, path_id)
    if row is None:
        raise _path_not_found()
    return TeachingPathOut.model_validate(row)


@router.patch(
    "/teaching-paths/{path_id}",
    response_model=TeachingPathOut,
    summary="部分更新教学路径配置",
)
def update_teaching_path(
    path_id: str,
    body: TeachingPathUpdate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> TeachingPathOut:
    """部分更新教学路径配置（200）：需 Bearer 登录；只有显式提供的字段被修改，``version`` 自增。

    错误顺序：先查存在性（不存在 404 ``TEACHING_PATH_NOT_FOUND``）→ 空更新（400
    ``EMPTY_UPDATE``）→ 在单个写事务内重新读取当前行、合并 patch、互斥处理、写入并回读。
    显式 null 仅 ``description`` 允许（清空）；其余字段显式 null、未知字段（含 ``status``/
    ``version``）由模型层拒绝（422 ``VALIDATION_ERROR``）。``is_default=true`` 时同
    ``subject`` + ``stage`` 的其他配置被置为非默认。
    """
    existing = repo.get(db, path_id)
    if existing is None:
        raise _path_not_found()
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    try:
        updated = repo.update(db, path_id, patch)
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if updated is None:
        raise _path_not_found()
    return TeachingPathOut.model_validate(updated)


@router.delete("/teaching-paths/{path_id}", status_code=204, summary="删除教学路径配置")
def delete_teaching_path(
    path_id: str,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> Response:
    """删除教学路径配置（204，无响应体）：需 Bearer 登录；不存在返回 404。

    删除只移除配置本身，不会回滚或修改已经应用到知识节点上的教学路径标记。
    """
    if not repo.delete(db, path_id):
        raise _path_not_found()
    return Response(status_code=204)


@router.post(
    "/teaching-paths/{path_id}/apply",
    response_model=ApplyResultOut,
    summary="应用教学路径配置到知识节点",
)
def apply_teaching_path(
    path_id: str,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> ApplyResultOut:
    """把配置应用到同 ``subject`` + ``stage`` 的全部知识节点（200）：需 Bearer 登录。

    规则计算：先 ``volume_rules``（``volume`` 精确匹配，后出现覆盖先出现），再
    ``node_overrides``（``node_id`` 精确匹配、优先于册次规则，未匹配本次查询节点的覆盖忽略）。
    只改写目标标记或目标备注与当前值不同的节点（``version+1``、``updated_at`` 刷新）；
    写一条 ``audit_logs``（``target_type="other"``、``action="apply_teaching_path"``、
    ``decision="not_applicable"``），配置行 ``version+1``。配置不存在返回 404
    ``TEACHING_PATH_NOT_FOUND``；重复 apply 幂等（``applied=0``、``unchanged`` 为全部匹配节点数）。
    """
    try:
        result = repo.apply(db, path_id, str(user["id"]))
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    return ApplyResultOut.model_validate(result)


@router.post(
    "/teaching-paths/{path_id}/apply-preview",
    response_model=ApplyPreviewOut,
    summary="只读预览教学路径配置的应用结果",
)
def preview_teaching_path(
    path_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> ApplyPreviewOut:
    """只读预览 apply 结果（200，公开、不要求登录）：不写库，不写审计。

    规则计算与 ``POST /teaching-paths/{id}/apply`` 共用同一实现，返回将变更
    （``would_change`` + 节点 ``changed=true``、``from_*``/``to_*``）与不变更
    （``unchanged``）的节点清单（按节点 id 升序），供 D-10 教学路径编辑器的本地预览。

    与 apply 的差别：本接口不开启写事务、不更新知识节点、不推进知识节点或配置的
    ``version``/``updated_at``、不写 ``audit_logs``；返回的 ``version`` 是配置当前版本号。
    配置不存在返回 404 ``TEACHING_PATH_NOT_FOUND``；实际应用仍调用写接口 ``apply``。
    """
    return ApplyPreviewOut.model_validate(repo.preview(db, path_id))


__all__ = ["router"]
