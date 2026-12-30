"""q1-content-v1 内容补全包：校验与导入共用的常量、解析、校验与只读数据库快照。

本模块只依赖标准库与 ``sqlite3``，不导入服务端模块。校验口径见
``docs/standards/08-content-processing-format.md``（第 3–4、6 节）与
``shared/import-templates/content-pack-v1/README.md``。

错误报告只含 ``file``/``line``/``code``/``message``：``message`` 仅描述字段路径或规则，
不回显题干、答案、解析、原文或字段值；``file`` 一律是包内相对路径（数据库级错误为空串）。
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

FORMAT_VERSION = "q1-content-v1"

#: manifest.entities / manifest.counts 允许且必填的三个键（也是报告 counts 的键顺序）。
ENTITY_KEYS: tuple[str, ...] = ("rubrics", "question_types", "question_links")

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
#: 导入包内允许的审核状态（approved 等只能由把关台流转产生）。
PACKAGE_STATUSES: tuple[str, ...] = ("draft", "pending_review")
APPLICABLE_FORMS: tuple[str, ...] = ("choice", "fill_blank", "solution", "experiment")
DIFFICULTIES: tuple[str, ...] = (
    "basic",
    "medium",
    "gaokao_final",
    "qiangji_reference",
    "extension",
)
EXAM_FREQUENCIES: tuple[str, ...] = ("high", "medium", "low", "unknown")

#: rubrics 表 10 列（顺序与迁移 0002_business_core.up.sql 一致）。
RUBRIC_COLUMNS: tuple[str, ...] = (
    "id",
    "question_id",
    "scoring_points",
    "total_points",
    "basis_sources",
    "status",
    "version",
    "ai_info",
    "created_at",
    "updated_at",
)
#: rubrics 表中以 TEXT 存 JSON 的列。
RUBRIC_JSON_COLUMNS: frozenset[str] = frozenset({"scoring_points", "basis_sources", "ai_info"})

#: question_types 表 19 列（顺序与迁移一致）。
QUESTION_TYPE_COLUMNS: tuple[str, ...] = (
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
    "status",
    "version",
    "sources",
    "ai_info",
    "created_at",
    "updated_at",
)
#: question_types 表中以 TEXT 存 JSON 的列。
QUESTION_TYPE_JSON_COLUMNS: frozenset[str] = frozenset(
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

#: questions 表 24 列（顺序与迁移一致；导入器只核对列清单，只更新其中 4 列）。
QUESTION_COLUMNS: tuple[str, ...] = (
    "id",
    "subject",
    "question_form",
    "stem",
    "options",
    "answer",
    "analysis",
    "rubric",
    "knowledge_points",
    "question_types",
    "thinking_methods",
    "literacies",
    "difficulty",
    "sources",
    "variation",
    "ai_info",
    "status",
    "ownership",
    "owner_account_id",
    "content_hash",
    "original_image_refs",
    "version",
    "created_at",
    "updated_at",
)

#: audit_logs 表 11 列（顺序与迁移一致）。
AUDIT_COLUMNS: tuple[str, ...] = (
    "id",
    "target_type",
    "target_id",
    "action",
    "submitted_by",
    "reviewed_by",
    "decision",
    "comment",
    "details",
    "target_version",
    "created_at",
)

# ---------------------------------------------------------------------------
# 错误与 JSON 解析
# ---------------------------------------------------------------------------

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}")


def make_error(file: str, line: int, code: str, message: str) -> dict[str, object]:
    """构造一条错误（只含文件/行号/代码/固定说明，不含任何字段值或原文）。"""
    return {"file": file, "line": int(line), "code": code, "message": message}


class _JsonError(ValueError):
    """行内 JSON 的固定错误类型（code 为 INVALID_JSON 或 DUPLICATE_KEY）。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _reject_constant(_token: str) -> Any:
    raise _JsonError("INVALID_JSON")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise _JsonError("INVALID_JSON")
    return value


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _JsonError("DUPLICATE_KEY")
        result[key] = value
    return result


def parse_json_text(text: str) -> Any:
    """解析 JSON 文本；NaN/Infinity（含溢出为无穷的数字）与重复键一律拒绝。"""
    return json.loads(
        text,
        object_pairs_hook=_no_duplicate_keys,
        parse_constant=_reject_constant,
        parse_float=_finite_float,
    )


# ---------------------------------------------------------------------------
# 基础类型判断与路径安全
# ---------------------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_datetime(value: Any) -> bool:
    """非空 ISO 8601 date-time 字符串（含日期与时间部分，可被 fromisoformat 解析）。"""
    if not isinstance(value, str) or not value:
        return False
    if _DATETIME_RE.match(value) is None:
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def resolve_inside(root: Path, relative: str) -> Path | None:
    """把相对路径解析到 ``root`` 内；越界、绝对路径、反斜杠、盘符、空段、``.``/``..`` 返回 None。"""
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        return None
    if "\\" in relative or relative.startswith("/") or _DRIVE_RE.match(relative):
        return None
    parts = relative.split("/")
    if any(part in ("", ".", "..") or ":" in part for part in parts):
        return None
    try:
        base = root.resolve()
        candidate = (root / relative).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(base):
        return None
    return candidate


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def dedupe_strings(values: list[str]) -> list[str]:
    """字符串列表去重并保持首次出现的顺序。"""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def parse_json_object(raw: Any) -> dict[str, Any]:
    """把数据库 JSON 文本解析为对象；非法或非对象返回空对象（防御损坏数据）。"""
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return raw if isinstance(raw, dict) else {}


