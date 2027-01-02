# V4 扩展计划（第三版，已拍板）：记忆后端 + 服务端 Agent 控制 + 页面重整 + 知识库/题库（物理选必一第一、二章）

- 状态：**已确认（用户 2027-01-02 10:40 拍板），开工**；任务卡 [TASK-V4-01](TASK-V4-01.md)
- 日期：2027-01-02（第三版：在第二版基础上写入拍板结论；第二版按用户 10:40 澄清重列，替代第一版）
- 用户指示（2027-01-02 10:25）：「先提交并发新的小版本，然后准备开始 v4 扩展，但任务目标要改一下，现在电脑的知识体系很混乱，题库功能不完善，要补充完善现有知识库，把课标内容作为知识点，先列计划」
- 用户澄清（2027-01-02 10:40，本版依据）：「记忆后端仍然是目标，还有服务端根本没有agent控制，整个页面都很混乱，有很多预制样板内容。v4的目标就是补齐这些缺点。知识库内容还是以物理选修一的一二章为主，重列计划」
- 用户拍板（2027-01-02 10:40，第三版依据）：「记忆按你建议，agent直接做全能力，回响等都要作为真实页面，导航按逻辑顺序重组。把演示包单独打包，用户可导入。题库按你的来，完善就行。版本号直接v2」
- 第一版（已作废）的问题：把原 V4 的「记忆大后端」移出了 V4；把知识库范围扩到数学 + 物理全 6 模块；没列服务端 Agent 控制与页面/预制样板内容清理。本版全部纠正。
- 关联：[STATUS](STATUS.md)、[START-HERE](START-HERE.md)、[需求 v1.5](../product/requirements-v1.5.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)（§12.7 问派蒙 Agent、§12.8 客户端 Agent 完整规划、§13.4 AI 记忆、§13.5 轻量依赖分层）、[路线图 v1.4](../product/roadmap-v1.4.md)、[课标研究（公开版）](../product/research-kebiao-53-v1.1.md)、[规范 08](../standards/08-content-processing-format.md)、[服务端说明](../../server/README.md)

## 0. V4 目标（四条主线）

| # | 主线 | 一句话 |
| --- | --- | --- |
| 1 | **记忆后端**（原 V4 远期目标保留） | 在内置 MemoryStore（SQLite+FTS5）之上补向量检索/embedding、自动提取与确认、`MemoryProvider` 统一接口与可选大后端（Mem0 server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等）的接入、切换与回滚 |
| 2 | **服务端 Agent 控制 + 客户端代理全能力**（新增） | 服务端目前没有任何 Agent 控制面（0 表、0 路由）；按设计 §12.8 落地设备代理（客户端 Agent）的配对、注册、凭证、心跳、能力授权、任务白名单与状态机、管理后台与审计；**桌面 + 手机客户端代理直接做全能力**（打印、题库同步、导入导出、备份辅助、诊断/通知、拍照/扫描上传等，见 §3.2） |
| 3 | **页面重整 + 去预制样板内容**（新增） | 桌面/手机页面全部改为真实数据驱动；删掉离线回退的硬编码演示数据、导航里的占位页与硬编码徽标；**回响、我的行囊等全部做真实页面**（服务端补齐 achievements 等接口）；导航按逻辑顺序重组；**演示包单独打包、用户可导入**（便携包不再默认内置演示库/自动登录） |
| 4 | **知识库（课标内容作为知识点）+ 题库完善**（范围锁定物理选必一第一、二章） | 物理课标「选择性必修 1」主题 1.1 动量与动量守恒定律、1.2 机械振动与机械波（9 条内容要求）作为知识点主干；现有 156 节点重挂、去重、补课标依据；264 题的检索/挂接/批量/统计等题库功能补齐 |

## 1. 现状事实（2027-01-02 实测）

### 1.1 记忆后端

