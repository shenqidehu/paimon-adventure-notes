"""TASK-S3-01-A（s3-content）：待审列表可选标题/摘要字段（``include_meta``）离线测试。

全部数据库文件落在 pytest 的 ``tmp_path``（``s3-content-pending-test.db``）；不读写真实
``server/data/``。造数：直接 SQL 向 sources / knowledge_nodes / questions / question_types /
rubrics 插入自建 pending_review 行（JSON 列写 JSON 文本；内容均为自建测试文本，非真实
教辅/题库）。用户会话用与 ``test_teaching_paths.py`` 同口径的测试 helper（SHA-256 摘要）。

覆盖：
- 向后兼容：默认与 ``include_meta=false`` 响应项仍恰好 5 个字段（无 title/summary 键）、
  外层仍 ``{"items","next_cursor"}``，排序/游标/过滤行为不变；读路由公开（不需要身份）。
- 摘要提取：5 类目标的 title/summary（source/knowledge_node/question/question_type/rubric），
  空白折叠、80/200 字符截断并追加 ``…``、回退顺序（题型卡 stem_structure → question_signals
  → thinking_methods）与 None 情况（空题干、空 description.concept、缺 description 采分点）。
- 分页/过滤：合并分页与单类型过滤在 include_meta=true 下结果与默认一致；非法 cursor/limit/
  include_meta/target_type 仍 422。
- 只读：调用前后五张目标表整行与 audit_logs 计数逐项不变。
- 端到端：新写接口创建 rubric/question_type → member 提交审核 → 待审列表 include_meta=true
  读到标题摘要，默认仍 5 字段；GET 不推进版本。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect
from app.db.transaction import transaction

_DB_FILE = "s3-content-pending-test.db"
_TIMESTAMP = "2026-12-31T00:00:00.000+00:00"
_ADMIN_ID = "usr_s3meta_admin"
_MEMBER_ID = "usr_s3meta_member"

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")

_ITEM_KEYS_DEFAULT: frozenset[str] = frozenset(
    {
        "target_type",
        "target_id",
        "status",
        "version",
        "updated_at",
        "submitted_by",
        "submitted_by_name",
    }
)
_ITEM_KEYS_META: frozenset[str] = _ITEM_KEYS_DEFAULT | {"title", "summary"}

_SRC_1 = "src_s3meta_01"
_KN_1 = "kn_s3meta_01"
_KN_2 = "kn_s3meta_02"
_Q_1 = "q_s3meta_01"
_Q_2 = "q_s3meta_02"
_Q_3 = "q_s3meta_03"
_QT_1 = "qt-s3meta-01"
_QT_2 = "qt-s3meta-02"
_QT_3 = "qt-s3meta-03"
_QT_4 = "qt-s3meta-04"
_RB_1 = "rb-s3meta-01"
_RB_2 = "rb-s3meta-02"
_RB_3 = "rb-s3meta-03"

_Q_LONG_TEXT = "自建题干：\n   " + "甲乙丙丁" * 60
_KN_1_CONCEPT = "  自建概念摘要\n  第二行  "
_QT_1_STRUCTURE = " 自建题型卡题干结构\n说明 "

_META_KEYS: tuple[tuple[str, str], ...] = (
    ("source", _SRC_1),
    ("knowledge_node", _KN_1),
    ("knowledge_node", _KN_2),
    ("question", _Q_1),
    ("question", _Q_2),
    ("question", _Q_3),
    ("question_type", _QT_1),
    ("question_type", _QT_2),
    ("question_type", _QT_3),
    ("question_type", _QT_4),
    ("rubric", _RB_1),
    ("rubric", _RB_2),
    ("rubric", _RB_3),
)


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


def _open_db(db_path: Path) -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用迁移（幂等）。"""
    conn = connect(db_path)
    apply_migrations(conn)
    return conn


