"""S3 AI 测试共用辅助：测试用户/会话 seed、只读查询与统一错误断言。

测试全部使用 ``tmp_path`` 独立数据库；绝不触碰仓库 ``server/data/``。
测试用密钥均为明显的假值（``sk-test-...``），不是任何真实凭据。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import httpx

from app.db import apply_migrations, connect
from app.db.transaction import transaction


def seed_user(
    db_path: Path,
    user_id: str,
    *,
    role: str = "member",
    username: str | None = None,
) -> dict[str, str]:
    """直接 SQL 写入一个测试用户与确定性会话，返回 Bearer 请求头。

    token = ``test-token-<user_id>``；库中只存 SHA-256 摘要；``expires_at`` 为远期。
    """
    token = "test-token-" + user_id
    now = "2026-12-31T00:00:00.000+00:00"
    expires_at = "2099-01-01T00:00:00.000+00:00"
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        with transaction(conn):
            conn.execute(
                "INSERT INTO users (id, username, password_hash, role, display_name, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    user_id,
                    username or user_id,
                    "test-only-password-hash",
                    role,
                    None,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, "
                "revoked_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (
                    "ses_" + user_id,
                    user_id,
                    hashlib.sha256(token.encode("utf-8")).hexdigest(),
                    expires_at,
                    now,
                ),
            )
    finally:
        conn.close()
    return {"Authorization": f"Bearer {token}"}


def query_all(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """在独立只读连接上执行查询并返回字典行（测试结束后连接关闭）。"""
    conn = connect(db_path)
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def query_scalar(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> Any:
    """返回首行首列（无行时返回 None）。"""
    rows = query_all(db_path, sql, params)
    if not rows:
        return None
    return next(iter(rows[0].values()))


def assert_error(response: httpx.Response, status_code: int, code: str) -> dict[str, Any]:
    """断言统一错误格式与状态码/错误码，并返回 ``error`` 对象。"""
    assert response.status_code == status_code, (response.status_code, response.text[:500])
    body = response.json()
    assert set(body) == {"error"}, body
    error = body["error"]
    assert set(error) == {"code", "message", "details"}, error
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)
    return dict(error)


def audit_rows(db_path: Path, *, target_type: str | None = None) -> list[dict[str, Any]]:
    """读取审计行（可按目标类型过滤），按写入顺序返回。"""
    if target_type is None:
        return query_all(db_path, "SELECT * FROM audit_logs ORDER BY rowid ASC")
    return query_all(
        db_path,
        "SELECT * FROM audit_logs WHERE target_type = ? ORDER BY rowid ASC",
        (target_type,),
    )


def table_dump_contains(db_path: Path, table: str, needle: str) -> bool:
    """判断表中任意一行的任意列文本是否包含 ``needle``（用于“明文不落库”断言）。"""
    rows = query_all(db_path, f"SELECT * FROM {table}")
    for row in rows:
        for value in row.values():
            if value is not None and needle in str(value):
                return True
    return False
