# shared/ — 跨模块契约与共享定义

- 状态：V3 与 AI 契约草案已先行（2026-12-24 两轮补充）；S1 首日按 [TASK-S1-D1-04](../docs/plans/TASK-S1-D1.md) 落首批 JSON Schema / OpenAPI（2026-12-25 起）。
- 当前文件：
  - [contracts-v3.md](contracts-v3.md)：V3 契约草案——主库数据包/内容分享包/完整备份包、无账号本地档案与合并、个性化覆盖与 AI 修改手动批量上传、分享与主库贡献、问派蒙 AI Agent 与本地 API 配置、客户端 Agent（设备代理）、打印机/打印任务、接口清单。
  - [contracts-ai-v3.md](contracts-ai-v3.md)：AI 契约草案——服务端 AI 配置中心（provider/任务路由/提示词版本/工具策略/用量）、AI 记忆（设置/条目/Provider/接口）、项目级 AI 基线（AIBaselinePackage/种子记忆/评测门禁）、依赖 extras 与安全约定。
- S1 首批（TASK-S1-D1-04）：`schemas/<name>.schema.json`（JSON Schema 2020-12，`$id` 用 `urn:q1:schema:<name>:v1`，不写真实域名）——基础 `source`、`knowledge_node`、`knowledge_edge`、`question`、`question_type`、`rubric`、`audit_log`；AI `ai_provider_config`、`model_route`、`prompt_template`（含 prompt_version）、`memory_item`、`ai_baseline_package`；`openapi/q1-server-v1.yaml` 至少含 `/api/v1/health`、`/api/v1/capabilities`。
- 规划：打印协议（ESC/POS 位图分片）、错误码表、事件定义；S1 起按 `/api/v1` 落地；契约未明确的枚举/新增字段在 `shared/README.md` 说明，不擅自改语义。
- 规则：契约先行；破坏性变更新建版本；实现与测试以契约为准；本目录不放密钥与实现代码（只放 `REPLACE_ME` 占位符）。
- 边界：本目录不包含任何反代模块契约；本体只通过抽象的 OpenAI 兼容接口调用用户配置的 AI 服务；主库推送仅官方服务端；记忆大后端（Mem0 server/Graphiti/Letta/Memobase 等）列入 V4 远期规划，不默认引入。
- 必读：[规范 03 工程规范](../docs/standards/03-engineering-standards.md)、[规范 04 安全与隐私](../docs/standards/04-security-and-privacy.md)、[设计方案 v0.5](../docs/product/design-proposal-v0.5.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md) 第 4 节。
