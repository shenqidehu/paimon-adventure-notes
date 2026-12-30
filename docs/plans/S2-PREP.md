# S2 准备清单（物理选必一第一、二章样板 + 全链路，2027-01 起）

- 状态：done（**2026-12-31 S2 完成并推送 `origin main`（`3ad33ca`）**：2026-12-30 技术准备（S2-A/B + 自建示例验收 + G0 只读备份演练）；2026-12-31 S2-C 第一、二章内容处理（本地 `corpus/s2/s2-c12-20261230-01/`：rubrics 75、题型卡 16、新题型附件 7、锚点 15 + prerequisite 边 85 覆盖 100%、教学路径）、S2-D 真实本地库导入审核与教学路径 apply、S2-V 独立复核与二次复验通过、S2-E 收尾；见 [S2 验收报告](S2-ACCEPTANCE-REPORT.md)。** 2026-12-30 按用户决定再缩范围：样板 = 物理人教版 2019 选择性必修第一册第一、二章；第三、四章、疑难破、增分测评卷移出 S2；数学平面向量已移出）
- 关联：[S1 验收报告](S1-ACCEPTANCE-REPORT.md)、[总体规划 v1.4](../product/roadmap-v1.4.md)（2026-12-30 调整）、[S2 任务卡 TASK-S2-01](TASK-S2-01.md)、[规范 08 内容处理标准格式](../standards/08-content-processing-format.md)、[内容补全包模板](../../shared/import-templates/content-pack-v1/README.md)、[第三周任务卡](TASK-S1-W3-01.md)、[第二周周报](WEEK2-REPORT.md)、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md)、[需求 v1.5](../product/requirements-v1.5.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)、[UI 总体方案](../design/ui-overall/README.md)

## 1. S2 目标（样板 = 物理选必一第一、二章，本地已有 264 题）

- **样板内容**：物理人教版 2019 选择性必修第一册**第一、二章**——第一章动量守恒定律（157 题：solution 32 / experiment 11 / choice 114）、第二章机械振动（107 题：solution 16 / experiment 8 / choice 81 / fill_blank 2），合计 **264 题**（本地个人库已 `approved`，`rubric` 为空、`question_types=[]`、`knowledge_edges` 全为 `contains`）。
- **已移出 S2（2026-12-30 用户决定）**：第三章机械波、第四章光、疑难破（78 页）、增分测评卷（25 页）不再作为 S2 样板与验收量；本地文件保留只读，以后另立任务。数学平面向量已移出一阶段样板（2026-12-29）。
- **S2 交付**：
  1. **标准格式落地**：`q1-content-v1` 内容补全包校验器/导入器（`tools/content_pack/`）；模板、Schema 与自建示例已在建卡时给出（`shared/import-templates/content-pack-v1/`）；规范见 [规范 08](../standards/08-content-processing-format.md)。
  2. **服务端读接口**：`GET /api/v1/rubrics`、`GET /api/v1/rubrics/{id}`、`GET /api/v1/question-types`、`GET /api/v1/question-types/{id}`；审核仍走既有把关台（已支持 `rubric`/`question_type` 目标）；静态 OpenAPI 更新。
  3. **评分细则 rubric**：第一、二章全部 solution+experiment **67 题全覆盖**（第一章 32+11=43；第二章 16+8=24）；第二章再补 choice/fill_blank ≥6 道简版 rubric，使第二章审核题 ≥30；合计 `approved` ≥73。每章审核题口径 30–50（第一章 43 达标；第二章 ≥30）；必做实验“验证动量守恒定律”“用单摆测量重力加速度”全覆盖。
  4. **题型卡**：每章 5–10 张 `approved`；`typical_question_ids` ≥1 且已 approved；`knowledge_points` ≥2 且存在。草案见规范 08 第 5.2 节（第一章 8 张、第二章 8 张候选）。
  5. **新题型条目**：5–8 个（第一、二章合计），按“新在哪/考什么/怎么做”写；`new-question-types.jsonl` 本地清单，S2 不落库（S3 卷轴工坊建表后再入库）。
  6. **前置关系与教学路径**：新增必修一/必修二力学前置锚点节点（`kn-phy-anchor-<slug>`，带出处）与 `prerequisite` 边；第一、二章每个 `knowledge_point` 节点至少 1 条前置边（不含章节点），每章覆盖率 ≥80%；不把必修三设为选必一前置；本地库创建物理教学路径配置并 apply（选必一 normal、必修三 skip、选必二 pending）。
  7. **全链路与验收**：备份 drill → 导入（draft）→ member 提交 → admin 审核（非自审）→ approved → API 核对 → 备份/恢复演练 → `S2-ACCEPTANCE-REPORT.md`。

