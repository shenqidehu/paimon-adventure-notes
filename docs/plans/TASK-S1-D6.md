# TASK-S1-D6 第六天任务卡（2026-12-30：把关台状态机与审计留痕）

- 状态：active（2026-12-30 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-29 制定（D5 实现落盘、子模型口径修正期间）
- 负责人：Lead（建卡、分派、验收、收尾）；Implementer（D6-01）；Verifier（D6-02）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 4 节 12-30 行、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4 节、[需求 v1.5](../product/requirements-v1.5.md) FR-10/FR-11/FR-14（题型卡“人工审核后发布”）、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 2.4/2.5/7 节（审核与权限）、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[audit_log.schema.json](../../shared/schemas/audit_log.schema.json)、[shared/README.md](../../shared/README.md) 第 2/3 节（尤其第 1、8 条）、[第五天任务卡](TASK-S1-D5.md)

## 0. 通用约束（三张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改已装版本；不改 `server/pyproject.toml`；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；不读 `D:\归档\资料` 与 `corpus/`（并行会话的 V4 数据处理试点产物，非本轮）。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）；不改 `shared/` 契约（发现契约缺口写在交接“建议”）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`（实现者交付前跑全量，确认 D1～D5 回归）。
- 现有基础设施（D1～D5 已交付）：`app.errors`（`AppError`/`BadRequestError`/`NotFoundError`/`ConflictError`/`UnprocessableError` + main 统一处理器；`UnauthorizedError`/`ForbiddenError` 可新增或直接用 `AppError(status_code=401/403, ...)`）、`app.db.transaction.transaction(conn)`（显式 `BEGIN IMMEDIATE`/`COMMIT`/异常与 BaseException 回滚）、`app.deps.get_db`（连接 + 懒迁移 + 关闭）、`app.repositories.sources.now_utc_iso()`、`app.schemas.sources.DateTimeUTC`、`app.repositories.{knowledge,questions}` 的 `*_checked` 单事务校验回调与 `IntegrityError` 兜底转译范式、`server/tests/test_knowledge_api.py`/`test_questions_api.py` 的 fixture 与 `_assert_*_schema` 范式（均可只读复用，不改它们）。
- 数据库（`0002_business_core` 已建）：`audit_logs`（11 列：`id`、`target_type`、`target_id`、`action`、`submitted_by`、`reviewed_by`、`decision`、`comment`、`details`、`target_version`、`created_at`；`target_type` 13 项 CHECK 含 `source|knowledge_node|knowledge_edge|question|question_type|rubric|ai_provider_config|model_route|prompt_template|prompt_version|memory_item|ai_baseline_package|other`；`decision` 8 项 CHECK `pending|approved|approved_with_changes|rejected|published|rolled_back|archived|not_applicable`；`action` 自由文本 `length>0`；`details` 为 JSON object；`target_version >= 1`；索引 `idx_audit_logs_target (target_type, target_id)`、`idx_audit_logs_created_at`）。`users`（`id`、`username` UNIQUE、`password_hash`、`role` admin|member 默认 member、`display_name`、`created_at`、`updated_at`）与 `sessions` 已建（本卡只读 `users` 做轻量身份，不做登录/会话）。5 个可审核实体表 `sources`、`knowledge_nodes`、`questions`、`question_types`、`rubrics` 均有 `status`（6 项审核枚举）与 `updated_at` 列；`knowledge_nodes`/`questions`/`question_types`/`rubrics` 的 `version` 是 INTEGER ≥1 表内版本号，**`sources.version` 是 TEXT 版次字符串（`source.schema.json` 定义，可空，不是整数版本号）**——`source` 的整数审核版本号由 `audit_logs.target_version` 链维护（见第 2 节 Lead 裁决）。
- 所有 SQL 必须参数化（表名/列名只能来自硬编码白名单映射）；不得把数据库路径、SQL、堆栈、内部异常原文返回给客户端或写进日志；请求/响应模型用 Pydantic v2（`BaseModel`，`extra="forbid"`）。
- 完成后由 Lead 把任务卡状态改 `done` 并汇总；子 Agent 不直接改 `TASK-S1-D6.md` / `STATUS.md` / `CHANGELOG.md` / `START-HERE.md` / `PLAN-20261225-正式开工.md`。

## TASK-S1-D6-01 把关台状态机、轻量身份与审计留痕（Implementer）

