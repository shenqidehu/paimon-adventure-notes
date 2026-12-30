# 08 内容处理标准格式（q1-content-v1）

- 状态：accepted（2026-12-30 用户指示制定；S2 起执行）
- 版本：v1.0
- 日期：2026-12-30
- 负责人：Lead
- 关联：[规范 04 安全与隐私](04-security-and-privacy.md)、[规范 05 多 Agent 协作](05-multi-agent-collaboration.md)、[规范 06 开工与交接](06-session-startup-and-handoff.md)、[S2 准备清单](../plans/S2-PREP.md)、[S2 任务卡](../plans/TASK-S2-01.md)、[路线图 v1.4](../product/roadmap-v1.4.md)、[导入模板 q1-import-v1](../../shared/import-templates/README.md)、[内容补全包模板 q1-content-v1](../../shared/import-templates/content-pack-v1/README.md)、[rubric.schema.json](../../shared/schemas/rubric.schema.json)、[question_type.schema.json](../../shared/schemas/question_type.schema.json)、[question.schema.json](../../shared/schemas/question.schema.json)
- 适用范围：S2 样板内容——物理人教版 2019 选择性必修第一册**第一、二章**（第一章动量守恒定律 157 题、第二章机械振动 107 题，本地个人库已有 264 题）。S2 不处理第三、四章、疑难破、增分测评卷（2026-12-30 用户决定再缩范围）。后续章节沿用本格式，范围另定。

## 1. 目的与边界

一套格式管住“从已有题到可审核发布的内容”：

1. 给已有 264 题补**评分细则（rubric）**与**题型卡（question_types）**，不重导题目、不改题干/选项/答案/解析、不改 `content_hash`。
2. 统一批次目录、标识符、JSONL 字段、编写规则、校验门禁、审核留痕与验收口径，做到可程序校验、可人工复核、可回滚。
3. 只用两种包：
   - **q1-import-v1**（已有）：导入新实体（出处、知识节点、知识关系、题目、审计、图像）。S2 只用于新增前置锚点节点 / prerequisite 边 / 新增出处。
   - **q1-content-v1**（本规范新增）：给**已入库的题**补 rubric、题型卡与关联。三个必填实体：`rubrics.jsonl`、`question_types.jsonl`、`question_links.jsonl`。

边界：

- 原始资料 `D:\归档\资料` 只读；`corpus/`、`tools/data_prep/`、`server/data/`、`.cache/` 仅本地、已 gitignore、不入库。公开仓库只放本规范、模板与**自建示例**，不得出现真实题干、选项、答案、解析、图像字节或真实题目 ID 的清单。
- 评分细则与题型卡必须有依据（答案册解析 / 主书 / 课标 / 教材），不臆造；不把 AI 起草说成官方评分标准，不伪称用户逐题审核。
- 本地库是唯一事实来源；处理包是候选内容，经校验、导入（草稿）、把关台审核（member 提交、admin 决定、自审禁止）后才算 approved。

## 2. 标准处理流程（G0–G6）

