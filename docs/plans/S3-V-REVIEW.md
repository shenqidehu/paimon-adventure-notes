# S3-V 独立复核报告（整卡：S3-A/B/C/D/F 收口 · 2027-01-01）

- 日期：2027-01-01
- 复核者：Verifier 子代理 s3-verifier（**只读**；除本报告外未写任何文件）
- 复核对象：`HEAD 5558d36` + 本轮未提交 S3 收口改动（复核开始 `git status --short` 48 项：35 修改 + 13 未跟踪；复核结束时 Lead 收尾文档同步后为 63 项）；另有本地候选产物 `dist/`（gitignored）与 `docs/design/ui-p12/` 效果图
- 复核方式：只读审阅 + 独立复跑。未 commit/push；未构建 release；未重装依赖；未联网；未读写 `server/data/`；解压/冒烟只在 `.cache/verify-preview*/` 副本上进行；日志在 `.tools/verify-*.log`（均 gitignored）
- 注：本报告正文中出现的双下划线大写占位符字样，只是「Lead 收尾时待回填占位符的名称」（见 S13），**不是需要被替换的占位符**；回填只应作用于 `S3-ACCEPTANCE-REPORT.md` / `STATUS.md` / `TASK-S3-01.md`
- 快照说明：复核期间 Lead 在 15:09–15:16 多次重建候选包并回填文档。本报告**最终快照取 15:16–15:19**：`dist/` zip **25,116,355 B / SHA-256 `a12026a0…`**、APK **14,078,780 B / `c02cfb1b…`**、`RELEASE-NOTES` 占位符 0、`TASK-S3-01.md` 第 3 行状态 **done**
- **回填注（Lead，2027-01-01 15:26，复核之后追加）**：下文（§0、§3.5、§6）提到的 `S3-ACCEPTANCE-REPORT.md` / `STATUS.md` / `TASK-S3-01.md` / `START-HERE.md` 占位符已**全部回填**（S13 关闭）；`ui-p12/README.md` 的 OpenAPI 数字已改 107/156 并注明出图快照（S9 关闭）；`RELEASE-NOTES` 已去掉「解压 zip / 64,847,587 B」口径（S10 关闭）。最终 zip `a12026a0…`（25,116,355 B）与 APK `c02cfb1b…` 未变（回填只改 docs，未动候选物）。本报告正文保留复核时点原文，不追改。

## 0. 结论：**通过**（无「必须修复」项）

服务端（可见性 / 五列表 `total` / 备份 counts 33 表 / 受控 AI 执行与用量 / 批阅不写回内联）、客户端（q1-core `ai.rs` 与 api 增量、q1-app M-04～M-09、desktop D-01/D-04～D-08）、P1/P2 效果图、自建演示数据、候选包（SHA-256 / zip 结构 / 数据边界 / 便携包冒烟 / APK / exe）、契约与文档全部核对通过；独立复跑与 Lead 结果一致：`pytest` **3347 passed**、`cargo test --workspace` **254 passed**、clippy / fmt / ruff / `gen_openapi.py --check` / `check_links` / `md_check` / `check_env` 全过；`SHA256SUMS` 6/6 重算一致；便携包冒烟通过；APK 11 条目无 dex、v2+v3 验签通过。

**待回填（不是代码缺陷，属 Lead 收尾回填项）**：截至快照，`docs/plans/S3-ACCEPTANCE-REPORT.md` 仍有 `__DOC_CHECK_LINE__` / `__REVIEW_LINE__` / `__REVIEW_SECTION__` / `__REVIEW_SHORT__` 4 个占位符；`docs/plans/STATUS.md` 有 4 处 `__REVIEW_SHORT__`；`docs/plans/TASK-S3-01.md` 的 S3-01-V 标题有 1 处 `__REVIEW_SHORT__`。均可由本报告 §0/§1/§8 的文本回填；回填后建议再跑一次 `check_links.py` / `md_check.py`。

**必须修复项：无。**

## 1. 必须修复项

无（M1… 无条目）。

## 2. 建议项

