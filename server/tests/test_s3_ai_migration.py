"""迁移 0007_s3_ai 的 up/down 往返离线测试（只在 tmp_path 建库，不触碰 server/data）。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.db import MIGRATIONS_DIR, apply_migrations, connect, rollback_last

FILES = (
    "0001_init.up.sql",
    "0001_init.down.sql",
    "0003_ai_skeleton.up.sql",
    "0003_ai_skeleton.down.sql",
    "0007_s3_ai.up.sql",
    "0007_s3_ai.down.sql",
)


def _isolated_migrations(tmp_path: Path) -> Path:
    directory = tmp_path / "migrations"
    directory.mkdir()
    for filename in FILES:
        source = MIGRATIONS_DIR / filename
        assert source.is_file(), filename
        (directory / filename).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return directory


def _names(conn: sqlite3.Connection, kind: str) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = ?", (kind,)).fetchall()
    return {str(row[0]) for row in rows}


def test_0007_up_down_roundtrip_with_isolated_migrations(tmp_path: Path) -> None:
    migrations = _isolated_migrations(tmp_path)
    conn = connect(tmp_path / "ai7.db")
    try:
        assert apply_migrations(conn, migrations_dir=migrations) == [1, 3, 7]
        tables = _names(conn, "table")
        assert {
            "memory_confirmations",
            "ai_baseline_overrides",
            "memories",
            "memories_fts",
            "prompt_versions",
        } <= tables
        triggers = _names(conn, "trigger")
        assert {
            "prompt_versions_published_immutable",
            "prompt_versions_published_no_delete",
        } <= triggers
        assert "memories_ai" in triggers and "memories_ad" in triggers and "memories_au" in triggers
        assert (
            conn.execute("SELECT payload FROM ai_baseline_overrides WHERE id = 1").fetchone()[0]
            == "{}"
        )
        # 外键：memory_confirmations.memory_id → memories.id（ON DELETE CASCADE）。
        fks = conn.execute("PRAGMA foreign_key_list(memory_confirmations)").fetchall()
        assert len(fks) == 1 and fks[0]["table"] == "memories" and fks[0]["from"] == "memory_id"
        assert fks[0]["on_delete"].upper() == "CASCADE"
        # 新表初始为空；确认行外键级联删除可直接工作。
        conn.execute(
            "INSERT INTO memories (id, owner_account_id, scope, type, content, source, "
            "confidence, status, created_at, updated_at, expires_at, embedding) "
            "VALUES ('mem_t', 'usr_t', 'account', 'fact', '级联测试', 'user', 0.8, 'active', "
            "'2026-12-31T00:00:00Z', '2026-12-31T00:00:00Z', NULL, NULL)"
        )
        conn.execute(
            "INSERT INTO memory_confirmations (memory_id, state, confirmed_at) "
            "VALUES ('mem_t', 'pending', NULL)"
        )
        assert conn.execute("SELECT COUNT(*) FROM memory_confirmations").fetchone()[0] == 1
        conn.execute("DELETE FROM memories WHERE id = 'mem_t'")
        assert conn.execute("SELECT COUNT(*) FROM memory_confirmations").fetchone()[0] == 0
        conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('integrity-check')")

        # 回滚 0007：两张新表、索引、两个新触发器消失；0003 的表仍在。
        assert rollback_last(conn, migrations_dir=migrations) == 7
        tables = _names(conn, "table")
        assert "memory_confirmations" not in tables and "ai_baseline_overrides" not in tables
        assert {"memories", "memories_fts", "prompt_versions", "ai_providers"} <= tables
        triggers = _names(conn, "trigger")
        assert "prompt_versions_published_immutable" not in triggers
        assert "prompt_versions_published_no_delete" not in triggers
        assert {"memories_ai", "memories_ad", "memories_au"} <= triggers
        indexes = _names(conn, "index")
        assert "idx_memory_confirmations_state" not in indexes
        versions = [
            row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert versions == [1, 3]

        # 再次 up：幂等重建。
        assert apply_migrations(conn, migrations_dir=migrations) == [7]
        tables = _names(conn, "table")
        assert {"memory_confirmations", "ai_baseline_overrides"} <= tables
        assert (
            conn.execute("SELECT payload FROM ai_baseline_overrides WHERE id = 1").fetchone()[0]
            == "{}"
        )
        triggers = _names(conn, "trigger")
        assert {
            "prompt_versions_published_immutable",
            "prompt_versions_published_no_delete",
        } <= triggers
        # 再次应用无待执行迁移。
        assert apply_migrations(conn, migrations_dir=migrations) == []
    finally:
        conn.close()
