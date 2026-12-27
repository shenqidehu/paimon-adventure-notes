"""TASK-S1-W2-01-A1：账户/会话骨架（app.auth、auth 仓储、Bearer 依赖与 HTTP 路由）离线测试。

全部数据库/文件目录都落在 pytest 的 ``tmp_path``（``Q1_DB_PATH``、``Q1_FILES_DIR``）；
不使用 conftest 的默认 ``client`` 夹具写库，避免在仓库内生成 ``server/data/q1.db``。

覆盖（对应任务卡 A1 第 6 节）：
A 纯函数：密码长度常量、scrypt 哈希格式与随机盐、verify 正确/错密码/坏格式不抛异常、
  会话令牌与 SHA-256 摘要、Bearer 头解析边界；
B 仓储直调：首个 admin/后续 member、重名 409、密码与令牌只存哈希、authenticate 不区分
  失败原因、create_session/resolve_session/revoke_session/get_user、过期与撤销、非法 TTL、
  并发同名注册恰一成功、并发不同名注册恰一 admin 一 member；
C API：注册 201/重名 409/非法 422、登录 200/统一 401/422、me、logout 204 只撤销当前
  会话、过期 401、缺失/伪造/空白/非 Bearer 401、大小写不敏感与空白容忍、跨应用重启持久化、
  OpenAPI 路由与状态码；
D 安全：库中无明文密码与明文令牌、响应不回显凭据/内部细节、模型 extra="forbid" 与
  UserOut/SessionOut 不含哈希字段、错误响应统一格式。
"""

from __future__ import annotations

import base64
import hashlib
import re
import sqlite3
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    extract_bearer_token,
    hash_password,
    hash_session_token,
    new_session_token,
    verify_password,
)
from app.db import apply_migrations, connect
from app.errors import ConflictError, NotFoundError, UnauthorizedError
from app.repositories import auth as repo
from app.schemas.auth import LoginRequest, RegisterRequest, SessionOut, UserOut, UserRole

