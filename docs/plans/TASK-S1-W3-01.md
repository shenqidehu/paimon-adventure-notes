# TASK-S1-W3-01 第三周任务卡（2027-01-08～01-13：备份/恢复演练、P1 评测骨架、契约补齐、S1 验收）

- 状态：done（第三周完成：2026-12-29 提前完成，计划窗口 2027-01-08～01-13；实时进度以 [STATUS.md](STATUS.md) 为准）
- 负责人：Lead（建卡、验收演练、报告、收尾）；Implementer（W3-A/B/C）；Verifier（W3-V）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 6/7 节、[第二周周报](WEEK2-REPORT.md) 第 5/7 节、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.5/4 节与 5.9、[需求 v1.5](../product/requirements-v1.5.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)

## 0. 第三周范围（开工计划第 6 节 + 第二周遗留）

1. **备份/恢复**：SQLite 单文件 + `files_dir` 内容寻址目录打包；恢复校验与回滚；演练。
2. **P1 评测脚本/黄金样例骨架**（真实答卷评测待素材；不接真实 AI/OCR）。
3. **契约测试补齐**：静态 `shared/openapi/q1-server-v1.yaml` 补全 9 组路由（59 个 HTTP 操作）与统一 422 `ErrorResponse`；`manifest.schema.json` 纳入契约测试；`contracts-v3.md` 草案保留并标注实现状态；可补包级导出。
4. **S1 验收演练**：示例数据入库→审核→发布→备份→恢复；整理 `S1-ACCEPTANCE-REPORT.md`；真实本地库（264 题 + 5 图）只读备份/恢复演练（备份到 `.cache/`，不覆盖真实库）。
5. **文档/CHANGELOG 更新**；S2 准备清单（数学平面向量 + 物理动量样板内容与评分细则素材）。
6. **缓冲与返工修复**；遗留加固评估（认证覆盖统一、仓储层移除 `status` 白名单、真实识别器接入评估——按时间取舍，登记为准）。

**并行的 UI 概念设计（不属本卡实现范围）**：用户指示另开 minimax-m4 子代理（DSH 任务板卡 `41dc3720-3bc1-4e86-b516-57ac53171304`，模型 `w/minimax-m4`）设计 UI 方案，可递归开子代理、多出几版、先出概念稿；产出在 `docs/design/ui-concepts/`（待用户审批，审批前不写客户端/网页生产代码）。第三周 Implementer **不要改** `docs/design/ui-concepts/`、`website/`、`index.html`。

## 0.1 通用约束

- 只写本卡“允许写的路径”；其他文件只读，需要时在交接里写“建议”。
- 不创建 git commit/push；不装全局依赖；不改 `website/`、`index.html`、`docs/design/`、`corpus/`、`tools/data_prep/`、`server/data/`（**不要读写真实 `server/data/q1.db` 与 `server/data/files`**；测试与演练一律 `tmp_path` 或 `.cache/` 副本；真实库只读演练由 Lead 做）。不写真实密钥、个人信息、用户上传数据；不读 `D:\归档\资料`。
- 解释器 `.\.venv\Scripts\python.exe`；测试 `python -m pytest server/tests/<你的测试> -q`；交付前跑全量 `python -m pytest server/tests -q`（约 5 分钟；若他人文件在并行中途暂时失败，记录真实结果）与 `ruff check --no-cache server/app server/tests`、`ruff format --check server/app server/tests`。
- SQL 全参数化；错误统一格式；不回显内部路径/SQL/堆栈/用户输入原文；新文件用 UTF-8；中文文档。
- 完成后返回交接：完成摘要 / 产出文件 / 验证命令与真实结果 / 未决问题与建议。子 Agent 不改 `TASK-S1-W3-01.md`、`STATUS.md`、`CHANGELOG.md`、`START-HERE.md`、`AGENTS.md`、`README.md`、`server/README.md`、`shared/README.md`（Lead 统一汇总）。

