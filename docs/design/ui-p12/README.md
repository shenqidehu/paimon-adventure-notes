# P1 / P2 效果图（手机 M-10～M-18 · 电脑 D-09～D-18）

> **状态：已批准（2027-01-01）· 已进入实现。** 用户 2027-01-01 审阅后回复「批准效果图。PC端实测：要增加对多分辨率的支持，以及接入本地数据，发布v0.1，全量推送。」并补充「先做完后再发布也行」。本目录是 S3 的 P1（第二批）与 P2（第三批）共 **19 个页面、30 张效果图**（19 张代表态 + 11 张关键状态），**经用户批准作为生产 UI 依据**，按批落地 Rust（egui / eframe）生产界面（[TASK-UI-P12-01](../../plans/TASK-UI-P12-01.md)）。本目录仍只有静态 HTML / PNG 与生成脚本，不含生产代码。

- 日期：2027-01-01
- 依据：[UI 总体方案](../ui-overall/README.md)（2026-12-30 23:26 审核通过；[screens.md](../ui-overall/screens.md)、[handoff.md](../ui-overall/handoff.md) §6 分批）；[P0 效果图](../ui-p0/README.md)（2026-12-31 获批，本批沿用其视觉与文件体例）；[TASK-S3-01](../../plans/TASK-S3-01.md)
- 接口依据：[`shared/openapi/q1-server-v1.yaml`](../../../shared/openapi/q1-server-v1.yaml)（出图时 105 paths / 154 operations；2027-01-01 收口后为 **107 paths / 156 operations**，本批设计引用的路由未变；只读未改）；下文路由省略 `/api/v1` 前缀
- 范围：**30 张独立 PNG** + 30 个可复现单页 HTML + `index.html` 可点击总览 + 本 README（审批材料）
- 声明：本项目「派蒙的冒险笔记（Paimon's Adventure Notes）」为个人非商业开源项目（发布者：提瓦特闪光，MIT），**与原神、米哈游及其关联公司无关**；不使用官方图片、Logo、角色立绘、音乐或其他官方素材。本目录图形全部为 CSS 几何与内联 SVG 原创绘制；**示例题目、知识点、人名、账号、ID、哈希、分数、时间与统计数字一律自编虚构**（人名后标「虚构」），不含真实教辅内容、真实题库、真实用户数据、个人信息与密钥。
- 本目录只放设计效果图与静态原型：未改 `docs/design/ui-overall/**`、`docs/design/ui-p0/**`、`docs/plans/STATUS.md` 或其它任何文件；未 commit / push。

## 1. 页面核对（screens.md 的 P1 / P2 是否就是这些页）

核对结果：**编号、页名一致，无 P0 重叠**。P0（M-01～M-09、D-01～D-08）已由 [ui-p0](../ui-p0/README.md) 出图并获批；本批按 `ui-overall/README.md` §3.3 的优先级列与 `handoff.md` §6 的分批：

- **手机 P1（4 页）**：M-10 星卡翻卡、M-11 热身小练、M-12 万卷库 · 题型卡、M-14 回响 · 四阶链
- **手机 P2（5 页）**：M-13 卷轴工坊 · 选题单只读、M-15 我的行囊、M-16 拍试卷 → 新星点候选、M-17 手机拍照录入（弱化）、M-18 手机待审精简决定卡（弱化）
- **电脑 P1（8 页）**：D-09 出处簿 / 出处签、D-10 教学路径配置、D-11 知识库管理、D-12 题库管理、D-14 账户与角色、D-15 任务队列、D-16 备份与恢复、D-18 全屏做题区
- **电脑 P2（2 页）**：D-13 万卷库 · 题型卡、D-17 卷轴工坊 · 选题单与四阶矩阵

共 19 个页面（手机 9 + 电脑 10），出 **30 张独立 PNG**：19 张代表态（每个页面一张）+ 11 张关键状态（7 个手机页、4 个电脑页各追加一张）。逐页见 §3。

## 2. 文件与命名

| 类型 | 位置 / 命名 | 数量 |
| --- | --- | --- |
| 手机 PNG | `mobile-<key>.png`（逻辑 390×844，@2x = **780×1688**） | 16 |
| 电脑 PNG | `desktop-<key>.png`（逻辑 1440×900，@2x = **2880×1800**） | 14 |
| 单页 HTML 原型 | 与 PNG 同名的 `.html`，自包含（内联 CSS，无脚本、无外链、无网络资源、无图片文件、无 CDN；内联 SVG 原创） | 30 |
| 总览 | `index.html`（30 张 PNG 缩略图 + P1·P2 / 关键状态徽标 + 说明 + PNG / HTML 链接；自包含 CSS） | 1 |
| 审批材料 | `README.md`（本文） | 1 |
| 样式 | `assets/design-system.css`（从 `../ui-overall/design-system.css` **原样复制**、未改值）；`assets/p12.css`（本批适配层：由 `ui-p0/assets/p0.css` 改名 `.p0-*` → `.p12-*` 后追加 P1 / P2 新组件） | 2 |
| 生成 / 自检 | `_build/ui.py`、`_build/mobile.py`、`_build/desktop.py`、`_build/desktop_p2.py`、`_build/build_pages.py`、`_build/capture.mjs`、`_build/shot_index.mjs`、`_build/pages.json`、`_build/report.json`、`_build/index-preview.png` | 10 |

`_build/` 只放生成脚本与自检产物，不是效果图本体；`.cache/ui-p12/` 是本机辅助脚本与 Edge 临时 profile（gitignored，不入库）。**单页效果以对应 PNG 与单页 HTML 为准**；`index.html`、`_build/index-preview.png` 只是总览。

命名：`<端>-<key>.html/.png`，`<key>` 为页面小写编号（`m10`、`d09`…）；带关键状态的页面用 `-<状态>` 后缀（`m10-back`、`m12-detail`、`d11-cascade`、`d17-drawer`…）。`capture.mjs` 接受 `m12-detail`、`d17`、`M-17` 等参数只重截匹配页（`d11` 不会匹配 `desktop-d11-cascade`）。

## 3. 页面索引

### 3.1 手机端 P1（4 页 · 7 张）

