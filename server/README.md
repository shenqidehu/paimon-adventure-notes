# server/ — Windows 服务端（S1 内容底座）

- **状态（2027-01-01 收口，S3 后置项落地）**：全量 `pytest server/tests -q -p no:cacheprovider`（TEMP/TMP 指向可写 `.tools/tmp`）→ **3347 passed in 937.16s（0:15:37），exit=0**；`ruff check` 全通过、`ruff format --check` 121 files；`tools/gen_openapi.py --check` 通过，静态 OpenAPI **107 paths / 156 operations / 141 个 422 / 20 tags**（`ai` 组 34→36）。本轮：① `deps.get_optional_user` + 新题型可见性（匿名/其他成员只见 `approved`/`approved_with_changes` 与本人草稿，admin 见全部；非公开详情 404；`NQT_PUBLIC_STATUSES`）；② 五个列表（echo items、practice/grading sessions、selection-sheets、new-question-types）返回全量 `total`（`COUNT(*)`，不受 limit/cursor 影响）；③ `backup.py` counts 11→33 表 + `_BASE_COUNT_TABLES` 旧备份兼容；④ `app/s3_ai/executor.py` 受控执行：`POST /api/v1/ai/chat`（Bearer 登录用户；按管理员配置的任务路由→provider；无路由/停用/缺密钥 409；OpenAI 兼容非流式；密钥仅内存解析进 `Authorization`，响应/用量/审计/错误不回显；出网 allowlist、不跟重定向、禁环境代理、响应体上限 4 MiB、超时取路由、有限重试；错误 504/503/502/409 映射）与 `GET /api/v1/admin/ai/usage`（仅 admin；`items`/`next_cursor`/`total`/`summary` 聚合）；每次执行写 `ai_usage_logs`，失败另写 `audit_logs`（复用 `ai_provider_config`，未新增枚举/迁移）；⑤ `server/tests/test_s3_ai_chat.py` 9 用例（本地 `ThreadingHTTPServer` mock，不联网）；`test_s3_d_api.py` 可见性/total 测试、`test_backup_restore.py` 旧备份兼容测试、`test_week3_contracts.py` 常量更新；新增 `server/tests/test_demo_pack.py` 4 用例（自建演示数据包）。**刻意不改**：批阅 finalize/writeback 不写 `questions.rubric`（个人数据 vs 总库；rubric 管理接口审核后不回写内联为内容侧后置）；`POST/PATCH /rubrics` 写权限/新题型 PATCH 所有权未收紧（沿用 s3_content 口径）；无新迁移。
- **状态（2027-01-01 收尾验证）**：全量 `pytest server/tests -q -p no:cacheprovider`（TEMP/TMP 指向可写的 `.tools/tmp`）→ **3331 passed in 719.27s（0:11:59），exit=0**；`test_s3_notes_api.py::test_concurrent_patch_does_not_lose_versions` 由「两线程共用同一 `TestClient`」改为每线程 `TestClient(client.app)`（修复 SQLite 线程归属的偶发 flake），`test_s3_notes_api.py` 53 passed；`ruff check`/`ruff format --check` 全通过（115 files formatted）；`tools/gen_openapi.py --check` 通过。迁移 0006–0010（无 0005）：notes/note_versions、AI 两表+触发器、print_jobs、S3-D 9 表、audit_logs 重建。
- **状态（2027-01-01 下午，S3-V 复核修订）**：`0010_review_new_question_type` 补历史回填：up 把 `target_type='other'` 且 `details.target='new_question_type'`（0010 之前旧口径）或 `details.original_target_type='new_question_type'`（down 标记）的行归到 `new_question_type` 并去掉标记键；down 把 `new_question_type` 行归并 `other` 时写 `details.original_target_type='new_question_type'`（可往返）。`test_s3_gate_review.py` 迁移测试更新（回填/标记往返）；`reviews.py`/`schemas/reviews.py`/`s3_d.py` 注释计数（6 类 / 14 项）更新；`gen_openapi` 重生成 `--check` 通过。定向测试（gate_review + s3_d_migration + week3_contracts + s3_d_api + reviews_api）**482 passed**。
- **状态（2027-01-01 中午，S3-D 进展 2：新题型接入把关台）**：迁移 `0010_review_new_question_type.{up,down}.sql` 重建 `audit_logs` 的 `target_type` CHECK（14 项，新增 `new_question_type`；旧行与 `idx_audit_logs_target`/`idx_audit_logs_created_at` 保留；down 将 `new_question_type` 行归并为 `other` 后按旧 13 项重建）。`reviews.REVIEW_TARGETS` 6 类（`new_question_type → new_question_types`）；`ReviewTargetType` 6 项、`AuditTargetType` 14 项；`_attach_pending_meta` 新题型分支（title=`title`；summary 依次取 `category`/`how_to_solve`/`test_what`/`new_where` 首个非空，截断 200）；`s3_d.py` 新题型 POST/PATCH 审计 `target_type` 改为 `new_question_type`。新测试 `test_s3_gate_review.py`（6 passed：生命周期/权限/自审/驳回后再编辑再提交/撤回归档/0010 up-down-up 往返）；`test_reviews_api.py` 与 `test_s3_d_api.py` 共 439 passed；`test_s3_gate_review + test_s3_d_migration + test_week3_contracts` 43 passed；`ruff` 全量通过（115 files formatted）；静态 OpenAPI 路由不变（105 paths / 154 ops）。**未做**：并发压测；新题型审阅归档流程的 UI 接线（桌面把关台仍为演示数据）。
- **状态（2027-01-01，S3-D 服务端闭环）**：新增 `app/api/s3_d.py`（`router = APIRouter()`，30 路由 / 5 tags：`echo` 6（回响四阶：加入幂等、列表/详情/更新、`advance` 通过/回落、`summary.to_redo`）、`practice` 5（练习会话：抽 approved 题、作答、自动判分、交卷幂等、可选 `echo_wrong` 写回响）、`grading` 7（批阅台：按 rubric 初始化采分点、逐点人工定夺、`finalize`（pending 未决 409 `GRADING_PENDING_UNRESOLVED`）、无 rubric 不给分、`writeback` 写回响）、`selection-sheets` 8（选题单 CRUD/条目/`assemble` 三分组只读）、`new-question-types` 4（公开读 2 + 草稿写 2，status 仍只经把关台））、`app/schemas/s3_d.py`、`app/repositories/s3_d.py`、迁移 `0009_s3_d.{up,down}.sql`（9 表 + 14 索引：`echo_items`、`echo_events`、`practice_sessions`、`practice_answers`、`grading_sessions`、`grading_points`、`selection_sheets`、`selection_sheet_items`、`new_question_types`）；`main.py` 已挂载 `s3_d_router`；静态 OpenAPI 重生成：**105 paths / 154 operations / 139 个 422 / 20 tags**（新增 `echo`、`practice`、`grading`、`selection-sheets`、`new-question-types`）。测试：`test_s3_d_api.py` + `test_s3_d_migration.py` → 27 passed；契约测试 31 passed。**已知未做**：新题型未接把关台（`reviews.REVIEW_TARGETS` 仍 5 类，审计写 `audit_logs.target_type="other"` + details 标注）；练习错题进回响需显式 `echo_wrong:true`；回响 POST 新建也返回 200（按 `created` 判断）；选题单添加题目不校验 approved；`assemble` 同题多知识点跨组重复计数；`echo_items`/`practice_answers`/`grading_sessions` 的 `question_id` ON DELETE CASCADE；未并发压测。
- **状态（2026-12-31，S3 开工日）**：**S3 服务端补齐主体落地**——迁移 `0006_s3_notes`（notes/note_versions）、`0007_s3_ai`（memory_confirmations、ai_baseline_overrides + prompt_versions 触发器）、`0008_s3_ops`（print_jobs；无 0005）；新模块 `app/api/s3_content.py`（rubric/question_type 草稿写接口 4 个、待审 `include_meta` 标题摘要、教学路径 apply 预览）、`s3_notes.py`（知识总结卡 3 个 + 个人笔记/版本 8 个，tag `notes`）、`s3_ai.py`（AI 配置/提示词版本/记忆/项目级基线 34 个，tag `ai`）、`s3_ops.py`（备份/恢复 4 个 + 打印 7 个，tag `backups`/`print`）；`main.py` 严格挂载 4 个新 router；静态 OpenAPI 重生成：**85 paths / 124 operations / 110 个 422 / 15 个 tags**（新增 `notes`、`backups`、`print`、`ai`），`tools/gen_openapi.py --check` 通过。**后置/未做**：AI 用量/tool-policy/eval/config 导入导出与真实 provider 调用、记忆自动提取/向量（显式拒绝）、备份 counts 仍 11 表（新表随整库快照包含但不在 counts 摘要）、打印无后台 worker/公式渲染/真实硬件、rubric 写不自动回写 `questions.rubric` 内联 JSON、待审标题摘要需显式 `include_meta=true`（默认响应仍 5 字段）。服务端测试：新增 S3 用例（s3_content 59、s3_notes 67、s3_ai 37、s3_ops 15）与既有回归通过情况见 `docs/plans/STATUS.md` 交接日志；未 commit/push。此前状态记录保留如下（历史）。
- 状态：**S2 技术准备完成（2026-12-30，S2-01-A 内容补全包校验/导入器 + S2-01-B rubrics/question-types 读接口 + 备份 counts 扩展 + 自建示例验收测试；S2-C 文件处理待另开对话）**；**S1 三周收口（第一周 D1～D7 + 第二周 W2-01 + 第三周 W3-01 全部 done；2026-12-29 实际完成）**——第一周：2026-12-25 D1（包骨架、FastAPI 最小可运行、SQLite WAL 连接与迁移工具、12 个 JSON Schema + OpenAPI 骨架、冒烟测试）；2026-12-26 D2（迁移 `0002_business_core` 业务 10 表 + 22 索引、`0003_ai_skeleton` AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引）；2026-12-27 D3（出处簿 `/sources*` 6 路由、许可规则、核验追加、PATCH 原子化许可校验）；2026-12-28 D4（知识库 `/knowledge-nodes*` 5 路由 + `/knowledge-edges*` 5 路由、树/环/级联、教学路径 `normal/skip/pending` 与物理样例）；2026-12-29 D5（题库 `/questions*` 5 路由、SHA-256 内容哈希去重、变式关系、AI 信息字段、严格子模型口径）；2026-12-30 D6（把关台 `/reviews/*` 7 路由、越权/自审拒绝、每次流转写 `audit_logs`、`source` 审核版本由审计链维护）；2026-12-31 D7（任务队列 `/jobs*` 5 路由 + asyncio `JobWorker`）。**2026-12-27～28 第二周（W2-01）完成**：账户/会话骨架（`app/auth.py` scrypt 哈希、Bearer 会话只存 token_hash、`/auth/*` 4 路由、`deps.get_current_user`）、录入管线（`app/storage.py` 内容寻址、`app/ingest/` MockRecognizer 可插拔识别与 handlers、`/assets*` `/figures/{id}` `/ingest/*` 14 路由、手动录入/校对/打标/提交审核）、教学路径配置（`/teaching-paths*` 6 路由 + 物理/数学样板 JSON）、把关台 4 写路由改用 Bearer 会话、三实体 PATCH 收紧 `status`（带 status → 422）、迁移 `0004_week2_pipeline` 新增 6 表（共 31 表）；合计 **59 个 HTTP 操作**。第一周全量 `2533 passed` → 第二周全量 `2813 passed` → **第三周（2026-12-29 提前完成）**：`app/backup.py`（`q1-backup-v1` 备份/校验/恢复/演练）+ `tools/backup_restore.py` CLI、静态 OpenAPI 41 paths / 59 operations + 统一 422 `ErrorResponse`（`tools/gen_openapi.py`）、P1 评测骨架（`tools/eval_p1.py` + `shared/samples/eval-p1/`）、S1 验收演练与 `S1-ACCEPTANCE-REPORT.md`/`S2-PREP.md`；全量 **`2894 passed in 340.98s`**（第三周改动未提交未推送）；周报见 [WEEK1-REPORT-20261231.md](../docs/plans/WEEK1-REPORT-20261231.md)、[WEEK2-REPORT.md](../docs/plans/WEEK2-REPORT.md)，验收报告见 [S1-ACCEPTANCE-REPORT.md](../docs/plans/S1-ACCEPTANCE-REPORT.md)。实时进度见 [STATUS.md](../docs/plans/STATUS.md)。
- 职责：FastAPI + SQLite（WAL）；出处簿、知识库、题库、把关台、录入管线、任务队列、备份恢复、账户/会话骨架；V3 起加服务端 AI 配置中心、记忆、项目级基线、数据包、客户端 Agent、打印任务；局域网 HTTP API。
- 目录布局：