| 阶段 | 输入 | 动作 | 产出 | 负责 | 出口条件 |
| --- | --- | --- | --- | --- | --- |
| G0 批次立项 | 本地库现状、S2 范围 | 定批次号、范围（第一、二章 264 题）、基线快照（题数/计数/哈希）；建账号：录入 member、审核 admin ≥2；先做一次备份 drill | `manifest.json`、基线记录 | Lead | 基线计数写入 `reports/validation.json`；备份 `ok: true` |
| G1 依据提取 | 主书/答案册（只读）、已有 `corpus/entities/`（只读） | 逐题核对题号、答案册页码、解析要点、分值（若有）；不自洽/缺依据的题登记 | `reports/evidence.md`（只写页/题号/要点，公开版不贴原文） | 内容处理 | 每道待补 rubric 的题有出处（source ID + 页码 + 题号） |
| G2 起草 | 依据、题集 | 写 rubric、题型卡、关联、新题型条目、锚点节点与 prerequisite 边；AI 起草标 `ai_info`；人工复核 | `entities/*.jsonl`、`new-question-types.jsonl`、`graph/` | 内容处理 | 每章 rubric 覆盖达标；题型卡 5–10 张；新题型 5–8 个；前置边覆盖达标 |
| G3 程序校验 | 处理包、目标库 | 跑 `tools/content_pack/validate_content_pack.py`（`--db` 只读校验引用）；修到 0 errors | `reports/validation.json` | 内容处理 / Lead | `ok: true`、0 errors |
| G4 独立抽检 | 处理包、原页/答案册 | Verifier 只读抽检：rubric 覆盖全部实验题 + 每章 ≥5 道计算题 + ≥20%；题型卡 100%；新题型 100%；错误登记并打回 | `reports/qa.md` | Verifier | 严重错误清零；一般错误修正后复验 |
| G5 导入与审核 | 校验通过包、本地库 | 先备份 → `import_content_pack.py --db server/data/q1.db`（单事务，写 draft）→ member 登录 `submit_review` → admin 登录 `decide`（非自审）→ approved；审计留痕 | 库内 rubrics / question_types / questions 关联、audit_logs | Lead + 账号 | rubric/题型卡全部 approved；题仍 approved；`content_hash` 不变 |
| G6 验收归档 | 库、API、备份 | 全链路 API 核对（题带 rubric 与题型卡、把关台可查）；只读备份/恢复 drill；写 S2 验收报告；更新 STATUS/CHANGELOG | `S2-ACCEPTANCE-REPORT.md`、`reports/qa.md` | Lead | 第 8 节验收口径全部通过；本地包留档不入库 |

批次目录（本地，`corpus/` 已 gitignore）：

```text
corpus/s2/<batch-id>/                 # 例：corpus/s2/s2-c12-20270114-01/
  manifest.json
  entities/
    rubrics.jsonl
    question_types.jsonl
    question_links.jsonl
  graph/                              # 可选：q1-import-v1 增量包（锚点节点 + prerequisite 边 + 出处）
    manifest.json
    sources.jsonl
    knowledge_nodes.jsonl
    knowledge_edges.jsonl
    questions.jsonl                   # 空文件（q1-import-v1 必填实体，可为空）
    audit_logs.jsonl                  # 空文件
  new-question-types.jsonl            # 可选：新题型条目（S2 不落库，验收附件）
  reports/
    evidence.md
    validation.json
    qa.md
```

批次号 `s2-c12-<yyyymmdd>-<nn>`；`<nn>` 从 01 递增。公开模板在 [shared/import-templates/content-pack-v1/](../../shared/import-templates/content-pack-v1/README.md)，其中 `sample-content-pack/` 全部自建。

## 3. 标识符与通用字段规则

| 对象 | 格式 | 示例（自建，非真实题） | 说明 |
| --- | --- | --- | --- |
| 已有题 | 沿用库内 ID，不重编号 | `sample_q_solution_01` | S2 不新建题、不改题干 |
| 评分细则 | `rb-<question_id>-v<version>` | `rb-sample_q_solution_01-v1` | 一题多版本：`v1`、`v2`…；同 `(question_id, version)` 唯一 |
| 采分点 | `sp-01`、`sp-02`…（两位序号，从 01 起连续） | `sp-01` | 每条 rubric 内唯一 |
| 题型卡 | `qt-phy-xb1-ch1-<slug>` / `qt-phy-xb1-ch2-<slug>` | `qt-sample-phy-uniform-accel-solution` | slug 小写字母/数字/连字符；同章 name 唯一 |
| 新题型条目 | `nt-phy-xb1-ch1-<slug>` / `nt-phy-xb1-ch2-<slug>` | `nt-sample-motion-graph` | 清单附件，不落库 |
| 前置锚点节点 | `kn-phy-anchor-<slug>` | `kn-phy-anchor-bx1-newton` | 必修一/必修二/初中光学基础锚点；带出处 |
| 知识关系 | `ke-prereq-<from_slug>-<to_slug>` | `ke-prereq-anchor-newton-momentum` | `relation_type=prerequisite`，from 是前置 |
| 出处 / 选必一节点 | 沿用 `src-phy-xb1-…`、`kn-phy-xb1-ch1-…`、`kn-phy-xb1-ch2-…` | — | 不重命名已有对象 |

通用规则：