AUTH = "/api/v1/auth"
GOOD_PASSWORD = "correct horse battery"
UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
USER_ID_RE = re.compile(r"^usr_[0-9a-f]{32}$")
SESSION_ID_RE = re.compile(r"^ses_[0-9a-f]{32}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
HASH_RE = re.compile(r"^scrypt\$16384\$8\$1\$([A-Za-z0-9_-]+)\$([A-Za-z0-9_-]+)$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
USER_OUT_KEYS = {"id", "username", "role", "display_name", "created_at"}
SESSION_OUT_KEYS = {"token", "token_type", "expires_at", "user"}
ERROR_KEYS = {"code", "message", "details"}


# ---------------------------------------------------------------------------
# 夹具与辅助函数
# ---------------------------------------------------------------------------


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """把 Q1_DB_PATH/Q1_FILES_DIR 指向 tmp_path，返回两者路径。"""
    db_path = tmp_path / "auth-test.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    return {"db_path": db_path, "files_dir": files_dir}


@pytest.fixture()
def client(env: dict[str, Path]) -> Iterator[TestClient]:
    """用 tmp_path 环境变量新建应用实例的 TestClient（覆盖 conftest 的同名夹具）。"""
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


def _register(
    client: TestClient,
    username: str = "alice",
    password: str = GOOD_PASSWORD,
    display_name: str | None = None,
) -> Any:
    body: dict[str, Any] = {"username": username, "password": password}
    if display_name is not None:
        body["display_name"] = display_name
    return client.post(f"{AUTH}/register", json=body)


def _login(
    client: TestClient,
    username: str = "alice",
    password: str = GOOD_PASSWORD,
) -> Any:
    return client.post(f"{AUTH}/login", json={"username": username, "password": password})


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _open_db(env: dict[str, Path]) -> sqlite3.Connection:
    conn = connect(env["db_path"])
    apply_migrations(conn)
    return conn


def _unauthorized_body() -> dict[str, Any]:
    return {
        "error": {"code": "UNAUTHENTICATED", "message": "Authentication required", "details": {}}
    }


def _invalid_credentials_body() -> dict[str, Any]:
    return {
        "error": {
            "code": "INVALID_CREDENTIALS",
            "message": "Invalid username or password",
            "details": {},
        }
    }


# ---------------------------------------------------------------------------
# A. 纯函数（app.auth）
# ---------------------------------------------------------------------------


def test_password_length_constants() -> None:
    assert MIN_PASSWORD_LENGTH == 8
    assert MAX_PASSWORD_LENGTH == 128


def test_hash_password_format_and_verify() -> None:
    stored = hash_password("password123")
    match = HASH_RE.fullmatch(stored)
    assert match is not None
    salt_b64, hash_b64 = match.groups()
    assert "=" not in stored
    salt = base64.urlsafe_b64decode(salt_b64 + "=" * (-len(salt_b64) % 4))
    expected = base64.urlsafe_b64decode(hash_b64 + "=" * (-len(hash_b64) % 4))
    assert len(salt) == 16
    assert len(expected) == 32
    recomputed = hashlib.scrypt(b"password123", salt=salt, n=16384, r=8, p=1, dklen=32)
    assert recomputed == expected
    assert verify_password("password123", stored) is True
    assert verify_password("password124", stored) is False
    assert verify_password("", stored) is False
    assert verify_password("password123 ", stored) is False


def test_hash_password_uses_fresh_salt_each_time() -> None:
    first = hash_password("same password")
    second = hash_password("same password")
    assert first != second
    assert verify_password("same password", first) is True
    assert verify_password("same password", second) is True
    assert verify_password("other password", first) is False
    assert verify_password("other password", second) is False


def test_hash_password_unicode_roundtrip() -> None:
    stored = hash_password("密码-passphrase-🔐")
    assert verify_password("密码-passphrase-🔐", stored) is True
    assert verify_password("密码-passphrase-🔓", stored) is False


def test_verify_password_rejects_malformed_stored_without_raising() -> None:
    valid = hash_password("password123")
    scheme, n_text, r_text, p_text, salt, digest = valid.split("$")
    last = digest[-1]
    flipped = "A" if last != "A" else "B"
    bad_values: list[Any] = [
        "",
        "not-a-hash",
        "password123",
        "scrypt",
        "scrypt$16384$8$1$onlyfive",
        valid + "$extra",
        valid + "=",
        valid.replace("scrypt$", "bcrypt$", 1),
        valid.replace("scrypt$", "SCRYPT$", 1),
        f"scrypt$abc$8$1${salt}${digest}",
        f"scrypt$+16384$8$1${salt}${digest}",
        f"scrypt$ 16384$8$1${salt}${digest}",
        f"scrypt$0$8$1${salt}${digest}",
        f"scrypt$1000$8$1${salt}${digest}",
        f"scrypt$32768$8$1${salt}${digest}",
        f"scrypt$16384$0$1${salt}${digest}",
        f"scrypt$16384$9$1${salt}${digest}",
        f"scrypt$16384$8$0${salt}${digest}",
        f"scrypt$16384$8$5${salt}${digest}",
        f"scrypt$16384$8$1$!!!${digest}",
        f"scrypt$16384$8$1${salt}$!!!",
        f"scrypt$16384$8$1$AAAA${digest}",
        f"scrypt$16384$8$1${salt}$AAAA",
        f"scrypt$16384$8$1${salt}${digest[:-1]}",
        f"scrypt$16384$8$1${salt}${digest[:-1]}{flipped}",
        f"scrypt$16384$8$1${salt[:-1]}${digest}",
        f"scrypt$16384$8$1${salt}${digest}A",
        f"scrypt{n_text}${r_text}${p_text}${salt}${digest}",
        None,
        123,
        ["scrypt"],
    ]
    for stored in bad_values:
        assert verify_password("password123", stored) is False, stored
    # 正确哈希仍可通过，确认上面的坏值没有污染正常路径。
    assert verify_password("password123", valid) is True


def test_new_session_token_is_random_and_hashed_with_sha256() -> None:
    tokens = {new_session_token() for _ in range(20)}
    assert len(tokens) == 20
    for token in tokens:
        assert TOKEN_RE.fullmatch(token)
        digest = hash_session_token(token)
        assert HEX64_RE.fullmatch(digest)
        assert digest == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert token not in digest
    assert hash_session_token("") == hashlib.sha256(b"").hexdigest()
    with pytest.raises(TypeError):
        hash_session_token(None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Bearer abc123", "abc123"),
        ("bearer abc123", "abc123"),
        ("BEARER abc123", "abc123"),
        ("Bearer   abc123  ", "abc123"),
        ("  Bearer\tabc123\t", "abc123"),
        ("Bearer abc.def-ghi_jkl", "abc.def-ghi_jkl"),
        ("Basic abc123", None),
        ("Token abc123", None),
        ("Bearer", None),
        ("Bearer   ", None),
        ("", None),
        ("   ", None),
        ("Bearer a b", None),
        ("Bearer abc123 extra", None),
        ("abc123", None),
        ("BearerBearer abc123", None),
        ("Bearer: abc123", None),
        (None, None),
    ],
)
def test_extract_bearer_token(header: str | None, expected: str | None) -> None:
    assert extract_bearer_token(header) == expected


# ---------------------------------------------------------------------------
# B. 仓储直调（app.repositories.auth）
# ---------------------------------------------------------------------------


def test_register_user_first_admin_then_member(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        first = repo.register_user(
            conn, username="alice", password=GOOD_PASSWORD, display_name="Alice"
        )
        second = repo.register_user(conn, username="bob", password=GOOD_PASSWORD)
        assert set(first) == USER_OUT_KEYS
        assert USER_ID_RE.fullmatch(str(first["id"]))
        assert first["username"] == "alice"
        assert first["role"] == "admin"
        assert first["display_name"] == "Alice"
        assert UTC_ISO_RE.fullmatch(str(first["created_at"]))
        assert second["role"] == "member"
        assert second["display_name"] is None
        assert second["id"] != first["id"]
        assert "password_hash" not in first
        assert "updated_at" not in first
        rows = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
        assert len(rows) == 2
        for row in rows:
            stored = dict(row)
            assert HASH_RE.fullmatch(str(stored["password_hash"]))
            assert stored["password_hash"] != GOOD_PASSWORD
            assert GOOD_PASSWORD not in str(stored["password_hash"])
            assert stored["created_at"] == stored["updated_at"]
            assert UTC_ISO_RE.fullmatch(str(stored["created_at"]))
    finally:
        conn.close()


def test_register_user_duplicate_username_conflict(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        repo.register_user(conn, username="alice", password=GOOD_PASSWORD)
        with pytest.raises(ConflictError) as excinfo:
            repo.register_user(conn, username="alice", password="another password")
        exc = excinfo.value
        assert exc.status_code == 409
        assert exc.code == "USERNAME_TAKEN"
        assert exc.message == "Username already taken"
        assert exc.details == {}
        count = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        assert count == 1
        # 原用户的密码哈希未被覆盖。
        assert repo.authenticate_user(conn, "alice", GOOD_PASSWORD) is not None
        assert repo.authenticate_user(conn, "alice", "another password") is None
    finally:
        conn.close()


def test_authenticate_user_success_and_failures(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        created = repo.register_user(
            conn, username="alice", password=GOOD_PASSWORD, display_name="Alice"
        )
        ok = repo.authenticate_user(conn, "alice", GOOD_PASSWORD)
        assert ok == created
        assert ok is not None
        assert "password_hash" not in ok
        assert repo.authenticate_user(conn, "alice", "wrong password") is None
        assert repo.authenticate_user(conn, "nobody", GOOD_PASSWORD) is None
        assert repo.authenticate_user(conn, "Alice", GOOD_PASSWORD) is None
        assert repo.authenticate_user(conn, "", GOOD_PASSWORD) is None
        assert repo.authenticate_user(conn, "alice", "") is None
    finally:
        conn.close()


def test_create_session_stores_only_token_hash_and_resolves(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        user = repo.register_user(
            conn, username="alice", password=GOOD_PASSWORD, display_name="Alice"
        )
        before = datetime.now(UTC)
        session = repo.create_session(conn, str(user["id"]), 2)
        after = datetime.now(UTC)
        assert set(session) == SESSION_OUT_KEYS
        assert session["token_type"] == "bearer"
        token = str(session["token"])
        assert TOKEN_RE.fullmatch(token)
        assert UTC_ISO_RE.fullmatch(str(session["expires_at"]))
        assert session["user"] == user
        expires = datetime.fromisoformat(str(session["expires_at"]))
        assert expires.utcoffset() == timedelta(0)
        lower = before + timedelta(hours=2) - timedelta(seconds=1)
        upper = after + timedelta(hours=2) + timedelta(seconds=1)
        assert lower <= expires <= upper
        rows = conn.execute("SELECT * FROM sessions").fetchall()
        assert len(rows) == 1
        row = dict(rows[0])
        assert SESSION_ID_RE.fullmatch(str(row["id"]))
        assert row["user_id"] == user["id"]
        assert row["token_hash"] == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert row["revoked_at"] is None
        assert row["expires_at"] == session["expires_at"]
        assert UTC_ISO_RE.fullmatch(str(row["created_at"]))
        assert all(token not in str(value) for value in row.values())
        assert token not in str(row)
        assert repo.resolve_session(conn, token) == user
        assert repo.resolve_session(conn, token + "x") is None
        assert repo.resolve_session(conn, "") is None
        assert repo.resolve_session(conn, "forged-token") is None
        assert repo.resolve_session(conn, None) is None  # type: ignore[arg-type]
    finally:
        conn.close()


def test_resolve_session_rejects_expired_and_revoked(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        user = repo.register_user(conn, username="alice", password=GOOD_PASSWORD)
        session = repo.create_session(conn, str(user["id"]), 1)
        token = str(session["token"])
        assert repo.resolve_session(conn, token) == user
        # 过期：直接改库 expires_at 为过去。
        past = (datetime.now(UTC) - timedelta(seconds=5)).isoformat(timespec="milliseconds")
        conn.execute(
            "UPDATE sessions SET expires_at = ? WHERE token_hash = ?",
            (past, hash_session_token(token)),
        )
        assert repo.resolve_session(conn, token) is None
        # 撤销：未撤销 → True 并写 revoked_at；再次撤销 → False。
        assert repo.revoke_session(conn, token) is True
        row = conn.execute(
            "SELECT revoked_at FROM sessions WHERE token_hash = ?",
            (hash_session_token(token),),
        ).fetchone()
        assert UTC_ISO_RE.fullmatch(str(row["revoked_at"]))
        assert repo.revoke_session(conn, token) is False
        assert repo.resolve_session(conn, token) is None
        assert repo.revoke_session(conn, "unknown-token") is False
        assert repo.revoke_session(conn, "") is False
        assert repo.revoke_session(conn, None) is False  # type: ignore[arg-type]
    finally:
        conn.close()


def test_create_session_rejects_unknown_user_and_bad_ttl(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        with pytest.raises(NotFoundError) as excinfo:
            repo.create_session(conn, "usr_missing", 1)
        assert excinfo.value.status_code == 404
        assert excinfo.value.code == "USER_NOT_FOUND"
        for bad_ttl in (0, -1, True, 1.5, "720"):
            with pytest.raises(ValueError):
                repo.create_session(conn, "usr_missing", bad_ttl)  # type: ignore[arg-type]
        assert conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"] == 0
    finally:
        conn.close()


def test_get_user_returns_public_fields_only(env: dict[str, Path]) -> None:
    conn = _open_db(env)
    try:
        created = repo.register_user(conn, username="alice", password=GOOD_PASSWORD)
        loaded = repo.get_user(conn, str(created["id"]))
        assert loaded == created
        assert loaded is not None
        assert "password_hash" not in loaded
        assert repo.get_user(conn, "usr_missing") is None
        assert repo.get_user(conn, "' OR '1'='1") is None
    finally:
        conn.close()


def test_concurrent_register_same_username_only_one_succeeds(env: dict[str, Path]) -> None:
    setup = _open_db(env)
    setup.close()
    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, str]] = []
    lock = threading.Lock()

    def worker() -> None:
        worker_conn = connect(env["db_path"])
        try:
            barrier.wait(timeout=10)
            try:
                result = repo.register_user(worker_conn, username="racer", password=GOOD_PASSWORD)
            except ConflictError as exc:
                with lock:
                    outcomes.append(("conflict", exc.code))
            else:
                with lock:
                    outcomes.append(("ok", str(result["id"])))
        finally:
            worker_conn.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive()
    assert sorted(kind for kind, _ in outcomes) == ["conflict", "ok"]
    assert [value for kind, value in outcomes if kind == "conflict"] == ["USERNAME_TAKEN"]
    winner_id = next(value for kind, value in outcomes if kind == "ok")
    check = connect(env["db_path"])
    try:
        rows = check.execute("SELECT id, username, role FROM users").fetchall()
        assert len(rows) == 1
        assert rows[0]["username"] == "racer"
        assert rows[0]["role"] == "admin"
        assert rows[0]["id"] == winner_id
    finally:
        check.close()


def test_concurrent_register_different_usernames_yields_one_admin_one_member(
    env: dict[str, Path],
) -> None:
    setup = _open_db(env)
    setup.close()
    barrier = threading.Barrier(2)
    roles: dict[str, str] = {}
    lock = threading.Lock()

    def worker(username: str) -> None:
        worker_conn = connect(env["db_path"])
        try:
            barrier.wait(timeout=10)
            result = repo.register_user(worker_conn, username=username, password=GOOD_PASSWORD)
            with lock:
                roles[username] = str(result["role"])
        finally:
            worker_conn.close()

    threads = [threading.Thread(target=worker, args=(name,)) for name in ("alpha", "beta")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive()
    assert sorted(roles.values()) == ["admin", "member"]
    assert set(roles) == {"alpha", "beta"}


# ---------------------------------------------------------------------------
# C. API 层（/api/v1/auth/*）
# ---------------------------------------------------------------------------


def test_register_first_user_is_admin_and_second_is_member(
    client: TestClient, env: dict[str, Path]
) -> None:
    first = _register(client, username="alice", display_name="Alice")
    assert first.status_code == 201
    data = first.json()
    assert set(data) == USER_OUT_KEYS
    assert USER_ID_RE.fullmatch(data["id"])
    assert data["username"] == "alice"
    assert data["role"] == "admin"
    assert data["display_name"] == "Alice"
    assert UTC_ISO_RE.fullmatch(data["created_at"])
    assert "password" not in first.text
    assert "hash" not in first.text
    second = _register(client, username="bob")
    assert second.status_code == 201
    second_data = second.json()
    assert second_data["role"] == "member"
    assert second_data["display_name"] is None
    assert second_data["id"] != data["id"]
    # auth 流程不触碰 files_dir。
    assert not env["files_dir"].exists()


def test_register_duplicate_username_returns_409(client: TestClient) -> None:
    assert _register(client, username="alice").status_code == 201
    duplicate = _register(client, username="alice", password="another password")
    assert duplicate.status_code == 409
    payload = duplicate.json()
    assert set(payload) == {"error"}
    assert set(payload["error"]) == ERROR_KEYS
    assert payload["error"] == {
        "code": "USERNAME_TAKEN",
        "message": "Username already taken",
        "details": {},
    }
    assert GOOD_PASSWORD not in duplicate.text
    assert "another password" not in duplicate.text


def test_register_accepts_boundary_values(client: TestClient) -> None:
    assert _register(client, username="abc", password="12345678").status_code == 201
    assert _register(client, username="a" * 64, password="p" * 128).status_code == 201
    boundary = _register(
        client, username="user_1.2-3", password=GOOD_PASSWORD, display_name="名" * 100
    )
    assert boundary.status_code == 201
    assert boundary.json()["display_name"] == "名" * 100
    assert boundary.json()["role"] == "member"


@pytest.mark.parametrize(
    "body",
    [
        {"username": "ab", "password": GOOD_PASSWORD},
        {"username": "a" * 65, "password": GOOD_PASSWORD},
        {"username": "bad name", "password": GOOD_PASSWORD},
        {"username": "bad@name", "password": GOOD_PASSWORD},
        {"username": "bad/name", "password": GOOD_PASSWORD},
        {"username": "中文名", "password": GOOD_PASSWORD},
        {"username": "bad\nname", "password": GOOD_PASSWORD},
        {"username": "alice\n", "password": GOOD_PASSWORD},
        {"username": "alice", "password": "1234567"},
        {"username": "alice", "password": ""},
        {"username": "alice", "password": "a" * 129},
        {"username": "alice", "password": GOOD_PASSWORD, "display_name": "d" * 101},
        {"username": "alice", "password": GOOD_PASSWORD, "role": "admin"},
        {"username": "alice", "password": GOOD_PASSWORD, "id": "usr_x"},
        {"username": "alice", "password": GOOD_PASSWORD, "password_hash": "x"},
        {"username": "alice", "password": GOOD_PASSWORD, "token_hash": "x"},
        {"username": "alice"},
        {"password": GOOD_PASSWORD},
        {},
        {"username": 123, "password": GOOD_PASSWORD},
        {"username": "alice", "password": 12345678},
        {"username": "alice", "password": GOOD_PASSWORD, "display_name": 5},
        {"username": "alice", "password": ["not", "a", "string"]},
    ],
)
def test_register_invalid_body_returns_422(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post(f"{AUTH}/register", json=body)
    assert response.status_code == 422
    assert response.json() == {
        "error": {"code": "VALIDATION_ERROR", "message": "Validation error", "details": {}}
    }


def test_register_invalid_requests_do_not_create_users(
    client: TestClient, env: dict[str, Path]
) -> None:
    for body in (
        {"username": "ab", "password": GOOD_PASSWORD},
        {"username": "alice", "password": "short"},
        {"username": "alice", "password": GOOD_PASSWORD, "role": "admin"},
    ):
        assert client.post(f"{AUTH}/register", json=body).status_code == 422
    conn = _open_db(env)
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
    finally:
        conn.close()


def test_login_success_returns_token_once_and_only_hash_is_stored(
    client: TestClient, env: dict[str, Path]
) -> None:
    registered = _register(client, username="alice", display_name="Alice").json()
    response = _login(client)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == SESSION_OUT_KEYS
    assert data["token_type"] == "bearer"
    token = data["token"]
    assert TOKEN_RE.fullmatch(token)
    assert response.text.count(token) == 1
    assert set(data["user"]) == USER_OUT_KEYS
    assert data["user"]["id"] == registered["id"]
    assert data["user"]["username"] == "alice"
    assert data["user"]["role"] == "admin"
    assert data["user"]["display_name"] == "Alice"
    assert data["user"]["created_at"] == registered["created_at"]
    assert UTC_ISO_RE.fullmatch(data["expires_at"])
    expires = datetime.fromisoformat(data["expires_at"])
    remaining = expires - datetime.now(UTC)
    assert timedelta(hours=719, minutes=59) < remaining <= timedelta(hours=720, seconds=5)
    assert GOOD_PASSWORD not in response.text
    assert "password_hash" not in response.text
    assert "token_hash" not in response.text
    conn = _open_db(env)
    try:
        session_rows = conn.execute("SELECT * FROM sessions").fetchall()
        assert len(session_rows) == 1
        row = dict(session_rows[0])
        assert SESSION_ID_RE.fullmatch(str(row["id"]))
        assert row["user_id"] == registered["id"]
        assert row["token_hash"] == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert row["expires_at"] == data["expires_at"]
        assert row["revoked_at"] is None
        assert UTC_ISO_RE.fullmatch(str(row["created_at"]))
        assert all(token not in str(value) for value in row.values())
        assert token not in str(row)
        assert str(row["token_hash"]) not in response.text
        user_row = dict(
            conn.execute("SELECT * FROM users WHERE id = ?", (registered["id"],)).fetchone()
        )
        assert HASH_RE.fullmatch(str(user_row["password_hash"]))
        assert GOOD_PASSWORD not in str(user_row)
    finally:
        conn.close()


def test_login_uses_session_ttl_hours_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "ttl.db"))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("Q1_SESSION_TTL_HOURS", "3")
    from app.main import create_app

    with TestClient(create_app()) as ttl_client:
        assert _register(ttl_client).status_code == 201
        before = datetime.now(UTC)
        response = _login(ttl_client)
        after = datetime.now(UTC)
    assert response.status_code == 200
    expires = datetime.fromisoformat(response.json()["expires_at"])
    assert before + timedelta(hours=3) - timedelta(seconds=1) <= expires
    assert expires <= after + timedelta(hours=3) + timedelta(seconds=1)


def test_login_failures_are_uniform_401(client: TestClient, env: dict[str, Path]) -> None:
    assert _register(client, username="alice").status_code == 201
    wrong_password = _login(client, password="wrong password")
    unknown_user = _login(client, username="nobody")
    wrong_case = _login(client, username="Alice")
    for response in (wrong_password, unknown_user, wrong_case):
        assert response.status_code == 401
        assert set(response.json()) == {"error"}
        assert set(response.json()["error"]) == ERROR_KEYS
        assert response.json() == _invalid_credentials_body()
    assert wrong_password.json() == unknown_user.json()
    assert "wrong password" not in wrong_password.text
    assert "alice" not in wrong_password.text
    assert "nobody" not in unknown_user.text
    conn = _open_db(env)
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"] == 0
    finally:
        conn.close()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"username": "alice"},
        {"password": GOOD_PASSWORD},
        {"username": "", "password": GOOD_PASSWORD},
        {"username": "alice", "password": ""},
        {"username": "alice", "password": "p" * 129},
        {"username": "a" * 65, "password": GOOD_PASSWORD},
        {"username": "alice", "password": GOOD_PASSWORD, "extra": "x"},
        {"username": 1, "password": GOOD_PASSWORD},
    ],
)
def test_login_invalid_body_returns_422(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post(f"{AUTH}/login", json=body)
    assert response.status_code == 422
    assert response.json() == {
        "error": {"code": "VALIDATION_ERROR", "message": "Validation error", "details": {}}
    }


def test_me_returns_current_user(client: TestClient) -> None:
    registered = _register(client, username="alice", display_name="Alice").json()
    token = _login(client).json()["token"]
    response = client.get(f"{AUTH}/me", headers=_bearer(token))
    assert response.status_code == 200
    assert response.json() == registered
    assert set(response.json()) == USER_OUT_KEYS
    assert "password" not in response.text
    assert "token" not in response.text
    assert token not in response.text


def test_me_accepts_case_insensitive_bearer_and_whitespace(client: TestClient) -> None:
    assert _register(client).status_code == 201
    token = _login(client).json()["token"]
    headers = (
        f"bearer {token}",
        f"BEARER {token}",
        f"Bearer   {token}  ",
        f"  bEaReR\t{token}\t ",
        f"Bearer {token}",
    )
    for header in headers:
        response = client.get(f"{AUTH}/me", headers={"Authorization": header})
        assert response.status_code == 200, header
        assert response.json()["username"] == "alice"


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "   ",
        "Bearer",
        "Bearer   ",
        "Basic YWxpY2U6cGFzc3dvcmQ=",
        "Token abc",
        "Bearer forged-token",
        "Bearer a b",
        "Bearer forged-token extra",
        "Bearer not.a.real-token_123",
        "Bearer =",
    ],
)
def test_me_rejects_missing_malformed_or_unknown_bearer(
    client: TestClient, header: str | None
) -> None:
    assert _register(client).status_code == 201
    headers = {} if header is None else {"Authorization": header}
    response = client.get(f"{AUTH}/me", headers=headers)
    assert response.status_code == 401
    assert response.json() == _unauthorized_body()
    if header and "forged-token" in header:
        assert "forged-token" not in response.text
    assert "alice" not in response.text


def test_me_rejects_tampered_token(client: TestClient) -> None:
    assert _register(client).status_code == 201
    token = _login(client).json()["token"]
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    response = client.get(f"{AUTH}/me", headers=_bearer(tampered))
    assert response.status_code == 401
    assert response.json() == _unauthorized_body()
    assert tampered not in response.text


def test_logout_revokes_only_current_session(client: TestClient, env: dict[str, Path]) -> None:
    assert _register(client, username="alice").status_code == 201
    first = _login(client).json()["token"]
    second = _login(client).json()["token"]
    assert first != second
    response = client.post(f"{AUTH}/logout", headers=_bearer(first))
    assert response.status_code == 204
    assert response.content == b""
    revoked = client.get(f"{AUTH}/me", headers=_bearer(first))
    assert revoked.status_code == 401
    assert revoked.json() == _unauthorized_body()
    again = client.post(f"{AUTH}/logout", headers=_bearer(first))
    assert again.status_code == 401
    assert again.json() == _unauthorized_body()
    other = client.get(f"{AUTH}/me", headers=_bearer(second))
    assert other.status_code == 200
    assert other.json()["username"] == "alice"
    third = _login(client).json()["token"]
    assert client.get(f"{AUTH}/me", headers=_bearer(third)).status_code == 200
    conn = _open_db(env)
    try:
        rows = conn.execute("SELECT token_hash, revoked_at FROM sessions").fetchall()
        revoked_by_hash = {str(row["token_hash"]): row["revoked_at"] for row in rows}
        first_revoked = revoked_by_hash[hash_session_token(first)]
        assert first_revoked is not None
        assert UTC_ISO_RE.fullmatch(str(first_revoked))
        assert revoked_by_hash[hash_session_token(second)] is None
        assert revoked_by_hash[hash_session_token(third)] is None
    finally:
        conn.close()


def test_logout_requires_valid_bearer(client: TestClient) -> None:
    assert _register(client).status_code == 201
    token = _login(client).json()["token"]
    missing = client.post(f"{AUTH}/logout")
    assert missing.status_code == 401
    assert missing.json() == _unauthorized_body()
    bad = client.post(f"{AUTH}/logout", headers=_bearer("forged-token"))
    assert bad.status_code == 401
    assert bad.json() == _unauthorized_body()
    assert "forged-token" not in bad.text
    still_valid = client.get(f"{AUTH}/me", headers=_bearer(token))
    assert still_valid.status_code == 200


def test_expired_session_returns_401(client: TestClient, env: dict[str, Path]) -> None:
    assert _register(client).status_code == 201
    token = _login(client).json()["token"]
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="milliseconds")
    conn = _open_db(env)
    try:
        conn.execute(
            "UPDATE sessions SET expires_at = ? WHERE token_hash = ?",
            (past, hash_session_token(token)),
        )
    finally:
        conn.close()
    me = client.get(f"{AUTH}/me", headers=_bearer(token))
    assert me.status_code == 401
    assert me.json() == _unauthorized_body()
    assert token not in me.text
    logout = client.post(f"{AUTH}/logout", headers=_bearer(token))
    assert logout.status_code == 401
    assert logout.json() == _unauthorized_body()


