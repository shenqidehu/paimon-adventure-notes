# 第二周周报与问题清单（S1-W2：2027-01-01 ～ 01-07 计划窗口，2026-12-27～28 提前完成）

- 状态：`final`（第二周收口）
- 关联：[任务卡 TASK-S1-W2-01](TASK-S1-W2-01.md)、[开工计划](PLAN-20261225-正式开工.md) 第 5 节、[第一周周报](WEEK1-REPORT-20261231.md)、[STATUS](STATUS.md)

## 1. 概览

- 用户 2026-12-27 指示“开工第二周，样板文件暂为物理选修一第一章，已存至题库”“样板文件格式为 JSON 的纯文本和题目图像”，指定样板文件 `corpus/entities/questions.jsonl`（157 题）＋配套 `sources/knowledge_nodes/knowledge_edges/audit_logs/figures.jsonl` 与 5 张题目图像。
- 第二周六件事全部落盘并通过离线测试：① 录入管线；② 手动录入与编辑、内容寻址资源目录与哈希校验；③ 教学路径配置 API 与物理/数学样板；④ 导入模板（JSON 纯文本 + 题目图像）、校验脚本、通用导入器与自建示例包；⑤ 账户/会话骨架（scrypt 密码哈希、Bearer 会话、把关台换 Bearer、三实体 PATCH 收紧 `status`）；⑥ 周末全链路验收测试 7 条。
- 真实样板已导入本地个人库（`server/data/q1.db` 与 `server/data/files`，均 gitignore、不入库、不对外分发）：第一章 157 题（2026-12-28 00:16 本地）→ 第二章新增 107 题（2026-12-28 00:50 左右，用户指示“导入新增部分并推送”），两章合计 **264 题**、141 知识节点、139 条关系、645 条出处、264 条审计、5 张题目图像（5 个内容寻址资产）。**未进入公开仓库**。
- 全量测试：`pytest server/tests -q` → **2813 passed**（第一周 2533 + 第二周新增 280）；`ruff check` 与 `ruff format --check` 通过；`tools/check_env.py`、`tools/check_links.py`、`.cache/md_check.py` 通过。第二周收口时未创建 commit/push；随后按用户 2026-12-28 指示“导入新增部分并推送，记得更新网页”提交推送 `0854808`（含第二章 107 题导入记录与网页 v0.4 文案同步）。

## 2. 完成项

### 2.1 A1 账户/会话骨架（`impl-auth`）

- `server/app/auth.py`：`hash_password`/`verify_password`（标准库 `hashlib.scrypt`，n=16384、r=8、p=1、dklen=32、16 字节随机盐，格式 `scrypt$16384$8$1$<salt>$<hash>`，无填充 base64url；坏格式一律 False）、`new_session_token`（`secrets.token_urlsafe(32)`）、`hash_session_token`（SHA-256 hex）、`extract_bearer_token`。
- `server/app/schemas/auth.py`：`RegisterRequest`（username 3..64 正则 `^[A-Za-z0-9_.-]+$`、password 8..128、display_name 可选）、`LoginRequest`、`UserOut`、`SessionOut`（`token_type="bearer"`），全部 `extra="forbid"`。
- `server/app/repositories/auth.py`：`register_user`（首个注册用户为 `admin`，后续 `member`；重名 409 `USERNAME_TAKEN`；密码只存哈希）、`authenticate_user`（失败统一 None）、`create_session`（只存 `token_hash`；`expires_at=now+ttl`）、`resolve_session`（JOIN users，未撤销且未过期）、`revoke_session`、`get_user`。
- `server/app/deps.py`：追加 `get_current_user`（解析 `Authorization: Bearer <token>`；缺失/格式错/无效/过期/已撤销 → 401 `UNAUTHENTICATED`，统一格式不回显 token）。
- `server/app/api/auth.py`：`POST /auth/register`（201）、`POST /auth/login`（200；失败 401 `INVALID_CREDENTIALS`）、`POST /auth/logout`（204，撤销当前会话）、`GET /auth/me`（200）。
- 测试 `server/tests/test_auth.py` 95 条（纯函数、仓储、API、过期/撤销、并发同名注册恰一成功、库中无明文密码/令牌）。

