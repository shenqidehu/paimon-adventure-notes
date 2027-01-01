"""TASK-S3-01-A 第 9 项：打印模板、58mm 热敏位图、ESC/POS 模拟器与打印任务测试。

全部离线、使用 tmp_path；不连接真实打印机/硬件，不写 server/data。热敏位图优先走
本机 Pillow + 系统字体，另用 monkeypatch 覆盖纯 Python 点阵回退路径；PDF 仅测试
“无浏览器时不伪造成功”的降级，不依赖真实 Chromium 进程。
"""

from __future__ import annotations

import base64
import hashlib
import math
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.s3_ops import templates, thermal
from app.s3_ops.templates import TemplateError

AUTH = "/api/v1/auth"
PRINT = "/api/v1/print"
PASSWORD = "correct horse battery"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ERROR_KEYS = {"code", "message", "details"}
JOB_LIST_KEYS = {
    "id",
    "template_id",
    "target",
    "status",
    "error",
    "idempotency_key",
    "created_by",
    "created_at",
    "started_at",
    "finished_at",
    "updated_at",
}


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    data_dir = tmp_path / "data"
    db_path = data_dir / "q1.db"
    files_dir = data_dir / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    return {"tmp": tmp_path, "db_path": db_path, "files_dir": files_dir}


@pytest.fixture()
def client(env: dict[str, Path]) -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def users(client: TestClient) -> dict[str, dict[str, Any]]:
    """注册首个 admin 与第二个 member，返回 token 与用户 ID。"""
    result: dict[str, dict[str, Any]] = {}
    for role, username in (("admin", "print_admin"), ("member", "print_member")):
        registered = client.post(
            f"{AUTH}/register", json={"username": username, "password": PASSWORD}
        )
        assert registered.status_code == 201
        logged_in = client.post(f"{AUTH}/login", json={"username": username, "password": PASSWORD})
        assert logged_in.status_code == 200
        token = logged_in.json()["token"]
        result[role] = {
            "headers": {"Authorization": f"Bearer {token}"},
            "id": registered.json()["id"],
        }
    return result


def _assert_error(response: Any, status_code: int, code: str) -> dict[str, Any]:
    assert response.status_code == status_code, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == ERROR_KEYS
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    assert isinstance(body["error"]["details"], dict)
    return body["error"]


def _create_job(
    client: TestClient,
    headers: dict[str, str],
    body: dict[str, Any],
    expected_status: int = 201,
) -> dict[str, Any]:
    response = client.post(f"{PRINT}/jobs", headers=headers, json=body)
    assert response.status_code == expected_status, response.text
    return response.json()


def _raster_chunk(row_bytes: int, rows: list[bytes]) -> bytes:
    height = len(rows)
    header = bytes(
        (
            0x1D,
            0x76,
            0x30,
            0x00,
            row_bytes & 0xFF,
            (row_bytes >> 8) & 0xFF,
            height & 0xFF,
            (height >> 8) & 0xFF,
        )
    )
    return header + b"".join(rows)


# ---------------------------------------------------------------------------
# 热敏位图 / ESC-POS 模拟器 / PNG（纯函数）
# ---------------------------------------------------------------------------


def test_thermal_bitmap_escpos_and_png_roundtrip() -> None:
    result = templates.render_thermal(
        "departure_handbook",
        {"title": "启程测试", "learner": "小星", "goals": ["整理笔记", "早点休息"]},
    )
    assert result["template_id"] == "departure_handbook"
    assert result["target"] == "thermal_58"
    assert result["width_dots"] == 384
    assert result["lines"][0] == "启程测试"
    assert any("整理笔记" in line for line in result["lines"])
    assert any("早点休息" in line for line in result["lines"])
    assert result["renderer"] in ("pillow", "plain")

    raw = base64.b64decode(result["escpos_base64"])
    assert raw.startswith(b"\x1b\x40")
    assert raw.endswith(b"\x1d\x56\x41\x00")
    assert result["byte_size"] == len(raw)
    assert result["sha256"] == hashlib.sha256(raw).hexdigest()
    # 384 dots → 每行 48 字节（0x30 0x00），GS v 0 头：1D 76 30 00
    assert b"\x1d\x76\x30\x00\x30\x00" in raw

    simulation = thermal.simulate_escpos(raw)
    assert simulation.init_seen is True
    assert simulation.cut is True
    assert simulation.feeds == 3
    assert simulation.alignments == (0,)
    assert simulation.bold_settings == (0,)
    assert simulation.bitmap_width_dots == 384
    assert simulation.bitmap_height_dots == result["height_dots"]
    assert simulation.commands[0] == "init"
    assert any(command.startswith("raster:384x") for command in simulation.commands)

    fresh_bitmap = thermal.render_lines_to_bitmap(result["lines"])
    assert fresh_bitmap.width_dots == 384
    assert fresh_bitmap.row_bytes == 48
    assert all(len(row) == 48 for row in fresh_bitmap.rows)
    assert fresh_bitmap.height_dots == result["height_dots"]
    assert fresh_bitmap.black_dots > 0
    assert simulation.rows == fresh_bitmap.rows
    assert simulation.bitmap_height_dots == fresh_bitmap.height_dots

    png = base64.b64decode(result["png_base64"])
    assert png.startswith(PNG_SIGNATURE)
    width, height = struct.unpack(">II", png[16:24])
    assert (width, height) == (384, fresh_bitmap.height_dots)
    assert png == thermal.bitmap_to_png(fresh_bitmap)


