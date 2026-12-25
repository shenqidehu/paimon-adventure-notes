# TASK-S1-D3 第三天任务卡（2026-12-27：出处簿 CRUD/API）

- 状态：active（2026-12-27 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-26 制定（D2 实现落盘、Verifier 复核期间）
- 负责人：Lead（建卡、分派、验收、收尾）；Implementer（D3-01）；Verifier（D3-02）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 4 节 12-27 行、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/3.4/4 节、[需求 v1.5](../product/requirements-v1.5.md) FR-11（出处簿/出处签/来源分级，第 53–61 行）、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 2.4/2.5 节、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[source.schema.json](../../shared/schemas/source.schema.json)、[shared/README.md](../../shared/README.md) 第 2/3 节、[第二天任务卡](TASK-S1-D2.md)、[首日任务卡](TASK-S1-D1.md)

## 0. 通用约束（三张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改已装版本；不改 `server/pyproject.toml`；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；不读 `D:\归档\资料` 与 `corpus/`（并行会话的 V4 数据处理试点产物，非本轮）。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）；不改 `shared/` 契约（发现契约缺口写在交接“建议”）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`（D3 实现者交付前跑全量，确认 D1/D2 回归）。
- 现有基础设施（D1/D2 已交付）：`app.config.load_settings`（`Q1_DB_PATH`）、`app.main.create_app()` + 统一错误格式（404/405/422/500，含 `RequestValidationError` → 422 `VALIDATION_ERROR`）、`app.db.connect`（WAL/外键/busy_timeout=5000/`sqlite3.Row`/`isolation_level=None` 自动提交）、`app.db.migrations`（`apply_migrations`/`rollback_last`，迁移 0001～0003 已落盘）、`sources` 表（0002；列见下）、`shared/schemas/source.schema.json`、`shared/README.md` 第 3 节枚举登记。
- `sources` 表实际列（0002_business_core）：`id`、`level`、`source_type`、`name`、`version`、`locator`、`url`、`retrieved_at`、`entered_by`、`reviewed_by`、`status`、`verification_records`、`license_note`、`usage_scope`、`ai_info`、`created_at`、`updated_at`；索引 `idx_sources_level`、`idx_sources_status`、`idx_sources_source_type`。JSON 列（`locator`/`verification_records`/`ai_info`）在 SQLite 中为 `TEXT`，带 `json_valid` + `json_type` CHECK。
- 连接为自动提交模式（`isolation_level=None`）：写操作必须在显式事务（`BEGIN IMMEDIATE` / `COMMIT`，异常 `ROLLBACK`）内完成；不得用裸 `conn.commit()` 依赖（无隐式事务）。
- 所有 SQL 必须参数化（`?` 占位），禁止把请求值拼进 SQL 字符串；不得把数据库路径、SQL、堆栈、内部异常原文返回给客户端或写进日志。
- 跨模块 JSON 形状以 `shared/schemas/source.schema.json` 为准；请求/响应模型用 Pydantic v2（`BaseModel`），`extra="forbid"` 拒绝未知字段。
- 完成后由 Lead 把任务卡状态改 `done` 并汇总；子 Agent 不直接改 `TASK-S1-D3.md` / `STATUS.md` / `CHANGELOG.md` / `START-HERE.md` / `PLAN-20261225-正式开工.md`。

## TASK-S1-D3-01 出处簿数据层、校验与 API（Implementer）