- **已有**：内置 MemoryStore（`memories` 表 + FTS5 trigram 中文子串检索，迁移 0003；`server/app/repositories/s3_ai.py` 第 4 节）；HTTP：`GET/POST /api/v1/me/memories`、`/me/memories/search`、`/me/memories/clear`、`/me/memories/export`、`GET/PATCH/DELETE /me/memories/{id}`、`POST /me/memories/{id}/confirm`；管理员 `GET/PUT /admin/ai/memory/settings`、`GET /admin/ai/memory/stats`；`memory_confirmations`（迁移 0007）；项目级种子记忆只读。
- **缺口**：`memories.embedding` 列存在，但全仓 `embedding`/`vector` 代码引用 **0 处** → 无 embedding provider、无向量检索；无自动提取（对话/批改后提取候选）；无 Mem0/LangMem 适配器（设计 §13.5 的 extras 未实现）；无大后端接入（Mem0 self-hosted server/Postgres+pgvector、Graphiti+Neo4j/FalkorDB、Letta、Memobase 全是 0 代码）；无 `MemoryProvider` 统一接口抽象；无后端切换/迁移/回滚。

### 1.2 服务端 Agent 控制

- **实测**：`server/app` 全部 `.py` 里 `agent` 只命中 **1 处**——`s3_ai/executor.py:332 "User-Agent": f"q1-server/{__version__}"`；**没有** agent 表、agent 路由、配对码、凭证、心跳、能力授权、任务派发、管理后台。
- 现有的 `jobs`（D-15 任务队列）是服务端内部 JobWorker（noop / ingest.recognize / print.render / grading.finalize），**不是设备代理**。
- 设计依据：[设计方案 v0.5](../product/design-proposal-v0.5.md) §12.7（两类 Agent：问派蒙对话型 vs 客户端设备代理；共用工具白名单/授权/确认/审计框架，管理入口分开）、§12.8（客户端 Agent 完整规划：部署形态、配对注册凭证、心跳状态、能力授权、任务白名单与状态机、管理后台、安全边界）。

### 1.3 页面与预制样板内容

- **桌面导航**：4 组 **20 项**（学习 5：知识星图、万卷库、卷轴工坊、电脑端笔记页、批阅台；个人 3：回响、我的行囊、问派蒙；数据处理 5：数据上传/导入、录入校对工位、把关台、出处簿、教学路径配置；后台 7：控制中心、知识库管理、题库管理、账户与角色、任务队列、备份与恢复、设置）。其中 **`Echo`「回响（占位）」、`Bag`「我的行囊（占位）」2 个占位页**；导航 **9 个硬编码 badge 数字**（18/6/1/2/4/3/3/12/1）。
- **硬编码演示数据**：`desktop/src/ui/demo.rs` **836 行**、`desktop/src/ui/demo_p12.rs` **1079 行**（sources / teaching_paths / knowledge_nodes / questions / question_types / jobs / backups / sheets / accounts / exam 等整套预制数据）、`clients/crates/q1-app/src/demo.rs` **797 行**；`desktop/src/ui/state.rs` 9235 行里 **251 处** demo/演示/占位 引用，`clients/crates/q1-app/src/state.rs` 6940 行里 **381 处**。
- **离线回退**：桌面「离线时页面保持演示数据」；手机「离线时页面用演示数据」；问派蒙未配置接口时「沿用演示态」。
- **便携包**：内置 `demo-data/q1.db`（856,064 B：16 题 / 13 节点 / 2 演示账号）并自动登录 `demo_member`；演示库（13 节点/16 题）与真实库（156 节点/264 题）是两套数据。
- 其它样板残留：D-14 演示账号 `ACCOUNTS` 常量、D-16 drill「概念扩展」、D-17 四阶矩阵硬编码 `MATRIX`/`MATRIX_STAGES`、D-18 `EXAM_DEMO_DRAFT`/`exam_demo_state` 等。

### 1.4 知识库与题库（物理选必一第一、二章）

**知识库（本地库 `server/data/q1.db`，只读查询）**

