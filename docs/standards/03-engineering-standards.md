# 03 工程规范

## 1. 语言与运行时

| 模块 | 语言/框架 | 说明 |
| --- | --- | --- |
| Windows 服务端 `server/` | Python + FastAPI + SQLite（WAL） | 已实现（S1 第一周 D1～D7：FastAPI 应用、SQLite WAL 与迁移 0001～0003、12 个 JSON Schema + OpenAPI 骨架、35 个 HTTP 操作、2533 passed；第二周待开工） |
| Windows 桌面壳 `desktop/` | **Rust + egui/eframe（自研 UI，原生 exe；无 Tauri/WebView2/Vue/TS/pywebview）** | 2026-12-31 用户指示改；后续；S3 起；`cargo build --release` |
| Android `android/` | **Rust + egui/eframe（OpenGL ES + NativeActivity，自研 UI；无 Java/Kotlin/Gradle；APK 无 classes.dex）** | 2026-12-31 用户指示改；后续；S3 起；minSdk 26+ / targetSdk 36；`cargo-ndk` + `aapt2` + `zipalign` + 纯 Rust `apksigner` |
| 客户端共享层 `clients/` | **Rust（`q1-core`/`q1-ui`/`q1-app`）** | S3 起；`android/`、`desktop/` 共用核心/UI 基元；不写平台专属逻辑进共享层 |
| 固件 `firmware/` | C++/ESP-IDF 或 Arduino（待 ADR） | 2027-01-25 后开工 |
| 脚本 `tools/` | Python 3.12 | 研究/运维脚本 |

Python 运行环境：基线 3.12，本机实测 3.12.10；项目使用仓库根目录的 `.venv/`（已 gitignore），命令统一用 `.\.venv\Scripts\python.exe`。依赖清单写进模块 `pyproject.toml`（服务端为 `server/pyproject.toml`）；不装全局包、不提交缓存。`.tools/pylib` 只保留课标研究脚本的旧依赖（pypdf），与服务端无关。服务端包 `paimon-notes-server 0.1.0`（源码包 `app`）已 editable 安装进 `.venv`（`pip install -e "server[dev]"`，不重复下载）。

开工自检（只读、不联网）：

```powershell
.\.venv\Scripts\python.exe tools/check_env.py
```

## 2. Python 代码约定

- 源码布局：服务端用 `server/app/`（源码包 `app`）+ `server/tests/`，不建 `server/src/`；其他 Python 模块用 `<module>/src/<package>/`，测试放 `<module>/tests/`；脚本放 `tools/`。
- 类型注解：公开函数、类方法必须有参数/返回类型；数据结构用 `dataclass`、`TypedDict`，API 模型用 Pydantic `BaseModel`。
- 异常：定义模块级异常基类与子类；不要用裸 `Exception` 吞错；错误信息不得包含密钥。
- 日志：`logging`；默认 INFO；日志字段含时间、模块、请求 ID；**禁止打印 Authorization、API key、完整图片 base64、完整题目原文**。
- 配置：只从环境变量/显式参数读取；不在代码里写默认真实密钥；`config.py` 负责校验并给出清晰错误。
- 依赖：新增第三方依赖必须写入模块 `pyproject.toml` 并在 README 说明理由；版本约束不高于 `.venv` 已装版本（见 [STATUS](../plans/STATUS.md) 环境事实）；核心路径优先零依赖；核心安装不包含 Mem0/LangMem。
- 格式化/检查：`ruff`（format + lint）已装在 `.venv`；未跑时在交接中注明，并至少通过 `python -m compileall` 与测试。
- 第一周已固化的服务端实现约定（2026-12-25～12-31，详见 [server/README.md](../../server/README.md) 与 [第一周周报](../plans/WEEK1-REPORT-20261231.md)）：
  - API 模型用 Pydantic v2 严格模型：`extra="forbid"`，`model_fields_set` 区分“未提供”与“显式 null”；显式提供子对象时 Schema required 子字段必须齐全（缺一 422），只有省略整个子对象才走默认工厂。
  - 写操作放进显式事务 `transaction(conn)`（`BEGIN IMMEDIATE`）：把“读取→合并→业务校验→更新”放在同一事务内，`*_checked` 回调只做纯计算、快速校验，抛 `AppError` 时整体回滚；SQL 参数化、列名走白名单。
  - 错误统一：`AppError` 及子类由 `main.py` 统一处理器输出 `{"error":{"code","message","details"}}`，不透传堆栈、内部路径或框架 `detail`。
  - 迁移文件放 `app/db/migrations/`，成对命名 `<版本号>_<小写标识符>.up.sql`/`.down.sql`；每条语句以分号结尾、不写事务控制语句（工具管理事务）；**不要**在 `migrations/` 放 `__init__.py`（会遮蔽 `migrations.py`）。
  - 测试放 `server/tests/`，全部离线、用 `tmp_path` 隔离数据库，不命中默认库；`conftest.py` 隔离 `Q1_*` 环境变量。

