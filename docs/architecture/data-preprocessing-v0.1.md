# V4 数据处理方案——教辅 PDF 精炼为纯文本数据（v0.1）

- 状态：draft（提案，待用户审核；本轮只出方案，未执行处理）
- 版本：v0.1
- 日期：2026-12-24
- 负责人：Lead
- 关联：[需求 v1.5](../product/requirements-v1.5.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)、[路线图 v1.4](../product/roadmap-v1.4.md)、[技术路线图 v1.2](tech-roadmap-v1.2.md) 第 4 节、[V3 契约草案](../../shared/contracts-v3.md)、[AI 契约草案](../../shared/contracts-ai-v3.md)、[规范 01](../standards/01-directory-and-naming.md)、[规范 04](../standards/04-security-and-privacy.md)、[STATUS](../plans/STATUS.md)
- 命名说明：用户手写稿标题为“V4 数据处理”。现行路线图 v1.4 里的 V4 指远期记忆大后端（2027-06 起估算），两者重名；本方案先用“数据处理专项（V4-DP）”作代号，不改路线图定义，归入哪一期待用户确认。
- 边界：原始资料在本机资料根目录 `<资料根目录>`（仓库外、只读、未授权教辅电子版；公开版以占位符脱敏本机路径）。本方案的一切产物留在仓库外，不入库、不网页、不构建、不上传第三方、不对外分发；公开仓库只留方案与元数据摘要。

## 1. 需求（手写稿转写）

> V4 数据处理
> 需求：把完整教辅的 pdf 文件精炼总结为可使用的纯文本数据，保留原文件的基本内容框架，如目录等，要能便于使用，以及按文档要求总结数据
> 开多 agent 分块读原文件

（“要能便于使用”一行在纸上带有划线，按语义保留；如原意不同以用户确认为准。）

拆成可验收的五条：

| 编号 | 需求 | 方案落点 |
| --- | --- | --- |
| R1 | 完整教辅 PDF → 精炼、可用的纯文本数据 | L1 逐页转写底稿 → L3 精炼条目（Markdown + JSONL）；不是整本 OCR 原文堆砌 |
| R2 | 保留原文件基本内容框架（目录等） | L2 语义目录树（章/节/讲/专题，含 PDF 页与印刷页映射），精炼正文按该框架组织 |
| R3 | 便于使用 | 纯文本 UTF-8；正文 Markdown、条目 JSONL；公式 LaTeX；每条可溯源；去掉页眉页脚/水印等噪声 |
| R4 | 按文档要求总结数据 | `summary_profile` 模板引擎：先按项目现行文档出草案，用户给定“文档要求”后替换模板重跑 L3/L4，不重做 OCR |
| R5 | 开多 agent 分块读原文件 | 按目录语义分块，每块一个 agent 直接读对应原页（页图 + OCR 底稿双通道），独立复核，Lead 合并 |

## 2. 输入实测（2026-12-24，只读探测）

| 书 id（建议） | 文件 | 类型 | 页数 | 大小 | 内嵌页图 | 文本层 | 书签 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `phy-xb1-main` | 2026版53高中同步物理选修1.pdf | 主书（讲练） | 117 | 256.1 MB | 3719×5256，JPEG，RGB | 无（抽查页 text_len=0） | 117 条，逐页自动书签 |
| `phy-xb1-answers` | 2026版53高中同步物理选修1答案册.pdf | 答案册 | 89 | 196.1 MB | 3578×5067，JPEG，RGB | 无 | 89 条，逐页自动书签 |
| `phy-xb1-hard` | 2026版53高中同步物理选修1疑难破.pdf | 疑难破 | 78 | 151.7 MB | 3719×5256，JPEG，RGB | 无 | 78 条，逐页自动书签 |
| `phy-xb1-test` | 2026版53高中同步物理选修1增分测评卷.pdf | 测评卷 | 25 | 54.0 MB | 5256×3719，JPEG，RGB（横向） | 无 | 25 条，逐页自动书签 |
| `math-list-2026` | 53高中知识清单(数学)-2026版.pdf | 知识清单 | 552 | 802.7 MB | 1534×2251 ～ 3194×4656 不等，Flate 与 DCT 混合 | 无 | 0 条 |

合计 5 个 PDF、861 页、约 1.46 GB；均未加密。探测只读元数据与页对象，未提取、未复制正文。

