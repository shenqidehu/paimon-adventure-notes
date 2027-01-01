"""项目级 AI 基线 ``AIBaselinePackage`` 的只读校验与加载。

加载器读取 AI 契约第 3.1 节的字段并做结构校验；返回不可变封装（每次 ``to_dict()``
都给出新的深拷贝，调用方无法改动加载结果）。规则：

- ``signature`` 为空、缺失或含占位符 ``REPLACE_ME`` 一律拒绝。
- 配置了 ``Q1_AI_BASELINE_HMAC_KEY`` 时，用 ``hmac-sha256:<hex>`` 对去掉 ``signature``
  后的规范化 JSON 验签，不匹配拒绝。
- 未配置验签密钥时，只有随服务端代码发布的内置基线（``trust="bundled"``）可加载，
  并标记 ``signature_verified=False``；外部来源的包一律拒绝。
- 项目级种子记忆 ``readonly`` 必须为 ``true``；它们属于只读层级。
- 实例覆盖只接受白名单键（模型、路由、提示词、记忆策略）；安全红线、种子记忆、
  工具策略、版本与签名等一律不可覆盖。
- 内置基线不写死任何阶段/册次/章节范围；教学原则是通用表述，可经新基线版本修订。
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.s3_ai.prompts import TemplateSyntaxError, extract_template_variables

#: 外部基线包验签密钥的环境变量名（由部署环境注入，不预置）。
BASELINE_HMAC_KEY_ENV = "Q1_AI_BASELINE_HMAC_KEY"

#: 随服务端代码发布的内置基线文件（只读）。
BUNDLED_BASELINE_PATH: Path = Path(__file__).resolve().parent / "data" / "ai-baseline-v1.0.0.json"

#: 签名串算法前缀。
SIGNATURE_PREFIX = "hmac-sha256:"

#: 与 ``ai_model_routes.task`` / 提示词任务枚举一致的任务列表。
AI_TASKS: tuple[str, ...] = (
    "assistant_chat",
    "explain_text",
    "add_knowledge",
    "ocr",
    "grading",
    "question_type_summary",
    "review_generate",
    "embedding",
    "tts",
)

#: 契约 3.1 要求的顶层字段。
REQUIRED_BASELINE_FIELDS: tuple[str, ...] = (
    "version",
    "schema_version",
    "published_at",
    "min_client_version",
    "min_server_version",
    "prompts",
    "seed_memories",
    "routes",
    "tool_policy",
    "safety_rules",
    "eval_cases",
    "signature",
)

#: 基线种子记忆的 6 类（``AIBaselinePackage.seed_memories[].type``）。
SEED_MEMORY_TYPES: tuple[str, ...] = (
    "identity",
    "teaching_principle",
    "subject_rule",
    "output_rule",
    "tool_rule",
    "memory_rule",
)

#: 基线种子记忆类型 → ``memories.type`` 7 类枚举的映射（S3 约定）。
SEED_TYPE_TO_MEMORY_TYPE: dict[str, str] = {
    "identity": "fact",
    "teaching_principle": "preference",
    "subject_rule": "fact",
    "output_rule": "preference",
    "tool_rule": "preference",
    "memory_rule": "preference",
}

#: 基线评测用例类别。
EVAL_CATEGORIES: tuple[str, ...] = (
    "explain_text",
    "add_knowledge",
    "tutoring",
    "grading_boundary",
    "memory_inject",
    "memory_delete",
    "prompt_injection",
    "no_api_degrade",
)

#: 实例管理员可覆盖的白名单项（模型、路由、提示词、记忆策略）。
BASELINE_OVERRIDE_WHITELIST: tuple[str, ...] = ("models", "routes", "prompts", "memory_policy")

#: 不可被实例覆盖的只读/安全红线项。
BASELINE_REDLINE_KEYS: tuple[str, ...] = (
    "safety_rules",
    "seed_memories",
    "tool_policy",
    "signature",
    "version",
    "schema_version",
    "published_at",
    "min_client_version",
    "min_server_version",
    "eval_cases",
)

#: 工具策略中必须保持禁止的工具（安全红线）。
REQUIRED_FORBIDDEN_TOOLS: frozenset[str] = frozenset(
    {"write_global", "write_upstream", "reveal_secrets"}
)

_VERSION_RE = re.compile(r"^ai-baseline-v\d+\.\d+\.\d+$")
_SEED_ID_RE = re.compile(r"^bm_[A-Za-z0-9_.-]{1,64}$")
_PLACEHOLDER = "REPLACE_ME"
_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class BaselineError(Exception):
    """基线加载/校验失败；``code`` 为稳定错误码，消息不含基线正文或密钥。"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def _invalid(message: str) -> BaselineError:
    return BaselineError("AI_BASELINE_INVALID", message)


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_utc_instant(text: str) -> bool:
    """判断字符串是否为带时区的 ISO 8601 时间。"""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def canonical_baseline_payload(package: Mapping[str, Any]) -> bytes:
    """返回去掉 ``signature`` 后的规范化 JSON 字节（用于签名/验签）。"""
    unsigned = {key: value for key, value in package.items() if key != "signature"}
    return json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def sign_baseline_package(package: Mapping[str, Any], key: str) -> str:
    """用部署期 HMAC 密钥为基线包生成 ``hmac-sha256:<hex>`` 签名（密钥不落盘）。"""
    if not isinstance(key, str) or key == "":
        raise ValueError("signing key must be non-empty")
    digest = hmac.new(key.encode("utf-8"), canonical_baseline_payload(package), hashlib.sha256)
    return SIGNATURE_PREFIX + digest.hexdigest()


