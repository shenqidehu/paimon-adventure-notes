# S3-V 后置收口报告（服务端 · S1–S13 建议与验收 §10 落地）

- 日期：2027-01-01
- 执行者：Implementer 子代理 `f-server`（任务卡 [TASK-S3-FINISH-01](TASK-S3-FINISH-01.md) 阶段 A）
- 关联：[S3-V-REVIEW](S3-V-REVIEW.md)、[S3-ACCEPTANCE-REPORT](S3-ACCEPTANCE-REPORT.md) §10、[TASK-S3-FINISH-01](TASK-S3-FINISH-01.md)
- 写范围：`server/app/**`、`server/tests/**`（**未改** `server/tests/test_demo_pack.py`）、`shared/openapi/q1-server-v1.yaml`（经 `tools/gen_openapi.py` 生成）、本文件
- 未执行 git commit / push；未改写 `server/data/`、`corpus/`；未改 `tools/gen_openapi.py`；未新增迁移、未新增依赖

## 0. 结论摘要

| 项 | 状态 | 要点 |
| --- | --- | --- |
| 任务 1 / S1 新题型 PATCH 所有权 | 已修 + 已测 | 仅创建者（`new_question_types.created_by`）或 admin 可改；其他已登录用户 **403 `FORBIDDEN`**（按任务卡；S3-V 原文建议 404，本实现取任务卡口径）；新题型无 DELETE 接口（`DELETE` → 405） |
| 任务 2 / S2 `/ai/chat` 限流与上限 | 已修 + 已测 | `max_tokens` 以路由 `params.max_tokens` 为上限（超出 clamp），路由未配置时硬上限 4096；provider `concurrency` 真实生效（429 `AI_CONCURRENCY_LIMITED`，异常/超时也释放）；按账号滑动窗口 30 次/60 秒（429 `AI_RATE_LIMITED`，带 `retry_after_s`） |
| 任务 3 / S3 出网 allowlist 默认收紧 | 已修 + 已测 | `egress_allowlist` 空列表 = 默认拒绝一切出网（409 `AI_EGRESS_BLOCKED`）；回环/私网/链路本地不默认放行，须显式列入 allowlist |
| 任务 4 / S4 执行器整体 deadline 与边界 | 已修 + 已测 | 每次尝试总读取 deadline = `timeout_s`（分块 `read1` + 每次收紧 socket 超时，超时 504 并断开）；响应体 > 4 MiB → 502 `AI_PROVIDER_BAD_RESPONSE`；3xx 不跟随 → 502 `AI_PROVIDER_HTTP_ERROR`（`details.status`），新主机零请求 |
| 任务 5 / S5 备份 counts 版本区分 | 已修 + 已测 | 按备份自身 `db.schema_migrations`：含 0006+ 的新备份逐表严格（库中存在的表缺任一键 → `COUNTS_MISMATCH`）；旧备份（≤0004）仅要求核心 9 表键，允许缺后加表键 |
| 任务 6 / 列表 `total` 统一 + pending 提交人 | 已修 + 已测 | 全部 cursor 分页列表接口统一返回 `total`（过滤后全量 `COUNT(*)`，不受 cursor/limit 影响）；`/reviews/pending` 每项新增 `submitted_by`/`submitted_by_name`；自审 403 `SELF_REVIEW_FORBIDDEN` 行为不变 |
| 任务 7 / rubric 审核通过回写 `questions.rubric` | 已修 + 已测 | 仅 `rubric` 目标的 `decide` 为 `approved`/`approved_with_changes` 时，在同一事务内回写引用该 rubric 的题目的内联 `rubric`；幂等；驳回/下架/撤回不写；`content_hash` 不变（只算 subject/question_form/stem/options/answer） |
| 任务 8 / AI 提示词模板与基线接入执行器 | 已修 + 已测 | 该任务有已发布（active）模板版本时：渲染文本 + 项目级只读基线（安全红线/对应任务提示词/只读种子记忆）作为 system 前缀（已有 system 则并入第一条）；草稿不生效、发布/回滚即时生效；用户输入保持在 user 消息，不拼进 system；用量日志记录 `prompt_version`=`<template_id>@v<version>`、`baseline_version`=`ai-baseline-v1.0.0`；无已发布模板时保持原 messages 不变 |
| 任务 9 / 账户管理 API（D-14） | 已修 + 已测 + 已入 OpenAPI | `GET /api/v1/admin/users`（items+total，limit/offset）、`PATCH /api/v1/admin/users/{user_id}`（role）；仅 admin；最后 admin 不可降级 409 `LAST_ADMIN_FORBIDDEN`；写审计（`target_type="other"`、`action="update_user_role"`） |
| 任务 10 / S3-V S6–S13 | 不属服务端/已由他人关闭 | 逐条见 §2 |

## 1. 任务 1–10 落地明细

### 1.1 新题型 PATCH 所有权（S1，任务 1）

- `server/app/api/s3_d.py::update_new_question_type`：存在性 404 之后、空更新 400 之前检查
  `created_by != actor_id and role != "admin"` → `403 FORBIDDEN`（message：`Only the creator or an administrator can modify it`）。
