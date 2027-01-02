"""S3-D 收尾：新题型落库接入把关台（REVIEW_TARGETS + 审计 target_type + 迁移 0010）离线测试。

全部数据库与文件目录在 pytest ``tmp_path`` / 内存库；不读写真实 ``server/data``、``corpus/``，
不联网。账号经真实 ``/auth/register`` + ``/auth/login`` 创建（首个 admin、其后 member）；
新题型经 ``POST /api/v1/new-question-types`` 自建（引用一道测试内自建并置 approved 的题）。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect, load_migrations, rollback_last

API = "/api/v1"
AUTH = f"{API}/auth"
REVIEWS = f"{API}/reviews"
_PASSWORD = "S3-gate-test-passw0rd"
_NOW = "2027-01-01T00:00:00.000+00:00"
_AUDIT_COLS = (
    "id, target_type, target_id, action, submitted_by, reviewed_by, decision, comment, "
    "details, target_version, created_at"
)


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> dict[str, Path]:
    """把 Q1_DB_PATH/Q1_FILES_DIR 指向 tmp_path，返回路径。"""
    db_path = tmp_path / "s3-gate-test.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    return {"db_path": db_path, "files_dir": files_dir}


@pytest.fixture()
def client(env: dict[str, Path]) -> Iterator[TestClient]:
    """用 tmp_path 独立数据库新建应用实例的 TestClient（s3_d 由 main.create_app 挂载）。"""
    from app.main import create_app

    application = create_app()
    with TestClient(application) as test_client:
        yield test_client


def _db(env: dict[str, Path]) -> sqlite3.Connection:
    conn = connect(env["db_path"])
    apply_migrations(conn)
    return conn


def _fetchall(env: dict[str, Path], sql: str, params: tuple[object, ...] = ()) -> list[sqlite3.Row]:
    conn = _db(env)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _execute(env: dict[str, Path], sql: str, params: tuple[object, ...] = ()) -> None:
    conn = _db(env)
    try:
        conn.execute(sql, params)
    finally:
        conn.close()


def _account(client: TestClient, username: str) -> dict[str, Any]:
    response = client.post(f"{AUTH}/register", json={"username": username, "password": _PASSWORD})
    assert response.status_code == 201, response.text
    registered: dict[str, Any] = response.json()
    response = client.post(f"{AUTH}/login", json={"username": username, "password": _PASSWORD})
    assert response.status_code == 200, response.text
    token = str(response.json()["token"])
    return {
        "id": registered["id"],
        "username": username,
        "role": registered["role"],
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest.fixture()
def alice(client: TestClient) -> dict[str, Any]:
    """首个注册用户（admin）。"""
    account = _account(client, "gate_alice")
    assert account["role"] == "admin"
    return account


@pytest.fixture()
def bob(client: TestClient, alice: dict[str, Any]) -> dict[str, Any]:
    """第二个注册用户（member）。"""
    del alice
    account = _account(client, "gate_bob")
    assert account["role"] == "member"
    return account


def _approved_question(client: TestClient, env: dict[str, Path]) -> str:
    """公开 POST /questions 建一道自建选择题，再（仅测试种子）置 approved。"""
    payload: dict[str, Any] = {
        "subject": "physics",
        "question_form": "choice",
        "stem": {
            "text": f"自建新题型来源题 {uuid.uuid4().hex[:12]}",
            "latex": [],
            "figure_refs": [],
        },
        "options": [{"key": "A", "content": "选项 A"}, {"key": "B", "content": "选项 B"}],
        "answer": "A",
        "difficulty": "basic",
        "knowledge_points": [],
        "question_types": [],
    }
    response = client.post(f"{API}/questions", json=payload)
    assert response.status_code == 201, response.text
    question_id = str(response.json()["id"])
    _execute(env, "UPDATE questions SET status = 'approved' WHERE id = ?", (question_id,))
    return question_id


def _nqt_body(source_ids: list[str], **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "自建新题型：情境建模",
        "chapter": "ch1",
        "category": "新情境",
        "source_question_ids": source_ids,
        "new_where": "以真实情境包装动量守恒。",
        "test_what": "考查守恒条件与过程分析。",
        "how_to_solve": "先选系统，再判守恒，最后列式。",
        "related_question_type_ids": [],
        "sources": ["src-self-1"],
    }
    body.update(overrides)
    return body


def _create_nqt(
    client: TestClient, env: dict[str, Path], headers: dict[str, str]
) -> dict[str, Any]:
    question_id = _approved_question(client, env)
    response = client.post(
        f"{API}/new-question-types", headers=headers, json=_nqt_body([question_id])
    )
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def _audits(env: dict[str, Path], nqt_id: str) -> list[sqlite3.Row]:
    return _fetchall(
        env,
        "SELECT action, decision, submitted_by, reviewed_by, target_version, target_type "
        "FROM audit_logs WHERE target_id = ? ORDER BY rowid",
        (nqt_id,),
    )


def test_nqt_review_lifecycle_approve(
    client: TestClient,
    env: dict[str, Path],
    alice: dict[str, Any],
    bob: dict[str, Any],
) -> None:
    """建（alice）→ 提交（bob）→ 待审列表带摘要 → 通过（alice）→ 已通过不可再改 → 审计。"""
    created = _create_nqt(client, env, alice["headers"])
    nqt_id = created["id"]
    assert created["status"] == "draft"
    assert created["version"] == 1

    response = client.post(f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "pending_review"
    assert body["version"] == 2
    assert body["target_type"] == "new_question_type"

    pending = client.get(
        f"{REVIEWS}/pending", params={"include_meta": "true"}, headers=alice["headers"]
    )
    assert pending.status_code == 200, pending.text
    rows = [
        item
        for item in pending.json()["items"]
        if item["target_type"] == "new_question_type" and item["target_id"] == nqt_id
    ]
    assert len(rows) == 1
    assert rows[0]["title"] == created["title"]
    assert rows[0]["summary"]

    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/decide",
        headers=alice["headers"],
        json={"decision": "approved", "comment": "通过"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["version"] == 3

    # 所有权收紧（S3-V S1）：非创建者且非管理员（bob）→ 403 FORBIDDEN。
    response = client.patch(
        f"{API}/new-question-types/{nqt_id}", headers=bob["headers"], json={"title": "改标题"}
    )
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"
    # 创建者/管理员可改，但已通过 → 状态机拒绝 409 CONTENT_NOT_EDITABLE（状态只经把关台流转）。
    response = client.patch(
        f"{API}/new-question-types/{nqt_id}", headers=alice["headers"], json={"title": "改标题"}
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "CONTENT_NOT_EDITABLE"

    audits = _audits(env, nqt_id)
    actions = [row["action"] for row in audits]
    assert "create_new_question_type" in actions
    assert "submit_review" in actions
    assert "approve" in actions
    assert all(row["target_type"] == "new_question_type" for row in audits)
    submit_row = next(row for row in audits if row["action"] == "submit_review")
    assert submit_row["submitted_by"] == bob["id"]
    assert submit_row["decision"] == "pending"
    approve_row = next(row for row in audits if row["action"] == "approve")
    assert approve_row["reviewed_by"] == alice["id"]
    assert approve_row["decision"] == "approved"

    # 审计查询按新 target_type 过滤可见。
    response = client.get(
        f"{REVIEWS}/audit-logs",
        params={"target_type": "new_question_type", "target_id": nqt_id},
        headers=alice["headers"],
    )
    assert response.status_code == 200, response.text
    page = response.json()
    items = page["items"] if isinstance(page, dict) else page
    assert len(items) == len(audits)


def test_nqt_member_cannot_decide(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any], bob: dict[str, Any]
) -> None:
    """member（bob）提交后自己 decide → 403 FORBIDDEN（仅 admin 可决定）。"""
    nqt_id = _create_nqt(client, env, alice["headers"])["id"]
    assert (
        client.post(
            f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"]
        ).status_code
        == 200
    )
    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/decide",
        headers=bob["headers"],
        json={"decision": "approved"},
    )
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"
    rows = _fetchall(env, "SELECT status, version FROM new_question_types WHERE id = ?", (nqt_id,))
    assert rows[0]["status"] == "pending_review"
    assert rows[0]["version"] == 2


def test_nqt_self_review_forbidden(
    client: TestClient, env: dict[str, Path], alice: dict[str, Any]
) -> None:
    """admin（alice）自己提交的新题型自己 decide → 403 SELF_REVIEW_FORBIDDEN。"""
    nqt_id = _create_nqt(client, env, alice["headers"])["id"]
    assert (
        client.post(
            f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=alice["headers"]
        ).status_code
        == 200
    )
    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/decide",
        headers=alice["headers"],
        json={"decision": "approved"},
    )
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "SELF_REVIEW_FORBIDDEN"
    rows = _fetchall(env, "SELECT status FROM new_question_types WHERE id = ?", (nqt_id,))
    assert rows[0]["status"] == "pending_review"


def test_nqt_reject_edit_resubmit_approve(
    client: TestClient,
    env: dict[str, Path],
    alice: dict[str, Any],
    bob: dict[str, Any],
) -> None:
    """bob 建 → 提交 → alice 驳回 → bob 仍可编辑（version+1）→ 再提交 → alice 通过。"""
    nqt_id = _create_nqt(client, env, bob["headers"])["id"]
    assert (
        client.post(
            f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"]
        ).status_code
        == 200
    )
    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/decide",
        headers=alice["headers"],
        json={"decision": "rejected", "comment": "请补充说明"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"

    response = client.patch(
        f"{API}/new-question-types/{nqt_id}", headers=bob["headers"], json={"title": "改后的标题"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "改后的标题"
    edited_version = response.json()["version"]
    assert edited_version >= 4

    response = client.post(f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pending_review"

    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/decide",
        headers=alice["headers"],
        json={"decision": "approved"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"

    actions = [row["action"] for row in _audits(env, nqt_id)]
    assert actions.count("submit_review") == 2
    assert actions.count("reject") == 1
    assert actions.count("approve") == 1


def test_nqt_withdraw_and_archive(
    client: TestClient,
    env: dict[str, Path],
    alice: dict[str, Any],
    bob: dict[str, Any],
) -> None:
    """提交人撤回 → draft；再提交后 admin 撤回；通过后 archive → archived。"""
    nqt_id = _create_nqt(client, env, bob["headers"])["id"]

    assert (
        client.post(
            f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"]
        ).status_code
        == 200
    )
    response = client.post(f"{REVIEWS}/new_question_type/{nqt_id}/withdraw", headers=bob["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "draft"

    assert (
        client.post(
            f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"]
        ).status_code
        == 200
    )
    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/withdraw", headers=alice["headers"]
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "draft"

    assert (
        client.post(
            f"{REVIEWS}/new_question_type/{nqt_id}/submit", headers=bob["headers"]
        ).status_code
        == 200
    )
    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/decide",
        headers=alice["headers"],
        json={"decision": "approved"},
    )
    assert response.status_code == 200, response.text
    response = client.post(
        f"{REVIEWS}/new_question_type/{nqt_id}/archive", headers=alice["headers"]
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "archived"


def test_migration_0010_up_down_up_preserves_audit_rows(tmp_path: Path) -> None:
    """迁移 0010：up 回填历史 other 行；down 归并 other 并打原类型标记；再 up 恢复并去标记。"""
    conn = connect(tmp_path / "gate-migration.db")
    try:
        versions = apply_migrations(conn)
        assert 10 in versions
        assert [m.version for m in load_migrations()] == versions

        def insert(
            audit_id: str, target_type: str, target_version: int, details: str = "{}"
        ) -> None:
            conn.execute(
                f"INSERT INTO audit_logs ({_AUDIT_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    audit_id,
                    target_type,
                    "obj_1",
                    "submit_review",
                    "usr_1",
                    None,
                    "pending",
                    None,
                    details,
                    target_version,
                    _NOW,
                ),
            )

        insert("al_old", "other", 1)
        insert("al_nqt", "new_question_type", 2, '{"changed_fields":["title"]}')

        rolled_back = rollback_last(conn)
        assert rolled_back == 10
        rows = conn.execute(
            "SELECT id, target_type, details, target_version FROM audit_logs ORDER BY id"
        ).fetchall()
        assert [row["id"] for row in rows] == ["al_nqt", "al_old"]
        assert all(row["target_type"] == "other" for row in rows)
        by_id = {row["id"]: row for row in rows}
        assert by_id["al_old"]["details"] == "{}"
        assert by_id["al_nqt"]["target_version"] == 2
        assert json.loads(by_id["al_nqt"]["details"]) == {
            "changed_fields": ["title"],
            "original_target_type": "new_question_type",
        }
        indexes = {
            str(row["name"])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'audit_logs'"
            ).fetchall()
        }
        assert {"idx_audit_logs_target", "idx_audit_logs_created_at"} <= indexes

        # down 后的旧 CHECK 拒绝 new_question_type。
        with pytest.raises(sqlite3.IntegrityError):
            insert("al_bad", "new_question_type", 1)

        # 在 0009 状态写入 0010 之前口径的历史审计行（other + details.target）。
        insert("al_legacy", "other", 1, '{"target":"new_question_type","changed_fields":["title"]}')

        reapplied = apply_migrations(conn)
        assert reapplied == [10]
        assert [m.version for m in load_migrations()] == versions
        rows = conn.execute(
            "SELECT id, target_type, details FROM audit_logs ORDER BY id"
        ).fetchall()
        assert [row["id"] for row in rows] == ["al_legacy", "al_nqt", "al_old"]
        by_id = {row["id"]: row for row in rows}
        assert by_id["al_old"]["target_type"] == "other"
        assert by_id["al_nqt"]["target_type"] == "new_question_type"
        assert json.loads(by_id["al_nqt"]["details"]) == {"changed_fields": ["title"]}
        assert by_id["al_legacy"]["target_type"] == "new_question_type"
        assert json.loads(by_id["al_legacy"]["details"])["target"] == "new_question_type"

        insert("al_new", "new_question_type", 1)
        assert conn.execute("SELECT COUNT(*) AS n FROM audit_logs").fetchone()["n"] == 4
        # 字段与约束完好：空 action 被 CHECK 拒绝。
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                f"INSERT INTO audit_logs ({_AUDIT_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("al_bad2", "other", "obj", "", "u", None, "pending", None, "{}", 1, _NOW),
            )
    finally:
        conn.close()