| 字段 | 内容 |
| --- | --- |
| 目标 | 在已有 `sources` 表上实现出处簿 CRUD/API：来源等级 A/B/C、精确定位、核验记录追加、许可使用范围校验、统一错误与离线 API 测试 |
| 输入 | `shared/schemas/source.schema.json` 全文、`shared/README.md` 第 3 节第 1/2 条、需求 v1.5 FR-11、`server/app/main.py`、`server/app/api/__init__.py`、`server/app/api/health.py`、`server/app/config.py`、`server/app/db/connection.py`、`server/app/db/migrations.py`、`server/app/db/migrations/0002_business_core.up.sql`、`server/tests/conftest.py`、`server/tests/test_health.py` |
| 允许写的路径 | 新建：`server/app/errors.py`、`server/app/db/transaction.py`、`server/app/deps.py`、`server/app/schemas/__init__.py`、`server/app/schemas/sources.py`、`server/app/repositories/__init__.py`、`server/app/repositories/sources.py`、`server/app/api/sources.py`、`server/tests/test_sources_api.py`；修改：`server/app/api/__init__.py`（仅追加导出 `sources_router`，保留 `health_router`）、`server/app/main.py`（仅追加 `AppError` 异常处理器与 include `sources_router`，不改变既有 health/capabilities/404/405/422 行为） |
| 产出/验收 | 见下方“D3-01 实现规格”与“D3-01 测试要求”。全量 `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过；`git status --short` 无 `*.db` 残留（D3 测试库全在 `tmp_path`；不得在 `server/data/` 或仓库内留下 DB；health/capabilities 路径不得触发建库）。 |
| 依赖/并行 | 依赖 D2-01 的 `sources` 表与 D1-02 的 app 工厂（均已交付）；单独执行，不与其他人并行写同一文件。 |
| 负责人/状态 | implementer-d301 / done |

验证记录（Lead 验收，2026-12-27）：首轮 `.\.venv\Scripts\python.exe -m pytest server/tests/test_sources_api.py -q` → 250 passed；全量 `776 passed`；`ruff check`/`format --check` 通过；真实 uvicorn 冒烟通过（health 200、capabilities `features: []`、POST 201 → PATCH approved+global 200 → 核验 201 → 列表过滤 200 → 降级 422 → DELETE 204 → GET 404）。Verifier 首轮复核“通过、无必须修复项”，但并发交错实测发现 PATCH 许可窗口；按 Lead“质量优先”加固后：`server/app/repositories/sources.py` 新增 `update_source_checked`（单 `BEGIN IMMEDIATE` 事务内重读最新行 → 合并 → `check` 回调校验 → UPDATE → 回读，回调抛 `AppError` 整体回滚），路由改用该函数；`test_sources_api.py` 新增 6 条确定性用例（旧函数语义、回调抛错回滚、两线程并发降级 vs global 必须 422、并发删除 404、Barrier 8 轮 PATCH+DELETE）。加固后 `test_sources_api.py` → 256 passed；全量 `782 passed`；`ruff check`/`format --check` 通过；实现者先跑新并发用例确认加固前 2 条失败（复现原缺陷）、加固后稳定通过。`repositories/__init__.py` 尚未包级导出 `update_source_checked`（功能不受影响，登记为顺手项）。

### D3-01 实现规格

**1. 错误与事务基础**

- `server/app/errors.py`：模块级异常基类 `AppError(Exception)`，属性 `status_code: int`、`code: str`、`message: str`、`details: dict[str, object]`；提供子类或工厂：`NotFoundError`（404，code 由调用方传入如 `SOURCE_NOT_FOUND`）、`ConflictError`（409）、`UnprocessableError`（422）、`BadRequestError`（400）。`__init__` 签名带类型注解与中文 docstring。错误 `message` 为可公开的稳定英文/中文短句，不含 SQL、路径、堆栈、用户输入原文（`details` 只放安全的结构化字段，如 `{"field": "usage_scope"}`，不放整条记录/原文）。
- `server/app/db/transaction.py`：`@contextmanager def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]`：若 `conn.in_transaction` 为真先抛 `RuntimeError`（调用方不得嵌套/持有事务）；`conn.execute("BEGIN IMMEDIATE")`；正常 `COMMIT`；任何异常（含 `BaseException` 分支或 `finally` 逻辑）时若 `conn.in_transaction` 则 `ROLLBACK` 后重新抛出。中文 docstring 说明与 `connect()` 的 `isolation_level=None` 配套。
- `server/app/main.py`：为 `AppError` 注册 `exception_handler`，返回 `JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}})`；在 `create_app()` 中 `include_router(sources_router, prefix="/api/v1")`。保持 `health`/`capabilities` 响应与 D1 行为不变（`features` 仍 `[]`，不新增能力名）。`app/api/__init__.py` 保留 `health_router` 并追加 `sources_router`。

**2. 数据库依赖**

- `server/app/deps.py`：`def get_db(request: Request) -> Iterator[sqlite3.Connection]`（FastAPI `Depends` 依赖）：从 `request.app.state.settings` 取 `Settings`（与 `api/health.py` 相同的读取方式，缺失时抛 `RuntimeError`），`conn = connect(settings.db_path)`，在 `try` 内先 `apply_migrations(conn)`（幂等，确保 0001～0003 已应用；把 `MigrationError` 原样抛出），`yield conn`，`finally: conn.close()`。`health`/`capabilities` 不依赖 `get_db`，因此测试/启动不会因它们创建默认 DB。懒迁移只发生在使用数据库的路由；不得在模块导入时连接数据库。

**3. 仓储层**

- `server/app/repositories/sources.py`：只用 `sqlite3.Connection` + 参数化 SQL；提供明确类型注解的函数（返回 `dict[str, object]` 或 `TypedDict`/dataclass）；JSON 列写入 `json.dumps(value, ensure_ascii=False)`、读取 `json.loads`；`SELECT` 明确列出列（不 `SELECT *`），固定列顺序与 `sources` 表一致。可定义模块常量 `SOURCE_COLUMNS`。
- 时间与 ID：`now_utc_iso()` → `datetime.now(UTC).isoformat(timespec="milliseconds")`（UTC，如 `2026-12-27T01:23:45.678+00:00`，合法 `date-time`）；新 ID `src_` + `uuid.uuid4().hex`（不可猜测，32 位小写十六进制）。
- `create_source(conn, data: dict[str, object]) -> dict[str, object]`：在 `transaction(conn)` 内 INSERT 并 SELECT 回读；`created_at = updated_at = now`；返回完整行（JSON 列已反序列化、`id` 为 `src_...`）。
- `get_source(conn, source_id: str) -> dict[str, object] | None`。
- `list_sources(conn, *, level=None, status=None, source_type=None, usage_scope=None, limit: int, cursor: str | None = None) -> tuple[list[dict], str | None]`：动态 `WHERE` 片段由白名单列名拼接、值用 `?` 参数；均按 `id` 升序，`cursor` 用 `id > ?`；`LIMIT limit + 1` 判断是否有下一页；`next_cursor` 为最后一页返回项的 `id`（`has_more` 时），否则 `None`。
- `update_source(conn, source_id: str, patch: dict[str, object]) -> dict[str, object] | None`：`patch` 已由上层过滤为可更新列的非空集合；`SET` 片段列名来自白名单映射（`name`、`version`、`level`、`source_type`、`locator`、`url`、`retrieved_at`、`reviewed_by`、`status`、`license_note`、`usage_scope`、`ai_info`），值参数化；`updated_at = now`；在事务内 `SELECT` 现存在行（不存在返回 `None` 不更新）→ UPDATE → 回读返回。JSON 值（`locator`/`ai_info`）序列化后写入。
- `delete_source(conn, source_id: str) -> bool`：事务内 DELETE；返回是否删到行（`rowcount > 0`）。
- `append_verification(conn, source_id: str, record: dict[str, object]) -> dict[str, object] | None`：事务内 `SELECT verification_records FROM sources WHERE id = ?`；不存在返回 `None`；解析 JSON 数组（若异常按空数组/`[]` 处理？应保持原值，合法时是数组），追加 `record`，`UPDATE verification_records = ?, updated_at = now`，回读返回。

**4. 请求/响应模型（`server/app/schemas/sources.py`，Pydantic v2，`extra="forbid"`）**

枚举用 `str, Enum`（或 `Literal`）：
- `SourceLevel`：`A`/`B`/`C`。
- `SourceType`：`curriculum_standard`/`textbook`/`study_guide`/`gaokao_real`/`user_upload`/`web`/`self_authored`/`ai_generated`。
- `SourceStatus`：`draft`/`pending_review`/`approved`/`approved_with_changes`/`rejected`/`archived`。
- `UsageScope`：`local_only`/`personal`/`global`。
- `VerificationMethod`：`independent_recalculation`/`cross_source_agreement`/`textbook_cross_check`/`manual_review`/`other`。

子模型（严格对应 `source.schema.json`，`extra="forbid"`，全部 required 子字段但允许 null）：
- `SourceLocator`：`page: str | None`、`question_no: str | None`、`chapter: str | None`、`section: str | None`、`clause: str | None`、`note: str | None`（6 个子字段都必须出现在 JSON 里，值可为 null；默认值全为 null 用于省略 locator 时）。
- `AiInfo`：`generated: bool = False`、`model: str | None = None`、`prompt_version: str | None = None`、`generated_at: DateTimeUTC | None = None`、`validated: bool | None = None`、`notes: str | None = None`。
- `VerificationRecord`：`method: VerificationMethod`、`verified_at: DateTimeUTC`、`verified_by: str`（min_length 1）、`result: str`（min_length 1）、`note: str | None = None`。
- `DateTimeUTC`：Pydantic `datetime` + `AfterValidator`/`field_validator` 要求 `tzinfo is not None`（拒绝无时区 naive 时间），拒绝非 UTC 时区则统一 `astimezone(UTC)` 后输出 `isoformat(timespec="milliseconds")`（保证存储为 UTC ISO 8601）；解析接受 `Z` 与 `+00:00`（Pydantic 原生支持）。
- `http(s) URL` 校验：`url: str | None`，`field_validator` 仅接受 `http`/`https` 且含 netloc 的 URL（拒绝 `javascript:`、`ftp:`、无 scheme、空白等）；空串拒绝。
- 字符串非空：`name`、`entered_by`、`verified_by`、`result`、`name` 等用 `min_length=1`；`name` 同时 `max_length` 可设合理上限（如 500）防滥用；不限制中文。

请求模型：
- `SourceCreate`：`level`、`source_type`、`name`、`version: str | None = None`、`locator: SourceLocator = SourceLocator()`、`url: str | None = None`、`retrieved_at: DateTimeUTC | None = None`、`entered_by`、`license_note: str | None = None`、`usage_scope: UsageScope = UsageScope.local_only`、`ai_info: AiInfo = AiInfo()`。不接受 `id`/`status`/`reviewed_by`/`verification_records`/`created_at`/`updated_at`（`extra="forbid"` → 422）。
- `SourceUpdate`：所有可更新字段都可选且默认 `None` 表示“未提供”（用 `model_fields_set`/`model_dump(exclude_unset=True)` 区分显式 null 与未提供）：`level`、`source_type`、`name`、`version`（可显式 null）、`locator`、`url`（可显式 null）、`retrieved_at`（可显式 null）、`reviewed_by`（可显式 null）、`status`、`license_note`（可显式 null）、`usage_scope`、`ai_info`。不允许 `id`/`entered_by`/`created_at`/`verification_records`/`updated_at`（`extra="forbid"` → 422）。对不可空字段（`level`/`source_type`/`name`/`locator`/`status`/`usage_scope`/`ai_info`）若显式传 `None` 应被拒（422，用 `field_validator` 或类型非 Optional 但默认 None 无法区分；推荐 Optional 字段 + validator 在 `model_fields_set` 且值为 None 时抛 `ValueError`）。空请求 `{}` 时 API 返回 400 `EMPTY_UPDATE`。
- `VerificationRecordCreate`：`method`、`verified_by`、`result`、`note: str | None = None`、`verified_at: DateTimeUTC | None = None`（省略时服务端填 `now_utc_iso()`；显式提供则用其 UTC ISO 毫秒串）。
- `SourceOut`：与 `source.schema.json` 的 17 个字段一一对应（`id`、`level`、`source_type`、`name`、`version`、`locator`、`url`、`retrieved_at`、`entered_by`、`reviewed_by`、`status`、`verification_records`、`license_note`、`usage_scope`、`ai_info`、`created_at`、`updated_at`），`extra="forbid"`；`locator`/`ai_info` 为子模型、`verification_records: list[VerificationRecord]`；时间字段为 `str`（存库 ISO 字符串原样）或 `DateTimeUTC`（输出 ISO）——任选但响应 JSON 必须是合法 `date-time` 字符串。用 `model_config = ConfigDict(extra="forbid")`；JSON 列反序列化后的 dict 直接交给 `SourceOut.model_validate(row)`。
- `SourceListOut`：`items: list[SourceOut]`、`next_cursor: str | None = None`。

**5. 许可与业务校验（`server/app/api/sources.py` 或 `repositories/sources.py`，纯函数便于测试）**

- `validate_usage_scope(level, source_type, status, usage_scope) -> None`：仅当 `usage_scope == "global"` 时校验：必须 `level in ("A","B")`、`source_type not in ("user_upload","web")`、`status in ("approved","approved_with_changes")`；任一不满足抛 `UnprocessableError(code="USAGE_SCOPE_NOT_ALLOWED", message="…", details={"field": "usage_scope"})`（422）。`local_only`/`personal` 不限（未授权扫描件/用户上传可 personal/local_only）。创建与每次 PATCH 都按“更新后的完整状态”校验（先合并 patch，再校验，再落库）。
- 说明：D3 的 PATCH 允许按枚举修改 `status`（FR-11 的审核枚举），审核状态机、流转合法性与审计留痕由 D6 把关台统一收紧/补齐；D3 不写 `audit_logs`。发现此口径与后续冲突时在交接“建议”登记。

**6. 路由（`server/app/api/sources.py`，`APIRouter(tags=["sources"])`，前缀 `/api/v1` 由 main 挂载）**

| 方法/路径 | 行为 |
| --- | --- |
| `POST /sources` | 201 + `SourceOut`；快速校验 → `validate_usage_scope` → `create_source` |
| `GET /sources` | 200 + `SourceListOut`；query：`level`、`status`、`source_type`、`usage_scope`（可选枚举，非法 422）、`limit`（默认 50，`ge=1, le=200`）、`cursor`（可选 str） |
| `GET /sources/{source_id}` | 200 + `SourceOut`；不存在 → 404 `SOURCE_NOT_FOUND` |
| `PATCH /sources/{source_id}` | 200 + `SourceOut`；空 patch → 400 `EMPTY_UPDATE`；不存在 → 404 `SOURCE_NOT_FOUND`；合并后校验许可 → 422 `USAGE_SCOPE_NOT_ALLOWED`；落库前先取现有行（避免存在性/许可泄露顺序：先 404 再 400 空 patch 或先 400？定为：先查存在性 → 404；空 patch → 400；校验 → 422） |
| `DELETE /sources/{source_id}` | 204 无 body；不存在 → 404 `SOURCE_NOT_FOUND` |
| `POST /sources/{source_id}/verifications` | 201 + 更新后的 `SourceOut`；`verified_at` 省略填 now、转 UTC 毫秒串；追加到 `verification_records`；不存在 → 404 |

- 每个路由声明 `response_model` 或 `responses` 状态码与类型注解；`db: sqlite3.Connection = Depends(get_db)`；`status_code=201`/`204` 正确；`DELETE` 返回 `Response(status_code=204)`。
- 404 `SOURCE_NOT_FOUND` 的 `details` 可为 `{}`（不要把 `source_id` 原样回显也可；两种都可，测试按所选断言）；404 路径参数可为任意字符串（含引号/`%`/中文/超长）不得引起 SQL 错误或 500。

**7. 测试（`server/tests/test_sources_api.py`，pytest 离线，全部 `tmp_path`）**

- fixture：`api_client(tmp_path, monkeypatch)`：`monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "sources-test.db"))`（注意 `conftest.py` 的 autouse `isolate_q1_env` 会先清 `Q1_*`，fixture 内再 set；若顺序不确定可在 fixture 中显式 `monkeypatch.delenv` 其他 `Q1_*` 后只 set `Q1_DB_PATH`）；`with TestClient(create_app()) as client: yield client`；另提供辅助函数 `make_source(client, **overrides)` 返回创建结果。**不得**让测试写入仓库内 `server/data/`。
- 至少覆盖（每条独立断言；建议 25+ 用例）：
  1. 最小创建 201：默认值（`status="draft"`、`usage_scope="local_only"`、`verification_records=[]`、`locator` 6 子字段全 null、`ai_info.generated is False`、其余 null）、`id` 以 `src_` 开头且长度 36、`created_at`/`updated_at` 为带时区的 UTC ISO；返回体符合 `SourceOut` 且与 `source.schema.json` 必填字段一致（可用 jsonschema 校验响应 JSON？注意 `SourceOut` 时间字符串是 `+00:00` 合法；有 `jsonschema` 可用）。
  2. 全字段创建 201：含 `version`、完整 `locator`、`url`、`retrieved_at`（带时区）、`reviewed_by`?（create 不接受 → 单独 422 用例）、`license_note`、`ai_info(generated true, model, prompt_version, generated_at, validated, notes)`、`usage_scope="personal"`；读回一致；`version` 为中文/年份字符串正常（如 `"2020年修订"`）。
  3. 创建校验 422（统一错误格式 `error.code == "VALIDATION_ERROR"`）：缺 `entered_by`、空 `name`、非法 `level`、非法 `source_type`、非法 `usage_scope`、`url` 为 `javascript:alert(1)`/`ftp://x`/空串、`retrieved_at` 无时区（`"2026-12-27T01:00:00"`）、`ai_info` 缺子字段、`ai_info` 多余子字段、`locator` 多字段/缺字段（如只给 `{"page": "1"}` 缺其余 5 个必填子字段 → 422）、未知顶层字段（如 `id`/`status`/`verification_records`）→ 422；错误响应不含 Python 异常文本/堆栈/数据库路径。
  4. 许可规则：`draft + A + textbook + global` → 422 `USAGE_SCOPE_NOT_ALLOWED`；`personal` 与 `local_only` 任意 level/type 201；`PATCH status=approved` 后 `A+textbook+global` → 200；`B+study_guide+approved+global` → 200；`C+textbook+approved+global` → 422；`A+user_upload+approved+global` → 422；`B+web+approved+global` → 422；`approved_with_changes` 视同通过（允许 global）；已 `global` 条目 PATCH `level=C` 或 `status=draft` 或 `source_type=web` → 422 且数据不变；PATCH 把 `usage_scope` 改回 `personal` → 200。
  5. GET 单个：200 与创建一致；不存在/特殊字符 id → 404 `SOURCE_NOT_FOUND` 统一错误格式（无堆栈/路径/SQL 文本）。
  6. 列表与分页：创建 5+ 条（不同 level/source_type/usage_scope/status，通过 PATCH 进入 approved/global）；默认列表含全部按 id 升序；各过滤参数单用与组合（`level=A`、`status=approved`、`source_type=textbook`、`usage_scope=global`、`level=B&status=approved`）；`limit=2` 循环取 cursor 翻完所有页、无重复无遗漏、最后 `next_cursor is None`；`limit=0`/`limit=201`/非法枚举 → 422；cursor 为随机字符串（大于所有 id）→ 200 空列表 + `next_cursor None`。
  7. PATCH：改 `name`/`version`/`locator`/`license_note`/`reviewed_by`/`ai_info`/`url`/`retrieved_at` 逐项生效且其余字段不变；显式 `{"version": null}`、`{"license_note": null}` 被应用；不可空字段显式 null（如 `{"name": null}`）→ 422；带 `id`/`entered_by`/`created_at`/`verification_records` → 422；空 `{}` → 400 `EMPTY_UPDATE`；不存在 → 404；`updated_at` 不小于 `created_at`。
  8. 核验：POST `/verifications` 201，`verification_records` 追加 1 条（`method`、`verified_by`、`result`、`note`、`verified_at` 合法 UTC）；省略 `verified_at` 时服务端填当前 UTC；显式提供带时区时间（含 `+08:00` 转 UTC 存储）；追加第二条累计 2 条且顺序保持；非法 `method`/缺 `verified_by`/空 `result`/`verified_at` 无时区 → 422；不存在 → 404；返回体符合 `SourceOut`。
  9. DELETE：204 且无 body；再 GET 404；再 DELETE 404；列表中消失。
  10. 持久化与隔离：同一 `tmp_path` DB 跨两次 `TestClient(create_app())`（退出后重新进入）数据仍在；`tmp_path/sources-test.db` 存在且非空；测试全程未在仓库 `server/data/` 生成 DB（可断言 `not (REPO_ROOT/"server"/"data"/"q1.db").exists()`，若担心并行会话可选；至少保证本测试未创建 `server/data`）。
  11. SQL 注入/畸形输入鲁棒性：`name` 含 `"x'); DROP TABLE sources; --"` 可创建并读回原字符串，表仍可查询；超长 `source_id` 路径返回 404 而非 500；`limit` 负数 → 422。