def parse_json_string_array(raw: Any) -> list[str]:
    """把数据库 JSON 文本解析为字符串数组；非法或非数组返回空数组。"""
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return []
    else:
        parsed = raw
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, str)]


# ---------------------------------------------------------------------------
# 字段规格（手写轻量校验；全部字段必填、additionalProperties=false）
# ---------------------------------------------------------------------------

AI_INFO_FIELDS: dict[str, Any] = {
    "generated": "bool",
    "model": "nullable_str",
    "prompt_version": "nullable_str",
    "generated_at": "nullable_datetime",
    "validated": "nullable_bool",
    "notes": "nullable_str",
}

SCORING_POINT_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "description": "nonempty_str",
    "points": "points",
    "award_conditions": "nonempty_str",
    "deduction_conditions": "nullable_str",
    "norm_requirements": "nullable_str",
}

RUBRIC_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "question_id": "nullable_str",
    "scoring_points": ("array", ("object", SCORING_POINT_FIELDS), 1),
    "total_points": "points",
    "basis_sources": ("array", "nonempty_str", 0),
    "status": "str",
    "version": "int_ge1",
    "ai_info": ("object", AI_INFO_FIELDS),
    "created_at": "datetime_str",
    "updated_at": "datetime_str",
}

SIMILARITY_POINT_FIELDS: dict[str, Any] = {
    "stem_structure": "nonempty_str",
    "known_asked": "nonempty_str",
    "key_conditions": "nonempty_str",
    "asking_style": "nonempty_str",
    "common_traps": ("array", "str", 1),
}

SOLUTION_STEP_FIELDS: dict[str, Any] = {
    "step": "int_ge1",
    "action": "nonempty_str",
    "basis": "nonempty_str",
    "pitfall": "nullable_str",
}

PITFALLS_AND_NORMS_FIELDS: dict[str, Any] = {
    "common_mistakes": ("array", "nonempty_str", 1),
    "normative_requirements": ("array", "nonempty_str", 1),
}

DIFFICULTY_RANGE_FIELDS: dict[str, Any] = {
    "min": ("enum", DIFFICULTIES),
    "max": ("enum", DIFFICULTIES),
}

QUESTION_TYPE_FIELDS: dict[str, Any] = {
    "id": "nonempty_str",
    "name": "nonempty_str",
    "subject": ("enum", SUBJECTS),
    "applicable_forms": ("array", ("enum", APPLICABLE_FORMS), 1),
    "knowledge_points": ("array", "nonempty_str", 2),
    "thinking_methods": ("array", "nonempty_str", 1),
    "question_signals": ("array", "nonempty_str", 2),
    "similarity_points": ("object", SIMILARITY_POINT_FIELDS),
    "solution_flow": ("array", ("object", SOLUTION_STEP_FIELDS), 3),
    "pitfalls_and_norms": ("object", PITFALLS_AND_NORMS_FIELDS),
    "difficulty_range": ("object", DIFFICULTY_RANGE_FIELDS),
    "exam_frequency": ("enum", EXAM_FREQUENCIES),
    "typical_question_ids": ("array", "nonempty_str", 1),
    "status": "str",
    "version": "int_ge1",
    "sources": ("array", "nonempty_str", 1),
    "ai_info": ("object", AI_INFO_FIELDS),
    "created_at": "datetime_str",
    "updated_at": "datetime_str",
}

LINK_FIELDS: dict[str, Any] = {
    "question_id": "nonempty_str",
    "rubric_id": "nonempty_str",
    "question_types": ("array", "nonempty_str", 0),
}


class _RowContext:
    """单行校验上下文：把错误追加到共享错误列表，带上相对文件与物理行号。"""

    __slots__ = ("errors", "file", "line")

    def __init__(self, errors: list[dict[str, object]], file: str, line: int) -> None:
        self.errors = errors
        self.file = file
        self.line = line

    def add(self, code: str, message: str) -> None:
        self.errors.append(make_error(self.file, self.line, code, message))


def _check_object(
    ctx: _RowContext, value: dict[str, Any], fields: dict[str, Any], path: str
) -> None:
    """校验对象字段集合与各字段值（缺失必填、未知字段、递归值校验）。"""
    for key, sub_spec in fields.items():
        sub_path = f"{path}.{key}" if path else key
        if key not in value:
            ctx.add("SCHEMA_INVALID", f"missing required field '{sub_path}'")
            continue
        _check_spec(ctx, value[key], sub_spec, sub_path)
    for key in value:
        if key not in fields:
            sub_path = f"{path}.{key}" if path else key
            ctx.add("UNKNOWN_FIELD", f"unknown field '{sub_path}'")


