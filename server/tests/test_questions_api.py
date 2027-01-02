"""TASK-S1-D5-01：题库题目数据层、校验与 API 的离线测试。

全部数据库文件都落在 pytest 的 ``tmp_path``；不使用 conftest 的默认 ``client`` 夹具写库，
避免在仓库内生成 ``server/data/q1.db``。覆盖：仓储层纯函数/事务/回滚/约束兜底、最小与
全字段创建、创建校验 422、内容哈希口径与去重（含 PATCH 重算与冲突回滚）、并发相同内容
创建、变式关系（父题/自引用/多级环/清除/删除保护）、PATCH 逐字段/显式 null/版本自增、
列表过滤与游标分页、与 sources/knowledge/health/capabilities 共存回归、SQL 注入/特殊与
超长 ID/错误格式/跨 TestClient 重启持久化。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app import __version__
from app.api.questions import VARIATION_CHAIN_MAX_DEPTH as API_VARIATION_CHAIN_MAX_DEPTH
from app.config import REPO_ROOT
from app.db import apply_migrations, connect
from app.errors import AppError, ConflictError, UnprocessableError
from app.repositories import questions as questions_repo
from app.repositories.questions import (
    QUESTION_COLUMNS,
    QUESTION_HASH_FIELDS,
    QUESTION_UPDATABLE_COLUMNS,
    VARIATION_CHAIN_MAX_DEPTH,
    compute_content_hash,
    count_variants,
    create_question_checked,
    delete_question_checked,
    find_duplicate_question_id,
    get_question,
    list_questions,
    new_question_id,
    question_exists,
    update_question_checked,
    variation_parent_chain_contains,
)
from app.schemas.questions import (
    Analysis,
    AnalysisStep,
    InlineRubric,
    QuestionAiInfo,
    QuestionCreate,
    QuestionUpdate,
    ScoringPoint,
    Stem,
    Variation,
    default_analysis,
    default_inline_rubric,
    default_question_ai_info,
)

QUESTION_SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "question.schema.json"
QUESTION_SCHEMA: dict[str, Any] = json.loads(QUESTION_SCHEMA_PATH.read_text(encoding="utf-8"))
QUESTION_VALIDATOR = Draft202012Validator(QUESTION_SCHEMA)
QUESTION_FIELDS: tuple[str, ...] = tuple(QUESTION_SCHEMA["required"])
STEM_FIELDS: tuple[str, ...] = tuple(QUESTION_SCHEMA["properties"]["stem"]["required"])
OPTION_FIELDS: tuple[str, ...] = tuple(
    QUESTION_SCHEMA["properties"]["options"]["items"]["required"]
)
ANALYSIS_FIELDS: tuple[str, ...] = tuple(QUESTION_SCHEMA["properties"]["analysis"]["required"])
STEP_FIELDS: tuple[str, ...] = tuple(
    QUESTION_SCHEMA["properties"]["analysis"]["properties"]["steps"]["items"]["required"]
)
RUBRIC_FIELDS: tuple[str, ...] = tuple(QUESTION_SCHEMA["properties"]["rubric"]["required"])
SCORING_FIELDS: tuple[str, ...] = tuple(
    QUESTION_SCHEMA["properties"]["rubric"]["properties"]["scoring_points"]["items"]["required"]
)
VARIATION_FIELDS: tuple[str, ...] = tuple(QUESTION_SCHEMA["properties"]["variation"]["required"])
AI_INFO_FIELDS: tuple[str, ...] = tuple(QUESTION_SCHEMA["properties"]["ai_info"]["required"])

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
QUESTION_ID_RE = re.compile(r"^q_[0-9a-f]{32}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")

Q1_ENV_VARS: tuple[str, ...] = ("Q1_INSTANCE_ROLE", "Q1_UPSTREAM_PUBLISH", "Q1_DB_PATH")

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    "questions-test.db",
    "persist-questions-test.db",
    "meta-only-questions.db",
    "concurrent-two.db",
    "concurrent-four.db",
    "concurrent-distinct.db",
    "SELECT ",
    "INSERT ",
    "UPDATE ",
    "DELETE FROM",
    "DROP TABLE",
    'File "',
    "sqlite_master",
    "PRAGMA",
    "UNIQUE constraint",
    "CHECK constraint",
    "NOT NULL constraint",
)

#: 用于独立验证哈希口径的已知向量（纯 ASCII）：canonical JSON 与 SHA-256 均手写固定。
_ASCII_VECTOR_CANONICAL = (
    '{"answer":"x=1","options":[],"question_form":"solution",'
    '"stem":{"figure_refs":[],"latex":[],"text":"Solve x+1=2."},"subject":"math"}'
)
_ASCII_VECTOR_HASH = "0f46b8c7da2ea83f6b74a9983ef249c2f23f83469bea1ad5a16bc8775bd471f5"
#: 中文向量（验证 ensure_ascii=False：中文以 UTF-8 原文参与哈希，不转成 \uXXXX）。
_UNICODE_VECTOR_CANONICAL = (
    '{"answer":"1","options":[],"question_form":"solution",'
    '"stem":{"figure_refs":[],"latex":[],"text":"已知 a+b=1，求 a-b。"},"subject":"math"}'
)
_UNICODE_VECTOR_HASH = "76b68141952a5bed9428735fe829bacce0cae0e93c541dc99936b5fdeb617583"
_BASE_STEM_TEXT = "已知 a+b=1，求 a-b。"

#: 合法但字段全填的 AI 信息（generated_at 带 +08:00 偏移，存储后应转成 UTC 毫秒串）。
_AI_INFO: dict[str, Any] = {
    "generated": True,
    "model": "REPLACE_ME",
    "prompt_version": "v1",
    "generated_at": "2026-12-29T08:00:00+08:00",
    "validated": True,
    "notes": "测试备注（AI 信息占位）",
}

#: 用于测试路径参数鲁棒性的畸形/恶意题目 ID（不含 ``/``，避免改变路径段数）。
SPECIAL_QUESTION_IDS: tuple[str, ...] = (
    "q_missing",
    "not-a-question-id",
    "q_中文标识",
    "q_' OR '1'='1",
    'q_"; DROP TABLE questions; --',
    "q_%27%20OR%201=1--",
    "q_()*!~<script>alert(1)",
    "q_emoji_😀",
    "q_" + "a" * 4096,
)

_INJECTION_STRINGS: tuple[str, ...] = (
    "' OR '1'='1",
    "'; DROP TABLE questions; --",
    '" OR 1=1 --',
    "1; DELETE FROM questions",
    "x' UNION SELECT id, answer FROM questions --",
)


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


def _use_temp_db(monkeypatch: pytest.MonkeyPatch, db_path: Path) -> None:
    """清空 Q1_* 环境变量后把 ``Q1_DB_PATH`` 指向临时目录中的数据库。"""
    for name in Q1_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))


@pytest.fixture()
def api_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[TestClient]:
    """指向 tmp_path 独立数据库的 TestClient（每条用例独立 DB，不碰仓库 server/data）。"""
    from app.main import create_app

    _use_temp_db(monkeypatch, tmp_path / "questions-test.db")
    with TestClient(create_app()) as test_client:
        yield test_client


def _open_repo_db(tmp_path: Path, name: str = "repo-questions.db") -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用全部迁移（供仓储层直测）。"""
    conn = connect(tmp_path / name)
    applied = apply_migrations(conn)
    assert {1, 2, 3} <= set(applied)
    return conn


