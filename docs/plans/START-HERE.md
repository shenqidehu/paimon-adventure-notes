# 新对话开工入口（START HERE）

> 你是接续“派蒙的冒险笔记”的新对话。先读这页，按 [STATUS.md](STATUS.md) 领取任务；不要从旧对话记忆推断进度。

## 现在是什么状态

- **2026-12-31：S1 第一周收口，D1～D7 全部 done**。`server/` 可安装、可启动、可测试：SQLite WAL + 迁移 0001～0003（25 表含 18 业务/AI 表 + `memories_fts` + 影子表）；12 个 JSON Schema + OpenAPI 3.1 骨架；**35 个 HTTP 操作**——`/api/v1/health`、`/api/v1/capabilities`、出处簿 `/sources*`（6）、知识库 `/knowledge-nodes*`（5）+ `/knowledge-edges*`（5）、题库 `/questions*`（5）、把关台 `/reviews/*`（7）、任务队列 `/jobs*`（5）+ `app/worker.py`（`JobWorker`）。
- 全量测试 `pytest server/tests -q` → **2533 passed**（`test_jobs.py` 366、`test_week1_acceptance.py` 10，其余见周报统计）；`ruff check` / `ruff format --check`、`tools/check_env.py`（12 通过 / 1 警告 / 0 失败）、`python tools/check_links.py`、`.cache/md_check.py` 全部通过；2026-12-31 已按用户要求提交并推送 `origin main`（`0a5b030` 功能提交、`dd1580e` 推送记录提交），工作区干净。
- 设计基线：需求 v1.5、设计方案 v0.5、路线图 v1.4、架构总览 v0.6、技术路线图 v1.2、V3 契约草案 + AI 契约草案、ADR-0001～0009。
- 第一周周报：[WEEK1-REPORT-20261231.md](WEEK1-REPORT-20261231.md)（完成项、测试统计、S1 验收标准 10 项对照、遗留问题清单、S2 准备清单、风险与建议）。详细进度见 [STATUS.md](STATUS.md) 交接日志。
- 最新提交 `dd1580e`（`docs: 记录 S1 第一周推送结果`），其上为 `0a5b030`（`feat(server): S1 第一周开工——服务端骨架、契约、数据库迁移与五组业务 API`）；已推送 `origin main`（`2e02f7f..dd1580e`），`git status --short` 应为干净（硬规则：不自动 commit/push，后续改动需用户明确要求再推送）。仅本地、不入库：`corpus/`、`tools/data_prep/`（V4 数据处理试点产物，含用户资料派生内容/本机路径，已加入 `.gitignore`；不要读 `corpus/` 内容、不要提交进公开仓库）；`docs/architecture/data-preprocessing-v0.1.md` 已脱敏入库（草案）。

## 5 分钟必读

