"""录入管线仓储层：内容寻址资产、题目图、批次、页面、条目、识别与提交审核。

本模块只依赖 ``sqlite3.Connection``、应用异常、事务上下文与配置，不依赖 FastAPI；所有
SQL 参数化，写操作都在 :func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE``
事务内完成（``BEGIN IMMEDIATE`` 写锁使并发写入串行化）。列清单与
``0004_week2_pipeline.up.sql`` 建出的表结构一致；JSON 列以 ``ensure_ascii=False``
序列化，读取时反序列化。

状态语义摘要
------------
- 批次 ``status``：创建为 ``open``；首次新增页面/条目时若为 ``open`` 置 ``processing``；
  页面识别成功后若为 ``open``/``processing`` 置 ``ready``。
- 页面 ``status``：创建为 ``uploaded``；识别成功置 ``recognized``、失败置 ``failed``；
  只有 ``uploaded``/``failed`` 可识别（其余 409 ``INGEST_PAGE_NOT_RECOGNIZABLE``）。
- 条目 ``status``：手动录入为 ``draft``、识别生成 ``recognized``；校对合并后置
  ``edited``（``version+1``）；``submitted`` 后锁定（409 ``INGEST_ITEM_LOCKED``）；
  ``discarded`` 不可再改/提交（409 ``INGEST_ITEM_DISCARDED``）。
- 提交审核：单事务内建题（``draft``/``version=1``，按内容哈希去重）→ 置
  ``pending_review``/``version=2`` → 写审计（``action="submit_review"``、
  ``decision="pending"``、``target_version=2``）→ 条目置 ``submitted`` 并记录
  ``question_id``。

错误 ``message`` 均为稳定英文短句，不回显用户输入、内部路径、SQL 或异常原文。
"""

from __future__ import annotations

import json
import math
import sqlite3
import uuid
from collections.abc import Mapping

from pydantic import ValidationError

from app.config import Settings
from app.db.transaction import transaction
from app.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
    UnprocessableError,
)
from app.ingest.recognizers import get_recognizer
from app.repositories.questions import create_question_in_transaction, now_utc_iso
from app.schemas.ingest import INGEST_PAYLOAD_FIELDS
from app.schemas.questions import QuestionCreate
from app.storage import ContentAddressedStore

#: ``assets`` 表的全部列（9 列）。
ASSET_COLUMNS: tuple[str, ...] = (
    "id",
    "sha256",
    "media_type",
    "size_bytes",
    "kind",
    "width",
    "height",
    "original_filename",
    "created_at",
)

#: ``figures`` 表的全部列（17 列）。
FIGURE_COLUMNS: tuple[str, ...] = (
    "id",
    "asset_id",
    "book_id",
    "pdf_page",
    "printed_page",
    "label",
    "caption",
    "kind",
    "description_md",
    "image_type",
    "image_bytes",
    "image_px",
    "original_bbox_px",
    "question_refs",
    "source_refs",
    "status",
    "created_at",
)

#: ``ingest_batches`` 表的全部列（10 列）。
BATCH_COLUMNS: tuple[str, ...] = (
    "id",
    "title",
    "subject",
    "source_id",
    "note",
    "status",
    "created_by",
    "created_at",
    "updated_at",
    "version",
)

#: ``ingest_pages`` 表的全部列（11 列）。
PAGE_COLUMNS: tuple[str, ...] = (
    "id",
    "batch_id",
    "asset_id",
    "page_no",
    "status",
    "recognizer",
    "job_id",
    "error",
    "created_at",
    "updated_at",
    "version",
)

#: ``ingest_items`` 表的全部列（13 列）。
ITEM_COLUMNS: tuple[str, ...] = (
    "id",
    "batch_id",
    "page_id",
    "item_no",
    "origin",
    "status",
    "payload",
    "bbox",
    "confidence",
    "question_id",
    "created_at",
    "updated_at",
    "version",
)

#: 可识别的页面状态（其余状态重复识别返回 409）。
RECOGNIZABLE_PAGE_STATUSES: frozenset[str] = frozenset({"uploaded", "failed"})
#: 识别成功后允许推进到 ``ready`` 的批次状态。
_READY_FROM_BATCH_STATUSES: frozenset[str] = frozenset({"open", "processing"})

#: 识别失败时写入页面/任务/响应的统一安全短句（不含异常原文）。
RECOGNITION_FAILED_MESSAGE: str = "Recognition failed"
#: 识别任务类型（与 :func:`app.ingest.handlers.make_ingest_handlers` 的键一致）。
RECOGNIZE_JOB_TYPE: str = "ingest.recognize"

_PAGE_NOT_RECOGNIZABLE_MESSAGE = "Ingest page cannot be recognized in its current status"
_BATCH_NOT_FOUND_MESSAGE = "Ingest batch not found"
_PAGE_NOT_FOUND_MESSAGE = "Ingest page not found"
_PAGE_DUPLICATE_MESSAGE = "Ingest page already exists"
_ITEM_NOT_FOUND_MESSAGE = "Ingest item not found"
_ITEM_LOCKED_MESSAGE = "Ingest item is locked"
_ITEM_DISCARDED_MESSAGE = "Ingest item is discarded"
_ASSET_NOT_FOUND_MESSAGE = "Asset not found"
_PAYLOAD_INCOMPLETE_MESSAGE = "Ingest payload is incomplete"
_UNAUTHENTICATED_MESSAGE = "Authentication required"
_INTERNAL_ERROR_MESSAGE = "Internal server error"
_VALIDATION_ERROR_MESSAGE = "Validation error"