| 字段 | 内容 |
| --- | --- |
| 目标 | 实现把关台（审核流转）API：submit → pending_review → approve/approve_with_changes/reject；archive 下架；withdraw 撤回；轻量身份（`X-Actor-Id` 查 `users` 表）与越权/自审拒绝；每次流转写 `audit_logs` 留痕；审计查询接口；离线 API 测试 |
| 输入 | `shared/schemas/audit_log.schema.json`（全文）、`shared/README.md` 第 3 节第 1、8 条、需求 v1.5 FR-10/FR-11/FR-14、设计方案 v0.5 第 7 节（审核与权限）、`server/app/errors.py`、`server/app/db/transaction.py`、`server/app/deps.py`、`server/app/repositories/sources.py`、`server/app/repositories/knowledge.py`、`server/app/repositories/questions.py`、`server/app/api/__init__.py`、`server/app/main.py`、`server/app/db/migrations/0002_business_core.up.sql`（`audit_logs`/`users`/5 个可审核表定义）、`server/tests/test_questions_api.py`（fixture 范式） |
| 允许写的路径 | 新建：`server/app/schemas/reviews.py`、`server/app/repositories/reviews.py`、`server/app/api/reviews.py`、`server/tests/test_reviews_api.py`；修改：`server/app/api/__init__.py`（仅追加导出 `reviews_router`，保留既有路由）、`server/app/main.py`（仅追加 `reviews_router` 的 import 与 `include_router(reviews_router, prefix=API_V1_PREFIX)`，docstring 路由列表可补一句 reviews；不改其他行为）、`server/app/errors.py`（仅可新增 `UnauthorizedError`/`ForbiddenError` 子类，不改既有异常） |
| 产出/验收 | 见下方“D6-01 实现规格”与“D6-01 测试要求”。全量 `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（≥ D5 基线 + 新增）；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过；`git status --short` 无 `*.db` 残留（测试库全在 `tmp_path`；`server/data/` 不被创建）。 |
| 依赖/并行 | 依赖 D2-01 的 `audit_logs`/`users`/5 个实体表与 D3～D5 的基础设施（均已交付）；单独执行。 |
| 负责人/状态 | implementer-d601 / done |

验证记录（Lead 验收，2026-12-30）：`.\.venv\Scripts\python.exe -m pytest server/tests/test_reviews_api.py -q` → 409 passed；全量 `pytest server/tests -q` → `2157 passed`（1748 基线 + 409 新增；Lead 后台复跑 426.46s、Verifier 复跑 421.68s 均一致）；`ruff check`/`format --check` 通过（37 files）；真实 uvicorn 冒烟通过并清理（health 200、capabilities `features=[]`、创建 source → member submit（pending_review, v2）→ admin decide approved（v3）→ admin archive（v4）、audit-logs 3 条、pending 空、无头 401 `UNAUTHENTICATED`、member decide 403 `FORBIDDEN`、`GET /sources/{id}` 为 archived 且版次字符串保持 `"2026 版"`）。实现：`schemas/reviews.py`（5 项目标类型/3 项决定/6 项状态/13 项审计目标/8 项审计结论 + `ReviewDecideRequest`/`AuditLogOut`/`ReviewActionOut`/`AuditLogListOut`/`PendingItemOut`/`PendingListOut`）、`repositories/reviews.py`（`REVIEW_TARGETS` 白名单映射、`latest_submitter`、`apply_transition` 单 `BEGIN IMMEDIATE` 事务内校验+UPDATE+写 `audit_logs`+回读、`list_audit_logs`/`list_pending`）、`api/reviews.py`（7 路由：submit/decide/archive/withdraw + audit-logs + audit-logs/{id} + pending）、`test_reviews_api.py` 409 条；`errors.py` 仅新增 `UnauthorizedError`/`ForbiddenError`；`api/__init__.py`/`main.py` 仅追加 `reviews_router`。`source` 审核版本按 Lead 裁决由 `audit_logs.target_version` 链维护（见第 2 节）；Verifier 复核通过（无必须修复项），见下。

### D6-01 实现规格

**1. 审核目标与状态机（`server/app/repositories/reviews.py` 或 `server/app/schemas/reviews.py` 纯常量/纯函数）**

- 可审核目标类型（白名单映射，表名/主键列来自硬编码映射，不得由用户输入拼 SQL）：
  - `source` → 表 `sources`
  - `knowledge_node` → 表 `knowledge_nodes`
  - `question` → 表 `questions`
  - `question_type` → 表 `question_types`
  - `rubric` → 表 `rubrics`
  - 其余 `target_type`（含 `audit_log` 不存在、`other` 等）→ 422 `INVALID_REVIEW_TARGET_TYPE`（details `{"field": "target_type"}`）。`audit_logs.target_type` CHECK 13 项含以上 5 项。
- 审核状态枚举（与各表 `status` 一致）：`draft|pending_review|approved|approved_with_changes|rejected|archived`。
- 合法流转（仅以下）：
  - `submit`：`draft` → `pending_review`；`rejected` → `pending_review`；`archived` → `pending_review`。
  - `decide`（`approved` / `approved_with_changes` / `rejected`）：仅 `pending_review` → 目标状态。
  - `archive`：`approved` → `archived`；`approved_with_changes` → `archived`。
  - `withdraw`：`pending_review` → `draft`（提交者本人或 admin）。
  - 其他任何转换 → 409 `INVALID_STATUS_TRANSITION`，`details={"from": "<当前状态>", "to": "<目标状态>"}`，数据不变、不写审计。
- 每次成功流转在同一 `BEGIN IMMEDIATE` 事务内：读取目标当前 `status` 与版本（`source` 用审计链审核版本号，其余 4 表用表内 `version`）→ 校验流转合法 → `UPDATE <表> SET status = ?, updated_at = ? WHERE id = ?`，并对 `knowledge_nodes`/`questions`/`question_types`/`rubrics` 同时 `version = version + 1`（`sources` 不改 `version`，保持版次字符串）→ `INSERT INTO audit_logs (...)`（`target_version` = 流转后审核版本号）→ 回读目标与审计行；任何失败整体回滚（不产生审计、不改状态）。

**2. 轻量身份（本卡不做登录/会话；第二周账户/会话骨架再替换为 Bearer 会话）**

- 请求头 `X-Actor-Id`（FastAPI `Header(alias="X-Actor-Id")`，可选 `str | None`）：缺失或空白 → 401 `UNAUTHENTICATED`（`details={}`）。
- 查 `users` 表 `SELECT id, username, role FROM users WHERE id = ?`：不存在 → 401 `UNKNOWN_ACTOR`（`details={}`，不回显 actor id）。角色 `role` 为 `admin` 或 `member`（DB CHECK 保证）。
- 权限规则：
  - `submit` / `withdraw`：`member` 与 `admin` 均可；`withdraw` 还要求 actor 是最近一次提交人（`audit_logs` 中该目标最新一条 `action='submit_review'` 的 `submitted_by`）或 actor 角色为 `admin`；否则 403 `FORBIDDEN`。
  - `decide` / `archive`：仅 `admin`；`member` → 403 `FORBIDDEN`（`details={}`）。
  - 自审禁止：`decide` 时若 `reviewer_id == 最近一次提交人`（最新一条 `action='submit_review'` 的 `submitted_by`）→ 403 `SELF_REVIEW_FORBIDDEN`（`details={}`）；即使 admin 也不能审自己提交的条目（需另一位 admin 审核）。无提交记录（异常数据）时不做自审判断。
  - `archive` 不要求提交人不同（下架由任意 admin 执行）。
- 权限/身份失败时不改状态、不写审计。

**3. 审计写入字段（`audit_logs`，每次成功流转一条）**

- `id`：`al_` + uuid4 hex；`target_type`（5 项白名单之一）；`target_id`；`action`：`submit` → `"submit_review"`，`decide` → `"approve"`/`"approve_with_changes"`/`"reject"`（与 decision 对应），`archive` → `"archive"`，`withdraw` → `"withdraw"`。
- `submitted_by`：`submit`/`withdraw` 时为 actor id；`decide`/`archive` 时为最近一次提交人 id（无提交记录时用 actor id 兜底）；`reviewed_by`：`submit`/`withdraw` 时为 `null`；`decide`/`archive` 时为 actor id。
- `decision`：`submit` → `"pending"`；`decide` → 目标状态（`approved`/`approved_with_changes`/`rejected`）；`archive` → `"archived"`；`withdraw` → `"not_applicable"`。
- `comment`：`decide` 的 body `comment: str | None`（可为 null；可设 max_length 如 2000）；其他动作 null。
- `details`：JSON object，至少 `{"from": "<旧状态>", "to": "<新状态>"}`（可加 `"action": "..."` 等安全字段；不得放密钥/原文/个人信息）。
- `target_version`：流转后目标的新 `version`（整数 ≥1）；`created_at`：UTC ISO 毫秒串。
- 所有审计行必须能通过 `shared/schemas/audit_log.schema.json` 校验（11 字段、`target_type`/`decision` 枚举、`details` object、`target_version` int、`created_at` date-time）。

**4. 请求/响应模型（`server/app/schemas/reviews.py`，Pydantic v2，`extra="forbid"`）**

- `ReviewTargetType(StrEnum)`：5 项；`ReviewDecision(StrEnum)`：`approved`、`approved_with_changes`、`rejected`；`ReviewStatus(StrEnum)`：6 项。
- `ReviewDecideRequest`：`decision: ReviewDecision`、`comment: str | None = None`（`max_length` 可设 2000；空串允许或拒绝均可，固定一种并在测试说明）。
- `ReviewActionOut`：`target_type`、`target_id`、`status: ReviewStatus`、`version: int`、`audit_log: AuditLogOut`。
- `AuditLogOut`：与 `audit_log.schema.json` 的 11 个字段一一对应（`id`、`target_type`、`target_id`、`action`、`submitted_by`、`reviewed_by`、`decision`、`comment`、`details`、`target_version`、`created_at`），`extra="forbid"`；`details` 为 `dict[str, object]`。
- `AuditLogListOut`：`items: list[AuditLogOut]`、`next_cursor: str | None = None`。
- `PendingItemOut`：`target_type`、`target_id`、`status`、`version`、`updated_at`（用于待审列表）。
- `PendingListOut`：`items: list[PendingItemOut]`、`next_cursor: str | None = None`。

**5. 路由（`server/app/api/reviews.py`，`APIRouter(tags=["reviews"])`，前缀 `/api/v1` 由 main 挂载）**

| 方法/路径 | 行为 |
| --- | --- |
| `POST /reviews/{target_type}/{target_id}/submit` | 200 `ReviewActionOut`；身份 `X-Actor-Id`；仅 `draft`/`rejected`/`archived` → `pending_review`；否则 409 `INVALID_STATUS_TRANSITION`；目标不存在 404 `REVIEW_TARGET_NOT_FOUND`；未知 target_type 422 `INVALID_REVIEW_TARGET_TYPE` |
| `POST /reviews/{target_type}/{target_id}/decide` | 200 `ReviewActionOut`；body `ReviewDecideRequest`；仅 admin；自审 403 `SELF_REVIEW_FORBIDDEN`；仅 `pending_review` → decision；否则 409 |
| `POST /reviews/{target_type}/{target_id}/archive` | 200 `ReviewActionOut`；仅 admin；仅 `approved`/`approved_with_changes` → `archived`；否则 409 |
| `POST /reviews/{target_type}/{target_id}/withdraw` | 200 `ReviewActionOut`；提交者本人或 admin；仅 `pending_review` → `draft`；否则 409；非提交者且非 admin → 403 `FORBIDDEN` |
| `GET /reviews/audit-logs` | 200 `AuditLogListOut`；query：`target_type`（可选，5 项 + 可放宽为 13 项？定为 13 项枚举校验，非法 422）、`target_id`、`action`、`decision`（8 项枚举）、`limit`（1..200 默认 50）、`cursor`；按 `id` 升序、`id > cursor` 分页 |
| `GET /reviews/audit-logs/{log_id}` | 200 `AuditLogOut`；404 `AUDIT_LOG_NOT_FOUND` |
| `GET /reviews/pending` | 200 `PendingListOut`；query：`target_type`（可选，5 项；给定时只查该表；不给时按固定顺序 `source`→`knowledge_node`→`question`→`question_type`→`rubric` 合并并按 `target_type` 字典序/固定顺序 + `target_id` 升序？简化：给定 target_type 时按 `target_id` 升序；不给时返回各表合并，按 `(target_type, target_id)` 升序，`cursor` 为不透明字符串（如 `target_type` 与 `target_id` 以 `\|` 连接的 base64url 或简单 `type:id`），`limit` 1..200 默认 50） |

- 路由参数 `target_type` 用 `str` 并在处理函数中校验（避免 FastAPI 枚举路径参数 422 的 details 差异）；未知类型统一 422 `INVALID_REVIEW_TARGET_TYPE`。
- `X-Actor-Id` 用 `Annotated[str | None, Header(alias="X-Actor-Id")]`；所有写路由（submit/decide/archive/withdraw）必须身份；读路由（audit-logs/pending）不要求身份。
- 错误 message 英文短句，无内部信息；404 details `{}`；401/403 details `{}`；409 `INVALID_STATUS_TRANSITION` details `{"from": ..., "to": ...}`；422 `INVALID_REVIEW_TARGET_TYPE` details `{"field": "target_type"}`。
- `main.py` 仅追加 `reviews_router` 的 import 与 `include_router(reviews_router, prefix=API_V1_PREFIX)`；`api/__init__.py` 追加导出 `reviews_router`。

**6. 仓储层（`server/app/repositories/reviews.py`）**

- 常量：`REVIEW_TARGETS: dict[str, str]`（5 项 target_type → 表名）；`AUDIT_COLUMNS`（11 列）；`new_audit_id()` → `al_` + uuid4 hex；`now_utc_iso()`。
- 函数：`get_target(conn, target_type, target_id) -> dict | None`（`SELECT status, version, updated_at FROM <表> WHERE id = ?`）；`list_pending(conn, target_type=None, limit, cursor)`；`apply_transition(conn, target_type, target_id, *, actor_id, actor_role, action: Literal["submit","decide","archive","withdraw"], decision: str | None, comment: str | None) -> dict`：单 `BEGIN IMMEDIATE` 事务内完成身份/权限/自审/状态机校验 + UPDATE + INSERT audit_logs + 回读，返回 `{"target_type", "target_id", "status", "version", "audit_log": {...}}`；任何校验失败抛 `AppError` 子类（事务回滚）。`latest_submitter(conn, target_type, target_id) -> str | None`（最近一条 `action='submit_review'` 的 `submitted_by`，按 `created_at DESC, id DESC` 或 `rowid DESC` 取一条）；`get_audit_log(conn, log_id)`、`list_audit_logs(conn, *, target_type=None, target_id=None, action=None, decision=None, limit, cursor=None)`（按 `id` 升序 `id > ?`，`LIMIT limit+1`）。`IntegrityError` 兜底转译（CHECK/NOT NULL → 422 `VALIDATION_ERROR` 或 409 `INVALID_STATUS_TRANSITION`；不得 500 泄露）。
- 目标表名只来自 `REVIEW_TARGETS` 映射；SQL 中表名用 f-string 仅限白名单常量；所有值参数化。

**7. 测试（`server/tests/test_reviews_api.py`，pytest 离线，全部 `tmp_path`）**

- fixture：`review_client(tmp_path, monkeypatch)`：`monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "reviews-test.db"))` + `with TestClient(create_app()) as client: yield client`（每条用例独立 DB）；辅助 `seed_user(db_path, user_id, role="member", username=None)`：`connect(db_path)` → `apply_migrations`（幂等）→ `INSERT INTO users (id, username, password_hash, role, created_at, updated_at) VALUES (?, ?, 'REPLACE_ME', ?, ?, ?)`（`password_hash` 用占位符如 `"REPLACE_ME"`，不写真实密钥）；或先调一次 API 触发迁移再 seed。辅助 `make_source(client)` / `make_node(client)` / `make_question(client)` 创建 draft 目标；`_assert_error(resp, status, code)`；`_assert_audit_schema(payload)`（jsonschema 校验 `audit_log.schema.json`）。
- 至少覆盖（建议 100+ 用例）：
  1. **正常全流程**（source / knowledge_node / question 各一遍，经 API 创建）：draft → submit（200，`status=pending_review`，`version` 2，`audit_log.action=submit_review`、`decision=pending`、`submitted_by=提交人`、`reviewed_by=null`、`target_version=2`、`details={"from":"draft","to":"pending_review"}`）→ 另一 admin decide `approved`（200，`status=approved`，`version` 3，`action=approve`、`decision=approved`、`reviewed_by=审核人`、`submitted_by=原提交人`、`target_version=3`）→ admin archive（200，`status=archived`，`version` 4，`action=archive`、`decision=archived`、`reviewed_by=admin`）→ 原提交人 submit 重新提交（archived → pending_review，200）→ admin decide `approved_with_changes`（200，`action=approve_with_changes`、`decision=approved_with_changes`）→ admin decide 不再允许（409）。读回目标 `GET /sources/{id}` 或 `GET /knowledge-nodes/{id}` 或 `GET /questions/{id}` 的 `status`/`version`/`updated_at` 与流转一致。
  2. **decide 三种决定**：`approved`、`approved_with_changes`、`rejected` 各一条（rejected 后可 resubmit：rejected → pending_review → approved）；`comment` 写入审计（含 null 与长文本）；每次审计行通过 `audit_log.schema.json` 校验。
  3. **withdraw**：member 提交后本人 withdraw → 200 `status=draft`、`action=withdraw`、`decision=not_applicable`、`reviewed_by=null`；其他 member withdraw → 403 `FORBIDDEN` 且状态不变；admin withdraw 他人提交的条目 → 200；非 pending_review 时 withdraw → 409。
  4. **非法流转 409 `INVALID_STATUS_TRANSITION`（details from/to）且数据/审计不变**：draft 直接 decide/archive → 409；pending_review 直接 archive → 409；approved 再 submit → 409、再 decide → 409；approved_with_changes 再 submit/decide → 409；rejected 直接 decide → 409；archived 直接 decide/archive → 409；draft withdraw → 409；pending_review 再 submit → 409。每种断言 `status`/`version`/审计条数不变。
  5. **身份与越权**：无 `X-Actor-Id` 头 → 401 `UNAUTHENTICATED`（submit/decide/archive/withdraw 各一）；空白头 → 401；不存在的 actor → 401 `UNKNOWN_ACTOR`；member decide → 403 `FORBIDDEN`；member archive → 403 `FORBIDDEN`；admin submit 允许；admin 审他人提交的条目 → 200；admin 审自己提交的条目 → 403 `SELF_REVIEW_FORBIDDEN`（状态仍 pending_review、无审计新增）；另一位 admin 审 → 200；`member` 提交后另一 member 不能 decide（403）；身份失败不写审计、不改状态。
  6. **审计查询**：`GET /reviews/audit-logs` 返回全部按 `id` 升序；过滤 `target_type`/`target_id`/`action`/`decision` 单用与组合；`limit` 1..200 默认 50、`limit=0/201` → 422；cursor 翻页无重复无遗漏、最后 `next_cursor is None`；非法 `decision`/`limit` → 422；`GET /reviews/audit-logs/{id}` 200（与列表一致）/404 `AUDIT_LOG_NOT_FOUND`；特殊/超长 id 404 不 500；审计行 `details` 只含安全字段（无密钥/原文）。
  7. **待审列表**：提交 3 个目标（source/knowledge_node/question）后 `GET /reviews/pending` 返回 3 条（`status=pending_review`）；`?target_type=question` 只返回该类型；`limit`/`cursor` 分页；已 approve/reject/withdraw 的不再出现在 pending；非法 target_type → 422。
  8. **5 类目标**：`question_type`/`rubric` 无 CRUD API，用直接 SQL（`connect(tmp_db)` + `INSERT INTO question_types (...)`/`INSERT INTO rubrics (...)` 满足表约束的最小行，status=draft）插入后经把关台 API submit/decide/archive 成功并写审计（验证表映射通用）；`rubrics` 需 `scoring_points` 非空数组、`total_points` 等满足 CHECK。未知 target_type（如 `audit_log`、`other`、`foo`）→ 422 `INVALID_REVIEW_TARGET_TYPE`；不存在的 target_id → 404 `REVIEW_TARGET_NOT_FOUND`。
  9. **并发**：两 admin 线程同时 decide 同一 pending_review 目标（Barrier 同步、超时保护、join、连接关闭）→ 恰一个 200、另一个 409 `INVALID_STATUS_TRANSITION`（或 403 自审若同一 admin），最终状态为成功者决定、审计只有一条 decide 记录、无 500；并发 submit 同一 draft 目标 → 恰一个 200、一个 409，审计只有一条 submit_review。
  10. **回归**：既有 sources/knowledge/questions CRUD 仍正常（创建/查询/许可规则抽查）；health/capabilities 200 且 `features=[]`；错误格式统一无泄露；跨 TestClient 重启持久化（审计与状态保留）；SQL 注入字符串作为 target_id/comment 等安全存取；未捕获异常仍通用 500。
- 不得修改既有测试文件；D6 测试文件全用 `tmp_path`；不产生仓库 DB。

### D6-01 验收命令（必须亲自运行并贴真实输出摘要）

1. `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（记录总数，≥ D5 基线 + 新增）。
2. `.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过（需要时只 `ruff format` 自己白名单内文件）。
3. `git status --short --untracked-files=all` 只多出白名单文件；扫描（排除 `.venv/.git/.cache/.tools/.dsh-highres-vision/corpus`）无 `*.db`/`*.db-wal`/`*.db-shm` 新增残留；`server/data/` 未被创建。
4. 可选：真实 uvicorn 冒烟（`Q1_DB_PATH` 指向系统临时目录，测完清理进程与临时目录），记在交接里。

## TASK-S1-D6-02 独立复核（Verifier）

| 字段 | 内容 |
| --- | --- |
| 目标 | 只读独立验证把关台状态机、身份/越权/自审、审计留痕与查询、并发、事务原子性、契约一致性与测试质量，不替实现者改代码 |
| 输入 | D6-01 产出、`shared/schemas/audit_log.schema.json`、`shared/README.md` 第 3 节、需求 v1.5 FR-10/FR-11/FR-14、规范 03/04/05、`TASK-S1-D6.md` |
| 允许写的路径 | 无（只读；报告作为消息返回） |
| 产出 | 复核报告：① 全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py` 实测；② 逐路由核对（状态码、字段、错误码 `UNAUTHENTICATED`/`UNKNOWN_ACTOR`/`FORBIDDEN`/`SELF_REVIEW_FORBIDDEN`/`REVIEW_TARGET_NOT_FOUND`/`AUDIT_LOG_NOT_FOUND`/`INVALID_STATUS_TRANSITION`/`INVALID_REVIEW_TARGET_TYPE`/`VALIDATION_ERROR`、统一错误格式、无内部信息泄露）；③ 用临时目录/`python -c` 额外实测：完整流转（submit→decide 三种→archive→resubmit→withdraw）、全部非法流转矩阵、身份缺失/未知/角色越权/自审/他人提交 admin 审核、审计行字段与 `audit_log.schema.json` 校验、审计过滤分页、pending 列表、5 类目标（含直接 SQL 插入的 question_types/rubrics）、并发 decide/submit 恰一成功、事务回滚（失败时状态/版本/审计条数不变）、`X-Actor-Id` 空白/大小写头名处理；④ 代码审查：目标表名/列名是否仅来自白名单映射、值是否参数化、状态机与审计是否同事务、`latest_submitter` 排序是否稳定、权限校验顺序（401→403→404→409 或实现所选顺序需一致且测试固定）、无真实密钥/个人信息/用户素材、无日志泄露；⑤ 白名单核对（无 `server/data/` 创建、无 `*.db` 残留、未改既有 D3～D5 文件与既有测试、未改受保护文件）；⑥ 结论“通过/不通过 + 必须修复项（文件:行、复现）”。 |
| 验收标准 | 报告基于实际命令输出；发现问题写清文件/行/复现命令；不修改任何文件、不创建 commit/push、不装依赖、不读 `corpus/`。 |
| 依赖/并行 | 依赖 D6-01 完成；与 D6-03 串行（先复核后收尾）。 |
| 负责人/状态 | verifier-d6 / done |

