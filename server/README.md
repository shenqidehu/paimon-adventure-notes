# server/ — Windows 服务端（占位）

- 状态：未开工（当前阶段先做规范、品牌发布与介绍网页）。
- 规划职责：FastAPI + SQLite（WAL）；账号/角色、服务端总题库 + 个人库 + 共享、知识树、导入任务队列、复习记录、备份、打印任务；局域网 HTTP API。
- 边界：本模块不包含任何反代/上游适配代码；通过抽象的 OpenAI 兼容接口（`baseUrl + token`）调用独立仓库的 AI 网关；网关可整体移除而不影响本模块运行（AI 功能降级）。
- 必读：[AGENTS.md](../AGENTS.md)、[需求 v1.1](../docs/product/requirements-v1.1.md)、[需求 v1.2](../docs/product/requirements-v1.2.md)、[规范](../docs/standards/README.md)、[架构总览](../docs/architecture/overview.md)。
