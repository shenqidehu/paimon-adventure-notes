# shared/ — 跨模块契约与共享定义

- **状态（2027-01-01 收口）**：静态 OpenAPI 与运行时一致：**107 paths / 156 operations / 141 个 422 / 20 个 tags**（`ai` 组 34→36：新增 `POST /api/v1/ai/chat`（Bearer 登录用户；按管理员配置的任务路由调用 OpenAI 兼容 provider）与 `GET /api/v1/admin/ai/usage`（仅 admin；`items`/`next_cursor`/`total`/`summary`）；其余为四个 S3-D 列表新增 `total` 字段与描述更新）；`tools/gen_openapi.py --check` 通过；`test_week3_contracts.py` 常量 156/107/141、`ai: 36`。新题型 `GET /new-question-types` 可见性：匿名/其他成员只公开状态（`approved`/`approved_with_changes`）∪ 本人草稿，admin 全部；非公开详情对无权者 404。审计枚举仍 14 项（AI 执行失败审计复用 `ai_provider_config`，无新增）。迁移仍 0001–0010（未新增）。
- **状态（2027-01-01 收尾）**：`audit_log.schema.json` 的 `target_type.enum` 共 14 项（新增 `new_question_type`，位于 `ai_baseline_package` 与 `other` 之间），与 `server/app/schemas/reviews.py::AuditTargetType`、`repositories/reviews.py::AUDIT_TARGET_TYPES` 顺序一致；迁移 0010 up 会把旧口径 `target_type='other'` + `details.target='new_question_type'` 的新题型审计行回填为 `new_question_type`（down 归并 `other` 并写 `original_target_type` 标记，再 up 恢复）。OpenAPI 105 paths / 154 operations / 139 个 422 / 20 个 tags（`gen_openapi --check` 通过）。
- **状态（2027-01-01 中午，S3-D 进展 2）**：迁移 `0010_review_new_question_type` 把新题型接入把关台：`audit_log.schema.json` 的 `target_type.enum` 增加 `new_question_type`（14 项，顺序：… `ai_baseline_package`、`new_question_type`、`other`）；`reviews` 的 `ReviewTargetType` 6 项（新增 `new_question_type`）；静态 OpenAPI 路由未变（105 paths / 154 operations / 139 个 422 / 20 个 tags；`gen_openapi --check` 通过）。
- **状态（2027-01-01，S3-D）**：静态 OpenAPI 再次重生成并与运行时一致：**105 paths / 154 operations / 139 个 422 / 20 个 tags**（新增 `echo`、`practice`、`grading`、`selection-sheets`、`new-question-types` 5 组 30 操作：回响四阶、练习会话、批阅台、选题单组卷、新题型落库；对应迁移 `0009_s3_d` 9 表）；`tools/gen_openapi.py --check` 通过；`test_week3_contracts.py` 31 passed。契约草案（`contracts-v3.md`/`contracts-ai-v3.md`）语义未改。
- **状态（2026-12-31，S3 开工日）**：静态 OpenAPI 已重生成并与运行时一致：**85 paths / 124 operations / 110 个 422 / 15 个 tags**（新增 `notes`、`backups`、`print`、`ai`；rubrics/question-types 增草稿写接口；reviews/pending 增可选 `include_meta` 与 `title`/`summary`（默认不返回）；teaching-paths 增 `apply-preview`（公开只读）；knowledge 增知识总结卡/聚合；AI 34 条路由；备份/恢复 4 条；打印 7 条；notes 8 条）；`tools/gen_openapi.py --check` 通过。迁移新增 0006–0008（无 0005）。`contracts-v3.md`/`contracts-ai-v3.md` 契约草案语义未改（V3 完整能力仍标未实现）。下方/他处的旧状态行（如“第一周收口”“OpenAPI 骨架仅 health/capabilities”）为历史记录。
- 状态：V3 与 AI 契约草案已先行（2026-12-24 两轮补充）；**首批 12 个 JSON Schema 与 OpenAPI 骨架已于 2026-12-25 落地（TASK-S1-D1-04）**，并通过离线契约测试。**2026-12-31 第一周收口：12 Schema 与表骨架已落、5 组业务 API 按契约实现；静态 OpenAPI 仍只含 health/capabilities，业务路由待第三周契约补齐**（详见 [第一周周报](../docs/plans/WEEK1-REPORT-20261231.md)）。
- 负责人：契约任务负责人（Lead 审阅、冻结）
- 关联：[TASK-S1-D1.md](../docs/plans/TASK-S1-D1.md)、[需求 v1.5](../docs/product/requirements-v1.5.md)、[设计方案 v0.5](../docs/product/design-proposal-v0.5.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)

## 1. 当前文件清单

### 1.1 契约草案（2026-12-24）