- JSONL：UTF-8（优先无 BOM，容忍 BOM）、LF、一行一个 JSON 对象、空行跳过、无注释、无 `NaN`/`Infinity`、对象内无重复键；字段集合封闭（未知字段报错）。
- 时间：UTC ISO 8601 毫秒，如 `2027-01-14T00:00:00.000+00:00`。
- 数字：`points`/`total_points` 有限且 ≥ 0；整数不接受布尔。
- 文本：中文；公式用 LaTeX（行内 `$...$`、块级 `$$...$$`）；看不清标 `[ILLEGIBLE]`，不猜。
- `ai_info` 六键全必填：`generated`（bool）、`model`、`prompt_version`、`generated_at`、`validated`（bool|null）、`notes`。AI 起草：`generated=true` 且 `model`/`prompt_version`/`generated_at` 非空，人工复核后 `validated=true`；人工编写：`generated=false`，其余可为 null。`notes` 写依据与复核情况。
- 状态：导入包内 `status` 只允许 `draft` 或 `pending_review`；`approved`/`approved_with_changes`/`rejected`/`archived` 只能由把关台流转产生。

## 4. q1-content-v1 实体格式

### 4.1 manifest.json

| 字段 | 类型 | 必填 | 约束 |
| --- | --- | --- | --- |
| `format_version` | string | 是 | 固定 `q1-content-v1` |
| `name` | string | 是 | 非空批次名 |
| `subject` | string | 是 | 学科枚举（同 q1-import-v1 的 10 项；物理为 `physics`） |
| `description` | string | 否 | 说明 |
| `entities` | object | 是 | 只允许键 `rubrics`、`question_types`、`question_links`，三键必填；值为相对包根的非空路径，不得绝对、不得含反斜杠/`..`/`.`/空段 |
| `counts` | object | 否 | 只允许键 `rubrics`、`question_types`、`question_links`，值为 ≥0 整数；给出时须与文件实际行数一致 |

JSON Schema 见 [content-pack-v1/manifest.schema.json](../../shared/import-templates/content-pack-v1/manifest.schema.json)。

### 4.2 rubrics.jsonl

每行符合 [rubric.schema.json](../../shared/schemas/rubric.schema.json)（10 个字段，`additionalProperties: false`）。S2 附加约束：

| 字段 | 约束 |
| --- | --- |
| `id` | 按第 3 节 `rb-<question_id>-v<version>` |
| `question_id` | 必须指向目标库中已 `approved` 的题；不得为 null |
| `scoring_points` | ≥1 项；`id` 按 `sp-01` 起连续且唯一；`points` ≥0；`description`/`award_conditions` 非空；`deduction_conditions`/`norm_requirements` 可为 null |
| `total_points` | 必须等于 `sum(points)`；等于题目分值（原书未给分值的，按答案册/主书标注或按步骤合理赋分，并在 `ai_info.notes` 说明依据） |
| `basis_sources` | 非空；每项必须是目标库已有 `sources.id`（优先答案册题级/页级 source）；不臆造来源 ID |
| `status` | 只允许 `draft`/`pending_review` |
| `version` | ≥1；`(question_id, version)` 唯一；修订新建 `v+1`，旧版本保留（`archived` 由把关台流转） |
| `ai_info` | 六键全必填；规则见第 3 节 |

编写规则：

1. 采分点可独立判定：一步方程、一个物理量、一个结论、一个规范点各成一个点；计算题 2–6 个点，实验题 3–8 个点，选择/填空 1–2 个点（只判答案可 1 点）。
2. `award_conditions` 写“写出/得出…得 X 分”的可操作条件，不写“正确即可”。
3. `deduction_conditions` 写具体扣分（漏单位扣 1 分、未说明方向扣 1 分等）；无则 null。
4. `norm_requirements` 写公式/单位/有效数字/作图/文字规范；无则 null。
5. 依据答案册解析推导的 rubric，在 `ai_info.notes` 注明“依据答案册解析推导，非官方评分参考”；有官方评分参考时 `basis_sources` 指向对应 source。
6. 原书数据不自洽、答案存疑的题（本地 `corpus/README.md` 已登记遗留提示）不强行编写“确定”的 rubric：要么跳过并在 `reports/evidence.md` 登记，要么写 draft 并在 `ai_info.notes` 标明争议点，不得静默按错误数据赋分。
7. 一题当前生效版本 = 该 `question_id` 下 `version` 最大且 `status=approved` 的行；新版本未 approved 前不替换生效版本。

### 4.3 question_types.jsonl

