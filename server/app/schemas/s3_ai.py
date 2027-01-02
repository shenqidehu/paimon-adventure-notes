"""S3 AI 基础（AI 配置、提示词版本、记忆、项目级基线）的 Pydantic v2 请求/响应模型。

所有请求模型 ``extra="forbid"`` 拒绝未知字段；错误响应由 ``app.main`` 统一为
``{"error": {"code", "message", "details"}}``，校验失败不回显请求原文（密钥不落日志/响应）。
响应模型永不包含密钥明文或密文；provider 只输出逻辑引用、掩码与 ``has_key``。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# 枚举与常量
# ---------------------------------------------------------------------------

#: 任务枚举（与 ``ai_model_routes.task`` / ``prompt_templates.task`` 的 CHECK 一致）。
AI_TASKS: tuple[str, ...] = (
    "assistant_chat",
    "explain_text",
    "add_knowledge",
    "ocr",
    "grading",
    "question_type_summary",
    "review_generate",
    "embedding",
    "tts",
)

#: ``ai_providers.kind`` 目前只允许 OpenAI 兼容。
AI_PROVIDER_KINDS: tuple[str, ...] = ("openai_compatible",)


class AiTask(StrEnum):
    """AI 任务类型（9 项）。"""

    ASSISTANT_CHAT = "assistant_chat"
    EXPLAIN_TEXT = "explain_text"
    ADD_KNOWLEDGE = "add_knowledge"
    OCR = "ocr"
    GRADING = "grading"
    QUESTION_TYPE_SUMMARY = "question_type_summary"
    REVIEW_GENERATE = "review_generate"
    EMBEDDING = "embedding"
    TTS = "tts"


class PromptVersionStatus(StrEnum):
    """提示词版本状态：草稿 / 已发布 / 已归档（与表 CHECK 一致）。"""

    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class MemoryScope(StrEnum):
    """记忆作用域：项目级只读种子 / 账号级长期 / 会话级短期。"""

    PROJECT = "project"
    ACCOUNT = "account"
    SESSION = "session"


class MemoryType(StrEnum):
    """记忆类型（7 项，与 ``memories.type`` CHECK 一致）。"""

    PREFERENCE = "preference"
    GOAL = "goal"
    LEARNING_STATE = "learning_state"
    WEAK_POINT = "weak_point"
    FACT = "fact"
    SESSION_SUMMARY = "session_summary"
    INTERACTION_PREF = "interaction_pref"


class MemorySource(StrEnum):
    """记忆来源（4 项）。"""

    USER = "user"
    AI_EXTRACTED = "ai_extracted"
    IMPORTED = "imported"
    BASELINE = "baseline"


class MemoryStatus(StrEnum):
    """记忆状态：启用 / 停用 / 过期。"""

    ACTIVE = "active"
    DISABLED = "disabled"
    EXPIRED = "expired"


class MemoryConfirmationState(StrEnum):
    """记忆写入确认状态：待用户确认 / 已确认。"""

    PENDING = "pending"
    CONFIRMED = "confirmed"


# ---------------------------------------------------------------------------
# 校验辅助
# ---------------------------------------------------------------------------

_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_FORBIDDEN_ENV_REFS: frozenset[str] = frozenset({"Q1_AI_MASTER_KEY", "Q1_AI_BASELINE_HMAC_KEY"})
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _check_http_url(value: str) -> str:
    """校验 provider/proxy 的 http(s) URL：必须带主机、不可内嵌凭据、不接受占位符。"""
    if "REPLACE_ME" in value:
        raise ValueError("URL must not contain placeholder values")
    if any(ch.isspace() for ch in value):
        raise ValueError("URL must not contain whitespace")
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("URL must be an http or https URL with a hostname")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL must not embed credentials")
    if parts.fragment:
        raise ValueError("URL must not contain a fragment")
    try:
        _ = parts.port
    except ValueError:
        raise ValueError("URL has an invalid port") from None
    return value


def _check_model_name(value: str) -> str:
    """模型名为非空文本，不接受空白或占位符。"""
    if not value.strip():
        raise ValueError("model name must not be blank")
    if _CONTROL_CHARS_RE.search(value):
        raise ValueError("model name must not contain control characters")
    if "REPLACE_ME" in value:
        raise ValueError("model name must not be a placeholder")
    return value


def _check_host_pattern(value: str) -> str:
    """出网白名单主机项：仅主机名或 ``*.domain``，不带协议/路径/端口/空白。"""
    if not value or value != value.strip():
        raise ValueError("egress host must be non-empty without surrounding whitespace")
    if any(token in value for token in ("://", "/", "@", " ", "\t", "?", "#")):
        raise ValueError("egress host must be a bare hostname")
    if "REPLACE_ME" in value:
        raise ValueError("egress host must not be a placeholder")
    if len(value) > 253:
        raise ValueError("egress host is too long")
    return value


def _check_env_name(value: str) -> str:
    """环境变量引用名：合法标识符，且不允许指向服务端自身的主密钥变量。"""
    if not _ENV_NAME_RE.match(value):
        raise ValueError("api_key_env must be a valid environment variable name")
    if value in _FORBIDDEN_ENV_REFS:
        raise ValueError("api_key_env must not reference a server master key variable")
    return value


def _check_api_key_input(value: str) -> str:
    """写入用明文 API Key：非空白、无首尾空白与控制字符、不是占位符。"""
    if not value.strip() or value != value.strip():
        raise ValueError("api_key must be non-empty without surrounding whitespace")
    if _CONTROL_CHARS_RE.search(value):
        raise ValueError("api_key must not contain control characters")
    if "REPLACE_ME" in value:
        raise ValueError("api_key must not be a placeholder")
    return value


def _check_expires_at(value: str | None) -> str | None:
    """过期时间：可为 null，或带时区的 ISO 8601 时间。"""
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("expires_at must be an ISO 8601 instant") from None
    if parsed.tzinfo is None:
        raise ValueError("expires_at must include a timezone")
    return value


def _reject_explicit_null(model: BaseModel, fields: tuple[str, ...]) -> None:
    """对不可空字段拒绝显式 ``null``（区分“未提供”与“显式 null”）。"""
    for field in fields:
        if field in model.model_fields_set and getattr(model, field) is None:
            raise ValueError(f"{field} must not be null")


HttpUrlStr = Annotated[str, Field(min_length=1, max_length=500), AfterValidator(_check_http_url)]
ModelNameStr = Annotated[
    str, Field(min_length=1, max_length=200), AfterValidator(_check_model_name)
]
HostPatternStr = Annotated[
    str, Field(min_length=1, max_length=253), AfterValidator(_check_host_pattern)
]
EnvNameStr = Annotated[str, Field(min_length=1, max_length=128), AfterValidator(_check_env_name)]
ApiKeyInputStr = Annotated[
    str, Field(min_length=1, max_length=4096), AfterValidator(_check_api_key_input)
]
PromptTemplateStr = Annotated[str, Field(min_length=1, max_length=20000)]
ChangelogStr = Annotated[str, Field(max_length=2000)]
MemoryContentStr = Annotated[str, Field(min_length=1, max_length=4000)]
PromptNameStr = Annotated[str, Field(min_length=1, max_length=100)]
ProviderNameStr = Annotated[str, Field(min_length=1, max_length=100)]


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# 1. AI Provider 与任务路由
# ---------------------------------------------------------------------------


class ProviderCreate(_StrictModel):
    """创建服务端 AI provider（仅管理员）。

    API Key 用 ``api_key_env``（环境变量名，服务端不存密钥字节）或 ``api_key``
    （写入用明文，仅用于服务端加密，绝不出现在响应/日志/审计）；两者都省略时由
    服务层返回 422 ``AI_KEY_MISSING``，同时提供则校验失败。
    ``base_url`` 必须显式提供；服务端不预置任何 provider、密钥或默认云端地址。
    ``egress_allowlist`` 默认空列表 = **默认拒绝所有出网**；必须显式列出允许的主机
    （精确主机名或 ``*.domain``）才能调用，回环/私网/链路本地地址也须显式列出。
    """

    name: ProviderNameStr
    base_url: HttpUrlStr
    default_model: ModelNameStr
    models: Annotated[list[ModelNameStr], Field(max_length=50)] = Field(default_factory=list)
    timeout_s: Annotated[int, Field(ge=1, le=600)] = 60
    max_retries: Annotated[int, Field(ge=0, le=10)] = 2
    concurrency: Annotated[int, Field(ge=1, le=64)] = 2
    stream: bool = True
    proxy: Annotated[str, Field(max_length=500), AfterValidator(_check_http_url)] | None = None
    egress_allowlist: Annotated[list[HostPatternStr], Field(max_length=50)] = Field(
        default_factory=list
    )
    enabled: bool = True
    api_key: ApiKeyInputStr | None = None
    api_key_env: EnvNameStr | None = None

    @model_validator(mode="after")
    def _check_key_source(self) -> ProviderCreate:
        if self.api_key is not None and self.api_key_env is not None:
            raise ValueError("provide at most one of api_key or api_key_env")
        return self


class ProviderUpdate(_StrictModel):
    """更新服务端 AI provider（仅管理员）；所有字段可省略，至少提供一个。

    ``proxy`` 显式 null 表示清除代理；其余非空字段不接受显式 null。
    提供 ``api_key`` 或 ``api_key_env`` 表示替换密钥引用（二者不可同时提供）；
    省略则保留原引用。空对象由 API 层返回 400 ``EMPTY_UPDATE``。
    """

    name: ProviderNameStr | None = None
    base_url: HttpUrlStr | None = None
    default_model: ModelNameStr | None = None
    models: Annotated[list[ModelNameStr], Field(max_length=50)] | None = None
    timeout_s: Annotated[int, Field(ge=1, le=600)] | None = None
    max_retries: Annotated[int, Field(ge=0, le=10)] | None = None
    concurrency: Annotated[int, Field(ge=1, le=64)] | None = None
    stream: bool | None = None
    proxy: Annotated[str, Field(max_length=500), AfterValidator(_check_http_url)] | None = None
    egress_allowlist: Annotated[list[HostPatternStr], Field(max_length=50)] | None = None
    enabled: bool | None = None
    api_key: ApiKeyInputStr | None = None
    api_key_env: EnvNameStr | None = None

    @model_validator(mode="after")
    def _check_update(self) -> ProviderUpdate:
        _reject_explicit_null(
            self,
            (
                "name",
                "base_url",
                "default_model",
                "models",
                "timeout_s",
                "max_retries",
                "concurrency",
                "stream",
                "egress_allowlist",
                "enabled",
            ),
        )
        if "api_key" in self.model_fields_set and self.api_key is None:
            raise ValueError("api_key must not be null when provided")
        if "api_key_env" in self.model_fields_set and self.api_key_env is None:
            raise ValueError("api_key_env must not be null when provided")
        if self.api_key is not None and self.api_key_env is not None:
            raise ValueError("provide at most one of api_key or api_key_env")
        return self


class ProviderOut(_StrictModel):
    """AI provider 对外视图：只有逻辑引用与掩码，绝不含明文或密文。

    - ``api_key_ref``：``env:<环境变量名>`` 或 ``server_credential:<provider_id>``。
    - ``api_key_masked``：如 ``sk-****``；环境变量未设置时为 null。
    - ``has_key``：当前是否能取到密钥（环境变量已设置或已存加密凭据）。
    - ``key_source``：``env`` / ``encrypted`` / ``unset``。
    """

    id: str
    scope: Literal["server"]
    name: str
    kind: Literal["openai_compatible"]
    base_url: str
    api_key_ref: str
    api_key_masked: str | None
    has_key: bool
    key_source: Literal["env", "encrypted", "unset"]
    api_key_env: str | None
    default_model: str
    models: list[str]
    timeout_s: int
    max_retries: int
    concurrency: int
    stream: bool
    proxy: str | None
    egress_allowlist: list[str]
    enabled: bool
    created_at: str
    updated_at: str


class ProviderListOut(_StrictModel):
    """provider 列表（按 ``id`` 升序）。"""

    items: list[ProviderOut]


class ProviderTestOut(_StrictModel):
    """provider 测试结果（mock：不联网、不发送密钥）。"""

    provider_id: str
    ok: bool
    mock: Literal[True]
    network_called: Literal[False]
    has_key: bool
    message: str


class RouteParams(_StrictModel):
    """任务路由的模型参数（只允许契约列出的 5 项；省略的字段不落库）。"""

    temperature: Annotated[float, Field(ge=0, le=2)] | None = None
    top_p: Annotated[float, Field(ge=0, le=1)] | None = None
    max_tokens: Annotated[int, Field(ge=1, le=200000)] | None = None
    context_budget: Annotated[int, Field(ge=1, le=2000000)] | None = None
    timeout_s: Annotated[int, Field(ge=1, le=600)] | None = None


class RouteIn(_StrictModel):
    """任务路由项（PUT 整体替换时提交）。"""

    task: AiTask
    provider_id: Annotated[str, Field(min_length=1, max_length=100)]
    model: ModelNameStr
    params: RouteParams = Field(default_factory=RouteParams)
    enabled: bool = True


class RoutesUpdate(_StrictModel):
    """PUT ``/admin/ai/routes`` 请求体：完整路由表（可为空列表=清除全部路由）。"""

    routes: Annotated[list[RouteIn], Field(max_length=50)]

    @model_validator(mode="after")
    def _unique_tasks(self) -> RoutesUpdate:
        tasks = [route.task for route in self.routes]
        if len(tasks) != len(set(tasks)):
            raise ValueError("route tasks must be unique")
        return self


class RouteOut(_StrictModel):
    """任务路由对外视图。"""

    task: AiTask
    provider_id: str
    model: str
    params: RouteParams
    enabled: bool
    updated_at: str


class RouteListOut(_StrictModel):
    """任务路由列表。"""

    items: list[RouteOut]


# ---------------------------------------------------------------------------
# 2. 提示词模板与版本
# ---------------------------------------------------------------------------


class PromptCreate(_StrictModel):
    """创建提示词模板并生成 v1 草稿（仅管理员）。

    ``variables`` 可省略：服务端从 ``template`` 的 ``{{name}}`` 占位符解析；若显式提供，
    必须与解析结果完全一致（顺序与集合），否则 422 ``AI_PROMPT_VARIABLES_MISMATCH``。
    """

    task: AiTask
    name: PromptNameStr
    template: PromptTemplateStr
    variables: list[str] | None = None
    changelog: ChangelogStr = ""


class PromptVersionCreate(_StrictModel):
    """为已有模板新建草稿版本（版本号 = 当前最大版本 + 1）。"""

    template: PromptTemplateStr
    variables: list[str] | None = None
    changelog: ChangelogStr = ""


class PromptVersionUpdate(_StrictModel):
    """修改草稿版本（仅 ``draft`` 可改）。

    已发布/已归档版本拒绝修改：409 ``AI_PROMPT_VERSION_CONFLICT``。
    """

    template: PromptTemplateStr | None = None
    changelog: ChangelogStr | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> PromptVersionUpdate:
        if "template" in self.model_fields_set and self.template is None:
            raise ValueError("template must not be null when provided")
        if "changelog" in self.model_fields_set and self.changelog is None:
            raise ValueError("changelog must not be null when provided")
        return self


class PromptPublish(_StrictModel):
    """发布草稿版本；``version`` 省略时取最新草稿版本。"""

    version: Annotated[int, Field(ge=1)] | None = None


class PromptRollback(_StrictModel):
    """回滚：把指定的历史（非 draft）版本设为当前启用版本，并留审计。"""

    version: Annotated[int, Field(ge=1)]


class PromptTest(_StrictModel):
    """提示词测试沙盒（mock 渲染，不联网、不调用任何 provider、不发送真实数据）。

    ``version`` 省略时取当前启用版本；未发布时取最新版本。``variables`` 为样例值；
    缺失的模板变量在 ``unresolved_variables`` 中列出，渲染结果保留原占位符。
    """

    version: Annotated[int, Field(ge=1)] | None = None
    variables: dict[str, Any] = Field(default_factory=dict)

    @field_validator("variables")
    @classmethod
    def _check_variables(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 50:
            raise ValueError("at most 50 sample variables are allowed")
        for key in value:
            if not isinstance(key, str) or not key or len(key) > 64:
                raise ValueError("sample variable names must be short non-empty strings")
        try:
            serialized = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            raise ValueError("sample variables must be JSON serializable") from None
        if len(serialized) > 20000:
            raise ValueError("sample variables are too large")
        return value


class PromptTemplateOut(_StrictModel):
    """提示词模板概要（不含版本正文）。"""

    id: str
    task: AiTask
    name: str
    variables: list[str]
    active_version: int | None
    latest_version: int | None
    created_at: str
    updated_at: str


class PromptVersionOut(_StrictModel):
    """提示词版本（含正文）。"""

    id: str
    template_id: str
    version: int
    template: str
    status: PromptVersionStatus
    changelog: str
    created_by: str
    created_at: str
    published_at: str | None


class PromptTemplateDetailOut(PromptTemplateOut):
    """提示词模板详情 + 全部版本（按 version 升序）。"""

    versions: list[PromptVersionOut]


class PromptListOut(_StrictModel):
    """提示词模板列表。"""

    items: list[PromptTemplateOut]


class PromptVersionListOut(_StrictModel):
    """提示词版本列表（按 version 升序）。"""

    items: list[PromptVersionOut]


class PromptTestOut(_StrictModel):
    """测试沙盒 mock 渲染结果（不联网）。"""

    template_id: str
    version: int
    mock: Literal[True]
    network_called: Literal[False]
    rendered: str
    estimated_tokens: int
    variables: list[str]
    supplied_variables: list[str]
    unresolved_variables: list[str]
    extra_variables: list[str]


# ---------------------------------------------------------------------------
# 3. 记忆
# ---------------------------------------------------------------------------


class MemoryCreate(_StrictModel):
    """新增本人记忆（仅 account/session 作用域；项目级种子只读，不可经此创建）。

    默认 ``confirm=False``：当实例记忆策略 ``require_confirmation=true``（默认）时写入
    为 ``pending``（待用户确认），确认后才参与检索；``confirm=True`` 表示调用方已获得
    用户确认，直接写为 ``confirmed``。``scope=project`` / ``source=baseline`` 由模型拒绝。
    """

    content: MemoryContentStr
    type: MemoryType
    scope: Literal["account", "session"] = "account"
    source: Literal["user", "ai_extracted", "imported"] = "user"
    confidence: Annotated[float, Field(ge=0, le=1)] = 0.8
    expires_at: Annotated[str | None, AfterValidator(_check_expires_at)] = None
    confirm: bool = False

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value


class MemoryUpdate(_StrictModel):
    """编辑本人记忆（空对象由 API 层返回 400 ``EMPTY_UPDATE``；显式 null 仅 ``expires_at``）。"""

    content: MemoryContentStr | None = None
    type: MemoryType | None = None
    status: MemoryStatus | None = None
    confidence: Annotated[float, Field(ge=0, le=1)] | None = None
    expires_at: Annotated[str | None, AfterValidator(_check_expires_at)] = None

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("content must not be blank")
        return value

    @model_validator(mode="after")
    def _reject_nulls(self) -> MemoryUpdate:
        _reject_explicit_null(self, ("content", "type", "status", "confidence"))
        return self


class MemoryOut(_StrictModel):
    """记忆对外视图（本人记忆；项目级种子 ``readonly=true``）。"""

    id: str
    owner_account_id: str | None
    scope: MemoryScope
    type: MemoryType
    content: str
    source: MemorySource
    confidence: float
    status: MemoryStatus
    confirmation_state: MemoryConfirmationState
    confirmed_at: str | None
    readonly: bool
    created_at: str
    updated_at: str
    expires_at: str | None


class MemoryListOut(_StrictModel):
    """记忆列表（``id`` 升序游标分页）；``total`` 为满足过滤条件的总条数（不受分页影响）。"""

    items: list[MemoryOut]
    next_cursor: str | None
    total: int = Field(default=0, ge=0)


class MemorySearchOut(_StrictModel):
    """记忆检索结果（仅已确认、active 的本人记忆与项目级种子）。"""

    items: list[MemoryOut]


class MemoryClearRequest(_StrictModel):
    """清空本人记忆：``confirm=true`` 才执行；``scope=all`` 清空本人账号级与会话级。"""

    scope: Literal["all", "account", "session"] = "all"
    confirm: bool = False


class MemoryClearOut(_StrictModel):
    """清空结果（只含删除计数，不含原文）。"""

    deleted: int
    scope: str


class MemoryExportRequest(_StrictModel):
    """导出本人记忆：``confirm=true`` 才执行。"""

    confirm: bool = False


class MemoryExportOut(_StrictModel):
    """本人记忆导出（只含本人 account/session 记忆，不含他人数据）。"""

    exported_at: str
    account_id: str
    count: int
    memories: list[MemoryOut]


class MemoryProviderName(StrEnum):
    """记忆后端策略名（MVP 仅 ``builtin`` 可用；其余保留给后续 extras）。"""

    BUILTIN = "builtin"
    MEM0 = "mem0"
    LANGMEM_EVAL = "langmem_eval"


class MemorySettingsOut(_StrictModel):
    """实例级记忆策略（管理员）。"""

    enabled: bool
    provider: MemoryProviderName
    auto_extract: bool
    require_confirmation: bool
    retention_days: int
    max_items: int
    top_k: int
    inject_token_budget: int
    vector_enabled: bool
    embedding_provider_id: str | None
    sensitive_filter: list[str]
    updated_at: str


class MemorySettingsUpdate(_StrictModel):
    """更新实例记忆策略（部分更新；显式 null 仅 ``embedding_provider_id``）。"""

    enabled: bool | None = None
    provider: MemoryProviderName | None = None
    auto_extract: bool | None = None
    require_confirmation: bool | None = None
    retention_days: Annotated[int, Field(ge=1, le=3650)] | None = None
    max_items: Annotated[int, Field(ge=1, le=5000)] | None = None
    top_k: Annotated[int, Field(ge=1, le=50)] | None = None
    inject_token_budget: Annotated[int, Field(ge=1, le=100000)] | None = None
    vector_enabled: bool | None = None
    embedding_provider_id: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    sensitive_filter: (
        Annotated[list[Annotated[str, Field(min_length=1, max_length=50)]], Field(max_length=50)]
        | None
    ) = None

    @model_validator(mode="after")
    def _reject_nulls(self) -> MemorySettingsUpdate:
        _reject_explicit_null(
            self,
            (
                "enabled",
                "provider",
                "auto_extract",
                "require_confirmation",
                "retention_days",
                "max_items",
                "top_k",
                "inject_token_budget",
                "vector_enabled",
                "sensitive_filter",
            ),
        )
        return self


class MemoryStatsOut(_StrictModel):
    """记忆健康统计（只含计数，不含任何记忆原文或账号标识）。"""

    total_items: int
    project_seed_items: int
    account_items: int
    owners_with_items: int
    by_scope: dict[str, int]
    by_status: dict[str, int]
    by_confirmation: dict[str, int]


# ---------------------------------------------------------------------------
# 4. 项目级 AI 基线
# ---------------------------------------------------------------------------


class _OpenModel(BaseModel):
    """允许额外字段的只读模型（基线包随版本演进，响应不丢字段）。"""

    model_config = ConfigDict(extra="allow")


class BaselinePromptOut(_OpenModel):
    """基线提示词项。"""

    task: str
    name: str
    version: int
    template: str


class BaselineSeedMemoryOut(_OpenModel):
    """基线种子记忆项（``readonly`` 必须为 true）。"""

    id: str
    type: str
    content: str
    priority: int
    readonly: bool


class BaselineRouteOut(_OpenModel):
    """基线默认路由项（内置包为空：不预置供应商/云端地址）。"""

    task: str
    provider: str
    model: str
    params: dict[str, Any] = Field(default_factory=dict)


class BaselineToolPolicyOut(_OpenModel):
    """基线工具策略。"""

    allowed_tools: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    require_confirmation: list[str] = Field(default_factory=list)
    retrieval_scope: list[str] = Field(default_factory=list)


class BaselineEvalCaseOut(_OpenModel):
    """基线上线评测用例（输入引用，不含真实试卷/个人信息）。"""

    id: str
    category: str
    input_ref: str
    criteria: str


class BaselinePackageOut(_OpenModel):
    """只读项目级 AI 基线包 + 加载元数据（``signature_verified`` / ``trust``）。"""

    version: str
    schema_version: str
    published_at: str
    min_client_version: str
    min_server_version: str
    prompts: list[BaselinePromptOut]
    seed_memories: list[BaselineSeedMemoryOut]
    routes: list[BaselineRouteOut]
    tool_policy: BaselineToolPolicyOut
    safety_rules: list[str]
    eval_cases: list[BaselineEvalCaseOut]
    signature: str
    signature_verified: bool
    trust: str


class BaselineAdminOut(_StrictModel):
    """管理员视角：只读项目级基线 + 本实例白名单覆盖（未合并、不回写项目级）。"""

    package: BaselinePackageOut
    overrides: dict[str, Any]
    editable_keys: list[str]
    redline_keys: list[str]


class BaselineOverrideUpdate(_StrictModel):
    """更新实例覆盖：``overrides`` 只允许白名单键（模型/路由/提示词/记忆策略）。"""

    overrides: dict[str, Any]


class BaselineLoadOut(_StrictModel):
    """显式加载/物化内置基线种子的结果。"""

    version: str
    inserted: int
    updated: int
    unchanged: int
    removed: int


# ---------------------------------------------------------------------------
# 5. 服务端受控执行（OpenAI 兼容 chat completions）与用量查询
# ---------------------------------------------------------------------------


class ChatTask(StrEnum):
    """受控执行支持的对话类任务（9 项任务枚举中的 6 项；embedding/tts/ocr 不走本入口）。"""

    ASSISTANT_CHAT = "assistant_chat"
    EXPLAIN_TEXT = "explain_text"
    ADD_KNOWLEDGE = "add_knowledge"
    GRADING = "grading"
    QUESTION_TYPE_SUMMARY = "question_type_summary"
    REVIEW_GENERATE = "review_generate"


class ChatRole(StrEnum):
    """对话消息角色：system / user / assistant（不接受 tool 等未知角色）。"""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(_StrictModel):
    """一条对话消息（``content`` 1..32000 字符）。"""

    role: ChatRole
    content: Annotated[str, Field(min_length=1, max_length=32000)]


class ChatRequest(_StrictModel):
    """``POST /api/v1/ai/chat`` 的请求体（需登录；任一已登录用户可调用）。

    ``task`` 省略默认 ``assistant_chat``，只允许对话类 6 项任务。``messages`` 1..50 条。
    ``temperature``（0..2）覆盖路由参数。``max_tokens``（1..200000）是请求级上限，
    实际发送值以路由 ``params.max_tokens`` 为上限（超出时 clamp 到路由值）；路由未配置
    ``max_tokens`` 时受硬上限 4096 约束。其余采样参数取任务路由的 ``params``。不提供
    provider/model 选择字段：provider 与 model 只能由管理员配置的启用任务路由决定
    （无路由 → 409 ``AI_ROUTE_NOT_CONFIGURED``）。账号级限流与 provider 并发上限超限
    返回 429（``AI_RATE_LIMITED`` / ``AI_CONCURRENCY_LIMITED``）。
    """

    task: ChatTask = ChatTask.ASSISTANT_CHAT
    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=50)]
    temperature: Annotated[float, Field(ge=0, le=2, allow_inf_nan=False)] | None = None
    max_tokens: Annotated[int, Field(ge=1, le=200000)] | None = None


class ChatUsageOut(_StrictModel):
    """上游返回（或由两侧相加得出）的 token 用量。"""

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class ChatOut(_StrictModel):
    """``POST /api/v1/ai/chat`` 的响应：模型回复 + 用量 + 用量记录 ID（不含密钥）。"""

    task: ChatTask
    provider_id: str
    model: str
    content: str
    finish_reason: str | None
    usage: ChatUsageOut
    usage_log_id: str
    latency_ms: int = Field(ge=0)


class UsageLogStatus(StrEnum):
    """用量记录状态（与 ``ai_usage_logs.status`` CHECK 一致）。"""

    OK = "ok"
    ERROR = "error"
    DEGRADED = "degraded"


class UsageLogOut(_StrictModel):
    """一条 AI 用量记录（脱敏：不含消息原文、上游响应体或密钥）。"""

    id: str
    account_id: str | None
    task: AiTask
    provider_id: str | None
    model: str | None
    prompt_version: str | None
    baseline_version: str | None
    tokens_in: int
    tokens_out: int
    latency_ms: int
    status: UsageLogStatus
    error_code: str | None
    created_at: str


class UsageSummaryOut(_StrictModel):
    """按过滤条件聚合的用量汇总（``COUNT``/``SUM``，与分页无关）。"""

    requests: int
    ok: int
    error: int
    degraded: int
    tokens_in: int
    tokens_out: int


class UsageListOut(_StrictModel):
    """``GET /api/v1/admin/ai/usage`` 响应：``items``/``next_cursor``/``total``/``summary``。"""

    items: list[UsageLogOut]
    next_cursor: str | None = None
    total: int = Field(ge=0)
    summary: UsageSummaryOut
