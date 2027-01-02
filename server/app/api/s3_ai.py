"""S3 AI 配置 / 提示词版本 / 记忆 / 项目级基线 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    # 服务端 AI provider（仅管理员；密钥只显示掩码，不回显明文/密文）
    GET    /admin/ai/providers                                200  管理员
    POST   /admin/ai/providers                                201  管理员
    GET    /admin/ai/providers/{provider_id}                  200  管理员
    PUT    /admin/ai/providers/{provider_id}                  200  管理员
    DELETE /admin/ai/providers/{provider_id}                  204  管理员
    POST   /admin/ai/providers/{provider_id}/test             200  管理员（mock，不联网）
    # 任务路由
    GET    /admin/ai/routes                                   200  管理员
    PUT    /admin/ai/routes                                   200  管理员（整体替换）
    # 服务端受控执行与用量（/ai/chat 需 Bearer；/admin/ai/usage 仅管理员）
    POST   /ai/chat                                           200  Bearer（按路由调用兼容接口）
    GET    /admin/ai/usage                                    200  管理员（脱敏用量查询 + 全量汇总）
    # 提示词模板与版本
    GET    /admin/ai/prompts                                  200  管理员
    POST   /admin/ai/prompts                                  201  管理员（建模板 + v1 草稿）
    GET    /admin/ai/prompts/{template_id}                    200  管理员
    GET    /admin/ai/prompts/{template_id}/versions           200  管理员
    POST   /admin/ai/prompts/{template_id}/versions           201  管理员（新建草稿）
    GET    /admin/ai/prompts/{template_id}/versions/{version} 200  管理员
    PATCH  /admin/ai/prompts/{template_id}/versions/{version} 200  管理员（仅草稿可改）
    POST   /admin/ai/prompts/{template_id}/publish            200  管理员
    POST   /admin/ai/prompts/{template_id}/rollback           200  管理员
    POST   /admin/ai/prompts/{template_id}/test               200  管理员（mock 渲染）
    # 本人记忆（按账号隔离；管理员接口不读他人原文）
    GET    /me/memories                                       200  Bearer
    POST   /me/memories                                       201  Bearer
    GET    /me/memories/search                                200  Bearer
    POST   /me/memories/clear                                 200  Bearer（confirm=true）
    POST   /me/memories/export                                200  Bearer（confirm=true）
    GET    /me/memories/{memory_id}                           200  Bearer
    PATCH  /me/memories/{memory_id}                           200  Bearer
    DELETE /me/memories/{memory_id}                           204  Bearer
    POST   /me/memories/{memory_id}/confirm                   200  Bearer
    # 实例记忆策略与统计（仅管理员；统计只含计数）
    GET    /admin/ai/memory/settings                          200  管理员
    PUT    /admin/ai/memory/settings                          200  管理员
    GET    /admin/ai/memory/stats                             200  管理员
    # 项目级 AI 基线（只读）与实例白名单覆盖
    GET    /ai/baseline                                       200  公开只读
    GET    /admin/ai/baseline                                 200  管理员
    PUT    /admin/ai/baseline                                 200  管理员（仅白名单键）
    POST   /admin/ai/baseline/load                            200  管理员（加载内置基线并物化种子）

错误响应统一 ``{"error": {"code", "message", "details"}}``（由 ``app.main`` 处理）；
除 ``POST /ai/chat`` 按管理员配置的 provider 发起受控出网请求外，本模块不做网络请求；
本模块不写日志、不返回任何密钥明文或密文。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.deps import get_current_user, get_db
from app.errors import BadRequestError, ForbiddenError, UnprocessableError
from app.repositories import s3_ai as repo
from app.repositories.sources import now_utc_iso
from app.s3_ai.baseline import (
    BASELINE_OVERRIDE_WHITELIST,
    BASELINE_REDLINE_KEYS,
    BaselineError,
    LoadedBaseline,
    load_bundled_baseline,
)
from app.s3_ai.executor import execute_chat, list_usage
from app.s3_ai.limits import AiLimiters
from app.schemas.s3_ai import (
    AiTask,
    BaselineAdminOut,
    BaselineLoadOut,
    BaselineOverrideUpdate,
    BaselinePackageOut,
    ChatOut,
    ChatRequest,
    MemoryClearOut,
    MemoryClearRequest,
    MemoryConfirmationState,
    MemoryCreate,
    MemoryExportOut,
    MemoryExportRequest,
    MemoryListOut,
    MemoryOut,
    MemoryScope,
    MemorySearchOut,
    MemorySettingsOut,
    MemorySettingsUpdate,
    MemoryStatsOut,
    MemoryStatus,
    MemoryType,
    MemoryUpdate,
    PromptCreate,
    PromptListOut,
    PromptPublish,
    PromptRollback,
    PromptTemplateDetailOut,
    PromptTemplateOut,
    PromptTest,
    PromptTestOut,
    PromptVersionCreate,
    PromptVersionListOut,
    PromptVersionOut,
    PromptVersionUpdate,
    ProviderCreate,
    ProviderListOut,
    ProviderOut,
    ProviderTestOut,
    ProviderUpdate,
    RouteListOut,
    RouteOut,
    RoutesUpdate,
    UsageListOut,
    UsageLogOut,
    UsageLogStatus,
    UsageSummaryOut,
)

router = APIRouter(tags=["ai"])

_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"


def require_admin(
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> dict[str, object]:
    """管理员依赖：已认证但 ``role != "admin"`` → 403 ``FORBIDDEN``。"""
    if user.get("role") != "admin":
        raise ForbiddenError("FORBIDDEN", "Administrator role required")
    return user


DbDep = Annotated[sqlite3.Connection, Depends(get_db)]
CurrentUserDep = Annotated[dict[str, object], Depends(get_current_user)]
AdminDep = Annotated[dict[str, object], Depends(require_admin)]


def _load_bundled_or_422() -> LoadedBaseline:
    """加载内置基线；失败（缺文件/占位符/验签失败等）转 422 稳定错误码。"""
    try:
        return load_bundled_baseline()
    except BaselineError as exc:
        raise UnprocessableError(exc.code, exc.message) from None


def _baseline_package_out(loaded: LoadedBaseline) -> BaselinePackageOut:
    data = loaded.to_dict()
    data["signature_verified"] = loaded.signature_verified
    data["trust"] = loaded.trust
    return BaselinePackageOut.model_validate(data)


# ---------------------------------------------------------------------------
# 1. 服务端 AI provider（仅管理员）
# ---------------------------------------------------------------------------


@router.get("/admin/ai/providers", response_model=ProviderListOut, summary="列出服务端 AI provider")
def list_ai_providers(admin: AdminDep, db: DbDep) -> ProviderListOut:
    """列出实例级 AI provider（仅管理员）；不预置任何 provider/密钥/默认云端地址。"""
    del admin
    return ProviderListOut(
        items=[ProviderOut.model_validate(item) for item in repo.list_providers(db)]
    )


@router.post(
    "/admin/ai/providers", status_code=201, response_model=ProviderOut, summary="创建 AI provider"
)
def create_ai_provider(body: ProviderCreate, admin: AdminDep, db: DbDep) -> ProviderOut:
    """创建 provider（仅管理员）；API Key 必须为环境变量引用或经主密钥加密后存储。"""
    row = repo.create_provider(db, body.model_dump(), actor_id=str(admin["id"]))
    return ProviderOut.model_validate(row)


@router.get(
    "/admin/ai/providers/{provider_id}", response_model=ProviderOut, summary="获取 AI provider"
)
def get_ai_provider(provider_id: str, admin: AdminDep, db: DbDep) -> ProviderOut:
    """读取 provider（仅管理员）：只返回掩码、has_key 与逻辑引用。"""
    del admin
    return ProviderOut.model_validate(repo.get_provider(db, provider_id))


@router.put(
    "/admin/ai/providers/{provider_id}", response_model=ProviderOut, summary="更新 AI provider"
)
def update_ai_provider(
    provider_id: str, body: ProviderUpdate, admin: AdminDep, db: DbDep
) -> ProviderOut:
    """部分更新 provider（仅管理员）；省略密钥字段则保留原引用。"""
    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    row = repo.update_provider(db, provider_id, payload, actor_id=str(admin["id"]))
    return ProviderOut.model_validate(row)


@router.delete("/admin/ai/providers/{provider_id}", status_code=204, summary="删除 AI provider")
def delete_ai_provider(provider_id: str, admin: AdminDep, db: DbDep) -> Response:
    """删除 provider（仅管理员）；被任务路由引用时 409 ``AI_PROVIDER_IN_USE``。"""
    repo.delete_provider(db, provider_id, actor_id=str(admin["id"]))
    return Response(status_code=204)


@router.post(
    "/admin/ai/providers/{provider_id}/test",
    response_model=ProviderTestOut,
    summary="Mock 测试 AI provider（不联网）",
)
def test_ai_provider(provider_id: str, admin: AdminDep, db: DbDep) -> ProviderTestOut:
    """Mock 检查 provider 配置（仅管理员）：不联网、不发送密钥、不调用任何外部接口。"""
    result = repo.test_provider(db, provider_id, actor_id=str(admin["id"]))
    return ProviderTestOut.model_validate(result)


# ---------------------------------------------------------------------------
# 2. 任务路由（仅管理员）
# ---------------------------------------------------------------------------


@router.get("/admin/ai/routes", response_model=RouteListOut, summary="获取任务路由")
def get_ai_routes(admin: AdminDep, db: DbDep) -> RouteListOut:
    """读取任务路由（仅管理员）；全新实例为空（不预置默认路由）。"""
    del admin
    return RouteListOut(items=[RouteOut.model_validate(item) for item in repo.list_routes(db)])


@router.put("/admin/ai/routes", response_model=RouteListOut, summary="整体替换任务路由")
def put_ai_routes(body: RoutesUpdate, admin: AdminDep, db: DbDep) -> RouteListOut:
    """整体替换任务路由表（仅管理员）；provider 不存在 404 ``AI_PROVIDER_NOT_FOUND``。"""
    routes = [
        {
            "task": route.task.value,
            "provider_id": route.provider_id,
            "model": route.model,
            "params": route.params.model_dump(exclude_none=True),
            "enabled": route.enabled,
        }
        for route in body.routes
    ]
    rows = repo.replace_routes(db, routes, actor_id=str(admin["id"]))
    return RouteListOut(items=[RouteOut.model_validate(item) for item in rows])


# ---------------------------------------------------------------------------
# 2b. 服务端受控执行（登录用户可调用；按管理员配置的任务路由）
# ---------------------------------------------------------------------------


@router.post(
    "/ai/chat",
    response_model=ChatOut,
    summary="服务端受控 AI 对话（按任务路由调用 OpenAI 兼容接口）",
)
def ai_chat(body: ChatRequest, request: Request, user: CurrentUserDep, db: DbDep) -> ChatOut:
    """服务端受控 AI 对话（200）：需 Bearer 登录（member/admin 均可调用）。

    只使用管理员已配置的 provider 与任务路由（不预置任何 provider/密钥/默认云端地址，
    不静默切换供应商）。按 ``task`` 查 ``ai_model_routes`` 的启用路由 → 该路由指向的
    provider（必须存在且启用）→ 服务端内存中解析 API Key（环境变量引用或主密钥加密的
    密文）并放入 ``Authorization`` 请求头，调用 ``POST {base_url}/chat/completions``
    （非流式）。密钥不入响应/用量/审计/日志；用户消息原文不写入用量日志与审计。

    成本与限流：请求级 ``max_tokens`` 以路由 ``params.max_tokens`` 为上限（超出时 clamp 到
    路由值；路由未配置时受硬上限 4096 约束）；按账号滑动窗口限流（默认每 60 秒 30 次，
    超限 429 ``AI_RATE_LIMITED``）；按 provider ``concurrency`` 限制并发（超限 429
    ``AI_CONCURRENCY_LIMITED``）；并发槽在异常/超时下也会释放。若管理员为当前任务发布了
    提示词模板，其已发布版本渲染文本与项目级只读基线一起作为系统提示词附加；用户消
    息/检索/记忆保持为独立消息或 ``<data>`` 数据分区。

    错误（统一错误体）：未登录 401；请求体非法 422；路由未配置/停用、provider 停用、
    密钥缺失、出网白名单拒绝 → 409（``AI_ROUTE_NOT_CONFIGURED``/
    ``AI_PROVIDER_DISABLED``/``AI_KEY_MISSING``/``AI_EGRESS_BLOCKED``）；上游超时 504
    ``AI_PROVIDER_TIMEOUT``；不可达 503 ``AI_PROVIDER_UNREACHABLE``；上游非 2xx 502
    ``AI_PROVIDER_HTTP_ERROR``（``details={"status"}``）；响应非法 502
    ``AI_PROVIDER_BAD_RESPONSE``。每次调用（成功或失败）都写一条 ``ai_usage_logs``，
    失败另写一条脱敏审计（``target_type="ai_provider_config"``、
    ``action="chat_completion_failed"``）。
    """
    limiters = getattr(request.app.state, "ai_limiters", None)
    if not isinstance(limiters, AiLimiters):  # pragma: no cover - create_app 总会设置
        limiters = None
    result = execute_chat(
        db,
        str(user["id"]),
        task=body.task.value,
        messages=[
            {"role": message.role.value, "content": message.content} for message in body.messages
        ],
        temperature=body.temperature,
        max_tokens=body.max_tokens,
        limiters=limiters,
    )
    return ChatOut.model_validate(result)


# ---------------------------------------------------------------------------
# 2c. 用量查询（仅管理员；脱敏：计数与元数据，不含原文/密钥）
# ---------------------------------------------------------------------------


@router.get("/admin/ai/usage", response_model=UsageListOut, summary="查询 AI 用量记录（脱敏）")
def list_ai_usage(
    admin: AdminDep,
    db: DbDep,
    task: Annotated[AiTask | None, Query(description="按任务过滤（9 项枚举）")] = None,
    status: Annotated[
        UsageLogStatus | None, Query(description="按状态过滤（ok/error/degraded）")
    ] = None,
    provider_id: Annotated[
        str | None, Query(max_length=100, description="按 provider ID 精确过滤")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> UsageListOut:
    """列出 AI 用量记录（仅管理员；``id`` 升序游标分页）并返回全量汇总。

    只含元数据与计数（任务、provider/model、tokens、延迟、状态、错误码、调用者账号 ID），
    不含用户消息原文、上游响应体或任何密钥。``total`` 与 ``summary`` 按过滤条件用
    ``COUNT``/``SUM`` 聚合，与 ``limit``/``cursor`` 分页无关；末页 ``next_cursor`` 为
    null。非法枚举/越界 ``limit`` → 422 ``VALIDATION_ERROR``；未登录 401；非管理员 403
    ``FORBIDDEN``。
    """
    del admin
    rows, next_cursor, total, summary = list_usage(
        db,
        task=task.value if task is not None else None,
        status=status.value if status is not None else None,
        provider_id=provider_id,
        limit=limit,
        cursor=cursor,
    )
    return UsageListOut(
        items=[UsageLogOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
        summary=UsageSummaryOut.model_validate(summary),
    )


# ---------------------------------------------------------------------------
# 3. 提示词模板与版本（仅管理员）
# ---------------------------------------------------------------------------


@router.get("/admin/ai/prompts", response_model=PromptListOut, summary="列出提示词模板")
def list_prompts(admin: AdminDep, db: DbDep) -> PromptListOut:
    """列出提示词模板概要（仅管理员；不预置任何模板）。"""
    del admin
    items = [PromptTemplateOut.model_validate(item) for item in repo.list_prompt_templates(db)]
    return PromptListOut(items=items)


@router.post(
    "/admin/ai/prompts",
    status_code=201,
    response_model=PromptTemplateDetailOut,
    summary="创建提示词模板（含 v1 草稿）",
)
def create_prompt(body: PromptCreate, admin: AdminDep, db: DbDep) -> PromptTemplateDetailOut:
    """创建提示词模板并生成 v1 草稿（仅管理员）；变量与占位符不一致 422。"""
    row = repo.create_prompt_template(db, body.model_dump(), actor_id=str(admin["id"]))
    return PromptTemplateDetailOut.model_validate(row)


@router.get(
    "/admin/ai/prompts/{template_id}",
    response_model=PromptTemplateDetailOut,
    summary="获取提示词模板与全部版本",
)
def get_prompt(template_id: str, admin: AdminDep, db: DbDep) -> PromptTemplateDetailOut:
    """读取模板详情与版本列表（仅管理员）。"""
    del admin
    return PromptTemplateDetailOut.model_validate(repo.get_prompt_template(db, template_id))


@router.get(
    "/admin/ai/prompts/{template_id}/versions",
    response_model=PromptVersionListOut,
    summary="列出提示词版本",
)
def list_prompt_versions(template_id: str, admin: AdminDep, db: DbDep) -> PromptVersionListOut:
    """按 version 升序列出模板的全部版本（仅管理员）。"""
    del admin
    items = [
        PromptVersionOut.model_validate(item) for item in repo.list_prompt_versions(db, template_id)
    ]
    return PromptVersionListOut(items=items)


@router.post(
    "/admin/ai/prompts/{template_id}/versions",
    status_code=201,
    response_model=PromptVersionOut,
    summary="新建提示词草稿版本",
)
def create_prompt_version(
    template_id: str, body: PromptVersionCreate, admin: AdminDep, db: DbDep
) -> PromptVersionOut:
    """为模板新建草稿版本（仅管理员）；版本号 = 现有最大版本 + 1。"""
    row = repo.create_prompt_version(db, template_id, body.model_dump(), actor_id=str(admin["id"]))
    return PromptVersionOut.model_validate(row)


@router.get(
    "/admin/ai/prompts/{template_id}/versions/{version}",
    response_model=PromptVersionOut,
    summary="读取提示词版本",
)
def get_prompt_version(
    template_id: str, version: int, admin: AdminDep, db: DbDep
) -> PromptVersionOut:
    """读取指定版本（含正文，仅管理员）。"""
    del admin
    return PromptVersionOut.model_validate(repo.get_prompt_version(db, template_id, version))


@router.patch(
    "/admin/ai/prompts/{template_id}/versions/{version}",
    response_model=PromptVersionOut,
    summary="修改提示词草稿版本",
)
def update_prompt_version(
    template_id: str,
    version: int,
    body: PromptVersionUpdate,
    admin: AdminDep,
    db: DbDep,
) -> PromptVersionOut:
    """修改草稿版本（仅管理员）；发布/归档版本不可修改 → 409 ``AI_PROMPT_VERSION_CONFLICT``。"""
    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    row = repo.update_prompt_version(db, template_id, version, payload, actor_id=str(admin["id"]))
    return PromptVersionOut.model_validate(row)


@router.post(
    "/admin/ai/prompts/{template_id}/publish",
    response_model=PromptVersionOut,
    summary="发布提示词版本",
)
def publish_prompt(
    template_id: str, body: PromptPublish, admin: AdminDep, db: DbDep
) -> PromptVersionOut:
    """发布草稿版本（仅管理员）；``version`` 省略时取最新草稿；旧启用版本归档。"""
    row = repo.publish_prompt_version(db, template_id, body.version, actor_id=str(admin["id"]))
    return PromptVersionOut.model_validate(row)


@router.post(
    "/admin/ai/prompts/{template_id}/rollback",
    response_model=PromptVersionOut,
    summary="回滚提示词到历史版本",
)
def rollback_prompt(
    template_id: str, body: PromptRollback, admin: AdminDep, db: DbDep
) -> PromptVersionOut:
    """把历史已发布/已归档版本重新设为当前启用版本（仅管理员；内容不可改，仅状态/指针变化）。"""
    row = repo.rollback_prompt_version(db, template_id, body.version, actor_id=str(admin["id"]))
    return PromptVersionOut.model_validate(row)


@router.post(
    "/admin/ai/prompts/{template_id}/test",
    response_model=PromptTestOut,
    summary="测试沙盒：mock 渲染提示词（不联网）",
)
def test_prompt(template_id: str, body: PromptTest, admin: AdminDep, db: DbDep) -> PromptTestOut:
    """用样例变量渲染并估算 token（仅管理员；mock，不联网、不调用 provider、不存样例值）。"""
    result = repo.test_prompt_version(
        db, template_id, body.version, body.variables, actor_id=str(admin["id"])
    )
    return PromptTestOut.model_validate(result)


# ---------------------------------------------------------------------------
# 4. 本人记忆（按账号隔离；须在 /{memory_id} 之前声明固定子路径）
# ---------------------------------------------------------------------------


@router.get("/me/memories", response_model=MemoryListOut, summary="列出本人记忆与项目种子")
def list_my_memories(
    user: CurrentUserDep,
    db: DbDep,
    scope: Annotated[MemoryScope | None, Query(description="按作用域过滤")] = None,
    memory_type: Annotated[MemoryType | None, Query(alias="type", description="按类型过滤")] = None,
    status: Annotated[MemoryStatus | None, Query(description="按状态过滤")] = None,
    confirmation: Annotated[
        MemoryConfirmationState | None, Query(description="按确认状态过滤")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数 1..200")] = 50,
    cursor: Annotated[str | None, Query(max_length=100, description="上一页的 next_cursor")] = None,
) -> MemoryListOut:
    """列出本人记忆与只读项目种子（按账号隔离；``id`` 升序游标分页）。"""
    owner = str(user["id"])
    repo.ensure_bundled_baseline_seeded(db, actor_id=owner)
    rows, next_cursor, total = repo.memory_list(
        db,
        owner,
        scope=scope.value if scope is not None else None,
        mtype=memory_type.value if memory_type is not None else None,
        status=status.value if status is not None else None,
        confirmation=confirmation.value if confirmation is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return MemoryListOut(
        items=[MemoryOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.post("/me/memories", status_code=201, response_model=MemoryOut, summary="新增本人记忆")
def create_my_memory(body: MemoryCreate, user: CurrentUserDep, db: DbDep) -> MemoryOut:
    """新增本人记忆（默认 ``pending`` 待确认；``confirm=true`` 或实例关闭确认策略时直接确认）。"""
    owner = str(user["id"])
    row = repo.memory_add(db, owner, body.model_dump(), actor_id=owner)
    return MemoryOut.model_validate(row)


@router.get("/me/memories/search", response_model=MemorySearchOut, summary="检索本人记忆")
def search_my_memories(
    user: CurrentUserDep,
    db: DbDep,
    q: Annotated[str, Query(min_length=1, max_length=100, description="检索词")],
    limit: Annotated[int, Query(ge=1, le=50, description="最多返回条数")] = 6,
) -> MemorySearchOut:
    """检索本人已确认且启用的记忆与项目种子（pending/disabled/expired 不返回；按账号隔离）。"""
    owner = str(user["id"])
    repo.ensure_bundled_baseline_seeded(db, actor_id=owner)
    rows = repo.memory_search(db, owner, q, limit=limit)
    return MemorySearchOut(items=[MemoryOut.model_validate(row) for row in rows])


@router.post("/me/memories/clear", response_model=MemoryClearOut, summary="清空本人记忆")
def clear_my_memories(body: MemoryClearRequest, user: CurrentUserDep, db: DbDep) -> MemoryClearOut:
    """清空本人记忆（须 ``confirm=true``）；不触碰项目级种子与他人记忆；同步移除全文索引。"""
    if not body.confirm:
        raise UnprocessableError(
            "CONFIRMATION_REQUIRED", "Clearing memories requires explicit confirmation"
        )
    owner = str(user["id"])
    deleted = repo.memory_clear(db, owner, body.scope, actor_id=owner)
    return MemoryClearOut(deleted=deleted, scope=body.scope)


@router.post("/me/memories/export", response_model=MemoryExportOut, summary="导出本人记忆")
def export_my_memories(
    body: MemoryExportRequest, user: CurrentUserDep, db: DbDep
) -> MemoryExportOut:
    """导出本人全部账号/会话记忆（须 ``confirm=true``；不含他人数据与项目级种子）。"""
    if not body.confirm:
        raise UnprocessableError(
            "CONFIRMATION_REQUIRED", "Exporting memories requires explicit confirmation"
        )
    owner = str(user["id"])
    rows = repo.memory_export(db, owner, actor_id=owner)
    return MemoryExportOut(
        exported_at=now_utc_iso(),
        account_id=owner,
        count=len(rows),
        memories=[MemoryOut.model_validate(row) for row in rows],
    )


@router.get("/me/memories/{memory_id}", response_model=MemoryOut, summary="获取本人记忆")
def get_my_memory(memory_id: str, user: CurrentUserDep, db: DbDep) -> MemoryOut:
    """读取本人记忆或只读项目种子；不存在或非本人 404 ``AI_MEMORY_NOT_FOUND``。"""
    return MemoryOut.model_validate(repo.memory_get(db, str(user["id"]), memory_id))


@router.patch("/me/memories/{memory_id}", response_model=MemoryOut, summary="编辑本人记忆")
def update_my_memory(
    memory_id: str, body: MemoryUpdate, user: CurrentUserDep, db: DbDep
) -> MemoryOut:
    """编辑本人记忆（不能改他人或项目种子；种子 403 ``AI_MEMORY_READONLY``）。"""
    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    owner = str(user["id"])
    row = repo.memory_update(db, owner, memory_id, payload, actor_id=owner)
    return MemoryOut.model_validate(row)


@router.delete("/me/memories/{memory_id}", status_code=204, summary="删除本人记忆")
def delete_my_memory(memory_id: str, user: CurrentUserDep, db: DbDep) -> Response:
    """删除本人记忆并同步移除全文索引；种子 403 ``AI_MEMORY_READONLY``；他人记忆 404。"""
    owner = str(user["id"])
    repo.memory_delete(db, owner, memory_id, actor_id=owner)
    return Response(status_code=204)


@router.post(
    "/me/memories/{memory_id}/confirm", response_model=MemoryOut, summary="确认本人待确认记忆"
)
def confirm_my_memory(memory_id: str, user: CurrentUserDep, db: DbDep) -> MemoryOut:
    """确认本人一条 pending 记忆（进入 confirmed 后才参与检索）；已确认幂等。"""
    owner = str(user["id"])
    row = repo.memory_confirm(db, owner, memory_id, actor_id=owner)
    return MemoryOut.model_validate(row)


# ---------------------------------------------------------------------------
# 5. 实例记忆策略与统计（仅管理员）
# ---------------------------------------------------------------------------


@router.get(
    "/admin/ai/memory/settings", response_model=MemorySettingsOut, summary="读取实例记忆策略"
)
def get_admin_memory_settings(admin: AdminDep, db: DbDep) -> MemorySettingsOut:
    """读取实例级记忆策略（仅管理员）。"""
    del admin
    return MemorySettingsOut.model_validate(repo.get_memory_settings(db))


@router.put(
    "/admin/ai/memory/settings", response_model=MemorySettingsOut, summary="更新实例记忆策略"
)
def put_admin_memory_settings(
    body: MemorySettingsUpdate, admin: AdminDep, db: DbDep
) -> MemorySettingsOut:
    """更新实例记忆策略（仅管理员）；MVP 仅支持内置 SQLite+FTS5 后端。"""
    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    row = repo.update_memory_settings(db, payload, actor_id=str(admin["id"]))
    return MemorySettingsOut.model_validate(row)


@router.get("/admin/ai/memory/stats", response_model=MemoryStatsOut, summary="记忆健康统计")
def get_admin_memory_stats(admin: AdminDep, db: DbDep) -> MemoryStatsOut:
    """记忆健康统计（仅管理员）：只含计数与分布，不含任何记忆原文或账号标识。"""
    del admin
    return MemoryStatsOut.model_validate(repo.memory_stats(db))


# ---------------------------------------------------------------------------
# 6. 项目级 AI 基线（只读）与实例白名单覆盖
# ---------------------------------------------------------------------------


@router.get("/ai/baseline", response_model=BaselinePackageOut, summary="读取项目级 AI 基线（只读）")
def get_public_ai_baseline() -> BaselinePackageOut:
    """读取随服务端发布的项目级只读基线（公开；不预置任何 provider/密钥/默认云端地址）。"""
    return _baseline_package_out(_load_bundled_or_422())


@router.get("/admin/ai/baseline", response_model=BaselineAdminOut, summary="管理员查看项目级基线")
def get_admin_ai_baseline(admin: AdminDep, db: DbDep) -> BaselineAdminOut:
    """管理员查看只读项目级基线与本实例白名单覆盖（未合并、不回写项目级）。"""
    del admin
    loaded = _load_bundled_or_422()
    return BaselineAdminOut(
        package=_baseline_package_out(loaded),
        overrides=repo.get_baseline_overrides(db),
        editable_keys=list(BASELINE_OVERRIDE_WHITELIST),
        redline_keys=list(BASELINE_REDLINE_KEYS),
    )


@router.put("/admin/ai/baseline", response_model=BaselineAdminOut, summary="更新实例基线覆盖")
def put_admin_ai_baseline(
    body: BaselineOverrideUpdate, admin: AdminDep, db: DbDep
) -> BaselineAdminOut:
    """更新实例白名单覆盖（仅管理员）；安全红线/种子记忆/工具策略等不可覆盖（422）。"""
    loaded = _load_bundled_or_422()
    overrides = repo.set_baseline_overrides(
        db, body.overrides, actor_id=str(admin["id"]), baseline_version=loaded.version
    )
    return BaselineAdminOut(
        package=_baseline_package_out(loaded),
        overrides=overrides,
        editable_keys=list(BASELINE_OVERRIDE_WHITELIST),
        redline_keys=list(BASELINE_REDLINE_KEYS),
    )


@router.post(
    "/admin/ai/baseline/load", response_model=BaselineLoadOut, summary="加载内置基线并物化种子记忆"
)
def load_admin_ai_baseline(admin: AdminDep, db: DbDep) -> BaselineLoadOut:
    """加载内置项目级基线并把只读种子记忆幂等同步进 ``memories``（仅管理员）。"""
    result = repo.load_bundled_baseline_seeds(db, actor_id=str(admin["id"]))
    return BaselineLoadOut.model_validate(result)