_ASSET_COLUMN_LIST: str = ", ".join(ASSET_COLUMNS)
_FIGURE_COLUMN_LIST: str = ", ".join(FIGURE_COLUMNS)
_BATCH_COLUMN_LIST: str = ", ".join(BATCH_COLUMNS)
_PAGE_COLUMN_LIST: str = ", ".join(PAGE_COLUMNS)
_ITEM_COLUMN_LIST: str = ", ".join(ITEM_COLUMNS)

_SELECT_ASSET_SQL: str = f"SELECT {_ASSET_COLUMN_LIST} FROM assets"
_SELECT_FIGURE_SQL: str = f"SELECT {_FIGURE_COLUMN_LIST} FROM figures"
_SELECT_BATCH_SQL: str = f"SELECT {_BATCH_COLUMN_LIST} FROM ingest_batches"
_SELECT_PAGE_SQL: str = f"SELECT {_PAGE_COLUMN_LIST} FROM ingest_pages"
_SELECT_ITEM_SQL: str = f"SELECT {_ITEM_COLUMN_LIST} FROM ingest_items"

_INSERT_ASSET_SQL: str = (
    "INSERT INTO assets (id, sha256, media_type, size_bytes, kind, width, height, "
    "original_filename, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_INSERT_FIGURE_SQL: str = (
    "INSERT INTO figures (id, asset_id, book_id, pdf_page, printed_page, label, caption, kind, "
    "description_md, image_type, image_bytes, image_px, original_bbox_px, question_refs, "
    "source_refs, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_INSERT_BATCH_SQL: str = (
    "INSERT INTO ingest_batches (id, title, subject, source_id, note, status, created_by, "
    "created_at, updated_at, version) VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, 1)"
)
_INSERT_PAGE_SQL: str = (
    "INSERT INTO ingest_pages (id, batch_id, asset_id, page_no, status, recognizer, job_id, "
    "error, created_at, updated_at, version) VALUES (?, ?, ?, ?, 'uploaded', NULL, NULL, NULL, "
    "?, ?, 1)"
)
_INSERT_ITEM_SQL: str = (
    "INSERT INTO ingest_items (id, batch_id, page_id, item_no, origin, status, payload, bbox, "
    "confidence, question_id, created_at, updated_at, version) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, 1)"
)
_INSERT_JOB_DONE_SQL: str = (
    "INSERT INTO jobs (id, type, status, attempts, payload_ref, result_ref, error, model, "
    "prompt_version, tokens, idempotency_key, created_at, started_at, finished_at, updated_at) "
    "VALUES (?, 'ingest.recognize', 'done', 1, ?, ?, NULL, NULL, NULL, 0, NULL, ?, ?, ?, ?)"
)
_INSERT_JOB_FAILED_SQL: str = (
    "INSERT INTO jobs (id, type, status, attempts, payload_ref, result_ref, error, model, "
    "prompt_version, tokens, idempotency_key, created_at, started_at, finished_at, updated_at) "
    "VALUES (?, 'ingest.recognize', 'failed', 1, ?, NULL, ?, NULL, NULL, 0, NULL, ?, ?, ?, ?)"
)
_INSERT_AUDIT_SQL: str = (
    "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, reviewed_by, "
    "decision, comment, details, target_version, created_at) "
    "VALUES (?, 'question', ?, 'submit_review', ?, NULL, 'pending', NULL, ?, 2, ?)"
)
_NEXT_PAGE_NO_SQL: str = (
    "SELECT COALESCE(MAX(page_no), 0) + 1 AS next_no FROM ingest_pages WHERE batch_id = ?"
)
_NEXT_ITEM_NO_SQL: str = (
    "SELECT COALESCE(MAX(item_no), 0) + 1 AS next_no FROM ingest_items WHERE batch_id = ?"
)


def _json_dump(value: object) -> str:
    """把 JSON 列的值序列化为文本（``ensure_ascii=False`` 保留中文，拒绝 NaN/Infinity）。"""
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("value is not JSON serializable") from exc


def _translate_integrity_error(
    exc: sqlite3.IntegrityError,
    *,
    unique_code: str = "CONFLICT",
    unique_message: str = "Conflict",
) -> AppError:
    """把数据库约束的 ``IntegrityError`` 转译为稳定错误码（兜底，不泄漏 SQL 细节）。

    UNIQUE → 409（默认 ``CONFLICT``，页面重复用 ``INGEST_PAGE_DUPLICATE``）；
    CHECK/NOT NULL/FOREIGN KEY → 422 ``VALIDATION_ERROR``；其余 → 500 ``INTERNAL_ERROR``。
    """
    text = str(exc)
    if "UNIQUE constraint failed" in text:
        return ConflictError(unique_code, unique_message)
    if (
        "CHECK constraint failed" in text
        or "NOT NULL constraint failed" in text
        or "FOREIGN KEY constraint failed" in text
    ):
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def _decode_asset(row: sqlite3.Row) -> dict[str, object]:
    """把 ``assets`` 行转换为字典。"""
    return {column: row[column] for column in ASSET_COLUMNS}