| 编号 · PNG · HTML | 页名 | 类型 | 内容要点 | 接口 / 数据口径 |
| --- | --- | --- | --- | --- |
| [M-10](mobile-m10.png) · [HTML](mobile-m10.html) | 星卡翻卡 | **代表态** · 正面（问题） | 专注态整屏一张卡：顶栏「退出 / 星卡 · 3 / 8 / 02:18」；1px 进度线 + 3px 金点；卡面「正面 · 问题」、来源行「题型卡 · 碰撞中的动量守恒」、自编问题「“碰撞”类题目，第一步该先看什么？」+ 提示；底部「先跳过 · 记为待记」「翻面看答案」；无 tabbar、无星点、无动效 | 无独立星卡接口：星卡由题型卡数据在客户端手工生成（`GET /question-types`、`GET /question-types/{id}`）；「星卡组」为客户端本地的概念扩展 |
| [M-10 背面](mobile-m10-back.png) · [HTML](mobile-m10-back.html) | 星卡翻卡 | **关键状态** · 背面（答案） | 翻面后：来源行「背面 · 题型卡「碰撞中的动量守恒」」；问句 + 答案「先看动量：选系统 → 判外力 → 定正方向。」；易错行（把「内力远大于外力」当成「合外力为零」；漏判地面摩擦；不先规定正方向）；依据行（题型卡 v2 · 自编示例 · 归纳依据 3 题）；底部「再翻一次」「记住了」；卡背 3px 星点 | 同上；「记住了 / 待记」计数为本地进度（概念扩展） |
| [M-11](mobile-m11.png) · [HTML](mobile-m11.html) | 热身小练 | **代表态** · 做题中 | 复用 M-08 专注外壳：顶栏「退出 / 热身小练 · 2 / 5 / 02:06」；进度线 + 3px 金点；标签「基础题 · 动量 · 限时」「不计入掌握度」；自编题：m = 1 kg 的小球以 4 m/s 水平撞墙、以 3 m/s 原路弹回，取向右为正，求动量变化量（A −7 kg·m/s 已选）；「本题草稿 · 已存本机（选 A）」+ 作答依据已存本机；底部 上一题 / 标记存疑 / 下一题 | 题目 `GET /questions?difficulty=basic`；练习会话 `POST /practice/sessions`、`POST /practice/sessions/{id}/answers` 已有；**出题策略本地**（概念扩展）；界面写明「热身小练不计入掌握度」 |
| [M-11 小结](mobile-m11-summary.png) · [HTML](mobile-m11-summary.html) | 热身小练 · 小结 | **关键状态** · 小结（4 / 5 对） | 正确率环 4 / 5；用时 03:12 · 平均 38 秒 / 题；限时 8:00；逐题 5 行对错（第 4 题错，其余对）；错题卡：2 kg 物块 3 m/s 撞墙、2 m/s 弹回，动能减少 5 J；「你答 0 J，正确 5 J」+ 错因（速度反向未带符号，把末速度当 +2 m/s）；看解析 / **加入回响**；再来一组 / 回到今日任务；底部「热身小练不计入掌握度；错题可加入回响从第 1 阶重做」 | `POST /practice/sessions/{id}/finish`（幂等，汇总对错 / 得分 / 用时）；错题「加入回响」→ `POST /echo/items`（幂等）；「再来一组」本地重开 |
| [M-12](mobile-m12.png) · [HTML](mobile-m12.html) | 万卷库 · 题型卡 | **代表态** · 列表（双索引） | 顶栏「按知识点 / 按思考方式」分段（按知识点选中）+ 搜索 +「共 6 张 · 已通过 4」；知识点筛选 chips；首张题型卡「碰撞中的动量守恒」展开（题眼信号、思考方式、AI 生成标 + 依据题号、七段详情入口、「加入选题单」）；其余 5 张按知识点分组，含草稿 / 待审状态点 + 文字；底部写明「新建 / 编辑题型卡：POST / PATCH 已实现」 | `GET /question-types`（支持 `status` / `limit` / `cursor`）、`GET /question-types/{id}`；写接口 `POST /question-types`（创建草稿）、`PATCH /question-types/{id}` 已实现（s3_content）→ 新建 / 编辑按可用绘制，不整块置灰；知识点筛选与「按思考方式」分组为客户端本地筛选（列表接口无该过滤参数） |
| [M-12 详情](mobile-m12-detail.png) · [HTML](mobile-m12-detail.html) | 万卷库 · 题型卡 | **关键状态** · 详情七段 | 七段：① 基本信息（题型名 / 别名 / 学科 / 知识点 / 思考方式 / 适用题型 / 难度区间 / 考频 / 来源 / 状态已通过 · v2 / AI 生成 + 依据）② 题眼信号 ③ 相似点 ④ 做题流程（每步 做什么 + 依据 + 易错）⑤ 易错与规范 ⑥ 典型例题与变式（带出处签、变式梯度）⑦ 我的关联（回响 2 题 · 掌握度 62% · 我的笔记 1）；底部「加入选题单 / 看我的笔记 / 就这个问」；组卷标「概念扩展」 | 同 M-12；「我的关联」为本地个人数据（概念扩展）；「加入选题单」→ `POST /selection-sheets/{id}/items`（幂等） |
| [M-14](mobile-m14.png) · [HTML](mobile-m14.html) | 回响 · 四阶链 | **代表态** · 四阶进度链 + 候选题目卡 | 顶栏「第 3 阶 / 4」；错题「碰撞中的动量守恒」echo_demo03（原题 q_demo03 · 物理 · 错因「漏判地面摩擦」· 上次 12-30）；四阶进度链：原题重现（已过）→ 改题试炼（已过）→ 同类挑战（当前，金）→ 同方法难题（未到），图例「已过阶 · 当前阶 · 未到阶」，难度 中档 → 拓展；候选 2 张：① 滑块—弹簧：动量与机械能同时守恒吗？（已勾选，难度中档，AI 生成，校验 5 / 5 通过，改动说明，五项校验 ✓，依据 变式父题 q_demo03 · variation = same_type）② 碰撞后共速的动能损失（未勾选，AI 生成 · 校验 4 / 5 未过：唯一性未过——选项 B 与 C 等价，**校验未过不可勾选**，五项校验带 ×）；第 4 阶「强基 · 清北参考」口径；「已选 1 / 2 张」+「再出 1 张 · 概念扩展」（置灰）+「加入本阶回响」 | `GET /echo/items`、`GET /echo/summary`、`POST /echo/items/{id}/advance` 已有；变式关系 `GET /questions?parent_id=…&variation_type=…` 可用。**四阶候选生成与五项校验服务端未实现**（图按「AI 生成 + 五项校验」目标态呈现，口径为「客户端本地预检 · 概念扩展」）；「加入本阶回响」对应 `advance` 的目标态 |

### 3.2 手机端 P2（5 页 · 9 张）

