"""首日冒烟测试：一条命令离线验证 health、capabilities、迁移往返与契约校验。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app import __version__
from app.db import apply_migrations, connect, rollback_last

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = REPO_ROOT / "shared" / "schemas"


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def test_smoke_health(client: TestClient) -> None:
    """健康检查返回 200 与契约约定的最小字段。"""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_smoke_capabilities(client: TestClient) -> None:
    """默认配置下自建实例、不可推送、不声称任何 V3 能力。"""
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    assert response.json() == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }


def test_smoke_migration_roundtrip(tmp_path: Path) -> None:
    """迁移全部 up → 全部 down → 再次 up，数据库始终落在 tmp_path。"""
    conn = connect(tmp_path / "smoke.db")
    try:
        applied = apply_migrations(conn)
        assert applied, "默认迁移目录应至少包含 0001_init"
        assert {"app_meta", "schema_migrations"} <= _table_names(conn)
        assert apply_migrations(conn) == [], "重复迁移应幂等"

        rolled_back: list[int] = []
        while True:
            version = rollback_last(conn)
            if version is None:
                break
            rolled_back.append(version)
        assert rolled_back == sorted(applied, reverse=True)
        assert "app_meta" not in _table_names(conn)
        assert rollback_last(conn) is None

        assert apply_migrations(conn) == sorted(applied), "回滚后应能重新迁移"
        assert "app_meta" in _table_names(conn)
    finally:
        conn.close()


def test_smoke_contract_schemas_valid() -> None:
    """首批 12 个 JSON Schema 自身合法、命名合规，AI provider 无明文 api_key 字段。"""
    schema_files = sorted(SCHEMAS_DIR.glob("*.schema.json"))
    assert len(schema_files) == 12
    for path in schema_files:
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        name = path.name.removesuffix(".schema.json")
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["$id"] == f"urn:q1:schema:{name}:v1"

    provider = json.loads(
        (SCHEMAS_DIR / "ai_provider_config.schema.json").read_text(encoding="utf-8")
    )
    assert "api_key" not in provider["properties"]
    assert "api_key_ref" in provider["properties"]
