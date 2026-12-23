# 新对话开工入口（START HERE）

> 你是接续“派蒙的冒险笔记”的新对话。先读这页，按 [STATUS.md](STATUS.md) 领取任务；不要从旧对话记忆推断进度。

## 现在是什么状态

- 2026-12-24 开工前文档、规范与环境准备完成；**2026-12-25 正式开工**，进入 S1 内容底座（约 3 周，至 2027-01-13）。
- 设计基线：需求 v1.5、设计方案 v0.5、路线图 v1.4、架构总览 v0.6、技术路线图 v1.2、V3 契约草案 + AI 契约草案、ADR-0001～0009。
- 本体代码仍是占位 README；第一个任务是 `TASK-S1-D1-01`。
- 最新提交见 `git log --oneline -1`（2026-12-24 文档修订 `473b201` 已推送，推送记录提交见最后一笔）；工作区以 `git status --short` 为准，正常应为干净。

## 5 分钟必读

1. [AGENTS.md](../../AGENTS.md) —— 硬规则（密钥、网页审批、硬件时间、不自动提交等）。
2. [STATUS.md](STATUS.md) —— 当前快照、任务看板、环境事实、下一步、交接日志。
3. 本页。
4. [TASK-S1-D1.md](TASK-S1-D1.md) —— 首日五张任务卡（目标/输入/允许写路径/产出/验收）。
5. [规范总览](../standards/README.md) 与 [03 工程](../standards/03-engineering-standards.md)、[04 安全](../standards/04-security-and-privacy.md)、[05 协作](../standards/05-multi-agent-collaboration.md)、[06 开工与交接](../standards/06-session-startup-and-handoff.md)。
6. 需要时再看：[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4/6/10 节、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[AI 契约草案](../../shared/contracts-ai-v3.md)、[开工计划](PLAN-20261225-正式开工.md)。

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

- 项目虚拟环境 `.venv/` 已创建（已 gitignore，不入库），依赖已装好：fastapi 0.168.4、uvicorn 0.58.0、pydantic 2.14.4、pytest 9.2.0、httpx 0.29.0、jsonschema 4.26.0、ruff 0.17.8。
- 所有 Python 命令用 `.\.venv\Scripts\python.exe`；不往系统 Python 装包。
- 依赖清单由 D1-01 写入 `server/pyproject.toml`；`.\.venv\Scripts\python.exe -m pip install -e "server[dev]"` 只注册本地包，不重复下载。
- 换机器重建：`python -m venv .venv`，再 `.\.venv\Scripts\python.exe -m pip install fastapi uvicorn pytest httpx jsonschema ruff`。

## 首日做什么（2026-12-25）

按 [TASK-S1-D1.md](TASK-S1-D1.md) 顺序：

1. `TASK-S1-D1-01` 环境自检与仓库骨架（`server/pyproject.toml`、`server/app/`、`server/tests/`、`server/README.md`）。
2. `TASK-S1-D1-02` FastAPI 最小可运行：`/api/v1/health`、`/api/v1/capabilities`（默认 `self_hosted` / `upstream_publish=false`）。
3. `TASK-S1-D1-03` SQLite WAL 连接 + 迁移工具骨架 + 回滚测试（可与 D1-04 并行）。
4. `TASK-S1-D1-04` `shared/` 首批 JSON Schema（7 个基础 + 5 个 AI）与 OpenAPI 骨架。
5. `TASK-S1-D1-05` 冒烟测试 + 开工日志 + 更新 STATUS/CHANGELOG。

首日不调用真实 AI、不做 UI、不接 OCR 模型。

## 硬边界速查

- 不创建 commit/push，除非用户明确要求；2026-12-24 开工准备与文档修订两批改动已获用户明确要求推送并已推送（记录见 [STATUS.md](STATUS.md) 交接日志）。
- 不改 `website/`、`index.html`；任何 UI 先出效果图并经用户审批。
- 打印机硬件 2027-01-25 后；反代模块不进主仓库；不写密钥、个人信息、用户素材。
- 核心不装 Mem0/LangMem；S1 只落 AI 配置/提示词/记忆/基线的契约与表骨架，不做完整功能。
- 新依赖先写进 `server/pyproject.toml` 并说明理由；不装全局包。
- 规范/契约冲突：停止写入冲突文件，记入 STATUS“未决问题”，由 Lead 裁决。

## 收工前必做

1. 任务卡状态改 `done`（或写清 `doing` 的进度与下一步）。
2. 更新 [STATUS.md](STATUS.md) 任务看板与“交接日志”（字段见规范 06 第 5 节）。
3. 更新 [CHANGELOG.md](../../CHANGELOG.md)（用户可见变更）。
4. 跑验证：`pytest`、`tools/check_env.py`、`python tools/check_links.py`，把真实结果写进交接。

卡住时：先看 STATUS“未决问题”；仍无解就写进交接日志并标 `blocked`，不自行扩大范围。
