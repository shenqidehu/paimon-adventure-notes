"""TASK-S3-01-A 第 4 项：备份/恢复 HTTP 测试（全部 tmp_path，绝不触碰 server/data）。

覆盖：仅 admin（未认证 401 / member 403）、创建返回安全元数据且不泄露绝对路径/密钥、
列表/游标分页、校验（有效与篡改）、恢复确认短语、恢复到受控目录的独立子目录且
不覆盖运行库、目标已存在 409、非法备份 ID 与目标名拒绝、日志脱敏、迁移 0008 上下行。
"""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect
from app.db.migrations import load_migrations, rollback_last
from app.s3_ops.backups import TARGET_NAME_PATTERN

AUTH = "/api/v1/auth"
BACKUPS = "/api/v1/backups"
PASSWORD = "correct horse battery"
BACKUP_ID_RE = re.compile(r"^q1-backup-\d{8}T\d{12}Z(?:-\d{1,4})?$")
ERROR_KEYS = {"code", "message", "details"}
MISSING_BACKUP_ID = "q1-backup-20990101T000000000000Z"


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """把服务端数据库、资产目录与备份/恢复目录全部隔离到 tmp_path。"""
    data_dir = tmp_path / "data"
    db_path = data_dir / "q1.db"
    files_dir = data_dir / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    return {
        "tmp": tmp_path,
        "data_dir": data_dir,
        "db_path": db_path,
        "files_dir": files_dir,
        "backups_dir": data_dir / "backups",
        "restore_dir": data_dir / "restore",
    }


@pytest.fixture()
def client(env: dict[str, Path]) -> Iterator[TestClient]:
    """用 tmp_path 环境变量新建应用实例的 TestClient（不使用默认 client 夹具）。"""
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def tokens(client: TestClient) -> dict[str, dict[str, str]]:
    """注册首个 admin 与第二个 member 并登录，返回两者请求头。"""
    tokens: dict[str, dict[str, str]] = {}
    for role, username in (("admin", "ops_admin"), ("member", "ops_member")):
        registered = client.post(
            f"{AUTH}/register", json={"username": username, "password": PASSWORD}
        )
        assert registered.status_code == 201
        assert registered.json()["role"] == role
        logged_in = client.post(f"{AUTH}/login", json={"username": username, "password": PASSWORD})
        assert logged_in.status_code == 200
        tokens[role] = {"Authorization": f"Bearer {logged_in.json()['token']}"}
    return tokens


def _assert_error(response: Any, status_code: int, code: str) -> dict[str, Any]:
    assert response.status_code == status_code, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == ERROR_KEYS
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    assert isinstance(body["error"]["details"], dict)
    return body["error"]