def test_thermal_raster_chunking_roundtrip() -> None:
    lines = [f"LINE {index:03d} ABC 123" for index in range(200)]
    bitmap, document = thermal.build_escpos(lines)
    assert bitmap.height_dots > thermal.RASTER_CHUNK_ROWS
    simulation = thermal.simulate_escpos(document)
    assert simulation.bitmap_width_dots == 384
    assert simulation.bitmap_height_dots == bitmap.height_dots
    assert simulation.rows == bitmap.rows
    raster_commands = [c for c in simulation.commands if c.startswith("raster:")]
    assert len(raster_commands) == math.ceil(bitmap.height_dots / thermal.RASTER_CHUNK_ROWS)
    # 模拟器对拼接后的位图重新编码应与原文档的 GS v 0 段一致
    rebuilt = thermal.ThermalBitmap(
        width_dots=384, height_dots=simulation.bitmap_height_dots, rows=simulation.rows
    )
    assert thermal.encode_raster_bitmap(bitmap) == thermal.encode_raster_bitmap(rebuilt)


def test_thermal_plain_python_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(thermal, "_load_pillow", lambda *_args: None)
    bitmap = thermal.render_lines_to_bitmap(["AB 123", "中文占位"])
    assert bitmap.renderer == "plain"
    assert bitmap.width_dots == 384
    assert bitmap.row_bytes == 48
    assert bitmap.height_dots > 0
    assert bitmap.black_dots > 0
    assert all(len(row) == 48 for row in bitmap.rows)
    _bitmap, document = thermal.build_escpos(["AB 123", "中文占位"])
    simulation = thermal.simulate_escpos(document)
    assert simulation.bitmap_width_dots == 384
    assert simulation.bitmap_height_dots == bitmap.height_dots
    assert simulation.rows == bitmap.rows
    assert thermal.bitmap_to_png(bitmap).startswith(PNG_SIGNATURE)


def test_escpos_simulator_rejects_invalid_streams() -> None:
    with pytest.raises(TypeError):
        thermal.simulate_escpos("not-bytes")  # type: ignore[arg-type]
    for invalid in (
        b"\x00",
        b"\x1b",
        b"\x1b\x99",
        b"\x1b\x61",
        b"\x1d",
        b"\x1d\x99",
        b"\x1d\x76\x30\x00\x30\x00\x02\x00" + b"\x00" * 10,
        b"\x1d\x56\x99",
    ):
        with pytest.raises(ValueError):
            thermal.simulate_escpos(invalid)
    wide = _raster_chunk(48, [b"\x00" * 48])
    narrow = _raster_chunk(32, [b"\x00" * 32])
    with pytest.raises(ValueError):
        thermal.simulate_escpos(wide + narrow)
    with pytest.raises(ValueError):
        thermal.render_lines_to_bitmap(["x"], width_dots=100)


# ---------------------------------------------------------------------------
# 模板校验 / HTML 转义 / PDF 降级
# ---------------------------------------------------------------------------


