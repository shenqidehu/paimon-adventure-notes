# TASK-V4-01：V4 扩展（记忆后端 + 服务端 Agent 控制/客户端代理全能力 + 页面重整/真实页/演示包 + 物理选必一第一、二章课标知识点/题库完善），版本 v2

- 状态：doing（2027-01-02 10:40 用户拍板，开工）
- 日期：2027-01-02
- 依据：[V4-EXTENSION-PLAN-20270102](V4-EXTENSION-PLAN-20270102.md)（第三版，拍板结论见其 §7）；用户拍板：「记忆按你建议，agent直接做全能力，回响等都要作为真实页面，导航按逻辑顺序重组。把演示包单独打包，用户可导入。题库按你的来，完善就行。版本号直接v2」
- 关联：[AGENTS.md](../../AGENTS.md)、[STATUS](STATUS.md)、[START-HERE](START-HERE.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)（§12.7/§12.8/§13.4/§13.5）、[规范 08](../standards/08-content-processing-format.md)、[服务端说明](../../server/README.md)

## 1. 目标（按用户拍板）

1. **记忆后端**（按 Lead 建议）：`MemoryProvider` 抽象 + 默认 SQLite 实现 + embedding provider / 向量检索 / 混合检索 / 自动提取确认；可选大后端（mem0 等）适配器按需接，核心零重依赖。
2. **Agent 控制 + 客户端代理全能力**：服务端控制面（配对、注册、凭证、心跳、能力授权、任务状态机、管理 API、审计）+ 桌面「Agent 管理」页 + 桌面/手机客户端代理全能力（`print.a4`、`print.thermal`、`scan.camera`、`files.import`、`files.export`、`storage.local`、`render.pdf`、`render.bitmap`、`sync.library`、`backup.assist`、`notify`、`diagnose`；打印无硬件走模拟器）。
3. **页面重整 + 真实页 + 演示包**：双端删离线演示数据回退；**回响、我的行囊等全部做真实页面**；导航按逻辑顺序重组；去硬编码 badge；**演示包单独打包、用户可导入**，便携包默认不内置演示库、不自动登录。
4. **知识库（物理选必一第一、二章）**：物理课标「选择性必修 1」主题 1.1 动量与动量守恒定律（1.1.1～1.1.3）、1.2 机械振动与机械波（1.2.1～1.2.6）共 **9 条内容要求** 作为知识点主干；现有 156 节点重挂、合并 3 对重名、改类型、补 `curriculum_basis`；变更清单交用户审核后 apply。
5. **题库完善**（按 Lead 优先级）：Q1/Q2 搜索筛选 + Q7 挂接治理 → Q4 批量导入导出 → Q6 统计 → Q8 题图 → Q9 组卷 → Q5 版本历史 → Q3 排序/随机 → Q10 客户端。
6. **版本号 v2**（`2.0.0`）。

## 2. 子任务与写范围（并行子代理）

> 共享文件由 Lead 统一改，**子代理不改**：`server/app/main.py`（路由挂载）、`server/app/backup.py`（表 counts）、`tools/gen_openapi.py`、`server/README.md`、`shared/openapi/q1-server-v1.yaml`、`docs/plans/STATUS.md`、`START-HERE.md`、`CHANGELOG.md`、`AGENTS.md`。子代理完成后在汇报里列出：新路由文件/路由列表、新表名、迁移号、需要 Lead 挂载/重生成/改 counts 的清单。
> 迁移号固定：**0011** agents（f-agent-server）、**0012** memory（f-memory）、**0013** curriculum（f-kebiao）、**0014** question bank（f-question）、**0015** achievements（f-achv）。各写各的文件，不碰别人的迁移。

### V4-1A 服务端 Agent 控制面（f-agent-server）