每行符合 [question_type.schema.json](../../shared/schemas/question_type.schema.json)（19 个字段，`additionalProperties: false`）。S2 附加约束：

| 字段 | 约束 |
| --- | --- |
| `id` | 按第 3 节 `qt-phy-xb1-ch1-<slug>` / `qt-phy-xb1-ch2-<slug>` |
| `name` | 非空；同一章内唯一 |
| `subject` | `physics` |
| `applicable_forms` | 非空；取值 `choice`/`fill_blank`/`solution`/`experiment` |
| `knowledge_points` | ≥2 项（建议）；每项指向目标库已有 `knowledge_nodes.id`，优先本章节点 |
| `thinking_methods` | 非空；同章用词统一（在 `reports/evidence.md` 列出本章词表） |
| `question_signals` | ≥2 条具体题眼信号 |
| `similarity_points` | 五键全填：`stem_structure`、`known_asked`、`key_conditions`、`asking_style` 非空，`common_traps` ≥1 |
| `solution_flow` | ≥3 步；`step` 从 1 连续递增；`action`/`basis` 非空；`pitfall` 可为 null |
| `pitfalls_and_norms` | `common_mistakes` ≥1、`normative_requirements` ≥1 |
| `difficulty_range` | `min` ≤ `max`（枚举顺序 `basic` < `medium` < `gaokao_final` < `qiangji_reference` < `extension`） |
| `exam_frequency` | `high`/`medium`/`low`/`unknown` |
| `typical_question_ids` | ≥1 项（建议 2–3）；每项指向目标库已 `approved` 题，且属于本章 |
| `sources` | 非空；每项指向目标库已有 `sources.id` |
| `status` | 只允许 `draft`/`pending_review` |
| `version` | ≥1；同 id 重建时 `version+1`（新版本经审核后生效） |
| `ai_info` | 六键全必填；规则见第 3 节 |

编写规则：题型卡从审核题集归纳（每章 5–10 张），不把单题硬套成一张卡；`question_signals` 写题干中可观察的条件/关键词/设问方式；`solution_flow` 每一步可照做；`pitfalls_and_norms` 来自答案册解析与题集共性；`sources` 指向答案册/主书页级 source 或自建归纳来源（`self_authored`，需在库中先有 source）。

### 4.4 question_links.jsonl

给已有题建立/更新关联，每题一行：

```json
{"question_id": "sample_q_solution_01", "rubric_id": "rb-sample_q_solution_01-v1", "question_types": ["qt-sample-phy-uniform-accel-solution"]}
```

约束与导入语义：

1. `question_id` 必须存在于目标库且 `status=approved`；每题最多一行（`question_id` 唯一）。
2. `rubric_id` 必须指向**本包** `rubrics.jsonl` 的一行，且该行 `question_id` 等于本行 `question_id`。
3. `question_types` 为字符串数组（可为空），每项指向本包或目标库已有题型卡；导入时去重、保序。
4. 导入时更新题目：`questions.rubric = {"rubric_id": <rubric.id>, "total_points": <rubric.total_points>, "scoring_points": <rubric.scoring_points>}`（与 rubric 行一致）；`questions.question_types = <去重后的数组>`；`questions.version = version + 1`；`questions.updated_at = 导入时刻`。**不改** `stem`/`options`/`answer`/`analysis`/`content_hash`/`status`。
5. 若题目已有 `rubric_id` 非空且与 `rubric_id` 不同 → `CONFLICT_EXISTING_RUBRIC`，不覆盖；若已有内联 rubric 且 `rubric_id=null` → 视为补齐，允许替换；若已关联同一 rubric 且 `question_types` 一致 → 幂等 skip（不改 version、不写审计）。
6. 每次实际更新写一条 `audit_logs`：`id="aud-"+uuid4().hex`、`target_type="question"`、`target_id=question_id`、`action="link_content"`、`submitted_by="content-pack"`、`reviewed_by=null`、`decision="not_applicable"`、`comment=null`、`details={"rubric_id": …, "question_types": [...]}`、`target_version=更新后的 version`、`created_at=导入时刻`。不触发审核流转。

### 4.5 配套实体（沿用 q1-import-v1）