复核记录（verifier-d6，只读；2026-12-30）：**通过，无必须修复项**。独立复跑全量 `2157 passed`（421.68s）、`test_reviews_api.py` 409 passed、`ruff check`/`format --check` 通过（37 files）、`check_env`（12/1/0）、`check_links`（787 链接/70 文件）、`md_check`（74 文件/0 问题）；独立主脚本 33053 项检查 0 失败（864 条审计响应/DB 记录通过 `audit_log.schema.json`、315 个错误响应格式通过、431 个合法动作、135 个非法 409）、并发脚本 1004 项 0 失败、补充脚本 62 项 0 失败。核对结论：7 路由与错误码（`UNAUTHENTICATED`/`UNKNOWN_ACTOR`/`FORBIDDEN`/`SELF_REVIEW_FORBIDDEN`/`REVIEW_TARGET_NOT_FOUND`/`AUDIT_LOG_NOT_FOUND`/`INVALID_STATUS_TRANSITION`/`INVALID_REVIEW_TARGET_TYPE`/`VALIDATION_ERROR`）全部符合；5 类目标 × 6 状态 × 6 动作 = 180 组合：45 合法全部 200 且状态/版本/审计字段正确、135 非法全部 409 且状态/版本/`updated_at`/审计总数不变；5 类各走 12 次合法流转版本链 2..13 与审计 `target_version` 链一致；`source` 版次字符串（含 NULL）全程不变、`GET /sources/{id}.version` 仍返回原版次字符串，其余 4 表 GET 读回 version 与流转一致；身份：无头/空白 401、未知 actor 401 不回显、member decide/archive 403、非提交人 withdraw 403、admin 代撤 200、自审 403 `SELF_REVIEW_FORBIDDEN` 且状态/审计不变、另一位 admin 审 200、`actor_role` 参数不用于授权；校验顺序固定（422→401→403 角色→404→403 动作级→409）；`latest_submitter` 按 rowid DESC 稳定；并发 decide 12 轮/自审并发 6 轮/submit 15 轮/withdraw 6+4 轮/8 线程 submit 4 轮/4 线程 decide 4 轮 → 均恰一成功或允许结果、审计恰增一条、无 500/超时；审计主键冲突→500 通用文案回滚、NOT NULL→422 回滚，恢复后可正常流转；SQL 注入/9 组特殊超长 id/14 组非法 body/`X-Actor-Id` 头名大小写/405/404 统一格式无泄露；`REVIEW_TARGETS` 硬编码映射、值全参数化、`apply_transition` 单 `BEGIN IMMEDIATE` 事务、无 logging/print、无真实密钥；白名单 7 文件仅最小增量、D3～D5 文件与测试未改、无 DB 残留、未 commit/push；409 条测试无空洞、全 `tmp_path`、无默认 DB 命中、无 `time.sleep`。

