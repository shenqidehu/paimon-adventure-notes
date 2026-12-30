# 架构总览 v0.6（公开版）

- 状态：accepted（2026-12-24 第二轮补充：服务端 AI 配置、记忆、项目级 AI 基线；2026-12-31 S1 第一周实现进度见第 5.1 节）
- 日期：2026-12-24
- 负责人：Lead
- 关联：[需求规格 v1.5](../product/requirements-v1.5.md)、[本体设计方案 v0.5](../product/design-proposal-v0.5.md)、[路线图 v1.4](../product/roadmap-v1.4.md)、[技术路线图 v1.2](tech-roadmap-v1.2.md)、[V3 契约草案](../../shared/contracts-v3.md)、[AI 契约草案](../../shared/contracts-ai-v3.md)、[ADR-0001～0009](../adr/)
- 声明：本项目为个人非商业开源项目，与原神、米哈游及其关联公司无关；不使用官方素材。

## 1. 总体结构（本体）

```text
                  ┌──────────────────────────────────────────┐
                  │ GitHub 主库（公开、只读）                  │
                  │ 版本化数据包 + manifest + 校验 + 官方签名   │
                  └───────┬──────────────────────▲───────────┘
                          │ 拉取数据包             │ 仅官方服务端推送（随版本发布）
          ┌───────────────┴──────────┐            │
          ▼                          ▼            │
  自建电脑服务端              官方电脑服务端（项目维护者实例）
  （完整功能，不能推主库）      （完整功能 + 主库推送权）
          ▲                          ▲
          └──── 客户端直连所连接的服务端 ────┘
   ┌──────────────────────┐   ┌──────────────────────┐
   │ 电脑客户端（含 Agent） │   │ 手机客户端（含 Agent） │
   │ 本地库 · 本地 API 配置 │   │ 本地库 · 本地 API 配置 │
   │ 问派蒙 AI Agent       │   │ 问派蒙 AI Agent       │
   └──────────┬───────────┘   └──────────────────────┘
              │ 无账号或未连接服务端时
              ▼
   本地档案：GitHub 主库数据包快照 + 本地导入 + 本地个性化/AI 修改
             + 客户端自设 API（OpenAI 兼容）调用问派蒙/本地 AI
```

电脑服务端（Windows 主机，FastAPI + SQLite WAL）是唯一服务端形态，任何用户可自建；官方实例与自建实例功能相同，唯一差别是官方实例持有主库数据包签名密钥/发布凭证，可向 GitHub 主库推送新版本，自建实例不能。客户端连哪个服务端，账号、题库、共享、个人库、打印任务、Agent 管理都直通该服务端，不经过中间服务端。

## 2. 模块边界