- 新增前置锚点节点、prerequisite 边、新增出处走 q1-import-v1 增量包（`graph/`）：字段、校验、导入语义与 [shared/import-templates/README.md](../../shared/import-templates/README.md) 完全一致（包内引用闭合：边两端节点、节点/边的 `sources` 必须在包内；已有对象放同行内容会按 `skipped` 跳过）。
- 锚点节点 `node_type=knowledge_point`，`volume` 写所属册（如 `人教版 必修第一册`），`teaching_path=normal`，`curriculum_basis`/`textbook_mapping` 只写有依据的内容，无依据留空数组并注明；`status` 导入包内为 `draft`（或按 q1-import-v1 示例 `draft`，由把关台审核）。
- 边：`relation_type=prerequisite`，`from_node_id`=前置（锚点或章内先修节点），`to_node_id`=后置（第一、二章节点）；不把必修三设为选必一前置。
- 题目、审计、图像在 `graph/` 中为空文件；S2 不新增题目。
- 审核流转：把关台已有 `rubric`、`question_type` 两类目标（`/api/v1/reviews/...`），流转写 `audit_logs`。

### 4.6 new-question-types.jsonl（S2 附件，不落库）

每行一个对象，字段：`id`、`title`、`chapter`（`ch1`/`ch2`）、`source_question_ids`（≥1，已 approved 题）、`new_where`、`test_what`、`how_to_solve`、`related_question_type_ids`（指向已 approved 题型卡）、`sources`、`status`（`draft`/`approved`，由内容审核记录）、`ai_info`、`created_at`、`updated_at`。S2 交付 5–8 个（第一、二章合计），按“新在哪 / 考什么 / 怎么做”三段写；不新造题，从已审核题中选编。S3 卷轴工坊建表后再入库。

## 5. 第一、二章内容口径（S2）

### 5.1 覆盖与优先级

| 项 | 第一章 动量守恒定律 | 第二章 机械振动 | 合计 |
| --- | --- | --- | --- |
| 已有题（approved） | 157（solution 32 / experiment 11 / choice 114） | 107（solution 16 / experiment 8 / choice 81 / fill_blank 2） | 264（solution 48 / experiment 19 / choice 195 / fill_blank 2） |
| rubric 必做 | 全部 solution 32 + experiment 11 = 43 | 全部 solution 16 + experiment 8 = 24 | 67 |
| 补足审核题至 ≥30 | 43 已达标（目标 30–50） | 24 + 选择/填空 ≥6 = 30 | ≥73 |
| 题型卡 | 5–10 张 | 5–10 张 | 10–20 张 |
| 新题型条目 | — | — | 5–8 个 |

- “审核题”= 本 S2 完成 rubric 并经把关台 `approved` 的题；已有 264 题此前已 `approved`，不重复计为新增题。
- 选择题 rubric 可为简版（1–2 个采分点：答案 + 关键理由/规范）；填空/实验按实际采分。
- 必做实验：第一章“验证动量守恒定律”（该章实验讲，experiment 11 题）；第二章“用单摆测量重力加速度”（该章实验讲，experiment 6 题；另 2 道实验题在综合拔高练，按实际题号纳入）。

### 5.2 题型卡草案（每章 5–10 张，S2 定稿可调整名称，id 前缀固定）

| 章 | 题型卡（草案名） | 主要形式 | 核心知识点/题源方向 |
| --- | --- | --- | --- |
| 第一章 | 动量与动量定理的应用 | choice/solution | 动量、冲量、动量定理；对应讲次与专题强化练中的流体模型题 |
| 第一章 | 动量守恒定律的判断与计算 | choice/solution | 守恒条件、系统选取、参考系；对应讲次 |
| 第一章 | 弹性碰撞与非弹性碰撞 | solution | 碰撞分类、动量能量联立；对应讲次 |
| 第一章 | 反冲、人船与爆炸模型 | solution | 反冲、人船位移、爆炸；对应讲次与专题强化练 |
| 第一章 | 动量与能量综合（力学三大观点） | solution | 多过程、功能关系与动量；专题强化练与综合拔高练 |
| 第一章 | 临界极值与多过程问题 | solution | 临界条件、极值、类碰撞；对应专题强化练 |
| 第一章 | 流体/连续体动量模型（微元法） | choice/solution | 微元、流体柱模型；专题强化练与综合拔高练 |
| 第一章 | 实验：验证动量守恒定律 | experiment | 装置、操作、数据处理、误差；实验讲 |
| 第二章 | 简谐运动的图像与表达式 | choice/solution | 振动图像、位移-时间关系、相位；对应讲次与专题强化练 |
| 第二章 | 简谐运动的回复力与能量 | choice/solution | 回复力、加速度、能量转化；对应讲次 |
| 第二章 | 单摆周期与等效单摆 | choice/solution | 周期公式、等效摆长/重力加速度；对应讲次与专题强化练 |
| 第二章 | 实验：用单摆测量重力加速度 | experiment | 摆长测量、计时、数据处理、误差；实验讲 |
| 第二章 | 受迫振动与共振 | choice | 驱动力频率、共振曲线、应用；对应讲次 |
| 第二章 | 弹簧振子与竖直方向简谐运动 | solution | 平衡位置、回复力、对称性；对应讲次及综合题 |
| 第二章 | 振动图像与多解/对称性 | choice/solution | 图像互判、周期多解、对称性；专题强化练与综合拔高练 |
| 第二章 | 简谐运动与力学综合 | solution | 牛顿定律、能量、动量与振动综合；综合拔高练与本章复习提升 |