### 2.2 A2 把关台换 Bearer + PATCH `status` 收紧（`impl-tighten`）

- `server/app/api/reviews.py`：submit/decide/archive/withdraw 四个写路由改用 `Depends(get_current_user)`，`actor_id=str(user["id"])`；读路由（`/reviews/audit-logs`、`/reviews/audit-logs/{id}`、`/reviews/pending`）保持公开。member 越权 403、自审 403 `SELF_REVIEW_FORBIDDEN`、状态机 409、审计 `submitted_by`/`reviewed_by` 写 users.id 的语义不变。
- `server/app/schemas/sources.py`、`knowledge.py`、`questions.py`：`SourceUpdate`/`KnowledgeNodeUpdate`/`QuestionUpdate` 移除 `status` 字段（同步从不可空元组移除）；PATCH 带 `status`（合法/非法/null/混传）一律 422 `VALIDATION_ERROR` 且整行不落库。POST、GET、列表 `status` 过滤不变；`usage_scope=global` 许可校验仍以合并后的当前行 `status` 为准。
- 既有测试更新：`test_reviews_api.py`、`test_week1_acceptance.py` 的 `seed_user` 同时写入确定性会话（`token="test-token-<user_id>"`、库中只存 SHA-256、`expires_at` 远期），请求头改 `Authorization: Bearer ...`；`test_sources_api.py`、`test_knowledge_api.py`、`test_questions_api.py` 用测试夹具 `_set_*_status`（仅 fixture 直接 SQL 置状态）准备列表过滤/许可矩阵/并发降级数据；原“PATCH status 成功”用例改为断言 422 且回读整行不变；`usage_scope=global` 许可矩阵继续覆盖。
- HTTP 校验顺序：`get_current_user` 为 FastAPI 依赖，先于路由内 `target_type` 白名单校验执行——未知 `target_type` + 缺/无效 Bearer 返回 401 `UNAUTHENTICATED`（认证通过后仍 422 类型 → 403 角色 → 404 目标 → 403 动作级 → 409 状态机）；缺 Bearer + 非法请求体也先 401。已在 `test_authorization_order_is_fixed` 覆盖。

### 2.3 B 录入管线（`impl-ingest`）