- **本体只依赖抽象 OpenAI 兼容接口**；不预置任何 provider、密钥或默认云端地址。用户可在客户端本地配置 API（baseUrl + API key + model），未连接服务端或无账号也可调用问派蒙与本地 AI；已连接时可选本地配置或所连服务端 AI 配置。AI 网关/模型服务为独立组件，不随本仓库发布；删除后本体仍可运行（AI 功能降级为手动/排队）。
- **本仓库不包含任何反代模块代码、契约、上游适配或调研资料**；不直接调用第三方云 API。
- **V3 数据来源**：GitHub 主库（只读，官方签名数据包，随版本发布）→ 电脑服务端（本机定时更新，形成服务端总库 `global`，可加入本实例审核内容）→ 客户端（从所连服务端拉取，或本地拉取 GitHub 主库数据包）。用户数据分层：`local`（本地按档案隔离）/ `personal`（服务端个人库）/ `global`（服务端总库）/ `shared`（共享关系）；回响、行囊、选题单是个人数据；总库内容经把关台审核发布。
- **无账号本地档案**：不登录、不联网可用；可绑定并合并到所连接服务端的账号。AI 修改默认只存本地，只提供用户手动发起的批量上传（无自动上传）。
- **主库推送权**：只有官方服务端可推送；自建服务端可导出内容分享包、导入他人分享包并在本实例内修改、审核、发布，但不能写官方主库，不冒充主库。
- **两类 Agent**：问派蒙（核心 AI Agent，面向用户、随时调用、解释文本/增补知识/修改个人数据）与客户端 Agent（设备代理，配对、心跳、能力、任务、回执、管理、吊销）；共用工具白名单/授权/确认/审计框架，管理入口分开。
- **服务端 AI 配置中心（v0.6）**：仅实例管理员可改；provider/接口、任务路由与模型参数、提示词模板（版本/发布/回滚/测试/防注入）、记忆配置、检索/工具策略、用量与日志脱敏、配置版本/审计；密钥加密/掩码、不回显、不下发客户端、不写日志。
- **AI 记忆（v0.6）**：默认内置 `MemoryStore`（SQLite 表 + FTS5，预留可选向量）；账号级长期/会话级短期记忆；写入默认确认、可编辑/删除/清空、删除同步索引；按账号隔离、管理员默认不读原文；可选 extras 仅轻量用法（Mem0 OSS 库模式嵌入式 Qdrant 单进程、关闭遥测；LangMem 仅 functional primitives 离线评估）；大后端列入 V4 远期规划。
- **项目级 AI 基线（v0.6）**：`AIBaselinePackage`（项目级提示词、种子记忆、默认路由、工具/安全规则、评测用例）随软件/主库版本发布，客户端/服务端启动加载只读；无账号客户端也可用内置基线 + 本地 API；层级：安全红线/项目级基线 → 实例管理员覆盖（白名单）→ 用户个人偏好/个人记忆；教学原则属可编辑项，后期可通过新基线版本修改并评测/回滚。
- **打印子系统**：电脑服务端做打印机档案、任务队列、渲染与下发；客户端做本地打印机基础设置与直连打印；协议独立于本体 UI；2027-01-25 前不采购硬件、不动手焊接组装，只做模板、位图渲染、ESC/POS 模拟器与云端调用代码。
- **UI**：各端保留布局/交互差异，整体风格一致（星空视觉、设计 token、组件样式基调、文案规范）；具体界面按 UI 审批 gate 出效果图。
- **来源与版权**：内容带出处签与来源等级（A/B/C）；用户上传或自行搜集的未授权扫描件仅个人使用（本地/个人库），不进入公开仓库、公开网页与公开构建，也不得进入分享包、总库或主库。

## 3. 领域架构（设计方案 v0.3 沿用 + v0.4 增补）

### 3.1 双数据底座

- **知识库**（总知识库）：知识点节点（课标主干 + 教材章节 + 教辅考点 + 方法/实验/题型挂载点）+ 关系（包含、前置、后继、易混、跨章、方法）+ 教学路径（已学/在学/跳过/待补，支持物理跳过必修三）。维护：AI 提议 + 人工审核 + 版本化。
- **题库**（总题库）：题目（题干/选项/答案/解析/评分细则/知识点/题型/思考方式/素养/难度/来源/变式关系/AI 信息/审核状态）+ 题组（同类题组、变式链、回响链）。

### 3.2 前端三大板块

- **知识星图**（知识梳理）：**知识树 × 星图合一**（合并原介绍网页的知识树与星图）——知识树保留课标/教材/章节/知识点/题型的层级与可生长；星图把前置、后继、易混、跨章同源、方法关联连成星座连线，星点大小/亮度表示考频、难度或掌握度（点亮）。同一份数据可切树视图、星图视图、课标/教材/题型/思考方式视图，生成思维导图、知识总结卡、知识清单；叠加个人笔记与掌握度（点亮）。
- **视觉风格**：程序 UI 沿用介绍网页的星空风格（深蓝星空底、星图/星座连线、冒险手账/打开的书、羽毛笔与星尘，金色/天蓝/紫点缀，衬线标题 + 无衬线正文、圆角卡片；原创 SVG/CSS，不使用官方素材）；网页 v0.1 星空 UI 不改，具体程序界面另按 UI 审批 gate 出效果图。
- **万卷库**（题型总结）：题型卡（相似点、做题流程、易错与规范、典型例题与变式、我的关联）；按知识点与思考方式两种索引；由题集经 AI 归纳 + 人工审核生成。
- **卷轴工坊**（做题中心）：选题单（购物车式暂存）与分类成套（回响/新题型/知识点/题型卡）两种组题；回响四阶（原题、改题 A/B/C 档、同类型题、同方法难题≤清北强基参考并标注）；新题型；打印（空白/答案/解析卷，A4/系统打印/折叠小册/热敏/自制便携打印机）。

