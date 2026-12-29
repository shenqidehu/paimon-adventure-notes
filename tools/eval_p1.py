"""P1 录入识别评测骨架（纯标准库，不接真实 OCR/多模态）。

用法::

    python tools/eval_p1.py --golden shared/samples/eval-p1 \\
        --predictions shared/samples/eval-p1/predictions-mock.jsonl
    python tools/eval_p1.py --golden shared/samples/eval-p1 --self-check
    python tools/eval_p1.py --golden shared/samples/eval-p1 \\
        --predictions shared/samples/eval-p1/predictions-imperfect.jsonl \\
        --out .cache/eval-p1-report.json

读取 ``<golden>/cases.jsonl`` 与预测 JSONL，按 ``id`` 对齐后输出 JSON 报告。
报告只包含 id、题号、指标、差异字段名、错误码与固定说明，不包含题干、答案、
LaTeX 或手写原文。stdout 输出 ASCII 安全的完整 JSON；``--out`` 另写 UTF-8 可读文件。
退出码：0 表示无错误且达到阈值（或自检满分）；1 表示未通过、输入错误或自检失败。

指标口径（每个 case 先算，再对成功评估的 case 做简单平均得到 overall）：

- ``cut_count_exact``：预测题数与期望题数相等为 1.0，否则 0.0。
- ``cut_match``：按 ``no`` 对齐的题数 / 期望题数。
- ``stem_similarity``：对齐题上归一化题干的 ``difflib.SequenceMatcher`` 相似度平均值；
  无对齐题记 0.0（缺失题不额外按 0 分拉低该相似度，由 ``cut_match``/``stem_exact`` 反映）。
- ``stem_exact`` / ``latex_exact`` / ``answer_exact``：对齐且对应字段规范化后完全一致的
  题数 / 期望题数；缺失题、错题号题不计命中。
- ``handwriting_exact``：整页手写文本列表规范化后逐项、按顺序完全一致为 1.0，否则 0.0。
- ``erased_exact``：擦除状态布尔值相等为 1.0，否则 0.0。
- 文本归一化：NFKC、casefold、去掉所有空白；LaTeX 逐项 NFKC、去掉所有空白，
  不改变命令大小写，不做语义等价（例如 ``\\frac`` 与 ``\\dfrac`` 视为不同）。
- ``overall``：成功评估的 case 上各指标的简单平均（macro）；无成功评估的 case 时各项为 0.0。
- ``latency_ms`` / ``tokens``：仅统计成功评估的预测行，给出 total、avg、count。
- ``passed``：无 errors 且 overall 的 ``stem_similarity >= min_stem``、
  ``latex_exact >= min_latex``、``answer_exact >= min_answer``；其余指标为观测项。
- 输入错误（缺预测、多预测、重复 id、坏 JSON、字段/类型错误等）记入 ``errors`` 并使
  ``ok``/``passed`` 为 false、退出码 1；对应 case 不参与 overall。
"""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import math
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, NoReturn

GOLDEN_FILENAME = "cases.jsonl"
ROUND_DIGITS = 6
EXIT_SUCCESS = 0
EXIT_FAILURE = 1

METRIC_KEYS: tuple[str, ...] = (
    "cut_count_exact",
    "cut_match",
    "stem_similarity",
    "stem_exact",
    "latex_exact",
    "answer_exact",
    "handwriting_exact",
    "erased_exact",
)
QUESTION_FIELDS = frozenset({"no", "stem_text", "latex", "answer"})
RESULT_FIELDS = frozenset({"questions", "handwriting", "erased"})
GOLDEN_ROW_FIELDS = frozenset({"id", "page_ref", "expected"})
PREDICTION_ROW_FIELDS = frozenset({"id", "elapsed_ms", "tokens", "predicted"})
DEFAULT_THRESHOLDS: dict[str, float] = {"min_stem": 0.95, "min_latex": 0.9, "min_answer": 0.9}