def _check_spec(ctx: _RowContext, value: Any, spec: Any, path: str) -> None:
    """按规格递归校验一个值；错误只记录字段路径与规则，不记录字段值。"""
    if isinstance(spec, tuple):
        kind = spec[0]
        if kind == "enum":
            allowed = spec[1]
            if not isinstance(value, str) or value not in allowed:
                ctx.add("SCHEMA_INVALID", f"field '{path}' must be one of the allowed enum values")
            return
        if kind == "array":
            if not isinstance(value, list):
                ctx.add("SCHEMA_INVALID", f"field '{path}' must be an array")
                return
            min_items = spec[2]
            if len(value) < min_items:
                ctx.add(
                    "SCHEMA_INVALID",
                    f"field '{path}' must contain at least {min_items} item(s)",
                )
            for index, item in enumerate(value):
                _check_spec(ctx, item, spec[1], f"{path}[{index}]")
            return
        if kind == "object":
            if not isinstance(value, dict):
                ctx.add("SCHEMA_INVALID", f"field '{path}' must be an object")
                return
            _check_object(ctx, value, spec[1], path)
            return
        raise AssertionError(f"unknown spec kind: {kind!r}")

    if spec == "str":
        if not isinstance(value, str):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a string")
    elif spec == "nonempty_str":
        if not isinstance(value, str):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a string")
        elif value == "":
            ctx.add("SCHEMA_INVALID", f"field '{path}' must not be empty")
    elif spec == "nullable_str":
        if value is not None and not isinstance(value, str):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a string or null")
    elif spec == "bool":
        if not isinstance(value, bool):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a boolean")
    elif spec == "nullable_bool":
        if value is not None and not isinstance(value, bool):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a boolean or null")
    elif spec == "int_ge1":
        if not _is_int(value):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be an integer")
        elif value < 1:
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be >= 1")
    elif spec == "points":
        if not _is_number(value):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a finite number")
        elif value < 0:
            ctx.add("POINTS_MISMATCH", f"field '{path}' must be >= 0")
    elif spec == "datetime_str":
        if not isinstance(value, str):
            ctx.add("SCHEMA_INVALID", f"field '{path}' must be a string")
        elif not _is_datetime(value):
            ctx.add(
                "SCHEMA_INVALID", f"field '{path}' must be a non-empty ISO 8601 date-time string"
            )
    elif spec == "nullable_datetime":
        if value is not None and not _is_datetime(value):
            ctx.add(
                "SCHEMA_INVALID", f"field '{path}' must be an ISO 8601 date-time string or null"
            )
    else:
        raise AssertionError(f"unknown spec: {spec!r}")


def _check_status(ctx: _RowContext, status: Any) -> None:
    """导入包 status 只允许 draft/pending_review；非字符串由字段规格报 SCHEMA_INVALID。"""
    if isinstance(status, str) and status not in PACKAGE_STATUSES:
        ctx.add(
            "INVALID_STATUS",
            "field 'status' must be 'draft' or 'pending_review' in an import package",
        )


def _check_ai_info(ctx: _RowContext, ai: Any, path: str) -> None:
    """ai_info 六键必填（由字段规格检查）；generated=true 时 model 等三键非空。"""
    if not isinstance(ai, dict) or ai.get("generated") is not True:
        return
    for key in ("model", "prompt_version", "generated_at"):
        value = ai.get(key)
        if value is None or (isinstance(value, str) and value.strip() == ""):
            ctx.add(
                "SCHEMA_INVALID",
                f"field '{path}.{key}' must be a non-empty string when '{path}.generated' is true",
            )


def _check_rubric_row(ctx: _RowContext, row: dict[str, Any]) -> None:
    """rubric 行：schema 字段 + S2 附加约束（id 规则、采分点、分值、依据、状态、ai_info）。"""
    _check_object(ctx, row, RUBRIC_FIELDS, "")
    _check_status(ctx, row.get("status"))
    _check_ai_info(ctx, row.get("ai_info"), "ai_info")

    rid = row.get("id")
    qid = row.get("question_id")
    version = row.get("version")
    if qid is None or qid == "":
        ctx.add("SCHEMA_INVALID", "field 'question_id' must be a non-empty string")
    if (
        isinstance(rid, str)
        and rid
        and isinstance(qid, str)
        and qid
        and _is_int(version)
        and version >= 1
        and rid != f"rb-{qid}-v{version}"
    ):
        ctx.add("SCHEMA_INVALID", "field 'id' must follow rb-<question_id>-v<version>")

    points = row.get("scoring_points")
    if isinstance(points, list):
        seen_sp: set[str] = set()
        numeric: list[float] = []
        all_valid = True
        for index, item in enumerate(points):
            if not isinstance(item, dict):
                all_valid = False
                continue
            sid = item.get("id")
            if isinstance(sid, str):
                expected = f"sp-{index + 1:02d}"
                if sid in seen_sp:
                    ctx.add(
                        "POINTS_MISMATCH",
                        f"field 'scoring_points[{index}].id' duplicates another scoring point id",
                    )
                elif sid != expected:
                    ctx.add(
                        "POINTS_MISMATCH",
                        f"field 'scoring_points[{index}].id' must be '{expected}' "
                        "(ids consecutive from sp-01)",
                    )
                seen_sp.add(sid)
            pv = item.get("points")
            if _is_number(pv) and pv >= 0:
                numeric.append(float(pv))
            else:
                all_valid = False
        total = row.get("total_points")
        if all_valid and _is_number(total) and total >= 0:
            if not math.isclose(sum(numeric), float(total), rel_tol=1e-9, abs_tol=1e-9):
                ctx.add(
                    "POINTS_MISMATCH",
                    "field 'total_points' must equal the sum of scoring_points[].points",
                )

    basis = row.get("basis_sources")
    if isinstance(basis, list) and len(basis) == 0:
        ctx.add("SCHEMA_INVALID", "field 'basis_sources' must not be empty")


