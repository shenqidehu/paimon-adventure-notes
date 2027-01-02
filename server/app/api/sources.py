"""出处簿（sources）HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、许可校验与响应模型转换；SQL 与事务在
:mod:`app.repositories.sources` 中。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.deps import get_db
from app.errors import BadRequestError, NotFoundError, UnprocessableError
from app.repositories import sources as repo
from app.schemas.sources import (
    SourceCreate,
    SourceLevel,
    SourceListOut,
    SourceOut,
    SourceStatus,
    SourceType,
    SourceUpdate,
    UsageScope,
    VerificationRecordCreate,
)

router = APIRouter(tags=["sources"])

#: 允许进入总库（global）的来源等级。
GLOBAL_ALLOWED_LEVELS: frozenset[str] = frozenset({SourceLevel.A.value, SourceLevel.B.value})
#: 不允许进入总库的来源类型（用户上传/未授权扫描件与一般网络内容）。
GLOBAL_EXCLUDED_SOURCE_TYPES: frozenset[str] = frozenset(
    {SourceType.USER_UPLOAD.value, SourceType.WEB.value}
)
#: 允许进入总库的审核状态（通过 / 修改后通过）。
GLOBAL_ALLOWED_STATUSES: frozenset[str] = frozenset(
    {SourceStatus.APPROVED.value, SourceStatus.APPROVED_WITH_CHANGES.value}
)

_SOURCE_NOT_FOUND_MESSAGE = "Source not found"


def validate_usage_scope(level: str, source_type: str, status: str, usage_scope: str) -> None:
    """按 FR-11 许可边界校验来源等级/类型/审核状态与使用范围的组合。

    只对 ``usage_scope == "global"`` 设限：要求 ``level`` 为 A 或 B、``source_type``
    不是 ``user_upload``/``web``、``status`` 为 ``approved`` 或
    ``approved_with_changes``。``local_only`` 与 ``personal`` 不限。

    参数:
        level: 来源等级（``A``/``B``/``C``）。
        source_type: 来源类型枚举值。
        status: 审核状态枚举值。
        usage_scope: 使用范围（``local_only``/``personal``/``global``）。

    异常:
        :class:`app.errors.UnprocessableError`：``global`` 组合不满足许可规则时抛出，
        错误码 ``USAGE_SCOPE_NOT_ALLOWED``、HTTP 422、``details={"field": "usage_scope"}``。
    """
    if usage_scope != UsageScope.GLOBAL.value:
        return
    if (
        level in GLOBAL_ALLOWED_LEVELS
        and source_type not in GLOBAL_EXCLUDED_SOURCE_TYPES
        and status in GLOBAL_ALLOWED_STATUSES
    ):
        return
    raise UnprocessableError(
        "USAGE_SCOPE_NOT_ALLOWED",
        "usage_scope 'global' requires level A/B, an allowed source_type and an approved status",
        details={"field": "usage_scope"},
    )


def _source_not_found() -> NotFoundError:
    """构造统一的出处条目 404 异常（不回显请求 ID、不含内部细节）。"""
    return NotFoundError("SOURCE_NOT_FOUND", _SOURCE_NOT_FOUND_MESSAGE)


@router.post("/sources", status_code=201, response_model=SourceOut, summary="创建出处条目")
def create_source(
    body: SourceCreate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> SourceOut:
    """新建出处条目（201）。

    新条目固定为 ``draft`` 状态，因此 ``usage_scope=global`` 在创建时总会被许可规则
    拒绝（422 ``USAGE_SCOPE_NOT_ALLOWED``）；``local_only``/``personal`` 不限等级与类型。
    """
    validate_usage_scope(
        body.level.value,
        body.source_type.value,
        SourceStatus.DRAFT.value,
        body.usage_scope.value,
    )
    row = repo.create_source(db, body.model_dump(mode="json"))
    return SourceOut.model_validate(row)


@router.get("/sources", response_model=SourceListOut, summary="列出出处条目")
def list_sources(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    level: Annotated[SourceLevel | None, Query(description="按来源等级过滤")] = None,
    status: Annotated[SourceStatus | None, Query(description="按审核状态过滤")] = None,
    source_type: Annotated[SourceType | None, Query(description="按来源类型过滤")] = None,
    usage_scope: Annotated[UsageScope | None, Query(description="按使用范围过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> SourceListOut:
    """按可选过滤条件列出出处条目：``id`` 升序，游标分页（limit 默认 50，范围 1..200）。"""
    rows, next_cursor, total = repo.list_sources(
        db,
        level=level.value if level is not None else None,
        status=status.value if status is not None else None,
        source_type=source_type.value if source_type is not None else None,
        usage_scope=usage_scope.value if usage_scope is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return SourceListOut(
        items=[SourceOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/sources/{source_id}", response_model=SourceOut, summary="获取出处条目")
def get_source(
    source_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> SourceOut:
    """按 ID 获取出处条目；不存在返回 404 ``SOURCE_NOT_FOUND``。"""
    row = repo.get_source(db, source_id)
    if row is None:
        raise _source_not_found()
    return SourceOut.model_validate(row)


@router.patch("/sources/{source_id}", response_model=SourceOut, summary="部分更新出处条目")
def update_source(
    source_id: str,
    body: SourceUpdate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> SourceOut:
    """部分更新出处条目（200）。

    错误顺序：先查存在性（不存在 404 ``SOURCE_NOT_FOUND``）→ 空更新（400 ``EMPTY_UPDATE``）
    → 调用仓储的 :func:`app.repositories.sources.update_source_checked`：在单个
    ``BEGIN IMMEDIATE`` 事务内重新读取现有行、合并 patch、按合并后的完整状态校验许可
    （不满足 422 ``USAGE_SCOPE_NOT_ALLOWED``，事务回滚、数据不变）、写入并回读。
    校验与写入同处一个写事务，不基于调用方先前读到的旧快照判定许可。

    ``status`` 是服务端管理的审核状态，不能通过 PATCH 修改（模型层 ``extra="forbid"``
    → 422 ``VALIDATION_ERROR``，不落库）；它只能经把关台流转改变，因此合并结果里的
    ``status`` 恒为当前行由把关台流转得到的值，``usage_scope=global`` 的许可校验仍以它为准。
    """
    existing = repo.get_source(db, source_id)
    if existing is None:
        raise _source_not_found()
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", "At least one updatable field must be provided")
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)

    def _check_merged(merged: dict[str, object]) -> None:
        """在写事务内对“最新现有行 + patch”的合并结果执行许可校验。"""
        validate_usage_scope(
            str(merged["level"]),
            str(merged["source_type"]),
            str(merged["status"]),
            str(merged["usage_scope"]),
        )

    updated = repo.update_source_checked(db, source_id, patch, _check_merged)
    if updated is None:
        raise _source_not_found()
    return SourceOut.model_validate(updated)


@router.delete("/sources/{source_id}", status_code=204, summary="删除出处条目")
def delete_source(
    source_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> Response:
    """删除出处条目：成功返回 204 且无响应体；不存在返回 404 ``SOURCE_NOT_FOUND``。"""
    if not repo.delete_source(db, source_id):
        raise _source_not_found()
    return Response(status_code=204)


@router.post(
    "/sources/{source_id}/verifications",
    status_code=201,
    response_model=SourceOut,
    summary="追加正确性核验记录",
)
def add_verification(
    source_id: str,
    body: VerificationRecordCreate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> SourceOut:
    """向出处条目追加一条核验记录并返回更新后的条目（201）；不存在返回 404。

    ``verified_at`` 省略时由服务端填当前 UTC 时间；显式提供时要求带时区并统一转为
    UTC ISO 8601 毫秒字符串后存储。
    """
    record: dict[str, object] = body.model_dump(mode="json")
    if record["verified_at"] is None:
        record["verified_at"] = repo.now_utc_iso()
    updated = repo.append_verification(db, source_id, record)
    if updated is None:
        raise _source_not_found()
    return SourceOut.model_validate(updated)
