"""S3 内容写 HTTP 路由（评分细则 / 题型卡草稿）；``/api/v1`` 前缀由应用工厂挂载。

本模块挂在既有 S2 只读路由（``app.api.rubrics`` / ``app.api.question_types``）的同一路径上，
只负责参数收集、请求体校验、Bearer 鉴权依赖与响应模型转换；草稿创建/更新、事务、版本
递增、状态门禁、业务校验与审计写入都在 :mod:`app.repositories.s3_content` 中完成。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST  /rubrics                 201  Bearer   创建评分细则草稿（status=draft，version=1）
    PATCH /rubrics/{rubric_id}     200  Bearer   部分更新评分细则草稿；空 {} → 400 EMPTY_UPDATE
    POST  /question-types          201  Bearer   创建题型卡草稿（status=draft，version=1）
    PATCH /question-types/{id}     200  Bearer   部分更新题型卡草稿；空 {} → 400 EMPTY_UPDATE

写路由统一使用 ``app.deps.get_current_user`` 做 Bearer 鉴权（缺失/无效凭证 → 401
``UNAUTHENTICATED``）；``member`` 与 ``admin`` 均可创建/更新草稿（与教学路径配置一致）。
``status`` 不能由本模块设置或修改：创建固定 ``draft``，PATCH 请求体带 ``status`` 由严格模型
拒绝（422 ``VALIDATION_ERROR``）；状态流转只能走把关台 ``/api/v1/reviews/...``。
``version`` 创建为 1，每次成功 PATCH（以及把关台每次流转）自增 1。

错误统一为 ``{"error": {"code", "message", "details"}}``：

- 不存在 → 404 ``RUBRIC_NOT_FOUND`` / ``QUESTION_TYPE_NOT_FOUND``（``details={}``）。
- 空 PATCH → 400 ``EMPTY_UPDATE``。
- 当前状态不可编辑（非 ``draft``/``rejected``）→ 409 ``CONTENT_NOT_EDITABLE``
  （``details={"target_type", "status"}``）。
- rubric 已绑定该题 / 版本冲突 → 409 ``RUBRIC_ALREADY_EXISTS`` / ``RUBRIC_CONFLICT``。
- 请求模型或跨字段业务规则不满足 → 422 ``VALIDATION_ERROR``（不写任何数据）。
- 错误 ``message`` 均为稳定英文短句，不回显请求体原文、SQL 或内部细节。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import get_current_user, get_db
from app.errors import BadRequestError, NotFoundError
from app.repositories import question_types as question_types_repo
from app.repositories import rubrics as rubrics_repo
from app.repositories import s3_content as repo
from app.schemas.question_types import QuestionTypeOut
from app.schemas.rubrics import RubricOut
from app.schemas.s3_content import (
    QuestionTypeCreate,
    QuestionTypeUpdate,
    RubricCreate,
    RubricUpdate,
)

router = APIRouter()

_RUBRIC_NOT_FOUND_MESSAGE = "Rubric not found"
_QUESTION_TYPE_NOT_FOUND_MESSAGE = "Question type not found"
_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"


def _rubric_not_found() -> NotFoundError:
    """构造统一的评分细则 404 异常（``details={}``，不回显请求 ID 或内部细节）。"""
    return NotFoundError("RUBRIC_NOT_FOUND", _RUBRIC_NOT_FOUND_MESSAGE)


def _question_type_not_found() -> NotFoundError:
    """构造统一的题型卡 404 异常（``details={}``，不回显请求 ID 或内部细节）。"""
    return NotFoundError("QUESTION_TYPE_NOT_FOUND", _QUESTION_TYPE_NOT_FOUND_MESSAGE)


def _empty_update() -> BadRequestError:
    """构造空 PATCH 的 400 异常。"""
    return BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)


@router.post(
    "/rubrics",
    status_code=201,
    response_model=RubricOut,
    tags=["rubrics"],
    summary="创建评分细则草稿",
)
def create_rubric(
    body: RubricCreate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> RubricOut:
    """新建评分细则草稿（201）：需 Bearer 登录（member/admin 均可）。

    新行固定 ``status="draft"``、``version=1``，``id`` 由服务端生成（``rb_`` + uuid4 hex），
    ``created_at=updated_at`` 为当前 UTC 毫秒时间；同事务写审计 ``create_rubric``。
    ``question_id`` 省略或 null 表示通用评分细则；非 null 时必须是已存在题目且该题尚无
    评分细则。请求体不得含 ``id``/``status``/``version`` 等未知字段（422）。
    """
    row = repo.create_rubric(db, body.model_dump(mode="json"), str(user["id"]))
    return RubricOut.model_validate(row)


@router.patch(
    "/rubrics/{rubric_id}",
    response_model=RubricOut,
    tags=["rubrics"],
    summary="更新评分细则草稿",
)
def update_rubric(
    rubric_id: str,
    body: RubricUpdate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> RubricOut:
    """部分更新评分细则（200）：需 Bearer 登录；只有显式提供的字段被替换。

    错误顺序：先查存在性（404 ``RUBRIC_NOT_FOUND``）→ 空更新（400 ``EMPTY_UPDATE``）→
    在单个写事务内重新读取当前行并检查状态（非 ``draft``/``rejected`` → 409
    ``CONTENT_NOT_EDITABLE``）→ 合并 patch、校验业务规则 → ``version+1``、刷新
    ``updated_at``、写审计 ``update_rubric`` 并回读。显式 null 仅 ``question_id`` 允许
    （解绑为通用评分细则）；``status``/``version`` 等服务端字段为未知字段（422）。
    """
    existing = rubrics_repo.get_rubric(db, rubric_id)
    if existing is None:
        raise _rubric_not_found()
    if not body.model_fields_set:
        raise _empty_update()
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    updated = repo.update_rubric(db, rubric_id, patch, str(user["id"]))
    if updated is None:  # pragma: no cover - 事务内再次确认存在性；并发删除兜底
        raise _rubric_not_found()
    return RubricOut.model_validate(updated)


@router.post(
    "/question-types",
    status_code=201,
    response_model=QuestionTypeOut,
    tags=["question-types"],
    summary="创建题型卡草稿",
)
def create_question_type(
    body: QuestionTypeCreate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> QuestionTypeOut:
    """新建题型卡草稿（201）：需 Bearer 登录（member/admin 均可）。

    新行固定 ``status="draft"``、``version=1``，``id`` 由服务端生成（``qt_`` + uuid4 hex），
    ``created_at=updated_at`` 为当前 UTC 毫秒时间；同事务写审计 ``create_question_type``。
    请求体不得含 ``id``/``status``/``version`` 等未知字段（422）。
    """
    row = repo.create_question_type(db, body.model_dump(mode="json"), str(user["id"]))
    return QuestionTypeOut.model_validate(row)


@router.patch(
    "/question-types/{question_type_id}",
    response_model=QuestionTypeOut,
    tags=["question-types"],
    summary="更新题型卡草稿",
)
def update_question_type(
    question_type_id: str,
    body: QuestionTypeUpdate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> QuestionTypeOut:
    """部分更新题型卡（200）：需 Bearer 登录；只有显式提供的字段被替换。

    错误顺序：先查存在性（404 ``QUESTION_TYPE_NOT_FOUND``）→ 空更新（400
    ``EMPTY_UPDATE``）→ 在单个写事务内重新读取当前行并检查状态（非
    ``draft``/``rejected`` → 409 ``CONTENT_NOT_EDITABLE``）→ 合并 patch、校验业务规则 →
    ``version+1``、刷新 ``updated_at``、写审计 ``update_question_type`` 并回读。
    所有字段显式 null 被拒绝；``status``/``version`` 等服务端字段为未知字段（422）。
    """
    existing = question_types_repo.get_question_type(db, question_type_id)
    if existing is None:
        raise _question_type_not_found()
    if not body.model_fields_set:
        raise _empty_update()
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    updated = repo.update_question_type(db, question_type_id, patch, str(user["id"]))
    if updated is None:  # pragma: no cover - 事务内再次确认存在性；并发删除兜底
        raise _question_type_not_found()
    return QuestionTypeOut.model_validate(updated)


__all__ = ["router"]