def _check_question_type_row(
    ctx: _RowContext, row: dict[str, Any], manifest_subject: str | None
) -> None:
    """question_type 行：schema 字段 + S2 附加约束（id/name、subject、流程步号、难度区间等）。"""
    _check_object(ctx, row, QUESTION_TYPE_FIELDS, "")
    _check_status(ctx, row.get("status"))
    _check_ai_info(ctx, row.get("ai_info"), "ai_info")

    tid = row.get("id")
    if isinstance(tid, str) and tid and not tid.startswith("qt-"):
        ctx.add("SCHEMA_INVALID", "field 'id' must start with 'qt-'")

    subject = row.get("subject")
    if (
        isinstance(subject, str)
        and subject in SUBJECTS
        and isinstance(manifest_subject, str)
        and manifest_subject in SUBJECTS
        and subject not in ("physics", manifest_subject)
    ):
        ctx.add("SCHEMA_INVALID", "field 'subject' must be 'physics' or the manifest subject")

    flow = row.get("solution_flow")
    if isinstance(flow, list):
        for index, item in enumerate(flow):
            if isinstance(item, dict) and _is_int(item.get("step")) and item["step"] != index + 1:
                ctx.add(
                    "SCHEMA_INVALID",
                    f"field 'solution_flow[{index}].step' must be {index + 1} "
                    "(steps consecutive from 1)",
                )

    difficulty = row.get("difficulty_range")
    if isinstance(difficulty, dict):
        low = difficulty.get("min")
        high = difficulty.get("max")
        if (
            isinstance(low, str)
            and isinstance(high, str)
            and low in DIFFICULTIES
            and high in DIFFICULTIES
            and DIFFICULTIES.index(low) > DIFFICULTIES.index(high)
        ):
            ctx.add("SCHEMA_INVALID", "field 'difficulty_range.min' must not be higher than 'max'")


def validate_row(
    entity: str,
    row: dict[str, Any],
    ctx: _RowContext,
    manifest_subject: str | None,
) -> None:
    """按实体类型校验一行（字段规格 + 行内附加约束）。"""
    if entity == "rubrics":
        _check_rubric_row(ctx, row)
    elif entity == "question_types":
        _check_question_type_row(ctx, row, manifest_subject)
    else:
        _check_object(ctx, row, LINK_FIELDS, "")


# ---------------------------------------------------------------------------
# 数据库只读快照与行比较
# ---------------------------------------------------------------------------


class DatabaseUnavailable(Exception):
    """目标 SQLite 无法以只读方式打开（不存在、不是数据库、不可读）。"""


class DatabaseSchemaError(Exception):
    """目标 SQLite 缺少内容补全包校验所需的表或列。"""


@dataclass
class DatabaseState:
    """只读校验/计划所需的数据库快照（键均为字符串 ID）。"""

    questions: dict[str, dict[str, Any]] = field(default_factory=dict)
    sources: set[str] = field(default_factory=set)
    knowledge_nodes: set[str] = field(default_factory=set)
    rubrics: dict[str, dict[str, Any]] = field(default_factory=dict)
    question_types: dict[str, dict[str, Any]] = field(default_factory=dict)
    rubric_pairs: dict[tuple[str, int], str] = field(default_factory=dict)