- [contracts-v3.md](contracts-v3.md)：V3 契约草案——主库数据包/内容分享包/完整备份包、无账号本地档案与合并、个性化覆盖与 AI 修改手动批量上传、分享与主库贡献、问派蒙 AI Agent 与本地 API 配置、客户端 Agent（设备代理）、打印机/打印任务、接口清单。
- [contracts-ai-v3.md](contracts-ai-v3.md)：AI 契约草案——服务端 AI 配置中心（provider/任务路由/提示词版本/工具策略/用量）、AI 记忆（设置/条目/Provider/接口）、项目级 AI 基线（AIBaselinePackage/种子记忆/评测门禁）、依赖 extras 与安全约定。

### 1.2 首批 JSON Schema（12 个，2026-12-25，TASK-S1-D1-04）

基础 7 个：

| 名称 | 文件 | 说明 |
| --- | --- | --- |
| `source` | [source.schema.json](schemas/source.schema.json) | 出处簿条目：A/B/C 来源等级、来源类型、名称与版本、定位、URL、获取日期、录入人/审核人、审核状态、正确性核验记录、许可备注、使用范围、AI 信息。 |
| `knowledge_node` | [knowledge_node.schema.json](schemas/knowledge_node.schema.json) | 知识节点：节点类型、学科/学段/册次、课标依据、教材/教辅映射、重难点、素养、考频、难度、描述、教学路径标记（正常/跳过/待补）、审核状态、版本、来源引用。 |
| `knowledge_edge` | [knowledge_edge.schema.json](schemas/knowledge_edge.schema.json) | 知识节点关系：包含/前置/后继/易混/跨章同源/方法关联，起点/终点节点 ID、版本、来源引用。 |
| `question` | [question.schema.json](schemas/question.schema.json) | 题库题目：学科、作答形式、题干（文本/LaTeX/图形引用）、选项、答案、分步解析、评分细则采分点、知识点[]、题型[]、思考方式[]、素养[]、难度、来源[]、变式关系、AI 信息、审核状态、归属、内容哈希、版本与时间。 |
| `question_type` | [question_type.schema.json](schemas/question_type.schema.json) | 题型卡：知识点[]、思考方式[]、题眼信号、相似点、做题流程（步骤 JSON）、易错与规范、难度区间、考频、典型题引用、版本、来源[]、审核状态、AI 信息。 |
| `rubric` | [rubric.schema.json](schemas/rubric.schema.json) | 评分细则：绑定题目、采分点（id/描述/分值/给分条件/扣分条件/规范要求）、总分、依据来源、版本、审核状态、AI 信息。 |
| `audit_log` | [audit_log.schema.json](schemas/audit_log.schema.json) | 把关台/配置变更审计记录：对象类型与 ID、动作、提交人、审核人、结论、备注、细节、对象版本、时间。 |

AI 首批 5 个：

| 名称 | 文件 | 说明 |
| --- | --- | --- |
| `ai_provider_config` | [ai_provider_config.schema.json](schemas/ai_provider_config.schema.json) | 服务端 AI provider 配置：仅允许 `api_key_ref` 引用与可选 `api_key_masked` 只读掩码，含 `models[]`、超时、重试、并发、流式、代理、出网白名单、启用状态与时间；`additionalProperties: false`。 |
| `model_route` | [model_route.schema.json](schemas/model_route.schema.json) | 任务模型路由：9 类任务枚举、`provider_id`、`model`、`params`（temperature/top_p/max_tokens/context_budget/timeout_s）、`enabled`。 |
| `prompt_template` | [prompt_template.schema.json](schemas/prompt_template.schema.json) | 单文件两定义：`$defs.PromptTemplate`（id/task/name/variables/active_version）与 `$defs.PromptVersion`（id/template_id/version/template/status/changelog/created_by/published_at）；发布版本不可改。 |
| `memory_item` | [memory_item.schema.json](schemas/memory_item.schema.json) | 记忆条目：作用域（project/account/session）、类型、内容、来源、置信度、状态、时间、过期时间、可选向量；含 `scope=project` 只读种子语义的条件约束。 |
| `ai_baseline_package` | [ai_baseline_package.schema.json](schemas/ai_baseline_package.schema.json) | 项目级 AI 基线包：版本/schema/发布时间/最低版本、提示词[]、只读种子记忆[]、默认路由[]、工具权限策略、安全红线[]、评测用例[]、签名占位（`REPLACE_ME`）。 |

### 1.3 OpenAPI 骨架

- [q1-server-v1.yaml](openapi/q1-server-v1.yaml)：OpenAPI 3.1.0（`openapi: 3.1.0`），含 `GET /api/v1/health`、`GET /api/v1/capabilities`；`components.schemas` 定义 `HealthResponse`、`CapabilitiesResponse`、`ErrorResponse`（`error: {code, message, details}`），`404` 响应引用 `ErrorResponse`（经 `components.responses.NotFound`）。当前仅 health/capabilities，其余业务路由见 FastAPI 自动 `/openapi.json`，静态 yaml 待补（计划第三周契约补齐，含统一 422 `ErrorResponse`）。

### 1.4 第一周实现现状（2026-12-31）