## TASK-S1-D6-03 收尾与台账（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 全量验证、更新接口文档与台账、写交接，保证 12-30 可交接给 12-31 |
| 输入 | D6-01/D6-02 产出与复核报告 |
| 允许写的路径 | `docs/plans/TASK-S1-D6.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md` |
| 产出 | ① 跑全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`（及 `.cache/md_check.py` 若在）并记录真实结果；② 任务卡三卡状态改 `done` 并写验证记录；③ STATUS 任务看板 12-30 行 `done`、下一步 12-31、环境事实、未决问题、交接日志（最新在上）；④ CHANGELOG 追加 12-30 条目；⑤ 开工计划 12-30 行标注完成并追加当日日志；⑥ `server/README.md` 补把关台 API 清单、状态机/身份口径与目录；⑦ START-HERE 状态同步；无 commit/push。 |
| 验收标准 | 全量 pytest 全绿、check_env 无失败、check_links 通过、`git status --short` 无密钥/缓存/数据库文件；任务卡/STATUS/CHANGELOG 一致。 |
| 依赖/并行 | 依赖 D6-01、D6-02。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-30）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `2157 passed`（后台复跑 426.46s）；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `37 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区未提交改动，预期）/ 失败 0；`python tools/check_links.py` 与 `.cache/md_check.py` 收尾复跑通过（数字见 STATUS 交接日志）；`git status --short` 无 `*.db`/缓存/密钥/用户素材；已清理被忽略的 `server/.pytest_cache`、`server/.ruff_cache`；未创建 commit/push。已更新本任务卡、STATUS、CHANGELOG、开工计划、START-HERE、server/README（把关台 API 清单、状态机/身份口径、目录）；第七天任务卡 `TASK-S1-D7.md` 已建。