def _parse_utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析后的时间。"""
    assert isinstance(value, str), value
    assert UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _assert_question_schema(payload: dict[str, Any]) -> None:
    """用 ``question.schema.json`` 校验响应 JSON，并核对 24 个字段与全部子结构齐全。"""
    errors = sorted(QUESTION_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    assert not errors, errors
    assert set(payload) == set(QUESTION_FIELDS)
    assert len(QUESTION_FIELDS) == 24
    assert set(payload) == set(QUESTION_COLUMNS)
    assert set(payload["stem"]) == set(STEM_FIELDS)
    for option in payload["options"]:
        assert set(option) == set(OPTION_FIELDS)
    assert set(payload["analysis"]) == set(ANALYSIS_FIELDS)
    for step in payload["analysis"]["steps"]:
        assert set(step) == set(STEP_FIELDS)
    assert set(payload["rubric"]) == set(RUBRIC_FIELDS)
    for point in payload["rubric"]["scoring_points"]:
        assert set(point) == set(SCORING_FIELDS)
    if payload["variation"] is not None:
        assert set(payload["variation"]) == set(VARIATION_FIELDS)
    assert set(payload["ai_info"]) == set(AI_INFO_FIELDS)
    assert QUESTION_ID_RE.match(payload["id"]), payload["id"]
    assert len(payload["id"]) == 34
    assert HASH_RE.match(payload["content_hash"]), payload["content_hash"]
    assert isinstance(payload["version"], int) and payload["version"] >= 1
    _parse_utc_iso(payload["created_at"])
    _parse_utc_iso(payload["updated_at"])
    generated_at = payload["ai_info"]["generated_at"]
    if generated_at is not None:
        _parse_utc_iso(generated_at)


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径、表名或框架内部路径。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error_body(payload: dict[str, Any], code: str) -> dict[str, Any]:
    """对已解析的错误 JSON 断言统一格式（``{"error": {code, message, details}}``）。"""
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert error["message"].isascii()
    assert isinstance(error["details"], dict)
    return error


def _assert_error(response: httpx.Response, status_code: int, code: str) -> dict[str, Any]:
    """断言统一错误格式、状态码、错误码、英文短句与无内部信息泄露，返回 ``error`` 字典。"""
    assert response.status_code == status_code, response.text
    assert response.headers["content-type"].startswith("application/json")
    error = _assert_error_body(response.json(), code)
    _assert_no_internal_leak(response)
    return error


def _encoded_question_path(question_id: str) -> str:
    """把任意 ID 编码为 ``/api/v1/questions/{id}`` 路径（保留为单个路径段）。"""
    return "/api/v1/questions/" + quote(question_id, safe="")


def _payload(index: int = 0, **changes: Any) -> dict[str, Any]:
    """返回第 ``index`` 套最小合法创建请求体（各套内容不同，避免内容哈希重复）。"""
    payload: dict[str, Any] = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": f"测试题干 {index}", "latex": [], "figure_refs": []},
        "answer": f"测试答案 {index}",
    }
    payload.update(changes)
    return payload


def make_question(client: TestClient, index: int = 0, **overrides: Any) -> dict[str, Any]:
    """用最小合法请求创建题目（overrides 覆盖或补充字段），断言 201 并返回 JSON。"""
    payload = _payload(index)
    payload.update(overrides)
    response = client.post("/api/v1/questions", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_question_schema(data)
    return data


def _patch_question(client: TestClient, question_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    """PATCH 题目并断言 200、符合 question 契约，返回响应 JSON。"""
    response = client.patch(f"/api/v1/questions/{question_id}", json=patch)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    _assert_question_schema(data)
    return data


def _set_question_status(client: TestClient, question_id: str, status: str) -> None:
    """测试夹具：直接 SQL 把题目的审核状态置为 ``status``（仅用于准备/验证数据）。

    ``status`` 已从 PATCH 请求模型移除，只能经把关台流转改变；本函数绕开 HTTP 只为在
    实体测试里快速造出非 ``draft`` 行（如列表过滤所需的 approved/archived 行），
    不改 ``version``/``content_hash``/``updated_at`` 等其它列。
    """
    conn = connect(client.app.state.settings.db_path)  # type: ignore[attr-defined]
    try:
        cursor = conn.execute("UPDATE questions SET status = ? WHERE id = ?", (status, question_id))
        assert cursor.rowcount == 1
    finally:
        conn.close()


def _list_questions(client: TestClient, **params: Any) -> dict[str, Any]:
    """请求题目列表并断言 200、结构、id 升序与每个条目符合 question 契约。"""
    response = client.get("/api/v1/questions", params=params)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted(ids)
    for item in payload["items"]:
        _assert_question_schema(item)
    if payload["next_cursor"] is not None:
        assert payload["items"] and payload["next_cursor"] == ids[-1]
    return payload


def _ids(payload: dict[str, Any]) -> list[str]:
    """取列表响应中各项的 id。"""
    return [item["id"] for item in payload["items"]]


def _independent_hash(
    subject: str,
    question_form: str,
    stem: dict[str, Any],
    options: list[dict[str, Any]],
    answer: str,
) -> str:
    """测试侧独立按规格重算内容哈希（不调用被测的 compute_content_hash）。"""
    payload = {
        "subject": subject,
        "question_form": question_form,
        "stem": stem,
        "options": options,
        "answer": answer,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_from_response(item: dict[str, Any]) -> str:
    """按响应中的五项哈希输入字段独立重算哈希。"""
    return _independent_hash(
        item["subject"], item["question_form"], item["stem"], item["options"], item["answer"]
    )


def _without(payload: dict[str, Any], *keys: str) -> dict[str, Any]:
    """返回去掉指定键的浅拷贝（用于构造缺字段的非法请求体）。"""
    copied: dict[str, Any] = dict(payload)
    for key in keys:
        copied.pop(key, None)
    return copied


def _step(**changes: Any) -> dict[str, Any]:
    """返回一条合法的解析步骤（可覆盖字段以构造非法用例）。"""
    step: dict[str, Any] = {"index": 1, "content": "解析步骤（测试数据）", "basis": None}
    step.update(changes)
    return step


def _scoring_point(**changes: Any) -> dict[str, Any]:
    """返回一个合法的采分点（六个子字段齐全；可覆盖字段以构造非法用例）。"""
    point: dict[str, Any] = {
        "id": "sp_1",
        "description": "采分点描述（测试数据）",
        "points": 2.0,
        "award_conditions": "给分条件（测试数据）",
        "deduction_conditions": None,
        "norm_requirements": None,
    }
    point.update(changes)
    return point


def _rubric_with(*points: dict[str, Any]) -> dict[str, Any]:
    """返回包含给定采分点的内联评分细则。"""
    return {"rubric_id": "rub_1", "total_points": 10.0, "scoring_points": list(points)}


def _rich_question_payload(**changes: Any) -> dict[str, Any]:
    """返回字段尽量填满的合法创建请求体（每个嵌套对象都是新实例）。"""
    payload: dict[str, Any] = {
        "subject": "physics",
        "question_form": "solution",
        "stem": {
            "text": "质量为 m 的滑块从斜面顶端滑下，求滑到斜面底端时的速度大小。",
            "latex": [r"v = \sqrt{2gh}", r"E_k = \frac{1}{2}mv^2"],
            "figure_refs": ["img_sha256_placeholder_001"],
        },
        "options": [
            {"key": "A", "content": "选项一（测试数据）"},
            {"key": "B", "content": "选项二（测试数据）"},
            {"key": "C", "content": "选项三（测试数据）"},
            {"key": "D", "content": "选项四（测试数据）"},
        ],
        "answer": r"v = \sqrt{2gh}",
        "analysis": {
            "steps": [
                {"index": 1, "content": "由机械能守恒列式。", "basis": "机械能守恒定律"},
                {"index": 2, "content": "代入数据求速度。", "basis": None},
            ],
            "note": "本题默认斜面光滑（测试数据）。",
        },
        "rubric": {
            "rubric_id": "rub_placeholder_001",
            "total_points": 12.0,
            "scoring_points": [
                {
                    "id": "sp_1",
                    "description": "正确列出机械能守恒方程",
                    "points": 4.0,
                    "award_conditions": "写出 mgh = 1/2 m v^2",
                    "deduction_conditions": "符号错误扣 1 分",
                    "norm_requirements": "公式规范、单位统一",
                },
                {
                    "id": "sp_2",
                    "description": "正确求出速度",
                    "points": 8.0,
                    "award_conditions": "结果 v = sqrt(2gh)",
                    "deduction_conditions": None,
                    "norm_requirements": None,
                },
            ],
        },
        "knowledge_points": ["kn_placeholder_001", "kn_placeholder_002"],
        "question_types": ["qt_placeholder_001"],
        "thinking_methods": ["model_construction", "energy_conservation"],
        "literacies": ["物理观念", "科学思维"],
        "difficulty": "medium",
        "sources": ["src_placeholder_001"],
        "variation": {
            "parent_id": None,
            "variation_type": "original",
            "change_note": "原题（测试数据）",
        },
        "ai_info": dict(_AI_INFO),
        "ownership": "personal",
        "owner_account_id": "acc_placeholder_001",
        "original_image_refs": ["img_sha256_placeholder_001"],
    }
    payload.update(changes)
    return payload


def _patch_base_payload() -> dict[str, Any]:
    """返回带全字段的 PATCH 基础题请求体（每个字段都有非默认旧值，便于逐字段验证）。"""
    return _payload(
        0,
        stem={"text": "PATCH 基础题干", "latex": ["a+b"], "figure_refs": ["fig_0"]},
        options=[{"key": "A", "content": "旧选项 A"}, {"key": "B", "content": "旧选项 B"}],
        analysis={"steps": [_step(content="旧步骤", basis="旧依据")], "note": "旧备注"},
        rubric={
            "rubric_id": "rub_old",
            "total_points": 10.0,
            "scoring_points": [_scoring_point(id="sp_old")],
        },
        knowledge_points=["kn_old"],
        question_types=["qt_old"],
        thinking_methods=["tm_old"],
        literacies=["旧素养"],
        difficulty="medium",
        sources=["src_old"],
        variation={
            "parent_id": None,
            "variation_type": "original",
            "change_note": "旧原题",
        },
        ai_info={
            "generated": True,
            "model": "REPLACE_ME",
            "prompt_version": "v1",
            "generated_at": "2026-12-29T08:00:00+08:00",
            "validated": True,
            "notes": "旧 AI 备注",
        },
        ownership="local",
        owner_account_id="acc_old",
        original_image_refs=["img_old"],
    )


def _repo_question_data(index: int = 0, **changes: Any) -> dict[str, Any]:
    """构造与 API 落库数据同形的完整创建字典（经 QuestionCreate 补全默认子字段）。"""
    payload = _payload(index)
    payload.update(changes)
    return QuestionCreate.model_validate(payload).model_dump(mode="json")


def _repo_noop_check(conn: sqlite3.Connection, data: dict[str, object]) -> None:
    """仓储层测试用的空创建校验回调。"""


def _repo_noop_update_check(
    conn: sqlite3.Connection, question_id: str, merged: dict[str, object]
) -> None:
    """仓储层测试用的空更新校验回调。"""


#: 创建校验 422 用例：``(用例名, 请求体)``；每条用例独立 DB 并断言未落库。
_INVALID_CREATE_CASES: list[tuple[str, dict[str, Any]]] = [
    ("missing_subject", _without(_payload(0), "subject")),
    ("missing_question_form", _without(_payload(0), "question_form")),
    ("missing_stem", _without(_payload(0), "stem")),
    ("missing_answer", _without(_payload(0), "answer")),
    ("null_subject", _payload(0, subject=None)),
    ("empty_answer", _payload(0, answer="")),
    ("null_stem", _payload(0, stem=None)),
    ("stem_not_object", _payload(0, stem="题干")),
    ("stem_missing_text", _payload(0, stem={"latex": [], "figure_refs": []})),
    ("stem_only_text", _payload(0, stem={"text": "题干"})),
    ("stem_missing_latex", _payload(0, stem={"text": "题干", "figure_refs": []})),
    ("stem_missing_figure_refs", _payload(0, stem={"text": "题干", "latex": []})),
    ("stem_empty_text", _payload(0, stem={"text": "", "latex": [], "figure_refs": []})),
    (
        "stem_extra_field",
        _payload(0, stem={"text": "题干", "latex": [], "figure_refs": [], "extra": "x"}),
    ),
    (
        "stem_latex_not_list",
        _payload(0, stem={"text": "题干", "latex": "x^2", "figure_refs": []}),
    ),
    (
        "stem_latex_item_not_str",
        _payload(0, stem={"text": "题干", "latex": [1], "figure_refs": []}),
    ),
    (
        "stem_figure_refs_not_list",
        _payload(0, stem={"text": "题干", "latex": [], "figure_refs": "fig_1"}),
    ),
    (
        "stem_figure_refs_empty_item",
        _payload(0, stem={"text": "题干", "latex": [], "figure_refs": [""]}),
    ),
    (
        "stem_figure_refs_item_not_str",
        _payload(0, stem={"text": "题干", "latex": [], "figure_refs": [1]}),
    ),
    ("options_not_list", _payload(0, options={"key": "A", "content": "1"})),
    ("option_missing_key", _payload(0, options=[{"content": "1"}])),
    ("option_missing_content", _payload(0, options=[{"key": "A"}])),
    ("option_empty_key", _payload(0, options=[{"key": "", "content": "1"}])),
    ("option_empty_content", _payload(0, options=[{"key": "A", "content": ""}])),
    ("option_extra_field", _payload(0, options=[{"key": "A", "content": "1", "extra": "x"}])),
    ("option_not_object", _payload(0, options=["A. 1"])),
    ("analysis_not_object", _payload(0, analysis="steps")),
    ("analysis_steps_not_list", _payload(0, analysis={"steps": _step(), "note": None})),
    ("analysis_step_not_object", _payload(0, analysis={"steps": ["第一步"], "note": None})),
    (
        "analysis_step_missing_index",
        _payload(0, analysis={"steps": [_without(_step(), "index")], "note": None}),
    ),
    (
        "analysis_step_missing_content",
        _payload(0, analysis={"steps": [_without(_step(), "content")], "note": None}),
    ),
    (
        "analysis_step_index_zero",
        _payload(0, analysis={"steps": [_step(index=0)], "note": None}),
    ),
    (
        "analysis_step_index_negative",
        _payload(0, analysis={"steps": [_step(index=-1)], "note": None}),
    ),
    (
        "analysis_step_index_not_integer",
        _payload(0, analysis={"steps": [_step(index="一")], "note": None}),
    ),
    (
        "analysis_step_content_empty",
        _payload(0, analysis={"steps": [_step(content="")], "note": None}),
    ),
    (
        "analysis_step_extra_field",
        _payload(0, analysis={"steps": [_step(extra="x")], "note": None}),
    ),
    (
        "analysis_step_basis_not_str",
        _payload(0, analysis={"steps": [_step(basis=1)], "note": None}),
    ),
    (
        "analysis_step_missing_basis",
        _payload(0, analysis={"steps": [_without(_step(), "basis")], "note": None}),
    ),
    ("analysis_missing_steps", _payload(0, analysis={"note": None})),
    ("analysis_missing_note", _payload(0, analysis={"steps": []})),
    ("analysis_note_not_str", _payload(0, analysis={"steps": [], "note": ["x"]})),
    ("analysis_extra_field", _payload(0, analysis={"steps": [], "note": None, "extra": "x"})),
    ("rubric_not_object", _payload(0, rubric="invalid")),
    (
        "rubric_scoring_points_not_list",
        _payload(0, rubric={"rubric_id": None, "total_points": None, "scoring_points": {}}),
    ),
    (
        "rubric_total_points_negative",
        _payload(0, rubric={"rubric_id": None, "total_points": -0.5, "scoring_points": []}),
    ),
    (
        "rubric_total_points_not_number",
        _payload(0, rubric={"rubric_id": None, "total_points": "abc", "scoring_points": []}),
    ),
    (
        "rubric_rubric_id_not_str",
        _payload(0, rubric={"rubric_id": 1, "total_points": None, "scoring_points": []}),
    ),
    (
        "rubric_extra_field",
        _payload(
            0,
            rubric={"rubric_id": None, "total_points": None, "scoring_points": [], "extra": "x"},
        ),
    ),
    (
        "rubric_missing_rubric_id",
        _payload(0, rubric={"total_points": None, "scoring_points": []}),
    ),
    (
        "rubric_missing_total_points",
        _payload(0, rubric={"rubric_id": None, "scoring_points": []}),
    ),
    (
        "rubric_missing_scoring_points",
        _payload(0, rubric={"rubric_id": None, "total_points": None}),
    ),
    (
        "scoring_point_not_object",
        _payload(0, rubric=_rubric_with("sp_1")),
    ),
    (
        "scoring_point_missing_id",
        _payload(0, rubric=_rubric_with(_without(_scoring_point(), "id"))),
    ),
    (
        "scoring_point_missing_description",
        _payload(0, rubric=_rubric_with(_without(_scoring_point(), "description"))),
    ),
    (
        "scoring_point_missing_points",
        _payload(0, rubric=_rubric_with(_without(_scoring_point(), "points"))),
    ),
    (
        "scoring_point_missing_award_conditions",
        _payload(0, rubric=_rubric_with(_without(_scoring_point(), "award_conditions"))),
    ),
    (
        "scoring_point_missing_deduction_conditions",
        _payload(0, rubric=_rubric_with(_without(_scoring_point(), "deduction_conditions"))),
    ),
    (
        "scoring_point_missing_norm_requirements",
        _payload(0, rubric=_rubric_with(_without(_scoring_point(), "norm_requirements"))),
    ),
    (
        "scoring_point_points_negative",
        _payload(0, rubric=_rubric_with(_scoring_point(points=-1))),
    ),
    (
        "scoring_point_points_not_number",
        _payload(0, rubric=_rubric_with(_scoring_point(points="abc"))),
    ),
    (
        "scoring_point_id_empty",
        _payload(0, rubric=_rubric_with(_scoring_point(id=""))),
    ),
    (
        "scoring_point_description_empty",
        _payload(0, rubric=_rubric_with(_scoring_point(description=""))),
    ),
    (
        "scoring_point_award_conditions_empty",
        _payload(0, rubric=_rubric_with(_scoring_point(award_conditions=""))),
    ),
    (
        "scoring_point_extra_field",
        _payload(0, rubric=_rubric_with(_scoring_point(extra="x"))),
    ),
    ("invalid_difficulty", _payload(0, difficulty="hard")),
    ("invalid_subject", _payload(0, subject="astronomy")),
    ("invalid_question_form", _payload(0, question_form="essay")),
    ("invalid_ownership", _payload(0, ownership="public")),
    ("empty_difficulty", _payload(0, difficulty="")),
    ("knowledge_points_empty_item", _payload(0, knowledge_points=[""])),
    ("knowledge_points_not_list", _payload(0, knowledge_points="kn_1")),
    ("question_types_empty_item", _payload(0, question_types=[""])),
    ("thinking_methods_empty_item", _payload(0, thinking_methods=[""])),
    ("literacies_empty_item", _payload(0, literacies=[""])),
    ("sources_empty_item", _payload(0, sources=[""])),
    ("sources_not_list", _payload(0, sources="src_1")),
    ("original_image_refs_empty_item", _payload(0, original_image_refs=[""])),
    (
        "variation_not_object",
        _payload(0, variation="original"),
    ),
    (
        "variation_missing_change_note",
        _payload(0, variation={"parent_id": None, "variation_type": "original"}),
    ),
    (
        "variation_empty_change_note",
        _payload(0, variation={"parent_id": None, "variation_type": "original", "change_note": ""}),
    ),
    (
        "variation_invalid_type",
        _payload(
            0,
            variation={"parent_id": None, "variation_type": "variant_z", "change_note": "x"},
        ),
    ),
    (
        "variation_extra_field",
        _payload(
            0,
            variation={
                "parent_id": None,
                "variation_type": "original",
                "change_note": "原题",
                "extra": "x",
            },
        ),
    ),
    (
        "variation_parent_id_not_str",
        _payload(
            0,
            variation={"parent_id": 1, "variation_type": "variant_a", "change_note": "换数据"},
        ),
    ),
    (
        "variation_missing_parent_id",
        _payload(0, variation={"variation_type": "original", "change_note": "原题"}),
    ),
    (
        "variation_missing_variation_type",
        _payload(0, variation={"parent_id": None, "change_note": "原题"}),
    ),
    ("ai_info_not_object", _payload(0, ai_info=["generated"])),
    ("ai_info_missing_generated", _payload(0, ai_info=_without(_AI_INFO, "generated"))),
    ("ai_info_missing_model", _payload(0, ai_info=_without(_AI_INFO, "model"))),
    (
        "ai_info_missing_prompt_version",
        _payload(0, ai_info=_without(_AI_INFO, "prompt_version")),
    ),
    ("ai_info_missing_generated_at", _payload(0, ai_info=_without(_AI_INFO, "generated_at"))),
    ("ai_info_missing_validated", _payload(0, ai_info=_without(_AI_INFO, "validated"))),
    ("ai_info_missing_notes", _payload(0, ai_info=_without(_AI_INFO, "notes"))),
    ("ai_info_generated_null", _payload(0, ai_info={**_AI_INFO, "generated": None})),
    ("ai_info_generated_not_bool", _payload(0, ai_info={**_AI_INFO, "generated": "maybe"})),
    ("ai_info_model_not_str", _payload(0, ai_info={**_AI_INFO, "model": 123})),
    ("ai_info_prompt_version_not_str", _payload(0, ai_info={**_AI_INFO, "prompt_version": 1})),
    ("ai_info_validated_not_bool", _payload(0, ai_info={**_AI_INFO, "validated": "maybe"})),
    ("ai_info_notes_not_str", _payload(0, ai_info={**_AI_INFO, "notes": ["x"]})),
    (
        "ai_info_generated_at_naive",
        _payload(0, ai_info={**_AI_INFO, "generated_at": "2026-12-29T08:00:00"}),
    ),
    (
        "ai_info_generated_at_not_datetime",
        _payload(0, ai_info={**_AI_INFO, "generated_at": "not-a-date"}),
    ),
    (
        "ai_info_generated_at_date_only",
        _payload(0, ai_info={**_AI_INFO, "generated_at": "2026-12-29"}),
    ),
    ("ai_info_extra_field", _payload(0, ai_info={**_AI_INFO, "extra": "x"})),
    ("unknown_field_id", _payload(0, id="q_" + "0" * 32)),
    ("unknown_field_content_hash", _payload(0, content_hash="0" * 64)),
    ("unknown_field_status", _payload(0, status="draft")),
    ("unknown_field_version", _payload(0, version=1)),
    ("unknown_field_created_at", _payload(0, created_at="2026-12-29T00:00:00.000+00:00")),
    ("unknown_field_updated_at", _payload(0, updated_at="2026-12-29T00:00:00.000+00:00")),
    ("unknown_field_arbitrary", _payload(0, arbitrary="x")),
]


# ---------------------------------------------------------------------------
# A. 仓储层与模型单元（不经过 HTTP）
# ---------------------------------------------------------------------------


def test_question_columns_match_actual_table(tmp_path: Path) -> None:
    """仓储层列清单 QUESTION_COLUMNS 的顺序与 0002 迁移建出的 questions 表完全一致。"""
    conn = _open_repo_db(tmp_path, "question-columns.db")
    try:
        actual = tuple(row["name"] for row in conn.execute("PRAGMA table_info(questions)"))
    finally:
        conn.close()
    assert actual == QUESTION_COLUMNS
    assert len(actual) == 24


def test_updatable_column_whitelist_excludes_server_managed_columns() -> None:
    """可更新列白名单不含 id/content_hash/version/created_at/updated_at。"""
    assert len(QUESTION_UPDATABLE_COLUMNS) == 19
    forbidden = {"id", "content_hash", "version", "created_at", "updated_at"}
    assert set(QUESTION_UPDATABLE_COLUMNS).isdisjoint(forbidden)
    assert set(QUESTION_UPDATABLE_COLUMNS) | forbidden == set(QUESTION_COLUMNS)
    assert QUESTION_HASH_FIELDS == ("subject", "question_form", "stem", "options", "answer")
    assert set(QUESTION_HASH_FIELDS) <= set(QUESTION_UPDATABLE_COLUMNS)


def test_new_question_ids_use_prefix_and_uuid_hex() -> None:
    """题目 ID 为 ``q_``+32 位小写十六进制（长度 34），批量生成不重复。"""
    ids = {new_question_id() for _ in range(30)}
    assert len(ids) == 30
    for question_id in ids:
        assert QUESTION_ID_RE.match(question_id), question_id
        assert len(question_id) == 34


def test_variation_chain_depth_constant_reexported_by_api() -> None:
    """仓储层与 API 层的变式链深度上限一致（1000）。"""
    assert VARIATION_CHAIN_MAX_DEPTH == 1000
    assert API_VARIATION_CHAIN_MAX_DEPTH == VARIATION_CHAIN_MAX_DEPTH


def test_default_factories_produce_complete_objects() -> None:
    """默认工厂返回完整子对象（省略顶层字段时由它们补全）。"""
    assert default_analysis().model_dump() == {"steps": [], "note": None}
    assert default_inline_rubric().model_dump() == {
        "rubric_id": None,
        "total_points": None,
        "scoring_points": [],
    }
    assert default_question_ai_info().model_dump() == {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }
    assert default_analysis() is not default_analysis()
    assert default_inline_rubric().scoring_points is not default_inline_rubric().scoring_points


def test_stem_model_requires_all_three_subfields() -> None:
    """显式 Stem 必须给全 text/latex/figure_refs 三个子字段（缺任一 422）。"""
    complete = {"text": "题干", "latex": [], "figure_refs": []}
    stem = Stem.model_validate(complete)
    assert stem.model_dump() == complete
    for field_name in STEM_FIELDS:
        with pytest.raises(ValidationError):
            Stem.model_validate(_without(complete, field_name))
    with pytest.raises(ValidationError):
        Stem.model_validate({"text": "题干"})


def test_analysis_models_require_all_subfields() -> None:
    """Analysis 的 steps/note 与 AnalysisStep 的 index/content/basis 均必填（可空也须出现）。"""
    step = {"index": 1, "content": "步骤", "basis": None}
    analysis = {"steps": [step], "note": None}
    assert Analysis.model_validate(analysis).model_dump() == analysis
    for field_name in ANALYSIS_FIELDS:
        with pytest.raises(ValidationError):
            Analysis.model_validate(_without(analysis, field_name))
    for field_name in STEP_FIELDS:
        with pytest.raises(ValidationError):
            AnalysisStep.model_validate(_without(step, field_name))
    with pytest.raises(ValidationError):
        Analysis.model_validate({"steps": [{"index": 1, "content": "步骤"}]})


def test_inline_rubric_model_requires_all_three_subfields() -> None:
    """InlineRubric 的 rubric_id/total_points/scoring_points 均必填（null/空数组也要出现）。"""
    complete = {"rubric_id": None, "total_points": None, "scoring_points": []}
    rubric = InlineRubric.model_validate(complete)
    assert rubric.model_dump() == complete
    for field_name in RUBRIC_FIELDS:
        with pytest.raises(ValidationError):
            InlineRubric.model_validate(_without(complete, field_name))
    with pytest.raises(ValidationError):
        InlineRubric.model_validate({"scoring_points": []})


def test_variation_model_requires_all_three_subfields() -> None:
    """显式 Variation 必须给全 parent_id/variation_type/change_note（parent_id 可为 null）。"""
    complete = {"parent_id": None, "variation_type": "original", "change_note": "原题"}
    variation = Variation.model_validate(complete)
    assert variation.model_dump(mode="json") == complete
    for field_name in VARIATION_FIELDS:
        with pytest.raises(ValidationError):
            Variation.model_validate(_without(complete, field_name))
    with pytest.raises(ValidationError):
        Variation.model_validate({"change_note": "原题"})


def test_question_ai_info_requires_all_six_subfields() -> None:
    """QuestionAiInfo 六个子字段全部必填（可空字段也要显式写出）；generated 不可为 null。"""
    info = QuestionAiInfo.model_validate(_AI_INFO)
    assert info.model_dump(mode="json")["generated_at"] == "2026-12-29T00:00:00.000+00:00"
    for field_name in AI_INFO_FIELDS:
        with pytest.raises(ValidationError):
            QuestionAiInfo.model_validate(_without(_AI_INFO, field_name))
    with pytest.raises(ValidationError):
        QuestionAiInfo.model_validate({**_AI_INFO, "generated": None})


def test_scoring_point_rejects_non_finite_points() -> None:
    """采分点分值只接受非负有限数值（inf/nan 被拒）。"""
    for bad in (float("inf"), float("nan"), float("-inf")):
        with pytest.raises(ValidationError):
            ScoringPoint.model_validate(_scoring_point(points=bad))


def test_question_update_model_tracks_explicit_fields() -> None:
    """QuestionUpdate 用 model_fields_set 区分未提供与显式 null。"""
    empty = QuestionUpdate.model_validate({})
    assert empty.model_fields_set == set()
    cleared = QuestionUpdate.model_validate({"variation": None, "owner_account_id": None})
    assert cleared.model_fields_set == {"variation", "owner_account_id"}
    assert cleared.variation is None
    assert cleared.owner_account_id is None
    with pytest.raises(ValidationError):
        QuestionUpdate.model_validate({"stem": None})
    with pytest.raises(ValidationError):
        QuestionUpdate.model_validate({"content_hash": "0" * 64})
    with pytest.raises(ValidationError):
        QuestionUpdate.model_validate({"version": 2})


def test_compute_content_hash_known_ascii_vector() -> None:
    """已知 ASCII 向量：canonical JSON 的键排序、紧凑分隔符与 SHA-256 口径固定。"""
    data = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": "Solve x+1=2.", "latex": [], "figure_refs": []},
        "options": [],
        "answer": "x=1",
    }
    assert hashlib.sha256(_ASCII_VECTOR_CANONICAL.encode("utf-8")).hexdigest() == (
        _ASCII_VECTOR_HASH
    )
    assert compute_content_hash(data) == _ASCII_VECTOR_HASH


def test_compute_content_hash_known_unicode_vector() -> None:
    """已知中文向量：ensure_ascii=False，中文以 UTF-8 原文参与哈希（不是 \\uXXXX 转义）。"""
    data = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": _BASE_STEM_TEXT, "latex": [], "figure_refs": []},
        "options": [],
        "answer": "1",
    }
    assert hashlib.sha256(_UNICODE_VECTOR_CANONICAL.encode("utf-8")).hexdigest() == (
        _UNICODE_VECTOR_HASH
    )
    assert compute_content_hash(data) == _UNICODE_VECTOR_HASH
    escaped = json.dumps(
        json.loads(_UNICODE_VECTOR_CANONICAL),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    assert hashlib.sha256(escaped.encode("utf-8")).hexdigest() != _UNICODE_VECTOR_HASH


def test_compute_content_hash_is_deterministic_and_64_lower_hex() -> None:
    """哈希确定性：同内容多次计算结果一致，且为 64 位小写十六进制。"""
    data = _repo_question_data(0)
    first = compute_content_hash(data)
    second = compute_content_hash(dict(data))
    assert first == second
    assert HASH_RE.match(first)


def test_compute_content_hash_ignores_non_hash_fields() -> None:
    """knowledge_points/question_types/difficulty/sources/variation/ai_info 等不参与哈希。"""
    base = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": "题干", "latex": [], "figure_refs": []},
        "options": [],
        "answer": "答案",
    }
    decorated = {
        **base,
        "id": "q_" + "0" * 32,
        "content_hash": "0" * 64,
        "status": "approved",
        "version": 9,
        "created_at": "2026-12-29T00:00:00.000+00:00",
        "updated_at": "2026-12-29T00:00:00.000+00:00",
        "knowledge_points": ["kn_1"],
        "question_types": ["qt_1"],
        "thinking_methods": ["tm_1"],
        "literacies": ["素养"],
        "difficulty": "extension",
        "sources": ["src_1"],
        "variation": {"parent_id": "q_parent", "variation_type": "variant_a", "change_note": "换"},
        "ai_info": dict(_AI_INFO),
        "ownership": "global",
        "owner_account_id": "acc_1",
        "original_image_refs": ["img_1"],
    }
    assert compute_content_hash(decorated) == compute_content_hash(base)


def test_compute_content_hash_missing_field_raises_key_error() -> None:
    """缺少任一哈希输入字段时抛 KeyError（不静默算出错误哈希）。"""
    with pytest.raises(KeyError):
        compute_content_hash({"subject": "math", "question_form": "solution", "stem": {}})


def test_compute_content_hash_insensitive_to_mapping_key_order() -> None:
    """sort_keys=True：stem/顶层字典键的插入顺序不影响哈希。"""
    first = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": "题干", "latex": [], "figure_refs": []},
        "options": [{"key": "A", "content": "甲"}],
        "answer": "甲",
    }
    second = {
        "answer": "甲",
        "options": [{"content": "甲", "key": "A"}],
        "stem": {"figure_refs": [], "latex": [], "text": "题干"},
        "question_form": "solution",
        "subject": "math",
    }
    assert compute_content_hash(first) == compute_content_hash(second)


@pytest.mark.parametrize(
    "changed",
    [
        {"answer": "不同的答案"},
        {"subject": "physics"},
        {"question_form": "fill_blank"},
        {"stem": {"text": "不同的题干", "latex": [], "figure_refs": []}},
        {"stem": {"text": "题干", "latex": ["x^2"], "figure_refs": []}},
        {"stem": {"text": "题干", "latex": [], "figure_refs": ["fig_1"]}},
        {
            "options": [
                {"key": "A", "content": "甲"},
                {"key": "B", "content": "乙"},
                {"key": "C", "content": "丙"},
            ]
        },
        {"options": [{"key": "B", "content": "乙"}, {"key": "A", "content": "甲"}]},
        {"options": [{"key": "A", "content": "甲"}, {"key": "B", "content": "乙改"}]},
        {"answer": "甲 "},
    ],
    ids=[
        "answer",
        "subject",
        "question_form",
        "stem_text",
        "stem_latex",
        "stem_figure_refs",
        "options_abc",
        "options_swapped",
        "option_content",
        "answer_trailing_space",
    ],
)
def test_compute_content_hash_sensitive_to_hash_inputs(changed: dict[str, Any]) -> None:
    """五项哈希输入任一变化（含 options 顺序、空白）都会改变哈希。"""
    base = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": "题干", "latex": [], "figure_refs": []},
        "options": [{"key": "A", "content": "甲"}, {"key": "B", "content": "乙"}],
        "answer": "甲",
    }
    assert compute_content_hash({**base, **changed}) != compute_content_hash(base)


def test_repo_create_question_checked_defaults_and_hash(tmp_path: Path) -> None:
    """仓储 create_question_checked：默认值、hash、status=draft、version=1、时间一致。"""
    conn = _open_repo_db(tmp_path)
    try:
        data = _repo_question_data(0)
        row = create_question_checked(conn, data, _repo_noop_check)
        assert QUESTION_ID_RE.match(str(row["id"]))
        assert row["status"] == "draft"
        assert row["version"] == 1
        assert row["ownership"] == "local"
        assert row["owner_account_id"] is None
        assert row["variation"] is None
        assert row["content_hash"] == compute_content_hash(data)
        assert row["created_at"] == row["updated_at"]
        assert row["ai_info"]["generated"] is False
        assert get_question(conn, str(row["id"])) == row
        assert question_exists(conn, str(row["id"])) is True
        assert question_exists(conn, "q_missing") is False
        assert get_question(conn, "q_missing") is None
    finally:
        conn.close()


def test_repo_create_question_checked_duplicate_conflict_details(tmp_path: Path) -> None:
    """仓储重复内容创建抛 409 QUESTION_DUPLICATE，details 仅含 existing_id，只留一行。"""
    conn = _open_repo_db(tmp_path)
    try:
        first = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        with pytest.raises(ConflictError) as excinfo:
            create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        error = excinfo.value
        assert error.status_code == 409
        assert error.code == "QUESTION_DUPLICATE"
        assert error.details == {"existing_id": first["id"]}
        assert "constraint" not in error.message.lower()
        assert conn.in_transaction is False
        count = conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"]
        assert count == 1
    finally:
        conn.close()


def test_repo_create_question_checked_check_runs_inside_transaction(tmp_path: Path) -> None:
    """check 回调在写事务内执行；回调抛错整体回滚（不落行、连接退出事务）。"""
    conn = _open_repo_db(tmp_path)
    try:
        seen: dict[str, bool] = {}

        def rejecting_check(c: sqlite3.Connection, data: dict[str, object]) -> None:
            seen["in_transaction"] = c.in_transaction
            raise UnprocessableError("TEST_REJECT", "Rejected by check")

        with pytest.raises(UnprocessableError) as excinfo:
            create_question_checked(conn, _repo_question_data(0), rejecting_check)
        assert excinfo.value.code == "TEST_REJECT"
        assert seen == {"in_transaction": True}
        assert conn.in_transaction is False
        assert conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"] == 0
    finally:
        conn.close()


def test_repo_create_question_checked_dedup_precedes_check(tmp_path: Path) -> None:
    """重复检查先于校验回调：内容重复时回调不被调用，直接 409。"""
    conn = _open_repo_db(tmp_path)
    try:
        first = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        calls: list[int] = []

        def counting_check(c: sqlite3.Connection, data: dict[str, object]) -> None:
            calls.append(1)

        with pytest.raises(ConflictError) as excinfo:
            create_question_checked(conn, _repo_question_data(0), counting_check)
        assert excinfo.value.details == {"existing_id": first["id"]}
        assert calls == []
    finally:
        conn.close()


def test_repo_create_question_checked_requires_callable_check(tmp_path: Path) -> None:
    """check 不是可调用对象时抛 TypeError，且不写库。"""
    conn = _open_repo_db(tmp_path)
    try:
        with pytest.raises(TypeError):
            create_question_checked(conn, _repo_question_data(0), None)  # type: ignore[arg-type]
        assert conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"] == 0
    finally:
        conn.close()


def test_repo_create_question_checked_unserializable_json_raises_value_error(
    tmp_path: Path,
) -> None:
    """JSON 列不可序列化时在事务外抛 ValueError，不写库。"""
    conn = _open_repo_db(tmp_path)
    try:
        data = _repo_question_data(0)
        data["analysis"] = {"bad": object()}
        with pytest.raises(ValueError):
            create_question_checked(conn, data, _repo_noop_check)
        assert conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"] == 0
    finally:
        conn.close()


def test_repo_create_question_checked_translates_check_constraint_to_422(tmp_path: Path) -> None:
    """数据库 CHECK 失败（如绕过模型的非法枚举）被兜底转译为 422，不泄漏 SQL 细节。"""
    conn = _open_repo_db(tmp_path)
    try:
        data = _repo_question_data(0)
        data["subject"] = "bogus"
        with pytest.raises(UnprocessableError) as excinfo:
            create_question_checked(conn, data, _repo_noop_check)
        error = excinfo.value
        assert error.status_code == 422
        assert error.code == "VALIDATION_ERROR"
        assert error.message == "Validation error"
        assert conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"] == 0
    finally:
        conn.close()


def test_repo_create_question_checked_translates_unique_violation_to_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """主键 UNIQUE 冲突被兜底转译为 409 QUESTION_DUPLICATE（不抛裸 IntegrityError）。"""
    conn = _open_repo_db(tmp_path)
    try:
        fixed_id = "q_" + "0" * 32
        monkeypatch.setattr(questions_repo, "new_question_id", lambda: fixed_id)
        first = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        assert first["id"] == fixed_id
        with pytest.raises(ConflictError) as excinfo:
            create_question_checked(conn, _repo_question_data(1), _repo_noop_check)
        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "QUESTION_DUPLICATE"
        assert conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"] == 1
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("message", "status_code", "code"),
    [
        ("UNIQUE constraint failed: questions.id", 409, "QUESTION_DUPLICATE"),
        ("CHECK constraint failed: subject", 422, "VALIDATION_ERROR"),
        ("NOT NULL constraint failed: questions.answer", 422, "VALIDATION_ERROR"),
        ("FOREIGN KEY constraint failed", 500, "INTERNAL_ERROR"),
        ("database disk image is malformed", 500, "INTERNAL_ERROR"),
    ],
    ids=["unique", "check", "not_null", "foreign_key", "other"],
)
def test_translate_integrity_error_maps_to_stable_app_errors(
    message: str, status_code: int, code: str
) -> None:
    """_translate_integrity_error 把 IntegrityError 转译为稳定 AppError，消息不含 SQL。"""
    translated = questions_repo._translate_integrity_error(sqlite3.IntegrityError(message))
    assert isinstance(translated, AppError)
    assert translated.status_code == status_code
    assert translated.code == code
    assert translated.message.isascii()
    assert "constraint" not in translated.message.lower()
    assert "sqlite" not in translated.message.lower()


def test_find_duplicate_question_id_respects_exclude_id(tmp_path: Path) -> None:
    """find_duplicate_question_id 按 hash 查已有题，exclude_id 可排除自身。"""
    conn = _open_repo_db(tmp_path)
    try:
        first = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        content_hash = str(first["content_hash"])
        assert find_duplicate_question_id(conn, content_hash) == first["id"]
        assert find_duplicate_question_id(conn, content_hash, exclude_id=str(first["id"])) is None
        assert find_duplicate_question_id(conn, "0" * 64) is None
    finally:
        conn.close()


def test_variation_parent_chain_contains_walks_parent_links(tmp_path: Path) -> None:
    """沿 variation.parent_id 链向上查找：可达/不可达/起点即目标/深度上限/非法上限。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        b = create_question_checked(
            conn,
            _repo_question_data(
                1,
                variation={
                    "parent_id": a["id"],
                    "variation_type": "variant_a",
                    "change_note": "B 以 A 为父",
                },
            ),
            _repo_noop_check,
        )
        c = create_question_checked(
            conn,
            _repo_question_data(
                2,
                variation={
                    "parent_id": b["id"],
                    "variation_type": "variant_b",
                    "change_note": "C 以 B 为父",
                },
            ),
            _repo_noop_check,
        )
        assert variation_parent_chain_contains(conn, str(c["id"]), str(a["id"])) is True
        assert variation_parent_chain_contains(conn, str(b["id"]), str(a["id"])) is True
        assert variation_parent_chain_contains(conn, str(a["id"]), str(c["id"])) is False
        assert variation_parent_chain_contains(conn, str(a["id"]), str(a["id"])) is True
        assert variation_parent_chain_contains(conn, "q_missing", str(a["id"])) is False
        assert (
            variation_parent_chain_contains(conn, str(c["id"]), str(a["id"]), max_depth=2) is True
        )
        assert (
            variation_parent_chain_contains(conn, str(c["id"]), str(a["id"]), max_depth=1) is False
        )
        with pytest.raises(ValueError):
            variation_parent_chain_contains(conn, str(a["id"]), str(b["id"]), max_depth=0)
    finally:
        conn.close()


