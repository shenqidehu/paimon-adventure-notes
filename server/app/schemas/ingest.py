"""录入管线（assets / figures / ingest_*）的 Pydantic v2 请求/响应模型与枚举。

所有模型 ``extra="forbid"`` 拒绝未知字段。题目草稿字段（``IngestPayload`` /
``ItemUpdate``）与 :class:`app.schemas.questions.QuestionCreate` 同名同校验，复用其子模型
（``Stem``/``QuestionOption``/``Analysis``/``InlineRubric``/``Variation``/``QuestionAiInfo``）
与枚举；全部字段可选，供 PATCH 按 ``model_fields_set`` 取顶层补丁后合并。

与 ``QuestionUpdate`` 相同的严格口径：不可空字段显式传 ``null`` 被拒绝（422）；可空字段
``variation`` 与 ``owner_account_id`` 显式 ``null`` 表示清空（合并时删除该键）。时间字段
（``created_at``/``updated_at``）为存库的 UTC ISO 8601 毫秒字符串，原样读写。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.questions import (
    Analysis,
    InlineRubric,
    NonEmptyItem,
    NullableNonEmptyItem,
    QuestionAiInfo,
    QuestionCreate,
    QuestionDifficulty,
    QuestionForm,
    QuestionOption,
    QuestionOwnership,
    QuestionStatus,
    QuestionSubject,
    Stem,
    Variation,
)

#: 允许上传的媒体类型（``POST /assets`` 的 Content-Type 白名单）。
ALLOWED_MEDIA_TYPES: tuple[str, ...] = (
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
)

#: ``page_no`` 的上限（避免超出 SQLite INTEGER 范围导致绑定溢出）。
MAX_PAGE_NO: int = 1_000_000_000


class AssetKind(StrEnum):
    """资产类型（4 项，与 ``assets.kind`` 的 CHECK 一致）。"""

    ORIGINAL = "original"
    CROP = "crop"
    EXPORT = "export"
    OTHER = "other"


class BatchStatus(StrEnum):
    """录入批次状态（5 项，与 ``ingest_batches.status`` 的 CHECK 一致）。"""

    OPEN = "open"
    PROCESSING = "processing"
    READY = "ready"
    CLOSED = "closed"
    ARCHIVED = "archived"


class PageStatus(StrEnum):
    """录入页面状态（5 项，与 ``ingest_pages.status`` 的 CHECK 一致）。"""

    UPLOADED = "uploaded"
    QUEUED = "queued"
    RECOGNIZING = "recognizing"
    RECOGNIZED = "recognized"
    FAILED = "failed"


class ItemOrigin(StrEnum):
    """条目来源（2 项）：识别生成 / 手动录入。"""

    RECOGNIZED = "recognized"
    MANUAL = "manual"


class ItemStatus(StrEnum):
    """条目状态（5 项）：草稿 / 已识别 / 已校对 / 已提交 / 已丢弃。"""

    DRAFT = "draft"
    RECOGNIZED = "recognized"
    EDITED = "edited"
    SUBMITTED = "submitted"
    DISCARDED = "discarded"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class AssetOut(_StrictModel):
    """内容寻址资产（``assets`` 行，不含任何文件系统路径）。"""

    id: str
    sha256: str
    media_type: str
    size_bytes: int
    kind: AssetKind
    width: int | None
    height: int | None
    original_filename: str | None
    created_at: str


class FigureOut(_StrictModel):
    """题目图像（``figures`` 行）及其内容读取地址。"""

    id: str
    asset_id: str
    book_id: str | None
    pdf_page: int | None
    printed_page: str | None
    label: str | None
    caption: str | None
    kind: str | None
    description_md: str | None
    image_type: str | None
    image_bytes: int | None
    image_px: str | None
    original_bbox_px: list[object] | None
    question_refs: list[object]
    source_refs: list[object]
    status: str | None
    created_at: str
    content_url: str


class BatchCreate(_StrictModel):
    """创建录入批次的请求体（201）。"""

    title: Annotated[str, Field(min_length=1, max_length=200)]
    subject: QuestionSubject
    source_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    note: Annotated[str, Field(max_length=2000)] | None = None


class PageOut(_StrictModel):
    """录入页面（``ingest_pages`` 行）。"""

    id: str
    batch_id: str
    asset_id: str
    page_no: int
    status: PageStatus
    recognizer: str | None
    job_id: str | None
    error: str | None
    created_at: str
    updated_at: str
    version: int


class ItemOut(_StrictModel):
    """录入条目（``ingest_items`` 行）；``payload`` 为题目草稿 JSON 对象。"""

    id: str
    batch_id: str
    page_id: str | None
    item_no: int
    origin: ItemOrigin
    status: ItemStatus
    payload: dict[str, object]
    bbox: dict[str, object] | None
    confidence: float | None
    question_id: str | None
    created_at: str
    updated_at: str
    version: int


class BatchOut(_StrictModel):
    """录入批次（``ingest_batches`` 行）。"""

    id: str
    title: str
    subject: QuestionSubject
    source_id: str | None
    note: str | None
    status: BatchStatus
    created_by: str | None
    created_at: str
    updated_at: str
    version: int


class BatchDetailOut(BatchOut):
    """批次详情：批次字段 + 页面（``page_no`` 升序）+ 条目（``item_no`` 升序）。"""

    pages: list[PageOut]
    items: list[ItemOut]


class BatchListOut(_StrictModel):
    """批次列表：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[BatchOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class PageCreate(_StrictModel):
    """为批次新增页面的请求体；``page_no`` 省略时由服务端取批次内 max+1。"""

    asset_id: Annotated[str, Field(min_length=1)]
    page_no: Annotated[int, Field(ge=1, le=MAX_PAGE_NO)] | None = None


class ItemCreate(_StrictModel):
    """手动录入草稿条目的请求体；``payload`` 省略时为空对象 ``{}``。"""

    payload: dict[str, object] = Field(default_factory=dict)


#: 题目草稿允许的顶层字段（与 ``QuestionCreate`` 同名，顺序一致；不含服务端管理字段）。
INGEST_PAYLOAD_FIELDS: tuple[str, ...] = tuple(QuestionCreate.model_fields)

#: PATCH 中不可显式为 null 的字段（可空字段 ``variation``/``owner_account_id`` 除外）。
_INGEST_NON_NULLABLE_FIELDS: tuple[str, ...] = tuple(
    name for name in INGEST_PAYLOAD_FIELDS if name not in ("variation", "owner_account_id")
)


class IngestPayload(_StrictModel):
    """题目草稿字段的严格校验模型（全部可选，供 PATCH 合并）。

    字段名与校验规则同 :class:`app.schemas.questions.QuestionCreate`：显式提供 ``stem``
    时必须三子字段齐全；``analysis``/``rubric``/``variation``（非 null）/``ai_info`` 同理；
    枚举非法、列表元素非法（如空字符串）由子模型/字段校验拒绝（422）。不可空字段显式
    ``null`` 被拒绝；``variation``/``owner_account_id`` 显式 ``null`` 表示清空。
    """

    subject: QuestionSubject | None = None
    question_form: QuestionForm | None = None
    stem: Stem | None = None
    options: list[QuestionOption] | None = None
    answer: NonEmptyItem | None = None
    analysis: Analysis | None = None
    rubric: InlineRubric | None = None
    knowledge_points: list[NonEmptyItem] | None = None
    question_types: list[NonEmptyItem] | None = None
    thinking_methods: list[NonEmptyItem] | None = None
    literacies: list[NonEmptyItem] | None = None
    difficulty: QuestionDifficulty | None = None
    sources: list[NonEmptyItem] | None = None
    variation: Variation | None = None
    ai_info: QuestionAiInfo | None = None
    ownership: QuestionOwnership | None = None
    owner_account_id: NullableNonEmptyItem = None
    original_image_refs: list[NonEmptyItem] | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _INGEST_NON_NULLABLE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class ItemUpdate(IngestPayload):
    """``PATCH /ingest/items/{item_id}`` 请求体：只更新显式提供的顶层字段（合并写入）。

    全部字段省略即 ``{}``，由 API 返回 400 ``EMPTY_UPDATE``。服务端管理字段（``id``/
    ``status``/``version``/``question_id`` 等）不在白名单内，传入即 422 ``VALIDATION_ERROR``。
    """


class RecognizeRequest(_StrictModel):
    """识别请求体（可省略）；``recognizer`` 省略时用页面已记录的识别器或默认 ``mock``。"""

    recognizer: str | None = None


class RecognizeOut(_StrictModel):
    """识别结果：更新后的页面、任务 ID 与生成的条目列表。"""

    page: PageOut
    job_id: str
    items: list[ItemOut]


class ItemSubmitOut(_StrictModel):
    """提交审核结果：更新后的条目、新建题目 ID 与其审核状态。"""

    item: ItemOut
    question_id: str
    question_status: QuestionStatus


__all__ = [
    "ALLOWED_MEDIA_TYPES",
    "INGEST_PAYLOAD_FIELDS",
    "MAX_PAGE_NO",
    "AssetKind",
    "AssetOut",
    "BatchCreate",
    "BatchDetailOut",
    "BatchListOut",
    "BatchOut",
    "BatchStatus",
    "FigureOut",
    "IngestPayload",
    "ItemCreate",
    "ItemOrigin",
    "ItemOut",
    "ItemStatus",
    "ItemSubmitOut",
    "ItemUpdate",
    "PageCreate",
    "PageOut",
    "PageStatus",
    "RecognizeOut",
    "RecognizeRequest",
]
