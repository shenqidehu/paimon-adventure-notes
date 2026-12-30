# TASK-S2-01 S2 样板内容任务卡（物理选必一第一、二章：标准格式落地、评分细则、题型卡、前置关系与全链路）

- 状态：done（2026-12-31：S2-A/B 技术准备 2026-12-30 完成；S2-C 第一、二章内容处理、S2-D 真实本地库导入/审核/教学路径 apply、S2-V 独立复核与二次复验关闭、S2-E 收尾均完成；全量测试 3115 passed；已提交推送 `origin main`（`3ad33ca`，2026-12-31））
- 负责人：Lead（建卡、标准格式、内容抽检、导入审核、验收、收尾）；Implementer（S2-A 内容补全包工具、S2-B 服务端读接口）；内容处理（S2-C 第一、二章内容包）；Verifier（S2-V 独立复核）
- 关联：[路线图 v1.4](../product/roadmap-v1.4.md)（2026-12-30 调整）、[S2 准备清单](S2-PREP.md)、[规范 08 内容处理标准格式](../standards/08-content-processing-format.md)、[内容补全包模板](../../shared/import-templates/content-pack-v1/README.md)、[导入模板 q1-import-v1](../../shared/import-templates/README.md)、[rubric.schema.json](../../shared/schemas/rubric.schema.json)、[question_type.schema.json](../../shared/schemas/question_type.schema.json)、[question.schema.json](../../shared/schemas/question.schema.json)、[第三周任务卡](TASK-S1-W3-01.md)（前序）、[STATUS](STATUS.md)、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)

## 0. S2 范围（2026-12-30 用户决定：样板再缩为选必一第一、二章）

**样板内容**：物理人教版 2019 选择性必修第一册**第一、二章**——第一章动量守恒定律（本地个人库已有 157 题：solution 32 / experiment 11 / choice 114）、第二章机械振动（已有 107 题：solution 16 / experiment 8 / choice 81 / fill_blank 2），合计 264 题（全 `approved`，`rubric` 为空、`question_types=[]`、`knowledge_edges` 全为 `contains`）。

**S2 交付**（全部围绕第一、二章，不再扩章）：

1. **标准格式落地（S2-A）**：`q1-content-v1` 校验器与导入器（`tools/content_pack/`），配套测试；模板与自建示例已在建卡时给出（`shared/import-templates/content-pack-v1/`）。
2. **服务端读接口（S2-B）**：rubric / question_type 的列表与详情读接口（审核仍走既有把关台 `/api/v1/reviews/{target_type}/{target_id}/submit|decide`），静态 OpenAPI 与契约测试同步。
3. **评分细则 rubric（S2-C 内容 + Lead 导入审核）**：第一、二章全部 solution+experiment 67 题（第一章 32+11=43；第二章 16+8=24）**全覆盖**；第二章再补 choice/fill_blank ≥6 道简版 rubric，使第二章审核题 ≥30；合计 `approved` rubric ≥73。每章审核题口径 30–50（第一章 43 达标；第二章 ≥30）；必做实验“验证动量守恒定律”“用单摆测量重力加速度”全覆盖。选择/填空可只做 1–2 个采分点的简版。
4. **题型卡（S2-C）**：每章 5–10 张，`approved`；`typical_question_ids` ≥1 且指向已 approved 题；`knowledge_points` ≥2 且存在。草案见规范 08 第 5.2 节（第一章 8 张、第二章 8 张候选，定稿可调整名称，id 前缀固定）。
5. **新题型条目（S2-C）**：5–8 个（第一、二章合计），按“新在哪 / 考什么 / 怎么做”写，`new-question-types.jsonl` 清单附件，不落库；`source_question_ids` 指向已 approved 题，`related_question_type_ids` 指向已 approved 题型卡。
6. **前置关系与教学路径（S2-C + Lead）**：新增必修一/必修二力学前置锚点节点（`kn-phy-anchor-<slug>`，带出处）与 `prerequisite` 边；第一、二章每个 `knowledge_point` 节点（不含章节点）至少 1 条前置，每章覆盖率 ≥80%；不把必修三设为选必一前置；本地库创建物理教学路径配置并 apply（选必一 normal、必修三 skip、选必二 pending）。
7. **全链路与验收（Lead）**：备份 drill → 导入（draft）→ member 提交 → admin 审核（非自审）→ approved → API 核对 → 备份/恢复演练 → `docs/plans/S2-ACCEPTANCE-REPORT.md`；`server/tests/test_s2_acceptance.py` 用自建示例跑通同一链路。

**不做（移出 S2）**：

