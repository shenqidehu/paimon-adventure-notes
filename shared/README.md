# shared/ — 跨模块契约与共享定义

- 状态：V3 契约草案已先行（2026-12-24）；实现阶段转 JSON Schema / OpenAPI。
- 当前文件：
  - [contracts-v3.md](contracts-v3.md)：V3 契约草案——主库数据包/内容分享包/完整备份包、无账号本地档案与合并、个性化覆盖与 AI 修改手动批量上传、分享与主库贡献、问派蒙 AI Agent 与本地 API 配置、客户端 Agent（设备代理）、打印机/打印任务、接口清单。
- 规划：打印协议（ESC/POS 位图分片）、题库/知识树 JSON Schema、错误码表、事件定义；S1 起按 `/api/v1` 落地。
- 规则：契约先行；破坏性变更新建版本；实现与测试以契约为准；本目录不放密钥与实现代码（只放 `REPLACE_ME` 占位符）。
- 边界：本目录不包含任何反代模块契约；本体只通过抽象的 OpenAI 兼容接口调用用户配置的 AI 服务；主库推送仅官方服务端。
- 必读：[规范 03 工程规范](../docs/standards/03-engineering-standards.md)、[规范 04 安全与隐私](../docs/standards/04-security-and-privacy.md)、[设计方案 v0.4](../docs/product/design-proposal-v0.4.md)。
