"""TASK-S1-D7-02：第一周周验收冒烟（离线、全部 tmp_path，不写仓库 DB）。

一条命令验证本周交付的关键闭环：
- health / capabilities（自建实例、不可推送、features 为空）
- 默认注册表 0001→0004 全量迁移、31 张表（25 张第一周 + 0004 新增 6 张；含 app_meta +
  schema_migrations + memories_fts 虚表 + 4 张影子表）、外键检查、逐次回滚 4/3/2/1/None 与再次 apply
- AI 契约 5 个 schema（元校验、$id 命名、无明文 api_key 属性）与 12 个 schema 全量合法
- AI 表骨架（ai_providers 无 api_key 列、memories 条件约束、memories_fts 中文子串命中、
  memory_settings 默认行、ai_baselines.signature 非空）
- sources / knowledge / questions / reviews / jobs 各一条最小闭环 smoke
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.auth import hash_session_token
from app.db import apply_migrations, connect, load_migrations, rollback_last
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = REPO_ROOT / "shared" / "schemas"
AI_SCHEMA_NAMES: tuple[str, ...] = (
    "ai_provider_config",
    "model_route",
    "prompt_template",
    "memory_item",
    "ai_baseline_package",
)
ALL_SCHEMA_NAMES: tuple[str, ...] = (
    "source",
    "knowledge_node",
    "knowledge_edge",
    "question",
    "question_type",
    "rubric",
    "audit_log",
    *AI_SCHEMA_NAMES,
)

BUSINESS_TABLES: frozenset[str] = frozenset(
    {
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
    }
)
AI_TABLES: frozenset[str] = frozenset(
    {
        "ai_providers",
        "ai_model_routes",
        "prompt_templates",
        "prompt_versions",
        "memory_settings",
        "memories",
        "ai_baselines",
        "ai_usage_logs",
    }
)
FTS_OBJECTS: frozenset[str] = frozenset(
    {
        "memories_fts",
        "memories_fts_config",
        "memories_fts_data",
        "memories_fts_docsize",
        "memories_fts_idx",
    }
)
#: 第二周迁移 0004_week2_pipeline 新增的 6 张表（录入管线 + 资产 + 教学路径配置）。
WEEK2_TABLES: frozenset[str] = frozenset(
    {
        "assets",
        "figures",
        "ingest_batches",
        "ingest_pages",
        "ingest_items",
        "teaching_paths",
    }
)


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """临时数据库路径，并设置 Q1_DB_PATH 供应用工厂读取。"""
    for name in ("Q1_INSTANCE_ROLE", "Q1_UPSTREAM_PUBLISH", "Q1_DB_PATH"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "week1-acceptance.db"
    monkeypatch.setenv("Q1_DB_PATH", str(path))
    return path


@pytest.fixture
def week1_client(db_path: Path) -> Iterator[TestClient]:
    """用临时 DB 创建应用实例的 TestClient（不触碰仓库默认 DB）。"""
    with TestClient(create_app()) as client:
        yield client


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def _seed_user(db_path: Path, user_id: str, role: str) -> None:
    """直接 SQL 插入 users 行及对应的确定性测试会话（password_hash 仅占位，不含真实密钥）。

    会话令牌为 ``test-token-<user_id>``，库中只存其 SHA-256 摘要；``expires_at`` 取远期时间，
    使该用户可直接以 ``Authorization: Bearer test-token-<user_id>`` 调用把关台写路由。
    """
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        now = "2026-12-31T00:00:00.000+00:00"
        token = f"test-token-{user_id}"
        conn.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, user_id, "REPLACE_ME", role, now, now),
        )
        conn.execute(
            "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, revoked_at) "
            "VALUES (?, ?, ?, ?, ?, NULL)",
            (
                f"ses_{user_id}",
                user_id,
                hash_session_token(token),
                "2099-01-01T00:00:00.000+00:00",
                now,
            ),
        )
    finally:
        conn.close()


def _bearer(user_id: str) -> dict[str, str]:
    """返回该测试用户的 Bearer 认证请求头（令牌与 ``_seed_user`` 写入的会话对应）。"""
    return {"Authorization": f"Bearer test-token-{user_id}"}


# ---------------------------------------------------------------------------
# 健康检查与能力协商
# ---------------------------------------------------------------------------


def test_week1_health_and_capabilities(week1_client: TestClient) -> None:
    health = week1_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": "0.1.0"}

    caps = week1_client.get("/api/v1/capabilities")
    assert caps.status_code == 200
    assert caps.json() == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }


# ---------------------------------------------------------------------------
# 迁移全量往返
# ---------------------------------------------------------------------------


def test_week1_migrations_roundtrip(tmp_path: Path) -> None:
    """S1 周验收（历史子集）：仅 0001→0004（含第二周新增 0004 的 6 张表），逐次回滚再重放。

    S3 起默认注册表新增 0005+ 迁移；本历史验收固定为当时的 0001～0004 子集，
    不随之后新增迁移改变（全量迁移的往返由后续验收/测试覆盖）。
    """
    conn = connect(tmp_path / "roundtrip.db")
    legacy = [migration for migration in load_migrations() if migration.version <= 4]
    try:
        assert apply_migrations(conn, migrations=legacy) == [1, 2, 3, 4]
        tables = _table_names(conn)
        assert BUSINESS_TABLES <= tables
        assert AI_TABLES <= tables
        assert FTS_OBJECTS <= tables
        assert WEEK2_TABLES <= tables
        assert {"app_meta", "schema_migrations"} <= tables
        # 18 业务/AI 表 + 6 张第二周表 + app_meta + schema_migrations +
        # memories_fts 虚表 + 4 张影子表
        assert (
            len(
                BUSINESS_TABLES
                | AI_TABLES
                | FTS_OBJECTS
                | WEEK2_TABLES
                | {"app_meta", "schema_migrations"}
            )
            == 31
        )
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert apply_migrations(conn, migrations=legacy) == []

        assert rollback_last(conn, migrations=legacy) == 4
        tables_after_4 = _table_names(conn)
        assert not (WEEK2_TABLES & tables_after_4)
        assert AI_TABLES <= tables_after_4
        assert BUSINESS_TABLES <= tables_after_4

        assert rollback_last(conn, migrations=legacy) == 3
        tables_after_3 = _table_names(conn)
        assert not (AI_TABLES & tables_after_3)
        assert not (FTS_OBJECTS & tables_after_3)
        assert BUSINESS_TABLES <= tables_after_3
        assert "app_meta" in tables_after_3

        assert rollback_last(conn, migrations=legacy) == 2
        tables_after_2 = _table_names(conn)
        assert not (BUSINESS_TABLES & tables_after_2)
        assert "app_meta" in tables_after_2

        assert rollback_last(conn, migrations=legacy) == 1
        assert "app_meta" not in _table_names(conn)
        assert rollback_last(conn) is None

        assert apply_migrations(conn, migrations=legacy) == [1, 2, 3, 4]
        assert AI_TABLES <= _table_names(conn)
        assert WEEK2_TABLES <= _table_names(conn)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# AI 契约与表骨架
# ---------------------------------------------------------------------------


def test_week1_all_contract_schemas_valid() -> None:
    files = sorted(SCHEMAS_DIR.glob("*.schema.json"))
    assert len(files) == len(ALL_SCHEMA_NAMES) == 12
    names = {path.name.removesuffix(".schema.json") for path in files}
    assert names == set(ALL_SCHEMA_NAMES)

    for path in files:
        schema: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        name = path.name.removesuffix(".schema.json")
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["$id"] == f"urn:q1:schema:{name}:v1"
        assert schema.get("type") == "object"


def test_week1_ai_schemas_have_no_plaintext_api_key_property() -> None:
    for name in AI_SCHEMA_NAMES:
        schema: dict[str, Any] = json.loads(
            (SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8")
        )
        Draft202012Validator.check_schema(schema)
        assert "api_key" not in schema.get("properties", {})
        raw = json.dumps(schema, ensure_ascii=False)
        assert '"api_key"' not in raw

    provider: dict[str, Any] = json.loads(
        (SCHEMAS_DIR / "ai_provider_config.schema.json").read_text(encoding="utf-8")
    )
    props = provider["properties"]
    assert "api_key_ref" in props
    assert provider.get("additionalProperties") is False


def test_week1_ai_table_skeleton(tmp_path: Path) -> None:
    conn = connect(tmp_path / "ai-skeleton.db")
    try:
        apply_migrations(conn)
        provider_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(ai_providers)").fetchall()
        }
        assert "api_key" not in provider_columns
        assert "api_key_ref" in provider_columns

        # memory_settings 默认行
        row = conn.execute(
            "SELECT id, provider, require_confirmation FROM memory_settings"
        ).fetchone()
        assert row is not None
        assert row["id"] == 1
        assert row["provider"] == "builtin"
        assert row["require_confirmation"] == 1

        now = "2026-12-31T00:00:00.000+00:00"
        conn.execute(
            "INSERT INTO ai_providers (id, name, base_url, api_key_ref, default_model, models, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "aip_w1",
                "week1-provider",
                "https://example.invalid/v1",
                "server_credential:aip_w1",
                "REPLACE_ME",
                '["REPLACE_ME"]',
                now,
                now,
            ),
        )

        # memories：project 级种子记忆必须 source=baseline 且 owner 为 NULL
        conn.execute(
            "INSERT INTO memories (id, scope, type, content, source) VALUES (?, ?, ?, ?, ?)",
            ("mem_w1", "project", "fact", "平面向量与数乘", "baseline"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO memories (id, scope, type, content, source) VALUES (?, ?, ?, ?, ?)",
                ("mem_bad", "project", "fact", "错误种子", "user"),
            )

        # FTS5 trigram：中文 ≥3 字子串命中；删除后不再命中
        hits = conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ?", ("平面向",)
        ).fetchall()
        assert len(hits) == 1
        conn.execute("DELETE FROM memories WHERE id = ?", ("mem_w1",))
        hits_after = conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ?", ("平面向",)
        ).fetchall()
        assert hits_after == []

        # ai_baselines.signature 非空（默认占位 REPLACE_ME，空串被 CHECK 拒绝）
        conn.execute(
            "INSERT INTO ai_baselines (version, min_client_version, min_server_version) "
            "VALUES (?, ?, ?)",
            ("ai-baseline-v1.0.0", "0.1.0", "0.1.0"),
        )
        signature = conn.execute(
            "SELECT signature FROM ai_baselines WHERE version = ?", ("ai-baseline-v1.0.0",)
        ).fetchone()["signature"]
        assert signature == "REPLACE_ME"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO ai_baselines (version, min_client_version, min_server_version, "
                "signature) VALUES (?, ?, ?, ?)",
                ("ai-baseline-v1.0.1", "0.1.0", "0.1.0", ""),
            )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 各模块最小闭环 smoke
# ---------------------------------------------------------------------------


def test_week1_sources_smoke(week1_client: TestClient) -> None:
    created = week1_client.post(
        "/api/v1/sources",
        json={
            "level": "A",
            "source_type": "textbook",
            "name": "人教版 2019 选择性必修第一册",
            "entered_by": "u_w1",
        },
    )
    assert created.status_code == 201, created.text
    source = created.json()
    assert source["status"] == "draft"
    assert source["usage_scope"] == "local_only"

    source_id = source["id"]
    assert week1_client.get(f"/api/v1/sources/{source_id}").status_code == 200
    patched = week1_client.patch(f"/api/v1/sources/{source_id}", json={"usage_scope": "personal"})
    assert patched.status_code == 200
    assert patched.json()["usage_scope"] == "personal"
    assert week1_client.delete(f"/api/v1/sources/{source_id}").status_code == 204
    assert week1_client.get(f"/api/v1/sources/{source_id}").status_code == 404


def test_week1_knowledge_smoke(week1_client: TestClient) -> None:
    parent = week1_client.post(
        "/api/v1/knowledge-nodes",
        json={"name": "动量守恒定律", "subject": "physics", "node_type": "chapter"},
    )
    assert parent.status_code == 201, parent.text
    child = week1_client.post(
        "/api/v1/knowledge-nodes",
        json={
            "name": "动量",
            "subject": "physics",
            "node_type": "knowledge_point",
            "parent_id": parent.json()["id"],
        },
    )
    assert child.status_code == 201, child.text

    edge = week1_client.post(
        "/api/v1/knowledge-edges",
        json={
            "from_node_id": parent.json()["id"],
            "to_node_id": child.json()["id"],
            "relation_type": "contains",
        },
    )
    assert edge.status_code == 201, edge.text
    assert week1_client.get(f"/api/v1/knowledge-edges/{edge.json()['id']}").status_code == 200

    # 有子节点不能删父节点
    blocked = week1_client.delete(f"/api/v1/knowledge-nodes/{parent.json()['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "KNOWLEDGE_NODE_HAS_CHILDREN"

    assert week1_client.delete(f"/api/v1/knowledge-edges/{edge.json()['id']}").status_code == 204
    assert week1_client.delete(f"/api/v1/knowledge-nodes/{child.json()['id']}").status_code == 204
    assert week1_client.delete(f"/api/v1/knowledge-nodes/{parent.json()['id']}").status_code == 204


def test_week1_questions_smoke(week1_client: TestClient) -> None:
    payload = {
        "subject": "math",
        "question_form": "choice",
        "stem": {"text": "已知向量 a=(1,2)，b=(3,4)，则 a·b=？", "latex": [], "figure_refs": []},
        "answer": "11",
        "options": [
            {"key": "A", "content": "7"},
            {"key": "B", "content": "10"},
            {"key": "C", "content": "11"},
            {"key": "D", "content": "14"},
        ],
    }
    created = week1_client.post("/api/v1/questions", json=payload)
    assert created.status_code == 201, created.text
    question = created.json()
    assert question["status"] == "draft"
    assert len(question["content_hash"]) == 64

    duplicate = week1_client.post("/api/v1/questions", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "QUESTION_DUPLICATE"
    assert duplicate.json()["error"]["details"]["existing_id"] == question["id"]

    listed = week1_client.get(
        "/api/v1/questions", params={"content_hash": question["content_hash"]}
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [question["id"]]

    patched = week1_client.patch(
        f"/api/v1/questions/{question['id']}", json={"difficulty": "medium"}
    )
    assert patched.status_code == 200
    assert patched.json()["difficulty"] == "medium"
    assert patched.json()["content_hash"] == question["content_hash"]
    assert week1_client.delete(f"/api/v1/questions/{question['id']}").status_code == 204


def test_week1_reviews_smoke(week1_client: TestClient, db_path: Path) -> None:
    _seed_user(db_path, "u_admin_w1", "admin")
    _seed_user(db_path, "u_member_w1", "member")

    created = week1_client.post(
        "/api/v1/sources",
        json={
            "level": "A",
            "source_type": "textbook",
            "name": "周验收出处",
            "entered_by": "u_member_w1",
        },
    )
    assert created.status_code == 201, created.text
    source_id = created.json()["id"]

    # 缺 Bearer 401；member 提交 200；member 越权 decide 403
    no_actor = week1_client.post(f"/api/v1/reviews/source/{source_id}/submit")
    assert no_actor.status_code == 401
    assert no_actor.json()["error"]["code"] == "UNAUTHENTICATED"

    submitted = week1_client.post(
        f"/api/v1/reviews/source/{source_id}/submit",
        headers=_bearer("u_member_w1"),
    )
    assert submitted.status_code == 200, submitted.text
    body = submitted.json()
    assert body["status"] == "pending_review"
    assert body["version"] == 2
    assert body["audit_log"]["action"] == "submit_review"
    assert body["audit_log"]["decision"] == "pending"

    forbidden = week1_client.post(
        f"/api/v1/reviews/source/{source_id}/decide",
        json={"decision": "approved"},
        headers=_bearer("u_member_w1"),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    decided = week1_client.post(
        f"/api/v1/reviews/source/{source_id}/decide",
        json={"decision": "approved", "comment": "周验收通过"},
        headers=_bearer("u_admin_w1"),
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    assert decided.json()["version"] == 3
    assert decided.json()["audit_log"]["action"] == "approve"
    assert decided.json()["audit_log"]["decision"] == "approved"
    assert decided.json()["audit_log"]["reviewed_by"] == "u_admin_w1"

    # source 的版次字符串不受审核流转影响
    source = week1_client.get(f"/api/v1/sources/{source_id}").json()
    assert source["status"] == "approved"
    assert source["version"] is None

    logs = week1_client.get("/api/v1/reviews/audit-logs", params={"target_id": source_id})
    assert logs.status_code == 200
    items = logs.json()["items"]
    # 审计列表按 id（随机 uuid）升序，不保证按时间顺序
    assert sorted(item["action"] for item in items) == ["approve", "submit_review"]
    assert {item["target_id"] for item in items} == {source_id}
    assert week1_client.get(f"/api/v1/reviews/audit-logs/{items[0]['id']}").status_code == 200

    pending = week1_client.get("/api/v1/reviews/pending")
    assert pending.status_code == 200
    assert pending.json()["items"] == []


def test_week1_jobs_smoke(week1_client: TestClient, db_path: Path) -> None:
    from app.worker import JobWorker

    created = week1_client.post(
        "/api/v1/jobs",
        json={"type": "noop", "payload_ref": "week1-acceptance", "idempotency_key": "week1-key"},
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "queued"
    assert job["attempts"] == 0

    again = week1_client.post("/api/v1/jobs", json={"type": "noop", "idempotency_key": "week1-key"})
    assert again.status_code == 200
    assert again.json()["id"] == job["id"]

    worker = JobWorker(db_path)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["id"] == job["id"]
    assert result["status"] == "done"
    assert result["attempts"] == 1
    assert result["result_ref"] == "noop:ok"

    fetched = week1_client.get(f"/api/v1/jobs/{job['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "done"

    listed = week1_client.get("/api/v1/jobs", params={"status": "done"})
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [job["id"]]