- 物理选必一第三、四章（机械波、光）、疑难破、增分测评卷**移出 S2**，不再作为 S2 内容与验收量；本地文件保留只读，后续另立任务。数学平面向量仍不在一阶段样板（2026-12-29 决定）。
- 不新建/不重导题目；不改题干、选项、答案、解析、`content_hash`、题 `status`（关联更新只改 `rubric`/`question_types`/`version`/`updated_at`）。
- 真实 OCR/多模态 P1 评测（3–5 页真实试卷 + 手写/公式/擦除对照）仍待用户提供并脱敏，不属本卡。
- UI 总体方案已于 2026-12-30 23:26 经用户审核通过；S2 仍只做服务端/内容与工具，不写 Android/Windows 生产界面、不改 `website/`、`index.html`（生产界面按批准方案与规范 07 逐批出效果图审批后另行实现）。
- 遗留加固（认证覆盖统一、仓储层移除 `status` 白名单、真实识别器接入、`assets/{id}/content` 的 OpenAPI 200 `response_class`、懒迁移并发等）不属本卡，保持登记。

**排期**（日期窗口沿用 roadmap v1.4；范围缩小后用于做扎实与留缓冲）：

| 周 | 内容 | 出口 |
| --- | --- | --- |
| S2 第 1 周（S2a 上半，2027-01-14～01-20） | S2-A 校验器/导入器 + 测试；S2-B 读接口 + OpenAPI；S2-C 第一章 rubric 起草（43 题）；G0 基线/账号/备份 | S2-A/B 测试全绿；第一章 rubric 包校验通过 |
| S2 第 2 周（S2a 下半，01-21～01-27） | 第一章 rubric 抽检、导入、审核发布；第二章 rubric 起草（24 + ≥6 题）；第一章题型卡 5–8 张起草；S2 验收演练测试 | 第一章 rubric/题型卡 approved；第二章包校验通过 |
| S2 第 3 周（S2b 上半，01-28～02-03） | 第二章 rubric 导入审核；第二章题型卡 5–10 张；新题型 5–8 条；锚点节点与 prerequisite 边；教学路径 apply | 第二章 rubric approved；题型卡每章达标；前置覆盖 ≥80% |
| S2 第 4 周（S2b 中，02-04～02-10） | 独立抽检（S2-V）；全链路 API 核对；备份/恢复 drill；S2 验收报告初稿 | 抽检通过；恢复库一致 |
| S2 第 5 周（S2b 下半，02-11～02-17） | 返工修复、S2 验收报告定稿、STATUS/CHANGELOG/文档同步、缓冲 | S2 全部验收项通过；报告完成 |

## 0.1 通用约束

- 只写本卡“允许写的路径”；其他文件只读，需要时在交接里写“建议”。子 Agent 不改 `TASK-S2-01.md`、`STATUS.md`、`CHANGELOG.md`、`START-HERE.md`、`AGENTS.md`、`README.md`、`server/README.md`、`shared/README.md`、`S2-PREP.md`、`S2-ACCEPTANCE-REPORT.md`（Lead 统一汇总）。
- 不创建 git commit/push；不装全局依赖；不改 `website/`、`index.html`、`docs/design/`、`corpus/` 已有文件（只读）、`tools/data_prep/`、`server/data/`（**Implementer/Verifier 不读写真实 `server/data/q1.db` 与 `server/data/files`**；真实库的导入、审核、备份由 Lead 执行；测试与演练一律 `tmp_path` 或 `.cache/` 副本）。
- 不读 `D:\归档\资料` 原件（内容处理如需核对答案册，由 Lead/内容处理按本地只读流程另行安排，产出只写 `corpus/s2/`）；不写真实密钥、个人信息、用户上传数据进公开文件。
- 真实素材仅本地：`corpus/s2/`、`server/data/`、`.cache/` 均已 gitignore；公开仓库只放规范、模板、自建示例、代码与测试。
- 解释器 `.\.venv\Scripts\python.exe`；交付前跑 `pytest server/tests/<你的测试> -q`、全量 `pytest server/tests -q`（约 5–6 分钟；并行中如他人文件暂失败，记录真实结果）、`ruff check --no-cache server/app server/tests`、`ruff format --check server/app server/tests`（tools 用 `--config server/pyproject.toml`）。
- SQL 全参数化；错误统一格式；不回显内部路径/SQL/堆栈/题干/答案原文；新文件 UTF-8；中文文档。
- 完成后返回交接：完成摘要 / 产出文件 / 验证命令与真实结果 / 未决问题与建议。

---

## TASK-S2-01-A 内容补全包校验器与导入器（Implementer impl-content-pack，done 2026-12-30）

**允许写的路径**：新建 `tools/content_pack/__init__.py`、`tools/content_pack/common.py`（可选）、`tools/content_pack/validate_content_pack.py`、`tools/content_pack/import_content_pack.py`、`server/tests/test_content_pack.py`；仅在必须修 schema/示例时改 `shared/import-templates/content-pack-v1/manifest.schema.json`、`shared/import-templates/content-pack-v1/sample-content-pack/`（保持自建、与规范 08 一致）；可更新 `shared/import-templates/content-pack-v1/README.md` 的命令/错误码说明（仅此模板说明，不动规范 08）。不改 `server/app/`、不改 `docs/standards/`、不改其他文件。

**规格**（完整字段与规则见 [规范 08](../standards/08-content-processing-format.md) 第 3–4、6 节与模板 README）：

