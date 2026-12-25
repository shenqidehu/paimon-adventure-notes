"""数据库连接骨架与 SQL 迁移工具的离线测试。

所有数据库与自定义迁移目录都建在 pytest 的 ``tmp_path`` 下，不向仓库写任何
``*.db`` / ``*.db-wal`` / ``*.db-shm`` 文件。每个测试结束都会关闭自己打开的连接。
"""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.db import (
    MIGRATIONS_DIR,
    Migration,
    MigrationError,
    apply_migrations,
    connect,
    load_migrations,
    rollback_last,
)

# ---------------------------------------------------------------------------
# 辅助函数与 fixture
# ---------------------------------------------------------------------------


def _pragma(conn: sqlite3.Connection, name: str) -> object:
    """读取单个 PRAGMA 的返回值（PRAGMA 名不能使用 SQL 参数绑定）。"""
    row = conn.execute(f"PRAGMA {name}").fetchone()
    assert row is not None
    return row[0]


def _table_names(conn: sqlite3.Connection) -> set[str]:
    """返回当前连接可见的普通表名集合。"""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def _write_migration(directory: Path, filename: str, sql: str) -> None:
    """在测试临时目录中写入一个迁移文件（存在则覆盖）。"""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_text(sql, encoding="utf-8")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """指向尚不存在的多级父目录下的测试数据库文件。"""
    return tmp_path / "data" / "nested" / "test.db"


@pytest.fixture
def conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    """连接测试库并在测试结束时关闭。"""
    connection = connect(db_path)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def only_0001_dir(tmp_path: Path) -> Path:
    """只包含 0001_init 的隔离迁移目录。

    默认注册表会随后续迁移（0002、0003…）增长；依赖“只有 0001”的用例改用本目录，
    把 0001 的 up/down 复制进 ``tmp_path``，不读取其他迁移、不削弱原有断言。
    """
    mig_dir = tmp_path / "only_0001_migrations"
    mig_dir.mkdir()
    for filename in ("0001_init.up.sql", "0001_init.down.sql"):
        shutil.copyfile(MIGRATIONS_DIR / filename, mig_dir / filename)
    return mig_dir


# ---------------------------------------------------------------------------
# 连接工厂：父目录、WAL、外键、忙等待、Row 工厂
# ---------------------------------------------------------------------------


def test_connect_configures_connection(db_path: Path, conn: sqlite3.Connection) -> None:
    assert isinstance(conn, sqlite3.Connection)
    assert db_path.parent.is_dir()
    assert db_path.is_file()
    assert _pragma(conn, "journal_mode") == "wal"
    assert _pragma(conn, "foreign_keys") == 1
    assert _pragma(conn, "busy_timeout") == 5000
    assert conn.row_factory is sqlite3.Row
    assert conn.isolation_level is None
    assert conn.in_transaction is False


def test_connect_creates_missing_parent_directories(tmp_path: Path) -> None:
    db_file = tmp_path / "a" / "b" / "created.db"
    assert not db_file.parent.exists()

    connection = connect(db_file)
    try:
        assert db_file.parent.is_dir()
        assert db_file.is_file()
        assert _pragma(connection, "journal_mode") == "wal"
    finally:
        connection.close()


def test_connect_memory_database() -> None:
    connection = connect(":memory:")
    try:
        assert _pragma(connection, "journal_mode") == "memory"
        assert _pragma(connection, "foreign_keys") == 1
        assert _pragma(connection, "busy_timeout") == 5000
        assert connection.row_factory is sqlite3.Row
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# 迁移注册表读取
# ---------------------------------------------------------------------------


def test_load_migrations_default_registry() -> None:
    migrations = load_migrations()
    assert migrations == load_migrations(MIGRATIONS_DIR)
    assert MIGRATIONS_DIR.is_dir()
    assert any(item.version == 1 and item.name == "0001_init" for item in migrations)
    first = next(item for item in migrations if item.version == 1)
    assert "CREATE TABLE app_meta" in first.up_sql
    assert "DROP TABLE IF EXISTS app_meta" in first.down_sql


def test_load_migrations_sorts_by_version_and_ignores_other_files(tmp_path: Path) -> None:
    mig_dir = tmp_path / "registry"
    _write_migration(
        mig_dir,
        "0010_second.up.sql",
        "CREATE TABLE second_table (id INTEGER PRIMARY KEY);\n",
    )
    _write_migration(mig_dir, "0010_second.down.sql", "DROP TABLE second_table;\n")
    _write_migration(
        mig_dir,
        "0002_first.up.sql",
        "CREATE TABLE first_table (id INTEGER PRIMARY KEY);\n",
    )
    _write_migration(mig_dir, "0002_first.down.sql", "DROP TABLE first_table;\n")
    _write_migration(mig_dir, "README.md", "这个文件不是迁移，应被忽略。\n")

    migrations = load_migrations(mig_dir)
    assert [item.version for item in migrations] == [2, 10]
    assert [item.name for item in migrations] == ["0002_first", "0010_second"]