| 编号 · PNG · HTML | 页名 | 类型 | 内容要点 | 接口 / 数据口径 |
| --- | --- | --- | --- | --- |
| [M-13](mobile-m13.png) · [HTML](mobile-m13.html) | 卷轴工坊 · 选题单 | **代表态** · 只读清单 | 顶栏「只读」；选题单「动量守恒 · 周末小卷」sheet_demo01 · 草稿；三统计：题量 8 / 总分 46 / 限时 35′；版式 capsules（A4 / 双栏 / 空白版 / 答案另附页）；只读清单 8 行（含原错题 / 拓展标记，题号 / 题型 / 题干 / 分值 / 难度）；底部固定条「调整顺序与版式请在电脑端」+「打印 · 概念扩展」（置灰） | `GET /selection-sheets`、`GET /selection-sheets/{id}`（含条目与题目摘要，顺序即卷面顺序）；手机端只读；打印占位（服务端 `print/preview` 已有，客户端打印页待接，打印机硬件 2027-01-25 后开工） |
| [M-13 空](mobile-m13-empty.png) · [HTML](mobile-m13-empty.html) | 卷轴工坊 · 选题单 | **关键状态** · 空选题单 | 星座线稿 +「这张选题单还是空的」+ 说明「在万卷库或题库里点「加入选题单」，或到电脑端卷轴工坊拖拽调序、设版式」+「去万卷库挑题 / 回今日任务」；空态时仍可做的事：在电脑端新建选题单 / 调整顺序与版式（请在电脑端）、打印入口本轮不做；「空态不写「敬请期待」；没有的东西就写现状与下一步去哪做」 | 同上（`GET /selection-sheets/{id}` 空条目） |
| [M-15](mobile-m15.png) · [HTML](mobile-m15.html) | 我的行囊 | **代表态** · 总览 | 行囊总览「17 件 · 进度 +4」+ 下一里程碑提示；三统计：已解决错题 9 / 已攻克题型 4 / 点亮星点 12；已解决错题（可取出复测）3 行：碰撞中的动量守恒（已解决 12-31 22:10）、滑块—弹簧的最大弹性势能（12-30）、板块模型中的相对位移（12-29），每行「取出复测」；已攻克题型 4 张 chips；最近解锁里程碑时间线；底部「复测错了自动回回响」 | 纯个人数据（本地档案 / 个人库，`ownership=personal`），无专属接口；「取出复测」为本地动作 |
| [M-16](mobile-m16.png) · [HTML](mobile-m16.html) | 拍试卷 → 新星点候选 | **代表态** · 切题结果 + 勾选留用 + 归属建议 | 顶部「自编示例 · 3 题 · 已勾选 2」+ mock 标（识别器 mock · 置信度 0.00 · 切题与框选先人工确认）；切题结果 3 题：2 题已勾选、1 题未勾选；每题给知识点归属建议 chips（含 1 个新星点候选「弹簧—滑块模型」）；底部写明「候选只写个人库、确认前不写总库；总库改动走把关台」 | 录入管线：`POST /assets` → `POST /ingest/batches` → `POST /ingest/batches/{id}/pages` → `POST /ingest/pages/{id}/recognize`（mock，真实切题与 OCR 未实现）；归属建议为本地演示；总库改动走 `POST /reviews/{target_type}/{target_id}/submit` |
| [M-16 落图](mobile-m16-map.png) · [HTML](mobile-m16-map.html) | 拍试卷 → 新星点候选 | **关键状态** · 新星点候选落图 | 星图局部：2 个候选「弹簧—滑块模型」「碰撞中的能量损失」以虚线金圈 +「新」标出，虚线金边连到相邻星点（动量守恒 / 机械能守恒）；下方 2 张候选卡：来源（第 2 题「滑块—弹簧」/ 第 1 题「碰撞共速」）、归属建议（动量守恒 0.58 / 反冲 0.33；动量守恒 0.62 / 机械能守恒 0.21）、忽略 / 先放个人库 / 确认加入个人星图；顶部「候选只在个人库：虚线金圈 +「新」。确认前不写入总库；总库改动走「提交把关台」」 | 星图读取 `GET /knowledge-nodes`、`GET /knowledge-edges`；候选落图与确认入个人星图属本地个人库（概念扩展），不写总库；总库改动走把关台 |
| [M-17](mobile-m17.png) · [HTML](mobile-m17.html) | 手机拍照录入（弱化） | **代表态** · 批次 + 3 页 + 五值状态 | 批次「周末错题整理（12-31）」+ 新建批次；mock 标（识别器：mock · 置信度 0.00，当前为占位识别器，文本需人工校对）；3 页：第 1 页 recognized（100%，3 条，去校对）、第 2 页 200 内容相同已复用（3 条）、第 3 页 recognizing（同步识别中）；批次进度 2 / 3；五值状态说明（queued / recognizing 为概念扩展）；「拍下一张」 | `POST /assets`（201 新 / 200 内容相同已复用，内容寻址）、`POST /ingest/batches`、`GET /ingest/batches`、`POST /ingest/batches/{id}/pages`、`POST /ingest/pages/{id}/recognize`（同步，可插拔 mock 识别器）；识别仍为 mock |
| [M-17 失败](mobile-m17-fail.png) · [HTML](mobile-m17-fail.html) | 手机拍照录入（弱化） | **关键状态** · 识别失败（failed）+ 重试 | 第 3 页 failed：上传已完成（1.4 MiB · sha256 2b9c…41d7 · 原始资产仍保留）；`RECOGNITION_FAILED（500）`「识别服务返回空结果，本页未生成条目；已识别出的草稿仍在本机」；重试识别（只重试该页）/ 重新拍摄 / 去校对第 1 页；其它页面不受影响（第 1 页 recognized 3 条；第 2 页 200 内容相同已复用 3 条）；底部「失败原因原样显示错误码；不显示堆栈、不假装成功。识别器仍为 mock，置信度 0.00」 | `POST /ingest/pages/{page_id}/recognize` 只对失败页重试，不重复上传资产；成功后该页变为 recognized，可继续「去校对」 |
| [M-18](mobile-m18.png) · [HTML](mobile-m18.html) | 手机待审精简决定卡（弱化） | **代表态** · 常规（admin · 阿星，非提交人） | 一条一卡：`question` 徽标 + 待审、v2 · 12-31 22:10；q_2b7e…c09f · 提交人 小光（member）· 非当前账号；**摘要待补**（`GET /reviews/pending` 只回 target_type / target_id / status / version / updated_at，不回标题）；出处签「A 级 · 自编示例 · 已核验」；审核版本 v2（审计链维护）/ 版次 自编示例 · 第 2 版（TEXT 版次串）；三按钮：通过（主）/ 驳回 / 看详情；提示「修改后通过」「存疑下架」不在手机端（留给电脑端把关台）；常驻规则 4 条；上一条 / 下一条 | `GET /reviews/pending`、`POST /reviews/{target_type}/{target_id}/decide`；仅 admin 可决定；审核人不能是提交人 |
| [M-18 自审](mobile-m18-selfreview.png) · [HTML](mobile-m18-selfreview.html) | 手机待审精简决定卡（弱化） | **关键状态** · 自审（通过 / 驳回置灰） | 当前账号是提交人：「通过 / 驳回」置灰，写明 `SELF_REVIEW_FORBIDDEN` 与「需另一位管理员审核」；「看详情」保持可点 | 同上；服务端返回 `SELF_REVIEW_FORBIDDEN` |

### 3.3 电脑端 P1（8 页 · 11 张）

