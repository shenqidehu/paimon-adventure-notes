"""账户/会话（auth）的 Pydantic v2 请求/响应模型。

所有模型 ``extra="forbid"`` 拒绝未知字段；请求模型只接受注册/登录所需的公开字段，
响应模型 ``UserOut``/``SessionOut`` 绝不包含 ``password_hash`` 或 ``token_hash``。
时间字段复用 :data:`app.schemas.sources.DateTimeUTC`（验证为 UTC，JSON 序列化为
UTC ISO 8601 毫秒字符串，如 ``2026-12-27T01:23:45.678+00:00``）。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.auth import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.schemas.sources import DateTimeUTC

#: 用户名允许的字符集（ASCII 字母、数字、下划线、点、连字符）。
USERNAME_PATTERN: str = r"^[A-Za-z0-9_.-]+$"
USERNAME_MIN_LENGTH: int = 3
USERNAME_MAX_LENGTH: int = 64
DISPLAY_NAME_MAX_LENGTH: int = 100


class UserRole(StrEnum):
    """用户角色（与 ``users.role`` 的 CHECK 约束一致）：首个本地用户为 admin。"""

    ADMIN = "admin"
    MEMBER = "member"


def _require_utf8(value: str | None) -> str | None:
    """拒绝含孤立代理项、无法按 UTF-8 编码的字符串（避免落库/哈希时 500）。"""
    if value is None:
        return None
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("必须是合法的 UTF-8 字符串") from exc
    return value


#: 用户名：3..64 个字符，只允许 ``[A-Za-z0-9_.-]``。
Username = Annotated[
    str,
    Field(
        min_length=USERNAME_MIN_LENGTH,
        max_length=USERNAME_MAX_LENGTH,
        pattern=USERNAME_PATTERN,
    ),
]

#: 注册密码：8..128 个字符的合法 UTF-8 字符串（不做 strip，原样送入 scrypt）。
RegisterPassword = Annotated[
    str,
    Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH),
    AfterValidator(_require_utf8),
]

#: 显示名：可选，最多 100 个字符的合法 UTF-8 字符串。
DisplayName = Annotated[
    str,
    Field(max_length=DISPLAY_NAME_MAX_LENGTH),
    AfterValidator(_require_utf8),
]


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class RegisterRequest(_StrictModel):
    """注册请求体：只接受 ``username``/``password``/可选 ``display_name``。

    出现 ``role``/``id``/``password_hash`` 等任何其他字段（含服务端管理字段）一律 422。
    """

    username: Username
    password: RegisterPassword
    display_name: DisplayName | None = None


class LoginRequest(_StrictModel):
    """登录请求体：用户名与密码都必须是 1..上限 的非空字符串。"""

    username: Annotated[str, Field(min_length=1, max_length=USERNAME_MAX_LENGTH)]
    password: Annotated[str, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]


class UserOut(_StrictModel):
    """用户公开表示：五个字段，绝不含 ``password_hash``/``updated_at``。"""

    id: str
    username: str
    role: UserRole
    display_name: str | None
    created_at: DateTimeUTC


class SessionOut(_StrictModel):
    """登录成功响应：明文令牌只在此处出现一次；``token_type`` 恒为 ``"bearer"``。"""

    token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: DateTimeUTC
    user: UserOut


class AdminUserOut(_StrictModel):
    """管理员视角的用户对象（含 ``updated_at``；绝不含 ``password_hash``）。"""

    id: str
    username: str
    display_name: str | None
    role: UserRole
    created_at: DateTimeUTC
    updated_at: DateTimeUTC


class AdminUserListOut(_StrictModel):
    """管理员列出用户（``id`` 升序；``total`` 为全部用户数，不受 limit/offset 影响）。"""

    items: list[AdminUserOut]
    total: int = Field(ge=0)


class AdminUserRoleUpdate(_StrictModel):
    """管理员修改用户角色（仅 ``role``；只允许 ``admin``/``member``）。"""

    role: UserRole


__all__ = [
    "DISPLAY_NAME_MAX_LENGTH",
    "USERNAME_MAX_LENGTH",
    "USERNAME_MIN_LENGTH",
    "USERNAME_PATTERN",
    "AdminUserListOut",
    "AdminUserOut",
    "AdminUserRoleUpdate",
    "DisplayName",
    "LoginRequest",
    "RegisterPassword",
    "RegisterRequest",
    "SessionOut",
    "UserOut",
    "UserRole",
    "Username",
]
