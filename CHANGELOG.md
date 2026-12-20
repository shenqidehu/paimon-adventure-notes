# Changelog

本项目变更记录，格式参考 Keep a Changelog；版本规则见 [docs/standards/02-documentation-and-versioning.md](docs/standards/02-documentation-and-versioning.md)。

## [Unreleased]

### Added（2026-12-21）

- 介绍网页正式版：设计稿 v0.1 经用户审批通过；正式版发布到 GitHub，并启用 GitHub Pages（入口 `index.html`）。
- 品牌声明：在项目主页、README、规范、需求与发布物中加入“本项目为个人非商业开源项目，与原神、米哈游及其关联公司无关；不使用官方素材”的声明。
- 发布政策：默认只通过 GitHub 发布完整源码与构建，不上应用商城；网页通过 GitHub Pages 发布。
- 发布计划 `docs/plans/PLAN-20261221-公开发布.md`。
- 首次公开发布（2026-12-21）：GitHub 仓库 `shenqidehu/paimon-adventure-notes`，提交 `f031866ffe7dd1fc265e2d3f7b8e263753d8beee`（33 个文件）；GitHub Pages 已启用并构建成功：https://shenqidehu.github.io/paimon-adventure-notes/ （首页含品牌与无关声明）。
- 推送前隐私扫描：上游名称/端口/模型名/网关代码关键词 0 命中，密钥模式 0 命中，PII 0 命中；用户素材、课标原始文件、反代模块均未入库。

### Changed（2026-12-21）

- **反代模块移出主仓库**：反代模块、接口契约、上游调研、适配与验证资料整体迁移至独立仓库/独立目录，不随本体发布；主仓库不再包含任何反代代码或上游逆向资料。
- 主仓库文档改为公开版：移除上游名称、端口、模型名、本地路径与个人路径；`docs/product/` 重写为公开版需求/路线图/课标研究摘要。
- 用户上传素材与课标原始文件整体改为仅本地保留（`docs/research/intake/`、`docs/research/sources/` 在 `.gitignore` 中忽略）；主仓库不含用户图片、姓名、班级、原始 PDF/zip 或教辅电子版下载链接。
- 介绍网页文案同步：移除上游名称；架构图改为抽象的“可插拔 AI 接口”；页脚与开源区块加入无关声明；页脚改为正式发布状态。

### Added（2026-12-20）

- 建立项目规范体系：根 `AGENTS.md`、`docs/standards/`（目录与命名、文档与版本、工程、安全与隐私、多 Agent 协作、品牌与发布）。
- 项目品牌与许可：项目名暂定“派蒙的冒险笔记”（Paimon's Adventure Notes），发布者“提瓦特闪光”，项目本体 MIT（根目录 `LICENSE`）；需求增补 v1.2。
- 介绍网页设计稿 `website/index.html`、`website/README.md`、效果图 `website/preview/desktop-v0.1.png` 与 `mobile-v0.1.png`（待用户审批）。
- 归档用户上传素材到本地 `docs/research/intake/2026-12-20-用户素材/`（含 INDEX 与手写需求稿转录；仅本地，不入库）。
- 工具 `tools/check_links.py`（忽略代码块/行内代码的 Markdown 相对链接检查）。
- 课标原文（教育部 2017 年版 2020 年修订，数学/物理）下载到本地 `docs/research/sources/`（仅本地，不入库）；整理数学/物理核心素养、学分、课程结构与知识树映射摘要。

### Removed（2026-12-20）

- 移除重复解压的乱码文件名目录（保留清理后的课标资料，仅本地）。

## 历史

- v1.2（2026-12-20）：项目命名、发布者、MIT 许可、GitHub 发布、介绍网页、UI 效果图审批 gate。
- v1.1（2026-12-20）：时间表调整（软件现在开工、打印机 2027-01-25 后开工）、题库三层模型、打印机断联独立模式、课标资料整理。
- v1.0（2026-12-20）：四轮需求问答定稿，需求规格与总体规划初版（历史版本已随反代相关文档移出主仓库）。