### 5.3 新题型条目（5–8 个，第一、二章合计）

候选方向（从已审核题选编，不新造题）：动量与能量综合、流体/微元动量模型、实际情境中的碰撞与安全、反冲/火箭/人船实际情境、振动图像与波动图像综合（限第一、二章已有题）、等效单摆、共振与受迫振动应用、实验设计与误差分析。每条按 `new_where`（新在哪）、`test_what`（考什么）、`how_to_solve`（怎么做）写，挂 `source_question_ids` 与 `related_question_type_ids`。

### 5.4 prerequisite 与教学路径

- 锚点节点按第一、二章实际前置需要建，不臆造：必修一（运动的描述、匀变速直线运动、相互作用、牛顿运动定律）、必修二（曲线运动/抛体运动、圆周运动、机械能守恒定律）、初中光学基础（仅当第二章光学相关题需要时；本册第一、二章为力学与振动，不强行挂光学）；每条锚点带出处（课标/教材摘要或自建说明）。
- 覆盖：第一、二章每个 `knowledge_point` 节点（不含章节点）至少 1 条 prerequisite 边来自锚点或章内先修节点；每章覆盖率 ≥80%（按节点数计，S2 验收按实际清单核对）。
- 边方向 `from=前置 → to=后置`；不把必修三设为选必一前置。
- 教学路径：本地库创建物理配置并 apply——`人教版 选择性必修第一册` normal、`人教版 必修第三册` skip、`人教版 选择性必修第二册` pending（按 `shared/samples/teaching-paths/physics-senior.json`，含无空格变体 3 条兼容规则）；apply 结果写验收报告。

### 5.5 审核与留痕

- 账号：首个注册用户为 admin；S2 另建至少 1 个 admin 审核者与 1 个 member 录入者；`reviewed_by` 写真实账号标识，不写“user”冒称用户审核；不伪称用户逐题审核。
- 状态机：`draft → pending_review → approved / approved_with_changes / rejected`；下架 `archived`；自审禁止（提交人不能审核自己提交的条目）。
- 审计：把关台每次流转写 `audit_logs`；`question_links` 导入写 `link_content`（`decision=not_applicable`）；导入器不代替审核。
- 备份：导入前与审核后各做一次 `tools/backup_restore.py drill`（或 backup+verify），备份到 `.cache/backups/` 等本地目录，不入库。

## 6. 程序校验门禁（S2-A 实现）

