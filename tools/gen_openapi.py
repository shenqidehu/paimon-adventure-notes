"""从 FastAPI 运行时生成静态 OpenAPI 契约（``shared/openapi/q1-server-v1.yaml``）。

用法::

    .\\.venv\\Scripts\\python.exe tools/gen_openapi.py
    .\\.venv\\Scripts\\python.exe tools/gen_openapi.py --check
    .\\.venv\\Scripts\\python.exe tools/gen_openapi.py --out <path>

生成流程：调用 ``app.main.create_app().openapi()``（运行时已把 422 统一为
``ErrorResponse``），在运行时文档基础上补充静态文档层面的内容（info 描述、servers、
tags、每个操作的 404 引用），再用 PyYAML 输出稳定格式（UTF-8、LF、无时间戳，可重跑
幂等）。静态 YAML 的 ``paths`` × methods 与运行时完全一致；本脚本只生成契约文档，
不启动服务、不读写数据库。``--check`` 只比较不写文件，不一致时退出码 1。
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
SERVER_DIR: Path = REPO_ROOT / "server"
DEFAULT_OUT: Path = REPO_ROOT / "shared" / "openapi" / "q1-server-v1.yaml"

if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

_OPENAPI_METHODS: frozenset[str] = frozenset(
    {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
)

STATIC_DESCRIPTION = (
    "S1/S2/S3 服务端 API 契约（2026-12-29 契约补齐；2026-12-30 增补 rubrics / "
    "question-types 读接口；2026-12-31 S3 增补内容草稿写接口、待审摘要、"
    "教学路径 apply 预览、知识总结卡与个人笔记、备份/恢复 HTTP 与打印基础、"
    "AI 配置/提示词版本/记忆/项目级基线；S3-D 增补回响四阶、练习会话、批阅台、"
    "选题单组卷与新题型落库；S3 收尾增补服务端受控 AI 对话 POST /api/v1/ai/chat"
    "（按任务路由调用管理员配置的 OpenAI 兼容 provider；密钥只在内存中）与管理员脱敏"
    "用量查询 GET /api/v1/admin/ai/usage；S3-D 及 S3 后置收口：全部 cursor 分页列表"
    "统一返回 total（COUNT(*) 全量计数，不受分页影响），待审列表附带提交人"
    "（submitted_by / submitted_by_name），新题型公开读只返回审核通过类状态"
    "（创建者可见本人草稿、管理员可见全部）；"
    "S3-V 后置收口增补管理员账户管理 GET/PATCH /api/v1/admin/users；"
    "AI 对话增加成本/并发/账号限流与出网 allowlist 默认拒绝、执行器整体 deadline、"
    "已发布提示词模板与项目级基线注入；rubric 审核通过后回写引用题目的内联 rubric；"
    "与运行时 create_app().openapi() 的 paths × methods 完全一致）。\n"
    "覆盖 20 组路由共 158 个 HTTP 操作：health/capabilities（meta）、sources、"
    "knowledge（知识节点/关系、总结卡与聚合）、questions、rubrics、question-types、"
    "reviews、jobs、auth（含 /admin/users 账户管理）、ingest（assets/figures/ingest）、teaching-paths、"
    "notes、backups、print、ai（admin/ai、/ai/baseline、/me/memories）、"
    "echo、practice、grading、selection-sheets、new-question-types；"
    "接口前缀 /api/v1。\n"
    '统一错误格式为 {"error": {"code": "STRING_CODE", "message": "human readable", '
    '"details": {}}}；请求参数校验失败（422）统一引用 ErrorResponse。\n'
    "rubrics 与 question-types 在公开只读列表/详情（id 升序游标分页）基础上，"
    "S3 新增草稿写接口（POST 创建 / PATCH 更新；status 仅经把关台流转）；"
    "批量导入由 q1-content-v1 内容补全包导入器负责，"
    "审核走 /api/v1/reviews/{target_type}/{target_id}/submit|decide。\n"
    "自建实例（self_hosted）的 upstream_publish 恒为 false；仅官方实例（official）"
    "可在显式配置后允许推送主库。\n"
    "本项目为个人非商业开源项目，与原神、米哈游及其关联公司无关。"
)

SERVERS: list[dict[str, str]] = [
    {"url": "http://127.0.0.1:8000", "description": "本机默认开发地址"},
]

TAGS: list[dict[str, str]] = [
    {"name": "meta", "description": "实例状态与能力协商（health / capabilities）"},
    {"name": "sources", "description": "出处簿：出处条目 CRUD、核验记录追加与过滤分页"},
    {
        "name": "knowledge",
        "description": "知识库：知识节点与知识关系（前置/后继/包含等）",
    },
    {"name": "questions", "description": "题库：题目 CRUD、内容哈希去重与变式关系"},
    {
        "name": "rubrics",
        "description": "评分细则：公开读 + 草稿写（POST/PATCH；经把关台；需 Bearer）",
    },
    {
        "name": "question-types",
        "description": "题型卡：公开读 + 草稿写（POST/PATCH；经把关台；需 Bearer）",
    },
    {"name": "reviews", "description": "把关台：提交/审核/归档/撤回与审计日志查询"},
    {"name": "jobs", "description": "任务队列：创建、查询、取消与重试"},
    {"name": "auth", "description": "本地账户与会话：注册、登录、退出与当前用户"},
    {
        "name": "ingest",
        "description": "录入管线：资产、题目图像、批次/页面/条目、识别、校对与提交",
    },
    {"name": "teaching-paths", "description": "教学路径配置：CRUD 与应用到知识节点"},
    {
        "name": "notes",
        "description": "个人笔记与版本历史（按账号隔离；AI 修改降级草稿）",
    },
    {
        "name": "backups",
        "description": "本地备份与恢复（仅 admin；备份仅本地；恢复需确认）",
    },
    {
        "name": "print",
        "description": "打印任务与模板：58mm 热敏/ESC-POS 模拟器、A4 模板、任务幂等",
    },
    {
        "name": "ai",
        "description": (
            "服务端 AI 配置（仅 admin；密钥只掩码/环境引用）、提示词版本化、"
            "记忆（按账号隔离）、项目级基线（只读/红线不可覆盖）、受控对话执行"
            "（POST /ai/chat 需登录，按任务路由调用已配置 provider）与脱敏用量查询"
            "（仅 admin）"
        ),
    },
    {
        "name": "echo",
        "description": "回响：错题四阶重做（加入幂等、推进/回落、按账号隔离）",
    },
    {
        "name": "practice",
        "description": "练习会话：热身小练/回响/专注（抽题、作答、交卷汇总）",
    },
    {
        "name": "grading",
        "description": "批阅台：阅笺、逐采分点人工定夺、定稿与回写回响",
    },
    {
        "name": "selection-sheets",
        "description": "卷轴工坊：选题单、条目与分类成套（组卷只读）",
    },
    {
        "name": "new-question-types",
        "description": (
            "新题型落库：公开读（仅审核通过类状态；创建者可见本人草稿、管理员可见全部）"
            " + 草稿写（status 经把关台；需 Bearer）"
        ),
    },
]

NOT_FOUND_RESPONSE: dict[str, Any] = {
    "description": "未匹配路径或资源不存在（统一错误格式）",
    "content": {
        "application/json": {
            "schema": {"$ref": "#/components/schemas/ErrorResponse"},
        }
    },
}


class _LiteralDumper(yaml.SafeDumper):
    """安全 YAML 输出器：多行文本用 ``|`` 块标量，保留可读性与稳定 diff。"""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_LiteralDumper.add_representer(str, _represent_str)


def build_static_openapi() -> dict[str, Any]:
    """构造静态 OpenAPI 文档（基于运行时 schema，补静态文档字段与 404 引用）。"""
    from app.main import create_app

    runtime = create_app().openapi()
    schema: dict[str, Any] = copy.deepcopy(runtime)
    runtime_info: dict[str, Any] = schema.get("info", {})
    schema["info"] = {
        "title": runtime_info.get("title", "派蒙的冒险笔记 服务端"),
        "version": runtime_info.get("version", "0.1.0"),
        "description": STATIC_DESCRIPTION,
    }
    paths: dict[str, Any] = schema.setdefault("paths", {})
    for path_item in paths.values():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method not in _OPENAPI_METHODS or not isinstance(operation, dict):
                continue
            responses: dict[str, Any] = operation.setdefault("responses", {})
            responses.setdefault("404", {"$ref": "#/components/responses/NotFound"})
    components: dict[str, Any] = schema.setdefault("components", {})
    component_responses: dict[str, Any] = components.setdefault("responses", {})
    component_responses["NotFound"] = copy.deepcopy(NOT_FOUND_RESPONSE)
    return {
        "openapi": schema["openapi"],
        "info": schema["info"],
        "servers": copy.deepcopy(SERVERS),
        "tags": copy.deepcopy(TAGS),
        "paths": paths,
        "components": components,
    }


def render_yaml(schema: dict[str, Any]) -> str:
    """用稳定格式渲染 YAML 文本（保留插入顺序、UTF-8 原文、不折行）。"""
    text: str = yaml.dump(
        schema,
        Dumper=_LiteralDumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
        line_break="\n",
    )
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="从 FastAPI 运行时生成静态 OpenAPI 契约（q1-server-v1.yaml）。"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="输出 YAML 路径（默认 shared/openapi/q1-server-v1.yaml）。",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只校验现有文件与生成结果是否一致（不写文件）；不一致退出码 1。",
    )
    args = parser.parse_args(argv)
    text = render_yaml(build_static_openapi())
    out_path: Path = args.out
    if args.check:
        if not out_path.exists():
            print(f"OpenAPI check failed: {out_path} does not exist")
            return 1
        current = out_path.read_bytes().decode("utf-8")
        if current != text:
            print(
                f"OpenAPI check failed: {out_path} is out of date; rerun tools/gen_openapi.py"
            )
            return 1
        print(f"OpenAPI check passed: {out_path}")
        return 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(text.encode("utf-8"))
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