class _CliUsageError(Exception):
    """命令行参数无效（由自定义 ArgumentParser 抛出，不携带原始参数值）。"""


class _JsonArgumentParser(argparse.ArgumentParser):
    """把 argparse 的用法错误转成统一的 JSON 错误报告（退出码 1）。"""

    def error(self, message: str) -> NoReturn:
        raise _CliUsageError from None


def _round(value: float) -> float:
    return round(float(value), ROUND_DIGITS)


def normalize_text(value: str) -> str:
    """题干/答案/手写文本归一化：NFKC（全半角统一）、casefold、去掉所有空白。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value).casefold())


def normalize_latex_item(value: str) -> str:
    """单条 LaTeX 归一化：NFKC、去掉所有空白；保留命令大小写，不做语义等价。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def _normalize_latex_list(items: list[str]) -> list[str]:
    return [normalize_latex_item(item) for item in items]


def _normalize_text_list(items: list[str]) -> list[str]:
    return [normalize_text(item) for item in items]


def _is_valid_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    if isinstance(value, float):
        return math.isfinite(value) and value >= 0
    return False


def _is_valid_threshold(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )


def _error(
    code: str,
    source: str,
    message: str,
    *,
    line: int | None = None,
    case_id: str | None = None,
    field: str | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "source": source,
        "line": line,
        "id": case_id,
        "field": field,
        "message": message,
    }


def _reject_constant(token: str) -> Any:
    raise ValueError("non-finite JSON constant")


def _object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _load_jsonl(
    path: Path, source: str
) -> tuple[list[tuple[int, dict[str, Any]]], list[dict[str, Any]]]:
    """读取 JSONL；坏行只记稳定错误码，不携带原文、路径或字段值。"""
    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[dict[str, Any]] = []
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        errors.append(_error("FILE_NOT_FOUND", source, "输入文件不存在"))
        return rows, errors
    except UnicodeDecodeError:
        errors.append(_error("INVALID_ENCODING", source, "输入文件不是有效的 UTF-8 文本"))
        return rows, errors
    except OSError:
        errors.append(_error("FILE_UNREADABLE", source, "输入文件无法读取"))
        return rows, errors
    for line_no, raw_line in enumerate(raw.splitlines(), start=1):
        if not raw_line.strip():
            continue
        try:
            obj = json.loads(
                raw_line,
                parse_constant=_reject_constant,
                object_pairs_hook=_object_without_duplicate_keys,
            )
        except ValueError:
            errors.append(_error("INVALID_JSON", source, "该行不是有效的 JSON 对象", line=line_no))
            continue
        if not isinstance(obj, dict):
            errors.append(
                _error("INVALID_FORMAT", source, "该行顶层必须是 JSON 对象", line=line_no)
            )
            continue
        rows.append((line_no, obj))
    return rows, errors


def _check_fields(
    obj: dict[str, Any],
    expected_fields: frozenset[str],
    source: str,
    line: int,
    case_id: str | None,
    prefix: str,
    errors: list[dict[str, Any]],
) -> bool:
    present = set(obj.keys())
    ok = True
    for missing in sorted(expected_fields - present):
        field = f"{prefix}.{missing}" if prefix else missing
        errors.append(
            _error("MISSING_FIELD", source, "缺少必填字段", line=line, case_id=case_id, field=field)
        )
        ok = False
    for extra in sorted(present - expected_fields):
        field = f"{prefix}.{extra}" if prefix else extra
        errors.append(
            _error(
                "UNKNOWN_FIELD", source, "包含未定义字段", line=line, case_id=case_id, field=field
            )
        )
        ok = False
    return ok


