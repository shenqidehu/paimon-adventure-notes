"""账户/会话（auth）仓储层：注册、凭证校验、会话签发/解析/撤销。

本模块只依赖 ``sqlite3.Connection``、应用异常、事务上下文与 :mod:`app.auth`
纯函数，不依赖 FastAPI。

安全与事务约定
--------------
- 所有 SQL 值通过 ``?`` 参数绑定；表名/列名均为硬编码常量。
- 密码只以 scrypt 哈希落库（``users.password_hash``），会话令牌只以 SHA-256 hex
  摘要落库（``sessions.token_hash``）；任何函数的返回值都不含 ``password_hash``
  或 ``token_hash``（统一为 ``UserOut`` 的五个字段：id/username/role/display_name/
  created_at）。
- 写操作在单个 ``BEGIN IMMEDIATE`` 事务内完成（``app.db.transaction.transaction``）；
  scrypt 等慢计算放在写锁之外，避免阻塞其他写者。
- ``register_user`` 以 ``SELECT COUNT(*) FROM users`` 在写锁内判定首个用户：
  计数为 0 → ``role="admin"``，否则 ``role="member"``；``users.username`` 的
  UNIQUE 约束兜底并发同名注册 → 409 ``USERNAME_TAKEN``。
- ``resolve_session`` 要求会话未撤销（``revoked_at IS NULL``）且未过期
  （``expires_at > now``，同口径 UTC 毫秒字符串按字典序比较等价于时间序）。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta

from app.auth import hash_password, hash_session_token, new_session_token, verify_password
from app.db.transaction import transaction
from app.errors import AppError, ConflictError, NotFoundError, UnprocessableError
from app.repositories.sources import now_utc_iso

#: 对外返回的用户字段（与 ``UserOut`` 一一对应；不含 ``password_hash``/``updated_at``）。
USER_COLUMNS: tuple[str, ...] = ("id", "username", "role", "display_name", "created_at")

_USER_SELECT: str = "SELECT id, username, role, display_name, created_at FROM users"
_ADMIN_USER_SELECT: str = (
    "SELECT id, username, display_name, role, created_at, updated_at FROM users"
)
_INSERT_USER_SQL: str = (
    "INSERT INTO users (id, username, password_hash, role, display_name, created_at, updated_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)"
)
_INSERT_SESSION_SQL: str = (
    "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, revoked_at) "
    "VALUES (?, ?, ?, ?, ?, NULL)"
)
_RESOLVE_SESSION_SQL: str = (
    "SELECT u.id AS id, u.username AS username, u.role AS role, "
    "u.display_name AS display_name, u.created_at AS created_at "
    "FROM sessions AS s JOIN users AS u ON u.id = s.user_id "
    "WHERE s.token_hash = ? AND s.revoked_at IS NULL AND s.expires_at > ?"
)
_REVOKE_SESSION_SQL: str = (
    "UPDATE sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL"
)

_USERNAME_TAKEN_MESSAGE = "Username already taken"
_VALIDATION_ERROR_MESSAGE = "Validation error"
_INTERNAL_ERROR_MESSAGE = "Internal server error"
_USER_NOT_FOUND_MESSAGE = "User not found"

#: 用户不存在时用于等时校验的占位哈希（避免通过响应耗时枚举用户名是否存在）。
_DUMMY_PASSWORD_HASH: str = hash_password("q1-dummy-password-for-timing-equalization")


def new_user_id() -> str:
    """生成不可猜测的用户 ID：``usr_`` 加 32 位小写十六进制（uuid4）。"""
    return f"usr_{uuid.uuid4().hex}"


def new_session_id() -> str:
    """生成不可猜测的会话 ID：``ses_`` 加 32 位小写十六进制（uuid4）。"""
    return f"ses_{uuid.uuid4().hex}"


def _user_dict(row: sqlite3.Row) -> dict[str, object]:
    """把用户行裁剪为 ``UserOut`` 的五个字段（丢弃 ``password_hash``/``updated_at``）。"""
    return {column: row[column] for column in USER_COLUMNS}


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把写入时的 ``IntegrityError`` 转译为稳定错误码，不透传 SQL 细节。

    ``users.username`` 的 UNIQUE 冲突 → 409 ``USERNAME_TAKEN``；CHECK/NOT NULL 失败
    → 422 ``VALIDATION_ERROR``（模型层已前置校验，正常请求不会触发）；其余 → 500
    ``INTERNAL_ERROR``（通用文案）。
    """
    text = str(exc)
    if "UNIQUE constraint failed" in text and "users.username" in text:
        return ConflictError("USERNAME_TAKEN", _USERNAME_TAKEN_MESSAGE)
    if "CHECK constraint failed" in text or "NOT NULL constraint failed" in text:
        return UnprocessableError("VALIDATION_ERROR", _VALIDATION_ERROR_MESSAGE)
    return AppError("INTERNAL_ERROR", _INTERNAL_ERROR_MESSAGE)


