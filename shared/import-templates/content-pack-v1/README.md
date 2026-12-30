# Q1 内容补全包模板：q1-content-v1（给已有题补评分细则、题型卡与关联）

本目录定义 S2 起使用的**内容补全包**格式：题目已经由 q1-import-v1 入库（例如本地个人库的物理选必一第一、二章 264 题），本包只补评分细则（rubric）、题型卡（question_types）与题目关联，不重导题目、不改题干/选项/答案/解析，不改 `content_hash`。

- 字段与编写规则以 [规范 08 内容处理标准格式](../../../docs/standards/08-content-processing-format.md) 为准；rubric / question_type 行必须分别通过 [rubric.schema.json](../../schemas/rubric.schema.json) 与 [question_type.schema.json](../../schemas/question_type.schema.json)。
- 本目录只放**模板、Schema 与自建示例**；示例全部自建（基于 [sample-import/](../sample-import/) 的 3 道匀变速直线运动短题），不含任何用户素材或真实题目。
- 校验器与导入器由 S2 任务卡（[TASK-S2-01.md](../../../docs/plans/TASK-S2-01.md)）的 S2-A 实现：`tools/content_pack/validate_content_pack.py`、`tools/content_pack/import_content_pack.py`。在实现前，本目录的示例可用 jsonschema 对照两个实体 Schema 与 `manifest.schema.json` 做结构检查。

## 1. 目录结构

```text
<内容补全包>/
  manifest.json
  entities/
    rubrics.jsonl            # 评分细则，每行一条，符合 rubric.schema.json
    question_types.jsonl     # 题型卡，每行一条，符合 question_type.schema.json
    question_links.jsonl     # 每题一行：关联 rubric 与题型卡
```

示例包：[sample-content-pack/](sample-content-pack/)（2 条 rubric、1 张题型卡、2 条 question_links；配合 `sample-import/` 的自建题使用）。

## 2. manifest.json

JSON Schema：[manifest.schema.json](manifest.schema.json)（draft 2020-12，`$id: urn:q1:import:content-manifest:v1`）。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `format_version` | string | 是 | 固定 `"q1-content-v1"` |
| `name` | string | 是 | 批次名称 |
| `subject` | string | 是 | 学科枚举（`physics` 等 10 项） |
| `description` | string | 否 | 说明 |
| `entities` | object | 是 | 只允许 `rubrics`、`question_types`、`question_links` 三键且必填；值为相对包根的路径，用 `/` 分隔，不得绝对路径、反斜杠、`..`/`.`/空段 |
| `counts` | object | 否 | 三项非负整数；给出时须与文件实际非空行数一致 |

## 3. 三类实体（摘要，完整规则见规范 08 第 4 节）

### 3.1 rubrics.jsonl

字段（10 个，`additionalProperties: false`）：`id`、`question_id`、`scoring_points[]`（`id`/`description`/`points`/`award_conditions`/`deduction_conditions`/`norm_requirements`）、`total_points`、`basis_sources[]`、`status`、`version`、`ai_info`、`created_at`、`updated_at`。

S2 附加约束：`id` 为 `rb-<question_id>-v<version>`；`question_id` 指向目标库已 `approved` 题；`scoring_points` 的 `id` 从 `sp-01` 起连续且唯一；`points ≥ 0` 且 `total_points == sum(points)`；`basis_sources` 非空且指向库中已有 source；`status` 只允许 `draft`/`pending_review`（`approved` 只能由把关台流转产生）；`ai_info` 六键全填。

### 3.2 question_types.jsonl

字段（19 个，`additionalProperties: false`）：`id`、`name`、`subject`、`applicable_forms[]`、`knowledge_points[]`、`thinking_methods[]`、`question_signals[]`、`similarity_points{}`（`stem_structure`/`known_asked`/`key_conditions`/`asking_style`/`common_traps[]`）、`solution_flow[]`（`step`/`action`/`basis`/`pitfall`）、`pitfalls_and_norms{}`（`common_mistakes[]`/`normative_requirements[]`）、`difficulty_range{min,max}`、`exam_frequency`、`typical_question_ids[]`、`status`、`version`、`sources[]`、`ai_info`、`created_at`、`updated_at`。

S2 附加约束：`id` 为 `qt-phy-xb1-ch1-<slug>` / `qt-phy-xb1-ch2-<slug>`（示例用 `qt-sample-…`）；`knowledge_points` 全部指向库中已有节点；`typical_question_ids` ≥1 且全部指向已 `approved` 题；`sources` 非空且存在；`solution_flow` ≥3 步、`step` 从 1 连续；`difficulty_range.min ≤ max`；`status` 只允许 `draft`/`pending_review`。

### 3.3 question_links.jsonl

```json
{"question_id": "sample_q_solution_01", "rubric_id": "rb-sample_q_solution_01-v1", "question_types": ["qt-sample-phy-uniform-accel-solution"]}
```

- `question_id` 唯一，指向目标库已 `approved` 题；`rubric_id` 指向本包 rubric 且其 `question_id` 与之一致；`question_types` 指向本包或库中已有题型卡（可为空数组）。
- 导入时把题目 `rubric` 更新为 `{rubric_id, total_points, scoring_points}`（取 rubric 行）、`question_types` 更新为去重保序数组、`version += 1`、`updated_at` 更新；**不改** `stem`/`options`/`answer`/`analysis`/`content_hash`/`status`。
- 题目已有不同 `rubric_id` → `CONFLICT_EXISTING_RUBRIC`；已有内联 rubric 且 `rubric_id=null` → 允许补齐；已关联同一 rubric 且题型卡一致 → 幂等跳过。
- 每次实际更新写一条 `audit_logs`：`target_type="question"`、`action="link_content"`、`submitted_by="content-pack"`、`decision="not_applicable"`、`details={"rubric_id", "question_types"}`、`target_version=更新后的 version`。

