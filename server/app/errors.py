"""应用级异常：携带可公开的 HTTP 状态码、错误码、短句与结构化详情。

错误响应由 :func:`app.main.create_app` 注册的异常处理器统一转换为
``{"error": {"code", "message", "details"}}``。``message`` 只能是可公开的稳定
短句，不得包含 SQL、文件路径、堆栈或用户输入原文；``details`` 只放安全的结构化
字段（例如 ``{"field": "usage_scope"}``），不放整条记录。
"""

from __future__ import annotations

from collections.abc import Mapping


class AppError(Exception):
    """可公开的应用程序异常基类（默认 HTTP 500）。

    属性:
        status_code: 返回给客户端的 HTTP 状态码。
        code: 稳定的机器可读错误码，如 ``SOURCE_NOT_FOUND``。
        message: 可公开的短句，不含内部细节。
        details: 只含安全结构化字段的字典。
    """

    status_code: int = 500

    def __init__(
        self,
        code: str,
        message: str,
        details: Mapping[str, object] | None = None,
    ) -> None:
        """初始化异常。

        参数:
            code: 稳定的错误码字符串，如 ``"SOURCE_NOT_FOUND"``。
            message: 可公开的稳定短句，不得包含内部细节或用户输入原文。
            details: 可选的安全结构化详情（浅拷贝保存）；默认空字典。
        """
        self.code: str = code
        self.message: str = message
        self.details: dict[str, object] = dict(details) if details is not None else {}
        super().__init__(message)


class BadRequestError(AppError):
    """400：请求语义非法（如空的 PATCH 更新）。"""

    status_code: int = 400


class UnauthorizedError(AppError):
    """401：缺少身份凭证或凭证无效。"""

    status_code: int = 401


class ForbiddenError(AppError):
    """403：身份有效但无权执行该操作（角色越权、非提交人撤回、自审等）。"""

    status_code: int = 403


class NotFoundError(AppError):
    """404：请求的资源不存在。"""

    status_code: int = 404


class ConflictError(AppError):
    """409：请求与资源当前状态冲突。"""

    status_code: int = 409


class UnprocessableError(AppError):
    """422：请求格式合法但违反业务规则（如许可范围不允许）。"""

    status_code: int = 422


__all__ = [
    "AppError",
    "BadRequestError",
    "ConflictError",
    "ForbiddenError",
    "NotFoundError",
    "UnauthorizedError",
    "UnprocessableError",
]