def test_variation_parent_chain_contains_terminates_on_corrupted_cycle(tmp_path: Path) -> None:
    """库内已有异常环（绕过 API 直改）时链查找在有限步内结束，不死循环。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        b = create_question_checked(
            conn,
            _repo_question_data(
                1,
                variation={
                    "parent_id": a["id"],
                    "variation_type": "variant_a",
                    "change_note": "B 以 A 为父",
                },
            ),
            _repo_noop_check,
        )
        corrupted = json.dumps(
            {"parent_id": b["id"], "variation_type": "variant_b", "change_note": "异常环"},
            ensure_ascii=False,
        )
        conn.execute("UPDATE questions SET variation = ? WHERE id = ?", (corrupted, a["id"]))
        assert variation_parent_chain_contains(conn, str(a["id"]), "q_not_in_cycle") is False
        assert (
            variation_parent_chain_contains(conn, str(a["id"]), "q_not_in_cycle", max_depth=10)
            is False
        )
        assert variation_parent_chain_contains(conn, str(a["id"]), str(b["id"])) is True
        assert variation_parent_chain_contains(conn, str(b["id"]), str(a["id"])) is True
    finally:
        conn.close()


def test_repo_update_question_checked_returns_none_for_missing(tmp_path: Path) -> None:
    """更新/删除不存在的题目：返回 None/False，不抛错。"""
    conn = _open_repo_db(tmp_path)
    try:
        assert (
            update_question_checked(
                conn, "q_missing", {"difficulty": "medium"}, _repo_noop_update_check
            )
            is None
        )
        assert delete_question_checked(conn, "q_missing") is False
        assert conn.in_transaction is False
    finally:
        conn.close()


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"id": "q_" + "0" * 32},
        {"content_hash": "0" * 64},
        {"version": 2},
        {"created_at": "2026-12-29T00:00:00.000+00:00"},
        {"updated_at": "2026-12-29T00:00:00.000+00:00"},
        {"bogus": 1},
    ],
    ids=["empty", "id", "content_hash", "version", "created_at", "updated_at", "unknown"],
)
def test_repo_update_question_checked_rejects_invalid_patch(
    tmp_path: Path, patch: dict[str, object]
) -> None:
    """仓储层拒绝空 patch、服务端管理列与未知列（ValueError，事务外即拒绝）。"""
    conn = _open_repo_db(tmp_path)
    try:
        with pytest.raises(ValueError):
            update_question_checked(conn, "q_any", patch, _repo_noop_update_check)
        assert conn.in_transaction is False
    finally:
        conn.close()


def test_repo_update_and_delete_require_callable_check(tmp_path: Path) -> None:
    """update/delete 的 check 不是可调用对象时抛 TypeError。"""
    conn = _open_repo_db(tmp_path)
    try:
        with pytest.raises(TypeError):
            update_question_checked(
                conn,
                "q_any",
                {"difficulty": "medium"},
                None,  # type: ignore[arg-type]
            )
        with pytest.raises(TypeError):
            delete_question_checked(conn, "q_any", "not-callable")  # type: ignore[arg-type]
    finally:
        conn.close()


def test_repo_update_question_checked_non_hash_field_keeps_hash(tmp_path: Path) -> None:
    """未改哈希输入字段时 hash 不变，version+1，其余字段保留。"""
    conn = _open_repo_db(tmp_path)
    try:
        first = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        updated = update_question_checked(
            conn,
            str(first["id"]),
            {"difficulty": "medium", "knowledge_points": ["kp_1"], "owner_account_id": "acc_1"},
            _repo_noop_update_check,
        )
        assert updated is not None
        assert updated["version"] == 2
        assert updated["content_hash"] == first["content_hash"]
        assert updated["difficulty"] == "medium"
        assert updated["knowledge_points"] == ["kp_1"]
        assert updated["owner_account_id"] == "acc_1"
        assert updated["answer"] == first["answer"]
        assert updated["stem"] == first["stem"]
        assert updated["created_at"] == first["created_at"]
        assert str(updated["updated_at"]) >= str(first["updated_at"])
    finally:
        conn.close()


def test_repo_update_question_checked_hash_field_recomputes(tmp_path: Path) -> None:
    """改哈希输入字段时按合并后的完整内容重算 hash（与独立重算一致）。"""
    conn = _open_repo_db(tmp_path)
    try:
        first = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        updated = update_question_checked(
            conn, str(first["id"]), {"answer": "新的答案"}, _repo_noop_update_check
        )
        assert updated is not None
        assert updated["answer"] == "新的答案"
        assert updated["content_hash"] != first["content_hash"]
        assert updated["content_hash"] == compute_content_hash(updated)
        assert updated["stem"] == first["stem"]
        assert updated["version"] == 2
    finally:
        conn.close()


def test_repo_update_question_checked_duplicate_rolls_back(tmp_path: Path) -> None:
    """重算后的 hash 与其他题重复 → ConflictError，整体回滚（数据与 version 不变）。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        b = create_question_checked(conn, _repo_question_data(1), _repo_noop_check)
        with pytest.raises(ConflictError) as excinfo:
            update_question_checked(
                conn,
                str(a["id"]),
                {"stem": b["stem"], "answer": b["answer"], "difficulty": "extension"},
                _repo_noop_update_check,
            )
        assert excinfo.value.code == "QUESTION_DUPLICATE"
        assert excinfo.value.details == {"existing_id": b["id"]}
        assert conn.in_transaction is False
        assert get_question(conn, str(a["id"])) == a
        assert get_question(conn, str(b["id"])) == b
    finally:
        conn.close()


def test_repo_update_question_checked_same_hash_as_self_allowed(tmp_path: Path) -> None:
    """PATCH 后的内容哈希与自身相同不报重复（version 仍自增）。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        updated = update_question_checked(
            conn,
            str(a["id"]),
            {"answer": a["answer"], "stem": a["stem"]},
            _repo_noop_update_check,
        )
        assert updated is not None
        assert updated["content_hash"] == a["content_hash"]
        assert updated["version"] == 2
    finally:
        conn.close()


def test_repo_update_question_checked_check_error_rolls_back_hash(tmp_path: Path) -> None:
    """check 回调在事务内执行并抛错时，重算的 hash 与 UPDATE 一起回滚。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        seen: dict[str, object] = {}

        def rejecting_check(
            c: sqlite3.Connection, question_id: str, merged: dict[str, object]
        ) -> None:
            seen["in_transaction"] = c.in_transaction
            seen["question_id"] = question_id
            seen["answer"] = merged["answer"]
            raise UnprocessableError("TEST_REJECT", "Rejected by check")

        with pytest.raises(UnprocessableError):
            update_question_checked(conn, str(a["id"]), {"answer": "changed"}, rejecting_check)
        assert seen == {"in_transaction": True, "question_id": a["id"], "answer": "changed"}
        assert conn.in_transaction is False
        assert get_question(conn, str(a["id"])) == a
    finally:
        conn.close()


