"""S3 内容写接口（rubrics / question_types 草稿创建与更新）的 Pydantic v2 请求模型。

本模块只定义写请求模型；响应模型复用既有只读 Schema：

- :class:`RubricCreate` / :class:`RubricUpdate`：评分细则草稿创建 / 部分更新请求体。
- :class:`QuestionTypeCreate` / :class:`QuestionTypeUpdate`：题型卡草稿创建 / 部分更新请求体。

统一约定（与 ``app.schemas.questions`` / ``app.schemas.teaching_paths`` 一致）：

- 所有模型 ``extra="forbid"``：未知字段（包括客户端不得指定的 ``id``/``status``/``version``/
  ``created_at``/``updated_at``）一律 422 ``VALIDATION_ERROR``。
- 子模型复用既有严格模型（``ScoringPoint``/``SimilarityPoints``/``SolutionFlowStep``/
  ``PitfallsAndNorms``/``DifficultyRange``/``QuestionAiInfo``），显式提供子对象时必须给全
  其 Schema ``required`` 子字段（省略整个可默认子对象才走默认工厂）。
- 服务端管理字段：``status`` 固定由服务端置为 ``draft``，之后只能经把关台
  （``/api/v1/reviews/...``）流转；``version`` 创建为 1，每次成功 PATCH（以及把关台流转）
  自增 1；``created_at``/``updated_at`` 由服务端 UTC 毫秒时间写入。
- PATCH 用 ``model_fields_set`` 区分“未提供”与“显式 null”：``RubricUpdate.question_id``
  显式 null 表示解绑为通用评分细则；其余字段显式 null 被拒绝（422）。空 ``{}`` 由 API 层
  返回 400 ``EMPTY_UPDATE``。
- 跨字段业务规则（采分点总分、步骤编号、难度区间顺序）由仓储层在事务内校验。
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.knowledge import ExamFrequency
from app.schemas.question_types import (
    DifficultyRange,
    PitfallsAndNorms,
    SimilarityPoints,
    SolutionFlowStep,
)
from app.schemas.questions import (
    NonEmptyItem,
    QuestionAiInfo,
    QuestionDifficulty,
    QuestionForm,
    QuestionSubject,
    ScoringPoint,
    default_question_ai_info,
)


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class RubricCreate(_StrictModel):
    """创建评分细则草稿（POST /api/v1/rubrics）的请求体。

    必填：``scoring_points``（至少 1 项）、``total_points``（非负有限数值）。
    默认：``question_id=None``（通用评分细则）、``basis_sources=[]``、``ai_info`` 默认对象
    （``generated=False``，其余子字段为 null）。新行固定 ``status="draft"``、``version=1``；
    ``question_id`` 非 null 时必须是已存在题目的 ID，且该题尚无评分细则（否则 409）。
    """

    question_id: NonEmptyItem | None = None
    scoring_points: list[ScoringPoint] = Field(min_length=1)
    total_points: float = Field(ge=0, allow_inf_nan=False)
    basis_sources: list[NonEmptyItem] = Field(default_factory=list)
    ai_info: QuestionAiInfo = Field(default_factory=default_question_ai_info)


#: RubricUpdate 中不可为 null 的字段（可省略，但显式 null 会被拒绝）。
_RUBRIC_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "scoring_points",
    "total_points",
    "basis_sources",
    "ai_info",
)


class RubricUpdate(_StrictModel):
    """PATCH 评分细则草稿（PATCH /api/v1/rubrics/{id}）的请求体。

    所有字段可省略；只有显式提供的字段被替换（子对象整体替换，不做深合并）。
    ``question_id`` 显式 null 表示解绑为通用评分细则；其余字段显式 null 被拒绝（422）。
    客户端不得传 ``id``/``status``/``version``/``created_at``/``updated_at``（422）。
    """

    question_id: NonEmptyItem | None = None
    scoring_points: Annotated[list[ScoringPoint], Field(min_length=1)] | None = None
    total_points: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    basis_sources: list[NonEmptyItem] | None = None
    ai_info: QuestionAiInfo | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _RUBRIC_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class QuestionTypeCreate(_StrictModel):
    """创建题型卡草稿（POST /api/v1/question-types）的请求体。

    必填：``name``、``subject``、``similarity_points``、``pitfalls_and_norms``、
    ``difficulty_range``、``exam_frequency``。默认：``applicable_forms=[]``、
    ``knowledge_points=[]``、``thinking_methods=[]``、``question_signals=[]``、
    ``solution_flow=[]``、``typical_question_ids=[]``、``sources=[]``、``ai_info`` 默认对象。
    新行固定 ``status="draft"``、``version=1``；``id`` 由服务端生成。
    """

    name: NonEmptyItem
    subject: QuestionSubject
    applicable_forms: list[QuestionForm] = Field(default_factory=list)
    knowledge_points: list[NonEmptyItem] = Field(default_factory=list)
    thinking_methods: list[NonEmptyItem] = Field(default_factory=list)
    question_signals: list[NonEmptyItem] = Field(default_factory=list)
    similarity_points: SimilarityPoints
    solution_flow: list[SolutionFlowStep] = Field(default_factory=list)
    pitfalls_and_norms: PitfallsAndNorms
    difficulty_range: DifficultyRange
    exam_frequency: ExamFrequency
    typical_question_ids: list[NonEmptyItem] = Field(default_factory=list)
    sources: list[NonEmptyItem] = Field(default_factory=list)
    ai_info: QuestionAiInfo = Field(default_factory=default_question_ai_info)


#: QuestionTypeUpdate 中全部字段都不可为 null（可省略，但显式 null 会被拒绝）。
_QUESTION_TYPE_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "name",
    "subject",
    "applicable_forms",
    "knowledge_points",
    "thinking_methods",
    "question_signals",
    "similarity_points",
    "solution_flow",
    "pitfalls_and_norms",
    "difficulty_range",
    "exam_frequency",
    "typical_question_ids",
    "sources",
    "ai_info",
)


class QuestionTypeUpdate(_StrictModel):
    """PATCH 题型卡草稿（PATCH /api/v1/question-types/{id}）的请求体。

    所有字段可省略；只有显式提供的字段被替换（子对象与列表整体替换，不做深合并）。
    任一字段显式 null 被拒绝（422）。客户端不得传 ``id``/``status``/``version``/
    ``created_at``/``updated_at``（422）。
    """

    name: NonEmptyItem | None = None
    subject: QuestionSubject | None = None
    applicable_forms: list[QuestionForm] | None = None
    knowledge_points: list[NonEmptyItem] | None = None
    thinking_methods: list[NonEmptyItem] | None = None
    question_signals: list[NonEmptyItem] | None = None
    similarity_points: SimilarityPoints | None = None
    solution_flow: list[SolutionFlowStep] | None = None
    pitfalls_and_norms: PitfallsAndNorms | None = None
    difficulty_range: DifficultyRange | None = None
    exam_frequency: ExamFrequency | None = None
    typical_question_ids: list[NonEmptyItem] | None = None
    sources: list[NonEmptyItem] | None = None
    ai_info: QuestionAiInfo | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _QUESTION_TYPE_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


#: 难度标签从低到高的顺序（与 ``tools/content_pack/common.py`` 一致）。
DIFFICULTY_ORDER: tuple[QuestionDifficulty, ...] = (
    QuestionDifficulty.BASIC,
    QuestionDifficulty.MEDIUM,
    QuestionDifficulty.GAOKAO_FINAL,
    QuestionDifficulty.QIANGJI_REFERENCE,
    QuestionDifficulty.EXTENSION,
)

__all__ = [
    "DIFFICULTY_ORDER",
    "QuestionTypeCreate",
    "QuestionTypeUpdate",
    "RubricCreate",
    "RubricUpdate",
]
