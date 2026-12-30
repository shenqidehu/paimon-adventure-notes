# S2 验收报告（物理选必一第一、二章样板内容与全链路）

- 日期：2026-12-30 建卡开工；2026-12-31 完成真实本地库内容处理、导入与审核（S2-C/S2-D）、S2-V 独立复核与修订闭环
- 任务卡：[TASK-S2-01](TASK-S2-01.md)；规范：[规范 08](../standards/08-content-processing-format.md)、[内容补全包模板](../../shared/import-templates/content-pack-v1/README.md)
- 批次：`corpus/s2/s2-c12-20261230-01/`（本地、gitignore、不入库、不对外分发）
- 结论：**S2-C 文件处理、S2-D 导入审核、S2-V 独立复核（必须修复项已修订并复验关闭）与 S2-E 文档同步全部完成，S2 任务卡置 done。** 已按用户 2026-12-31 指示提交推送 `origin main`（`3ad33ca`，`2d7281f..3ad33ca`；推送记录见 STATUS 交接日志）。

> 隐私边界：本报告只写统计、流程、账号标识与验证结果；**不写**真实题干、选项、答案、解析、图像、真实题目 ID 清单或本机个人信息。真实题目、内容包、报告明细（`reports/evidence.md`、`reports/validation.json`、`reports/qa.md`）与备份仅存本地 `corpus/s2/`、`.cache/`（均已 gitignore）。

## 1. 结论摘要

| 项 | 结果 |
| --- | --- |
| 内容包校验（q1-content-v1） | `ok: true`、0 errors、counts `rubrics 75 / question_types 16 / question_links 75`（不带库与 `--db` 只读两种均通过） |
| graph 增量包校验（q1-import-v1） | `ok: true`、0 errors：sources 118、knowledge_nodes 98、knowledge_edges 85、questions 0、audit_logs 0、figures 0 |
| rubric | **75 条 approved**：第一章 43（solution 32 + experiment 11，全部 solution+experiment 43 题覆盖）；第二章 32（solution 16 + experiment 8 + choice 6 + fill_blank 2）；合计 67 道 solution+experiment 全部覆盖 + 第二章 8 道选择/填空简版 |
| 题型卡 | **16 张 approved**（每章 8 张）；`typical_question_ids` 均指向本章已 approved 题、`knowledge_points` ≥2 且存在、`sources` 为典型题答案册题级出处；schema 校验 16/16 |
| 新题型附件 | **7 条**（ch1 4、ch2 3），`new-question-types.jsonl` 不落库；三段（新在哪/考什么/怎么做）完整，`source_question_ids` 均为已 approved 题，关联本批题型卡 |
| 前置锚点 | **15 个 approved**（必修一 6、必修二 8、初中物理浮力 1），自建归纳出处 1 条 approved |
| prerequisite 边 | **85 条**（锚点→章内 22 条、章内先修→章内 63 条）；覆盖第一、二章全部 **75/75（100%）** `knowledge_point` 节点；无必修三前置；另有 8 条锚点到方法节点的先修边 |
| 题目数据完整性 | 264 题仍全部 `approved`；**264/264 `content_hash` 与导入前基线一致**；仅 75 题被关联的 `rubric`/`question_types`/`version`/`updated_at` 四列变化；题干、选项、答案、解析、知识点、出处、难度等未改 |
| 导入 | 内容包：rubrics 75、question_types 16、question_links 75、audit_logs 75、updated_questions 75；graph：sources +1、knowledge_nodes +15、knowledge_edges +85，已有 117 sources / 83 nodes 幂等 skip；二次导入全部 skip |
| 审核 | 107 个目标（75 rubric + 16 题型卡 + 15 锚点节点 + 1 自建出处）全部经把关台 `submit_review`（member）→ `approve`（另一 admin）为 `approved`；无自审。审核后按 S2-V 独立复核修订 rubric 5 条、题型卡 9 张、题目关联 1 条、锚点描述 1 个（另新题型附件 3 条），写 22 条勘误审计（首轮修订 21 条 + 二次复验修复 1 条）；状态/version/分值未变 |
| 教学路径 | 物理配置 1 条（`tp_000fd95b92b54f1db6b87ad2c697c142`，`is_default=true`）已创建并 apply：选必一 normal、必修三 skip、选必二 pending（含 3 条无空格变体规则） |
| 备份 / 恢复 | 导入前备份、审核后备份均 `ok: true`、`verify ok: true`；审核后 `drill ok: true`，恢复库 counts 与源一致、5 个 blob 哈希一致、`source_unchanged: true`；恢复库 API 读回与当前库一致 |
| 数据库完整性 | `PRAGMA integrity_check` = ok；`PRAGMA foreign_key_check` 0 行 |
| 全量测试 | `3115 passed in 485.31s`（本轮未改代码/测试）；`ruff check` / `ruff format --check` 通过；见第 11 节 |