| 编号 · PNG · HTML | 页名 | 类型 | 内容要点 | 接口 / 数据口径 |
| --- | --- | --- | --- | --- |
| [D-09](desktop-d09.png) · [HTML](desktop-d09.html) | 出处簿 / 出处签 | **代表态** · 列表 + 详情 + 出处签小组件 | 三栏：左 出处列表（等级 A / B / C 与来源类型筛选，个人库 / 总库 scope，共 12 条 · 自编示例，选中 src_demo02 · 待审）；中 详情（来源名称、来源类型 textbook · 教材、locator 六子字段一起画、空值写「—」、retrieved_at「—（非网络获取）」、reviewed_by「—（未审核）」、状态待审、许可与使用范围）；**状态待审 → 总库（global）选项置灰并写 422 `USAGE_SCOPE_NOT_ALLOWED`**；核验记录只读、只可「追加核验记录」（方式 / 结果 / 备注）；右 出处签小组件（三处复用同一份数据）+ AI 标注 + 用户上传打码（录入时已切掉，不提供显示原文）；底部口径：A / B 级逐条验算，C 级只作线索 | `POST / GET / PATCH / DELETE /sources`、`GET /sources/{id}`、`POST /sources/{id}/verifications`；`SOURCE_NOT_FOUND 404`、`EMPTY_UPDATE 400`、`USAGE_SCOPE_NOT_ALLOWED 422`；核验记录只追加（无编辑 / 删除接口） |
| [D-10](desktop-d10.png) · [HTML](desktop-d10.html) | 教学路径配置 | **代表态** · 规则编辑 + 本地预览 + apply 结果 | 左：册次规则 4 条（R1 选必一「一阶段样板」normal；R2 必修三 skip「学校跳过；前置待补」；R3 必修三 skip「重复规则」+ 行内警告「与上一条同册次，后者生效：本条覆盖 R2（同为 skip，结果不变）」；R4 选必二 pending「需先补修必修三」）；节点覆盖 3 条（N1 带电粒子电场加速 normal「覆盖 必修三 skip → normal（先补）」；N2 反冲 pending「覆盖 选必一 normal → pending（拓展）」；N3 单摆 skip「覆盖 选必一 normal → skip（实验不作要求）」），带「优先」标。右：本地预览（`POST /teaching-paths/{id}/apply-preview` 只读；保留口径文案「本地计算，以应用结果为准」；3 变更 / 3 不变；normal / skip / pending 三态）；apply 结果（`POST /teaching-paths/{id}/apply` 单事务 · 写审计；applied 3 / unchanged 3；再次 apply「无需变更（幂等）applied=0」） | `GET /teaching-paths`、`GET /teaching-paths/{id}`、`PATCH /teaching-paths/{id}`、`POST /teaching-paths/{id}/apply-preview`、`POST /teaching-paths/{id}/apply`；节点优先于册次规则 |
| [D-11](desktop-d11.png) · [HTML](desktop-d11.html) | 知识库管理 | **代表态** · 节点列表 + 详情编辑 + 关系 | 左：筛选 7 项（学科 / 学段 / 类型 / 教学路径 / 状态 / 父节点 / 仅根节点）+ 游标分页；节点表 9 行（名称 · ID · 类型 · 版本 / 教学路径 / 状态点 + 文字，选中「动量守恒」kn_demo03 · 知识点 · v3）；「环检测与级联口径」卡（`SELF_LOOP_EDGE 422`、`SELF_PARENT 422`、`PARENT_CYCLE 422`、`KNOWLEDGE_EDGE_EXISTS 409`、`KNOWLEDGE_NODE_HAS_CHILDREN 409`；关系 6 类；prerequisite 的 from 是 to 的前置；删除口径）。右：详情与编辑（名称 / 节点类型 / 学科·学段 / 教学路径 normal·skip·pending / 父节点 / 简介备注），**编辑表单不画状态字段**，只读徽标「已通过 v3 · 状态只能经把关台流转；PATCH 带 status → 422」；关系列表 5 条（prerequisite ×3、contains、method_related），每条给 from → to 与语义、可删除；添加关系行（from / relation_type / to / 添加关系）；「保存修改」「删除节点…」 | `GET / POST / PATCH / DELETE /knowledge-nodes`、`GET /knowledge-nodes/{id}`、`GET / POST / PATCH / DELETE /knowledge-edges`（`?from_node_id=&to_node_id=`）；`GET /knowledge-nodes/{id}/summary-card` 已有（本页只编辑节点字段，知识总结卡正文不在本页编辑）；`INVALID_FILTER 422`、`KNOWLEDGE_NODE_NOT_FOUND 404` |
| [D-11 级联](desktop-d11-cascade.png) · [HTML](desktop-d11-cascade.html) | 知识库管理 | **关键状态** · 删除确认（无子节点 → 级联 3 条关系边） | 选中「反冲」（无子节点）→ 删除确认弹窗：列出将被级联删除的 3 条关系边；弹窗与说明同时写明有子节点情形：**409 `KNOWLEDGE_NODE_HAS_CHILDREN`，节点与子节点都保留、不删任何数据** | `DELETE /knowledge-nodes/{id}`：有子节点 409 且全部保留；无子节点删除成功，相关关系边由外键 `ON DELETE CASCADE` 自动删除 |
| [D-12](desktop-d12.png) · [HTML](desktop-d12.html) | 题库管理 | **代表态** · 列表 + 详情编辑 + 变式父题链 | 左：筛选 7 项（学科 / 题型 / 难度 / 状态 / 归属 / 知识点 / 变式类型）+ 题目表 7 行（选中 q_demo05「AI 生成 · 已通过 · 变式子题 · 改题」；另有父题 q_demo03 · 3 子题、子 q_demo04 同类型题、草稿 q_demo06、待审 q_demo07 等）；「严格子模型与错误码」：`QUESTION_NOT_FOUND 404`、`QUESTION_DUPLICATE 409`、`QUESTION_HAS_VARIANTS 409`、`SELF_VARIATION 422`、`VARIATION_CYCLE 422`、`INVALID_VARIATION 422`、`EMPTY_UPDATE 400`，严格子模型 / 变式约束口径。右：q_demo05 详情（归属个人 · 阿星（虚构）；题干 · 答案 (1) v = 1.5 m/s (2) E_p = 4.5 J · 解析 · 知识点 / 思考方式 · 出处签（自编示例 A 级）· content_hash · 版本 v1）；变式卡（父题 q_demo03 ──改题──▶ 本页 q_demo05；parent_id / variation_type modified / 改动说明：m₂ 由 1 kg 改为 2 kg，设问改为求最大弹性势能；父题链深度 1 层；无子题 · 可删除）；评分细则卡（rb_demo02 · 8 分 · 5 采分点 · 已人工审核 · 绑定 v2）；AI 信息卡（generated=true · 依据父题 q_demo03 · 提示词模板 variant-v1 · 人工复核通过）；状态与留痕卡 | `GET /questions`、`GET /questions/{id}`、`POST /questions`、`PATCH /questions/{id}`、`DELETE /questions/{id}`；严格子模型口径（显式提供 stem / analysis / rubric / variation / ai_info 时 required 子字段必须齐全，缺一 422；省略整个对象才用默认工厂）；`content_hash` 由服务端计算、客户端只读 |
| [D-12 重复](desktop-d12-duplicate.png) · [HTML](desktop-d12-duplicate.html) | 题库管理 | **关键状态** · 内容重复 409 | 保存被拒弹窗：与已有题目 q_demo01 内容重复；给出 `existing_id`、双方 `content_hash`、重复字段与处理动作（返回修改 / 对比差异 / 查看已有题目） | `409 QUESTION_DUPLICATE`（`details.existing_id`）；`content_hash` 服务端权威 |
| [D-14](desktop-d14.png) · [HTML](desktop-d14.html) | 账户与角色 | **代表态** · 账号列表 + 当前登录 + 权限说明 | 三栏：左 4 个账号（admin 1 / member 3；角色由注册顺序决定：首个 admin，其余 member；改角色 / 删账号没有接口 → 置灰并写「接口未开放」）；中 当前登录 阿星（admin · 在线 · Bearer 会话有效至（示意时间））+ 登出；右 权限表（decide / archive 仅 admin；自审 `SELF_REVIEW_FORBIDDEN`；备份仅 admin）+ 口径冲突提示：设计方案 v0.5 写「全员管理员」，与服务端「首个 admin + 其余 member」不一致 → **按服务端实现，待口径裁决（总体方案 §9 开放问题 1）** | `POST /auth/register`、`POST /auth/login`、`POST /auth/logout`、`GET /auth/me`；会话列表 / 改角色 / 删账号无接口（置灰） |
| [D-15](desktop-d15.png) · [HTML](desktop-d15.html) | 任务队列 | **代表态** · 过滤 + 5 状态 + 失败详情 | 左：状态过滤（全部 7 / queued 1 / running 1 / done 2 / failed 2 / cancelled 1）+ 类型筛选；任务表 7 行覆盖 5 状态、4 种类型（ingest.recognize / print.render / grading.finalize）：job_demo01 queued（取消可点）、job_demo02 running（取消）、job_demo03 done、job_demo04 failed 3 / 3（重试）、job_demo05 failed 3 / 3（重试）、job_demo06 cancelled（终态无操作）、job_demo07 done；行内规则：取消仅 queued / running 可点（终态 → 409 `JOB_NOT_CANCELLABLE`），重试仅 failed 可点（409 `JOB_NOT_RETRYABLE`），失败重试指数退避（第 1 次 base，第 2 次 2×base），幂等键；「状态与进度口径」卡：进度百分比、并发上限可视化 = **概念扩展**（服务端未实现），本页只画状态 + 尝试次数。右：job_demo04 详情（failed · ingest.recognize · 尝试 3 / 3（max_attempts=3，已达上限）· 失败原因脱敏截断 500 字，示例 86 / 500 字、不含堆栈与请求头；重试主按钮 + 取消置灰） | `GET /jobs`、`GET /jobs/{id}`、`POST /jobs`（支持幂等键）、`POST /jobs/{id}/cancel`、`POST /jobs/{id}/retry`；JobWorker 指数退避；失败原因脱敏、截断 500 字、不显示堆栈 |
| [D-16](desktop-d16.png) · [HTML](desktop-d16.html) | 备份与恢复 | **代表态** · 备份列表 + 校验 / 演练 + HTTP 受控恢复 + CLI 回滚口径 | 左：备份列表 5 行（q1-backup-v1 · 时间 / 大小 / sha256 前 8 位 · 校验状态；校验失败的行「恢复」置灰并写明原因，不把 200 当通过）；备份内容 counts；只读演练（drill · 只读源）通过。右：HTTP 受控恢复（`POST /backups/restore`：只写 `restore/<target_name>`，**不覆盖运行库**；`confirm=RESTORE` 必填）；本机 CLI 恢复（固定文案「目标已存在先写 `.pre-restore-<ts>`，失败自动回滚」）；失败与回滚口径；最近记录 | `POST /backups`、`GET /backups`、`POST /backups/verify`（备份损坏仍 200 + `valid=false`，界面按 valid 显示成功 / 失败）、`POST /backups/restore`（仅 admin，`confirm=RESTORE`，只写 `<db_path.parent>/restore/<target_name>`，响应不返回绝对路径 / 整库内容 / 密钥） |
| [D-18](desktop-d18.png) · [HTML](desktop-d18.html) | 全屏做题区 | **代表态** · 做题中 | **无侧栏导航、无标题栏**：顶栏「F11 退出」+ 题号条（已答 / 当前存疑 / 未答）+ 计时；760px 做题列：题目标签、自编且物理自洽的题干（已验算）、作答草稿已存本机、底部动作；右侧可折叠计时侧栏（Tab，展开态：题号状态 + 快捷键）；底部快捷键提示条 | `POST /practice/sessions`、`GET /practice/sessions/{id}`、`POST /practice/sessions/{id}/answers`、`POST /practice/sessions/{id}/finish`（幂等）；作答与计时草稿存本机 |
| [D-18 交卷](desktop-d18-confirm.png) · [HTML](desktop-d18-confirm.html) | 全屏做题区 | **关键状态** · 交卷确认 | 交卷确认弹窗：已答 7 题、1 题存疑（第 5 题）、2 题未作答（第 9、10 题）；说明交卷后汇总对错 / 得分 / 用时并生成批阅笺；继续作答 / 仍要交卷 | `POST /practice/sessions/{id}/finish`（幂等）；交卷后汇总对错 / 得分 / 用时并生成批阅笺（目标态） |