1. `validate_content_pack.py <package_dir> [--db <sqlite>]`（标准库 + `sqlite3`，可 `from app.db import connect` 只读连接或直接 `sqlite3.connect("file:...?mode=ro", uri=True)`；**不迁移、不建库、不写库**；可选用 `.venv` 已有 `jsonschema` 校验实体行，不新增依赖）：
   - manifest：`format_version=q1-content-v1`；`name` 非空；`subject` 10 项枚举；`entities` 只允许三键且必填；路径安全（相对包根、`/` 分隔、不以 `/` 开头、无反斜杠/盘符/空段/`.`/`..`，解析后仍在包内）；未知顶层字段报错；`counts` 若给出须等于实际非空行数。
   - 三个 JSONL：UTF-8（容忍 BOM）、空行跳过、拒绝重复键/`NaN`/`Infinity`/非对象/未知字段；rubrics 行按 `shared/schemas/rubric.schema.json`（10 字段）、question_types 行按 `shared/schemas/question_type.schema.json`（19 字段）；JSONL 的 `file` 用相对路径，`line` 为物理行号（1 起）。
   - rubrics 附加：`id` 为 `rb-<question_id>-v<version>`；`question_id` 非空；`scoring_points` ≥1、`id` 从 `sp-01` 起连续且唯一、`points` ≥0、`description`/`award_conditions` 非空；`total_points == sum(points)`；`basis_sources` 非空；`status ∈ {draft, pending_review}`；`version ≥1`；`(question_id, version)` 包内唯一；`ai_info` 六键全填；`created_at`/`updated_at` 非空。
   - question_types 附加：`id` 以 `qt-` 开头且唯一；`name` 包内唯一；`subject=physics`（或 manifest.subject）；`applicable_forms` 非空；`knowledge_points` ≥2；`question_signals` ≥2；`similarity_points` 五键（`common_traps` ≥1）；`solution_flow` ≥3 步、`step` 从 1 连续、`action`/`basis` 非空；`pitfalls_and_norms` 两数组各 ≥1；`difficulty_range.min ≤ max`（枚举顺序 basic<medium<gaokao_final<qiangji_reference<extension）；`exam_frequency` 枚举；`typical_question_ids` ≥1；`sources` 非空；`status ∈ {draft, pending_review}`；`version ≥1`；`ai_info` 六键全填。
   - question_links：`question_id`、`rubric_id` 非空；`question_types` 为字符串数组（可为空、去重后保序）；`question_id` 包内唯一；`rubric_id` 指向本包 rubrics 且该 rubric 的 `question_id` 一致；`question_types` 每项指向本包或目标库已有题型卡。
   - `--db`（只读）附加引用校验：rubric.`question_id` 存在且 `status=approved`；`basis_sources` 全部在 `sources` 存在；question_type.`knowledge_points` 全部在 `knowledge_nodes` 存在；`typical_question_ids` 全部存在且 `approved`；`sources` 全部存在；question_links.`question_id` 存在且 `approved`；题目已有 `rubric_id` 非空且不等于本行 `rubric_id` → `CONFLICT_EXISTING_RUBRIC`；库中已存在同 `id` 的 rubric/question_type 且内容不同 → `CONFLICT_EXISTING_ROW`（内容一致视为幂等可跳过，不报错）。无 `--db` 时只做包内校验，报告 `db_checked: false`。
   - 输出一行 JSON：`{"ok": bool, "errors": [{"file","line","code","message"}], "counts": {"rubrics","question_types","question_links"}, "db_checked": bool}`；退出码 0/1；`message` 只含字段路径/规则，不含题干/答案/原文。
   - 稳定错误码：`PACKAGE_NOT_FOUND`、`MANIFEST_INVALID`、`UNSUPPORTED_FORMAT_VERSION`、`UNSAFE_PATH`、`COUNTS_MISMATCH`、`ENTITY_FILE_MISSING`、`INVALID_JSON`、`DUPLICATE_KEY`、`UNKNOWN_FIELD`、`SCHEMA_INVALID`、`DUPLICATE_ID`、`BROKEN_REF`、`TARGET_NOT_APPROVED`、`POINTS_MISMATCH`、`INVALID_STATUS`、`CONFLICT_EXISTING_RUBRIC`、`CONFLICT_EXISTING_ROW`。