> 口径：2026-12-31 S1 第一周收口（D1～D7 全部 done，已推送 `origin main`：`0a5b030`、`dd1580e`）。本小节只追加“Schema → 表/API”的实现映射，不改第 1.2/1.3 节契约内容与第 3 节枚举登记；进度以 [STATUS](../docs/plans/STATUS.md) 与 [第一周周报](../docs/plans/WEEK1-REPORT-20261231.md) 为准。

基础 7 个 Schema（表已建；有 API 的按契约实现并通过离线测试）：

| Schema | 对应表 | 第一周实现现状 |
| --- | --- | --- |
| `source` | `sources` | 出处簿 API `/api/v1/sources*` 6 路由（CRUD + 核验追加 + 过滤分页）；`level` CHECK `A/B/C`、`usage_scope` 许可规则（`global` 仅 `level in (A,B)` 且 `source_type` 非 `user_upload`/`web` 且已通过审核）已落地。 |
| `knowledge_node` | `knowledge_nodes` | 知识库节点 API `/api/v1/knowledge-nodes*` 5 路由；树/环/级联、教学路径 `normal`/`skip`/`pending` 与物理样例已落地。 |
| `knowledge_edge` | `knowledge_edges` | 知识库关系 API `/api/v1/knowledge-edges*` 5 路由；`prerequisite` 语义为 from 是 to 的前置。 |
| `question` | `questions` | 题库 API `/api/v1/questions*` 5 路由；SHA-256 内容哈希去重、变式关系、AI 信息字段、严格子模型口径已落地。 |
| `question_type` | `question_types` | 仅表骨架（0002）：无 CRUD/API；可作为把关台审核目标类型流转（需表中已有行）。 |
| `rubric` | `rubrics` | 仅表骨架（0002）：无独立 CRUD/API；题目内联 `rubric` 随 `/api/v1/questions*` 存取；可作为把关台审核目标类型流转（需表中已有行）。 |
| `audit_log` | `audit_logs` | 把关台 `/api/v1/reviews/*` 7 路由每次成功流转写一条审计记录；`GET /api/v1/reviews/audit-logs`、`GET /api/v1/reviews/audit-logs/{id}` 只读查询；无独立写接口。 |

AI 5 个 Schema（只有表骨架与契约校验；**无 CRUD/API、无管理后台、无自动提取**，S1 只落契约与表骨架，S3 起实现）：

| Schema | 对应表（0003：AI 8 表 + `memories_fts` 等） | 第一周实现现状 |
| --- | --- | --- |
| `ai_provider_config` | `ai_providers` | 表骨架；无明文 `api_key` 列。无 API。 |
| `model_route` | `ai_model_routes` | 表骨架。无 API。 |
| `prompt_template` | `prompt_templates`、`prompt_versions` | 表骨架；发布版本不可改的 DB 触发器/服务层保护尚未实现（S3 提示词管理前必须补）。无 API。 |
| `memory_item` | `memories`、`memories_fts`（FTS5 trigram 外部内容表 + 3 触发器）、`memory_settings`（默认行 `id=1`） | 表骨架与 FTS 同步已校验；`seed_memories` 6 类与 `memories.type` 7 类映射待 S3 前明确。无 API。 |
| `ai_baseline_package` | `ai_baselines` | 表骨架；`signature` 默认 `REPLACE_ME`，发布/加载流程须拒绝占位符。无 API。 |

- 另有 `ai_usage_logs` 表骨架；可选表 `tool_policies`、`ai_settings` 未建（后续 AI 配置任务补）。
- 12 个 Schema 的离线校验见 `server/tests/test_contracts.py`（60 条）；AI 8 表/FTS 校验见 `server/tests/test_db_ai.py`（33 条）；周验收 `server/tests/test_week1_acceptance.py`（10 条）含迁移全量往返 25 表、12 Schema、AI 表骨架与五组业务 API 最小闭环。
- 未落（后续）：静态 `q1-server-v1.yaml` 的 5 组业务路由与统一 422 `ErrorResponse`（第三周契约补齐）；`question_type`/`rubric` 独立 CRUD API；AI 配置中心/提示词管理/记忆/基线加载（S3）。

### 1.5 第二周新增（2026-12-27～28，S1-W2）

> 第二周未新增 JSON Schema 实体契约（表结构见迁移 `0004_week2_pipeline`）；新增的是导入模板、样板配置与自建示例，均不含用户上传数据。

