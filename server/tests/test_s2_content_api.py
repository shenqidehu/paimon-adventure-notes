"""TASK-S2-01-B：rubrics / question-types 公开读接口、OpenAPI 与把关台联动的离线测试。

全部数据库文件落在 pytest 的 ``tmp_path``（``s2-content-api-test.db``）；不读写真实
``server/data``、``corpus/`` 与 ``D:\\归档\\资料``，也不依赖 ``tools/content_pack`` 是否
完成：造数用 ``app.db.connect`` + ``apply_migrations`` 建临时库后直接 SQL 插入（自建测试
数据，非真实题目/评分参考），JSON 列写 JSON 文本；审核流转用真实注册/登录接口（首个
注册用户为 admin，其后为 member；需要第二位 admin 时直接 SQL 提升 ``users.role``）。

覆盖：响应模型与两份 JSON Schema 的字段/严格性（10 字段 rubric、19 字段 question_type，
``extra="forbid"``）；列表/详情的 schema 合法性、JSON 列解码为对象、id 升序；
``question_id``/``status`` 过滤；``limit``/``cursor`` 游标分页；404 统一错误格式；
非法 status/limit 的 422 统一错误格式；公开读不认证（带任意 Authorization 头也可读）；
审核流转（member submit → admin decide approved → GET 读到 approved 且 version 增加；
member decide 403；自审 403 SELF_REVIEW_FORBIDDEN）；题目详情带关联的 rubric /
question_types；运行时 OpenAPI 仅暴露 4 个只读操作且 422 引用 ErrorResponse。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from app.db import apply_migrations, connect
from app.repositories.question_types import QUESTION_TYPE_COLUMNS
from app.repositories.rubrics import RUBRIC_COLUMNS
from app.schemas.rubrics import ContentStatus

ROOT = Path(__file__).resolve().parents[2]
RUBRIC_SCHEMA: dict[str, Any] = json.loads(
    (ROOT / "shared" / "schemas" / "rubric.schema.json").read_text(encoding="utf-8")
)
QUESTION_TYPE_SCHEMA: dict[str, Any] = json.loads(
    (ROOT / "shared" / "schemas" / "question_type.schema.json").read_text(encoding="utf-8")
)
RUBRIC_VALIDATOR = Draft202012Validator(RUBRIC_SCHEMA, format_checker=FormatChecker())
QUESTION_TYPE_VALIDATOR = Draft202012Validator(QUESTION_TYPE_SCHEMA, format_checker=FormatChecker())
RUBRIC_FIELDS: tuple[str, ...] = tuple(RUBRIC_SCHEMA["required"])
QUESTION_TYPE_FIELDS: tuple[str, ...] = tuple(QUESTION_TYPE_SCHEMA["required"])
REVIEW_STATUSES: tuple[str, ...] = (
    "draft",
    "pending_review",
    "approved",
    "approved_with_changes",
    "rejected",
    "archived",
)

_DB_FILE = "s2-content-api-test.db"
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
_PASSWORD = "S2-test-passw0rd"
_ADMIN_1_NAME = "s2_admin_one"
_ADMIN_2_NAME = "s2_admin_two"
_MEMBER_1_NAME = "s2_member_one"

#: 自建测试数据的固定时间戳（UTC 毫秒，非真实内容日期）。
_TIMESTAMP_1 = "2026-12-29T00:00:00.000+00:00"
_TIMESTAMP_2 = "2026-12-29T00:01:00.000+00:00"
_TIMESTAMP_3 = "2026-12-29T00:02:00.000+00:00"

#: 自建题目 ID（questions.id 为自由文本；非真实题目 ID 清单）。
QUESTION_1 = "q_s2test_solution_01"
QUESTION_2 = "q_s2test_experiment_01"
QUESTION_3 = "q_s2test_solution_02"

#: 自建评分细则 ID（rb-<question_id>-v<version> 口径，自建前缀 s2test）。
RUBRIC_1 = "rb-s2test-solution-01-v1"
RUBRIC_2 = "rb-s2test-experiment-01-v1"
RUBRIC_SELF = "rb-s2test-solution-02-v1"

#: 自建题型卡 ID（qt- 前缀）。
QUESTION_TYPE_1 = "qt-s2test-uniform-accel-solution"
QUESTION_TYPE_2 = "qt-s2test-uniform-accel-experiment"

#: question_types 表中以 TEXT 存储 JSON 的列（11 个）；其余 8 列为标量列。
_QUESTION_TYPE_JSON_COLUMNS: frozenset[str] = frozenset(
    {
        "applicable_forms",
        "knowledge_points",
        "thinking_methods",
        "question_signals",
        "similarity_points",
        "solution_flow",
        "pitfalls_and_norms",
        "difficulty_range",
        "typical_question_ids",
        "sources",
        "ai_info",
    }
)
_RUBRIC_JSON_COLUMNS: frozenset[str] = frozenset({"scoring_points", "basis_sources", "ai_info"})

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    _DB_FILE,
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


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


@dataclass
class ContentEnv:
    """一组用例的隔离环境：指向 tmp_path 临时库的 TestClient 与库路径。"""

    client: TestClient
    db_path: Path


def _open_db(db_path: Path) -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用迁移（幂等；供测试直查/直插）。"""
    conn = connect(db_path)
    apply_migrations(conn)
    return conn