def _validate_prompts(prompts: object) -> None:
    if not isinstance(prompts, list) or len(prompts) == 0:
        raise _invalid("prompts must be a non-empty array")
    for item in prompts:
        if not isinstance(item, dict):
            raise _invalid("each prompt must be an object")
        if item.get("task") not in AI_TASKS:
            raise _invalid("prompt task is not supported")
        if not _is_nonempty_str(item.get("name")):
            raise _invalid("prompt name must be non-empty")
        if not _is_int(item.get("version")) or int(item["version"]) < 1:
            raise _invalid("prompt version must be a positive integer")
        template = item.get("template")
        if not _is_nonempty_str(template):
            raise _invalid("prompt template must be non-empty")
        try:
            extract_template_variables(template)
        except TemplateSyntaxError as exc:
            raise _invalid("prompt template syntax is invalid") from exc


def _validate_seed_memories(seed_memories: object) -> None:
    if not isinstance(seed_memories, list):
        raise _invalid("seed_memories must be an array")
    seen: set[str] = set()
    for item in seed_memories:
        if not isinstance(item, dict):
            raise _invalid("each seed memory must be an object")
        seed_id = item.get("id")
        if not isinstance(seed_id, str) or not _SEED_ID_RE.match(seed_id):
            raise _invalid("seed memory id must match bm_<suffix>")
        if seed_id in seen:
            raise _invalid("seed memory ids must be unique")
        seen.add(seed_id)
        if item.get("type") not in SEED_MEMORY_TYPES:
            raise _invalid("seed memory type is not supported")
        if not _is_nonempty_str(item.get("content")):
            raise _invalid("seed memory content must be non-empty")
        priority = item.get("priority")
        if not _is_int(priority) or int(priority) < 0:
            raise _invalid("seed memory priority must be a non-negative integer")
        if item.get("readonly") is not True:
            raise _invalid("project seed memories must be readonly")


def _validate_routes(routes: object) -> None:
    if not isinstance(routes, list):
        raise _invalid("routes must be an array")
    tasks: set[str] = set()
    for item in routes:
        if not isinstance(item, dict):
            raise _invalid("each route must be an object")
        task = item.get("task")
        if task not in AI_TASKS:
            raise _invalid("route task is not supported")
        if task in tasks:
            raise _invalid("route tasks must be unique")
        tasks.add(str(task))
        if not _is_nonempty_str(item.get("provider")):
            raise _invalid("route provider must be non-empty")
        if not _is_nonempty_str(item.get("model")):
            raise _invalid("route model must be non-empty")
        if not isinstance(item.get("params", {}), dict):
            raise _invalid("route params must be an object")


