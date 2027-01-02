"""把关台审核（reviews）的 Pydantic v2 请求/响应模型与枚举。

模型严格对应任务卡 TASK-S1-D6-01 的口径，所有模型 ``extra="forbid"`` 拒绝未知字段：

- :class:`ReviewTargetType`：6 类可审核目标（``source``/``knowledge_node``/``question``/
  ``question_type``/``rubric``/``new_question_type``），与仓储白名单映射
  :data:`app.repositories.reviews.REVIEW_TARGETS` 的键一致。
- :class:`ReviewDecision`：审核决定（``approved``/``approved_with_changes``/``rejected``）。
- :class:`ReviewStatus`：审核状态（6 项，与各实体表 ``status`` CHECK 一致）。
- :class:`AuditTargetType` / :class:`AuditDecision`：审计查询过滤可用的 14 项对象类型与
  8 项结论枚举，与 ``shared/schemas/audit_log.schema.json`` 一致。
- :class:`AuditLogOut`：11 个字段与 ``audit_log.schema.json`` 一一对应；``created_at`` 使用
  :data:`app.schemas.sources.DateTimeUTC`，输出 UTC ISO 8601 毫秒字符串（以 ``+00:00`` 结尾）。
- :class:`ReviewActionOut`、:class:`AuditLogListOut`、:class:`PendingItemOut`、
  :class:`PendingListOut`：把关台写操作与查询接口的响应模型。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.sources import DateTimeUTC

#: 审核意见的最大长度（字符）；超过由模型层拒绝（422 ``VALIDATION_ERROR``）。
REVIEW_COMMENT_MAX_LENGTH: int = 2000


class ReviewTargetType(StrEnum):
    """可审核目标类型（6 项，白名单；其余目标类型由把关台拒绝为 422）。"""

    SOURCE = "source"
    KNOWLEDGE_NODE = "knowledge_node"
    QUESTION = "question"
    QUESTION_TYPE = "question_type"
    RUBRIC = "rubric"
    NEW_QUESTION_TYPE = "new_question_type"


class ReviewDecision(StrEnum):
    """审核决定（3 项）：通过 / 修改后通过 / 驳回。"""

    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"


class ReviewStatus(StrEnum):
    """审核状态（6 项）：草稿/待审/通过/修改后通过/驳回/下架。"""

    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class AuditTargetType(StrEnum):
    """审计记录可过滤的对象类型（14 项，与 ``audit_log.schema.json`` 一致）。"""

    SOURCE = "source"
    KNOWLEDGE_NODE = "knowledge_node"
    KNOWLEDGE_EDGE = "knowledge_edge"
    QUESTION = "question"
    QUESTION_TYPE = "question_type"
    RUBRIC = "rubric"
    AI_PROVIDER_CONFIG = "ai_provider_config"
    MODEL_ROUTE = "model_route"
    PROMPT_TEMPLATE = "prompt_template"
    PROMPT_VERSION = "prompt_version"
    MEMORY_ITEM = "memory_item"
    AI_BASELINE_PACKAGE = "ai_baseline_package"
    NEW_QUESTION_TYPE = "new_question_type"
    OTHER = "other"


class AuditDecision(StrEnum):
    """审计记录可过滤的结论（8 项，与 ``audit_log.schema.json`` 一致）。"""

    PENDING = "pending"
    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"
    PUBLISHED = "published"
    ROLLED_BACK = "rolled_back"
    ARCHIVED = "archived"
    NOT_APPLICABLE = "not_applicable"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class ReviewDecideRequest(_StrictModel):
    """审核决定请求体：``decision`` 必填；``comment`` 可为 null（最长 2000 字符）。

    ``comment`` 省略或显式 ``null`` 时审计记录写 NULL；空串 ``""`` 允许并原样存入审计
    ``comment``（不视为 null，也不做 strip）；超过 2000 字符由模型层拒绝（422）。
    """

    decision: ReviewDecision
    comment: Annotated[str, Field(max_length=REVIEW_COMMENT_MAX_LENGTH)] | None = None


class AuditLogOut(_StrictModel):
    """审计记录响应模型：11 个字段与 ``audit_log.schema.json`` 一一对应。

    ``target_type``/``action``/``decision`` 以字符串承载（契约枚举由数据库 CHECK 与写入
    路径保证）；这样审计查询可读回 14 类对象类型与 8 项结论中的任意历史记录。
    """

    id: str
    target_type: str
    target_id: str
    action: str
    submitted_by: str
    reviewed_by: str | None
    decision: str
    comment: str | None
    details: dict[str, object]
    target_version: int
    created_at: DateTimeUTC


class ReviewActionOut(_StrictModel):
    """一次成功流转的结果：目标最新状态/版本 + 对应审计记录。"""

    target_type: ReviewTargetType
    target_id: str
    status: ReviewStatus
    version: int
    audit_log: AuditLogOut


class AuditLogListOut(_StrictModel):
    """审计记录列表（``id`` 升序游标分页）；``total`` 为过滤后的总条数。"""

    items: list[AuditLogOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class PendingItemOut(_StrictModel):
    """待审列表中的一项（各可审核实体的精简视图）。

    始终返回 ``target_type``/``target_id``/``status``/``version``/``updated_at`` 与
    ``submitted_by``（最近一次提交审核的用户 ID，无提交记录时为 null）/
    ``submitted_by_name``（该用户的 ``display_name``，用户不存在或未设置时为 null）。
    只有请求 ``GET /reviews/pending?include_meta=true`` 时才附带摘要字段
    ``title``/``summary``（可能为 null，取决于实体内容是否可提取）；未请求时这两个键不出
    现在 JSON 中（路由使用 ``response_model_exclude_unset=True``）。
    """

    target_type: ReviewTargetType
    target_id: str
    status: ReviewStatus
    version: int
    updated_at: DateTimeUTC
    submitted_by: str | None = None
    submitted_by_name: str | None = None
    title: str | None = None
    summary: str | None = None


class PendingListOut(_StrictModel):
    """待审列表（游标分页；合并查询时按 ``(target_type, target_id)`` 升序）。

    ``total`` 为满足条件（可选 ``target_type`` 过滤）的待审条目总数，不受分页影响。
    """

    items: list[PendingItemOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "REVIEW_COMMENT_MAX_LENGTH",
    "AuditDecision",
    "AuditLogListOut",
    "AuditLogOut",
    "AuditTargetType",
    "PendingItemOut",
    "PendingListOut",
    "ReviewActionOut",
    "ReviewDecideRequest",
    "ReviewDecision",
    "ReviewStatus",
    "ReviewTargetType",
]