- `server/app/storage.py`：`ContentAddressedStore`——`sha256/<前2位>/<sha256>` 目录布局、同目录临时文件 + `os.replace` 原子写、已存在同大小复用、`read_bytes/exists/verify/verify_all`；目录只在 `put_bytes` 时创建；文件名只来自哈希；并发同 blob 写入有进程内锁与 `PermissionError` 重试。
- `server/app/ingest/recognizers.py`：`Recognizer` Protocol、`RecognitionResult`/`RecognizedItem`、确定性 `MockRecognizer`（`name="mock"`，1 条候选，`stem.latex=[]` 合法草稿、`confidence=0.0`）、`get_recognizer`（未知 422 `UNKNOWN_RECOGNIZER`）、`register_recognizer`/`RECOGNIZERS` 注册表。
- `server/app/ingest/handlers.py`：`make_ingest_handlers(settings)` → `{"ingest.recognize": handler}`，供常驻 `JobWorker` 复用。
- `server/app/repositories/ingest.py`：资产（按 sha256 幂等）、figures（按 id 幂等）、批次/页面/条目（自动编号、状态机、白名单合并、`None` 删除键、`edited`/version+1）、`recognize_page`（单事务写 `jobs` done 记录 + recognized 条目 + 页面 recognized + 批次 ready；识别失败先落库页面/任务 failed 再抛 500 `RECOGNITION_FAILED`）、`submit_item`（单事务：建 draft 题 → `pending_review`/version=2 → 写 `submit_review`/`pending`/`target_version=2` 审计 → 条目 `submitted` + `question_id`；载荷不全 422 `INGEST_PAYLOAD_INCOMPLETE` 仅字段名；重复 409；内容重复 409 `QUESTION_DUPLICATE` 且条目不变）。
- `server/app/repositories/questions.py`：仅在末尾追加 `create_question_in_transaction(conn, data)`（调用方已处于事务；去重 + 插入 draft + 回读），既有函数/常量未动。
- `server/app/api/ingest.py`：14 条路由——`POST /assets`（raw body，Content-Type 白名单 jpeg/png/webp/pdf，空 422 `EMPTY_UPLOAD`、超限 413 `PAYLOAD_TOO_LARGE`、新 201/重复 200、filename 只记录 basename）、`GET /assets/{id}`、`GET /assets/{id}/content`（重算哈希，坏 blob 500 `ASSET_CORRUPTED`）、`GET /figures/{id}`（含 `content_url`）、`POST /ingest/batches`、`GET /ingest/batches`、`GET /ingest/batches/{id}`、`POST /ingest/batches/{id}/pages`、`GET /ingest/pages/{id}`、`POST /ingest/pages/{id}/recognize`、`POST /ingest/batches/{id}/items`、`GET /ingest/items/{id}`、`PATCH /ingest/items/{id}`、`POST /ingest/items/{id}/submit`。写路由 Bearer，读路由公开；上传路由在 `run_in_threadpool` 内自建连接完成落盘+登记（避免跨线程使用同步依赖的连接）。
- 测试 `server/tests/test_ingest_api.py` 50 条（上传/去重/415/422/413/路径穿越/损坏 blob、未登录 401、批次页面自动编号与重复、mock 识别与 job 记录、未知识别器、失败落库后重试、handlers/worker、PATCH 合并与 422/400、锁定与 discarded、提交审核全字段/审计/载荷不全/重复内容、member 提交 + admin 审批闭环、自审 403、真实注册登录 Bearer 集成、并发上传恰一 201、并发提交恰一 200、SQL 注入/畸形 ID 404、统一错误格式）。

### 2.4 C 教学路径配置（`impl-teaching`）

- `server/app/schemas/teaching_paths.py`：`VolumeRule`、`NodeOverride`、`TeachingPathCreate`/`Update`/`Out`/`ListOut`、`ApplyNodeChange`、`ApplyResultOut`（`extra="forbid"`）。
- `server/app/repositories/teaching_paths.py`：`create/get/list/update/delete/apply`，单 `BEGIN IMMEDIATE` 事务；`is_default=True` 时同 subject+stage 其他配置置 0；`apply` 按 `volume_rules`（volume 精确匹配，后出现覆盖先出现）再按 `node_overrides` 计算目标 path/note，只更新有变化的节点（`version+1`），写一条 `audit_logs`（`target_type="other"`、`action="apply_teaching_path"`、`decision="not_applicable"`、`details={"applied": n, "unchanged": m}`），配置行 version+1；重复 apply 幂等（`applied=0`）。
- `server/app/api/teaching_paths.py`：`POST /teaching-paths`（201，Bearer）、`GET /teaching-paths`（公开，过滤 subject/stage/status + 游标分页）、`GET /teaching-paths/{id}`（公开）、`PATCH /teaching-paths/{id}`（Bearer）、`DELETE /teaching-paths/{id}`（204，Bearer）、`POST /teaching-paths/{id}/apply`（Bearer）。
- 样板配置（自建、可入库）：`shared/samples/teaching-paths/physics-senior.json`（`人教版 必修第三册` → `skip`、`人教版 选择性必修第一册` → `normal`、`人教版 选择性必修第二册` → `pending` 需先补修必修三；兼容无空格与 D4 测试口径；说明选必一前置只挂真实需要的必修一/必修二力学与初中光学基础，不把必修三设为前置）、`math-senior.json`（`人教A版必修第二册`/`必修第二册` → `normal`，第六章 平面向量及其应用）。
- 测试 `server/tests/test_teaching_paths.py` 39 条。

