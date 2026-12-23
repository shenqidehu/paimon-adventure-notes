# Changelog

本项目变更记录，格式参考 Keep a Changelog；版本规则见 [docs/standards/02-documentation-and-versioning.md](docs/standards/02-documentation-and-versioning.md)。

## [Unreleased]

### Added（2026-12-24，第二轮：服务端 AI 配置、记忆与项目级 AI 基线）

- 需求 [v1.5](docs/product/requirements-v1.5.md)：新增 FR-30 服务端 AI 配置中心、FR-31 AI 记忆与轻量依赖分层、FR-32 项目级 AI 基线与上线前配置；非功能、验收标准与变更记录同步。
- 设计方案 [v0.5](docs/product/design-proposal-v0.5.md)：第 13 节服务端 AI 配置与记忆、第 14 节项目级 AI 基线与上线前配置（自定义内容清单、种子记忆示例、上线评测门禁、教学原则后期可修改）。
- 路线图 [v1.4](docs/product/roadmap-v1.4.md)：S1 只落 AI 配置/记忆/基线表骨架；S3 基础；V3.3 完整实例级配置与上线门禁；V3.4 评估 Mem0/LangMem extras；**V4 远期规划记忆大后端**（Mem0 self-hosted server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等，按触发条件评估，不默认引入）；新增模块 M10、风险 R21–R25。
- 架构总览 [v0.6](docs/architecture/overview.md)、技术路线图 [v1.2](docs/architecture/tech-roadmap-v1.2.md)（5.9 服务端 AI 配置/提示词/记忆/项目级基线技术设计、依赖分层、实现顺序）。
- [AI 契约草案](shared/contracts-ai-v3.md)：`AIProviderConfig`、`ModelRoute`、`PromptTemplate/PromptVersion`、`ToolPolicy`、`MemorySettings/MemoryItem/MemoryProvider`、`AIBaselinePackage`、`AIUsageLog`、`AIEvalCase/Result` 与接口清单。
- [ADR-0007](docs/adr/ADR-0007-服务端AI配置中心与提示词版本管理.md) 服务端 AI 配置中心与提示词版本管理；[ADR-0008](docs/adr/ADR-0008-AI记忆轻量依赖分层与大后端后期规划.md) AI 记忆轻量依赖分层与大后端后期规划；[ADR-0009](docs/adr/ADR-0009-项目级AI基线与上线前配置.md) 项目级 AI 基线与上线前配置。
- 计划 [PLAN-20261224-AI配置与记忆规划补充.md](docs/plans/PLAN-20261224-AI配置与记忆规划补充.md)。

### Changed（2026-12-24，第二轮：服务端 AI 配置、记忆与项目级 AI 基线）

- **服务端 AI 配置中心**：仅实例管理员可改；provider/接口、任务路由与模型参数、提示词模板（草稿/发布/回滚/测试沙盒/防注入）、记忆策略、检索/工具策略、用量/日志脱敏、配置版本/审计；API Key 加密/环境变量引用、只显示掩码、不回显、不下发客户端、不写日志。
- **AI 记忆轻量依赖分层**：默认自建 `MemoryStore`（SQLite + FTS5，预留向量）；可选 extras 仅轻量用法——`memory-mem0`（Mem0 OSS Apache-2.0 库模式：嵌入式 Qdrant 单进程、SQLite 历史库、OpenAI 兼容/Ollama、关闭 PostHog 遥测、不启用 server/Postgres/graph）与 `memory-langmem`（LangMem MIT 仅 functional primitives，用于离线记忆提取评估/提示词优化，不启用 LangGraph 存储/运行时）；核心安装不包含两者；**大后端列入 V4 远期版本规划**。
- **项目级 AI 基线（上线前配置）**：`AIBaselinePackage` 随软件/主库版本发布，含项目级提示词、种子记忆、默认模型路由、工具/安全规则、上线评测用例；客户端/服务端启动加载只读；无账号客户端也可用内置基线 + 本地 API；层级：安全红线/项目级基线 → 实例管理员覆盖（白名单项）→ 用户个人偏好/个人记忆；安全红线不可覆盖。
- **教学原则后期可修改**：教学原则（学段/学科范围、一阶段范围、教学路径、分步提示/直接讲解策略、错因口径、难度上限、AI 生成标注等）属于项目级基线的可编辑项，不是不可变安全红线；后期通过新基线版本修改，保留版本、评测与回滚，不写死一阶段范围。
- 旧版标 `superseded`：需求 v1.4、设计方案 v0.4、路线图 v1.3、技术路线图 v1.1（保留历史）。
- 同步 `README.md`、`AGENTS.md`（设计基线 v0.5/v1.5、硬规则 21–23）、`docs/standards/04`、`07`、`README.md`、`shared/README.md`、[开工计划](docs/plans/PLAN-20261225-正式开工.md)（S1 增加 AI 配置/提示词/记忆/基线表骨架预留）；**本轮不改网页，介绍网页保持 v0.3 文案与星空 UI**。

