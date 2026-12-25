# TASK-S1-D7 第七天任务卡（2026-12-31：任务队列骨架、AI 契约/表骨架校验、周验收）

- 状态：active（2026-12-31 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-30 制定（D6 实现落盘、Verifier 复核期间）
- 负责人：Lead（建卡、分派、验收、收尾）；Implementer（D7-01）；Verifier（D7-03）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 4 节 12-31 行与第 7 节 S1 验收标准、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/3.4/4 节与 5.9、[需求 v1.5](../product/requirements-v1.5.md) FR-30～FR-32、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 13/14 节、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[AI 契约草案](../../shared/contracts-ai-v3.md)、[shared/README.md](../../shared/README.md) 第 2/3 节、[第六天任务卡](TASK-S1-D6.md)

## 0. 通用约束（四张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改已装版本；不改 `server/pyproject.toml`；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；不读 `D:\归档\资料` 与 `corpus/`（并行会话的 V4 数据处理试点产物，非本轮）。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）；不改 `shared/` 契约（发现契约缺口写在交接“建议”）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`（全量耗时约 6～8 分钟；实现者交付前跑全量，确认 D1～D6 回归）。
- 现有基础设施（D1～D6 已交付）：`app.errors`（`AppError`/`BadRequestError`/`NotFoundError`/`ConflictError`/`UnprocessableError`/`UnauthorizedError`/`ForbiddenError` + main 统一处理器）、`app.db.transaction.transaction(conn)`（显式 `BEGIN IMMEDIATE`/`COMMIT`/异常与 BaseException 回滚、拒绝嵌套）、`app.deps.get_db`（连接 + 懒迁移 + 关闭）、`app.repositories.sources.now_utc_iso()`、`app.schemas.sources.DateTimeUTC`、`app.repositories.{knowledge,questions,reviews}` 的单事务校验回调与 `IntegrityError` 兜底转译范式、`server/tests/test_reviews_api.py` 的 fixture/`_assert_*_schema` 范式（可只读复用，不改它们）。
- 数据库（`0002_business_core` 已建）`jobs` 表（15 列）：`id TEXT PRIMARY KEY NOT NULL`、`type TEXT NOT NULL`、`status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','cancelled'))`、`attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0)`、`payload_ref TEXT`、`result_ref TEXT`、`error TEXT`、`model TEXT`、`prompt_version TEXT`、`tokens INTEGER NOT NULL DEFAULT 0 CHECK (tokens >= 0)`、`idempotency_key TEXT UNIQUE`（可空）、`created_at TEXT NOT NULL`、`started_at TEXT`、`finished_at TEXT`、`updated_at TEXT NOT NULL`；索引 `idx_jobs_status`、`idx_jobs_type`。**`jobs` 表没有 `available_at` 列**（退避在 worker 内 `await sleep(backoff)` 实现，见下）。
- 所有 SQL 必须参数化；不得把数据库路径、SQL、堆栈、内部异常原文返回给客户端或写进日志；请求/响应模型用 Pydantic v2（`BaseModel`，`extra="forbid"`）。
- 完成后由 Lead 把任务卡状态改 `done` 并汇总；子 Agent 不直接改 `TASK-S1-D7.md` / `STATUS.md` / `CHANGELOG.md` / `START-HERE.md` / `PLAN-20261225-正式开工.md`。

## TASK-S1-D7-01 任务队列骨架：`jobs` 仓储、asyncio worker 与 API（Implementer）

