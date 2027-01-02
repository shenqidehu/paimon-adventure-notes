"""S3-01-A 个人笔记与版本历史 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST   /notes                                       201  创建个人笔记（自动写首个版本）
    GET    /notes                                       200  列出当前账号的笔记（过滤 + 游标分页）
    GET    /notes/{note_id}                             200 / 403 / 404
    PATCH  /notes/{note_id}                             200  修改（人工/AI 来源 + 草稿/确认语义）
    DELETE /notes/{note_id}                             204  删除（版本历史级联删除）
    GET    /notes/{note_id}/versions                    200  历史版本列表（version 降序）
    GET    /notes/{note_id}/versions/{version}          200  读取指定历史版本
    POST   /notes/{note_id}/versions/{version}/restore  200  恢复到指定历史版本（作为新版本）

所有路由都要求 ``Authorization: Bearer <token>``（:func:`app.deps.get_current_user`）：
缺失/无效凭证 → 401 ``UNAUTHENTICATED``。笔记按账号隔离，只能读写自己的笔记：访问、
修改、删除、查看历史或恢复他人笔记 → 403 ``NOTE_FORBIDDEN``（管理员也没有读他人笔记
原文的特权）；笔记不存在 → 404 ``NOTE_NOT_FOUND``；历史版本不存在 → 404
``NOTE_VERSION_NOT_FOUND``；关联的知识节点不存在 → 404 ``KNOWLEDGE_NODE_NOT_FOUND``。

个人数据边界
------------
- 本模块只写个人数据（``notes`` / ``note_versions``），不写总库、不修改
  ``knowledge_nodes`` 等公开内容；``node_id`` 只做只读存在性校验（节点删除时由外键
  ``ON DELETE SET NULL`` 解除关联，不删除笔记）。
- 修改来源：请求体 ``source`` 表示本次写入来源（``manual`` 用户本人 / ``ai`` AI 写入），
  未提供 ``source`` 的 PATCH 视为用户本人修改。每次成功写入都记录在版本快照的
  ``source`` 与 ``operation``（``create``/``update``/``ai_edit``/``confirm``/``restore``）中。
- 草稿/确认语义：AI 写入只能落草稿——``source="ai"`` 且显式要求 ``status="confirmed"``
  → 422 ``AI_DRAFT_CONFIRM_REQUIRED``；AI 修改（``source="ai"``）时 ``status`` 自动
  降级回 ``draft``，需用户本人再次确认（PATCH ``{"status": "confirmed"}``，不传
  ``source`` 或传 ``manual``）才变为 ``confirmed``。
- 错误响应统一 ``{"error": {"code", "message", "details"}}``；本模块不写日志，也不把
  笔记正文、标题、令牌或内部路径放进响应或异常消息。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from app.deps import get_current_user, get_db
from app.errors import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
)
from app.repositories import knowledge as knowledge_repo
from app.repositories import s3_notes as repo
from app.schemas.s3_notes import (
    NoteCreate,
    NoteListOut,
    NoteOut,
    NoteSource,
    NoteStatus,
    NoteUpdate,
    NoteVersionListOut,
    NoteVersionOut,
)

router = APIRouter(tags=["notes"])

_NOTE_NOT_FOUND_MESSAGE = "Note not found"
_NOTE_FORBIDDEN_MESSAGE = "You can only access your own notes"
_NOTE_VERSION_NOT_FOUND_MESSAGE = "Note version not found"
_NODE_NOT_FOUND_MESSAGE = "Knowledge node not found"
_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"
_AI_DRAFT_CONFIRM_REQUIRED_MESSAGE = "AI edits must remain drafts until confirmed by the owner"

#: 对外输出字段（裁剪掉 owner_id 等账号内部标识）。
_NOTE_OUT_FIELDS: tuple[str, ...] = tuple(NoteOut.model_fields)
_NOTE_VERSION_OUT_FIELDS: tuple[str, ...] = tuple(NoteVersionOut.model_fields)


def _current_user_id(user: dict[str, object]) -> str:
    """取当前登录用户的 ``users.id``（Bearer 会话解析结果）。"""
    return str(user["id"])


def _note_out(row: dict[str, object]) -> NoteOut:
    """把笔记行裁剪为 ``NoteOut``（不含 ``owner_id``）。"""
    return NoteOut.model_validate({field: row[field] for field in _NOTE_OUT_FIELDS})


def _version_out(row: dict[str, object]) -> NoteVersionOut:
    """把版本行裁剪为 ``NoteVersionOut``（不含 ``owner_id``）。"""
    return NoteVersionOut.model_validate({field: row[field] for field in _NOTE_VERSION_OUT_FIELDS})


def _require_owned_note(db: sqlite3.Connection, note_id: str, user_id: str) -> dict[str, object]:
    """读取笔记并校验归属：不存在 404 ``NOTE_NOT_FOUND``；非本人 403 ``NOTE_FORBIDDEN``。"""
    row = repo.get_note(db, note_id)
    if row is None:
        raise NotFoundError("NOTE_NOT_FOUND", _NOTE_NOT_FOUND_MESSAGE)
    if str(row["owner_id"]) != user_id:
        raise ForbiddenError("NOTE_FORBIDDEN", _NOTE_FORBIDDEN_MESSAGE)
    return row


def _ensure_node_exists(conn: sqlite3.Connection, node_id: object) -> None:
    """只读校验关联的知识节点存在；None 表示不关联，直接通过。"""
    if node_id is None:
        return
    if not knowledge_repo.node_exists(conn, str(node_id)):
        raise NotFoundError("KNOWLEDGE_NODE_NOT_FOUND", _NODE_NOT_FOUND_MESSAGE)


def _check_create_node(conn: sqlite3.Connection, data: dict[str, object]) -> None:
    """创建笔记前的写事务内校验：非空 ``node_id`` 必须指向已存在的知识节点。"""
    _ensure_node_exists(conn, data.get("node_id"))


def _derive_patch(existing: dict[str, object], body: NoteUpdate) -> tuple[dict[str, object], str]:
    """由当前行与 PATCH 请求体推导最终更新字段与版本 ``operation``（纯计算）。

    规则（来源与草稿/确认语义）::

        effective_source = 本次请求的 source（未提供视为 manual，即用户本人修改）
        effective_status:
            source == "ai"  → 显式要求 confirmed 则 422 AI_DRAFT_CONFIRM_REQUIRED；
                              否则一律 draft（AI 修改已确认笔记会降级回草稿）
            source == manual → 请求的 status（未提供则保持当前 status）

        operation:
            标题或正文有变化 → ai_edit（本次来源 ai）/ update（本次来源 manual）
            仅状态变为 confirmed → confirm
            仅状态变为 draft 或其他（如仅改 node_id / 值无变化）→ ai_edit / update

    返回 ``(final_patch, operation)``：``final_patch`` 含请求提供的字段以及推导后的
    ``source``/``status``（总是写入，记录最后修改来源与最终状态）。
    """
    provided: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    requested_source = provided.get("source")
    effective_source = str(requested_source) if requested_source is not None else "manual"
    requested_status = provided.get("status")
    if effective_source == "ai":
        if requested_status == "confirmed":
            raise UnprocessableError(
                "AI_DRAFT_CONFIRM_REQUIRED", _AI_DRAFT_CONFIRM_REQUIRED_MESSAGE
            )
        effective_status = "draft"
    elif requested_status is not None:
        effective_status = str(requested_status)
    else:
        effective_status = str(existing["status"])

    final_patch: dict[str, object] = dict(provided)
    final_patch["source"] = effective_source
    final_patch["status"] = effective_status

    content_changed = ("title" in final_patch and final_patch["title"] != existing["title"]) or (
        "content" in final_patch and final_patch["content"] != existing["content"]
    )
    status_changed = effective_status != str(existing["status"])
    if content_changed:
        operation = "ai_edit" if effective_source == "ai" else "update"
    elif status_changed and effective_status == "confirmed":
        operation = "confirm"
    elif status_changed and effective_status == "draft":
        operation = "update"
    else:
        operation = "ai_edit" if effective_source == "ai" else "update"
    return final_patch, operation


@router.post("/notes", status_code=201, response_model=NoteOut, summary="创建个人笔记")
def create_note(
    body: NoteCreate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> NoteOut:
    """创建个人笔记（201），自动写入 ``version=1`` 的首个版本快照。

    需要 Bearer 会话（缺失/无效 → 401 ``UNAUTHENTICATED``）；笔记归属当前登录账号。
    默认 ``source="manual"``、``status="draft"``、``node_id=None``、``title=None``。
    ``source="ai"`` 且 ``status="confirmed"`` → 422 ``AI_DRAFT_CONFIRM_REQUIRED``（AI
    只能写草稿）；``node_id`` 非空但节点不存在 → 404 ``KNOWLEDGE_NODE_NOT_FOUND`` 且
    不写入任何数据。响应不含 ``owner_id``，也不回显令牌或内部路径。
    """
    payload: dict[str, object] = body.model_dump(mode="json")
    if payload["source"] == NoteSource.AI.value and payload["status"] == NoteStatus.CONFIRMED.value:
        raise UnprocessableError("AI_DRAFT_CONFIRM_REQUIRED", _AI_DRAFT_CONFIRM_REQUIRED_MESSAGE)
    row = repo.create_note_checked(db, _current_user_id(user), payload, _check_create_node)
    return _note_out(row)


@router.get("/notes", response_model=NoteListOut, summary="列出当前账号的个人笔记")
def list_notes(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
    node_id: Annotated[str | None, Query(description="按关联知识节点 ID 精确过滤")] = None,
    status: Annotated[NoteStatus | None, Query(description="按状态过滤（draft/confirmed）")] = None,
    source: Annotated[
        NoteSource | None, Query(description="按最后修改来源过滤（manual/ai）")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> NoteListOut:
    """列出当前登录账号自己的笔记（只返回本人数据；``id`` 升序、游标分页）。

    需要 Bearer 会话；其他账号（含管理员）的笔记不会出现在结果中。可选过滤：
    ``node_id``（精确）、``status``（``draft``/``confirmed``）、``source``（``manual``/``ai``）；
    非法枚举或越界 ``limit`` → 422 ``VALIDATION_ERROR``。
    """
    rows, next_cursor, total = repo.list_notes(
        db,
        owner_id=_current_user_id(user),
        node_id=node_id,
        status=status.value if status is not None else None,
        source=source.value if source is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return NoteListOut(items=[_note_out(row) for row in rows], next_cursor=next_cursor, total=total)


@router.get("/notes/{note_id}", response_model=NoteOut, summary="获取个人笔记")
def get_note(
    note_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> NoteOut:
    """读取一条个人笔记（200）：只能读自己的笔记。

    需要 Bearer 会话；笔记不存在 → 404 ``NOTE_NOT_FOUND``；属于其他账号（包括管理员
    读 member 的笔记）→ 403 ``NOTE_FORBIDDEN``，不返回任何笔记内容。
    """
    return _note_out(_require_owned_note(db, note_id, _current_user_id(user)))


@router.patch("/notes/{note_id}", response_model=NoteOut, summary="修改个人笔记（AI 草稿语义）")
def update_note(
    note_id: str,
    body: NoteUpdate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> NoteOut:
    """修改个人笔记（200）：只有提供的字段被修改，``version`` 自增并追加一个版本快照。

    错误顺序：认证（401）→ 归属（不存在 404 ``NOTE_NOT_FOUND`` / 非本人 403
    ``NOTE_FORBIDDEN``）→ 空更新 400 ``EMPTY_UPDATE`` → 来源/草稿语义（AI 显式要求
    ``confirmed`` → 422 ``AI_DRAFT_CONFIRM_REQUIRED``）→ 在单个写事务内校验新
    ``node_id`` 存在（否则 404 ``KNOWLEDGE_NODE_NOT_FOUND``，整体回滚）并更新。

    语义：不传 ``source`` 视为用户本人修改（``source`` 记为 ``manual``）；传
    ``source="ai"`` 表示 AI 修改，``status`` 自动落回 ``draft``（即使此前已确认）；
    PATCH ``{"status": "confirmed"}``（不传 ``source``）即用户确认草稿，版本 ``operation``
    记为 ``confirm``。``title: null`` 清空标题，``node_id: null`` 解除节点关联；不可空
    字段显式 null 或未知字段（``id``/``owner_id``/``version`` 等）→ 422。
    """
    user_id = _current_user_id(user)
    existing = _require_owned_note(db, note_id, user_id)
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    final_patch, operation = _derive_patch(existing, body)
    patch_keys = set(final_patch)

    def _check(conn: sqlite3.Connection, merged: dict[str, object]) -> None:
        if "node_id" in patch_keys:
            _ensure_node_exists(conn, merged.get("node_id"))

    updated = repo.update_note_checked(db, note_id, user_id, final_patch, operation, _check)
    if updated is None:
        # 并发删除或归属变化：按最新状态重新判定（不存在 404 / 非本人 403）。
        _require_owned_note(db, note_id, user_id)
        raise NotFoundError("NOTE_NOT_FOUND", _NOTE_NOT_FOUND_MESSAGE)
    return _note_out(updated)


@router.delete("/notes/{note_id}", status_code=204, summary="删除个人笔记")
def delete_note(
    note_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> Response:
    """删除个人笔记（204，无响应体）：只能删自己的笔记，历史版本由外键级联删除。

    需要 Bearer 会话；笔记不存在 → 404 ``NOTE_NOT_FOUND``；属于其他账号 → 403
    ``NOTE_FORBIDDEN`` 且不删除任何数据。删除笔记不影响其关联的知识节点或总库内容。
    """
    user_id = _current_user_id(user)
    _require_owned_note(db, note_id, user_id)
    if not repo.delete_note(db, note_id, user_id):
        _require_owned_note(db, note_id, user_id)
        raise NotFoundError("NOTE_NOT_FOUND", _NOTE_NOT_FOUND_MESSAGE)
    return Response(status_code=204)


@router.get(
    "/notes/{note_id}/versions",
    response_model=NoteVersionListOut,
    summary="列出笔记历史版本",
)
def list_note_versions(
    note_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        int | None, Query(ge=1, description="上一页返回的 next_cursor（版本号）")
    ] = None,
) -> NoteVersionListOut:
    """列出一条笔记的历史版本（200）：``version`` 降序（最新在前）、游标分页。

    需要 Bearer 会话；笔记不存在 → 404 ``NOTE_NOT_FOUND``；非本人 → 403
    ``NOTE_FORBIDDEN``。``cursor`` 为上一页返回的 ``next_cursor``（版本号，整数 ≥1）；
    非法值（非整数、0、负数）→ 422 ``VALIDATION_ERROR``。每个版本含完整快照
    （``title``/``content``/``source``/``status``/``operation``/``created_at``）。
    """
    _require_owned_note(db, note_id, _current_user_id(user))
    rows, next_cursor, total = repo.list_note_versions(db, note_id, limit=limit, cursor=cursor)
    return NoteVersionListOut(
        items=[_version_out(row) for row in rows], next_cursor=next_cursor, total=total
    )


@router.get(
    "/notes/{note_id}/versions/{version}",
    response_model=NoteVersionOut,
    summary="读取笔记历史版本",
)
def get_note_version(
    note_id: str,
    version: Annotated[int, Path(ge=1, description="历史版本号（从 1 起）")],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> NoteVersionOut:
    """读取一条笔记的指定历史版本快照（200，只读）。

    需要 Bearer 会话；笔记不存在 → 404 ``NOTE_NOT_FOUND``；非本人 → 403
    ``NOTE_FORBIDDEN``；版本不存在 → 404 ``NOTE_VERSION_NOT_FOUND``；``version`` 非
    正整数（0、负数、非整数）→ 422 ``VALIDATION_ERROR``。
    """
    _require_owned_note(db, note_id, _current_user_id(user))
    row = repo.get_note_version(db, note_id, version)
    if row is None:
        raise NotFoundError("NOTE_VERSION_NOT_FOUND", _NOTE_VERSION_NOT_FOUND_MESSAGE)
    return _version_out(row)


@router.post(
    "/notes/{note_id}/versions/{version}/restore",
    response_model=NoteOut,
    summary="恢复笔记到历史版本",
)
def restore_note_version(
    note_id: str,
    version: Annotated[int, Path(ge=1, description="要恢复到的历史版本号（从 1 起）")],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> NoteOut:
    """把笔记恢复到指定历史版本（200）：作为新版本写入，不删除任何历史。

    需要 Bearer 会话；笔记不存在 → 404 ``NOTE_NOT_FOUND``；非本人 → 403
    ``NOTE_FORBIDDEN``；目标版本不存在 → 404 ``NOTE_VERSION_NOT_FOUND``。恢复后
    ``title``/``content``/``source``/``status`` 取目标版本快照，``version`` 在当前
    基础上 +1、``updated_at`` 刷新，并追加一条 ``operation="restore"`` 的完整快照；
    ``node_id``（节点关联）保持不变。
    """
    user_id = _current_user_id(user)
    _require_owned_note(db, note_id, user_id)
    if repo.get_note_version(db, note_id, version) is None:
        raise NotFoundError("NOTE_VERSION_NOT_FOUND", _NOTE_VERSION_NOT_FOUND_MESSAGE)
    restored = repo.restore_note_version(db, note_id, user_id, version)
    if restored is None:
        # 并发删除/归属变化/版本消失：按最新状态重新判定。
        _require_owned_note(db, note_id, user_id)
        raise NotFoundError("NOTE_VERSION_NOT_FOUND", _NOTE_VERSION_NOT_FOUND_MESSAGE)
    return _note_out(restored)


__all__ = ["router"]