2. `import_content_pack.py --package <dir> --db <sqlite> [--dry-run]`：
   - 先跑同一套校验（含 `--db`）；失败退出 1，不写库。
   - `--dry-run`：只校验 + 计划计数，不连接写、不迁移、不建库/文件。
   - 真实导入：`connect(db)` + `apply_migrations`；用 `PRAGMA table_info` 核对 `rubrics`（10 列）、`question_types`（19 列）、`questions`（24 列）、`audit_logs`（11 列）与迁移一致，不一致 `SCHEMA_MISMATCH` 退出 1；单事务 `BEGIN IMMEDIATE`：
     * rubrics：按 `id` 查已有行：一致 → skip；不同 → `CONFLICT_EXISTING_ROW` 整体回滚；不存在 → insert（JSON 列 `json.dumps(..., ensure_ascii=False, allow_nan=False)`；`status` 原样 `draft`/`pending_review`；不触发审核流转）。
     * question_types：同上（19 列）。
     * question_links：按 `question_id` 查题（须存在且 approved，否则 `TARGET_NOT_APPROVED`）；若题已有 `rubric_id` 非空且不同 → `CONFLICT_EXISTING_RUBRIC` 回滚；若已有 `rubric_id == 本行` 且 `question_types` 去重后一致 → skip（不改 version、不写审计）；否则 UPDATE `questions`：`rubric = json({"rubric_id": <rubric.id>, "total_points": <rubric.total_points>, "scoring_points": <rubric.scoring_points>})`、`question_types = json(<去重保序数组>)`、`version = version + 1`、`updated_at = 当前 UTC 毫秒`；**不改** `stem`/`options`/`answer`/`analysis`/`content_hash`/`status`；并 INSERT `audit_logs`：`id="aud-"+uuid4().hex`、`target_type="question"`、`target_id=question_id`、`action="link_content"`、`submitted_by="content-pack"`、`reviewed_by=NULL`、`decision="not_applicable"`、`comment=NULL`、`details=json({"rubric_id","question_types"})`、`target_version=新 version`、`created_at=当前 UTC 毫秒`。
     * 事务内断言：所有被关联题的 `content_hash` 与 `status` 与导入前一致；不一致 `IMPORT_FAILED` 回滚。
   - 输出一行 JSON：`{"ok": true, "dry_run": bool, "imported": {"rubrics","question_types","question_links","audit_logs"}, "skipped": {"rubrics","question_types","question_links"}, "updated_questions": n}`；失败 `{"ok": false, "errors": [...]}` 退出 1；不输出 SQL/堆栈/内部路径/原文。
   - 只写 `--db` 指定 SQLite；不写仓库文件、不写 files-dir、不写其他库。
3. `server/tests/test_content_pack.py`（全部 `tmp_path`；不读 `server/data/`、`corpus/`、`D:\归档\资料`；测试内先导入 `shared/import-templates/sample-import` 的 3 道自建题到临时库，再跑 `sample-content-pack`）：
   - 示例包 `validate` 通过（`--db` 临时库：`ok: true`、counts 2/1/2）；导入后 rubrics 2、question_types 1、audit_logs +2、questions 两题 `rubric.rubric_id`/`question_types`/`version` 更新且 `content_hash`/`status` 不变、未关联的选择题不变；`rubric.scoring_points` 与题目内联一致、`total_points` 一致。
   - 重复导入全部 skip、不新增审计、`version` 不再增加；`--dry-run` 不写库（库文件哈希/行数不变、不新建库文件）；`--db` 只读校验不写库。
   - 坏例（至少覆盖）：manifest 坏格式/缺键/未知键/路径穿越/`..`/counts 不符/实体文件缺失；rubric 未知字段/缺 `ai_info`/`status=approved`/`total_points≠sum`/`sp` id 重复或不连续/`points<0`/`basis_sources` 不存在/`question_id` 不存在/未 approved；question_type 未知字段/`typical_question_ids` 不存在或未 approved/`knowledge_points` 不存在/`solution_flow` 步号不连续/`difficulty_range` 反序/`exam_frequency` 非法/`sources` 不存在；question_links 重复 `question_id`/`rubric_id` 归属不一致/`question_types` 不存在/题未 approved/题已有不同 `rubric_id`；坏 JSON/重复键/非对象行。
   - 冲突整体回滚：包内后一条冲突时前一条也不写入（rubrics/question_types 计数不变）；错误输出不含题干/答案文本。
4. **验收**：`pytest server/tests/test_content_pack.py -q` 全绿；ruff check/format 通过；全量 `pytest server/tests -q` 全绿（或记录并行失败）。

---

## TASK-S2-01-B 服务端读接口：rubrics / question-types（Implementer impl-s2-api，done 2026-12-30）

**允许写的路径**：新建 `server/app/repositories/rubrics.py`（或 `content.py`）、`server/app/repositories/question_types.py`、`server/app/api/rubrics.py`、`server/app/api/question_types.py`、`server/app/schemas/rubrics.py`（如需要）、`server/app/schemas/question_types.py`（如需要）、`server/tests/test_s2_content_api.py`；修改 `server/app/api/__init__.py`、`server/app/main.py`（仅挂路由）、`tools/gen_openapi.py`（仅 STATIC_DESCRIPTION/TAGS 等描述更新）、`shared/openapi/q1-server-v1.yaml`（用 `tools/gen_openapi.py` 重新生成）、`server/tests/test_week3_contracts.py`（仅更新操作数/路径数/422 计数等常量与分组映射，保持语义）。不改 `server/app/repositories/reviews.py`、不改把关台行为、不改其他文件。

**规格**：

