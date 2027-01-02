# 演示数据包：双端 v0.1 预览版自建演示数据（S3-F）

本目录是「派蒙的冒险笔记」双端 v0.1 预览版（V1 预览，S3-F）使用的**本地自建演示数据包**：一份全部自编、可随仓库公开的演示数据集，以及把它导入成可直接给服务端使用的演示库（`q1.db` + `files/` + `backups/`）的构建脚本。

- 定位：只用于预览版体验、测试与验收演示；不是真实题库，也不代表任何教材、教辅或考试内容。
- 边界：**全部自编**——题干、选项、答案、解析、知识梳理、图像、评分细则、题型卡、新题型文案、教学路径、选题单、回响错因、练习作答、批阅答卷、笔记与提示词均为本项目原创演示内容，不取自任何真实教辅、真题、用户上传资料或个人信息；不引用 `corpus/`、`server/data/`、`docs/research/sources/` 或仓库外资料目录。演示中出现的「陈知远」「苏小满」为自编演示身份，不对应任何真实个人。
- 文案口径：面向用户展示的文本统一为自然的校本资料与学习记录口吻（如出处名「校本物理讲义 · 运动的描述与匀变速直线运动」），不再出现「（虚构）」「自编示例」「仅用于版式演示」「（演示）」等设计稿字眼；自编性质只在 README、注释与本文件的声明中说明，不进界面。`license_note` 写作「本项目原创内容，可随仓库公开；不含任何真实教辅、题库或用户信息。」
- 许可：项目本体为 MIT（见 [LICENSE](../../../LICENSE)）；本目录的自建演示数据可随仓库公开、可随预览版分发。每条出处的 `usage_scope` 为 `local_only`（`level=C`、`source_type=self_authored`，按服务端许可口径不声明 `global`）。
- 维护约定：本目录数据文件是演示内容的唯一来源；修改后按 [import-templates/README.md](../../import-templates/README.md) 第 4.4 节的 `content_hash` 口径重算题目哈希、同步 `manifest.json` 的 `figures` 哈希与大小，再重新构建演示库并跑 `server/tests/test_demo_pack.py`。

## 1. 目录结构

```text
shared/samples/demo-pack/
  README.md                              本文件
  import/                                q1-import-v1 导入包（q1-import-v1）
    manifest.json
    sources.jsonl                         4 条出处（level C、self_authored）
    knowledge_nodes.jsonl                 13 个知识节点（2 章根 + 8 知识点 + 2 方法 + 1 实验）
    knowledge_edges.jsonl                 18 条关系边
    questions.jsonl                       16 道自编题（物理 12 + 数学 4）
    audit_logs.jsonl                      空文件（0 字节；审核留痕由构建时的把关台 API 产生）
    figures.jsonl                         1 条自建示意图记录
    figures/tape-demo.png                 自建 PNG 纸带示意图（640×180，1259 字节）
  content-pack/                          q1-content-v1 内容补全包
    manifest.json
    entities/
      rubrics.jsonl                       11 条评分细则（物理 10 + 数学解答题 1）
      question_types.jsonl                4 张物理题型卡
      question_links.jsonl                11 条题目关联（10 条带物理题型卡 + 1 条数学解答题仅挂 rubric）
  new-question-types/
    new-question-types.jsonl              3 条自编新题型（POST /api/v1/new-question-types 的请求体）
  seed/                                  活动种子（由构建脚本经现有 HTTP API / JobWorker 写入演示库）
    teaching_paths.json                   1 条教学路径配置（admin 创建，应用到物理节点）
    selection_sheets.json                 2 张选题单（admin 7 题 / member 4 题）
    echo_items.json                       12 条回响（admin 8 / member 4，含四阶推进与 dropped）
    practice_sessions.json                4 个练习会话（每账号 1 已交卷 + 1 进行中）
    grading_sessions.json                 4 个批阅会话（每账号 1 定稿 + 1 草稿，含采分点、阅笺摘要与写回）
    jobs.json                             5 条任务（3 done + 1 failed + 1 queued）
    notes.json                            6 条个人笔记（每账号 3 条，其中 1 条带 2 个版本）
    prompts.json                          1 个提示词模板（v1 草稿 → 发布）
```

