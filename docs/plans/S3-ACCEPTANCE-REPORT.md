# S3 验收报告（三大板块闭环 · 双端 P0 生产 UI 接真实 API · 自建演示数据 · v0.1 预览候选）

> 状态：**定稿（2027-01-01）**，Lead 汇总；S3-V 独立复核结论 **通过（0 项必须修复；13 条建议）**，见 §9 与 [S3-V-REVIEW.md](S3-V-REVIEW.md)。
> 验收对象：`HEAD 5558d36` + 本轮 S3 收口未提交改动（服务端后置修复、手机端 M-04～M-09 真实接线、桌面端 D-01/D-04～D-08 真实接线与第二轮 D-05/D-06、P1/P2 效果图、自建演示数据包、候选构建工具、候选包）。
> 发布口径：**先审后发**——候选物在本地 `dist/`（gitignore、不入库）；用户明确批准后才发布（候选 tag `v0.1.0-preview`、GitHub Release 附件）；不自动发布、不上架、不自动打 tag。

## 1. 结论摘要

- **S3 服务端闭环**：S3-A（写接口、待审摘要、apply 预览、备份/恢复 HTTP、知识总结卡、个人笔记与版本、AI 配置/提示词/记忆/基线、打印任务/模板/模拟器）与 S3-D（回响四阶、练习会话、批阅台、选题单、新题型，30 路由 + 迁移 0009）已完成；本轮补齐复核后置：新题型公开读按状态与身份过滤、五个列表全量 `total`、备份 counts 33 表、受控 AI 执行 `POST /api/v1/ai/chat` 与用量查询 `GET /api/v1/admin/ai/usage`。OpenAPI **107 paths / 156 operations / 141 个 422 / 20 tags**（`tools/gen_openapi.py --check` 通过）。
- **双端 P0 生产 UI（已获批效果图）**：手机端 M-01～M-09（q1-app，Rust 自研）与桌面端 D-01～D-08（desktop，Rust 自研）全部接真实服务端 API；离线/未连接回原演示态与验收开关。手机端 M-04 问派蒙接本地 OpenAI 兼容接口（自填、仅内存、不预置），M-05～M-07 批阅、M-08 刷题、M-09 沙漏接真实 grading/practice 接口；桌面端 D-01 总览、D-04 问派蒙、D-05 上传→建页→mock 识别、D-06 校对 PATCH + 提交审核、D-07 把关台、D-08 批阅台接真实接口。
- **P1/P2 页面**：按 UI 审批 gate，仅产出效果图（`docs/design/ui-p12/`：19 页 30 图 + 30 HTML + index + README，状态 review 待用户审批），**未写生产 UI**。这是 S3-F「双端 v0.1 预览范围」中尚未在客户端落地的部分（见 §10）；不阻塞候选构建，但须在预览发布前由用户明确口径。
- **自建演示数据包**：`shared/samples/demo-pack/`（16 题、13 节点、18 边、4 出处、11 rubric、4 题型卡、3 新题型、2 演示账号、116 审计），`tools/demo_data/build_demo_db.py` 可重建；演示库 `.cache/demo-build/demo-data/{q1.db,files}`（约 841 KB）。
- **验证**：全量 Python 测试 **3347 passed in 937.16s（0:15:37）**，exit 0；`cargo test --workspace` **254 passed**（android 2、q1-app 49、q1-core 75、desktop 105、q1-ui 23）；`cargo clippy --workspace --all-targets -- -D warnings`、`cargo fmt --all -- --check` 通过；ruff / OpenAPI 校验通过（详见 §8）。
- **v0.1 预览候选**：Android APK **14,078,780 B**（SHA-256 `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3`；Verifies v2/v3；11 entries 无 `classes.dex`）；Windows 便携 zip **25,116,355 B**（SHA-256 `a12026a0dc00687c9124b78d39471ca15c5b9652a9d09834a9bfaa5e34ad7a89`；桌面端 exe + 服务端源码 + Python 3.12.10 embeddable + 14 个依赖包 + 自建演示库 + 启动脚本 + 使用说明 + RELEASE-NOTES），SHA-256 见 `dist/SHA256SUMS-0.1.0-preview.20270101.txt`。候选已做便携包冒烟（解压 631 entries → 包内 python 起 uvicorn → `/api/v1/health` 200 `{"status":"ok","version":"0.1.0"}`；16 题 approved；`demo_member` 登录成功；rubrics 11 / question-types 4 / new-question-types 3（total 3）/ knowledge-nodes 13）。
- **S3-V 独立复核**：**通过**（无「必须修复」项；13 条建议 S1–S13；独立复跑 pytest 3347 passed in 766.47s、cargo 254 passed、clippy/fmt/ruff/openapi 通过；SHA256SUMS 6/6 重算一致；便携包冒烟、APK v2+v3 验签、EXE help 均通过；受限项：Android 真机、桌面 GUI 运行态、P1/P2 生产 UI 未实现）。（详见 §9 与 [S3-V-REVIEW.md](S3-V-REVIEW.md)）。