def _validate_questions(
    raw: Any,
    *,
    source: str,
    line: int,
    case_id: str | None,
    prefix: str,
    require_non_empty: bool,
    errors: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    questions_field = f"{prefix}.questions" if prefix else "questions"
    if not isinstance(raw, list):
        errors.append(
            _error(
                "INVALID_TYPE",
                source,
                "questions 必须是数组",
                line=line,
                case_id=case_id,
                field=questions_field,
            )
        )
        return None
    if require_non_empty and not raw:
        errors.append(
            _error(
                "INVALID_VALUE",
                source,
                "expected.questions 不能为空数组",
                line=line,
                case_id=case_id,
                field=questions_field,
            )
        )
        return None

    valid = True
    normalized: list[dict[str, Any]] = []
    seen_nos: set[int] = set()
    for index, item in enumerate(raw):
        item_prefix = f"{questions_field}[{index}]"
        if not isinstance(item, dict):
            errors.append(
                _error(
                    "INVALID_TYPE",
                    source,
                    "题目项必须是对象",
                    line=line,
                    case_id=case_id,
                    field=item_prefix,
                )
            )
            valid = False
            continue
        fields_ok = _check_fields(item, QUESTION_FIELDS, source, line, case_id, item_prefix, errors)

        no = item.get("no")
        no_ok = isinstance(no, int) and not isinstance(no, bool)
        if "no" in item and not no_ok:
            errors.append(
                _error(
                    "INVALID_TYPE",
                    source,
                    "no 必须是整数",
                    line=line,
                    case_id=case_id,
                    field=f"{item_prefix}.no",
                )
            )
        if no_ok:
            if no in seen_nos:
                errors.append(
                    _error(
                        "DUPLICATE_QUESTION_NO",
                        source,
                        "同一 case 内题号重复",
                        line=line,
                        case_id=case_id,
                        field=f"{item_prefix}.no",
                    )
                )
                no_ok = False
            else:
                seen_nos.add(no)

        stem_text = item.get("stem_text")
        stem_ok = isinstance(stem_text, str)
        if "stem_text" in item and not stem_ok:
            errors.append(
                _error(
                    "INVALID_TYPE",
                    source,
                    "stem_text 必须是字符串",
                    line=line,
                    case_id=case_id,
                    field=f"{item_prefix}.stem_text",
                )
            )

        latex = item.get("latex")
        latex_ok = isinstance(latex, list) and all(isinstance(part, str) for part in latex)
        if "latex" in item and not latex_ok:
            errors.append(
                _error(
                    "INVALID_TYPE",
                    source,
                    "latex 必须是字符串数组",
                    line=line,
                    case_id=case_id,
                    field=f"{item_prefix}.latex",
                )
            )

        answer = item.get("answer")
        answer_ok = isinstance(answer, str)
        if "answer" in item and not answer_ok:
            errors.append(
                _error(
                    "INVALID_TYPE",
                    source,
                    "answer 必须是字符串",
                    line=line,
                    case_id=case_id,
                    field=f"{item_prefix}.answer",
                )
            )

        if fields_ok and no_ok and stem_ok and latex_ok and answer_ok:
            normalized.append(
                {
                    "no": no,
                    "stem_text": stem_text,
                    "latex": list(latex),
                    "answer": answer,
                }
            )
        else:
            valid = False
    return normalized if valid else None


def _validate_result(
    raw: Any,
    *,
    source: str,
    line: int,
    case_id: str | None,
    prefix: str,
    require_questions: bool,
    errors: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        errors.append(
            _error(
                "INVALID_TYPE",
                source,
                f"{prefix} 必须是对象",
                line=line,
                case_id=case_id,
                field=prefix,
            )
        )
        return None
    fields_ok = _check_fields(raw, RESULT_FIELDS, source, line, case_id, prefix, errors)

    questions: list[dict[str, Any]] | None = None
    if "questions" in raw:
        questions = _validate_questions(
            raw["questions"],
            source=source,
            line=line,
            case_id=case_id,
            prefix=prefix,
            require_non_empty=require_questions,
            errors=errors,
        )

    handwriting = raw.get("handwriting")
    handwriting_ok = isinstance(handwriting, list) and all(
        isinstance(item, str) for item in handwriting
    )
    if "handwriting" in raw and not handwriting_ok:
        errors.append(
            _error(
                "INVALID_TYPE",
                source,
                "handwriting 必须是字符串数组",
                line=line,
                case_id=case_id,
                field=f"{prefix}.handwriting",
            )
        )

    erased = raw.get("erased")
    erased_ok = isinstance(erased, bool)
    if "erased" in raw and not erased_ok:
        errors.append(
            _error(
                "INVALID_TYPE",
                source,
                "erased 必须是布尔值",
                line=line,
                case_id=case_id,
                field=f"{prefix}.erased",
            )
        )

    if fields_ok and questions is not None and handwriting_ok and erased_ok:
        return {"questions": questions, "handwriting": list(handwriting), "erased": erased}
    return None


def _validate_golden_row(
    obj: dict[str, Any], line: int
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    raw_id = obj.get("id")
    case_id = raw_id if isinstance(raw_id, str) and raw_id else None
    fields_ok = _check_fields(obj, GOLDEN_ROW_FIELDS, "golden", line, case_id, "", errors)

    if "id" in obj and case_id is None:
        errors.append(
            _error("INVALID_TYPE", "golden", "id 必须是非空字符串", line=line, field="id")
        )
    page_ref = obj.get("page_ref")
    page_ref_ok = isinstance(page_ref, str) and bool(page_ref)
    if "page_ref" in obj and not page_ref_ok:
        errors.append(
            _error(
                "INVALID_TYPE",
                "golden",
                "page_ref 必须是非空字符串",
                line=line,
                case_id=case_id,
                field="page_ref",
            )
        )

    expected: dict[str, Any] | None = None
    if "expected" in obj:
        expected = _validate_result(
            obj["expected"],
            source="golden",
            line=line,
            case_id=case_id,
            prefix="expected",
            require_questions=True,
            errors=errors,
        )

    if fields_ok and case_id is not None and page_ref_ok and expected is not None:
        return {"id": case_id, "page_ref": page_ref, "expected": expected}, errors
    return None, errors


def _validate_prediction_row(
    obj: dict[str, Any], line: int
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    raw_id = obj.get("id")
    case_id = raw_id if isinstance(raw_id, str) and raw_id else None
    fields_ok = _check_fields(obj, PREDICTION_ROW_FIELDS, "predictions", line, case_id, "", errors)

    if "id" in obj and case_id is None:
        errors.append(
            _error("INVALID_TYPE", "predictions", "id 必须是非空字符串", line=line, field="id")
        )
    for key in ("elapsed_ms", "tokens"):
        if key in obj and not _is_valid_number(obj[key]):
            errors.append(
                _error(
                    "INVALID_TYPE",
                    "predictions",
                    f"{key} 必须是非负有限数值",
                    line=line,
                    case_id=case_id,
                    field=key,
                )
            )

    predicted: dict[str, Any] | None = None
    if "predicted" in obj:
        predicted = _validate_result(
            obj["predicted"],
            source="predictions",
            line=line,
            case_id=case_id,
            prefix="predicted",
            require_questions=False,
            errors=errors,
        )

    if (
        fields_ok
        and case_id is not None
        and _is_valid_number(obj.get("elapsed_ms"))
        and _is_valid_number(obj.get("tokens"))
        and predicted is not None
    ):
        return {
            "id": case_id,
            "elapsed_ms": obj["elapsed_ms"],
            "tokens": obj["tokens"],
            "predicted": predicted,
        }, errors
    return None, errors


def evaluate_case(
    expected: dict[str, Any],
    predicted: dict[str, Any],
    *,
    elapsed_ms: int | float = 0,
    tokens: int | float = 0,
) -> dict[str, Any]:
    """对单个 case 计算 8 项指标与差异字段（只含题号、指标、字段名，不含原文）。"""
    gold_questions = expected["questions"]
    pred_questions = predicted["questions"]
    expected_n = len(gold_questions)
    gold_by_no = {question["no"]: question for question in gold_questions}
    pred_by_no = {question["no"]: question for question in pred_questions}
    gold_nos = [question["no"] for question in gold_questions]
    pred_nos = [question["no"] for question in pred_questions]
    missing_nos = [no for no in gold_nos if no not in pred_by_no]
    unexpected_nos = [no for no in pred_nos if no not in gold_by_no]
    matched_nos = [no for no in gold_nos if no in pred_by_no]

    similarities: list[float] = []
    stem_hits = 0
    latex_hits = 0
    answer_hits = 0
    question_diffs: list[dict[str, Any]] = []
    for no in gold_nos:
        pred_q = pred_by_no.get(no)
        if pred_q is None:
            continue
        gold_q = gold_by_no[no]
        gold_stem = normalize_text(gold_q["stem_text"])
        pred_stem = normalize_text(pred_q["stem_text"])
        similarity = difflib.SequenceMatcher(None, gold_stem, pred_stem, autojunk=False).ratio()
        similarities.append(similarity)

        stem_ok = gold_stem == pred_stem
        latex_ok = _normalize_latex_list(gold_q["latex"]) == _normalize_latex_list(pred_q["latex"])
        answer_ok = normalize_text(gold_q["answer"]) == normalize_text(pred_q["answer"])
        stem_hits += int(stem_ok)
        latex_hits += int(latex_ok)
        answer_hits += int(answer_ok)

        mismatched: list[str] = []
        if not stem_ok:
            mismatched.append("stem_text")
        if not latex_ok:
            mismatched.append("latex")
        if not answer_ok:
            mismatched.append("answer")
        question_diffs.append(
            {
                "no": no,
                "stem_similarity": _round(similarity),
                "stem_exact": stem_ok,
                "latex_exact": latex_ok,
                "answer_exact": answer_ok,
                "mismatched_fields": mismatched,
            }
        )

    stem_similarity = sum(similarities) / len(similarities) if similarities else 0.0
    handwriting_ok = _normalize_text_list(expected["handwriting"]) == _normalize_text_list(
        predicted["handwriting"]
    )
    erased_ok = expected["erased"] == predicted["erased"]

    raw_metrics = {
        "cut_count_exact": 1.0 if len(pred_questions) == expected_n else 0.0,
        "cut_match": len(matched_nos) / expected_n if expected_n else 0.0,
        "stem_similarity": stem_similarity,
        "stem_exact": stem_hits / expected_n if expected_n else 0.0,
        "latex_exact": latex_hits / expected_n if expected_n else 0.0,
        "answer_exact": answer_hits / expected_n if expected_n else 0.0,
        "handwriting_exact": 1.0 if handwriting_ok else 0.0,
        "erased_exact": 1.0 if erased_ok else 0.0,
    }
    metrics = {key: _round(raw_metrics[key]) for key in METRIC_KEYS}

    case_mismatch: list[str] = []
    if missing_nos or unexpected_nos or any(q["mismatched_fields"] for q in question_diffs):
        case_mismatch.append("questions")
    if not handwriting_ok:
        case_mismatch.append("handwriting")
    if not erased_ok:
        case_mismatch.append("erased")

    return {
        **metrics,
        "expected_question_count": expected_n,
        "predicted_question_count": len(pred_questions),
        "matched_question_count": len(matched_nos),
        "elapsed_ms": elapsed_ms,
        "tokens": tokens,
        "diffs": {
            "missing_question_nos": missing_nos,
            "unexpected_question_nos": unexpected_nos,
            "questions": question_diffs,
            "handwriting_exact": handwriting_ok,
            "erased_exact": erased_ok,
            "mismatched_fields": case_mismatch,
        },
    }


def _normalize_thresholds(
    min_stem: float, min_latex: float, min_answer: float
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    thresholds: dict[str, float] = {}
    errors: list[dict[str, Any]] = []
    for key, value in (
        ("min_stem", min_stem),
        ("min_latex", min_latex),
        ("min_answer", min_answer),
    ):
        if _is_valid_threshold(value):
            thresholds[key] = float(value)
        else:
            thresholds[key] = DEFAULT_THRESHOLDS[key]
            errors.append(
                _error(
                    "INVALID_ARGUMENT",
                    "cli",
                    f"{key} 必须是 0 到 1 之间的数值",
                    field=key,
                )
            )
    return thresholds, errors


def _blank_report(thresholds: dict[str, float], errors: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "ok": False,
        "passed": False,
        "counts": {"golden_cases": 0, "matched_predictions": 0, "evaluated_cases": 0},
        "overall": {key: 0.0 for key in METRIC_KEYS},
        "per_case": {},
        "latency_ms": {"total": 0.0, "avg": 0.0, "count": 0},
        "tokens": {"total": 0.0, "avg": 0.0, "count": 0},
        "thresholds": thresholds,
        "errors": errors,
    }


def _collect_golden(
    golden_rows: list[tuple[int, dict[str, Any]]], errors: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], list[str], set[str]]:
    golden_cases: dict[str, dict[str, Any]] = {}
    golden_order: list[str] = []
    invalid_golden_ids: set[str] = set()
    for line_no, obj in golden_rows:
        raw_id = obj.get("id")
        candidate_id = raw_id if isinstance(raw_id, str) and raw_id else None
        case, row_errors = _validate_golden_row(obj, line_no)
        errors.extend(row_errors)
        if case is None:
            if candidate_id is not None:
                invalid_golden_ids.add(candidate_id)
            continue
        case_id = case["id"]
        if case_id in golden_cases or case_id in invalid_golden_ids:
            errors.append(
                _error(
                    "DUPLICATE_ID",
                    "golden",
                    "黄金样例 id 重复",
                    line=line_no,
                    case_id=case_id,
                    field="id",
                )
            )
            continue
        golden_cases[case_id] = case
        golden_order.append(case_id)
    if not golden_cases and not errors:
        errors.append(_error("NO_CASES", "golden", "黄金样例为空"))
    return golden_cases, golden_order, invalid_golden_ids


def _evaluate_loaded(
    golden_rows: list[tuple[int, dict[str, Any]]],
    prediction_rows: list[tuple[int, dict[str, Any]]],
    errors: list[dict[str, Any]],
    thresholds: dict[str, float],
) -> dict[str, Any]:
    golden_cases, golden_order, invalid_golden_ids = _collect_golden(golden_rows, errors)

    predictions: dict[str, dict[str, Any]] = {}
    seen_prediction_ids: set[str] = set()
    invalid_prediction_ids: set[str] = set()
    for line_no, obj in prediction_rows:
        raw_id = obj.get("id")
        candidate_id = raw_id if isinstance(raw_id, str) and raw_id else None
        pred, row_errors = _validate_prediction_row(obj, line_no)
        errors.extend(row_errors)
        if pred is None:
            if candidate_id is not None and candidate_id not in seen_prediction_ids:
                invalid_prediction_ids.add(candidate_id)
            continue
        pred_id = pred["id"]
        if pred_id in seen_prediction_ids:
            errors.append(
                _error(
                    "DUPLICATE_ID",
                    "predictions",
                    "预测 id 重复",
                    line=line_no,
                    case_id=pred_id,
                    field="id",
                )
            )
            continue
        seen_prediction_ids.add(pred_id)
        if pred_id not in golden_cases:
            if pred_id not in invalid_golden_ids:
                errors.append(
                    _error(
                        "UNEXPECTED_PREDICTION",
                        "predictions",
                        "预测 id 不在黄金样例中",
                        line=line_no,
                        case_id=pred_id,
                        field="id",
                    )
                )
            continue
        predictions[pred_id] = pred

    per_case: dict[str, Any] = {}
    evaluated_ids: list[str] = []
    for case_id in golden_order:
        pred = predictions.get(case_id)
        if pred is None:
            if case_id in invalid_prediction_ids:
                per_case[case_id] = {"error": {"code": "INVALID_PREDICTION"}}
            else:
                errors.append(
                    _error(
                        "MISSING_PREDICTION",
                        "predictions",
                        "缺少该 id 的预测",
                        line=None,
                        case_id=case_id,
                        field="id",
                    )
                )
                per_case[case_id] = {"error": {"code": "MISSING_PREDICTION"}}
            continue
        per_case[case_id] = evaluate_case(
            golden_cases[case_id]["expected"],
            pred["predicted"],
            elapsed_ms=pred["elapsed_ms"],
            tokens=pred["tokens"],
        )
        evaluated_ids.append(case_id)

    count = len(evaluated_ids)
    overall = {
        key: _round(sum(per_case[cid][key] for cid in evaluated_ids) / count) if count else 0.0
        for key in METRIC_KEYS
    }
    total_latency = sum(predictions[cid]["elapsed_ms"] for cid in evaluated_ids)
    total_tokens = sum(predictions[cid]["tokens"] for cid in evaluated_ids)
    latency_ms = {
        "total": _round(total_latency),
        "avg": _round(total_latency / count) if count else 0.0,
        "count": count,
    }
    tokens = {
        "total": _round(total_tokens),
        "avg": _round(total_tokens / count) if count else 0.0,
        "count": count,
    }
    ok = not errors and count > 0
    passed = bool(
        ok
        and overall["stem_similarity"] >= thresholds["min_stem"]
        and overall["latex_exact"] >= thresholds["min_latex"]
        and overall["answer_exact"] >= thresholds["min_answer"]
    )
    return {
        "ok": ok,
        "passed": passed,
        "counts": {
            "golden_cases": len(golden_order),
            "matched_predictions": len(predictions),
            "evaluated_cases": count,
        },
        "overall": overall,
        "per_case": per_case,
        "latency_ms": latency_ms,
        "tokens": tokens,
        "thresholds": thresholds,
        "errors": errors,
    }


def evaluate(
    golden_dir: str | Path,
    predictions_path: str | Path,
    *,
    min_stem: float = 0.95,
    min_latex: float = 0.9,
    min_answer: float = 0.9,
) -> dict[str, Any]:
    """读取黄金样例与预测文件并返回评测报告字典（不抛业务异常）。"""
    thresholds, errors = _normalize_thresholds(min_stem, min_latex, min_answer)
    golden_rows, golden_load_errors = _load_jsonl(Path(golden_dir) / GOLDEN_FILENAME, "golden")
    errors.extend(golden_load_errors)
    prediction_rows, prediction_load_errors = _load_jsonl(Path(predictions_path), "predictions")
    errors.extend(prediction_load_errors)
    return _evaluate_loaded(golden_rows, prediction_rows, errors, thresholds)


def run_self_check(
    golden_dir: str | Path,
    *,
    min_stem: float = 0.95,
    min_latex: float = 0.9,
    min_answer: float = 0.9,
) -> dict[str, Any]:
    """用黄金样例生成 mock 预测并自评；要求全部指标 1.0 且 passed 为 true。"""
    thresholds, threshold_errors = _normalize_thresholds(min_stem, min_latex, min_answer)
    golden_rows, load_errors = _load_jsonl(Path(golden_dir) / GOLDEN_FILENAME, "golden")
    probe_errors: list[dict[str, Any]] = []
    golden_cases, golden_order, _invalid_ids = _collect_golden(golden_rows, probe_errors)

    prediction_rows: list[tuple[int, dict[str, Any]]] = []
    for index, case_id in enumerate(golden_order, start=1):
        mock_prediction = {
            "id": case_id,
            "elapsed_ms": 0,
            "tokens": 0,
            "predicted": copy.deepcopy(golden_cases[case_id]["expected"]),
        }
        prediction_rows.append((index, mock_prediction))

    report = _evaluate_loaded(golden_rows, prediction_rows, list(load_errors), thresholds)
    report["errors"] = [*threshold_errors, *report["errors"]]
    report["ok"] = bool(report["ok"] and not threshold_errors)
    all_metrics_one = all(report["overall"][key] == 1.0 for key in METRIC_KEYS)
    self_ok = bool(
        report["ok"]
        and report["passed"]
        and all_metrics_one
        and report["counts"]["golden_cases"] > 0
        and report["counts"]["evaluated_cases"] == report["counts"]["golden_cases"]
    )
    if not self_ok:
        report["errors"].append(_error("SELF_CHECK_FAILED", "self_check", "自检未达到满分"))
        report["ok"] = False
        report["passed"] = False
    report["self_check"] = {"passed": self_ok, "all_metrics_one": all_metrics_one}
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = _JsonArgumentParser(description="P1 录入识别评测骨架（纯标准库；不回显原文）")
    parser.add_argument("--golden", required=True, help="黄金样例目录（读取其中的 cases.jsonl）")
    parser.add_argument("--predictions", help="预测 JSONL 文件；--self-check 时可省略")
    parser.add_argument("--out", help="可选：把 JSON 报告写入该文件（UTF-8）")
    parser.add_argument("--min-stem", type=float, default=0.95, help="题干相似度阈值（默认 0.95）")
    parser.add_argument(
        "--min-latex", type=float, default=0.9, help="LaTeX 完全一致率阈值（默认 0.9）"
    )
    parser.add_argument(
        "--min-answer", type=float, default=0.9, help="答案完全一致率阈值（默认 0.9）"
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="用黄金样例生成 mock 预测自检，要求满分（忽略 --predictions）",
    )
    return parser


def _write_out(report: dict[str, Any], out_path: str | None) -> dict[str, Any]:
    if out_path is None:
        return report
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    try:
        Path(out_path).write_text(text, encoding="utf-8", newline="\n")
    except OSError:
        updated = copy.deepcopy(report)
        updated["errors"].append(
            _error("FILE_WRITE_FAILED", "cli", "报告文件无法写入", field="out")
        )
        updated["ok"] = False
        updated["passed"] = False
        return updated
    return report


def _emit(report: dict[str, Any]) -> None:
    """stdout 输出纯 ASCII JSON（避免 Windows 管道编码差异；解析后与 --out 等价）。"""
    sys.stdout.write(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except _CliUsageError:
        report = _blank_report(
            dict(DEFAULT_THRESHOLDS),
            [_error("INVALID_ARGUMENT", "cli", "命令行参数无效")],
        )
        _emit(report)
        return EXIT_FAILURE

    thresholds, threshold_errors = _normalize_thresholds(
        args.min_stem, args.min_latex, args.min_answer
    )
    if threshold_errors:
        _emit(_blank_report(thresholds, threshold_errors))
        return EXIT_FAILURE

    if args.self_check:
        report = run_self_check(
            args.golden,
            min_stem=args.min_stem,
            min_latex=args.min_latex,
            min_answer=args.min_answer,
        )
    elif not args.predictions:
        report = _blank_report(
            thresholds,
            [
                _error(
                    "MISSING_ARGUMENT",
                    "cli",
                    "未提供 --predictions（或改用 --self-check）",
                    field="predictions",
                )
            ],
        )
    else:
        report = evaluate(
            args.golden,
            args.predictions,
            min_stem=args.min_stem,
            min_latex=args.min_latex,
            min_answer=args.min_answer,
        )

    report = _write_out(report, args.out)
    _emit(report)
    return EXIT_SUCCESS if report["passed"] else EXIT_FAILURE


if __name__ == "__main__":
    raise SystemExit(main())