| 项 | 实测 |
| --- | --- |
| 节点总数 | **156**（`knowledge_point` 90、`method` 57、`experiment` 7、`chapter` 2；`theme` 0、`question_type_anchor` 0） |
| 根节点 | **17 个**：15 个 5·3 锚点知识节点（必修一/二 + 初中浮力）+ 2 个教材章（`kn-phy-xb1-ch1` 第一章 动量守恒定律、`kn-phy-xb1-ch2` 第二章 机械振动） |
| 层级 | 两个章各挂 70 / 69 个子节点；**没有**「学科 → 课程类型 → 模块 → 主题」主干 |
| 边 | **224**：`contains` 139、`prerequisite` 85 |
| 课标依据 | `curriculum_basis` 非空 **0 / 156**；`textbook_mapping` 非空 **0 / 156**；`supplementary_mapping` 非空 141（全指向 5·3 选必一） |
| 重名 | 3 对：动量守恒定律、人船模型、受迫振动与共振（各 2 个节点） |
| 未被任何题目引用 | 17 个节点（15 个锚点 + 2 个章节点） |
| 题目 → 知识点引用 | 139 个节点被引用，**0 悬空** |

**题库**

| 项 | 实测 |
| --- | --- |
| 题目总数 | **264**（物理，全部 `approved`；第一章 157、第二章 107） |
| 作答形式 | choice 195、experiment 19、fill_blank 2、solution 48 |
| 难度 | basic 61、medium 151、gaokao_final 42、extension 10 |
| 挂题型卡 | **75 / 264（28%）**；189 题 `question_types` 为空；16 张题型卡都有题目引用 |
| 思考方式 | `thinking_methods` 有 **263 种不同值**（几乎每题一段自由文本），无受控词表 |
| 素养 | 只有 2 种不同值 |
| 题干含「图」 | 228 / 264；`original_image_refs` 非空仅 **2 / 264** → 题图基本缺失 |
| 解析/答案/内联 rubric | 全部 264 题非空；`analysis` 含 LaTeX 256、`stem` 含 LaTeX 249 |
| 列表接口 | `GET /api/v1/questions` 仅支持 subject / question_form / difficulty / status / ownership / knowledge_point（精确 id）/ content_hash / parent_id / variation_type + 游标分页；**无关键词搜索、无按题型卡/思考方式/素养/来源过滤、无排序** |
| 批量与统计 | 无 HTTP 批量导入/导出/批量编辑（桌面 D-12「导入题目」置灰，提示用本机命令行）；无统计接口；无题目版本历史 |

**课标原文（本地只读，`docs/research/sources/kebiao-2020-clean/`，整个目录 gitignore）**

- 21 科 PDF（2017 年版 2020 年修订）+ 已提取 txt：物理（98 页、约 6.0 万字符，质量较好）、数学（188 页，全角 + 词间空格，质量差——**本版不用数学**）。
- 物理课标「选择性必修 1」模块三个主题：**1.1 动量与动量守恒定律**（内容要求 **1.1.1～1.1.3** 共 3 条，例 1～3，活动建议 2 条）；**1.2 机械振动与机械波**（内容要求 **1.2.1～1.2.6** 共 6 条，例 1～4，活动建议 3 条）；1.3 光及其应用（**不在本版范围**）。模块级还有「选择性必修 1 的教学提示」「选择性必修 1 的学业要求」。
- **第一、二章 = 1.1 + 1.2，共 9 条内容要求**；现有 156 个节点与 264 道题全部落在这两个主题里。

## 2. 范围与边界

- **在范围内**：记忆后端；服务端 Agent 控制；桌面/手机页面重整与去预制样板内容；物理选必一第一、二章对应的课标条目（1.1、1.2 共 9 条）与知识树重构；264 题的题库功能完善。
- **不在范围内**：数学及其它学科、物理其它册次（含 1.3 光及其应用）、真实 OCR、打印机硬件、新题库内容、跨教材版本映射。
- **边界**：课标原文只进本地库，公开仓库/公开构建只放条目编号 + 自建摘要 + 来源链接；演示数据只保留为测试夹具，不进生产 UI 与便携包默认展示；记忆大后端为可选件，核心安装零重依赖（设计 §13.5）。

## 3. 目标设计

### 3.1 记忆后端