def test_repo_update_question_checked_clears_nullable_fields(tmp_path: Path) -> None:
    """variation/owner_account_id 的 None 写入 SQL NULL；hash 不变。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(
            conn,
            _repo_question_data(
                0,
                variation={"parent_id": None, "variation_type": "original", "change_note": "原题"},
                ownership="personal",
                owner_account_id="acc_1",
            ),
            _repo_noop_check,
        )
        updated = update_question_checked(
            conn,
            str(a["id"]),
            {"variation": None, "owner_account_id": None},
            _repo_noop_update_check,
        )
        assert updated is not None
        assert updated["variation"] is None
        assert updated["owner_account_id"] is None
        assert updated["ownership"] == "personal"
        assert updated["content_hash"] == a["content_hash"]
        assert updated["version"] == 2
    finally:
        conn.close()


def test_repo_update_question_checked_rejects_null_json_column(tmp_path: Path) -> None:
    """非 variation 的 JSON 列被显式 None 时仓储层拒绝（ValueError），数据不变。"""
    conn = _open_repo_db(tmp_path)
    try:
        a = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        for column in ("stem", "options", "analysis", "rubric", "ai_info", "sources"):
            with pytest.raises(ValueError):
                update_question_checked(conn, str(a["id"]), {column: None}, _repo_noop_update_check)
        assert get_question(conn, str(a["id"])) == a
    finally:
        conn.close()


def test_repo_delete_question_checked_protects_parent_and_allows_after_child_removed(
    tmp_path: Path,
) -> None:
    """仓储删除：有子题引用 409 QUESTION_HAS_VARIANTS 且父题保留；先删子题后可删父题。"""
    conn = _open_repo_db(tmp_path)
    try:
        parent = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        child = create_question_checked(
            conn,
            _repo_question_data(
                1,
                variation={
                    "parent_id": parent["id"],
                    "variation_type": "variant_a",
                    "change_note": "子题",
                },
            ),
            _repo_noop_check,
        )
        assert count_variants(conn, str(parent["id"])) == 1
        assert count_variants(conn, str(child["id"])) == 0
        with pytest.raises(ConflictError) as excinfo:
            delete_question_checked(conn, str(parent["id"]))
        assert excinfo.value.code == "QUESTION_HAS_VARIANTS"
        assert excinfo.value.details == {}
        assert get_question(conn, str(parent["id"])) == parent
        assert conn.in_transaction is False
        assert delete_question_checked(conn, str(child["id"])) is True
        assert get_question(conn, str(child["id"])) is None
        assert count_variants(conn, str(parent["id"])) == 0
        assert delete_question_checked(conn, str(parent["id"])) is True
        assert get_question(conn, str(parent["id"])) is None
    finally:
        conn.close()


def test_repo_delete_question_checked_invokes_optional_check_inside_transaction(
    tmp_path: Path,
) -> None:
    """可选的删除校验回调在写事务内被调用（存在时）。"""
    conn = _open_repo_db(tmp_path)
    try:
        q = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)
        seen: dict[str, object] = {}

        def check(c: sqlite3.Connection, question_id: str) -> None:
            seen["in_transaction"] = c.in_transaction
            seen["question_id"] = question_id

        assert delete_question_checked(conn, str(q["id"]), check) is True
        assert seen == {"in_transaction": True, "question_id": q["id"]}
    finally:
        conn.close()


def test_repo_delete_question_checked_check_error_keeps_row(tmp_path: Path) -> None:
    """删除校验回调抛错时回滚，题目仍在。"""
    conn = _open_repo_db(tmp_path)
    try:
        q = create_question_checked(conn, _repo_question_data(0), _repo_noop_check)

        def rejecting_check(c: sqlite3.Connection, question_id: str) -> None:
            raise UnprocessableError("TEST_REJECT", "Rejected by check")

        with pytest.raises(UnprocessableError):
            delete_question_checked(conn, str(q["id"]), rejecting_check)
        assert get_question(conn, str(q["id"])) == q
    finally:
        conn.close()


def test_repo_list_questions_requires_positive_limit(tmp_path: Path) -> None:
    """仓储 list_questions：limit < 1 抛 ValueError；空表返回 ([], None)。"""
    conn = _open_repo_db(tmp_path)
    try:
        with pytest.raises(ValueError):
            list_questions(conn, limit=0)
        with pytest.raises(ValueError):
            list_questions(conn, limit=-5)
        assert list_questions(conn, limit=1) == ([], None, 0)
    finally:
        conn.close()


def test_repo_list_questions_filters_and_cursor(tmp_path: Path) -> None:
    """仓储 list_questions：标量过滤、knowledge_point（json_each）、变式字段过滤、游标。"""
    conn = _open_repo_db(tmp_path)
    try:
        first = create_question_checked(
            conn,
            _repo_question_data(0, subject="math", knowledge_points=["kp_1", "kp_2"]),
            _repo_noop_check,
        )
        second = create_question_checked(
            conn,
            _repo_question_data(
                1,
                subject="physics",
                knowledge_points=["kp_10"],
                variation={
                    "parent_id": first["id"],
                    "variation_type": "variant_a",
                    "change_note": "子题",
                },
            ),
            _repo_noop_check,
        )
        third = create_question_checked(conn, _repo_question_data(2), _repo_noop_check)
        rows, next_cursor, _total = list_questions(conn, limit=2)
        assert [row["id"] for row in rows] == sorted([first["id"], second["id"], third["id"]])[:2]
        assert next_cursor == rows[-1]["id"]
        rows2, next_cursor2, _total = list_questions(conn, limit=2, cursor=str(next_cursor))
        assert [row["id"] for row in rows2] == [sorted([first["id"], second["id"], third["id"]])[2]]
        assert next_cursor2 is None
        rows, _, _total = list_questions(conn, knowledge_point="kp_1", limit=10)
        assert [row["id"] for row in rows] == [first["id"]]
        rows, _, _total = list_questions(conn, knowledge_point="kp_10", limit=10)
        assert [row["id"] for row in rows] == [second["id"]]
        rows, _, _total = list_questions(conn, parent_id=first["id"], limit=10)
        assert [row["id"] for row in rows] == [second["id"]]
        rows, _, _total = list_questions(conn, variation_type="variant_a", limit=10)
        assert [row["id"] for row in rows] == [second["id"]]
        rows, _, _total = list_questions(
            conn, subject="physics", parent_id=first["id"], variation_type="variant_a", limit=10
        )
        assert [row["id"] for row in rows] == [second["id"]]
        rows, _, _total = list_questions(conn, content_hash=str(third["content_hash"]), limit=10)
        assert [row["id"] for row in rows] == [third["id"]]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# B. HTTP 创建：最小/全字段/默认值/枚举/时间
# ---------------------------------------------------------------------------


def test_create_minimal_question_returns_all_defaults(api_client: TestClient) -> None:
    """最小创建 201：仅 subject/question_form/stem{text}/answer，其余按 Schema 默认值补全。"""
    response = api_client.post("/api/v1/questions", json=_payload(0))
    assert response.status_code == 201, response.text
    assert response.headers["content-type"].startswith("application/json")
    data: dict[str, Any] = response.json()
    _assert_question_schema(data)
    assert data["subject"] == "math"
    assert data["question_form"] == "solution"
    assert data["stem"] == {"text": "测试题干 0", "latex": [], "figure_refs": []}
    assert data["options"] == []
    assert data["answer"] == "测试答案 0"
    assert data["analysis"] == {"steps": [], "note": None}
    assert data["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}
    assert data["knowledge_points"] == []
    assert data["question_types"] == []
    assert data["thinking_methods"] == []
    assert data["literacies"] == []
    assert data["difficulty"] == "basic"
    assert data["sources"] == []
    assert data["variation"] is None
    assert data["ai_info"] == {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }
    assert data["status"] == "draft"
    assert data["ownership"] == "local"
    assert data["owner_account_id"] is None
    assert data["original_image_refs"] == []
    assert data["version"] == 1
    assert HASH_RE.match(data["content_hash"])
    assert data["content_hash"] == _independent_hash(
        "math",
        "solution",
        {"text": "测试题干 0", "latex": [], "figure_refs": []},
        [],
        "测试答案 0",
    )
    created_at = _parse_utc_iso(data["created_at"])
    updated_at = _parse_utc_iso(data["updated_at"])
    assert created_at == updated_at
    assert abs((datetime.now(UTC) - created_at).total_seconds()) < 60
    fetched = api_client.get(f"/api/v1/questions/{data['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == data


def test_create_full_question_roundtrip(api_client: TestClient) -> None:
    """全字段创建 201：所有子结构/标签/AI 信息/归属往返一致，generated_at 转 UTC 毫秒。"""
    parent = make_question(
        api_client,
        index=9,
        subject="physics",
        stem={"text": "父题题干", "latex": [], "figure_refs": []},
    )
    variation = {
        "parent_id": parent["id"],
        "variation_type": "variant_a",
        "change_note": "换数据",
    }
    payload = _rich_question_payload(variation=variation)
    response = api_client.post("/api/v1/questions", json=payload)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_question_schema(data)
    assert data["subject"] == "physics"
    assert data["question_form"] == "solution"
    assert data["stem"] == payload["stem"]
    assert data["options"] == payload["options"]
    assert data["answer"] == payload["answer"]
    assert data["analysis"] == payload["analysis"]
    assert data["rubric"] == payload["rubric"]
    assert data["knowledge_points"] == payload["knowledge_points"]
    assert data["question_types"] == payload["question_types"]
    assert data["thinking_methods"] == payload["thinking_methods"]
    assert data["literacies"] == payload["literacies"]
    assert data["difficulty"] == "medium"
    assert data["sources"] == payload["sources"]
    assert data["variation"] == variation
    assert data["ai_info"] == {
        "generated": True,
        "model": "REPLACE_ME",
        "prompt_version": "v1",
        "generated_at": "2026-12-29T00:00:00.000+00:00",
        "validated": True,
        "notes": "测试备注（AI 信息占位）",
    }
    assert data["status"] == "draft"
    assert data["ownership"] == "personal"
    assert data["owner_account_id"] == "acc_placeholder_001"
    assert data["original_image_refs"] == payload["original_image_refs"]
    assert data["version"] == 1
    assert data["content_hash"] == _hash_from_response(data)
    fetched = api_client.get(f"/api/v1/questions/{data['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == data


@pytest.mark.parametrize(
    "subject",
    [
        "chinese",
        "math",
        "english",
        "physics",
        "chemistry",
        "biology",
        "politics",
        "history",
        "geography",
        "other",
    ],
)
def test_create_accepts_each_subject(api_client: TestClient, subject: str) -> None:
    """学科 10 项枚举均可创建，响应通过 Schema 校验。"""
    question = make_question(api_client, subject=subject)
    assert question["subject"] == subject
    assert question["content_hash"] == _hash_from_response(question)


@pytest.mark.parametrize("question_form", ["choice", "fill_blank", "solution", "experiment"])
def test_create_accepts_each_question_form(api_client: TestClient, question_form: str) -> None:
    """作答形式 4 项枚举均可创建。"""
    question = make_question(api_client, question_form=question_form)
    assert question["question_form"] == question_form


@pytest.mark.parametrize(
    "difficulty", ["basic", "medium", "gaokao_final", "qiangji_reference", "extension"]
)
def test_create_accepts_each_difficulty(api_client: TestClient, difficulty: str) -> None:
    """难度标签 5 项枚举均可创建。"""
    question = make_question(api_client, difficulty=difficulty)
    assert question["difficulty"] == difficulty
    assert question["content_hash"] == _hash_from_response(question)


@pytest.mark.parametrize("ownership", ["local", "personal", "global"])
def test_create_accepts_each_ownership(api_client: TestClient, ownership: str) -> None:
    """归属 3 项枚举均可创建；personal 可带 owner_account_id。"""
    owner = "acc_1" if ownership == "personal" else None
    question = make_question(api_client, ownership=ownership, owner_account_id=owner)
    assert question["ownership"] == ownership
    assert question["owner_account_id"] == owner
    assert question["status"] == "draft"


def test_create_choice_question_preserves_option_order(api_client: TestClient) -> None:
    """选择题选项按请求顺序原样保存，并参与哈希。"""
    options = [
        {"key": "A", "content": "1"},
        {"key": "B", "content": "2"},
        {"key": "C", "content": "3"},
        {"key": "D", "content": "4"},
    ]
    question = make_question(api_client, question_form="choice", options=options)
    assert question["options"] == options
    assert question["content_hash"] == _independent_hash(
        "math", "choice", question["stem"], options, question["answer"]
    )


def test_create_stem_latex_allows_empty_item_but_figure_refs_does_not(
    api_client: TestClient,
) -> None:
    """latex 项按 Schema 允许空串；figure_refs 项 minLength 1（空串 422）。"""
    question = make_question(
        api_client, stem={"text": "题干", "latex": ["", "x^2"], "figure_refs": ["fig_1"]}
    )
    assert question["stem"]["latex"] == ["", "x^2"]
    assert question["stem"]["figure_refs"] == ["fig_1"]
    bad = api_client.post(
        "/api/v1/questions",
        json=_payload(5, stem={"text": "题干", "latex": [], "figure_refs": [""]}),
    )
    _assert_error(bad, 422, "VALIDATION_ERROR")


def test_create_ai_info_explicit_null_values_allowed(api_client: TestClient) -> None:
    """ai_info 显式给出六个子字段且可空字段全为 null 时合法（generated=false）。"""
    ai_info = {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }
    question = make_question(api_client, ai_info=ai_info)
    assert question["ai_info"] == ai_info


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-12-29T08:00:00+08:00", "2026-12-29T00:00:00.000+00:00"),
        ("2026-12-29T00:00:00Z", "2026-12-29T00:00:00.000+00:00"),
        ("2026-12-28T19:00:00-05:00", "2026-12-29T00:00:00.000+00:00"),
        ("2026-12-29T08:00:00.123+08:00", "2026-12-29T00:00:00.123+00:00"),
        ("2026-12-29T00:00:00+00:00", "2026-12-29T00:00:00.000+00:00"),
    ],
)
def test_create_ai_info_generated_at_normalized_to_utc_milliseconds(
    api_client: TestClient, raw: str, expected: str
) -> None:
    """ai_info.generated_at 接受带时区时间并统一转成 UTC 毫秒字符串。"""
    question = make_question(api_client, ai_info={**_AI_INFO, "generated_at": raw})
    assert question["ai_info"]["generated_at"] == expected
    _assert_question_schema(question)


@pytest.mark.parametrize("validated", [True, False, None])
def test_create_ai_info_validated_accepts_bool_or_null(
    api_client: TestClient, validated: bool | None
) -> None:
    """ai_info.validated 可为 true/false/null。"""
    question = make_question(api_client, ai_info={**_AI_INFO, "validated": validated})
    assert question["ai_info"]["validated"] is validated


@pytest.mark.parametrize("generated", [True, False])
def test_create_ai_info_generated_accepts_bool(api_client: TestClient, generated: bool) -> None:
    """ai_info.generated 可为 true/false 并原样保留。"""
    question = make_question(api_client, ai_info={**_AI_INFO, "generated": generated})
    assert question["ai_info"]["generated"] is generated


def test_create_rubric_accepts_integer_and_float_points(api_client: TestClient) -> None:
    """采分点/总分接受整数与小数（Schema number），输出为数值。"""
    rubric = {
        "rubric_id": "rub_1",
        "total_points": 10,
        "scoring_points": [
            _scoring_point(id="sp1", points=3),
            _scoring_point(
                id="sp2",
                points=7.5,
                deduction_conditions="单位漏写扣 1 分",
                norm_requirements="公式规范",
            ),
        ],
    }
    question = make_question(api_client, rubric=rubric)
    assert question["rubric"]["total_points"] == 10
    assert question["rubric"]["scoring_points"][0]["points"] == 3
    assert question["rubric"]["scoring_points"][1]["points"] == 7.5
    assert question["rubric"]["scoring_points"][1]["deduction_conditions"] == "单位漏写扣 1 分"
    assert question["rubric"]["scoring_points"][1]["norm_requirements"] == "公式规范"
    _assert_question_schema(question)


def test_create_rubric_zero_points_and_empty_scoring_points_allowed(
    api_client: TestClient,
) -> None:
    """总分/采分点 0 合法；非主观题 scoring_points 为空数组合法。"""
    zero = make_question(
        api_client,
        rubric={
            "rubric_id": None,
            "total_points": 0,
            "scoring_points": [_scoring_point(points=0)],
        },
    )
    assert zero["rubric"]["total_points"] == 0
    assert zero["rubric"]["scoring_points"][0]["points"] == 0
    empty = make_question(
        api_client,
        index=1,
        rubric={"rubric_id": None, "total_points": None, "scoring_points": []},
    )
    assert empty["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}


def test_create_rubric_defaults_when_omitted(api_client: TestClient) -> None:
    """省略 rubric 时为 rubric_id=null、total_points=null、scoring_points=[]。"""
    question = make_question(api_client)
    assert question["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}


def test_create_analysis_with_multiple_steps(api_client: TestClient) -> None:
    """分步解析多步往返一致：basis 可为字符串或 null，note 可为字符串或 null。"""
    analysis = {
        "steps": [
            {"index": 1, "content": "第一步", "basis": "依据一"},
            {"index": 2, "content": "第二步", "basis": None},
            {"index": 3, "content": "第三步", "basis": None},
        ],
        "note": "补充说明",
    }
    question = make_question(api_client, analysis=analysis)
    assert question["analysis"] == {
        "steps": [
            {"index": 1, "content": "第一步", "basis": "依据一"},
            {"index": 2, "content": "第二步", "basis": None},
            {"index": 3, "content": "第三步", "basis": None},
        ],
        "note": "补充说明",
    }


def test_create_full_subobjects_with_explicit_null_values_allowed(
    api_client: TestClient,
) -> None:
    """显式完整子对象里的可空子字段取 null 合法（basis/note/rubric_id/total_points 等）。"""
    payload = _payload(
        0,
        analysis={"steps": [{"index": 1, "content": "唯一步骤", "basis": None}], "note": None},
        rubric={"rubric_id": None, "total_points": None, "scoring_points": []},
        variation={"parent_id": None, "variation_type": "original", "change_note": "原题"},
        ai_info={
            "generated": False,
            "model": None,
            "prompt_version": None,
            "generated_at": None,
            "validated": None,
            "notes": None,
        },
    )
    question = make_question(api_client, **payload)
    assert question["analysis"] == {
        "steps": [{"index": 1, "content": "唯一步骤", "basis": None}],
        "note": None,
    }
    assert question["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}
    assert question["variation"] == {
        "parent_id": None,
        "variation_type": "original",
        "change_note": "原题",
    }
    assert question["ai_info"]["generated"] is False
    assert question["ai_info"]["model"] is None
    assert question["ai_info"]["generated_at"] is None
    # 省略整个子对象时默认工厂补出同样合法的对象
    defaults = make_question(api_client, index=1)
    assert defaults["analysis"] == {"steps": [], "note": None}
    assert defaults["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}
    assert defaults["ai_info"] == question["ai_info"]


# ---------------------------------------------------------------------------
# C. 创建校验 422
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_id", "payload"),
    _INVALID_CREATE_CASES,
    ids=[case[0] for case in _INVALID_CREATE_CASES],
)
def test_create_rejects_invalid_payload_with_422(
    api_client: TestClient, case_id: str, payload: dict[str, Any]
) -> None:
    """非法创建请求一律 422 VALIDATION_ERROR、统一错误格式、无内部泄露且不落库。"""
    response = api_client.post("/api/v1/questions", json=payload)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["message"] == "Validation error"
    assert error["details"] == {}
    assert api_client.get("/api/v1/questions").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


@pytest.mark.parametrize("body", [[], "text", 123], ids=["list", "string", "number"])
def test_create_rejects_non_object_json_body(api_client: TestClient, body: Any) -> None:
    """请求体不是 JSON 对象（数组/字符串/数字）→ 422 统一错误格式。"""
    response = api_client.post("/api/v1/questions", json=body)
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get("/api/v1/questions").json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


# ---------------------------------------------------------------------------
# D. 内容哈希与去重
# ---------------------------------------------------------------------------


def test_duplicate_content_returns_409_with_existing_id(api_client: TestClient) -> None:
    """相同内容第二次 POST → 409 QUESTION_DUPLICATE，details 仅含第一题 id，列表仍 1 条。"""
    first = make_question(api_client)
    response = api_client.post("/api/v1/questions", json=_payload(0))
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["message"] == "Question content already exists"
    assert error["details"] == {"existing_id": first["id"]}
    listed = _list_questions(api_client)
    assert _ids(listed) == [first["id"]]
    assert listed["items"][0] == first


def test_duplicate_check_precedes_variation_validation(api_client: TestClient) -> None:
    """创建顺序：算哈希 → 查重 → 变式校验；重复内容同时带非法父题时返回 409 而非 404。"""
    first = make_question(api_client)
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(
            0,
            variation={
                "parent_id": "q_missing_parent",
                "variation_type": "variant_a",
                "change_note": "父题不存在",
            },
        ),
    )
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": first["id"]}
    assert _ids(_list_questions(api_client)) == [first["id"]]


def test_duplicate_response_does_not_echo_question_content(api_client: TestClient) -> None:
    """409 响应不回显题干/答案原文（details 只含 existing_id）。"""
    marker_stem = "SECRET_STEM_MARKER_绝不回显"
    marker_answer = "SECRET_ANSWER_MARKER_绝不回显"
    marker_stem_object = {"text": marker_stem, "latex": [], "figure_refs": []}
    first = make_question(api_client, stem=marker_stem_object, answer=marker_answer)
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(0, stem=marker_stem_object, answer=marker_answer),
    )
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": first["id"]}
    assert "SECRET" not in response.text
    assert marker_stem not in response.text
    assert marker_answer not in response.text


_NON_HASH_CHANGES: list[tuple[str, dict[str, Any]]] = [
    ("knowledge_points", {"knowledge_points": ["kn_other"]}),
    ("question_types", {"question_types": ["qt_other"]}),
    ("thinking_methods", {"thinking_methods": ["tm_other"]}),
    ("literacies", {"literacies": ["素养标签"]}),
    ("difficulty", {"difficulty": "extension"}),
    ("sources", {"sources": ["src_other"]}),
    (
        "variation",
        {
            "variation": {
                "parent_id": None,
                "variation_type": "same_type",
                "change_note": "同类型题",
            }
        },
    ),
    (
        "ai_info",
        {
            "ai_info": {
                "generated": True,
                "model": "REPLACE_ME",
                "prompt_version": "v9",
                "generated_at": "2026-12-29T08:00:00+08:00",
                "validated": False,
                "notes": "不同 AI 信息",
            }
        },
    ),
    ("ownership", {"ownership": "personal"}),
    ("owner_account_id", {"ownership": "personal", "owner_account_id": "acc_other"}),
    ("original_image_refs", {"original_image_refs": ["img_other"]}),
]


@pytest.mark.parametrize(
    ("field", "changes"),
    _NON_HASH_CHANGES,
    ids=[case[0] for case in _NON_HASH_CHANGES],
)
def test_duplicate_detected_even_when_non_hash_fields_differ(
    api_client: TestClient, field: str, changes: dict[str, Any]
) -> None:
    """非哈希字段不同仍判重复：409 existing_id 指向第一题，列表仍 1 条。"""
    first = make_question(api_client)
    response = api_client.post("/api/v1/questions", json=_payload(0, **changes))
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": first["id"]}
    listed = _list_questions(api_client)
    assert _ids(listed) == [first["id"]]


_HASH_CHANGES: list[tuple[str, dict[str, Any]]] = [
    ("answer", {"answer": "不同的答案"}),
    ("stem_text", {"stem": {"text": "不同的题干", "latex": [], "figure_refs": []}}),
    (
        "stem_latex",
        {"stem": {"text": "测试题干 0", "latex": ["a-b=1"], "figure_refs": []}},
    ),
    (
        "stem_figure_refs",
        {"stem": {"text": "测试题干 0", "latex": [], "figure_refs": ["fig_1"]}},
    ),
    ("subject", {"subject": "physics"}),
    ("question_form", {"question_form": "fill_blank"}),
    ("options_added", {"options": [{"key": "A", "content": "选项"}]}),
]


@pytest.mark.parametrize(
    ("field", "changes"), _HASH_CHANGES, ids=[case[0] for case in _HASH_CHANGES]
)
def test_changed_hash_input_creates_new_question_with_different_hash(
    api_client: TestClient, field: str, changes: dict[str, Any]
) -> None:
    """五项哈希输入任一变化 → 可创建新题且 hash 不同、等于独立重算值。"""
    first = make_question(api_client)
    second = make_question(api_client, **changes)
    assert second["id"] != first["id"]
    assert second["content_hash"] != first["content_hash"]
    assert second["content_hash"] == _hash_from_response(second)
    assert len(_list_questions(api_client)["items"]) == 2


def test_option_order_change_produces_different_hash(api_client: TestClient) -> None:
    """options 顺序不同视为不同题（hash 不同，可各自创建）。"""
    options_ab = [{"key": "A", "content": "甲"}, {"key": "B", "content": "乙"}]
    options_ba = [{"key": "B", "content": "乙"}, {"key": "A", "content": "甲"}]
    first = make_question(api_client, question_form="choice", options=options_ab)
    second = make_question(api_client, question_form="choice", options=options_ba)
    assert first["content_hash"] != second["content_hash"]
    assert second["content_hash"] == _hash_from_response(second)
    assert len(_list_questions(api_client)["items"]) == 2


def test_rejected_duplicate_does_not_block_creating_changed_content(
    api_client: TestClient,
) -> None:
    """重复创建被拒后，改内容再创建成功且只留新题。"""
    first = make_question(api_client)
    _assert_error(api_client.post("/api/v1/questions", json=_payload(0)), 409, "QUESTION_DUPLICATE")
    second = make_question(api_client, answer="改了答案")
    assert second["content_hash"] != first["content_hash"]
    assert _ids(_list_questions(api_client)) == sorted([first["id"], second["id"]])


def test_filter_by_content_hash_returns_exact_question(api_client: TestClient) -> None:
    """GET /questions?content_hash=<hash> 精确返回该题。"""
    first = make_question(api_client, index=0)
    make_question(api_client, index=1)
    payload = _list_questions(api_client, content_hash=first["content_hash"])
    assert _ids(payload) == [first["id"]]
    assert payload["items"][0] == first
    assert payload["next_cursor"] is None


def test_filter_by_unknown_content_hash_returns_empty(api_client: TestClient) -> None:
    """随机 64 位小写 hex 无匹配 → 空列表。"""
    make_question(api_client)
    payload = _list_questions(api_client, content_hash="0" * 64)
    assert payload == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    "bad_hash",
    [
        "",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        " " + "a" * 64,
        "a" * 64 + " ",
        "0x" + "a" * 62,
        "a" * 32 + "-" + "a" * 31,
    ],
    ids=[
        "empty",
        "too_short",
        "too_long",
        "uppercase",
        "non_hex_letter",
        "leading_space",
        "trailing_space",
        "prefix",
        "hyphen",
    ],
)
def test_filter_by_invalid_content_hash_returns_422(api_client: TestClient, bad_hash: str) -> None:
    """content_hash 非 64 位小写十六进制 → 422 VALIDATION_ERROR。"""
    response = api_client.get("/api/v1/questions", params={"content_hash": bad_hash})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


def test_filter_by_content_hash_combined_with_other_filters(api_client: TestClient) -> None:
    """content_hash 与 subject/knowledge_point 组合过滤。"""
    first = make_question(api_client, index=0, subject="math", knowledge_points=["kp_1"])
    physics = make_question(api_client, index=1, subject="physics", knowledge_points=["kp_1"])
    hit = _list_questions(api_client, content_hash=first["content_hash"], subject="math")
    assert _ids(hit) == [first["id"]]
    miss = _list_questions(api_client, content_hash=first["content_hash"], subject="physics")
    assert miss == {"items": [], "next_cursor": None, "total": 0}
    hit_kp = _list_questions(
        api_client, content_hash=physics["content_hash"], subject="physics", knowledge_point="kp_1"
    )
    assert _ids(hit_kp) == [physics["id"]]
    miss_kp = _list_questions(
        api_client, content_hash=physics["content_hash"], knowledge_point="kp_missing"
    )
    assert miss_kp == {"items": [], "next_cursor": None, "total": 0}


def test_patch_hash_input_recomputes_hash_and_updates_filter(api_client: TestClient) -> None:
    """PATCH 改 answer：hash 变化且等于独立重算，旧 hash 查不到、新 hash 查到该题。"""
    question = make_question(api_client)
    old_hash = question["content_hash"]
    updated = _patch_question(api_client, question["id"], {"answer": "2"})
    assert updated["answer"] == "2"
    assert updated["content_hash"] != old_hash
    assert updated["content_hash"] == _hash_from_response(updated)
    assert updated["content_hash"] == _independent_hash(
        "math", "solution", updated["stem"], [], "2"
    )
    assert updated["version"] == 2
    assert _list_questions(api_client, content_hash=old_hash) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _ids(_list_questions(api_client, content_hash=updated["content_hash"])) == [
        question["id"]
    ]
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == updated


_HASH_PATCHES: list[tuple[str, dict[str, Any]]] = [
    ("subject", {"subject": "physics"}),
    ("question_form", {"question_form": "experiment"}),
    ("stem", {"stem": {"text": "新的题干", "latex": [], "figure_refs": []}}),
    (
        "stem_latex",
        {"stem": {"text": "测试题干 0", "latex": ["a^2"], "figure_refs": []}},
    ),
    ("options", {"options": [{"key": "A", "content": "选项一"}]}),
    ("answer", {"answer": "2"}),
]


@pytest.mark.parametrize(("field", "patch"), _HASH_PATCHES, ids=[case[0] for case in _HASH_PATCHES])
def test_patch_each_hash_input_field_recomputes_hash(
    api_client: TestClient, field: str, patch: dict[str, Any]
) -> None:
    """PATCH 五项哈希输入字段逐一重算 hash：值变化、等于独立重算、version 自增。"""
    question = make_question(api_client)
    updated = _patch_question(api_client, question["id"], patch)
    assert updated["content_hash"] != question["content_hash"]
    assert updated["content_hash"] == _hash_from_response(updated)
    assert updated["version"] == 2
    assert _ids(_list_questions(api_client, content_hash=updated["content_hash"])) == [
        question["id"]
    ]
    assert _list_questions(api_client, content_hash=question["content_hash"]) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_patch_stem_missing_subfields_returns_422_and_keeps_data(
    api_client: TestClient,
) -> None:
    """PATCH 显式给 stem 但缺 latex/figure_refs（或只给 text）→ 422，题目数据不变。"""
    question = make_question(api_client)
    for partial in (
        {"text": "只给 text 的新题干"},
        {"text": "缺 latex 的新题干", "figure_refs": []},
        {"text": "缺 figure_refs 的新题干", "latex": []},
    ):
        response = api_client.patch(f"/api/v1/questions/{question['id']}", json={"stem": partial})
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


def test_patch_stem_full_object_writes_complete_stem_json_and_hash(
    api_client: TestClient, tmp_path: Path
) -> None:
    """PATCH 完整 stem 三子字段：写库 JSON 与请求一致，hash 等于按完整 stem 独立重算的值。"""
    question = make_question(api_client)
    new_stem = {"text": "完整新题干", "latex": ["x^2"], "figure_refs": ["fig_new"]}
    updated = _patch_question(api_client, question["id"], {"stem": new_stem})
    assert updated["stem"] == new_stem
    assert updated["content_hash"] == _independent_hash(
        "math", "solution", new_stem, [], "测试答案 0"
    )
    conn = sqlite3.connect(tmp_path / "questions-test.db")
    try:
        raw = conn.execute(
            "SELECT stem, content_hash FROM questions WHERE id = ?", (question["id"],)
        ).fetchone()
    finally:
        conn.close()
    assert raw is not None
    assert json.loads(raw[0]) == new_stem
    assert raw[1] == updated["content_hash"]
    assert updated["version"] == 2


_NON_HASH_PATCHES: list[tuple[str, dict[str, Any]]] = [
    ("difficulty", {"difficulty": "gaokao_final"}),
    ("knowledge_points", {"knowledge_points": ["kn_1", "kn_2"]}),
    ("question_types", {"question_types": ["qt_1"]}),
    ("thinking_methods", {"thinking_methods": ["tm_1"]}),
    ("literacies", {"literacies": ["素养"]}),
    ("sources", {"sources": ["src_1"]}),
    (
        "analysis",
        {"analysis": {"steps": [_step(index=1, content="步骤一", basis="依据")], "note": "备注"}},
    ),
    ("rubric", {"rubric": _rubric_with(_scoring_point())}),
    ("ai_info", {"ai_info": dict(_AI_INFO)}),
    (
        "variation",
        {
            "variation": {
                "parent_id": None,
                "variation_type": "same_type",
                "change_note": "同类型题",
            }
        },
    ),
    ("ownership", {"ownership": "personal"}),
    ("owner_account_id", {"owner_account_id": "acc_1"}),
    ("original_image_refs", {"original_image_refs": ["img_1"]}),
]


@pytest.mark.parametrize(
    ("field", "patch"), _NON_HASH_PATCHES, ids=[case[0] for case in _NON_HASH_PATCHES]
)
def test_patch_non_hash_field_keeps_hash_and_increments_version(
    api_client: TestClient, field: str, patch: dict[str, Any]
) -> None:
    """PATCH 非哈希字段：hash 不变、version+1、created_at 不变、updated_at 不倒退。"""
    question = make_question(api_client)
    updated = _patch_question(api_client, question["id"], patch)
    assert updated["content_hash"] == question["content_hash"]
    assert updated["version"] == 2
    assert updated["created_at"] == question["created_at"]
    assert updated["updated_at"] >= question["updated_at"]
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == updated


def test_patch_to_duplicate_content_returns_409_and_rolls_back(api_client: TestClient) -> None:
    """PATCH 把内容改成与另一题相同 → 409 QUESTION_DUPLICATE，整体回滚（含非哈希字段）。"""
    first = make_question(api_client)
    second = make_question(api_client, index=1)
    response = api_client.patch(
        f"/api/v1/questions/{first['id']}",
        json={
            "stem": second["stem"],
            "answer": second["answer"],
            "difficulty": "extension",
        },
    )
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": second["id"]}
    assert api_client.get(f"/api/v1/questions/{first['id']}").json() == first
    assert api_client.get(f"/api/v1/questions/{second['id']}").json() == second
    assert len(_list_questions(api_client)["items"]) == 2


def test_patch_answer_to_duplicate_returns_409_and_rolls_back(api_client: TestClient) -> None:
    """两题共享题干仅答案不同：PATCH 答案改成另一题的 → 409，原题数据不变。"""
    shared_stem = {"text": "共享题干", "latex": [], "figure_refs": []}
    first = make_question(api_client, stem=shared_stem, answer="答案甲")
    second = make_question(api_client, stem=shared_stem, answer="答案乙")
    response = api_client.patch(f"/api/v1/questions/{first['id']}", json={"answer": "答案乙"})
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": second["id"]}
    after = api_client.get(f"/api/v1/questions/{first['id']}").json()
    assert after == first
    assert after["version"] == 1
    assert after["content_hash"] == first["content_hash"]


def test_patch_stem_to_duplicate_returns_409_and_rolls_back(api_client: TestClient) -> None:
    """两题共享答案仅题干不同：PATCH 题干改成另一题的 → 409，原题数据不变。"""
    first = make_question(
        api_client, stem={"text": "题干甲", "latex": [], "figure_refs": []}, answer="共享答案"
    )
    second = make_question(
        api_client, stem={"text": "题干乙", "latex": [], "figure_refs": []}, answer="共享答案"
    )
    response = api_client.patch(f"/api/v1/questions/{first['id']}", json={"stem": second["stem"]})
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": second["id"]}
    assert api_client.get(f"/api/v1/questions/{first['id']}").json() == first


def test_patch_options_to_duplicate_returns_409_and_rolls_back(api_client: TestClient) -> None:
    """PATCH options 改成另一题的内容 → 409，原题数据不变。"""
    first = make_question(
        api_client, question_form="choice", options=[{"key": "A", "content": "甲"}]
    )
    second = make_question(
        api_client, question_form="choice", options=[{"key": "A", "content": "乙"}]
    )
    response = api_client.patch(
        f"/api/v1/questions/{first['id']}", json={"options": [{"key": "A", "content": "乙"}]}
    )
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": second["id"]}
    assert api_client.get(f"/api/v1/questions/{first['id']}").json() == first


def test_patch_subject_to_duplicate_returns_409_and_rolls_back(api_client: TestClient) -> None:
    """PATCH subject 改成另一题的学科 → 409，原题数据不变。"""
    first = make_question(api_client, subject="math")
    second = make_question(api_client, subject="physics")
    response = api_client.patch(f"/api/v1/questions/{first['id']}", json={"subject": "physics"})
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": second["id"]}
    assert api_client.get(f"/api/v1/questions/{first['id']}").json() == first


def test_patch_question_form_to_duplicate_returns_409_and_rolls_back(
    api_client: TestClient,
) -> None:
    """PATCH question_form 改成另一题的作答形式 → 409，原题数据不变。"""
    first = make_question(api_client, question_form="solution")
    second = make_question(api_client, question_form="experiment")
    response = api_client.patch(
        f"/api/v1/questions/{first['id']}", json={"question_form": "experiment"}
    )
    error = _assert_error(response, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": second["id"]}
    assert api_client.get(f"/api/v1/questions/{first['id']}").json() == first


def test_patch_content_back_to_original_value_is_not_duplicate(api_client: TestClient) -> None:
    """PATCH 把内容改回原值（与自身 hash 相同）不报重复；再 PATCH 相同值仍 200。"""
    question = make_question(api_client)
    first_patch = _patch_question(api_client, question["id"], {"answer": "2"})
    assert first_patch["content_hash"] != question["content_hash"]
    second_patch = _patch_question(api_client, question["id"], {"answer": "测试答案 0"})
    assert second_patch["content_hash"] == question["content_hash"]
    assert second_patch["version"] == 3
    assert _ids(_list_questions(api_client, content_hash=question["content_hash"])) == [
        question["id"]
    ]
    third_patch = _patch_question(api_client, question["id"], {"answer": "测试答案 0"})
    assert third_patch["content_hash"] == question["content_hash"]
    assert third_patch["version"] == 4


def test_patch_after_duplicate_conflict_can_succeed_with_unique_content(
    api_client: TestClient,
) -> None:
    """冲突回滚后，再用唯一内容 PATCH 成功（version 从 1 直接到 2，无残留）。"""
    first = make_question(api_client)
    second = make_question(api_client, index=1)
    conflict = api_client.patch(
        f"/api/v1/questions/{first['id']}",
        json={"stem": second["stem"], "answer": second["answer"]},
    )
    _assert_error(conflict, 409, "QUESTION_DUPLICATE")
    updated = _patch_question(
        api_client,
        first["id"],
        {"stem": {"text": "独特题干", "latex": [], "figure_refs": []}, "answer": "独特答案"},
    )
    assert updated["version"] == 2
    assert updated["content_hash"] == _hash_from_response(updated)
    assert _ids(_list_questions(api_client, content_hash=updated["content_hash"])) == [first["id"]]


# ---------------------------------------------------------------------------
# E. 并发去重（确定性：Barrier 同步 + 超时保护）
# ---------------------------------------------------------------------------


def _join_threads(threads: list[threading.Thread], timeout: float = 30.0) -> None:
    """在超时内等待全部线程结束；仍有存活线程则判定失败。"""
    for thread in threads:
        thread.join(timeout=timeout)
    assert all(not thread.is_alive() for thread in threads), "并发线程未在超时内结束"


def _run_concurrent_posts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    db_name: str,
    payloads: list[dict[str, Any]],
) -> list[tuple[int, dict[str, Any]]]:
    """预热迁移后，多线程各用专属的 app/TestClient 并发 POST，返回 ``(状态码, JSON)`` 列表。

    所有 ``create_app()``/``TestClient`` 在主线程顺序创建（避免第三方库并发构建路由时的偶发
    警告）；每个线程只使用分配给自己的 client 发请求，Barrier 保证同时到达服务端。
    """
    from app.main import create_app

    _use_temp_db(monkeypatch, tmp_path / db_name)
    with TestClient(create_app()) as warmup:
        assert warmup.get("/api/v1/questions").status_code == 200
    barrier = threading.Barrier(len(payloads), timeout=10)
    results: list[tuple[int, dict[str, Any]]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in payloads]
        # 顺序预热每个 client 的首次请求（触发框架内部的懒构建），线程内只做并发 POST。
        for client in clients:
            assert client.get("/api/v1/questions").status_code == 200

        def worker(client: TestClient, payload: dict[str, Any]) -> None:
            try:
                barrier.wait()
                response = client.post("/api/v1/questions", json=payload)
                with lock:
                    results.append((response.status_code, response.json()))
            except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
                with lock:
                    errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(client, payload), daemon=True)
            for client, payload in zip(clients, payloads, strict=True)
        ]
        for thread in threads:
            thread.start()
        _join_threads(threads)
    assert errors == []
    return results


def test_concurrent_identical_create_yields_one_201_and_one_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """两线程并发 POST 相同内容：恰 1×201 + 1×409 QUESTION_DUPLICATE，无 500，库中仅 1 条。"""
    results = _run_concurrent_posts(
        tmp_path, monkeypatch, "concurrent-two.db", [_payload(0), _payload(0)]
    )
    statuses = sorted(status for status, _ in results)
    assert statuses == [201, 409]
    created = next(body for status, body in results if status == 201)
    conflict = next(body for status, body in results if status == 409)
    _assert_question_schema(created)
    error = _assert_error_body(conflict, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": created["id"]}
    from app.main import create_app

    with TestClient(create_app()) as verifier:
        listed = verifier.get("/api/v1/questions").json()
        assert [item["id"] for item in listed["items"]] == [created["id"]]
        assert listed["items"][0] == created


def test_concurrent_identical_create_four_threads_yields_one_201_and_three_409(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """四线程并发 POST 相同内容：恰 1×201 + 3×409，无 500，库中仅 1 条。"""
    results = _run_concurrent_posts(tmp_path, monkeypatch, "concurrent-four.db", [_payload(0)] * 4)
    statuses = sorted(status for status, _ in results)
    assert statuses == [201, 409, 409, 409]
    created = next(body for status, body in results if status == 201)
    for status, body in results:
        if status == 409:
            error = _assert_error_body(body, "QUESTION_DUPLICATE")
            assert error["details"] == {"existing_id": created["id"]}
    from app.main import create_app

    with TestClient(create_app()) as verifier:
        listed = verifier.get("/api/v1/questions").json()
        assert [item["id"] for item in listed["items"]] == [created["id"]]


def test_concurrent_distinct_create_all_succeed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """四线程并发 POST 不同内容：全部 201，得到 4 个不同 id 与 4 条记录。"""
    payloads = [_payload(index) for index in range(4)]
    results = _run_concurrent_posts(tmp_path, monkeypatch, "concurrent-distinct.db", payloads)
    assert [status for status, _ in results] == [201, 201, 201, 201]
    ids = {body["id"] for _, body in results}
    assert len(ids) == 4
    from app.main import create_app

    with TestClient(create_app()) as verifier:
        listed = verifier.get("/api/v1/questions").json()
        assert {item["id"] for item in listed["items"]} == ids


# ---------------------------------------------------------------------------
# F. 变式关系
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "variation_type", ["variant_a", "variant_b", "variant_c", "same_type", "same_method_hard"]
)
def test_create_variant_with_existing_parent(api_client: TestClient, variation_type: str) -> None:
    """父题存在时 5 种非 original 变式类型均可创建并原样保存。"""
    parent = make_question(api_client, index=0)
    variation = {
        "parent_id": parent["id"],
        "variation_type": variation_type,
        "change_note": "改动说明（测试数据）",
    }
    child = make_question(api_client, index=1, variation=variation)
    assert child["variation"] == variation
    assert child["content_hash"] == _hash_from_response(child)


def test_create_original_variation_without_parent_allowed(api_client: TestClient) -> None:
    """original + parent_id=null 合法。"""
    variation = {"parent_id": None, "variation_type": "original", "change_note": "原题"}
    question = make_question(api_client, variation=variation)
    assert question["variation"] == variation


@pytest.mark.parametrize(
    "partial",
    [
        {"variation_type": "original", "change_note": "仅给改动说明"},
        {"parent_id": None, "change_note": "仅给改动说明"},
        {"parent_id": None, "variation_type": "original"},
        {"change_note": "仅给改动说明"},
    ],
    ids=["missing_parent_id", "missing_variation_type", "missing_change_note", "only_change_note"],
)
def test_create_variation_missing_required_subfield_returns_422(
    api_client: TestClient, partial: dict[str, Any]
) -> None:
    """显式 variation 缺 parent_id/variation_type/change_note 任一子字段 → 422，不落库。"""
    response = api_client.post("/api/v1/questions", json=_payload(0, variation=partial))
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize("variation_type", ["same_type", "same_method_hard", "variant_a"])
def test_create_non_original_variation_without_parent_allowed(
    api_client: TestClient, variation_type: str
) -> None:
    """非 original 且 parent_id=null 允许（如无父题的同类型题）。"""
    variation = {"parent_id": None, "variation_type": variation_type, "change_note": "无父题"}
    question = make_question(api_client, variation=variation)
    assert question["variation"] == variation
    assert question["variation"]["parent_id"] is None


def test_create_original_with_parent_returns_422_invalid_variation(
    api_client: TestClient,
) -> None:
    """original 带非空 parent_id → 422 INVALID_VARIATION（details.field），不落库。"""
    parent = make_question(api_client, index=0)
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(
            1,
            variation={
                "parent_id": parent["id"],
                "variation_type": "original",
                "change_note": "原题带父",
            },
        ),
    )
    error = _assert_error(response, 422, "INVALID_VARIATION")
    assert error["details"] == {"field": "variation.parent_id"}
    assert error["message"] == "An original question cannot have a parent question"
    assert _ids(_list_questions(api_client)) == [parent["id"]]


def test_create_original_with_empty_string_parent_returns_422_invalid_variation(
    api_client: TestClient,
) -> None:
    """original 带 parent_id=""（非 null）→ 422 INVALID_VARIATION。"""
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(
            0, variation={"parent_id": "", "variation_type": "original", "change_note": "原题"}
        ),
    )
    error = _assert_error(response, 422, "INVALID_VARIATION")
    assert error["details"] == {"field": "variation.parent_id"}
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    "variation_type", ["variant_a", "variant_b", "variant_c", "same_type", "same_method_hard"]
)
def test_create_variant_with_missing_parent_returns_404(
    api_client: TestClient, variation_type: str
) -> None:
    """非 original 且 parent_id 指向不存在的题 → 404 QUESTION_NOT_FOUND（details.field）。"""
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(
            0,
            variation={
                "parent_id": "q_" + "f" * 32,
                "variation_type": variation_type,
                "change_note": "父题不存在",
            },
        ),
    )
    error = _assert_error(response, 404, "QUESTION_NOT_FOUND")
    assert error["details"] == {"field": "variation.parent_id"}
    assert error["message"] == "Question not found"
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_create_variant_with_empty_string_parent_returns_404(api_client: TestClient) -> None:
    """非 original 且 parent_id="" → 按不存在处理，404 QUESTION_NOT_FOUND。"""
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(
            0,
            variation={"parent_id": "", "variation_type": "variant_a", "change_note": "空父题 ID"},
        ),
    )
    error = _assert_error(response, 404, "QUESTION_NOT_FOUND")
    assert error["details"] == {"field": "variation.parent_id"}
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_create_variant_with_sql_injection_parent_returns_404(api_client: TestClient) -> None:
    """注入字符串作为 parent_id 按值绑定 → 404，不 500、不落库、表完好。"""
    response = api_client.post(
        "/api/v1/questions",
        json=_payload(
            0,
            variation={
                "parent_id": "q_x' OR '1'='1",
                "variation_type": "variant_a",
                "change_note": "注入测试",
            },
        ),
    )
    error = _assert_error(response, 404, "QUESTION_NOT_FOUND")
    assert error["details"] == {"field": "variation.parent_id"}
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}
    healthy = make_question(api_client, index=1)
    assert _ids(_list_questions(api_client)) == [healthy["id"]]


def test_patch_self_parent_returns_422_self_variation(api_client: TestClient) -> None:
    """PATCH 把 parent_id 设为自身 → 422 SELF_VARIATION，数据不变。"""
    question = make_question(api_client)
    response = api_client.patch(
        f"/api/v1/questions/{question['id']}",
        json={
            "variation": {
                "parent_id": question["id"],
                "variation_type": "variant_a",
                "change_note": "自引用",
            }
        },
    )
    error = _assert_error(response, 422, "SELF_VARIATION")
    assert error["details"] == {"field": "variation.parent_id"}
    assert error["message"] == "A question cannot be its own parent"
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


def test_patch_self_parent_with_original_type_returns_422_invalid_variation(
    api_client: TestClient,
) -> None:
    """original 优先：original + parent_id=自身 → 422 INVALID_VARIATION（非 SELF_VARIATION）。"""
    question = make_question(api_client)
    response = api_client.patch(
        f"/api/v1/questions/{question['id']}",
        json={
            "variation": {
                "parent_id": question["id"],
                "variation_type": "original",
                "change_note": "原题自引用",
            }
        },
    )
    error = _assert_error(response, 422, "INVALID_VARIATION")
    assert error["details"] == {"field": "variation.parent_id"}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


def test_patch_two_question_cycle_returns_422_variation_cycle(api_client: TestClient) -> None:
    """两题互相为父（A 挂到 B，B 已以 A 为父）→ 422 VARIATION_CYCLE，两题数据不变。"""
    first = make_question(api_client, index=0)
    second = make_question(
        api_client,
        index=1,
        variation={
            "parent_id": first["id"],
            "variation_type": "variant_a",
            "change_note": "B 以 A 为父",
        },
    )
    response = api_client.patch(
        f"/api/v1/questions/{first['id']}",
        json={
            "variation": {
                "parent_id": second["id"],
                "variation_type": "variant_b",
                "change_note": "A 挂到 B 成环",
            }
        },
    )
    error = _assert_error(response, 422, "VARIATION_CYCLE")
    assert error["details"] == {"field": "variation.parent_id"}
    assert error["message"] == "Parent assignment would create a cycle"
    assert api_client.get(f"/api/v1/questions/{first['id']}").json() == first
    assert api_client.get(f"/api/v1/questions/{second['id']}").json() == second
    assert _list_questions(api_client, parent_id=second["id"]) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _ids(_list_questions(api_client, parent_id=first["id"])) == [second["id"]]


def test_patch_three_level_cycle_returns_422_and_keeps_data(api_client: TestClient) -> None:
    """三级环：A←B←C，PATCH A.parent=C 或 B.parent=C → 422 VARIATION_CYCLE，数据不变。"""
    a = make_question(api_client, index=0)
    b = make_question(
        api_client,
        index=1,
        variation={
            "parent_id": a["id"],
            "variation_type": "variant_a",
            "change_note": "B 以 A 为父",
        },
    )
    c = make_question(
        api_client,
        index=2,
        variation={
            "parent_id": b["id"],
            "variation_type": "variant_b",
            "change_note": "C 以 B 为父",
        },
    )
    response_a = api_client.patch(
        f"/api/v1/questions/{a['id']}",
        json={
            "variation": {
                "parent_id": c["id"],
                "variation_type": "variant_c",
                "change_note": "A 挂到 C 成环",
            }
        },
    )
    error_a = _assert_error(response_a, 422, "VARIATION_CYCLE")
    assert error_a["details"] == {"field": "variation.parent_id"}
    assert api_client.get(f"/api/v1/questions/{a['id']}").json() == a
    response_b = api_client.patch(
        f"/api/v1/questions/{b['id']}",
        json={
            "variation": {
                "parent_id": c["id"],
                "variation_type": "variant_b",
                "change_note": "B 挂到 C 成环",
            }
        },
    )
    error_b = _assert_error(response_b, 422, "VARIATION_CYCLE")
    assert error_b["details"] == {"field": "variation.parent_id"}
    assert api_client.get(f"/api/v1/questions/{b['id']}").json() == b
    assert api_client.get(f"/api/v1/questions/{c['id']}").json() == c
    assert _ids(_list_questions(api_client, parent_id=b["id"])) == [c["id"]]
    assert _ids(_list_questions(api_client, parent_id=a["id"])) == [b["id"]]


def test_patch_parent_to_grandparent_is_allowed(api_client: TestClient) -> None:
    """把子题改挂到祖父节点（缩短链、不成环）→ 200，version 自增。"""
    a = make_question(api_client, index=0)
    b = make_question(
        api_client,
        index=1,
        variation={
            "parent_id": a["id"],
            "variation_type": "variant_a",
            "change_note": "B 以 A 为父",
        },
    )
    c = make_question(
        api_client,
        index=2,
        variation={
            "parent_id": b["id"],
            "variation_type": "variant_b",
            "change_note": "C 以 B 为父",
        },
    )
    updated = _patch_question(
        api_client,
        c["id"],
        {
            "variation": {
                "parent_id": a["id"],
                "variation_type": "variant_c",
                "change_note": "C 改挂祖父 A",
            }
        },
    )
    assert updated["variation"] == {
        "parent_id": a["id"],
        "variation_type": "variant_c",
        "change_note": "C 改挂祖父 A",
    }
    assert updated["version"] == 2
    assert _ids(_list_questions(api_client, parent_id=a["id"])) == sorted([b["id"], c["id"]])
    assert _list_questions(api_client, parent_id=b["id"]) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_patch_variant_to_another_parent(api_client: TestClient) -> None:
    """PATCH 把子题 variation 改为另一父题成功；原父题不再命中、可删除。"""
    parent_one = make_question(api_client, index=0)
    parent_two = make_question(api_client, index=1)
    child = make_question(
        api_client,
        index=2,
        variation={
            "parent_id": parent_one["id"],
            "variation_type": "variant_a",
            "change_note": "先挂 P1",
        },
    )
    updated = _patch_question(
        api_client,
        child["id"],
        {
            "variation": {
                "parent_id": parent_two["id"],
                "variation_type": "same_type",
                "change_note": "改挂 P2",
            }
        },
    )
    assert updated["variation"] == {
        "parent_id": parent_two["id"],
        "variation_type": "same_type",
        "change_note": "改挂 P2",
    }
    assert updated["version"] == 2
    assert _list_questions(api_client, parent_id=parent_one["id"]) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _ids(_list_questions(api_client, parent_id=parent_two["id"])) == [child["id"]]
    assert api_client.delete(f"/api/v1/questions/{parent_one['id']}").status_code == 204
    _assert_error(
        api_client.delete(f"/api/v1/questions/{parent_two['id']}"), 409, "QUESTION_HAS_VARIANTS"
    )


def test_patch_variation_null_clears_relation(api_client: TestClient) -> None:
    """PATCH {"variation": null} 清除变式关系：不再命中 parent_id/variation_type 过滤，父题可删。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "子题"},
    )
    cleared = _patch_question(api_client, child["id"], {"variation": None})
    assert cleared["variation"] is None
    assert cleared["content_hash"] == child["content_hash"]
    assert cleared["version"] == 2
    assert cleared["updated_at"] >= child["updated_at"]
    assert _list_questions(api_client, parent_id=parent["id"]) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _list_questions(api_client, variation_type="variant_a") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert api_client.delete(f"/api/v1/questions/{parent['id']}").status_code == 204
    assert api_client.get(f"/api/v1/questions/{child['id']}").json() == cleared


