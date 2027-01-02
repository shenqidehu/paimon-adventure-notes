"""题库题目 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、变式关系规则校验与响应模型转换；SQL、事务、内容哈希去重与
``IntegrityError`` 兜底转译在 :mod:`app.repositories.questions` 中。内容哈希查重、
父题存在性、自引用与多级环检测、删除保护全部在仓储的 ``*_checked`` 函数的同一个
``BEGIN IMMEDIATE`` 事务内完成（基于写锁下的最新状态）。错误 ``message`` 均为稳定
英文短句，不回显请求 ID、题目原文或内部细节。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST   /questions              201  创建（服务端算 hash → 查重 → 变式校验 → 落库）
    GET    /questions              200  列表（过滤 + id 升序游标分页）
    GET    /questions/{question_id}      200 / 404
    PATCH  /questions/{question_id}      200 / 400 / 404 / 409 / 422
    DELETE /questions/{question_id}      204 / 404 / 409
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.deps import get_db
from app.errors import BadRequestError, NotFoundError, UnprocessableError
from app.repositories import questions as repo
from app.schemas.questions import (
    QuestionCreate,
    QuestionDifficulty,
    QuestionForm,
    QuestionListOut,
    QuestionOut,
    QuestionOwnership,
    QuestionStatus,
    QuestionSubject,
    QuestionUpdate,
    VariationType,
)

router = APIRouter(tags=["questions"])

_QUESTION_NOT_FOUND_MESSAGE = "Question not found"
_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"
_INVALID_VARIATION_MESSAGE = "An original question cannot have a parent question"
_SELF_VARIATION_MESSAGE = "A question cannot be its own parent"
_VARIATION_CYCLE_MESSAGE = "Parent assignment would create a cycle"

#: 变式链环检测沿 ``variation.parent_id`` 向上查找的深度上限（防异常数据成环时死循环）。
VARIATION_CHAIN_MAX_DEPTH: int = repo.VARIATION_CHAIN_MAX_DEPTH


def _question_not_found(details: dict[str, object] | None = None) -> NotFoundError:
    """构造统一的题目 404 异常（不回显请求 ID、不含内部细节）。"""
    return NotFoundError("QUESTION_NOT_FOUND", _QUESTION_NOT_FOUND_MESSAGE, details)


def _validate_variation(
    conn: sqlite3.Connection,
    variation: object,
    question_id: str | None,
) -> None:
    """在写事务内校验合并后的变式关系（基于写锁下的最新题目状态）。

    规则（``question_id`` 为当前题目 ID；创建时为 ``None``，因为新 ID 由服务端生成）：

    - ``variation`` 为 ``None``：无变式关系，合法。
    - ``variation_type == "original"``：``parent_id`` 必须为 ``None``，否则 422
      ``INVALID_VARIATION``（``details={"field": "variation.parent_id"}``）。
    - 非 ``original`` 且 ``parent_id`` 为 ``None``：允许（如无父题的同类型题）。
    - 非 ``original`` 且 ``parent_id`` 非空：``parent_id == 当前题目 ID`` → 422
      ``SELF_VARIATION``；父题不存在 → 404 ``QUESTION_NOT_FOUND``
      （``details={"field": "variation.parent_id"}``）；沿父题的 ``variation.parent_id`` 链
      向上若遇到当前题目 ID → 422 ``VARIATION_CYCLE``。链查找带
      :data:`VARIATION_CHAIN_MAX_DEPTH` 深度上限，异常数据成环也能在有限步内结束。

    参数:
        conn: 写事务内的 SQLite 连接。
        variation: 合并后的 ``variation`` 字段值（``None`` 或 dict）。
        question_id: 当前题目 ID；创建时为 ``None``。

    异常:
        :class:`app.errors.UnprocessableError`：``INVALID_VARIATION``/``SELF_VARIATION``/
            ``VARIATION_CYCLE``（均 422，``details={"field": "variation.parent_id"}``）。
        :class:`app.errors.NotFoundError`：父题不存在（404 ``QUESTION_NOT_FOUND``，
            ``details={"field": "variation.parent_id"}``）。
    """
    if variation is None:
        return
    if not isinstance(variation, Mapping):
        raise UnprocessableError(
            "INVALID_VARIATION", _INVALID_VARIATION_MESSAGE, {"field": "variation"}
        )
    variation_type = variation.get("variation_type", VariationType.ORIGINAL.value)
    parent_id = variation.get("parent_id")
    if variation_type == VariationType.ORIGINAL.value:
        if parent_id is not None:
            raise UnprocessableError(
                "INVALID_VARIATION",
                _INVALID_VARIATION_MESSAGE,
                {"field": "variation.parent_id"},
            )
        return
    if parent_id is None:
        return
    if not isinstance(parent_id, str):
        raise UnprocessableError(
            "INVALID_VARIATION", _INVALID_VARIATION_MESSAGE, {"field": "variation.parent_id"}
        )
    if question_id is not None and parent_id == question_id:
        raise UnprocessableError(
            "SELF_VARIATION", _SELF_VARIATION_MESSAGE, {"field": "variation.parent_id"}
        )
    if not repo.question_exists(conn, parent_id):
        raise _question_not_found({"field": "variation.parent_id"})
    if question_id is not None and repo.variation_parent_chain_contains(
        conn, parent_id, question_id, max_depth=VARIATION_CHAIN_MAX_DEPTH
    ):
        raise UnprocessableError(
            "VARIATION_CYCLE", _VARIATION_CYCLE_MESSAGE, {"field": "variation.parent_id"}
        )


def _check_question_create(conn: sqlite3.Connection, data: dict[str, object]) -> None:
    """创建题目时在写事务内校验变式关系（新题 ID 由服务端生成，无自引用/环可能）。"""
    _validate_variation(conn, data.get("variation"), None)


@router.post("/questions", status_code=201, response_model=QuestionOut, summary="创建题目")
def create_question(
    body: QuestionCreate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> QuestionOut:
    """新建题目（201）。

    新题固定 ``status="draft"``、``version=1``、``created_at=updated_at=now``（UTC 毫秒）；
    ``content_hash`` 由服务端按规范化口径计算。顺序：算哈希 → 查重（相同内容 409
    ``QUESTION_DUPLICATE``，``details={"existing_id": 已有题目 id}``）→ 变式校验（``original``
    带父题 422 ``INVALID_VARIATION``；父题不存在 404 ``QUESTION_NOT_FOUND``，``details=
    {"field": "variation.parent_id"}``）→ 落库。校验与写入在同一写事务内完成，失败不落库。
    """
    payload: dict[str, object] = body.model_dump(mode="json")
    row = repo.create_question_checked(db, payload, _check_question_create)
    return QuestionOut.model_validate(row)


@router.get("/questions", response_model=QuestionListOut, summary="列出题目")
def list_questions(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    subject: Annotated[QuestionSubject | None, Query(description="按学科过滤")] = None,
    question_form: Annotated[QuestionForm | None, Query(description="按作答形式过滤")] = None,
    difficulty: Annotated[QuestionDifficulty | None, Query(description="按难度标签过滤")] = None,
    status: Annotated[QuestionStatus | None, Query(description="按审核状态过滤")] = None,
    ownership: Annotated[QuestionOwnership | None, Query(description="按归属过滤")] = None,
    knowledge_point: Annotated[
        str | None, Query(description="按知识点 ID 过滤（knowledge_points 数组精确包含）")
    ] = None,
    content_hash: Annotated[
        str | None,
        Query(
            pattern=r"^[0-9a-f]{64}$",
            description="按内容哈希精确过滤（64 位小写十六进制）",
        ),
    ] = None,
    parent_id: Annotated[str | None, Query(description="按变式父题 ID 过滤（直接子题）")] = None,
    variation_type: Annotated[VariationType | None, Query(description="按变式类型过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> QuestionListOut:
    """按可选过滤条件列出题目：``id`` 升序，游标分页（limit 默认 50，范围 1..200）。

    非法枚举、非法 ``content_hash``（非 64 位小写十六进制）与越界 ``limit`` 由请求校验
    返回 422 ``VALIDATION_ERROR``。``knowledge_point`` 对 ``knowledge_points`` 数组做精确
    元素匹配（前缀/子串不命中）；``parent_id`` 匹配 ``variation.parent_id``；
    ``variation_type`` 匹配 ``variation.variation_type``。
    """
    rows, next_cursor, total = repo.list_questions(
        db,
        subject=subject.value if subject is not None else None,
        question_form=question_form.value if question_form is not None else None,
        difficulty=difficulty.value if difficulty is not None else None,
        status=status.value if status is not None else None,
        ownership=ownership.value if ownership is not None else None,
        knowledge_point=knowledge_point,
        content_hash=content_hash,
        parent_id=parent_id,
        variation_type=variation_type.value if variation_type is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return QuestionListOut(
        items=[QuestionOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/questions/{question_id}", response_model=QuestionOut, summary="获取题目")
def get_question(
    question_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> QuestionOut:
    """按 ID 获取题目；不存在返回 404 ``QUESTION_NOT_FOUND``（``details={}``）。"""
    row = repo.get_question(db, question_id)
    if row is None:
        raise _question_not_found()
    return QuestionOut.model_validate(row)


@router.patch("/questions/{question_id}", response_model=QuestionOut, summary="部分更新题目")
def update_question(
    question_id: str,
    body: QuestionUpdate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> QuestionOut:
    """部分更新题目（200）：只有提供的字段被修改，``version`` 自增、``updated_at`` 刷新。

    错误顺序：先查存在性（不存在 404 ``QUESTION_NOT_FOUND``）→ 空更新（400 ``EMPTY_UPDATE``）
    → 在单个 ``BEGIN IMMEDIATE`` 事务内重新读取当前行、合并 patch：若 patch 含任一哈希输入
    字段（``subject``/``question_form``/``stem``/``options``/``answer``）则重算哈希并与
    其他题目比对（重复 409 ``QUESTION_DUPLICATE``，``details={"existing_id": 对方 id}``，
    整体回滚）；仅当 patch 显式包含 ``variation`` 时校验变式关系（``original`` 带父题 422
    ``INVALID_VARIATION``、父题不存在 404、自引用 422 ``SELF_VARIATION``、多级环 422
    ``VARIATION_CYCLE``）；``variation: null`` 清除变式关系，``owner_account_id: null``
    清空归属账号。不可空字段显式 null、服务端管理字段（``id``/``content_hash``/``version``/
    ``status``/``created_at``/``updated_at``）由模型层拒绝（422）；其中 ``status`` 只能
    经把关台流转改变。显式提供 ``stem``/``analysis``/
    ``rubric``/``variation``（非 null）/``ai_info`` 时须给全 Schema required 子字段
    （缺任一由模型层 422，数据不变）；省略整个子对象表示不修改该字段。
    """
    existing = repo.get_question(db, question_id)
    if existing is None:
        raise _question_not_found()
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    # 注意：不能用 ``model_dump(exclude_unset=True)``——它会递归排除子模型里未显式给出的
    # 字段；而 PATCH 对子对象是整体替换，必须把校验后的完整子对象（如 stem 的
    # text/latex/figure_refs 三子字段）完整写入库，否则 JSON 不完整、内容哈希口径与完整
    # 子对象不一致。这里先完整导出，再只按顶层 ``model_fields_set`` 挑选显式提供的字段。
    dumped: dict[str, object] = body.model_dump(mode="json")
    patch: dict[str, object] = {name: dumped[name] for name in body.model_fields_set}

    def _check(conn: sqlite3.Connection, target_id: str, merged: dict[str, object]) -> None:
        """仅在 patch 显式包含 variation 时校验变式关系；其余字段只走模型校验。"""
        if "variation" not in patch:
            return
        _validate_variation(conn, merged.get("variation"), target_id)

    updated = repo.update_question_checked(db, question_id, patch, _check)
    if updated is None:
        raise _question_not_found()
    return QuestionOut.model_validate(updated)


@router.delete("/questions/{question_id}", status_code=204, summary="删除题目")
def delete_question(
    question_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> Response:
    """删除题目：成功返回 204 且无响应体；不存在 404；有变式子题引用时 409。

    有子题引用时返回 409 ``QUESTION_HAS_VARIANTS``（``details={}``）且不删除任何数据；
    无子题引用时在同一写事务内删除。子题需先删除或先以 ``PATCH {"variation": null}``
    清除变式关系，父题才可删除。
    """
    if not repo.delete_question_checked(db, question_id):
        raise _question_not_found()
    return Response(status_code=204)


__all__ = [
    "VARIATION_CHAIN_MAX_DEPTH",
    "router",
]
