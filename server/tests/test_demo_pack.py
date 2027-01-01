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
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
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
        assert "自建演示数据，可随仓库公开" in license_note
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
    assert len(result["new_question_type_ids"]) == 3
    assert all(nid.startswith("nqt_") for nid in result["new_question_type_ids"])
    # 构建结束后演示库是干净的单文件（-wal/-shm 残留已清理，可搬运）
    assert not (out_dir / "q1.db-wal").exists()
    assert not (out_dir / "q1.db-shm").exists()
    # 自建示意图资产已落盘（内容寻址）
    asset_files = [path for path in files_dir.rglob("*") if path.is_file()]
    assert len(asset_files) == 1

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
