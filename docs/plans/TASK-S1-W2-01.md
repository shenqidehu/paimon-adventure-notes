# TASK-S1-W2-01 第二周任务卡（2027-01-01～01-07：录入管线、账户会话、教学路径配置、样板导入）

- 状态：done（第二周完成：2026-12-27 开工、2026-12-28 收口；实时进度以 [STATUS.md](STATUS.md) 为准）
- 制定：Lead（第二周开工）
- 负责人：Lead（建卡、契约、整合、验收、收尾）；Implementer（W2-01-A1/A2/B/C/D）；Verifier（W2-01-V）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 5 节、[第一周周报](WEEK1-REPORT-20261231.md) 第 6/8 节、[需求 v1.5](../product/requirements-v1.5.md)（知识星图/题库/出处签/教学路径）、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 8/10 节、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/3.4/4 节、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)

## 0. 第二周范围与样板数据（用户已确认）

用户 2026-12-27 指示：**开工第二周；样板文件暂为物理选修一第一章，已存至题库；样板文件格式为 JSON 的纯文本和题目图像**。指定样板文件：`corpus/entities/questions.jsonl`（仓库根相对路径；157 题，第一章「动量守恒定律」），配套 `corpus/entities/{sources,knowledge_nodes,knowledge_edges,audit_logs,figures}.jsonl` 与 `corpus/books/phy-xb1-main/figures/*.jpg`（5 张题目图像，`figures.jsonl.image_file` 相对 `corpus/` 根）。

- 样板数据属用户上传/搜集的未授权教辅派生内容，**仅本地个人库**（`usage_scope=local_only`）：只能落在本地 `corpus/`、本地 SQLite（`server/data/`，已 gitignore）与本地 `files_dir`；**不得**把其文本、题干、图像或派生内容写入公开仓库、测试样例、文档或提交历史。公开仓库只放通用模板、自建示例（自编短题）与导入工具。
- 除 Lead 负责的本地真实导入外，子 Agent **不读 `corpus/` 内容、不触碰 `corpus/` 与 `tools/data_prep/`**；示例数据一律自建。
- 第二周交付 6 件事：① 录入管线（上传/拍照 → 内容寻址 → 可插拔识别/mock → 人工校对 → 打标 → 提交审核）；② 手动录入与编辑接口、原图/切图/资源目录与哈希校验；③ 教学路径配置 API 与样板配置（数学平面向量、物理选必一；物理必修三跳过）；④ 样板数据导入模板（JSON 纯文本 + 题目图像）与校验脚本，用示例数据走通入库→审核→发布，并用真实第一章数据完成本地导入；⑤ 账户/会话骨架（本地开发用户、密码哈希、Bearer 会话；把关台改用 Bearer；各实体 PATCH 收紧 `status`）；⑥ 周末全链路验收。

## 0.1 通用约束（所有子任务适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外文件时在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改 `server/pyproject.toml`（无新依赖：密码哈希用标准库 `hashlib.scrypt`，上传用 raw body 不用 multipart）。
- 不写真实密钥、个人信息、用户素材；不读 `D:\归档\资料`、`corpus/`、`tools/data_prep/`。不改 `website/`、根 `index.html`；不做 UI；不碰打印机硬件。
- 解释器 `.\.venv\Scripts\python.exe`；测试 `python -m pytest server/tests/<你的测试> -q`；交付前跑一次全量 `python -m pytest server/tests -q`（并行期间其他任务未落盘时全量可能暂时失败，记录真实结果即可）与 `ruff check --no-cache server/app server/tests`、`ruff format --check server/app server/tests`。
- SQL 全参数化；错误响应统一 `{"error":{"code","message","details"}}`（`AppError` 子类）；不回显内部路径/SQL/堆栈/用户输入原文；请求/响应模型 Pydantic v2、`ConfigDict(extra="forbid")`、枚举 `StrEnum`。
- 时间统一 UTC ISO 8601 毫秒字符串（`app.repositories.sources.now_utc_iso()` 同口径）；写操作单 `BEGIN IMMEDIATE` 事务（`app.db.transaction.transaction(conn)`，回调内不做慢 I/O）。
- 完成后返回交接：完成摘要 / 产出文件 / 验证命令与真实结果 / 未决问题与风险 / 建议。子 Agent 不改 `TASK-S1-W2-01.md`、`STATUS.md`、`CHANGELOG.md`、`START-HERE.md`、`AGENTS.md`、`README.md`、`server/README.md`、`shared/README.md`。

## 0.2 Lead 已预置的公共骨架（不要改）

- `server/app/db/migrations/0004_week2_pipeline.up.sql` / `.down.sql`：第二周新增 6 表——`assets`、`figures`、`ingest_batches`、`ingest_pages`、`ingest_items`、`teaching_paths`（字段以 SQL 为准，只读）。
- `server/app/config.py`：`Settings` 新增 `files_dir`（默认 `<仓库根>/server/data/files`，env `Q1_FILES_DIR`）、`max_upload_bytes`（默认 20 MiB，env `Q1_MAX_UPLOAD_BYTES`）、`session_ttl_hours`（默认 720，env `Q1_SESSION_TTL_HOURS`）。
- `server/app/api/__init__.py`、`server/app/main.py`：已挂载 `auth_router`、`ingest_router`、`teaching_paths_router`（前缀 `/api/v1`）。三个 router 文件已由 Lead 建为占位（`server/app/api/auth.py`、`api/ingest.py`、`api/teaching_paths.py`），对应任务直接替换其内容，**不要改 `api/__init__.py` 与 `main.py`**。
- `server/tests/conftest.py` 的 `Q1_ENV_VARS` 已加新环境变量。