## 1. 第六天完成标准（Lead 验收）

- `POST /api/v1/reviews/{target_type}/{target_id}/submit|decide|archive|withdraw`、`GET /api/v1/reviews/audit-logs`、`GET /api/v1/reviews/audit-logs/{id}`、`GET /api/v1/reviews/pending` 离线测试全绿。
- 状态机仅允许：`draft|rejected|archived → pending_review`（submit）、`pending_review → approved|approved_with_changes|rejected`（decide）、`approved|approved_with_changes → archived`（archive）、`pending_review → draft`（withdraw）；其余 409 `INVALID_STATUS_TRANSITION` 且数据/审计不变。
- 身份：`X-Actor-Id` 缺失/空白/未知 401；member decide/archive 403；自审 403 `SELF_REVIEW_FORBIDDEN`；withdraw 仅提交者本人或 admin。
- 每次成功流转写一条 `audit_logs`（字段/枚举/`details`/`target_version`/UTC 时间符合 `audit_log.schema.json`），审计查询过滤/分页可用；失败回滚不留审计。
- 并发 decide/submit 恰一成功、无 500；5 类目标（含直接 SQL 插入的 question_types/rubrics）可流转。
- 独立复核通过（或必须修复项已修复复测）；全量回归全绿（含 D1～D5 既有测试）。
- 台账（任务卡/STATUS/CHANGELOG/开工计划/START-HERE/server/README）已更新；未创建 commit/push；未改网页、未写密钥、未碰硬件、未触碰 `corpus/` 与 `docs/architecture/data-preprocessing-v0.1.md`。