### 3.4 电脑端 P2（2 页 · 3 张）

| 编号 · PNG · HTML | 页名 | 类型 | 内容要点 | 接口 / 数据口径 |
| --- | --- | --- | --- | --- |
| [D-13](desktop-d13.png) · [HTML](desktop-d13.html) | 万卷库 · 题型卡 | **代表态** · 表格 + 详情七段 | 左：题型卡表格 6 张（题型名 / 知识点 / 思考方式 / 难度 / 考频 / 掌握度 / 状态点 + 文字；已通过 4、草稿 1、待审 1）+「按思考方式聚类」卡（双索引另一维）+ 空结果口径（写「没有符合条件的题型卡」与可做的下一步）；右：详情七段（基本信息 / 题眼信号 / 相似点 / 做题流程 / 易错与规范 / 典型例题与变式 / 我的关联）+ AI 归纳依据 + 「新建 / 编辑 / 加入选题单」 | `GET /question-types`（只支持 `status` / `limit` / `cursor`）、`GET /question-types/{id}`；`POST /question-types`（创建草稿）、`PATCH /question-types/{id}`（更新草稿）已实现（s3_content）；学科 / 难度筛选、「按思考方式聚类」、「我的关联 / 掌握度」为客户端本地聚合（概念扩展） |
| [D-17](desktop-d17.png) · [HTML](desktop-d17.html) | 卷轴工坊 · 选题单与四阶矩阵 | **代表态** · 选题单 + 四阶矩阵 | 左：选题单清单 8 行（拖拽手柄 / 序号 / 题型 / 题干 / 分值 / 难度 / 移除；含原错题、拓展标记；sheet_demo01「动量守恒 · 周末小卷」· 8 题 · 46 分 · 35 分钟 · draft）；「拖拽调序 · **概念扩展**（现状：加入时指定 order 插入；移除后顺序自动压缩）」；「＋ 从题库加入」；版式参数（占位 · 随打印模板：纸型 A4 / 双栏 / 留白 标准 / 空白版 / 答案另附页 / 限时 35 分钟 / 难度 2 / 5 / 1）；A4 预览与打印模板 · 占位（本轮不画假预览；打印机硬件 2027-01-25 后开工；服务端 print/preview 已有，客户端打印页待接）。右：四阶重做矩阵 3 道错题 × 4 阶 = 12 格（一阶 原题重现 / 二阶 改题试炼 / 三阶 同类挑战 / 四阶 强基 · 清北参考）；每格：状态（沿用原题 · 5/5 已选或可选；已生成 · 5/5；校验未过 · 4/5 或 3/5 不可勾选并写未过项；生成失败 · 可单格「重试」；生成中 · 本地；未生成）+ 五项校验 mini 标（答案验算 / 唯一性 / LaTeX / 去重 / 超纲）+ 勾选框（✓ 已选 / 未选 / × 不可勾选）；批量条「已选 5 格 · 覆盖 2 道错题 · 预计 31 分 · 每格 1 题」+ 清空选择 / 批量重试失败格 / 生成所选 · 概念扩展 / 加入本卷 · 需先入库；说明条：四阶生成与五项校验在客户端本地生成与预检 · **概念扩展**（服务端未实现），矩阵为自编演示数据，勾选只表示「排入本卷」、不改变题目审核状态 | `GET /selection-sheets`、`GET /selection-sheets/{id}`、`POST /selection-sheets/{id}/items`（省略 order 追加末尾；给出则插入到该位置）、`DELETE /selection-sheets/{id}/items/{question_id}`（其后条目顺序自动压缩）、`PATCH /selection-sheets/{id}`（标题 / 状态）、`POST /selection-sheets/{id}/assemble`（只读：分组 + 题量 + 总分估计）；**四阶生成 / 五项校验 / 任意重排（拖拽调序）服务端未实现 → 概念扩展**；打印模板与 A4 预览占位 |
| [D-17 抽屉](desktop-d17-drawer.png) · [HTML](desktop-d17-drawer.html) | 卷轴工坊 · 选题单与四阶矩阵 | **关键状态** · 单格展开抽屉（二阶改题 · 五项校验 5/5） | 右侧 470px 抽屉「滑块—弹簧模型 · 二阶改题」：生成状态（已生成 · 5/5）、五项校验逐条结果（答案验算 ✓ / 唯一性 ✓ / LaTeX ✓ / 去重 ✓ / 超纲 ✓）、改动说明、AI 生成题目草案 + 答案（v = 1.5 m/s、E_p = 4.5 J）、来源与留痕（未入库；勾选只排入本卷）、重试本格 / 丢弃 / 取消选择 | 同 D-17（概念扩展）；抽屉左侧矩阵保持可见 |