- 顺序：匿名 401（`get_current_user`）→ 404 `NEW_QUESTION_TYPE_NOT_FOUND` → 403 `FORBIDDEN` → 400 `EMPTY_UPDATE` → 409 `CONTENT_NOT_EDITABLE`（仅 `draft`/`rejected` 可改；admin 通过所有权后仍受状态机约束）。
- 读可见性口径不变（公开状态 `approved`/`approved_with_changes`；本人草稿；admin 全部）；审计 `action="update_new_question_type"` 仅在成功更新时写入。
- 测试：`test_s3_followup_reviews.py::test_new_question_type_patch_owner_or_admin_only`（匿名 401 / bob 403 / 创建者 200 / 管理员 200 / rejected 后其它成员仍 403 / approved 后他人 403 而管理员 409 / 405 无 DELETE）、`::test_new_question_type_owner_patch_audits_actor`；更新旧测试 `test_s3_gate_review.py::test_nqt_review_lifecycle_approve`（非创建者 bob 改为断言 403，另用创建者 alice 断言 409）。

### 1.2 `/ai/chat` 成本、并发与限流（S2，任务 2）

新模块 `server/app/s3_ai/limits.py`：

| 常量/行为 | 值 |
| --- | --- |
| `AI_ACCOUNT_RATE_LIMIT` / `AI_ACCOUNT_RATE_WINDOW_S` | 30 次 / 60 秒（每账号滑动窗口，进程内） |
| `AI_REQUEST_MAX_TOKENS_CAP` | 4096（路由未配置 `max_tokens` 时请求级值的硬上限） |
| 账号超限 | 429 `AI_RATE_LIMITED`，`details={"retry_after_s": ≤window 秒}` |
| provider 并发超限 | 429 `AI_CONCURRENCY_LIMITED`，`details={}` |
| 并发计数 | `threading.Lock` 保护的 `_inflight[provider_id]`；`execute_chat` 在 `try/finally` 中 `release_provider`，成功/错误/超时都释放 |

- `execute_chat(..., limiters=None)`：HTTP 层传 `request.app.state.ai_limiters`（`create_app()` 创建 `AiLimiters()`，每应用实例独立，测试互不污染）；仓储直调不传时不做限流/并发计数（保持旧直调兼容）。
- 429 也走统一错误路径：`_Failure` → 写一条 `ai_usage_logs`（status=error、error_code）与脱敏审计（`action="chat_completion_failed"`），不写请求原文。
- `max_tokens`：`route.params.max_tokens` 存在时 `effective = min(route_max, request)`（请求不能放大到路由上限以上）；路由未配置时 `effective = min(request, 4096)`；两者都没有则不发 `max_tokens`。`temperature` 请求级覆盖保留（0..2）。
- 测试（`test_s3_followup_ai.py`）：`test_max_tokens_clamped_to_route_and_global_cap`、`test_provider_concurrency_limit_429_and_slot_released_on_success_and_error`（成功释放 + 超时释放，429 不进入上游）、`test_account_rate_limit_429_and_window_sliding`（429 + 其它账号不受影响 + 窗口过期恢复）。

### 1.3 出网 allowlist 默认拒绝（S3，任务 3）

- `executor._egress_allowed`：`egress_allowlist` 为空（schema 默认 `[]`）→ 返回 `False`（此前为允许任意主机）；非空仍要求精确主机或 `*.domain` 子域通配匹配；坏值保守拒绝。
- 回环/私网/链路本地没有隐式豁免：测试 mock 绑定 `127.0.0.1`，provider 必须显式 `egress_allowlist: ["127.0.0.1"]`。schema 未扩展 scheme 字段，allowlist 主机匹配即视为管理员显式放行（http/https 均由同一 allowlist 控制；空列表/未匹配一律拒绝）。
- 测试：`test_s3_followup_ai.py::test_egress_allowlist_defaults_to_deny`（省略 allowlist → 409 `AI_EGRESS_BLOCKED`、0 上游请求、写 error 用量；PUT 显式加入 `127.0.0.1` 后 200）；旧测试 `test_s3_ai_chat.py` 原本已显式配置 allowlist，无需改动。

### 1.4 执行器整体 deadline 与边界（S4，任务 4）

`server/app/s3_ai/executor.py`：

- 新增 `_read_response_limited(response, deadline)`：`read1(65536)` 逐块读取；每次读取前把底层 socket 超时收紧为剩余时间（`remaining = deadline - monotonic()`），`remaining <= 0` 立即抛 `TimeoutError`；累计超过 `_MAX_RESPONSE_BYTES`（4 MiB）立即抛 502 `AI_PROVIDER_BAD_RESPONSE`（停止读取并随 `with` 断开连接）。
- `_post_chat`：每次尝试 `deadline = monotonic() + timeout_s`；`opener.open(timeout=max(0.001, deadline - now))`；超时（含慢滴流总超限）映射 504 `AI_PROVIDER_TIMEOUT`；重试预算不变（`1 + min(max_retries, 2)`，仅 429/5xx/超时/连接类错误重试）。
- 3xx：`_NoRedirect.redirect_request` 返回 `None` → `HTTPError` → 502 `AI_PROVIDER_HTTP_ERROR`（`details={"status": 3xx}`），不重试、不携带 `Authorization` 到新位置。
- 测试：`test_s3_followup_ai.py::test_executor_3xx_not_followed_oversized_body_and_slow_drip_deadline`（302 指向另一 mock 主机 → 502、B 主机零请求；4 MiB+16 响应 → 502 `AI_PROVIDER_BAD_RESPONSE`；12×0.3s 慢滴流在 1s deadline 内 504，实测 elapsed < 2.4s；正常响应 200）。

