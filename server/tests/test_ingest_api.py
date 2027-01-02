"""TASK-S1-W2-01-B：录入管线（资产/批次/页面/条目/识别/提交审核）的离线测试。

全部数据库与文件目录都落在 pytest 的 ``tmp_path``（``Q1_DB_PATH`` / ``Q1_FILES_DIR``）；
不使用 conftest 的默认 ``client`` 夹具写库，避免在仓库内生成 ``server/data/q1.db`` 或
``server/data/files``。示例数据全部自编（短题文本、伪图像字节），不含任何用户素材。

覆盖：
- ``ContentAddressedStore``：路径校验、原子写入、幂等复用、空字节、verify/verify_all；
- 识别器：``MockRecognizer`` 确定性字面 payload、注册表、未知识别器 422；
- 仓储直调：``create_question_in_transaction``、资产/图/批次/页面/条目、状态机与失败路径；
- API：raw body 上传（201/200/415/422/413/路径穿越/损坏 blob）、Bearer 401、批次与页面
  （自动编号/重复/缺资产/缺批次）、mock 识别与任务记录、校对打标合并、手动录入、
  提交审核（建题/审计/锁定/载荷不全/内容重复）、审核闭环（member 提交、admin 审批、
  自审 403）、并发上传与并发提交、SQL 注入/畸形 ID 404、统一错误格式；
- ``make_ingest_handlers`` 的 handler 返回 ``JobResult`` 并可被 ``JobWorker`` 复用。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, load_settings
from app.db import apply_migrations, connect
from app.db.transaction import transaction
from app.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
    UnprocessableError,
)
from app.ingest.handlers import make_ingest_handlers
from app.ingest.recognizers import (
    MOCK_ANSWER,
    MOCK_STEM_TEXT,
    RECOGNIZERS,
    MockRecognizer,
    RecognitionResult,
    RecognizedItem,
    get_recognizer,
    register_recognizer,
)
from app.repositories import ingest as ingest_repo
from app.repositories import jobs as jobs_repo
from app.repositories.ingest import (
    create_asset,
    create_batch,
    create_figure,
    create_item,
    create_page,
    get_asset,
    get_batch,
    get_batch_detail,
    get_figure,
    get_item,
    get_page,
    list_assets,
    list_batches,
    recognize_page,
    submit_item,
    update_item,
)
from app.repositories.questions import (
    compute_content_hash,
    create_question_in_transaction,
    get_question,
    now_utc_iso,
)
from app.schemas.ingest import AssetKind, BatchStatus, ItemOrigin, ItemStatus, PageStatus
from app.schemas.questions import QuestionCreate
from app.storage import ContentAddressedStore
from app.worker import JobContext, JobResult, JobWorker

API = "/api/v1"
UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
ASSET_ID_RE = re.compile(r"^ast_[0-9a-f]{32}$")
BATCH_ID_RE = re.compile(r"^bat_[0-9a-f]{32}$")
PAGE_ID_RE = re.compile(r"^pg_[0-9a-f]{32}$")
ITEM_ID_RE = re.compile(r"^itm_[0-9a-f]{32}$")
JOB_ID_RE = re.compile(r"^job_[0-9a-f]{32}$")
AUDIT_ID_RE = re.compile(r"^al_[0-9a-f]{32}$")
QUESTION_ID_RE = re.compile(r"^q_[0-9a-f]{32}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")

_INTERNAL_LEAK_MARKERS: tuple[str, ...] = (
    "Traceback",
    "sqlite3",
    "site-packages",
    'File "',
    "sqlite_master",
    "PRAGMA",
    "SELECT ",
    "INSERT ",
    "UPDATE ",
    "DELETE FROM",
    "UNIQUE constraint",
    "CHECK constraint",
    "NOT NULL constraint",
    "FOREIGN KEY constraint",
)

_INJECTION_STRINGS: tuple[str, ...] = (
    "' OR '1'='1",
    "'; DROP TABLE assets; --",
    '" OR 1=1 --',
    "x' UNION SELECT id FROM ingest_items --",
    "1; DELETE FROM ingest_batches",
)

_SAMPLE_PAGE_A = b"\x89PNG\r\n\x1a\n" + b"self-made-demo-page-A-" + bytes(range(16))
_SAMPLE_PAGE_B = b"\x89PNG\r\n\x1a\n" + b"self-made-demo-page-B-" + bytes(range(32, 48))
_SAMPLE_PDF = b"%PDF-1.4\n% self-made-demo\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


# ---------------------------------------------------------------------------
# fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolate_q1_env: None,
) -> dict[str, Any]:
    """隔离的 DB 与资产目录（全部位于 ``tmp_path``）。"""
    db_path = tmp_path / "ingest-test.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    return {"db_path": db_path, "files_dir": files_dir, "tmp_path": tmp_path}


@pytest.fixture()
def api(env: dict[str, Any]) -> Iterator[TestClient]:
    """使用隔离环境变量新建应用实例的 TestClient。"""
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


def _seed_user(
    db_path: Path,
    user_id: str,
    *,
    role: str = "admin",
    username: str | None = None,
) -> dict[str, str]:
    """直接 SQL 写入一个用户与确定性会话，返回 Bearer 头（token = ``test-token-<id>``）。"""
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        now = now_utc_iso()
        token = f"test-token-{user_id}"
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        conn.execute(
            "INSERT INTO users (id, username, password_hash, role, display_name, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, username or user_id, "scrypt$test$not-a-real-hash", role, None, now, now),
        )
        conn.execute(
            "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at, revoked_at) "
            "VALUES (?, ?, ?, ?, ?, NULL)",
            (
                f"ses_{uuid.uuid4().hex}",
                user_id,
                token_hash,
                "2099-01-01T00:00:00.000+00:00",
                now,
            ),
        )
    finally:
        conn.close()
    return {"Authorization": f"Bearer {token}"}


def _admin(env: dict[str, Any], user_id: str = "u_admin1") -> dict[str, str]:
    """种子一个 admin 用户并返回其 Bearer 头。"""
    return _seed_user(env["db_path"], user_id, role="admin")


def _query(db_path: Path, sql: str, params: tuple[object, ...] = ()) -> list[sqlite3.Row]:
    """以只读方式在测试中查询数据库（每次新连接，用完即关）。"""
    conn = connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _execute(db_path: Path, sql: str, params: tuple[object, ...] = ()) -> None:
    """在测试中直接执行一条 SQL（仅用于准备状态，如置 discarded / 篡改 blob）。"""
    conn = connect(db_path)
    try:
        conn.execute(sql, params)
    finally:
        conn.close()


def _assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    """断言统一错误响应 ``{"error": {"code", "message", "details"}}`` 并返回 error 对象。"""
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}, body
    error = body["error"]
    assert set(error) == {"code", "message", "details"}, error
    assert error["code"] == code, error
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict), error
    return error


def _assert_clean(text: str, *needles: object) -> None:
    """断言响应文本不含内部泄露标记与指定的路径/原文。"""
    for marker in _INTERNAL_LEAK_MARKERS:
        assert marker not in text, (marker, text[:300])
    for needle in needles:
        assert str(needle) not in text, (needle, text[:300])


def _upload(
    client: TestClient,
    headers: dict[str, str],
    data: bytes,
    *,
    media_type: str | None = "image/png",
    filename: str | None = None,
    kind: str | None = None,
) -> Any:
    """上传资产（raw body）；``media_type=None`` 时不带 Content-Type 头。"""
    request_headers: dict[str, str] = dict(headers)
    if media_type is not None:
        request_headers["Content-Type"] = media_type
    params: dict[str, str] = {}
    if filename is not None:
        params["filename"] = filename
    if kind is not None:
        params["kind"] = kind
    return client.post(f"{API}/assets", content=data, headers=request_headers, params=params)


def _new_asset(
    client: TestClient,
    headers: dict[str, str],
    data: bytes = _SAMPLE_PAGE_A,
    *,
    media_type: str = "image/png",
) -> dict[str, Any]:
    """上传并返回新建资产（断言 201）。"""
    response = _upload(client, headers, data, media_type=media_type)
    assert response.status_code == 201, response.text
    return response.json()


def _new_batch(
    client: TestClient,
    headers: dict[str, str],
    *,
    title: str = "自建示例批次",
    subject: str = "math",
    **extra: Any,
) -> dict[str, Any]:
    """创建批次并返回响应 JSON（断言 201）。"""
    response = client.post(
        f"{API}/ingest/batches",
        json={"title": title, "subject": subject, **extra},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _new_page(
    client: TestClient,
    headers: dict[str, str],
    batch_id: str,
    asset_id: str,
    *,
    page_no: int | None = None,
) -> dict[str, Any]:
    """为批次新增页面并返回响应 JSON（断言 201）。"""
    body: dict[str, object] = {"asset_id": asset_id}
    if page_no is not None:
        body["page_no"] = page_no
    response = client.post(f"{API}/ingest/batches/{batch_id}/pages", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _new_item(
    client: TestClient,
    headers: dict[str, str],
    batch_id: str,
    payload: dict[str, object] | None = None,
) -> dict[str, Any]:
    """手动录入草稿条目并返回响应 JSON（断言 201）。"""
    if payload is None:
        response = client.post(f"{API}/ingest/batches/{batch_id}/items", headers=headers)
    else:
        response = client.post(
            f"{API}/ingest/batches/{batch_id}/items", json={"payload": payload}, headers=headers
        )
    assert response.status_code == 201, response.text
    return response.json()


def _full_payload(**overrides: object) -> dict[str, object]:
    """一道自编短题的完整可提交草稿（默认解答题；可覆盖任意字段）。"""
    payload: dict[str, object] = {
        "subject": "math",
        "question_form": "solution",
        "stem": {
            "text": "已知 a+b=2，求 2a+2b 的值。",
            "latex": ["a+b=2"],
            "figure_refs": [],
        },
        "answer": "4",
        "difficulty": "basic",
    }
    payload.update(overrides)
    return payload


def _patch_item(
    client: TestClient,
    headers: dict[str, str],
    item_id: str,
    patch: dict[str, object],
) -> Any:
    """PATCH 条目。"""
    return client.patch(f"{API}/ingest/items/{item_id}", json=patch, headers=headers)


def _submit(client: TestClient, headers: dict[str, str], item_id: str) -> Any:
    """提交条目审核。"""
    return client.post(f"{API}/ingest/items/{item_id}/submit", headers=headers)


def _audit_rows(db_path: Path, target_id: str) -> list[sqlite3.Row]:
    """读取某题目的审计记录（按 created_at、id 升序）。"""
    return _query(
        db_path,
        "SELECT * FROM audit_logs WHERE target_type = 'question' AND target_id = ? "
        "ORDER BY created_at ASC, id ASC",
        (target_id,),
    )


def _review_headers(auth: dict[str, str], actor_id: str) -> dict[str, str]:
    """把关台写请求头：仅 Bearer 会话（actor 由会话解析，不再发送 X-Actor-Id）。"""
    del actor_id
    return dict(auth)


def _make_patchable_item(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    """创建一个批次与一条已补全的条目，返回 ``(batch_id, item_id)``。"""
    batch = _new_batch(client, headers, title="提交审核批次")
    item = _new_item(client, headers, batch["id"])
    response = _patch_item(client, headers, item["id"], _full_payload())
    assert response.status_code == 200, response.text
    return str(batch["id"]), str(item["id"])


def _join_threads(threads: list[threading.Thread], timeout: float = 30.0) -> None:
    """在超时内等待全部线程结束；仍有存活线程则判定失败。"""
    for thread in threads:
        thread.join(timeout=timeout)
    assert all(not thread.is_alive() for thread in threads), "并发线程未在超时内结束"


def _files_under(root: Path) -> list[Path]:
    """列出目录下所有普通文件（目录不存在时返回空列表）。"""
    if not root.exists():
        return []
    return sorted(path for path in root.rglob("*") if path.is_file())


# ---------------------------------------------------------------------------
# A. 存储与识别器（纯单元）
# ---------------------------------------------------------------------------


def test_store_blob_path_validation(tmp_path: Path) -> None:
    """blob_path 只接受 64 位小写 hex；构造 store 不创建目录。"""
    root = tmp_path / "cas-root"
    store = ContentAddressedStore(root)
    assert not root.exists()
    digest = "ab" * 32
    assert store.blob_path(digest) == root / "sha256" / "ab" / digest
    for bad in (
        "",
        "AB" * 32,
        "ab" * 31,
        "ab" * 32 + "0",
        "g" * 64,
        "../" + "ab" * 30 + "abcdef",
        "sha256/" + "a" * 58,
    ):
        with pytest.raises(ValueError):
            store.blob_path(bad)
    with pytest.raises(ValueError):
        store.read_bytes("not-a-hash")
    with pytest.raises(ValueError):
        store.exists("NOTHEX")
    with pytest.raises(ValueError):
        store.verify("zz")
    assert not root.exists()


def test_store_put_read_verify_and_verify_all(tmp_path: Path) -> None:
    """put_bytes 原子落盘、幂等复用、允许空字节；verify/verify_all 能发现篡改。"""
    root = tmp_path / "cas"
    store = ContentAddressedStore(root)
    assert store.verify_all() == {"checked": 0, "ok": 0, "failed": 0}
    assert not root.exists()

    data = b"self-made-demo-bytes"
    digest = hashlib.sha256(data).hexdigest()
    first = store.put_bytes(data)
    assert first == {"sha256": digest, "size_bytes": len(data), "created": True}
    assert root.is_dir()
    blob = root / "sha256" / digest[:2] / digest
    assert blob.is_file()
    assert blob.read_bytes() == data
    assert _files_under(root) == [blob]
    assert not list(blob.parent.glob(".tmp-*"))

    second = store.put_bytes(data)
    assert second == {"sha256": digest, "size_bytes": len(data), "created": False}
    assert store.exists(digest) is True
    assert store.read_bytes(digest) == data
    assert store.verify(digest) is True

    # 空字节也允许（API 层负责拒绝空上传）。
    empty = store.put_bytes(b"")
    empty_digest = hashlib.sha256(b"").hexdigest()
    assert empty == {"sha256": empty_digest, "size_bytes": 0, "created": True}
    assert store.read_bytes(empty_digest) == b""
    assert store.verify(empty_digest) is True
    assert store.verify_all() == {"checked": 2, "ok": 2, "failed": 0}

    # 篡改一个 blob：verify 为 False、verify_all 计 failed=1、ok=1。
    blob.write_bytes(b"tampered-content-with-other-size")
    assert store.verify(digest) is False
    assert store.verify(empty_digest) is True
    assert store.verify_all() == {"checked": 2, "ok": 1, "failed": 1}
    # 同大小但内容不同也判损坏。
    blob.write_bytes(b"X" * len(data))
    assert store.verify(digest) is False
    # 删除 blob 后 exists/verify 为 False（read_bytes 抛 OSError）。
    blob.unlink()
    assert store.exists(digest) is False
    assert store.verify(digest) is False
    with pytest.raises(OSError):
        store.read_bytes(digest)
    # 已存在但大小不一致时重新原子写入覆盖。
    rewritten = store.put_bytes(data)
    assert rewritten["created"] is True
    assert blob.read_bytes() == data
    assert store.verify(digest) is True


def test_store_rejects_non_bytes_and_ignores_foreign_files(tmp_path: Path) -> None:
    """put_bytes 拒绝非字节对象；verify_all 忽略隐藏/临时文件但报告布局异常文件。"""
    root = tmp_path / "cas"
    store = ContentAddressedStore(root)
    with pytest.raises(TypeError):
        store.put_bytes("text-not-bytes")  # type: ignore[arg-type]
    data = b"abc"
    stored = store.put_bytes(data)
    digest = str(stored["sha256"])
    prefix_dir = root / "sha256" / digest[:2]
    # 临时/隐藏文件不计入。
    (prefix_dir / ".tmp-leftover.part").write_bytes(b"x")
    (root / "sha256" / ".hidden").write_bytes(b"x")
    assert store.verify_all() == {"checked": 1, "ok": 1, "failed": 0}
    # 非法文件名（非 64 位 hex）计入 failed。
    (prefix_dir / "not-a-hash").write_bytes(b"x")
    assert store.verify_all() == {"checked": 2, "ok": 1, "failed": 1}
    # 名字合法但放错前缀目录（前两位不符）计入 failed。
    (prefix_dir / "not-a-hash").unlink()
    wrong_prefix = root / "sha256" / "00"
    wrong_prefix.mkdir()
    (wrong_prefix / digest).write_bytes(data)
    report = store.verify_all()
    assert report["failed"] == 1 and report["ok"] == 1


def test_mock_recognizer_literal_payload_is_deterministic() -> None:
    """MockRecognizer 返回固定 1 条候选：字面 payload、bbox None、confidence 0.0。"""
    recognizer = MockRecognizer()
    assert recognizer.name == "mock"
    first = recognizer.recognize(
        {"id": "pg_demo", "batch_id": "bat_demo"},
        b"ignored-bytes",
        {"subject": "physics", "batch": {"subject": "physics"}},
    )
    second = recognizer.recognize({}, b"", {"subject": "physics"})
    assert isinstance(first, RecognitionResult)
    assert first.recognizer == "mock"
    assert first.meta == {}
    assert len(first.items) == 1
    item = first.items[0]
    assert isinstance(item, RecognizedItem)
    assert item.bbox is None
    assert item.confidence == 0.0
    assert item.payload == {
        "subject": "physics",
        "question_form": "solution",
        "stem": {"text": MOCK_STEM_TEXT, "latex": [], "figure_refs": []},
        "answer": MOCK_ANSWER,
        "difficulty": "basic",
    }
    assert second.items[0].payload == item.payload
    # 每次调用返回新对象（修改一个不影响另一个）。
    assert second.items[0].payload is not item.payload
    assert MOCK_STEM_TEXT == "[mock] 识别占位题干，请人工校对"
    assert MOCK_ANSWER == "[mock] 待校对"


def test_mock_recognizer_subject_fallback_and_context_shapes() -> None:
    """subject 取批次学科（扁平或嵌套 context）；缺失/非法回退 other。"""
    recognizer = MockRecognizer()
    nested = recognizer.recognize({}, b"", {"batch": {"subject": "chemistry"}})
    assert nested.items[0].payload["subject"] == "chemistry"
    for context in ({}, {"subject": "not-a-subject"}, {"subject": 123, "batch": {"subject": 5}}):
        result = recognizer.recognize({}, b"", context)  # type: ignore[arg-type]
        assert result.items[0].payload["subject"] == "other"


def test_recognizer_registry_and_unknown_error() -> None:
    """get_recognizer 返回实例；未知名称抛 422 UNKNOWN_RECOGNIZER；注册表可插拔。"""
    recognizer = get_recognizer("mock")
    assert isinstance(recognizer, MockRecognizer)
    assert get_recognizer("mock") is not recognizer
    for unknown in ("does-not-exist", "", "MOCK", "mock "):
        with pytest.raises(UnprocessableError) as excinfo:
            get_recognizer(unknown)
        assert excinfo.value.code == "UNKNOWN_RECOGNIZER"
        assert excinfo.value.status_code == 422
        assert excinfo.value.message == "Unknown recognizer"
        if unknown:
            assert unknown not in excinfo.value.message
    with pytest.raises(UnprocessableError):
        get_recognizer(None)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        register_recognizer("", MockRecognizer)
    with pytest.raises(TypeError):
        register_recognizer("bad", "not-callable")  # type: ignore[arg-type]

    register_recognizer("mock-copy", MockRecognizer)
    try:
        assert isinstance(get_recognizer("mock-copy"), MockRecognizer)
        # 同名注册覆盖旧工厂。
        register_recognizer("mock-copy", lambda: MockRecognizer())
        assert isinstance(get_recognizer("mock-copy"), MockRecognizer)
    finally:
        RECOGNIZERS.pop("mock-copy", None)
    assert "mock-copy" not in RECOGNIZERS


# ---------------------------------------------------------------------------
# B. create_question_in_transaction（questions.py 追加函数）
# ---------------------------------------------------------------------------


def test_create_question_in_transaction_inserts_draft_and_dedups(tmp_path: Path) -> None:
    """追加的公开函数在调用方事务内建 draft/version=1 题，重复哈希 409 且整体回滚。"""
    db_path = tmp_path / "qtx.db"
    conn = connect(db_path)
    try:
        apply_migrations(conn)
        data = QuestionCreate.model_validate(_full_payload()).model_dump(mode="json")
        expected_hash = compute_content_hash(data)

        with pytest.raises(ConflictError) as excinfo:
            with transaction(conn):
                created = create_question_in_transaction(conn, data)
                assert QUESTION_ID_RE.fullmatch(str(created["id"]))
                assert created["status"] == "draft"
                assert created["version"] == 1
                assert created["content_hash"] == expected_hash
                assert created["created_at"] == created["updated_at"]
                assert UTC_ISO_RE.fullmatch(str(created["created_at"]))
                # 同一事务内再次插入相同内容 → 409 QUESTION_DUPLICATE，异常穿出事务整体回滚。
                create_question_in_transaction(conn, data)
        assert excinfo.value.code == "QUESTION_DUPLICATE"
        assert excinfo.value.status_code == 409
        assert excinfo.value.details == {"existing_id": created["id"]}

        assert _query(db_path, "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 0

        # 单独事务内成功建题，回读与返回值一致。
        with transaction(conn):
            row = create_question_in_transaction(conn, data)
        fetched = get_question(conn, str(row["id"]))
        assert fetched == row
        assert row["stem"] == data["stem"]
        assert row["answer"] == data["answer"]
        assert row["ownership"] == "local"

        # 不同内容（答案不同）可正常建题，哈希不同。
        other_data = QuestionCreate.model_validate(_full_payload(answer="5")).model_dump(
            mode="json"
        )
        with transaction(conn):
            other = create_question_in_transaction(conn, other_data)
        assert other["id"] != row["id"]
        assert other["content_hash"] != expected_hash
        assert _query(db_path, "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 2
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# C. 仓储直调：资产 / 图 / 批次 / 页面 / 条目
# ---------------------------------------------------------------------------


def test_repository_assets_create_get_list(env: dict[str, Any]) -> None:
    """create_asset 幂等（同 sha 返回已有 created=False）；get/list 分页与过滤。"""
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        sha_a = hashlib.sha256(b"a").hexdigest()
        sha_b = hashlib.sha256(b"b").hexdigest()
        sha_c = hashlib.sha256(b"c").hexdigest()
        asset_a, created_a = create_asset(
            conn, sha256=sha_a, media_type="image/png", size_bytes=1, kind="original"
        )
        assert created_a is True and ASSET_ID_RE.fullmatch(str(asset_a["id"]))
        assert asset_a["original_filename"] is None and asset_a["width"] is None
        again, created_again = create_asset(
            conn, sha256=sha_a, media_type="image/jpeg", size_bytes=99, kind="crop"
        )
        assert created_again is False
        assert again == asset_a  # 已有行原样返回，不被第二次参数改写
        asset_b, created_b = create_asset(
            conn,
            sha256=sha_b,
            media_type="image/png",
            size_bytes=1,
            kind="crop",
            width=10,
            height=20,
            original_filename="b.png",
        )
        assert created_b is True and asset_b["kind"] == "crop" and asset_b["width"] == 10
        asset_c, _ = create_asset(
            conn, sha256=sha_c, media_type="application/pdf", size_bytes=1, kind="export"
        )
        assert get_asset(conn, str(asset_a["id"])) == asset_a
        assert get_asset(conn, "ast_missing") is None

        ordered = sorted([str(asset_a["id"]), str(asset_b["id"]), str(asset_c["id"])])
        page_one, cursor_one = list_assets(conn, limit=2)
        assert [row["id"] for row in page_one] == ordered[:2] and cursor_one == ordered[1]
        page_two, cursor_two = list_assets(conn, limit=2, cursor=cursor_one)
        assert [row["id"] for row in page_two] == ordered[2:] and cursor_two is None
        by_kind, _ = list_assets(conn, kind="crop")
        assert [row["id"] for row in by_kind] == [asset_b["id"]]
        assert list_assets(conn, kind="other") == ([], None)
        with pytest.raises(ValueError):
            list_assets(conn, limit=0)

        # 数据库 CHECK 兜底：非法 sha / 非法 kind 转译为 422 而不是 500。
        with pytest.raises(UnprocessableError) as excinfo:
            create_asset(conn, sha256="not-a-sha", media_type="image/png", size_bytes=1)
        assert excinfo.value.code == "VALIDATION_ERROR"
        with pytest.raises(UnprocessableError):
            create_asset(
                conn,
                sha256=hashlib.sha256(b"d").hexdigest(),
                media_type="image/png",
                size_bytes=1,
                kind="bogus",
            )
    finally:
        conn.close()


def test_repository_figures_create_get_idempotent(env: dict[str, Any]) -> None:
    """create_figure 幂等（同 id 返回已有行）、JSON 列往返、缺资产 404。"""
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        sha = hashlib.sha256(b"figure-bytes").hexdigest()
        asset, _ = create_asset(conn, sha256=sha, media_type="image/png", size_bytes=12)
        with pytest.raises(ValueError):
            create_figure(conn, {"asset_id": asset["id"]})
        with pytest.raises(ValueError):
            create_figure(conn, {"id": "fig_x"})
        with pytest.raises(NotFoundError) as excinfo:
            create_figure(conn, {"id": "fig_x", "asset_id": "ast_missing"})
        assert excinfo.value.code == "ASSET_NOT_FOUND"
        assert get_figure(conn, "fig_missing") is None

        figure = create_figure(
            conn,
            {
                "id": "fig_demo_1",
                "asset_id": asset["id"],
                "book_id": "book_demo",
                "pdf_page": 3,
                "printed_page": "12",
                "label": "图1",
                "caption": "自建示例图",
                "kind": "diagram",
                "description_md": "**示例**",
                "image_type": "image/png",
                "image_bytes": 12,
                "image_px": "10x10",
                "original_bbox_px": [1, 2, 3, 4],
                "question_refs": ["q_demo"],
                "source_refs": ["src_demo"],
                "status": "draft",
                "unknown_extra_key": "ignored",
            },
        )
        assert figure["id"] == "fig_demo_1"
        assert figure["original_bbox_px"] == [1, 2, 3, 4]
        assert figure["question_refs"] == ["q_demo"]
        assert figure["source_refs"] == ["src_demo"]
        assert UTC_ISO_RE.fullmatch(str(figure["created_at"]))
        assert get_figure(conn, "fig_demo_1") == figure

        # 同 id 已存在：返回已有行（不因第二次数据不同而改写）。
        again = create_figure(conn, {"id": "fig_demo_1", "asset_id": asset["id"], "caption": "新"})
        assert again == figure
        # 省略 JSON 列时默认 []、created_at 自动生成。
        minimal = create_figure(conn, {"id": "fig_min", "asset_id": asset["id"]})
        assert minimal["question_refs"] == [] and minimal["source_refs"] == []
        assert minimal["original_bbox_px"] is None and minimal["caption"] is None
        assert UTC_ISO_RE.fullmatch(str(minimal["created_at"]))
        # CHECK 兜底：bbox 不是数组 → 422。
        with pytest.raises(UnprocessableError):
            create_figure(
                conn,
                {"id": "fig_bad_bbox", "asset_id": asset["id"], "original_bbox_px": {"x": 1}},
            )
    finally:
        conn.close()


def test_repository_batches_and_pages_state_machine(env: dict[str, Any]) -> None:
    """批次/页面仓储直调：状态 open→processing、自动编号、重复/缺失错误与游标分页。"""
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        batch = create_batch(
            conn, {"title": "仓储批次", "subject": "physics", "source_id": "src_demo"}, "u_demo"
        )
        assert BATCH_ID_RE.fullmatch(str(batch["id"]))
        assert batch["status"] == "open" and batch["version"] == 1
        assert batch["created_by"] == "u_demo" and batch["note"] is None
        assert get_batch(conn, str(batch["id"])) == batch
        assert get_batch(conn, "bat_missing") is None
        assert get_batch_detail(conn, "bat_missing") is None

        detail = get_batch_detail(conn, str(batch["id"]))
        assert detail is not None and detail["pages"] == [] and detail["items"] == []

        with pytest.raises(UnprocessableError) as excinfo:
            create_batch(conn, {"title": "坏学科", "subject": "astronomy"}, None)
        assert excinfo.value.code == "VALIDATION_ERROR"
        with pytest.raises(UnprocessableError):
            create_batch(conn, {"subject": "math"}, None)

        sha = hashlib.sha256(b"page-bytes").hexdigest()
        asset, _ = create_asset(conn, sha256=sha, media_type="image/png", size_bytes=10)

        with pytest.raises(NotFoundError) as excinfo:
            create_page(conn, "bat_missing", str(asset["id"]))
        assert excinfo.value.code == "INGEST_BATCH_NOT_FOUND"
        with pytest.raises(NotFoundError) as excinfo:
            create_page(conn, str(batch["id"]), "ast_missing")
        assert excinfo.value.code == "ASSET_NOT_FOUND"
        with pytest.raises(ValueError):
            create_page(conn, str(batch["id"]), str(asset["id"]), page_no=0)
        with pytest.raises(ValueError):
            create_page(conn, str(batch["id"]), str(asset["id"]), page_no=True)  # type: ignore[arg-type]

        page1 = create_page(conn, str(batch["id"]), str(asset["id"]))
        assert PAGE_ID_RE.fullmatch(str(page1["id"]))
        assert page1["page_no"] == 1 and page1["status"] == "uploaded"
        assert page1["recognizer"] is None and page1["job_id"] is None and page1["error"] is None
        assert page1["version"] == 1
        after_first = get_batch(conn, str(batch["id"]))
        assert after_first is not None
        assert after_first["status"] == "processing" and after_first["version"] == 2
        assert get_page(conn, str(page1["id"])) == page1
        assert get_page(conn, "pg_missing") is None

        page2 = create_page(conn, str(batch["id"]), str(asset["id"]))
        assert page2["page_no"] == 2
        assert get_batch(conn, str(batch["id"]))["version"] == 2  # 已 processing，不再自增

        with pytest.raises(ConflictError) as excinfo:
            create_page(conn, str(batch["id"]), str(asset["id"]), page_no=1)
        assert excinfo.value.code == "INGEST_PAGE_DUPLICATE"
        page5 = create_page(conn, str(batch["id"]), str(asset["id"]), page_no=5)
        assert page5["page_no"] == 5
        auto = create_page(conn, str(batch["id"]), str(asset["id"]))
        assert auto["page_no"] == 6

        full = get_batch_detail(conn, str(batch["id"]))
        assert full is not None
        assert [page["page_no"] for page in full["pages"]] == [1, 2, 5, 6]

        # 列表：id 升序游标分页 + status/subject 过滤。
        second = create_batch(conn, {"title": "批次二", "subject": "math"}, "u_demo")
        third = create_batch(conn, {"title": "批次三", "subject": "math"}, "u_demo")
        listed, next_cursor, _total = list_batches(conn, limit=2)
        assert len(listed) == 2 and next_cursor == listed[-1]["id"]
        rest, end_cursor, _total = list_batches(conn, limit=2, cursor=next_cursor)
        assert len(rest) == 1 and end_cursor is None
        assert {listed[0]["id"], listed[1]["id"], rest[0]["id"]} == {
            batch["id"],
            second["id"],
            third["id"],
        }
        math_only, _, _total = list_batches(conn, subject="math")
        assert {row["id"] for row in math_only} == {second["id"], third["id"]}
        processing, _, _total = list_batches(conn, status="processing")
        assert [row["id"] for row in processing] == [batch["id"]]
        assert list_batches(conn, status="ready") == ([], None, 0)
        with pytest.raises(ValueError):
            list_batches(conn, limit=0)
    finally:
        conn.close()


def test_repository_items_create_update_and_errors(env: dict[str, Any]) -> None:
    """条目仓储：origin 决定初始状态、参数校验、page 归属校验、update 白名单与空补丁。"""
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        batch = create_batch(conn, {"title": "条目批次", "subject": "math"}, "u_demo")
        other_batch = create_batch(conn, {"title": "另一个批次", "subject": "math"}, "u_demo")
        sha = hashlib.sha256(b"item-page").hexdigest()
        asset, _ = create_asset(conn, sha256=sha, media_type="image/png", size_bytes=9)
        page = create_page(conn, str(batch["id"]), str(asset["id"]))

        with pytest.raises(NotFoundError) as excinfo:
            create_item(conn, "bat_missing", {})
        assert excinfo.value.code == "INGEST_BATCH_NOT_FOUND"
        with pytest.raises(NotFoundError) as excinfo:
            create_item(conn, str(batch["id"]), {}, page_id="pg_missing")
        assert excinfo.value.code == "INGEST_PAGE_NOT_FOUND"
        with pytest.raises(UnprocessableError) as excinfo:
            create_item(conn, str(other_batch["id"]), {}, page_id=str(page["id"]))
        assert excinfo.value.code == "VALIDATION_ERROR"  # 跨批次 page 不允许
        with pytest.raises(ValueError):
            create_item(conn, str(batch["id"]), {}, origin="robot")
        with pytest.raises(ValueError):
            create_item(conn, str(batch["id"]), {}, confidence=1.5)
        with pytest.raises(ValueError):
            create_item(conn, str(batch["id"]), {}, confidence=True)
        with pytest.raises(ValueError):
            create_item(conn, str(batch["id"]), {}, bbox=[1, 2, 3])  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            create_item(conn, str(batch["id"]), "not-a-mapping")  # type: ignore[arg-type]
        assert get_batch_detail(conn, str(batch["id"]))["items"] == []

        manual = create_item(conn, str(batch["id"]), {"answer": "草稿"}, origin="manual")
        assert ITEM_ID_RE.fullmatch(str(manual["id"]))
        assert manual["item_no"] == 1 and manual["origin"] == "manual"
        assert manual["status"] == "draft" and manual["payload"] == {"answer": "草稿"}
        assert manual["page_id"] is None and manual["bbox"] is None
        assert manual["confidence"] is None and manual["question_id"] is None
        assert manual["version"] == 1
        assert get_item(conn, str(manual["id"])) == manual
        assert get_item(conn, "itm_missing") is None

        recognized = create_item(
            conn,
            str(batch["id"]),
            {"subject": "math"},
            page_id=str(page["id"]),
            origin="recognized",
            bbox={"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.3},
            confidence=0.75,
        )
        assert recognized["item_no"] == 2 and recognized["origin"] == "recognized"
        assert recognized["status"] == "recognized"
        assert recognized["bbox"] == {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.3}
        assert recognized["confidence"] == 0.75 and recognized["page_id"] == page["id"]

        other_item = create_item(conn, str(other_batch["id"]), {})
        assert other_item["item_no"] == 1  # item_no 按批次独立编号

        detail = get_batch_detail(conn, str(batch["id"]))
        assert [item["item_no"] for item in detail["items"]] == [1, 2]
        assert detail["items"][0]["id"] == manual["id"]

        # update_item：白名单、空补丁、未知条目、合并与 None 删除。
        with pytest.raises(ValueError):
            update_item(conn, str(manual["id"]), {})
        with pytest.raises(ValueError):
            update_item(conn, str(manual["id"]), {"status": "submitted"})
        with pytest.raises(ValueError):
            update_item(conn, str(manual["id"]), {"id": "itm_x"})
        with pytest.raises(NotFoundError) as excinfo:
            update_item(conn, "itm_missing", {"answer": "x"})
        assert excinfo.value.code == "INGEST_ITEM_NOT_FOUND"

        updated = update_item(
            conn, str(manual["id"]), {"difficulty": "medium", "answer": None, "sources": ["s1"]}
        )
        assert updated["payload"] == {"difficulty": "medium", "sources": ["s1"]}
        assert updated["status"] == "edited" and updated["version"] == 2
        assert get_item(conn, str(manual["id"])) == updated

        # 仓储 submit_item：actor_id 为空 → 401；载荷不全 → 422 INGEST_PAYLOAD_INCOMPLETE。
        with pytest.raises(UnauthorizedError) as excinfo:
            submit_item(conn, str(manual["id"]), "  ")
        assert excinfo.value.code == "UNAUTHENTICATED"
        with pytest.raises(UnprocessableError) as excinfo:
            submit_item(conn, str(manual["id"]), "u_demo")
        assert excinfo.value.code == "INGEST_PAYLOAD_INCOMPLETE"
        assert "answer" in excinfo.value.details["fields"]
        assert "subject" in excinfo.value.details["fields"]
        with pytest.raises(NotFoundError) as excinfo:
            submit_item(conn, "itm_missing", "u_demo")
        assert excinfo.value.code == "INGEST_ITEM_NOT_FOUND"
        # 失败的提交不改条目。
        assert get_item(conn, str(manual["id"]))["status"] == "edited"
        assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 0
    finally:
        conn.close()


def test_repository_recognize_page_direct(env: dict[str, Any]) -> None:
    """recognize_page 仓储直调：未知页 404、成功写任务/条目、失败先落库再抛 500。"""
    settings: Settings = load_settings()
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        with pytest.raises(NotFoundError) as excinfo:
            recognize_page(conn, "pg_missing", settings)
        assert excinfo.value.code == "INGEST_PAGE_NOT_FOUND"

        data = b"direct-recognize-bytes"
        stored = ContentAddressedStore(settings.files_dir).put_bytes(data)
        asset, _ = create_asset(
            conn,
            sha256=str(stored["sha256"]),
            media_type="image/png",
            size_bytes=int(stored["size_bytes"]),
        )
        batch = create_batch(conn, {"title": "直调识别", "subject": "biology"}, "u_demo")
        page = create_page(conn, str(batch["id"]), str(asset["id"]))

        result = recognize_page(conn, str(page["id"]), settings)
        assert result["job_id"] != page["id"]
        assert JOB_ID_RE.fullmatch(str(result["job_id"]))
        assert result["page"]["status"] == "recognized"
        assert result["page"]["recognizer"] == "mock"
        assert result["page"]["version"] == 2
        assert len(result["items"]) == 1
        item = result["items"][0]
        assert item["origin"] == "recognized" and item["status"] == "recognized"
        assert item["payload"]["subject"] == "biology"
        assert item["payload"]["stem"]["text"] == MOCK_STEM_TEXT
        assert item["payload"]["answer"] == MOCK_ANSWER
        assert get_batch(conn, str(batch["id"]))["status"] == "ready"
        job = _query(env["db_path"], "SELECT * FROM jobs WHERE id = ?", (result["job_id"],))[0]
        assert job["status"] == "done" and job["type"] == "ingest.recognize"
        assert job["payload_ref"] == page["id"] and job["result_ref"] == f"ingest_page:{page['id']}"

        # 已识别页面再次识别 → 409，不新增任务/条目。
        with pytest.raises(ConflictError) as excinfo:
            recognize_page(conn, str(page["id"]), settings)
        assert excinfo.value.code == "INGEST_PAGE_NOT_RECOGNIZABLE"
        assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM jobs")[0]["n"] == 1
        assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_items")[0]["n"] == 1

        # blob 缺失：走失败路径（页面 failed、任务 failed），异常原文不落库。
        page2 = create_page(conn, str(batch["id"]), str(asset["id"]))
        ContentAddressedStore(settings.files_dir).blob_path(str(stored["sha256"])).unlink()
        with pytest.raises(AppError) as excinfo:
            recognize_page(conn, str(page2["id"]), settings)
        assert excinfo.value.code == "RECOGNITION_FAILED"
        assert excinfo.value.status_code == 500
        failed_page = get_page(conn, str(page2["id"]))
        assert failed_page["status"] == "failed" and failed_page["error"] == "Recognition failed"
        assert failed_page["version"] == 2
        failed_job = _query(
            env["db_path"], "SELECT * FROM jobs WHERE id = ?", (failed_page["job_id"],)
        )[0]
        assert failed_job["status"] == "failed" and failed_job["error"] == "Recognition failed"
        assert failed_job["result_ref"] is None and failed_job["finished_at"] is not None
        assert failed_job["attempts"] == 1
    finally:
        conn.close()


def test_repository_ingest_module_exports() -> None:
    """模块常量与列清单和迁移表结构一致（防止列名漂移）。"""
    assert ingest_repo.ASSET_COLUMNS == (
        "id",
        "sha256",
        "media_type",
        "size_bytes",
        "kind",
        "width",
        "height",
        "original_filename",
        "created_at",
    )
    assert len(ingest_repo.FIGURE_COLUMNS) == 17
    assert len(ingest_repo.BATCH_COLUMNS) == 10
    assert len(ingest_repo.PAGE_COLUMNS) == 11
    assert len(ingest_repo.ITEM_COLUMNS) == 13
    assert ingest_repo.RECOGNIZABLE_PAGE_STATUSES == frozenset({"uploaded", "failed"})
    assert ingest_repo.RECOGNIZE_JOB_TYPE == "ingest.recognize"
    assert [member.value for member in AssetKind] == ["original", "crop", "export", "other"]
    assert [member.value for member in BatchStatus] == [
        "open",
        "processing",
        "ready",
        "closed",
        "archived",
    ]
    assert [member.value for member in PageStatus] == [
        "uploaded",
        "queued",
        "recognizing",
        "recognized",
        "failed",
    ]
    assert [member.value for member in ItemOrigin] == ["recognized", "manual"]
    assert [member.value for member in ItemStatus] == [
        "draft",
        "recognized",
        "edited",
        "submitted",
        "discarded",
    ]


# ---------------------------------------------------------------------------
# D. 资产上传 / 读取 API
# ---------------------------------------------------------------------------


@pytest.fixture()
def admin_headers(env: dict[str, Any]) -> dict[str, str]:
    """默认 admin（``u_admin1``）的 Bearer 头。"""
    return _admin(env)


def test_upload_asset_created_then_deduplicated(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """raw body 上传：首次 201、重复 200 同一资产；SHA-256/字节/落盘路径一致。"""
    data = _SAMPLE_PAGE_A
    digest = hashlib.sha256(data).hexdigest()
    response = _upload(api, admin_headers, data, filename="题目 原图.png")
    assert response.status_code == 201, response.text
    asset = response.json()
    assert set(asset) == {
        "id",
        "sha256",
        "media_type",
        "size_bytes",
        "kind",
        "width",
        "height",
        "original_filename",
        "created_at",
    }
    assert ASSET_ID_RE.fullmatch(asset["id"])
    assert asset["sha256"] == digest and HASH_RE.fullmatch(asset["sha256"])
    assert asset["size_bytes"] == len(data)
    assert asset["media_type"] == "image/png"
    assert asset["kind"] == "original"
    assert asset["width"] is None and asset["height"] is None
    assert asset["original_filename"] == "题目 原图.png"
    assert UTC_ISO_RE.fullmatch(asset["created_at"])
    _assert_clean(response.text, env["tmp_path"], env["files_dir"])

    blob = env["files_dir"] / "sha256" / digest[:2] / digest
    assert blob.is_file() and blob.read_bytes() == data
    assert _files_under(env["files_dir"]) == [blob]
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 1

    again = _upload(api, admin_headers, data)
    assert again.status_code == 200, again.text
    assert again.json() == asset
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 1
    assert _files_under(env["files_dir"]) == [blob]

    other = _upload(api, admin_headers, _SAMPLE_PAGE_B, kind="crop")
    assert other.status_code == 201, other.text
    other_asset = other.json()
    assert other_asset["id"] != asset["id"] and other_asset["kind"] == "crop"
    assert other_asset["original_filename"] is None
    assert other_asset["sha256"] == hashlib.sha256(_SAMPLE_PAGE_B).hexdigest()
    assert len(_files_under(env["files_dir"])) == 2

    bad_kind = _upload(api, admin_headers, b"kind-check-bytes", kind="poster")
    _assert_error(bad_kind, 422, "VALIDATION_ERROR")
    assert len(_files_under(env["files_dir"])) == 2
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 2


@pytest.mark.parametrize(
    "media_type",
    [
        "text/plain",
        "application/json",
        "image/gif",
        "image/svg+xml",
        "application/octet-stream",
        "IMAGE/PNG-EXTRA",
    ],
)
def test_upload_asset_rejects_non_whitelisted_media_type(
    api: TestClient,
    env: dict[str, Any],
    admin_headers: dict[str, str],
    media_type: str,
) -> None:
    """Content-Type 不在白名单 → 415 UNSUPPORTED_MEDIA_TYPE，不落盘、不登记。"""
    response = _upload(api, admin_headers, b"not-allowed-bytes", media_type=media_type)
    error = _assert_error(response, 415, "UNSUPPORTED_MEDIA_TYPE")
    assert error["details"] == {}
    _assert_clean(response.text, env["tmp_path"], env["files_dir"])
    assert not env["files_dir"].exists()
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 0


def test_upload_asset_missing_content_type_and_allowed_variants(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """缺失 Content-Type → 415；白名单四种类型（含参数、大小写）→ 201 并归一化 media_type。"""
    missing = _upload(api, admin_headers, b"no-content-type", media_type=None)
    error = _assert_error(missing, 415, "UNSUPPORTED_MEDIA_TYPE")
    assert error["details"] == {}
    assert not env["files_dir"].exists()

    variants = [
        ("image/png", "image/png"),
        ("image/jpeg; charset=binary", "image/jpeg"),
        ("IMAGE/WEBP", "image/webp"),
        ("application/pdf", "application/pdf"),
    ]
    for index, (sent, normalized) in enumerate(variants):
        data = f"allowed-media-{index}".encode()
        response = _upload(api, admin_headers, data, media_type=sent)
        assert response.status_code == 201, (sent, response.text)
        assert response.json()["media_type"] == normalized
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == len(variants)


def test_upload_asset_empty_body_422(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """空 body → 422 EMPTY_UPLOAD，不落盘、不登记。"""
    response = _upload(api, admin_headers, b"")
    error = _assert_error(response, 422, "EMPTY_UPLOAD")
    assert error["details"] == {}
    assert not env["files_dir"].exists()
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 0


def test_upload_asset_oversize_413(
    env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    admin_headers: dict[str, str],
) -> None:
    """超过 max_upload_bytes → 413：声明长度先拒、chunked 按实际长度拒；恰好上限通过。"""
    from app.main import create_app

    monkeypatch.setenv("Q1_MAX_UPLOAD_BYTES", "16")
    with TestClient(create_app()) as limited:
        too_big = _upload(limited, admin_headers, b"x" * 17)
        error = _assert_error(too_big, 413, "PAYLOAD_TOO_LARGE")
        assert error["details"] == {}
        assert not env["files_dir"].exists()

        # 声明 Content-Length 超限但实际 body 很小：仍 413（先看声明，不读 body）。
        declared = limited.post(
            f"{API}/assets",
            content=b"x",
            headers={
                **admin_headers,
                "Content-Type": "image/png",
                "Content-Length": "9999",
            },
        )
        _assert_error(declared, 413, "PAYLOAD_TOO_LARGE")

        # 无 Content-Length（chunked）但实际超限：以实际长度为准 → 413。
        chunked = limited.post(
            f"{API}/assets",
            content=iter([b"a" * 10, b"b" * 7]),
            headers={**admin_headers, "Content-Type": "image/png"},
        )
        _assert_error(chunked, 413, "PAYLOAD_TOO_LARGE")
        assert not env["files_dir"].exists()
        assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 0

        # 空 body 在超限配置下仍是 422 EMPTY_UPLOAD。
        empty = _upload(limited, admin_headers, b"")
        _assert_error(empty, 422, "EMPTY_UPLOAD")

        # 恰好等于上限 → 201。
        exact = _upload(limited, admin_headers, b"y" * 16)
        assert exact.status_code == 201, exact.text
        assert exact.json()["size_bytes"] == 16
        assert len(_files_under(env["files_dir"])) == 1


def test_upload_filename_sanitized_and_never_used_as_path(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """filename 只记录 basename（截断 200 字符、去控制字符），不参与路径、不落盘为文件。"""
    long_name = "x" * 250 + ".png"
    cases: list[tuple[str, str | None]] = [
        ("../../evil/../photo.png", "photo.png"),
        ("C:\\Users\\demo\\secret\\page 1.jpg", "page 1.jpg"),
        ("..\\..\\win.png", "win.png"),
        ("..", None),
        (".", None),
        ("a/b/", None),
        ("dir/", None),
        (long_name, long_name[:200]),
        ("bad\x07name.png", "badname.png"),
        ("  spaced name.png  ", "spaced name.png"),
    ]
    expected_blobs = 0
    for index, (raw_name, expected) in enumerate(cases):
        data = f"filename-case-{index}".encode()
        response = _upload(api, admin_headers, data, filename=raw_name)
        assert response.status_code == 201, (raw_name, response.text)
        assert response.json()["original_filename"] == expected, raw_name
        expected_blobs += 1
    files = _files_under(env["files_dir"])
    assert len(files) == expected_blobs
    for path in files:
        assert path.parent.name == path.name[:2] and HASH_RE.fullmatch(path.name)
    assert list(env["tmp_path"].rglob("photo.png")) == []
    assert list(env["tmp_path"].rglob("win.png")) == []
    assert list(env["tmp_path"].rglob("evil")) == []
    assert list(env["tmp_path"].rglob("secret")) == []
    assert list(env["tmp_path"].rglob("page 1.jpg")) == []
    assert list(env["tmp_path"].rglob("badname.png")) == []
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == expected_blobs


def test_get_asset_and_content_roundtrip(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """GET 资产元数据与原始字节（公开）；字节、Content-Type、长度一致；404 语义。"""
    data = _SAMPLE_PDF
    asset = _new_asset(api, admin_headers, data, media_type="application/pdf")
    fetched = api.get(f"{API}/assets/{asset['id']}")
    assert fetched.status_code == 200 and fetched.json() == asset

    content = api.get(f"{API}/assets/{asset['id']}/content")
    assert content.status_code == 200
    assert content.content == data
    assert content.headers["content-type"].split(";")[0].strip() == "application/pdf"
    assert int(content.headers["content-length"]) == len(data)

    missing = api.get(f"{API}/assets/ast_missing")
    error = _assert_error(missing, 404, "ASSET_NOT_FOUND")
    assert error["details"] == {}
    missing_content = api.get(f"{API}/assets/ast_missing/content")
    _assert_error(missing_content, 404, "ASSET_NOT_FOUND")
    _assert_clean(missing.text, env["tmp_path"], env["files_dir"])


def test_asset_content_corrupted_returns_500(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """blob 被篡改或缺失 → 500 ASSET_CORRUPTED（统一格式，不泄露路径）；元数据仍可读。"""
    tampered = _new_asset(api, admin_headers, b"tampered-asset-original")
    tampered_digest = tampered["sha256"]
    blob = env["files_dir"] / "sha256" / tampered_digest[:2] / tampered_digest
    blob.write_bytes(b"tampered-asset-original-X")  # 同长度不同内容
    response = api.get(f"{API}/assets/{tampered['id']}/content")
    error = _assert_error(response, 500, "ASSET_CORRUPTED")
    assert error["details"] == {}
    _assert_clean(
        response.text,
        env["tmp_path"],
        env["files_dir"],
        tampered_digest,
        "tampered-asset-original",
    )
    assert api.get(f"{API}/assets/{tampered['id']}").status_code == 200

    deleted = _new_asset(api, admin_headers, b"deleted-asset-original")
    deleted_digest = deleted["sha256"]
    (env["files_dir"] / "sha256" / deleted_digest[:2] / deleted_digest).unlink()
    missing = api.get(f"{API}/assets/{deleted['id']}/content")
    _assert_error(missing, 500, "ASSET_CORRUPTED")
    _assert_clean(missing.text, env["tmp_path"], env["files_dir"], deleted_digest)


def test_figure_get_and_content_url(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """GET /figures/{id} 返回 FigureOut（含 content_url）；404 FIGURE_NOT_FOUND。"""
    data = _SAMPLE_PAGE_B
    asset = _new_asset(api, admin_headers, data)
    conn = connect(env["db_path"])
    try:
        figure = create_figure(
            conn,
            {
                "id": "fig_api_demo",
                "asset_id": asset["id"],
                "book_id": "book_demo",
                "pdf_page": 2,
                "printed_page": "8",
                "label": "图2",
                "caption": "自建示例图",
                "kind": "diagram",
                "description_md": "示例",
                "image_type": "image/png",
                "image_bytes": len(data),
                "image_px": "8x8",
                "original_bbox_px": [0, 0, 8, 8],
                "question_refs": ["q_demo"],
                "source_refs": ["src_demo"],
                "status": "draft",
            },
        )
    finally:
        conn.close()
    response = api.get(f"{API}/figures/fig_api_demo")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == "fig_api_demo" and body["asset_id"] == asset["id"]
    assert body["content_url"] == f"/api/v1/assets/{asset['id']}/content"
    assert body["book_id"] == "book_demo" and body["pdf_page"] == 2
    assert body["label"] == "图2" and body["caption"] == "自建示例图"
    assert body["original_bbox_px"] == [0, 0, 8, 8]
    assert body["question_refs"] == ["q_demo"] and body["source_refs"] == ["src_demo"]
    assert body["created_at"] == figure["created_at"]
    content = api.get(body["content_url"])
    assert content.status_code == 200 and content.content == data

    missing = api.get(f"{API}/figures/fig_missing")
    error = _assert_error(missing, 404, "FIGURE_NOT_FOUND")
    assert error["details"] == {}
    _assert_clean(missing.text, env["tmp_path"], env["files_dir"])


# ---------------------------------------------------------------------------
# E. 鉴权：写路由需 Bearer，读路由公开
# ---------------------------------------------------------------------------


def test_write_routes_require_bearer_and_reads_are_public(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """所有写路由缺/坏/伪造 Bearer → 401 UNAUTHENTICATED 且无副作用；读路由公开。"""
    asset = _new_asset(api, admin_headers, b"auth-demo-bytes")
    batch = _new_batch(api, admin_headers, title="鉴权批次")
    page = _new_page(api, admin_headers, batch["id"], asset["id"])
    item = _new_item(api, admin_headers, batch["id"])

    write_calls: list[tuple[str, str, dict[str, Any]]] = [
        (
            "POST",
            f"{API}/assets",
            {"content": b"unauthorized-upload", "headers": {"Content-Type": "image/png"}},
        ),
        (
            "POST",
            f"{API}/ingest/batches",
            {"json": {"title": "未授权批次", "subject": "math"}},
        ),
        (
            "POST",
            f"{API}/ingest/batches/{batch['id']}/pages",
            {"json": {"asset_id": asset["id"]}},
        ),
        ("POST", f"{API}/ingest/pages/{page['id']}/recognize", {}),
        (
            "POST",
            f"{API}/ingest/batches/{batch['id']}/items",
            {"json": {"payload": {"answer": "未授权"}}},
        ),
        (
            "PATCH",
            f"{API}/ingest/items/{item['id']}",
            {"json": {"answer": "未授权修改"}},
        ),
        ("POST", f"{API}/ingest/items/{item['id']}/submit", {}),
    ]
    bad_auth_variants: list[dict[str, str]] = [
        {},
        {"Authorization": "Token abc"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer forged-token-xyz"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
    ]
    for variant in bad_auth_variants:
        for method, url, kwargs in write_calls:
            request_headers = {**kwargs.get("headers", {}), **variant}
            call_kwargs: dict[str, Any] = {
                key: value for key, value in kwargs.items() if key != "headers"
            }
            response = api.request(method, url, headers=request_headers, **call_kwargs)
            error = _assert_error(response, 401, "UNAUTHENTICATED")
            assert error["details"] == {}
            _assert_clean(
                response.text, "Token abc", "forged-token-xyz", "dXNlcjpwYXNz", env["tmp_path"]
            )

    # 所有未授权写请求均无副作用。
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_batches")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_pages")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_items")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM jobs")[0]["n"] == 0
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 0
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM audit_logs")[0]["n"] == 0
    assert (
        _query(env["db_path"], "SELECT status FROM ingest_pages WHERE id = ?", (page["id"],))[0][
            "status"
        ]
        == "uploaded"
    )
    assert (
        _query(env["db_path"], "SELECT status FROM ingest_items WHERE id = ?", (item["id"],))[0][
            "status"
        ]
        == "draft"
    )
    assert _files_under(env["files_dir"]) == [
        env["files_dir"] / "sha256" / asset["sha256"][:2] / asset["sha256"]
    ]

    # 读路由公开：不带 Authorization 与带无效 Authorization 都 200。
    read_urls = [
        f"{API}/assets/{asset['id']}",
        f"{API}/assets/{asset['id']}/content",
        f"{API}/ingest/batches",
        f"{API}/ingest/batches/{batch['id']}",
        f"{API}/ingest/pages/{page['id']}",
        f"{API}/ingest/items/{item['id']}",
    ]
    for url in read_urls:
        assert api.get(url).status_code == 200, url
        assert api.get(url, headers={"Authorization": "Bearer nope"}).status_code == 200, url


# ---------------------------------------------------------------------------
# F. 批次 / 页面 / 手动条目 API
# ---------------------------------------------------------------------------


def test_batch_create_get_list_filters_and_cursor(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """POST/GET 批次：201 字段、422 校验、列表过滤与 id 升序游标分页、404。"""
    first = _new_batch(
        api, admin_headers, title="数学批次一", subject="math", source_id="src_demo", note="自建"
    )
    assert set(first) == {
        "id",
        "title",
        "subject",
        "source_id",
        "note",
        "status",
        "created_by",
        "created_at",
        "updated_at",
        "version",
    }
    assert BATCH_ID_RE.fullmatch(first["id"])
    assert first["title"] == "数学批次一" and first["subject"] == "math"
    assert first["source_id"] == "src_demo" and first["note"] == "自建"
    assert first["status"] == "open" and first["created_by"] == "u_admin1"
    assert first["version"] == 1
    assert first["created_at"] == first["updated_at"]
    assert UTC_ISO_RE.fullmatch(first["created_at"])
    second = _new_batch(api, admin_headers, title="物理批次", subject="physics")
    third = _new_batch(api, admin_headers, title="数学批次二", subject="math")
    assert second["source_id"] is None and second["note"] is None

    for bad_body in (
        {"subject": "math"},
        {"title": "", "subject": "math"},
        {"title": "x" * 201, "subject": "math"},
        {"title": "缺学科"},
        {"title": "坏学科", "subject": "astronomy"},
        {"title": "多字段", "subject": "math", "status": "ready"},
        {"title": "多字段", "subject": "math", "unknown": 1},
    ):
        response = api.post(f"{API}/ingest/batches", json=bad_body, headers=admin_headers)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}

    listed = api.get(f"{API}/ingest/batches")
    assert listed.status_code == 200
    body = listed.json()
    assert set(body) == {"items", "next_cursor", "total"}
    ids = [row["id"] for row in body["items"]]
    assert ids == sorted(ids) and set(ids) == {first["id"], second["id"], third["id"]}
    assert body["next_cursor"] is None

    page_one = api.get(f"{API}/ingest/batches", params={"limit": 2}).json()
    assert len(page_one["items"]) == 2
    assert page_one["next_cursor"] == page_one["items"][-1]["id"]
    page_two = api.get(
        f"{API}/ingest/batches", params={"limit": 2, "cursor": page_one["next_cursor"]}
    ).json()
    assert len(page_two["items"]) == 1 and page_two["next_cursor"] is None
    assert {row["id"] for row in page_one["items"] + page_two["items"]} == set(ids)

    math_rows = api.get(f"{API}/ingest/batches", params={"subject": "math"}).json()["items"]
    assert {row["id"] for row in math_rows} == {first["id"], third["id"]}
    open_rows = api.get(f"{API}/ingest/batches", params={"status": "open"}).json()["items"]
    assert len(open_rows) == 3
    assert api.get(f"{API}/ingest/batches", params={"status": "ready"}).json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    combined = api.get(
        f"{API}/ingest/batches", params={"subject": "physics", "status": "open"}
    ).json()["items"]
    assert [row["id"] for row in combined] == [second["id"]]
    for bad_params in (
        {"status": "bogus"},
        {"subject": "astronomy"},
        {"limit": 0},
        {"limit": 201},
    ):
        response = api.get(f"{API}/ingest/batches", params=bad_params)
        _assert_error(response, 422, "VALIDATION_ERROR")

    detail = api.get(f"{API}/ingest/batches/{first['id']}")
    assert detail.status_code == 200
    assert detail.json()["pages"] == [] and detail.json()["items"] == []
    assert detail.json()["id"] == first["id"]
    missing = api.get(f"{API}/ingest/batches/bat_missing")
    error = _assert_error(missing, 404, "INGEST_BATCH_NOT_FOUND")
    assert error["details"] == {}
    _assert_clean(missing.text, env["tmp_path"], env["files_dir"])


def test_pages_create_auto_number_duplicate_and_batch_status(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """页面：自动编号、显式编号、重复 409、缺资产/缺批次 404、批次 open→processing。"""
    asset_a = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    asset_b = _new_asset(api, admin_headers, _SAMPLE_PAGE_B)
    batch = _new_batch(api, admin_headers, title="页面批次")

    first = _new_page(api, admin_headers, batch["id"], asset_a["id"])
    assert set(first) == {
        "id",
        "batch_id",
        "asset_id",
        "page_no",
        "status",
        "recognizer",
        "job_id",
        "error",
        "created_at",
        "updated_at",
        "version",
    }
    assert PAGE_ID_RE.fullmatch(first["id"])
    assert first["batch_id"] == batch["id"] and first["asset_id"] == asset_a["id"]
    assert first["page_no"] == 1 and first["status"] == "uploaded"
    assert first["recognizer"] is None and first["job_id"] is None and first["error"] is None
    assert first["version"] == 1 and first["created_at"] == first["updated_at"]
    after_first = api.get(f"{API}/ingest/batches/{batch['id']}").json()
    assert after_first["status"] == "processing" and after_first["version"] == 2

    second = _new_page(api, admin_headers, batch["id"], asset_b["id"])
    assert second["page_no"] == 2
    assert api.get(f"{API}/ingest/batches/{batch['id']}").json()["version"] == 2
    fifth = _new_page(api, admin_headers, batch["id"], asset_a["id"], page_no=5)
    assert fifth["page_no"] == 5
    auto_next = _new_page(api, admin_headers, batch["id"], asset_a["id"])
    assert auto_next["page_no"] == 6

    duplicate = api.post(
        f"{API}/ingest/batches/{batch['id']}/pages",
        json={"asset_id": asset_a["id"], "page_no": 1},
        headers=admin_headers,
    )
    error = _assert_error(duplicate, 409, "INGEST_PAGE_DUPLICATE")
    assert error["details"] == {}
    missing_asset = api.post(
        f"{API}/ingest/batches/{batch['id']}/pages",
        json={"asset_id": "ast_missing"},
        headers=admin_headers,
    )
    _assert_error(missing_asset, 404, "ASSET_NOT_FOUND")
    missing_batch = api.post(
        f"{API}/ingest/batches/bat_missing/pages",
        json={"asset_id": asset_a["id"]},
        headers=admin_headers,
    )
    _assert_error(missing_batch, 404, "INGEST_BATCH_NOT_FOUND")
    for bad_body in (
        {"asset_id": ""},
        {"asset_id": asset_a["id"], "page_no": 0},
        {"asset_id": asset_a["id"], "page_no": -1},
        {"asset_id": asset_a["id"], "page_no": "abc"},
        {"asset_id": asset_a["id"], "page_no": 1.5},
        {"asset_id": asset_a["id"], "extra": 1},
        {},
    ):
        response = api.post(
            f"{API}/ingest/batches/{batch['id']}/pages", json=bad_body, headers=admin_headers
        )
        _assert_error(response, 422, "VALIDATION_ERROR")

    detail = api.get(f"{API}/ingest/batches/{batch['id']}").json()
    assert [page["page_no"] for page in detail["pages"]] == [1, 2, 5, 6]
    assert [page["id"] for page in detail["pages"]] == [
        first["id"],
        second["id"],
        fifth["id"],
        auto_next["id"],
    ]

    fetched = api.get(f"{API}/ingest/pages/{first['id']}")
    assert fetched.status_code == 200 and fetched.json() == first
    missing_page = api.get(f"{API}/ingest/pages/pg_missing")
    error = _assert_error(missing_page, 404, "INGEST_PAGE_NOT_FOUND")
    assert error["details"] == {}
    _assert_clean(missing_page.text, env["tmp_path"], env["files_dir"])


def test_manual_items_and_batch_detail_ordering(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """手动录入草稿：空 payload 可建、item_no 自增、批次 processing、详情按 item_no 升序。"""
    batch = _new_batch(api, admin_headers, title="手动录入批次")
    first = _new_item(api, admin_headers, batch["id"])
    assert set(first) == {
        "id",
        "batch_id",
        "page_id",
        "item_no",
        "origin",
        "status",
        "payload",
        "bbox",
        "confidence",
        "question_id",
        "created_at",
        "updated_at",
        "version",
    }
    assert ITEM_ID_RE.fullmatch(first["id"])
    assert first["batch_id"] == batch["id"] and first["page_id"] is None
    assert first["item_no"] == 1 and first["origin"] == "manual" and first["status"] == "draft"
    assert first["payload"] == {} and first["bbox"] is None and first["confidence"] is None
    assert first["question_id"] is None and first["version"] == 1
    assert first["created_at"] == first["updated_at"]
    assert UTC_ISO_RE.fullmatch(first["created_at"])
    after_first = api.get(f"{API}/ingest/batches/{batch['id']}").json()
    assert after_first["status"] == "processing" and after_first["version"] == 2

    empty_json = api.post(
        f"{API}/ingest/batches/{batch['id']}/items", json={}, headers=admin_headers
    )
    assert empty_json.status_code == 201 and empty_json.json()["item_no"] == 2
    assert empty_json.json()["payload"] == {}
    with_payload = _new_item(
        api, admin_headers, batch["id"], {"answer": "草稿答案", "difficulty": "medium"}
    )
    assert with_payload["item_no"] == 3
    assert with_payload["payload"] == {"answer": "草稿答案", "difficulty": "medium"}
    assert with_payload["status"] == "draft"
    assert api.get(f"{API}/ingest/batches/{batch['id']}").json()["version"] == 2

    missing_batch = api.post(
        f"{API}/ingest/batches/bat_missing/items", json={"payload": {}}, headers=admin_headers
    )
    _assert_error(missing_batch, 404, "INGEST_BATCH_NOT_FOUND")
    for bad_body in (
        {"payload": []},
        {"payload": "text"},
        {"payload": 5},
        {"payload": {}, "extra": 1},
        {"unknown": 1},
    ):
        response = api.post(
            f"{API}/ingest/batches/{batch['id']}/items", json=bad_body, headers=admin_headers
        )
        _assert_error(response, 422, "VALIDATION_ERROR")

    detail = api.get(f"{API}/ingest/batches/{batch['id']}").json()
    assert detail["pages"] == []
    assert [item["item_no"] for item in detail["items"]] == [1, 2, 3]
    assert [item["id"] for item in detail["items"]] == [
        first["id"],
        empty_json.json()["id"],
        with_payload["id"],
    ]

    fetched = api.get(f"{API}/ingest/items/{first['id']}")
    assert fetched.status_code == 200 and fetched.json() == first
    missing_item = api.get(f"{API}/ingest/items/itm_missing")
    error = _assert_error(missing_item, 404, "INGEST_ITEM_NOT_FOUND")
    assert error["details"] == {}
    _assert_clean(missing_item.text, env["tmp_path"], env["files_dir"])


# ---------------------------------------------------------------------------
# G. 识别（mock 成功 / 未知识别器 / 失败落库后重试 / 常驻 worker handler）
# ---------------------------------------------------------------------------


def test_recognize_page_mock_success_and_job_record(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """mock 识别：1 条 recognized 条目、页面 recognized、job done、批次 ready；重复识别 409。"""
    asset = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    batch = _new_batch(api, admin_headers, title="识别批次", subject="physics")
    page = _new_page(api, admin_headers, batch["id"], asset["id"])

    response = api.post(f"{API}/ingest/pages/{page['id']}/recognize", headers=admin_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"page", "job_id", "items"}
    job_id = body["job_id"]
    assert JOB_ID_RE.fullmatch(job_id)
    recognized = body["page"]
    assert recognized["id"] == page["id"] and recognized["status"] == "recognized"
    assert recognized["recognizer"] == "mock" and recognized["job_id"] == job_id
    assert recognized["error"] is None and recognized["version"] == 2
    assert recognized["created_at"] == page["created_at"]
    assert UTC_ISO_RE.fullmatch(recognized["updated_at"])

    assert len(body["items"]) == 1
    item = body["items"][0]
    assert ITEM_ID_RE.fullmatch(item["id"])
    assert item["batch_id"] == batch["id"] and item["page_id"] == page["id"]
    assert item["item_no"] == 1 and item["origin"] == "recognized"
    assert item["status"] == "recognized" and item["question_id"] is None
    assert item["payload"] == {
        "subject": "physics",
        "question_form": "solution",
        "stem": {"text": MOCK_STEM_TEXT, "latex": [], "figure_refs": []},
        "answer": MOCK_ANSWER,
        "difficulty": "basic",
    }
    assert item["bbox"] is None and item["confidence"] == 0.0 and item["version"] == 1
    assert item["created_at"] == item["updated_at"] and UTC_ISO_RE.fullmatch(item["created_at"])

    jobs = _query(env["db_path"], "SELECT * FROM jobs")
    assert len(jobs) == 1
    job = jobs[0]
    assert job["id"] == job_id and job["type"] == "ingest.recognize"
    assert job["status"] == "done" and job["attempts"] == 1
    assert job["payload_ref"] == page["id"]
    assert job["result_ref"] == f"ingest_page:{page['id']}"
    assert job["error"] is None and job["tokens"] == 0
    assert job["model"] is None and job["prompt_version"] is None and job["idempotency_key"] is None
    for column in ("created_at", "started_at", "finished_at", "updated_at"):
        assert UTC_ISO_RE.fullmatch(str(job[column])), column
    assert job["started_at"] == job["finished_at"] == job["created_at"] == job["updated_at"]

    assert api.get(f"{API}/ingest/pages/{page['id']}").json() == recognized
    assert api.get(f"{API}/ingest/items/{item['id']}").json() == item
    detail = api.get(f"{API}/ingest/batches/{batch['id']}").json()
    assert detail["status"] == "ready" and detail["version"] == 3
    assert [entry["id"] for entry in detail["pages"]] == [page["id"]]
    assert [entry["id"] for entry in detail["items"]] == [item["id"]]

    again = api.post(f"{API}/ingest/pages/{page['id']}/recognize", headers=admin_headers)
    error = _assert_error(again, 409, "INGEST_PAGE_NOT_RECOGNIZABLE")
    assert error["details"] == {}
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM jobs")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_items")[0]["n"] == 1
    assert api.get(f"{API}/ingest/pages/{page['id']}").json()["version"] == 2


def test_recognize_unknown_recognizer_and_body_validation(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """未知/空识别器 422 UNKNOWN_RECOGNIZER（页面不变）；畸形 body 422 VALIDATION_ERROR。"""
    asset = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    batch = _new_batch(api, admin_headers, title="未知识别器批次")
    page = _new_page(api, admin_headers, batch["id"], asset["id"])

    for body in (
        {"recognizer": "does-not-exist"},
        {"recognizer": ""},
        {"recognizer": "MOCK"},
        {"recognizer": " mock"},
    ):
        response = api.post(
            f"{API}/ingest/pages/{page['id']}/recognize", json=body, headers=admin_headers
        )
        error = _assert_error(response, 422, "UNKNOWN_RECOGNIZER")
        assert error["details"] == {}
        _assert_clean(response.text, "does-not-exist", env["tmp_path"], env["files_dir"])
    assert api.get(f"{API}/ingest/pages/{page['id']}").json() == page
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM jobs")[0]["n"] == 0
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_items")[0]["n"] == 0

    for bad_body in (
        {"recognizer": "mock", "extra": 1},
        {"unknown": 1},
        {"recognizer": 5},
        {"recognizer": ["mock"]},
    ):
        response = api.post(
            f"{API}/ingest/pages/{page['id']}/recognize", json=bad_body, headers=admin_headers
        )
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}
    assert api.get(f"{API}/ingest/pages/{page['id']}").json() == page

    missing = api.post(f"{API}/ingest/pages/pg_missing/recognize", headers=admin_headers)
    error = _assert_error(missing, 404, "INGEST_PAGE_NOT_FOUND")
    assert error["details"] == {}

    ok = api.post(
        f"{API}/ingest/pages/{page['id']}/recognize",
        json={"recognizer": "mock"},
        headers=admin_headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["page"]["status"] == "recognized"


class _ExplodingRecognizer:
    """测试用识别器：抛含敏感原文的异常（不得出现在响应/落库文本中）。"""

    name = "exploding"

    def recognize(
        self, page: dict[str, object], asset_bytes: bytes, context: dict[str, object]
    ) -> RecognitionResult:
        raise RuntimeError("boom at C:\\internal\\secret token=abc123")


class _MalformedRecognizer:
    """测试用识别器：返回不符合 RecognitionResult 约定的畸形结果。"""

    name = "malformed"

    def recognize(
        self, page: dict[str, object], asset_bytes: bytes, context: dict[str, object]
    ) -> object:
        return {"items": "not-a-result"}


def test_recognize_failure_persists_failed_state_then_retry_succeeds(
    api: TestClient,
    env: dict[str, Any],
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """识别器异常 → 500 RECOGNITION_FAILED；页面/任务 failed 先落库且不泄露原文；可重试。"""
    monkeypatch.setitem(RECOGNIZERS, "exploding", _ExplodingRecognizer)
    monkeypatch.setitem(RECOGNIZERS, "malformed", _MalformedRecognizer)
    asset = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    batch = _new_batch(api, admin_headers, title="失败识别批次", subject="biology")
    page = _new_page(api, admin_headers, batch["id"], asset["id"])

    response = api.post(
        f"{API}/ingest/pages/{page['id']}/recognize",
        json={"recognizer": "exploding"},
        headers=admin_headers,
    )
    error = _assert_error(response, 500, "RECOGNITION_FAILED")
    assert error["message"] == "Recognition failed" and error["details"] == {}
    _assert_clean(
        response.text,
        "boom",
        "secret",
        "abc123",
        "RuntimeError",
        env["tmp_path"],
        env["files_dir"],
    )
    failed_page = api.get(f"{API}/ingest/pages/{page['id']}").json()
    assert failed_page["status"] == "failed" and failed_page["error"] == "Recognition failed"
    assert failed_page["recognizer"] == "exploding" and failed_page["version"] == 2
    assert JOB_ID_RE.fullmatch(failed_page["job_id"])
    job = _query(env["db_path"], "SELECT * FROM jobs WHERE id = ?", (failed_page["job_id"],))[0]
    assert job["status"] == "failed" and job["error"] == "Recognition failed"
    assert job["type"] == "ingest.recognize" and job["attempts"] == 1
    assert job["payload_ref"] == page["id"] and job["result_ref"] is None and job["tokens"] == 0
    assert UTC_ISO_RE.fullmatch(str(job["finished_at"]))
    assert job["finished_at"] == job["started_at"] == job["created_at"] == job["updated_at"]
    assert "secret" not in str(job["error"]) and "abc123" not in str(job["error"])
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_items")[0]["n"] == 0
    assert api.get(f"{API}/ingest/batches/{batch['id']}").json()["status"] == "processing"

    # failed 页可再次识别（显式 mock）→ recognized，version 3，error 清空，新增 done 任务。
    retry = api.post(
        f"{API}/ingest/pages/{page['id']}/recognize",
        json={"recognizer": "mock"},
        headers=admin_headers,
    )
    assert retry.status_code == 200, retry.text
    retried = retry.json()
    assert retried["page"]["status"] == "recognized" and retried["page"]["version"] == 3
    assert retried["page"]["error"] is None and retried["page"]["recognizer"] == "mock"
    assert len(retried["items"]) == 1
    assert retried["items"][0]["status"] == "recognized"
    jobs = _query(env["db_path"], "SELECT status FROM jobs")
    assert sorted(str(row["status"]) for row in jobs) == ["done", "failed"]
    assert api.get(f"{API}/ingest/batches/{batch['id']}").json()["status"] == "ready"

    # 畸形返回值同样走失败路径。
    page2 = _new_page(api, admin_headers, batch["id"], asset["id"])
    bad = api.post(
        f"{API}/ingest/pages/{page2['id']}/recognize",
        json={"recognizer": "malformed"},
        headers=admin_headers,
    )
    error = _assert_error(bad, 500, "RECOGNITION_FAILED")
    assert error["details"] == {}
    failed2 = api.get(f"{API}/ingest/pages/{page2['id']}").json()
    assert failed2["status"] == "failed" and failed2["error"] == "Recognition failed"
    assert failed2["version"] == 2 and failed2["recognizer"] == "malformed"
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_items")[0]["n"] == 1


def test_make_ingest_handlers_returns_job_result_and_works_with_worker(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """make_ingest_handlers 的 handler 返回 JobResult；可被 JobWorker 认领并完成外部任务。"""
    settings = load_settings()
    asset = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    batch = _new_batch(api, admin_headers, title="常驻 worker 批次", subject="chemistry")
    page1 = _new_page(api, admin_headers, batch["id"], asset["id"])
    page2 = _new_page(api, admin_headers, batch["id"], asset["id"])

    handlers = make_ingest_handlers(settings)
    assert set(handlers) == {"ingest.recognize"}
    handler = handlers["ingest.recognize"]
    conn = connect(env["db_path"])
    try:
        ctx = JobContext(
            job_id="job_external_1",
            type="ingest.recognize",
            attempt=1,
            payload_ref=page1["id"],
            conn=conn,
        )
        result = handler(ctx)
        assert isinstance(result, JobResult)
        assert result.result_ref == f"ingest_page:{page1['id']}" and result.tokens == 0
        assert get_page(conn, page1["id"])["status"] == "recognized"
        with pytest.raises(ValueError):
            handler(
                JobContext(
                    job_id="job_external_bad",
                    type="ingest.recognize",
                    attempt=1,
                    payload_ref=None,
                    conn=conn,
                )
            )
    finally:
        conn.close()

    conn = connect(env["db_path"])
    try:
        job, created = jobs_repo.create_job(
            conn,
            {
                "type": "ingest.recognize",
                "payload_ref": page2["id"],
                "idempotency_key": "worker-ingest-1",
            },
        )
        assert created is True and job["status"] == "queued"
        job_id = str(job["id"])
    finally:
        conn.close()

    worker = JobWorker(env["db_path"], handlers)
    finished = asyncio.run(worker.run_once())
    assert finished is not None and finished["id"] == job_id
    assert finished["status"] == "done" and finished["attempts"] == 1
    assert finished["result_ref"] == f"ingest_page:{page2['id']}" and finished["tokens"] == 0
    assert finished["error"] is None

    conn = connect(env["db_path"])
    try:
        assert get_page(conn, page2["id"])["status"] == "recognized"
        assert get_batch(conn, batch["id"])["status"] == "ready"
        assert get_batch_detail(conn, batch["id"])["items"][1]["status"] == "recognized"
    finally:
        conn.close()
    done_rows = _query(
        env["db_path"],
        "SELECT * FROM jobs WHERE type = 'ingest.recognize' AND status = 'done'",
    )
    # page1 内部 1 条 + page2 内部 1 条 + worker 完成的外部任务 1 条。
    assert len(done_rows) == 3
    internal_rows = [row for row in done_rows if row["id"] != job_id]
    assert len(internal_rows) == 2
    assert {row["payload_ref"] for row in internal_rows} == {page1["id"], page2["id"]}
    assert {row["result_ref"] for row in internal_rows} == {
        f"ingest_page:{page1['id']}",
        f"ingest_page:{page2['id']}",
    }


# ---------------------------------------------------------------------------
# H. 人工校对 / 打标（PATCH /ingest/items/{id}）
# ---------------------------------------------------------------------------


def test_patch_item_merge_status_version_and_clear(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """PATCH 合并顶层字段、status→edited、version+1；可空字段显式 null 删除键；其余字段保留。"""
    batch = _new_batch(api, admin_headers, title="校对批次")
    item = _new_item(api, admin_headers, batch["id"])
    first = _patch_item(api, admin_headers, item["id"], {"answer": "答案A"})
    assert first.status_code == 200, first.text
    edited = first.json()
    assert edited["payload"] == {"answer": "答案A"}
    assert edited["status"] == "edited" and edited["version"] == 2
    assert edited["updated_at"] >= item["created_at"]
    assert edited["origin"] == "manual" and edited["question_id"] is None
    assert edited["created_at"] == item["created_at"]
    assert api.get(f"{API}/ingest/items/{item['id']}").json() == edited

    second = _patch_item(
        api,
        admin_headers,
        item["id"],
        {"difficulty": "medium", "knowledge_points": ["kp_1", "kp_2"], "sources": ["src_1"]},
    ).json()
    assert second["payload"] == {
        "answer": "答案A",
        "difficulty": "medium",
        "knowledge_points": ["kp_1", "kp_2"],
        "sources": ["src_1"],
    }
    assert second["version"] == 3 and second["status"] == "edited"

    rich: dict[str, object] = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": "已知 x=2，求 x+3。", "latex": ["x=2"], "figure_refs": ["fig_demo"]},
        "options": [{"key": "A", "content": "5"}, {"key": "B", "content": "6"}],
        "answer": "5",
        "analysis": {
            "steps": [{"index": 1, "content": "代入计算", "basis": None}],
            "note": None,
        },
        "rubric": {"rubric_id": None, "total_points": None, "scoring_points": []},
        "question_types": ["计算题"],
        "thinking_methods": ["代入"],
        "literacies": ["运算"],
        "variation": {"parent_id": None, "variation_type": "original", "change_note": "原题"},
        "ai_info": {
            "generated": False,
            "model": None,
            "prompt_version": None,
            "generated_at": None,
            "validated": None,
            "notes": None,
        },
        "ownership": "local",
        "owner_account_id": "acc_demo",
        "original_image_refs": ["img_demo"],
    }
    third = _patch_item(api, admin_headers, item["id"], rich)
    assert third.status_code == 200, third.text
    payload = third.json()["payload"]
    for key, value in rich.items():
        assert payload[key] == value, key
    assert payload["knowledge_points"] == ["kp_1", "kp_2"]  # 之前字段保留
    assert third.json()["version"] == 4

    cleared = _patch_item(
        api,
        admin_headers,
        item["id"],
        {"variation": None, "owner_account_id": None, "answer": "6"},
    )
    assert cleared.status_code == 200, cleared.text
    cleared_payload = cleared.json()["payload"]
    assert "variation" not in cleared_payload and "owner_account_id" not in cleared_payload
    assert cleared_payload["answer"] == "6"
    assert cleared_payload["stem"] == rich["stem"]
    assert cleared_payload["ai_info"] == rich["ai_info"]
    assert cleared_payload["options"] == rich["options"]
    assert cleared.json()["version"] == 5 and cleared.json()["status"] == "edited"

    # 清空本来不存在的键也合法（删除为幂等操作），仍计一次编辑。
    cleared_again = _patch_item(api, admin_headers, item["id"], {"variation": None}).json()
    assert cleared_again["version"] == 6 and "variation" not in cleared_again["payload"]


def test_patch_item_validation_and_errors(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """空 PATCH 400 EMPTY_UPDATE；非法字段/子对象不完整/显式 null 422 VALIDATION_ERROR 且不落库。"""
    batch = _new_batch(api, admin_headers, title="非法校对批次")
    item = _new_item(api, admin_headers, batch["id"], {"answer": "原始答案"})
    before = api.get(f"{API}/ingest/items/{item['id']}").json()

    empty = _patch_item(api, admin_headers, item["id"], {})
    error = _assert_error(empty, 400, "EMPTY_UPDATE")
    assert error["details"] == {}
    _assert_error(_patch_item(api, admin_headers, "itm_missing", {}), 404, "INGEST_ITEM_NOT_FOUND")
    _assert_error(
        _patch_item(api, admin_headers, "itm_missing", {"answer": "x"}),
        404,
        "INGEST_ITEM_NOT_FOUND",
    )

    bad_patches: list[dict[str, object]] = [
        {"answer": ""},
        {"answer": None},
        {"subject": "astronomy"},
        {"subject": None},
        {"question_form": "essay"},
        {"difficulty": "nope"},
        {"options": "not-a-list"},
        {"options": [{"key": "A"}]},
        {"options": [{"key": "", "content": "x"}]},
        {"knowledge_points": [""]},
        {"knowledge_points": "kp"},
        {"stem": {"text": "只有文本"}},
        {"stem": {"text": "x", "latex": [], "figure_refs": [], "extra": 1}},
        {"stem": {"text": "", "latex": [], "figure_refs": []}},
        {"stem": None},
        {"analysis": {"steps": []}},
        {"analysis": {"steps": [{"index": 0, "content": "x", "basis": None}], "note": None}},
        {"rubric": {"rubric_id": None, "total_points": None}},
        {"variation": {"parent_id": None, "variation_type": "original"}},
        {"variation": {"parent_id": None, "variation_type": "nope", "change_note": "x"}},
        {"ai_info": {"generated": False}},
        {"ownership": "public"},
        {"owner_account_id": ""},
        {"status": "submitted"},
        {"id": "itm_x"},
        {"version": 9},
        {"question_id": "q_x"},
        {"unknown_field": 1},
    ]
    for patch in bad_patches:
        response = _patch_item(api, admin_headers, item["id"], patch)
        error = _assert_error(response, 422, "VALIDATION_ERROR")
        assert error["details"] == {}, patch
    after = api.get(f"{API}/ingest/items/{item['id']}").json()
    assert after == before


def test_patch_item_locked_and_discarded(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """submitted → 409 INGEST_ITEM_LOCKED；discarded → 409 INGEST_ITEM_DISCARDED（改/提交均拒）。"""
    batch = _new_batch(api, admin_headers, title="锁定批次")
    item = _new_item(api, admin_headers, batch["id"], _full_payload())
    submitted = _submit(api, admin_headers, item["id"])
    assert submitted.status_code == 200, submitted.text
    locked_patch = _patch_item(api, admin_headers, item["id"], {"answer": "改答案"})
    error = _assert_error(locked_patch, 409, "INGEST_ITEM_LOCKED")
    assert error["details"] == {}
    fetched = api.get(f"{API}/ingest/items/{item['id']}").json()
    assert fetched["status"] == "submitted" and fetched["payload"]["answer"] == "4"
    assert fetched["version"] == 2  # 草稿 v1 直接提交 → submitted v2；被拒的 PATCH 不自增
    locked_again = _submit(api, admin_headers, item["id"])
    error = _assert_error(locked_again, 409, "INGEST_ITEM_LOCKED")
    assert error["details"] == {}

    discarded = _new_item(api, admin_headers, batch["id"], {"answer": "将被丢弃"})
    _execute(
        env["db_path"],
        "UPDATE ingest_items SET status = 'discarded' WHERE id = ?",
        (discarded["id"],),
    )
    error = _assert_error(
        _patch_item(api, admin_headers, discarded["id"], {"answer": "x"}),
        409,
        "INGEST_ITEM_DISCARDED",
    )
    assert error["details"] == {}
    _assert_error(_submit(api, admin_headers, discarded["id"]), 409, "INGEST_ITEM_DISCARDED")
    after = api.get(f"{API}/ingest/items/{discarded['id']}").json()
    assert after["status"] == "discarded" and after["payload"] == {"answer": "将被丢弃"}
    assert after["question_id"] is None and after["version"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 1


# ---------------------------------------------------------------------------
# I. 提交审核（建题 / 审计 / 载荷不全 / 内容重复）
# ---------------------------------------------------------------------------


def test_submit_item_success_creates_pending_question_and_audit(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """提交成功：题目 pending_review(v2)、审计 submit_review、条目 submitted；重复提交 409。"""
    batch = _new_batch(api, admin_headers, title="提交审核批次")
    item = _new_item(api, admin_headers, batch["id"])
    payload = _full_payload(
        options=[{"key": "A", "content": "4"}, {"key": "B", "content": "5"}],
        question_form="choice",
        knowledge_points=["kp_demo"],
        question_types=["计算题"],
        thinking_methods=["代入"],
        literacies=["运算"],
        difficulty="medium",
        sources=["src_demo"],
        original_image_refs=["img_demo"],
    )
    patched = _patch_item(api, admin_headers, item["id"], payload)
    assert patched.status_code == 200, patched.text
    assert patched.json()["version"] == 2

    response = _submit(api, admin_headers, item["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"item", "question_id", "question_status"}
    qid = body["question_id"]
    assert QUESTION_ID_RE.fullmatch(qid)
    assert body["question_status"] == "pending_review"
    submitted_item = body["item"]
    assert submitted_item["status"] == "submitted" and submitted_item["question_id"] == qid
    assert submitted_item["version"] == 3
    assert submitted_item["payload"] == patched.json()["payload"]
    assert api.get(f"{API}/ingest/items/{item['id']}").json() == submitted_item

    question_response = api.get(f"{API}/questions/{qid}")
    assert question_response.status_code == 200, question_response.text
    question = question_response.json()
    assert question["id"] == qid
    assert question["status"] == "pending_review" and question["version"] == 2
    assert question["subject"] == "math" and question["question_form"] == "choice"
    assert question["stem"] == payload["stem"] and question["options"] == payload["options"]
    assert question["answer"] == "4"
    assert question["analysis"] == {"steps": [], "note": None}
    assert question["rubric"] == {"rubric_id": None, "total_points": None, "scoring_points": []}
    assert question["knowledge_points"] == ["kp_demo"] and question["question_types"] == ["计算题"]
    assert question["thinking_methods"] == ["代入"] and question["literacies"] == ["运算"]
    assert question["difficulty"] == "medium" and question["sources"] == ["src_demo"]
    assert question["variation"] is None and question["ownership"] == "local"
    assert question["owner_account_id"] is None
    assert question["ai_info"] == {
        "generated": False,
        "model": None,
        "prompt_version": None,
        "generated_at": None,
        "validated": None,
        "notes": None,
    }
    assert question["original_image_refs"] == ["img_demo"]
    expected_hash = compute_content_hash(
        QuestionCreate.model_validate(patched.json()["payload"]).model_dump(mode="json")
    )
    assert question["content_hash"] == expected_hash
    assert UTC_ISO_RE.fullmatch(question["created_at"])
    assert UTC_ISO_RE.fullmatch(question["updated_at"])

    audit_response = api.get(
        f"{API}/reviews/audit-logs", params={"target_type": "question", "target_id": qid}
    )
    assert audit_response.status_code == 200
    audit_items = audit_response.json()["items"]
    assert len(audit_items) == 1
    audit = audit_items[0]
    assert AUDIT_ID_RE.fullmatch(audit["id"])
    assert audit["target_type"] == "question" and audit["target_id"] == qid
    assert audit["action"] == "submit_review" and audit["decision"] == "pending"
    assert audit["submitted_by"] == "u_admin1"
    assert audit["reviewed_by"] is None and audit["comment"] is None
    assert audit["target_version"] == 2
    assert audit["details"] == {"from": "draft", "to": "pending_review"}
    assert UTC_ISO_RE.fullmatch(audit["created_at"])
    rows = _audit_rows(env["db_path"], qid)
    assert len(rows) == 1 and rows[0]["submitted_by"] == "u_admin1"

    pending = api.get(f"{API}/questions", params={"status": "pending_review"}).json()["items"]
    assert [entry["id"] for entry in pending] == [qid]

    again = _submit(api, admin_headers, item["id"])
    error = _assert_error(again, 409, "INGEST_ITEM_LOCKED")
    assert error["details"] == {}
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM audit_logs")[0]["n"] == 1


def test_submit_item_incomplete_payload_422_fields_only(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """载荷不全 → 422 INGEST_PAYLOAD_INCOMPLETE，details.fields 仅字段名；条目/库不变。"""
    batch = _new_batch(api, admin_headers, title="载荷不全批次")
    empty_item = _new_item(api, admin_headers, batch["id"])
    response = _submit(api, admin_headers, empty_item["id"])
    error = _assert_error(response, 422, "INGEST_PAYLOAD_INCOMPLETE")
    assert set(error["details"]) == {"fields"}
    fields = error["details"]["fields"]
    assert isinstance(fields, list) and all(isinstance(name, str) for name in fields)
    assert len(fields) == len(set(fields))
    assert set(fields) == {"subject", "question_form", "stem", "answer"}
    _assert_clean(response.text, env["tmp_path"], env["files_dir"])
    assert api.get(f"{API}/ingest/items/{empty_item['id']}").json() == empty_item

    partial_payload = {
        "subject": "math",
        "question_form": "solution",
        "stem": {"text": "缺少 latex 与 figure_refs 的题干"},
        "answer": "y",
    }
    partial = _new_item(api, admin_headers, batch["id"], partial_payload)
    partial_response = _submit(api, admin_headers, partial["id"])
    error = _assert_error(partial_response, 422, "INGEST_PAYLOAD_INCOMPLETE")
    fields = error["details"]["fields"]
    assert set(fields) == {"stem.latex", "stem.figure_refs"}
    assert api.get(f"{API}/ingest/items/{partial['id']}").json() == partial

    extra = _new_item(
        api, admin_headers, batch["id"], {**_full_payload(), "bogus_key": "原始输入值"}
    )
    extra_response = _submit(api, admin_headers, extra["id"])
    error = _assert_error(extra_response, 422, "INGEST_PAYLOAD_INCOMPLETE")
    assert error["details"]["fields"] == ["bogus_key"]
    _assert_clean(extra_response.text, "原始输入值")
    assert api.get(f"{API}/ingest/items/{extra['id']}").json() == extra

    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 0
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM audit_logs")[0]["n"] == 0
    unchanged = api.get(f"{API}/ingest/items/{empty_item['id']}").json()
    assert unchanged["status"] == "draft" and unchanged["question_id"] is None
    assert unchanged["version"] == 1


def test_submit_item_duplicate_content_409_leaves_item_unchanged(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """相同内容再次提交 → 409 QUESTION_DUPLICATE + existing_id；条目不变、不写审计。"""
    batch = _new_batch(api, admin_headers, title="去重批次")
    item_a = _new_item(api, admin_headers, batch["id"], _full_payload())
    first = _submit(api, admin_headers, item_a["id"])
    assert first.status_code == 200, first.text
    qid_a = first.json()["question_id"]

    # 不参与哈希的字段不同（knowledge_points/difficulty）仍判重；经 PATCH 后的 edited 条目不变。
    dup_payload = _full_payload(knowledge_points=["kp_other"], difficulty="extension")
    item_b = _new_item(api, admin_headers, batch["id"], {})
    patched_b = _patch_item(api, admin_headers, item_b["id"], dup_payload)
    assert patched_b.status_code == 200 and patched_b.json()["version"] == 2
    dup = _submit(api, admin_headers, item_b["id"])
    error = _assert_error(dup, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": qid_a}
    _assert_clean(dup.text, env["tmp_path"], env["files_dir"])
    after_b = api.get(f"{API}/ingest/items/{item_b['id']}").json()
    assert after_b["status"] == "edited" and after_b["version"] == 2
    assert after_b["question_id"] is None
    assert after_b["payload"] == patched_b.json()["payload"]
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM audit_logs")[0]["n"] == 1

    # 另一个批次里的相同内容也判重（全局内容哈希）。
    other_batch = _new_batch(api, admin_headers, title="另一个去重批次")
    item_c = _new_item(api, admin_headers, other_batch["id"], _full_payload())
    dup2 = _submit(api, admin_headers, item_c["id"])
    error = _assert_error(dup2, 409, "QUESTION_DUPLICATE")
    assert error["details"] == {"existing_id": qid_a}
    after_c = api.get(f"{API}/ingest/items/{item_c['id']}").json()
    assert after_c["status"] == "draft" and after_c["question_id"] is None
    assert after_c["version"] == 1

    # 内容不同（答案不同）→ 新题成功；两道题各有一条 submit_review 审计。
    item_d = _new_item(api, admin_headers, batch["id"], _full_payload(answer="5"))
    ok = _submit(api, admin_headers, item_d["id"])
    assert ok.status_code == 200, ok.text
    qid_d = ok.json()["question_id"]
    assert qid_d != qid_a and QUESTION_ID_RE.fullmatch(qid_d)
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 2
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM audit_logs")[0]["n"] == 2
    assert len(_audit_rows(env["db_path"], qid_a)) == 1
    assert len(_audit_rows(env["db_path"], qid_d)) == 1
    assert _audit_rows(env["db_path"], qid_d)[0]["submitted_by"] == "u_admin1"


# ---------------------------------------------------------------------------
# J. 审核闭环（把关台 decide / 自审 403）
# ---------------------------------------------------------------------------


def test_review_close_loop_member_submits_admin_approves(
    api: TestClient, env: dict[str, Any]
) -> None:
    """member 提交 → 越权 decide 403；另一 admin approve → 题目 approved、可被 status 过滤查到。"""
    member = _seed_user(env["db_path"], "u_member", role="member", username="member1")
    admin2 = _seed_user(env["db_path"], "u_admin2", role="admin", username="admin2")
    batch = _new_batch(api, member, title="成员提交批次")
    item = _new_item(api, member, batch["id"], _full_payload())
    submit = _submit(api, member, item["id"])
    assert submit.status_code == 200, submit.text
    qid = submit.json()["question_id"]
    assert submit.json()["item"]["status"] == "submitted"

    forbidden = api.post(
        f"{API}/reviews/question/{qid}/decide",
        json={"decision": "approved"},
        headers=_review_headers(member, "u_member"),
    )
    error = _assert_error(forbidden, 403, "FORBIDDEN")
    assert error["details"] == {}
    assert api.get(f"{API}/questions/{qid}").json()["status"] == "pending_review"

    decided = api.post(
        f"{API}/reviews/question/{qid}/decide",
        json={"decision": "approved", "comment": "校对通过"},
        headers=_review_headers(admin2, "u_admin2"),
    )
    assert decided.status_code == 200, decided.text
    question = api.get(f"{API}/questions/{qid}").json()
    assert question["status"] == "approved" and question["version"] == 3
    approved_ids = [
        entry["id"]
        for entry in api.get(f"{API}/questions", params={"status": "approved"}).json()["items"]
    ]
    assert approved_ids == [qid]
    pending_ids = [
        entry["id"]
        for entry in api.get(f"{API}/questions", params={"status": "pending_review"}).json()[
            "items"
        ]
    ]
    assert qid not in pending_ids

    audits = _audit_rows(env["db_path"], qid)
    assert len(audits) == 2
    submit_audit = next(row for row in audits if row["action"] == "submit_review")
    approve_audit = next(row for row in audits if row["action"] == "approve")
    assert submit_audit["submitted_by"] == "u_member"
    assert submit_audit["decision"] == "pending" and submit_audit["target_version"] == 2
    assert submit_audit["reviewed_by"] is None
    assert approve_audit["submitted_by"] == "u_member"
    assert approve_audit["reviewed_by"] == "u_admin2"
    assert approve_audit["decision"] == "approved" and approve_audit["target_version"] == 3
    assert json.loads(approve_audit["details"]) == {"from": "pending_review", "to": "approved"}
    assert approve_audit["comment"] == "校对通过"
    # 提交条目仍保持 submitted 并指向该题。
    locked_item = api.get(f"{API}/ingest/items/{item['id']}").json()
    assert locked_item["status"] == "submitted" and locked_item["question_id"] == qid


def test_submitter_admin_cannot_review_own_submission(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """admin 提交人自审 → 403 SELF_REVIEW_FORBIDDEN；另一 admin 可审。"""
    admin2 = _seed_user(env["db_path"], "u_admin2", role="admin", username="admin2")
    batch = _new_batch(api, admin_headers, title="自审批次")
    item = _new_item(api, admin_headers, batch["id"], _full_payload())
    qid = _submit(api, admin_headers, item["id"]).json()["question_id"]

    self_review = api.post(
        f"{API}/reviews/question/{qid}/decide",
        json={"decision": "approved"},
        headers=_review_headers(admin_headers, "u_admin1"),
    )
    error = _assert_error(self_review, 403, "SELF_REVIEW_FORBIDDEN")
    assert error["details"] == {}
    assert api.get(f"{API}/questions/{qid}").json()["status"] == "pending_review"
    assert api.get(f"{API}/questions/{qid}").json()["version"] == 2
    assert len(_audit_rows(env["db_path"], qid)) == 1

    decided = api.post(
        f"{API}/reviews/question/{qid}/decide",
        json={"decision": "approved"},
        headers=_review_headers(admin2, "u_admin2"),
    )
    assert decided.status_code == 200, decided.text
    assert api.get(f"{API}/questions/{qid}").json()["status"] == "approved"


def test_recognized_mock_item_is_legal_draft_and_can_be_edited_before_submit(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """mock 输出合法草稿（``stem.latex=[]``）可直接提交；人工校对后提交则采用校对内容。"""
    asset = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    batch = _new_batch(api, admin_headers, title="识别后校对批次", subject="math")
    page = _new_page(api, admin_headers, batch["id"], asset["id"])
    recognized = api.post(
        f"{API}/ingest/pages/{page['id']}/recognize", headers=admin_headers
    ).json()
    item = recognized["items"][0]
    assert item["payload"]["stem"]["latex"] == []

    # 未校对直接提交：mock 载荷是合法题目草稿 → 200 建题 pending_review
    direct = _submit(api, admin_headers, item["id"])
    assert direct.status_code == 200, direct.text
    direct_question = api.get(f"{API}/questions/{direct.json()['question_id']}").json()
    assert direct_question["status"] == "pending_review"
    assert direct_question["stem"]["text"] == MOCK_STEM_TEXT

    # 另一条人工校对（改题干/难度）后提交 → 采用校对后的内容
    page2 = _new_page(api, admin_headers, batch["id"], asset["id"])
    recognized2 = api.post(
        f"{API}/ingest/pages/{page2['id']}/recognize", headers=admin_headers
    ).json()
    item2 = recognized2["items"][0]
    fixed_stem = {"text": "人工校对后的题干", "latex": [], "figure_refs": []}
    patched = _patch_item(
        api, admin_headers, item2["id"], {"stem": fixed_stem, "difficulty": "medium"}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "edited" and patched.json()["version"] == 2
    ok = _submit(api, admin_headers, item2["id"])
    assert ok.status_code == 200, ok.text
    question = api.get(f"{API}/questions/{ok.json()['question_id']}").json()
    assert question["status"] == "pending_review"
    assert question["stem"] == fixed_stem and question["difficulty"] == "medium"
    assert question["subject"] == "math" and question["answer"] == MOCK_ANSWER
    assert question["question_form"] == "solution"


# ---------------------------------------------------------------------------
# K. 并发（Barrier 同步 + 超时保护）
# ---------------------------------------------------------------------------


def test_concurrent_same_content_upload_creates_one_asset(
    env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """4 线程并发上传同一字节：恰 1×201 + 3×200，同一 asset，库 1 行、blob 1 个。"""
    from app.main import create_app

    data = b"concurrent-upload-bytes-" + bytes(range(64))
    digest = hashlib.sha256(data).hexdigest()
    with TestClient(create_app()) as warmup:
        assert warmup.get(f"{API}/ingest/batches").status_code == 200

    barrier = threading.Barrier(4, timeout=10)
    results: list[tuple[int, dict[str, Any]]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in range(4)]
        for client in clients:
            assert client.get(f"{API}/ingest/batches").status_code == 200

        def worker(client: TestClient) -> None:
            try:
                barrier.wait()
                response = _upload(client, admin_headers, data)
                with lock:
                    results.append((response.status_code, response.json()))
            except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
                with lock:
                    errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(client,), daemon=True) for client in clients
        ]
        for thread in threads:
            thread.start()
        _join_threads(threads)

    assert errors == []
    statuses = sorted(status for status, _ in results)
    assert statuses == [200, 200, 200, 201], results
    assert len({body["id"] for _, body in results}) == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 1
    files = _files_under(env["files_dir"])
    assert files == [env["files_dir"] / "sha256" / digest[:2] / digest]
    assert files[0].read_bytes() == data


def test_concurrent_submit_same_item_yields_one_success(
    env: dict[str, Any], api: TestClient, admin_headers: dict[str, str]
) -> None:
    """4 线程并发提交同一条目：恰 1×200 + 3×409 INGEST_ITEM_LOCKED；题目/审计各 1 条。"""
    from app.main import create_app

    _, item_id = _make_patchable_item(api, admin_headers)
    barrier = threading.Barrier(4, timeout=10)
    results: list[tuple[int, dict[str, Any]]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(create_app())) for _ in range(4)]
        for client in clients:
            assert client.get(f"{API}/ingest/items/{item_id}").status_code == 200

        def worker(client: TestClient) -> None:
            try:
                barrier.wait()
                response = _submit(client, admin_headers, item_id)
                with lock:
                    results.append((response.status_code, response.json()))
            except BaseException as exc:  # pragma: no cover - 失败时把线程异常带出断言
                with lock:
                    errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(client,), daemon=True) for client in clients
        ]
        for thread in threads:
            thread.start()
        _join_threads(threads)

    assert errors == []
    statuses = sorted(status for status, _ in results)
    assert statuses == [200, 409, 409, 409], results
    success = next(body for status, body in results if status == 200)
    assert QUESTION_ID_RE.fullmatch(success["question_id"])
    for status, body in results:
        if status == 409:
            assert body["error"]["code"] == "INGEST_ITEM_LOCKED"
            assert body["error"]["details"] == {}
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM questions")[0]["n"] == 1
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM audit_logs")[0]["n"] == 1
    item = api.get(f"{API}/ingest/items/{item_id}").json()
    assert item["status"] == "submitted" and item["question_id"] == success["question_id"]
    assert item["version"] == 3


# ---------------------------------------------------------------------------
# L. SQL 注入 / 畸形 ID / 统一错误格式 / OpenAPI
# ---------------------------------------------------------------------------


def test_sql_injection_and_malformed_ids_return_404(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """注入字符串与畸形/超长 ID 一律 404（参数化绑定），表数据不变、错误格式统一。"""
    asset = _new_asset(api, admin_headers, _SAMPLE_PAGE_A)
    batch = _new_batch(api, admin_headers, title="注入测试批次")
    page = _new_page(api, admin_headers, batch["id"], asset["id"])
    item = _new_item(api, admin_headers, batch["id"], {"answer": "x"})
    conn = connect(env["db_path"])
    try:
        apply_migrations(conn)
        create_figure(conn, {"id": "fig_injection_demo", "asset_id": asset["id"]})
    finally:
        conn.close()

    tables = (
        "assets",
        "figures",
        "ingest_batches",
        "ingest_pages",
        "ingest_items",
        "questions",
        "audit_logs",
        "jobs",
    )
    counts_before = {
        table: _query(env["db_path"], f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        for table in tables
    }
    assert counts_before["assets"] == 1 and counts_before["figures"] == 1
    assert counts_before["ingest_batches"] == 1 and counts_before["ingest_pages"] == 1
    assert counts_before["ingest_items"] == 1

    malformed = [*_INJECTION_STRINGS, "a" * 1000, "pg_" + "0" * 32, "ast_", "not-found", " "]
    for raw in malformed:
        segment = quote(raw, safe="")
        for url, code in (
            (f"{API}/assets/{segment}", "ASSET_NOT_FOUND"),
            (f"{API}/assets/{segment}/content", "ASSET_NOT_FOUND"),
            (f"{API}/figures/{segment}", "FIGURE_NOT_FOUND"),
            (f"{API}/ingest/batches/{segment}", "INGEST_BATCH_NOT_FOUND"),
            (f"{API}/ingest/pages/{segment}", "INGEST_PAGE_NOT_FOUND"),
            (f"{API}/ingest/items/{segment}", "INGEST_ITEM_NOT_FOUND"),
        ):
            response = api.get(url)
            error = _assert_error(response, 404, code)
            assert error["details"] == {}
            _assert_clean(response.text, env["tmp_path"], env["files_dir"])
            if len(raw.strip()) >= 3:
                assert raw not in response.text
        _assert_error(
            api.post(f"{API}/ingest/pages/{segment}/recognize", headers=admin_headers),
            404,
            "INGEST_PAGE_NOT_FOUND",
        )
        _assert_error(
            api.post(f"{API}/ingest/items/{segment}/submit", headers=admin_headers),
            404,
            "INGEST_ITEM_NOT_FOUND",
        )
        _assert_error(
            api.patch(f"{API}/ingest/items/{segment}", json={"answer": "x"}, headers=admin_headers),
            404,
            "INGEST_ITEM_NOT_FOUND",
        )
        _assert_error(
            api.post(
                f"{API}/ingest/batches/{segment}/pages",
                json={"asset_id": asset["id"]},
                headers=admin_headers,
            ),
            404,
            "INGEST_BATCH_NOT_FOUND",
        )
        _assert_error(
            api.post(
                f"{API}/ingest/batches/{segment}/items",
                json={"payload": {}},
                headers=admin_headers,
            ),
            404,
            "INGEST_BATCH_NOT_FOUND",
        )

    counts_after = {
        table: _query(env["db_path"], f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        for table in tables
    }
    assert counts_after == counts_before
    # 原数据仍可读，表未被 DROP/DELETE。
    assert api.get(f"{API}/assets/{asset['id']}").status_code == 200
    assert api.get(f"{API}/ingest/batches/{batch['id']}").status_code == 200
    assert api.get(f"{API}/ingest/pages/{page['id']}").status_code == 200
    assert api.get(f"{API}/ingest/items/{item['id']}").status_code == 200
    assert api.get(f"{API}/figures/fig_injection_demo").status_code == 200


def test_uniform_error_format_and_no_internal_leaks(
    api: TestClient, env: dict[str, Any], admin_headers: dict[str, str]
) -> None:
    """错误统一为 ``{"error": {code,message,details}}``，不含路径/SQL/堆栈/输入原文。"""
    cases: list[tuple[Any, int, str]] = [
        (_upload(api, admin_headers, b"x", media_type="text/plain"), 415, "UNSUPPORTED_MEDIA_TYPE"),
        (_upload(api, admin_headers, b""), 422, "EMPTY_UPLOAD"),
        (api.get(f"{API}/assets/ast_missing"), 404, "ASSET_NOT_FOUND"),
        (api.get(f"{API}/ingest/batches/bat_missing"), 404, "INGEST_BATCH_NOT_FOUND"),
        (api.get(f"{API}/ingest/pages/pg_missing"), 404, "INGEST_PAGE_NOT_FOUND"),
        (api.get(f"{API}/ingest/items/itm_missing"), 404, "INGEST_ITEM_NOT_FOUND"),
        (api.get(f"{API}/figures/fig_missing"), 404, "FIGURE_NOT_FOUND"),
        (api.get(f"{API}/questions/q_missing"), 404, "QUESTION_NOT_FOUND"),
        (
            api.post(
                f"{API}/ingest/batches",
                json={"title": "原始标题文本", "subject": "not-a-subject"},
                headers=admin_headers,
            ),
            422,
            "VALIDATION_ERROR",
        ),
        (
            api.post(f"{API}/ingest/batches/bat_missing/pages", json={}, headers=admin_headers),
            422,
            "VALIDATION_ERROR",
        ),
    ]
    for response, status, code in cases:
        error = _assert_error(response, status, code)
        assert error["details"] == {}
        _assert_clean(
            response.text,
            env["tmp_path"],
            env["files_dir"],
            "原始标题文本",
            "not-a-subject",
        )
    assert not env["files_dir"].exists()
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM assets")[0]["n"] == 0
    assert _query(env["db_path"], "SELECT COUNT(*) AS n FROM ingest_batches")[0]["n"] == 0


def test_openapi_lists_ingest_routes(api: TestClient) -> None:
    """OpenAPI 暴露全部录入/资产路由及方法。"""
    response = api.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    expected: dict[str, set[str]] = {
        f"{API}/assets": {"post"},
        f"{API}/assets/{{asset_id}}": {"get"},
        f"{API}/assets/{{asset_id}}/content": {"get"},
        f"{API}/figures/{{figure_id}}": {"get"},
        f"{API}/ingest/batches": {"post", "get"},
        f"{API}/ingest/batches/{{batch_id}}": {"get"},
        f"{API}/ingest/batches/{{batch_id}}/pages": {"post"},
        f"{API}/ingest/pages/{{page_id}}": {"get"},
        f"{API}/ingest/pages/{{page_id}}/recognize": {"post"},
        f"{API}/ingest/batches/{{batch_id}}/items": {"post"},
        f"{API}/ingest/items/{{item_id}}": {"get", "patch"},
        f"{API}/ingest/items/{{item_id}}/submit": {"post"},
    }
    for path, methods in expected.items():
        assert path in paths, path
        assert methods <= set(paths[path]), (path, sorted(paths[path]))
    # 上传路由的请求体由 raw body 读取，不在 OpenAPI 中声明 JSON requestBody。
    assert "requestBody" not in paths[f"{API}/assets"]["post"]


def test_register_login_bearer_works_with_ingest_routes(
    api: TestClient, env: dict[str, Any]
) -> None:
    """通过真实注册/登录拿到的 Bearer 可完成录入→提交；首个注册用户为 admin 并记为 created_by。"""
    register = api.post(
        f"{API}/auth/register", json={"username": "firstadmin", "password": "password-123"}
    )
    assert register.status_code == 201, register.text
    user = register.json()
    assert user["role"] == "admin"
    login = api.post(
        f"{API}/auth/login", json={"username": "firstadmin", "password": "password-123"}
    )
    assert login.status_code == 200, login.text
    session = login.json()
    assert session["token_type"] == "bearer"
    headers = {"Authorization": f"Bearer {session['token']}"}

    batch = _new_batch(api, headers, title="登录会话创建的批次")
    assert batch["created_by"] == user["id"]
    item = _new_item(api, headers, batch["id"], _full_payload())
    submitted = _submit(api, headers, item["id"])
    assert submitted.status_code == 200, submitted.text
    question = api.get(f"{API}/questions/{submitted.json()['question_id']}").json()
    assert question["status"] == "pending_review" and question["version"] == 2
    audits = _audit_rows(env["db_path"], submitted.json()["question_id"])
    assert len(audits) == 1 and audits[0]["submitted_by"] == user["id"]
    # 会话 token 的明文只出现在登录响应里，不落库。
    stored = _query(env["db_path"], "SELECT token_hash FROM sessions")
    assert len(stored) == 1 and stored[0]["token_hash"] != session["token"]
    assert stored[0]["token_hash"] == hashlib.sha256(session["token"].encode("utf-8")).hexdigest()