```text
server/
  pyproject.toml          # 包定义与依赖（paimon-notes-server / 源码包 app）
  .env.example            # 环境变量占位符（Q1_INSTANCE_ROLE / Q1_UPSTREAM_PUBLISH / Q1_DB_PATH / Q1_FILES_DIR / Q1_MAX_UPLOAD_BYTES / Q1_SESSION_TTL_HOURS）
  README.md
  app/
    __init__.py           # __version__ = "0.1.0"
    config.py             # 环境变量配置：Settings（含 files_dir/max_upload_bytes/session_ttl_hours）/ load_settings / get_settings / ConfigError
    errors.py             # AppError / BadRequestError / UnauthorizedError / ForbiddenError / NotFoundError / ConflictError / UnprocessableError
    deps.py               # get_db：连接 + apply_migrations 懒迁移 + 关闭（health/capabilities 不触发建库）；get_current_user：Bearer 会话 → 用户 dict（失败 401 UNAUTHENTICATED）
    main.py               # create_app() 应用工厂 + 统一错误格式（AppError/HTTP/校验/500）；挂载 health/sources/knowledge/questions/reviews/jobs/auth/ingest/teaching_paths/rubrics/question_types 11 个 router；模块级 app 供 uvicorn 使用
    worker.py             # asyncio JobWorker：JobContext/JobResult、run_once/run_forever、失败退避、取消协作、默认 noop handler、error 基本脱敏、_MIGRATION_LOCK
    backup.py             # 备份/恢复（第三周）：BACKUP_FORMAT="q1-backup-v1"；create_backup（SQLite 在线备份 API 一致快照、WAL 安全、manifest+checksum+引用闭合+counts（11 表，含 S2 rubrics/question_types；旧备份缺这两键兼容））、verify_backup（路径穿越/重复条目拒绝、大小/SHA-256、DB 完整性/外键/迁移版本/引用/counts）、restore_backup（TARGET_EXISTS/force 前置 .pre-restore-<ts>、失败回滚）、drill_backup（备份→校验→恢复到 work_dir/restored→核对 counts/哈希，只读源）；BackupError 稳定错误码
    auth.py               # 密码哈希（标准库 hashlib.scrypt n=16384,r=8,p=1,dklen=32，16 字节随机盐，格式 scrypt$16384$8$1$<salt>$<hash>）、new_session_token（secrets.token_urlsafe(32)）、hash_session_token（SHA-256 hex）、extract_bearer_token
    storage.py            # ContentAddressedStore：sha256/<前2位>/<sha256>、临时文件 + os.replace 原子写、同大小复用、read_bytes/exists/verify/verify_all、并发写进程内锁
    ingest/
      __init__.py
      recognizers.py      # Recognizer Protocol、RecognitionResult/RecognizedItem、MockRecognizer（name="mock"，1 条合法草稿，stem.latex=[]）、get_recognizer（未知 422 UNKNOWN_RECOGNIZER）、register_recognizer/RECOGNIZERS
      handlers.py         # make_ingest_handlers(settings) → {"ingest.recognize": handler}（返回 JobResult(result_ref=f"ingest_page:{page_id}", tokens=0)），供常驻 JobWorker 复用
    api/
      __init__.py         # 导出 health/sources/knowledge/questions/reviews/jobs/auth/ingest/teaching_paths/rubrics/question_types 11 个 router
      health.py           # GET /api/v1/health、GET /api/v1/capabilities
      sources.py          # 出处簿 6 路由 + validate_usage_scope（global 许可规则）
      knowledge.py        # 知识库节点 5 路由 + 关系 5 路由（父节点/环/级联规则）
      questions.py        # 题库 5 路由（内容哈希去重、变式父题/环/删除保护、AI 信息）
      reviews.py          # 把关台 7 路由（submit/decide/archive/withdraw + audit-logs + audit-logs/{id} + pending）；4 个写路由要求 Bearer 会话，读路由公开
      jobs.py             # 任务队列 5 路由（POST/GET /jobs、GET /jobs/{id}、POST /jobs/{id}/cancel、POST /jobs/{id}/retry）
      auth.py             # 账户/会话 4 路由：POST /auth/register（201）、POST /auth/login（200 SessionOut{token,...}）、POST /auth/logout（204，Bearer）、GET /auth/me（200，Bearer）
      ingest.py           # 资产与录入管线 14 路由：POST /assets（raw body）、GET /assets/{id}、GET /assets/{id}/content、GET /figures/{figure_id}、POST/GET /ingest/batches、GET /ingest/batches/{id}、POST /ingest/batches/{id}/pages、GET /ingest/pages/{id}、POST /ingest/pages/{id}/recognize、POST /ingest/batches/{id}/items、GET/PATCH /ingest/items/{id}、POST /ingest/items/{id}/submit；写路由 Bearer，读路由公开
      teaching_paths.py   # 教学路径配置 6 路由：POST/GET /teaching-paths、GET/PATCH/DELETE /teaching-paths/{id}、POST /teaching-paths/{id}/apply；写路由 Bearer，读路由公开
      rubrics.py          # S2 公开读 2 路由：GET /rubrics（question_id/status/limit/cursor 过滤分页）、GET /rubrics/{rubric_id}（404 RUBRIC_NOT_FOUND）；只读，无写接口
      question_types.py   # S2 公开读 2 路由：GET /question-types（status/limit/cursor）、GET /question-types/{question_type_id}（404 QUESTION_TYPE_NOT_FOUND）；只读，无写接口
    schemas/
      __init__.py
      sources.py          # Pydantic v2 严格模型：SourceCreate/SourceUpdate（model_fields_set；第二周起不含 status）/SourceOut/核验/子结构/DateTimeUTC/HttpUrlString
      knowledge.py        # 节点/关系 Pydantic v2 严格模型：7 枚举、NodeDescription/TextbookMapping/SupplementaryMapping、Create/Update（不含 status）/Out/ListOut
      questions.py        # 题库 Pydantic v2 严格模型：6 枚举、Stem/QuestionOption/AnalysisStep/Analysis/ScoringPoint/InlineRubric/Variation/QuestionAiInfo、Create/Update（不含 status）/Out/ListOut
      reviews.py          # 把关台 Pydantic v2 模型：ReviewTargetType/ReviewDecision/ReviewStatus/AuditTargetType/AuditDecision、ReviewDecideRequest、AuditLogOut、ReviewActionOut、AuditLogListOut、PendingItemOut、PendingListOut
      jobs.py             # 任务队列模型：JobStatus、JobCreate、JobOut（15 字段）、JobListOut
      auth.py             # 账户/会话模型：RegisterRequest（username 3..64 正则、password 8..128）、LoginRequest、UserOut（不含 password_hash）、SessionOut（token/token_type/expires_at/user）
      ingest.py           # 资产/批次/页面/条目模型：AssetOut、FigureOut、BatchCreate/BatchOut/BatchDetailOut/BatchListOut、PageCreate/PageOut、ItemCreate/ItemOut、IngestPayload（与 QuestionCreate 同名同校验）、ItemUpdate、RecognizeRequest/RecognizeOut、ItemSubmitOut
      teaching_paths.py   # 教学路径模型：TeachingPathStatus/TeachingPathKind、VolumeRule、NodeOverride、TeachingPathCreate/Update/Out/ListOut、ApplyNodeChange、ApplyResultOut
      rubrics.py          # S2 读模型：ContentStatus、RubricOut（10 字段）、RubricListOut
      question_types.py   # S2 读模型：SimilarityPoints/SolutionFlowStep/PitfallsAndNorms/DifficultyRange、QuestionTypeOut（19 字段）、QuestionTypeListOut
    repositories/
      __init__.py
      sources.py          # 参数化 SQL、白名单列、src_+uuid4 ID、cursor 分页、update_source_checked（单事务重读+合并+校验+更新）
      knowledge.py        # 参数化 SQL、kn_/ke_+uuid4、*_checked 单事务校验回调、parent_chain_contains（深度上限 1000）、IntegrityError 兜底转译
      questions.py        # 参数化 SQL、q_+uuid4、compute_content_hash、*_checked 单事务校验回调、json_each/json_extract 过滤、variation_parent_chain_contains（上限 1000）、create_question_in_transaction（第二周追加，供录入提交复用）
      reviews.py          # 把关台仓储：REVIEW_TARGETS 白名单映射、latest_submitter（rowid DESC）、apply_transition（单 BEGIN IMMEDIATE 事务校验+UPDATE+写 audit_logs+回读）、list_audit_logs/list_pending、IntegrityError 兜底
      jobs.py             # 任务队列仓储：JOB_COLUMNS、job_+uuid4、create_job 幂等键单事务查重、claim_next_job 原子认领、mark_done（成功 error=NULL）、mark_failed_attempt（仅 running）、cancel_job/retry_job/is_cancelled、MAX_SQLITE_INTEGER=2**63-1
      auth.py             # 账户仓储：register_user（首个用户 admin、重名 409 USERNAME_TAKEN、只存哈希）、authenticate_user、create_session（只存 token_hash，expires_at=now+ttl）、resolve_session（未撤销未过期）、revoke_session、get_user
      ingest.py           # 录入仓储：assets/figures 幂等、批次/页面/条目 CRUD（自动编号、状态机、白名单合并、edited/version+1）、recognize_page（单事务写 jobs done + recognized 条目 + 页面 recognized；失败落库 failed 再抛 500 RECOGNITION_FAILED）、submit_item（单事务建题 pending_review/version=2 + submit_review 审计 + item submitted）
      teaching_paths.py   # 教学路径仓储：create/get/list/update/delete/apply（is_default 同 subject+stage 互斥；apply 按 volume_rules 再 node_overrides 更新节点 teaching_path/note/version，写 apply_teaching_path 审计，重复 apply 幂等）
      rubrics.py          # S2 只读仓储：RUBRIC_COLUMNS 10 列、get_rubric、list_rubrics（question_id/status 过滤、id 升序游标分页）
      question_types.py   # S2 只读仓储：QUESTION_TYPE_COLUMNS 19 列、get_question_type、list_question_types（status 过滤、id 升序游标分页）
    db/
      __init__.py         # 导出 connect / apply_migrations / rollback_last 等
      connection.py       # connect(path)：WAL、foreign_keys=ON、busy_timeout=5000、sqlite3.Row
      transaction.py      # transaction(conn)：显式 BEGIN IMMEDIATE/COMMIT，异常与 BaseException 回滚，拒绝嵌套
      migrations.py       # 迁移注册表、apply_migrations、rollback_last（显式事务，逐条执行）
      migrations/
        0001_init.up.sql / .down.sql   # 最小占位表 app_meta
        0002_business_core.up.sql / .down.sql   # 业务 10 表（sources/knowledge_nodes/knowledge_edges/question_types/questions/rubrics/audit_logs/jobs/users/sessions）+ 22 索引
        0003_ai_skeleton.up.sql / .down.sql     # AI 8 表 + memories_fts（FTS5 外部内容表 trigram）+ 3 触发器 + 6 索引
        0004_week2_pipeline.up.sql / .down.sql  # 第二周 6 表：assets、figures、ingest_batches、ingest_pages、ingest_items、teaching_paths + 13 索引
  tests/
    __init__.py
    conftest.py           # 隔离 Q1_* 环境变量（含 Q1_FILES_DIR/Q1_MAX_UPLOAD_BYTES/Q1_SESSION_TTL_HOURS）；client fixture（TestClient）
    test_health.py        # 52 条：health/capabilities/配置解析/统一错误格式
    test_db.py            # 17 条：WAL/外键/迁移往返/失败回滚/幂等
    test_contracts.py     # 60 条：12 个 Schema 元校验、示例、缺必填、AI 无明文 api_key、OpenAPI 结构
    test_smoke.py         # 4 条：health、capabilities、迁移往返、契约校验
    test_db_business.py   # 360 条：业务 10 表列/枚举/JSON/CHECK/外键/唯一/索引/往返（隔离目录 0001+0002）
    test_db_ai.py         # 33 条：AI 8 表/FTS5 同步/主键非空与拒绝 NULL/重复/约束/外键/索引/往返（隔离目录 0001+0003）
    test_sources_api.py   # 266 条：出处簿 CRUD/许可矩阵/分页/核验/注入/持久化/并发降级 vs global/并发 PATCH+DELETE；PATCH 带 status 422
    test_knowledge_api.py # 495 条：节点/关系 CRUD、树/环/级联、教学路径物理样例、过滤分页、jsonschema、注入/特殊 id；PATCH 带 status 422
    test_questions_api.py # 489 条：题目 CRUD、严格子模型 422、哈希/去重/并发、变式关系、AI 信息、过滤分页、注入/特殊 id；PATCH 带 status 422
    test_reviews_api.py   # 413 条：把关台状态机全矩阵（5 类×6 状态×6 动作）、Bearer 身份/越权/自审、审计字段与 jsonschema、审计查询/待审列表、并发 decide/submit/withdraw、事务回滚、注入/特殊 id
    test_jobs.py          # 366 条：jobs 模型/仓储/API、幂等键、取消/重试、worker 成功/失败退避/未知类型/取消协作/并发认领/run_forever、tokens 上限、error 脱敏、首次并发锁、注入/特殊 id
    test_week1_acceptance.py # 10 条：第一周周验收冒烟（health/capabilities、迁移全量往返 0001→0004 31 表、12 schema、AI 表骨架/FTS、五组业务 API 最小闭环）
    test_auth.py          # 95 条：scrypt 哈希/盐/坏格式、注册（首个 admin/重名 409/校验 422）、登录/me/logout、过期/撤销/伪造 401、库中无明文密码与 token、并发同名注册恰一
    test_ingest_api.py    # 50 条：上传（201/200/415/422/413/路径穿越/损坏 blob）、批次/页面、mock 识别与 job 记录、PATCH 校对/打标、手动录入、提交审核（审计/载荷不全/重复内容）、审核闭环、并发上传/提交、注入/畸形 id
    test_teaching_paths.py # 39 条：教学路径配置 CRUD、分页过滤、is_default 互斥、apply（volume_rules/node_overrides/unchanged/审计/幂等/并发）、物理/数学样板、注入/畸形 id
    test_import_package.py # 57 条：示例包校验、导入器导入/幂等/dry-run/坏包回滚、--rehash 旧口径、示例数据经 API 入库→提交→审核 approved
    test_week2_acceptance.py # 7 条：第二周周末全链路验收（迁移 0004 往返、账户/会话、上传→识别→校对/打标→提交→审核 approved、手动录入与自审/越权/401、PATCH status 422、教学路径样板 apply、示例导入包→API→审核发布）
    test_backup_restore.py   # 21 条（第三周）：备份/校验/恢复/演练（WAL 未 checkpoint、files 空/缺、篡改 db/blob/manifest/counts、路径穿越/重复条目/非 zip、TARGET_EXISTS、force 恢复与失败回滚、drill 只读源、CLI 退出码；S2 更新 counts 期望含 rubrics/question_types=0）
    test_week3_contracts.py  # 31 条（第三周）：静态 OpenAPI vs 运行时（45 paths / 63 operations、11 组计数）、59 个 422 统一 ErrorResponse、无 HTTPValidationError、manifest.schema.json 元校验/示例/坏例、教学路径样板、contracts-v3 实现状态注记、gen_openapi --check 幂等
    test_eval_p1.py          # 26 条（第三周）：P1 评测 mock 满分 / imperfect 下降、缺/多/坏预测、报告不回显原文、--out/--self-check/退出码
    test_week3_acceptance.py # 3 条（第三周）：示例数据入库→审核→发布→备份→校验→恢复→恢复库可读；篡改包拒绝与 force 回滚；drill 只读源
    test_content_pack.py     # 202 条（S2-A）：q1-content-v1 校验器/导入器（示例包校验/导入/幂等/dry-run/只读校验、坏例、冲突整体回滚、审计/内容哈希不变）
    test_s2_content_api.py   # 18 条（S2-B）：rubrics/question-types 读接口（列表/详情/过滤/分页/404/422、审核流转、自审/越权）
    test_s2_acceptance.py    # 1 条（S2-D）：自建示例全链路（题目审核→内容包导入→rubric/题型卡审核→读接口→备份/校验/恢复→恢复库可读）
  data/                   # 运行期 SQLite 主库 q1.db 与内容寻址资产 files/（gitignore，不入库；本地个人库，含用户上传样板数据）
```

