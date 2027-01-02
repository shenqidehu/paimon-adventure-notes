"""题型卡（question_types）的 Pydantic v2 响应模型。

字段严格对应 ``shared/schemas/question_type.schema.json``（19 个字段，
``additionalProperties: false``）：``id``/``name``/``subject``/``applicable_forms``/
``knowledge_points``/``thinking_methods``/``question_signals``/``similarity_points``/
``solution_flow``/``pitfalls_and_norms``/``difficulty_range``/``exam_frequency``/
``typical_question_ids``/``status``/``version``/``sources``/``ai_info``/``created_at``/
``updated_at``。所有模型 ``extra="forbid"`` 拒绝未知字段；嵌套对象（``similarity_points``/
``solution_flow`` 的每一步/``pitfalls_and_norms``/``difficulty_range``/``ai_info``）的
Schema ``required`` 子字段全部必填，可空子字段（``pitfall``）也要显式出现。

枚举复用既有定义：``subject`` 用 :class:`app.schemas.questions.QuestionSubject`（10 项），
``applicable_forms`` 的项用 :class:`app.schemas.questions.QuestionForm`（4 项），
``difficulty_range`` 的 ``min``/``max`` 用 :class:`app.schemas.questions.QuestionDifficulty`
（5 项），``exam_frequency`` 用 :class:`app.schemas.knowledge.ExamFrequency`（4 项），
``status`` 用 :class:`app.schemas.rubrics.ContentStatus`（6 项）。时间字段复用
:data:`app.schemas.sources.DateTimeUTC`（存库 UTC 毫秒字符串，JSON 输出 UTC 毫秒字符串）。

本模块只定义读接口的响应模型（列表与详情），不定义写请求模型：题型卡的写入由
q1-content-v1 内容补全包导入器负责，审核流转走既有把关台。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.knowledge import ExamFrequency
from app.schemas.questions import (
    NonEmptyItem,
    QuestionAiInfo,
    QuestionDifficulty,
    QuestionForm,
    QuestionSubject,
)
from app.schemas.rubrics import ContentStatus
from app.schemas.sources import DateTimeUTC


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class SimilarityPoints(_StrictModel):
    """相似点：五个子字段全部必填（与 Schema 的 ``required`` 一致）。

    ``stem_structure``/``known_asked``/``key_conditions``/``asking_style`` 为字符串
    （Schema 未设 ``minLength``，不额外收紧）；``common_traps`` 为字符串数组。
    """

    stem_structure: str
    known_asked: str
    key_conditions: str
    asking_style: str
    common_traps: list[str]


class SolutionFlowStep(_StrictModel):
    """做题流程的一步：``step``/``action``/``basis``/``pitfall`` 四个子字段全部必填。

    ``step`` 为不小于 1 的整数；``action``/``basis`` 至少 1 个字符；``pitfall`` 可为
    null，但必须显式出现。
    """

    step: int = Field(ge=1)
    action: NonEmptyItem
    basis: NonEmptyItem
    pitfall: str | None


class PitfallsAndNorms(_StrictModel):
    """易错与规范：``common_mistakes`` 与 ``normative_requirements`` 两个数组全部必填。"""

    common_mistakes: list[NonEmptyItem]
    normative_requirements: list[NonEmptyItem]


class DifficultyRange(_StrictModel):
    """难度区间：``min``/``max`` 均为 5 项难度枚举，两个子字段全部必填。

    响应模型只校验枚举取值；``min`` 不高于 ``max`` 的区间顺序由内容包校验器负责。
    """

    min: QuestionDifficulty
    max: QuestionDifficulty


class QuestionTypeOut(_StrictModel):
    """题型卡完整响应表示：与 ``question_type.schema.json`` 的 19 个字段一一对应。"""

    id: NonEmptyItem
    name: NonEmptyItem
    subject: QuestionSubject
    applicable_forms: list[QuestionForm]
    knowledge_points: list[NonEmptyItem]
    thinking_methods: list[NonEmptyItem]
    question_signals: list[NonEmptyItem]
    similarity_points: SimilarityPoints
    solution_flow: list[SolutionFlowStep]
    pitfalls_and_norms: PitfallsAndNorms
    difficulty_range: DifficultyRange
    exam_frequency: ExamFrequency
    typical_question_ids: list[NonEmptyItem]
    status: ContentStatus
    version: int = Field(ge=1)
    sources: list[NonEmptyItem]
    ai_info: QuestionAiInfo
    created_at: DateTimeUTC
    updated_at: DateTimeUTC


class QuestionTypeListOut(_StrictModel):
    """题型卡列表响应：``items`` 按 id 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[QuestionTypeOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "DifficultyRange",
    "PitfallsAndNorms",
    "QuestionTypeListOut",
    "QuestionTypeOut",
    "SimilarityPoints",
    "SolutionFlowStep",
]
