"""S3-D 功能闭环 HTTP 路由（回响四阶 / 练习会话 / 批阅台 / 选题单 / 新题型落库）。

``/api/v1`` 前缀由应用工厂挂载（``app.include_router(s3_d.router, prefix="/api/v1")``）。
本模块只做参数收集、请求体校验、Bearer 鉴权依赖、归属判定（404/403）与响应模型转换；
SQL、事务、业务规则与错误码在 :mod:`app.repositories.s3_d` 中。

路由清单（完整路径含 ``/api/v1`` 前缀；除新题型读接口外全部要求 ``Authorization: Bearer``）::

    回响（tag: echo；Bearer，按账号隔离）
    POST   /echo/items                                 200  加入回响（幂等；created 标志）
    GET    /echo/items                                 200  列出本人回响（过滤分页；total 全量计数）
    GET    /echo/items/{item_id}                       200  回响条目详情
    PATCH  /echo/items/{item_id}                       200  改 status / 错因备注
    POST   /echo/items/{item_id}/advance               200  推进一阶（passed）
    GET    /echo/summary                               200  各 stage/status 计数

    练习（tag: practice；Bearer，按账号隔离）
    POST   /practice/sessions                          201  创建练习会话（随机抽 approved 或指定题）
    GET    /practice/sessions                          200  列出本人练习会话（过滤分页；含 total）
    GET    /practice/sessions/{session_id}             200  详情（题目 + 作答）
    POST   /practice/sessions/{session_id}/answers     200  提交/覆盖一题作答（自动判客观题）
    POST   /practice/sessions/{session_id}/finish      200  交卷（汇总对错/得分/用时；幂等）

    批阅台（tag: grading；Bearer，按账号隔离）
    POST   /grading/sessions                           201  创建批阅会话（按 rubric 初始化采分点）
    GET    /grading/sessions                           200  列出本人批阅（过滤分页；total 全量计数）
    GET    /grading/sessions/{session_id}              200  详情（含采分点）
    POST   /grading/sessions/{session_id}/points/{point_id}  200  逐采分点人工定夺
    PATCH  /grading/sessions/{session_id}              200  改识别文本 / 阅笺摘要（草稿）
    POST   /grading/sessions/{session_id}/finalize     200  定稿（有 pending → 409）
    POST   /grading/sessions/{session_id}/writeback    200  写入回响（幂等）

    选题单（tag: selection-sheets；Bearer，按账号隔离）
    POST   /selection-sheets                           201  创建选题单
    GET    /selection-sheets                           200  列出本人选题单（过滤分页；含 total）
    GET    /selection-sheets/{sheet_id}                200  详情（含条目与题目摘要）
    PATCH  /selection-sheets/{sheet_id}                200  改标题 / 状态
    DELETE /selection-sheets/{sheet_id}                204  删除（条目级联）
    POST   /selection-sheets/{sheet_id}/items          200  加入题目（幂等；可选插入位置）
    DELETE /selection-sheets/{sheet_id}/items/{question_id}  204  移除题目（后续顺序压缩）
    POST   /selection-sheets/{sheet_id}/assemble       200  组卷（只读；分组 + 题量 + 总分估计）

    新题型（tag: new-question-types；读公开 + 可选 Bearer 按身份收窄可见范围，写 Bearer）
    GET    /new-question-types                         200  列表（公开状态/本人草稿；管理员全部）
    GET    /new-question-types/{nqt_id}                200  详情（非公开仅本人或管理员，否则 404）
    POST   /new-question-types                         201  创建草稿（status 固定 draft，version=1）
    PATCH  /new-question-types/{nqt_id}                200  部分更新（仅 draft/rejected 可改）

列表接口（echo / practice / grading / selection-sheets / new-question-types）统一返回
``items``、``next_cursor`` 与 ``total``：``total`` 是满足过滤条件（以及新题型当前身份
可见性）的全量计数（``SELECT COUNT(*)``），不受 ``cursor``/``limit`` 分页影响。

错误响应统一 ``{"error": {"code", "message", "details"}}``；错误 ``message`` 均为稳定英文
短句，不回显请求体原文、SQL、路径或令牌。本模块不写日志。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.deps import get_current_user, get_db, get_optional_user
from app.errors import BadRequestError, ForbiddenError, NotFoundError, UnprocessableError
from app.repositories import s3_d as repo
from app.repositories.s3_d import NQT_PUBLIC_STATUSES
from app.schemas.rubrics import ContentStatus
from app.schemas.s3_d import (
    EchoAdvanceRequest,
    EchoItemCreate,
    EchoItemListOut,
    EchoItemOut,
    EchoItemUpdate,
    EchoItemUpsertOut,
    EchoStatus,
    EchoSummaryOut,
    GradingPointJudge,
    GradingPointOut,
    GradingSessionCreate,
    GradingSessionDetailOut,
    GradingSessionListOut,
    GradingSessionOut,
    GradingSessionStatus,
    GradingSessionUpdate,
    GradingWritebackOut,
    GradingWritebackRequest,
    NewQuestionTypeCreate,
    NewQuestionTypeListOut,
    NewQuestionTypeOut,
    NewQuestionTypeUpdate,
    PracticeAnswerCreate,
    PracticeAnswerOut,
    PracticeFinishOut,
    PracticeFinishRequest,
    PracticeMode,
    PracticeSessionCreate,
    PracticeSessionDetailOut,
    PracticeSessionListOut,
    PracticeSessionOut,
    PracticeSessionStatus,
    PracticeSummaryOut,
    SelectionAssembleOut,
    SelectionSheetCreate,
    SelectionSheetDetailOut,
    SelectionSheetItemAdd,
    SelectionSheetListOut,
    SelectionSheetOut,
    SelectionSheetStatus,
    SelectionSheetUpdate,
)

router = APIRouter()

_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"
_ECHO_ITEM_NOT_FOUND_MESSAGE = "Echo item not found"
_ECHO_FORBIDDEN_MESSAGE = "You can only access your own echo items"
_PRACTICE_SESSION_NOT_FOUND_MESSAGE = "Practice session not found"
_PRACTICE_FORBIDDEN_MESSAGE = "You can only access your own practice sessions"
_GRADING_SESSION_NOT_FOUND_MESSAGE = "Grading session not found"
_GRADING_FORBIDDEN_MESSAGE = "You can only access your own grading sessions"
_SELECTION_SHEET_NOT_FOUND_MESSAGE = "Selection sheet not found"
_SELECTION_SHEET_FORBIDDEN_MESSAGE = "You can only access your own selection sheets"
_SELECTION_ITEM_NOT_FOUND_MESSAGE = "Selection sheet item not found"
_NEW_QUESTION_TYPE_NOT_FOUND_MESSAGE = "New question type not found"

CurrentUser = Annotated[dict[str, object], Depends(get_current_user)]
OptionalUser = Annotated[dict[str, object] | None, Depends(get_optional_user)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]


def _uid(user: dict[str, object]) -> str:
    """取当前登录用户的 ``users.id``（Bearer 会话解析结果）。"""
    return str(user["id"])


def _empty_update() -> BadRequestError:
    """构造空 PATCH 的 400 异常。"""
    return BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)


# ---------------------------------------------------------------------------
# 响应裁剪（去掉 user_id 等账号内部标识）
# ---------------------------------------------------------------------------


def _echo_out(row: dict[str, object]) -> EchoItemOut:
    """把回响行裁剪为 ``EchoItemOut``（不含 ``user_id``）。"""
    return EchoItemOut.model_validate({name: row[name] for name in EchoItemOut.model_fields})


def _practice_out(row: dict[str, object]) -> PracticeSessionOut:
    """把练习会话行裁剪为 ``PracticeSessionOut``（不含 ``user_id``）。"""
    return PracticeSessionOut.model_validate(
        {name: row[name] for name in PracticeSessionOut.model_fields}
    )


def _practice_detail(db: sqlite3.Connection, row: dict[str, object]) -> PracticeSessionDetailOut:
    """构造练习会话详情（题目摘要 + 作答列表）。"""
    questions, answers = repo.get_practice_detail(db, row)
    base = _practice_out(row).model_dump(mode="json")
    return PracticeSessionDetailOut.model_validate(
        {**base, "questions": questions, "answers": answers}
    )


def _grading_out(row: dict[str, object]) -> GradingSessionOut:
    """把批阅会话行裁剪为 ``GradingSessionOut``（不含 ``user_id``）。"""
    return GradingSessionOut.model_validate(
        {name: row[name] for name in GradingSessionOut.model_fields}
    )


def _grading_detail(
    row: dict[str, object], points: list[dict[str, object]]
) -> GradingSessionDetailOut:
    """构造批阅会话详情（含采分点列表）。"""
    base = _grading_out(row).model_dump(mode="json")
    return GradingSessionDetailOut.model_validate(
        {**base, "points": [GradingPointOut.model_validate(point) for point in points]}
    )


def _sheet_out(row: dict[str, object]) -> SelectionSheetOut:
    """把选题单行裁剪为 ``SelectionSheetOut``（不含 ``user_id``）。"""
    return SelectionSheetOut.model_validate(
        {name: row[name] for name in SelectionSheetOut.model_fields}
    )


def _sheet_detail(db: sqlite3.Connection, row: dict[str, object]) -> SelectionSheetDetailOut:
    """构造选题单详情（含条目与题目摘要）。"""
    items = repo.get_selection_sheet_items(db, str(row["id"]))
    base = _sheet_out(row).model_dump(mode="json")
    return SelectionSheetDetailOut.model_validate({**base, "items": items})


def _nqt_out(row: dict[str, object]) -> NewQuestionTypeOut:
    """把新题型行裁剪为 ``NewQuestionTypeOut``（不含 ``created_by`` 等内部字段）。"""
    return NewQuestionTypeOut.model_validate(
        {name: row[name] for name in NewQuestionTypeOut.model_fields}
    )


def _nqt_scope(user: dict[str, object] | None) -> tuple[bool, str | None]:
    """新题型读可见范围：返回 ``(include_all, viewer_id)``。

    - 管理员：``(True, id)``，可见全部状态；
    - 已登录的非管理员：``(False, id)``，公开状态 + 本人创建的条目；
    - 匿名：``(False, None)``，只可见公开状态（审核通过类）。
    """
    if user is None:
        return False, None
    return user.get("role") == "admin", str(user["id"])


def _nqt_visible(row: dict[str, object], include_all: bool, viewer_id: str | None) -> bool:
    """新题型单条可见性判定（与仓储层列表可见性条件一致）。"""
    if include_all:
        return True
    if str(row["status"]) in NQT_PUBLIC_STATUSES:
        return True
    created_by = row.get("created_by")
    return viewer_id is not None and created_by is not None and str(created_by) == viewer_id


# ---------------------------------------------------------------------------
# 归属判定（404 不存在 / 403 非本人；管理员也没有读他人个人数据的特权）
# ---------------------------------------------------------------------------


def _require_owned_echo(db: sqlite3.Connection, item_id: str, user_id: str) -> dict[str, object]:
    """读取回响条目并校验归属。

    不存在 → 404 ``ECHO_ITEM_NOT_FOUND``；非本人 → 403 ``ECHO_FORBIDDEN``。
    """
    row = repo.get_echo_item(db, item_id)
    if row is None:
        raise NotFoundError("ECHO_ITEM_NOT_FOUND", _ECHO_ITEM_NOT_FOUND_MESSAGE)
    if str(row["user_id"]) != user_id:
        raise ForbiddenError("ECHO_FORBIDDEN", _ECHO_FORBIDDEN_MESSAGE)
    return row


def _require_owned_practice(
    db: sqlite3.Connection, session_id: str, user_id: str
) -> dict[str, object]:
    """读取练习会话并校验归属：404 ``PRACTICE_SESSION_NOT_FOUND`` / 403 ``PRACTICE_FORBIDDEN``。"""
    row = repo.get_practice_session(db, session_id)
    if row is None:
        raise NotFoundError("PRACTICE_SESSION_NOT_FOUND", _PRACTICE_SESSION_NOT_FOUND_MESSAGE)
    if str(row["user_id"]) != user_id:
        raise ForbiddenError("PRACTICE_FORBIDDEN", _PRACTICE_FORBIDDEN_MESSAGE)
    return row


def _require_owned_grading(
    db: sqlite3.Connection, session_id: str, user_id: str
) -> dict[str, object]:
    """读取批阅会话并校验归属：404 ``GRADING_SESSION_NOT_FOUND`` / 403 ``GRADING_FORBIDDEN``。"""
    row = repo.get_grading_session(db, session_id)
    if row is None:
        raise NotFoundError("GRADING_SESSION_NOT_FOUND", _GRADING_SESSION_NOT_FOUND_MESSAGE)
    if str(row["user_id"]) != user_id:
        raise ForbiddenError("GRADING_FORBIDDEN", _GRADING_FORBIDDEN_MESSAGE)
    return row


def _require_owned_sheet(db: sqlite3.Connection, sheet_id: str, user_id: str) -> dict[str, object]:
    """读取选题单并校验归属。

    不存在 → 404 ``SELECTION_SHEET_NOT_FOUND``；非本人 → 403
    ``SELECTION_SHEET_FORBIDDEN``。
    """
    row = repo.get_selection_sheet(db, sheet_id)
    if row is None:
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    if str(row["user_id"]) != user_id:
        raise ForbiddenError("SELECTION_SHEET_FORBIDDEN", _SELECTION_SHEET_FORBIDDEN_MESSAGE)
    return row


# ===========================================================================
# 一、回响四阶（tag: echo）
# ===========================================================================


@router.post(
    "/echo/items",
    response_model=EchoItemUpsertOut,
    tags=["echo"],
    summary="加入回响（幂等）",
)
def add_echo_item(body: EchoItemCreate, db: Db, user: CurrentUser) -> EchoItemUpsertOut:
    """加入回响（200）：需 Bearer 登录；按当前账号隔离。

    幂等：同一账号同一题已有 active（未 ``dropped``）条目时返回已有条目
    （``created=false``），不重复建；否则新建 ``stage=1/status=pending`` 条目
    （``created=true``）并写一条 ``created`` 事件。题目不存在 → 404
    ``QUESTION_NOT_FOUND``。``source`` 默认 ``manual``（可选 ``practice``/``grading``）。
    """
    row, created = repo.create_or_get_echo_item(
        db, _uid(user), body.question_id, body.source.value, body.reason
    )
    return EchoItemUpsertOut(created=created, item=_echo_out(row))


@router.get(
    "/echo/items",
    response_model=EchoItemListOut,
    tags=["echo"],
    summary="列出当前账号的回响条目",
)
def list_echo_items(
    db: Db,
    user: CurrentUser,
    status: Annotated[
        EchoStatus | None, Query(description="按状态过滤（pending/doing/mastered/dropped）")
    ] = None,
    stage: Annotated[int | None, Query(ge=1, le=4, description="按阶段过滤（1..4）")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> EchoItemListOut:
    """列出当前账号自己的回响条目（200；``id`` 升序、游标分页，返回 ``total`` 全量计数）。

    只返回本人数据（其他账号含管理员的条目不可见）；可选 ``status``/``stage`` 精确过滤；
    ``total`` 为满足过滤条件的总条数（``COUNT(*)``，不受分页影响）；非法枚举或越界
    ``stage``/``limit`` → 422 ``VALIDATION_ERROR``。
    """
    rows, next_cursor, total = repo.list_echo_items(
        db,
        user_id=_uid(user),
        status=status.value if status is not None else None,
        stage=stage,
        limit=limit,
        cursor=cursor,
    )
    return EchoItemListOut(
        items=[_echo_out(row) for row in rows], next_cursor=next_cursor, total=total
    )


@router.get(
    "/echo/items/{item_id}",
    response_model=EchoItemOut,
    tags=["echo"],
    summary="获取回响条目",
)
def get_echo_item(item_id: str, db: Db, user: CurrentUser) -> EchoItemOut:
    """读取一条回响条目（200）：只能读自己的；不存在 404 ``ECHO_ITEM_NOT_FOUND``，
    属于其他账号 → 403 ``ECHO_FORBIDDEN``（不返回任何内容）。"""
    return _echo_out(_require_owned_echo(db, item_id, _uid(user)))


@router.patch(
    "/echo/items/{item_id}",
    response_model=EchoItemOut,
    tags=["echo"],
    summary="修改回响条目（status / 错因备注）",
)
def update_echo_item(item_id: str, body: EchoItemUpdate, db: Db, user: CurrentUser) -> EchoItemOut:
    """修改回响条目的 ``status``/``reason``（200）：只能改自己的。

    错误顺序：认证（401）→ 归属（404 ``ECHO_ITEM_NOT_FOUND`` / 403 ``ECHO_FORBIDDEN``）→
    空更新 400 ``EMPTY_UPDATE`` → 更新。``stage`` 不能经本接口修改（只能 ``advance``）。
    ``reason`` 显式 null 清空；把 ``dropped`` 恢复为 active 时若同题已有另一条 active
    条目 → 409 ``ECHO_CONFLICT``（整体回滚）。状态变化写回响事件。
    """
    user_id = _uid(user)
    _require_owned_echo(db, item_id, user_id)
    if not body.model_fields_set:
        raise _empty_update()
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    updated = repo.update_echo_item(db, item_id, user_id, patch)
    if updated is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_echo(db, item_id, user_id)
        raise NotFoundError("ECHO_ITEM_NOT_FOUND", _ECHO_ITEM_NOT_FOUND_MESSAGE)
    return _echo_out(updated)


@router.post(
    "/echo/items/{item_id}/advance",
    response_model=EchoItemOut,
    tags=["echo"],
    summary="推进一阶（通过 / 不通过）",
)
def advance_echo_item(
    item_id: str, body: EchoAdvanceRequest, db: Db, user: CurrentUser
) -> EchoItemOut:
    """推进一阶（200）：只能推进自己的 ``pending``/``doing`` 条目。

    ``passed=true``：通过 → ``stage+1``（stage 4 通过 → ``status=mastered``，stage 保持 4）；
    ``passed=false``：不通过 → 回落一阶 ``stage=max(1, stage-1)`` 且 ``status=doing``
    （stage 1 不通过保持 stage 1）。可选 ``note`` 提供时覆盖错因备注。``mastered``/
    ``dropped`` 条目不可推进 → 409 ``ECHO_NOT_ADVANCEABLE``（``details={"status"}``）。
    """
    user_id = _uid(user)
    _require_owned_echo(db, item_id, user_id)
    updated = repo.advance_echo_item(db, item_id, user_id, body.passed, body.note)
    if updated is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_echo(db, item_id, user_id)
        raise NotFoundError("ECHO_ITEM_NOT_FOUND", _ECHO_ITEM_NOT_FOUND_MESSAGE)
    return _echo_out(updated)


@router.get(
    "/echo/summary",
    response_model=EchoSummaryOut,
    tags=["echo"],
    summary="回响汇总（各 stage/status 计数）",
)
def get_echo_summary(db: Db, user: CurrentUser) -> EchoSummaryOut:
    """统计当前账号的回响分布（200）：供浮卡「回响待重做 N 题」。

    ``to_redo`` = ``pending + doing``（待重做）；``active`` = 未 ``dropped`` 条目数；
    ``by_stage`` 统计未 ``dropped`` 条目的 stage 1..4 分布（含 mastered）；``by_status``
    统计全部状态计数；``total`` 为全部条目数。
    """
    return EchoSummaryOut.model_validate(repo.echo_summary(db, _uid(user)))


# ===========================================================================
# 二、练习会话 / 热身小练（tag: practice）
# ===========================================================================


@router.post(
    "/practice/sessions",
    status_code=201,
    response_model=PracticeSessionOut,
    tags=["practice"],
    summary="创建练习会话",
)
def create_practice_session(
    body: PracticeSessionCreate, db: Db, user: CurrentUser
) -> PracticeSessionOut:
    """创建练习会话（201）：需 Bearer 登录；按当前账号隔离。

    - 未给 ``question_ids``：从 ``questions`` 表随机抽 ``count`` 道 ``status=approved`` 的题
      （``count`` 5..10，省略默认 5）；approved 题不足 → 409
      ``PRACTICE_INSUFFICIENT_QUESTIONS``（``details={"available", "requested"}``）。
    - 给了 ``question_ids``：去重保序（1..10 题，忽略 ``count``）；题目不存在 → 404
      ``QUESTION_NOT_FOUND``；未 approved → 422 ``PRACTICE_QUESTION_NOT_APPROVED``。
    - ``title`` 省略时按模式取默认标题（热身小练 / 回响练习 / 专注练习）。
    """
    if body.question_ids is not None and len(body.question_ids) == 0:
        raise UnprocessableError("VALIDATION_ERROR", "Validation error", {"field": "question_ids"})
    count = body.count if body.count is not None else repo.PRACTICE_DEFAULT_COUNT
    row = repo.create_practice_session(
        db,
        _uid(user),
        mode=body.mode.value,
        count=count,
        question_ids=body.question_ids,
        title=body.title,
    )
    return _practice_out(row)


@router.get(
    "/practice/sessions",
    response_model=PracticeSessionListOut,
    tags=["practice"],
    summary="列出当前账号的练习会话",
)
def list_practice_sessions(
    db: Db,
    user: CurrentUser,
    status: Annotated[
        PracticeSessionStatus | None, Query(description="按状态过滤（active/finished）")
    ] = None,
    mode: Annotated[
        PracticeMode | None, Query(description="按模式过滤（warmup/echo/focus）")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> PracticeSessionListOut:
    """列出当前账号自己的练习会话（200；``id`` 升序、游标分页）；只返回本人数据。

    ``total`` 为满足过滤条件的总条数（``COUNT(*)``，不受分页影响）。
    """
    rows, next_cursor, total = repo.list_practice_sessions(
        db,
        user_id=_uid(user),
        status=status.value if status is not None else None,
        mode=mode.value if mode is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return PracticeSessionListOut(
        items=[_practice_out(row) for row in rows], next_cursor=next_cursor, total=total
    )


@router.get(
    "/practice/sessions/{session_id}",
    response_model=PracticeSessionDetailOut,
    tags=["practice"],
    summary="获取练习会话详情（题目 + 作答）",
)
def get_practice_session(session_id: str, db: Db, user: CurrentUser) -> PracticeSessionDetailOut:
    """读取练习会话详情（200）：题目摘要（不含答案/解析）+ 已提交的作答（按提交顺序）。

    只能读自己的：不存在 404 ``PRACTICE_SESSION_NOT_FOUND``；非本人 403
    ``PRACTICE_FORBIDDEN``。
    """
    row = _require_owned_practice(db, session_id, _uid(user))
    return _practice_detail(db, row)


@router.post(
    "/practice/sessions/{session_id}/answers",
    response_model=PracticeAnswerOut,
    tags=["practice"],
    summary="提交一题作答",
)
def submit_practice_answer(
    session_id: str, body: PracticeAnswerCreate, db: Db, user: CurrentUser
) -> PracticeAnswerOut:
    """提交（或覆盖）一题作答（200）：只能操作自己的 active 会话。

    - 会话不存在 404 ``PRACTICE_SESSION_NOT_FOUND`` / 非本人 403 ``PRACTICE_FORBIDDEN``；
    - 已交卷 → 409 ``PRACTICE_SESSION_FINISHED``；
    - 题目不属于会话 → 422 ``PRACTICE_QUESTION_NOT_IN_SESSION``；
    - 自动判分：choice/fill_blank 按标准化比较得 ``is_correct=true/false``；
      solution/experiment（主观题）与对象作答不自动判分（``is_correct=null``）；
    - 同一题重复作答覆盖原答案并重新判分（``order`` 不变）；新题按提交顺序追加。
    """
    user_id = _uid(user)
    _require_owned_practice(db, session_id, user_id)
    row = repo.submit_practice_answer(db, session_id, user_id, body.question_id, body.answer)
    if row is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_practice(db, session_id, user_id)
        raise NotFoundError("PRACTICE_SESSION_NOT_FOUND", _PRACTICE_SESSION_NOT_FOUND_MESSAGE)
    return PracticeAnswerOut.model_validate(row)


@router.post(
    "/practice/sessions/{session_id}/finish",
    response_model=PracticeFinishOut,
    tags=["practice"],
    summary="交卷（汇总对错 / 得分 / 用时；幂等）",
)
def finish_practice_session(
    session_id: str,
    db: Db,
    user: CurrentUser,
    body: PracticeFinishRequest | None = None,
) -> PracticeFinishOut:
    """交卷（200）：只能交自己的会话；幂等（重复交卷返回同一份汇总与 ``finished_at``）。

    汇总：``total``/``answered``/``correct``/``wrong``/``pending``/``unanswered``；每题 1 分
    （``score``=正确数，``max_score``=总题数，``accuracy``=正确率）；``duration_seconds``
    为创建到交卷的整数秒。可选 body ``{"echo_wrong": true}``：首次交卷时把自动判错的题
    写入回响（``source="practice"``，按账号+题 active 幂等；主观题不写）。已交卷的会话
    再次交卷不再写回响。会话不存在 404 / 非本人 403。
    """
    user_id = _uid(user)
    _require_owned_practice(db, session_id, user_id)
    echo_wrong = bool(body.echo_wrong) if body is not None else False
    row = repo.finish_practice_session(db, session_id, user_id, echo_wrong)
    if row is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_practice(db, session_id, user_id)
        raise NotFoundError("PRACTICE_SESSION_NOT_FOUND", _PRACTICE_SESSION_NOT_FOUND_MESSAGE)
    _, answers = repo.get_practice_detail(db, row)
    summary = PracticeSummaryOut.model_validate(repo.build_practice_summary(row, answers))
    return PracticeFinishOut(summary=summary, session=_practice_detail(db, row))


# ===========================================================================
# 三、批阅台 / 阅笺（tag: grading）
# ===========================================================================


@router.post(
    "/grading/sessions",
    status_code=201,
    response_model=GradingSessionDetailOut,
    tags=["grading"],
    summary="创建批阅会话（按评分细则初始化采分点）",
)
def create_grading_session(
    body: GradingSessionCreate, db: Db, user: CurrentUser
) -> GradingSessionDetailOut:
    """创建批阅会话（201）：需 Bearer 登录；按当前账号隔离。

    - 题目不存在 → 404 ``QUESTION_NOT_FOUND``；``asset_id`` 不存在 → 404 ``ASSET_NOT_FOUND``；
    - 显式 ``rubric_id``：不存在 → 404 ``RUBRIC_NOT_FOUND``；绑定了其他题 → 422
      ``GRADING_RUBRIC_MISMATCH``；按其采分点初始化 ``pending`` 采分点；
    - 未给 ``rubric_id``：使用题目内联评分细则（``questions.rubric.scoring_points`` 非空）；
      内联采分点为空 → ``has_rubric=false``（无采分点、不给分，降级模式）；
    - 响应含 ``points``（按 rubric 采分点顺序）与 ``has_rubric``/``full_score``。
    """
    row = repo.create_grading_session(
        db,
        _uid(user),
        question_id=body.question_id,
        rubric_id=body.rubric_id,
        asset_id=body.asset_id,
        recognized_text=body.recognized_text,
    )
    points = repo.get_grading_points(db, str(row["id"]))
    return _grading_detail(row, points)


@router.get(
    "/grading/sessions",
    response_model=GradingSessionListOut,
    tags=["grading"],
    summary="列出当前账号的批阅会话",
)
def list_grading_sessions(
    db: Db,
    user: CurrentUser,
    status: Annotated[
        GradingSessionStatus | None, Query(description="按状态过滤（draft/finalized）")
    ] = None,
    question_id: Annotated[str | None, Query(description="按题目 ID 精确过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> GradingSessionListOut:
    """列出当前账号自己的批阅会话（200；``id`` 升序、游标分页）；只返回本人数据。

    ``total`` 为满足过滤条件的总条数（``COUNT(*)``，不受分页影响）。
    """
    rows, next_cursor, total = repo.list_grading_sessions(
        db,
        user_id=_uid(user),
        status=status.value if status is not None else None,
        question_id=question_id,
        limit=limit,
        cursor=cursor,
    )
    return GradingSessionListOut(
        items=[_grading_out(row) for row in rows], next_cursor=next_cursor, total=total
    )


@router.get(
    "/grading/sessions/{session_id}",
    response_model=GradingSessionDetailOut,
    tags=["grading"],
    summary="获取批阅会话详情（含采分点）",
)
def get_grading_session(session_id: str, db: Db, user: CurrentUser) -> GradingSessionDetailOut:
    """读取批阅会话详情（200，含采分点列表与阅笺摘要）：只能读自己的。

    不存在 404 ``GRADING_SESSION_NOT_FOUND``；非本人 403 ``GRADING_FORBIDDEN``。
    """
    row = _require_owned_grading(db, session_id, _uid(user))
    points = repo.get_grading_points(db, session_id)
    return _grading_detail(row, points)


@router.post(
    "/grading/sessions/{session_id}/points/{point_id}",
    response_model=GradingPointOut,
    tags=["grading"],
    summary="逐采分点人工定夺",
)
def judge_grading_point(
    session_id: str,
    point_id: str,
    body: GradingPointJudge,
    db: Db,
    user: CurrentUser,
) -> GradingPointOut:
    """逐采分点判定（200；只能人工提交，服务端不自动给分）。

    - ``status``：``hit``（得分）/ ``miss``（不得分）/ ``pending``（存疑待定夺）；
    - ``awarded_score``：0..max_score；0 → miss，>0 → hit；显式 null 等价于 pending；
    - ``is_pending``：``true`` 等价于 ``status="pending"``；``false`` 必须离开 pending
      （需配合 ``status`` 或 ``awarded_score``）；
    - ``note``/``basis``：备注与依据（显式 null 清空）。

    错误：会话不存在 404 ``GRADING_SESSION_NOT_FOUND`` / 非本人 403 ``GRADING_FORBIDDEN``；
    已定稿 409 ``GRADING_FINALIZED``；无 rubric 409 ``GRADING_NO_RUBRIC``；采分点不存在
    404 ``GRADING_POINT_NOT_FOUND``；hit 缺少得分 422 ``GRADING_AWARDED_REQUIRED``；
    其余非法组合 422 ``VALIDATION_ERROR``（``details.field``）；空 body 400
    ``EMPTY_UPDATE``。
    """
    user_id = _uid(user)
    _require_owned_grading(db, session_id, user_id)
    if not body.model_fields_set:
        raise _empty_update()
    fields = body.model_fields_set
    point = repo.judge_grading_point(
        db,
        session_id,
        user_id,
        point_id,
        requested_status=body.status.value if body.status is not None else None,
        is_pending=body.is_pending,
        awarded_provided="awarded_score" in fields,
        awarded_score=body.awarded_score,
        note=body.note,
        note_provided="note" in fields,
        basis=body.basis,
        basis_provided="basis" in fields,
    )
    if point is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_grading(db, session_id, user_id)
        raise NotFoundError("GRADING_SESSION_NOT_FOUND", _GRADING_SESSION_NOT_FOUND_MESSAGE)
    return GradingPointOut.model_validate(point)


@router.patch(
    "/grading/sessions/{session_id}",
    response_model=GradingSessionOut,
    tags=["grading"],
    summary="修改批阅草稿（识别文本 / 阅笺摘要）",
)
def update_grading_session(
    session_id: str, body: GradingSessionUpdate, db: Db, user: CurrentUser
) -> GradingSessionOut:
    """修改草稿批阅会话的 ``recognized_text``/``summary``（200）：只能改自己的草稿。

    ``recognized_text`` 显式 null 清空；``summary`` 为阅笺摘要对象（错因归类
    ``error_categories`` / 不规范处 ``nonstandard_points`` / 建议写法
    ``suggested_solution`` / 短评 ``comment``），整体替换、不可显式 null。空 body 400
    ``EMPTY_UPDATE``；已定稿 → 409 ``GRADING_FINALIZED``；不存在 404 / 非本人 403。
    """
    user_id = _uid(user)
    _require_owned_grading(db, session_id, user_id)
    if not body.model_fields_set:
        raise _empty_update()
    dumped: dict[str, object] = body.model_dump(mode="json")
    patch: dict[str, object] = {}
    if "recognized_text" in body.model_fields_set:
        patch["recognized_text"] = dumped["recognized_text"]
    if "summary" in body.model_fields_set:
        patch["summary"] = dumped["summary"]
    updated = repo.update_grading_session(db, session_id, user_id, patch)
    if updated is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_grading(db, session_id, user_id)
        raise NotFoundError("GRADING_SESSION_NOT_FOUND", _GRADING_SESSION_NOT_FOUND_MESSAGE)
    return _grading_out(updated)


@router.post(
    "/grading/sessions/{session_id}/finalize",
    response_model=GradingSessionDetailOut,
    tags=["grading"],
    summary="定稿阅笺（有 pending → 409）",
)
def finalize_grading_session(session_id: str, db: Db, user: CurrentUser) -> GradingSessionDetailOut:
    """定稿批阅会话（200；幂等：已定稿直接返回当前结果）：只能定稿自己的。

    - 仍有 ``pending`` 采分点 → 409 ``GRADING_PENDING_UNRESOLVED``
      （``details={"pending_point_ids": [...]}``），不改任何数据；
    - 有 rubric：``score`` = 各采分点得分之和，``full_score`` = 各采分点满分之和；
    - 无 rubric（``has_rubric=false``）：降级，不给分（``score=null``、``full_score=null``）；
    - 定稿后会话只读（PATCH/判定 → 409 ``GRADING_FINALIZED``），可写回回响。
    """
    user_id = _uid(user)
    _require_owned_grading(db, session_id, user_id)
    row = repo.finalize_grading_session(db, session_id, user_id)
    if row is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_grading(db, session_id, user_id)
        raise NotFoundError("GRADING_SESSION_NOT_FOUND", _GRADING_SESSION_NOT_FOUND_MESSAGE)
    points = repo.get_grading_points(db, session_id)
    return _grading_detail(row, points)


@router.post(
    "/grading/sessions/{session_id}/writeback",
    response_model=GradingWritebackOut,
    tags=["grading"],
    summary="写回回响（幂等）",
)
def writeback_grading_session(
    session_id: str,
    db: Db,
    user: CurrentUser,
    body: GradingWritebackRequest | None = None,
) -> GradingWritebackOut:
    """把已定稿的批阅会话写入回响（200；幂等）：只能写回自己的会话。

    - 未定稿 → 409 ``GRADING_NOT_FINALIZED``；
    - 首次写回：按账号+题 active 幂等“取或建”回响条目（``source="grading"``；``reason``
      省略时用摘要 ``error_categories`` 拼接，否则固定文案「批阅台回写」），记录
      ``echo_item_id``/``writeback_at``，返回 ``already_written=false``；
    - 重复写回：此前已写回且回响条目仍 active → 返回同一条目，``created=false``、
      ``already_written=true``，不重复建；若回响条目已被 ``dropped``，再次写回会重新
      建立 active 条目并更新关联；
    - 会话不存在 404 ``GRADING_SESSION_NOT_FOUND`` / 非本人 403 ``GRADING_FORBIDDEN``。
    """
    user_id = _uid(user)
    _require_owned_grading(db, session_id, user_id)
    reason = body.reason if body is not None else None
    result = repo.writeback_grading_session(db, session_id, user_id, reason)
    if result is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_grading(db, session_id, user_id)
        raise NotFoundError("GRADING_SESSION_NOT_FOUND", _GRADING_SESSION_NOT_FOUND_MESSAGE)
    item = result["echo_item"]
    if not isinstance(item, dict):  # pragma: no cover - 仓储固定返回行字典
        raise RuntimeError("回响条目格式非法")
    return GradingWritebackOut(
        session_id=session_id,
        echo_item_id=str(item["id"]),
        created=bool(result["created"]),
        already_written=bool(result["already_written"]),
        echo_item=_echo_out(item),
    )


# ===========================================================================
# 四、卷轴工坊：选题单 / 组卷（tag: selection-sheets）
# ===========================================================================


@router.post(
    "/selection-sheets",
    status_code=201,
    response_model=SelectionSheetOut,
    tags=["selection-sheets"],
    summary="创建选题单",
)
def create_selection_sheet(
    body: SelectionSheetCreate, db: Db, user: CurrentUser
) -> SelectionSheetOut:
    """创建选题单（201）：需 Bearer 登录；``title`` 省略默认「未命名选题单」。"""
    row = repo.create_selection_sheet(db, _uid(user), body.title)
    return _sheet_out(row)


@router.get(
    "/selection-sheets",
    response_model=SelectionSheetListOut,
    tags=["selection-sheets"],
    summary="列出当前账号的选题单",
)
def list_selection_sheets(
    db: Db,
    user: CurrentUser,
    status: Annotated[
        SelectionSheetStatus | None, Query(description="按状态过滤（draft/assembled/archived）")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> SelectionSheetListOut:
    """列出当前账号自己的选题单（200；``id`` 升序、游标分页）；只返回本人数据。

    ``total`` 为满足过滤条件的总条数（``COUNT(*)``，不受分页影响）。
    """
    rows, next_cursor, total = repo.list_selection_sheets(
        db,
        user_id=_uid(user),
        status=status.value if status is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return SelectionSheetListOut(
        items=[_sheet_out(row) for row in rows], next_cursor=next_cursor, total=total
    )


@router.get(
    "/selection-sheets/{sheet_id}",
    response_model=SelectionSheetDetailOut,
    tags=["selection-sheets"],
    summary="获取选题单详情（含条目与题目摘要）",
)
def get_selection_sheet(sheet_id: str, db: Db, user: CurrentUser) -> SelectionSheetDetailOut:
    """读取选题单详情（200）：条目按顺序（``order`` 1..n 连续），含题目摘要与分值估计。

    只能读自己的：不存在 404 ``SELECTION_SHEET_NOT_FOUND``；非本人 403
    ``SELECTION_SHEET_FORBIDDEN``。
    """
    row = _require_owned_sheet(db, sheet_id, _uid(user))
    return _sheet_detail(db, row)


@router.patch(
    "/selection-sheets/{sheet_id}",
    response_model=SelectionSheetOut,
    tags=["selection-sheets"],
    summary="修改选题单（标题 / 状态）",
)
def update_selection_sheet(
    sheet_id: str, body: SelectionSheetUpdate, db: Db, user: CurrentUser
) -> SelectionSheetOut:
    """修改选题单的 ``title``/``status``（200）：只能改自己的。

    空 body 400 ``EMPTY_UPDATE``；``title``/``status`` 显式 null → 422；不存在 404
    ``SELECTION_SHEET_NOT_FOUND`` / 非本人 403 ``SELECTION_SHEET_FORBIDDEN``。
    """
    user_id = _uid(user)
    _require_owned_sheet(db, sheet_id, user_id)
    if not body.model_fields_set:
        raise _empty_update()
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    updated = repo.update_selection_sheet(db, sheet_id, user_id, patch)
    if updated is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_sheet(db, sheet_id, user_id)
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    return _sheet_out(updated)


@router.delete(
    "/selection-sheets/{sheet_id}",
    status_code=204,
    tags=["selection-sheets"],
    summary="删除选题单（条目级联）",
)
def delete_selection_sheet(sheet_id: str, db: Db, user: CurrentUser) -> Response:
    """删除选题单（204，无响应体）：只能删自己的；条目由外键级联删除。

    不存在 404 ``SELECTION_SHEET_NOT_FOUND``；非本人 403 ``SELECTION_SHEET_FORBIDDEN``
    且不删除任何数据。不影响题库中的题目。
    """
    user_id = _uid(user)
    _require_owned_sheet(db, sheet_id, user_id)
    if not repo.delete_selection_sheet(db, sheet_id, user_id):  # pragma: no cover - 并发兜底
        _require_owned_sheet(db, sheet_id, user_id)
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    return Response(status_code=204)


@router.post(
    "/selection-sheets/{sheet_id}/items",
    response_model=SelectionSheetDetailOut,
    tags=["selection-sheets"],
    summary="向选题单加入题目（幂等）",
)
def add_selection_sheet_item(
    sheet_id: str, body: SelectionSheetItemAdd, db: Db, user: CurrentUser
) -> SelectionSheetDetailOut:
    """向选题单加入题目（200，返回最新详情）：只能操作自己的选题单。

    - 题目不存在 → 404 ``QUESTION_NOT_FOUND``；
    - 同一题重复加入幂等（返回已有条目，不改顺序）；
    - ``order`` 省略追加到末尾；给出时插入到该位置（钳制到 1..n+1，其余条目后移）；
    - 选题单不存在 404 ``SELECTION_SHEET_NOT_FOUND`` / 非本人 403
      ``SELECTION_SHEET_FORBIDDEN``。
    """
    user_id = _uid(user)
    _require_owned_sheet(db, sheet_id, user_id)
    result = repo.add_selection_sheet_item(db, sheet_id, user_id, body.question_id, body.order)
    if result is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_sheet(db, sheet_id, user_id)
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    sheet = repo.get_selection_sheet(db, sheet_id)
    if sheet is None:  # pragma: no cover - 同一连接刚写入
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    return _sheet_detail(db, sheet)


@router.delete(
    "/selection-sheets/{sheet_id}/items/{question_id}",
    status_code=204,
    tags=["selection-sheets"],
    summary="从选题单移除题目（后续顺序压缩）",
)
def remove_selection_sheet_item(
    sheet_id: str, question_id: str, db: Db, user: CurrentUser
) -> Response:
    """从选题单移除题目（204）：只能操作自己的选题单；其后条目 ``order`` 各减 1（保持连续）。

    选题单不存在 404 ``SELECTION_SHEET_NOT_FOUND`` / 非本人 403
    ``SELECTION_SHEET_FORBIDDEN``；条目不存在 404 ``SELECTION_ITEM_NOT_FOUND``。
    """
    user_id = _uid(user)
    _require_owned_sheet(db, sheet_id, user_id)
    result = repo.remove_selection_sheet_item(db, sheet_id, user_id, question_id)
    if result is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_sheet(db, sheet_id, user_id)
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    if not result:
        raise NotFoundError("SELECTION_ITEM_NOT_FOUND", _SELECTION_ITEM_NOT_FOUND_MESSAGE)
    return Response(status_code=204)


@router.post(
    "/selection-sheets/{sheet_id}/assemble",
    response_model=SelectionAssembleOut,
    tags=["selection-sheets"],
    summary="组卷（只读：分组 + 题量 + 总分估计）",
)
def assemble_selection_sheet(sheet_id: str, db: Db, user: CurrentUser) -> SelectionAssembleOut:
    """组卷（200，只读、不落新表、不改选题单状态）：只能组自己的选题单。

    返回卷子结构：``questions``（按选题单顺序，每题含分值估计）、``question_count``、
    ``estimated_total_score``，以及三种分组 ``groups.by_knowledge_point`` /
    ``groups.by_question_type`` / ``groups.by_difficulty``（每组含 ``key``/``label``/
    ``question_ids``/``count``/``estimated_score``，按 key 升序）。同一题可属于多个
    知识点/题型，故各组题量之和可大于总题量；无知识点/题型的题归入 ``unclassified``
    （未分类）。分值估计：优先题目内联细则总分（>0），否则按题型默认（选择/填空 5、
    解答/实验 10）。空选题单返回 0 题与空分组。

    选题单不存在 404 ``SELECTION_SHEET_NOT_FOUND``；非本人 403
    ``SELECTION_SHEET_FORBIDDEN``。
    """
    user_id = _uid(user)
    _require_owned_sheet(db, sheet_id, user_id)
    result = repo.assemble_selection_sheet(db, sheet_id, user_id)
    if result is None:  # pragma: no cover - 并发删除/归属变化兜底
        _require_owned_sheet(db, sheet_id, user_id)
        raise NotFoundError("SELECTION_SHEET_NOT_FOUND", _SELECTION_SHEET_NOT_FOUND_MESSAGE)
    return SelectionAssembleOut.model_validate(result)


# ===========================================================================
# 五、新题型落库（tag: new-question-types；读公开 + 可选 Bearer，写 Bearer）
# ===========================================================================


@router.get(
    "/new-question-types",
    response_model=NewQuestionTypeListOut,
    tags=["new-question-types"],
    summary="列出新题型（公开只读）",
)
def list_new_question_types(
    db: Db,
    viewer: OptionalUser,
    status: Annotated[ContentStatus | None, Query(description="按审核状态过滤（6 项枚举）")] = None,
    chapter: Annotated[
        str | None, Query(max_length=100, description="按章节精确过滤（如 ch1/ch2）")
    ] = None,
    category: Annotated[
        str | None, Query(max_length=100, description="按分类精确过滤（如 新情境/建模）")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> NewQuestionTypeListOut:
    """列出新题型（200，公开只读，可选 Bearer 会话）：``id`` 升序、游标分页。

    可见性（只读，不修改任何数据）：

    - 匿名：只返回审核通过类状态（``approved``/``approved_with_changes``）；草稿、待审、
      驳回、下架不可见；
    - 已登录的非管理员：公开状态 + 本人创建的条目（含草稿/待审/驳回/下架）；
    - 管理员：全部状态（供审核/维护使用）。

    可选精确过滤 ``status``（6 项审核状态）、``chapter``、``category``，与可见性取交集
    （匿名查 ``draft`` 得到空列表）；``total`` 为当前身份可见且满足过滤条件的总条数
    （``COUNT(*)``，不受 ``cursor``/``limit`` 影响）。非法枚举或越界 ``limit`` → 422
    ``VALIDATION_ERROR``。
    """
    include_all, viewer_id = _nqt_scope(viewer)
    rows, next_cursor, total = repo.list_new_question_types(
        db,
        status=status.value if status is not None else None,
        chapter=chapter,
        category=category,
        limit=limit,
        cursor=cursor,
        include_all=include_all,
        viewer_id=viewer_id,
    )
    return NewQuestionTypeListOut(
        items=[_nqt_out(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get(
    "/new-question-types/{nqt_id}",
    response_model=NewQuestionTypeOut,
    tags=["new-question-types"],
    summary="获取新题型（公开只读）",
)
def get_new_question_type(nqt_id: str, db: Db, viewer: OptionalUser) -> NewQuestionTypeOut:
    """按 ID 获取新题型（200，公开只读，可选 Bearer 会话）。

    审核通过类状态（``approved``/``approved_with_changes``）任何人可读；非公开状态
    （草稿/待审/驳回/下架）仅创建者本人与管理员可读。不存在与当前身份不可见统一返回
    404 ``NEW_QUESTION_TYPE_NOT_FOUND``（不泄露草稿是否存在）。
    """
    row = repo.get_new_question_type(db, nqt_id)
    include_all, viewer_id = _nqt_scope(viewer)
    if row is None or not _nqt_visible(row, include_all, viewer_id):
        raise NotFoundError("NEW_QUESTION_TYPE_NOT_FOUND", _NEW_QUESTION_TYPE_NOT_FOUND_MESSAGE)
    return _nqt_out(row)


@router.post(
    "/new-question-types",
    status_code=201,
    response_model=NewQuestionTypeOut,
    tags=["new-question-types"],
    summary="创建新题型草稿",
)
def create_new_question_type(
    body: NewQuestionTypeCreate, db: Db, user: CurrentUser
) -> NewQuestionTypeOut:
    """创建新题型草稿（201）：需 Bearer 登录（member/admin 均可）。

    新行固定 ``status="draft"``、``version=1``，``id`` 由服务端生成（``nqt_`` + uuid4 hex），
    同事务写审计（``audit_logs.target_type="new_question_type"``、``action="create_new_question_type"``）。
    ``status`` 不能由本接口设置（请求体带 status → 422）；状态流转只经把关台（待扩展）。
    ``source_question_ids`` 至少 1 个且每项必须是已存在、已 ``approved`` 的题；
    ``related_question_type_ids`` 每项必须是已存在、已 ``approved`` 的题型卡；违反 → 422
    ``VALIDATION_ERROR``（``details.field`` 指明字段），不写任何数据。
    """
    row = repo.create_new_question_type(db, body.model_dump(mode="json"), _uid(user))
    return _nqt_out(row)


@router.patch(
    "/new-question-types/{nqt_id}",
    response_model=NewQuestionTypeOut,
    tags=["new-question-types"],
    summary="部分更新新题型草稿",
)
def update_new_question_type(
    nqt_id: str, body: NewQuestionTypeUpdate, db: Db, user: CurrentUser
) -> NewQuestionTypeOut:
    """部分更新新题型（200）：需 Bearer 登录；只有显式提供的字段被替换。

    仅创建者本人（``created_by``）或管理员可改：其他已登录用户 → 403 ``FORBIDDEN``
    （不泄露草稿/驳回条目的存在性细节以外的信息；与详情可见性口径一致：创建者与管理员
    可见非公开状态，其他登录用户仅见公开状态——对公开状态条目同样不可改）。

    错误顺序：先查存在性（404 ``NEW_QUESTION_TYPE_NOT_FOUND``）→ 所有权（403
    ``FORBIDDEN``）→ 空更新（400 ``EMPTY_UPDATE``）→ 在单个写事务内重新读取当前行并
    检查状态（仅 ``draft``/``rejected``
    可改；其余 → 409 ``CONTENT_NOT_EDITABLE``，``details={"target_type":
    "new_question_type", "status": status}``）→ 合并 patch、校验引用 → ``version+1``、
    刷新 ``updated_at``、写审计 ``action="update_new_question_type"`` 并回读。显式 null 仅
    ``chapter``/``category`` 允许（清空）；``status``/``version`` 等服务端字段为未知字段
    （422）。
    """
    existing = repo.get_new_question_type(db, nqt_id)
    if existing is None:
        raise NotFoundError("NEW_QUESTION_TYPE_NOT_FOUND", _NEW_QUESTION_TYPE_NOT_FOUND_MESSAGE)
    actor_id = _uid(user)
    if str(existing.get("created_by")) != actor_id and user.get("role") != "admin":
        raise ForbiddenError("FORBIDDEN", "Only the creator or an administrator can modify it")
    if not body.model_fields_set:
        raise _empty_update()
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    updated = repo.update_new_question_type(db, nqt_id, patch, actor_id)
    if updated is None:  # pragma: no cover - 事务内再次确认存在性；并发删除兜底
        raise NotFoundError("NEW_QUESTION_TYPE_NOT_FOUND", _NEW_QUESTION_TYPE_NOT_FOUND_MESSAGE)
    return _nqt_out(updated)


__all__ = ["router"]