## 2. 内容范围与数量

### 2.1 导入包 `import/`（q1-import-v1）

| 实体 | 数量 | 说明 |
| --- | --- | --- |
| `sources` | 4 | `demo_src_physics_notes`（校本物理讲义 · 运动的描述与匀变速直线运动）、`demo_src_math_notes`（校本数学讲义 · 二次函数与一元二次方程）、`demo_src_demo_questions`（校本练习 · 物理与数学基础题组）、`demo_src_demo_figures`（物理实验示意图册 · 纸带与计数点）；全部 `level=C`、`source_type=self_authored`、`usage_scope=local_only` |
| `knowledge_nodes` | 13 | 物理章根 `demo_kn_phy_ch1`（8 个子节点：加速度、速度公式、位移公式、平均速度、自由落体、v-t 图像方法、刹车与追及方法、纸带实验）+ 数学章根 `demo_kn_math_ch1`（3 个子节点：二次函数、根与系数关系、一次函数）；`module` 为「匀变速直线运动」/「函数与方程」，`description` 的 `concept`/`formula`/`applicable_conditions`/`common_mistakes`/`note` 均已填写 |
| `knowledge_edges` | 18 | `contains` 11、`prerequisite` 5、`method_related` 1、`easily_confused` 1（均在服务端 `relation_type` 允许值内） |
| `questions` | 16 | 物理 12 题（`demo_q01`～`demo_q12`）+ 数学 4 题（`demo_q13`～`demo_q16`）；题型：`choice` 6、`fill_blank` 5、`solution` 4、`experiment` 1；`content_hash` 按现行口径计算 |
| `figures` | 1 | `demo_fig_tape`：程序生成的自建纸带与计数点示意图（`figures/tape-demo.png`，640×180，PNG，1259 字节，SHA-256 `323a1b066991c9117b1fd3aeba86898af4832e09f6ef3571a0068841fe2d3c59`），被 `demo_q07` 的 `stem.figure_refs` 与 `original_image_refs` 引用；图内无文字 |
| `audit_logs` | 0 | 空文件；导入包内的审计只作历史留痕，真实审核记录由构建脚本走把关台 API 写入 |

题目与知识点的覆盖关系：物理题覆盖加速度定义、速度公式、位移公式、自由落体、平均速度、v-t 图像斜率与面积、刹车问题、追及相遇、纸带实验逐差法；数学题覆盖二次函数顶点与最值、根与系数关系、一次函数图像。

### 2.2 内容补全包 `content-pack/`（q1-content-v1）

| 实体 | 数量 | 说明 |
| --- | --- | --- |
| `rubrics` | 11 | `rb-demo_q03-v1`、`q04`、`q05`、`q06`、`q07`、`q08`、`q09`、`q10`、`q11`、`q12`（物理 10 题）+ `rb-demo_q15-v1`（数学解答题）；每题 2–4 个采分点（`sp-01` 起连续），`total_points` 等于各采分点分值之和；包内 `status=draft`，由构建脚本经把关台审到 `approved` |
| `question_types` | 4 | `qt-demo-phy-uniform-motion-formula`（匀变速直线运动公式与平均速度计算）、`qt-demo-phy-vt-graph`（v-t 图像分析：斜率求加速度、面积求位移）、`qt-demo-phy-brake-chase`（刹车与追及相遇问题）、`qt-demo-phy-tape-experiment`（打点计时器纸带实验：逐差法求加速度）；均为 `subject=physics`、`status=draft`，`typical_question_ids` 指向已审核的演示题 |
| `question_links` | 11 | `demo_q03`～`demo_q12` 共 10 条同时补 rubric 与物理题型卡；`demo_q15`（数学解答题）只补 rubric、不挂物理题型卡（`question_types=[]`） |