实测结论（直接决定方案）：

1. **全部是纯图像 PDF，没有文字层**：`extract_text()` 为空，每页只有一张整页图，必须 OCR + 版面分析，不能靠文本抽取。
2. **物理四册书签不是语义目录**：117/89/78/25 条书签标题形如“文件名_序号”，是逐页自动书签，只能用来核对页序，不能当目录树；目录要从书内目录页和章节页重建。
3. **物理四册页图分辨率高**：竖版 3719×5256、答案册 3578×5067，按 A4 折算约 430–450 DPI（估算）；测评卷是 5256×3719 横向卷面，需方向检测与旋转。
4. **数学知识清单是最大风险**：552 页、无书签、页图尺寸从 1534×2251 到 3194×4656 不等（按 A4 折算约 185–386 DPI，估算），Flate 与 JPEG 压缩混杂，说明来源不统一，需逐页质量标签，低清页重点复核。
5. 各册正文起始 PDF 页码与印刷页码可能不一致（封面、目录、前言），必须同时记录 `pdf_page` 与 `printed_page`，以前者定位、后者对书。

## 3. 数据分层与产物

### 3.1 五层数据模型

| 层 | 名称 | 内容 | 用途 | 是否对用户主交付 |
| --- | --- | --- | --- | --- |
| L0 | 原件索引 | 文件名、大小、SHA-256、页数、页图规格、原件路径（只读） | 溯源与完整性校验；不改原件 | 否 |
| L1 | 逐页转写底稿 | 每页每个版面块的 OCR 文本、LaTeX、类型、bbox、置信度、页质量 | 审计底稿、复核、低成本重跑上层 | 否（可作附件） |
| L2 | 语义目录树 | 章/节/讲/专题层级；`pdf_page_start/end`、印刷页码、来源（印刷目录/书眉/推断） | 保留原书框架；切片依据 | 是（toc.md/json） |
| L3 | 精炼条目 | 知识点、公式、方法、例题、答案要点、易错等；纯文本 Markdown，去噪精炼；每条带出处 | 主交付，可读可用 | 是（refined/book.md、items.jsonl） |
| L4 | 文档结构化数据 | 按 `summary_profile` 映射到项目文档/契约字段的实体（来源、知识节点/关系、题目、题型、评分细则等） | 接入 Q1 知识库/题库的候选数据，须人工审核 | 是（按 profile 输出） |

L3/L4 都从 L1、L2 生成；改总结口径只重跑 L3→L4，不重做 OCR。L3 是“精炼过的知识文本”，不是原文影印，也不是删节版替用户读整本教辅。

### 3.2 产物形态

- **Markdown 精炼正文** `refined/book.md`：按 L2 目录层级组织（书名 → 章 → 节/讲 → 主题条目），每节给出精炼后的知识框架、公式、方法、例题题干与解析要点、易错提醒；只保留纯文本结构，不插入图片（图以“图 N 图注 + 来源页”记）。
- **JSONL 条目** `items.jsonl`：一行一条 L3 条目，字段见 3.4；程序可直接读，后续映射 L4。
- **目录文件** `toc.json` / `toc.md`。
- **报告**：`preflight.json`（逐页质量）、`qa/report.json`（覆盖、抽检、错误率）、`review_queue.jsonl`（低置信/冲突/需人工裁决）。
- **清单** `manifest.json`：输入哈希、工具/模型版本、profile 版本、产出哈希、页码覆盖范围。
- 编码 UTF-8、LF；JSON 无注释；公式用 LaTeX（行内 `$...$`、块级 `$$...$$`）；看不清的标 `[ILLEGIBLE]`，不猜；摘录原文与总结分开标注（`verbatim` / `summary`）。

### 3.3 建议工作目录（仓库外，待用户确认）

