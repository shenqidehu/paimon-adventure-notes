"""TASK-S1-W2-01-E：第二周周末全链路验收（离线、全部 tmp_path，不写仓库 DB）。

覆盖第二周六件事的闭环：
- 迁移 0004 往返（6 张新表）与既有表不受影响；
- 账户/会话骨架：首个用户 admin、后续 member、scrypt 哈希、Bearer 会话、401/403；
- 录入管线：上传 PNG（内容寻址）→ 批次/页面 → mock 识别（job done）→ 人工校对/打标 →
  提交审核（建题 pending_review + 审计）→ admin 审核 approved（发布）；
- 手动录入、自审禁止、成员越权、PATCH status 收紧（sources/knowledge_nodes/questions）；
- 教学路径配置：物理样板（必修三 skip、选必二 pending）与数学样板，重复 apply 幂等；
- 导入模板：示例包校验 → 通用导入器导入临时库 → API 可读 → 审核发布。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
import subprocess
import sys
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect, load_migrations, rollback_last
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = REPO_ROOT / "shared" / "samples" / "teaching-paths"
SAMPLE_IMPORT_DIR = REPO_ROOT / "shared" / "import-templates" / "sample-import"
VALIDATE_SCRIPT = REPO_ROOT / "tools" / "import_template" / "validate_import_package.py"
IMPORT_SCRIPT = REPO_ROOT / "tools" / "import_template" / "import_entities.py"

WEEK2_TABLES: frozenset[str] = frozenset(
    {"assets", "figures", "ingest_batches", "ingest_pages", "ingest_items", "teaching_paths"}
)
ENV_NAMES: tuple[str, ...] = (
    "Q1_INSTANCE_ROLE",
    "Q1_UPSTREAM_PUBLISH",
    "Q1_DB_PATH",
    "Q1_FILES_DIR",
    "Q1_MAX_UPLOAD_BYTES",
    "Q1_SESSION_TTL_HOURS",
)
PASSWORD = "Week2-Passw0rd!"


@pytest.fixture
def week2_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """每个用例独立 DB 与资产目录的 TestClient。"""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    db_path = tmp_path / "week2-acceptance.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    with TestClient(create_app()) as client:
        yield {"client": client, "db": db_path, "files": files_dir}


def _png_bytes(color: tuple[int, int, int] = (80, 120, 200), size: int = 4) -> bytes:
    """标准库生成一张自建纯色 PNG（不含任何用户素材）。"""

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = struct.pack(">I", len(data)) + tag + data
        return body + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + bytes(color) * size for _ in range(size))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _register(client: TestClient, username: str) -> dict[str, Any]:
    resp = client.post("/api/v1/auth/register", json={"username": username, "password": PASSWORD})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _login(client: TestClient, username: str) -> dict[str, Any]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _auth(client: TestClient, username: str) -> tuple[dict[str, Any], dict[str, str]]:
    """注册并登录，返回 (user, headers)。"""
    user = _register(client, username)
    session = _login(client, username)
    return user, {"Authorization": f"Bearer {session['token']}"}


def _choice_payload(text: str, answer: str = "B") -> dict[str, object]:
    """自建物理选择题的校对/打标补丁（不含 analysis/rubric/ai_info，提交时取默认值）。"""
    return {
        "subject": "physics",
        "question_form": "choice",
        "stem": {"text": text, "latex": [], "figure_refs": []},
        "options": [
            {"key": "A", "content": "4 m"},
            {"key": "B", "content": "6 m"},
            {"key": "C", "content": "8 m"},
            {"key": "D", "content": "10 m"},
        ],
        "answer": answer,
        "knowledge_points": ["自建验收知识点"],
        "question_types": ["自建验收题型"],
        "thinking_methods": ["匀速直线运动模型"],
        "difficulty": "basic",
        "sources": ["自建验收来源"],
    }


def _solution_payload(text: str) -> dict[str, object]:
    return {
        "subject": "physics",
        "question_form": "solution",
        "stem": {"text": text, "latex": [], "figure_refs": []},
        "answer": "自建验收答案：a = 2 m/s²，x = 9 m",
        "knowledge_points": ["自建验收知识点二"],
        "question_types": ["自建验收题型二"],
        "thinking_methods": ["匀变速直线运动模型"],
        "difficulty": "medium",
        "sources": ["自建验收来源"],
    }


def _tables(db_path: Path) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        return {row[0] for row in rows}
    finally:
        conn.close()


def _error_code(resp: Any) -> str:
    body = resp.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    return str(body["error"]["code"])


# ---------------------------------------------------------------------------
# 迁移 0004
# ---------------------------------------------------------------------------


def test_week2_migration_0004_roundtrip(tmp_path: Path) -> None:
    """S2 周验收（历史子集 0001→0004）：6 张新表出现；回滚 0004 只删新表；重放成功。

    S3 起默认注册表新增 0005+ 迁移；本历史验收固定为当时的 0001～0004 子集。
    """
    conn = connect(tmp_path / "week2-migrations.db")
    legacy = [migration for migration in load_migrations() if migration.version <= 4]
    try:
        assert apply_migrations(conn, migrations=legacy) == [1, 2, 3, 4]
        assert WEEK2_TABLES <= _tables(tmp_path / "week2-migrations.db")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert apply_migrations(conn, migrations=legacy) == []

        assert rollback_last(conn, migrations=legacy) == 4
        after = _tables(tmp_path / "week2-migrations.db")
        assert not (WEEK2_TABLES & after)
        assert {"questions", "sources", "knowledge_nodes", "jobs", "users", "sessions"} <= after

        assert apply_migrations(conn, migrations=legacy) == [4]
        assert WEEK2_TABLES <= _tables(tmp_path / "week2-migrations.db")
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 账户 / 会话
# ---------------------------------------------------------------------------


def test_week2_accounts_sessions_and_secrets(week2_env: dict[str, Any]) -> None:
    """首个注册用户为 admin，后续为 member；库中不存明文密码/令牌；401 统一格式。"""
    client: TestClient = week2_env["client"]
    db_path: Path = week2_env["db"]

    admin, admin_headers = _auth(client, "w2_admin")
    member, member_headers = _auth(client, "w2_member")
    assert admin["role"] == "admin"
    assert member["role"] == "member"
    assert "password_hash" not in admin and "token_hash" not in admin

    me = client.get("/api/v1/auth/me", headers=admin_headers)
    assert me.status_code == 200 and me.json()["username"] == "w2_admin"

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT username, password_hash FROM users ORDER BY username"
        ).fetchall()
        assert len(rows) == 2
        for _username, password_hash in rows:
            assert PASSWORD not in password_hash
            assert password_hash.startswith("scrypt$16384$8$1$")
        token_rows = conn.execute("SELECT token_hash FROM sessions").fetchall()
        assert len(token_rows) == 2
        for (token_hash,) in token_rows:
            assert len(token_hash) == 64 and token_hash != ""
    finally:
        conn.close()

    # 未带/伪造 Bearer 的写操作一律 401 统一错误格式
    for headers in ({}, {"Authorization": "Bearer not-a-real-token"}, {"Authorization": "Basic x"}):
        resp = client.post("/api/v1/auth/logout", headers=headers)
        assert resp.status_code == 401
        assert _error_code(resp) == "UNAUTHENTICATED"

    logout = client.post("/api/v1/auth/logout", headers=member_headers)
    assert logout.status_code == 204
    assert client.get("/api/v1/auth/me", headers=member_headers).status_code == 401
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 200


# ---------------------------------------------------------------------------
# 全链路：上传 → 识别 → 校对/打标 → 提交 → 审核 → 发布
# ---------------------------------------------------------------------------


def test_week2_ingest_pipeline_end_to_end(week2_env: dict[str, Any]) -> None:
    """录入→校对→打标→提交审核→发布（approved）全链路 API 走通。"""
    client: TestClient = week2_env["client"]
    files_dir: Path = week2_env["files"]
    admin, admin_headers = _auth(client, "w2_pipe_admin")
    member, member_headers = _auth(client, "w2_pipe_member")

    # 1) 上传（raw body）→ 内容寻址；重复上传幂等
    png = _png_bytes()
    sha = hashlib.sha256(png).hexdigest()
    up = client.post(
        "/api/v1/assets",
        content=png,
        params={"filename": "..\\..\\自建验收页.png"},
        headers={**member_headers, "Content-Type": "image/png"},
    )
    assert up.status_code == 201, up.text
    asset = up.json()
    assert asset["sha256"] == sha and asset["size_bytes"] == len(png)
    assert asset["media_type"] == "image/png" and asset["kind"] == "original"
    assert "/" not in str(asset["original_filename"]) and "\\" not in str(
        asset["original_filename"]
    )
    assert (files_dir / "sha256" / sha[:2] / sha).read_bytes() == png
    again = client.post(
        "/api/v1/assets", content=png, headers={**admin_headers, "Content-Type": "image/png"}
    )
    assert again.status_code == 200 and again.json()["id"] == asset["id"]
    content = client.get(f"/api/v1/assets/{asset['id']}/content")
    assert content.status_code == 200 and content.content == png

    # 2) 批次 + 页面
    batch_resp = client.post(
        "/api/v1/ingest/batches",
        json={"title": "自建验收批次", "subject": "physics", "note": "第二周验收"},
        headers=member_headers,
    )
    assert batch_resp.status_code == 201, batch_resp.text
    batch = batch_resp.json()
    assert batch["status"] == "open" and batch["created_by"] == member["id"]
    page_resp = client.post(
        f"/api/v1/ingest/batches/{batch['id']}/pages",
        json={"asset_id": asset["id"]},
        headers=member_headers,
    )
    assert page_resp.status_code == 201, page_resp.text
    page = page_resp.json()
    assert page["page_no"] == 1 and page["status"] == "uploaded"

    # 3) mock 识别：可插拔识别器，写 job 记录与 recognized 条目
    rec = client.post(f"/api/v1/ingest/pages/{page['id']}/recognize", headers=member_headers)
    assert rec.status_code == 200, rec.text
    recognized = rec.json()
    assert recognized["page"]["status"] == "recognized"
    assert len(recognized["items"]) == 1
    item = recognized["items"][0]
    assert item["origin"] == "recognized" and item["status"] == "recognized"
    job = client.get(f"/api/v1/jobs/{recognized['job_id']}")
    assert job.status_code == 200
    assert job.json()["status"] == "done" and job.json()["type"] == "ingest.recognize"
    assert job.json()["result_ref"] == f"ingest_page:{page['id']}"

    # 4) 人工校对 + 打标（知识点/题型/思考方式/难度/来源）
    patch = client.patch(
        f"/api/v1/ingest/items/{item['id']}",
        json=_choice_payload("自建验收题：物体以 2 m/s 匀速运动，3 s 内位移是多少？"),
        headers=member_headers,
    )
    assert patch.status_code == 200, patch.text
    edited = patch.json()
    assert edited["status"] == "edited" and edited["version"] == item["version"] + 1
    assert edited["payload"]["difficulty"] == "basic"
    assert edited["payload"]["knowledge_points"] == ["自建验收知识点"]

    # 5) 提交审核：建题 + pending_review + 审计 submit_review + 条目锁定
    submit = client.post(f"/api/v1/ingest/items/{item['id']}/submit", headers=member_headers)
    assert submit.status_code == 200, submit.text
    submitted = submit.json()
    qid = submitted["question_id"]
    assert submitted["question_status"] == "pending_review"
    assert submitted["item"]["status"] == "submitted" and submitted["item"]["question_id"] == qid
    question = client.get(f"/api/v1/questions/{qid}").json()
    assert question["status"] == "pending_review" and question["version"] == 2
    assert question["answer"] == "B" and question["content_hash"]
    logs = client.get(
        "/api/v1/reviews/audit-logs", params={"target_type": "question", "target_id": qid}
    ).json()["items"]
    assert [(log["action"], log["decision"]) for log in logs] == [("submit_review", "pending")]
    assert logs[0]["submitted_by"] == member["id"]
    assert (
        client.patch(
            f"/api/v1/ingest/items/{item['id']}",
            json={"difficulty": "medium"},
            headers=member_headers,
        ).status_code
        == 409
    )
    assert (
        client.post(f"/api/v1/ingest/items/{item['id']}/submit", headers=member_headers).status_code
        == 409
    )

    # 6) 审核：member 越权 403；admin 通过 → approved（S1 发布口径）；审计两条
    forbidden = client.post(
        f"/api/v1/reviews/question/{qid}/decide",
        json={"decision": "approved", "comment": "越权"},
        headers=member_headers,
    )
    assert forbidden.status_code == 403 and _error_code(forbidden) == "FORBIDDEN"
    pending = client.get("/api/v1/reviews/pending", params={"target_type": "question"}).json()
    assert qid in {row["target_id"] for row in pending["items"]}
    decided = client.post(
        f"/api/v1/reviews/question/{qid}/decide",
        json={"decision": "approved", "comment": "验收通过"},
        headers=admin_headers,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved" and decided.json()["version"] == 3
    assert decided.json()["audit_log"]["reviewed_by"] == admin["id"]
    approved = client.get("/api/v1/questions", params={"status": "approved", "limit": 200}).json()
    assert qid in {row["id"] for row in approved["items"]}
    logs = client.get(
        "/api/v1/reviews/audit-logs", params={"target_type": "question", "target_id": qid}
    ).json()["items"]
    # 审计列表按 id（uuid4）升序而非时间序，这里按 (action, decision) 集合比较
    assert sorted((log["action"], log["decision"]) for log in logs) == [
        ("approve", "approved"),
        ("submit_review", "pending"),
    ]
    pending = client.get("/api/v1/reviews/pending", params={"target_type": "question"}).json()
    assert qid not in {row["target_id"] for row in pending["items"]}


def test_week2_manual_entry_self_review_and_auth_required(week2_env: dict[str, Any]) -> None:
    """手动录入草稿→补全→提交；自审 403；未登录写操作 401。"""
    client: TestClient = week2_env["client"]
    admin, admin_headers = _auth(client, "w2_manual_admin")
    _member, member_headers = _auth(client, "w2_manual_member")

    # 未登录写操作 401
    assert (
        client.post("/api/v1/ingest/batches", json={"title": "x", "subject": "physics"}).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/assets", content=_png_bytes(), headers={"Content-Type": "image/png"}
        ).status_code
        == 401
    )
    assert client.post("/api/v1/reviews/question/q_x/submit").status_code == 401
    assert client.post("/api/v1/teaching-paths", json={}).status_code == 401

    batch = client.post(
        "/api/v1/ingest/batches",
        json={"title": "自建手动录入批次", "subject": "physics"},
        headers=admin_headers,
    ).json()
    # 手动录入空草稿
    draft = client.post(
        f"/api/v1/ingest/batches/{batch['id']}/items", json={}, headers=member_headers
    )
    assert draft.status_code == 201, draft.text
    item = draft.json()
    assert item["origin"] == "manual" and item["status"] == "draft" and item["payload"] == {}
    # 不完整直接提交 → 422
    incomplete = client.post(f"/api/v1/ingest/items/{item['id']}/submit", headers=member_headers)
    assert incomplete.status_code == 422 and _error_code(incomplete) == "INGEST_PAYLOAD_INCOMPLETE"
    # 补全 → 提交
    filled = client.patch(
        f"/api/v1/ingest/items/{item['id']}",
        json=_solution_payload(
            "自建手动录入题：初速度为 0 的匀加速直线运动，a=2 m/s²，求 3 s 内位移。"
        ),
        headers=member_headers,
    )
    assert filled.status_code == 200 and filled.json()["status"] == "edited"
    submitted = client.post(f"/api/v1/ingest/items/{item['id']}/submit", headers=member_headers)
    assert submitted.status_code == 200, submitted.text
    qid = submitted.json()["question_id"]
    approved = client.post(
        f"/api/v1/reviews/question/{qid}/decide",
        json={"decision": "approved_with_changes", "comment": "验收"},
        headers=admin_headers,
    )
    assert approved.status_code == 200 and approved.json()["status"] == "approved_with_changes"

    # admin 自己录入并提交 → 自审 403 SELF_REVIEW_FORBIDDEN
    own = client.post(
        f"/api/v1/ingest/batches/{batch['id']}/items", json={}, headers=admin_headers
    ).json()
    assert (
        client.patch(
            f"/api/v1/ingest/items/{own['id']}",
            json=_solution_payload("自建自审用例题：位移公式 x = v0 t + ½ a t²。"),
            headers=admin_headers,
        ).status_code
        == 200
    )
    own_submit = client.post(f"/api/v1/ingest/items/{own['id']}/submit", headers=admin_headers)
    assert own_submit.status_code == 200
    self_review = client.post(
        f"/api/v1/reviews/question/{own_submit.json()['question_id']}/decide",
        json={"decision": "approved"},
        headers=admin_headers,
    )
    assert self_review.status_code == 403 and _error_code(self_review) == "SELF_REVIEW_FORBIDDEN"


# ---------------------------------------------------------------------------
# PATCH status 收紧
# ---------------------------------------------------------------------------


def test_week2_patch_status_locked_go_through_reviews(week2_env: dict[str, Any]) -> None:
    """sources/knowledge_nodes/questions 的 PATCH 带 status → 422 且不落库；状态只能走把关台。"""
    client: TestClient = week2_env["client"]
    _admin, admin_headers = _auth(client, "w2_status_admin")
    _member, member_headers = _auth(client, "w2_status_member")

    source = client.post(
        "/api/v1/sources",
        json={
            "level": "B",
            "source_type": "self_authored",
            "name": "自建验收出处",
            "entered_by": "w2_status_admin",
            "usage_scope": "local_only",
        },
    )
    assert source.status_code == 201, source.text
    sid = source.json()["id"]
    for payload in (
        {"status": "approved"},
        {"status": "draft"},
        {"level": "A", "status": "approved"},
    ):
        resp = client.patch(f"/api/v1/sources/{sid}", json=payload)
        assert resp.status_code == 422 and _error_code(resp) == "VALIDATION_ERROR"
    assert client.get(f"/api/v1/sources/{sid}").json()["status"] == "draft"

    node = client.post(
        "/api/v1/knowledge-nodes",
        json={
            "name": "自建验收节点",
            "subject": "physics",
            "stage": "senior",
            "node_type": "knowledge_point",
            "exam_frequency": "unknown",
            "difficulty": 2,
            "teaching_path": "normal",
        },
    )
    assert node.status_code == 201, node.text
    nid = node.json()["id"]
    resp = client.patch(f"/api/v1/knowledge-nodes/{nid}", json={"status": "approved"})
    assert resp.status_code == 422 and _error_code(resp) == "VALIDATION_ERROR"
    assert client.get(f"/api/v1/knowledge-nodes/{nid}").json()["status"] == "draft"

    question = client.post(
        "/api/v1/questions",
        json={
            "subject": "physics",
            "question_form": "solution",
            "stem": {"text": "自建状态机用例题：x = v t。", "latex": [], "figure_refs": []},
            "answer": "自建答案",
        },
    )
    assert question.status_code == 201, question.text
    qid = question.json()["id"]
    resp = client.patch(f"/api/v1/questions/{qid}", json={"status": "approved"})
    assert resp.status_code == 422 and _error_code(resp) == "VALIDATION_ERROR"
    assert client.get(f"/api/v1/questions/{qid}").json()["status"] == "draft"

    # 正确路径：member 用 Bearer 提交 → admin 审核通过（admin 自提自审会被 SELF_REVIEW 拒绝）
    sub = client.post(f"/api/v1/reviews/question/{qid}/submit", headers=member_headers)
    assert sub.status_code == 200 and sub.json()["status"] == "pending_review"
    dec = client.post(
        f"/api/v1/reviews/question/{qid}/decide",
        json={"decision": "approved"},
        headers=admin_headers,
    )
    assert dec.status_code == 200 and dec.json()["status"] == "approved"


# ---------------------------------------------------------------------------
# 教学路径配置
# ---------------------------------------------------------------------------


def _node_payload(name: str, subject: str, volume: str, teaching_path: str) -> dict[str, object]:
    return {
        "name": name,
        "subject": subject,
        "stage": "senior",
        "volume": volume,
        "node_type": "knowledge_point",
        "exam_frequency": "unknown",
        "difficulty": 2,
        "teaching_path": teaching_path,
    }


def test_week2_teaching_path_samples(week2_env: dict[str, Any]) -> None:
    """物理样板：必修三 skip、选必一 normal、选必二 pending；数学样板独立；重复 apply 幂等。"""
    client: TestClient = week2_env["client"]
    _admin, headers = _auth(client, "w2_tp_admin")

    ids: dict[str, str] = {}
    for key, payload in {
        "phy3": _node_payload("自建物理必修三节点", "physics", "人教版 必修第三册", "normal"),
        "xb1": _node_payload("自建物理选必一节点", "physics", "人教版 选择性必修第一册", "normal"),
        "xb2": _node_payload("自建物理选必二节点", "physics", "人教版 选择性必修第二册", "normal"),
        "math": _node_payload("自建数学平面向量节点", "math", "人教A版必修第二册", "pending"),
    }.items():
        resp = client.post("/api/v1/knowledge-nodes", json=payload)
        assert resp.status_code == 201, resp.text
        ids[key] = resp.json()["id"]

    physics = json.loads((SAMPLES_DIR / "physics-senior.json").read_text(encoding="utf-8"))
    created = client.post("/api/v1/teaching-paths", json=physics, headers=headers)
    assert created.status_code == 201, created.text
    tp = created.json()
    assert tp["subject"] == "physics" and tp["is_default"] is True and tp["version"] == 1

    applied = client.post(f"/api/v1/teaching-paths/{tp['id']}/apply", headers=headers)
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result["applied"] == 2 and result["unchanged"] == 1 and result["version"] == 2
    assert client.get(f"/api/v1/knowledge-nodes/{ids['phy3']}").json()["teaching_path"] == "skip"
    assert client.get(f"/api/v1/knowledge-nodes/{ids['xb1']}").json()["teaching_path"] == "normal"
    assert client.get(f"/api/v1/knowledge-nodes/{ids['xb2']}").json()["teaching_path"] == "pending"
    # 数学节点不受物理样板影响
    assert client.get(f"/api/v1/knowledge-nodes/{ids['math']}").json()["teaching_path"] == "pending"

    again = client.post(f"/api/v1/teaching-paths/{tp['id']}/apply", headers=headers)
    assert again.status_code == 200
    assert again.json()["applied"] == 0 and again.json()["unchanged"] == 3

    math = json.loads((SAMPLES_DIR / "math-senior.json").read_text(encoding="utf-8"))
    math_tp = client.post("/api/v1/teaching-paths", json=math, headers=headers)
    assert math_tp.status_code == 201, math_tp.text
    math_applied = client.post(
        f"/api/v1/teaching-paths/{math_tp.json()['id']}/apply", headers=headers
    )
    assert math_applied.status_code == 200
    assert math_applied.json()["applied"] == 1 and math_applied.json()["unchanged"] == 0
    assert client.get(f"/api/v1/knowledge-nodes/{ids['math']}").json()["teaching_path"] == "normal"
    # 物理节点仍保持物理样板结果
    assert client.get(f"/api/v1/knowledge-nodes/{ids['phy3']}").json()["teaching_path"] == "skip"

    listed = client.get("/api/v1/teaching-paths", params={"subject": "physics"}).json()
    assert [row["id"] for row in listed["items"]] == [tp["id"]]


# ---------------------------------------------------------------------------
# 导入模板示例包：校验 → 导入 → API → 审核发布
# ---------------------------------------------------------------------------


def test_week2_import_template_sample_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """示例包校验通过、导入器落临时库、API 可读、经把关台审核 approved。"""
    validated = subprocess.run(
        [sys.executable, str(VALIDATE_SCRIPT), str(SAMPLE_IMPORT_DIR)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert validated.returncode == 0, validated.stdout + validated.stderr
    report = json.loads(validated.stdout)
    assert report["ok"] is True and report["errors"] == []
    assert report["counts"] == {
        "sources": 3,
        "knowledge_nodes": 4,
        "knowledge_edges": 3,
        "questions": 3,
        "audit_logs": 0,
        "figures": 1,
    }

    db_path = tmp_path / "imported.db"
    files_dir = tmp_path / "imported-files"
    command = [
        sys.executable,
        str(IMPORT_SCRIPT),
        "--package",
        str(SAMPLE_IMPORT_DIR),
        "--db",
        str(db_path),
        "--files-dir",
        str(files_dir),
    ]
    first = subprocess.run(
        command, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", check=False
    )
    assert first.returncode == 0, first.stdout + first.stderr
    stats = json.loads(first.stdout)
    assert stats["ok"] is True and stats["dry_run"] is False
    assert stats["imported"] == {
        "assets": 1,
        "figures": 1,
        "sources": 3,
        "knowledge_nodes": 4,
        "knowledge_edges": 3,
        "questions": 3,
        "audit_logs": 0,
    }
    second = subprocess.run(
        command, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", check=False
    )
    assert second.returncode == 0, second.stdout + second.stderr
    stats2 = json.loads(second.stdout)
    assert all(value == 0 for value in stats2["imported"].values())
    assert stats2["assets_written"] == 0 and stats2["rehashed"] == 0

    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    with TestClient(create_app()) as client:
        _admin, admin_headers = _auth(client, "w2_import_admin")
        _member, member_headers = _auth(client, "w2_import_member")
        questions = client.get("/api/v1/questions", params={"status": "draft", "limit": 200}).json()
        assert len(questions["items"]) == 3
        figure = client.get("/api/v1/figures/sample_fig_ticker_tape")
        if figure.status_code == 404:
            # 示例 figure id 以导入包为准，这里从数据库读取实际 id 再取
            conn = sqlite3.connect(db_path)
            try:
                figure_id = conn.execute("SELECT id FROM figures").fetchone()[0]
            finally:
                conn.close()
            figure = client.get(f"/api/v1/figures/{figure_id}")
        assert figure.status_code == 200, figure.text
        figure_body = figure.json()
        assert figure_body["content_url"] == f"/api/v1/assets/{figure_body['asset_id']}/content"
        content = client.get(figure_body["content_url"])
        assert content.status_code == 200 and content.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert (
            hashlib.sha256(content.content).hexdigest()
            == client.get(f"/api/v1/assets/{figure_body['asset_id']}").json()["sha256"]
        )

        # 导入的示例题走把关台：member 提交 → admin 审核 approved（发布）
        qid = questions["items"][0]["id"]
        sub = client.post(f"/api/v1/reviews/question/{qid}/submit", headers=member_headers)
        assert sub.status_code == 200, sub.text
        dec = client.post(
            f"/api/v1/reviews/question/{qid}/decide",
            json={"decision": "approved"},
            headers=admin_headers,
        )
        assert dec.status_code == 200 and dec.json()["status"] == "approved"
        approved = client.get("/api/v1/questions", params={"status": "approved"}).json()
        assert [row["id"] for row in approved["items"]] == [qid]
        assert client.get("/api/v1/sources").json()["next_cursor"] is None
        assert len(client.get("/api/v1/sources", params={"limit": 200}).json()["items"]) == 3
        assert (
            len(client.get("/api/v1/knowledge-nodes", params={"limit": 200}).json()["items"]) == 4
        )