| 字段 | 内容 |
| --- | --- |
| 目标 | 在已有 `jobs` 表上实现任务队列骨架：创建（幂等键）/查询/取消/重试 API、原子认领与执行（asyncio worker）、失败重试与指数退避、最大尝试次数、协作式取消、未知类型失败处理；离线测试 |
| 输入 | 技术路线图 v1.2 第 3.1/3.4 节（任务表字段/队列/降级）、`server/app/errors.py`、`server/app/db/transaction.py`、`server/app/deps.py`、`server/app/repositories/questions.py`、`server/app/api/questions.py`、`server/app/api/__init__.py`、`server/app/main.py`、`server/app/db/migrations/0002_business_core.up.sql`（`jobs` 定义）、`server/tests/test_questions_api.py`（fixture 范式） |
| 允许写的路径 | 新建：`server/app/schemas/jobs.py`、`server/app/repositories/jobs.py`、`server/app/worker.py`、`server/app/api/jobs.py`、`server/tests/test_jobs.py`；修改：`server/app/api/__init__.py`（仅追加导出 `jobs_router`，保留既有路由）、`server/app/main.py`（仅追加 `jobs_router` 的 import 与 `include_router(jobs_router, prefix=API_V1_PREFIX)`，docstring 路由列表可补一句 jobs；不改其他行为） |
| 产出/验收 | 见下方“D7-01 实现规格”与“D7-01 测试要求”。全量 `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（≥ D6 基线 + 新增）；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过；`git status --short` 无 `*.db` 残留（测试库全在 `tmp_path`；`server/data/` 不被创建）。 |
| 依赖/并行 | 依赖 D2-01 的 `jobs` 表与 D3～D6 的基础设施（均已交付）；单独执行。 |
| 负责人/状态 | implementer-d701 / done |

验证记录（Lead 验收，2026-12-31）：首轮 `test_jobs.py` 318 passed、全量 2485 passed；Lead 裁决 `mark_done` 成功时清空 `error`（`error = NULL`，仅 status='running' 时生效），实现者修正并新增仓储用例后 319 passed、全量 2486 passed；`verifier-d7` 首轮复核 **通过、无必须修复项**（全量 2486 passed、独立脚本 2632+379+111=3122 项检查 0 失败；jobs 5 路由与错误码、幂等键 201/200、取消/重试状态机、worker 成功/失败退避 `[0.5, 1.0]` → 第 3 次 failed 不再认领、失败后成功 `error is None`、未知 type 失败、queued 取消不认领、running 中取消保持 cancelled 不写 result/tokens/error、`ctx.is_cancelled()`、`CancelledError`/BaseException 传播、非法 handler 返回值按失败尝试、并发认领恰一 10 轮/gather/4 线程、`run_forever` 可退出、连接 finally 关闭、SQL trace 单事务、参数化 SQL、无第三方依赖全部通过）。Verifier 另实测 3 个非阻塞边界，Lead 按“质量优先”要求加固：① tokens 上限 `MAX_SQLITE_INTEGER = 2**63 - 1`（`_coerce_job_result` 超限按非法返回值走失败尝试、`mark_done` 前置校验 422 不写库）；② `_format_exception` 经 `_sanitize_message` 基本脱敏（凭据键值/Windows 盘符路径/常见 Unix 绝对路径前缀替换 `***`）后再截断 500；③ `run_once` 把 `connect` + `apply_migrations` 纳入 `_MIGRATION_LOCK`（锁在认领/执行 handler 前释放），同进程首次并发不再 `database is locked`；④ `create_job` 的 `idempotency_key is not None` 即查重（空串直调也幂等；API 层 `min_length=1` 拒绝空串 422）。加固后 `test_jobs.py` → 366 passed（+47）；全量 `pytest server/tests -q` → `2533 passed`；`ruff check`/`format --check` 通过（43 files）；`verifier-d7` 复测通过（全量 2533 passed、独立复测 338 项检查 0 失败、tokens 2**63/10**30 走失败尝试无 OverflowError、`2**63-1` 成功、脱敏样例无敏感原文且普通消息不误伤、两线程/四线程首次并发无 database is locked、慢 handler 阻塞时另一 worker 仍能完成、空串幂等键直调幂等、白名单仅 3 文件、无 DB 残留）。

### D7-01 实现规格

**1. 模型（`server/app/schemas/jobs.py`，Pydantic v2，`ConfigDict(extra="forbid")`，`StrEnum`）**

- 枚举：`JobStatus`（`queued|running|done|failed|cancelled`）。
- `JobCreate`：`type: str`（min_length 1，max_length 100）、`payload_ref: str | None = None`（max_length 500）、`idempotency_key: str | None = None`（min_length 1，max_length 200）、`model: str | None = None`（max_length 100）、`prompt_version: str | None = None`（max_length 100）。不接受 `id`/`status`/`attempts`/`result_ref`/`error`/`tokens`/`created_at`/`started_at`/`finished_at`/`updated_at`（`extra="forbid"` → 422）。
- `JobOut`：与 `jobs` 表 15 列一一对应的字段（`id`、`type`、`status`、`attempts`、`payload_ref`、`result_ref`、`error`、`model`、`prompt_version`、`tokens`、`idempotency_key`、`created_at`、`started_at`、`finished_at`、`updated_at`），`extra="forbid"`；时间字段为 `str`（存库 UTC ISO 毫秒原样）。
- `JobListOut`：`items: list[JobOut]`、`next_cursor: str | None = None`。

**2. 仓储（`server/app/repositories/jobs.py`，参数化 SQL、固定列清单）**

- 常量 `JOB_COLUMNS`（15 列，顺序与表一致）；`new_job_id()` → `job_` + uuid4 hex；`now_utc_iso()`（复用 `app.repositories.sources.now_utc_iso` 或同语义 UTC 毫秒）。
- `create_job(conn, data) -> tuple[dict, bool]`：单 `BEGIN IMMEDIATE` 事务内：若 `idempotency_key` 非空先 `SELECT * FROM jobs WHERE idempotency_key = ?`，存在则返回 `(existing_row, False)`；否则 INSERT（`id`、`status='queued'`、`attempts=0`、`tokens=0`、`created_at=updated_at=now`，其余取 data/None）→ 回读返回 `(row, True)`；并发相同 key 由 `UNIQUE(idempotency_key)` + `BEGIN IMMEDIATE` 串行化保证只有一条；`IntegrityError` 兜底转译（UNIQUE → 重查返回已有行或 409；CHECK/NOT NULL → 422 `VALIDATION_ERROR`；其他 → 500 `INTERNAL_ERROR` 通用）。
- `get_job(conn, job_id) -> dict | None`；`list_jobs(conn, *, status=None, type=None, limit, cursor=None)`（白名单列过滤、按 `id` 升序、`id > ?`、`LIMIT limit+1`、返回 `(items, next_cursor)`）。
- `cancel_job(conn, job_id) -> dict | None`：单事务内读行；不存在返回 None；`status in ('queued','running')` → `UPDATE jobs SET status='cancelled', finished_at=now, updated_at=now WHERE id=?` → 回读；终态（`done`/`failed`/`cancelled`）→ 抛 `ConflictError("JOB_NOT_CANCELLABLE", ...)`（409，details `{}`）。
- `retry_job(conn, job_id) -> dict | None`：单事务内读行；不存在返回 None；仅 `failed` → `UPDATE jobs SET status='queued', attempts=0, error=NULL, started_at=NULL, finished_at=NULL, updated_at=now WHERE id=?` → 回读；其他状态 → 抛 `ConflictError("JOB_NOT_RETRYABLE", ...)`（409，details `{}`）。
- worker 专用：`claim_next_job(conn, now) -> dict | None`：单 `BEGIN IMMEDIATE` 事务内 `SELECT * FROM jobs WHERE status='queued' ORDER BY created_at ASC, id ASC LIMIT 1`；无则 None；有则 `UPDATE jobs SET status='running', attempts=attempts+1, started_at=?, updated_at=? WHERE id=?` → 回读返回；`mark_done(conn, job_id, result_ref, tokens, now)`、`mark_failed_attempt(conn, job_id, error, now) -> dict`（attempts < max_attempts 时回 queued、error 记录、updated_at=now、finished_at=NULL；否则 failed、finished_at=now）——**仅在 status 仍为 `running` 时更新**（若已被 cancel 为 `cancelled` 则不改，保持 cancelled）；`is_cancelled(conn, job_id) -> bool`；`update_tokens(conn, job_id, tokens)` 可按需。

**3. Worker（`server/app/worker.py`，asyncio；无第三方依赖）**

- `JobContext`（dataclass）：`job_id: str`、`type: str`、`attempt: int`（本次尝试序号，从 1 开始，等于认领后 `attempts`）、`payload_ref: str | None`、`conn: sqlite3.Connection`（可读 DB；handler 可调用 `is_cancelled`）、`is_cancelled() -> bool`（查 `jobs.status == 'cancelled'`）。
- `JobResult`（dataclass，可选）：`result_ref: str | None = None`、`tokens: int = 0`。handler 返回值约定：`None`（result_ref None、tokens 0）、`str`（result_ref）、`JobResult`（result_ref + tokens）；支持同步函数与 `async def` 函数（`inspect.isawaitable` 判断后 await）。
- `Handler = Callable[[JobContext], JobResult | str | None | Awaitable[JobResult | str | None]]`。
- `JobWorker`：
  - `__init__(self, db_path: str | os.PathLike[str], handlers: Mapping[str, Handler] | None = None, *, max_attempts: int = 3, backoff_base_s: float = 0.5, sleep: Callable[[float], Awaitable[None]] | None = None)`：`max_attempts >= 1`、`backoff_base_s >= 0` 校验（ValueError）；`handlers` 默认 `{"noop": _noop_handler}`（`noop` 返回 `JobResult(result_ref="noop:ok", tokens=0)`）；`sleep` 默认 `asyncio.sleep`；保存 `db_path`、参数；不在此连接 DB。
  - `async def run_once(self) -> dict | None`：`conn = connect(self.db_path)`；`try: apply_migrations(conn)`（幂等，确保表存在）→ `claim_next_job(conn, now)` → 无则返回 None → 取 handler（`self._handlers.get(job["type"])`）；无 handler → 视为失败（error 如 `"Unknown job type: <type>"`，走失败退避/最大尝试逻辑；不调用 sleep？统一走失败处理，若未达上限则 sleep(backoff) 后返回）；有 handler → 构建 `JobContext`（`is_cancelled` 用同一 conn 查询）→ 调用（同步或 async，awaitable 则 await）→ 成功：`mark_done`（仅 status 仍 running 时生效；已取消保持 cancelled）→ 回读返回 job dict；handler 抛 `Exception`（不含 `asyncio.CancelledError`/`BaseException`）→ 记录 `error = f"{type(exc).__name__}: {str(exc)}"` 截断到 500 字符（不写堆栈、不写路径/密钥；仅异常类型+消息）→ `mark_failed_attempt` → 若 job 仍为 queued（attempts < max_attempts）则 `await self._sleep(backoff)`，backoff = `self.backoff_base_s * (2 ** (attempt - 1))`（第 1 次失败后 base、第 2 次 2*base、…）→ 返回回读后的 job dict；若已达 max_attempts（status=failed）不 sleep。`finally: conn.close()`。
  - `async def run_forever(self, stop_event: asyncio.Event | None = None, *, poll_interval_s: float = 0.5) -> None`：循环：若 `stop_event` 已 set 则退出；`job = await self.run_once()`；若 None 则 `await self._sleep(poll_interval_s)`（用注入的 sleep，便于测试）；`poll_interval_s > 0` 校验。
  - `register_handler(self, type: str, handler: Handler) -> None`（可选）。
  - 并发认领：两个 worker 同时 `run_once`（同一 DB）→ 依赖 `claim_next_job` 的 `BEGIN IMMEDIATE` 串行化，恰一个认领该任务；另一个若无其他 queued 返回 None。不得在认领事务外修改状态。
- 说明：S1 骨架不保证 exactly-once 执行（handler 失败重试可能重复执行），仅保证状态机与认领原子；不接入真实 AI/OCR（`noop` 为内置示例 handler）；不新增迁移/列。

**4. 路由（`server/app/api/jobs.py`，`APIRouter(tags=["jobs"])`，前缀 `/api/v1` 由 main 挂载）**

| 方法/路径 | 行为 |
| --- | --- |
| `POST /jobs` | 201 新建 `JobOut`；若 `idempotency_key` 已存在 → 200 返回已有 `JobOut`（不新建）；用 `Response` 设置状态码（`response.status_code = 201 if created else 200`） |
| `GET /jobs` | 200 `JobListOut`；query：`status`（可选枚举，非法 422）、`type`（可选 str）、`limit`（默认 50，ge=1 le=200）、`cursor`；按 `id` 升序 |
| `GET /jobs/{job_id}` | 200 `JobOut`；404 `JOB_NOT_FOUND` |
| `POST /jobs/{job_id}/cancel` | 200 `JobOut`；queued/running → cancelled；终态 → 409 `JOB_NOT_CANCELLABLE`；不存在 404 |
| `POST /jobs/{job_id}/retry` | 200 `JobOut`；仅 failed → queued（attempts=0、error/started_at/finished_at 清空）；其他 → 409 `JOB_NOT_RETRYABLE`；不存在 404 |

- 错误 message 英文短句（`Job not found`、`Job cannot be cancelled in its current status`、`Job cannot be retried in its current status`），无内部信息；404/409 details `{}`。
- `main.py` 仅追加 `jobs_router` 的 import 与 `include_router(jobs_router, prefix=API_V1_PREFIX)`；`api/__init__.py` 追加导出 `jobs_router`。

**5. 测试（`server/tests/test_jobs.py`，pytest 离线，全部 `tmp_path`）**

- fixture：`jobs_client(tmp_path, monkeypatch)`：`monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "jobs-test.db"))` + `with TestClient(create_app())`；每条用例独立 DB。worker 测试用 `connect(tmp_path / "worker.db")` + `apply_migrations`，handler 用普通函数或 `async def`；用 `asyncio.run(...)` 在同步测试中驱动协程；fake sleep：`async def fake_sleep(delay): sleeps.append(delay)`。
- 至少覆盖（建议 60+ 用例）：
  1. **API 创建/查询**：`POST /api/v1/jobs` 最小 `{"type":"noop"}` → 201、`job_`+32hex id、`status="queued"`、`attempts=0`、`tokens=0`、`payload_ref/result_ref/error/model/prompt_version/idempotency_key=null`、`created_at==updated_at` UTC 毫秒、`started_at/finished_at=null`；全字段创建（type/payload_ref/idempotency_key/model/prompt_version）读回一致；`type` 空串/超长、未知字段（`id`/`status`/`attempts`/`result_ref`/`tokens`）→ 422；`GET /jobs` 过滤 `status`/`type` 单用与组合、非法枚举/limit 422、`limit` 1..200 默认 50、cursor 翻页无重复无遗漏；`GET /jobs/{id}` 200/404 `JOB_NOT_FOUND`。
  2. **幂等键**：同 `idempotency_key` 第二次 POST → 200 返回同一 `id`（不新建，列表仍 1 条）；不同 key → 201 各自新建；无 key 多次 POST → 各自新建（多个 NULL key 允许）；并发同 key（两线程各自 TestClient + Barrier）→ 恰 1×201 + 1×200、同一 id、最终 1 条、无 500。
  3. **取消**：queued → cancel 200 `status="cancelled"`、`finished_at` 非空、`updated_at` 刷新；再 cancel → 409 `JOB_NOT_CANCELLABLE`；done/failed 状态（用 worker 构造）→ cancel 409；不存在 404。
  4. **重试**：worker 跑失败到 `failed` 后 `POST /retry` → 200 `status="queued"`、`attempts=0`、`error=null`、`started_at=null`、`finished_at=null`；对 queued/running/done/cancelled → 409 `JOB_NOT_RETRYABLE`；不存在 404；retry 后 worker 再跑成功 → done。
  5. **Worker 成功路径**：默认 `noop` handler：`asyncio.run(worker.run_once())` → `status="done"`、`result_ref="noop:ok"`、`attempts=1`、`started_at`/`finished_at` 非空、`tokens=0`、`error=null`；自定义 sync handler 返回 `"res:1"` → result_ref；async handler 返回 `JobResult(result_ref="r2", tokens=7)` → result_ref `r2`、tokens 7；空队列 `run_once()` → None。
  6. **失败重试与退避**：handler 总是抛 `RuntimeError("boom")`、`max_attempts=3`、`backoff_base_s=0.5`、fake sleep：第 1 次 run_once → `status="queued"`、`attempts=1`、`error` 含 `RuntimeError` 与 `boom`、`finished_at=null`、sleeps == [0.5]；第 2 次 → `attempts=2`、`status="queued"`、sleeps == [0.5, 1.0]；第 3 次 → `attempts=3`、`status="failed"`、`finished_at` 非空、sleeps 仍 2 个（达上限不 sleep）；第 4 次 `run_once()` → None（failed 不再认领）；`max_attempts=1` 时首次失败即 failed、无 sleep；`backoff_base_s=0` 时 sleep(0.0)。
  7. **未知类型**：`type="unknown_type"` 入队 → `run_once` → 走失败逻辑（error 含 Unknown/类型名），最终 failed；不抛未捕获异常。
  8. **取消与 worker 协作**：queued 任务 cancel 后 `run_once()` → None（不被认领）；running 中取消：handler 内通过 `ctx.conn` 执行 `UPDATE jobs SET status='cancelled', finished_at=?, updated_at=? WHERE id=?`（或调用 `cancel_job`）后返回成功 → run_once 后 job 仍为 `cancelled`、不被改为 done、`result_ref` 不被写入；handler 内 `ctx.is_cancelled()` 在取消前 False、取消后 True；取消后 `attempts` 保持认领时的值。
  9. **并发认领**：两个 worker（各自连接）对同一 queued 任务并发 `run_once`（`asyncio.gather` 或两线程各 `asyncio.run`）→ 恰一个返回 job、另一个 None；handler 调用计数 == 1；`attempts` == 1；`status="done"`。
  10. **run_forever**：`stop_event = asyncio.Event()`；先入队一个 noop 任务；在 `run_forever(stop_event, poll_interval_s=0.01)` 任务中等待其被处理后 `stop_event.set()` → 循环退出、job 为 done；空队列时用短 poll_interval 运行若干轮后 set stop_event 退出（用 `asyncio.wait_for` 保护，避免挂起）。
  11. **回归与安全**：health/capabilities 200 且 `features=[]`；未知字段 422；SQL 注入字符串作为 `type`/`payload_ref`/`idempotency_key` 原样存取；特殊/超长 job_id 404 不 500；错误格式统一无泄露；跨 TestClient 重启持久化；`jobs` 表数据满足 CHECK（status 枚举等）；测试库全在 `tmp_path`、无仓库 DB 残留。
- 不得修改既有测试文件；D7 测试文件全用 `tmp_path`；不产生仓库 DB。

### D7-01 验收命令（必须亲自运行并贴真实输出摘要）

1. `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（≥ D6 基线 2157 + 新增；记录总数）。
2. `.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过（需要时只 `ruff format` 自己白名单内文件）。
3. `git status --short --untracked-files=all` 只多出白名单文件；扫描（排除 `.venv/.git/.cache/.tools/.dsh-highres-vision/corpus`）无 `*.db`/`*.db-wal`/`*.db-shm` 新增残留；`server/data/` 未被创建。
4. 可选：真实 uvicorn 冒烟（`Q1_DB_PATH` 指向系统临时目录，测完清理进程与临时目录），记在交接里。

## TASK-S1-D7-02 AI 契约/表骨架校验与周验收（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 周验收：一条命令离线验证本周全部交付（迁移 0001→0003、AI 契约 5 schema、AI 表骨架、sources/knowledge/questions/reviews/jobs 冒烟），并产出第一周周报与遗留问题清单 |
| 输入 | D1～D7 全部产出、`shared/schemas/*.schema.json`、`shared/README.md` 第 2/3 节、开工计划第 4/7 节、各日任务卡第 2 节遗留项 |
| 允许写的路径 | 新建：`server/tests/test_week1_acceptance.py`、`docs/plans/WEEK1-REPORT-20261231.md`；修改：`docs/plans/TASK-S1-D7.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md` |
| 产出 | ① `server/tests/test_week1_acceptance.py`：离线周验收冒烟——health/capabilities（`features=[]`、`upstream_publish=false`）；默认注册表 `apply_migrations` 返回 `[1,2,3]`、25 张表（18 业务/AI + `app_meta` + `schema_migrations` + `memories_fts` + 4 影子表）存在、`PRAGMA foreign_key_check []`、逐次 `rollback_last` → `3,2,1,None` → 再 apply `[1,2,3]`（`tmp_path`）；AI 契约 5 schema（`ai_provider_config`/`model_route`/`prompt_template`/`memory_item`/`ai_baseline_package`）元校验通过、`$id` 命名合规、无明文 `api_key` 属性；AI 表骨架（`ai_providers` 无 `api_key` 列、`memories` 条件约束、`memories_fts` 插入中文 ≥3 字可命中、`memory_settings` 默认行 `id=1`、`ai_baselines.signature` 非空）；sources/knowledge/questions/reviews/jobs 各一条最小闭环 smoke（用 `tmp_path` DB + `TestClient`；reviews 需直接 SQL 插入 admin/member users；jobs 用 `POST /jobs` + worker `run_once` 或仅 API 创建）；`shared/schemas/*.schema.json` 12 个全部合法。测试不得写仓库 DB。② `docs/plans/WEEK1-REPORT-20261231.md`：第一周周报——完成项（D1～D7 每项产出/验证摘要）、测试统计（各测试文件用例数、总数）、S1 验收标准当前进度对照（开工计划第 7 节 10 项逐项标 done/doing/todo）、遗留问题清单（汇总 D2～D6 登记项：`prompt_versions` 发布只读保护未实现、可选表 `tool_policies`/`ai_settings` 未建、`seed_memories` 与 `memories.type` 映射、`ai_baselines.signature` 占位须拒绝、懒迁移并发无锁、外部直插 `{}` 坏行读回 500、OpenAPI 422 默认 schema 与静态 yaml 未补 sources/knowledge/questions、环检测深度上限 1000、PATCH `status` 可直改待第二周收紧、`sleep(0.02)` 时间断言、包级导出可补、无 DB 层内容哈希唯一约束、`source` 审核版本口径、`memories.type` 等）、S2 准备清单（数学平面向量 + 物理动量样板、真实 OCR/多模态评测待素材、账户/会话骨架、录入管线、教学路径配置 API、备份恢复）、风险与建议。③ 更新台账。 |
| 验收标准 | `pytest server/tests/test_week1_acceptance.py -q` 全绿；周报链接可点（`check_links` 通过）、内容与各任务卡/STATUS 一致；全量 pytest 全绿。 |
| 依赖/并行 | 依赖 D7-01 完成；与 D7-03 复核串行（先复核后 Lead 收尾）。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-31）：`server/tests/test_week1_acceptance.py` 10 条通过（health/capabilities、迁移全量往返 25 表、12 schema 合法 + AI 无明文 `api_key`、AI 表骨架含 `ai_providers` 无 `api_key` 列/`memories` 条件约束/`memories_fts` 中文子串命中与删除后不命中/`memory_settings` 默认行/`ai_baselines.signature` 非空、sources/knowledge/questions/reviews/jobs 各一条最小闭环 smoke）；周报 `docs/plans/WEEK1-REPORT-20261231.md` 完成（统计 2533 = 各测试文件之和、S1 验收标准 10 项对照、遗留问题清单、S2 准备清单、风险与建议）；Verifier 审阅周报统计与实测一致、对照合理、遗留清单完整、链接通过；Lead 收尾补记 D7-03 复核结论、状态改 `final`、第 1 节 `shared/` 措辞澄清（D7 本轮未改 `shared/` 契约）。

## TASK-S1-D7-03 独立复核（Verifier）

| 字段 | 内容 |
| --- | --- |
| 目标 | 只读独立验证 D7-01 任务队列骨架（API/worker/并发/取消/退避/幂等）与 D7-02 周验收测试/周报，不替实现者改代码 |
| 输入 | D7-01 产出、`TASK-S1-D7.md`、`docs/plans/WEEK1-REPORT-20261231.md`、`server/tests/test_week1_acceptance.py`、规范 03/04/05 |
| 允许写的路径 | 无（只读；报告作为消息返回） |
| 产出 | 复核报告：① 全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py` 实测；② 逐路由核对（状态码、字段、错误码 `JOB_NOT_FOUND`/`JOB_NOT_CANCELLABLE`/`JOB_NOT_RETRYABLE`/`VALIDATION_ERROR`、幂等键 201/200 语义、统一错误格式、无泄露）；③ 用临时目录/`python -c` 额外实测：worker 成功（sync/async/JobResult tokens）、失败重试退避序列（base、2*base、达 max_attempts → failed 不再认领）、未知 type 失败、queued 取消不认领、running 中取消保持 cancelled 不写 done、`ctx.is_cancelled()`、并发认领恰一、`run_forever` 退出、retry 后成功；④ 代码审查：`claim_next_job` 原子认领（`BEGIN IMMEDIATE` 内 SELECT+UPDATE）、`mark_done`/`mark_failed_attempt` 仅 status=running 时更新、无事务外状态修改、连接关闭、参数化 SQL、异常 error 字段不含堆栈/路径/密钥、无第三方依赖；⑤ 白名单核对（无 `server/data/` 创建、无 `*.db` 残留、未改受保护文件/既有测试/D1～D6 文件）；⑥ 周验收测试与周报审阅（内容与任务卡/STATUS 一致、S1 验收标准进度对照合理、遗留问题清单完整、S2 准备清单可执行）；⑦ 结论“通过/不通过 + 必须修复项（文件:行、复现）”。 |
| 验收标准 | 报告基于实际命令输出；发现问题写清文件/行/复现命令；不修改任何文件、不创建 commit/push、不装依赖、不读 `corpus/`。 |
| 依赖/并行 | 依赖 D7-01、D7-02 完成；与 D7-04 串行。 |
| 负责人/状态 | verifier-d7 / done |

复核记录（verifier-d7，只读；2026-12-31）：**首轮通过、无必须修复项；加固后复测通过、无必须修复项**。首轮：全量 `2486 passed`（191.74s）、`test_jobs.py` 319 passed、`test_week1_acceptance.py` 10 passed、`ruff check`/`format --check` 通过（43 files）、`check_env`（12/1/0）、`check_links`（811 链接/72 文件）、`md_check`（76 文件/0 问题）；独立 API 脚本 2632 项、worker/仓储/事务 trace 脚本 379 项、周验收/契约/迁移脚本 111 项检查 0 失败。核对结论：jobs 5 路由与错误码（`JOB_NOT_FOUND`/`JOB_NOT_CANCELLABLE`/`JOB_NOT_RETRYABLE`/`VALIDATION_ERROR`）全部符合；幂等键同 key 201→200 同一 JobOut、并发同 key 恰 1×201+1×200；取消/重试状态机；worker 成功（noop/sync/async/`JobResult` tokens）、失败退避 `[0.5, 1.0]` → 第 3 次 failed 不再认领、失败后成功 `error is None`（Lead 裁决）、未知 type 失败、queued 取消不认领、running 中取消保持 cancelled 不写 result/tokens/error、`ctx.is_cancelled()` 前后 False→True、`CancelledError`/BaseException 传播保持 running、非法 handler 返回值按失败尝试、并发认领恰一（10 轮/gather/4 线程）、`run_forever` 可退出、连接 finally 关闭、SQL trace 单事务、参数化 SQL、无第三方依赖；周验收测试 10 条全 `tmp_path`、无默认 DB 命中、覆盖健康/迁移 25 表/12 schema/AI 表骨架/FTS/5 模块 smoke；周报统计 2486 与实测一致、S1 验收标准对照合理、遗留清单完整、链接通过；白名单/无 DB 残留/未 commit。首轮另实测 3 个非阻塞边界（超大 tokens `OverflowError`、handler 异常消息原文含路径/密钥进入 `jobs.error`、同进程首次并发 `run_once` 新 DB `database is locked`）+ docstring 小项，Lead 要求加固后：复跑全量 `2533 passed`（201.75s）、`test_jobs.py` 366 passed、`test_week1_acceptance.py` 10 passed、`ruff check`/`format --check` 通过（43 files）、独立复测脚本 338 项检查 0 失败；tokens `2**63`/`10**30` 走失败尝试无 `OverflowError`、`2**63-1` 成功、`mark_done` 非法 tokens 9 种 → 422 不写库；脱敏样例（`FileNotFoundError` 含 `C:\secret\dir\file.txt /token=SECRET123`、`password=hunter2`、`api_key=sk-xxxx`、`Authorization: Bearer xxx` 等）无敏感原文且含异常类型，普通消息 `RuntimeError: boom`/`ratio 1/2 and/or 3/4`/`https://example.com/home/page`/`/tmpfile` 不误伤，先脱敏后截断 ≤500；两线程/四线程对全新未迁移 DB 并发首次 `run_once` 多轮无 `database is locked`、慢 handler 阻塞时另一 worker 3 秒内完成第二个任务、已有 DB 并发认领恰一；空串 `idempotency_key` 直调第一次新建、第二次返回已有行，API 空串 422；加固窗口实现者仅改 `repositories/jobs.py`/`worker.py`/`test_jobs.py`；无 DB 残留、未 commit/push。仍存登记项见文末“D7 差异登记与遗留项”。

## TASK-S1-D7-04 收尾与台账（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 全量验证、更新台账与开工计划（12-31 done + 周验收）、写交接，保证第一周收口 |
| 输入 | D7-01/D7-02/D7-03 产出与复核报告 |
| 允许写的路径 | `docs/plans/TASK-S1-D7.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md`、`docs/plans/WEEK1-REPORT-20261231.md` |
| 产出 | ① 跑全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`（及 `.cache/md_check.py` 若在）并记录真实结果；② 任务卡四卡状态改 `done` 并写验证记录；③ STATUS 任务看板 12-31 行 `done`、第一周状态、下一步（第二周：录入管线、账户/会话骨架、教学路径配置 API、样板数据导入模板、备份/恢复）、环境事实、未决问题、交接日志（最新在上）；④ CHANGELOG 追加 12-31 条目；⑤ 开工计划 12-31 行标注完成并追加当日日志；⑥ `server/README.md` 补 jobs API/worker 说明与目录；⑦ START-HERE 状态同步；无 commit/push。 |
| 验收标准 | 全量 pytest 全绿、check_env 无失败、check_links 通过、`git status --short` 无密钥/缓存/数据库文件；任务卡/STATUS/CHANGELOG/周报一致。 |
| 依赖/并行 | 依赖 D7-01、D7-02、D7-03。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-31）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `2533 passed`（D1～D6 基线 2157 + `test_jobs.py` 366 + `test_week1_acceptance.py` 10）；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `43 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区未提交改动，预期）/ 失败 0；`python tools/check_links.py` 与 `.cache/md_check.py` 收尾复跑通过（数字见 STATUS 交接日志）；`git status --short` 无 `*.db`/缓存/密钥/用户素材；已清理被忽略缓存（`.ruff_cache`、`server/.pytest_cache`、`server/.ruff_cache`、`server/app/**/__pycache__`、`server/tests/__pycache__`）；未创建 commit/push。已更新本任务卡、周报（`final` + D7-03 复核结论 + 加固内容）、STATUS、CHANGELOG、开工计划、START-HERE、server/README（jobs API/worker 说明与目录）；第一周收口。

## 1. 第七天完成标准（Lead 验收）

- `POST/GET /api/v1/jobs`、`GET /api/v1/jobs/{id}`、`POST /api/v1/jobs/{id}/cancel`、`POST /api/v1/jobs/{id}/retry` 离线测试全绿；幂等键同 key 第二次 200 返回已有任务、并发同 key 恰一条。
- `JobWorker.run_once` 原子认领、成功 done（sync/async handler、JobResult tokens）、失败重试与指数退避（base、2*base…）、达 max_attempts → failed 不再认领、未知 type 失败、queued 取消不认领、running 中取消保持 cancelled 不写 done、`ctx.is_cancelled()`、并发认领恰一、`run_forever` 可退出；retry 后重新成功。
- AI 契约 5 schema 元校验/示例/无明文 `api_key`；AI 表骨架（`ai_providers` 无 `api_key` 列、`memories` 条件约束、`memories_fts` 中文子串命中、`memory_settings` 默认行、`ai_baselines.signature` 非空）；默认注册表迁移全量往返。
- `server/tests/test_week1_acceptance.py` 全绿；`docs/plans/WEEK1-REPORT-20261231.md` 周报与遗留问题清单完成。
- 独立复核通过（或必须修复项已修复复测）；全量回归全绿（含 D1～D6 既有测试）。
- 台账（任务卡/STATUS/CHANGELOG/开工计划/START-HERE/server/README/周报）已更新；未创建 commit/push；未改网页、未写密钥、未碰硬件、未触碰 `corpus/` 与 `docs/architecture/data-preprocessing-v0.1.md`。

## 3. D7 差异登记与遗留项（Lead 汇总 Verifier 复核结论）

**Lead 裁决/接受的口径（Verifier 已核实实现一致）**

1. `mark_done` 成功（仅 `status='running'` → `done`）时 `error = NULL`（失败历史由 `attempts` 体现）；非 running（含已取消）不命中、任何字段不改；`cancel_job` 不改 `error`；`retry_job` 清空 `error`/`started_at`/`finished_at`、`attempts=0`；`mark_failed_attempt` 仅 running 时更新，attempts < max_attempts → queued（error 记录、finished_at NULL），否则 failed（finished_at=now）。
2. 幂等键：同 `idempotency_key` 的 `POST /jobs` 第二次 200 返回已有 `JobOut`（不新建、不重置状态）；无 key 各自新建；并发同 key 恰 1×201+1×200；UNIQUE 异常且无法重查时兜底 409 `JOB_DUPLICATE`（正常路径不经过）；`create_job` 的 `idempotency_key is not None` 即查重（空串直调也幂等；API 层 `min_length=1` 拒绝空串 422）。
3. `mark_failed_attempt` 在任务卡四参数签名上增加可选 `max_attempts: int = 3`（worker 以关键字传入 `self.max_attempts`）；`mark_done`/`mark_failed_attempt` 任务不存在返回 None，非 running 原样返回当前行。
4. tokens：`MAX_SQLITE_INTEGER = 2**63 - 1`；`_coerce_job_result` 拒绝 bool/非 int/负值/超限（`ValueError`），按非法返回值走失败尝试（不抛 OverflowError、不滞留 running）；`mark_done` 前置校验非法 tokens → 422 `VALIDATION_ERROR` 不写库；`tokens=2**63-1` 合法成功；handler 返回值非法（非 None/str/JobResult、tokens bool/负/非 int/超限、result_ref 非 str/None）按失败尝试处理。
5. error 脱敏：`_format_exception` 先经 `_sanitize_message` 脱敏再截断 500（凭据键值 `authorization`/`access_token`/`refresh_token`/`id_token`/`token`/`api[_-]?key`/`password`/`passwd`/`client_secret`/`api_secret`/`secret_key`/`secret`，`=`/`:` 赋值、可选 Bearer/Basic 前缀、引号值 → `***`；Windows 盘符路径 `X:\...`/`X:/...`；常见 Unix 绝对路径前缀 `/home` `/tmp` `/var` `/etc` `/usr` `/root` `/opt` `/srv` `/mnt` `/media` `/proc` `/sys` `/dev` `/bin` `/sbin` `/run` `/boot` `/lib` `/lib64` `/private` `/Users` `/workspace` 及后续段 → `***`）；普通消息不误伤；不写堆栈。**已知不覆盖**：UNC 路径（`\\server\share`）、无盘符相对路径、带空格 Windows 路径后段（`C:\Program Files\x` 只替换 `C:\Program`）、非上述前缀 Unix 路径（如 `/customroot/...`）、裸 `Basic ...`、其它格式密钥；S1 无真实 handler，S2 接入真实 handler 前评估增强或明确 handler 异常消息约定。
6. 同进程首次并发：`run_once` 把 `connect` + `apply_migrations` 一并纳入 `_MIGRATION_LOCK`（迁移抛 BaseException 时关闭连接并重抛），锁在认领/执行 handler 前释放；两线程/四线程对全新未迁移 DB 并发首次 `run_once` 无 `database is locked`、慢 handler 阻塞时另一 worker 仍能完成；跨进程首次 WAL/迁移竞争仍属 D3 登记基础层缺陷（未改 `db/`、`deps.py`）。
7. handler 抛 `asyncio.CancelledError`/`BaseException` 直接传播、不标记失败，任务保持 `running`（attempts 已 +1）；`handlers` 映射完全替换默认（不自动合并 `noop`）、浅拷贝；`JobContext.is_cancelled()`/`ctx.conn` 仅 handler 执行期间可用（返回后 `sqlite3.ProgrammingError`）；`JobCreate` 不做 strip（`type=" "` 合法）；未实现可选 `update_tokens`（tokens 由成功 `JobResult` 一次写入）；`type` 不限定枚举（未知 type 按失败处理）；外部直插坏行读回 500 通用文案（D3～D6 同类）。
8. 不新增迁移/列（`jobs` 15 列，无 `available_at`）；S1 不保证 exactly-once（handler 失败重试可能重复执行）；不接真实 AI/OCR（`noop` 为示例 handler）；无回收 running 的租约/心跳机制；后续需要跨进程/重启退避或回收 running 时评估新增 `available_at`/租约列迁移与 worker 心跳。

**登记项与遗留（不阻塞 D7 验收，后续处理）**

- 静态 `shared/openapi/q1-server-v1.yaml` 未补 jobs（及 sources/knowledge/questions/reviews）路由；FastAPI 自动 `/openapi.json` 已含 35 个 HTTP 操作（health 2 + sources 6 + knowledge 10 + questions 5 + reviews 7 + jobs 5），422 仍引用默认 `HTTPValidationError`——建议后续契约任务补齐（含统一 422 `ErrorResponse`）。
- `schemas/__init__.py`/`repositories/__init__.py` 包级导出未补 jobs（及各领域模块），可后续统一补齐。
- 脱敏已知边界（UNC、带空格 Windows 路径后段、裸 Basic、非列表 Unix 前缀、其它格式密钥）；S2 前可增强 `_sanitize_message` 或明确 handler 异常消息约定。
- 跨进程首次并发 WAL/迁移竞争（D3 登记：`connect()` WAL PRAGMA 无重试、`deps.get_db` 懒迁移无进程锁；D7 worker 仅同进程锁 `connect+apply_migrations`）；建议统一在 `db/connection.py`/`db/migrations.py`/`deps.py` 加固。
- 全量测试耗时约 3～8 分钟（`test_reviews_api.py` 409 条、`test_jobs.py` 366 条每条独立 TestClient/DB 等）；后续可适度合并参数化组合，当前保留覆盖。
- D3～D6 既有遗留（外部坏行读回 500、环/变式链深度 1000、`sleep(0.02)` 时间断言、PATCH `status` 可直改待第二周收紧、`source` 审核版本口径、`X-Actor-Id` 轻量头、`prompt_versions` 发布只读保护/可选表/`seed_memories` 映射/`signature` 占位拒绝等）见各任务卡与周报第 6 节；D7 未加重。
- 并行会话未跟踪内容 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md` 不属本轮，未读 `corpus/` 内容、未触碰；`corpus/` 可能来自用户资料，不得提交进公开仓库。
- 被忽略缓存目录已由 Lead 收尾清理（`.ruff_cache`、`server/.pytest_cache`、`server/.ruff_cache`、`server/app/**/__pycache__`、`server/tests/__pycache__`；`tools/data_prep/__pycache__` 属并行会话未动）。