## 2. 验收口径对照（任务卡 S3-01 各节）

| 子项 | 要求摘要 | 结果 | 证据/备注 |
| --- | --- | --- | --- |
| S3-A 服务端补齐 + AI 配置/记忆/基线 + 打印基础 | 写接口、待审摘要、apply 预览、备份/恢复 HTTP、知识总结卡、笔记与版本、AI 配置/提示词/记忆/基线、打印任务/模板 | **完成**（后置已收口，个别见 §10） | 迁移 0006–0008；`test_s3_content_*`、`test_s3_notes_*`、`test_s3_ai_*`、`test_s3_ops_*`、`test_s3_ai_chat.py` |
| S3-B Android App（Rust 自研） | 手机 M-01～M-18、P0 优先；无 Java/Web；APK 无 dex | **P0 完成并接真实 API**；P1/P2 效果图待审批 | `clients/crates/{q1-core,q1-ui,q1-app}`、`android/`；APK 见 §7 |
| S3-C Windows 控制中心（Rust 自研） | D-01～D-18、P0 优先；无 Tauri/WebView | **P0 完成并接真实 API**；P1/P2 效果图待审批 | `desktop/`；105 tests |
| S3-D 功能闭环 | 知识星图、万卷库、卷轴工坊、回响四阶、新题型落库、批阅台、问派蒙、启程手册、热身小练/星卡/沙漏、打印模拟器 | **服务端完成**；客户端 P0 页面内真实闭环（星图/总结卡/笔记/回响/新题型/批阅/练习/沙漏/问派蒙）；P1/P2 对应完整页面待审批 | `server/app/api/s3_d.py`（30 路由）、`s3_ops.py` 打印；`docs/design/ui-p12/` |
| S3-F 验收 + v0.1 预览候选 | 验收报告 + APK + Windows 包 + 演示数据 + RELEASE-NOTES + SHA-256；先审后发 | **候选已产出，待用户审阅** | `dist/`、[RELEASE-NOTES](../../docs/releases/RELEASE-NOTES-v0.1-preview.md)、§7 |
| S3-V 独立复核 | 只读复核整卡 | **通过**（0 项必须修复；13 条建议；详见 docs/plans/S3-V-REVIEW.md） | [S3-V-REVIEW.md](S3-V-REVIEW.md) |
| S3-Z 收尾 | 文档同步、发布记录；不自动 commit/push | **完成**（本轮未 commit/push，遵从硬规则 1；用户要求时再提交） | STATUS/CHANGELOG/README/AGENTS/START-HERE/TASK-S3-01/模块 README |

## 3. 服务端本轮改动（后置收口）

