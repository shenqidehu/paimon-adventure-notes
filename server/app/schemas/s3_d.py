"""S3-D 功能闭环（回响四阶 / 练习会话 / 批阅台 / 选题单 / 新题型落库）的 Pydantic v2 模型。

约定（与 ``app.schemas.s3_notes`` / ``app.schemas.s3_content`` 一致）：

- 所有模型 ``extra="forbid"``：未知字段（含 ``user_id``/``id``/``version``/``created_at`` 等
  服务端管理字段）一律 422 ``VALIDATION_ERROR``。
- 请求模型用 ``model_fields_set`` 区分“未提供”与“显式 null”：可空字段显式 null 表示清空
  （如 ``EchoItemUpdate.reason``、``GradingSessionUpdate.recognized_text``）；不可空字段显式
  null 由 ``model_validator`` 拒绝（422）。
- 响应模型的时间字段为存库的 UTC ISO 8601 毫秒字符串，原样读写。
- 新题型状态复用 :class:`app.schemas.rubrics.ContentStatus`（6 项审核状态）；本模块的写接口
  不能直接设置 ``status``（创建固定 ``draft``，PATCH 不含该字段）。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from app.schemas.questions import QuestionAiInfo, default_question_ai_info
from app.schemas.rubrics import ContentStatus

#: 资源 ID 文本（非空、防御性长度上限；正常 ID 远小于此值）。
IdText = Annotated[str, Field(min_length=1, max_length=200)]
#: 错因/备注文本上限（与迁移 0009 的 CHECK 一致）。
EchoReason = Annotated[str, Field(max_length=2000)]
#: 识别文本上限（与迁移 0009 的 CHECK 一致）。
RecognizedText = Annotated[str, Field(max_length=50000)]
#: 练习会话标题（1..200 字符）。
PracticeTitle = Annotated[str, Field(min_length=1, max_length=200)]
#: 选题单标题（1..200 字符）。
SheetTitle = Annotated[str, Field(min_length=1, max_length=200)]
#: 新题型标题（1..200 字符）。
NqtTitle = Annotated[str, Field(min_length=1, max_length=200)]
#: 新题型章节/分类标签（可空；非空时 1..100 字符）。
TagText = Annotated[str, Field(min_length=1, max_length=100)]
#: 新题型三段正文（新在哪 / 考什么 / 怎么做；1..5000 字符）。
LongText = Annotated[str, Field(min_length=1, max_length=5000)]
#: 批阅摘要条目（1..500 字符）。
SummaryItem = Annotated[str, Field(min_length=1, max_length=500)]
#: 批阅摘要自由文本（最多 10000 字符）。
SummaryLongText = Annotated[str, Field(max_length=10000)]
#: 批阅摘要短评/备注（最多 2000 字符）。
SummaryShortText = Annotated[str, Field(max_length=2000)]


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# 回响四阶
# ---------------------------------------------------------------------------


class EchoSource(StrEnum):
    """回响条目来源：手动加入 / 练习错题 / 批阅台写回。"""

    MANUAL = "manual"
    PRACTICE = "practice"
    GRADING = "grading"


class EchoStatus(StrEnum):
    """回响条目状态：待重做 / 重做中 / 已掌握 / 已丢弃。"""

    PENDING = "pending"
    DOING = "doing"
    MASTERED = "mastered"
    DROPPED = "dropped"


class EchoItemCreate(_StrictModel):
    """加入回响（POST /api/v1/echo/items）的请求体。

    ``question_id`` 必填且必须存在；``source`` 默认 ``manual``；``reason`` 为错因/备注
    （可空）。同一账号同一题已有 active（未 ``dropped``）条目时幂等返回已有条目，不重复建。
    """

    question_id: IdText
    source: EchoSource = EchoSource.MANUAL
    reason: EchoReason | None = None


class EchoItemUpdate(_StrictModel):
    """PATCH 回响条目（PATCH /api/v1/echo/items/{item_id}）的请求体。

    可改 ``status``（pending/doing/mastered/dropped）与 ``reason``（错因/备注；显式 null
    清空）。``stage`` 只能经 ``POST .../advance`` 改变。空 ``{}`` → 400 ``EMPTY_UPDATE``。
    """

    status: EchoStatus | None = None
    reason: EchoReason | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_status(self) -> Self:
        """``status`` 不可显式 null（省略表示不修改）。"""
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status 不能为 null")
        return self


class EchoAdvanceRequest(_StrictModel):
    """推进一阶（POST /api/v1/echo/items/{item_id}/advance）的请求体。

    ``passed=true``：通过 → ``stage+1``（stage 4 通过 → ``mastered``）；``passed=false``：
    不通过 → 回落一阶（``stage=max(1, stage-1)``），状态置 ``doing``。可选 ``note`` 提供时
    覆盖错因/备注。
    """

    passed: bool
    note: EchoReason | None = None


class EchoItemOut(_StrictModel):
    """回响条目响应（不含 ``user_id``）。"""

    id: str
    question_id: str
    source: EchoSource
    stage: int = Field(ge=1, le=4)
    status: EchoStatus
    reason: str | None
    created_at: str
    updated_at: str


class EchoItemUpsertOut(_StrictModel):
    """加入回响的响应：``created=true`` 表示新建，``false`` 表示命中已有 active 条目。"""

    created: bool
    item: EchoItemOut


class EchoItemListOut(_StrictModel):
    """回响列表：``items`` 按 ``id`` 升序；``next_cursor`` 为下一页游标或 null。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不受分页影响）。
    """

    items: list[EchoItemOut]
    next_cursor: str | None = None
    total: int = Field(ge=0)


class EchoSummaryOut(_StrictModel):
    """回响汇总：各 stage/status 计数（供浮卡「回响待重做 N 题」）。

    ``active`` = 未 dropped 的条目数；``to_redo`` = ``pending + doing``（待重做）；
    ``by_stage`` 统计未 dropped 条目的 stage 分布（含 mastered）；``by_status`` 统计全部状态。
    """

    total: int
    active: int
    to_redo: int
    pending: int
    doing: int
    mastered: int
    dropped: int
    by_stage: dict[str, int]
    by_status: dict[str, int]


# ---------------------------------------------------------------------------
# 练习会话 / 热身小练
# ---------------------------------------------------------------------------


class PracticeMode(StrEnum):
    """练习模式：热身小练 / 回响练习 / 专注练习。"""

    WARMUP = "warmup"
    ECHO = "echo"
    FOCUS = "focus"


class PracticeSessionStatus(StrEnum):
    """练习会话状态：进行中 / 已交卷。"""

    ACTIVE = "active"
    FINISHED = "finished"


class PracticeSessionCreate(_StrictModel):
    """创建练习会话（POST /api/v1/practice/sessions）的请求体。

    ``count`` 为 5..10（省略默认 5）；显式 ``question_ids`` 优先（去重保序，1..10 题，
    此时忽略 ``count``）。未给 ``question_ids`` 时从 ``questions`` 表随机抽 ``count`` 道
    ``status=approved`` 的题，不足返回 409 ``PRACTICE_INSUFFICIENT_QUESTIONS``。
    """

    mode: PracticeMode = PracticeMode.WARMUP
    count: int | None = Field(default=None, ge=5, le=10)
    question_ids: list[IdText] | None = Field(default=None, max_length=10)
    title: PracticeTitle | None = None


class PracticeAnswerCreate(_StrictModel):
    """提交一题作答（POST /api/v1/practice/sessions/{id}/answers）的请求体。

    ``answer`` 为任意 JSON 值（文本/数字/布尔/数组/对象/null）。客观题（choice/fill_blank）
    由服务端自动判分；主观题（solution/experiment）不自动判分（``is_correct=null``）。
    """

    question_id: IdText
    answer: JsonValue


class PracticeFinishRequest(_StrictModel):
    """交卷（POST /api/v1/practice/sessions/{id}/finish）的可选请求体。

    ``echo_wrong=true`` 时把自动判为错误的题写入回响（``source="practice"``；幂等，已
    active 的题不重复建）。默认 false。交卷本身幂等：重复交卷返回同一份汇总。
    """

    echo_wrong: bool = False


class PracticeSessionOut(_StrictModel):
    """练习会话摘要（不含题目内容与作答）。"""

    id: str
    mode: PracticeMode
    title: str
    question_ids: list[str]
    status: PracticeSessionStatus
    created_at: str
    finished_at: str | None


class PracticeSessionListOut(_StrictModel):
    """练习会话列表：``items`` 按 ``id`` 升序；``next_cursor`` 为下一页游标或 null。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不受分页影响）。
    """

    items: list[PracticeSessionOut]
    next_cursor: str | None = None
    total: int = Field(ge=0)


class PracticeQuestionOut(_StrictModel):
    """练习会话中的题目（不含答案/解析/评分细则）。"""

    id: str
    subject: str
    question_form: str
    stem: dict[str, Any]
    options: list[dict[str, Any]]
    difficulty: str
    knowledge_points: list[str]
    question_types: list[str]
    status: str


class PracticeAnswerOut(_StrictModel):
    """一次作答记录（``order`` 为提交顺序，从 1 起；``is_correct=null`` 表示不自动判分）。"""

    id: str
    session_id: str
    question_id: str
    answer: JsonValue
    is_correct: bool | None
    submitted_at: str
    order: int


class PracticeSessionDetailOut(PracticeSessionOut):
    """练习会话详情：含题目列表与已提交的作答（按提交顺序）。"""

    questions: list[PracticeQuestionOut]
    answers: list[PracticeAnswerOut]


class PracticeSummaryOut(_StrictModel):
    """交卷汇总：对错/得分/用时（每题 1 分；主观题未判分计入 ``pending``）。"""

    session_id: str
    status: PracticeSessionStatus
    total: int
    answered: int
    correct: int
    wrong: int
    pending: int
    unanswered: int
    score: float
    max_score: float
    accuracy: float | None
    started_at: str
    finished_at: str | None
    duration_seconds: int


class PracticeFinishOut(_StrictModel):
    """交卷响应：汇总 + 会话详情（题目与作答）。"""

    summary: PracticeSummaryOut
    session: PracticeSessionDetailOut


# ---------------------------------------------------------------------------
# 批阅台（阅笺）
# ---------------------------------------------------------------------------


class GradingSessionStatus(StrEnum):
    """批阅会话状态：草稿（可改）/ 已定稿（只读）。"""

    DRAFT = "draft"
    FINALIZED = "finalized"


class GradingPointStatus(StrEnum):
    """采分点判定状态：得分（hit）/ 未得分（miss）/ 待定夺（pending）。"""

    HIT = "hit"
    MISS = "miss"
    PENDING = "pending"


class GradingSummary(_StrictModel):
    """阅笺摘要 JSON：错因归类 / 不规范处 / 建议写法 / 短评（各字段可省略）。"""

    error_categories: list[SummaryItem] = Field(default_factory=list, max_length=50)
    nonstandard_points: list[SummaryItem] = Field(default_factory=list, max_length=50)
    suggested_solution: SummaryLongText | None = None
    comment: SummaryShortText | None = None


class GradingSessionCreate(_StrictModel):
    """创建批阅会话（POST /api/v1/grading/sessions）的请求体。

    ``rubric_id`` 可选：显式给出时必须存在且绑定该题（或为通用细则）；未给出时尝试使用
    题目内联评分细则（``questions.rubric.scoring_points``）。两者都没有 → ``has_rubric=false``
    （不给分、无采分点）。``asset_id`` 可选（上传的答卷资产，必须存在）。
    """

    question_id: IdText
    rubric_id: IdText | None = None
    asset_id: IdText | None = None
    recognized_text: RecognizedText | None = None


class GradingSessionUpdate(_StrictModel):
    """PATCH 批阅会话（草稿）：改识别文本 / 阅笺摘要。空 ``{}`` → 400 ``EMPTY_UPDATE``。"""

    recognized_text: RecognizedText | None = None
    summary: GradingSummary | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_summary(self) -> Self:
        """``summary`` 不可显式 null（省略表示不修改）。"""
        if "summary" in self.model_fields_set and self.summary is None:
            raise ValueError("summary 不能为 null")
        return self


class GradingPointJudge(_StrictModel):
    """逐采分点判定（POST /api/v1/grading/sessions/{id}/points/{point_id}）的请求体。

    - ``status``：``hit``（得分）/ ``miss``（不得分）/ ``pending``（存疑待定夺）；
    - ``awarded_score``：得分（0..max_score）；显式 null 等价于置为 pending；
    - ``is_pending``：``true`` 等价于 ``status="pending"``；``false`` 表示必须离开 pending
      （需配合 ``status`` 或 ``awarded_score``）；
    - ``note`` / ``basis``：备注与依据（显式 null 清空）。

    语义：``miss`` 固定 0 分；``hit`` 必须 > 0 且不超过 max_score；``pending`` 清空得分。
    只给 ``awarded_score`` 时自动推导：0 → miss，>0 → hit。全部字段省略 → 400
    ``EMPTY_UPDATE``。空字段组合由 API 层 422 ``VALIDATION_ERROR``（``details.field``）。
    """

    status: GradingPointStatus | None = None
    awarded_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    is_pending: bool | None = None
    note: EchoReason | None = None
    basis: EchoReason | None = None


class GradingPointOut(_StrictModel):
    """采分点响应（``order`` 为 rubric 采分点顺序，从 1 起）。"""

    id: str
    session_id: str
    point_id: str
    order: int
    name: str
    max_score: float
    awarded_score: float | None
    status: GradingPointStatus
    note: str | None
    basis: str | None
    updated_at: str


class GradingSessionOut(_StrictModel):
    """批阅会话摘要（不含采分点列表）。"""

    id: str
    question_id: str
    rubric_id: str | None
    asset_id: str | None
    recognized_text: str | None
    status: GradingSessionStatus
    has_rubric: bool
    score: float | None
    full_score: float | None
    summary: GradingSummary
    echo_item_id: str | None
    writeback_at: str | None
    created_at: str
    updated_at: str
    finalized_at: str | None


class GradingSessionDetailOut(GradingSessionOut):
    """批阅会话详情：含逐采分点列表（按 ``order`` 升序）。"""

    points: list[GradingPointOut]


class GradingSessionListOut(_StrictModel):
    """批阅会话列表：``items`` 按 ``id`` 升序；``next_cursor`` 为下一页游标或 null。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不受分页影响）。
    """

    items: list[GradingSessionOut]
    next_cursor: str | None = None
    total: int = Field(ge=0)


class GradingWritebackRequest(_StrictModel):
    """写回回响（POST /api/v1/grading/sessions/{id}/writeback）的可选请求体。

    ``reason`` 可选：写回回响条目的错因/备注；省略时默认取摘要的 ``error_categories``
    拼接（无则固定文案）。空请求体与 ``{}`` 等价。
    """

    reason: EchoReason | None = None


class GradingWritebackOut(_StrictModel):
    """写回回响的响应：``created`` 表示本次新建了回响条目；``already_written`` 表示该
    批阅会话此前已写回且回响条目仍 active（幂等命中，不重复建）。
    """

    session_id: str
    echo_item_id: str
    created: bool
    already_written: bool
    echo_item: EchoItemOut


# ---------------------------------------------------------------------------
# 卷轴工坊：选题单 / 组卷
# ---------------------------------------------------------------------------


class SelectionSheetStatus(StrEnum):
    """选题单状态：草稿 / 已组卷 / 已归档（由 PATCH 维护；assemble 只读不改状态）。"""

    DRAFT = "draft"
    ASSEMBLED = "assembled"
    ARCHIVED = "archived"


class SelectionSheetCreate(_StrictModel):
    """创建选题单（POST /api/v1/selection-sheets）的请求体；``title`` 省略默认「未命名选题单」。"""

    title: SheetTitle | None = None


class SelectionSheetUpdate(_StrictModel):
    """PATCH 选题单：改标题 / 状态（均不可显式 null）。空 ``{}`` → 400 ``EMPTY_UPDATE``。"""

    title: SheetTitle | None = None
    status: SelectionSheetStatus | None = None

    @model_validator(mode="after")
    def _reject_explicit_null(self) -> Self:
        """``title``/``status`` 不可显式 null（省略表示不修改）。"""
        for field_name in ("title", "status"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class SelectionSheetItemAdd(_StrictModel):
    """向选题单加入题目（POST /api/v1/selection-sheets/{id}/items）的请求体。

    ``order`` 可选：省略追加到末尾；给出时插入到该位置（1..1000，超出范围钳制到末尾），
    其余条目顺序后移。同一题重复加入幂等（返回已有条目，不改顺序）。
    """

    question_id: IdText
    order: int | None = Field(default=None, ge=1, le=1000)


class SelectionSheetOut(_StrictModel):
    """选题单摘要（含条目数）。"""

    id: str
    title: str
    status: SelectionSheetStatus
    created_at: str
    updated_at: str
    item_count: int


class SelectionQuestionOut(_StrictModel):
    """选题单中的题目摘要（不含答案/解析；``estimated_score`` 为分值估计）。"""

    id: str
    subject: str
    question_form: str
    difficulty: str
    status: str
    stem: dict[str, Any]
    knowledge_points: list[str]
    question_types: list[str]
    estimated_score: float


class SelectionSheetItemOut(_StrictModel):
    """选题单条目：题目 + 顺序（``order`` 从 1 起连续）+ 加入时间。"""

    question_id: str
    order: int
    added_at: str
    question: SelectionQuestionOut


class SelectionSheetDetailOut(SelectionSheetOut):
    """选题单详情：摘要 + 条目列表（按 ``order`` 升序）。"""

    items: list[SelectionSheetItemOut]


class SelectionSheetListOut(_StrictModel):
    """选题单列表：``items`` 按 ``id`` 升序；``next_cursor`` 为下一页游标或 null。

    ``total`` 为满足过滤条件的总条数（``SELECT COUNT(*)``，不受分页影响）。
    """

    items: list[SelectionSheetOut]
    next_cursor: str | None = None
    total: int = Field(ge=0)


class AssembleGroupOut(_StrictModel):
    """组卷分组：``key`` 为知识点 ID / 题型 ID / 难度枚举，``label`` 为显示名。"""

    key: str
    label: str
    question_ids: list[str]
    count: int
    estimated_score: float


class SelectionGroupsOut(_StrictModel):
    """组卷的三种分组视图（同一题可属于多个知识点/题型，故各组题量之和可大于总题量）。"""

    by_knowledge_point: list[AssembleGroupOut]
    by_question_type: list[AssembleGroupOut]
    by_difficulty: list[AssembleGroupOut]


class AssembleQuestionOut(_StrictModel):
    """组卷结果中的一道题（按选题单顺序）。"""

    id: str
    order: int
    question_form: str
    difficulty: str
    knowledge_points: list[str]
    question_types: list[str]
    estimated_score: float


class SelectionAssembleOut(_StrictModel):
    """组卷结果（不落新表）：卷子结构 + 题量 + 总分估计 + 三种分组。"""

    sheet_id: str
    title: str
    question_count: int
    estimated_total_score: float
    groups: SelectionGroupsOut
    questions: list[AssembleQuestionOut]


# ---------------------------------------------------------------------------
# 新题型落库
# ---------------------------------------------------------------------------


class NewQuestionTypeCreate(_StrictModel):
    """创建新题型草稿（POST /api/v1/new-question-types）的请求体。

    ``source_question_ids`` 至少 1 个且每项指向已存在、已 ``approved`` 的题；
    ``related_question_type_ids`` 每项指向已存在且已 ``approved`` 的题型卡（均可为空数组）。
    新行固定 ``status="draft"``、``version=1``；``status`` 只能经把关台流转（不在请求体）。
    """

    title: NqtTitle
    chapter: TagText | None = None
    category: TagText | None = None
    source_question_ids: list[IdText] = Field(min_length=1, max_length=50)
    new_where: LongText
    test_what: LongText
    how_to_solve: LongText
    related_question_type_ids: list[IdText] = Field(default_factory=list, max_length=50)
    sources: list[IdText] = Field(default_factory=list, max_length=100)
    ai_info: QuestionAiInfo = Field(default_factory=default_question_ai_info)


#: NewQuestionTypeUpdate 中不可显式 null 的字段（可省略，但显式 null 会被拒绝）。
_NQT_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = (
    "title",
    "source_question_ids",
    "new_where",
    "test_what",
    "how_to_solve",
    "related_question_type_ids",
    "sources",
    "ai_info",
)


class NewQuestionTypeUpdate(_StrictModel):
    """PATCH 新题型（仅 ``draft``/``rejected`` 可改）：只有提供的字段被替换。

    ``chapter``/``category`` 显式 null 表示清空；其余字段显式 null 被拒绝（422）。空 ``{}``
    → 400 ``EMPTY_UPDATE``；客户端不得传 ``status``/``version``/``id``（422）。
    """

    title: NqtTitle | None = None
    chapter: TagText | None = None
    category: TagText | None = None
    source_question_ids: list[IdText] | None = Field(default=None, min_length=1, max_length=50)
    new_where: LongText | None = None
    test_what: LongText | None = None
    how_to_solve: LongText | None = None
    related_question_type_ids: list[IdText] | None = Field(default=None, max_length=50)
    sources: list[IdText] | None = Field(default=None, max_length=100)
    ai_info: QuestionAiInfo | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _NQT_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class NewQuestionTypeOut(_StrictModel):
    """新题型响应（与规范 08 §4.6 的条目字段对应；不含创建者内部标识）。"""

    id: str
    title: str
    chapter: str | None
    category: str | None
    source_question_ids: list[str]
    new_where: str
    test_what: str
    how_to_solve: str
    related_question_type_ids: list[str]
    sources: list[str]
    status: ContentStatus
    version: int = Field(ge=1)
    ai_info: QuestionAiInfo
    created_at: str
    updated_at: str


class NewQuestionTypeListOut(_StrictModel):
    """新题型列表：``items`` 按 ``id`` 升序；``next_cursor`` 为下一页游标或 null。

    ``total`` 为当前身份可见且满足过滤条件的总条数（``SELECT COUNT(*)``，不受分页影响）；
    可见性见 ``GET /api/v1/new-question-types`` 路由说明（匿名/普通用户只看到审核通过类
    状态与本人创建的条目，管理员可看全部状态）。
    """

    items: list[NewQuestionTypeOut]
    next_cursor: str | None = None
    total: int = Field(ge=0)


__all__ = [
    "AssembleGroupOut",
    "AssembleQuestionOut",
    "EchoAdvanceRequest",
    "EchoItemCreate",
    "EchoItemListOut",
    "EchoItemOut",
    "EchoItemUpdate",
    "EchoItemUpsertOut",
    "EchoReason",
    "EchoSource",
    "EchoStatus",
    "EchoSummaryOut",
    "GradingPointJudge",
    "GradingPointOut",
    "GradingPointStatus",
    "GradingSessionCreate",
    "GradingSessionDetailOut",
    "GradingSessionListOut",
    "GradingSessionOut",
    "GradingSessionStatus",
    "GradingSessionUpdate",
    "GradingSummary",
    "GradingWritebackOut",
    "GradingWritebackRequest",
    "NewQuestionTypeCreate",
    "NewQuestionTypeListOut",
    "NewQuestionTypeOut",
    "NewQuestionTypeUpdate",
    "PracticeAnswerCreate",
    "PracticeAnswerOut",
    "PracticeFinishOut",
    "PracticeFinishRequest",
    "PracticeMode",
    "PracticeQuestionOut",
    "PracticeSessionCreate",
    "PracticeSessionDetailOut",
    "PracticeSessionListOut",
    "PracticeSessionOut",
    "PracticeSessionStatus",
    "PracticeSummaryOut",
    "SelectionAssembleOut",
    "SelectionGroupsOut",
    "SelectionQuestionOut",
    "SelectionSheetCreate",
    "SelectionSheetDetailOut",
    "SelectionSheetItemAdd",
    "SelectionSheetItemOut",
    "SelectionSheetListOut",
    "SelectionSheetOut",
    "SelectionSheetStatus",
    "SelectionSheetUpdate",
]