## 3. API 契约

- 跨模块契约先写进 `shared/`（OpenAPI / JSON Schema / 协议文档），冻结后再实现。
- 错误格式统一以 [V3 契约草案](../../shared/contracts-v3.md) 第 0 节为准：`{"error":{"code":"STRING_CODE","message":"human readable","details":{}}}`；不向客户端暴露堆栈、密钥或内部路径。
- 鉴权：客户端 token 与上游凭据分离；真实凭据不返回给客户端、不写入响应头。
- 超时/重试：显式配置；非幂等 POST 默认不自动重试。
- 版本：不兼容变更新建路径版本或新契约文件，不原地改语义。
- 本仓库不包含反代模块的契约与实现；本体只通过抽象的 OpenAI 兼容接口调用独立网关。

## 4. 配置与密钥

- 配置只放环境变量或 `.env.local`（被忽略）；`.env.example` 只放占位符。
- 真实密钥不入库、不进日志、不进截图、不进文档；本机凭据只允许运行期读取到内存。
- 用户素材与课标原文仅本地保存：新资料根目录为本机 `D:\归档\资料`（仓库外，只读、不入库）；旧资料在 `docs/research/intake/`、`docs/research/sources/`（整体被忽略）。程序与脚本只读访问资料目录，默认输出/派生文件写到 `.cache/` 或任务指定目录，路径不写死进公开代码。

## 5. 测试与质量

- 测试框架：`pytest`（dev 依赖）+ `httpx`/`fastapi.testclient.TestClient`；pytest 不随运行时安装，核心运行不依赖 pytest。命令：`.\.venv\Scripts\python.exe -m pytest server/tests -q`；第一周收口全量 `2533 passed`（12 个测试文件，耗时约 3～8 分钟；第三方 `StarletteDeprecationWarning` 1 条不影响通过）。
- 单元测试：配置解析/校验、错误映射、鉴权、日志脱敏、客户端请求构造。
- 契约测试：用 `jsonschema` 校验 `shared/schemas/*.schema.json` 与示例数据；用本地 mock 验证接口字段与错误格式。
- live 测试：涉及真实服务的测试必须显式开关（如环境变量）才运行，默认跳过；输出不打印 key 与 prompt 全文。
- 质量门禁：`pytest` 全绿、`tools/check_env.py` 无失败、`python tools/check_links.py` 通过、契约字段与实现一致、无密钥/敏感信息；`ruff` 可用时一并跑。第一周收口实测：`ruff check --no-cache server/app server/tests` 通过、`ruff format --check server/app server/tests` 通过（43 files already formatted）、`tools/check_env.py` 通过 12 / 警告 1（工作区有未提交改动，预期）/ 失败 0、`python tools/check_links.py` 与本地 `.cache/md_check.py` 通过。
- 验收证据：交接中贴运行命令与输出摘要（通过/失败数量），不贴密钥。

## 6. Git 与提交规范

- **不自动 commit/push**（除非用户明确要求；本次公开发布已获批准）。
- 提交信息：Conventional Commits，如 `feat(server): add question bank schema`、`docs(standards): update release rules`。
- 分支：`main` 稳定；`feat/<scope>`、`fix/<scope>`、`docs/<scope>`；小步提交。
- 不提交：`.env.local`、真实凭据、`.tools/`、`.cache/`、`.dsh-highres-vision/`、`docs/research/intake/`、`docs/research/sources/`、`D:\归档\资料` 中的任何文件（仓库外，禁止复制进仓库）、`server/data/`、`*.db`/`*.db-wal`/`*.db-shm`、V4 数据处理试点本地产物 `corpus/`、`tools/data_prep/`（已 gitignore，不入库）、构建产物、反代模块文件、大文件。
- `.gitignore` 已覆盖上述内容；推送前运行 `git -c core.quotepath=false ls-files --others --exclude-standard` 与隐私扫描。
- 提交前确认任务卡状态、[STATUS.md](../plans/STATUS.md) 与 [CHANGELOG.md](../../CHANGELOG.md) 已更新。
