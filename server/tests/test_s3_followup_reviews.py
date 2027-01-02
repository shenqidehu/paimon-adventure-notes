"""S3 后置：待审列表提交人字段/total 与新题型 PATCH 所有权收紧测试。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.db.transaction import transaction
from tests.s3_ai_support import assert_error, audit_rows, query_all, seed_user

BASE = "/api/v1"
ALICE_ID = "usr_fu_alice"
BOB_ID = "usr_fu_bob"
CAROL_ID = "usr_fu_carol"
ADMIN_ID = "usr_fu_admin"
ADMIN2_ID = "usr_fu_admin2"
ALICE_NAME = "派蒙一号"


@pytest.fixture()
def env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[SimpleNamespace]:
    db_path = tmp_path / "s3-followup-reviews.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "files"))
    from app.main import create_app

    admin = seed_user(db_path, ADMIN_ID, role="admin", username="fu_boss")
    admin2 = seed_user(db_path, ADMIN2_ID, role="admin", username="fu_boss2")
    alice = seed_user(db_path, ALICE_ID, role="member", username="fu_alice")
    bob = seed_user(db_path, BOB_ID, role="member", username="fu_bob")
    carol = seed_user(db_path, CAROL_ID, role="member", username="fu_carol")
    conn = connect(db_path)
    try:
        with transaction(conn):
            conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (ALICE_NAME, ALICE_ID))
            # Bob 无显示名；Carol 有显示名但从未提交。
            conn.execute("UPDATE users SET display_name = ? WHERE id = ?", ("Carol", CAROL_ID))
    finally:
        conn.close()
    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client,
            db_path=db_path,
            admin=admin,
            admin2=admin2,
            alice=alice,
            bob=bob,
            carol=carol,
        )


def _create_question(env: SimpleNamespace, index: int) -> dict[str, Any]:
    response = env.client.post(
        f"{BASE}/questions",
        json={
            "subject": "physics",
            "question_form": "solution",
            "stem": {"text": f"自建待审题 {index}", "latex": [], "figure_refs": []},
            "answer": f"自建答案 {index}",
        },
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _submit(env: SimpleNamespace, question_id: str, headers: dict[str, str]) -> None:
    response = env.client.post(f"{BASE}/reviews/question/{question_id}/submit", headers=headers)
    assert response.status_code == 200, response.text


def test_pending_returns_submitted_by_display_name_and_total(env: SimpleNamespace) -> None:
    empty = env.client.get(f"{BASE}/reviews/pending")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "next_cursor": None, "total": 0}

    q1 = _create_question(env, 1)
    q2 = _create_question(env, 2)
    q3 = _create_question(env, 3)  # 保持 draft，不进待审
    del q3
    _submit(env, q1["id"], env.alice)
    _submit(env, q2["id"], env.bob)

    response = env.client.get(f"{BASE}/reviews/pending")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"items", "next_cursor", "total"}
    assert body["total"] == 2 and body["next_cursor"] is None
    assert [item["target_id"] for item in body["items"]] == sorted([q1["id"], q2["id"]])
    by_id = {item["target_id"]: item for item in body["items"]}
    assert by_id[q1["id"]]["submitted_by"] == ALICE_ID
    assert by_id[q1["id"]]["submitted_by_name"] == ALICE_NAME
    assert by_id[q2["id"]]["submitted_by"] == BOB_ID
    assert by_id[q2["id"]]["submitted_by_name"] is None
    # 默认仍不含 title/summary；提交人字段始终返回。
    assert "title" not in by_id[q1["id"]] and "summary" not in by_id[q1["id"]]

    # include_meta=true：标题/摘要出现，提交人字段不变。
    meta = env.client.get(f"{BASE}/reviews/pending", params={"include_meta": "true"}).json()
    assert meta["total"] == 2
    meta_by_id = {item["target_id"]: item for item in meta["items"]}
    assert meta_by_id[q1["id"]]["title"] == "自建待审题 1"
    assert meta_by_id[q1["id"]]["submitted_by"] == ALICE_ID
    assert meta_by_id[q1["id"]]["submitted_by_name"] == ALICE_NAME

    # 分页：limit=1 每页 1 条，total 始终为 2；过滤目标类型同样带 total。
    page1 = env.client.get(f"{BASE}/reviews/pending", params={"limit": 1}).json()
    assert len(page1["items"]) == 1 and page1["total"] == 2
    assert page1["next_cursor"] is not None
    page2 = env.client.get(
        f"{BASE}/reviews/pending",
        params={"limit": 1, "cursor": page1["next_cursor"]},
    ).json()
    assert len(page2["items"]) == 1 and page2["total"] == 2 and page2["next_cursor"] is None
    other_type = env.client.get(f"{BASE}/reviews/pending", params={"target_type": "rubric"}).json()
    assert other_type == {"items": [], "next_cursor": None, "total": 0}
    question_type = env.client.get(
        f"{BASE}/reviews/pending", params={"target_type": "question"}
    ).json()
    assert question_type["total"] == 2

    # 提交人用户已不存在：submitted_by 保留字符串，display_name 为 null。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE audit_logs SET submitted_by = 'usr_ghost' WHERE target_id = ?",
                (q1["id"],),
            )
    finally:
        conn.close()
    ghost = env.client.get(f"{BASE}/reviews/pending", params={"target_type": "question"}).json()
    ghost_item = next(item for item in ghost["items"] if item["target_id"] == q1["id"])
    assert ghost_item["submitted_by"] == "usr_ghost"
    assert ghost_item["submitted_by_name"] is None
    # 还原真实提交人，继续验证自审 403 行为不变。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE audit_logs SET submitted_by = ? WHERE target_id = ?",
                (ALICE_ID, q1["id"]),
            )
    finally:
        conn.close()

    # 自审仍 403 SELF_REVIEW_FORBIDDEN；另一位 admin 可审（行为不变）。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (ALICE_ID,))
    finally:
        conn.close()
    assert_error(
        env.client.post(
            f"{BASE}/reviews/question/{q1['id']}/decide",
            json={"decision": "approved"},
            headers=env.alice,
        ),
        403,
        "SELF_REVIEW_FORBIDDEN",
    )
    decided = env.client.post(
        f"{BASE}/reviews/question/{q2['id']}/decide",
        json={"decision": "approved"},
        headers=env.admin2,
    )
    assert decided.status_code == 200, decided.text
    after = env.client.get(f"{BASE}/reviews/pending", params={"target_type": "question"}).json()
    assert after["total"] == 1
    assert [item["target_id"] for item in after["items"]] == [q1["id"]]


def _nqt_payload(question_id: str) -> dict[str, Any]:
    return {
        "title": "自建新题型：动量守恒情境建模",
        "chapter": "ch1",
        "category": "新情境",
        "source_question_ids": [question_id],
        "new_where": "碰撞与反冲情境",
        "test_what": "建模能力",
        "how_to_solve": "先选系统再列守恒式",
    }


def _approved_question(env: SimpleNamespace, index: int) -> dict[str, Any]:
    question = _create_question(env, 100 + index)
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute("UPDATE questions SET status = 'approved' WHERE id = ?", (question["id"],))
    finally:
        conn.close()
    return question


def test_new_question_type_patch_owner_or_admin_only(env: SimpleNamespace) -> None:
    question = _approved_question(env, 1)
    created = env.client.post(
        f"{BASE}/new-question-types", json=_nqt_payload(question["id"]), headers=env.alice
    )
    assert created.status_code == 201, created.text
    nqt_id = created.json()["id"]

    # 匿名 401；其他成员（bob）403；不变更数据、不写 update 审计。
    assert_error(
        env.client.patch(f"{BASE}/new-question-types/{nqt_id}", json={"title": "匿名改"}),
        401,
        "UNAUTHENTICATED",
    )
    forbidden = env.client.patch(
        f"{BASE}/new-question-types/{nqt_id}", json={"title": "他人改"}, headers=env.bob
    )
    assert_error(forbidden, 403, "FORBIDDEN")
    assert (
        env.client.get(f"{BASE}/new-question-types/{nqt_id}", headers=env.alice).json()["title"]
        == "自建新题型：动量守恒情境建模"
    )
    assert (
        query_all(
            env.db_path,
            "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'update_new_question_type'",
        )[0]["n"]
        == 0
    )
    # 未知 ID 仍先 404（不泄露存在性口径不变）。
    assert_error(
        env.client.patch(
            f"{BASE}/new-question-types/nqt_missing", json={"title": "x"}, headers=env.bob
        ),
        404,
        "NEW_QUESTION_TYPE_NOT_FOUND",
    )

    # 创建者本人可改 draft；管理员可改他人的 draft。
    own = env.client.patch(
        f"{BASE}/new-question-types/{nqt_id}", json={"title": "创建者改"}, headers=env.alice
    )
    assert own.status_code == 200, own.text
    assert own.json()["title"] == "创建者改"
    by_admin = env.client.patch(
        f"{BASE}/new-question-types/{nqt_id}", json={"title": "管理员改"}, headers=env.admin
    )
    assert by_admin.status_code == 200, by_admin.text
    assert by_admin.json()["title"] == "管理员改"

    # rejected 状态：创建者与管理员仍可改；其他成员仍 403。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE new_question_types SET status = 'rejected' WHERE id = ?", (nqt_id,)
            )
    finally:
        conn.close()
    assert (
        env.client.patch(
            f"{BASE}/new-question-types/{nqt_id}",
            json={"title": "驳回后创建者改"},
            headers=env.alice,
        ).status_code
        == 200
    )
    assert (
        env.client.patch(
            f"{BASE}/new-question-types/{nqt_id}",
            json={"title": "驳回后管理员改"},
            headers=env.admin,
        ).status_code
        == 200
    )
    assert_error(
        env.client.patch(
            f"{BASE}/new-question-types/{nqt_id}", json={"title": "驳回后他人改"}, headers=env.bob
        ),
        403,
        "FORBIDDEN",
    )

    # 公开状态（approved）：其他成员 403；管理员通过所有权后仍受状态机约束 409。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE new_question_types SET status = 'approved' WHERE id = ?", (nqt_id,)
            )
    finally:
        conn.close()
    assert_error(
        env.client.patch(
            f"{BASE}/new-question-types/{nqt_id}", json={"title": "公开后他人改"}, headers=env.bob
        ),
        403,
        "FORBIDDEN",
    )
    locked = env.client.patch(
        f"{BASE}/new-question-types/{nqt_id}", json={"title": "公开后管理员改"}, headers=env.admin
    )
    assert_error(locked, 409, "CONTENT_NOT_EDITABLE")
    assert locked.json()["error"]["details"] == {
        "target_type": "new_question_type",
        "status": "approved",
    }
    # 读可见性口径不变：匿名/其他成员只见公开状态；公开后都能读到。
    assert env.client.get(f"{BASE}/new-question-types/{nqt_id}", headers=env.bob).status_code == 200
    assert env.client.get(f"{BASE}/new-question-types/{nqt_id}").status_code == 200
    # 新题型无 DELETE 写接口。
    assert (
        env.client.delete(f"{BASE}/new-question-types/{nqt_id}", headers=env.alice).status_code
        == 405
    )


def test_new_question_type_owner_patch_audits_actor(env: SimpleNamespace) -> None:
    question = _approved_question(env, 2)
    created = env.client.post(
        f"{BASE}/new-question-types", json=_nqt_payload(question["id"]), headers=env.alice
    )
    nqt_id = created.json()["id"]
    patched = env.client.patch(
        f"{BASE}/new-question-types/{nqt_id}", json={"category": "建模"}, headers=env.alice
    )
    assert patched.status_code == 200
    audits = [
        row
        for row in audit_rows(env.db_path, target_type="new_question_type")
        if row["action"] == "update_new_question_type"
    ]
    assert len(audits) == 1
    assert audits[0]["submitted_by"] == ALICE_ID
    assert audits[0]["target_id"] == nqt_id
    assert json.loads(audits[0]["details"])["changed_fields"] == ["category"]