| 编号 | 位置（文件:行） | 问题 | 建议 |
| --- | --- | --- | --- |
| S1 | `server/app/api/s3_d.py:1119-1140`；`server/app/repositories/s3_d.py::update_new_question_type` | 新题型 `PATCH` 未按所有者收紧：任何已登录用户可改他人 `draft`/`rejected` 新题型（`_uid(user)` 只进审计，不做归属判定）。与 `s3_content` 既有草稿口径一致，且 `RELEASE-NOTES` §5.7 / 验收报告 §10.7 已如实披露，故不列必须修复 | 收紧为「创建者或 admin 可改，否则 404（与详情一致，不泄露存在性）」；补测试：匿名 401 / 其他成员 404 / 创建者与 admin 200；同步 OpenAPI 描述与已知限制 |
| S2 | `server/app/schemas/s3_ai.py::ChatRequest`；`server/app/s3_ai/executor.py:476-477` | `/ai/chat` 请求级 `max_tokens` 可到 200000、`temperature` 0..2 覆盖路由参数 → 成员可用管理员 Key 放大输出成本；`ai_providers.concurrency`（1..64）字段未被执行器使用；无按账号限流/并发上限；同步路由在 `timeout_s`（≤600s）× 最多 3 次尝试下可长时间占用线程池 | `max_tokens` 以路由参数为上限（或不接受请求级覆盖）；把 `concurrency` 生效或删字段；加账号级速率/并发上限与 429；在 `RELEASE-NOTES` 写明 |
| S3 | `server/app/s3_ai/executor.py:202-213`（`_egress_allowed`） | `egress_allowlist` 为空 `[]` 表示放行任意主机（含回环 / RFC1918 / 链路本地），管理员可配任意 `base_url` 且成员可触发；默认不设防 | 空 allowlist 默认拒绝（至少默认禁 http 与私网/链路本地，显式放行才可）；补默认拒绝的测试 |
| S4 | `server/app/s3_ai/executor.py:285-323` | `timeout_s` 是 socket 级超时：`response.read(4 MiB+1)` 对慢速滴流上游，每次 recv 各自计时，整体可远超 `timeout_s`；测试未覆盖：3xx 不跟随、超 4 MiB 响应、慢滴流 | 对整体读取加 deadline（或分块 + 总时长上限）；补三条测试：3xx → 502 且不带 `Authorization` 到新主机、超 4 MiB → 502 `AI_PROVIDER_BAD_RESPONSE`、慢滴流在总时限内 504 |
| S5 | `server/app/backup.py:215-231`（`_counts_match_manifest`） | 对所有非核心 9 表键缺失一律放行：新备份若被删去非核心键（如 `notes` / `new_question_types`）仍通过校验（`db.sha256` 可同步改写，manifest 无签名） | 用 manifest 格式版本或 `db.schema_migrations` 判定「旧备份」，仅旧版本允许缺后加表键；新备份缺任一已存在表键即不一致；补测试 |
| S6 | `clients/crates/q1-core/src/ai.rs:191-217` | reqwest 默认跟随重定向（本地自填接口，风险低）；`response.text()` 无响应体大小上限 | `redirect(Policy::none())` 或限同源；响应体设上限（如 4 MiB）并补测试 |
| S7 | `clients/crates/q1-app/src/state.rs:1042-1060`；`desktop/src/ui/state.rs:2606-2624` | `AiReply`/`AiError` 不校验 `busy`/配置态：清空 AI 配置后，在途请求的迟到回复/错误仍会写入 `last_reply`/`last_error`（q1-app `configured=false` 但 `last_reply` 可能非空） | AI 事件带请求序号，只接受当前未清空/`busy` 的请求；`clear_ai_config` 后丢弃迟到事件 |
| S8 | `desktop/src/main.rs` `--help` 文本 | 帮助写「(无参数) 打开控制中心窗口（当前为开发占位窗口…）」，与 D-01～D-08 生产 UI 实际不符 | 改为当前描述（控制中心 + 真实/离线演示分流） |
| S9 | `docs/design/ui-p12/README.md:8` | 写「105 paths / 154 operations（只读未改）」，现为 107 / 156 | 同步为 107/156 或注明「生成时快照」 |
| S10 | `docs/releases/RELEASE-NOTES-v0.1-preview.md` §1、§4 | §1 表 zip 行列「见 SHA256SUMS」（可接受，包内说明无法自指 zip 的 SHA；建议同时写 zip 大小与 SHA 在 docs 版）；§4 写「解压 zip（631 entries / 64,847,587 B）」取自 `unzip -l` total，`zipfile` 统计未压缩和 = **64,847,948 B**（差 361 B） | 统一口径：写「压缩包未压缩总大小（`unzip -l` total）」或换成 `zipfile` 值；docs 版表补 zip 大小 + SHA |
| S11 | `desktop/src/ui/remote.rs:1215-1315`（`fetch_all`） | 各 `if let Ok` 静默忽略失败：部分接口失败时页面显示不完整数据且无提示（延续上轮建议） | 汇总失败项到状态行/toast（「N 项未加载」） |
| S12 | `desktop/src/ui/remote.rs:1164-1189`（`guess_image_media_type`） | 扩展名优先于魔数：`x.png` 即使内容不是 PNG 也按 `image/png` 上传（服务端为权威边界，仍会校验/拒绝）；仅预检，非安全边界 | 魔数优先，或扩展名与魔数不一致时拒绝并提示 |
| S13 | `docs/plans/S3-ACCEPTANCE-REPORT.md`、`docs/plans/STATUS.md`、`docs/plans/TASK-S3-01.md` | 仍有 `__REVIEW_*__`（及 `__DOC_CHECK_LINE__`）占位符待回填（见 §0） | 用本报告结论回填后复跑 `check_links.py` / `md_check.py` |

## 3. 复核明细表

### 3.1 服务端正确性与安全