---

## TASK-S1-W2-01-A1 账户/会话骨架核心（Implementer impl-auth，done）

**允许写的路径**：新建 `server/app/auth.py`、`server/app/schemas/auth.py`、`server/app/repositories/auth.py`、`server/tests/test_auth.py`；替换 `server/app/api/auth.py`（占位）；修改 `server/app/deps.py`（只追加认证依赖）。

**规格**

1. `app/auth.py`（纯函数、标准库）：
   - `MIN_PASSWORD_LENGTH=8`、`MAX_PASSWORD_LENGTH=128`。
   - `hash_password(password: str) -> str`：`hashlib.scrypt(password.encode("utf-8"), salt=salt16, n=2**14, r=8, p=1, dklen=32)`；salt=`secrets.token_bytes(16)`；返回 `scrypt$16384$8$1$<salt_b64url>$<hash_b64url>`（无填充 base64url）。
   - `verify_password(password: str, stored: str) -> bool`：解析格式，重算并用 `hmac.compare_digest` 比较；任何格式错误返回 False（不抛异常）。
   - `new_session_token() -> str`：`secrets.token_urlsafe(32)`。
   - `hash_session_token(token: str) -> str`：SHA-256 hex。
2. `app/schemas/auth.py`（`extra="forbid"`）：`RegisterRequest`（`username` 3..64，正则 `^[A-Za-z0-9_.-]+$`；`password` 8..128；`display_name` 可选 ≤100）、`LoginRequest`（username/password）、`UserOut`（id、username、role、display_name、created_at）、`SessionOut`（token、token_type 恒 `"bearer"`、expires_at、user: UserOut）。绝不输出 password_hash/token_hash。
3. `app/repositories/auth.py`：
   - `register_user(conn, *, username, password, display_name=None) -> dict`：单 `BEGIN IMMEDIATE` 事务；`SELECT COUNT(*) FROM users` 为 0 时 `role="admin"`，否则 `"member"`（首个本地开发用户即管理员）；`id="usr_"+uuid4().hex`；username 重复 → `ConflictError("USERNAME_TAKEN", "Username already taken")`（409）；返回 UserOut 字段（不含 password_hash）。密码只存哈希。
   - `authenticate_user(conn, username, password) -> dict | None`：用户不存在或密码错返回 None（不区分）。
   - `create_session(conn, user_id, ttl_hours) -> dict`：`id="ses_"+uuid4().hex`、`token=new_session_token()`、`token_hash=hash_session_token(token)`、`expires_at=now+ttl`（UTC 毫秒字符串）、`created_at=now`、`revoked_at=NULL`；返回 `{token, token_type:"bearer", expires_at, user}`（user 为 UserOut 字段）。
   - `resolve_session(conn, token) -> dict | None`：按 `token_hash` 查 sessions JOIN users；要求 `revoked_at IS NULL` 且 `expires_at > now`；返回用户 dict（id/username/role/display_name/created_at）。
   - `revoke_session(conn, token) -> bool`：未撤销的会话置 `revoked_at=now`，返回是否命中。
   - `get_user(conn, user_id) -> dict | None`。
4. `app/deps.py` 追加 `get_current_user(request: Request, db: sqlite3.Connection = Depends(get_db)) -> dict[str, object]`：解析 `Authorization: Bearer <token>`（大小写不敏感 Bearer、token 去空白）；缺失/格式错/`resolve_session` 返回 None → `UnauthorizedError("UNAUTHENTICATED", "Authentication required")`（401，details `{}`，不回显 token）。返回用户 dict。**不修改既有 `get_db`**。
5. `app/api/auth.py`（`APIRouter(tags=["auth"])`）：
   - `POST /auth/register` → 201 `UserOut`（`status_code=201`）。
   - `POST /auth/login` → 200 `SessionOut`（用户名或密码错 → 401 `INVALID_CREDENTIALS`，统一文案，不区分原因）。
   - `POST /auth/logout` → 204（需 Bearer；撤销当前 token；无 body）。
   - `GET /auth/me` → 200 `UserOut`（需 Bearer）。
6. `server/tests/test_auth.py`：全部 `tmp_path`（`Q1_DB_PATH`、`Q1_FILES_DIR`）；覆盖注册（首个 admin、后续 member、重名 409、用户名/密码非法 422）、登录（成功 token 只出现一次且库中只存 token_hash、密码错/用户不存在 401）、me、logout 后 401、过期 401（直接改库 `expires_at` 为过去）、伪造/空白/缺 Bearer 401、`hash_password` 每次盐不同且 `verify_password` 正确/错密码 False/坏格式 False、库中无明文密码与明文 token、并发同名注册恰一成功。

**验收**：`pytest server/tests/test_auth.py -q` 全绿；ruff 通过；既有 `server/tests/test_health.py` 不回归。完成后立刻回报（A2/B/C 依赖本卡）。

---

## TASK-S1-W2-01-A2 把关台换 Bearer + 收紧各实体 PATCH `status`（Implementer impl-tighten，done）

