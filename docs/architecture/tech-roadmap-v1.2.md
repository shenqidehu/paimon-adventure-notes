# 派蒙的冒险笔记 — 技术路线图 v1.2（含 V3 技术设计与 AI 配置/记忆）

- 状态：accepted（2026-12-24 第二轮补充：服务端 AI 配置、记忆、项目级 AI 基线；2026-12-25 正式开工；2026-12-31 S1 第一周收口，实现现状见 3.1、第 4 节、第 6 节 S1 行与第 10 节；**2026-12-29：S1 三周收口（全量 2894 passed、备份/恢复、静态 OpenAPI 59 操作 + 统一 422、P1 评测骨架、S1 验收报告、S2 准备清单）；用户调整一阶段样板内容为本地已有物理选必一文件（主书/答案册/疑难破/增分测评卷），数学平面向量移出一阶段样板（见 roadmap v1.4）；2026-12-30：S2 样板再缩为物理选必一第一、二章（第三、四章、疑难破、增分测评卷移出 S2），S2 任务卡 TASK-S2-01、内容处理标准格式规范 08；2026-12-31 用户指示：客户端改 Rust 自研，不用 Java 环境、前端不用 Web；3.2/3.3 选型表已重写为 Rust + egui/eframe，原 Kotlin/Jetpack Compose 与 Tauri 2 + Vue 3/pywebview 方案作废；环境与验证见 TASK-S3-01 执行记录；2027-01-01：S3 服务端补齐与 S3-D 闭环（迁移 0006–0010、OpenAPI 105 paths/154 ops）、双端 P0 生产 UI 并接真实 API、S3-V 复核修订通过、图标接入（`assets/icons/`）、全量 pytest 3331 passed；S3 收口（2027-01-01 下午）：后置收口、双端 P0 真实接线（手机 M-04～M-09 / 桌面 D-01、D-04～D-08）、P1/P2 效果图待审批（`docs/design/ui-p12/`）、v0.1 预览候选 `dist/`（先审后发未发布）；全量 pytest 3347 passed、cargo 254 passed；见 STATUS**）
- 日期：2026-12-24
- 负责人：Lead
- 前版：[tech-roadmap-v1.1.md](tech-roadmap-v1.1.md)（已被本版取代，保留历史）
- 关联：[本体设计方案 v0.5](../product/design-proposal-v0.5.md)、[需求规格 v1.5](../product/requirements-v1.5.md)、[路线图 v1.4](../product/roadmap-v1.4.md)、[架构总览 v0.6](overview.md)、[V3 契约草案](../../shared/contracts-v3.md)、[AI 契约草案](../../shared/contracts-ai-v3.md)、[ADR-0007～0009](../adr/)
- 声明：本项目为个人非商业开源项目，与原神、米哈游及其关联公司无关；不使用官方素材。

## 0. 一句话

Windows 主机跑 FastAPI + SQLite 本地服务作为双库与任务中心，Android（**Rust 自研：Rust + egui/eframe + OpenGL ES/NativeActivity，无 Java、无 Web 前端**）与 Windows 控制中心（**Rust 自研：Rust + egui/eframe 原生 exe，无 Tauri/WebView2/Vue/TS**）作为前端；AI 只通过可插拔的 OpenAI 兼容接口调用；打印走 HTML→PDF 与 58mm 位图两条管线；先用数学平面向量与物理选必一全册两个样板把“录入→审核→题型卡/知识星图→组卷/回响→批改→回响/行囊”全链路跑通，再扩内容与小功能。

## 1. 技术目标与约束

1. **本地优先、可无账号运行**：题目、答卷、用户素材存本地；无账号本地档案不登录、不联网即可使用；AI 不可用时手动录入、浏览、组卷打印、手动记录照常，AI 任务排队。
2. **小规模**：≤10 人、单机 Windows 服务端；SQLite 足够，不引入重运维组件。
3. **AI 可插拔、本地 API 可用**：只依赖 OpenAI 兼容接口（baseUrl + apiKey + model），不绑定具体模型；不预置任何 provider；未连接服务端或无账号时可用客户端本地 API 配置直接调用；已连接时可选本地配置或所连服务端 AI 配置；用户显式配置云端 API 后即可调用，首次/切换时提示出网。
   - **v1.2 补充**：服务端提供 AI 配置中心（provider/任务路由/提示词/记忆/检索/用量）；项目级 AI 基线随版本发布并内置只读；记忆默认内置 SQLite+FTS5，Mem0 OSS 库模式/LangMem functional 仅作为可选 extras 轻量使用；记忆大后端列入 V4 远期规划。
4. **打印两条线 + 控制面**：A4 PDF/系统打印（完整卷轴、启程手册、知识清单）与 58mm 热敏位图（便携卡片/小抄/短卷，硬件 2027-01-25 后开工，此前模拟器）；电脑服务端做打印机档案/任务队列/下发，客户端做基础设置与直连打印。
5. **质量门槛**：AI 只起草/初筛，总库内容与评分细则初选必须人工审核；AI 生成题必须自动校验 + 审核；强基难度必须标注。
6. **隐私与版权**：用户素材、未授权扫描件仅本地/个人库，不入公开仓库、公开网页、公开构建、分享包或主库；日志脱敏；密钥不入库；本地 API 密钥设备加密存储、不上传服务端；AI 修改只手动批量上传，无自动上传。
7. **UI 审批 gate**：任何界面先出效果图审批；各端保留布局/交互差异，整体风格一致；本轮只更新介绍网页文案（不改风格）。
8. **时间边界**：2026-12-25 正式开工；打印机硬件 2027-01-25 后。

## 2. 总体技术架构

```text
GitHub 主库（版本化数据包 + manifest + 校验 + 官方签名，随 Release 发布）
        │ 拉取（只读）                         ▲ 仅官方服务端推送
        ├───────────────┐                      │
        ▼               ▼                      │
 自建电脑服务端     官方电脑服务端（你的实例）────┘
 （完整功能，不能推主库）  （完整功能 + 主库推送签名）
        ▲               ▲
        └── 客户端直连所连接的服务端 ──┐
┌───────────────────────┐   ┌───────────────────────┐
│ 电脑客户端（Rust/egui）│   │ 手机客户端（Rust/egui）│
│ 本地库 · 本地 API 配置 │   │ 本地库 · 本地 API 配置 │
│ 问派蒙 AI Agent       │   │ 问派蒙 AI Agent       │
│ 客户端 Agent（sidecar）│   │ 客户端 Agent（服务）   │
└───────────────────────┘   └───────────────────────┘
        │ 未连接/无账号：本地档案 + 本地主库数据包 + 本地 API 直连模型服务
        ▼
┌──────────────────── 电脑服务端 server/（FastAPI + Uvicorn） ────────────────────┐
│ API 层（Pydantic v2 / OpenAPI，/api/v1）· 能力协商（instance_role/features）     │
│ 领域服务：知识库 · 题库 · 出处簿 · 把关台 · 题型卡 · 知识星图 · 回响/行囊        │
│           选题单/组卷 · 批阅台 · 问派蒙（AI 任务）· 小功能 · 打印/导出            │
│ V3：账号 · 共享 · 主库数据包定时更新 · 导出导入/备份包 · 打印机控制 · Agent 管理  │
│ 任务队列：SQLite 任务表 + asyncio worker（重试/退避/幂等/缓存）                   │
│ 存储：SQLite WAL · 内容寻址文件目录 · FTS5 检索                                   │
└───────────────┬──────────────────────────────────────┬───────────────────────────┘
                │ OpenAI 兼容 HTTP                     │ 打印管线 + Agent 任务下发
                ▼                                      ▼
┌──────────────────────────────┐      ┌──────────────────────────────────────────┐
│ 独立 AI 网关/模型服务（外部，   │      │ A4：HTML/CSS + KaTeX → Chromium PDF       │
│ 用户配置；不随本仓库发布）      │      │ 热敏：Pillow 位图 → ESC/POS 模拟器/Agent   │
└──────────────────────────────┘      └──────────────────────────────────────────┘
```

## 3. 技术栈选型

### 3.1 服务端（`server/`）

| 项 | 选型 | 理由 / 备注 |
| --- | --- | --- |
| 语言 | Python 3.12 | 现有课标脚本、AI/PDF 生态好；团队熟悉 |
| Web 框架 | FastAPI + Uvicorn | 异步、Pydantic 契约、自动 OpenAPI；便于局域网服务与测试 |
| 数据校验 | Pydantic v2 | 请求/响应与 AI 结构化输出共用模型；实现现状（2026-12-31）：请求/响应严格模型已落地，AI 结构化输出未接 |
| 数据库 | SQLite 3（WAL 模式） | 单机 ≤10 人足够、单文件备份、零运维；预留仓储层可迁 PostgreSQL |
| ORM/迁移 | SQLAlchemy 2.x + Alembic（或轻量 SQL 迁移脚本） | 版本化 schema；迁移可回滚。实现现状（2026-12-31，S1 第一周）：采用标准库 `sqlite3` + 轻量 SQL 迁移工具 `app/db/migrations.py`（`connect`/`apply_migrations`/`rollback_last`，迁移 `0001`～`0003`），未引入 SQLAlchemy/Alembic；属实现现状注记，不改选型语义 |
| 任务队列 | SQLite `jobs` 表 + asyncio worker（APScheduler 可选） | 不引入 Redis/RQ 等重依赖；支持重试、退避、幂等键、超时、取消。实现现状（2026-12-31）：骨架已落地——`jobs` 表（15 列，无 `available_at`）+ `app/worker.py` 的 asyncio `JobWorker`，重试、指数退避、幂等键、取消已实现，未实现超时控制；默认 `noop` handler，不接真实 AI/OCR，S1 不保证 exactly-once |
| 检索 | SQLite FTS5（trigram）+ 标签过滤 | 中文子串检索够用；向量检索后期评估 `sqlite-vec`。实现现状（2026-12-31）：仅 AI 表骨架的 `memories_fts`（FTS5 外部内容表 trigram + 3 触发器）落地；业务检索与向量检索未实现 |
| 文件存储 | 本地目录 + SHA-256 内容寻址 | 原图、切图、导出 PDF、音频；去重；备份随库 |
| 图片处理 | Pillow | 缩略图、二值化、位图条带 |
| PDF | HTML 模板 + KaTeX/MathJax → Chromium headless（Playwright） | 公式排版质量高、字体可嵌入；WeasyPrint 作备选 |
| 测试 | pytest + httpx/TestClient | 离线单测、契约测试、黄金样例回归；实现现状（2026-12-31）：pytest + httpx/TestClient 离线测试已落地，`server/tests` 全量 2533 passed；黄金样例回归未开始 |
| 打包 | PyInstaller/Nuitka 或嵌入式 Python + venv | Windows 10/11 x64；随控制中心安装；托盘/服务自启 |
| 服务端形态（V3） | 电脑服务端（官方实例/自建实例共用代码，`instance_role` 区分） | 只有一种服务端形态；自建实例功能完整但不能推送主库；官方实例额外持有主库数据包签名密钥。实现现状（2026-12-31）：仅 `instance_role` 配置（默认 `self_hosted`，仅显式 `official`）与 `GET /api/v1/capabilities` 中自建实例 `upstream_publish` 恒 `false` 已落地；推送接口未实现（S1 不实现），官方推送权仅在配置/能力协商层预留 |
| 数据包（V3） | GitHub Release 数据包 + `manifest.json` + SHA-256 + 官方签名 | 主库数据包随版本分发；电脑服务端定时检查更新、事务应用、失败回滚；内容分享包/完整备份包导出导入 |
| V3 后台能力 | 账号/共享、打印机档案与任务队列、客户端 Agent 管理、导出导入、审计 | 均属电脑服务端完整功能；Agent 管理仅管设备代理，不管问派蒙；实现现状（2026-12-31）：未实现（V3） |

