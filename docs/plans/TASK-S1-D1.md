# TASK-S1-D1 首日任务卡（环境骨架与契约起步）

- 状态：active（2026-12-25 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-24 制定
- 负责人：Lead（分派与验收）；Implementer（执行）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 3 节、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4/6/10 节、[需求 v1.5](../product/requirements-v1.5.md)、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[V3 契约草案](../../shared/contracts-v3.md)、[AI 契约草案](../../shared/contracts-ai-v3.md)

## 0. 通用约束（五张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外的文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖；不改 `.venv` 里已装版本；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；`.env.example` 只用占位符（`REPLACE_ME`）。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`。
- 服务端包名 `paimon-notes-server`，源码包 `app`，目录 `server/app/` 与 `server/tests/`；不建 `server/src/`。
- 完成后把本卡状态改为 `done`，写验证输出摘要；由 Lead 汇总进 STATUS 与 CHANGELOG。

## TASK-S1-D1-01 环境自检与仓库骨架

| 字段 | 内容 |
| --- | --- |
| 目标 | 建立可安装、可测试的 `server/` Python 包骨架，确认 `.venv` 环境可用 |
| 输入 | AGENTS.md、规范 03、技术路线图 v1.2 第 3.1/6 节、开工计划 D1-1、START-HERE、STATUS |
| 允许写的路径 | `server/pyproject.toml`、`server/app/__init__.py`、`server/tests/__init__.py`、`server/README.md`、`server/.env.example`（可选）、`.gitignore`（仅在需要追加运行期数据/缓存忽略规则时） |
| 产出 | ① `server/pyproject.toml`：项目名 `paimon-notes-server`，`requires-python = ">=3.12,<3.13"`；运行时依赖 fastapi、uvicorn；`[project.optional-dependencies] dev = ["pytest", "httpx", "jsonschema", "ruff"]`；版本约束参考 STATUS“环境事实”的实测版本，不高于已装版本。② `server/app/__init__.py` 定义 `__version__ = "0.1.0"`。③ `server/tests/__init__.py`。④ `server/README.md` 写状态、目录布局、启动/测试命令、必读链接（当前基线 v1.5/v1.2）。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pip install -e "server[dev]"` 成功；`.\.venv\Scripts\python.exe -c "import app; print(app.__version__)"` 输出 `0.1.0`；`.\.venv\Scripts\python.exe tools/check_env.py` 无失败；`git status --short` 不出现 `.venv/`、`*.egg-info/`、`__pycache__/`。 |
| 依赖/并行 | 无前置；先做，D1-02～D1-04 都依赖本卡 |
| 负责人/状态 | Lead / done |

说明：`pip install -e` 会在 `server/` 下生成 `*.egg-info/`，已被 `.gitignore` 覆盖，不提交。

验证记录（Lead，2026-12-25）：`.\.venv\Scripts\python.exe -m pip install -e "server[dev]"` 成功（依赖全部 already satisfied，仅构建/安装 `paimon-notes-server 0.1.0`）；`import app; print(app.__version__)` → `0.1.0`（`D:\deepseekproject\Q1\server\app\__init__.py`）；`tools/check_env.py` → 通过 12 / 警告 1（工作区未提交改动，预期）/ 失败 0；`git status --short` 仅 6 项白名单改动，不含 `.venv/`、`*.egg-info/`、`__pycache__/`、`*.db`；`git check-ignore` 命中 `server/data/q1.db`、`server/paimon_notes_server.egg-info`、`server/app/__pycache__`。

## TASK-S1-D1-02 服务端最小可运行

| 字段 | 内容 |
| --- | --- |
| 目标 | FastAPI 应用工厂可启动，`/api/v1/health` 与 `/api/v1/capabilities` 返回正确 |
| 输入 | [V3 契约草案](../../shared/contracts-v3.md) 第 0 节、技术路线图 v1.2 第 3.1 节、开工计划 D1-2 |
| 允许写的路径 | `server/app/main.py`、`server/app/config.py`、`server/app/api/__init__.py`、`server/app/api/health.py`、`server/tests/conftest.py`、`server/tests/test_health.py` |
| 产出 | ① `create_app() -> FastAPI` 工厂，模块级 `app = create_app()` 供 `uvicorn app.main:app --app-dir server` 使用。② `GET /api/v1/health` → 200，JSON 至少含 `{"status": "ok", "version": "0.1.0"}`。③ `GET /api/v1/capabilities` → 200，默认 `{"instance_role": "self_hosted", "upstream_publish": false, "features": []}`；`features` 只列真实已实现的能力，S1 不声称 V3 功能。④ `server/app/config.py` 从环境变量读 `Q1_INSTANCE_ROLE`（默认 `self_hosted`）、`Q1_UPSTREAM_PUBLISH`（默认 `false`）、`Q1_DB_PATH`（默认相对仓库根 `server/data/q1.db`，写进 README）；**自建实例 `upstream_publish` 恒为 `false`**；`official` 仅显式配置时允许，S1 不实现推送接口。⑤ 未匹配路径返回统一错误格式 `{"error": {"code": "NOT_FOUND", "message": "...", "details": {}}}`。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pytest server/tests/test_health.py -q` 通过；TestClient 验证 health 200 与 capabilities 字段；未知路径返回统一错误格式；`.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000` 可启动，`Invoke-RestMethod http://127.0.0.1:8000/api/v1/health` 返回 200。 |
| 依赖/并行 | 依赖 D1-01；可与 D1-03/D1-04 并行 |
| 负责人/状态 | implementer-d102 / done |

