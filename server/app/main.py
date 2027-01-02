"""FastAPI 应用工厂、路由挂载与统一错误格式。"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api import (
    auth_router,
    health_router,
    ingest_router,
    jobs_router,
    knowledge_router,
    question_types_router,
    questions_router,
    reviews_router,
    rubrics_router,
    sources_router,
    teaching_paths_router,
)
from app.api.admin_users import router as admin_users_router
from app.api.s3_ai import router as s3_ai_router
from app.api.s3_content import router as s3_content_router
from app.api.s3_d import router as s3_d_router
from app.api.s3_notes import router as s3_notes_router
from app.api.s3_ops import router as s3_ops_router
from app.config import Settings, load_settings
from app.errors import AppError
from app.s3_ai.limits import AiLimiters

API_V1_PREFIX = "/api/v1"

# HTTP 状态码 -> (错误码, 固定的安全文案)。文案不直接透传 exc.detail，
# 避免把内部路径、堆栈或框架细节带给客户端。
_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("BAD_REQUEST", "Bad request"),
    401: ("UNAUTHORIZED", "Unauthorized"),
    403: ("FORBIDDEN", "Forbidden"),
    404: ("NOT_FOUND", "Not found"),
    405: ("METHOD_NOT_ALLOWED", "Method not allowed"),
    406: ("NOT_ACCEPTABLE", "Not acceptable"),
    409: ("CONFLICT", "Conflict"),
    413: ("PAYLOAD_TOO_LARGE", "Payload too large"),
    415: ("UNSUPPORTED_MEDIA_TYPE", "Unsupported media type"),
    422: ("VALIDATION_ERROR", "Validation error"),
    429: ("TOO_MANY_REQUESTS", "Too many requests"),
    500: ("INTERNAL_ERROR", "Internal server error"),
    503: ("SERVICE_UNAVAILABLE", "Service unavailable"),
}
_FALLBACK_ERROR: tuple[str, str] = ("HTTP_ERROR", "Request failed")

#: OpenAPI 的路径项（Path Item）中可能出现的 HTTP 方法。
_OPENAPI_METHODS: frozenset[str] = frozenset(
    {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
)

#: 统一错误响应体（与静态 ``shared/openapi/q1-server-v1.yaml`` 的 ErrorResponse 一致）。
_ERROR_RESPONSE_SCHEMA: dict[str, Any] = {
    "title": "ErrorResponse",
    "description": '统一错误响应：{"error": {"code", "message", "details"}}。',
    "type": "object",
    "additionalProperties": False,
    "required": ["error"],
    "properties": {
        "error": {
            "type": "object",
            "additionalProperties": False,
            "required": ["code", "message", "details"],
            "properties": {
                "code": {
                    "type": "string",
                    "minLength": 1,
                    "description": "稳定错误码，如 NOT_FOUND、VALIDATION_ERROR。",
                },
                "message": {
                    "type": "string",
                    "minLength": 1,
                    "description": "人类可读错误说明；不得含密钥、堆栈或内部路径。",
                },
                "details": {
                    "type": "object",
                    "description": "附加细节，默认空对象。",
                },
            },
        }
    },
}


def _unify_error_responses(schema: dict[str, Any]) -> dict[str, Any]:
    """把 OpenAPI 中 FastAPI 默认的 422 校验错误统一为契约 ``ErrorResponse``。

    仅改 OpenAPI 文档，不改任何路由行为：注入 ``components.schemas.ErrorResponse``；
    把每个 operation 的 422 响应（以及引用了 ``HTTPValidationError`` 的组件响应模板）
    替换为 ``$ref: '#/components/schemas/ErrorResponse'``；最后移除不再被引用的
    ``HTTPValidationError`` / ``ValidationError`` 组件。
    """
    components = schema.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    schemas["ErrorResponse"] = copy.deepcopy(_ERROR_RESPONSE_SCHEMA)
    validation_refs = frozenset(
        {
            "#/components/schemas/HTTPValidationError",
            "#/components/schemas/ValidationError",
        }
    )

    def _replace_validation_response(response: object) -> None:
        if not isinstance(response, dict):
            return
        content = response.get("content")
        if not isinstance(content, dict):
            content = {}
            response["content"] = content
        content["application/json"] = {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
        response["description"] = "请求参数校验失败（统一错误格式）"

    def _references_validation_error(response: object) -> bool:
        if not isinstance(response, dict):
            return False
        content = response.get("content")
        if not isinstance(content, dict):
            return False
        json_content = content.get("application/json")
        if not isinstance(json_content, dict):
            return False
        schema_ref = json_content.get("schema")
        return isinstance(schema_ref, dict) and schema_ref.get("$ref") in validation_refs

    for path_item in schema.get("paths", {}).values():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method.lower() not in _OPENAPI_METHODS or not isinstance(operation, dict):
                continue
            responses = operation.get("responses")
            if not isinstance(responses, dict):
                continue
            for status_code, response in responses.items():
                if str(status_code) == "422":
                    _replace_validation_response(response)

    component_responses = components.get("responses")
    if isinstance(component_responses, dict):
        for response in component_responses.values():
            if _references_validation_error(response):
                _replace_validation_response(response)

    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    return schema


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """构造契约统一的错误响应体 ``{"error": {"code", "message", "details"}}``。"""
    body: dict[str, object] = {
        "error": {
            "code": code,
            "message": message,
            "details": {} if details is None else details,
        }
    }
    return JSONResponse(status_code=status_code, content=body, headers=headers)


async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """统一处理 Starlette/FastAPI ``HTTPException``，包括路由层的 404 与 405。"""
    code, message = _HTTP_ERRORS.get(exc.status_code, _FALLBACK_ERROR)
    return _error_response(exc.status_code, code, message, headers=exc.headers)


async def _validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """把请求校验错误统一为 422，``details`` 不回显原始输入。"""
    return _error_response(422, "VALIDATION_ERROR", "Validation error")


async def _app_exception_handler(request: Request, exc: AppError) -> JSONResponse:
    """把 :class:`app.errors.AppError` 映射为统一错误响应，只使用其可公开属性。"""
    return _error_response(exc.status_code, exc.code, exc.message, exc.details)


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """兜底未捕获异常为 500，只返回通用文案，不泄露堆栈或内部路径。"""
    return _error_response(500, "INTERNAL_ERROR", "Internal server error")


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。

    每次调用都通过 :func:`app.config.load_settings` 重新读取环境变量，并把结果
    绑定到 ``application.state.settings``。因此用 ``monkeypatch`` 修改环境变量
    后新建 app 即可生效，已经创建的 app 保持自己的配置不变。

    S1 注册 ``/api/v1/health``、``/api/v1/capabilities``、出处簿（sources）、知识库
    （knowledge-nodes / knowledge-edges）、题库（questions）、把关台（reviews）、任务队列
    （jobs）、账户/会话（auth）、录入管线与资产（ingest）与教学路径配置（teaching-paths）
    路由；S2 增加评分细则（rubrics）与题型卡（question-types）公开只读路由；不注册
    V3 其他功能路由。
    """
    settings: Settings = load_settings()
    application = FastAPI(
        title="派蒙的冒险笔记 服务端",
        description="派蒙的冒险笔记 Windows 服务端（S1 内容底座）。",
        version=__version__,
    )
    application.state.settings = settings
    # 进程内 AI 限流与 provider 并发计数（按应用实例隔离；见 app/s3_ai/limits.py）。
    application.state.ai_limiters = AiLimiters()
    application.include_router(health_router, prefix=API_V1_PREFIX)
    application.include_router(sources_router, prefix=API_V1_PREFIX)
    application.include_router(knowledge_router, prefix=API_V1_PREFIX)
    application.include_router(questions_router, prefix=API_V1_PREFIX)
    application.include_router(rubrics_router, prefix=API_V1_PREFIX)
    application.include_router(question_types_router, prefix=API_V1_PREFIX)
    application.include_router(reviews_router, prefix=API_V1_PREFIX)
    application.include_router(jobs_router, prefix=API_V1_PREFIX)
    application.include_router(auth_router, prefix=API_V1_PREFIX)
    application.include_router(admin_users_router, prefix=API_V1_PREFIX)
    application.include_router(ingest_router, prefix=API_V1_PREFIX)
    application.include_router(teaching_paths_router, prefix=API_V1_PREFIX)
    # S3（2026-12-31）：服务端补齐模块（严格导入；缺模块/导入失败直接暴露，不再容错跳过）。
    application.include_router(s3_content_router, prefix=API_V1_PREFIX)
    application.include_router(s3_notes_router, prefix=API_V1_PREFIX)
    application.include_router(s3_ai_router, prefix=API_V1_PREFIX)
    application.include_router(s3_ops_router, prefix=API_V1_PREFIX)
    application.include_router(s3_d_router, prefix=API_V1_PREFIX)
    application.add_exception_handler(AppError, _app_exception_handler)
    application.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    application.add_exception_handler(RequestValidationError, _validation_exception_handler)
    application.add_exception_handler(Exception, _unhandled_exception_handler)

    def custom_openapi() -> dict[str, Any]:
        """生成并缓存 OpenAPI；422 校验错误统一引用 ErrorResponse。"""
        if application.openapi_schema is not None:
            return application.openapi_schema
        schema = _unify_error_responses(FastAPI.openapi(application))
        application.openapi_schema = schema
        return schema

    application.openapi = custom_openapi  # type: ignore[method-assign]
    return application


#: uvicorn 入口：``uvicorn app.main:app --app-dir server``。
app = create_app()