未补 rubric/题型卡的题目：`demo_q01`、`demo_q02`、`demo_q13`、`demo_q14`、`demo_q16`（choice/fill_blank 基础题，保留“部分题只有题干与解析”的形态）。

### 2.3 新题型 `new-question-types/new-question-types.jsonl`

每行是一个 `POST /api/v1/new-question-types` 请求体，对应服务端 [NewQuestionTypeCreate](../../../server/app/schemas/s3_d.py)（`extra=forbid`）：

- `title`、`chapter`、`category`、`new_where`、`test_what`、`how_to_solve`、`source_question_ids`（≥1，必须指向已 `approved` 的题）、`related_question_type_ids`（指向已 `approved` 的题型卡）、`sources`、`ai_info`（`generated=false`）。
- 不含 `id`/`status`/`version`：服务端生成 `nqt_` 前缀 ID，新行固定 `status=draft`、`version=1`。

| # | 标题 | 章节/分类 | 来源题 | 关联题型卡 |
| --- | --- | --- | --- | --- |
| 1 | 图像法求加速度与位移（v-t 图像双读） | ch1 / 图像法 | `demo_q08`、`demo_q11` | `qt-demo-phy-vt-graph` |
| 2 | 刹车类问题的“时间陷阱”与逆向思维 | ch1 / 临界与极值 | `demo_q05` | `qt-demo-phy-brake-chase` |
| 3 | 纸带实验中的逐差法处理数据 | ch1 / 实验数据处理 | `demo_q07` | `qt-demo-phy-tape-experiment` |

### 2.4 活动种子 `seed/`（经 API / Worker 写入，不手改业务表）

全部种子由构建脚本在 16 题 / 11 rubric / 4 题型卡 / 3 新题型均 `approved` 之后，通过现有 HTTP API 写入（个人数据按账号隔离，两账号各自一份）；任务由 `POST /jobs` 创建、`JobWorker` 真实执行；最后调 `POST /backups` 生成一份真实备份。