**允许写的路径**：修改 `server/app/api/reviews.py`、`server/app/repositories/reviews.py`（仅 docstring）、`server/app/schemas/sources.py`、`server/app/schemas/knowledge.py`、`server/app/schemas/questions.py`、`server/app/api/sources.py`、`server/app/api/knowledge.py`、`server/app/api/questions.py`（仅在必要时）、`server/tests/test_reviews_api.py`、`server/tests/test_week1_acceptance.py`、`server/tests/test_sources_api.py`、`server/tests/test_knowledge_api.py`、`server/tests/test_questions_api.py`。

**规格**

1. `api/reviews.py`：4 个写路由（submit/decide/archive/withdraw）去掉 `X-Actor-Id` 头，改为 `user: Annotated[dict[str, object], Depends(get_current_user)]`，`actor_id=str(user["id"])`。读路由（audit-logs、audit-logs/{log_id}、pending）保持公开、不带身份。缺失/无效 Bearer → 401 `UNAUTHENTICATED`（由 `get_current_user` 抛出）；`member` 越权 403、自审 403、状态机 409 语义不变。仓储 `apply_transition` 仍查 `users.role`，逻辑不变。
2. 收紧 PATCH：`SourceUpdate`、`NodeUpdate`、`QuestionUpdate` 移除 `status` 字段（从不可空元组中同步移除）；`extra="forbid"` 使 PATCH 带 `status` → 422 `VALIDATION_ERROR` 且不落库。`POST` 创建本来就不接受 status（不动）。列表查询的 `status` 过滤、GET 返回的 status 不变。`api/sources.py` 的 `validate_usage_scope` 仍用合并后的当前行 status 校验 `usage_scope=global`（现在 status 只能由把关台流转改变）。
3. 既有测试更新（保持覆盖语义，不删断言凑绿）：
   - `test_reviews_api.py`：`seed_user` 同时为每个用户写入确定性会话（建议 `token="test-token-"+user_id`、`token_hash=sha256(token)`、`expires_at` 远期、`revoked_at NULL`）；`_headers(actor_id)` 改为返回 `{"Authorization": f"Bearer test-token-{actor_id}"}`；缺失/空白/未知身份场景改为缺 Bearer/坏格式/未知 token → 401 `UNAUTHENTICATED`；`actor_role` 伪造等语义保留；原“读路由带未知/空白 X-Actor-Id 不报错”改为“读路由不要求 Authorization、带无效 Authorization 也不报错”。
   - `test_week1_acceptance.py`：`_seed_user` 同步 seed 会话，Bearer 头替换 `X-Actor-Id`；其余不动（迁移断言已由 Lead 更新）。
   - `test_sources_api.py`、`test_knowledge_api.py`、`test_questions_api.py`：凡用 `PATCH {status: ...}` 准备数据或断言可改状态的用例，改为直接 SQL 置状态（`UPDATE <表> SET status=? WHERE id=?`，仅测试 fixture 可这样）或经把关台流转；原“PATCH status 成功”的用例改为断言 422 `VALIDATION_ERROR` 且库中状态/版本不变；`usage_scope=global` 许可矩阵继续覆盖（approved 行用 SQL 或把关台准备）。不得删除许可/状态相关覆盖。
4. 验收：`pytest server/tests/test_reviews_api.py server/tests/test_sources_api.py server/tests/test_knowledge_api.py server/tests/test_questions_api.py server/tests/test_week1_acceptance.py server/tests/test_auth.py -q` 全绿；ruff 通过。

---

## TASK-S1-W2-01-B 录入管线：内容寻址资产 + 批次/页面/条目 + 可插拔识别 + 提交审核（Implementer impl-ingest，done）

**允许写的路径**：新建 `server/app/storage.py`、`server/app/ingest/__init__.py`、`server/app/ingest/recognizers.py`、`server/app/ingest/handlers.py`、`server/app/schemas/ingest.py`、`server/app/repositories/ingest.py`、`server/tests/test_ingest_api.py`；替换 `server/app/api/ingest.py`（占位）；在 `server/app/repositories/questions.py` **仅追加**公开函数 `create_question_in_transaction(conn, data: Mapping[str, object]) -> dict[str, object]`（调用方已处于事务：按 `compute_content_hash` 去重（重复 → 409 `QUESTION_DUPLICATE` details `existing_id`）→ 插入 draft 题 → 回读；不改既有函数）。

**依赖**：A1 的 `app.deps.get_current_user`（`from app.deps import get_current_user`；返回 dict，`user["id"]`）。若 A1 尚未落盘，先写不依赖它的模块，再接线测试。

**规格**

1. `app/storage.py`：`ContentAddressedStore(root: Path)`：
   - `blob_path(sha256)` = `root/"sha256"/sha256[:2]/sha256`；只接受 64 位小写 hex，否则 `ValueError`。
   - `put_bytes(data: bytes) -> dict{sha256,size_bytes,created:bool}`：计算 SHA-256；写临时文件（同目录）→ `os.replace` 原子落盘；已存在且大小一致直接复用；空字节也允许（API 层拒空上传）。
   - `read_bytes(sha256) -> bytes`；`exists(sha256) -> bool`；`verify(sha256) -> bool`（重读重算）；`verify_all() -> dict{checked,ok,failed}`（可选，供校验脚本/测试）。
   - 目录只在 `put_bytes` 时创建；不得用用户文件名拼路径。