| 路径 | 内容 |
| --- | --- |
| `import-templates/manifest.schema.json` | 导入包清单 `q1-import-v1` 的 JSON Schema：`format_version`、`name`、`subject`、`description?`、`entities`（`sources`/`knowledge_nodes`/`knowledge_edges`/`questions`/`audit_logs` 文件名映射）、`figures?`（`[{figure_id,file,media_type,sha256,size_bytes}]`）。 |
| `import-templates/README.md` | 导入包格式说明：目录布局（`manifest.json` + `entities/*.jsonl` + `figures.jsonl` + 图像）、六类实体字段定义表（与 `schemas/` 及表 CHECK 一致）、引用闭合、`content_hash` 现行口径、图像规则、错误码、导入器 `--rehash` 语义。 |
| `import-templates/sample-import/` | 自建示例包：3 出处、4 节点（含章/知识点）、3 关系、3 题（选择/解答/实验，自编短题）、1 张自建 PNG（`figures/ticker-tape-sample.png`）、1 条 figures、`audit_logs.jsonl` 空；供 `tools/import_template/validate_import_package.py` 与 `import_entities.py` 演示与测试。 |
| `import-templates/content-pack-v1/README.md` | **S2 内容补全包 `q1-content-v1`（2026-12-30 新增）**：给已入库题补评分细则（`rubrics.jsonl`）、题型卡（`question_types.jsonl`）与关联（`question_links.jsonl`）；manifest 字段、三类实体约束摘要、与 q1-import-v1 分工、校验/导入命令（S2-A 实现后）；完整规则见 [规范 08](../docs/standards/08-content-processing-format.md)。 |
| `import-templates/content-pack-v1/manifest.schema.json` | `q1-content-v1` manifest 的 JSON Schema（draft 2020-12，`$id: urn:q1:import:content-manifest:v1`）：`format_version=q1-content-v1`、`name`、`subject`、`description?`、`entities`（`rubrics`/`question_types`/`question_links` 三键必填）、`counts?`。 |
| `import-templates/content-pack-v1/sample-content-pack/` | 自建示例内容补全包（基于 `sample-import/` 的 3 道自建短题）：2 条 rubric、1 张题型卡、2 条 question_links；已通过 `rubric.schema.json`、`question_type.schema.json`、`manifest.schema.json` 校验；不含真实题目。 |
| `samples/teaching-paths/physics-senior.json` | 高中物理学校教学路径样板（`TeachingPathCreate` 可直接校验）：`人教版 必修第三册` → `skip`（学校教学跳过）、`人教版 选择性必修第一册` → `normal`、`人教版 选择性必修第二册` → `pending`（需先补修必修三）；兼容无空格与 D4 测试口径；说明选必一前置只挂真实需要的必修一/必修二力学与初中光学基础。 |
| `samples/teaching-paths/math-senior.json` | 高中数学样板：`人教A版必修第二册`/`必修第二册` → `normal`（第六章 平面向量及其应用）。 |

- 工具入口：`tools/import_template/validate_import_package.py <包目录>`（标准库校验，输出 JSON 报告，exit 0/1）；`tools/import_template/import_entities.py --package <包目录> --db <sqlite> --files-dir <资产目录> [--dry-run] [--rehash]`，或 `--entities-dir <dir> --root <dir>`（直接读 `*.jsonl` 实体目录，如 `corpus/entities` + `corpus`）。
- S2 内容补全包工具入口（2026-12-30 已实现）：`tools/content_pack/validate_content_pack.py <包目录> [--db <sqlite>]`（只读校验，输出 JSON，exit 0/1）；`tools/content_pack/import_content_pack.py --package <包目录> --db <sqlite> [--dry-run]`（先校验；单事务、幂等；写 draft；关联更新 questions 的 rubric/question_types/version/updated_at 并写 link_content 审计；不改 content_hash/status）。示例包需先把 `sample-import` 的题审核到 approved。
- 真实样板（用户上传数据，仅本地个人库）：`corpus/entities/questions.jsonl` 第一章 157 题（2026-12-28 00:16 导入）+ 第二章新增 107 题（00:50 左右导入）＝ **264 题**、5 张题目图像、sources 645 / knowledge_nodes 141 / knowledge_edges 139 / audit_logs 264；已导入 `server/data/q1.db` 与 `server/data/files`（gitignore，不入库）；导入时 `--rehash` 把旧口径 `content_hash` 按现行 D5 口径重算（第一章 157 + 第二章 107）。**公开仓库不包含该数据的任何内容。**

### 1.6 第三周补齐（2026-12-29，S1-W3）

- `openapi/q1-server-v1.yaml`：静态 OpenAPI 3.1.0 补齐为 **41 paths / 59 operations / 102 schemas + 1 response（NotFound）**（与运行时 `create_app().openapi()` 的 paths×methods、operationId、tags 一致；9 组路由 health/capabilities、sources、knowledge、questions、reviews、jobs、auth、ingest、teaching-paths）；**55 个 422 全部引用 `#/components/schemas/ErrorResponse`**（`error:{code,message,details}`），移除 `HTTPValidationError`/`ValidationError`；`tools/gen_openapi.py` 可重生成，`--check` 幂等（路由变更后需重跑）；测试 `test_week3_contracts.py` 31 条 + 既有 `test_contracts.py` 60 条。
- `import-templates/manifest.schema.json` 纳入契约测试（元校验 + 示例包 manifest 通过 + 15 个坏 manifest 被拒）。
- `contracts-v3.md` 顶部“实现状态（2026-12-29）”注记（S1 已实现/未实现；草案 §0～§8 正文未改）。
- `samples/eval-p1/`：P1 评测黄金样例骨架（README、`cases.jsonl` 3 个自建 case/5 题、`predictions-mock.jsonl`、`predictions-imperfect.jsonl`）；`tools/eval_p1.py`（8 项指标 `cut_count_exact`/`cut_match`/`stem_similarity`/`stem_exact`/`latex_exact`/`answer_exact`/`handwriting_exact`/`erased_exact`、`overall` macro 平均、`latency_ms`/`tokens`、`thresholds`/`passed`、errors、报告不回显原文、`--self-check`）；测试 `test_eval_p1.py` 26 条。真实 OCR/多模态素材待用户提供并脱敏。
- 说明：`GET /api/v1/assets/{asset_id}/content` 运行时 OpenAPI 自动 200 为 `application/json` + 空 schema（实际响应为二进制 Response）；静态与运行时一致沿用，后续可在路由层补 `response_class`。