1. **`MemoryProvider` 统一接口**（设计 §13.5：`add`、`search`、`update`、`delete`、`list`、`clear`）：抽象出接口层，内置 SQLite 为默认实现（保留现有 API 行为与数据）。
2. **向量检索**：新增 embedding provider（复用服务端 AI provider 的 embedding 任务路由）；`memories.embedding` 列落地为向量存储（小规模 SQLite 存 JSON 向量 + 余弦相似度；规模上来再换大后端）；FTS5 关键词 + 向量混合检索，top_k / token 预算，按账号隔离。
3. **自动提取与确认**：对话/批改后提取候选记忆（类型：preference / goal / learning_state / weak_point / fact / session_summary / interaction_pref）→ 去重/合并 → 标注来源/时间/置信度 → `memory_confirmations` 待确认 → 用户确认后写入；可关自动提取；删除/清空同步移除索引。
4. **可选大后端**（按用户拍板选型）：Mem0 self-hosted server + Postgres/pgvector、Graphiti（Zep）+ Neo4j/FalkorDB、Letta、Memobase 等，做成 `MemoryProvider` 的适配器；核心安装不默认引入；`/admin/ai/memory/settings` 增加后端选择、embedding 路由、自动提取策略；健康统计。
5. **切换/迁移/回滚**：导出/导入/迁移脚本（SQLite → 大后端、大后端 → SQLite）；回滚演练；测试覆盖。

### 3.2 服务端 Agent 控制（设计 §12.8 落地）

1. **数据模型（迁移）**：
   - `agents`：`agent_id`、名称、平台（windows / android / gateway / simulator）、客户端/Agent 版本、归属账号、能力清单（JSON）、在线状态、最后心跳、注册时间；
   - `agent_pairing_codes`：一次性配对码、短有效期、绑定账号；
   - `agent_credentials`：短期访问令牌 + 可轮换刷新令牌（或设备密钥对），可吊销、可轮换、可踢下线；
   - `agent_authorizations`：每项能力（`print.a4`、`print.thermal`、`scan.camera`、`files.import`、`files.export`、`storage.local`、`render.pdf`、`render.bitmap`、`sync.library`、`backup.assist`、`notify`、`diagnose`）逐项开关 + 属性；
   - `agent_tasks`：`task_id`、类型、目标（指定 Agent / 按能力路由 / 广播）、优先级、超时、重试策略、幂等键、进度、结果、错误码、状态、创建人、时间；
   - `agent_task_events`：状态迁移与审计留痕。
2. **状态机**：`queued → assigned → running → succeeded / failed / cancelled / expired`；交互任务优先；同一 Agent 打印任务串行、其它可并发；离线 Agent 可设稍后执行/过期/仅在线派发；取消/超时/重试；幂等键保证不重复打印；重连补报未确认任务与离线结果。错误码沿用设计：`PRINTER_OFFLINE`、`PAPER_OUT`、`PRINT_FAILED`、`FILE_TOO_LARGE`、`PERMISSION_DENIED`、`UNSUPPORTED`、`TIMEOUT`、`CANCELLED`。
3. **API（建议路径）**：`POST /api/v1/agents/pairing-codes`、`POST /api/v1/agents/register`、`POST /api/v1/agents/heartbeat`、`GET /api/v1/agents`、`GET /api/v1/agents/{id}`、`PATCH /api/v1/agents/{id}`（重命名）、`POST /api/v1/agents/{id}/rotate`、`POST /api/v1/agents/{id}/revoke`、`POST /api/v1/agents/{id}/unbind`、`POST /api/v1/agents/{id}/diagnose`、`GET/POST /api/v1/agents/tasks`、`POST /api/v1/agents/tasks/{id}/cancel|retry`、`GET /api/v1/agents/tasks/{id}`；长连接 WebSocket 为主、HTTPS 轮询兜底；权限：admin 管本实例全部 Agent，普通成员管自己账号绑定的设备与自己的任务。
4. **安全边界**：只按已授权能力派发；凭证与用户会话分离、最小权限、可轮换可吊销、HTTPS；只访问授权目录/相册；禁止远程桌面、任意 shell/命令、静默读任意文件、后台偷拍录音、改系统设置；Agent 不参与主库推送、不提供 AI 修改自动上传；全程审计。
5. **客户端**：桌面端新增「Agent 管理」页（设备列表：名称/平台/版本/归属/在线/最后心跳/能力标签/当前任务；设备详情：能力与授权、最近任务、日志摘要、令牌状态；操作：重命名、解绑、吊销、轮换、踢下线、诊断；任务中心：筛选、队列、进度、失败原因、重试/取消）；客户端本地代理（随应用启动/托盘常驻：注册、心跳、按授权执行白名单任务——打印、题库同步、导入导出、备份辅助、诊断/通知）；手机端代理（前台服务/WorkManager）可同期最小心跳或后置。