## 3. D6 差异登记与遗留项（Lead 汇总 Verifier 复核结论）

**可接受语义/约定（Verifier 已核实与任务卡/Schema 一致）**

1. `source` 审核版本口径（Lead 裁决）：`sources.version` 是 TEXT 版次字符串不可自增；`source` 的整数审核版本号由 `audit_logs.target_version` 链维护（无审计记录初值 1，每次流转 +1，首次 submit 后 2）；流转响应/`list_pending` 的 `version` 为该整数；`UPDATE sources` 只改 `status`/`updated_at`，`GET /sources/{id}.version` 仍返回版次字符串。其余 4 表用表内整数 `version = version + 1`。
2. 校验顺序（固定）：422 `INVALID_REVIEW_TARGET_TYPE` → 401 `UNAUTHENTICATED`/`UNKNOWN_ACTOR` → 403 角色（member decide/archive → `FORBIDDEN`）→ 404 `REVIEW_TARGET_NOT_FOUND` → 403 动作级（withdraw 非提交人且非 admin → `FORBIDDEN`；decide 自审 → `SELF_REVIEW_FORBIDDEN`）→ 409 `INVALID_STATUS_TRANSITION`；请求体 Pydantic 校验先于身份检查；角色先于自审；自审先于状态机；非提交人 withdraw 先于状态机。
3. 授权一律以事务内 `SELECT id, username, role FROM users WHERE id = ?` 的 role 为准；`apply_transition` 的 `actor_role` 参数仅签名兼容、不用于授权。
4. `comment`：省略/null → 审计 NULL；空串/纯空白允许原样存储；>2000 → 422 `VALIDATION_ERROR`；仅 decide 写入 comment，其他动作恒 NULL。`details` 固定 `{"from","to"}` 两键。`withdraw` 的 `submitted_by` 恒为 actor（admin 代撤时也是 admin）。
5. 审计查询 `target_type`/`decision` 用枚举校验（非法 → 422 `VALIDATION_ERROR`）；`action=""`/`target_id=""` 按空串精确过滤返回空列表 200；`pending` 非法 `target_type` → 422 `INVALID_REVIEW_TARGET_TYPE`；合并 pending 按 `(target_type, target_id)` 字典序（`knowledge_node < question < question_type < rubric < source`）；合并游标为不透明 base64url(JSON)，单类型游标为明文 `target_id`；空串 cursor 视为未提供；非法游标 → 422 `VALIDATION_ERROR`。
6. `IntegrityError` 兜底：CHECK/NOT NULL → 422 `VALIDATION_ERROR`；其余（含主键冲突）→ 500 `INTERNAL_ERROR` 通用文案。
7. 直调仓储非法 `action`/`decision` 抛 `ValueError`（API 层经 Pydantic 枚举校验不可达）；合并 pending 游标可被构造任意合法 `(target_type,target_id)` 偏移（只读、不涉及权限/写入）；`source` 审核版本取 `MAX(target_version)`，外部直插更高 `target_version` 审计行会使其跳变；`PendingItemOut.updated_at` 经 `DateTimeUTC` 解析，外部直插非法时间行会使 pending 列表 500 通用文案（与 D3～D5 外部坏行同类）。
8. `X-Actor-Id` 多值头取第一个值（轻量明文头本可任意声明，无提权放大，属行为说明）。

