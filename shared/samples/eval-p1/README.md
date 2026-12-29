# P1 录入识别评测骨架（`eval-p1`）

- 状态：骨架 + 自建黄金样例（TASK-S1-W3-01-C，2026-12-29）；**未接真实 OCR/多模态，未读取任何真实试卷或用户素材**。
- 关联：[任务卡](../../../docs/plans/TASK-S1-W3-01.md)、[技术路线图 v1.2 第 3.5/4 节](../../../docs/architecture/tech-roadmap-v1.2.md)、[评测脚本](../../../tools/eval_p1.py)、[测试](../../../server/tests/test_eval_p1.py)。
- 口径：P1 录入识别评测——切题、题干文本、公式 LaTeX、答案、手写、擦除状态、耗时与 token；真实答卷评测待素材接入。

## 1. 定位与边界

本目录是**公开、自建、可离线复现**的评测骨架：

- 黄金样例 `cases.jsonl` 全部为自编短题，`page_ref` 只写“自建样例页 N（无真实图像，仅占位）”，不含图片、姓名、学校、教材扫描件或任何用户上传内容。
- `predictions-mock.jsonl` 与黄金一致，用于验证评测器满分口径；`predictions-imperfect.jsonl` 故意引入切题、题干、LaTeX、答案、手写、擦除差异，用于验证指标会下降、门禁会失败。
- 评测脚本 `tools/eval_p1.py` 只用 Python 标准库；不调用模型、不读数据库、不访问网络。
- 真实素材接入时，黄金与预测应放在**本地评测目录**（不入公开仓库、不进日志、不贴原文）；本目录只保留自建样例与字段映射说明。

## 2. 文件清单

| 文件 | 说明 |
| --- | --- |
| [cases.jsonl](cases.jsonl) | 黄金样例，3 个 case（共 5 题）：选择题、解答题、含公式、手写占位、擦除状态 true/false。 |
| [predictions-mock.jsonl](predictions-mock.jsonl) | mock 预测：`predicted` 与黄金 `expected` 完全一致；带演示用 `elapsed_ms`/`tokens`。 |
| [predictions-imperfect.jsonl](predictions-imperfect.jsonl) | 不完美预测：每个 case 至少一处故意差异（见第 4.3 节）。 |
| [tools/eval_p1.py](../../../tools/eval_p1.py) | 标准库评测 CLI / 可导入模块（`evaluate`、`run_self_check`、`evaluate_case`）。 |
| [server/tests/test_eval_p1.py](../../../server/tests/test_eval_p1.py) | pytest 测试（只读本目录样例；临时输入/输出写 `tmp_path`）。 |

## 3. 黄金样例格式（`cases.jsonl`）

UTF-8 JSONL：每行一个 JSON 对象，空行跳过；允许文件带 UTF-8 BOM；拒绝 `NaN`/`Infinity` 与重复键。

```json
{
  "id": "case-001",
  "page_ref": "自建样例页 1（无真实图像，仅占位）",
  "expected": {
    "questions": [
      {"no": 1, "stem_text": "自建样例：……", "latex": ["v = v_0 + a t"], "answer": "B"}
    ],
    "handwriting": ["手写占位：……"],
    "erased": true
  }
}
```

| 字段 | 类型 | 约束与说明 |
| --- | --- | --- |
| `id` | string | 非空，文件内唯一；预测按它匹配。 |
| `page_ref` | string | 非空；页面/来源引用说明。仅黄金有，**不进入报告**。 |
| `expected` | object | 恰好含 `questions`、`handwriting`、`erased` 三个字段。 |
| `expected.questions` | array | **非空**；每项恰好含 `no`、`stem_text`、`latex`、`answer`。 |
| `questions[].no` | int（非 bool） | 题号；同一 case 内唯一；评测按 `no` 对齐（不要求连续）。 |
| `questions[].stem_text` | string | 题干文本（含选项时也写在题干里）。 |
| `questions[].latex` | array of string | 该题公式 LaTeX 列表，按出现顺序；无公式写 `[]`。 |
| `questions[].answer` | string | 答案/参考答案文本。 |
| `expected.handwriting` | array of string | 整页手写步骤/批注文本列表（顺序敏感）；无手写写 `[]`。 |
| `expected.erased` | bool | 擦除状态：`true` 表示已擦除/无残留批改痕迹，`false` 表示保留/未擦除。 |

