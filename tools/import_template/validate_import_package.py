"""导入包校验脚本（纯标准库，不依赖 jsonschema 或服务端依赖）。

用法::

    python tools/import_template/validate_import_package.py <包目录>
    python tools/import_template/validate_import_package.py --entities-dir <dir> --root <dir>

``<包目录>`` 模式读取 ``manifest.json``（``entities`` 文件名映射、可选的 ``figures``
清单）与 ``figures.jsonl``；``--entities-dir`` 模式直接读取 ``<dir>/*.jsonl``（五个实体
文件可缺省），``figures.jsonl.image_file`` 相对 ``--root`` 解析。

校验口径与 ``shared/schemas/*.schema.json``（required / enum / 类型 / 子结构）及
``server/app/db/migrations/0002_business_core.up.sql``、``0004_week2_pipeline.up.sql``
的 CHECK 约束一致，手写轻量校验：

- manifest：字段集合、``format_version == "q1-import-v1"``、``entities`` 映射与文件存在、
  可选 ``figures`` 清单（figure_id/file/media_type/sha256/size_bytes）。
- 每个 JSONL 文件：UTF-8、每行一个 JSON 对象（空行跳过）；拒绝 NaN/Infinity 与重复键。
- 实体：字段集合（必填全部、未知字段拒绝）、类型、枚举、取值范围、子结构。
- 引用闭合：question.sources / question.knowledge_points / question.stem.figure_refs /
  question.original_image_refs、knowledge_nodes.parent_id 与 sources、knowledge_edges 两端
  与 sources、audit_logs.target_id（source/knowledge_node/knowledge_edge/question 四类）。
- knowledge_nodes.parent_id 不得成环；knowledge_edges 不得自环、不得重复 (from,to,type)。
- questions.content_hash 必须等于按服务端口径重算的 SHA-256。
- figures 图像：相对路径不得越界；文件存在且非空；扩展名与 media_type 匹配；
  manifest 给出清单时 sha256 / size_bytes / file / media_type 必须与实际一致。

输出 JSON 报告 ``{"ok": bool, "errors": [{"file", "line", "code", "message"}], "counts": {...}}``；
有错误退出码 1，成功退出码 0。错误信息只含文件、行号、字段路径、错误码与固定说明，
不包含字段值、题目/答案原文或图片内容。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORMAT_VERSION = "q1-import-v1"

#: 五个实体 JSONL 对应的表名（顺序即导入顺序的一部分）。
ENTITY_TABLES: tuple[str, ...] = (
    "sources",
    "knowledge_nodes",
    "knowledge_edges",
    "questions",
    "audit_logs",
)
#: 报告 counts 的键顺序。
COUNT_TABLES: tuple[str, ...] = (*ENTITY_TABLES, "figures")
#: manifest.entities 允许的键（五个实体 + 可选 figures）。
ENTITY_KEYS: tuple[str, ...] = (*ENTITY_TABLES, "figures")

SUBJECTS: tuple[str, ...] = (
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
)
STATUSES: tuple[str, ...] = (
    "draft",
    "pending_review",
    "approved",
    "approved_with_changes",
    "rejected",
    "archived",
)
SOURCE_LEVELS: tuple[str, ...] = ("A", "B", "C")
SOURCE_TYPES: tuple[str, ...] = (
    "curriculum_standard",
    "textbook",
    "study_guide",
    "gaokao_real",
    "user_upload",
    "web",
    "self_authored",
    "ai_generated",
)
USAGE_SCOPES: tuple[str, ...] = ("local_only", "personal", "global")
VERIFICATION_METHODS: tuple[str, ...] = (
    "independent_recalculation",
    "cross_source_agreement",
    "textbook_cross_check",
    "manual_review",
    "other",
)
STAGES: tuple[str, ...] = ("junior", "senior", "other")
NODE_TYPES: tuple[str, ...] = (
    "theme",
    "chapter",
    "knowledge_point",
    "method",
    "experiment",
    "question_type_anchor",
)
EXAM_FREQUENCIES: tuple[str, ...] = ("high", "medium", "low", "unknown")
TEACHING_PATHS: tuple[str, ...] = ("normal", "skip", "pending")
RELATION_TYPES: tuple[str, ...] = (
    "contains",
    "prerequisite",
    "successor",
    "easily_confused",
    "cross_chapter_same_origin",
    "method_related",
)
QUESTION_FORMS: tuple[str, ...] = ("choice", "fill_blank", "solution", "experiment")
QUESTION_DIFFICULTIES: tuple[str, ...] = (
    "basic",
    "medium",
    "gaokao_final",
    "qiangji_reference",
    "extension",
)
VARIATION_TYPES: tuple[str, ...] = (
    "original",
    "variant_a",
    "variant_b",
    "variant_c",
    "same_type",
    "same_method_hard",
)
OWNERSHIPS: tuple[str, ...] = ("local", "personal", "global")
AUDIT_TARGET_TYPES: tuple[str, ...] = (
    "source",
    "knowledge_node",
    "knowledge_edge",
    "question",
    "question_type",
    "rubric",
    "ai_provider_config",
    "model_route",
    "prompt_template",
    "prompt_version",
    "memory_item",
    "ai_baseline_package",
    "other",
)
AUDIT_DECISIONS: tuple[str, ...] = (
    "pending",
    "approved",
    "approved_with_changes",
    "rejected",
    "published",
    "rolled_back",
    "archived",
    "not_applicable",
)
MEDIA_TYPES: tuple[str, ...] = ("image/png", "image/jpeg", "image/webp")
#: 图像扩展名（小写）→ media_type。
EXTENSION_MEDIA_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_HASH64_RE = re.compile(r"^[0-9a-f]{64}$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")

# ---------------------------------------------------------------------------
# 字段规格（手写轻量校验；全部字段均 required，additionalProperties=false）
# ---------------------------------------------------------------------------

AI_INFO_SPEC: tuple[Any, ...] = (
    "object",
    {
        "generated": "bool",
        "model": "nullable_str",
        "prompt_version": "nullable_str",
        "generated_at": "nullable_str",
        "validated": "nullable_bool",
        "notes": "nullable_str",
    },
)

SOURCE_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "level": ("enum", SOURCE_LEVELS),
    "source_type": ("enum", SOURCE_TYPES),
    "name": "nonempty_str",
    "version": "nullable_str",
    "locator": (
        "object",
        {
            "page": "nullable_str",
            "question_no": "nullable_str",
            "chapter": "nullable_str",
            "section": "nullable_str",
            "clause": "nullable_str",
            "note": "nullable_str",
        },
    ),
    "url": "nullable_str",
    "retrieved_at": "nullable_str",
    "entered_by": "nonempty_str",
    "reviewed_by": "nullable_str",
    "status": ("enum", STATUSES),
    "verification_records": (
        "array",
        (
            "object",
            {
                "method": ("enum", VERIFICATION_METHODS),
                "verified_at": "nonempty_str",
                "verified_by": "nonempty_str",
                "result": "nonempty_str",
                "note": "nullable_str",
            },
        ),
    ),
    "license_note": "nullable_str",
    "usage_scope": ("enum", USAGE_SCOPES),
    "ai_info": AI_INFO_SPEC,
    "created_at": "nonempty_str",
    "updated_at": "nonempty_str",
}

KNOWLEDGE_NODE_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "name": "nonempty_str",
    "aliases": ("array", "nonempty_str"),
    "subject": ("enum", SUBJECTS),
    "stage": ("enum", STAGES),
    "module": "nullable_str",
    "volume": "nullable_str",
    "node_type": ("enum", NODE_TYPES),
    "parent_id": "nullable_nonempty_str",
    "curriculum_basis": ("array", "nonempty_str"),
    "textbook_mapping": (
        "array",
        (
            "object",
            {
                "textbook": "nonempty_str",
                "volume": "nullable_str",
                "chapter": "nonempty_str",
                "section": "nullable_str",
                "page_hint": "nullable_str",
            },
        ),
    ),
    "supplementary_mapping": (
        "array",
        (
            "object",
            {
                "guide": "nonempty_str",
                "volume": "nullable_str",
                "chapter": "nullable_str",
                "page_hint": "nullable_str",
            },
        ),
    ),
    "key_point": "bool",
    "difficult_point": "bool",
    "literacy_tags": ("array", "nonempty_str"),
    "exam_frequency": ("enum", EXAM_FREQUENCIES),
    "difficulty": "int_1_5",
    "description": (
        "object",
        {
            "concept": "str",
            "formula": "nullable_str",
            "applicable_conditions": "nullable_str",
            "common_mistakes": ("array", "str"),
            "note": "nullable_str",
        },
    ),
    "teaching_path": ("enum", TEACHING_PATHS),
    "teaching_path_note": "nullable_str",
    "status": ("enum", STATUSES),
    "version": "int_ge1",
    "sources": ("array", "nonempty_str"),
    "created_at": "nonempty_str",
    "updated_at": "nonempty_str",
}

KNOWLEDGE_EDGE_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "from_node_id": "nonempty_str",
    "to_node_id": "nonempty_str",
    "relation_type": ("enum", RELATION_TYPES),
    "description": "nullable_str",
    "version": "int_ge1",
    "sources": ("array", "nonempty_str"),
    "created_at": "nonempty_str",
    "updated_at": "nonempty_str",
}

QUESTION_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "subject": ("enum", SUBJECTS),
    "question_form": ("enum", QUESTION_FORMS),
    "stem": (
        "object",
        {
            "text": "nonempty_str",
            "latex": ("array", "str"),
            "figure_refs": ("array", "nonempty_str"),
        },
    ),
    "options": (
        "array",
        ("object", {"key": "nonempty_str", "content": "nonempty_str"}),
    ),
    "answer": "nonempty_str",
    "analysis": (
        "object",
        {
            "steps": (
                "array",
                (
                    "object",
                    {"index": "int_ge1", "content": "nonempty_str", "basis": "nullable_str"},
                ),
            ),
            "note": "nullable_str",
        },
    ),
    "rubric": (
        "object",
        {
            "rubric_id": "nullable_str",
            "total_points": "nullable_number_ge0",
            "scoring_points": (
                "array",
                (
                    "object",
                    {
                        "id": "nonempty_str",
                        "description": "nonempty_str",
                        "points": "number_ge0",
                        "award_conditions": "nonempty_str",
                        "deduction_conditions": "nullable_str",
                        "norm_requirements": "nullable_str",
                    },
                ),
            ),
        },
    ),
    "knowledge_points": ("array", "nonempty_str"),
    "question_types": ("array", "nonempty_str"),
    "thinking_methods": ("array", "nonempty_str"),
    "literacies": ("array", "nonempty_str"),
    "difficulty": ("enum", QUESTION_DIFFICULTIES),
    "sources": ("array", "nonempty_str"),
    "variation": (
        "nullable",
        (
            "object",
            {
                "parent_id": "nullable_nonempty_str",
                "variation_type": ("enum", VARIATION_TYPES),
                "change_note": "nonempty_str",
            },
        ),
    ),
    "ai_info": AI_INFO_SPEC,
    "status": ("enum", STATUSES),
    "ownership": ("enum", OWNERSHIPS),
    "owner_account_id": "nullable_nonempty_str",
    "content_hash": "hash64",
    "original_image_refs": ("array", "nonempty_str"),
    "version": "int_ge1",
    "created_at": "nonempty_str",
    "updated_at": "nonempty_str",
}

AUDIT_LOG_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "target_type": ("enum", AUDIT_TARGET_TYPES),
    "target_id": "nonempty_str",
    "action": "nonempty_str",
    "submitted_by": "nonempty_str",
    "reviewed_by": "nullable_str",
    "decision": ("enum", AUDIT_DECISIONS),
    "comment": "nullable_str",
    "details": "object",
    "target_version": "int_ge1",
    "created_at": "nonempty_str",
}

#: figures.jsonl 的允许键（17 个；asset_id / created_at 由导入器生成，不在包内出现）。
FIGURE_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "book_id": "nullable_str",
    "pdf_page": "nullable_int_ge1",
    "printed_page": "nullable_str",
    "label": "nullable_str",
    "caption": "nullable_str",
    "kind": "nullable_str",
    "question_refs": ("array", "nonempty_str"),
    "image_file": "nonempty_str",
    "image_type": "nullable_str",
    "image_bytes": "nullable_int_ge0",
    "image_px": "nullable_str",
    "original_bbox_px": ("nullable", "array"),
    "description_md": "nullable_str",
    "drawing_spec": ("nullable", "object"),
    "source_refs": ("array", "nonempty_str"),
    "status": "nullable_str",
}
#: figures.jsonl 行必填的两个键；其余键可缺省（缺省时按 SQL 默认值处理）。
FIGURE_REQUIRED: frozenset[str] = frozenset({"id", "image_file"})

#: 五类实体字段规格（全部字段 required）。
TABLE_FIELDS: dict[str, dict[str, Any]] = {
    "sources": SOURCE_FIELDS,
    "knowledge_nodes": KNOWLEDGE_NODE_FIELDS,
    "knowledge_edges": KNOWLEDGE_EDGE_FIELDS,
    "questions": QUESTION_FIELDS,
    "audit_logs": AUDIT_LOG_FIELDS,
}

MANIFEST_FIGURE_SPEC: tuple[Any, ...] = (
    "object",
    {
        "figure_id": "nonempty_str",
        "file": "nonempty_str",
        "media_type": ("enum", MEDIA_TYPES),
        "sha256": "hash64",
        "size_bytes": "int_ge1",
    },
)

#: 审计记录 target_type → 包内实体表（其余 target_type 不要求在包内闭合）。
AUDIT_TARGET_TABLES: dict[str, str] = {
    "source": "sources",
    "knowledge_node": "knowledge_nodes",
    "knowledge_edge": "knowledge_edges",
    "question": "questions",
}


# ---------------------------------------------------------------------------
# 错误收集与加载结果
# ---------------------------------------------------------------------------


def _error(file: str, line: int, code: str, message: str) -> dict[str, object]:
    """构造一条错误（只含文件/行号/代码/固定说明，不含任何字段值或原文）。"""
    return {"file": file, "line": int(line), "code": code, "message": message}


@dataclass
class LoadedPackage:
    """校验/加载结果（导入器复用内部字段；公开报告只取 ``ok``/``errors``/``counts``）。"""

    errors: list[dict[str, object]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=lambda: {table: 0 for table in COUNT_TABLES})
    records: dict[str, list[dict[str, Any]]] = field(
        default_factory=lambda: {table: [] for table in COUNT_TABLES}
    )
    lines: dict[str, list[int]] = field(
        default_factory=lambda: {table: [] for table in COUNT_TABLES}
    )
    files: dict[str, list[str]] = field(
        default_factory=lambda: {table: [] for table in COUNT_TABLES}
    )
    figure_files: dict[str, dict[str, Any]] = field(default_factory=dict)
    manifest: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, file: str, line: int, code: str, message: str) -> None:
        self.errors.append(_error(file, line, code, message))

    def report(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "counts": dict(self.counts),
        }


# ---------------------------------------------------------------------------
# JSON 解析（拒绝 NaN/Infinity 与重复键）
# ---------------------------------------------------------------------------


class _JsonLineError(ValueError):
    """行内 JSON 的固定错误类型（code 为 INVALID_JSON 或 DUPLICATE_KEY）。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _reject_constant(_token: str) -> Any:
    raise _JsonLineError("INVALID_JSON")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _JsonLineError("DUPLICATE_KEY")
        result[key] = value
    return result