1. **新题型可见性**（`server/app/deps.py::get_optional_user`、`repositories/s3_d.py::NQT_PUBLIC_STATUSES`、`api/s3_d.py`）：列表匿名/其他成员只见公开状态（`approved`、`approved_with_changes`）∪ 本人草稿，管理员见全部；详情对非公开且非本人/非管理员返回 404（不泄露存在性）；显式 `status=` 与可见性取交集；`total` 与可见性一致。测试：`test_new_question_types_visibility_by_role_and_status`（匿名/伪造 Bearer/创建者/其他成员/管理员 × 6 状态）。
2. **五个列表全量 `total`**（回响 items、练习会话、批阅会话、选题单、新题型）：仓储 `SELECT COUNT(*)`（带过滤 + 可见性），不受 cursor/limit 影响；`*ListOut` 新增 `total`；`test_list_total_is_full_count_not_page_size`。
3. **备份 counts 33 表**（`app/backup.py`）：`COUNT_TABLES` 11→33（+ AI 骨架表、notes/note_versions、memory_confirmations、ai_baseline_overrides、print_jobs、S3-D 9 表）；`_BASE_COUNT_TABLES` 保留 S1 的 9 张核心表，旧备份缺后加表键仍通过（缺核心表仍拒、已有键不符仍拒、未知表仍 `MANIFEST_INVALID`）；`test_verify_accepts_legacy_counts_without_post_s1_tables`、`test_backup_restore.py`/`test_s3_ops_backups.py` 同步。
4. **受控 AI 执行**（`app/s3_ai/executor.py`、`app/api/s3_ai.py` 的 `POST /api/v1/ai/chat`、`GET /api/v1/admin/ai/usage`、`app/schemas/s3_ai.py`）：仅用管理员已配置的任务路由 → provider（无路由/停用/缺密钥 409）；密钥只经 `env:`/`enc:v1:` 在服务端内存解析并放 `Authorization` 头，响应/用量/审计/错误/日志不含密钥；出网 allowlist、不跟重定向、禁用环境代理、响应体上限 4 MiB、超时取路由/provider、有限重试；错误统一映射（504/503/502/409），不回显上游响应体；每次执行写 `ai_usage_logs`（成功或失败），失败另写 `audit_logs`（复用 `ai_provider_config`，未新增枚举/迁移）；`/admin/ai/usage` 仅 admin，分页 + 全量 `total` + `summary` 聚合；测试 `test_s3_ai_chat.py` 9 用例（本地 `http.server` mock，不联网；含超时、重试、密钥不回显断言）。
5. **刻意不改**：批阅 finalize/writeback 不写 `questions.rubric`（总库评分标准 vs 按账号隔离的个人批阅数据）；批阅结果完整落在 `grading_sessions` + `grading_points`（快照 rubric 采分点）+ `summary`，定稿/写回幂等、状态机不变。残留内容侧缺口见 §10。
6. **未新增迁移**（无 0011）；表结构保持 0001–0010；`tools/gen_openapi.py` 描述更新后重生成静态 OpenAPI（107/156/141/20），`test_week3_contracts.py` 常量同步。

## 4. 客户端本轮改动

### 4.1 共享层 `q1-core`

- 新增 `ai.rs`：`AiConfig`（OpenAI 兼容 `/chat/completions`，地址规则：空路径补 `/v1/chat/completions`、已有路径补 `/chat/completions`、已以 `/chat/completions` 结尾原样）、`AiMessage`/`AiReply`/`AiRole`；`Debug` 脱敏密钥；错误 message 若含密钥/密钥前后 8 字符片段则整段丢弃（防兼容网关回显 Key）；6 个单测（本地 `TcpListener` mock）。
- `api.rs` 追加 `patch_raw`、`post_raw_bytes`（资产 raw body 上传）、`notes_create/notes_update/notes_delete`；`api_client.rs` 新测试覆盖方法/路径/Bearer/Content-Type/字节体/422 解析。
- 现共 75 tests（lib 43 + api_client 13 + config_token 7 + local_store 4 + offline_queue 8）。

### 4.2 手机端 `q1-app`（Android，Rust 自研）

- `remote.rs` 后台线程扩展：命令 +16（笔记改/删、回响推进、练习创建/载入/提交/完成、批阅创建/载入/判点/更新/定稿/写回、AI 配置/提问）；事件 +8 组（练习、批阅、AI 回复/错误）；`RemoteData` + `questions`；AI 用独立线程不阻塞服务端刷新；所有错误脱敏、不换 handle/不坏连接态。
- M-04 问派蒙（新 `pages/paimon.rs`、`ai.rs`）：浮层内配置面板（地址/模型/Key，Key 掩码、仅内存、Debug 脱敏、清空=未配置）；出网提示常驻 + 切换 toast；上下文作为独立 user 消息（不拼进 system）；真实回复打字机/失败脱敏+重试/演示降级；`scrub_secret` 二次脱敏；离线已配置仍可用（重放配置）。
- M-05～M-07 批阅：真实 `grading` 会话（文本录入自编答卷，不依赖 OCR）→ 采分点总览 → 逐点判分（路径用 `point_id`，非行 id）→ 定稿 → 写回/加入回响；`has_rubric=false` 走无细则降级；断开/失败回演示。
- M-08 刷题/M-09 沙漏：真实 `practice`（warmup 5 题；不足自动降级演示并提示）；交卷结果用服务端汇总；沙漏小结写入练习完成信息。
- 笔记改/删、回响「推进一阶」按钮；修复 `apply_remote_data` 空 nodes 保留旧节点（最新为准）；抽屉回响数用 `summary.total`。
- `cargo test -p q1-app` 49 passed；`q1-core` 75 passed。

