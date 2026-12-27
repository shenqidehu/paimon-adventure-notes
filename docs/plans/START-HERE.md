# 新对话开工入口（START HERE）

> 你是接续“派蒙的冒险笔记”的新对话。先读这页，按 [STATUS.md](STATUS.md) 领取任务；不要从旧对话记忆推断进度。

## 现在是什么状态

- **2026-12-28：S1 第二周收口（任务卡 [TASK-S1-W2-01](TASK-S1-W2-01.md)，W2-01 全部 done）**。在 35 个 HTTP 操作基础上新增 24 个（合计 **59**）：账户/会话 `/auth/*`（4：register/login/logout/me）、录入管线与资产 `/assets*` `/figures/{id}` `/ingest/*`（14）、教学路径配置 `/teaching-paths*`（6）；迁移 `0004_week2_pipeline` 新增 6 表（`assets`、`figures`、`ingest_batches`、`ingest_pages`、`ingest_items`、`teaching_paths`，共 31 表）；把关台 4 个写路由改用 Bearer 会话，三实体（sources/knowledge_nodes/questions）PATCH 收紧 `status`（带 status → 422，只能走把关台）。
- 全量测试 `pytest server/tests -q` → **2813 passed**（第一周 2533 + A2 既有测试新增 32 + 第二周新文件 248）；`ruff check` / `ruff format --check`、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py` 全部通过。**第二周改动已按用户 2026-12-28 指示提交推送 `origin main`（`0854808`；含网页 v0.4 文案同步与第二章 107 题导入记录）。**
- 真实样板（用户 2026-12-27 指定）：物理选修一第一章 + 第二章——第一章 157 题（2026-12-28 00:16 导入）+ 第二章新增 107 题（00:50 左右按用户“导入新增部分并推送”导入）＝ **264 题** + 5 张题目图像 + 配套 sources 645 / knowledge_nodes 141 / knowledge_edges 139 / audit_logs 264。已用 `tools/import_template/import_entities.py --entities-dir corpus/entities --root corpus --db server/data/q1.db --files-dir server/data/files --rehash` 导入本地个人库（仅本地、gitignore、不入库、不对外分发）；`--rehash` 把两章 264 题的旧口径 content_hash 按现行 D5 口径重算入库（第一章 157 + 第二章 107）。
- 介绍网页：**v0.4 文案同步（2026-12-28）**——用户指示“更新网页（不大改 UI，无需审核）”，只改路线图引导句、S1 里程碑文字、页脚/徽章版本号；星空 UI/CSS/SVG/布局沿用 v0.1，未重拍效果图；`website/index.html` 与根 `index.html` 同步（SHA-256 `B184C650…63D884`），详见 [website/README.md](../../website/README.md)。
- 第二周周报：[WEEK2-REPORT.md](WEEK2-REPORT.md)（完成项、交付物、测试统计、S1 验收标准对照、遗留问题、下一步）。第一周周报：[WEEK1-REPORT-20261231.md](WEEK1-REPORT-20261231.md)。详细进度见 [STATUS.md](STATUS.md) 交接日志。
- 最新提交 `07dc1eb`（`docs: 记录文档全量更新推送结果`），其上 `30b265b`、`dd1580e`、`0a5b030`；已推送 `origin main`。仅本地、不入库：`corpus/`、`tools/data_prep/`（V4 数据处理试点产物，含用户资料派生内容/本机路径，已 gitignore；不要提交进公开仓库）、`server/data/`（本地运行库 `q1.db` 与内容寻址资产 `files/`，已 gitignore）。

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

## 下一步：第三周（2027-01-08～01-13）

按 [开工计划](PLAN-20261225-正式开工.md) 第 6 节执行；先建第三周任务卡（如 `TASK-S1-W3-01.md`，字段：目标/输入/允许写路径/产出/验收），再按 Implementer → Verifier → Lead 收尾推进：

1. **备份/恢复**：SQLite 单文件 + `server/data/files` 内容寻址目录打包；恢复校验与回滚演练（含 0004 的 assets/figures 引用与 blob 哈希校验）。
2. **P1 评测脚本/黄金样例骨架**（真实答卷评测待素材）。
3. **契约测试补齐**：静态 `shared/openapi/q1-server-v1.yaml` 补全 9 组路由（health/capabilities/sources/knowledge/questions/reviews/jobs/auth/ingest/teaching-paths）与统一 422 `ErrorResponse`；`manifest.schema.json` 纳入契约测试。
4. **S1 验收演练**：示例数据入库→审核→发布→备份→恢复；整理验收报告。
5. **文档/CHANGELOG 更新**；S2 准备清单（数学平面向量 + 物理动量样板内容与评分细则素材）。
6. **缓冲与返工修复**；建议优先加固项见 [第二周周报](WEEK2-REPORT.md) 第 5 节：认证覆盖统一（既有 CRUD 写接口要求 Bearer）、仓储层移除 `status` 白名单、真实识别器接入评估（异步 queued job + `JobWorker`）、懒迁移并发、外部坏行兜底、静态 OpenAPI 补全。

## 前两周已完成（留作记录）

### 第二周（2026-12-27～28 提前完成，计划窗口 2027-01-01～01-07，任务卡 [TASK-S1-W2-01](TASK-S1-W2-01.md)）

| 子任务 | 完成内容 | 测试 |
| --- | --- | --- |
| W2-01-A1 | 账户/会话骨架：scrypt 密码哈希、Bearer 会话（只存 token_hash）、`/auth/*`（register/login/logout/me）、`deps.get_current_user` | test_auth 95 |
| W2-01-A2 | 把关台 4 写路由改 Bearer；sources/knowledge_nodes/questions PATCH 移除 `status`（422）；既有测试更新 | 既有测试 +32（sources 266 / knowledge 495 / questions 489 / reviews 413） |
| W2-01-B | 录入管线：内容寻址资产、批次/页面/条目、MockRecognizer 可插拔、PATCH 校对/打标、提交审核（建题 pending_review + 审计）、`make_ingest_handlers` | test_ingest_api 50 |
| W2-01-C | 教学路径配置 6 路由 + 物理/数学样板 JSON；apply 幂等、审计 | test_teaching_paths 39 |
| W2-01-D | 导入模板（JSON 纯文本 + 题目图像）、校验脚本、通用导入器（`--rehash` 兼容旧口径）、自建示例包 | test_import_package 57 |
| W2-01-E | 真实第一章样板本地导入（157 题 + 5 图 + 386 出处 + 71 节点 + 70 边 + 157 审计）；周末验收 7 条；WEEK2-REPORT | test_week2_acceptance 7 |
| W2-01-V | Verifier 独立复核（见 STATUS 交接日志） | — |

### 第一周（2026-12-25～12-31，留作记录）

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