def test_template_payload_validation_and_html_escaping() -> None:
    listed = templates.list_templates()
    assert {item["id"] for item in listed} == {"departure_handbook", "a4_sheet"}
    handbook = next(item for item in listed if item["id"] == "departure_handbook")
    sheet = next(item for item in listed if item["id"] == "a4_sheet")
    assert handbook["targets"] == ["thermal_58", "a4"]
    assert sheet["targets"] == ["a4"]

    normalized = templates.validate_payload("departure_handbook", {})
    assert normalized["title"] == "冒险启程手册"
    assert normalized["learner"] == "冒险者"
    assert len(normalized["goals"]) >= 3
    normalized = templates.validate_payload(
        "departure_handbook", {"learner": "  小星  ", "goals": []}
    )
    assert normalized["learner"] == "小星"
    assert normalized["goals"] == []

    def _reason(template_id: str, payload: dict[str, Any]) -> str:
        with pytest.raises(TemplateError) as excinfo:
            templates.validate_payload(template_id, payload)
        return excinfo.value.reason

    assert _reason("departure_handbook", {"unknown": 1}) == "unknown_field"
    assert _reason("departure_handbook", {"title": 123}) == "field:title"
    assert _reason("departure_handbook", {"goals": "not-a-list"}) == "field:goals"
    assert _reason("departure_handbook", {"goals": ["x" * 121]}) == "field_too_long"
    assert _reason("departure_handbook", {"junk": "x" * (70 * 1024)}) == "payload_too_large"
    with pytest.raises(TemplateError) as excinfo:
        templates.ensure_target("a4_sheet", "thermal_58")
    assert excinfo.value.reason == "unsupported_target"
    with pytest.raises(TemplateError) as excinfo:
        templates.get_template("missing_template")
    assert excinfo.value.reason == "template_not_found"

    rendered = templates.render_a4(
        "a4_sheet",
        {
            "title": "<script>alert(1)</script>",
            "subtitle": "A & B <C>",
            "questions": ["<b>自建题一</b>", "自建题二"],
            "notes": '"引号" & <tag>',
        },
    )
    html_text = rendered["html"]
    assert html_text.startswith("<!DOCTYPE html>")
    assert "@page" in html_text and "size: A4" in html_text
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "A &amp; B &lt;C&gt;" in html_text
    assert "&lt;b&gt;自建题一&lt;/b&gt;" in html_text
    assert "<b>自建题一</b>" not in html_text
    assert "自建题二" in html_text
    assert rendered["sha256"] == hashlib.sha256(html_text.encode("utf-8")).hexdigest()
    assert rendered["byte_size"] == len(html_text.encode("utf-8"))

    handbook_html = templates.render_a4("departure_handbook", {"title": "A & B <C>"})["html"]
    assert "A &amp; B &lt;C&gt;" in handbook_html
    assert "A & B <C>" not in handbook_html
    assert "启程清单" in handbook_html


def test_pdf_unavailable_is_reported_honestly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(templates, "detect_pdf_browser", lambda: None)
    out_pdf = tmp_path / "out" / "doc.pdf"
    result = templates.html_to_pdf("<html><body>demo</body></html>", out_pdf)
    assert result == {
        "available": False,
        "generated": False,
        "reason": "chromium_not_found",
    }
    assert not out_pdf.exists()

    job_result = templates.render_job_result(
        "a4_sheet", "a4", {}, generate_pdf=True, pdf_out=out_pdf
    )
    assert job_result["pdf"] == {
        "available": False,
        "generated": False,
        "reason": "chromium_not_found",
    }
    assert job_result["pdf_browser_available"] is False
    assert not out_pdf.exists()
    assert templates.render_a4("a4_sheet", {})["pdf_browser_available"] is False


# ---------------------------------------------------------------------------
# HTTP：模板列表 / 预览
# ---------------------------------------------------------------------------


