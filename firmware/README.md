# firmware/ — 便携打印机固件与协议（占位）

- 状态：**2027-01-25 之前禁止开工**（不采购、不焊接、不组装、不点亮硬件）。截至 2026-12-31 未开工；2026-12-25～12-31 S1 第一周未涉及硬件/采购/焊接/组装；硬件 2027-01-25 后。
- 当前允许做的是软件侧预备：58mm 位图渲染、二值化、ESC/POS 指令生成、设备模拟器（放在后续 `server/`/`android/`/`shared/` 的打印子系统中）。
- 规划职责（2027-01-25 后）：ESP32-S3 + 58mm 热敏模组、电池供电、BLE/WiFi；增强版摄像头 + 小屏 + 云端 OpenAI 兼容 API 做 OCR 与基础错题打印；API key 加密存储。
- 必读：[AGENTS.md](../AGENTS.md)、[路线图 v1.4](../docs/product/roadmap-v1.4.md)、[规范 04 安全](../docs/standards/04-security-and-privacy.md)、[STATUS](../docs/plans/STATUS.md)、[第一周周报](../docs/plans/WEEK1-REPORT-20261231.md)；硬件 BOM 细节参考 [roadmap-v1.1](../docs/product/roadmap-v1.1.md) 第 5 节。