2. `app/ingest/recognizers.py`：`Recognizer` Protocol（`name: str`；`recognize(page: dict, asset_bytes: bytes, context: dict) -> RecognitionResult`）；`RecognitionResult(items: list[RecognizedItem], recognizer: str, meta: dict)`；`RecognizedItem(payload: dict, bbox: dict|None, confidence: float|None)`；`MockRecognizer`（`name="mock"`，确定性：返回 1 个候选，payload 为合法题目草稿——`subject`=批次学科、`question_form="solution"`、`stem={"text":"[mock] 识别占位题干，请人工校对","latex":"","figure_refs":[]}`、`answer="[mock] 待校对"`、`difficulty="basic"`，其余用默认；bbox 可 None；confidence 0.0）；`get_recognizer(name)`（`"mock"` 已注册；未知 → `UnprocessableError("UNKNOWN_RECOGNIZER","Unknown recognizer")`）。
3. `app/repositories/ingest.py`（参数化 SQL、单事务、`IntegrityError` 兜底转译）：
   - assets：`create_asset(conn, *, sha256, media_type, size_bytes, kind="original", width=None, height=None, original_filename=None) -> tuple[dict, bool created]`（sha256 已存在返回已有；`id="ast_"+uuid4().hex`）；`get_asset(conn, asset_id)`；`list_assets(conn, *, kind=None, limit=50, cursor=None)`（可选）。
   - figures：`create_figure(conn, data) -> dict`（幂等：同 id 已存在返回已有）；`get_figure(conn, figure_id) -> dict | None`。
   - batches：`create_batch(conn, data, created_by) -> dict`；`get_batch(conn, batch_id)`；`get_batch_detail(conn, batch_id)`（BatchOut + pages 按 page_no 升序 + items 按 item_no 升序）；`list_batches(conn, *, status=None, subject=None, limit, cursor)`（id 升序游标）。
   - pages：`create_page(conn, batch_id, asset_id, page_no=None) -> dict`（batch 不存在 404 `INGEST_BATCH_NOT_FOUND`；asset 不存在 404 `ASSET_NOT_FOUND`；`page_no` 省略取 batch 内 max+1；重复 409 `INGEST_PAGE_DUPLICATE`；创建后 batch.status 若为 `open` 置 `processing`；`id="pg_"+uuid4().hex`）；`get_page(conn, page_id)`。
   - items：`create_item(conn, batch_id, payload: dict, *, page_id=None, origin="manual", bbox=None, confidence=None) -> dict`（batch 不存在 404；`item_no` 取 batch 内 max+1；`id="itm_"+uuid4().hex`；status `draft`；batch.status 若 `open` 置 `processing`）；`get_item(conn, item_id)`；`update_item(conn, item_id, payload_patch: dict) -> dict`（单事务：不存在 404 `INGEST_ITEM_NOT_FOUND`；`submitted` → 409 `INGEST_ITEM_LOCKED`；`discarded` → 409 `INGEST_ITEM_DISCARDED`；把 `payload_patch` 顶层键合并进 payload（值为 `None` 的键删除或按 schema 处理；只允许题目草稿字段，白名单）；status 置 `edited`，version+1，updated_at；回读）。
   - `recognize_page(conn, page_id, settings, recognizer_name=None) -> dict`：单事务（`BEGIN IMMEDIATE`）：page 不存在 404 `INGEST_PAGE_NOT_FOUND`；page.status 必须为 `uploaded`/`failed`，否则 409 `INGEST_PAGE_NOT_RECOGNIZABLE`；取 batch、asset；从 `ContentAddressedStore(settings.files_dir).read_bytes(asset["sha256"])`；`get_recognizer(name)`（默认 `page.recognizer or "mock"`；未知 422）；插入一条 `jobs` 记录（`id="job_"+uuid4().hex`、`type="ingest.recognize"`、`status="done"`、`attempts=1`、`payload_ref=page_id`、`result_ref=f"ingest_page:{page_id}"`、`tokens=0`、`started_at=finished_at=created_at=updated_at=now`）；写 items（`origin="recognized"`、status `recognized`、payload/bbox/confidence 来自识别结果）；更新 page：`status="recognized"`、`recognizer=name`、`job_id`、`error=NULL`、version+1、updated_at；batch.status 置 `ready`（若原为 open/processing）；返回 `{page, job_id, items}`。识别器抛异常：page 置 `failed`、error 为安全短句（`"Recognition failed"`，不写内部异常原文）、version+1；job 记 failed、error 同上、finished_at=now；然后抛 `AppError("RECOGNITION_FAILED","Recognition failed",500)`（事务需先提交失败状态再抛，或把失败状态写在独立事务里——实现者自定，保证状态落库）。
   - `submit_item(conn, item_id, actor_id) -> dict`：单事务：item 不存在 404；`submitted` → 409 `INGEST_ITEM_LOCKED`；`discarded` → 409 `INGEST_ITEM_DISCARDED`；用 `app.schemas.questions.QuestionCreate.model_validate(item["payload"])` 校验（失败 → 422 `INGEST_PAYLOAD_INCOMPLETE`，details `{"fields": [...]}` 仅字段名）；`create_question_in_transaction` 建题（draft，version=1）；同一事务内把 question 置 `pending_review`、version=2、updated_at=now，并插入 `audit_logs` 一条（`target_type="question"`、`target_id=question_id`、`action="submit_review"`、`submitted_by=actor_id`、`reviewed_by=NULL`、`decision="pending"`、`comment=NULL`、`details={"from":"draft","to":"pending_review"}`、`target_version=2`）；更新 item：`status="submitted"`、`question_id`、version+1、updated_at；返回 `{item, question_id, question_status:"pending_review"}`。重复提交 409；内容哈希重复 409 `QUESTION_DUPLICATE`（item 不变）。
