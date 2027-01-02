# 新对话开工入口（START HERE）

> 你是接续“派蒙的冒险笔记”的新对话。先读这页，按 [STATUS.md](STATUS.md) 领取任务；不要从旧对话记忆推断进度。

## 现在是什么状态

- **2027-01-02 10:40 V4 拍板开工（最新，版本 v2）**：[TASK-V4-01](TASK-V4-01.md)（doing）——记忆后端（抽象 + SQLite 向量 + 可选大后端）、Agent 全能力（服务端控制面 + 桌面/手机代理）、回响/我的行囊真实页、导航逻辑重组、演示包单独打包可导入、物理选必一第一、二章课标 9 条 + 知识树重构、题库完善；计划见 [V4-EXTENSION-PLAN-20270102](V4-EXTENSION-PLAN-20270102.md) 第三版。
- **2027-01-02 v0.1.1 修订版已发布**：提交 `49bb45d`、tag `v0.1.1`、GitHub Release https://github.com/shenqidehu/paimon-adventure-notes/releases/tag/v0.1.1（产物版本 `0.1.0-preview.20270102`）。下一步做 v4 扩展（用户 2027-01-02 10:40 澄清：记忆后端仍是目标 + 服务端 Agent 控制 + 页面重整/去预制样板内容 + 物理选必一第一、二章课标知识点与题库完善）→ [V4-EXTENSION-PLAN](V4-EXTENSION-PLAN-20270102.md)（第二版，待用户拍板）。
- **2027-01-02 上午 S3 功能补齐 + 自检自修完成**：用户 2027-01-01 18:15 反馈 v0.1 的 8 条问题（全屏黑边、演示库、UI 粗糙与概念图字眼、手机返回键、双端中文输入、大量 BUG、桌面签名），要求先完成 S3 再自检自修。已完成：服务端 S3-V 后置收口（[S3-V-FOLLOWUP-20270101](S3-V-FOLLOWUP-20270101.md)；OpenAPI 109/158/143/20）、桌面 D-09～D-18 写接口、手机 M-12/M-18/M-10/M-15/M-17 + 返回键 + JNI 输入桥、演示库扩充、响应式 Canvas 去黑边、文案清理、字体 SC face + 粗体、`widgets::button` 字号、`starmap` 缩放、桌面 IME 兜底、Authenticode 自签名。验证：pytest **3367 passed**、cargo **382 passed**、clippy/fmt/ruff/OpenAPI 通过、便携包与自动接入冒烟通过、MuMu 竖屏实测。修订候选 `0.1.0-preview.20270102`（APK 14,775,100 B SHA-256 `953c0950…`、便携 zip 25,915,710 B SHA-256 `a2aae0de…`、签名 exe 30,125,320 B）在 `dist/`，**未发布**；详见 [V0.1.1-PRERELEASE-REPORT](V0.1.1-PRERELEASE-REPORT.md)。
- **2027-01-01 晚 v0.1 预览版已发布**：用户批准 P1/P2 效果图（`docs/design/ui-p12/` → approved）并回复「PC端实测：要增加对多分辨率的支持，以及接入本地数据，发布v0.1，全量推送」，补充「先做完后再发布也行」。**P1/P2 全部落地**：手机端 M-10～M-18（q1-app 95 tests；`Q1_SCREEN=starcard|warmup|library|echo|echochain|sheet|workshop|bag|extract|ingest|review`）；电脑端 D-09～D-18（desktop 133 tests；导航 4 组 20 项；`Page::Exam` 全屏做题区；`Q1_DESKTOP_SCREEN=d09..d18`；关键态 `Q1_D11_MODAL`/`Q1_D12_DUP`/`Q1_D17_DRAWER`/`Q1_EXAM_CONFIRM`/`Q1_EXAM_ELAPSED`）。**PC 实测修复**：多分辨率（首帧按显示器逻辑尺寸自适应窗口、clamp 到屏内、最小 960×560、F11 全屏/Esc、设置页窗口尺寸+DPI+全屏按钮）；接入本地数据（启动自动探测/拉起本机服务端：便携包=内置 Python + demo-data 演示库并自动登录演示账号；仓库=`.venv` + `server/data/q1.db` 本地库，401 回退「请登录/注册」；`Q1_AUTO_LOCAL_OFF=1` 关闭）。**验证**：`cargo test --workspace` **329 passed**（android 2、q1-app 95、q1-core 76、desktop 133、q1-ui 23）、clippy/fmt 通过；服务端未改（pytest 3347 沿用）。**发布**：全量 commit + push `origin main`、tag `v0.1.0-preview`、GitHub Release 附件（APK 14,598,972 B SHA-256 `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`；Windows 便携 zip 25,680,971 B SHA-256 `f663ac1382ae03669e4c152b7d144ee0c918826f225cdfddf5ea6bd87c612678`；SHA256SUMS；RELEASE-NOTES；便携包冒烟与桌面自动接入本地冒烟均通过）。详见 [V0.1-RELEASE-REPORT](V0.1-RELEASE-REPORT.md)、[RELEASE-NOTES](../releases/RELEASE-NOTES-v0.1-preview.md) §5.9（已知边界）、[TASK-UI-P12-01](TASK-UI-P12-01.md)（done）。**下一步**：Android 真机冒烟与桌面 GUI 运行态截图；P1/P2 未接写接口/概念扩展按反馈补齐；服务端后置（rubric 回写内联、新题型 PATCH 所有权、AI 提示词注入、pending/jobs total）。
- **2027-01-01 S3 收口（任务卡 done）**：用户「开多agent完成S3」→ 5 个子代理 + Lead 整合 + S3-V 独立复核。服务端后置收口（新题型可见性、五列表全量 `total`、备份 counts 33 表、受控 AI 执行 `POST /api/v1/ai/chat` + `GET /api/v1/admin/ai/usage`；OpenAPI **107 paths / 156 operations / 141 个 422 / 20 tags**）。手机端 M-04～M-09 真实接线（本地 OpenAI 兼容问派蒙、批阅、练习、沙漏、笔记改删、回响推进；q1-app 49 tests）；桌面端 D-01/D-04～D-08 真实接线（D-01 总览、D-04 本地 AI、D-05 上传→建页→mock 识别、D-06 PATCH 校对 + 提交、D-07 把关台、D-08 批阅台；desktop 105 tests）；q1-core 75（含 `ai.rs`、`patch_raw`、`post_raw_bytes`、`notes_*`）；`cargo test --workspace` **254 passed**、clippy/fmt 通过；全量 pytest **3347 passed in 937.16s**；ruff 121 files + `gen_openapi --check` 通过。自建演示数据包 `shared/samples/demo-pack/`（16 题/13 节点/18 边/11 rubric/4 题型卡/3 新题型；`tools/demo_data/build_demo_db.py`；`test_demo_pack.py` 4 passed）。**P1/P2 效果图** `docs/design/ui-p12/`（19 页 30 图 + 30 HTML + index + README；30/30 渲染无溢出；**状态 review 待用户审批，未写生产 UI**）。**v0.1 预览候选** `dist/`（**先审后发，未发布/未打 tag**）：APK **14,078,780 B**（SHA-256 `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3`）、Windows 便携 zip **25,116,355 B**（SHA-256 `a12026a0dc00687c9124b78d39471ca15c5b9652a9d09834a9bfaa5e34ad7a89`；内置 Python 3.12.10 embeddable + 14 依赖包 + 自建演示库 + start 脚本；便携包冒烟通过：health 200、16 题、demo_member 登录、rubric 11/题型卡 4/新题型 3/节点 13）。**S3-V 独立复核**：通过（0 项必须修复；13 条建议；详见 `docs/plans/S3-V-REVIEW.md`）；验收报告 `docs/plans/S3-ACCEPTANCE-REPORT.md`；发布说明 `docs/releases/RELEASE-NOTES-v0.1-preview.md`。**下一步**：用户审批 v0.1 候选发布与 P1/P2 效果图；批准后实现 P1/P2 生产 UI、补 P0 边界与服务端后置（见验收报告 §10–§12）。本轮改动**未 commit/push**（用户未要求）。
- **2027-01-01 S3-D 进展 2/3 + 图标接入**：① 手机端 q1-app 与桌面端 desktop 的 P0 生产 UI 通过 `remote.rs` 后台线程接入真实服务端 API（登录/注册/刷新/断开、真实星图、知识总结卡、笔记按节点过滤与写入、回响待重做、新题型/选题单摘要；连接中/失败/断开回演示数据；口令仅内存、Debug 脱敏）。② 新题型接入把关台（`REVIEW_TARGETS` 6 类、迁移 `0010_review_new_question_type` 回填历史审计行并可逆 down）。③ **S3-V 独立复核**：首轮「不通过」7 项必须修复（断开/迟到事件、重连失败清数据、Debug 口令、笔记过滤、short_time、回响总数、迁移回填）→ 全部修订 → 复验**通过**。④ 验证：全量 `pytest server/tests -q -p no:cacheprovider`（TEMP=.tools/tmp）**3331 passed in 719.27s**；`cargo test --workspace` **196 passed**（android 2 / app 21 / core 64 / desktop 86 / ui 23）；clippy/fmt/ruff/gen_openapi --check 通过；Android release **13.7 MB**（含 5 密度启动图标）、desktop release **27.6 MB**（含 exe 资源/窗口/托盘图标）。⑤ 应用图标：用户提供 `派蒙的冒险笔记-图标-赛璐璐与铜版俏皮.zip`，主图标 **cel-shading-curious** 落库 `assets/icons/` 并接入 Android / Windows / 网页 favicon / README。⑥ 目录清理释放 34.5 GB（可重建产物已删；`cargo build`、`python android/build.py --release` 重建）。**S3 整卡仍 doing**：余下 M-04～M-09 / D-01 内容 / D-04～D-08 接真实接口、P1/P2 效果图审批与实现、S3-F 验收报告 + 双端 v0.1 预览候选（先审后发）、S3-Z。详见 [STATUS](STATUS.md) 交接日志。
- **2027-01-01 S3-D 进展 1（P0 已获批，UI gate 放开；手机端 P0 生产 UI 完成；S3-D 服务端完成并挂载）**：用户 2026-12-31 批准 P0 效果图（Q1 可以；Q2–Q4 Lead 自定；Q5 符合逻辑；Q6 未出图状态实现时补全并全部加动画；Q7 无所谓）。`q1-ui`（theme/motion/widgets/starmap/starfield，23 tests）+ `q1-app` 手机端 P0 九页 M-01～M-09 + Q6 未出图状态 + 设置页（12 tests；PrintWindow 截图 21 张核对；**尚未接 q1-core 真实 API，演示数据**）。`s3d-backend2` 完成 S3-D 服务端 30 路由（echo/practice/grading/selection-sheets/new-question-types）+ 迁移 0009（9 表）+ 27 tests；q1-core 64 passed。Lead 挂载 `main.py`、重生成 OpenAPI（**105 paths / 154 operations / 139 个 422 / 20 tags**）、契约测试 31 passed。`s3-desktop-ui2` 进行中（桌面 D-01～D-08）。详见 [STATUS](STATUS.md) 交接日志。
- **2026-12-31 S3 开工日主体交付（多 Agent 全部交回；待用户审 P0 效果图）**：8 个 Agents 完成——服务端 A1–A4（rubric/question_type 写接口、待审摘要/apply 预览、知识总结卡/个人笔记、AI 配置/记忆/基线、备份/恢复 HTTP/打印基础；静态 OpenAPI 124 ops / 85 paths / 110 个 422）、客户端 q1-core/Android 壳与构建/桌面壳 MVP（`cargo test --workspace` 102 passed；Android release APK 8,442,278 B；desktop exe 26,087,253 B）、P0 效果图 17 张（`docs/design/ui-p0/`，**待用户审批**）。全量 pytest 与最终数字见 [STATUS](STATUS.md) 交接日志；**生产 UI 在审批前不写**。
- **2026-12-31 S3 开工（多 Agent 并行）**：用户“S3开工，开多agent”；[TASK-S3-01](TASK-S3-01.md) 状态 todo → **doing**，新增 0.3 多 Agent 分工。**Lead 已建 Rust 基座并测试通过**（Cargo workspace；`clients/crates/q1-core|q1-ui|q1-app`；`android/` shell + `android/build.py`；`desktop/` 占位窗口；`cargo test -p q1-core -p q1-app --lib` = 3 passed，1m19s；`server/app/main.py` 加 `s3_*` 开发期容错动态挂载）。**8 个 Agents 并行中**：s3-content（S3-A1 内容/审核写接口）、s3-notes（S3-A2 知识总结卡+个人笔记/版本）、s3-ai（S3-A3 AI 配置/记忆/基线）、s3-ops（S3-A4 备份/恢复 HTTP+打印基础）、s3-ui（P0 效果图 → `docs/design/ui-p0/`，待用户审批）、s3-core（q1-core 客户端核心）、s3-android（Android 壳+build.py 验证）、s3-desktop（托盘/自启/服务管理壳）。详见 [STATUS](STATUS.md) 交接日志；**生产 UI 仍等 P0 效果图经用户审批后再写**（规范 07）。