### 2.5 D 导入模板、校验脚本、通用导入器（`impl-import`）

- `shared/import-templates/README.md` + `manifest.schema.json`：导入包格式 `q1-import-v1`——`manifest.json` + `entities/{sources,knowledge_nodes,knowledge_edges,questions,audit_logs}.jsonl` + `figures.jsonl` + 图像文件；字段定义表、引用闭合、哈希口径、错误码、导入器语义。
- `shared/import-templates/sample-import/`：自建示例包（3 出处、4 节点、3 关系、3 题、1 张自建 PNG 图、1 条 figures、audit_logs 空），全部自编短题，不含任何用户素材。
- `tools/import_template/validate_import_package.py`（标准库）：校验 manifest、JSONL、字段/枚举/必填、引用闭合、`content_hash`（现行口径）、图像文件存在/类型/sha256/size；输出 JSON 报告，错误只含文件/行号/字段/代码；有错 exit 1。
- `tools/import_template/import_entities.py`（标准库 + sqlite3）：`--package <包目录>` 或 `--entities-dir <dir> --root <dir>`；`--db`、`--files-dir`、`--dry-run`、`--rehash`；单事务导入 assets → figures → sources → knowledge_nodes（按 parent 拓扑排序）→ knowledge_edges → questions → audit_logs；`INSERT OR IGNORE` 风格幂等（同 id 内容不同报 `CONFLICT_EXISTING_ROW` 整体回滚）；`--rehash` 用现行 `compute_content_hash` 重算旧口径题（默认关闭，默认仍严格报 `CONTENT_HASH_MISMATCH`；重算后重复报 `DUPLICATE_CONTENT_HASH`）；输出 JSON 统计（`imported`/`skipped`/`assets_written`/`rehashed`）。
- 测试 `server/tests/test_import_package.py` 57 条（校验脚本、导入器、幂等、回滚、旧口径 `--rehash`、示例包经 API 入库→member 提交→admin 审核 approved→`GET /questions?status=approved`→审计两条）。

### 2.6 真实第一章样板本地导入（Lead）