## 4. 设计说明

### 4.1 与 P0 / 总体方案的一致性

- **token 不改值**：`assets/design-system.css` 每次生成时从 `../ui-overall/design-system.css` 原样复制；`assets/p12.css` 只做独立成图的适配（固定画布、状态栏三段式、1440×900 紧凑排版）与 P1 / P2 新组件（`.starcard.big`、`.chk`、`.steps4`、`.checks5`、`.modal`、`.drawer-d`、`.mx / .cell` 矩阵、`.tbl.xs`、全屏做题区等），类名统一 `.p12-m` / `.p12-d` 前缀，不新增主色。
- **视觉语言**：沿用 P0 已获批的深蓝星空（`--bg-0/1/2`）、四角星芒、星座连线、星点、金 / 天蓝 / 淡紫 / 奶白；标题 `--serif`、正文 `--sans`、数字与 ID `--mono`。
- **手机端**：沿用 P0 流水线（状态栏三段式：时间 ·「总体方案 · 2026-12-30 审核通过」· 档案状态）；常规页保留 tabbar 与中央「拍」（M-12、M-13、M-14、M-15、M-16）；**专注态**（M-10 正 / 背、M-11 做题中）无 tabbar、无 shot、无星点、无动效，金色只用于 1px 进度线上的 3px 金点与小面积描边 / 主按钮。
- **电脑端**：沿用 P0 的「控制中心」窗体外壳——titlebar（左「派蒙的冒险笔记 · 控制中心 · 页名」，右「P1 / P2 效果图 · 待审批」pill + `1440×900` + 已连接服务端）、P0 的 18 项侧栏导航与分组、底部 statusline（左：本地档案 · 已连接服务端 / 选中对象 / 口径提示；右：总体方案审核标注）。**电脑端无仿书页特效**：D-13、D-17 同为面板 / 表格 / 矩阵，不画纸页底纹、页码、卷角或装订阴影。
- **两端不做同构**：手机是单列卡片流 / 专注全屏 / 底部动作条；电脑是列表 + 详情 + 辅助栏的控制台或矩阵工作区。同一主题两端不互相拷贝布局（如 M-12 是移动卡片流，D-13 是表格 + 右侧详情；M-13 只读清单，D-17 是清单 + 矩阵 + 抽屉）。
- **自编数据**：全部题目、人名（阿星、小光、阿澈、老周，均标「虚构」）、账号、ID（`q_demo01…`、`qt_demo01`、`kn_demo0x`、`job_demo0x`、`src_demo0x`、`sheet_demo01`、`echo_demo03` 等）、哈希、分数、时间、统计均为自编演示，与真实库统计脱钩。物理题已手算自校验：M-11 热身题 p₀ = +4、p = −3 → Δp = −7 kg·m/s；M-11 小结动能减少 5 J；D-12 / M-14 变式题 m₂ = 2 kg → v = 1.5 m/s、E_p = 4.5 J。

### 4.2 状态、色彩与文案规范

- **状态不只靠颜色**：所有状态 = 圆点 + 文字（`● 已通过`、`● 待审`、`● 草稿`、`○ 已取消`、`● 失败`、`● 排队`…）；矩阵格写文字状态（沿用原题 / 已生成 / 校验未过 / 生成失败 / 生成中 / 未生成）；勾选框用 ✓ / × / 空白三态；置灰项写明原因（「校验未过，不可勾选」「接口未开放」「概念扩展」「需先入库」）。
- **金色预算**：每屏主操作最多一处金渐变（如「加入本阶回响」「加入本卷」「通过」「仍要交卷」）；手机专注态金色仅 3px 点 / 小描边；警示用 `--warn` 橙或 `--danger` 红，不与金色混用。
- **错误码写中文说明**：错误码原样（`RECOGNITION_FAILED（500）`、`SELF_REVIEW_FORBIDDEN`、`QUESTION_DUPLICATE 409`、`KNOWLEDGE_NODE_HAS_CHILDREN 409`、`USAGE_SCOPE_NOT_ALLOWED 422`、`JOB_NOT_CANCELLABLE 409`、`JOB_NOT_RETRYABLE 409` 等）后跟中文原因与下一步；不显示堆栈、不假装成功。
- **三种固定说法**（沿用总体方案口径）：
  1. **接口未开放**：服务端没有对应接口（如改角色 / 删账号 / 会话列表）。
  2. **概念扩展**：产品设计提到、但当前 S3 服务端尚未实现，由客户端本地演示或预检的能力（四阶生成与五项校验、星卡组、进度百分比 / 并发上限、任意重排、打印 / A4 预览等）。
  3. **现状仅支持…**：服务端已有但能力有限（如「现状仅支持对已通过内容下架」「恢复只写 `restore/`，不覆盖运行库」「核验记录只追加」）。
- **动效**：单页 HTML 可保留 CSS 过渡，本批 PNG 为静态代表帧；M-10 / M-11 专注态不放动效。P0 批复 Q6 的口径（未出图状态在实现时补齐并全部加动画）在 P1 / P2 实现阶段沿用。
- **效果图标注**：手机状态栏中段「总体方案 · 2026-12-30 审核通过」、电脑 statusline 右端同句、电脑 titlebar 右「P1 / P2 效果图 · 待审批」pill——均为**效果图标注**，落地生产 UI 时移除（手机无标题栏故无该 pill）。

## 5. 与 screens.md / handoff 的偏差、口径说明与待确认

逐条列出。总体原则与 P0 相同：不改 token 值、不改主色、不做页面同构、不画仿书页特效、**不把没实现的能力画成可用**（只按目标态展示并标「概念扩展」）。