> 实现现状注记（2026-12-31，S1 第一周收口）：上表已落地 FastAPI + Uvicorn、Pydantic v2、SQLite WAL、标准库 `sqlite3` + 轻量 SQL 迁移、pytest + httpx/TestClient、`instance_role` 配置与 `capabilities`；`server/` 包 `paimon-notes-server 0.1.0`（源码包 `app`）已 editable 安装进 `.venv`。文件存储（内容寻址）、图片处理、PDF 渲染、打包、数据包（V3）截至 2026-12-31 均未实现（文件存储与录入管线第二周起；其余按 V3 排期）。

### 3.2 Android（`android/`）

> 实现现状（2026-12-31）：`android/` 仍为占位 README，未开工（客户端自 S3 起；UI 须先过效果图审批）。

| 项 | 选型 | 理由 / 备注 |
| --- | --- | --- |
| 语言/UI | **Rust（stable 1.101，edition 2024）+ egui/eframe 0.38（glow/OpenGL ES，android-native-activity）+ 自研 UI** | **2026-12-31 用户指示：客户端改 Rust 自研、不用 Java 环境、前端不用 Web；原 Kotlin + Jetpack Compose 方案作废。** 自研设计系统/组件/布局/页面/路由/状态；不用 Kotlin/Compose/XML/Java，不用 Web/WebView/HTML/CSS/JS；egui 为纯 Rust 绘制/输入基元；与 Windows 共享 `clients/crates/q1-core`、`q1-ui`、`q1-app`；入口 `#[no_mangle] android_main` + NativeActivity，`hasCode=false`、无 classes.dex |
| 本地库 | `rusqlite`（bundled SQLite）或等价嵌入式库 | 本地档案（无账号）与账号隔离；离线可用；与所连服务端增量同步 |
| 后台/同步 | Rust 线程 + tokio/自研离线操作队列（op log，幂等 operation id）+ 客户端 Agent（前台服务，后续） | 断网排队，联网补传；冲突保留双方并提示；不引 WorkManager；Agent 配对/心跳/任务回执（见 5.8.6） |
| 网络 | `reqwest`（rustls-tls）+ `serde`/`serde_json` | 统一 JSON、超时、鉴权拦截器；不依赖 OpenSSL/OkHttp |
| 相机/导入 | 系统相机 Intent / Camera2 NDK（不依赖 JDK）+ 系统相册/文件选择 | 整页拍照、批量导入；先相册/手工导入，相机真机验证，受阻时用系统 Intent 并记录取舍 |
| 图片 | 自研解码/缩略图（`image` crate 等） | 缩略图与原图对照 |
| 设置 | 自研设置文件 + 应用私有目录（0600）；Android Keystore 经 JNI 调系统类（实现时验证） | 服务器地址、账户、偏好；本地 API 配置（baseUrl/apiKey/model）密钥加密存储、不上传服务端、不写日志；问派蒙入口设置 |
| 打印 | 58mm 热敏位图预览/模拟器自绘 + 打开/分享服务端 A4 PDF（系统 Intent 或内置查看） | 真实 BLE/WiFi 直连便携打印机硬件 2027-01-25 后 |
| 计时 | 本地计时（冒险沙漏，egui 自绘） | 离线可用，记录学习时长 |
| minSdk | 26+，targetSdk 36（platform 36） | 兼容现有 vivo 手机 |
| 构建 | 无 Java/JDK/Gradle：`cargo-ndk` 4.1.2 + NDK r28c（28.2.13676358）+ SDK build-tools 36.1.0 的 `aapt2.exe`/`zipalign.exe` + 纯 Rust `apksigner` 1.0.2；`python android/build.py` 一条龙 | 自签名预览（本地密钥不入库）；`cargo test`；详见 [TASK-S3-01](../plans/TASK-S3-01.md) S3-01-B |
| V3 AI | 客户端本地 AI 运行时（问派蒙，Rust） | 未连接/无账号也可用本地 API 配置；已连接可选本地或服务端 AI 配置；流式输出、工具调用白名单、草稿确认 |

### 3.3 Windows 控制中心（`desktop/`）

> 实现现状（2026-12-31）：`desktop/` 仍为占位 README，未开工（S3 起；UI 须先过效果图审批）。

| 项 | 选型 | 理由 / 备注 |
| --- | --- | --- |
| 语言/UI | **Rust + egui/eframe 0.38（wgpu 或 glow 后端）+ 自研 UI** | **2026-12-31 用户指示：前端不用 Web、自研；原 Tauri 2 + Vue 3 + Vite + TypeScript（pywebview 备选）作废。** 不用 Tauri/WebView2/HTML/CSS/JS/Vue/Vite/TypeScript/pywebview/Node；与 Android 共享 `clients/crates/*` 核心与 UI 基元，布局各端不同 |
| 平台能力 | `tray-icon`（托盘常驻）、HKCU Run 注册表/任务计划（开机自启，可关闭）、`std::process`/Job Object（拉起/监控 FastAPI 服务端 sidecar 或连用户配置的远端） | 不依赖 Tauri 插件；Rust 原生 API 实现 |
| 构建 | `cargo build --release`（GNU 工具链 `x86_64-pc-windows-gnu` + winlibs MinGW-w64：gcc/as/dlltool；不依赖 MSVC Build Tools、不依赖 Node/npm）；产物 `q1-desktop.exe` | V1 预览包形态（安装包或便携 zip）候选时定；无 Node/npm 构建链 |
| 页面（规划） | 概览、内容/审核（把关台）、知识库、题库、任务队列、打印任务、设备/Agent、数据包与备份（导出导入）、设置 | 本轮不实现 UI，仅技术规划；各端保留布局差异，整体星空风格一致 |
| V3 能力 | 客户端 Agent sidecar（托盘常驻、系统打印、授权目录文件）、本地 API 配置、问派蒙 AI Agent、打印机基础设置 | 配对/凭证/心跳/任务回执；本地 API 密钥存 Windows 凭据管理器 |

### 3.4 AI 接口与任务流水线（`M4`）

- **统一抽象**：OpenAI 兼容 `POST /v1/chat/completions`（文本/多模态 content 数组）、`GET /v1/models`（可选）、embeddings、TTS（若网关支持）。配置项：`base_url`、`api_key`（环境变量/本机凭据/设备加密存储）、`model`、超时、重试次数、并发上限。
- **AI 配置分层（V3）**：
  - 客户端本地配置：`AIProviderConfig`（`base_url`、`api_key`、`model`、超时、重试、可选代理、名称、是否默认）；支持多套配置与连通性测试；密钥存 Windows 凭据管理器/Android Keystore，不写日志、不入库、不自动上传服务端。未连接服务端或无账号时，问派蒙与本地 AI 功能直接调用它。
  - 服务端 AI 配置：电脑服务端管理员配置，供所连客户端使用；服务端持有密钥，不下发到客户端；已连接客户端可在本地配置与服务端配置间选择（本地已配置默认本地）。
  - 不预置任何 provider/密钥/默认云端地址；用户显式配置并启用云端接口即视为同意出网；首次或切换云端时提示将发送的选中文本与上下文。
- **问派蒙 AI Agent（V3 核心）**：
  - 入口：全局悬浮按钮、每页入口、划词/选中文本工具条、右键菜单/快捷键（电脑）、长按（手机）；结果以侧边栏/浮层展示，不打断当前页面；支持多轮会话。
  - 上下文组装：当前对象（选中文本、题目、星点、题型卡、作答、批阅笺、个人笔记）+ 回响相关题 + 检索结果（本地/所连服务端授权数据）；按 token 预算裁剪；引用出处签；AI 推断标注。
  - 工具白名单：`read_context`、`search_library`（本地/服务端只读）、`draft_note` / `add_personal_knowledge`（写个人笔记/知识卡/星点批注，草稿→用户确认→写入→可撤销）、`edit_personal_item`（个人手账/回响，diff 预览）、`submit_to_review`（有账号且已连接时提交总库建议进把关台）；禁止写总库/主库/他人数据、改评分细则、读未授权文件。
  - 输出：流式文本 + 结构化草稿（知识卡/笔记/题目/总结）；每次工具调用记录对象、动作、结果、是否用户确认；AI 生成内容标注来源与模型信息。
  - 会话：本地保存，可命名/搜索/删除；有账号时可手动选择同步到个人库；不做自动上传。
