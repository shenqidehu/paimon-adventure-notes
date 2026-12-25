"""业务核心表迁移 ``0002_business_core`` 的离线测试。

所有数据库与隔离迁移目录都建在 pytest 的 ``tmp_path`` 下，不向仓库写任何
``*.db`` / ``*.db-wal`` / ``*.db-shm`` 文件；每个测试结束都会关闭自己打开的连接。
迁移目录只复制 0001 与 0002 的四个 SQL 文件，不依赖并行落盘的 0003，
也不读取默认注册表的迁移数量。
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.db import (
    MIGRATIONS_DIR,
    apply_migrations,
    connect,
    load_migrations,
    rollback_last,
    split_sql_statements,
)

# ---------------------------------------------------------------------------
# 常量：期望的表结构、枚举与占位数据
# ---------------------------------------------------------------------------

NOW = "2026-12-26T00:00:00+00:00"
EXPIRES_AT = "2026-12-27T00:00:00+00:00"

# 以下哈希与“哈希”字符串都是测试占位符，不是真实内容哈希、口令或令牌。
HASH_ZERO = "0" * 64
HASH_ONE = "1" * 64
HASH_PATTERN = "0123456789abcdef" * 4
PASSWORD_HASH_PLACEHOLDER = "password-hash-placeholder-not-a-real-credential"
TOKEN_HASH_A = "token-hash-placeholder-a"
TOKEN_HASH_B = "token-hash-placeholder-b"

MIGRATION_FILES = (
    "0001_init.up.sql",
    "0001_init.down.sql",
    "0002_business_core.up.sql",
    "0002_business_core.down.sql",
)

BUSINESS_TABLES = (
    "sources",
    "knowledge_nodes",
    "knowledge_edges",
    "question_types",
    "questions",
    "rubrics",
    "audit_logs",
    "jobs",
    "users",
    "sessions",
)

# down 脚本按依赖逆序 DROP（子表先于父表）。
ROLLBACK_ORDER = (
    "sessions",
    "users",
    "audit_logs",
    "jobs",
    "rubrics",
    "questions",
    "question_types",
    "knowledge_edges",
    "knowledge_nodes",
    "sources",
)

SUBJECTS = (
    "chinese",
    "math",
    "english",
    "physics",
    "chemistry",
    "biology",
    "politics",
    "history",
    "geography",
    "other",
)
STAGES = ("junior", "senior", "other")
SOURCE_TYPES = (
    "curriculum_standard",
    "textbook",
    "study_guide",
    "gaokao_real",
    "user_upload",
    "web",
    "self_authored",
    "ai_generated",
)
USAGE_SCOPES = ("local_only", "personal", "global")
REVIEW_STATUSES = (
    "draft",
    "pending_review",
    "approved",
    "approved_with_changes",
    "rejected",
    "archived",
)
NODE_TYPES = ("theme", "chapter", "knowledge_point", "method", "experiment", "question_type_anchor")
EXAM_FREQUENCIES = ("high", "medium", "low", "unknown")
TEACHING_PATHS = ("normal", "skip", "pending")
RELATION_TYPES = (
    "contains",
    "prerequisite",
    "successor",
    "easily_confused",
    "cross_chapter_same_origin",
    "method_related",
)
QUESTION_FORMS = ("choice", "fill_blank", "solution", "experiment")
QUESTION_DIFFICULTIES = ("basic", "medium", "gaokao_final", "qiangji_reference", "extension")
OWNERSHIPS = ("local", "personal", "global")
AUDIT_TARGET_TYPES = (
    "source",
    "knowledge_node",
    "knowledge_edge",
    "question",
    "question_type",
    "rubric",
    "ai_provider_config",
    "model_route",
    "prompt_template",
    "prompt_version",
    "memory_item",
    "ai_baseline_package",
    "other",
)
AUDIT_DECISIONS = (
    "pending",
    "approved",
    "approved_with_changes",
    "rejected",
    "published",
    "rolled_back",
    "archived",
    "not_applicable",
)
JOB_STATUSES = ("queued", "running", "done", "failed", "cancelled")
USER_ROLES = ("admin", "member")

EXPECTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "sources": (
        "id",
        "level",
        "source_type",
        "name",
        "version",
        "locator",
        "url",
        "retrieved_at",
        "entered_by",
        "reviewed_by",
        "status",
        "verification_records",
        "license_note",
        "usage_scope",
        "ai_info",
        "created_at",
        "updated_at",
    ),
    "knowledge_nodes": (
        "id",
        "name",
        "aliases",
        "subject",
        "stage",
        "module",
        "volume",
        "node_type",
        "parent_id",
        "curriculum_basis",
        "textbook_mapping",
        "supplementary_mapping",
        "key_point",
        "difficult_point",
        "literacy_tags",
        "exam_frequency",
        "difficulty",
        "description",
        "teaching_path",
        "teaching_path_note",
        "status",
        "version",
        "sources",
        "created_at",
        "updated_at",
    ),
    "knowledge_edges": (
        "id",
        "from_node_id",
        "to_node_id",
        "relation_type",
        "description",
        "version",
        "sources",
        "created_at",
        "updated_at",
    ),
    "question_types": (
        "id",
        "name",
        "subject",
        "applicable_forms",
        "knowledge_points",
        "thinking_methods",
        "question_signals",
        "similarity_points",
        "solution_flow",
        "pitfalls_and_norms",
        "difficulty_range",
        "exam_frequency",
        "typical_question_ids",
        "status",
        "version",
        "sources",
        "ai_info",
        "created_at",
        "updated_at",
    ),
    "questions": (
        "id",
        "subject",
        "question_form",
        "stem",
        "options",
        "answer",
        "analysis",
        "rubric",
        "knowledge_points",
        "question_types",
        "thinking_methods",
        "literacies",
        "difficulty",
        "sources",
        "variation",
        "ai_info",
        "status",
        "ownership",
        "owner_account_id",
        "content_hash",
        "original_image_refs",
        "version",
        "created_at",
        "updated_at",
    ),
    "rubrics": (
        "id",
        "question_id",
        "scoring_points",
        "total_points",
        "basis_sources",
        "status",
        "version",
        "ai_info",
        "created_at",
        "updated_at",
    ),
    "audit_logs": (
        "id",
        "target_type",
        "target_id",
        "action",
        "submitted_by",
        "reviewed_by",
        "decision",
        "comment",
        "details",
        "target_version",
        "created_at",
    ),
    "jobs": (
        "id",
        "type",
        "status",
        "attempts",
        "payload_ref",
        "result_ref",
        "error",
        "model",
        "prompt_version",
        "tokens",
        "idempotency_key",
        "created_at",
        "started_at",
        "finished_at",
        "updated_at",
    ),
    "users": (
        "id",
        "username",
        "password_hash",
        "role",
        "display_name",
        "created_at",
        "updated_at",
    ),
    "sessions": (
        "id",
        "user_id",
        "token_hash",
        "expires_at",
        "created_at",
        "revoked_at",
    ),
}

INTEGER_COLUMNS: dict[str, frozenset[str]] = {
    "knowledge_nodes": frozenset({"key_point", "difficult_point", "difficulty", "version"}),
    "knowledge_edges": frozenset({"version"}),
    "question_types": frozenset({"version"}),
    "questions": frozenset({"version"}),
    "rubrics": frozenset({"version"}),
    "audit_logs": frozenset({"target_version"}),
    "jobs": frozenset({"attempts", "tokens"}),
}
REAL_COLUMNS: dict[str, frozenset[str]] = {"rubrics": frozenset({"total_points"})}

NULLABLE_COLUMNS: dict[str, frozenset[str]] = {
    "sources": frozenset({"version", "url", "retrieved_at", "reviewed_by", "license_note"}),
    "knowledge_nodes": frozenset({"module", "volume", "parent_id", "teaching_path_note"}),
    "knowledge_edges": frozenset({"description"}),
    "question_types": frozenset(),
    "questions": frozenset({"variation", "owner_account_id"}),
    "rubrics": frozenset({"question_id"}),
    "audit_logs": frozenset({"reviewed_by", "comment"}),
    "jobs": frozenset(
        {
            "payload_ref",
            "result_ref",
            "error",
            "model",
            "prompt_version",
            "idempotency_key",
            "started_at",
            "finished_at",
        }
    ),
    "users": frozenset({"display_name"}),
    "sessions": frozenset({"revoked_at"}),
}

# PRAGMA table_info 的 dflt_value 已去掉外层单引号；未列出的列默认值必须为 NULL。
EXPECTED_DEFAULTS: dict[str, dict[str, str]] = {
    "sources": {
        "locator": "{}",
        "status": "draft",
        "verification_records": "[]",
        "ai_info": "{}",
    },
    "knowledge_nodes": {
        "aliases": "[]",
        "curriculum_basis": "[]",
        "textbook_mapping": "[]",
        "supplementary_mapping": "[]",
        "key_point": "0",
        "difficult_point": "0",
        "literacy_tags": "[]",
        "description": "{}",
        "status": "draft",
        "version": "1",
        "sources": "[]",
    },
    "knowledge_edges": {"version": "1", "sources": "[]"},
    "question_types": {
        "applicable_forms": "[]",
        "knowledge_points": "[]",
        "thinking_methods": "[]",
        "question_signals": "[]",
        "similarity_points": "{}",
        "solution_flow": "[]",
        "pitfalls_and_norms": "{}",
        "difficulty_range": "{}",
        "typical_question_ids": "[]",
        "status": "draft",
        "version": "1",
        "sources": "[]",
        "ai_info": "{}",
    },
    "questions": {
        "stem": "{}",
        "options": "[]",
        "analysis": "{}",
        "rubric": "{}",
        "knowledge_points": "[]",
        "question_types": "[]",
        "thinking_methods": "[]",
        "literacies": "[]",
        "sources": "[]",
        "ai_info": "{}",
        "status": "draft",
        "ownership": "local",
        "original_image_refs": "[]",
        "version": "1",
    },
    "rubrics": {"basis_sources": "[]", "status": "draft", "version": "1", "ai_info": "{}"},
    "audit_logs": {"details": "{}"},
    "jobs": {"status": "queued", "attempts": "0", "tokens": "0"},
    "users": {"role": "member"},
    "sessions": {},
}

# 显式 CREATE INDEX 的期望索引名 → (表, 列顺序)。
EXPECTED_INDEXES: dict[str, tuple[str, tuple[str, ...]]] = {
    "idx_sources_level": ("sources", ("level",)),
    "idx_sources_status": ("sources", ("status",)),
    "idx_sources_source_type": ("sources", ("source_type",)),
    "idx_knowledge_nodes_parent": ("knowledge_nodes", ("parent_id",)),
    "idx_knowledge_nodes_subject": ("knowledge_nodes", ("subject",)),
    "idx_knowledge_nodes_teaching_path": ("knowledge_nodes", ("teaching_path",)),
    "idx_knowledge_nodes_status": ("knowledge_nodes", ("status",)),
    "idx_knowledge_edges_from": ("knowledge_edges", ("from_node_id",)),
    "idx_knowledge_edges_to": ("knowledge_edges", ("to_node_id",)),
    "idx_question_types_status": ("question_types", ("status",)),
    "idx_question_types_subject": ("question_types", ("subject",)),
    "idx_questions_content_hash": ("questions", ("content_hash",)),
    "idx_questions_status": ("questions", ("status",)),
    "idx_questions_subject": ("questions", ("subject",)),
    "idx_questions_ownership": ("questions", ("ownership",)),
    "idx_rubrics_question": ("rubrics", ("question_id",)),
    "idx_audit_logs_target": ("audit_logs", ("target_type", "target_id")),
    "idx_audit_logs_created_at": ("audit_logs", ("created_at",)),
    "idx_jobs_status": ("jobs", ("status",)),
    "idx_jobs_type": ("jobs", ("type",)),
    "idx_sessions_user_id": ("sessions", ("user_id",)),
    "idx_sessions_expires_at": ("sessions", ("expires_at",)),
}

# 声明的外键：(被引用表, 本表列, 被引用列, on_delete)。列出全部表以证明其余表没有外键。
EXPECTED_FOREIGN_KEYS: dict[str, frozenset[tuple[str, str, str, str]]] = {
    "sources": frozenset(),
    "knowledge_nodes": frozenset({("knowledge_nodes", "parent_id", "id", "NO ACTION")}),
    "knowledge_edges": frozenset(
        {
            ("knowledge_nodes", "from_node_id", "id", "CASCADE"),
            ("knowledge_nodes", "to_node_id", "id", "CASCADE"),
        }
    ),
    "question_types": frozenset(),
    "questions": frozenset(),
    "rubrics": frozenset({("questions", "question_id", "id", "CASCADE")}),
    "audit_logs": frozenset(),
    "jobs": frozenset(),
    "users": frozenset(),
    "sessions": frozenset({("users", "user_id", "id", "CASCADE")}),
}

JSON_OBJECT_COLUMNS: dict[str, tuple[str, ...]] = {
    "sources": ("locator", "ai_info"),
    "knowledge_nodes": ("description",),
    "question_types": ("similarity_points", "pitfalls_and_norms", "difficulty_range", "ai_info"),
    "questions": ("stem", "analysis", "rubric", "variation", "ai_info"),
    "rubrics": ("ai_info",),
    "audit_logs": ("details",),
}

JSON_ARRAY_COLUMNS: dict[str, tuple[str, ...]] = {
    "sources": ("verification_records",),
    "knowledge_nodes": (
        "aliases",
        "curriculum_basis",
        "textbook_mapping",
        "supplementary_mapping",
        "literacy_tags",
        "sources",
    ),
    "knowledge_edges": ("sources",),
    "question_types": (
        "applicable_forms",
        "knowledge_points",
        "thinking_methods",
        "question_signals",
        "solution_flow",
        "typical_question_ids",
        "sources",
    ),
    "questions": (
        "options",
        "knowledge_points",
        "question_types",
        "thinking_methods",
        "literacies",
        "sources",
        "original_image_refs",
    ),
    "rubrics": ("basis_sources",),
}

# 每个 JSON object 列拒绝数组与非法 JSON；每个 JSON array 列拒绝对象与非法 JSON。
JSON_WRONG_TYPE_CASES: list[tuple[str, str, str]] = [
    (table, column, bad_value)
    for table, columns in JSON_OBJECT_COLUMNS.items()
    for column in columns
    for bad_value in ("[]", "not json")
]
JSON_WRONG_TYPE_CASES += [
    (table, column, bad_value)
    for table, columns in JSON_ARRAY_COLUMNS.items()
    for column in columns
    for bad_value in ("{}", "not json")
]

# ---------------------------------------------------------------------------
# 辅助函数与 fixture
# ---------------------------------------------------------------------------


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    return {row["name"]: row for row in rows}


def _count(conn: sqlite3.Connection, table: str) -> int:
    row = conn.execute(f'SELECT COUNT(*) AS n FROM "{table}"').fetchone()
    assert row is not None
    return int(row["n"])


def _ids(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f'SELECT id FROM "{table}"').fetchall()
    return {row["id"] for row in rows}


def _row(conn: sqlite3.Connection, table: str, row_id: str) -> sqlite3.Row:
    row = conn.execute(f'SELECT * FROM "{table}" WHERE id = ?', (row_id,)).fetchone()
    assert row is not None
    return row


def _foreign_key_violations(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("PRAGMA foreign_key_check").fetchall()


def _insert(conn: sqlite3.Connection, table: str, values: dict[str, object]) -> None:
    """按列名插入一行夹具数据；表名与列名只来自本测试文件内的常量与 builder。"""
    columns = ", ".join(f'"{name}"' for name in values)
    placeholders = ", ".join("?" for _ in values)
    conn.execute(
        f'INSERT INTO "{table}" ({columns}) VALUES ({placeholders})',
        tuple(values.values()),
    )


def _default_value(raw: object) -> str | None:
    """把 PRAGMA table_info 的 dflt_value 原文归一化为不带引号的文本。"""
    if raw is None:
        return None
    text = str(raw)
    if len(text) >= 2 and text.startswith("'") and text.endswith("'"):
        return text[1:-1]
    return text


@pytest.fixture
def migration_dir(tmp_path: Path) -> Path:
    """只包含 0001 与 0002 的隔离迁移目录，避免依赖并行落盘的 0003。"""
    directory = tmp_path / "isolated_migrations"
    directory.mkdir()
    for filename in MIGRATION_FILES:
        shutil.copyfile(MIGRATIONS_DIR / filename, directory / filename)
    return directory


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """连接测试库并在测试结束时关闭。"""
    connection = connect(tmp_path / "business_core.db")
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def migrated(conn: sqlite3.Connection, migration_dir: Path) -> sqlite3.Connection:
    """已应用 0001 与 0002 的测试库。"""
    assert apply_migrations(conn, migrations_dir=migration_dir) == [1, 2]
    return conn


# ---------------------------------------------------------------------------
# 各表最小合法行 builder 与完整种子数据
# ---------------------------------------------------------------------------


def _source(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "src-1",
        "level": "A",
        "source_type": "textbook",
        "name": "样例教材",
        "entered_by": "account-placeholder",
        "usage_scope": "personal",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _node(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "node-1",
        "name": "平面向量",
        "subject": "math",
        "stage": "senior",
        "node_type": "knowledge_point",
        "exam_frequency": "high",
        "difficulty": 3,
        "teaching_path": "normal",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _edge(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "edge-1",
        "from_node_id": "node-a",
        "to_node_id": "node-b",
        "relation_type": "prerequisite",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _question_type(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "qt-1",
        "name": "向量数量积求值",
        "subject": "math",
        "exam_frequency": "high",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


SCORING_POINTS = json.dumps(
    [
        {
            "id": "sp-1",
            "description": "写出数量积的定义式",
            "points": 2.0,
            "award_conditions": "正确写出定义式",
            "deduction_conditions": None,
            "norm_requirements": None,
        }
    ],
    ensure_ascii=False,
)


def _question(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "q-1",
        "subject": "math",
        "question_form": "solution",
        "answer": "2",
        "difficulty": "medium",
        "content_hash": HASH_ZERO,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _rubric(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "rubric-1",
        "scoring_points": SCORING_POINTS,
        "total_points": 2.0,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _audit(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "audit-1",
        "target_type": "question",
        "target_id": "q-1",
        "action": "submit_review",
        "submitted_by": "account-placeholder",
        "decision": "pending",
        "target_version": 1,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def _job(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "job-1",
        "type": "ocr",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _user(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "user-1",
        "username": "placeholder-user",
        "password_hash": PASSWORD_HASH_PLACEHOLDER,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def _session(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "session-1",
        "user_id": "user-1",
        "token_hash": TOKEN_HASH_A,
        "expires_at": EXPIRES_AT,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


TABLE_SEED_IDS: dict[str, str] = {
    "sources": "src-1",
    "knowledge_nodes": "node-child",
    "knowledge_edges": "edge-1",
    "question_types": "qt-1",
    "questions": "q-1",
    "rubrics": "rubric-1",
    "audit_logs": "audit-1",
    "jobs": "job-1",
    "users": "user-1",
    "sessions": "session-1",
}


def _seed_full(conn: sqlite3.Connection) -> None:
    """为 10 张表各插入至少一条互相引用合法的占位数据。"""
    _insert(conn, "sources", _source())
    _insert(conn, "knowledge_nodes", _node(id="node-root", name="平面向量"))
    _insert(conn, "knowledge_nodes", _node(id="node-child", name="数量积", parent_id="node-root"))
    _insert(
        conn,
        "knowledge_edges",
        _edge(
            id="edge-1",
            from_node_id="node-root",
            to_node_id="node-child",
            relation_type="contains",
        ),
    )
    _insert(conn, "question_types", _question_type())
    _insert(conn, "questions", _question())
    _insert(conn, "rubrics", _rubric(question_id="q-1"))
    _insert(conn, "audit_logs", _audit())
    _insert(conn, "jobs", _job())
    _insert(conn, "users", _user())
    _insert(conn, "sessions", _session())


# ---------------------------------------------------------------------------
# 迁移注册表、事务约定、幂等与表结构
# ---------------------------------------------------------------------------


def test_isolated_registry_and_script_conventions(migration_dir: Path) -> None:
    migrations = load_migrations(migration_dir)
    assert [(item.version, item.name) for item in migrations] == [
        (1, "0001_init"),
        (2, "0002_business_core"),
    ]
    business = migrations[1]
    up_statements = split_sql_statements(business.up_sql)
    down_statements = split_sql_statements(business.down_sql)

    # 每条语句独立、以分号结尾；up 只由 10 条建表 + 22 条建索引组成。
    assert len(up_statements) == len(BUSINESS_TABLES) + len(EXPECTED_INDEXES)
    assert len(down_statements) == len(BUSINESS_TABLES)
    for statement in (*up_statements, *down_statements):
        assert statement.rstrip().endswith(";")
        assert "\n;" not in statement
    # 脚本自身不得包含事务控制语句（事务由 migrations 工具显式管理）。
    for script in (business.up_sql, business.down_sql):
        assert not re.search(
            r"\b(?:BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE)\b", script, re.IGNORECASE
        )

    # up 的建表/建索引顺序与约定一致；down 按依赖逆序 DROP TABLE IF EXISTS。
    assert re.findall(r"^CREATE TABLE (\w+)", business.up_sql, flags=re.MULTILINE) == list(
        BUSINESS_TABLES
    )
    assert re.findall(r"^CREATE INDEX (\w+) ON", business.up_sql, flags=re.MULTILINE) == list(
        EXPECTED_INDEXES
    )
    tables_in_down: list[str] = []
    for statement in down_statements:
        prefix = "DROP TABLE IF EXISTS "
        assert statement.startswith(prefix)
        tables_in_down.append(statement.removeprefix(prefix).rstrip(";"))
    assert tables_in_down == list(ROLLBACK_ORDER)


def test_apply_records_migration_and_is_idempotent(
    conn: sqlite3.Connection, migration_dir: Path
) -> None:
    assert apply_migrations(conn, migrations_dir=migration_dir) == [1, 2]

    rows = conn.execute(
        "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    assert [(row["version"], row["name"]) for row in rows] == [
        (1, "0001_init"),
        (2, "0002_business_core"),
    ]
    applied_at = datetime.fromisoformat(rows[1]["applied_at"])
    assert applied_at.utcoffset() == timedelta(0)
    before = [(row["version"], row["name"], row["applied_at"]) for row in rows]

    # 重复 apply 幂等：返回 []，记录与 applied_at 不变，表仍在。
    assert apply_migrations(conn, migrations_dir=migration_dir) == []
    assert apply_migrations(conn, migrations_dir=migration_dir) == []
    after_rows = conn.execute(
        "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    assert [(row["version"], row["name"], row["applied_at"]) for row in after_rows] == before
    assert set(BUSINESS_TABLES) <= _table_names(conn)
    assert conn.in_transaction is False


def test_all_business_tables_exist_after_apply(migrated: sqlite3.Connection) -> None:
    tables = _table_names(migrated)
    for table in BUSINESS_TABLES:
        assert table in tables, table
    assert {"app_meta", "schema_migrations"} <= tables
    row = migrated.execute(
        "SELECT version, name FROM schema_migrations WHERE version = ?", (2,)
    ).fetchone()
    assert row is not None
    assert row["name"] == "0002_business_core"


@pytest.mark.parametrize("table", BUSINESS_TABLES)
def test_table_columns_types_nullability_and_defaults(
    migrated: sqlite3.Connection, table: str
) -> None:
    columns = _columns(migrated, table)
    assert tuple(columns) == EXPECTED_COLUMNS[table]
    integer_columns = INTEGER_COLUMNS.get(table, frozenset())
    real_columns = REAL_COLUMNS.get(table, frozenset())
    nullable_columns = NULLABLE_COLUMNS[table]
    defaults = EXPECTED_DEFAULTS[table]
    for name, info in columns.items():
        expected_type = (
            "INTEGER" if name in integer_columns else "REAL" if name in real_columns else "TEXT"
        )
        assert info["type"] == expected_type, (table, name)
        assert info["notnull"] == (0 if name in nullable_columns else 1), (table, name)
        assert info["pk"] == (1 if name == "id" else 0), (table, name)
        assert _default_value(info["dflt_value"]) == defaults.get(name), (table, name)


@pytest.mark.parametrize(
    ("index_name", "table", "columns"),
    [(name, spec[0], spec[1]) for name, spec in EXPECTED_INDEXES.items()],
)
def test_expected_index_exists_with_columns(
    migrated: sqlite3.Connection,
    index_name: str,
    table: str,
    columns: tuple[str, ...],
) -> None:
    row = migrated.execute(
        "SELECT type, tbl_name FROM sqlite_master WHERE name = ?", (index_name,)
    ).fetchone()
    assert row is not None
    assert row["type"] == "index"
    assert row["tbl_name"] == table
    info = migrated.execute(f'PRAGMA index_info("{index_name}")').fetchall()
    assert tuple(item["name"] for item in info) == columns
    listed = {item["name"]: item for item in migrated.execute(f'PRAGMA index_list("{table}")')}
    assert listed[index_name]["unique"] == 0
    assert listed[index_name]["origin"] == "c"


def test_no_unexpected_explicit_indexes(migrated: sqlite3.Connection) -> None:
    rows = migrated.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
    ).fetchall()
    assert {row["name"] for row in rows} == set(EXPECTED_INDEXES)


def test_declared_foreign_keys_match_contract(migrated: sqlite3.Connection) -> None:
    for table, expected in EXPECTED_FOREIGN_KEYS.items():
        rows = migrated.execute(f'PRAGMA foreign_key_list("{table}")').fetchall()
        actual = {(row["table"], row["from"], row["to"], row["on_delete"]) for row in rows}
        assert actual == expected, table
        for row in rows:
            assert row["on_update"] == "NO ACTION", table


# ---------------------------------------------------------------------------
# 每张表的最小合法行与默认值
# ---------------------------------------------------------------------------


def test_sources_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "sources", _source())
    assert _count(migrated, "sources") == 1
    row = _row(migrated, "sources", "src-1")
    assert row["level"] == "A"
    assert row["source_type"] == "textbook"
    assert row["version"] is None
    assert row["locator"] == "{}"
    assert row["url"] is None
    assert row["retrieved_at"] is None
    assert row["reviewed_by"] is None
    assert row["status"] == "draft"
    assert row["verification_records"] == "[]"
    assert row["license_note"] is None
    assert row["ai_info"] == "{}"
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW
    assert _foreign_key_violations(migrated) == []


def test_sources_accepts_version_string_and_optional_fields(migrated: sqlite3.Connection) -> None:
    locator = {
        "page": None,
        "question_no": None,
        "chapter": "第一章",
        "section": None,
        "clause": None,
        "note": None,
    }
    verification = [
        {
            "method": "manual_review",
            "verified_at": NOW,
            "verified_by": "reviewer-placeholder",
            "result": "ok",
            "note": None,
        }
    ]
    _insert(
        migrated,
        "sources",
        _source(
            id="src-full",
            level="B",
            source_type="curriculum_standard",
            name="课程标准样例",
            version="2020年修订",
            locator=json.dumps(locator, ensure_ascii=False),
            url="https://example.invalid/source-placeholder",
            retrieved_at=NOW,
            reviewed_by="reviewer-placeholder",
            status="approved",
            verification_records=json.dumps(verification, ensure_ascii=False),
            license_note="公开目录信息",
            usage_scope="global",
            ai_info=json.dumps({"generated": False}, ensure_ascii=False),
        ),
    )
    row = _row(migrated, "sources", "src-full")
    assert row["version"] == "2020年修订"
    assert row["url"] == "https://example.invalid/source-placeholder"
    assert row["retrieved_at"] == NOW
    assert row["reviewed_by"] == "reviewer-placeholder"
    assert row["status"] == "approved"
    assert json.loads(row["locator"]) == locator
    assert json.loads(row["verification_records"]) == verification
    assert json.loads(row["ai_info"]) == {"generated": False}


def test_knowledge_nodes_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "knowledge_nodes", _node())
    assert _count(migrated, "knowledge_nodes") == 1
    row = _row(migrated, "knowledge_nodes", "node-1")
    assert row["aliases"] == "[]"
    assert row["subject"] == "math"
    assert row["stage"] == "senior"
    assert row["module"] is None
    assert row["volume"] is None
    assert row["node_type"] == "knowledge_point"
    assert row["parent_id"] is None
    assert row["curriculum_basis"] == "[]"
    assert row["textbook_mapping"] == "[]"
    assert row["supplementary_mapping"] == "[]"
    assert row["key_point"] == 0
    assert row["difficult_point"] == 0
    assert row["literacy_tags"] == "[]"
    assert row["exam_frequency"] == "high"
    assert row["difficulty"] == 3
    assert row["description"] == "{}"
    assert row["teaching_path"] == "normal"
    assert row["teaching_path_note"] is None
    assert row["status"] == "draft"
    assert row["version"] == 1
    assert row["sources"] == "[]"
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW
    assert _foreign_key_violations(migrated) == []


def test_knowledge_nodes_accepts_structured_fields(migrated: sqlite3.Connection) -> None:
    description = {
        "concept": "向量的数量积",
        "formula": "a·b = |a||b|cosθ",
        "applicable_conditions": None,
        "common_mistakes": [],
        "note": None,
    }
    textbook_mapping = [
        {
            "textbook": "人教A版",
            "volume": "选择性必修第一册",
            "chapter": "第一章",
            "section": "1.1",
            "page_hint": None,
        }
    ]
    _insert(
        migrated,
        "knowledge_nodes",
        _node(
            id="node-full",
            aliases=json.dumps(["数量积", "点积"], ensure_ascii=False),
            module="选择性必修",
            volume="人教A版选择性必修第一册",
            curriculum_basis=json.dumps(["课标条目占位"], ensure_ascii=False),
            textbook_mapping=json.dumps(textbook_mapping, ensure_ascii=False),
            key_point=1,
            difficult_point=1,
            literacy_tags=json.dumps(["数学抽象"], ensure_ascii=False),
            description=json.dumps(description, ensure_ascii=False),
            teaching_path="pending",
            teaching_path_note="需先补修示例",
            status="approved",
            version=2,
            sources=json.dumps(["src-1"]),
        ),
    )
    row = _row(migrated, "knowledge_nodes", "node-full")
    assert row["key_point"] == 1
    assert row["difficult_point"] == 1
    assert row["teaching_path"] == "pending"
    assert row["version"] == 2
    assert json.loads(row["description"]) == description
    assert json.loads(row["textbook_mapping"]) == textbook_mapping
    assert json.loads(row["aliases"]) == ["数量积", "点积"]


def test_knowledge_edges_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-a", name="节点甲"))
    _insert(migrated, "knowledge_nodes", _node(id="node-b", name="节点乙"))
    _insert(migrated, "knowledge_edges", _edge())
    assert _count(migrated, "knowledge_edges") == 1
    row = _row(migrated, "knowledge_edges", "edge-1")
    assert row["from_node_id"] == "node-a"
    assert row["to_node_id"] == "node-b"
    assert row["relation_type"] == "prerequisite"
    assert row["description"] is None
    assert row["version"] == 1
    assert row["sources"] == "[]"
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW
    assert _foreign_key_violations(migrated) == []


def test_question_types_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "question_types", _question_type())
    assert _count(migrated, "question_types") == 1
    row = _row(migrated, "question_types", "qt-1")
    assert row["subject"] == "math"
    assert row["applicable_forms"] == "[]"
    assert row["knowledge_points"] == "[]"
    assert row["thinking_methods"] == "[]"
    assert row["question_signals"] == "[]"
    assert row["similarity_points"] == "{}"
    assert row["solution_flow"] == "[]"
    assert row["pitfalls_and_norms"] == "{}"
    assert row["difficulty_range"] == "{}"
    assert row["exam_frequency"] == "high"
    assert row["typical_question_ids"] == "[]"
    assert row["status"] == "draft"
    assert row["version"] == 1
    assert row["sources"] == "[]"
    assert row["ai_info"] == "{}"
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW


def test_questions_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "questions", _question())
    assert _count(migrated, "questions") == 1
    row = _row(migrated, "questions", "q-1")
    assert row["subject"] == "math"
    assert row["question_form"] == "solution"
    assert row["stem"] == "{}"
    assert row["options"] == "[]"
    assert row["answer"] == "2"
    assert row["analysis"] == "{}"
    assert row["rubric"] == "{}"
    assert row["knowledge_points"] == "[]"
    assert row["question_types"] == "[]"
    assert row["thinking_methods"] == "[]"
    assert row["literacies"] == "[]"
    assert row["difficulty"] == "medium"
    assert row["sources"] == "[]"
    assert row["variation"] is None
    assert row["ai_info"] == "{}"
    assert row["status"] == "draft"
    assert row["ownership"] == "local"
    assert row["owner_account_id"] is None
    assert row["content_hash"] == HASH_ZERO
    assert row["original_image_refs"] == "[]"
    assert row["version"] == 1
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW


def test_questions_accepts_structured_fields(migrated: sqlite3.Connection) -> None:
    stem = {"text": "已知向量 a、b，求 a·b。", "latex": ["a\\cdot b"], "figure_refs": []}
    analysis = {"steps": [{"index": 1, "content": "代入定义式", "basis": None}], "note": None}
    rubric = {"rubric_id": "rubric-1", "total_points": 2.0, "scoring_points": []}
    variation = {"parent_id": None, "variation_type": "original", "change_note": "原题"}
    _insert(
        migrated,
        "questions",
        _question(
            id="q-full",
            question_form="choice",
            stem=json.dumps(stem, ensure_ascii=False),
            options=json.dumps(
                [{"key": "A", "content": "1"}, {"key": "B", "content": "2"}],
                ensure_ascii=False,
            ),
            analysis=json.dumps(analysis, ensure_ascii=False),
            rubric=json.dumps(rubric, ensure_ascii=False),
            knowledge_points=json.dumps(["node-1"]),
            question_types=json.dumps(["qt-1"]),
            thinking_methods=json.dumps(["定义法"], ensure_ascii=False),
            literacies=json.dumps(["数学运算"], ensure_ascii=False),
            sources=json.dumps(["src-1"]),
            variation=json.dumps(variation, ensure_ascii=False),
            ai_info=json.dumps({"generated": False}, ensure_ascii=False),
            ownership="personal",
            owner_account_id="account-placeholder",
            original_image_refs=json.dumps(["placeholder://image-ref-1"]),
            version=2,
        ),
    )
    row = _row(migrated, "questions", "q-full")
    assert row["ownership"] == "personal"
    assert row["owner_account_id"] == "account-placeholder"
    assert row["version"] == 2
    assert json.loads(row["stem"]) == stem
    assert json.loads(row["analysis"]) == analysis
    assert json.loads(row["rubric"]) == rubric
    assert json.loads(row["variation"]) == variation
    assert len(json.loads(row["options"])) == 2


def test_rubrics_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "rubrics", _rubric())
    assert _count(migrated, "rubrics") == 1
    row = _row(migrated, "rubrics", "rubric-1")
    assert row["question_id"] is None
    assert json.loads(row["scoring_points"])[0]["id"] == "sp-1"
    assert row["total_points"] == 2.0
    assert row["basis_sources"] == "[]"
    assert row["status"] == "draft"
    assert row["version"] == 1
    assert row["ai_info"] == "{}"
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW


def test_audit_logs_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "audit_logs", _audit())
    assert _count(migrated, "audit_logs") == 1
    row = _row(migrated, "audit_logs", "audit-1")
    assert row["target_type"] == "question"
    assert row["target_id"] == "q-1"
    assert row["action"] == "submit_review"
    assert row["submitted_by"] == "account-placeholder"
    assert row["reviewed_by"] is None
    assert row["decision"] == "pending"
    assert row["comment"] is None
    assert row["details"] == "{}"
    assert row["target_version"] == 1
    assert row["created_at"] == NOW


def test_jobs_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "jobs", _job())
    assert _count(migrated, "jobs") == 1
    row = _row(migrated, "jobs", "job-1")
    assert row["type"] == "ocr"
    assert row["status"] == "queued"
    assert row["attempts"] == 0
    assert row["payload_ref"] is None
    assert row["result_ref"] is None
    assert row["error"] is None
    assert row["model"] is None
    assert row["prompt_version"] is None
    assert row["tokens"] == 0
    assert row["idempotency_key"] is None
    assert row["created_at"] == NOW
    assert row["started_at"] is None
    assert row["finished_at"] is None
    assert row["updated_at"] == NOW


def test_users_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "users", _user())
    assert _count(migrated, "users") == 1
    row = _row(migrated, "users", "user-1")
    assert row["username"] == "placeholder-user"
    assert row["password_hash"] == PASSWORD_HASH_PLACEHOLDER
    assert row["role"] == "member"
    assert row["display_name"] is None
    assert row["created_at"] == NOW
    assert row["updated_at"] == NOW


def test_sessions_minimal_row_and_defaults(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "users", _user())
    _insert(migrated, "sessions", _session())
    assert _count(migrated, "sessions") == 1
    row = _row(migrated, "sessions", "session-1")
    assert row["user_id"] == "user-1"
    assert row["token_hash"] == TOKEN_HASH_A
    assert row["expires_at"] == EXPIRES_AT
    assert row["created_at"] == NOW
    assert row["revoked_at"] is None
    assert _foreign_key_violations(migrated) == []


def test_seed_satisfies_all_constraints_and_foreign_key_check_is_empty(
    migrated: sqlite3.Connection,
) -> None:
    _seed_full(migrated)
    assert migrated.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert _foreign_key_violations(migrated) == []
    assert migrated.in_transaction is False
    assert _count(migrated, "sources") == 1
    assert _count(migrated, "knowledge_nodes") == 2
    assert _count(migrated, "knowledge_edges") == 1
    assert _count(migrated, "question_types") == 1
    assert _count(migrated, "questions") == 1
    assert _count(migrated, "rubrics") == 1
    assert _count(migrated, "audit_logs") == 1
    assert _count(migrated, "jobs") == 1
    assert _count(migrated, "users") == 1
    assert _count(migrated, "sessions") == 1


# ---------------------------------------------------------------------------
# 合法枚举值：声明的每个取值都能插入
# ---------------------------------------------------------------------------


def test_sources_accepts_all_declared_enum_values(migrated: sqlite3.Connection) -> None:
    for index, level in enumerate(("A", "B", "C")):
        _insert(migrated, "sources", _source(id=f"src-level-{index}", level=level))
    for index, source_type in enumerate(SOURCE_TYPES):
        _insert(migrated, "sources", _source(id=f"src-type-{index}", source_type=source_type))
    for index, status in enumerate(REVIEW_STATUSES):
        _insert(migrated, "sources", _source(id=f"src-status-{index}", status=status))
    for index, usage_scope in enumerate(USAGE_SCOPES):
        _insert(migrated, "sources", _source(id=f"src-scope-{index}", usage_scope=usage_scope))
    expected = 3 + len(SOURCE_TYPES) + len(REVIEW_STATUSES) + len(USAGE_SCOPES)
    assert _count(migrated, "sources") == expected


def test_knowledge_nodes_accepts_all_declared_enum_values(migrated: sqlite3.Connection) -> None:
    for index, subject in enumerate(SUBJECTS):
        _insert(migrated, "knowledge_nodes", _node(id=f"node-subject-{index}", subject=subject))
    for index, stage in enumerate(STAGES):
        _insert(migrated, "knowledge_nodes", _node(id=f"node-stage-{index}", stage=stage))
    for index, node_type in enumerate(NODE_TYPES):
        _insert(migrated, "knowledge_nodes", _node(id=f"node-type-{index}", node_type=node_type))
    for index, frequency in enumerate(EXAM_FREQUENCIES):
        _insert(
            migrated,
            "knowledge_nodes",
            _node(id=f"node-freq-{index}", exam_frequency=frequency),
        )
    for difficulty in range(1, 6):
        _insert(
            migrated,
            "knowledge_nodes",
            _node(id=f"node-difficulty-{difficulty}", difficulty=difficulty),
        )
    for index, teaching_path in enumerate(TEACHING_PATHS):
        _insert(
            migrated,
            "knowledge_nodes",
            _node(id=f"node-path-{index}", teaching_path=teaching_path),
        )
    for index, status in enumerate(REVIEW_STATUSES):
        _insert(migrated, "knowledge_nodes", _node(id=f"node-status-{index}", status=status))
    for flag in (0, 1):
        _insert(migrated, "knowledge_nodes", _node(id=f"node-key-{flag}", key_point=flag))
        _insert(
            migrated,
            "knowledge_nodes",
            _node(id=f"node-difficult-{flag}", difficult_point=flag),
        )
    expected = (
        len(SUBJECTS)
        + len(STAGES)
        + len(NODE_TYPES)
        + len(EXAM_FREQUENCIES)
        + 5
        + len(TEACHING_PATHS)
        + len(REVIEW_STATUSES)
        + 4
    )
    assert _count(migrated, "knowledge_nodes") == expected


def test_knowledge_edges_accepts_all_declared_relation_types(
    migrated: sqlite3.Connection,
) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-a", name="节点甲"))
    _insert(migrated, "knowledge_nodes", _node(id="node-b", name="节点乙"))
    for index, relation_type in enumerate(RELATION_TYPES):
        _insert(
            migrated,
            "knowledge_edges",
            _edge(id=f"edge-type-{index}", relation_type=relation_type),
        )
    assert _count(migrated, "knowledge_edges") == len(RELATION_TYPES)


def test_question_types_accepts_all_declared_enum_values(migrated: sqlite3.Connection) -> None:
    for index, subject in enumerate(SUBJECTS):
        _insert(
            migrated, "question_types", _question_type(id=f"qt-subject-{index}", subject=subject)
        )
    for index, frequency in enumerate(EXAM_FREQUENCIES):
        _insert(
            migrated,
            "question_types",
            _question_type(id=f"qt-freq-{index}", exam_frequency=frequency),
        )
    for index, status in enumerate(REVIEW_STATUSES):
        _insert(migrated, "question_types", _question_type(id=f"qt-status-{index}", status=status))
    expected = len(SUBJECTS) + len(EXAM_FREQUENCIES) + len(REVIEW_STATUSES)
    assert _count(migrated, "question_types") == expected


def test_questions_accepts_all_declared_enum_values(migrated: sqlite3.Connection) -> None:
    # 这些合法行共用同一个 content_hash，同时证明 idx_questions_content_hash 不是唯一约束。
    for index, subject in enumerate(SUBJECTS):
        _insert(migrated, "questions", _question(id=f"q-subject-{index}", subject=subject))
    for index, question_form in enumerate(QUESTION_FORMS):
        _insert(migrated, "questions", _question(id=f"q-form-{index}", question_form=question_form))
    for index, difficulty in enumerate(QUESTION_DIFFICULTIES):
        _insert(migrated, "questions", _question(id=f"q-difficulty-{index}", difficulty=difficulty))
    for index, ownership in enumerate(OWNERSHIPS):
        _insert(migrated, "questions", _question(id=f"q-ownership-{index}", ownership=ownership))
    for index, status in enumerate(REVIEW_STATUSES):
        _insert(migrated, "questions", _question(id=f"q-status-{index}", status=status))
    expected = (
        len(SUBJECTS)
        + len(QUESTION_FORMS)
        + len(QUESTION_DIFFICULTIES)
        + len(OWNERSHIPS)
        + len(REVIEW_STATUSES)
    )
    assert _count(migrated, "questions") == expected


def test_rubrics_accepts_all_declared_review_statuses(migrated: sqlite3.Connection) -> None:
    for index, status in enumerate(REVIEW_STATUSES):
        _insert(
            migrated,
            "rubrics",
            _rubric(id=f"rubric-status-{index}", version=index + 1, status=status),
        )
    assert _count(migrated, "rubrics") == len(REVIEW_STATUSES)


def test_audit_logs_target_type_accepts_prompt_version_but_rejects_audit_log(
    migrated: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "audit_logs", _audit(id="audit-invalid", target_type="audit_log"))
    assert _count(migrated, "audit_logs") == 0

    _insert(
        migrated,
        "audit_logs",
        _audit(
            id="audit-prompt-version",
            target_type="prompt_version",
            target_id="pv-placeholder-1",
            action="publish",
            decision="published",
            reviewed_by="reviewer-placeholder",
        ),
    )
    row = _row(migrated, "audit_logs", "audit-prompt-version")
    assert row["target_type"] == "prompt_version"
    assert row["decision"] == "published"
    assert row["reviewed_by"] == "reviewer-placeholder"
    assert _count(migrated, "audit_logs") == 1


def test_audit_logs_accepts_all_thirteen_target_types(migrated: sqlite3.Connection) -> None:
    assert len(AUDIT_TARGET_TYPES) == 13
    assert "prompt_version" in AUDIT_TARGET_TYPES
    assert "audit_log" not in AUDIT_TARGET_TYPES
    for index, target_type in enumerate(AUDIT_TARGET_TYPES):
        _insert(
            migrated,
            "audit_logs",
            _audit(id=f"audit-target-{index}", target_type=target_type),
        )
    assert _count(migrated, "audit_logs") == 13


def test_audit_logs_accepts_all_declared_decisions(migrated: sqlite3.Connection) -> None:
    for index, decision in enumerate(AUDIT_DECISIONS):
        _insert(migrated, "audit_logs", _audit(id=f"audit-decision-{index}", decision=decision))
    assert _count(migrated, "audit_logs") == len(AUDIT_DECISIONS)


def test_jobs_accepts_all_declared_statuses_and_counters(migrated: sqlite3.Connection) -> None:
    for index, status in enumerate(JOB_STATUSES):
        _insert(migrated, "jobs", _job(id=f"job-status-{index}", status=status))
    _insert(
        migrated,
        "jobs",
        _job(id="job-progress", status="running", attempts=2, tokens=100, started_at=NOW),
    )
    row = _row(migrated, "jobs", "job-progress")
    assert row["attempts"] == 2
    assert row["tokens"] == 100
    assert row["started_at"] == NOW
    assert row["finished_at"] is None
    assert _count(migrated, "jobs") == len(JOB_STATUSES) + 1


def test_users_accepts_all_declared_roles(migrated: sqlite3.Connection) -> None:
    for index, role in enumerate(USER_ROLES):
        _insert(
            migrated,
            "users",
            _user(id=f"user-role-{index}", username=f"placeholder-user-{index}", role=role),
        )
    assert _count(migrated, "users") == len(USER_ROLES)


# ---------------------------------------------------------------------------
# CHECK 约束：非法枚举、非法布尔/整数、非法 JSON 与非法内容哈希
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("level", "D"),
        ("level", "a"),
        ("level", ""),
        ("level", None),
        ("source_type", "blog"),
        ("source_type", "textbook "),
        ("source_type", None),
        ("usage_scope", "public"),
        ("usage_scope", "local"),
        ("usage_scope", None),
        ("status", "published"),
        ("status", "active"),
        ("status", "approved "),
        ("name", None),
        ("entered_by", None),
        ("created_at", None),
        ("updated_at", None),
    ],
)
def test_sources_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "sources", _source(**{column: value}))
    assert _count(migrated, "sources") == 0
    assert migrated.in_transaction is False


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("subject", "astronomy"),
        ("subject", "Math"),
        ("subject", None),
        ("stage", "college"),
        ("stage", None),
        ("node_type", "chapter_summary"),
        ("node_type", None),
        ("exam_frequency", "very_high"),
        ("exam_frequency", None),
        ("difficulty", 0),
        ("difficulty", 6),
        ("difficulty", -1),
        ("difficulty", None),
        ("teaching_path", "optional"),
        ("teaching_path", "skipped"),
        ("teaching_path", None),
        ("status", "published"),
        ("status", "active"),
        ("key_point", 2),
        ("key_point", -1),
        ("difficult_point", 2),
        ("difficult_point", -1),
        ("version", 0),
        ("name", None),
        ("created_at", None),
        ("updated_at", None),
    ],
)
def test_knowledge_nodes_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "knowledge_nodes", _node(**{column: value}))
    assert _count(migrated, "knowledge_nodes") == 0
    assert migrated.in_transaction is False


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("relation_type", "extends"),
        ("relation_type", "prerequisite "),
        ("relation_type", None),
        ("version", 0),
        ("from_node_id", None),
        ("to_node_id", None),
        ("created_at", None),
        ("updated_at", None),
    ],
)
def test_knowledge_edges_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-a", name="节点甲"))
    _insert(migrated, "knowledge_nodes", _node(id="node-b", name="节点乙"))
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "knowledge_edges", _edge(**{column: value}))
    assert _count(migrated, "knowledge_edges") == 0
    assert _count(migrated, "knowledge_nodes") == 2


def test_knowledge_edges_rejects_self_loop(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-a", name="节点甲"))
    with pytest.raises(sqlite3.IntegrityError):
        _insert(
            migrated,
            "knowledge_edges",
            _edge(from_node_id="node-a", to_node_id="node-a"),
        )
    assert _count(migrated, "knowledge_edges") == 0

    _insert(migrated, "knowledge_nodes", _node(id="node-b", name="节点乙"))
    _insert(
        migrated,
        "knowledge_edges",
        _edge(from_node_id="node-a", to_node_id="node-b", relation_type="prerequisite"),
    )
    assert _count(migrated, "knowledge_edges") == 1


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("subject", "astronomy"),
        ("subject", None),
        ("exam_frequency", "extreme"),
        ("exam_frequency", "high "),
        ("exam_frequency", None),
        ("status", "published"),
        ("version", 0),
        ("name", None),
        ("created_at", None),
        ("updated_at", None),
        ("applicable_forms", "{}"),
        ("similarity_points", "[]"),
        ("pitfalls_and_norms", "not json"),
        ("difficulty_range", '"text"'),
        ("solution_flow", "{}"),
        ("ai_info", "[]"),
    ],
)
def test_question_types_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "question_types", _question_type(**{column: value}))
    assert _count(migrated, "question_types") == 0
    assert migrated.in_transaction is False


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("subject", "astronomy"),
        ("subject", None),
        ("question_form", "essay"),
        ("question_form", "choice_question"),
        ("question_form", None),
        ("difficulty", "hard"),
        ("difficulty", "basic "),
        ("difficulty", None),
        ("ownership", "public"),
        ("ownership", "Personal"),
        ("ownership", None),
        ("status", "published"),
        ("status", "approved "),
        ("version", 0),
        ("answer", None),
        ("stem", None),
        ("analysis", None),
        ("rubric", None),
        ("ai_info", None),
        ("content_hash", None),
        ("created_at", None),
        ("updated_at", None),
        ("stem", "[]"),
        ("stem", "not json"),
        ("options", "{}"),
        ("analysis", "[]"),
        ("rubric", "[]"),
        ("variation", "[]"),
        ("variation", "not json"),
        ("ai_info", "[]"),
        ("knowledge_points", "{}"),
    ],
)
def test_questions_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "questions", _question(**{column: value}))
    assert _count(migrated, "questions") == 0
    assert migrated.in_transaction is False


@pytest.mark.parametrize(
    "bad_hash",
    [
        "",
        "0" * 63,
        "0" * 65,
        "A" * 64,
        "0123456789ABCDEF" * 4,
        "g" * 64,
        "z" * 64,
        "0" * 63 + "G",
        " " + "0" * 63,
        "0" * 32 + "-" + "0" * 31,
        "0" * 63 + "\n",
        "０" * 64,
    ],
)
def test_questions_rejects_invalid_content_hash(
    migrated: sqlite3.Connection, bad_hash: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "questions", _question(content_hash=bad_hash))
    assert _count(migrated, "questions") == 0


@pytest.mark.parametrize("good_hash", [HASH_ZERO, HASH_ONE, HASH_PATTERN, "deadbeef" * 8])
def test_questions_accepts_lowercase_hex_sha256_length_hash(
    migrated: sqlite3.Connection, good_hash: str
) -> None:
    _insert(migrated, "questions", _question(content_hash=good_hash))
    assert _row(migrated, "questions", "q-1")["content_hash"] == good_hash


def test_content_hash_index_is_not_unique(migrated: sqlite3.Connection) -> None:
    indexes = {
        item["name"]: item for item in migrated.execute('PRAGMA index_list("questions")').fetchall()
    }
    assert indexes["idx_questions_content_hash"]["unique"] == 0
    _insert(migrated, "questions", _question(id="q-dup-a", content_hash=HASH_ZERO))
    _insert(migrated, "questions", _question(id="q-dup-b", content_hash=HASH_ZERO))
    _insert(migrated, "questions", _question(id="q-other", content_hash=HASH_ONE))
    assert _ids(migrated, "questions") == {"q-dup-a", "q-dup-b", "q-other"}


@pytest.mark.parametrize(
    "bad_points",
    ["[]", "[ ]", "{}", "not json", '"text"', "null", "0", "[1,]"],
)
def test_rubrics_rejects_empty_or_malformed_scoring_points(
    migrated: sqlite3.Connection, bad_points: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "rubrics", _rubric(scoring_points=bad_points))
    assert _count(migrated, "rubrics") == 0


def test_rubrics_accepts_non_empty_scoring_points_array(migrated: sqlite3.Connection) -> None:
    for index, scoring_points in enumerate(
        ('[{"id": "sp-1"}]', '[{"id": "sp-1", "points": 0}, {"id": "sp-2", "points": 2.5}]')
    ):
        _insert(
            migrated,
            "rubrics",
            _rubric(id=f"rubric-scoring-{index}", scoring_points=scoring_points),
        )
    assert _count(migrated, "rubrics") == 2


@pytest.mark.parametrize("bad_total", [-0.01, -1, -100.0])
def test_rubrics_rejects_negative_total_points(
    migrated: sqlite3.Connection, bad_total: float
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "rubrics", _rubric(total_points=bad_total))
    assert _count(migrated, "rubrics") == 0


@pytest.mark.parametrize("good_total", [0, 0.0, 2, 2.5, 12.5])
def test_rubrics_accepts_non_negative_total_points(
    migrated: sqlite3.Connection, good_total: float
) -> None:
    _insert(migrated, "rubrics", _rubric(total_points=good_total))
    assert _row(migrated, "rubrics", "rubric-1")["total_points"] == good_total


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("status", "published"),
        ("status", "active"),
        ("status", None),
        ("version", 0),
        ("basis_sources", "{}"),
        ("basis_sources", "not json"),
        ("ai_info", "[]"),
        ("created_at", None),
        ("updated_at", None),
    ],
)
def test_rubrics_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "rubrics", _rubric(**{column: value}))
    assert _count(migrated, "rubrics") == 0


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("target_type", "audit_log"),
        ("target_type", "audit_logs"),
        ("target_type", "users"),
        ("target_type", "prompt"),
        ("target_type", "source "),
        ("target_type", None),
        ("target_id", None),
        ("action", ""),
        ("action", None),
        ("submitted_by", None),
        ("decision", "draft"),
        ("decision", "pending_review"),
        ("decision", "approve"),
        ("decision", "approved "),
        ("decision", "rollback"),
        ("decision", None),
        ("target_version", 0),
        ("target_version", -1),
        ("target_version", None),
        ("details", "[]"),
        ("details", "not json"),
        ("created_at", None),
    ],
)
def test_audit_logs_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "audit_logs", _audit(**{column: value}))
    assert _count(migrated, "audit_logs") == 0
    assert migrated.in_transaction is False


def test_audit_logs_accepts_free_text_action(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "audit_logs", _audit(id="audit-action-custom", action="自定义动作"))
    _insert(migrated, "audit_logs", _audit(id="audit-action-space", action=" "))
    assert _ids(migrated, "audit_logs") == {"audit-action-custom", "audit-action-space"}


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("status", "pending"),
        ("status", "completed"),
        ("status", "queued "),
        ("status", "Queued"),
        ("status", "error"),
        ("status", None),
        ("attempts", -1),
        ("attempts", None),
        ("tokens", -1),
        ("tokens", None),
        ("type", None),
        ("created_at", None),
        ("updated_at", None),
    ],
)
def test_jobs_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "jobs", _job(**{column: value}))
    assert _count(migrated, "jobs") == 0
    assert migrated.in_transaction is False


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("role", "guest"),
        ("role", "root"),
        ("role", "superuser"),
        ("role", ""),
        ("role", "admin "),
        ("role", None),
        ("username", None),
        ("password_hash", None),
        ("created_at", None),
        ("updated_at", None),
    ],
)
def test_users_rejects_invalid_or_null_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "users", _user(**{column: value}))
    assert _count(migrated, "users") == 0
    assert migrated.in_transaction is False


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("user_id", None),
        ("token_hash", None),
        ("expires_at", None),
        ("created_at", None),
    ],
)
def test_sessions_rejects_null_required_values(
    migrated: sqlite3.Connection, column: str, value: object
) -> None:
    _insert(migrated, "users", _user())
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "sessions", _session(**{column: value}))
    assert _count(migrated, "sessions") == 0


@pytest.mark.parametrize(
    "table",
    [
        "sources",
        "knowledge_nodes",
        "question_types",
        "questions",
        "rubrics",
        "audit_logs",
        "jobs",
        "users",
    ],
)
def test_primary_key_rejects_null_id(migrated: sqlite3.Connection, table: str) -> None:
    builders: dict[str, Callable[..., dict[str, object]]] = {
        "sources": _source,
        "knowledge_nodes": _node,
        "question_types": _question_type,
        "questions": _question,
        "rubrics": _rubric,
        "audit_logs": _audit,
        "jobs": _job,
        "users": _user,
    }
    builder = builders[table]
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, table, builder(id=None))
    assert _count(migrated, table) == 0


# ---------------------------------------------------------------------------
# JSON 列：类型不匹配或格式非法一律拒绝
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("table", "column", "bad_json"), JSON_WRONG_TYPE_CASES)
def test_json_columns_reject_wrong_type_or_malformed_json(
    migrated: sqlite3.Connection, table: str, column: str, bad_json: str
) -> None:
    _seed_full(migrated)
    with pytest.raises(sqlite3.IntegrityError):
        migrated.execute(
            f'UPDATE "{table}" SET "{column}" = ? WHERE id = ?',
            (bad_json, TABLE_SEED_IDS[table]),
        )
    assert migrated.in_transaction is False
    assert _foreign_key_violations(migrated) == []


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("sources", "locator"),
        ("sources", "ai_info"),
        ("knowledge_nodes", "description"),
        ("questions", "variation"),
        ("questions", "rubric"),
        ("audit_logs", "details"),
        ("knowledge_edges", "sources"),
        ("questions", "options"),
    ],
)
def test_json_columns_reject_json_literal_null(
    migrated: sqlite3.Connection, table: str, column: str
) -> None:
    _seed_full(migrated)
    with pytest.raises(sqlite3.IntegrityError):
        migrated.execute(
            f'UPDATE "{table}" SET "{column}" = ? WHERE id = ?',
            ("null", TABLE_SEED_IDS[table]),
        )
    assert migrated.in_transaction is False


def test_questions_variation_accepts_null_or_object(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "questions", _question(id="q-variation-null"))
    assert _row(migrated, "questions", "q-variation-null")["variation"] is None

    variation = json.dumps(
        {"parent_id": None, "variation_type": "original", "change_note": "原题"},
        ensure_ascii=False,
    )
    _insert(migrated, "questions", _question(id="q-variation-object", variation=variation))
    assert _row(migrated, "questions", "q-variation-object")["variation"] == variation

    # 可更新回 NULL（非变式题），也可再写入合法 object。
    migrated.execute("UPDATE questions SET variation = NULL WHERE id = ?", ("q-variation-object",))
    assert _row(migrated, "questions", "q-variation-object")["variation"] is None
    migrated.execute(
        "UPDATE questions SET variation = ? WHERE id = ?", (variation, "q-variation-object")
    )
    assert _row(migrated, "questions", "q-variation-object")["variation"] == variation


# ---------------------------------------------------------------------------
# 外键：非法引用拒绝、ON DELETE CASCADE、parent_id 自引用
# ---------------------------------------------------------------------------


def test_knowledge_edges_rejects_missing_node(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-a", name="节点甲"))
    for overrides in (
        {"id": "edge-missing-to", "from_node_id": "node-a", "to_node_id": "missing-node"},
        {"id": "edge-missing-from", "from_node_id": "missing-node", "to_node_id": "node-a"},
        {"id": "edge-missing-both", "from_node_id": "missing-a", "to_node_id": "missing-b"},
    ):
        with pytest.raises(sqlite3.IntegrityError):
            _insert(migrated, "knowledge_edges", _edge(**overrides))
    assert _count(migrated, "knowledge_edges") == 0
    assert _foreign_key_violations(migrated) == []


def test_knowledge_nodes_rejects_missing_parent(migrated: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(
            migrated,
            "knowledge_nodes",
            _node(id="node-orphan", parent_id="missing-parent"),
        )
    assert _count(migrated, "knowledge_nodes") == 0

    _insert(migrated, "knowledge_nodes", _node(id="node-root", name="根节点"))
    _insert(migrated, "knowledge_nodes", _node(id="node-child", parent_id="node-root"))
    assert _row(migrated, "knowledge_nodes", "node-child")["parent_id"] == "node-root"
    assert _foreign_key_violations(migrated) == []


def test_knowledge_nodes_parent_is_not_cascade_deleted(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-root", name="根节点"))
    _insert(migrated, "knowledge_nodes", _node(id="node-child", parent_id="node-root"))
    with pytest.raises(sqlite3.IntegrityError):
        migrated.execute("DELETE FROM knowledge_nodes WHERE id = ?", ("node-root",))
    assert _ids(migrated, "knowledge_nodes") == {"node-root", "node-child"}

    migrated.execute("DELETE FROM knowledge_nodes WHERE id = ?", ("node-child",))
    migrated.execute("DELETE FROM knowledge_nodes WHERE id = ?", ("node-root",))
    assert _count(migrated, "knowledge_nodes") == 0


def test_sessions_rejects_missing_user(migrated: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "sessions", _session(user_id="missing-user"))
    assert _count(migrated, "sessions") == 0


def test_rubrics_rejects_missing_question(migrated: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "rubrics", _rubric(question_id="missing-question"))
    assert _count(migrated, "rubrics") == 0


def test_deleting_user_cascades_sessions(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "users", _user())
    _insert(migrated, "users", _user(id="user-2", username="placeholder-user-2"))
    _insert(migrated, "sessions", _session())
    _insert(
        migrated,
        "sessions",
        _session(id="session-2", user_id="user-2", token_hash=TOKEN_HASH_B),
    )
    assert _count(migrated, "sessions") == 2

    migrated.execute("DELETE FROM users WHERE id = ?", ("user-1",))
    assert _ids(migrated, "sessions") == {"session-2"}
    assert _ids(migrated, "users") == {"user-2"}

    migrated.execute("DELETE FROM users WHERE id = ?", ("user-2",))
    assert _count(migrated, "sessions") == 0
    assert _count(migrated, "users") == 0
    assert _foreign_key_violations(migrated) == []


def test_deleting_knowledge_node_cascades_edges(migrated: sqlite3.Connection) -> None:
    for node_id in ("node-a", "node-b", "node-c"):
        _insert(migrated, "knowledge_nodes", _node(id=node_id, name=f"节点-{node_id}"))
    _insert(
        migrated,
        "knowledge_edges",
        _edge(id="edge-ab", from_node_id="node-a", to_node_id="node-b", relation_type="contains"),
    )
    _insert(
        migrated,
        "knowledge_edges",
        _edge(
            id="edge-bc",
            from_node_id="node-b",
            to_node_id="node-c",
            relation_type="prerequisite",
        ),
    )
    _insert(
        migrated,
        "knowledge_edges",
        _edge(id="edge-ca", from_node_id="node-c", to_node_id="node-a", relation_type="successor"),
    )
    assert _count(migrated, "knowledge_edges") == 3

    # 删除 node-b：作为终点的 edge-ab 与作为起点的 edge-bc 都应级联删除，edge-ca 保留。
    migrated.execute("DELETE FROM knowledge_nodes WHERE id = ?", ("node-b",))
    assert _ids(migrated, "knowledge_edges") == {"edge-ca"}
    assert _ids(migrated, "knowledge_nodes") == {"node-a", "node-c"}

    migrated.execute("DELETE FROM knowledge_nodes WHERE id = ?", ("node-a",))
    assert _count(migrated, "knowledge_edges") == 0
    assert _ids(migrated, "knowledge_nodes") == {"node-c"}
    assert _foreign_key_violations(migrated) == []


def test_deleting_question_cascades_rubrics(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "questions", _question(id="q-1"))
    _insert(migrated, "questions", _question(id="q-2"))
    _insert(migrated, "rubrics", _rubric(id="rubric-q1-v1", question_id="q-1", version=1))
    _insert(migrated, "rubrics", _rubric(id="rubric-q1-v2", question_id="q-1", version=2))
    _insert(migrated, "rubrics", _rubric(id="rubric-q2-v1", question_id="q-2", version=1))
    _insert(migrated, "rubrics", _rubric(id="rubric-generic", version=1))
    assert _count(migrated, "rubrics") == 4

    migrated.execute("DELETE FROM questions WHERE id = ?", ("q-1",))
    assert _ids(migrated, "rubrics") == {"rubric-q2-v1", "rubric-generic"}

    migrated.execute("DELETE FROM questions WHERE id = ?", ("q-2",))
    assert _ids(migrated, "rubrics") == {"rubric-generic"}
    assert _foreign_key_violations(migrated) == []


# ---------------------------------------------------------------------------
# 唯一约束与主键
# ---------------------------------------------------------------------------


def test_primary_key_rejects_duplicate_id(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "sources", _source())
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "sources", _source(name="另一份样例"))
    assert _count(migrated, "sources") == 1


def test_users_username_is_unique(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "users", _user())
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "users", _user(id="user-duplicate", username="placeholder-user"))
    assert _ids(migrated, "users") == {"user-1"}


def test_sessions_token_hash_is_unique(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "users", _user())
    _insert(migrated, "users", _user(id="user-2", username="placeholder-user-2"))
    _insert(migrated, "sessions", _session())
    with pytest.raises(sqlite3.IntegrityError):
        _insert(
            migrated,
            "sessions",
            _session(id="session-duplicate", user_id="user-2", token_hash=TOKEN_HASH_A),
        )
    assert _ids(migrated, "sessions") == {"session-1"}


def test_knowledge_edges_unique_from_to_relation_type(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "knowledge_nodes", _node(id="node-a", name="节点甲"))
    _insert(migrated, "knowledge_nodes", _node(id="node-b", name="节点乙"))
    _insert(
        migrated,
        "knowledge_edges",
        _edge(
            id="edge-1", from_node_id="node-a", to_node_id="node-b", relation_type="prerequisite"
        ),
    )
    with pytest.raises(sqlite3.IntegrityError):
        _insert(
            migrated,
            "knowledge_edges",
            _edge(
                id="edge-duplicate",
                from_node_id="node-a",
                to_node_id="node-b",
                relation_type="prerequisite",
            ),
        )
    assert _ids(migrated, "knowledge_edges") == {"edge-1"}

    # 同一对节点、不同关系类型可共存；反向的同类型边也不在唯一约束内。
    _insert(
        migrated,
        "knowledge_edges",
        _edge(
            id="edge-other-type",
            from_node_id="node-a",
            to_node_id="node-b",
            relation_type="successor",
        ),
    )
    _insert(
        migrated,
        "knowledge_edges",
        _edge(
            id="edge-reversed",
            from_node_id="node-b",
            to_node_id="node-a",
            relation_type="prerequisite",
        ),
    )
    assert _ids(migrated, "knowledge_edges") == {"edge-1", "edge-other-type", "edge-reversed"}


def test_rubrics_unique_question_and_version(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "questions", _question(id="q-1"))
    _insert(migrated, "questions", _question(id="q-2"))
    _insert(migrated, "rubrics", _rubric(id="rubric-q1-v1", question_id="q-1", version=1))
    with pytest.raises(sqlite3.IntegrityError):
        _insert(
            migrated,
            "rubrics",
            _rubric(id="rubric-q1-v1-dup", question_id="q-1", version=1),
        )
    assert _ids(migrated, "rubrics") == {"rubric-q1-v1"}

    # 同题不同版本、不同题相同版本均可；question_id 为 NULL 的通用细则不受唯一约束限制。
    _insert(migrated, "rubrics", _rubric(id="rubric-q1-v2", question_id="q-1", version=2))
    _insert(migrated, "rubrics", _rubric(id="rubric-q2-v1", question_id="q-2", version=1))
    _insert(migrated, "rubrics", _rubric(id="rubric-generic-1", version=1))
    _insert(migrated, "rubrics", _rubric(id="rubric-generic-2", version=1))
    assert _ids(migrated, "rubrics") == {
        "rubric-q1-v1",
        "rubric-q1-v2",
        "rubric-q2-v1",
        "rubric-generic-1",
        "rubric-generic-2",
    }


def test_jobs_idempotency_key_is_unique_but_nullable(migrated: sqlite3.Connection) -> None:
    _insert(migrated, "jobs", _job(id="job-1"))
    _insert(migrated, "jobs", _job(id="job-2"))
    _insert(migrated, "jobs", _job(id="job-3", idempotency_key="idempotency-placeholder-1"))
    with pytest.raises(sqlite3.IntegrityError):
        _insert(migrated, "jobs", _job(id="job-4", idempotency_key="idempotency-placeholder-1"))
    assert _ids(migrated, "jobs") == {"job-1", "job-2", "job-3"}

    _insert(migrated, "jobs", _job(id="job-5", idempotency_key="idempotency-placeholder-2"))
    assert _ids(migrated, "jobs") == {"job-1", "job-2", "job-3", "job-5"}


# ---------------------------------------------------------------------------
# down 回滚与往返
# ---------------------------------------------------------------------------


def test_rollback_and_reapply_round_trip(migrated: sqlite3.Connection, migration_dir: Path) -> None:
    _seed_full(migrated)
    assert _foreign_key_violations(migrated) == []

    # 只回滚 0002：10 张业务表与全部显式索引消失，app_meta 与迁移记录 0001 保留。
    assert rollback_last(migrated, migrations_dir=migration_dir) == 2
    assert migrated.in_transaction is False
    assert _table_names(migrated) == {"app_meta", "schema_migrations"}
    remaining_versions = [
        row["version"]
        for row in migrated.execute("SELECT version FROM schema_migrations ORDER BY version")
    ]
    assert remaining_versions == [1]
    index_names = {
        row["name"]
        for row in migrated.execute("SELECT name FROM sqlite_master WHERE type = 'index'")
    }
    assert index_names.isdisjoint(EXPECTED_INDEXES)
    assert _foreign_key_violations(migrated) == []

    # 可重新 apply，表与约束恢复并可继续写入。
    assert apply_migrations(migrated, migrations_dir=migration_dir) == [2]
    assert set(BUSINESS_TABLES) <= _table_names(migrated)
    _seed_full(migrated)
    assert _count(migrated, "sessions") == 1
    assert _count(migrated, "knowledge_nodes") == 2
    assert _foreign_key_violations(migrated) == []

    # 再逐次回滚到空库：先 0002，再 0001；app_meta 随 0001 消失，记录清空，再回滚返回 None。
    assert rollback_last(migrated, migrations_dir=migration_dir) == 2
    assert rollback_last(migrated, migrations_dir=migration_dir) == 1
    assert migrated.in_transaction is False
    assert _table_names(migrated) == {"schema_migrations"}
    assert migrated.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0
    assert rollback_last(migrated, migrations_dir=migration_dir) is None

    # 空库后仍可完整重新 apply。
    assert apply_migrations(migrated, migrations_dir=migration_dir) == [1, 2]
    assert set(BUSINESS_TABLES) <= _table_names(migrated)
    assert "app_meta" in _table_names(migrated)
    assert _foreign_key_violations(migrated) == []