### 3.3 支撑模块

- **批阅台**：手写答卷识别 → 取评分细则 → AI 逐点核对（存疑标记）→ 批阅笺 → 用户复核 → 回写错因/掌握度/回响/行囊；解析卡。
- **问派蒙**：核心 AI Agent；带上下文（题目/星点/题型卡/作答/批阅笺/选中文本），可随时解释文本、增补知识、改个人手账/回响（diff、可撤销）；总库改动走把关台；降级可用；未连接客户端可用本地 API 配置。
- **我的行囊**：成就收藏（已解决错题、已攻克题型、点亮星点、里程碑）；可复测，复测错回响。
- **出处簿/把关台**：来源台账与出处签；A/B/C 分级；待审队列、通过/驳回/下架、版本与审核记录。
- **小功能**：启程手册（预习小册，一阶段随打印模板）、热身小练（随机基础题，一阶段）、星卡（一阶段）、冒险沙漏（一阶段）；留声机（英语阶段）；每日一问、绘图板、冒险日程、冒险小队（后期）。

### 3.4 数据流

```text
采集（拍照/上传/网络/用户总结/AI）
  → 切题、擦除、OCR/公式/手写识别 → 人工校对
  → 打标（知识点/题型/思考方式/素养/难度/来源）→ 把关台人工审核
  → 总库（知识库/题库）或个人库（回响）
  → 题型卡/知识总结/知识星图生成与审核
  → 选题单/分类成套 → 卷轴打印 → 作答（手写/App）
  → 批阅台按评分细则批改 → 批阅笺/解析卡
  → 回响四阶重做 → 掌握度更新 → 攻克入行囊 → 点亮星点
```

V3 新增数据流：官方服务端审核 → 生成主库数据包（官方签名）→ GitHub Release 随版本发布 → 自建服务端/客户端下载校验应用；自建服务端导出内容分享包 → 他人导入 → 本实例修改/审核/发布；本地 AI 修改 → 用户手动批量上传 → 个人库；问派蒙草稿 → 用户确认 → 个人笔记/知识卡/个人库。

### 3.5 V3 部署形态、数据包与 Agent（详见设计方案 v0.4 第 12 节）

- **服务端**：单一电脑服务端形态；官方实例（可推主库）与自建实例（不能推主库）共用代码；能力协商 `GET /api/v1/capabilities` 返回 `instance_role: official/self_hosted`、`features[]`（`upstream_publish` 仅官方实例为真）。
- **数据包**：主库数据包（官方签名、随版本发布、只读）、内容分享包（自建服务端导出、可导入修改、无官方签名）、完整备份包（管理员自用、加密）。统一 `manifest` + 分片哈希 + schema 版本 + 事务应用/回滚。
- **无账号与合并**：客户端本地档案（`LocalProfile`）→ 绑定账号 → 勾选合并上传（哈希去重、冲突保留双方、本地保留）。
- **个性化与 AI 修改**：`PersonalOverride`（base_id、base_version、patch、origin、ai_meta、visibility、sync_state）；默认 `local_only`；只手动批量上传到个人库；可撤回；不自动进总库/主库。
- **问派蒙（AI Agent）**：全局入口、上下文、工具白名单（读授权数据、写个人数据、提交总库建议）、本地 API 配置/服务端 AI 配置分层、会话本地保存。
- **客户端 Agent（设备代理）**：配对/注册/凭证、心跳、能力、任务白名单、队列/幂等/回执/取消/重试、管理后台、审计、吊销；自建服务端同样具备完整 Agent 管理。
- **打印机**：服务端打印机档案与任务队列；客户端基础设置与直连；Agent 执行下发任务。
- **契约**：[shared/contracts-v3.md](../../shared/contracts-v3.md)（V3 草案）；实现时按 `/api/v1` 版本化。

### 3.6 服务端 AI 配置、记忆与项目级 AI 基线（v0.6 增补，详见设计方案 v0.5 第 13–14 节）