### Added（2026-12-24）

- **V3 规划定稿**（用户 2026-12-24 审核通过）：[需求 v1.4](docs/product/requirements-v1.4.md)（新增 FR-20～FR-29）、[设计方案 v0.4](docs/product/design-proposal-v0.4.md)（第 12 节）、[路线图 v1.3](docs/product/roadmap-v1.3.md)（V3.1–V3.4、2026-12-25 开工）、[架构总览 v0.5](docs/architecture/overview.md)、[技术路线图 v1.1](docs/architecture/tech-roadmap-v1.1.md)（5.8 V3 技术设计）。
- [V3 契约草案](shared/contracts-v3.md)：主库数据包/内容分享包/完整备份包、无账号本地档案与合并、个性化覆盖与 AI 修改手动批量上传、分享与主库贡献、问派蒙 AI Agent 与本地 API 配置、客户端 Agent（设备代理）配对/心跳/任务/回执/管理、打印机/打印任务、接口清单。
- [ADR-0001～0006](docs/adr/)：单一电脑服务端与官方主库推送权；无账号本地档案与绑定合并；主库数据包随版本分发与自建服务端导出导入；问派蒙核心 AI Agent 与客户端本地 API 配置；客户端 Agent（设备代理）；AI 修改仅手动批量上传。
- [开工计划 PLAN-20261225](docs/plans/PLAN-20261225-正式开工.md)：首日（12-25）环境/骨架/health/capabilities/契约首批、第一周三餐式日任务、第二周录入管线与教学路径、第三周备份/评测/验收；[V3 文档同步计划](docs/plans/PLAN-20261224-V3规划定稿与文档同步.md)。
- 介绍网页 v0.3 文案（**星空 UI、布局、配色、字体、动画全部沿用 v0.1，不改风格**）：首屏导语、浮动卡片、功能卡片 07/08、路线图（2026-12-24 V3 定稿与 2026-12-25 开工、S1、硬件、S3 + V3）、架构区块、开源/页脚版本更新为 V3 规划；新增 `website/preview/desktop-v0.3.png`、`mobile-v0.3.png`；根 `index.html` 与 `website/index.html` 同步；GitHub Pages 构建完成后线上验证通过（HTTP 200、长度 28441，命中 V3 文案）。

### Changed（2026-12-24）