### 3.3 页面重整 + 去预制样板内容

**原则**：页面只显示真实数据（服务端/本地库）；未连接 = 空态 + 连接引导；演示数据只存在于测试夹具，不进生产代码。

1. **删预制数据**：`desktop/src/ui/demo.rs`、`demo_p12.rs`、`clients/crates/q1-app/src/demo.rs` 的生产引用全部移除（需要的转 `#[cfg(test)]` 夹具）；清理 `state.rs` 中 demo 字段、演示态回退分支（桌面 251 处、手机 381 处引用逐项处置）。
2. **导航重组**：4 组 20 项按真实功能重排（建议：学习 = 知识星图 / 万卷库 / 卷轴工坊 / 批阅台；个人 = 问派蒙 / 回响 / 我的行囊 / 笔记；数据 = 数据上传 / 录入校对 / 把关台 / 出处簿 / 教学路径 / Agent 管理；后台 = 控制中心 / 知识库管理 / 题库管理 / 账户与角色 / 任务队列 / 备份与恢复 / 设置）；**去掉 9 个硬编码 badge**（改真实计数或去掉）；页面命名统一（「电脑端笔记页」→「笔记」）。
3. **占位页**：`Echo`（回响）、`Bag`（我的行囊）两个占位页——按用户拍板：下线（不进导航）或本轮做成真实页（真实数据来自服务端回响/行囊接口；若服务端无接口则本轮不做，不进导航）。
4. **便携包**：不再默认打包 `demo-data/q1.db`、不再自动登录 `demo_member`；首次启动为真实空库 + 连接/注册引导；演示库只做测试夹具。
5. **逐页走查**：D-01～D-18、M-01～M-18 的布局、间距、文案、空态/错误态统一整理；清除残留样板文案（「演示态」「概念扩展」「验收开关」等）；D-14 演示账号 `ACCOUNTS`、D-16 drill 概念扩展、D-17 硬编码矩阵、D-18 `EXAM_DEMO_DRAFT` 等改为真实数据或移除。
6. **验收**：生产代码（非测试）中 demo/演示/占位 引用 **0**；导航无占位页、无硬编码 badge；离线空态可见；便携包无演示库/自动登录；双端截图走查。

### 3.4 知识库（课标内容作为知识点，物理选必一第一、二章）

1. **课标条目解析（只做 1.1、1.2）**：从物理课标 txt 切出「选择性必修 1」模块的 1.1、1.2 两个主题：**9 条内容要求**（1.1.1～1.1.3、1.2.1～1.2.6）、例 1～4、活动建议、模块教学提示与学业要求；去页眉页脚（「普通高中物理课程标准（2017 年版 2020 年修订）」、页码）、跨页断行合并；输出本地 `.cache/kebiao/curriculum-physics-xb1.jsonl`（含原文）与公开 `shared/samples/kebiao/`（只放条目编号 + 自建摘要 + 来源链接）。
2. **数据模型（迁移 0011）**：`curriculum_items`（id、subject、stage、course_type=selective_required、module=选择性必修第一册、theme、code、text、examples、activity_suggestions、teaching_hint、academic_requirement、page、source_id、status、version）；`curriculum_documents`（学科、标题、版本、sha256、parser_version、stats）；`knowledge_nodes.node_type` 新增 `subject`、`module`、`curriculum_item`（`theme` 复用为课标主题），SQLite CHECK 变更重建表。
3. **知识树重构**（输出变更清单，用户审核后 apply）：新建学科/模块/主题/课标条目节点（物理 → 选择性必修第一册 → 1.1 / 1.2 → 9 条）；现有 **156 节点**保留 id 重挂：`kn-phy-xb1-ch1` 的 70 个子节点 → 1.1 三条条目下，`kn-phy-xb1-ch2` 的 69 个子节点 → 1.2 六条条目下；17 个根节点（15 个锚点 + 初中浮力 + 2 个章节点）归位或改类型；3 对重名合并（保留被题目引用的 id，另一 id 并入 `aliases`）；`knowledge_point` 中的模型/题型归到 `method`/`question_type_anchor`；补 `curriculum_basis`（课标条目 id + 摘要）、`textbook_mapping`、`literacy_tags`；题目引用 0 断链。
4. **题库完善**（详见 §3.5）。

