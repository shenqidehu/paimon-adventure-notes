"""服务端数据库骨架：SQLite 连接工厂与版本化 SQL 迁移工具。"""

from .connection import DEFAULT_BUSY_TIMEOUT_MS, MEMORY_DB, connect
from .migrations import (
    MIGRATIONS_DIR,
    SCHEMA_MIGRATIONS_TABLE,
    Migration,
    MigrationError,
    apply_migrations,
    load_migrations,
    rollback_last,
    split_sql_statements,
)

__all__ = [
    "DEFAULT_BUSY_TIMEOUT_MS",
    "MEMORY_DB",
    "MIGRATIONS_DIR",
    "SCHEMA_MIGRATIONS_TABLE",
    "Migration",
    "MigrationError",
    "apply_migrations",
    "connect",
    "load_migrations",
    "rollback_last",
    "split_sql_statements",
]