4. `app/ingest/handlers.py`：`make_ingest_handlers(settings) -> dict[str, Handler]`：`"ingest.recognize"` handler（同步函数，`ctx.payload_ref` 为 page_id，调用 `recognize_page(ctx.conn, ctx.payload_ref, settings)`，返回 `JobResult(result_ref=f"ingest_page:{ctx.payload_ref}", tokens=0)`；`JobContext`/`JobResult` 从 `app.worker` 导入）。供常驻 worker 复用。
5. `app/api/ingest.py`（`APIRouter(tags=["ingest"])`；写路由需 `Depends(get_current_user)`；读路由公开）：
   - `POST /assets`（Bearer）：raw body 上传；`Content-Type` 白名单 `image/jpeg`、`image/png`、`image/webp`、`application/pdf`（其余 415 `UNSUPPORTED_MEDIA_TYPE`）；query `kind`（`original|crop|export|other`，默认 original）、`filename`（可选，仅记录 basename、截断 200 字符，不参与路径）；空 body → 422 `EMPTY_UPLOAD`；`len(body) > settings.max_upload_bytes` → 413 `PAYLOAD_TOO_LARGE`（先看 `Content-Length` 再读，最终以实际长度为准）；`store.put_bytes` → `create_asset` → 新建 201 / 已存在 200 返回 `AssetOut`。
   - `GET /assets/{asset_id}` → 200 `AssetOut`；404 `ASSET_NOT_FOUND`。
   - `GET /assets/{asset_id}/content` → 200 原始字节（`Response(content=..., media_type=asset.media_type)`）；404 `ASSET_NOT_FOUND`；blob 缺失或哈希不一致 → 500 `ASSET_CORRUPTED`（统一错误格式，不泄露路径）。
   - `GET /figures/{figure_id}` → 200 `FigureOut`（含 `content_url=f"/api/v1/assets/{asset_id}/content"`）；404 `FIGURE_NOT_FOUND`。
   - `POST /ingest/batches`（Bearer）→ 201 `BatchOut`（`created_by=user["id"]`）。
   - `GET /ingest/batches` → 200 `BatchListOut`（query `status`/`subject`/`limit`/`cursor`）。
   - `GET /ingest/batches/{batch_id}` → 200 `BatchDetailOut`；404 `INGEST_BATCH_NOT_FOUND`。
   - `POST /ingest/batches/{batch_id}/pages`（Bearer）→ 201 `PageOut`（body `PageCreate{asset_id, page_no?}`）。
   - `GET /ingest/pages/{page_id}` → 200 `PageOut`；404 `INGEST_PAGE_NOT_FOUND`。
   - `POST /ingest/pages/{page_id}/recognize`（Bearer）→ 200 `RecognizeOut{page, job_id, items}`；body 可省略或 `RecognizeRequest{recognizer?}`（默认 `"mock"`）；错误按 `recognize_page`。
   - `POST /ingest/batches/{batch_id}/items`（Bearer）→ 201 `ItemOut`（手动录入草稿；body `ItemCreate{payload?: {...}}`，默认 `{}`）。
   - `GET /ingest/items/{item_id}` → 200 `ItemOut`；404 `INGEST_ITEM_NOT_FOUND`。
   - `PATCH /ingest/items/{item_id}`（Bearer）→ 200 `ItemOut`（人工校对/打标：body `ItemUpdate`——题目草稿字段全部可选，按 `model_fields_set` 取顶层补丁；`{}` → 400 `EMPTY_UPDATE`；用 `IngestPayload` 严格校验显式字段（`stem` 三子字段齐全等，复用 `schemas.questions` 子模型）；合并写入并置 `edited`）。
   - `POST /ingest/items/{item_id}/submit`（Bearer）→ 200 `ItemSubmitOut`。
6. `app/schemas/ingest.py`：枚举 + 上述模型（`extra="forbid"`）；`IngestPayload` 字段与 `QuestionCreate` 同名同校验（全部可选，供 PATCH 合并；`stem` 用 `schemas.questions.Stem`，`options` 用 `QuestionOption`，`analysis`/`rubric`/`variation`/`ai_info` 复用 questions 子模型；`difficulty` 等复用枚举）；`ItemOut.payload` 为 `dict[str, object]`。
7. `server/tests/test_ingest_api.py`：全部 `tmp_path`（`Q1_DB_PATH`、`Q1_FILES_DIR`）；覆盖：上传（201/重复 200 同一 asset、类型 415、空 422、超限 413、`filename` 路径穿越不落盘为路径、SHA-256 与字节一致、content 读回、坏 blob → 500 `ASSET_CORRUPTED`）、未登录写 401、批次/页面（重复 page_no 409、缺 asset 404、自动编号）、识别（mock 生成 1 条 recognized item、page/job 状态、重复识别 409、未知 recognizer 422）、校对/打标（合并 payload、status edited、version+1、submitted 后 409、非法 payload 422、空 PATCH 400）、手动录入（空 payload 草稿可建，补全后提交）、提交审核（题目 draft→pending_review、审计 submit_review、item submitted；载荷不全 422；重复 409；同内容重复 409）、审核闭环（另一 admin 登录 decide approved → 题目 approved、`GET /questions?status=approved` 可见；提交人自审 403）、并发（同内容并发上传恰一新建；同一 item 并发提交恰一成功）、SQL 注入/畸形 id 404、统一错误格式、`make_ingest_handlers` 的 handler 返回 `JobResult`。