def _json_text(value: object) -> str:
    """把 JSON 列的值序列化为文本（中文不转义、拒绝 NaN/Infinity）。"""
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析结果。"""
    assert isinstance(value, str), value
    assert UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _expected_text(text: str, limit: int) -> str | None:
    """按实现口径（折叠空白；超长截到 ``limit-1`` 字符加 ``…``）计算期望摘要文本。"""
    normalized = " ".join(text.split())
    if not normalized:
        return None
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 1].rstrip() + "…"


def _expected_meta() -> dict[tuple[str, str], tuple[str | None, str | None]]:
    """返回 13 条自建待审记录的期望 (title, summary)。"""
    return {
        ("source", _SRC_1): ("自建来源 名称 带空白", "B 级 · textbook"),
        ("knowledge_node", _KN_1): ("自建知识节点 名称", "自建概念摘要 第二行"),
        ("knowledge_node", _KN_2): ("自建无摘要节点", None),
        ("question", _Q_1): (
            _expected_text(_Q_LONG_TEXT, 80),
            _expected_text(_Q_LONG_TEXT, 200),
        ),
        ("question", _Q_2): ("短题干 自建", "短题干 自建"),
        ("question", _Q_3): (None, None),
        ("question_type", _QT_1): ("自建题型卡一", "自建题型卡题干结构 说明"),
        ("question_type", _QT_2): ("自建题型卡二", "自建信号优先"),
        ("question_type", _QT_3): ("自建题型卡三", "公式法 · 图像法"),
        ("question_type", _QT_4): ("自建题型卡四", None),
        ("rubric", _RB_1): (
            "评分细则 · q_s3meta_02",
            "2 个采分点 · 总分 6 · 自建采分点一：写出公式",
        ),
        ("rubric", _RB_2): ("通用评分细则", "1 个采分点 · 总分 5 · 通用评分说明"),
        ("rubric", _RB_3): ("通用评分细则", "1 个采分点 · 总分 2.5"),
    }


def _seed_user(db_path: Path, user_id: str, *, role: str) -> dict[str, str]:
    """直接 SQL 写测试用户与确定性会话，返回 Bearer 请求头（token 仅测试占位）。"""
    token = "test-token-" + user_id
    expires_at = "2099-01-01T00:00:00.000+00:00"
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        with transaction(conn):
            conn.execute(
                "INSERT INTO users (id, username, password_hash, role, display_name, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, user_id, "test-only-password-hash", role, None, _TIMESTAMP, _TIMESTAMP),
            )
            conn.execute(
                "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, "
                "revoked_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (
                    "ses_" + user_id,
                    user_id,
                    hashlib.sha256(token.encode("utf-8")).hexdigest(),
                    expires_at,
                    _TIMESTAMP,
                ),
            )
    finally:
        conn.close()
    return {"Authorization": f"Bearer {token}"}


def _seed_pending(db_path: Path) -> None:
    """向 tmp_path 临时库直接插入 13 条自建 pending_review 行（5 类目标，JSON 列写文本）。"""
    conn = _open_db(db_path)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT INTO sources (id, level, source_type, name, entered_by, status, "
                "usage_scope, created_at, updated_at) "
                "VALUES (?, 'B', 'textbook', ?, ?, 'pending_review', 'local_only', ?, ?)",
                (_SRC_1, "自建来源  名称\n带空白", _MEMBER_ID, _TIMESTAMP, _TIMESTAMP),
            )
            for node_id, name, description in (
                (
                    _KN_1,
                    "自建知识节点  名称",
                    {
                        "concept": _KN_1_CONCEPT,
                        "formula": None,
                        "applicable_conditions": None,
                        "common_mistakes": [],
                        "note": None,
                    },
                ),
                (_KN_2, "自建无摘要节点", {}),
            ):
                conn.execute(
                    "INSERT INTO knowledge_nodes (id, name, subject, stage, node_type, "
                    "description, exam_frequency, difficulty, teaching_path, status, version, "
                    "created_at, updated_at) "
                    "VALUES (?, ?, 'physics', 'senior', 'knowledge_point', ?, 'medium', 2, "
                    "'normal', 'pending_review', 1, ?, ?)",
                    (node_id, name, _json_text(description), _TIMESTAMP, _TIMESTAMP),
                )
            qtype_ai = {
                "generated": False,
                "model": None,
                "prompt_version": None,
                "generated_at": None,
                "validated": None,
                "notes": None,
            }
            for question_id, stem in (
                (
                    _Q_1,
                    {"text": _Q_LONG_TEXT, "latex": [], "figure_refs": []},
                ),
                (_Q_2, {"text": "短题干 自建", "latex": [], "figure_refs": []}),
                (_Q_3, {}),
            ):
                conn.execute(
                    "INSERT INTO questions (id, subject, question_form, stem, options, answer, "
                    "analysis, rubric, question_types, difficulty, sources, ai_info, status, "
                    "content_hash, original_image_refs, version, created_at, updated_at) "
                    "VALUES (?, 'physics', 'solution', ?, '[]', ?, ?, ?, '[]', 'basic', '[]', "
                    "?, 'pending_review', ?, '[]', 1, ?, ?)",
                    (
                        question_id,
                        _json_text(stem),
                        "自建测试答案",
                        _json_text({"steps": [], "note": None}),
                        _json_text({"rubric_id": None, "total_points": None, "scoring_points": []}),
                        _json_text(qtype_ai),
                        hashlib.sha256(question_id.encode("utf-8")).hexdigest(),
                        _TIMESTAMP,
                        _TIMESTAMP,
                    ),
                )
            for qtype_id, name, stem_structure, signals, methods in (
                (_QT_1, "自建题型卡一", _QT_1_STRUCTURE, ["自建信号一"], ["公式法"]),
                (_QT_2, "自建题型卡二", "   ", ["自建信号优先"], ["公式法"]),
                (_QT_3, "自建题型卡三", "", [], ["公式法", "图像法"]),
                (_QT_4, "自建题型卡四", "   ", [], []),
            ):
                conn.execute(
                    "INSERT INTO question_types (id, name, subject, applicable_forms, "
                    "knowledge_points, thinking_methods, question_signals, similarity_points, "
                    "solution_flow, pitfalls_and_norms, difficulty_range, exam_frequency, "
                    "typical_question_ids, status, version, sources, ai_info, created_at, "
                    "updated_at) "
                    "VALUES (?, ?, 'physics', '[]', '[]', ?, ?, ?, '[]', ?, ?, 'medium', '[]', "
                    "'pending_review', 1, '[]', ?, ?, ?)",
                    (
                        qtype_id,
                        name,
                        _json_text(methods),
                        _json_text(signals),
                        _json_text(
                            {
                                "stem_structure": stem_structure,
                                "known_asked": "自建已知所求",
                                "key_conditions": "自建关键条件",
                                "asking_style": "自建设问方式",
                                "common_traps": [],
                            }
                        ),
                        _json_text({"common_mistakes": [], "normative_requirements": []}),
                        _json_text({"min": "basic", "max": "medium"}),
                        _json_text(qtype_ai),
                        _TIMESTAMP,
                        _TIMESTAMP,
                    ),
                )
            for rubric_id, question_id, scoring_points, total_points in (
                (
                    _RB_1,
                    _Q_2,
                    [
                        {
                            "id": "sp-01",
                            "description": "自建采分点一：写出公式",
                            "points": 2.0,
                            "award_conditions": "写出公式",
                            "deduction_conditions": None,
                            "norm_requirements": None,
                        },
                        {
                            "id": "sp-02",
                            "description": "自建采分点二：得出结果",
                            "points": 4.0,
                            "award_conditions": "结果正确",
                            "deduction_conditions": None,
                            "norm_requirements": None,
                        },
                    ],
                    6.0,
                ),
                (
                    _RB_2,
                    None,
                    [
                        {
                            "id": "sp-01",
                            "description": "通用评分说明",
                            "points": 5.0,
                            "award_conditions": "写出说明",
                            "deduction_conditions": None,
                            "norm_requirements": None,
                        }
                    ],
                    5.0,
                ),
                (
                    _RB_3,
                    None,
                    [{"id": "sp-01", "points": 2.5}],
                    2.5,
                ),
            ):
                conn.execute(
                    "INSERT INTO rubrics (id, question_id, scoring_points, total_points, "
                    "basis_sources, status, version, ai_info, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, '[]', 'pending_review', 1, ?, ?, ?)",
                    (
                        rubric_id,
                        question_id,
                        _json_text(scoring_points),
                        total_points,
                        _json_text(qtype_ai),
                        _TIMESTAMP,
                        _TIMESTAMP,
                    ),
                )
    finally:
        conn.close()


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> Iterator[SimpleNamespace]:
    """指向 tmp_path 独立数据库的 TestClient（预置 13 条自建 pending 行与 admin/member）。"""
    from app.main import create_app

    db_path = tmp_path / _DB_FILE
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    _seed_pending(db_path)
    admin_headers = _seed_user(db_path, _ADMIN_ID, role="admin")
    member_headers = _seed_user(db_path, _MEMBER_ID, role="member")
    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client,
            db_path=db_path,
            admin=admin_headers,
            member=member_headers,
        )


def _get_pending(client: TestClient, **params: Any) -> dict[str, Any]:
    """GET /reviews/pending 并断言 200、外层结构，返回 JSON。"""
    response = client.get("/api/v1/reviews/pending", params=params or None)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    return payload


def _key(item: dict[str, Any]) -> tuple[str, str]:
    return (item["target_type"], item["target_id"])


def _collect_pages(
    client: TestClient, *, limit: int, include_meta: bool
) -> tuple[list[dict[str, Any]], int]:
    """沿 next_cursor 翻页收集全部待审项，返回 (items, pages)。"""
    items: list[dict[str, Any]] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": limit}
        if include_meta:
            params["include_meta"] = "true"
        if cursor is not None:
            params["cursor"] = cursor
        payload = _get_pending(client, **params)
        items.extend(payload["items"])
        pages += 1
        cursor = payload["next_cursor"]
        if cursor is None:
            return items, pages
        assert isinstance(cursor, str) and cursor
        assert pages < 30


def _snapshot_db(db_path: Path) -> dict[str, list[dict[str, Any]]]:
    """读取五张目标表整行与 audit_logs 全部行（测试只读断言用）。"""
    conn = _open_db(db_path)
    try:
        snapshot: dict[str, list[dict[str, Any]]] = {}
        for table in (
            "sources",
            "knowledge_nodes",
            "questions",
            "question_types",
            "rubrics",
            "audit_logs",
        ):
            rows = conn.execute(f"SELECT * FROM {table} ORDER BY id ASC").fetchall()
            snapshot[table] = [dict(row) for row in rows]
        return snapshot
    finally:
        conn.close()


def _assert_error(
    response: httpx.Response,
    status_code: int,
    code: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """断言统一错误格式与状态码/错误码，返回 ``error`` 字典。"""
    assert response.status_code == status_code, response.text
    payload = response.json()
    assert set(payload) == {"error"}
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"].isascii()
    if details is not None:
        assert error["details"] == details
    return error


# ---------------------------------------------------------------------------
# A. 向后兼容：默认响应仍是 5 字段
# ---------------------------------------------------------------------------


def test_pending_default_response_is_backward_compatible(env: SimpleNamespace) -> None:
    """默认 / include_meta=false：每项恰好 5 个既有字段，JSON 中无 title/summary 键。"""
    default_response = env.client.get("/api/v1/reviews/pending")
    assert default_response.status_code == 200, default_response.text
    payload = default_response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    assert len(payload["items"]) == len(_META_KEYS)
    assert payload["next_cursor"] is None
    for item in payload["items"]:
        assert set(item) == _ITEM_KEYS_DEFAULT, item
        assert item["status"] == "pending_review"
        assert isinstance(item["version"], int) and item["version"] == 1
        _utc_iso(item["updated_at"])
    assert [(_key(item)) for item in payload["items"]] == sorted(_META_KEYS)
    assert '"title"' not in default_response.text
    assert '"summary"' not in default_response.text

    # 显式 include_meta=false 与不传完全等价
    explicit_false = _get_pending(env.client, include_meta="false")
    assert explicit_false == payload
    assert (
        '"title"'
        not in env.client.get("/api/v1/reviews/pending", params={"include_meta": "false"}).text
    )

    # 分类型查询不传 include_meta 也仍只有 5 字段
    for target_type in ("source", "knowledge_node", "question", "question_type", "rubric"):
        single = _get_pending(env.client, target_type=target_type)
        for item in single["items"]:
            assert set(item) == _ITEM_KEYS_DEFAULT
            assert item["target_type"] == target_type


def test_pending_read_route_stays_public(env: SimpleNamespace) -> None:
    """读路由不要求身份：无 Authorization、伪造 Bearer 均 200（include_meta 同理）。"""
    for headers in (
        None,
        {"Authorization": "Bearer forged-token"},
        {"Authorization": "Basic abc"},
    ):
        response = env.client.get(
            "/api/v1/reviews/pending", params={"include_meta": "true"}, headers=headers
        )
        assert response.status_code == 200, response.text
        assert len(response.json()["items"]) == len(_META_KEYS)


# ---------------------------------------------------------------------------
# B. include_meta=true：5 类目标标题/摘要提取
# ---------------------------------------------------------------------------


def test_pending_include_meta_returns_expected_title_summary(env: SimpleNamespace) -> None:
    """include_meta=true：每项 7 字段；13 条自建 pending 的 title/summary 全部符合预期。"""
    expected = _expected_meta()
    payload = _get_pending(env.client, include_meta="true")
    assert payload["next_cursor"] is None
    items = payload["items"]
    assert [_key(item) for item in items] == sorted(expected)
    for item in items:
        assert set(item) == _ITEM_KEYS_META, item
        assert item["status"] == "pending_review"
        assert item["version"] == 1
        _utc_iso(item["updated_at"])
        title, summary = expected[_key(item)]
        assert item["title"] == title, _key(item)
        assert item["summary"] == summary, _key(item)
        for value in (item["title"], item["summary"]):
            if value is not None:
                assert isinstance(value, str)
                assert "\n" not in value and "\r" not in value and "\t" not in value
                assert value == value.strip()
                assert value  # 空串不返回，统一 None
        if item["title"] is not None:
            assert len(item["title"]) <= 80
        if item["summary"] is not None:
            assert len(item["summary"]) <= 200
        # 摘要字段不夹带实体的原始 JSON / 其他字段
        assert not (set(item) - _ITEM_KEYS_META)
        for raw_field in ("stem", "scoring_points", "description", "content", "name"):
            assert raw_field not in item


def test_pending_meta_long_text_truncation_and_whitespace_collapse(
    env: SimpleNamespace,
) -> None:
    """长题干折叠空白后：title 截到 80 字符、summary 截到 200 字符，均以 ``…`` 结尾。"""
    payload = _get_pending(env.client, target_type="question", include_meta="true")
    items = {item["target_id"]: item for item in payload["items"]}
    long_item = items[_Q_1]
    normalized = " ".join(_Q_LONG_TEXT.split())
    assert len(normalized) == 246
    assert long_item["title"] == normalized[:79] + "…"
    assert long_item["summary"] == normalized[:199] + "…"
    assert len(long_item["title"]) == 80 and long_item["title"].endswith("…")
    assert len(long_item["summary"]) == 200 and long_item["summary"].endswith("…")
    assert "\n" not in long_item["title"] and "  " not in long_item["title"]
    assert "\n" not in long_item["summary"] and "  " not in long_item["summary"]
    # 短题干原样（只折叠空白）且 title/summary 相同
    assert items[_Q_2]["title"] == "短题干 自建"
    assert items[_Q_2]["summary"] == "短题干 自建"
    # 空 stem（合法 JSON 对象但无 text）→ 两字段为 None
    assert items[_Q_3]["title"] is None and items[_Q_3]["summary"] is None


def test_pending_meta_question_type_fallbacks(env: SimpleNamespace) -> None:
    """题型卡摘要依次尝试 stem_structure → question_signals[0] → thinking_methods 拼接 → None。"""
    items = {
        item["target_id"]: item
        for item in _get_pending(env.client, target_type="question_type", include_meta="true")[
            "items"
        ]
    }
    assert set(items) == {_QT_1, _QT_2, _QT_3, _QT_4}
    assert items[_QT_1]["title"] == "自建题型卡一"
    assert items[_QT_1]["summary"] == "自建题型卡题干结构 说明"
    assert items[_QT_2]["summary"] == "自建信号优先"
    assert items[_QT_3]["summary"] == "公式法 · 图像法"
    assert items[_QT_4]["title"] == "自建题型卡四"
    assert items[_QT_4]["summary"] is None
    for item in items.values():
        assert set(item) == _ITEM_KEYS_META


def test_pending_meta_knowledge_node_source_and_rubric(env: SimpleNamespace) -> None:
    """知识节点取 description.concept；来源为等级+类型；评分细则标题/采分点摘要。"""
    nodes = {
        item["target_id"]: item
        for item in _get_pending(env.client, target_type="knowledge_node", include_meta="true")[
            "items"
        ]
    }
    assert nodes[_KN_1]["title"] == "自建知识节点 名称"
    assert nodes[_KN_1]["summary"] == "自建概念摘要 第二行"
    assert nodes[_KN_2]["title"] == "自建无摘要节点"
    assert nodes[_KN_2]["summary"] is None

    sources = _get_pending(env.client, target_type="source", include_meta="true")["items"]
    assert len(sources) == 1
    assert sources[0]["title"] == "自建来源 名称 带空白"
    assert sources[0]["summary"] == "B 级 · textbook"

    rubrics = {
        item["target_id"]: item
        for item in _get_pending(env.client, target_type="rubric", include_meta="true")["items"]
    }
    assert rubrics[_RB_1]["title"] == "评分细则 · q_s3meta_02"
    assert rubrics[_RB_1]["summary"] == "2 个采分点 · 总分 6 · 自建采分点一：写出公式"
    assert rubrics[_RB_2]["title"] == "通用评分细则"
    assert rubrics[_RB_2]["summary"] == "1 个采分点 · 总分 5 · 通用评分说明"
    assert rubrics[_RB_3]["title"] == "通用评分细则"
    assert rubrics[_RB_3]["summary"] == "1 个采分点 · 总分 2.5"


def test_pending_include_meta_accepts_bool_query_variants(env: SimpleNamespace) -> None:
    """include_meta 为布尔查询参数：true/True/1 等开启；非法值 422 VALIDATION_ERROR。"""
    default_items = _get_pending(env.client)["items"]
    for value in ("true", "True", "TRUE", "1", "yes", "on"):
        payload = _get_pending(env.client, include_meta=value)
        assert len(payload["items"]) == len(default_items)
        for item in payload["items"]:
            assert set(item) == _ITEM_KEYS_META, value
    for value in ("notabool", "2", "maybe"):
        response = env.client.get("/api/v1/reviews/pending", params={"include_meta": value})
        _assert_error(response, 422, "VALIDATION_ERROR", details={})


# ---------------------------------------------------------------------------
# C. 分页 / 过滤 / 错误（include_meta=true 下行为与默认一致）
# ---------------------------------------------------------------------------


def test_pending_meta_pagination_matches_default(env: SimpleNamespace) -> None:
    """limit=4 合并翻页：共 13 条/4 页；5 字段与默认一致，摘要与全量 include_meta 一致。"""
    expected = _expected_meta()
    default_items, default_pages = _collect_pages(env.client, limit=4, include_meta=False)
    meta_items, meta_pages = _collect_pages(env.client, limit=4, include_meta=True)
    assert default_pages == 4 and meta_pages == 4
    assert [_key(item) for item in default_items] == sorted(expected)
    assert [_key(item) for item in meta_items] == [_key(item) for item in default_items]
    for default_item, meta_item in zip(default_items, meta_items, strict=True):
        assert set(default_item) == _ITEM_KEYS_DEFAULT
        assert set(meta_item) == _ITEM_KEYS_META
        for field in _ITEM_KEYS_DEFAULT:
            assert meta_item[field] == default_item[field], field
        assert (meta_item["title"], meta_item["summary"]) == expected[_key(meta_item)]

    # 无 include_meta 时每页外层仍是 {"items","next_cursor"}，末页 next_cursor=None
    pages: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": 5}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _get_pending(env.client, **params)
        pages.append(payload)
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert [len(page["items"]) for page in pages] == [5, 5, 3]
    assert pages[-1]["next_cursor"] is None
    for page in pages:
        for item in page["items"]:
            assert set(item) == _ITEM_KEYS_DEFAULT


def test_pending_meta_single_target_pagination(env: SimpleNamespace) -> None:
    """单类型分页（target_type=question&limit=1&include_meta=true）：cursor 为上一项 target_id。"""
    collected: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: list[str] = []
    while True:
        params: dict[str, Any] = {
            "target_type": "question",
            "limit": 1,
            "include_meta": "true",
        }
        if cursor is not None:
            params["cursor"] = cursor
        payload = _get_pending(env.client, **params)
        assert len(payload["items"]) <= 1
        collected.extend(payload["items"])
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        seen_cursors.append(cursor)
        assert cursor == collected[-1]["target_id"]
    assert [item["target_id"] for item in collected] == sorted([_Q_1, _Q_2, _Q_3])
    assert seen_cursors == [item["target_id"] for item in collected[:-1]]
    assert seen_cursors == sorted([_Q_1, _Q_2])
    for item in collected:
        assert set(item) == _ITEM_KEYS_META


def test_pending_meta_filters_and_errors_unchanged(env: SimpleNamespace) -> None:
    """非法 target_type/cursor/limit 在 include_meta=true 下仍返回同一 422 错误。"""
    response = env.client.get(
        "/api/v1/reviews/pending", params={"include_meta": "true", "target_type": "bogus"}
    )
    _assert_error(response, 422, "INVALID_REVIEW_TARGET_TYPE", details={"field": "target_type"})
    for limit in (0, 201, -1):
        response = env.client.get(
            "/api/v1/reviews/pending", params={"include_meta": "true", "limit": limit}
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})
    for cursor in ("not-a-valid-cursor", "e30", "!!!", "eyJ0YXJnZXRfdHlwZSI6ImJvZ3VzIn0"):
        response = env.client.get(
            "/api/v1/reviews/pending", params={"include_meta": "true", "cursor": cursor}
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    # 合法游标 + include_meta=true 正常翻页（合并游标由上一页给出）
    first = _get_pending(env.client, limit=3, include_meta="true")
    assert first["next_cursor"] is not None
    second = _get_pending(env.client, limit=3, include_meta="true", cursor=first["next_cursor"])
    assert len(second["items"]) == 3
    assert [_key(item) for item in first["items"] + second["items"]] == sorted(_META_KEYS)[:6]
    for item in first["items"] + second["items"]:
        assert set(item) == _ITEM_KEYS_META


# ---------------------------------------------------------------------------
# D. 只读：不写库、不改版本、不写审计
# ---------------------------------------------------------------------------


def test_pending_meta_is_read_only(env: SimpleNamespace) -> None:
    """默认/include_meta/分页/单类型查询前后：五张目标表整行与 audit_logs 完全一致。"""
    before = _snapshot_db(env.db_path)
    default_payload = _get_pending(env.client)
    meta_payload = _get_pending(env.client, include_meta="true")
    _get_pending(env.client, include_meta="true", limit=2)
    _get_pending(env.client, include_meta="true", target_type="rubric", limit=1)
    _get_pending(env.client, target_type="rubric")
    _collect_pages(env.client, limit=3, include_meta=True)
    after = _snapshot_db(env.db_path)
    assert after == before

    # 返回的 5 个既有字段（含 version/updated_at）与默认模式完全一致
    default_by_key = {_key(item): item for item in default_payload["items"]}
    meta_by_key = {_key(item): item for item in meta_payload["items"]}
    assert set(default_by_key) == set(meta_by_key)
    for key, default_item in default_by_key.items():
        meta_item = meta_by_key[key]
        assert {field: meta_item[field] for field in _ITEM_KEYS_DEFAULT} == default_item
    assert before["audit_logs"] == after["audit_logs"]


# ---------------------------------------------------------------------------
# E. 端到端：新写接口创建 → member 提交审核 → 待审列表带摘要
# ---------------------------------------------------------------------------


def _rubric_payload_for_submit() -> dict[str, Any]:
    """自建最小 rubric 创建请求体（2 个采分点，总分 6）。"""
    return {
        "scoring_points": [
            {
                "id": "sp-01",
                "description": "端到端采分点一：列出已知量",
                "points": 2.0,
                "award_conditions": "列出已知量",
                "deduction_conditions": None,
                "norm_requirements": None,
            },
            {
                "id": "sp-02",
                "description": "端到端采分点二：写出结果",
                "points": 4.0,
                "award_conditions": "结果正确",
                "deduction_conditions": None,
                "norm_requirements": None,
            },
        ],
        "total_points": 6.0,
    }


def _qtype_payload_for_submit() -> dict[str, Any]:
    """自建最小题型卡创建请求体（必填 6 项）。"""
    return {
        "name": "端到端自建题型卡",
        "subject": "physics",
        "similarity_points": {
            "stem_structure": "端到端题干结构（自建）",
            "known_asked": "已知自建条件",
            "key_conditions": "自建关键条件",
            "asking_style": "自建设问",
            "common_traps": [],
        },
        "pitfalls_and_norms": {"common_mistakes": [], "normative_requirements": []},
        "difficulty_range": {"min": "basic", "max": "medium"},
        "exam_frequency": "medium",
    }


def test_pending_meta_end_to_end_with_draft_submit(env: SimpleNamespace) -> None:
    """member 新建 rubric/question_type 草稿 → 不在待审 → 提交审核 → 待审列表（含摘要）。"""
    created_rubric_response = env.client.post(
        "/api/v1/rubrics", json=_rubric_payload_for_submit(), headers=env.member
    )
    assert created_rubric_response.status_code == 201, created_rubric_response.text
    created_rubric = created_rubric_response.json()
    created_qtype_response = env.client.post(
        "/api/v1/question-types", json=_qtype_payload_for_submit(), headers=env.member
    )
    assert created_qtype_response.status_code == 201, created_qtype_response.text
    created_qtype = created_qtype_response.json()

    # 草稿不在待审列表（默认与 include_meta 都看不到）
    pending_ids = {
        (item["target_type"], item["target_id"])
        for item in _get_pending(env.client, include_meta="true")["items"]
    }
    assert ("rubric", created_rubric["id"]) not in pending_ids
    assert ("question_type", created_qtype["id"]) not in pending_ids

    # member 提交审核（既有把关台）：draft → pending_review，version 2
    for target_type, target_id in (
        ("rubric", created_rubric["id"]),
        ("question_type", created_qtype["id"]),
    ):
        response = env.client.post(
            f"/api/v1/reviews/{target_type}/{target_id}/submit", headers=env.member
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "pending_review"
        assert response.json()["version"] == 2

    # include_meta=true：读出新提交的 rubric 与 question_type 摘要
    rubric_items = {
        item["target_id"]: item
        for item in _get_pending(env.client, target_type="rubric", include_meta="true", limit=200)[
            "items"
        ]
    }
    rubric_item = rubric_items[created_rubric["id"]]
    assert set(rubric_item) == _ITEM_KEYS_META
    assert rubric_item["target_type"] == "rubric"
    assert rubric_item["status"] == "pending_review" and rubric_item["version"] == 2
    _utc_iso(rubric_item["updated_at"])
    assert rubric_item["title"] == "通用评分细则"
    assert rubric_item["summary"] == ("2 个采分点 · 总分 6 · 端到端采分点一：列出已知量")

    qtype_items = {
        item["target_id"]: item
        for item in _get_pending(
            env.client, target_type="question_type", include_meta="true", limit=200
        )["items"]
    }
    qtype_item = qtype_items[created_qtype["id"]]
    assert set(qtype_item) == _ITEM_KEYS_META
    assert qtype_item["status"] == "pending_review" and qtype_item["version"] == 2
    assert qtype_item["title"] == "端到端自建题型卡"
    assert qtype_item["summary"] == "端到端题干结构（自建）"

    # 默认模式（不传 include_meta）下新提交项仍只有 5 个既有字段
    default_rubric_items = {
        item["target_id"]: item
        for item in _get_pending(env.client, target_type="rubric", limit=200)["items"]
    }
    assert set(default_rubric_items[created_rubric["id"]]) == _ITEM_KEYS_DEFAULT
    default_qtype_items = {
        item["target_id"]: item
        for item in _get_pending(env.client, target_type="question_type", limit=200)["items"]
    }
    assert set(default_qtype_items[created_qtype["id"]]) == _ITEM_KEYS_DEFAULT

    # 多次 GET 不推进版本、不追加审计
    conn = _open_db(env.db_path)
    try:
        audit_count_before = int(conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0])
        rubric_version_before = int(
            conn.execute(
                "SELECT version FROM rubrics WHERE id = ?", (created_rubric["id"],)
            ).fetchone()[0]
        )
    finally:
        conn.close()
    _get_pending(env.client, include_meta="true", target_type="rubric")
    _get_pending(env.client, include_meta="true", target_type="question_type")
    conn = _open_db(env.db_path)
    try:
        audit_count_after = int(conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0])
        rubric_version_after = int(
            conn.execute(
                "SELECT version FROM rubrics WHERE id = ?", (created_rubric["id"],)
            ).fetchone()[0]
        )
    finally:
        conn.close()
    assert audit_count_after == audit_count_before
    assert rubric_version_after == rubric_version_before == 2

    # 既有读接口仍读到同一版本（写接口/审核/待审摘要未破坏 S2 读）
    read = env.client.get(f"/api/v1/rubrics/{created_rubric['id']}")
    assert read.status_code == 200 and read.json()["version"] == 2
    assert read.json()["status"] == "pending_review"