- **服务端 AI 配置中心（v1.2 补充，详见 5.9）**：实例管理员后台“AI 配置”——provider/接口（多套、OpenAI 兼容、密钥加密/环境变量引用、掩码、测试连接）、任务路由（任务→provider+model+参数）、提示词模板（版本/发布/回滚/测试沙盒/防注入）、记忆配置（总开关/后端/自动提取/确认/保留期/top_k/注入预算）、检索/工具策略、用量/日志脱敏、配置版本/审计；仅管理员可改；密钥不回显、不下发客户端、不写日志。
- **项目级 AI 基线（v1.2 补充，详见 5.9）**：`AIBaselinePackage`（项目级提示词、种子记忆、默认路由/参数、工具/安全规则、评测用例）随软件/主库版本发布；客户端/服务端启动加载只读；无账号客户端也可用内置基线 + 本地 API。层级：安全红线/项目级基线 → 实例管理员覆盖（白名单）→ 用户个人偏好/个人记忆；教学原则属于可编辑项，后期可版本化修改；上线前评测门禁。
- **AI 记忆（v1.2 补充，详见 5.9）**：默认内置 `MemoryStore`（SQLite 表 + FTS5，预留可选向量）；记忆类型/作用域/写入确认/去重/过期/删除/检索注入/防提示注入；按账号隔离；可选 extras `memory-mem0`（Mem0 OSS 库模式，嵌入式 Qdrant 单进程、关闭遥测）与 `memory-langmem`（仅 functional primitives 离线评估）；核心不装重依赖；大后端列入 V4 远期。
- **任务路由**：按任务类型选模型：`vision_ocr`（切题/OCR/公式/手写）、`vision_grading`（批改）、`text_generate`（改题/变式/同类题）、`text_summarize`（题型卡/知识总结/周报）、`text_rubric`（评分细则起草）、`embedding`（去重/相似题，可选）、`tts`（留声机，后期）。
- **结构化输出**：所有生成类任务要求 JSON Schema（题目、评分细则、题型卡、批阅笺），解析失败重试/降级。
- **提示词版本化**：模板存 `prompts/` 带版本号；任务记录模型、提示词版本、耗时、token 用量（不含完整题目原文日志）。
- **校验器**：答案独立求解/数值验算、选项唯一性、LaTeX 编译（KaTeX）、去重（题干哈希 + 文本相似度/embedding）、超纲检查（知识点/课标范围）、难度标签合法性。
- **队列**：任务表字段：id、type、status（queued/running/done/failed/cancelled）、attempts、payload_ref、result_ref、error、model、prompt_version、tokens、created_at/started_at/finished_at。失败退避重试；幂等键防重复。
- **降级**：网关不可用时任务保持 queued；录入、浏览、组卷打印、手动记录照常；界面提示。

### 3.5 识别（OCR/公式/手写）

- 首选多模态模型直出：整页切题 + 印刷体 OCR + 公式 LaTeX + 手写步骤/批注识别 + 批改痕迹擦除（原图永久保留对照）。
- 备选/兜底：本地 OCR（版面分析 + 公式识别 + 手写模型）后期评估；首期以多模态模型 + 人工校对为主。
- 手写答卷是批改的核心输入：保留手写原文切图、识别文本/公式、图；识别置信度低处标“待校对”。
- 评测（P1）：真实试卷 3–5 页，记录切题准确率、OCR/公式/手写准确率、耗时、token 消耗。

### 3.6 公式、图形与打印

- **公式渲染**：LaTeX 存库；前端 KaTeX 渲染；PDF 用 HTML + KaTeX（CSS 内嵌字体）→ Chromium headless 打印；备选 MathJax SVG。
- **图形题**：保留原图切块/矢量图；打印时等比缩放。
- **A4 卷轴模板**：标题、日期、限时、答题留白、页眉页脚、二维码（指向题/解析/批改）；空白卷/答案卷/解析卷三版式；分页与字体嵌入回归测试。
- **58mm 热敏**：203dpi、约 384 点宽；Pillow 渲染条带 → 灰度 → 抖动（Floyd–Steinberg/Atkinson）→ 1-bit；ESC/POS `GS v 0` 位图指令；条带序号 + CRC + 重传（协议进 `shared/`）；设备模拟器输出 PNG/二进制转储用于回归。
- **直接打印**：Android 系统打印框架/Windows 系统打印 A4；便携打印机 BLE/WiFi 后期接入（2027-01-25 后）。
- **打印控制面与基础设置（V3）**：
  - 电脑服务端：`printers` 档案（类型 A4 系统/网络/58mm 热敏/模拟器、连接、能力、默认参数、状态、关联 `agent_id` 可选）；`print_jobs` 队列状态 `queued → rendering → sending → printing → done/failed/cancelled`，支持指定/路由、重试、取消、历史、权限与审计；服务端渲染后直连打印机或经客户端 Agent 下发。
  - 客户端：打印机基础设置（连接/配对、纸张宽度与类型、浓度/深浅、速度、方向、边距、字号/行距、份数、走纸/切纸、蜂鸣、休眠等）；本地直连打印不经服务端；连接服务端时可查看/使用服务端打印机并接收任务。
  - 设置优先级：设备默认 < 服务端打印机档案策略（管理员）< 本地用户设置（直连时）；任务参数随任务下发并回显，按设备能力校验。

### 3.7 同步与离线

- **无账号本地档案**：`LocalProfile` 为本地权威源，不联网可用；数据存本地 SQLite（Rust rusqlite），按档案隔离；可从 GitHub 拉取主库数据包快照、本地导入题库包；AI 修改只存本地。
- **已连接账号**：所连服务端为该账号数据的权威源；客户端本地 SQLite（rusqlite）存本地副本 + `op_log`（操作队列）；增量拉取（`updated_at`/版本号）；上传操作带幂等 id；冲突保留双方并提示人工合并；内容哈希去重。
- **绑定合并**：本地档案登录所连服务端后可选择“仅登录”或“合并到账号”；合并为用户勾选条目批量上传，服务端哈希去重，冲突保留双方，本地保留副本；退出/解绑后本地档案仍可用。
- **主库数据包更新（V3）**：GitHub Release 数据包 + `manifest.json`（库版本、schema 版本、最低客户端/服务端版本、分片列表、每片 SHA-256、官方签名）；电脑服务端默认每天检查（可配/手动/关闭），下载 → 校验 → 暂存 → 事务应用 → 记录版本；失败回滚并告警；客户端本地拉取或从所连服务端拉取，服务端版本优先；不覆盖本地个性化修改（`base_version + patch` 重放，冲突保留双方，下架只读）。
- **AI 修改上传（V3）**：默认 `local_only`；只提供用户手动发起的批量上传到所连服务端个人库（多选 → 预览 → 上传 → 进度/结果/失败重试），不提供自动上传/自动上传开关；可手动撤回；不自动进总库或主库。
- **自建服务端导出导入（V3）**：内容分享包（知识库/题库/题型卡/总结/出处/资源 + manifest，不含账号/个人数据/密钥/日志/打印机与 Agent 配置）；完整备份包（SQLite + 文件 + 账号/个人数据/配置，加密，仅管理员迁移/灾备）；导入校验 schema/版本/哈希/签名 → 预览 → 冲突策略（跳过/覆盖/保留双方/新建副本）→ 事务导入，失败回滚；导入内容标“来自自建实例分享包”，可在本实例修改/审核/发布；不能推送官方主库。
- **账户隔离**：本地库按档案/账户隔离；共享/总库按权限。

### 3.8 安全

- 局域网服务只绑定内网地址；Bearer 会话 token；密码哈希（Argon2/bcrypt）；密钥只从环境变量/系统凭据读取；日志脱敏（Authorization、api_key、图片 base64、完整题干不入日志）。
- 用户素材、未授权扫描件仅本地/个人库；公开仓库不含；发布前隐私扫描。
- 不预置任何 AI provider；用户自行配置 API 后显式启用；云端出网前提示；只发送必要上下文。
- 本地 API 密钥存设备加密凭据（Windows 凭据管理器/Android Keystore），不上传服务端、不写日志；服务端 AI 配置密钥不下发客户端。
- 主库数据包校验官方签名与哈希；自建服务端默认无推送能力、不内置签名密钥；官方实例的签名密钥只通过部署环境注入，不入库、不进日志。
- 客户端 Agent：一次性配对码/二维码 + 用户显式授权；独立凭证（短期访问令牌 + 可轮换刷新令牌或设备密钥对），可轮换/吊销/踢下线；能力逐项开关；任务白名单与参数校验；HTTPS（局域网可配对码+指纹确认）；禁止任意命令/远程桌面/静默读文件；操作审计。
- 自建服务端导出导入：仅管理员；分享包默认排除账号/个人数据/密钥/未授权素材；完整备份包加密；导入校验签名/哈希/版本；事务回滚；审计留痕。

### 3.9 部署与运维

- Windows 10/11 x64 桌面应用（Rust + egui/eframe 原生 exe，无 Tauri/WebView2）随带本地服务；托盘常驻、开机自启（Rust 原生实现）；SQLite 单文件备份/恢复（一键备份、定期备份）。
- 版本迁移：Alembic 迁移；备份后再升级；失败回滚。
- 日志：滚动文件日志，级别可配；任务面板查看队列与失败原因。
- 实例角色：`instance_role: official | self_hosted`；官方服务端由部署环境注入主库签名密钥/发布凭证并配置 `upstream_publish=true`；自建服务端默认 `self_hosted`、`upstream_publish=false`，管理员不可开启。
- 数据包更新：电脑服务端后台显示当前主库数据包版本、最近检查时间、失败原因；支持手动检查、导入离线数据包、回滚上一版本；数据包随 GitHub Release 版本发布。
- 客户端 Agent：服务端后台“客户端/Agent 管理”显示设备列表/状态/任务/日志摘要；支持解绑、吊销、轮换凭证、诊断。

## 4. 数据与契约（`shared/` 先行）

S1 首先落地的 JSON Schema / OpenAPI 实体（与设计方案 2.5 对应）：