def _validate_tool_policy(tool_policy: object) -> None:
    if not isinstance(tool_policy, dict):
        raise _invalid("tool_policy must be an object")
    for key in ("allowed_tools", "forbidden_tools", "require_confirmation", "retrieval_scope"):
        value = tool_policy.get(key)
        if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
            raise _invalid("tool_policy lists must be arrays of strings")
    forbidden = set(tool_policy["forbidden_tools"])
    if not REQUIRED_FORBIDDEN_TOOLS.issubset(forbidden):
        raise _invalid("tool_policy must forbid write_global, write_upstream and reveal_secrets")


def _validate_eval_cases(eval_cases: object) -> None:
    if not isinstance(eval_cases, list):
        raise _invalid("eval_cases must be an array")
    seen: set[str] = set()
    for item in eval_cases:
        if not isinstance(item, dict):
            raise _invalid("each eval case must be an object")
        for key in ("id", "input_ref", "criteria"):
            if not _is_nonempty_str(item.get(key)):
                raise _invalid("eval case fields must be non-empty")
        if item.get("category") not in EVAL_CATEGORIES:
            raise _invalid("eval case category is not supported")
        case_id = str(item["id"])
        if case_id in seen:
            raise _invalid("eval case ids must be unique")
        seen.add(case_id)