| 种子文件 | 写入演示库的表 | 条数 | 说明 |
| --- | --- | --- | --- |
| `teaching_paths.json` | `teaching_paths` / 更新 `knowledge_nodes` / `audit_logs` | 1 条路径 | 「高二物理 · 匀变速直线运动教学路径」（admin 创建，`is_default=true`；`node_overrides` 覆盖物理 8 个子节点）；先 `apply-preview` 再 `apply`（applied=6 / unchanged=3），节点分布为 `normal` 10（物理 6 + 数学 4）、`skip` 2（`demo_kn_phy_avgv`、`demo_kn_phy_freefall`）、`pending` 1（`demo_kn_phy_chase`）；`apply-preview` 之后返回 `would_change=0, unchanged=9` |
| `selection_sheets.json` | `selection_sheets` / `selection_sheet_items` | 2 张 / 11 题 | admin「匀变速直线运动单元巩固卷」7 题（`demo_q01`、`demo_q03`、`demo_q05`、`demo_q06`、`demo_q07`、`demo_q08`、`demo_q10`，`assembled`，组卷总分估计 49.0）；member「匀变速直线运动基础小练」4 题（`demo_q02`、`demo_q04`、`demo_q09`、`demo_q12`，`draft`）。表内无 role/score/estimated_minutes 列；每题分值与顺序由 `selection_sheet_items.order_index`、题目内联 rubric 或题型默认分值决定 |
| `echo_items.json` | `echo_items` / `echo_events` | 12 条 / 32 条事件 | admin 8 条：pending 1、doing 5、mastered 1、dropped 1；覆盖 stage 1–4（by_stage 2/2/1/2；`to_redo=6`）。member 4 条：pending 1、doing 2、mastered 1（by_stage 各 1；`to_redo=3`）。事件类型覆盖 created/advanced/regressed/mastered/status_changed |
| `practice_sessions.json` | `practice_sessions` / `practice_answers` | 4 个会话 / 16 条作答 | 每账号：1 个 `finished` 热身小练（5 题，自动判分 4 对 1 错，得分 4/5）+ 1 个 `active` 专注练习（4 题，已作答 3 题，其中含 1 道主观题 `is_correct=null`）；题目全部取 `approved` |
| `grading_sessions.json` | `grading_sessions` / `grading_points` | 4 个会话 / 14 个采分点 | admin：`demo_q07` 定稿 5.0/10.0（4 点 hit/miss/miss/hit，含阅笺摘要，写回已有关联回响）；`demo_q05` 草稿（hit/hit/miss/pending，总分未定）。member：`demo_q07` 定稿 2.0/10.0（miss/hit/miss/miss，sp-02 部分分 2/3，写回已有关联回响）；`demo_q08` 草稿（hit/pending，满分 4.0）。采分点均来自题目内联 rubric |
| `jobs.json` | `jobs`（API + JobWorker） | 5 条 | 3 条 `noop`（Worker 内置 handler）经 `POST /jobs` 创建并由 `JobWorker` 执行为 `done`（`result_ref=noop:ok`、`attempts=1`；`payload_ref` 为合法 JSON 字符串）；1 条 `ingest.recognize`（`payload_ref=ingest_page:demo_page_20270101_009`）经录入管线 handler 真实执行 3 次失败后为 `failed`（`attempts=3`，`error="NotFoundError: Ingest page not found"`）；1 条 `ingest.recognize`（`payload_ref=ingest_page:demo_page_20270101_010`）保持 `queued`（`attempts=0`，供取消/展示）。`jobs` 表没有 `payload` 列，只有 `payload_ref`/`result_ref`/`error` 等列 |
| `notes.json` | `notes` / `note_versions` | 6 条 / 7 个版本 | admin 3 条（「刹车问题：先判断停止时间」有 v1/v2 两个快照、`confirmed`；「v-t 图像：斜率看加速度，面积看位移」`confirmed`；「纸带实验：逐差法与中间时刻速度」`draft`）。member 3 条（「加速度与速度变化的关系」`confirmed`、「追及相遇：先找位移关系」`draft`、「二次函数顶点坐标的两种求法」`confirmed`）；均关联已 `approved` 知识节点 |
| `prompts.json` | `prompt_templates` / `prompt_versions` | 1 模板 / 1 版本 | 「阅笺评语草稿」（`task=grading`，变量 `question`、`student_answer`、`evidence`，均按数据块渲染）；v1 先草稿后发布，`status=published`、`active_version=1`。不创建任何 AI provider、模型路由、密钥或用量记录（`ai_providers=0`、`ai_model_routes=0`） |
| （`POST /backups`） | 文件 `<out>/backups/q1-backup-<UTC时间戳>.zip` | 1 份 | 真实 `q1-backup-v1` 备份（含当前 `q1.db`、1 个资产 blob 与 `manifest.json`）；`GET /backups` 返回 1 条，`POST /backups/verify` 返回 `valid=true` |

回响与批阅的联动：两份定稿批阅（admin/member 各 `demo_q07`）的 `writeback` 均幂等命中各自已有的 `demo_q07` 回响条目（`created=false`、`already_written=false`），只记录 `echo_item_id`/`writeback_at`，不新增回响条数。

## 3. 校验

两个校验器都只读：

```bash
# 导入包校验（无需数据库）
./.venv/Scripts/python.exe tools/import_template/validate_import_package.py shared/samples/demo-pack/import

# 内容补全包结构校验（不连库，db_checked=false）
./.venv/Scripts/python.exe tools/content_pack/validate_content_pack.py shared/samples/demo-pack/content-pack
```

预期输出：导入包 `ok=true`、`errors=[]`、`counts` 为 `sources=4, knowledge_nodes=13, knowledge_edges=18, questions=16, audit_logs=0, figures=1`；内容包 `ok=true`、`errors=[]`、`counts` 为 `rubrics=11, question_types=4, question_links=11`、`db_checked=false`。