def test_print_templates_and_preview_api(
    env: dict[str, Path], client: TestClient, users: dict[str, dict[str, Any]]
) -> None:
    admin = users["admin"]["headers"]

    listed = client.get(f"{PRINT}/templates")
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [item["id"] for item in items] == ["departure_handbook", "a4_sheet"]
    assert items[0]["targets"] == ["thermal_58", "a4"]
    assert items[1]["targets"] == ["a4"]
    assert set(items[0]) == {"id", "name", "description", "targets"}

    _assert_error(
        client.post(
            f"{PRINT}/preview",
            json={"template_id": "departure_handbook", "target": "thermal_58", "payload": {}},
        ),
        401,
        "UNAUTHENTICATED",
    )
    _assert_error(
        client.post(
            f"{PRINT}/jobs",
            json={
                "template_id": "departure_handbook",
                "target": "thermal_58",
                "payload": {},
            },
        ),
        401,
        "UNAUTHENTICATED",
    )
    _assert_error(client.get(f"{PRINT}/jobs"), 401, "UNAUTHENTICATED")

    thermal_preview = client.post(
        f"{PRINT}/preview",
        headers=admin,
        json={
            "template_id": "departure_handbook",
            "target": "thermal_58",
            "payload": {"title": "启程预览", "goals": ["整理笔记", "早点休息"]},
        },
    )
    assert thermal_preview.status_code == 200, thermal_preview.text
    body = thermal_preview.json()
    assert body["template_id"] == "departure_handbook"
    assert body["target"] == "thermal_58"
    assert body["width_dots"] == 384
    assert body["height_dots"] > 0
    assert body["lines"][0] == "启程预览"
    assert any("早点休息" in line for line in body["lines"])
    raw = base64.b64decode(body["escpos_base64"])
    assert body["sha256"] == hashlib.sha256(raw).hexdigest()
    assert body["byte_size"] == len(raw)
    simulation = thermal.simulate_escpos(raw)
    assert simulation.bitmap_width_dots == 384
    assert simulation.bitmap_height_dots == body["height_dots"]
    assert simulation.init_seen and simulation.cut
    png = base64.b64decode(body["png_base64"])
    assert png.startswith(PNG_SIGNATURE)
    assert struct.unpack(">II", png[16:24]) == (384, body["height_dots"])
    # 预览不写任务与渲染文件
    assert client.get(f"{PRINT}/jobs", headers=admin).json()["items"] == []
    assert not (env["db_path"].parent / "print_out").exists()

    a4_preview = client.post(
        f"{PRINT}/preview",
        headers=admin,
        json={
            "template_id": "a4_sheet",
            "target": "a4",
            "payload": {
                "title": "<script>alert(1)</script>",
                "questions": ["自建题一", "自建题二"],
            },
        },
    )
    assert a4_preview.status_code == 200, a4_preview.text
    a4_body = a4_preview.json()
    assert a4_body["target"] == "a4"
    assert a4_body["html"].startswith("<!DOCTYPE html>")
    assert "<script>alert(1)</script>" not in a4_body["html"]
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in a4_body["html"]
    assert "自建题一" in a4_body["html"] and "@page" in a4_body["html"]
    assert a4_body["sha256"] == hashlib.sha256(a4_body["html"].encode("utf-8")).hexdigest()
    assert isinstance(a4_body["pdf_browser_available"], bool)
    assert a4_body["escpos_base64"] is None and a4_body["png_base64"] is None

    _assert_error(
        client.post(
            f"{PRINT}/preview",
            headers=admin,
            json={"template_id": "missing", "target": "thermal_58", "payload": {}},
        ),
        422,
        "PRINT_TEMPLATE_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{PRINT}/preview",
            headers=admin,
            json={"template_id": "a4_sheet", "target": "thermal_58", "payload": {}},
        ),
        422,
        "PRINT_TARGET_UNSUPPORTED",
    )
    error = _assert_error(
        client.post(
            f"{PRINT}/preview",
            headers=admin,
            json={
                "template_id": "departure_handbook",
                "target": "thermal_58",
                "payload": {"title": 123},
            },
        ),
        422,
        "PRINT_PAYLOAD_INVALID",
    )
    assert error["details"] == {"reason": "field:title"}
    error = _assert_error(
        client.post(
            f"{PRINT}/preview",
            headers=admin,
            json={
                "template_id": "departure_handbook",
                "target": "thermal_58",
                "payload": {"secret_field": "should-not-echo"},
            },
        ),
        422,
        "PRINT_PAYLOAD_INVALID",
    )
    assert error["details"] == {"reason": "unknown_field"}
    assert "should-not-echo" not in str(error)


# ---------------------------------------------------------------------------
# HTTP：打印任务幂等 / 渲染 / 列表 / 权限隔离
# ---------------------------------------------------------------------------


