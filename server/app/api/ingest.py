"""录入管线与资产 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、Content-Type/长度检查、请求体模型校验与响应模型转换；SQL、事务、
状态流转、内容寻址存储读取与 ``IntegrityError`` 兜底转译在
:mod:`app.repositories.ingest` 与 :mod:`app.storage` 中完成。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST /assets                              201/200  raw body 上传资产（Bearer）
    GET  /assets/{asset_id}                   200/404  资产元数据（公开）
    GET  /assets/{asset_id}/content           200/404/500 资产原始字节（公开）
    GET  /figures/{figure_id}                 200/404  题目图像元数据（公开）
    POST /ingest/batches                      201      创建批次（Bearer）
    GET  /ingest/batches                      200      批次列表（公开，过滤 + 游标分页）
    GET  /ingest/batches/{batch_id}           200/404  批次详情（公开）
    POST /ingest/batches/{batch_id}/pages     201      新增页面（Bearer）
    GET  /ingest/pages/{page_id}              200/404  页面详情（公开）
    POST /ingest/pages/{page_id}/recognize    200      同步识别（Bearer）
    POST /ingest/batches/{batch_id}/items     201      手动录入草稿条目（Bearer）
    GET  /ingest/items/{item_id}              200/404  条目详情（公开）
    PATCH /ingest/items/{item_id}             200      人工校对/打标（Bearer）
    POST /ingest/items/{item_id}/submit       200      提交审核（Bearer）

写路由一律要求 ``Authorization: Bearer <token>``（:func:`app.deps.get_current_user`），
缺失/无效凭证 401 ``UNAUTHENTICATED``；读路由公开。上传用 raw body（不使用 multipart），
``Content-Type`` 白名单 ``image/jpeg``/``image/png``/``image/webp``/``application/pdf``
（其余 415 ``UNSUPPORTED_MEDIA_TYPE``）；空 body 422 ``EMPTY_UPLOAD``；先看
``Content-Length`` 再读 body，最终以实际长度为准，超过 ``settings.max_upload_bytes``
返回 413 ``PAYLOAD_TOO_LARGE``。错误响应统一为 ``{"error": {"code", "message", "details"}}``，
不泄漏内部路径、SQL、堆栈或用户输入原文。
"""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.db import apply_migrations, connect
from app.deps import get_current_user, get_db
from app.errors import AppError, BadRequestError, NotFoundError, UnprocessableError
from app.repositories import ingest as repo
from app.schemas.ingest import (
    ALLOWED_MEDIA_TYPES,
    AssetKind,
    AssetOut,
    BatchCreate,
    BatchDetailOut,
    BatchListOut,
    BatchOut,
    BatchStatus,
    FigureOut,
    ItemCreate,
    ItemOut,
    ItemSubmitOut,
    ItemUpdate,
    PageCreate,
    PageOut,
    RecognizeOut,
    RecognizeRequest,
)
from app.schemas.questions import QuestionSubject
from app.storage import ContentAddressedStore

router = APIRouter(tags=["ingest"])


class PayloadTooLargeError(AppError):
    """413：上传体超过 ``settings.max_upload_bytes``。"""

    status_code: int = 413


class UnsupportedMediaTypeError(AppError):
    """415：上传的 ``Content-Type`` 不在白名单内（含缺失）。"""

    status_code: int = 415


#: ``original_filename`` 记录时的最大字符数（超出截断）。
ORIGINAL_FILENAME_MAX_LENGTH: int = 200

_ASSET_NOT_FOUND_MESSAGE = "Asset not found"
_ASSET_CORRUPTED_MESSAGE = "Asset content is corrupted"
_FIGURE_NOT_FOUND_MESSAGE = "Figure not found"
_BATCH_NOT_FOUND_MESSAGE = "Ingest batch not found"
_ITEM_NOT_FOUND_MESSAGE = "Ingest item not found"
_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"
_UNSUPPORTED_MEDIA_TYPE_MESSAGE = "Unsupported media type"
_PAYLOAD_TOO_LARGE_MESSAGE = "Payload too large"
_EMPTY_UPLOAD_MESSAGE = "Empty upload"


