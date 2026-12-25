# server/ — Windows 服务端（S1 内容底座）

- 状态：**S1 第一周完成（D1～D7 全部 done）**——2026-12-25 D1（包骨架、FastAPI 最小可运行、SQLite WAL 连接与迁移工具、12 个 JSON Schema + OpenAPI 骨架、冒烟测试）；2026-12-26 D2（迁移 `0002_business_core` 业务 10 表 + 22 索引、`0003_ai_skeleton` AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引）；2026-12-27 D3（出处簿 `/sources*` 6 路由、许可规则、核验追加、PATCH 原子化许可校验）；2026-12-28 D4（知识库 `/knowledge-nodes*` 5 路由 + `/knowledge-edges*` 5 路由、树/环/级联、教学路径 `normal/skip/pending` 与物理样例）；2026-12-29 D5（题库 `/questions*` 5 路由、SHA-256 内容哈希去重、变式关系、AI 信息字段、严格子模型口径）；2026-12-30 D6（把关台 `/reviews/*` 7 路由、`X-Actor-Id` 轻量身份、越权/自审拒绝、每次流转写 `audit_logs`、`source` 审核版本由审计链维护）；**2026-12-31 D7 完成：任务队列 `/jobs*` 5 路由 + asyncio `JobWorker`（原子认领、成功 done 清 `error`、失败指数退避 `base·2^(attempt-1)`、`max_attempts` → failed、未知 type 失败、running 中取消保持 cancelled、并发认领恰一、`run_forever`）**。全量测试 `2533 passed`；第一周周报见 [WEEK1-REPORT-20261231.md](../docs/plans/WEEK1-REPORT-20261231.md)。实时进度见 [STATUS.md](../docs/plans/STATUS.md)。
- 职责：FastAPI + SQLite（WAL）；出处簿、知识库、题库、把关台、录入管线、任务队列、备份恢复、账户/会话骨架；V3 起加服务端 AI 配置中心、记忆、项目级基线、数据包、客户端 Agent、打印任务；局域网 HTTP API。
- 目录布局：