- 环境变量（见 `.env.example`，真实值不入库）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `Q1_INSTANCE_ROLE` | `self_hosted` | 实例角色，只接受精确的 `self_hosted` / `official`；`official` 仅显式配置时允许 |
| `Q1_UPSTREAM_PUBLISH` | `false` | 接受 `true/false/1/0/yes/no`（大小写不敏感）；自建实例恒为 `false`；S1 不实现推送接口 |
| `Q1_DB_PATH` | `server/data/q1.db`（相对仓库根） | 相对路径相对仓库根解析，绝对路径原样保留；运行期数据目录已 gitignore |
| `Q1_FILES_DIR` | `server/data/files`（相对仓库根） | 内容寻址资产目录根（`sha256/<前2位>/<sha256>`）；只在 `put_bytes` 时创建；相对路径相对仓库根 |
| `Q1_MAX_UPLOAD_BYTES` | `20971520`（20 MiB） | 单文件上传上限；允许 1..104857600（100 MiB）的整数 |
| `Q1_SESSION_TTL_HOURS` | `720`（30 天） | 登录会话有效期（小时）；允许 1..8760 的整数 |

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
    - 教学路径：`normal`（正常）/`skip`（跳过，如学校教学跳过物理必修三）/`pending`（待补，如选必二需先补修必修三）+ `teaching_path_note`；仅标记与筛选，不硬编码教材规则；第二周起 PATCH 不接受 `status`（带 status → 422 `VALIDATION_ERROR`），状态只能经把关台流转；教学路径配置 API 见下“教学路径配置”。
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
    - **身份（2026-12-27 第二周 A2 起）**：4 个写路由要求 `Authorization: Bearer <token>`（`deps.get_current_user` 解析会话 → users；缺失/格式错/无效/过期/已撤销 → 401 `UNAUTHENTICATED`），`actor_id = user["id"]`；不再接受 `X-Actor-Id`。读路由（audit-logs、audit-logs/{id}、pending）保持公开。`member` 可 submit/withdraw 本人，decide/archive 403 `FORBIDDEN`；非提交人且非 admin withdraw 403 `FORBIDDEN`；自审 403 `SELF_REVIEW_FORBIDDEN`；授权以事务内查到的 `users.role` 为准。
    - **状态机**：`draft|rejected|archived → pending_review`（submit）；`pending_review → approved|approved_with_changes|rejected`（decide）；`approved|approved_with_changes → archived`（archive）；`pending_review → draft`（withdraw）；其余 409 `INVALID_STATUS_TRANSITION`（`details={"from","to"}`），数据/审计不变。HTTP 层校验顺序（第二周起）：缺/无效 Bearer 先 401（`get_current_user` 是 FastAPI 依赖，先于路由内校验）；认证通过后：422 目标类型 → 403 角色 → 404 目标 → 403 动作级 → 409 状态机。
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
  - **账户/会话（2026-12-27，第二周 A1）**：
    - `POST /api/v1/auth/register` → 201 `UserOut{id,username,role,display_name,created_at}`；**首个注册用户为 `admin`，后续为 `member`**；用户名 3..64 正则 `^[A-Za-z0-9_.-]+$`、密码 8..128；重名 409 `USERNAME_TAKEN`；只存 scrypt 哈希（`scrypt$16384$8$1$<salt>$<hash>`，16 字节随机盐），不返回 `password_hash`。
    - `POST /api/v1/auth/login` → 200 `SessionOut{token,token_type:"bearer",expires_at,user}`；用户名或密码错 401 `INVALID_CREDENTIALS`（统一文案）；库中 `sessions.token_hash` 只存 `sha256(token)`，明文 token 只此一次返回。
    - `POST /api/v1/auth/logout` → 204（需 Bearer，撤销当前会话）；`GET /api/v1/auth/me` → 200 `UserOut`（需 Bearer）。缺失/格式错/未知/过期/已撤销 token → 401 `UNAUTHENTICATED`。
    - `deps.get_current_user`：从 `Authorization: Bearer <token>` 解析会话 → 用户 dict（id/username/role/display_name/created_at）；`get_db` 未改。
  - **录入管线与资产（2026-12-27～28，第二周 B）**：
    - `POST /api/v1/assets`（Bearer）→ raw body 上传（`Content-Type` 白名单 `image/jpeg|image/png|image/webp|application/pdf`，其余 415 `UNSUPPORTED_MEDIA_TYPE`；空 body 422 `EMPTY_UPLOAD`；超过 `Q1_MAX_UPLOAD_BYTES` 413 `PAYLOAD_TOO_LARGE`）；query `kind`（original/crop/export/other，默认 original）、`filename`（只记录 basename、截断 200 字符，不参与路径）；内容寻址落盘 `files_dir/sha256/<前2位>/<sha256>`；新 201 / 同 sha 已存在 200 返回同一 `AssetOut`；`GET /api/v1/assets/{id}` → 200/404 `ASSET_NOT_FOUND`；`GET /api/v1/assets/{id}/content` → 原始字节（重算哈希，坏 blob 500 `ASSET_CORRUPTED`）；`GET /api/v1/figures/{figure_id}` → 200 `FigureOut`（含 `content_url="/api/v1/assets/{asset_id}/content"`，404 `FIGURE_NOT_FOUND`）。
    - `POST /api/v1/ingest/batches`（Bearer）→ 201 `BatchOut{id:"bat_"+uuid4, title, subject, source_id?, note?, status:"open", created_by, version:1}`；`GET /api/v1/ingest/batches`（公开；过滤 status/subject + 游标分页）；`GET /api/v1/ingest/batches/{id}` → `BatchDetailOut`（含 pages 按 page_no、items 按 item_no）；404 `INGEST_BATCH_NOT_FOUND`。
    - `POST /api/v1/ingest/batches/{id}/pages`（Bearer）→ 201 `PageOut{asset_id, page_no?}`（page_no 省略取 batch 内 max+1；重复 409 `INGEST_PAGE_DUPLICATE`；asset 不存在 404 `ASSET_NOT_FOUND`；batch open → processing）；`GET /api/v1/ingest/pages/{id}`。
    - `POST /api/v1/ingest/pages/{id}/recognize`（Bearer；body 可省略或 `{"recognizer":"mock"}`）→ 200 `RecognizeOut{page, job_id, items}`；**同步 mock 识别**（可插拔：`register_recognizer` 注册；未知 422 `UNKNOWN_RECOGNIZER`）；单事务写 `jobs` 记录（`type="ingest.recognize"`、`status="done"`、`attempts=1`、`payload_ref=page_id`、`result_ref="ingest_page:<page_id>"`）、写入 `origin="recognized"` 的 `ingest_items`（status `recognized`）、页面 `status="recognized"`；页面非 `uploaded|failed` → 409 `INGEST_PAGE_NOT_RECOGNIZABLE`；识别器异常 → 页面/任务 `failed` 落库后 500 `RECOGNITION_FAILED`。`app/ingest/handlers.py` 的 `make_ingest_handlers(settings)` 提供 `ingest.recognize` handler 供常驻 `JobWorker` 复用。
    - `POST /api/v1/ingest/batches/{id}/items`（Bearer；body 可省略或 `{"payload":{...}}`）→ 201 `ItemOut`（手动录入草稿，`origin="manual"`、`status="draft"`、`item_no` 自动 max+1、空 payload 允许）。
    - `GET /api/v1/ingest/items/{id}`（公开）；`PATCH /api/v1/ingest/items/{id}`（Bearer）→ 200 `ItemOut`（人工校对/打标：`ItemUpdate` 顶层字段按 `model_fields_set` 合并进 payload；`{}` → 400 `EMPTY_UPDATE`；`submitted` → 409 `INGEST_ITEM_LOCKED`；`discarded` → 409 `INGEST_ITEM_DISCARDED`；非法字段/显式 null/子对象不完整 → 422 `VALIDATION_ERROR`；成功后 `status="edited"`、version+1）。
    - `POST /api/v1/ingest/items/{id}/submit`（Bearer）→ 200 `ItemSubmitOut{item, question_id, question_status:"pending_review"}`：单事务校验 payload（不完整 → 422 `INGEST_PAYLOAD_INCOMPLETE`，`details={"fields":[...]}` 仅字段名）→ 建 draft 题 → 置 `pending_review`/version=2 → 写 `audit_logs`（`action="submit_review"`、`decision="pending"`、`submitted_by=actor_id`、`target_version=2`、`details={"from":"draft","to":"pending_review"}`）→ item `submitted` + `question_id`；重复提交 409 `INGEST_ITEM_LOCKED`；内容重复 409 `QUESTION_DUPLICATE`（details `existing_id`）且条目不变。
    - 错误码：`ASSET_NOT_FOUND`(404)、`FIGURE_NOT_FOUND`(404)、`INGEST_BATCH_NOT_FOUND`(404)、`INGEST_PAGE_NOT_FOUND`(404)、`INGEST_ITEM_NOT_FOUND`(404)、`INGEST_PAGE_DUPLICATE`(409)、`INGEST_PAGE_NOT_RECOGNIZABLE`(409)、`INGEST_ITEM_LOCKED`(409)、`INGEST_ITEM_DISCARDED`(409)、`QUESTION_DUPLICATE`(409)、`UNKNOWN_RECOGNIZER`(422)、`INGEST_PAYLOAD_INCOMPLETE`(422)、`EMPTY_UPDATE`(400)、`EMPTY_UPLOAD`(422)、`UNSUPPORTED_MEDIA_TYPE`(415)、`PAYLOAD_TOO_LARGE`(413)、`ASSET_CORRUPTED`(500)、`RECOGNITION_FAILED`(500)、`VALIDATION_ERROR`(422)、`INTERNAL_ERROR`(500)。
  - **教学路径配置（2026-12-28，第二周 C）**：
    - `POST /api/v1/teaching-paths`（Bearer）→ 201 `TeachingPathOut{id:"tp_"+uuid4, name, subject, stage, description?, volume_rules[], node_overrides[], is_default, status:"draft", version:1, created_by, ...}`；`is_default=true` 时同 subject+stage 其他配置置 0；`GET /api/v1/teaching-paths`（公开；过滤 subject/stage/status + 游标分页）；`GET /api/v1/teaching-paths/{id}`（公开，404 `TEACHING_PATH_NOT_FOUND`）；`PATCH /api/v1/teaching-paths/{id}`（Bearer；部分更新、version+1；空 `{}` 400 `EMPTY_UPDATE`）；`DELETE /api/v1/teaching-paths/{id}`（Bearer；204/404）。
    - `POST /api/v1/teaching-paths/{id}/apply`（Bearer）→ 200 `ApplyResultOut{id, applied, unchanged, version, nodes:[{node_id,name,volume,from_path,to_path,changed}]}`：单事务对同 subject+stage 的 `knowledge_nodes` 先按 `volume_rules`（volume 精确匹配，后出现覆盖先出现）再按 `node_overrides`（node_id 精确匹配）计算目标 `teaching_path`/`teaching_path_note`，只更新有变化的节点（version+1、updated_at），写一条 `audit_logs`（`target_type="other"`、`target_id=配置 id`、`action="apply_teaching_path"`、`decision="not_applicable"`、`details={"applied":n,"unchanged":m}`），配置行 version+1；重复 apply 幂等（`applied=0`）。
    - 样板（可入库自建配置）：`shared/samples/teaching-paths/physics-senior.json`（`人教版 必修第三册`→skip、`人教版 选择性必修第一册`→normal、`人教版 选择性必修第二册`→pending；兼容无空格口径）、`math-senior.json`（`人教A版必修第二册`/`必修第二册`→normal）。
  - **评分细则与题型卡读接口（2026-12-30，S2-B）**：
    - `GET /api/v1/rubrics` → 200 `{"items":[RubricOut...],"next_cursor":...}`；过滤 `question_id`/`status`（六枚举）、`limit` 1..200 默认 50、`cursor`（id 升序）；`GET /api/v1/rubrics/{rubric_id}` → 200 / 404 `RUBRIC_NOT_FOUND`。`RubricOut` 10 字段（同 `shared/schemas/rubric.schema.json`）。
    - `GET /api/v1/question-types` → 200 `{"items":[QuestionTypeOut...],"next_cursor":...}`；过滤 `status`、`limit` 1..200 默认 50、`cursor`；`GET /api/v1/question-types/{question_type_id}` → 200 / 404 `QUESTION_TYPE_NOT_FOUND`。`QuestionTypeOut` 19 字段（同 `shared/schemas/question_type.schema.json`）。
    - 公开只读（不认证）；无写接口：rubric/题型卡写入走 `tools/content_pack/import_content_pack.py`（S2-A，见 `shared/import-templates/content-pack-v1/README.md`），审核走既有 `/api/v1/reviews/{rubric|question_type}/{id}/submit|decide`。当前共 **63 个 HTTP 操作**（S1 59 + S2 4）。