未知字段一律拒绝（`UNKNOWN_FIELD`）；类型严格（例如 `erased` 不接受 `0`/`1`/`"true"`，`no` 不接受 `1.0`/`true`）。

### 3.1 自建样例覆盖

| case | 题数 | 形态 | `handwriting` | `erased` |
| --- | --- | --- | --- | --- |
| `case-001` | 2 | 物理选择题（含公式、无公式各一题；A/B/C/D 选项） | `[]` | `true` |
| `case-002` | 1 | 物理解答题（4 条 LaTeX、2 条手写占位） | 2 条 | `false` |
| `case-003` | 2 | 数学几何/函数短题（含根式、分式 LaTeX；第 2 题含手写占位） | 1 条 | `false` |

全部题干以“自建样例：”开头，答案/公式/手写均为自编短文本，无真实图片。

## 4. 预测格式（`predictions-*.jsonl`）

```json
{
  "id": "case-001",
  "elapsed_ms": 1234,
  "tokens": 567,
  "predicted": {
    "questions": [
      {"no": 1, "stem_text": "自建样例：……", "latex": ["v = v_0 + a t"], "answer": "B"}
    ],
    "handwriting": [],
    "erased": true
  }
}
```

| 字段 | 类型 | 约束与说明 |
| --- | --- | --- |
| `id` | string | 非空；文件内唯一；必须在黄金中存在，否则 `UNEXPECTED_PREDICTION`。 |
| `elapsed_ms` | number（int/float，非 bool） | 非负有限值；单页识别耗时（毫秒）。 |
| `tokens` | number（int/float，非 bool） | 非负有限值；通常为整数 token 用量，也接受小数。 |
| `predicted` | object | 与 `expected` 同结构：`questions`、`handwriting`、`erased`。 |
| `predicted.questions` | array | **允许为空数组**（表示未切出题）；每项字段/类型约束同黄金。同一 case 内 `no` 重复 → `DUPLICATE_QUESTION_NO`，该预测行无效。 |
| `predicted.handwriting` / `predicted.erased` | array of string / bool | 同黄金；整页级比较。 |

预测行不允许额外字段（如 `page_ref`、`note`），严格校验；适配真实识别结果时只保留上述字段。

### 4.1 匹配与容错

- 按 `id` 匹配；黄金与预测的 `id` 重复均报 `DUPLICATE_ID` 并忽略重复行（保留已接受的首个有效行；黄金中先出现无效行时，后续同 `id` 行也视为重复）。
- 缺预测 → `MISSING_PREDICTION`；预测文件多出黄金中不存在的 `id` → `UNEXPECTED_PREDICTION`。两者都记入 `errors`，`ok=false`、`passed=false`、退出码 1。
- 某 case 内预测**题号**多出/缺失不是“多/缺预测行”：多出题号记入 `diffs.unexpected_question_nos`，缺失题号记入 `diffs.missing_question_nos`，由 `cut_count_exact`、`cut_match` 等指标反映；不产生 `errors`。
- 空行跳过；坏 JSON 行（语法错、`NaN`/`Infinity`、重复键、非对象顶层）逐行记 `errors`，不输出该行任何原文；其余有效行仍评估，但整体 `ok=false`。
- 预测行结构无效（缺字段、未知字段、类型错、重复题号等）时，该行不参与评估；若其 `id` 可识别且对应黄金 case，`per_case[id]` 记为 `{"error": {"code": "INVALID_PREDICTION"}}`，不重复报 `MISSING_PREDICTION`。

### 4.2 演示用耗时/token