## 2. 命名与 `$id` 规则

- JSON Schema 2020-12：`$schema` 固定 `https://json-schema.org/draft/2020-12/schema`；文件名 `<name>.schema.json`；`$id` 固定 `urn:q1:schema:<name>:v1`（`<name>` 与文件名前缀一致），**不写真实域名**。
- 每个文件顶层含 `title`/`description`/`type: "object"`/`properties`/`required`，并默认 `additionalProperties: false`（严格校验，未知字段被拒）。
- `prompt_template.schema.json` 为单文件两定义：顶层 `properties` 为两分支并集、`required` 为公共字段 `["id"]`、`additionalProperties: false`，`oneOf` 二选一引用 `$defs.PromptTemplate` 与 `$defs.PromptVersion`；两分支各自 `additionalProperties: false`。两种示例均可通过校验，任一分支缺必填字段均被拒。
- ID 统一 `string` + `minLength: 1`；时间统一 `string` + `format: date-time`（UTC ISO 8601）；可空时间用 `["string", "null"]` + `format: date-time`；可空引用/枚举用 `["string", "null"]`（或对应类型）并在 description 说明 null 语义。
- 密钥：AI Schema 只允许 `api_key_ref`（服务端加密凭据/环境变量引用）与可选 `api_key_masked`（只读掩码），**任何 AI Schema 的 `properties` 都不得出现名为 `api_key` 的明文字段**；`ai_provider_config.schema.json` 由 `additionalProperties: false` 拒绝未知字段（含往示例中塞入 `api_key`）。契约与示例中的密钥、模型、签名一律 `REPLACE_ME` 类占位符。
- 引用约定：`sources`/`basis_sources` 存 `source` 条目 ID；`knowledge_points` 存 `knowledge_node` ID；`question_types` 存 `question_type` ID；`thinking_methods` 存思考方式 ID/名称；`literacies` 存素养标签文本；`typical_question_ids` 存 `question` ID；`provider_id` 存 `ai_provider_config` ID；`owner_account_id`/`submitted_by`/`reviewed_by`/`created_by` 存账号 ID。不重复嵌套完整实体，完整出处签见 `source`。
- OpenAPI：前缀 `/api/v1`；错误统一 `{"error": {"code": "STRING_CODE", "message": "...", "details": {}}}`；时间 UTC；分页后续 `cursor/limit`；自建实例 `instance_role=self_hosted`、`upstream_publish=false`。

## 3. 枚举与字段补充说明（契约未明确、依需求/设计补充）

> 以下枚举/字段在 `contracts-v3.md` / `contracts-ai-v3.md` 未逐字定义，依需求 v1.5（FR-10/11/12/30～32）、设计方案 v0.5（2.1/2.4/2.5/5.x/13/14）与技术路线图 v1.2（第 4 节/5.3）把草案中的中文表述与示例落为机器可校验枚举/结构；不改变既有契约语义。若与契约草案冲突，以契约草案及 Lead 裁决为准。

