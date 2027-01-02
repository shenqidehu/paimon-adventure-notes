"""TASK-S1-D7-01：任务队列骨架（jobs 仓储、asyncio worker 与 API）的离线测试。

全部数据库文件都落在 pytest 的 ``tmp_path``（``jobs-test.db``/``worker.db`` 等）；不使用
conftest 的默认 ``client`` 夹具写库，避免在仓库内生成 ``server/data/q1.db``。worker 测试
用 ``connect(tmp_path / "worker.db")`` + ``apply_migrations`` 准备数据库，用 ``asyncio.run``
在同步测试中驱动协程，用可注入的 fake sleep 记录退避/轮询时长（不真实等待）。

覆盖（对应任务卡 D7-01 第 5 节 11 类场景）：
A 模型/常量；B 仓储直调（幂等创建、列表过滤分页、取消、重试、原子认领、完成/失败标记、
is_cancelled、IntegrityError 转译）；C API 创建/查询/422/过滤分页/OpenAPI；D 幂等键
（200/201、不同键、无键、并发同键恰一条）；E 取消 API；F 重试 API；G worker 成功路径
（默认 noop、sync/async、str/None/JobResult tokens、空队列、顺序、注册 handler）；H 失败
重试与指数退避（base、2*base、达 max_attempts 不再认领、error 截断 500、不写堆栈）；
I 未知类型；J 取消与 worker 协作（queued 不认领、running 中取消保持 cancelled、
ctx.is_cancelled）；K 并发认领恰一（两线程各 asyncio.run 与 asyncio.gather）；L run_forever
可退出；M 回归与安全（health/capabilities、SQL 注入原样存取、特殊/超长 id 404、统一错误
格式无泄露、跨 TestClient 重启持久化、CHECK 约束）。
"""

from __future__ import annotations

import asyncio
import dataclasses
import re
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import ExitStack, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db import apply_migrations, connect, load_migrations
from app.errors import AppError, ConflictError, UnprocessableError
from app.repositories import jobs as jobs_repo
from app.repositories.jobs import (
    JOB_COLUMNS,
    MAX_SQLITE_INTEGER,
    cancel_job,
    claim_next_job,
    create_job,
    get_job,
    is_cancelled,
    list_jobs,
    mark_done,
    mark_failed_attempt,
    new_job_id,
    now_utc_iso,
    retry_job,
)
from app.schemas.jobs import (
    JOB_IDEMPOTENCY_KEY_MAX_LENGTH,
    JOB_MODEL_FIELD_MAX_LENGTH,
    JOB_PAYLOAD_REF_MAX_LENGTH,
    JOB_TYPE_MAX_LENGTH,
    JobCreate,
    JobListOut,
    JobOut,
    JobStatus,
)
from app.worker import (
    DEFAULT_BACKOFF_BASE_S,
    DEFAULT_HANDLER_TYPE,
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_POLL_INTERVAL_S,
    ERROR_MAX_LENGTH,
    JobContext,
    JobResult,
    JobWorker,
)

_DB_FILE = "jobs-test.db"
_WORKER_DB_FILE = "worker.db"
_JOBS_PATH = "/api/v1/jobs"
_JOB_ID_RE = re.compile(r"^job_[0-9a-f]{32}$")
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")

_T0 = "2026-12-31T00:00:00.000+00:00"
_T1 = "2026-12-31T00:00:01.000+00:00"
_T2 = "2026-12-31T00:00:02.000+00:00"
_T_LATER = "2027-01-01T00:00:00.000+00:00"

_STATUS_VALUES: frozenset[str] = frozenset(status.value for status in JobStatus)

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    "jobs-test.db",
    "worker.db",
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

_INJECTION_STRINGS: tuple[str, ...] = (
    "' OR '1'='1",
    "'; DROP TABLE jobs; --",
    '" OR 1=1 --',
    "1; DELETE FROM jobs",
    "x' UNION SELECT id, type FROM jobs --",
)

_SPECIAL_JOB_IDS: tuple[str, ...] = (
    "missing",
    "job_does_not_exist",
    "job_中文标识",
    "job_' OR '1'='1",
    'job_"; DROP TABLE jobs; --',
    "job_%27%20OR%201=1--",
    "job_()*!~<script>alert(1)",
    "job_emoji_😀",
    "job_" + "a" * 4096,
)


# ---------------------------------------------------------------------------
# 辅助函数与夹具
# ---------------------------------------------------------------------------


def _fixed_id(number: int) -> str:
    """生成固定、合规的任务 ID（``job_`` + 32 位十六进制），便于断言 id 升序。"""
    return f"job_{number:032x}"


def _sample_job_payload() -> dict[str, Any]:
    """返回一份合法的 15 字段任务响应样例（用于模型层单测）。"""
    return {
        "id": _fixed_id(1),
        "type": "noop",
        "status": "queued",
        "attempts": 0,
        "payload_ref": None,
        "result_ref": None,
        "error": None,
        "model": None,
        "prompt_version": None,
        "tokens": 0,
        "idempotency_key": None,
        "created_at": _T0,
        "started_at": None,
        "finished_at": None,
        "updated_at": _T0,
    }


def _parse_utc_iso(value: Any) -> datetime:
    """断言值为带毫秒的 UTC ISO 8601 字符串（``+00:00`` 结尾）并返回解析后的时间。"""
    assert isinstance(value, str), value
    assert _UTC_ISO_RE.match(value), value
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    return parsed