### 1.5 备份 `_counts_match_manifest` 版本区分（S5，任务 5）

- `server/app/backup.py`：新增 `_COUNTS_STRICT_MIN_MIGRATION = 6`；`_counts_match_manifest(counts, manifest_counts, schema_migrations=None)`：
  - `schema_migrations` 含 ≥6（S3 迁移 `0006_s3_notes` 起）→ **新备份严格**：库中存在的每张 `COUNT_TABLES` 表都必须在 `manifest.counts` 中且计数一致；缺 `notes`/`new_question_types` 等任一键即 `False`；
  - 仅含 ≤4（S1/S2 备份，schema 最高 0004，S1 与 S2 无法仅凭迁移版本区分，统一按旧备份宽松）→ 核心 9 表键必须存在；其它已存在键若出现则计数必须一致；允许缺后加表键；
  - 库中不存在的表却出现在 `manifest.counts` → 不一致。
- 调用点：`_verify_zip`、`drill_backup` 均传入 `manifest["db"]["schema_migrations"]`。
- 测试：`test_backup_restore.py::test_verify_accepts_legacy_counts_without_post_s1_tables` 重写：用迁移 0001–0004 的旧库真实 `create_backup` 后删除 `rubrics`/`question_types` 键 → 仍通过；新备份（0001–0010）删除 `notes` 或 `new_question_types` 键 → 均 `COUNTS_MISMATCH`；缺 `users` / 新表键计数不符仍拒绝。

### 1.6 列表 `total` 统一与 pending 提交人字段（任务 6）

**统一加 `total` 的 cursor 分页列表接口**（`items`/`next_cursor` 保留；`total` 为过滤后的全量 `COUNT(*)`，与 cursor/limit 无关）：

| 接口 | 响应模型 | 仓库函数 |
| --- | --- | --- |
| `GET /reviews/pending` | `PendingListOut.total` | `repositories/reviews.list_pending` → `(items, next_cursor, total)` |
| `GET /reviews/audit-logs` | `AuditLogListOut.total` | `reviews.list_audit_logs` |
| `GET /jobs` | `JobListOut.total` | `jobs.list_jobs` |
| `GET /rubrics` | `RubricListOut.total` | `rubrics.list_rubrics` |
| `GET /question-types` | `QuestionTypeListOut.total` | `question_types.list_question_types` |
| `GET /knowledge-nodes` | `KnowledgeNodeListOut.total` | `knowledge.list_nodes` |
| `GET /knowledge-edges` | `KnowledgeEdgeListOut.total` | `knowledge.list_edges` |
| `GET /knowledge-summary-cards` | `KnowledgeSummaryCardListOut.total` | `knowledge.list_nodes` |
| `GET /sources` | `SourceListOut.total` | `sources.list_sources` |
| `GET /questions` | `QuestionListOut.total` | `questions.list_questions` |
| `GET /ingest/batches` | `BatchListOut.total` | `ingest.list_batches` |
| `GET /teaching-paths` | `TeachingPathListOut.total` | `teaching_paths.list` |
| `GET /notes` | `NoteListOut.total` | `s3_notes.list_notes` |
| `GET /notes/{note_id}/versions` | `NoteVersionListOut.total` | `s3_notes.list_note_versions` |
| `GET /me/memories` | `MemoryListOut.total` | `s3_ai.memory_list`（`SqliteMemoryStore.list` 同步返回三元组） |
| `GET /backups` | `BackupListOut.total` | `s3_ops.backups.list_backups` |
| `GET /print/jobs` | `PrintJobListOut.total` | `s3_ops.list_print_jobs` |

- 已有 `total` 的 5 个 S3-D 列表（`/echo/items`、`/practice/sessions`、`/grading/sessions`、`/selection-sheets`、`/new-question-types`）与 `GET /admin/ai/usage` 保持不变。
- 新加 `total` 的 schema 字段均 `Field(default=0, ge=0)`（模型直接构造旧测试仍可缺省；API 响应始终显式返回真实 `total`）。
- **非分页列表未加 `total`**（响应本身就是全量）：`GET /admin/ai/providers`、`GET /admin/ai/routes`、`GET /admin/ai/prompts`、`GET /admin/ai/prompts/{id}/versions`、`GET /print/templates`、`GET /me/memories/search`、`POST /knowledge-summary-cards/query`、`GET /ai/baseline`。
- **`/reviews/pending` 每项新增**：`submitted_by`（最近一次 `submit_review` 审计的 `submitted_by`，无记录为 `null`）、`submitted_by_name`（`users.display_name`，用户不存在或未设置时为 `null`）；不受 `include_meta` 开关影响，始终返回；`include_meta=true` 的 `title`/`summary` 语义不变（默认仍不出现 `title`/`summary` 键）。
- 自审行为不变：`decide` 时 `latest_submitter == actor` → 403 `SELF_REVIEW_FORBIDDEN`（`test_s3_followup_reviews.py` 中再次断言；rubric 场景亦断言）。
- 测试：`test_s3_followup_reviews.py::test_pending_returns_submitted_by_display_name_and_total`（空 total=0；两名提交人 id/display_name；无 display_name=null；ghost 用户=null；include_meta 下提交人仍在；limit=1 分页 total 恒 2；target_type 过滤 total；自审 403 与 decider 后 total=1）；各列表的 `total` 亦在下列旧测试更新中覆盖（语义：过滤后全量计数、末页/越界空页仍返回全量 total）。