### 3.5 题库功能完善（Q1～Q10）

| 编号 | 功能 | 现状 → 目标 |
| --- | --- | --- |
| Q1 | 关键词全文搜索 | 无 → FTS5（stem / analysis / options / answer），`GET /questions?q=` |
| Q2 | 按课标条目 / 题型卡 / 思考方式 / 素养 / 来源筛选 | 无 → 查询参数 + 课标条目含下级聚合 |
| Q3 | 排序与随机抽题 | 无 → `sort=`、`random` 抽样 |
| Q4 | 批量导入 / 导出 / 批量编辑 | 无 HTTP → 接口 + 复用 `tools/content_pack` 校验器；桌面「导入题目」可用 |
| Q5 | 题目版本历史 | 无 → `question_versions`（PATCH/DELETE/批量操作 diff、操作人、时间） |
| Q6 | 统计 | 无 → `GET /questions/stats`（按课标条目/难度/题型/覆盖率） |
| Q7 | 挂接与字段治理 | 题型卡 28% → ≥90%；`thinking_methods` 263 种自由文本 → 受控词表（约 20 个值）；素养 2 种 → 四素养完整 |
| Q8 | 题图补全 | 228 题含图仅 2 题有 `original_image_refs` → 逐题补全或注明缺失 |
| Q9 | 一键组卷 | 选题单手动加题 → 按课标条目/题型卡/难度抽题成卷 |
| Q10 | 客户端呈现 | D-12 搜索/筛选/导入/统计；D-02 课标视图与树层级展开；手机端同步 |

## 4. 分阶段计划（V4-0 ～ V4-6）