- **2026-12-31：S3 提前启动；客户端改 Rust 自研**：用户拍板 S3 提前启动；[TASK-S3-01](TASK-S3-01.md) 建卡（todo）；V1 预览先审后发；演示数据用本地自建数据；OCR 素材开工后会发；其余按推荐方案；S3 排期估算 2026-12-31～2027-01-27，V1 预览 2027-01-28～02-03。**2026-12-31 用户追加指示：APP 架构自己写，不使用 Java 环境；前端不使用 Web、自研；先安装必要环境（Rust 为主）；命令尽量不用 pwsh。** 客户端方案：Android = Rust + egui/eframe（OpenGL ES + NativeActivity；无 Kotlin/Compose/Gradle，APK 无 classes.dex）；Windows = Rust + egui/eframe 原生 exe（无 Tauri/WebView2/Vue/TS/pywebview）；共享层 `clients/`（q1-core/q1-ui/q1-app）；Android 打包用 cargo-ndk + aapt2 + zipalign + 纯 Rust apksigner。工具链已装并验证：Rust 1.101.0（host `x86_64-pc-windows-gnu`）+ 4 个 Android targets、Android SDK（build-tools 36.1.0、platform-36、platform-tools 37.0.4）、NDK r28c（28.2.13676358）、cargo-ndk 4.1.2、apksigner 1.0.2（详见 TASK-S3-01 执行记录）。
- **2026-12-31：S2 样板内容与全链路完成**（2026-12-30 技术准备 S2-A/B + 2026-12-31 S2-C/D/V/E）：本地库 rubrics 75 approved（ch1 43、ch2 32；全部 solution+experiment 67 题覆盖 + 第二章 8 道选择/填空简版）、question_types 16（每章 8）、75 题带 rubric/question_types、15 个自建前置锚点 + 85 条 prerequisite 边（覆盖 75/75 knowledge_point 节点 100%）、教学路径 1 条已 apply、audit_logs 576；264 题仍 approved、content_hash 264/264 与基线一致；S2-V 必须修复项已修订（22 条勘误审计）并二次复验通过；全量 **3115 passed in 485.31s**；已提交推送 `origin main`（`3ad33ca`，2026-12-31）。详见 [S2 验收报告](S2-ACCEPTANCE-REPORT.md)。S2-A `tools/content_pack/` 校验/导入器（202 测试）；S2-B 4 个读接口（18 测试；静态 OpenAPI 45 paths / 63 operations / 111 schemas / 59 个 422）；备份 counts 扩展（rubrics/question_types，旧备份兼容）；`test_s2_acceptance.py` 1 条自建示例全链路；S2-C 文件处理已完成。
- **2026-12-29：S1 三周全部收口（第一周 D1～D7、第二周 W2-01、第三周 [TASK-S1-W3-01](TASK-S1-W3-01.md) 全部 done）**。迁移 0001～0004（31 表）、**59 个 HTTP 操作**、全量 **2894 passed in 340.98s**；第三周新增：备份/恢复（`server/app/backup.py` + `tools/backup_restore.py`，`q1-backup-v1`，真实本地库只读演练通过）、静态 `shared/openapi/q1-server-v1.yaml`（41 paths / 59 operations / 102 schemas + 1 response（NotFound），55 个 422 统一 `ErrorResponse`，无 `HTTPValidationError`；`tools/gen_openapi.py --check` 幂等）、`manifest.schema.json` 纳入契约测试、`contracts-v3.md` 顶部实现状态注记、P1 评测 `shared/samples/eval-p1/` + `tools/eval_p1.py`（3 case/5 题，mock 满分 / imperfect 下降）、`S1-ACCEPTANCE-REPORT.md`、`S2-PREP.md`；`ruff check` / `ruff format --check` 通过（server/app + server/tests 67 files；tools 6 files 以 `--config server/pyproject.toml`）；`tools/check_env.py` 通过 12 / 警告 1（未提交改动，预期）/ 失败 0；`check_links.py` 1068 链接 / 86 文件；`.cache/md_check.py` 136 文件 0 问题。
- **推送与工作区（2026-12-30）**：第三周成果已按用户 2026-12-29 要求推送 `origin main`：`689f44a`（`feat(server): S1 第三周收口——备份/恢复、静态 OpenAPI 59 操作与统一 422、P1 评测骨架、S1 验收报告；UI 概念稿 5 版`）+ `da3b8a2`（推送记录）。用户 2026-12-30 23:26 审核通过 UI 总体方案并指示“把所有更新推送仓库”：全部未推送更新已随 `1b7a506` 推送 `origin main`（`da3b8a2..1b7a506`，35 files changed, 5403 insertions(+), 136 deletions(-)）：2026-12-29 时间表调整 + UI 总体方案（`docs/design/ui-overall/` 10 文件）、2026-12-30 S2 任务卡（`TASK-S2-01.md`）+ 规范 08 + 内容补全包模板 + 样板范围再缩文档同步 + UI 审核通过登记；远端 HEAD `1b7a5068268a2b81a6422aff99d4d9d4dd81ef72` 与本地一致；**S2 技术准备 + S2-C/D/V/E 已随 `3ad33ca` 推送 `origin main`（`2d7281f..3ad33ca`，2026-12-31）**。工作区另有未跟踪的用户文件（`模型网管里页打不开-原因与日志-20261230 (1).txt`，非项目产物，未入库、未动）。仅本地、不入库：`corpus/`、`tools/data_prep/`、`server/data/`（本地运行库 `q1.db` 264 题 + `files/` 5 个 blob，已 gitignore）。
- **UI 总体方案已审核通过（2026-12-30 23:26）；概念稿 5 版为历史参考**：minimax-m4 子代理（DSH 任务板卡 `41dc3720-3bc1-4e86-b516-57ac53171304`，模型 `w/minimax-m4`，可递归开子代理）产出 `docs/design/ui-concepts/`——A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对；每版 `concept.md` + 自包含 `prototype.html` + `preview.png`，共用 `shared/design-tokens.md`，总览 [README.md](../design/ui-concepts/README.md)（推荐骨架 B、电脑 C+E、星图视图 A、专注模式 D；8 条待拍板）。**概念稿，历史参考**；未改生产代码/网页。**用户 2026-12-29 已决定综合方向**：A 为总体 UI 与问派蒙、手机端笔记、知识星图；B 为电脑端笔记页（不要仿书页特效）；C 采用手机端批改设计并与 E 综合完成电脑端数据处理与管理（数据上传、批改、控制中心）；D 作为刷题模式与计时器 UI；总体方案已由 minimax-m4 子代理产出（`docs/design/ui-overall/`：README、screens.md、handoff.md、index.html、design-system.css、prototype-mobile/desktop.html、preview-overall/mobile/desktop.png），**2026-12-30 23:26 经用户审核通过**；生产界面按批准方案与规范 07 逐批出效果图审批后实现。
- 真实样板（本地个人库）：物理选必一第一章 157 题 + 第二章 107 题 = **264 题** + 5 张题目图像 + sources 645 / knowledge_nodes 141 / knowledge_edges 139 / audit_logs 264；`server/data/q1.db` 与 `server/data/files`（仅本地、gitignore、不入库、不对外分发）。介绍网页 v0.4 已上线（2026-12-28，只改文字节点，星空 UI 沿用 v0.1；SHA-256 `B184C650…63D884`）。
- 报告与清单：[S1 验收报告](S1-ACCEPTANCE-REPORT.md)、[S2 准备清单](S2-PREP.md)、[第二周周报](WEEK2-REPORT.md)、[第一周周报](WEEK1-REPORT-20261231.md)。详细进度见 [STATUS.md](STATUS.md) 交接日志。