内容补全包的 `--db` 数据库引用校验（`db_checked=true`，要求目标库里题目已 `approved` 且内容包尚未导入）由构建脚本在导入前自动执行：`validate_content_pack.py shared/samples/demo-pack/content-pack --db <输出目录>/q1.db`，校验失败会中止构建（错误码如 `TARGET_NOT_APPROVED`、`BROKEN_REF`、`CONFLICT_EXISTING_ROW`）。不要把 `--db` 指向**已经构建完成**的演示库：那时 rubric / 题型卡已存在且已审到 `approved`，与包内 `status=draft` 不同，校验器会按“同 id 行内容不同”报 `CONFLICT_EXISTING_ROW`（校验器的预期行为，不是数据错误）。

## 4. 重新构建演示库

构建脚本：[tools/demo_data/build_demo_db.py](../../../tools/demo_data/build_demo_db.py)（只用标准库 + 仓库已有依赖，不新增第三方依赖）。

```bash
# 首次构建或重建（--fresh 会先删除输出目录再重建）
./.venv/Scripts/python.exe tools/demo_data/build_demo_db.py --fresh

# 等价显式写法
./.venv/Scripts/python.exe tools/demo_data/build_demo_db.py --out .cache/demo-build/demo-data --fresh
```

- `--out <目录>`：输出目录（默认 `<仓库根>/.cache/demo-build/demo-data`，gitignored）；相对路径按运行命令时的当前目录解析。目录内生成 `q1.db`、`files/`（内容寻址资产 `files/sha256/<前2位>/<sha256>`）与 `backups/`（1 份真实备份 zip）。
- `--fresh`：输出目录已存在时先删除再重建。**不加 `--fresh` 且输出目录已存在时脚本报错退出（退出码 1、最后一行 `ok: false`），不覆盖**已有目录。
- 输出：成功时先打印一行 JSON（`out`、`db`、`files_dir`、`counts`、`new_question_type_ids`），最后一行打印 `ok: true`；失败时打印 `{"error": ...}` 并以 `ok: false` 结尾、退出码 1。错误消息只含步骤与错误码，不含数据原文。
- 构建脚本只写 `--out` 指定的目录，不写仓库其他位置；不要把 `--out` 指到 `server/data/`（真实本地库）或 `corpus/`。
- 构建脚本不手改业务表：内容导入走现有导入器，账号/审核/活动种子走现有 HTTP API，任务终态由现有 `JobWorker` 真实执行，备份走 `POST /backups`。

构建流程：