## 2. 当前资产盘点（2026-12-30）

### 2.1 本地个人库（`server/data/q1.db` + `server/data/files`，gitignore、不入库、不对外分发）

| 项 | 数量 | 说明 |
| --- | --- | --- |
| 题目 questions | **264**（全 `approved`） | 第一章「动量守恒定律」157 题 + 第二章「机械振动」107 题；choice 195 / experiment 19 / fill_blank 2 / solution 48；`question_types=[]`、`rubric` 为空（`rubric_id=null, total_points=null, scoring_points=[]`）、`thinking_methods` 来自方法提示、`knowledge_points` 引用本 corpus 节点；`content_hash` 为现行 D5 口径且无重复 |
| 知识节点 knowledge_nodes | **141**（全 `normal`） | volume 均「人教版 选择性必修第一册」；`textbook_mapping=[]`、`curriculum_basis=[]`（未读教材，不臆造）；`supplementary_mapping` 指向 5·3 |
| 知识关系 knowledge_edges | **139**（全 `contains`） | 章 → 各节点；`prerequisite` 关系待 S2 补（选必一前置只挂必修一/必修二力学） |
| 出处 sources | **645**（全 `approved`、`usage_scope=local_only`） | 目录 1 + 页级 + 每题主书与答案册各一条；`level=B`、`source_type=study_guide` |
| 审计 audit_logs | **264**（全 `approve`/`approved`） | 第一章 `reviewed_by`：第 1 讲 `user`，其余 `lead-qa`；第二章 `lead-qa`；不伪称用户逐题审核 |
| 题目图像 figures / assets | **5 / 5** | 第一章第 1 讲 p6 的 5 张去水印灰度局部截图（内容寻址 blob，哈希与大小已校验）；其余题为文字图意/截图信息写入题干，无独立图像文件（上游数据现状） |
| rubrics / question_types | **0 / 0** | 两表无行；S2 新建 |
| 教学路径配置 | 样板 JSON 2 份，本地库未创建配置行 | `shared/samples/teaching-paths/{physics,math}-senior.json`；物理样板对选必一为 `normal`（当前 141 节点已全 normal）；数学样板保留为通用配置样例，不属一阶段样板 |
| 账号/备份 | users 0、jobs 0 | 首个注册用户为 admin、后续 member；备份/恢复工具已就绪（`server/app/backup.py`、`tools/backup_restore.py`） |

### 2.2 本地已有物理选必一文件（`D:\归档\资料`，仓库外、只读、仅本地、不入库）

| 文件 | 页数 | S2 处理状态 |
| --- | --- | --- |
| 2026 版 5·3 高中同步物理选必一 主书 | 117 页 | 第一、二章（主书 p6–p69）已处理并入库（corpus `phy-xb1-main`）；**S2 只对已有 264 题补 rubric/题型卡等，不新增章节处理** |
| 2026 版 5·3 高中同步物理选必一 答案册 | 89 页 | 第一、二章（答案册 p2–p53）已处理并入库（`phy-xb1-answers`）；S2 用作 rubric/题型卡依据（只读） |
| 2026 版 5·3 高中同步物理选必一 疑难破 | 78 页 | **移出 S2**（以后另立任务） |
| 2026 版 5·3 高中同步物理选必一 增分测评卷 | 25 页 | **移出 S2**（以后另立任务） |
| 2026 版 53 高中知识清单（数学） | 552 页 | 不属一阶段样板 |

- 并行数据处理会话（V4 数据处理）已产出：`corpus/entities/`（questions 264、knowledge_nodes 141、knowledge_edges 139、sources 645、audit_logs 264、figures 5、ai_reviews 1311）；`corpus/` 与 `tools/data_prep/` 仅本地、gitignore。`corpus/README.md` 记录第一、二章入库口径与遗留提示（不自洽题等）。

