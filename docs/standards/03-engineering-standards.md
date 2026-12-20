# 03 工程规范

## 1. 语言与运行时

| 模块 | 语言/框架 | 说明 |
| --- | --- | --- |
| Windows 服务端 `server/` | Python + FastAPI + SQLite（WAL） | 后续；与工具脚本同语言栈 |
| Windows 桌面壳 `desktop/` | Tauri/pywebview（待 ADR） | 后续 |
| Android `android/` | Kotlin + Jetpack Compose | 后续；minSdk 26+ |
| 固件 `firmware/` | C++/ESP-IDF 或 Arduino（待 ADR） | 2027-01-25 后开工 |
| 脚本 `tools/` | Python 3.12 | 研究/运维脚本 |

Python 运行环境：本机 `python` 为 3.12；本地依赖缓存放 `.tools/pylib`（加入 `sys.path` 或 `PYTHONPATH`），不装全局包、不提交缓存。

## 2. Python 代码约定

- 源码布局：`<module>/src/<package>/`，测试放 `<module>/tests/`。
- 类型注解：公开函数、类方法必须有参数/返回类型；数据结构用 `dataclass` 或 `TypedDict`。
- 异常：定义模块级异常基类与子类；不要用裸 `Exception` 吞错；错误信息不得包含密钥。
- 日志：`logging`；默认 INFO；日志字段含时间、模块、请求 ID；**禁止打印 Authorization、API key、完整图片 base64、完整题目原文**。
- 配置：只从环境变量/显式参数读取；不在代码里写默认真实密钥；`config.py` 负责校验并给出清晰错误。
- 依赖：新增第三方依赖必须写入模块 `pyproject.toml` 并在 README 说明理由；核心路径优先零依赖。
- 格式化/检查：目标 `ruff`（format + lint）；未安装时在交接中注明，并至少通过 `python -m compileall` 与测试。

## 3. API 契约

- 跨模块契约先写进 `shared/`（OpenAPI / JSON Schema / 协议文档），冻结后再实现。
- 错误格式统一：`{"error":{"message":"...","type":"...","code":"..."}}`；不向客户端暴露堆栈、密钥或内部路径。
- 鉴权：客户端 token 与上游凭据分离；真实凭据不返回给客户端、不写入响应头。
- 超时/重试：显式配置；非幂等 POST 默认不自动重试。
- 版本：不兼容变更新建路径版本或新契约文件，不原地改语义。
- 本仓库不包含反代模块的契约与实现；本体只通过抽象的 OpenAI 兼容接口调用独立网关。

## 4. 配置与密钥

- 配置只放环境变量或 `.env.local`（被忽略）；`.env.example` 只放占位符。
- 真实密钥不入库、不进日志、不进截图、不进文档；本机凭据只允许运行期读取到内存。
- 用户素材与课标原文仅本地保存（`docs/research/intake/`、`docs/research/sources/` 整体被忽略）。

## 5. 测试与质量

- 测试框架：优先 `unittest`（标准库，零依赖）；后续可加 pytest，但不得成为运行必需。
- 单元测试：配置解析/校验、错误映射、鉴权、日志脱敏、客户端请求构造。
- 契约测试：用本地 mock 验证接口字段与错误格式。
- live 测试：涉及真实服务的测试必须显式开关（如环境变量）才运行，默认跳过；输出不打印 key 与 prompt 全文。
- 质量门禁：`compileall` 通过、离线测试全绿、契约字段与实现一致、无密钥/敏感信息。
- 验收证据：交接中贴运行命令与输出摘要（通过/失败数量），不贴密钥。

## 6. Git 与提交规范

- **不自动 commit/push**（除非用户明确要求；本次公开发布已获批准）。
- 提交信息：Conventional Commits，如 `feat(server): add question bank schema`、`docs(standards): update release rules`。
- 分支：`main` 稳定；`feat/<scope>`、`fix/<scope>`、`docs/<scope>`；小步提交。
- 不提交：`.env.local`、真实凭据、`.tools/`、`.cache/`、`.dsh-highres-vision/`、`docs/research/intake/`、`docs/research/sources/`、构建产物、反代模块文件、大文件。
- `.gitignore` 已覆盖上述内容；推送前运行 `git -c core.quotepath=false ls-files --others --exclude-standard` 与隐私扫描。
