"""出处簿（sources）的 Pydantic v2 请求/响应模型与枚举。

字段、枚举与子结构严格对应 ``shared/schemas/source.schema.json``（17 个字段），
枚举补充说明见 ``shared/README.md`` 第 3 节。所有模型 ``extra="forbid"`` 拒绝未知
字段。时间统一要求带时区（``Z`` 或偏移量），验证后转为 UTC；JSON 序列化时输出
UTC ISO 8601 毫秒字符串（如 ``2026-12-27T01:23:45.678+00:00``）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Self
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, model_validator


class SourceLevel(StrEnum):
    """来源等级：A=权威来源，B=正规教育机构/出版资源，C=一般网络内容。"""

    A = "A"
    B = "B"
    C = "C"


class SourceType(StrEnum):
    """来源类型（8 项，见 shared/README.md 第 3 节第 2 条）。"""

    CURRICULUM_STANDARD = "curriculum_standard"
    TEXTBOOK = "textbook"
    STUDY_GUIDE = "study_guide"
    GAOKAO_REAL = "gaokao_real"
    USER_UPLOAD = "user_upload"
    WEB = "web"
    SELF_AUTHORED = "self_authored"
    AI_GENERATED = "ai_generated"


class SourceStatus(StrEnum):
    """审核状态（6 项）：草稿/待审/通过/修改后通过/驳回/下架。"""

    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class UsageScope(StrEnum):
    """使用范围：仅本地 / 个人库 / 总库（可公开）。"""

    LOCAL_ONLY = "local_only"
    PERSONAL = "personal"
    GLOBAL = "global"


class VerificationMethod(StrEnum):
    """核验方式（5 项）。"""

    INDEPENDENT_RECALCULATION = "independent_recalculation"
    CROSS_SOURCE_AGREEMENT = "cross_source_agreement"
    TEXTBOOK_CROSS_CHECK = "textbook_cross_check"
    MANUAL_REVIEW = "manual_review"
    OTHER = "other"


def normalize_utc(value: datetime) -> datetime:
    """要求时间带时区（拒绝 naive 时间），并转换为 UTC。"""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("时间必须带时区（如 Z 或 +08:00）")
    return value.astimezone(UTC)


def format_utc_datetime(value: datetime) -> str:
    """把带时区的 datetime 格式化为 UTC ISO 8601 毫秒字符串（以 ``+00:00`` 结尾）。"""
    return value.astimezone(UTC).isoformat(timespec="milliseconds")


#: 带时区时间：验证后为 UTC ``datetime``；JSON 序列化时输出 UTC 毫秒字符串。
DateTimeUTC = Annotated[
    datetime,
    AfterValidator(normalize_utc),
    PlainSerializer(format_utc_datetime, return_type=str, when_used="json-unless-none"),
]


def validate_http_url(value: str) -> str:
    """校验 URL：仅接受带主机名的 http/https 绝对地址。

    拒绝空串、任何空白（含首尾空白）、无 scheme、非 http/https scheme（如
    ``javascript:``/``ftp:``）以及缺少主机名的地址。校验通过时保留原值。
    """
    if not value or value != value.strip() or any(character.isspace() for character in value):
        raise ValueError("url 必须是非空且不含空白的 http(s) 地址")
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise ValueError("url 不是合法的 http(s) 地址") from exc
    if parts.scheme.lower() not in {"http", "https"}:
        raise ValueError("url 仅允许 http 或 https 协议")
    if not parts.netloc:
        raise ValueError("url 必须包含主机名")
    return value


#: 仅允许 http/https 且必须含主机名的 URL 字符串。
HttpUrlString = Annotated[str, AfterValidator(validate_http_url)]


def require_non_blank(value: str) -> str:
    """拒绝空串或仅含空白的字符串；保留原值（不做 strip）。"""
    if not value.strip():
        raise ValueError("不能为空或仅含空白")
    return value


#: 至少 1 个非空白字符的字符串（用于账号 ID、核验结论等）。
NonEmptyStr = Annotated[str, Field(min_length=1), AfterValidator(require_non_blank)]

#: 来源名称：1–500 个字符且不能全是空白。
SourceName = Annotated[
    str,
    Field(min_length=1, max_length=500),
    AfterValidator(require_non_blank),
]


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class SourceLocator(_StrictModel):
    """精确定位（页码/题号/章节/条款等）：六个子字段都必须出现，值可为 null。

    省略整个 ``locator`` 时由 :func:`empty_locator` 产生六个子字段全为 null 的默认值；
    显式提供时必须给全六个子字段，缺一个或带未知子字段都会被拒绝（422）。
    """

    page: str | None
    question_no: str | None
    chapter: str | None
    section: str | None
    clause: str | None
    note: str | None


def empty_locator() -> SourceLocator:
    """返回六个子字段全为 null 的默认定位（用于省略 ``locator`` 时）。"""
    return SourceLocator(
        page=None,
        question_no=None,
        chapter=None,
        section=None,
        clause=None,
        note=None,
    )


class AiInfo(_StrictModel):
    """AI 信息：六个子字段都必须出现，``generated`` 为布尔，其余可为 null。

    省略整个 ``ai_info`` 时由 :func:`default_ai_info` 产生 ``generated=false`` 且其余
    全为 null 的默认值；显式提供时必须给全六个子字段，否则 422。
    """

    generated: bool
    model: str | None
    prompt_version: str | None
    generated_at: DateTimeUTC | None
    validated: bool | None
    notes: str | None


def default_ai_info() -> AiInfo:
    """返回 ``generated=False``、其余子字段全为 null 的默认 AI 信息。"""
    return AiInfo(
        generated=False,
        model=None,
        prompt_version=None,
        generated_at=None,
        validated=None,
        notes=None,
    )


class VerificationRecord(_StrictModel):
    """正确性核验记录（保存于 ``verification_records`` 数组中的完整对象）。"""

    method: VerificationMethod
    verified_at: DateTimeUTC
    verified_by: NonEmptyStr
    result: NonEmptyStr
    note: str | None = None


class VerificationRecordCreate(_StrictModel):
    """追加核验记录的请求体：``verified_at`` 省略时由服务端填当前 UTC 时间。"""

    method: VerificationMethod
    verified_at: DateTimeUTC | None = None
    verified_by: NonEmptyStr
    result: NonEmptyStr
    note: str | None = None


class SourceCreate(_StrictModel):
    """创建出处条目的请求体。

    不接受服务端管理的 ``id``/``status``/``reviewed_by``/``verification_records``/
    ``created_at``/``updated_at``；出现即 422（``extra="forbid"``）。新条目的
    ``status`` 固定为 ``draft``、``usage_scope`` 默认 ``local_only``。
    """

    level: SourceLevel
    source_type: SourceType
    name: SourceName
    version: str | None = None
    locator: SourceLocator = Field(default_factory=empty_locator)
    url: HttpUrlString | None = None
    retrieved_at: DateTimeUTC | None = None
    entered_by: NonEmptyStr
    license_note: str | None = None
    usage_scope: UsageScope = UsageScope.LOCAL_ONLY
    ai_info: AiInfo = Field(default_factory=default_ai_info)


#: PATCH 中不可为 null 的字段（可省略，但显式 null 会被拒绝）。
_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "level",
    "source_type",
    "name",
    "locator",
    "usage_scope",
    "ai_info",
)


class SourceUpdate(_StrictModel):
    """PATCH 出处条目的请求体：只有提供的字段会被更新。

    用 ``model_fields_set`` 区分“未提供”与“显式 null”：``version``/``url``/
    ``retrieved_at``/``reviewed_by``/``license_note`` 显式 null 表示清空该值；
    ``level``/``source_type``/``name``/``locator``/``usage_scope``/``ai_info`` 显式
    null 被拒绝（422）。全部字段省略即 ``{}``，由 API 返回 400 ``EMPTY_UPDATE``。
    不允许 ``id``/``entered_by``/``created_at``/``verification_records``/``updated_at``
    （``extra="forbid"`` → 422）。``status`` 是服务端管理的审核状态，只能经把关台
    （``/reviews/{target_type}/{target_id}/...``）流转，PATCH 传入 ``status`` 即 422。
    """

    level: SourceLevel | None = None
    source_type: SourceType | None = None
    name: SourceName | None = None
    version: str | None = None
    locator: SourceLocator | None = None
    url: HttpUrlString | None = None
    retrieved_at: DateTimeUTC | None = None
    reviewed_by: str | None = None
    license_note: str | None = None
    usage_scope: UsageScope | None = None
    ai_info: AiInfo | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class SourceOut(_StrictModel):
    """出处条目的完整响应表示：字段与 ``source.schema.json`` 的 17 个字段一一对应。"""

    id: str
    level: SourceLevel
    source_type: SourceType
    name: str
    version: str | None
    locator: SourceLocator
    url: str | None
    retrieved_at: DateTimeUTC | None
    entered_by: str
    reviewed_by: str | None
    status: SourceStatus
    verification_records: list[VerificationRecord]
    license_note: str | None
    usage_scope: UsageScope
    ai_info: AiInfo
    created_at: DateTimeUTC
    updated_at: DateTimeUTC


class SourceListOut(_StrictModel):
    """出处条目列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[SourceOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "AiInfo",
    "DateTimeUTC",
    "HttpUrlString",
    "NonEmptyStr",
    "SourceCreate",
    "SourceLevel",
    "SourceListOut",
    "SourceLocator",
    "SourceName",
    "SourceOut",
    "SourceStatus",
    "SourceType",
    "SourceUpdate",
    "UsageScope",
    "VerificationMethod",
    "VerificationRecord",
    "VerificationRecordCreate",
    "default_ai_info",
    "empty_locator",
    "format_utc_datetime",
    "normalize_utc",
    "require_non_blank",
    "validate_http_url",
]