def _json_text(value: object) -> str:
    """把 JSON 列的值序列化为文本（中文不转义、拒绝 NaN/Infinity）。"""
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _parse_utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析后的时间。"""
    assert isinstance(value, str), value
    assert _UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _scoring_points(total_points: float) -> list[dict[str, Any]]:
    """返回两个采分点（分值之和等于 ``total_points``；自建测试数据）。"""
    first_points = 2.0
    return [
        {
            "id": "sp-01",
            "description": "写出匀变速直线运动位移公式",
            "points": first_points,
            "award_conditions": "写出 x = v_0 t + (1/2) a t^2",
            "deduction_conditions": None,
            "norm_requirements": "公式中的物理量符号与题设一致",
        },
        {
            "id": "sp-02",
            "description": "代入数据并得出正确结果与单位",
            "points": total_points - first_points,
            "award_conditions": "代入数据正确，结果与单位正确",
            "deduction_conditions": "结果正确但漏写单位扣 1 分",
            "norm_requirements": "需写明结果大小及方向",
        },
    ]


def _rubric_payload(
    rubric_id: str,
    question_id: str | None,
    *,
    status: str = "draft",
    total_points: float = 6.0,
    generated: bool = False,
    timestamp: str = _TIMESTAMP_1,
) -> dict[str, Any]:
    """构造一条完整合法的 rubric 行（10 字段，自建测试数据，非真实评分参考）。"""
    if generated:
        ai_info: dict[str, Any] = {
            "generated": True,
            "model": "s2-test-model",
            "prompt_version": "s2-test-prompt-v1",
            "generated_at": timestamp,
            "validated": True,
            "notes": "自建测试数据（AI 字段演示，非真实评分参考）",
        }
    else:
        ai_info = {
            "generated": False,
            "model": None,
            "prompt_version": None,
            "generated_at": None,
            "validated": None,
            "notes": "自建测试数据（非真实评分参考）",
        }
    return {
        "id": rubric_id,
        "question_id": question_id,
        "scoring_points": _scoring_points(total_points),
        "total_points": total_points,
        "basis_sources": ["src-s2test-self-authored"],
        "status": status,
        "version": 1,
        "ai_info": ai_info,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def _question_type_payload(
    question_type_id: str,
    name: str,
    *,
    status: str = "draft",
    typical_question_ids: list[str] | None = None,
    generated: bool = False,
    timestamp: str = _TIMESTAMP_1,
) -> dict[str, Any]:
    """构造一张完整合法的题型卡行（19 字段，自建测试数据，非真实题型卡）。"""
    if generated:
        ai_info: dict[str, Any] = {
            "generated": True,
            "model": "s2-test-model",
            "prompt_version": "s2-test-prompt-v1",
            "generated_at": timestamp,
            "validated": True,
            "notes": "自建测试数据（AI 字段演示，非真实题型卡）",
        }
    else:
        ai_info = {
            "generated": False,
            "model": None,
            "prompt_version": None,
            "generated_at": None,
            "validated": None,
            "notes": "自建测试数据（非真实题型卡）",
        }
    return {
        "id": question_type_id,
        "name": name,
        "subject": "physics",
        "applicable_forms": ["solution", "experiment"],
        "knowledge_points": ["kn-s2test-displacement", "kn-s2test-uniform-accel"],
        "thinking_methods": ["公式法", "图像法"],
        "question_signals": [
            "已知初速度、加速度与时间，求位移",
            "给出纸带相邻计数点距离，求时间间隔与加速度",
        ],
        "similarity_points": {
            "stem_structure": "给出匀变速直线运动的初速度、加速度与时间，求位移",
            "known_asked": "已知 v_0、a、t，求 x",
            "key_conditions": "加速度恒定；计数点时间间隔换算正确",
            "asking_style": "求物体在前 t s 内的位移大小",
            "common_traps": ["漏写单位", "计数点时间间隔未换算为 0.1 s"],
        },
        "solution_flow": [
            {
                "step": 1,
                "action": "选用匀变速直线运动位移公式",
                "basis": "x = v_0 t + (1/2) a t^2",
                "pitfall": "注意加速度方向与正方向的规定",
            },
            {
                "step": 2,
                "action": "代入数据并统一单位",
                "basis": "题给 v_0、a、t 或纸带各段位移",
                "pitfall": "时间间隔与长度单位换算出错",
            },
            {
                "step": 3,
                "action": "计算结果并写明单位与方向",
                "basis": "运算结果",
                "pitfall": None,
            },
        ],
        "pitfalls_and_norms": {
            "common_mistakes": ["漏写单位", "位移公式漏项"],
            "normative_requirements": ["结果写明单位", "解答题写出公式与代入过程"],
        },
        "difficulty_range": {"min": "basic", "max": "medium"},
        "exam_frequency": "medium",
        "typical_question_ids": list(typical_question_ids or [QUESTION_1]),
        "status": status,
        "version": 1,
        "sources": ["src-s2test-self-authored"],
        "ai_info": ai_info,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def _insert_rubric(conn: sqlite3.Connection, payload: dict[str, Any]) -> None:
    """按迁移列顺序把 rubric 行直接插入临时库（JSON 列写 JSON 文本）。"""
    assert len(RUBRIC_COLUMNS) == 10
    values: list[object] = []
    for column in RUBRIC_COLUMNS:
        value = payload[column]
        values.append(_json_text(value) if column in _RUBRIC_JSON_COLUMNS else value)
    placeholders = ", ".join("?" for _ in RUBRIC_COLUMNS)
    column_list = ", ".join(RUBRIC_COLUMNS)
    conn.execute(f"INSERT INTO rubrics ({column_list}) VALUES ({placeholders})", values)


def _insert_question_type(conn: sqlite3.Connection, payload: dict[str, Any]) -> None:
    """按迁移列顺序把 question_type 行直接插入临时库（JSON 列写 JSON 文本）。"""
    assert len(QUESTION_TYPE_COLUMNS) == 19
    values: list[object] = []
    for column in QUESTION_TYPE_COLUMNS:
        value = payload[column]
        values.append(_json_text(value) if column in _QUESTION_TYPE_JSON_COLUMNS else value)
    placeholders = ", ".join("?" for _ in QUESTION_TYPE_COLUMNS)
    column_list = ", ".join(QUESTION_TYPE_COLUMNS)
    conn.execute(
        f"INSERT INTO question_types ({column_list}) VALUES ({placeholders})",
        values,
    )


def _insert_question(
    conn: sqlite3.Connection,
    question_id: str,
    *,
    index: int,
    inline_rubric: dict[str, Any] | None = None,
    inline_question_types: list[str] | None = None,
) -> None:
    """直接 SQL 插入一条完整合法的 approved 题目（供关联与题目详情断言使用）。"""
    stem = {
        "text": f"S2 读接口测试自建题干 {index}",
        "latex": [],
        "figure_refs": [],
    }
    if inline_rubric is None:
        rubric = {"rubric_id": None, "total_points": None, "scoring_points": []}
    else:
        rubric = {
            "rubric_id": inline_rubric["id"],
            "total_points": inline_rubric["total_points"],
            "scoring_points": inline_rubric["scoring_points"],
        }
    ai_info = {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }
    content_hash = hashlib.sha256(question_id.encode("utf-8")).hexdigest()
    conn.execute(
        "INSERT INTO questions (id, subject, question_form, stem, options, answer, analysis, "
        "rubric, question_types, difficulty, sources, ai_info, status, content_hash, "
        "original_image_refs, version, created_at, updated_at) "
        "VALUES (?, 'physics', 'solution', ?, '[]', ?, ?, ?, ?, 'basic', '[]', ?, 'approved', ?, "
        "'[]', 1, ?, ?)",
        (
            question_id,
            _json_text(stem),
            f"S2 读接口测试自建答案 {index}",
            _json_text({"steps": [], "note": None}),
            _json_text(rubric),
            _json_text(list(inline_question_types or [])),
            _json_text(ai_info),
            content_hash,
            _TIMESTAMP_1,
            _TIMESTAMP_1,
        ),
    )


def _seed_content(db_path: Path) -> None:
    """在 tmp_path 临时库造数：3 道自建题、2 条 rubric、2 条题型卡。

    - rubric：``RUBRIC_1`` 绑定 ``QUESTION_1``（draft，6.0 分）；``RUBRIC_2`` 绑定
      ``QUESTION_2``（approved，4.0 分，AI 起草字段演示）。
    - 题型卡：``QUESTION_TYPE_1``（draft）、``QUESTION_TYPE_2``（approved）；造 2 条
      用于覆盖 status 过滤与 limit/cursor 分页。
    - ``QUESTION_3`` 不带关联，供自审用例追加的 draft rubric 绑定。
    """
    conn = _open_db(db_path)
    try:
        rubric_1 = _rubric_payload(
            RUBRIC_1, QUESTION_1, status="draft", total_points=6.0, timestamp=_TIMESTAMP_1
        )
        rubric_2 = _rubric_payload(
            RUBRIC_2,
            QUESTION_2,
            status="approved",
            total_points=4.0,
            generated=True,
            timestamp=_TIMESTAMP_2,
        )
        _insert_question(
            conn,
            QUESTION_1,
            index=1,
            inline_rubric=rubric_1,
            inline_question_types=[QUESTION_TYPE_1, QUESTION_TYPE_2],
        )
        _insert_question(
            conn,
            QUESTION_2,
            index=2,
            inline_rubric=rubric_2,
            inline_question_types=[QUESTION_TYPE_1],
        )
        _insert_question(conn, QUESTION_3, index=3)
        _insert_rubric(conn, rubric_1)
        _insert_rubric(conn, rubric_2)
        _insert_question_type(
            conn,
            _question_type_payload(
                QUESTION_TYPE_1,
                "匀变速直线运动位移计算（解答题）",
                status="draft",
                typical_question_ids=[QUESTION_1, QUESTION_2],
                timestamp=_TIMESTAMP_1,
            ),
        )
        _insert_question_type(
            conn,
            _question_type_payload(
                QUESTION_TYPE_2,
                "匀变速直线运动纸带实验（实验题）",
                status="approved",
                typical_question_ids=[QUESTION_1],
                generated=True,
                timestamp=_TIMESTAMP_2,
            ),
        )
    finally:
        conn.close()


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> Iterator[ContentEnv]:
    """指向 tmp_path 独立数据库并已造数的 TestClient（不碰仓库 server/data）。"""
    from app.main import create_app

    db_path = tmp_path / _DB_FILE
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    _seed_content(db_path)
    with TestClient(create_app()) as client:
        yield ContentEnv(client=client, db_path=db_path)


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径、表名或框架内部路径。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error(response: httpx.Response, status_code: int, code: str) -> dict[str, Any]:
    """断言统一错误格式、状态码、错误码、英文短句与空 details，返回 ``error`` 字典。"""
    assert response.status_code == status_code, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error: dict[str, Any] = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert error["message"].isascii()
    assert error["details"] == {}
    _assert_no_internal_leak(response)
    return error


def _assert_rubric_schema(item: dict[str, Any]) -> None:
    """用 ``rubric.schema.json`` 校验一条 rubric 响应，并核对 10 字段与 JSON 解码。"""
    errors = sorted(RUBRIC_VALIDATOR.iter_errors(item), key=lambda error: list(error.path))
    assert not errors, errors
    assert len(RUBRIC_FIELDS) == 10
    assert set(item) == set(RUBRIC_FIELDS)
    assert set(item) == set(RUBRIC_COLUMNS)
    assert isinstance(item["id"], str) and item["id"]
    assert item["question_id"] is None or isinstance(item["question_id"], str)
    assert isinstance(item["scoring_points"], list) and item["scoring_points"]
    assert all(isinstance(point, dict) for point in item["scoring_points"])
    for point in item["scoring_points"]:
        assert set(point) == {
            "id",
            "description",
            "points",
            "award_conditions",
            "deduction_conditions",
            "norm_requirements",
        }
        assert isinstance(point["points"], (int, float)) and not isinstance(point["points"], bool)
        assert point["points"] >= 0
    assert isinstance(item["total_points"], (int, float)) and not isinstance(
        item["total_points"], bool
    )
    assert item["total_points"] >= 0
    assert isinstance(item["basis_sources"], list)
    assert all(isinstance(source, str) and source for source in item["basis_sources"])
    assert item["status"] in REVIEW_STATUSES
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    ai_info = item["ai_info"]
    assert isinstance(ai_info, dict)
    assert set(ai_info) == {
        "generated",
        "model",
        "prompt_version",
        "generated_at",
        "validated",
        "notes",
    }
    assert isinstance(ai_info["generated"], bool)
    if ai_info["generated_at"] is not None:
        _parse_utc_iso(ai_info["generated_at"])
    _parse_utc_iso(item["created_at"])
    _parse_utc_iso(item["updated_at"])


def _assert_question_type_schema(item: dict[str, Any]) -> None:
    """用 ``question_type.schema.json`` 校验一条题型卡响应，并核对 19 字段与 JSON 解码。"""
    errors = sorted(QUESTION_TYPE_VALIDATOR.iter_errors(item), key=lambda error: list(error.path))
    assert not errors, errors
    assert len(QUESTION_TYPE_FIELDS) == 19
    assert set(item) == set(QUESTION_TYPE_FIELDS)
    assert set(item) == set(QUESTION_TYPE_COLUMNS)
    assert isinstance(item["id"], str) and item["id"].startswith("qt-")
    assert isinstance(item["name"], str) and item["name"]
    assert item["subject"] == "physics"
    for key in (
        "applicable_forms",
        "knowledge_points",
        "thinking_methods",
        "question_signals",
        "typical_question_ids",
        "sources",
    ):
        assert isinstance(item[key], list) and all(isinstance(value, str) for value in item[key])
    assert isinstance(item["similarity_points"], dict)
    assert set(item["similarity_points"]) == {
        "stem_structure",
        "known_asked",
        "key_conditions",
        "asking_style",
        "common_traps",
    }
    assert isinstance(item["solution_flow"], list)
    assert all(isinstance(step, dict) for step in item["solution_flow"])
    for step in item["solution_flow"]:
        assert set(step) == {"step", "action", "basis", "pitfall"}
    assert isinstance(item["pitfalls_and_norms"], dict)
    assert set(item["pitfalls_and_norms"]) == {"common_mistakes", "normative_requirements"}
    assert isinstance(item["difficulty_range"], dict)
    assert set(item["difficulty_range"]) == {"min", "max"}
    assert item["exam_frequency"] in ("high", "medium", "low", "unknown")
    assert item["status"] in REVIEW_STATUSES
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    assert isinstance(item["ai_info"], dict)
    _parse_utc_iso(item["created_at"])
    _parse_utc_iso(item["updated_at"])


def _get_json(client: TestClient, path: str, **params: Any) -> dict[str, Any]:
    """请求 GET 并断言 200，返回 JSON 字典。"""
    response = client.get(path, params=params or None)
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    return payload


def _register(client: TestClient, username: str) -> dict[str, Any]:
    """经真实注册接口创建本地用户（首个用户 admin，其后 member）。"""
    response = client.post(
        "/api/v1/auth/register", json={"username": username, "password": _PASSWORD}
    )
    assert response.status_code == 201, response.text
    payload: dict[str, Any] = response.json()
    return payload


def _login(client: TestClient, username: str) -> dict[str, str]:
    """经真实登录接口签发 Bearer 会话，返回 Authorization 请求头。"""
    response = client.post("/api/v1/auth/login", json={"username": username, "password": _PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _review(
    client: TestClient,
    target_type: str,
    target_id: str,
    action: str,
    headers: dict[str, str],
    body: dict[str, Any] | None = None,
) -> httpx.Response:
    """向既有把关台写路由发送 POST（target_id 编码为单个路径段）。"""
    path = f"/api/v1/reviews/{quote(target_type, safe='')}/{quote(target_id, safe='')}/{action}"
    return client.post(path, headers=headers, json=body)


# ---------------------------------------------------------------------------
# A. 响应模型与契约 Schema
# ---------------------------------------------------------------------------


def test_response_models_match_contract_schemas() -> None:
    """RubricOut / QuestionTypeOut 字段与 Schema 一致、extra=forbid、时间原样读写。"""
    from app.schemas.question_types import QuestionTypeOut
    from app.schemas.rubrics import RubricOut

    assert len(RUBRIC_FIELDS) == 10
    assert len(QUESTION_TYPE_FIELDS) == 19
    assert set(RubricOut.model_fields) == set(RUBRIC_FIELDS)
    assert set(QuestionTypeOut.model_fields) == set(QUESTION_TYPE_FIELDS)
    assert RubricOut.model_config["extra"] == "forbid"
    assert QuestionTypeOut.model_config["extra"] == "forbid"
    assert len(RUBRIC_COLUMNS) == 10 and set(RUBRIC_COLUMNS) == set(RUBRIC_FIELDS)
    assert len(QUESTION_TYPE_COLUMNS) == 19 and set(QUESTION_TYPE_COLUMNS) == set(
        QUESTION_TYPE_FIELDS
    )
    assert [item.value for item in ContentStatus] == list(REVIEW_STATUSES)

    rubric = _rubric_payload(RUBRIC_1, QUESTION_1, status="draft", total_points=6.0, generated=True)
    model = RubricOut.model_validate(rubric)
    assert model.model_dump(mode="json") == rubric
    with pytest.raises(ValidationError):
        RubricOut.model_validate({**rubric, "extra": "x"})
    missing_field = dict(rubric)
    missing_field.pop("updated_at")
    with pytest.raises(ValidationError):
        RubricOut.model_validate(missing_field)
    with pytest.raises(ValidationError):
        RubricOut.model_validate({**rubric, "scoring_points": []})
    with pytest.raises(ValidationError):
        RubricOut.model_validate({**rubric, "status": "bogus"})
    with pytest.raises(ValidationError):
        RubricOut.model_validate({**rubric, "created_at": "2027-01-14T00:00:00"})

    question_type = _question_type_payload(
        QUESTION_TYPE_1, "匀变速直线运动位移计算（自建测试数据）", typical_question_ids=[QUESTION_1]
    )
    qt_model = QuestionTypeOut.model_validate(question_type)
    assert qt_model.model_dump(mode="json") == question_type
    with pytest.raises(ValidationError):
        QuestionTypeOut.model_validate({**question_type, "extra": "x"})
    qt_missing = dict(question_type)
    qt_missing.pop("similarity_points")
    with pytest.raises(ValidationError):
        QuestionTypeOut.model_validate(qt_missing)
    with pytest.raises(ValidationError):
        QuestionTypeOut.model_validate({**question_type, "difficulty_range": {"min": "basic"}})
    with pytest.raises(ValidationError):
        QuestionTypeOut.model_validate({**question_type, "exam_frequency": "always"})


# ---------------------------------------------------------------------------
# B. rubrics 读接口
# ---------------------------------------------------------------------------


def test_list_rubrics_returns_schema_valid_items(env: ContentEnv) -> None:
    """GET /rubrics：2 条、id 升序、schema 合法、JSON 列解码为对象。"""
    response = env.client.get("/api/v1/rubrics")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    assert payload["total"] == 2
    assert payload["next_cursor"] is None
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted([RUBRIC_1, RUBRIC_2]) == [RUBRIC_2, RUBRIC_1]
    for item in payload["items"]:
        _assert_rubric_schema(item)
    by_id = {item["id"]: item for item in payload["items"]}
    first = by_id[RUBRIC_1]
    assert first["question_id"] == QUESTION_1
    assert first["status"] == "draft" and first["version"] == 1
    assert first["total_points"] == 6.0
    assert first["basis_sources"] == ["src-s2test-self-authored"]
    assert [point["id"] for point in first["scoring_points"]] == ["sp-01", "sp-02"]
    assert sum(point["points"] for point in first["scoring_points"]) == first["total_points"]
    assert first["ai_info"]["generated"] is False
    assert first["created_at"] == _TIMESTAMP_1 and first["updated_at"] == _TIMESTAMP_1
    second = by_id[RUBRIC_2]
    assert second["question_id"] == QUESTION_2
    assert second["status"] == "approved" and second["version"] == 1
    assert second["total_points"] == 4.0
    assert second["ai_info"]["generated"] is True
    assert second["ai_info"]["generated_at"] == _TIMESTAMP_2
    assert second["ai_info"]["validated"] is True


def test_get_rubric_detail_matches_list(env: ContentEnv) -> None:
    """GET /rubrics/{id}：与列表项一致并通过 schema 校验。"""
    listed = _get_json(env.client, "/api/v1/rubrics", limit=200)
    assert len(listed["items"]) == 2
    for item in listed["items"]:
        response = env.client.get(f"/api/v1/rubrics/{item['id']}")
        assert response.status_code == 200, response.text
        detail = response.json()
        _assert_rubric_schema(detail)
        assert detail == item


def test_list_rubrics_filters_by_question_id_and_status(env: ContentEnv) -> None:
    """question_id 精确过滤；status 六枚举过滤；组合条件取交集。"""
    by_question = _get_json(env.client, "/api/v1/rubrics", question_id=QUESTION_1)
    assert [item["id"] for item in by_question["items"]] == [RUBRIC_1]
    assert by_question["next_cursor"] is None
    assert _get_json(env.client, "/api/v1/rubrics", question_id=QUESTION_2)["items"][0]["id"] == (
        RUBRIC_2
    )
    missing = _get_json(env.client, "/api/v1/rubrics", question_id="q_s2test_missing")
    assert missing == {"items": [], "next_cursor": None, "total": 0}

    expected_by_status: dict[str, list[str]] = {
        "draft": [RUBRIC_1],
        "approved": [RUBRIC_2],
        "pending_review": [],
        "approved_with_changes": [],
        "rejected": [],
        "archived": [],
    }
    for status_value, expected in expected_by_status.items():
        payload = _get_json(env.client, "/api/v1/rubrics", status=status_value)
        assert [item["id"] for item in payload["items"]] == expected, status_value
        assert payload["next_cursor"] is None
        for item in payload["items"]:
            _assert_rubric_schema(item)

    combo = _get_json(env.client, "/api/v1/rubrics", question_id=QUESTION_2, status="approved")
    assert [item["id"] for item in combo["items"]] == [RUBRIC_2]
    empty_combo = _get_json(
        env.client, "/api/v1/rubrics", question_id=QUESTION_1, status="approved"
    )
    assert empty_combo == {"items": [], "next_cursor": None, "total": 0}


def test_list_rubrics_cursor_pagination(env: ContentEnv) -> None:
    """limit 1..200、id 升序游标分页：cursor 为上一页最后一项 id，末页 next_cursor=null。"""
    page1 = _get_json(env.client, "/api/v1/rubrics", limit=1)
    assert [item["id"] for item in page1["items"]] == [RUBRIC_2]
    assert page1["next_cursor"] == RUBRIC_2
    _assert_rubric_schema(page1["items"][0])

    page2 = _get_json(env.client, "/api/v1/rubrics", limit=1, cursor=page1["next_cursor"])
    assert [item["id"] for item in page2["items"]] == [RUBRIC_1]
    assert page2["next_cursor"] is None

    full = _get_json(env.client, "/api/v1/rubrics", limit=2)
    assert [item["id"] for item in full["items"]] == [RUBRIC_2, RUBRIC_1]
    assert full["next_cursor"] is None

    max_page = _get_json(env.client, "/api/v1/rubrics", limit=200)
    assert [item["id"] for item in max_page["items"]] == [RUBRIC_2, RUBRIC_1]
    assert max_page["next_cursor"] is None

    after_last = _get_json(env.client, "/api/v1/rubrics", cursor=RUBRIC_1)
    assert after_last == {"items": [], "next_cursor": None, "total": 2}

    filtered = _get_json(env.client, "/api/v1/rubrics", status="draft", limit=1)
    assert [item["id"] for item in filtered["items"]] == [RUBRIC_1]
    assert filtered["next_cursor"] is None


def test_get_rubric_not_found_uses_unified_error(env: ContentEnv) -> None:
    """不存在的 rubric → 404 RUBRIC_NOT_FOUND，details={}，无内部信息泄露。"""
    for rubric_id in (
        "rb-s2test-missing",
        "not-an-id",
        "rb-s2test-缺失",
        "rb'; DROP TABLE rubrics; --",
    ):
        response = env.client.get(f"/api/v1/rubrics/{quote(rubric_id, safe='')}")
        _assert_error(response, 404, "RUBRIC_NOT_FOUND")
    # 注入片段不会破坏数据
    still_there = _get_json(env.client, "/api/v1/rubrics")
    assert [item["id"] for item in still_there["items"]] == [RUBRIC_2, RUBRIC_1]


# ---------------------------------------------------------------------------
# C. question-types 读接口
# ---------------------------------------------------------------------------


def test_list_question_types_returns_schema_valid_items(env: ContentEnv) -> None:
    """GET /question-types：2 条、id 升序、19 字段 schema 合法、JSON 列解码为对象。"""
    response = env.client.get("/api/v1/question-types")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"items", "next_cursor", "total"}
    assert payload["total"] == 2
    assert payload["next_cursor"] is None
    ids = [item["id"] for item in payload["items"]]
    assert ids == sorted([QUESTION_TYPE_1, QUESTION_TYPE_2]) == [QUESTION_TYPE_2, QUESTION_TYPE_1]
    for item in payload["items"]:
        _assert_question_type_schema(item)
    by_id = {item["id"]: item for item in payload["items"]}
    first = by_id[QUESTION_TYPE_1]
    assert first["name"] == "匀变速直线运动位移计算（解答题）"
    assert first["status"] == "draft" and first["version"] == 1
    assert first["applicable_forms"] == ["solution", "experiment"]
    assert first["typical_question_ids"] == [QUESTION_1, QUESTION_2]
    assert first["similarity_points"]["common_traps"] == [
        "漏写单位",
        "计数点时间间隔未换算为 0.1 s",
    ]
    assert [step["step"] for step in first["solution_flow"]] == [1, 2, 3]
    assert first["solution_flow"][2]["pitfall"] is None
    assert first["difficulty_range"] == {"min": "basic", "max": "medium"}
    assert first["exam_frequency"] == "medium"
    assert first["ai_info"]["generated"] is False
    assert first["created_at"] == _TIMESTAMP_1 and first["updated_at"] == _TIMESTAMP_1
    second = by_id[QUESTION_TYPE_2]
    assert second["status"] == "approved" and second["version"] == 1
    assert second["ai_info"]["generated"] is True
    assert second["ai_info"]["generated_at"] == _TIMESTAMP_2


def test_get_question_type_detail_matches_list(env: ContentEnv) -> None:
    """GET /question-types/{id}：与列表项一致并通过 schema 校验。"""
    listed = _get_json(env.client, "/api/v1/question-types", limit=200)
    assert len(listed["items"]) == 2
    for item in listed["items"]:
        response = env.client.get(f"/api/v1/question-types/{item['id']}")
        assert response.status_code == 200, response.text
        detail = response.json()
        _assert_question_type_schema(detail)
        assert detail == item


def test_list_question_types_filters_by_status(env: ContentEnv) -> None:
    """status 六枚举过滤：draft/approved 各命中一条，其余为空。"""
    expected_by_status: dict[str, list[str]] = {
        "draft": [QUESTION_TYPE_1],
        "approved": [QUESTION_TYPE_2],
        "pending_review": [],
        "approved_with_changes": [],
        "rejected": [],
        "archived": [],
    }
    for status_value, expected in expected_by_status.items():
        payload = _get_json(env.client, "/api/v1/question-types", status=status_value)
        assert [item["id"] for item in payload["items"]] == expected, status_value
        assert payload["next_cursor"] is None
        for item in payload["items"]:
            _assert_question_type_schema(item)


def test_list_question_types_cursor_pagination(env: ContentEnv) -> None:
    """limit/cursor 游标分页：limit=1 两页取完，末页 next_cursor=null。"""
    page1 = _get_json(env.client, "/api/v1/question-types", limit=1)
    assert [item["id"] for item in page1["items"]] == [QUESTION_TYPE_2]
    assert page1["next_cursor"] == QUESTION_TYPE_2
    _assert_question_type_schema(page1["items"][0])

    page2 = _get_json(env.client, "/api/v1/question-types", limit=1, cursor=page1["next_cursor"])
    assert [item["id"] for item in page2["items"]] == [QUESTION_TYPE_1]
    assert page2["next_cursor"] is None

    full = _get_json(env.client, "/api/v1/question-types", limit=2)
    assert [item["id"] for item in full["items"]] == [QUESTION_TYPE_2, QUESTION_TYPE_1]
    assert full["next_cursor"] is None

    after_last = _get_json(env.client, "/api/v1/question-types", cursor=QUESTION_TYPE_1)
    assert after_last == {"items": [], "next_cursor": None, "total": 2}

    filtered = _get_json(env.client, "/api/v1/question-types", status="draft", limit=1)
    assert [item["id"] for item in filtered["items"]] == [QUESTION_TYPE_1]
    assert filtered["next_cursor"] is None


def test_get_question_type_not_found_uses_unified_error(env: ContentEnv) -> None:
    """不存在的题型卡 → 404 QUESTION_TYPE_NOT_FOUND，details={}，无内部信息泄露。"""
    for question_type_id in (
        "qt-s2test-missing",
        "not-an-id",
        "qt-s2test-缺失",
        "qt'; DROP TABLE question_types; --",
    ):
        response = env.client.get(f"/api/v1/question-types/{quote(question_type_id, safe='')}")
        _assert_error(response, 404, "QUESTION_TYPE_NOT_FOUND")
    still_there = _get_json(env.client, "/api/v1/question-types")
    assert [item["id"] for item in still_there["items"]] == [QUESTION_TYPE_2, QUESTION_TYPE_1]


# ---------------------------------------------------------------------------
# D. 参数校验、公开读与 OpenAPI
# ---------------------------------------------------------------------------


def test_invalid_query_parameters_return_unified_422(env: ContentEnv) -> None:
    """非法 status（非六枚举）/越界 limit（不在 1..200）→ 422 VALIDATION_ERROR。"""
    bad_params: tuple[dict[str, str], ...] = (
        {"status": "bogus"},
        {"status": "APPROVED"},
        {"status": ""},
        {"limit": "0"},
        {"limit": "201"},
        {"limit": "-1"},
        {"limit": "abc"},
        {"limit": "1.5"},
        {"limit": ""},
    )
    for path in ("/api/v1/rubrics", "/api/v1/question-types"):
        for params in bad_params:
            response = env.client.get(path, params=params)
            _assert_error(response, 422, "VALIDATION_ERROR")
    # 非法请求不修改数据、不影响后续合法读取
    assert len(_get_json(env.client, "/api/v1/rubrics")["items"]) == 2
    assert len(_get_json(env.client, "/api/v1/question-types")["items"]) == 2


def test_public_reads_do_not_require_authentication(env: ContentEnv) -> None:
    """公开读：不带凭证可读；带无效/非 Bearer Authorization 头也不报错（不读取身份）。"""
    paths = (
        "/api/v1/rubrics",
        f"/api/v1/rubrics/{RUBRIC_1}",
        "/api/v1/question-types",
        f"/api/v1/question-types/{QUESTION_TYPE_1}",
    )
    for path in paths:
        for headers in (
            {},
            {"Authorization": "Bearer invalid-token"},
            {"Authorization": "Basic abc"},
        ):
            response = env.client.get(path, headers=headers)
            assert response.status_code == 200, (path, headers, response.text)


def test_runtime_openapi_exposes_read_only_content_operations(env: ContentEnv) -> None:
    """运行时 OpenAPI：S2 只读 GET 操作保持（无 security、422 引用 ErrorResponse）。

    S3 起（2026-12-31）同一路径新增写操作（POST 创建草稿 / PATCH 更新草稿，需 Bearer）；
    这里只收紧 GET 的既有契约，允许同路径出现写方法。
    """
    response = env.client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    assert {"get", "post"} <= set(paths["/api/v1/rubrics"])
    assert {"get", "patch"} <= set(paths["/api/v1/rubrics/{rubric_id}"])
    assert {"get", "post"} <= set(paths["/api/v1/question-types"])
    assert {"get", "patch"} <= set(paths["/api/v1/question-types/{question_type_id}"])
    expected_tags = {
        "/api/v1/rubrics": "rubrics",
        "/api/v1/rubrics/{rubric_id}": "rubrics",
        "/api/v1/question-types": "question-types",
        "/api/v1/question-types/{question_type_id}": "question-types",
    }
    for path, tag in expected_tags.items():
        operation = paths[path]["get"]
        assert operation["tags"] == [tag]
        assert "security" not in operation
        responses = operation["responses"]
        assert "200" in responses
        assert (
            responses["422"]["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/ErrorResponse"
        )
    rubric_params = {
        param["name"]: param["schema"] for param in paths["/api/v1/rubrics"]["get"]["parameters"]
    }
    assert list(rubric_params) == ["question_id", "status", "limit", "cursor"]
    assert rubric_params["limit"]["default"] == 50
    assert rubric_params["limit"]["minimum"] == 1
    assert rubric_params["limit"]["maximum"] == 200
    question_type_params = {
        param["name"]: param["schema"]
        for param in paths["/api/v1/question-types"]["get"]["parameters"]
    }
    assert list(question_type_params) == ["status", "limit", "cursor"]
    assert question_type_params["limit"]["default"] == 50
    assert question_type_params["limit"]["minimum"] == 1
    assert question_type_params["limit"]["maximum"] == 200


# ---------------------------------------------------------------------------
# E. 把关台联调（不改把关台代码，只测流转与读回）
# ---------------------------------------------------------------------------


def test_rubric_review_flow_member_submit_admin_approve_then_read(env: ContentEnv) -> None:
    """member submit → member decide 403 → admin decide approved → GET approved 且 version+2。"""
    admin_user = _register(env.client, _ADMIN_1_NAME)
    member_user = _register(env.client, _MEMBER_1_NAME)
    assert admin_user["role"] == "admin"  # 首个注册用户为 admin
    assert member_user["role"] == "member"
    admin_headers = _login(env.client, _ADMIN_1_NAME)
    member_headers = _login(env.client, _MEMBER_1_NAME)

    before = _get_json(env.client, f"/api/v1/rubrics/{RUBRIC_1}")
    assert before["status"] == "draft" and before["version"] == 1

    submitted = _review(env.client, "rubric", RUBRIC_1, "submit", member_headers)
    assert submitted.status_code == 200, submitted.text
    submitted_body = submitted.json()
    assert submitted_body["target_type"] == "rubric"
    assert submitted_body["target_id"] == RUBRIC_1
    assert submitted_body["status"] == "pending_review"
    assert submitted_body["version"] == 2
    assert submitted_body["audit_log"]["action"] == "submit_review"
    assert submitted_body["audit_log"]["submitted_by"] == member_user["id"]

    # member 不能审核（角色不足）→ 403 FORBIDDEN，状态/版本不变
    denied = _review(
        env.client, "rubric", RUBRIC_1, "decide", member_headers, {"decision": "approved"}
    )
    _assert_error(denied, 403, "FORBIDDEN")
    mid = _get_json(env.client, f"/api/v1/rubrics/{RUBRIC_1}")
    assert mid["status"] == "pending_review" and mid["version"] == 2

    decided = _review(
        env.client, "rubric", RUBRIC_1, "decide", admin_headers, {"decision": "approved"}
    )
    assert decided.status_code == 200, decided.text
    decided_body = decided.json()
    assert decided_body["status"] == "approved"
    assert decided_body["version"] == 3
    assert decided_body["audit_log"]["action"] == "approve"
    assert decided_body["audit_log"]["decision"] == "approved"
    assert decided_body["audit_log"]["reviewed_by"] == admin_user["id"]

    after_response = env.client.get(f"/api/v1/rubrics/{RUBRIC_1}")
    assert after_response.status_code == 200, after_response.text
    after = after_response.json()
    _assert_rubric_schema(after)
    assert after["status"] == "approved"
    assert after["version"] == before["version"] + 2 == 3
    assert _parse_utc_iso(after["updated_at"]) >= _parse_utc_iso(before["updated_at"])
    # 审核流转只改 status/version/updated_at，评分内容与 AI 信息不变
    for key in (
        "id",
        "question_id",
        "scoring_points",
        "total_points",
        "basis_sources",
        "ai_info",
        "created_at",
    ):
        assert after[key] == before[key], key

    approved_list = _get_json(env.client, "/api/v1/rubrics", status="approved")
    assert [item["id"] for item in approved_list["items"]] == sorted([RUBRIC_1, RUBRIC_2])
    pending_list = _get_json(env.client, "/api/v1/reviews/pending", target_type="rubric")
    assert pending_list["items"] == []
    logs = _get_json(
        env.client, "/api/v1/reviews/audit-logs", target_type="rubric", target_id=RUBRIC_1
    )
    assert {log["action"] for log in logs["items"]} == {"submit_review", "approve"}
    approve_log = next(log for log in logs["items"] if log["action"] == "approve")
    assert approve_log["reviewed_by"] == admin_user["id"]
    assert approve_log["decision"] == "approved"


def test_question_type_review_flow_member_submit_admin_approve_then_read(
    env: ContentEnv,
) -> None:
    """question_type 同理：member submit → member decide 403 → admin decide → GET approved。"""
    admin_user = _register(env.client, _ADMIN_1_NAME)
    member_user = _register(env.client, _MEMBER_1_NAME)
    assert admin_user["role"] == "admin"
    assert member_user["role"] == "member"
    admin_headers = _login(env.client, _ADMIN_1_NAME)
    member_headers = _login(env.client, _MEMBER_1_NAME)

    before = _get_json(env.client, f"/api/v1/question-types/{QUESTION_TYPE_1}")
    assert before["status"] == "draft" and before["version"] == 1

    submitted = _review(env.client, "question_type", QUESTION_TYPE_1, "submit", member_headers)
    assert submitted.status_code == 200, submitted.text
    submitted_body = submitted.json()
    assert submitted_body["target_type"] == "question_type"
    assert submitted_body["target_id"] == QUESTION_TYPE_1
    assert submitted_body["status"] == "pending_review"
    assert submitted_body["version"] == 2
    assert submitted_body["audit_log"]["submitted_by"] == member_user["id"]

    denied = _review(
        env.client,
        "question_type",
        QUESTION_TYPE_1,
        "decide",
        member_headers,
        {"decision": "approved"},
    )
    _assert_error(denied, 403, "FORBIDDEN")
    mid = _get_json(env.client, f"/api/v1/question-types/{QUESTION_TYPE_1}")
    assert mid["status"] == "pending_review" and mid["version"] == 2

    decided = _review(
        env.client,
        "question_type",
        QUESTION_TYPE_1,
        "decide",
        admin_headers,
        {"decision": "approved"},
    )
    assert decided.status_code == 200, decided.text
    decided_body = decided.json()
    assert decided_body["status"] == "approved"
    assert decided_body["version"] == 3
    assert decided_body["audit_log"]["reviewed_by"] == admin_user["id"]

    after = _get_json(env.client, f"/api/v1/question-types/{QUESTION_TYPE_1}")
    _assert_question_type_schema(after)
    assert after["status"] == "approved"
    assert after["version"] == before["version"] + 2 == 3
    for key in (
        "id",
        "name",
        "subject",
        "applicable_forms",
        "knowledge_points",
        "thinking_methods",
        "question_signals",
        "similarity_points",
        "solution_flow",
        "pitfalls_and_norms",
        "difficulty_range",
        "exam_frequency",
        "typical_question_ids",
        "sources",
        "ai_info",
        "created_at",
    ):
        assert after[key] == before[key], key

    approved_list = _get_json(env.client, "/api/v1/question-types", status="approved")
    assert [item["id"] for item in approved_list["items"]] == sorted(
        [QUESTION_TYPE_1, QUESTION_TYPE_2]
    )
    pending_list = _get_json(env.client, "/api/v1/reviews/pending", target_type="question_type")
    assert pending_list["items"] == []


def test_admin_self_review_is_forbidden_and_second_admin_can_approve(
    env: ContentEnv,
) -> None:
    """自审 403 SELF_REVIEW_FORBIDDEN；另一位 admin（SQL 提升角色）审核通过。"""
    first_admin = _register(env.client, _ADMIN_1_NAME)
    second_user = _register(env.client, _ADMIN_2_NAME)
    assert first_admin["role"] == "admin"
    assert second_user["role"] == "member"  # 首个用户之后注册默认 member

    # 直接 SQL 把第二个用户提升为 admin（参考 test_reviews_api.py 的 seed_user 范式）
    conn = _open_db(env.db_path)
    try:
        conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (second_user["id"],))
    finally:
        conn.close()

    first_headers = _login(env.client, _ADMIN_1_NAME)
    second_headers = _login(env.client, _ADMIN_2_NAME)
    me = env.client.get("/api/v1/auth/me", headers=second_headers)
    assert me.status_code == 200 and me.json()["role"] == "admin"

    # 追加一条 draft rubric（绑定 QUESTION_3）作为自审场景的目标
    conn = _open_db(env.db_path)
    try:
        _insert_rubric(
            conn,
            _rubric_payload(
                RUBRIC_SELF, QUESTION_3, status="draft", total_points=5.0, timestamp=_TIMESTAMP_3
            ),
        )
    finally:
        conn.close()
    before = _get_json(env.client, f"/api/v1/rubrics/{RUBRIC_SELF}")
    assert before["status"] == "draft" and before["version"] == 1

    # admin 也可以提交（把关台：member 与 admin 均可提交）
    submitted = _review(env.client, "rubric", RUBRIC_SELF, "submit", first_headers)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending_review"
    assert submitted.json()["audit_log"]["submitted_by"] == first_admin["id"]

    # 提交人本人（admin）审核自己提交的条目 → 403 SELF_REVIEW_FORBIDDEN
    self_decide = _review(
        env.client, "rubric", RUBRIC_SELF, "decide", first_headers, {"decision": "approved"}
    )
    _assert_error(self_decide, 403, "SELF_REVIEW_FORBIDDEN")
    mid = _get_json(env.client, f"/api/v1/rubrics/{RUBRIC_SELF}")
    assert mid["status"] == "pending_review" and mid["version"] == 2

    # 另一位 admin 可以审核通过
    decided = _review(
        env.client, "rubric", RUBRIC_SELF, "decide", second_headers, {"decision": "approved"}
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    assert decided.json()["version"] == 3
    assert decided.json()["audit_log"]["reviewed_by"] == second_user["id"]
    after = _get_json(env.client, f"/api/v1/rubrics/{RUBRIC_SELF}")
    _assert_rubric_schema(after)
    assert after["status"] == "approved"
    assert after["version"] == before["version"] + 2 == 3


# ---------------------------------------------------------------------------
# F. 题目详情的内联关联
# ---------------------------------------------------------------------------


def test_question_detail_exposes_linked_rubric_and_question_types(env: ContentEnv) -> None:
    """GET /questions/{id} 的 rubric/question_types 与独立读接口返回的关联一致。"""
    response = env.client.get(f"/api/v1/questions/{QUESTION_1}")
    assert response.status_code == 200, response.text
    question = response.json()
    rubric = _get_json(env.client, f"/api/v1/rubrics/{RUBRIC_1}")
    _assert_rubric_schema(rubric)
    assert question["rubric"]["rubric_id"] == rubric["id"] == RUBRIC_1
    assert question["rubric"]["total_points"] == rubric["total_points"] == 6.0
    assert question["rubric"]["scoring_points"] == rubric["scoring_points"]
    assert question["question_types"] == [QUESTION_TYPE_1, QUESTION_TYPE_2]
    question_type = _get_json(env.client, f"/api/v1/question-types/{QUESTION_TYPE_1}")
    _assert_question_type_schema(question_type)
    assert QUESTION_1 in question_type["typical_question_ids"]