- 不改既有 `test_health.py`/`test_smoke.py`/`test_db*.py`；D3 路由不改变 health/capabilities 响应（`features` 仍 `[]`）。

### D3-01 验收命令（必须亲自运行并贴真实输出摘要）

1. `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（记录总数，含既有 511 + 新增）。
2. `.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过（需要时只 `ruff format` 自己白名单内的文件）。
3. `git status --short --untracked-files=all` 只多出白名单文件；`Get-ChildItem` 扫描（排除 `.venv/.git/.cache/.tools/.dsh-highres-vision/corpus`）无 `*.db`/`*.db-wal`/`*.db-shm` 新增残留；`server/data/` 未被创建。
4. 可选：真实 uvicorn 启动（`Q1_DB_PATH` 指向临时路径）`POST/GET /api/v1/sources` 冒烟，结束清理进程与临时 DB；若做，记在交接里。注意不要在仓库内留下 DB。

## TASK-S1-D3-02 独立复核（Verifier）

| 字段 | 内容 |
| --- | --- |
| 目标 | 只读独立验证出处簿 API 的契约一致性、许可规则、SQL 安全、错误格式与测试质量，不替实现者改代码 |
| 输入 | D3-01 产出、`shared/schemas/source.schema.json`、`shared/README.md` 第 3 节、需求 v1.5 FR-11、规范 03/04/05、`TASK-S1-D3.md` |
| 允许写的路径 | 无（只读；报告作为消息返回） |
| 产出 | 复核报告：① 全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py` 实测；② 逐路由核对（状态码、字段、默认值、错误码 `SOURCE_NOT_FOUND`/`EMPTY_UPDATE`/`USAGE_SCOPE_NOT_ALLOWED`/`VALIDATION_ERROR`、统一错误格式、无内部信息泄露）；③ 用临时目录/自写 `python -c`（不落仓库文件）额外实测关键边界：许可规则矩阵、分页 cursor、显式 null 与未提供字段区分、`verification_records` 追加、SQL 注入字符串、特殊字符 id、`Q1_DB_PATH` 不设置时 health/capabilities 不创建 DB、未知字段 422；④ 响应 JSON 用 jsonschema 对 `source.schema.json` 校验（`locator`/`ai_info`/`verification_records` 子结构、`date-time` 带时区）；⑤ 代码审查：参数化 SQL、事务边界（写操作显式事务、异常回滚）、连接关闭、`extra="forbid"`、Pydantic validator、错误 message 无泄露、无真实密钥/个人信息/用户素材；⑥ 白名单核对（含无 `server/data/` 创建、无 `*.db` 残留、未改受保护文件/既有测试断言）；⑦ 结论“通过/不通过 + 必须修复项（文件:行、复现）”。 |
| 验收标准 | 报告基于实际命令输出；发现问题写清文件/行/复现命令；不修改任何文件、不创建 commit/push、不装依赖。 |
| 依赖/并行 | 依赖 D3-01 完成；与 D3-03 串行（先复核后收尾）。 |
| 负责人/状态 | verifier-d3 / done |

复核记录（verifier-d3，只读；2026-12-27）：**最终结论通过，无必须修复项**。首轮：全量 `776 passed`、ruff/format、`check_env`（12/1/0）、`check_links`（712 链接/68 文件）、`md_check`（70 文件/0 问题）；独立脚本 1178 项检查 0 失败、180 个响应通过 `source.schema.json` 校验；许可矩阵纯函数 432 组合与串行 48 个 `personal/local_only`、24 个 approved 组合全部正确；SQL 注入/特殊 id/超长 id 安全；错误格式统一且无内部信息泄露；写操作均在显式事务内、连接请求后关闭；250 条测试无空洞且全部 `tmp_path`。并发实测发现 PATCH 许可窗口（见 D3-01 加固）。复测加固后：全量 `782 passed`、`test_sources_api.py` 256 passed、ruff/format 通过；独立并发/串行复测 130 项检查 0 失败——并发降级 vs global（`level=C` 与 `source_type=web` 两场景）global 均 422、最终状态合法；PATCH+DELETE 并发只出现 200/404/204、无 500、无脏状态；`update_source_checked` 的 `check` 在 `conn.in_transaction is True` 内执行、异常回滚且原样传播、旧 `update_source` 语义保留、SET 列白名单、值参数化；新增 6 条测试有效且超时保护齐全；仓库无 DB 残留、`server/data/` 不存在、未 commit/push。其余登记项见文末“D3 差异登记与遗留项”。

## TASK-S1-D3-03 收尾与台账（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 全量验证、更新接口文档与台账、写交接，保证 12-27 可交接给 12-28 |
| 输入 | D3-01/D3-02 产出与复核报告 |
| 允许写的路径 | `docs/plans/TASK-S1-D3.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md`、`docs/plans/TASK-S1-D2.md`（如 D2 收尾未闭环项需补记） |
| 产出 | ① 跑全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`（及 `.cache/md_check.py` 若在）并记录真实结果；② 任务卡三卡状态改 `done` 并写验证记录；③ STATUS 任务看板 12-27 行 `done`、下一步 12-28、环境事实、未决问题、交接日志（最新在上）；④ CHANGELOG 追加 12-27 条目；⑤ 开工计划 12-27 行标注完成并追加当日日志；⑥ `server/README.md` 补出处簿 API 清单与目录；⑦ START-HERE 状态同步；无 commit/push。 |
| 验收标准 | 全量 pytest 全绿、check_env 无失败、check_links 通过、`git status --short` 无密钥/缓存/数据库文件；任务卡/STATUS/CHANGELOG 一致。 |
| 依赖/并行 | 依赖 D3-01、D3-02。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-27）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `782 passed`（526 基线 + 256 test_sources_api）；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `25 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区未提交改动，预期）/ 失败 0；`python tools/check_links.py` → `checked 722 relative links in 68 markdown files`；`.cache/md_check.py` → `markdown files: 71 / issues: 0`；`git status --short` 无 `*.db`/缓存/密钥/用户素材；未创建 commit/push。已更新本任务卡、STATUS、CHANGELOG、开工计划、START-HERE、server/README；第四天任务卡 `TASK-S1-D4.md` 已建。

## 1. 第三天完成标准（Lead 验收）

- `POST/GET/GET{id}/PATCH/DELETE /api/v1/sources` 与 `POST /api/v1/sources/{id}/verifications` 离线测试全绿，字段与 `source.schema.json` 一致。
- 许可规则（`global` 仅 A/B 且非 user_upload/web 且已通过/修改后通过）、`local_only`/`personal` 默认、错误格式与状态码符合规格；SQL 参数化无注入；写操作显式事务。
- 独立复核通过（或必须修复项已修复复测）；全量回归全绿（含 D1/D2 既有测试）。
- 台账（任务卡/STATUS/CHANGELOG/开工计划/START-HERE/server/README）已更新；未创建 commit/push；未改网页、未写密钥、未碰硬件、未触碰 `corpus/` 与 `docs/architecture/data-preprocessing-v0.1.md`。

## 2. D3 差异登记与遗留项（Lead 汇总 Verifier 复核结论）

**已在本轮修复（质量加固）**

- PATCH 并发许可窗口（原“重要登记项”）：已改为 `update_source_checked` 单事务原子重读+合并+校验+更新，并补 6 条确定性并发/回滚测试；Verifier 复测关闭（不再出现 `C/approved/global` 或 `web/approved/global`）。

**可接受语义/登记项（不阻塞 D3 验收）**

1. `PATCH` 对“不存在 + 非法 body”返回 422 `VALIDATION_ERROR`（FastAPI body 校验先于路由），对“不存在 + 合法 body”返回 404 `SOURCE_NOT_FOUND`；空 `{}` 且条目不存在时先 404；测试已按此口径固定。
2. `POST /sources/{id}/verifications` 显式 `verified_at: null` 与省略同义，返回 201 并由服务端填当前 UTC（规格只明确“省略时填”，宽松语义可接受；后续契约可明确）。
3. `reviewed_by` 允许空串、`entered_by`/`verified_by`/`result` 未设 max_length（`source.schema.json` 未要求，后续防滥用再收紧）；`/api/v1/sources/a%2Fb` 由 ASGI 解码为路径分隔符，返回 404 `NOT_FOUND`（路由不匹配，非 500）。
4. `sources.version` 为来源版次字符串（非整数版本号），PATCH 不递增版本；`updated_at` 刷新；`status` 的审核状态机与 `audit_logs` 留痕由 D6 把关台统一收紧/补齐，D3 不写审计日志。

**后续加固项（已登记，S1 后续或专门小任务处理）**

- 懒迁移并发：`app/deps.py` 每请求 `apply_migrations` 无进程内锁，`migrations.py` 先读已应用集合再逐个 `_apply_one`；两个线程同时首次迁移时一个可能 `MigrationError: table app_meta already exists`（Verifier 已复现 3/3）；`connect()` 首次并发 `PRAGMA journal_mode=WAL` 也可能 `database is locked`。建议：`_apply_one` 在 `BEGIN IMMEDIATE` 后重读已应用版本（double-check）或 `get_db` 加进程级锁，并给 `connect()` 的 WAL PRAGMA 加重试/忙等待；补并发首次迁移测试。
- 外部直插 `{}` 占位行读回 500：`sources.locator`/`ai_info` 表默认 `{}` 缺子字段，`SourceOut` 严格校验失败 → 统一 500（无泄露）；API 创建不会产生。建议在 `_decode_row` 对缺省子字段补默认或迁移收紧默认值。
- OpenAPI：FastAPI 自动生成的 422 仍引用默认 `HTTPValidationError`（`components.schemas` 无 `ErrorResponse`）；静态 `shared/openapi/q1-server-v1.yaml` 未含 `/api/v1/sources`（D3 白名单不改 `shared/`）。建议后续契约任务补静态 OpenAPI 的 sources 路由与统一 422 `ErrorResponse`（或路由显式 `responses`）。
- `server/app/repositories/__init__.py` 包级导出可补 `update_source_checked`（当前生产用 `repo.update_source_checked` 模块属性，功能正常）。
- 测试观察：`time.sleep(0.02)` 后断言 `updated_at >` 的用例依赖系统墙钟毫秒前进（极端时钟粒度/回拨下可能 flaky）；建议后续改为等待到时间变化或 `>=` + 字段变化。未捕获 500 通用格式、外部直插坏行、显式 `verified_at: null`、OpenAPI 422 schema 目前由 Verifier 独立脚本覆盖，未进正式测试。
