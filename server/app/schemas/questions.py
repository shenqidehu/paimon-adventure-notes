"""题库题目（questions）的 Pydantic v2 请求/响应模型与枚举。

字段、枚举与子结构严格对应 ``shared/schemas/question.schema.json``（24 个字段）；
枚举补充说明见 ``shared/README.md`` 第 3 节第 5 条；内联评分细则的采分点字段与
``shared/schemas/rubric.schema.json`` 一致。所有模型 ``extra="forbid"`` 拒绝未知字段。

子模型约定（同 D4 知识库模型范式，Lead 2026-12-29 裁决统一严格口径）：
- 所有子模型的全部 Schema ``required`` 子字段都没有默认值：显式提供子对象时必须给全
  （缺任一子字段 422、多余字段 422）；可为 null 的子字段（``AnalysisStep.basis``、
  ``Analysis.note``、``ScoringPoint`` 的 ``deduction_conditions``/``norm_requirements``、
  ``InlineRubric.rubric_id``/``total_points``、``Variation.parent_id``、``QuestionAiInfo``
  的五个可空字段）也要显式写出，值可为 null。
- 只有省略整个顶层子对象（``analysis``/``rubric``/``ai_info``）时才由 Create 的默认工厂
  补出完整合法对象；``stem`` 在 Create 中必填（无默认，三个子字段齐全）；``variation``
  省略或显式为 null 表示无变式关系。
- ``ai_info.generated_at`` 使用 :data:`app.schemas.sources.DateTimeUTC`：验证时要求带时区
  （拒绝 naive 时间）并转为 UTC；JSON 序列化输出 UTC 毫秒字符串。

PATCH 请求用 ``model_fields_set`` 区分“未提供”与“显式 null”：可空字段 ``variation`` 与
``owner_account_id`` 显式 null 表示清空；其余 16 个不可空字段显式 null 被拒绝（422）。
``status`` 是服务端管理的审核状态，只能经把关台流转，PATCH 传入 ``status`` 即 422。
时间字段（``created_at``/``updated_at``）为存库的 UTC ISO 8601 毫秒字符串，原样读写。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.sources import DateTimeUTC


class QuestionSubject(StrEnum):
    """学科（10 项，与 knowledge_node.subject 同值）。"""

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


class QuestionForm(StrEnum):
    """作答形式（FR-10）：选择/填空/解答/实验。"""

    CHOICE = "choice"
    FILL_BLANK = "fill_blank"
    SOLUTION = "solution"
    EXPERIMENT = "experiment"


class QuestionDifficulty(StrEnum):
    """难度标签（5 项）：基础/中档/高考压轴/强基·清北参考/拓展。"""

    BASIC = "basic"
    MEDIUM = "medium"
    GAOKAO_FINAL = "gaokao_final"
    QIANGJI_REFERENCE = "qiangji_reference"
    EXTENSION = "extension"


class QuestionStatus(StrEnum):
    """审核状态（6 项）：草稿/待审/通过/修改后通过/驳回/下架。"""

    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    APPROVED_WITH_CHANGES = "approved_with_changes"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class QuestionOwnership(StrEnum):
    """归属（FR-12）：仅本地 / 个人库 / 总库。"""

    LOCAL = "local"
    PERSONAL = "personal"
    GLOBAL = "global"


class VariationType(StrEnum):
    """变式类型（6 项）：原题/A 换数据/B 换条件/C 换情境或结构/同类型题/同方法难题。"""

    ORIGINAL = "original"
    VARIANT_A = "variant_a"
    VARIANT_B = "variant_b"
    VARIANT_C = "variant_c"
    SAME_TYPE = "same_type"
    SAME_METHOD_HARD = "same_method_hard"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


#: 字符串列表项：至少 1 个字符（与 Schema 的 ``minLength: 1`` 一致，不额外收紧）。
NonEmptyItem = Annotated[str, Field(min_length=1)]

#: 可空的非空字符串（如 ``owner_account_id``）：null 允许，非 null 时至少 1 个字符。
NullableNonEmptyItem = Annotated[str, Field(min_length=1)] | None


class Stem(_StrictModel):
    """题干：文本 + LaTeX 片段 + 图形引用；三个子字段全部必填（无默认）。

    ``text`` 至少 1 个字符；``latex`` 的每一项只要求是字符串（Schema 的 ``items``
    无 ``minLength``，允许空串）；``figure_refs`` 每项至少 1 个字符。最小创建也必须
    给出全部三个子字段：``{"text": "...", "latex": [], "figure_refs": []}``。
    """

    text: NonEmptyItem
    latex: list[str]
    figure_refs: list[NonEmptyItem]


class QuestionOption(_StrictModel):
    """选项：标号与内容都必填且至少 1 个字符。"""

    key: NonEmptyItem
    content: NonEmptyItem


class AnalysisStep(_StrictModel):
    """分步解析的一步：``index``（>=1）、``content``、``basis`` 三个子字段全部必填。

    ``basis`` 可为 null，但必须显式出现。
    """

    index: int = Field(ge=1)
    content: NonEmptyItem
    basis: str | None


class Analysis(_StrictModel):
    """分步解析：``steps`` 与 ``note`` 两个子字段全部必填（``note`` 可为 null）。

    省略整个 ``analysis`` 时由 :func:`default_analysis` 补出 ``steps=[]``、``note=None``。
    """

    steps: list[AnalysisStep]
    note: str | None


def default_analysis() -> Analysis:
    """返回默认解析：``steps=[]``、``note=None``（每次返回新对象）。"""
    return Analysis(steps=[], note=None)


class ScoringPoint(_StrictModel):
    """采分点：六个子字段全部必填（与 Schema 的 ``required`` 一致，可空字段也要显式写出）。

    ``points`` 为非负有限数值；``deduction_conditions``/``norm_requirements`` 可为 null。
    """

    id: NonEmptyItem
    description: NonEmptyItem
    points: float = Field(ge=0, allow_inf_nan=False)
    award_conditions: NonEmptyItem
    deduction_conditions: str | None
    norm_requirements: str | None


class InlineRubric(_StrictModel):
    """内联评分细则：``rubric_id``/``total_points``/``scoring_points`` 三个子字段全部必填。

    ``rubric_id``/``total_points`` 可为 null；``total_points`` 非 null 时为非负有限数值；
    非主观题允许 ``scoring_points=[]``，但必须显式出现。省略整个 ``rubric`` 时由
    :func:`default_inline_rubric` 补出完整默认对象。
    """

    rubric_id: str | None
    total_points: float | None = Field(ge=0, allow_inf_nan=False)
    scoring_points: list[ScoringPoint]


def default_inline_rubric() -> InlineRubric:
    """返回默认内联评分细则：``rubric_id=None``、``total_points=None``、``scoring_points=[]``。"""
    return InlineRubric(rubric_id=None, total_points=None, scoring_points=[])


class Variation(_StrictModel):
    """变式关系：``parent_id``、``variation_type``、``change_note`` 三个子字段全部必填。

    ``parent_id`` 可为 null，但必须显式出现；``change_note`` 是 Schema required 字段：
    即使 ``variation_type=original`` 也要给出非空说明性文本（如“原题”）。整体关系为
    “无关系题”时顶层 ``variation`` 直接为 null（或省略）。
    """

    parent_id: str | None
    variation_type: VariationType
    change_note: NonEmptyItem


class QuestionAiInfo(_StrictModel):
    """AI 信息：六个子字段全部必填（省略整个 ``ai_info`` 时由默认工厂补全）。

    ``generated`` 为布尔；其余五个子字段可为 null。``generated_at`` 要求带时区（拒绝
    naive 时间），验证后转 UTC，JSON 序列化输出 UTC 毫秒字符串。
    """

    generated: bool
    model: str | None
    prompt_version: str | None
    generated_at: DateTimeUTC | None
    validated: bool | None
    notes: str | None


def default_question_ai_info() -> QuestionAiInfo:
    """返回默认 AI 信息：``generated=False``，其余五个子字段全为 null。"""
    return QuestionAiInfo(
        generated=False,
        model=None,
        prompt_version=None,
        generated_at=None,
        validated=None,
        notes=None,
    )


class QuestionCreate(_StrictModel):
    """创建题目的请求体（201）。

    必填：``subject``、``question_form``、``stem``（``text``/``latex``/``figure_refs``
    三个子字段齐全）、``answer``（至少 1 字符）。
    默认：``options=[]``、``analysis`` 默认对象（``steps=[]``/``note=None``）、``rubric``
    默认对象、各标签列表为空数组、``difficulty=basic``、``variation=None``、``ai_info``
    默认对象、``ownership=local``、``owner_account_id=None``、``original_image_refs=[]``。
    默认值只在“省略整个子对象”时生效；显式提供 ``analysis``/``rubric``/``variation``/
    ``ai_info`` 时必须给全对应子字段（缺任一 422）。

    不接受服务端管理的 ``id``/``content_hash``/``status``/``version``/``created_at``/
    ``updated_at``（``extra="forbid"`` → 422）。创建后 ``status`` 固定 ``draft``、
    ``version`` 为 1、``content_hash`` 由服务端按规范化口径计算。
    """

    subject: QuestionSubject
    question_form: QuestionForm
    stem: Stem
    options: list[QuestionOption] = Field(default_factory=list)
    answer: NonEmptyItem
    analysis: Analysis = Field(default_factory=default_analysis)
    rubric: InlineRubric = Field(default_factory=default_inline_rubric)
    knowledge_points: list[NonEmptyItem] = Field(default_factory=list)
    question_types: list[NonEmptyItem] = Field(default_factory=list)
    thinking_methods: list[NonEmptyItem] = Field(default_factory=list)
    literacies: list[NonEmptyItem] = Field(default_factory=list)
    difficulty: QuestionDifficulty = QuestionDifficulty.BASIC
    sources: list[NonEmptyItem] = Field(default_factory=list)
    variation: Variation | None = None
    ai_info: QuestionAiInfo = Field(default_factory=default_question_ai_info)
    ownership: QuestionOwnership = QuestionOwnership.LOCAL
    owner_account_id: NullableNonEmptyItem = None
    original_image_refs: list[NonEmptyItem] = Field(default_factory=list)


#: 题目 PATCH 中不可为 null 的字段（可省略，但显式 null 会被拒绝）。
_QUESTION_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "subject",
    "question_form",
    "stem",
    "options",
    "answer",
    "analysis",
    "rubric",
    "knowledge_points",
    "question_types",
    "thinking_methods",
    "literacies",
    "difficulty",
    "sources",
    "ai_info",
    "ownership",
    "original_image_refs",
)


class QuestionUpdate(_StrictModel):
    """PATCH 题目的请求体：只有提供的字段会被更新。

    所有字段可省略（默认 None）；用 ``model_fields_set`` 区分“未提供”与“显式 null”。
    可空字段 ``variation`` 与 ``owner_account_id`` 显式 null 表示清空（``variation: null``
    清除变式关系；``owner_account_id: null`` 清空归属账号）；其余 16 个不可空字段显式
    null 被拒绝（422）。``content_hash`` 由服务端在改动哈希输入字段时重算，不可直接提交；
    ``status`` 是服务端管理的审核状态，只能经把关台流转，传入即 422；不允许
    ``id``/``content_hash``/``status``/``version``/``created_at``/``updated_at``
    （``extra="forbid"`` → 422）。显式提供 ``stem``/``analysis``/``rubric``/``variation``
    （非 null）/``ai_info`` 时同样要求对应子字段齐全（缺任一 422）；省略整个子对象表示
    不修改该字段。全部字段省略即 ``{}``，由 API 返回 400 ``EMPTY_UPDATE``。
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
        for field_name in _QUESTION_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class QuestionOut(_StrictModel):
    """题目的完整响应表示：与 ``question.schema.json`` 的 24 个字段一一对应。"""

    id: str
    subject: QuestionSubject
    question_form: QuestionForm
    stem: Stem
    options: list[QuestionOption]
    answer: str
    analysis: Analysis
    rubric: InlineRubric
    knowledge_points: list[str]
    question_types: list[str]
    thinking_methods: list[str]
    literacies: list[str]
    difficulty: QuestionDifficulty
    sources: list[str]
    variation: Variation | None
    ai_info: QuestionAiInfo
    status: QuestionStatus
    ownership: QuestionOwnership
    owner_account_id: str | None
    content_hash: str
    original_image_refs: list[str]
    version: int
    created_at: str
    updated_at: str


class QuestionListOut(_StrictModel):
    """题目列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[QuestionOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "Analysis",
    "AnalysisStep",
    "InlineRubric",
    "NonEmptyItem",
    "NullableNonEmptyItem",
    "QuestionAiInfo",
    "QuestionCreate",
    "QuestionDifficulty",
    "QuestionForm",
    "QuestionListOut",
    "QuestionOption",
    "QuestionOut",
    "QuestionOwnership",
    "QuestionStatus",
    "QuestionSubject",
    "QuestionUpdate",
    "ScoringPoint",
    "Stem",
    "Variation",
    "VariationType",
    "default_analysis",
    "default_inline_rubric",
    "default_question_ai_info",
]
