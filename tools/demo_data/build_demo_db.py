"""构建「派蒙的冒险笔记」本地自建演示库（S3-F 双端 v0.1 预览版演示数据）。

做三件事（全部真实走现有导入器与现有服务端 API，不手改 SQLite 状态）：

1. 用 ``tools/import_template/import_entities.py`` 把 ``shared/samples/demo-pack/import/``
   （q1-import-v1，自建演示数据）导入到输出目录的 ``q1.db`` 与 ``files/``；
2. 通过服务端 HTTP API（FastAPI ``TestClient``，不启用网络端口）注册首个 admin 与第二个
   member，member 提交、admin 审核，把出处 / 知识节点 / 题目审到 ``approved``；
3. 用 ``tools/content_pack/import_content_pack.py`` 导入 ``content-pack/``（rubric、题型卡、
   题目关联），再把 rubric / 题型卡审到 ``approved``；最后 member 调 API 创建 3 条自建
   新题型草稿、member 提交、admin 审到 ``approved``。

输出目录只应指向本地可丢弃的位置（默认 ``.cache/demo-build/demo-data``，gitignored）。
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

#: 演示数据最低规模（自建演示包的实际数量）。
EXPECTED_QUESTIONS = 16
EXPECTED_KNOWLEDGE_NODES = 13
EXPECTED_KNOWLEDGE_EDGES = 18
EXPECTED_SOURCES = 4
EXPECTED_RUBRICS = 11
EXPECTED_QUESTION_TYPES = 4
EXPECTED_QUESTION_LINKS = 11
EXPECTED_NEW_QUESTION_TYPES = 3

APPROVE_COMMENT = "演示数据：自建内容审核通过"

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
    body: dict[str, Any] | None = None,
    expect: int,
    label: str,
) -> Any:
    kwargs: dict[str, Any] = {"headers": headers}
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
            "display_name": "演示管理员",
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
            "display_name": "演示成员",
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
        payload = _api(client, "GET", path, body=None, expect=200, label=f"读取 {path}")
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list) or len(items) != expected:
            raise DemoBuildError(
                f"读接口 {path} 返回数量与演示数据不一致（期望 {expected}）"
            )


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

    counts = _counts(db_path)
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
