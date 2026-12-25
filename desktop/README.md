# desktop/ — Windows 桌面壳与控制中心（占位）

- 状态：未开工（UI 设计前必须先出效果图交用户审批）。截至 2026-12-31 S1 第一周收口未开工；S1 第二周（2027-01-01～01-07，待开工）先做服务端录入管线、手动录入与编辑、教学路径配置 API、样板数据导入模板、账户/会话骨架等，不涉及本模块；S3 起按路线图推进，UI 设计前必须先出效果图交用户审批。
- 规划职责：托盘常驻、本地服务管理、内嵌控制中心（题库/知识树/用户/AI 接口配置/设备/打印任务）、开机自启。
- 技术路线：Tauri 2（Rust 壳 + WebView2）+ Vue 3 + Vite + TypeScript；pywebview 为备选（见 [技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md) 3.3）；与 `server/` 同机部署。
- 边界：不包含反代/上游适配代码；AI 接口配置只面向抽象的 OpenAI 兼容 endpoint。
- 必读：[AGENTS.md](../AGENTS.md)、[路线图 v1.4](../docs/product/roadmap-v1.4.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)、[规范](../docs/standards/README.md)、[STATUS](../docs/plans/STATUS.md)、[第一周周报](../docs/plans/WEEK1-REPORT-20261231.md)。
