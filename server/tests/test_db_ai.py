"""AI 表骨架迁移 ``0003_ai_skeleton`` 的离线测试。

只使用 ``tmp_path`` 下的临时数据库与隔离迁移目录（只含 ``0001_init`` 与
``0003_ai_skeleton`` 的 up/down），不依赖并行中的 ``0002_business_core``，
也不在仓库中留下任何 ``*.db`` / ``-wal`` / ``-shm`` 文件。每个测试结束都会
关闭自己打开的连接。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.db import MIGRATIONS_DIR, apply_migrations, connect, rollback_last

AI_TABLES: tuple[str, ...] = (
    "ai_providers",
    "ai_model_routes",
    "prompt_templates",
    "prompt_versions",
    "memory_settings",
    "memories",
    "ai_baselines",
    "ai_usage_logs",
)
FTS_TABLE = "memories_fts"
FTS_TRIGGERS: tuple[str, ...] = ("memories_ai", "memories_ad", "memories_au")
ISOLATED_FILES: tuple[str, ...] = (
    "0001_init.up.sql",
    "0001_init.down.sql",
    "0003_ai_skeleton.up.sql",
    "0003_ai_skeleton.down.sql",
)
EXPECTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "ai_providers": (
        "id",
        "scope",
        "name",
        "kind",
        "base_url",
        "api_key_ref",
        "api_key_masked",
        "default_model",
        "models",
        "timeout_s",
        "max_retries",
        "concurrency",
        "stream",
        "proxy",
        "egress_allowlist",
        "enabled",
        "created_at",
        "updated_at",
    ),
    "ai_model_routes": ("task", "provider_id", "model", "params", "enabled", "updated_at"),
    "prompt_templates": (
        "id",
        "task",
        "name",
        "variables",
        "active_version",
        "created_at",
        "updated_at",
    ),
    "prompt_versions": (
        "id",
        "template_id",
        "version",
        "template",
        "status",
        "changelog",
        "created_by",
        "created_at",
        "published_at",
    ),
    "memory_settings": (
        "id",
        "enabled",
        "provider",
        "auto_extract",
        "require_confirmation",
        "retention_days",
        "max_items",
        "top_k",
        "inject_token_budget",
        "vector_enabled",
        "embedding_provider_id",
        "sensitive_filter",
        "updated_at",
    ),
    "memories": (
        "id",
        "owner_account_id",
        "scope",
        "type",
        "content",
        "source",
        "confidence",
        "status",
        "created_at",
        "updated_at",
        "expires_at",
        "embedding",
    ),
    "ai_baselines": (
        "version",
        "schema_version",
        "published_at",
        "min_client_version",
        "min_server_version",
        "prompts",
        "seed_memories",
        "routes",
        "safety_rules",
        "eval_cases",
        "tool_policy",
        "signature",
        "is_builtin",
        "loaded_at",
    ),
    "ai_usage_logs": (
        "id",
        "account_id",
        "task",
        "provider_id",
        "model",
        "prompt_version",
        "baseline_version",
        "tokens_in",
        "tokens_out",
        "latency_ms",
        "status",
        "error_code",
        "created_at",
    ),
}
EXPECTED_INDEXES: tuple[str, ...] = (
    "idx_prompt_templates_task",
    "idx_prompt_versions_template",
    "idx_memories_owner_scope",
    "idx_memories_status",
    "idx_ai_usage_logs_created_at",
    "idx_ai_usage_logs_task",
)
TEXT_PRIMARY_KEY_COLUMNS: dict[str, str] = {
    "ai_providers": "id",
    "ai_model_routes": "task",
    "prompt_templates": "id",
    "prompt_versions": "id",
    "memories": "id",
    "ai_baselines": "version",
    "ai_usage_logs": "id",
}
# (表名, 前置种子, 合法主键插入 SQL, NULL 主键插入 SQL)；memory_settings.id 为 INTEGER PRIMARY KEY。
TEXT_PRIMARY_KEY_CASES: tuple[tuple[str, str | None, str, str], ...] = (
    (
        "ai_providers",
        None,
        "INSERT INTO ai_providers (id, name, base_url, api_key_ref, default_model) "
        "VALUES ('aip_pk', 'n', 'https://example.invalid/v1', 'env:REF', 'REPLACE_ME')",
        "INSERT INTO ai_providers (id, name, base_url, api_key_ref, default_model) "
        "VALUES (NULL, 'n', 'https://example.invalid/v1', 'env:REF', 'REPLACE_ME')",
    ),
    (
        "ai_model_routes",
        "provider",
        "INSERT INTO ai_model_routes (task, provider_id, model) "
        "VALUES ('assistant_chat', 'aip_1', 'REPLACE_ME')",
        "INSERT INTO ai_model_routes (task, provider_id, model) "
        "VALUES (NULL, 'aip_1', 'REPLACE_ME')",
    ),
    (
        "prompt_templates",
        None,
        "INSERT INTO prompt_templates (id, task, name) "
        "VALUES ('pt_pk', 'assistant_chat', '模板PK测试')",
        "INSERT INTO prompt_templates (id, task, name) "
        "VALUES (NULL, 'assistant_chat', '模板PK测试')",
    ),
    (
        "prompt_versions",
        "template",
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES ('pv_pk', 'pt_1', 1, '正文', 'draft', 'PK 测试', 'acc_x')",
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES (NULL, 'pt_1', 1, '正文', 'draft', 'PK 测试', 'acc_x')",
    ),
    (
        "memories",
        None,
        "INSERT INTO memories (id, owner_account_id, scope, type, content, source) "
        "VALUES ('mem_pk', 'acc_1', 'account', 'weak_point', '合法内容', 'user')",
        "INSERT INTO memories (id, owner_account_id, scope, type, content, source) "
        "VALUES (NULL, 'acc_1', 'account', 'weak_point', '合法内容', 'user')",
    ),
    (
        "ai_baselines",
        None,
        "INSERT INTO ai_baselines (version, min_client_version, min_server_version) "
        "VALUES ('ai-baseline-v1.0.0', '0.1.0', '0.1.0')",
        "INSERT INTO ai_baselines (version, min_client_version, min_server_version) "
        "VALUES (NULL, '0.1.0', '0.1.0')",
    ),
    (
        "ai_usage_logs",
        None,
        "INSERT INTO ai_usage_logs (id, task, status) VALUES ('ul_pk', 'assistant_chat', 'ok')",
        "INSERT INTO ai_usage_logs (id, task, status) VALUES (NULL, 'assistant_chat', 'ok')",
    ),
)

# ---------------------------------------------------------------------------
# fixture：隔离迁移目录与临时库连接
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_migrations(tmp_path: Path) -> Path:
    """把 0001 与 0003 的 up/down 复制进 tmp_path 隔离目录，避免依赖 0002。"""
    directory = tmp_path / "isolated_migrations"
    directory.mkdir()
    for filename in ISOLATED_FILES:
        source = MIGRATIONS_DIR / filename
        assert source.is_file(), f"缺少迁移文件: {source.name}"
        (directory / filename).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return directory


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """每个测试独立的临时库连接；测试结束时关闭。"""
    connection = connect(tmp_path / "ai_skeleton.db")
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def db(conn: sqlite3.Connection, isolated_migrations: Path) -> sqlite3.Connection:
    """已应用 0001_init 与 0003_ai_skeleton 的连接。"""
    assert apply_migrations(conn, migrations_dir=isolated_migrations) == [1, 3]
    return conn


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def _trigger_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()
    return {row[0] for row in rows}


def _index_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
    return {row[0] for row in rows}


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"]: row for row in rows}


def _assert_utc_timestamp(value: object) -> None:
    assert isinstance(value, str)
    assert value
    parsed = datetime.fromisoformat(value)
    assert parsed.utcoffset() == timedelta(0)


def _foreign_key_violations(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("PRAGMA foreign_key_check").fetchall()


def _assert_integrity_error(conn: sqlite3.Connection, sql: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


def _fts_hits(conn: sqlite3.Connection, term: str) -> list[int]:
    rows = conn.execute(
        "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ? ORDER BY rowid", (term,)
    ).fetchall()
    return [int(row[0]) for row in rows]


def _fts_row_count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM memories_fts").fetchone()[0])


def _assert_fts_integrity(conn: sqlite3.Connection) -> None:
    """FTS5 内置一致性检查：外部内容表模式下同时核对索引与 memories 是否一致。"""
    conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('integrity-check')")


def _seed_provider(conn: sqlite3.Connection, provider_id: str = "aip_1") -> None:
    conn.execute(
        "INSERT INTO ai_providers (id, name, base_url, api_key_ref, default_model) "
        "VALUES (?, ?, ?, ?, ?)",
        (provider_id, "test-provider", "https://example.invalid/v1", "env:Q1_AI_KEY", "REPLACE_ME"),
    )


def _seed_template(
    conn: sqlite3.Connection,
    *,
    template_id: str = "pt_1",
    task: str = "assistant_chat",
    name: str = "模板一",
) -> None:
    conn.execute(
        "INSERT INTO prompt_templates (id, task, name) VALUES (?, ?, ?)",
        (template_id, task, name),
    )


def _seed_version(
    conn: sqlite3.Connection,
    *,
    version_id: str = "pv_1",
    template_id: str = "pt_1",
    version: int = 1,
    status: str = "draft",
) -> None:
    conn.execute(
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            version_id,
            template_id,
            version,
            "你是问派蒙。{{context}}",
            status,
            "初始版本",
            "acc_0003",
        ),
    )


def _seed_memory(
    conn: sqlite3.Connection,
    memory_id: str,
    *,
    owner_account_id: str | None = "acc_0003",
    scope: str = "account",
    memory_type: str = "weak_point",
    content: str = "平面向量与数乘",
    source: str = "user",
) -> None:
    conn.execute(
        "INSERT INTO memories "
        "(id, owner_account_id, scope, type, content, source) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (memory_id, owner_account_id, scope, memory_type, content, source),
    )


def _seed_minimal_rows(conn: sqlite3.Connection) -> None:
    """为依赖既有行的 CHECK / 外键测试准备一组互相合法引用的最小行。"""
    _seed_provider(conn)
    conn.execute(
        "INSERT INTO ai_model_routes (task, provider_id, model) VALUES (?, ?, ?)",
        ("assistant_chat", "aip_1", "REPLACE_ME"),
    )
    _seed_template(conn)
    _seed_version(conn)
    _seed_memory(conn, "mem_1")
    conn.execute(
        "INSERT INTO ai_baselines (version, min_client_version, min_server_version) "
        "VALUES (?, ?, ?)",
        ("ai-baseline-v1.0.0", "0.1.0", "0.1.0"),
    )
    conn.execute(
        "INSERT INTO ai_usage_logs (id, account_id, task, provider_id, status) "
        "VALUES (?, ?, ?, ?, ?)",
        ("ul_1", "acc_0003", "assistant_chat", "aip_1", "ok"),
    )


def _prepare_pk_case(conn: sqlite3.Connection, seed_kind: str | None) -> None:
    """为主键回归用例准备前置父行：路由需要 provider，版本需要模板。"""
    if seed_kind == "provider":
        _seed_provider(conn)
    elif seed_kind == "template":
        _seed_template(conn)
    else:
        assert seed_kind is None


# ---------------------------------------------------------------------------
# up：表、虚表、触发器、列、索引与幂等
# ---------------------------------------------------------------------------


def test_up_creates_tables_fts_triggers_and_records(
    db: sqlite3.Connection, isolated_migrations: Path
) -> None:
    tables = _table_names(db)
    assert set(AI_TABLES) <= tables
    assert FTS_TABLE in tables

    trigger_rows = db.execute(
        "SELECT name, tbl_name FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
    ).fetchall()
    assert [(row["name"], row["tbl_name"]) for row in trigger_rows] == [
        ("memories_ad", "memories"),
        ("memories_ai", "memories"),
        ("memories_au", "memories"),
    ]

    records = db.execute("SELECT version, name FROM schema_migrations ORDER BY version").fetchall()
    assert [(row["version"], row["name"]) for row in records] == [
        (1, "0001_init"),
        (3, "0003_ai_skeleton"),
    ]
    assert _foreign_key_violations(db) == []
    assert db.in_transaction is False

    # 重复 apply 幂等：返回空列表，记录不变。
    first_records = [tuple(row) for row in records]
    assert apply_migrations(db, migrations_dir=isolated_migrations) == []
    assert apply_migrations(db, migrations_dir=isolated_migrations) == []
    again = db.execute("SELECT version, name FROM schema_migrations ORDER BY version").fetchall()
    assert [tuple(row) for row in again] == first_records
    assert db.in_transaction is False


def test_up_creates_expected_columns_for_each_ai_table(db: sqlite3.Connection) -> None:
    for table, expected in EXPECTED_COLUMNS.items():
        actual = tuple(_columns(db, table))
        assert actual == expected, f"{table} 列与任务卡 D2-02 表清单不一致"
    fts_columns = tuple(_columns(db, FTS_TABLE))
    assert fts_columns == ("content", "type", "source")


def test_ai_text_primary_keys_are_not_null(db: sqlite3.Connection) -> None:
    for table, column in TEXT_PRIMARY_KEY_COLUMNS.items():
        info = _columns(db, table)[column]
        assert info["pk"] == 1, f"{table}.{column} 应为 PRIMARY KEY"
        assert info["notnull"] == 1, f"{table}.{column} 应显式 NOT NULL（禁止 NULL 主键）"
        assert info["type"] == "TEXT"
    # memory_settings.id 是 INTEGER PRIMARY KEY（rowid 别名），不属于上面 7 个 TEXT 主键。
    settings_id = _columns(db, "memory_settings")["id"]
    assert settings_id["pk"] == 1
    assert settings_id["type"] == "INTEGER"


def test_up_creates_expected_indexes_and_fts_options(db: sqlite3.Connection) -> None:
    assert set(EXPECTED_INDEXES) <= _index_names(db)

    owner_scope = [
        row["name"] for row in db.execute("PRAGMA index_info(idx_memories_owner_scope)").fetchall()
    ]
    assert owner_scope == ["owner_account_id", "scope", "status"]

    fts_sql = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (FTS_TABLE,)
    ).fetchone()["sql"]
    lowered = fts_sql.lower()
    assert "using fts5" in lowered
    assert "content='memories'" in fts_sql
    assert "content_rowid='rowid'" in fts_sql
    assert "tokenize='trigram'" in fts_sql


@pytest.mark.parametrize(
    ("table", "seed_kind", "_valid_sql", "null_sql"),
    TEXT_PRIMARY_KEY_CASES,
)
def test_ai_text_primary_keys_reject_null(
    db: sqlite3.Connection,
    table: str,
    seed_kind: str | None,
    _valid_sql: str,
    null_sql: str,
) -> None:
    """7 张 AI 表的 TEXT 主键必须拒绝 NULL（SQLite 默认允许 TEXT PRIMARY KEY 为 NULL）。"""
    _prepare_pk_case(db, seed_kind)
    before = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError) as excinfo:
        db.execute(null_sql)
    assert "NOT NULL constraint failed" in str(excinfo.value)
    assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == before


@pytest.mark.parametrize(
    ("table", "seed_kind", "valid_sql", "_null_sql"),
    TEXT_PRIMARY_KEY_CASES,
)
def test_ai_text_primary_keys_reject_duplicate_values(
    db: sqlite3.Connection,
    table: str,
    seed_kind: str | None,
    valid_sql: str,
    _null_sql: str,
) -> None:
    """这 7 个主键列同时验证：合法主键可插入一次，重复插入同一主键被 UNIQUE 拒绝。"""
    _prepare_pk_case(db, seed_kind)
    db.execute(valid_sql)
    count_after_first = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError) as excinfo:
        db.execute(valid_sql)
    assert "UNIQUE constraint failed" in str(excinfo.value)
    assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == count_after_first
    assert _foreign_key_violations(db) == []


# ---------------------------------------------------------------------------
# 安全红线：无明文 api_key 列；用量日志无原文/密钥列
# ---------------------------------------------------------------------------


def test_ai_providers_has_api_key_ref_but_no_plaintext_api_key_column(
    db: sqlite3.Connection,
) -> None:
    columns = _columns(db, "ai_providers")
    assert "api_key" not in columns
    assert "api_key_ref" in columns
    assert "api_key_masked" in columns
    assert columns["api_key_ref"]["notnull"] == 1
    assert columns["api_key_masked"]["notnull"] == 0
    assert columns["api_key_ref"]["type"] == "TEXT"
    assert columns["api_key_masked"]["type"] == "TEXT"

    for table in AI_TABLES:
        assert "api_key" not in _columns(db, table), f"{table} 不得含明文 api_key 列"


def test_ai_usage_logs_has_no_prompt_or_response_or_key_payload_columns(
    db: sqlite3.Connection,
) -> None:
    columns = set(_columns(db, "ai_usage_logs"))
    expected_metadata = {
        "task",
        "provider_id",
        "model",
        "prompt_version",
        "baseline_version",
        "tokens_in",
        "tokens_out",
        "latency_ms",
        "status",
        "error_code",
    }
    assert expected_metadata <= columns
    forbidden = {
        "content",
        "prompt",
        "response",
        "prompt_text",
        "response_text",
        "request",
        "request_body",
        "response_body",
        "messages",
        "completion",
        "api_key",
        "api_key_ref",
        "api_key_masked",
    }
    assert columns.isdisjoint(forbidden)


# ---------------------------------------------------------------------------
# 默认值与合法最小行
# ---------------------------------------------------------------------------


def test_memory_settings_default_row_and_single_row_constraint(db: sqlite3.Connection) -> None:
    row = db.execute("SELECT * FROM memory_settings WHERE id = 1").fetchone()
    assert row is not None
    assert db.execute("SELECT COUNT(*) FROM memory_settings").fetchone()[0] == 1
    assert row["enabled"] == 1
    assert row["provider"] == "builtin"
    assert row["auto_extract"] == 0
    assert row["require_confirmation"] == 1
    assert row["retention_days"] == 180
    assert row["max_items"] == 500
    assert row["top_k"] == 6
    assert row["inject_token_budget"] == 800
    assert row["vector_enabled"] == 0
    assert row["embedding_provider_id"] is None
    assert json.loads(row["sensitive_filter"]) == ["name", "school", "api_key", "image"]
    _assert_utc_timestamp(row["updated_at"])

    # 单行约束：id 只能为 1，且不能出现第二行。
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO memory_settings (id) VALUES (1)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO memory_settings (id) VALUES (2)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE memory_settings SET id = 2 WHERE id = 1")
    assert db.execute("SELECT COUNT(*) FROM memory_settings").fetchone()[0] == 1


def test_minimal_rows_insert_with_defaults(db: sqlite3.Connection) -> None:
    # ai_providers：只给 NOT NULL 且无默认值的业务列，其余走默认值。
    db.execute(
        "INSERT INTO ai_providers (id, name, base_url, api_key_ref, default_model) "
        "VALUES (?, ?, ?, ?, ?)",
        ("aip_min", "最小 provider", "https://example.invalid/v1", "env:Q1_AI_KEY", "REPLACE_ME"),
    )
    provider = db.execute("SELECT * FROM ai_providers WHERE id = 'aip_min'").fetchone()
    assert provider is not None
    assert provider["scope"] == "server"
    assert provider["kind"] == "openai_compatible"
    assert provider["models"] == "[]"
    assert provider["timeout_s"] == 60
    assert provider["max_retries"] == 2
    assert provider["concurrency"] == 2
    assert provider["stream"] == 1
    assert provider["proxy"] is None
    assert provider["egress_allowlist"] == "[]"
    assert provider["enabled"] == 1
    assert provider["api_key_masked"] is None
    _assert_utc_timestamp(provider["created_at"])
    _assert_utc_timestamp(provider["updated_at"])

    # ai_model_routes
    db.execute(
        "INSERT INTO ai_model_routes (task, provider_id, model) VALUES (?, ?, ?)",
        ("assistant_chat", "aip_min", "REPLACE_ME"),
    )
    route = db.execute("SELECT * FROM ai_model_routes WHERE task = 'assistant_chat'").fetchone()
    assert route is not None
    assert route["provider_id"] == "aip_min"
    assert route["params"] == "{}"
    assert route["enabled"] == 1
    _assert_utc_timestamp(route["updated_at"])

    # prompt_templates
    db.execute(
        "INSERT INTO prompt_templates (id, task, name) VALUES (?, ?, ?)",
        ("pt_min", "assistant_chat", "问派蒙系统提示"),
    )
    template = db.execute("SELECT * FROM prompt_templates WHERE id = 'pt_min'").fetchone()
    assert template is not None
    assert template["variables"] == "[]"
    assert template["active_version"] is None
    _assert_utc_timestamp(template["created_at"])
    _assert_utc_timestamp(template["updated_at"])

    # prompt_versions：created_by 无跨迁移外键，隔离库里没有 users 表也能插入。
    db.execute(
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("pv_min", "pt_min", 1, "你是问派蒙。{{context}}", "draft", "初始版本", "acc_0003"),
    )
    version = db.execute("SELECT * FROM prompt_versions WHERE id = 'pv_min'").fetchone()
    assert version is not None
    assert version["version"] == 1
    assert version["status"] == "draft"
    assert version["published_at"] is None
    assert version["created_by"] == "acc_0003"
    _assert_utc_timestamp(version["created_at"])

    # memories：账号记忆（owner 非空）与项目级种子记忆（owner 为 NULL、source=baseline）。
    db.execute(
        "INSERT INTO memories "
        "(id, owner_account_id, scope, type, content, source) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("mem_account", "acc_0003", "account", "weak_point", "立体几何中容易混淆线面角", "user"),
    )
    memory = db.execute("SELECT * FROM memories WHERE id = 'mem_account'").fetchone()
    assert memory is not None
    assert memory["confidence"] == pytest.approx(0.8)
    assert memory["status"] == "active"
    assert memory["expires_at"] is None
    assert memory["embedding"] is None
    _assert_utc_timestamp(memory["created_at"])
    _assert_utc_timestamp(memory["updated_at"])

    db.execute(
        "INSERT INTO memories "
        "(id, owner_account_id, scope, type, content, source) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("mem_seed", None, "project", "goal", "项目级种子记忆只读", "baseline"),
    )
    seed = db.execute("SELECT rowid, * FROM memories WHERE id = 'mem_seed'").fetchone()
    assert seed is not None
    assert int(seed["rowid"]) > 0
    assert seed["owner_account_id"] is None
    assert seed["source"] == "baseline"

    # ai_baselines
    db.execute(
        "INSERT INTO ai_baselines (version, min_client_version, min_server_version) "
        "VALUES (?, ?, ?)",
        ("ai-baseline-v1.0.0", "0.1.0", "0.1.0"),
    )
    baseline = db.execute(
        "SELECT * FROM ai_baselines WHERE version = 'ai-baseline-v1.0.0'"
    ).fetchone()
    assert baseline is not None
    assert baseline["schema_version"] == "v1"
    assert baseline["min_client_version"] == "0.1.0"
    assert baseline["min_server_version"] == "0.1.0"
    for column in ("prompts", "seed_memories", "routes", "safety_rules", "eval_cases"):
        assert baseline[column] == "[]"
    assert baseline["tool_policy"] == "{}"
    assert baseline["signature"] == "REPLACE_ME"
    assert baseline["is_builtin"] == 0
    assert baseline["loaded_at"] is None
    _assert_utc_timestamp(baseline["published_at"])

    # ai_usage_logs：account_id/provider_id 可空；先验证最小行默认值。
    db.execute(
        "INSERT INTO ai_usage_logs (id, task, status) VALUES (?, ?, ?)",
        ("ul_min", "assistant_chat", "ok"),
    )
    usage = db.execute("SELECT * FROM ai_usage_logs WHERE id = 'ul_min'").fetchone()
    assert usage is not None
    assert usage["account_id"] is None
    assert usage["provider_id"] is None
    assert usage["model"] is None
    assert usage["prompt_version"] is None
    assert usage["baseline_version"] is None
    assert usage["tokens_in"] == 0
    assert usage["tokens_out"] == 0
    assert usage["latency_ms"] == 0
    assert usage["error_code"] is None
    _assert_utc_timestamp(usage["created_at"])

    # account_id 无跨迁移外键；provider_id 合法引用可用；只存元数据。
    db.execute(
        "UPDATE ai_usage_logs SET account_id = ?, provider_id = ?, model = ?, "
        "prompt_version = ?, baseline_version = ?, tokens_in = ?, tokens_out = ?, "
        "latency_ms = ?, error_code = ? WHERE id = ?",
        (
            "acc_0003",
            "aip_min",
            "REPLACE_ME",
            "pv_min",
            "ai-baseline-v1.0.0",
            12,
            34,
            56,
            None,
            "ul_min",
        ),
    )
    usage = db.execute("SELECT * FROM ai_usage_logs WHERE id = 'ul_min'").fetchone()
    assert usage is not None
    assert usage["account_id"] == "acc_0003"
    assert usage["provider_id"] == "aip_min"
    assert usage["model"] == "REPLACE_ME"
    assert usage["prompt_version"] == "pv_min"
    assert usage["baseline_version"] == "ai-baseline-v1.0.0"
    assert usage["tokens_in"] == 12
    assert usage["tokens_out"] == 34
    assert usage["latency_ms"] == 56
    assert usage["status"] == "ok"

    # 合法边界值：provider 数值范围两端与 memory confidence 两端、active_version 最小值。
    db.execute(
        "UPDATE ai_providers SET timeout_s = 1, max_retries = 0, concurrency = 1, "
        "stream = 0, enabled = 0 WHERE id = 'aip_min'"
    )
    row = db.execute(
        "SELECT timeout_s, max_retries, concurrency, stream, enabled "
        "FROM ai_providers WHERE id = 'aip_min'"
    ).fetchone()
    assert tuple(row) == (1, 0, 1, 0, 0)
    db.execute(
        "UPDATE ai_providers SET timeout_s = 600, max_retries = 10, concurrency = 64, "
        "stream = 1, enabled = 1 WHERE id = 'aip_min'"
    )
    row = db.execute(
        "SELECT timeout_s, max_retries, concurrency, stream, enabled "
        "FROM ai_providers WHERE id = 'aip_min'"
    ).fetchone()
    assert tuple(row) == (600, 10, 64, 1, 1)
    db.execute("UPDATE prompt_templates SET active_version = 1 WHERE id = 'pt_min'")
    active = db.execute(
        "SELECT active_version FROM prompt_templates WHERE id = 'pt_min'"
    ).fetchone()
    assert active[0] == 1
    for good in (0.0, 0.5, 1.0):
        db.execute("UPDATE memories SET confidence = ? WHERE id = 'mem_account'", (good,))
        value = db.execute("SELECT confidence FROM memories WHERE id = 'mem_account'").fetchone()
        assert value[0] == pytest.approx(good)

    assert _foreign_key_violations(db) == []
    assert db.in_transaction is False


# ---------------------------------------------------------------------------
# CHECK 约束
# ---------------------------------------------------------------------------


def test_check_constraints_on_providers_and_routes(db: sqlite3.Connection) -> None:
    _seed_minimal_rows(db)
    invalid_sql = (
        # ai_providers：数值范围、固定枚举、0/1、JSON 类型、非空文本
        "INSERT INTO ai_providers "
        "(id, name, base_url, api_key_ref, default_model, timeout_s) "
        "VALUES ('aip_bad_timeout', 'n', 'https://example.invalid/v1', 'env:REF', 'm', 0)",
        "UPDATE ai_providers SET scope = 'client' WHERE id = 'aip_1'",
        "UPDATE ai_providers SET kind = 'anthropic' WHERE id = 'aip_1'",
        "UPDATE ai_providers SET timeout_s = 0 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET timeout_s = 601 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET max_retries = -1 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET max_retries = 11 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET concurrency = 0 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET concurrency = 65 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET stream = 2 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET enabled = 2 WHERE id = 'aip_1'",
        "UPDATE ai_providers SET models = '{}' WHERE id = 'aip_1'",
        "UPDATE ai_providers SET egress_allowlist = '{}' WHERE id = 'aip_1'",
        "UPDATE ai_providers SET api_key_ref = '' WHERE id = 'aip_1'",
        "UPDATE ai_providers SET name = '' WHERE id = 'aip_1'",
        "UPDATE ai_providers SET base_url = '' WHERE id = 'aip_1'",
        # ai_model_routes：任务枚举 9 项之外被拒；params 必须是 JSON object；enabled 0/1
        "INSERT INTO ai_model_routes (task, provider_id, model) "
        "VALUES ('unknown', 'aip_1', 'REPLACE_ME')",
        "UPDATE ai_model_routes SET task = 'unknown' WHERE task = 'assistant_chat'",
        "UPDATE ai_model_routes SET params = '[]' WHERE task = 'assistant_chat'",
        "UPDATE ai_model_routes SET params = '[1]' WHERE task = 'assistant_chat'",
        "UPDATE ai_model_routes SET enabled = 2 WHERE task = 'assistant_chat'",
        "UPDATE ai_model_routes SET model = '' WHERE task = 'assistant_chat'",
    )
    for sql in invalid_sql:
        _assert_integrity_error(db, sql)

    # 被拒的 UPDATE 不得改动原行。
    provider = db.execute(
        "SELECT scope, kind, timeout_s, max_retries, concurrency, stream, enabled "
        "FROM ai_providers WHERE id = 'aip_1'"
    ).fetchone()
    assert tuple(provider) == ("server", "openai_compatible", 60, 2, 2, 1, 1)
    route = db.execute(
        "SELECT params, enabled, model FROM ai_model_routes WHERE task = 'assistant_chat'"
    ).fetchone()
    assert tuple(route) == ("{}", 1, "REPLACE_ME")
    assert db.execute("SELECT COUNT(*) FROM ai_model_routes").fetchone()[0] == 1


def test_check_constraints_on_prompts_memories_baselines_and_usage(
    db: sqlite3.Connection,
) -> None:
    _seed_minimal_rows(db)
    invalid_sql = (
        # prompt_templates：任务枚举、非空文本、variables 数组、active_version ≥ 1
        "UPDATE prompt_templates SET task = 'unknown' WHERE id = 'pt_1'",
        "UPDATE prompt_templates SET name = '' WHERE id = 'pt_1'",
        "UPDATE prompt_templates SET variables = '{}' WHERE id = 'pt_1'",
        "UPDATE prompt_templates SET active_version = 0 WHERE id = 'pt_1'",
        # prompt_versions：status 只有 draft|published|archived；version ≥ 1；正文非空
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES ('pv_bad_status', 'pt_1', 2, '正文', 'draft2', 'c', 'acc_x')",
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES ('pv_bad_version', 'pt_1', 0, '正文', 'draft', 'c', 'acc_x')",
        "UPDATE prompt_versions SET status = 'draft2' WHERE id = 'pv_1'",
        "UPDATE prompt_versions SET status = 'active' WHERE id = 'pv_1'",
        "UPDATE prompt_versions SET version = 0 WHERE id = 'pv_1'",
        "UPDATE prompt_versions SET template = '' WHERE id = 'pv_1'",
        "UPDATE prompt_versions SET created_by = '' WHERE id = 'pv_1'",
        # memories：scope/type/source/status 枚举
        "INSERT INTO memories (id, owner_account_id, scope, type, content, source) "
        "VALUES ('mem_bad_scope', 'acc_1', 'global', 'weak_point', '合法内容', 'user')",
        "INSERT INTO memories (id, owner_account_id, scope, type, content, source) "
        "VALUES ('mem_bad_type', 'acc_1', 'account', 'other', '合法内容', 'user')",
        "INSERT INTO memories (id, owner_account_id, scope, type, content, source) "
        "VALUES ('mem_bad_source', 'acc_1', 'account', 'weak_point', '合法内容', 'web')",
        "INSERT INTO memories "
        "(id, owner_account_id, scope, type, content, source, status) "
        "VALUES ('mem_bad_status', 'acc_1', 'account', 'weak_point', '合法内容', 'user', "
        "'deleted')",
        "UPDATE memories SET scope = 'global' WHERE id = 'mem_1'",
        "UPDATE memories SET type = 'other' WHERE id = 'mem_1'",
        "UPDATE memories SET source = 'web' WHERE id = 'mem_1'",
        "UPDATE memories SET status = 'deleted' WHERE id = 'mem_1'",
        "UPDATE memories SET confidence = 1.2 WHERE id = 'mem_1'",
        "UPDATE memories SET confidence = -0.1 WHERE id = 'mem_1'",
        "UPDATE memories SET embedding = '{}' WHERE id = 'mem_1'",
        "UPDATE memories SET content = '' WHERE id = 'mem_1'",
        "UPDATE memories SET owner_account_id = '' WHERE id = 'mem_1'",
        # ai_baselines：schema_version 固定 v1；JSON 列类型；signature 非空；is_builtin 0/1
        "UPDATE ai_baselines SET schema_version = 'v2' WHERE version = 'ai-baseline-v1.0.0'",
        "UPDATE ai_baselines SET tool_policy = '[]' WHERE version = 'ai-baseline-v1.0.0'",
        "UPDATE ai_baselines SET prompts = '{}' WHERE version = 'ai-baseline-v1.0.0'",
        "UPDATE ai_baselines SET seed_memories = '{}' WHERE version = 'ai-baseline-v1.0.0'",
        "UPDATE ai_baselines SET signature = '' WHERE version = 'ai-baseline-v1.0.0'",
        "UPDATE ai_baselines SET is_builtin = 2 WHERE version = 'ai-baseline-v1.0.0'",
        "UPDATE ai_baselines SET min_client_version = '' WHERE version = 'ai-baseline-v1.0.0'",
        # ai_usage_logs：status 只有 ok|error|degraded；task 9 项；非负整数
        "INSERT INTO ai_usage_logs (id, task, status) "
        "VALUES ('ul_bad_status', 'assistant_chat', 'bad')",
        "INSERT INTO ai_usage_logs (id, task, status, tokens_in) "
        "VALUES ('ul_bad_tokens', 'assistant_chat', 'ok', -1)",
        "UPDATE ai_usage_logs SET status = 'bad' WHERE id = 'ul_1'",
        "UPDATE ai_usage_logs SET task = 'unknown' WHERE id = 'ul_1'",
        "UPDATE ai_usage_logs SET tokens_in = -1 WHERE id = 'ul_1'",
        "UPDATE ai_usage_logs SET tokens_out = -1 WHERE id = 'ul_1'",
        "UPDATE ai_usage_logs SET latency_ms = -1 WHERE id = 'ul_1'",
    )
    for sql in invalid_sql:
        _assert_integrity_error(db, sql)

    # 非法 INSERT 未落库、非法 UPDATE 未改动原行。
    assert db.execute("SELECT COUNT(*) FROM prompt_versions").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM ai_usage_logs").fetchone()[0] == 1
    version_row = db.execute("SELECT * FROM prompt_versions WHERE id = 'pv_1'").fetchone()
    assert version_row["status"] == "draft"
    assert version_row["version"] == 1
    memory_row = db.execute("SELECT * FROM memories WHERE id = 'mem_1'").fetchone()
    assert memory_row["status"] == "active"
    assert memory_row["confidence"] == pytest.approx(0.8)
    assert memory_row["content"] == "平面向量与数乘"
    assert memory_row["embedding"] is None
    baseline_row = db.execute(
        "SELECT * FROM ai_baselines WHERE version = 'ai-baseline-v1.0.0'"
    ).fetchone()
    assert baseline_row["schema_version"] == "v1"
    assert baseline_row["signature"] == "REPLACE_ME"
    assert baseline_row["tool_policy"] == "{}"
    usage_row = db.execute("SELECT * FROM ai_usage_logs WHERE id = 'ul_1'").fetchone()
    assert usage_row["tokens_in"] == 0
    assert usage_row["tokens_out"] == 0
    assert usage_row["latency_ms"] == 0
    assert usage_row["status"] == "ok"


def test_memories_scope_and_owner_conditional_constraint(db: sqlite3.Connection) -> None:
    valid = (
        ("mem_project", None, "project", "goal", "项目级种子记忆只读", "baseline"),
        ("mem_account", "acc_0003", "account", "weak_point", "账号级薄弱点记忆", "user"),
        ("mem_session", "acc_0003", "session", "session_summary", "会话级摘要记忆", "ai_extracted"),
        ("mem_imported", "acc_0003", "account", "fact", "导入的账号记忆", "imported"),
    )
    for memory_id, owner, scope, memory_type, content, source in valid:
        _seed_memory(
            db,
            memory_id,
            owner_account_id=owner,
            scope=scope,
            memory_type=memory_type,
            content=content,
            source=source,
        )
    assert db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == len(valid)

    invalid = (
        # project 必须 source='baseline' 且 owner 为 NULL
        ("mem_bad_p_user", None, "project", "goal", "非法组合", "user"),
        ("mem_bad_p_ai", None, "project", "goal", "非法组合", "ai_extracted"),
        ("mem_bad_p_imported", None, "project", "goal", "非法组合", "imported"),
        ("mem_bad_p_owner", "acc_0003", "project", "goal", "非法组合", "baseline"),
        ("mem_bad_p_both", "acc_0003", "project", "goal", "非法组合", "user"),
        # account/session 必须有 owner，空字符串也视为无主
        ("mem_bad_account", None, "account", "preference", "非法组合", "user"),
        ("mem_bad_session", None, "session", "preference", "非法组合", "imported"),
        ("mem_bad_empty_owner", "", "account", "preference", "非法组合", "user"),
    )
    for memory_id, owner, scope, memory_type, content, source in invalid:
        with pytest.raises(sqlite3.IntegrityError):
            _seed_memory(
                db,
                memory_id,
                owner_account_id=owner,
                scope=scope,
                memory_type=memory_type,
                content=content,
                source=source,
            )
    assert db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == len(valid)

    # UPDATE 路径同样受条件约束保护，且原行保持不变。
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE memories SET scope = 'project' WHERE id = 'mem_account'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE memories SET owner_account_id = NULL WHERE id = 'mem_account'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE memories SET source = 'user' WHERE id = 'mem_project'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE memories SET owner_account_id = 'acc_0003' WHERE id = 'mem_project'")
    assert db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == len(valid)
    project_row = db.execute(
        "SELECT scope, source, owner_account_id FROM memories WHERE id = 'mem_project'"
    ).fetchone()
    assert tuple(project_row) == ("project", "baseline", None)
    account_row = db.execute(
        "SELECT scope, owner_account_id FROM memories WHERE id = 'mem_account'"
    ).fetchone()
    assert tuple(account_row) == ("account", "acc_0003")


# ---------------------------------------------------------------------------
# 外键定义、引用完整性、级联与删除动作
# ---------------------------------------------------------------------------


def test_foreign_key_definitions_and_no_cross_migration_references(
    db: sqlite3.Connection,
) -> None:
    def foreign_keys(table: str) -> list[tuple[str, str, str, str, str]]:
        rows = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        return [
            (row["table"], row["from"], row["to"], row["on_update"], row["on_delete"])
            for row in rows
        ]

    assert foreign_keys("ai_providers") == []
    assert foreign_keys("ai_model_routes") == [
        ("ai_providers", "provider_id", "id", "NO ACTION", "NO ACTION")
    ]
    assert foreign_keys("prompt_templates") == []
    assert foreign_keys("prompt_versions") == [
        ("prompt_templates", "template_id", "id", "NO ACTION", "CASCADE")
    ]
    assert foreign_keys("memory_settings") == [
        ("ai_providers", "embedding_provider_id", "id", "NO ACTION", "NO ACTION")
    ]
    assert foreign_keys("ai_baselines") == []
    assert foreign_keys("ai_usage_logs") == [
        ("ai_providers", "provider_id", "id", "NO ACTION", "SET NULL")
    ]
    # memories.owner_account_id / ai_usage_logs.account_id / prompt_versions.created_by
    # 都不加 REFERENCES users(id)：memories 表本身没有外键，且隔离库中不存在 users 表。
    assert foreign_keys("memories") == []
    assert "users" not in _table_names(db)


def test_foreign_keys_reject_missing_parent_rows(db: sqlite3.Connection) -> None:
    _seed_provider(db)
    _seed_template(db)
    bad_sql = (
        "INSERT INTO ai_model_routes (task, provider_id, model) "
        "VALUES ('ocr', 'aip_missing', 'REPLACE_ME')",
        "UPDATE memory_settings SET embedding_provider_id = 'aip_missing' WHERE id = 1",
        "INSERT INTO ai_usage_logs (id, task, status, provider_id) "
        "VALUES ('ul_bad_fk', 'ocr', 'ok', 'aip_missing')",
        "INSERT INTO prompt_versions "
        "(id, template_id, version, template, status, changelog, created_by) "
        "VALUES ('pv_bad_fk', 'pt_missing', 1, '正文', 'draft', 'c', 'acc_x')",
    )
    for sql in bad_sql:
        _assert_integrity_error(db, sql)

    assert db.execute("SELECT COUNT(*) FROM ai_model_routes").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM ai_usage_logs").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM prompt_versions").fetchone()[0] == 0
    embedding = db.execute("SELECT embedding_provider_id FROM memory_settings WHERE id = 1")
    assert embedding.fetchone()[0] is None
    assert _foreign_key_violations(db) == []


def test_deleting_prompt_template_cascades_to_its_versions(db: sqlite3.Connection) -> None:
    _seed_template(db, template_id="pt_cascade", name="级联模板")
    _seed_version(db, version_id="pv_c1", template_id="pt_cascade", version=1, status="published")
    _seed_version(db, version_id="pv_c2", template_id="pt_cascade", version=2, status="draft")
    _seed_template(db, template_id="pt_keep", name="保留模板")
    _seed_version(db, version_id="pv_keep", template_id="pt_keep", version=1)

    db.execute("DELETE FROM prompt_templates WHERE id = 'pt_cascade'")
    remaining = db.execute("SELECT id FROM prompt_versions ORDER BY id").fetchall()
    assert [row[0] for row in remaining] == ["pv_keep"]
    assert (
        db.execute("SELECT COUNT(*) FROM prompt_templates WHERE id = 'pt_cascade'").fetchone()[0]
        == 0
    )
    assert (
        db.execute("SELECT COUNT(*) FROM prompt_templates WHERE id = 'pt_keep'").fetchone()[0] == 1
    )
    assert _foreign_key_violations(db) == []


def test_provider_delete_is_restricted_by_route_and_settings_then_nulls_usage(
    db: sqlite3.Connection,
) -> None:
    _seed_provider(db, "aip_del")
    db.execute(
        "INSERT INTO ai_model_routes (task, provider_id, model) VALUES (?, ?, ?)",
        ("ocr", "aip_del", "REPLACE_ME"),
    )
    db.execute(
        "INSERT INTO ai_usage_logs (id, account_id, task, provider_id, status) "
        "VALUES (?, ?, ?, ?, ?)",
        ("ul_del", "acc_0003", "ocr", "aip_del", "ok"),
    )
    db.execute("UPDATE memory_settings SET embedding_provider_id = 'aip_del' WHERE id = 1")

    # 被 ai_model_routes 与 memory_settings 引用（默认 NO ACTION）：拒绝删除。
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM ai_providers WHERE id = 'aip_del'")

    # 删除 route 后 memory_settings 仍引用：继续拒绝。
    db.execute("DELETE FROM ai_model_routes WHERE provider_id = 'aip_del'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM ai_providers WHERE id = 'aip_del'")

    # 解除 memory_settings 引用后删除成功；ai_usage_logs.provider_id 置 NULL，日志行保留。
    db.execute("UPDATE memory_settings SET embedding_provider_id = NULL WHERE id = 1")
    db.execute("DELETE FROM ai_providers WHERE id = 'aip_del'")
    assert db.execute("SELECT COUNT(*) FROM ai_providers").fetchone()[0] == 0
    usage = db.execute("SELECT * FROM ai_usage_logs WHERE id = 'ul_del'").fetchone()
    assert usage is not None
    assert usage["provider_id"] is None
    assert usage["account_id"] == "acc_0003"
    assert usage["model"] is None
    assert usage["status"] == "ok"
    assert _foreign_key_violations(db) == []


def test_unique_constraints_reject_duplicates(db: sqlite3.Connection) -> None:
    _seed_provider(db)
    _seed_template(db, template_id="pt_u1", name="模板甲")
    _seed_version(db, version_id="pv_u1", template_id="pt_u1", version=1)
    _seed_template(db, template_id="pt_u2", task="grading", name="模板甲")
    _seed_version(db, version_id="pv_u2", template_id="pt_u2", version=1)

    # UNIQUE(task, name)：同任务同名被拒；前面已插入的“不同任务同名”成功。
    with pytest.raises(sqlite3.IntegrityError):
        _seed_template(db, template_id="pt_dup", name="模板甲")
    # UNIQUE(template_id, version)：同模板同版本被拒；不同模板同版本允许。
    with pytest.raises(sqlite3.IntegrityError):
        _seed_version(db, version_id="pv_dup", template_id="pt_u1", version=1)
    with pytest.raises(sqlite3.IntegrityError):
        _seed_version(db, version_id="pv_dup2", template_id="pt_u1", version=1, status="published")
    # ai_model_routes.task 主键重复、ai_providers.id 主键重复。
    db.execute(
        "INSERT INTO ai_model_routes (task, provider_id, model) VALUES (?, ?, ?)",
        ("ocr", "aip_1", "REPLACE_ME"),
    )
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO ai_model_routes (task, provider_id, model) VALUES (?, ?, ?)",
            ("ocr", "aip_1", "REPLACE_ME"),
        )
    with pytest.raises(sqlite3.IntegrityError):
        _seed_provider(db, "aip_1")

    assert db.execute("SELECT COUNT(*) FROM prompt_templates").fetchone()[0] == 2
    assert db.execute("SELECT COUNT(*) FROM prompt_versions").fetchone()[0] == 2
    assert db.execute("SELECT COUNT(*) FROM ai_model_routes").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM ai_providers").fetchone()[0] == 1


# ---------------------------------------------------------------------------
# FTS5（外部内容表 + trigram）同步
# ---------------------------------------------------------------------------


def test_memories_fts_tracks_insert_update_and_delete(db: sqlite3.Connection) -> None:
    db.execute(
        "INSERT INTO memories "
        "(id, owner_account_id, scope, type, content, source) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("mem_fts", "acc_fts", "account", "learning_state", "平面向量与数乘", "user"),
    )
    row = db.execute("SELECT rowid FROM memories WHERE id = 'mem_fts'").fetchone()
    assert row is not None
    rowid = int(row[0])
    assert rowid > 0

    # 插入后中文子串（3 字）命中，FTS 行数与源表一致。
    assert _fts_hits(db, "平面向") == [rowid]
    assert _fts_row_count(db) == 1
    indexed = db.execute(
        "SELECT content, type, source FROM memories_fts WHERE rowid = ?", (rowid,)
    ).fetchone()
    assert indexed is not None
    assert indexed["content"] == "平面向量与数乘"
    assert indexed["type"] == "learning_state"
    assert indexed["source"] == "user"
    _assert_fts_integrity(db)

    # 更新内容与 type/source：旧词不命中，新词命中，不残留旧索引行。
    db.execute(
        "UPDATE memories SET content = ?, type = ?, source = ?, "
        "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
        ("立体几何与空间", "fact", "ai_extracted", "mem_fts"),
    )
    assert _fts_hits(db, "平面向") == []
    assert _fts_hits(db, "立体几") == [rowid]
    assert _fts_hits(db, "数乘") == []
    assert _fts_row_count(db) == 1
    indexed = db.execute(
        "SELECT content, type, source FROM memories_fts WHERE rowid = ?", (rowid,)
    ).fetchone()
    assert indexed is not None
    assert indexed["content"] == "立体几何与空间"
    assert indexed["type"] == "fact"
    assert indexed["source"] == "ai_extracted"
    _assert_fts_integrity(db)

    # 只改非检索列也触发“先 delete old 再 insert new”，索引保持一致（不翻倍、不残留）。
    db.execute("UPDATE memories SET status = 'disabled' WHERE id = 'mem_fts'")
    assert _fts_hits(db, "立体几") == [rowid]
    assert _fts_row_count(db) == 1
    _assert_fts_integrity(db)

    # 删除后不再命中、FTS 行数归零（'delete' 写法无残留）。
    db.execute("DELETE FROM memories WHERE id = 'mem_fts'")
    assert _fts_hits(db, "立体几") == []
    assert _fts_hits(db, "平面向") == []
    assert _fts_row_count(db) == 0
    _assert_fts_integrity(db)


def test_memories_fts_covers_project_seed_and_multiple_rows(db: sqlite3.Connection) -> None:
    _seed_memory(db, "mem_a", owner_account_id="acc_1", content="平面向量与数乘")
    _seed_memory(db, "mem_b", owner_account_id="acc_1", content="平面向量的坐标表示")
    _seed_memory(
        db,
        "mem_seed_fts",
        owner_account_id=None,
        scope="project",
        memory_type="goal",
        content="项目级种子记忆只读",
        source="baseline",
    )
    rowids = {row["id"]: int(row["rowid"]) for row in db.execute("SELECT id, rowid FROM memories")}
    assert len(rowids) == 3
    assert _fts_row_count(db) == 3
    assert sorted(_fts_hits(db, "平面向")) == sorted([rowids["mem_a"], rowids["mem_b"]])
    assert _fts_hits(db, "项目级") == [rowids["mem_seed_fts"]]
    _assert_fts_integrity(db)

    # 更新其中一条：只影响该行，其余行仍分别命中；总数不残留。
    db.execute("UPDATE memories SET content = '立体几何与空间' WHERE id = 'mem_a'")
    assert _fts_hits(db, "平面向") == [rowids["mem_b"]]
    assert _fts_hits(db, "立体几") == [rowids["mem_a"]]
    assert _fts_hits(db, "项目级") == [rowids["mem_seed_fts"]]
    assert _fts_row_count(db) == 3
    _assert_fts_integrity(db)

    # 删除其中一条：其余命中与行数保持一致。
    db.execute("DELETE FROM memories WHERE id = 'mem_b'")
    assert _fts_hits(db, "平面向") == []
    assert _fts_hits(db, "立体几") == [rowids["mem_a"]]
    assert _fts_hits(db, "项目级") == [rowids["mem_seed_fts"]]
    assert _fts_row_count(db) == 2
    _assert_fts_integrity(db)

    # 删除项目级种子记忆与剩余行后索引清空。
    db.execute("DELETE FROM memories WHERE id = 'mem_seed_fts'")
    db.execute("DELETE FROM memories WHERE id = 'mem_a'")
    assert _fts_hits(db, "项目级") == []
    assert _fts_hits(db, "立体几") == []
    assert _fts_row_count(db) == 0
    _assert_fts_integrity(db)


# ---------------------------------------------------------------------------
# down：回滚、残留检查、重新 apply 往返
# ---------------------------------------------------------------------------


def test_rollback_and_reapply_roundtrip(db: sqlite3.Connection, isolated_migrations: Path) -> None:
    _seed_minimal_rows(db)
    db.execute("INSERT INTO app_meta (key, value) VALUES (?, ?)", ("phase", "D2-02"))
    assert _fts_row_count(db) == 1

    # 回滚 0003（带数据与 FTS 索引的状态下）。
    assert rollback_last(db, migrations_dir=isolated_migrations) == 3
    assert db.in_transaction is False
    tables = _table_names(db)
    assert "app_meta" in tables
    for table in AI_TABLES:
        assert table not in tables, f"回滚后仍残留表 {table}"
    assert FTS_TABLE not in tables
    assert not [name for name in tables if name.startswith("memories_fts")]
    assert _trigger_names(db) == set()
    versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations")]
    assert versions == [1]
    assert db.execute("SELECT value FROM app_meta WHERE key = 'phase'").fetchone()[0] == "D2-02"
    assert _foreign_key_violations(db) == []

    # 重新 apply：对象与默认行重建，旧数据已随表删除，触发器恢复工作。
    assert apply_migrations(db, migrations_dir=isolated_migrations) == [3]
    tables = _table_names(db)
    assert set(AI_TABLES) | {FTS_TABLE} <= tables
    assert set(FTS_TRIGGERS) <= _trigger_names(db)
    settings = db.execute("SELECT * FROM memory_settings WHERE id = 1").fetchone()
    assert settings is not None
    assert settings["provider"] == "builtin"
    assert db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM ai_providers").fetchone()[0] == 0
    assert db.execute("SELECT value FROM app_meta WHERE key = 'phase'").fetchone()[0] == "D2-02"
    records = db.execute("SELECT version, name FROM schema_migrations ORDER BY version").fetchall()
    assert [(row["version"], row["name"]) for row in records] == [
        (1, "0001_init"),
        (3, "0003_ai_skeleton"),
    ]

    _seed_memory(
        db,
        "mem_reapplied",
        owner_account_id=None,
        scope="project",
        memory_type="goal",
        content="回滚重放后的种子记忆",
        source="baseline",
    )
    assert _fts_row_count(db) == 1
    assert _fts_hits(db, "回滚重") == [
        int(db.execute("SELECT rowid FROM memories WHERE id = 'mem_reapplied'").fetchone()[0])
    ]
    _assert_fts_integrity(db)

    # 再次回滚 0003，再回滚 0001：app_meta 消失；空库再回滚返回 None。
    assert rollback_last(db, migrations_dir=isolated_migrations) == 3
    assert "app_meta" in _table_names(db)
    assert rollback_last(db, migrations_dir=isolated_migrations) == 1
    tables = _table_names(db)
    assert "app_meta" not in tables
    for table in AI_TABLES:
        assert table not in tables
    assert not [name for name in tables if name.startswith("memories_fts")]
    assert _trigger_names(db) == set()
    assert db.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0
    assert rollback_last(db, migrations_dir=isolated_migrations) is None
    assert db.in_transaction is False
    assert _foreign_key_violations(db) == []