def _assert_no_internal_leak(response: httpx.Response) -> None:
    """错误响应不得包含堆栈、SQL、数据库路径、表名或框架内部路径。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in response.text, f"response leaked internal marker: {marker!r}"


def _assert_error(response: httpx.Response, status_code: int, code: str) -> dict[str, Any]:
    """断言统一错误格式、状态码、错误码、英文短句与无内部信息泄露，返回 ``error`` 字典。"""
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
    _assert_no_internal_leak(response)
    return error


def _assert_job_schema(payload: Any) -> None:
    """核对任务响应：恰好 15 个字段、类型/枚举/时间格式正确，并可被 ``JobOut`` 严格校验。"""
    assert isinstance(payload, dict), payload
    assert set(payload) == set(JOB_COLUMNS)
    assert len(JOB_COLUMNS) == 15
    assert isinstance(payload["id"], str) and _JOB_ID_RE.match(payload["id"]), payload["id"]
    assert isinstance(payload["type"], str) and payload["type"]
    assert payload["status"] in _STATUS_VALUES
    assert isinstance(payload["attempts"], int) and not isinstance(payload["attempts"], bool)
    assert payload["attempts"] >= 0
    assert isinstance(payload["tokens"], int) and not isinstance(payload["tokens"], bool)
    assert payload["tokens"] >= 0
    for field in (
        "payload_ref",
        "result_ref",
        "error",
        "model",
        "prompt_version",
        "idempotency_key",
        "started_at",
        "finished_at",
    ):
        assert payload[field] is None or isinstance(payload[field], str), (field, payload[field])
    _parse_utc_iso(payload["created_at"])
    _parse_utc_iso(payload["updated_at"])
    if payload["started_at"] is not None:
        _parse_utc_iso(payload["started_at"])
    if payload["finished_at"] is not None:
        _parse_utc_iso(payload["finished_at"])
    model = JobOut.model_validate(payload)
    assert model.model_dump(mode="json") == payload


def _post_job(client: TestClient, body: dict[str, Any]) -> httpx.Response:
    """POST /api/v1/jobs。"""
    return client.post(_JOBS_PATH, json=body)


def _db_path(client: TestClient) -> Path:
    """返回 TestClient 所绑定应用的数据库路径（应在 tmp_path 下）。"""
    return Path(client.app.state.settings.db_path)


class _SleepRecorder:
    """可注入的 fake sleep：只记录时长，不真实等待。"""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


@pytest.fixture()
def jobs_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[TestClient]:
    """指向 tmp_path 独立数据库的 TestClient（每条用例独立 DB，不碰仓库 server/data）。"""
    from app.main import create_app

    monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / _DB_FILE))
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def db_conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """已迁移的临时 SQLite 连接（``tmp_path/worker.db``），用于仓储层直调。"""
    conn = connect(tmp_path / _WORKER_DB_FILE)
    try:
        apply_migrations(conn)
        yield conn
    finally:
        conn.close()


@pytest.fixture()
def worker_db(tmp_path: Path) -> Path:
    """已迁移的临时 SQLite 文件路径（``tmp_path/worker.db``），用于 worker 测试。"""
    db_path = tmp_path / _WORKER_DB_FILE
    conn = connect(db_path)
    try:
        apply_migrations(conn)
    finally:
        conn.close()
    return db_path


def _enqueue_conn(
    conn: sqlite3.Connection, job_type: str = "noop", **fields: Any
) -> dict[str, Any]:
    """用仓储 ``create_job`` 在给定连接上入队一个任务（断言为新建）。"""
    data: dict[str, object] = {"type": job_type, **fields}
    row, created = create_job(conn, data)
    assert created is True
    return row


def _enqueue_at(db_path: Path, job_type: str = "noop", **fields: Any) -> dict[str, Any]:
    """打开临时数据库连接、入队一个任务并关闭连接。"""
    conn = connect(db_path)
    try:
        return _enqueue_conn(conn, job_type, **fields)
    finally:
        conn.close()


def _insert_job(conn: sqlite3.Connection, **overrides: Any) -> dict[str, Any]:
    """直接 SQL 插入一行任务（默认 queued/attempts=0/tokens=0），用于构造特定状态。"""
    created_at = overrides.pop("created_at", _T0)
    values: dict[str, Any] = {
        "id": new_job_id(),
        "type": "noop",
        "status": "queued",
        "attempts": 0,
        "payload_ref": None,
        "result_ref": None,
        "error": None,
        "model": None,
        "prompt_version": None,
        "tokens": 0,
        "idempotency_key": None,
        "created_at": created_at,
        "started_at": None,
        "finished_at": None,
        "updated_at": created_at,
    }
    values.update(overrides)
    column_list = ", ".join(JOB_COLUMNS)
    placeholders = ", ".join("?" for _ in JOB_COLUMNS)
    conn.execute(
        f"INSERT INTO jobs ({column_list}) VALUES ({placeholders})",
        tuple(values[column] for column in JOB_COLUMNS),
    )
    row = conn.execute(f"SELECT {column_list} FROM jobs WHERE id = ?", (values["id"],)).fetchone()
    assert row is not None
    return {column: row[column] for column in JOB_COLUMNS}


def _insert_job_at(db_path: Path, **overrides: Any) -> dict[str, Any]:
    """打开临时数据库连接、直接插入一行任务并关闭连接。"""
    conn = connect(db_path)
    try:
        return _insert_job(conn, **overrides)
    finally:
        conn.close()


def _read_job(db_path: Path, job_id: str) -> dict[str, Any]:
    """从临时数据库回读任务（断言存在）。"""
    conn = connect(db_path)
    try:
        row = get_job(conn, job_id)
    finally:
        conn.close()
    assert row is not None
    return row


def _update_job_at(db_path: Path, job_id: str, **fields: Any) -> None:
    """直接 SQL 更新任务的部分列（列名只允许来自 ``JOB_COLUMNS``），用于构造状态。"""
    assert fields, "至少提供一个更新字段"
    assert set(fields) <= set(JOB_COLUMNS), fields
    assignments = ", ".join(f"{column} = ?" for column in fields)
    params: list[Any] = [fields[column] for column in fields]
    params.append(job_id)
    conn = connect(db_path)
    try:
        conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", params)
    finally:
        conn.close()


def _run_concurrent_posts(
    clients: list[TestClient], bodies: list[dict[str, Any]]
) -> list[tuple[int, dict[str, Any]]]:
    """多线程各用专属 TestClient 在同一 Barrier 后并发 POST /jobs，返回 (状态码, JSON)。"""
    assert len(clients) == len(bodies)
    barrier = threading.Barrier(len(bodies), timeout=10)
    results: list[tuple[int, dict[str, Any]]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker(client: TestClient, body: dict[str, Any]) -> None:
        try:
            barrier.wait()
            response = client.post(_JOBS_PATH, json=body)
            with lock:
                results.append((response.status_code, response.json()))
        except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
            with lock:
                errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(client, body), daemon=True)
        for client, body in zip(clients, bodies, strict=True)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads), "并发请求线程未在超时内结束"
    assert errors == []
    return results


# ---------------------------------------------------------------------------
# A. 模型与常量
# ---------------------------------------------------------------------------


def test_job_columns_match_table_schema(db_conn: sqlite3.Connection) -> None:
    """``JOB_COLUMNS`` 恰好 15 列，顺序与迁移建出的 ``jobs`` 表一致。"""
    assert len(JOB_COLUMNS) == 15
    table_columns = tuple(
        row["name"] for row in db_conn.execute("PRAGMA table_info(jobs)").fetchall()
    )
    assert table_columns == JOB_COLUMNS


def test_job_status_enum_values() -> None:
    assert [status.value for status in JobStatus] == [
        "queued",
        "running",
        "done",
        "failed",
        "cancelled",
    ]
    assert JobStatus.QUEUED == "queued"
    assert isinstance(JobStatus.QUEUED, str)


def test_job_result_and_context_are_dataclasses() -> None:
    assert dataclasses.is_dataclass(JobResult)
    assert dataclasses.is_dataclass(JobContext)
    result = JobResult()
    assert result.result_ref is None
    assert result.tokens == 0
    assert JobResult(result_ref="r", tokens=3) == JobResult("r", 3)
    assert DEFAULT_HANDLER_TYPE == "noop"
    assert ERROR_MAX_LENGTH == 500
    assert DEFAULT_MAX_ATTEMPTS == 3
    assert DEFAULT_BACKOFF_BASE_S == 0.5
    assert DEFAULT_POLL_INTERVAL_S == 0.5


def test_job_create_model_defaults() -> None:
    model = JobCreate(type="noop")
    assert model.type == "noop"
    assert model.payload_ref is None
    assert model.idempotency_key is None
    assert model.model is None
    assert model.prompt_version is None
    assert model.model_dump(mode="json") == {
        "type": "noop",
        "payload_ref": None,
        "idempotency_key": None,
        "model": None,
        "prompt_version": None,
    }


def test_job_create_model_full_fields() -> None:
    model = JobCreate(
        type="ocr",
        payload_ref="blob://p/1",
        idempotency_key="k-1",
        model="m-1",
        prompt_version="v1",
    )
    assert model.model_dump(mode="json") == {
        "type": "ocr",
        "payload_ref": "blob://p/1",
        "idempotency_key": "k-1",
        "model": "m-1",
        "prompt_version": "v1",
    }


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "status",
        "attempts",
        "result_ref",
        "error",
        "tokens",
        "created_at",
        "started_at",
        "finished_at",
        "updated_at",
        "payload",
        "priority",
    ],
)
def test_job_create_model_rejects_unknown_fields(field: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        JobCreate.model_validate({"type": "noop", field: "x"})
    assert any(error["type"] == "extra_forbidden" for error in excinfo.value.errors())


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"type": None},
        {"type": 123},
        {"type": True},
        {"type": ["noop"]},
        {"type": {"value": "noop"}},
    ],
)
def test_job_create_model_requires_string_type(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        JobCreate.model_validate(body)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("type", ""),
        ("type", "t" * (JOB_TYPE_MAX_LENGTH + 1)),
        ("payload_ref", "p" * (JOB_PAYLOAD_REF_MAX_LENGTH + 1)),
        ("idempotency_key", ""),
        ("idempotency_key", "k" * (JOB_IDEMPOTENCY_KEY_MAX_LENGTH + 1)),
        ("model", "m" * (JOB_MODEL_FIELD_MAX_LENGTH + 1)),
        ("prompt_version", "v" * (JOB_MODEL_FIELD_MAX_LENGTH + 1)),
    ],
)
def test_job_create_model_length_limits(field: str, bad_value: str) -> None:
    with pytest.raises(ValidationError):
        JobCreate.model_validate({"type": "noop", field: bad_value})


def test_job_create_model_accepts_boundary_lengths() -> None:
    model = JobCreate(
        type="t" * JOB_TYPE_MAX_LENGTH,
        payload_ref="p" * JOB_PAYLOAD_REF_MAX_LENGTH,
        idempotency_key="k" * JOB_IDEMPOTENCY_KEY_MAX_LENGTH,
        model="m" * JOB_MODEL_FIELD_MAX_LENGTH,
        prompt_version="v" * JOB_MODEL_FIELD_MAX_LENGTH,
    )
    assert len(model.type) == 100
    assert len(model.payload_ref or "") == 500
    assert len(model.idempotency_key or "") == 200
    assert len(model.model or "") == 100
    assert len(model.prompt_version or "") == 100
    assert JOB_TYPE_MAX_LENGTH == 100
    assert JOB_PAYLOAD_REF_MAX_LENGTH == 500
    assert JOB_IDEMPOTENCY_KEY_MAX_LENGTH == 200
    assert JOB_MODEL_FIELD_MAX_LENGTH == 100


def test_job_out_accepts_valid_payload() -> None:
    payload = _sample_job_payload()
    model = JobOut.model_validate(payload)
    assert model.status is JobStatus.QUEUED
    assert model.model_dump(mode="json") == payload


@pytest.mark.parametrize("missing_field", list(JOB_COLUMNS))
def test_job_out_requires_every_column(missing_field: str) -> None:
    payload = _sample_job_payload()
    del payload[missing_field]
    with pytest.raises(ValidationError):
        JobOut.model_validate(payload)


def test_job_out_forbids_extra_field_and_invalid_status() -> None:
    payload = _sample_job_payload()
    payload["extra_field"] = "x"
    with pytest.raises(ValidationError):
        JobOut.model_validate(payload)
    for status in ("pending", "QUEUED", "", None, 1):
        bad = _sample_job_payload()
        bad["status"] = status
        with pytest.raises(ValidationError):
            JobOut.model_validate(bad)


def test_job_out_keeps_timestamp_strings_verbatim() -> None:
    payload = _sample_job_payload()
    payload["created_at"] = "2026-01-02T03:04:05.678+00:00"
    payload["started_at"] = "2026-01-02T03:04:06.789+00:00"
    payload["finished_at"] = "2026-01-02T03:04:07.890+00:00"
    payload["updated_at"] = "2026-01-02T03:04:08.901+00:00"
    payload["status"] = "done"
    dumped = JobOut.model_validate(payload).model_dump(mode="json")
    assert dumped == payload
    assert dumped["created_at"] == "2026-01-02T03:04:05.678+00:00"


def test_job_list_out_defaults_and_strictness() -> None:
    empty = JobListOut(items=[])
    assert empty.next_cursor is None
    assert empty.model_dump(mode="json") == {"items": [], "next_cursor": None, "total": 0}
    listed = JobListOut(items=[JobOut.model_validate(_sample_job_payload())], next_cursor="c1")
    assert listed.next_cursor == "c1"
    with pytest.raises(ValidationError):
        JobListOut.model_validate({"items": [], "next_cursor": None, "extra": 1})


def test_new_job_id_format_and_uniqueness() -> None:
    ids = {new_job_id() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(_JOB_ID_RE.match(job_id) for job_id in ids)


def test_now_utc_iso_format_and_recency() -> None:
    value = now_utc_iso()
    parsed = _parse_utc_iso(value)
    delta = abs((datetime.now(UTC) - parsed).total_seconds())
    assert delta < 5.0


# ---------------------------------------------------------------------------
# B. 仓储层直调
# ---------------------------------------------------------------------------


def test_repo_create_job_defaults(db_conn: sqlite3.Connection) -> None:
    row, created = create_job(db_conn, {"type": "noop"})
    assert created is True
    _assert_job_schema(row)
    assert row["type"] == "noop"
    assert row["status"] == "queued"
    assert row["attempts"] == 0
    assert row["tokens"] == 0
    for field in (
        "payload_ref",
        "result_ref",
        "error",
        "model",
        "prompt_version",
        "idempotency_key",
        "started_at",
        "finished_at",
    ):
        assert row[field] is None, field
    assert row["created_at"] == row["updated_at"]
    assert get_job(db_conn, str(row["id"])) == row
    assert db_conn.in_transaction is False


def test_repo_create_job_full_fields(db_conn: sqlite3.Connection) -> None:
    data = {
        "type": "vision_ocr",
        "payload_ref": "blob://payloads/1",
        "idempotency_key": "repo-key-1",
        "model": "local-vl",
        "prompt_version": "ocr-v3",
    }
    row, created = create_job(db_conn, data)
    assert created is True
    for field, value in data.items():
        assert row[field] == value
    assert row["status"] == "queued"
    assert row["attempts"] == 0
    assert row["tokens"] == 0
    assert row["result_ref"] is None
    assert row["error"] is None


def test_repo_create_job_idempotent_returns_existing_without_reset(
    db_conn: sqlite3.Connection,
) -> None:
    first, created_first = create_job(db_conn, {"type": "noop", "idempotency_key": "same-key"})
    assert created_first is True
    claimed = claim_next_job(db_conn, now_utc_iso())
    assert claimed is not None and claimed["id"] == first["id"]
    second, created_second = create_job(
        db_conn, {"type": "other", "payload_ref": "blob://other", "idempotency_key": "same-key"}
    )
    assert created_second is False
    assert second == claimed
    assert second["status"] == "running"
    assert second["attempts"] == 1
    assert second["type"] == "noop"
    assert second["payload_ref"] is None
    items, next_cursor, _total = list_jobs(db_conn, limit=50)
    assert len(items) == 1
    assert next_cursor is None


def test_repo_create_job_without_key_creates_each_time(db_conn: sqlite3.Connection) -> None:
    rows = []
    for data in ({"type": "noop"}, {"type": "noop"}, {"type": "noop", "idempotency_key": None}):
        row, created = create_job(db_conn, data)
        assert created is True
        rows.append(row)
    assert len({row["id"] for row in rows}) == 3
    assert all(row["idempotency_key"] is None for row in rows)
    items, _, _total = list_jobs(db_conn, limit=50)
    assert len(items) == 3


def test_repo_create_job_different_keys_create_each(db_conn: sqlite3.Connection) -> None:
    first, created_first = create_job(db_conn, {"type": "noop", "idempotency_key": "k-1"})
    second, created_second = create_job(db_conn, {"type": "noop", "idempotency_key": "k-2"})
    assert created_first is True and created_second is True
    assert first["id"] != second["id"]


def test_repo_create_job_duplicate_id_fallback_returns_conflict(
    db_conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed_id = _fixed_id(99)
    monkeypatch.setattr(jobs_repo, "new_job_id", lambda: fixed_id)
    first, created = create_job(db_conn, {"type": "noop"})
    assert created is True and first["id"] == fixed_id
    with pytest.raises(ConflictError) as excinfo:
        create_job(db_conn, {"type": "noop"})
    error = excinfo.value
    assert error.code == "JOB_DUPLICATE"
    assert error.status_code == 409
    assert error.details == {}
    assert error.message == "Job already exists"
    assert "UNIQUE" not in error.message
    items, _, _total = list_jobs(db_conn, limit=50)
    assert [item["id"] for item in items] == [fixed_id]
    assert db_conn.in_transaction is False


def test_repo_create_job_missing_type_translates_to_422(db_conn: sqlite3.Connection) -> None:
    with pytest.raises(UnprocessableError) as excinfo:
        create_job(db_conn, {"payload_ref": "blob://x"})
    error = excinfo.value
    assert error.code == "VALIDATION_ERROR"
    assert error.status_code == 422
    assert error.details == {}
    assert error.message == "Validation error"
    assert db_conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == 0
    assert db_conn.in_transaction is False


@pytest.mark.parametrize(
    ("message", "expected_type", "code", "status_code"),
    [
        (
            "UNIQUE constraint failed: jobs.idempotency_key",
            ConflictError,
            "JOB_DUPLICATE",
            409,
        ),
        ("CHECK constraint failed: status IN (...)", UnprocessableError, "VALIDATION_ERROR", 422),
        (
            "NOT NULL constraint failed: jobs.type",
            UnprocessableError,
            "VALIDATION_ERROR",
            422,
        ),
        ("some other integrity failure", AppError, "INTERNAL_ERROR", 500),
    ],
)
def test_translate_integrity_error_maps_constraints(
    message: str, expected_type: type[AppError], code: str, status_code: int
) -> None:
    error = jobs_repo._translate_integrity_error(sqlite3.IntegrityError(message))
    assert type(error) is expected_type
    assert error.code == code
    assert error.status_code == status_code
    assert error.details == {}
    assert "constraint" not in error.message.lower()
    assert "integrity" not in error.message.lower()


@pytest.mark.parametrize("job_id", ["job_missing", "job_' OR '1'='1", "job_" + "a" * 4096, "x"])
def test_repo_get_job_missing_returns_none(db_conn: sqlite3.Connection, job_id: str) -> None:
    assert get_job(db_conn, job_id) is None


def test_repo_list_jobs_filters_and_pagination(db_conn: sqlite3.Connection) -> None:
    for number in range(1, 8):
        _insert_job(
            db_conn,
            id=_fixed_id(number),
            type="ocr" if number % 2 else "noop",
            status="queued" if number <= 5 else "done",
        )
    all_items, next_cursor, _total = list_jobs(db_conn, limit=50)
    assert [item["id"] for item in all_items] == [_fixed_id(n) for n in range(1, 8)]
    assert next_cursor is None

    queued_items, _, _total = list_jobs(db_conn, status="queued", limit=50)
    assert [item["id"] for item in queued_items] == [_fixed_id(n) for n in range(1, 6)]

    ocr_items, _, _total = list_jobs(db_conn, type="ocr", limit=50)
    assert [item["id"] for item in ocr_items] == [
        _fixed_id(1),
        _fixed_id(3),
        _fixed_id(5),
        _fixed_id(7),
    ]

    combined, _, _total = list_jobs(db_conn, status="done", type="ocr", limit=50)
    assert [item["id"] for item in combined] == [_fixed_id(7)]

    none_items, none_cursor, _total = list_jobs(db_conn, status="cancelled", limit=50)
    assert none_items == [] and none_cursor is None

    empty_type_items, _, _total = list_jobs(db_conn, type="", limit=50)
    assert empty_type_items == []

    seen: list[str] = []
    cursor: str | None = None
    while True:
        page, cursor, _total = list_jobs(db_conn, limit=3, cursor=cursor)
        assert len(page) <= 3
        seen.extend(str(item["id"]) for item in page)
        if cursor is None:
            break
    assert seen == [_fixed_id(n) for n in range(1, 8)]
    assert len(set(seen)) == 7

    page1, cursor1, _total = list_jobs(db_conn, type="ocr", limit=2)
    assert [item["id"] for item in page1] == [_fixed_id(1), _fixed_id(3)]
    assert cursor1 == _fixed_id(3)
    page2, cursor2, _total = list_jobs(db_conn, type="ocr", limit=2, cursor=cursor1)
    assert [item["id"] for item in page2] == [_fixed_id(5), _fixed_id(7)]
    assert cursor2 is None

    from_empty_cursor, _, _total = list_jobs(db_conn, limit=50, cursor="")
    assert len(from_empty_cursor) == 7
    beyond, beyond_cursor, _total = list_jobs(db_conn, limit=50, cursor=_fixed_id(999))
    assert beyond == [] and beyond_cursor is None


@pytest.mark.parametrize("limit", [0, -1, -100])
def test_repo_list_jobs_limit_validation(db_conn: sqlite3.Connection, limit: int) -> None:
    with pytest.raises(ValueError):
        list_jobs(db_conn, limit=limit)


def test_repo_cancel_job_queued(db_conn: sqlite3.Connection) -> None:
    row, _ = create_job(db_conn, {"type": "noop"})
    job_id = str(row["id"])
    cancelled = cancel_job(db_conn, job_id)
    assert cancelled is not None
    _assert_job_schema(cancelled)
    assert cancelled["status"] == "cancelled"
    assert cancelled["finished_at"] is not None
    _parse_utc_iso(cancelled["finished_at"])
    assert cancelled["finished_at"] == cancelled["updated_at"]
    assert cancelled["attempts"] == 0
    assert cancelled["started_at"] is None
    assert cancelled["result_ref"] is None
    assert cancelled["error"] is None
    assert cancelled["created_at"] == row["created_at"]
    assert get_job(db_conn, job_id) == cancelled
    assert is_cancelled(db_conn, job_id) is True


def test_repo_cancel_job_running(db_conn: sqlite3.Connection) -> None:
    _insert_job(db_conn, id=_fixed_id(1), status="running", attempts=1, started_at=_T0)
    cancelled = cancel_job(db_conn, _fixed_id(1))
    assert cancelled is not None
    assert cancelled["status"] == "cancelled"
    assert cancelled["attempts"] == 1
    assert cancelled["started_at"] == _T0
    assert cancelled["finished_at"] is not None
    assert cancelled["updated_at"] == cancelled["finished_at"]
    assert cancelled["error"] is None
    assert cancelled["result_ref"] is None


@pytest.mark.parametrize("terminal", ["done", "failed", "cancelled"])
def test_repo_cancel_job_terminal_states_conflict(
    db_conn: sqlite3.Connection, terminal: str
) -> None:
    job_id = _fixed_id(2)
    _insert_job(
        db_conn,
        id=job_id,
        status=terminal,
        attempts=2,
        started_at=_T0,
        finished_at=_T1,
        updated_at=_T1,
        error="RuntimeError: boom" if terminal == "failed" else None,
        result_ref="res:1" if terminal == "done" else None,
    )
    before = get_job(db_conn, job_id)
    with pytest.raises(ConflictError) as excinfo:
        cancel_job(db_conn, job_id)
    error = excinfo.value
    assert error.code == "JOB_NOT_CANCELLABLE"
    assert error.status_code == 409
    assert error.details == {}
    assert error.message == "Job cannot be cancelled in its current status"
    assert get_job(db_conn, job_id) == before
    assert db_conn.in_transaction is False


def test_repo_cancel_job_missing_returns_none(db_conn: sqlite3.Connection) -> None:
    assert cancel_job(db_conn, "job_missing") is None
    assert cancel_job(db_conn, "job_' OR '1'='1") is None
    assert db_conn.in_transaction is False


def test_repo_retry_job_failed_resets_fields(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(1)
    row = _insert_job(
        db_conn,
        id=job_id,
        type="ocr",
        status="failed",
        attempts=3,
        payload_ref="blob://p",
        error="RuntimeError: boom",
        model="m-1",
        prompt_version="v-1",
        idempotency_key="retry-key",
        created_at=_T0,
        started_at=_T0,
        finished_at=_T1,
        updated_at=_T1,
    )
    retried = retry_job(db_conn, job_id)
    assert retried is not None
    _assert_job_schema(retried)
    assert retried["status"] == "queued"
    assert retried["attempts"] == 0
    assert retried["error"] is None
    assert retried["started_at"] is None
    assert retried["finished_at"] is None
    _parse_utc_iso(retried["updated_at"])
    for field in (
        "id",
        "type",
        "payload_ref",
        "result_ref",
        "model",
        "prompt_version",
        "tokens",
        "idempotency_key",
        "created_at",
    ):
        assert retried[field] == row[field], field
    assert get_job(db_conn, job_id) == retried
    assert is_cancelled(db_conn, job_id) is False


@pytest.mark.parametrize("current", ["queued", "running", "done", "cancelled"])
def test_repo_retry_job_non_failed_conflict(db_conn: sqlite3.Connection, current: str) -> None:
    job_id = _fixed_id(3)
    _insert_job(
        db_conn,
        id=job_id,
        status=current,
        attempts=1,
        started_at=_T0 if current != "queued" else None,
        finished_at=_T1 if current in ("done", "cancelled") else None,
        updated_at=_T1,
        error="RuntimeError: boom" if current == "done" else None,
    )
    before = get_job(db_conn, job_id)
    with pytest.raises(ConflictError) as excinfo:
        retry_job(db_conn, job_id)
    error = excinfo.value
    assert error.code == "JOB_NOT_RETRYABLE"
    assert error.status_code == 409
    assert error.details == {}
    assert error.message == "Job cannot be retried in its current status"
    assert get_job(db_conn, job_id) == before
    assert db_conn.in_transaction is False


def test_repo_retry_job_missing_returns_none(db_conn: sqlite3.Connection) -> None:
    assert retry_job(db_conn, "job_missing") is None
    assert retry_job(db_conn, "job_' OR '1'='1") is None
    assert db_conn.in_transaction is False


def test_repo_claim_next_job_empty_returns_none(db_conn: sqlite3.Connection) -> None:
    assert claim_next_job(db_conn, now_utc_iso()) is None
    assert db_conn.in_transaction is False


def test_repo_claim_next_job_orders_by_created_at_then_id(db_conn: sqlite3.Connection) -> None:
    _insert_job(db_conn, id=_fixed_id(10), created_at=_T2)
    _insert_job(db_conn, id=_fixed_id(20), created_at=_T1)
    _insert_job(db_conn, id=_fixed_id(30), created_at=_T1)
    claimed_first = claim_next_job(db_conn, _T_LATER)
    assert claimed_first is not None
    assert claimed_first["id"] == _fixed_id(20)
    assert claimed_first["status"] == "running"
    assert claimed_first["attempts"] == 1
    assert claimed_first["started_at"] == _T_LATER
    assert claimed_first["updated_at"] == _T_LATER
    assert claimed_first["result_ref"] is None
    claimed_second = claim_next_job(db_conn, _T_LATER)
    assert claimed_second is not None and claimed_second["id"] == _fixed_id(30)
    claimed_third = claim_next_job(db_conn, _T_LATER)
    assert claimed_third is not None and claimed_third["id"] == _fixed_id(10)
    assert claim_next_job(db_conn, _T_LATER) is None
    stored = get_job(db_conn, _fixed_id(20))
    assert stored == claimed_first


def test_repo_claim_next_job_skips_non_queued(db_conn: sqlite3.Connection) -> None:
    _insert_job(
        db_conn, id=_fixed_id(1), status="done", attempts=1, started_at=_T0, finished_at=_T1
    )
    _insert_job(
        db_conn, id=_fixed_id(2), status="failed", attempts=3, started_at=_T0, finished_at=_T1
    )
    _insert_job(db_conn, id=_fixed_id(3), status="running", attempts=1, started_at=_T0)
    _insert_job(db_conn, id=_fixed_id(4), status="cancelled", started_at=_T0, finished_at=_T1)
    assert claim_next_job(db_conn, now_utc_iso()) is None
    _insert_job(db_conn, id=_fixed_id(5), status="queued")
    claimed = claim_next_job(db_conn, _T_LATER)
    assert claimed is not None and claimed["id"] == _fixed_id(5)
    assert claim_next_job(db_conn, _T_LATER) is None


def test_repo_claim_next_job_increments_existing_attempts(db_conn: sqlite3.Connection) -> None:
    _insert_job(db_conn, id=_fixed_id(6), status="queued", attempts=2)
    claimed = claim_next_job(db_conn, _T_LATER)
    assert claimed is not None
    assert claimed["attempts"] == 3
    assert claimed["status"] == "running"


def test_repo_mark_done_only_when_running(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(1)
    _insert_job(db_conn, id=job_id, status="running", attempts=1, started_at=_T0)
    done = mark_done(db_conn, job_id, "res:1", 12, _T_LATER)
    assert done is not None
    _assert_job_schema(done)
    assert done["status"] == "done"
    assert done["result_ref"] == "res:1"
    assert done["tokens"] == 12
    assert done["finished_at"] == _T_LATER
    assert done["updated_at"] == _T_LATER
    assert done["error"] is None
    assert done["attempts"] == 1
    assert done["started_at"] == _T0
    again = mark_done(db_conn, job_id, "res:2", 99, _T2)
    assert again == done
    assert get_job(db_conn, job_id) == done
    assert mark_done(db_conn, "job_missing", "res:x", 0, _T2) is None


def test_repo_mark_done_clears_previous_error(db_conn: sqlite3.Connection) -> None:
    """成功时 error 置 NULL：running 行上此前失败尝试留下的 error 被清空，attempts 保留。"""
    job_id = _fixed_id(4)
    _insert_job(
        db_conn,
        id=job_id,
        status="running",
        attempts=2,
        started_at=_T0,
        error="RuntimeError: previous attempt",
        updated_at=_T0,
    )
    done = mark_done(db_conn, job_id, "res:ok", 4, _T_LATER)
    assert done is not None
    _assert_job_schema(done)
    assert done["status"] == "done"
    assert done["error"] is None
    assert done["attempts"] == 2
    assert done["result_ref"] == "res:ok"
    assert done["tokens"] == 4
    assert done["finished_at"] == _T_LATER
    assert done["updated_at"] == _T_LATER
    assert get_job(db_conn, job_id) == done


def test_repo_mark_done_does_not_override_cancelled(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(2)
    _insert_job(
        db_conn,
        id=job_id,
        status="running",
        attempts=1,
        started_at=_T0,
        error="RuntimeError: earlier",
    )
    cancelled = cancel_job(db_conn, job_id)
    assert cancelled is not None
    assert cancelled["error"] == "RuntimeError: earlier"
    result = mark_done(db_conn, job_id, "should-not-write", 9, _T_LATER)
    assert result == cancelled
    assert result is not None
    assert result["status"] == "cancelled"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["error"] == "RuntimeError: earlier"
    assert result["finished_at"] == cancelled["finished_at"]
    assert result["updated_at"] == cancelled["updated_at"]


def test_repo_mark_done_rejects_negative_tokens(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(3)
    _insert_job(db_conn, id=job_id, status="running", attempts=1, started_at=_T0)
    with pytest.raises(UnprocessableError) as excinfo:
        mark_done(db_conn, job_id, "res:x", -1, _T_LATER)
    assert excinfo.value.code == "VALIDATION_ERROR"
    assert excinfo.value.status_code == 422
    stored = get_job(db_conn, job_id)
    assert stored is not None
    assert stored["status"] == "running"
    assert stored["result_ref"] is None
    assert stored["tokens"] == 0
    assert db_conn.in_transaction is False


def test_repo_mark_failed_attempt_requeues_below_max(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(1)
    _insert_job(db_conn, id=job_id, status="running", attempts=1, started_at=_T0)
    result = mark_failed_attempt(db_conn, job_id, "RuntimeError: boom", _T_LATER, max_attempts=3)
    assert result is not None
    _assert_job_schema(result)
    assert result["status"] == "queued"
    assert result["attempts"] == 1
    assert result["error"] == "RuntimeError: boom"
    assert result["finished_at"] is None
    assert result["updated_at"] == _T_LATER
    assert result["started_at"] == _T0
    assert result["result_ref"] is None
    assert result["tokens"] == 0


def test_repo_mark_failed_attempt_fails_at_max(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(2)
    _insert_job(db_conn, id=job_id, status="running", attempts=3, started_at=_T0)
    result = mark_failed_attempt(db_conn, job_id, "RuntimeError: boom", _T_LATER, max_attempts=3)
    assert result is not None
    assert result["status"] == "failed"
    assert result["attempts"] == 3
    assert result["error"] == "RuntimeError: boom"
    assert result["finished_at"] == _T_LATER
    assert result["updated_at"] == _T_LATER
    assert result["started_at"] == _T0


def test_repo_mark_failed_attempt_default_max_attempts(db_conn: sqlite3.Connection) -> None:
    _insert_job(db_conn, id=_fixed_id(10), status="running", attempts=2, started_at=_T0)
    below = mark_failed_attempt(db_conn, _fixed_id(10), "E: below", _T_LATER)
    assert below is not None and below["status"] == "queued"
    _insert_job(db_conn, id=_fixed_id(11), status="running", attempts=3, started_at=_T0)
    at_max = mark_failed_attempt(db_conn, _fixed_id(11), "E: at max", _T_LATER)
    assert at_max is not None and at_max["status"] == "failed"
    assert at_max["finished_at"] == _T_LATER


def test_repo_mark_failed_attempt_keeps_cancelled_unchanged(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(4)
    _insert_job(db_conn, id=job_id, status="running", attempts=1, started_at=_T0)
    cancelled = cancel_job(db_conn, job_id)
    assert cancelled is not None
    result = mark_failed_attempt(db_conn, job_id, "RuntimeError: late", _T_LATER, max_attempts=3)
    assert result == cancelled
    assert result is not None
    assert result["status"] == "cancelled"
    assert result["error"] is None
    assert result["attempts"] == 1


@pytest.mark.parametrize("current", ["queued", "done", "failed", "cancelled"])
def test_repo_mark_failed_attempt_non_running_unchanged(
    db_conn: sqlite3.Connection, current: str
) -> None:
    job_id = _fixed_id(5)
    _insert_job(
        db_conn,
        id=job_id,
        status=current,
        attempts=1,
        started_at=_T0 if current != "queued" else None,
        finished_at=_T1 if current in ("done", "failed", "cancelled") else None,
        updated_at=_T1,
        error="RuntimeError: old" if current == "failed" else None,
    )
    before = get_job(db_conn, job_id)
    result = mark_failed_attempt(db_conn, job_id, "RuntimeError: new", _T_LATER, max_attempts=3)
    assert result == before
    assert get_job(db_conn, job_id) == before


def test_repo_mark_failed_attempt_missing_returns_none(db_conn: sqlite3.Connection) -> None:
    assert mark_failed_attempt(db_conn, "job_missing", "E: x", _T_LATER) is None


@pytest.mark.parametrize("max_attempts", [0, -1, 1.5, True, "3", None])
def test_repo_mark_failed_attempt_max_attempts_validation(
    db_conn: sqlite3.Connection, max_attempts: Any
) -> None:
    with pytest.raises(ValueError):
        mark_failed_attempt(db_conn, _fixed_id(1), "E: x", _T_LATER, max_attempts=max_attempts)


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        ("queued", False),
        ("running", False),
        ("done", False),
        ("failed", False),
        ("cancelled", True),
    ],
)
def test_repo_is_cancelled_states(
    db_conn: sqlite3.Connection, current: str, expected: bool
) -> None:
    _insert_job(db_conn, id=_fixed_id(1), status=current)
    assert is_cancelled(db_conn, _fixed_id(1)) is expected


def test_repo_is_cancelled_missing_returns_false(db_conn: sqlite3.Connection) -> None:
    assert is_cancelled(db_conn, "job_missing") is False


# ---------------------------------------------------------------------------
# C. API 创建 / 查询
# ---------------------------------------------------------------------------


def test_create_job_minimal_defaults(jobs_client: TestClient, tmp_path: Path) -> None:
    """最小请求 ``{"type":"noop"}`` → 201，默认值、UTC 毫秒时间、GET/列表回读一致。"""
    assert _db_path(jobs_client) == tmp_path / _DB_FILE
    response = jobs_client.post(_JOBS_PATH, json={"type": "noop"})
    assert response.status_code == 201, response.text
    payload = response.json()
    _assert_job_schema(payload)
    assert payload["type"] == "noop"
    assert payload["status"] == "queued"
    assert payload["attempts"] == 0
    assert payload["tokens"] == 0
    for field in (
        "payload_ref",
        "result_ref",
        "error",
        "model",
        "prompt_version",
        "idempotency_key",
        "started_at",
        "finished_at",
    ):
        assert payload[field] is None, field
    assert payload["created_at"] == payload["updated_at"]
    _parse_utc_iso(payload["created_at"])
    read = jobs_client.get(f"{_JOBS_PATH}/{payload['id']}")
    assert read.status_code == 200
    assert read.json() == payload
    listed = jobs_client.get(_JOBS_PATH)
    assert listed.status_code == 200
    assert listed.json() == {"items": [payload], "next_cursor": None, "total": 1}
    assert _db_path(jobs_client).exists()


def test_create_job_full_fields(jobs_client: TestClient) -> None:
    body = {
        "type": "vision_ocr",
        "payload_ref": "blob://payloads/1",
        "idempotency_key": "idem-full-1",
        "model": "local-vl",
        "prompt_version": "ocr-v3",
    }
    response = _post_job(jobs_client, body)
    assert response.status_code == 201, response.text
    payload = response.json()
    _assert_job_schema(payload)
    for field, value in body.items():
        assert payload[field] == value, field
    assert payload["status"] == "queued"
    assert payload["attempts"] == 0
    assert payload["tokens"] == 0
    assert payload["result_ref"] is None
    assert payload["error"] is None
    assert payload["started_at"] is None
    assert payload["finished_at"] is None
    assert jobs_client.get(f"{_JOBS_PATH}/{payload['id']}").json() == payload


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "job_" + "0" * 32),
        ("status", "done"),
        ("attempts", 5),
        ("result_ref", "res:1"),
        ("error", "RuntimeError: x"),
        ("tokens", 9),
        ("created_at", _T0),
        ("started_at", _T0),
        ("finished_at", _T0),
        ("updated_at", _T0),
        ("priority", 5),
        ("payload", {"ref": "x"}),
    ],
)
def test_create_job_rejects_unknown_fields(jobs_client: TestClient, field: str, value: Any) -> None:
    """客户端不能指定服务端管理字段或任意未知字段：422 且不落库。"""
    response = _post_job(jobs_client, {"type": "noop", field: value})
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert jobs_client.get(_JOBS_PATH).json() == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"type": ""},
        {"type": "t" * (JOB_TYPE_MAX_LENGTH + 1)},
        {"type": None},
        {"type": 123},
        {"type": ["noop"]},
        {"type": "noop", "payload_ref": "p" * (JOB_PAYLOAD_REF_MAX_LENGTH + 1)},
        {"type": "noop", "idempotency_key": ""},
        {"type": "noop", "idempotency_key": "k" * (JOB_IDEMPOTENCY_KEY_MAX_LENGTH + 1)},
        {"type": "noop", "model": "m" * (JOB_MODEL_FIELD_MAX_LENGTH + 1)},
        {"type": "noop", "prompt_version": "v" * (JOB_MODEL_FIELD_MAX_LENGTH + 1)},
        {"type": "noop", "payload_ref": 123},
        {"type": "noop", "idempotency_key": 123},
    ],
)
def test_create_job_rejects_invalid_body(jobs_client: TestClient, body: dict[str, Any]) -> None:
    response = _post_job(jobs_client, body)
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert jobs_client.get(_JOBS_PATH).json() == {"items": [], "next_cursor": None, "total": 0}


@pytest.mark.parametrize("content", [b"[]", b'"noop"', b"null", b"{", b"not json", b""])
def test_create_job_rejects_malformed_json(jobs_client: TestClient, content: bytes) -> None:
    response = jobs_client.post(
        _JOBS_PATH, content=content, headers={"Content-Type": "application/json"}
    )
    _assert_error(response, 422, "VALIDATION_ERROR")
    assert jobs_client.get(_JOBS_PATH).json() == {"items": [], "next_cursor": None, "total": 0}


def test_create_job_accepts_boundary_lengths(jobs_client: TestClient) -> None:
    body = {
        "type": "t" * JOB_TYPE_MAX_LENGTH,
        "payload_ref": "p" * JOB_PAYLOAD_REF_MAX_LENGTH,
        "idempotency_key": "k" * JOB_IDEMPOTENCY_KEY_MAX_LENGTH,
        "model": "m" * JOB_MODEL_FIELD_MAX_LENGTH,
        "prompt_version": "v" * JOB_MODEL_FIELD_MAX_LENGTH,
    }
    response = _post_job(jobs_client, body)
    assert response.status_code == 201, response.text
    payload = response.json()
    _assert_job_schema(payload)
    for field, value in body.items():
        assert payload[field] == value, field
    assert len(payload["type"]) == 100
    assert len(payload["payload_ref"]) == 500
    assert len(payload["idempotency_key"]) == 200
    assert len(payload["model"]) == 100
    assert len(payload["prompt_version"]) == 100
    assert jobs_client.get(f"{_JOBS_PATH}/{payload['id']}").json() == payload


def test_list_jobs_empty(jobs_client: TestClient) -> None:
    response = jobs_client.get(_JOBS_PATH)
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}


def test_list_jobs_filters_status_and_type(jobs_client: TestClient) -> None:
    created: list[dict[str, Any]] = []
    for job_type in ("noop", "ocr", "ocr", "grade"):
        response = _post_job(jobs_client, {"type": job_type})
        assert response.status_code == 201, response.text
        created.append(response.json())
    done_id = created[0]["id"]
    failed_id = created[1]["id"]
    cancelled_id = created[2]["id"]
    queued_id = created[3]["id"]
    db_path = _db_path(jobs_client)
    _update_job_at(
        db_path,
        done_id,
        status="done",
        attempts=1,
        started_at=_T0,
        finished_at=_T1,
        updated_at=_T1,
        result_ref="res:done",
    )
    _update_job_at(
        db_path,
        failed_id,
        status="failed",
        attempts=3,
        started_at=_T0,
        finished_at=_T1,
        updated_at=_T1,
        error="RuntimeError: boom",
    )
    _update_job_at(
        db_path,
        cancelled_id,
        status="cancelled",
        started_at=_T0,
        finished_at=_T1,
        updated_at=_T1,
    )
    all_payload = jobs_client.get(_JOBS_PATH).json()
    assert [item["id"] for item in all_payload["items"]] == sorted(item["id"] for item in created)
    assert all_payload["next_cursor"] is None
    for item in all_payload["items"]:
        _assert_job_schema(item)

    def ids_for(**params: Any) -> list[str]:
        response = jobs_client.get(_JOBS_PATH, params=params)
        assert response.status_code == 200, response.text
        payload = response.json()
        for item in payload["items"]:
            _assert_job_schema(item)
        return [item["id"] for item in payload["items"]]

    assert ids_for(status="queued") == [queued_id]
    assert ids_for(status="done") == [done_id]
    assert ids_for(status="failed") == [failed_id]
    assert ids_for(status="cancelled") == [cancelled_id]
    assert ids_for(status="running") == []
    assert ids_for(type="ocr") == sorted([failed_id, cancelled_id])
    assert ids_for(type="noop") == [done_id]
    assert ids_for(type="grade") == [queued_id]
    assert ids_for(status="failed", type="ocr") == [failed_id]
    assert ids_for(status="queued", type="ocr") == []
    assert ids_for(status="done", type="ocr") == []
    assert ids_for(type="unknown_type") == []


@pytest.mark.parametrize(
    "query",
    [
        "status=unknown",
        "status=QUEUED",
        "status=",
        "limit=0",
        "limit=201",
        "limit=-1",
        "limit=abc",
        "limit=1.5",
    ],
)
def test_list_jobs_invalid_query_params(jobs_client: TestClient, query: str) -> None:
    response = jobs_client.get(f"{_JOBS_PATH}?{query}")
    _assert_error(response, 422, "VALIDATION_ERROR")


def test_list_jobs_type_filter_empty_string(jobs_client: TestClient) -> None:
    assert _post_job(jobs_client, {"type": "noop"}).status_code == 201
    response = jobs_client.get(f"{_JOBS_PATH}?type=")
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None, "total": 0}


def test_list_jobs_default_limit_50(jobs_client: TestClient) -> None:
    created_ids: list[str] = []
    for _ in range(51):
        response = _post_job(jobs_client, {"type": "noop"})
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])
    first_page = jobs_client.get(_JOBS_PATH).json()
    assert len(first_page["items"]) == 50
    assert first_page["next_cursor"] == first_page["items"][-1]["id"]
    second_page = jobs_client.get(_JOBS_PATH, params={"cursor": first_page["next_cursor"]}).json()
    assert len(second_page["items"]) == 1
    assert second_page["next_cursor"] is None
    collected = [item["id"] for item in first_page["items"] + second_page["items"]]
    assert collected == sorted(created_ids)
    assert len(set(collected)) == 51
    all_with_max = jobs_client.get(_JOBS_PATH, params={"limit": 200}).json()
    assert len(all_with_max["items"]) == 51
    assert all_with_max["next_cursor"] is None
    one_item = jobs_client.get(_JOBS_PATH, params={"limit": 1}).json()
    assert len(one_item["items"]) == 1
    assert one_item["next_cursor"] == one_item["items"][0]["id"]


def test_list_jobs_cursor_pagination_no_duplicate_no_missing(jobs_client: TestClient) -> None:
    created_ids: list[str] = []
    for _ in range(7):
        response = _post_job(jobs_client, {"type": "noop"})
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])
    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        page = jobs_client.get(_JOBS_PATH, params=params)
        assert page.status_code == 200, page.text
        payload = page.json()
        page_ids = [item["id"] for item in payload["items"]]
        assert len(page_ids) <= 2
        if collected and page_ids:
            assert page_ids[0] > collected[-1]
        collected.extend(page_ids)
        pages += 1
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert cursor == page_ids[-1]
        assert pages < 10
    assert pages == 4
    assert len(collected) == 7
    assert len(set(collected)) == 7
    assert collected == sorted(created_ids)
    assert set(collected) == set(created_ids)

    first_from_empty_cursor = jobs_client.get(_JOBS_PATH, params={"limit": 2, "cursor": ""}).json()
    assert [item["id"] for item in first_from_empty_cursor["items"]] == collected[:2]
    beyond = jobs_client.get(_JOBS_PATH, params={"cursor": "job_" + "f" * 32}).json()
    assert beyond == {"items": [], "next_cursor": None, "total": 7}


def test_get_job_ok_and_missing(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop", "payload_ref": "blob://x"}).json()
    read = jobs_client.get(f"{_JOBS_PATH}/{created['id']}")
    assert read.status_code == 200
    assert read.json() == created
    missing = jobs_client.get(f"{_JOBS_PATH}/job_missing")
    error = _assert_error(missing, 404, "JOB_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Job not found"


@pytest.mark.parametrize("job_id", _SPECIAL_JOB_IDS)
def test_get_job_special_ids_return_404(jobs_client: TestClient, job_id: str) -> None:
    response = jobs_client.get(f"{_JOBS_PATH}/{quote(job_id, safe='')}")
    error = _assert_error(response, 404, "JOB_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Job not found"


def test_health_and_capabilities_unchanged(jobs_client: TestClient) -> None:
    health = jobs_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    capabilities = jobs_client.get("/api/v1/capabilities")
    assert capabilities.status_code == 200
    assert capabilities.json() == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }
    assert capabilities.json()["features"] == []


def test_health_and_capabilities_do_not_create_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    db_path = tmp_path / "meta-only.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/health").status_code == 200
        capabilities = client.get("/api/v1/capabilities")
        assert capabilities.status_code == 200
        assert capabilities.json()["features"] == []
    assert not db_path.exists()


def test_openapi_lists_jobs_routes_and_schemas(jobs_client: TestClient) -> None:
    response = jobs_client.get("/openapi.json")
    assert response.status_code == 200
    openapi = response.json()
    paths = openapi["paths"]
    assert {"get", "post"} <= set(paths["/api/v1/jobs"])
    assert {"get"} <= set(paths["/api/v1/jobs/{job_id}"])
    assert {"post"} <= set(paths["/api/v1/jobs/{job_id}/cancel"])
    assert {"post"} <= set(paths["/api/v1/jobs/{job_id}/retry"])
    params = {param["name"]: param for param in paths["/api/v1/jobs"]["get"]["parameters"]}
    assert set(params) == {"status", "type", "limit", "cursor"}
    limit_schema = params["limit"]["schema"]
    assert limit_schema["default"] == 50
    assert limit_schema["minimum"] == 1
    assert limit_schema["maximum"] == 200
    schemas = openapi["components"]["schemas"]
    assert set(schemas["JobOut"]["properties"]) == set(JOB_COLUMNS)
    for schema_name in ("JobCreate", "JobOut", "JobListOut", "JobStatus"):
        assert schema_name in schemas, schema_name
    for path in (
        "/api/v1/health",
        "/api/v1/capabilities",
        "/api/v1/sources",
        "/api/v1/knowledge-nodes",
        "/api/v1/questions",
        "/api/v1/reviews/pending",
    ):
        assert path in paths, path


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("put", _JOBS_PATH),
        ("delete", _JOBS_PATH),
        ("patch", _JOBS_PATH),
        ("post", "/api/v1/jobs/{job_id}"),
        ("put", "/api/v1/jobs/{job_id}"),
        ("delete", "/api/v1/jobs/{job_id}"),
        ("get", "/api/v1/jobs/{job_id}/cancel"),
        ("get", "/api/v1/jobs/{job_id}/retry"),
    ],
)
def test_jobs_routes_method_not_allowed(jobs_client: TestClient, method: str, path: str) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    concrete_path = path.replace("{job_id}", created["id"])
    response = jobs_client.request(method, concrete_path)
    _assert_error(response, 405, "METHOD_NOT_ALLOWED")


def test_job_timestamps_are_returned_verbatim(jobs_client: TestClient) -> None:
    db_path = _db_path(jobs_client)
    assert jobs_client.get(_JOBS_PATH).status_code == 200  # 先触发懒迁移
    _insert_job_at(
        db_path,
        id=_fixed_id(7),
        created_at="2026-01-02T03:04:05.678+00:00",
        updated_at="2026-01-02T03:04:06.789+00:00",
    )
    response = jobs_client.get(f"{_JOBS_PATH}/{_fixed_id(7)}")
    assert response.status_code == 200, response.text
    payload = response.json()
    _assert_job_schema(payload)
    assert payload["created_at"] == "2026-01-02T03:04:05.678+00:00"
    assert payload["updated_at"] == "2026-01-02T03:04:06.789+00:00"


# ---------------------------------------------------------------------------
# D. 幂等键
# ---------------------------------------------------------------------------


def test_idempotency_same_key_second_post_returns_200_same_job(
    jobs_client: TestClient,
) -> None:
    body = {"type": "noop", "idempotency_key": "idem-1", "payload_ref": "blob://1"}
    first = _post_job(jobs_client, body)
    assert first.status_code == 201, first.text
    first_job = first.json()
    second = _post_job(jobs_client, body)
    assert second.status_code == 200, second.text
    assert second.json() == first_job
    listed = jobs_client.get(_JOBS_PATH).json()
    assert listed == {"items": [first_job], "next_cursor": None, "total": 1}
    assert jobs_client.get(f"{_JOBS_PATH}/{first_job['id']}").json() == first_job


def test_idempotency_second_post_does_not_reset_existing_state(
    jobs_client: TestClient,
) -> None:
    created = _post_job(jobs_client, {"type": "noop", "idempotency_key": "idem-state"}).json()
    cancelled = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    assert cancelled.status_code == 200
    cancelled_job = cancelled.json()
    again = _post_job(
        jobs_client,
        {
            "type": "other_type",
            "idempotency_key": "idem-state",
            "payload_ref": "blob://different",
        },
    )
    assert again.status_code == 200, again.text
    assert again.json() == cancelled_job
    assert again.json()["id"] == created["id"]
    assert again.json()["type"] == "noop"
    assert again.json()["status"] == "cancelled"
    assert again.json()["payload_ref"] is None
    listed = jobs_client.get(_JOBS_PATH).json()
    assert len(listed["items"]) == 1


def test_idempotency_different_keys_create_each(jobs_client: TestClient) -> None:
    first = _post_job(jobs_client, {"type": "noop", "idempotency_key": "key-a"})
    second = _post_job(jobs_client, {"type": "noop", "idempotency_key": "key-b"})
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] != second.json()["id"]
    listed = jobs_client.get(_JOBS_PATH).json()
    assert len(listed["items"]) == 2
    assert {item["idempotency_key"] for item in listed["items"]} == {"key-a", "key-b"}


def test_idempotency_no_key_creates_each(jobs_client: TestClient) -> None:
    bodies = [{"type": "noop"}, {"type": "noop", "idempotency_key": None}, {"type": "noop"}]
    ids: list[str] = []
    for body in bodies:
        response = _post_job(jobs_client, body)
        assert response.status_code == 201, response.text
        payload = response.json()
        assert payload["idempotency_key"] is None
        ids.append(payload["id"])
    assert len(set(ids)) == 3
    listed = jobs_client.get(_JOBS_PATH).json()
    assert len(listed["items"]) == 3
    assert all(item["idempotency_key"] is None for item in listed["items"])


def test_idempotency_max_length_key_works(jobs_client: TestClient) -> None:
    key = "k" * JOB_IDEMPOTENCY_KEY_MAX_LENGTH
    first = _post_job(jobs_client, {"type": "noop", "idempotency_key": key})
    assert first.status_code == 201, first.text
    second = _post_job(jobs_client, {"type": "noop", "idempotency_key": key})
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["idempotency_key"] == key
    assert len(jobs_client.get(_JOBS_PATH).json()["items"]) == 1


def test_idempotency_concurrent_same_key_exactly_one_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    """两线程各自 TestClient + Barrier 并发 POST 同一幂等键：每轮恰 1×201 + 1×200。"""
    from app.main import create_app

    db_path = tmp_path / "idem-concurrent.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    rounds = 5
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in range(2)]
        # 预热：先完成首次懒迁移，避免已知的并发首次迁移缺陷干扰幂等验证。
        assert clients[0].get(_JOBS_PATH).status_code == 200
        for round_index in range(rounds):
            key = f"idem-concurrent-{round_index}"
            bodies = [
                {"type": "noop", "idempotency_key": key},
                {"type": "noop", "idempotency_key": key},
            ]
            results = _run_concurrent_posts(clients, bodies)
            statuses = sorted(status for status, _ in results)
            assert statuses == [200, 201], results
            payloads = [payload for _, payload in results]
            _assert_job_schema(payloads[0])
            _assert_job_schema(payloads[1])
            assert payloads[0] == payloads[1]
            assert payloads[0]["idempotency_key"] == key
        listed = clients[0].get(_JOBS_PATH, params={"limit": 200}).json()
        assert len(listed["items"]) == rounds
        assert len({item["id"] for item in listed["items"]}) == rounds
        assert {item["idempotency_key"] for item in listed["items"]} == {
            f"idem-concurrent-{index}" for index in range(rounds)
        }


def test_idempotency_concurrent_different_keys_all_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    db_path = tmp_path / "idem-concurrent-different.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in range(2)]
        assert clients[0].get(_JOBS_PATH).status_code == 200
        bodies = [
            {"type": "noop", "idempotency_key": "concurrent-a"},
            {"type": "noop", "idempotency_key": "concurrent-b"},
        ]
        results = _run_concurrent_posts(clients, bodies)
        assert sorted(status for status, _ in results) == [201, 201]
        ids = {payload["id"] for _, payload in results}
        assert len(ids) == 2
        listed = clients[0].get(_JOBS_PATH).json()
        assert len(listed["items"]) == 2


# ---------------------------------------------------------------------------
# E. 取消 API
# ---------------------------------------------------------------------------


def test_cancel_queued_job_via_api(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    response = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    assert response.status_code == 200, response.text
    cancelled = response.json()
    _assert_job_schema(cancelled)
    assert cancelled["id"] == created["id"]
    assert cancelled["type"] == "noop"
    assert cancelled["status"] == "cancelled"
    assert cancelled["attempts"] == 0
    assert cancelled["tokens"] == 0
    assert cancelled["started_at"] is None
    assert cancelled["result_ref"] is None
    assert cancelled["error"] is None
    assert cancelled["finished_at"] is not None
    _parse_utc_iso(cancelled["finished_at"])
    assert cancelled["updated_at"] == cancelled["finished_at"]
    assert cancelled["created_at"] == created["created_at"]
    assert jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json() == cancelled
    listed = jobs_client.get(_JOBS_PATH, params={"status": "cancelled"}).json()
    assert [item["id"] for item in listed["items"]] == [created["id"]]


def test_cancel_already_cancelled_returns_409(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    first = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    assert first.status_code == 200
    cancelled = first.json()
    second = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    error = _assert_error(second, 409, "JOB_NOT_CANCELLABLE")
    assert error["details"] == {}
    assert error["message"] == "Job cannot be cancelled in its current status"
    assert jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json() == cancelled


def test_cancel_running_job_via_api(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    _update_job_at(
        _db_path(jobs_client),
        created["id"],
        status="running",
        attempts=1,
        started_at=_T0,
        updated_at=_T0,
    )
    response = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    assert response.status_code == 200, response.text
    cancelled = response.json()
    _assert_job_schema(cancelled)
    assert cancelled["status"] == "cancelled"
    assert cancelled["attempts"] == 1
    assert cancelled["started_at"] == _T0
    assert cancelled["finished_at"] is not None
    assert cancelled["updated_at"] == cancelled["finished_at"]
    assert cancelled["error"] is None
    assert cancelled["result_ref"] is None


def test_cancel_done_job_returns_409(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    worker = JobWorker(_db_path(jobs_client))
    done = asyncio.run(worker.run_once())
    assert done is not None and done["status"] == "done"
    response = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    error = _assert_error(response, 409, "JOB_NOT_CANCELLABLE")
    assert error["details"] == {}
    assert error["message"] == "Job cannot be cancelled in its current status"
    stored = jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json()
    assert stored == done
    assert stored["status"] == "done"
    assert stored["result_ref"] == "noop:ok"


def test_cancel_failed_job_returns_409(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()

    def failing_handler(ctx: JobContext) -> None:
        raise RuntimeError("boom")

    worker = JobWorker(_db_path(jobs_client), {"noop": failing_handler}, max_attempts=1)
    failed = asyncio.run(worker.run_once())
    assert failed is not None and failed["status"] == "failed"
    response = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    error = _assert_error(response, 409, "JOB_NOT_CANCELLABLE")
    assert error["details"] == {}
    stored = jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json()
    assert stored == failed
    assert stored["status"] == "failed"
    assert stored["error"] == "RuntimeError: boom"


def test_cancel_missing_job_returns_404(jobs_client: TestClient) -> None:
    response = jobs_client.post(f"{_JOBS_PATH}/job_missing/cancel")
    error = _assert_error(response, 404, "JOB_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Job not found"


@pytest.mark.parametrize("job_id", _SPECIAL_JOB_IDS)
def test_cancel_special_ids_return_404(jobs_client: TestClient, job_id: str) -> None:
    response = jobs_client.post(f"{_JOBS_PATH}/{quote(job_id, safe='')}/cancel")
    error = _assert_error(response, 404, "JOB_NOT_FOUND")
    assert error["details"] == {}


# ---------------------------------------------------------------------------
# F. 重试 API
# ---------------------------------------------------------------------------


def test_retry_failed_job_resets_and_requeues(jobs_client: TestClient) -> None:
    created = _post_job(
        jobs_client,
        {
            "type": "noop",
            "payload_ref": "blob://retry",
            "model": "m-1",
            "prompt_version": "p-1",
            "idempotency_key": "retry-key-1",
        },
    ).json()

    def failing_handler(ctx: JobContext) -> None:
        raise RuntimeError("boom")

    worker = JobWorker(_db_path(jobs_client), {"noop": failing_handler}, max_attempts=1)
    failed = asyncio.run(worker.run_once())
    assert failed is not None
    assert failed["status"] == "failed"
    assert failed["attempts"] == 1
    assert failed["error"] == "RuntimeError: boom"
    response = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/retry")
    assert response.status_code == 200, response.text
    retried = response.json()
    _assert_job_schema(retried)
    assert retried["status"] == "queued"
    assert retried["attempts"] == 0
    assert retried["error"] is None
    assert retried["started_at"] is None
    assert retried["finished_at"] is None
    _parse_utc_iso(retried["updated_at"])
    for field in (
        "id",
        "type",
        "payload_ref",
        "result_ref",
        "model",
        "prompt_version",
        "tokens",
        "idempotency_key",
        "created_at",
    ):
        assert retried[field] == created[field], field
    assert retried["result_ref"] is None
    assert retried["tokens"] == 0
    assert jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json() == retried


@pytest.mark.parametrize("current", ["queued", "running", "done", "cancelled"])
def test_retry_non_failed_states_conflict(jobs_client: TestClient, current: str) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    job_id = created["id"]
    if current == "running":
        _update_job_at(
            _db_path(jobs_client),
            job_id,
            status="running",
            attempts=1,
            started_at=_T0,
            updated_at=_T0,
        )
    elif current == "done":
        worker = JobWorker(_db_path(jobs_client))
        done = asyncio.run(worker.run_once())
        assert done is not None and done["status"] == "done"
    elif current == "cancelled":
        cancelled = jobs_client.post(f"{_JOBS_PATH}/{job_id}/cancel")
        assert cancelled.status_code == 200
    before = jobs_client.get(f"{_JOBS_PATH}/{job_id}").json()
    assert before["status"] == current
    response = jobs_client.post(f"{_JOBS_PATH}/{job_id}/retry")
    error = _assert_error(response, 409, "JOB_NOT_RETRYABLE")
    assert error["details"] == {}
    assert error["message"] == "Job cannot be retried in its current status"
    assert jobs_client.get(f"{_JOBS_PATH}/{job_id}").json() == before


def test_retry_missing_job_returns_404(jobs_client: TestClient) -> None:
    response = jobs_client.post(f"{_JOBS_PATH}/job_missing/retry")
    error = _assert_error(response, 404, "JOB_NOT_FOUND")
    assert error["details"] == {}
    assert error["message"] == "Job not found"


@pytest.mark.parametrize("job_id", _SPECIAL_JOB_IDS)
def test_retry_special_ids_return_404(jobs_client: TestClient, job_id: str) -> None:
    response = jobs_client.post(f"{_JOBS_PATH}/{quote(job_id, safe='')}/retry")
    error = _assert_error(response, 404, "JOB_NOT_FOUND")
    assert error["details"] == {}


def test_retry_then_worker_succeeds(jobs_client: TestClient) -> None:
    calls: list[int] = []

    def flaky_handler(ctx: JobContext) -> str:
        calls.append(ctx.attempt)
        if len(calls) == 1:
            raise RuntimeError("first attempt fails")
        return "res:retry-ok"

    created = _post_job(jobs_client, {"type": "noop", "payload_ref": "blob://flaky"}).json()
    worker = JobWorker(_db_path(jobs_client), {"noop": flaky_handler}, max_attempts=1)
    failed = asyncio.run(worker.run_once())
    assert failed is not None
    assert failed["status"] == "failed"
    assert failed["attempts"] == 1
    assert failed["error"] == "RuntimeError: first attempt fails"
    assert calls == [1]
    retried_response = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/retry")
    assert retried_response.status_code == 200, retried_response.text
    retried = retried_response.json()
    assert retried["status"] == "queued"
    assert retried["attempts"] == 0
    assert retried["error"] is None
    assert retried["started_at"] is None
    assert retried["finished_at"] is None
    done = asyncio.run(worker.run_once())
    assert done is not None
    _assert_job_schema(done)
    assert done["status"] == "done"
    assert done["result_ref"] == "res:retry-ok"
    assert done["tokens"] == 0
    assert done["attempts"] == 1
    assert done["error"] is None
    assert done["started_at"] is not None
    assert done["finished_at"] is not None
    assert calls == [1, 1]
    assert jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json() == done
    assert asyncio.run(worker.run_once()) is None


# ---------------------------------------------------------------------------
# G. Worker 成功路径
# ---------------------------------------------------------------------------


def test_worker_default_noop_success(worker_db: Path) -> None:
    job = _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db)
    assert worker.max_attempts == DEFAULT_MAX_ATTEMPTS == 3
    assert worker.backoff_base_s == DEFAULT_BACKOFF_BASE_S == 0.5
    result = asyncio.run(worker.run_once())
    assert result is not None
    _assert_job_schema(result)
    assert result["id"] == job["id"]
    assert result["type"] == "noop"
    assert result["status"] == "done"
    assert result["result_ref"] == "noop:ok"
    assert result["attempts"] == 1
    assert result["tokens"] == 0
    assert result["error"] is None
    assert result["payload_ref"] is None
    assert result["started_at"] is not None
    assert result["finished_at"] is not None
    _parse_utc_iso(result["started_at"])
    _parse_utc_iso(result["finished_at"])
    assert result["created_at"] == job["created_at"]
    assert _read_job(worker_db, str(job["id"])) == result
    assert asyncio.run(worker.run_once()) is None


def test_worker_custom_sync_handler_returns_str(worker_db: Path) -> None:
    seen: list[JobContext] = []
    observations: dict[str, Any] = {}

    def handler(ctx: JobContext) -> str:
        seen.append(ctx)
        observations["cancelled"] = ctx.is_cancelled()
        return "res:1"

    job = _enqueue_at(worker_db, "custom", payload_ref="blob://p1")
    worker = JobWorker(worker_db, {"custom": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    _assert_job_schema(result)
    assert result["id"] == job["id"]
    assert result["status"] == "done"
    assert result["result_ref"] == "res:1"
    assert result["tokens"] == 0
    assert result["error"] is None
    assert len(seen) == 1
    assert seen[0].job_id == job["id"]
    assert seen[0].type == "custom"
    assert seen[0].attempt == 1
    assert seen[0].payload_ref == "blob://p1"
    assert isinstance(seen[0].conn, sqlite3.Connection)
    assert observations["cancelled"] is False


def test_worker_sync_handler_returns_jobresult(worker_db: Path) -> None:
    def handler(ctx: JobContext) -> JobResult:
        return JobResult(result_ref="r-sync", tokens=3)

    _enqueue_at(worker_db, "sync_result")
    worker = JobWorker(worker_db, {"sync_result": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    _assert_job_schema(result)
    assert result["status"] == "done"
    assert result["result_ref"] == "r-sync"
    assert result["tokens"] == 3
    assert result["attempts"] == 1
    assert result["error"] is None


def test_worker_sync_handler_returns_none(worker_db: Path) -> None:
    def handler(ctx: JobContext) -> None:
        return None

    _enqueue_at(worker_db, "none_result")
    worker = JobWorker(worker_db, {"none_result": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "done"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["error"] is None
    assert result["finished_at"] is not None


def test_worker_async_handler_returns_jobresult(worker_db: Path) -> None:
    async def handler(ctx: JobContext) -> JobResult:
        await asyncio.sleep(0)
        return JobResult(result_ref="r2", tokens=7)

    job = _enqueue_at(worker_db, "async_result", payload_ref="blob://async")
    worker = JobWorker(worker_db, {"async_result": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    _assert_job_schema(result)
    assert result["id"] == job["id"]
    assert result["status"] == "done"
    assert result["result_ref"] == "r2"
    assert result["tokens"] == 7
    assert result["attempts"] == 1
    assert result["error"] is None
    assert result["payload_ref"] == "blob://async"
    assert result["started_at"] is not None
    assert result["finished_at"] is not None


@pytest.mark.parametrize("returned", ["async:ref", None])
def test_worker_async_handler_returns_str_or_none(worker_db: Path, returned: str | None) -> None:
    async def handler(ctx: JobContext) -> str | None:
        await asyncio.sleep(0)
        return returned

    _enqueue_at(worker_db, "async_simple")
    worker = JobWorker(worker_db, {"async_simple": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "done"
    assert result["result_ref"] == returned
    assert result["tokens"] == 0
    assert result["error"] is None


def test_worker_handler_reads_context_connection(worker_db: Path) -> None:
    observations: dict[str, Any] = {}

    def handler(ctx: JobContext) -> JobResult:
        row = ctx.conn.execute(
            "SELECT status, attempts FROM jobs WHERE id = ?", (ctx.job_id,)
        ).fetchone()
        observations["status"] = row["status"]
        observations["attempts"] = row["attempts"]
        observations["cancelled"] = ctx.is_cancelled()
        return JobResult(result_ref="ctx:ok", tokens=1)

    _enqueue_at(worker_db, "inspect")
    worker = JobWorker(worker_db, {"inspect": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "done"
    assert result["result_ref"] == "ctx:ok"
    assert result["tokens"] == 1
    assert observations == {"status": "running", "attempts": 1, "cancelled": False}


def test_worker_processes_jobs_in_created_order(worker_db: Path) -> None:
    _insert_job_at(worker_db, id=_fixed_id(1), type="ordered", created_at=_T2)
    _insert_job_at(worker_db, id=_fixed_id(2), type="ordered", created_at=_T0)
    _insert_job_at(worker_db, id=_fixed_id(3), type="ordered", created_at=_T1)
    processed: list[str] = []

    def handler(ctx: JobContext) -> str:
        processed.append(ctx.job_id)
        return f"done:{ctx.job_id}"

    worker = JobWorker(worker_db, {"ordered": handler})
    for _ in range(3):
        result = asyncio.run(worker.run_once())
        assert result is not None and result["status"] == "done"
    assert processed == [_fixed_id(2), _fixed_id(3), _fixed_id(1)]
    assert asyncio.run(worker.run_once()) is None
    for job_id in (_fixed_id(1), _fixed_id(2), _fixed_id(3)):
        stored = _read_job(worker_db, job_id)
        assert stored["status"] == "done"
        assert stored["attempts"] == 1
        assert stored["result_ref"] == f"done:{job_id}"


def test_worker_run_once_empty_queue_returns_none(worker_db: Path) -> None:
    worker = JobWorker(worker_db)
    assert asyncio.run(worker.run_once()) is None
    conn = connect(worker_db)
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == 0
    finally:
        conn.close()


def test_worker_run_once_applies_migrations_on_fresh_db(tmp_path: Path) -> None:
    db_path = tmp_path / "fresh-worker.db"
    assert not db_path.exists()
    worker = JobWorker(db_path)
    assert not db_path.exists()  # __init__ 不连接 DB、不创建文件
    assert asyncio.run(worker.run_once()) is None
    assert db_path.exists()
    conn = connect(db_path)
    try:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {"jobs", "app_meta", "schema_migrations"} <= tables
        assert conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == 0
    finally:
        conn.close()
    # 幂等：再次 run_once 仍返回 None
    assert asyncio.run(worker.run_once()) is None


def test_worker_register_handler(worker_db: Path) -> None:
    worker = JobWorker(worker_db)
    worker.register_handler("custom", lambda ctx: "registered:ok")
    _enqueue_at(worker_db, "custom")
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "done"
    assert result["result_ref"] == "registered:ok"
    assert result["tokens"] == 0
    # 替换内置 noop handler
    worker.register_handler("noop", lambda ctx: JobResult(result_ref="replaced", tokens=2))
    _enqueue_at(worker_db, "noop")
    replaced = asyncio.run(worker.run_once())
    assert replaced is not None
    assert replaced["status"] == "done"
    assert replaced["result_ref"] == "replaced"
    assert replaced["tokens"] == 2


def test_worker_handlers_mapping_is_copied(worker_db: Path) -> None:
    handlers: dict[str, Any] = {}
    worker = JobWorker(worker_db, handlers, max_attempts=1)
    handlers["late"] = lambda ctx: "late:ok"
    _enqueue_at(worker_db, "late")
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == "Unknown job type: late"
    assert result["result_ref"] is None


def test_worker_custom_handlers_do_not_include_default_noop(worker_db: Path) -> None:
    calls: list[str] = []

    def custom(ctx: JobContext) -> str:
        calls.append(ctx.job_id)
        return "custom:ok"

    worker = JobWorker(worker_db, {"custom": custom}, max_attempts=1)
    _enqueue_at(worker_db, "noop")
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == "Unknown job type: noop"
    assert calls == []


def test_worker_empty_handlers_mapping_has_no_default(worker_db: Path) -> None:
    worker = JobWorker(worker_db, {}, max_attempts=1)
    _enqueue_at(worker_db, "noop")
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == "Unknown job type: noop"


@pytest.mark.parametrize("value", [0, -1, 1.5, True, False, "3", None])
def test_worker_init_rejects_invalid_max_attempts(worker_db: Path, value: Any) -> None:
    with pytest.raises(ValueError):
        JobWorker(worker_db, max_attempts=value)


@pytest.mark.parametrize(
    "value", [-0.1, -1, float("nan"), float("inf"), float("-inf"), True, "0.5", None]
)
def test_worker_init_rejects_invalid_backoff_base(worker_db: Path, value: Any) -> None:
    with pytest.raises(ValueError):
        JobWorker(worker_db, backoff_base_s=value)


def test_worker_init_accepts_valid_bounds(worker_db: Path) -> None:
    minimal = JobWorker(worker_db, max_attempts=1, backoff_base_s=0)
    assert minimal.max_attempts == 1
    assert minimal.backoff_base_s == 0.0
    assert isinstance(minimal.backoff_base_s, float)
    larger = JobWorker(worker_db, max_attempts=10, backoff_base_s=2)
    assert larger.max_attempts == 10
    assert larger.backoff_base_s == 2.0


# ---------------------------------------------------------------------------
# H. 失败重试与指数退避
# ---------------------------------------------------------------------------


class _CustomJobError(Exception):
    """测试用自定义异常：验证 ``jobs.error`` 取 ``异常类型名: 消息``。"""


def _deep_failure() -> None:
    """在调用链深处抛出异常，验证 worker 只记录类型与消息、不记录堆栈/文件名。"""
    raise ValueError("inner failure")


def test_worker_failure_backoff_sequence_until_failed(worker_db: Path) -> None:
    sleeps = _SleepRecorder()
    calls: list[int] = []

    def always_fail(ctx: JobContext) -> None:
        calls.append(ctx.attempt)
        raise RuntimeError("boom")

    job = _enqueue_at(worker_db, "flaky")
    worker = JobWorker(
        worker_db,
        {"flaky": always_fail},
        max_attempts=3,
        backoff_base_s=0.5,
        sleep=sleeps,
    )

    first = asyncio.run(worker.run_once())
    assert first is not None
    _assert_job_schema(first)
    assert first["id"] == job["id"]
    assert first["status"] == "queued"
    assert first["attempts"] == 1
    assert first["error"] == "RuntimeError: boom"
    assert first["finished_at"] is None
    assert first["started_at"] is not None
    _parse_utc_iso(first["started_at"])
    assert first["result_ref"] is None
    assert first["tokens"] == 0
    assert sleeps.delays == [0.5]

    second = asyncio.run(worker.run_once())
    assert second is not None
    assert second["status"] == "queued"
    assert second["attempts"] == 2
    assert second["error"] == "RuntimeError: boom"
    assert second["finished_at"] is None
    assert second["started_at"] is not None
    assert sleeps.delays == [0.5, 1.0]

    third = asyncio.run(worker.run_once())
    assert third is not None
    _assert_job_schema(third)
    assert third["status"] == "failed"
    assert third["attempts"] == 3
    assert third["error"] == "RuntimeError: boom"
    assert third["finished_at"] is not None
    _parse_utc_iso(third["finished_at"])
    assert third["result_ref"] is None
    assert third["tokens"] == 0
    assert sleeps.delays == [0.5, 1.0]
    assert calls == [1, 2, 3]

    # 达到 max_attempts 后不再认领、不再 sleep、不再调用 handler
    assert asyncio.run(worker.run_once()) is None
    assert sleeps.delays == [0.5, 1.0]
    assert calls == [1, 2, 3]
    assert _read_job(worker_db, str(job["id"])) == third


def test_worker_failure_max_attempts_1_fails_first_time(worker_db: Path) -> None:
    sleeps = _SleepRecorder()
    calls: list[int] = []

    def always_fail(ctx: JobContext) -> None:
        calls.append(ctx.attempt)
        raise RuntimeError("boom")

    _enqueue_at(worker_db, "flaky")
    worker = JobWorker(
        worker_db, {"flaky": always_fail}, max_attempts=1, backoff_base_s=0.5, sleep=sleeps
    )
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["attempts"] == 1
    assert result["error"] == "RuntimeError: boom"
    assert result["finished_at"] is not None
    assert sleeps.delays == []
    assert calls == [1]
    assert asyncio.run(worker.run_once()) is None
    assert calls == [1]


def test_worker_failure_backoff_base_zero_sleeps_zero(worker_db: Path) -> None:
    sleeps = _SleepRecorder()

    def always_fail(ctx: JobContext) -> None:
        raise RuntimeError("boom")

    _enqueue_at(worker_db, "flaky")
    worker = JobWorker(
        worker_db, {"flaky": always_fail}, max_attempts=2, backoff_base_s=0, sleep=sleeps
    )
    first = asyncio.run(worker.run_once())
    assert first is not None
    assert first["status"] == "queued"
    assert first["attempts"] == 1
    assert sleeps.delays == [0.0]
    assert isinstance(sleeps.delays[0], float)
    second = asyncio.run(worker.run_once())
    assert second is not None
    assert second["status"] == "failed"
    assert second["attempts"] == 2
    assert sleeps.delays == [0.0]
    assert asyncio.run(worker.run_once()) is None


def test_worker_failure_custom_backoff_sequence(worker_db: Path) -> None:
    sleeps = _SleepRecorder()

    def always_fail(ctx: JobContext) -> None:
        raise RuntimeError("boom")

    _enqueue_at(worker_db, "flaky")
    worker = JobWorker(
        worker_db, {"flaky": always_fail}, max_attempts=4, backoff_base_s=0.25, sleep=sleeps
    )
    statuses: list[str] = []
    attempts: list[int] = []
    for _ in range(4):
        result = asyncio.run(worker.run_once())
        assert result is not None
        statuses.append(str(result["status"]))
        attempts.append(int(result["attempts"]))
    assert statuses == ["queued", "queued", "queued", "failed"]
    assert attempts == [1, 2, 3, 4]
    assert sleeps.delays == [0.25, 0.5, 1.0]
    assert asyncio.run(worker.run_once()) is None
    assert sleeps.delays == [0.25, 0.5, 1.0]


def test_worker_failure_then_success_stops_retrying(worker_db: Path) -> None:
    sleeps = _SleepRecorder()
    calls: list[int] = []

    def flaky(ctx: JobContext) -> str:
        calls.append(ctx.attempt)
        if ctx.attempt == 1:
            raise RuntimeError("first")
        return "ok:2"

    _enqueue_at(worker_db, "flaky")
    worker = JobWorker(
        worker_db, {"flaky": flaky}, max_attempts=3, backoff_base_s=0.5, sleep=sleeps
    )
    first = asyncio.run(worker.run_once())
    assert first is not None
    assert first["status"] == "queued"
    assert first["attempts"] == 1
    assert first["error"] == "RuntimeError: first"
    assert sleeps.delays == [0.5]
    second = asyncio.run(worker.run_once())
    assert second is not None
    _assert_job_schema(second)
    assert second["status"] == "done"
    assert second["attempts"] == 2
    assert second["result_ref"] == "ok:2"
    assert second["tokens"] == 0
    # done 表示成功：mark_done 把 error 置 NULL（失败历史由 attempts=2 体现）
    assert second["error"] is None
    assert second["finished_at"] is not None
    assert sleeps.delays == [0.5]
    assert calls == [1, 2]
    assert asyncio.run(worker.run_once()) is None
    assert calls == [1, 2]


def test_worker_error_truncated_to_500_chars(worker_db: Path) -> None:
    def verbose_fail(ctx: JobContext) -> None:
        raise RuntimeError("x" * 1000)

    _enqueue_at(worker_db, "verbose")
    worker = JobWorker(worker_db, {"verbose": verbose_fail}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    error = result["error"]
    assert isinstance(error, str)
    assert len(error) == ERROR_MAX_LENGTH == 500
    assert error == ("RuntimeError: " + "x" * 1000)[:500]
    assert error.startswith("RuntimeError: ")
    assert "Traceback" not in error
    assert 'File "' not in error
    assert _read_job(worker_db, str(result["id"]))["error"] == error


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (ValueError("bad value"), "ValueError: bad value"),
        (KeyError("missing"), "KeyError: 'missing'"),
        (_CustomJobError("custom failure"), "_CustomJobError: custom failure"),
        (RuntimeError(), "RuntimeError: "),
        (ZeroDivisionError("division by zero"), "ZeroDivisionError: division by zero"),
    ],
)
def test_worker_error_is_type_and_message_only(
    worker_db: Path, exc: Exception, expected: str
) -> None:
    def fail(ctx: JobContext) -> None:
        raise exc

    _enqueue_at(worker_db, "fail")
    worker = JobWorker(worker_db, {"fail": fail}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == expected
    assert "Traceback" not in str(result["error"])
    assert 'File "' not in str(result["error"])
    assert ".py" not in str(result["error"])


def test_worker_error_does_not_record_traceback_or_path(worker_db: Path) -> None:
    def handler(ctx: JobContext) -> None:
        _deep_failure()

    _enqueue_at(worker_db, "deep")
    worker = JobWorker(worker_db, {"deep": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == "ValueError: inner failure"
    error_text = str(result["error"])
    for marker in ("Traceback", 'File "', "_deep_failure", "test_jobs.py", "worker.db", "line "):
        assert marker not in error_text, marker
    assert "worker.db" not in repr(result)


@pytest.mark.parametrize(
    "bad_outcome",
    [
        123,
        3.14,
        ["x"],
        {"result_ref": "x"},
        JobResult(result_ref="x", tokens=-1),
        JobResult(result_ref="x", tokens=True),
        JobResult(result_ref="x", tokens="1"),
        JobResult(result_ref=123, tokens=0),
        JobResult(result_ref=["x"], tokens=0),
    ],
)
def test_worker_invalid_handler_result_is_failure(worker_db: Path, bad_outcome: Any) -> None:
    def handler(ctx: JobContext) -> Any:
        return bad_outcome

    _enqueue_at(worker_db, "bad_result")
    worker = JobWorker(worker_db, {"bad_result": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["attempts"] == 1
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert isinstance(result["error"], str)
    assert result["error"].startswith(("TypeError: ", "ValueError: "))
    assert "Traceback" not in str(result["error"])


def test_worker_failure_keeps_result_ref_none_and_tokens_zero(worker_db: Path) -> None:
    sleeps = _SleepRecorder()

    def handler(ctx: JobContext) -> None:
        raise RuntimeError("boom")

    _enqueue_at(worker_db, "fail")
    worker = JobWorker(worker_db, {"fail": handler}, max_attempts=2, sleep=sleeps)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "queued"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["error"] == "RuntimeError: boom"
    assert sleeps.delays == [0.5]


# ---------------------------------------------------------------------------
# I. 未知类型
# ---------------------------------------------------------------------------


def test_worker_unknown_type_retries_then_fails(worker_db: Path) -> None:
    sleeps = _SleepRecorder()
    job = _enqueue_at(worker_db, "unknown_type")
    worker = JobWorker(worker_db, sleep=sleeps)
    first = asyncio.run(worker.run_once())
    assert first is not None
    assert first["id"] == job["id"]
    assert first["status"] == "queued"
    assert first["attempts"] == 1
    assert first["error"] == "Unknown job type: unknown_type"
    assert first["finished_at"] is None
    assert first["result_ref"] is None
    assert sleeps.delays == [0.5]
    second = asyncio.run(worker.run_once())
    assert second is not None
    assert second["status"] == "queued"
    assert second["attempts"] == 2
    assert second["error"] == "Unknown job type: unknown_type"
    assert sleeps.delays == [0.5, 1.0]
    third = asyncio.run(worker.run_once())
    assert third is not None
    _assert_job_schema(third)
    assert third["status"] == "failed"
    assert third["attempts"] == 3
    assert third["error"] == "Unknown job type: unknown_type"
    assert third["finished_at"] is not None
    assert third["result_ref"] is None
    assert third["tokens"] == 0
    assert sleeps.delays == [0.5, 1.0]
    assert asyncio.run(worker.run_once()) is None
    assert _read_job(worker_db, str(job["id"])) == third


def test_worker_unknown_type_with_max_attempts_1_fails_immediately(worker_db: Path) -> None:
    sleeps = _SleepRecorder()
    _enqueue_at(worker_db, "unknown_type")
    worker = JobWorker(worker_db, max_attempts=1, sleep=sleeps)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["attempts"] == 1
    assert result["error"] == "Unknown job type: unknown_type"
    assert result["finished_at"] is not None
    assert sleeps.delays == []
    assert asyncio.run(worker.run_once()) is None


def test_worker_unknown_type_long_name_recorded(worker_db: Path) -> None:
    type_name = "u" * 100
    _enqueue_at(worker_db, type_name)
    worker = JobWorker(worker_db, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == f"Unknown job type: {type_name}"
    assert len(str(result["error"])) == len("Unknown job type: ") + 100


def test_worker_unknown_type_overlong_name_is_truncated(worker_db: Path) -> None:
    type_name = "u" * 600
    _enqueue_at(worker_db, type_name)
    worker = JobWorker(worker_db, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    error = result["error"]
    assert isinstance(error, str)
    assert len(error) == ERROR_MAX_LENGTH
    assert error == f"Unknown job type: {type_name}"[:ERROR_MAX_LENGTH]


def test_worker_unknown_type_does_not_call_other_handlers(worker_db: Path) -> None:
    calls: list[str] = []

    def known_handler(ctx: JobContext) -> str:
        calls.append(ctx.job_id)
        return "known:ok"

    _enqueue_at(worker_db, "unknown_type")
    worker = JobWorker(worker_db, {"known": known_handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == "Unknown job type: unknown_type"
    assert calls == []


# ---------------------------------------------------------------------------
# J. 取消与 worker 协作
# ---------------------------------------------------------------------------


def test_worker_skips_cancelled_queued_job(worker_db: Path) -> None:
    calls: list[str] = []

    def handler(ctx: JobContext) -> str:
        calls.append(ctx.job_id)
        return "should-not-run"

    job = _enqueue_at(worker_db, "custom")
    conn = connect(worker_db)
    try:
        cancelled = cancel_job(conn, str(job["id"]))
    finally:
        conn.close()
    assert cancelled is not None and cancelled["status"] == "cancelled"
    worker = JobWorker(worker_db, {"custom": handler})
    assert asyncio.run(worker.run_once()) is None
    assert calls == []
    stored = _read_job(worker_db, str(job["id"]))
    assert stored == cancelled
    assert stored["attempts"] == 0
    assert stored["started_at"] is None
    assert stored["result_ref"] is None


def test_worker_queued_job_cancelled_via_api_is_not_claimed(jobs_client: TestClient) -> None:
    calls: list[str] = []

    def handler(ctx: JobContext) -> str:
        calls.append(ctx.job_id)
        return "should-not-run"

    created = _post_job(jobs_client, {"type": "custom"}).json()
    cancelled = jobs_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
    assert cancelled.status_code == 200
    worker = JobWorker(_db_path(jobs_client), {"custom": handler})
    assert asyncio.run(worker.run_once()) is None
    assert calls == []
    stored = jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json()
    assert stored == cancelled.json()
    assert stored["status"] == "cancelled"
    assert stored["attempts"] == 0


def test_worker_running_cancelled_by_handler_stays_cancelled(worker_db: Path) -> None:
    observations: dict[str, Any] = {}

    def cancelling_handler(ctx: JobContext) -> JobResult:
        observations["before"] = ctx.is_cancelled()
        observations["cancel_result"] = cancel_job(ctx.conn, ctx.job_id)
        observations["after"] = ctx.is_cancelled()
        return JobResult(result_ref="should-not-be-written", tokens=9)

    job = _enqueue_at(worker_db, "cancellable", payload_ref="blob://cancel")
    worker = JobWorker(worker_db, {"cancellable": cancelling_handler})
    result = asyncio.run(worker.run_once())
    assert observations["before"] is False
    assert observations["after"] is True
    cancel_result = observations["cancel_result"]
    assert cancel_result is not None
    assert cancel_result["status"] == "cancelled"
    assert result is not None
    _assert_job_schema(result)
    assert result["id"] == job["id"]
    assert result["status"] == "cancelled"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["attempts"] == 1
    assert result["started_at"] == cancel_result["started_at"]
    assert result["finished_at"] == cancel_result["finished_at"]
    assert result["updated_at"] == cancel_result["updated_at"]
    assert result["error"] is None
    assert result["payload_ref"] == "blob://cancel"
    assert _read_job(worker_db, str(job["id"])) == result
    assert asyncio.run(worker.run_once()) is None


def test_worker_running_cancelled_via_raw_sql_stays_cancelled(worker_db: Path) -> None:
    def cancelling_handler(ctx: JobContext) -> str:
        now = now_utc_iso()
        ctx.conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ?, updated_at = ? WHERE id = ?",
            (now, now, ctx.job_id),
        )
        return "should-not-be-written"

    _enqueue_at(worker_db, "cancellable")
    worker = JobWorker(worker_db, {"cancellable": cancelling_handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "cancelled"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["attempts"] == 1
    assert result["finished_at"] is not None
    assert result["updated_at"] == result["finished_at"]
    assert result["error"] is None


def test_worker_cancelled_job_handler_failure_does_not_requeue_or_sleep(
    worker_db: Path,
) -> None:
    sleeps = _SleepRecorder()

    def cancel_then_fail(ctx: JobContext) -> None:
        assert ctx.is_cancelled() is False
        cancel_job(ctx.conn, ctx.job_id)
        assert ctx.is_cancelled() is True
        raise RuntimeError("after cancel")

    job = _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": cancel_then_fail}, max_attempts=3, sleep=sleeps)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "cancelled"
    assert result["attempts"] == 1
    assert result["error"] is None
    assert result["finished_at"] is not None
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert sleeps.delays == []
    assert _read_job(worker_db, str(job["id"])) == result
    assert asyncio.run(worker.run_once()) is None
    assert sleeps.delays == []


def test_worker_cancelled_while_awaiting_async_handler(worker_db: Path) -> None:
    async def scenario() -> tuple[dict[str, Any], list[bool]]:
        started = asyncio.Event()
        flags: list[bool] = []

        async def handler(ctx: JobContext) -> str:
            flags.append(ctx.is_cancelled())
            started.set()
            await asyncio.sleep(0.01)
            flags.append(ctx.is_cancelled())
            return "late-result"

        job = _enqueue_at(worker_db, "slow")
        worker = JobWorker(worker_db, {"slow": handler})
        runner = asyncio.create_task(worker.run_once())
        await asyncio.wait_for(started.wait(), timeout=2)
        conn = connect(worker_db)
        try:
            cancelled = cancel_job(conn, str(job["id"]))
        finally:
            conn.close()
        assert cancelled is not None and cancelled["status"] == "cancelled"
        result = await asyncio.wait_for(runner, timeout=2)
        assert result is not None
        return result, flags

    result, flags = asyncio.run(scenario())
    assert flags == [False, True]
    assert result["status"] == "cancelled"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["attempts"] == 1


# ---------------------------------------------------------------------------
# K. 并发认领
# ---------------------------------------------------------------------------


def _run_two_worker_claim_round(
    worker_db: Path,
) -> tuple[list[dict[str, Any] | None], list[str]]:
    """一轮两线程并发认领：两 worker 在 Barrier 后同时 run_once，返回结果与调用记录。"""
    calls: list[str] = []
    calls_lock = threading.Lock()
    barrier = threading.Barrier(2, timeout=10)
    outcomes: list[dict[str, Any] | None] = [None, None]
    errors: list[BaseException] = []

    def make_handler(name: str) -> Callable[[JobContext], JobResult]:
        def handler(ctx: JobContext) -> JobResult:
            with calls_lock:
                calls.append(name)
            return JobResult(result_ref=f"by:{name}", tokens=1)

        return handler

    def run_worker(index: int) -> None:
        try:
            worker = JobWorker(worker_db, {"custom": make_handler(f"worker-{index}")})
            barrier.wait()
            outcomes[index] = asyncio.run(worker.run_once())
        except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
            errors.append(exc)

    threads = [
        threading.Thread(target=run_worker, args=(index,), daemon=True) for index in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads), "并发认领线程未在超时内结束"
    assert errors == []
    return outcomes, calls


def test_worker_concurrent_claim_two_threads_exactly_one(worker_db: Path) -> None:
    """两线程各持 worker 并发 run_once（多轮）：恰一个认领并执行，handler 计数 1。"""
    rounds = 5
    for _ in range(rounds):
        job = _enqueue_at(worker_db, "custom")
        outcomes, calls = _run_two_worker_claim_round(worker_db)
        claimed = [outcome for outcome in outcomes if outcome is not None]
        assert len(claimed) == 1, outcomes
        winner_index = 0 if outcomes[0] is not None else 1
        assert calls == [f"worker-{winner_index}"]
        done = claimed[0]
        assert done["id"] == job["id"]
        assert done["status"] == "done"
        assert done["attempts"] == 1
        assert done["result_ref"] == f"by:worker-{winner_index}"
        assert done["tokens"] == 1
        assert _read_job(worker_db, str(job["id"])) == done
        late = JobWorker(worker_db, {"custom": lambda ctx: "late:ok"})
        assert asyncio.run(late.run_once()) is None
        assert len(calls) == 1


def test_worker_concurrent_claim_asyncio_gather(worker_db: Path) -> None:
    async def scenario() -> tuple[list[dict[str, Any] | None], list[str]]:
        calls: list[str] = []

        async def handler(ctx: JobContext) -> JobResult:
            calls.append(ctx.job_id)
            await asyncio.sleep(0.02)
            return JobResult(result_ref="gather:ok", tokens=2)

        job = _enqueue_at(worker_db, "slow")
        workers = [
            JobWorker(worker_db, {"slow": handler}),
            JobWorker(worker_db, {"slow": handler}),
        ]
        outcomes = await asyncio.wait_for(
            asyncio.gather(workers[0].run_once(), workers[1].run_once()), timeout=5
        )
        assert calls == [str(job["id"])]
        return list(outcomes), calls

    outcomes, calls = asyncio.run(scenario())
    assert len([outcome for outcome in outcomes if outcome is not None]) == 1
    assert len(calls) == 1
    done = next(outcome for outcome in outcomes if outcome is not None)
    assert done["status"] == "done"
    assert done["attempts"] == 1
    assert done["result_ref"] == "gather:ok"
    assert done["tokens"] == 2
    assert done["error"] is None


def test_worker_concurrent_claim_multiple_queued_each_claimed_once(worker_db: Path) -> None:
    _insert_job_at(worker_db, id=_fixed_id(1), type="custom", created_at=_T0)
    _insert_job_at(worker_db, id=_fixed_id(2), type="custom", created_at=_T1)
    calls: list[str] = []
    calls_lock = threading.Lock()
    barrier = threading.Barrier(2, timeout=10)
    outcomes: list[dict[str, Any] | None] = [None, None]
    errors: list[BaseException] = []

    def handler(ctx: JobContext) -> JobResult:
        with calls_lock:
            calls.append(ctx.job_id)
        return JobResult(result_ref=f"done:{ctx.job_id}", tokens=1)

    def run_worker(index: int) -> None:
        try:
            worker = JobWorker(worker_db, {"custom": handler})
            barrier.wait()
            outcomes[index] = asyncio.run(worker.run_once())
        except BaseException as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=run_worker, args=(index,), daemon=True) for index in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    assert errors == []
    assert all(outcome is not None for outcome in outcomes)
    claimed_ids = sorted(str(outcome["id"]) for outcome in outcomes if outcome is not None)
    assert claimed_ids == [_fixed_id(1), _fixed_id(2)]
    assert sorted(calls) == [_fixed_id(1), _fixed_id(2)]
    for outcome in outcomes:
        assert outcome is not None
        assert outcome["status"] == "done"
        assert outcome["attempts"] == 1
        assert outcome["result_ref"] == f"done:{outcome['id']}"
    for job_id in (_fixed_id(1), _fixed_id(2)):
        stored = _read_job(worker_db, job_id)
        assert stored["status"] == "done"
        assert stored["attempts"] == 1


# ---------------------------------------------------------------------------
# L. run_forever
# ---------------------------------------------------------------------------


def test_run_forever_processes_job_and_exits_on_stop_event(worker_db: Path) -> None:
    async def scenario() -> dict[str, Any]:
        stop_event = asyncio.Event()
        job = _enqueue_at(worker_db, "noop")
        worker = JobWorker(worker_db)
        runner = asyncio.create_task(worker.run_forever(stop_event, poll_interval_s=0.01))
        try:
            deadline = asyncio.get_running_loop().time() + 5
            stored: dict[str, Any] | None = None
            while asyncio.get_running_loop().time() < deadline:
                stored = _read_job(worker_db, str(job["id"]))
                if stored["status"] == "done":
                    break
                await asyncio.sleep(0.005)
            assert stored is not None and stored["status"] == "done"
            stop_event.set()
            await asyncio.wait_for(runner, timeout=5)
            return stored
        finally:
            if not runner.done():
                runner.cancel()
                with suppress(asyncio.CancelledError):
                    await runner

    stored = asyncio.run(scenario())
    _assert_job_schema(stored)
    assert stored["status"] == "done"
    assert stored["result_ref"] == "noop:ok"
    assert stored["attempts"] == 1
    assert stored["tokens"] == 0
    assert stored["error"] is None


def test_run_forever_empty_queue_polls_with_injected_sleep_then_exits(worker_db: Path) -> None:
    async def scenario() -> list[float]:
        stop_event = asyncio.Event()
        delays: list[float] = []

        async def fake_sleep(delay: float) -> None:
            delays.append(delay)
            if len(delays) >= 3:
                stop_event.set()
            await asyncio.sleep(0)

        worker = JobWorker(worker_db, sleep=fake_sleep)
        await asyncio.wait_for(worker.run_forever(stop_event, poll_interval_s=0.01), timeout=2)
        return delays

    assert asyncio.run(scenario()) == [0.01, 0.01, 0.01]


def test_run_forever_stop_event_already_set_returns_immediately(worker_db: Path) -> None:
    async def scenario() -> None:
        stop_event = asyncio.Event()
        stop_event.set()
        job = _enqueue_at(worker_db, "noop")
        worker = JobWorker(worker_db)
        await asyncio.wait_for(worker.run_forever(stop_event, poll_interval_s=0.01), timeout=1)
        stored = _read_job(worker_db, str(job["id"]))
        assert stored["status"] == "queued"
        assert stored["attempts"] == 0

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "value",
    [0, 0.0, -1, -0.5, float("nan"), float("inf"), float("-inf"), True, "0.5", None],
)
def test_run_forever_invalid_poll_interval_raises(worker_db: Path, value: Any) -> None:
    async def scenario() -> None:
        worker = JobWorker(worker_db)
        with pytest.raises(ValueError):
            await worker.run_forever(asyncio.Event(), poll_interval_s=value)

    asyncio.run(scenario())


def test_run_forever_processes_multiple_jobs_continuously(worker_db: Path) -> None:
    async def scenario() -> tuple[list[float], list[dict[str, Any]]]:
        stop_event = asyncio.Event()
        polls: list[float] = []

        async def fake_sleep(delay: float) -> None:
            polls.append(delay)
            stop_event.set()
            await asyncio.sleep(0)

        for _ in range(3):
            _enqueue_at(worker_db, "noop")
        worker = JobWorker(worker_db, sleep=fake_sleep)
        await asyncio.wait_for(worker.run_forever(stop_event, poll_interval_s=0.02), timeout=2)
        conn = connect(worker_db)
        try:
            rows = [
                {column: row[column] for column in JOB_COLUMNS}
                for row in conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()
            ]
        finally:
            conn.close()
        return polls, rows

    polls, rows = asyncio.run(scenario())
    assert polls == [0.02]
    assert len(rows) == 3
    assert all(row["status"] == "done" and row["attempts"] == 1 for row in rows)
    assert all(row["result_ref"] == "noop:ok" for row in rows)
    assert [row["id"] for row in rows] == sorted(row["id"] for row in rows)


def test_run_forever_continues_after_failed_job(worker_db: Path) -> None:
    async def scenario() -> tuple[list[float], dict[str, dict[str, Any]]]:
        stop_event = asyncio.Event()
        polls: list[float] = []

        async def fake_sleep(delay: float) -> None:
            polls.append(delay)
            stop_event.set()
            await asyncio.sleep(0)

        def failing(ctx: JobContext) -> None:
            raise RuntimeError("boom")

        def succeeding(ctx: JobContext) -> str:
            return "ok:ref"

        failing_job = _insert_job_at(worker_db, id=_fixed_id(1), type="fail", created_at=_T0)
        ok_job = _insert_job_at(worker_db, id=_fixed_id(2), type="ok", created_at=_T1)
        worker = JobWorker(
            worker_db, {"fail": failing, "ok": succeeding}, max_attempts=1, sleep=fake_sleep
        )
        await asyncio.wait_for(worker.run_forever(stop_event, poll_interval_s=0.01), timeout=2)
        return polls, {
            "failed": _read_job(worker_db, str(failing_job["id"])),
            "ok": _read_job(worker_db, str(ok_job["id"])),
        }

    polls, jobs = asyncio.run(scenario())
    assert polls == [0.01]
    assert jobs["failed"]["status"] == "failed"
    assert jobs["failed"]["attempts"] == 1
    assert jobs["failed"]["error"] == "RuntimeError: boom"
    assert jobs["ok"]["status"] == "done"
    assert jobs["ok"]["attempts"] == 1
    assert jobs["ok"]["result_ref"] == "ok:ref"


# ---------------------------------------------------------------------------
# M. 回归与安全
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("injected", _INJECTION_STRINGS)
def test_sql_injection_strings_stored_verbatim(jobs_client: TestClient, injected: str) -> None:
    body = {
        "type": injected,
        "payload_ref": injected,
        "idempotency_key": f"key:{injected}",
        "model": injected,
        "prompt_version": injected,
    }
    response = _post_job(jobs_client, body)
    assert response.status_code == 201, response.text
    job = response.json()
    _assert_job_schema(job)
    for field, value in body.items():
        assert job[field] == value, field
    again = _post_job(jobs_client, body)
    assert again.status_code == 200, again.text
    assert again.json()["id"] == job["id"]
    listed = jobs_client.get(_JOBS_PATH).json()
    assert listed == {"items": [job], "next_cursor": None, "total": 1}
    conn = connect(_db_path(jobs_client))
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == 1
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "jobs" in tables
    finally:
        conn.close()


@pytest.mark.parametrize("suffix", ["extra", "cancel/extra", "retry/extra"])
def test_path_with_extra_segments_returns_404(jobs_client: TestClient, suffix: str) -> None:
    response = jobs_client.get(f"{_JOBS_PATH}/job_x/{suffix}")
    _assert_error(response, 404, "NOT_FOUND")


def test_error_messages_are_stable_english_sentences(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "noop"}).json()
    job_id = created["id"]
    not_found = _assert_error(jobs_client.get(f"{_JOBS_PATH}/job_missing"), 404, "JOB_NOT_FOUND")
    assert not_found["message"] == "Job not found"
    queued_retry = _assert_error(
        jobs_client.post(f"{_JOBS_PATH}/{job_id}/retry"), 409, "JOB_NOT_RETRYABLE"
    )
    assert queued_retry["message"] == "Job cannot be retried in its current status"
    assert jobs_client.post(f"{_JOBS_PATH}/{job_id}/cancel").status_code == 200
    not_cancellable = _assert_error(
        jobs_client.post(f"{_JOBS_PATH}/{job_id}/cancel"), 409, "JOB_NOT_CANCELLABLE"
    )
    assert not_cancellable["message"] == "Job cannot be cancelled in its current status"
    validation = _assert_error(
        _post_job(jobs_client, {"type": "noop", "bogus": 1}), 422, "VALIDATION_ERROR"
    )
    assert validation["message"] == "Validation error"
    for error in (not_found, queued_retry, not_cancellable, validation):
        assert error["details"] == {}
        assert error["message"].isascii()
        assert len(error["message"]) < 80


def test_persistence_across_testclient_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> None:
    from app.main import create_app

    db_path = tmp_path / "jobs-persist.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    with TestClient(create_app()) as first_client:
        created = _post_job(first_client, {"type": "noop", "payload_ref": "blob://persist"}).json()
        cancelled_response = first_client.post(f"{_JOBS_PATH}/{created['id']}/cancel")
        assert cancelled_response.status_code == 200
        cancelled = cancelled_response.json()
        second = _post_job(
            first_client, {"type": "custom", "idempotency_key": "persist-key"}
        ).json()
    with TestClient(create_app()) as second_client:
        assert second_client.get(f"{_JOBS_PATH}/{created['id']}").json() == cancelled
        assert second_client.get(f"{_JOBS_PATH}/{second['id']}").json() == second
        listed = second_client.get(_JOBS_PATH).json()
        assert [item["id"] for item in listed["items"]] == sorted([created["id"], second["id"]])
        assert len(listed["items"]) == 2
        again = _post_job(second_client, {"type": "custom", "idempotency_key": "persist-key"})
        assert again.status_code == 200, again.text
        assert again.json() == second


def test_jobs_table_check_constraints_enforced(jobs_client: TestClient) -> None:
    assert jobs_client.get(_JOBS_PATH).status_code == 200  # 先触发懒迁移
    conn = connect(_db_path(jobs_client))
    try:
        now = now_utc_iso()
        bad_inserts = [
            (
                "INSERT INTO jobs (id, type, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("job_bad_status", "noop", "pending", now, now),
            ),
            (
                "INSERT INTO jobs (id, type, attempts, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("job_bad_attempts", "noop", -1, now, now),
            ),
            (
                "INSERT INTO jobs (id, type, tokens, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("job_bad_tokens", "noop", -1, now, now),
            ),
        ]
        for sql, params in bad_inserts:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql, params)
        conn.execute(
            "INSERT INTO jobs (id, type, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            ("job_ok_row", "noop", "queued", now, now),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE jobs SET status = 'bogus' WHERE id = 'job_ok_row'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE jobs SET attempts = -1 WHERE id = 'job_ok_row'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE jobs SET tokens = -1 WHERE id = 'job_ok_row'")
        conn.execute(
            "INSERT INTO jobs (id, type, idempotency_key, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("job_ok_key_1", "noop", "same-key", now, now),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO jobs (id, type, idempotency_key, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("job_ok_key_2", "noop", "same-key", now, now),
            )
        for null_key_id in ("job_ok_null_1", "job_ok_null_2"):
            conn.execute(
                "INSERT INTO jobs (id, type, idempotency_key, created_at, updated_at) "
                "VALUES (?, ?, NULL, ?, ?)",
                (null_key_id, "noop", now, now),
            )
        count = conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
        assert count == 4
    finally:
        conn.close()


def test_worker_and_api_rows_satisfy_status_domain(jobs_client: TestClient) -> None:
    job_a = _post_job(jobs_client, {"type": "noop"}).json()
    job_b = _post_job(jobs_client, {"type": "noop"}).json()
    cancelled = jobs_client.post(f"{_JOBS_PATH}/{job_b['id']}/cancel")
    assert cancelled.status_code == 200
    worker = JobWorker(_db_path(jobs_client))
    processed = asyncio.run(worker.run_once())
    assert processed is not None
    assert processed["id"] == job_a["id"]
    rows = jobs_client.get(_JOBS_PATH).json()["items"]
    assert {row["status"] for row in rows} == {"done", "cancelled"}
    for row in rows:
        _assert_job_schema(row)
        assert row["attempts"] >= 0
        assert row["tokens"] >= 0
    assert jobs_client.get(f"{_JOBS_PATH}/{job_a['id']}").json()["status"] == "done"
    assert jobs_client.get(f"{_JOBS_PATH}/{job_b['id']}").json()["status"] == "cancelled"


# ---------------------------------------------------------------------------
# N. 补充：连接关闭、BaseException 传播、API 与运行中 worker 的取消协作
# ---------------------------------------------------------------------------


def test_worker_cancelled_error_propagates_without_failure_marking(worker_db: Path) -> None:
    contexts: list[JobContext] = []

    def handler(ctx: JobContext) -> None:
        contexts.append(ctx)
        raise asyncio.CancelledError

    job = _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=3)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.run_once())
    assert len(contexts) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        contexts[0].conn.execute("SELECT 1")
    stored = _read_job(worker_db, str(job["id"]))
    assert stored["status"] == "running"
    assert stored["attempts"] == 1
    assert stored["error"] is None
    assert stored["finished_at"] is None
    assert stored["result_ref"] is None
    assert stored["tokens"] == 0


def test_worker_base_exception_propagates_without_failure_marking(worker_db: Path) -> None:
    class _Fatal(BaseException):
        pass

    def handler(ctx: JobContext) -> None:
        raise _Fatal("fatal")

    job = _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=3)
    with pytest.raises(_Fatal):
        asyncio.run(worker.run_once())
    stored = _read_job(worker_db, str(job["id"]))
    assert stored["status"] == "running"
    assert stored["attempts"] == 1
    assert stored["error"] is None
    assert stored["finished_at"] is None


@pytest.mark.parametrize("mode", ["success", "failure", "unknown"])
def test_worker_run_once_always_closes_connection(worker_db: Path, mode: str) -> None:
    contexts: list[JobContext] = []

    def handler(ctx: JobContext) -> str:
        contexts.append(ctx)
        if mode == "failure":
            raise RuntimeError("boom")
        return "ok"

    job_type = "unknown_type" if mode == "unknown" else "known"
    _enqueue_at(worker_db, job_type)
    worker = JobWorker(worker_db, {"known": handler}, max_attempts=1)
    asyncio.run(worker.run_once())
    if mode == "unknown":
        assert contexts == []
    else:
        assert len(contexts) == 1
        with pytest.raises(sqlite3.ProgrammingError):
            contexts[0].conn.execute("SELECT 1")


def test_api_cancel_while_worker_running_keeps_cancelled(jobs_client: TestClient) -> None:
    created = _post_job(jobs_client, {"type": "slow"}).json()

    async def scenario() -> dict[str, Any]:
        started = asyncio.Event()
        release = asyncio.Event()

        async def handler(ctx: JobContext) -> JobResult:
            started.set()
            await asyncio.wait_for(release.wait(), timeout=5)
            return JobResult(result_ref="late-result", tokens=5)

        worker = JobWorker(_db_path(jobs_client), {"slow": handler})
        runner = asyncio.create_task(worker.run_once())
        await asyncio.wait_for(started.wait(), timeout=2)
        response = await asyncio.to_thread(jobs_client.post, f"{_JOBS_PATH}/{created['id']}/cancel")
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "cancelled"
        release.set()
        result = await asyncio.wait_for(runner, timeout=2)
        assert result is not None
        return result

    result = asyncio.run(scenario())
    assert result["status"] == "cancelled"
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["attempts"] == 1
    assert result["finished_at"] is not None
    assert jobs_client.get(f"{_JOBS_PATH}/{created['id']}").json() == result


# ---------------------------------------------------------------------------
# O. 复核加固：tokens 上限、异常消息脱敏、首次并发 run_once、空串幂等键
# ---------------------------------------------------------------------------


def test_max_sqlite_integer_constant() -> None:
    assert MAX_SQLITE_INTEGER == 2**63 - 1 == 9223372036854775807


@pytest.mark.parametrize("tokens", [0, 1, 2**63 - 1])
def test_worker_tokens_within_sqlite_range_succeeds(worker_db: Path, tokens: int) -> None:
    def handler(ctx: JobContext) -> JobResult:
        return JobResult(result_ref=f"tokens:{tokens}", tokens=tokens)

    _enqueue_at(worker_db, "counted")
    worker = JobWorker(worker_db, {"counted": handler})
    result = asyncio.run(worker.run_once())
    assert result is not None
    _assert_job_schema(result)
    assert result["status"] == "done"
    assert result["result_ref"] == f"tokens:{tokens}"
    assert result["tokens"] == tokens
    assert result["attempts"] == 1
    assert result["error"] is None
    assert _read_job(worker_db, str(result["id"])) == result


@pytest.mark.parametrize("tokens", [2**63, 10**30])
def test_worker_tokens_above_sqlite_range_fails_without_overflow(
    worker_db: Path, tokens: int
) -> None:
    """handler 返回超出 SQLite INTEGER 上限的 tokens：按失败尝试处理，不抛 OverflowError。"""

    def handler(ctx: JobContext) -> JobResult:
        return JobResult(result_ref="never-written", tokens=tokens)

    job = _enqueue_at(worker_db, "huge")
    worker = JobWorker(worker_db, {"huge": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())  # 不抛 OverflowError
    assert result is not None
    _assert_job_schema(result)
    assert result["id"] == job["id"]
    assert result["status"] == "failed"
    assert result["attempts"] == 1
    assert result["result_ref"] is None
    assert result["tokens"] == 0
    assert result["error"] == (
        "ValueError: JobResult.tokens must be an integer between 0 and 2**63 - 1"
    )
    assert result["finished_at"] is not None
    assert _read_job(worker_db, str(job["id"])) == result
    assert asyncio.run(worker.run_once()) is None


def test_worker_tokens_above_sqlite_range_retries_then_fails(worker_db: Path) -> None:
    sleeps = _SleepRecorder()
    calls: list[int] = []

    def handler(ctx: JobContext) -> JobResult:
        calls.append(ctx.attempt)
        return JobResult(result_ref="never-written", tokens=2**63)

    job = _enqueue_at(worker_db, "huge")
    worker = JobWorker(worker_db, {"huge": handler}, max_attempts=2, sleep=sleeps)
    first = asyncio.run(worker.run_once())
    assert first is not None
    assert first["status"] == "queued"
    assert first["attempts"] == 1
    assert first["tokens"] == 0
    assert first["result_ref"] is None
    assert first["finished_at"] is None
    assert first["error"] == (
        "ValueError: JobResult.tokens must be an integer between 0 and 2**63 - 1"
    )
    assert sleeps.delays == [0.5]
    second = asyncio.run(worker.run_once())
    assert second is not None
    assert second["status"] == "failed"
    assert second["attempts"] == 2
    assert second["tokens"] == 0
    assert second["result_ref"] is None
    assert second["finished_at"] is not None
    assert sleeps.delays == [0.5]
    assert calls == [1, 2]
    assert asyncio.run(worker.run_once()) is None
    stored = _read_job(worker_db, str(job["id"]))
    assert stored["status"] == "failed"
    assert stored["error"] == (
        "ValueError: JobResult.tokens must be an integer between 0 and 2**63 - 1"
    )


@pytest.mark.parametrize("tokens", [2**63, 10**30, -1, True, "12", 1.5])
def test_repo_mark_done_rejects_out_of_range_tokens(
    db_conn: sqlite3.Connection, tokens: Any
) -> None:
    job_id = _fixed_id(8)
    _insert_job(db_conn, id=job_id, status="running", attempts=1, started_at=_T0)
    with pytest.raises(UnprocessableError) as excinfo:
        mark_done(db_conn, job_id, "res:x", tokens, _T_LATER)
    error = excinfo.value
    assert error.code == "VALIDATION_ERROR"
    assert error.status_code == 422
    assert error.message == "Validation error"
    assert error.details == {}
    stored = get_job(db_conn, job_id)
    assert stored is not None
    assert stored["status"] == "running"
    assert stored["result_ref"] is None
    assert stored["tokens"] == 0
    assert stored["finished_at"] is None
    assert db_conn.in_transaction is False


def test_repo_mark_done_accepts_max_sqlite_integer(db_conn: sqlite3.Connection) -> None:
    job_id = _fixed_id(9)
    _insert_job(db_conn, id=job_id, status="running", attempts=1, started_at=_T0)
    done = mark_done(db_conn, job_id, "res:max", MAX_SQLITE_INTEGER, _T_LATER)
    assert done is not None
    _assert_job_schema(done)
    assert done["status"] == "done"
    assert done["tokens"] == MAX_SQLITE_INTEGER == 9223372036854775807
    assert done["error"] is None
    assert get_job(db_conn, job_id) == done


def test_worker_error_redacts_windows_path_and_token(worker_db: Path) -> None:
    def handler(ctx: JobContext) -> None:
        raise FileNotFoundError(
            2, "No such file or directory", r"C:\secret\dir\file.txt /token=SECRET123"
        )

    _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    error = result["error"]
    assert isinstance(error, str)
    assert error.startswith("FileNotFoundError: ")
    assert "***" in error
    assert "SECRET123" not in error
    assert "secret" not in error.lower()
    assert "C:\\" not in error
    assert "file.txt" not in error
    assert "Traceback" not in error
    assert 'File "' not in error
    assert len(error) <= ERROR_MAX_LENGTH
    assert _read_job(worker_db, str(result["id"]))["error"] == error


@pytest.mark.parametrize(
    ("message", "expected", "secrets"),
    [
        ("login failed password=hunter2", "login failed password=***", ["hunter2"]),
        ("api_key=sk-xxxx", "api_key=***", ["sk-xxxx"]),
        ("access_token=abc123", "access_token=***", ["abc123"]),
        ("token=SECRET123", "token=***", ["SECRET123"]),
        ("secret=s3cr3t", "secret=***", ["s3cr3t"]),
        ("refresh_token=rt-999", "refresh_token=***", ["rt-999"]),
        ("client_secret=cs-777", "client_secret=***", ["cs-777"]),
        ("api_key = sk-xxxx; retry", "api_key = ***; retry", ["sk-xxxx"]),
        ('password="hunter2" ok', "password=*** ok", ["hunter2"]),
        ("authorization: Bearer tok123", "authorization: ***", ["tok123"]),
        ("Authorization: Basic dXNlcjpwYXNz", "Authorization: ***", ["dXNlcjpwYXNz"]),
        ("x-api-key: xak-123", "x-api-key: ***", ["xak-123"]),
        ("token=abc&next=1", "token=***&next=1", ["abc"]),
    ],
)
def test_worker_error_redacts_sensitive_assignments(
    worker_db: Path, message: str, expected: str, secrets: list[str]
) -> None:
    def handler(ctx: JobContext) -> None:
        raise RuntimeError(message)

    _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    error = result["error"]
    assert error == f"RuntimeError: {expected}"
    for secret in secrets:
        assert secret not in error


@pytest.mark.parametrize(
    ("message", "expected", "sensitive_fragments"),
    [
        ("open /home/alice/.ssh/id_rsa failed", "open *** failed", ["alice", "id_rsa", "/home"]),
        ("missing /tmp/upload-123/file.png", "missing ***", ["upload-123", "file.png", "/tmp"]),
        ("read /var/log/q1/secret.log", "read ***", ["secret.log", "/var"]),
        ("cannot open /etc/passwd", "cannot open ***", ["passwd", "/etc"]),
        (
            "import /usr/local/lib/python3.12/site-packages/app.py",
            "import ***",
            ["site-packages", "/usr"],
        ),
        ("config /root/.config/q1/settings.json", "config ***", ["settings.json", "/root"]),
        ("data /opt/q1/data/config.json", "data ***", ["config.json", "/opt"]),
        ("mount /mnt/usb/private.txt", "mount ***", ["private.txt", "/mnt"]),
        ("mac /Users/alice/Documents/notes.md", "mac ***", ["alice", "notes.md", "/Users"]),
        ("ci /workspace/project/.env", "ci ***", ["project", ".env", "/workspace"]),
    ],
)
def test_worker_error_redacts_unix_absolute_paths(
    worker_db: Path, message: str, expected: str, sensitive_fragments: list[str]
) -> None:
    def handler(ctx: JobContext) -> None:
        raise RuntimeError(message)

    _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    error = result["error"]
    assert error == f"RuntimeError: {expected}"
    for fragment in sensitive_fragments:
        assert fragment not in error, fragment


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("boom", "RuntimeError: boom"),
        ("ratio 1/2 and/or 3/4", "RuntimeError: ratio 1/2 and/or 3/4"),
        (
            "see https://example.com/home/page for details",
            "RuntimeError: see https://example.com/home/page for details",
        ),
        (
            "the /tmpfile name is not a path prefix",
            "RuntimeError: the /tmpfile name is not a path prefix",
        ),
    ],
)
def test_worker_error_keeps_plain_messages_readable(
    worker_db: Path, message: str, expected: str
) -> None:
    def handler(ctx: JobContext) -> None:
        raise RuntimeError(message)

    _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    assert result["status"] == "failed"
    assert result["error"] == expected


def test_worker_error_redacts_before_truncating_to_500(worker_db: Path) -> None:
    """先脱敏后截断：截断边界处的 token 值也必须已被替换为 ***。"""

    def handler(ctx: JobContext) -> None:
        raise RuntimeError("x" * 476 + " token=SECRET123")

    _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    error = result["error"]
    assert isinstance(error, str)
    assert len(error) == ERROR_MAX_LENGTH == 500
    assert error.endswith("token=***")
    assert "SECRET123" not in error
    assert "SECR" not in error


def test_worker_error_redacts_many_secrets_before_truncating(worker_db: Path) -> None:
    def handler(ctx: JobContext) -> None:
        raise RuntimeError("password=hunter2 " * 100)

    _enqueue_at(worker_db, "noop")
    worker = JobWorker(worker_db, {"noop": handler}, max_attempts=1)
    result = asyncio.run(worker.run_once())
    assert result is not None
    error = result["error"]
    assert isinstance(error, str)
    assert len(error) == ERROR_MAX_LENGTH == 500
    assert "hunter2" not in error
    assert "password=***" in error
    assert error.startswith("RuntimeError: password=*** password=***")


def _run_two_first_run_once_round(
    db_path: Path,
) -> tuple[list[dict[str, Any] | None], list[BaseException]]:
    """一轮两线程对（尚未迁移的）新 DB 并发首次 run_once，返回各自结果与线程异常。"""
    barrier = threading.Barrier(2, timeout=10)
    outcomes: list[dict[str, Any] | None] = [None, None]
    errors: list[BaseException] = []

    def run_worker(index: int) -> None:
        try:
            worker = JobWorker(db_path)
            barrier.wait()
            outcomes[index] = asyncio.run(worker.run_once())
        except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
            errors.append(exc)

    threads = [
        threading.Thread(target=run_worker, args=(index,), daemon=True) for index in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads), "首次并发 run_once 线程未结束"
    return outcomes, errors


def test_worker_concurrent_first_run_once_on_new_db(tmp_path: Path) -> None:
    """两线程对未迁移的新 DB 并发首次 run_once：无 database is locked、无异常、均返回 None。"""
    for round_index in range(5):
        db_path = tmp_path / f"fresh-concurrent-{round_index}.db"
        assert not db_path.exists()
        outcomes, errors = _run_two_first_run_once_round(db_path)
        assert errors == [], [repr(error) for error in errors]
        assert outcomes == [None, None]
        assert db_path.exists()
        conn = connect(db_path)
        try:
            assert conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == 0
            versions = [
                row["version"]
                for row in conn.execute(
                    "SELECT version FROM schema_migrations ORDER BY version"
                ).fetchall()
            ]
            assert versions == [migration.version for migration in load_migrations()]
        finally:
            conn.close()


def test_worker_lock_is_not_held_while_handler_runs(worker_db: Path) -> None:
    """线程 A 阻塞在 handler 中时（不持锁），另一 worker 仍能完成认领与执行第二个任务。"""
    _insert_job_at(worker_db, id=_fixed_id(1), type="blocked", created_at=_T0)
    _insert_job_at(worker_db, id=_fixed_id(2), type="fast", created_at=_T1)
    started = threading.Event()
    release = threading.Event()
    a_outcomes: list[dict[str, Any] | None] = []
    a_errors: list[BaseException] = []

    def blocked_handler(ctx: JobContext) -> str:
        started.set()
        assert release.wait(timeout=10)
        return "blocked:done"

    def fast_handler(ctx: JobContext) -> str:
        return "fast:done"

    def run_a() -> None:
        try:
            worker = JobWorker(worker_db, {"blocked": blocked_handler})
            a_outcomes.append(asyncio.run(worker.run_once()))
        except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
            a_errors.append(exc)

    thread_a = threading.Thread(target=run_a, daemon=True)
    thread_a.start()
    try:
        assert started.wait(timeout=5)
        b_result = asyncio.run(JobWorker(worker_db, {"fast": fast_handler}).run_once())
        assert b_result is not None
        assert b_result["id"] == _fixed_id(2)
        assert b_result["status"] == "done"
        assert b_result["result_ref"] == "fast:done"
        assert thread_a.is_alive()
    finally:
        release.set()
        thread_a.join(timeout=10)
    assert not thread_a.is_alive()
    assert a_errors == []
    assert len(a_outcomes) == 1
    a_result = a_outcomes[0]
    assert a_result is not None
    assert a_result["id"] == _fixed_id(1)
    assert a_result["status"] == "done"
    assert a_result["result_ref"] == "blocked:done"
    assert _read_job(worker_db, _fixed_id(1))["status"] == "done"
    assert _read_job(worker_db, _fixed_id(2))["status"] == "done"


def test_repo_create_job_empty_string_key_is_idempotent(db_conn: sqlite3.Connection) -> None:
    """仓储直调：空串 idempotency_key 与普通键一样按值幂等（API 层 min_length=1 仍 422）。"""
    first, created_first = create_job(db_conn, {"type": "noop", "idempotency_key": ""})
    assert created_first is True
    assert first["idempotency_key"] == ""
    second, created_second = create_job(
        db_conn, {"type": "other", "payload_ref": "blob://other", "idempotency_key": ""}
    )
    assert created_second is False
    assert second == first
    items, _, _total = list_jobs(db_conn, limit=50)
    assert len(items) == 1
    assert items[0]["idempotency_key"] == ""
    null_row, created_null = create_job(db_conn, {"type": "noop", "idempotency_key": None})
    assert created_null is True
    assert null_row["id"] != first["id"]
    assert null_row["idempotency_key"] is None
    items, _, _total = list_jobs(db_conn, limit=50)
    assert len(items) == 2
