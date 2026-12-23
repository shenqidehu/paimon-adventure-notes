# android/ — Android App（占位）

- 状态：未开工（UI 设计前必须先出效果图交用户审批）。
- 规划职责：Kotlin + Jetpack Compose；拍照/相册批量导入、切题校对、LaTeX 预览、知识树浏览、同类题组、复习重做、本地库（按账户隔离）、打印。
- 边界：AI 调用通过抽象的 OpenAI 兼容接口（可配置独立 AI 网关地址），不硬编码密钥；不包含反代代码；打印协议/模板由 `shared/` 与后续固件文档定义。
- 必读：[AGENTS.md](../AGENTS.md)、[需求 v1.5](../docs/product/requirements-v1.5.md)、[路线图 v1.4](../docs/product/roadmap-v1.4.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)、[规范](../docs/standards/README.md)、[UI 审批 gate](../docs/standards/07-brand-and-release.md)。