---

## TASK-S1-W3-01-A 备份/恢复工具与演练（Implementer impl-backup，done）

**允许写的路径**：新建 `server/app/backup.py`、`tools/backup_restore.py`、`server/tests/test_backup_restore.py`。不改其他文件（`server/README.md` 等由 Lead 更新）。

**规格**

1. `server/app/backup.py`（标准库：`sqlite3`、`zipfile`/`tarfile`、`hashlib`、`json`、`pathlib`、`tempfile`、`shutil`；不新增依赖）：
   - 常量：`BACKUP_FORMAT = "q1-backup-v1"`；manifest 字段：`format`、`created_at`（UTC ISO 毫秒）、`app_version`（`app.__version__`）、`db`（`{file: "q1.db", size_bytes, sha256, schema_migrations: [..]}`）、`files`（`[{sha256, size_bytes}]`，只列内容寻址 blob，按 sha 升序）、`counts`（可选：`{assets, figures, questions, sources, knowledge_nodes, knowledge_edges, audit_logs, jobs, users}` 从库中统计）、`files_dir_layout`（`"sha256/<前2位>/<sha256>"`）。
   - `create_backup(db_path, files_dir, out_zip) -> dict`：① 用 SQLite 在线备份 API（`src_conn.backup(dst_conn)`）把 `db_path` 一致快照到临时文件（WAL 安全，不直接复制 db 文件）；对快照做 `PRAGMA integrity_check`（须 `ok`）与 `PRAGMA foreign_key_check`（须空）；读 `schema_migrations` 版本列表；② 收集 `files_dir/sha256/<前2位>/<sha256>` 全部 blob（只收合法 64 位 hex 文件名且重算哈希与文件名一致；目录不存在按空处理）；③ 校验引用：`assets.sha256` 必须能在 blob 集合中找到；`figures.asset_id` 必须存在于 `assets`（如库中存在这些表）；④ 写 zip（`q1.db`、`manifest.json`、`files/sha256/<前2位>/<sha256>`），先写临时 zip 再 `os.replace` 到 `out_zip`；返回 manifest 字典。**不得把 manifest 或包内路径写成绝对路径**；不写密钥。
   - `verify_backup(zip_path) -> dict`：校验 zip（拒绝路径穿越/绝对路径/重复条目；只允许 `manifest.json`、`q1.db`、`files/sha256/<前2位>/<sha256>`）；manifest 字段/格式；`q1.db` 大小与 SHA-256 与 manifest 一致；每个 blob 大小与 SHA-256 与 manifest 及文件名一致、manifest.files 与包内 blob 集合一致；把 `q1.db` 解到临时目录：`PRAGMA integrity_check`=`ok`、`foreign_key_check` 空、`schema_migrations` 与 manifest 一致；`assets.sha256` 均能在 manifest.files 中找到、`figures.asset_id` 均有 asset、`questions.original_image_refs` 中形如 `fig-phy-` 的引用若存在 figures 表则须存在（可选宽松：不强制）；`counts` 与库中实际统计一致（若 manifest 有 counts）。失败抛 `BackupError`（带稳定 `code`：`INVALID_BACKUP`、`MANIFEST_INVALID`、`CHECKSUM_MISMATCH`、`DB_CORRUPT`、`MISSING_ASSET`、`UNSAFE_PATH`、`COUNTS_MISMATCH` 等；`message` 不含本机绝对路径）。返回 manifest。
   - `restore_backup(zip_path, db_path, files_dir, *, force=False) -> dict`：先 `verify_backup`；若目标 `db_path` 或 `files_dir` 已有内容且 `force=False` → 抛 `BackupError("TARGET_EXISTS", ...)`（不写任何东西）；`force=True` 时：把现有目标备份为 `<target>.pre-restore-<UTC时间戳>`（db 文件与 files 目录，若存在；用复制/重命名，失败则回滚），再恢复：解出 `q1.db` 到临时文件 → 校验 `integrity_check`/`foreign_key_check` → `os.replace` 到 `db_path`（若目标存在先移走）；把 blob 写入 `files_dir/sha256/<前2位>/<sha256>`（临时文件 + `os.replace`，校验哈希）；**任何一步失败都要回滚到恢复前状态**（目标恢复原样；`.pre-restore-*` 保留或清理由实现说明）；成功后清理 `.pre-restore-*`（或保留一份？建议成功后可删除，失败保留供人工）；返回 `{restored: True, manifest, db_path, files_dir, pre_restore_backup?}`。恢复过程中不得修改备份 zip。
   - `drill_backup(db_path, files_dir, work_dir) -> dict`：备份到 `work_dir/backup-<ts>.zip` → `verify_backup` → `restore_backup` 到 `work_dir/restored/`（新目录）→ 对恢复后的库做 `integrity_check`/`foreign_key_check`、统计 `counts` 并与原库/备份 manifest 比较、逐个 blob 重算哈希 → 返回报告 `{ok, backup_zip, manifest, restored_counts, checks}`；全程只读原库/原 files（备份快照不改原库；如原库有 WAL 未 checkpoint 也能一致备份）。