```text
<WORK_DIR>\v4dp-20261224\              # 建议 `<工作目录>\v4dp-20261224`；不写进 `<资料根目录>` 原件目录
├── manifest.json
├── profiles\
│   └── summary.zh.json               # 总结模板（R4），版本化
├── books\
│   ├── phy-xb1-main\
│   │   ├── meta.json                 # L0 书级元数据
│   │   ├── pages\p0001.jsonl ...     # L1 逐页转写
│   │   ├── toc.json / toc.md         # L2 语义目录
│   │   ├── chunks\c001\              # 每块独立：task.json、l1_pages.jsonl、items.jsonl、report.json、_SUCCESS
│   │   ├── refined\book.md、items.jsonl
│   │   ├── qa\report.json、review_queue.jsonl
│   │   └── index\fts.sqlite           # 可选：本地 SQLite FTS5 检索
│   ├── phy-xb1-answers\ … phy-xb1-hard\ … phy-xb1-test\ … math-list-2026\ …
├── crossref\                          # 主书 ↔ 答案册 ↔ 测评卷 对齐表
└── qa\global-report.json
```

`<WORK_DIR>` 名称与位置由用户定；产物全部在仓库外，禁止复制进仓库或临时提交。中间页图、裁图只在本地工作目录，不入库。

### 3.4 核心字段

**L0 `meta.json` / `manifest.json`**：`schema_version`、`job_id`、`created_at`、`sources[]`（`book_id`、`file`、`pdf_bytes`、`sha256`、`pages`、`page_image`、`has_text_layer`）、`profile_id`、`pipeline_version`、`tools`（名称+版本，不含密钥）、`outputs[]`、`outputs_sha256`。SHA-256 计算后写入，不写死。

**L1 `page_record`**（`pages\pNNNN.jsonl` 每块一条）：

| 字段 | 说明 |
| --- | --- |
| `id` | `<book_id>:p<pdf_page>:<order>` |
| `book_id` / `pdf_page` | 书 id；PDF 物理页（1 起） |
| `printed_page` | 书页印刷页码，识别不了为 `null` |
| `page_role` | `cover` / `front_matter` / `toc` / `body` / `answer` / `test` / `appendix` |
| `block_type` | `heading` / `paragraph` / `question` / `answer` / `explanation` / `formula` / `table` / `figure_caption` / `note` / `noise` |
| `text` | 该块文本（公式转 LaTeX，图注按原文；噪声块不进入精炼） |
| `latex` / `bbox` | 可选；bbox 归一化 `[x0,y0,x1,y1]` |
| `confidence` | 0–1，来自 OCR/复核 |
| `issues` | `low_dpi`、`skew`、`rotated`、`watermark`、`handwriting`、`cut`、`illegible` 等 |
| `chunk_id` | 所属块 |

**L2 `toc_node`**：`id`、`parent_id`、`level`、`title`、`kind`（`part/chapter/section/lecture/topic/unit/test_paper`）、`pdf_page_start`、`pdf_page_end`、`printed_page_start`、`printed_page_end`、`source`（`printed_toc` / `running_head` / `inferred`）、`confidence`；`toc.json` 另含 `nodes[]` 与 `reading_order[]`。

**L3 `refined_item`**：

```json
{"id":"phy-xb1-main:formula:0001","book_id":"phy-xb1-main","chunk_id":"c003","toc_path":["toc-0001","toc-0004"],"kind":"formula","title":"…","content_md":"…","formulas":["…"],"tags":["动量","守恒"],"source_refs":[{"pdf_page":23,"block_id":"phy-xb1-main:p23:5","role":"verbatim"}],"confidence":0.92,"status":"draft","fingerprint":"REPLACE_ME","extractor":"chunk-agent","profile_version":"v0.1"}
```

- `kind` 初版集合：`overview`、`knowledge_point`、`formula`、`method`、`example`、`variant`、`exercise`、`answer`、`explanation`、`mistake`、`tip`、`question_type`、`graph_table`、`data_list`（按 profile 可裁剪）。
- `role`：`verbatim`（原文要点照录）/ `summary`（归纳）；正文引用原文不得超过必要范围。
- `status`：`draft → reviewed → verified`；`rejected` 保留不入库；未审核状态不进 Q1 总库。
- `fingerprint`：`sha256(kind + toc_path + 规范化 content)`，用于合并去重。

**L4**：按 `summary_profile` 输出的实体（候选），字段映射见第 4 节；确认前不创建数据库表、不写 server。

## 4. “按文档要求总结数据”的落地

“文档要求”尚未见到单独原件。方案把它做成**可替换的总结模板（`summary_profile`）**：首版按项目现行文档出草案，用户给出正式要求后只换模板重跑 L3→L4，L0–L2 与 OCR 不动。

### 4.1 profile 字段（JSON，零新依赖）

