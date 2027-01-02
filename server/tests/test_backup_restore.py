"""TASK-S1-W3-01-A：备份/恢复工具与演练测试（全部 tmp_path，自建最小数据）。

覆盖：备份→verify→restore 一致（含 WAL 未 checkpoint）、files_dir 不存在/为空、
篡改 db/blob/manifest/counts、路径穿越/重复条目/非 zip、TARGET_EXISTS、force 恢复、
恢复中途失败回滚、drill_backup 只读源、CLI 各子命令与退出码。
不读取 ``server/data``、``corpus/`` 或任何真实用户数据。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import stat
import subprocess
import sys
import warnings
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import app as app_pkg
from app import backup as backup_mod
from app.backup import (
    BACKUP_FORMAT,
    FILES_DIR_LAYOUT,
    BackupError,
    create_backup,
    drill_backup,
    restore_backup,
    verify_backup,
)
from app.db import apply_migrations, connect, load_migrations
from app.storage import ContentAddressedStore

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI = REPO_ROOT / "tools" / "backup_restore.py"
NOW = "2026-12-29T00:00:00+00:00"


def _all_migration_versions() -> list[int]:
    """当前完整迁移注册表的版本号（S3 起迁移不再止于 0004；备份/演练基于全量库）。"""
    return [migration.version for migration in load_migrations()]


# ---------------------------------------------------------------------------
# 自建数据与辅助函数
# ---------------------------------------------------------------------------


def _make_source(root: Path, *, keep_open: bool = False) -> dict[str, Any]:
    """在 ``root/source`` 下自建最小数据库与两个 blob（不读任何真实素材）。"""
    base = root / "source"
    db_path = base / "q1.db"
    files_dir = base / "files"
    conn = connect(db_path)
    try:
        assert apply_migrations(conn) == _all_migration_versions()
        store = ContentAddressedStore(files_dir)
        blob_a = b"self-made-blob-A"
        blob_b = b"self-made-blob-B-" + bytes(range(32))
        sha_a = str(store.put_bytes(blob_a)["sha256"])
        sha_b = str(store.put_bytes(blob_b)["sha256"])

        conn.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at, updated_at) "
            "VALUES ('u1', 'backup_admin', 'scrypt$placeholder', 'admin', ?, ?)",
            (NOW, NOW),
        )
        for sid, name in (("s1", "自建备份来源一"), ("s2", "自建备份来源二")):
            conn.execute(
                "INSERT INTO sources (id, level, source_type, name, entered_by, usage_scope, "
                "created_at, updated_at) "
                "VALUES (?, 'B', 'self_authored', ?, 'backup_admin', 'local_only', ?, ?)",
                (sid, name, NOW, NOW),
            )
        for nid, name in (("n1", "自建节点一"), ("n2", "自建节点二")):
            conn.execute(
                "INSERT INTO knowledge_nodes (id, name, subject, stage, node_type, "
                "exam_frequency, difficulty, teaching_path, created_at, updated_at) "
                "VALUES (?, ?, 'physics', 'senior', 'knowledge_point', 'unknown', 2, 'normal', "
                "?, ?)",
                (nid, name, NOW, NOW),
            )
        conn.execute(
            "INSERT INTO knowledge_edges (id, from_node_id, to_node_id, relation_type, "
            "created_at, updated_at) VALUES ('e1', 'n1', 'n2', 'prerequisite', ?, ?)",
            (NOW, NOW),
        )
        for aid, sha, size, media_type in (
            ("a1", sha_a, len(blob_a), "image/png"),
            ("a2", sha_b, len(blob_b), "application/octet-stream"),
        ):
            conn.execute(
                "INSERT INTO assets (id, sha256, media_type, size_bytes, kind, created_at) "
                "VALUES (?, ?, ?, ?, 'original', ?)",
                (aid, sha, media_type, size, NOW),
            )
        conn.execute(
            "INSERT INTO figures (id, asset_id, created_at) VALUES ('f1', 'a1', ?)",
            (NOW,),
        )
        for qid, form, answer, image_refs in (
            ("q1", "choice", "B", "[]"),
            ("q2", "solution", "自建答案", json.dumps(["fig-phy-self-001"])),
        ):
            stem = json.dumps(
                {"text": f"自建备份题 {qid}", "latex": [], "figure_refs": []},
                ensure_ascii=False,
            )
            conn.execute(
                "INSERT INTO questions (id, subject, question_form, stem, answer, difficulty, "
                "content_hash, original_image_refs, created_at, updated_at) "
                "VALUES (?, 'physics', ?, ?, ?, 'basic', ?, ?, ?, ?)",
                (
                    qid,
                    form,
                    stem,
                    answer,
                    hashlib.sha256(qid.encode("utf-8")).hexdigest(),
                    image_refs,
                    NOW,
                    NOW,
                ),
            )
        conn.execute(
            "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, decision, "
            "target_version, created_at) "
            "VALUES ('al1', 'question', 'q1', 'submit_review', 'u1', 'pending', 1, ?)",
            (NOW,),
        )
        conn.execute(
            "INSERT INTO jobs (id, type, status, created_at, updated_at) "
            "VALUES ('j1', 'ingest.recognize', 'done', ?, ?)",
            (NOW, NOW),
        )
    finally:
        if not keep_open:
            conn.close()
    counts = {
        "assets": 2,
        "figures": 1,
        "questions": 2,
        "sources": 2,
        "knowledge_nodes": 2,
        "knowledge_edges": 1,
        "audit_logs": 1,
        "jobs": 1,
        "users": 1,
        "rubrics": 0,
        "question_types": 0,
        # S3 起纳入 counts 的表（迁移 0006–0010；全部迁移已应用 → 键必须存在，计数为 0）。
        "notes": 0,
        "note_versions": 0,
        "ai_providers": 0,
        "ai_model_routes": 0,
        "prompt_templates": 0,
        "prompt_versions": 0,
        "memory_settings": 1,
        "memories": 0,
        "ai_baselines": 0,
        "ai_usage_logs": 0,
        "memory_confirmations": 0,
        "ai_baseline_overrides": 1,
        "print_jobs": 0,
        "echo_items": 0,
        "echo_events": 0,
        "practice_sessions": 0,
        "practice_answers": 0,
        "grading_sessions": 0,
        "grading_points": 0,
        "selection_sheets": 0,
        "selection_sheet_items": 0,
        "new_question_types": 0,
    }
    return {
        "db": db_path,
        "files": files_dir,
        "conn": conn if keep_open else None,
        "sha_a": sha_a,
        "sha_b": sha_b,
        "blob_a": blob_a,
        "blob_b": blob_b,
        "counts": counts,
    }


def _insert_wal_source(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO sources (id, level, source_type, name, entered_by, usage_scope, "
        "created_at, updated_at) "
        "VALUES ('s_wal', 'B', 'self_authored', '自建 WAL 来源', 'backup_admin', "
        "'local_only', ?, ?)",
        (NOW, NOW),
    )


def _load_entries(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path, "r") as zf:
        return {info.filename: zf.read(info) for info in zf.infolist()}


def _save_entries(path: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            if "\\" in name:
                # zipfile 构造 ZipInfo 时会把反斜杠规范化为 "/"；手工赋值以保留原始
                # 条目名，用于验证校验端对不安全路径的拒绝。
                info = zipfile.ZipInfo("placeholder")
                info.filename = name
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, data)
            else:
                zf.writestr(name, data)


def _load_manifest(entries: dict[str, bytes]) -> dict[str, Any]:
    return json.loads(entries["manifest.json"].decode("utf-8"))


def _store_manifest(entries: dict[str, bytes], manifest: dict[str, Any]) -> None:
    entries["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")


def _flip_byte(data: bytes, index: int = 0) -> bytes:
    if not data:
        return b"\x01"
    mutable = bytearray(data)
    mutable[index % len(mutable)] ^= 0x01
    return bytes(mutable)


def _tree_snapshot(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    if not root.exists():
        return snapshot
    for item in sorted(root.rglob("*")):
        if item.is_file():
            relative = item.relative_to(root).as_posix()
            snapshot[relative] = hashlib.sha256(item.read_bytes()).hexdigest()
    return snapshot


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


@pytest.fixture
def pack(tmp_path: Path) -> dict[str, Any]:
    """自建源数据并完成一次备份，返回源信息、备份 ZIP 与 manifest。"""
    src = _make_source(tmp_path)
    out_zip = tmp_path / "pack" / "backup.zip"
    manifest = create_backup(src["db"], src["files"], out_zip)
    return {**src, "zip": out_zip, "manifest": manifest}


# ---------------------------------------------------------------------------
# 备份 / 校验 / 恢复一致
# ---------------------------------------------------------------------------


def test_backup_verify_restore_roundtrip(tmp_path: Path, pack: dict[str, Any]) -> None:
    manifest = pack["manifest"]
    out_zip: Path = pack["zip"]
    assert out_zip.is_file()
    assert manifest["format"] == BACKUP_FORMAT
    assert manifest["app_version"] == app_pkg.__version__
    assert manifest["files_dir_layout"] == FILES_DIR_LAYOUT
    assert manifest["created_at"].endswith("+00:00")
    created = datetime.fromisoformat(manifest["created_at"])
    assert created.utcoffset() == timedelta(0)
    assert manifest["db"]["file"] == "q1.db"
    assert manifest["db"]["size_bytes"] > 0
    assert len(manifest["db"]["sha256"]) == 64
    assert manifest["db"]["schema_migrations"] == _all_migration_versions()
    assert [item["sha256"] for item in manifest["files"]] == sorted([pack["sha_a"], pack["sha_b"]])
    assert {item["sha256"]: item["size_bytes"] for item in manifest["files"]} == {
        pack["sha_a"]: len(pack["blob_a"]),
        pack["sha_b"]: len(pack["blob_b"]),
    }
    assert manifest["counts"] == pack["counts"]
    assert str(tmp_path) not in json.dumps(manifest, ensure_ascii=False)

    entries = _load_entries(out_zip)
    expected_names = {"manifest.json", "q1.db"} | {
        f"files/sha256/{sha[:2]}/{sha}" for sha in (pack["sha_a"], pack["sha_b"])
    }
    assert set(entries) == expected_names
    assert hashlib.sha256(entries["q1.db"]).hexdigest() == manifest["db"]["sha256"]
    assert len(entries["q1.db"]) == manifest["db"]["size_bytes"]
    assert _load_manifest(entries) == manifest

    assert verify_backup(out_zip) == manifest

    target_db = tmp_path / "restored" / "q1.db"
    target_files = tmp_path / "restored" / "files"
    result = restore_backup(out_zip, target_db, target_files)
    assert result["restored"] is True
    assert result["manifest"] == manifest
    assert result["db_path"] == str(target_db)
    assert result["files_dir"] == str(target_files)
    assert "pre_restore_backup" not in result
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == manifest["db"]["sha256"]
    for sha, blob in ((pack["sha_a"], pack["blob_a"]), (pack["sha_b"], pack["blob_b"])):
        assert (target_files / "sha256" / sha[:2] / sha).read_bytes() == blob

    conn = sqlite3.connect(target_db)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT id, name FROM sources ORDER BY id").fetchall() == [
            ("s1", "自建备份来源一"),
            ("s2", "自建备份来源二"),
        ]
        assert conn.execute("SELECT id, answer FROM questions ORDER BY id").fetchall() == [
            ("q1", "B"),
            ("q2", "自建答案"),
        ]
        assert conn.execute("SELECT id, asset_id FROM figures").fetchall() == [("f1", "a1")]
        assert conn.execute("SELECT id, sha256 FROM assets ORDER BY id").fetchall() == [
            ("a1", pack["sha_a"]),
            ("a2", pack["sha_b"]),
        ]
        assert conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall() == [(version,) for version in _all_migration_versions()]
    finally:
        conn.close()


def test_backup_with_uncheckpointed_wal(tmp_path: Path) -> None:
    src = _make_source(tmp_path, keep_open=True)
    conn: sqlite3.Connection = src["conn"]
    try:
        _insert_wal_source(conn)
        wal_path = Path(f"{src['db']}-wal")
        assert wal_path.exists() and wal_path.stat().st_size > 0
        main_sha_before = hashlib.sha256(src["db"].read_bytes()).hexdigest()

        out_zip = tmp_path / "wal-backup.zip"
        manifest = create_backup(src["db"], src["files"], out_zip)
        assert manifest["counts"]["sources"] == 3
        assert hashlib.sha256(src["db"].read_bytes()).hexdigest() == main_sha_before
        assert wal_path.exists()
        assert verify_backup(out_zip) == manifest

        target_db = tmp_path / "wal-restored" / "q1.db"
        target_files = tmp_path / "wal-restored" / "files"
        restore_backup(out_zip, target_db, target_files)
        restored = sqlite3.connect(target_db)
        try:
            ids = [row[0] for row in restored.execute("SELECT id FROM sources ORDER BY id")]
        finally:
            restored.close()
        assert ids == ["s1", "s2", "s_wal"]

        # 对照：直接复制主库文件会丢掉 WAL 中未 checkpoint 的数据
        copy_db = tmp_path / "naive-copy.db"
        copy_db.write_bytes(src["db"].read_bytes())
        naive = sqlite3.connect(copy_db)
        try:
            naive_ids = [row[0] for row in naive.execute("SELECT id FROM sources ORDER BY id")]
        except sqlite3.OperationalError:
            naive_ids = []
        finally:
            naive.close()
        assert "s_wal" not in naive_ids
    finally:
        conn.close()


def test_backup_without_files_dir_or_blobs(tmp_path: Path) -> None:
    db_path = tmp_path / "nofiles" / "q1.db"
    conn = connect(db_path)
    try:
        assert apply_migrations(conn) == _all_migration_versions()
        conn.execute(
            "INSERT INTO sources (id, level, source_type, name, entered_by, usage_scope, "
            "created_at, updated_at) "
            "VALUES ('s1', 'B', 'self_authored', '无资产来源', 'u', 'local_only', ?, ?)",
            (NOW, NOW),
        )
    finally:
        conn.close()

    missing_files = tmp_path / "does-not-exist-files"
    out1 = tmp_path / "nofiles.zip"
    manifest = create_backup(db_path, missing_files, out1)
    assert manifest["files"] == []
    assert manifest["counts"]["sources"] == 1
    assert manifest["counts"]["assets"] == 0 and manifest["counts"]["figures"] == 0
    assert set(_load_entries(out1)) == {"manifest.json", "q1.db"}
    assert not missing_files.exists()
    assert verify_backup(out1) == manifest

    target_db = tmp_path / "r1" / "q1.db"
    target_files = tmp_path / "r1" / "files"
    result = restore_backup(out1, target_db, target_files)
    assert result["restored"] is True
    assert target_db.is_file() and target_files.is_dir()
    assert list(target_files.iterdir()) == []

    empty_files = tmp_path / "empty-files"
    empty_files.mkdir()
    out2 = tmp_path / "empty.zip"
    manifest2 = create_backup(db_path, empty_files, out2)
    assert manifest2["files"] == []
    assert verify_backup(out2)["files"] == []


def test_create_backup_rejects_missing_or_corrupt_blob(tmp_path: Path) -> None:
    src = _make_source(tmp_path)
    out_zip = tmp_path / "bad.zip"
    out_zip.write_bytes(b"previous-output")
    blob_path = src["files"] / "sha256" / src["sha_a"][:2] / src["sha_a"]
    original = blob_path.read_bytes()

    blob_path.write_bytes(b"corrupted-content")
    with pytest.raises(BackupError) as excinfo:
        create_backup(src["db"], src["files"], out_zip)
    assert excinfo.value.code == "CHECKSUM_MISMATCH"
    assert str(tmp_path) not in excinfo.value.message
    assert out_zip.read_bytes() == b"previous-output"
    assert not list(tmp_path.glob(".tmp-backup-*"))

    blob_path.unlink()
    with pytest.raises(BackupError) as excinfo:
        create_backup(src["db"], src["files"], out_zip)
    assert excinfo.value.code == "MISSING_ASSET"
    assert str(tmp_path) not in excinfo.value.message
    assert out_zip.read_bytes() == b"previous-output"

    blob_path.write_bytes(original)
    manifest = create_backup(src["db"], src["files"], out_zip)
    assert manifest["format"] == BACKUP_FORMAT
    assert verify_backup(out_zip) == manifest


def test_create_backup_invalid_sources_and_output(tmp_path: Path) -> None:
    with pytest.raises(BackupError) as excinfo:
        create_backup(tmp_path / "missing.db", tmp_path / "files", tmp_path / "out.zip")
    assert excinfo.value.code == "SOURCE_INVALID"

    text_db = tmp_path / "text.db"
    text_db.write_text("not a sqlite database", encoding="utf-8")
    with pytest.raises(BackupError) as excinfo:
        create_backup(text_db, tmp_path / "files", tmp_path / "out.zip")
    assert excinfo.value.code == "DB_CORRUPT"
    assert str(tmp_path) not in excinfo.value.message
    assert not (tmp_path / "out.zip").exists()

    src = _make_source(tmp_path / "second")
    db_sha = hashlib.sha256(src["db"].read_bytes()).hexdigest()
    with pytest.raises(BackupError) as excinfo:
        create_backup(src["db"], src["files"], src["db"])
    assert excinfo.value.code == "INVALID_ARGUMENT"
    assert hashlib.sha256(src["db"].read_bytes()).hexdigest() == db_sha


# ---------------------------------------------------------------------------
# 篡改与非法包
# ---------------------------------------------------------------------------


def test_verify_rejects_tampered_backup(tmp_path: Path, pack: dict[str, Any]) -> None:
    sha = pack["sha_a"]

    def blob_byte(entries: dict[str, bytes]) -> None:
        name = f"files/sha256/{sha[:2]}/{sha}"
        entries[name] = _flip_byte(entries[name], 0)

    def db_byte(entries: dict[str, bytes]) -> None:
        entries["q1.db"] = _flip_byte(entries["q1.db"], len(entries["q1.db"]) // 2)

    def manifest_db_sha(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["db"]["sha256"] = "0" * 64
        _store_manifest(entries, manifest)

    def manifest_db_size(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["db"]["size_bytes"] -= 1
        _store_manifest(entries, manifest)

    def files_drop(entries: dict[str, bytes]) -> None:
        entries.pop(f"files/sha256/{sha[:2]}/{sha}")
        manifest = _load_manifest(entries)
        manifest["files"] = [item for item in manifest["files"] if item["sha256"] != sha]
        _store_manifest(entries, manifest)

    def files_extra(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["files"].append({"sha256": "f" * 64, "size_bytes": 1})
        manifest["files"].sort(key=lambda item: item["sha256"])
        _store_manifest(entries, manifest)

    def manifest_files_drop_only(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["files"] = [item for item in manifest["files"] if item["sha256"] != sha]
        _store_manifest(entries, manifest)

    def counts_wrong(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["counts"]["questions"] += 1
        _store_manifest(entries, manifest)

    def counts_drop_key(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["counts"].pop("jobs")
        _store_manifest(entries, manifest)

    def counts_unknown_table(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["counts"]["unknown_table"] = 1
        _store_manifest(entries, manifest)

    def manifest_bad_json(entries: dict[str, bytes]) -> None:
        entries["manifest.json"] = b"{not-json"

    def manifest_format(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["format"] = "q1-backup-v0"
        _store_manifest(entries, manifest)

    def manifest_missing_key(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest.pop("files_dir_layout")
        _store_manifest(entries, manifest)

    def manifest_unknown_key(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["extra"] = True
        _store_manifest(entries, manifest)

    def manifest_unsorted(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["files"] = list(reversed(manifest["files"]))
        _store_manifest(entries, manifest)

    def manifest_duplicate_file(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["files"].append(dict(manifest["files"][0]))
        _store_manifest(entries, manifest)

    def schema_versions(entries: dict[str, bytes]) -> None:
        manifest = _load_manifest(entries)
        manifest["db"]["schema_migrations"] = [1, 2, 3]
        _store_manifest(entries, manifest)

    def db_corrupt(entries: dict[str, bytes]) -> None:
        new_db = b"this-is-not-a-sqlite-database" * 64
        entries["q1.db"] = new_db
        manifest = _load_manifest(entries)
        manifest["db"]["size_bytes"] = len(new_db)
        manifest["db"]["sha256"] = hashlib.sha256(new_db).hexdigest()
        _store_manifest(entries, manifest)

    def path_traversal(entries: dict[str, bytes]) -> None:
        entries["../evil"] = b"evil"

    def path_absolute(entries: dict[str, bytes]) -> None:
        entries["/etc/evil"] = b"evil"

    def path_drive(entries: dict[str, bytes]) -> None:
        entries["C:/evil"] = b"evil"

    def path_backslash(entries: dict[str, bytes]) -> None:
        entries["files\\sha256\\aa\\" + "a" * 64] = b"evil"

    def path_dotdot_inside(entries: dict[str, bytes]) -> None:
        entries["files/sha256/aa/../../evil"] = b"evil"

    def extra_entry(entries: dict[str, bytes]) -> None:
        entries["notes.txt"] = b"hello"

    def missing_db(entries: dict[str, bytes]) -> None:
        entries.pop("q1.db")

    def missing_manifest(entries: dict[str, bytes]) -> None:
        entries.pop("manifest.json")

    cases: list[tuple[str, Callable[[dict[str, bytes]], None], str]] = [
        ("blob-byte", blob_byte, "CHECKSUM_MISMATCH"),
        ("db-byte", db_byte, "CHECKSUM_MISMATCH"),
        ("manifest-db-sha", manifest_db_sha, "CHECKSUM_MISMATCH"),
        ("manifest-db-size", manifest_db_size, "CHECKSUM_MISMATCH"),
        ("files-drop-both", files_drop, "MISSING_ASSET"),
        ("files-extra", files_extra, "INVALID_BACKUP"),
        ("manifest-files-drop-only", manifest_files_drop_only, "INVALID_BACKUP"),
        ("counts-wrong", counts_wrong, "COUNTS_MISMATCH"),
        ("counts-drop-key", counts_drop_key, "COUNTS_MISMATCH"),
        ("counts-unknown-table", counts_unknown_table, "MANIFEST_INVALID"),
        ("manifest-bad-json", manifest_bad_json, "MANIFEST_INVALID"),
        ("manifest-format", manifest_format, "MANIFEST_INVALID"),
        ("manifest-missing-key", manifest_missing_key, "MANIFEST_INVALID"),
        ("manifest-unknown-key", manifest_unknown_key, "MANIFEST_INVALID"),
        ("manifest-unsorted", manifest_unsorted, "MANIFEST_INVALID"),
        ("manifest-duplicate-file", manifest_duplicate_file, "MANIFEST_INVALID"),
        ("schema-versions", schema_versions, "DB_CORRUPT"),
        ("db-corrupt", db_corrupt, "DB_CORRUPT"),
        ("path-traversal", path_traversal, "UNSAFE_PATH"),
        ("path-absolute", path_absolute, "UNSAFE_PATH"),
        ("path-drive", path_drive, "UNSAFE_PATH"),
        ("path-backslash", path_backslash, "UNSAFE_PATH"),
        ("path-dotdot-inside", path_dotdot_inside, "UNSAFE_PATH"),
        ("extra-entry", extra_entry, "INVALID_BACKUP"),
        ("missing-db", missing_db, "INVALID_BACKUP"),
        ("missing-manifest", missing_manifest, "MANIFEST_INVALID"),
    ]
    existing_root = tmp_path / "existing-target"
    existing_db = existing_root / "q1.db"
    existing_files = existing_root / "files"
    existing_db.parent.mkdir(parents=True)
    existing_db.write_bytes(b"old-db-bytes")
    existing_files.mkdir()
    (existing_files / "keep.txt").write_text("keep", encoding="utf-8")
    existing_tree_before = _tree_snapshot(existing_root)

    for case_name, mutate, expected_code in cases:
        entries = _load_entries(pack["zip"])
        mutate(entries)
        bad = tmp_path / f"bad-{case_name}.zip"
        _save_entries(bad, entries)
        with pytest.raises(BackupError) as excinfo:
            verify_backup(bad)
        assert excinfo.value.code == expected_code, case_name
        assert str(tmp_path) not in excinfo.value.message, case_name

        target_db = tmp_path / f"never-{case_name}" / "q1.db"
        target_files = tmp_path / f"never-{case_name}" / "files"
        with pytest.raises(BackupError) as restore_exc:
            restore_backup(bad, target_db, target_files)
        assert restore_exc.value.code == expected_code, case_name
        assert not target_db.exists() and not target_files.exists(), case_name

        # 坏包即使 force=True 也不得破坏已有目标，且不留 .pre-restore 残留
        with pytest.raises(BackupError) as existing_exc:
            restore_backup(bad, existing_db, existing_files, force=True)
        assert existing_exc.value.code == expected_code, case_name
        assert _tree_snapshot(existing_root) == existing_tree_before, case_name
        assert list(existing_root.glob("*.pre-restore-*")) == [], case_name


def test_verify_accepts_legacy_counts_without_post_s1_tables(
    tmp_path: Path, pack: dict[str, Any]
) -> None:
    """按备份自身迁移版本区分新旧：旧备份缺后加表键仍通过；新备份缺任一存在表键即拒绝。"""
    # 旧备份：用迁移 0001–0004（S2 时代，schema_migrations 最高 4）的旧库真实备份，
    # 再删去 S2 才加入 counts 的 rubrics/question_types（模拟 S1 口径旧备份）→ 仍通过。
    legacy_base = tmp_path / "legacy-src"
    legacy_base.mkdir()
    legacy_db = legacy_base / "q1.db"
    legacy_conn = connect(legacy_db)
    try:
        legacy_migrations = [m for m in load_migrations() if m.version <= 4]
        assert apply_migrations(legacy_conn, migrations=legacy_migrations) == [1, 2, 3, 4]
    finally:
        legacy_conn.close()
    legacy_zip_raw = tmp_path / "legacy-raw.zip"
    legacy_manifest = create_backup(legacy_db, legacy_base / "files", legacy_zip_raw)
    assert legacy_manifest["db"]["schema_migrations"] == [1, 2, 3, 4]
    entries = _load_entries(legacy_zip_raw)
    base_keys = {
        "assets",
        "figures",
        "questions",
        "sources",
        "knowledge_nodes",
        "knowledge_edges",
        "audit_logs",
        "jobs",
        "users",
    }
    legacy_manifest = _load_manifest(entries)
    legacy_manifest["counts"] = {
        key: value for key, value in legacy_manifest["counts"].items() if key in base_keys
    }
    _store_manifest(entries, legacy_manifest)
    legacy_zip = tmp_path / "legacy-counts-s1.zip"
    _save_entries(legacy_zip, entries)
    verified = verify_backup(legacy_zip)
    assert verified["counts"] == legacy_manifest["counts"]
    assert set(verified["counts"]) == base_keys

    # 新备份（当前迁移 0001–0010）的 counts 含全部存在的可统计表。
    entries = _load_entries(pack["zip"])
    manifest = _load_manifest(entries)
    assert manifest["db"]["schema_migrations"][-1] >= 6
    # 新备份的 counts 含迁移 0006–0010 新增的表（有默认行的表计数为 1，其余为 0）。
    for table in (
        "notes",
        "note_versions",
        "ai_providers",
        "ai_model_routes",
        "prompt_templates",
        "prompt_versions",
        "memories",
        "ai_usage_logs",
        "print_jobs",
        "echo_items",
        "echo_events",
        "practice_sessions",
        "practice_answers",
        "grading_sessions",
        "grading_points",
        "selection_sheets",
        "selection_sheet_items",
        "new_question_types",
    ):
        assert manifest["counts"][table] == 0, table
    assert manifest["counts"]["memory_settings"] == 1
    assert manifest["counts"]["ai_baseline_overrides"] == 1

    # 新备份缺任一「已存在表」的键（含非核心表 notes / new_question_types）→ 不一致。
    for dropped in ("notes", "new_question_types"):
        dropped_entries = _load_entries(pack["zip"])
        dropped_manifest = _load_manifest(dropped_entries)
        dropped_manifest["counts"].pop(dropped)
        _store_manifest(dropped_entries, dropped_manifest)
        dropped_zip = tmp_path / f"new-backup-missing-{dropped}.zip"
        _save_entries(dropped_zip, dropped_entries)
        with pytest.raises(BackupError) as dropped_exc:
            verify_backup(dropped_zip)
        assert dropped_exc.value.code == "COUNTS_MISMATCH"

    # 新备份缺少 S1 核心表键（users）→ 不一致。
    broken = _load_entries(pack["zip"])
    broken_manifest = _load_manifest(broken)
    broken_manifest["counts"].pop("users")
    _store_manifest(broken, broken_manifest)
    broken_zip = tmp_path / "broken-counts.zip"
    _save_entries(broken_zip, broken)
    with pytest.raises(BackupError) as excinfo:
        verify_backup(broken_zip)
    assert excinfo.value.code == "COUNTS_MISMATCH"

    # 新表键存在但计数不符 → 不一致。
    wrong = _load_entries(pack["zip"])
    wrong_manifest = _load_manifest(wrong)
    wrong_manifest["counts"]["ai_usage_logs"] = 9
    _store_manifest(wrong, wrong_manifest)
    wrong_zip = tmp_path / "wrong-new-table-count.zip"
    _save_entries(wrong_zip, wrong)
    with pytest.raises(BackupError) as excinfo:
        verify_backup(wrong_zip)
    assert excinfo.value.code == "COUNTS_MISMATCH"


def test_verify_rejects_non_zip_empty_and_missing(tmp_path: Path) -> None:
    text_file = tmp_path / "not.zip"
    text_file.write_text("not a zip", encoding="utf-8")
    empty_file = tmp_path / "empty.zip"
    empty_file.write_bytes(b"")
    for bad in (text_file, empty_file, tmp_path / "missing.zip"):
        with pytest.raises(BackupError) as excinfo:
            verify_backup(bad)
        assert excinfo.value.code == "INVALID_BACKUP"
        assert str(tmp_path) not in excinfo.value.message


def test_verify_rejects_duplicate_entries(tmp_path: Path, pack: dict[str, Any]) -> None:
    dup = tmp_path / "duplicate.zip"
    entries = _load_entries(pack["zip"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(dup, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, data in entries.items():
                zf.writestr(name, data)
            zf.writestr("manifest.json", entries["manifest.json"])
    with pytest.raises(BackupError) as excinfo:
        verify_backup(dup)
    assert excinfo.value.code == "INVALID_BACKUP"


def test_verify_rejects_symlink_entry(tmp_path: Path, pack: dict[str, Any]) -> None:
    entries = _load_entries(pack["zip"])
    link_name = f"files/sha256/{pack['sha_a'][:2]}/{pack['sha_a']}"
    entries.pop(link_name)
    link_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(link_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        info = zipfile.ZipInfo(link_name)
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, b"target")
    with pytest.raises(BackupError) as excinfo:
        verify_backup(link_zip)
    assert excinfo.value.code == "UNSAFE_PATH"


def test_verify_detects_foreign_key_violation(tmp_path: Path, pack: dict[str, Any]) -> None:
    entries = _load_entries(pack["zip"])
    bad_db = tmp_path / "fk.db"
    bad_db.write_bytes(entries["q1.db"])
    conn = sqlite3.connect(bad_db)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            "INSERT INTO figures (id, asset_id, created_at) VALUES ('f_bad', 'missing_asset', ?)",
            (NOW,),
        )
        conn.commit()
    finally:
        conn.close()
    raw = bad_db.read_bytes()
    entries["q1.db"] = raw
    manifest = _load_manifest(entries)
    manifest["db"]["size_bytes"] = len(raw)
    manifest["db"]["sha256"] = hashlib.sha256(raw).hexdigest()
    _store_manifest(entries, manifest)
    bad_zip = tmp_path / "fk-bad.zip"
    _save_entries(bad_zip, entries)
    with pytest.raises(BackupError) as excinfo:
        verify_backup(bad_zip)
    assert excinfo.value.code == "DB_CORRUPT"


# ---------------------------------------------------------------------------
# 恢复：目标已存在 / force / 回滚
# ---------------------------------------------------------------------------


def test_restore_target_exists_and_force_replaces(tmp_path: Path, pack: dict[str, Any]) -> None:
    target_root = tmp_path / "existing"
    target_db = target_root / "q1.db"
    target_files = target_root / "files"
    conn = connect(target_db)
    try:
        assert apply_migrations(conn) == _all_migration_versions()
        conn.execute(
            "INSERT INTO sources (id, level, source_type, name, entered_by, usage_scope, "
            "created_at, updated_at) "
            "VALUES ('old', 'B', 'self_authored', '旧目标来源', 'u', 'local_only', ?, ?)",
            (NOW, NOW),
        )
    finally:
        conn.close()
    store = ContentAddressedStore(target_files)
    old_info = store.put_bytes(b"old-blob-content")
    (target_files / "keep.txt").write_text("keep", encoding="utf-8")
    old_db_sha = hashlib.sha256(target_db.read_bytes()).hexdigest()
    old_tree = _tree_snapshot(target_files)

    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], target_db, target_files, force=False)
    assert excinfo.value.code == "TARGET_EXISTS"
    assert str(tmp_path) not in excinfo.value.message
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == old_db_sha
    assert _tree_snapshot(target_files) == old_tree
    assert list(target_root.glob("*.pre-restore-*")) == []

    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], target_root / "new.db", target_files, force=False)
    assert excinfo.value.code == "TARGET_EXISTS"
    assert not (target_root / "new.db").exists()

    result = restore_backup(pack["zip"], target_db, target_files, force=True)
    assert result["restored"] is True
    assert "pre_restore_backup" not in result
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == pack["manifest"]["db"]["sha256"]
    assert not (target_files / "keep.txt").exists()
    assert not store.blob_path(str(old_info["sha256"])).exists()
    expected_tree = {
        f"sha256/{sha[:2]}/{sha}": hashlib.sha256(blob).hexdigest()
        for sha, blob in ((pack["sha_a"], pack["blob_a"]), (pack["sha_b"], pack["blob_b"]))
    }
    assert _tree_snapshot(target_files) == expected_tree
    assert list(target_root.glob("*.pre-restore-*")) == []
    restored = sqlite3.connect(target_db)
    try:
        ids = [row[0] for row in restored.execute("SELECT id FROM sources ORDER BY id")]
    finally:
        restored.close()
    assert ids == ["s1", "s2"]


def test_restore_empty_files_dir_and_db_only_target(tmp_path: Path, pack: dict[str, Any]) -> None:
    root1 = tmp_path / "empty-dir-target"
    empty_files = root1 / "files"
    empty_files.mkdir(parents=True)
    target_db = root1 / "q1.db"
    result = restore_backup(pack["zip"], target_db, empty_files, force=False)
    assert result["restored"] is True
    assert target_db.is_file()

    root2 = tmp_path / "db-only"
    db_only = root2 / "q1.db"
    db_only.parent.mkdir(parents=True)
    db_only.write_bytes(b"existing")
    files2 = root2 / "files"
    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], db_only, files2, force=False)
    assert excinfo.value.code == "TARGET_EXISTS"
    assert db_only.read_bytes() == b"existing" and not files2.exists()

    result = restore_backup(pack["zip"], db_only, files2, force=True)
    assert result["restored"] is True
    assert hashlib.sha256(db_only.read_bytes()).hexdigest() == pack["manifest"]["db"]["sha256"]
    assert list(root2.glob("*.pre-restore-*")) == []


def test_restore_force_moves_stale_wal_sidecars(tmp_path: Path, pack: dict[str, Any]) -> None:
    target_root = tmp_path / "wal-target"
    target_db = target_root / "q1.db"
    target_files = target_root / "files"
    target_db.parent.mkdir(parents=True)
    target_db.write_bytes(b"old-db-bytes")
    wal = Path(f"{target_db}-wal")
    shm = Path(f"{target_db}-shm")
    wal.write_bytes(b"stale-wal")
    shm.write_bytes(b"stale-shm")

    result = restore_backup(pack["zip"], target_db, target_files, force=True)
    assert result["restored"] is True
    assert not wal.exists() and not shm.exists()
    assert list(target_root.glob("*.pre-restore-*")) == []
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == pack["manifest"]["db"]["sha256"]
    conn = sqlite3.connect(target_db)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    finally:
        conn.close()


def test_restore_rejects_invalid_target_types(tmp_path: Path, pack: dict[str, Any]) -> None:
    dir_as_db = tmp_path / "dir-db"
    dir_as_db.mkdir()
    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], dir_as_db, tmp_path / "f1", force=True)
    assert excinfo.value.code == "TARGET_INVALID"

    file_as_files = tmp_path / "file-files"
    file_as_files.write_text("x", encoding="utf-8")
    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], tmp_path / "ok.db", file_as_files, force=True)
    assert excinfo.value.code == "TARGET_INVALID"
    assert not (tmp_path / "ok.db").exists()


def test_restore_failure_rolls_back_existing_target(
    tmp_path: Path, pack: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target_root = tmp_path / "rollback-target"
    target_db = target_root / "q1.db"
    target_files = target_root / "files"
    target_db.parent.mkdir(parents=True)
    target_db.write_bytes(b"old-db-bytes")
    wal = Path(f"{target_db}-wal")
    wal.write_bytes(b"old-wal")
    store = ContentAddressedStore(target_files)
    store.put_bytes(b"old-blob")
    (target_files / "keep.txt").write_text("keep", encoding="utf-8")
    old_db_sha = hashlib.sha256(target_db.read_bytes()).hexdigest()
    old_tree = _tree_snapshot(target_files)

    calls = {"n": 0}
    real_restore_one_blob = backup_mod._restore_one_blob

    def flaky(zf: Any, info: Any, target: Any, expected_sha256: Any, expected_size: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("injected failure")
        return real_restore_one_blob(zf, info, target, expected_sha256, expected_size)

    monkeypatch.setattr(backup_mod, "_restore_one_blob", flaky)
    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], target_db, target_files, force=True)
    assert calls["n"] == 2
    assert excinfo.value.code == "IO_ERROR"
    assert "回滚" in excinfo.value.message
    assert str(tmp_path) not in excinfo.value.message
    assert hashlib.sha256(target_db.read_bytes()).hexdigest() == old_db_sha
    assert wal.read_bytes() == b"old-wal"
    assert _tree_snapshot(target_files) == old_tree
    assert list(target_root.glob("*.pre-restore-*")) == []
    assert not list(target_root.glob(".q1-restore-*"))


def test_restore_failure_propagates_code_and_rolls_back(
    tmp_path: Path, pack: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target_root = tmp_path / "rollback-error"
    target_db = target_root / "q1.db"
    target_files = target_root / "files"
    target_db.parent.mkdir(parents=True)
    target_db.write_bytes(b"old-db")

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise BackupError("CHECKSUM_MISMATCH", "资产文件大小或 SHA-256 不一致")

    monkeypatch.setattr(backup_mod, "_restore_one_blob", broken)
    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], target_db, target_files, force=True)
    assert excinfo.value.code == "CHECKSUM_MISMATCH"
    assert "回滚" in excinfo.value.message
    assert target_db.read_bytes() == b"old-db"
    assert not target_files.exists()
    assert list(target_root.glob("*.pre-restore-*")) == []


def test_restore_failure_rolls_back_new_target(
    tmp_path: Path, pack: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target_root = tmp_path / "new-target"
    target_db = target_root / "q1.db"
    target_files = target_root / "files"

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("injected failure")

    monkeypatch.setattr(backup_mod, "_restore_one_blob", broken)
    with pytest.raises(BackupError) as excinfo:
        restore_backup(pack["zip"], target_db, target_files, force=False)
    assert excinfo.value.code == "RESTORE_FAILED"
    assert not target_db.exists()
    assert not target_files.exists()
    assert not list(target_root.glob(".q1-restore-*"))


def test_restore_does_not_modify_backup_zip(tmp_path: Path, pack: dict[str, Any]) -> None:
    zip_sha_before = hashlib.sha256(pack["zip"].read_bytes()).hexdigest()
    restore_backup(pack["zip"], tmp_path / "r" / "q1.db", tmp_path / "r" / "files")
    assert hashlib.sha256(pack["zip"].read_bytes()).hexdigest() == zip_sha_before


# ---------------------------------------------------------------------------
# 演练
# ---------------------------------------------------------------------------


def test_drill_backup_ok_and_source_unchanged(tmp_path: Path) -> None:
    src = _make_source(tmp_path, keep_open=True)
    conn: sqlite3.Connection = src["conn"]
    try:
        _insert_wal_source(conn)
        db_sha_before = hashlib.sha256(src["db"].read_bytes()).hexdigest()
        files_tree_before = _tree_snapshot(src["files"])
        work_dir = tmp_path / "drill-work"

        report = drill_backup(src["db"], src["files"], work_dir)
        assert report["ok"] is True
        assert report["restored_counts"]["sources"] == 3
        assert report["restored_counts"] == report["manifest"]["counts"]
        checks = report["checks"]
        assert checks["integrity_check"] == "ok"
        assert checks["foreign_key_check"] == "ok"
        assert checks["schema_migrations"] == _all_migration_versions()
        assert checks["counts_match_source"] is True
        assert checks["counts_match_manifest"] is True
        assert checks["db_sha256_matches_manifest"] is True
        assert checks["blobs_verified"] == 2
        assert checks["blobs_match_manifest"] is True
        assert checks["source_unchanged"] is True

        backup_zip = Path(report["backup_zip"])
        assert backup_zip.is_file() and backup_zip.parent == work_dir
        assert backup_zip.name.startswith("backup-") and backup_zip.name.endswith(".zip")
        restored_root = work_dir / "restored"
        restored_db = restored_root / "q1.db"
        assert restored_db.is_file()
        restored_blob = restored_root / "files" / "sha256" / src["sha_a"][:2] / src["sha_a"]
        assert restored_blob.read_bytes() == src["blob_a"]
        assert (
            hashlib.sha256(restored_db.read_bytes()).hexdigest()
            == report["manifest"]["db"]["sha256"]
        )
        restored = sqlite3.connect(restored_db)
        try:
            ids = [row[0] for row in restored.execute("SELECT id FROM sources ORDER BY id")]
        finally:
            restored.close()
        assert ids == ["s1", "s2", "s_wal"]

        assert hashlib.sha256(src["db"].read_bytes()).hexdigest() == db_sha_before
        assert _tree_snapshot(src["files"]) == files_tree_before

        with pytest.raises(BackupError) as excinfo:
            drill_backup(src["db"], src["files"], work_dir)
        assert excinfo.value.code == "TARGET_EXISTS"
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_backup_verify_restore_drill(tmp_path: Path) -> None:
    src = _make_source(tmp_path)
    out_zip = tmp_path / "cli" / "backup.zip"

    result = _run_cli(
        "backup", "--db", str(src["db"]), "--files-dir", str(src["files"]), "--out", str(out_zip)
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    backup_body = json.loads(result.stdout)
    assert backup_body["ok"] is True
    assert backup_body["manifest"]["format"] == BACKUP_FORMAT
    assert backup_body["manifest"]["counts"] == src["counts"]
    assert out_zip.is_file()

    result = _run_cli("verify", "--backup", str(out_zip))
    assert result.returncode == 0, result.stdout + result.stderr
    verify_body = json.loads(result.stdout)
    assert verify_body["ok"] is True
    assert verify_body["manifest"] == backup_body["manifest"]

    target_db = tmp_path / "cli-target" / "q1.db"
    target_files = tmp_path / "cli-target" / "files"
    result = _run_cli(
        "restore",
        "--backup",
        str(out_zip),
        "--db",
        str(target_db),
        "--files-dir",
        str(target_files),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    restore_body = json.loads(result.stdout)
    assert restore_body["ok"] is True and restore_body["restored"] is True
    assert target_db.is_file()

    before = _tree_snapshot(target_db.parent)
    result = _run_cli(
        "restore",
        "--backup",
        str(out_zip),
        "--db",
        str(target_db),
        "--files-dir",
        str(target_files),
    )
    assert result.returncode == 1
    conflict_body = json.loads(result.stdout)
    assert conflict_body["ok"] is False
    assert conflict_body["error"]["code"] == "TARGET_EXISTS"
    assert str(tmp_path) not in result.stdout
    assert "Traceback" not in result.stdout and "Traceback" not in result.stderr
    assert _tree_snapshot(target_db.parent) == before

    result = _run_cli(
        "restore",
        "--backup",
        str(out_zip),
        "--db",
        str(target_db),
        "--files-dir",
        str(target_files),
        "--force",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["restored"] is True

    work_dir = tmp_path / "cli-drill"
    db_sha_before = hashlib.sha256(src["db"].read_bytes()).hexdigest()
    result = _run_cli(
        "drill",
        "--db",
        str(src["db"]),
        "--files-dir",
        str(src["files"]),
        "--work-dir",
        str(work_dir),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    drill_body = json.loads(result.stdout)
    assert drill_body["ok"] is True
    assert drill_body["restored_counts"] == src["counts"]
    assert drill_body["checks"]["source_unchanged"] is True
    assert hashlib.sha256(src["db"].read_bytes()).hexdigest() == db_sha_before


def test_cli_failures_exit_one_with_json_and_no_paths(tmp_path: Path) -> None:
    src = _make_source(tmp_path)
    out_zip = tmp_path / "cli" / "backup.zip"
    created = _run_cli(
        "backup", "--db", str(src["db"]), "--files-dir", str(src["files"]), "--out", str(out_zip)
    )
    assert created.returncode == 0, created.stdout + created.stderr

    entries = _load_entries(out_zip)
    entries["q1.db"] = _flip_byte(entries["q1.db"], 10)
    bad_zip = tmp_path / "bad.zip"
    _save_entries(bad_zip, entries)

    result = _run_cli("verify", "--backup", str(bad_zip))
    assert result.returncode == 1
    body = json.loads(result.stdout)
    assert body["ok"] is False
    assert set(body) == {"ok", "error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == "CHECKSUM_MISMATCH"
    assert str(tmp_path) not in result.stdout and str(tmp_path) not in result.stderr
    assert "Traceback" not in result.stdout and "Traceback" not in result.stderr

    target_db = tmp_path / "existing" / "q1.db"
    target_files = tmp_path / "existing" / "files"
    target_db.parent.mkdir(parents=True)
    target_db.write_bytes(b"old-db")
    result = _run_cli(
        "restore",
        "--backup",
        str(bad_zip),
        "--db",
        str(target_db),
        "--files-dir",
        str(target_files),
        "--force",
    )
    assert result.returncode == 1
    assert json.loads(result.stdout)["error"]["code"] == "CHECKSUM_MISMATCH"
    assert target_db.read_bytes() == b"old-db" and not target_files.exists()

    not_zip = tmp_path / "not.zip"
    not_zip.write_text("plain text", encoding="utf-8")
    result = _run_cli("verify", "--backup", str(not_zip))
    assert result.returncode == 1
    assert json.loads(result.stdout)["error"]["code"] == "INVALID_BACKUP"

    for args in ((), ("bogus",), ("verify",), ("backup", "--db", "x")):
        result = _run_cli(*args)
        assert result.returncode == 1, args
        body = json.loads(result.stdout)
        assert body["ok"] is False and body["error"]["code"] == "INVALID_ARGUMENT", args
        assert "Traceback" not in result.stderr