- 数据库迁移约定：迁移文件放在 `app/db/migrations/`，成对命名 `<版本号>_<小写标识符>.up.sql` / `.down.sql`，版本号递增；脚本每条语句以分号结束、不在同一行写多条、不写 `BEGIN`/`COMMIT` 等事务控制语句（工具自行管理事务）。**不要**在 `migrations/` 目录里放 `__init__.py`（否则会遮蔽同名的 `migrations.py` 模块）。当前迁移：`0001_init`（`app_meta`）→ `0002_business_core`（业务 10 表）→ `0003_ai_skeleton`（AI 8 表 + FTS5）→ `0004_week2_pipeline`（第二周 6 表：`assets`、`figures`、`ingest_batches`、`ingest_pages`、`ingest_items`、`teaching_paths`）；表结构只建表/约束/索引/触发器。截至 2026-12-29 S1 三周收口：账户/会话、出处簿、知识库、题库、把关台、任务队列、录入管线与资产、教学路径配置共 **63 个 HTTP 操作**（S1 59 + S2 4 个读接口）已落地；静态 `shared/openapi/q1-server-v1.yaml` 与运行时一致（45 paths / 63 operations / 111 schemas + 1 response（NotFound），59 个 422 统一 `ErrorResponse`；`tools/gen_openapi.py --check` 幂等）；备份/恢复（`app/backup.py` + `tools/backup_restore.py`，`q1-backup-v1`）与 P1 评测骨架（`tools/eval_p1.py` + `shared/samples/eval-p1/`）已就绪；全量 `2894 passed`；AI 8 表仅表骨架（S1 只落契约与表骨架，不做完整后台/自动提取，S3 起实现）。本地个人库 `server/data/q1.db` 已导入物理选必一两章样板（第一章 157 题 + 第二章新增 107 题 = 264 题 + 5 张题目图像 + 645 出处 + 141 节点 + 139 边 + 264 审计；仅本地、gitignore、不入库），导入工具 `tools/import_template/import_entities.py`（`--rehash` 兼容旧口径）。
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