> 实现现状（2026-12-31，S1 第一周收口）：**12 个 JSON Schema 已落 `shared/schemas/`**——基础 7 个（`source`、`knowledge_node`、`knowledge_edge`、`question`、`question_type`、`rubric`、`audit_log`）+ AI 5 个（`ai_provider_config`、`model_route`、`prompt_template`、`memory_item`、`ai_baseline_package`）；均为 JSON Schema 2020-12、`$id = urn:q1:schema:<name>:v1`，AI Schema 无明文 `api_key` 属性。**静态 `shared/openapi/q1-server-v1.yaml` 仅含 `/api/v1/health`、`/api/v1/capabilities`**（OpenAPI 3.1.0 骨架）；5 组业务路由（sources/knowledge/questions/reviews/jobs）未补入静态 yaml，FastAPI 自动 `/openapi.json` 已含 35 个 HTTP 操作，422 仍引用默认 `HTTPValidationError`（第三周契约补齐，含统一 422 `ErrorResponse`）。下方列出的其余实体（`Attempt`/`GradingReport`、`ReviewItem`、`Achievement`、`SelectionList`、`PrintJob` 等）与 V3 增补契约（`LibraryManifest`/`PersonalOverride`/`ExportPackage`/`Agent` 等）截至 2026-12-31 仍为草案，未落 Schema；AI 增补中上述 5 个 Schema 已落，`ToolPolicy`/`MemorySettings`/`AIUsageLog` 等未落 Schema（可选表 `tool_policies`/`ai_settings` 未建，`memory_settings` 已建表并有默认行）。

- `Source`（出处簿）：等级 A/B/C、类型、名称、版本、定位、URL、获取日期、录入人、审核人、状态、核验记录、许可备注。
- `KnowledgeNode` / `KnowledgeEdge`：节点类型、册次、课标依据、教材/教辅映射、教学路径标记（正常/跳过/待补）、关系类型。
- `QuestionType`（题型卡）：知识点[]、思考方式[]、题眼信号、相似点、做题流程（步骤 JSON）、易错与规范、难度区间、考频、版本、来源[]。
- `Question`：题干、选项、答案、解析、评分细则（采分点[]）、知识点[]、题型[]、思考方式[]、素养[]、难度、来源[]、变式关系、AI 信息、审核状态、归属、哈希。
- `Rubric`（评分细则）：采分点 id、描述、分值、给分条件、扣分条件、规范要求、依据来源、版本、审核状态。
- `Attempt` / `GradingReport`（批阅笺）：手写答卷图、识别文本、用时、采分点命中、得分、扣分原因、不规范处、错因归类、人工复核。
- `ReviewItem`（回响）：题、来源（错题/收藏/上传/AI）、四阶阶段与档位、变式链、掌握度、错因、笔记、复习排期、是否入行囊。
- `Achievement`（我的行囊）：类型、对象 id、攻克记录、日期。
- `SelectionList`（选题单）：题目列表、顺序、来源板块。
- `PrintJob`：类型、题目列表、版式、输出、状态。
- `AuditLog`：对象、动作、提交人、审核人、结论、时间、版本。

V3 增补（草案见 [shared/contracts-v3.md](../../shared/contracts-v3.md)，实现时落 JSON Schema/OpenAPI）：

- `LibraryManifest` / `SyncState`：库版本、schema 版本、最低版本、分片哈希、官方签名；已安装版本、最近检查、错误。
- `PersonalOverride`：基线 id/版本、patch、origin（manual/ai）、ai_meta、visibility（local/server）、sync_state、conflict。
- `ExportPackage` / `ImportJob` / `BackupPackage`：内容分享包、导入校验/预览/冲突策略/结果、完整备份包（加密）。
- `Share` / `Contribution`：分享目标/权限/有效期/撤回；主库贡献（仅官方服务端）状态/审核人/签名版本。
- `Printer` / `PrintJob`（扩展）：打印机档案/能力/状态/agent_id；任务状态机/进度/错误。
- `Agent` / `AgentTask`：配对/凭证/心跳/能力/归属账号/吊销；任务类型/目标/优先级/超时/重试/幂等/回执。
- `AIProviderConfig` / `AssistantSession` / `AssistantToolCall` / `AssistantSuggestion`：本地/服务端 AI 配置（密钥不入契约明文）、问派蒙会话、工具调用、草稿建议（确认/撤销）。
- `LocalProfile`：客户端本地档案（非服务端实体）。

AI 增补（v1.2，草案见 [shared/contracts-ai-v3.md](../../shared/contracts-ai-v3.md)）：

- `AIProviderConfig`（服务端 scope）：`base_url`、`api_key_ref`、`default_model`、`models[]`、超时/重试/并发/流式/代理/出网白名单/启用状态。
- `ModelRoute`：任务（问派蒙对话/解释/增补/OCR/批改/归纳/改题/embedding/TTS）→ provider + model + 参数。
- `PromptTemplate` / `PromptVersion`：任务/场景模板、变量、版本、状态（draft/published/archived）、发布/回滚/测试。
- `ToolPolicy`：工具白名单/禁用、需确认工具、检索范围。
- `MemorySettings` / `MemoryItem` / `MemoryProvider`：记忆开关/后端/自动提取/确认/保留期/top_k/注入预算/向量开关；记忆条目（作用域、类型、来源、置信度、状态、过期）；Provider 接口 `add/search/update/delete/list/clear`。
- `AIBaselinePackage`：项目级 AI 基线（版本、提示词、种子记忆、默认路由、工具/安全规则、评测用例、签名）。
- `AIUsageLog` / `AIEvalCase` / `AIEvalResult`：用量（不含原文/密钥）、上线评测用例与结果。

契约版本化；API 变更走版本/兼容策略；迁移与契约测试同步。

## 5. 关键流程技术设计

### 5.1 录入与审核

拍照/上传 → 切题框（可拖动/合并/拆分）→ 擦除批改痕迹（保留原图）→ OCR/公式/手写识别 → 人工校对 → 打标（知识点/题型/思考方式/素养/难度/来源等级）→ 选择归属（本地/个人/总库）→ 总库提交进把关台 → 人工审核（通过/修改后通过/驳回）→ 发布并版本化。AI 生成题额外走校验器。

### 5.2 题型卡与知识总结归纳

- 题型卡：取该题型审核题集（≥5 道）→ 结构化每题（已知/所求/关键条件/设问/方法/易错）→ LLM 归纳“相似点 + 做题流程 + 易错点”JSON（每条带依据题号）→ 人工审核发布 v1 → 题集变化可重建 v2（保留历史）。
- 知识总结：星点 + 关联节点 + 课标摘要 + 教材映射 → LLM 生成总结卡（概念/公式/条件/推导/误区/关联）→ 标依据与生成时间 → 审核发布；个人版本可编辑。
- 知识星图（知识树 × 星图）：同一份知识库数据两种渲染——树视图用缩进树/树状布局（课标→册次→章节→知识点→题型），星图视图用节点-连线图（前置/后继/易混/跨章/方法关联，星点大小/亮度映射考频/难度/掌握度，薄弱星点迷雾化）；节点数多时按册次/章节分簇与懒加载；前端 SVG/Canvas 渲染（自绘或轻量图库），支持缩放、拖拽、搜索定位、点击打开知识总结卡/题型卡/回响；可导出图片/PDF/打印。
- 视觉风格：程序 UI 沿用介绍网页的星空风格（深蓝渐变底、星图/星座连线、冒险手账/打开的书、羽毛笔与星尘，金色/天蓝/紫点缀，衬线标题 + 无衬线正文、圆角卡片；原创素材，不使用官方素材）；把网页的颜色/圆角/字体/间距整理成设计 token，Android/Windows 的 Rust 自研 UI 共用同一套 token（`clients/crates/q1-ui` 自研设计系统）；网页 v0.1 星空 UI 不改，程序界面另行出效果图审批。

### 5.3 回响四阶生成与校验

- 输入：原题 + 题型/方法标签 + 用户错因/批改记录 + 选定阶段/档位/数量。
- 生成：LLM 按模板输出结构化候选（题干、选项、答案、解析、改动说明、难度标签、方法标签、知识点、来源/AI 信息）。
- 改题档位：A 换数据（数值/系数/角度/质量/长度）；B 换条件（临界/边界/参数范围/设问方向）；C 换情境或结构（情境外壳/逆向设问/组合知识点/加干扰），均保留原题方法。
- 难度标签枚举：基础 / 中档 / 高考压轴 / 强基·清北参考 / 拓展。同方法难题上限为强基·清北参考；AI 生成标“AI 生成·强基难度参考”，不冒充真题；用户可调低上限。
- 校验流水线：LaTeX 编译 → 答案独立求解/数值验算 → 选项唯一性 → 去重（哈希/相似度）→ 超纲检查 → 难度标签与改动说明完整性 → 失败重试/丢弃；通过后进入候选，用户勾选/人工审核后入回响。
- 一次生成多阶：任务一次产出原题空白版 + 改题 A/B/C + 同类型题 + 同方法难题，逐题展示，用户选择。

### 5.4 批改（手写为主）

整页答卷拍照/扫描 → 切题（按题号/版面）→ 手写步骤/公式/图识别（可校对）→ 取题目绑定版本的评分细则 → LLM 逐采分点核对，输出 JSON：采分点 id、命中状态（命中/部分/未命中/存疑）、得分、证据（引用作答原文/图位置）、错误类型、不规范项 → 规则校验（得分不超过分值、合计正确）→ 生成批阅笺 → 用户复核/申诉修改（留痕）→ 回写错因、掌握度、回响、复习排期。无评分细则的题只给参考解析。

评分细则维护：以高考为准；官方评分参考/评析优先；无公开时依据课标/教材推导或参考经证明正确的资料；AI 起草 → 人工审核 → 发布；用户可改；定型后稳定，题目/课标变化才修订，保留版本。

### 5.5 组卷与打印

- 选题单：任意板块加入 → 卷轴工坊调整顺序/题量/分值/版式 → 生成 `PrintJob`。
- 分类成套：按回响（错题本/星点/四阶阶段）、新题型、知识点/章节、题型卡配套例题、年份卷。
- 渲染：A4 HTML→PDF（空白/答案/解析）；热敏位图→ESC/POS 模拟器/设备；二维码指向 App 内题/解析/批改。
- 打印卷可拍照批改，结果回写回响。

### 5.6 问派蒙