验证记录（Lead 验收，2026-12-25）：`.\.venv\Scripts\python.exe -m pytest server/tests/test_health.py -q` → `52 passed, 1 warning`；真实启动 `.venv` uvicorn 实测 `GET /api/v1/health` → `200 {"status":"ok","version":"0.1.0"}`、`GET /api/v1/capabilities` → `200 {"instance_role":"self_hosted","upstream_publish":false,"features":[]}`、`GET /api/v1/nope` → `404 {"error":{"code":"NOT_FOUND","message":"Not found","details":{}}}`、`POST /api/v1/health` → `405 METHOD_NOT_ALLOWED`；`Q1_UPSTREAM_PUBLISH=true` 且角色默认时仍 `upstream_publish=false`，`official`+`true` 时为 `true`；`ruff check` / `ruff format --check` 通过；后台 uvicorn 已清理。

## TASK-S1-D1-03 数据库连接骨架

| 字段 | 内容 |
| --- | --- |
| 目标 | SQLite WAL 连接、外键、迁移工具骨架与回滚测试可用 |
| 输入 | 技术路线图 v1.2 第 3.1/4 节、开工计划 D1-3、规范 03 第 2 节 |
| 允许写的路径 | `server/app/db/__init__.py`、`server/app/db/connection.py`、`server/app/db/migrations.py`、`server/app/db/migrations/` 下的 SQL 文件、`server/tests/test_db.py` |
| 产出 | ① `connect(path) -> sqlite3.Connection`：`PRAGMA journal_mode=WAL`、`PRAGMA foreign_keys=ON`、`PRAGMA busy_timeout=5000`，`row_factory = sqlite3.Row`。② 迁移注册表与工具：`apply_migrations(conn)` 按版本在事务中执行 `up` 并记录到 `schema_migrations(version, name, applied_at)`；`rollback_last(conn)` 执行最后一条 `down` 并删除记录。③ 首个迁移 `0001_init`：只建最小占位表（如 `app_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)`），完整业务表 12-26 再建。④ 测试覆盖：迁移后表存在、回滚后表消失、再次迁移成功、外键约束生效、`PRAGMA journal_mode` 返回 `wal`；数据库放 `tmp_path`，不把 `.db` 留进仓库。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pytest server/tests/test_db.py -q` 通过；up/down 可重复执行；`git status` 无测试数据库文件；`git check-ignore server/data/q1.db` 命中（`.gitignore` 已加 `server/data/`、`*.db`、`*.db-wal`、`*.db-shm`）。 |
| 依赖/并行 | 依赖 D1-01；可与 D1-04 并行 |
| 负责人/状态 | implementer-d103 / done |

验证记录（Lead 验收，2026-12-25）：`.\.venv\Scripts\python.exe -m pytest server/tests/test_db.py -q` → `17 passed, 1 warning`（子 Agent 4 次复跑均通过，Lead 独立复跑通过）；覆盖 WAL/外键/忙等待/Row 工厂、默认与隔离注册表、幂等、up/down 往返、外键 `IntegrityError`、坏 up/down 的原子回滚；`ruff check` / `format --check` 通过；`git check-ignore server/data/q1.db` 命中；仓库无 `*.db` 残留。

## TASK-S1-D1-04 契约起步

| 字段 | 内容 |
| --- | --- |
| 目标 | `shared/` 下首批 JSON Schema 与 OpenAPI 起点落地并通过校验 |
| 输入 | [V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[AI 契约草案](../../shared/contracts-ai-v3.md)、技术路线图 v1.2 第 4 节、需求 v1.5 FR-11 与 FR-30～FR-32 |
| 允许写的路径 | `shared/schemas/*.schema.json`（新建）、`shared/openapi/*.yaml`（新建）、`shared/README.md`、`server/tests/test_contracts.py` |
| 产出 | ① JSON Schema 2020-12，文件名 `<name>.schema.json`，`$id` 用 `urn:q1:schema:<name>:v1`，不写真实域名。② 基础 7 个：`source`、`knowledge_node`、`knowledge_edge`、`question`、`question_type`、`rubric`、`audit_log`。③ AI 首批 5 个：`ai_provider_config`、`model_route`、`prompt_template`（含 `prompt_version`，可单文件）、`memory_item`、`ai_baseline_package`。④ 字段按契约/技术路线图第 4 节：必填项、来源等级 A/B/C、审核状态等枚举、ID 用 `string`、时间用 `string` + `format: date-time`；契约未明确的枚举可依需求/设计补充并在 `shared/README.md` 说明，不擅自改语义。⑤ `ai_provider_config.schema.json` 只允许 `api_key_ref`、`api_key_masked` 这类引用/掩码字段，**不得出现 `api_key` 明文字段**。⑥ `shared/openapi/q1-server-v1.yaml`：OpenAPI 3.1，至少含 `/api/v1/health`、`/api/v1/capabilities` 两个 path 与响应 schema。⑦ `server/tests/test_contracts.py`：用 `jsonschema` 校验每个 schema 自身合法（`Draft202012Validator.check_schema`）、示例数据通过、缺必填字段被拒、AI schema 无明文字段。⑧ `shared/README.md` 更新状态、文件清单、命名与 `$id` 规则。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pytest server/tests/test_contracts.py -q` 通过；`python tools/check_links.py` 通过；字段名与 contracts-v3/ai-v3 不冲突，新增字段在 README 说明。 |
| 依赖/并行 | 依赖 D1-01；可与 D1-03 并行 |
| 负责人/状态 | implementer-d104 / done |

验证记录（Lead 验收，2026-12-25）：`.\.venv\Scripts\python.exe -m pytest server/tests/test_contracts.py -q` → `60 passed, 1 warning`（Lead 用 `ruff format` 重排后复跑仍 60 passed）；`python tools/check_links.py` → `checked 649 relative links in 65 markdown files`；系统 Python PyYAML `safe_load` 人工确认 OpenAPI YAML 合法（`openapi=3.1.0`，2 个 path，3 个 schema）；`ruff check` 通过；`shared/README.md` 已登记 13 条契约未明确枚举/字段补充。

## TASK-S1-D1-05 冒烟测试与开工日志

| 字段 | 内容 |
| --- | --- |
| 目标 | 一条命令离线跑通全部测试，写下开工日志并更新台账 |
| 输入 | D1-02～D1-04 产出、开工计划第 3 节、STATUS |
| 允许写的路径 | `server/tests/test_smoke.py`、`server/README.md`、`docs/plans/PLAN-20261225-正式开工.md`、`docs/plans/STATUS.md` |
| 产出 | ① `server/tests/test_smoke.py` 至少覆盖 health、capabilities、迁移往返、契约校验各一条。② `server/README.md` 补齐启动/测试命令与目录说明。③ 开工计划勾选首日完成项，追加“开工日志”（日期、完成项、验证输出摘要、未决问题）。④ STATUS 更新任务看板与交接日志。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿；`.\.venv\Scripts\python.exe tools/check_env.py` 无失败；`python tools/check_links.py` 通过；`git status --short` 无密钥、缓存、数据库文件；无 commit/push。 |
| 依赖/并行 | 依赖 D1-02、D1-03、D1-04；`server/README.md` 与 D1-01 串行写，不并行 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-25）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `133 passed, 1 warning in 0.97s`；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `14 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区有未提交改动，预期）/ 失败 0；`python tools/check_links.py` → `checked 675 relative links in 66 markdown files`（台账与 D2 任务卡落地后复跑）；`git status --short` 无 `.db`/缓存/密钥/用户素材；未创建 commit/push。冒烟测试 `server/tests/test_smoke.py` 4 条：health、capabilities、默认注册表迁移全量往返、12 个契约 Schema 校验与 AI 无明文 `api_key`。

## 1. 首日完成标准（Lead 验收）

- 五张任务卡均为 `done`，验证输出摘要写入各卡或交接记录。
- `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿；health/capabilities 实测通过。
- 首批 JSON Schema 与 OpenAPI 骨架通过 `jsonschema` 校验。
- STATUS 任务看板、下一步与交接日志已更新；`CHANGELOG.md` 已记录首日产出。
- 未创建 commit/push（除非用户当日明确要求）；未改网页、未写密钥、未碰硬件。