计数总览（本地库导入前 → 导入审核后 → 复核修订后）：questions 264 → 264 → 264；rubrics 0 → 75 → 75；question_types 0 → 16 → 16；knowledge_nodes 141 → 156 → 156；knowledge_edges 139 → 224 → 224；sources 645 → 646 → 646；audit_logs 264 → 554 → **576**（审核/关联/教学路径 290 + 勘误修订 22）；users 0 → 3 → 3；teaching_paths 0 → 1 → 1；assets 5 → 5 → 5；figures 5 → 5 → 5。

## 2. 验收口径对照（规范 08 第 7 节）

| 项 | 口径 | 结果与证据 |
| --- | --- | --- |
| rubric | 第一、二章 approved rubric 覆盖全部 solution+experiment 67 题；第一章审核题 ≥43；第二章 ≥30（24 + 选择/填空 ≥6）；合计 ≥73；必做实验全覆盖 | 达标：75 条 approved；第一章 43（32 solution + 11 experiment）、第二章 32（16 solution + 8 experiment + 6 choice + 2 fill_blank）；第一、二章实验题 11+8 全部覆盖（含两章实验讲的必做实验） |
| 题型卡 | 每章 5–10 张 approved；typical ≥1 且已 approved；knowledge_points ≥2 且存在 | 达标：每章 8 张，16 张 approved；typical 全部指向本章 approved 题；knowledge_points 全部存在且 ≥2；schema 校验 16/16（`reports/validation.json`） |
| 新题型 | 5–8 条，三段完整，source_question_ids 已 approved，related 指向已 approved 题型卡 | 达标：7 条（ch1 4、ch2 3）；source 题均为 approved；related 指向本批已 approved 题型卡；为验收附件不落库 |
| prerequisite | 每章 knowledge_point 节点覆盖率 ≥80%；无必修三前置；锚点节点与边经审核 | 达标：75/75 = 100%；from 锚点 22 条 + 章内先修 63 条；锚点 volume 为必修第一册/必修第二册/初中物理，无必修三；15 锚点与自建出处经把关台 approved；知识边表无 status 列（q1-import-v1 关系入库即生效，经校验器与独立复核） |
| 教学路径 | 本地库物理配置已创建并 apply，选必一 normal、必修三 skip、选必二 pending | 达标：配置 1 条 `is_default=true`，9 条 volume_rules 覆盖三种写法；apply `applied: 0, unchanged: 155`（节点原均为 normal），选必一 141 节点 normal；配置行 version 1 → 2 |
| 数据完整性 | 264 题仍 approved；content_hash 无变化；rubric/question_types 全部 approved；integrity/foreign_key 通过 | 达标：基线库逐列比对（`baseline_compare`）：questions 仅四列变化；`content_hash` 264/264 相同；rubrics 75 approved、question_types 16 approved；integrity ok、FK 0 |
| 校验与抽检 | 校验器 0 errors；Verifier 抽检通过（全部实验题 + 每章 ≥5 计算题 + ≥20%；题型卡 100%；新题型 100%） | 校验器 0 errors；独立复核见第 8 节（`corpus/s2/s2-c12-20261230-01/reports/qa.md`） |
| 全链路 | 先备份 → 导入 → member 提交 → admin 审核 → API 可读带 rubric/question_types → 恢复演练 | 达标：备份（pre-import）→ 导入 → 审核 → API 核对 → 备份（post-review）→ drill → 恢复库 API 核对；见第 5–7 节 |
| 安全 | 公开仓库/文档/模板无真实题干、答案、图像、真实题目 ID 清单、密钥、本机个人信息；本地包不入库 | 达标：本轮只新增本地 `corpus/s2/` 与 `.cache/`（gitignored）及 `docs/plans` 文档；内容包真实题目数据仅本地；公开模板与自建示例未改；账号密码仅存 `.cache/s2_accounts.json`（不入库、不写入本报告） |