| 复核点 | 结果 | 证据 / 说明 |
| --- | --- | --- |
| 新题型可见性：`NQT_PUBLIC_STATUSES` = `approved` + `approved_with_changes` | 通过 | `server/app/repositories/s3_d.py:1976`；`NQT_PUBLIC_STATUSES: tuple[str, ...] = ("approved", "approved_with_changes")` |
| 匿名 / 其他 member / 创建者 / admin × 各状态（列表 + 过滤 + total） | 通过 | `server/app/api/s3_d.py:206-226`（`_nqt_scope`/`_nqt_visible`）、`1023-1068`（列表）；`server/app/repositories/s3_d.py:2073-2130`（`include_all`/`viewer_id` 过滤进 SQL）；测试 `server/tests/test_s3_d_api.py:2741-2846` 覆盖：匿名与伪造 Bearer（`Bearer forged-token`）→ 只见公开状态、`status=draft` 得空、详情 404；创建者见本人草稿（含 pending_review/rejected/archived）；其他 member 两条草稿都不可见；admin 全状态；`approved`/`approved_with_changes` 匿名可见且可按状态过滤命中 |
| 详情 404 不泄露存在性 | 通过 | `server/app/api/s3_d.py:1076-1088`：`row is None or not _nqt_visible(...)` → 统一 `404 NEW_QUESTION_TYPE_NOT_FOUND`；测试对匿名/伪造/其他 member 均断言 404 同码 |
| 可选认证：无效/伪造/过期 Bearer 按匿名处理（不 401、不回显令牌） | 通过 | `server/app/deps.py:87-100`（`get_optional_user`）；`deps.py:78-85` 原 `get_current_user` 不变；测试含伪造 Bearer → 200 且仅公开状态 |
| `PATCH /new-question-types/{id}` 未按所有者收紧 | **建议 S1**（不阻断） | `server/app/api/s3_d.py:1119-1140` 只查存在性 → `repo.update_new_question_type(db, nqt_id, patch, _uid(user))`；与 `s3_content` 既有口径一致，`RELEASE-NOTES` §5.7、验收报告 §10.7 披露 |
| 五个列表 `total` 为全量 `SELECT COUNT(*)`、与 cursor/limit/过滤/可见性一致 | 通过 | `server/app/repositories/s3_d.py`：`list_echo_items`（311-327）、`list_practice_sessions`（718-733）、`list_grading_sessions`（1065-1080）、`list_selection_sheets`（1625-1640）、`list_new_question_types`（2087-2130）均先按同一 `filters`/`params` 求 `COUNT(*)`，之后才追加 `id > cursor` 与 `LIMIT`；`schemas/s3_d.py` 五个 `*ListOut` 增 `total: int = Field(ge=0)`；`api/s3_d.py` 透传 |
| `test_list_total_is_full_count_not_page_size` 真实性 | 通过（真实验证） | `server/tests/test_s3_d_api.py:2849+`：`limit=1` 时 `items` 长 1、`total=3`；按 `cursor` 翻到尾页 `items=[]` 仍 `total=3`；`status` 过滤后 `total=2`；无匹配 `total=0`；另一用户 `total=0`；随后覆盖 practice / grading / selection-sheets / new-question-types（含可见性） |
| 备份 counts 33 表 | 通过 | `server/app/backup.py:62-101`：`COUNT_TABLES` 11 → 33（+notes/note_versions、AI 骨架 8 表 + memory_confirmations/ai_baseline_overrides、print_jobs、echo_items/echo_events、practice_sessions/practice_answers、grading_sessions/grading_points、selection_sheets/selection_sheet_items、new_question_types）；`_collect_counts` 只统计存在的表（`backup.py:201-212`）；`_BASE_COUNT_TABLES` 9 核心表（100-112） |
| 旧备份兼容逻辑（`_counts_match_manifest`） | 通过（附建议 S5） | `backup.py:215-231`：核心 9 表缺失 → False；非核心键缺失 → 跳过；任一已存在键计数不符 → False；`_validate_manifest` 拒绝未知表名/非负整数以外的 counts（`backup.py:538-549` 左右）；测试 `test_backup_restore.py::test_verify_accepts_legacy_counts_without_post_s1_tables`（旧 counts 缺后加表键仍通过；缺 `users` 拒绝；新表键计数不符拒绝）；`test_s3_ops_backups.py` 同步 |
| `ai/chat` 仅管理员配置的路由 / provider，无默认 provider / 地址 | 通过 | `ChatRequest` 只有 `task`/`messages`/`temperature`/`max_tokens`（`schemas/s3_ai.py` 868-893），无 provider/model 入参；`executor.py:141-173` 按 `task` 查 `ai_model_routes`，无路由/停用 → 409 `AI_ROUTE_NOT_CONFIGURED`，provider 不存在/停用 → 409；`api/s3_ai.py:260-278`；测试 `test_s3_ai_chat.py:329-433`（无路由/停用/缺密钥/allowlist 拒绝）与 568-636（按任务路由、provider 隔离） |
| API Key 只在 `Authorization` 头；不写日志/审计/用量/错误 | 通过 | `executor.py:273-278`（`Authorization: Bearer {api_key}` 仅此处）；`_record_usage`（329-391）只写 id/account/task/provider/model/tokens/latency/status/error_code；失败审计只写 `task/model/error_code/usage_log_id/latency_ms/http_status`；模块无 logging/print；测试 `test_s3_ai_chat.py:435-533`（成功路径：db 表 dump 不含 Key/提示原文/回复原文、caplog DEBUG 级不含 Key/提示原文）、536-566（内联加密 Key 不回显/不入库）、642-715（上游 body 不进响应/审计/用量） |
| 出网 allowlist | 通过（附建议 S3/S4） | `executor.py:191-213`：精确主机或 `*.domain`（不含裸域）；非空列表必须匹配；值坏保守拒绝；空列表 = 允许（S3）；测试 382-391（不匹配 → 409 `AI_EGRESS_BLOCKED` 且不写请求） |
| 不跟重定向 | 通过（未单测，建议 S4） | `executor.py:99-104` `_NoRedirect`（`redirect_request` 返回 None → 3xx 走 `HTTPError` → 502）；`_build_opener`（106-113）默认 `ProxyHandler({})` 禁环境代理，仅用 provider 配置 proxy |
| 超时 / 错误映射 | 通过 | `executor.py:287-326, 394-529`：`HTTPError` → 502 `AI_PROVIDER_HTTP_ERROR`（`details={"status"}`）；超时 → 504 `AI_PROVIDER_TIMEOUT`；URLError/HTTPException/OSError → 503 `AI_PROVIDER_UNREACHABLE`；坏 JSON/缺 `choices[0].message.content` → 502 `AI_PROVIDER_BAD_RESPONSE`；测试 642-715（500/400→502、坏 JSON/空 choices/非字符串 content→502、超时→504 且 elapsed<4s） |
| 重试边界 | 通过 | 仅 429 / 5xx / 超时 / 连接类错误重试，最多 `1 + min(max_retries, 2)` 次（`executor.py:476-477`、296-318）；4xx（不含 429）不重试；测试 717-764（503→429→200：3 次请求成功、只记 1 行 ok 用量、无审计；3×500 → 502、只 1 行 error 用量 + 1 条审计；400 不重试） |
| 用量与失败审计（复用 `ai_provider_config` 是否合理） | 通过（合理） | `audit_logs.target_type` CHECK 本就允许 `ai_provider_config`（`migrations/0002_business_core.up.sql:260`、`0010_review_new_question_type.up.sql:23`、`shared/schemas/audit_log.schema.json:32`）；本轮未新增枚举/迁移（0001–0010 不变），复用可接受；成功调用只记用量不记审计已披露（验收 §10.8） |
| `/admin/ai/usage` 仅 admin、分页与 summary | 通过 | `api/s3_ai.py:297-340`（`AdminDep`、`limit` 1..200、`cursor`、`task/status/provider_id` 过滤）；`executor.py:551-611`（`total = summary["requests"]`，`COUNT`/`SUM` 与分页无关，`next_cursor` 取末项 id）；测试 `test_s3_ai_chat.py:766-880`（匿名 401 / member 403 / admin 200；total 4、summary `{requests:4, ok:2, error:2, degraded:0, tokens_in:30, tokens_out:12}`；limit=1 逐页取完不重不漏；过滤 status/task/provider；422 for bogus/limit 0/201；响应文本不含 Key/提示/回复/上游 body）、883-916（member 16 个 admin 写/读接口全 403、匿名 401、库内 0 行、mock 0 请求） |
| member 调 `/ai/chat` 是否合规 | **合规** | 需求 `requirements-v1.5.md` FR-30 只限「仅实例管理员可改」；`design-proposal-v0.5.md`（§12.6/§13）与 `overview.md` 3.6：「无账号/未连接用本地 API；已连接可选本地或所连服务端 AI 配置」→ 登录的 member 也可使用管理员配置的服务端 AI 路由；实现 `/ai/chat` = Bearer（member/admin 均可），配置/用量接口 = admin；客户端当前未接服务端 `/ai/chat`（走本地自填，验收 §10.13 已披露），后续接入即可 |
| 执行器阻塞 / DoS 风险 | 部分通过（建议 S2/S4） | 响应体上限 4 MiB（`executor.py:48, 286, 319-322`）；同步 `def` 路由由线程池承载（不阻塞事件循环），但无并发/速率限制、请求级 `max_tokens` 可到 200000（S2）、整体读取无 deadline（S4） |
| 批阅「不写回 `questions.rubric` 内联」取舍 | 通过（与设计一致） | 批阅结果落 `grading_sessions` + `grading_points`（快照 rubric 采分点）+ `summary`，按账号隔离；总库 rubric 的修改走把关台/内容规则。个人批阅数据不覆盖总库评分标准是正确边界；`POST/PATCH /rubrics` 审核后不回写内联列为后置/建议（验收 §10.6）合理 |
| 迁移 0001–0010 与契约计数 | 通过 | 无新增 0011；OpenAPI 独立解析：**107 paths / 156 ops / 141 个 422 / 20 tags**（含 `/api/v1/ai/chat`、`/api/v1/admin/ai/usage`）；`test_week3_contracts.py` 常量 156/107/141、`EXPECTED_GROUP_COUNTS["ai"]=36`（其余组不变） |