- 契约：`shared/schemas/*.schema.json`（12 个：source、knowledge_node、knowledge_edge、question、question_type、rubric、audit_log、ai_provider_config、model_route、prompt_template、memory_item、ai_baseline_package）与 `shared/openapi/q1-server-v1.yaml`（**第三周补齐：45 paths / 63 operations / 111 schemas + 1 response（NotFound），OpenAPI 3.1.0，与运行时 `create_app().openapi()` 一致；59 个 422 统一引用 `ErrorResponse`，无 `HTTPValidationError`；`tools/gen_openapi.py` 生成，`--check` 幂等；路由变更后需重跑**）；第二周新增 `shared/import-templates/`（`manifest.schema.json`、README、自建 `sample-import/`）与 `shared/samples/teaching-paths/{physics,math}-senior.json`；第三周新增 `shared/samples/eval-p1/`（P1 评测黄金样例骨架）；S2 新增 `shared/import-templates/content-pack-v1/`（内容补全包 q1-content-v1 模板与自建示例）与 `tools/content_pack/`（校验/导入器）；`shared/contracts-v3.md` 顶部有“实现状态（2026-12-29）”注记（草案正文未改）；枚举/字段补充说明见 [shared/README.md](../shared/README.md)。实现与测试以契约为准。
- 依赖说明：运行时 `fastapi`、`uvicorn`（版本约束不高于 `.venv` 已装版本）；开发依赖 `pytest`、`httpx`、`jsonschema`、`ruff`、`pyyaml>=6.0,<7`（第三周加入：契约测试解析静态 YAML、`tools/gen_openapi.py` 输出 YAML；`.venv` 原已有 6.0.2）仅放 `[project.optional-dependencies] dev`。不装全局包、不引入重依赖。`.venv` 已装 pyyaml 6.0.2（第三周加入 dev 依赖）；未装 rfc3339-validator。
- 边界：本模块不包含任何反代/上游适配代码；通过抽象的 OpenAI 兼容接口（`baseUrl + token`）调用独立仓库的 AI 网关，网关可整体移除（AI 功能降级）。核心安装不包含 Mem0/LangMem；密钥不入库、不进日志。
- 必读：[AGENTS.md](../AGENTS.md)、[规范总览](../docs/standards/README.md)、[规范 03 工程规范](../docs/standards/03-engineering-standards.md)、[规范 04 安全与隐私](../docs/standards/04-security-and-privacy.md)、[需求 v1.5](../docs/product/requirements-v1.5.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)、[V3 契约草案](../shared/contracts-v3.md)、[AI 契约草案](../shared/contracts-ai-v3.md)、[开工计划](../docs/plans/PLAN-20261225-正式开工.md)、[首日任务卡](../docs/plans/TASK-S1-D1.md)、[第二天任务卡](../docs/plans/TASK-S1-D2.md)、[第三天任务卡](../docs/plans/TASK-S1-D3.md)、[第四天任务卡](../docs/plans/TASK-S1-D4.md)、[第五天任务卡](../docs/plans/TASK-S1-D5.md)、[第六天任务卡](../docs/plans/TASK-S1-D6.md)、[第七天任务卡](../docs/plans/TASK-S1-D7.md)、[第一周周报](../docs/plans/WEEK1-REPORT-20261231.md)。