`profile_id`、`version`、`applies_to`（书型或全部）、`output_language`、`section_rules`（每章/节产出哪些块）、`item_kinds[]`（每类：`kind`、`purpose`、`required_fields`、`content_rules`、`max_chars`）、`must_keep`、`must_drop`、`citation_policy`（source_refs 必填）、`forbidden`（编造、跨节拼接、把图注当正文等）、`doc_refs[]`（依据的文档与条目）、`sample_items[]`（脱敏样张，仅模板用）。

### 4.2 默认 profile 草案（各书型）

| 书型 | 要保留的框架 | 重点精炼产出 | 特别规则 |
| --- | --- | --- | --- |
| 主书 `phy-xb1-main` | 目录层级（章/讲/节）、讲次标题、栏目结构（知识点/例题/变式/练习等以原书为准） | 每讲的知识框架、知识点、公式与适用条件、方法步骤、典型例题（题干+思路+结论）、易错点；题号保留 | 题干与解析分条目；图题保留图号/图注与来源页；不把解答写成无出处的自创 |
| 答案册 `phy-xb1-answers` | 与主书章节/讲次对齐的目录 | 答案速查、解析要点、关键步骤、答案中的方法提示；按题号关联主书/测评卷 | 题号对齐优先；对不上进 review，不硬配 |
| 疑难破 `phy-xb1-hard` | 专题/讲/疑难点层级 | 疑难点定义、成因、突破方法、典型错例、辨析要点 | 强调“易错/易混”标记 |
| 增分测评卷 `phy-xb1-test` | 卷名/套卷 → 大题 → 小题 | 每卷结构（题号、题型、分值、限时若有）、考点、答案索引；与答案册关联 | 横向页方向校正；一题跨栏/跨页要拼接 |
| 知识清单 `math-list-2026` | 按目录页重建的章/专题/条目层级 | 概念、定义、公式、定理结论、易错辨析、条目化速查列表 | 低清页仅高置信条目进 verified；存疑标 `needs_review`；数学符号与公式逐个核验 |

### 4.3 依据的现行文档（草案映射）

| 文档 | 要求 | 落地 |
| --- | --- | --- |
| [需求 v1.5](../product/requirements-v1.5.md) FR-11 出处簿/来源分级 | 内容须带来源、定位、核验；来源分 A/B/C | 每条 `source_refs` 含书/页/块；来源等级与核验状态留给出处簿评审，不自行定级 |
| 需求 v1.5 FR-19 审核与权限 | 进入总库前必须人工审核 | 产出只到 `reviewed/verified` 候选；不自动入库、不进主库 |
| [设计方案 v0.5](../product/design-proposal-v0.5.md) 第 2–3 节 | 知识库（节点/关系）+ 题型卡/万卷库 | L2 目录树 + L3 的 `knowledge_point`、`question_type`、`method` 对应 |
| [技术路线图 v1.2](tech-roadmap-v1.2.md) 第 4 节、[contracts-v3.md](../../shared/contracts-v3.md) | `Source`、`KnowledgeNode`/`KnowledgeEdge`、`Question`、`QuestionType`、`Rubric`、`AuditLog` 字段 | L4 按这些实体名与字段输出候选 JSONL；与已有契约不冲突，缺的字段进 profile 讨论 |
| [规范 04](../standards/04-security-and-privacy.md) | 素材仅本地、出网限制、版权 | 产物仓库外；本地处理优先；云端仅用户自配接口且显式启用 |
| 用户后续给出的“文档要求” | 输出内容/字段/粒度/格式 | 替换 profile 后只重跑 L3→L4；profile 版本写入 manifest |

## 5. 流水线（P0–P7）