### 3.2 客户端（Rust）

| 复核点 | 结果 | 证据 / 说明 |
| --- | --- | --- |
| `q1-core/src/ai.rs` 密钥脱敏（Debug / 错误 message / 测试） | 通过 | `clients/crates/q1-core/src/ai.rs:98-114`（`Debug` 只显示 `<empty>`/`***`）；`246-275` `http_error`：上游 `error.message` 含完整 Key 或前后 8 字符片段 → 整段丢弃，仅留状态码 + 「含敏感内容，已隐藏」；否则截 200 字；测试 `410-440`（Debug 脱敏）、`491-511`（401 回显 Key 被丢弃，message ≤201 字且含 401） |
| `chat_completions_url` 规则 | 通过 | `ai.rs:225-240`：以 `/chat/completions` 结尾原样；无路径/仅 `/` → `/v1/chat/completions`；有路径 → `/chat/completions`；测试 `383-408`（含 `https://host`、`/v1`、`http://127.0.0.1:11434/v1/`、带网关前缀、已含 `/v1/chat/completions`） |
| `patch_raw` / `post_raw_bytes` 带 Bearer 与 Content-Type | 通过 | `q1-core/src/api.rs:848-873`：`patch_raw` → `patch_json`（带 Bearer）；`post_raw_bytes` 设 `Content-Type: content_type` + body 并 `authorize(request)` → `finish_json`；`q1-core/tests/api_client.rs` 新增 116 行覆盖方法/路径/Bearer/Content-Type/字节体/422 解析；`notes_*` 语义（创建/PATCH/DELETE 204；`path_for_id` 编码 + 拒绝空/`.`/`..`，`api.rs:1270-1297` 测试） |
| q1-app remote 协议新增命令/事件 | 通过 | `clients/crates/q1-app/src/remote.rs:25-224`：命令 +16（笔记改/删、回响推进、练习 create/load/submit/finish、批阅 create/load/judge/update/finalize/writeback、`ConfigureAi`/`AskAi`）；事件 +8 组（练习/批阅/AI 回复/AI 失败等）；worker 逐一实现（`1013-1380`），无 client 时回带「尚未连接服务端」的安全错误，不换 handle |
| 练习 / 批阅流程 | 通过 | 练习：`state.rs:1680-1830`（`practice_start` warmup 5、`practice_submit_current` 去重、`practice_finish` `echo_wrong=false`）→ worker `PracticeCreate/Load/Submit/Finish`（`remote.rs:1131-1219`）；批阅：`state.rs:1363-1660`（`start_real_grading`→`begin_grading_create` 文本录入自编答卷；`judge_grading_point` 先乐观更新后以服务端回包覆盖；`send_grading_finalize`/`writeback`）→ worker `GradingCreate/Judge/Update/Finalize/Writeback`（`remote.rs:1220-1379`）；事件只在已连接时接受（`state.rs:844-1041` 各分支 `if !self.remote.is_connected() { return; }`），解析失败不 panic（`parse_*` 返回 Option/默认值） |
| AI 独立线程与错误脱敏（不显示上游 message 原文） | 通过 | `remote.rs:1418-1445` `ai_worker` 独立线程，阻塞 `AiConfig::chat` 不阻塞服务端线程；`ai_error_text`（`1401-1416`）对 `ClientError::Api` 只输出 `AI 接口返回 HTTP {status}（{code}）`；UI 侧 `AiError` 再 `scrub_secret`（`state.rs:1052-1060`）；测试 `remote.rs:1760-1772`、`ai.rs:269-282` |
| 未配置 / 离线降级 | 通过 | 未配置：`state.rs:2021-2050`（`send_paimon`：未配置时未连接→引导配置；已连接→演示回答）；离线已配置：AI 线程随 handle 存活、`spawn_worker` 重放配置（`state.rs:1091-1105, 1900-1945`）；`AiReply`/`AiError` 与连接无关（`state.rs:1042-1060` 注释与实现）；`AiState` 默认无 provider/Key/地址（`ai.rs:47-66`，测试 211-220） |
| `apply_remote_data` 空 nodes 修复 | 通过 | `state.rs:1066-1090`：`nodes.is_empty()` → `remote_nodes.clear()` + 回演示星图/恢复默认选中 |
| `add_remote_echo` UI 调用点 | 通过 | `state.rs:1268-1278`（`AddEcho` 命令）；`state.rs:1636-1660`（M-06「存入回响」：已定稿 → `GradingWriteback`，未定稿 → `add_remote_echo` 手动加入）；worker `remote.rs:1063-1081` |
| 密钥只存内存、不写盘/日志；`AiState` Debug 脱敏 | 通过 | `AiState` 无 serde 持久化；`#q1-app/src/ai.rs:68-91` Debug 脱敏；`grep` 未见 `api_key` 被写入 store/log；`Q1_AI_KEY`（`lib.rs:270-284`）仅验收用环境变量读入内存，不打印；`scrub_secret` 入 UI 前二次擦除；`RemoteState` Debug 脱敏（`remote.rs:280-291`，`password: "<redacted>"`） |
| desktop D-01 真实面板（仅 admin 备份，403 显示无权限） | 通过 | `desktop/src/ui/state.rs:2568-2745`（`Data` 事件 `apply_remote_data` → `sync_real_selection`）；`remote.rs:1215-1315` `fetch_all`：`pending`（`include_meta=true`，分页累计 + 6 类分布）、`jobs`（总数/失败数）、`/backups`（403/FORBIDDEN → `backups_forbidden=true`，不当作报错）、health/capabilities；`pages/d01.rs:678-1290` 按 `backups_forbidden` 显示「非 admin：403 FORBIDDEN」与置灰 |
| D-04 问派蒙 `AiForm` 脱敏与云端确认 | 通过 | `state.rs:481-600`：私有 `api_key`、`Debug` 脱敏（508-524）、`needs_cloud_ack`（543-553：仅 `localhost`/`127.*`/`::1`/`0.0.0.0`/`10.*`/`192.168.*`/`172.16-31.*` 算本地，其余需确认；地址变化清 ack）、`save` 校验失败保持旧配置；`send_paimon`（1197-1236）与 `retry_ai` 都先查 `needs_cloud_ack` → `confirm_cloud=true`，`confirm_ai_cloud_send`（1689-1700）后才 `dispatch_ai`（1733-1783）；`pages/d03.rs:1495` Key 输入 `password(true)`；`remote.rs:1098-1107` 错误只显示状态码 + 错误码（测试 `state.rs:4127` 附近断言 `invalid_api_key` 不含密钥片段）；后台 `q1-ai` 线程（`remote.rs:1441-1458`） |
| D-05 上传 / 识别 / 建页链路与预检 | 通过 | `state.rs:2208-2272`：路径空 / 读失败 / 空文件（422）/ >20 MiB（413）/ 类型白名单（415）本地预检；`remote.rs:1795-1878`：`POST /assets`（raw body，201/200）→ `POST /ingest/batches/{id}/pages` → `POST /ingest/pages/{id}/recognize`，失败按步骤提示（`step_error`），成功 `IngestUploaded` 后切批次并读详情；`select_batch` 清旧详情（`state.rs:2003-2020`），`IngestDetail` 事件核对批次 id（`state.rs:2645-2678`） |
| D-06 PATCH body 仅改 `stem.text`/`answer`，不覆盖其它子字段 | 通过 | `state.rs:2110-2206`：body = `{"stem": {"text": stem_text, "latex": <原样带回>, "figure_refs": <原样带回>}, "answer": answer}`；服务端 `IngestPayload.stem: Stem` 要求三子字段齐全（`schemas/ingest.py:232-258`），三字段即全部子字段，不会丢其它子字段；服务端对显式顶层字段合并（`api/ingest.py:436-460`）；`remote.rs:1761-1793` `PATCH /ingest/items/{id}` 成功后回读 `GET /ingest/batches/{batch_id}`；锁态/丢弃态本地拦截 + 服务端 409；422/409 经 `Error` 事件 toast 并保留输入（测试 `state.rs:4447-4490`） |
| D-07 权限 / 自审 / 状态机 / 迟到详情 | 通过 | `state.rs:1836-1863` `real_can_decide`（`is_ready` + role admin + 非 busy + 选中行 `pending_review`）与 `real_decide_reason`（非 admin / 非 pending_review / busy 的中文原因）；`pages/d07.rs:998-999` 用同一判定；`confirm_decision`（`state.rs:1424-1480`）真实路径走 `DecideReview`（`remote.rs:1495-1535`：校验 `valid_review_target`（6 类白名单）+ `safe_id` + decision 三值，`POST /reviews/{type}/{id}/decide`，成功后重拉全量），`Error` 事件复位 `review_busy`（`state.rs:2597-2610`，409/403 只 toast 不断连）；自审/非法流转由服务端 403/409 兜底；迟到详情：`handle_remote_event` 的 `ReviewDetail`（`state.rs:2601-2619`）只接受 key 等于当前选中对象的详情，否则丢弃；`ArchiveReview`（`remote.rs:1536-1560`）同校验；`archive_real_review`（`state.rs:1913-1953`）仅 admin + 已通过类 + 非 busy（真实待审面板无常驻入口，按钮恒置灰，已披露） |
| D-08 判点用 `point_id`、`active_batch` 保持 | 通过 | `state.rs:2364-2406` `judge_real_point(point_id, kind)`：body 按 `points[].id` 定位，`hit`=满分 / `miss`=0 / 其它=`pending`，本地校验 status=draft、has_rubric、点存在；`pages/d08.rs:1269/1283/1297` 传 `pt.id`；`remote.rs:1674-1706` `grading_judge_point(&session_id, &point_id, ...)` 后回读会话；`finalize`/`writeback` 预检 + 服务端 409 兜底（`state.rs:2408-2468`）；`sync_real_selection`（`state.rs:2470-2556`）优先保留 `active_batch_id` 对应批次并仅在详情不属于它时重载 |
| 未连接命令安全 | 通过 | 各业务方法先检 `remote.is_ready()`/`is_connected()` 或 `remote_handle` 存在；worker 无 client 时回错误不入库；`disconnect_remote` 立即复位并丢弃旧 handle（`state.rs:2850-2857`）；`connect_remote` 换新 handle + 清旧视图（`2819-2848`） |
| 新事件解析失败不 panic | 通过 | `remote.rs` 非测试区（1-1930 行）无 `unwrap()/expect()/panic!/[0]`（404 处 `octets[0]` 仅在 `octets.len()==4` 判定内）；`parse_*`/`items_of`/`str_at` 均容错返回 Option/默认值；cargo 单测覆盖 `parse_node`/`parse_pending`/`build_star_map`/空节点等 |
| UI 审批 gate（P1/P2 未写生产 UI；P0 页面内深化不算违规） | 通过 | `docs/design/ui-p12/` 仅静态 HTML/PNG/README/_build；客户端本轮改动（`q1-app`：`ai.rs`/`paimon.rs`/`remote.rs`/`state.rs`/`pages/*`；`desktop`：`ui/state.rs`/`remote.rs`/`pages/*`）为 P0 页面（M-01～M-09、D-01～D-08）内的真实 API 接线与已批准 P0 深化；未新增 M-10+ / D-09+ 生产页面；`q1-app/src/pages/mod.rs` 仅加 `paimon`（M-04 已获批 P0）；符合 2026-12-31 P0 批准与 P1/P2 审批 gate |
| 真实密钥 / 口令 / 个人信息是否入代码、测试、日志、文档 | 未发现 | `sk-` 扫描（clients/desktop/server/shared/tools/docs/android/website）：仅 crypto 前缀表（`server/app/s3_ai/crypto.py:39`）、测试假值（`server/tests/test_contracts.py:596` `sk-REPLACE_ME`、`test_s3_ai_config.py:355` `sk-ant-test-…`）、文档占位、**无真实 Key**；测试 Key 均 `sk-test-*`/`test-key-*`；演示口令公开（仅演示库 scrypt 哈希）；演示库 marker 扫描（`corpus/`、`server/data`、`人教版`、`高考真题`、`身份证`、`sk-`、`password=` 等）0 命中 |