**登记项与遗留（不阻塞 D6 验收，后续处理）**

- 既有 `sources`（及 knowledge/questions）PATCH 仍可直接改 `status` 且不写审计（D3～D5 契约与测试依赖，D6 未改）；第二周账户/会话骨架落地时统一收紧（各实体 PATCH 不再接受 `status` 或要求走把关台），届时更新既有测试；`source` 审核版本号只随把关台流转递增，可能与被 PATCH 直改的 `status` 不同步。
- 外部直插坏行（如 `locator='{}'` 缺子字段、`created_at` 非时间、`details` 非 JSON）读回 500 通用文案无泄露（API 创建不会产生）；无审计记录的异常 pending source 行 `version` 回退初值 1，admin decide 后 `version=2`、`submitted_by=actor` 兜底、不判自审（异常数据边界）。
- 全量测试耗时约 7 分钟（`test_reviews_api.py` 409 条每条独立 TestClient+DB）；后续可适度合并参数化组合，当前保留覆盖。
- 第二周可评估新迁移显式拆分 `source` 版次字段与审核版本号（+ D3 契约变更）。
- 被忽略缓存 `server/.pytest_cache/v/cache/lastfailed` 曾留历史失败 nodeid（旧参数名），已由 Lead 清理缓存；不影响交付。
- D3/D4/D5 既有遗留（懒迁移并发无锁、环/变式链深度上限 1000、外部坏行读回 500、`sleep(0.02)` 时间断言、静态 OpenAPI 未补等）不在 D6 范围，D6 未加重。