### 4.3 桌面端 `desktop`（Windows，Rust 自研）

- D-01：真实待审（分页累计总数与 6 类分布，`include_meta` 标题摘要）、任务（总数/失败）、备份（仅 admin，403 显示无权限）、health/capabilities；离线原演示。
- D-04：`AiForm`（地址/模型/Key，仅内存、掩码、Debug 脱敏）；后台 `q1-ai` 线程；本机/局域网直接发，云端地址首次/切换需确认（出网提示）；错误只显示状态码与错误码（不回显上游 message）；未配置保持演示降级。
- D-05：真实批次列表/新建/详情；资产上传（`POST /assets` raw body）→ 建页 → mock 识别 → 自动刷新；路径输入或内置自建示例图；本地预检（空文件 422、20 MiB 上限、类型白名单与魔数推断）；失败按步骤提示。
- D-06：真实批次条目字段展示与提交审核；题干/答案可编辑并 `PATCH /ingest/items/{id}`（只发 `stem`（含原 latex/figure_refs）与 `answer`，不覆盖其它字段）；`edited`/version+1 回填；锁态拦截。
- D-07：真实待审列表/类型筛选/详情（按对象类型取数 + 审计 20 条）/确认弹窗/决定（`POST /reviews/{target_type}/{id}/decide`，admin 才可点；自审 403、非法流转 409 toast）；`archive` 命令已接但真实待审面板无「已通过对象」入口故按钮恒置灰。
- D-08：真实批阅会话列表/创建（用题目内联 rubric）/判点（`point_id`）/定稿/写回；pending 定稿、已定稿判分本地预检 + 服务端 409 提示；无 rubric 降级保留。
- `cargo test -p q1-desktop` 105 passed（+19 新测试）；clippy/fmt 通过。
- 仍为演示/未接：D-02 批量框选、D-03 演示辅助、D-05 手动建条目/导入包 CLI、D-08 `rubric_id` 选择与阅笺编辑、D-07 「已通过对象列表」。详见 §10。

## 5. 自建演示数据包

- 数据集：`shared/samples/demo-pack/`（`import/` q1-import-v1：4 出处、13 节点、18 边、16 题、1 自建 PNG；`content-pack/`：11 rubric、4 题型卡、11 question_links；`new-question-types/new-question-types.jsonl` 3 条；README 15 KB 记录口径/账号/数据边界）。
- 构建：`tools/demo_data/build_demo_db.py --out <目录> --fresh`：导入器导入 → 用进程内 `TestClient` 走真实服务端 API（注册 `demo_admin` 首个=admin、`demo_member`=member；member submit → admin decide）把 4 出处/13 节点/16 题/11 rubric/4 题型卡/3 新题型全部审到 `approved`；只读核对 `integrity_check=ok`、`foreign_key_check=0`、自审 0、审计 116（approve 51 + submit_review 51 + link_content 11 + create_new_question_type 3）。
- 产物（本地、gitignored）：`.cache/demo-build/demo-data/q1.db` **839,680 B** + `files/`（1 个 1,259 B PNG），合计 840,939 B。
- 测试：`server/tests/test_demo_pack.py` 4 passed；演示包自检全部自编口径（4 条 source 均 `self_authored` / `license_note` 写明可公开）。README 注明演示账号与口令（仅演示、非真实凭据）。

## 6. P1 / P2 效果图（待用户审批）