| 阶段 | 内容 | 产出 | 验收 | 估时 |
| --- | --- | --- | --- | --- |
| **V4-0** | 本计划确认；建任务卡 `TASK-V4-01` | 本文档 + 任务卡 | 用户拍板 §7 | 本轮 |
| **V4-1 服务端 Agent 控制 + 客户端代理全能力** | 迁移（agents / pairing_codes / credentials / authorizations / tasks / task_events）；配对、注册、凭证轮换/吊销、心跳、能力授权、任务派发与状态机、管理 API、审计；桌面「Agent 管理」页；**桌面 + 手机客户端代理全能力**（注册/心跳/任务执行：`print.a4`、`print.thermal`、`scan.camera`、`files.import`、`files.export`、`storage.local`、`render.pdf`、`render.bitmap`、`sync.library`、`backup.assist`、`notify`、`diagnose`；无打印硬件用模拟器）；模拟 Agent 全链路测试 | 迁移 + API + 桌面页 + 桌面/手机代理 + 测试 | 模拟 Agent 与真实客户端代理：配对→注册→授权→心跳→任务派发→回执→审计全链路；离线/重连补报；吊销立即失效；越权能力拒绝；幂等不重复；桌面/手机各至少一个真实任务链路走通 | 8～10 天 |
| **V4-2 记忆后端** | `MemoryProvider` 抽象 + 默认 SQLite 实现；embedding provider 与向量检索（FTS5 + 向量混合、top_k/token 预算）；自动提取 → 确认 → 写入；大后端适配器（按 §7 拍板选型，可选启用）；后端切换/迁移/导出/回滚；管理设置与健康统计；测试 | 代码 + 迁移 + 文档 | 默认 SQLite 全量回归全绿；启用大后端后 API 行为一致；迁移/回滚演练通过；按账号隔离；无密钥泄露 | 5～6 天 |
| **V4-3 页面重整 + 去预制样板内容 + 真实页 + 演示包** | 删桌面/手机 demo 数据生产引用与演示态回退；**回响、我的行囊等全部做真实页面**（回响接已有 `/echo` 接口；我的行囊新增服务端 achievements 表 + 接口：已解决错题/已攻克题型/点亮星点/里程碑）；导航**按逻辑顺序重组**、去硬编码 badge；**演示包单独打包（独立 zip），用户可导入**，便携包默认不内置、不自动登录；逐页布局/文案/空态走查 | 桌面/手机改动 + 服务端 achievements + 演示包 + 截图 | 生产代码（非测试）demo/演示/占位 引用 0；无占位页、无硬编码 badge；离线空态；便携包首次启动空库；演示包可导入；回响/行囊真实数据可走查 | 6～8 天 |
| **V4-4 课标条目 + 知识树重构** | 解析物理选必一 1.1/1.2（9 条 + 例/活动建议/教学提示/学业要求）；迁移 0011 + 导入器 + 只读 API（`/curriculum-items`、`/curriculum-tree`、`/curriculum/stats`）；156 节点重挂、合并 3 对重名、改类型、补课标依据；**变更清单交用户审核后 apply** | 解析器 + 迁移 + 重构脚本 + 变更清单 | 9 条条目入库；156 节点 100% 重挂；0 重名/0 悬空；`curriculum_basis` 非空 100%；题目引用 0 断链；变更清单经用户确认 | 4～5 天 |
| **V4-5 题库完善** | Q1～Q10（按 §7 优先级） | 接口 + 治理脚本 + 测试 | §5 量化指标 | 4～5 天 |
| **V4-6 双端验收 + 发布候选（v2）** | 全量回归（pytest / cargo / clippy / fmt / ruff / gen_openapi / check_links / md_check）；双端走查；验收报告；版本号 **v2**（`2.0.0`） | 验收报告 + 产物 | 全部通过 | 2 天 |

**顺序建议**：V4-1 → V4-2 → V4-3 → V4-4 → V4-5 → V4-6；可并行的子代理拆分：Agent 服务端 / 记忆后端 / 页面清理 / 课标+知识树 / 题库。按拍板调整后合计约 30～36 个工作日（单人 + 子代理并行，未含用户审核等待）。

## 5. 验收标准（量化）

- **Agent 控制**：表结构齐全；配对码一次性/过期；凭证可轮换/吊销且吊销立即失效；心跳 15–30s、60–90s 判离线；任务状态机全部转移路径有测试；幂等键不重复；审计留痕；权限（admin 全部 / 普通成员仅自己设备）；模拟 Agent 全链路测试通过。
- **记忆后端**：`MemoryProvider` 接口 + 默认 SQLite 实现回归全绿；embedding + 向量检索 + 混合检索可用；自动提取→确认→写入链路可用；导出/迁移/回滚演练通过；大后端可选启用且 API 行为一致；按账号隔离；密钥不落日志。
- **页面**：生产代码（非测试）中 demo/演示/占位 引用 0；导航无占位页、无硬编码 badge；离线空态 + 连接引导；便携包不打包演示库、不自动登录；双端截图走查。
- **知识库**：9 条课标条目（1.1.1～1.1.3、1.2.1～1.2.6）+ 例/活动建议/教学提示/学业要求入库；156 节点 100% 重挂；0 重名/0 悬空；`curriculum_basis` 非空 100%；264 题知识点引用 0 断链；变更清单经用户确认。
- **题库**：题型卡挂接 ≥90%；`thinking_methods` 受控词表 100%；搜索/筛选/排序/批量/统计/组卷接口可用；题图 228 题补全或逐题注明缺失。
- **回归**：全量 pytest 全绿、`cargo test --workspace` 全绿、clippy/fmt/ruff/`gen_openapi --check`/`check_links`/`md_check` 通过。

## 6. 风险与边界