1. 读接口（公开读，与现有 questions 读路由一致；不新增写接口——写入走 S2-A 导入器，审核走既有把关台）：
   - `GET /api/v1/rubrics`：过滤 `question_id`、`status`（六枚举）、`limit`（1..200，默认 50）、`cursor`；`id` 升序；响应 `{"items": [RubricOut...], "next_cursor": str|null}`；`RubricOut` 字段与 `shared/schemas/rubric.schema.json` 一致（10 字段，`additionalProperties: false`）。
   - `GET /api/v1/rubrics/{rubric_id}`：404 统一错误格式（`NOT_FOUND` 或现有约定，参照 questions 单条 404）。
   - `GET /api/v1/question-types`：过滤 `status`、`limit`、`cursor`；`id` 升序；`{"items": [QuestionTypeOut...], "next_cursor": ...}`；字段与 `shared/schemas/question_type.schema.json` 一致（19 字段）。
   - `GET /api/v1/question-types/{question_type_id}`：404 统一格式。
   - 读路由不加认证（与 S1 读路由口径一致）。
2. 仓储：SQL 全参数化，列名白名单；JSON 列解码为对象；非法 limit/status → 422 `VALIDATION_ERROR`（沿用现有 Query 校验）。
3. 把关台联调（不改代码，只测）：`POST /api/v1/reviews/rubric/{id}/submit`（member）→ `POST /api/v1/reviews/rubric/{id}/decide`（admin，`{"decision":"approved"}`）→ `GET /api/v1/rubrics/{id}` 返回 `status=approved`、`version` 递增；`question_type` 同理；自审 403 保持。测试需自建两个用户（首个 admin + 第二个 admin？注意：首个注册用户 admin，其后 member；要两个 admin 需直接 SQL 提升角色或注册后改 users.role——参考 `test_reviews_api.py` 的 `seed_user` 范式）。
4. OpenAPI：`tools/gen_openapi.py` 重新生成静态 YAML；`tools/gen_openapi.py --check` 幂等；静态与运行时 paths×methods 一致；422 统一 `ErrorResponse`；更新 `test_week3_contracts.py` 的 `EXPECTED_OPERATION_COUNT`/`EXPECTED_PATH_COUNT`/`EXPECTED_VALIDATION_ERROR_OPERATIONS` 与分组（rubrics 2 个操作、question-types 2 个操作 → 预计 63 operations、45 paths，以实际为准），并在交接写明新数字。
5. `server/tests/test_s2_content_api.py`（`tmp_path`；不读真实库/`corpus/`）：
   - 造数：导入 `sample-import` 3 题（或用 S2-A 导入器导入 `sample-content-pack`；若 S2-A 尚未合并，可先直接 SQL 插入 rubric/question_type 行，测试不强依赖 S2-A 完成；若 S2-A 已完成则优先用其导入器，二选一写清）；
   - 列表/详情：rubric 2 条、question_type 1 条，字段通过 schema 校验（用 `jsonschema` 或手写断言）；按 `question_id`/`status` 过滤；`limit`/`cursor` 分页；404；非法 status/limit 422；
   - 审核流转：member submit → admin decide approved → GET 读到 approved 且 version 增加；member decide 403；自审 403；
   - 题目详情 `GET /api/v1/questions/{id}` 返回的 `rubric`/`question_types` 与关联一致（如用导入器造数）。
6. **验收**：`pytest server/tests/test_s2_content_api.py server/tests/test_week3_contracts.py -q` 全绿；`tools/gen_openapi.py --check` 通过；ruff 通过；全量 `pytest server/tests -q` 全绿（或记录并行失败）。

---

## TASK-S2-01-C 第一、二章内容处理（内容处理，done 2026-12-31；产出仅本地）

**允许写的路径**：`corpus/s2/<batch-id>/`（本地、gitignore）；不改 `corpus/entities/`、`corpus/review/`、`corpus/books/`、`tools/data_prep/`、`server/data/`、`docs/`、`shared/`（交接给 Lead 汇总）。可读 `corpus/`、`server/data/q1.db`（只读）、本地资料（只读，按 Lead 安排）。

**规格**（规则见规范 08 第 2–5 节）：