| 预测文件 | `elapsed_ms`（case-001/002/003） | `tokens`（case-001/002/003） | 合计（总/平均） |
| --- | --- | --- | --- |
| `predictions-mock.jsonl` | 1234 / 2345 / 1500 | 567 / 890 / 640 | 5079 ms（1693.0）/ 2097（699.0） |
| `predictions-imperfect.jsonl` | 1300 / 2400 / 1600 | 600 / 900 / 650 | 5300 ms（1766.666667）/ 2150（716.666667） |

这些数值仅为演示统计口径，不代表真实模型性能。

### 4.3 imperfect 的故意差异与预期影响

| case | 故意差异 | 受影响指标 |
| --- | --- | --- |
| `case-001` | 题 1 第 2 条 LaTeX 数值 `4` 改为 `5`；题 2 题干“关于惯性”改为“关于惯姓”（1 处错字）；题 2 答案 `B` 改为 `A`；`erased` 由 `true` 改为 `false` | `latex_exact=0.5`、`stem_exact=0.5`、`stem_similarity<1`、`answer_exact=0.5`、`erased_exact=0.0`；`handwriting_exact=1.0` |
| `case-002` | 第 2 条手写占位 `x = 9 m` 改为 `x = 8 m` | `handwriting_exact=0.0`；其余 1.0 |
| `case-003` | 删除题 2（切题数 2 → 1） | `cut_count_exact=0.0`、`cut_match=0.5`、`stem_exact=0.5`、`latex_exact=0.5`、`answer_exact=0.5`；`missing_question_nos=[2]`；题 1 对齐，`stem_similarity=1.0` |

聚合结果（`overall`，macro 平均）：

| 指标 | mock | imperfect |
| --- | --- | --- |
| `cut_count_exact` | 1.0 | 0.666667 |
| `cut_match` | 1.0 | 0.833333 |
| `stem_similarity` | 1.0 | 0.997268 |
| `stem_exact` | 1.0 | 0.666667 |
| `latex_exact` | 1.0 | 0.666667 |
| `answer_exact` | 1.0 | 0.666667 |
| `handwriting_exact` | 1.0 | 0.666667 |
| `erased_exact` | 1.0 | 0.666667 |

- mock：`passed=true`，退出码 0。
- imperfect：`ok=true`（无格式/匹配错误）、`passed=false`、退出码 1；触发原因是 `latex_exact` 与 `answer_exact` 均低于 0.9。`stem_similarity=0.997268` 仍高于默认 0.95，但 `stem_exact` 已下降。

## 5. 评测命令

```powershell
# 1) 满分基线（exit 0）
.\.venv\Scripts\python.exe tools/eval_p1.py --golden shared/samples/eval-p1 --predictions shared/samples/eval-p1/predictions-mock.jsonl

# 2) 不完美预测（passed=false，exit 1；写报告到本地文件）
.\.venv\Scripts\python.exe tools/eval_p1.py --golden shared/samples/eval-p1 --predictions shared/samples/eval-p1/predictions-imperfect.jsonl --out .cache/eval-p1-report.json

# 3) 自检：由黄金生成 mock 预测，要求全部指标 1.0（exit 0）
.\.venv\Scripts\python.exe tools/eval_p1.py --golden shared/samples/eval-p1 --self-check

# 4) 调阈值（三项阈值均须在 [0,1]）
.\.venv\Scripts\python.exe tools/eval_p1.py --golden shared/samples/eval-p1 --predictions shared/samples/eval-p1/predictions-imperfect.jsonl --min-stem 0.99 --min-latex 0.5 --min-answer 0.5

# 5) 测试与静态检查
.\.venv\Scripts\python.exe -m pytest server/tests/test_eval_p1.py -q
.\.venv\Scripts\python.exe -m ruff check --no-cache --config server/pyproject.toml tools/eval_p1.py server/tests/test_eval_p1.py
.\.venv\Scripts\python.exe -m ruff format --check --config server/pyproject.toml tools/eval_p1.py server/tests/test_eval_p1.py
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--golden <dir>` | 必填 | 读取 `<dir>/cases.jsonl`。 |
| `--predictions <file>` | 无 | 预测 JSONL；非 `--self-check` 时必填，否则 `MISSING_ARGUMENT`。 |
| `--out <file>` | 无 | 另写 UTF-8、可读缩进的 JSON 报告（`ensure_ascii=False`）；stdout 始终输出纯 ASCII 完整 JSON（`ensure_ascii=True`），两者解析后等价。 |
| `--min-stem <float>` | `0.95` | `overall.stem_similarity` 阈值。 |
| `--min-latex <float>` | `0.9` | `overall.latex_exact` 阈值。 |
| `--min-answer <float>` | `0.9` | `overall.answer_exact` 阈值。 |
| `--self-check` | 关 | 由黄金生成 mock 预测自评；忽略 `--predictions`；要求 8 项指标全 1.0、`passed=true`；否则追加 `SELF_CHECK_FAILED` 并 exit 1。 |

