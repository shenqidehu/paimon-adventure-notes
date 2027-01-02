"""S3-F 演示数据包测试：自建演示数据边界 + 构建脚本产出的演示库状态/读接口。

全部在 pytest 临时目录（``tmp_path`` / ``tmp_path_factory``）内执行，不触碰仓库
``server/data/``、``corpus/`` 或仓库外资料目录，不联网。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.demo_data.build_demo_db import (  # noqa: E402
    ADMIN_DISPLAY_NAME,
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    MEMBER_DISPLAY_NAME,
    MEMBER_PASSWORD,
    MEMBER_USERNAME,
    build_demo_db,
)

DEMO_DIR = REPO_ROOT / "shared" / "samples" / "demo-pack"
IMPORT_DIR = DEMO_DIR / "import"
CONTENT_DIR = DEMO_DIR / "content-pack"
NQT_FILE = DEMO_DIR / "new-question-types" / "new-question-types.jsonl"

#: 演示数据文件（.json/.jsonl）里不得出现的真实教辅/用户数据来源标记。
FORBIDDEN_DATA_MARKERS = (
    "user_upload",
    "gaokao_real",
    "study_guide",
    "corpus/",
    "server/data",
    "D:\\归档",
)
#: 面向用户的展示文案（JSONL 数据行与 seed/*.json）不得出现的设计稿口吻标记；
#: 说明性元数据 manifest.json（不入库、不进界面）与 README 不在此列。
DESIGN_COPY_MARKERS = ("演示", "虚构", "版式", "自建", "自编")
ALLOWED_RELATIONS = {
    "contains",
    "prerequisite",
    "successor",
    "easily_confused",
    "cross_chapter_same_origin",
    "method_related",
}
REVIEW_TABLES = (
    "sources",
    "knowledge_nodes",
    "questions",
    "rubrics",
    "question_types",
    "new_question_types",
)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _open_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture(scope="module")
def built_demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, dict[str, Any]]]:
    """构建一次演示库到模块级临时目录，供只读/状态断言与 API 测试复用。"""
    out_dir = tmp_path_factory.mktemp("demo-build") / "demo-data"
    result = build_demo_db(out_dir, fresh=True)
    assert result["ok"] is True, result.get("error")
    yield out_dir, result


# ---------------------------------------------------------------------------
# 一、演示包文件本身：全部自编、规模下限、字段边界
# ---------------------------------------------------------------------------


def test_demo_pack_sources_are_self_authored_and_scales_ok() -> None:
    """演示包全部自编：出处口径、数据文件无真实教辅标记、各类实体数量达到下限。"""
    sources = _read_jsonl(IMPORT_DIR / "sources.jsonl")
    assert 3 <= len(sources) <= 5
    for source in sources:
        assert source["level"] == "C"
        assert source["source_type"] == "self_authored"
        assert source["usage_scope"] in {"local_only", "personal", "global"}
        # C 级自建内容不声明 global（global 仅 A/B 级审核通过的来源可用）
        assert source["usage_scope"] != "global"
        license_note = source["license_note"] or ""
        assert "本项目原创内容" in license_note
        assert "可随仓库公开" in license_note
        assert "真实教辅" in license_note

    # 数据文件（.json/.jsonl）不含真实教辅/用户数据来源标记；README 等说明文字不在此列。
    data_files = [
        path for path in sorted(DEMO_DIR.rglob("*")) if path.suffix in {".json", ".jsonl"}
    ]
    assert data_files, "演示包缺少 JSON/JSONL 数据文件"
    for path in data_files:
        text = path.read_text(encoding="utf-8")
        for marker in FORBIDDEN_DATA_MARKERS:
            assert marker not in text, f"{path.name} 含禁止标记 {marker}"

    # 展示文案自然化：数据行与 seed 种子不含设计稿口吻标记（manifest 说明性元数据除外）。
    display_files = [path for path in data_files if path.name != "manifest.json"]
    assert any("seed" in path.parts for path in display_files), "演示包缺少 seed 活动种子文件"
    for path in display_files:
        text = path.read_text(encoding="utf-8")
        for marker in DESIGN_COPY_MARKERS:
            assert marker not in text, f"{path.relative_to(DEMO_DIR)} 含设计稿口吻标记 {marker}"

    nodes = _read_jsonl(IMPORT_DIR / "knowledge_nodes.jsonl")
    edges = _read_jsonl(IMPORT_DIR / "knowledge_edges.jsonl")
    questions = _read_jsonl(IMPORT_DIR / "questions.jsonl")
    assert 10 <= len(nodes) <= 14
    assert 12 <= len(edges) <= 20
    assert 12 <= len(questions) <= 16
    assert {q["question_form"] for q in questions} >= {
        "choice",
        "fill_blank",
        "solution",
        "experiment",
    }
    assert {n["node_type"] for n in nodes} >= {
        "chapter",
        "knowledge_point",
        "method",
        "experiment",
    }
    assert sum(1 for n in nodes if n["node_type"] == "chapter" and n["parent_id"] is None) == 2
    for node in nodes:
        desc = node["description"]
        assert set(desc) == {
            "concept",
            "formula",
            "applicable_conditions",
            "common_mistakes",
            "note",
        }
        assert isinstance(desc["concept"], str) and desc["concept"]
        assert isinstance(desc["common_mistakes"], list)
    # 至少一半节点带公式字段，供知识总结卡/知识星图展示
    assert sum(1 for n in nodes if n["description"]["formula"]) >= len(nodes) // 2
    assert {e["relation_type"] for e in edges} <= ALLOWED_RELATIONS
    assert {"contains", "prerequisite"} <= {e["relation_type"] for e in edges}
    assert len({q["id"] for q in questions}) == len(questions)
    assert len({q["content_hash"] for q in questions}) == len(questions)

    rubrics = _read_jsonl(CONTENT_DIR / "entities" / "rubrics.jsonl")
    qtypes = _read_jsonl(CONTENT_DIR / "entities" / "question_types.jsonl")
    links = _read_jsonl(CONTENT_DIR / "entities" / "question_links.jsonl")
    assert len(rubrics) >= 8
    assert len(qtypes) >= 4
    assert len(links) >= 10
    by_qid = {q["id"]: q for q in questions}
    for rubric in rubrics:
        points = rubric["scoring_points"]
        assert 2 <= len(points) <= 4
        assert rubric["total_points"] == sum(point["points"] for point in points)
        assert rubric["id"] == f"rb-{rubric['question_id']}-v{rubric['version']}"
        assert rubric["question_id"] in by_qid
        assert rubric["status"] in {"draft", "pending_review"}
    assert {by_qid[r["question_id"]]["question_form"] for r in rubrics} >= {
        "solution",
        "experiment",
    }
    type_ids = {qt["id"] for qt in qtypes}
    assert all(qt["id"].startswith("qt-") for qt in qtypes)
    linked_with_types = [link for link in links if link["question_types"]]
    assert len(linked_with_types) >= 8
    assert all(set(link["question_types"]) <= type_ids for link in linked_with_types)
    link_qids = {link["question_id"] for link in links}
    for question in questions:
        if question["question_form"] in {"solution", "experiment"}:
            assert question["id"] in link_qids

    nqts = _read_jsonl(NQT_FILE)
    assert 2 <= len(nqts) <= 3
    expected_nqt_keys = {
        "title",
        "chapter",
        "category",
        "source_question_ids",
        "new_where",
        "test_what",
        "how_to_solve",
        "related_question_type_ids",
        "sources",
        "ai_info",
    }
    for item in nqts:
        assert set(item) == expected_nqt_keys
        assert item["source_question_ids"]
        assert all(qid in by_qid for qid in item["source_question_ids"])
        assert all(tid in type_ids for tid in item["related_question_type_ids"])
        assert all(sid in {s["id"] for s in sources} for sid in item["sources"])
        assert item["ai_info"]["generated"] is False
        assert 1 <= len(item["new_where"]) <= 5000


# ---------------------------------------------------------------------------
# 二、构建脚本产出的演示库：规模、全部关键资源 approved、审计与内联关联
# ---------------------------------------------------------------------------


def test_build_demo_db_counts_and_all_key_resources_approved(
    built_demo: tuple[Path, dict[str, Any]],
) -> None:
    out_dir, result = built_demo
    db_path = out_dir / "q1.db"
    files_dir = out_dir / "files"
    assert db_path.is_file() and files_dir.is_dir()
    assert result["out"] == str(out_dir.resolve())

    counts = result["counts"]
    assert counts["questions"] == 16
    assert counts["rubrics"] == 11
    assert counts["question_types"] == 4
    assert counts["new_question_types"] == 3
    assert counts["knowledge_nodes"] == 13
    assert counts["knowledge_edges"] == 18
    assert counts["sources"] == 4
    assert counts["figures"] == 1
    assert counts["assets"] == 1
    assert counts["accounts"] == 2
    assert counts["audit_logs"] >= 100
    # 活动种子：教学路径 / 选题单 / 回响 / 练习 / 批阅 / 任务 / 笔记 / 提示词
    assert counts["teaching_paths"] == 1
    assert counts["selection_sheets"] == 2
    assert counts["selection_sheet_items"] == 11
    assert counts["echo_items"] == 12
    assert counts["echo_events"] == 32
    assert counts["practice_sessions"] == 4
    assert counts["practice_answers"] == 16
    assert counts["grading_sessions"] == 4
    assert counts["grading_points"] == 14
    assert counts["jobs"] == 5
    assert counts["notes"] == 6
    assert counts["note_versions"] == 7
    assert counts["prompt_templates"] == 1
    assert counts["prompt_versions"] == 1
    assert len(result["new_question_type_ids"]) == 3
    assert all(nid.startswith("nqt_") for nid in result["new_question_type_ids"])
    # 构建结束后演示库是干净的单文件（-wal/-shm 残留已清理，可搬运）
    assert not (out_dir / "q1.db-wal").exists()
    assert not (out_dir / "q1.db-shm").exists()
    # 自建示意图资产已落盘（内容寻址）
    asset_files = [path for path in files_dir.rglob("*") if path.is_file()]
    assert len(asset_files) == 1
    # 本地备份：1 份真实可搬运的备份 zip（随 demo-data 一起分发，供备份页展示与校验）
    backup_files = sorted((out_dir / "backups").glob("q1-backup-*.zip"))
    assert len(backup_files) == 1
    assert result["seed"]["backup_id"] == backup_files[0].stem

    conn = _open_db(db_path)
    try:
        for table in REVIEW_TABLES:
            row = conn.execute(
                f"SELECT COUNT(*) AS n FROM {table} WHERE status != 'approved'"
            ).fetchone()
            assert row["n"] == 0, f"{table} 仍有未 approved 的行"
        roles = {
            row["username"]: row["role"] for row in conn.execute("SELECT username, role FROM users")
        }
        assert roles == {ADMIN_USERNAME: "admin", MEMBER_USERNAME: "member"}
        # 显示名在库里是正确的 UTF-8 中文（不是控制台编码乱码），且不含设计稿口吻
        display_names = {
            row["username"]: row["display_name"]
            for row in conn.execute("SELECT username, display_name FROM users")
        }
        assert display_names == {
            ADMIN_USERNAME: ADMIN_DISPLAY_NAME,
            MEMBER_USERNAME: MEMBER_DISPLAY_NAME,
        }
        assert display_names[ADMIN_USERNAME] == "陈知远"
        assert display_names[MEMBER_USERNAME] == "苏小满"
        assert all("演示" not in (name or "") for name in display_names.values())

        # 任务队列：Worker 真实执行结果（3 done / 1 failed 带 error / 1 queued）
        job_rows = conn.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status").fetchall()
        assert {row["status"]: row["n"] for row in job_rows} == {
            "done": 3,
            "failed": 1,
            "queued": 1,
        }
        failed_job = conn.execute(
            "SELECT type, attempts, error, finished_at FROM jobs WHERE status = 'failed'"
        ).fetchone()
        assert failed_job["type"] == "ingest.recognize"
        assert failed_job["attempts"] == 3
        assert failed_job["error"] and "Ingest page not found" in failed_job["error"]
        assert failed_job["finished_at"]
        done_jobs = conn.execute(
            "SELECT type, attempts, result_ref, error FROM jobs WHERE status = 'done'"
        ).fetchall()
        assert all(
            row["type"] == "noop" and row["attempts"] == 1 and row["result_ref"] == "noop:ok"
            for row in done_jobs
        )
        queued_job = conn.execute(
            "SELECT type, attempts, started_at FROM jobs WHERE status = 'queued'"
        ).fetchone()
        assert queued_job["type"] == "ingest.recognize" and queued_job["attempts"] == 0
        assert queued_job["started_at"] is None

        # 回响事件、批阅采分点、笔记版本快照
        assert conn.execute("SELECT COUNT(*) AS n FROM echo_events").fetchone()["n"] == 32
        assert conn.execute("SELECT COUNT(*) AS n FROM grading_points").fetchone()["n"] == 14
        versioned_notes = conn.execute(
            "SELECT note_id, COUNT(*) AS n FROM note_versions GROUP BY note_id HAVING COUNT(*) = 2"
        ).fetchall()
        assert len(versioned_notes) == 1
        assert (
            conn.execute("SELECT COUNT(*) AS n FROM notes WHERE version = 2").fetchone()["n"] == 1
        )

        # 教学路径已应用到物理节点：normal 10 / skip 2 / pending 1（含数学 4 个 normal）
        markers = {
            row["teaching_path"]: row["n"]
            for row in conn.execute(
                "SELECT teaching_path, COUNT(*) AS n FROM knowledge_nodes GROUP BY teaching_path"
            )
        }
        assert markers == {"normal": 10, "skip": 2, "pending": 1}
        # 不预置 AI provider / 模型路由 / 密钥；提示词 1 个模板 1 个已发布版本
        assert conn.execute("SELECT COUNT(*) AS n FROM ai_providers").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM ai_model_routes").fetchone()["n"] == 0
        prompt_row = conn.execute(
            "SELECT t.active_version, v.status, v.version FROM prompt_templates t "
            "JOIN prompt_versions v ON v.template_id = t.id"
        ).fetchone()
        assert prompt_row["active_version"] == 1
        assert prompt_row["version"] == 1 and prompt_row["status"] == "published"

        question = conn.execute("SELECT * FROM questions WHERE id = ?", ("demo_q05",)).fetchone()
        rubric = json.loads(question["rubric"])
        assert rubric["rubric_id"] == "rb-demo_q05-v1"
        assert rubric["total_points"] == 10.0
        assert len(rubric["scoring_points"]) == 4
        assert json.loads(question["question_types"]) == ["qt-demo-phy-brake-chase"]
        assert question["status"] == "approved"

        new_types = conn.execute(
            "SELECT id, status, version, source_question_ids, related_question_type_ids "
            "FROM new_question_types ORDER BY id"
        ).fetchall()
        assert [row["id"] for row in new_types] == sorted(result["new_question_type_ids"])
        for row in new_types:
            assert row["status"] == "approved" and row["version"] >= 3
            for qid in json.loads(row["source_question_ids"]):
                q = conn.execute("SELECT status FROM questions WHERE id = ?", (qid,)).fetchone()
                assert q is not None and q["status"] == "approved"
            for tid in json.loads(row["related_question_type_ids"]):
                qt = conn.execute(
                    "SELECT status FROM question_types WHERE id = ?", (tid,)
                ).fetchone()
                assert qt is not None and qt["status"] == "approved"

        approve_count = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_logs "
            "WHERE action = 'approve' AND decision = 'approved'"
        ).fetchone()["n"]
        # 4 sources + 13 nodes + 16 questions + 11 rubrics + 4 question_types + 3 new_question_types
        assert approve_count == 4 + 13 + 16 + 11 + 4 + 3
        link_count = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'link_content'"
        ).fetchone()["n"]
        assert link_count == 11
        created_count = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'create_new_question_type'"
        ).fetchone()["n"]
        assert created_count == 3
        # 每一条审核通过都经 member 提交、admin 决定（无自审）
        self_review = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'approve' "
            "AND submitted_by = reviewed_by"
        ).fetchone()["n"]
        assert self_review == 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 二·五、演示库交给服务端：两个演示账号的活动种子（逐页可见性 + 归属隔离）
# ---------------------------------------------------------------------------


def test_demo_activity_seed_visible_for_both_accounts(
    built_demo: tuple[Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """admin / member 登录后，活动种子各页均有内容。

    覆盖：教学路径、选题单、回响、练习、批阅、任务、笔记、提示词、备份。
    """
    out_dir, result = built_demo
    monkeypatch.setenv("Q1_DB_PATH", str(out_dir / "q1.db"))
    monkeypatch.setenv("Q1_FILES_DIR", str(out_dir / "files"))
    from app.main import create_app

    with TestClient(create_app()) as client:
        login_admin = client.post(
            "/api/v1/auth/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
        )
        assert login_admin.status_code == 200, login_admin.text
        login_member = client.post(
            "/api/v1/auth/login",
            json={"username": MEMBER_USERNAME, "password": MEMBER_PASSWORD},
        )
        assert login_member.status_code == 200, login_member.text
        admin = {"Authorization": f"Bearer {login_admin.json()['token']}"}
        member = {"Authorization": f"Bearer {login_member.json()['token']}"}
        admin_headers_me = client.get("/api/v1/auth/me", headers=admin)
        assert admin_headers_me.status_code == 200
        assert admin_headers_me.json()["display_name"] == ADMIN_DISPLAY_NAME
        member_me = client.get("/api/v1/auth/me", headers=member)
        assert member_me.status_code == 200
        assert member_me.json()["display_name"] == MEMBER_DISPLAY_NAME

        def get_json(
            path: str,
            *,
            headers: dict[str, str] | None = None,
            params: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            response = client.get(path, headers=headers, params=params)
            assert response.status_code == 200, (path, response.status_code, response.text[:300])
            return response.json()

        # ---- 教学路径（公开读）----
        paths = get_json("/api/v1/teaching-paths", params={"limit": 100})
        assert len(paths["items"]) == 1
        path = paths["items"][0]
        assert path["name"] == "高二物理 · 匀变速直线运动教学路径"
        assert path["subject"] == "physics" and path["stage"] == "senior"
        assert path["version"] == 2 and path["is_default"] is True
        assert path["created_by"]
        preview = client.post(f"/api/v1/teaching-paths/{path['id']}/apply-preview")
        assert preview.status_code == 200, preview.text
        assert len(preview.json()["nodes"]) == 9
        assert preview.json()["would_change"] == 0  # 已应用：节点标记与配置一致
        assert preview.json()["unchanged"] == 9

        nodes = get_json("/api/v1/knowledge-nodes", params={"status": "approved", "limit": 200})
        assert len(nodes["items"]) == 13
        dist: dict[str, int] = {"normal": 0, "skip": 0, "pending": 0}
        for node in nodes["items"]:
            dist[node["teaching_path"]] += 1
        assert dist == {"normal": 10, "skip": 2, "pending": 1}
        assert {n["id"] for n in nodes["items"] if n["teaching_path"] == "skip"} == {
            "demo_kn_phy_avgv",
            "demo_kn_phy_freefall",
        }
        assert {n["id"] for n in nodes["items"] if n["teaching_path"] == "pending"} == {
            "demo_kn_phy_chase"
        }

        # ---- demo_admin：选题单 / 组卷 ----
        admin_sheets = get_json("/api/v1/selection-sheets", headers=admin, params={"limit": 50})
        assert admin_sheets["total"] == 1
        sheet = admin_sheets["items"][0]
        assert sheet["title"] == "匀变速直线运动单元巩固卷"
        assert sheet["status"] == "assembled" and sheet["item_count"] == 7
        detail = get_json(f"/api/v1/selection-sheets/{sheet['id']}", headers=admin)
        assert [it["order"] for it in detail["items"]] == [1, 2, 3, 4, 5, 6, 7]
        assert [it["question_id"] for it in detail["items"]] == [
            "demo_q01",
            "demo_q03",
            "demo_q05",
            "demo_q06",
            "demo_q07",
            "demo_q08",
            "demo_q10",
        ]
        assert all(it["question"]["estimated_score"] > 0 for it in detail["items"])
        assembled = client.post(f"/api/v1/selection-sheets/{sheet['id']}/assemble", headers=admin)
        assert assembled.status_code == 200, assembled.text
        assert assembled.json()["question_count"] == 7
        assert assembled.json()["estimated_total_score"] == 49.0

        # ---- demo_admin：回响（四阶 + 掌握 + 已丢弃）----
        admin_echo = get_json("/api/v1/echo/items", headers=admin, params={"limit": 100})
        assert admin_echo["total"] == 8 and len(admin_echo["items"]) == 8
        a_items = {it["question_id"]: it for it in admin_echo["items"]}
        assert (a_items["demo_q05"]["stage"], a_items["demo_q05"]["status"]) == (2, "doing")
        assert (a_items["demo_q07"]["stage"], a_items["demo_q07"]["status"]) == (3, "doing")
        assert (a_items["demo_q08"]["stage"], a_items["demo_q08"]["status"]) == (1, "pending")
        assert (a_items["demo_q06"]["stage"], a_items["demo_q06"]["status"]) == (1, "doing")
        assert (a_items["demo_q10"]["stage"], a_items["demo_q10"]["status"]) == (2, "doing")
        assert (a_items["demo_q12"]["stage"], a_items["demo_q12"]["status"]) == (4, "mastered")
        assert (a_items["demo_q03"]["stage"], a_items["demo_q03"]["status"]) == (4, "doing")
        assert a_items["demo_q04"]["status"] == "dropped"
        assert {it["stage"] for it in admin_echo["items"]} == {1, 2, 3, 4}
        assert all(it["reason"] for it in admin_echo["items"])
        a_summary = get_json("/api/v1/echo/summary", headers=admin)
        assert a_summary["total"] == 8 and a_summary["active"] == 7
        assert a_summary["to_redo"] == 6
        assert a_summary["pending"] == 1 and a_summary["doing"] == 5
        assert a_summary["mastered"] == 1 and a_summary["dropped"] == 1
        assert a_summary["by_stage"] == {"1": 2, "2": 2, "3": 1, "4": 2}

        # ---- demo_admin：练习（1 已完成 + 1 进行中）----
        admin_practice = get_json("/api/v1/practice/sessions", headers=admin, params={"limit": 50})
        assert admin_practice["total"] == 2
        by_status = {s["status"]: s for s in admin_practice["items"]}
        assert set(by_status) == {"finished", "active"}
        finished_detail = get_json(
            f"/api/v1/practice/sessions/{by_status['finished']['id']}", headers=admin
        )
        assert len(finished_detail["questions"]) == 5
        assert len(finished_detail["answers"]) == 5
        assert sum(1 for a in finished_detail["answers"] if a["is_correct"] is True) == 4
        assert sum(1 for a in finished_detail["answers"] if a["is_correct"] is False) == 1
        active_detail = get_json(
            f"/api/v1/practice/sessions/{by_status['active']['id']}", headers=admin
        )
        assert len(active_detail["answers"]) == 3
        assert active_detail["finished_at"] is None
        assert any(a["is_correct"] is None for a in active_detail["answers"])
        assert any(a["is_correct"] is False for a in active_detail["answers"])

        # ---- demo_admin：批阅（1 已定稿 + 1 草稿含存疑采分点）----
        admin_grading = get_json("/api/v1/grading/sessions", headers=admin, params={"limit": 50})
        assert admin_grading["total"] == 2
        g_by_status = {s["status"]: s for s in admin_grading["items"]}
        assert set(g_by_status) == {"finalized", "draft"}
        finalized = get_json(
            f"/api/v1/grading/sessions/{g_by_status['finalized']['id']}", headers=admin
        )
        assert finalized["question_id"] == "demo_q07"
        assert finalized["score"] == 5.0 and finalized["full_score"] == 10.0
        assert [p["status"] for p in finalized["points"]] == ["hit", "miss", "miss", "hit"]
        assert all(p["name"] and p["max_score"] > 0 for p in finalized["points"])
        assert finalized["echo_item_id"] == a_items["demo_q07"]["id"]
        assert finalized["writeback_at"]
        assert finalized["summary"]["error_categories"] == ["逐差法公式", "单位换算"]
        assert finalized["summary"]["suggested_solution"]
        assert finalized["recognized_text"]
        draft = get_json(f"/api/v1/grading/sessions/{g_by_status['draft']['id']}", headers=admin)
        assert draft["question_id"] == "demo_q05" and draft["score"] is None
        assert [p["status"] for p in draft["points"]] == ["hit", "hit", "miss", "pending"]
        assert draft["summary"]["comment"]
        assert draft["echo_item_id"] is None

        # ---- demo_admin：笔记（3 条；其中 1 条带 2 个版本快照）----
        admin_notes = get_json("/api/v1/notes", headers=admin, params={"limit": 100})
        assert len(admin_notes["items"]) == 3
        versioned = [n for n in admin_notes["items"] if n["version"] == 2]
        assert len(versioned) == 1
        assert versioned[0]["title"] == "刹车问题：先判断停止时间"
        versions = get_json(f"/api/v1/notes/{versioned[0]['id']}/versions", headers=admin)
        assert [v["version"] for v in versions["items"]] == [2, 1]
        assert [v["operation"] for v in versions["items"]] == ["update", "create"]
        assert "逆向思维" in versions["items"][0]["content"]
        assert "逆向思维" not in versions["items"][1]["content"]
        assert all(n["node_id"] in {x["id"] for x in nodes["items"]} for n in admin_notes["items"])

        # ---- 任务队列（GET /jobs 公开）----
        jobs = get_json("/api/v1/jobs", params={"limit": 100})
        assert len(jobs["items"]) == 5
        job_statuses = [j["status"] for j in jobs["items"]]
        assert job_statuses.count("done") == 3
        assert job_statuses.count("failed") == 1
        assert job_statuses.count("queued") == 1
        failed_job = next(j for j in jobs["items"] if j["status"] == "failed")
        assert failed_job["type"] == "ingest.recognize"
        assert failed_job["attempts"] == 3
        assert "Ingest page not found" in failed_job["error"]
        done_jobs = [j for j in jobs["items"] if j["status"] == "done"]
        assert all(
            j["type"] == "noop" and j["result_ref"] == "noop:ok" and json.loads(j["payload_ref"])
            for j in done_jobs
        )
        queued_job = next(j for j in jobs["items"] if j["status"] == "queued")
        assert queued_job["type"] == "ingest.recognize" and queued_job["attempts"] == 0

        # ---- admin：提示词模板（1 个已发布版本）与备份 ----
        prompts = get_json("/api/v1/admin/ai/prompts", headers=admin)
        assert len(prompts["items"]) == 1
        assert prompts["items"][0]["name"] == "阅笺评语草稿"
        assert prompts["items"][0]["active_version"] == 1
        pversions = get_json(
            f"/api/v1/admin/ai/prompts/{prompts['items'][0]['id']}/versions", headers=admin
        )
        assert len(pversions["items"]) == 1
        assert pversions["items"][0]["status"] == "published"
        assert pversions["items"][0]["published_at"]
        assert get_json("/api/v1/admin/ai/providers", headers=admin)["items"] == []
        assert get_json("/api/v1/admin/ai/routes", headers=admin)["items"] == []

        backups = get_json("/api/v1/backups", headers=admin, params={"limit": 50})
        assert len(backups["items"]) == 1
        backup = backups["items"][0]
        assert backup["id"] == result["seed"]["backup_id"]
        assert backup["filename"].startswith("q1-backup-") and backup["size_bytes"] > 0
        verify = client.post("/api/v1/backups/verify", headers=admin, json={"id": backup["id"]})
        assert verify.status_code == 200, verify.text
        assert verify.json()["valid"] is True

        pending = get_json("/api/v1/reviews/pending", headers=admin, params={"limit": 200})
        assert pending["items"] == []

        # ---- demo_member：个人数据与 demo_admin 相互独立 ----
        member_sheets = get_json("/api/v1/selection-sheets", headers=member, params={"limit": 50})
        assert member_sheets["total"] == 1
        m_sheet = member_sheets["items"][0]
        assert m_sheet["title"] == "匀变速直线运动基础小练"
        assert m_sheet["status"] == "draft" and m_sheet["item_count"] == 4
        m_detail = get_json(f"/api/v1/selection-sheets/{m_sheet['id']}", headers=member)
        assert [it["question_id"] for it in m_detail["items"]] == [
            "demo_q02",
            "demo_q04",
            "demo_q09",
            "demo_q12",
        ]

        m_echo = get_json("/api/v1/echo/items", headers=member, params={"limit": 100})
        assert m_echo["total"] == 4 and len(m_echo["items"]) == 4
        m_items = {it["question_id"]: it for it in m_echo["items"]}
        assert (m_items["demo_q05"]["stage"], m_items["demo_q05"]["status"]) == (1, "pending")
        assert (m_items["demo_q07"]["stage"], m_items["demo_q07"]["status"]) == (2, "doing")
        assert (m_items["demo_q08"]["stage"], m_items["demo_q08"]["status"]) == (3, "doing")
        assert (m_items["demo_q11"]["stage"], m_items["demo_q11"]["status"]) == (4, "mastered")
        m_summary = get_json("/api/v1/echo/summary", headers=member)
        assert m_summary["total"] == 4 and m_summary["active"] == 4
        assert m_summary["to_redo"] == 3 and m_summary["mastered"] == 1
        assert m_summary["dropped"] == 0
        assert m_summary["by_stage"] == {"1": 1, "2": 1, "3": 1, "4": 1}

        m_practice = get_json("/api/v1/practice/sessions", headers=member, params={"limit": 50})
        assert m_practice["total"] == 2
        m_ps = {s["status"]: s for s in m_practice["items"]}
        assert set(m_ps) == {"finished", "active"}
        m_finished = get_json(f"/api/v1/practice/sessions/{m_ps['finished']['id']}", headers=member)
        m_active = get_json(f"/api/v1/practice/sessions/{m_ps['active']['id']}", headers=member)
        assert len(m_finished["answers"]) == 5 and len(m_active["answers"]) == 3
        assert sum(1 for a in m_finished["answers"] if a["is_correct"] is True) == 4
        assert sum(1 for a in m_active["answers"] if a["is_correct"] is False) == 1
        assert m_active["finished_at"] is None

        m_grading = get_json("/api/v1/grading/sessions", headers=member, params={"limit": 50})
        assert m_grading["total"] == 2
        m_g = {s["status"]: s for s in m_grading["items"]}
        assert set(m_g) == {"finalized", "draft"}
        m_final = get_json(f"/api/v1/grading/sessions/{m_g['finalized']['id']}", headers=member)
        m_draft = get_json(f"/api/v1/grading/sessions/{m_g['draft']['id']}", headers=member)
        assert m_final["question_id"] == "demo_q07"
        assert m_final["score"] == 2.0 and m_final["full_score"] == 10.0
        assert [p["status"] for p in m_final["points"]] == ["miss", "hit", "miss", "miss"]
        assert m_final["echo_item_id"] == m_items["demo_q07"]["id"]
        assert m_draft["question_id"] == "demo_q08" and m_draft["score"] is None
        assert [p["status"] for p in m_draft["points"]] == ["hit", "pending"]

        m_notes = get_json("/api/v1/notes", headers=member, params={"limit": 100})
        assert len(m_notes["items"]) == 3
        assert {n["title"] for n in m_notes["items"]} == {
            "加速度与速度变化的关系",
            "追及相遇：先找位移关系",
            "二次函数顶点坐标的两种求法",
        }

        # 公开读接口（member 身份）：题、出处、rubric、题型卡、新题型均可见
        def public_count(path: str, params: dict[str, Any]) -> int:
            return len(get_json(path, headers=member, params=params)["items"])

        assert public_count("/api/v1/questions", {"status": "approved", "limit": 200}) == 16
        assert public_count("/api/v1/sources", {"status": "approved", "limit": 200}) == 4
        assert public_count("/api/v1/rubrics", {"status": "approved", "limit": 200}) == 11
        assert public_count("/api/v1/question-types", {"status": "approved", "limit": 200}) == 4
        assert public_count("/api/v1/new-question-types", {"status": "approved", "limit": 200}) >= 3
        m_pending = get_json("/api/v1/reviews/pending", headers=member, params={"limit": 200})
        assert m_pending["items"] == []

        # ---- 归属与角色隔离（预期 403；种子没有越权暴露）----
        for path in (
            f"/api/v1/selection-sheets/{sheet['id']}",
            f"/api/v1/echo/items/{a_items['demo_q05']['id']}",
            "/api/v1/admin/ai/prompts",
            "/api/v1/backups",
        ):
            denied = client.get(path, headers=member)
            assert denied.status_code == 403, (path, denied.status_code, denied.text[:200])


# ---------------------------------------------------------------------------
# 三、演示库交给服务端：member 登录可读、admin 可见待审、审批状态机可继续走
# ---------------------------------------------------------------------------


def test_demo_db_served_by_api_member_reads_and_admin_sees_pending(
    built_demo: tuple[Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir, result = built_demo
    monkeypatch.setenv("Q1_DB_PATH", str(out_dir / "q1.db"))
    monkeypatch.setenv("Q1_FILES_DIR", str(out_dir / "files"))
    from app.main import create_app

    with TestClient(create_app()) as client:
        # demo_member 登录成功，角色为 member；公开读接口能看到全部 approved 演示内容
        login_member = client.post(
            "/api/v1/auth/login",
            json={"username": MEMBER_USERNAME, "password": MEMBER_PASSWORD},
        )
        assert login_member.status_code == 200, login_member.text
        member_headers = {"Authorization": f"Bearer {login_member.json()['token']}"}
        me = client.get("/api/v1/auth/me", headers=member_headers)
        assert me.status_code == 200 and me.json()["role"] == "member"

        nqts = client.get("/api/v1/new-question-types", params={"status": "approved", "limit": 200})
        assert nqts.status_code == 200, nqts.text
        nqt_items = nqts.json()["items"]
        assert sorted(item["id"] for item in nqt_items) == sorted(result["new_question_type_ids"])
        assert all(item["status"] == "approved" for item in nqt_items)

        checks: tuple[tuple[str, dict[str, Any], int], ...] = (
            ("/api/v1/questions", {"status": "approved", "limit": 200}, 16),
            ("/api/v1/knowledge-nodes", {"status": "approved", "limit": 200}, 13),
            ("/api/v1/knowledge-edges", {"limit": 200}, 18),
            ("/api/v1/sources", {"status": "approved", "limit": 200}, 4),
            ("/api/v1/rubrics", {"status": "approved", "limit": 200}, 11),
            ("/api/v1/question-types", {"status": "approved", "limit": 200}, 4),
        )
        for path, params, expected in checks:
            response = client.get(path, params=params)
            assert response.status_code == 200, (path, response.text)
            assert len(response.json()["items"]) == expected, path

        # 详情可读：题目内联 rubric 与题型卡；新题型详情 approved
        q_detail = client.get("/api/v1/questions/demo_q05")
        assert q_detail.status_code == 200
        assert q_detail.json()["rubric"]["rubric_id"] == "rb-demo_q05-v1"
        assert q_detail.json()["question_types"] == ["qt-demo-phy-brake-chase"]
        nqt_detail = client.get(f"/api/v1/new-question-types/{nqt_items[0]['id']}")
        assert nqt_detail.status_code == 200 and nqt_detail.json()["status"] == "approved"

        # admin 登录：演示库没有遗留待审；新题型审计留痕齐全（3 条各 3 条记录）
        login_admin = client.post(
            "/api/v1/auth/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
        )
        assert login_admin.status_code == 200, login_admin.text
        admin_headers = {"Authorization": f"Bearer {login_admin.json()['token']}"}
        pending = client.get("/api/v1/reviews/pending", params={"limit": 200})
        assert pending.status_code == 200 and pending.json()["items"] == []
        nqt_logs = client.get(
            "/api/v1/reviews/audit-logs",
            params={"target_type": "new_question_type", "limit": 200},
        )
        assert nqt_logs.status_code == 200
        assert len(nqt_logs.json()["items"]) == 9

        # 演示库可继续走待审流程：member 新建草稿并提交 → admin 在待审列表可见 →
        # member 不能审核（403）→ admin 通过 → 待审列表清空
        payload = _read_jsonl(NQT_FILE)[0]
        created = client.post("/api/v1/new-question-types", json=payload, headers=member_headers)
        assert created.status_code == 201, created.text
        extra_id = created.json()["id"]
        assert created.json()["status"] == "draft"
        submitted = client.post(
            f"/api/v1/reviews/new_question_type/{extra_id}/submit", headers=member_headers
        )
        assert submitted.status_code == 200 and submitted.json()["status"] == "pending_review"
        pending_visible = client.get(
            "/api/v1/reviews/pending",
            params={"target_type": "new_question_type", "limit": 200},
        )
        assert pending_visible.status_code == 200
        assert [item["target_id"] for item in pending_visible.json()["items"]] == [extra_id]
        forbidden = client.post(
            f"/api/v1/reviews/new_question_type/{extra_id}/decide",
            json={"decision": "approved"},
            headers=member_headers,
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["error"]["code"] == "FORBIDDEN"
        decided = client.post(
            f"/api/v1/reviews/new_question_type/{extra_id}/decide",
            json={"decision": "approved", "comment": "测试：待审可见与审批"},
            headers=admin_headers,
        )
        assert decided.status_code == 200 and decided.json()["status"] == "approved"
        pending_after = client.get(
            "/api/v1/reviews/pending",
            params={"target_type": "new_question_type", "limit": 200},
        )
        assert pending_after.json()["items"] == []


# ---------------------------------------------------------------------------
# 四、输出目录行为：非 fresh 拒绝覆盖；--fresh 清空重建
# ---------------------------------------------------------------------------


def test_build_demo_db_refuses_existing_dir_and_fresh_rebuilds(tmp_path: Path) -> None:
    out_dir = tmp_path / "demo-data"
    out_dir.mkdir()
    stale = out_dir / "stale.txt"
    stale.write_text("stale", encoding="utf-8")

    refused = build_demo_db(out_dir, fresh=False)
    assert refused["ok"] is False
    assert "--fresh" in str(refused["error"])
    assert not (out_dir / "q1.db").exists()
    assert stale.exists()

    rebuilt = build_demo_db(out_dir, fresh=True)
    assert rebuilt["ok"] is True, rebuilt.get("error")
    assert not stale.exists()
    assert (out_dir / "q1.db").is_file()
    assert rebuilt["counts"]["questions"] == 16

    # 已生成演示库后，非 fresh 不会覆盖（不改变已有内容）
    refused_again = build_demo_db(out_dir, fresh=False)
    assert refused_again["ok"] is False
    assert (out_dir / "q1.db").is_file()