1. 建批次目录 `corpus/s2/s2-c12-<yyyymmdd>-01/`：`manifest.json`、`entities/{rubrics,question_types,question_links}.jsonl`、`reports/{evidence,validation,qa}.md|json`、`new-question-types.jsonl`、`graph/`（q1-import-v1 增量包：锚点节点 + prerequisite 边 + 新增 sources；边两端被引用的已有选必一节点与已有 sources 同包携带（内容与库一致，导入时 skip，满足 q1-import-v1 包内引用闭合）；`questions.jsonl`/`audit_logs.jsonl` 为空文件）。
2. 批次一（S2a）：第一章 rubric 43 题（全部 solution 32 + experiment 11）；第二章 rubric 24 题（全部 solution 16 + experiment 8）+ ≥6 道 choice/fill_blank 简版 rubric（优先答案册解析完整、有代表性的题；凑满第二章审核题 ≥30）；第一章题型卡 5–8 张（从规范 08 第 5.2 节草案定稿；每张 typical_question_ids ≥1、knowledge_points ≥2、sources 指向已有答案册/主书 source 或新建 `self_authored` 归纳来源）。
3. 批次二（S2b）：第二章题型卡 5–10 张（补齐）；新题型 5–8 条；锚点节点与 prerequisite 边（第一、二章 knowledge_point 节点覆盖率 ≥80%，不含章节点；不挂必修三）；教学路径配置（交付 JSON 与 apply 步骤，Lead 在本地库执行）。
4. 内容质量：
   - rubric 必须依据答案册解析/主书/答案册页级 source（`basis_sources` 非空且指向库中已有 source）；答案册未给步骤分的，按解析推导并在 `ai_info.notes` 注明“依据答案册解析推导，非官方评分参考”；`total_points` = 采分点分值之和 = 题目分值（无分值题注明依据）；原书数据不自洽/答案存疑的题按规范 08 第 4.2 节第 6 条登记，不强行赋分。
   - 选择题/填空题 rubric 可 1–2 个采分点（答案 + 关键理由/规范）；实验题覆盖操作/读数/作图/数据处理/误差/规范等实际采分点；计算题 2–6 点。
   - `ai_info` 如实：AI 起草 `generated=true` + model/prompt_version/generated_at；人工复核后 `validated=true` 并写 notes；人工编写 `generated=false`。不得伪称用户逐题审核。
   - 题型卡：`question_signals` ≥2、`similarity_points` 五键、`solution_flow` ≥3 步、`pitfalls_and_norms` 两数组非空；`typical_question_ids` 全部已 approved 且属本章；不把单题硬套成卡。
   - 新题型：5–8 条，按 `new_where`/`test_what`/`how_to_solve`，`source_question_ids` 已 approved，`related_question_type_ids` 已 approved。
   - `status` 一律 `draft`（或 `pending_review` 由导入后把关台提交）；不在包内写 `approved`。
5. 每批交付前跑 S2-A 校验器（`--db server/data/q1.db` 只读校验；若 S2-A 未完成先自检并在交接注明）；交接写：文件清单、统计（按章：rubric 数/题型覆盖/题型卡数/新题型数/锚点节点数/边数/覆盖率）、校验输出、待抽检清单、未决问题。

---

## TASK-S2-01-D Lead：导入、审核、全链路与 S2 验收（done 2026-12-31；真实本地库导入审核、API 核对、备份/恢复演练、S2 验收报告均完成）

- **G0**：先做本地库备份演练：`tools/backup_restore.py drill --db server/data/q1.db --files-dir server/data/files --work-dir .cache/s2_drill/<run>/`（不改真实库，重跑换目录）；记录基线计数（264/141/139/645/264/5/5）。建本地账号：至少 2 个 admin（含首个注册用户）+ 1 个 member；账号标识写入本地报告，不写密码。备份到 `.cache/backups/`（不入库）。
- **G3/G4**：对 `corpus/s2/...` 跑校验器；派 `verifier-s2` 抽检（全部实验题 rubric + 每章 ≥5 道计算题 + ≥20% 总抽检；题型卡 100%；新题型 100%）；打回修正后复验。
- **G5**：先 `tools/backup_restore.py backup` 留档 → `tools/content_pack/import_content_pack.py --package corpus/s2/<batch> --db server/data/q1.db`（写 draft）→ 对 `graph/` 用 `tools/import_template/import_entities.py` 导入（锚点节点/边/sources，`--dry-run` 先行）→ member 登录逐条/批量 `POST /api/v1/reviews/{rubric|question_type}/{id}/submit` → admin 登录 `POST .../decide`（`approved`，非自审）→ 核对 `audit_logs`（`submit_review`/`decide`/`link_content`）。
- **G6**：API 核对：`GET /api/v1/questions?status=approved` 两页 264 题；带 rubric 的题数 ≥73；`GET /api/v1/rubrics?status=approved` 与 `GET /api/v1/question-types?status=approved` 计数达标；`GET /api/v1/knowledge-edges?limit=200` 含 prerequisite 边；教学路径创建并 apply（选必一 normal、必修三 skip、选必二 pending）；`tools/backup_restore.py drill`（恢复到 `.cache/s2_drill/restored-<run>/`）计数/哈希一致；写 `docs/plans/S2-ACCEPTANCE-REPORT.md`；更新 `STATUS.md`、`CHANGELOG.md`、`S2-PREP.md`、`START-HERE.md`、`AGENTS.md`、`README.md`、`roadmap-v1.4.md`（如需）。
- 新建 `server/tests/test_s2_acceptance.py`（`tmp_path`，用 `sample-import` + `sample-content-pack` 自建示例）：导入题目 → 导入内容包 → member 提交 rubric/题型卡 → admin 审核 approved → 读接口（`GET /questions/{id}` 带 rubric/question_types、`GET /rubrics/{id}`、`GET /question-types/{id}`）→ 备份 → verify → restore → 恢复库读接口一致；不读真实库。
- 全流程不伪称用户审核：审核人是本地 admin 账号；报告写清账号标识与授权来源（用户 2026-12-30 指示建卡与标准格式，实际审核待执行时记录）。