| 编号 | 检查 | 稳定错误码（建议） |
| --- | --- | --- |
| V01 | manifest 结构、`format_version=q1-content-v1`、entities 路径安全、counts 与行数一致 | `MANIFEST_INVALID`、`UNSUPPORTED_FORMAT_VERSION`、`UNSAFE_PATH`、`COUNTS_MISMATCH` |
| V02 | JSONL 语法、重复键、未知字段、类型/枚举/范围 | `INVALID_JSON`、`DUPLICATE_KEY`、`UNKNOWN_FIELD`、`SCHEMA_INVALID` |
| V03 | rubrics 行符合 rubric.schema.json；question_types 行符合 question_type.schema.json | `SCHEMA_INVALID` |
| V04 | 各文件内 ID 唯一；`question_links.question_id` 唯一 | `DUPLICATE_ID` |
| V05 | 引用闭合（`--db`）：rubric.question_id 存在且 approved；basis_sources 存在；question_type.knowledge_points / typical_question_ids / sources 存在且典型题 approved；link 的题/rubric/题型卡存在且 rubric 归属一致 | `BROKEN_REF`、`TARGET_NOT_APPROVED` |
| V06 | 分值：`points≥0`、`sp` id 唯一、`sum(points)==total_points` | `POINTS_MISMATCH` |
| V07 | 导入包 status 只允许 draft/pending_review | `INVALID_STATUS` |
| V08 | 版本/冲突：同 `(question_id, version)` 不重复；库内已存在同 id 内容一致 → skip，不同 → 冲突；题目已有不同 `rubric_id` → 冲突 | `CONFLICT_EXISTING_ROW`、`CONFLICT_EXISTING_RUBRIC` |
| V09 | 导入后：`content_hash` 不变、题仍 approved、关联与 rubric 一致、审计已写 | 导入后断言，失败整体回滚 `IMPORT_FAILED` |
| V10 | dry-run 不写库不写文件；单事务；幂等重跑全部 skip | 测试覆盖 |

- 报告只含 `file`/`line`/`code`/`message` 与计数，不回显题干、答案、解析、原文；退出码 0/1。
- 校验器与导入器：`tools/content_pack/validate_content_pack.py`、`tools/content_pack/import_content_pack.py`（标准库 + `sqlite3`，复用 `server/app` 的迁移与错误约定；`--db` 只读校验不迁移）。

## 7. 验收口径（S2，2026-12-30 缩范围后）

| 项 | 口径 |
| --- | --- |
| rubric | 第一、二章 `approved` 的 rubric 覆盖全部 solution+experiment 67 题；第一章审核题 ≥43（目标 30–50 区间内）；第二章审核题 ≥30（24 + 选择/填空 ≥6）；合计 ≥73；必做实验（验证动量守恒定律、用单摆测量重力加速度）全覆盖 |
| 题型卡 | 每章 5–10 张 `approved`；每张 `typical_question_ids` ≥1 且为已 approved 题；`knowledge_points` ≥2 且存在 |
| 新题型 | 5–8 个条目（第一、二章合计），`new_where`/`test_what`/`how_to_solve` 完整，`source_question_ids` 已 approved |
| prerequisite | 每章 `knowledge_point` 节点覆盖率 ≥80%；无必修三前置；锚点节点与边经审核 |
| 教学路径 | 本地库物理配置已创建并 apply，选必一 normal、必修三 skip、选必二 pending |
| 数据完整性 | 264 题仍 `approved`；`content_hash` 无变化；rubric/question_types 全部 approved；`PRAGMA integrity_check`/`foreign_key_check` 通过 |
| 校验与抽检 | 校验器 0 errors；Verifier 抽检通过（rubric 全部实验题 + 每章 ≥5 道计算题 + ≥20%；题型卡 100%；新题型 100%） |
| 全链路 | 先备份 → 导入 → member 提交 → admin 审核 → API 可读题目带 rubric/question_types → 恢复演练通过；`S2-ACCEPTANCE-REPORT.md` 完成 |
| 安全 | 公开仓库/文档/模板无真实题干、答案、图像、真实题目 ID 清单、密钥、本机个人信息；本地包不入库 |

## 8. 自建示例

模板与示例：[shared/import-templates/content-pack-v1/](../../shared/import-templates/content-pack-v1/README.md)（`manifest.schema.json`、`sample-content-pack/`）。示例基于 `sample-import/` 的 3 道自建短题（匀变速直线运动位移）：2 条 rubric（解答题、实验题各 1）、1 张题型卡、2 条 question_links；全部自建，不含任何用户素材或真实题目。

## 9. 变更记录

| 版本 | 日期 | 说明 |
| --- | --- | --- |
| v1.0 | 2026-12-30 | 用户指示制定“处理的标准格式”，配合 S2 任务卡与样板缩为物理选必一第一、二章：定义 q1-content-v1 内容补全包（rubrics / question_types / question_links）、编写规则、G0–G6 流程、校验门禁与验收口径；模板与自建示例放 `shared/import-templates/content-pack-v1/` |