- **AI 配置中心**：电脑服务端后台“AI 配置”——接口与模型、任务路由、提示词、记忆、检索与工具、用量与日志；配置版本化/审计/回滚；仅管理员可改。
- **项目级 AI 基线**：项目维护者上线前配置的只读基线包，随版本发布；含项目级提示词、种子记忆、默认模型路由、工具/安全规则、上线评测用例；无账号客户端可加载；实例覆盖仅白名单项；教学原则可后期版本化修改。
- **记忆层**：`MemoryProvider` 抽象（add/search/update/delete/list/clear）；默认 `SqliteMemoryStore`（SQLite + FTS5）；Mem0 OSS 库模式与 LangMem functional 为可选 extras；Mem0 server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等为 V4 远期评估，不默认引入。
- **层级**：项目级基线 → 实例级 AI 配置（管理员）→ 用户级（本地 API/个人记忆/偏好）；安全红线不可覆盖；项目级更新不覆盖实例/用户覆盖。
- **契约**：[shared/contracts-ai-v3.md](../../shared/contracts-ai-v3.md)（AI 契约草案）。

## 4. 数据与安全边界

- 用户素材（试卷/笔记）仅本地保存，不入库、不上传第三方云；AI 调用只走用户配置的本地/局域网/云端 API；不预置 provider；云端接口首次/切换时提示出网；只发送必要上下文。
- 本地 API 密钥存设备加密凭据（Windows 凭据管理器/Android Keystore），不写日志、不入库、不自动上传服务端；服务端 AI 配置密钥不下发客户端。
- AI 修改默认仅本地；只提供手动批量上传，无自动上传；上传仅进个人库，可撤回。
- 主库数据包必须校验官方签名/哈希；自建服务端分享包无官方签名，按自建来源标记；完整备份包加密且不用于公开分享。
- 用户上传或自行搜集的未授权扫描件可用于个人学习（本地/个人库），不进入公开仓库、公开网页与公开构建，不对外分发；也不得进入分享包、总库或主库。
- 客户端 Agent 采用显式授权、一次性配对码、独立凭证（可轮换/吊销）、能力逐项开关、任务白名单、HTTPS、审计；禁止任意命令/远程桌面/静默读文件/绕过系统权限。
- 服务端 AI 配置：仅管理员；API Key 加密/环境变量引用、掩码、不回显、不下发客户端、不写日志；配置导出不含密钥；提示词发布版本不可改，只能新建/回滚。
- AI 记忆：默认用户确认后写入；可编辑/删除/清空/导出；删除同步索引；按账号隔离；管理员默认不读他人原文，运维需授权+审计；敏感信息（姓名/学校/密钥/原图）不记；本地记忆不上传。
- 项目级 AI 基线：安全红线不可覆盖；种子记忆只读；实例/用户覆盖不回写项目级；上线前评测门禁；教学原则通过新基线版本修改并保留评测/回滚记录。
- 项目主页、README、规范、发布物保留“与原神、米哈游及其关联公司无关”的声明；不使用官方素材。
- 默认只在 GitHub 发布完整源码与构建，不上应用商城；网页通过 GitHub Pages 发布；发布前做隐私/敏感信息扫描。

## 5. 当前阶段（2026-12-24 基线 → 2026-12-31 第一周收口）

- **V3 规划定稿 + AI 配置/记忆补充（2026-12-24）**：需求 v1.5、设计方案 v0.5、路线图 v1.4、架构总览 v0.6、技术路线图 v1.2、V3/AI 契约草案、ADR-0001～0009、规范、README/AGENTS/CHANGELOG 已同步；介绍网页保持 v0.3（本轮不改网页）。
- **2026-12-25 正式开工**：S1 内容底座启动，首日/首周任务见 [开工计划](../plans/PLAN-20261225-正式开工.md)；S1 只落 AI 配置/提示词/记忆/项目级基线表骨架与契约；本体代码（`server/`、`android/`、`desktop/`、`firmware/`）截至 2026-12-24 仍为占位 README。
- 一阶段样板：物理人教版选必一（学校跳过必修三，教学路径可配置）；2026-12-29 数学平面向量移出一阶段样板；**2026-12-30 S2 样板再缩为物理选必一第一、二章（264 题；第三、四章、疑难破、增分测评卷移出 S2，以后另立任务；见 [TASK-S2-01](../plans/TASK-S2-01.md) 与 [规范 08](../standards/08-content-processing-format.md)）**。
- 反代模块独立私有仓库，不随本体发布；打印机硬件 2027-01-25 后开工。