## TASK-S2-01-V 独立复核（Verifier verifier-s2，done 2026-12-31：两路只读复核 → Lead 修订 → 二次复验通过，必须修复项 0）

只读复核 S2-A/B 代码与测试、S2-C 内容包（抽检：全部实验题 rubric、每章 ≥5 道计算题、≥20% 总量；题型卡 100%；新题型 100%）；核对真实库导入/审核结果（只读查询或副本）；跑全量 pytest、ruff、`tools/gen_openapi.py --check`、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py`；安全扫描（公开改动无真实题干/答案/解析/图像/真实题目 ID 清单/密钥/本机个人信息/绝对路径泄露）；输出“通过 / 必须修复项 / 建议”。

## TASK-S2-01-E Lead 收尾（done 2026-12-31）

文档同步（STATUS/CHANGELOG/S2-PREP/START-HERE/AGENTS/README/roadmap/验收报告）；全量测试 + ruff + 链接/格式检查；本地备份留档；不自动 commit/push（用户明确要求时再提交推送）。

## 执行记录

- **2026-12-31 S2-C/D/V/E 完成（done；后已随 `3ad33ca` 推送）**：用户 2026-12-31 指示“技术文档已更新，重新规矩并开工”“根据 S2 任务卡对本地物理数据进行处理”。① **S2-C 内容处理（本地 `corpus/s2/s2-c12-20261230-01/`，gitignored 不入库）**：Lead 导出 75 题工作底稿 → 12 个起草子代理分组精读写 rubric（逐组自检 PASS）→ Lead 汇总并归纳：rubrics 75（ch1 43 = solution 32 + experiment 11；ch2 32 = solution 16 + experiment 8 + choice 6 + fill_blank 2；覆盖全部 67 道 solution+experiment）；question_types 16（每章 8）；question_links 75；`new-question-types.jsonl` 7（ch1 4、ch2 3，附件不落库）；`graph/` 增量包：15 个自建前置锚点（必修一 6、必修二 8、初中浮力 1）+ 85 条 prerequisite 边（锚点→章内 22、章内先修 63；knowledge_point 覆盖 75/75 = 100%；无必修三前置）+ 自建归纳出处 1（携带已有节点 83 = 75 kp + 6 method + 2 章节点、已有页级出处 117，与库一致 skip）。全部 AI 起草/归纳、`ai_info.generated=true`、`validated=false`，notes 注明“AI 起草，未经人工复核；依据答案册解析推导，非官方评分参考；原书未标注分值，按…赋分”；`reports/evidence.md`（依据与风险/OCR 登记：74 条 notes 含提示）、`reports/validation.json`、`reports/qa.md`。校验：`validate_content_pack.py`（不带库与 `--db` 只读）`ok: true`、0 errors、counts 75/16/75；graph 校验 `ok: true`、0 errors（sources 118、nodes 98、edges 85）。② **S2-D 导入审核（真实库）**：备份 pre-import（ok true）→ 内容包 `--dry-run` → 导入 imported rubrics 75 / question_types 16 / question_links 75 / audit_logs 75、updated_questions 75 → graph 导入（sources +1、nodes +15、edges +85；skip sources 117、nodes 83）→ 幂等重跑全 skip；本地账号 `s2_admin_01`（首位 admin）、`s2_admin_02`（注册后 SQL 提升 admin，审核人）、`s2_member_01`（member，提交人）；member 提交 107 目标 → admin2 approved 107/107（rubric 75、question_type 16、锚点 15、自建 source 1；无自审）；audit_logs 264 → 554（submit_review 107、approve 107、link_content 75、apply_teaching_path 1）；新建物理教学路径 `tp_000fd95b92b54f1db6b87ad2c697c142`（`is_default=true`，9 条 volume_rules：选必一 normal、必修三 skip、选必二 pending）并 apply（applied 0、unchanged 155、version 2）。③ **S2-V 独立复核**：两个只读子代理——verifier-s2-rubrics 抽检 43/75（57.3%：19/19 实验 + 21 计算 + 3 选择/填空）：必须修复 1（方向笔误）、一般 4；verifier-s2-cards 100% 复核：结构合规，必须修复 4（题型卡 3 处内容 + 1 处误关联）、一般若干。Lead 修订（包与库同步、不改 status/version/分值/哈希；追加 22 条勘误审计：rubric 5、question sync 5、question_type 10（含二次复验 N1 修复 1）、link 1、anchor 1）；两路二次复验：rubric **通过、无必须修复项**；cards 原 4 项到位但发现修订新引入 N1（pitfall 重复拼接）→ Lead 修复 → **N1 关闭，复验通过（必须修复项 0）**。④ **验收**：API 核对（真实库与恢复库）questions approved 两页 264（200+64）、75 带 rubric 与 question_types、rubrics 75（schema 75/75）、question_types 16（schema 16/16，8+8）、draft 0、edges 224（contains 139 + prerequisite 85）、404 正常；基线逐列对比：questions 仅 rubric/question_types/version/updated_at 四列 75 题变化、**content_hash 264/264 相同**、其余字段/189 题/已有节点/源/边/旧审计均未变；audit_logs 最终 576；integrity ok、FK 0；最终备份 `s2-post-review-20261231-01.zip`（audit 576）verify ok、drill ok（`.cache/s2_drill/s2-final-20261231-02`，restored counts 一致 = 576、checks 全 true）、恢复库 API 与当前库代表对象全等。⑤ **验证**：全量 `pytest server/tests -q` → **3115 passed in 485.31s (0:08:05)**；ruff check/format 通过；gen_openapi --check 通过；check_links 1227 links / 93 md；md_check 145 files issues 0；check_env 12/1/0。⑥ **文档**：新增 `docs/plans/S2-ACCEPTANCE-REPORT.md`；更新 `TASK-S2-01.md`（本项）、`STATUS.md`、`CHANGELOG.md`、`START-HERE.md`、`S2-PREP.md`、`AGENTS.md`、`README.md` 摘要。未创建 git commit/push；第三、四章等仍移出 S2。
- **2026-12-30 技术准备完成（doing）**：用户指示“现在开工，完成 S2 数据处理的前置技术准备，文件处理我会单开对话”。① **S2-A（impl-content-pack，done）**：`tools/content_pack/{__init__,common,validate_content_pack,import_content_pack}.py` + `server/tests/test_content_pack.py` **202 条**；示例包（先把 sample-import 的 3 题经把关台审核为 approved）校验/导入/幂等/dry-run/只读校验/坏例/冲突整体回滚全过；不改 `content_hash`/`status`；不改 `shared/import-templates/content-pack-v1/README.md` 之外的非允许文件（README 仅第 4 节命令/输出/错误码/示例需先审批说明）。② **S2-B（impl-s2-api，done）**：`server/app/schemas/{rubrics,question_types}.py`、`server/app/repositories/{rubrics,question_types}.py`、`server/app/api/{rubrics,question_types}.py` + `server/tests/test_s2_content_api.py` **18 条**；4 个公开读接口（`GET /api/v1/rubrics`、`/rubrics/{id}`、`/api/v1/question-types`、`/question-types/{id}`）；`tools/gen_openapi.py` 描述/标签更新并重生成静态 OpenAPI（**45 paths / 63 operations / 111 schemas + 1 response / 59 个 422**）；`test_week3_contracts.py` 更新为 63/45/59/11 组；审核走既有把关台（未改 `reviews.py`）。③ **Lead 整合**：`server/app/backup.py` counts 加 `rubrics`/`question_types`（**11 表**；旧备份缺这两键兼容、其余键缺失仍报错）；`server/tests/test_backup_restore.py` counts 期望更新；新建 `server/tests/test_s2_acceptance.py` **1 条**（自建示例：题目审核 → 内容包导入 → rubric/题型卡审核 → 读接口 → 备份/校验/恢复 → 恢复库可读）；G0 真实库只读备份演练 `tools/backup_restore.py drill --db server/data/q1.db --files-dir server/data/files --work-dir .cache/s2_drill/g0-20261230` → `ok: true`，counts `{assets:5,figures:5,questions:264,sources:645,knowledge_nodes:141,knowledge_edges:139,audit_logs:264,jobs:0,users:0}`；只读基线：264 题全 approved、rubrics 0、question_types 0、users 0、teaching_paths 0。④ **验证**：全量 `pytest server/tests -q` → **3115 passed in 365.83s**；`ruff check --no-cache server/app server/tests` 通过、`ruff format --check` 76 files；`ruff check/format --config server/pyproject.toml tools/content_pack tools/gen_openapi.py` 通过（5 files）；`tools/gen_openapi.py --check` 通过。⑤ **未做/待另开对话**：S2-C 第一、二章内容处理（rubric/题型卡/新题型/锚点节点与 prerequisite 边/教学路径）待用户另开对话；真实本地库未导入任何内容包、未建账号；S2-V 独立复核待内容完成后；S2 验收报告待 S2-C 完成后写。⑥ 未 commit/push（按硬规则）。
- **2026-12-30 建卡（todo）**：用户指示“写 S2 任务卡，样板内容再缩为选修一第一二章，然后写一套处理的标准格式”。本轮只做文档与模板：新增规范 08（`docs/standards/08-content-processing-format.md`）、内容补全包模板与自建示例（`shared/import-templates/content-pack-v1/`）、本任务卡；同步 roadmap v1.4 / S2-PREP / STATUS / START-HERE / AGENTS / README / CHANGELOG 等文档的样板范围（第三、四章、疑难破、增分测评卷移出 S2）。**未开工**：未写服务端/工具代码、未改本地库、未导入、未审核、未提交未推送。
