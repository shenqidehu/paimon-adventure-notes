"""管理员账户管理 HTTP 路由（供桌面端 D-14 账户与角色页使用）。

路由清单（完整路径含 ``/api/v1`` 前缀，tag 复用既有 ``auth``）::

    GET   /admin/users            200  管理员：列出全部用户（``limit``/``offset``；
                                        默认 50，上限 200）
    PATCH /admin/users/{user_id}  200  管理员：修改用户角色（``admin``/``member``）

权限：未登录 401 ``UNAUTHENTICATED``；已登录的非管理员 403 ``FORBIDDEN``。
响应对象字段：``id``/``username``/``display_name``/``role``/``created_at``/``updated_at``，
绝不含 ``password_hash``。不能把最后一个 ``admin`` 降级（409 ``LAST_ADMIN_FORBIDDEN``）；
用户不存在 404 ``USER_NOT_FOUND``。角色变更写审计（``target_type="other"``、
``action="update_user_role"``，既有审计枚举不含 ``user``）。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.deps import get_current_user, get_db
from app.errors import ForbiddenError, NotFoundError
from app.repositories import auth as repo
from app.schemas.auth import AdminUserListOut, AdminUserOut, AdminUserRoleUpdate

router = APIRouter(tags=["auth"])

_USER_NOT_FOUND_MESSAGE = "User not found"
_FORBIDDEN_MESSAGE = "Administrator role required"


def _require_admin(
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> dict[str, object]:
    """管理员依赖：已认证但 ``role != "admin"`` → 403 ``FORBIDDEN``。"""
    if user.get("role") != "admin":
        raise ForbiddenError("FORBIDDEN", _FORBIDDEN_MESSAGE)
    return user


DbDep = Annotated[sqlite3.Connection, Depends(get_db)]
AdminDep = Annotated[dict[str, object], Depends(_require_admin)]


@router.get(
    "/admin/users",
    response_model=AdminUserListOut,
    summary="列出账户（仅管理员）",
)
def list_admin_users(
    admin: AdminDep,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    offset: Annotated[int, Query(ge=0, description="跳过的条数（默认 0）")] = 0,
) -> AdminUserListOut:
    """列出全部用户（仅管理员；``id`` 升序，``limit``/``offset`` 分页）。

    ``total`` 为全部用户数（不受分页影响）；每项含 ``id``/``username``/``display_name``/
    ``role``/``created_at``/``updated_at``，绝不含 ``password_hash``。未登录 401；非管理员
    403 ``FORBIDDEN``。
    """
    del admin
    items, total = repo.list_users(db, limit=limit, offset=offset)
    return AdminUserListOut(
        items=[AdminUserOut.model_validate(item) for item in items], total=total
    )


@router.patch(
    "/admin/users/{user_id}",
    response_model=AdminUserOut,
    summary="修改用户角色（仅管理员）",
)
def update_admin_user(
    user_id: str,
    body: AdminUserRoleUpdate,
    admin: AdminDep,
    db: DbDep,
) -> AdminUserOut:
    """修改用户角色（仅管理员）：``{"role": "admin" | "member"}``。

    不能把最后一个 ``admin`` 降级 → 409 ``LAST_ADMIN_FORBIDDEN``；用户不存在 → 404
    ``USER_NOT_FOUND``；角色未变化时幂等返回当前对象（不写审计、不刷新 ``updated_at``）。
    成功变更写一条审计（``target_type="other"``、``action="update_user_role"``）。
    """
    row = repo.update_user_role(db, user_id, body.role.value, actor_id=str(admin["id"]))
    if row is None:
        raise NotFoundError("USER_NOT_FOUND", _USER_NOT_FOUND_MESSAGE)
    return AdminUserOut.model_validate(row)


__all__ = ["router"]