### 5.1 第一周收口（2026-12-31）

S1 第一周（2026-12-25～2026-12-31）D1～D7 全部 done，已推送 `origin main`：`0a5b030`（`feat(server): S1 第一周开工——服务端骨架、契约、数据库迁移与五组业务 API`），最新提交 `dd1580e`（`docs: 记录 S1 第一周推送结果`）。全量 `pytest server/tests -q` → **2533 passed**；`ruff check`、`ruff format --check`（43 files）、`tools/check_env.py`（通过 12 / 警告 1 / 失败 0）与文档检查通过。进度以 [STATUS](../plans/STATUS.md) 与 [第一周周报](../plans/WEEK1-REPORT-20261231.md) 为准。

**第一周完成内容（D1～D7）**

| 日期 | 任务卡 | 完成内容 |
| --- | --- | --- |
| 12-25 D1 | [TASK-S1-D1](../plans/TASK-S1-D1.md) | 服务端包骨架（`paimon-notes-server 0.1.0`，源码包 `app`，editable 安装进 `.venv`）；FastAPI 应用工厂 `create_app()`、`GET /api/v1/health`、`GET /api/v1/capabilities`（默认 `self_hosted`/`upstream_publish=false`/`features=[]`）、统一错误格式 `{"error":{"code","message","details"}}`；SQLite WAL 连接与迁移工具（`connect`/`apply_migrations`/`rollback_last`，`0001_init`）；12 个 JSON Schema + OpenAPI 3.1 骨架；冒烟测试 |
| 12-26 D2 | [TASK-S1-D2](../plans/TASK-S1-D2.md) | 迁移 `0002_business_core`（业务 10 表 + 22 索引）与 `0003_ai_skeleton`（AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引）；共 25 张表（含影子表） |
| 12-27 D3 | [TASK-S1-D3](../plans/TASK-S1-D3.md) | 出处簿 `/sources*` 6 个 HTTP 操作；`usage_scope=global` 仅 `level in (A,B)` 且 `source_type not in (user_upload, web)` 且 `status in (approved, approved_with_changes)`；PATCH 许可校验在 `update_source_checked` 单 `BEGIN IMMEDIATE` 事务内重读最新行、合并、校验、更新 |
| 12-28 D4 | [TASK-S1-D4](../plans/TASK-S1-D4.md) | 知识库 `/knowledge-nodes*` 5 + `/knowledge-edges*` 5 个 HTTP 操作；父子层级、环检测、删除保护、级联删边；`prerequisite` 语义 from 是 to 的前置；教学路径 `normal`/`skip`/`pending` 标记与物理样例 |
| 12-29 D5 | [TASK-S1-D5](../plans/TASK-S1-D5.md) | 题库 `/questions*` 5 个 HTTP 操作；SHA-256 内容哈希去重（重复 409 `QUESTION_DUPLICATE`，details `existing_id`）；变式父题/自引用/多级环/删除保护；AI 信息字段；严格子模型口径（显式提供子对象时 required 子字段齐全，缺一 422） |
| 12-30 D6 | [TASK-S1-D6](../plans/TASK-S1-D6.md) | 把关台 `/reviews/*` 7 个 HTTP 操作：`draft`/`rejected`/`archived` → `pending_review`（submit），`pending_review` → `approved`/`approved_with_changes`/`rejected`（decide，仅 admin、自审 403），`approved`/`approved_with_changes` → `archived`（archive），`pending_review` → `draft`（withdraw）；每次成功流转写 `audit_logs`；轻量身份 `X-Actor-Id` 查 `users` 表（第二周换 Bearer 会话）；`source` 的整数审核版本号由 `audit_logs.target_version` 链维护（`sources.version` 是 TEXT 版次字符串） |
| 12-31 D7 | [TASK-S1-D7](../plans/TASK-S1-D7.md) | 任务队列 `/jobs*` 5 个 HTTP 操作 + `app/worker.py`（asyncio `JobWorker`：原子认领、成功 done 清 `error`、失败指数退避、`max_attempts` → failed、未知 type 失败、running 中取消保持 cancelled、并发认领恰一、`run_forever`、默认 `noop` handler）；周验收测试 10 条与周报 |