def _settings(request: Request) -> Settings:
    """取当前应用的 ``Settings``（由 ``create_app()`` 绑定）；缺失时抛 ``RuntimeError``。"""
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise RuntimeError("服务端配置尚未初始化")
    return settings


def _asset_not_found() -> NotFoundError:
    """构造统一的资产 404 异常（``details={}``，不回显请求 ID）。"""
    return NotFoundError("ASSET_NOT_FOUND", _ASSET_NOT_FOUND_MESSAGE)


def _item_not_found() -> NotFoundError:
    """构造统一的条目 404 异常（``details={}``，不回显请求 ID）。"""
    return NotFoundError("INGEST_ITEM_NOT_FOUND", _ITEM_NOT_FOUND_MESSAGE)


def _normalize_media_type(raw: str | None) -> str | None:
    """把 ``Content-Type`` 头规范化为白名单内的小写媒体类型；不在白名单返回 ``None``。"""
    if not raw:
        return None
    media_type = raw.split(";", 1)[0].strip().lower()
    return media_type if media_type in ALLOWED_MEDIA_TYPES else None


def _parse_content_length(raw: str | None) -> int | None:
    """解析 ``Content-Length`` 为非负整数；缺失或非法返回 ``None``（以实际长度为准）。"""
    if raw is None:
        return None
    text = raw.strip()
    if not text or not text.isdigit():
        return None
    return int(text)


def _open_db(settings: Settings) -> sqlite3.Connection:
    """在调用线程内新建并迁移数据库连接（SQLite 连接不可跨线程使用）。"""
    conn = connect(settings.db_path)
    try:
        apply_migrations(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _store_and_register_asset(
    settings: Settings,
    data: bytes,
    media_type: str,
    kind: str,
    original_filename: str | None,
) -> tuple[dict[str, object], bool]:
    """在工作线程内完成“内容寻址落盘 → 幂等登记资产 → 关闭连接”（阻塞 I/O 不占用事件循环）。"""
    store = ContentAddressedStore(settings.files_dir)
    stored = store.put_bytes(data)
    conn = _open_db(settings)
    try:
        return repo.create_asset(
            conn,
            sha256=str(stored["sha256"]),
            media_type=media_type,
            size_bytes=int(stored["size_bytes"]),
            kind=kind,
            original_filename=original_filename,
        )
    finally:
        conn.close()


def _sanitize_filename(raw: str | None) -> str | None:
    """只保留 basename、去除控制字符、截断到 200 字符；结果为空或 ``.``/``..`` 时返回 ``None``。

    同时把 ``\\`` 与 ``/`` 视为路径分隔符；结果仅作为元数据记录，绝不参与任何文件路径。
    """
    if raw is None:
        return None
    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable() and ch != "\x7f").strip()
    if not name or name in (".", ".."):
        return None
    return name[:ORIGINAL_FILENAME_MAX_LENGTH]