2. `tools/backup_restore.py`（标准库 CLI，`python tools/backup_restore.py <command>`；把仓库 `server/` 加入 `sys.path`）：
   - `backup --db <q1.db> --files-dir <files> --out <backup.zip>`
   - `verify --backup <zip>`
   - `restore --backup <zip> --db <target.db> --files-dir <target-files> [--force]`
   - `drill --db <q1.db> --files-dir <files> --work-dir <dir>`（不改原库）
   - 输出 JSON 报告到 stdout；失败输出 `{"ok": false, "error": {"code": "...", "message": "..."}}` 并 exit 1；成功 exit 0；不打印内部堆栈/绝对路径（错误信息只含稳定 code 与安全短句）。
3. `server/tests/test_backup_restore.py`（全部 `tmp_path`，自建最小数据：可复用 `apply_migrations` + 直接 SQL 插入少量 sources/questions/assets/figures 或用测试内自建示例；不读 `server/data`、`corpus/`）：
   - 备份→verify→restore→恢复后库计数/行内容/哈希一致；有 WAL 未 checkpoint 时备份仍一致（写入后不手动 checkpoint，直接备份）；files_dir 不存在/为空时也可备份（无 blob）；
   - 篡改：改 zip 内 `q1.db` 一个字节、改 blob 一个字节、改 manifest 的 db sha256、manifest.files 缺项/多项、manifest counts 不符、加入 `../evil` 条目、重复条目、空文件/非 zip → verify/restore 失败且 `code` 正确、目标不被写入/不被破坏；
   - `restore` 到已有目标：`force=False` → `TARGET_EXISTS` 且目标不变；`force=True` 成功替换并保留/清理 `.pre-restore-*`；恢复中途失败（如注入坏 blob）→ 目标回滚为原内容；
   - `drill_backup` 对自建库 `ok: true`；原库/原 files 哈希在 drill 前后不变；
   - CLI：backup/verify/restore/drill 子命令输出 JSON 与退出码；坏包 exit 1；
   - 并发/大文件不要求；测试不写仓库内任何文件。

**验收**：`pytest server/tests/test_backup_restore.py -q` 全绿；ruff 通过；全量 pytest 全绿（或记录他人并行文件失败）。

---

## TASK-S1-W3-01-B 契约补齐：静态 OpenAPI 9 组路由 + 统一 422 + manifest Schema 契约 + contracts-v3 实现状态（Implementer impl-contracts，done）