### 2.3 服务端已具备（S1 三周收口，2026-12-29）

- 迁移 0001～0004（31 表）：sources、knowledge_nodes/edges、questions、rubric/question_types 表骨架、audit_logs、jobs、users/sessions、assets/figures、ingest_*、teaching_paths、AI 8 表骨架。
- 63 个 HTTP 操作（S1 59 + S2 4 个读接口）：health/capabilities、sources（6）、knowledge（10）、questions（5）、reviews（7，Bearer + 审计 + 自审禁止，已支持 5 类目标含 `rubric`/`question_type`）、jobs（5 + JobWorker）、auth（4）、ingest（14）、teaching-paths（6）、rubrics（2）、question-types（2）。
- 导入模板与通用导入器（`shared/import-templates/`、`tools/import_template/`，`--rehash` 兼容旧口径）；P1 评测骨架；备份/恢复；静态 OpenAPI（41 paths / 59 operations + 统一 422）；全量 3115 passed（S2 技术准备后）。
- **S2 已补的通道（2026-12-30）**：写入走 `tools/content_pack/import_content_pack.py`（S2-A，q1-content-v1 校验/导入器，202 测试）；读接口 `GET /api/v1/rubrics`、`/rubrics/{id}`、`/api/v1/question-types`、`/question-types/{id}`（S2-B，18 测试）；静态 OpenAPI 45 paths / 63 operations / 111 schemas / 59 个 422；备份 counts 含 rubrics/question_types。

## 3. 缺口与待办（S2 重点，全部围绕第一、二章 264 题）

1. **评分细则（rubric）缺失**：现有 264 题 `rubric` 为空；S2 按规范 08 为全部 solution+experiment 67 题 + 第二章 ≥6 道选择/填空编写 rubric，绑定 `rubrics` 表（独立行）并回填题目内联 `rubric`；依据答案册解析/主书/答案册 source，不臆造；经把关台审核 approved。
2. **题型卡（question_types）缺失**：`question_types` 表无行、题目 `question_types=[]`；S2 每章建 5–10 张（名称、适用形式、知识点、思考方式、题眼信号、相似点、做题流程、易错与规范、难度区间、考频、典型题、来源）并关联题目；`typical_question_ids` 引用已 approved 题；经审核 approved。
3. **新题型条目缺失**：5–8 个（第一、二章合计），按“新在哪/考什么/怎么做”整理为本地清单（S2 不落库），来源题指向已 approved 题。
4. **知识树与教学路径**：补 `prerequisite` 关系（新增必修一/必修二力学前置锚点节点 + 边；选必一前置不挂必修三；每章 knowledge_point 覆盖 ≥80%）；补 `textbook_mapping`/`curriculum_basis`（需依据教材/课标，不臆造）；本地库创建物理教学路径配置并 apply。
5. **标准格式落地（2026-12-30 已完成）**：q1-content-v1 校验器与导入器（S2-A，`tools/content_pack/`，202 测试）；`rubrics`/`question_types` 读接口与 OpenAPI（S2-B，4 个读接口，18 测试，静态 OpenAPI 45 paths / 63 operations / 111 schemas / 59 个 422）。
6. **账号与分工**：本地库 `users` 目前为空（首个注册用户为 admin）；S2 建至少 2 个 admin（含审核者）与 1 个 member（录入者），记录操作；自审禁止；不伪称用户审核。
7. **备份与恢复**：每批导入前后做备份/演练（`.cache/backups/`、`.cache/s2_drill/`，不入库）。
8. **内容质量口径**：rubric/题型卡以答案册解析与主书为依据，人工复核；AI 起草标 `ai_info`；原书不自洽/存疑题按规范登记，不强行赋分；不把 AI 起草冒充官方评分参考或用户审核。
9. **真实识别与 P1 评测素材（不属 S2）**：当前录入识别为 mock；真实 OCR/多模态评测需 3–5 页真实试卷（含手写、公式、擦除对照）与人工校对黄金样例，待用户提供并脱敏。
10. **客户端与 UI**：Android/Windows 客户端 S3 起；UI 总体方案已于 2026-12-30 23:26 经用户审核通过，生产界面按批准方案与规范 07 逐批出效果图审批后实现（S2 仍以服务端/内容为主）；S2 服务端全链路以 API/测试验证。