## 5 分钟必读

1. [AGENTS.md](../../AGENTS.md) —— 硬规则（密钥、网页审批、硬件时间、不自动提交等）。
2. [STATUS.md](STATUS.md) —— 当前快照、任务看板、环境事实、下一步、交接日志。
3. 本页、[S1 验收报告](S1-ACCEPTANCE-REPORT.md)、[S2 准备清单](S2-PREP.md)、[S2 任务卡 TASK-S2-01](TASK-S2-01.md)、[规范 08 内容处理标准格式](../standards/08-content-processing-format.md)、[内容补全包模板](../../shared/import-templates/content-pack-v1/README.md)、[第二周周报](WEEK2-REPORT.md)、[UI 总体方案](../design/ui-overall/README.md)（2026-12-30 23:26 审核通过）。
4. 第一至三周任务卡：D1～D7、[TASK-S1-W2-01.md](TASK-S1-W2-01.md)、[TASK-S1-W3-01.md](TASK-S1-W3-01.md)（均已完成留档；各含差异登记与遗留项）。
5. [规范总览](../standards/README.md) 与 [03 工程](../standards/03-engineering-standards.md)、[04 安全](../standards/04-security-and-privacy.md)、[05 协作](../standards/05-multi-agent-collaboration.md)、[06 开工与交接](../standards/06-session-startup-and-handoff.md)。
6. 需要时再看：[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4/6/10 节、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[AI 契约草案](../../shared/contracts-ai-v3.md)、[开工计划](PLAN-20261225-正式开工.md)（第 5 节第二周、第 7 节 S1 验收标准）。

产品与设计长文不必第一轮全读；任务卡“输入”列了具体章节。

## 第一条命令（开工自检）

```powershell
git status --short
git log --oneline -3
.\.venv\Scripts\python.exe tools/check_env.py
python tools/check_links.py
```

预期：Python 3.12.10、SQLite FTS5 可用、依赖齐全、工作区状态与 STATUS 一致。自检失败先修环境，不要跳过。

## 开发环境（已就绪）

- 项目虚拟环境 `.venv/` 已创建（已 gitignore，不入库），依赖已装好：fastapi 0.168.4、uvicorn 0.58.0、pydantic 2.14.4、pytest 9.2.0、httpx 0.29.0、jsonschema 4.26.0、ruff 0.17.8、pyyaml 6.0.2（第三周显式加入 dev 依赖，供契约测试解析 YAML 与 `tools/gen_openapi.py` 输出 YAML）；`.venv` 未装 rfc3339-validator。
- 所有 Python 命令用 `.\.venv\Scripts\python.exe`；不往系统 Python 装包。
- 依赖清单在 `server/pyproject.toml`；`.\.venv\Scripts\python.exe -m pip install -e "server[dev]"` 已执行（editable 安装 `paimon-notes-server 0.1.0`，依赖均 already satisfied，不重复下载）。
- 换机器重建：`python -m venv .venv`，再 `.\.venv\Scripts\python.exe -m pip install fastapi uvicorn pytest httpx jsonschema ruff`。

## 下一步：S3 与双端 v0.1 预览版（S3 完成后生成）

> **S3 已提前启动（2026-12-31 用户拍板）**：任务卡 [TASK-S3-01.md](TASK-S3-01.md)（**doing**；截至 2027-01-01：服务端 S3-A/S3-D 闭环与把关台完成、双端 P0 生产 UI 并接入真实 API、S3-V 复核修订通过、图标接入、全量 pytest 3331 passed；S3 2026-12-31～2027-01-27；V1 预览 2027-01-28～02-03 先审后发；APP 技术方案见任务卡 S3-01-B）。下一步计划详见 [PLAN-20261231-下一步与双端v0.1预览版.md](PLAN-20261231-下一步与双端v0.1预览版.md)（confirmed）：S3 工作包（服务端补齐、Android、Windows 控制中心、内容闭环与打印、问派蒙/AI 基础、验收）与里程碑；**双端 v0.1 预览版 = S3 验收通过后生成的版本**（Android 预览 APK + Windows 预览包 + 自建演示数据包；门禁→用户批准→GitHub Release 附件；不早于 S3 收口、不上架、不自动发布）。

1. **S2 样板内容（2026-12-30 已开工：技术准备完成；S2-C 文件处理已完成（2026-12-31，见 S2 验收报告）；2026-12-30 用户再调整：样板缩为物理选必一第一、二章——第一章动量守恒定律 157 题 + 第二章机械振动 107 题 = 264 题，本地已有；第三、四章、疑难破、增分测评卷移出 S2，以后另立任务；数学平面向量已移出一阶段样板）**（按 [TASK-S2-01.md](TASK-S2-01.md)、[S2-PREP.md](S2-PREP.md)、[规范 08](../standards/08-content-processing-format.md) 与 [roadmap v1.4](../product/roadmap-v1.4.md)）：
   - **S2a（2027-01-14～01-27）**：S2-A 内容补全包校验器/导入器（`tools/content_pack/`）；S2-B rubric/题型卡读接口 + OpenAPI；S2-C 第一章 rubric 43 题（全部 solution 32 + experiment 11）与第二章 rubric 24 题（全部 solution 16 + experiment 8）+ ≥6 道 choice/fill_blank 简版；第一章题型卡 5–8 张；审核发布首批。
   - **S2b（2027-01-28～02-17）**：第二章 rubric 补齐至 ≥30（合计 ≥73 approved）；第二章题型卡 5–10 张（每章 5–10）；新题型 5–8 个；必修一/必修二前置锚点节点 + `prerequisite` 边（每章 knowledge_point 覆盖 ≥80%，不挂必修三）；物理教学路径配置 apply；全链路演练、备份/恢复、`S2-ACCEPTANCE-REPORT.md`。
   - 验收口径：全部 solution+experiment 67 题 rubric 全覆盖；必做实验“验证动量守恒定律”“用单摆测量重力加速度”全覆盖；题型卡每章 5–10 张；新题型 5–8；校验器 0 errors；独立抽检通过；264 题仍 approved、`content_hash` 不变。
   - 账号分工（member 录入 / admin ≥2 审核，自审禁止）与每批导入前后备份；真实 P1 评测素材（3–5 页真实试卷 + 手写/公式/擦除对照，脱敏）待用户提供，不属 S2。
2. **UI 总体方案（2026-12-30 23:26 经用户审核通过）**：用户 2026-12-29 决定综合方向——A 为总体 UI 与问派蒙、手机端笔记、知识星图；B 为电脑端笔记页（不要仿书页特效）；C 采用手机端批改设计并与 E 综合完成电脑端数据处理与管理（数据上传、批改、控制中心）；D 作为刷题模式与计时器 UI；总体方案由 minimax-m4 子代理产出（`docs/design/ui-overall/`）；5 版概念稿保留为参考（[docs/design/ui-concepts/](../design/ui-concepts/README.md)）；生产界面按批准方案与规范 07 逐批出效果图审批后实现，不改网页。
3. **遗留加固**（见 [S1 验收报告](S1-ACCEPTANCE-REPORT.md) 第 9 节）：认证覆盖统一（既有 CRUD 写接口要求 Bearer）、仓储层移除 `status` 白名单、真实识别器接入评估（异步 queued job + `JobWorker`）、`assets/{id}/content` 的 OpenAPI 200 补 `response_class`、懒迁移并发/外部坏行/包级导出等。
4. 2026-12-29/30/31 全部更新已推送 `origin main`（`1b7a506` → `6eae22e` → `2d7281f` → `3ad33ca`；S2 收尾提交 `3ad33ca`）；后续改动按硬规则不自动 commit/push（用户明确要求时再推送）。**S3 已提前启动（任务卡 [TASK-S3-01.md](TASK-S3-01.md)）；下一步计划见 [PLAN-20261231-下一步与双端v0.1预览版.md](PLAN-20261231-下一步与双端v0.1预览版.md)（confirmed）：S3 工作包与里程碑；双端 v0.1 预览版（V1 预览）在 S3 验收通过后生成，先审后发**。

## 前三周已完成（留作记录）

### 第三周（2026-12-29 提前完成，计划窗口 2027-01-08～01-13，任务卡 [TASK-S1-W3-01](TASK-S1-W3-01.md)）

| 子任务 | 完成内容 | 测试 |
| --- | --- | --- |
| W3-01-A | 备份/恢复：`server/app/backup.py`（`q1-backup-v1` 备份/校验/恢复/演练）、`tools/backup_restore.py` CLI、真实库只读演练通过 | test_backup_restore 21 |
| W3-01-B | 契约补齐：静态 OpenAPI 41 paths / 59 operations + 统一 422 `ErrorResponse`、`tools/gen_openapi.py`、`manifest.schema.json` 纳入契约、`contracts-v3.md` 实现状态注记、pyyaml dev 依赖 | test_week3_contracts 31 |
| W3-01-C | P1 评测骨架：`shared/samples/eval-p1/`（3 case/5 题自建）+ `tools/eval_p1.py`（8 指标、报告不回显原文、`--self-check`） | test_eval_p1 26 |
| W3-01-D | S1 验收演练：示例数据入库→审核→发布→备份→恢复→可读；篡改拒绝与回滚；drill 只读源；`S1-ACCEPTANCE-REPORT.md`、`S2-PREP.md` | test_week3_acceptance 3 |
| W3-01-V | Verifier 独立复核（`verifier-w3`） | 见 STATUS 交接日志 |
| （并行）UI 概念稿 | minimax-m4 子代理（可递归开子代理）：`docs/design/ui-concepts/` 5 版（A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对；concept.md + prototype.html + preview.png + design-tokens.md + README）；历史参考（总体方案 2026-12-30 23:26 审核通过） | — |

### 第二周（2026-12-27～28 提前完成，计划窗口 2027-01-01～01-07，任务卡 [TASK-S1-W2-01](TASK-S1-W2-01.md)）

| 子任务 | 完成内容 | 测试 |
| --- | --- | --- |
| W2-01-A1 | 账户/会话骨架：scrypt 密码哈希、Bearer 会话（只存 token_hash）、`/auth/*`（register/login/logout/me）、`deps.get_current_user` | test_auth 95 |
| W2-01-A2 | 把关台 4 写路由改 Bearer；sources/knowledge_nodes/questions PATCH 移除 `status`（422）；既有测试更新 | 既有测试 +32（sources 266 / knowledge 495 / questions 489 / reviews 413） |
| W2-01-B | 录入管线：内容寻址资产、批次/页面/条目、MockRecognizer 可插拔、PATCH 校对/打标、提交审核（建题 pending_review + 审计）、`make_ingest_handlers` | test_ingest_api 50 |
| W2-01-C | 教学路径配置 6 路由 + 物理/数学样板 JSON；apply 幂等、审计 | test_teaching_paths 39 |
| W2-01-D | 导入模板（JSON 纯文本 + 题目图像）、校验脚本、通用导入器（`--rehash` 兼容旧口径）、自建示例包 | test_import_package 57 |
| W2-01-E | 真实第一章样板本地导入（157 题 + 5 图 + 386 出处 + 71 节点 + 70 边 + 157 审计）；周末验收 7 条；WEEK2-REPORT | test_week2_acceptance 7 |
| W2-01-V | Verifier 独立复核（见 STATUS 交接日志） | — |

### 第一周（2026-12-25～12-31，留作记录）

| 日期 | 任务卡 | 完成内容 | 测试增量 | Verifier |
| --- | --- | --- | --- | --- |
| 12-25 | [TASK-S1-D1](TASK-S1-D1.md) | 包骨架与 editable 安装；FastAPI 最小可运行（health/capabilities/统一错误格式）；SQLite WAL 连接与迁移工具（`0001_init`）；12 个 JSON Schema + OpenAPI 3.1 骨架；冒烟测试与开工日志 | 133 | 通过 |
| 12-26 | [TASK-S1-D2](TASK-S1-D2.md) | `0002_business_core` 业务 10 表 + 22 索引；`0003_ai_skeleton` AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引 | 526（+393） | 发现 7 个 TEXT 主键漏 `NOT NULL`，修复后通过 |
| 12-27 | [TASK-S1-D3](TASK-S1-D3.md) | 基础设施（errors/transaction/deps）；出处簿 `/sources*` 6 路由、许可规则、核验追加、PATCH 原子化许可校验 | 782（+256） | 首轮通过，并发 PATCH 许可窗口加固后复测通过 |
| 12-28 | [TASK-S1-D4](TASK-S1-D4.md) | 知识库 `/knowledge-nodes*` 5 路由 + `/knowledge-edges*` 5 路由；树/环/级联；教学路径 `normal/skip/pending` 与物理样例 | 1267（+485） | 通过 |
| 12-29 | [TASK-S1-D5](TASK-S1-D5.md) | 题库 `/questions*` 5 路由；SHA-256 内容哈希去重（含并发）；变式关系；AI 信息字段；严格子模型口径 | 1748（+481） | 严格口径修正后通过 |
| 12-30 | [TASK-S1-D6](TASK-S1-D6.md) | 把关台 `/reviews/*` 7 路由；`X-Actor-Id` 轻量身份、越权/自审拒绝；每次流转写 `audit_logs`；`source` 审核版本由审计链维护 | 2157（+409） | 通过 |
| 12-31 | [TASK-S1-D7](TASK-S1-D7.md) | 任务队列 `/jobs*` 5 路由 + asyncio `JobWorker`（原子认领、成功清 `error`、失败指数退避、`max_attempts` → failed、取消协作、并发认领恰一、`run_forever`）；周验收测试 10 条 + 周报 | 2533（+376） | 通过；4 项加固（tokens 上限、error 脱敏、首次并发锁、空串幂等键）复测通过 |

## 硬边界速查

- 不创建 commit/push，除非用户明确要求；2026-12-24 开工准备与文档修订两批改动已获用户明确要求推送并已推送（记录见 [STATUS.md](STATUS.md) 交接日志）。
- 不改 `website/`、`index.html`；任何 UI 先出效果图并经用户审批。
- 打印机硬件 2027-01-25 后；反代模块不进主仓库；不写密钥、个人信息、用户素材。
- 核心不装 Mem0/LangMem；S1 只落 AI 配置/提示词/记忆/基线的契约与表骨架，不做完整功能。
- 新依赖先写进 `server/pyproject.toml` 并说明理由；不装全局包。
- 规范/契约冲突：停止写入冲突文件，记入 STATUS“未决问题”，由 Lead 裁决。
- 并行会话的 `docs/architecture/data-preprocessing-v0.1.md`、`corpus/`、`tools/data_prep/` 不属本轮，不读 `corpus/` 内容、不触碰、不覆盖；`corpus/` 可能来自用户资料，仅本地、不得提交进公开仓库。

## 收工前必做

1. 任务卡状态改 `done`（或写清 `doing` 的进度与下一步）。
2. 更新 [STATUS.md](STATUS.md) 任务看板与“交接日志”（字段见规范 06 第 5 节）。
3. 更新 [CHANGELOG.md](../../CHANGELOG.md)（用户可见变更）。
4. 跑验证：`pytest`、`tools/check_env.py`、`python tools/check_links.py`，把真实结果写进交接。

卡住时：先看 STATUS“未决问题”；仍无解就写进交接日志并标 `blocked`，不自行扩大范围。