- **导入时快照（2026-12-28 00:16 本地完成）**：源为 `corpus/entities/questions.jsonl`（157 题，第一章「动量守恒定律」）+ `sources.jsonl`（386）+ `knowledge_nodes.jsonl`（71）+ `knowledge_edges.jsonl`（70，全为 `contains`）+ `audit_logs.jsonl`（157 条 approve）+ `figures.jsonl`（5，题目图像）+ `corpus/books/phy-xb1-main/figures/*.jpg`（5 张）。复核期间并行数据处理会话又向 `corpus/entities/` 追加了内容（当前已非 157 题快照），`server/data/q1.db` 未重新导入。
- **第二章新增导入（2026-12-28 00:50 左右，用户指示“导入新增部分并推送”）**：并行数据处理会话产出第二章「机械振动」107 题后，`import_entities.py --entities-dir corpus/entities --root corpus --db server/data/q1.db --files-dir server/data/files --dry-run --rehash` → `ok: true, rehashed: 264`；实际导入 → `imported {sources:259, knowledge_nodes:70, knowledge_edges:69, questions:107, audit_logs:107}`、`skipped {assets:5, figures:5, sources:386, knowledge_nodes:71, knowledge_edges:70, questions:157, audit_logs:157}`、`assets_written:0`、`rehashed:107`；第二次运行全部 `skipped`（645/141/139/264/264、`rehashed:0`）。本地库两章合计：**questions 264 全 approved（choice 195 / experiment 19 / fill_blank 2 / solution 48）、knowledge_nodes 141 全 normal（volume 均「人教版 选择性必修第一册」）、knowledge_edges 139 全 contains、sources 645、audit_logs 264、figures 5、assets 5**；`PRAGMA foreign_key_check` 空、`integrity_check` ok、`content_hash` 无重复、5 个 blob 哈希/大小一致、figures 无孤儿；API `GET /questions?status=approved&limit=200` 两页 200+64=264、`GET /knowledge-nodes?limit=200` → 141、`GET /knowledge-edges?limit=200` → 139、`GET /sources` 分页正常。仅本地、gitignore、不入库；`corpus/` 原文件只读未改动。
- 口径差异：corpus 的 `content_hash` 是旧口径（`sha256(json.dumps({"subject","stem": <纯文本>,"options","answer"}, sort_keys=True, separators=(",",":")))`，无 `question_form`、`stem` 为纯文本）；现行 D5 口径为 `{"subject","question_form","stem"(对象),"options","answer"}`。导入用 `--rehash` 按现行口径重算 157 题哈希（不改其他字段），避免后续 API 去重/PATCH 重算口径不一致；dry-run 报 `rehashed: 157`。
- 导入命令：`.\.venv\Scripts\python.exe tools/import_template/import_entities.py --entities-dir corpus/entities --root corpus --db server/data/q1.db --files-dir server/data/files --rehash` → `imported: {assets:5, figures:5, sources:386, knowledge_nodes:71, knowledge_edges:70, questions:157, audit_logs:157}`、`assets_written:5`、`rehashed:157`；第二次运行全部 `skipped`（幂等）。
- 导入后实测（Lead 本地验证脚本）：7 张表数量全部符合；`questions` 全部 `approved`（choice 114、experiment 11、solution 32）；`knowledge_nodes` 全部 `normal`；`PRAGMA foreign_key_check` 空；5 个资产 blob 重算 SHA-256 与大小全部一致；`figures` 无孤儿；2 道题带 `figure_refs`；`GET /api/v1/questions?status=approved&limit=200` 返回 157 条；`GET /api/v1/knowledge-nodes?limit=200` 返回 71 条（默认 `limit=50` 时第一页 50 条 + `next_cursor`，第二页 21 条）；5 个 `GET /api/v1/figures/{id}` + `content_url` 均 200。
- 说明：第一章数据仅 5 张题目图像（第 1 讲 p6 的 5 张截图）；其余题目以文字图意/截图信息写入题干，无独立图像文件——这是上游数据现状，不是导入缺失。
- `server/data/q1.db`、`server/data/files/` 均被 `.gitignore` 覆盖，仅本地；`corpus/` 与 `tools/data_prep/` 仍仅本地。

### 2.7 E 周末全链路验收（Lead）

- `server/tests/test_week2_acceptance.py` 7 条：迁移 0004 往返；账户/会话与库中无明文密码/令牌；上传→批次/页面→mock 识别（job done）→校对/打标→提交（建题 pending_review + 审计）→ admin 审核 approved→`GET /questions?status=approved` 可见；手动录入草稿→补全→提交、admin 自提自审 403、未登录写 401；三实体 PATCH status 422 且不落库、正确路径走把关台；教学路径物理/数学样板与重复 apply 幂等；示例导入包校验→导入临时库→API 读取 figure/content→示例题经把关台 approved。
- 修复的测试适配：`server/tests/test_jobs.py` 并发首次迁移断言由 `[1,2,3]` 改为 `[1,2,3,4]`；`server/tests/test_week1_acceptance.py` 迁移往返断言扩展为 0001→0004（31 表，含 0004 新增 6 表）与回滚顺序 4/3/2/1/None。

## 3. 测试与质量门禁（实测）