def open_readonly(db_path: str | Path) -> sqlite3.Connection:
    """以只读 URI 打开已存在的 SQLite 文件（不创建文件、不迁移、不写库）。"""
    path = Path(db_path)
    try:
        if not path.is_file():
            raise DatabaseUnavailable("database file does not exist")
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    except (OSError, sqlite3.Error) as exc:
        raise DatabaseUnavailable("cannot open database read-only") from exc
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
    except sqlite3.Error as exc:
        conn.close()
        raise DatabaseUnavailable("cannot open database read-only") from exc
    return conn


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def load_db_state(conn: sqlite3.Connection) -> DatabaseState:
    """读取校验所需的数据库快照；缺表/缺列抛 :class:`DatabaseSchemaError`。"""
    required = ("questions", "sources", "knowledge_nodes", "question_types", "rubrics")
    state = DatabaseState()
    try:
        for table in required:
            if not _table_exists(conn, table):
                raise DatabaseSchemaError(table)
        for row in conn.execute("SELECT id, status, rubric, question_types FROM questions"):
            state.questions[str(row["id"])] = {
                "status": str(row["status"]),
                "rubric": parse_json_object(row["rubric"]),
                "question_types": parse_json_string_array(row["question_types"]),
            }
        state.sources = {str(row["id"]) for row in conn.execute("SELECT id FROM sources")}
        state.knowledge_nodes = {
            str(row["id"]) for row in conn.execute("SELECT id FROM knowledge_nodes")
        }
        rubric_sql = f"SELECT {', '.join(RUBRIC_COLUMNS)} FROM rubrics"
        for row in conn.execute(rubric_sql):
            item = {column: row[column] for column in RUBRIC_COLUMNS}
            rid = str(item["id"])
            state.rubrics[rid] = item
            owner = item["question_id"]
            version = item["version"]
            if isinstance(owner, str) and _is_int(version):
                state.rubric_pairs[(owner, version)] = rid
        type_sql = f"SELECT {', '.join(QUESTION_TYPE_COLUMNS)} FROM question_types"
        for row in conn.execute(type_sql):
            item = {column: row[column] for column in QUESTION_TYPE_COLUMNS}
            state.question_types[str(item["id"])] = item
    except sqlite3.Error as exc:
        raise DatabaseSchemaError("required tables or columns are missing") from exc
    return state


def rows_equal(
    existing: dict[str, Any],
    row: dict[str, Any],
    columns: tuple[str, ...],
    json_columns: frozenset[str],
) -> tuple[bool, str]:
    """比较数据库已存在行与包内行（JSON 列按语义比较）；返回 (是否一致, 首个不同列名)。"""
    for column in columns:
        old_value = existing.get(column)
        new_value = row.get(column)
        if column in json_columns:
            if isinstance(old_value, str):
                try:
                    old_parsed: Any = json.loads(old_value)
                except ValueError:
                    return False, column
            else:
                old_parsed = old_value
            if old_parsed != new_value:
                return False, column
        elif old_value != new_value:
            return False, column
    return True, ""


# ---------------------------------------------------------------------------
# 校验结果与加载
# ---------------------------------------------------------------------------


@dataclass
class LoadedPackage:
    """校验/加载结果（导入器复用内部字段；公开报告只取 ok/errors/counts/db_checked）。"""

    errors: list[dict[str, object]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=lambda: {key: 0 for key in ENTITY_KEYS})
    records: dict[str, list[dict[str, Any]]] = field(
        default_factory=lambda: {key: [] for key in ENTITY_KEYS}
    )
    lines: dict[str, list[int]] = field(default_factory=lambda: {key: [] for key in ENTITY_KEYS})
    files: dict[str, list[str]] = field(default_factory=lambda: {key: [] for key in ENTITY_KEYS})
    manifest: dict[str, Any] | None = None
    db_checked: bool = False
    db_state: DatabaseState | None = None

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, file: str, line: int, code: str, message: str) -> None:
        self.errors.append(make_error(file, line, code, message))

    def report(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "counts": {key: int(self.counts[key]) for key in ENTITY_KEYS},
            "db_checked": bool(self.db_checked),
        }