def test_list_by_parent_id_returns_direct_children_only(api_client: TestClient) -> None:
    """GET /questions?parent_id=<父> 只返回直接子题（不含父题自身与孙题），按 id 升序。"""
    root = make_question(api_client, index=0)
    child_a = make_question(
        api_client,
        index=1,
        variation={"parent_id": root["id"], "variation_type": "variant_a", "change_note": "子题 A"},
    )
    child_b = make_question(
        api_client,
        index=2,
        variation={"parent_id": root["id"], "variation_type": "same_type", "change_note": "子题 B"},
    )
    grandchild = make_question(
        api_client,
        index=3,
        variation={
            "parent_id": child_a["id"],
            "variation_type": "variant_b",
            "change_note": "孙题",
        },
    )
    payload = _list_questions(api_client, parent_id=root["id"])
    assert _ids(payload) == sorted([child_a["id"], child_b["id"]])
    assert payload["next_cursor"] is None
    assert grandchild["id"] not in _ids(payload)
    assert root["id"] not in _ids(payload)
    assert _ids(_list_questions(api_client, parent_id=child_a["id"])) == [grandchild["id"]]
    assert _list_questions(api_client, parent_id="q_" + "0" * 32) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_by_variation_type_and_combined_parent_filter(api_client: TestClient) -> None:
    """variation_type 单用与 parent_id+variation_type 组合过滤；variation=null 不被命中。"""
    root = make_question(
        api_client,
        index=0,
        variation={"parent_id": None, "variation_type": "original", "change_note": "原题"},
    )
    variant_a = make_question(
        api_client,
        index=1,
        variation={"parent_id": root["id"], "variation_type": "variant_a", "change_note": "A"},
    )
    variant_b = make_question(
        api_client,
        index=2,
        variation={"parent_id": root["id"], "variation_type": "variant_b", "change_note": "B"},
    )
    plain = make_question(api_client, index=3)
    assert _ids(_list_questions(api_client, variation_type="variant_a")) == [variant_a["id"]]
    assert _ids(_list_questions(api_client, variation_type="original")) == [root["id"]]
    assert _list_questions(api_client, variation_type="same_method_hard") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    combo = _list_questions(api_client, parent_id=root["id"], variation_type="variant_b")
    assert _ids(combo) == [variant_b["id"]]
    assert (
        _list_questions(api_client, parent_id=root["id"], variation_type="variant_a")["items"][0][
            "id"
        ]
        == variant_a["id"]
    )
    assert plain["id"] not in _ids(_list_questions(api_client, variation_type="original"))
    assert _list_questions(api_client, parent_id=root["id"], variation_type="original") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_delete_parent_with_variants_returns_409_and_keeps_both(api_client: TestClient) -> None:
    """有子题引用的父题 DELETE → 409 QUESTION_HAS_VARIANTS（details={}），父题与子题都在。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "子题"},
    )
    response = api_client.delete(f"/api/v1/questions/{parent['id']}")
    error = _assert_error(response, 409, "QUESTION_HAS_VARIANTS")
    assert error["details"] == {}
    assert error["message"] == "Question has variants and cannot be deleted"
    assert api_client.get(f"/api/v1/questions/{parent['id']}").json() == parent
    assert api_client.get(f"/api/v1/questions/{child['id']}").json() == child
    assert len(_list_questions(api_client)["items"]) == 2


def test_delete_parent_after_children_removed_returns_204(api_client: TestClient) -> None:
    """多个子题：删一个后父题仍 409；全部删完后父题 204 无 body。"""
    parent = make_question(api_client, index=0)
    child_a = make_question(
        api_client,
        index=1,
        variation={
            "parent_id": parent["id"],
            "variation_type": "variant_a",
            "change_note": "子题 A",
        },
    )
    child_b = make_question(
        api_client,
        index=2,
        variation={
            "parent_id": parent["id"],
            "variation_type": "variant_b",
            "change_note": "子题 B",
        },
    )
    removed_a = api_client.delete(f"/api/v1/questions/{child_a['id']}")
    assert removed_a.status_code == 204
    assert removed_a.content == b""
    _assert_error(
        api_client.delete(f"/api/v1/questions/{parent['id']}"), 409, "QUESTION_HAS_VARIANTS"
    )
    assert api_client.delete(f"/api/v1/questions/{child_b['id']}").status_code == 204
    removed_parent = api_client.delete(f"/api/v1/questions/{parent['id']}")
    assert removed_parent.status_code == 204
    assert removed_parent.content == b""
    _assert_error(api_client.get(f"/api/v1/questions/{parent['id']}"), 404, "QUESTION_NOT_FOUND")
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}
    assert _list_questions(api_client, parent_id=parent["id"]) == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_delete_grandchild_keeps_parent_protection_intact(api_client: TestClient) -> None:
    """三层链：删孙题后中层仍被引用保护，先删中层才能删根题。"""
    root = make_question(api_client, index=0)
    mid = make_question(
        api_client,
        index=1,
        variation={"parent_id": root["id"], "variation_type": "variant_a", "change_note": "中层"},
    )
    leaf = make_question(
        api_client,
        index=2,
        variation={"parent_id": mid["id"], "variation_type": "variant_b", "change_note": "叶题"},
    )
    assert api_client.delete(f"/api/v1/questions/{leaf['id']}").status_code == 204
    _assert_error(
        api_client.delete(f"/api/v1/questions/{root['id']}"), 409, "QUESTION_HAS_VARIANTS"
    )
    assert api_client.delete(f"/api/v1/questions/{mid['id']}").status_code == 204
    assert api_client.delete(f"/api/v1/questions/{root['id']}").status_code == 204
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_delete_unrelated_question_does_not_affect_parent_or_children(
    api_client: TestClient,
) -> None:
    """删除无关题不影响父题与子题。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "子题"},
    )
    unrelated = make_question(api_client, index=2)
    assert api_client.delete(f"/api/v1/questions/{unrelated['id']}").status_code == 204
    assert api_client.get(f"/api/v1/questions/{parent['id']}").json() == parent
    assert api_client.get(f"/api/v1/questions/{child['id']}").json() == child
    _assert_error(
        api_client.delete(f"/api/v1/questions/{parent['id']}"), 409, "QUESTION_HAS_VARIANTS"
    )