| 阶段 | 输入 | 动作 | 产出 | 负责 | 出口条件 |
| --- | --- | --- | --- | --- | --- |
| P0 预检 | 原 PDF（只读） | 元数据、页数、页图规格、方向、空白页、低清/水印/缺页扫描；逐页质量标签 | `preflight.json` | 1 个 Scanner/Lead | 861 页每页有状态与质量标签 |
| P1 渲染与 OCR 底稿 | 原 PDF 页图 | 页图派生到工作区；版面分析 + OCR + 公式识别；噪声块分类 | L1 `pages/*.jsonl` | OCR 工具 + 分块 agent | 每页 L1 覆盖，低置信入队 |
| P2 目录重建 | L1、目录页、书眉/页脚 | 识别印刷目录与章节标题、印刷页码；生成 L2 目录树；人工/Lead 确认 | `toc.json`、`toc.md` | TOC-Agent + Lead | 目录经确认、节点页码有效 |
| P3 分块精读 | L2、L1、原页、profile | 按块派发 Chunk-Agent，双通道读原页与底稿，产出 L3 草稿 | `chunks/*/items.jsonl`、`report.json` | Chunk-Agent ×N | 全部块 `_SUCCESS`、页码无缺 |
| P4 独立复核 | 各块产出、原页 | Verifier 复核低置信、公式、数值、答案、图题、跨页；更正或打回 | `review_queue.jsonl`、复核记录 | Verifier-Agent ×M | 复核完成率 100%，严重错误清零 |
| P5 合并与跨册对齐 | 各块 items、toc | 去重、冲突保留双方并裁决；主书↔答案册↔测评卷按章节与题号对齐 | `refined/book.md`、`items.jsonl`、`crossref/` | Lead + Merger | 全书条目合并、对齐歧义入队 |
| P6 质检与交付 | 全部产物 | 抽检、覆盖核对、哈希清单、QA 报告；用户审阅 | `manifest.json`、`qa/report.json` | Lead + Verifier | 达到第 8 节门槛，用户确认 |

## 6. 多 Agent 分块读取与编排（R5）

### 6.1 角色

| 角色 | 数量 | 职责 | 约束 |
| --- | --- | --- | --- |
| Lead/编排 | 1 | 建任务单、分派、卡点审核、合并、最终验收 | 只读原资料，写工作区 |
| Scanner | 1 | P0 预检、页质量标签、原件哈希 | 不改原件 |
| TOC-Agent | 每册 1（可并行 2–4 册） | 目录页/章节页 → L2 目录树草案 | 不猜目录；推断项标 `inferred` |
| Chunk-Agent | 并发 4–6（上限 8） | 每块直接读原页 + OCR 底稿，产出 L1 校对值与 L3 条目 | 只读本块范围；只写本块目录；不改原件、不写共享文件 |
| Verifier | 2–4 | 独立复核别块的产物，对照原页抽检/重点检 | 不复用抽取者；不直接改对方文件，写复核结论 |
| Merger | 1（可与 Lead 同体） | 去重、拼跨页、跨册对齐、冲突队列 | 不静默择优；冲突留痕 |

### 6.2 分块策略

| 书 | 块边界 | 单块目标 | 估算块数 | 说明 |
| --- | --- | --- | --- | --- |
| 物理主书 117 页 | 按识别出的章/讲/节 | 15–25 页 | 5–8 | 标题页起始、章末结束 |
| 物理答案册 89 页 | 与主书章节对齐 | 10–20 页 | 5–8 | 题号映射到主书 |
| 物理疑难破 78 页 | 专题/讲 | 15–25 页 | 4–6 | 疑难专题为单元 |
| 物理测评卷 25 页 | 每套卷 | 每卷（约 4–6 页） | 4–6 | 不跨卷合并；先校正方向 |
| 数学知识清单 552 页 | 补建目录后的章/专题 | 15–25 页 | 22–36 | 无书签，目录确认后再切 |

规则：优先按目录语义单元切；单章超 30 页拆两半并标记 `continuation_of`；块边界不得切在题中，跨页题/表/图由相邻块重叠 1 页（重叠页只用于衔接与拼接，不重复产出条目）；块数在目录确认后锁定。

### 6.3 每块任务单 `task.json`

字段：`chunk_id`、`book_id`、`toc_path`（所属目录节点）、`pdf_page_start`、`pdf_page_end`、`printed_page_range`、`overlap_prev`、`overlap_next`、`source_files`（只读原 PDF 与页图路径）、`l1_path`、`profile_id/profile_version`、`output_schema`、`prev_tail`（上一块末尾 ≤400 字衔接，仅文本不含未核实结论）、`glossary`（只读术语/符号表）、`forbidden`（不改原件、不越界读页、不编造、不用外部知识补写、不把总结当原文）、`agent_id`、`input_hash`。

### 6.4 读取与上下文纪律