def validate_baseline_package(package: object) -> None:
    """校验 ``AIBaselinePackage`` 的结构与安全约束（不验签）；失败抛 ``BaselineError``。"""
    if not isinstance(package, dict):
        raise _invalid("baseline package must be an object")
    for field in REQUIRED_BASELINE_FIELDS:
        if field not in package:
            raise _invalid("baseline package is missing a required field")
    signature = package.get("signature")
    if not isinstance(signature, str) or signature.strip() == "" or _PLACEHOLDER in signature:
        raise BaselineError(
            "AI_BASELINE_SIGNATURE_PLACEHOLDER",
            "Baseline signature is missing or still a placeholder",
        )
    # 任何字段残留占位符都拒绝（routes.model、prompt 正文、seed 正文等）。
    try:
        serialized = json.dumps(package, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise _invalid("baseline package is not JSON serializable") from exc
    if _PLACEHOLDER in serialized:
        raise BaselineError(
            "AI_BASELINE_PLACEHOLDER",
            "Baseline package contains placeholder values",
        )
    version = package.get("version")
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        raise _invalid("baseline version must look like ai-baseline-vX.Y.Z")
    if package.get("schema_version") != "v1":
        raise _invalid("baseline schema_version must be v1")
    published_at = package.get("published_at")
    if not isinstance(published_at, str) or not _parse_utc_instant(published_at):
        raise _invalid("baseline published_at must be an ISO 8601 instant")
    for key in ("min_client_version", "min_server_version"):
        if not _is_nonempty_str(package.get(key)):
            raise _invalid("baseline minimum version fields must be non-empty")
    _validate_prompts(package.get("prompts"))
    _validate_seed_memories(package.get("seed_memories"))
    _validate_routes(package.get("routes"))
    _validate_tool_policy(package.get("tool_policy"))
    safety_rules = package.get("safety_rules")
    if (
        not isinstance(safety_rules, list)
        or len(safety_rules) == 0
        or not all(_is_nonempty_str(rule) for rule in safety_rules)
    ):
        raise _invalid("safety_rules must be a non-empty array of strings")
    _validate_eval_cases(package.get("eval_cases"))


def validate_baseline_overrides(overrides: object) -> dict[str, Any]:
    """校验实例覆盖：只允许白名单键，其余（含安全红线、种子记忆）一律拒绝。"""
    if not isinstance(overrides, dict):
        raise _invalid("overrides must be an object")
    for key in overrides:
        if key not in BASELINE_OVERRIDE_WHITELIST:
            raise BaselineError(
                "AI_BASELINE_REDLINE_IMMUTABLE",
                "Only whitelisted baseline items may be overridden by an instance",
            )
    try:
        serialized = json.dumps(overrides, ensure_ascii=False)
        json.loads(serialized)
    except (TypeError, ValueError) as exc:
        raise _invalid("overrides must be JSON serializable") from exc
    if _PLACEHOLDER in serialized:
        raise BaselineError(
            "AI_BASELINE_PLACEHOLDER",
            "Baseline overrides contain placeholder values",
        )
    return copy.deepcopy(overrides)


@dataclass(frozen=True)
class LoadedBaseline:
    """只读的基线加载结果：内部只保存 JSON 文本，``to_dict()`` 每次返回新的深拷贝。"""

    _package_json: str
    signature_verified: bool
    trust: str

    @property
    def version(self) -> str:
        package: dict[str, Any] = json.loads(self._package_json)
        return str(package["version"])

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(self._package_json)
        return result


def _verify_signature(package: Mapping[str, Any], env: Mapping[str, str]) -> bool:
    """配置了 HMAC 密钥则验签；未配置时返回 False（是否接受由 trust 决定）。"""
    signature = str(package["signature"])
    key = env.get(BASELINE_HMAC_KEY_ENV)
    if not key:
        return False
    if not signature.startswith(SIGNATURE_PREFIX):
        raise BaselineError("AI_BASELINE_SIGNATURE_INVALID", "Baseline signature format is invalid")
    digest = signature[len(SIGNATURE_PREFIX) :]
    if not _HEX_RE.match(digest):
        raise BaselineError("AI_BASELINE_SIGNATURE_INVALID", "Baseline signature format is invalid")
    expected = sign_baseline_package(package, key)
    if not hmac.compare_digest(signature, expected):
        raise BaselineError(
            "AI_BASELINE_SIGNATURE_INVALID", "Baseline signature verification failed"
        )
    return True


def load_baseline_package(
    package: object,
    *,
    trust: str = "external",
    env: Mapping[str, str] | None = None,
) -> LoadedBaseline:
    """校验并加载一个 ``AIBaselinePackage``（只读）。

    参数:
        package: 已解析的基线 JSON 对象。
        trust: ``"bundled"``（随代码发布的内置包）或 ``"external"``（外部导入/读取）。
        env: 环境变量映射；默认 ``os.environ``。只有 ``Q1_AI_BASELINE_HMAC_KEY`` 被读取。

    异常:
        :class:`BaselineError`：结构非法、占位符、验签失败或外部包无密钥无法验签。
    """
    if trust not in ("bundled", "external"):
        raise ValueError("trust must be 'bundled' or 'external'")
    source = os.environ if env is None else env
    validate_baseline_package(package)
    assert isinstance(package, dict)  # validate_baseline_package 已保证
    verified = _verify_signature(package, source)
    if not verified and trust == "external":
        raise BaselineError(
            "AI_BASELINE_SIGNATURE_UNVERIFIED",
            "External baseline packages require signature verification",
        )
    frozen_json = json.dumps(package, ensure_ascii=False, sort_keys=True)
    return LoadedBaseline(_package_json=frozen_json, signature_verified=verified, trust=trust)


def load_bundled_baseline(
    path: Path | str = BUNDLED_BASELINE_PATH,
    *,
    env: Mapping[str, str] | None = None,
) -> LoadedBaseline:
    """加载随代码发布的只读内置基线（``trust="bundled"``）。"""
    baseline_path = Path(path)
    try:
        raw = baseline_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BaselineError("AI_BASELINE_UNAVAILABLE", "Bundled baseline is unavailable") from exc
    try:
        package = json.loads(raw)
    except ValueError as exc:
        raise BaselineError("AI_BASELINE_INVALID", "Bundled baseline is not valid JSON") from exc
    return load_baseline_package(package, trust="bundled", env=env)
