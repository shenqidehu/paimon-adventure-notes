"""S3 后置：rubric 审核通过后回写 ``questions.rubric`` 内联（幂等、事务内、驳回不写）。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect
from app.db.transaction import transaction
from app.repositories.rubric_writeback import sync_inline_rubric
from tests.s3_ai_support import assert_error, query_all, seed_user

BASE = "/api/v1"
TIMESTAMP = "2026-12-31T00:00:00.000+00:00"
ADMIN_ID = "usr_rb_admin"
ADMIN2_ID = "usr_rb_admin2"
MEMBER_ID = "usr_rb_member"
Q1 = "q_rbwrite_1"
Q2 = "q_rbwrite_2"


def _seed_question(db_path: Path, question_id: str, index: int) -> None:
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        with transaction(conn):
            conn.execute(
                "INSERT INTO questions (id, subject, question_form, stem, options, answer, "
                "analysis, rubric, question_types, difficulty, sources, ai_info, status, "
                "content_hash, original_image_refs, version, created_at, updated_at) "
                "VALUES (?, 'physics', 'solution', ?, '[]', ?, ?, ?, '[]', 'basic', '[]', ?, "
                "'approved', ?, '[]', 1, ?, ?)",
                (
                    question_id,
                    json.dumps(
                        {
                            "text": f"自建回写题 {index}",
                            "latex": [],
                            "figure_refs": [],
                        },
                        ensure_ascii=False,
                    ),
                    f"自建答案 {index}",
                    json.dumps({"steps": [], "note": None}, ensure_ascii=False),
                    json.dumps(
                        {"rubric_id": None, "total_points": None, "scoring_points": []},
                        ensure_ascii=False,
                    ),
                    json.dumps(
                        {
                            "generated": False,
                            "model": None,
                            "prompt_version": None,
                            "generated_at": None,
                            "validated": None,
                            "notes": None,
                        },
                        ensure_ascii=False,
                    ),
                    hashlib.sha256(question_id.encode("utf-8")).hexdigest(),
                    TIMESTAMP,
                    TIMESTAMP,
                ),
            )
    finally:
        conn.close()


def _scoring_points(second: float = 4.0) -> list[dict[str, Any]]:
    return [
        {
            "id": "sp-01",
            "description": "写出动量守恒表达式",
            "points": 2.0,
            "award_conditions": "表达式正确且说明对象与过程",
            "deduction_conditions": None,
            "norm_requirements": None,
        },
        {
            "id": "sp-02",
            "description": "代入数据求解",
            "points": second,
            "award_conditions": "代入与结果正确",
            "deduction_conditions": "单位缺失扣 1 分",
            "norm_requirements": "带单位",
        },
    ]


@pytest.fixture()
def env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[SimpleNamespace]:
    db_path = tmp_path / "rubric-writeback.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "files"))
    from app.main import create_app

    admin = seed_user(db_path, ADMIN_ID, role="admin", username="rb_boss")
    admin2 = seed_user(db_path, ADMIN2_ID, role="admin", username="rb_boss2")
    member = seed_user(db_path, MEMBER_ID, role="member", username="rb_alice")
    _seed_question(db_path, Q1, 1)
    _seed_question(db_path, Q2, 2)
    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client,
            db_path=db_path,
            admin=admin,
            admin2=admin2,
            member=member,
        )


def _question(env: SimpleNamespace, question_id: str = Q1) -> dict[str, Any]:
    response = env.client.get(f"{BASE}/questions/{question_id}")
    assert response.status_code == 200, response.text
    return dict(response.json())


def _create_rubric(
    env: SimpleNamespace, question_id: str | None, points: list[dict[str, Any]], total: float
) -> dict[str, Any]:
    response = env.client.post(
        f"{BASE}/rubrics",
        json={
            "question_id": question_id,
            "scoring_points": points,
            "total_points": total,
        },
        headers=env.member,
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _submit(env: SimpleNamespace, rubric_id: str) -> None:
    response = env.client.post(f"{BASE}/reviews/rubric/{rubric_id}/submit", headers=env.member)
    assert response.status_code == 200, response.text


def _decide(env: SimpleNamespace, rubric_id: str, decision: str, headers: dict[str, str]) -> None:
    response = env.client.post(
        f"{BASE}/reviews/rubric/{rubric_id}/decide",
        json={"decision": decision},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def _link_content_audits(env: SimpleNamespace, question_id: str) -> list[dict[str, Any]]:
    return query_all(
        env.db_path,
        "SELECT * FROM audit_logs WHERE target_type = 'question' AND target_id = ? "
        "AND action = 'link_content' ORDER BY rowid",
        (question_id,),
    )


def test_rubric_rejected_does_not_write_back_and_approved_writes_inline(
    env: SimpleNamespace,
) -> None:
    original = _question(env)
    original_hash = original["content_hash"]
    rubric = _create_rubric(env, Q1, _scoring_points(4.0), 6.0)
    rubric_id = rubric["id"]
    _submit(env, rubric_id)

    # 驳回：不写回。
    _decide(env, rubric_id, "rejected", env.admin)
    after_reject = _question(env)
    assert after_reject["rubric"] == {
        "rubric_id": None,
        "total_points": None,
        "scoring_points": [],
    }
    assert after_reject["version"] == 1
    assert _link_content_audits(env, Q1) == []
    assert env.client.get(f"{BASE}/rubrics/{rubric_id}").json()["status"] == "rejected"

    # 驳回后修改采分点（总分 7.0）→ 重新提交 → 修改后通过。
    patched = env.client.patch(
        f"{BASE}/rubrics/{rubric_id}",
        json={"scoring_points": _scoring_points(5.0), "total_points": 7.0},
        headers=env.member,
    )
    assert patched.status_code == 200, patched.text
    _submit(env, rubric_id)
    _decide(env, rubric_id, "approved_with_changes", env.admin)

    updated = _question(env)
    expected_points = patched.json()["scoring_points"]
    assert updated["rubric"]["rubric_id"] == rubric_id
    assert updated["rubric"]["total_points"] == 7.0
    assert updated["rubric"]["scoring_points"] == expected_points
    # 其他字段与内容哈希保持不变（content_hash 只由题干/选项/答案等计算）。
    assert updated["content_hash"] == original_hash
    assert updated["stem"] == original["stem"]
    assert updated["answer"] == original["answer"]
    assert updated["options"] == original["options"]
    assert updated["status"] == "approved"
    assert updated["version"] == 2
    assert updated["updated_at"] != original["updated_at"]

    audits = _link_content_audits(env, Q1)
    assert len(audits) == 1
    audit = audits[0]
    assert audit["submitted_by"] == ADMIN_ID
    assert audit["target_version"] == 2
    assert audit["decision"] == "not_applicable"
    details = json.loads(audit["details"])
    assert details["rubric_id"] == rubric_id
    assert details["review_decision"] == "approved_with_changes"
    assert details["source"] == "review_decision"
    assert details["from_version"] == 1

    # 幂等：下架 → 重提 → 再次通过（内容未变）不重复回写、不再递增题目版本。
    assert (
        env.client.post(f"{BASE}/reviews/rubric/{rubric_id}/archive", headers=env.admin).status_code
        == 200
    )
    _submit(env, rubric_id)
    _decide(env, rubric_id, "approved", env.admin)
    after_second = _question(env)
    assert after_second["version"] == 2
    assert after_second["rubric"] == updated["rubric"]
    assert len(_link_content_audits(env, Q1)) == 1


def test_generic_rubric_writes_back_to_questions_referencing_it(env: SimpleNamespace) -> None:
    # 通用 rubric（question_id=None），由题目内联 rubric_id 引用。
    rubric = _create_rubric(env, None, _scoring_points(4.0), 6.0)
    rubric_id = rubric["id"]
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE questions SET rubric = ? WHERE id = ?",
                (
                    json.dumps(
                        {
                            "rubric_id": rubric_id,
                            "total_points": 1.0,
                            "scoring_points": [],
                        },
                        ensure_ascii=False,
                    ),
                    Q2,
                ),
            )
    finally:
        conn.close()
    _submit(env, rubric_id)
    _decide(env, rubric_id, "approved", env.admin)
    q2 = _question(env, Q2)
    assert q2["rubric"]["rubric_id"] == rubric_id
    assert q2["rubric"]["total_points"] == 6.0
    assert q2["rubric"]["scoring_points"] == rubric["scoring_points"]
    assert q2["version"] == 2
    audits = _link_content_audits(env, Q2)
    assert len(audits) == 1 and audits[0]["submitted_by"] == ADMIN_ID


def test_sync_inline_rubric_is_idempotent_and_requires_caller_transaction(
    env: SimpleNamespace,
) -> None:
    rubric = _create_rubric(env, Q1, _scoring_points(4.0), 6.0)
    rubric_id = rubric["id"]
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            updated = sync_inline_rubric(
                conn, rubric_id, actor_id=ADMIN2_ID, now="2027-01-01T00:00:00.000+00:00"
            )
        assert updated == [Q1]
        with transaction(conn):
            again = sync_inline_rubric(
                conn, rubric_id, actor_id=ADMIN2_ID, now="2027-01-01T00:00:01.000+00:00"
            )
        assert again == []
        row = conn.execute(
            "SELECT version, rubric, updated_at FROM questions WHERE id = ?", (Q1,)
        ).fetchone()
        assert int(row["version"]) == 2
        assert json.loads(row["rubric"])["rubric_id"] == rubric_id
        assert row["updated_at"] == "2027-01-01T00:00:00.000+00:00"
    finally:
        conn.close()


def test_direct_repo_function_does_not_open_nested_transaction(env: SimpleNamespace) -> None:
    """sync_inline_rubric 只在调用方事务内工作（未开启事务时直接拒绝，不自动提交）。"""
    rubric = _create_rubric(env, Q1, _scoring_points(4.0), 6.0)
    conn = connect(env.db_path)
    try:
        with pytest.raises(RuntimeError):
            sync_inline_rubric(
                conn, rubric["id"], actor_id=ADMIN2_ID, now="2027-01-01T00:00:00.000+00:00"
            )
    finally:
        conn.close()
    assert _question(env)["rubric"]["rubric_id"] is None
    assert _question(env)["version"] == 1


def test_self_review_still_forbidden_for_rubric(env: SimpleNamespace) -> None:
    rubric = _create_rubric(env, Q1, _scoring_points(4.0), 6.0)
    _submit(env, rubric["id"])
    # 提交人自己（即便提升为 admin）不能审自己的 rubric。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (MEMBER_ID,))
    finally:
        conn.close()
    error = assert_error(
        env.client.post(
            f"{BASE}/reviews/rubric/{rubric['id']}/decide",
            json={"decision": "approved"},
            headers=env.member,
        ),
        403,
        "SELF_REVIEW_FORBIDDEN",
    )
    assert error["details"] == {}
    assert _question(env)["rubric"]["rubric_id"] is None
    assert _link_content_audits(env, Q1) == []
    # 另一位 admin 可通过并回写。
    _decide(env, rubric["id"], "approved", env.admin)
    assert _question(env)["rubric"]["rubric_id"] == rubric["id"]