- 位置：`docs/design/ui-p12/`（新目录，仅设计稿；未改 `ui-overall`/`ui-p0`/客户端/website）。
- 规模：**19 页 30 张 PNG**（19 代表态 + 11 关键状态；手机 9 页 16 张 780×1688，电脑 10 页 14 张 2880×1800）+ 30 单页 HTML + `index.html` + `README.md` + `_build/`（可复现脚本、`capture.mjs`、`pages.json`、`report.json`）。
- 渲染：Edge headless + CDP @2x，`report.json` 30/30 `clipped=0 overflow=0`；单页 HTML 无 `<script>`、无外链、无图片文件（CSS 几何 + 内联 SVG）；示例数据全部自编。Lead 目视抽查 `mobile-m10.png`、`desktop-d17.png`：风格与 P0 一致、无截断。
- README 覆盖：页面索引、关键状态、19 条偏差/概念扩展口径、未出图状态 19 项、6 个待用户拍板问题（Q1 能力开放口径、Q2 D-16 恢复两模式、Q3 M-18 自审、Q4 概念扩展展示深度、Q5 D-14 角色口径、Q6 未出图状态补全），以及复现命令。
- **未获批前不写生产 UI**；批准后按批落地 Rust（见 §12）。

## 7. v0.1 预览候选构建（本地 `dist/`，先审后发）

| 产物 | 文件 | 大小 | SHA-256 |
| --- | --- | --- | --- |
| Android 预览 APK（arm64-v8a，预览自签名） | `paimon-adventure-notes-0.1.0-preview.20270101-android-arm64.apk` | 14,078,780 | `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3` |
| Windows x64 便携包 | `paimon-adventure-notes-0.1.0-preview.20270101-windows-x64.zip` | 25,116,355 | `a12026a0dc00687c9124b78d39471ca15c5b9652a9d09834a9bfaa5e34ad7a89` |

- 构建：desktop `cargo build -p q1-desktop --release`（`target/release/q1-desktop.exe` 28,345,194 B）；Android `python android/build.py --release --version 0.1.0-preview.20270101 --version-code 20270101`（cargo-ndk + aapt2 compile/link + zipalign + 纯 Rust apksigner）；便携包 `tools/release/build_preview.py --build-id 20270101`（不联网；server 93 files / demo 2 files / python 530 files）。
- 便携包内容：`q1-desktop.exe`、`server/app/`（服务端源码，不含 `__pycache__`）、`python/`（Python 3.12.10 embeddable + fastapi 0.168.4 / uvicorn 0.58.0 / pydantic 2.14.4 / starlette 1.11.2 等 14 个发行包 495 文件）、`demo-data/{q1.db,files}`（自建演示库）、`start-demo.bat`、`start-server.bat`、`使用说明.txt`、`RELEASE-NOTES-v0.1-preview.md`、`LICENSE`。
- 便携包冒烟：解压最终候选 zip（631 entries）到 `.cache/preview-smoke`；用包内 `python/python.exe -m uvicorn app.main:app --app-dir <包内>/server`（`Q1_DB_PATH`/`Q1_FILES_DIR` 指向包内 `demo-data`；端口 18095）→ `/api/v1/health` 200 `{"status":"ok","version":"0.1.0"}`；`GET /questions?status=approved&limit=100` 16 条；`demo_member` 登录成功（token/user）；rubrics 11、question-types 4、new-question-types 3（total 3）、knowledge-nodes 13；随后停止进程。
- APK 检查：`aapt2 dump badging` → package `com.q1.app` versionCode 20270101 versionName `0.1.0-preview.20270101`；`application-icon-{160,240,320,480,640}` → `res/mipmap-*-v4/ic_launcher.png`；application label 派蒙的冒险笔记；native-code arm64-v8a；`unzip -l` 11 entries（manifest、5 mipmap、resources.arsc、`lib/arm64-v8a/libq1_android.so` 13,922,688 B、3 个 META-INF 签名），无 `classes.dex`；`apksigner verify`：Verifies（v2、v3）；`zipalign -c -P 16 4` OK。
- exe 检查：`objdump -h` 有 `.rsrc` 段（0x2adb8）；`q1-desktop.exe --help` 正常输出（exit 0）。注：`--help` 文案里仍写「当前为开发占位窗口」（历史文案，建议后续更新）；未做 GUI 运行态截图（见 §10）。
- 校验文件：`dist/SHA256SUMS-0.1.0-preview.20270101.txt`（顶层两个产物 + 包内 `q1-desktop.exe`、`demo-data/q1.db`、`python/python.exe`、`server/app/main.py`）。
- 发布说明：[RELEASE-NOTES-v0.1-preview.md](../releases/RELEASE-NOTES-v0.1-preview.md)（已随包）。