def _create_backup(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post(BACKUPS, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _tamper_q1_db(backup_path: Path) -> None:
    """重写备份 ZIP，仅翻转包内 q1.db 的最后一个字节（大小不变 → CHECKSUM_MISMATCH）。"""
    with zipfile.ZipFile(backup_path, "r") as zf:
        entries = {name: zf.read(name) for name in zf.namelist()}
    db_bytes = entries["q1.db"]
    entries["q1.db"] = db_bytes[:-1] + bytes([db_bytes[-1] ^ 0xFF])
    with zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


# ---------------------------------------------------------------------------
# 权限与隔离
# ---------------------------------------------------------------------------


def test_backups_require_admin_and_touch_nothing(
    env: dict[str, Path], client: TestClient, tokens: dict[str, dict[str, str]]
) -> None:
    valid_verify = {"id": MISSING_BACKUP_ID}
    valid_restore = {"id": MISSING_BACKUP_ID, "confirm": "RESTORE"}
    calls: list[tuple[str, str, dict[str, Any] | None]] = [
        ("post", BACKUPS, None),
        ("get", BACKUPS, None),
        ("post", f"{BACKUPS}/verify", valid_verify),
        ("post", f"{BACKUPS}/restore", valid_restore),
    ]
    for method, path, payload in calls:
        kwargs: dict[str, Any] = {} if payload is None else {"json": payload}
        response = getattr(client, method)(path, **kwargs)
        _assert_error(response, 401, "UNAUTHENTICATED")
        response = getattr(client, method)(path, headers=tokens["member"], **kwargs)
        _assert_error(response, 403, "FORBIDDEN")
        assert response.json()["error"]["details"] == {}
    assert not env["backups_dir"].exists()
    assert not env["restore_dir"].exists()


# ---------------------------------------------------------------------------
# 创建 / 列表 / 校验
# ---------------------------------------------------------------------------


def test_create_list_verify_and_log_redaction(
    env: dict[str, Path],
    client: TestClient,
    tokens: dict[str, dict[str, str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.s3_ops.backups")
    created = _create_backup(client, tokens["admin"])
    backup_id = created["id"]
    assert BACKUP_ID_RE.fullmatch(backup_id)
    assert created["filename"] == f"{backup_id}.zip"
    assert isinstance(created["size_bytes"], int) and created["size_bytes"] > 0
    assert re.fullmatch(r"[0-9a-f]{64}", created["sha256"])
    assert created["verified"] is True
    assert created["created_at"].endswith("+00:00")
    manifest = created["manifest"]
    assert manifest["format"] == "q1-backup-v1"
    assert 8 in manifest["db"]["schema_migrations"]
    assert manifest["files_count"] == 0
    assert manifest["files_size_bytes"] == 0
    # 备份时库中只有两个已注册用户；S3 起新表纳入 counts（0006–0010）。
    assert manifest["counts"]["users"] == 2
    assert manifest["counts"]["print_jobs"] == 0
    assert manifest["counts"]["notes"] == 0 and manifest["counts"]["note_versions"] == 0
    assert manifest["counts"]["new_question_types"] == 0
    assert manifest["counts"]["ai_usage_logs"] == 0
    # 默认单行实例策略/覆盖：迁移各插入一行。
    assert manifest["counts"]["memory_settings"] == 1
    assert manifest["counts"]["ai_baseline_overrides"] == 1

    # 响应不含本机路径、密码哈希或整库内容
    assert str(env["tmp"]) not in str(created)
    lowered = str(created).lower()
    assert "scrypt" not in lowered
    assert "password_hash" not in lowered
    assert "sqlite" not in lowered

    backup_path = env["backups_dir"] / created["filename"]
    assert backup_path.is_file()
    assert backup_path.parent == env["backups_dir"]
    assert hashlib.sha256(backup_path.read_bytes()).hexdigest() == created["sha256"]
    with zipfile.ZipFile(backup_path, "r") as zf:
        assert set(zf.namelist()) == {"manifest.json", "q1.db"}
    # 日志脱敏：只记录 ID/大小/文件数，不含 tmp 绝对路径
    messages = [record.getMessage() for record in caplog.records]
    assert any("backup.created" in message for message in messages)
    assert all(str(env["tmp"]) not in message for message in messages)

    listed = client.get(BACKUPS, headers=tokens["admin"])
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert [item["id"] for item in body["items"]] == [backup_id]
    item = body["items"][0]
    assert set(item) == {"id", "filename", "size_bytes", "created_at"}
    assert item["filename"] == created["filename"]
    assert item["size_bytes"] == created["size_bytes"]
    assert item["created_at"].endswith("+00:00")
    assert str(env["tmp"]) not in listed.text

    verified = client.post(f"{BACKUPS}/verify", headers=tokens["admin"], json={"id": backup_id})
    assert verified.status_code == 200, verified.text
    verified_body = verified.json()
    assert verified_body["id"] == backup_id
    assert verified_body["valid"] is True
    assert verified_body["error_code"] is None
    assert verified_body["message"] is None
    assert verified_body["manifest"] == manifest
    assert str(env["tmp"]) not in verified.text


def test_list_empty_missing_ids_validation_and_pagination(
    env: dict[str, Path], client: TestClient, tokens: dict[str, dict[str, str]]
) -> None:
    admin = tokens["admin"]
    empty = client.get(BACKUPS, headers=admin)
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "next_cursor": None, "total": 0}

    for bad_id in ("../evil", "q1-backup-../../x", "", "other.zip", "q1-backup-2026"):
        response = client.post(f"{BACKUPS}/verify", headers=admin, json={"id": bad_id})
        _assert_error(response, 422, "VALIDATION_ERROR")
        restore = client.post(
            f"{BACKUPS}/restore",
            headers=admin,
            json={"id": bad_id, "confirm": "RESTORE"},
        )
        _assert_error(restore, 422, "VALIDATION_ERROR")
    assert not env["backups_dir"].exists() and not env["restore_dir"].exists()

    _assert_error(
        client.post(f"{BACKUPS}/verify", headers=admin, json={"id": MISSING_BACKUP_ID}),
        404,
        "BACKUP_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{BACKUPS}/restore",
            headers=admin,
            json={"id": MISSING_BACKUP_ID, "confirm": "RESTORE"},
        ),
        404,
        "BACKUP_NOT_FOUND",
    )
    _assert_error(client.get(f"{BACKUPS}?limit=0", headers=admin), 422, "VALIDATION_ERROR")
    _assert_error(client.get(f"{BACKUPS}?limit=201", headers=admin), 422, "VALIDATION_ERROR")

    ids = [_create_backup(client, admin)["id"] for _ in range(3)]
    assert len(set(ids)) == 3
    page1 = client.get(f"{BACKUPS}?limit=2", headers=admin)
    assert page1.status_code == 200, page1.text
    first = page1.json()
    assert [item["id"] for item in first["items"]] == sorted(ids)[:2]
    assert first["next_cursor"] == sorted(ids)[1]
    page2 = client.get(f"{BACKUPS}?limit=2&cursor={first['next_cursor']}", headers=admin)
    assert page2.status_code == 200, page2.text
    second = page2.json()
    assert [item["id"] for item in second["items"]] == sorted(ids)[2:]
    assert second["next_cursor"] is None
    all_items = first["items"] + second["items"]
    assert [item["id"] for item in all_items] == sorted(ids)
    assert all(str(env["tmp"]) not in str(item) for item in all_items)


def test_verify_detects_tampering_and_restore_rejects_bad_pack(
    env: dict[str, Path], client: TestClient, tokens: dict[str, dict[str, str]]
) -> None:
    admin = tokens["admin"]
    created = _create_backup(client, admin)
    backup_path = env["backups_dir"] / created["filename"]
    _tamper_q1_db(backup_path)

    verified = client.post(f"{BACKUPS}/verify", headers=admin, json={"id": created["id"]})
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["valid"] is False
    assert body["error_code"] == "CHECKSUM_MISMATCH"
    assert isinstance(body["message"], str) and body["message"]
    assert body["manifest"] is None
    assert str(env["tmp"]) not in verified.text

    restore = client.post(
        f"{BACKUPS}/restore",
        headers=admin,
        json={"id": created["id"], "confirm": "RESTORE", "target_name": "bad-pack"},
    )
    error = _assert_error(restore, 422, "BACKUP_INVALID")
    assert error["details"] == {"reason": "CHECKSUM_MISMATCH"}
    assert str(env["tmp"]) not in restore.text
    assert not (env["restore_dir"] / "bad-pack").exists()
    assert not env["restore_dir"].exists()

    # 运行库未被损坏的包影响
    me = client.get(f"{AUTH}/me", headers=admin)
    assert me.status_code == 200
    conn = sqlite3.connect(env["db_path"])
    try:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 恢复：确认短语、受控目录、隔离与不覆盖
# ---------------------------------------------------------------------------


def test_restore_confirmation_scope_and_isolation(
    env: dict[str, Path],
    client: TestClient,
    tokens: dict[str, dict[str, str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    admin = tokens["admin"]
    member = tokens["member"]
    created = _create_backup(client, admin)
    backup_id = created["id"]
    manifest = created["manifest"]

    # 备份之后新增一个用户：运行库 users=3，备份快照 users=2
    late = client.post(f"{AUTH}/register", json={"username": "late_member", "password": PASSWORD})
    assert late.status_code == 201
    conn = sqlite3.connect(env["db_path"])
    try:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 3
    finally:
        conn.close()

    # 缺少/错误确认短语、非法目标名、member 越权
    _assert_error(
        client.post(f"{BACKUPS}/restore", headers=admin, json={"id": backup_id}),
        422,
        "VALIDATION_ERROR",
    )
    for wrong in ("", "restore", "RESTORE ", "YES", "确认恢复"):
        body = {"id": backup_id, "confirm": wrong}
        response = client.post(f"{BACKUPS}/restore", headers=admin, json=body)
        _assert_error(response, 422, "CONFIRMATION_REQUIRED")
    for bad_target in ("../evil", "a/b", "a\\b", ".hidden", "-dash", "evil..x", "x" * 65):
        response = client.post(
            f"{BACKUPS}/restore",
            headers=admin,
            json={"id": backup_id, "confirm": "RESTORE", "target_name": bad_target},
        )
        _assert_error(response, 422, "VALIDATION_ERROR")
    response = client.post(
        f"{BACKUPS}/restore",
        headers=member,
        json={"id": backup_id, "confirm": "RESTORE", "target_name": "member-try"},
    )
    _assert_error(response, 403, "FORBIDDEN")
    assert not env["restore_dir"].exists()

    # 正确恢复：仅写入受控恢复目录下独立目标目录
    caplog.set_level(logging.INFO, logger="app.s3_ops.backups")
    restored = client.post(
        f"{BACKUPS}/restore",
        headers=admin,
        json={"id": backup_id, "confirm": "RESTORE", "target_name": "drill-one"},
    )
    assert restored.status_code == 200, restored.text
    result = restored.json()
    assert result["backup_id"] == backup_id
    assert result["restored"] is True
    assert result["target_name"] == "drill-one"
    assert result["verified"] is True
    assert result["db_sha256"] == manifest["db"]["sha256"]
    assert result["files_count"] == 0
    assert result["counts"]["users"] == 2
    assert str(env["tmp"]) not in restored.text

    target_db = env["restore_dir"] / "drill-one" / "q1.db"
    assert target_db.is_file()
    assert target_db.resolve().parent == (env["restore_dir"] / "drill-one").resolve()
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == manifest["db"]["sha256"]
    restored_conn = sqlite3.connect(target_db)
    try:
        assert restored_conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert restored_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
        assert (
            restored_conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='print_jobs'"
            ).fetchone()[0]
            == 1
        )
    finally:
        restored_conn.close()

    # 运行库仍是 3 个用户，未被备份覆盖；管理员会话仍有效
    conn = sqlite3.connect(env["db_path"])
    try:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 3
    finally:
        conn.close()
    assert client.get(f"{AUTH}/me", headers=admin).status_code == 200
    assert (
        client.post(
            f"{AUTH}/login", json={"username": "late_member", "password": PASSWORD}
        ).status_code
        == 200
    )

    # 同目标名再次恢复 → 409，不覆盖既有恢复结果
    before_hash = hashlib.sha256(target_db.read_bytes()).hexdigest()
    conflict = client.post(
        f"{BACKUPS}/restore",
        headers=admin,
        json={"id": backup_id, "confirm": "RESTORE", "target_name": "drill-one"},
    )
    _assert_error(conflict, 409, "RESTORE_TARGET_EXISTS")
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == before_hash
    shared = sqlite3.connect(env["db_path"])
    try:
        assert shared.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 3
    finally:
        shared.close()

    # 未给 target_name：服务端生成合法单段名
    default_restore = client.post(
        f"{BACKUPS}/restore",
        headers=admin,
        json={"id": backup_id, "confirm": "RESTORE"},
    )
    assert default_restore.status_code == 200, default_restore.text
    default_name = default_restore.json()["target_name"]
    assert re.fullmatch(TARGET_NAME_PATTERN, default_name)
    assert default_name.startswith("restore-")
    assert (env["restore_dir"] / default_name / "q1.db").is_file()
    assert str(env["tmp"]) not in default_restore.text
    assert sorted(p.name for p in env["restore_dir"].iterdir()) == sorted(
        ["drill-one", default_name]
    )

    # 目标目录已有任意内容 → 409，不覆盖也不写入任何新文件
    occupied = env["restore_dir"] / "occupied-target"
    occupied.mkdir(parents=True)
    (occupied / "keep.txt").write_text("keep", encoding="utf-8")
    occupied_response = client.post(
        f"{BACKUPS}/restore",
        headers=admin,
        json={"id": backup_id, "confirm": "RESTORE", "target_name": "occupied-target"},
    )
    _assert_error(occupied_response, 409, "RESTORE_TARGET_EXISTS")
    assert (occupied / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert not (occupied / "q1.db").exists() and not (occupied / "files").exists()

    # 恢复日志同样不含绝对路径
    messages = [record.getMessage() for record in caplog.records]
    assert any("backup.restored" in message for message in messages)
    assert all(str(env["tmp"]) not in message for message in messages)


# ---------------------------------------------------------------------------
# 迁移 0008 up/down（隔离到 0001-0004 + 0008，不依赖并行模块的迁移）
# ---------------------------------------------------------------------------


def test_migration_0008_up_down(tmp_path: Path) -> None:
    registry = load_migrations()
    subset = [m for m in registry if m.version in (1, 2, 3, 4, 8)]
    assert [m.version for m in subset] == [1, 2, 3, 4, 8]
    migration_8 = next(m for m in subset if m.version == 8)
    assert migration_8.name == "0008_s3_ops"
    db_path = tmp_path / "migration-test.db"
    conn = connect(db_path)
    try:
        assert apply_migrations(conn, migrations=subset) == [1, 2, 3, 4, 8]
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='print_jobs'"
            ).fetchone()[0]
            == 1
        )
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        index_names = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='print_jobs'"
            )
        }
        assert "uq_print_jobs_creator_key" in index_names
        assert "idx_print_jobs_status" in index_names
        assert rollback_last(conn, migrations=subset) == 8
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='print_jobs'"
            ).fetchone()[0]
            == 0
        )
        assert apply_migrations(conn, migrations=subset) == [8]
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='print_jobs'"
            ).fetchone()[0]
            == 1
        )
    finally:
        conn.close()