### 1.7 rubric 审核通过回写题目内联 rubric（任务 7）

新模块 `server/app/repositories/rubric_writeback.py::sync_inline_rubric(conn, rubric_id, *, actor_id, now, decision)`，在 `repositories/reviews.apply_transition` 的同一 `BEGIN IMMEDIATE` 事务内（写审计之后、回读之前）调用：

- 触发条件：`target_type == "rubric"` 且 `action == "decide"` 且 `new_status in {"approved", "approved_with_changes"}`；`rejected`/`archive`/`withdraw`/`submit` 均不触发。
- 目标题目：`rubrics.question_id` 指向的题目 ∪ 所有 `json_extract(questions.rubric,'$.rubric_id') = rubric_id` 的题目（去重）。
- 写入值：`{"rubric_id": rubric_id, "total_points": <rubric.total_points>, "scoring_points": <rubric.scoring_points>}`（与 `tools/content_pack` 的 `question_links` 回写格式一致）。
- 幂等：若题目内联 `rubric` 的规范化 JSON 已等于目标值 → 跳过（不升 `version`、不写审计）。
- 实际更新时：`questions.version = version + 1`、`updated_at = 流转时间`；写一条 `audit_logs`：`target_type="question"`、`action="link_content"`、`submitted_by=审核人`、`decision="not_applicable"`、`details={"rubric_id","source":"review_decision","review_decision","from_version"}`、`target_version=新版本`。不覆盖题目其它字段；`content_hash` 只算 subject/question_form/stem/options/answer，不含 rubric，**无需改哈希且不变**（测试断言）。
- 守卫：`sync_inline_rubric` 要求调用方已处于事务（`conn.in_transaction` 为假抛 `RuntimeError`），自身不开启嵌套事务。
- `GET /api/v1/questions/{id}` 输出验证：回写后返回的 `rubric.rubric_id/total_points/scoring_points` 为新值、`version` 递增、`content_hash` 与其余字段不变（`test_rubric_writeback.py` 断言）。
- 测试：`test_rubric_writeback.py`（4 条）：驳回不写 → 驳回后改采分点重新提交 `approved_with_changes` 写入新值（总分 7.0、`version=2`、审计 1 条、`content_hash` 不变）→ archive 再 submit 再 approved 幂等（版本仍 2、审计仍 1）；通用 rubric（`question_id=null`）按内联 `rubric_id` 引用回写；`sync_inline_rubric` 直接调用幂等 + 未在事务中抛 `RuntimeError`；rubric 自审仍 403 且不写回，另一 admin 通过后回写。
- 取舍：只对审核通过类决定回写；`rubric.question_id` 绑定的题若已被删除/不存在则跳过；一条 rubric 被多题引用时全部回写。

### 1.8 AI 提示词模板与项目级基线接入执行器（任务 8）

`server/app/s3_ai/executor.py`：

- `_render_published_prompt(conn, task)`：查 `prompt_templates.active_version` 指向且 `prompt_versions.status='published'` 的模板（多模板按 `updated_at DESC, id ASC` 取第一）；用 `prompts.render_prompt_mock(template, declared_variables, {})` 渲染（沿用 `{{name}}` 语法；`/ai/chat` 无模板变量入参，未提供值的占位符原样保留，不将用户消息填入模板变量）。
- `_baseline_prompt_text(task)`：只读 `load_bundled_baseline()`（内置 `ai-baseline-v1.0.0`，**不写库、不改文件、不应用管理员覆盖**）；附入基线版本、`safety_rules` 全部安全红线、该任务对应的基线提示词（渲染）、全部只读种子记忆。基线不可用时不影响既有默认行为。
- `_augment_messages(conn, task, messages)`：**仅当存在已发布 active 模板时**构造 system 前缀（说明 + 管理员模板渲染 + 项目级只读基线）；若请求消息中已有 system → 将前缀并入第一条 system 的 content 之前；否则在最前新增一条 system。用户输入/检索/记忆消息保持原样（user/assistant 消息），**不拼进 system**。**无已发布模板时原样返回 messages**（草稿/归档版本不生效；保持既有默认行为及旧测试 `sent["messages"] == body["messages"]` 通过）。
- 用量日志：`_record_usage` 写入 `prompt_version`（如 `pt_xxx@v1`）与 `baseline_version`（`ai-baseline-v1.0.0`）；无模板时仍为 `NULL`（旧测试断言不变）。
- 测试：`test_s3_followup_ai.py::test_published_prompt_template_rollback_and_readonly_baseline`（草稿不生效 messages 原样/usage NULL；发布 v1 → system 含渲染文本 + 基线版本/安全红线/种子记忆 + 用户内容不在 system；已有 system 合并；v2 草稿不生效；发布 v2 生效；回滚 v1 生效；usage `prompt_version` 随版本 `@v1`/`@v2`；管理员白名单覆盖 `prompts` 不改变基线文本与文件、覆盖 `safety_rules` → 422 `AI_BASELINE_REDLINE_IMMUTABLE`）。