def _validate_manifest(
    result: LoadedPackage, manifest: dict[str, Any], root: Path
) -> tuple[dict[str, tuple[str, Path]], dict[str, int] | None]:
    """校验 manifest 顶层与 entities/counts；返回可读实体文件映射与合法的 counts 声明。"""
    allowed = {"format_version", "name", "subject", "description", "entities", "counts"}
    for key in ("format_version", "name", "subject", "entities"):
        if key not in manifest:
            result.add("manifest.json", 0, "MANIFEST_INVALID", f"missing required field '{key}'")
    for key in manifest:
        if key not in allowed:
            result.add("manifest.json", 0, "UNKNOWN_FIELD", f"unknown field '{key}'")

    if "format_version" in manifest:
        format_version = manifest["format_version"]
        if not isinstance(format_version, str):
            result.add(
                "manifest.json", 0, "MANIFEST_INVALID", "field 'format_version' must be a string"
            )
        elif format_version != FORMAT_VERSION:
            result.add(
                "manifest.json",
                0,
                "UNSUPPORTED_FORMAT_VERSION",
                "field 'format_version' is not a supported format version",
            )
    if "name" in manifest:
        name = manifest["name"]
        if not isinstance(name, str) or name.strip() == "":
            result.add(
                "manifest.json", 0, "MANIFEST_INVALID", "field 'name' must be a non-empty string"
            )
    if "subject" in manifest:
        subject = manifest["subject"]
        if not isinstance(subject, str) or subject not in SUBJECTS:
            result.add(
                "manifest.json",
                0,
                "MANIFEST_INVALID",
                "field 'subject' must be one of the allowed enum values",
            )
    if "description" in manifest and not isinstance(manifest["description"], str):
        result.add("manifest.json", 0, "MANIFEST_INVALID", "field 'description' must be a string")

    entity_files: dict[str, tuple[str, Path]] = {}
    entities = manifest.get("entities")
    if "entities" in manifest and not isinstance(entities, dict):
        result.add("manifest.json", 0, "MANIFEST_INVALID", "field 'entities' must be an object")
    elif isinstance(entities, dict):
        for key in ENTITY_KEYS:
            if key not in entities:
                result.add(
                    "manifest.json",
                    0,
                    "MANIFEST_INVALID",
                    f"missing required field 'entities.{key}'",
                )
        for key in entities:
            if key not in ENTITY_KEYS:
                result.add("manifest.json", 0, "UNKNOWN_FIELD", f"unknown field 'entities.{key}'")
        for key in ENTITY_KEYS:
            if key not in entities:
                continue
            rel = entities[key]
            if not isinstance(rel, str) or rel == "":
                result.add(
                    "manifest.json",
                    0,
                    "MANIFEST_INVALID",
                    f"field 'entities.{key}' must be a non-empty string",
                )
                continue
            resolved = resolve_inside(root, rel)
            if resolved is None:
                result.add(
                    "manifest.json",
                    0,
                    "UNSAFE_PATH",
                    f"field 'entities.{key}' must be a safe relative path inside the package",
                )
                continue
            if not resolved.is_file():
                result.add(rel, 0, "ENTITY_FILE_MISSING", f"entities.{key} file does not exist")
                continue
            entity_files[key] = (rel, resolved)

    declared: dict[str, int] | None = None
    if "counts" in manifest:
        counts = manifest["counts"]
        if not isinstance(counts, dict):
            result.add("manifest.json", 0, "MANIFEST_INVALID", "field 'counts' must be an object")
        else:
            valid = True
            for key in ENTITY_KEYS:
                if key not in counts:
                    result.add(
                        "manifest.json",
                        0,
                        "MANIFEST_INVALID",
                        f"missing required field 'counts.{key}'",
                    )
                    valid = False
            for key in counts:
                if key not in ENTITY_KEYS:
                    result.add("manifest.json", 0, "UNKNOWN_FIELD", f"unknown field 'counts.{key}'")
                    valid = False
            for key in ENTITY_KEYS:
                if key not in counts:
                    continue
                value = counts[key]
                if not _is_int(value) or value < 0:
                    result.add(
                        "manifest.json",
                        0,
                        "MANIFEST_INVALID",
                        f"field 'counts.{key}' must be a non-negative integer",
                    )
                    valid = False
            if valid:
                declared = {key: int(counts[key]) for key in ENTITY_KEYS}
    return entity_files, declared


def _load_jsonl_file(
    result: LoadedPackage,
    entity: str,
    label: str,
    path: Path,
    manifest_subject: str | None,
) -> bool:
    """读取一个实体 JSONL（UTF-8 容忍 BOM、空行跳过、物理行号 1 起）；返回是否可读。"""
    text = _read_text(path)
    if text is None:
        result.add(label, 0, "INVALID_JSON", "file is not readable UTF-8 text")
        return False
    for line_no, raw in enumerate(text.splitlines(), start=1):
        if raw.strip() == "":
            continue
        result.counts[entity] += 1
        try:
            parsed = parse_json_text(raw)
        except _JsonError as exc:
            message = (
                "line contains duplicate object keys"
                if exc.code == "DUPLICATE_KEY"
                else "line is not valid JSON"
            )
            result.add(label, line_no, exc.code, message)
            continue
        except (ValueError, RecursionError):
            result.add(label, line_no, "INVALID_JSON", "line is not valid JSON")
            continue
        if not isinstance(parsed, dict):
            result.add(label, line_no, "SCHEMA_INVALID", "line must be a JSON object")
            continue
        result.records[entity].append(parsed)
        result.lines[entity].append(line_no)
        result.files[entity].append(label)
        validate_row(entity, parsed, _RowContext(result.errors, label, line_no), manifest_subject)
    return True


def _check_unique_ids(result: LoadedPackage) -> None:
    """包内唯一性：rubric id 与 (question_id, version)；题型卡 id 与 name；link 的 question_id。"""
    seen_rubric_ids: set[str] = set()
    seen_pairs: set[tuple[str, int]] = set()
    for row, line, file in zip(
        result.records["rubrics"], result.lines["rubrics"], result.files["rubrics"], strict=True
    ):
        ctx = _RowContext(result.errors, file, line)
        rid = row.get("id")
        qid = row.get("question_id")
        version = row.get("version")
        duplicate_id = False
        if isinstance(rid, str) and rid:
            if rid in seen_rubric_ids:
                ctx.add("DUPLICATE_ID", "field 'id' duplicates another rubric id in the package")
                duplicate_id = True
            seen_rubric_ids.add(rid)
        if isinstance(qid, str) and qid and _is_int(version):
            pair = (qid, version)
            if pair in seen_pairs and not duplicate_id:
                ctx.add(
                    "DUPLICATE_ID",
                    "field '(question_id, version)' duplicates another rubric in the package",
                )
            seen_pairs.add(pair)

    seen_type_ids: set[str] = set()
    seen_names: set[str] = set()
    for row, line, file in zip(
        result.records["question_types"],
        result.lines["question_types"],
        result.files["question_types"],
        strict=True,
    ):
        ctx = _RowContext(result.errors, file, line)
        tid = row.get("id")
        name = row.get("name")
        if isinstance(tid, str) and tid:
            if tid in seen_type_ids:
                ctx.add(
                    "DUPLICATE_ID", "field 'id' duplicates another question_type id in the package"
                )
            seen_type_ids.add(tid)
        if isinstance(name, str) and name:
            if name in seen_names:
                ctx.add(
                    "DUPLICATE_ID",
                    "field 'name' duplicates another question_type name in the package",
                )
            seen_names.add(name)

    seen_question_ids: set[str] = set()
    for row, line, file in zip(
        result.records["question_links"],
        result.lines["question_links"],
        result.files["question_links"],
        strict=True,
    ):
        qid = row.get("question_id")
        if isinstance(qid, str) and qid:
            if qid in seen_question_ids:
                result.add(
                    file,
                    line,
                    "DUPLICATE_ID",
                    "field 'question_id' duplicates another question link in the package",
                )
            seen_question_ids.add(qid)