def test_print_jobs_idempotency_render_list_isolation(
    client: TestClient, users: dict[str, dict[str, Any]]
) -> None:
    admin = users["admin"]["headers"]
    member = users["member"]["headers"]
    admin_id = users["admin"]["id"]
    member_id = users["member"]["id"]

    payload = {"title": "幂等任务", "goals": ["先把笔记整理好"]}
    create_body = {
        "template_id": "departure_handbook",
        "target": "thermal_58",
        "payload": payload,
        "idempotency_key": "idem-001",
    }
    first = _create_job(client, admin, create_body)
    job_id = first["id"]
    assert job_id.startswith("pjob_")
    assert first["status"] == "queued"
    assert first["result"] is None and first["error"] is None
    assert first["payload"] == payload
    assert first["idempotency_key"] == "idem-001"
    assert first["created_by"] == admin_id
    assert first["started_at"] is None and first["finished_at"] is None
    assert first["created_at"] == first["updated_at"]

    # 同一用户同键重复提交（即使 payload 不同）→ 200 返回已有任务，不重置
    repeated = _create_job(
        client,
        admin,
        {**create_body, "payload": {"title": "changed"}},
        expected_status=200,
    )
    assert repeated["id"] == job_id
    assert repeated["status"] == "queued"
    assert repeated["payload"] == payload
    assert repeated["created_at"] == first["created_at"]
    assert repeated["updated_at"] == first["updated_at"]

    # 不同用户同键互不影响
    member_job = _create_job(client, member, create_body)
    assert member_job["id"] != job_id
    assert member_job["created_by"] == member_id
    # 不带幂等键每次新建
    no_key_body = {
        "template_id": "departure_handbook",
        "target": "a4",
        "payload": {"title": "无键任务"},
    }
    no_key_a = _create_job(client, admin, no_key_body)
    no_key_b = _create_job(client, admin, no_key_body)
    assert no_key_a["id"] != no_key_b["id"]
    assert no_key_a["idempotency_key"] is None

    # 渲染 admin 的 thermal 任务：queued → done
    rendered = client.post(f"{PRINT}/jobs/{job_id}/render", headers=admin)
    assert rendered.status_code == 200, rendered.text
    body = rendered.json()
    assert body["status"] == "done"
    assert body["error"] is None
    assert body["started_at"] is not None and body["finished_at"] is not None
    result = body["result"]
    assert result["width_dots"] == 384 and result["height_dots"] > 0
    assert result["byte_size"] == len(base64.b64decode(result["escpos_base64"]))
    raw = base64.b64decode(result["escpos_base64"])
    assert hashlib.sha256(raw).hexdigest() == result["sha256"]
    simulation = thermal.simulate_escpos(raw)
    assert simulation.bitmap_width_dots == 384
    assert simulation.bitmap_height_dots == result["height_dots"]
    result_sha = result["sha256"]
    finished_at = body["finished_at"]
    updated_at = body["updated_at"]

    # 再次渲染 done 任务：幂等返回原结果，不重写时间戳
    again = client.post(f"{PRINT}/jobs/{job_id}/render", headers=admin)
    assert again.status_code == 200, again.text
    again_body = again.json()
    assert again_body["status"] == "done"
    assert again_body["result"]["sha256"] == result_sha
    assert again_body["finished_at"] == finished_at
    assert again_body["updated_at"] == updated_at

    # 详情（创建者/admin）
    detail = client.get(f"{PRINT}/jobs/{job_id}", headers=admin)
    assert detail.status_code == 200
    assert detail.json()["result"]["sha256"] == result_sha
    assert detail.json()["payload"] == payload

    # 管理员列表：可见全部任务；列表项只有摘要字段
    admin_list = client.get(f"{PRINT}/jobs", headers=admin)
    assert admin_list.status_code == 200, admin_list.text
    admin_items = admin_list.json()["items"]
    assert job_id in [item["id"] for item in admin_items]
    assert member_job["id"] in [item["id"] for item in admin_items]
    for item in admin_items:
        assert set(item) == JOB_LIST_KEYS
        assert "payload" not in item and "result" not in item
    done_list = client.get(f"{PRINT}/jobs?status=done", headers=admin).json()["items"]
    assert [item["id"] for item in done_list] == [job_id]
    queued_a4 = client.get(
        f"{PRINT}/jobs?status=queued&target=a4&template_id=departure_handbook",
        headers=admin,
    ).json()["items"]
    assert {item["id"] for item in queued_a4} == {no_key_a["id"], no_key_b["id"]}
    assert all(item["status"] == "queued" and item["target"] == "a4" for item in queued_a4)

    page1 = client.get(f"{PRINT}/jobs?limit=1", headers=admin)
    assert page1.status_code == 200
    page1_body = page1.json()
    assert len(page1_body["items"]) == 1 and page1_body["next_cursor"]
    page2 = client.get(f"{PRINT}/jobs?limit=1&cursor={page1_body['next_cursor']}", headers=admin)
    assert page2.status_code == 200
    assert len(page2.json()["items"]) == 1
    assert page2.json()["items"][0]["id"] != page1_body["items"][0]["id"]
    _assert_error(client.get(f"{PRINT}/jobs?limit=0", headers=admin), 422, "VALIDATION_ERROR")
    _assert_error(
        client.get(f"{PRINT}/jobs?status=unknown", headers=admin), 422, "VALIDATION_ERROR"
    )

    # member 只看到自己的任务；对管理员的任务一律 404（不泄露存在性）
    member_list = client.get(f"{PRINT}/jobs", headers=member)
    assert member_list.status_code == 200
    assert [item["id"] for item in member_list.json()["items"]] == [member_job["id"]]
    for method, suffix in (
        ("get", ""),
        ("post", "/render"),
        ("post", "/cancel"),
    ):
        response = getattr(client, method)(f"{PRINT}/jobs/{job_id}{suffix}", headers=member)
        _assert_error(response, 404, "PRINT_JOB_NOT_FOUND")
    # member 可以渲染自己的任务
    member_rendered = client.post(f"{PRINT}/jobs/{member_job['id']}/render", headers=member)
    assert member_rendered.status_code == 200, member_rendered.text
    assert member_rendered.json()["status"] == "done"
    assert member_rendered.json()["result"]["width_dots"] == 384

    # 未知任务
    for method, suffix in (("get", ""), ("post", "/render"), ("post", "/cancel")):
        response = getattr(client, method)(f"{PRINT}/jobs/pjob_missing{suffix}", headers=admin)
        _assert_error(response, 404, "PRINT_JOB_NOT_FOUND")

    # 创建校验
    _assert_error(
        client.post(
            f"{PRINT}/jobs",
            headers=admin,
            json={"template_id": "nope", "target": "thermal_58", "payload": {}},
        ),
        422,
        "PRINT_TEMPLATE_NOT_FOUND",
    )
    _assert_error(
        client.post(
            f"{PRINT}/jobs",
            headers=admin,
            json={"template_id": "a4_sheet", "target": "thermal_58", "payload": {}},
        ),
        422,
        "PRINT_TARGET_UNSUPPORTED",
    )
    error = _assert_error(
        client.post(
            f"{PRINT}/jobs",
            headers=admin,
            json={
                "template_id": "departure_handbook",
                "target": "thermal_58",
                "payload": {"unknown": "x"},
            },
        ),
        422,
        "PRINT_PAYLOAD_INVALID",
    )
    assert error["details"] == {"reason": "unknown_field"}
    _assert_error(
        client.post(
            f"{PRINT}/jobs",
            headers=admin,
            json={
                "template_id": "departure_handbook",
                "target": "thermal_58",
                "payload": {},
                "extra": True,
            },
        ),
        422,
        "VALIDATION_ERROR",
    )
    _assert_error(
        client.post(
            f"{PRINT}/jobs",
            headers=admin,
            json={
                "template_id": "departure_handbook",
                "target": "thermal_58",
                "payload": {},
                "idempotency_key": "",
            },
        ),
        422,
        "VALIDATION_ERROR",
    )


