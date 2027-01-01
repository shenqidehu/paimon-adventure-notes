# 演示数据包：双端 v0.1 预览版自建演示数据（S3-F）

本目录是「派蒙的冒险笔记」双端 v0.1 预览版（V1 预览，S3-F）使用的**本地自建演示数据包**：一份全部自编、可随仓库公开的演示数据集，以及把它导入成可直接给服务端使用的演示库（`q1.db` + `files/`）的构建脚本。

- 定位：只用于预览版体验、测试与验收演示；不是真实题库，也不代表任何教材、教辅或考试内容。
- 边界：**全部自编**——题干、选项、答案、解析、知识梳理、图像、评分细则、题型卡、新题型文案均为本项目原创演示内容，不取自任何真实教辅、真题、用户上传资料或个人信息；不引用 `corpus/`、`server/data/`、`docs/research/sources/` 或仓库外资料目录。
- 许可：项目本体为 MIT（见 [LICENSE](../../../LICENSE)）；本目录的自建演示数据可随仓库公开、可随预览版分发。每条出处的 `license_note` 均为「自建演示数据，可随仓库公开；不含任何真实教辅、题库或用户信息。」，`usage_scope` 为 `local_only`（`level=C`、`source_type=self_authored`，按服务端许可口径不声明 `global`）。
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
```

本包未包含教学路径（`pacing/`）内容；教学路径演示可另行使用 `shared/samples/teaching-paths/` 的样板。

## 2. 内容范围与数量

### 2.1 导入包 `import/`（q1-import-v1）

| 实体 | 数量 | 说明 |
| --- | --- | --- |
| `sources` | 4 | `demo_src_physics_notes`、`demo_src_math_notes`、`demo_src_demo_questions`、`demo_src_demo_figures`；全部 `level=C`、`source_type=self_authored`、`usage_scope=local_only` |
| `knowledge_nodes` | 13 | 物理章根 `demo_kn_phy_ch1`（8 个子节点：加速度、速度公式、位移公式、平均速度、自由落体、v-t 图像方法、刹车与追及方法、纸带实验）+ 数学章根 `demo_kn_math_ch1`（3 个子节点：二次函数、根与系数关系、一次函数）；`description` 的 `concept`/`formula`/`applicable_conditions`/`common_mistakes`/`note` 均已填写 |
| `knowledge_edges` | 18 | `contains` 11、`prerequisite` 5、`method_related` 1、`easily_confused` 1（均在服务端 `relation_type` 允许值内） |
| `questions` | 16 | 物理 12 题（`demo_q01`～`demo_q12`）+ 数学 4 题（`demo_q13`～`demo_q16`）；题型：`choice` 6、`fill_blank` 5、`solution` 4、`experiment` 1；`content_hash` 按现行口径计算 |
| `figures` | 1 | `demo_fig_tape`：程序生成的自建纸带与计数点示意图（`figures/tape-demo.png`，640×180，PNG，1259 字节，SHA-256 `323a1b066991c9117b1fd3aeba86898af4832e09f6ef3571a0068841fe2d3c59`），被 `demo_q07` 的 `stem.figure_refs` 与 `original_image_refs` 引用 |
| `audit_logs` | 0 | 空文件；导入包内的审计只作历史留痕，真实审核记录由构建脚本走把关台 API 写入 |

题目与知识点的覆盖关系：物理题覆盖加速度定义、速度公式、位移公式、自由落体、平均速度、v-t 图像斜率与面积、刹车问题、追及相遇、纸带实验逐差法；数学题覆盖二次函数顶点与最值、根与系数关系、一次函数图像。

### 2.2 内容补全包 `content-pack/`（q1-content-v1）

| 实体 | 数量 | 说明 |
| --- | --- | --- |
| `rubrics` | 11 | `rb-demo_q03-v1`、`q04`、`q05`、`q06`、`q07`、`q08`、`q09`、`q10`、`q11`、`q12`（物理 10 题）+ `rb-demo_q15-v1`（数学解答题）；每题 2–4 个采分点（`sp-01` 起连续），`total_points` 等于各采分点分值之和；包内 `status=draft`，由构建脚本经把关台审到 `approved` |
| `question_types` | 4 | `qt-demo-phy-uniform-motion-formula`（公式与平均速度计算）、`qt-demo-phy-vt-graph`（v-t 图像分析）、`qt-demo-phy-brake-chase`（刹车与追及相遇）、`qt-demo-phy-tape-experiment`（纸带实验逐差法）；均为 `subject=physics`、`status=draft`，`typical_question_ids` 指向已审核的演示题 |
| `question_links` | 11 | `demo_q03`～`demo_q12` 共 10 条同时补 rubric 与物理题型卡；`demo_q15`（数学解答题）只补 rubric、不挂物理题型卡（`question_types=[]`） |

未补 rubric/题型卡的题目：`demo_q01`、`demo_q02`、`demo_q13`、`demo_q14`、`demo_q16`（choice/fill_blank 基础题，保留“部分题只有题干与解析”的演示形态）。

### 2.3 新题型 `new-question-types/new-question-types.jsonl`

每行是一个 `POST /api/v1/new-question-types` 请求体，对应服务端 [NewQuestionTypeCreate](../../../server/app/schemas/s3_d.py)（`extra=forbid`）：

- `title`、`chapter`、`category`、`new_where`、`test_what`、`how_to_solve`、`source_question_ids`（≥1，必须指向已 `approved` 的题）、`related_question_type_ids`（指向已 `approved` 的题型卡）、`sources`、`ai_info`（`generated=false`）。
- 不含 `id`/`status`/`version`：服务端生成 `nqt_` 前缀 ID，新行固定 `status=draft`、`version=1`。

| # | 标题 | 章节/分类 | 来源题 | 关联题型卡 |
| --- | --- | --- | --- | --- |
| 1 | 图像法求加速度与位移（v-t 图像双读） | ch1 / 图像法 | `demo_q08`、`demo_q11` | `qt-demo-phy-vt-graph` |
| 2 | 刹车类问题的“时间陷阱”与逆向思维 | ch1 / 临界与极值 | `demo_q05` | `qt-demo-phy-brake-chase` |
| 3 | 纸带实验中的逐差法处理数据 | ch1 / 实验数据处理 | `demo_q07` | `qt-demo-phy-tape-experiment` |

## 3. 校验

两个校验器都只读：

```powershell
# 导入包校验（无需数据库）
.\.venv\Scripts\python.exe tools\import_template\validate_import_package.py shared\samples\demo-pack\import