- **双通道读原页**：Chunk-Agent 同时拿到本块页图（高分辨率、必要时按版面半页/分块读）和 OCR 底稿；公式、图形、表格、答案数字必须对照原页核验，OCR 仅作底稿。
- **只读本块 + 必要衔接**：不整本塞上下文；每块 15–25 页（约 40–70 个图文块）；`prev_tail` 仅供续接；术语表全局只读。
- **不改原件**：任何页图派生、裁图只写工作区；原件只读。
- **不越权合并**：Chunk-Agent 只写 `chunks/<id>/`，Merger/Lead 写合并层。

### 6.5 多遍编排

| Pass | 做什么 | 并发 | 卡点 |
| --- | --- | --- | --- |
| Pass 0 | P0 预检 + profile 初稿 | 1 | 质量标签齐全 |
| Pass 1 | 目录树（主书可参考答案册/测评卷目录交叉印证） | 2–4 | Lead/用户确认目录后才进入内容块 |
| Pass 2 | 分块精读 L1 校对 + L3 草稿；试点块双 agent 独立读同一块 | 4–6（上限 8） | 每块 `_SUCCESS`；低置信入 review |
| Pass 3 | 独立复核（试点 100%，批量抽 20–30% + 全部低置信/公式/答案/跨页项） | 2–4 | 严重错误清零 |
| Pass 4 | 合并去重、跨册对齐、全局 QA | 1–2 | 达到第 8 节门槛 |

### 6.6 断点、幂等与预算

- 每块以 `input_hash`（书哈希 + 页码 + profile 版本 + 底稿版本）标识；重跑只重做变化块；`_SUCCESS` 存在且哈希一致即跳过。
- 失败重试上限 2 次；仍失败标 `failed` 并保留已产出部分，不阻塞其他块。
- 记录每块耗时、页数、调用次数、token 用量（若有）到 `chunks/<id>/usage.json`；日志不写全文、不写密钥。
- 试点先测单块成本，再算全书预算并决定并发。

## 7. 工具选型（建议，待试点实测）

现状：`.venv` 有 pytest/fastapi 等开发依赖，`.tools/pylib` 有 pypdf 7.4.2（仅用于本次只读探测）；**没有安装 PDF 渲染、OCR、版面、公式识别工具**。以下只是候选，试点时对比后定，许可以实际安装版本为准；新增工具放本地工具环境，不进服务端核心依赖（除非后续作为产品功能另立需求/ADR）。

| 用途 | 候选 | 说明 |
| --- | --- | --- |
| 读元数据/页对象 | pypdf（已实测只读） | 够做预检；不能 OCR |
| 页图导出/渲染 | pypdfium2；PyMuPDF（AGPL）；poppler `pdftoppm` | PDF 本身每页一张整图，可直接抽图/渲染；优先保留原始像素，不二次有损压缩 |
| OCR + 版面 | RapidOCR（Apache-2.0）；PaddleOCR（Apache-2.0）；MinerU（AGPL-3.0，文档/公式/表格较强）；Docling（MIT）；Tesseract（Apache-2.0，公式弱） | 先取 20 页样张（普通正文/公式/图表/答案/横卷/低清）对比准确率与速度；AGPL 工具仅本地内部使用评估 |
| 公式/图形复核 | 视觉模型（用户自配 OpenAI 兼容）或 LaTeX-OCR 类工具 | 默认本地；用云端须按规范 04：用户显式启用、提示出网、只发必要页图、去页眉页脚；不预置 provider |
| 语义精读/复核 | 多 agent（当前 subagent；未来可接服务端任务队列） | 读原页图 + L1 底稿产出 L3；非 OCR 替代 |
| 本地检索（可选） | SQLite FTS5（标准库，已确认可用） | 建本地索引，便于回查条目；不入库 |
| 版本与记录 | `manifest.json`、`usage.json` | 记录工具/模型/模板版本与用量，便于复现 |

## 8. 质量门槛与验收