## 3. 范围与边界

- 样板：物理人教版 2019 选择性必修第一册第一、二章本地库 264 题（第一章 157：choice 114/solution 32/experiment 11；第二章 107：choice 81/solution 16/experiment 8/fill_blank 2），全部已 approved。
- 不做：不新建/不重导题目；不改题干、选项、答案、解析、content_hash、题目 status；第三、四章、疑难破、增分测评卷不在本轮；不改服务端代码（S2-A/B 已完成，本轮未改 `server/`、`tools/`、`shared/`）；不创建 git commit/push；不读 `D:\归档\资料` 原件。
- 原始资料只读：本轮未读仓库外资料原件；依据为本地库中已转写的题干、答案、解析步骤、审理备注与题级出处（答案册/主书），属个人本地学习使用（`usage_scope=local_only`）。
- 如实标注：全部 rubric/题型卡/新题型/锚点均为 **AI（Lead 与子代理）起草或归纳，未经人工逐题复核**（`ai_info.generated=true`、`validated=false`）；rubric 为「依据答案册解析推导，非官方评分参考」；原书未标注分值，按小问/要点合理赋分并逐题在 notes 注明依据。审核为本地 admin 账号经把关台 API 执行（见第 6 节），**不伪称用户逐题人工审核**。

## 4. 本轮产出清单

本地（gitignored，不入库）：

- `corpus/s2/s2-c12-20261230-01/manifest.json`（q1-content-v1，counts 75/16/75）
- `entities/rubrics.jsonl`（75 行）、`entities/question_types.jsonl`（16 行）、`entities/question_links.jsonl`（75 行）
- `graph/`：`manifest.json`、`sources.jsonl`（118：自建归纳 1 + 携带已有页级出处 117）、`knowledge_nodes.jsonl`（98：自建锚点 15 + 携带已有节点 83 = 75 knowledge_point + 6 method + 2 章节点）、`knowledge_edges.jsonl`（85 条 prerequisite）、`questions.jsonl` 与 `audit_logs.jsonl`（空）
- `new-question-types.jsonl`（7 条，附件不落库）、`teaching-path.json`（物理教学路径配置，apply 用）
- `reports/evidence.md`（依据提取、逐题依据、风险/OCR 待核登记、赋分依据、词表）、`reports/validation.json`（校验/导入/审核/API/基线/备份记录）、`reports/qa.md`（独立复核）
- `.cache/backups/s2-pre-import-20261231-01.zip`（导入前备份）、`.cache/backups/s2-post-review-pre-amend-20261231-01.zip`（审核后、修订前备份）、`.cache/backups/s2-post-review-20261231-01.zip`（修订后最终备份）、`.cache/s2_drill/s2-final-20261231-02/`（修订后最终恢复演练）；`.cache/backups/s2-post-review-pre-n1fix-20261231-01.zip`（二次复验修复前备份）；`.cache/s2_accounts.json`（本地账号，密码仅本地）；`.cache/s2_work/*`（工作底稿、子代理草稿、复核报告 `verify_*.md`、修订清单 `amend_plan.json`、`amends_applied.json`、核对 JSON）

仓库文档（Lead）：新增本报告 `docs/plans/S2-ACCEPTANCE-REPORT.md`；更新 `docs/plans/TASK-S2-01.md`、`docs/plans/STATUS.md`、`CHANGELOG.md`（及所需 S2-PREP/START-HERE 摘要）。S2-A/B 代码与测试为前序已完成产出（`tools/content_pack/`、`server/app/{api,repositories,schemas}/{rubrics,question_types}.py`、`server/tests/test_content_pack.py`、`test_s2_content_api.py`、`test_s2_acceptance.py`），本轮未改。

## 5. G0–G6 执行流水