---

## TASK-S1-W2-01-C 教学路径配置 API 与样板配置（Implementer impl-teaching，done）

**允许写的路径**：新建 `server/app/schemas/teaching_paths.py`、`server/app/repositories/teaching_paths.py`、`server/tests/test_teaching_paths.py`、`shared/samples/teaching-paths/physics-senior.json`、`shared/samples/teaching-paths/math-senior.json`；替换 `server/app/api/teaching_paths.py`（占位）。

**规格**

1. 模型（`extra="forbid"`）：`TeachingPathStatus`（draft/active/archived）；`TeachingPathKind`（normal/skip/pending，复用 `app.schemas.knowledge` 的枚举若可用）；`VolumeRule{volume: 非空 ≤100, teaching_path, note?: ≤500}`；`NodeOverride{node_id: 非空 ≤200, teaching_path, note?: ≤500}`；`TeachingPathCreate{name: 1..200, subject, stage(junior|senior|other), description?: ≤2000, volume_rules: list[VolumeRule]=[], node_overrides: list[NodeOverride]=[], is_default: bool=False}`；`TeachingPathUpdate`（同字段全可选，`model_fields_set` 区分；显式 null 仅 `description` 允许）；`TeachingPathOut{id,name,subject,stage,description,volume_rules,node_overrides,is_default,status,version,created_by,created_at,updated_at}`；`TeachingPathListOut{items,next_cursor}`；`ApplyNodeChange{node_id,name,volume,from_path,to_path,changed:bool}`；`ApplyResultOut{id,applied,unchanged,version,nodes:list[ApplyNodeChange]}`。
2. 仓储 `app/repositories/teaching_paths.py`：`create(conn, data, created_by)`（`id="tp_"+uuid4().hex`、version=1、status=draft；`is_default=True` 时同 subject+stage 其他行置 0）；`get`；`list`（subject/stage/status 过滤，id 升序游标，limit 1..200）；`update(conn, id, patch)`（单事务：读行→合并→version+1→updated_at；空 patch 由 API 层 400 `EMPTY_UPDATE`；`is_default=True` 时同 subject+stage 其他行置 0）；`delete(conn, id) -> bool`；`apply(conn, id, actor_id) -> dict`：单事务：读配置（不存在 404 `TEACHING_PATH_NOT_FOUND`）；`SELECT id,name,volume,teaching_path,teaching_path_note FROM knowledge_nodes WHERE subject=? AND stage=? ORDER BY id`；先按 `volume_rules`（volume 字符串精确匹配；规则里后出现的覆盖先出现的）计算目标 path/note；再按 `node_overrides`（node_id 精确匹配，仅作用于本次查询到的节点）覆盖；与当前值相同则 `changed=False` 不写；不同则 `UPDATE knowledge_nodes SET teaching_path=?, teaching_path_note=?, version=version+1, updated_at=? WHERE id=?`；写一条 `audit_logs`（`target_type="other"`、`target_id=id`、`action="apply_teaching_path"`、`submitted_by=actor_id`、`reviewed_by=NULL`、`decision="not_applicable"`、`details={"applied": n, "unchanged": m}`、`target_version=新 version`）；配置行 version+1、updated_at；返回 ApplyResultOut 字段（applied=changed 数、unchanged=未变数、nodes 全部匹配节点）。重复 apply → applied=0、unchanged=n。
3. API（`APIRouter(tags=["teaching-paths"])`）：`POST /teaching-paths`（201，Bearer，created_by=user id）、`GET /teaching-paths`（公开；query subject/stage/status/limit/cursor）、`GET /teaching-paths/{id}`（公开；404 `TEACHING_PATH_NOT_FOUND`）、`PATCH /teaching-paths/{id}`（Bearer；200；空 `{}` → 400 `EMPTY_UPDATE`）、`DELETE /teaching-paths/{id}`（Bearer；204；404）、`POST /teaching-paths/{id}/apply`（Bearer；200 ApplyResultOut）。全部错误统一格式。
4. 样板配置（自建、不含用户素材；UTF-8 JSON）：
   - `shared/samples/teaching-paths/physics-senior.json`：name「高中物理（学校教学路径：跳过必修三）」、subject `physics`、stage `senior`、is_default true；`volume_rules`：`人教版 必修第三册` → `skip`（note 学校教学跳过）、`人教版 选择性必修第一册` → `normal`、`人教版 选择性必修第二册` → `pending`（note 需先补修必修三）；另兼容 D4 测试口径 `必修第三册`→skip、`选择性必修第一册`→normal、`选择性必修第二册`→pending。note 说明：选必一前置只挂真实需要的必修一/必修二力学与初中光学基础，不把必修三设为前置。
   - `shared/samples/teaching-paths/math-senior.json`：name「高中数学（人教 A 版必修第二册 平面向量）」、subject `math`、stage `senior`、is_default true；`volume_rules`：`人教A版必修第二册`→normal、`必修第二册`→normal（note 第六章 平面向量及其应用）。
   - JSON 文件须与 `TeachingPathCreate` 字段一致（可被 `model_validate` 直接接受）。