| 维度 | 门槛（全书交付） | 检查方式 |
| --- | --- | --- |
| 覆盖 | 861 页 100% 有状态（ok / needs_review / failed）；最终 `failed` 为 0；L2 节点 100% 映射有效页；每章/每讲至少 1 条 overview | 脚本核对页与块映射；toc 节点反查页范围 |
| 可溯源 | L3/L4 条目 100% 带 `source_refs`；随机抽 50 条（每块至少 3 条）回查原页通过 ≥98% | 人工/Verifier 回查；校准页码 |
| 准确性 | 严重错误（公式错、数值错、答案错、题意错）抽检为 0；一般错字 ≤1% 且不改语义；看不清一律 `[ILLEGIBLE]`/review，不猜 | 双人/AI+人抽检；重点公式、答案、选项、图题、跨页题 |
| 结构保真 | 目录层级与原书一致；题号/讲次保留；跨册（主书↔答案册↔测评卷）对齐抽检 ≥98% | toc 对照目录页；crossref 抽样 |
| 去噪 | 页眉页脚、水印、广告、页码不进入精炼正文；抽检残留 0 | 样本对比；noise 块不参与精炼 |
| 可用性 | 每本书可独立阅读 `refined/book.md`；`items.jsonl` 通过 schema 校验（jsonschema）；条目无空字段（必填） | jsonschema 校验 + 人工通读一章 |
| 安全 | 产物全在仓库外；`git status` 无产物；原件哈希与 mtime 不变；无未经用户启用的外发 | git 检查、哈希核对、网络/模型调用记录审查 |
| 复盘 | 有 QA 报告、review 队列清零（或有用户签字的遗留清单） | `qa/report.json` 审阅 |

试点门槛按试点规模缩比，但“严重错误为 0”“100% 可溯源”“原件未改”不缩比。

## 9. 试点与排期（估算，待试点校准）

| 里程碑 | 内容 | 估算 |
| --- | --- | --- |
| M0 准备 | 确认工作目录、产物范围、profile 草案、验收样本；本地装候选渲染+OCR 工具；建工作区与任务单模板 | 0.5–1 天 |
| M1 试点 | 物理主书第一章/动量守恒定律相关页 + 答案册对应页（约 20–30 页，以目录识别为准）：跑通 L0–L3；双 agent 读同一块 + 独立复核；OCR 候选对比；出试点报告 | 1–2 天 |
| M2 物理四册 | 309 页：目录重建 → 分块并行 → 复核 → 合并 → QA | 3–5 天 |
| M3 数学知识清单 | 552 页：逐页质检 → 目录重建（人工确认）→ 分块并行 → 复核 → QA | 5–8 天 |
| M4 全局验收与归档 | 全书合并、跨册对齐、总 QA、交付审阅；验证“换 profile 重跑 L3/L4” | 1–2 天 |

估算假设：本地 OCR 可用、并发 4–6 个 agent、每日有效工作 6–8 小时；实际受 OCR 速度、工具选型、低清页比例与复核量影响，先做 M1 再定后续。

## 10. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| 扫描/混合来源质量不一（数学清单 1534–3194 像素宽） | 识别错字、公式错、条目丢失 | P0 逐页质量标签；低清页优先复核；必要时请用户补扫；不用超分“造字” |
| 无文本层 + 无书签 | OCR 依赖重；目录缺失 | 目录页识别 + 书眉/章节页推断 + 人工/Lead 确认；推断项带 `inferred` 标记 |
| 公式、图表、跨页题/跨栏 | 语义断裂或公式错 | 原页双通道核验；块边界落标题页；跨页题重叠 1 页拼接；Verifier 专项抽检 |
| 物理四册书签是逐页自动书签 | 误当目录树 | 明确弃用，仅作页序核对；目录一律从书内目录页重建 |
| 测评卷横向页 | 方向错误导致识别失败 | 方向检测 + 旋转；肉眼/截图抽验 |
| 多 agent 输出不一致或幻觉 | 错误结论混入 | 只依据本块原文；source_refs 必填；独立复核；冲突进 review，不静默择优；不用模型记忆补内容 |
| 答案册题号与主书对不上 | 错配答案 | 章节 + 题号 + 页 + 关键词多重对齐；歧义人工处理（review 队列） |
| 上下文/成本膨胀 | 处理慢、费用高 | 分块；先文本底稿后按需读原图；用量记录与并发上限 |
| 隐私与版权 | 未授权教辅外泄 | 原件只读、产物仓库外、不入库不网页不分发；日志不记全文与密钥；云端仅用户启用 |

## 11. 本轮不做与待确认

本轮只交付方案文档；未安装 OCR 工具、未处理任何页、未改动 `<资料根目录>`、未碰 `server/` 正在进行的开工改动、未提交、未推送。

待你确认（定了就能开工试点）：