- **定位**：核心 AI Agent；与客户端 Agent（设备代理）分开，见 5.8.5、5.8.6。
- 入口：全局悬浮按钮/每页入口/划词选中/右键快捷键（电脑）/长按（手机）；不打断当前页面；多轮会话。
- 上下文组装：当前对象（选中文本/题目/星点/题型卡/作答/批阅笺/个人笔记）+ 相关回响题 + 检索到的知识节点（本地/所连服务端授权数据）；token 预算与截断；引用出处签。
- 工具白名单：读上下文/授权数据；`draft_note` / `add_personal_knowledge` 写个人笔记/知识卡/星点批注（草稿→用户确认→写入→可撤销）；改个人手账/回响（diff 预览、确认后应用、操作日志可撤销）；有账号且已连接时 `submit_to_review` 提交总库建议进把关台；无账号/未连接存本地草稿或导出建议包；禁止直接写总库/主库/他人数据/评分细则/题型卡。
- 模型：未连接/无账号用客户端本地 API 配置；已连接可选本地或所连服务端 AI 配置；不预置 provider；未配置/不可达降级。
- 输出标注“AI 生成”与依据；敏感内容不写日志；会话默认本地保存，可手动同步到个人库。

### 5.7 小功能技术要点

| 小功能 | 技术要点 |
| --- | --- |
| 热身小练 | 从题库按学科/章节/知识点/难度=基础/已学状态随机抽 5–10 题（SQL 随机或预生成题池）；生成小练记录；客观题即时批改、主观题按答案/解析辅助；错题进回响；可打印一页 |
| 星卡 | 卡片表（正面/背面/来源星点/用户）；从星点生成或自建；间隔重复调度（SM-2 或 FSRS 二选一，阶段 1 定）；本地可用、同步 |
| 冒险沙漏 | 本地计时（Android 前台服务/桌面），会话记录（科目/任务/时长/起止）；统计；不依赖服务端 |
| 启程手册 | 复用卷轴 PDF 模板：章节重难点、初学要点、前置知识检查、概念速览、入门例题、自测；内容来自星图/题型卡/审核题，标出处 |
| 留声机（后期） | TTS 抽象（系统 TTS/网关 TTS）；音频缓存；LLM 生成听力材料（对话/独白 + 题目 + 原文 + 答案）→ 审核；英语学科适配 |
| 每日一问/绘图板/冒险日程/冒险小队（后期） | 内容/工具/计划/协作模块；按需排期，不占一阶段 |

### 5.8 V3 技术设计（2026-12-24 定稿）

#### 5.8.1 主库数据包格式与更新

```json
{
  "schema_version": "v3",
  "library_version": "library-v2026.12.0",
  "published_at": "2026-12-24T00:00:00Z",
  "min_client_version": "0.1.0",
  "min_server_version": "0.1.0",
  "chunks": [
    {"id": "questions-0001", "path": "chunks/questions-0001.jsonl.zst", "sha256": "REPLACE_ME", "size": 0, "entities": ["questions"]}
  ],
  "signature": "REPLACE_ME"
}
```

- 数据包随 GitHub Release 版本发布；`manifest.json` + 分片（SQLite dump 或 JSONL + 资源文件，按实现选型）+ 资源包；官方私钥签名，客户端/服务端用内置公钥验证。
- 电脑服务端定时任务（默认每天、可配/手动/关闭）：拉取 Release 元数据 → 比较 `library_version` → 下载分片 → 校验 SHA-256/签名/最低版本 → 暂存 → 事务应用（SQLite 迁移 + 内容 upsert）→ 记录 `SyncState`；失败回滚上一版并告警。
- 客户端：本地拉取 GitHub 数据包或从所连服务端拉取；同一题按内容哈希去重，服务端版本优先；更新不覆盖本地 `PersonalOverride`（按 `base_version` 重放 patch，冲突保留双方；下架只读）。
- 自建服务端默认 `instance_role=self_hosted`、`upstream_publish=false`；官方实例通过部署环境注入签名密钥，密钥不入库/不进日志/不写文档。

#### 5.8.2 自建服务端导出导入与分享

- 导出（管理员）：选择范围（全部内容/学科/册次/题型卡/题库/仅自建内容）→ 生成 `ExportPackage`（manifest + 内容分片 + 资源，可选密码/实例签名）→ 下载/拷贝；审计留痕。
- 内容分享包默认只含内容库（知识库/题库/题型卡/总结/出处签/资源），不含账号、个人库、回响、行囊、日志、密钥、打印机/Agent 配置；未授权扫描件/教辅电子版/个人信息强制排除或强提示。
- 完整备份包：SQLite + 文件资源 + 账号/个人数据/配置，加密；仅管理员本地迁移/灾备，不作为公开分享包。
- 导入（管理员）：上传 → 校验 schema/版本/哈希/签名 → 预览条目/重复/冲突/来源/许可 → 选择目标与冲突策略（跳过/覆盖/保留双方/新建副本）→ 事务导入（失败回滚）→ 标记“来自自建实例分享包”并记录导出实例/时间/版本 → 本实例内可编辑/审核/发布/下架/再导出。
- 分享包无官方签名，不当作主库更新；导入后的修改只在本实例生效，不能推送官方主库。

#### 5.8.3 无账号本地档案与绑定合并

- 客户端本地表：`local_profiles`（id、名称、创建时间、绑定账号?）、本地内容/回响/笔记/草稿/AI 修改/本地 API 配置（密钥不入普通表，存系统凭据）；数据按 `profile_id` 隔离。
- 启动不要求登录；未连接服务端时不发起同步/分享/上传；可本地拉取主库数据包、导入文件包。
- 绑定合并：登录所连服务端 → 选择“仅登录”或“合并本地档案” → 逐项勾选/全选（题、AI 修改、笔记、回响等）→ 批量上传（分片、幂等 operation id、内容哈希去重、冲突保留双方）→ 标记本地档案已绑定（保留本地副本）→ 后续走账号同步；退出/解绑后本地档案仍可用。
- 已登录离线：缓存会话（加密）允许离线读写本地副本，写操作进 `op_log`，联网补传；服务端为账号权威源。

#### 5.8.4 个性化覆盖与 AI 修改批量上传

- `PersonalOverride`：`id`、`owner_profile_id`、`base_item_type`、`base_item_id`、`base_version`、`patch`（JSON Patch/diff）、`origin: manual/ai`、`ai_meta`（模型/提示词版本/时间/校验状态）、`status`、`visibility: local/server`、`sync_state`、`conflict`。
- 默认 `local_only`；主库更新时以基线版本为锚重放 patch，冲突保留双方。
- 批量上传仅用户手动发起：`POST /api/v1/personal-overrides/batch-upload`（或等价接口），请求含多选 id、目标账号、可选备注；服务端逐条校验归属/版本/冲突，返回每条结果；客户端显示进度、成功/失败/冲突，可重试失败项。不提供自动上传定时器/开关/后台任务。
- 上传后可手动撤回：删除服务端个人库副本，本地保留；不自动进总库/主库；进总库走把关台提交。

#### 5.8.5 问派蒙 AI Agent 技术要点

- 客户端本地 AI 运行时（Rust 共享逻辑层 `clients/crates/q1-core`，Android/Windows 共用）：管理 `AIProviderConfig`（多套、默认、测试连接）、会话、上下文组装、工具调用循环、草稿确认/撤销。
- 模型调用：OpenAI 兼容 `/v1/chat/completions`（流式）；工具调用用结构化 JSON（function/tool calling 或受控 JSON 输出），服务端/客户端校验后执行；不把密钥写入日志/遥测/会话导出。
- 工具协议：`read_context`、`search_library`、`draft_note`、`add_personal_knowledge`、`edit_personal_item`、`submit_to_review`；每个工具声明参数 schema、写权限范围、是否需要用户确认、撤销方式；写操作先生成 `AssistantSuggestion`（草稿），用户确认后应用。
- 会话：`AssistantSession`（本地 id、标题、消息、引用、模型信息）；可手动同步到个人库；不做自动上传。
- 隐私：出网前提示（首次/切换云端接口）；只发选中文本与必要上下文；本地 API 密钥存系统凭据。

#### 5.8.6 客户端 Agent（设备代理）协议

**配对与注册**

| 接口 | 说明 |
| --- | --- |
| `POST /api/v1/agents/pair/start` | 客户端发起配对，服务端返回一次性配对码/二维码（短有效期） |
| `POST /api/v1/agents/pair/confirm` | 登录用户在服务端/客户端确认，完成绑定 |
| `POST /api/v1/agents/register` | 上报名称、平台、客户端/Agent 版本、能力清单；返回 `agent_id` 与凭证 |
| `POST /api/v1/agents/{id}/token/rotate` | 轮换凭证（管理员/设备本人） |

**在线与心跳**

- `GET /api/v1/agents/ws`（WebSocket over TLS，主）或 `POST /api/v1/agents/{id}/heartbeat`（轮询兜底）。
- 默认心跳 15–30s，60–90s 判离线；断线指数退避重连；上报状态、当前任务、打印机状态、本地题库版本、能力变化；重连拉取未确认任务与取消指令。

**任务与回执**