1. `validate_import_package.py` 校验 `import/` → `import_entities.py --package … --db … --files-dir …` 导入（4 出处、13 节点、18 边、16 题、1 图均先为 `draft`）。
2. 以临时环境变量 `Q1_DB_PATH` / `Q1_FILES_DIR` 指向输出目录，用 FastAPI `TestClient`（进程内，不监听网络端口）调 API：注册 `demo_admin`（首个账号 → `admin`，显示名「陈知远」）与 `demo_member`（→ `member`，显示名「苏小满」）并登录。
3. 把关台：`demo_member` 逐条 `POST /api/v1/reviews/{target_type}/{target_id}/submit`，`demo_admin` 逐条 `POST …/decide` 选择 `approved`，把 4 出处 + 13 节点 + 16 题审到 `approved`（无自审；审计记录由服务端写入）。
4. `validate_content_pack.py … --db q1.db` 只读校验 → `import_content_pack.py --package … --db …` 导入内容包：新增 11 rubric、4 题型卡、11 条 `question_links`（更新题目内联 `rubric` 与 `question_types`，每题写一条 `link_content` 审计）。
5. 把关台：`demo_member` 提交、`demo_admin` 审核通过 11 rubric 与 4 题型卡。
6. `demo_member` 逐条 `POST /api/v1/new-question-types` 创建 3 条新题型草稿（`draft`、`version=1`）→ 逐条提交审核 → `demo_admin` 审核到 `approved`（迁移 0010 起把关台支持 `new_question_type`）。
7. 公开读接口核对可见性：`/questions?status=approved` 16、`/knowledge-nodes?status=approved` 13、`/knowledge-edges` 18、`/sources?status=approved` 4、`/rubrics?status=approved` 11、`/question-types?status=approved` 4、`/new-question-types?status=approved` 3。
8. 活动种子（`seed/`，经 API）：admin 创建教学路径 → `apply-preview` → `apply`（节点留下 `normal`/`skip`/`pending` 分布）；两账号各建 1 张选题单（7 题 / 4 题，加入题目并 PATCH 状态）；两账号回响（加入 → `advance` → 可选 PATCH `dropped`）；两账号练习会话（作答、部分交卷）；两账号批阅会话（创建 → PATCH 阅笺摘要 → 逐采分点判定 → 定稿 → 写回回响）；两账号笔记（创建即 v1，PATCH 追加版本）；admin 创建提示词模板并发布 v1。
9. 任务队列：`POST /jobs` 建 3 条 `noop` → 默认 handler 的 `JobWorker` 执行为 `done`；`POST /jobs` 建 1 条 `ingest.recognize` → 录入管线 handler 的真实 `JobWorker` 尝试 3 次失败后置 `failed`（带 error）；`POST /jobs` 建 1 条 `ingest.recognize` 保持 `queued`。
10. `POST /backups`（仅 admin）生成 1 份真实备份到 `<out>/backups/`，`GET /backups` 可见、`POST /backups/verify` 校验通过。
11. 只读核对：公开读接口数量、两账号各自的活动数据（选题单/回响/练习/批阅/笔记/提示词/备份）、归属隔离（member 读 admin 的选题单/回响 → 403；member 调 `/admin/ai/prompts`、`/backups` → 403，均为预期权限行为，不是故障）。
12. 只读查询 `q1.db` 输出 `counts`，合并 WAL 并清理 `q1.db-wal`/`q1.db-shm` 残留，让产物是可搬运的 `q1.db` + `files/` + `backups/`。

2027-01-01 实测（`.cache/demo-build/demo-data`，`--fresh`）：

```json
{"questions": 16, "rubrics": 11, "question_types": 4, "new_question_types": 3, "knowledge_nodes": 13, "knowledge_edges": 18, "sources": 4, "figures": 1, "assets": 1, "accounts": 2, "audit_logs": 119, "teaching_paths": 1, "selection_sheets": 2, "selection_sheet_items": 11, "echo_items": 12, "echo_events": 32, "practice_sessions": 4, "practice_answers": 16, "grading_sessions": 4, "grading_points": 14, "jobs": 5, "notes": 6, "note_versions": 7, "prompt_templates": 1, "prompt_versions": 1}
```

产物大小（2027-01-01 实测）：`q1.db` 856,064 字节；`files/sha256/32/323a1b…` 1,259 字节（1 个文件）；`backups/q1-backup-20270101T103340021039Z.zip` 81,450 字节（1 个文件，文件名随构建时刻变化）。

`audit_logs = 119`：审核流转 51 个目标 × 2（submit + approve）= 102（4 出处 + 13 节点 + 16 题 + 11 rubric + 4 题型卡 + 3 新题型），新题型创建 3，内容包 `link_content` 11，教学路径 `apply_teaching_path` 1，提示词模板创建 1，提示词版本发布 1。各账号、各实体运行期生成的 ID（`tp_`/`ss_`/`ei_`/`ps_`/`gs_`/`nt_`/`pt_`/`job_` 等）由服务端随机生成，不固定；`backups/` 的文件名含构建时刻。

