# 项目状态台账（STATUS）

- 状态：active（**唯一进度事实来源**；新对话先读本页）
- 更新：2026-12-24（开工前文档、规范与环境准备完成）
- 维护：Lead（子 Agent 不直接改，按 [规范 06](../standards/06-session-startup-and-handoff.md) 汇总）
- 关联：[START-HERE](START-HERE.md)、[开工计划](PLAN-20261225-正式开工.md)、[首日任务卡](TASK-S1-D1.md)、[CHANGELOG](../../CHANGELOG.md)

## 1. 当前快照

| 项 | 值 |
| --- | --- |
| 日期 | 2026-12-24 准备日；**2026-12-25 正式开工** |
| 阶段 | S1 内容底座（2026-12-25 ~ 2027-01-13，约 3 周） |
| 阶段状态 | 准备就绪、未开工（`server/`、`android/`、`desktop/`、`firmware/` 仍为占位 README） |
| 最新提交 | `473b201`（2026-12-24 第四轮文档修订）；推送记录提交见 `git log --oneline -1` |
| 设计基线 | 需求 v1.5 / 设计方案 v0.5 / 路线图 v1.4 / 架构总览 v0.6 / 技术路线图 v1.2 / V3 契约草案 + AI 契约草案 / ADR-0001～0009 |
| 下一个任务 | `TASK-S1-D1-01` 环境自检与仓库骨架 |
| 阻塞 | 无 |

## 2. 任务看板

状态取值：`todo` / `doing` / `done` / `blocked`；只 Lead 更新。任务细节见对应任务卡与 [开工计划](PLAN-20261225-正式开工.md)。

### S1 首日（2026-12-25，任务卡 [TASK-S1-D1.md](TASK-S1-D1.md)）

| 任务 ID | 内容 | 状态 |
| --- | --- | --- |
| TASK-S1-D1-01 | 环境自检与仓库骨架（`server/pyproject.toml`、`server/app/`、`server/tests/`） | todo |
| TASK-S1-D1-02 | 服务端最小可运行（health、capabilities、统一错误格式） | todo |
| TASK-S1-D1-03 | 数据库连接骨架（SQLite WAL、外键、迁移 up/down） | todo |
| TASK-S1-D1-04 | 契约起步（首批 JSON Schema 7 基础 + 5 AI，OpenAPI 骨架） | todo |
| TASK-S1-D1-05 | 冒烟测试与开工日志 | todo |

### 第一周后续（2026-12-26 ~ 12-31）

| 日期 | 任务 | 状态 |
| --- | --- | --- |
| 12-26 | 数据库 schema/迁移：业务表 + AI 表骨架（`ai_providers`、`ai_model_routes`、`prompt_templates/versions`、`memories/memory_settings`、`ai_baselines`、`ai_usage_logs`） | todo |
| 12-27 | 出处簿 CRUD/API：来源等级 A/B/C、定位、核验、许可 | todo |
| 12-28 | 知识库节点/关系 CRUD、教学路径标记（正常/跳过/待补） | todo |
| 12-29 | 题库 CRUD、内容哈希去重、变式关系、AI 信息字段 | todo |
| 12-30 | 把关台：草稿→待审→通过/修改后通过/驳回/下架，审计留痕 | todo |
| 12-31 | 任务队列骨架（SQLite `jobs` + asyncio worker）、AI 契约/表骨架校验、周验收 | todo |

### 第二周（2027-01-01 ~ 01-07）

录入管线（上传/拍照→内容寻址→可插拔识别/mock→校对→打标→提交审核）、手动录入与编辑、教学路径配置 API 与样板、样板数据导入模板、账户/会话骨架、周末全链路验收。状态：todo。

### 第三周（2027-01-08 ~ 01-13）

备份/恢复演练、P1 评测脚本/黄金样例骨架、契约测试补齐、S1 验收演练、文档/CHANGELOG、S2 准备清单、缓冲。状态：todo。

### 后续阶段（细节以 [路线图 v1.4](../product/roadmap-v1.4.md) 为准）

S2 样板内容与全链路、S3 基础 AI 配置/记忆/基线加载、V3.1–V3.4、V4 远期记忆大后端；打印机硬件 2027-01-25 后。状态：todo（未排期到日）。

## 3. 环境事实（2026-12-24 实测）

| 项 | 结果 |
| --- | --- |
| Python（PATH 上的 `python`） | 3.12.10 |
| 项目虚拟环境 | `.venv/` 已创建（已 gitignore，不入库）；命令统一用 `.\.venv\Scripts\python.exe` |
| SQLite | 3.49.1，FTS5 可用 |
| PyPI | 可达（`pip index versions fastapi` 成功） |
| 运行时依赖（`.venv`） | fastapi 0.168.4、uvicorn 0.58.0、pydantic 2.14.4、starlette 1.11.2、anyio 4.16.0 |
| 开发依赖（`.venv`） | pytest 9.2.0、httpx 0.29.0、jsonschema 4.26.0、ruff 0.17.8 |
| 系统 Python | 未装 fastapi/uvicorn/pydantic/pytest/httpx/jsonschema/ruff；不往全局装 |
| `.tools/pylib` | 仅有 pypdf 7.4.2（课标研究用），与服务端无关 |
| 服务端包 | 尚未 `pip install -e`；D1-01 执行 |
| 自检脚本 | `tools/check_env.py`（只读、不联网）；`.\.venv\Scripts\python.exe tools/check_env.py` → 通过 12 / 警告 1 / 失败 0（警告为工作区有未提交改动，预期） |