- 服务端形态收敛为**单一电脑服务端**（用户可自建、功能完整），取消“普通服务端”；客户端数据直通所连接的服务端；只有官方服务端（项目维护者实例）可推送 GitHub 主库，自建服务端不能推送，但可导出/导入内容分享包并在本实例内修改、审核、发布。
- 主库数据库以**版本化数据包随版本更新分发**（GitHub Release + manifest + SHA-256 + 官方签名）；电脑服务端默认每天检查更新、失败回滚；客户端可本地拉取或从所连服务端拉取；不覆盖本地个性化修改。
- **无账号运行**：本地档案不登录、不联网可用；本地账户可绑定并合并到所连接服务端账号（勾选批量上传、哈希去重、冲突保留双方、本地副本保留）。
- **问派蒙升格为核心 AI Agent**：随时呼出、划词解释文本、增补知识（草稿确认后写入个人笔记/知识卡/星点批注/个人知识库）、改个人手账/回响、提交总库建议；总库只走把关台。与客户端 Agent（设备代理）分为两类。
- **客户端本地 API 配置**：未连接服务端或无账号也可配置自己的 OpenAI 兼容 API 调用问派蒙/本地 AI；密钥存系统加密凭据、不写日志、不上传服务端；已连接可选本地或服务端 AI 配置；不预置任何 provider。
- **AI 修改只存本地、只提供手动批量上传**到个人库，不提供自动上传/自动上传开关；可撤回，不自动进总库/主库。
- **客户端 Agent（设备代理）完整规划**：配对/凭证/心跳/能力授权/任务白名单/队列与幂等/回执/取消/重试/管理后台/审计/吊销；打印控制（服务端）与打印机基础设置（客户端）；禁止远程桌面/任意命令/静默读文件。
- **双端 UI**：保留电脑端与手机端的布局/交互差异，统一整体星空风格与设计 token，不做页面同构。
- 旧版标 `superseded`：需求 v1.3、设计方案 v0.3、路线图 v1.2、技术路线图 v1.0（保留历史）。
- 规范/README 同步：`AGENTS.md`（设计基线 v0.4/v1.4、硬规则 2/11/17 更新、新增 18 AI 接口与出网、19 主库推送权、20 AI 修改上传）、`docs/standards/04`、`07`、`README`、根 `README.md`、`website/README.md`、`shared/README.md`。
- 进度：本体代码 `server/`、`android/`、`desktop/`、`firmware/` 截至 2026-12-24 仍未开工（占位 README），**2026-12-25 正式开工**。

### Added（2026-12-23）

- 本体设计方案 v0.3 定稿：[design-proposal-v0.3.md](docs/product/design-proposal-v0.3.md)（多轮讨论 v0.1 → v0.2 → v0.3）。命名体系：后端知识库/题库；三大板块**知识星图**（知识梳理）、**万卷库**（题型总结）、**卷轴工坊**（做题中心）；题型卡、选题单、回响（个人题库+四阶重做）、我的行囊（成就）、新题型、批阅台/批阅笺/解析卡、问派蒙、出处簿/出处签、把关台；小功能启程手册、留声机、冒险沙漏、热身小练、星卡、派蒙的每日一问、绘图板、冒险日程、冒险小队。
- 需求规格 [v1.3](docs/product/requirements-v1.3.md)（本体设计定稿版，当前基线）；总体规划 [v1.2](docs/product/roadmap-v1.2.md)；架构总览 [v0.4](docs/architecture/overview.md)；技术路线图 [v1.0](docs/architecture/tech-roadmap-v1.0.md)。
- A 级权威来源核对锚点候选清单 [authoritative-sources-v0.1.md](docs/research/authoritative-sources-v0.1.md)（来源策略改为任意来源但内容须证明正确，A/B/C 分级审核）。
- 计划 [PLAN-20261223-本体设计方案定稿与全量文档更新.md](docs/plans/PLAN-20261223-本体设计方案定稿与全量文档更新.md)。
- 一阶段样板定稿：数学人教 A 版必修第二册平面向量（教材第六章，学校教学中的必修二第一章）；物理人教版 2019 选择性必修第一册全册（动量守恒定律、机械振动、机械波、光）。学校跳过必修三，教学路径可配置。
- 小功能优先级：一阶段先做热身小练（从题库随机抽选基础题）、星卡、冒险沙漏；启程手册随打印模板一阶段做；派蒙的每日一问、绘图板、冒险日程、冒险小队后期；留声机英语阶段。
- 回响四阶：原题、改题（A 档换数据 / B 档换条件 / C 档换情境或结构）、同类型题、同方法难题（上限清北强基计划参考难度并标注）；可一次生成多个阶段供用户勾选；攻克后移入我的行囊。
- 知识树 × 星图合并入知识星图板块：知识树保留课标/教材/章节/知识点/题型的层级与可生长，星图把前置/后继/易混/跨章/方法关联连成星座连线，同一份数据可切树视图与星图视图；已写入设计方案 3.1、需求 FR-13、架构总览与技术路线图。
- 程序 UI 视觉方向：沿用介绍网页 v0.1 的星空风格（深蓝星空、星图/星座连线、冒险手账/羽毛笔/星尘，金色/天蓝/紫点缀，原创素材）；写入设计方案、需求、架构、技术路线图、[07-brand-and-release.md](docs/standards/07-brand-and-release.md) 与 AGENTS 硬规则 17；具体界面另按 UI 审批 gate 出效果图。
- 介绍网页 v0.2 文案同步（星空 UI 设计不改，仅文字与 meta）：首屏导语、浮动卡片、8 张功能卡片、路线图、架构、开源/页脚版本全部对齐设计方案 v0.3；效果图 `website/preview/desktop-v0.2.png`（1440×4100）与 `mobile-v0.2.png`（600×6200）于 2026-12-23 获用户审核通过（“推送”）并随 commit `8d35976` 推送；GitHub Pages 线上验证包含 v0.2 文案；根 `index.html` 与 `website/index.html` 已同步。
- 计划 [PLAN-20261223-网页v0.2文案同步与推送.md](docs/plans/PLAN-20261223-网页v0.2文案同步与推送.md)（已审核并推送记录）。

