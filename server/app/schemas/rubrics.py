"""评分细则（rubrics）的 Pydantic v2 响应模型与内容审核状态枚举。

字段严格对应 ``shared/schemas/rubric.schema.json``（10 个字段，``additionalProperties:
false``）：``id``/``question_id``/``scoring_points``/``total_points``/``basis_sources``/
``status``/``version``/``ai_info``/``created_at``/``updated_at``。所有模型
``extra="forbid"`` 拒绝未知字段；采分点复用 :class:`app.schemas.questions.ScoringPoint`
（六个子字段全部必填），AI 信息复用 :class:`app.schemas.questions.QuestionAiInfo`
（六个子字段全部必填）。时间字段复用 :data:`app.schemas.sources.DateTimeUTC`：存库为
UTC 毫秒字符串，验证后为 UTC ``datetime``，JSON 序列化输出 UTC 毫秒字符串。

本模块只定义读接口的响应模型（列表与详情），不定义写请求模型：评分细则的写入由
q1-content-v1 内容补全包导入器负责，审核流转走既有把关台。
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.questions import NonEmptyItem, QuestionAiInfo, ScoringPoint
from app.schemas.sources import DateTimeUTC


class ContentStatus(StrEnum):
    """内容审核状态（6 项，rubric 与 question_type 共用，与两份 Schema 的枚举一致）。"""

    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class RubricOut(_StrictModel):
    """评分细则完整响应表示：与 ``rubric.schema.json`` 的 10 个字段一一对应。

    ``question_id`` 可为 null（通用评分细则/尚未绑定）；``scoring_points`` 至少 1 项；
    ``total_points`` 为非负有限数值；``basis_sources`` 的每一项至少 1 个字符；
    ``version`` 为不小于 1 的整数；``created_at``/``updated_at`` 为带时区的 ISO 8601
    时间（JSON 输出 UTC 毫秒字符串）。
    """

    id: NonEmptyItem
    question_id: str | None
    scoring_points: list[ScoringPoint] = Field(min_length=1)
    total_points: float = Field(ge=0, allow_inf_nan=False)
    basis_sources: list[NonEmptyItem]
    status: ContentStatus
    version: int = Field(ge=1)
    ai_info: QuestionAiInfo
    created_at: DateTimeUTC
    updated_at: DateTimeUTC


class RubricListOut(_StrictModel):
    """评分细则列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[RubricOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "ContentStatus",
    "RubricListOut",
    "RubricOut",
]
