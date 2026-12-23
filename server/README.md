# server/ — Windows 服务端（待开工）

- 状态：占位；**2026-12-25 开工**（S1 内容底座，约 3 周）。实时进度见 [STATUS.md](../docs/plans/STATUS.md)。
- 首日任务：[TASK-S1-D1.md](../docs/plans/TASK-S1-D1.md)（D1-01 先建 `pyproject.toml`、`app/`、`tests/`）；新对话从 [START-HERE.md](../docs/plans/START-HERE.md) 开始。
- 规划职责：FastAPI + SQLite（WAL）；出处簿、知识库、题库、把关台、录入管线、任务队列、备份恢复、账户/会话骨架；V3 起加服务端 AI 配置中心、记忆、项目级基线、数据包、客户端 Agent、打印任务；局域网 HTTP API。
- 目录布局（D1-01 起）：`server/pyproject.toml`、`server/app/`（源码包 `app`）、`server/tests/`；不建 `server/src/`。依赖用仓库根 `.venv/`，不装全局包。
- 常用命令（D1 完成后）：

```powershell
.\.venv\Scripts\python.exe -m pip install -e "server[dev]"
.\.venv\Scripts\python.exe -m pytest server/tests -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000
```

- 边界：本模块不包含任何反代/上游适配代码；通过抽象的 OpenAI 兼容接口（`baseUrl + token`）调用独立仓库的 AI 网关，网关可整体移除（AI 功能降级）。核心安装不包含 Mem0/LangMem；密钥不入库、不进日志。
- 必读：[AGENTS.md](../AGENTS.md)、[规范总览](../docs/standards/README.md)、[需求 v1.5](../docs/product/requirements-v1.5.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)、[开工计划](../docs/plans/PLAN-20261225-正式开工.md)。
