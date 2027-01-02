"""构建「派蒙的冒险笔记」本地自建演示库（S3-F / v0.1 预览演示数据）。

流程（内容导入与业务数据写入全部走现有导入器、现有服务端 API 与现有 Worker；
不手改 SQLite 表里的任何业务行）：

1. 用 ``tools/import_template/import_entities.py`` 把 ``shared/samples/demo-pack/import/``
   （q1-import-v1，自建演示数据）导入到输出目录的 ``q1.db`` 与 ``files/``；
2. 通过服务端 HTTP API（FastAPI ``TestClient``，不启用网络端口）注册首个 admin 与第二个
   member，member 提交、admin 审核，把出处 / 知识节点 / 题目审到 ``approved``；
3. 用 ``tools/content_pack/import_content_pack.py`` 导入 ``content-pack/``（rubric、题型卡、
   题目关联），再把 rubric / 题型卡审到 ``approved``；member 调 API 创建 3 条新题型草稿、
   member 提交、admin 审到 ``approved``；
4. 读 ``shared/samples/demo-pack/seed/`` 的活动种子，通过 API 为两个演示账号补齐：教学路径、
   选题单、回响（含推进事件）、练习会话、批阅会话（含采分点与阅笺摘要）、个人笔记（含版本）
   与一份已发布的提示词模板；
5. 任务队列：``POST /jobs`` 创建任务，``ingest.recognize`` 经 ``JobWorker`` 真实执行一次
   失败（页面不存在）后达到最大尝试次数置 ``failed``，``noop`` 由 Worker 内置 handler 置
   ``done``，另留 1 条 ``queued`` 供展示；队列行均由服务端 Worker / API 写入；
6. 最后调 ``POST /backups`` 生成一份真实可校验的本地备份（落在 ``<out>/backups/``，随
   ``demo-data`` 一起分发，供「备份与恢复」页展示与校验）。

所有输出只写入 ``--out`` 指定目录（默认 ``.cache/demo-build/demo-data``，gitignored）。
全部内容为本项目自编，不含任何真实教辅、用户上传资料或个人信息。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = REPO_ROOT / "shared" / "samples" / "demo-pack"
IMPORT_DIR = DEMO_DIR / "import"
CONTENT_DIR = DEMO_DIR / "content-pack"
NEW_QUESTION_TYPES_FILE = DEMO_DIR / "new-question-types" / "new-question-types.jsonl"
SEED_DIR = DEMO_DIR / "seed"
DEFAULT_OUT = REPO_ROOT / ".cache" / "demo-build" / "demo-data"

VALIDATE_IMPORT_SCRIPT = (
    REPO_ROOT / "tools" / "import_template" / "validate_import_package.py"
)
IMPORT_SCRIPT = REPO_ROOT / "tools" / "import_template" / "import_entities.py"
VALIDATE_CONTENT_SCRIPT = (
    REPO_ROOT / "tools" / "content_pack" / "validate_content_pack.py"
)
IMPORT_CONTENT_SCRIPT = REPO_ROOT / "tools" / "content_pack" / "import_content_pack.py"

#: 演示账号（仅演示口令、非真实凭据；首个注册账号自动成为 admin）。
ADMIN_USERNAME = "demo_admin"
ADMIN_PASSWORD = "demo-admin-2027"
MEMBER_USERNAME = "demo_member"
MEMBER_PASSWORD = "demo-member-2027"
#: 演示账号的显示名（自然中文名；均为自编演示身份，不对应任何真实个人）。
ADMIN_DISPLAY_NAME = "陈知远"
MEMBER_DISPLAY_NAME = "苏小满"

#: 演示数据最低规模（自建演示包的实际数量）。
EXPECTED_QUESTIONS = 16
EXPECTED_KNOWLEDGE_NODES = 13
EXPECTED_KNOWLEDGE_EDGES = 18
EXPECTED_SOURCES = 4
EXPECTED_RUBRICS = 11
EXPECTED_QUESTION_TYPES = 4
EXPECTED_QUESTION_LINKS = 11
EXPECTED_NEW_QUESTION_TYPES = 3

#: 活动种子（seed/）写入后的期望规模（前 3 项来自 4 个审核资源的固定数量）。
EXPECTED_TEACHING_PATHS = 1
EXPECTED_SELECTION_SHEETS = 2
EXPECTED_SELECTION_SHEET_ITEMS = 11
EXPECTED_ECHO_ITEMS = 12
EXPECTED_ECHO_EVENTS = 32
EXPECTED_PRACTICE_SESSIONS = 4
EXPECTED_PRACTICE_ANSWERS = 16
EXPECTED_GRADING_SESSIONS = 4
EXPECTED_GRADING_POINTS = 14
EXPECTED_JOBS = 5
EXPECTED_NOTES = 6
EXPECTED_NOTE_VERSIONS = 7
EXPECTED_PROMPT_TEMPLATES = 1
EXPECTED_PROMPT_VERSIONS = 1
EXPECTED_BACKUP_FILES = 1

APPROVE_COMMENT = "内容准确，格式规范，同意通过。"

#: counts 输出用的表（键 → 固定表名白名单）。
COUNT_TABLES: tuple[tuple[str, str], ...] = (
    ("questions", "questions"),
    ("rubrics", "rubrics"),
    ("question_types", "question_types"),
    ("new_question_types", "new_question_types"),
    ("knowledge_nodes", "knowledge_nodes"),
    ("knowledge_edges", "knowledge_edges"),
    ("sources", "sources"),
    ("figures", "figures"),
    ("assets", "assets"),
    ("accounts", "users"),
    ("audit_logs", "audit_logs"),
    ("teaching_paths", "teaching_paths"),
    ("selection_sheets", "selection_sheets"),
    ("selection_sheet_items", "selection_sheet_items"),
    ("echo_items", "echo_items"),
    ("echo_events", "echo_events"),
    ("practice_sessions", "practice_sessions"),
    ("practice_answers", "practice_answers"),
    ("grading_sessions", "grading_sessions"),
    ("grading_points", "grading_points"),
    ("jobs", "jobs"),
    ("notes", "notes"),
    ("note_versions", "note_versions"),
    ("prompt_templates", "prompt_templates"),
    ("prompt_versions", "prompt_versions"),
)


class DemoBuildError(RuntimeError):
    """构建失败的受控错误：消息只含步骤/错误码，不含数据原文或内部堆栈。"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise DemoBuildError(f"演示数据文件格式不正确：{path.name}")
                rows.append(item)
    return rows


def _read_json(path: Path) -> Any:
    """读取 seed/ 下的单个 JSON 文件（UTF-8）。"""
    return json.loads(path.read_text(encoding="utf-8"))