## 2. 口径说明与登记（Lead 预先裁决）

- **`source` 的审核版本口径（Lead 裁决，2026-12-30）**：`sources.version` 在 `source.schema.json`/D3 契约中是来源版次字符串（TEXT NULL，如 `"2020年修订"`），不是整数版本号，不能自增或覆盖。`source` 的整数审核版本号由 `audit_logs.target_version` 链维护：无审计记录时初值 1，每次流转 +1（首次 submit 后为 2，decide 后 3，archive 后 4…）；流转响应 `ReviewActionOut.version`、`get_target`、`list_pending` 中的 `version` 为该整数审核版本号；`UPDATE sources` 只改 `status`/`updated_at`，版次字符串保持不变；`GET /api/v1/sources/{id}` 读回的 `version` 仍是版次字符串（测试按此断言，不要求与审核版本号相等）。其余 4 表（`knowledge_nodes`/`questions`/`question_types`/`rubrics`）直接用表内整数 `version = version + 1`，与 GET 读回一致。第二周账户/会话收紧时可考虑把 `source` 版次字段与审核版本号显式拆分（新迁移 + D3 契约变更）。

- **身份模型**：本卡只做轻量 `X-Actor-Id` 查 `users` 表（第二周账户/会话骨架再替换为 Bearer 会话）；不实现登录、密码校验、会话签发；不提供用户管理 API（测试通过直接 SQL 插入 users 行，`password_hash` 用占位符 `REPLACE_ME`，不写真实密钥/哈希）。
- **既有 PATCH 的 `status` 字段**：D3～D5 各实体 PATCH 目前仍可按枚举直接改 `status`（既有契约与测试依赖，D6 不改 D3～D5 文件/测试）。把关台 `reviews` API 是审核流转的权威入口并写审计；第二周账户/会话骨架落地时统一收紧（各实体 PATCH 不再接受 `status`，或要求走把关台），届时更新既有测试。本项登记为已知边界，不阻塞 D6。
- **审计覆盖**：本卡只对把关台流转（submit/decide/archive/withdraw）写 `audit_logs`；各实体 CRUD 的创建/更新/删除不写审计（后续如需要另立卡）。`audit_logs.target_type` 13 项枚举中本卡只使用 5 个可审核实体 + 读取查询可过滤 13 项。
- **`target_version`** 记录流转后的目标 `version`（每次流转 `version+1`）。
- **自审判断**：以 `audit_logs` 中该目标最新一条 `action='submit_review'` 的 `submitted_by` 为“最近提交人”；无提交记录时不判自审。
- **并发**：所有流转在单个 `BEGIN IMMEDIATE` 事务内校验+更新+写审计，写锁串行化；后到者见状态已变返回 409。