def _check_package_references(result: LoadedPackage) -> None:
    """包内引用：question_links.rubric_id 必须指向本包 rubric，且归属题一致。"""
    rubric_owner: dict[str, Any] = {}
    for row in result.records["rubrics"]:
        rid = row.get("id")
        if isinstance(rid, str) and rid and rid not in rubric_owner:
            rubric_owner[rid] = row.get("question_id")
    for row, line, file in zip(
        result.records["question_links"],
        result.lines["question_links"],
        result.files["question_links"],
        strict=True,
    ):
        rid = row.get("rubric_id")
        qid = row.get("question_id")
        if not isinstance(rid, str) or not rid:
            continue
        if rid not in rubric_owner:
            result.add(
                file,
                line,
                "BROKEN_REF",
                "field 'rubric_id' does not reference a rubric in this package",
            )
            continue
        owner = rubric_owner[rid]
        if isinstance(owner, str) and owner and isinstance(qid, str) and qid and owner != qid:
            result.add(
                file,
                line,
                "BROKEN_REF",
                "field 'rubric_id' references a rubric bound to a different question_id",
            )


def _check_db_references(result: LoadedPackage, state: DatabaseState) -> None:
    """--db 只读引用校验：存在性、approved、已有 rubric_id 冲突、库中同 id 行内容冲突。"""
    for row, line, file in zip(
        result.records["rubrics"], result.lines["rubrics"], result.files["rubrics"], strict=True
    ):
        ctx = _RowContext(result.errors, file, line)
        qid = row.get("question_id")
        if isinstance(qid, str) and qid:
            question = state.questions.get(qid)
            if question is None:
                ctx.add(
                    "BROKEN_REF",
                    "field 'question_id' does not reference an existing question in the database",
                )
            elif question["status"] != "approved":
                ctx.add(
                    "TARGET_NOT_APPROVED",
                    "field 'question_id' references a question that is not approved",
                )
        basis = row.get("basis_sources")
        if isinstance(basis, list):
            for index, sid in enumerate(basis):
                if isinstance(sid, str) and sid and sid not in state.sources:
                    ctx.add(
                        "BROKEN_REF",
                        f"field 'basis_sources[{index}]' references a source that does not "
                        "exist in the database",
                    )
        rid = row.get("id")
        if isinstance(rid, str) and rid:
            existing = state.rubrics.get(rid)
            if existing is not None:
                same, column = rows_equal(existing, row, RUBRIC_COLUMNS, RUBRIC_JSON_COLUMNS)
                if not same:
                    ctx.add(
                        "CONFLICT_EXISTING_ROW",
                        "table 'rubrics': existing row with the same id has different content "
                        f"(column '{column}')",
                    )
            version = row.get("version")
            if isinstance(qid, str) and qid and _is_int(version):
                owner = state.rubric_pairs.get((qid, version))
                if owner is not None and owner != rid:
                    ctx.add(
                        "CONFLICT_EXISTING_ROW",
                        "table 'rubrics': a row with the same (question_id, version) already "
                        "exists in the database",
                    )

    for row, line, file in zip(
        result.records["question_types"],
        result.lines["question_types"],
        result.files["question_types"],
        strict=True,
    ):
        ctx = _RowContext(result.errors, file, line)
        knowledge = row.get("knowledge_points")
        if isinstance(knowledge, list):
            for index, nid in enumerate(knowledge):
                if isinstance(nid, str) and nid and nid not in state.knowledge_nodes:
                    ctx.add(
                        "BROKEN_REF",
                        f"field 'knowledge_points[{index}]' references a knowledge node that "
                        "does not exist in the database",
                    )
        typical = row.get("typical_question_ids")
        if isinstance(typical, list):
            for index, tid in enumerate(typical):
                if not isinstance(tid, str) or not tid:
                    continue
                question = state.questions.get(tid)
                if question is None:
                    ctx.add(
                        "BROKEN_REF",
                        f"field 'typical_question_ids[{index}]' does not reference an existing "
                        "question in the database",
                    )
                elif question["status"] != "approved":
                    ctx.add(
                        "TARGET_NOT_APPROVED",
                        f"field 'typical_question_ids[{index}]' references a question that is "
                        "not approved",
                    )
        sources = row.get("sources")
        if isinstance(sources, list):
            for index, sid in enumerate(sources):
                if isinstance(sid, str) and sid and sid not in state.sources:
                    ctx.add(
                        "BROKEN_REF",
                        f"field 'sources[{index}]' references a source that does not exist in "
                        "the database",
                    )
        tid = row.get("id")
        if isinstance(tid, str) and tid:
            existing = state.question_types.get(tid)
            if existing is not None:
                same, column = rows_equal(
                    existing, row, QUESTION_TYPE_COLUMNS, QUESTION_TYPE_JSON_COLUMNS
                )
                if not same:
                    ctx.add(
                        "CONFLICT_EXISTING_ROW",
                        "table 'question_types': existing row with the same id has different "
                        f"content (column '{column}')",
                    )

    package_type_ids = {
        row["id"]
        for row in result.records["question_types"]
        if isinstance(row.get("id"), str) and row.get("id")
    }
    for row, line, file in zip(
        result.records["question_links"],
        result.lines["question_links"],
        result.files["question_links"],
        strict=True,
    ):
        ctx = _RowContext(result.errors, file, line)
        qid = row.get("question_id")
        rid = row.get("rubric_id")
        if isinstance(qid, str) and qid:
            question = state.questions.get(qid)
            if question is None:
                ctx.add(
                    "BROKEN_REF",
                    "field 'question_id' does not reference an existing question in the database",
                )
            else:
                if question["status"] != "approved":
                    ctx.add(
                        "TARGET_NOT_APPROVED",
                        "field 'question_id' references a question that is not approved",
                    )
                if isinstance(rid, str) and rid:
                    existing_rid = question["rubric"].get("rubric_id")
                    if isinstance(existing_rid, str) and existing_rid and existing_rid != rid:
                        ctx.add(
                            "CONFLICT_EXISTING_RUBRIC",
                            "question already has a different rubric_id in the database",
                        )
        types = row.get("question_types")
        if isinstance(types, list):
            for index, tid in enumerate(types):
                if (
                    isinstance(tid, str)
                    and tid
                    and tid not in package_type_ids
                    and tid not in state.question_types
                ):
                    ctx.add(
                        "BROKEN_REF",
                        f"field 'question_types[{index}]' references a question type that does "
                        "not exist in the package or the database",
                    )