@router.post(
    "/assets",
    status_code=201,
    response_model=AssetOut,
    summary="上传资产（raw body，内容寻址）",
)
async def upload_asset(
    request: Request,
    response: Response,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    kind: Annotated[
        AssetKind, Query(description="资产类型（original/crop/export/other，默认 original）")
    ] = AssetKind.ORIGINAL,
    filename: Annotated[
        str | None, Query(description="原始文件名（仅记录 basename，截断 200 字符）")
    ] = None,
) -> AssetOut:
    """上传资产（Bearer）：raw body → 内容寻址落盘 → 登记 ``assets``。

    校验顺序：``Content-Type`` 白名单（否则 415 ``UNSUPPORTED_MEDIA_TYPE``）→
    ``Content-Length`` 声明值是否超限（超限直接 413，不读 body）→ 读 raw body →
    空 body 422 ``EMPTY_UPLOAD`` → 实际长度超过 ``settings.max_upload_bytes`` 时 413
    ``PAYLOAD_TOO_LARGE``。随后 ``ContentAddressedStore.put_bytes`` 原子落盘（文件名只来自
    SHA-256），``create_asset`` 按 SHA-256 幂等登记：新建返回 201，已存在返回 200 与同一
    资产。``filename`` 只记录 basename（截断 200 字符），不参与路径。

    说明：本路由为读取 raw body 使用 ``async def``；``get_db`` 的连接由同步依赖线程持有，
    不能跨线程用于 SQLite，因此落盘与登记放到工作线程内自建连接完成（阻塞 I/O 不占用事件
    循环）。
    """
    settings = _settings(request)
    media_type = _normalize_media_type(request.headers.get("content-type"))
    if media_type is None:
        raise UnsupportedMediaTypeError("UNSUPPORTED_MEDIA_TYPE", _UNSUPPORTED_MEDIA_TYPE_MESSAGE)
    declared = _parse_content_length(request.headers.get("content-length"))
    if declared is not None and declared > settings.max_upload_bytes:
        raise PayloadTooLargeError("PAYLOAD_TOO_LARGE", _PAYLOAD_TOO_LARGE_MESSAGE)
    body = await request.body()
    if len(body) == 0:
        raise UnprocessableError("EMPTY_UPLOAD", _EMPTY_UPLOAD_MESSAGE)
    if len(body) > settings.max_upload_bytes:
        raise PayloadTooLargeError("PAYLOAD_TOO_LARGE", _PAYLOAD_TOO_LARGE_MESSAGE)
    asset, created = await run_in_threadpool(
        _store_and_register_asset,
        settings,
        body,
        media_type,
        kind.value,
        _sanitize_filename(filename),
    )
    response.status_code = 201 if created else 200
    return AssetOut.model_validate(asset)