```text
server/
  pyproject.toml          # 包定义与依赖（paimon-notes-server / 源码包 app）
  .env.example            # 环境变量占位符（Q1_INSTANCE_ROLE / Q1_UPSTREAM_PUBLISH / Q1_DB_PATH）
  README.md
  app/
    __init__.py           # __version__ = "0.1.0"
    config.py             # 环境变量配置：Settings / load_settings / get_settings / ConfigError
    errors.py             # AppError / BadRequestError / UnauthorizedError / ForbiddenError / NotFoundError / ConflictError / UnprocessableError
    deps.py               # get_db：连接 + apply_migrations 懒迁移 + 关闭（health/capabilities 不触发建库）
    main.py               # create_app() 应用工厂 + 统一错误格式（AppError/HTTP/校验/500）；模块级 app 供 uvicorn 使用
    worker.py             # asyncio JobWorker：JobContext/JobResult、run_once/run_forever、失败退避、取消协作、默认 noop handler、error 基本脱敏、_MIGRATION_LOCK
    api/
      __init__.py         # 导出 health_router / sources_router / knowledge_router / questions_router / reviews_router / jobs_router
      health.py           # GET /api/v1/health、GET /api/v1/capabilities
      sources.py          # 出处簿 6 路由 + validate_usage_scope（global 许可规则）
      knowledge.py        # 知识库节点 5 路由 + 关系 5 路由（父节点/环/级联规则）
      questions.py        # 题库 5 路由（内容哈希去重、变式父题/环/删除保护、AI 信息）
      reviews.py          # 把关台 7 路由（submit/decide/archive/withdraw + audit-logs + audit-logs/{id} + pending）
      jobs.py             # 任务队列 5 路由（POST/GET /jobs、GET /jobs/{id}、POST /jobs/{id}/cancel、POST /jobs/{id}/retry）
    schemas/
      __init__.py
      sources.py          # Pydantic v2 严格模型：SourceCreate/SourceUpdate（model_fields_set）/SourceOut/核验/子结构/DateTimeUTC/HttpUrlString
      knowledge.py        # 节点/关系 Pydantic v2 严格模型：7 枚举、NodeDescription/TextbookMapping/SupplementaryMapping、Create/Update/Out/ListOut
      questions.py        # 题库 Pydantic v2 严格模型：6 枚举、Stem/QuestionOption/AnalysisStep/Analysis/ScoringPoint/InlineRubric/Variation/QuestionAiInfo、Create/Update/Out/ListOut
      reviews.py          # 把关台 Pydantic v2 模型：ReviewTargetType/ReviewDecision/ReviewStatus/AuditTargetType/AuditDecision、ReviewDecideRequest、AuditLogOut、ReviewActionOut、AuditLogListOut、PendingItemOut、PendingListOut
      jobs.py             # 任务队列模型：JobStatus、JobCreate、JobOut（15 字段）、JobListOut
    repositories/
      __init__.py
      sources.py          # 参数化 SQL、白名单列、src_+uuid4 ID、cursor 分页、update_source_checked（单事务重读+合并+校验+更新）
      knowledge.py        # 参数化 SQL、kn_/ke_+uuid4、*_checked 单事务校验回调、parent_chain_contains（深度上限 1000）、IntegrityError 兜底转译
      questions.py        # 参数化 SQL、q_+uuid4、compute_content_hash、*_checked 单事务校验回调、json_each/json_extract 过滤、variation_parent_chain_contains（上限 1000）
      reviews.py          # 把关台仓储：REVIEW_TARGETS 白名单映射、latest_submitter（rowid DESC）、apply_transition（单 BEGIN IMMEDIATE 事务校验+UPDATE+写 audit_logs+回读）、list_audit_logs/list_pending、IntegrityError 兜底
      jobs.py             # 任务队列仓储：JOB_COLUMNS、job_+uuid4、create_job 幂等键单事务查重、claim_next_job 原子认领、mark_done（成功 error=NULL）、mark_failed_attempt（仅 running）、cancel_job/retry_job/is_cancelled、MAX_SQLITE_INTEGER=2**63-1
    db/
      __init__.py         # 导出 connect / apply_migrations / rollback_last 等
      connection.py       # connect(path)：WAL、foreign_keys=ON、busy_timeout=5000、sqlite3.Row
      transaction.py      # transaction(conn)：显式 BEGIN IMMEDIATE/COMMIT，异常与 BaseException 回滚，拒绝嵌套
      migrations.py       # 迁移注册表、apply_migrations、rollback_last（显式事务，逐条执行）
      migrations/
        0001_init.up.sql / .down.sql   # 最小占位表 app_meta
        0002_business_core.up.sql / .down.sql   # 业务 10 表（sources/knowledge_nodes/knowledge_edges/question_types/questions/rubrics/audit_logs/jobs/users/sessions）+ 22 索引
        0003_ai_skeleton.up.sql / .down.sql     # AI 8 表 + memories_fts（FTS5 外部内容表 trigram）+ 3 触发器 + 6 索引
  tests/
    __init__.py
    conftest.py           # 隔离 Q1_* 环境变量；client fixture（TestClient）
    test_health.py        # 52 条：health/capabilities/配置解析/统一错误格式
    test_db.py            # 17 条：WAL/外键/迁移往返/失败回滚/幂等
    test_contracts.py     # 60 条：12 个 Schema 元校验、示例、缺必填、AI 无明文 api_key、OpenAPI 结构
    test_smoke.py         # 4 条：health、capabilities、迁移往返、契约校验
    test_db_business.py   # 360 条：业务 10 表列/枚举/JSON/CHECK/外键/唯一/索引/往返（隔离目录 0001+0002）
    test_db_ai.py         # 33 条：AI 8 表/FTS5 同步/主键非空与拒绝 NULL/重复/约束/外键/索引/往返（隔离目录 0001+0003）
    test_sources_api.py   # 256 条：出处簿 CRUD/许可矩阵/分页/核验/注入/持久化/并发降级 vs global/并发 PATCH+DELETE
    test_knowledge_api.py # 485 条：节点/关系 CRUD、树/环/级联、教学路径物理样例、过滤分页、jsonschema、注入/特殊 id
    test_questions_api.py # 481 条：题目 CRUD、严格子模型 422、哈希/去重/并发、变式关系、AI 信息、过滤分页、注入/特殊 id
    test_reviews_api.py   # 409 条：把关台状态机全矩阵（5 类×6 状态×6 动作）、身份/越权/自审、审计字段与 jsonschema、审计查询/待审列表、并发 decide/submit/withdraw、事务回滚、注入/特殊 id
    test_jobs.py          # 366 条：jobs 模型/仓储/API、幂等键、取消/重试、worker 成功/失败退避/未知类型/取消协作/并发认领/run_forever、tokens 上限、error 脱敏、首次并发锁、注入/特殊 id
    test_week1_acceptance.py # 10 条：周验收冒烟（health/capabilities、迁移全量往返 25 表、12 schema、AI 表骨架/FTS、sources/knowledge/questions/reviews/jobs 最小闭环）
  data/                   # 运行期 SQLite 主库（gitignore，不入库）
```