**允许写的路径**：修改 `shared/openapi/q1-server-v1.yaml`、`shared/contracts-v3.md`（只加实现状态注记，不改草案语义）；新建 `server/tests/test_week3_contracts.py`；新建 `tools/gen_openapi.py`（可选，用于从 FastAPI 生成静态 YAML）；修改 `server/pyproject.toml`（仅当需要把 `pyyaml` 加入 dev 依赖；同时 `pip install pyyaml` 进 `.venv`，说明理由）；修改 `server/app/schemas/__init__.py`、`server/app/repositories/__init__.py`（仅追加包级导出，可选）。不改其他文件（`shared/README.md`、`server/README.md` 由 Lead 更新）。

**规格**

1. 静态 `shared/openapi/q1-server-v1.yaml`：OpenAPI 3.1.0；`paths` 覆盖 **9 组路由共 59 个 HTTP 操作**（与运行时 `create_app().openapi()` 的 paths×methods 集合完全一致）：`/api/v1/health`、`/api/v1/capabilities`、`/api/v1/sources*`（6）、`/api/v1/knowledge-nodes*`（5）+ `/api/v1/knowledge-edges*`（5）、`/api/v1/questions*`（5）、`/api/v1/reviews/*`（7）、`/api/v1/jobs*`（5）、`/api/v1/auth/*`（4）、`/api/v1/assets*` `/api/v1/figures/{figure_id}` `/api/v1/ingest/*`（14）、`/api/v1/teaching-paths*`（6）。每个 operation：`operationId`/`summary`/`tags`/参数或 requestBody/响应（至少 200/201/204 与适用错误码，可引用组件 schema）。**推荐做法**：写 `tools/gen_openapi.py` 从 `app.main.create_app().openapi()` 生成（需 PyYAML；或手写 YAML 生成器），再人工核对/补 `info` 描述与统一错误响应；生成结果提交静态 YAML。
2. 统一 422：所有可能返回请求校验错误的 operation 的 `responses["422"]` 引用 `#/components/schemas/ErrorResponse`（替换 FastAPI 默认的 `HTTPValidationError`/`ValidationError`）；`components.schemas` 增加 `ErrorResponse`（`error: {code, message, details}`；`details` 为 object）与 `ErrorBody`（可选）；静态文件中不得再出现 `HTTPValidationError`（或若保留组件则不得被 422 引用——以测试为准）。运行时 `create_app().openapi()` 也应把 422 统一为 `ErrorResponse`（在 `main.py` 自定义 `openapi()` 或覆盖 `app.openapi_schema` 的 422 引用；若改 `main.py` 需在允许路径外→**允许追加修改 `server/app/main.py` 仅用于统一 OpenAPI 422 引用**，不改路由行为）。`/api/v1/health`、`/api/v1/capabilities` 等无校验错误的 operation 可不含 422。
3. `server/tests/test_week3_contracts.py`：
   - 解析静态 YAML（若 `.venv` 有 PyYAML 用 `yaml.safe_load`；否则用 `tools/gen_openapi.py` 的轻量加载或 `subprocess` 系统 python——优先把 `pyyaml` 加进 dev 依赖，理由：契约测试需要解析 YAML；在交接里写明）；
   - 静态 `paths`×methods 与运行时 `create_app().openapi()` 完全一致（59 operations，无多无少）；每个 operation 有 `summary`/`responses`；
   - 静态与运行时：所有 `422` 响应均引用 `ErrorResponse`（或 `$ref` 到它），无 `HTTPValidationError`；`components.schemas` 有 `ErrorResponse` 且结构含 `error.code/message/details`；
   - 静态 YAML 的 `openapi` 版本、`info.title`/`version` 与运行时一致（或合理）；
   - `shared/import-templates/manifest.schema.json` 元校验（Draft202012Validator.check_schema）通过；自建示例包 `manifest.json` 通过它；坏 manifest（缺 `format_version`/错 `format_version`/缺 `entities`/类型错）被拒；`shared/samples/teaching-paths/*.json` 可被 `TeachingPathCreate.model_validate` 接受（已有测试可引用，不重复亦可）；
   - `contracts-v3.md` 顶部含“实现状态（2026-12-29）”注记：S1 已实现 auth/ingest/teaching-paths 等（列出）；V3 数据包/导出导入/无账号本地/Agent/打印任务等未实现；草案语义未改。
   - 可选：`schemas/__init__.py`/`repositories/__init__.py` 导出补齐后加导入断言（若改）。