def test_load_migrations_rejects_missing_pair(tmp_path: Path) -> None:
    mig_dir = tmp_path / "broken_registry"
    _write_migration(
        mig_dir, "0001_lonely.up.sql", "CREATE TABLE lonely (id INTEGER PRIMARY KEY);\n"
    )
    with pytest.raises(MigrationError, match="缺少 down"):
        load_migrations(mig_dir)


def test_load_migrations_rejects_name_mismatch(tmp_path: Path) -> None:
    mig_dir = tmp_path / "mismatch_registry"
    _write_migration(mig_dir, "0001_alpha.up.sql", "CREATE TABLE alpha (id INTEGER);\n")
    _write_migration(mig_dir, "0001_beta.down.sql", "DROP TABLE IF EXISTS alpha;\n")
    with pytest.raises(MigrationError, match="名称不一致"):
        load_migrations(mig_dir)


# ---------------------------------------------------------------------------
# 迁移应用、幂等、回滚再应用
# ---------------------------------------------------------------------------


def test_apply_migrations_creates_app_meta_and_record(
    conn: sqlite3.Connection, only_0001_dir: Path
) -> None:
    assert apply_migrations(conn, migrations_dir=only_0001_dir) == [1]

    assert {"app_meta", "schema_migrations"} <= _table_names(conn)
    rows = conn.execute("SELECT version, name, applied_at FROM schema_migrations").fetchall()
    assert len(rows) == 1
    assert rows[0]["version"] == 1
    assert rows[0]["name"] == "0001_init"
    applied_at = datetime.fromisoformat(rows[0]["applied_at"])
    assert applied_at.utcoffset() == timedelta(0)

    conn.execute(
        "INSERT INTO app_meta (key, value) VALUES (?, ?)",
        ("phase", "D1-03"),
    )
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", ("phase",)).fetchone()
    assert row is not None
    assert row["value"] == "D1-03"
    assert conn.in_transaction is False


def test_apply_migrations_is_idempotent(conn: sqlite3.Connection, only_0001_dir: Path) -> None:
    assert apply_migrations(conn, migrations_dir=only_0001_dir) == [1]
    first_applied_at = conn.execute("SELECT applied_at FROM schema_migrations").fetchone()[0]

    assert apply_migrations(conn, migrations_dir=only_0001_dir) == []
    assert apply_migrations(conn, migrations_dir=only_0001_dir) == []

    rows = conn.execute("SELECT version, name, applied_at FROM schema_migrations").fetchall()
    assert len(rows) == 1
    assert rows[0]["version"] == 1
    assert rows[0]["name"] == "0001_init"
    assert rows[0]["applied_at"] == first_applied_at


def test_rollback_last_drops_table_and_allows_reapply(
    conn: sqlite3.Connection, only_0001_dir: Path
) -> None:
    assert apply_migrations(conn, migrations_dir=only_0001_dir) == [1]

    assert rollback_last(conn, migrations_dir=only_0001_dir) == 1
    assert "app_meta" not in _table_names(conn)
    assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0

    assert rollback_last(conn, migrations_dir=only_0001_dir) is None
    assert conn.in_transaction is False

    assert apply_migrations(conn, migrations_dir=only_0001_dir) == [1]
    assert "app_meta" in _table_names(conn)
    assert rollback_last(conn, migrations_dir=only_0001_dir) == 1
    assert "app_meta" not in _table_names(conn)
    assert conn.in_transaction is False


def test_rollback_last_returns_none_when_nothing_applied(
    conn: sqlite3.Connection,
    only_0001_dir: Path,
) -> None:
    assert rollback_last(conn, migrations_dir=only_0001_dir) is None
    assert _table_names(conn) == set()

    assert apply_migrations(conn, migrations_dir=only_0001_dir) == [1]
    assert rollback_last(conn, migrations_dir=only_0001_dir) == 1
    assert rollback_last(conn, migrations_dir=only_0001_dir) is None


# ---------------------------------------------------------------------------
# 外键约束（临时表只存在于测试库里，不写入迁移脚本）
# ---------------------------------------------------------------------------