# ---------------------------------------------------------------------------
# HTTP：取消 / 失败重试 / A4 渲染 / PDF 降级
# ---------------------------------------------------------------------------


def test_print_job_cancel_failure_retry_and_a4(
    env: dict[str, Path],
    client: TestClient,
    users: dict[str, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = users["admin"]["headers"]

    # 取消 queued 任务 → cancelled；重复取消幂等；取消后渲染 409；取消已完成 409
    queued = _create_job(
        client,
        admin,
        {
            "template_id": "departure_handbook",
            "target": "thermal_58",
            "payload": {"title": "待取消"},
        },
    )
    cancelled = client.post(f"{PRINT}/jobs/{queued['id']}/cancel", headers=admin)
    assert cancelled.status_code == 200, cancelled.text
    cancelled_body = cancelled.json()
    assert cancelled_body["status"] == "cancelled"
    assert cancelled_body["finished_at"] is not None
    assert cancelled_body["result"] is None
    again = client.post(f"{PRINT}/jobs/{queued['id']}/cancel", headers=admin)
    assert again.status_code == 200
    assert again.json()["status"] == "cancelled"
    assert again.json()["finished_at"] == cancelled_body["finished_at"]
    _assert_error(
        client.post(f"{PRINT}/jobs/{queued['id']}/render", headers=admin),
        409,
        "PRINT_JOB_NOT_RENDERABLE",
    )

    # 渲染失败：payload 在库中被改成非法类型 → 200 + status=failed + 安全短码
    failing = _create_job(
        client,
        admin,
        {
            "template_id": "departure_handbook",
            "target": "thermal_58",
            "payload": {"title": "正常标题"},
        },
    )
    conn = connect(env["db_path"])
    try:
        conn.execute(
            "UPDATE print_jobs SET payload_json = ? WHERE id = ?",
            ('{"title": 123}', failing["id"]),
        )
    finally:
        conn.close()
    failed_resp = client.post(f"{PRINT}/jobs/{failing['id']}/render", headers=admin)
    assert failed_resp.status_code == 200, failed_resp.text
    failed_body = failed_resp.json()
    assert failed_body["status"] == "failed"
    assert failed_body["error"] == "payload_invalid"
    assert failed_body["result"] is None
    assert failed_body["finished_at"] is not None
    assert "123" not in str(failed_body["error"])
    assert str(env["tmp"]) not in failed_resp.text

    # 修正 payload 后 failed → 重新渲染成功
    conn = connect(env["db_path"])
    try:
        conn.execute(
            "UPDATE print_jobs SET payload_json = ? WHERE id = ?",
            ('{"title": "修复后的标题"}', failing["id"]),
        )
    finally:
        conn.close()
    retried = client.post(f"{PRINT}/jobs/{failing['id']}/render", headers=admin)
    assert retried.status_code == 200, retried.text
    retried_body = retried.json()
    assert retried_body["status"] == "done"
    assert retried_body["error"] is None
    assert retried_body["result"]["width_dots"] == 384
    _assert_error(
        client.post(f"{PRINT}/jobs/{failing['id']}/cancel", headers=admin),
        409,
        "PRINT_JOB_NOT_CANCELLABLE",
    )

    # A4 任务默认不生成 PDF：HTML 结果 + pdf.generated=false
    a4_job = _create_job(
        client,
        admin,
        {
            "template_id": "a4_sheet",
            "target": "a4",
            "payload": {"title": "A4 任务", "questions": ["自建题一"]},
        },
    )
    a4_rendered = client.post(f"{PRINT}/jobs/{a4_job['id']}/render", headers=admin)
    assert a4_rendered.status_code == 200, a4_rendered.text
    a4_body = a4_rendered.json()
    assert a4_body["status"] == "done"
    assert a4_body["result"]["target"] == "a4"
    assert a4_body["result"]["html"].startswith("<!DOCTYPE html>")
    assert "自建题一" in a4_body["result"]["html"]
    assert a4_body["result"]["pdf"]["generated"] is False
    assert isinstance(a4_body["result"]["pdf"]["available"], bool)
    print_out = env["db_path"].parent / "print_out"
    assert list(print_out.glob("*.pdf")) == []

    # 请求 pdf=true 但本机无浏览器：如实报告不可用，不伪造 PDF
    monkeypatch.setattr(templates, "detect_pdf_browser", lambda: None)
    a4_pdf_job = _create_job(
        client,
        admin,
        {
            "template_id": "a4_sheet",
            "target": "a4",
            "payload": {"title": "无浏览器 PDF 任务"},
        },
    )
    pdf_rendered = client.post(f"{PRINT}/jobs/{a4_pdf_job['id']}/render?pdf=true", headers=admin)
    assert pdf_rendered.status_code == 200, pdf_rendered.text
    pdf_body = pdf_rendered.json()
    assert pdf_body["status"] == "done"
    assert pdf_body["result"]["pdf"] == {
        "available": False,
        "generated": False,
        "reason": "chromium_not_found",
    }
    assert pdf_body["result"]["html"].startswith("<!DOCTYPE html>")
    assert list(print_out.glob("*.pdf")) == []
    assert str(env["tmp"]) not in pdf_rendered.text