### 1.9 账户管理 API（任务 9）

- 新增路由模块 `server/app/api/admin_users.py`（tag 复用 `auth`，已挂 `main.create_app()`）；schema `AdminUserOut`/`AdminUserListOut`/`AdminUserRoleUpdate`（`app/schemas/auth.py`）；仓储 `list_users`/`update_user_role`（`app/repositories/auth.py`）。
- `GET /api/v1/admin/users?limit=50&offset=0`（`limit` 1..200，`offset` ≥0）→ `{"items":[{"id","username","display_name","role","created_at","updated_at"}...],"total":N}`，按 `id` 升序；**不含 `password_hash`**（测试扫描响应文本与 `password_hash` 字段）。未登录 401 `UNAUTHENTICATED`；非 admin 403 `FORBIDDEN`；非法 limit/offset 422 `VALIDATION_ERROR`。
- `PATCH /api/v1/admin/users/{user_id}` body `{"role":"admin"|"member"}`（`extra="forbid"`：其他字段/缺 role/非法枚举/显式 null → 422）→ 更新后的 `AdminUserOut`。用户不存在 404 `USER_NOT_FOUND`；不能把最后一个 admin 降级 → 409 `LAST_ADMIN_FORBIDDEN`（`details={}`，不改数据不写审计）；角色未变化幂等 200（不刷新 `updated_at`、不写审计）；成功改角色写审计 `target_type="other"`（既有 14 项枚举不含 `user`，沿用 `other` + `details.target="user"` 先例）、`target_id=user_id`、`action="update_user_role"`、`submitted_by=admin id`、`decision="not_applicable"`、`details={"target":"user","from_role","to_role"}`。改角色立即对已签发会话生效（权限查库内 `users.role`）。
- 测试：`test_admin_users_api.py`（5 条）：401/403；列表字段/分页/无数敏感字段；提升/降级/最后 admin 409/审计/立即生效；参数校验/404/幂等；OpenAPI 路径与 tag。
- OpenAPI：`paths` 109 / operations 158 / 422 操作 143 / tags 20；`GET /admin/users` tag `auth`，`PATCH /admin/users/{user_id}` tag `auth`（`auth` 组 4→6，`test_week3_contracts.py` 常量同步为 158/109/143/6）。**未改 `tools/gen_openapi.py`**：其 `TAGS` 未新增 tag（复用 `auth`），`STATIC_DESCRIPTION` 里的「156 个 HTTP 操作 / 20 组」文案未更新（实际 158；`--check` 只比对生成结果），建议 Lead 若允许可把描述数字改为 158/附 admin/users 说明。

## 2. S3-V 建议 S1–S13 与验收 §10 逐条状态