| 阶段 | 执行 | 结果 |
| --- | --- | --- |
| G0 基线 | 2026-12-30 技术准备阶段已完成真实库只读备份演练（`.cache/s2_drill/g0-20261230/`）；本轮以其恢复库为导入前基线 | 基线 counts 264/0/0/141/139/645/264/0/0/5/5（questions/rubrics/question_types/knowledge_nodes/knowledge_edges/sources/audit_logs/users/teaching_paths/assets/figures）；备份 `ok: true` |
| G1 依据 | 导出 75 道题工作底稿（题干、选项、答案、解析步骤、AI 审理备注、可用题级 source），只写 `.cache/s2_work/` | 75/75 有题级出处（答案册 + 主书）；风险/OCR 提示逐题进入 `reports/evidence.md` |
| G2 起草 | 12 个子代理分组精读起草 rubric（每组 6–8 题，逐组自检 PASS）；Lead 归纳 16 张题型卡、7 条新题型、15 锚点 + 85 先修边并生成 graph | 草稿 75 条；每行字段/采分点/分值/ai_info 自检 PASS；graph 设计覆盖 75/75 |
| G3 校验 | `tools/content_pack/validate_content_pack.py <pack>` 与 `--db server/data/q1.db`（只读）；`tools/import_template/validate_import_package.py graph/` | 0 errors（见第 1 节）；`reports/validation.json` |
| G4 抽检 | 独立复核子代理 verifier-s2-rubrics（实际抽检 43/75 = 57.3%：全部 19 道实验题 + 21 道计算题 + 3 道选择/填空）与 verifier-s2-cards（题型卡 100%、新题型 100%、锚点/边/覆盖 100%） | 发现必须修复 1 + 4 项（另一般问题与建议）→ Lead 修订 → 二次复验（见第 8 节与 `reports/qa.md`） |
| G5 导入审核 | 备份（pre-import）→ `tools/content_pack/import_content_pack.py --package corpus/s2/s2-c12-20261230-01 --db server/data/q1.db`（先 `--dry-run`）→ `tools/import_template/import_entities.py --package corpus/s2/s2-c12-20261230-01/graph --db server/data/q1.db --files-dir server/data/files`（先 `--dry-run`）→ 建账号 → member 提交 → admin2 审核 `approved` → 教学路径创建与 apply | 导入计数见第 1 节；107/107 approved；审核留痕与复核修订见第 6、8 节 |
| G6 验收 | API 全链路核对（真实库与恢复库）、基线逐列比对、备份 verify、drill、完整性检查 | 见第 1、7 节与 `reports/validation.json` |

## 6. 账号与审核留痕（本地库，如实记录）

| 账号（本地库 users） | 角色 | 标识 | 说明 |
| --- | --- | --- | --- |
| `s2_admin_01` | admin | `usr_acb5c45c3bc141b6adef62e68a73b34f` | 本地库首位注册用户，自动获得 admin；创建教学路径配置并 apply |
| `s2_admin_02` | admin | `usr_2152ec1dfbc64dfbbc6936a5d5f692c0` | 注册后由本地库直接 SQL 将 `users.role` 提升为 admin（仅角色列）；本次审核人 |
| `s2_member_01` | member | `usr_3af7b8631816438c8fb309a4bfbb6e09` | 本次提交人 |

- 密码为本地随机生成的强口令，仅存 `.cache/s2_accounts.json`（gitignore），不写入本报告、日志或仓库。
- 审核流水：`s2_member_01` 对 107 个目标 `POST /api/v1/reviews/{target_type}/{target_id}/submit` → 状态 `pending_review`、审计 `action=submit_review, decision=pending`；`s2_admin_02`（另一 admin）对 107 个目标 `POST .../decide` `{"decision":"approved"}` → `approved`、审计 `action=approve, decision=approved, reviewed_by=usr_2152…`。`submitted_by` 107 条均为 member 的 `usr_3af7…`；107 条 `reviewed_by` 均为 admin2 的 `usr_2152…`，无自审。
- 审核留痕：`audit_logs` 经导入审核后 554 条 = 原有 264（questions approve）+ 新增 290：`submit_review` 107（rubric 75、question_type 16、knowledge_node 15、source 1）、`approve` 107（同四类）、`link_content` 75（question，`submitted_by=content-pack`、`decision=not_applicable`、`target_version` = 题目更新后 version 2）、`apply_teaching_path` 1（`target_type=other`、`decision=not_applicable`）。复核修订另追加 **22 条勘误审计**（`submitted_by=lead-s2-content`、`reviewed_by=NULL`、`decision=not_applicable`）：rubric `amend_after_review` 5、question `sync_rubric_embed_after_amend` 5、question_type `amend_after_review` 10（首轮 9 + 二次复验修复 1）、question `amend_link_after_review` 1、knowledge_node `amend_after_review` 1；最终 `audit_logs` **576** 条。原审核审计 290 条未改。
- 版本变化：rubrics 75 条均 `version=3`（导入 v1 → submit +1 → decide +1）；question_types 16 条均 `version=3`；锚点节点 15 个均 `version=3`；被关联题目 75 道 `version` 1 → 2；原有 141 节点/645 出处/139 边均未改（版本仍 1 或原值）。复核修订不改 status/version/分值/哈希（仅改字段内容与 updated_at，并写勘误审计）；二次复验发现并修复一处修订引入的易错提醒文字重复（包/库同步）。
- 授权来源：用户 2026-12-30 指示建 S2 任务卡与标准格式、2026-12-31 指示按更新后的技术文档重新开工处理本地物理数据；审核操作由 Lead 以本地 admin 账号经把关台 API 完成，**不是用户本人逐题人工审核**；rubric 与题型卡内容为 AI 起草/归纳（`validated=false`），报告与审计注释如实写明。独立复核由两个只读复核子代理（同一模型独立会话，非人工复核）执行；修订由 Lead 执行并由原复核子代理复验，结论见第 8 节。