## 2. 口径说明与登记（Lead 预先裁决）

- **不新增迁移/列**：`jobs` 表沿用 0002 的 15 列，退避在 worker 内 `await sleep(backoff)` 实现（`sleep` 可注入，测试用 fake sleep 记录时长）；不做 DB 持久化的 `available_at` 调度（S1 骨架足够；后续需要跨进程/重启退避时再评估新迁移）。
- **S1 不保证 exactly-once**：handler 失败重试可能重复执行；仅保证认领原子与状态机正确。不接入真实 AI/OCR（`noop` 为内置示例 handler）。
- **错误字段**：`jobs.error` 只记录 `异常类型: 消息`（截断 500 字符），不写堆栈/路径/密钥；未知 type 记录 `Unknown job type: <type>`。
- **幂等键**：同 `idempotency_key` 的 `POST /jobs` 第二次返回 200 + 已有 `JobOut`（不新建、不重置状态）；无 key 的任务各自新建。
- **retry**：仅 `failed` 可重试，重置 `attempts=0`、`error`/`started_at`/`finished_at` 为 NULL、`status='queued'`；`queued`/`running`/`done`/`cancelled` 不可重试（409 `JOB_NOT_RETRYABLE`）。
- **cancel**：`queued`/`running` 可取消（`finished_at=now`、`updated_at=now`）；worker 对已取消任务的结果不覆盖状态（保持 `cancelled`）；终态不可取消（409 `JOB_NOT_CANCELLABLE`）。
- **周验收报告**：`docs/plans/WEEK1-REPORT-20261231.md` 为第一周周报（Lead 撰写），S1 验收标准对照开工计划第 7 节逐项标注；遗留项从各任务卡第 2 节汇总，不遗漏。