| 编号 | 位置/摘要 | 状态 | 说明 |
| --- | --- | --- | --- |
| S1 | 新题型 PATCH 所有权 | **已修+已测**（任务 1） | 非创建者/非 admin → 403 `FORBIDDEN`（任务卡口径）；管理员仍受状态机 409 约束；无 DELETE 接口 |
| S2 | `/ai/chat` 成本/并发/限流 | **已修+已测**（任务 2） | max_tokens clamp 至路由上限/硬上限 4096；provider concurrency 生效；账号 30 次/60s 滑动窗口；429 错误码明确；并发槽 finally 释放 |
| S3 | 出网 allowlist 默认 | **已修+已测**（任务 3） | 空 allowlist 默认拒绝；回环/私网须显式列入；坏值拒绝 |
| S4 | 执行器 deadline/3xx/4 MiB/慢滴流 | **已修+已测**（任务 4） | 每尝试整体 deadline；慢滴流 504；>4 MiB 502；3xx 不跟随 502 且不向新主机发请求/凭据 |
| S5 | 备份 counts 版本区分 | **已修+已测**（任务 5） | 新备份（迁移 ≥0006）严格全表键；旧备份（≤0004）宽松仅核心 9 表；旧测试重写为真实旧库备份 |
| S6 | `q1-core/src/ai.rs` 重定向/响应体上限 | **不属服务端/未做** | 客户端 q1-core 范围（本代理写范围不含 clients/） |
| S7 | `q1-app`/`desktop` AI 迟到事件校验 | **不属服务端/未做** | 客户端状态机范围 |
| S8 | `desktop/src/main.rs --help` 文案 | **不属服务端/未做** | 桌面端范围 |
| S9 | `docs/design/ui-p12/README.md` OpenAPI 计数 | **不属服务端/未做** | 文档类；本轮 OpenAPI 已变为 109/158（旧 105/154 更滞后），由 Lead 统一更新 |
| S10 | `RELEASE-NOTES-v0.1-preview.md` 口径 | **不属服务端/未做** | 文档类（发布说明）；本轮 AI 行为变更（429/限流/allowlist/模板）需 Lead 在 RELEASE-NOTES 补写（任务卡要求写入文档，本代理未改 docs/releases/） |
| S11 | `desktop/src/ui/remote.rs` fetch_all 失败汇总 | **不属服务端/未做** | 桌面端范围 |
| S12 | `desktop` `guess_image_media_type` 魔数优先 | **不属服务端/未做** | 客户端（q1-core/q1-ui/desktop）范围 |
| S13 | 验收报告/STATUS/TASK 占位符回填 | **不属服务端/已由 Lead 关闭** | S3-V-REVIEW 顶部回填注：`__REVIEW_*__`/`__DOC_CHECK_LINE__` 已全部回填（S13 关闭）；本代理未改这些文档 |
| §10.6 | rubric 审核通过回写内联 | **已修+已测**（任务 7） | approved/approved_with_changes 同事务回写；幂等；content_hash 不受影响；驳回不写 |
| §10.7 | 新题型 PATCH 收紧 | **已修+已测**（任务 1） | 创建者或 admin；其他登录用户 403 |
| §10.8 | AI 执行未注入提示词/基线 | **已修+已测**（任务 8） | 已发布模板渲染 + 只读基线进 system；usage 记录 prompt_version/baseline_version；无模板保持默认；tool calling/多模态/embedding/tts/ocr 路由执行仍不在 `/ai/chat` 范围（未改） |
| §10.9 | 其他列表 total；pending/jobs total | **已修+已测**（任务 6） | 17 个 cursor 分页接口统一 total；pending 加 submitted_by/submitted_by_name；非分页列表不加（见 §1.6） |
| §10.10 | 打印后台 worker/公式渲染/真实硬件 | **未做（不在本轮任务）** | 打印 7 路由保持原样；真实硬件受 2027-01-25 约束 |

## 3. 新增/变更 API 契约（以 `shared/openapi/q1-server-v1.yaml` 为准）

1. **新增** `GET /api/v1/admin/users`（admin；`limit` 1..200 默认 50，`offset` ≥0 默认 0）→ `AdminUserListOut{items:[AdminUserOut],total:int}`；`AdminUserOut{id,username,display_name:str|null,role:admin|member,created_at,updated_at}`（无 `password_hash`）。错误：401 `UNAUTHENTICATED`；403 `FORBIDDEN`；422 `VALIDATION_ERROR`。
2. **新增** `PATCH /api/v1/admin/users/{user_id}`（admin；body `AdminUserRoleUpdate{role:admin|member}`）→ `AdminUserOut`。错误：401；403；404 `USER_NOT_FOUND`；409 `LAST_ADMIN_FORBIDDEN`；422 `VALIDATION_ERROR`。审计：`target_type="other"`、`action="update_user_role"`。
3. **变更** `GET /api/v1/reviews/pending` 响应外层：`{items, next_cursor, total}`；每项：`{target_type, target_id, status, version, updated_at, submitted_by: str|null, submitted_by_name: str|null}`；`include_meta=true` 时追加 `title`/`summary`（默认不出现）。`total` 为满足 `target_type` 过滤的待审总数（`COUNT(*)`，不受 cursor/limit 影响）。
4. **变更** 17 个 cursor 分页列表响应外层增加 `total`（整型，≥0，过滤后全量计数）；`items`/`next_cursor` 语义与字段不变（见 §1.6 表）。`GET /jobs` 过滤 `status`/`type` 后的 `total`；`GET /backups` 的 `total` 为合法备份总数；`GET /print/jobs` 的 `total` 按当前身份可见范围（member 仅本人）与过滤条件计数。
5. **行为变更** `POST /api/v1/ai/chat`：见 §1.2–§1.4、§1.8；错误新增 429 `AI_RATE_LIMITED` / `AI_CONCURRENCY_LIMITED`；409 `AI_EGRESS_BLOCKED` 在 allowlist 为空时也触发；请求级 `max_tokens` 被 clamp。OpenAPI 仅文档字段，无路径/参数删除。
6. **行为变更** `PATCH /api/v1/new-question-types/{nqt_id}`：非创建者且非 admin 的已登录用户 → 403 `FORBIDDEN`。
7. **行为变更** `POST /api/v1/reviews/rubric/{rubric_id}/decide`：通过类决定会在同事务内更新引用题目的内联 `rubric`（`version+1` + `link_content` 审计）；响应结构不变。
8. **行为变更** `POST /api/v1/backups` 无变化；`GET /api/v1/backups/{id}/verify`（及 CLI `verify_backup`）对迁移 ≥0006 的备份严格校验全部存在表键。
9. OpenAPI 统计：**109 paths / 158 operations / 143 个 422 操作 / 20 tags**；`build` 命令 `./.venv/Scripts/python.exe tools/gen_openapi.py`；`--check` 通过。