1. **审核状态 `status`**（`source`、`knowledge_node`、`question`、`question_type`、`rubric`）：`draft`（草稿）、`pending_review`（待审）、`approved`（通过）、`approved_with_changes`（修改后通过）、`rejected`（驳回）、`archived`（下架）。提示词版本另有契约明确枚举 `draft|published|archived`，记忆条目另有 `active|disabled|expired`，均按契约原文，不复用审核枚举。
2. **出处簿 `source`**：`level` 为契约/FR-11 明确的 `A|B|C`；`source_type` 为补充枚举 `curriculum_standard|textbook|study_guide|gaokao_real|user_upload|web|self_authored|ai_generated`（课标/教材/教辅/高考真题/用户上传/网络/自建/AI 生成）；`usage_scope` 为补充枚举 `local_only|personal|global`（仅本地/个人库/总库，依 FR-11/FR-12 未授权素材边界）；`verification_records[].method` 为补充枚举 `independent_recalculation|cross_source_agreement|textbook_cross_check|manual_review|other`；`locator` 子字段、`ai_info`、`version`、`created_at`/`updated_at` 为补充字段；`version`/`url`/`retrieved_at`/`reviewed_by`/`license_note` 等可为 `null`。
3. **知识节点 `knowledge_node`**：`subject` 为补充枚举（chinese/math/english/physics/chemistry/biology/politics/history/geography/other）；`stage` 为 junior/senior/other；`node_type` 为`theme|chapter|knowledge_point|method|experiment|question_type_anchor`（主题/章节/知识点/方法/实验/题型挂载点）；`exam_frequency` 为 high/medium/low/unknown；`difficulty` 为补充整数 1–5（与题目难度标签体系独立）；`teaching_path` 按任务卡/设计 2.1 为 `normal`（正常）/`skip`（跳过）/`pending`（待补）；`description`、`textbook_mapping`、`supplementary_mapping`、`teaching_path_note`、`key_point`/`difficult_point`、`literacy_tags`、`version`、`sources` 为按设计 2.1/2.5 补充的结构化字段；`parent_id`/`module`/`volume` 可为 `null`。
4. **知识关系 `knowledge_edge`**：`relation_type` 按设计 2.1/2.5 为 `contains|prerequisite|successor|easily_confused|cross_chapter_same_origin|method_related`（包含/前置/后继/易混/跨章同源/方法关联）；未增加 `extends` 等契约外关系，确需新增走契约变更。`description`（可空）、`version`、`sources`、`created_at`/`updated_at` 为补充字段。
5. **题目 `question`**：`question_form` 为 `choice|fill_blank|solution|experiment`（FR-10 选择/填空/解答/实验）；`difficulty` 为 `basic|medium|gaokao_final|qiangji_reference|extension`（基础/中档/高考压轴/强基·清北参考/拓展，按技术路线图 5.3 难度标签）；`ownership` 为 `local|personal|global`（FR-12）；`variation.variation_type` 为 `original|variant_a|variant_b|variant_c|same_type|same_method_hard`（原题/A 换数据/B 换条件/C 换情境或结构/同类型题/同方法难题，按 5.3 补充）；`content_hash` 为 SHA-256 小写十六进制 64 位（补充）；`stem`/`options`/`analysis`/`rubric`/`ai_info`/`original_image_refs`/`owner_account_id`/`version`/`created_at`/`updated_at` 为补充字段；内联 `rubric.scoring_points[]` 与 `rubric` 实体采分点字段一致。
6. **题型卡 `question_type`**：`applicable_forms`、`question_signals`、`similarity_points`、`solution_flow`、`pitfalls_and_norms`、`difficulty_range`、`typical_question_ids`、`exam_frequency`、`ai_info` 为按 FR-10/设计 2.5、5.2 与题眼信号/易错与规范/难度区间/考频/来源[]/审核状态/版本口径补充的结构化字段；`status`/`version`/`sources`/`created_at`/`updated_at` 按任务卡与 FR-11。
7. **评分细则 `rubric`**：`question_id`（可空，通用评分细则为 null，补充）、`scoring_points[]`（`id`/`description`/`points`/`award_conditions`/`deduction_conditions`/`norm_requirements`，按 FR-10 与追加口径补充的结构化字段名）、`total_points`、`basis_sources`、`ai_info` 为补充字段；`status`/`version`/`created_at`/`updated_at` 按任务卡与 FR-11。`scoring_points` 至少 1 项。
8. **审计记录 `audit_log`**：`target_type` 为当前 12 类实体 + `other` 的补充枚举；`action` 为自由字符串（description 给出建议值：create/update/submit_review/approve/approve_with_changes/reject/publish/rollback/archive/disable/delete）；`decision` 为补充枚举 `pending|approved|approved_with_changes|rejected|published|rolled_back|archived|not_applicable`；`comment`/`details`/`target_version` 按任务卡“可加 comment/details”与设计 2.5 补充。
9. **AI provider `ai_provider_config`**：`scope` 固定 `server`（服务端实例级；客户端本地配置不在本 Schema）；`kind` 固定 `openai_compatible`；`api_key_masked` 为可选只读掩码（如 `sk-****`）；`timeout_s`/`max_retries`/`concurrency`/`stream`/`proxy`/`egress_allowlist` 按 AI 契约 1.1；`proxy` 可空字符串。明文 `api_key` 字段在任何层级均不允许。
10. **任务路由 `model_route`**：按 AI 契约 1.2 原文不设 `id`；`task` 9 项枚举按 1.2；`params.temperature`/`top_p`/`max_tokens` 必填，`context_budget`/`timeout_s` 可选（依 1.2 示例与 FR-30 模型参数补充）。
11. **提示词 `prompt_template`**：`PromptTemplate.active_version` 可空整数（尚未发布为 null）；`PromptVersion.published_at` 可空时间（草稿为 null）；`variables` 为变量名数组；发布版本不可改（published 只读、修改须新建草稿版本、回滚保留历史并审计）的语义写在 description 中，不在 Schema 层保存历史。
12. **记忆条目 `memory_item`**：`scope`/`type`/`source`/`status`/`embedding` 按 AI 契约 2.2；补充条件约束：`scope=project` 时 `source` 必须为 `baseline` 且 `owner_account_id` 必须为 `null`（项目级种子记忆只读、不归属账号）；`scope=account|session` 时 `owner_account_id` 必须为非空字符串；`expires_at`/`embedding` 可空。
13. **项目级基线 `ai_baseline_package`**：`version` 格式 `ai-baseline-vX.Y.Z`、`schema_version` 当前固定 `v1`、`min_client_version`/`min_server_version` 为 semver；`seed_memories[].type` 为 `identity|teaching_principle|subject_rule|output_rule|tool_rule|memory_rule`，`readonly` 固定 `true`（项目级种子记忆只读）；`routes` 按 AI 契约 3.1 用 `provider` 字段（与 `model_route.provider_id` 区分）；`tool_policy` 按 1.4；`eval_cases[].category` 8 项按 3.1；`signature` 仅占位（示例为 `REPLACE_ME`，真实签名由发布流程注入，不入库）。安全红线不可被实例/用户覆盖、教学原则只能经新基线版本修改并保留评测/回滚的语义写在 description 中。