## 6. 指标口径

### 6.1 归一化

- **文本**（`stem_text`、`answer`、`handwriting` 各项）：`NFKC` 统一全半角 → `casefold` → 去掉所有空白字符（`\s+`）。
- **LaTeX**（`latex` 列表逐项）：`NFKC` → 去掉所有空白；**保留命令大小写**；不解析、不渲染、不做语义等价。`\frac` 与 `\dfrac`、`\Delta` 与 `\delta` 均视为不同。
- 列表（`latex`、`handwriting`）顺序敏感、长度敏感。

### 6.2 指标定义（每个 case 先算）

| 指标 | 定义 |
| --- | --- |
| `cut_count_exact` | `len(predicted.questions) == len(expected.questions)` → 1.0，否则 0.0（不检查题号是否一致）。 |
| `cut_match` | 按 `no` 对齐的题数 / 期望题数（题号交集大小 ÷ 期望题数）。 |
| `stem_similarity` | 对齐题上 `difflib.SequenceMatcher(None, 归一化期望题干, 归一化预测题干, autojunk=False).ratio()` 的平均；**无对齐题记 0.0**。缺失题不按 0 分计入该平均值，由 `cut_match`/`stem_exact` 反映。 |
| `stem_exact` | 对齐且归一化题干完全相等的题数 / 期望题数。 |
| `latex_exact` | 对齐且 `latex` 列表逐项规范化后完全一致（顺序、长度一致）的题数 / 期望题数。 |
| `answer_exact` | 对齐且归一化答案完全相等的题数 / 期望题数。 |
| `handwriting_exact` | 整页 `handwriting` 列表逐项归一化后按顺序完全一致 → 1.0，否则 0.0。 |
| `erased_exact` | `erased` 布尔值相等 → 1.0，否则 0.0。 |

说明：

- `stem_exact`、`latex_exact`、`answer_exact` 的分母是**期望题数**；缺失题、错题号题不计命中；预测多出的题号不计入分子/分母（由 `cut_count_exact=0` 与 `diffs.unexpected_question_nos` 反映）。
- 所有指标值保留 6 位小数；阈值比较使用报告中的 6 位小数值。
- `cut_count_exact`、`handwriting_exact`、`erased_exact` 为 case 级；`stem_*`、`latex_exact`、`answer_exact` 为题级汇总到 case。

### 6.3 聚合、耗时/token 与门禁