## 7. 数据完整性与 API 核对

基线比对（当前库 vs `.cache/s2_drill/g0-20261230/restored/q1.db`，只读）：

- questions：264/264 `content_hash` 相同；变化列仅 `rubric` 75、`question_types` 75、`version` 75、`updated_at` 75；`stem`/`options`/`answer`/`analysis`/`status`/`question_form`/`subject`/`difficulty`/`knowledge_points`/`sources`/`ai_info` 等零变化；未关联的 189 题完全不变。
- sources：新增 1（自建归纳，approved）、已有 0 改；knowledge_nodes：新增 15（锚点 approved，version 3；其中 1 个锚点描述经复核清理零宽空格）、已有 141 个 0 改；knowledge_edges：新增 85（prerequisite）、已有 139 个 0 改；audit_logs：新增 312（审核/关联/教学路径 290 + 勘误修订 22）、已有 264 条 0 改；assets/figures/jobs 未变；users 0 → 3；teaching_paths 0 → 1。
- 题面 `content_hash` 与 `corpus/entities/questions.jsonl` 原文件不一致（75 + 189 条）：这是 S1 已登记的历史差异——`corpus` 保存旧口径哈希，库内为 `--rehash` 重算后的现行 D5 口径；**本轮导入前后 264/264 与基线库完全一致**，本轮未改任何哈希。
- `PRAGMA integrity_check` = ok；`PRAGMA foreign_key_check` 0 行。

API 核对（TestClient 对真实库 `server/data/q1.db`，只读查询）：

- `GET /api/v1/questions?status=approved` 两页共 **264** 题（200 + 64）：choice 195 / solution 48 / experiment 19 / fill_blank 2；全部 approved；75 题带 `rubric.rubric_id` 与 `question_types`。
- `GET /api/v1/rubrics?status=approved` **75** 条（`schema_ok 75/75`，对 `shared/schemas/rubric.schema.json`）；`GET /api/v1/question-types?status=approved` **16** 条（`schema_ok 16/16`；ch1 8 / ch2 8）；draft 状态 rubrics 0、question_types 0；单条详情 `status=approved`、version 3；不存在 id 返回 404。
- 75 道关联题逐题：`GET /questions/{id}` 的 `rubric.{rubric_id,total_points,scoring_points}` 与 rubric 行一致、`question_types` 与 `question_links` 一致、`rubric.question_id` 归属正确；题目 `stem/options/answer/analysis/content_hash/status/question_form/subject` 与导入前基线一致（mismatch 0）。
- `GET /api/v1/knowledge-edges`（翻页）共 **224** 条：contains 139、prerequisite 85；prerequisite 来自 15 个锚点（及章内节点）、覆盖 75/75 knowledge_point 节点、无必修三前置。
- 锚点节点 `GET /api/v1/knowledge-nodes/{id}`：`status=approved`、`volume` 为必修一/必修二/初中、`teaching_path=normal`；自建出处 `GET /api/v1/sources/{id}`：`status=approved`、`source_type=self_authored`。
- `GET /api/v1/teaching-paths?subject=physics&stage=senior`：1 条配置（`is_default=true`、version 2）；规则含 `人教版 选择性必修第一册 → normal`、`人教版 必修第三册 → skip`、`人教版 选择性必修第二册 → pending` 及无空格/无“人教版”前缀变体。

备份与恢复演练：

