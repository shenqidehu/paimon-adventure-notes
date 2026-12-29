# S2 准备清单（样板内容与全链路，2027-01 起）

- 状态：draft（第三周产出；S2 开工前按实际进度滚动修订）
- 关联：[S1 验收报告](S1-ACCEPTANCE-REPORT.md)、[第三周任务卡](TASK-S1-W3-01.md)、[第二周周报](WEEK2-REPORT.md)、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 4/7/8 节、[需求 v1.5](../product/requirements-v1.5.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)

## 1. S2 目标（一阶段样板）

- **S2a**：数学人教 A 版必修第二册**平面向量**（教材第六章：平面向量概念、线性运算、平面向量基本定理及坐标表示、数量积、应用）+ 物理人教版 2019 选必一**第一章动量守恒定律**的题型卡、评分细则与审核题。
- **S2b**：物理选必一**第二至四章**（机械振动、机械波、光）的题型卡、评分细则与审核题。
- 验收量（路线图口径）：数学题型卡 6–10 张、审核题 40–60 道、新题型 3–5 个；物理每章题型卡 5–10 张、审核题 30–50 道、新题型 5–8 个；覆盖主要计算题与必做实验评分细则。
- 教学路径：学校跳过物理必修三（必修三节点 `skip`；选必一前置只挂真实需要的必修一/必修二力学与初中光学基础；选必二需要必修三的节点 `pending`）；数学平面向量按必修二第六章 `normal`。
- 全链路：录入（上传/拍照→识别→校对→打标→提交审核）→ 审核发布 → 知识星图/万卷库/卷轴工坊/回响/批阅台（客户端 S3 起）→ 备份/恢复。

## 2. 当前资产盘点（2026-12-29）

### 2.1 本地个人库（`server/data/q1.db` + `server/data/files`，gitignore、不入库、不对外分发）

| 项 | 数量 | 说明 |
| --- | --- | --- |
| 题目 questions | **264**（全 `approved`） | 物理选必一第一章「动量守恒定律」157 题 + 第二章「机械振动」107 题；choice 195 / experiment 19 / fill_blank 2 / solution 48；`question_types=[]`、`rubric` 为空（`rubric_id=null, total_points=null, scoring_points=[]`）、`thinking_methods` 来自方法提示、`knowledge_points` 引用本 corpus 节点；`content_hash` 为现行 D5 口径且无重复 |
| 知识节点 knowledge_nodes | **141**（全 `normal`） | volume 均「人教版 选择性必修第一册」；`textbook_mapping=[]`、`curriculum_basis=[]`（未读教材，不臆造）；`supplementary_mapping` 指向 5·3 |
| 知识关系 knowledge_edges | **139**（全 `contains`） | 章 → 各节点；`prerequisite` 关系待 S2 补（选必一前置只挂必修一/必修二力学与初中光学基础） |
| 出处 sources | **645**（全 `approved`、`usage_scope=local_only`） | 目录 1 + 页级 + 每题主书与答案册各一条；`level=B`、`source_type=study_guide` |
| 审计 audit_logs | **264**（全 `approve`/`approved`） | 第一章 `reviewed_by`：第 1 讲 `user`，其余 `lead-qa`；第二章 `lead-qa`（用户 2026-12-27 指示“继续处理第二章……你审核后将其加入题库”）；不伪称用户逐题审核 |
| 题目图像 figures / assets | **5 / 5** | 第一章第 1 讲 p6 的 5 张去水印灰度局部截图（内容寻址 blob，哈希与大小已校验）；其余题为文字图意/截图信息写入题干，无独立图像文件（上游数据现状） |
| 教学路径配置 | 样板 JSON 2 份（物理/数学），本地库未创建配置行 | `shared/samples/teaching-paths/{physics,math}-senior.json`；物理样板规则对选必一为 `normal`（当前 141 节点已全 normal） |

### 2.2 用户资料（仓库外 `D:\归档\资料`，只读、仅本地、不入库；未改动）

- 2026 版 5·3 高中同步物理选必一：主书 117 页、答案册 89 页、疑难破 78 页、增分测评卷 25 页（纯图像 PDF，无文本层）。
- 2026 版 53 高中知识清单（数学）：552 页（纯图像 PDF，无书签）。
- 并行数据处理会话（V4 数据处理）已产出：物理选必一第一、二章实体（`corpus/entities/`：questions 264、knowledge_nodes 141、knowledge_edges 139、sources 645、audit_logs 264、figures 5、ai_reviews 1311）；`corpus/` 与 `tools/data_prep/` 仅本地、gitignore。其余章节、数学、疑难破、增分测评卷尚未处理。

### 2.3 服务端已具备（S1 三周后）

- 迁移 0001～0004（31 表）：sources、knowledge_nodes/edges、questions、rubric/question_types 表骨架、audit_logs、jobs、users/sessions、assets/figures、ingest_*、teaching_paths、AI 8 表骨架。
- 59 个 HTTP 操作：health/capabilities、sources（6）、knowledge（10）、questions（5）、reviews（7，Bearer + 审计 + 自审禁止）、jobs（5 + JobWorker）、auth（4）、ingest（14：资产上传/批次/页面/mock 识别/校对打标/提交审核）、teaching-paths（6）。
- 导入模板与通用导入器（`shared/import-templates/`、`tools/import_template/`，`--rehash` 兼容旧口径）；P1 评测骨架（`shared/samples/eval-p1/`、`tools/eval_p1.py`）；备份/恢复工具（`server/app/backup.py`、`tools/backup_restore.py`）；静态 OpenAPI（59 操作 + 统一 422）；全量 2813+ 离线测试。

