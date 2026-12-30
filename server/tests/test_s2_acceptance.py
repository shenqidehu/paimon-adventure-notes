"""TASK-S2-01-D：S2 验收演练（自建示例全链路：题目导入 → 内容补全包 → 审核 → 读接口 → 备份/恢复）。

全部在 ``tmp_path`` 内执行，不触碰仓库 ``server/data``、``corpus/`` 或 ``D:\归档\资料``。
真实第一、二章内容的处理与导入由文件处理对话/Lead 另行执行；本测试只验证技术链路。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.backup import create_backup, restore_backup, verify_backup
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_IMPORT_DIR = REPO_ROOT / "shared" / "import-templates" / "sample-import"
SAMPLE_CONTENT_DIR = (
    REPO_ROOT / "shared" / "import-templates" / "content-pack-v1" / "sample-content-pack"
)
IMPORT_SCRIPT = REPO_ROOT / "tools" / "import_template" / "import_entities.py"
CONTENT_IMPORT_SCRIPT = REPO_ROOT / "tools" / "content_pack" / "import_content_pack.py"
ENV_NAMES: tuple[str, ...] = (
    "Q1_INSTANCE_ROLE",
    "Q1_UPSTREAM_PUBLISH",
    "Q1_DB_PATH",
    "Q1_FILES_DIR",
    "Q1_MAX_UPLOAD_BYTES",
    "Q1_SESSION_TTL_HOURS",
)
PASSWORD = "S2-Passw0rd!"
SOLUTION_QID = "sample_q_solution_01"
EXPERIMENT_QID = "sample_q_experiment_01"
CHOICE_QID = "sample_q_choice_01"
RUBRIC_IDS = ("rb-sample_q_solution_01-v1", "rb-sample_q_experiment_01-v1")
QT_ID = "qt-sample-phy-uniform-accel-solution"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _set_env(monkeypatch: pytest.MonkeyPatch, db_path: Path, files_dir: Path) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))


def _run_cli(args: list[str]) -> dict[str, Any]:
    result = subprocess.run(
        [sys.executable, *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload: dict[str, Any] = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload.get("ok") is True, payload
    return payload


def _auth(client: TestClient, username: str) -> tuple[dict[str, Any], dict[str, str]]:
    reg = client.post("/api/v1/auth/register", json={"username": username, "password": PASSWORD})
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return reg.json(), {"Authorization": f"Bearer {login.json()['token']}"}


def _db_row(db_path: Path, sql: str, params: tuple[object, ...] = ()) -> Any:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def _counts(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(db_path)
    try:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("questions", "rubrics", "question_types", "audit_logs", "assets")
        }
    finally:
        conn.close()


@pytest.fixture
def s2_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """自建示例：sample-import 入库（题目 draft）→ 审核为 approved → 导入 sample-content-pack。"""
    db_path = tmp_path / "s2.db"
    files_dir = tmp_path / "s2-files"
    stats = _run_cli(
        [
            str(IMPORT_SCRIPT),
            "--package",
            str(SAMPLE_IMPORT_DIR),
            "--db",
            str(db_path),
            "--files-dir",
            str(files_dir),
        ]
    )
    assert stats["imported"]["questions"] == 3
    _set_env(monkeypatch, db_path, files_dir)

    # 1) 题目先经把关台审核 approved（q1-content-v1 要求 question_links 的题已 approved）
    with TestClient(create_app()) as client:
        _admin, admin_headers = _auth(client, "s2_admin")
        _member, member_headers = _auth(client, "s2_member")
        for qid in (CHOICE_QID, SOLUTION_QID, EXPERIMENT_QID):
            sub = client.post(f"/api/v1/reviews/question/{qid}/submit", headers=member_headers)
            assert sub.status_code == 200, sub.text
            dec = client.post(
                f"/api/v1/reviews/question/{qid}/decide",
                json={"decision": "approved", "comment": "S2 验收演练：示例题审核"},
                headers=admin_headers,
            )
            assert dec.status_code == 200 and dec.json()["status"] == "approved", dec.text

    hashes_before = {
        qid: _db_row(db_path, "SELECT content_hash FROM questions WHERE id = ?", (qid,))[0]
        for qid in (CHOICE_QID, SOLUTION_QID, EXPERIMENT_QID)
    }

    # 2) 导入内容补全包（rubrics 2 / question_types 1 / question_links 2）
    content_stats = _run_cli(
        [
            str(CONTENT_IMPORT_SCRIPT),
            "--package",
            str(SAMPLE_CONTENT_DIR),
            "--db",
            str(db_path),
        ]
    )
    assert content_stats["imported"]["rubrics"] == 2
    assert content_stats["imported"]["question_types"] == 1
    assert content_stats["updated_questions"] == 2
    yield {
        "db": db_path,
        "files": files_dir,
        "hashes_before": hashes_before,
        "content_stats": content_stats,
    }


def test_s2_full_chain_content_review_read_backup_restore(
    s2_env: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S2 全链路：内容包导入（draft）→ 审核 approved → 读接口 → 备份/校验/恢复 → 恢复库可读。"""
    db_path: Path = s2_env["db"]
    files_dir: Path = s2_env["files"]
    hashes_before: dict[str, str] = s2_env["hashes_before"]
    _set_env(monkeypatch, db_path, files_dir)

    # 导入后（审核前）：rubric/题型卡为 draft；题已 approved 且 content_hash 不变；关联内联一致
    assert (
        _db_row(db_path, "SELECT status FROM rubrics WHERE id = ?", (RUBRIC_IDS[0],))[0] == "draft"
    )
    assert (
        _db_row(db_path, "SELECT status FROM question_types WHERE id = ?", (QT_ID,))[0] == "draft"
    )
    for qid in (CHOICE_QID, SOLUTION_QID, EXPERIMENT_QID):
        row = _db_row(db_path, "SELECT content_hash, status FROM questions WHERE id = ?", (qid,))
        assert row[0] == hashes_before[qid] and row[1] == "approved"
    inline = json.loads(
        _db_row(db_path, "SELECT rubric FROM questions WHERE id = ?", (SOLUTION_QID,))[0]
    )
    assert inline["rubric_id"] == RUBRIC_IDS[0] and inline["total_points"] == 6.0
    assert len(inline["scoring_points"]) == 2
    assert json.loads(
        _db_row(db_path, "SELECT question_types FROM questions WHERE id = ?", (SOLUTION_QID,))[0]
    ) == [QT_ID]

    # 审核：member 提交 rubric / question_type → admin approved
    with TestClient(create_app()) as client:
        login_admin = client.post(
            "/api/v1/auth/login", json={"username": "s2_admin", "password": PASSWORD}
        )
        login_member = client.post(
            "/api/v1/auth/login", json={"username": "s2_member", "password": PASSWORD}
        )
        assert login_admin.status_code == 200 and login_member.status_code == 200
        admin_headers = {"Authorization": f"Bearer {login_admin.json()['token']}"}
        member_headers = {"Authorization": f"Bearer {login_member.json()['token']}"}

        for rid in RUBRIC_IDS:
            sub = client.post(f"/api/v1/reviews/rubric/{rid}/submit", headers=member_headers)
            assert sub.status_code == 200, sub.text
            dec = client.post(
                f"/api/v1/reviews/rubric/{rid}/decide",
                json={"decision": "approved", "comment": "S2 验收演练：rubric 审核"},
                headers=admin_headers,
            )
            assert dec.status_code == 200 and dec.json()["status"] == "approved", dec.text
        sub = client.post(f"/api/v1/reviews/question_type/{QT_ID}/submit", headers=member_headers)
        assert sub.status_code == 200, sub.text
        dec = client.post(
            f"/api/v1/reviews/question_type/{QT_ID}/decide",
            json={"decision": "approved", "comment": "S2 验收演练：题型卡审核"},
            headers=admin_headers,
        )
        assert dec.status_code == 200 and dec.json()["status"] == "approved", dec.text

        # 读接口：列表/详情/过滤
        rubrics = client.get("/api/v1/rubrics", params={"status": "approved", "limit": 200})
        assert rubrics.status_code == 200, rubrics.text
        items = rubrics.json()["items"]
        assert [row["id"] for row in items] == sorted(RUBRIC_IDS)
        assert all(row["status"] == "approved" and row["version"] >= 2 for row in items)
        assert items[0]["scoring_points"][0]["id"] == "sp-01"
        one = client.get(f"/api/v1/rubrics/{RUBRIC_IDS[0]}")
        assert one.status_code == 200 and one.json()["question_id"] == SOLUTION_QID
        by_question = client.get("/api/v1/rubrics", params={"question_id": SOLUTION_QID})
        assert [row["id"] for row in by_question.json()["items"]] == [RUBRIC_IDS[0]]
        assert client.get("/api/v1/rubrics/not-exist").status_code == 404

        qts = client.get("/api/v1/question-types", params={"status": "approved", "limit": 200})
        assert qts.status_code == 200, qts.text
        qt_items = qts.json()["items"]
        assert [row["id"] for row in qt_items] == [QT_ID]
        assert qt_items[0]["status"] == "approved" and qt_items[0]["version"] >= 2
        assert qt_items[0]["typical_question_ids"] == [SOLUTION_QID, EXPERIMENT_QID]
        assert client.get(f"/api/v1/question-types/{QT_ID}").status_code == 200
        assert client.get("/api/v1/question-types/not-exist").status_code == 404

        # 题目详情：rubric 与题型卡关联可读
        q_sol = client.get(f"/api/v1/questions/{SOLUTION_QID}")
        assert q_sol.status_code == 200, q_sol.text
        body = q_sol.json()
        assert body["rubric"]["rubric_id"] == RUBRIC_IDS[0]
        assert body["rubric"]["total_points"] == 6.0
        assert body["question_types"] == [QT_ID]
        q_choice = client.get(f"/api/v1/questions/{CHOICE_QID}").json()
        assert q_choice["rubric"]["rubric_id"] is None and q_choice["question_types"] == []

        # 审计留痕：link_content（导入关联）与审核流转
        logs = client.get(
            "/api/v1/reviews/audit-logs",
            params={"target_type": "rubric", "target_id": RUBRIC_IDS[0], "limit": 200},
        ).json()["items"]
        assert sorted((row["action"], row["decision"]) for row in logs) == [
            ("approve", "approved"),
            ("submit_review", "pending"),
        ]
        link_logs = client.get(
            "/api/v1/reviews/audit-logs",
            params={"target_type": "question", "target_id": SOLUTION_QID, "limit": 200},
        ).json()["items"]
        assert any(row["action"] == "link_content" for row in link_logs)

    counts_before = _counts(db_path)
    assert counts_before["rubrics"] == 2 and counts_before["question_types"] == 1
    assert counts_before["questions"] == 3 and counts_before["assets"] == 1

    # 备份 → 校验 → 恢复 → 恢复库可读且内容一致
    backup_zip = tmp_path / "backup" / "s2-backup.zip"
    manifest = create_backup(db_path, files_dir, backup_zip)
    assert manifest["counts"]["rubrics"] == 2 and manifest["counts"]["question_types"] == 1
    assert manifest["counts"]["questions"] == 3
    assert verify_backup(backup_zip) == manifest
    restored_db = tmp_path / "restored" / "q1.db"
    restored_files = tmp_path / "restored" / "files"
    restored = restore_backup(backup_zip, restored_db, restored_files)
    assert restored["restored"] is True
    assert _counts(restored_db) == counts_before
    assert (
        _db_row(restored_db, "SELECT status FROM rubrics WHERE id = ?", (RUBRIC_IDS[0],))[0]
        == "approved"
    )
    assert (
        _db_row(restored_db, "SELECT status FROM question_types WHERE id = ?", (QT_ID,))[0]
        == "approved"
    )
    for qid in (CHOICE_QID, SOLUTION_QID, EXPERIMENT_QID):
        assert (
            _db_row(restored_db, "SELECT content_hash FROM questions WHERE id = ?", (qid,))[0]
            == hashes_before[qid]
        )

    _set_env(monkeypatch, restored_db, restored_files)
    with TestClient(create_app()) as client:
        items = client.get("/api/v1/rubrics", params={"status": "approved"}).json()["items"]
        assert [row["id"] for row in items] == sorted(RUBRIC_IDS)
        qt = client.get(f"/api/v1/question-types/{QT_ID}").json()
        assert qt["status"] == "approved" and qt["typical_question_ids"] == [
            SOLUTION_QID,
            EXPERIMENT_QID,
        ]
        body = client.get(f"/api/v1/questions/{SOLUTION_QID}").json()
        assert body["rubric"]["rubric_id"] == RUBRIC_IDS[0]
        assert body["question_types"] == [QT_ID]