- 导入前 `tools/backup_restore.py backup` → `.cache/backups/s2-pre-import-20261231-01.zip`：`ok: true`，manifest counts：assets 5、figures 5、questions 264、sources 645、knowledge_nodes 141、knowledge_edges 139、audit_logs 264、users 0、rubrics 0、question_types 0。
- 审核后先备份 `.cache/backups/s2-post-review-pre-amend-20261231-01.zip`（修订前，audit_logs 554）；首轮修订后备份 `.cache/backups/s2-post-review-pre-n1fix-20261231-01.zip`（audit_logs 575）；最终 `backup` → `.cache/backups/s2-post-review-20261231-01.zip`：`ok: true`，counts：assets/figures 5、questions 264、sources 646、knowledge_nodes 156、knowledge_edges 224、audit_logs 576、users 3、rubrics 75、question_types 16；`verify` → `ok: true`。
- `drill --db server/data/q1.db --files-dir server/data/files --work-dir .cache/s2_drill/s2-final-20261231-02`（最终库）→ `ok: true`：`restored_counts` = assets 5、figures 5、questions 264、sources 646、knowledge_nodes 156、knowledge_edges 224、audit_logs 576、jobs 0、users 3、rubrics 75、question_types 16，与源一致；`checks`: integrity_check ok、foreign_key_check ok、schema_migrations [1,2,3,4]、db_sha256_matches_manifest true、counts_match_source true、counts_match_manifest true、blobs_verified 5、blobs_match_manifest true、source_unchanged true。
- 恢复库（`.cache/s2_drill/s2-final-20261231-02/restored/q1.db`，修订后最终状态）API 只读核对：questions 两页 264（带 rubric/question_types 75）、rubrics 75、question_types 16、edges 224（prerequisite 85）、teaching_paths 1 条（version 2）；与当前库代表对象（rubric / question_type / question / 边计数 / 教学路径）完整响应 JSON 逐项相等（`objects_equal` 全 true）。

## 8. S2-V 独立复核

两个只读复核子代理（同一模型独立会话，非人工复核）对 S2-C 产出与真实库结果复核；Lead 修订后由原复核子代理二次复验。

**rubric（verifier-s2-rubrics）**：抽检 43/75（57.3%）——全部 19 道实验题 + 21 道计算题 + 3 道选择/填空；42 道通过；必须修复 1 项（某题采分点规范说明中附带加速度方向写反，大小正确）→ 已改为“指向平衡位置（向右，由 B 指向 O）”；一般问题 4 项（扣分口径重复、给分句式、单空填空采分点合并等）已一并处理。二次复验：**通过，无必须修复项**；修订后全量 75 条 `sum(points)=total_points`、sp 连续、点数/分值/状态/时间戳与 `ai_info` 声明合规。两条非阻断建议（个别 award 措辞可下次对齐）登记。

**题型卡 / 新题型 / graph（verifier-s2-cards）**：题型卡 16/16、question_links 75/75、新题型 7/7、锚点 15/15、边 85/85、knowledge_point 入边覆盖 75/75（100%）结构与引用合规；内容必须修复 4 项：① 某实验题型卡步骤依据把入射球/被碰球质量关系写反并自相矛盾 → 更正为 m1<m2 时入射球反弹、斜槽实验要求两球半径相等且入射球质量大于被碰球（m1>m2）；② 某临界/多过程题型卡把“不超光速”列为低速力学约束且数学归纳写死 → 改为物理约束（速度方向、恰好共速/不相撞、不穿越、动能不增、能量不超初值）＋整数条件，数学归纳改条件式；③ 某综合题型卡把“竖直弹簧振子 mg=kA”当通用条件 → 改为静止平衡 mg=kx0（仅特例 A=x0）、周期 T=2π√(m/k) 与 g 无关；④ 一道失重环境下弹簧振子测质量的创新实验题被误关联到“用单摆测量重力加速度”卡 → 解除误关联、仅保留综合卡并增补为该卡典型题（同步 typical/sources）。一般问题另处理：5 张卡补足 ≥2 个 knowledge_point 节点、统一 1 处同章思考方式用词、1 张受迫/共振卡增补阻尼振动信号、1 张卡重复公式与措辞修正、3 条新题型附件文案修订、1 个锚点描述清除 2 个零宽空格、graph manifest 描述更正。二次复验：原 4 项与各项修订到位；发现修订新引入 1 项文字问题（某卡两处 pitfall 重复拼接）→ Lead 已修复（包/库同步，追加 1 条审计）并经原复核再次只读确认。