5. `server/tests/test_teaching_paths.py`：全部 `tmp_path`；覆盖 CRUD、401/404/409/422、分页过滤、is_default 互斥、apply（volume 规则/override/unchanged/version+1/审计/重复 apply 幂等/仅匹配同 subject+stage/不存在节点忽略/并发 apply 只增一次 version）、样板 JSON 可校验、物理样板对含必修三与选必一节点生效且不改其他学科、数学样板生效、SQL 注入/畸形 id、统一错误格式。

---

## TASK-S1-W2-01-D 样板导入模板（JSON 纯文本 + 题目图像）、校验脚本与通用导入器（Implementer impl-import，done）

**允许写的路径**：新建 `shared/import-templates/README.md`、`shared/import-templates/manifest.schema.json`、`shared/import-templates/sample-import/`（自建示例包：manifest.json、sources.jsonl、knowledge_nodes.jsonl、knowledge_edges.jsonl、questions.jsonl、figures.jsonl、figures/*.png 自建小图）、`tools/import_template/validate_import_package.py`、`tools/import_template/import_entities.py`、`tools/import_template/__init__.py`、`server/tests/test_import_package.py`。**不得读取或引用 `corpus/` 内容**（示例一律自编，如「示例：匀变速直线运动位移」短题）。

**规格**

1. 导入包格式（`shared/import-templates/README.md` + `manifest.schema.json`）：一个目录 = `manifest.json` + `entities/{sources,knowledge_nodes,knowledge_edges,questions,audit_logs}.jsonl`（每行一个 JSON 对象，UTF-8，可缺省空文件）+ `figures.jsonl` + 图像文件（`figures/` 下，`figures.jsonl.image_file` 为相对包根路径）。`manifest.json`：`format_version`（`"q1-import-v1"`）、`name`、`subject`、`description?`、`entities`（文件名映射）、`figures?`（`[{figure_id, file, media_type, sha256, size_bytes}]`）。字段定义表：`sources`/`knowledge_nodes`/`knowledge_edges`/`questions`/`audit_logs`/`figures` 必填/可选/枚举/引用关系，口径与 `shared/schemas/*.schema.json` 及 `corpus/entities/*.jsonl` 一致（questions 的 24 字段、sources 的 16 字段等）。
2. `tools/import_template/validate_import_package.py`（标准库；可 `python tools/import_template/validate_import_package.py <包目录>` 运行）：校验 manifest（字段/format_version/entities 文件存在）、每行 JSON 合法且为对象、实体字段集合与类型/枚举/必填（按 shared/schemas 的 required/enum 与 SQL CHECK 口径，手写轻量校验，不依赖 jsonschema）、引用闭合（question.sources→sources.id；question.knowledge_points→knowledge_nodes.id；knowledge_edges 两端→nodes.id；knowledge_nodes.parent_id→nodes.id 或 null；question.stem.figure_refs / original_image_refs→figures.id；audit_logs.target_id→对应实体 id）、`questions.content_hash` 若给出必须等于按 `sha256(json.dumps({subject,question_form,stem,options,answer}, ensure_ascii=False, sort_keys=True, separators=(",",":")))` 重算值、figures 图像文件存在/非空/扩展名与 media_type 匹配/sha256 与 size 与 manifest 一致（若 manifest 给出）；输出 JSON 报告（`ok`、`errors[{file,line,code,message}]`、`counts`），有错误 exit 1，成功 exit 0。不得在错误信息中打印题目原文（只打印文件/行号/字段/代码）。
3. `tools/import_template/import_entities.py`（标准库 + `sqlite3`；`python tools/import_template/import_entities.py --package <包目录> --db <sqlite 路径> --files-dir <资产目录> [--dry-run]`）：先 `app.db.apply_migrations`（`sys.path` 加入 `server/`，或用子进程；不要复制迁移逻辑）；单事务导入：assets（figures 图像字节 → 内容寻址 `sha256/<前2位>/<sha256>`；asset id `ast_<uuid>`；kind=`crop`）→ figures → sources → knowledge_nodes（按 parent 拓扑排序）→ knowledge_edges → questions → audit_logs；`INSERT OR IGNORE` 风格幂等（重复导入不报错、不重复计数；冲突 id 且内容不同则报错退出 1 并回滚）；`--dry-run` 只校验不写库不写文件；输出 JSON 统计 `{imported:{table:count}, skipped:{...}, assets_written:n}`。**同样支持 `--entities-dir <dir> --root <dir>` 模式**（读 `<entities-dir>/*.jsonl`；`figures.jsonl.image_file` 相对 `--root`；用于 Lead 导入真实第一章：`--entities-dir corpus/entities --root corpus`）。
4. `shared/import-templates/sample-import/` 自建示例：约 3 条 sources、4 个 knowledge_nodes（含 1 章 + 3 知识点，volume 用 `人教版 选择性必修第一册` 或自定）、3 条 edges、3 道题（1 选择 + 1 解答 + 1 实验或填空；题干/答案自编短题）、1 张自建 PNG 图（可用标准库 zlib/struct 生成纯色小图，或用极简 1x1 PNG base64；禁止使用任何用户图像）、1 条 figures.jsonl 引用该图、audit_logs 可空；`content_hash` 按口径正确。
5. `server/tests/test_import_package.py`：全部 `tmp_path`；覆盖校验脚本（示例包通过；缺字段/坏枚举/断引用/错哈希/缺图/坏 manifest 各报错且 exit 1）、导入器（示例包导入 tmp SQLite + tmp files_dir 后各表行数、图像落盘哈希一致、重复导入幂等、dry-run 不写、坏包退出 1 回滚）、示例数据经 API 走通入库→审核→发布：用 TestClient 创建 sources/nodes/edges/questions（来自示例实体）→ 注册两个用户（admin/member）→ member 提交、admin 审核 approved → `GET /questions?status=approved` 可查、审计有 submit_review 与 approve 两条。

---

## TASK-S1-W2-01-V 独立复核（Verifier verifier-w2，done）

只读复核 A1/A2/B/C/D 与真实导入结果；独立脚本与全量测试；核对安全边界（密码/token 不落日志、文件哈希、路径穿越、未授权 401、越权 403、自审 403、PATCH status 422、导入器不把用户数据写进仓库）；输出“通过/必须修复项/建议”。不直接改实现。

## TASK-S1-W2-01-E Lead 收尾（done）

`server/tests/test_week2_acceptance.py` 周末全链路验收；真实第一章数据本地导入（`server/data/q1.db` + `server/data/files`）；周报 `docs/plans/WEEK2-REPORT.md`；更新 STATUS/CHANGELOG/START-HERE/AGENTS/README/server/README/shared/README 等；全量 pytest + ruff + check_env + check_links + md_check；不自动 commit/push。

## 执行记录（Lead 收尾，2026-12-28）

- **状态**：W2-01-A1/A2/B/C/D/E/V 全部 done；`verifier-w2` 独立复核 **通过（有建议），无必须修复项**（独立脚本 4 个共 336 项检查 0 失败）。
- **交付**：迁移 `0004_week2_pipeline` 新增 6 表（`assets`、`figures`、`ingest_batches`、`ingest_pages`、`ingest_items`、`teaching_paths`，共 31 表）；新增 24 个 HTTP 操作（`/auth/*` 4、`/assets*` `/figures/{id}` `/ingest/*` 14、`/teaching-paths*` 6；合计 59）；账户/会话（scrypt + Bearer）、把关台写路由 Bearer、三实体 PATCH 收紧 `status`、录入管线（内容寻址 + 可插拔 mock 识别 + 校对/打标 + 提交审核）、教学路径配置与样板、导入模板/校验脚本/通用导入器（`--rehash`）、自建示例包、真实第一章样板本地导入、周末验收 7 条、`WEEK2-REPORT.md`。
- **真实样板导入**：第一章（2026-12-28 00:16）`import_entities.py --entities-dir corpus/entities --root corpus --db server/data/q1.db --files-dir server/data/files --rehash` → assets 5、figures 5、sources 386、knowledge_nodes 71、knowledge_edges 70、questions 157、audit_logs 157、rehashed 157；第二次全部 skipped。随后（2026-12-28 00:50 左右，用户“导入新增部分并推送”）导入第二章新增部分：`--dry-run --rehash` → ok、rehashed 264；实际 → imported sources 259 / knowledge_nodes 70 / knowledge_edges 69 / questions 107 / audit_logs 107、skipped assets 5 / figures 5 / sources 386 / nodes 71 / edges 70 / questions 157 / audit_logs 157、assets_written 0、rehashed 107；二次运行全部 skipped（645/141/139/264/264、rehashed 0）。本地库两章合计：questions 264 全 approved（choice 195 / experiment 19 / fill_blank 2 / solution 48）、knowledge_nodes 141 全 normal、knowledge_edges 139 全 contains、sources 645、audit_logs 264、figures 5、assets 5；FK/integrity OK、无重复 hash、blob 校验通过；仅本地、gitignore。`server/data/q1.db` 与 `corpus/` 均不入库；`corpus/` 只读未改动。
- **验证**：`pytest server/tests -q` → **2813 passed**（Lead 291.36s；`verifier-w2` 302.32s）；`ruff check` / `format --check` 通过（62 files；`tools/import_template` 3 files 用 `--config server/pyproject.toml` 通过）；`tools/check_env.py` 通过 12 / 警告 1（未提交改动）/ 失败 0；`check_links.py` 967 links / 75 files；`.cache/md_check.py` 0 issues；`verifier-w2` 独立 336 项 0 失败；安全扫描无真实密钥/用户数据/本机绝对路径进入公开改动（`shared/import-templates/README.md` 的 `D:\归档\资料` 已改为“仓库外本地资料根目录（见 AGENTS.md）”）。
- **未决/登记**：见 `WEEK2-REPORT.md` 第 5 节与 `STATUS.md` 第 4 节“第二周收口（2026-12-28）”。第二周改动已按用户 2026-12-28 指示提交推送 `origin main`（`0854808`；推送记录见 STATUS 交接日志）。
- **下一步**：第三周（2027-01-08～01-13）：备份/恢复演练、P1 评测脚本/黄金样例骨架、契约测试补齐（静态 OpenAPI 9 组路由 + 统一 422；`manifest.schema.json` 纳入）、S1 验收演练与报告、S2 准备清单、遗留加固。