## 4. 排期（S2 约 5 周，沿用 roadmap v1.4 日期窗口；范围已缩为第一、二章）

| 周 | 重点 | 产出/验收 |
| --- | --- | --- |
| S2 第 1 周（S2a 上半，2027-01-14～01-20） | S2-A 校验器/导入器 + 测试；S2-B 读接口 + OpenAPI；S2-C 第一章 rubric 起草（43 题）；G0 基线/账号/备份（**2026-12-30 已完成 S2-A/B、G0 只读备份演练；rubric 起草待文件处理对话**） | S2-A/B 测试全绿；第一章 rubric 包校验通过 |
| S2 第 2 周（S2a 下半，01-21～01-27） | 第一章 rubric 抽检、导入、审核发布；第二章 rubric 起草（24 + ≥6 题）；第一章题型卡 5–8 张起草；`test_s2_acceptance.py` | 第一章 rubric/题型卡 approved；第二章包校验通过 |
| S2 第 3 周（S2b 上半，01-28～02-03） | 第二章 rubric 导入审核；第二章题型卡 5–10 张；新题型 5–8 条；锚点节点与 prerequisite 边；教学路径 apply | 第二章 rubric approved；题型卡每章达标；前置覆盖 ≥80% |
| S2 第 4 周（S2b 中，02-04～02-10） | S2-V 独立抽检；全链路 API 核对；备份/恢复 drill；S2 验收报告初稿 | 抽检通过；恢复库一致 |
| S2 第 5 周（S2b 下半，02-11～02-17） | 返工修复；S2 验收报告定稿；STATUS/CHANGELOG/文档同步；缓冲 | 全部验收项通过；报告完成 |

## 5. 风险与依赖

- **评分细则与题型卡是人工/AI 混合产出**：依据答案册解析与主书；审核人写真实账号（`reviewed_by` 不伪称用户）；版本留痕；不臆造采分点；原书不自洽题（`corpus/README.md` 遗留提示）单独登记。
- **rubric 分值依据**：答案册未必逐题给步骤分；按解析推导的须在 `ai_info.notes` 注明“非官方评分参考”；题目无分值的须说明赋分依据。
- **写入通道新做**：rubric/question_type 目前无 CRUD；S2-A 导入器与 S2-B 读接口须先完成并测试，再导入真实内容。
- **前置锚点节点**：必修一/必修二节点当前库中没有，需新建锚点（带课标/教材依据）；课标原文仅本地摘要，不臆造映射；不把必修三设为前置。
- **单人开发时间**：范围已缩到两章 264 题，S2a/S2b 共 5 周留缓冲；如延期优先保证 rubric 全覆盖与审核，再补题型卡/新题型。
- **版权与隐私**：教辅为未授权电子版，仅个人本地学习/个人库；`corpus/`、`server/data/`、`tools/data_prep/`、`D:\归档\资料` 一律不入库、不公开、不对外分发；公开文档只写摘要与数量，不贴题干/答案/原图。
- **客户端未开工**：S2 仍以服务端/API 与内容为主；UI 总体方案已于 2026-12-30 23:26 经用户审核通过，生产界面按批准方案与规范 07 逐批出效果图审批后实现。
- **口径说明**：需求 v1.5/设计方案 v0.5 历史正文不改；范围以 roadmap v1.4（2026-12-30 调整）、本清单与 [TASK-S2-01](TASK-S2-01.md) 为准。

## 6. 变更记录

| 版本 | 日期 | 说明 |
| --- | --- | --- |
| 再缩范围 | 2026-12-30 | 用户决定 S2 样板缩为物理选必一第一、二章（264 题）：第三、四章、疑难破、增分测评卷移出 S2；交付改为 rubric（≥73 approved，覆盖全部 67 道 solution+experiment）、题型卡每章 5–10、新题型 5–8、前置关系与教学路径、q1-content-v1 工具与读接口、全链路验收；新增规范 08、`shared/import-templates/content-pack-v1/`、`TASK-S2-01.md` |
| 2026-12-29 | 2026-12-29 | 用户调整：样板改为本地已有物理选必一文件（主书/答案册/疑难破/增分测评卷）；数学平面向量移出一阶段样板；排期 S2a 2027-01-14～01-27、S2b 2027-01-28～02-17 |