def _run_tool(args: list[str], *, label: str) -> dict[str, Any]:
    """子进程调用现有校验器/导入器，解析最后一行 JSON 报告；失败只抛错误码。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    payload: dict[str, Any] | None = None
    text = proc.stdout.strip()
    if text:
        # 有的校验器输出单行 JSON，有的输出多行缩进 JSON；两种都按整体解析优先。
        candidates = [text, text.splitlines()[-1]]
        for candidate in candidates:
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                payload = parsed
                break
    if proc.returncode != 0 or payload is None or payload.get("ok") is not True:
        code = "TOOL_FAILED"
        if isinstance(payload, dict):
            errors = payload.get("errors")
            if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                code = str(errors[0].get("code", code))
        raise DemoBuildError(f"{label}失败（退出码 {proc.returncode}，错误码 {code}）")
    return payload


@contextmanager
def _server_env(db_path: Path, files_dir: Path) -> Iterator[None]:
    """临时把服务端配置指向输出目录；退出时恢复原环境变量。"""
    names = ("Q1_DB_PATH", "Q1_FILES_DIR")
    saved = {name: os.environ.get(name) for name in names}
    os.environ["Q1_DB_PATH"] = str(db_path)
    os.environ["Q1_FILES_DIR"] = str(files_dir)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _ensure_server_importable() -> None:
    server_dir = str(REPO_ROOT / "server")
    if server_dir not in sys.path:
        sys.path.insert(0, server_dir)


def _new_client() -> Any:
    """按当前环境变量新建服务端应用与 TestClient（调用方用 with 管理生命周期）。"""
    _ensure_server_importable()
    from app.main import create_app
    from fastapi.testclient import TestClient

    return TestClient(create_app())


def _api(
    client: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    expect: int,
    label: str,
) -> Any:
    kwargs: dict[str, Any] = {"headers": headers}
    if params is not None:
        kwargs["params"] = params
    if body is not None:
        kwargs["json"] = body
    response = client.request(method, path, **kwargs)
    if response.status_code != expect:
        code = ""
        try:
            data = response.json()
            if isinstance(data, dict) and isinstance(data.get("error"), dict):
                code = str(data["error"].get("code", ""))
        except ValueError:
            code = ""
        raise DemoBuildError(
            f"{label}失败（HTTP {response.status_code} {code}）".strip()
        )
    if not response.content:
        return None
    return response.json()


def _login(client: Any, username: str, password: str) -> dict[str, str]:
    payload = _api(
        client,
        "POST",
        "/api/v1/auth/login",
        body={"username": username, "password": password},
        expect=200,
        label=f"登录 {username}",
    )
    token = payload.get("token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise DemoBuildError(f"登录 {username} 未返回会话令牌")
    return {"Authorization": f"Bearer {token}"}


def _bootstrap_accounts(client: Any) -> tuple[dict[str, str], dict[str, str]]:
    """注册 demo_admin（首个 → admin）与 demo_member（→ member），返回两者 Bearer 头。"""
    admin = _api(
        client,
        "POST",
        "/api/v1/auth/register",
        body={
            "username": ADMIN_USERNAME,
            "password": ADMIN_PASSWORD,
            "display_name": ADMIN_DISPLAY_NAME,
        },
        expect=201,
        label="注册演示管理员",
    )
    if not isinstance(admin, dict) or admin.get("role") != "admin":
        raise DemoBuildError("首个注册账号没有获得 admin 角色")
    member = _api(
        client,
        "POST",
        "/api/v1/auth/register",
        body={
            "username": MEMBER_USERNAME,
            "password": MEMBER_PASSWORD,
            "display_name": MEMBER_DISPLAY_NAME,
        },
        expect=201,
        label="注册演示成员",
    )
    if not isinstance(member, dict) or member.get("role") != "member":
        raise DemoBuildError("第二个注册账号没有获得 member 角色")
    return (
        _login(client, ADMIN_USERNAME, ADMIN_PASSWORD),
        _login(client, MEMBER_USERNAME, MEMBER_PASSWORD),
    )


def _submit_and_approve(
    client: Any,
    target_type: str,
    target_id: str,
    *,
    admin_headers: dict[str, str],
    member_headers: dict[str, str],
) -> None:
    """member 提交审核 → admin 审核通过（真实走把关台状态机与审计）。"""
    submitted = _api(
        client,
        "POST",
        f"/api/v1/reviews/{target_type}/{target_id}/submit",
        headers=member_headers,
        expect=200,
        label=f"提交审核 {target_type}/{target_id}",
    )
    if not isinstance(submitted, dict) or submitted.get("status") != "pending_review":
        raise DemoBuildError(
            f"提交审核 {target_type}/{target_id} 后状态不是 pending_review"
        )
    decided = _api(
        client,
        "POST",
        f"/api/v1/reviews/{target_type}/{target_id}/decide",
        headers=admin_headers,
        body={"decision": "approved", "comment": APPROVE_COMMENT},
        expect=200,
        label=f"审核通过 {target_type}/{target_id}",
    )
    if not isinstance(decided, dict) or decided.get("status") != "approved":
        raise DemoBuildError(f"审核 {target_type}/{target_id} 后状态不是 approved")


def _counts(db_path: Path) -> dict[str, int]:
    """只读查询演示库各表行数（表名来自固定白名单），并把 WAL 合并回主库文件。"""
    conn = sqlite3.connect(str(db_path))
    try:
        counts = {
            key: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for key, table in COUNT_TABLES
        }
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
    finally:
        conn.close()
    # 合并后空的 -wal / -shm 残留文件不随演示库分发，保持 q1.db 为单文件可搬运。
    for suffix in ("-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
    return counts


# ---------------------------------------------------------------------------
# 读接口可见性核对
# ---------------------------------------------------------------------------


def _verify_visible(client: Any) -> None:
    """核对公开读接口在 status=approved 下能看到全部演示内容（预览可见性）。"""
    checks: tuple[tuple[str, dict[str, Any], int], ...] = (
        ("/api/v1/questions", {"status": "approved", "limit": 200}, EXPECTED_QUESTIONS),
        (
            "/api/v1/knowledge-nodes",
            {"status": "approved", "limit": 200},
            EXPECTED_KNOWLEDGE_NODES,
        ),
        ("/api/v1/knowledge-edges", {"limit": 200}, EXPECTED_KNOWLEDGE_EDGES),
        ("/api/v1/sources", {"status": "approved", "limit": 200}, EXPECTED_SOURCES),
        ("/api/v1/rubrics", {"status": "approved", "limit": 200}, EXPECTED_RUBRICS),
        (
            "/api/v1/question-types",
            {"status": "approved", "limit": 200},
            EXPECTED_QUESTION_TYPES,
        ),
        (
            "/api/v1/new-question-types",
            {"status": "approved", "limit": 200},
            EXPECTED_NEW_QUESTION_TYPES,
        ),
    )
    for path, params, expected in checks:
        payload = _api(
            client, "GET", path, params=params, body=None, expect=200, label=f"读取 {path}"
        )
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list) or len(items) != expected:
            raise DemoBuildError(
                f"读接口 {path} 返回数量与演示数据不一致（期望 {expected}）"
            )


# ---------------------------------------------------------------------------
# 活动种子（seed/）：教学路径 / 选题单 / 回响 / 练习 / 批阅 / 笔记 / 提示词
# ---------------------------------------------------------------------------


def _owner_headers(
    admin_headers: dict[str, str], member_headers: dict[str, str]
) -> dict[str, dict[str, str]]:
    """按 seed 文件中的 owner 键（admin/member）取对应 Bearer 头。"""
    return {"admin": admin_headers, "member": member_headers}


def _seed_activity(
    client: Any,
    *,
    admin_headers: dict[str, str],
    member_headers: dict[str, str],
) -> dict[str, Any]:
    """通过现有 HTTP API 为两个演示账号写入活动种子数据，返回关键 ID。"""
    owners = _owner_headers(admin_headers, member_headers)

    # --- 教学路径：admin 创建；可应用的先预览再应用（节点留下 normal/skip/pending 分布）
    path_seed = _read_json(SEED_DIR / "teaching_paths.json")
    path_owner = path_seed["owner"]
    path_ids: list[str] = []
    for spec in path_seed["paths"]:
        created = _api(
            client,
            "POST",
            "/api/v1/teaching-paths",
            headers=owners[path_owner],
            body=spec["request"],
            expect=201,
            label="创建教学路径",
        )
        path_id = created.get("id") if isinstance(created, dict) else None
        if not isinstance(path_id, str) or not path_id:
            raise DemoBuildError("创建教学路径后未返回 ID")
        preview = _api(
            client,
            "POST",
            f"/api/v1/teaching-paths/{path_id}/apply-preview",
            expect=200,
            label="预览教学路径",
        )
        if spec.get("apply"):
            applied = _api(
                client,
                "POST",
                f"/api/v1/teaching-paths/{path_id}/apply",
                headers=owners[path_owner],
                expect=200,
                label="应用教学路径",
            )
            if (
                not isinstance(applied, dict)
                or not isinstance(preview, dict)
                or applied.get("applied") != preview.get("would_change")
            ):
                raise DemoBuildError("教学路径应用计数与预览不一致")
        path_ids.append(path_id)

    # --- 选题单：每账号一张；逐题加入后更新为已组卷/草稿
    for spec in _read_json(SEED_DIR / "selection_sheets.json"):
        owner = spec["owner"]
        created = _api(
            client,
            "POST",
            "/api/v1/selection-sheets",
            headers=owners[owner],
            body={"title": spec["title"]},
            expect=201,
            label="创建选题单",
        )
        sheet_id = created.get("id") if isinstance(created, dict) else None
        if not isinstance(sheet_id, str) or not sheet_id:
            raise DemoBuildError("创建选题单后未返回 ID")
        for question_id in spec["question_ids"]:
            _api(
                client,
                "POST",
                f"/api/v1/selection-sheets/{sheet_id}/items",
                headers=owners[owner],
                body={"question_id": question_id},
                expect=200,
                label="向选题单加入题目",
            )
        _api(
            client,
            "PATCH",
            f"/api/v1/selection-sheets/{sheet_id}",
            headers=owners[owner],
            body={"status": spec["status"]},
            expect=200,
            label="更新选题单状态",
        )

    # --- 回响：加入（幂等新建）→ 逐阶推进 → 可选 PATCH 状态（dropped）
    for spec in _read_json(SEED_DIR / "echo_items.json"):
        owner = spec["owner"]
        created = _api(
            client,
            "POST",
            "/api/v1/echo/items",
            headers=owners[owner],
            body={
                "question_id": spec["question_id"],
                "source": spec["source"],
                "reason": spec["reason"],
            },
            expect=200,
            label="加入回响",
        )
        if not isinstance(created, dict) or created.get("created") is not True:
            raise DemoBuildError("回响种子条目未按预期新建")
        item = created.get("item")
        item_id = item.get("id") if isinstance(item, dict) else None
        if not isinstance(item_id, str) or not item_id:
            raise DemoBuildError("加入回响后未返回条目 ID")
        for step in spec.get("advances", []):
            advance_body: dict[str, Any] = {"passed": bool(step["passed"])}
            if step.get("note") is not None:
                advance_body["note"] = step["note"]
            _api(
                client,
                "POST",
                f"/api/v1/echo/items/{item_id}/advance",
                headers=owners[owner],
                body=advance_body,
                expect=200,
                label="推进回响阶段",
            )
        if spec.get("final_status") is not None:
            patch_body: dict[str, Any] = {"status": spec["final_status"]}
            if spec.get("final_reason") is not None:
                patch_body["reason"] = spec["final_reason"]
            _api(
                client,
                "PATCH",
                f"/api/v1/echo/items/{item_id}",
                headers=owners[owner],
                body=patch_body,
                expect=200,
                label="更新回响状态",
            )

    # --- 练习会话：作答（客观题自动判分）→ 已完成会话交卷；进行中会话保留 active
    for spec in _read_json(SEED_DIR / "practice_sessions.json"):
        owner = spec["owner"]
        created = _api(
            client,
            "POST",
            "/api/v1/practice/sessions",
            headers=owners[owner],
            body={
                "mode": spec["mode"],
                "title": spec["title"],
                "question_ids": spec["question_ids"],
            },
            expect=201,
            label="创建练习会话",
        )
        session_id = created.get("id") if isinstance(created, dict) else None
        if not isinstance(session_id, str) or not session_id:
            raise DemoBuildError("创建练习会话后未返回 ID")
        for answer in spec["answers"]:
            _api(
                client,
                "POST",
                f"/api/v1/practice/sessions/{session_id}/answers",
                headers=owners[owner],
                body={"question_id": answer["question_id"], "answer": answer["answer"]},
                expect=200,
                label="提交练习作答",
            )
        if spec.get("finish"):
            _api(
                client,
                "POST",
                f"/api/v1/practice/sessions/{session_id}/finish",
                headers=owners[owner],
                body={"echo_wrong": False},
                expect=200,
                label="练习交卷",
            )

    # --- 批阅会话：建会话（按内联 rubric 初始化为 pending）→ 阅笺摘要 → 逐点判定 →
    #     定稿 → 写回回响（幂等命中同题已有 active 条目，不新增回响条目）
    for spec in _read_json(SEED_DIR / "grading_sessions.json"):
        owner = spec["owner"]
        create_body: dict[str, Any] = {"question_id": spec["question_id"]}
        if spec.get("rubric_id") is not None:
            create_body["rubric_id"] = spec["rubric_id"]
        if spec.get("recognized_text") is not None:
            create_body["recognized_text"] = spec["recognized_text"]
        created = _api(
            client,
            "POST",
            "/api/v1/grading/sessions",
            headers=owners[owner],
            body=create_body,
            expect=201,
            label="创建批阅会话",
        )
        session_id = created.get("id") if isinstance(created, dict) else None
        if not isinstance(session_id, str) or not session_id:
            raise DemoBuildError("创建批阅会话后未返回 ID")
        if spec.get("summary") is not None:
            _api(
                client,
                "PATCH",
                f"/api/v1/grading/sessions/{session_id}",
                headers=owners[owner],
                body={"summary": spec["summary"]},
                expect=200,
                label="保存阅笺摘要",
            )
        for point in spec.get("points", []):
            _api(
                client,
                "POST",
                f"/api/v1/grading/sessions/{session_id}/points/{point['point_id']}",
                headers=owners[owner],
                body=point["judgement"],
                expect=200,
                label="判定采分点",
            )
        if spec.get("finalize"):
            _api(
                client,
                "POST",
                f"/api/v1/grading/sessions/{session_id}/finalize",
                headers=owners[owner],
                expect=200,
                label="定稿阅笺",
            )
        if spec.get("writeback"):
            written = _api(
                client,
                "POST",
                f"/api/v1/grading/sessions/{session_id}/writeback",
                headers=owners[owner],
                expect=200,
                label="写回回响",
            )
            if not isinstance(written, dict) or written.get("already_written") is not False:
                raise DemoBuildError("批阅写回回响未按预期关联已有条目")

    # --- 笔记：创建即写 v1 快照；updates 逐个 PATCH 追加版本快照
    for spec in _read_json(SEED_DIR / "notes.json"):
        owner = spec["owner"]
        create_body = {
            "title": spec["title"],
            "content": spec["content"],
            "source": spec["source"],
            "status": spec["status"],
        }
        if spec.get("node_id") is not None:
            create_body["node_id"] = spec["node_id"]
        created = _api(
            client,
            "POST",
            "/api/v1/notes",
            headers=owners[owner],
            body=create_body,
            expect=201,
            label="创建个人笔记",
        )
        note_id = created.get("id") if isinstance(created, dict) else None
        if not isinstance(note_id, str) or not note_id:
            raise DemoBuildError("创建个人笔记后未返回 ID")
        for update in spec.get("updates", []):
            _api(
                client,
                "PATCH",
                f"/api/v1/notes/{note_id}",
                headers=owners[owner],
                body=update,
                expect=200,
                label="更新个人笔记",
            )

    # --- 提示词模板（admin）：创建 v1 草稿 → 发布（不创建任何 provider / 路由 / 密钥）
    prompt_seed = _read_json(SEED_DIR / "prompts.json")
    prompt_owner = prompt_seed["owner"]
    prompt = _api(
        client,
        "POST",
        "/api/v1/admin/ai/prompts",
        headers=owners[prompt_owner],
        body=prompt_seed["template"],
        expect=201,
        label="创建提示词模板",
    )
    prompt_id = prompt.get("id") if isinstance(prompt, dict) else None
    if not isinstance(prompt_id, str) or not prompt_id:
        raise DemoBuildError("创建提示词模板后未返回 ID")
    published = _api(
        client,
        "POST",
        f"/api/v1/admin/ai/prompts/{prompt_id}/publish",
        headers=owners[prompt_owner],
        body={"version": prompt_seed["publish_version"]},
        expect=200,
        label="发布提示词版本",
    )
    if not isinstance(published, dict) or published.get("status") != "published":
        raise DemoBuildError("提示词版本发布后状态不是 published")

    return {"teaching_path_ids": path_ids, "prompt_template_id": prompt_id}


# ---------------------------------------------------------------------------
# 任务队列（POST /jobs + 现有 JobWorker）与本地备份（POST /backups）
# ---------------------------------------------------------------------------


def _run_worker_until_idle(
    db_path: Path,
    files_dir: Path,
    *,
    ingest_handlers: bool,
    max_rounds: int = 30,
) -> list[dict[str, Any]]:
    """用服务端现有 JobWorker 消费队列，返回每次 ``run_once`` 的回读结果。

    ``ingest_handlers=False``：使用 JobWorker 默认 handler（内置 ``noop``）；
    ``ingest_handlers=True``：注册录入管线的 ``ingest.recognize`` handler。
    """
    import asyncio

    _ensure_server_importable()
    from app.config import Settings
    from app.worker import JobWorker

    handlers = None
    if ingest_handlers:
        from app.ingest.handlers import make_ingest_handlers

        handlers = make_ingest_handlers(Settings(db_path=db_path, files_dir=files_dir))
    worker = JobWorker(str(db_path), handlers=handlers, max_attempts=3, backoff_base_s=0.0)

    async def _drain() -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for _ in range(max_rounds):
            job = await worker.run_once()
            if job is None:
                break
            results.append(dict(job))
        return results

    return asyncio.run(_drain())


def _seed_jobs(
    client: Any, db_path: Path, files_dir: Path
) -> tuple[list[str], str, str]:
    """创建 5 条任务并让 Worker 真实执行：3 条 done、1 条 failed（带 error）、1 条 queued。"""
    seed = _read_json(SEED_DIR / "jobs.json")

    done_ids: list[str] = []
    for payload in seed["done"]:
        created = _api(
            client,
            "POST",
            "/api/v1/jobs",
            body=payload,
            expect=201,
            label="创建队列自检任务",
        )
        job_id = created.get("id") if isinstance(created, dict) else None
        if not isinstance(job_id, str) or not job_id:
            raise DemoBuildError("创建队列任务后未返回 ID")
        done_ids.append(job_id)
    drained = _run_worker_until_idle(db_path, files_dir, ingest_handlers=False)
    if len(drained) != len(done_ids) or any(job.get("status") != "done" for job in drained):
        raise DemoBuildError("队列自检任务未全部成功完成")

    created_failed = _api(
        client,
        "POST",
        "/api/v1/jobs",
        body=seed["failed"],
        expect=201,
        label="创建识别任务",
    )
    failed_id = created_failed.get("id") if isinstance(created_failed, dict) else None
    if not isinstance(failed_id, str) or not failed_id:
        raise DemoBuildError("创建识别任务后未返回 ID")
    attempts = _run_worker_until_idle(db_path, files_dir, ingest_handlers=True)
    if (
        len(attempts) != 3
        or attempts[-1].get("id") != failed_id
        or attempts[-1].get("status") != "failed"
        or not attempts[-1].get("error")
    ):
        raise DemoBuildError("识别任务未按预期在重试后置为 failed")

    created_queued = _api(
        client,
        "POST",
        "/api/v1/jobs",
        body=seed["queued"],
        expect=201,
        label="创建排队识别任务",
    )
    queued_id = created_queued.get("id") if isinstance(created_queued, dict) else None
    if not isinstance(queued_id, str) or not queued_id:
        raise DemoBuildError("创建排队任务后未返回 ID")
    return [*done_ids, failed_id], failed_id, queued_id


def _seed_backup(client: Any, admin_headers: dict[str, str]) -> dict[str, Any]:
    """调用 ``POST /backups`` 生成一份真实可校验的本地备份（落在 ``<out>/backups``）。"""
    created = _api(
        client,
        "POST",
        "/api/v1/backups",
        headers=admin_headers,
        expect=201,
        label="创建本地备份",
    )
    if not isinstance(created, dict) or created.get("verified") is not True:
        raise DemoBuildError("本地备份创建后校验未通过")
    if not isinstance(created.get("id"), str) or not created["id"]:
        raise DemoBuildError("创建本地备份后未返回备份 ID")
    return created


# ---------------------------------------------------------------------------
# 活动数据读接口核对（两账号逐页可见性）
# ---------------------------------------------------------------------------


def _expect_dict(payload: Any, label: str) -> dict[str, Any]:
    """确认响应为 JSON 对象（统一错误信息不含响应原文）。"""
    if not isinstance(payload, dict):
        raise DemoBuildError(f"{label}返回格式不正确")
    return payload


def _expect_count(value: Any, expected: int, label: str) -> None:
    """确认计数与种子一致，否则抛受控错误。"""
    if value != expected:
        raise DemoBuildError(f"{label}与种子不一致（期望 {expected}）")


def _verify_activity(
    client: Any,
    *,
    admin_headers: dict[str, str],
    member_headers: dict[str, str],
) -> None:
    """用两账号真实读一遍活动数据，确认各页有内容且口径一致（任何缺口即构建失败）。"""
    admin = admin_headers
    member = member_headers

    def get(
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        expect: int = 200,
        label: str = "读取活动数据",
    ) -> dict[str, Any]:
        return _expect_dict(
            _api(client, "GET", path, headers=headers, params=params, expect=expect, label=label),
            label,
        )

    # ---- 教学路径（公开读）与知识节点上的 teaching_path 分布 ----
    paths = get("/api/v1/teaching-paths", params={"limit": 100}, label="读取教学路径")
    path_items = paths.get("items")
    if not isinstance(path_items, list):
        raise DemoBuildError("教学路径列表格式不正确")
    _expect_count(len(path_items), EXPECTED_TEACHING_PATHS, "教学路径数量")
    for item in path_items:
        preview = _expect_dict(
            _api(
                client,
                "POST",
                f"/api/v1/teaching-paths/{item['id']}/apply-preview",
                expect=200,
                label="预览教学路径",
            ),
            "教学路径预览",
        )
        if not isinstance(preview.get("nodes"), list) or len(preview["nodes"]) != 9:
            raise DemoBuildError("教学路径预览节点数量不符合预期（物理 9 个节点）")

    nodes = get(
        "/api/v1/knowledge-nodes",
        params={"status": "approved", "limit": 200},
        label="读取知识节点",
    )
    node_items = nodes.get("items")
    if not isinstance(node_items, list):
        raise DemoBuildError("知识节点列表格式不正确")
    _expect_count(len(node_items), EXPECTED_KNOWLEDGE_NODES, "知识节点数量")
    dist = {"normal": 0, "skip": 0, "pending": 0}
    for node in node_items:
        marker = node.get("teaching_path") if isinstance(node, dict) else None
        if marker in dist:
            dist[marker] += 1
    if dist != {"normal": 10, "skip": 2, "pending": 1}:
        raise DemoBuildError("知识节点教学路径分布与种子不一致")

    # ---- demo_admin：选题单、回响、练习、批阅、笔记、提示词、备份 ----
    admin_sheets = get(
        "/api/v1/selection-sheets",
        headers=admin,
        params={"limit": 50},
        label="读取管理员选题单",
    )
    admin_sheet_items = admin_sheets.get("items")
    if not isinstance(admin_sheet_items, list):
        raise DemoBuildError("选题单列表格式不正确")
    _expect_count(admin_sheets.get("total"), 1, "管理员选题单数量")
    _expect_count(len(admin_sheet_items), 1, "管理员选题单条目数")
    admin_sheet = admin_sheet_items[0]
    _expect_count(admin_sheet.get("item_count"), 7, "管理员选题单题目数")
    admin_sheet_detail = get(
        f"/api/v1/selection-sheets/{admin_sheet['id']}",
        headers=admin,
        label="读取管理员选题单详情",
    )
    if not isinstance(admin_sheet_detail.get("items"), list):
        raise DemoBuildError("选题单详情格式不正确")
    _expect_count(len(admin_sheet_detail["items"]), 7, "管理员选题单详情条目数")
    assembled = _expect_dict(
        _api(
            client,
            "POST",
            f"/api/v1/selection-sheets/{admin_sheet['id']}/assemble",
            headers=admin,
            expect=200,
            label="管理员组卷预览",
        ),
        "组卷预览",
    )
    _expect_count(assembled.get("question_count"), 7, "管理员组卷题量")
    if not isinstance(assembled.get("estimated_total_score"), (int, float)) or (
        assembled["estimated_total_score"] <= 0
    ):
        raise DemoBuildError("组卷总分估计缺失")

    admin_echo = get(
        "/api/v1/echo/items", headers=admin, params={"limit": 100}, label="读取管理员回响"
    )
    admin_echo_items = admin_echo.get("items")
    if not isinstance(admin_echo_items, list):
        raise DemoBuildError("回响列表格式不正确")
    _expect_count(admin_echo.get("total"), 8, "管理员回响总数")
    _expect_count(len(admin_echo_items), 8, "管理员回响条目数")
    admin_summary = get("/api/v1/echo/summary", headers=admin, label="读取管理员回响汇总")
    for key, expected in {
        "total": 8,
        "active": 7,
        "to_redo": 6,
        "pending": 1,
        "doing": 5,
        "mastered": 1,
        "dropped": 1,
    }.items():
        _expect_count(admin_summary.get(key), expected, f"管理员回响汇总 {key}")

    admin_practice = get(
        "/api/v1/practice/sessions",
        headers=admin,
        params={"limit": 50},
        label="读取管理员练习会话",
    )
    admin_ps_items = admin_practice.get("items")
    if not isinstance(admin_ps_items, list):
        raise DemoBuildError("练习会话列表格式不正确")
    _expect_count(admin_practice.get("total"), 2, "管理员练习会话数")
    _expect_count(len(admin_ps_items), 2, "管理员练习会话条目数")
    admin_ps_statuses = sorted(str(item.get("status")) for item in admin_ps_items)
    if admin_ps_statuses != ["active", "finished"]:
        raise DemoBuildError("管理员练习会话状态分布不符合预期")
    for item in admin_ps_items:
        detail = get(
            f"/api/v1/practice/sessions/{item['id']}",
            headers=admin,
            label="读取管理员练习详情",
        )
        answers = detail.get("answers")
        if not isinstance(answers, list):
            raise DemoBuildError("练习会话详情缺少作答列表")
        _expect_count(
            len(answers),
            5 if item.get("status") == "finished" else 3,
            "管理员练习作答数",
        )
        if len(detail.get("questions") or []) != len(item.get("question_ids") or []):
            raise DemoBuildError("练习会话题目数与 question_ids 不一致")

    admin_grading = get(
        "/api/v1/grading/sessions",
        headers=admin,
        params={"limit": 50},
        label="读取管理员批阅会话",
    )
    admin_gs_items = admin_grading.get("items")
    if not isinstance(admin_gs_items, list):
        raise DemoBuildError("批阅会话列表格式不正确")
    _expect_count(admin_grading.get("total"), 2, "管理员批阅会话数")
    _expect_count(len(admin_gs_items), 2, "管理员批阅会话条目数")
    if sorted(str(item.get("status")) for item in admin_gs_items) != ["draft", "finalized"]:
        raise DemoBuildError("管理员批阅会话状态分布不符合预期")
    for item in admin_gs_items:
        detail = get(
            f"/api/v1/grading/sessions/{item['id']}",
            headers=admin,
            label="读取管理员批阅详情",
        )
        points = detail.get("points")
        if not isinstance(points, list):
            raise DemoBuildError("批阅会话详情缺少采分点")
        _expect_count(len(points), 4, "管理员批阅采分点数")
        if item.get("status") == "finalized":
            if detail.get("score") != 5.0 or detail.get("full_score") != 10.0:
                raise DemoBuildError("管理员已定稿批阅分数不符合预期")
            if not detail.get("echo_item_id"):
                raise DemoBuildError("管理员已定稿批阅未关联回响条目")
        else:
            if detail.get("score") is not None:
                raise DemoBuildError("管理员草稿批阅不应有总分")
            if not any(isinstance(p, dict) and p.get("status") == "pending" for p in points):
                raise DemoBuildError("管理员草稿批阅缺少存疑采分点")

    admin_notes = get(
        "/api/v1/notes", headers=admin, params={"limit": 100}, label="读取管理员笔记"
    )
    admin_note_items = admin_notes.get("items")
    if not isinstance(admin_note_items, list):
        raise DemoBuildError("笔记列表格式不正确")
    _expect_count(len(admin_note_items), 3, "管理员笔记数")
    versioned = [
        item for item in admin_note_items if isinstance(item, dict) and item.get("version") == 2
    ]
    _expect_count(len(versioned), 1, "管理员双版本笔记数")
    versions = get(
        f"/api/v1/notes/{versioned[0]['id']}/versions",
        headers=admin,
        label="读取管理员笔记版本",
    )
    version_items = versions.get("items")
    if not isinstance(version_items, list):
        raise DemoBuildError("笔记版本列表格式不正确")
    _expect_count(len(version_items), 2, "管理员双版本笔记的版本数")

    prompts = get("/api/v1/admin/ai/prompts", headers=admin, label="读取提示词模板")
    prompt_items = prompts.get("items")
    if not isinstance(prompt_items, list):
        raise DemoBuildError("提示词模板列表格式不正确")
    _expect_count(len(prompt_items), EXPECTED_PROMPT_TEMPLATES, "提示词模板数")
    if prompt_items[0].get("active_version") != 1:
        raise DemoBuildError("提示词模板未启用已发布版本 v1")
    prompt_versions = get(
        f"/api/v1/admin/ai/prompts/{prompt_items[0]['id']}/versions",
        headers=admin,
        label="读取提示词版本",
    )
    version_rows = prompt_versions.get("items")
    if not isinstance(version_rows, list):
        raise DemoBuildError("提示词版本列表格式不正确")
    _expect_count(len(version_rows), EXPECTED_PROMPT_VERSIONS, "提示词版本数")
    if version_rows[0].get("status") != "published":
        raise DemoBuildError("提示词版本状态不是 published")
    providers = get("/api/v1/admin/ai/providers", headers=admin, label="读取 AI 提供方")
    routes = get("/api/v1/admin/ai/routes", headers=admin, label="读取模型路由")
    if (providers.get("items") or []) != [] or (routes.get("items") or []) != []:
        raise DemoBuildError("演示库不应预置 AI provider 或模型路由")

    backups = get(
        "/api/v1/backups", headers=admin, params={"limit": 50}, label="读取本地备份"
    )
    backup_items = backups.get("items")
    if not isinstance(backup_items, list):
        raise DemoBuildError("备份列表格式不正确")
    _expect_count(len(backup_items), EXPECTED_BACKUP_FILES, "本地备份记录数")
    verified = _api(
        client,
        "POST",
        "/api/v1/backups/verify",
        headers=admin,
        body={"id": backup_items[0]["id"]},
        expect=200,
        label="校验本地备份",
    )
    if not isinstance(verified, dict) or verified.get("valid") is not True:
        raise DemoBuildError("本地备份校验未通过")

    pending = get(
        "/api/v1/reviews/pending",
        headers=admin,
        params={"limit": 200},
        label="读取待审列表",
    )
    if (pending.get("items") or []) != []:
        raise DemoBuildError("演示库不应遗留待审对象")

    # ---- 任务队列（GET /jobs 公开）：2 个账号读到的都是同一份 5 条 ----
    for label, headers in (("管理员", admin), ("成员", member)):
        jobs = get("/api/v1/jobs", headers=headers, params={"limit": 100}, label=f"读取{label}任务队列")
        job_items = jobs.get("items")
        if not isinstance(job_items, list):
            raise DemoBuildError("任务列表格式不正确")
        _expect_count(len(job_items), EXPECTED_JOBS, f"{label}任务数")
        statuses = [str(item.get("status")) for item in job_items]
        _expect_count(statuses.count("done"), 3, f"{label} done 任务数")
        _expect_count(statuses.count("failed"), 1, f"{label} failed 任务数")
        _expect_count(statuses.count("queued"), 1, f"{label} queued 任务数")
        failed_jobs = [item for item in job_items if item.get("status") == "failed"]
        if not failed_jobs[0].get("error"):
            raise DemoBuildError("失败任务缺少 error 信息")
        if str(failed_jobs[0].get("error")).strip() == "Unknown job type: ingest.recognize":
            raise DemoBuildError("识别任务失败原因不是真实 handler 错误")

    # ---- demo_member：自己的选题单 / 回响 / 练习 / 批阅 / 笔记 ----
    member_sheets = get(
        "/api/v1/selection-sheets",
        headers=member,
        params={"limit": 50},
        label="读取成员选题单",
    )
    member_sheet_items = member_sheets.get("items")
    if not isinstance(member_sheet_items, list):
        raise DemoBuildError("成员选题单列表格式不正确")
    _expect_count(member_sheets.get("total"), 1, "成员选题单数量")
    member_sheet = member_sheet_items[0]
    _expect_count(member_sheet.get("item_count"), 4, "成员选题单题目数")
    member_sheet_detail = get(
        f"/api/v1/selection-sheets/{member_sheet['id']}",
        headers=member,
        label="读取成员选题单详情",
    )
    if not isinstance(member_sheet_detail.get("items"), list):
        raise DemoBuildError("成员选题单详情格式不正确")
    _expect_count(len(member_sheet_detail["items"]), 4, "成员选题单详情条目数")
    member_assembled = _expect_dict(
        _api(
            client,
            "POST",
            f"/api/v1/selection-sheets/{member_sheet['id']}/assemble",
            headers=member,
            expect=200,
            label="成员组卷预览",
        ),
        "成员组卷预览",
    )
    _expect_count(member_assembled.get("question_count"), 4, "成员组卷题量")

    member_echo = get(
        "/api/v1/echo/items", headers=member, params={"limit": 100}, label="读取成员回响"
    )
    member_echo_items = member_echo.get("items")
    if not isinstance(member_echo_items, list):
        raise DemoBuildError("成员回响列表格式不正确")
    _expect_count(member_echo.get("total"), 4, "成员回响总数")
    _expect_count(len(member_echo_items), 4, "成员回响条目数")
    member_summary = get("/api/v1/echo/summary", headers=member, label="读取成员回响汇总")
    for key, expected in {
        "total": 4,
        "active": 4,
        "to_redo": 3,
        "pending": 1,
        "doing": 2,
        "mastered": 1,
        "dropped": 0,
    }.items():
        _expect_count(member_summary.get(key), expected, f"成员回响汇总 {key}")

    member_practice = get(
        "/api/v1/practice/sessions",
        headers=member,
        params={"limit": 50},
        label="读取成员练习会话",
    )
    member_ps_items = member_practice.get("items")
    if not isinstance(member_ps_items, list):
        raise DemoBuildError("成员练习会话列表格式不正确")
    _expect_count(member_practice.get("total"), 2, "成员练习会话数")
    _expect_count(len(member_ps_items), 2, "成员练习会话条目数")
    if sorted(str(item.get("status")) for item in member_ps_items) != ["active", "finished"]:
        raise DemoBuildError("成员练习会话状态分布不符合预期")
    for item in member_ps_items:
        detail = get(
            f"/api/v1/practice/sessions/{item['id']}",
            headers=member,
            label="读取成员练习详情",
        )
        answers = detail.get("answers")
        if not isinstance(answers, list):
            raise DemoBuildError("成员练习会话详情缺少作答列表")
        _expect_count(
            len(answers),
            5 if item.get("status") == "finished" else 3,
            "成员练习作答数",
        )

    member_grading = get(
        "/api/v1/grading/sessions",
        headers=member,
        params={"limit": 50},
        label="读取成员批阅会话",
    )
    member_gs_items = member_grading.get("items")
    if not isinstance(member_gs_items, list):
        raise DemoBuildError("成员批阅会话列表格式不正确")
    _expect_count(member_grading.get("total"), 2, "成员批阅会话数")
    _expect_count(len(member_gs_items), 2, "成员批阅会话条目数")
    if sorted(str(item.get("status")) for item in member_gs_items) != ["draft", "finalized"]:
        raise DemoBuildError("成员批阅会话状态分布不符合预期")
    for item in member_gs_items:
        detail = get(
            f"/api/v1/grading/sessions/{item['id']}",
            headers=member,
            label="读取成员批阅详情",
        )
        points = detail.get("points")
        if not isinstance(points, list):
            raise DemoBuildError("成员批阅会话详情缺少采分点")
        if item.get("status") == "finalized":
            _expect_count(len(points), 4, "成员已定稿批阅采分点数")
            if detail.get("score") != 2.0 or detail.get("full_score") != 10.0:
                raise DemoBuildError("成员已定稿批阅分数不符合预期")
            if not detail.get("echo_item_id"):
                raise DemoBuildError("成员已定稿批阅未关联回响条目")
        else:
            _expect_count(len(points), 2, "成员草稿批阅采分点数")
            if detail.get("score") is not None:
                raise DemoBuildError("成员草稿批阅不应有总分")
            if not any(isinstance(p, dict) and p.get("status") == "pending" for p in points):
                raise DemoBuildError("成员草稿批阅缺少存疑采分点")

    member_notes = get(
        "/api/v1/notes", headers=member, params={"limit": 100}, label="读取成员笔记"
    )
    member_note_items = member_notes.get("items")
    if not isinstance(member_note_items, list):
        raise DemoBuildError("成员笔记列表格式不正确")
    _expect_count(len(member_note_items), 3, "成员笔记数")

    # ---- 权限与归属隔离（预期 403，不是故障；验证种子没有越权暴露） ----
    _api(
        client,
        "GET",
        "/api/v1/admin/ai/prompts",
        headers=member,
        expect=403,
        label="成员访问提示词管理应被拒绝",
    )
    _api(
        client,
        "GET",
        "/api/v1/backups",
        headers=member,
        expect=403,
        label="成员访问备份列表应被拒绝",
    )
    _api(
        client,
        "GET",
        f"/api/v1/selection-sheets/{admin_sheet['id']}",
        headers=member,
        expect=403,
        label="成员读取管理员选题单应被拒绝",
    )
    _api(
        client,
        "GET",
        f"/api/v1/echo/items/{admin_echo_items[0]['id']}",
        headers=member,
        expect=403,
        label="成员读取管理员回响应被拒绝",
    )

    # 成员可以访问公开读接口（待审列表为空）
    member_pending = get(
        "/api/v1/reviews/pending",
        headers=member,
        params={"limit": 200},
        label="读取成员待审列表",
    )
    if (member_pending.get("items") or []) != []:
        raise DemoBuildError("成员待审列表应为空")


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def build_demo_db(
    out_dir: str | os.PathLike[str], *, fresh: bool = False
) -> dict[str, Any]:
    """在 ``out_dir`` 生成自建演示库（``q1.db`` + ``files/``），返回结果字典。

    行为：``out_dir`` 已存在且 ``fresh=False`` → 返回 ``ok: false``（不覆盖）；``fresh=True``
    先清空 ``out_dir`` 再重建。任何失败返回 ``ok: false`` 与脱敏错误信息；成功返回
    ``ok: true``、输出路径、counts 与新题型 ID 列表。
    """
    out_path = Path(out_dir).expanduser()
    if not out_path.is_absolute():
        out_path = Path.cwd() / out_path
    out_path = out_path.resolve()
    if out_path.exists():
        if not fresh:
            return {
                "ok": False,
                "error": f"输出目录已存在：{out_path}（如需重建请加 --fresh）",
                "counts": {},
                "out": str(out_path),
            }
        if out_path.is_dir():
            shutil.rmtree(out_path)
        else:
            out_path.unlink()
    out_path.mkdir(parents=True, exist_ok=True)
    db_path = out_path / "q1.db"
    files_dir = out_path / "files"

    try:
        return _build(out_path, db_path, files_dir)
    except DemoBuildError as exc:
        return {"ok": False, "error": str(exc), "counts": {}, "out": str(out_path)}
    except Exception as exc:  # noqa: BLE001 - 构建脚本不向调用方泄露堆栈或数据原文
        return {
            "ok": False,
            "error": f"构建失败：{type(exc).__name__}",
            "counts": {},
            "out": str(out_path),
        }


def _build(out_path: Path, db_path: Path, files_dir: Path) -> dict[str, Any]:
    sources = _read_jsonl(IMPORT_DIR / "sources.jsonl")
    nodes = _read_jsonl(IMPORT_DIR / "knowledge_nodes.jsonl")
    edges = _read_jsonl(IMPORT_DIR / "knowledge_edges.jsonl")
    questions = _read_jsonl(IMPORT_DIR / "questions.jsonl")
    rubrics = _read_jsonl(CONTENT_DIR / "entities" / "rubrics.jsonl")
    qtypes = _read_jsonl(CONTENT_DIR / "entities" / "question_types.jsonl")
    links = _read_jsonl(CONTENT_DIR / "entities" / "question_links.jsonl")
    nqt_payloads = _read_jsonl(NEW_QUESTION_TYPES_FILE)

    if len(questions) != EXPECTED_QUESTIONS or len(nodes) != EXPECTED_KNOWLEDGE_NODES:
        raise DemoBuildError("演示数据规模与构建脚本预期不一致")
    if len(edges) != EXPECTED_KNOWLEDGE_EDGES or len(sources) != EXPECTED_SOURCES:
        raise DemoBuildError("演示数据规模与构建脚本预期不一致")
    if len(rubrics) != EXPECTED_RUBRICS or len(qtypes) != EXPECTED_QUESTION_TYPES:
        raise DemoBuildError("演示数据规模与构建脚本预期不一致")
    if (
        len(links) != EXPECTED_QUESTION_LINKS
        or len(nqt_payloads) != EXPECTED_NEW_QUESTION_TYPES
    ):
        raise DemoBuildError("演示数据规模与构建脚本预期不一致")

    # 1) 校验并导入 q1-import-v1 自建演示导入包（题目/节点/出处均为 draft）
    import_check = _run_tool(
        [str(VALIDATE_IMPORT_SCRIPT), str(IMPORT_DIR)], label="校验导入包"
    )
    check_counts = import_check.get("counts", {})
    if (
        not isinstance(check_counts, dict)
        or check_counts.get("questions") != EXPECTED_QUESTIONS
        or check_counts.get("knowledge_nodes") != EXPECTED_KNOWLEDGE_NODES
        or check_counts.get("knowledge_edges") != EXPECTED_KNOWLEDGE_EDGES
        or check_counts.get("sources") != EXPECTED_SOURCES
    ):
        raise DemoBuildError("导入包校验计数与预期不一致")
    import_stats = _run_tool(
        [
            str(IMPORT_SCRIPT),
            "--package",
            str(IMPORT_DIR),
            "--db",
            str(db_path),
            "--files-dir",
            str(files_dir),
        ],
        label="导入演示导入包",
    )
    imported = import_stats.get("imported", {})
    if not isinstance(imported, dict):
        raise DemoBuildError("导入器输出格式不正确")
    if (
        imported.get("questions") != EXPECTED_QUESTIONS
        or imported.get("knowledge_nodes") != EXPECTED_KNOWLEDGE_NODES
        or imported.get("knowledge_edges") != EXPECTED_KNOWLEDGE_EDGES
        or imported.get("sources") != EXPECTED_SOURCES
    ):
        raise DemoBuildError("导入器写入计数与预期不一致")

    # 2) 注册演示账号；把关台：member 提交 → admin 审核，把出处/节点/题目审到 approved
    with _server_env(db_path, files_dir):
        with _new_client() as client:
            admin_headers, member_headers = _bootstrap_accounts(client)
            for source in sources:
                _submit_and_approve(
                    client,
                    "source",
                    str(source["id"]),
                    admin_headers=admin_headers,
                    member_headers=member_headers,
                )
            for node in nodes:
                _submit_and_approve(
                    client,
                    "knowledge_node",
                    str(node["id"]),
                    admin_headers=admin_headers,
                    member_headers=member_headers,
                )
            for question in questions:
                _submit_and_approve(
                    client,
                    "question",
                    str(question["id"]),
                    admin_headers=admin_headers,
                    member_headers=member_headers,
                )

        # 3) 题目已 approved 后：校验并导入 q1-content-v1 内容补全包（rubric/题型卡为 draft）
        content_check = _run_tool(
            [str(VALIDATE_CONTENT_SCRIPT), str(CONTENT_DIR), "--db", str(db_path)],
            label="校验内容补全包",
        )
        content_counts = content_check.get("counts", {})
        if (
            not isinstance(content_counts, dict)
            or content_check.get("db_checked") is not True
        ):
            raise DemoBuildError("内容补全包校验未通过数据库引用检查")
        if (
            content_counts.get("rubrics") != EXPECTED_RUBRICS
            or content_counts.get("question_types") != EXPECTED_QUESTION_TYPES
            or content_counts.get("question_links") != EXPECTED_QUESTION_LINKS
        ):
            raise DemoBuildError("内容补全包校验计数与预期不一致")
        content_stats = _run_tool(
            [
                str(IMPORT_CONTENT_SCRIPT),
                "--package",
                str(CONTENT_DIR),
                "--db",
                str(db_path),
            ],
            label="导入内容补全包",
        )
        content_imported = content_stats.get("imported", {})
        if not isinstance(content_imported, dict):
            raise DemoBuildError("内容包导入器输出格式不正确")
        if (
            content_imported.get("rubrics") != EXPECTED_RUBRICS
            or content_imported.get("question_types") != EXPECTED_QUESTION_TYPES
            or content_imported.get("question_links") != EXPECTED_QUESTION_LINKS
        ):
            raise DemoBuildError("内容包导入计数与预期不一致")

        # 4) 审核 rubric / 题型卡 → approved；member 创建新题型草稿 → 提交 → admin 审批
        with _new_client() as client:
            admin_headers = _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
            member_headers = _login(client, MEMBER_USERNAME, MEMBER_PASSWORD)
            for rubric in rubrics:
                _submit_and_approve(
                    client,
                    "rubric",
                    str(rubric["id"]),
                    admin_headers=admin_headers,
                    member_headers=member_headers,
                )
            for qtype in qtypes:
                _submit_and_approve(
                    client,
                    "question_type",
                    str(qtype["id"]),
                    admin_headers=admin_headers,
                    member_headers=member_headers,
                )
            new_question_type_ids: list[str] = []
            for payload in nqt_payloads:
                created = _api(
                    client,
                    "POST",
                    "/api/v1/new-question-types",
                    headers=member_headers,
                    body=payload,
                    expect=201,
                    label="创建新题型草稿",
                )
                if not isinstance(created, dict) or created.get("status") != "draft":
                    raise DemoBuildError("新题型创建后状态不是 draft")
                nqt_id = created.get("id")
                if not isinstance(nqt_id, str) or not nqt_id:
                    raise DemoBuildError("新题型创建后未返回 ID")
                new_question_type_ids.append(nqt_id)
                _submit_and_approve(
                    client,
                    "new_question_type",
                    nqt_id,
                    admin_headers=admin_headers,
                    member_headers=member_headers,
                )
            _verify_visible(client)
            # 5) 活动种子：教学路径 / 选题单 / 回响 / 练习 / 批阅 / 笔记 / 提示词
            activity = _seed_activity(
                client,
                admin_headers=admin_headers,
                member_headers=member_headers,
            )
            # 6) 任务队列（POST /jobs + 现有 JobWorker）与本地备份（POST /backups）
            job_ids, failed_job_id, queued_job_id = _seed_jobs(client, db_path, files_dir)
            backup = _seed_backup(client, admin_headers)
            # 7) 两个账号重新读一遍活动数据（数量、状态、归属隔离、备份可校验）
            _verify_activity(
                client,
                admin_headers=admin_headers,
                member_headers=member_headers,
            )

    counts = _counts(db_path)
    backup_files = sorted((out_path / "backups").glob("q1-backup-*.zip"))
    if len(backup_files) != EXPECTED_BACKUP_FILES:
        raise DemoBuildError(
            f"本地备份文件数不符合预期（期望 {EXPECTED_BACKUP_FILES} 实际 {len(backup_files)}）"
        )
    expected = {
        "questions": EXPECTED_QUESTIONS,
        "rubrics": EXPECTED_RUBRICS,
        "question_types": EXPECTED_QUESTION_TYPES,
        "new_question_types": EXPECTED_NEW_QUESTION_TYPES,
        "knowledge_nodes": EXPECTED_KNOWLEDGE_NODES,
        "knowledge_edges": EXPECTED_KNOWLEDGE_EDGES,
        "sources": EXPECTED_SOURCES,
        "accounts": 2,
        "figures": 1,
        "assets": 1,
        "teaching_paths": EXPECTED_TEACHING_PATHS,
        "selection_sheets": EXPECTED_SELECTION_SHEETS,
        "selection_sheet_items": EXPECTED_SELECTION_SHEET_ITEMS,
        "echo_items": EXPECTED_ECHO_ITEMS,
        "echo_events": EXPECTED_ECHO_EVENTS,
        "practice_sessions": EXPECTED_PRACTICE_SESSIONS,
        "practice_answers": EXPECTED_PRACTICE_ANSWERS,
        "grading_sessions": EXPECTED_GRADING_SESSIONS,
        "grading_points": EXPECTED_GRADING_POINTS,
        "jobs": EXPECTED_JOBS,
        "notes": EXPECTED_NOTES,
        "note_versions": EXPECTED_NOTE_VERSIONS,
        "prompt_templates": EXPECTED_PROMPT_TEMPLATES,
        "prompt_versions": EXPECTED_PROMPT_VERSIONS,
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            raise DemoBuildError(
                f"演示库计数不符：{key} 期望 {value} 实际 {counts.get(key)}"
            )
    return {
        "ok": True,
        "out": str(out_path),
        "db": str(db_path),
        "files_dir": str(files_dir),
        "counts": counts,
        "new_question_type_ids": new_question_type_ids,
        "accounts": {"admin": ADMIN_USERNAME, "member": MEMBER_USERNAME},
        "seed": {
            "teaching_path_ids": activity["teaching_path_ids"],
            "prompt_template_id": activity["prompt_template_id"],
            "job_ids": job_ids,
            "failed_job_id": failed_job_id,
            "queued_job_id": queued_job_id,
            "backup_id": backup["id"],
            "backup_files": [path.name for path in backup_files],
        },
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build_demo_db.py",
        description="把 shared/samples/demo-pack 的自建演示数据构建为演示库（q1.db + files/）。",
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help="输出目录（默认 .cache/demo-build/demo-data；生成 q1.db 与 files/）",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="输出目录已存在时先删除再重建；不加时输出目录已存在直接报错（不覆盖）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = build_demo_db(args.out, fresh=bool(args.fresh))
    if result.get("ok") is True:
        print(
            json.dumps(
                {
                    "out": result.get("out"),
                    "db": result.get("db"),
                    "files_dir": result.get("files_dir"),
                    "counts": result.get("counts"),
                    "new_question_type_ids": result.get("new_question_type_ids"),
                },
                ensure_ascii=False,
            )
        )
        print("ok: true")
        return 0
    print(json.dumps({"error": result.get("error", "构建失败")}, ensure_ascii=False))
    print("ok: false")
    return 1


if __name__ == "__main__":
    sys.exit(main())