1. **产物目录**：用 `<WORK_DIR>` 默认建议 `<工作目录>\v4dp-20261224\`（仓库外），还是你另指目录？
2. **“文档要求”**：指项目现行文档（需求 v1.5 / 设计方案 v0.5 / 技术路线图 v1.2 / shared 契约，按 4.3 草案执行），还是你有单独的总结规范/模板要提供？若是后者，给出字段/样例即可替换 profile。
3. **识别方式**：默认本地 OCR + 多 agent 精读；若本地 OCR 质量不够，是否允许调用你自行配置的视觉模型（OpenAI 兼容）做公式/图题复核？不预置、不自动外发。
4. **版本位置**：“V4 数据处理”是独立专项（不进当前路线图 V4 记忆大后端），还是要并入某个版本/阶段？
5. **试点范围**：先拿物理选必一第一章（动量守恒定律相关页）的主书 + 答案册约 20–30 页跑通，可以吗？

## 12. 变更记录

| 版本 | 日期 | 说明 |
| --- | --- | --- |
| v0.1 | 2026-12-24 | 依据用户手写《V4 数据处理》与资料目录实测出首版方案（草案） |

## 13. 试点期调整（2026-12-24 晚，进行中；正式修订待试点验收后同步）

用户在手写稿基础上补充了以下要求，试点先按此执行，本文件其余章节的旧表述（“产物只在仓库外”“纯文本绘图描述为主”）待试点效果好后再统一改写：

1. **产物位置**：进仓库的新文件夹 `corpus/`（已建），不再只放仓库外；中间页图/OCR 原件仍留在 `.cache/v4dp/`（不入库）。
2. **总结口径**：文件产出格式符合现有方案的数据库设计——实体字段按 `shared/schemas/*.schema.json` 生成并通过校验；不臆造 `Rubric`/`QuestionType`。
3. **图像**：不再以纯文字重画为主——直接保留**去水印的局部截图**（裁切、灰度阈值去浅灰水印、最长边 ≤1000 px、JPEG 压缩，单张 20–50 KB）；同时保留 `description_md`/`drawing_spec` 纯文本描述。公式用 LaTeX 纯文本。
4. **本地 OCR 优先，AI 只做快速总结**：不再让子代理读图转写（token 消耗不现实）。已装 `rapidocr 3.10.1`（PP-OCRv6 ONNX CPU，small/medium）与 `paddleocr 3.8.0 + paddlepaddle 3.3.1`（CPU）；`Windows.Media.Ocr`（`win_ocr.ps1`）保留作极速初筛。实测 p6：RapidOCR 3.10 small 7.6 s/页、medium 约 111 s/页；PaddleOCR PP-OCRv6 medium 开 MKLDNN 报错、关 MKLDNN 约 189 s/页；RapidOCR 1.4.4 9.2 s/页。本机 i5-13500H/16 GB、无 NVIDIA 独显（仅 Iris Xe/virtual display），OCR 全程 CPU，不用重型 GPU。流程改为「本地 OCR 出全文 → v4.1-flash 子代理读 OCR 文本快速产出 AI 审理总结」。
5. **审核稿配原版截图**：下一批起的审核稿每页附原版完整截图链接（`<仓库根>\.cache\v4dp\pages\<book>\pNNNN.jpg`，只读、不入库；同时给 PDF 页码）供用户对照审核。
6. **AI 审理总结**：**所有最终产出都要有 AI 审理总结**：页级 `ai_review`、实体级 `entities/ai_reviews.jsonl`、题级 `ai_info.notes`、精炼 Markdown 每节/每题的「AI 审理总结」；覆盖情况由 `tools/data_prep/validate_corpus.py` 校验。
7. **归属**：不是独立大专项，按现有方案规划方式并入；本轮先做物理试点，见效果后再改需求/路线图/架构文档。
8. **已开工**：`corpus/` 试点 v0.1 已产出主书 PDF p6（印刷 p1，推定）一页：目录（全书）、p6 转写、13 个实体（5 Source、4 KnowledgeNode、3 KnowledgeEdge、1 Question）、5 张去水印截图、20 条 AI 审理记录；通过 JSON Schema 校验、AI 审理覆盖 20/20。主书 p7/p8、答案册 p2/p3 的 OCR 初稿在工作区 `.cache/v4dp/`，待按新流程（本地 OCR → 子代理文本快速总结）出下一批审核稿后并入。