- `overall`：仅对**成功评估**的 case，各指标做简单平均（macro，每个 case 同权，不按题数加权）。无成功评估 case 时 8 项均为 `0.0`。
- `latency_ms` / `tokens`：仅统计成功评估的预测行，输出 `{"total": 总和, "avg": 平均值, "count": 行数}`；`total`/`avg` 保留 6 位小数；`per_case` 中保留该预测行的原始数值。缺预测、无效预测、多出的预测行不计入。
- `ok`：`errors` 为空且 `evaluated_cases > 0`。
- `passed`：`ok` 为 true 且 `overall.stem_similarity >= min_stem` 且 `overall.latex_exact >= min_latex` 且 `overall.answer_exact >= min_answer`。
- **门禁只卡上述三个阈值指标**；`cut_count_exact`、`cut_match`、`stem_exact`、`handwriting_exact`、`erased_exact` 是观测/诊断指标，不单独使 `passed=false`。需要更严格门禁时，调整阈值或后续扩展参数。
- 退出码：`passed=true` → 0；其余（阈值未达、存在 errors、自检失败、参数错误、报告写入失败）→ 1。`--help` 由 argparse 正常退出 0，不输出报告。

## 7. 报告结构

stdout 输出完整 JSON；`--out` 写同一结构（UTF-8）。mock 报告示意（省略 `per_case` 与 `errors` 之外的细节）：

```json
{
  "ok": true,
  "passed": true,
  "counts": {"golden_cases": 3, "matched_predictions": 3, "evaluated_cases": 3},
  "overall": {
    "cut_count_exact": 1.0,
    "cut_match": 1.0,
    "stem_similarity": 1.0,
    "stem_exact": 1.0,
    "latex_exact": 1.0,
    "answer_exact": 1.0,
    "handwriting_exact": 1.0,
    "erased_exact": 1.0
  },
  "per_case": {
    "case-001": {
      "cut_count_exact": 1.0,
      "cut_match": 1.0,
      "stem_similarity": 1.0,
      "stem_exact": 1.0,
      "latex_exact": 1.0,
      "answer_exact": 1.0,
      "handwriting_exact": 1.0,
      "erased_exact": 1.0,
      "expected_question_count": 2,
      "predicted_question_count": 2,
      "matched_question_count": 2,
      "elapsed_ms": 1234,
      "tokens": 567,
      "diffs": {
        "missing_question_nos": [],
        "unexpected_question_nos": [],
        "questions": [
          {"no": 1, "stem_similarity": 1.0, "stem_exact": true, "latex_exact": true, "answer_exact": true, "mismatched_fields": []}
        ],
        "handwriting_exact": true,
        "erased_exact": true,
        "mismatched_fields": []
      }
    }
  },
  "latency_ms": {"total": 5079.0, "avg": 1693.0, "count": 3},
  "tokens": {"total": 2097.0, "avg": 699.0, "count": 3},
  "thresholds": {"min_stem": 0.95, "min_latex": 0.9, "min_answer": 0.9},
  "errors": []
}
```

| 字段 | 说明 |
| --- | --- |
| `ok` / `passed` | 无错误且可评估 / 通过门禁。 |
| `counts` | `golden_cases` 有效黄金 case 数；`matched_predictions` 成功匹配且结构有效的预测数；`evaluated_cases` 实际参与评估的 case 数。 |
| `overall` | 8 项指标的成功 case 简单平均。 |
| `per_case` | 每个黄金 id 的指标、题数、耗时/token 与 `diffs`；缺/无效预测时为 `{"error": {"code": "MISSING_PREDICTION" 或 "INVALID_PREDICTION"}}`，不计入 `overall`。 |
| `diffs` | `missing_question_nos` / `unexpected_question_nos`（整数题号）；`questions`（仅对齐题：`no`、`stem_similarity`、`stem_exact`、`latex_exact`、`answer_exact`、`mismatched_fields`，字段名只可能是 `stem_text`/`latex`/`answer`）；`handwriting_exact`、`erased_exact`（布尔）；`mismatched_fields`（case 级：`questions`/`handwriting`/`erased`）。 |
| `latency_ms` / `tokens` | `total`/`avg`/`count`。 |
| `thresholds` | 本次使用的三项阈值。 |
| `errors` | 错误对象列表（见第 8 节）；正常为 `[]`。 |
| `self_check` | 仅 `--self-check` 报告包含：`{"passed": bool, "all_metrics_one": bool}`。 |