## 4. 测试命令与校验范围

```powershell
.\.venv\Scripts\python.exe -m pytest server/tests/test_contracts.py -q
.\.venv\Scripts\python.exe -m pytest server/tests -q
python tools/check_links.py
.\.venv\Scripts\python.exe tools/check_env.py
.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests
```

- 2026-12-31 第一周收口实测（在仓库根执行）：`pytest server/tests/test_contracts.py -q` → `60 passed`；全量 `pytest server/tests -q` → `2533 passed`（约 3～8 分钟；含 1 条第三方 `StarletteDeprecationWarning`，不影响）；`python tools/check_links.py` 通过；`tools/check_env.py` → 通过 12 / 警告 1（当时工作区有未提交改动，预期）/ 失败 0；`ruff check` → `All checks passed!`，`ruff format --check` → `43 files already formatted`。
- 契约测试（`server/tests/test_contracts.py`，离线）覆盖：12 个 Schema 的元模式校验（`Draft202012Validator.check_schema`）与 `$schema`/`$id` 命名；每个 Schema 的合法示例全部通过；缺顶层必填字段被拒；`prompt_template` 两分支各自必填字段逐项删除被拒；未知字段被拒；全部 AI Schema 各层级 `properties` 不含 `api_key` 且原始文本无明文 `api_key` 字段定义，向 `ai_provider_config` 示例塞入 `api_key` 被拒；`memory_item` 的项目级/账号级条件约束；`ai_baseline_package` 种子记忆只读；OpenAPI YAML 关键结构文本断言（不导入 PyYAML）。
- 实现侧测试见 `server/tests/` 其余文件：表骨架 `test_db.py` 17、`test_db_business.py` 360、`test_db_ai.py` 33；五组业务 API `test_sources_api.py` 256、`test_knowledge_api.py` 485、`test_questions_api.py` 481、`test_reviews_api.py` 409、`test_jobs.py` 366；周验收 `test_week1_acceptance.py` 10；明细见 [第一周周报](../docs/plans/WEEK1-REPORT-20261231.md) 第 3.3 节。
- 说明：`.venv` 已装 PyYAML 6.0.2（第三周加入 dev 依赖）；未装 `rfc3339-validator`；契约测试用标准库 + `pytest` + `jsonschema` + PyYAML。

## 5. 第一、二周已落 / 后续待落（2026-12-28）