合计 **35 个 HTTP 操作**（health/capabilities 2、sources 6、knowledge 10、questions 5、reviews 7、jobs 5）；`jobs` 表 15 列无 `available_at`，退避在 worker 内 `await sleep(backoff_base_s * 2**(attempt-1))`，S1 不保证 exactly-once、不接真实 AI/OCR。

**组件实现状态（2026-12-31）**

| 组件 | 状态 | 说明 |
| --- | --- | --- |
| 服务端骨架与能力协商 | 已实现 | `server/` 可安装、可启动、可测试；`create_app()`、health、capabilities、统一错误格式 |
| SQLite WAL 与迁移 | 已实现 | `0001_init`、`0002_business_core`、`0003_ai_skeleton`，25 张表（含影子表），迁移可回滚 |
| 契约（`shared/`） | 骨架 | 12 个 JSON Schema（基础 7 + AI 5）已落 `shared/schemas/`；静态 `shared/openapi/q1-server-v1.yaml` 仅 health/capabilities，业务路由未补静态 yaml（FastAPI 自动 `/openapi.json` 已含 35 个 HTTP 操作） |
| 出处簿、知识库、题库、把关台、任务队列 API | 已实现（S1 范围） | 五组业务 API 与 `JobWorker` 已落地；身份为 `X-Actor-Id` 轻量头，第二周换 Bearer 会话；任务队列默认 `noop` handler，无真实 AI/OCR |
| 账户/会话骨架 | 未实现 | `users`/`sessions` 表已建；本地开发用户、密码哈希、Bearer 会话与收紧各实体 PATCH `status` 待第二周 |
| 录入管线、手动录入与编辑接口、教学路径配置 API、样板数据导入模板 | 未实现 | 第二周（2027-01-01～01-07）；教学路径目前只有节点标记字段与筛选 |
| 备份/恢复演练、P1 评测脚本/黄金样例、契约测试补齐（静态 OpenAPI 补全 5 组业务路由与统一 422 `ErrorResponse`） | 未实现 | 第三周（2027-01-08～01-13） |
| AI 配置/提示词/记忆/项目级基线 | 仅契约与表骨架 | 5 个 AI Schema（`ai_provider_config`、`model_route`、`prompt_template`、`memory_item`、`ai_baseline_package`）+ 8 表（`ai_providers`、`ai_model_routes`、`prompt_templates`、`prompt_versions`、`memories`、`memory_settings`、`ai_baselines`、`ai_usage_logs`）+ `memories_fts` FTS5 trigram；无完整后台/API/自动提取，未装 Mem0/LangMem；S3 起实现基础能力 |
| Android `android/`、Windows 控制中心 `desktop/`、固件 `firmware/` | 未实现 | 仍为占位 README；UI 须先过效果图审批 |
| 介绍网页（`website/`、`index.html`） | 网页未改（第一周） | 保持 v0.3 文案（星空 UI 沿用 v0.1）；S1 第一周未改网页；2026-12-28 第二周收口后按用户指示同步为 **v0.4 文案**（只改文字节点，星空 UI/CSS/SVG/布局沿用 v0.1，未重拍效果图），`website/index.html` 与根 `index.html` 同步 |
| 主库数据包、自建服务端导出导入、共享、问派蒙、客户端 Agent、打印机控制 | 未实现 | V3 各阶段（V3.1～V3.4）；打印机硬件 2027-01-25 后 |

**遗留问题（S1 第一周登记，不阻塞收口；详见周报第 6 节与各任务卡第 2/3 节）**