# 内容补全包结构校验（不连库，db_checked=false）
.\.venv\Scripts\python.exe tools\content_pack\validate_content_pack.py shared\samples\demo-pack\content-pack
```

预期输出：导入包 `ok=true`、`errors=[]`、`counts` 为 `sources=4, knowledge_nodes=13, knowledge_edges=18, questions=16, audit_logs=0, figures=1`；内容包 `ok=true`、`errors=[]`、`counts` 为 `rubrics=11, question_types=4, question_links=11`、`db_checked=false`。

内容补全包的 `--db` 数据库引用校验（`db_checked=true`，要求目标库里题目已 `approved` 且内容包尚未导入）由构建脚本在导入前自动执行：`validate_content_pack.py shared/samples/demo-pack/content-pack --db <输出目录>/q1.db`，校验失败会中止构建（错误码如 `TARGET_NOT_APPROVED`、`BROKEN_REF`、`CONFLICT_EXISTING_ROW`）。不要把 `--db` 指向**已经构建完成**的演示库：那时 rubric / 题型卡已存在且已审到 `approved`，与包内 `status=draft` 不同，校验器会按“同 id 行内容不同”报 `CONFLICT_EXISTING_ROW`（校验器的预期行为，不是数据错误）。

## 4. 重新构建演示库

构建脚本：[tools/demo_data/build_demo_db.py](../../../tools/demo_data/build_demo_db.py)（只用标准库 + 仓库已有依赖，不新增第三方依赖）。

```powershell
# 首次构建或重建（--fresh 会先删除输出目录再重建）
.\.venv\Scripts\python.exe tools\demo_data\build_demo_db.py --out .cache\demo-build\demo-data --fresh
```

- `--out <目录>`：输出目录（默认 `<仓库根>/.cache/demo-build/demo-data`，gitignored）；相对路径按运行命令时的当前目录解析。目录内生成 `q1.db` 与 `files/`（内容寻址资产 `files/sha256/<前2位>/<sha256>`）。
- `--fresh`：输出目录已存在时先删除再重建。**不加 `--fresh` 且输出目录已存在时脚本报错退出（退出码 1、最后一行 `ok: false`），不覆盖**已有目录。
- 输出：成功时先打印一行 JSON（`out`、`db`、`files_dir`、`counts`、`new_question_type_ids`），最后一行打印 `ok: true`；失败时打印 `{"error": ...}` 并以 `ok: false` 结尾、退出码 1。错误消息只含步骤与错误码，不含数据原文。
- 构建脚本只写 `--out` 指定的目录，不写仓库其他位置；不要把 `--out` 指到 `server/data/`（真实本地库）或 `corpus/`。

构建流程（全部走现有导入器与现有服务端 API，不手改 SQLite 状态）：

1. `validate_import_package.py` 校验 `import/` → `import_entities.py --package … --db … --files-dir …` 导入（4 出处、13 节点、18 边、16 题、1 图均先为 `draft`）。
2. 以临时环境变量 `Q1_DB_PATH` / `Q1_FILES_DIR` 指向输出目录，用 FastAPI `TestClient`（进程内，不监听网络端口）调 API：注册 `demo_admin`（首个账号 → `admin`）与 `demo_member`（→ `member`）并登录。
3. 把关台：`demo_member` 逐条 `POST /api/v1/reviews/{target_type}/{target_id}/submit`，`demo_admin` 逐条 `POST …/decide` 选择 `approved`，把 4 出处 + 13 节点 + 16 题审到 `approved`（无自审；审计记录由服务端写入）。
4. `validate_content_pack.py … --db q1.db` 只读校验 → `import_content_pack.py --package … --db …` 导入内容包：新增 11 rubric、4 题型卡、11 条 `question_links`（更新题目内联 `rubric` 与 `question_types`，每题写一条 `link_content` 审计）。
5. 把关台：`demo_member` 提交、`demo_admin` 审核通过 11 rubric 与 4 题型卡。
6. `demo_member` 逐条 `POST /api/v1/new-question-types` 创建 3 条新题型草稿（`draft`、`version=1`）→ 逐条提交审核 → `demo_admin` 审核到 `approved`（迁移 0010 起把关台支持 `new_question_type`）。
7. 公开读接口核对可见性：`/questions?status=approved` 16、`/knowledge-nodes?status=approved` 13、`/knowledge-edges` 18、`/sources?status=approved` 4、`/rubrics?status=approved` 11、`/question-types?status=approved` 4、`/new-question-types?status=approved` 3。
8. 只读查询 `q1.db` 输出 `counts`，合并 WAL 并清理 `q1.db-wal`/`q1.db-shm` 残留，让产物是可搬运的 `q1.db` + `files/`。

2027-01-01 实测 counts（`.cache/demo-build/demo-data`，`--fresh`）：

```json
{"questions": 16, "rubrics": 11, "question_types": 4, "new_question_types": 3, "knowledge_nodes": 13, "knowledge_edges": 18, "sources": 4, "figures": 1, "assets": 1, "accounts": 2, "audit_logs": 116}
```

其中 `audit_logs = 116`：审核流转 51 个目标 × 2（submit + approve）= 102（4 出处 + 13 节点 + 16 题 + 11 rubric + 4 题型卡 + 3 新题型），新题型创建 3，内容包 `link_content` 11。新题型 ID 由服务端每次随机生成（`nqt_` + uuid4 hex），不固定。

### 4.1 用演示库启动服务端

构建完成后，把服务端环境变量指向输出目录即可直接使用演示库（不要改动 `server/data/`）：

```powershell
# PowerShell
$env:Q1_DB_PATH = "D:\deepseekproject\Q1\.cache\demo-build\demo-data\q1.db"
$env:Q1_FILES_DIR = "D:\deepseekproject\Q1\.cache\demo-build\demo-data\files"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000
```

```bash
# Git Bash
export Q1_DB_PATH=/d/deepseekproject/Q1/.cache/demo-build/demo-data/q1.db
export Q1_FILES_DIR=/d/deepseekproject/Q1/.cache/demo-build/demo-data/files
./.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir server --port 8000
```

预览包分发时把构建出的 `q1.db` 与 `files/` 一起带上，并由启动脚本/说明把 `Q1_DB_PATH`/`Q1_FILES_DIR` 指到它们即可；`files/` 内是内容寻址的 1 张自建示意图（1259 字节）。

## 5. 演示账号

| 用户名 | 演示口令 | 角色 | 说明 |
| --- | --- | --- | --- |
| `demo_admin` | `demo-admin-2027` | `admin`（首个注册账号） | 可提交审核、审核决定（`decide`）、下架（`archive`）；不能审核自己提交的内容 |
| `demo_member` | `demo-member-2027` | `member` | 可提交审核、创建新题型草稿等；不能调用 `decide`/`archive` |

**以上仅为演示口令、非真实凭据**：只存在于自建演示库与本文档中，不用于任何真实部署。演示库所有内容都由 `demo_member` 提交、`demo_admin` 审核，没有自审记录。

## 6. 与真实数据的边界

- 演示包所有实体均自编（`sources` 全部 `level=C`、`source_type=self_authored`）；数据文件（`.json`/`.jsonl`）不含 `user_upload`、`gaokao_real`、`study_guide` 等真实教辅/用户来源标记，不含真实姓名、学校、班级等个人信息。
- 示意图 `figures/tape-demo.png` 由标准库 `zlib`/`struct` 程序生成（640×180 纸带与 5 个计数点），不是真实实验照片，也不含任何教辅原图。
- 本目录不引用也不读取 `corpus/`、`server/data/`、`docs/research/sources/`、`docs/research/intake/` 与仓库外 `D:\归档\资料`；构建只写 `--out` 指定目录。
- 真实本地库 `server/data/q1.db`、真实教辅内容、用户数据不进入本目录、不随预览包分发；需要真实数据时仍按原流程在本地个人库导入，与本演示包互不影响。
- 演示数据中出现的公式、知识点表述均为自编演示表述（如自由落体演示取 `g = 10 m/s²`），不作为教学或命题依据。

## 7. 自测

```powershell
.\.venv\Scripts\python.exe -m pytest server/tests/test_demo_pack.py -q -p no:cacheprovider
```

测试全部在 pytest 临时目录内构建演示库（`tmp_path` / `tmp_path_factory`），不触碰 `server/data/`、不联网；覆盖：演示包自编口径与规模下限、构建产物 counts 与全部关键资源 `approved`、`demo_member` 登录读 approved 新题型列表与读接口数量、`demo_admin` 可见待审且可继续走新题型审批状态机、非 `--fresh` 拒绝覆盖与 `--fresh` 清空重建。