4. 修改 `server/app/main.py`（仅 OpenAPI 422 统一）：`create_app()` 生成 OpenAPI 时把 422 引用改为 `ErrorResponse`（可覆写 `application.openapi` 方法或用 `FastAPI(..., responses=...)` 不合适——用 `def custom_openapi()` 缓存 `get_openapi(...)` 后递归替换 422 schema，赋给 `application.openapi = custom_openapi`）。确保既有 `test_contracts.py` 60 条与 `test_health.py` 52 条不回归；运行时 `/openapi.json` 仍 200 且 paths 不变（59 operations）。
5. `shared/contracts-v3.md`：在文件顶部（标题后）追加 `> 实现状态（2026-12-29，S1 第三周）：...`，不改正文契约语义。

**验收**：`pytest server/tests/test_week3_contracts.py server/tests/test_contracts.py server/tests/test_health.py -q` 全绿；ruff 通过；`tools/gen_openapi.py`（若建）可重跑生成同一静态 YAML（幂等）。

---

## TASK-S1-W3-01-C P1 评测脚本与黄金样例骨架（Implementer impl-eval，done）

**允许写的路径**：新建 `shared/samples/eval-p1/`（`README.md`、`cases.jsonl`、`predictions-mock.jsonl` 等自建示例）、`tools/eval_p1.py`、`server/tests/test_eval_p1.py`。不改其他文件（`shared/README.md` 由 Lead 更新）。

**规格**

1. P1 评测口径（技术路线图 v1.2 第 3.5/4 节）：录入识别评测——切题、题干文本、公式 LaTeX、答案/手写、耗时与 token；真实答卷评测待素材，本卡只做**骨架 + 自建黄金样例**（不接真实 OCR/多模态、不读 `corpus/`、`D:\归档\资料`、`server/data/`）。
2. 黄金样例格式（`shared/samples/eval-p1/README.md` 说明 + `cases.jsonl`）：每行一个 case：
   `{"id": "case-001", "page_ref": "自建样例页 1（无真实图像，仅占位）", "expected": {"questions": [{"no": 1, "stem_text": "...", "latex": ["..."], "answer": "..."}], "handwriting": ["..."], "erased": true}}`；至少 3 个自建 case（覆盖选择题/解答题/带公式/手写占位），全部自编短题（如「自建样例：小车匀加速…」），不含任何用户素材。
3. 预测格式（`predictions-*.jsonl`，每行 `{"id": "case-001", "elapsed_ms": 1234, "tokens": 567, "predicted": {"questions": [{"no": 1, "stem_text": "...", "latex": ["..."], "answer": "..."}], "handwriting": ["..."], "erased": true}}`）。提供 `predictions-mock.jsonl`（与黄金样例一致 → 满分）与 `predictions-imperfect.jsonl`（故意错 1 题切题数、1 处题干错字、1 处 LaTeX 差异、1 处答案错、手写/擦除差异 → 指标可验证地下降）。
4. `tools/eval_p1.py`（标准库；`python tools/eval_p1.py --golden <dir> --predictions <file> [--out report.json] [--min-stem 0.95] [--min-latex 0.9] [--min-answer 0.9]`）：
   - 读取 `cases.jsonl` 与预测 JSONL（按 id 匹配；缺预测/多预测/格式错 → 报告里记为 error 并 exit 1 或按参数；明确口径）；
   - 指标：`cut_count_exact`（题数一致）、`cut_match`（按 `no` 对齐的题数 / 期望题数）、`stem_similarity`（归一化字符级相似度：去空白、统一全半角或直接 `difflib.SequenceMatcher`；`stem_exact` 与平均相似度）、`latex_exact`（每题 latex 列表逐项规范化后完全一致；列出不一致项）、`answer_exact`、`handwriting_exact`、`erased_exact`；聚合：`overall`（各指标平均/加权或简单平均，定义清楚）、`per_case`、`latency_ms`（总/平均）、`tokens`（总/平均）、`thresholds` 与 `passed`（`stem_similarity >= min_stem` 等）；输出 JSON 报告（`--out` 时写文件；stdout 输出摘要或完整 JSON）；不打印题目原文（报告只含 id、指标、差异类型/字段，不回显题干/答案文本）。
   - 可选 `--self-check`：用黄金样例生成 mock 预测跑一遍，要求满分（便于 CI）。