def test_patch_parent_variation_null_does_not_affect_its_children(api_client: TestClient) -> None:
    """中层题清除自己的 variation 后，仍作为叶题的父题受保护；原根题已无子题可删。"""
    root = make_question(api_client, index=0)
    mid = make_question(
        api_client,
        index=1,
        variation={"parent_id": root["id"], "variation_type": "variant_a", "change_note": "中层"},
    )
    leaf = make_question(
        api_client,
        index=2,
        variation={"parent_id": mid["id"], "variation_type": "variant_b", "change_note": "叶题"},
    )
    cleared_mid = _patch_question(api_client, mid["id"], {"variation": None})
    assert cleared_mid["variation"] is None
    leaf_after = api_client.get(f"/api/v1/questions/{leaf['id']}").json()
    assert leaf_after["variation"]["parent_id"] == mid["id"]
    _assert_error(api_client.delete(f"/api/v1/questions/{mid['id']}"), 409, "QUESTION_HAS_VARIANTS")
    assert api_client.delete(f"/api/v1/questions/{root['id']}").status_code == 204


def test_patch_other_field_keeps_existing_variation(api_client: TestClient) -> None:
    """PATCH 非 variation 字段：已有变式关系原样保留，不触发变式错误、hash 不变。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "子题"},
    )
    updated = _patch_question(api_client, child["id"], {"difficulty": "extension"})
    assert updated["variation"] == child["variation"]
    assert updated["content_hash"] == child["content_hash"]
    assert updated["version"] == 2


def test_patch_variation_type_change_with_same_parent_allowed(api_client: TestClient) -> None:
    """PATCH 只改变式类型、父题不变 → 200。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "A"},
    )
    updated = _patch_question(
        api_client,
        child["id"],
        {
            "variation": {
                "parent_id": parent["id"],
                "variation_type": "same_method_hard",
                "change_note": "改成同方法难题",
            }
        },
    )
    assert updated["variation"] == {
        "parent_id": parent["id"],
        "variation_type": "same_method_hard",
        "change_note": "改成同方法难题",
    }
    assert updated["version"] == 2
    assert _ids(_list_questions(api_client, variation_type="same_method_hard")) == [child["id"]]
    assert _list_questions(api_client, variation_type="variant_a") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_patch_original_with_parent_returns_422_invalid_variation(api_client: TestClient) -> None:
    """PATCH 把带父题的变式改成 original 且仍带 parent_id → 422 INVALID_VARIATION，数据不变。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "子题"},
    )
    response = api_client.patch(
        f"/api/v1/questions/{child['id']}",
        json={
            "variation": {
                "parent_id": parent["id"],
                "variation_type": "original",
                "change_note": "改成原题但带父",
            }
        },
    )
    error = _assert_error(response, 422, "INVALID_VARIATION")
    assert error["details"] == {"field": "variation.parent_id"}
    assert api_client.get(f"/api/v1/questions/{child['id']}").json() == child
    assert _ids(_list_questions(api_client, parent_id=parent["id"])) == [child["id"]]


def test_patch_original_with_null_parent_becomes_original(api_client: TestClient) -> None:
    """PATCH 变式为 original 且 parent_id=null → 200，原父题不再被引用可删。"""
    parent = make_question(api_client, index=0)
    child = make_question(
        api_client,
        index=1,
        variation={"parent_id": parent["id"], "variation_type": "variant_a", "change_note": "子题"},
    )
    updated = _patch_question(
        api_client,
        child["id"],
        {
            "variation": {
                "parent_id": None,
                "variation_type": "original",
                "change_note": "独立成原题",
            }
        },
    )
    assert updated["variation"] == {
        "parent_id": None,
        "variation_type": "original",
        "change_note": "独立成原题",
    }
    assert _ids(_list_questions(api_client, variation_type="original")) == [child["id"]]
    assert api_client.delete(f"/api/v1/questions/{parent['id']}").status_code == 204
    assert api_client.get(f"/api/v1/questions/{child['id']}").json() == updated


# ---------------------------------------------------------------------------
# G. PATCH 逐字段 / 显式 null / 版本自增
# ---------------------------------------------------------------------------


_PATCH_FIELD_CASES: list[tuple[str, dict[str, Any]]] = [
    ("subject", {"subject": "physics"}),
    ("question_form", {"question_form": "experiment"}),
    (
        "stem",
        {"stem": {"text": "更新后的题干", "latex": ["x^2"], "figure_refs": ["fig_new"]}},
    ),
    (
        "options",
        {"options": [{"key": "A", "content": "更新选项 A"}, {"key": "B", "content": "更新选项 B"}]},
    ),
    ("answer", {"answer": "更新后的答案"}),
    (
        "analysis",
        {
            "analysis": {
                "steps": [{"index": 1, "content": "新步骤", "basis": "新依据"}],
                "note": "新备注",
            }
        },
    ),
    (
        "rubric",
        {
            "rubric": {
                "rubric_id": "rub_new",
                "total_points": 8,
                "scoring_points": [_scoring_point(id="sp_new", points=8.0)],
            }
        },
    ),
    ("knowledge_points", {"knowledge_points": ["kn_new_1", "kn_new_2"]}),
    ("question_types", {"question_types": ["qt_new"]}),
    ("thinking_methods", {"thinking_methods": ["tm_new"]}),
    ("literacies", {"literacies": ["新素养"]}),
    ("difficulty", {"difficulty": "gaokao_final"}),
    ("sources", {"sources": ["src_new"]}),
    (
        "variation",
        {
            "variation": {
                "parent_id": None,
                "variation_type": "same_type",
                "change_note": "更新为同类型题",
            }
        },
    ),
    (
        "ai_info",
        {
            "ai_info": {
                "generated": True,
                "model": "REPLACE_ME",
                "prompt_version": "v2",
                "generated_at": "2026-12-29T09:30:00+08:00",
                "validated": False,
                "notes": "更新后的 AI 信息",
            }
        },
    ),
    ("ownership", {"ownership": "personal"}),
    ("owner_account_id", {"owner_account_id": "acc_new"}),
    ("original_image_refs", {"original_image_refs": ["img_new"]}),
]


@pytest.mark.parametrize(
    ("field", "patch"), _PATCH_FIELD_CASES, ids=[case[0] for case in _PATCH_FIELD_CASES]
)
def test_patch_single_field_updates_only_that_field(
    api_client: TestClient, field: str, patch: dict[str, Any]
) -> None:
    """逐字段 PATCH：仅该字段变为新值，其余字段不变；哈希输入字段重算 hash，其余 hash 不变。"""
    original = make_question(api_client, **_patch_base_payload())
    updated = _patch_question(api_client, original["id"], patch)
    for key in QUESTION_FIELDS:
        if key in {"version", "updated_at"}:
            continue
        if key == "content_hash":
            if field in QUESTION_HASH_FIELDS:
                assert updated[key] != original[key]
                assert updated[key] == _hash_from_response(updated)
            else:
                assert updated[key] == original[key]
            continue
        if key != field:
            assert updated[key] == original[key], key
    if field == "ai_info":
        assert updated["ai_info"] == {
            **patch["ai_info"],
            "generated_at": "2026-12-29T01:30:00.000+00:00",
        }
    else:
        assert updated[field] == patch[field]
    assert updated["version"] == 2
    assert updated["created_at"] == original["created_at"]
    assert updated["updated_at"] >= original["updated_at"]
    assert api_client.get(f"/api/v1/questions/{original['id']}").json() == updated


@pytest.mark.parametrize(
    "status",
    [
        "draft",
        "pending_review",
        "approved",
        "approved_with_changes",
        "rejected",
        "archived",
        "published",
        None,
    ],
)
def test_patch_status_is_rejected_with_422_and_row_unchanged(
    api_client: TestClient, status: Any
) -> None:
    """PATCH 不再接受 ``status``（合法枚举值/非法值/null 均 422），状态与版本不变、不落库。"""
    question = make_question(api_client)
    assert question["status"] == "draft"
    assert question["version"] == 1
    response = api_client.patch(f"/api/v1/questions/{question['id']}", json={"status": status})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


def test_patch_status_mixed_with_valid_fields_is_rejected_atomically(
    api_client: TestClient,
) -> None:
    """合法字段与 ``status`` 混传：整个请求 422，合法字段也不落库（状态/版本/哈希不变）。"""
    question = make_question(api_client)
    response = api_client.patch(
        f"/api/v1/questions/{question['id']}",
        json={"answer": "不应写入的答案", "difficulty": "extension", "status": "approved"},
    )
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


@pytest.mark.parametrize(
    "status",
    ["draft", "pending_review", "approved", "approved_with_changes", "rejected", "archived"],
)
def test_list_status_filter_accepts_each_review_enum_value(
    api_client: TestClient, status: str
) -> None:
    """列表的 ``status`` 过滤仍接受全部 6 个审核枚举值（状态由测试夹具直接置库）。"""
    target = make_question(api_client, index=0)
    other = make_question(api_client, index=1)
    _set_question_status(api_client, target["id"], status)
    # 另一题置为不同的审核状态，确保过滤结果只命中目标题
    _set_question_status(
        api_client, other["id"], "archived" if status != "archived" else "rejected"
    )
    listed = _list_questions(api_client, status=status)
    assert _ids(listed) == [target["id"]]
    assert listed["items"][0]["status"] == status


def test_patch_mixed_hash_and_non_hash_fields_in_one_request(api_client: TestClient) -> None:
    """同一 PATCH 混合哈希输入与非哈希字段：全部生效，hash 重算，version 仅 +1。"""
    question = make_question(api_client)
    updated = _patch_question(
        api_client,
        question["id"],
        {"answer": "混合更新答案", "difficulty": "extension", "knowledge_points": ["kp_mix"]},
    )
    assert updated["answer"] == "混合更新答案"
    assert updated["difficulty"] == "extension"
    assert updated["knowledge_points"] == ["kp_mix"]
    assert updated["content_hash"] != question["content_hash"]
    assert updated["content_hash"] == _hash_from_response(updated)
    assert updated["version"] == 2
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == updated


def test_patch_can_clear_list_fields_and_subobjects_to_empty(api_client: TestClient) -> None:
    """PATCH 可把列表字段清空为 []、analysis/rubric 清空为默认子字段；options 属哈希输入。"""
    original = make_question(api_client, **_patch_base_payload())
    updated = _patch_question(
        api_client,
        original["id"],
        {
            "options": [],
            "knowledge_points": [],
            "sources": [],
            "original_image_refs": [],
            "analysis": {"steps": [], "note": None},
            "rubric": {"rubric_id": None, "total_points": None, "scoring_points": []},
        },
    )
    assert updated["options"] == []
    assert updated["knowledge_points"] == []
    assert updated["sources"] == []
    assert updated["original_image_refs"] == []
    assert updated["analysis"] == {"steps": [], "note": None}
    assert updated["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}
    assert updated["content_hash"] != original["content_hash"]
    assert updated["content_hash"] == _hash_from_response(updated)
    assert updated["version"] == 2


def test_patch_analysis_replaces_whole_object(api_client: TestClient) -> None:
    """PATCH analysis 为整体替换（显式 note=null 覆盖旧 note，不保留旧值）。"""
    original = make_question(
        api_client,
        analysis={"steps": [_step(content="旧步骤", basis="旧依据")], "note": "旧备注"},
    )
    updated = _patch_question(
        api_client,
        original["id"],
        {"analysis": {"steps": [{"index": 1, "content": "新步骤", "basis": None}], "note": None}},
    )
    assert updated["analysis"] == {
        "steps": [{"index": 1, "content": "新步骤", "basis": None}],
        "note": None,
    }


def test_patch_rubric_replaces_whole_object(api_client: TestClient) -> None:
    """PATCH rubric 为整体替换（显式 rubric_id/total_points=null、scoring_points=[] 覆盖旧值）。"""
    original = make_question(
        api_client,
        rubric={
            "rubric_id": "rub_old",
            "total_points": 10.0,
            "scoring_points": [_scoring_point(id="sp_old")],
        },
    )
    updated = _patch_question(
        api_client,
        original["id"],
        {"rubric": {"rubric_id": None, "total_points": None, "scoring_points": []}},
    )
    assert updated["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}


def test_patch_ai_info_normalizes_generated_at_to_utc(api_client: TestClient) -> None:
    """PATCH ai_info：generated_at 带 +08:00 转成 UTC 毫秒串，其余五个子字段原样。"""
    question = make_question(api_client)
    updated = _patch_question(api_client, question["id"], {"ai_info": dict(_AI_INFO)})
    assert updated["ai_info"] == {
        "generated": True,
        "model": "REPLACE_ME",
        "prompt_version": "v1",
        "generated_at": "2026-12-29T00:00:00.000+00:00",
        "validated": True,
        "notes": "测试备注（AI 信息占位）",
    }
    assert updated["content_hash"] == question["content_hash"]
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == updated


def test_patch_null_owner_account_id_clears_value(api_client: TestClient) -> None:
    """PATCH {"owner_account_id": null} 清空归属账号，ownership 不变、hash 不变。"""
    question = make_question(api_client, ownership="personal", owner_account_id="acc_1")
    updated = _patch_question(api_client, question["id"], {"owner_account_id": None})
    assert updated["owner_account_id"] is None
    assert updated["ownership"] == "personal"
    assert updated["content_hash"] == question["content_hash"]
    assert updated["version"] == 2
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == updated


def test_patch_null_variation_and_owner_together_allowed(api_client: TestClient) -> None:
    """同时显式清空两个可空字段（variation 与 owner_account_id）→ 200。"""
    question = make_question(
        api_client,
        ownership="personal",
        owner_account_id="acc_1",
        variation={"parent_id": None, "variation_type": "original", "change_note": "原题"},
    )
    updated = _patch_question(
        api_client, question["id"], {"variation": None, "owner_account_id": None}
    )
    assert updated["variation"] is None
    assert updated["owner_account_id"] is None
    assert updated["version"] == 2


_NON_NULLABLE_UPDATE_FIELDS: list[str] = [
    field
    for field in QUESTION_UPDATABLE_COLUMNS
    if field not in {"variation", "owner_account_id", "status"}
]


def test_non_nullable_update_field_list_is_the_expected_16() -> None:
    """PATCH 模型不可空字段共 16 个。

    仓储 19 个可更新列去掉可空的 ``variation``/``owner_account_id`` 与只能经把关台流转的
    ``status``。
    """
    assert len(QUESTION_UPDATABLE_COLUMNS) == 19
    assert len(_NON_NULLABLE_UPDATE_FIELDS) == 16
    assert set(_NON_NULLABLE_UPDATE_FIELDS) | {
        "variation",
        "owner_account_id",
        "status",
    } == set(QUESTION_UPDATABLE_COLUMNS)


@pytest.mark.parametrize("field", _NON_NULLABLE_UPDATE_FIELDS)
def test_patch_explicit_null_for_non_nullable_field_returns_422(
    api_client: TestClient, field: str
) -> None:
    """16 个不可空字段显式 null → 422 VALIDATION_ERROR，题目数据不变。"""
    question = make_question(api_client, ownership="personal", owner_account_id="acc_1")
    response = api_client.patch(f"/api/v1/questions/{question['id']}", json={field: None})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "q_" + "0" * 32),
        ("content_hash", "0" * 64),
        ("status", "approved"),
        ("status", None),
        ("version", 2),
        ("created_at", "2026-12-29T00:00:00.000+00:00"),
        ("updated_at", "2026-12-29T00:00:00.000+00:00"),
        ("bogus", "x"),
    ],
    ids=[
        "id",
        "content_hash",
        "status-approved",
        "status-null",
        "version",
        "created_at",
        "updated_at",
        "unknown",
    ],
)
def test_patch_rejects_server_managed_or_unknown_fields(
    api_client: TestClient, field: str, value: Any
) -> None:
    """PATCH 不允许服务端管理字段（含 ``status``）或未知字段 → 422，数据不变。"""
    question = make_question(api_client)
    response = api_client.patch(f"/api/v1/questions/{question['id']}", json={field: value})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("answer", ""),
        ("difficulty", "hard"),
        ("status", "published"),
        ("subject", "astronomy"),
        ("question_form", "essay"),
        ("ownership", "public"),
        ("knowledge_points", [""]),
        ("sources", ["", "src_1"]),
        ("owner_account_id", ""),
        ("stem", {"text": "", "latex": [], "figure_refs": []}),
        ("stem", {"latex": [], "figure_refs": []}),
        ("stem", {"text": "新题干", "figure_refs": []}),
        ("stem", {"text": "新题干", "latex": []}),
        ("analysis", {"steps": []}),
        ("analysis", {"note": None}),
        ("analysis", {"steps": [{"index": 1, "content": "步骤"}], "note": None}),
        ("rubric", {"total_points": None, "scoring_points": []}),
        ("rubric", {"rubric_id": None, "scoring_points": []}),
        ("rubric", {"rubric_id": None, "total_points": None}),
        ("variation", {"variation_type": "variant_a", "change_note": "x"}),
        ("variation", {"parent_id": None, "change_note": "x"}),
        ("variation", {"parent_id": None, "variation_type": "original"}),
        ("ai_info", {"generated": True}),
        ("ai_info", _without(_AI_INFO, "notes")),
        ("ai_info", _without(_AI_INFO, "generated")),
        (
            "ai_info",
            {
                "generated": False,
                "model": None,
                "prompt_version": None,
                "generated_at": None,
                "validated": None,
            },
        ),
        ("ai_info", {**_AI_INFO, "generated_at": "2026-12-29T08:00:00"}),
        (
            "variation",
            {"parent_id": None, "variation_type": "variant_a", "change_note": "x", "extra": 1},
        ),
        ("variation", {"parent_id": None, "variation_type": "original", "change_note": ""}),
        ("options", [{"key": "A"}]),
    ],
    ids=[
        "empty_answer",
        "invalid_difficulty",
        "status_unknown_field",
        "invalid_subject",
        "invalid_question_form",
        "invalid_ownership",
        "empty_knowledge_point",
        "empty_source_item",
        "empty_owner_account_id",
        "empty_stem_text",
        "stem_missing_text",
        "stem_missing_latex",
        "stem_missing_figure_refs",
        "analysis_missing_note",
        "analysis_missing_steps",
        "analysis_step_missing_basis",
        "rubric_missing_rubric_id",
        "rubric_missing_total_points",
        "rubric_missing_scoring_points",
        "variation_missing_parent_id",
        "variation_missing_variation_type",
        "variation_missing_change_note",
        "ai_info_missing_subfields",
        "ai_info_missing_notes",
        "ai_info_missing_generated",
        "ai_info_missing_notes_with_explicit_nulls",
        "ai_info_naive_generated_at",
        "variation_extra_field",
        "variation_empty_change_note",
        "option_missing_content",
    ],
)
def test_patch_invalid_values_return_422_and_keep_data(
    api_client: TestClient, field: str, value: Any
) -> None:
    """PATCH 非法字段值 → 422 VALIDATION_ERROR，原题数据不变。"""
    question = make_question(api_client)
    response = api_client.patch(f"/api/v1/questions/{question['id']}", json={field: value})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


@pytest.mark.parametrize("body", [[], "text", 123], ids=["list", "string", "number"])
def test_patch_rejects_non_object_json_body(api_client: TestClient, body: Any) -> None:
    """PATCH 请求体不是 JSON 对象 → 422，数据不变。"""
    question = make_question(api_client)
    response = api_client.patch(f"/api/v1/questions/{question['id']}", json=body)
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


def test_patch_empty_object_returns_400_empty_update(api_client: TestClient) -> None:
    """空 {} → 400 EMPTY_UPDATE（统一错误格式），数据不变。"""
    question = make_question(api_client)
    response = api_client.patch(f"/api/v1/questions/{question['id']}", json={})
    error = _assert_error(response, 400, "EMPTY_UPDATE")
    assert error["details"] == {}
    assert error["message"] == "At least one updatable field must be provided"
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question


def test_get_patch_delete_missing_question_return_404(api_client: TestClient) -> None:
    """不存在题目的 GET/PATCH/DELETE → 404 QUESTION_NOT_FOUND（details={}，固定英文短句）。"""
    missing = "q_" + "a" * 32
    get_response = api_client.get(f"/api/v1/questions/{missing}")
    get_error = _assert_error(get_response, 404, "QUESTION_NOT_FOUND")
    assert get_error["details"] == {}
    assert get_error["message"] == "Question not found"
    patch_response = api_client.patch(f"/api/v1/questions/{missing}", json={"difficulty": "medium"})
    patch_error = _assert_error(patch_response, 404, "QUESTION_NOT_FOUND")
    assert patch_error["details"] == {}
    delete_response = api_client.delete(f"/api/v1/questions/{missing}")
    delete_error = _assert_error(delete_response, 404, "QUESTION_NOT_FOUND")
    assert delete_error["details"] == {}
    empty_patch = api_client.patch(f"/api/v1/questions/{missing}", json={})
    _assert_error(empty_patch, 404, "QUESTION_NOT_FOUND")
    # status 已从 PATCH 模型移除：即使目标不存在也先在模型层 422（不落库、不泄露存在性）
    for status_patch in ({"status": "approved"}, {"status": None}):
        rejected = api_client.patch(f"/api/v1/questions/{missing}", json=status_patch)
        error = _assert_error(rejected, 422, "VALIDATION_ERROR")
        assert error["details"] == {}


def test_patch_increments_version_and_refreshes_updated_at(api_client: TestClient) -> None:
    """连续 PATCH：version 1→2→3，updated_at 刷新且严格递增，created_at 不变。"""
    question = make_question(api_client)
    assert question["version"] == 1
    time.sleep(0.02)
    second = _patch_question(api_client, question["id"], {"difficulty": "medium"})
    assert second["version"] == 2
    assert second["updated_at"] > question["updated_at"]
    assert second["created_at"] == question["created_at"]
    time.sleep(0.02)
    third = _patch_question(api_client, question["id"], {"literacies": ["科学思维"]})
    assert third["version"] == 3
    assert third["updated_at"] > second["updated_at"]
    assert third["created_at"] == question["created_at"]
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == third
    listed = _list_questions(api_client)
    assert listed["items"] == [third]


# ---------------------------------------------------------------------------
# H. 列表过滤与分页
# ---------------------------------------------------------------------------


def test_list_empty_returns_empty_items_and_null_cursor(api_client: TestClient) -> None:
    """空库列表 → {"items": [], "next_cursor": null}。"""
    response = api_client.get("/api/v1/questions")
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}


def test_list_default_limit_is_50(api_client: TestClient) -> None:
    """默认 limit=50：52 题首屏 50 条 + next_cursor，第二页 2 条 + next_cursor=null。"""
    created_ids: list[str] = []
    for index in range(52):
        response = api_client.post("/api/v1/questions", json=_payload(index))
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])
    expected = sorted(created_ids)
    first = _list_questions(api_client)
    assert len(first["items"]) == 50
    assert first["next_cursor"] == first["items"][-1]["id"]
    assert _ids(first) == expected[:50]
    second = _list_questions(api_client, cursor=first["next_cursor"])
    assert _ids(second) == expected[50:]
    assert len(second["items"]) == 2
    assert second["next_cursor"] is None


def test_list_filters_by_subject(api_client: TestClient) -> None:
    """subject 单字段过滤：只返回该学科的题。"""
    math_q = make_question(api_client, index=0, subject="math")
    physics_q = make_question(api_client, index=1, subject="physics")
    other_q = make_question(api_client, index=2, subject="other")
    assert _ids(_list_questions(api_client, subject="math")) == [math_q["id"]]
    assert _ids(_list_questions(api_client, subject="physics")) == [physics_q["id"]]
    assert _ids(_list_questions(api_client, subject="other")) == [other_q["id"]]
    assert _list_questions(api_client, subject="chemistry") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_filters_by_question_form(api_client: TestClient) -> None:
    """question_form 单字段过滤。"""
    choice_q = make_question(api_client, index=0, question_form="choice")
    fill_q = make_question(api_client, index=1, question_form="fill_blank")
    experiment_q = make_question(api_client, index=2, question_form="experiment")
    assert _ids(_list_questions(api_client, question_form="choice")) == [choice_q["id"]]
    assert _ids(_list_questions(api_client, question_form="fill_blank")) == [fill_q["id"]]
    assert _ids(_list_questions(api_client, question_form="experiment")) == [experiment_q["id"]]
    assert _list_questions(api_client, question_form="solution") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_filters_by_difficulty(api_client: TestClient) -> None:
    """difficulty 单字段过滤。"""
    basic_q = make_question(api_client, index=0, difficulty="basic")
    medium_q = make_question(api_client, index=1, difficulty="medium")
    extension_q = make_question(api_client, index=2, difficulty="extension")
    assert _ids(_list_questions(api_client, difficulty="basic")) == [basic_q["id"]]
    assert _ids(_list_questions(api_client, difficulty="medium")) == [medium_q["id"]]
    assert _ids(_list_questions(api_client, difficulty="extension")) == [extension_q["id"]]
    assert _list_questions(api_client, difficulty="gaokao_final") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_filters_by_status_and_ownership(api_client: TestClient) -> None:
    """status/ownership 单用与组合过滤（status 由测试夹具直接置库，ownership 经 PATCH 设置）。"""
    draft_q = make_question(api_client, index=0)
    approved_q = make_question(api_client, index=1)
    archived_q = make_question(api_client, index=2)
    _set_question_status(api_client, approved_q["id"], "approved")
    _set_question_status(api_client, archived_q["id"], "archived")
    _patch_question(api_client, approved_q["id"], {"ownership": "global"})
    _patch_question(
        api_client,
        archived_q["id"],
        {"ownership": "personal", "owner_account_id": "acc_9"},
    )
    assert _ids(_list_questions(api_client, status="draft")) == [draft_q["id"]]
    assert _ids(_list_questions(api_client, status="approved")) == [approved_q["id"]]
    assert _ids(_list_questions(api_client, status="archived")) == [archived_q["id"]]
    assert _list_questions(api_client, status="rejected") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _ids(_list_questions(api_client, ownership="local")) == [draft_q["id"]]
    assert _ids(_list_questions(api_client, ownership="global")) == [approved_q["id"]]
    assert _ids(_list_questions(api_client, ownership="personal")) == [archived_q["id"]]
    assert _ids(_list_questions(api_client, status="approved", ownership="global")) == [
        approved_q["id"]
    ]
    assert _ids(_list_questions(api_client, status="archived", ownership="personal")) == [
        archived_q["id"]
    ]
    assert _list_questions(api_client, status="approved", ownership="personal") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }


def test_list_filters_by_knowledge_point_with_exact_array_match(api_client: TestClient) -> None:
    """knowledge_point 用 json_each 精确匹配数组元素：前缀/子串/大小写/空白/通配符都不命中。"""
    first = make_question(api_client, index=0, knowledge_points=["kp_1", "kp_2"])
    second = make_question(api_client, index=1, knowledge_points=["kp_10"])
    third = make_question(api_client, index=2, knowledge_points=[])
    literal = make_question(api_client, index=3, knowledge_points=["kp_%"])
    assert _ids(_list_questions(api_client, knowledge_point="kp_1")) == [first["id"]]
    assert _ids(_list_questions(api_client, knowledge_point="kp_2")) == [first["id"]]
    assert _ids(_list_questions(api_client, knowledge_point="kp_10")) == [second["id"]]
    assert _ids(_list_questions(api_client, knowledge_point="kp_%")) == [literal["id"]]
    for non_match in ("kp_", "kp", "kp_1 ", " KP_1", "KP_1", "kp_missing", "1", "%"):
        assert _list_questions(api_client, knowledge_point=non_match) == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }, non_match
    assert third["id"] not in _ids(_list_questions(api_client, knowledge_point="kp_1"))
    assert first["id"] not in _ids(_list_questions(api_client, knowledge_point="kp_10"))


def test_list_combined_filters(api_client: TestClient) -> None:
    """subject/question_form/difficulty/knowledge_point/ownership 多字段组合过滤。"""
    first = make_question(
        api_client,
        index=0,
        subject="math",
        question_form="choice",
        difficulty="basic",
        knowledge_points=["kp_1"],
        options=[{"key": "A", "content": "甲"}],
    )
    second = make_question(
        api_client,
        index=1,
        subject="math",
        question_form="choice",
        difficulty="medium",
        knowledge_points=["kp_1"],
    )
    third = make_question(
        api_client,
        index=2,
        subject="math",
        question_form="solution",
        difficulty="basic",
        knowledge_points=["kp_1"],
    )
    fourth = make_question(
        api_client,
        index=3,
        subject="physics",
        question_form="choice",
        difficulty="basic",
        knowledge_points=["kp_2"],
    )
    assert _ids(_list_questions(api_client, subject="math", difficulty="basic")) == sorted(
        [first["id"], third["id"]]
    )
    assert _ids(
        _list_questions(api_client, subject="math", question_form="choice", difficulty="basic")
    ) == [first["id"]]
    assert _ids(
        _list_questions(api_client, subject="math", knowledge_point="kp_1", question_form="choice")
    ) == sorted([first["id"], second["id"]])
    assert _ids(
        _list_questions(
            api_client, difficulty="basic", knowledge_point="kp_1", question_form="solution"
        )
    ) == [third["id"]]
    assert _ids(_list_questions(api_client, subject="physics", ownership="local")) == [fourth["id"]]
    assert _list_questions(api_client, subject="physics", ownership="personal") == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    assert _list_questions(
        api_client,
        subject="math",
        question_form="choice",
        difficulty="basic",
        knowledge_point="kp_2",
    ) == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    ("param", "value"),
    [
        ("subject", "astronomy"),
        ("question_form", "essay"),
        ("difficulty", "hard"),
        ("status", "published"),
        ("ownership", "public"),
        ("variation_type", "variant_z"),
        ("subject", ""),
        ("question_form", "CHOICE"),
        ("difficulty", "BASIC"),
        ("variation_type", "ORIGINAL"),
    ],
    ids=[
        "subject",
        "question_form",
        "difficulty",
        "status",
        "ownership",
        "variation_type",
        "empty_subject",
        "question_form_uppercase",
        "difficulty_uppercase",
        "variation_type_uppercase",
    ],
)
def test_list_invalid_enum_returns_422(api_client: TestClient, param: str, value: str) -> None:
    """列表过滤参数取非法枚举值 → 422 VALIDATION_ERROR。"""
    response = api_client.get("/api/v1/questions", params={param: value})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize(
    "limit",
    ["0", "201", "-1", "abc", "1.5", ""],
    ids=["zero", "too_large", "negative", "text", "float", "empty"],
)
def test_list_invalid_limit_returns_422(api_client: TestClient, limit: str) -> None:
    """limit 越界（0/201/-1）或非整数 → 422 VALIDATION_ERROR。"""
    response = api_client.get("/api/v1/questions", params={"limit": limit})
    error = _assert_error(response, 422, "VALIDATION_ERROR")
    assert error["details"] == {}


@pytest.mark.parametrize("limit", [1, 200])
def test_list_limit_boundaries_accepted(api_client: TestClient, limit: int) -> None:
    """limit=1 与 limit=200 是合法边界值。"""
    make_question(api_client)
    payload = _list_questions(api_client, limit=limit)
    assert len(payload["items"]) == 1
    assert payload["next_cursor"] is None


def test_list_cursor_pagination_no_duplicates_no_omissions(api_client: TestClient) -> None:
    """limit=2 翻页 7 题：共 4 页（2/2/2/1），无重复无遗漏，最后 next_cursor=null。"""
    created = [make_question(api_client, index=index)["id"] for index in range(7)]
    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_questions(api_client, **params)
        pages += 1
        seen.extend(_ids(payload))
        if payload["next_cursor"] is None:
            break
        assert payload["next_cursor"] == payload["items"][-1]["id"]
        cursor = payload["next_cursor"]
        assert pages < 10
    assert pages == 4
    assert seen == sorted(created)
    assert len(set(seen)) == 7


def test_list_limit_one_covers_all_questions(api_client: TestClient) -> None:
    """limit=1 分页 5 题：每页 1 条，恰好 5 页覆盖全部。"""
    created = [make_question(api_client, index=index)["id"] for index in range(5)]
    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_questions(api_client, **params)
        pages += 1
        assert len(payload["items"]) == 1
        seen.extend(_ids(payload))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert pages < 10
    assert pages == 5
    assert seen == sorted(created)


def test_list_cursor_beyond_last_returns_empty(api_client: TestClient) -> None:
    """游标大于所有 id（随机大游标/非 ID 字符串）→ 空列表，next_cursor=null。"""
    make_question(api_client)
    assert _list_questions(api_client, cursor="q_" + "z" * 32) == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }
    assert _list_questions(api_client, cursor="zzzz-not-a-question-id") == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }


def test_list_cursor_equal_to_last_id_returns_empty(api_client: TestClient) -> None:
    """cursor 恰为最后一题 id → 空列表（id > cursor 无匹配）。"""
    question = make_question(api_client)
    assert _list_questions(api_client, cursor=question["id"]) == {
        "items": [],
        "next_cursor": None,
        "total": 1,
    }


def test_list_cursor_empty_string_returns_all(api_client: TestClient) -> None:
    """cursor="" 按字符串比较（所有 q_ 开头的 id 都大于空串）→ 返回全部。"""
    created = [make_question(api_client, index=index)["id"] for index in range(3)]
    payload = _list_questions(api_client, cursor="")
    assert _ids(payload) == sorted(created)
    assert payload["next_cursor"] is None


def test_list_pagination_with_filter(api_client: TestClient) -> None:
    """过滤 + 分页组合：subject=math 下 limit=2 翻页覆盖 5 条 math 题，不混入 physics 题。"""
    math_ids = [make_question(api_client, index=index, subject="math")["id"] for index in range(5)]
    for index in range(5, 8):
        make_question(api_client, index=index, subject="physics")
    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"subject": "math", "limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        payload = _list_questions(api_client, **params)
        pages += 1
        seen.extend(_ids(payload))
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert pages < 10
    assert pages == 3
    assert seen == sorted(math_ids)
    assert len(seen) == 5


# ---------------------------------------------------------------------------
# I. 与既有资源共存、回归、注入、特殊 ID、错误格式、持久化
# ---------------------------------------------------------------------------


def test_question_references_existing_source_and_knowledge_node(api_client: TestClient) -> None:
    """创建 source 与 knowledge node 后，question 以字符串引用其 id；不校验引用存在性。"""
    source_response = api_client.post(
        "/api/v1/sources",
        json={
            "level": "A",
            "source_type": "textbook",
            "name": "人教版高中物理（测试数据）",
            "entered_by": "tester",
        },
    )
    assert source_response.status_code == 201, source_response.text
    source_id = source_response.json()["id"]
    node_response = api_client.post(
        "/api/v1/knowledge-nodes",
        json={
            "name": "动量守恒定律（测试数据）",
            "subject": "physics",
            "node_type": "knowledge_point",
        },
    )
    assert node_response.status_code == 201, node_response.text
    node_id = node_response.json()["id"]
    question = make_question(
        api_client,
        subject="physics",
        sources=[source_id],
        knowledge_points=[node_id],
        question_types=["qt_missing_ok"],
    )
    assert question["sources"] == [source_id]
    assert question["knowledge_points"] == [node_id]
    assert question["question_types"] == ["qt_missing_ok"]
    assert api_client.get(f"/api/v1/sources/{source_id}").status_code == 200
    assert api_client.get(f"/api/v1/knowledge-nodes/{node_id}").status_code == 200
    assert _ids(_list_questions(api_client, knowledge_point=node_id)) == [question["id"]]
    assert _ids(_list_questions(api_client, subject="physics")) == [question["id"]]
    dangling = make_question(
        api_client,
        index=1,
        sources=["src_does_not_exist"],
        knowledge_points=["kn_does_not_exist"],
        question_types=["qt_does_not_exist"],
    )
    assert dangling["sources"] == ["src_does_not_exist"]
    assert dangling["knowledge_points"] == ["kn_does_not_exist"]
    assert _ids(_list_questions(api_client, knowledge_point="kn_does_not_exist")) == [
        dangling["id"]
    ]


def test_health_and_capabilities_unchanged_with_questions_router(api_client: TestClient) -> None:
    """挂载 questions 路由后 health/capabilities 响应不变（features 仍为空）。"""
    health = api_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": __version__}
    capabilities = api_client.get("/api/v1/capabilities")
    assert capabilities.status_code == 200
    assert capabilities.json() == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }


def test_health_and_capabilities_never_create_database_with_questions_router(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """health/capabilities 不建库；首次访问 /questions 才创建数据库并迁移。"""
    from app.main import create_app

    db_path = tmp_path / "meta-only-questions.db"
    _use_temp_db(monkeypatch, db_path)
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/capabilities").status_code == 200
        assert not db_path.exists()
        listed = client.get("/api/v1/questions")
        assert listed.status_code == 200
        assert listed.json() == {"items": [], "next_cursor": None, "total": 0}
    assert db_path.exists()


def test_openapi_lists_question_routes_and_parameters(api_client: TestClient) -> None:
    """OpenAPI 包含 5 个题目路由、11 个列表参数、limit 约束与 QuestionOut 24 字段。"""
    response = api_client.get("/openapi.json")
    assert response.status_code == 200
    openapi = response.json()
    paths = openapi["paths"]
    assert {"get", "post"} <= set(paths["/api/v1/questions"])
    assert {"get", "patch", "delete"} <= set(paths["/api/v1/questions/{question_id}"])
    params = {param["name"]: param for param in paths["/api/v1/questions"]["get"]["parameters"]}
    assert set(params) == {
        "subject",
        "question_form",
        "difficulty",
        "status",
        "ownership",
        "knowledge_point",
        "content_hash",
        "parent_id",
        "variation_type",
        "limit",
        "cursor",
    }
    limit_schema = params["limit"]["schema"]
    assert limit_schema["default"] == 50
    assert limit_schema["minimum"] == 1
    assert limit_schema["maximum"] == 200
    hash_schema = params["content_hash"]["schema"]
    hash_variants = hash_schema.get("anyOf", [hash_schema])
    assert {"type": "string", "pattern": "^[0-9a-f]{64}$"} in hash_variants
    schemas = openapi["components"]["schemas"]
    assert set(schemas["QuestionOut"]["properties"]) == set(QUESTION_FIELDS)
    for schema_name in ("QuestionCreate", "QuestionUpdate", "QuestionListOut", "QuestionOut"):
        assert schema_name in schemas


@pytest.mark.parametrize(
    ("method", "path", "status_code", "code"),
    [
        ("get", "/api/v1/unknown", 404, "NOT_FOUND"),
        ("get", "/api/v1/questions/q_x/extra", 404, "NOT_FOUND"),
        ("put", "/api/v1/questions", 405, "METHOD_NOT_ALLOWED"),
        ("delete", "/api/v1/questions", 405, "METHOD_NOT_ALLOWED"),
        ("patch", "/api/v1/questions", 405, "METHOD_NOT_ALLOWED"),
        ("post", "/api/v1/questions/q_x", 405, "METHOD_NOT_ALLOWED"),
    ],
    ids=[
        "unknown_path",
        "extra_segment",
        "put_collection",
        "delete_collection",
        "patch_collection",
        "post_item",
    ],
)
def test_unknown_paths_and_methods_use_unified_error_format(
    api_client: TestClient, method: str, path: str, status_code: int, code: str
) -> None:
    """未知路径 404 NOT_FOUND、不支持的方法 405 METHOD_NOT_ALLOWED，均为统一错误格式。"""
    response = getattr(api_client, method)(path)
    error = _assert_error(response, status_code, code)
    assert error["details"] == {}


@pytest.mark.parametrize(
    "injection", _INJECTION_STRINGS, ids=[f"injection_{index}" for index in range(5)]
)
def test_sql_injection_strings_roundtrip_as_data(api_client: TestClient, injection: str) -> None:
    """注入字符串作为题干/答案/选项/标签/归属账号/AI 备注可原样存取，表完好仍可正常创建。"""
    payload = _payload(
        0,
        stem={"text": injection, "latex": [], "figure_refs": []},
        answer=injection,
        options=[{"key": "A", "content": injection}],
        knowledge_points=[injection],
        sources=[injection],
        owner_account_id=injection,
        ai_info={**_AI_INFO, "notes": injection},
    )
    question = make_question(api_client, **payload)
    assert question["stem"]["text"] == injection
    assert question["answer"] == injection
    assert question["options"][0]["content"] == injection
    assert question["knowledge_points"] == [injection]
    assert question["sources"] == [injection]
    assert question["owner_account_id"] == injection
    assert question["ai_info"]["notes"] == injection
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question
    assert _ids(_list_questions(api_client, knowledge_point=injection)) == [question["id"]]
    other = make_question(api_client, index=1)
    assert _ids(_list_questions(api_client)) == sorted([question["id"], other["id"]])
    assert api_client.get(f"/api/v1/questions/{other['id']}").status_code == 200


def test_injection_strings_as_filter_params_are_bound_as_values(api_client: TestClient) -> None:
    """注入字符串作为 knowledge_point/parent_id/cursor 过滤参数：不命中、不破坏表。"""
    question = make_question(api_client)
    for injection in ("' OR '1'='1", "'; DROP TABLE questions; --", "%' OR 1=1 --"):
        assert _list_questions(api_client, knowledge_point=injection) == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }
        assert _list_questions(api_client, parent_id=injection) == {
            "items": [],
            "next_cursor": None,
            "total": 0,
        }
        _list_questions(api_client, cursor=injection)
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == question
    assert _ids(_list_questions(api_client)) == [question["id"]]
    healthy = make_question(api_client, index=1)
    assert _ids(_list_questions(api_client)) == sorted([question["id"], healthy["id"]])


def test_injection_strings_in_patch_roundtrip(api_client: TestClient) -> None:
    """注入字符串作为 PATCH 的 answer/knowledge_points 原样保存，其他题不受影响。"""
    question = make_question(api_client, index=0)
    other = make_question(api_client, index=1)
    injection = "'; UPDATE questions SET answer='hacked'; --"
    updated = _patch_question(
        api_client, question["id"], {"answer": injection, "knowledge_points": [injection]}
    )
    assert updated["answer"] == injection
    assert updated["knowledge_points"] == [injection]
    assert updated["content_hash"] == _hash_from_response(updated)
    assert api_client.get(f"/api/v1/questions/{question['id']}").json() == updated
    assert api_client.get(f"/api/v1/questions/{other['id']}").json() == other


@pytest.mark.parametrize(
    "bad_id", SPECIAL_QUESTION_IDS, ids=[f"special_{index}" for index in range(9)]
)
def test_special_and_overlong_ids_return_404_not_500(api_client: TestClient, bad_id: str) -> None:
    """特殊字符/中文/emoji/超长 ID 的 GET/PATCH/DELETE 一律 404 QUESTION_NOT_FOUND，不 500。"""
    path = _encoded_question_path(bad_id)
    get_error = _assert_error(api_client.get(path), 404, "QUESTION_NOT_FOUND")
    assert get_error["details"] == {}
    patch_error = _assert_error(
        api_client.patch(path, json={"difficulty": "medium"}), 404, "QUESTION_NOT_FOUND"
    )
    assert patch_error["details"] == {}
    delete_error = _assert_error(api_client.delete(path), 404, "QUESTION_NOT_FOUND")
    assert delete_error["details"] == {}
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_encoded_slash_in_id_returns_unified_404(api_client: TestClient) -> None:
    """ID 含编码斜杠（%2F 解码后改变路径段数）→ 统一格式 404 NOT_FOUND，不 500。"""
    response = api_client.get("/api/v1/questions/q_a%2Fb")
    error = _assert_error(response, 404, "NOT_FOUND")
    assert error["details"] == {}
    assert _list_questions(api_client) == {"items": [], "next_cursor": None, "total": 0}


def test_error_responses_never_leak_internal_details(
    api_client: TestClient, tmp_path: Path
) -> None:
    """各类错误响应（409/404/400/422）均无堆栈、SQL、路径、表名或临时 DB 文件名。"""
    question = make_question(api_client)
    responses = [
        api_client.post("/api/v1/questions", json=_payload(0)),
        api_client.get("/api/v1/questions/q_missing"),
        api_client.patch(f"/api/v1/questions/{question['id']}", json={}),
        api_client.patch(f"/api/v1/questions/{question['id']}", json={"stem": None}),
        api_client.get("/api/v1/questions", params={"limit": 0}),
        api_client.delete("/api/v1/questions/q_missing"),
        api_client.post("/api/v1/questions", json={"subject": "math"}),
        api_client.get("/api/v1/questions", params={"content_hash": "xyz"}),
        api_client.get("/api/v1/questions", params={"subject": "astronomy"}),
    ]
    for response in responses:
        assert response.status_code >= 400
        _assert_no_internal_leak(response)
        assert str(tmp_path) not in response.text
        assert "questions-test.db" not in response.text


def test_questions_persist_across_testclient_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """跨 TestClient 重启持久化：读回、过滤、去重、删除保护、版本自增全部保持。"""
    from app.main import create_app

    db_path = tmp_path / "persist-questions-test.db"
    _use_temp_db(monkeypatch, db_path)
    with TestClient(create_app()) as first_client:
        parent = make_question(first_client, index=0)
        child = make_question(
            first_client,
            index=1,
            variation={
                "parent_id": parent["id"],
                "variation_type": "variant_a",
                "change_note": "持久化子题",
            },
        )
        updated_parent = _patch_question(
            first_client,
            parent["id"],
            {"difficulty": "medium", "knowledge_points": ["kp_persist"]},
        )
    assert db_path.exists()
    with TestClient(create_app()) as second_client:
        assert second_client.get(f"/api/v1/questions/{parent['id']}").json() == updated_parent
        assert second_client.get(f"/api/v1/questions/{child['id']}").json() == child
        assert _ids(_list_questions(second_client)) == sorted([parent["id"], child["id"]])
        assert _ids(_list_questions(second_client, parent_id=parent["id"])) == [child["id"]]
        assert _ids(_list_questions(second_client, knowledge_point="kp_persist")) == [parent["id"]]
        assert _ids(
            _list_questions(second_client, content_hash=updated_parent["content_hash"])
        ) == [parent["id"]]
        _assert_error(
            second_client.delete(f"/api/v1/questions/{parent['id']}"),
            409,
            "QUESTION_HAS_VARIANTS",
        )
        duplicate = second_client.post("/api/v1/questions", json=_payload(0))
        error = _assert_error(duplicate, 409, "QUESTION_DUPLICATE")
        assert error["details"] == {"existing_id": parent["id"]}
        third = _patch_question(second_client, parent["id"], {"literacies": ["科学思维"]})
        assert third["version"] == 3
        assert third["content_hash"] == updated_parent["content_hash"]
        assert third["created_at"] == updated_parent["created_at"]
        assert third["updated_at"] >= updated_parent["updated_at"]
        assert second_client.get(f"/api/v1/questions/{parent['id']}").json() == third
        assert second_client.delete(f"/api/v1/questions/{child['id']}").status_code == 204
        assert second_client.delete(f"/api/v1/questions/{parent['id']}").status_code == 204
        assert _list_questions(second_client) == {"items": [], "next_cursor": None, "total": 0}