1. **编号与分批**：与 `ui-overall/README.md` §3.3、`handoff.md` §6 一致，无 P0 重叠，无遗漏页。
2. **M-12 / D-13 题型卡写接口（待确认 Q1）**：screens.md 旧口径是「无 CRUD API → 列表与详情整块置灰写「接口未开放」」；S3 已补 `POST /question-types`（创建草稿）与 `PATCH /question-types/{id}`（s3_content），`GET /question-types`、`GET /question-types/{id}` 就绪。按 P0 批复 Q1「已落地能力按就绪开放」，列表 / 详情正常展示，新建 / 编辑按钮按可用绘制，不再整块置灰。列表接口只支持 `status` / `limit` / `cursor`：学科 / 难度 / 知识点筛选与「按思考方式聚类」在客户端本地做（视为概念扩展的显示层）。
3. **D-10（待确认 Q1）**：`POST /teaching-paths/{id}/apply-preview` 已实现 → 右栏「本地预览」写明接口已接，同时保留固定口径文案「本地计算，以应用结果为准」；apply 结果含幂等（再次 apply 得 `applied=0`）。
4. **D-16 备份 / 恢复双模式（待确认 Q2）**：screens.md 写「无 HTTP API，界面写明走本机 CLI」；S3-Ops 已有 HTTP 备份接口（`POST /backups`、`GET /backups`、`POST /backups/verify`、`POST /backups/restore`；仅 admin）。本图做「HTTP 受控恢复 / 本机 CLI」两模式：HTTP 遵循服务端真实语义（`confirm=RESTORE`，只写 `<db_path.parent>/restore/<target_name>`，**绝不覆盖运行库**）；本机 CLI 保留 screens.md 固定文案「目标已存在先写 `.pre-restore-<ts>`，失败自动回滚」作离线兜底。
5. **D-11 删除与级联（待确认 Q1）**：服务端有子节点时删节点返回 409 `KNOWLEDGE_NODE_HAS_CHILDREN` 且节点与子节点全部保留；仅无子节点可删并外键级联删关系边。`d11-cascade` 用「反冲」（无子节点）演示级联 3 条关系边，弹窗同时写明有子节点情形。
6. **M-18 自审与按钮（待确认 Q3）**：screens.md 写自审「三个按钮置灰」，本图解释为仅「通过 / 驳回」置灰（写明 `SELF_REVIEW_FORBIDDEN` 与「需另一位管理员审核」），只读「看详情」保持可点；「修改后通过」「存疑下架」不在手机端（底部注明留给电脑端，存疑下架为概念扩展 / 现状仅对已通过内容下架）。
7. **M-14 四阶候选（待确认 Q4）**：四阶候选生成与五项校验服务端未实现（s3_d 的 echo 只有 add / items / patch / advance / summary）→ 图中候选以「AI 生成 + 五项校验」目标态呈现，按「客户端本地预检 · 概念扩展」口径标注；「再出 1 张 · 概念扩展」置灰；校验未过的候选项禁选并写明未过项。
8. **M-10 星卡来源（待确认 Q4）**：无独立星卡接口；星卡内容由题型卡数据在客户端手工生成，来源行写「题型卡 · 碰撞中的动量守恒」，不整卡置灰；「星卡组」为本地概念扩展。
9. **M-15**：纯个人数据（本地档案 / 个人库，`ownership=personal`），无专属接口。
10. **M-17 识别状态（待确认 Q4）**：识别仍为 mock（置信度 0.00 固定标注）；`queued` / `recognizing` 在同步识别下不停留，五值状态按目标态画全并标「概念扩展」；失败页原样显示 `RECOGNITION_FAILED（500）`，保留原始资产、单页重试。
11. **D-17 四阶矩阵与打印（待确认 Q4）**：四阶生成与五项校验未落服务端 → 标「客户端本地生成与预检 · 概念扩展」，矩阵内容为自编演示数据；失败格单格重试、校验未过禁选（写原因）；A4 预览 / 打印模板 / 版式参数为占位（打印机硬件 2027-01-25 后开工；服务端 `print/preview` 已有，客户端打印页待接）；`selection-sheets` 的 CRUD、items 加入 / 移除、`assemble`（只读）已实现；**任意重排（拖拽调序）无接口 → 概念扩展**，现状只有：加入时指定 `order` 插入、移除后后续顺序自动压缩。
12. **D-18 全屏做题区**：全屏无侧栏无标题栏，760px 列；对应 `practice/sessions` 系列接口（创建 / 作答 / 交卷 finish 幂等）；答题草稿存本地。
13. **D-14 角色口径（待确认 Q5）**：设计方案 v0.5「全员管理员」与服务端「首个 admin + 其余 member」不一致 → UI 按服务端实现并标「待口径裁决（总体方案 §9 开放问题 1）」；改角色 / 删账号 / 其它会话列表无接口 → 可见但置灰并写「接口未开放」。
14. **D-15 进度可视化**：进度百分比、并发上限可视化 = 概念扩展（服务端未实现）；取消仅 queued / running、重试仅 failed；失败原因脱敏截断 500 字（示例 86 / 500）。
15. **D-09**：`sources` 6 条路由 + 追加 verifications 均已就绪；核验记录只读、只追加；总库（global）选项在状态非「已通过」时置灰并写 422 `USAGE_SCOPE_NOT_ALLOWED`；用户上传打码「录入时已切掉」，不提供显示原文。
16. **M-11 热身小练**：复用 M-08 专注外壳；题目来自 `GET /questions?difficulty=basic`（`practice/sessions` 已有），出题策略本地；界面写明「热身小练不计入掌握度」；错题可加入回响。
17. **M-11 小结 / D-18 交卷生成批阅笺**：`POST /practice/sessions/{id}/finish` 已有（幂等），「生成批阅笺」按目标态标注。
18. **密度微调**：手机 M-12 详情七段内容长，为落在 390×844 内只收紧行距与内边距（`.compact`），不改字号基调；电脑 1440×900 内表格 / 清单降半档到 11–12.5px，正文基调仍是 14.5px。
19. **接口核对**：页面里引用的路由已对照 OpenAPI（154 ops）逐条核对；出图前发现 D-17 原先把调序写成 `PATCH /selection-sheets/{id}/items`（服务端不存在），已改为现状 + 概念扩展口径并重截。D-18、M-17 等处以「概念扩展 / 目标态」标注的除外。

**待用户拍板（请回复 Q1–Q6；推荐项在前）**

- **Q1（能力开放口径）**：M-12 / D-13 题型卡写接口、D-10 apply-preview、D-09 出处簿、D-11 删除与级联按服务端已实现能力开放（不再按 screens.md 旧文案置灰）——推荐：**确认**（与 P0 批复 Q1 同口径）。
- **Q2（D-16 恢复模式）**：保留「HTTP 受控恢复（写 `restore/<target_name>`，不覆盖运行库）+ 本机 CLI（`.pre-restore-<ts>` 回滚）」两模式并列——推荐：**两种都保留**，HTTP 为主、CLI 作离线兜底；若只想要 CLI，请告知。
- **Q3（M-18 自审与手机端按钮）**：自审只置灰「通过 / 驳回」，保留「看详情」可点；手机端不放「修改后通过」「存疑下架」——推荐：**确认**。
- **Q4（概念扩展的展示深度）**：M-14 四阶候选、M-10 星卡、M-17 五值状态、D-17 四阶矩阵与调序、D-15 进度可视化等，把服务端未实现的能力按「目标态 + 概念扩展」标注画出——推荐：**接受按目标态展示并标注**（便于一次审全设计）；若要求严格画成置灰不可用，请告知，我再出一版全置灰。
- **Q5（D-14 角色口径）**：UI 按服务端「首个 admin + 其余 member」实现并标「待口径裁决」——推荐：**确认按服务端**，全员管理员与否由总体方案后续裁决。
- **Q6（未出图状态）**：本批 30 张之外的次要状态（见 §6）是否按 P0 Q6 同口径——批准后在生产 UI 实现时补齐并加动画，不单独补图？推荐：**同 P0**。

## 6. 未出图状态（批准后按总体方案口径在实现中补齐）