def register_user(
    conn: sqlite3.Connection,
    *,
    username: str,
    password: str,
    display_name: str | None = None,
) -> dict[str, object]:
    """注册一个本地用户并返回 ``UserOut`` 字段（不含 ``password_hash``）。

    在单个 ``BEGIN IMMEDIATE`` 事务内：写锁内 ``SELECT COUNT(*) FROM users`` 为 0 时
    ``role="admin"``，否则 ``role="member"``（首个本地开发用户即管理员）；``id`` 为
    ``usr_`` + uuid4 hex；``created_at == updated_at == now``（UTC 毫秒字符串）。
    密码只以 scrypt 哈希落库（哈希在进入事务前计算，不占用写锁）。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        username: 用户名（唯一；大小写敏感，按原值存取）。
        password: 明文密码（只用于计算哈希，绝不落库）。
        display_name: 可选显示名。

    返回:
        ``{"id", "username", "role", "display_name", "created_at"}``。

    异常:
        :class:`app.errors.ConflictError`：用户名已存在（409 ``USERNAME_TAKEN``）。
        :class:`app.errors.UnprocessableError`：CHECK/NOT NULL 约束失败（422
            ``VALIDATION_ERROR``，仓储直调传非法值时的兜底）。
        :class:`app.errors.AppError`：其他约束失败（500 ``INTERNAL_ERROR``）。
    """
    password_hash = hash_password(password)
    user_id = new_user_id()
    now = now_utc_iso()
    try:
        with transaction(conn):
            existing = conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
            if existing is not None:
                raise ConflictError("USERNAME_TAKEN", _USERNAME_TAKEN_MESSAGE)
            total_row = conn.execute("SELECT COUNT(*) AS total FROM users").fetchone()
            role = "admin" if int(total_row["total"]) == 0 else "member"
            conn.execute(
                _INSERT_USER_SQL,
                (user_id, username, password_hash, role, display_name, now, now),
            )
            row = conn.execute(f"{_USER_SELECT} WHERE id = ?", (user_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise _translate_integrity_error(exc) from exc
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的用户回读失败")
    return _user_dict(row)


def authenticate_user(
    conn: sqlite3.Connection,
    username: str,
    password: str,
) -> dict[str, object] | None:
    """校验用户名与密码；成功返回 ``UserOut`` 字段，否则返回 ``None``。

    用户不存在与密码错误返回同样的 ``None``（不区分原因）；用户不存在时仍对占位哈希
    做一次 scrypt 校验，避免通过响应耗时枚举用户名。返回值不含 ``password_hash``。

    参数:
        conn: SQLite 连接。
        username: 用户名（精确匹配，大小写敏感）。
        password: 待校验的明文密码。

    返回:
        ``{"id", "username", "role", "display_name", "created_at"}`` 或 ``None``。
    """
    row = conn.execute(
        "SELECT id, username, password_hash, role, display_name, created_at "
        "FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    if row is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        return None
    if not verify_password(password, str(row["password_hash"])):
        return None
    return _user_dict(row)


def create_session(
    conn: sqlite3.Connection,
    user_id: str,
    ttl_hours: int,
) -> dict[str, object]:
    """为用户签发一个 Bearer 会话，返回 ``{token, token_type, expires_at, user}``。

    在单个 ``BEGIN IMMEDIATE`` 事务内确认用户存在并插入 ``sessions`` 行：``id`` 为
    ``ses_`` + uuid4 hex；数据库只存 ``token_hash = SHA-256(token)``（hex），不存明文
    token；``expires_at = now + ttl_hours``（UTC 毫秒字符串）、``created_at = now``、
    ``revoked_at = NULL``。明文 ``token`` 只出现在本次返回值中。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        user_id: 已存在的用户 ID。
        ttl_hours: 会话有效期（正整数小时）。

    返回:
        ``{"token": str, "token_type": "bearer", "expires_at": str, "user": dict}``；
        ``user`` 为 ``UserOut`` 的五个字段。

    异常:
        ``ValueError``：``ttl_hours`` 不是正整数。
        :class:`app.errors.NotFoundError`：用户不存在（404 ``USER_NOT_FOUND``）。
    """
    if isinstance(ttl_hours, bool) or not isinstance(ttl_hours, int) or ttl_hours <= 0:
        raise ValueError("ttl_hours 必须是正整数")
    session_id = new_session_id()
    token = new_session_token()
    token_hash = hash_session_token(token)
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="milliseconds")
    expires_at = (now_dt + timedelta(hours=ttl_hours)).isoformat(timespec="milliseconds")
    with transaction(conn):
        row = conn.execute(f"{_USER_SELECT} WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise NotFoundError("USER_NOT_FOUND", _USER_NOT_FOUND_MESSAGE)
        conn.execute(
            _INSERT_SESSION_SQL,
            (session_id, user_id, token_hash, expires_at, now),
        )
    return {
        "token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": _user_dict(row),
    }


def resolve_session(conn: sqlite3.Connection, token: str) -> dict[str, object] | None:
    """解析 Bearer 令牌，返回对应会话的用户（``UserOut`` 字段）或 ``None``。

    按 ``token_hash = SHA-256(token)`` 查 ``sessions JOIN users``，并要求
    ``revoked_at IS NULL`` 且 ``expires_at > now``（UTC 毫秒字符串字典序比较）；
    令牌不存在、已撤销、已过期、为空或非字符串一律返回 ``None``。

    参数:
        conn: SQLite 连接。
        token: 客户端出示的明文令牌。

    返回:
        ``{"id", "username", "role", "display_name", "created_at"}`` 或 ``None``。
    """
    if not isinstance(token, str) or not token:
        return None
    now = now_utc_iso()
    row = conn.execute(_RESOLVE_SESSION_SQL, (hash_session_token(token), now)).fetchone()
    if row is None:
        return None
    return _user_dict(row)


def revoke_session(conn: sqlite3.Connection, token: str) -> bool:
    """撤销令牌对应的会话：未撤销的会话置 ``revoked_at=now``，返回是否命中。

    在单个 ``BEGIN IMMEDIATE`` 事务内执行 ``UPDATE sessions SET revoked_at = ?
    WHERE token_hash = ? AND revoked_at IS NULL``。令牌不存在、已撤销、为空或非字符串
    返回 ``False``（幂等，不报错）；已过期但尚未撤销的会话仍会被标记撤销并返回 ``True``。
    """
    if not isinstance(token, str) or not token:
        return False
    now = now_utc_iso()
    with transaction(conn):
        cursor = conn.execute(_REVOKE_SESSION_SQL, (now, hash_session_token(token)))
        return cursor.rowcount > 0


def get_user(conn: sqlite3.Connection, user_id: str) -> dict[str, object] | None:
    """按 ID 读取用户公开字段（``UserOut`` 五字段）；不存在返回 ``None``。"""
    row = conn.execute(f"{_USER_SELECT} WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    return _user_dict(row)


def _admin_user_dict(row: sqlite3.Row) -> dict[str, object]:
    """把用户行裁剪为管理员视图字段（不含 ``password_hash``）。"""
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_users(
    conn: sqlite3.Connection, *, limit: int = 50, offset: int = 0
) -> tuple[list[dict[str, object]], int]:
    """按 ``id`` 升序列出用户（不含 ``password_hash``），返回 ``(items, total)``。

    ``total`` 为 ``users`` 表全量行数（不受 ``limit``/``offset`` 影响）；``limit`` 须为
    正整数、``offset`` 非负整数。
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit 必须 >= 1")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset 必须 >= 0")
    total_row = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
    total = int(total_row["n"]) if total_row is not None else 0
    rows = conn.execute(
        f"{_ADMIN_USER_SELECT} ORDER BY id ASC LIMIT ? OFFSET ?", (limit, offset)
    ).fetchall()
    return [_admin_user_dict(row) for row in rows], total


def update_user_role(
    conn: sqlite3.Connection,
    user_id: str,
    role: str,
    *,
    actor_id: str,
) -> dict[str, object] | None:
    """在写事务内修改用户角色并写审计；用户不存在返回 ``None``。

    不能把最后一个 ``admin`` 降级为 ``member``：写锁内统计 ``users.role='admin'`` 的
    行数，若目标当前是 admin、目标角色不是 admin 且 admin 总数不超过 1 → 409
    ``LAST_ADMIN_FORBIDDEN``（不改任何数据、不写审计）。角色未变化时幂等返回当前行
    （不刷新 ``updated_at``、不写审计）。

    审计：``audit_logs.target_type='other'``（既有 14 项枚举不含 ``user``，沿用
    ``other`` + ``details.target="user"`` 的先例）、``action='update_user_role'``、
    ``decision='not_applicable'``；不记录口令哈希等敏感字段。
    """
    if role not in ("admin", "member"):
        raise ValueError("role 必须是 admin 或 member")
    now = now_utc_iso()
    with transaction(conn):
        row = conn.execute(f"{_ADMIN_USER_SELECT} WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        current_role = str(row["role"])
        if current_role == role:
            return _admin_user_dict(row)
        if current_role == "admin" and role != "admin":
            admin_row = conn.execute(
                "SELECT COUNT(*) AS n FROM users WHERE role = 'admin'"
            ).fetchone()
            admin_count = int(admin_row["n"]) if admin_row is not None else 0
            if admin_count <= 1:
                raise ConflictError(
                    "LAST_ADMIN_FORBIDDEN",
                    "Cannot demote the last administrator",
                )
        cursor = conn.execute(
            "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
            (role, now, user_id),
        )
        if cursor.rowcount != 1:  # pragma: no cover - 写锁下已确认行存在
            raise RuntimeError("用户角色更新失败")
        conn.execute(
            "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, "
            "reviewed_by, decision, comment, details, target_version, created_at) "
            "VALUES (?, 'other', ?, 'update_user_role', ?, NULL, 'not_applicable', NULL, "
            "?, 1, ?)",
            (
                f"aud_{uuid.uuid4().hex}",
                user_id,
                actor_id,
                json.dumps(
                    {"target": "user", "from_role": current_role, "to_role": role},
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                now,
            ),
        )
        updated = conn.execute(f"{_ADMIN_USER_SELECT} WHERE id = ?", (user_id,)).fetchone()
    if updated is None:  # pragma: no cover - 同一事务内刚更新的行必定可读
        raise RuntimeError("用户角色更新回读失败")
    return _admin_user_dict(updated)


__all__ = [
    "USER_COLUMNS",
    "authenticate_user",
    "create_session",
    "get_user",
    "list_users",
    "new_session_id",
    "new_user_id",
    "register_user",
    "resolve_session",
    "revoke_session",
    "update_user_role",
]