## 8. 验证命令与真实输出摘要

全部在 Git Bash 下、`TEMP/TMP` 指向可写的 `.tools/tmp`（POSIX 路径由 MSYS 转 Windows 路径）执行。

```bash
# Python 全量（后台重定向）
./.venv/Scripts/python.exe -m pytest server/tests -q -p no:cacheprovider
# ruff
./.venv/Scripts/python.exe -m ruff check --no-cache server/app server/tests tools/release tools/demo_data
./.venv/Scripts/python.exe -m ruff format --check server/app server/tests tools/release tools/demo_data
# 契约
./.venv/Scripts/python.exe tools/gen_openapi.py --check
# 客户端（Lead 用 .cache/target-lead，避免与并行子代理抢锁）
export CARGO_TARGET_DIR=/d/deepseekproject/Q1/.cache/target-lead
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --all -- --check
# 文档
./.venv/Scripts/python.exe tools/check_links.py
./.venv/Scripts/python.exe .cache/md_check.py
./.venv/Scripts/python.exe tools/check_env.py
```

| 项 | 真实结果 |
| --- | --- |
| `pytest server/tests -q -p no:cacheprovider` | **3347 passed in 937.16s（0:15:37）**，exit 0 |
| `ruff check` / `ruff format --check` | All checks passed! / 121 files already formatted（server/app、server/tests、tools/release、tools/demo_data） |
| `tools/gen_openapi.py --check` | OpenAPI check passed（107 paths / 156 operations / 141 个 422 / 20 tags） |
| `cargo test --workspace` | **254 passed**（android 2、q1-app 49、q1-core 43+13+7+4+8=75、desktop 105、q1-ui 23），0 failed，exit 0 |
| `cargo clippy --workspace --all-targets -- -D warnings` | 通过（0 warning；`Finished`） |
| `cargo fmt --all -- --check` | 通过（exit 0） |
| `check_links` / `md_check` / `check_env` | `check_links`：checked 1417 relative links in 103 markdown files（exit 0）；`md_check`：170 files / 0 issues；`check_env`：通过 12 / 警告 1 / 失败 0（警告为工作区有未提交改动） |
| Android release APK | 14,078,780 B；Verifies（v2 + v3）；11 entries / 无 `classes.dex`；zipalign OK；badging：versionName `0.1.0-preview.20270101` / versionCode `20270101` / 5 个 application-icon 指向 mipmap 新图标 / native-code arm64-v8a |
| 桌面端 release exe | 28,345,194 B；objdump 有 `.rsrc`（0x2adb8）；`--help` 输出正常（exit 0） |
| 便携包冒烟 | 解压 631 entries → 包内 python 起 uvicorn → `/api/v1/health` 200 `{"status":"ok","version":"0.1.0"}`；16 题 approved；`demo_member` 登录成功；rubrics 11 / question-types 4 / new-question-types 3（total 3）/ knowledge-nodes 13 |

## 9. S3-V 独立复核

