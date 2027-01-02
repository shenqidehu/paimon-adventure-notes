"""知识库节点（knowledge_nodes）与关系（knowledge_edges）的 Pydantic v2 模型与枚举。

字段、枚举与子结构严格对应 ``shared/schemas/knowledge_node.schema.json``（25 个字段）与
``shared/schemas/knowledge_edge.schema.json``（9 个字段）；枚举补充说明见
``shared/README.md`` 第 3 节第 3、4 条。所有模型 ``extra="forbid"`` 拒绝未知字段。

子模型（:class:`NodeDescription`、:class:`TextbookMapping`、:class:`SupplementaryMapping`）
的每个子字段都是必填：显式提供某个子对象时必须给全其子字段（缺字段或多余字段均 422），
与 JSON Schema 的 ``required`` 一致；省略整个顶层字段时由默认工厂补出完整默认对象。
PATCH 请求用 ``model_fields_set`` 区分“未提供”与“显式 null”：可空字段
（``module``/``volume``/``parent_id``/``teaching_path_note``，以及边的 ``description``）
显式 null 表示清空；不可空字段显式 null 被拒绝（422）。时间字段为存库的 UTC ISO 8601
毫秒字符串，原样读写。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Subject(StrEnum):
    """学科（10 项，见 shared/README.md 第 3 节第 3 条）。"""

    CHINESE = "chinese"
    MATH = "math"
    ENGLISH = "english"
    PHYSICS = "physics"
    CHEMISTRY = "chemistry"
    BIOLOGY = "biology"
    POLITICS = "politics"
    HISTORY = "history"
    GEOGRAPHY = "geography"
    OTHER = "other"


class Stage(StrEnum):
    """学段：junior=初中；senior=高中；other=其他。"""

    JUNIOR = "junior"
    SENIOR = "senior"
    OTHER = "other"


class NodeType(StrEnum):
    """节点类型（6 项）：主题/章节/知识点/方法/实验/题型挂载点。"""

    THEME = "theme"
    CHAPTER = "chapter"
    KNOWLEDGE_POINT = "knowledge_point"
    METHOD = "method"
    EXPERIMENT = "experiment"
    QUESTION_TYPE_ANCHOR = "question_type_anchor"


class ExamFrequency(StrEnum):
    """考频：高/中/低/未知。"""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class TeachingPath(StrEnum):
    """教学路径标记：normal=正常；skip=跳过（学校教学）；pending=待补（需先补修）。"""

    NORMAL = "normal"
    SKIP = "skip"
    PENDING = "pending"


class NodeStatus(StrEnum):
    """审核状态（6 项，与 source.schema.json 同套枚举）。"""

    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class RelationType(StrEnum):
    """关系类型（6 项）：包含/前置/后继/易混/跨章同源/方法关联。"""

    CONTAINS = "contains"
    PREREQUISITE = "prerequisite"
    SUCCESSOR = "successor"
    EASILY_CONFUSED = "easily_confused"
    CROSS_CHAPTER_SAME_ORIGIN = "cross_chapter_same_origin"
    METHOD_RELATED = "method_related"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


#: 字符串列表项：至少 1 个字符（与 Schema 的 ``minLength: 1`` 一致，不额外收紧）。
NonEmptyItem = Annotated[str, Field(min_length=1)]


class NodeDescription(_StrictModel):
    """节点描述：概念、公式定理、适用条件、常见误区与备注。

    五个子字段全部必填（与 Schema 的 ``required`` 一致）；``concept`` 允许空串，
    ``formula``/``applicable_conditions``/``note`` 可为 null，``common_mistakes``
    的每一项只要求是字符串（Schema 的 ``items`` 无 ``minLength``）。
    省略整个 ``description`` 时由 :func:`default_node_description` 补出完整默认对象。
    """

    concept: str
    formula: str | None
    applicable_conditions: str | None
    common_mistakes: list[str]
    note: str | None


def default_node_description() -> NodeDescription:
    """返回默认节点描述：``concept=""``，其余可空子字段为 null，常见误区为空数组。"""
    return NodeDescription(
        concept="",
        formula=None,
        applicable_conditions=None,
        common_mistakes=[],
        note=None,
    )


class TextbookMapping(_StrictModel):
    """教材映射：教材版本、册次、章节、页码提示（五个子字段全部必填）。

    ``textbook``/``chapter`` 至少 1 个字符；``volume``/``section``/``page_hint`` 可为 null。
    """

    textbook: NonEmptyItem
    volume: str | None
    chapter: NonEmptyItem
    section: str | None
    page_hint: str | None


class SupplementaryMapping(_StrictModel):
    """教辅映射：教辅名称、册次、章节、页码提示（四个子字段全部必填）。

    ``guide`` 至少 1 个字符；``volume``/``chapter``/``page_hint`` 可为 null。
    """

    guide: NonEmptyItem
    volume: str | None
    chapter: str | None
    page_hint: str | None


class KnowledgeNodeCreate(_StrictModel):
    """创建知识节点的请求体（201）。

    默认值：``aliases=[]``、``stage=senior``、``module=None``、``volume=None``、
    ``parent_id=None``、``curriculum_basis=[]``、``textbook_mapping=[]``、
    ``supplementary_mapping=[]``、``key_point=False``、``difficult_point=False``、
    ``literacy_tags=[]``、``exam_frequency=unknown``、``difficulty=1``、
    ``description`` 为完整默认对象、``teaching_path=normal``、
    ``teaching_path_note=None``、``sources=[]``。

    不接受服务端管理的 ``id``/``status``/``version``/``created_at``/``updated_at``
    （``extra="forbid"`` → 422）。创建后 ``status`` 固定 ``draft``、``version`` 为 1。
    """

    name: NonEmptyItem
    aliases: list[NonEmptyItem] = Field(default_factory=list)
    subject: Subject
    stage: Stage = Stage.SENIOR
    module: str | None = None
    volume: str | None = None
    node_type: NodeType
    parent_id: str | None = None
    curriculum_basis: list[NonEmptyItem] = Field(default_factory=list)
    textbook_mapping: list[TextbookMapping] = Field(default_factory=list)
    supplementary_mapping: list[SupplementaryMapping] = Field(default_factory=list)
    key_point: bool = False
    difficult_point: bool = False
    literacy_tags: list[NonEmptyItem] = Field(default_factory=list)
    exam_frequency: ExamFrequency = ExamFrequency.UNKNOWN
    difficulty: int = Field(default=1, ge=1, le=5)
    description: NodeDescription = Field(default_factory=default_node_description)
    teaching_path: TeachingPath = TeachingPath.NORMAL
    teaching_path_note: str | None = None
    sources: list[NonEmptyItem] = Field(default_factory=list)


#: 节点 PATCH 中不可为 null 的字段（可省略，但显式 null 会被拒绝）。
_NODE_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "name",
    "aliases",
    "subject",
    "stage",
    "node_type",
    "curriculum_basis",
    "textbook_mapping",
    "supplementary_mapping",
    "key_point",
    "difficult_point",
    "literacy_tags",
    "exam_frequency",
    "difficulty",
    "description",
    "teaching_path",
    "sources",
)


class KnowledgeNodeUpdate(_StrictModel):
    """PATCH 知识节点的请求体：只有提供的字段会被更新。

    所有字段可省略（默认 None）；用 ``model_fields_set`` 区分“未提供”与“显式 null”。
    可空字段 ``module``/``volume``/``parent_id``/``teaching_path_note`` 显式 null 表示
    清空（``parent_id: null`` 把节点变为根）；其余 16 个不可空字段显式 null 被拒绝（422）。
    不允许 ``id``/``version``/``created_at``/``updated_at``（``extra="forbid"`` → 422）。
    ``status`` 是服务端管理的审核状态，只能经把关台（``/reviews/{target_type}/{target_id}/...``）
    流转，PATCH 传入 ``status`` 即 422。全部字段省略即 ``{}``，由 API 返回 400 ``EMPTY_UPDATE``。
    """

    name: NonEmptyItem | None = None
    aliases: list[NonEmptyItem] | None = None
    subject: Subject | None = None
    stage: Stage | None = None
    module: str | None = None
    volume: str | None = None
    node_type: NodeType | None = None
    parent_id: str | None = None
    curriculum_basis: list[NonEmptyItem] | None = None
    textbook_mapping: list[TextbookMapping] | None = None
    supplementary_mapping: list[SupplementaryMapping] | None = None
    key_point: bool | None = None
    difficult_point: bool | None = None
    literacy_tags: list[NonEmptyItem] | None = None
    exam_frequency: ExamFrequency | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    description: NodeDescription | None = None
    teaching_path: TeachingPath | None = None
    teaching_path_note: str | None = None
    sources: list[NonEmptyItem] | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _NODE_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class KnowledgeNodeOut(_StrictModel):
    """知识节点的完整响应表示：与 ``knowledge_node.schema.json`` 的 25 个字段一一对应。"""

    id: str
    name: str
    aliases: list[str]
    subject: Subject
    stage: Stage
    module: str | None
    volume: str | None
    node_type: NodeType
    parent_id: str | None
    curriculum_basis: list[str]
    textbook_mapping: list[TextbookMapping]
    supplementary_mapping: list[SupplementaryMapping]
    key_point: bool
    difficult_point: bool
    literacy_tags: list[str]
    exam_frequency: ExamFrequency
    difficulty: int
    description: NodeDescription
    teaching_path: TeachingPath
    teaching_path_note: str | None
    status: NodeStatus
    version: int
    sources: list[str]
    created_at: str
    updated_at: str


class KnowledgeNodeListOut(_StrictModel):
    """知识节点列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[KnowledgeNodeOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class KnowledgeEdgeCreate(_StrictModel):
    """创建知识节点关系的请求体（201）。

    不接受服务端管理的 ``id``/``version``/``created_at``/``updated_at``
    （``extra="forbid"`` → 422）。创建后 ``version`` 为 1。
    """

    from_node_id: NonEmptyItem
    to_node_id: NonEmptyItem
    relation_type: RelationType
    description: str | None = None
    sources: list[NonEmptyItem] = Field(default_factory=list)


#: 关系 PATCH 中不可为 null 的字段（``description`` 可显式 null 清空）。
_EDGE_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = ("relation_type", "sources")


class KnowledgeEdgeUpdate(_StrictModel):
    """PATCH 知识节点关系的请求体：只有提供的字段会被更新。

    ``relation_type`` 与 ``sources`` 不可为 null；``description`` 显式 null 表示清空。
    端点 ``from_node_id``/``to_node_id`` 不可修改，传入即 422（``extra="forbid"``）；
    同样不允许 ``id``/``version``/``created_at``/``updated_at``。空 ``{}`` → 400
    ``EMPTY_UPDATE``。
    """

    relation_type: RelationType | None = None
    description: str | None = None
    sources: list[NonEmptyItem] | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _EDGE_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class KnowledgeEdgeOut(_StrictModel):
    """知识节点关系的完整响应表示：与 ``knowledge_edge.schema.json`` 的 9 个字段一一对应。"""

    id: str
    from_node_id: str
    to_node_id: str
    relation_type: RelationType
    description: str | None
    version: int
    sources: list[str]
    created_at: str
    updated_at: str


class KnowledgeEdgeListOut(_StrictModel):
    """知识节点关系列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[KnowledgeEdgeOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class KnowledgeSummaryCardOut(_StrictModel):
    """知识总结卡正文（S3-01-A，供手机 M-02 与电脑 D-03 只读）。

    内容取自总库节点 ``description`` 的五个子字段（概念 / 公式定理 / 适用条件 /
    常见误区 / 备注），并带只读元信息：节点名称与类型、学科与学段、审核状态、
    内容版本号、出处签（``sources``）与更新时间。本模型只读，不提供任何写入；
    总库内容修改仍走既有节点 PATCH 与把关台流程。
    """

    node_id: str
    name: str
    node_type: NodeType
    subject: Subject
    stage: Stage
    status: NodeStatus
    version: int
    description: NodeDescription
    sources: list[str]
    updated_at: str


class KnowledgeSummaryCardListOut(_StrictModel):
    """知识总结卡聚合列表：``items`` 按 ``node_id`` 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[KnowledgeSummaryCardOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class KnowledgeSummaryCardBatchQuery(_StrictModel):
    """按节点 ID 批量查询总结卡正文的请求体：1..200 个非空 ID（服务端去重并保留顺序）。"""

    node_ids: list[NonEmptyItem] = Field(min_length=1, max_length=200)


class KnowledgeSummaryCardBatchOut(_StrictModel):
    """批量查询结果：``items`` 按请求中的首次出现顺序排列；不存在的 ID 放入 ``missing_ids``。"""

    items: list[KnowledgeSummaryCardOut]
    missing_ids: list[str] = Field(default_factory=list)


__all__ = [
    "ExamFrequency",
    "KnowledgeEdgeCreate",
    "KnowledgeEdgeListOut",
    "KnowledgeEdgeOut",
    "KnowledgeEdgeUpdate",
    "KnowledgeNodeCreate",
    "KnowledgeNodeListOut",
    "KnowledgeNodeOut",
    "KnowledgeNodeUpdate",
    "KnowledgeSummaryCardBatchOut",
    "KnowledgeSummaryCardBatchQuery",
    "KnowledgeSummaryCardListOut",
    "KnowledgeSummaryCardOut",
    "NodeDescription",
    "NodeStatus",
    "NodeType",
    "NonEmptyItem",
    "RelationType",
    "Stage",
    "Subject",
    "SupplementaryMapping",
    "TeachingPath",
    "TextbookMapping",
    "default_node_description",
]