## 4. 测试与验证

- 新增测试文件 4 个：`test_admin_users_api.py`、`test_rubric_writeback.py`、`test_s3_followup_ai.py`、`test_s3_followup_reviews.py`（共 19 条）。
- 更新旧测试（因 `total`/提交人字段/所有权/备份严格校验/OpenAPI 计数行为收紧）：`test_jobs.py`、`test_knowledge_api.py`、`test_questions_api.py`、`test_reviews_api.py`、`test_sources_api.py`、`test_teaching_paths.py`、`test_ingest_api.py`、`test_s2_content_api.py`、`test_s3_notes_api.py`、`test_s3_notes_summary_cards.py`、`test_s3_ai_memory.py`、`test_s3_ops_backups.py`、`test_s3_content_pending_meta.py`、`test_s3_gate_review.py`、`test_backup_restore.py`、`test_week3_contracts.py`（常量 158/109/143，`auth` 组 6，`_route_group` 归入 `/api/v1/admin/users`）。
- 未改 `server/tests/test_demo_pack.py`（f-demo 范围）。
- 验证命令与结果（实际输出摘要）：
  - `./.venv/Scripts/python.exe tools/gen_openapi.py` → `Wrote D:\deepseekproject\Q1\shared\openapi\q1-server-v1.yaml`；`--check` → `OpenAPI check passed: shared/openapi/q1-server-v1.yaml`（exit 0）。
  - `./.venv/Scripts/python.exe -m ruff check --no-cache server/app server/tests` → `All checks passed!`（exit 0）。
  - `./.venv/Scripts/python.exe -m ruff format --check server/app server/tests` → 见 §5 实测。
  - 新增测试：`pytest test_admin_users_api.py test_rubric_writeback.py test_s3_followup_reviews.py test_s3_followup_ai.py -q` → **19 passed**。
  - 全量：`./.venv/Scripts/python.exe -m pytest server/tests -q -p no:cacheprovider` → 见 §5 实测（日志 `.tools/fs-pytest-full.log`）。

## 5. 实测结果（2027-01-02 上午由 Lead 复跑回填）

- **全量 pytest**：`./.venv/Scripts/python.exe -m pytest server/tests -q -p no:cacheprovider` → **3367 passed in 674.12s（0:11:14）**，exit 0（2027-01-02 09:55 机器空闲时复跑，全绿；测试数 3347 → 3367 = 新增 4 个测试文件 19 条 + `test_demo_pack.py` 4 → 5 条）。
  - 说明：f-server 在 2027-01-01 晚首次全量跑出 `3357 passed, 6 failed, 4 errors`（`.tools/fs-pytest-full.log`）——失败均为环境偶发：① 子进程 `0xC0000142`（`STATUS_DLL_INIT_FAILED`：`tools/import_template`、`tools/gen_openapi.py --check` 起不来）与 ② 迁移回滚用例 `sqlite3.OperationalError: unable to open database file`（当时机器同时在跑 cargo release 编译与 Android 模拟器，资源紧张）。单独重跑这几条（`test_s3_followup_ai.py::test_account_rate_limit_429_and_window_sliding`、`test_db_ai.py::test_rollback_and_reapply_roundtrip`、`test_smoke.py::test_smoke_migration_roundtrip`、`test_week1_acceptance.py::test_week1_migrations_roundtrip`、`test_week3_contracts.py::test_gen_openapi_script_is_idempotent`）全部通过；机器空闲后全量复跑 3367 passed。
- **ruff check**：`./.venv/Scripts/python.exe -m ruff check --no-cache server/app server/tests` → `All checks passed!`
- **ruff format --check**：`125 files already formatted`（补格式化了 `test_s3_followup_reviews.py` 一个空行）
- **gen_openapi --check**：`OpenAPI check passed: shared/openapi/q1-server-v1.yaml`（109 paths / 158 operations / 143 个 422 / 20 tags）

## 6. 改动文件清单（本代理写范围内）

**server/app（修改/新增）**

- 新增：`api/admin_users.py`、`repositories/rubric_writeback.py`、`s3_ai/limits.py`
- 修改：`main.py`、`backup.py`、`api/{ingest,jobs,knowledge,question_types,questions,reviews,rubrics,s3_ai,s3_d,s3_notes,s3_ops,sources,teaching_paths}.py`、`repositories/{auth,ingest,jobs,knowledge,question_types,questions,reviews,rubrics,s3_ai,s3_notes,s3_ops,sources,teaching_paths}.py`、`s3_ai/executor.py`、`s3_ops/backups.py`、`schemas/{auth,ingest,jobs,knowledge,question_types,questions,reviews,rubrics,s3_ai,s3_notes,s3_ops,sources,teaching_paths}.py`
- 未改：迁移（`app/db/migrations/**` 无新增；仍 0001–0010）、`app/worker.py`、`app/s3_ai/{crypto,prompts,baseline}.py`、`app/s3_ai/data/**`

**契约**

- `shared/openapi/q1-server-v1.yaml`（由 `tools/gen_openapi.py` 重新生成）

**server/tests**