- **M-10**：本组 8 张翻完 / 全部记住后的完成小结；「先跳过」累计后的待记态。
- **M-11**：出题中（加载）；最后一题交卷前；「再来一组」的新一组首题。
- **M-12**：空结果（无匹配题型卡）；「按思考方式」索引的列表画面（主图只画按知识点索引 + 详情七段单出）。
- **M-13**：多张选题单的列表 / 切换态（主图是单张详情与空态）。
- **M-14**：四阶全部通过 →「移入我的行囊」完成态（仅以说明文字交代）；「再出 1 张」结果态。
- **M-15**：各统计内页（已攻克题型 / 点亮星点 / 里程碑）单独展开；空行囊。
- **M-16**：切题失败 / 无候选；归属建议的手动修改态。
- **M-17**：`queued`；上传中（进度 < 100%）；整页识别中骨架。
- **M-18**：非 admin（403）被拒态；下一条为空（队列到底）；多条待审的列表态（主图为单条一卡）。
- **D-09**：无独立的小组件页（三处复用已在主图右栏预览）；删除出处确认。
- **D-10**：新建教学路径；删除确认；校验错误反馈态。
- **D-11**：新建节点 / 新建关系表单；`INVALID_FILTER 422` 反馈。
- **D-12**：新建题目表单；删除被拒（`QUESTION_HAS_VARIANTS 409`）。
- **D-13**：空结果画面（主图左侧只有空结果口径文字）。
- **D-14**：未登录 / 会话失效（401）态。
- **D-15**：无失败态变体（主图已含 failed 行 + 失败详情）；取消确认弹窗。
- **D-16**：创建备份中；drill 失败；恢复失败回滚画面。
- **D-17**：空矩阵；整卷 assemble 结果页；批量重试失败格的结果态。
- **D-18**：交卷后成绩页；右侧计时侧栏折叠态（主图为展开态）。

## 7. 本地预览与重新生成

- **直接看**：双击打开 `index.html`（总览）或任一单页 HTML；全部自包含、不依赖服务器、不联网。
- **重新生成**（PowerShell，仓库根 `D:\deepseekproject\Q1`）：

```powershell
.\.venv\Scripts\python.exe docs\design\ui-p12\_build\build_pages.py   # 30 HTML + index.html + assets 同步 + _build/pages.json
node docs\design\ui-p12\_build\capture.mjs                            # 全量 30 张 PNG + 自检 + _build/report.json
node docs\design\ui-p12\_build\shot_index.mjs                         # 可选：index.html 整页预览 -> _build/index-preview.png
```

- `build_pages.py`：从 `_build/mobile.py`、`_build/desktop.py`、`_build/desktop_p2.py` 的 `PAGES` 渲染单页；每次把 `../ui-overall/design-system.css` 原样复制为 `assets/design-system.css`；写 `_build/pages.json` 清单。`--mobile-only` 只生成手机端；带 key 参数（如 `d17`）只生成匹配页。
- `capture.mjs`：读 `_build/pages.json` → 启动本机 Edge（`msedge.exe --headless=new` + CDP，Node 内置 `fetch` / `WebSocket`，**零 npm 依赖**）→ 按逻辑尺寸 @2x 截图并做 CHECK → 写 PNG 与 `report.json`（部分截图时与旧 report 合并）。带参（`m12-detail`、`d17`、`M-17`）只重截匹配页。Edge 临时 profile 放 `.cache/ui-p12/edge-profile-*`，结束即清理。
- 设计 token 唯一来源是 `../ui-overall/design-system.css`；本目录 `assets/design-system.css` 只是每次 build 覆盖的副本，不要在本目录改 token。
- `.cache/ui-p12/`：本机辅助脚本（`make_css.py`、`list_routes.py`、`list_openapi.py`、`openapi_ops.txt`、`check_report.py`、`dump_pages.py`、`routes_in_pages.py`、`qt_params.py`、`check_readme.py`），gitignored，不入库。

## 8. 自检记录（可复现）

- 工具：本机 Edge（Edg/159.0.4402.78，`--headless=new`）+ CDP；Node v26.13.1；Python 3.12（`.venv`）；零新增依赖。
- **全量渲染 30/30 通过**：`node docs/design/ui-p12/_build/capture.mjs`（终版全量重跑，`_build/report.json` 的 `at` 为 2027-01-01T06:51:01Z，浏览器 `Edg/159.0.4402.78`），30 页全部 `[ok] … clipped=0 overflow=0`（doc 尺寸：手机 390×844、电脑 1440×900）；`_build/report.json` 为终版全量报告（30 / 30）。
- CHECK 口径（与 P0 相同）：① 文档与 body 滚动尺寸等于视口；② 所有可见元素 `getBoundingClientRect` 不超出视口 0.6px（`overflow`）；③ 所有 `overflow: hidden/auto/scroll/clip` 且 `scrollHeight` / `scrollWidth` 超出 1.5px 的容器（`clipped`）。`_build/report.json` 存有逐页 `bytes` 与 `check`（含 `at` 时间与 `browser`）。
- 被 CHECK 检出并在本轮改掉的：手机 M-12 详情（首屏超出约 83px → 收紧行距 / 内边距后 0）；M-13（溢出 1 → 收 padding 后 0）；电脑端多页初次截图时因 grid 多子项各占一格导致超高（D-09、D-10、D-11、D-12、D-14、D-17 等）→ 用 `col()` 把同列多面板包成一个 grid 子项；D-09 / D-16 statusline 溢出 → 精简文案与宽度（D-16 表改为文件名 + 元信息一行）；D-11 / D-12 面板收紧行距、表格降一档；M-16 落图删除两条压字的虚线边后重截。**终版 30/30 两项均为 0**。
- PNG：手机 16 张 **780×1688**（123,482–729,282 字节）；电脑 14 张 **2880×1800**（496,937–1,266,275 字节）；无 0 字节、无尺寸异常。
- 人工目视（逐张打开最终 PNG）：**手机 16 张全部**（M-10 正 / 背、M-11 做题 / 小结、M-12 列表 / 详情、M-14、M-13 有 / 空、M-15、M-16 切题 / 落图、M-17 批次 / 失败、M-18 常规 / 自审）；**电脑 14 张全部**（D-09、D-10、D-11、D-11 级联、D-12、D-12 重复、D-13、D-14、D-15、D-16、D-17、D-17 抽屉、D-18、D-18 交卷确认）。确认：标题不截断、列表不被行动条遮挡、状态为圆点 + 文字、错误码带中文说明、置灰项写明原因、专注态无 tabbar / 星点、电脑端无仿书页特效、D-17 调序说明已改为「概念扩展 + 现状」。
- `index.html` 整页预览：`shot_index.mjs` → `_build/index-preview.png`（1600×9790，30 张缩略图全部加载 `bad=0`）；已目视总览标题、徽标、四组分组、缩略图与说明正常。
- 纯静态：30 个单页 HTML 无 `<script>`、无外链、无图片文件、无 CDN；所有图形为 CSS 几何与内联 SVG。

## 9. 未完成项与边界

- 没有未出图或失败的页面：19 个页面、30 张 PNG 全部生成、尺寸正确、自检 clean。
- 本批只出效果图，不写生产 UI；未改客户端任何文件；未改 `ui-overall` / `ui-p0` / `STATUS.md` / 任务卡；未 commit / push。
- 未做真机（Android / Windows）字体差异验证：本机为 Windows 字体（正文 Microsoft YaHei、衬线回退宋体）；落地时按 `--serif` / `--sans` 栈核验。
- 依赖未实现能力的画面（四阶生成与五项校验、星卡组、进度百分比 / 并发上限、任意重排、打印 / A4 预览等）均按「概念扩展」标注或占位，不画成可用。
- 待用户拍板 Q1–Q6（§5 末）。

---

*本目录为待审 P1 / P2 效果图，审批前不用于生产 UI 实现。批准后按本批效果图与总体方案落地生产页面，并在实现后截图对照。*