允许写：`server/app/db/migrations/0011_v4_agents.{up,down}.sql`、`server/app/api/agents.py`（新）、`server/app/schemas/agents.py`（新）、`server/app/repositories/agents.py`（新）、`server/app/agent_control/`（可选新目录）、`server/tests/test_v4_agents*.py`（新）。

契约（Lead 定的 API 路径，客户端下一波按此对接）：

- `POST /api/v1/agents/pairing-codes`（登录用户/admin）→ `{code, expires_at}`（一次性、短有效期）
- `POST /api/v1/agents/register`（登录用户 + code + name/platform/client_version/agent_version/capabilities）→ `{agent_id, access_token, refresh_token, expires_at}`
- `POST /api/v1/agents/token/refresh`（refresh_token）→ 新 access_token
- `POST /api/v1/agents/heartbeat`（Agent 凭证）→ `{status, pending_tasks}`；上报在线/忙碌、当前任务、能力变化
- `GET /api/v1/agents`（admin 全部 / 成员自己；筛选 platform/status）、`GET /api/v1/agents/{id}`、`PATCH /api/v1/agents/{id}`（重命名）
- `POST /api/v1/agents/{id}/rotate`、`POST /api/v1/agents/{id}/revoke`（吊销立即失效）、`POST /api/v1/agents/{id}/unbind`、`POST /api/v1/agents/{id}/diagnose`、`PUT /api/v1/agents/{id}/authorizations`（逐项能力开关）
- `GET /api/v1/agents/tasks`（筛选 status/agent_id/type）、`POST /api/v1/agents/tasks`（`{type, target:{agent_id|capability|broadcast}, payload, priority, timeout_s, retry_policy, idempotency_key}`）、`GET /api/v1/agents/tasks/{id}`、`POST /api/v1/agents/tasks/{id}/cancel`、`POST /api/v1/agents/tasks/{id}/retry`、`POST /api/v1/agents/tasks/{id}/events`（Agent 上报进度/结果/错误）
- 状态机：`queued → assigned → running → succeeded / failed / cancelled / expired`；幂等键；离线稍后执行/过期/仅在线；同一 Agent 打印任务串行；错误码沿用设计（`PRINTER_OFFLINE`、`PAPER_OUT`、`PRINT_FAILED`、`FILE_TOO_LARGE`、`PERMISSION_DENIED`、`UNSUPPORTED`、`TIMEOUT`、`CANCELLED`）。
- 表（0011）：`agents`、`agent_pairing_codes`、`agent_credentials`、`agent_authorizations`、`agent_tasks`、`agent_task_events`；审计写 `audit_logs`（或事件表）。
- 权限：admin 管本实例全部 Agent，普通成员管自己账号绑定的设备与自己的任务；Agent 凭证与用户会话分离（独立 token 类型），哈希存储、只显示一次。
- 测试：配对→注册→授权→心跳→任务派发→事件→回执→审计全链路；吊销立即失效；越权能力拒绝；离线过期；幂等不重复；普通成员越权 403。

### V4-2 记忆后端（f-memory）

允许写：`server/app/s3_ai/memory_provider.py`（或 `server/app/s3_ai/memory/` 新包）、`server/app/repositories/s3_ai.py` 的记忆部分（谨慎小改，保留现有 API 行为）、`server/app/api/memories_v4.py`（新，或改 s3_ai.py 的 /me/memories 路由，改 s3_ai.py 需在汇报中列明）、`server/app/db/migrations/0012_v4_memory.{up,down}.sql`、`server/tests/test_v4_memory*.py`。