5. `server/tests/test_eval_p1.py`（`tmp_path`，用 `shared/samples/eval-p1/` 自建样例）：mock 预测 → 各项 1.0、passed true；imperfect 预测 → 对应指标下降且 `passed` 为 false（按阈值）；缺预测/多预测/坏 JSON → 明确报错；报告不含题目原文（断言报告字符串不含样例题干文本）；CLI 退出码；`--out` 写 JSON。
6. 真实素材待接入：在 README 写清后续如何把真实试卷识别结果转成 `predictions-*.jsonl`（字段映射），但本卡不读取任何真实用户数据。

**验收**：`pytest server/tests/test_eval_p1.py -q` 全绿；`python tools/eval_p1.py --golden shared/samples/eval-p1 --predictions shared/samples/eval-p1/predictions-mock.jsonl` 输出满分、exit 0；ruff 通过。

---

## TASK-S1-W3-01-D Lead：S1 验收演练与报告（done）

- 新建 `server/tests/test_week3_acceptance.py`：示例数据（`shared/import-templates/sample-import/` 或自建）入库 → 提交 → 审核 approved（发布）→ `backup.create_backup` → `verify_backup` → `restore_backup` 到新目录 → 启动 TestClient（指向恢复后的 DB/files）验证题目/资产/图可读、计数一致；篡改包恢复失败且原目标不变；真实 `server/data` 只读演练（备份到 `.cache/w3_backup/`，恢复到 `.cache/w3_restore/`，核对 264 题/141 节点/139 边/645 出处/264 审计/5 图/5 资产与 blob 哈希；**不覆盖真实库**）。
- 新建 `docs/plans/S1-ACCEPTANCE-REPORT.md`：S1 验收标准 10 项逐条结论与证据（命令/测试数字/接口/迁移/导入/备份恢复演练/网页/契约）；遗留与后续（S2 内容、S3 AI、V3）；S2 准备清单（数学人教 A 版必修二平面向量：题型卡 6–10 张、审核题 40–60 道、新题型 3–5 个；物理人教版 2019 选必一：每章题型卡 5–10 张、审核题 30–50 道、新题型 5–8 个；当前本地库已有物理选必一前两章 264 题（第一章 157 + 第二章 107）；数学、第三四章、疑难破/测评卷待处理；真实 OCR/多模态评测与黄金样例待素材；评分细则素材缺口）。
- 更新 STATUS/CHANGELOG/START-HERE/AGENTS/README/server/README/shared/README/overview/tech-roadmap/design-proposal/PLAN 勾选与任务卡执行记录。

## TASK-S1-W3-01-V 独立复核（Verifier verifier-w3，done）

只读复核 W3-A/B/C/D：备份/恢复篡改与回滚、静态 OpenAPI 与运行时一致（59 operations、统一 422、无 HTTPValidationError）、manifest Schema 契约、P1 评测指标与报告不泄露原文、S1 验收演练与真实库只读备份恢复、安全（无用户数据/密钥/本机绝对路径进入公开改动）；跑全量 pytest、ruff、check_env、check_links、md_check；输出“通过/必须修复项/建议”。