def load_package(package_dir: str | Path, *, db_path: str | Path | None = None) -> LoadedPackage:
    """加载并校验 ``<包目录>``；给出 ``db_path`` 时追加只读引用/冲突校验。"""
    result = LoadedPackage()
    root = Path(package_dir)
    if not root.is_dir():
        result.add("manifest.json", 0, "PACKAGE_NOT_FOUND", "package directory does not exist")
        return result
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        result.add("manifest.json", 0, "MANIFEST_INVALID", "manifest.json does not exist")
        return result
    text = _read_text(manifest_path)
    if text is None:
        result.add(
            "manifest.json", 0, "MANIFEST_INVALID", "manifest.json is not readable UTF-8 text"
        )
        return result
    try:
        manifest = parse_json_text(text)
    except _JsonError as exc:
        message = (
            "manifest.json contains duplicate object keys"
            if exc.code == "DUPLICATE_KEY"
            else "manifest.json is not valid JSON"
        )
        result.add("manifest.json", 0, "MANIFEST_INVALID", message)
        return result
    except (ValueError, RecursionError):
        result.add("manifest.json", 0, "MANIFEST_INVALID", "manifest.json is not valid JSON")
        return result
    if not isinstance(manifest, dict):
        result.add("manifest.json", 0, "MANIFEST_INVALID", "manifest.json must be a JSON object")
        return result
    result.manifest = manifest

    entity_files, declared = _validate_manifest(result, manifest, root)
    subject = manifest.get("subject")
    manifest_subject = subject if isinstance(subject, str) and subject in SUBJECTS else None

    readable: dict[str, bool] = {}
    for entity in ENTITY_KEYS:
        if entity not in entity_files:
            continue
        label, path = entity_files[entity]
        readable[entity] = _load_jsonl_file(result, entity, label, path, manifest_subject)

    if declared is not None:
        for entity in ENTITY_KEYS:
            if readable.get(entity, False) and declared[entity] != result.counts[entity]:
                result.add(
                    "manifest.json",
                    0,
                    "COUNTS_MISMATCH",
                    f"field 'counts.{entity}' does not match the number of non-empty lines in "
                    "the entity file",
                )

    _check_unique_ids(result)
    _check_package_references(result)

    if db_path is not None:
        try:
            conn = open_readonly(db_path)
        except DatabaseUnavailable:
            result.add("", 0, "DATABASE_ERROR", "database is not readable in read-only mode")
            return result
        result.db_checked = True
        try:
            state = load_db_state(conn)
        except DatabaseSchemaError:
            result.add(
                "", 0, "SCHEMA_MISMATCH", "database schema is missing required tables or columns"
            )
            return result
        finally:
            conn.close()
        result.db_state = state
        _check_db_references(result, state)
    return result