- 环境变量（见 `.env.example`，真实值不入库）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `Q1_INSTANCE_ROLE` | `self_hosted` | 实例角色，只接受精确的 `self_hosted` / `official`；`official` 仅显式配置时允许 |
| `Q1_UPSTREAM_PUBLISH` | `false` | 接受 `true/false/1/0/yes/no`（大小写不敏感）；自建实例恒为 `false`；S1 不实现推送接口 |
| `Q1_DB_PATH` | `server/data/q1.db`（相对仓库根） | 相对路径相对仓库根解析，绝对路径原样保留；运行期数据目录已 gitignore |

- 已实现接口（前缀 `/api/v1`）：
  - `GET /api/v1/health` → 200 `{"status": "ok", "version": "0.1.0"}`。
  - `GET /api/v1/capabilities` → 200 `{"instance_role": "self_hosted", "upstream_publish": false, "features": []}`；`features` 只列真实已实现能力，S1 不声称 V3 功能。
  - 未匹配路径 / 方法不允许 / 校验失败 / 未捕获异常统一返回 `{"error": {"code": "STRING_CODE", "message": "...", "details": {}}}`（如 404 → `NOT_FOUND`，405 → `METHOD_NOT_ALLOWED`），不透传堆栈、内部路径或框架 `detail`。
  - **出处簿（2026-12-27，D3）**：
    - `POST /api/v1/sources` → 201 `SourceOut`（创建固定 `status=draft`；`id` 为 `src_`+uuid4 hex；默认 `usage_scope=local_only`、`verification_records=[]`、`locator` 6 子字段全 null、`ai_info.generated=false`）。
    - `GET /api/v1/sources` → 200 `{"items": [...], "next_cursor": ...}`；过滤 `level`/`status`/`source_type`/`usage_scope`，`limit` 1..200 默认 50，按 `id` 升序 cursor 分页（`id > cursor`）。
    - `GET /api/v1/sources/{id}` → 200 / 404 `SOURCE_NOT_FOUND`。
    - `PATCH /api/v1/sources/{id}` → 200；部分更新，`model_fields_set` 区分未提供与显式 null（可空字段可清空，不可空字段显式 null 422）；空 `{}` → 400 `EMPTY_UPDATE`；许可校验在 `update_source_checked` 的单 `BEGIN IMMEDIATE` 事务内对“最新现有行 + patch”执行，失败 422 整体回滚；不存在 404。
    - `DELETE /api/v1/sources/{id}` → 204 无 body / 404。
    - `POST /api/v1/sources/{id}/verifications` → 201 更新后的 `SourceOut`（追加一条核验记录；`verified_at` 省略或 null 时填服务端 UTC，显式带偏移统一转 UTC 毫秒；非法 422；不存在 404）。
    - 许可规则 `validate_usage_scope`：`usage_scope=global` 仅允许 `level in (A,B)` 且 `source_type not in (user_upload, web)` 且 `status in (approved, approved_with_changes)`；`local_only`/`personal` 不限；违反 → 422 `USAGE_SCOPE_NOT_ALLOWED`（`details={"field": "usage_scope"}`）。
    - 错误码：`SOURCE_NOT_FOUND`(404)、`EMPTY_UPDATE`(400)、`USAGE_SCOPE_NOT_ALLOWED`(422)、`VALIDATION_ERROR`(422)、`INTERNAL_ERROR`(500)。
  - **知识库（2026-12-28，D4）**：
    - `POST /api/v1/knowledge-nodes` → 201 `KnowledgeNodeOut`（`id` 为 `kn_`+uuid4 hex；`status=draft`、`version=1`；默认 `stage=senior`、`exam_frequency=unknown`、`difficulty=1`、`teaching_path=normal`、`key_point/difficult_point=false`；省略 `description` 补默认对象）。
    - `GET /api/v1/knowledge-nodes` → 200 `{"items": [...], "next_cursor": ...}`；过滤 `subject`/`stage`/`node_type`/`teaching_path`/`status`/`parent_id`/`root_only`，`limit` 1..200 默认 50，按 `id` 升序 cursor 分页；`root_only=true` 与 `parent_id` 同给 → 422 `INVALID_FILTER`。
    - `GET /api/v1/knowledge-nodes/{id}` → 200 / 404 `KNOWLEDGE_NODE_NOT_FOUND`；`PATCH` → 200（部分更新，`model_fields_set` 区分显式 null；可空字段 `module`/`volume`/`parent_id`/`teaching_path_note` 可清空；`version` 自增、`updated_at` 刷新；父节点不存在 404、自父 422 `SELF_PARENT`、多级环 422 `PARENT_CYCLE`，校验与写入在同一 `BEGIN IMMEDIATE` 事务内基于最新行；空 `{}` 400 `EMPTY_UPDATE`）；`DELETE` → 204 / 404 / 有子节点 409 `KNOWLEDGE_NODE_HAS_CHILDREN`（删节点级联删除其作为 from/to 的关系边）。
    - `POST /api/v1/knowledge-edges` → 201 `KnowledgeEdgeOut`（`id` 为 `ke_`+uuid4 hex、`version=1`、`description=null`、`sources=[]`；`from==to` 422 `SELF_LOOP_EDGE`；端点不存在 404 `KNOWLEDGE_NODE_NOT_FOUND`；重复 `(from,to,relation_type)` 409 `KNOWLEDGE_EDGE_EXISTS`）；`GET /api/v1/knowledge-edges`（过滤 `from_node_id`/`to_node_id`/`relation_type` + 分页）；`GET/PATCH/DELETE /api/v1/knowledge-edges/{id}`（`PATCH` 可改 `relation_type`/`description`/`sources`，改类型冲突 409，端点不可改 422，`version` 自增；`DELETE` 204/404 `KNOWLEDGE_EDGE_NOT_FOUND`）。
    - 关系类型：`contains`/`prerequisite`/`successor`/`easily_confused`/`cross_chapter_same_origin`/`method_related`；**`prerequisite` 语义：from 是 to 的前置**（物理样例：必修一力学/必修二力学/初中光学 → 选必一；必修三 → 选必二）。
    - 教学路径：`normal`（正常）/`skip`（跳过，如学校教学跳过物理必修三）/`pending`（待补，如选必二需先补修必修三）+ `teaching_path_note`；仅标记与筛选，不硬编码教材规则；`status` PATCH 可按枚举修改（状态机与审计留痕由 D6 统一收紧）。
    - 错误码：`KNOWLEDGE_NODE_NOT_FOUND`(404)、`KNOWLEDGE_EDGE_NOT_FOUND`(404)、`KNOWLEDGE_EDGE_EXISTS`(409)、`KNOWLEDGE_NODE_HAS_CHILDREN`(409)、`SELF_LOOP_EDGE`(422)、`SELF_PARENT`(422)、`PARENT_CYCLE`(422)、`EMPTY_UPDATE`(400)、`INVALID_FILTER`(422)、`VALIDATION_ERROR`(422)、`INTERNAL_ERROR`(500)。
  - **题库（2026-12-29，D5）**：
    - `POST /api/v1/questions` → 201 `QuestionOut`（`id` 为 `q_`+uuid4 hex；`status=draft`、`version=1`；`content_hash` 服务端计算；默认 `options=[]`、`analysis={steps:[],note:null}`、`rubric={rubric_id:null,total_points:null,scoring_points:[]}`、`difficulty=basic`、`ownership=local`、`owner_account_id=null`、`variation=null`、`ai_info={generated:false,其余 null}`；`subject`/`question_form`/`stem`/`answer` 必填）。
    - `GET /api/v1/questions` → 200 `{"items": [...], "next_cursor": ...}`；过滤 `subject`/`question_form`/`difficulty`/`status`/`ownership`/`knowledge_point`（`json_each` 精确匹配）/`content_hash`（64 位小写 hex）/`parent_id`（`json_extract(variation,'$.parent_id')`）/`variation_type`，`limit` 1..200 默认 50，按 `id` 升序 cursor 分页。
    - `GET /api/v1/questions/{id}` → 200 / 404 `QUESTION_NOT_FOUND`；`PATCH` → 200（部分更新，`model_fields_set` 区分显式 null；可空 `variation`/`owner_account_id` 可清空；`version` 自增、`updated_at` 刷新；改哈希输入字段重算 `content_hash`，与其他题重复 409 `QUESTION_DUPLICATE` 整体回滚；空 `{}` 400 `EMPTY_UPDATE`）；`DELETE` → 204 / 404 / 有其他题以它为父题 409 `QUESTION_HAS_VARIANTS`。
    - 严格子模型口径：显式提供 `stem`/`analysis`/`rubric`/`variation`/`ai_info` 时 Schema required 子字段必须齐全（缺一 422 `VALIDATION_ERROR`；可空字段可显式 `null` 但必须出现）；省略整个 `analysis`/`rubric`/`ai_info` 才用默认工厂；`stem` 必填且 `text`/`latex`/`figure_refs` 齐全；`variation` 省略或 `null` 表示无变式关系。
    - **内容哈希规范化口径**：`content_hash = sha256(json.dumps({"subject","question_form","stem","options","answer"}, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode("utf-8")).hexdigest()`（小写 64 位 hex）；`stem` 含 `text`/`latex`/`figure_refs` 全量；`options` 顺序敏感；`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`difficulty`/`sources`/`variation`/`ai_info`/`ownership`/`owner_account_id`/`original_image_refs` 不参与哈希。同内容再次 POST → 409 `QUESTION_DUPLICATE`，`details={"existing_id": "<id>"}`。
    - 变式关系：`original` 且 `parent_id` 非空 → 422 `INVALID_VARIATION`；父题不存在 → 404 `QUESTION_NOT_FOUND`（details `{"field":"variation.parent_id"}`）；`parent_id == 自身` → 422 `SELF_VARIATION`；多级环 → 422 `VARIATION_CYCLE`（深度上限 1000）；`{"variation": null}` 清除关系；5 种非 original 类型 `variant_a`/`variant_b`/`variant_c`/`same_type`/`same_method_hard`。
    - AI 信息：`ai_info{generated, model, prompt_version, generated_at, validated, notes}` 6 子字段必填；`generated_at` 带时区统一转 UTC 毫秒；`ownership`（`local`/`personal`/`global`）与 `owner_account_id`（可空、可显式 null 清空）。
    - 错误码：`QUESTION_NOT_FOUND`(404)、`QUESTION_DUPLICATE`(409)、`QUESTION_HAS_VARIANTS`(409)、`SELF_VARIATION`(422)、`VARIATION_CYCLE`(422)、`INVALID_VARIATION`(422)、`EMPTY_UPDATE`(400)、`VALIDATION_ERROR`(422)、`INTERNAL_ERROR`(500)。
  - **把关台（2026-12-30，D6）**：
    - `POST /api/v1/reviews/{target_type}/{target_id}/submit` → 200 `ReviewActionOut`；`draft`/`rejected`/`archived` → `pending_review`；目标类型 `source`/`knowledge_node`/`question`/`question_type`/`rubric`（其余 422 `INVALID_REVIEW_TARGET_TYPE`）；目标不存在 404 `REVIEW_TARGET_NOT_FOUND`。
    - `POST /api/v1/reviews/{target_type}/{target_id}/decide` → 200；body `{"decision": "approved|approved_with_changes|rejected", "comment": str|null}`（comment ≤2000）；仅 `pending_review` 可审；仅 admin；自审 403 `SELF_REVIEW_FORBIDDEN`（admin 也不能审自己提交的，需另一位 admin）。
    - `POST /api/v1/reviews/{target_type}/{target_id}/archive` → 200；仅 admin；`approved`/`approved_with_changes` → `archived`。
    - `POST /api/v1/reviews/{target_type}/{target_id}/withdraw` → 200；提交者本人或 admin；`pending_review` → `draft`。
    - `GET /api/v1/reviews/audit-logs` → 200 `AuditLogListOut`；过滤 `target_type`（13 项）、`target_id`、`action`、`decision`（8 项）、`limit` 1..200 默认 50、`cursor`（按 `id` 升序）；`GET /api/v1/reviews/audit-logs/{id}` → 200/404 `AUDIT_LOG_NOT_FOUND`。
    - `GET /api/v1/reviews/pending` → 200 `PendingListOut`；`target_type` 可选（5 项；给定时只查该类按 `target_id` 升序；不给时合并 5 类按 `(target_type, target_id)` 字典序），`limit` 1..200 默认 50，`cursor` 不透明。
    - **轻量身份**（本卡不做登录/会话；第二周账户/会话骨架再换 Bearer 会话）：请求头 `X-Actor-Id` 查 `users` 表；缺失/空白 401 `UNAUTHENTICATED`；未知 401 `UNKNOWN_ACTOR`；`member` 可 submit/withdraw 本人，decide/archive 403 `FORBIDDEN`；非提交人且非 admin withdraw 403 `FORBIDDEN`；授权以事务内查到的 `users.role` 为准。
    - **状态机**：`draft|rejected|archived → pending_review`（submit）；`pending_review → approved|approved_with_changes|rejected`（decide）；`approved|approved_with_changes → archived`（archive）；`pending_review → draft`（withdraw）；其余 409 `INVALID_STATUS_TRANSITION`（`details={"from","to"}`），数据/审计不变。校验顺序固定：422 目标类型 → 401 身份 → 403 角色 → 404 目标 → 403 动作级 → 409 状态机。
    - **审计留痕**：每次成功流转在同一 `BEGIN IMMEDIATE` 事务内写一条 `audit_logs`（`id` `al_`+uuid4、`action` submit_review/approve/approve_with_changes/reject/archive/withdraw、`decision` pending/目标状态/archived/not_applicable、`submitted_by`、`reviewed_by`、`comment`（仅 decide）、`details={"from","to"}`、`target_version`、`created_at` UTC 毫秒），符合 `audit_log.schema.json`；失败/越权/409 不写审计。
    - **`source` 审核版本口径**（Lead 裁决）：`sources.version` 是 TEXT 版次字符串不可自增；`source` 的整数审核版本号由 `audit_logs.target_version` 链维护（无审计记录初值 1，每次流转 +1，首次 submit 后 2）；流转响应/`list_pending` 的 `version` 为该整数；`GET /sources/{id}.version` 仍返回版次字符串。其余 4 表用表内整数 `version = version + 1`，GET 读回一致。
    - 错误码：`UNAUTHENTICATED`(401)、`UNKNOWN_ACTOR`(401)、`FORBIDDEN`(403)、`SELF_REVIEW_FORBIDDEN`(403)、`REVIEW_TARGET_NOT_FOUND`(404)、`AUDIT_LOG_NOT_FOUND`(404)、`INVALID_STATUS_TRANSITION`(409)、`INVALID_REVIEW_TARGET_TYPE`(422)、`VALIDATION_ERROR`(422)、`INTERNAL_ERROR`(500)。`errors.py` 新增 `UnauthorizedError`/`ForbiddenError`。
  - **任务队列（2026-12-31，D7）**：
    - `POST /api/v1/jobs` → 201 新建 `JobOut`（`id` 为 `job_`+uuid4 hex；`status=queued`、`attempts=0`、`tokens=0`；`type` 1..100 字符、`payload_ref` ≤500、`idempotency_key` 1..200、`model`/`prompt_version` ≤100）；同 `idempotency_key` 第二次 → 200 返回已有 `JobOut`（不新建、不重置状态）；无 key 各自新建。
    - `GET /api/v1/jobs` → 200 `JobListOut`（过滤 `status`/`type`、`limit` 1..200 默认 50、`cursor`，按 `id` 升序）；`GET /api/v1/jobs/{id}` → 200 / 404 `JOB_NOT_FOUND`。
    - `POST /api/v1/jobs/{id}/cancel` → 200 `JobOut`（queued/running → cancelled，`finished_at`/`updated_at` 设置；终态 409 `JOB_NOT_CANCELLABLE`；不存在 404）；`POST /api/v1/jobs/{id}/retry` → 200（仅 failed → queued，`attempts=0`、`error`/`started_at`/`finished_at` 清空；其他 409 `JOB_NOT_RETRYABLE`；不存在 404）。
    - **`JobWorker`（`app/worker.py`，asyncio，无第三方依赖）**：`JobWorker(db_path, handlers=None, *, max_attempts=3, backoff_base_s=0.5, sleep=None)`；默认 handler `{"noop": _noop_handler}`（返回 `JobResult(result_ref="noop:ok", tokens=0)`）；`run_once()` 原子认领一个 queued 任务（`claim_next_job` 单 `BEGIN IMMEDIATE` 事务）→ 执行 sync/async handler（返回 `None`/`str`/`JobResult`）→ 成功 `mark_done`（仅 `status='running'` 时生效；**成功时 `error = NULL`**；已取消保持 cancelled 不写 result/tokens/error）→ 失败（`Exception`）记录 `error`（`类型: 消息`，经 `_sanitize_message` 基本脱敏后截断 500，不写堆栈）→ `attempts < max_attempts` 回 queued 并 `await sleep(backoff_base_s * 2**(attempt-1))`，否则 failed（`finished_at=now`，不再认领）；未知 type 按失败处理；`CancelledError`/`BaseException` 原样传播（任务保持 running，S1 无回收机制）；`run_forever(stop_event, poll_interval_s)` 循环直到 stop_event；`JobResult.tokens` 须为 `0..2**63-1` 的 int（bool/负/超限按非法返回值走失败尝试）；`connect` + `apply_migrations` 在 `_MIGRATION_LOCK` 内（同进程首次并发不 `database is locked`；锁在 handler 执行前释放；跨进程首次 WAL/迁移竞争属 D3 登记基础层缺陷）。
    - 口径：`jobs` 表沿用 0002 的 15 列（无 `available_at`），退避在 worker 内 sleep；S1 不保证 exactly-once（失败重试可能重复执行）；不接真实 AI/OCR（`noop` 为示例 handler）；`handlers` 映射完全替换默认（不自动合并 `noop`）；`JobContext.is_cancelled()`/`ctx.conn` 仅 handler 执行期间可用；`create_job` 的 `idempotency_key is not None` 即查重（空串直调也幂等；API 层 `min_length=1` 拒绝空串 422）；UNIQUE 异常且无法重查时兜底 409 `JOB_DUPLICATE`。
    - 错误码：`JOB_NOT_FOUND`(404)、`JOB_NOT_CANCELLABLE`(409)、`JOB_NOT_RETRYABLE`(409)、`JOB_DUPLICATE`(409 兜底)、`VALIDATION_ERROR`(422)、`INTERNAL_ERROR`(500)。
- 数据库迁移约定：迁移文件放在 `app/db/migrations/`，成对命名 `<版本号>_<小写标识符>.up.sql` / `.down.sql`，版本号递增；脚本每条语句以分号结束、不在同一行写多条、不写 `BEGIN`/`COMMIT` 等事务控制语句（工具自行管理事务）。**不要**在 `migrations/` 目录里放 `__init__.py`（否则会遮蔽同名的 `migrations.py` 模块）。当前迁移：`0001_init`（`app_meta`）→ `0002_business_core`（业务 10 表）→ `0003_ai_skeleton`（AI 8 表 + FTS5）；表结构只建表/约束/索引/触发器。截至 2026-12-31 第一周收口：出处簿、知识库、题库、把关台、任务队列五组 API 已落地（D3～D7，共 35 个 HTTP 操作）；AI 8 表仅表骨架（S1 只落契约与表骨架，不做完整后台/自动提取，S3 起实现）。
- 常用命令（在仓库根执行，解释器统一用 `.venv`）：

```powershell
.\.venv\Scripts\python.exe -m pip install -e "server[dev]"
.\.venv\Scripts\python.exe -c "import app; print(app.__version__)"
.\.venv\Scripts\python.exe -m pytest server/tests -q
.\.venv\Scripts\python.exe -m pytest server/tests/test_smoke.py -q
.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/capabilities
```

- 契约：`shared/schemas/*.schema.json`（12 个：source、knowledge_node、knowledge_edge、question、question_type、rubric、audit_log、ai_provider_config、model_route、prompt_template、memory_item、ai_baseline_package）与 `shared/openapi/q1-server-v1.yaml`；枚举/字段补充说明见 [shared/README.md](../shared/README.md)。实现与测试以契约为准。静态 `q1-server-v1.yaml` 目前仅含 `health`/`capabilities`，其余业务路由见 FastAPI 自动 `/openapi.json`（静态 yaml 待第三周契约补齐，含统一 422 `ErrorResponse`）。
- 依赖说明：运行时 `fastapi`、`uvicorn`（版本约束不高于 `.venv` 已装版本）；开发依赖 `pytest`、`httpx`、`jsonschema`、`ruff` 仅放 `[project.optional-dependencies] dev`。不装全局包、不引入重依赖。当前 `.venv` 未装 PyYAML / rfc3339-validator，契约测试只用标准库 + jsonschema。
- 边界：本模块不包含任何反代/上游适配代码；通过抽象的 OpenAI 兼容接口（`baseUrl + token`）调用独立仓库的 AI 网关，网关可整体移除（AI 功能降级）。核心安装不包含 Mem0/LangMem；密钥不入库、不进日志。
- 必读：[AGENTS.md](../AGENTS.md)、[规范总览](../docs/standards/README.md)、[规范 03 工程规范](../docs/standards/03-engineering-standards.md)、[规范 04 安全与隐私](../docs/standards/04-security-and-privacy.md)、[需求 v1.5](../docs/product/requirements-v1.5.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)、[V3 契约草案](../shared/contracts-v3.md)、[AI 契约草案](../shared/contracts-ai-v3.md)、[开工计划](../docs/plans/PLAN-20261225-正式开工.md)、[首日任务卡](../docs/plans/TASK-S1-D1.md)、[第二天任务卡](../docs/plans/TASK-S1-D2.md)、[第三天任务卡](../docs/plans/TASK-S1-D3.md)、[第四天任务卡](../docs/plans/TASK-S1-D4.md)、[第五天任务卡](../docs/plans/TASK-S1-D5.md)、[第六天任务卡](../docs/plans/TASK-S1-D6.md)、[第七天任务卡](../docs/plans/TASK-S1-D7.md)、[第一周周报](../docs/plans/WEEK1-REPORT-20261231.md)。
