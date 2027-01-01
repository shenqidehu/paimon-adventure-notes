"""TASK-S3-01-A（s3-content）：rubric / question_type 草稿写接口离线测试。

全部数据库文件落在 pytest 的 ``tmp_path``（``s3-content-write-test.db``）；不读写真实
``server/data/``、``corpus/`` 与资料目录。写路由用真实 Bearer 会话语义（测试 helper 直接
SQL 写入 ``users`` + ``sessions``：token 为 ``test-token-<user_id>``、库中只存 SHA-256
摘要、``expires_at`` 远期，与 ``test_teaching_paths.py`` 同口径）。

覆盖：请求模型（必填/默认/严格 extra/显式 null/枚举/子字段齐全）、业务校验（采分点总分、
重复采分点 ID、流程步号连续、难度区间顺序）、草稿创建（POST 201，draft/version=1/审计）、
部分更新（PATCH 200，字段替换、version 递增、空 PATCH 400、未知字段 422）、权限（未认证
401、member 与 admin 均可写草稿、审核仍仅 admin 且禁自审走既有把关台）、状态门禁（只有
draft/rejected 可编辑；pending_review/approved/archived 409 CONTENT_NOT_EDITABLE）、
引用校验（question_id 不存在 422、重复绑定 409、解绑 null）、版本冲突兜底（既有同题历史
版本 → 409 RUBRIC_CONFLICT）、失败回滚（数据/版本/审计不变）、审计记录（创建/更新各一行，
失败不写）、S2 读接口不破坏（GET 公开可读、10/19 字段不变）、运行时 OpenAPI 暴露新写路由
且 422 引用统一 ``ErrorResponse``。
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
from pydantic import ValidationError

from app.db import apply_migrations, connect
from app.db.transaction import transaction
from app.errors import ConflictError, UnprocessableError
from app.repositories import s3_content as repo
from app.repositories.question_types import QUESTION_TYPE_COLUMNS
from app.repositories.rubrics import RUBRIC_COLUMNS
from app.schemas.question_types import QuestionTypeOut
from app.schemas.rubrics import RubricOut
from app.schemas.s3_content import (
    DIFFICULTY_ORDER,
    QuestionTypeCreate,
    QuestionTypeUpdate,
    RubricCreate,
    RubricUpdate,
)

_DB_FILE = "s3-content-write-test.db"
_TIMESTAMP = "2026-12-31T00:00:00.000+00:00"
_OLD_TIMESTAMP = "2020-01-01T00:00:00.000+00:00"
_ADMIN_ID = "usr_s3_admin"
_MEMBER_ID = "usr_s3_member"
_QUESTION_1 = "q_s3write_01"
_QUESTION_2 = "q_s3write_02"
_MISSING_ID = "q_s3write_missing"

UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
RUBRIC_ID_RE = re.compile(r"^rb_[0-9a-f]{32}$")
QUESTION_TYPE_ID_RE = re.compile(r"^qt_[0-9a-f]{32}$")
AUDIT_ID_RE = re.compile(r"^al_[0-9a-f]{32}$")

REVIEW_STATUSES: tuple[str, ...] = (
    "draft",
    "pending_review",
    "approved",
    "approved_with_changes",
    "rejected",
    "archived",
)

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
    "UNIQUE constraint",
    "CHECK constraint",
    "NOT NULL constraint",
    "FOREIGN KEY constraint",
    "sqlite_master",
)


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


def _open_db(db_path: Path) -> sqlite3.Connection:
    """打开 tmp_path 下的独立 SQLite 连接并应用迁移（幂等；供测试直查/直插）。"""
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


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径、表名或框架内部路径。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error(
    response: httpx.Response,
    status_code: int,
    code: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """断言统一错误格式、状态码、错误码、英文短句与无内部泄露，返回 ``error`` 字典。

    ``details`` 为 None 时只断言 details 是 dict；给出时断言完全相等。
    """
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
    assert isinstance(error["details"], dict)
    if details is not None:
        assert error["details"] == details
    _assert_no_internal_leak(response)
    return error


def _assert_rubric_out(item: dict[str, Any]) -> None:
    """断言评分细则响应符合 RubricOut、10 字段恰好、ID/时间/版本约束。"""
    RubricOut.model_validate(item)
    assert set(item) == set(RUBRIC_COLUMNS)
    assert len(item) == 10
    assert RUBRIC_ID_RE.match(item["id"]), item["id"]
    assert item["status"] in REVIEW_STATUSES
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    _utc_iso(item["created_at"])
    _utc_iso(item["updated_at"])


def _assert_question_type_out(item: dict[str, Any]) -> None:
    """断言题型卡响应符合 QuestionTypeOut、19 字段恰好、ID/时间/版本约束。"""
    QuestionTypeOut.model_validate(item)
    assert set(item) == set(QUESTION_TYPE_COLUMNS)
    assert len(item) == 19
    assert QUESTION_TYPE_ID_RE.match(item["id"]), item["id"]
    assert item["status"] in REVIEW_STATUSES
    assert isinstance(item["version"], int) and not isinstance(item["version"], bool)
    assert item["version"] >= 1
    _utc_iso(item["created_at"])
    _utc_iso(item["updated_at"])


def _scoring_points(first: float = 2.0, second: float = 4.0) -> list[dict[str, Any]]:
    """返回两个自建采分点（分值和 = ``first + second``，非真实评分参考）。"""
    return [
        {
            "id": "sp-01",
            "description": "自建采分点：写出位移公式",
            "points": first,
            "award_conditions": "写出正确的位移公式",
            "deduction_conditions": None,
            "norm_requirements": "物理量符号与题设一致",
        },
        {
            "id": "sp-02",
            "description": "自建采分点：代入数据并得出结果",
            "points": second,
            "award_conditions": "代入正确、结果与单位正确",
            "deduction_conditions": "结果正确但漏写单位扣 1 分",
            "norm_requirements": "写明结果大小与方向",
        },
    ]


def _ai_info(*, generated: bool = False) -> dict[str, Any]:
    """返回完整合法的 ``ai_info`` 子对象（六个子字段齐全）。"""
    if generated:
        return {
            "generated": True,
            "model": "s3-test-model",
            "prompt_version": "s3-test-prompt-v1",
            "generated_at": _TIMESTAMP,
            "validated": True,
            "notes": "自建测试数据（非真实评分参考）",
        }
    return {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }


def _rubric_payload(**overrides: Any) -> dict[str, Any]:
    """最小合法 RubricCreate 请求体（``overrides`` 覆盖或补充字段）。"""
    payload: dict[str, Any] = {
        "scoring_points": _scoring_points(),
        "total_points": 6.0,
        "basis_sources": ["src-s3write-self"],
    }
    payload.update(overrides)
    return payload


def _qtype_required_payload(**overrides: Any) -> dict[str, Any]:
    """最小合法 QuestionTypeCreate 请求体（只给必填字段，其余走默认）。"""
    payload: dict[str, Any] = {
        "name": "自建题型卡：匀变速直线运动位移计算",
        "subject": "physics",
        "similarity_points": {
            "stem_structure": "已知初速度、加速度与时间，求位移",
            "known_asked": "已知初速度、加速度、时间，求位移",
            "key_conditions": "加速度恒定",
            "asking_style": "求某段时间内的位移",
            "common_traps": ["漏写单位"],
        },
        "pitfalls_and_norms": {
            "common_mistakes": ["位移公式漏项"],
            "normative_requirements": ["写出公式与代入过程", "结果写明单位"],
        },
        "difficulty_range": {"min": "basic", "max": "medium"},
        "exam_frequency": "medium",
    }
    payload.update(overrides)
    return payload


def _qtype_full_payload(**overrides: Any) -> dict[str, Any]:
    """完整 QuestionTypeCreate 请求体（全部 14 个可创建字段；自建测试数据）。"""
    payload: dict[str, Any] = {
        "name": "自建题型卡：匀变速直线运动位移计算（完整）",
        "subject": "physics",
        "applicable_forms": ["solution", "experiment"],
        "knowledge_points": ["kn-s3write-01", "kn-s3write-02"],
        "thinking_methods": ["公式法", "图像法"],
        "question_signals": ["已知初速度、加速度与时间", "纸带相邻计数点距离"],
        "similarity_points": {
            "stem_structure": "给出初速度、加速度与时间，求位移",
            "known_asked": "已知 v0、a、t，求 x",
            "key_conditions": "加速度恒定；计数点时间间隔换算正确",
            "asking_style": "求物体在前 t s 内的位移大小",
            "common_traps": ["漏写单位", "时间间隔未换算"],
        },
        "solution_flow": [
            {
                "step": 1,
                "action": "选用位移公式",
                "basis": "匀变速直线运动位移公式",
                "pitfall": "注意加速度方向与正方向的规定",
            },
            {
                "step": 2,
                "action": "代入数据并统一单位",
                "basis": "题给条件",
                "pitfall": "单位换算出错",
            },
            {
                "step": 3,
                "action": "写出结果与方向",
                "basis": "运算结果",
                "pitfall": None,
            },
        ],
        "pitfalls_and_norms": {
            "common_mistakes": ["漏写单位", "位移公式漏项"],
            "normative_requirements": ["结果写明单位", "写出公式与代入过程"],
        },
        "difficulty_range": {"min": "basic", "max": "gaokao_final"},
        "exam_frequency": "high",
        "typical_question_ids": [_QUESTION_1],
        "sources": ["src-s3write-self"],
    }
    payload.update(overrides)
    return payload


def _seed_user(db_path: Path, user_id: str, *, role: str) -> dict[str, str]:
    """直接 SQL 写入测试用户与确定性会话，返回 Bearer 请求头。"""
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


def _seed_question(db_path: Path, question_id: str, index: int) -> None:
    """直接 SQL 插入一条自建 approved 题目（供 rubric 绑定/引用校验用）。"""
    now = _TIMESTAMP
    stem = {"text": f"自建题目题干 {index}（仅用于 S3 写接口测试）", "latex": [], "figure_refs": []}
    conn = _open_db(db_path)
    try:
        conn.execute(
            "INSERT INTO questions (id, subject, question_form, stem, options, answer, analysis, "
            "rubric, question_types, difficulty, sources, ai_info, status, content_hash, "
            "original_image_refs, version, created_at, updated_at) "
            "VALUES (?, 'physics', 'solution', ?, '[]', ?, ?, ?, '[]', 'basic', '[]', ?, "
            "'approved', ?, '[]', 1, ?, ?)",
            (
                question_id,
                _json_text(stem),
                f"自建题目答案 {index}",
                _json_text({"steps": [], "note": None}),
                _json_text({"rubric_id": None, "total_points": None, "scoring_points": []}),
                _json_text(_ai_info()),
                hashlib.sha256(question_id.encode("utf-8")).hexdigest(),
                now,
                now,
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
    """指向 tmp_path 独立数据库的 TestClient，并预置 admin/member 与两道自建题。"""
    from app.main import create_app

    db_path = tmp_path / _DB_FILE
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    _seed_question(db_path, _QUESTION_1, 1)
    _seed_question(db_path, _QUESTION_2, 2)
    admin_headers = _seed_user(db_path, _ADMIN_ID, role="admin")
    member_headers = _seed_user(db_path, _MEMBER_ID, role="member")
    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client,
            db_path=db_path,
            admin=admin_headers,
            member=member_headers,
        )


def _create_rubric(
    env: SimpleNamespace, headers: dict[str, str] | None, **overrides: Any
) -> dict[str, Any]:
    """POST 创建评分细则，断言 201 并返回校验过的 JSON。"""
    response = env.client.post(
        "/api/v1/rubrics", json=_rubric_payload(**overrides), headers=headers
    )
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_rubric_out(data)
    return data


def _create_qtype(
    env: SimpleNamespace, headers: dict[str, str] | None, **overrides: Any
) -> dict[str, Any]:
    """POST 创建题型卡，断言 201 并返回校验过的 JSON。"""
    payload = _qtype_required_payload(**overrides)
    response = env.client.post("/api/v1/question-types", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    _assert_question_type_out(data)
    return data


def _rubric_row(db_path: Path, rubric_id: str) -> dict[str, Any]:
    """直接 SQL 读取评分细则原始行（JSON 列保持文本）。"""
    conn = _open_db(db_path)
    try:
        row = conn.execute("SELECT * FROM rubrics WHERE id = ?", (rubric_id,)).fetchone()
        assert row is not None
        return dict(row)
    finally:
        conn.close()


def _qtype_row(db_path: Path, question_type_id: str) -> dict[str, Any]:
    """直接 SQL 读取题型卡原始行（JSON 列保持文本）。"""
    conn = _open_db(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM question_types WHERE id = ?", (question_type_id,)
        ).fetchone()
        assert row is not None
        return dict(row)
    finally:
        conn.close()


def _audit_rows(db_path: Path, target_type: str, target_id: str) -> list[dict[str, Any]]:
    """直接 SQL 读取某目标的审计记录（按插入顺序，``details`` 已反序列化）。"""
    conn = _open_db(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE target_type = ? AND target_id = ? ORDER BY rowid ASC",
            (target_type, target_id),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item["details"])
            result.append(item)
        return result
    finally:
        conn.close()


def _counts(db_path: Path) -> dict[str, int]:
    """统计写接口相关表的行数（用于断言失败/只读不写）。"""
    conn = _open_db(db_path)
    try:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("rubrics", "question_types", "audit_logs", "questions", "users")
        }
    finally:
        conn.close()


def _submit(
    env: SimpleNamespace, target_type: str, target_id: str, headers: dict[str, str]
) -> dict[str, Any]:
    """调用既有把关台 submit，断言 200 并返回 JSON。"""
    response = env.client.post(f"/api/v1/reviews/{target_type}/{target_id}/submit", headers=headers)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _decide(
    env: SimpleNamespace,
    target_type: str,
    target_id: str,
    decision: str,
    headers: dict[str, str],
) -> httpx.Response:
    """调用既有把关台 decide 并返回原始响应。"""
    return env.client.post(
        f"/api/v1/reviews/{target_type}/{target_id}/decide",
        headers=headers,
        json={"decision": decision, "comment": None},
    )


# ---------------------------------------------------------------------------
# A. 请求模型（Pydantic）约束
# ---------------------------------------------------------------------------


def test_rubric_create_model_defaults_and_validation() -> None:
    """RubricCreate：默认值、必填、严格 extra、非负有限分值、子字段齐全。"""
    created = RubricCreate.model_validate({"scoring_points": _scoring_points(), "total_points": 6})
    assert created.question_id is None
    assert created.basis_sources == []
    assert created.ai_info.generated is False
    assert created.ai_info.model is None
    assert created.total_points == 6.0

    with pytest.raises(ValidationError):
        RubricCreate.model_validate({"scoring_points": _scoring_points()})  # 缺 total_points
    with pytest.raises(ValidationError):
        RubricCreate.model_validate({"total_points": 6})  # 缺 scoring_points
    with pytest.raises(ValidationError):
        RubricCreate.model_validate({"scoring_points": [], "total_points": 0})  # 至少 1 个采分点
    with pytest.raises(ValidationError):
        RubricCreate.model_validate({"scoring_points": _scoring_points(), "total_points": -1})
    with pytest.raises(ValidationError):
        RubricCreate.model_validate(
            {"scoring_points": _scoring_points(), "total_points": float("nan")}
        )
    with pytest.raises(ValidationError):
        RubricCreate.model_validate(
            {"scoring_points": _scoring_points(), "total_points": 6, "question_id": ""}
        )
    for field, value in (
        ("id", "rb_forged"),
        ("status", "draft"),
        ("version", 1),
        ("created_at", _TIMESTAMP),
        ("updated_at", _TIMESTAMP),
        ("unknown", 1),
    ):
        with pytest.raises(ValidationError):
            RubricCreate.model_validate(
                {"scoring_points": _scoring_points(), "total_points": 6, field: value}
            )
    # 采分点缺任一 Schema required 子字段即拒绝（子对象不给默认）
    bad_point = dict(_scoring_points()[0])
    bad_point.pop("award_conditions")
    with pytest.raises(ValidationError):
        RubricCreate.model_validate({"scoring_points": [bad_point], "total_points": 2})
    # ai_info 显式提供时必须六个子字段齐全
    with pytest.raises(ValidationError):
        RubricCreate.model_validate(
            {
                "scoring_points": _scoring_points(),
                "total_points": 6,
                "ai_info": {"generated": False},
            }
        )


def test_rubric_update_model_null_rules_and_extra_forbid() -> None:
    """RubricUpdate：fields_set 区分未提供/显式 null；仅 question_id 可显式 null。"""
    empty = RubricUpdate.model_validate({})
    assert empty.model_fields_set == set()

    partial = RubricUpdate.model_validate({"total_points": 8})
    assert partial.model_fields_set == {"total_points"}
    assert partial.total_points == 8

    unbind = RubricUpdate.model_validate({"question_id": None})
    assert "question_id" in unbind.model_fields_set
    assert unbind.question_id is None

    for field in ("scoring_points", "total_points", "basis_sources", "ai_info"):
        with pytest.raises(ValidationError):
            RubricUpdate.model_validate({field: None})
    with pytest.raises(ValidationError):
        RubricUpdate.model_validate({"scoring_points": []})
    for field, value in (
        ("id", "rb_forged"),
        ("status", "approved"),
        ("version", 2),
        ("created_at", _TIMESTAMP),
        ("updated_at", _TIMESTAMP),
        ("unknown", 1),
    ):
        with pytest.raises(ValidationError):
            RubricUpdate.model_validate({field: value})
    # 采分点显式给出时同样要求子字段齐全
    bad_point = dict(_scoring_points()[0])
    bad_point.pop("norm_requirements")
    with pytest.raises(ValidationError):
        RubricUpdate.model_validate({"scoring_points": [bad_point], "total_points": 2})


def test_question_type_create_model_required_defaults_and_extra() -> None:
    """QuestionTypeCreate：必填 6 项、默认 8 项、严格 extra、子模型必填子字段。"""
    created = QuestionTypeCreate.model_validate(
        {
            "name": "自建题型卡",
            "subject": "physics",
            "similarity_points": _qtype_required_payload()["similarity_points"],
            "pitfalls_and_norms": _qtype_required_payload()["pitfalls_and_norms"],
            "difficulty_range": {"min": "basic", "max": "medium"},
            "exam_frequency": "medium",
        }
    )
    assert created.applicable_forms == []
    assert created.knowledge_points == []
    assert created.thinking_methods == []
    assert created.question_signals == []
    assert created.solution_flow == []
    assert created.typical_question_ids == []
    assert created.sources == []
    assert created.ai_info.generated is False
    assert created.ai_info.validated is None

    for missing in (
        "name",
        "subject",
        "similarity_points",
        "pitfalls_and_norms",
        "difficulty_range",
        "exam_frequency",
    ):
        payload = _qtype_required_payload()
        payload.pop(missing)
        with pytest.raises(ValidationError):
            QuestionTypeCreate.model_validate(payload)

    for field, value in (
        ("id", "qt_forged"),
        ("status", "draft"),
        ("version", 1),
        ("created_at", _TIMESTAMP),
        ("updated_at", _TIMESTAMP),
        ("unknown", "x"),
    ):
        with pytest.raises(ValidationError):
            QuestionTypeCreate.model_validate(_qtype_required_payload(**{field: value}))

    # 子模型缺子字段 / 非法枚举 / 非法区间值
    for bad in (
        {"similarity_points": {"stem_structure": "x"}},
        {"pitfalls_and_norms": {"common_mistakes": []}},
        {"difficulty_range": {"min": "basic"}},
        {"difficulty_range": {"min": "basic", "max": "bogus"}},
        {"exam_frequency": "bogus"},
        {"subject": "bogus"},
        {"applicable_forms": ["essay"]},
        {"name": ""},
        {"solution_flow": [{"step": 1, "action": "a", "basis": "b"}]},
        {"thinking_methods": ["ok", ""]},
    ):
        with pytest.raises(ValidationError):
            QuestionTypeCreate.model_validate(_qtype_required_payload(**bad))

    # ai_info 显式提供时必须六个子字段齐全
    with pytest.raises(ValidationError):
        QuestionTypeCreate.model_validate(_qtype_required_payload(ai_info={"generated": True}))
    # generated_at 必须是带时区的时间
    with pytest.raises(ValidationError):
        QuestionTypeCreate.model_validate(
            _qtype_required_payload(
                ai_info={**_ai_info(generated=True), "generated_at": "2026-12-31T00:00:00"}
            )
        )


def test_question_type_update_model_null_rules_and_extra_forbid() -> None:
    """QuestionTypeUpdate：全部字段可省略、均不可显式 null、拒绝未知/服务端字段。"""
    empty = QuestionTypeUpdate.model_validate({})
    assert empty.model_fields_set == set()

    partial = QuestionTypeUpdate.model_validate({"name": "新名称", "exam_frequency": "high"})
    assert partial.model_fields_set == {"name", "exam_frequency"}

    update_fields = (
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
    )
    assert set(update_fields) == set(QuestionTypeUpdate.model_fields)
    for field in update_fields:
        with pytest.raises(ValidationError):
            QuestionTypeUpdate.model_validate({field: None})
    for field, value in (
        ("id", "qt_forged"),
        ("status", "approved"),
        ("version", 3),
        ("created_at", _TIMESTAMP),
        ("updated_at", _TIMESTAMP),
        ("unknown", 1),
    ):
        with pytest.raises(ValidationError):
            QuestionTypeUpdate.model_validate({field: value})
    with pytest.raises(ValidationError):
        QuestionTypeUpdate.model_validate({"difficulty_range": {"min": "basic"}})
    with pytest.raises(ValidationError):
        QuestionTypeUpdate.model_validate({"name": ""})
    with pytest.raises(ValidationError):
        QuestionTypeUpdate.model_validate({"subject": "bogus"})


def test_models_and_constants_are_strict() -> None:
    """四个请求模型均为 extra=forbid；常量为预期值；ID 生成不可猜测且唯一。"""
    for model in (RubricCreate, RubricUpdate, QuestionTypeCreate, QuestionTypeUpdate):
        assert model.model_config["extra"] == "forbid"
    assert [item.value for item in DIFFICULTY_ORDER] == [
        "basic",
        "medium",
        "gaokao_final",
        "qiangji_reference",
        "extension",
    ]
    assert repo.EDITABLE_STATUSES == frozenset({"draft", "rejected"})
    assert "status" not in repo.RUBRIC_UPDATABLE_COLUMNS
    assert "status" not in repo.QUESTION_TYPE_UPDATABLE_COLUMNS
    assert "version" not in repo.RUBRIC_UPDATABLE_COLUMNS
    assert "version" not in repo.QUESTION_TYPE_UPDATABLE_COLUMNS
    assert set(repo.RUBRIC_UPDATABLE_COLUMNS) == {
        "question_id",
        "scoring_points",
        "total_points",
        "basis_sources",
        "ai_info",
    }
    assert len(repo.QUESTION_TYPE_UPDATABLE_COLUMNS) == 14

    rubric_ids = {repo.new_rubric_id() for _ in range(20)}
    qtype_ids = {repo.new_question_type_id() for _ in range(20)}
    audit_ids = {repo.new_audit_id() for _ in range(20)}
    assert len(rubric_ids) == 20 and all(RUBRIC_ID_RE.match(value) for value in rubric_ids)
    assert len(qtype_ids) == 20 and all(QUESTION_TYPE_ID_RE.match(value) for value in qtype_ids)
    assert len(audit_ids) == 20 and all(AUDIT_ID_RE.match(value) for value in audit_ids)


# ---------------------------------------------------------------------------
# B. 业务校验函数（跨字段规则）
# ---------------------------------------------------------------------------


def test_validate_rubric_data_rules() -> None:
    """总分必须等于采分点分值和；采分点 id 不得重复。"""
    valid = {
        "scoring_points": _scoring_points(2.0, 4.0),
        "total_points": 6.0,
    }
    repo.validate_rubric_data(valid)
    # 浮点求和误差在容差内允许
    repo.validate_rubric_data({"scoring_points": _scoring_points(0.1, 0.2), "total_points": 0.3})
    # 0 分采分点与 0 总分合法
    repo.validate_rubric_data(
        {"scoring_points": [{"id": "sp-01", "points": 0, "description": "x"}], "total_points": 0}
    )

    with pytest.raises(UnprocessableError) as excinfo:
        repo.validate_rubric_data({"scoring_points": _scoring_points(2.0, 4.0), "total_points": 7})
    assert excinfo.value.code == "VALIDATION_ERROR"
    assert excinfo.value.details == {"field": "total_points"}

    for points in ([], "not-a-list", [{"id": "sp-01", "points": True}]):
        with pytest.raises(UnprocessableError) as excinfo:
            repo.validate_rubric_data({"scoring_points": points, "total_points": 0})
        assert excinfo.value.details == {"field": "scoring_points"}

    duplicated = _scoring_points()
    duplicated[1]["id"] = duplicated[0]["id"]
    with pytest.raises(UnprocessableError) as excinfo:
        repo.validate_rubric_data({"scoring_points": duplicated, "total_points": 6})
    assert excinfo.value.details == {"field": "scoring_points"}

    empty_id = _scoring_points()
    empty_id[0]["id"] = ""
    with pytest.raises(UnprocessableError) as excinfo:
        repo.validate_rubric_data({"scoring_points": empty_id, "total_points": 6})
    assert excinfo.value.details == {"field": "scoring_points"}


def test_validate_question_type_data_rules() -> None:
    """流程 step 必须从 1 连续递增；难度 min 不得高于 max；空流程合法。"""
    valid = _qtype_full_payload()
    repo.validate_question_type_data(valid)
    repo.validate_question_type_data(
        {"solution_flow": [], "difficulty_range": {"min": "extension", "max": "extension"}}
    )
    repo.validate_question_type_data(
        {"solution_flow": [{"step": 1}], "difficulty_range": {"min": "basic", "max": "extension"}}
    )

    for flow in (
        [{"step": 2}],
        [{"step": 0}],
        [{"step": 1}, {"step": 3}],
        [{"step": 2}, {"step": 1}],
        [{"step": True}],
        [{"step": "1"}],
        "not-a-list",
    ):
        with pytest.raises(UnprocessableError) as excinfo:
            repo.validate_question_type_data(
                {"solution_flow": flow, "difficulty_range": {"min": "basic", "max": "medium"}}
            )
        assert excinfo.value.code == "VALIDATION_ERROR"
        assert excinfo.value.details == {"field": "solution_flow"}, flow

    for difficulty in (
        {"min": "extension", "max": "basic"},
        {"min": "medium", "max": "basic"},
        {"min": "basic"},
        {"min": "basic", "max": "bogus"},
        "not-a-dict",
    ):
        with pytest.raises(UnprocessableError) as excinfo:
            repo.validate_question_type_data({"solution_flow": [], "difficulty_range": difficulty})
        assert excinfo.value.code == "VALIDATION_ERROR"
        assert excinfo.value.details == {"field": "difficulty_range"}, difficulty


# ---------------------------------------------------------------------------
# C. 权限与鉴权（POST / PATCH 需要 Bearer）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/rubrics"),
        ("patch", "/api/v1/rubrics/rb_missing"),
        ("post", "/api/v1/question-types"),
        ("patch", "/api/v1/question-types/qt_missing"),
    ],
)
def test_write_routes_require_bearer(env: SimpleNamespace, method: str, path: str) -> None:
    """无凭证 / 非 Bearer / 伪造 token → 401 UNAUTHENTICATED，且不写任何数据。"""
    before = _counts(env.db_path)
    body: dict[str, Any] = (
        {
            "scoring_points": _scoring_points(),
            "total_points": 6.0,
        }
        if "rubrics" in path
        else _qtype_required_payload()
    )
    if method == "patch":
        body = {"basis_sources": ["x"]} if "rubrics" in path else {"name": "新名称"}
    for headers in (
        None,
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer forged-token"},
        {"Authorization": "Bearer test-token-" + _MEMBER_ID + "-wrong"},
    ):
        response = env.client.request(method, path, json=body, headers=headers)
        _assert_error(response, 401, "UNAUTHENTICATED", details={})
    assert _counts(env.db_path) == before


def test_member_and_admin_can_create_drafts(env: SimpleNamespace) -> None:
    """member 与 admin 均可创建草稿；审计 submitted_by 为各自用户 ID。"""
    by_member = _create_rubric(env, env.member)
    by_admin = _create_rubric(env, env.admin, question_id=_QUESTION_1)
    assert by_member["status"] == "draft" and by_admin["status"] == "draft"

    qtype_by_member = _create_qtype(env, env.member)
    qtype_by_admin = _create_qtype(env, env.admin)

    assert _audit_rows(env.db_path, "rubric", by_member["id"])[0]["submitted_by"] == _MEMBER_ID
    assert _audit_rows(env.db_path, "rubric", by_admin["id"])[0]["submitted_by"] == _ADMIN_ID
    assert (
        _audit_rows(env.db_path, "question_type", qtype_by_member["id"])[0]["submitted_by"]
        == _MEMBER_ID
    )
    assert (
        _audit_rows(env.db_path, "question_type", qtype_by_admin["id"])[0]["submitted_by"]
        == _ADMIN_ID
    )


# ---------------------------------------------------------------------------
# D. rubric：创建
# ---------------------------------------------------------------------------


def test_create_rubric_minimal_general_draft(env: SimpleNamespace) -> None:
    """member 创建通用 rubric 草稿：201、draft/version=1、默认字段、公开读回一致。"""
    response = env.client.post(
        "/api/v1/rubrics",
        json={"scoring_points": _scoring_points(), "total_points": 6},
        headers=env.member,
    )
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_rubric_out(created)
    rubric_id = created["id"]
    assert created["question_id"] is None
    assert created["scoring_points"] == _scoring_points()
    assert created["total_points"] == 6.0
    assert created["basis_sources"] == []
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["ai_info"] == _ai_info()
    assert created["created_at"] == created["updated_at"]

    # 直接读库：新行固定 draft/version=1
    row = _rubric_row(env.db_path, rubric_id)
    assert row["status"] == "draft"
    assert row["version"] == 1
    assert json.loads(row["scoring_points"]) == _scoring_points()
    assert row["question_id"] is None

    # S2 既有公开读接口立即可读，且字段仍为 10 个
    read = env.client.get(f"/api/v1/rubrics/{rubric_id}")
    assert read.status_code == 200, read.text
    _assert_rubric_out(read.json())
    assert read.json() == created
    listing = env.client.get("/api/v1/rubrics", params={"status": "draft"})
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()["items"]] == [rubric_id]


def test_create_rubric_bound_to_existing_question_and_ai_info(
    env: SimpleNamespace,
) -> None:
    """绑定已存在题目 + 完整 ai_info：201、question_id 生效、ai_info 时间序列化为 UTC 毫秒。"""
    created = _create_rubric(
        env,
        env.member,
        question_id=_QUESTION_1,
        total_points=6.0,
        basis_sources=["src-s3write-self", "src-s3write-second"],
        ai_info=_ai_info(generated=True),
    )
    assert created["question_id"] == _QUESTION_1
    assert created["basis_sources"] == ["src-s3write-self", "src-s3write-second"]
    assert created["ai_info"]["generated"] is True
    assert created["ai_info"]["model"] == "s3-test-model"
    assert created["ai_info"]["prompt_version"] == "s3-test-prompt-v1"
    assert created["ai_info"]["validated"] is True
    assert created["ai_info"]["generated_at"] == _TIMESTAMP
    assert created["status"] == "draft" and created["version"] == 1

    filtered = env.client.get("/api/v1/rubrics", params={"question_id": _QUESTION_1})
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [created["id"]]


def test_create_rubric_writes_audit_row(env: SimpleNamespace) -> None:
    """创建 rubric 在同一事务写一条 create_rubric 审计；公开审计接口可查。"""
    created = _create_rubric(env, env.member, question_id=_QUESTION_1)
    rows = _audit_rows(env.db_path, "rubric", created["id"])
    assert len(rows) == 1
    row = rows[0]
    assert AUDIT_ID_RE.match(row["id"])
    assert row["target_type"] == "rubric"
    assert row["target_id"] == created["id"]
    assert row["action"] == "create_rubric"
    assert row["submitted_by"] == _MEMBER_ID
    assert row["reviewed_by"] is None
    assert row["decision"] == "not_applicable"
    assert row["comment"] is None
    assert row["details"] == {"version": 1, "question_id": _QUESTION_1}
    assert row["target_version"] == 1
    assert row["created_at"] == created["created_at"]
    _utc_iso(row["created_at"])

    # 把关台既有审计读接口同样看到这条记录（筛选 target_type/target_id）
    response = env.client.get(
        "/api/v1/reviews/audit-logs",
        params={"target_type": "rubric", "target_id": created["id"]},
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 1 and items[0]["action"] == "create_rubric"
    assert items[0]["submitted_by"] == _MEMBER_ID


def test_create_rubric_failure_cases_write_nothing(env: SimpleNamespace) -> None:
    """引用不存在题目 422、重复绑定 409、校验失败 422、未知字段 422；均不写入新行/审计。"""
    created = _create_rubric(env, env.member, question_id=_QUESTION_1)
    baseline = _counts(env.db_path)

    # question_id 不存在 → 422 VALIDATION_ERROR（field=question_id）
    response = env.client.post(
        "/api/v1/rubrics",
        json=_rubric_payload(question_id=_MISSING_ID),
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "question_id"})

    # 同题已有 rubric → 409 RUBRIC_ALREADY_EXISTS（即使版本不同、状态不同）
    response = env.client.post(
        "/api/v1/rubrics",
        json=_rubric_payload(question_id=_QUESTION_1),
        headers=env.admin,
    )
    _assert_error(response, 409, "RUBRIC_ALREADY_EXISTS", details={"field": "question_id"})

    # 总分不等于采分点之和 → 422（业务校验，details field=total_points）
    response = env.client.post(
        "/api/v1/rubrics", json=_rubric_payload(total_points=7.5), headers=env.member
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "total_points"})

    # 采分点 id 重复 → 422（field=scoring_points）
    points = _scoring_points()
    points[1]["id"] = points[0]["id"]
    response = env.client.post(
        "/api/v1/rubrics",
        json=_rubric_payload(scoring_points=points),
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "scoring_points"})

    # 模型层校验失败（空采分点、缺总分、负总分、未知 status）→ 422 details {}
    for bad in (
        {"scoring_points": [], "total_points": 0},
        {"scoring_points": _scoring_points()},
        _rubric_payload(total_points=-1),
        _rubric_payload(status="approved"),
        _rubric_payload(version=2),
        _rubric_payload(id="rb_forged"),
    ):
        response = env.client.post("/api/v1/rubrics", json=bad, headers=env.member)
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    assert _counts(env.db_path) == baseline
    assert len(_audit_rows(env.db_path, "rubric", created["id"])) == 1


def test_create_multiple_general_rubrics_allowed(env: SimpleNamespace) -> None:
    """question_id=null 的通用评分细则可多条（SQLite UNIQUE 不约束 NULL），各自独立。"""
    first = _create_rubric(env, env.member)
    second = _create_rubric(
        env, env.admin, total_points=3.0, scoring_points=_scoring_points(1.0, 2.0)
    )
    assert first["id"] != second["id"]
    assert first["question_id"] is None and second["question_id"] is None
    rows = env.client.get("/api/v1/rubrics", params={"status": "draft"}).json()["items"]
    assert {item["id"] for item in rows} == {first["id"], second["id"]}


# ---------------------------------------------------------------------------
# E. rubric：更新（字段替换、版本递增、审计、null、空更新）
# ---------------------------------------------------------------------------


def test_patch_rubric_updates_fields_and_increments_version(
    env: SimpleNamespace,
) -> None:
    """PATCH 替换显式字段、version 逐次 +1、其余字段不变、每次更新写审计。"""
    created = _create_rubric(env, env.member)
    rubric_id = created["id"]

    new_points = _scoring_points(2.0, 5.0)
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"scoring_points": new_points, "total_points": 7.0, "basis_sources": ["src-new"]},
        headers=env.member,
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    _assert_rubric_out(updated)
    assert updated["version"] == 2
    assert updated["status"] == "draft"
    assert updated["scoring_points"] == new_points
    assert updated["total_points"] == 7.0
    assert updated["basis_sources"] == ["src-new"]
    assert updated["question_id"] is None
    assert updated["ai_info"] == created["ai_info"]
    assert updated["id"] == rubric_id
    assert updated["created_at"] == created["created_at"]

    # 连续 PATCH：version 单调递增（2 → 3 → 4），每次写一行 update_rubric 审计
    for index, basis in enumerate((["src-a"], ["src-b"], ["src-a", "src-b"]), start=3):
        response = env.client.patch(
            f"/api/v1/rubrics/{rubric_id}",
            json={"basis_sources": basis},
            headers=env.admin if index % 2 else env.member,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["version"] == index
        assert body["basis_sources"] == basis
        assert body["scoring_points"] == new_points
        assert body["total_points"] == 7.0
        assert body["id"] == rubric_id

    rows = _audit_rows(env.db_path, "rubric", rubric_id)
    assert [row["action"] for row in rows] == [
        "create_rubric",
        "update_rubric",
        "update_rubric",
        "update_rubric",
        "update_rubric",
    ]
    assert [row["target_version"] for row in rows] == [1, 2, 3, 4, 5]
    assert rows[0]["details"] == {"version": 1, "question_id": None}
    assert rows[1]["details"] == {
        "changed_fields": ["basis_sources", "scoring_points", "total_points"],
        "from_version": 1,
    }
    assert rows[2]["details"] == {"changed_fields": ["basis_sources"], "from_version": 2}
    assert rows[3]["details"] == {"changed_fields": ["basis_sources"], "from_version": 3}
    assert rows[4]["details"] == {"changed_fields": ["basis_sources"], "from_version": 4}
    assert rows[1]["submitted_by"] == _MEMBER_ID
    assert rows[2]["submitted_by"] == _ADMIN_ID
    assert rows[3]["submitted_by"] == _MEMBER_ID
    assert rows[4]["submitted_by"] == _ADMIN_ID
    for row in rows[1:]:
        assert row["decision"] == "not_applicable"
        assert row["reviewed_by"] is None
        assert row["comment"] is None
        assert row["target_type"] == "rubric"

    # 数据库行同步
    db_row = _rubric_row(env.db_path, rubric_id)
    assert db_row["version"] == 5
    assert db_row["status"] == "draft"
    assert json.loads(db_row["basis_sources"]) == ["src-a", "src-b"]

    # 既有读接口读回最新版本
    read = env.client.get(f"/api/v1/rubrics/{rubric_id}")
    assert read.status_code == 200, read.text
    read_json = read.json()
    assert read_json["version"] == 5 and read_json["basis_sources"] == ["src-a", "src-b"]


def test_patch_rubric_bind_unbind_question_and_ai_info(env: SimpleNamespace) -> None:
    """question_id 可绑定、可显式 null 解绑；换成已绑定题 409、不存在题 422；ai_info 可替换。"""
    created = _create_rubric(env, env.member)
    rubric_id = created["id"]
    other = _create_rubric(env, env.admin, question_id=_QUESTION_2)

    # 绑定 QUESTION_1 → version 2
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"question_id": _QUESTION_1, "ai_info": _ai_info(generated=True)},
        headers=env.member,
    )
    assert response.status_code == 200, response.text
    bound = response.json()
    assert bound["question_id"] == _QUESTION_1
    assert bound["version"] == 2
    assert bound["ai_info"]["generated"] is True
    assert bound["ai_info"]["generated_at"] == _TIMESTAMP
    assert bound["scoring_points"] == created["scoring_points"]

    # 绑定到已被 other 占用的 QUESTION_2 → 409，数据不变
    snapshot = _rubric_row(env.db_path, rubric_id)
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"question_id": _QUESTION_2},
        headers=env.member,
    )
    _assert_error(response, 409, "RUBRIC_ALREADY_EXISTS", details={"field": "question_id"})
    assert _rubric_row(env.db_path, rubric_id) == snapshot
    assert other["question_id"] == _QUESTION_2

    # 绑定到不存在题目 → 422 field=question_id，数据不变
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"question_id": _MISSING_ID},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "question_id"})
    assert _rubric_row(env.db_path, rubric_id) == snapshot

    # 显式 null 解绑 → version 3、question_id None、其余字段不变
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"question_id": None},
        headers=env.member,
    )
    assert response.status_code == 200, response.text
    unbound = response.json()
    assert unbound["question_id"] is None
    assert unbound["version"] == 3
    assert unbound["ai_info"]["generated"] is True
    assert unbound["basis_sources"] == created["basis_sources"]
    rows = _audit_rows(env.db_path, "rubric", rubric_id)
    assert [row["target_version"] for row in rows] == [1, 2, 3]
    assert rows[2]["details"] == {"changed_fields": ["question_id"], "from_version": 2}


def test_patch_rubric_empty_missing_and_unknown_fields(env: SimpleNamespace) -> None:
    """空 PATCH → 400 EMPTY_UPDATE；不存在 → 404；显式 null 非可空字段 / 服务端字段 → 422。"""
    created = _create_rubric(env, env.member)
    rubric_id = created["id"]
    baseline_row = _rubric_row(env.db_path, rubric_id)
    baseline_audit = _audit_rows(env.db_path, "rubric", rubric_id)

    # 不存在 → 404 RUBRIC_NOT_FOUND（details {}）
    response = env.client.patch(
        "/api/v1/rubrics/rb_does_not_exist", json={"total_points": 1}, headers=env.member
    )
    _assert_error(response, 404, "RUBRIC_NOT_FOUND", details={})

    # 空 {} → 400 EMPTY_UPDATE
    response = env.client.patch(f"/api/v1/rubrics/{rubric_id}", json={}, headers=env.member)
    _assert_error(response, 400, "EMPTY_UPDATE", details={})

    # 不可空字段显式 null → 422 details {}
    for field in ("scoring_points", "total_points", "basis_sources", "ai_info"):
        response = env.client.patch(
            f"/api/v1/rubrics/{rubric_id}", json={field: None}, headers=env.member
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    # 服务端管理字段 / 未知字段 → 422（status/version 不可由 PATCH 修改）
    for field, value in (
        ("status", "approved"),
        ("status", "pending_review"),
        ("status", "draft"),
        ("version", 99),
        ("id", "rb_forged"),
        ("created_at", _TIMESTAMP),
        ("updated_at", _TIMESTAMP),
        ("unknown", 1),
    ):
        response = env.client.patch(
            f"/api/v1/rubrics/{rubric_id}", json={field: value}, headers=env.member
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    # 采分点显式空数组 → 422；缺子字段 → 422
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}", json={"scoring_points": []}, headers=env.member
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={})
    bad_point = dict(_scoring_points()[0])
    bad_point.pop("deduction_conditions")
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"scoring_points": [bad_point]},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={})

    assert _rubric_row(env.db_path, rubric_id) == baseline_row
    assert _audit_rows(env.db_path, "rubric", rubric_id) == baseline_audit


def test_patch_rubric_business_validation_failure_rolls_back(
    env: SimpleNamespace,
) -> None:
    """总分不匹配/重复采分点 id → 422 且失败回滚：合并中的其他合法改动也不落库。"""
    created = _create_rubric(env, env.member)
    rubric_id = created["id"]
    baseline_row = _rubric_row(env.db_path, rubric_id)
    baseline_audit = _audit_rows(env.db_path, "rubric", rubric_id)

    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"basis_sources": ["src-should-rollback"], "total_points": 99},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "total_points"})
    assert _rubric_row(env.db_path, rubric_id) == baseline_row
    assert _audit_rows(env.db_path, "rubric", rubric_id) == baseline_audit

    # 只改 scoring_points 但不改 total_points → 合并后总和不匹配 → 422
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"scoring_points": _scoring_points(3.0, 4.0)},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "total_points"})
    assert _rubric_row(env.db_path, rubric_id) == baseline_row

    # 采分点 id 重复 → 422 field=scoring_points（伴随合法 basis_sources 改动也回滚）
    duplicated = _scoring_points()
    duplicated[1]["id"] = duplicated[0]["id"]
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"scoring_points": duplicated, "basis_sources": ["src-should-rollback"]},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "scoring_points"})
    assert _rubric_row(env.db_path, rubric_id) == baseline_row
    assert _audit_rows(env.db_path, "rubric", rubric_id) == baseline_audit


# ---------------------------------------------------------------------------
# F. rubric：状态门禁与把关台流转（状态只经把关台）
# ---------------------------------------------------------------------------


def test_rubric_review_flow_status_gate_and_rejected_editability(
    env: SimpleNamespace,
) -> None:
    """draft→pending→approved→archived 各阶段 PATCH 门禁；rejected 可编辑后重新提交。"""
    created = _create_rubric(env, env.member, question_id=_QUESTION_1)
    rubric_id = created["id"]

    # member 提交审核：draft → pending_review，version 2
    submitted = _submit(env, "rubric", rubric_id, env.member)
    assert submitted["status"] == "pending_review"
    assert submitted["version"] == 2
    for status in ("pending_review",):
        before = _rubric_row(env.db_path, rubric_id)
        before_audit = _audit_rows(env.db_path, "rubric", rubric_id)
        response = env.client.patch(
            f"/api/v1/rubrics/{rubric_id}",
            json={"basis_sources": ["src-blocked"]},
            headers=env.member,
        )
        _assert_error(
            response,
            409,
            "CONTENT_NOT_EDITABLE",
            details={"target_type": "rubric", "status": status},
        )
        assert _rubric_row(env.db_path, rubric_id) == before
        assert _audit_rows(env.db_path, "rubric", rubric_id) == before_audit

    # member 不能 decide（既有把关台权限：403），且不改数据
    response = _decide(env, "rubric", rubric_id, "approved", env.member)
    _assert_error(response, 403, "FORBIDDEN", details={})

    # admin 审核通过：pending_review → approved，version 3
    response = _decide(env, "rubric", rubric_id, "approved", env.admin)
    assert response.status_code == 200, response.text
    decided = response.json()
    assert decided["status"] == "approved" and decided["version"] == 3
    assert decided["audit_log"]["action"] == "approve"
    assert decided["audit_log"]["reviewed_by"] == _ADMIN_ID

    # approved 不可 PATCH
    before = _rubric_row(env.db_path, rubric_id)
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"total_points": 1},
        headers=env.admin,
    )
    _assert_error(
        response,
        409,
        "CONTENT_NOT_EDITABLE",
        details={"target_type": "rubric", "status": "approved"},
    )
    assert _rubric_row(env.db_path, rubric_id) == before

    # admin 下架：approved → archived，version 4
    response = env.client.post(f"/api/v1/reviews/rubric/{rubric_id}/archive", headers=env.admin)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "archived" and response.json()["version"] == 4
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"total_points": 1},
        headers=env.admin,
    )
    _assert_error(
        response,
        409,
        "CONTENT_NOT_EDITABLE",
        details={"target_type": "rubric", "status": "archived"},
    )

    # 另建一条走 rejected 分支：draft → pending → rejected；rejected 可编辑，编辑后状态仍 rejected
    second = _create_rubric(env, env.member)
    second_id = second["id"]
    _submit(env, "rubric", second_id, env.member)
    response = _decide(env, "rubric", second_id, "rejected", env.admin)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected" and response.json()["version"] == 3

    response = env.client.patch(
        f"/api/v1/rubrics/{second_id}",
        json={"basis_sources": ["src-after-reject"]},
        headers=env.member,
    )
    assert response.status_code == 200, response.text
    edited = response.json()
    assert edited["status"] == "rejected"
    assert edited["version"] == 4
    assert edited["basis_sources"] == ["src-after-reject"]

    # 编辑后重新提交 → pending_review（version 5）；member 提交、admin 审核（非自审）
    resubmitted = _submit(env, "rubric", second_id, env.member)
    assert resubmitted["status"] == "pending_review" and resubmitted["version"] == 5
    response = _decide(env, "rubric", second_id, "approved", env.admin)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved" and response.json()["version"] == 6

    actions = [row["action"] for row in _audit_rows(env.db_path, "rubric", second_id)]
    assert actions == [
        "create_rubric",
        "submit_review",
        "reject",
        "update_rubric",
        "submit_review",
        "approve",
    ]
    versions = [row["target_version"] for row in _audit_rows(env.db_path, "rubric", second_id)]
    assert versions == [1, 2, 3, 4, 5, 6]


# ---------------------------------------------------------------------------
# G. question_type：创建 / 更新 / 校验 / 状态门禁
# ---------------------------------------------------------------------------


def test_create_question_type_minimal_defaults_and_audit(env: SimpleNamespace) -> None:
    """最小必填创建题型卡：默认字段齐全、draft/version=1、审计、既有读接口可读。"""
    response = env.client.post(
        "/api/v1/question-types", json=_qtype_required_payload(), headers=env.member
    )
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_question_type_out(created)
    qtype_id = created["id"]

    assert created["name"] == "自建题型卡：匀变速直线运动位移计算"
    assert created["subject"] == "physics"
    assert created["applicable_forms"] == []
    assert created["knowledge_points"] == []
    assert created["thinking_methods"] == []
    assert created["question_signals"] == []
    assert created["solution_flow"] == []
    assert created["typical_question_ids"] == []
    assert created["sources"] == []
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["ai_info"] == _ai_info()
    assert created["created_at"] == created["updated_at"]
    _utc_iso(created["created_at"])

    row = _qtype_row(env.db_path, qtype_id)
    assert row["status"] == "draft" and row["version"] == 1

    # 审计
    rows = _audit_rows(env.db_path, "question_type", qtype_id)
    assert len(rows) == 1
    assert rows[0]["action"] == "create_question_type"
    assert rows[0]["submitted_by"] == _MEMBER_ID
    assert rows[0]["reviewed_by"] is None
    assert rows[0]["decision"] == "not_applicable"
    assert rows[0]["details"] == {"version": 1}
    assert rows[0]["target_version"] == 1

    # S2 公开读接口
    read = env.client.get(f"/api/v1/question-types/{qtype_id}")
    assert read.status_code == 200 and read.json() == created
    listing = env.client.get("/api/v1/question-types", params={"status": "draft"})
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()["items"]] == [qtype_id]


def test_create_question_type_full_payload_roundtrip(env: SimpleNamespace) -> None:
    """全量 14 字段创建：JSON 列写入并读回一致（中文字段原样保留），id 服务端生成。"""
    response = env.client.post(
        "/api/v1/question-types",
        json=_qtype_full_payload(ai_info=_ai_info(generated=True)),
        headers=env.member,
    )
    assert response.status_code == 201, response.text
    created = response.json()
    _assert_question_type_out(created)
    payload = _qtype_full_payload(ai_info=_ai_info(generated=True))
    for key, value in payload.items():
        assert created[key] == value, key
    assert created["ai_info"]["generated_at"] == _TIMESTAMP
    assert created["status"] == "draft" and created["version"] == 1

    db_row = _qtype_row(env.db_path, created["id"])
    assert json.loads(db_row["similarity_points"]) == payload["similarity_points"]
    assert json.loads(db_row["solution_flow"]) == payload["solution_flow"]
    assert json.loads(db_row["pitfalls_and_norms"]) == payload["pitfalls_and_norms"]
    assert json.loads(db_row["difficulty_range"]) == payload["difficulty_range"]


def test_patch_question_type_all_fields_and_versions(env: SimpleNamespace) -> None:
    """PATCH 逐字段替换（含子对象整体替换）、version 递增、审计 changed_fields/from_version。"""
    created = _create_qtype(env, env.member)
    qtype_id = created["id"]

    # 一次性替换全部 14 个可更新字段 → version 2
    replacement: dict[str, Any] = _qtype_full_payload()
    replacement["difficulty_range"] = {"min": "medium", "max": "extension"}
    replacement["ai_info"] = _ai_info(generated=True)
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}", json=replacement, headers=env.admin
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    _assert_question_type_out(updated)
    assert updated["version"] == 2
    assert updated["status"] == "draft"
    assert updated["created_at"] == created["created_at"]
    assert updated["ai_info"]["generated"] is True
    for key, value in replacement.items():
        assert updated[key] == value, key

    # 单项替换：name → version 3，其余保持
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}",
        json={"name": "改名后的自建题型卡"},
        headers=env.member,
    )
    assert response.status_code == 200, response.text
    renamed = response.json()
    assert renamed["name"] == "改名后的自建题型卡"
    assert renamed["version"] == 3
    assert renamed["solution_flow"] == replacement["solution_flow"]
    assert renamed["difficulty_range"] == replacement["difficulty_range"]

    # solution_flow 置空数组合法 → version 4；再设回合法流程 → version 5
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}", json={"solution_flow": []}, headers=env.member
    )
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 4 and response.json()["solution_flow"] == []
    flow = _qtype_full_payload()["solution_flow"]
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}", json={"solution_flow": flow}, headers=env.member
    )
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 5 and response.json()["solution_flow"] == flow

    rows = _audit_rows(env.db_path, "question_type", qtype_id)
    assert [row["action"] for row in rows] == [
        "create_question_type",
        "update_question_type",
        "update_question_type",
        "update_question_type",
        "update_question_type",
    ]
    assert [row["target_version"] for row in rows] == [1, 2, 3, 4, 5]
    assert rows[1]["details"]["from_version"] == 1
    assert rows[1]["details"]["changed_fields"] == sorted(replacement.keys())
    assert rows[1]["submitted_by"] == _ADMIN_ID
    assert rows[2]["details"] == {"changed_fields": ["name"], "from_version": 2}
    assert rows[3]["details"] == {"changed_fields": ["solution_flow"], "from_version": 3}
    assert rows[4]["details"] == {"changed_fields": ["solution_flow"], "from_version": 4}

    db_row = _qtype_row(env.db_path, qtype_id)
    assert db_row["version"] == 5
    assert json.loads(db_row["solution_flow"]) == flow
    assert json.loads(db_row["ai_info"])["generated"] is True


def test_patch_question_type_validation_failures_leave_data_unchanged(
    env: SimpleNamespace,
) -> None:
    """空更新 400、不存在 404、显式 null/未知字段/非法值 422、业务规则失败回滚。"""
    created = _create_qtype(env, env.member)
    qtype_id = created["id"]
    baseline_row = _qtype_row(env.db_path, qtype_id)
    baseline_audit = _audit_rows(env.db_path, "question_type", qtype_id)

    # 不存在 → 404
    response = env.client.patch(
        "/api/v1/question-types/qt_does_not_exist", json={"name": "x"}, headers=env.member
    )
    _assert_error(response, 404, "QUESTION_TYPE_NOT_FOUND", details={})

    # 空 {} → 400
    response = env.client.patch(f"/api/v1/question-types/{qtype_id}", json={}, headers=env.member)
    _assert_error(response, 400, "EMPTY_UPDATE", details={})

    # 全部 14 个字段显式 null → 422 details {}
    for field in (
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
    ):
        response = env.client.patch(
            f"/api/v1/question-types/{qtype_id}", json={field: None}, headers=env.member
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    # 服务端字段/未知字段 → 422
    for field, value in (
        ("status", "approved"),
        ("status", "pending_review"),
        ("status", "draft"),
        ("version", 99),
        ("id", "qt_forged"),
        ("created_at", _TIMESTAMP),
        ("updated_at", _TIMESTAMP),
        ("unknown", 1),
    ):
        response = env.client.patch(
            f"/api/v1/question-types/{qtype_id}", json={field: value}, headers=env.member
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    # 模型层非法值 → 422 details {}
    for bad in (
        {"name": ""},
        {"subject": "bogus"},
        {"difficulty_range": {"min": "basic"}},
        {"similarity_points": {"stem_structure": "x"}},
        {"applicable_forms": ["essay"]},
        {"thinking_methods": [""]},
    ):
        response = env.client.patch(
            f"/api/v1/question-types/{qtype_id}", json=bad, headers=env.member
        )
        _assert_error(response, 422, "VALIDATION_ERROR", details={})

    # 业务规则：流程步号非连续 → 422 field=solution_flow
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}",
        json={"solution_flow": [{"step": 2, "action": "a", "basis": "b", "pitfall": None}]},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "solution_flow"})

    # 业务规则：难度 min > max → 422 field=difficulty_range（伴随合法 name 改动也回滚）
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}",
        json={"name": "不应落库", "difficulty_range": {"min": "extension", "max": "basic"}},
        headers=env.member,
    )
    _assert_error(response, 422, "VALIDATION_ERROR", details={"field": "difficulty_range"})

    assert _qtype_row(env.db_path, qtype_id) == baseline_row
    assert _audit_rows(env.db_path, "question_type", qtype_id) == baseline_audit


def test_create_question_type_validation_failures_write_nothing(
    env: SimpleNamespace,
) -> None:
    """题型卡创建失败：缺必填/未知字段/非法枚举 422、业务规则 422，均不写行/审计。"""
    baseline = _counts(env.db_path)
    # 缺必填
    payload = _qtype_required_payload()
    payload.pop("name")
    _assert_error(
        env.client.post("/api/v1/question-types", json=payload, headers=env.member),
        422,
        "VALIDATION_ERROR",
        details={},
    )
    # 未知字段（客户端不得指定 id/status/version）
    for field, value in (
        ("id", "qt_forged"),
        ("status", "approved"),
        ("version", 1),
        ("created_at", _TIMESTAMP),
        ("unknown", 1),
    ):
        _assert_error(
            env.client.post(
                "/api/v1/question-types",
                json=_qtype_required_payload(**{field: value}),
                headers=env.member,
            ),
            422,
            "VALIDATION_ERROR",
            details={},
        )
    # 非法枚举与非法子对象
    for bad in (
        {"subject": "bogus"},
        {"exam_frequency": "bogus"},
        {"difficulty_range": {"min": "basic", "max": "bogus"}},
        {"applicable_forms": ["essay"]},
        {"solution_flow": [{"step": 1, "action": "a", "basis": "b"}]},
        {"ai_info": {"generated": True}},
    ):
        _assert_error(
            env.client.post(
                "/api/v1/question-types", json=_qtype_required_payload(**bad), headers=env.member
            ),
            422,
            "VALIDATION_ERROR",
            details={},
        )
    # 业务规则失败
    _assert_error(
        env.client.post(
            "/api/v1/question-types",
            json=_qtype_required_payload(
                solution_flow=[
                    {"step": 1, "action": "a", "basis": "b", "pitfall": None},
                    {"step": 3, "action": "c", "basis": "d", "pitfall": None},
                ]
            ),
            headers=env.member,
        ),
        422,
        "VALIDATION_ERROR",
        details={"field": "solution_flow"},
    )
    _assert_error(
        env.client.post(
            "/api/v1/question-types",
            json=_qtype_required_payload(difficulty_range={"min": "extension", "max": "basic"}),
            headers=env.member,
        ),
        422,
        "VALIDATION_ERROR",
        details={"field": "difficulty_range"},
    )
    assert _counts(env.db_path) == baseline


def test_question_type_review_flow_status_gate(env: SimpleNamespace) -> None:
    """题型卡同样只能经把关台流转：pending/approved/archived 不可 PATCH，rejected 可编辑。"""
    created = _create_qtype(env, env.member)
    qtype_id = created["id"]

    submitted = _submit(env, "question_type", qtype_id, env.member)
    assert submitted["status"] == "pending_review" and submitted["version"] == 2
    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}", json={"name": "不应落库"}, headers=env.member
    )
    _assert_error(
        response,
        409,
        "CONTENT_NOT_EDITABLE",
        details={"target_type": "question_type", "status": "pending_review"},
    )

    response = _decide(env, "question_type", qtype_id, "approved", env.member)
    _assert_error(response, 403, "FORBIDDEN", details={})
    response = _decide(env, "question_type", qtype_id, "approved", env.admin)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved" and response.json()["version"] == 3

    response = env.client.patch(
        f"/api/v1/question-types/{qtype_id}", json={"name": "不应落库"}, headers=env.admin
    )
    _assert_error(
        response,
        409,
        "CONTENT_NOT_EDITABLE",
        details={"target_type": "question_type", "status": "approved"},
    )

    # rejected 分支
    second = _create_qtype(env, env.member)
    second_id = second["id"]
    _submit(env, "question_type", second_id, env.member)
    assert _decide(env, "question_type", second_id, "rejected", env.admin).status_code == 200
    response = env.client.patch(
        f"/api/v1/question-types/{second_id}",
        json={"name": "驳回后修订的题型卡"},
        headers=env.member,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert response.json()["version"] == 4
    assert response.json()["name"] == "驳回后修订的题型卡"

    actions = [row["action"] for row in _audit_rows(env.db_path, "question_type", second_id)]
    assert actions == ["create_question_type", "submit_review", "reject", "update_question_type"]
    assert [
        row["target_version"] for row in _audit_rows(env.db_path, "question_type", second_id)
    ] == [1, 2, 3, 4]


# ---------------------------------------------------------------------------
# H. 仓储层直调与并发兜底（版本冲突、白名单、回滚）
# ---------------------------------------------------------------------------


def test_repository_direct_creates_updates_and_missing(env: SimpleNamespace) -> None:
    """仓储直调：create/update、缺失返回 None、空 patch/非法列 ValueError。"""
    conn = _open_db(env.db_path)
    try:
        rubric_data = RubricCreate.model_validate(_rubric_payload()).model_dump(mode="json")
        created = repo.create_rubric(conn, rubric_data, _MEMBER_ID)
        assert created["status"] == "draft" and created["version"] == 1
        assert created["id"].startswith("rb_")

        updated = repo.update_rubric(
            conn, created["id"], {"basis_sources": ["src-direct"]}, _ADMIN_ID
        )
        assert updated is not None
        assert updated["version"] == 2
        assert updated["basis_sources"] == ["src-direct"]

        assert repo.update_rubric(conn, "rb_missing", {"total_points": 1}, _MEMBER_ID) is None
        with pytest.raises(ValueError):
            repo.update_rubric(conn, created["id"], {}, _MEMBER_ID)
        with pytest.raises(ValueError):
            repo.update_rubric(conn, created["id"], {"status": "approved"}, _MEMBER_ID)
        with pytest.raises(ValueError):
            repo.update_rubric(conn, created["id"], {"bogus": 1}, _MEMBER_ID)
        # 直接 create 也会先做业务校验（总分不匹配）
        with pytest.raises(UnprocessableError) as excinfo:
            repo.create_rubric(conn, {**rubric_data, "total_points": 999}, _MEMBER_ID)
        assert excinfo.value.details == {"field": "total_points"}

        qtype_data = QuestionTypeCreate.model_validate(_qtype_full_payload()).model_dump(
            mode="json"
        )
        qt_created = repo.create_question_type(conn, qtype_data, _MEMBER_ID)
        assert qt_created["status"] == "draft" and qt_created["version"] == 1
        qt_updated = repo.update_question_type(
            conn, qt_created["id"], {"name": "直调改名"}, _ADMIN_ID
        )
        assert qt_updated is not None
        assert qt_updated["version"] == 2 and qt_updated["name"] == "直调改名"
        assert repo.update_question_type(conn, "qt_missing", {"name": "x"}, _ADMIN_ID) is None
        with pytest.raises(ValueError):
            repo.update_question_type(conn, qt_created["id"], {}, _MEMBER_ID)
        with pytest.raises(ValueError):
            repo.update_question_type(conn, qt_created["id"], {"status": "draft"}, _MEMBER_ID)
        with pytest.raises(ValueError):
            repo.update_question_type(conn, qt_created["id"], {"version": 2}, _MEMBER_ID)
    finally:
        conn.close()


def test_rubric_version_conflict_with_existing_history_row(env: SimpleNamespace) -> None:
    """同题已有其他版本行时（历史/脏数据），PATCH 命中 UNIQUE 冲突前置检查 → 409 RUBRIC_CONFLICT。

    正常 API 路径不允许同题多条 rubric；此处用直接 SQL 插入一条同题 version=2 的历史行，
    模拟导入历史数据，验证仓储的并发/历史冲突兜底不会 500，也不会泄露 SQL 细节。
    """
    created = _create_rubric(env, env.member, question_id=_QUESTION_1)
    rubric_id = created["id"]
    conn = _open_db(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT INTO rubrics (id, question_id, scoring_points, total_points, "
                "basis_sources, status, version, ai_info, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "rb_s3write_history_v2",
                    _QUESTION_1,
                    _json_text(_scoring_points()),
                    6.0,
                    "[]",
                    "draft",
                    2,
                    _json_text(_ai_info()),
                    _TIMESTAMP,
                    _TIMESTAMP,
                ),
            )
    finally:
        conn.close()

    before_row = _rubric_row(env.db_path, rubric_id)
    before_audit = _audit_rows(env.db_path, "rubric", rubric_id)
    response = env.client.patch(
        f"/api/v1/rubrics/{rubric_id}",
        json={"basis_sources": ["src-conflict"]},
        headers=env.member,
    )
    _assert_error(response, 409, "RUBRIC_CONFLICT", details={})
    assert _rubric_row(env.db_path, rubric_id) == before_row
    assert _audit_rows(env.db_path, "rubric", rubric_id) == before_audit
    # 其他同题行也不受影响
    assert _rubric_row(env.db_path, "rb_s3write_history_v2")["version"] == 2

    # 仓储直调：同题已有 rubric（即使版本不同）→ create 前置检查 409 RUBRIC_ALREADY_EXISTS
    conn = _open_db(env.db_path)
    try:
        data = RubricCreate.model_validate(_rubric_payload()).model_dump(mode="json")
        with pytest.raises(ConflictError) as excinfo:
            repo.create_rubric(conn, {**data, "question_id": _QUESTION_1}, _MEMBER_ID)
        assert excinfo.value.code == "RUBRIC_ALREADY_EXISTS"
        assert excinfo.value.status_code == 409
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# I. 既有读接口不破坏、运行时 OpenAPI
# ---------------------------------------------------------------------------


def test_write_does_not_break_s2_read_contract(env: SimpleNamespace) -> None:
    """写路由挂载后，S2 读接口仍公开可读、字段恰好 10/19 个、过滤参数行为不变。"""
    rubric = _create_rubric(env, env.member, question_id=_QUESTION_1)
    qtype = _create_qtype(env, env.member)

    # 带无效 Authorization 读仍 200（读路由不读取 Authorization，既有行为）
    for headers in (None, {"Authorization": "Bearer bogus"}):
        read_rubric = env.client.get(f"/api/v1/rubrics/{rubric['id']}", headers=headers)
        assert read_rubric.status_code == 200
        assert set(read_rubric.json()) == set(RUBRIC_COLUMNS)
        read_qtype = env.client.get(f"/api/v1/question-types/{qtype['id']}", headers=headers)
        assert read_qtype.status_code == 200
        assert set(read_qtype.json()) == set(QUESTION_TYPE_COLUMNS)

    # 既有过滤/分页仍工作
    assert [
        item["id"]
        for item in env.client.get(
            "/api/v1/rubrics", params={"question_id": _QUESTION_1, "status": "draft"}
        ).json()["items"]
    ] == [rubric["id"]]
    assert [
        item["id"]
        for item in env.client.get("/api/v1/rubrics", params={"question_id": _QUESTION_2}).json()[
            "items"
        ]
    ] == []
    assert [
        item["id"]
        for item in env.client.get("/api/v1/question-types", params={"status": "draft"}).json()[
            "items"
        ]
    ] == [qtype["id"]]
    assert env.client.get("/api/v1/rubrics", params={"limit": 0}).status_code == 422
    assert env.client.get("/api/v1/rubrics", params={"status": "bogus"}).status_code == 422


def test_runtime_openapi_exposes_write_operations(env: SimpleNamespace) -> None:
    """运行时 OpenAPI：4 个新写操作与既有读操作并存，422 统一引用 ErrorResponse。"""
    response = env.client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    expected = [
        ("/api/v1/rubrics", "post"),
        ("/api/v1/rubrics", "get"),
        ("/api/v1/rubrics/{rubric_id}", "patch"),
        ("/api/v1/rubrics/{rubric_id}", "get"),
        ("/api/v1/question-types", "post"),
        ("/api/v1/question-types", "get"),
        ("/api/v1/question-types/{question_type_id}", "patch"),
        ("/api/v1/question-types/{question_type_id}", "get"),
    ]
    for path, method in expected:
        assert path in paths, path
        assert method in paths[path], (path, method)
        operation = paths[path][method]
        responses = operation["responses"]
        assert "422" in responses, (path, method)
        ref = responses["422"]["content"]["application/json"]["schema"]["$ref"]
        assert ref == "#/components/schemas/ErrorResponse", (path, method, ref)
    assert paths["/api/v1/rubrics"]["post"]["responses"]["201"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/RubricOut")
    assert paths["/api/v1/question-types"]["post"]["responses"]["201"]["content"][
        "application/json"
    ]["schema"]["$ref"].endswith("/QuestionTypeOut")
