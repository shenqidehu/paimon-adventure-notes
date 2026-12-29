"""TASK-S1-W3-01-C：P1 评测脚本与黄金样例骨架测试。

只读 ``shared/samples/eval-p1/`` 自建样例；所有临时输入/输出写入 ``tmp_path``，
不读取 ``server/data/``、``corpus/``、``tools/data_prep/`` 或仓库外资料。

覆盖：黄金样例结构（自建、选择/解答/公式/手写占位）；mock 满分；imperfect 各项下降且
passed=false；缺预测/多预测/重复 id/坏 JSON/坏格式/重复题号明确报错；报告不回显题干、
答案、LaTeX、手写、page_ref 原文；CLI 退出码、stdout JSON、--out 文件、--self-check
与阈值；文本/LaTeX 归一化口径；按 no 对齐与空预测边界。
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "tools" / "eval_p1.py"
SAMPLE_DIR = REPO_ROOT / "shared" / "samples" / "eval-p1"
CASES_PATH = SAMPLE_DIR / "cases.jsonl"
MOCK_PATH = SAMPLE_DIR / "predictions-mock.jsonl"
IMPERFECT_PATH = SAMPLE_DIR / "predictions-imperfect.jsonl"
CASE_IDS = ("case-001", "case-002", "case-003")


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("eval_p1_tool", TOOL_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eval_p1: ModuleType = _load_tool()


def _load_rows(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _write_rows(path: Path, rows: list[dict[str, Any]], *, bom: bool = False) -> None:
    text = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n"
    encoding = "utf-8-sig" if bom else "utf-8"
    path.write_text(text, encoding=encoding, newline="\n")


def _write_raw(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def _copy_samples(tmp_path: Path) -> tuple[Path, Path, Path]:
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir(parents=True)
    shutil.copyfile(CASES_PATH, golden_dir / "cases.jsonl")
    mock_path = tmp_path / "mock.jsonl"
    imperfect_path = tmp_path / "imperfect.jsonl"
    shutil.copyfile(MOCK_PATH, mock_path)
    shutil.copyfile(IMPERFECT_PATH, imperfect_path)
    return golden_dir, mock_path, imperfect_path


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL_PATH), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _source_texts(cases: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for case in cases:
        values.append(case["page_ref"])
        expected = case["expected"]
        values.extend(expected["handwriting"])
        for question in expected["questions"]:
            values.extend([question["stem_text"], question["answer"], *question["latex"]])
    return values


def _assert_no_source_text(report_text: str, cases: list[dict[str, Any]]) -> None:
    for value in _source_texts(cases):
        if not value:
            continue
        # 无论报告是 UTF-8 原文还是 ASCII 转义，原文都不能以字符串值出现。
        assert json.dumps(value, ensure_ascii=False) not in report_text
        assert json.dumps(value, ensure_ascii=True) not in report_text
        if len(value) >= 4:
            assert value not in report_text


def _find_error(
    report: dict[str, Any],
    code: str,
    *,
    source: str | None = None,
    case_id: str | None = None,
    field: str | None = None,
    line: int | None = None,
) -> dict[str, Any]:
    matches = [error for error in report["errors"] if error["code"] == code]
    if source is not None:
        matches = [error for error in matches if error["source"] == source]
    if case_id is not None:
        matches = [error for error in matches if error["id"] == case_id]
    if field is not None:
        matches = [error for error in matches if error["field"] == field]
    if line is not None:
        matches = [error for error in matches if error["line"] == line]
    assert matches, report["errors"]
    return matches[0]


def _single_metric_dict(per_case: dict[str, Any]) -> dict[str, float]:
    return {key: per_case[key] for key in eval_p1.METRIC_KEYS}


# ---------------------------------------------------------------------------
# 样例契约
# ---------------------------------------------------------------------------


def test_samples_cover_required_shapes() -> None:
    cases = _load_rows(CASES_PATH)
    assert len(cases) >= 3
    assert [case["id"] for case in cases] == list(CASE_IDS)
    assert [len(case["expected"]["questions"]) for case in cases] == [2, 1, 2]
    for case in cases:
        assert set(case) == {"id", "page_ref", "expected"}
        assert "自建样例" in case["page_ref"]
        assert "无真实图像" in case["page_ref"]
        expected = case["expected"]
        assert set(expected) == {"questions", "handwriting", "erased"}
        assert isinstance(expected["erased"], bool)
        assert isinstance(expected["handwriting"], list)
        assert all(isinstance(item, str) for item in expected["handwriting"])
        nos = [question["no"] for question in expected["questions"]]
        assert len(nos) == len(set(nos))
        for question in expected["questions"]:
            assert set(question) == {"no", "stem_text", "latex", "answer"}
            assert isinstance(question["no"], int) and not isinstance(question["no"], bool)
            assert "自建样例" in question["stem_text"]
            assert isinstance(question["latex"], list)
            assert all(isinstance(item, str) for item in question["latex"])
            assert isinstance(question["answer"], str) and question["answer"]

    all_questions = [q for case in cases for q in case["expected"]["questions"]]
    assert any(question["latex"] for question in all_questions)
    assert any(not question["latex"] for question in all_questions)
    assert any(case["expected"]["handwriting"] for case in cases)
    assert any(not case["expected"]["handwriting"] for case in cases)
    assert {case["expected"]["erased"] for case in cases} == {True, False}
    # 覆盖选择题（A/B/C/D 选项）与解答题。
    assert any("A." in q["stem_text"] and "D." in q["stem_text"] for q in all_questions)
    assert any("求" in q["stem_text"] for q in all_questions)
    # 全部题干/答案/手写均为自编短题文本，不出现图片路径或真实资料标识。
    for case in cases:
        assert set(case["expected"]).isdisjoint({"image", "image_path", "source_file"})

    mock_rows = _load_rows(MOCK_PATH)
    assert [row["id"] for row in mock_rows] == [case["id"] for case in cases]
    assert all(
        row["predicted"] == case["expected"] for row, case in zip(mock_rows, cases, strict=True)
    )
    assert [row["elapsed_ms"] for row in mock_rows] == [1234, 2345, 1500]
    assert [row["tokens"] for row in mock_rows] == [567, 890, 640]


def test_imperfect_sample_has_intended_differences() -> None:
    cases = {case["id"]: case for case in _load_rows(CASES_PATH)}
    rows = {row["id"]: row for row in _load_rows(IMPERFECT_PATH)}
    assert set(rows) == set(cases)
    p1 = rows["case-001"]["predicted"]
    g1 = cases["case-001"]["expected"]
    assert p1["questions"][0]["latex"] != g1["questions"][0]["latex"]
    assert p1["questions"][1]["stem_text"] != g1["questions"][1]["stem_text"]
    assert p1["questions"][1]["answer"] != g1["questions"][1]["answer"]
    assert p1["erased"] is not g1["erased"]
    assert p1["questions"][0]["stem_text"] == g1["questions"][0]["stem_text"]
    assert p1["questions"][0]["answer"] == g1["questions"][0]["answer"]

    p2 = rows["case-002"]["predicted"]
    g2 = cases["case-002"]["expected"]
    assert p2["questions"] == g2["questions"]
    assert p2["handwriting"] != g2["handwriting"]
    assert p2["erased"] == g2["erased"]

    p3 = rows["case-003"]["predicted"]
    g3 = cases["case-003"]["expected"]
    assert len(g3["questions"]) == 2
    assert len(p3["questions"]) == 1
    assert p3["questions"][0] == g3["questions"][0]
    assert p3["handwriting"] == g3["handwriting"]
    assert p3["erased"] == g3["erased"]
    # 整个预测文件只改了预期的地方：id 集合一致，usage 与 mock 不同以便验证统计口径。
    assert rows["case-001"]["elapsed_ms"] == 1300
    assert rows["case-002"]["tokens"] == 900
    assert rows["case-003"]["tokens"] == 650


# ---------------------------------------------------------------------------
# 指标与报告
# ---------------------------------------------------------------------------


def test_mock_predictions_score_full_marks() -> None:
    report = eval_p1.evaluate(SAMPLE_DIR, MOCK_PATH)
    assert report["ok"] is True
    assert report["passed"] is True
    assert report["errors"] == []
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert report["counts"] == {
        "golden_cases": 3,
        "matched_predictions": 3,
        "evaluated_cases": 3,
    }
    assert report["latency_ms"] == {"total": 5079.0, "avg": 1693.0, "count": 3}
    assert report["tokens"] == {"total": 2097.0, "avg": 699.0, "count": 3}
    assert report["thresholds"] == {"min_stem": 0.95, "min_latex": 0.9, "min_answer": 0.9}
    assert list(report["per_case"]) == list(CASE_IDS)
    for case_id in CASE_IDS:
        per_case = report["per_case"][case_id]
        assert _single_metric_dict(per_case) == {key: 1.0 for key in eval_p1.METRIC_KEYS}
        assert per_case["diffs"]["missing_question_nos"] == []
        assert per_case["diffs"]["unexpected_question_nos"] == []
        assert per_case["diffs"]["mismatched_fields"] == []
        assert per_case["diffs"]["handwriting_exact"] is True
        assert per_case["diffs"]["erased_exact"] is True
        assert all(q["mismatched_fields"] == [] for q in per_case["diffs"]["questions"])
        assert all(q["stem_similarity"] == 1.0 for q in per_case["diffs"]["questions"])
    assert report["per_case"]["case-001"]["elapsed_ms"] == 1234
    assert report["per_case"]["case-001"]["tokens"] == 567
    assert report["per_case"]["case-002"]["elapsed_ms"] == 2345
    assert report["per_case"]["case-002"]["tokens"] == 890
    assert report["per_case"]["case-003"]["elapsed_ms"] == 1500
    assert report["per_case"]["case-003"]["tokens"] == 640


def test_imperfect_predictions_lower_metrics_and_fail() -> None:
    report = eval_p1.evaluate(SAMPLE_DIR, IMPERFECT_PATH)
    assert report["ok"] is True
    assert report["passed"] is False
    assert report["errors"] == []
    overall = report["overall"]
    assert set(overall) == set(eval_p1.METRIC_KEYS)
    for key in eval_p1.METRIC_KEYS:
        assert 0.0 <= overall[key] < 1.0, key
    assert overall["cut_count_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert overall["cut_match"] == pytest.approx(5 / 6, abs=1e-6)
    assert overall["stem_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert overall["latex_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert overall["answer_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert overall["handwriting_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert overall["erased_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert 0.95 <= overall["stem_similarity"] < 1.0
    # 失败由 latex_exact / answer_exact 低于 0.9 触发；stem_similarity 仍过 0.95。
    assert overall["latex_exact"] < 0.9
    assert overall["answer_exact"] < 0.9

    case1 = report["per_case"]["case-001"]
    assert _single_metric_dict(case1) == {
        "cut_count_exact": 1.0,
        "cut_match": 1.0,
        "stem_similarity": case1["stem_similarity"],
        "stem_exact": 0.5,
        "latex_exact": 0.5,
        "answer_exact": 0.5,
        "handwriting_exact": 1.0,
        "erased_exact": 0.0,
    }
    assert 0.9 < case1["stem_similarity"] < 1.0
    diffs1 = case1["diffs"]
    assert diffs1["missing_question_nos"] == []
    assert diffs1["unexpected_question_nos"] == []
    assert diffs1["handwriting_exact"] is True
    assert diffs1["erased_exact"] is False
    assert diffs1["mismatched_fields"] == ["questions", "erased"]
    assert diffs1["questions"][0]["no"] == 1
    assert diffs1["questions"][0]["stem_exact"] is True
    assert diffs1["questions"][0]["latex_exact"] is False
    assert diffs1["questions"][0]["answer_exact"] is True
    assert diffs1["questions"][0]["mismatched_fields"] == ["latex"]
    assert diffs1["questions"][1]["no"] == 2
    assert diffs1["questions"][1]["stem_exact"] is False
    assert diffs1["questions"][1]["stem_similarity"] < 1.0
    assert diffs1["questions"][1]["latex_exact"] is True
    assert diffs1["questions"][1]["answer_exact"] is False
    assert diffs1["questions"][1]["mismatched_fields"] == ["stem_text", "answer"]

    case2 = report["per_case"]["case-002"]
    assert case2["cut_count_exact"] == 1.0
    assert case2["cut_match"] == 1.0
    assert case2["stem_exact"] == 1.0
    assert case2["stem_similarity"] == 1.0
    assert case2["latex_exact"] == 1.0
    assert case2["answer_exact"] == 1.0
    assert case2["handwriting_exact"] == 0.0
    assert case2["erased_exact"] == 1.0
    assert case2["diffs"]["questions"][0]["mismatched_fields"] == []
    assert case2["diffs"]["handwriting_exact"] is False
    assert case2["diffs"]["erased_exact"] is True
    assert case2["diffs"]["mismatched_fields"] == ["handwriting"]

    case3 = report["per_case"]["case-003"]
    assert case3["cut_count_exact"] == 0.0
    assert case3["cut_match"] == 0.5
    assert case3["stem_similarity"] == 1.0
    assert case3["stem_exact"] == 0.5
    assert case3["latex_exact"] == 0.5
    assert case3["answer_exact"] == 0.5
    assert case3["handwriting_exact"] == 1.0
    assert case3["erased_exact"] == 1.0
    assert case3["expected_question_count"] == 2
    assert case3["predicted_question_count"] == 1
    assert case3["matched_question_count"] == 1
    assert case3["diffs"]["missing_question_nos"] == [2]
    assert case3["diffs"]["unexpected_question_nos"] == []
    assert [q["no"] for q in case3["diffs"]["questions"]] == [1]
    assert case3["diffs"]["mismatched_fields"] == ["questions"]

    assert report["counts"] == {
        "golden_cases": 3,
        "matched_predictions": 3,
        "evaluated_cases": 3,
    }
    assert report["latency_ms"]["total"] == 5300.0
    assert report["latency_ms"]["avg"] == pytest.approx(1766.666667, abs=1e-6)
    assert report["latency_ms"]["count"] == 3
    assert report["tokens"]["total"] == 2150.0
    assert report["tokens"]["avg"] == pytest.approx(716.666667, abs=1e-6)
    assert report["tokens"]["count"] == 3


def test_report_and_cli_output_never_echo_source_text(tmp_path: Path) -> None:
    cases = _load_rows(CASES_PATH)
    for predictions in (MOCK_PATH, IMPERFECT_PATH):
        report = eval_p1.evaluate(SAMPLE_DIR, predictions)
        report_text = json.dumps(report, ensure_ascii=False)
        _assert_no_source_text(report_text, cases)
        assert "自建样例" not in report_text

    out_path = tmp_path / "report.json"
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(IMPERFECT_PATH),
        "--out",
        str(out_path),
    )
    assert proc.returncode == 1
    assert proc.stdout.isascii()
    _assert_no_source_text(proc.stdout, cases)
    _assert_no_source_text(out_path.read_text(encoding="utf-8"), cases)
    # 报告不含 page_ref 或用户素材路径字段。
    assert "page_ref" not in proc.stdout
    assert "page_ref" not in out_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 缺预测 / 多预测 / 坏 JSON / 坏格式
# ---------------------------------------------------------------------------


def test_missing_prediction_is_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    missing_rows = [row for row in rows if row["id"] != "case-003"]
    missing_path = tmp_path / "missing.jsonl"
    _write_rows(missing_path, missing_rows)

    report = eval_p1.evaluate(golden_dir, missing_path)
    assert report["ok"] is False
    assert report["passed"] is False
    assert len(report["errors"]) == 1
    error = _find_error(
        report,
        "MISSING_PREDICTION",
        source="predictions",
        case_id="case-003",
        field="id",
    )
    assert error["line"] is None
    assert report["per_case"]["case-003"] == {"error": {"code": "MISSING_PREDICTION"}}
    assert report["counts"] == {
        "golden_cases": 3,
        "matched_predictions": 2,
        "evaluated_cases": 2,
    }
    # 仅成功评估的两个 case 参与 overall 与耗时/token 统计。
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert report["latency_ms"] == {"total": 3579.0, "avg": 1789.5, "count": 2}
    assert report["tokens"] == {"total": 1457.0, "avg": 728.5, "count": 2}
    _assert_no_source_text(json.dumps(report, ensure_ascii=False), _load_rows(CASES_PATH))

    proc = _run_cli("--golden", str(golden_dir), "--predictions", str(missing_path))
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["passed"] is False
    _find_error(payload, "MISSING_PREDICTION", case_id="case-003")


def test_empty_predictions_make_all_cases_missing(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    empty_path = tmp_path / "empty.jsonl"
    empty_path.write_text("\n\n", encoding="utf-8", newline="\n")
    report = eval_p1.evaluate(golden_dir, empty_path)
    assert report["ok"] is False
    assert report["passed"] is False
    missing = [e for e in report["errors"] if e["code"] == "MISSING_PREDICTION"]
    assert [e["id"] for e in missing] == list(CASE_IDS)
    assert report["overall"] == {key: 0.0 for key in eval_p1.METRIC_KEYS}
    assert report["latency_ms"] == {"total": 0.0, "avg": 0.0, "count": 0}
    assert report["tokens"] == {"total": 0.0, "avg": 0.0, "count": 0}
    assert report["counts"] == {
        "golden_cases": 3,
        "matched_predictions": 0,
        "evaluated_cases": 0,
    }
    assert all(report["per_case"][cid]["error"]["code"] == "MISSING_PREDICTION" for cid in CASE_IDS)


def test_unexpected_prediction_id_is_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    extra = {
        "id": "case-999",
        "elapsed_ms": 10,
        "tokens": 20,
        "predicted": rows[0]["predicted"],
    }
    extra_path = tmp_path / "extra.jsonl"
    _write_rows(extra_path, [*rows, extra])

    report = eval_p1.evaluate(golden_dir, extra_path)
    assert report["ok"] is False
    assert report["passed"] is False
    error = _find_error(
        report,
        "UNEXPECTED_PREDICTION",
        source="predictions",
        case_id="case-999",
        field="id",
        line=4,
    )
    assert error["line"] == 4
    assert report["counts"] == {
        "golden_cases": 3,
        "matched_predictions": 3,
        "evaluated_cases": 3,
    }
    assert "case-999" not in report["per_case"]
    # 多出的预测行不参与指标与耗时/token 统计。
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert report["latency_ms"] == {"total": 5079.0, "avg": 1693.0, "count": 3}
    assert report["tokens"] == {"total": 2097.0, "avg": 699.0, "count": 3}
    proc = _run_cli("--golden", str(golden_dir), "--predictions", str(extra_path))
    assert proc.returncode == 1
    _find_error(json.loads(proc.stdout), "UNEXPECTED_PREDICTION", case_id="case-999")


def test_duplicate_prediction_id_is_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    duplicate_path = tmp_path / "duplicate.jsonl"
    _write_rows(duplicate_path, [*rows, rows[0]])
    report = eval_p1.evaluate(golden_dir, duplicate_path)
    assert report["ok"] is False
    assert report["passed"] is False
    error = _find_error(
        report,
        "DUPLICATE_ID",
        source="predictions",
        case_id="case-001",
        field="id",
        line=4,
    )
    assert error["line"] == 4
    assert report["counts"]["evaluated_cases"] == 3
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert report["latency_ms"]["total"] == 5079.0


def test_bad_json_lines_are_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    # 预测文件第 2 行坏 JSON：整行无法解析，不输出该行任何内容。
    rows = _load_rows(MOCK_PATH)
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    lines[1] = '{"id": "case-002", "elapsed_ms": 1, "tokens": 2, "predicted": {"questions": ['
    bad_pred_path = tmp_path / "bad-json.jsonl"
    _write_raw(bad_pred_path, "\n".join(lines) + "\n")
    report = eval_p1.evaluate(golden_dir, bad_pred_path)
    assert report["ok"] is False
    assert report["passed"] is False
    error = _find_error(report, "INVALID_JSON", source="predictions", line=2)
    assert error["id"] is None
    assert error["field"] is None
    # 坏行无法解析，错误对象不携带 id；per_case 里只以错误码占位，不含原文。
    assert report["per_case"]["case-002"] == {"error": {"code": "MISSING_PREDICTION"}}
    assert report["counts"]["evaluated_cases"] == 2
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    proc = _run_cli("--golden", str(golden_dir), "--predictions", str(bad_pred_path))
    assert proc.returncode == 1
    _find_error(json.loads(proc.stdout), "INVALID_JSON", line=2)

    # 黄金样例坏 JSON：source=golden，且不阻断其余有效 case。
    golden_dir2, _, _ = _copy_samples(tmp_path / "second")
    bad_golden_path = golden_dir2 / "cases.jsonl"
    golden_lines = [json.dumps(case, ensure_ascii=False) for case in _load_rows(CASES_PATH)]
    golden_lines.insert(1, "{broken-json")
    _write_raw(bad_golden_path, "\n".join(golden_lines) + "\n")
    report2 = eval_p1.evaluate(golden_dir2, MOCK_PATH)
    assert report2["ok"] is False
    assert report2["passed"] is False
    golden_error = _find_error(report2, "INVALID_JSON", source="golden", line=2)
    assert golden_error["id"] is None
    assert report2["counts"]["golden_cases"] == 3
    assert report2["counts"]["evaluated_cases"] == 3
    assert report2["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}


def test_non_finite_and_non_object_json_are_rejected(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    # NaN 不是合法 JSON 数值：parse_constant 拒绝。
    raw = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    raw = raw.replace('"elapsed_ms": 1234', '"elapsed_ms": NaN', 1)
    nan_path = tmp_path / "nan.jsonl"
    _write_raw(nan_path, raw + "\n")
    report = eval_p1.evaluate(golden_dir, nan_path)
    assert report["ok"] is False
    _find_error(report, "INVALID_JSON", source="predictions", line=1)
    assert report["per_case"]["case-001"] == {"error": {"code": "MISSING_PREDICTION"}}

    array_path = tmp_path / "array.jsonl"
    _write_raw(array_path, "[1, 2, 3]\n")
    report2 = eval_p1.evaluate(golden_dir, array_path)
    assert report2["ok"] is False
    error = _find_error(report2, "INVALID_FORMAT", source="predictions", line=1)
    assert error["id"] is None
    assert report2["counts"]["evaluated_cases"] == 0

    # 空行与 BOM 被容忍。
    bom_path = tmp_path / "bom.jsonl"
    text = "\n" + "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n\n"
    bom_path.write_text(text, encoding="utf-8-sig", newline="\n")
    report3 = eval_p1.evaluate(golden_dir, bom_path)
    assert report3["ok"] is True
    assert report3["passed"] is True
    assert report3["errors"] == []
    assert report3["counts"]["evaluated_cases"] == 3


def test_prediction_schema_errors_are_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)

    def run_bad(mutator: Any, name: str) -> dict[str, Any]:
        rows = _load_rows(MOCK_PATH)
        mutator(rows)
        path = tmp_path / f"{name}.jsonl"
        _write_rows(path, rows)
        return eval_p1.evaluate(golden_dir, path)

    def negative_elapsed(rows: list[dict[str, Any]]) -> None:
        rows[1]["elapsed_ms"] = -1

    report = run_bad(negative_elapsed, "negative-elapsed")
    assert report["ok"] is False and report["passed"] is False
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-002",
        field="elapsed_ms",
        line=2,
    )
    assert report["per_case"]["case-002"] == {"error": {"code": "INVALID_PREDICTION"}}
    assert report["counts"]["evaluated_cases"] == 2
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}

    def bool_tokens(rows: list[dict[str, Any]]) -> None:
        rows[0]["tokens"] = True

    report = run_bad(bool_tokens, "bool-tokens")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-001",
        field="tokens",
        line=1,
    )

    def string_elapsed(rows: list[dict[str, Any]]) -> None:
        rows[0]["elapsed_ms"] = "12"

    report = run_bad(string_elapsed, "string-elapsed")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-001",
        field="elapsed_ms",
    )

    def erased_not_bool(rows: list[dict[str, Any]]) -> None:
        rows[0]["predicted"]["erased"] = 1

    report = run_bad(erased_not_bool, "erased-int")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-001",
        field="predicted.erased",
    )

    def latex_not_list(rows: list[dict[str, Any]]) -> None:
        rows[0]["predicted"]["questions"][0]["latex"] = "v = a t"

    report = run_bad(latex_not_list, "latex-string")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-001",
        field="predicted.questions[0].latex",
    )

    def latex_item_not_string(rows: list[dict[str, Any]]) -> None:
        rows[0]["predicted"]["questions"][0]["latex"] = ["v = a t", 3]

    report = run_bad(latex_item_not_string, "latex-item-int")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-001",
        field="predicted.questions[0].latex",
    )

    def no_not_int(rows: list[dict[str, Any]]) -> None:
        rows[0]["predicted"]["questions"][0]["no"] = 1.0

    report = run_bad(no_not_int, "no-float")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-001",
        field="predicted.questions[0].no",
    )

    def missing_stem(rows: list[dict[str, Any]]) -> None:
        del rows[0]["predicted"]["questions"][0]["stem_text"]

    report = run_bad(missing_stem, "missing-stem")
    _find_error(
        report,
        "MISSING_FIELD",
        source="predictions",
        case_id="case-001",
        field="predicted.questions[0].stem_text",
    )

    def missing_handwriting(rows: list[dict[str, Any]]) -> None:
        del rows[0]["predicted"]["handwriting"]

    report = run_bad(missing_handwriting, "missing-handwriting")
    _find_error(
        report,
        "MISSING_FIELD",
        source="predictions",
        case_id="case-001",
        field="predicted.handwriting",
    )

    def unknown_field(rows: list[dict[str, Any]]) -> None:
        rows[0]["predicted"]["extra"] = "x"

    report = run_bad(unknown_field, "unknown-field")
    _find_error(
        report,
        "UNKNOWN_FIELD",
        source="predictions",
        case_id="case-001",
        field="predicted.extra",
    )

    def handwriting_not_list(rows: list[dict[str, Any]]) -> None:
        rows[1]["predicted"]["handwriting"] = "手写"

    report = run_bad(handwriting_not_list, "handwriting-string")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-002",
        field="predicted.handwriting",
    )

    def predicted_not_object(rows: list[dict[str, Any]]) -> None:
        rows[2]["predicted"] = []

    report = run_bad(predicted_not_object, "predicted-list")
    _find_error(
        report,
        "INVALID_TYPE",
        source="predictions",
        case_id="case-003",
        field="predicted",
    )


def test_duplicate_question_no_is_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    rows[0]["predicted"]["questions"][1]["no"] = 1
    path = tmp_path / "dup-no.jsonl"
    _write_rows(path, rows)
    report = eval_p1.evaluate(golden_dir, path)
    assert report["ok"] is False
    assert report["passed"] is False
    error = _find_error(
        report,
        "DUPLICATE_QUESTION_NO",
        source="predictions",
        case_id="case-001",
        field="predicted.questions[1].no",
    )
    assert error["line"] == 1
    assert report["per_case"]["case-001"] == {"error": {"code": "INVALID_PREDICTION"}}
    assert report["counts"]["evaluated_cases"] == 2


def test_golden_schema_errors_are_reported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    cases = _load_rows(CASES_PATH)

    def evaluate_bad_golden(rows: list[dict[str, Any]], name: str) -> dict[str, Any]:
        _write_rows(golden_dir / "cases.jsonl", rows)
        return eval_p1.evaluate(golden_dir, MOCK_PATH)

    bad = _load_rows(CASES_PATH)
    del bad[0]["page_ref"]
    report = evaluate_bad_golden(bad, "missing-page-ref")
    assert report["ok"] is False
    assert report["passed"] is False
    _find_error(
        report,
        "MISSING_FIELD",
        source="golden",
        case_id="case-001",
        field="page_ref",
        line=1,
    )

    bad = _load_rows(CASES_PATH)
    bad[1]["expected"]["questions"] = []
    report = evaluate_bad_golden(bad, "empty-questions")
    _find_error(
        report,
        "INVALID_VALUE",
        source="golden",
        case_id="case-002",
        field="expected.questions",
        line=2,
    )
    # 无效黄金行不参与评估；其 id 的预测行被忽略而不是再报多预测。
    assert report["counts"]["golden_cases"] == 2
    assert report["counts"]["evaluated_cases"] == 2
    assert "case-002" not in report["per_case"]
    assert not any(e["code"] == "UNEXPECTED_PREDICTION" for e in report["errors"])

    bad = _load_rows(CASES_PATH)
    bad[0]["expected"]["erased"] = "true"
    report = evaluate_bad_golden(bad, "erased-string")
    _find_error(
        report,
        "INVALID_TYPE",
        source="golden",
        case_id="case-001",
        field="expected.erased",
    )

    bad = _load_rows(CASES_PATH)
    bad[0]["expected"]["questions"][0]["answer"] = None
    report = evaluate_bad_golden(bad, "answer-null")
    _find_error(
        report,
        "INVALID_TYPE",
        source="golden",
        case_id="case-001",
        field="expected.questions[0].answer",
    )

    bad = _load_rows(CASES_PATH)
    bad[0]["extra"] = "x"
    report = evaluate_bad_golden(bad, "golden-unknown")
    _find_error(
        report,
        "UNKNOWN_FIELD",
        source="golden",
        case_id="case-001",
        field="extra",
    )

    bad = _load_rows(CASES_PATH)
    bad[0]["id"] = 7
    report = evaluate_bad_golden(bad, "golden-bad-id")
    error = _find_error(report, "INVALID_TYPE", source="golden", field="id")
    assert error["id"] is None

    # 重复的黄金 id。
    bad = [*cases, cases[0]]
    report = evaluate_bad_golden(bad, "golden-dup-id")
    error = _find_error(
        report,
        "DUPLICATE_ID",
        source="golden",
        case_id="case-001",
        field="id",
        line=4,
    )
    assert error["line"] == 4
    assert report["counts"]["golden_cases"] == 3


def test_empty_golden_and_missing_files(tmp_path: Path) -> None:
    golden_dir, mock_path, _ = _copy_samples(tmp_path)
    empty_cases = golden_dir / "cases.jsonl"
    empty_cases.write_text("\n", encoding="utf-8", newline="\n")
    report = eval_p1.evaluate(golden_dir, mock_path)
    assert report["ok"] is False
    assert report["passed"] is False
    _find_error(report, "NO_CASES", source="golden")
    assert report["overall"] == {key: 0.0 for key in eval_p1.METRIC_KEYS}
    assert report["counts"] == {
        "golden_cases": 0,
        "matched_predictions": 0,
        "evaluated_cases": 0,
    }
    # 黄金为空时，预测行的 id 均不在黄金中。
    unexpected = [e for e in report["errors"] if e["code"] == "UNEXPECTED_PREDICTION"]
    assert [e["id"] for e in unexpected] == list(CASE_IDS)

    proc = _run_cli("--golden", str(tmp_path / "no-such-dir"), "--predictions", str(mock_path))
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    _find_error(payload, "FILE_NOT_FOUND", source="golden")
    assert str(tmp_path) not in proc.stdout

    proc = _run_cli("--golden", str(SAMPLE_DIR), "--predictions", str(tmp_path / "missing.jsonl"))
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    _find_error(payload, "FILE_NOT_FOUND", source="predictions")
    assert str(tmp_path) not in proc.stdout


def test_broken_json_does_not_echo_probe_text(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    probe = "探针题干_不应出现在报告中"
    bad_line = '{"id": "case-001", "stem_text": "' + probe + '", "broken": '
    bad_path = tmp_path / "broken.jsonl"
    _write_raw(bad_path, bad_line + "\n")
    report = eval_p1.evaluate(golden_dir, bad_path)
    _find_error(report, "INVALID_JSON", source="predictions", line=1)
    text = json.dumps(report, ensure_ascii=False)
    assert probe not in text
    assert json.dumps(probe, ensure_ascii=False) not in text
    assert json.dumps(probe, ensure_ascii=True) not in text
    proc = _run_cli("--golden", str(golden_dir), "--predictions", str(bad_path))
    assert proc.returncode == 1
    assert probe not in proc.stdout
    assert json.dumps(probe, ensure_ascii=True) not in proc.stdout

    # 结构错误行中的题干探针也不回显。
    rows = _load_rows(MOCK_PATH)
    rows[0]["elapsed_ms"] = -5
    rows[0]["predicted"]["questions"][0]["stem_text"] = probe
    bad_format_path = tmp_path / "bad-format.jsonl"
    _write_rows(bad_format_path, rows)
    report2 = eval_p1.evaluate(golden_dir, bad_format_path)
    _find_error(report2, "INVALID_TYPE", source="predictions", case_id="case-001")
    text2 = json.dumps(report2, ensure_ascii=False)
    assert probe not in text2
    assert json.dumps(probe, ensure_ascii=False) not in text2


# ---------------------------------------------------------------------------
# 按 no 对齐、归一化与边界口径
# ---------------------------------------------------------------------------


def _make_expected() -> dict[str, Any]:
    return {
        "questions": [
            {
                "no": 1,
                "stem_text": "自建样例：甲物体质量 2 kg，求其重力大小。",
                "latex": ["G = m g", "G = 2 \\times 10 = 20\\ \\mathrm{N}"],
                "answer": "20 N",
            },
            {
                "no": 2,
                "stem_text": "自建样例：判断下列说法是否正确。",
                "latex": [],
                "answer": "正确",
            },
        ],
        "handwriting": ["手写占位：第一步", "手写占位：第二步"],
        "erased": True,
    }


def test_normalization_rules() -> None:
    assert eval_p1.normalize_text("  Ａ  B\n") == "ab"
    assert eval_p1.normalize_text("惯性  2 m/s²") == eval_p1.normalize_text("惯性2m/s2")
    assert eval_p1.normalize_text("正确") == eval_p1.normalize_text(" 正 确 ")
    assert eval_p1.normalize_latex_item(" \\frac{1}{2}  a ") == "\\frac{1}{2}a"
    assert eval_p1.normalize_latex_item("\\frac{1}{2}") != eval_p1.normalize_latex_item(
        "\\dfrac{1}{2}"
    )
    assert eval_p1.normalize_latex_item("\\Delta x") != eval_p1.normalize_latex_item("\\delta x")


def test_evaluate_case_aligns_by_no_and_normalizes() -> None:
    expected = _make_expected()
    predicted = {
        "questions": [
            {
                "no": 2,
                "stem_text": " 自建样例：判断下列说法是否正确。 ",
                "latex": [],
                "answer": " 正确 ",
            },
            {
                "no": 1,
                "stem_text": "自建样例：甲物体质量 2 kg，求其重力大小。",
                "latex": ["G=mg", "G = 2 \\times 10 = 20\\ \\mathrm{N}"],
                "answer": "20   N",
            },
        ],
        "handwriting": [" 手写占位：第一步", "手写占位：第二步 "],
        "erased": True,
    }
    result = eval_p1.evaluate_case(expected, predicted, elapsed_ms=12.5, tokens=34)
    assert _single_metric_dict(result) == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert result["elapsed_ms"] == 12.5
    assert result["tokens"] == 34
    assert result["diffs"]["mismatched_fields"] == []
    assert [q["no"] for q in result["diffs"]["questions"]] == [1, 2]

    # LaTeX 空白规范化后仍不同（\dfrac vs \frac）→ latex_exact 下降。
    variant = json.loads(json.dumps(predicted))
    variant["questions"][1]["latex"][0] = "G=\\dfrac{m}{g}"
    result2 = eval_p1.evaluate_case(expected, variant)
    assert result2["latex_exact"] == 0.5
    assert result2["diffs"]["questions"][0]["no"] == 1
    assert result2["diffs"]["questions"][0]["mismatched_fields"] == ["latex"]

    # 答案大小写/全半角归一化：20 N vs 20 n 视为一致。
    variant2 = json.loads(json.dumps(predicted))
    variant2["questions"][1]["answer"] = "20 n"
    result3 = eval_p1.evaluate_case(expected, variant2)
    assert result3["answer_exact"] == 1.0


def test_evaluate_case_missing_extra_and_empty_questions() -> None:
    expected = _make_expected()
    empty = {"questions": [], "handwriting": [], "erased": False}
    result = eval_p1.evaluate_case(expected, empty)
    assert result["cut_count_exact"] == 0.0
    assert result["cut_match"] == 0.0
    assert result["stem_similarity"] == 0.0
    assert result["stem_exact"] == 0.0
    assert result["latex_exact"] == 0.0
    assert result["answer_exact"] == 0.0
    assert result["handwriting_exact"] == 0.0
    assert result["erased_exact"] == 0.0
    assert result["expected_question_count"] == 2
    assert result["predicted_question_count"] == 0
    assert result["matched_question_count"] == 0
    assert result["diffs"]["missing_question_nos"] == [1, 2]
    assert result["diffs"]["unexpected_question_nos"] == []
    assert result["diffs"]["mismatched_fields"] == ["questions", "handwriting", "erased"]
    assert result["diffs"]["questions"] == []

    extra = json.loads(json.dumps(expected))
    extra["questions"].append({"no": 3, "stem_text": "多切出的一题", "latex": [], "answer": "无"})
    result2 = eval_p1.evaluate_case(expected, extra)
    assert result2["cut_count_exact"] == 0.0
    assert result2["cut_match"] == 1.0
    assert result2["stem_exact"] == 1.0
    assert result2["latex_exact"] == 1.0
    assert result2["answer_exact"] == 1.0
    assert result2["diffs"]["unexpected_question_nos"] == [3]
    assert result2["diffs"]["missing_question_nos"] == []
    assert result2["diffs"]["mismatched_fields"] == ["questions"]

    # 题号一致但题干/答案/公式部分错：验证各指标按期望题数计分。
    partial = json.loads(json.dumps(expected))
    partial["questions"][0]["stem_text"] = "自建样例：甲物体质量 3 kg，求其重力大小。"
    partial["questions"][0]["answer"] = "30 N"
    partial["questions"][1]["latex"] = ["x = 1"]
    partial["handwriting"] = ["手写占位：第一步"]
    partial["erased"] = False
    result3 = eval_p1.evaluate_case(expected, partial)
    assert result3["cut_count_exact"] == 1.0
    assert result3["cut_match"] == 1.0
    assert 0.0 < result3["stem_similarity"] < 1.0
    assert result3["stem_exact"] == 0.5
    assert result3["latex_exact"] == 0.5
    assert result3["answer_exact"] == 0.5
    assert result3["handwriting_exact"] == 0.0
    assert result3["erased_exact"] == 0.0


def test_extra_question_inside_case_is_not_unexpected_prediction(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    rows[0]["predicted"]["questions"].append(
        {"no": 3, "stem_text": "自建样例：多切出的一题。", "latex": [], "answer": "略"}
    )
    path = tmp_path / "extra-question.jsonl"
    _write_rows(path, rows)
    report = eval_p1.evaluate(golden_dir, path)
    assert report["errors"] == []
    assert report["ok"] is True
    # 门禁只看三个阈值指标；多切题由 cut_count_exact 观测，不视为预测 id 错误。
    assert report["passed"] is True
    assert report["overall"]["cut_count_exact"] == pytest.approx(2 / 3, abs=1e-6)
    assert report["overall"]["cut_match"] == 1.0
    assert report["per_case"]["case-001"]["cut_count_exact"] == 0.0
    assert report["per_case"]["case-001"]["cut_match"] == 1.0
    assert report["per_case"]["case-001"]["diffs"]["unexpected_question_nos"] == [3]


def test_fractional_usage_is_supported(tmp_path: Path) -> None:
    golden_dir, _, _ = _copy_samples(tmp_path)
    rows = _load_rows(MOCK_PATH)
    rows[0]["elapsed_ms"] = 10.5
    rows[1]["tokens"] = 0.5
    rows[2]["tokens"] = 0
    path = tmp_path / "fractional.jsonl"
    _write_rows(path, rows)
    report = eval_p1.evaluate(golden_dir, path)
    assert report["ok"] is True
    assert report["passed"] is True
    assert report["latency_ms"]["total"] == 3855.5
    assert report["latency_ms"]["avg"] == pytest.approx(1285.166667, abs=1e-6)
    assert report["tokens"]["total"] == 567.5
    assert report["tokens"]["avg"] == pytest.approx(189.166667, abs=1e-6)
    assert report["per_case"]["case-001"]["elapsed_ms"] == 10.5


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_mock_exit_zero_and_out_file(tmp_path: Path) -> None:
    out_path = tmp_path / "report.json"
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(MOCK_PATH),
        "--out",
        str(out_path),
    )
    assert proc.returncode == 0
    assert proc.stdout.isascii()
    stdout_report = json.loads(proc.stdout)
    out_report = json.loads(out_path.read_text(encoding="utf-8"))
    assert stdout_report == out_report
    assert stdout_report["ok"] is True
    assert stdout_report["passed"] is True
    assert stdout_report["errors"] == []
    assert stdout_report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert stdout_report["counts"]["evaluated_cases"] == 3
    assert stdout_report["latency_ms"] == {"total": 5079.0, "avg": 1693.0, "count": 3}
    assert stdout_report["tokens"] == {"total": 2097.0, "avg": 699.0, "count": 3}
    assert stdout_report["thresholds"] == {
        "min_stem": 0.95,
        "min_latex": 0.9,
        "min_answer": 0.9,
    }
    assert out_path.read_bytes().startswith(b"{")
    assert not out_path.read_bytes().startswith(b"\xef\xbb\xbf")


def test_cli_imperfect_exit_one_and_out_file(tmp_path: Path) -> None:
    out_path = tmp_path / "imperfect-report.json"
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(IMPERFECT_PATH),
        "--out",
        str(out_path),
    )
    assert proc.returncode == 1
    assert proc.stdout.isascii()
    stdout_report = json.loads(proc.stdout)
    out_report = json.loads(out_path.read_text(encoding="utf-8"))
    assert stdout_report == out_report
    assert stdout_report["ok"] is True
    assert stdout_report["passed"] is False
    assert stdout_report["errors"] == []
    assert stdout_report["overall"]["latex_exact"] < 0.9
    assert stdout_report["overall"]["answer_exact"] < 0.9
    assert stdout_report["per_case"]["case-003"]["diffs"]["missing_question_nos"] == [2]


def test_cli_self_check_without_predictions_passes(tmp_path: Path) -> None:
    out_path = tmp_path / "self-check.json"
    proc = _run_cli("--golden", str(SAMPLE_DIR), "--self-check", "--out", str(out_path))
    assert proc.returncode == 0
    assert proc.stdout.isascii()
    report = json.loads(proc.stdout)
    assert report["ok"] is True
    assert report["passed"] is True
    assert report["errors"] == []
    assert report["self_check"] == {"passed": True, "all_metrics_one": True}
    assert report["overall"] == {key: 1.0 for key in eval_p1.METRIC_KEYS}
    assert report["latency_ms"] == {"total": 0.0, "avg": 0.0, "count": 3}
    assert report["tokens"] == {"total": 0.0, "avg": 0.0, "count": 3}
    assert json.loads(out_path.read_text(encoding="utf-8")) == report

    # --self-check 忽略 --predictions（即使指向不存在的文件）。
    proc2 = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(tmp_path / "does-not-exist.jsonl"),
        "--self-check",
    )
    assert proc2.returncode == 0
    assert json.loads(proc2.stdout)["self_check"]["passed"] is True

    # 黄金样例坏掉时自检失败。
    golden_dir, _, _ = _copy_samples(tmp_path)
    _write_raw(golden_dir / "cases.jsonl", "{broken\n")
    proc3 = _run_cli("--golden", str(golden_dir), "--self-check")
    assert proc3.returncode == 1
    report3 = json.loads(proc3.stdout)
    assert report3["passed"] is False
    _find_error(report3, "INVALID_JSON", source="golden", line=1)
    _find_error(report3, "SELF_CHECK_FAILED", source="self_check")


def test_cli_thresholds_and_usage_errors(tmp_path: Path) -> None:
    # 阈值边界：mock 在 1.0 阈值下仍通过（>=）。
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(MOCK_PATH),
        "--min-stem",
        "1.0",
        "--min-latex",
        "1.0",
        "--min-answer",
        "1.0",
    )
    assert proc.returncode == 0
    report = json.loads(proc.stdout)
    assert report["passed"] is True
    assert report["thresholds"] == {"min_stem": 1.0, "min_latex": 1.0, "min_answer": 1.0}

    # 提高题干阈值：imperfect 的 stem_similarity=0.997268 < 0.999，即使放宽另两项也失败。
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(IMPERFECT_PATH),
        "--min-stem",
        "0.999",
        "--min-latex",
        "0.5",
        "--min-answer",
        "0.5",
    )
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is True
    assert report["passed"] is False
    assert report["overall"]["stem_similarity"] == pytest.approx(0.997268, abs=1e-6)
    assert report["thresholds"] == {"min_stem": 0.999, "min_latex": 0.5, "min_answer": 0.5}

    # 放宽另两项到 0.5、题干阈值 0.99：imperfect 通过（门禁只卡三个阈值指标）。
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(IMPERFECT_PATH),
        "--min-stem",
        "0.99",
        "--min-latex",
        "0.5",
        "--min-answer",
        "0.5",
    )
    assert proc.returncode == 0
    report = json.loads(proc.stdout)
    assert report["ok"] is True
    assert report["passed"] is True
    assert report["overall"]["stem_similarity"] >= 0.99

    # 阈值越界 → INVALID_ARGUMENT，exit 1，仍是合法 JSON。
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(MOCK_PATH),
        "--min-stem",
        "1.01",
    )
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    assert report["passed"] is False
    error = _find_error(report, "INVALID_ARGUMENT", source="cli", field="min_stem")
    assert error["message"]
    assert report["overall"] == {key: 0.0 for key in eval_p1.METRIC_KEYS}

    # 非数字阈值、未知参数、缺必填参数 → 统一 JSON 错误，exit 1。
    for args in (
        ("--golden", str(SAMPLE_DIR), "--predictions", str(MOCK_PATH), "--min-stem", "abc"),
        ("--golden", str(SAMPLE_DIR), "--predictions", str(MOCK_PATH), "--unknown-flag"),
        ("--predictions", str(MOCK_PATH)),
        ("--golden", str(SAMPLE_DIR)),
    ):
        proc = _run_cli(*args)
        assert proc.returncode == 1, args
        report = json.loads(proc.stdout)
        assert report["ok"] is False
        assert report["passed"] is False
        assert report["errors"], args
        assert report["errors"][0]["code"] in {"INVALID_ARGUMENT", "MISSING_ARGUMENT"}


def test_cli_out_write_failure_is_reported(tmp_path: Path) -> None:
    # 把 --out 指向已存在的目录 → 写文件失败，stdout 仍为 JSON，exit 1。
    proc = _run_cli(
        "--golden",
        str(SAMPLE_DIR),
        "--predictions",
        str(MOCK_PATH),
        "--out",
        str(tmp_path),
    )
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    assert report["passed"] is False
    _find_error(report, "FILE_WRITE_FAILED", source="cli", field="out")
    assert str(tmp_path) not in proc.stdout