def parse_json_text(text: str) -> Any:
    """解析 JSON 文本；NaN/Infinity 视为非法，重复键抛 ``_JsonLineError``。"""
    return json.loads(
        text,
        object_pairs_hook=_no_duplicate_keys,
        parse_constant=_reject_constant,
    )


# ---------------------------------------------------------------------------
# 字段类型/枚举校验
# ---------------------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_value(
    value: Any,
    spec: Any,
    path: str,
    file: str,
    line: int,
    errors: list[dict[str, object]],
) -> None:
    """按规格递归校验一个值；错误只记录字段路径与期望类型，不记录值。"""
    if isinstance(spec, tuple):
        kind = spec[0]
        if kind == "enum":
            allowed = spec[1]
            if not isinstance(value, str) or value not in allowed:
                errors.append(
                    _error(
                        file,
                        line,
                        "INVALID_VALUE",
                        f"field '{path}' must be one of the allowed enum values",
                    )
                )
            return
        if kind == "nullable":
            if value is None:
                return
            _validate_value(value, spec[1], path, file, line, errors)
            return
        if kind == "array":
            if not isinstance(value, list):
                errors.append(
                    _error(file, line, "INVALID_TYPE", f"field '{path}' must be an array")
                )
                return
            for index, item in enumerate(value):
                _validate_value(item, spec[1], f"{path}[{index}]", file, line, errors)
            return
        if kind == "object":
            fields: dict[str, Any] = spec[1]
            if not isinstance(value, dict):
                errors.append(
                    _error(file, line, "INVALID_TYPE", f"field '{path}' must be an object")
                )
                return
            for key, sub_spec in fields.items():
                sub_path = f"{path}.{key}" if path else key
                if key not in value:
                    errors.append(
                        _error(file, line, "MISSING_FIELD", f"missing required field '{sub_path}'")
                    )
                    continue
                _validate_value(value[key], sub_spec, sub_path, file, line, errors)
            for key in value:
                if key not in fields:
                    sub_path = f"{path}.{key}" if path else key
                    errors.append(
                        _error(file, line, "UNKNOWN_FIELD", f"unknown field '{sub_path}'")
                    )
            return
        raise AssertionError(f"unknown spec kind: {kind!r}")

    # 字符串形式的原子规格
    if spec == "nonempty_str":
        if not isinstance(value, str):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be a string"))
        elif value == "":
            errors.append(_error(file, line, "INVALID_VALUE", f"field '{path}' must not be empty"))
    elif spec == "str":
        if not isinstance(value, str):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be a string"))
    elif spec == "nullable_str":
        if value is not None and not isinstance(value, str):
            errors.append(
                _error(file, line, "INVALID_TYPE", f"field '{path}' must be a string or null")
            )
    elif spec == "nullable_nonempty_str":
        if value is not None and (not isinstance(value, str) or value == ""):
            errors.append(
                _error(
                    file,
                    line,
                    "INVALID_VALUE" if isinstance(value, str) else "INVALID_TYPE",
                    f"field '{path}' must be a non-empty string or null",
                )
            )
    elif spec == "bool":
        if not isinstance(value, bool):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be a boolean"))
    elif spec == "nullable_bool":
        if value is not None and not isinstance(value, bool):
            errors.append(
                _error(file, line, "INVALID_TYPE", f"field '{path}' must be a boolean or null")
            )
    elif spec in ("int_ge1", "int_ge0", "int_1_5"):
        if not _is_int(value):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be an integer"))
            return
        if spec == "int_ge1" and value < 1:
            errors.append(_error(file, line, "INVALID_VALUE", f"field '{path}' must be >= 1"))
        elif spec == "int_ge0" and value < 0:
            errors.append(_error(file, line, "INVALID_VALUE", f"field '{path}' must be >= 0"))
        elif spec == "int_1_5" and not 1 <= value <= 5:
            errors.append(
                _error(file, line, "INVALID_VALUE", f"field '{path}' must be between 1 and 5")
            )
    elif spec in ("nullable_int_ge1", "nullable_int_ge0"):
        if value is None:
            return
        if not _is_int(value):
            errors.append(
                _error(file, line, "INVALID_TYPE", f"field '{path}' must be an integer or null")
            )
            return
        if spec == "nullable_int_ge1" and value < 1:
            errors.append(_error(file, line, "INVALID_VALUE", f"field '{path}' must be >= 1"))
        if spec == "nullable_int_ge0" and value < 0:
            errors.append(_error(file, line, "INVALID_VALUE", f"field '{path}' must be >= 0"))
    elif spec in ("number_ge0", "nullable_number_ge0"):
        if spec == "nullable_number_ge0" and value is None:
            return
        if not _is_number(value):
            errors.append(
                _error(file, line, "INVALID_TYPE", f"field '{path}' must be a finite number")
            )
            return
        if value < 0:
            errors.append(_error(file, line, "INVALID_VALUE", f"field '{path}' must be >= 0"))
    elif spec == "hash64":
        if not isinstance(value, str):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be a string"))
        elif _HASH64_RE.fullmatch(value) is None:
            errors.append(
                _error(
                    file,
                    line,
                    "INVALID_VALUE",
                    f"field '{path}' must be 64 lowercase hexadecimal characters",
                )
            )
    elif spec == "object":
        if not isinstance(value, dict):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be an object"))
    elif spec == "array":
        if not isinstance(value, list):
            errors.append(_error(file, line, "INVALID_TYPE", f"field '{path}' must be an array"))
    else:
        raise AssertionError(f"unknown spec: {spec!r}")