### 3.3 P1 / P2 效果图（`docs/design/ui-p12/`）

| 复核点 | 结果 | 证据 / 说明 |
| --- | --- | --- |
| 30 张 PNG 与 30 个单页 HTML 是否齐全 | 通过 | 目录 64 项：PNG 30、HTML 31（30 页 + `index.html`）、README.md、`assets/`（design-system.css、p12.css）、`_build/`（10 项）；PNG 尺寸：手机 16 张 780×1688、电脑 14 张 2880×1800；`_build/report.json` 30 页与 PNG/HTML 一一对应，无缺、无孤儿（`html without png` / `png without html` 均为空） |
| 单页 HTML 无 `<script>`、无外链 | 通过 | `grep -l "<script" *.html` 0 命中；`grep -lE "https?://" *.html` 0 命中；`src=`/`href=` 仅同目录 PNG/HTML 与页内锚点（`#m-main` 等）；自包含内联 CSS |
| 演示数据自编、声明段完整 | 通过 | README 顶部声明段（项目名/发布者/MIT/「与原神、米哈游及其关联公司无关」/不使用官方素材/示例题目、人名、账号、哈希、分数等全部自编虚构）；抽查图内人名带「虚构」、来源为「自编教材/自编示例」；README 19 页索引与偏差/概念扩展口径齐全 |
| `_build/report.json` 30/30 无溢出 | 通过 | 30 页 `check.overflow == []` 且 `check.clipped == []`；`docScrollW/H == vw/vh`、`bodyScrollW/H == vw/vh`；12 个 desktop 页 `check.grids` 非空，是 grid 布局测量记录（高度/子项），非溢出/裁剪 |
| 抽查读图质量 | 通过（抽查 3 张） | `mobile-m14.png`（回响四阶链：四阶进度链、候选卡、校验未过不可勾选、底部按钮，清晰无截断）、`desktop-d17.png`（卷轴工坊四阶矩阵：3 错题 × 4 阶格、校验 chip、已选格统计、顶/底栏，完整）、`desktop-d09.png`（出处簿三栏：列表/详情/出处签、locator 六子字段、打码示例，完整）；风格与 P0 一致（深蓝星空 + 金色强调） |
| README 的 OpenAPI 计数 | 滞后（建议 S9） | `README.md:8` 写「105 paths / 154 operations」，现 107/156（生成时快照） |
| 未写生产 UI / 状态 review | 通过 | README 状态 `review · 待用户审批（2027-01-01）`，明确「未获用户明确批准前，不写任何生产 UI 代码」；`git status` 无 P1/P2 生产页面文件 |

