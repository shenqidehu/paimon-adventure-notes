"""TASK-S1-W3-01-D：第三周 S1 验收演练（示例数据入库→审核→发布→备份→恢复）。

全部在 ``tmp_path`` 内执行，不触碰仓库 ``server/data`` 或 ``corpus``；真实本地库的只读
备份/恢复演练由 Lead 用 ``tools/backup_restore.py`` 在 ``.cache/`` 副本上完成并写入
``docs/plans/S1-ACCEPTANCE-REPORT.md``。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.backup import BackupError, create_backup, drill_backup, restore_backup, verify_backup
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_IMPORT_DIR = REPO_ROOT / "shared" / "import-templates" / "sample-import"
IMPORT_SCRIPT = REPO_ROOT / "tools" / "import_template" / "import_entities.py"
ENV_NAMES: tuple[str, ...] = (
    "Q1_INSTANCE_ROLE",
    "Q1_UPSTREAM_PUBLISH",
    "Q1_DB_PATH",
    "Q1_FILES_DIR",
    "Q1_MAX_UPLOAD_BYTES",
    "Q1_SESSION_TTL_HOURS",
)
PASSWORD = "Week3-Passw0rd!"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_hashes(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)).replace("\\", "/"): _sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _set_env(monkeypatch: pytest.MonkeyPatch, db_path: Path, files_dir: Path) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))


def _auth(client: TestClient, username: str) -> tuple[dict[str, Any], dict[str, str]]:
    reg = client.post("/api/v1/auth/register", json={"username": username, "password": PASSWORD})
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return reg.json(), {"Authorization": f"Bearer {login.json()['token']}"}


@pytest.fixture
def imported_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """用通用导入器把自建示例包导入临时库与临时资产目录（不读用户数据）。"""
    db_path = tmp_path / "imported.db"
    files_dir = tmp_path / "imported-files"
    result = subprocess.run(
        [
            sys.executable,
            str(IMPORT_SCRIPT),
            "--package",
            str(SAMPLE_IMPORT_DIR),
            "--db",
            str(db_path),
            "--files-dir",
            str(files_dir),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    stats = json.loads(result.stdout)
    assert stats["ok"] is True
    assert stats["imported"]["questions"] == 3 and stats["imported"]["assets"] == 1
    _set_env(monkeypatch, db_path, files_dir)
    yield {"db": db_path, "files": files_dir, "stats": stats}


def _publish_one_question(db_path: Path, files_dir: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """示例数据经 API 走一遍：member 提交 → admin 审核 approved（发布）。"""
    _set_env(monkeypatch, db_path, files_dir)
    with TestClient(create_app()) as client:
        _admin, admin_headers = _auth(client, "w3_admin")
        _member, member_headers = _auth(client, "w3_member")
        drafts = client.get("/api/v1/questions", params={"status": "draft", "limit": 200}).json()
        assert len(drafts["items"]) == 3
        qid = drafts["items"][0]["id"]
        sub = client.post(f"/api/v1/reviews/question/{qid}/submit", headers=member_headers)
        assert sub.status_code == 200, sub.text
        dec = client.post(
            f"/api/v1/reviews/question/{qid}/decide",
            json={"decision": "approved", "comment": "S1 验收演练"},
            headers=admin_headers,
        )
        assert dec.status_code == 200 and dec.json()["status"] == "approved"
        approved = client.get("/api/v1/questions", params={"status": "approved"}).json()
        assert [row["id"] for row in approved["items"]] == [qid]
        logs = client.get(
            "/api/v1/reviews/audit-logs", params={"target_type": "question", "target_id": qid}
        ).json()["items"]
        assert sorted((row["action"], row["decision"]) for row in logs) == [
            ("approve", "approved"),
            ("submit_review", "pending"),
        ]
    return qid


def _db_counts(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(db_path)
    try:
        tables = [
            "sources",
            "knowledge_nodes",
            "knowledge_edges",
            "questions",
            "audit_logs",
            "assets",
            "figures",
            "jobs",
        ]
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables
        }
    finally:
        conn.close()


def test_week3_example_publish_backup_restore_roundtrip(
    imported_env: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """入库→审核→发布→备份→校验→恢复→恢复库可读：全链路通过且数据一致。"""
    db_path: Path = imported_env["db"]
    files_dir: Path = imported_env["files"]
    qid = _publish_one_question(db_path, files_dir, monkeypatch)
    counts_before = _db_counts(db_path)
    assert counts_before == {
        "sources": 3,
        "knowledge_nodes": 4,
        "knowledge_edges": 3,
        "questions": 3,
        "audit_logs": 2,
        "assets": 1,
        "figures": 1,
        "jobs": 0,
    }
    with TestClient(create_app()) as client:
        figure = client.get("/api/v1/figures/sample_fig_ticker_tape")
        if figure.status_code == 404:
            conn = sqlite3.connect(db_path)
            try:
                figure_id = conn.execute("SELECT id FROM figures").fetchone()[0]
            finally:
                conn.close()
            figure = client.get(f"/api/v1/figures/{figure_id}")
        assert figure.status_code == 200, figure.text
        figure_body = figure.json()
        png = client.get(figure_body["content_url"])
        assert png.status_code == 200 and png.content[:8] == b"\x89PNG\r\n\x1a\n"
        asset = client.get(f"/api/v1/assets/{figure_body['asset_id']}").json()
        assert asset["sha256"] == hashlib.sha256(png.content).hexdigest()

    backup_zip = tmp_path / "backup" / "q1-backup.zip"
    manifest = create_backup(db_path, files_dir, backup_zip)
    assert manifest["format"] == "q1-backup-v1"
    assert manifest["counts"]["questions"] == 3 and manifest["counts"]["assets"] == 1
    assert len(manifest["files"]) == 1
    with zipfile.ZipFile(backup_zip) as zf:
        names = zf.namelist()
    assert "manifest.json" in names and "q1.db" in names
    for name in names:
        assert not name.startswith("/") and ".." not in name.split("/") and ":" not in name
    manifest_text = json.dumps(manifest, ensure_ascii=False)
    assert str(tmp_path) not in manifest_text and str(REPO_ROOT) not in manifest_text

    verified = verify_backup(backup_zip)
    assert verified == manifest

    restored_db = tmp_path / "restored" / "q1.db"
    restored_files = tmp_path / "restored" / "files"
    restored = restore_backup(backup_zip, restored_db, restored_files)
    assert restored["restored"] is True
    assert _db_counts(restored_db) == counts_before
    conn = sqlite3.connect(restored_db)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        row = conn.execute(
            "SELECT status, content_hash FROM questions WHERE id = ?", (qid,)
        ).fetchone()
        assert row is not None and row[0] == "approved" and len(row[1]) == 64
    finally:
        conn.close()

    # 恢复后的库/资产目录可被应用正常读取：已发布题目、资产与题目图像
    _set_env(monkeypatch, restored_db, restored_files)
    with TestClient(create_app()) as client:
        approved = client.get("/api/v1/questions", params={"status": "approved"}).json()
        assert [row["id"] for row in approved["items"]] == [qid]
        figure = client.get(f"/api/v1/figures/{figure_body['id']}")
        assert figure.status_code == 200
        png2 = client.get(figure.json()["content_url"])
        assert png2.status_code == 200 and png2.content == png.content
        assert len(client.get("/api/v1/sources", params={"limit": 200}).json()["items"]) == 3
        assert (
            len(client.get("/api/v1/knowledge-nodes", params={"limit": 200}).json()["items"]) == 4
        )


def _rewrite_zip(source: Path, target: Path, *, mutate_blob: bool = True) -> None:
    """复制备份包并篡改 blob 的一个字节（不改 manifest）。"""
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if mutate_blob and info.filename.startswith("files/sha256/"):
                data = bytes([data[0] ^ 0xFF]) + data[1:]
            zout.writestr(info.filename, data)


def test_week3_tampered_backup_is_rejected_and_target_rolls_back(
    imported_env: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """篡改备份被校验拒绝；force 恢复坏包失败后原目标保持原样。"""
    db_path: Path = imported_env["db"]
    files_dir: Path = imported_env["files"]
    _publish_one_question(db_path, files_dir, monkeypatch)
    backup_zip = tmp_path / "good.zip"
    create_backup(db_path, files_dir, backup_zip)

    bad_zip = tmp_path / "bad.zip"
    _rewrite_zip(backup_zip, bad_zip)
    with pytest.raises(BackupError) as excinfo:
        verify_backup(bad_zip)
    assert excinfo.value.code in {"CHECKSUM_MISMATCH", "INVALID_BACKUP", "DB_CORRUPT"}

    target_db = tmp_path / "target" / "q1.db"
    target_files = tmp_path / "target" / "files"
    restore_backup(backup_zip, target_db, target_files)
    before_db = _sha256_file(target_db)
    before_files = _tree_hashes(target_files)
    with pytest.raises(BackupError) as excinfo2:
        restore_backup(bad_zip, target_db, target_files, force=True)
    assert excinfo2.value.code in {"CHECKSUM_MISMATCH", "INVALID_BACKUP", "DB_CORRUPT"}
    assert _sha256_file(target_db) == before_db
    assert _tree_hashes(target_files) == before_files
    assert _db_counts(target_db)["questions"] == 3

    # 已有目标且 force=False → TARGET_EXISTS，且目标不被改动
    with pytest.raises(BackupError) as excinfo3:
        restore_backup(backup_zip, target_db, target_files, force=False)
    assert excinfo3.value.code == "TARGET_EXISTS"
    assert _sha256_file(target_db) == before_db and _tree_hashes(target_files) == before_files


def test_week3_drill_is_readonly_on_source(
    imported_env: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """drill_backup：备份→校验→恢复到新目录，源库/源资产不被修改。"""
    db_path: Path = imported_env["db"]
    files_dir: Path = imported_env["files"]
    _publish_one_question(db_path, files_dir, monkeypatch)
    before_db = _sha256_file(db_path)
    before_files = _tree_hashes(files_dir)

    report = drill_backup(db_path, files_dir, tmp_path / "drill")
    assert report["ok"] is True
    assert report["restored_counts"]["questions"] == 3
    assert report["restored_counts"]["assets"] == 1
    assert report["manifest"]["counts"]["questions"] == 3
    assert _sha256_file(db_path) == before_db
    assert _tree_hashes(files_dir) == before_files
    assert Path(report["backup_zip"]).exists()