> 关于 `jobs`：`jobs` 表的 `payload_ref` 是引用字符串而非 JSON 列（服务端 `JobCreate` 也只接受字符串）；`noop` 任务用它存一段合法 JSON 文本，`ingest.recognize` 任务用它存页面引用。失败任务的 `error` 为 Worker 记录的真实异常摘要（`NotFoundError: Ingest page not found`）。

### 4.1 与 `build_preview.py` 的关系（给打包方）

`tools/release/build_preview.py` 默认从 `.cache/demo-build/demo-data` 取演示数据，并用 `copy_tree(demo_data, stage/"demo-data")` **整目录**复制，因此 `q1.db`、`files/` 与新增加的 `backups/` 会一起进入便携包；`start-server.bat` 把 `Q1_DB_PATH` 设为 `%ROOT%demo-data\q1.db`、`Q1_FILES_DIR` 设为 `%ROOT%demo-data\files`，服务端 `GET /backups` 读取的正是 `<db_path.parent>/backups`，即包内 `demo-data\backups`。只要重新打包时沿用重建后的 `.cache/demo-build/demo-data`，D-16 备份页就会显示 1 条可用备份且可校验；无需改 `build_preview.py`。若只手工拷贝 `q1.db` 与 `files/` 而漏掉 `backups/`，备份页会回到 0 条（此时可让 admin 在应用内点「立即备份」生成真实备份）。

### 4.2 用演示库启动服务端

构建完成后，把服务端环境变量指向输出目录即可直接使用演示库（不要改动 `server/data/`）：

```bash
# Git Bash
export Q1_DB_PATH=/d/deepseekproject/Q1/.cache/demo-build/demo-data/q1.db
export Q1_FILES_DIR=/d/deepseekproject/Q1/.cache/demo-build/demo-data/files
./.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir server --port 8000
```

```powershell
# PowerShell
$env:Q1_DB_PATH = "D:\deepseekproject\Q1\.cache\demo-build\demo-data\q1.db"
$env:Q1_FILES_DIR = "D:\deepseekproject\Q1\.cache\demo-build\demo-data\files"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000
```

预览包分发时把构建出的 `q1.db`、`files/` 与 `backups/` 一起带上，并由启动脚本/说明把 `Q1_DB_PATH`/`Q1_FILES_DIR` 指到它们即可；`files/` 内是内容寻址的 1 张自建示意图（1259 字节）。

### 4.3 用演示库后的页面内容对照

| 页面 | 数据来源（演示库） |
| --- | --- |
| 电脑 D-02 回响 / 首页概览 | 回响汇总（admin 8 条 / member 4 条）+ 笔记（各 3 条）+ 知识节点 13 |
| 电脑 D-03 笔记 | admin 3 条（1 条 2 个版本）；member 3 条；`GET /notes/{id}/versions` 可读历史 |
| 电脑 D-08 批阅台 | admin 2 个批阅会话（`demo_q07` 定稿 5/10；`demo_q05` 草稿含 1 个存疑采分点） |
| 电脑 D-10 教学路径 | 1 条路径「高二物理 · 匀变速直线运动教学路径」；预览返回 9 个物理节点；节点分布 normal 10 / skip 2 / pending 1 |
| 电脑 D-15 任务队列 | 5 条任务：3 done（`noop`）、1 failed（`ingest.recognize`，带 error）、1 queued（`ingest.recognize`） |
| 电脑 D-16 备份 | `GET /backups` 1 条；`POST /backups/verify` `valid=true` |
| 电脑 D-17 卷轴工坊 / 手机 M-13 | admin 选题单 7 题（总分估计 49，`assembled`）；member 选题单 4 题（`draft`）；可只读组卷 |
| 电脑 D-18 / 手机 M-08 练习 | 每账号 1 个已完成（5 题，4/5）+ 1 个 active（4 题已答 3 题）；可继续作答/交卷 |
| 手机 M-05/M-06 批阅 | member 2 个批阅会话（`demo_q07` 定稿 2/10；`demo_q08` 草稿含存疑采分点） |
| 手机 M-14 回响 | member 4 条（stage 1/2/3/4 各 1 条，pending 1 / doing 2 / mastered 1） |
| 手机 M-15「我的行囊」 | 回响总数 8/4、mastered 1、已练/已批阅会话数与笔记数均非 0 |
| AI 提示词模板（服务端 `GET /admin/ai/prompts`） | 1 个已发布提示词模板「阅笺评语草稿」；不含 provider/路由/密钥，需用户自行配置本地或服务端 AI 接口 |

