# 第一周周报与问题清单（2026-12-25 ～ 2026-12-31）

- 状态：final（2026-12-31 第一周收口；D7-03 Verifier 复核通过，无必须修复项）
- 日期：2026-12-31
- 负责人：Lead
- 关联：[STATUS.md](STATUS.md)、[开工计划 PLAN-20261225](PLAN-20261225-正式开工.md) 第 4/7 节、[首日任务卡](TASK-S1-D1.md)、[第二天任务卡](TASK-S1-D2.md)、[第三天任务卡](TASK-S1-D3.md)、[第四天任务卡](TASK-S1-D4.md)、[第五天任务卡](TASK-S1-D5.md)、[第六天任务卡](TASK-S1-D6.md)、[第七天任务卡](TASK-S1-D7.md)、[CHANGELOG](../../CHANGELOG.md)

## 1. 概览

第一周（S1 内容底座第 1 周）按开工计划完成（已推送 `origin main`，提交 `0a5b030`，2026-12-31 用户明确要求推送）：可安装可测试的服务端骨架、SQLite WAL + 迁移工具、首批 12 个 JSON Schema 与 OpenAPI 骨架、出处簿 / 知识库 / 题库 / 把关台 / 任务队列五组 API 与离线测试。全量 `pytest server/tests -q` → **2533 passed**；`ruff check` / `ruff format --check`、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py` 全部通过；未创建 commit/push；D7 本轮未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约与 `.gitignore`（`shared/schemas` 12 个与 `shared/README.md` 的改动属 D1）；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

## 2. 每日完成项

| 日期 | 任务卡 | 完成内容 | 测试增量 | Verifier 结论 |
| --- | --- | --- | --- | --- |
| 12-25 | [TASK-S1-D1](TASK-S1-D1.md) | 包骨架与 editable 安装；FastAPI 最小可运行（health/capabilities/统一错误格式）；SQLite WAL 连接与迁移工具（`0001_init`）；首批 12 个 JSON Schema（基础 7 + AI 5）+ OpenAPI 3.1 骨架；冒烟测试与开工日志 | 133 | 通过（无必须修复项） |
| 12-26 | [TASK-S1-D2](TASK-S1-D2.md) | `0002_business_core` 业务 10 表 + 22 索引 + 约束/外键/唯一；`0003_ai_skeleton` AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引；`test_db.py` 5 处隔离改造 | 526（+393） | 首轮发现 7 个 TEXT 主键漏 `NOT NULL`，修复并补 15 条回归后复测通过 |
| 12-27 | [TASK-S1-D3](TASK-S1-D3.md) | `errors.py`/`transaction.py`/`deps.py` 基础设施；出处簿 `/api/v1/sources*` 6 路由（CRUD + 核验追加 + 过滤分页 + `usage_scope=global` 许可规则）；PATCH 原子化许可校验 `update_source_checked` | 782（+256） | 首轮通过，但并发交错发现 PATCH 许可窗口；原子化加固 + 6 条并发/回滚测试后复测通过 |
| 12-28 | [TASK-S1-D4](TASK-S1-D4.md) | 知识库 `/api/v1/knowledge-nodes*` 5 路由 + `/api/v1/knowledge-edges*` 5 路由；父子层级/自父/多级环/删除保护/级联删边/边唯一；教学路径 `normal/skip/pending` 与物理样例（按 Schema `prerequisite`：from 是 to 的前置） | 1267（+485） | 通过（无必须修复项） |
| 12-29 | [TASK-S1-D5](TASK-S1-D5.md) | 题库 `/api/v1/questions*` 5 路由；服务端 SHA-256 内容哈希去重（含并发恰 1 成功）；变式关系父题/自引用/多级环/删除保护；AI 信息字段；严格子模型口径 | 1748（+481） | 首轮实现宽松口径被 Lead 裁决收紧为严格口径（显式提供子对象缺 required 子字段 422），修正后复核通过 |
| 12-30 | [TASK-S1-D6](TASK-S1-D6.md) | 把关台 `/api/v1/reviews/*` 7 路由（submit/decide/archive/withdraw + audit-logs + audit-logs/{id} + pending）；`X-Actor-Id` 轻量身份、member 越权 403、自审 403 `SELF_REVIEW_FORBIDDEN`；每次流转写 `audit_logs`；`source` 审核版本由 `audit_logs.target_version` 链维护（版次字符串不变） | 2157（+409） | 通过（无必须修复项） |
| 12-31 | [TASK-S1-D7](TASK-S1-D7.md) | 任务队列骨架：`jobs` 仓储 + asyncio `JobWorker` + 5 路由（创建/幂等键/列表/取消/重试）；原子认领、成功 done（`error` 清空）、失败重试指数退避 `base·2^(attempt-1)`、达 `max_attempts` → failed、未知 type 失败、running 中取消保持 cancelled、并发认领恰一、`run_forever`；周验收测试 `test_week1_acceptance.py` 10 条 + 本报告 | 2533（+376） | 见第 7 节（D7-03 复核中/结论） |

## 3. 交付物清单

### 3.1 代码（`server/app/`）

- 基础设施：`config.py`（`Q1_INSTANCE_ROLE`/`Q1_UPSTREAM_PUBLISH`/`Q1_DB_PATH`；自建实例恒不可推送）、`errors.py`（`AppError` 及子类 + `UnauthorizedError`/`ForbiddenError`）、`deps.py`（`get_db` 懒迁移+关闭连接）、`db/connection.py`（WAL/外键/busy_timeout=5000/`sqlite3.Row`）、`db/transaction.py`（显式 `BEGIN IMMEDIATE` 事务，异常/BaseException 回滚）、`db/migrations.py`（逐条执行、幂等、失败原子回滚）、`main.py`（`create_app()`、统一错误格式、路由挂载）。
- 迁移（`server/app/db/migrations/`）：`0001_init`（`app_meta`）、`0002_business_core`（业务 10 表 + 22 索引）、`0003_ai_skeleton`（AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引）。
- 领域模块（每模块 `schemas/` + `repositories/` + `api/`）：`sources`（6 路由）、`knowledge`（节点 5 + 关系 5 路由）、`questions`（5 路由）、`reviews`（7 路由）、`jobs`（5 路由 + `worker.py`）。合计 **35 个 HTTP 操作**（health 1 + capabilities 1 + sources 6 + knowledge 10 + questions 5 + reviews 7 + jobs 5 = 35）。

### 3.2 契约（`shared/`）

- `shared/schemas/*.schema.json` 12 个：基础 7（`source`、`knowledge_node`、`knowledge_edge`、`question`、`question_type`、`rubric`、`audit_log`）+ AI 5（`ai_provider_config`、`model_route`、`prompt_template`、`memory_item`、`ai_baseline_package`）；JSON Schema 2020-12、`$id = urn:q1:schema:<name>:v1`、AI Schema 无明文 `api_key` 属性。
- `shared/openapi/q1-server-v1.yaml`：OpenAPI 3.1.0 骨架（`/api/v1/health`、`/api/v1/capabilities`、`HealthResponse`/`CapabilitiesResponse`/`ErrorResponse`）；其余路由未补入静态 yaml（见第 6 节）。
- `shared/README.md` 第 3 节登记 13 条契约未明确枚举/字段补充。

### 3.3 测试（`server/tests/`）

| 文件 | 用例数 | 覆盖 |
| --- | --- | --- |
| `test_health.py` | 52 | health/capabilities、配置解析、角色/布尔、统一错误格式 |
| `test_db.py` | 17 | WAL/外键/迁移往返/失败回滚/幂等（`only_0001_dir` 隔离） |
| `test_contracts.py` | 60 | 12 个 Schema 元校验/示例/缺必填/AI 无明文 `api_key`/OpenAPI 结构 |
| `test_smoke.py` | 4 | health、capabilities、默认注册表迁移全量往返、契约校验 |
| `test_db_business.py` | 360 | 业务 10 表列/类型/枚举/JSON/CHECK/外键/唯一/索引/往返 |
| `test_db_ai.py` | 33 | AI 8 表/FTS5 同步/主键非空与拒绝 NULL/重复/约束/外键/索引/往返 |
| `test_sources_api.py` | 256 | 出处簿 CRUD/许可矩阵/分页/核验/注入/持久化/并发降级 vs global/并发 PATCH+DELETE |
| `test_knowledge_api.py` | 485 | 节点/关系 CRUD、树/环/级联、教学路径物理样例、过滤分页、jsonschema、注入/特殊 id |
| `test_questions_api.py` | 481 | 题目 CRUD、严格子模型 422、哈希/去重/并发、变式关系、AI 信息、过滤分页、注入/特殊 id |
| `test_reviews_api.py` | 409 | 把关台状态机全矩阵、身份/越权/自审、审计字段与 jsonschema、审计查询/待审列表、并发、事务回滚、注入/特殊 id |
| `test_jobs.py` | 366 | jobs 模型/仓储/API、幂等键、取消/重试、worker 成功/失败退避/未知类型/取消协作/并发认领/run_forever、注入/特殊 id |
| `test_week1_acceptance.py` | 10 | 周验收冒烟：health/capabilities、迁移全量往返 25 表、12 schema、AI 表骨架/FTS、sources/knowledge/questions/reviews/jobs 最小闭环 |
| **合计** | **2533** | 全量 `pytest server/tests -q` → `2533 passed` |

### 3.4 文档

- 任务卡：[TASK-S1-D1](TASK-S1-D1.md)～[TASK-S1-D7](TASK-S1-D7.md)（各含验证/复核记录与差异登记）；[STATUS.md](STATUS.md) 每日交接日志；[CHANGELOG.md](../../CHANGELOG.md) 每日条目；[开工计划](PLAN-20261225-正式开工.md) 每日日志；[START-HERE.md](START-HERE.md) 状态同步；[server/README.md](../../server/README.md)（目录、API 清单、哈希/子模型/状态机/身份口径）。

## 4. 测试与质量门禁

- `.\.venv\Scripts\python.exe -m pytest server/tests -q` → `2533 passed`（耗时约 7 分钟；第三方 `StarletteDeprecationWarning` 仍在，不影响）。
- `.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `43 files already formatted`。
- `.\.venv\Scripts\python.exe tools/check_env.py` → 通过 12 / 警告 1（工作区有未提交改动，预期）/ 失败 0。
- `python tools/check_links.py`、`.\.venv\Scripts\python.exe .cache/md_check.py` → 收尾复跑通过（数字见 STATUS 12-31 交接日志）。
- 独立 Verifier 复核（只读）：D1 通过；D2 发现 7 个 TEXT 主键漏 `NOT NULL` 修复后通过；D3 并发 PATCH 许可窗口加固后通过；D4 通过；D5 严格子模型口径修正后通过；D6 通过；D7 见第 7 节。
- 仓库（排除 `.venv/.git/.cache/.tools/.dsh-highres-vision/corpus`）无 `*.db`/`*.db-wal`/`*.db-shm` 残留；`server/data/` 不存在；未创建 commit/push。

## 5. S1 验收标准对照（开工计划第 7 节）

| # | 标准 | 状态 | 说明 |
| --- | --- | --- | --- |
| 1 | `shared/` 契约（JSON Schema/OpenAPI）首批落地并通过校验测试 | done（首批） | 12 Schema + OpenAPI 骨架 + 60 条契约测试；静态 OpenAPI 未补 sources/knowledge/questions/reviews/jobs 路由（第三周契约补齐） |
| 2 | FastAPI 服务可启动，`/api/v1/health`、`/api/v1/capabilities` 正常 | done | 真实 uvicorn 实测（D1、D3、D4、D5、D6、D7 均做过冒烟） |
| 3 | SQLite WAL + 迁移可回滚；外键/索引/约束生效 | done | `0001`～`0003`；业务 10 表 + AI 8 表 + `memories_fts` + 25 表全量往返；外键/CHECK/唯一/索引测试 |
| 4 | 出处簿、知识库、题库、把关台、任务队列 API 与离线测试通过 | done | sources 6 + knowledge 10 + questions 5 + reviews 7 + jobs 5 路由；`test_sources_api` 256 / `test_knowledge_api` 485 / `test_questions_api` 481 / `test_reviews_api` 409 / `test_jobs` 366 |
| 5 | 录入管线（上传→识别/校对→打标→审核）接口走通；教学路径可配置 | doing | 教学路径标记与物理样例已在 D4 完成；录入管线、教学路径配置 API 待第二周 |
| 6 | 备份/恢复演练通过 | todo | 第三周（2027-01-08～01-13） |
| 7 | `python tools/check_links.py` 通过；仓库无密钥/个人信息/未授权素材 | done | 通过；未读/未触碰并行会话的 `corpus/`（V4 数据处理试点产物，见第 6 节） |
| 8 | 开工前自检通过（`tools/check_env.py`、`tools/check_links.py`）；每轮交接记录在 STATUS | done | 每日交接日志已更新 |
| 9 | 形成 S1 验收报告与 S2 开工清单 | doing | 本第一周周报完成；S1 验收报告待第三周；S2 准备清单见第 8 节 |
| 10 | AI 配置/提示词/记忆/项目级基线契约与表骨架迁移/校验测试通过（不实现完整功能） | done（S1 范围） | 5 个 AI Schema + 60 条契约测试 + AI 8 表/FTS 33 条 + 周验收；`prompt_versions` 发布只读保护、可选表等遗留见第 6 节 |

## 6. 遗留问题清单（汇总 D2～D7 任务卡第 2/3 节）

### 6.1 契约/OpenAPI 与包级导出

- 静态 `shared/openapi/q1-server-v1.yaml` 只含 health/capabilities；sources/knowledge/questions/reviews/jobs 路由未补入；FastAPI 自动 `/openapi.json` 的 422 仍引用默认 `HTTPValidationError`（非统一 `ErrorResponse`）——建议第三周契约任务补齐（含统一 422 错误响应）。
- `server/app/schemas/__init__.py`、`repositories/__init__.py` 仅包级导出 sources；knowledge/questions/reviews/jobs 可从子模块导入（功能正常），可后续补齐。

### 6.2 AI 表骨架/契约（S3 前处理）

- `prompt_versions` 发布版本不可改的 DB 触发器/服务层保护尚未实现（AI 契约 1.3；S3 提示词管理前必须补，新迁移 `0004_*` 或服务层）。
- 可选表 `tool_policies`、`ai_settings` 未建（当前工具策略只在 `ai_baselines.tool_policy` JSON）；后续 AI 配置任务补。
- `ai_baseline_package.seed_memories` 6 类（`identity`/`teaching_principle`/…）与 `memories.type` 7 类映射待 S3 前明确（建议种子记忆只存基线 JSON，不改 `memories.type` 枚举）。
- `ai_baselines.signature` 默认 `REPLACE_ME`；发布/加载流程必须拒绝占位符、`published_at` 由发布流程显式写入。
- DB 层未强制的应用层校验：`ai_providers.models` 至少 1 项、`base_url` URI、`prompt_templates.variables` 不重复、`ai_baselines.version` 格式 `ai-baseline-vX.Y.Z`、`min_client_version`/`min_server_version` semver、JSON 内部 required 子字段等（由 Pydantic/JSON Schema 校验）。

### 6.3 基础层健壮性

- **懒迁移并发**：`deps.get_db` 每请求 `apply_migrations`，`migrations.py` 先读已应用集合再逐个 `_apply_one`，无进程内锁；并发首次迁移时可能一个线程 `MigrationError: table app_meta already exists`（Verifier 复现 3/3）；`connect()` 首次并发 `PRAGMA journal_mode=WAL` 也可能 `database is locked`。建议：`_apply_one` 在 `BEGIN IMMEDIATE` 后重读已应用版本（double-check）或 `get_db` 加进程级锁，`connect()` WAL PRAGMA 加重试；补并发首次迁移测试。
- **外部 SQL 直插坏行**：`sources.locator='{}'`、`knowledge_nodes.description='{}'`、`questions.stem='{}'`/`ai_info='{}'`、`audit_logs` 非时间/非 JSON 等缺子字段或非法默认占位行，经 API 读回会 500 `INTERNAL_ERROR`（统一格式、无泄露；API 创建不会产生）；建议 `_decode_*_row` 补默认子字段或迁移收紧默认。
- **环/变式链深度上限 1000**：直接 SQL 构造 >1000 深度链后把根挂到最深叶会放行成环（正常教学数据远小于上限）；建议改带 `visited` 集合的有界环检测或提高上限并对超深链直接拒绝。
- **`sleep(0.02)` 后严格 `updated_at >` 断言**（D3/D4/D5 测试）：极端时钟粒度/回拨下可能 flaky；建议改 `>=` + 字段变化或注入可控时钟。
- 未捕获 500 通用格式、外部直插坏行、显式 `verified_at: null`、OpenAPI 422 schema 等目前由 Verifier 独立脚本覆盖，未进正式测试。

### 6.4 状态机/身份（第二周账户/会话骨架时收紧）

- 既有 `sources`/`knowledge_nodes`/`questions` PATCH 仍可直接改 `status` 且不写审计（D3～D5 契约与测试依赖；D6 未改）；第二周账户/会话骨架落地时统一收紧（各实体 PATCH 不再接受 `status` 或要求走把关台），届时更新既有测试。
- `source` 审核版本口径（Lead 裁决）：`sources.version` 是 TEXT 版次字符串不可自增；`source` 的整数审核版本号由 `audit_logs.target_version` 链维护（无审计记录初值 1，每次流转 +1）；`GET /sources/{id}.version` 仍返回版次字符串；其余 4 表用表内整数 `version = version + 1`。`source` 审核版本号只随把关台流转递增，可能与 PATCH 直改的 `status` 不同步；第二周可评估新迁移显式拆分版次字段与审核版本号（+ D3 契约变更）。
- `X-Actor-Id` 为轻量明文头（任意声明、多值取第一），第二周换 Bearer 会话；`actor_role` 参数不用于授权（已实现）；直调仓储非法 `action`/`decision` 抛 `ValueError`（API 经 Pydantic 枚举校验不可达）；`action=""`/`target_id=""` 精确过滤返回空列表 200；合并 pending 游标可构造合法偏移（只读）；`source` 审核版本取 `MAX(target_version)`（外部直插更高审计行会跳变）；无审计记录的异常 pending source 行 `version` 回退初值 1。

### 6.5 题库/知识库/出处簿细节

- 内容哈希无 DB 层唯一索引/触发器（应用层 `BEGIN IMMEDIATE` 单事务查重 + 并发测试保证）；UNIQUE 异常兜底路径 `details` 无 `existing_id`（正常去重路径必带）。
- `_translate_edge_integrity_error` 把任何 CHECK 都映射 `SELF_LOOP_EDGE`（当前表 CHECK 仅自环/枚举/JSON/version 且模型已前置校验，未来新增 CHECK 需细分）；`parent_id=""`/`variation.parent_id=""` 按不存在处理 404。
- `sources` 许可规则 `usage_scope=global` 仅 `level in (A,B)` 且 `source_type not in (user_upload, web)` 且 `status in (approved, approved_with_changes)`（D3 已实现，含 PATCH 原子校验）；D6 后 `status` 经把关台流转亦满足。
- `reviewed_by` 允许空串、`entered_by`/`verified_by`/`result` 未设 max_length（Schema 未要求，后续防滥用再收紧）。

### 6.6 任务队列（S1 骨架边界）

- 不新增迁移/列：`jobs` 表沿用 0002 的 15 列，无 `available_at`；退避在 worker 内 `await sleep(backoff)` 实现（`sleep` 可注入）；S1 不保证 exactly-once（handler 失败重试可能重复执行）；不接入真实 AI/OCR（`noop` 为示例 handler）。
- handler 抛 `asyncio.CancelledError` 或 `BaseException` 时直接传播、不标记失败，任务保持 `running`（`attempts` 已 +1）；S1 无回收 running 的租约/心跳机制；后续需要跨进程/重启退避或回收 running 时评估新增 `available_at`/租约列迁移与 worker 心跳。
- `JOB_DUPLICATE`（409，UNIQUE 异常且无法重查时兜底；正常幂等命中返回 200 已有任务）；`mark_failed_attempt` 可选 `max_attempts` 参数（默认 3，worker 以关键字传入）；`mark_done` 清空 `error`；`handlers` 映射完全替换默认（不自动合并 `noop`）；`JobCreate` 不做 strip（`type=" "` 合法）；未实现可选 `update_tokens`（`tokens` 由成功 `JobResult` 一次写入）。
- `type` 不限定枚举（S1 允许任意非空字符串；worker 对未注册 handler 的类型按失败处理）；静态 OpenAPI 未补 jobs 路由（FastAPI 自动 `/openapi.json` 已含）。
- **D7 加固（Verifier 复核后 Lead 要求，已落盘）**：① `JobResult.tokens` 上限 `2**63 - 1`（`MAX_SQLITE_INTEGER`），超限按非法返回值走失败尝试、不抛 `OverflowError`、不滞留 running；`mark_done` 前置校验非法 tokens → 422 不写库；② `_format_exception` 经 `_sanitize_message` 基本脱敏（凭据键值、Windows 盘符路径、常见 Unix 绝对路径前缀替换 `***`）后再截断 500、不写堆栈；已知不覆盖 UNC 路径、无盘符相对路径、带空格 Windows 路径后段、非上述前缀 Unix 路径、其它格式密钥（S2 接入真实 handler 前可增强或明确约定）；③ `run_once` 把 `connect` + `apply_migrations` 一并纳入 `_MIGRATION_LOCK`（锁在认领/执行 handler 前释放），同进程首次并发不再 `database is locked`；跨进程首次 WAL/迁移竞争仍属 D3 登记基础层缺陷；④ `create_job` 的 `idempotency_key is not None` 即查重（空串直调也幂等；API 层 `min_length=1` 拒绝空串 422）。

### 6.7 工程/流程

- 全量测试耗时约 7 分钟（`test_reviews_api.py` 409 条每条独立 TestClient+DB 等）；后续可适度合并参数化组合，当前保留覆盖。
- 工作区并行会话未跟踪内容：`docs/architecture/data-preprocessing-v0.1.md`、`corpus/`、`tools/data_prep/`（V4 数据处理试点，`corpus/` 可能来自用户资料，仅本地素材边界）；不属本轮，未读 `corpus/` 内容、未触碰；**不得提交进公开仓库**，其归属与是否忽略由用户/并行会话决定。
- 推送记录（2026-12-31 更新）：D1～D7 改动已按用户要求提交并推送 `origin main`（`0a5b030` 功能提交、`dd1580e` 推送记录提交；工作区干净）；仅本地不入库：`corpus/`、`tools/data_prep/`（已加入 `.gitignore`）。
- 打印机硬件 2027-01-25 前不碰；反代模块不进主仓库；核心不装 Mem0/LangMem。

## 7. D7-03 独立复核

- `verifier-d7` 只读复核结论：**通过，无必须修复项**（首轮全量 `2486 passed`、独立脚本 3122 项检查 0 失败；加固后复测全量 `2533 passed`、独立复测 338 项检查 0 失败）。覆盖 D7-01 任务队列 API/worker/并发/取消/退避/幂等与 D7-02 周验收测试/本周报。
- 复核核对：jobs 5 路由与错误码（`JOB_NOT_FOUND`/`JOB_NOT_CANCELLABLE`/`JOB_NOT_RETRYABLE`/`VALIDATION_ERROR`）全部符合；幂等键同 key 201→200 同一 `JobOut`、并发同 key 恰 1×201+1×200；取消/重试状态机；worker 成功（noop/sync/async/`JobResult` tokens）、失败退避 `[0.5, 1.0]` → 第 3 次 failed 不再认领、失败后成功 `error is None`、未知 type 失败、queued 取消不认领、running 中取消保持 cancelled 不写 result/tokens/error、`ctx.is_cancelled()`、`CancelledError`/BaseException 传播、非法 handler 返回值按失败尝试、并发认领恰一（10 轮/`asyncio.gather`/4 线程）、`run_forever` 可退出、连接 finally 关闭、SQL trace 单事务、参数化 SQL、无第三方依赖；周验收测试 10 条全 `tmp_path` 无默认 DB 命中；周报统计与实测一致（首轮 2486；加固后 2533 = 52+17+60+4+360+33+256+485+481+409+366+10）、S1 验收标准对照合理、遗留清单完整、链接通过；白名单/无 DB 残留/未 commit。
- 首轮另实测 3 个非阻塞边界 + 1 个 docstring 小项，Lead 按“质量优先”要求加固并复测通过：① tokens 上限 `2**63 - 1`（超限按失败尝试、不抛 `OverflowError`、`mark_done` 非法 tokens 422 不写库）；② `jobs.error` 基本脱敏（凭据键值/Windows 盘符路径/常见 Unix 绝对路径前缀 → `***`，普通消息不误伤；已知不覆盖 UNC、带空格 Windows 路径后段、裸 Basic、非列表 Unix 前缀、其它格式密钥）；③ 同进程首次并发 `run_once` 把 `connect` + `apply_migrations` 纳入 `_MIGRATION_LOCK`（慢 handler 阻塞时另一 worker 仍能完成）；④ `create_job` 空串 `idempotency_key` 直调也幂等（API 层 422）。详见 `TASK-S1-D7.md` 第 3 节。

## 8. S2 准备清单

1. **样板内容（一阶段）**：
   - 数学：人教 A 版必修第二册**平面向量**（教材第六章；节点：概念、线性运算、平面向量基本定理及坐标表示、数量积、应用）；验收量：题型卡 6–10 张、审核题 40–60 道、新题型 3–5 个。
   - 物理：人教版 2019 **选择性必修第一册全册**（第一章动量守恒定律、第二章机械振动、第三章机械波、第四章光）；每章题型卡 5–10 张、审核题 30–50 道、新题型 5–8 个；覆盖主要计算题与必做实验评分细则。
   - 分两批：S2a（数学平面向量 + 物理第一章动量）；S2b（物理第二至四章）。
   - 教学路径：学校跳过必修第三册；必修三节点标 `skip`（学校教学跳过），选必一前置只挂必修一/二力学与初中光学基础，选必二需要必修三的节点标 `pending`（需先补修必修三）。D4 已用物理样例验证 `prerequisite` 方向（from 是 to 的前置）。
2. **真实素材与评测**：
   - 用户资料根目录 `D:\归档\资料`（仓库外、仅本地、只读、不入库）：2026 版 5·3 高中同步物理选必一（主书 117 页 / 答案册 89 页 / 疑难破 78 页 / 增分测评卷 25 页）与 2026 版 53 高中知识清单数学 552 页；均为纯图像 PDF（无文本层）。
   - 真实 OCR/多模态评测、切题与黄金样例尚未做；素材使用前需按个人信息/水印情况脱敏；真实答卷评测待素材；不将未授权扫描件放入公开仓库/网页/构建。
   - 样板数据导入模板（JSON/CSV 字段定义与校验脚本）第二周完成，并用示例数据走通入库→审核→发布。
3. **第二周任务（2027-01-01～01-07，按开工计划第 5 节）**：
   - 录入管线：上传/拍照 → 内容寻址存储 → 切题/识别任务（可插拔，先 mock/手动）→ 人工校对 → 打标（知识点/题型/思考方式/难度/来源）→ 提交审核。
   - 手动录入与编辑接口；原图/切图/资源文件目录与哈希校验。
   - 教学路径配置 API 与样板配置（数学平面向量、物理选必一；物理必修三跳过）。
   - 样板数据导入模板；账户/会话骨架（本地开发用户、密码哈希、Bearer 会话）；不实现 V3 共享/Agent。
   - 周末验收：录入→审核→发布全链路 API 测试通过。
4. **建议第二周优先处理的加固项**：懒迁移并发（double-check/进程锁/WAL 重试）；各实体 PATCH 收紧 `status`（走把关台）并评估 `source` 版次字段与审核版本号显式拆分；外部坏行默认值兜底；静态 OpenAPI 补全 5 组路由与统一 422 `ErrorResponse`；包级导出补齐；把 Verifier 独立脚本中的并发/500/坏行场景补进正式测试。

## 9. 风险与建议

- 单人开发时间估算可能偏乐观；第二周录入管线/账户会话/教学路径/导入模板任务较密，建议保留缓冲并优先保证测试与数据正确性。
- 真实 OCR/多模态评测依赖素材脱敏与工具（OCR/渲染工具未安装、未实测），不阻塞 S1 服务端；V4 数据处理试点属并行会话，与本轮无关。
- 推送状态（2026-12-31 更新）：D1～D7 已提交推送 `0a5b030` / `dd1580e`；仅 `corpus/` 与 `tools/data_prep/`（用户资料派生/本机路径）留在本地并已 gitignore，不进入公开仓库。
- `corpus/` 含用户资料派生内容，仅本地，不得进入公开仓库/网页/构建；`git status` 中可见，需由用户决定是否加入忽略规则（本轮未改 `.gitignore`）。