## 3. 缺口与待办（S2 重点）

1. **数学平面向量全部缺失**：无节点、无题、无出处、无图。需按人教 A 版必修第二册第六章建知识节点（概念、线性运算、平面向量基本定理及坐标表示、数量积、应用）与教材映射；题量 40–60 道；题型卡 6–10 张；新题型 3–5 个。
2. **物理第三、四章（机械波、光）未处理**：按选必一目录继续视觉/OCR 审理；每章 30–50 题、题型卡 5–10 张、新题型 5–8 个。疑难破、增分测评卷未纳入。
3. **评分细则（rubric）缺失**：现有 264 题 `rubric` 为空；S2 需为计算题、实验题编写采分点/分值/给分与扣分条件/规范要求，绑定 `rubrics` 表或内联 `rubric`，经把关台审核；优先覆盖物理第一章动量与必做实验（验证动量守恒定律等）、第二章机械振动实验（用单摆测量重力加速度等）。
4. **题型卡（question_types）缺失**：`question_types` 表无行、题目 `question_types=[]`；需建题型卡（名称、适用形式、知识点、思考方式、识别信号、相似点、做题流程、易错点与规范、难度区间、考频、典型题、来源）并与题目关联；`typical_question_ids` 引用现有题目。
5. **知识树与教学路径**：补 `prerequisite` 关系（选必一前置只挂必修一/必修二力学与初中光学基础；必修三 `skip`；选必二需要必修三的节点 `pending`）；数学必修二第六章节点与路径；补 `textbook_mapping`/`curriculum_basis`（需依据教材/课标，不臆造）；在本地库创建物理/数学教学路径配置并 apply（需新增必修三/选必二节点或按规则说明）。
6. **真实识别与 P1 评测素材**：当前录入识别为 mock；真实 OCR/多模态评测需 3–5 页真实试卷（含手写、公式、擦除对照）与人工校对黄金样例，待用户提供并脱敏（姓名/班级切掉或打码）；评测脚本骨架已有（`tools/eval_p1.py`），真实预测需用户自备识别方式（不自动上传用户素材到第三方）。
7. **客户端与全链路**：Android/Windows 客户端 S3 起；S2 的服务端全链路以 API/测试验证（入库→审核→发布→备份→恢复）；UI 概念稿由 minimax-m4 子代理产出在 `docs/design/ui-concepts/`，待用户审批后才进入界面实现。
8. **账号与分工**：本地库 `users` 目前为空（首个注册用户为 admin）；S2 需建录入者（member）与审核者（admin，至少两位以支持自审禁止）并记录操作；真实用户数据仅本地。
9. **备份与恢复**：第三周工具就绪；S2 每次批量导入后做备份（本地 `.cache/backups/` 或用户指定目录，不入库），并演练恢复校验。
10. **内容质量口径**：OCR/视觉审理的题目需人工抽检与校对（答案、公式、图意）；不把 AI 生成内容冒充用户逐题审核；出处/许可保持 `local_only`、`level=B`、`study_guide`；来源与版权边界不变（公开仓库只留自建内容与摘要）。

## 4. 建议排期（S2 约 3 周，按实际滚动）

| 周 | 重点 | 产出/验收 |
| --- | --- | --- |
| S2 第 1 周 | 数学平面向量知识节点 + 首批 20 题（概念/线性运算/基本定理/坐标/数量积）；物理第一章评分细则与题型卡启动 | 数学节点 ≥5 个（含教材映射）、审核题 ≥20、题型卡 ≥3 张；物理第一章计算题 rubric 首批（≥10 题） |
| S2 第 2 周 | 数学剩余题（至 40–60）+ 题型卡（至 6–10）+ 新题型 3–5；物理第二章评分细则与题型卡；`prerequisite` 关系与教学路径配置 | 数学题 40–60 全 approved、题型卡 6–10；物理第一章 rubric 完成、第二章 rubric 启动；物理教学路径配置 apply 记录 |
| S2 第 3 周 | 物理第三、四章内容处理 + 题型卡/评分细则补齐；全链路演练（录入→审核→发布→备份→恢复）；S2 验收与文档 | 物理每章题量达标、题型卡 5–10/章、新题型 5–8；备份恢复演练通过；S2 验收报告 |

## 5. 风险与依赖

- **素材依赖**：数学知识清单 552 页无书签、图像尺寸不一；物理第三/四章需继续视觉审理；疑难破/测评卷质量参差。真实 OCR/多模态评测与手写答卷需用户提供并脱敏。
- **评分细则与题型卡是人工/AI 混合产出**：需明确审核人（`reviewed_by` 不伪称用户）、版本留痕；rubric 绑定题目版本；不臆造采分点。
- **单人开发时间**：S2 内容量大，建议沿用“多子代理并行审理 + 程序校验 + 独立抽检”流程；每周留缓冲。
- **版权与隐私**：教辅为未授权电子版，仅个人本地学习/个人库；`corpus/`、`server/data/`、`tools/data_prep/`、`D:\归档\资料` 一律不入库、不公开、不对外分发；公开网页/文档只写摘要与数量。
- **客户端未开工**：S2 仍以服务端/API 与内容为主；UI 概念稿待审批，审批前不写生产界面。