**隐私**：报告与 `errors` 只含 `id`、题号、指标、字段名、错误码与固定中文说明；**不包含** `page_ref`、题干、答案、LaTeX、手写文本、图片路径或输入文件路径。坏 JSON 行解析失败时错误对象的 `id` 为 `null`，不会尝试从原文中提取内容。

## 8. 错误处理与退出码

错误对象结构：

```json
{"code": "INVALID_TYPE", "source": "predictions", "line": 2, "id": "case-002", "field": "elapsed_ms", "message": "elapsed_ms 必须是非负有限数值"}
```

| `code` | `source` | 含义 |
| --- | --- | --- |
| `FILE_NOT_FOUND` | `golden` / `predictions` | 输入文件不存在（golden 读 `<dir>/cases.jsonl`）。 |
| `FILE_UNREADABLE` / `INVALID_ENCODING` | `golden` / `predictions` | 无法读取或不是有效 UTF-8。 |
| `INVALID_JSON` | `golden` / `predictions` | 行内 JSON 解析失败、含 `NaN`/`Infinity`、重复键。 |
| `INVALID_FORMAT` | `golden` / `predictions` | 行顶层不是 JSON 对象。 |
| `MISSING_FIELD` / `UNKNOWN_FIELD` | `golden` / `predictions` | 缺必填字段 / 含未定义字段；`field` 为字段路径。 |
| `INVALID_TYPE` | `golden` / `predictions` | 字段类型/取值类型错误（含负数、非有限数、bool 冒充数值、`erased` 非 bool、`no` 非整数等）。 |
| `INVALID_VALUE` | `golden` | `expected.questions` 为空数组。 |
| `DUPLICATE_QUESTION_NO` | `golden` / `predictions` | 同一 case 内 `no` 重复。 |
| `DUPLICATE_ID` | `golden` / `predictions` | 文件内 `id` 重复（忽略重复行，保留已接受的首个有效行）。 |
| `UNEXPECTED_PREDICTION` | `predictions` | 预测行的 `id` 不在黄金样例中。 |
| `MISSING_PREDICTION` | `predictions` | 黄金 case 没有有效预测行（`line=null`、`field="id"`）。 |
| `NO_CASES` | `golden` | 黄金样例为空且此前没有其他错误。 |
| `INVALID_ARGUMENT` / `MISSING_ARGUMENT` | `cli` | 命令行参数无效、阈值越界或缺少 `--predictions`（非自检）。 |
| `FILE_WRITE_FAILED` | `cli` | `--out` 无法写入（stdout 仍输出含该错误的报告）。 |
| `SELF_CHECK_FAILED` | `self_check` | 自检未达到满分。 |

`per_case[id].error.code` 另使用 `INVALID_PREDICTION` 表示该 id 的预测行结构无效（对应具体错误已在 `errors` 中）。`errors` 存在时 `ok=false`、`passed=false`、退出码 1；有效 case 仍会计算并出现在 `per_case` 中，但未成功评估的 case 不计入 `overall` 与耗时/token。

## 9. `--self-check`

- 读取 `<golden>/cases.jsonl`，用每个有效黄金 case 的 `expected` 生成一条 `predicted`（`elapsed_ms=0`、`tokens=0`），执行与正式评测相同的流程。
- 要求：无错误、`passed=true`、8 项 `overall` 全为 `1.0`、`evaluated_cases == golden_cases > 0`；否则追加 `SELF_CHECK_FAILED` 并 exit 1。报告附 `self_check: {"passed": ..., "all_metrics_one": ...}`。
- 适合 CI 或改动评测器后的回归；`--self-check` 时忽略 `--predictions`。黄金样例自身有错时自检失败并保留具体错误（如 `INVALID_JSON`）。

## 10. 真实素材接入（后续，不在本卡范围）

本卡**不读取**真实试卷、`corpus/`、`server/data/`、`tools/data_prep/` 或仓库外资料。后续接入时按以下映射把真实识别结果转成预测文件：