**修订留痕**：Lead 以 `lead-s2-content` 追加 22 条勘误审计（`submitted_by=lead-s2-content`、`reviewed_by=NULL`、`decision=not_applicable`，不改 status/version/分值/哈希）；包与库同步；修订后重新校验（内容包 `ok: true`、0 errors；graph `ok: true`、0 errors）、重新备份/verify/drill 与恢复库 API 核对全部通过；`reports/qa.md`（本地）收录两路报告与复验结论，`.cache/s2_work/amend_plan.json`、`amends_applied.json`、`fix_n1` 记录与 `verify_amends.json`（17 项核对通过）留档。

## 9. 未决问题、风险与建议

1. **人工复核**：全部 rubric/题型卡为 AI 起草或归纳、`validated=false`，未经用户或学科教师逐题人工复核；独立复核为同一模型子代理的只读抽检（非人工）。建议后续由用户/教师对抽检发现的主观赋分（如表达式等价形式、作图扣分尺度）作最终裁定。
2. **分值非官方**：原书未标注分值；rubric `total_points` 与各点分值为按解析推导的合理赋分（notes 逐题写明依据），非官方评分标准。
3. **OCR 待核/解析残缺**：多道题（`reports/evidence.md` 登记 74 条 notes 含风险/OCR/还原提示）的题干图意、答案行分式或中间步骤在原转写中存在 OCR 待核标记，rubric 依据答案册解析与独立验算整理，notes 已逐题标明；建议有原书图像时人工抽核。典型：分式/根号行序错乱、图像读数依赖图意、个别数值答案行为解析补回。
4. **图意依赖题**：实验题（螺旋测微器/游标卡尺读数、纸带、T²–L 图、频闪照片、传感器图）采分点依赖转写图意，原图待补丁时以答案册解析读数为准并在 notes 注明。
5. **知识边无审核状态**：`knowledge_edges` 表无 `status` 列，把关台可审核目标为 source/knowledge_node/question/question_type/rubric 五类，prerequisite 边入库即生效；其正确性由校验器（引用闭合/无重复/覆盖）与独立复核保证，不经过 submit/decide。
6. **教学路径 apply 结果**：库内只有选必一 141 节点、新增必修一 6、必修二 8、初中浮力 1 节点（均 normal）；必修三/选必二在库内无节点，故 skip/pending 仅体现在配置规则中，apply 时 `applied=0, unchanged=155`（初中节点 stage=junior 不在 senior 范围）。配置状态为 `draft`（既有教学路径 API 无发布流转，S1 已登记）。
7. **锚点与先修边为自建归纳**：15 锚点与 85 边为 AI 按教材知识结构归纳，出处为自建 `self_authored` 来源（level C），未复制课标/教材原文；不把必修三设为前置（带电梯的等效单摆等节点以前置“等效单摆”章内节点挂接，电场力知识不作锚点）。
8. **本地账号与审核**：本地库新增 3 个账号（2 admin + 1 member）与审核审计；密码仅存本地 `.cache/`；账号为脚本创建，`s2_admin_02` 由 SQL 提升 admin，`display_name` 为脚本占位文本；不代表真实用户账号或用户本人审核。
9. **已提交/已推送（2026-12-31）**：S2 技术准备（前序）与本轮文档/代码改动已随 `3ad33ca` 推送 `origin main`（`2d7281f..3ad33ca`）；本地 `corpus/s2/`、`.cache/`、`server/data/` 已 gitignore，不入库。
10. 后续：第三章及之后、疑难破、增分测评卷另立任务；UI 生产界面按已批准方案另批推进；真实 P1 评测素材待用户提供。

## 10. 下一步

- 本报告与 S2-V 独立复核意见待用户审阅；S2 技术准备与本轮文档/代码已按用户 2026-12-31 指示提交推送（`3ad33ca`）。下一步计划见 [PLAN-20261231-下一步与双端v0.1预览版.md](PLAN-20261231-下一步与双端v0.1预览版.md)（双端 v0.1 预览版在 S3 验收通过后生成）。
- 若用户要求：按独立复核“建议”项完善赋分尺度/补图核对；或另立第三、四章任务卡沿用 q1-content-v1 流程。

## 11. 验证命令与真实输出摘要