1. [AGENTS.md](../../AGENTS.md) —— 硬规则（密钥、网页审批、硬件时间、不自动提交等）。
2. [STATUS.md](STATUS.md) —— 当前快照、任务看板、环境事实、下一步、交接日志。
3. 本页与 [WEEK1-REPORT-20261231.md](WEEK1-REPORT-20261231.md)。
4. 首日至第七天任务卡：[TASK-S1-D1.md](TASK-S1-D1.md)、[TASK-S1-D2.md](TASK-S1-D2.md)、[TASK-S1-D3.md](TASK-S1-D3.md)、[TASK-S1-D4.md](TASK-S1-D4.md)、[TASK-S1-D5.md](TASK-S1-D5.md)、[TASK-S1-D6.md](TASK-S1-D6.md)、[TASK-S1-D7.md](TASK-S1-D7.md)（已完成，留作历史与验证记录；各含差异登记与遗留项）。
5. [规范总览](../standards/README.md) 与 [03 工程](../standards/03-engineering-standards.md)、[04 安全](../standards/04-security-and-privacy.md)、[05 协作](../standards/05-multi-agent-collaboration.md)、[06 开工与交接](../standards/06-session-startup-and-handoff.md)。
6. 需要时再看：[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4/6/10 节、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[AI 契约草案](../../shared/contracts-ai-v3.md)、[开工计划](PLAN-20261225-正式开工.md)（第 5 节第二周、第 7 节 S1 验收标准）。

产品与设计长文不必第一轮全读；任务卡“输入”列了具体章节。

## 第一条命令（开工自检）

```powershell
git status --short
git log --oneline -3
.\.venv\Scripts\python.exe tools/check_env.py
python tools/check_links.py
```

预期：Python 3.12.10、SQLite FTS5 可用、依赖齐全、工作区状态与 STATUS 一致。自检失败先修环境，不要跳过。

## 开发环境（已就绪）

- 项目虚拟环境 `.venv/` 已创建（已 gitignore，不入库），依赖已装好：fastapi 0.168.4、uvicorn 0.58.0、pydantic 2.14.4、pytest 9.2.0、httpx 0.29.0、jsonschema 4.26.0、ruff 0.17.8；`.venv` 未装 PyYAML / rfc3339-validator（契约测试不依赖 PyYAML）。
- 所有 Python 命令用 `.\.venv\Scripts\python.exe`；不往系统 Python 装包。
- 依赖清单在 `server/pyproject.toml`；`.\.venv\Scripts\python.exe -m pip install -e "server[dev]"` 已执行（editable 安装 `paimon-notes-server 0.1.0`，依赖均 already satisfied，不重复下载）。
- 换机器重建：`python -m venv .venv`，再 `.\.venv\Scripts\python.exe -m pip install fastapi uvicorn pytest httpx jsonschema ruff`。

## 下一步：第二周（2027-01-01～01-07）

按 [开工计划](PLAN-20261225-正式开工.md) 第 5 节执行；先建第二周任务卡（如 `TASK-S1-W2-01.md`，字段：目标/输入/允许写路径/产出/验收），再按 Implementer → Verifier → Lead 收尾推进：

1. **录入管线**：上传/拍照 → 内容寻址存储 → 切题/识别任务（可插拔，先 mock/手动）→ 人工校对 → 打标（知识点/题型/思考方式/难度/来源）→ 提交审核。
2. **手动录入与编辑接口**；原图/切图/资源文件目录与哈希校验。
3. **教学路径配置 API 与样板配置**（数学平面向量、物理选必一；物理必修三跳过）。
4. **样板数据导入模板**（JSON/CSV 字段定义与校验脚本）；用示例数据走通入库→审核→发布。
5. **账户/会话骨架**：本地开发用户、密码哈希、Bearer 会话；不实现 V3 共享/Agent。建议同步收紧各实体 PATCH 的 `status`（改走把关台）、用 Bearer 会话替换 `X-Actor-Id` 轻量头。
6. **周末验收**：录入→审核→发布全链路 API 测试通过。

建议优先加固项（详见周报第 6 节与各任务卡遗留）：懒迁移并发（`BEGIN IMMEDIATE` 后重读已应用版本 / `deps.get_db` 进程级锁 / `connect()` WAL PRAGMA 重试）；各实体 PATCH 收紧 `status` 并评估 `source` 版次字段与审核版本号显式拆分；外部坏行默认值兜底（`_decode_*_row` 补默认或迁移收紧默认）；静态 `shared/openapi/q1-server-v1.yaml` 补全 5 组业务路由与统一 422 `ErrorResponse`；`schemas/__init__.py`/`repositories/__init__.py` 包级导出补齐；把 Verifier 独立脚本中的并发/500/坏行场景补进正式测试；`sleep(0.02)` 时间断言改可控时钟。

## 第一周已完成（2026-12-25～12-31，留作记录）

| 日期 | 任务卡 | 完成内容 | 测试增量 | Verifier |
| --- | --- | --- | --- | --- |
| 12-25 | [TASK-S1-D1](TASK-S1-D1.md) | 包骨架与 editable 安装；FastAPI 最小可运行（health/capabilities/统一错误格式）；SQLite WAL 连接与迁移工具（`0001_init`）；12 个 JSON Schema + OpenAPI 3.1 骨架；冒烟测试与开工日志 | 133 | 通过 |
| 12-26 | [TASK-S1-D2](TASK-S1-D2.md) | `0002_business_core` 业务 10 表 + 22 索引；`0003_ai_skeleton` AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引 | 526（+393） | 发现 7 个 TEXT 主键漏 `NOT NULL`，修复后通过 |
| 12-27 | [TASK-S1-D3](TASK-S1-D3.md) | 基础设施（errors/transaction/deps）；出处簿 `/sources*` 6 路由、许可规则、核验追加、PATCH 原子化许可校验 | 782（+256） | 首轮通过，并发 PATCH 许可窗口加固后复测通过 |
| 12-28 | [TASK-S1-D4](TASK-S1-D4.md) | 知识库 `/knowledge-nodes*` 5 路由 + `/knowledge-edges*` 5 路由；树/环/级联；教学路径 `normal/skip/pending` 与物理样例 | 1267（+485） | 通过 |
| 12-29 | [TASK-S1-D5](TASK-S1-D5.md) | 题库 `/questions*` 5 路由；SHA-256 内容哈希去重（含并发）；变式关系；AI 信息字段；严格子模型口径 | 1748（+481） | 严格口径修正后通过 |
| 12-30 | [TASK-S1-D6](TASK-S1-D6.md) | 把关台 `/reviews/*` 7 路由；`X-Actor-Id` 轻量身份、越权/自审拒绝；每次流转写 `audit_logs`；`source` 审核版本由审计链维护 | 2157（+409） | 通过 |
| 12-31 | [TASK-S1-D7](TASK-S1-D7.md) | 任务队列 `/jobs*` 5 路由 + asyncio `JobWorker`（原子认领、成功清 `error`、失败指数退避、`max_attempts` → failed、取消协作、并发认领恰一、`run_forever`）；周验收测试 10 条 + 周报 | 2533（+376） | 通过；4 项加固（tokens 上限、error 脱敏、首次并发锁、空串幂等键）复测通过 |

## 硬边界速查

- 不创建 commit/push，除非用户明确要求；2026-12-24 开工准备与文档修订两批改动已获用户明确要求推送并已推送（记录见 [STATUS.md](STATUS.md) 交接日志）。
- 不改 `website/`、`index.html`；任何 UI 先出效果图并经用户审批。
- 打印机硬件 2027-01-25 后；反代模块不进主仓库；不写密钥、个人信息、用户素材。
- 核心不装 Mem0/LangMem；S1 只落 AI 配置/提示词/记忆/基线的契约与表骨架，不做完整功能。
- 新依赖先写进 `server/pyproject.toml` 并说明理由；不装全局包。
- 规范/契约冲突：停止写入冲突文件，记入 STATUS“未决问题”，由 Lead 裁决。
- 并行会话的 `docs/architecture/data-preprocessing-v0.1.md`、`corpus/`、`tools/data_prep/` 不属本轮，不读 `corpus/` 内容、不触碰、不覆盖；`corpus/` 可能来自用户资料，仅本地、不得提交进公开仓库。

## 收工前必做

1. 任务卡状态改 `done`（或写清 `doing` 的进度与下一步）。
2. 更新 [STATUS.md](STATUS.md) 任务看板与“交接日志”（字段见规范 06 第 5 节）。
3. 更新 [CHANGELOG.md](../../CHANGELOG.md)（用户可见变更）。
4. 跑验证：`pytest`、`tools/check_env.py`、`python tools/check_links.py`，把真实结果写进交接。

卡住时：先看 STATUS“未决问题”；仍无解就写进交接日志并标 `blocked`，不自行扩大范围。