## 4. 校验与导入（S2-A 实现后的命令）

```powershell
# 只校验（--db 只读，不迁移、不写库）
.\.venv\Scripts\python.exe tools/content_pack/validate_content_pack.py shared/import-templates/content-pack-v1/sample-content-pack --db <测试库路径>
# 试运行：完整校验 + 导入计划，不写库不写文件
.\.venv\Scripts\python.exe tools/content_pack/import_content_pack.py --package shared/import-templates/content-pack-v1/sample-content-pack --db <测试库路径> --dry-run
# 导入（单事务、幂等；写 draft，由把关台审核）
.\.venv\Scripts\python.exe tools/content_pack/import_content_pack.py --package shared/import-templates/content-pack-v1/sample-content-pack --db <测试库路径>
```

- 校验成功输出一行 JSON `{"ok": true, "errors": [], "counts": {"rubrics": 2, "question_types": 1, "question_links": 2}, "db_checked": true}`（未给 `--db` 时 `db_checked` 为 `false`；`--db` 只读，不迁移、不建库、不写库）；失败 `ok=false` 并带 `errors[{file,line,code,message}]`，退出码 1；`file` 为包内相对路径（manifest 错误为 `manifest.json`，数据库级错误为空串），`line` 为物理行号（1 起；非行级为 0），`message` 只含字段路径/规则，不含题干/答案/原文/字段值。
- 导入成功输出一行 JSON `{"ok": true, "dry_run": false, "imported": {"rubrics": 2, "question_types": 1, "question_links": 2, "audit_logs": 2}, "skipped": {"rubrics": 0, "question_types": 0, "question_links": 0}, "updated_questions": 2}`；重复导入时 `imported` 全 0、`skipped` 为 `{"rubrics": 2, "question_types": 1, "question_links": 2}`、`updated_questions` 为 0（不改 `version`、不写审计）。`--dry-run` 输出同一结构且 `dry_run: true`，其中 `imported`/`updated_questions` 为计划计数，不写库、不迁移、不建库/文件；失败输出 `{"ok": false, "errors": [...]}`，退出码 1。
- 稳定错误码：`PACKAGE_NOT_FOUND`、`MANIFEST_INVALID`、`UNSUPPORTED_FORMAT_VERSION`、`UNSAFE_PATH`、`COUNTS_MISMATCH`、`ENTITY_FILE_MISSING`、`INVALID_JSON`、`DUPLICATE_KEY`、`UNKNOWN_FIELD`、`SCHEMA_INVALID`、`DUPLICATE_ID`、`BROKEN_REF`、`TARGET_NOT_APPROVED`、`POINTS_MISMATCH`、`INVALID_STATUS`、`CONFLICT_EXISTING_RUBRIC`、`CONFLICT_EXISTING_ROW`、`SCHEMA_MISMATCH`（导入时 `PRAGMA table_info` 与迁移列清单不一致）、`IMPORT_FAILED`（事务内断言失败或兜底，已整体回滚）、`DATABASE_ERROR`（`--db` 不可读）、`VALIDATION_FAILED`（校验器兜底）。
- 示例包要配合 `sample-import/` 使用：先 `tools/import_template/import_entities.py --package shared/import-templates/sample-import --db <测试库路径> --files-dir <测试资产目录>`，再通过把关台把 3 道题审到 `approved`（`sample-import` 导入后是 `draft`，未 `approved` 的题会被 `TARGET_NOT_APPROVED` 拒绝；测试 `server/tests/test_content_pack.py` 用 member 提交 → admin 审核的 API 流程完成），然后校验/导入本示例包。**不要对真实本地库 `server/data/q1.db` 使用示例包**。
- 导入器只写 `--db` 指定 SQLite（目标库须已存在且可读；校验阶段 `--db` 只读，缺库/缺表直接失败，不新建库），不写仓库文件、不写 files-dir；真实包与本地库放 `corpus/s2/`、`server/data/`（gitignore），不入库。真实导入复用 `server/app/db` 的 `connect` + `apply_migrations`，单事务 `BEGIN IMMEDIATE`；`question_links` 只更新题目的 `rubric`/`question_types`/`version`/`updated_at` 并写一条 `action="link_content"` 审计，不改题干、选项、答案、解析、`content_hash`、`status`。

## 5. 与 q1-import-v1 的关系

| 包 | 用途 | 实体 |
| --- | --- | --- |
| q1-import-v1 | 导入新题/新节点/新出处/审计/图像 | sources、knowledge_nodes、knowledge_edges、questions、audit_logs（+ figures） |
| q1-content-v1 | 给已有题补 rubric、题型卡、关联 | rubrics、question_types、question_links |

S2 的前置锚点节点、prerequisite 边与新增出处仍走 q1-import-v1 增量包（`graph/`）；新题型条目 `new-question-types.jsonl` 是 S2 验收附件，不落库，字段见规范 08 第 4.6 节。审核流转统一由把关台（`/api/v1/reviews/...`，已支持 `rubric`、`question_type` 目标）。