## TASK-S1-W3-01-E Lead 收尾（done）

文档全量同步（第三周收口口径）、STATUS 交接日志、CHANGELOG、周报/验收报告定稿；全量 pytest + ruff + check_env + check_links + md_check；不自动 commit/push（用户明确要求时再提交推送）。

## 执行记录（Lead 收尾，2026-12-29）

- **状态**：W3-01-A/B/C/D/E/V 全部 done；`verifier-w3` 独立复核 **通过（有建议），无必须修复项**（独立脚本 6 个共 **754 项检查 0 失败**：v_backup 282、v_contracts 113、v_eval 99、v_acceptance 91、v_api_restored 55、v_ui_security 114；全量复跑 2894 passed in 379.80s）。
- **W3-01-A（impl-backup）**：`server/app/backup.py`（`BACKUP_FORMAT="q1-backup-v1"`；`create_backup` SQLite 在线备份 API 一致快照 + manifest（db sha256/size/schema_migrations、files、counts）+ integrity/foreign_key/引用闭合 + 临时 zip→`os.replace`；`verify_backup` 拒绝路径穿越/绝对路径/反斜杠/NUL/符号链接/重复/非白名单条目，校验 manifest 字段/类型/排序、DB 与 blob 大小/SHA-256、解出 DB 校验完整性/外键/迁移版本/引用闭合/counts；`restore_backup` 先 verify、`TARGET_EXISTS`（force=False 不写）、force=True 前置 `.pre-restore-<ts>`（含 -wal/-shm）再恢复、任何失败回滚原状；`drill_backup` 备份→校验→恢复到 `work_dir/restored`→核对 counts/哈希、源只读；错误码 `INVALID_BACKUP`/`MANIFEST_INVALID`/`CHECKSUM_MISMATCH`/`DB_CORRUPT`/`MISSING_ASSET`/`UNSAFE_PATH`/`COUNTS_MISMATCH`/`TARGET_EXISTS`/`TARGET_INVALID`/`SOURCE_INVALID`/`RESTORE_FAILED`/`ROLLBACK_FAILED`/`IO_ERROR`/`INVALID_ARGUMENT`/`SOURCE_MODIFIED`）；`tools/backup_restore.py` CLI（backup/verify/restore/drill，单行 JSON，失败 exit 1）；`server/tests/test_backup_restore.py` 21 条。
- **W3-01-B（impl-contracts）**：`tools/gen_openapi.py` 从 `create_app().openapi()` 生成静态 `shared/openapi/q1-server-v1.yaml`——41 paths / 59 operations / 102 schemas + 1 response（NotFound），9 组路由（2/6/10/5/7/5/4/14/6）与运行时 paths×methods、operationId、tags 一致；`server/app/main.py` 新增 `_unify_error_responses()`/`custom_openapi()`（仅 OpenAPI 文档）：静态与运行时 55 个 422 全部引用 `ErrorResponse`（`error:{code,message,details}`），移除 `HTTPValidationError`/`ValidationError`；`--check` 幂等；`manifest.schema.json` 纳入契约测试（元校验 + 示例通过 + 15 个坏例被拒）；教学路径样板通过 `TeachingPathCreate.model_validate`；`shared/contracts-v3.md` 顶部新增“实现状态（2026-12-29）”注记（+5 行，含标题与空行；草案 §0～§8 正文未改）；`server/pyproject.toml` dev 加 `pyyaml>=6.0,<7`（`.venv` 原已有 6.0.2）；`server/tests/test_week3_contracts.py` 31 条。
- **W3-01-C（impl-eval）**：`shared/samples/eval-p1/`（README、`cases.jsonl` 3 case/5 题自建、`predictions-mock.jsonl`、`predictions-imperfect.jsonl`）；`tools/eval_p1.py`（8 项指标 + overall macro 平均 + latency_ms/tokens + thresholds/passed（门禁 `stem_similarity`/`latex_exact`/`answer_exact`）+ errors + 报告不回显原文 + `--self-check`）；实测 mock exit 0 全 1.0（latency 5079 ms、tokens 2097）、imperfect exit 1 passed false（`cut_count_exact 0.666667`、`cut_match 0.833333`、`stem_similarity 0.997268`、`latex_exact/answer_exact/handwriting_exact/erased_exact 0.666667`、`missing_question_nos=[2]`）；`server/tests/test_eval_p1.py` 26 条。
- **W3-01-D（Lead）**：`server/tests/test_week3_acceptance.py` 3 条（示例数据入库→审核→发布→备份→校验→恢复→恢复库可读；篡改包拒绝与 force 回滚；drill 只读源）；真实本地库只读演练（`.cache/w3_drill/real-run/`）：`ok: true`、manifest `db sha256=1761284a1970b577…`、size 4132864、files 5、counts `{assets:5,figures:5,questions:264,sources:645,knowledge_nodes:141,knowledge_edges:139,audit_logs:264,jobs:0,users:0}`、checks 全 ok；恢复库 264/141/139/645/264/5/5、5 blob 哈希一致、API 两页 200+64=264 题 / 141 节点 / 139 边 / 5 图 + content_url 200；源库 sha `531c1ba9f8d59384…` 未变（只读打开 WAL 生成 0 字节 `q1.db-wal` 与 32 KB `q1.db-shm`，正常）；`docs/plans/S1-ACCEPTANCE-REPORT.md`、`docs/plans/S2-PREP.md`。
- **W3-01-E（Lead）**：文档全量同步（STATUS/CHANGELOG/START-HERE/AGENTS/README/server/README/shared/README/overview/tech-roadmap/design-proposal/PLAN/任务卡）。
- **并行 UI 概念稿（minimax-m4 子代理，DSH 任务板卡 `41dc3720-3bc1-4e86-b516-57ac53171304`，model `w/minimax-m4`，permission workspace-write）**：`docs/design/ui-concepts/`——README 总览（五版定位/优缺点/与 v0.1 星空风格关系/推荐顺序/8 条待拍板）+ `shared/design-tokens.md` + 5 版（A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对），每版 `concept.md` + 自包含 `prototype.html` + Edge 无头 `preview.png`（1672×4037、1672×6928、2172×7015、1600×6386、1672×5755；2.3–3.5 MB）；推荐骨架 B、电脑 C+E、星图视图 A、专注模式 D；**概念稿待用户审批**；未改生产代码/网页；`verifier-w3` 抽查 HTML 无外链/脚本、preview.png 为真实 PNG、无用户数据/密钥/本机路径。
- **验证**：全量 `pytest server/tests -q` → **2894 passed in 340.98s**（Lead；`verifier-w3` 379.80s）；`ruff check`/`format --check` 通过（server/app + server/tests 67 files；tools 6 files 以 `--config server/pyproject.toml`）；`tools/gen_openapi.py --check` 通过；`tools/check_env.py` 通过 12 / 警告 1（未提交改动，预期）/ 失败 0；`check_links.py` 1098 links / 86 files；`.cache/md_check.py` 136 files / 0 issues；`verifier-w3` 独立 754 项 0 失败；安全扫描无真实密钥/用户数据/本机绝对路径进入公开改动。
- **未决/登记**：见 `S1-ACCEPTANCE-REPORT.md` 第 9 节与 STATUS 第 4 节“第三周收口（2026-12-29）”。第三周改动已按用户 2026-12-29 指示提交推送 `689f44a`（`53da504..689f44a`）。`verifier-w3` 建议已处理（102 schemas + 1 response 口径、contracts-v3 注记 +5 行、报告数字已填）。
- **下一步**：S2 样板内容与全链路（`S2-PREP.md`）；UI 概念稿 5 版待用户审批；遗留加固；第三周改动已按用户要求提交推送 `689f44a`。
