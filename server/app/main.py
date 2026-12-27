"""FastAPI 应用工厂、路由挂载与统一错误格式。"""

from __future__ import annotations

from collections.abc import Mapping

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
    questions_router,
    reviews_router,
    sources_router,
    teaching_paths_router,
)
from app.config import Settings, load_settings
from app.errors import AppError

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
    路由；不注册 V3 其他功能路由。
    """
    settings: Settings = load_settings()
    application = FastAPI(
        title="派蒙的冒险笔记 服务端",
        description="派蒙的冒险笔记 Windows 服务端（S1 内容底座）。",
        version=__version__,
    )
    application.state.settings = settings
    application.include_router(health_router, prefix=API_V1_PREFIX)
    application.include_router(sources_router, prefix=API_V1_PREFIX)
    application.include_router(knowledge_router, prefix=API_V1_PREFIX)
    application.include_router(questions_router, prefix=API_V1_PREFIX)
    application.include_router(reviews_router, prefix=API_V1_PREFIX)
    application.include_router(jobs_router, prefix=API_V1_PREFIX)
    application.include_router(auth_router, prefix=API_V1_PREFIX)
    application.include_router(ingest_router, prefix=API_V1_PREFIX)
    application.include_router(teaching_paths_router, prefix=API_V1_PREFIX)
    application.add_exception_handler(AppError, _app_exception_handler)
    application.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    application.add_exception_handler(RequestValidationError, _validation_exception_handler)
    application.add_exception_handler(Exception, _unhandled_exception_handler)
    return application


#: uvicorn 入口：``uvicorn app.main:app --app-dir server``。
app = create_app()