### 3.4 候选包（`dist/` 最终快照 15:16–15:19）

| 复核点 | 结果 | 证据 / 说明 |
| --- | --- | --- |
| `SHA256SUMS-0.1.0-preview.20270101.txt` 用工具重算核对 | 通过 6/6 | Python `hashlib` 重算并逐项比对：zip `a12026a0dc00687c9124b78d39471ca15c5b9652a9d09834a9bfaa5e34ad7a89`（25,116,355 B）；APK `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3`（14,078,780 B）；`q1-desktop.exe` `b30eea5e…`；`demo-data/q1.db` `84bf26b9…`；`python/python.exe` `4d6f5f81…`；`server/app/main.py` `5bfa633f…` → 全部 OK（dist 文件与 zip 解压副本各算一次） |
| zip 内结构（必需项） | 通过 | 631 entries（全部为文件，无目录条目）：`server/app/` 93、`python/` 530、`demo-data/` 2（`q1.db` + `files/sha256/32/323a1b…`）、顶层 6（`q1-desktop.exe`、`LICENSE`、`RELEASE-NOTES-v0.1-preview.md`、`start-demo.bat`、`start-server.bat`、`使用说明.txt`，zip 内 UTF-8 文件名正确）；`server/` 下只有 `app/`；`zipfile.testzip() → None` |
| zip **不含** `.venv`、`.cache`、`corpus`、`server/data`、真实教辅 / 个人信息 / 密钥、`__pycache__`、`.git` | 通过 | 正则扫描 631 条目：`.venv` / `.cache` / `/corpus` / `server/data` / `__pycache__` / `.pyc` / `/.git/` / `.pem` / `.p12` / `.key` / `/.env` / `q1.db-wal`·`q1.db-shm` / `.log` 全部 0 命中 |
| 数据边界：`demo-data/q1.db` 只含自建演示（`demo_q` 前缀、counts） | 通过 | 解压副本 `q1.db` 与仓库 `.cache/demo-build/demo-data/q1.db` 同 SHA（`84bf26b9…`，839,680 B）；只读查询：questions 16 全 `demo_q01…demo_q16` 且 `approved`（choice 6 / fill_blank 5 / solution 4 / experiment 1；物理 12 / 数学 4）；knowledge_nodes 13 `approved`（2 chapter / 8 knowledge_point / 2 method / 1 experiment）；sources 4 全 `self_authored` / `level=C` / `approved` / `local_only`；rubrics 11、question_types 4、new_question_types 3 全 `approved`；users 2（`demo_admin` admin、`demo_member` member）；audit_logs 116（submit_review 51 / approve 51 / link_content 11 / create_new_question_type 3；自审 0）；assets 1 / figures 1；files 仅 1 个 1,259 B 自建 PNG；notes/echo/practice/grading/selection_sheets/ai_* 等表 0 行；marker 扫描（`corpus/`、`server/data`、`人教版`、`高考真题`、`真题卷`、`学号`、`身份证`、`sk-`、`password=`）0 命中 |
| `server/app` 不含 `server/data` | 通过 | 解压副本无 `server/data`、无 `server/app/data`；zip 条目中无 `server/data` |
| APK 条目白名单（无 `.dex`） | 通过 | dist APK（与 `android/build/q1-android-0.1.0-preview.20270101-release.apk` 同 SHA `c02cfb1b…`）11 entries：`AndroidManifest.xml`、`resources.arsc`、5×`res/mipmap-*/ic_launcher.png`、`lib/arm64-v8a/libq1_android.so`、`META-INF/{MANIFEST.MF, Q1-PREVI.SF, Q1-PREVI.RSA}`；**无 `classes.dex`**；`testzip → None` |
| `apksigner verify` / `aapt2 dump badging` | 通过 | `Verifies`；`v1 false`（minSdk 26 符合）、`v2 true`、`v3 true`、`v3.1 false`、`v4 false`；Signer RSA 2048，证书 SHA-256 `8ff68f96…`；badging：`package com.q1.app`、`versionCode 20270101`、`versionName 0.1.0-preview.20270101`、`minSdk 26`、`targetSdk 36`、`compileSdk 36`、`application-label 派蒙的冒险笔记`、5 密度 `mipmap` 图标、`launchable-activity android.app.NativeActivity`、`native-code arm64-v8a`、`uses-permission INTERNET` |
| 便携包冒烟（最终 zip 解压副本，内置 Python 起服务端） | 通过 | 把最终 zip 解压到 `.cache/verify-preview3/`，用包内 `python/python.exe -m uvicorn app.main:app --app-dir ./server --host 127.0.0.1 --port 18096`，`Q1_DB_PATH`/`Q1_FILES_DIR` 指向该副本 `demo-data`：启动成功；`GET /api/v1/health` → 200 `{"status":"ok","version":"0.1.0"}`；`GET /questions?status=approved&limit=100` → 200，16 条全 `demo_q*`；`GET /rubrics` → 11；`GET /question-types` → 4；`GET /new-question-types`（匿名）→ 200，3 条全 `approved`、`total=3`；`demo_member`/`demo_admin` 登录 → 200（role member/admin）；`GET /echo/items`（member）→ 200 `total=0`；`GET /admin/ai/usage`（admin）→ 200 `total=0`；`GET /backups`（admin）→ 200；错误口令 → 401 `INVALID_CREDENTIALS`；member 调 `/admin/ai/usage`、`/backups` → 403 `FORBIDDEN`；`/ai/chat` 无路由 → 409 `AI_ROUTE_NOT_CONFIGURED`。另在较早快照 zip（15:12）副本上跑过同一组接口，结果一致。冒烟后进程已 kill、端口关闭；**未指到仓库 `server/data`**；仓库 `.cache/demo-build/demo-data/q1.db` SHA 未变 |
| `q1-desktop.exe --help` 可运行、退出码 0 | 通过（附建议 S8） | 解压副本运行 `./q1-desktop.exe --help` → 退出码 0，输出完整用法（窗口/本地服务/开机自启/其他）；PE32+ x86-64 GUI exe（28,345,194 B）；帮助文案仍写「开发占位窗口」→ S8 |
| `RELEASE-NOTES-v0.1-preview.md` 与候选一致性 | 通过（附建议 S10） | 版本 `0.1.0-preview.20270101` ✓；APK 大小 14,078,780 ✓、SHA `c02cfb1b…` ✓；zip 行列「见 SHA256SUMS」✓（表内未列 zip 大小/SHA，SHA256SUMS 与目录一致）；pytest `3347 passed in 937.16s` ✓（我的独立复跑 3347）；cargo `254 passed` ✓；ruff/openapi/clippy/fmt ✓；演示账号口令（`demo_admin/demo-admin-2027`、`demo_member/demo-member-2027`）实测可登录 ✓；已知限制（P1/P2 未含、Android 真机未验、OCR mock、打印机硬件、AI 自填、D-07 无已通过列表、D-08 前 6 采分点/前 4 题、D-01 上限 2000、rubric 不回写、新题型 PATCH 未收紧等）与代码/验收报告一致；`docs/releases/` 与包内 `RELEASE-NOTES` 字节一致且**占位符 0**（15:14:38 版完成回填）；§4「解压 zip 631 entries / 64,847,587 B」为 `unzip -l` total，`zipfile` 未压缩和 64,847,948 B（S10） |
| 复核期间候选重建 | 记录 | Lead 在 15:09 / 15:12 / 15:14 三次组装（zip SHA `60ee5f88…` → `39eb35cc…` → `a12026a0…`，仅说明/文档文字变化，APK 与包内关键文件 SHA 不变）；本报告以最终 `a12026a0…` 为准 |