- `prompt_versions` 发布版本只读保护未实现（S3 前必须补）；可选表 `tool_policies`/`ai_settings` 未建；`seed_memories` 6 类与 `memories.type` 7 类映射待 S3 前明确；`ai_baselines.signature` 默认 `REPLACE_ME`，发布/加载流程须拒绝占位符。
- 基础层：懒迁移/首次并发 WAL 竞争（`deps.get_db` 懒迁移无进程锁、`connect()` WAL PRAGMA 无重试）；外部 SQL 直插坏行经 API 读回 500（统一格式、无泄露，API 创建不会产生）；环/变式链深度上限 1000 的边界；测试中 `sleep(0.02)` 后严格 `updated_at >` 断言潜在 flaky。
- 身份与状态：既有 `sources`/`knowledge_nodes`/`questions` PATCH 仍可直改 `status` 且不写审计，第二周账户/会话骨架落地时收紧；`X-Actor-Id` 为轻量明文头；`jobs.error` 脱敏有已知边界；`jobs` 无 `available_at`/租约/心跳，不保证 exactly-once。

### 5.2 第二、三周收口（2026-12-29）

- **第二周（W2-01，2026-12-27～28 提前完成）**：账户/会话（scrypt + Bearer，4 路由）；把关台 4 写路由换 Bearer、sources/knowledge_nodes/questions PATCH 收紧 `status`；录入管线（内容寻址资产 + 批次/页面/条目 + 可插拔 MockRecognizer + 校对/打标 + 提交审核，14 路由）；教学路径配置（6 路由 + 物理/数学样板）；导入模板（JSON 纯文本 + 题目图像）与通用导入器（`--rehash`）；迁移 `0004_week2_pipeline` 6 表（共 31 表）；全量 2813 passed；真实物理选必一第一、二章 264 题 + 5 图导入本地个人库（仅本地、gitignore）。
- **第三周（W3-01，2026-12-29 提前完成）**：备份/恢复（`app/backup.py` + `tools/backup_restore.py`，`q1-backup-v1`；真实库只读演练通过，恢复库 264/141/139/645/264/5/5 + 5 blob 一致）；静态 OpenAPI 41 paths / 59 operations / 102 schemas + 1 response（NotFound） + 55 个 422 统一 `ErrorResponse`（`tools/gen_openapi.py --check` 幂等）；`manifest.schema.json` 纳入契约测试；`contracts-v3.md` 顶部实现状态注记；P1 评测骨架（`tools/eval_p1.py` + `shared/samples/eval-p1/`）；`S1-ACCEPTANCE-REPORT.md`、`S2-PREP.md`；全量 2894 passed。
- **UI 概念稿**：`docs/design/ui-concepts/` 5 版（A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对；每版 concept.md + prototype.html + preview.png + 共用 design-tokens.md），由 minimax-m4 子代理产出，保留为历史参考；**UI 总体方案（`docs/design/ui-overall/`：README、screens.md、handoff.md、index.html、design-system.css、prototype-mobile/desktop.html、preview-overall/mobile/desktop.png）于 2026-12-30 23:26 经用户审核通过**；生产界面按批准方案与规范 07 逐批出效果图审批后实现。
- **组件实现状态（2026-12-29）**：账户/会话骨架、录入管线/手动录入/编辑、教学路径配置、导入模板、备份/恢复、P1 评测骨架、静态 OpenAPI 均已实现（S1 范围）；`android/`、`desktop/`、`firmware/` 仍占位 README（S3 起）；V3 数据包/导出导入/无账号本地/Agent/打印任务未实现；AI 配置/提示词/记忆/基线仅表骨架（S3 起）。详见 [S1 验收报告](../plans/S1-ACCEPTANCE-REPORT.md)。

**第一周下一步（历史）**：第二周（2027-01-01～2027-01-07）：录入管线（上传/拍照→内容寻址→可插拔识别/mock→校对→打标→提交审核）、手动录入与编辑接口、教学路径配置 API 与样板（数学平面向量、物理选必一；物理必修三跳过）、样板数据导入模板、账户/会话骨架（本地开发用户、密码哈希、Bearer 会话；收紧各实体 PATCH `status`、替换 `X-Actor-Id`）、周末全链路验收。第三周（2027-01-08～01-13）：备份/恢复演练、P1 评测脚本/黄金样例骨架、契约测试补齐、S1 验收演练与验收报告、S2 准备清单。