def test_session_persists_across_app_restart(env: dict[str, Path]) -> None:
    from app.main import create_app

    with TestClient(create_app()) as first_client:
        assert _register(first_client, username="alice").status_code == 201
        token = _login(first_client).json()["token"]
    with TestClient(create_app()) as second_client:
        me = second_client.get(f"{AUTH}/me", headers=_bearer(token))
        assert me.status_code == 200
        assert me.json()["username"] == "alice"
        assert me.json()["role"] == "admin"


def test_openapi_lists_auth_routes_with_status_codes(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    register_post = paths["/api/v1/auth/register"]["post"]
    login_post = paths["/api/v1/auth/login"]["post"]
    logout_post = paths["/api/v1/auth/logout"]["post"]
    me_get = paths["/api/v1/auth/me"]["get"]
    assert "201" in register_post["responses"]
    assert "200" in login_post["responses"]
    assert "204" in logout_post["responses"]
    assert "200" in me_get["responses"]
    register_schema = schema["components"]["schemas"]["RegisterRequest"]
    assert register_schema["additionalProperties"] is False
    assert "password_hash" not in schema["components"]["schemas"]["UserOut"]["properties"]
    assert "token_hash" not in schema["components"]["schemas"]["SessionOut"]["properties"]


def test_get_current_user_direct_call(env: dict[str, Path]) -> None:
    from starlette.requests import Request

    from app.deps import get_current_user

    conn = _open_db(env)
    try:
        user = repo.register_user(conn, username="alice", password=GOOD_PASSWORD)
        session = repo.create_session(conn, str(user["id"]), 1)
        token = str(session["token"])
        request = Request(
            {"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())]}
        )
        assert get_current_user(request, conn) == user
        missing = Request({"type": "http", "headers": []})
        with pytest.raises(UnauthorizedError) as excinfo:
            get_current_user(missing, conn)
        assert excinfo.value.status_code == 401
        assert excinfo.value.code == "UNAUTHENTICATED"
        assert excinfo.value.message == "Authentication required"
        assert excinfo.value.details == {}
        bad_scheme = Request({"type": "http", "headers": [(b"authorization", b"Basic YWxpY2U=")]})
        with pytest.raises(UnauthorizedError):
            get_current_user(bad_scheme, conn)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# D. 安全与模型约束
# ---------------------------------------------------------------------------


def test_database_contains_no_plaintext_password_or_token(
    client: TestClient, env: dict[str, Path]
) -> None:
    assert _register(client, username="alice", display_name="Alice").status_code == 201
    response = _login(client)
    token = response.json()["token"]
    conn = _open_db(env)
    try:
        user_values = [
            str(value) for value in dict(conn.execute("SELECT * FROM users").fetchone()).values()
        ]
        session_values = [
            str(value) for value in dict(conn.execute("SELECT * FROM sessions").fetchone()).values()
        ]
    finally:
        conn.close()
    assert all(GOOD_PASSWORD not in value for value in user_values)
    assert all(token not in value for value in user_values)
    assert all(token not in value for value in session_values)
    assert any(HASH_RE.fullmatch(value) for value in user_values)
    assert any(
        value == hashlib.sha256(token.encode("utf-8")).hexdigest() for value in session_values
    )
    assert GOOD_PASSWORD not in response.text
    assert response.text.count(token) == 1


def test_models_forbid_extra_fields_and_hide_secret_fields() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate(
            {"username": "alice", "password": GOOD_PASSWORD, "role": "admin"}
        )
    with pytest.raises(ValidationError):
        LoginRequest.model_validate({"username": "alice", "password": GOOD_PASSWORD, "extra": 1})
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate({"username": "alice", "password": "short"})
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate({"username": "bad name", "password": GOOD_PASSWORD})
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate({"username": "alice", "password": "pass\ud800word"})
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate(
            {"username": "alice", "password": GOOD_PASSWORD, "display_name": "d\ud800"}
        )
    request = RegisterRequest.model_validate({"username": "alice", "password": GOOD_PASSWORD})
    assert request.username == "alice"
    assert request.password == GOOD_PASSWORD
    assert request.display_name is None
    user = UserOut.model_validate(
        {
            "id": "usr_x",
            "username": "alice",
            "role": "admin",
            "display_name": None,
            "created_at": "2026-12-27T01:23:45.678+00:00",
        }
    )
    assert user.role is UserRole.ADMIN
    dumped = user.model_dump(mode="json")
    assert dumped == {
        "id": "usr_x",
        "username": "alice",
        "role": "admin",
        "display_name": None,
        "created_at": "2026-12-27T01:23:45.678+00:00",
    }
    with pytest.raises(ValidationError):
        UserOut.model_validate({**dumped, "password_hash": "x"})
    with pytest.raises(ValidationError):
        UserOut.model_validate({**dumped, "role": "owner"})
    session = SessionOut.model_validate(
        {"token": "t", "expires_at": "2026-12-27T01:23:45.678+00:00", "user": dumped}
    )
    assert session.token_type == "bearer"
    with pytest.raises(ValidationError):
        SessionOut.model_validate(
            {
                "token": "t",
                "token_type": "mac",
                "expires_at": "2026-12-27T01:23:45.678+00:00",
                "user": dumped,
            }
        )
    with pytest.raises(ValidationError):
        SessionOut.model_validate(
            {
                "token": "t",
                "expires_at": "2026-12-27T01:23:45.678+00:00",
                "user": dumped,
                "token_hash": "x",
            }
        )