### 3.5 文档与契约

| 复核点 | 结果 | 证据 / 说明 |
| --- | --- | --- |
| `tools/gen_openapi.py --check` | 通过 | `OpenAPI check passed: shared/openapi/q1-server-v1.yaml`，exit 0 |
| `test_week3_contracts.py` 常量与 openapi 一致 | 通过 | diff：`EXPECTED_OPERATION_COUNT 154→156`、`EXPECTED_PATH_COUNT 105→107`、`EXPECTED_VALIDATION_ERROR_OPERATIONS 139→141`、`EXPECTED_GROUP_COUNTS["ai"] 34→36`；静态 yaml 独立解析：107 paths / 156 ops / 141 个 422 / 20 tags（含 `ChatRequest/ChatOut/UsageListOut/UsageLogOut/UsageSummaryOut` 与五个 `*ListOut.total`） |
| `tools/check_links.py` | 通过 | `checked 1409 relative links in 101 markdown files`，exit 0 |
| `.cache/md_check.py` | 通过 | `markdown files: 154 / issues: 0`，exit 0（我的复核报告写入前统计；回填占位后建议复跑） |
| `tools/check_env.py` | 通过 | 通过 12 / 警告 1 / 失败 0；警告：工作区有 48 项未提交改动（复核时点），不覆盖；分支 main、HEAD 5558d36 |
| `docs/plans/S3-ACCEPTANCE-REPORT.md` 真实性 | 基本通过（初稿 + 4 占位待回填） | 数字与独立验证一致：3347、254、107/156/141/20、APK 14,078,780 / `c02cfb1b…`、zip 最终 25,116,355 / `a12026a0…`、演示库 16/13/18/4/11/4/3/2/116、p12 30 图；如实记录未验证项（Android 真机、GUI 运行态、真实 OCR、打印机硬件、P1/P2 未实现、客户端未接服务端 `/ai/chat`、rubric 不回写、新题型 PATCH、D-07/D-08 边界）；状态仍「初稿」，4 个平台占位（`__DOC_CHECK_LINE__`/`__REVIEW_LINE__`/`__REVIEW_SECTION__`/`__REVIEW_SHORT__`）待回填（S13） |
| `docs/plans/TASK-S3-01.md` 是否置 done 且说明 P1/P2 gate 边界 | 通过（1 处 `__REVIEW_SHORT__` 待回填） | 第 3 行：`状态：**done（2027-01-01 S3 收口；P1/P2 生产 UI 按 UI 审批 gate 待用户批准 docs/design/ui-p12/（19 页 30 图，review）后实现；v0.1 预览候选已产出 dist/，先审后发…**`；S3-01-F/V/Z 章节标题为 done；S3-01-V 标题内 `__REVIEW_SHORT__` 由 Lead 回填本结论 |
| `STATUS.md` 是否更新 | 通过（4 处 `__REVIEW_SHORT__` 待回填） | 顶部加入「2027-01-01 S3 收口，最新」条目（服务端/客户端/演示数据/P1P2/候选/验证/任务卡 done）；4 处 `__REVIEW_SHORT__` 等本结论回填 |
| 文档同步时间差 | 记录 | 复核期间文档持续更新：AGENTS/CHANGELOG/README/START-HERE/STATUS/TASK-S3-01/各模块 README 在 15:12–15:16 被 Lead 同步（`git status` 由 48 → 63 项，全部为本轮收口文档同步，非代码改动）；以最终版为准 |

### 3.6 独立复跑