| 命令 | 结果 |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest server/tests -q` | **2813 passed**（约 4.5 分钟；`impl-ingest` 最终全量 2813 passed in 271.94s；Lead 复跑见交接） |
| `pytest server/tests/test_auth.py -q` | 95 passed |
| `pytest server/tests/test_ingest_api.py -q` | 50 passed |
| `pytest server/tests/test_teaching_paths.py -q` | 39 passed |
| `pytest server/tests/test_import_package.py -q` | 57 passed |
| `pytest server/tests/test_week2_acceptance.py -q` | 7 passed |
| `ruff check --no-cache server/app server/tests` | All checks passed!（62 files） |
| `ruff format --check server/app server/tests` | 62 files already formatted |
| `ruff check --config server/pyproject.toml tools/import_template` | All checks passed!（3 files） |
| 校验示例包 | `ok: true`、counts 3/4/3/3/0/1、exit 0 |
| `tools/check_env.py` / `check_links.py` / `.cache/md_check.py` | 见交接与 STATUS 交接日志 |

## 4. S1 验收标准对照（更新）

| 标准 | 状态 |
| --- | --- |
| `shared/` 契约首批落地并校验 | done（12 JSON Schema + 静态 OpenAPI 骨架；第二周新增 `manifest.schema.json` 与样板 JSON；静态 OpenAPI 仍未补业务路由，第三周） |
| FastAPI 可启动，health/capabilities 正常 | done |
| SQLite WAL + 迁移可回滚 | done（0001～0004，31 表） |
| 五组业务 API 与离线测试通过 | done（sources/knowledge/questions/reviews/jobs，35 路由） |
| 录入管线（上传→识别/校对→打标→审核）接口走通；教学路径可配置 | **done**（第二周：录入管线 14 路由 + 账户/会话 4 路由 + 教学路径 6 路由 + 全链路验收 7 条；合计 59 个 HTTP 操作） |
| 备份/恢复演练通过 | todo（第三周） |
| `check_links` 通过；仓库无密钥/个人信息/未授权素材 | 通过（真实样板仅在本地 `server/data/`，未入库） |
| 开工前自检通过；每轮交接记录在 STATUS | done |
| S1 验收报告与 S2 开工清单 | doing（周报已有；S1 验收报告待第三周） |
| AI 配置/提示词/记忆/基线契约与表骨架校验通过 | done（S1 范围；完整功能 S3） |

## 5. 遗留问题与风险

1. **录入识别为同步 mock**：`recognize_page` 在 `BEGIN IMMEDIATE` 事务内同步调用识别器（mock 毫秒级）；真实慢 OCR 应改走 queued job + `JobWorker`（`make_ingest_handlers` 已提供入口）。识别成功写一条 `status='done'` 的 `jobs` 记录（`type='ingest.recognize'`），不是真正的异步队列执行。
2. **上传协议**：`POST /assets` 用 raw body + `Content-Type`，不是 multipart（未引入 `python-multipart` 依赖）；客户端需按 raw body 上传；最大 20 MiB 可配（`Q1_MAX_UPLOAD_BYTES`，上限 100 MiB）。图片尺寸 `width/height` 未解析（Pillow 非服务端依赖）。
3. **录入管线未做真实切题/OCR**：mock 只返回 1 条占位候选；真实识别器可通过 `register_recognizer` 注册。
4. **PATCH `status` 收紧只在 HTTP 层**：`repositories/knowledge.py` 的 `NODE_UPDATABLE_COLUMNS` 与 `repositories/questions.py` 的 `QUESTION_UPDATABLE_COLUMNS` 仍含 `status`（仓储直调可写）；建议后续在仓储层移除并更新相关测试。
5. **认证覆盖范围**：把关台写路由、录入管线写路由、教学路径写路由要求 Bearer；既有 `sources`/`knowledge-nodes`/`knowledge-edges`/`questions`/`jobs` 的 CRUD 写接口与 `/assets` 读接口仍为本地单机无鉴权（S1 骨架边界）；后续统一收紧时需更新既有测试。
6. **教学路径配置无状态流转 API**：`TeachingPathCreate/Update` 不含 `status`，创建后固定 `draft`；`apply` 不检查 status；`is_default` 互斥已实现。样板额外含 3 条无空格人教版 volume 规则（兼容 D4 测试口径）。
7. **导入器 `--rehash` 与两章导入**：第一章 157 题（`rehashed:157`）+ 第二章新增 107 题（`rehashed:107`）的旧口径 `content_hash` 均已按现行 D5 口径重算入库（共 264 题），未回写 corpus；如未来出现“同内容不同 id”会报 `DUPLICATE_CONTENT_HASH` 并整体回滚；导入未改动 corpus 原文件（只读）。**导入时点**：第一章于 2026-12-28 00:16（本地）完成（当时 questions 157 / knowledge_nodes 71 / knowledge_edges 70 / sources 386 / audit_logs 157 / figures 5）；复核期间（00:38 之后）并行数据处理会话向 `corpus/entities/` 追加第二章内容（questions 264、knowledge_nodes 141、knowledge_edges 139、sources 645、audit_logs 264、figures 5）；**2026-12-28 00:50 左右按用户指示“导入新增部分并推送”已导入第二章新增 107 题**（imported sources 259 / knowledge_nodes 70 / knowledge_edges 69 / questions 107 / audit_logs 107、rehashed 107；第二次全部 skipped），本地库现为两章合计 264 题（645/141/139/264/264/5），见 2.6 节。本报告涉及“第一章 157 题”的表述均指导入时第一章快照。
8. **样板数据边界**：`corpus/`、`tools/data_prep/`、`server/data/` 均仅本地且 gitignore；`corpus/README.md` 与 `corpus/entities/*.jsonl` 的 `content_hash` 仍是旧口径（未回写 corpus）；公开仓库仅含通用模板、自建示例与工具。
9. **既有遗留仍在**：`prompt_versions` 发布只读保护（S3 前）、懒迁移跨进程并发、外部直插坏行 500、环/变式链深度上限 1000、静态 OpenAPI 未补全 5 组业务路由与新路由、包级导出未补、`source` 审核版本由审计链维护、`X-Actor-Id` 已从把关台移除（`test_ingest_api.py` 的兼容头已清理为仅 Bearer）。
10. **`test_week1_acceptance.py` 迁移断言**已随 0004 更新为 `[1,2,3,4]`/31 表；`test_jobs.py` 并发首次迁移断言更新为 `[1,2,3,4]`。
11. 全量测试耗时约 4.5～6 分钟；`pytest` 仍有 1 条第三方 `StarletteDeprecationWarning`。

## 6. 独立复核（W2-01-V）

`verifier-w2` 只读复核结论：**通过（有建议），实现/测试/安全无必须修复项**。

- 独立实测：全量 `2813 passed in 302.32s`；`ruff check` All checks passed、`ruff format --check` 62 files、`tools/import_template` 3 files 通过；OpenAPI 41 paths / **59 operations**；迁移后 **31 表**；测试条数分布与 STATUS 逐项一致。
- 独立脚本 4 个（`.cache/w2_verify/`，未入库）：`verify_main.py` 245 项、`verify_import.py` 53 项、`verify_real.py` 28 项、`verify_security.py` 10 项，合计 **336 项检查 0 失败**。覆盖：账户（首个 admin、重名 409、密码错 401 同文案、库中无明文密码/token、并发同名注册 1×201+7×409）；把关台（4 写路由缺/伪造 Bearer 401、member decide 403、自审 403、admin 审别人 200、审计 actor 为 users.id、读路由带坏 Authorization 仍 200）；PATCH status（三实体合法/非法/null/混传全 422 且 status/version/updated_at/混传字段不变；`usage_scope=global` 矩阵继续生效）；上传（401/415/422/413/201/重复 200、哈希一致、路径穿越仅记录 basename 且无越界落盘、篡改 blob → 500 `ASSET_CORRUPTED`）；录入链路（批次 open→processing→ready、页面 uploaded→recognized、job done、mock 草稿可直接提交、PATCH edited/version+1、submit 后 pending_review/version=2/审计 submit_review/pending、admin approved 后 `GET /questions?status=approved` 可见、重复提交/PATCH 409 `INGEST_ITEM_LOCKED`、载荷不全 422 仅字段名、同内容 409 `QUESTION_DUPLICATE` 且 item 不变、自审 403）；教学路径（物理样板 skip/normal/pending、数学样板独立、审计 `apply_teaching_path`、重复 apply `applied=0`、`is_default` 互斥、无 Bearer 401）；导入器（示例包 ok/导入计数/幂等/dry-run 不写/坏哈希与冲突整体回滚/6 种 `image_file` 与 manifest 路径穿越均 `INVALID_PATH` 且无越界写入/旧口径 `--rehash` 导入与 dry-run/`--entities-dir --root`）；错误泄露（畸形 JSON、非法 query、SQLi 路径参数 → 统一格式且不回显输入/SQL）；安全（67 个变更文件中真实密钥 0、corpus 真实实体 id 1458 个命中 0、题干片段 331 个命中 0、图像字节 5 个哈希命中 0、实现/测试/工具/样例代码本机绝对路径 0；5 个新测试文件全 `tmp_path`，全量测试前后 `server/data` 文件数与哈希不变；`corpus/`、`server/data/`、`tools/data_prep/`、`.cache/` 均被忽略）。
- 真实样板只读抽查（在 `.cache/w2_verify/work_real` 副本上执行，`server/data` 基线 6 文件哈希前后一致）：sources 386 / knowledge_nodes 71 / knowledge_edges 70 / questions 157（全 approved：choice 114、experiment 11、solution 32）/ audit_logs 157 / figures 5 / assets 5；`PRAGMA foreign_key_check` 空、`integrity_check` ok；5 个 blob 哈希与大小一致、无孤儿；157 题 `content_hash` 均为现行口径且无重复；`GET /questions?status=approved&limit=200` → 157；`GET /knowledge-nodes?limit=200` → 71（默认 `limit=50` → 50 + next_cursor，第二页 21）；`GET /knowledge-edges?limit=200` → 70；`GET /sources` 分页 200+186=386；`GET /reviews/audit-logs?limit=200` → 157；5 个 figure + content_url 200 且字节哈希/大小/Content-Type 与 assets 一致。
- 文档：`check_links.py` 967 链接 / 75 文件；`.cache/md_check.py` 125 文件 0 问题；`check_env.py` 通过 12 / 警告 1（未提交改动）/ 失败 0。
- 复核建议的处理（Lead）：① 周报“`GET /knowledge-nodes` 返回 71”已改为 `?limit=200` 并注明默认分页 50+21；② 已注明“导入时快照 157 题”与并行会话追加后的 corpus 规模；随后（2026-12-28 00:50 左右）已按用户指示导入第二章新增 107 题，本地库两章合计 264 题；③ `shared/import-templates/README.md` 中的本机资料根目录路径改为“仓库外本地资料根目录（见 AGENTS.md）”；④ 其余登记项（PATCH status 仅 HTTP 层、既有 CRUD 写接口仍公开、同步 mock 识别等）已列入第 5 节。

## 7. 下一步（第三周：2027-01-08～01-13）

1. 备份/恢复：SQLite 单文件 + `server/data/files` 内容寻址目录打包、恢复校验与回滚演练（含 0004 的 assets/figures 引用）。
2. P1 评测脚本/黄金样例骨架（真实答卷评测待素材）。
3. 契约测试补齐：静态 `shared/openapi/q1-server-v1.yaml` 补全 9 组路由（含 auth/ingest/teaching-paths）与统一 422 `ErrorResponse`；`manifest.schema.json` 纳入契约测试。
4. S1 验收演练：示例数据入库→审核→发布→备份→恢复；整理验收报告。
5. 文档/CHANGELOG 更新；S2 准备清单（数学平面向量 + 物理动量样板内容与评分细则素材）。
6. 遗留加固：认证覆盖统一（既有 CRUD 写接口）、仓储层移除 `status` 白名单、真实识别器接入评估、备份恢复。