1. **大后端部署重**：Postgres+pgvector / Neo4j / 外部服务都需要额外运行环境。按设计 §13.5：核心零重依赖，大后端为可选件；先做 `MemoryProvider` 抽象 + SQLite 向量检索，再接一个可选大后端；部署文档与回滚脚本必须齐全。
2. **Agent 控制面大**：按 §12.8 完整规划分期——V4-1 先做服务端控制面 + 桌面管理页 + 模拟 Agent 验证；真实客户端代理能力（打印/同步/文件/备份）分批；手机端代理可后置。
3. **页面清理改动面大**：`desktop/src/ui/state.rs` 9235 行、`q1-app/src/state.rs` 6940 行里大量 demo 引用；按「先删数据引用改空态 → 再重组导航 → 再逐页走查」的顺序小步改，每步跑测试。
4. **课标原文边界**：原文只进本地库；公开仓库只放编号 + 摘要 + 来源链接；1.1/1.2 共 9 条，抽检与 PDF 对照。
5. **迁移风险**：SQLite CHECK 变更需重建表；迁移前备份（`backup_restore.py`）+ 回滚演练。
6. **范围锁定**：数学、其它册次（含 1.3 光及其应用）、真实 OCR、打印机硬件都不在本版。
7. **磁盘空间**：用户 2027-01-02 追加「还要处理冗余文件，空间又要满了」→ V4 增加持续项 V4-7 冗余文件清理（规则与可重复脚本见 [TASK-V4-01](TASK-V4-01.md) §5）；本次已释放 15.2 GB（D 盘 28.8 → 44.0 GB）。

## 7. 拍板结论（用户 2027-01-02 10:40）

| # | 拍板项 | 结论 | 对计划的影响 |
| --- | --- | --- | --- |
| 1 | 记忆后端 | **按 Lead 建议**：先做 `MemoryProvider` 抽象 + 默认 SQLite 实现 + embedding provider / 向量检索 / 混合检索 / 自动提取确认；再按需接一个可选大后端（Mem0 server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等做成适配器，核心不默认引入） | V4-2 按此执行 |
| 2 | Agent 控制 | **直接做全能力**：服务端控制面 + 桌面「Agent 管理」页 + 桌面与手机客户端代理全能力（`print.a4`、`print.thermal`、`scan.camera`、`files.import`、`files.export`、`storage.local`、`render.pdf`、`render.bitmap`、`sync.library`、`backup.assist`、`notify`、`diagnose`）；打印无硬件走模拟器/模板 | V4-1 扩为全能力，估时 8～10 天；不再「分批」 |
| 3 | 占位页与导航 | **回响、我的行囊等全部做真实页面**；导航**按逻辑顺序重组**（不是简单下线占位页） | V4-3 增加服务端 achievements 表 + 接口；导航按逻辑顺序重排 |
| 4 | 便携包与演示包 | **演示包单独打包，用户可导入**；便携包默认不内置演示库、不自动登录演示账号，首次启动真实空库 + 连接/注册引导 | V4-3 增加「演示包单独 zip + 导入入口」；`tools/release/build_preview.py` 与 `tools/demo_data/build_demo_db.py` 调整 |
| 5 | 题库优先级 | **按 Lead 建议**：Q1/Q2 搜索筛选 + Q7 挂接治理 → Q4 批量导入导出 → Q6 统计 → Q8 题图 → Q9 组卷 → Q5 版本历史 → Q3 排序/随机 → Q10 客户端；完善即可 | V4-5 按此顺序 |
| 6 | 版本号 | **直接 v2**（发布版本 `v2` / `2.0.0`） | V4-6 验收与产物版本号用 v2；`android/build.py --version 2.0.0`、`build_preview.py --build-id v2` |

## 8. 下一步（已开工）

1. 任务卡 [TASK-V4-01](TASK-V4-01.md)（总卡 + 子任务写范围）。
2. 按 §4 顺序推进（V4-1 Agent 控制 + 客户端代理全能力 → V4-2 记忆后端 → V4-3 页面重整 + 真实页 + 演示包 → V4-4 课标+知识树 → V4-5 题库 → V4-6 验收 v2）；每阶段独立验收并更新 [STATUS](STATUS.md)。
3. 知识树重构的变更清单单独交用户审核后再 apply（不自动改库）。