### Changed（2026-12-23）

- 来源与版权边界：用户上传或自行搜集的未授权扫描件可用（个人学习，仅本地/个人库），不进入公开仓库、公开网页、公开构建，不对外分发；公开仓库只保留摘要、链接与自建内容。更新 [AGENTS.md](AGENTS.md) 硬规则 5/16、[04-security-and-privacy.md](docs/standards/04-security-and-privacy.md)、[07-brand-and-release.md](docs/standards/07-brand-and-release.md)、规范总览与 README。
- 全量文档同步：README、AGENTS.md、规范 01/04/07/README、课标研究、website/README、CHANGELOG；旧版 roadmap-v1.1、需求 v1.2 标注历史/基线关系；设计方案 v0.1/v0.2 已标 superseded。
- 产品命名与信息架构以设计方案 v0.3 为准；旧称（招式图鉴、招式卡、试炼场、错题回响、新境探路、卷轴车、星图手记）不再使用。
- 进度如实记录：本体代码 `server/`、`android/`、`desktop/`、`firmware/` 截至 2026-12-23 仍未开工，为占位 README；S1 起按技术路线图实施。
- 介绍网页首页文案已更新为 v0.2（星空 UI 沿用 v0.1，不改 CSS/SVG/布局）；效果图经用户 2026-12-23 审核通过并已推送 GitHub/Pages（commit `8d35976`），线上验证包含 v0.2 文案。website/README、README、AGENTS 第 11 条与 07 规范已记录审核与推送结果。

### Added（2026-12-22）

- 反代模块独立私有仓库完成独立 Android App（私人自用，不随本体发布）：界面、账号管理、启动/停止与扩展功能已实现；APK 不内置账号；用户 2026-12-22 反馈真机验证成功。实现细节、代码、素材与上游资料均在私有仓库，本主仓库不包含。
- 文档全量更新（2026-12-22）：本体 README、AGENTS.md、架构总览、需求增补 v1.2、路线图 v1.1、规范总览、品牌与发布规范、CHANGELOG 与本计划；反代私有仓库的 README、ADR、架构、规范、计划、验证报告与 UI 说明同步更新（详见私有仓库）。
- 新增计划 `docs/plans/PLAN-20261222-全量文档更新.md`。

### Changed（2026-12-22）

- 反代模块状态：由“独立仓库/独立目录”更新为“已独立为私有仓库并完成独立 Android App（私人自用，不对外公开）”；主仓库继续不包含反代代码、素材、上游资料与实现细节。
- 反代私有 App 的界面设计稿于 2026-12-21 审核并选定方案，2026-12-22 实现；详见私有仓库记录。
- 进度如实记录：本体软件 `server/`、`android/`、`desktop/`、`firmware/` 截至 2026-12-22 仍未开工，为占位 README；P1 评测待 5·3 扫描件、P2 知识树样张待启动。
- 新增硬规则 14（私人素材边界）：反代私有 App 的表情等素材仅私人自用，不对外分发，不进入主仓库、公开网页或公开构建；原“发布渠道”顺延为 15。
- 2026-12-22 真机反馈：用户确认真机验证成功；后续体验优化项（动画、应用图标）记录在反代私有仓库待办，不进入主仓库；本体文档同步更新真机状态。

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
