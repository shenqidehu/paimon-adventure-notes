"""轻量 SQL 迁移工具：按版本升序应用 up 脚本，并可逐个回滚最后一个 down 脚本。

迁移注册表来自 ``migrations/`` 目录中的成对 SQL 文件：
``<版本号>_<小写标识符>.up.sql`` 与 ``<版本号>_<小写标识符>.down.sql``，
例如 ``0001_init.up.sql`` / ``0001_init.down.sql``。版本号解析为整数并按升序
执行；``schema_migrations.name`` 保存去掉扩展名的完整标识（如 ``0001_init``）。

事务约定（关键）：
``sqlite3.Connection.executescript()`` 在执行脚本前会隐式 COMMIT，DDL 与
``schema_migrations`` 记录无法保持在同一事务里，失败时可能留下半截结构。
因此本模块不调用 ``executescript()``：把 SQL 拆成单条语句逐条
``conn.execute()``，并显式使用 ``BEGIN IMMEDIATE`` / ``COMMIT`` /
``ROLLBACK``，保证单个迁移的 DDL 与记录原子提交或原子回滚。

迁移脚本书写约定：每条语句以分号结束；多行语句（如 CREATE TRIGGER）连续书写，
由 ``sqlite3.complete_statement`` 判断完整后再执行；不要在同一行写多条语句；
脚本自身不得包含 ``BEGIN`` / ``COMMIT`` 等事务控制语句。
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
SCHEMA_MIGRATIONS_TABLE = "schema_migrations"

_MIGRATION_FILE_RE = re.compile(
    r"^(?P<version>\d+)_(?P<slug>[a-z][a-z0-9_]*)\.(?P<direction>up|down)\.sql$"
)
_TXN_CONTROL_RE = re.compile(r"^(?:BEGIN|COMMIT|END|ROLLBACK|SAVEPOINT|RELEASE)\b", re.IGNORECASE)
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

_SCHEMA_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, "
    "name TEXT NOT NULL, "
    "applied_at TEXT NOT NULL"
    ")"
)


class MigrationError(RuntimeError):
    """迁移注册表非法、迁移执行失败或连接事务状态不合适时抛出。"""


@dataclass(frozen=True, slots=True)
class Migration:
    """一条成对的 SQL 迁移。

    属性:
        version: 正整数版本号（由文件名前缀解析，如 ``0001`` → ``1``）。
        name: 完整迁移标识，如 ``0001_init``；写入 ``schema_migrations.name``。
        up_sql: 升级脚本原文。
        down_sql: 回滚脚本原文。
    """

    version: int
    name: str
    up_sql: str
    down_sql: str


def _has_sql(statement: str) -> bool:
    """粗略判断语句块中是否含有可执行 SQL（忽略空白与注释行）。"""
    without_block_comments = _BLOCK_COMMENT_RE.sub("", statement)
    for line in without_block_comments.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("--"):
            return True
    return False


def split_sql_statements(sql_script: str) -> list[str]:
    """把 SQL 脚本拆成可交给 ``conn.execute()`` 逐条执行的语句列表。

    逐行累积并用 ``sqlite3.complete_statement`` 判断语句是否结束，支持多行语句
    （例如 CREATE TRIGGER … BEGIN … END）。空行与以 ``--`` 开头的纯注释行在
    语句起始处跳过；只含注释的语句块被丢弃。脚本末尾缺少结尾分号的非空内容会
    原样作为最后一条返回，交由 SQLite 报错，不静默丢弃。
    """
    statements: list[str] = []
    buffer: list[str] = []
    for raw_line in sql_script.splitlines():
        stripped = raw_line.strip()
        if not buffer and (not stripped or stripped.startswith("--")):
            continue
        buffer.append(raw_line)
        candidate = "\n".join(buffer)
        if sqlite3.complete_statement(candidate):
            if _has_sql(candidate):
                statements.append(candidate.strip())
            buffer.clear()
    remainder = "\n".join(buffer).strip()
    if remainder and _has_sql(remainder):
        statements.append(remainder)
    return statements


def _read_sql(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MigrationError(f"无法读取迁移文件 {path}: {exc}") from exc


def load_migrations(
    migrations_dir: str | os.PathLike[str] | None = None,
) -> list[Migration]:
    """扫描迁移目录，返回按版本号升序排列的成对迁移列表。

    参数:
        migrations_dir: 迁移目录；省略时使用 ``server/app/db/migrations/``。

    返回:
        按 ``version`` 升序排列的 ``Migration`` 列表；空目录返回 ``[]``。

    异常:
        ``MigrationError``：目录不存在；同一版本方向重复；某版本缺少 up 或 down；
        同一版本的 up/down 名称不一致；SQL 文件无法按 UTF-8 读取。目录中不符合
        ``<版本号>_<小写标识符>.(up|down).sql`` 的文件会被忽略。
    """
    base_dir = Path(migrations_dir) if migrations_dir is not None else MIGRATIONS_DIR
    if not base_dir.is_dir():
        raise MigrationError(f"迁移目录不存在或不是目录: {base_dir}")

    found: dict[int, dict[str, tuple[str, Path]]] = {}
    for entry in sorted(base_dir.iterdir(), key=lambda item: item.name):
        if not entry.is_file():
            continue
        match = _MIGRATION_FILE_RE.match(entry.name)
        if match is None:
            continue
        version = int(match.group("version"))
        label = f"{match.group('version')}_{match.group('slug')}"
        direction = match.group("direction")
        bucket = found.setdefault(version, {})
        if direction in bucket:
            raise MigrationError(
                f"迁移版本 {version} 存在重复的 {direction} 文件: "
                f"{bucket[direction][1].name} 与 {entry.name}"
            )
        bucket[direction] = (label, entry)

    migrations: list[Migration] = []
    for version in sorted(found):
        bucket = found[version]
        missing = sorted({"up", "down"} - set(bucket))
        if missing:
            present_label = next(iter(bucket.values()))[0]
            raise MigrationError(f"迁移 {present_label} 缺少 {', '.join(missing)} 文件")
        up_label, up_path = bucket["up"]
        down_label, down_path = bucket["down"]
        if up_label != down_label:
            raise MigrationError(
                f"迁移版本 {version} 的 up/down 名称不一致: {up_label} != {down_label}"
            )
        migrations.append(
            Migration(
                version=version,
                name=up_label,
                up_sql=_read_sql(up_path),
                down_sql=_read_sql(down_path),
            )
        )
    return migrations


def _resolve_registry(
    *,
    migrations_dir: str | os.PathLike[str] | None,
    migrations: Sequence[Migration] | None,
) -> list[Migration]:
    if migrations_dir is not None and migrations is not None:
        raise MigrationError("migrations_dir 与 migrations 不能同时传入")
    if migrations is not None:
        items = sorted(migrations, key=lambda item: item.version)
        seen: set[int] = set()
        for item in items:
            if item.version in seen:
                raise MigrationError(f"迁移版本重复: {item.version}")
            seen.add(item.version)
        return list(items)
    return load_migrations(migrations_dir)


def _ensure_no_open_transaction(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        raise MigrationError("连接存在未结束的事务；迁移会自行管理事务，请先提交或回滚调用方事务")


def _ensure_schema_migrations_table(conn: sqlite3.Connection) -> None:
    try:
        conn.execute(_SCHEMA_MIGRATIONS_DDL)
    except sqlite3.Error as exc:
        raise MigrationError(f"无法确保 {SCHEMA_MIGRATIONS_TABLE} 表存在: {exc}") from exc


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _begin_immediate(conn: sqlite3.Connection) -> None:
    _ensure_no_open_transaction(conn)
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.Error as exc:
        raise MigrationError(f"无法开启迁移事务: {exc}") from exc


def _rollback_quietly(conn: sqlite3.Connection) -> None:
    if not conn.in_transaction:
        return
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        # 仅用于清理失败迁移留下的事务，不能覆盖触发回滚的原始异常。
        return


def _execute_script(
    conn: sqlite3.Connection,
    script: str,
    migration_label: str,
    direction: str,
) -> None:
    for statement in split_sql_statements(script):
        if _TXN_CONTROL_RE.match(statement):
            raise MigrationError(
                f"迁移 {migration_label}（{direction}）"
                "不得包含 BEGIN/COMMIT/ROLLBACK 等事务控制语句"
            )
        conn.execute(statement)


def _apply_one(conn: sqlite3.Connection, migration: Migration) -> None:
    applied_at = datetime.now(UTC).isoformat(timespec="seconds")
    _begin_immediate(conn)
    try:
        _execute_script(conn, migration.up_sql, migration.name, "up")
        conn.execute(
            f"INSERT INTO {SCHEMA_MIGRATIONS_TABLE} (version, name, applied_at) VALUES (?, ?, ?)",
            (migration.version, migration.name, applied_at),
        )
        conn.execute("COMMIT")
    except sqlite3.Error as exc:
        _rollback_quietly(conn)
        raise MigrationError(f"迁移 {migration.name}（up）执行失败，已回滚: {exc}") from exc
    except MigrationError:
        _rollback_quietly(conn)
        raise


def apply_migrations(
    conn: sqlite3.Connection,
    *,
    migrations_dir: str | os.PathLike[str] | None = None,
    migrations: Sequence[Migration] | None = None,
) -> list[int]:
    """按版本升序应用尚未应用的迁移，返回本次新应用的版本号列表。

    行为:
        - ``schema_migrations`` 不存在时先创建；
        - 已记录在 ``schema_migrations`` 中的版本跳过；重复调用幂等，第二次返回
          ``[]``，已有记录及其 ``applied_at`` 不变；
        - 每个未应用迁移各自在一个 ``BEGIN IMMEDIATE`` 事务中执行：逐条执行 up
          SQL，再插入 ``schema_migrations(version, name, applied_at)`` 记录，最后提交；
        - 任一语句或记录插入失败时回滚该迁移的全部 DDL 与记录，并抛出
          ``MigrationError``（原始 ``sqlite3.Error`` 保留在 ``__cause__``）；此前
          已提交的迁移不受影响，下次调用从未成功的版本重新尝试；
        - ``applied_at`` 为 UTC ISO 8601 字符串（精确到秒，带 ``+00:00``）。

    参数:
        conn: 已打开的 ``sqlite3.Connection``；建议使用 ``app.db.connect()``。
            调用方不得持有未结束事务（``conn.in_transaction`` 须为 False）。
        migrations_dir: 自定义迁移目录；省略时用默认迁移目录。
        migrations: 直接注入 ``Migration`` 序列（测试用）；与 ``migrations_dir``
            互斥，二者同时传入抛 ``MigrationError``。

    返回:
        本次调用实际应用的版本号列表（升序）；没有新迁移时返回 ``[]``。

    异常:
        ``MigrationError``：注册表非法、连接存在未结束事务、迁移执行失败等。
    """
    registry = _resolve_registry(migrations_dir=migrations_dir, migrations=migrations)
    _ensure_no_open_transaction(conn)
    _ensure_schema_migrations_table(conn)
    applied = {
        int(row[0]) for row in conn.execute(f"SELECT version FROM {SCHEMA_MIGRATIONS_TABLE}")
    }
    newly_applied: list[int] = []
    for migration in registry:
        if migration.version in applied:
            continue
        _apply_one(conn, migration)
        applied.add(migration.version)
        newly_applied.append(migration.version)
    return newly_applied


def rollback_last(
    conn: sqlite3.Connection,
    *,
    migrations_dir: str | os.PathLike[str] | None = None,
    migrations: Sequence[Migration] | None = None,
) -> int | None:
    """回滚已应用的最后一个迁移（最大 version），返回其版本号。

    行为:
        - ``schema_migrations`` 不存在或表为空时直接返回 ``None``，不建表、不改库、
          不抛异常；
        - 取已应用的最大 version，在同一个 ``BEGIN IMMEDIATE`` 事务中执行对应迁移的
          down SQL，并删除该条 ``schema_migrations`` 记录，然后提交；
        - down 任一语句失败时回滚本次回滚动作（表与记录保持回滚前原状），抛出
          ``MigrationError``（原始 ``sqlite3.Error`` 在 ``__cause__``）；
        - 成功后返回被回滚的版本号；可重复调用逐个回滚更早版本，直到返回 ``None``；
        - 数据库记录了某个版本但注册表中缺少它（或名称不一致）时抛
          ``MigrationError``，不静默跳过。

    参数:
        conn: 已打开的 ``sqlite3.Connection``；调用方不得持有未结束事务。
        migrations_dir: 自定义迁移目录；省略时用默认迁移目录。
        migrations: 直接注入 ``Migration`` 序列（测试用）；与 ``migrations_dir`` 互斥。

    返回:
        被回滚的整数版本号；无迁移可回滚时为 ``None``。
    """
    registry = _resolve_registry(migrations_dir=migrations_dir, migrations=migrations)
    _ensure_no_open_transaction(conn)
    if not _table_exists(conn, SCHEMA_MIGRATIONS_TABLE):
        return None
    row = conn.execute(
        f"SELECT version, name FROM {SCHEMA_MIGRATIONS_TABLE} ORDER BY version DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    version = int(row[0])
    recorded_name = str(row[1])
    migration = next((item for item in registry if item.version == version), None)
    if migration is None:
        raise MigrationError(
            f"数据库记录的迁移版本 {version}（{recorded_name}）在迁移注册表中不存在，无法回滚"
        )
    if migration.name != recorded_name:
        raise MigrationError(
            f"迁移版本 {version} 名称不一致: 数据库为 {recorded_name}，注册表为 {migration.name}"
        )
    _begin_immediate(conn)
    try:
        _execute_script(conn, migration.down_sql, migration.name, "down")
        conn.execute(f"DELETE FROM {SCHEMA_MIGRATIONS_TABLE} WHERE version = ?", (version,))
        conn.execute("COMMIT")
    except sqlite3.Error as exc:
        _rollback_quietly(conn)
        raise MigrationError(f"迁移 {migration.name}（down）回滚失败，已恢复原状: {exc}") from exc
    except MigrationError:
        _rollback_quietly(conn)
        raise
    return version