@router.get("/assets/{asset_id}", response_model=AssetOut, summary="获取资产元数据")
def get_asset(
    asset_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> AssetOut:
    """按 ID 获取资产元数据（公开）；不存在 404 ``ASSET_NOT_FOUND``。"""
    asset = repo.get_asset(db, asset_id)
    if asset is None:
        raise _asset_not_found()
    return AssetOut.model_validate(asset)


@router.get("/assets/{asset_id}/content", summary="读取资产原始字节")
def get_asset_content(
    asset_id: str,
    request: Request,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> Response:
    """读取资产原始字节（公开，``Content-Type`` 为登记的 ``media_type``）。

    资产不存在 404 ``ASSET_NOT_FOUND``；blob 缺失、不可读或重算 SHA-256 与登记值不一致
    返回 500 ``ASSET_CORRUPTED``（统一错误格式，不泄露路径）。
    """
    asset = repo.get_asset(db, asset_id)
    if asset is None:
        raise _asset_not_found()
    store = ContentAddressedStore(_settings(request).files_dir)
    try:
        data = store.read_bytes(str(asset["sha256"]))
    except (OSError, ValueError) as exc:
        raise AppError("ASSET_CORRUPTED", _ASSET_CORRUPTED_MESSAGE) from exc
    if hashlib.sha256(data).hexdigest() != str(asset["sha256"]):
        raise AppError("ASSET_CORRUPTED", _ASSET_CORRUPTED_MESSAGE)
    return Response(content=data, media_type=str(asset["media_type"]))


@router.get("/figures/{figure_id}", response_model=FigureOut, summary="获取题目图像")
def get_figure(
    figure_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> FigureOut:
    """按 ID 获取题目图像（公开）；不存在 404 ``FIGURE_NOT_FOUND``。

    响应的 ``content_url`` 为 ``/api/v1/assets/{asset_id}/content``。
    """
    figure = repo.get_figure(db, figure_id)
    if figure is None:
        raise NotFoundError("FIGURE_NOT_FOUND", _FIGURE_NOT_FOUND_MESSAGE)
    payload: dict[str, object] = {
        **figure,
        "content_url": f"/api/v1/assets/{figure['asset_id']}/content",
    }
    return FigureOut.model_validate(payload)


@router.post("/ingest/batches", status_code=201, response_model=BatchOut, summary="创建录入批次")
def create_batch(
    body: BatchCreate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> BatchOut:
    """创建录入批次（Bearer，201）：``status='open'``、``version=1``、``created_by=当前用户``。"""
    payload: dict[str, object] = body.model_dump(mode="json")
    row = repo.create_batch(db, payload, str(user["id"]))
    return BatchOut.model_validate(row)


@router.get("/ingest/batches", response_model=BatchListOut, summary="列出录入批次")
def list_batches(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    status: Annotated[BatchStatus | None, Query(description="按状态过滤")] = None,
    subject: Annotated[QuestionSubject | None, Query(description="按学科过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> BatchListOut:
    """列出录入批次（公开）：``id`` 升序、游标分页；可按 ``status``/``subject`` 过滤。"""
    rows, next_cursor, total = repo.list_batches(
        db,
        status=status.value if status is not None else None,
        subject=subject.value if subject is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return BatchListOut(
        items=[BatchOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/ingest/batches/{batch_id}", response_model=BatchDetailOut, summary="获取批次详情")
def get_batch_detail(
    batch_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> BatchDetailOut:
    """获取批次详情（公开）：批次字段 + ``pages``（``page_no`` 升序）+ ``items``。

    条目按 ``item_no`` 升序；不存在 404 ``INGEST_BATCH_NOT_FOUND``。
    """
    detail = repo.get_batch_detail(db, batch_id)
    if detail is None:
        raise NotFoundError("INGEST_BATCH_NOT_FOUND", _BATCH_NOT_FOUND_MESSAGE)
    return BatchDetailOut.model_validate(detail)


@router.post(
    "/ingest/batches/{batch_id}/pages",
    status_code=201,
    response_model=PageOut,
    summary="为批次新增页面",
)
def create_page(
    batch_id: str,
    body: PageCreate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> PageOut:
    """为批次新增页面（Bearer，201）：``status='uploaded'``、``version=1``。

    批次不存在 404 ``INGEST_BATCH_NOT_FOUND``；资产不存在 404 ``ASSET_NOT_FOUND``；
    ``page_no`` 省略时取批次内 ``max+1``；同批次页码重复 409 ``INGEST_PAGE_DUPLICATE``；
    创建后批次若为 ``open`` 则置 ``processing``。
    """
    row = repo.create_page(db, batch_id, body.asset_id, body.page_no)
    return PageOut.model_validate(row)


@router.get("/ingest/pages/{page_id}", response_model=PageOut, summary="获取页面详情")
def get_page(
    page_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> PageOut:
    """按 ID 获取页面（公开）；不存在 404 ``INGEST_PAGE_NOT_FOUND``。"""
    row = repo.get_page(db, page_id)
    if row is None:
        raise NotFoundError("INGEST_PAGE_NOT_FOUND", "Ingest page not found")
    return PageOut.model_validate(row)


@router.post(
    "/ingest/pages/{page_id}/recognize",
    response_model=RecognizeOut,
    summary="同步识别页面（可插拔识别器）",
)
def recognize_page(
    page_id: str,
    request: Request,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    body: RecognizeRequest | None = None,
) -> RecognizeOut:
    """同步识别一页（Bearer，200）：请求体可省略或为 ``RecognizeRequest{recognizer?}``。

    识别器默认用页面已记录的 ``recognizer``，否则 ``mock``。成功返回
    ``RecognizeOut{page, job_id, items}``；页面不存在 404 ``INGEST_PAGE_NOT_FOUND``；
    页面状态不是 ``uploaded``/``failed`` 返回 409 ``INGEST_PAGE_NOT_RECOGNIZABLE``；
    未知识别器 422 ``UNKNOWN_RECOGNIZER``；识别器异常 500 ``RECOGNITION_FAILED``
    （页面/任务失败状态已落库）。
    """
    settings = _settings(request)
    recognizer_name = body.recognizer if body is not None else None
    result = repo.recognize_page(db, page_id, settings, recognizer_name=recognizer_name)
    return RecognizeOut.model_validate(result)


@router.post(
    "/ingest/batches/{batch_id}/items",
    status_code=201,
    response_model=ItemOut,
    summary="手动录入草稿条目",
)
def create_item(
    batch_id: str,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    body: ItemCreate | None = None,
) -> ItemOut:
    """手动录入草稿条目（Bearer，201）：``origin='manual'``、``status='draft'``。

    请求体可省略或为 ``ItemCreate{payload?}``（默认空对象 ``{}``）；``item_no`` 取批次内
    ``max+1``；批次不存在 404 ``INGEST_BATCH_NOT_FOUND``；批次若为 ``open`` 则置
    ``processing``。草稿可暂不完整，提交审核时再严格校验。
    """
    payload: dict[str, object] = dict(body.payload) if body is not None else {}
    row = repo.create_item(db, batch_id, payload)
    return ItemOut.model_validate(row)


@router.get("/ingest/items/{item_id}", response_model=ItemOut, summary="获取条目详情")
def get_item(
    item_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> ItemOut:
    """按 ID 获取条目（公开）；不存在 404 ``INGEST_ITEM_NOT_FOUND``。"""
    row = repo.get_item(db, item_id)
    if row is None:
        raise _item_not_found()
    return ItemOut.model_validate(row)


@router.patch("/ingest/items/{item_id}", response_model=ItemOut, summary="人工校对/打标条目")
def update_item(
    item_id: str,
    body: ItemUpdate,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> ItemOut:
    """人工校对/打标（Bearer，200）：按 ``model_fields_set`` 取显式顶层字段合并进 payload。

    空请求体 ``{}`` → 400 ``EMPTY_UPDATE``；条目不存在 404 ``INGEST_ITEM_NOT_FOUND``；
    ``submitted`` → 409 ``INGEST_ITEM_LOCKED``；``discarded`` → 409
    ``INGEST_ITEM_DISCARDED``；非法字段/显式 null（不可空字段）/子对象不完整 → 422
    ``VALIDATION_ERROR``（由 :class:`app.schemas.ingest.ItemUpdate` 校验，数据不变）。
    合并后 ``status='edited'``、``version+1``、``updated_at`` 刷新。
    """
    existing = repo.get_item(db, item_id)
    if existing is None:
        raise _item_not_found()
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    dumped: dict[str, object] = body.model_dump(mode="json")
    patch: dict[str, object] = {name: dumped[name] for name in body.model_fields_set}
    updated = repo.update_item(db, item_id, patch)
    return ItemOut.model_validate(updated)


@router.post(
    "/ingest/items/{item_id}/submit",
    response_model=ItemSubmitOut,
    summary="提交条目审核（建题并置 pending_review）",
)
def submit_item(
    item_id: str,
    user: Annotated[dict[str, object], Depends(get_current_user)],
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> ItemSubmitOut:
    """提交审核（Bearer，200）：单事务建题（``draft``/``version=1``）→ 置 ``pending_review``/
    ``version=2`` → 写审计（``action='submit_review'``、``decision='pending'``）→ 条目置
    ``submitted`` 并记录 ``question_id``。

    条目不存在 404 ``INGEST_ITEM_NOT_FOUND``；重复提交 409 ``INGEST_ITEM_LOCKED``；
    ``discarded`` 409 ``INGEST_ITEM_DISCARDED``；载荷不全 422 ``INGEST_PAYLOAD_INCOMPLETE``
    （``details={"fields": [...]}` 仅字段名）；内容哈希重复 409 ``QUESTION_DUPLICATE``
    （``details={"existing_id": 已有题目 id}``，条目不变）。
    """
    result = repo.submit_item(db, item_id, str(user["id"]))
    return ItemSubmitOut.model_validate(result)


__all__ = [
    "ORIGINAL_FILENAME_MAX_LENGTH",
    "PayloadTooLargeError",
    "UnsupportedMediaTypeError",
    "router",
]