- `MemoryProvider` 抽象（`add/search/update/delete/list/clear`）+ `SQLiteMemoryProvider` 默认实现（保留现有 `/me/memories` 行为与数据）。
- embedding：复用服务端 AI provider 的 `embedding` 任务路由（OpenAI 兼容 `/embeddings`）；向量存 `memory_embeddings` 表（0012：memory_id、model、dim、vector、updated_at）；`search` 做 FTS5 + 余弦混合（top_k、token 预算），未配置 embedding 时退化 FTS5；按账号隔离。
- 自动提取与确认：对话/批改后提取候选（类型沿用 7 类）→ 去重/合并 → 写 `memory_confirmations` 待确认 → 用户确认写入；可关自动提取；删除/清空同步移除向量。
- 可选大后端适配器：`mem0`（Mem0 self-hosted server REST 或库模式，配置 `backend=mem0` 时启用；测试用本地 mock HTTP，不联网）；核心默认 sqlite；后端切换/迁移/导出/回滚脚本或函数。
- 管理：`/admin/ai/memory/settings` 扩展 `backend`、`embedding_route`、`auto_extract` 等字段（兼容旧响应）；stats 增加向量条数/后端。
- 测试：SQLite 回归全绿；向量检索（mock embedding）；自动提取→确认→写入；切换后端（mock）行为一致；导出/导入/回滚；按账号隔离。

### V4-3 页面重整 + 真实页 + 演示包（f-pages）

允许写：`desktop/src/**`、`clients/crates/q1-app/**`、`clients/crates/q1-ui/**`、`android/src/**`（仅必要）、`tools/release/build_preview.py`、`tools/demo_data/build_demo_db.py`、`shared/samples/demo-pack/**`。

- **删预制样板内容**：`desktop/src/ui/demo.rs`、`desktop/src/ui/demo_p12.rs`、`clients/crates/q1-app/src/demo.rs` 的生产引用移除（需要的数据转 `#[cfg(test)]` 夹具或测试目录）；清理 `desktop/src/ui/state.rs`（9235 行，251 处 demo 引用）与 `clients/crates/q1-app/src/state.rs`（6940 行，381 处）的演示态回退：未连接 = 空态 + 连接引导，不显示任何预制数据；保留测试。
- **真实页**：`Page::Echo`（回响）接真实 `/echo/items`、`/echo/summary`、推进一阶等已有接口；`Page::Bag`（我的行囊）接新接口 `GET /api/v1/me/achievements`（f-achv 实现，契约见 V4-1C）；两者从占位页变真实页面（真实数据、空态、加载/错误态）。
- **导航按逻辑顺序重组**：建议顺序——学习：知识星图、万卷库、卷轴工坊、回响、我的行囊、批阅台、笔记、问派蒙；数据：数据上传/导入、录入校对工位、把关台、出处簿、教学路径配置；后台：控制中心、知识库管理、题库管理、账户与角色、任务队列、备份与恢复、设置（可微调，按逻辑顺序）；**去 9 个硬编码 badge**（改真实计数或去掉）；「电脑端笔记页」→「笔记」。
- **演示包单独打包、用户可导入**：`tools/release/build_preview.py` 不再把 `demo-data` 打进便携 zip、不自动登录 `demo_member`；单独产出 `dist/q1-demo-pack-v1.zip`（含 `q1.db` + `files/` + `manifest.json` + 使用说明）；便携包 `USAGE` 说明演示包可单独导入；桌面/手机加「导入演示包」入口（服务端导入接口/CLI 由 Lead 补，客户端按契约调用并给出空态/错误提示）。
- 逐页布局/文案/空态走查（D-01～D-18、M-01～M-18）：清掉「演示态」「概念扩展」「验收开关」残留；D-14 演示账号 `ACCOUNTS`、D-16 drill 概念扩展、D-17 硬编码矩阵、D-18 `EXAM_DEMO_DRAFT` 等改真实数据或移除。
- 验收：生产代码（非测试）demo/演示/占位 引用 0；导航无占位页、无硬编码 badge；离线空态可见；便携包无演示库/自动登录；演示包可导入；回响/行囊真实数据可走查；`cargo test --workspace`、clippy、fmt 通过。

### V4-4 课标条目 + 知识树重构（f-kebiao）