| 预测字段 | 来源/映射 | 约定 |
| --- | --- | --- |
| `id` | 本地黄金 case 标识（建议 `page-<批次>-<页码>`） | 与黄金 `cases.jsonl` 一一对应；不得复用真实姓名/学号等个人信息。 |
| `elapsed_ms` | 单页识别端到端耗时（毫秒） | 只计识别调用；不含人工校对/评测脚本；非负有限数值。 |
| `tokens` | 模型返回的用量（输入+输出，按供应商口径汇总） | 非负有限数值；取不到时记 `0` 并在评测记录中注明“未采集”，不要估算后冒充真实用量。 |
| `predicted.questions[].no` | 识别器输出的题号 | 整数，与黄金按 `no` 对齐；重复题号会被判格式错误。 |
| `predicted.questions[].stem_text` | 印刷体题干 OCR 文本 | 纯文本；选项按识别器约定可并入题干；不要混入手写步骤。 |
| `predicted.questions[].latex` | 该题公式 LaTeX 列表 | 按出现顺序；无公式 `[]`；仅做空白/全半角规范化，不做语义等价。 |
| `predicted.questions[].answer` | 识别出的答案/参考答案文本 | 无答案用空字符串并在黄金中保持同一约定。 |
| `predicted.handwriting` | 整页手写步骤/批注识别文本列表 | 按阅读顺序；无手写 `[]`；切图/坐标/置信度暂不入本骨架。 |
| `predicted.erased` | 批改痕迹擦除状态 | 布尔；`true`=已擦除/无残留，`false`=未擦除/保留；黄金与预测必须使用同一语义。 |

流程：

1. **本地黄金**：选真实试卷页（仅在本地、遵守授权与隐私要求）→ 人工校对切题、题干、LaTeX、答案、手写、擦除 → 写本地 `cases.jsonl`（不放入公开仓库，不贴原文/原图）。
2. **运行识别**：用接入后的识别器逐页输出原始结果，记录真实 `elapsed_ms` 与 `tokens`。
3. **字段映射**：写本地适配脚本，按上表把识别结果转成 `predictions-*.jsonl`；只保留预测行规定的字段；题号、公式列表顺序与手写列表顺序保持识别器输出。
4. **评测**：`tools/eval_p1.py --golden <本地黄金目录> --predictions <本地预测文件> --out <本地报告>`；按 `per_case.diffs` 的字段名/题号定位差异，人工抽查原文（原文只在本地）。
5. **记录**：公开仓库只保留汇总指标与自建样例；真实题干、答案、手写、图片与含个人信息的报告不提交、不贴日志。

字段映射与真实接入（OCR/多模态、切图、置信度、手写题级归属）由后续任务实现；本骨架只固定评测口径与文件格式。

## 11. 已知限制与后续建议

- 字符级相似度不是 CER/WER，也不理解数学语义；后续可扩展编辑距离、公式渲染等价与选项结构指标。
- `latex_exact` 只做规范化后的逐项完全一致；不解析 LaTeX、不渲染、不做 `\frac`/`\dfrac` 等等价。
- 不评图形/切图坐标/置信度/选项切分；`handwriting` 与 `erased` 为整页级，不能定位到题。
- 门禁只卡三项阈值（`stem_similarity`、`latex_exact`、`answer_exact`）；切题、手写、擦除差异只作观测，不单独触发 `passed=false`。若业务要求“切题数必须完全一致”或“手写/擦除必须全对”，后续增加阈值参数或硬门禁。
- `overall` 为 macro 平均（每 case 同权）；缺/坏预测的 case 不参与平均，只通过 `errors`/`counts` 反映。若需要按题数加权或把缺失预测按 0 分计入，应另立口径。
- `tokens`/`elapsed_ms` 由预测文件自报，脚本不校验真实性；真实评测应在接入层统一采集口径。
- 仅标准库与离线测试；未接 CI，`--self-check` 可作为 CI 入口。