def test_foreign_key_constraints_are_enforced(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
    conn.execute(
        "CREATE TABLE child ("
        "id INTEGER PRIMARY KEY, "
        "parent_id INTEGER NOT NULL REFERENCES parent(id)"
        ")"
    )
    conn.execute("INSERT INTO parent (id) VALUES (?)", (1,))
    conn.execute("INSERT INTO child (id, parent_id) VALUES (?, ?)", (10, 1))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO child (id, parent_id) VALUES (?, ?)", (11, 999))

    assert conn.execute("SELECT COUNT(*) FROM child").fetchone()[0] == 1
    assert conn.in_transaction is False


# ---------------------------------------------------------------------------
# 迁移失败与回滚失败的原子性
# ---------------------------------------------------------------------------


def test_failed_migration_rolls_back_ddl_and_record(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    mig_dir = tmp_path / "custom_migrations"
    _write_migration(
        mig_dir,
        "0001_good.up.sql",
        "CREATE TABLE good_table (id INTEGER PRIMARY KEY);\n",
    )
    _write_migration(mig_dir, "0001_good.down.sql", "DROP TABLE good_table;\n")
    _write_migration(
        mig_dir,
        "0002_broken.up.sql",
        "CREATE TABLE half_table (id INTEGER PRIMARY KEY);\n"
        "INSERT INTO missing_table (id) VALUES (1);\n",
    )
    _write_migration(mig_dir, "0002_broken.down.sql", "DROP TABLE IF EXISTS half_table;\n")

    with pytest.raises(MigrationError, match="0002_broken") as excinfo:
        apply_migrations(conn, migrations_dir=mig_dir)

    assert isinstance(excinfo.value.__cause__, sqlite3.Error)
    assert conn.in_transaction is False
    tables = _table_names(conn)
    assert "good_table" in tables
    assert "half_table" not in tables
    rows = conn.execute("SELECT version, name FROM schema_migrations ORDER BY version").fetchall()
    assert [(row["version"], row["name"]) for row in rows] == [(1, "0001_good")]

    # 修复坏的迁移文件后，可以继续应用该版本。
    _write_migration(
        mig_dir,
        "0002_broken.up.sql",
        "CREATE TABLE half_table (id INTEGER PRIMARY KEY);\n"
        "INSERT INTO half_table (id) VALUES (1);\n",
    )
    assert apply_migrations(conn, migrations_dir=mig_dir) == [2]
    assert {"good_table", "half_table"} <= _table_names(conn)
    assert conn.execute("SELECT COUNT(*) FROM half_table").fetchone()[0] == 1


def test_failed_rollback_restores_table_and_record(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    mig_dir = tmp_path / "rollback_migrations"
    _write_migration(
        mig_dir,
        "0001_guard.up.sql",
        "CREATE TABLE guarded (id INTEGER PRIMARY KEY);\n",
    )
    _write_migration(
        mig_dir,
        "0001_guard.down.sql",
        "DROP TABLE guarded;\nINSERT INTO missing_table (id) VALUES (1);\n",
    )
    assert apply_migrations(conn, migrations_dir=mig_dir) == [1]

    with pytest.raises(MigrationError, match="0001_guard") as excinfo:
        rollback_last(conn, migrations_dir=mig_dir)

    assert isinstance(excinfo.value.__cause__, sqlite3.Error)
    assert conn.in_transaction is False
    assert "guarded" in _table_names(conn)
    rows = conn.execute("SELECT version, name FROM schema_migrations").fetchall()
    assert [(row["version"], row["name"]) for row in rows] == [(1, "0001_guard")]

    _write_migration(mig_dir, "0001_guard.down.sql", "DROP TABLE guarded;\n")
    assert rollback_last(conn, migrations_dir=mig_dir) == 1
    assert "guarded" not in _table_names(conn)
    assert rollback_last(conn, migrations_dir=mig_dir) is None


def test_injected_migrations_apply_and_rollback(conn: sqlite3.Connection) -> None:
    migration = Migration(
        version=7,
        name="0007_inline",
        up_sql="CREATE TABLE inline_table (\n    id INTEGER PRIMARY KEY\n);\n",
        down_sql="DROP TABLE inline_table;\n",
    )
    assert apply_migrations(conn, migrations=[migration]) == [7]
    assert "inline_table" in _table_names(conn)
    assert apply_migrations(conn, migrations=[migration]) == []
    assert rollback_last(conn, migrations=[migration]) == 7
    assert "inline_table" not in _table_names(conn)


def test_migration_script_cannot_commit_midway(conn: sqlite3.Connection) -> None:
    bad = Migration(
        version=2,
        name="0002_txn",
        up_sql="CREATE TABLE txn_probe (id INTEGER PRIMARY KEY);\nCOMMIT;\n",
        down_sql="DROP TABLE IF EXISTS txn_probe;\n",
    )
    with pytest.raises(MigrationError, match="事务控制语句"):
        apply_migrations(conn, migrations=[bad])

    assert conn.in_transaction is False
    assert "txn_probe" not in _table_names(conn)
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    assert rows == []


def test_apply_migrations_rejects_open_caller_transaction(
    conn: sqlite3.Connection,
    only_0001_dir: Path,
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(MigrationError, match="未结束的事务"):
            apply_migrations(conn, migrations_dir=only_0001_dir)
        assert conn.in_transaction is True
    finally:
        conn.execute("ROLLBACK")
    assert apply_migrations(conn, migrations_dir=only_0001_dir) == [1]