## 5. 演示账号

| 用户名 | 演示口令 | 角色 | 显示名 | 说明 |
| --- | --- | --- | --- | --- |
| `demo_admin` | `demo-admin-2027` | `admin`（首个注册账号） | 陈知远 | 可提交审核、审核决定（`decide`）、下架（`archive`）；可管理提示词模板、查看/创建备份；不能审核自己提交的内容 |
| `demo_member` | `demo-member-2027` | `member` | 苏小满 | 可提交审核、创建新题型草稿、自己的选题单/回响/练习/批阅/笔记；不能调用 `decide`/`archive`，不能读他人的个人数据（403），不能访问备份与提示词管理（403） |

**以上仅为演示口令、非真实凭据**：只存在于自建演示库与本文档中，不用于任何真实部署。演示库所有审核内容都由 `demo_member` 提交、`demo_admin` 审核，没有自审记录。构建时登录产生的 `sessions` 记录只存令牌的 SHA-256 摘要（不存明文令牌，无法直接复用），日常使用请用上面的演示口令重新登录（或继续使用既有登录态）。

## 6. 与真实数据的边界

- 演示包所有实体均自编（`sources` 全部 `level=C`、`source_type=self_authored`）；数据文件（`.json`/`.jsonl`）不含 `user_upload`、`gaokao_real`、`study_guide` 等真实教辅/用户来源标记，不含真实姓名、学校、班级等个人信息；演示身份「陈知远」「苏小满」为自编姓名。
- 示意图 `figures/tape-demo.png` 由标准库 `zlib`/`struct` 程序生成（640×180 纸带与 5 个计数点），不是真实实验照片，也不含任何教辅原图；图中无文字。
- 本目录不引用也不读取 `corpus/`、`server/data/`、`docs/research/sources/`、`docs/research/intake/` 与仓库外 `D:\归档\资料`；构建只写 `--out` 指定目录。
- 真实本地库 `server/data/q1.db`、真实教辅内容、用户数据不进入本目录、不随预览包分发；需要真实数据时仍按原流程在本地个人库导入，与本演示包互不影响。
- 演示数据中出现的公式、知识点表述、学生作答、评语与笔记均为自编演示内容（如自由落体演示取 `g = 10 m/s²`、纸带实验取 `T = 0.1 s`），不作为教学或命题依据；批阅分数与练习判分只是演示态数据，不代表真实评分。
- 构建脚本在 `seed/` 数据变化时须同步本文件的计数与断言；`server/tests/test_demo_pack.py` 对表计数、账号隔离与页面可见性有断言。

## 7. 自测

```bash
./.venv/Scripts/python.exe -m pytest server/tests/test_demo_pack.py -q -p no:cacheprovider
```

测试全部在 pytest 临时目录内构建演示库（`tmp_path` / `tmp_path_factory`），不触碰 `server/data/`、不联网；覆盖：演示包自编口径与规模下限、展示文案不含设计稿口吻标记、构建产物 counts（含活动种子 14 张表与 1 份备份）与全部关键资源 `approved`、`display_name` 为正确 UTF-8 中文、任务队列 done/failed/queued 由 Worker 真实产生、`demo_member` 登录读 approved 新题型列表与读接口数量、两账号活动种子逐页可见与归属隔离（预期 403）、`demo_admin` 可继续走新题型审批状态机、非 `--fresh` 拒绝覆盖与 `--fresh` 清空重建。

2027-01-01 实测：`5 passed in 31.53s`。