- **第一周已落（2026-12-25～12-31，D1～D7）**：12 个 JSON Schema（基础 7 + AI 5）与 `test_contracts.py` 60 条；`q1-server-v1.yaml` 静态骨架（仅 health/capabilities）；服务端迁移 `0001_init`～`0003_ai_skeleton`（25 表）、35 个 HTTP 操作、全量 `2533 passed`。详见 [STATUS](../docs/plans/STATUS.md) 与 [第一周周报](../docs/plans/WEEK1-REPORT-20261231.md)。
- **第二周已落（2026-12-27～28，W2-01）**：`import-templates/`（`manifest.schema.json`、README、自建 `sample-import/`）、`samples/teaching-paths/{physics,math}-senior.json`、`tools/import_template/{validate_import_package,import_entities}.py`；服务端迁移 `0004_week2_pipeline`（6 表，共 31 表）、新增 24 个 HTTP 操作（账户/会话 4、录入管线与资产 14、教学路径配置 6，合计 59）、全量 `2813 passed`；真实第一章样板仅本地导入 `server/data/`（不入库）。详见 [第二周周报](../docs/plans/WEEK2-REPORT.md) 与 [第二周任务卡](../docs/plans/TASK-S1-W2-01.md)。
- **第三周已落（2026-12-29，W3-01）**：静态 `openapi/q1-server-v1.yaml` 补齐 41 paths / 59 operations / 102 schemas + 1 response（NotFound） + 55 个 422 统一 `ErrorResponse`（`tools/gen_openapi.py --check` 幂等）；`import-templates/manifest.schema.json` 纳入契约测试；`contracts-v3.md` 顶部实现状态注记；`samples/eval-p1/` P1 评测黄金样例骨架 + `tools/eval_p1.py`；`test_week3_contracts.py` 31 条 + `test_eval_p1.py` 26 条；全量 `2894 passed`。详见 [S1 验收报告](../docs/plans/S1-ACCEPTANCE-REPORT.md)。
- **S2 技术准备已落（2026-12-30，TASK-S2-01-A/B/D 部分）**：`tools/content_pack/` 校验/导入器（202 测试）；服务端 `GET /api/v1/rubrics`、`/rubrics/{id}`、`/api/v1/question-types`、`/question-types/{id}` 4 个公开读操作（18 测试），静态 OpenAPI **45 paths / 63 operations / 111 schemas + 1 response + 59 个 422**；备份 counts 加 `rubrics`/`question_types`（旧备份缺这两键兼容）；`test_s2_acceptance.py` 1 条自建示例全链路；全量 **3115 passed**。S2-C 文件处理待另开对话。
- **后续待落**：
  - S2 样板内容与全链路（**技术准备已落；S2-C 文件处理待另开对话**；2026-12-30 再缩：物理选必一第一、二章（264 题）补 rubric/题型卡/新题型/前置关系与教学路径；第三、四章、疑难破、增分测评卷移出 S2**；数学平面向量移出一阶段样板；见 [S2 准备清单](../docs/plans/S2-PREP.md)、[TASK-S2-01](../docs/plans/TASK-S2-01.md)、[规范 08](../docs/standards/08-content-processing-format.md) 与 [content-pack-v1 模板](import-templates/content-pack-v1/README.md)）；真实 OCR/多模态 P1 评测素材待用户提供并脱敏。
  - 打印协议（ESC/POS 位图分片）、错误码表、事件定义：S1 起按 `/api/v1` 落地，当前未排期到日。
  - 静态 OpenAPI 为运行时生成：后续路由变更后需重跑 `tools/gen_openapi.py`；`question_type`/`rubric` 的读接口与 Schema 已落（S2-B），写接口仍走导入器。
- 后续实体按任务卡再落 Schema/OpenAPI：`Attempt`/`GradingReport`、`ReviewItem`、`Achievement`、`SelectionList`、`PrintJob`、`LibraryManifest`/`SyncState`、`PersonalOverride`、`ExportPackage`/`ImportJob`/`BackupPackage`、`Share`/`Contribution`、`Printer`、`Agent`/`AgentTask`、`ToolPolicy`/`MemorySettings`/`AIUsageLog`/`AIEvalCase`/`AIEvalResult` 等。
- 已有 Schema 的破坏性变更须新建版本（新 `$id`/新文件名或版本化路径），不原地改语义；契约未明确字段/枚举先在 README 第 3 节登记。

## 6. 规则

- 契约先行；破坏性变更新建版本；实现与测试以契约为准；本目录不放密钥与实现代码（只放 `REPLACE_ME` 占位符）。
- 新增枚举/字段须在本 README 第 3 节登记；不擅自改既有语义；与契约草案冲突时停止写入冲突文件并由 Lead 裁决。
- 子 Agent 只在任务卡白名单内写文件；契约冻结后由 Lead 统一更新 `STATUS.md`/`CHANGELOG.md`。

## 7. 边界

- 本目录不包含任何反代模块契约；本体只通过抽象的 OpenAI 兼容接口调用用户配置的 AI 服务；主库推送仅官方服务端；记忆大后端（Mem0 server/Graphiti/Letta/Memobase 等）列入 V4 远期规划，不默认引入。
- 不写真实域名、密钥、个人信息或用户素材；用户资料与未授权扫描件只留本地/个人库，不进公开仓库与公开构建。

## 8. 必读

- [规范 03 工程规范](../docs/standards/03-engineering-standards.md)
- [规范 04 安全与隐私](../docs/standards/04-security-and-privacy.md)
- [规范 05 多 Agent 协作](../docs/standards/05-multi-agent-collaboration.md)
- [规范 06 新会话开工与交接](../docs/standards/06-session-startup-and-handoff.md)
- [需求 v1.5](../docs/product/requirements-v1.5.md)（FR-11、FR-30～FR-32）
- [设计方案 v0.5](../docs/product/design-proposal-v0.5.md)
- [技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md) 第 4 节
- [V3 契约草案](contracts-v3.md) 第 0 节
- [AI 契约草案](contracts-ai-v3.md)
- [首日任务卡 TASK-S1-D1](../docs/plans/TASK-S1-D1.md)
- [STATUS 进度台账](../docs/plans/STATUS.md)、[第一周周报 WEEK1-REPORT-20261231](../docs/plans/WEEK1-REPORT-20261231.md)