允许写：`tools/kebiao/**`（新目录）、`shared/samples/kebiao/**`（公开样本）、`server/app/db/migrations/0013_v4_curriculum.{up,down}.sql`、`server/app/api/curriculum.py`、`server/app/repositories/curriculum.py`、`server/app/schemas/curriculum.py`、`server/tests/test_v4_curriculum*.py`、`docs/plans/V4-KNOWLEDGE-TREE-CHANGES.md`。

- 解析本地 `docs/research/sources/kebiao-2020-clean/8.普通高中物理课程标准（2017年版2020年修订）.txt` 的「选择性必修 1」模块 1.1、1.2 两个主题：9 条内容要求（1.1.1～1.1.3、1.2.1～1.2.6）、例 1～4、活动建议、模块教学提示与学业要求；去页眉页脚/页码、跨页断行合并。
- 输出：本地 `.cache/kebiao/curriculum-physics-xb1.jsonl`（含原文）；公开 `shared/samples/kebiao/`（只放条目编号、主题、自建摘要、来源链接，**不含课标原文**）。
- 迁移 0013：`curriculum_items`、`curriculum_documents`；`knowledge_nodes.node_type` 新增 `subject`、`module`、`curriculum_item`（重建表，沿用 0010 重建方式）；`knowledge_edges.relation_type` 如需新增 `aligns_with` 一并重建。
- 导入器（幂等）+ 只读 API：`GET /api/v1/curriculum-items`、`GET /api/v1/curriculum-items/{id}`、`GET /api/v1/curriculum-tree`、`GET /api/v1/curriculum/stats`。
- 知识树重构脚本：生成**变更清单**（156 节点：ch1 的 70 子节点 → 1.1 三条条目下；ch2 的 69 子节点 → 1.2 六条条目下；17 根节点归位/改类型；3 对重名合并保留被引用 id；补 `curriculum_basis`/`textbook_mapping`/`literacy_tags`）→ `docs/plans/V4-KNOWLEDGE-TREE-CHANGES.md` + JSON；**不直接改真实库**（dry-run；apply 由 Lead 在用户确认后执行）。
- 测试：解析 9 条完整、编号连续、抽检与 txt 一致；导入幂等；迁移可逆；API 正常。

### V4-1C 我的行囊 / 成就服务端（f-achv）

允许写：`server/app/db/migrations/0015_v4_achievements.{up,down}.sql`、`server/app/api/achievements.py`、`server/app/repositories/achievements.py`、`server/app/schemas/achievements.py`、`server/tests/test_v4_achievements*.py`。

- 表 `achievements`：`id`、`owner_account_id`、`kind`（`resolved_question` 已解决错题 / `type_mastered` 已攻克题型 / `star_lit` 点亮星点 / `milestone` 里程碑）、`ref_id`、`title`、`detail`、`achieved_at`、`source`、`meta`。
- API：`GET /api/v1/me/achievements`（列表 + 汇总，kind 过滤、游标分页、`total`）、`POST /api/v1/me/achievements`（记录，幂等键）、`POST /api/v1/me/achievements/{id}/retest`（取出复测：写回响条目或返回提示）、`GET /api/v1/me/achievements/summary`（各 kind 计数）。
- 自动生成：回响推进一阶通过 / 练习交卷等写回时记录（在各自路由或仓储里幂等写入；若需改 s3_d.py 小改，在汇报中列明）。
- 测试：记录幂等、列表/汇总、按账号隔离、取出复测。

### V4-5 题库完善（f-question）

允许写：`server/app/api/questions.py`（改）、`server/app/repositories/questions.py`（改）、`server/app/schemas/questions.py`（改）、`server/app/api/question_bank_v4.py`（新，可选）、`server/app/repositories/question_bank_v4.py`（新）、`server/app/db/migrations/0014_v4_question_bank.{up,down}.sql`、`server/tests/test_v4_question_bank*.py`、`tools/question_bank/**`（治理脚本）。