- 复核者：`s3-verifier`（只读；报告 [S3-V-REVIEW.md](S3-V-REVIEW.md)，177 行；复核快照 2027-01-01 15:16–15:19）。
- **结论：通过（无「必须修复」项）**。服务端（新题型可见性 / 五列表 `total` / 备份 counts 33 表 / 受控 AI 执行与用量 / 批阅不写回内联）、客户端（q1-core `ai.rs` 与 api 增量、q1-app M-04～M-09、desktop D-01/D-04～D-08）、P1/P2 效果图、自建演示数据、候选包（SHA-256 6/6、zip 结构、数据边界、便携包冒烟、APK 无 dex + v2/v3 验签、exe `--help`）、契约与文档全部核对通过。
- **独立复跑**：`pytest server/tests -q -p no:cacheprovider` → **3347 passed in 766.47s（0:12:46）**（在 Lead 的全量结束后独立运行）；`cargo test --workspace` → **254 passed**；`cargo clippy --workspace --all-targets -- -D warnings`、`cargo fmt --all -- --check`、`ruff check`、`ruff format --check`（121 files）、`gen_openapi.py --check`（107/156/141/20）全过；`check_links` 1409 links / 101 md、`md_check` 154 files / 0 issues、`check_env` 通过 12 / 警告 1 / 失败 0（复核时点）；SHA256SUMS 6/6 重算一致（zip `a12026a0…`、APK `c02cfb1b…`、包内 exe/q1.db/python.exe/main.py）；便携包冒烟（解压到 `.cache/verify-preview3`，内置 Python 起服务端 18096）：health 200、16 题 `demo_q*`、rubric 11、题型卡 4、新题型 3（total 3）、`demo_member`/`demo_admin` 登录 200、错误口令 401、member 调 admin 接口 403、`/ai/chat` 无路由 409 `AI_ROUTE_NOT_CONFIGURED`。
- **建议项 13 条（S1–S13，不阻断）**：S1 新题型 PATCH 未按所有者收紧；S2 `/ai/chat` 请求级 `max_tokens` 可到 200000、`concurrency` 未生效、无限流；S3 出网 allowlist 空默认放行（含回环/私网）；S4 执行器响应整体读取无 deadline，3xx/超 4 MiB/慢滴流未单测；S5 备份 counts 非核心键缺失一律放行（新备份被删非核心键仍过）；S6 客户端 AI 请求跟随重定向、响应体无上限；S7 `AiReply`/`AiError` 不校验 busy/配置（清空配置后迟到事件写入）；S8 desktop `--help` 文案仍写「开发占位窗口」；S9 ui-p12 README OpenAPI 数字（已由 Lead 改为 107/156 并注明出图快照）；S10 RELEASE-NOTES 解压大小口径（已去掉该数字）；S11 desktop `fetch_all` 失败静默忽略；S12 `guess_image_media_type` 扩展名优先于魔数；S13 占位符回填（本节即回填）。**已采纳/本轮处理**：S9、S10、S13；其余保留为 §10 后续建议（S8 帮助文案属小改，随下次重建 exe 修正）。
- **受限未验证（复核者声明）**：Android 真机；桌面 GUI 运行态（仅 `--help`）；P1/P2 生产 UI 未实现；真实 OCR/打印机硬件；便携包冒烟未覆盖 UI 端到端；AI 401 回显密钥只在本机 mock 单测验证。
- **对「P1/P2 效果图待审批、未写生产 UI」的判断**：**符合 UI 审批 gate**。`docs/design/ui-p12/` 只含静态 HTML/PNG/README/生成脚本；客户端本轮改动全部在已批准 P0 页面内；P1/P2 未实现属 S3-F 预览范围的已知缺口，不构成本次候选的阻断项（用户审阅时明确 P1/P2 口径与发布批准）。

## 10. 未完成、风险与后置（如实记录）

**A. 受 UI 审批 gate 限制（本轮不做，待用户批准 P1/P2 效果图后实现）**

1. 手机 M-10～M-18 与电脑 D-09～D-18 的生产页面（万卷库、卷轴工坊、回响四阶完整链、星卡、我的行囊、手机拍照录入/待审精简卡、出处簿、教学路径配置、知识库/题库管理、账户与角色、任务队列、备份恢复页、全屏做题区、卷轴工坊矩阵）。当前：手机/桌面占位页 + 部分真实列表（回响待重做/推进一阶、新题型/选题单摘要等）。
2. 因此 RELEASE-NOTES §5 已写明：S3-F 预览范围中的「三大板块完整客户端页面、启程手册入口、星卡」在预览候选中仍是占位；服务端接口、打印模板/模拟器已就绪。

**B. 环境受限未验证（如实声明）**