- 新增：`test_admin_users_api.py`、`test_rubric_writeback.py`、`test_s3_followup_ai.py`、`test_s3_followup_reviews.py`
- 修改：`test_backup_restore.py`、`test_ingest_api.py`、`test_jobs.py`、`test_knowledge_api.py`、`test_questions_api.py`、`test_reviews_api.py`、`test_s2_content_api.py`、`test_s3_ai_memory.py`、`test_s3_content_pending_meta.py`、`test_s3_gate_review.py`、`test_s3_notes_api.py`、`test_s3_notes_summary_cards.py`、`test_s3_ops_backups.py`、`test_sources_api.py`、`test_teaching_paths.py`、`test_week3_contracts.py`
- 未改：`test_demo_pack.py`、`conftest.py`、`s3_ai_support.py`

**文档**

- 新增：`docs/plans/S3-V-FOLLOWUP-20270101.md`（本文件）
- 未改：`server/README.md`（不在本代理写范围：本文件记录限流常量与新 API；建议 Lead 同步 README）、`docs/releases/**`、`docs/plans/STATUS.md`、`docs/plans/S3-ACCEPTANCE-REPORT.md`

## 7. 未做、风险与给 Lead 的整合提示

1. **`tools/gen_openapi.py` 未改**：`TAGS` 没有新 tag（`/admin/users` 复用 `auth`，`test_week3_contracts` 的 tag 集合断言仍过）；`STATIC_DESCRIPTION` 仍写「覆盖 20 组路由共 156 个 HTTP 操作」与`auth`组描述未含管理用户（实际 158 ops）。若允许改 tools，可把描述数字改为 158 并补 `auth/admin/users` 说明；不改也不影响 `--check` 与客户端（tag 名不变）。
2. **`server/README.md` 未改**（写范围外）：本文件 §1.2–§1.9 与 §3 是新契约来源，建议 Lead 把限流常量（30/60s、concurrency、4096 cap、429 错误码）与新 API 同步进 README 与 `RELEASE-NOTES`（S3-V S2 要求写明）。
3. **新题型非所有者返回 403 而非 S3-V 原文的 404**：按任务卡第 1 项「其他登录用户 403（FORBIDDEN）」实现；未知 ID 仍 404。若 Lead 最终要 404 口径，只需改 `api/s3_d.py::update_new_question_type` 一行与两条测试断言。
4. **限流/并发为进程内状态**（`app.state.ai_limiters`，每应用实例一个）：单进程 SQLite 部署足够；多 worker/多进程各自计数（如需全局限流应换共享存储）。窗口/阈值可通过 `AiLimiters(account_limit=..., window_s=...)` 注入（测试用）。
5. **429 也记用量与失败审计**：限流/并发拒绝会写 `ai_usage_logs`（status=error、error_code=`AI_RATE_LIMITED`/`AI_CONCURRENCY_LIMITED`）与一条 `chat_completion_failed` 审计（与既有失败路径一致、不含原文）。若担心限流风暴放大审计量，可后续在 API 层提前拒绝不落库。
6. **重试 × deadline**：整体 deadline 是「每次尝试」的总读取上限（`timeout_s`）；重试仍最多 `1 + min(max_retries, 2)` 次（S3-V S2 提到的最坏 `timeout_s × 3` 仍存在，仅单次内慢滴流不再无限延长）。如需跨重试总预算可在路由层再收紧 `timeout_s` 或后续加 `deadline_total`。
7. **出网 allowlist 方案边界**：schema `egress_allowlist` 仅主机模式，未新增「https-only」字段；「显式列入 allowlist」即视为管理员显式放行（含 http 与回环/私网）。空 allowlist 默认拒绝所有；不允许环境代理（`ProxyHandler({})`）保持原状。
8. **rubric 回写**：仅 `rubric` 审核通过类决定触发；不追溯历史已 approved 的 rubric；不改 `rubrics` 行本身（仍由把关台流转 `version+1`）；`question_links` 导入器仍按原逻辑工作（`rubric.rubric_id` 相同则跳过）。`link_content` 审计 `submitted_by` 为审核人 id（原导入器写 `content-pack` 字符串，两者并存可区分来源）。
9. **总数语义变化**：旧测试中「空页 == total 0」被纠正为真实过滤后总数（如越界 cursor 的 `total` 仍为全量条数 9/6/5 等）；旧断言已更新。非分页列表未加 total（见 §1.6），若 Lead 要求所有列表（含非分页）都带 `total`，可再加（需同步 OpenAPI 与多组旧测试）。
10. **未改迁移**：本轮不需要新表/新列（限流在内存、提交人从 `audit_logs` 推导、管理员审计复用 `audit_logs.target_type='other'`）。若后续要持久化限流或给 `users` 审计专有 target_type，需要新迁移并更新 `audit_log` schema/枚举（14→15）。
11. **与其它子代理并行**：工作区有其他子代理对客户端/演示数据/文档的改动；本代理只写了上述文件，未触碰 `server/tests/test_demo_pack.py`、`shared/samples/demo-pack/**`、`tools/**`、`clients/**`、`desktop/**`、`android/**`。
