"""题型卡（question-types）公开读 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做查询参数收集与响应模型转换；SQL、JSON 列解码与 id 升序游标分页在
:mod:`app.repositories.question_types` 中完成。本模块只提供公开只读接口（不新增写接口、
不要求认证）：题型卡的写入由 q1-content-v1 内容补全包导入器负责，审核流转走既有把关台
``/api/v1/reviews/{target_type}/{target_id}/submit|decide``。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    GET /question-types                  200       列表（status 过滤 + id 升序游标分页）
    GET /question-types/{question_type_id} 200 / 404 详情；不存在 404 QUESTION_TYPE_NOT_FOUND

错误响应统一为 ``{"error": {"code", "message", "details"}}``；非法 ``status``（非 6 项
枚举）、越界 ``limit``（不在 1..200）由 Query 校验返回 422 ``VALIDATION_ERROR``；错误
``message`` 均为稳定英文短句，不回显请求 ID、SQL、路径或内部细节。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.deps import get_db
from app.errors import NotFoundError
from app.repositories import question_types as repo
from app.schemas.question_types import QuestionTypeListOut, QuestionTypeOut
from app.schemas.rubrics import ContentStatus

router = APIRouter(tags=["question-types"])

_QUESTION_TYPE_NOT_FOUND_MESSAGE = "Question type not found"


def _question_type_not_found() -> NotFoundError:
    """构造统一的题型卡 404 异常（``details={}``，不回显请求 ID 或内部细节）。"""
    return NotFoundError("QUESTION_TYPE_NOT_FOUND", _QUESTION_TYPE_NOT_FOUND_MESSAGE)


@router.get("/question-types", response_model=QuestionTypeListOut, summary="列出题型卡")
def list_question_types(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    status: Annotated[ContentStatus | None, Query(description="按审核状态过滤（6 项枚举）")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> QuestionTypeListOut:
    """按可选过滤条件列出题型卡：``id`` 升序、游标分页（公开，无需登录）。

    ``status`` 为 6 项审核状态枚举；``limit`` 范围 1..200（默认 50）；``cursor`` 为上一页
    返回的 ``next_cursor``（上一页最后一项的 ``id``），下一页取 ``id > cursor``；末页
    ``next_cursor`` 为 null。非法枚举、越界 ``limit`` 由请求校验返回 422
    ``VALIDATION_ERROR``。只读接口，不修改任何数据。
    """
    rows, next_cursor, total = repo.list_question_types(
        db,
        status=status.value if status is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return QuestionTypeListOut(
        items=[QuestionTypeOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get(
    "/question-types/{question_type_id}", response_model=QuestionTypeOut, summary="获取题型卡"
)
def get_question_type(
    question_type_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> QuestionTypeOut:
    """按 ID 获取题型卡（公开）；不存在返回 404 ``QUESTION_TYPE_NOT_FOUND``（``details={}``）。"""
    row = repo.get_question_type(db, question_type_id)
    if row is None:
        raise _question_type_not_found()
    return QuestionTypeOut.model_validate(row)


__all__ = ["router"]