def _validate_record_fields(
    row: dict[str, Any],
    fields: dict[str, Any],
    required: frozenset[str] | None,
    file: str,
    line: int,
    errors: list[dict[str, object]],
) -> None:
    """校验一行对象的字段集合与字段值（required=None 表示全部字段必填）。"""
    required_keys = frozenset(fields) if required is None else required
    for key, spec in fields.items():
        if key not in row:
            if key in required_keys:
                errors.append(
                    _error(file, line, "MISSING_FIELD", f"missing required field '{key}'")
                )
            continue
        _validate_value(row[key], spec, key, file, line, errors)
    for key in row:
        if key not in fields:
            errors.append(_error(file, line, "UNKNOWN_FIELD", f"unknown field '{key}'"))


# ---------------------------------------------------------------------------
# 哈希口径（与服务端 app.repositories.questions.compute_content_hash 一致）
# ---------------------------------------------------------------------------


def compute_content_hash(data: dict[str, Any]) -> str:
    """按服务端口径计算题目内容哈希（subject/question_form/stem/options/answer）。"""
    payload = {
        "subject": data["subject"],
        "question_form": data["question_form"],
        "stem": data["stem"],
        "options": data["options"],
        "answer": data["answer"],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 路径安全
# ---------------------------------------------------------------------------


def resolve_inside(root: Path, relative: str) -> Path | None:
    """把相对路径解析到 ``root`` 内；越界、绝对路径、反斜杠或 ``..`` 返回 None。"""
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        return None
    if "\\" in relative:
        return None
    if relative.startswith("/") or _DRIVE_RE.match(relative):
        return None
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    try:
        base = root.resolve()
        candidate = (root / relative).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(base):
        return None
    return candidate


# ---------------------------------------------------------------------------
# JSONL 文件加载
# ---------------------------------------------------------------------------


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def _load_jsonl_file(
    result: LoadedPackage,
    table: str,
    label: str,
    path: Path,
) -> None:
    """读取一个 JSONL 文件并校验每行字段；结果累加到 ``result``。"""
    text = _read_text(path)
    if text is None:
        result.add(label, 0, "INVALID_ENCODING", "file is not readable UTF-8 text")
        return
    fields = FIGURE_FIELDS if table == "figures" else TABLE_FIELDS[table]
    required = FIGURE_REQUIRED if table == "figures" else None
    for line_no, raw in enumerate(text.splitlines(), start=1):
        if raw.strip() == "":
            continue
        try:
            parsed = parse_json_text(raw)
        except _JsonLineError as exc:
            if exc.code == "DUPLICATE_KEY":
                result.add(label, line_no, "DUPLICATE_KEY", "line contains duplicate object keys")
            else:
                result.add(label, line_no, "INVALID_JSON", "line is not valid JSON")
            continue
        except (ValueError, RecursionError):
            result.add(label, line_no, "INVALID_JSON", "line is not valid JSON")
            continue
        if not isinstance(parsed, dict):
            result.add(label, line_no, "INVALID_OBJECT", "line must be a JSON object")
            continue
        result.counts[table] += 1
        result.records[table].append(parsed)
        result.lines[table].append(line_no)
        result.files[table].append(label)
        _validate_record_fields(parsed, fields, required, label, line_no, result.errors)


# ---------------------------------------------------------------------------
# 交叉校验：唯一性、图像、引用闭合、哈希、父链环
# ---------------------------------------------------------------------------


def _check_ref_list(
    result: LoadedPackage,
    label: str,
    line: int,
    field_path: str,
    values: Any,
    target_ids: set[str],
    target_name: str,
) -> None:
    if not isinstance(values, list):
        return
    for index, ref in enumerate(values):
        if isinstance(ref, str) and ref and ref not in target_ids:
            result.add(
                label,
                line,
                "BROKEN_REF",
                f"field '{field_path}[{index}]' references an unknown {target_name}",
            )


def _check_duplicate_ids(result: LoadedPackage) -> dict[str, set[str]]:
    ids: dict[str, set[str]] = {}
    for table in COUNT_TABLES:
        seen: set[str] = set()
        for row, line, label in zip(
            result.records[table], result.lines[table], result.files[table], strict=True
        ):
            rid = row.get("id")
            if not isinstance(rid, str) or not rid:
                continue
            if rid in seen:
                result.add(label, line, "DUPLICATE_ID", "field 'id': duplicate id in this file")
            else:
                seen.add(rid)
        ids[table] = seen
    return ids


def _check_figures(
    result: LoadedPackage,
    root: Path,
    manifest_figures: dict[str, dict[str, Any]],
    manifest_mode: bool,
    ids: dict[str, set[str]],
) -> None:
    for row, line, label in zip(
        result.records["figures"], result.lines["figures"], result.files["figures"], strict=True
    ):
        fid = row.get("id")
        rel = row.get("image_file")
        if not isinstance(fid, str) or not fid:
            continue
        if not isinstance(rel, str) or not rel:
            continue
        resolved = resolve_inside(root, rel)
        if resolved is None:
            result.add(
                label,
                line,
                "INVALID_PATH",
                "field 'image_file' must be a safe relative path inside the package root",
            )
            continue
        if not resolved.is_file():
            result.add(
                label, line, "FIGURE_FILE_MISSING", "field 'image_file': file does not exist"
            )
            continue
        try:
            data = resolved.read_bytes()
        except OSError:
            result.add(
                label, line, "FIGURE_FILE_MISSING", "field 'image_file': file is not readable"
            )
            continue
        if len(data) == 0:
            result.add(label, line, "FIGURE_FILE_EMPTY", "field 'image_file': file is empty")
            continue
        media_type = EXTENSION_MEDIA_TYPES.get(resolved.suffix.lower())
        if media_type is None:
            result.add(
                label,
                line,
                "FIGURE_TYPE_UNSUPPORTED",
                "field 'image_file': unsupported image extension (png/jpg/jpeg/webp only)",
            )
            continue
        actual_sha = hashlib.sha256(data).hexdigest()
        actual_size = len(data)
        if manifest_mode and fid in manifest_figures:
            declared = manifest_figures[fid]
            if rel != declared["file"]:
                result.add(
                    label,
                    line,
                    "FIGURE_FILE_MISMATCH",
                    "field 'image_file' does not match the manifest figures entry",
                )
            if declared["media_type"] != media_type:
                result.add(
                    label,
                    line,
                    "FIGURE_TYPE_MISMATCH",
                    "image extension does not match the manifest media_type",
                )
            if actual_sha != declared["sha256"]:
                result.add(
                    label,
                    line,
                    "FIGURE_SHA256_MISMATCH",
                    "image sha256 does not match the manifest sha256",
                )
            if actual_size != declared["size_bytes"]:
                result.add(
                    label,
                    line,
                    "FIGURE_SIZE_MISMATCH",
                    "image size does not match the manifest size_bytes",
                )
        if fid not in result.figure_files:
            result.figure_files[fid] = {
                "path": resolved,
                "media_type": media_type,
                "sha256": actual_sha,
                "size_bytes": actual_size,
                "rel": rel,
            }
    if manifest_mode:
        for fid in manifest_figures:
            if fid not in ids["figures"]:
                result.add(
                    "manifest.json",
                    0,
                    "MANIFEST_FIGURE_UNKNOWN",
                    "figures entry references a figure_id not present in figures.jsonl",
                )


def _check_parent_cycles(result: LoadedPackage) -> None:
    parent_of: dict[str, Any] = {}
    location: dict[str, tuple[str, int]] = {}
    for row, line, label in zip(
        result.records["knowledge_nodes"],
        result.lines["knowledge_nodes"],
        result.files["knowledge_nodes"],
        strict=True,
    ):
        rid = row.get("id")
        if isinstance(rid, str) and rid and rid not in parent_of:
            parent_of[rid] = row.get("parent_id")
            location[rid] = (label, line)
    color: dict[str, int] = {}
    reported: set[str] = set()
    for start in parent_of:
        if color.get(start, 0) != 0:
            continue
        path: list[str] = []
        current: Any = start
        while isinstance(current, str) and current in parent_of and color.get(current, 0) == 0:
            color[current] = 1
            path.append(current)
            current = parent_of.get(current)
        if isinstance(current, str) and color.get(current) == 1 and current in path:
            for node_id in path[path.index(current) :]:
                if node_id not in reported:
                    reported.add(node_id)
                    label, line = location[node_id]
                    result.add(
                        label,
                        line,
                        "PARENT_CYCLE",
                        "field 'parent_id' forms a cycle in knowledge_nodes",
                    )
        for node_id in path:
            color[node_id] = 2


def _check_cross_references(
    result: LoadedPackage,
    ids: dict[str, set[str]],
    *,
    check_content_hash: bool = True,
) -> None:
    source_ids = ids["sources"]
    node_ids = ids["knowledge_nodes"]
    figure_ids = ids["figures"]

    for row, line, label in zip(
        result.records["knowledge_nodes"],
        result.lines["knowledge_nodes"],
        result.files["knowledge_nodes"],
        strict=True,
    ):
        parent = row.get("parent_id")
        if isinstance(parent, str) and parent and parent not in node_ids:
            result.add(
                label, line, "BROKEN_REF", "field 'parent_id' references an unknown knowledge_node"
            )
        _check_ref_list(result, label, line, "sources", row.get("sources"), source_ids, "source")

    seen_edges: dict[tuple[str, str, str], int] = {}
    for row, line, label in zip(
        result.records["knowledge_edges"],
        result.lines["knowledge_edges"],
        result.files["knowledge_edges"],
        strict=True,
    ):
        from_id = row.get("from_node_id")
        to_id = row.get("to_node_id")
        relation = row.get("relation_type")
        for field_name, node_id in (("from_node_id", from_id), ("to_node_id", to_id)):
            if isinstance(node_id, str) and node_id and node_id not in node_ids:
                result.add(
                    label,
                    line,
                    "BROKEN_REF",
                    f"field '{field_name}' references an unknown knowledge_node",
                )
        if isinstance(from_id, str) and isinstance(to_id, str) and from_id and from_id == to_id:
            result.add(
                label,
                line,
                "SELF_LOOP_EDGE",
                "field 'to_node_id' must differ from field 'from_node_id'",
            )
        if isinstance(from_id, str) and isinstance(to_id, str) and isinstance(relation, str):
            key = (from_id, to_id, relation)
            if key in seen_edges:
                result.add(
                    label,
                    line,
                    "DUPLICATE_EDGE",
                    "field 'relation_type': duplicate (from_node_id, to_node_id, relation_type)",
                )
            else:
                seen_edges[key] = line
        _check_ref_list(result, label, line, "sources", row.get("sources"), source_ids, "source")

    for row, line, label in zip(
        result.records["questions"],
        result.lines["questions"],
        result.files["questions"],
        strict=True,
    ):
        _check_ref_list(result, label, line, "sources", row.get("sources"), source_ids, "source")
        _check_ref_list(
            result,
            label,
            line,
            "knowledge_points",
            row.get("knowledge_points"),
            node_ids,
            "knowledge_node",
        )
        stem = row.get("stem")
        if isinstance(stem, dict):
            _check_ref_list(
                result,
                label,
                line,
                "stem.figure_refs",
                stem.get("figure_refs"),
                figure_ids,
                "figure",
            )
        _check_ref_list(
            result,
            label,
            line,
            "original_image_refs",
            row.get("original_image_refs"),
            figure_ids,
            "figure",
        )
        if check_content_hash:
            hash_inputs = ("subject", "question_form", "stem", "options", "answer")
            given_hash = row.get("content_hash")
            if all(name in row for name in hash_inputs) and isinstance(given_hash, str):
                try:
                    expected = compute_content_hash(row)
                except (TypeError, ValueError, RecursionError):
                    expected = None
                if (
                    expected is not None
                    and _HASH64_RE.fullmatch(given_hash) is not None
                    and given_hash != expected
                ):
                    result.add(
                        label,
                        line,
                        "CONTENT_HASH_MISMATCH",
                        "field 'content_hash' does not match the recomputed content hash",
                    )

    for row, line, label in zip(
        result.records["audit_logs"],
        result.lines["audit_logs"],
        result.files["audit_logs"],
        strict=True,
    ):
        target_type = row.get("target_type")
        target_id = row.get("target_id")
        if (
            isinstance(target_type, str)
            and target_type in AUDIT_TARGET_TABLES
            and isinstance(target_id, str)
            and target_id
            and target_id not in ids[AUDIT_TARGET_TABLES[target_type]]
        ):
            result.add(
                label,
                line,
                "BROKEN_REF",
                f"field 'target_id' references an unknown {target_type}",
            )


# ---------------------------------------------------------------------------
# manifest 解析与 package 模式加载
# ---------------------------------------------------------------------------


def _load_manifest_figures(
    result: LoadedPackage, manifest: dict[str, Any], root: Path
) -> dict[str, dict[str, Any]]:
    """校验 manifest.figures 清单，返回 figure_id → 声明信息（仅结构合法的项）。"""
    declared: dict[str, dict[str, Any]] = {}
    if "figures" not in manifest:
        return declared
    raw_figures = manifest["figures"]
    if not isinstance(raw_figures, list):
        result.add("manifest.json", 0, "INVALID_TYPE", "field 'figures' must be an array")
        return declared
    for index, item in enumerate(raw_figures):
        path = f"figures[{index}]"
        _validate_value(item, MANIFEST_FIGURE_SPEC, path, "manifest.json", 0, result.errors)
        if not isinstance(item, dict):
            continue
        fid = item.get("figure_id")
        rel = item.get("file")
        if isinstance(fid, str) and fid:
            if fid in declared:
                result.add(
                    "manifest.json",
                    0,
                    "DUPLICATE_ID",
                    f"field '{path}.figure_id': duplicate figure_id in manifest figures",
                )
            elif all(
                key in item for key in ("figure_id", "file", "media_type", "sha256", "size_bytes")
            ):
                declared[fid] = {
                    "file": item["file"],
                    "media_type": item["media_type"],
                    "sha256": item["sha256"],
                    "size_bytes": item["size_bytes"],
                }
        if not isinstance(rel, str) or not rel:
            continue
        resolved = resolve_inside(root, rel)
        if resolved is None:
            result.add(
                "manifest.json",
                0,
                "INVALID_PATH",
                f"field '{path}.file' must be a safe relative path inside the package",
            )
            continue
        if not resolved.is_file():
            result.add(
                "manifest.json",
                0,
                "FIGURE_FILE_MISSING",
                f"field '{path}.file': file does not exist",
            )
            continue
        try:
            data = resolved.read_bytes()
        except OSError:
            result.add(
                "manifest.json",
                0,
                "FIGURE_FILE_MISSING",
                f"field '{path}.file': file is not readable",
            )
            continue
        if len(data) == 0:
            result.add(
                "manifest.json", 0, "FIGURE_FILE_EMPTY", f"field '{path}.file': file is empty"
            )
            continue
        media_type = EXTENSION_MEDIA_TYPES.get(resolved.suffix.lower())
        if media_type is None:
            result.add(
                "manifest.json",
                0,
                "FIGURE_TYPE_UNSUPPORTED",
                f"field '{path}.file': unsupported image extension (png/jpg/jpeg/webp only)",
            )
            continue
        if isinstance(item.get("media_type"), str) and item["media_type"] in MEDIA_TYPES:
            if item["media_type"] != media_type:
                result.add(
                    "manifest.json",
                    0,
                    "FIGURE_TYPE_MISMATCH",
                    f"field '{path}.media_type' does not match the image file extension",
                )
        actual_sha = hashlib.sha256(data).hexdigest()
        if isinstance(item.get("sha256"), str) and item["sha256"] != actual_sha:
            result.add(
                "manifest.json",
                0,
                "FIGURE_SHA256_MISMATCH",
                f"field '{path}.sha256' does not match the image file content",
            )
        if _is_int(item.get("size_bytes")) and item["size_bytes"] != len(data):
            result.add(
                "manifest.json",
                0,
                "FIGURE_SIZE_MISMATCH",
                f"field '{path}.size_bytes' does not match the image file size",
            )
    return declared


def load_package(
    package_dir: str | Path, *, allow_legacy_content_hash: bool = False
) -> LoadedPackage:
    """加载并校验 ``<包目录>``（manifest.json + entities 映射的 JSONL + figures.jsonl + 图像）。

    ``allow_legacy_content_hash=True`` 仅供导入器 ``--rehash`` 使用：跳过
    ``questions.content_hash`` 与现行口径重算值不一致的检查（字段类型/格式、引用闭合等
    其他校验照常）；默认严格校验，旧口径哈希会报 ``CONTENT_HASH_MISMATCH``。
    """
    result = LoadedPackage()
    root = Path(package_dir)
    if not root.is_dir():
        result.add("manifest.json", 0, "PACKAGE_NOT_FOUND", "package directory does not exist")
        return result
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        result.add("manifest.json", 0, "MANIFEST_MISSING", "manifest.json does not exist")
        return result
    text = _read_text(manifest_path)
    if text is None:
        result.add(
            "manifest.json", 0, "MANIFEST_INVALID_JSON", "manifest.json is not readable UTF-8"
        )
        return result
    try:
        manifest = parse_json_text(text)
    except (_JsonLineError, ValueError, RecursionError):
        result.add("manifest.json", 0, "MANIFEST_INVALID_JSON", "manifest.json is not valid JSON")
        return result
    if not isinstance(manifest, dict):
        result.add("manifest.json", 0, "MANIFEST_NOT_OBJECT", "manifest.json must be a JSON object")
        return result
    result.manifest = manifest

    allowed_manifest_keys = {
        "format_version",
        "name",
        "subject",
        "description",
        "entities",
        "figures",
    }
    for key in ("format_version", "name", "subject", "entities"):
        if key not in manifest:
            result.add("manifest.json", 0, "MISSING_FIELD", f"missing required field '{key}'")
    for key in manifest:
        if key not in allowed_manifest_keys:
            result.add("manifest.json", 0, "UNKNOWN_FIELD", f"unknown field '{key}'")
    format_version = manifest.get("format_version")
    if "format_version" in manifest:
        if not isinstance(format_version, str):
            result.add(
                "manifest.json", 0, "INVALID_TYPE", "field 'format_version' must be a string"
            )
        elif format_version != FORMAT_VERSION:
            result.add(
                "manifest.json",
                0,
                "UNSUPPORTED_FORMAT_VERSION",
                "field 'format_version' is not a supported format version",
            )
    if "name" in manifest and (not isinstance(manifest["name"], str) or not manifest["name"]):
        result.add("manifest.json", 0, "INVALID_VALUE", "field 'name' must be a non-empty string")
    if "subject" in manifest and (
        not isinstance(manifest["subject"], str) or manifest["subject"] not in SUBJECTS
    ):
        result.add(
            "manifest.json",
            0,
            "INVALID_VALUE",
            "field 'subject' must be one of the allowed enum values",
        )
    if "description" in manifest and not isinstance(manifest["description"], str):
        result.add("manifest.json", 0, "INVALID_TYPE", "field 'description' must be a string")

    manifest_figures = _load_manifest_figures(result, manifest, root)

    entity_files: dict[str, tuple[str, Path]] = {}
    entities = manifest.get("entities")
    if not isinstance(entities, dict):
        if "entities" in manifest:
            result.add("manifest.json", 0, "INVALID_TYPE", "field 'entities' must be an object")
    else:
        for table in ENTITY_TABLES:
            if table not in entities:
                result.add(
                    "manifest.json",
                    0,
                    "MISSING_FIELD",
                    f"missing required field 'entities.{table}'",
                )
        for key in entities:
            if key not in ENTITY_KEYS:
                result.add("manifest.json", 0, "UNKNOWN_FIELD", f"unknown field 'entities.{key}'")
        for table in ENTITY_KEYS:
            if table not in entities:
                continue
            rel = entities[table]
            if not isinstance(rel, str) or not rel:
                result.add(
                    "manifest.json",
                    0,
                    "INVALID_TYPE",
                    f"field 'entities.{table}' must be a non-empty string",
                )
                continue
            resolved = resolve_inside(root, rel)
            if resolved is None:
                result.add(
                    "manifest.json",
                    0,
                    "INVALID_PATH",
                    f"field 'entities.{table}' must be a safe relative path inside the package",
                )
                continue
            if not resolved.is_file():
                result.add(rel, 0, "ENTITY_FILE_MISSING", f"entities.{table} file does not exist")
                continue
            entity_files[table] = (rel, resolved)
        # 未在 entities 中声明 figures 时使用固定文件名 figures.jsonl（存在才读取）。
        if "figures" not in entities:
            default_figures = root / "figures.jsonl"
            if default_figures.is_file():
                entity_files["figures"] = ("figures.jsonl", default_figures)

    for table in COUNT_TABLES:
        if table in entity_files:
            label, path = entity_files[table]
            _load_jsonl_file(result, table, label, path)

    ids = _check_duplicate_ids(result)
    _check_figures(result, root, manifest_figures, True, ids)
    _check_cross_references(result, ids, check_content_hash=not allow_legacy_content_hash)
    _check_parent_cycles(result)
    return result


def load_entities_dir(
    entities_dir: str | Path,
    root_dir: str | Path,
    *,
    allow_legacy_content_hash: bool = False,
) -> LoadedPackage:
    """加载 ``<entities_dir>/*.jsonl``（可缺省文件）；``image_file`` 相对 ``root_dir``。

    ``allow_legacy_content_hash=True`` 仅供导入器 ``--rehash`` 使用（含义同
    :func:`load_package`）；默认严格校验。
    """
    result = LoadedPackage()
    entities_root = Path(entities_dir)
    root = Path(root_dir)
    if not entities_root.is_dir():
        result.add("entities_dir", 0, "PACKAGE_NOT_FOUND", "entities directory does not exist")
        return result
    if not root.is_dir():
        result.add("root", 0, "PACKAGE_NOT_FOUND", "root directory does not exist")
        return result
    for table in COUNT_TABLES:
        path = entities_root / f"{table}.jsonl"
        if not path.is_file():
            continue
        _load_jsonl_file(result, table, f"{table}.jsonl", path)
    ids = _check_duplicate_ids(result)
    _check_figures(result, root, {}, False, ids)
    _check_cross_references(result, ids, check_content_hash=not allow_legacy_content_hash)
    _check_parent_cycles(result)
    return result


def validate_package(
    package_dir: str | Path, *, allow_legacy_content_hash: bool = False
) -> dict[str, object]:
    """校验 ``<包目录>`` 并返回公开 JSON 报告 ``{ok, errors, counts}``（默认严格校验哈希）。"""
    return load_package(package_dir, allow_legacy_content_hash=allow_legacy_content_hash).report()


def validate_entities_dir(
    entities_dir: str | Path,
    root_dir: str | Path,
    *,
    allow_legacy_content_hash: bool = False,
) -> dict[str, object]:
    """校验 ``--entities-dir`` 模式并返回公开 JSON 报告 ``{ok, errors, counts}``（默认严格）。"""
    return load_entities_dir(
        entities_dir, root_dir, allow_legacy_content_hash=allow_legacy_content_hash
    ).report()


# ---------------------------------------------------------------------------
# 命令行入口
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate_import_package.py",
        description="校验 Q1 导入包并输出 JSON 报告（ok/errors/counts）。",
    )
    parser.add_argument("package", nargs="?", help="导入包目录（含 manifest.json）")
    parser.add_argument(
        "--entities-dir", help="直接读取 <dir>/*.jsonl 的实体目录（与 package 二选一）"
    )
    parser.add_argument(
        "--root", help="--entities-dir 模式的根目录（figures.jsonl.image_file 相对它解析）"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.entities_dir:
        if args.package:
            parser.error("package 与 --entities-dir 不能同时给出")
        if not args.root:
            parser.error("--entities-dir 需要同时给出 --root")
        report = validate_entities_dir(args.entities_dir, args.root)
    elif args.package:
        if args.root:
            parser.error("--root 只能与 --entities-dir 一起使用")
        report = validate_package(args.package)
    else:
        parser.error("需要给出 <包目录> 或 --entities-dir <dir> --root <dir>")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