| 项 | 结果 | 说明 |
| --- | --- | --- |
| 全量 `pytest server/tests -q -p no:cacheprovider` | **3347 passed in 766.47s (0:12:46)，EXIT=0** | 在 Lead 的全量（3347 passed in 937.16s）结束后独立运行，无争抢；`TEMP=TMP=.tools/tmp`；日志 `.tools/verify-pytest.log` |
| `cargo test --workspace` | **254 passed，EXIT=0** | `CARGO_TARGET_DIR=.cache/target-lead`（复用 Lead 已编译 debug artifact，未用默认 target，未构建 release）；12 个 `test result: ok` 行：android 2、q1-app 49、q1-core 43 + 13 + 7 + 4 + 8 = 75、q1-desktop 105、q1-ui 23，另 3 个 0-test doc-tests；日志 `.tools/verify-cargo-test.log` |
| `cargo clippy --workspace --all-targets -- -D warnings` | 通过（0 warning，Finished dev profile 4.45s，EXIT=0） | 日志 `.tools/verify-clippy.log` |
| `cargo fmt --all -- --check` | 通过，EXIT=0 | 日志 `.tools/verify-cargo-fmt.log` |
| `ruff check --no-cache server/app server/tests tools/release tools/demo_data` | All checks passed!，EXIT=0 | 日志 `.tools/verify-ruff-check.log` |
| `ruff format --check server/app server/tests tools/release tools/demo_data` | 121 files already formatted，EXIT=0 | 日志 `.tools/verify-ruff-fmt.log` |
| `tools/gen_openapi.py --check` | 通过（107/156/141/20） | 日志 `.tools/verify-openapi.log` |
| `tools/check_links.py` | 1409 links / 101 md，EXIT=0 | 日志 `.tools/verify-links.log` |
| `.cache/md_check.py` | 154 files / 0 issues，EXIT=0 | 日志 `.tools/verify-mdcheck.log` |
| `tools/check_env.py` | 通过 12 / 警告 1 / 失败 0，EXIT=0 | 日志 `.tools/verify-checkenv.log` |
| SHA256SUMS 重算 | 6/6 OK | 见 §3.4；脚本输出在复核记录（`hashlib` 重算） |
| 便携包冒烟 / APK / exe | 通过 | 见 §3.4；日志 `.tools/verify-bundle-server-final.log`、`.tools/verify-apk-entries.log`、`.tools/verify-apk-sign.log`、`.tools/verify-apk-badging.log`、`.tools/verify-exe-help.log` |

## 4. 未能验证 / 受限项（如实记录）

1. **Android 真机**：未验证安装/启动/GLES 渲染/交互/真机字体（无连接设备；仅完成构建产物、签名、`aapt2 dump badging`、条目白名单与图标资源核对）。
2. **桌面端 GUI 运行态**：未做 GUI 交互运行与运行态截图复核（复核者只运行 `q1-desktop.exe --help`，退出码 0）；本机硬件 GL 白屏需 Mesa llvmpipe 兼容层，未启动窗口；不声称已目视运行态。以 cargo 单测（105 desktop）+ 状态机代码审阅 + 与本地服务端副本的 HTTP 联调记录（Lead/子代理）为证。
3. **未构建 release、未重装依赖、未联网**（遵守复核约束）；未读写 `server/data/`（便携包冒烟只写解压副本的 `demo-data`）。
4. **便携包冒烟范围**：只覆盖服务端健康检查、只读查询、登录与权限（无 token/错误 token 的局部场景），未由复核者运行桌面 exe 与所起服务端的端到端 UI 流程。
5. **P1/P2 生产 UI**：未实现（审批 gate），无法复核实现。
6. **真实 OCR / 真实打印机硬件**：不在本轮范围。
7. **客户端视觉对照**（P0 效果图 vs 运行态像素）：未复跑运行态像素对比；以代码审阅 + 单测 + P1/P2 设计稿读图（抽查 3 张）为证。
8. 客户端 AI 的「上游 401 回显密钥」场景只在单测（本地 TCP mock）中验证，未对真实网关联调。

## 5. 对「P1/P2 效果图待用户审批、未写生产 UI」的判断

**符合 UI 审批 gate。**

- `docs/design/ui-p12/` 只含静态 HTML（内联 CSS、内联 SVG、无脚本、无外链）/ PNG / README / 生成脚本，是审批材料，不是生产代码；状态明确为 `review · 待用户审批（2027-01-01）`。
- 客户端本轮改动全部落在已批准的 P0 范围：`q1-app` M-01～M-09（含新 `pages/paimon.rs` = M-04 问派蒙）在已批准 P0 效果图内做真实 API 接线与深化；`desktop` D-01、D-04～D-08 同为已批准 P0 页面（D-04 在 `pages/d03.rs` 的侧栏/面板内实现，未新增独立页面文件）。未发现 M-10+ / D-09+ 的生产页面或路由新增。
- `RELEASE-NOTES` §5.1 与验收报告 §10.A 如实披露「P1/P2 生产页面未包含，预览包为占位入口」，并把「P1/P2 是否批准」「预览候选是否发布」列为用户审阅事项；候选为「先审后发」，未发布、未打 tag。
- 结论：P1/P2 仅出效果图待审、未写生产 UI，是遵守规范的；P1/P2 未实现属 S3-F 预览范围的已知缺口，不构成本次候选的阻断项（用户需在审阅时明确 P1/P2 口径与发布批准）。

## 6. 复核期间的过程记录（供 Lead 参考）

- 15:01 Lead 的 `android/build.py --release` 首次失败：`getrandom` build script 无法在 `C:\Users\kangq\AppData\Local\Temp\` 建临时文件（权限），`android/build/` 无 APK。我通报后 Lead 设置可写 `TEMP/TMP` 重跑，15:06 产出 `q1-android-0.1.0-preview.20270101-release.apk`（14,078,780 B，`Verifies`）。
- Lead 在 15:09 / 15:12 / 15:14 三次组装候选包（zip SHA `60ee5f88…` / `39eb35cc…` / `a12026a0…`）；APK 与包内关键文件（exe、q1.db、python.exe、main.py）SHA 始终不变。本报告所有候选包数字以最终 `a12026a0…` 为准。
- 复核写入的唯一文件是本报告；`.cache/verify-preview/`、`.cache/verify-preview2/`、`.cache/verify-preview3/` 与 `.tools/verify-*.log` 为本地临时/日志（gitignored），未动仓库跟踪文件。
- 复核结束时（文档快照）：`RELEASE-NOTES` 占位符 0；`S3-ACCEPTANCE-REPORT.md` 4 个、`STATUS.md` 4 处、`TASK-S3-01.md` 1 处 `__REVIEW_SHORT__` 待 Lead 回填（回填文本可直接采用：`通过（0 项必须修复；13 条建议；详见 docs/plans/S3-V-REVIEW.md）`）。