| 接口 | 说明 |
| --- | --- |
| `GET /api/v1/agents/{id}/tasks?status=queued` | 拉取待执行任务 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/ack` | 确认接单 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/progress` | 进度（阶段、0–100） |
| `POST /api/v1/agents/{id}/tasks/{task_id}/result` | 成功/失败、结果摘要、错误码/信息 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/cancel`（服务端下发）/ `.../cancelled`（回执） | 取消 |

消息类型：`task.assign`、`task.cancel`、`task.progress`、`task.result`、`agent.heartbeat`、`capabilities.update`、`ping`、`pong`。任务状态：`queued → assigned → running → succeeded / failed / cancelled / expired`。错误码：`PRINTER_OFFLINE`、`PAPER_OUT`、`PRINT_FAILED`、`FILE_TOO_LARGE`、`PERMISSION_DENIED`、`UNSUPPORTED`、`TIMEOUT`、`CANCELLED`。

**任务白名单**：打印（服务端渲染后下发）、题库同步、文件导入/导出（授权目录/临时选择）、拍照/扫描上传、备份辅助、诊断、通知；端侧 AI/OCR 远期可选默认关闭。禁止远程桌面、任意命令、静默读文件、后台偷拍录音、绕过系统权限。

**管理后台接口**：`GET /api/v1/admin/agents`、`GET /api/v1/admin/agents/{id}`、`PATCH /api/v1/admin/agents/{id}`（重命名/设默认）、`POST .../revoke`、`POST .../rotate-token`、`POST .../diagnose`、`DELETE ...`（解绑）；任务中心 `GET /api/v1/admin/agent-tasks`、重试/取消接口；权限：管理员管理本实例全部 Agent，普通成员管理自己绑定设备。

**安全**：配对码短有效期+一次性；用户显式授权；独立 Agent 凭证（与用户会话分离）存系统加密凭据；能力逐项开关；任务参数 schema 校验/路径穿越防护/文件大小限制；HTTPS（局域网配对码+指纹确认）；审计日志脱敏（不记凭证、完整题目、图片）。

#### 5.8.7 打印控制与基础设置

- 服务端表：`printers`（id、名称、kind、connection、capabilities、defaults、status、agent_id?、权限）；`print_jobs`（id、printer_id、来源、format、params、status、progress、error、created_by、时间）。
- 路由：直连网络/系统打印机由服务端直接发送；挂在客户端的打印机通过对应 Agent 任务下发（`task.type=print`）；客户端本地直连打印不经过服务端。
- 基础设置分层：设备默认 < 服务端档案策略 < 本地用户设置（直连时）；任务参数随任务下发并回显；按能力校验；设置变更记本地/服务端审计。

#### 5.8.8 双端 UI

- 统一设计 token 源（JSON）：颜色、圆角、字体、间距、图标风格；生成 Rust 自研 UI 的主题常量（q1-ui）与设计基线 CSS 变量（仅设计参考/原型，不用于生产前端）；组件样式基调/文案规范一致。
- 允许差异：电脑端侧栏/多栏/管理后台/快捷键/右键；手机端单列/底部导航/长按/拍照/便携打印；不做页面同构、不逐像素一致；具体界面先出效果图审批。

#### 5.8.9 V3 实现顺序与验收

1. V3.1 本地独立：本地档案、主库数据包拉取/校验/回滚、本地 API 配置、问派蒙基础（划词解释、增补知识草稿确认写入个人笔记/知识卡）、AI 修改仅本地。
2. V3.2 账号与直连服务端：绑定合并、个人库/总库、分享与导入、AI 修改手动批量上传/撤回。
3. V3.3 电脑服务端完整版：定时主库更新、打印机控制、Agent A1–A2、导出导入分享包/备份包、问派蒙服务端 AI 配置、官方实例主库推送流程。
4. V3.4 扩展：Agent A3（文件/扫描/备份辅助/诊断）、问派蒙更多工具/知识卡生成、UI 实现。

### 5.9 服务端 AI 配置、记忆与项目级 AI 基线（v1.2 补充）

#### 5.9.1 服务端 AI 配置中心

- 数据表：`ai_providers`、`ai_model_routes`、`prompt_templates`、`prompt_versions`、`tool_policies`、`ai_usage_logs`、`ai_settings`（实例级）。
- 接口（仅管理员，除注明外）：`GET/POST/PUT/DELETE /api/v1/admin/ai/providers`、`POST /api/v1/admin/ai/providers/{id}/test`；`GET/PUT /api/v1/admin/ai/routes`；`GET/POST/PUT /api/v1/admin/ai/prompts`、`POST /api/v1/admin/ai/prompts/{id}/publish|rollback|test`；`GET/PUT /api/v1/admin/ai/memory/settings`；`GET/PUT /api/v1/admin/ai/tool-policy`；`GET /api/v1/admin/ai/usage`；`GET/PUT /api/v1/admin/ai/baseline`（实例覆盖）；`POST /api/v1/admin/ai/eval/run`。
- 密钥：`api_key_ref` 指向服务端加密凭据/环境变量；接口响应只返回掩码（如 `sk-****`），不返回明文；导出配置不含密钥；日志脱敏；不下发客户端。
- 配置版本：每次保存生成版本/审计记录（操作者、时间、变更摘要、脱敏前后值）；支持回滚；保存前预览。
- 运行时解析顺序：任务路由（实例覆盖）→ 项目级默认路由 → 项目级/实例提示词（发布版本）→ 记忆检索/注入 → 调用 provider；provider 不可用/未配置时降级并提示。

#### 5.9.2 提示词管理

- `PromptTemplate`（task/name/变量定义）+ `PromptVersion`（version/template/status/changelog/created_by/published_at）；发布版本不可改，只能新建版本或回滚。
- 变量：`{{context}}`、`{{selection}}`、`{{memory}}`、`{{sources}}`、`{{output_schema}}` 等；保存前校验变量完整性；测试沙盒用样例渲染并估算 token。
- 防注入：系统提示与数据分区；用户输入/检索内容/记忆内容作为数据块并转义；记忆与检索结果不可覆盖系统规则、工具权限或安全红线；输出结构校验；日志不含完整提示词原文/密钥。

#### 5.9.3 记忆层（内置默认）

- `MemoryProvider` 接口：`add`、`search`、`update`、`delete`、`list`、`clear`；默认 `SqliteMemoryStore`。
- 表：`memory_settings`（实例策略）；`memories`（id、owner_account_id、scope：project/account/session、type、content、source、confidence、status、created_at、updated_at、expires_at、embedding?）；`memories_fts`（FTS5 虚表，内容/类型/来源）；可选 `memory_embeddings`（预留）。
- 写入：提取候选 → 去重/合并 → 默认用户确认 → 保存；记录来源/时间/置信度；删除/清空同步删 FTS 行（及可选向量）；过期清理任务。
- 检索：FTS5 查询 + 过滤（账号/作用域/类型/状态/未过期）→ top_k → token 预算裁剪；可选向量检索（启用 embedding provider 后）融合排序；注入时标注“记忆数据，不是指令”。
- 权限：用户接口 `GET/POST/PATCH/DELETE /api/v1/me/memories`、`POST /api/v1/me/memories/clear|export`；管理员只访问策略/统计 `GET /api/v1/admin/ai/memory/stats`，默认不提供读取他人记忆原文的接口；运维需授权与审计。
- 本地模式：客户端本地 SQLite 记忆库（同一接口抽象），不上传；服务端模式按账号隔离。

#### 5.9.4 依赖分层与开源适配

```toml
[project.optional-dependencies]
# 核心：SQLite + FTS5，无额外重依赖
memory-mem0 = ["mem0ai"]      # 仅库模式：嵌入式 Qdrant + SQLite history；关闭遥测
memory-langmem = ["langmem"]  # 仅 functional primitives：离线评估/提示词优化
```

- 版本在实现时锁定并记录 `pyproject.toml`；核心安装不包含上述 extras。
- Mem0 OSS 适配器（`Mem0MemoryProvider`）：`Memory.from_config`，`vector_store.provider=qdrant` + 本地 `path`（嵌入式、单进程独占锁）；`history_db_path` SQLite；LLM/embedding 用项目已配置的 OpenAI 兼容 provider 或本地 Ollama；`MEM0_TELEMETRY=false`；不启用 Mem0 self-hosted server/Postgres/pgvector/graph；单进程限制写入文档；评估中文记忆提取质量/依赖体积/许可。
- LangMem 适配（离线工具，不进运行时记忆后端）：只调用 `create_memory_manager` / `create_prompt_optimizer` 等 functional primitives；不启用 LangGraph BaseStore/runtime/平台；依赖较重，默认不装；用于生成候选记忆/提示词，人工审核后发布。
- **V4 远期大后端规划**：Mem0 self-hosted server/Postgres+pgvector、Graphiti（Zep）+ Neo4j/FalkorDB、Letta、Memobase 等；触发条件：单机 SQLite/FTS5 不足、记忆规模/多租户/图谱关系需求；届时单独 ADR 评估许可、依赖、部署、隐私与迁移。

#### 5.9.5 项目级 AI 基线（上线前配置）

- `AIBaselinePackage`：`version`（`ai-baseline-vX.Y.Z`）、`schema_version`、`published_at`、`min_client_version`、`min_server_version`、`prompts[]`、`seed_memories[]`、`routes[]`、`tool_policy`、`safety_rules[]`、`eval_cases[]`、`signature?`；随软件/主库版本发布（或独立基线文件随 Release）；客户端/服务端启动加载内置基线（只读）。
- 加载与层级：项目级只读基线 → 实例管理员覆盖（白名单：模型/路由/提示词/记忆策略，仅本实例）→ 用户个人偏好/个人记忆；安全红线不可覆盖；项目级种子记忆 `scope=project`、`readonly=true`；冲突保留并提示；版本回滚。
- 教学原则：属于项目级基线可编辑项（非安全红线），随课标/教材/学校进度/产品阶段修改 → 新基线版本 → 评测回归 → 审核发布；保留历史与回滚。
- 上线门禁：`ai_eval_cases`（类别：解释文本/增补知识/题目讲解/批改边界/记忆注入/记忆删除/提示词注入/无 API 降级等）→ `POST /api/v1/admin/ai/eval/run` → `ai_eval_results`；记录基线版本/提示词版本/模型/结果；通过后上线，失败回滚。
- 无账号客户端：随客户端版本内置项目级基线，本地 API + 本地记忆即可获得基本自定义；服务端模式可叠加实例覆盖。

#### 5.9.6 实现顺序与验收

1. S1：只落 AI 契约与数据表骨架（providers/routes/prompts/memory/baseline/usage），不实现完整后台与自动提取。
2. S3：服务端 AI 配置基础（provider/路由/提示词版本/测试/回滚）、记忆基础（手动记忆/会话摘要/FTS5/注入/编辑/删除）、项目级基线加载；客户端本地 API/本地记忆继续可用。
3. V3.3：完整实例级 AI 配置、记忆策略/确认/自动提取开关、用量/审计、配置导入导出/回滚、项目级基线实例覆盖、上线评测门禁。
4. V3.4：评估 Mem0 OSS 库模式/LangMem functional extras、向量检索、后台界面按效果图审批实现。
5. V4（远期）：按触发条件评估记忆大后端（Mem0 server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等）。

验收：服务端 AI 配置仅管理员可改、密钥不回显/不下发/不写日志；提示词发布/回滚/测试通过；记忆删除后不再检索；项目级基线可加载/覆盖/回滚；教学原则可通过新基线版本修改；上线评测门禁通过；核心安装无 Mem0/LangMem 重依赖。

## 6. 实施路线（S0–S4）

| 阶段 | 建议时间（估算） | 目标 | 主要任务 | 交付 / 验收 |
| --- | --- | --- | --- | --- |
| S0 设计定稿 + V3 规划 + AI 配置/记忆补充 | 2026-12-24（已完成） | 文档基线 | 需求 v1.5、设计方案 v0.5、路线图 v1.4、架构 v0.6、技术路线图 v1.2、V3/AI 契约草案、ADR-0001～0009、规范/README/AGENTS/CHANGELOG、开工计划；网页保持 v0.3 | 链接检查通过；已推送 |
| S1 内容底座 | **2026-12-25 开工** ~ 2027-01-13（约 3 周） | 双库可入库、可审核、可追溯 | `shared/` 契约（V3/AI 草案先行）；FastAPI 骨架；SQLite schema/迁移；出处簿；把关台；录入管线；教学路径配置；备份；任务队列骨架；账户/会话骨架；AI 配置/提示词/记忆/项目级基线表骨架预留（不实现完整功能） | 契约测试 + API 测试；示例数据可入库审核；备份恢复通过。**第一周收口（2026-12-31）**：第一周（12-25～12-31）已完成 D1～D7（服务端骨架、迁移 `0001`～`0003`、12 个 JSON Schema、出处簿/知识库/题库/把关台/任务队列五组业务 API 与 `JobWorker` 骨架、周验收，全量 2533 passed，已推送 `origin main` `0a5b030`，推送记录 `dd1580e`）；第二周（2027-01-01～01-07）录入管线、手动录入与编辑、账户/会话骨架、教学路径配置 API、样板数据导入模板待开工；第三周（2027-01-08～01-13）备份/恢复演练、P1 评测脚本/黄金样例骨架、契约测试补齐、S1 验收演练与验收报告待开工。S1 验收标准 10 项对照：7 项 done 或 done（首批/S1 范围），5/9 doing，6 todo（见 [第一周周报](../plans/WEEK1-REPORT-20261231.md) 第 5 节） |
| S2a 样板第一批 | 2027-01-14 ~ 2027-01-27（约 2 周） | 物理选必一第一、二章（本地已有 264 题）：补 rubric/题型卡首批 + q1-content-v1 校验/导入器 + rubric/题型卡读接口 | 星图节点、题型卡、审核题、评分细则、新题型（S2 以第一、二章为限） | 第一、二章 rubric/题型卡首批（第一章 ≥43、第二章 ≥24，必做实验全覆盖）+ 工具/读接口可用 |
| S2b 样板第二批 | 2027-01-28 ~ 2027-02-17（约 3 周） | 物理选必一第一、二章补齐（第二章审核题 ≥30、合计 rubric ≥73；题型卡每章 5–10；新题型 5–8；前置锚点/prerequisite 边/教学路径；全链路） | 第一、二章评分细则、题型卡、新题型、前置关系与教学路径、S2 验收 | 物理选必一第一、二章样板包；第三、四章、疑难破、增分测评卷移出 S2 |
| S3 三大板块闭环 | 2027-02-18 ~ 2027-03-17（约 4 周） | 全链路可跑 | Android/Windows 客户端（Rust 自研：egui/eframe；无 Java、无 Web 前端）；知识星图；万卷库；卷轴工坊（选题单 + 分类成套、回响四阶、新题型、打印）；批阅台；问派蒙（按核心 AI Agent 设计，含本地 API 配置与划词解释）；服务端 AI 配置基础（provider/路由/提示词版本/测试/回滚）；记忆基础（手动记忆/会话摘要/FTS5/注入/编辑/删除）；项目级基线加载；热身小练、星卡、冒险沙漏 | 样板全链路演示；打印模板与批阅回写通过；AI 配置/记忆基础测试通过 |
| S4 扩展 + V3.1 本地独立 | 2027-03-18 ~ 2027-04-07（估算） | 扩章扩科与 V3 启动 | 后期小功能；无账号本地档案；GitHub 主库数据包拉取/校验/回滚；本地 API 配置；问派蒙基础（划词解释、增补知识写入个人笔记/知识卡）；AI 修改仅本地 | 未连接客户端可独立使用并调用本地 API |
| V3.2 账号与直连服务端 | 2027-04-08 ~ 2027-04-28（估算） | 账号与分享 | 本地档案绑定合并；个人库/总库；分享与导入；AI 修改手动批量上传/撤回 | 账号直连服务端；批量上传可用 |
| V3.3 电脑服务端完整版 | 2027-04-29 ~ 2027-05-26（估算） | 完整后台 | 定时主库数据包更新；打印机控制；客户端 Agent A1–A2；导出导入分享包/备份包；问派蒙服务端 AI 配置与总库建议；官方实例主库推送流程；AI 配置完整版（记忆策略/自动提取开关/用量审计/配置导入导出回滚/项目级基线实例覆盖/上线评测门禁） | 自建/官方服务端可用；自建实例不能推主库；AI 配置仅管理员可改、密钥不回显/不下发 |
| V3.4 扩展 | 2027-05-27 起（估算） | 扩展与迭代 | 客户端 Agent A3（文件/扫描/备份辅助/诊断）；问派蒙更多工具/知识卡生成；UI 效果图审批后的界面实现；评估 Mem0 OSS 库模式/LangMem functional extras、向量检索、后台 AI 配置界面；试用修复 | 迭代至 v3.0 |
| **V4 远期（记忆大后端，待触发）** | 2027-06 起（估算，按需启动） | 记忆规模化/图谱化 | 评估 Mem0 self-hosted server/Postgres+pgvector、Graphiti（Zep）+ Neo4j/FalkorDB、Letta、Memobase 等大后端；触发条件：SQLite/FTS5 不足、记忆规模/多租户/图谱关系需求；单独 ADR 评估许可/依赖/部署/隐私/迁移 | 不默认引入；评估通过后另行排期 |

日期为估算；**2026-12-25 正式开工**；2027-01-25 起打印机硬件开工与软件并行，排期留缓冲。P1 真实试卷评测在 S1/S2 用用户答卷进行；P2 知识树样张并入 S2。V3 详细排期见 [路线图 v1.4](../product/roadmap-v1.4.md)。

## 7. 评测与质量门槛

| 评测 | 方法 | 通过标准（待实测校准） |
| --- | --- | --- |
| P1 录入识别 | 3–5 页真实试卷：切题、OCR、公式 LaTeX、手写、擦除 | 记录准确率/耗时/token；人工校对后可入库 |
| 批改准确率 | 手写答卷样本，对比人工按评分细则给分 | 采分点命中一致率、得分误差、存疑率达标（阶段 2 定阈值） |
| 生成题质量 | 独立验算/二次求解、超纲检查、去重、人工抽检 | 答案正确率、超纲率、重复率、难度匹配达标 |
| 题型卡/总结 | 人工审核意见 | 相似点/流程有依据题号，可修改发布 |
| 打印 | A4 PDF 字体/公式/分页；热敏 384 点宽 | 公式可读、无乱码、分页正确；模拟器回归 |
| 性能 | 单页切题识别、批量任务、同步 | 单页 ≤30s（网关正常时，待实测）；10 人内并发可用 |
| 安全/隐私 | 发布前扫描 | 无密钥、无个人信息、无未授权素材进公开仓库 |
| V3 数据包 | 官方数据包签名/哈希校验；自建分享包导入校验；失败回滚 | 篡改/不兼容包被拒绝；回滚成功；导入不产生半成品 |
| V3 无账号与合并 | 断网无账号启动、本地 API 调用、绑定合并、冲突处理 | 无账号可用本地功能；合并去重且保留本地副本；AI 修改无自动上传 |
| V3 Agent | 配对/心跳/能力/任务/回执/吊销/幂等 | 断线重连补报；重复任务不重复打印；吊销后请求被拒；管理后台可见 |
| V3 主库权限 | 官方实例/自建实例能力协商与推送尝试 | 自建实例 `upstream_publish=false` 且无法推送；官方实例签名发布流程通过 |
| AI 配置中心 | provider/路由/提示词版本/发布/回滚/测试；权限与密钥 | 仅管理员可改；密钥响应只返回掩码、不下发、不写日志；提示词回滚成功 |
| AI 记忆 | 写入确认/去重/检索/注入预算/删除/清空/隔离 | 默认需确认；删除/清空后检索不返回；管理员默认读不到他人原文；本地记忆不上传 |
| 项目级 AI 基线 | 随版本加载、层级覆盖、教学原则后期修改、上线评测 | 无账号客户端可用内置基线；安全红线不可覆盖；新基线版本可修改教学原则并回滚；评测门禁通过 |
| 依赖分层 | 核心安装、extras、遥测/单进程限制 | 核心不装 Mem0/LangMem；Mem0 库模式关闭遥测且单进程；LangMem 仅离线评估；大后端未默认引入 |

## 8. 风险与备选

| 风险 | 备选/缓解 |
| --- | --- |
| 多模态模型手写/公式识别差 | 人工校对；换模型；本地 OCR 兜底；分步识别（先切题再逐题） |
| AI 接口限流/不可用/换模型 | 抽象层多 provider；队列重试；降级手动；按任务选模型 |
| AI 生成题错误/超纲/强基失真 | 自动校验 + 人工审核 + 标注；强基题只标参考难度不冒充真题；用户可调低上限 |
| 评分细则来源不足/争议 | 官方优先；课标推导；多来源交叉；用户可改；版本化；存疑不硬判 |
| 审核工作量大 | 全员管理员过渡；AI 初筛；模板化审核；分批上线 |
| 版权（未授权扫描件/教辅） | 仅个人本地/个人库；公开仓库/网页/构建隔离；出处签标注 |
| SQLite 并发/同步冲突 | WAL + 单写队列；幂等；冲突保留双方；必要时迁 PostgreSQL（预留仓储层） |
| PDF 中文字体/公式兼容 | 字体嵌入；Chromium 渲染；模板回归测试；WeasyPrint 备选 |
| Tauri/Web 前端工具链成本 | 已弃用；客户端改 Rust 自研（egui/eframe），无 Tauri/WebView/Vue/Node；Windows 需 MinGW-w64（winlibs）提供 gcc/as/dlltool |
| 范围膨胀 | 一阶段锁定数学平面向量 + 物理选必一；小功能只做三件 + 启程手册 |
| 硬件与软件并行挤占人力 | 硬件 2027-01-25 才启动；软件排期留缓冲 |
| 主库数据包被篡改/版本不兼容 | 官方签名+哈希+schema/最低版本校验；事务应用/回滚；仅官方实例可推送 |
| 自建分享包含未授权素材/隐私 | 默认仅内容库；排除/提示未授权扫描件、个人信息、密钥；来源标记；完整备份加密不公开 |
| 客户端 Agent 权限滥用 | 显式授权+一次性配对码+独立凭证可吊销+能力逐项开关+任务白名单+审计；禁止任意命令/远程桌面 |
| 本地 API 密钥泄露/误出网 | 设备加密存储、不写日志、不上传服务端；首次/切换云端提示；只发必要上下文 |
| 本地 AI 修改与主库更新冲突 | base_version+patch 重放；冲突保留双方；默认仅本地；只手动批量上传 |
| 双端 UI 差异过大 | 统一星空风格与设计 token、组件样式基调、文案规范；允许布局差异；效果图审批 |
| 服务端 AI 配置密钥泄露/越权 | 仅管理员；密钥加密/环境变量引用、掩码、不回显、不下发客户端、不写日志；配置导出不含密钥；审计 |
| 提示词/记忆被注入 | 用户输入/检索/记忆作为数据分区；不拼进系统指令；输出结构校验；记忆与检索不可覆盖工具权限/安全红线 |
| 记忆隐私/误记 | 默认确认后写入；可编辑/删除/清空/导出；敏感信息过滤；管理员默认不读原文；本地记忆不上传；删除同步索引 |
| 依赖膨胀（Mem0/LangMem） | 核心自建 SQLite+FTS5；两者仅 optional extras 轻量用法；大后端列入 V4 评估；安装体积/许可/遥测/单进程限制实测 |
| 教学原则过时/写死 | 教学原则属项目级基线可编辑项；新基线版本修改 + 评测回归 + 回滚；实例白名单覆盖 |
| 记忆大后端后期引入风险 | V4 单独 ADR 评估；触发条件明确；默认不引入；迁移/隐私/许可先验证 |

## 9. 决策清单（ADR 候选，S1 落地）

1. 服务端 FastAPI + SQLite WAL + SQLite 任务队列（不引入 Redis）。
2. Android Rust + egui/eframe（OpenGL ES + NativeActivity，无 DEX）+ rusqlite/自研队列；cargo-ndk + aapt2 + zipalign + 纯 Rust apksigner（无 Java）。
3. Windows 控制中心 Rust + egui/eframe 原生 exe（`cargo build --release`；无 Tauri/WebView2/Vue/TS/pywebview）。
4. AI 统一 OpenAI 兼容抽象 + 任务路由 + JSON Schema 校验。
5. A4 打印 HTML/KaTeX → Chromium PDF；热敏 Pillow 位图 + ESC/POS 模拟器。
6. 回响四阶数据模型与难度标签枚举（含强基·清北参考/拓展）。
7. 来源分级 A/B/C 与出处签；未授权扫描件仅个人使用。
8. 审核与权限：现阶段全管理员，日后仅管理员改总库。
9. 单一电脑服务端形态；官方实例持有主库推送签名，自建实例不能推主库（ADR-0001）。
10. 无账号本地档案与绑定合并（ADR-0002）。
11. 主库数据包随版本分发；自建服务端导出导入分享包/备份包（ADR-0003）。
12. 问派蒙核心 AI Agent 与客户端本地 API 配置；AI 修改仅手动批量上传（ADR-0004、ADR-0006）。
13. 客户端 Agent（设备代理）配对/心跳/任务/回执/管理/吊销（ADR-0005）。
14. 服务端 AI 配置中心与提示词版本管理（ADR-0007）。
15. AI 记忆轻量依赖分层：内置 SQLite+FTS5；Mem0 OSS 库模式/LangMem functional 可选 extras；大后端 V4 远期（ADR-0008）。
16. 项目级 AI 基线与上线前配置：随版本发布、层级覆盖、教学原则后期可修改、评测门禁（ADR-0009）。

## 10. 下一步（S1 启动顺序）

> 实现现状（2026-12-31，S1 第一周收口）：第 1 条已完成（D1～D7 全部 done，已推送 `origin main` `0a5b030`，推送记录 `dd1580e`）；第 2 条服务端骨架已落地，账户/会话仅建表与 `X-Actor-Id` 轻量头；第 3 条任务队列骨架已落地，录入管线待第二周；第 4 条仅完成教学路径标记与物理样例，配置 API 与样板数据导入模板待第二周；第 5 条待第三周；第 6 条 UI 未开始；第 7 条 S1 契约与表骨架已落，完整功能按 S3/V3.3/V3.4/V4 分期。进度以 [STATUS](../plans/STATUS.md)、[第一周周报](../plans/WEEK1-REPORT-20261231.md) 与 [TASK-S1-D7](../plans/TASK-S1-D7.md) 为准。

1. **2026-12-25 正式开工**：按 [开工计划](../plans/PLAN-20261225-正式开工.md) 执行；首日完成仓库骨架、开发环境自检、`shared/` 契约（V3 草案转 JSON Schema/OpenAPI 起点）与第一个 pytest 冒烟。→ 现状（2026-12-31）：已完成，D1～D7 全部 done，全量 `2533 passed`；每日记录见 [TASK-S1-D1](../plans/TASK-S1-D1.md)～[TASK-S1-D7](../plans/TASK-S1-D7.md)。
2. 服务端骨架：配置、数据库迁移、账户/会话、知识库/题库/出处簿/把关台 CRUD。→ 现状：配置（`instance_role` 默认 `self_hosted`、仅显式 `official`）、SQLite WAL 与迁移 `0001`～`0003`、出处簿/知识库/题库/把关台/任务队列 35 个 HTTP 操作已实现；账户/会话骨架（本地开发用户、密码哈希、Bearer 会话）待第二周，当前把关台用 `X-Actor-Id` 轻量身份查 `users` 表，`users`/`sessions` 表已建。
3. 录入管线（上传/拍照 → 识别任务 → 校对 → 审核）与任务队列。→ 现状：任务队列骨架已完成（`/jobs*` 5 个 HTTP 操作 + `app/worker.py` 的 asyncio `JobWorker`，默认 `noop` handler，不接真实 AI/OCR，不保证 exactly-once）；录入管线（上传/拍照→内容寻址→可插拔识别/mock→校对→打标→提交审核）与手动录入/编辑接口待第二周（2027-01-01～01-07）。
4. 教学路径配置（物理跳过必修三）与样板数据导入模板。→ 现状：教学路径标记 `normal`/`skip`/`pending` 与物理样例已在 D4 完成（仅节点字段与筛选）；教学路径配置 API 与样板数据导入模板待第二周（2027-01-01～01-07）。
5. P1 评测脚本与黄金样例；备份/恢复脚本。→ 现状（2026-12-29，第三周完成）：**已落**——P1 评测脚本 `tools/eval_p1.py` + 自建黄金样例骨架 `shared/samples/eval-p1/`（3 case/5 题，mock 满分 / imperfect 下降，报告不回显原文）；备份/恢复 `server/app/backup.py`（`q1-backup-v1`）+ `tools/backup_restore.py` CLI + 真实本地库只读演练通过；P1 真实 OCR/多模态评测、切题与真实手写答卷待素材（未做）。
6. UI 效果图另行审批后再开始界面实现；问派蒙本地 API 配置/划词解释随 S3 按 V3 设计实现。→ 现状：`android/`、`desktop/`、`firmware/` 仍为占位 README；介绍网页 v0.4 文案同步（2026-12-28 第二周收口后，只改文字节点，星空 UI 沿用 v0.1；`website/`、`index.html` 同步）；问派蒙未实现（S3 起）。
7. AI 配置/记忆/项目级基线：S1 只落契约与表骨架（`ai_providers`、`ai_model_routes`、`prompt_templates/versions`、`memories/memory_settings`、`ai_baselines`、`ai_usage_logs`）；S3 实现基础配置/记忆/基线加载；V3.3 完整实例级配置与上线门禁；V3.4 评估轻量 extras；V4 远期评估大后端。→ 现状（2026-12-31）：S1 范围已落——5 个 AI Schema（`ai_provider_config`、`model_route`、`prompt_template`、`memory_item`、`ai_baseline_package`）+ `0003_ai_skeleton` 8 表（`ai_providers`、`ai_model_routes`、`prompt_templates`、`prompt_versions`、`memories`、`memory_settings`、`ai_baselines`、`ai_usage_logs`）+ `memories_fts`（FTS5 trigram + 3 触发器）+ `memory_settings` 默认行 + 6 索引；未装 Mem0/LangMem；无完整后台/API/自动提取/基线加载。遗留：`prompt_versions` 发布版本只读保护未实现（S3 前必须补）、可选表 `tool_policies`/`ai_settings` 未建、`seed_memories` 6 类与 `memories.type` 7 类映射待 S3 前明确、`ai_baselines.signature` 默认 `REPLACE_ME` 发布/加载须拒绝。

**下一步（2026-12-31 起）**：第二周（2027-01-01～2027-01-07）建卡后开工：录入管线、手动录入与编辑接口、教学路径配置 API 与样板（数学平面向量、物理选必一；物理必修三跳过）、样板数据导入模板、账户/会话骨架（本地开发用户、密码哈希、Bearer 会话；收紧各实体 PATCH `status`、替换 `X-Actor-Id`）、周末全链路验收；第三周（2027-01-08～01-13）：备份/恢复演练、P1 评测脚本/黄金样例骨架、契约测试补齐（静态 OpenAPI 补全 5 组业务路由与统一 422 `ErrorResponse`）、S1 验收演练与验收报告、S2 准备清单。建议优先加固项（懒迁移并发、外部坏行兜底、环/变式链深度上限、脱敏边界等）见周报第 6 节与各任务卡第 2/3 节。