def _decode_figure(row: sqlite3.Row) -> dict[str, object]:
    """把 ``figures`` 行转换为字典（三个 JSON 列反序列化为 Python 对象）。"""
    figure: dict[str, object] = {column: row[column] for column in FIGURE_COLUMNS}
    for column in ("original_bbox_px", "question_refs", "source_refs"):
        raw = figure[column]
        if isinstance(raw, str):
            figure[column] = json.loads(raw)
    return figure


def _decode_batch(row: sqlite3.Row) -> dict[str, object]:
    """把 ``ingest_batches`` 行转换为字典。"""
    return {column: row[column] for column in BATCH_COLUMNS}


def _decode_page(row: sqlite3.Row) -> dict[str, object]:
    """把 ``ingest_pages`` 行转换为字典。"""
    return {column: row[column] for column in PAGE_COLUMNS}


def _decode_item(row: sqlite3.Row) -> dict[str, object]:
    """把条目行转换为字典（``payload``/``bbox`` 反序列化；``bbox`` 为 NULL 时是 None）。"""
    item: dict[str, object] = {column: row[column] for column in ITEM_COLUMNS}
    for column in ("payload", "bbox"):
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    return item


# ---------------------------------------------------------------------------
# assets
# ---------------------------------------------------------------------------


def create_asset(
    conn: sqlite3.Connection,
    *,
    sha256: str,
    media_type: str,
    size_bytes: int,
    kind: str = "original",
    width: int | None = None,
    height: int | None = None,
    original_filename: str | None = None,
) -> tuple[dict[str, object], bool]:
    """按 ``sha256`` 幂等登记资产：已存在返回 ``(已有行, False)``，否则新建返回 ``(新行, True)``。

    单个 ``BEGIN IMMEDIATE`` 事务内先查后插，并发登记同一哈希时由写锁串行化，后到者返回
    已有行。``id`` 为 ``ast_`` + uuid4 hex；``created_at`` 为当前 UTC 毫秒。
    """
    try:
        with transaction(conn):
            existing = conn.execute(f"{_SELECT_ASSET_SQL} WHERE sha256 = ?", (sha256,)).fetchone()
            if existing is not None:
                return _decode_asset(existing), False
            asset_id = f"ast_{uuid.uuid4().hex}"
            now = now_utc_iso()
            conn.execute(
                _INSERT_ASSET_SQL,
                (
                    asset_id,
                    sha256,
                    media_type,
                    size_bytes,
                    kind,
                    width,
                    height,
                    original_filename,
                    now,
                ),
            )
            row = conn.execute(f"{_SELECT_ASSET_SQL} WHERE id = ?", (asset_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的资产回读失败")
    return _decode_asset(row), True


def get_asset(conn: sqlite3.Connection, asset_id: str) -> dict[str, object] | None:
    """按 ID 读取资产；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_ASSET_SQL} WHERE id = ?", (asset_id,)).fetchone()
    return _decode_asset(row) if row is not None else None


def list_assets(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None]:
    """列出资产（``id`` 升序、游标分页），返回 ``(items, next_cursor)``；可按 ``kind`` 过滤。"""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    filters: list[str] = []
    params: list[object] = []
    if kind is not None:
        filters.append("kind = ?")
        params.append(kind)
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    params.append(limit + 1)
    rows = conn.execute(
        f"{_SELECT_ASSET_SQL}{where_clause} ORDER BY id ASC LIMIT ?", params
    ).fetchall()
    items = [_decode_asset(row) for row in rows]
    if len(items) <= limit:
        return items, None
    page = items[:limit]
    return page, str(page[-1]["id"])


# ---------------------------------------------------------------------------
# figures
# ---------------------------------------------------------------------------


def create_figure(conn: sqlite3.Connection, data: Mapping[str, object]) -> dict[str, object]:
    """登记题目图像（``figures`` 行），按 ``id`` 幂等：同 id 已存在直接返回已有行。

    ``data`` 需含 ``id`` 与 ``asset_id``（非空字符串）；其余列取自 :data:`FIGURE_COLUMNS`
    中的同名键，未知键忽略。``original_bbox_px``/``question_refs``/``source_refs`` 为 JSON
    列（后两者省略时为 ``[]``）；``created_at`` 省略时取当前 UTC 毫秒。资产不存在抛 404
    ``ASSET_NOT_FOUND``；约束失败兜底转译。
    """
    figure_id = data.get("id")
    asset_id = data.get("asset_id")
    if not isinstance(figure_id, str) or not figure_id:
        raise ValueError("figure id must be a non-empty string")
    if not isinstance(asset_id, str) or not asset_id:
        raise ValueError("figure asset_id must be a non-empty string")
    bbox = data.get("original_bbox_px")
    question_refs = data.get("question_refs")
    source_refs = data.get("source_refs")
    created_at = data.get("created_at")
    values = (
        figure_id,
        asset_id,
        data.get("book_id"),
        data.get("pdf_page"),
        data.get("printed_page"),
        data.get("label"),
        data.get("caption"),
        data.get("kind"),
        data.get("description_md"),
        data.get("image_type"),
        data.get("image_bytes"),
        data.get("image_px"),
        None if bbox is None else _json_dump(bbox),
        _json_dump([] if question_refs is None else question_refs),
        _json_dump([] if source_refs is None else source_refs),
        data.get("status"),
        now_utc_iso() if created_at is None else created_at,
    )
    try:
        with transaction(conn):
            existing = conn.execute(f"{_SELECT_FIGURE_SQL} WHERE id = ?", (figure_id,)).fetchone()
            if existing is not None:
                return _decode_figure(existing)
            asset_row = conn.execute(f"{_SELECT_ASSET_SQL} WHERE id = ?", (asset_id,)).fetchone()
            if asset_row is None:
                raise NotFoundError("ASSET_NOT_FOUND", _ASSET_NOT_FOUND_MESSAGE)
            conn.execute(_INSERT_FIGURE_SQL, values)
            row = conn.execute(f"{_SELECT_FIGURE_SQL} WHERE id = ?", (figure_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的题目图像回读失败")
    return _decode_figure(row)


def get_figure(conn: sqlite3.Connection, figure_id: str) -> dict[str, object] | None:
    """按 ID 读取题目图像；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_FIGURE_SQL} WHERE id = ?", (figure_id,)).fetchone()
    return _decode_figure(row) if row is not None else None


# ---------------------------------------------------------------------------
# batches
# ---------------------------------------------------------------------------


def create_batch(
    conn: sqlite3.Connection,
    data: Mapping[str, object],
    created_by: str | None,
) -> dict[str, object]:
    """新建录入批次（``status='open'``、``version=1``）；``id`` 为 ``bat_`` + uuid4 hex。"""
    batch_id = f"bat_{uuid.uuid4().hex}"
    now = now_utc_iso()
    try:
        with transaction(conn):
            conn.execute(
                _INSERT_BATCH_SQL,
                (
                    batch_id,
                    data.get("title"),
                    data.get("subject"),
                    data.get("source_id"),
                    data.get("note"),
                    created_by,
                    now,
                    now,
                ),
            )
            row = conn.execute(f"{_SELECT_BATCH_SQL} WHERE id = ?", (batch_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的录入批次回读失败")
    return _decode_batch(row)


def get_batch(conn: sqlite3.Connection, batch_id: str) -> dict[str, object] | None:
    """按 ID 读取录入批次；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_BATCH_SQL} WHERE id = ?", (batch_id,)).fetchone()
    return _decode_batch(row) if row is not None else None


def get_batch_detail(conn: sqlite3.Connection, batch_id: str) -> dict[str, object] | None:
    """读取批次详情：批次字段 + ``pages``（``page_no`` 升序）+ ``items``（``item_no`` 升序）。

    批次不存在返回 ``None``。
    """
    row = conn.execute(f"{_SELECT_BATCH_SQL} WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        return None
    detail = _decode_batch(row)
    page_rows = conn.execute(
        f"{_SELECT_PAGE_SQL} WHERE batch_id = ? ORDER BY page_no ASC, id ASC", (batch_id,)
    ).fetchall()
    item_rows = conn.execute(
        f"{_SELECT_ITEM_SQL} WHERE batch_id = ? ORDER BY item_no ASC, id ASC", (batch_id,)
    ).fetchall()
    detail["pages"] = [_decode_page(page_row) for page_row in page_rows]
    detail["items"] = [_decode_item(item_row) for item_row in item_rows]
    return detail


def list_batches(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    subject: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """列出录入批次（``id`` 升序、游标分页），返回 ``(items, next_cursor, total)``。"""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (("status", status), ("subject", subject)):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM ingest_batches{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    params.append(limit + 1)
    rows = conn.execute(
        f"{_SELECT_BATCH_SQL}{where_clause} ORDER BY id ASC LIMIT ?", params
    ).fetchall()
    items = [_decode_batch(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    return page, str(page[-1]["id"]), total


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------


def create_page(
    conn: sqlite3.Connection,
    batch_id: str,
    asset_id: str,
    page_no: int | None = None,
) -> dict[str, object]:
    """为批次新增页面（``status='uploaded'``、``version=1``、``id='pg_'+uuid4 hex``）。

    单事务：批次不存在 404 ``INGEST_BATCH_NOT_FOUND``；资产不存在 404 ``ASSET_NOT_FOUND``；
    ``page_no`` 省略取批次内 ``max+1``；同批次页码重复 409 ``INGEST_PAGE_DUPLICATE``；
    创建后若批次状态为 ``open`` 则置 ``processing``（``version+1``、刷新 ``updated_at``）。
    """
    if page_no is not None and (
        isinstance(page_no, bool) or not isinstance(page_no, int) or page_no < 1
    ):
        raise ValueError("page_no must be a positive integer or None")
    try:
        with transaction(conn):
            batch_row = conn.execute(f"{_SELECT_BATCH_SQL} WHERE id = ?", (batch_id,)).fetchone()
            if batch_row is None:
                raise NotFoundError("INGEST_BATCH_NOT_FOUND", _BATCH_NOT_FOUND_MESSAGE)
            asset_row = conn.execute(f"{_SELECT_ASSET_SQL} WHERE id = ?", (asset_id,)).fetchone()
            if asset_row is None:
                raise NotFoundError("ASSET_NOT_FOUND", _ASSET_NOT_FOUND_MESSAGE)
            if page_no is None:
                next_row = conn.execute(_NEXT_PAGE_NO_SQL, (batch_id,)).fetchone()
                page_no = int(next_row["next_no"]) if next_row is not None else 1
            duplicate = conn.execute(
                "SELECT 1 FROM ingest_pages WHERE batch_id = ? AND page_no = ? LIMIT 1",
                (batch_id, page_no),
            ).fetchone()
            if duplicate is not None:
                raise ConflictError("INGEST_PAGE_DUPLICATE", _PAGE_DUPLICATE_MESSAGE)
            page_id = f"pg_{uuid.uuid4().hex}"
            now = now_utc_iso()
            conn.execute(
                _INSERT_PAGE_SQL,
                (page_id, batch_id, asset_id, page_no, now, now),
            )
            if str(batch_row["status"]) == "open":
                conn.execute(
                    "UPDATE ingest_batches SET status = 'processing', version = version + 1, "
                    "updated_at = ? WHERE id = ?",
                    (now, batch_id),
                )
            row = conn.execute(f"{_SELECT_PAGE_SQL} WHERE id = ?", (page_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(
            exc,
            unique_code="INGEST_PAGE_DUPLICATE",
            unique_message=_PAGE_DUPLICATE_MESSAGE,
        ) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的录入页面回读失败")
    return _decode_page(row)


def get_page(conn: sqlite3.Connection, page_id: str) -> dict[str, object] | None:
    """按 ID 读取页面；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_PAGE_SQL} WHERE id = ?", (page_id,)).fetchone()
    return _decode_page(row) if row is not None else None


# ---------------------------------------------------------------------------
# items
# ---------------------------------------------------------------------------


def _insert_item_row(
    conn: sqlite3.Connection,
    batch_id: str,
    payload: Mapping[str, object],
    *,
    page_id: str | None,
    origin: str,
    status: str,
    bbox: Mapping[str, object] | None,
    confidence: float | None,
) -> dict[str, object]:
    """在调用方事务内插入一条条目并回读（调用方须已确认批次存在并校验参数）。"""
    next_row = conn.execute(_NEXT_ITEM_NO_SQL, (batch_id,)).fetchone()
    item_no = int(next_row["next_no"]) if next_row is not None else 1
    item_id = f"itm_{uuid.uuid4().hex}"
    now = now_utc_iso()
    conn.execute(
        _INSERT_ITEM_SQL,
        (
            item_id,
            batch_id,
            page_id,
            item_no,
            origin,
            status,
            _json_dump(dict(payload)),
            None if bbox is None else _json_dump(dict(bbox)),
            confidence,
            now,
            now,
        ),
    )
    row = conn.execute(f"{_SELECT_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的录入条目回读失败")
    return _decode_item(row)


def _validate_item_extras(
    payload: object,
    origin: str,
    bbox: object,
    confidence: object,
) -> tuple[dict[str, object], dict[str, object] | None, float | None]:
    """校验条目附加参数并返回规范化后的 ``(payload, bbox, confidence)``。"""
    if not isinstance(payload, Mapping):
        raise ValueError("payload must be a mapping")
    if origin not in ("manual", "recognized"):
        raise ValueError("origin must be 'manual' or 'recognized'")
    normalized_bbox: dict[str, object] | None
    if bbox is None:
        normalized_bbox = None
    elif isinstance(bbox, Mapping):
        normalized_bbox = dict(bbox)
    else:
        raise ValueError("bbox must be a mapping or None")
    normalized_confidence: float | None
    if confidence is None:
        normalized_confidence = None
    elif (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(float(confidence))
        or not (0.0 <= float(confidence) <= 1.0)
    ):
        raise ValueError("confidence must be a finite number in [0, 1] or None")
    else:
        normalized_confidence = float(confidence)
    return dict(payload), normalized_bbox, normalized_confidence


def create_item(
    conn: sqlite3.Connection,
    batch_id: str,
    payload: Mapping[str, object],
    *,
    page_id: str | None = None,
    origin: str = "manual",
    bbox: Mapping[str, object] | None = None,
    confidence: float | None = None,
) -> dict[str, object]:
    """在批次内新建条目（``item_no`` 取批次内 ``max+1``、``id='itm_'+uuid4 hex``）。

    手动录入（``origin="manual"``）状态为 ``draft``；识别生成（``origin="recognized"``）
    状态为 ``recognized``。批次不存在 404 ``INGEST_BATCH_NOT_FOUND``；``page_id`` 给定但
    页面不存在 404 ``INGEST_PAGE_NOT_FOUND``、页面不属于该批次 422 ``VALIDATION_ERROR``。
    新建后若批次状态为 ``open`` 则置 ``processing``（``version+1``、刷新 ``updated_at``）。
    """
    normalized_payload, normalized_bbox, normalized_confidence = _validate_item_extras(
        payload, origin, bbox, confidence
    )
    status = "recognized" if origin == "recognized" else "draft"
    try:
        with transaction(conn):
            batch_row = conn.execute(
                "SELECT id, status FROM ingest_batches WHERE id = ?", (batch_id,)
            ).fetchone()
            if batch_row is None:
                raise NotFoundError("INGEST_BATCH_NOT_FOUND", _BATCH_NOT_FOUND_MESSAGE)
            if page_id is not None:
                page_row = conn.execute(
                    "SELECT id, batch_id FROM ingest_pages WHERE id = ?", (page_id,)
                ).fetchone()
                if page_row is None:
                    raise NotFoundError("INGEST_PAGE_NOT_FOUND", _PAGE_NOT_FOUND_MESSAGE)
                if str(page_row["batch_id"]) != batch_id:
                    raise UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
            item = _insert_item_row(
                conn,
                batch_id,
                normalized_payload,
                page_id=page_id,
                origin=origin,
                status=status,
                bbox=normalized_bbox,
                confidence=normalized_confidence,
            )
            if str(batch_row["status"]) == "open":
                conn.execute(
                    "UPDATE ingest_batches SET status = 'processing', version = version + 1, "
                    "updated_at = ? WHERE id = ?",
                    (item["updated_at"], batch_id),
                )
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    return item


def get_item(conn: sqlite3.Connection, item_id: str) -> dict[str, object] | None:
    """按 ID 读取条目（``payload``/``bbox`` 已反序列化）；不存在返回 ``None``。"""
    row = conn.execute(f"{_SELECT_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    return _decode_item(row) if row is not None else None


def update_item(
    conn: sqlite3.Connection,
    item_id: str,
    payload_patch: Mapping[str, object],
) -> dict[str, object]:
    """人工校对/打标：把 ``payload_patch`` 顶层键合并进条目 ``payload`` 并置 ``edited``。

    单事务：条目不存在 404 ``INGEST_ITEM_NOT_FOUND``；``submitted`` → 409
    ``INGEST_ITEM_LOCKED``；``discarded`` → 409 ``INGEST_ITEM_DISCARDED``。只允许
    :data:`INGEST_PAYLOAD_FIELDS` 白名单内的题目草稿字段（其余抛 ``ValueError``）；
    值为 ``None`` 的键从 payload 删除（清空），其余覆盖；``status='edited'``、
    ``version+1``、``updated_at`` 刷新后回读。``payload_patch`` 为空抛 ``ValueError``
    （API 层对空 PATCH 返回 400 ``EMPTY_UPDATE``）。
    """
    if not isinstance(payload_patch, Mapping):
        raise ValueError("payload_patch must be a mapping")
    if not payload_patch:
        raise ValueError("payload_patch must not be empty")
    unknown = set(payload_patch) - set(INGEST_PAYLOAD_FIELDS)
    if unknown:
        raise ValueError("payload_patch contains fields outside the draft whitelist")
    try:
        with transaction(conn):
            row = conn.execute(f"{_SELECT_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise NotFoundError("INGEST_ITEM_NOT_FOUND", _ITEM_NOT_FOUND_MESSAGE)
            item = _decode_item(row)
            status = str(item["status"])
            if status == "submitted":
                raise ConflictError("INGEST_ITEM_LOCKED", _ITEM_LOCKED_MESSAGE)
            if status == "discarded":
                raise ConflictError("INGEST_ITEM_DISCARDED", _ITEM_DISCARDED_MESSAGE)
            raw_payload = item["payload"]
            merged: dict[str, object] = dict(raw_payload) if isinstance(raw_payload, dict) else {}
            for key, value in payload_patch.items():
                if value is None:
                    merged.pop(key, None)
                else:
                    merged[key] = value
            now = now_utc_iso()
            conn.execute(
                "UPDATE ingest_items SET payload = ?, status = 'edited', "
                "version = version + 1, updated_at = ? WHERE id = ?",
                (_json_dump(merged), now, item_id),
            )
            updated = conn.execute(f"{_SELECT_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if updated is None:  # pragma: no cover - 写锁下已确认存在
        raise RuntimeError("更新的录入条目回读失败")
    return _decode_item(updated)


# ---------------------------------------------------------------------------
# recognition
# ---------------------------------------------------------------------------


def _normalize_recognition_items(
    result: object,
) -> list[tuple[dict[str, object], dict[str, object] | None, float | None]]:
    """校验识别器返回值并规范化为 ``[(payload, bbox, confidence)]``；畸形结果抛异常。

    识别器属于可插拔扩展点，其返回值不可信：payload 必须是 JSON 可序列化的映射、bbox 为
    ``None`` 或 JSON 对象、confidence 为 ``None`` 或 ``[0, 1]`` 内的有限数。
    """
    raw_items = getattr(result, "items", None)
    if not isinstance(raw_items, (list, tuple)):
        raise TypeError("recognition result must provide an items list")
    normalized: list[tuple[dict[str, object], dict[str, object] | None, float | None]] = []
    for raw in raw_items:
        payload = getattr(raw, "payload", None)
        raw_bbox = getattr(raw, "bbox", None)
        confidence = getattr(raw, "confidence", None)
        if not isinstance(payload, Mapping):
            raise TypeError("recognized payload must be a mapping")
        payload_dict = dict(payload)
        _json_dump(payload_dict)
        bbox: dict[str, object] | None
        if raw_bbox is not None:
            if not isinstance(raw_bbox, Mapping):
                raise TypeError("recognized bbox must be a mapping or None")
            bbox = dict(raw_bbox)
            _json_dump(bbox)
        else:
            bbox = None
        if confidence is not None:
            if (
                isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not math.isfinite(float(confidence))
                or not (0.0 <= float(confidence) <= 1.0)
            ):
                raise TypeError("recognized confidence must be a finite number in [0, 1] or None")
            confidence = float(confidence)
        normalized.append((payload_dict, bbox, confidence))
    return normalized


def recognize_page(
    conn: sqlite3.Connection,
    page_id: str,
    settings: Settings,
    recognizer_name: str | None = None,
) -> dict[str, object]:
    """同步识别一页（单事务）：调用识别器、写任务记录、生成条目并推进页面/批次状态。

    流程（``BEGIN IMMEDIATE`` 内）：读页面（不存在 404 ``INGEST_PAGE_NOT_FOUND``；状态须为
    ``uploaded``/``failed``，否则 409 ``INGEST_PAGE_NOT_RECOGNIZABLE``）→ 读批次与资产 →
    选识别器（显式 ``recognizer_name`` 优先，否则 ``page.recognizer or "mock"``；未知 422
    ``UNKNOWN_RECOGNIZER``，事务回滚、页面不变）→ 读资产 blob → 调用识别器。

    - 成功：写一条 ``jobs`` 记录（``type='ingest.recognize'``、``status='done'``、
      ``attempts=1``、``payload_ref=page_id``、``result_ref='ingest_page:<page_id>'``、
      ``tokens=0``，时间均为 now）；按识别结果写入条目（``origin='recognized'``、
      ``status='recognized'``）；页面置 ``recognized``、``recognizer=name``、``job_id``、
      ``error=NULL``、``version+1``；批次若为 ``open``/``processing`` 置 ``ready``。
      返回 ``{"page", "job_id", "items"}``（条目按 ``item_no`` 升序）。
    - 失败（识别器抛异常、返回畸形结果或 blob 不可读）：页面置 ``failed``、``error`` 为
      安全短句 ``"Recognition failed"``、``version+1``；任务记 ``failed`` 且 ``error`` 同上、
      ``finished_at=now``；失败状态先随事务提交，再抛 500 ``RECOGNITION_FAILED``（不泄漏
      异常原文/路径）。
    """
    failed = False
    normalized_items: list[tuple[dict[str, object], dict[str, object] | None, float | None]] = []
    job_id = f"job_{uuid.uuid4().hex}"
    try:
        with transaction(conn):
            page_row = conn.execute(f"{_SELECT_PAGE_SQL} WHERE id = ?", (page_id,)).fetchone()
            if page_row is None:
                raise NotFoundError("INGEST_PAGE_NOT_FOUND", _PAGE_NOT_FOUND_MESSAGE)
            page = _decode_page(page_row)
            if str(page["status"]) not in RECOGNIZABLE_PAGE_STATUSES:
                raise ConflictError("INGEST_PAGE_NOT_RECOGNIZABLE", _PAGE_NOT_RECOGNIZABLE_MESSAGE)
            batch_row = conn.execute(
                f"{_SELECT_BATCH_SQL} WHERE id = ?", (page["batch_id"],)
            ).fetchone()
            if batch_row is None:
                raise NotFoundError("INGEST_BATCH_NOT_FOUND", _BATCH_NOT_FOUND_MESSAGE)
            batch = _decode_batch(batch_row)
            asset_row = conn.execute(
                f"{_SELECT_ASSET_SQL} WHERE id = ?", (page["asset_id"],)
            ).fetchone()
            if asset_row is None:
                raise NotFoundError("ASSET_NOT_FOUND", _ASSET_NOT_FOUND_MESSAGE)
            asset = _decode_asset(asset_row)
            if recognizer_name is not None:
                name = recognizer_name
            elif isinstance(page["recognizer"], str) and page["recognizer"]:
                name = page["recognizer"]
            else:
                name = "mock"
            # 未知识别器：422 向外抛出，事务回滚，页面/任务均不写入。
            recognizer = get_recognizer(name)
            try:
                blob = ContentAddressedStore(settings.files_dir).read_bytes(str(asset["sha256"]))
                context: dict[str, object] = {
                    "page": page,
                    "batch": batch,
                    "asset": asset,
                    "subject": batch["subject"],
                }
                raw_result = recognizer.recognize(page, blob, context)
                normalized_items = _normalize_recognition_items(raw_result)
            except Exception:
                # 不记录、不透传异常原文（可能含路径/内部细节）。
                failed = True
            now = now_utc_iso()
            if failed:
                conn.execute(
                    _INSERT_JOB_FAILED_SQL,
                    (job_id, page_id, RECOGNITION_FAILED_MESSAGE, now, now, now, now),
                )
                conn.execute(
                    "UPDATE ingest_pages SET status = 'failed', recognizer = ?, job_id = ?, "
                    "error = ?, version = version + 1, updated_at = ? WHERE id = ?",
                    (name, job_id, RECOGNITION_FAILED_MESSAGE, now, page_id),
                )
            else:
                conn.execute(
                    _INSERT_JOB_DONE_SQL,
                    (job_id, page_id, f"ingest_page:{page_id}", now, now, now, now),
                )
                for payload, bbox, confidence in normalized_items:
                    _insert_item_row(
                        conn,
                        str(page["batch_id"]),
                        payload,
                        page_id=page_id,
                        origin="recognized",
                        status="recognized",
                        bbox=bbox,
                        confidence=confidence,
                    )
                conn.execute(
                    "UPDATE ingest_pages SET status = 'recognized', recognizer = ?, job_id = ?, "
                    "error = NULL, version = version + 1, updated_at = ? WHERE id = ?",
                    (name, job_id, now, page_id),
                )
                if str(batch["status"]) in _READY_FROM_BATCH_STATUSES:
                    conn.execute(
                        "UPDATE ingest_batches SET status = 'ready', version = version + 1, "
                        "updated_at = ? WHERE id = ?",
                        (now, batch["id"]),
                    )
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if failed:
        # 失败状态已随事务提交；现在以统一 500 错误码向上报告（AppError 默认 status_code=500）。
        raise AppError("RECOGNITION_FAILED", RECOGNITION_FAILED_MESSAGE)
    updated_page = conn.execute(f"{_SELECT_PAGE_SQL} WHERE id = ?", (page_id,)).fetchone()
    item_rows = conn.execute(
        f"{_SELECT_ITEM_SQL} WHERE page_id = ? ORDER BY item_no ASC, id ASC", (page_id,)
    ).fetchall()
    if updated_page is None:  # pragma: no cover - 刚在事务内更新
        raise RuntimeError("识别后的页面回读失败")
    return {
        "page": _decode_page(updated_page),
        "job_id": job_id,
        "items": [_decode_item(item_row) for item_row in item_rows],
    }


# ---------------------------------------------------------------------------
# submit review
# ---------------------------------------------------------------------------


def _validation_field_names(exc: ValidationError) -> list[str]:
    """从 Pydantic ``ValidationError`` 提取去重保序的字段路径（仅字段名，不含输入值）。"""
    fields: list[str] = []
    for error in exc.errors():
        location = error.get("loc", ())
        name = ".".join(str(part) for part in location) if location else "payload"
        if name not in fields:
            fields.append(name)
    return fields


def submit_item(
    conn: sqlite3.Connection,
    item_id: str,
    actor_id: str,
) -> dict[str, object]:
    """提交条目审核（单事务）：建题 → 置待审 → 写审计 → 锁定条目。

    流程（``BEGIN IMMEDIATE`` 内）：读条目（不存在 404 ``INGEST_ITEM_NOT_FOUND``；
    ``submitted`` → 409 ``INGEST_ITEM_LOCKED``；``discarded`` → 409
    ``INGEST_ITEM_DISCARDED``）→ 用 :class:`app.schemas.questions.QuestionCreate` 严格校验
    ``payload``（失败 422 ``INGEST_PAYLOAD_INCOMPLETE``，``details={"fields": [...]}`` 仅
    字段名）→ :func:`app.repositories.questions.create_question_in_transaction` 建草稿题
    （``draft``/``version=1``；内容哈希重复 409 ``QUESTION_DUPLICATE``，``details`` 含
    ``existing_id``，整个事务回滚、条目不变）→ 同一事务内置题 ``pending_review``/
    ``version=2``、刷新 ``updated_at`` → 插入 ``audit_logs``（``target_type='question'``、
    ``action='submit_review'``、``submitted_by=actor_id``、``reviewed_by=NULL``、
    ``decision='pending'``、``comment=NULL``、``details={"from":"draft","to":"pending_review"}``、
    ``target_version=2``）→ 条目置 ``submitted``、写 ``question_id``、``version+1``。

    返回 ``{"item": 更新后的条目, "question_id": 题目 ID, "question_status": "pending_review"}``。
    """
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise UnauthorizedError("UNAUTHENTICATED", _UNAUTHENTICATED_MESSAGE)
    try:
        with transaction(conn):
            row = conn.execute(f"{_SELECT_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise NotFoundError("INGEST_ITEM_NOT_FOUND", _ITEM_NOT_FOUND_MESSAGE)
            item = _decode_item(row)
            status = str(item["status"])
            if status == "submitted":
                raise ConflictError("INGEST_ITEM_LOCKED", _ITEM_LOCKED_MESSAGE)
            if status == "discarded":
                raise ConflictError("INGEST_ITEM_DISCARDED", _ITEM_DISCARDED_MESSAGE)
            raw_payload = item["payload"]
            payload: dict[str, object] = raw_payload if isinstance(raw_payload, dict) else {}
            try:
                question_model = QuestionCreate.model_validate(payload)
            except ValidationError as exc:
                raise UnprocessableError(
                    "INGEST_PAYLOAD_INCOMPLETE",
                    _PAYLOAD_INCOMPLETE_MESSAGE,
                    {"fields": _validation_field_names(exc)},
                ) from exc
            data: dict[str, object] = question_model.model_dump(mode="json")
            question = create_question_in_transaction(conn, data)
            question_id = str(question["id"])
            now = now_utc_iso()
            conn.execute(
                "UPDATE questions SET status = 'pending_review', version = 2, updated_at = ? "
                "WHERE id = ?",
                (now, question_id),
            )
            conn.execute(
                _INSERT_AUDIT_SQL,
                (
                    f"al_{uuid.uuid4().hex}",
                    question_id,
                    actor_id,
                    _json_dump({"from": "draft", "to": "pending_review"}),
                    now,
                ),
            )
            conn.execute(
                "UPDATE ingest_items SET status = 'submitted', question_id = ?, "
                "version = version + 1, updated_at = ? WHERE id = ?",
                (question_id, now, item_id),
            )
            updated = conn.execute(f"{_SELECT_ITEM_SQL} WHERE id = ?", (item_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if updated is None:  # pragma: no cover - 写锁下已确认存在
        raise RuntimeError("提交后的录入条目回读失败")
    return {
        "item": _decode_item(updated),
        "question_id": question_id,
        "question_status": "pending_review",
    }


__all__ = [
    "ASSET_COLUMNS",
    "BATCH_COLUMNS",
    "FIGURE_COLUMNS",
    "ITEM_COLUMNS",
    "PAGE_COLUMNS",
    "RECOGNIZABLE_PAGE_STATUSES",
    "RECOGNITION_FAILED_MESSAGE",
    "RECOGNIZE_JOB_TYPE",
    "create_asset",
    "create_batch",
    "create_figure",
    "create_item",
    "create_page",
    "get_asset",
    "get_batch",
    "get_batch_detail",
    "get_figure",
    "get_item",
    "get_page",
    "list_assets",
    "list_batches",
    "recognize_page",
    "submit_item",
    "update_item",
]