```text
# 规范/模板校验（只读）
# 注：以下 --db 校验为导入前/审核前状态；审核后库内 status=approved、version=3，对已审核库再跑 --db 会报 91 条 CONFLICT_EXISTING_ROW（包内 draft vs 库内 approved），属预期冲突保护；包本身（不带 --db）校验仍 ok: true、0 errors。幂等重跑（全部 skip）仅适用于导入后未审核的 draft 状态。
.venv/Scripts/python.exe tools/content_pack/validate_content_pack.py corpus/s2/s2-c12-20261230-01
  -> ok true, db_checked false, counts {rubrics:75, question_types:16, question_links:75}, errors 0
.venv/Scripts/python.exe tools/content_pack/validate_content_pack.py corpus/s2/s2-c12-20261230-01 --db server/data/q1.db
  -> ok true, db_checked true, counts {rubrics:75, question_types:16, question_links:75}, errors 0
.venv/Scripts/python.exe tools/import_template/validate_import_package.py corpus/s2/s2-c12-20261230-01/graph
  -> ok true, errors 0, counts {sources:118, knowledge_nodes:98, knowledge_edges:85, questions:0, audit_logs:0, figures:0}
# 导入（真实库）
import_content_pack.py --package corpus/s2/s2-c12-20261230-01 --db server/data/q1.db --dry-run
  -> {"ok": true, "dry_run": true, "imported": {"rubrics": 75, "question_types": 16, "question_links": 75, "audit_logs": 75}, "updated_questions": 75}
import_content_pack.py --package corpus/s2/s2-c12-20261230-01 --db server/data/q1.db
  -> {"ok": true, "dry_run": false, "imported": {"rubrics": 75, "question_types": 16, "question_links": 75, "audit_logs": 75}, "skipped": {...0}, "updated_questions": 75}
import_entities.py --package corpus/s2/s2-c12-20261230-01/graph --db server/data/q1.db --files-dir server/data/files
  -> {"ok": true, "imported": {"sources": 1, "knowledge_nodes": 15, "knowledge_edges": 85, ...0}, "skipped": {"sources": 117, "knowledge_nodes": 83, ...}, "assets_written": 0, "rehashed": 0}
# 幂等重跑内容包
  -> {"ok": true, "imported": {"rubrics": 0, "question_types": 0, "question_links": 0, "audit_logs": 0}, "skipped": {"rubrics": 75, "question_types": 16, "question_links": 75}, "updated_questions": 0}
# 备份/校验/演练
backup_restore.py backup --db server/data/q1.db --files-dir server/data/files --out .cache/backups/s2-pre-import-20261231-01.zip   -> ok true
backup_restore.py backup ... .cache/backups/s2-post-review-20261231-01.zip -> ok true（counts 264/75/16/156/224/646/554/3/1/5/5）
backup_restore.py verify --backup .cache/backups/s2-post-review-20261231-01.zip -> ok true
backup_restore.py drill --db server/data/q1.db --files-dir server/data/files --work-dir .cache/s2_drill/s2-post-20261231-01 -> ok true（checks 全 true/ok）
```

全量测试与静态检查（本轮未改代码，实际输出见下方回填）：

```text
.venv/Scripts/python.exe -m pytest server/tests -q
  -> 3115 passed in 485.31s (0:08:05)    （本轮未改代码/测试；S1 2894 + S2-A 202 + S2-B 18 + S2-D 验收 1；收尾复跑 3115 passed in 439.94s）
.venv/Scripts/python.exe -m ruff check --no-cache server/app server/tests   -> All checks passed!
.venv/Scripts/python.exe -m ruff format --check server/app server/tests      -> 76 files already formatted
.venv/Scripts/python.exe -m ruff check --no-cache --config server/pyproject.toml tools/content_pack -> All checks passed!
.venv/Scripts/python.exe tools/gen_openapi.py --check   -> OpenAPI check passed
.venv/Scripts/python.exe tools/check_links.py           -> checked 1246 relative links in 94 markdown files
.venv/Scripts/python.exe .cache/md_check.py             -> markdown files: 146, issues: 0
.venv/Scripts/python.exe tools/check_env.py             -> 通过 12 / 警告 1（工作区有未提交改动，预期）/ 失败 0
```

本地批次报告另有：`corpus/s2/s2-c12-20261230-01/reports/validation.json`（机器可读：校验/导入/审核/API/基线/备份）、`reports/evidence.md`（依据提取与风险登记）、`reports/qa.md`（独立复核）。