3. **Android 真机**安装/启动/GLES/交互/真机字体未验证（`adb devices` 无设备）；仅完成构建、签名校验、badging、无 DEX 核对、图标资源目视。
4. **桌面端 GUI 运行态**：本机硬件 GL 下 eframe 白屏，需 Mesa llvmpipe 兼容层；本轮未做桌面端 GUI 运行态截图/点击走查（子代理以单测 105 项 + 本地服务端副本 HTTP 联调 + `--help`/`.rsrc` 为证）。CLI、单测、状态机、与本地服务端副本的 HTTP 联调（由子代理完成）为证。
5. 真实 OCR 未接（mock 识别器/人工文本录入）；真实打印机硬件 2027-01-25 后；P1 真实 OCR 素材待用户提供。

**C. 服务端后置（不影响本轮验收，建议后续任务）**

6. S3-A1 `POST/PATCH /rubrics` 审核通过后不回写 `questions.rubric` 内联（批阅显式传 `rubric_id` 时可用新 rubric）；同步时机/冲突/是否影响 `content_hash` 需产品规则，建议单列内容侧任务。
7. 新题型 `PATCH` 仍沿用 s3_content 口径（任意登录用户可改 draft/rejected），未按所有者/管理员收紧。
8. AI 执行限非流式 6 个对话任务；不注入提示词模板版本（`prompt_version`/`baseline_version` 为空）；未实现 tool calling/多模态/embedding/tts/ocr 路由执行；成功调用只记用量不记审计。
9. 其他列表（notes、prompts、s3_ops 等）未加 `total`；`/reviews/pending`、`/jobs` 无 `total`（桌面端 D-01 以分页累计，上限 2000 条）。
10. 打印：无后台 worker/公式真实渲染（无 Chromium 时走等价占位）/真实硬件；备份 counts 已含 33 表。

**D. 客户端已知边界**

11. 桌面端：D-07 无「已通过对象」列表入口（archive 按钮在真实待审面板恒置灰，命令与权限判断已接）；D-08 仅用题目内联 rubric、最多前 6 个采分点/前 4 题，未接 `rubric_id` 选择、`summary` 编辑、`asset_id` 答卷；D-05 手动建条目/导入包 CLI 无 UI，识别仅 mock；D-06 只可编辑题干与答案（其余字段只读）。
12. 手机端：批阅用固定自编答卷文本（不拍照/OCR），真实面板最多前 5 采分点；刷题单选（多选答案按单选会判错，无多选 UI）、题干/选项截断显示；不自动把错题写入回响（交卷 `echo_wrong=false`）。
13. 两端问派蒙走本地自填 OpenAI 兼容接口，**未接服务端 `/ai/chat` 路由**；不预置任何 provider/密钥/云端地址；AI 配置仅进程内存（重启需重填）。
14. 手机/桌面部分界面文字/布局沿用已批准 P0 效果图；P1/P2 是效果图未落地。

## 11. 用户审阅事项

1. **v0.1 预览候选**（先审后发）：是否批准发布（候选 tag `v0.1.0-preview` + GitHub Release 附件：源码、APK、Windows 便携包、自建演示数据、SHA-256）？或修改后重出。
2. **P1/P2 效果图**（`docs/design/ui-p12/`，19 页 30 图）：是否批准按此实现生产 UI？README 的 6 个待拍板问题（Q1 能力开放口径、Q2 D-16 恢复两模式、Q3 M-18 自审、Q4 概念扩展展示深度、Q5 D-14 角色口径、Q6 未出图状态补全并加动画）请给意见。
3. 发布前是否要求先补 Android 真机验证（需一台 arm64 设备）与桌面端 GUI 运行态截图；当前环境不支持这两项。

## 12. 下一步（建议顺序）

1. 用户审批 P1/P2 效果图与候选发布。
2. 批准后：按 `docs/design/ui-p12/README.md` 分批实现 P1 → P2 生产 UI（手机 M-10～M-18、电脑 D-09～D-18），并补 P0 边界（D-07 已通过列表/archive、D-08 `rubric_id`/summary、多选刷题等）。
3. 服务端后置：rubric 审核回写内联规则、新题型所有权收紧、AI 提示词模板注入与 usage 扩展、其他列表 total、`/reviews/pending`/`/jobs` total。
4. 真机冒烟与 GUI 运行态截图（有设备/llvmpipe 环境）。
5. 用户批准发布后：打候选 tag、上传 GitHub Release 附件、更新 CHANGELOG/STATUS 发布记录（不自动发布）。