依赖版本是 2026-12-24 从 PyPI 解析到的版本；D1-01 写 `server/pyproject.toml` 时以这些为参考（约束不高于已装版本，避免重复下载）。换机器按 [START-HERE](START-HERE.md) 的重建命令恢复。

## 4. 未决问题与风险

- 无阻塞。
- OCR/多模态评测素材未到位（P1；S2 前向用户确认 5·3 扫描件/纸质资料）——不阻塞 S1。
- Android/Windows 控制中心 UI 效果图未审批，UI 编码未开始——不阻塞 S1 服务端。
- 单人开发时间估算可能偏乐观；开工计划每周留了缓冲。
- 历史文档可能还有旧版本引用；发现后在交接记录，由 Lead 统一同步，实现任务不顺手改。

## 5. 下一步（新对话从这里开始）

1. 读 [START-HERE.md](START-HERE.md)，按 [规范 06](../standards/06-session-startup-and-handoff.md) 做开工自检（`git status`、`git log`、`tools/check_env.py`、`tools/check_links.py`）。
2. 领取 `TASK-S1-D1-01`：写 `server/pyproject.toml`、`server/app/`、`server/tests/` 骨架，执行 `.\.venv\Scripts\python.exe -m pip install -e "server[dev]"`，确认 `import app`。
3. D1-01 完成后按 [TASK-S1-D1.md](TASK-S1-D1.md) 做 D1-02 → D1-03 / D1-04（可并行）→ D1-05。
4. 每张卡完成后改任务卡状态、更新本页任务看板与“交接日志”；首日结束写开工日志并更新 CHANGELOG。

## 6. 交接日志（最新在上）

### 2026-12-24 第四轮：文档修订与错误检查（Lead）

- **完成摘要**：推送前复核现行文档，修复过时版本引用、历史文档状态、契约字段/错误码冲突、Markdown 表格错误、模块 README 旧技术栈与旧链接；补运行期 SQLite 忽略规则。网页 HTML 未改。
- **产出文件**：新增 `docs/plans/PLAN-20261224-文档修订与错误检查.md`；修改 `docs/product/requirements-v1.1.md`、`requirements-v1.2.md`、`requirements-v1.5.md`、`research-kebiao-53-v1.1.md`、`roadmap-v1.4.md`、`docs/standards/01-directory-and-naming.md`、`03-engineering-standards.md`、`07-brand-and-release.md`、`docs/adr/ADR-0001～0006`、`shared/contracts-v3.md`、`shared/contracts-ai-v3.md`、`android/README.md`、`desktop/README.md`、`firmware/README.md`、`website/README.md`、`docs/plans/TASK-S1-D1.md`、`docs/plans/PLAN-20261224-开工前文档规范与交接准备.md`、`.gitignore`、`README.md`、`CHANGELOG.md`。
- **验证**：`.cache/md_check.py`（临时脚本）→ 62 个 Markdown 文件 0 问题；`python tools/check_links.py` → `checked 586 relative links in 62 markdown files`；`.\.venv\Scripts\python.exe tools/check_env.py` → 通过 12 / 警告 1 / 失败 0（警告为未提交改动，预期）；`git diff --check` 通过；`git diff -- website/index.html index.html` 为空。
- **推送**：`473b201` 已推送 `origin main`（`1215874..473b201`）；`git ls-remote origin refs/heads/main` 返回 `473b201fd305d3d8284b4debb7d804ba1ea45e83`。网页 HTML 未改，Pages 内容不变。
- **未决问题与风险**：无。
- **下一步**：`TASK-S1-D1-01`（2026-12-25 开工）；新对话从 [START-HERE](START-HERE.md) 开始。
- **环境变化**：无。

### 2026-12-24 开工前文档、规范与环境准备（Lead）

- **完成摘要**：新增规范 06（新会话开工与交接）、STATUS、START-HERE、首日任务卡 TASK-S1-D1；统一规范 03 的目录布局/测试框架与开工计划的冲突，清理规范与 README 的过时引用；新增 `tools/check_env.py`，创建 `.venv` 并装好运行时与开发依赖。网页未改，未创建提交。
- **产出文件**：新增 `docs/standards/06-session-startup-and-handoff.md`、`docs/plans/STATUS.md`、`docs/plans/START-HERE.md`、`docs/plans/TASK-S1-D1.md`、`tools/check_env.py`、`docs/plans/PLAN-20261224-开工前文档规范与交接准备.md`；修改 `AGENTS.md`、`README.md`、`CHANGELOG.md`、`docs/standards/README.md`、`01`、`02`、`03`、`04`、`05`、`docs/plans/PLAN-20261225-正式开工.md`、`shared/README.md`、`server/README.md`。
- **验证**：`.\.venv\Scripts\python.exe tools/check_env.py` → 通过 12 / 警告 1 / 失败 0（警告为工作区有未提交改动，预期）；`python tools/check_links.py` → `checked 533 relative links in 61 markdown files`；`git diff --check` 通过；`git diff -- website/ index.html` 为空；`git status` 显示本轮新增/修改文件（未提交）。
- **未决问题与风险**：无阻塞；本轮改动已于 2026-12-24 第四轮随 `473b201` 提交推送。
- **下一步**：`TASK-S1-D1-01`（见 [TASK-S1-D1.md](TASK-S1-D1.md)）。
- **环境变化**：创建 `.venv/`（已 gitignore），安装 fastapi 0.168.4、uvicorn 0.58.0、pydantic 2.14.4、pytest 9.2.0、httpx 0.29.0、jsonschema 4.26.0、ruff 0.17.8 及其传递依赖；系统 Python 未改动。
