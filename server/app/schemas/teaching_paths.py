"""教学路径配置（teaching_paths）的 Pydantic v2 请求/响应模型与枚举。

对应 TASK-S1-W2-01-C 与迁移 ``0004_week2_pipeline`` 的 ``teaching_paths`` 表。所有模型
``extra="forbid"`` 拒绝未知字段：

- :class:`TeachingPathStatus`：配置状态 ``draft``/``active``/``archived``，与表 CHECK 一致。
- :class:`TeachingPathKind`：教学路径标记，直接复用 :class:`app.schemas.knowledge.TeachingPath`
  （``normal``/``skip``/``pending``）。
- :class:`VolumeRule`：按教材册次（``volume`` 字符串精确匹配）指定教学路径与备注。
- :class:`NodeOverride`：按知识节点 ID 精确指定教学路径与备注，优先级高于册次规则。
- :class:`TeachingPathCreate`：创建请求体；服务端管理的 ``id``/``status``/``version``/
  ``created_by``/``created_at``/``updated_at`` 不可由客户端指定（未知字段 422）。
- :class:`TeachingPathUpdate`：PATCH 请求体，全部字段可省略，用 ``model_fields_set``
  区分“未提供”与“显式 null”；显式 null 仅 ``description`` 允许（表示清空），其余字段
  显式 null 被拒绝（422）。空 ``{}`` 由 API 层返回 400 ``EMPTY_UPDATE``。
- :class:`TeachingPathOut`：与表 13 个对外字段一一对应；``is_default`` 为布尔。
- :class:`TeachingPathListOut`：``id`` 升序游标分页列表。
- :class:`ApplyNodeChange` / :class:`ApplyResultOut`：应用配置到知识节点后的逐节点结果。
- :class:`ApplyPreviewNodeChange` / :class:`ApplyPreviewOut`：apply 只读预览的逐节点计算
  结果（不写库、不推进版本、不写审计）。

时间字段为存库的 UTC ISO 8601 毫秒字符串，原样读写。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.knowledge import Stage, Subject, TeachingPath

#: 教学路径标记（normal/skip/pending）：复用知识库节点模型的同名枚举。
TeachingPathKind = TeachingPath

#: ``VolumeRule.volume`` 的长度上限（字符）。
VOLUME_MAX_LENGTH: int = 100
#: ``NodeOverride.node_id`` 的长度上限（字符）。
NODE_ID_MAX_LENGTH: int = 200
#: 规则/覆盖备注的长度上限（字符）。
NOTE_MAX_LENGTH: int = 500
#: 配置名称的长度上限（字符）。
NAME_MAX_LENGTH: int = 200
#: 配置说明的长度上限（字符）。
DESCRIPTION_MAX_LENGTH: int = 2000


class TeachingPathStatus(StrEnum):
    """教学路径配置状态（3 项，与 ``teaching_paths.status`` 的 CHECK 约束一致）。"""

    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class VolumeRule(_StrictModel):
    """册次规则：``volume`` 与知识节点 ``volume`` 字符串精确匹配时生效。

    ``volume`` 非空且不超过 100 字符；``teaching_path`` 为 normal/skip/pending；
    ``note`` 可选（不超过 500 字符），命中后写入节点的 ``teaching_path_note``
    （省略或 null 表示目标备注为 null）。同一 ``volume`` 出现多条规则时后出现的覆盖先出现的。
    """

    volume: Annotated[str, Field(min_length=1, max_length=VOLUME_MAX_LENGTH)]
    teaching_path: TeachingPathKind
    note: Annotated[str, Field(max_length=NOTE_MAX_LENGTH)] | None = None


class NodeOverride(_StrictModel):
    """节点覆盖：``node_id`` 与知识节点 ID 精确匹配时生效，优先级高于册次规则。

    ``node_id`` 非空且不超过 200 字符；``teaching_path`` 为 normal/skip/pending；
    ``note`` 可选（不超过 500 字符）。未匹配到本次应用范围内节点的覆盖被忽略。
    """

    node_id: Annotated[str, Field(min_length=1, max_length=NODE_ID_MAX_LENGTH)]
    teaching_path: TeachingPathKind
    note: Annotated[str, Field(max_length=NOTE_MAX_LENGTH)] | None = None


class TeachingPathCreate(_StrictModel):
    """创建教学路径配置的请求体（201）。

    默认值：``description=None``、``volume_rules=[]``、``node_overrides=[]``、
    ``is_default=False``。创建后服务端固定 ``status="draft"``、``version=1``，
    ``created_by`` 取当前登录用户；客户端传入未知字段（如 ``status``/``version``）→ 422。
    """

    name: Annotated[str, Field(min_length=1, max_length=NAME_MAX_LENGTH)]
    subject: Subject
    stage: Stage
    description: Annotated[str, Field(max_length=DESCRIPTION_MAX_LENGTH)] | None = None
    volume_rules: list[VolumeRule] = Field(default_factory=list)
    node_overrides: list[NodeOverride] = Field(default_factory=list)
    is_default: bool = False


#: PATCH 中不可为 null 的字段（可省略，但显式 null 会被拒绝）。
_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "name",
    "subject",
    "stage",
    "volume_rules",
    "node_overrides",
    "is_default",
)


class TeachingPathUpdate(_StrictModel):
    """PATCH 教学路径配置的请求体：只有显式提供的字段会被更新。

    所有字段可省略（默认 None）；用 ``model_fields_set`` 区分“未提供”与“显式 null”。
    显式 null 仅 ``description`` 允许（表示清空）；``name``/``subject``/``stage``/
    ``volume_rules``/``node_overrides``/``is_default`` 显式 null 被拒绝（422）。
    不允许 ``id``/``status``/``version``/``created_by``/``created_at``/``updated_at``
    （``extra="forbid"`` → 422）。全部字段省略即 ``{}``，由 API 返回 400 ``EMPTY_UPDATE``。
    """

    name: Annotated[str, Field(min_length=1, max_length=NAME_MAX_LENGTH)] | None = None
    subject: Subject | None = None
    stage: Stage | None = None
    description: Annotated[str, Field(max_length=DESCRIPTION_MAX_LENGTH)] | None = None
    volume_rules: list[VolumeRule] | None = None
    node_overrides: list[NodeOverride] | None = None
    is_default: bool | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class TeachingPathOut(_StrictModel):
    """教学路径配置的完整响应表示（13 个字段，与 ``teaching_paths`` 表对外列一一对应）。"""

    id: str
    name: str
    subject: Subject
    stage: Stage
    description: str | None
    volume_rules: list[VolumeRule]
    node_overrides: list[NodeOverride]
    is_default: bool
    status: TeachingPathStatus
    version: int
    created_by: str | None
    created_at: str
    updated_at: str


class TeachingPathListOut(_StrictModel):
    """教学路径配置列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[TeachingPathOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class ApplyNodeChange(_StrictModel):
    """单个知识节点在应用配置后的变更记录。

    ``from_path`` 为应用前的教学路径标记，``to_path`` 为按配置计算出的目标标记；
    ``changed=False`` 表示目标与当前值（标记与备注）一致、未写入节点。
    """

    node_id: str
    name: str
    volume: str | None
    from_path: TeachingPathKind
    to_path: TeachingPathKind
    changed: bool


class ApplyResultOut(_StrictModel):
    """应用教学路径配置的结果。

    ``applied`` 为实际改写的节点数，``unchanged`` 为未变节点数，``version`` 为配置行
    应用后的新版本号，``nodes`` 为本次配置 ``subject`` + ``stage`` 范围内全部匹配节点
    （按 id 升序）的逐项变更记录。
    """

    id: str
    applied: int
    unchanged: int
    version: int
    nodes: list[ApplyNodeChange]


class ApplyPreviewNodeChange(_StrictModel):
    """单个知识节点在 apply 预览中的计算结果（只读，不写节点）。

    ``from_path``/``from_note`` 为节点当前值；``to_path``/``to_note`` 为按配置规则计算出的
    目标值（``to_note`` 可为 null）；``changed=False`` 表示目标标记与目标备注都与当前值
    一致、实际 apply 不会改写该节点。
    """

    node_id: str
    name: str
    volume: str | None
    from_path: TeachingPathKind
    to_path: TeachingPathKind
    from_note: str | None
    to_note: str | None
    changed: bool


class ApplyPreviewOut(_StrictModel):
    """apply 只读预览结果（不写库、不写审计、不推进版本）。

    ``version`` 为配置当前版本号（不是 apply 后的版本）；``would_change`` 为将改写的节点数，
    ``unchanged`` 为不会变的节点数，``nodes`` 为本次配置 ``subject`` + ``stage`` 范围内全部
    匹配节点按 id 升序的逐项计算结果。实际写入以 ``POST .../apply`` 的返回为准。
    """

    id: str
    version: int
    would_change: int
    unchanged: int
    nodes: list[ApplyPreviewNodeChange]


__all__ = [
    "DESCRIPTION_MAX_LENGTH",
    "NAME_MAX_LENGTH",
    "NODE_ID_MAX_LENGTH",
    "NOTE_MAX_LENGTH",
    "VOLUME_MAX_LENGTH",
    "ApplyNodeChange",
    "ApplyPreviewNodeChange",
    "ApplyPreviewOut",
    "ApplyResultOut",
    "NodeOverride",
    "Stage",
    "Subject",
    "TeachingPathCreate",
    "TeachingPathKind",
    "TeachingPathListOut",
    "TeachingPathOut",
    "TeachingPathStatus",
    "TeachingPathUpdate",
    "VolumeRule",
]