- 迁移 0014：`thinking_methods` 词表、`question_thinking_methods` 关联、`question_fts`（FTS5 虚表 + 同步触发器）、`question_versions`（版本历史）。
- Q1 全文搜索 `GET /questions?q=`（stem/analysis/options/answer）；Q2 筛选：`question_type`（题型卡）、`thinking_method`、`literacy`、`source`（+ 现有参数）；Q3 `sort=`、`random`；Q4 批量导入/导出/批量编辑（HTTP，复用 `tools/content_pack` 校验器或逐条校验报告）；Q6 `GET /questions/stats`（按知识点/难度/题型/覆盖率）；Q5 版本历史（PATCH/DELETE/批量 diff、操作人、时间）。
- Q7 治理脚本：`thinking_methods` 从 263 种自由文本归并到约 20 个受控值（脚本输出映射表 + apply 需可回滚）；素养 2 种 → 四素养完整（数据治理脚本，dry-run 清单）；题型卡挂接率统计。
- Q8 题图：补 228 题含图题的 `original_image_refs`（本地素材，不入公开仓库；无法补的逐题注明）；Q9 一键组卷接口（按知识点/题型卡/难度抽题成卷，基于选题单）；Q10 客户端留给下一波（Lead/f-pages 后续）。
- 测试：搜索、筛选、排序、随机、批量、统计、版本、幂等；旧测试回归。

## 3. 验收标准

- 全量 pytest 全绿（Lead 最终跑）、`cargo test --workspace` 全绿、clippy/fmt/ruff/`gen_openapi --check`/`check_links`/`md_check` 通过。
- 各子任务验收见上（每条子任务末尾）。
- 计划 §5 量化指标（Agent 全链路、记忆后端、页面 demo 引用 0、9 条课标条目、156 节点 100% 重挂、题库指标）。
- 版本 v2：验收通过后 `android/build.py --version 2.0.0 --version-code 200`、`build_preview.py --build-id v2`。

## 4. 交接格式（子代理完成后）

完成摘要 / 产出文件 / 验证命令与结果 / 新路由与新表与迁移号 / 需要 Lead 挂载或改共享文件的清单 / 未决问题与风险 / 建议。

## 5. 冗余文件清理（V4-7，持续；用户 2027-01-02 追加「还要处理冗余文件，空间又要满了」）

- 规则：只删可重建的构建/临时/验证缓存；不删源码、git 跟踪文件、原始资料（`docs/research/sources/`、`D:\归档\资料`）、用户原件（根目录图标 zip）、正在使用的目录（`.cache/target-lead` 等）、`.venv`、当前发布产物 `dist`（zip/apk/SHA）。
- 可重复脚本：`.tools/cleanup_v4_20270102.ps1`（本地 gitignored）：删 `.cache/target-mobile`、`.cache/target-desktop`、`.cache/v4dp`、旧验证目录（preview-smoke / verify-preview×3 / ui-overall / ui-p12 / s2_drill / w3_verify / w3_drill / w2_verify / desk-p12-wire / desk-wire）、`pytest-of-*`、`target/debug`、`target/aarch64-linux-android`、`dist` 暂存解压目录、`.tools/tmp` 内容、旧 APK 备份。
- 触发：每阶段结束、发布前、D 盘可用 <30 GB 时跑一次；跑前确认无 cargo/rustc 在用目标目录。
- 本次（2027-01-02 10:45）：释放 **15.2 GB**，D 盘可用 28.8 → 44.0 GB；保留 `.cache/target-lead`（在用）、`.cache/preview-build`、`.cache/fonts`、`.cache/build/q1-x86_64-test.apk`、`dist` 当前产物、`target/release`、`.venv`。
- 后续：f-pages 完成后可再清 `.cache/target-lead` 旧增量（`cargo clean` 或按需）；发布 v2 后删旧版 `dist` 产物。
