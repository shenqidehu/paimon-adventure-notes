# Changelog

本项目变更记录，格式参考 Keep a Changelog；版本规则见 [docs/standards/02-documentation-and-versioning.md](docs/standards/02-documentation-and-versioning.md)。

## [Unreleased]

### Released（2027-01-02，v0.1.1 修订版；产物版本 0.1.0-preview.20270102）

- 提交 `49bb45d`（`origin main`）、tag `v0.1.1`、GitHub Release https://github.com/shenqidehu/paimon-adventure-notes/releases/tag/v0.1.1（release_id 507151602）。附件：Android arm64 APK 14,775,100 B（SHA-256 `953c0950…`）、Windows 便携 zip 25,915,710 B（SHA-256 `a2aae0de…`）、SHA256SUMS、[V0.1.1-PRERELEASE-REPORT](docs/plans/V0.1.1-PRERELEASE-REPORT.md)。

### Added（2027-01-02 上午，S3 功能补齐 + 自检自修；发布为 v0.1.1 / 0.1.0-preview.20270102）

- **服务端 S3-V 后置收口**（`docs/plans/S3-V-FOLLOWUP-20270101.md`）：新题型 PATCH 仅创建者/管理员（其他登录用户 403 `FORBIDDEN`）；`/ai/chat` 请求 `max_tokens` clamp 到路由上限/硬上限 4096、provider 并发上限（429 `AI_CONCURRENCY_LIMITED`，异常/超时也释放）、账号滑动窗口 30 次/60s（429 `AI_RATE_LIMITED` 带 `retry_after_s`）；出网 allowlist 空列表默认拒绝（409 `AI_EGRESS_BLOCKED`，回环/私网须显式列入）；执行器每次尝试整体读取 deadline（慢滴流 504）、3xx 不跟随（502，不向新主机发请求）、响应体 >4 MiB 中止（502）；备份 counts 按迁移版本区分新旧（≥0006 严格全表键、≤0004 仅核心 9 表）；17 个 cursor 分页列表统一返回 `total`，`/reviews/pending` 每项带 `submitted_by`/`submitted_by_name`；rubric 审核通过（approved/approved_with_changes）同事务回写引用题目内联 `rubric`（幂等、`version+1`、`link_content` 审计、`content_hash` 不变）；已发布提示词模板 + 项目级只读基线注入执行器 system（草稿不生效、发布/回滚即时生效、用户输入不进 system、usage 记 `prompt_version`/`baseline_version`）；`GET /api/v1/admin/users`、`PATCH /api/v1/admin/users/{user_id}`（仅 admin；最后 admin 不可降级 409 `LAST_ADMIN_FORBIDDEN`；写审计）。OpenAPI **109 paths / 158 ops / 143 个 422 / 20 tags**（`tools/gen_openapi.py` 描述数字更新为 158）。新增测试 `test_admin_users_api.py`、`test_rubric_writeback.py`、`test_s3_followup_ai.py`、`test_s3_followup_reviews.py`；全量 pytest **3367 passed**。
- **桌面端 P1/P2 写接口补齐**：D-09 新建出处；D-10 路径新建/编辑/删除；D-11 新建节点/父节点编辑；D-12 新建/编辑题目（409 重复弹窗）；D-13 新建/编辑题型卡、加入选题单；D-14 真实账号列表与改角色；D-15 新建任务（`noop` 等）；D-17 加入/移除条目、A4 预览（`/print/preview`）；D-18 交卷链路与退出确认/保留恢复。无接口能力按钮禁用并写明「暂不支持」。
- **桌面端黑边修复与响应式布局**：`Canvas` 改为铺满窗口的响应式模型（`vw/vh`，`scale=min(w/1440,h/900)`），删除画布外暗角；侧栏/顶栏/状态行/toast/弹窗/D-01～D-18 全部按 `vw/vh` 布局（`inner_x1()/inner_w()/bottom()`）；`modal_panel` 居中改 `c.vw/c.vh`。
- **手机端**：系统返回键（`Key::BrowserBack` → 关浮层 → 历史栈回退 → 首页 `ViewportCommand::Close`）；Android 中文输入 JNI `EditText` 代理（`android/src/ime_bridge.rs`，jni 0.22；`showSoftInput` + 每帧文本 diff → `Event::Text/Backspace` 注入 egui）；M-12 加入选题单真实写；M-18 提交人提前置灰（兼容 403 后置灰）；M-10/M-15 本地持久化（`Q1_DATA_DIR`）；M-17 真实「重试识别」；文案清理。
- **字体修复**：`q1_ui::theme::install_fonts` 对 `.ttc` 按族名选简体中文 face（NotoSansCJK-Regular.ttc index 2，原 index 0 为日文字形）；新增 `theme::bold` 真粗体族（`msyhbd.ttc` / NotoSansCJK-Bold，`desktop::kit::bold` 接入）；`widgets::button` 等字号下限 10pt 改为随高度等比（`clamp(3.0, …)`）修复缩放画布上文字溢出；`starmap` 节点半径/标签/pan 按 `Canvas::scale` 缩放（`StarMapView.scale`）。
- **桌面端中文输入兜底**：`desktop/src/win_ime.rs`（`ImmAssociateContextEx` 按 egui `IMEOutput` 意图切换；winit Windows 在 `SM_IMMENABLED=0` 时跳过该调用）。
- **演示库扩充**：`shared/samples/demo-pack/seed/`（教学路径 1、选题单 2/11 项、回响 12、练习 4、批阅 4、任务 5、笔记 6/7 版本、提示词 1/1、备份 1）；展示文案自然化（去「（虚构）」「自编示例」「仅用于版式演示」等）；`test_demo_pack.py` 5 passed；演示库 856,064 B。
- **电脑端代码签名**：`tools/release/sign_windows.ps1`（自签名代码签名证书，私钥仅在本机证书存储，公钥 `tools/release/q1-preview-codesign.cer` 入库）；`tools/release/build_preview.py` 默认调用并复制 `.cer` 进便携包；`USAGE_TXT` 增加代码签名说明。
- **验证**：`cargo test --workspace` **382 passed**（android 3、q1-app 111、q1-core 76、desktop 167、q1-ui 25）；clippy/fmt 通过；ruff check/format、`gen_openapi --check` 通过；便携包与桌面自动接入冒烟通过；MuMu 模拟器（x86_64 测试包）竖屏实测星图/万卷库按钮/返回键/软键盘请求/JNI 输入桥。详见 `docs/plans/V0.1.1-PRERELEASE-REPORT.md`。

### Added（2027-01-01 晚，P1/P2 生产 UI + PC 实测修复）

- **P1/P2 生产 UI（用户批准 `docs/design/ui-p12/` 后落地，TASK-UI-P12-01 done）**：手机端 M-10 星卡翻卡、M-11 热身小练、M-12 万卷库题型卡、M-13 卷轴工坊选题单只读、M-14 回响四阶链、M-15 我的行囊、M-16 拍试卷→新星点候选、M-17 手机拍照录入、M-18 待审精简决定卡（`q1-app` 95 tests；新页面 `starcard/warmup/library/echo_chain/sheet/bag/extract/ingest/review`；`q1-core` 76 tests：`PendingQuery.include_meta`、`review_decide`；`Q1_SCREEN` 新路由与预设）。电脑端 D-09～D-18 十页（`desktop` 133 tests；`views.rs`/`demo_p12.rs`/`pages/d09..d18.rs`；导航 4 组 20 项；`Page::Exam` 全屏做题区；`Q1_DESKTOP_SCREEN=d09..d18`、`Q1_D11_MODAL`/`Q1_D12_DUP`/`Q1_D17_DRAWER`/`Q1_EXAM_CONFIRM`/`Q1_EXAM_ELAPSED` 验收变量）。未接写接口与概念扩展按效果图口径置灰/演示（RELEASE-NOTES §5.9）。
- **PC 实测修复**：多分辨率（首帧按显示器逻辑尺寸自适应窗口、`clamp_size_to_monitor_size`、最小 960×560、F11 全屏/Esc、设置页显示窗口尺寸/DPI/全屏按钮、`fit_window_size` 单测）；接入本地数据（启动自动探测/拉起本机服务端：便携包内置 Python + demo-data 并自动登录演示账号；仓库 `.venv` + `server/data/q1.db` 401 回退登录提示；`local_data.rs`、`ManagedServer::spawn_with_env`、`auto_connect_local`、`Q1_AUTO_LOCAL_OFF=1`；`--help` 文案更新）。
- **发布**：`v0.1.0-preview` tag + GitHub Release 附件（APK 14,598,972 B SHA-256 `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`；Windows 便携 zip 25,680,971 B SHA-256 `f663ac1382ae03669e4c152b7d144ee0c918826f225cdfddf5ea6bd87c612678`；SHA256SUMS；RELEASE-NOTES）；`docs/plans/V0.1-RELEASE-REPORT.md`；`docs/design/ui-p12/README.md` 状态改已批准；`cargo test --workspace` 329 passed。

### Release（2027-01-01 晚，v0.1.0-preview 发布）

- 用户批准效果图并指示发布 v0.1、全量推送（补充「先做完后再发布也行」）：先完成 P1/P2 + PC 修复，再重建 APK / desktop release / 便携包并更新 SHA-256；全部改动全量 commit 并 push `origin main`；tag `v0.1.0-preview`；GitHub Release 附件。服务端未改（pytest 3347 passed 沿用）。
- 发布提交 **`c561589`**（182 files, +78,231/−2,607）；tag `v0.1.0-preview`；GitHub Release：https://github.com/shenqidehu/paimon-adventure-notes/releases/tag/v0.1.0-preview （附件：APK 14,598,972 B、Windows 便携 zip 25,680,971 B、SHA256SUMS、RELEASE-NOTES、V0.1-RELEASE-REPORT）。

### Added（2027-01-01，S3 收口：5 子代理 + Lead 整合 + S3-V 复核；v0.1 预览候选）

- **服务端后置收口**：新题型读可见性（匿名/其他成员只见 `approved`/`approved_with_changes` ∪ 本人草稿；非公开详情 404；管理员全部）；五个列表（echo items、practice/grading sessions、selection-sheets、new-question-types）返回全量 `total`（`COUNT(*)`）；备份 counts 11→33 表并兼容旧备份（`_BASE_COUNT_TABLES`）；**受控 AI 执行** `POST /api/v1/ai/chat`（Bearer 登录用户；按管理员配置的任务路由→provider；无路由/停用/缺密钥 409；OpenAI 兼容非流式；密钥只进 `Authorization`，响应/用量/审计/错误不回显；出网 allowlist、不跟重定向、禁环境代理、响应体上限 4 MiB、有限重试；错误 504/503/502/409 映射）与 `GET /api/v1/admin/ai/usage`（仅 admin；`total` + `summary` 聚合）；每次执行写 `ai_usage_logs`，失败另写 `audit_logs`（复用 `ai_provider_config`，未新增枚举/迁移）。静态 OpenAPI **107 paths / 156 operations / 141 个 422 / 20 tags**；`test_s3_ai_chat.py` 9 用例（本地 mock 不联网）、可见性/total/旧备份兼容测试；`test_demo_pack.py` 4 用例。
- **共享 q1-core**：`ai.rs`（`AiConfig`/`AiMessage`/`AiReply`/`AiRole`/`chat_completions_url`；OpenAI 兼容 `/chat/completions`；Debug 脱敏；错误 message 含密钥或密钥前后 8 字符片段时整段丢弃）；`patch_raw`、`post_raw_bytes`（资产 raw body 上传）、`notes_create/notes_update/notes_delete`；75 tests。
- **手机端 q1-app（Android，Rust）**：M-04 问派蒙接本地 OpenAI 兼容接口（浮层内配置地址/模型/Key，仅内存、Key 掩码、Debug 脱敏、清空=未配置；出网提示；上下文独立 user 消息；真实回复打字机/失败脱敏+重试/演示降级；`Q1_AI_BASE_URL/Q1_AI_MODEL/Q1_AI_KEY` 验收变量）；M-05～M-07 真实批阅（文本录入自编答卷 → grading 会话 → 逐点判分 `point_id` → 定稿 → 写回回响；无 rubric 降级）；M-08 真实练习（warmup 5 题；不足自动降级演示并提示）；M-09 沙漏小结关联练习；笔记改/删；回响「推进一阶」；`apply_remote_data` 空 nodes 清回演示（与桌面一致）；抽屉回响数用 `summary.total`；49 tests。
- **桌面端 desktop（Windows，Rust）**：D-01 真实总览（待审分布/标题摘要、任务、备份仅 admin 403 显示无权限、health/capabilities）；D-04 本地 AI 配置面板（仅内存、掩码、云端地址首次/切换需确认、错误只显示状态码+错误码、演示降级）；D-05 真实批次/新建/详情 + 资产上传（raw body）→ 建页 → mock 识别（路径输入/内置示例图、预检 422/413/415/魔数）；D-06 真实条目字段与提交审核 + 题干/答案 `PATCH` 保存校对（只发 `stem`（含原 latex/figure_refs）与 `answer`，`edited`/version+1 回填）；D-07 真实待审/类型筛选/详情+审计/决定（admin、自审 403、409 提示、archive 命令已接但无已通过列表入口恒置灰）；D-08 真实批阅会话/创建/判点/定稿/写回；105 tests。
- **自建演示数据包**：`shared/samples/demo-pack/`（16 自编题、13 节点、18 边、4 出处、11 rubric、4 题型卡、3 新题型、2 演示账号、116 审计；全部 `approved`）+ `tools/demo_data/build_demo_db.py`（导入器 + 真实 API 状态机，输出 `q1.db` + `files/`，演示库 839,680 B）+ `shared/samples/README.md`。
- **P1/P2 效果图（review，待用户审批；未写生产 UI）**：`docs/design/ui-p12/` 19 页 30 张 PNG（手机 M-10～M-18 16 张、电脑 D-09～D-18 14 张）+ 30 单页 HTML + `index.html` + `README.md`（19 条偏差口径、19 项未出图状态、6 个待拍板问题）+ `_build/`（可复现脚本，Edge headless 30/30 无溢出）。
- **v0.1 预览候选（`dist/`，gitignore；先审后发，未发布/未打 tag）**：Android APK `0.1.0-preview.20270101` arm64-v8a 14,078,780 B（Verifies v2/v3、11 entries 无 dex、zipalign OK、新图标）；Windows 便携 zip 25,116,368 B（`q1-desktop.exe` 28,345,194 B + `server/app` + Python 3.12.10 embeddable 与 14 个依赖包 + 自建演示库 + `start-demo.bat`/`start-server.bat`/`使用说明.txt`/`RELEASE-NOTES`/`LICENSE`）；便携包冒烟通过（health 200、16 题、demo_member 登录、rubric 11/题型卡 4/新题型 3/节点 13）；`tools/release/build_preview.py`；`docs/releases/RELEASE-NOTES-v0.1-preview.md`；`docs/plans/S3-ACCEPTANCE-REPORT.md`；`docs/plans/S3-V-REVIEW.md`。

### Fixed（2027-01-01，S3 收口）

- `q1-core/src/ai.rs`：错误 message 回显密钥/密钥片段时整段丢弃（只保留状态码）；`clippy` `collapsible_if` 与 `rustfmt` 修复。
- 手机端 `apply_remote_data` 在「已有真实数据 → 新 Data 空 nodes」时清回演示（与桌面一致）；回响条数改用 `summary.total` 而非页内条数。
- 桌面端 `active_batch_id`：`Data` 刷新不再把选中批次打回第一个；提交/保存/上传后保留当前条目选择。
- 桌面端 D-08 判点路径改用 `point_id`（非采分点行 id）；D-07 迟到详情按 key 丢弃；AI 错误不回显上游 message。
- 契约常量：`test_week3_contracts.py` 更新为 156 operations / 107 paths / 141 个 422 / `ai: 36`。

### Release（2027-01-01，全量文档同步 + 提交推送 `origin main`）

- 按用户「以及全量更新文档和推送」：同步 AGENTS/README/START-HERE/STATUS/TASK-S3-01/TASK-ICON-01/PLAN/产品与架构文档状态行/android·desktop·server·shared·website README；`.gitignore` 增 `/pytest-of-*/` 与 `/派蒙的冒险笔记-图标-*.zip`。
- 提交并推送 `origin main`：**`ad0957f`** `feat(s3): S3 服务端闭环与双端 Rust P0 生产 UI、真实 API 接线、把关台、图标与文档同步`（275 文件）；推送记录提交 `docs: 记录 S3 推送（ad0957f）`。zip 原件（19 MB）、用户 txt、`.tools/`、`.cache/`、`corpus/`、`server/data/`、`.venv/` 未入库。
- 文档检查：`check_links` 1328 links / 97 files；`md_check` 150 files / 0 issues；`check_env` 通过 12 / 警告 1 / 失败 0；`git diff --check` 通过。

### Added（2027-01-01，应用图标接入：用户提供图标包，主图标 cel-shading-curious）

- **来源**：用户 2027-01-01 把 `派蒙的冒险笔记-图标-赛璐璐与铜版俏皮.zip`（两版：赛璐璐 `cel-shading-curious`、铜版 `engraving-wink`，各含 16–1024 PNG、圆角方形版、favicon.ico、2048 母版）放在仓库根，作为项目图标；**主图标取 cel-shading-curious**，engraving-wink 作为备选留库未接入；`docs/design/icon/` 的 A–D 四方案未采用（TASK-ICON-01 → closed，保留历史参考）。
- **资源**：新增 `assets/icons/{cel-shading-curious,engraving-wink}/`（除 2048 母版外的全部尺寸 + favicon.ico，约 7 MB）+ `assets/icons/README.md`（两版说明、各端接入位置、声明）；派生脚本为本地 `.tools/apply_icons.py`（不入库）。
- **Android 启动图标**：`android/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png`（48/72/96/144/192）；`AndroidManifest.xml` 的 `<application>` 增 `android:icon` / `android:roundIcon` = `@mipmap/ic_launcher`；`android/build.py` 增 `RES_DIR` 处理（`aapt2 compile --dir res -o build/res-<profile>.zip`，`aapt2 link` 带入），APK 内容白名单放行 `res/` 前缀。`python android/build.py --release` → **13,710,140 B**、`APK contents OK: 11 entries, no classes.dex`、`Verifies`、zipalign OK；`aapt2 dump badging` 显示五个 `application-icon-*` 与 `application: icon='res/mipmap-mdpi-v4/ic_launcher.png'`；解包 xxxhdpi 目视确认是新图标。
- **Windows 桌面端**：新增 `desktop/src/icon_data.rs`（`APP_ICON_64_RGBA`、`TRAY_ICON_32_RGBA`，来自 icon-64/icon-32）；`desktop/src/icon.rs` 重写（`tray_icon_rgba()` 返回嵌入 32×32、`app_icon()` 返回 `egui::IconData` 64×64，替换程序化圆盘）；`desktop/src/main.rs` 加 `mod icon_data;` 与 `ViewportBuilder::with_icon(icon::app_icon())`；新增 `desktop/build.rs`（windres 把 `desktop/icons/app.rc` 编译为 COFF 并以 `cargo:rustc-link-arg` 编入，找不到 windres 只 warning）+ `desktop/icons/app.ico`（16/24/32/48/64/128/256）+ `app.rc`。验证：`cargo test -p q1-desktop` → **86 passed**（icon 单测更新）；`cargo build -p q1-desktop --release` → **27,618,203 B**，`objdump -h` 见 `.rsrc`，`ExtractAssociatedIcon` 提取到新图标；`cargo clippy -p q1-desktop --all-targets -- -D warnings`、`cargo fmt --all -- --check` 通过。**备注**：Android 自适应图标 XML 未做（传统 launcher PNG）；release 的窗口/托盘图标运行态未重拍；构建 Android 需 `TEMP`/`TMP` 指向可写目录（`.tools/tmp`）。
- **网页与 README**：根与 `website/` 增 `favicon.ico`、`icon-192.png`；`index.html` 与 `website/index.html` 的 `<head>` 加 icon / apple-touch-icon 链接（两个文件保持逐字节一致）；`README.md` 顶部加 `assets/icons/cel-shading-curious/icon-128.png`（88px）。其余网页 UI 未改。zip 原件保留在仓库根（19 MB，未纳入 git）。

### Chore（2027-01-01，项目目录清理：释放约 34.5 GB）

- 按用户指示「整理清理所有项目文件，冗余文件占的空间太大了」删除可重建/临时产物：`target/`（Cargo 构建产物 13.76 GB：debug / aarch64-linux-android / release / doc）、`.cache/ui-overall/profiles` 与 `.cache/ui-overall/edgeprofile*`、`.cache/ui-concepts/profiles|prof4`（Edge 无头截图 profile 缓存，合计 ≈15.7 GB）、`.cache/android-probe`（2.35 GB）、`pytest-of-kangqian/`（1.69 GB）、`.tools/tmp/`（1.72 GB）、`.tools/android-downloads/`（841 MB）、`.tools/mingw64.zip` / `.tools/mingw64.proxy.zip`（271 MB）、`android/build/`（535 MB）、`.tools/wire-mobile|wire-desktop|recovered`、`server/**/__pycache__`。
- 保留：`.venv`、`server/data/`（真实本地库）、`corpus/`（真实样板）、`docs/design/**` 最终设计稿、`.cache/v4dp`（OCR 预处理派生数据 970 MB，未动）、`.tools` 验收脚本与截图（清理后 33 MB）、用户图标 zip（19 MB）。`.gitignore` 增 `/pytest-of-*/`。
- 清理后 D 盘可用 **19.42 GB → 53.89 GB**（+34.5 GB）；`git status` 无跟踪文件被删（95 项改动不变）。`.pytest_cache`、`server/.pytest_cache` 两个 0 MB 目录因权限未移除（无影响）。清理后 `cargo test/build` 会重新编译，APK 用 `python android/build.py --release` 重建。

### Fixed（2027-01-01，S3-V 独立复核修订：7 项必须修复 + 注释更新）

- **S3-V 复核对服务端把关台 + 手机端接线的结论**：不通过（7 项必须修复、19 条建议）；复核确认 43 + 439 passed / q1-app 17 passed / clippy/fmt/ruff/gen_openapi --check 全过。7 项已全部修订并加回归测试；建议中未做的列入后置。
- **M1 断开不复位 / 迟到事件无守卫**：`connect_remote`/`disconnect_remote`（q1-app `clients/crates/q1-app/src/state.rs`、desktop `desktop/src/ui/state.rs`）每次换掉 `remote_handle`（旧 handle + 在途事件一并丢弃）；`disconnect_remote` 立即复位到演示（q1-app `clear_remote_data`/`reset_remote_to_demo`；desktop `clear_remote_view`/`reset_remote_local`）；q1-app `handle_remote_event` 加状态守卫（`Connected` 仅 `Connecting`、`Data/Notes/Echo` 仅 `Connected`）；页面判据改 `RemoteState::is_ready()`（`Connected && data.is_some()`，两端 `remote.rs` 新增）；`current_remote_node_id`/`real_node` 同步。
- **M2 重连/登录失败旧数据未清**：`Error` 且 `is_connecting()` → 先清真实数据再置 `Error(msg)`；`connect_remote` 起始即清真实数据（连接期间显示演示）；已连接后的单次操作失败只 toast。
- **M3 口令脱敏**：两端 `RemoteState` 去掉 `derive(Debug)`，手写 `Debug`（`password: "<redacted>"`）。
- **M4 笔记按节点过滤**：q1-app `pages/notes.rs`、desktop `pages/d03.rs` 的笔记列表按 `node_id == 当前选中节点` 过滤（与抽屉/详情计数同口径）。
- **M5 `short_time` 字节切片**：q1-app `short_time` 加 `ts.is_ascii() && ts.len() >= 16` 守卫（desktop 原本已有）。
- **M6 回响总数**：q1-app `pages/misc.rs`、desktop `pages/misc.rs` 与 `pages/d02.rs` 改用 `/echo/summary.total`（缺失回退 `echo_items.len()`）。
- **M7 迁移 0010 回填 / 可逆**：`0010_review_new_question_type.up.sql` 把 `target_type='other' AND details.target='new_question_type'` 的历史行与 down 标记行（`details.original_target_type`）归到 `new_question_type` 并移除标记键；down 把 `new_question_type` 行归并 `other` 时写 `details.original_target_type='new_question_type'`；`test_s3_gate_review.py` 迁移测试覆盖（down 后 other + 标记；在 0009 状态插入旧口径 other 行；再 up 恢复/回填/去标记）。
- **注释更新**：`api/reviews.py`、`schemas/reviews.py`、`repositories/reviews.py`、`api/s3_d.py`、`repositories/s3_d.py` 的 13→14 项 / 5→6 类 / 新题型审计 target_type 说明；`gen_openapi` 重生成并 `--check` 通过。
- **新增回归测试**：q1-app `state.rs` 4 个（断开立即复位、乱序/迟到事件忽略、连接中 Error 清旧数据、Debug 脱敏）→ q1-app **21 passed**；desktop **86 passed**。workspace **196 passed**（android 2 / app 21 / core 64 / desktop 86 / ui 23）；clippy workspace 通过；fmt 通过；desktop release **27,422,895 B**；Android release **13,578,662 B**、`Verifies`（SHA-256 `2c40ae46…`）；服务端定向（gate_review + s3_d_migration + week3_contracts + s3_d_api + reviews_api）**482 passed in 271.87s**；全量 pytest 第三次运行中。
- **事故记录**：修订注释时 PowerShell 批替换误伤 `schemas/reviews.py`（1→3）与 `repositories/s3_d.py`（审→计），已从 DSH 会话日志重放写/改调用重建原文恢复并回归；之后文本修改一律用 apply_patch。
- **S3-V 复核复验通过**：7 项必须修复逐项核对通过（43 passed；q1-app 21 + desktop 86 passed；clippy/gen_openapi --check/ruff 全过）。
- **全量 pytest 与偶发 flake 修复**：第二次全量 3331 passed（复核修复前）；第三次全量（复核修复后）**3330 passed, 1 failed**——唯一失败 `test_s3_notes_api.py::test_concurrent_patch_does_not_lose_versions` 为两个线程共用同一 `TestClient` 导致的 `sqlite3.ProgrammingError: SQLite objects created in a thread…`（第 1/2 次全量与单跑均通过）。改为每线程独立 `TestClient(client.app)`（共享同一 app）后：单测连续 6/6 passed、`test_s3_notes_api.py` 全文件 53 passed、ruff 通过；第四次全量 **3331 passed in 719.27s（0:11:59），exit=0** 全绿。
- **复核建议中未做（后置）**：`fetch_all` 失败当空值/串行 7 请求；新题型公开读未按 approved 过滤；`add_remote_echo` 无 UI 调用点；RemoteHandle Drop 不主动 logout；统计为页内条数；演示文案未替换；q1-app `apply_remote_data` 空节点语义与 desktop 未统一。

### Added（2027-01-01 中午，S3-D 进展 2：手机端接真实服务端 API + 新题型接入把关台 + 迁移 0010）

- **手机端 q1-app 接真实服务端 API（Lead）**：`clients/crates/q1-app/src/remote.rs` 后台线程（mpsc；命令 Connect/Refresh/Disconnect/CreateNote/AddEcho，事件 Connected/Data/Notes/Echo/Info/Error/Disconnected；`RemoteData`、`RemoteState`/`RemoteStatus`、`build_star_map`/`parse_node`/`items_of`/`to_redo`/`short_error`；`RemoteCommand` 不派生 Debug、口令不落日志）；`state.rs` 加 `remote`/`remote_handle`/`remote_nodes`/`settings_tab` 与 `poll_remote`/`apply_remote_data`/`connect_remote`/`disconnect_remote`/`refresh_remote`/`current_remote_node_id`/`create_remote_note`/`add_remote_echo`；`pages/misc.rs` 设置页两页签「服务端连接 / 演示开关」；`pages/home.rs` 浮卡读 `echo/summary.to_redo`、抽屉真实节点/总结卡/关联星点；`pages/notes.rs` 真实笔记列表与 POST `/notes` 写入；占位页在线显示真实回响与新题型摘要；`apply_env_overrides` 增 `Q1_REMOTE_URL`/`Q1_REMOTE_USER`/`Q1_REMOTE_PASS`/`Q1_REMOTE_REGISTER`；新增 `examples/mobile_preview.rs`（本地预览示例，验收用）。`Cargo.toml` 加 `serde_json`。`cargo test -p q1-app` → **17 passed**；真实临时服务端（8765、`.tools/wire-mobile/`）+ 自建 3 节点/2 边/2 笔记/1 题/1 回响/1 新题型，截图 6 张（`.tools/wm-*.png`）核对真实连接状态/星图/抽屉/笔记/回响。**未实测**：真实鼠标点击登录/写笔记按钮；M-05～M-09 批阅/练习仍演示数据。
- **新题型落库接入把关台（Lead）**：`reviews.REVIEW_TARGETS` + `new_question_type → new_question_types`；`ReviewTargetType` 6 项；`AuditTargetType` 14 项与 `shared/schemas/audit_log.schema.json` enum 加 `new_question_type`；`_attach_pending_meta` 新题型 title/summary 分支；`s3_d.py` 新题型审计 target_type 改 `new_question_type`；迁移 `0010_review_new_question_type.{up,down}.sql` 重建 `audit_logs` CHECK（保留旧行与两索引；down 把 new_question_type 行归并 other）；新增 `server/tests/test_s3_gate_review.py` → **6 passed**；同步 `test_reviews_api.py`（439 passed 组合）、`test_s3_d_api.py`、`test_s3_d_migration.py`；`test_week3_contracts.py` 通过；`ruff` 全量通过（115 files formatted）；`tools/gen_openapi.py` 重生成并 `--check` 通过（105 paths / 154 operations / 139 个 422 / 20 tags）。
- **客户端全量**：`TEMP`/`TMP` 指向 `.tools/tmp` 后 `cargo test --workspace` → **175 passed**（q1-android 2、q1-app 17、q1-core 64、q1-desktop 69、q1-ui 23）；`cargo clippy --workspace --all-targets -- -D warnings`、`cargo fmt --all -- --check` 通过。Android release APK 重建 **13,578,662 B**（SHA-256 `e63d6774…38539`，`Verifies`、无 classes.dex、zipalign OK）。
- **进行中**：`s3-wire-desktop2`（桌面端接真实 API）；全量 `pytest server/tests -q` 重跑（`.tools/s3e-full-pytest.log`）。
- **未完成/待办**：桌面端接线复核；手机端 M-05～M-09 接真实 `grading`/`practice` 接口（后置）；S3-V 独立复核、S3-F 验收报告 + 双端 v0.1 预览候选（先审后发）、S3-Z 收尾；未 commit/push。

### Added（2027-01-01，应用图标设计稿；待用户审批）

- **用户指令（2027-01-01）**：“为派蒙的冒险笔记设计图标”。图标属规范 07 §6 的 UI 审批范围，本轮只出设计稿与效果图，未改生产代码、介绍网页与现有托盘图标。
- **设计稿**：`docs/design/icon/`——4 个方案（A 星图笔记 / B 星芒罗盘 / C 星辰笔记 / D 羽笔星尘）× 4 变体（完整版 / 小尺寸简化版 / Android 自适应前景层 / 单色版）+ 共用自适应背景层 = 17 个 SVG 源；效果图板 `icon-board.html` 与整页 + 9 张分区截图；设计说明 `README.md`（方案对比、与现有品牌资产的衔接、用色约束、自检记录、5 条待审批问题）。任务卡 `docs/plans/TASK-ICON-01.md`（review）。
- **约束**：图形全部为原创几何与贝塞尔路径，不出现任何角色形象，不使用官方素材、图标库、字体或网络资源；用色只取设计 token，未新增主色；自适应前景层落在 66dp 安全区内并留 3dp 余量。
- **验证**：生成脚本 exit 0；Edge 无头截图 exit 0，页面自检 148 个内联 SVG / 无脚本 / 无外链 / 无重复 id / 尺寸全为正方形；逐张目视复核 16px～256px 与三种裁切。
- **待审批**：主图标方案、是否留配套、完整版取舍、Android 传统图标用哪版、托盘接入方式。导出 PNG / ICO / 自适应图标资源与各端接入不在本轮范围，批准后另立任务。

### Added（2027-01-01，S3-D 开工：P0 获批、UI gate 放开、手机端生产 UI、S3-D 服务端闭环）

- **P0 效果图获批（用户 2026-12-31）**：Q1 可以；Q2/Q3/Q4 由 Lead 自定；Q5 符合逻辑即可；**Q6 未出图状态在制作 UI 时补上、所有 UI 动画都要加上**；Q7 命名无所谓。`q1-ui::UI_IMPLEMENTATION_APPROVED = true`；`docs/design/ui-p0/README.md` 状态改为「已审批」并记录答复；`AGENTS.md` 规则 11 追加审批记录；`TASK-S3-01.md` 状态/分工更新。
- **q1-ui 自研设计系统 / 动效 / 组件 / 星图 / 星空（Lead）**：`theme.rs`（tokens 对齐 design-system.css；`install_fonts` 读系统中文字体 msyh.ttc / NotoSansCJK，不入库；`apply_style`）、`motion.rs`（缓动、`Animated01`、`breathe`/`twinkle`、`Toast`）、`widgets.rs`（按钮 5 类、卡片、胶囊、chip、圆点标签、进度线 3px 金点、得分环/计时环、沙漏线稿、星形图标、spinner、toast、paragraph_staggered、typewriter）、`starmap.rs`（节点/连线/选中星环/迷雾/跳过虚线圈/24px 命中/缩放 0.8–1.8/平移/标签显隐）、`starfield.rs`（渐变 Mesh + 光晕 + 确定性星点）。`cargo test -p q1-ui` → **23 passed**。根 `Cargo.toml` 新增 `egui = "0.38.1"`；`q1-ui/Cargo.toml` 依赖 egui。
- **q1-app 手机端 P0 生产 UI（Lead）**：`src/{lib,state,demo,canvas}.rs` + `src/pages/{mod,home,notes,grading,focus,misc}.rs`；`Q1App` 实现 `eframe::App::ui`（星空背景、390×844 等比画布、页面切换淡入+上移、16ms/250ms 重绘调度）。页面：**M-01** 星图首页（今日任务浮卡 7s 呼吸、可收起徽标、分段、图例、可点选/拖拽/滚轮星图、tabbar 金色拍）、**M-02** 星点详情抽屉（滑入、教学路径四态、知识总结卡、关联星点、三统计卡、三动作）、**M-03** 手机笔记（AI 增补 diff −/＋、写入/撤销/已应用态、空笔记态）、**M-04** 问派蒙浮层（打字机+光标、AI 已配置/未连接降级/请求失败重试、上下文 chips、建议动作）、**M-05** 拍照批改（四步流程条呼吸、取景四角标、署名打码、上传中/识别中/识别失败态）、**M-06** 批改结果总览（得分环 4/8 弧线动画、5 采分点、错因归类、建议写法、无细则降级「参考解析，非高考评分口径」）、**M-07** 逐采分点批阅（步进器 + 给 N/1/0 分、批注、错因、跳过/存这一处、全部判完生成阅笺）、**M-08** 刷题专注态（进度线 3px 金点唯一金色、四选项、草稿、交卷/退出确认）、**M-09** 冒险沙漏专注态（沙漏线稿 + 环 3px 金点 + 18:20 + 结束小结态）；设置页 7 个验收开关；P1 占位页。`apply_env_overrides`（`Q1_SCREEN` 等 16 个环境变量，仅验收/截图）。`cargo test -p q1-app` → **12 passed**。PrintWindow 截图 21 张核对（`.tools/m-*.png`，gitignored）。**未接 q1-core 真实 API（演示数据）**。
- **S3-D 服务端闭环（s3d-backend2）**：`server/app/api/s3_d.py`（`router`；30 路由，5 tags：`echo` 6 / `practice` 5 / `grading` 7 / `selection-sheets` 8 / `new-question-types` 4）、`app/schemas/s3_d.py`、`app/repositories/s3_d.py`、迁移 `0009_s3_d.{up,down}.sql`（9 表 + 14 索引：echo_items/echo_events/practice_sessions/practice_answers/grading_sessions/grading_points/selection_sheets/selection_sheet_items/new_question_types）；`test_s3_d_api.py` + `test_s3_d_migration.py` → **27 passed**。回响四阶 advance/回落/mastered、练习抽 approved 题/自动判分/交卷幂等/可选写回响、批阅 pending 定夺/finalize 409 `GRADING_PENDING_UNRESOLVED`/无 rubric 不给分/写回幂等、选题单 CRUD/条目/assemble 三分组、新题型草稿/引用校验/审计。**未做**：新题型未接把关台（审计写 `target_type="other"`）、练习错题进回响需显式 `echo_wrong:true`、未并发压测。
- **q1-core 扩展**：`api.rs` +30 方法（echo/practice/grading/selection_sheet/new_question_types）+ 5 Query 类型（`EchoItemQuery`、`PracticeSessionQuery`、`GradingSessionQuery`、`SelectionSheetQuery`、`NewQuestionTypeQuery`）；`cargo test -p q1-core` → **64 passed**；clippy 通过。
- **Lead 整合**：`server/app/main.py` 挂载 `s3_d_router`；`tools/gen_openapi.py` 20 组 / 154 操作 / 5 个新 tag，重生成 `shared/openapi/q1-server-v1.yaml` → **105 paths / 154 operations / 139 个 422 / 20 tags**，`--check` 通过；`server/tests/test_week3_contracts.py` → **31 passed**；`test_s3_d_api.py` 去掉重复挂载后 27 passed 无警告。
- **子 Agent 限流记录**：2026-12-31 深夜首轮 s3-mobile-ui / s3-desktop-ui / s3d-backend 均因 `RATE_LIMIT 429` 未产出；`s3d-backend2` 重跑成功；手机端由 Lead 亲自完成；`s3-desktop-ui2` 进行中（桌面 D-01～D-08）。
- **桌面端 P0 生产 UI（s3-desktop-ui2）**：`desktop/src/ui/{mod,state,demo,kit}.rs` + `ui/pages/{mod,d01,d02,d03,d05,d06,d07,d08,misc}.rs`；`desktop/src/main.rs` 改 `DesktopApp` 持 `ui::DesktopUi`（托盘/自启/服务/CLI 与既有 40 测试保留）；`desktop/Cargo.toml` 加 `q1-ui`、`egui`；1440×900 逻辑画布、左侧导航 15 项、顶栏、状态行、Toast、确认弹窗；**D-01～D-08 全部生产页**（控制中心、知识星图工作台（星图/知识树/批量框选/详情）、电脑端笔记页（无仿书页特效、diff、已应用可撤销）、问派蒙侧栏（380↔44px、未连接 AI 降级）、数据上传/导入（拖拽/队列/导入包/批次三层/失败回滚）、录入校对工位（人工框选/打码/只读状态/校验）、把关台（待审/详情/四动作/存疑下架置灰/置灰口径视角）、批阅台（答卷+识别文本/评分细则/我来定/批阅笺/回写/无细则降级））+ 设置页 + 6 个占位页；全部动效时间驱动、reduce_motion 直接到位；`Q1_DESKTOP_SCREEN`/`Q1_REDUCE_MOTION` 等验收环境变量；`cargo test -p q1-desktop` → **69 passed**；clippy 通过；release exe **26,679,478 B**；截图 31 张（`.tools/dsk-*.png`）。**环境说明**：本机硬件 GL 下 eframe 白屏，`target/debug|release/opengl32.dll` 用 Mesa llvmpipe（`opengl32sw.dll` 复制，gitignored，仅本机截图环境）。**未做**：1440×900 1:1 物理窗口对照；release 截图；真实鼠标点击端到端；演示动作不触达真实服务端（除健康检查）。
- **整合验证（Lead）**：`cargo test --workspace` → **170 passed**（android 2 / app 12 / core 64 / desktop 69 / ui 23）；`cargo clippy --workspace --all-targets -- -D warnings` 通过；`cargo fmt --all -- --check` 通过；`cargo build -p q1-desktop --release` 26,679,478 B；release CLI 冒烟 `--help` / `--autostart-status`（未启用）/ `--check-server`（未启动 → exit 1）正常；`ruff check` All checks passed、`ruff format --check` 114 files formatted；`tools/check_env.py` 12 通过/1 警告/0 失败；`check_links` 1325 links / 98 files；`md_check` 152 files / 0 issues；`git diff --check` exit 0。
- **未完成/待办**：把手机/桌面 UI 接 q1-core 真实 API（当前两端均为 `demo.rs` 自编演示数据）；新题型接把关台；P1/P2 页面先出效果图审批；S3-V 独立复核、S3-F 验收 + 双端 v0.1 预览候选（先审后发）、S3-Z 文档收尾；未 commit/push。

### Added（2026-12-31，S3 开工日主体交付：服务端 A1–A4 + Rust 客户端基座/核心/Android 壳/桌面壳 + P0 效果图待审）

- **用户指令（2026-12-31）**：“S3开工，开多agent”。`TASK-S3-01` doing；8 个子 Agent 并行（s3-content、s3-notes、s3-ai、s3-ops、s3-ui、s3-core、s3-android、s3-desktop），全部交回；Lead 完成基座与整合。
- **服务端 S3-A（A1–A4 主体，新增 4 模块 + 迁移 0006–0008，无 0005）**：`app/api/s3_content.py`（rubric/question_type 草稿写 4 操作；`GET /reviews/pending?include_meta=true` 返回可选 `title`/`summary`（默认仍 5 字段）；`POST /teaching-paths/{id}/apply-preview` 公开只读）；`app/api/s3_notes.py`（知识总结卡单节点/聚合/批量 3 操作 + notes/versions 8 操作；迁移 0006 notes/note_versions；按账号隔离、AI 草稿降级、版本恢复）；`app/api/s3_ai.py`（`APIRouter(tags=["ai"])` 34 路由：admin/ai 24、`/ai/baseline` 1、`/me/memories*` 9；仅 admin、密钥掩码/环境引用或 `enc:v1:` 加密（`Q1_AI_MASTER_KEY`）、提示词版本化+发布不可改（DB 触发器）、`SqliteMemoryStore`（确认/隔离/删除同步 FTS/clear+export 需 confirm）、项目级基线只读/红线不可覆盖/`REPLACE_ME` 拒绝；迁移 0007）；`app/api/s3_ops.py`（backups 4 操作：创建/列表/校验/恢复（仅 admin、`confirm="RESTORE"`、仅落受控目录、不覆盖运行库）；print 7 操作：模板/预览/任务幂等/render/cancel；58mm 384-dot 热敏位图 + ESC/POS 模拟器；启程手册/A4 模板；A4 PDF 经本机 Edge/Chromium headless，无浏览器时 `available=false`；迁移 0008 `print_jobs`）。`main.py` 收紧为严格挂载 4 个 s3_* router。S3 新增测试：s3_content 59、s3_notes 67、s3_ai 37、s3_ops 15（各自通过）。
- **契约与既有测试**：`tools/gen_openapi.py` 更新 `STATIC_DESCRIPTION` 与 `TAGS`（+`notes`、`backups`、`print`、`ai`，15 tags；rubrics/question-types 描述含草稿写）；重生成 `shared/openapi/q1-server-v1.yaml`：**85 paths / 124 operations / 110 个 422 / 15 tags**，`--check` 通过。`test_week3_contracts.py` 常量/15 组计数/`_route_group` 更新 → **31 passed**。既有测试适配：`test_backup_restore.py` 迁移版本改动态 `_all_migration_versions()`（+schema_migrations 查询断言）；`test_week1_acceptance.py`/`test_week2_acceptance.py` 的迁移往返固定为 0001–0004 历史子集（表 31/回滚序列保持原语义）；`test_s2_content_api.py` 只读断言允许 POST/PATCH 写方法；复跑 `test_backup_restore + test_week1/2_acceptance` → **38 passed in 29.97s**。
- **Rust 客户端（基座 + 三 Agent）**：根 `Cargo.toml`/`Cargo.lock`（workspace：clients/crates/q1-core、q1-ui、q1-app、android、desktop）；`q1-core`（API 客户端 reqwest 0.12 blocking + rustls-tls + serde；AppConfig；TokenStore 内存/文件（Debug 脱敏）；LocalStore；OfflineQueue（幂等/重试/脱敏/文件持久化）；**59 tests**；Android arm64 交叉编译通过；无 SQLite）；`q1-app`（占位窗口，无生产 UI）；`q1-ui`（占位，`UI_IMPLEMENTATION_APPROVED=false`；生产 UI 等 P0 效果图审批）；`android/`（`android_main` + `AndroidManifest`：`com.q1.app`/minSdk 26/targetSdk 36/`hasCode=false`/NativeActivity/`lib_name=q1_android`/`hardwareAccelerated`；`build.py`：cargo-ndk → aapt2 → zipfile STORED → zipalign -P16 → 纯 Rust apksigner（PKCS#12）→ verify，版本覆盖/白名单自检/profile 防呆/RUSTFLAGS 路径脱敏；**debug APK 167,580,070 B；release APK 8,442,278 B**（v2/v3 true，无 classes.dex，zipalign 通过；`adb devices` 为空→真机未验）；`desktop/`（tray-icon 0.29 托盘、HKCU Run 自启、HTTP health 探测、`--start-server` 管理子进程、CLI；**40 tests**；release exe 26,087,253 B；托盘菜单未人工点击、未拉真实 uvicorn）。`cargo test --workspace` → **exit 0，102 passed**；q1-app clippy 常量断言修掉、q1-ui 未用 egui 依赖清掉。
- **P0 效果图（s3-ui，`docs/design/ui-p0/`；**待用户审批**）**：手机 M-01～M-09 9 张 780×1688 + 电脑 D-01～D-08 8 张 2880×1800（@2x）、17 单页自包含 HTML、`gallery.html`、`README.md`（索引/偏差/Q1–Q7 待确认点/自检）与 `assets/`；自检 17/17 页 clipped=0/overflow=0；演示内容全自编；**审批前不用于生产 UI 实现**。
- **文档/环境检查**：`ruff check` server（app+tests）All checks passed、`ruff format --check` 109 files formatted；tools/gen_openapi.py ruff 通过；`tools/check_env.py` 通过 12/警告 1（工作区未提交）/失败 0；`tools/check_links.py` 1311 links / 96 files；`.cache/md_check.py` 150 files / 0 issues；`test_week3_contracts.py` 31 passed；`cargo test --workspace` 102 passed；最终 Android release 重构建 Verifies（8,442,278 B）/desktop release 重构建 Finished；STATUS/TASK/README/START-HERE/server/README/shared/README 已同步；`cargo clippy --workspace --all-targets -- -D warnings` 通过（4.80s）；全量 `pytest server/tests -q` → **3292 passed, 1 failed in 432.93s**（唯一失败 `server/tests/test_jobs.py::test_worker_concurrent_first_run_once_on_new_db` 的旧断言 `versions == [1,2,3,4]`；已改动态 `load_migrations()` 并单测复验 **1 passed in 0.93s**；全量复跑未重做）。
- **未完成/后置**：生产 UI（等审批）；S3-A 后置（AI usage/tool-policy/eval/config 导入导出、真实 provider/路由执行/用量写入、记忆自动提取/向量、备份 counts 未含新表、打印无后台 worker/公式/真实硬件、rubric 写不自动回写 `questions.rubric`、pending include_meta 显式）；q1-core 无 SQLite；Android 真机未验；desktop 托盘点击/真实 uvicorn/常驻托盘未做；S3-D 功能闭环、S3-V 独立复核、S3-F 验收与 V1 预览候选、S3-Z 未做；未 commit/push。

### Added（2026-12-31，S3 开工：多 Agent 并行 + Rust 客户端基座 + P0 效果图生产中）

- **用户指令（2026-12-31）**：“S3开工，开多agent”。`docs/plans/TASK-S3-01.md` 状态 todo → **doing**；新增“0.3 多 Agent 开工分工”（8 个并行任务、写范围、迁移编号 0005–0008 分配、共享文件只读、路由/测试约定）。
- **Lead 建 Rust 客户端基座（2026-12-31 客户端改 Rust 自研的落地）**：根 `Cargo.toml`（workspace members：`clients/crates/q1-core`、`clients/crates/q1-ui`、`clients/crates/q1-app`、`android`、`desktop`；workspace 依赖 eframe 0.38.1/egui 0.38.1/glow/android-native-activity/winit 0.30/android_logger 0.15/serde/serde_json）+ `Cargo.lock`；`clients/crates/q1-core`（产品常量、`normalize_base_url`、2 测试）；`clients/crates/q1-ui`（仅 `UI_IMPLEMENTATION_APPROVED=false` 占位，无样式/页面，生产 UI 等 P0 效果图审批）；`clients/crates/q1-app`（`Q1App` 占位窗口 + 1 测试）；`android/`（Cargo.toml、`src/lib.rs` 的 `android_main` 入口、`AndroidManifest.xml`：`com.q1.app`、minSdk 26、targetSdk 36、`hasCode=false`、`android.app.NativeActivity`、`lib_name=q1_android`、INTERNET 权限）；`android/build.py`（cargo-ndk → aapt2 link → zipfile STORED 写 .so → zipalign -f -P 16 4 → 纯 Rust apksigner 用 PKCS#12 keystore 签名 → verify；自动发现 SDK/NDK/build-tools/platform；首次本地生成预览 keystore 到 gitignored `android/keystore/`，密码仅本机文件/环境变量、不打印）；`desktop/`（Cargo.toml、src/main.rs 占位窗口 1200×800）；`.gitignore` 增 `/target/`、`**/target/`、`android/keystore/`、`*.p12`。
- **基座验证（Lead）**：`cargo test -p q1-core -p q1-app --lib` → `Finished test profile [unoptimized + debuginfo] target(s) in 1m 19s`；q1-core 2 passed、q1-app 1 passed；exit=0（`.tools/s3-base-test.log`）。`python android/build.py`（debug/release）验证由 s3-android 进行中；desktop release/托盘/自启/服务管理验证由 s3-desktop 进行中。
- **多 Agent 并行（2026-12-31 启动，8 个）**：`s3-content`（S3-A1 rubric/question_type 草稿写接口、待审摘要、教学路径 apply 预览）、`s3-notes`（S3-A2 知识总结卡正文/聚合、个人笔记与版本）、`s3-ai`（S3-A3 AI 配置/提示词版本/记忆/基线基础）、`s3-ops`（S3-A4 备份/恢复 HTTP、打印任务/热敏位图/ESC-POS 模拟器）、`s3-ui`（P0 手机 M-01～M-09 + 电脑 D-01～D-08 效果图 → `docs/design/ui-p0/`，交用户审批）、`s3-core`（q1-core API 客户端/配置/离线队列/测试）、`s3-android`（android/** 壳与 build.py 验证、只读 adb 探测）、`s3-desktop`（desktop/** 托盘/开机自启/本地服务管理/CLI）。
- **Lead 服务端入口改动**：`server/app/main.py` 增加开发期容错的 `s3_*` 路由动态挂载（`s3_content`、`s3_notes`、`s3_ai`、`s3_ops`；各自 `app/api/s3_*.py` 暴露 `router`）；验收前收紧为严格导入。**尚未**：重生成 OpenAPI、更新 `test_week3_contracts.py` 常量（待 S3-A 子任务完成后 Lead 统一做并跑全量 pytest）；本轮未 commit/push、未改真实库 `server/data/`。

### Changed（2026-12-31，客户端技术栈改 Rust 自研 + 工具链安装；用户指示：APP 架构自己写、不使用 Java 环境、前端不使用 Web、自研、先装环境（Rust 为主）、命令尽量不用 pwsh）

- **用户指示（2026-12-31）**：“改成APP架构自己写，不使用JAVA环境，先安装必要环境（rust为主）”“前端不使用web，自研”“以后命令也尽量不用 pwsh”。
- **客户端改 Rust 自研（自研 UI；无 Java、无 Web 前端）**：Android = Rust（edition 2024）+ egui/eframe 0.38（glow/OpenGL ES，android-native-activity）+ 自研设计系统/组件/页面/状态；NativeActivity 入口，`hasCode=false`、APK 无 classes.dex；Windows = Rust + egui/eframe（wgpu/glow）+ 自研 UI 的原生 exe；共享层 `clients/crates/q1-core`、`q1-ui`、`q1-app`；网络 reqwest（rustls）+ serde，本地 rusqlite，tokio/自研队列，托盘 tray-icon。**不用 Kotlin/Jetpack Compose/Gradle/JDK/Android Studio/cmdline-tools；不用 Tauri/WebView2/Vue/Vite/TypeScript/pywebview/Node 构建链；无 HTML/CSS/JS 前端。** Android 构建 = `cargo-ndk` + NDK r28c + `aapt2.exe`/`zipalign.exe`（build-tools 36.1.0）+ 纯 Rust `apksigner` 1.0.2；`python android/build.py` 一条龙（待建）。
- **工具链安装（Lead，2026-12-31，用户要求“先安装必要环境（Rust 为主）”）**：
  - Rust：rustup-init 安装 `stable-x86_64-pc-windows-gnu` **1.101.0 (2026-12-24)**（默认 profile；GNU host 自带链接器；用户 PATH 追加 `%USERPROFILE%\.cargo\bin`）；rustup 用户目录 `C:\Users\kangq\.cargo` / `.rustup`；Android targets 4 个：`aarch64-linux-android`、`armv7-linux-androideabi`、`x86_64-linux-android`、`i686-linux-android`。
  - Windows GNU 链接补充：Rust `rust-mingw` self-contained 的 `dlltool.exe` 缺 `as.exe`（调用报 `CreateProcess`），改安装 **winlibs MinGW-w64 GCC 16.2.0（msvcrt，r3）** 到 `C:\Users\kangq\.local\mingw64`，用户 PATH 前插 `%USERPROFILE%\.local\mingw64\bin`（提供 gcc/as/dlltool/ld）。
  - Android SDK（`C:\Users\kangq\AppData\Local\Android\Sdk`，用户环境变量 ANDROID_HOME / ANDROID_SDK_ROOT / ANDROID_NDK_HOME / ANDROID_NDK_ROOT 已设；用户 PATH 加 `platform-tools`、`build-tools\36.1.0`）：build-tools **36.1.0**（aapt2 2.20-14042983 可运行）、platforms **android-36**、platform-tools **37.0.4**（adb 1.0.41）、NDK **28.2.13676358（r28c）**；下载缓存 `.tools/android-downloads/`、`.tools/mingw64.zip`（本地不入库）。
  - Cargo 工具：`cargo-ndk` **4.1.2**、`apksigner` **1.0.2**（纯 Rust AOSP apksigner 移植）；**未安装/未使用 Gradle、Kotlin、Android Studio、cmdline-tools、sdkmanager、apksigner.jar**；本机已有 JDK 17 与 Node 26 保留现状、不用于客户端构建。
- **文档同步**：TASK-S3-01（S3-01-B/C 技术方案与验收重写、工具链段、执行记录）；PLAN-20261231（confirmed-2 变更记录、S3-B/C 行、构建环境、第 4 条）；roadmap-v1.4（S3/M2/M3/技术摘要）；tech-roadmap-v1.2（0 节、图、3.2/3.3 选型表重写及零散条目；顶部注记）；requirements-v1.5 L238、design-proposal-v0.5 L480（token 共用说明）；规范 01/03（目录、命名、语言/框架表；新增 `clients/`）；AGENTS/STATUS/START-HERE/README；android/README、desktop/README。历史版本（tech-roadmap v1.0/v1.1、roadmap v1.1～v1.3、requirements v1.4、design-proposal v0.4 等）保留原文不改。
- **验证（环境探针，`.cache/android-probe/` 本地不入库；非产品代码）**：桌面 `cargo build --release --bin q1_probe_desktop` 成功（2m 58s，exe 3,911,168 字节；`timeout 3` 运行结果 `run_exit=124`，即存活 3 秒无崩溃）；Android `cargo ndk -t arm64-v8a --platform 26 -o jniLibs build --lib` 成功（dev 2m 18s，`libq1_probe.so` 162,529,272 字节）；无 Java 打包：`aapt2 link` → zipfile(STORED) 写 `.so` → `zipalign -f -P 16 4` → 纯 Rust `apksigner sign --ks q1.p12`（`--key/--cert` PEM 模式对 OpenSSL 3.5 的 PKCS#8/PKCS#1/EC 私钥均报 “Not an RSA, EC, or DSA private key”，改用 PKCS#12 keystore 成功）→ `out/q1-probe.apk` 162,554,270 字节；`apksigner verify` → `Verifies`（v2 true、v3 true、v1 false 符合 minSdk 26）；`aapt2 dump badging` → `com.q1.probe` / minSdk 26 / targetSdk 36 / launchable-activity `android.app.NativeActivity`；`dump xmltree` → `hasCode=false`；`unzip -l` 仅 `AndroidManifest.xml` + `lib/arm64-v8a/libq1_probe.so`，**无 classes.dex**；`zipalign -c -P 16 4` 通过。踩坑与解决：rustup 用官方源（rsproxy 首次 504）；GNU dlltool 缺 as.exe → winlibs MinGW-w64 GCC 16.2.0（msvcrt）到 `%USERPROFILE%\.local\mingw64` 并前插 PATH；cargo-ndk/aapt2 需 Windows 路径；openssl 需 `MSYS_NO_PATHCONV=1` 才能写对 `-subj`。文档：`check_links` 1280 links/95 files、`md_check` 147 files/0 issues、`git diff --check` exit 0。未连真机（未做 adb install）、未建产品工程、未提交未推送。
- **未做**：未写 S3 业务代码；未建 `clients/`、`android/`、`desktop/` 工程骨架；仅 `.cache/android-probe/` 环境探针（本地不入库）；未生成交付 APK；未提交未推送。

### Added（2026-12-31，S3 提前启动：TASK-S3-01 建卡 + APP 技术方案 + 下一步计划 confirmed）

- **用户拍板（2026-12-31）**：S3 提前启动；V1 预览先审后发；演示数据用本地自建数据；OCR 素材开工后会发；其余按推荐方案做；要求“现在做 S3 任务卡，再告诉我 APP 使用的技术方案”。
- **S3 任务卡 [docs/plans/TASK-S3-01.md](docs/plans/TASK-S3-01.md)**（todo）：S3 排期估算 2026-12-31～2027-01-27；V1 预览（双端 v0.1 预览版）候选/审阅/发布 2027-01-28～02-03（先审后发）。S3-01-A 服务端补齐（rubric/question_type 写接口、待审摘要、apply 预览、备份/恢复 HTTP、知识总结卡正文、个人笔记与版本）+ AI 配置/记忆/基线基础 + 打印任务/模板基础；S3-01-B Android App（Kotlin 2.x + Jetpack Compose Material 3、Navigation Compose、ViewModel+StateFlow、Hilt、Retrofit 2 + OkHttp + Kotlinx Serialization、Room + DataStore + Keystore、WorkManager、CameraX + Coil、Compose Canvas 自绘星图、JUnit/MockK/Turbine/Compose UI Test、Gradle KTS + Version Catalog + Wrapper、JDK 17、minSdk 26、targetSdk 35、预览签名；UI 总体方案手机 M-01～M-18，P0 优先）；S3-01-C Windows 控制中心（Tauri 2 + Vue 3 + Vite + TypeScript，备选 pywebview；D-01～D-18，P0 优先）；S3-01-D 功能闭环（知识星图、万卷库、卷轴工坊、回响四阶、新题型落库、批阅台、问派蒙、启程手册、热身小练/星卡/冒险沙漏、A4 PDF/系统打印/58mm 热敏模拟器）；S3-01-F 验收 + 双端 v0.1 预览版（V1 预览）候选（先审后发）；S3-01-V 独立复核；S3-01-Z 收尾。
- **下一步计划 confirmed**：`docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md` 状态 draft → confirmed；排期更新（S3 提前启动；V1 预览 2027-01-28～02-03 先审后发）；演示数据用本地自建数据；OCR 素材开工后发（到达后按 P1 接入，不阻塞）；权限口径/总体方案 §9 六条按推荐执行；`docs/product/roadmap-v1.4.md` S3 行更新为 2026-12-31～2027-01-27 + V1 预览 2027-01-28～02-03；STATUS/START-HERE/README/AGENTS 同步。
- **工具链只读检查**：JDK 17（Temurin 17.0.20）已有、Node v26.13.1 已有；Gradle/adb 不在 PATH、`ANDROID_HOME`/`ANDROID_SDK_ROOT` 未设置、`%LOCALAPPDATA%\Android\Sdk` 不存在、`cargo`/`rustc` 未安装（S3 第 1 周先装 Android SDK + Gradle Wrapper；Windows Tauri 需 Rust，不可装则切备选 pywebview 并记录）。未写 S3 代码、未装 SDK/Rust、未构建、未提交未推送。

### Added（2026-12-31，S2-C 第一、二章内容处理 + S2-D 真实本地库导入审核 + S2-V 独立复核与二次复验通过 + S2-E 收尾）

- **推送（S2 收尾）**：用户 2026-12-31 指示“完成S2收尾并推送”；提交 `3ad33ca`（`feat(s2): S2 收尾——内容补全包工具与读接口、第一二章 rubric/题型卡/前置关系、真实库导入审核与验收报告`，31 files changed, 7406 insertions(+), 76 deletions(-)）已推送 `origin main`（`2d7281f..3ad33ca`）；`git ls-remote origin refs/heads/main` = `3ad33ca85160ef58f92314b92519f0bacb15fb59` 与本地 HEAD 一致；工作区仅剩未跟踪用户文件（未动）；本地 `corpus/s2/`、`.cache/`、`server/data/` 不入库。收尾复跑全量 `pytest server/tests -q` → **3115 passed in 439.94s**；真实库只读核对 questions 264 / rubrics 75 / question_types 16 / nodes 156 / edges 224（prerequisite 85）/ sources 646 / audit_logs 576 / users 3 / teaching_paths 1 / assets 5 / figures 5，integrity ok、FK 0。
- **下一步计划与双端 v0.1 预览版规划**：新增 [docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md](docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md)（draft，待用户确认）：S3 工作包（S3-A 服务端补齐、S3-B Android、S3-C Windows 控制中心、S3-D 内容闭环与打印、S3-E 问派蒙/AI 基础、S3-F 验收）与里程碑；**双端 v0.1 预览版 = S3 验收通过后生成的版本**（Android 预览 APK + Windows 预览包 + 自建演示数据包；门禁：S3 验收通过、UI 对照、双端冒烟、数据边界、备份/恢复、用户批准；候选构建→用户批准→GitHub Release 附件；不早于 S3 收口、不上架、不自动发布、不含 V3.1–V3.4/V4 能力与真实教辅数据）。同步 STATUS/START-HERE/README/AGENTS/S2 验收报告的推送记录与下一步引用。

- **S2-C 内容处理（本地 `corpus/s2/s2-c12-20261230-01/`，gitignored、不入库；用户 2026-12-31 指示按 S2 任务卡对本地物理数据进行处理）**：12 个起草子代理分组精读 + Lead 汇总归纳，产出 q1-content-v1 内容包：rubrics **75**（第一章 43 = solution 32 + experiment 11；第二章 32 = solution 16 + experiment 8 + choice 6 + fill_blank 2；第一、二章全部 solution+experiment 67 题覆盖）、question_types **16**（每章 8）、question_links **75**（103 条题型关联）；`new-question-types.jsonl` **7** 条（ch1 4、ch2 3；验收附件不落库）；`graph/` 增量包：**15** 个自建前置锚点（必修一 6、必修二 8、初中浮力 1）+ **85** 条 prerequisite 边（锚点→章内 22、章内先修 63；第一、二章 knowledge_point 节点覆盖 **75/75 = 100%**，无必修三前置）+ 自建归纳出处 1 条，携带已有节点 83（75 kp + 6 method + 2 章节点）与已有页级出处 117（与库一致、导入 skip）；`teaching-path.json`（沿用物理样板）；`reports/{evidence.md,validation.json,qa.md}`。全部 rubric/题型卡/新题型/锚点为 AI 起草或归纳（`ai_info.generated=true`、`validated=false`，notes 注明“AI 起草，未经人工复核；依据答案册解析推导，非官方评分参考；原书未标注分值，按…赋分”）。校验：`validate_content_pack.py`（不带库与 `--db` 只读）`ok: true`、0 errors、counts 75/16/75；`validate_import_package.py graph` `ok: true`、0 errors（sources 118、knowledge_nodes 98、knowledge_edges 85）。
- **S2-D 真实本地库导入与审核（`server/data/q1.db`，仅本地）**：pre-import 备份 → 内容包 `--dry-run` → `import_content_pack.py`（imported rubrics 75、question_types 16、question_links 75、audit_logs 75、updated_questions 75）→ `import_entities.py` 导入 graph（sources +1、knowledge_nodes +15、knowledge_edges +85；skip sources 117、nodes 83）→ 幂等重跑全部 skip；本地账号 3 个（`s2_admin_01` 首位 admin、`s2_admin_02` 注册后 SQL 提升 admin 作审核人、`s2_member_01` member 作提交人；密码仅存本地 `.cache/`）；member 提交 107 目标 → admin2 审核 `approved` 107/107（rubric 75、question_type 16、锚点 15、自建出处 1；无自审；`submitted_by` 全为 member、`reviewed_by` 全为 admin2）；`audit_logs` 264 → 554（submit_review 107、approve 107、link_content 75、apply_teaching_path 1）；新建物理教学路径配置 `tp_000fd95b92b54f1db6b87ad2c697c142`（`is_default=true`，9 条 volume_rules：选必一 normal、必修第三册 skip、选必二 pending）并 apply（applied 0、unchanged 155、version 2）；API 核对：questions approved 两页 264（200+64）、75 题带 rubric 与 question_types、rubrics 75（schema 75/75）、question_types 16（schema 16/16，8+8）、draft 0、edges 224（contains 139 + prerequisite 85）、404 正常；基线逐列对比：questions 仅 `rubric`/`question_types`/`version`/`updated_at` 四列 75 题变化，**`content_hash` 264/264 与导入前基线一致**，其余字段与未关联 189 题、已有节点/出处/边/旧审计均未变；`integrity_check` ok、`foreign_key_check` 0；最终备份 `s2-post-review-20261231-01.zip`（audit_logs 576）verify ok、drill ok（`.cache/s2_drill/s2-final-20261231-02`，restored counts 与源一致、checks 全 true）、恢复库 API 与当前库代表对象全等。
- **S2-V 独立复核（两路只读子代理，非人工复核）与修订**：rubric 抽检 43/75（57.3%：全部 19 道实验题 + 21 道计算题 + 3 道选择/填空）——必须修复 1 项（某题采分点规范说明附带加速度方向写反）、一般问题 4 项；题型卡/新题型/graph 100% 复核——结构合规，必须修复 4 项（两处题型卡内容科学性/适用性错误、一处关键条件不成立、一道创新实验题误关联单摆实验卡）、一般问题若干。Lead 修订包与真实库（同步字段内容，不改 status/version/分值/哈希；追加 **22 条勘误审计**，`submitted_by=lead-s2-content`、`decision=not_applicable`；`audit_logs` 554 → 575 → 576）；两路二次复验：rubric **通过（无必须修复项）**；cards 原 4 项到位但发现修订新引入 1 项文字重复 N1 → Lead 修复 → **N1 关闭，复验通过（必须修复项 0）**。复核报告与复验原文留本地 `.cache/s2_work/verify_*.md` 与 `corpus/s2/s2-c12-20261230-01/reports/qa.md`。
- **验证**：全量 `pytest server/tests -q` → **3115 passed in 485.31s (0:08:05)**（本轮未改服务端代码/测试）；ruff check / format --check 通过（server 76 files；tools/content_pack）；`tools/gen_openapi.py --check` 通过；`tools/check_links.py` → checked 1227 relative links in 93 markdown files；`.cache/md_check.py` → markdown files 145 / issues 0；`tools/check_env.py` → 通过 12 / 警告 1 / 失败 0。
- **文档**：新增 `docs/plans/S2-ACCEPTANCE-REPORT.md`（验收口径对照、执行流水、账号与审核留痕、数据完整性、S2-V 结论、未决问题、真实输出摘要）；更新 `docs/plans/TASK-S2-01.md`（done + 执行记录）、`docs/plans/STATUS.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`docs/plans/S2-PREP.md`、`AGENTS.md`、`README.md`（摘要）。**未创建 git commit/push；本地内容包真实题目数据仅本地、不入库。**

### Added（2026-12-30，S2 技术准备：q1-content-v1 校验/导入器、rubrics/question-types 读接口、备份 counts 扩展、自建示例验收测试）

- **S2 开工（用户 2026-12-30：“现在开工，完成 S2 数据处理的前置技术准备，文件处理我会单开对话”）**：S2-C 文件处理不在本轮（待另开对话）；本轮完成 S2-A/B 与 Lead 整合。
- **S2-A 内容补全包工具**：新增 `tools/content_pack/__init__.py`、`common.py`、`validate_content_pack.py`、`import_content_pack.py`（纯标准库 + sqlite3；manifest/JSONL/字段/附加约束/只读 `--db` 引用校验；单事务 `BEGIN IMMEDIATE` 导入、幂等、`--dry-run`、冲突/断言失败整体回滚；不改 `content_hash`/`status`；写 `link_content` 审计）；`server/tests/test_content_pack.py` **202 条**；`shared/import-templates/content-pack-v1/README.md` 第 4 节补命令输出/错误码/示例需先审批说明。
- **S2-B 读接口**：新增 `server/app/schemas/{rubrics,question_types}.py`、`repositories/{rubrics,question_types}.py`、`api/{rubrics,question_types}.py`；`GET /api/v1/rubrics`（question_id/status/limit/cursor）、`GET /api/v1/rubrics/{rubric_id}`、`GET /api/v1/question-types`（status/limit/cursor）、`GET /api/v1/question-types/{question_type_id}`；公开只读，id 升序游标分页；404 `RUBRIC_NOT_FOUND`/`QUESTION_TYPE_NOT_FOUND`；响应 `RubricOut`（10 字段）/`QuestionTypeOut`（19 字段）；`server/tests/test_s2_content_api.py` **18 条**；`main.py`/`api/__init__.py` 挂载 2 个 router；`tools/gen_openapi.py` 描述/标签更新；`shared/openapi/q1-server-v1.yaml` 重生成（**45 paths / 63 operations / 111 schemas + 1 response / 59 个 422**）；`test_week3_contracts.py` 更新为 63/45/59/11 组。
- **备份/恢复**：`server/app/backup.py` `COUNT_TABLES` 加 `rubrics`/`question_types`（**11 表**；旧备份缺这两键兼容、其余键缺失仍报 `COUNTS_MISMATCH`）；`test_backup_restore.py` counts 期望更新为 11 键。
- **S2-D 自建示例验收 + G0**：新增 `server/tests/test_s2_acceptance.py` **1 条**（`sample-import` 题目审核 → `sample-content-pack` 导入 → rubric/题型卡审核 → 读接口 → 备份/校验/恢复 → 恢复库可读）；G0 真实库只读备份演练 `tools/backup_restore.py drill` → `ok: true`（counts 264/141/139/645/264/5/5）；真实库未导入内容包、未建账号（users 0）。
- **验证**：全量 `pytest server/tests -q` → **3115 passed in 365.83s**（ruff 修复后最终复跑 **3115 passed in 397.53s**；S1 2894 + S2-A 202 + S2-B 18 + S2-D 1）；`ruff check/format` 通过（server/app + server/tests 76 files；`tools/content_pack` + `tools/gen_openapi.py` 5 files）；`tools/gen_openapi.py --check` 通过。
- **文档**：`server/README.md`、`shared/README.md`、`AGENTS.md`、`README.md`、`docs/plans/{TASK-S2-01,STATUS,START-HERE,S2-PREP}.md` 同步 S2 技术准备；S2-C 文件处理待另开对话；本轮代码/文档改动未提交未推送。

### Changed（2026-12-30 23:26，UI 总体方案审核通过；全部未推送更新入库）

- **推送**：用户 2026-12-30 23:26 指示“把所有更新推送仓库”；提交 `1b7a506`（`docs: UI 总体方案审核通过（2026-12-30 23:26）；S2 任务卡、内容处理标准格式与第一、二章样板范围`，35 files changed, 5403 insertions(+), 136 deletions(-)）已推送 `origin main`（`da3b8a2..1b7a506`）；`git ls-remote origin refs/heads/main` 返回 `1b7a5068268a2b81a6422aff99d4d9d4dd81ef72`，与本地 HEAD 一致；推送后工作区仅剩一个未跟踪的用户文件（未入库、未动）；推送记录提交 `6eae22e`（`docs: 记录 UI 总体方案审核通过后的推送结果（1b7a506）`）已推送（`1b7a506..6eae22e`）；其后记录更新提交见 `git log -1`。
- **UI 总体方案审核通过**：用户 2026-12-30 23:26 回复“新的总体UI方案（12.30.23:26）审核通过，把所有更新推送仓库”。`docs/design/ui-overall/`（10 文件：README、screens.md、handoff.md、index.html、design-system.css、prototype-mobile.html、prototype-desktop.html、preview-overall.png、preview-mobile.png、preview-desktop.png）为审核通过的总体方案；状态由“待用户审批”改为“2026-12-30 23:26 经用户审核通过”，设计稿页面/标题/说明中的状态标注同步更新（仅状态文案，设计未改；preview-*.png 为审核时快照）；§9 开放问题按方案当前建议执行（如需调整另行确认）；5 版概念稿保留为历史参考；Android/Windows 生产界面按批准方案与规范 07 逐批出效果图审批后实现；介绍网页不改（仍 v0.1 星空 UI / v0.4 文案）。同步 `AGENTS.md`（目录速查/硬规则 11/文档索引）、`README.md`、`docs/plans/START-HERE.md`、`docs/plans/STATUS.md`、`docs/plans/S2-PREP.md`、`docs/plans/TASK-S2-01.md`、`docs/plans/S1-ACCEPTANCE-REPORT.md`、`docs/standards/README.md`、`docs/standards/07-brand-and-release.md`、`docs/product/roadmap-v1.4.md`、`docs/architecture/overview.md`、`docs/design/ui-concepts/README.md`。
- **本次推送内容（全部未推送更新入库）**：① 2026-12-29 时间表调整（样板改为本地物理选必一文件、数学平面向量移出一阶段样板）+ UI 综合方向与总体方案（`docs/design/ui-overall/` 10 文件）；② 2026-12-30 S2 任务卡 [TASK-S2-01.md](docs/plans/TASK-S2-01.md)（todo：S2-A/B/C/D/V/E）、规范 08 [08-content-processing-format.md](docs/standards/08-content-processing-format.md)（q1-content-v1）、`shared/import-templates/content-pack-v1/`（README、manifest.schema.json、sample-content-pack 自建示例）、样板范围再缩为物理选必一第一、二章（264 题）的文档同步；③ UI 总体方案审核通过登记（本条）。用户文件 `模型网管里页打不开-原因与日志-20261230 (1).txt` 不属项目产物，未入库、保留在工作区。

### Changed（2026-12-30，S2 任务卡建卡 + S2 样板再缩为物理选必一第一、二章 + 内容处理标准格式 q1-content-v1）

- **S2 任务卡 [TASK-S2-01.md](docs/plans/TASK-S2-01.md)（todo）**：用户 2026-12-30 指示“写 S2 任务卡，样板内容再缩为选修一第一二章，然后写一套处理的标准格式”。S2 范围 = 物理选必一第一、二章（第一章动量守恒定律 157 题 + 第二章机械振动 107 题 = 264 题，本地已有）；第三、四章、疑难破、增分测评卷移出 S2（本地文件保留只读，以后另立任务）；数学平面向量仍移出一阶段样板。子任务：S2-A 内容补全包校验器/导入器（`tools/content_pack/`）；S2-B rubric/question-types 读接口 + OpenAPI；S2-C 第一、二章内容处理（rubric 全部 solution+experiment 67 题 + 第二章 ≥6 道选择/填空 → ≥73 approved；题型卡每章 5–10 张；新题型 5–8；前置锚点节点 + prerequisite 边；教学路径）；S2-D Lead 导入审核与全链路；S2-V 独立复核；S2-E 收尾。排期沿用 S2a 2027-01-14～01-27、S2b 2027-01-28～02-17（第一、二章两批）。**未开工**：未写代码、未改本地库、未导入/审核。
- **内容处理标准格式**：新增 [规范 08](docs/standards/08-content-processing-format.md)（q1-content-v1：G0–G6 流程、批次目录、标识符、rubrics/question_types/question_links 字段与编写规则、新题型清单、prerequisite/教学路径、审核留痕、校验门禁、验收口径、自建示例）；新增 `shared/import-templates/content-pack-v1/`（README、`manifest.schema.json`、`sample-content-pack/`：2 条 rubric、1 张题型卡、2 条 question_links，全部自建，基于 `sample-import/` 的 3 道自编短题；JSON Schema 校验通过）。与 q1-import-v1 分工：新题/节点/出处走 q1-import-v1，给已有题补 rubric/题型卡/关联走 q1-content-v1。
- **文档同步**：`docs/product/roadmap-v1.4.md`（状态/日期/总路线 S2a/S2b/第 3 节/S2 表/R8/第 10/11 节）、`docs/plans/S2-PREP.md`（重写为第一、二章）、`docs/plans/START-HERE.md`、`docs/plans/STATUS.md`（任务看板 S2 + 交接日志）、`AGENTS.md`、`README.md`、`docs/plans/S1-ACCEPTANCE-REPORT.md`（S2 摘要注记）、`docs/plans/PLAN-20261225-正式开工.md`、`docs/architecture/tech-roadmap-v1.2.md`、`docs/architecture/overview.md`、`docs/standards/README.md`、`shared/README.md`、`docs/product/requirements-v1.5.md` / `design-proposal-v0.5.md`（仅进度注记，正文历史基线不改）；CHANGELOG 本条。工作区改动（含 2026-12-29 时间表调整 + UI 总体方案）**未提交、未推送**（硬规则：不自动 commit/push）。

### Changed（2026-12-29，时间表调整：样板内容改为本地已有物理选必一文件；UI 综合方向登记）

- 用户 2026-12-29 调整时间表：一阶段样板内容改为本地已有的物理选必一文件（`D:\归档\资料`：主书 117 页、答案册 89 页、疑难破 78 页、增分测评卷 25 页；本地个人库已导入第一、二章 264 题）；数学人教 A 版必修二平面向量移出一阶段样板。更新 `docs/product/roadmap-v1.4.md`（状态/日期/关联、总路线 S1 三周完成、S2a/S2b 排期、第 3 节一阶段范围、S2 表、R8、第 10/11 节）、`docs/plans/PLAN-20261225-正式开工.md`、`docs/plans/S2-PREP.md`（整篇重写为物理选必一本地文件样板）、`STATUS.md`、`START-HERE.md`、`AGENTS.md`、`README.md`、`S1-ACCEPTANCE-REPORT.md`；需求 v1.5/设计方案 v0.5 历史正文保留不改，范围以 roadmap v1.4 为准。
- UI 综合方向（用户 2026-12-29 决定）：A 为总体 UI 与问派蒙、手机端笔记、知识星图；B 为电脑端笔记页（不要仿书页特效）；C 采用手机端批改设计并与 E 综合完成电脑端数据处理与管理（数据上传、批改、控制中心）；D 作为刷题模式与计时器 UI；由 minimax-m4 子代理产出总体方案（`docs/design/ui-overall/`，任务板卡 `8a9279c2-19c1-4593-9385-0a5a7e31f64d`，**已完成**：4 个并行子代理 mobile-a/mobile-cd/desktop-b/desktop-ce + 主代理收口；11 文件：README 63KB、screens.md、handoff.md、boards-mobile-a/cd.html、boards-desktop-b/ce.html、prototype-mobile/desktop.html、preview-mobile.png 1842×5361、preview-desktop.png 1842×10792）；5 版概念稿保留为参考。
- 推送：用户 2026-12-29 要求“推送第三周成果”；提交 `689f44a`（第三周收口，47 files changed, 18557 insertions(+), 110 deletions(-)）与推送记录提交 `da3b8a2` 已推送 `origin main`（`53da504..689f44a..da3b8a2`）；远端 HEAD `da3b8a281fd6f7ba79fd9fc31f0b0c87c3ec23fe` 与本地一致；时间表调整与 UI 总体方案改动未提交未推送。

### Added（2026-12-29，S1 第三周：备份/恢复、契约补齐、P1 评测骨架、S1 验收报告与 S2 准备；UI 概念稿 5 版）

- **备份/恢复（`impl-backup`）**：`server/app/backup.py`（`BACKUP_FORMAT="q1-backup-v1"`；`create_backup` 用 SQLite 在线备份 API 生成一致快照（WAL 安全、不 checkpoint 原库）→ integrity/foreign_key/schema_migrations/counts → 收集并重算 blob 哈希 → 校验 assets/figures 引用闭合 → 写临时 ZIP（`manifest.json`、`q1.db`、`files/sha256/<前2位>/<sha256>`）→ `os.replace`；`verify_backup` 拒绝路径穿越/绝对路径/重复条目/非白名单条目，校验 manifest 字段/类型/排序、DB 与 blob 的大小/SHA-256、解出 DB 校验完整性/外键/迁移版本/引用闭合/counts；`restore_backup` 先 verify，`TARGET_EXISTS`（force=False 不写目标），force=True 先把现有 db（含 -wal/-shm）与 files 重命名为 `.pre-restore-<ts>`，再恢复，任何失败回滚原状（`ROLLBACK_FAILED` 兜底）；`drill_backup` 备份→校验→恢复到 `work_dir/restored`→核对 counts/哈希，源库/源资产只读；稳定错误码 `INVALID_BACKUP`/`MANIFEST_INVALID`/`CHECKSUM_MISMATCH`/`DB_CORRUPT`/`MISSING_ASSET`/`UNSAFE_PATH`/`COUNTS_MISMATCH`/`TARGET_EXISTS`/`TARGET_INVALID`/`SOURCE_INVALID`/`RESTORE_FAILED`/`ROLLBACK_FAILED`/`IO_ERROR`/`INVALID_ARGUMENT`/`SOURCE_MODIFIED`）；`tools/backup_restore.py`（标准库 CLI：backup/verify/restore/drill，stdout 单行 JSON，失败 exit 1）；`server/tests/test_backup_restore.py` 21 条。
- **契约补齐（`impl-contracts`）**：`shared/openapi/q1-server-v1.yaml` 由 `tools/gen_openapi.py` 从运行时 `create_app().openapi()` 生成——41 paths / 59 operations / 102 schemas + 1 response（NotFound）（OpenAPI 3.1.0），9 组路由与运行时 paths×methods、operationId、tags 一致；`server/app/main.py` 新增 `_unify_error_responses()`/`custom_openapi()`（仅改 OpenAPI 文档，不改路由行为）：静态与运行时 55 个 422 全部引用 `#/components/schemas/ErrorResponse`（`error:{code,message,details}`），移除 `HTTPValidationError`/`ValidationError` 组件；`tools/gen_openapi.py --check` 幂等；`shared/import-templates/manifest.schema.json` 纳入契约测试（元校验 + 示例 manifest 通过 + 15 个坏 manifest 被拒）；`shared/samples/teaching-paths/*.json` 通过 `TeachingPathCreate.model_validate`；`shared/contracts-v3.md` 顶部新增“实现状态（2026-12-29）”注记（+5 行，含标题与空行）（草案 §0～§8 正文未改）；`server/pyproject.toml` dev 依赖新增 `pyyaml>=6.0,<7`（`.venv` 原已有 6.0.2）；`server/tests/test_week3_contracts.py` 31 条。
- **P1 评测脚本与黄金样例骨架（`impl-eval`）**：`shared/samples/eval-p1/`（README、`cases.jsonl` 3 个自建 case/共 5 题：选择/解答/带公式与手写占位、`predictions-mock.jsonl`、`predictions-imperfect.jsonl`）；`tools/eval_p1.py`（标准库：按 id 对齐，指标 `cut_count_exact`/`cut_match`/`stem_similarity`/`stem_exact`/`latex_exact`/`answer_exact`/`handwriting_exact`/`erased_exact`；`overall` 为成功评估 case 的 macro 平均；`latency_ms`/`tokens` 总/平均；`thresholds`/`passed` 门禁卡 `stem_similarity`/`latex_exact`/`answer_exact`；缺/多/坏预测、重复 id/题号、坏阈值 → errors 并 exit 1；报告只含 id/题号/指标/差异字段名/错误码，不回显题干/答案/LaTeX/手写/`page_ref` 原文；`--self-check` 用黄金样例生成 mock 预测自检满分）；实测 mock exit 0 全 1.0、imperfect exit 1 passed false（`cut_count_exact 0.666667`、`cut_match 0.833333`、`stem_similarity 0.997268`、`latex_exact/answer_exact/handwriting_exact/erased_exact 0.666667`、`missing_question_nos=[2]`）；`server/tests/test_eval_p1.py` 26 条。真实 OCR/多模态素材待用户提供并脱敏。
- **S1 验收演练与报告（Lead）**：`server/tests/test_week3_acceptance.py` 3 条（示例数据导入→member 提交→admin 审核 approved→备份→校验→恢复到新目录→恢复库可读（approved 题、figure/content 字节一致）；篡改 blob 的备份被拒、force 恢复失败后原目标哈希不变、`TARGET_EXISTS` 不写目标；`drill_backup` 只读源）；真实本地库只读演练（`.cache/w3_drill/real-run/`）：`tools/backup_restore.py drill --db server/data/q1.db --files-dir server/data/files --work-dir .cache/w3_drill/real-run` → `ok: true`；manifest `format=q1-backup-v1`、`db sha256=1761284a1970b577…`、`size_bytes=4132864`、`files=5`、`counts={assets:5,figures:5,questions:264,sources:645,knowledge_nodes:141,knowledge_edges:139,audit_logs:264,jobs:0,users:0}`；checks `integrity_check=ok`、`foreign_key_check=ok`、`schema_migrations=[1,2,3,4]`、`db_sha256_matches_manifest=True`、`counts_match_source=True`、`counts_match_manifest=True`、`blobs_verified=5`、`blobs_match_manifest=True`、`source_unchanged=True`；恢复库只读检查 264/141/139/645/264/5/5、5 blob 哈希一致、API `GET /questions?status=approved&limit=200` 两页 200+64=264、`GET /knowledge-nodes?limit=200` 141、`GET /knowledge-edges?limit=200` 139、5 个 figure + content_url 200；源 `server/data/q1.db`（SHA-256 `531c1ba9f8d59384…`）与 `server/data/files` 未改（只读打开 WAL 库生成 0 字节 `q1.db-wal` 与 32 KB `q1.db-shm` 伴随文件，正常）。`docs/plans/S1-ACCEPTANCE-REPORT.md`（S1 验收标准 10 项逐条结论与证据、三周交付、数据资产、演练记录、契约/评测现状、遗留、S2 摘要）；`docs/plans/S2-PREP.md`（数学平面向量 + 物理选必一全册缺口、评分细则/题型卡、真实评测素材、账号分工、排期与风险）。
- **UI 概念稿（minimax-m4 子代理，DSH 任务板卡 `41dc3720-3bc1-4e86-b516-57ac53171304`，模型 `w/minimax-m4`，可递归开子代理）**：`docs/design/ui-concepts/`——README 总览（五版定位/优缺点/与 v0.1 星空风格关系/推荐顺序/8 条待拍板）+ `shared/design-tokens.md` + 5 版（A 星图导航 `a-starmap-nav`、B 冒险手账 `b-adventure-journal`、C 卷轴工坊/任务台 `c-scroll-workshop`、D 星尘极简 `d-stardust-minimal`、E 把关台与录入校对 `e-gatekeep-intake`），每版 `concept.md` + 自包含 `prototype.html`（无外链/无脚本/无 CDN）+ Edge 无头渲染 `preview.png`；推荐骨架 B、电脑 C+E、星图视图 A、专注模式 D；**概念稿待用户审批**，未改任何生产代码/网页；子代理生成预览时使用放宽权限会话调用 Edge 无头（未改源文件）。
- **推送**：用户 2026-12-29 明确“推送第三周成果”。提交 `689f44a`（`feat(server): S1 第三周收口——备份/恢复、静态 OpenAPI 59 操作与统一 422、P1 评测骨架、S1 验收报告；UI 概念稿 5 版`，47 files changed, 18557 insertions(+), 110 deletions(-)）已推送 `origin main`（`53da504..689f44a`）；`git ls-remote origin refs/heads/main` 返回 `689f44ad1d0fd2a6df2a2420518f917920fe9236`，与本地 HEAD 一致；推送后工作区干净（仅忽略目录 `corpus/`、`server/data/`、`tools/data_prep/`、`.cache/`、`.venv/` 等）。入库范围：`server/`（backup.py、main.py OpenAPI 422 统一、pyproject.toml pyyaml dev 依赖、4 个新测试文件）、`shared/`（openapi 59 操作、contracts-v3 注记、samples/eval-p1）、`tools/`（backup_restore.py、eval_p1.py、gen_openapi.py）、`docs/design/ui-concepts/`（5 版 UI 概念稿）、`docs/plans/`（W3 任务卡、S1 验收报告、S2-PREP、STATUS/START-HERE/PLAN）、`docs/architecture/`、`docs/product/design-proposal-v0.5.md`、`AGENTS.md`、`README.md`、`CHANGELOG.md`、`server/README.md`、`shared/README.md`。**未入库（仅本地、gitignore）**：`corpus/`、`tools/data_prep/`、`server/data/`（q1.db 264 题 + files 5 blob）。- **测试**：全量 `pytest server/tests -q` → **2894 passed in 340.98s**（第一周 2533 + 第二周 280 + 第三周 81：backup_restore 21、week3_contracts 31、eval_p1 26、week3_acceptance 3）；`ruff check`/`format --check` 通过（server/app + server/tests 67 files；tools 6 files 以 `--config server/pyproject.toml` 通过）；`tools/gen_openapi.py --check` 通过；`tools/check_env.py` 通过 12 / 警告 1（未提交改动，预期）/ 失败 0；`check_links.py` 1098 链接 / 86 文件；`.cache/md_check.py` 136 文件 0 问题。第三周改动**未提交、未推送**（硬规则：不自动 commit/push）。

### Added（2026-12-28，第二章「机械振动」107 题入本地库 + 介绍网页 v0.4 文案同步）

- **第二章样板导入本地个人库**（用户 2026-12-28 指示“导入新增部分并推送”）：并行数据处理会话产出第二章「机械振动」107 题（`corpus/entities/questions.jsonl` 264 行、`knowledge_nodes.jsonl` 141、`knowledge_edges.jsonl` 139、`sources.jsonl` 645、`audit_logs.jsonl` 264、`figures.jsonl` 5）。`tools/import_template/import_entities.py --entities-dir corpus/entities --root corpus --db server/data/q1.db --files-dir server/data/files --dry-run --rehash` → `ok: true, rehashed: 264`；实际导入 → `imported {sources:259, knowledge_nodes:70, knowledge_edges:69, questions:107, audit_logs:107}`、`skipped {assets:5, figures:5, sources:386, knowledge_nodes:71, knowledge_edges:70, questions:157, audit_logs:157}`、`assets_written:0`、`rehashed:107`；第二次运行全部 `skipped`（assets 5 / figures 5 / sources 645 / knowledge_nodes 141 / knowledge_edges 139 / questions 264 / audit_logs 264、`rehashed:0`，幂等）。
- **本地库现为两章合计**：`server/data/q1.db` questions **264** 全 `approved`（choice 195 / experiment 19 / fill_blank 2 / solution 48）、knowledge_nodes **141** 全 `normal`（volume 均「人教版 选择性必修第一册」）、knowledge_edges **139** 全 `contains`、sources **645**、audit_logs **264**、figures **5**、assets **5**；`PRAGMA foreign_key_check` 空、`integrity_check` ok、`content_hash` 无重复、5 个 blob 哈希/大小一致、figures 无孤儿；API `GET /questions?status=approved&limit=200` 两页 200+64=264、`GET /knowledge-nodes?limit=200` → 141、`GET /knowledge-edges?limit=200` → 139、`GET /sources` 分页正常。第一章 157 题（2026-12-28 00:16 导入）+ 第二章 107 题（00:50 左右导入）；`--rehash` 按现行 D5 口径重算旧口径 `content_hash`（157 + 107）。**仅本地、gitignore、不入库、不对外分发**；`corpus/` 原文件只读未改动。
- **介绍网页 v0.4 文案同步**（2026-12-28，用户指示“更新网页（不大改UI，无需审核）”）：只改 `website/index.html` 3 处文字节点——路线图引导句（S1 前两周已收口：59 个 HTTP 操作、2813 项离线测试通过，账户/会话、录入管线、教学路径配置与导入模板落地）、S1 里程碑（“内容底座（进行中）”“前两周已完成”、前两周成果与物理选必一前两章 264 题入本地个人库摘要）、页脚/徽章版本号（`v0.4 · 2026-12-28 文案同步`）；**星空 UI/CSS/SVG/布局/配色/动画/响应式断点沿用 v0.1，未重拍效果图（沿用 v0.3 截图）**；`website/index.html` 与根 `index.html` 同步（SHA-256 `B184C6501BE6771460D3D3DB241141C559A7A2A259F46D7C4B56A7F8CA63D884`，sections 5/5、divs 63/63 平衡）；公开网页只写进度摘要与数量，不含题干/答案/题目图像。`website/README.md` 升 v0.4 记录；`AGENTS.md` 硬规则 11、`docs/standards/07-brand-and-release.md`、`docs/standards/README.md` 记录本次用户豁免审核的 v0.4 文案同步。
- **文档**：`STATUS.md`（快照/用户资料/未决/交接日志）、`WEEK2-REPORT.md`（2.6 节新增第二章导入、第 5 节第 7 条、第 6 节复核建议处理）、`TASK-S1-W2-01.md` 执行记录、`README.md`、`START-HERE.md`、`AGENTS.md`、`server/README.md`、`shared/README.md`、`docs/architecture/overview.md`、`tech-roadmap-v1.2.md`、`docs/product/design-proposal-v0.5.md` 同步“两章 264 题已导入”“网页 v0.4”。
- **推送**（用户 2026-12-28 明确“导入新增部分并推送，记得更新网页”）：提交 `0854808`（`feat(server): S1 第二周收口——账户/会话、录入管线、教学路径配置、导入模板与验收；同步网页 v0.4 文案`，75 files changed, 16838 insertions(+), 318 deletions(-)）已推送 `origin main`（`07dc1eb..0854808`）；`git ls-remote origin refs/heads/main` 返回 `08548083a9cabeddfc89ae02d78faa7e2f006da6`，与本地 HEAD 一致。入库范围：`server/`（新模块、迁移 0004、测试）、`shared/`（import-templates、samples）、`tools/import_template/`、`website/index.html`、`index.html`、`website/README.md`、`docs/`、`AGENTS.md`、`README.md`、`CHANGELOG.md`、`server/.env.example`；**未入库（仅本地、gitignore）**：`corpus/`、`tools/data_prep/`、`server/data/`（q1.db 与 files，264 题 + 5 图）。验证：全量 `pytest server/tests -q` → 2813 passed in 286.55s；`ruff check`/`format --check` 通过（62 files + tools/import_template 3 files）；`check_env` 通过 12 / 警告 1（未提交改动，预期）/ 失败 0；`check_links` 971 链接 / 75 文件；`md_check` 125 文件 0 问题；推送前敏感扫描 0 命中；GitHub Pages 线上验证 v0.4（HTTP 200、长度 28619，命中“v0.4 文案同步”“S1 前两周（至 2026-12-28）已收口”“前两周已完成”“264 题”，不再含“v0.3 文案同步”）。推送记录提交见 `git log --oneline -1`。

### Added（2026-12-28，S1 第二周：账户/会话、录入管线、教学路径配置、导入模板与第一章样板本地导入）

- 账户/会话骨架（`impl-auth`）：`app/auth.py`（`hash_password`/`verify_password` 标准库 scrypt n=16384,r=8,p=1,dklen=32、16 字节随机盐、格式 `scrypt$16384$8$1$<salt>$<hash>`；`new_session_token`/`hash_session_token`/`extract_bearer_token`）、`schemas/auth.py`（`RegisterRequest`/`LoginRequest`/`UserOut`/`SessionOut`）、`repositories/auth.py`（`register_user` 首个用户 admin、重名 409 `USERNAME_TAKEN`、`authenticate_user`、`create_session` 只存 token_hash、`resolve_session` 未撤销未过期、`revoke_session`、`get_user`）、`api/auth.py`（`POST /auth/register` 201、`POST /auth/login` 200/401 `INVALID_CREDENTIALS`、`POST /auth/logout` 204、`GET /auth/me` 200）、`deps.get_current_user`（Bearer → 401 `UNAUTHENTICATED`）；`test_auth.py` 95 条。
- 录入管线（`impl-ingest`）：`app/storage.py` `ContentAddressedStore`（`sha256/<前2位>/<sha256>`、原子写、同大小复用、`verify`/`verify_all`）；`app/ingest/recognizers.py`（`Recognizer` Protocol、`MockRecognizer` 返回 1 条合法草稿 `stem.latex=[]`、`get_recognizer` 未知 422 `UNKNOWN_RECOGNIZER`、`register_recognizer`）；`app/ingest/handlers.py`（`make_ingest_handlers` → `ingest.recognize` handler）；`schemas/ingest.py`（资产/批次/页面/条目/识别/提交模型与 `IngestPayload`/`ItemUpdate` 严格校验）；`repositories/ingest.py`（资产/figures/批次/页面/条目 CRUD、`recognize_page` 单事务写 jobs done + recognized 条目、失败落库 failed 再抛 500 `RECOGNITION_FAILED`、`submit_item` 单事务建 draft 题→pending_review/version=2→写 `submit_review`/`pending` 审计→item submitted+question_id）；`api/ingest.py` 14 路由（`POST /assets` raw body 201/200/415/422/413、`GET /assets/{id}`、`GET /assets/{id}/content`、`GET /figures/{id}`、`/ingest/batches*`、`/ingest/pages/{id}/recognize`、`/ingest/items/{id}` PATCH 校对/打标、`/ingest/items/{id}/submit`）；`repositories/questions.py` 仅追加 `create_question_in_transaction`；`test_ingest_api.py` 50 条。
- 教学路径配置（`impl-teaching`）：`schemas/teaching_paths.py`、`repositories/teaching_paths.py`（create/get/list/update/delete/apply；`is_default` 同 subject+stage 互斥；apply 按 volume_rules 再 node_overrides 更新节点 `teaching_path`/`teaching_path_note`/version，写 `apply_teaching_path` 审计，重复 apply 幂等）、`api/teaching_paths.py` 6 路由（`POST/GET /teaching-paths`、`GET/PATCH/DELETE /teaching-paths/{id}`、`POST /teaching-paths/{id}/apply`）；样板 `shared/samples/teaching-paths/physics-senior.json`（必修三 `skip`、选必一 `normal`、选必二 `pending`）与 `math-senior.json`（必修第二册平面向量 `normal`）；`test_teaching_paths.py` 39 条。
- 导入模板与通用导入器（`impl-import`）：`shared/import-templates/README.md`、`manifest.schema.json`（`q1-import-v1`）、自建 `sample-import/`（3 出处/4 节点/3 关系/3 题/1 张自建 PNG/1 figure）；`tools/import_template/validate_import_package.py`（标准库校验 manifest/JSONL/字段枚举/引用闭合/现行 content_hash/图像 sha256+size，输出 JSON 报告）；`tools/import_template/import_entities.py`（`--package` 或 `--entities-dir --root`、`--db`、`--files-dir`、`--dry-run`、`--rehash`；单事务导入 assets→figures→sources→knowledge_nodes 拓扑→knowledge_edges→questions→audit_logs；幂等；同 id 内容不同报 `CONFLICT_EXISTING_ROW` 整体回滚；`--rehash` 按现行 D5 口径重算旧口径题，默认关闭仍严格报 `CONTENT_HASH_MISMATCH`，重算重复报 `DUPLICATE_CONTENT_HASH`）；`test_import_package.py` 57 条。
- 迁移 `0004_week2_pipeline`（up/down）：新增 `assets`、`figures`、`ingest_batches`、`ingest_pages`、`ingest_items`、`teaching_paths` 6 表 + 13 索引；默认注册表 0001→0004 共 31 表。
- 真实第一章样板本地导入（Lead）：用户指定 `corpus/entities/questions.jsonl`（157 题）＋配套 sources 386 / knowledge_nodes 71 / knowledge_edges 70 / audit_logs 157 / figures 5 与 5 张题目图像；`import_entities.py --entities-dir corpus/entities --root corpus --db server/data/q1.db --files-dir server/data/files --rehash` → `imported {assets:5, figures:5, sources:386, knowledge_nodes:71, knowledge_edges:70, questions:157, audit_logs:157}`、`rehashed:157`；第二次全部 skipped；仅本地、gitignore、不入库。旧口径 content_hash（`stem` 纯文本、无 `question_form`）按现行 D5 口径重算入库。
- 周末验收（Lead）：`server/tests/test_week2_acceptance.py` 7 条（迁移 0004 往返、账户/会话与无明文密码/令牌、上传→识别→校对/打标→提交→审核 approved 全链路、手动录入与自审/越权/401、三实体 PATCH status 422、教学路径样板 apply 幂等、示例导入包校验→导入→API→审核发布）；周报 `docs/plans/WEEK2-REPORT.md`；任务卡 `docs/plans/TASK-S1-W2-01.md`。
- 测试：全量 `pytest server/tests -q` → **2813 passed**（第一周 2533 + A2 既有测试新增 32 + 第二周新文件 248）；`ruff check`/`format --check` 通过（62 files + tools/import_template 3 files）。

### Changed（2026-12-28，第二周：把关台换 Bearer、三实体 PATCH 收紧 `status`）

- `api/reviews.py` 四个写路由（submit/decide/archive/withdraw）改用 `Depends(get_current_user)`（`Authorization: Bearer <token>`）并以 `user["id"]` 作为 `actor_id`，移除 `X-Actor-Id` 轻量头；读路由保持公开。审计 `submitted_by`/`reviewed_by` 仍为 users.id；member 越权 403、自审 403 `SELF_REVIEW_FORBIDDEN`、状态机 409 不变。
- `schemas/sources.py`、`schemas/knowledge.py`、`schemas/questions.py` 的 Update 模型移除 `status`：PATCH 带 `status` 一律 422 `VALIDATION_ERROR` 且不落库；状态只能经把关台流转。POST/GET/列表过滤不变；`usage_scope=global` 许可校验仍以当前行 status 为准。
- 既有测试同步：`test_reviews_api.py`/`test_week1_acceptance.py` 改 Bearer（`seed_user` 同时写入确定性会话）；`test_sources_api.py`/`test_knowledge_api.py`/`test_questions_api.py` 用夹具直接 SQL 置状态准备许可/过滤数据，原 PATCH status 用例改为断言 422 且整行不变（分别 266/495/489 条，合计 +32）；`test_week1_acceptance.py` 迁移断言扩展为 0001→0004、31 表、回滚 4/3/2/1/None；`test_jobs.py` 并发首次迁移断言改 `[1,2,3,4]`。
- `config.py`：`Settings` 新增 `files_dir`（`Q1_FILES_DIR`，默认 `server/data/files`）、`max_upload_bytes`（`Q1_MAX_UPLOAD_BYTES`，默认 20 MiB、上限 100 MiB）、`session_ttl_hours`（`Q1_SESSION_TTL_HOURS`，默认 720、上限 8760）；`conftest.py` 的 `Q1_ENV_VARS` 同步增加三项。
- `api/__init__.py`/`main.py` 挂载 `auth_router`、`ingest_router`、`teaching_paths_router`（新增 24 个 HTTP 操作，合计 59）。

### Changed（2026-12-31，全量文档更新：三路 Agent 并行）

- 第一周收口后按用户“开agent全量更新文档”，三路文档 Agent 并行更新 32 个现行文档（入口/规范 9 个：`AGENTS.md`、`README.md`、`docs/standards/README.md` 与 01/03/04/05/06/07；架构/产品/ADR 14 个：`docs/architecture/overview.md`、`tech-roadmap-v1.2.md`、`docs/product/requirements-v1.5.md`、`design-proposal-v0.5.md`、`roadmap-v1.4.md`、9 个 ADR；模块/契约/研究 7 个：`shared/README.md`、`android/`/`desktop/`/`firmware/`/`website/` README、`docs/research/authoritative-sources-v0.1.md`、`server/README.md` 小修）+ Lead 修正 `START-HERE.md`/`WEEK1-REPORT-20261231.md` 残留的未推送旧状态并更新台账。
- 统一口径：2026-12-31 S1 第一周收口（D1～D7 done、全量 2533 passed、已推送 `0a5b030`/`dd1580e`、第二周待开工）；只更新状态/进度/实现现状/索引/命令/注记，不改需求、设计、ADR 决策语义与硬规则；历史版本文档未动；未读/未改 `corpus/`、`tools/data_prep/`、`data-preprocessing-v0.1.md`。
- 推送：用户回复“推送”；提交 `30b265b`（`docs: 全量更新第一周收口后的现行文档（三路 Agent）`，34 files changed, 278 insertions(+), 79 deletions(-)）已推送 `origin main`（`dd1580e..30b265b`）；`git ls-remote origin refs/heads/main` 返回 `30b265b84433f94898ee7f36d9eaae931a068741`。无代码/测试/schema 改动；`check_links` 916 链接/72 文件、`md_check` 76 文件 0 问题、`check_env` 12/1/0、`ruff check`/`format --check` 通过。

### Changed（2026-12-31，第一周推送记录）

- 用户明确要求“全部推送”：提交 `0a5b030`（`feat(server): S1 第一周开工——服务端骨架、契约、数据库迁移与五组业务 API`，81 files changed, 36080 insertions(+), 84 deletions(-)）已推送 `origin main`（`2e02f7f..0a5b030`）；`git ls-remote origin refs/heads/main` 返回 `0a5b030c63c5085acce74a6bfb94eb2b42c24e6e`。
- 入库范围：`server/`、`shared/`、`docs/plans/`（D1～D7 任务卡、第一周周报、STATUS、PLAN、START-HERE）、`docs/architecture/data-preprocessing-v0.1.md`（并行会话的 V4 数据处理方案草案；本机路径脱敏为 `<资料根目录>`/`<工作目录>`/`<仓库根>` 占位符后入库）、`README.md`（并行会话的索引行）、`CHANGELOG.md`、`.gitignore`。
- **未入库（仅本地）**：`corpus/`、`tools/data_prep/`（V4 数据处理试点产物，含用户资料派生内容/本机路径，按硬规则 5 与规范 04 不进入公开仓库；已加入 `.gitignore`）。推送记录提交见 `git log --oneline -1`。

### Added（2026-12-31，S1 第七天：任务队列骨架、AI 契约/表骨架校验、周验收 D7）

- 任务队列骨架：`app/schemas/jobs.py`（`JobStatus`、`JobCreate`、`JobOut` 15 字段、`JobListOut`）、`app/repositories/jobs.py`（`JOB_COLUMNS`、`job_`+uuid4、`create_job` 幂等键单事务查重、`claim_next_job` 原子认领、`mark_done`（成功时 `error = NULL`）、`mark_failed_attempt`（仅 running 时更新，按 `max_attempts` 回 queued 或 failed）、`cancel_job`/`retry_job`/`is_cancelled`、`MAX_SQLITE_INTEGER = 2**63 - 1`）、`app/worker.py`（`JobContext`/`JobResult`/`JobWorker`：`run_once`、`run_forever`、默认 `noop` handler；失败重试指数退避 `backoff_base_s * 2**(attempt-1)`（`sleep` 可注入）、达 `max_attempts` → failed、未知 type 失败、running 中取消保持 cancelled 不写 result/tokens/error、并发认领恰一；`connect` + `apply_migrations` 纳入 `_MIGRATION_LOCK`；`_format_exception` 经 `_sanitize_message` 基本脱敏后截断 500；`_coerce_job_result` 拒绝非法/超限 tokens）、`app/api/jobs.py`（5 路由）。
- 任务队列 API（前缀 `/api/v1`）：`POST /jobs`（201 新建；同 `idempotency_key` 第二次 200 返回已有 `JobOut`）、`GET /jobs`（过滤 `status`/`type` + `limit` 1..200 + `cursor`）、`GET /jobs/{id}`（200/404 `JOB_NOT_FOUND`）、`POST /jobs/{id}/cancel`（queued/running → cancelled；终态 409 `JOB_NOT_CANCELLABLE`）、`POST /jobs/{id}/retry`（仅 failed → queued，重置 attempts/error/started_at/finished_at；其他 409 `JOB_NOT_RETRYABLE`）。
- 周验收测试 `server/tests/test_week1_acceptance.py` 10 条：health/capabilities（`features=[]`、`upstream_publish=false`）、默认注册表迁移全量往返 25 表（`apply → [1,2,3]`、`rollback_last → 3,2,1,None`、再 apply、`PRAGMA foreign_key_check []`）、12 个契约 schema 合法、AI 5 schema 无明文 `api_key`、AI 表骨架（`ai_providers` 无 `api_key` 列、`memories` 条件约束、`memories_fts` 中文子串命中与删除后不命中、`memory_settings` 默认行、`ai_baselines.signature` 非空）、sources/knowledge/questions/reviews/jobs 各一条最小闭环 smoke。
- 周报 `docs/plans/WEEK1-REPORT-20261231.md`（`final`）：第一周概览、每日完成项、交付物清单、测试统计 2533、S1 验收标准 10 项对照（done/doing/todo）、遗留问题清单（汇总 D2～D7）、D7-03 独立复核结论、S2 准备清单、风险与建议。
- 测试：`server/tests/test_jobs.py` 366 条（模型/仓储/API/幂等键/取消/重试/worker 成功/失败退避/未知类型/取消协作/并发认领/`run_forever`/tokens 上限/脱敏/首次并发/连接关闭）；全量 `pytest server/tests -q` → `2533 passed`。
- 文档：`docs/plans/TASK-S1-D7.md` 四卡 done + 验证/复核记录 + “D7 差异登记与遗留项”；周报 `WEEK1-REPORT-20261231.md` 完成。

### Fixed（2026-12-31，D7 复核加固）

- Verifier 首轮复核通过后实测到 3 个非阻塞边界，按“质量优先”加固并复测通过：① `JobResult.tokens` 上限 `2**63 - 1`（超限按非法返回值走失败尝试、不抛 `OverflowError`、不滞留 running；`mark_done` 前置校验非法 tokens → 422 不写库）；② `jobs.error` 经 `_sanitize_message` 基本脱敏（凭据键值、Windows 盘符路径、常见 Unix 绝对路径前缀 → `***`）后再截断 500，不写堆栈；③ `run_once` 把 `connect` + `apply_migrations` 纳入 `_MIGRATION_LOCK`，同进程首次并发不再 `database is locked`；④ `create_job` 的 `idempotency_key is not None` 即查重（空串直调也幂等；API 层 422）。
- Lead 裁决 `mark_done` 成功时清空 `error`（`error = NULL`，仅 `status='running'` 时生效；非 running/已取消不命中、任何字段不改）。

### Changed（2026-12-31，S1 第七天 / 第一周收口）

- `server/app/main.py` 追加 `jobs_router` 挂载并更新 docstring；`server/app/api/__init__.py` 追加导出 `jobs_router`。
- `docs/plans/STATUS.md` 任务看板 12-31 done、第一周收口状态、环境事实（2533 passed、35 个 HTTP 操作）与交接日志更新；`docs/plans/PLAN-20261225-正式开工.md` 追加 12-31 日志并更新 S1 验收标准进度；`docs/plans/START-HERE.md`、`server/README.md` 同步（jobs API/worker 说明与目录）；清理被忽略缓存。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约（D7 本轮）、`.gitignore`、`pyproject.toml`、D3～D6 文件与既有测试；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

### Added（2026-12-30，S1 第六天：把关台状态机/轻量身份/审计留痕 D6）

- 把关台 API（前缀 `/api/v1`）：`POST /reviews/{target_type}/{target_id}/submit|decide|archive|withdraw`（200 `ReviewActionOut`）、`GET /reviews/audit-logs`（过滤 `target_type` 13 项/`target_id`/`action`/`decision` 8 项 + `limit` 1..200 + `cursor`）、`GET /reviews/audit-logs/{id}`（200/404 `AUDIT_LOG_NOT_FOUND`）、`GET /reviews/pending`（合并 5 类按 `(target_type, target_id)` 字典序或按类型、不透明游标）。
- 状态机：`draft|rejected|archived → pending_review`（submit）；`pending_review → approved|approved_with_changes|rejected`（decide）；`approved|approved_with_changes → archived`（archive）；`pending_review → draft`（withdraw）；其余 409 `INVALID_STATUS_TRANSITION`（`details={"from","to"}`）且数据/审计不变。目标类型白名单：`source`/`knowledge_node`/`question`/`question_type`/`rubric`；其余 422 `INVALID_REVIEW_TARGET_TYPE`。
- 轻量身份（本卡不做登录/会话）：请求头 `X-Actor-Id` 查 `users` 表；缺失/空白 401 `UNAUTHENTICATED`、未知 401 `UNKNOWN_ACTOR`；`member` 可 submit/withdraw 本人，decide/archive 403 `FORBIDDEN`；自审 403 `SELF_REVIEW_FORBIDDEN`（admin 也不能审自己提交的）；withdraw 非提交人且非 admin 403；授权以事务内查到的 `users.role` 为准（`actor_role` 参数不用于授权）。
- 审计留痕：每次成功流转在同一 `BEGIN IMMEDIATE` 事务内写一条 `audit_logs`（`id` `al_`+uuid4、`action` submit_review/approve/approve_with_changes/reject/archive/withdraw、`decision` pending/目标状态/archived/not_applicable、`submitted_by`/`reviewed_by`、`comment`（仅 decide，≤2000）、`details={"from","to"}`、`target_version`、`created_at` UTC 毫秒），符合 `audit_log.schema.json`；失败/越权/409 不写审计、整体回滚。
- `source` 审核版本口径（Lead 裁决）：`sources.version` 是 TEXT 版次字符串不可自增；`source` 的整数审核版本号由 `audit_logs.target_version` 链维护（无审计记录初值 1，每次流转 +1，首次 submit 后 2）；流转响应/`list_pending` 的 `version` 为该整数；`GET /sources/{id}.version` 仍返回版次字符串；其余 4 表用表内整数 `version = version + 1`。
- 代码：`app/schemas/reviews.py`、`app/repositories/reviews.py`（`REVIEW_TARGETS` 硬编码白名单映射、`latest_submitter` rowid DESC、`apply_transition` 单事务校验+UPDATE+审计+回读、`list_audit_logs`/`list_pending`、`IntegrityError` 兜底）、`app/api/reviews.py`（7 路由）；`errors.py` 仅新增 `UnauthorizedError`/`ForbiddenError`；`api/__init__.py`/`main.py` 追加 `reviews_router`。
- 测试：`server/tests/test_reviews_api.py` 409 条（正常全流程 5 类目标、decide 三决定与 comment、withdraw 本人/他人/admin、180 组合状态机矩阵 45 合法/135 非法、身份/越权/自审、审计查询过滤分页、pending 合并/按类型、`question_types`/`rubrics` 直接 SQL 插入后流转、并发 decide/submit/withdraw 恰一成功、事务回滚、SQL 注入、特殊/超长 id、错误格式、持久化）；全量 `pytest server/tests -q` → `2157 passed`。
- 文档：`docs/plans/TASK-S1-D6.md` 三卡 done + 验证/复核记录 + “D6 差异登记与遗留项”；新建第七天任务卡 `docs/plans/TASK-S1-D7.md`（任务队列骨架 + AI 契约/表骨架校验 + 周验收/周报规格）。

### Changed（2026-12-30，S1 第六天）

- `docs/plans/TASK-S1-D6.md` 登记 `source` 审核版本口径（Lead 裁决）；`docs/plans/STATUS.md` 任务看板 12-30 done、下一步指向 `TASK-S1-D7-01`、环境事实（2157 passed、已实现 API）与交接日志更新；`docs/plans/PLAN-20261225-正式开工.md` 追加 12-30 日志；`docs/plans/START-HERE.md`、`server/README.md` 同步（把关台 API 清单、状态机/身份口径、目录）；清理被忽略的 `server/.pytest_cache`、`server/.ruff_cache`。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约、`.gitignore`、`pyproject.toml`、D3～D5 文件与既有测试；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

### Added（2026-12-29，S1 第五天：题库 CRUD/内容哈希去重/变式关系/AI 信息 D5）

- 题库 API（前缀 `/api/v1`）：`POST /questions`（201）、`GET /questions`（过滤 `subject`/`question_form`/`difficulty`/`status`/`ownership`/`knowledge_point`/`content_hash`/`parent_id`/`variation_type` + `limit` 1..200 + `cursor`）、`GET /questions/{id}`、`PATCH /questions/{id}`（部分更新，`model_fields_set` 区分显式 null；`version` 自增、`updated_at` 刷新）、`DELETE /questions/{id}`（204）。
- 模型与规则：`app/schemas/questions.py`（6 枚举 + `Stem`/`QuestionOption`/`AnalysisStep`/`Analysis`/`ScoringPoint`/`InlineRubric`/`Variation`/`QuestionAiInfo` 子模型 + `QuestionCreate/Update/Out/ListOut`，`extra="forbid"`；**严格子模型口径**：显式提供子对象时 Schema required 子字段必须齐全，缺一 422；只有省略整个 `analysis`/`rubric`/`ai_info` 才用默认工厂；`stem` 必填且 `text`/`latex`/`figure_refs` 齐全；`variation` 省略或 null 表示无变式关系）；`app/repositories/questions.py`（参数化 SQL、`q_`+uuid4、`compute_content_hash`、`create_question_checked`/`update_question_checked`/`delete_question_checked` 单 `BEGIN IMMEDIATE` 事务校验回调、`list_questions` 的 `json_each`/`json_extract` 过滤与 cursor 分页、`variation_parent_chain_contains` 环检测上限 1000、`_translate_integrity_error` 兜底）；`app/api/questions.py`（5 路由 + 变式校验）。
- 内容哈希与去重：`content_hash = sha256(json.dumps({"subject","question_form","stem","options","answer"}, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode("utf-8"))` 小写 hex；`stem` 含 `text`/`latex`/`figure_refs` 全量、`options` 顺序敏感，其余字段不参与；同内容 POST → 409 `QUESTION_DUPLICATE`（`details={"existing_id": id}`）；PATCH 改哈希输入字段重算、与其他题重复 → 409 整体回滚；并发相同内容创建恰 1×201 + 其余 409；`GET ?content_hash=<64hex>` 精确过滤（非法 hash 422）。
- 变式关系：`original` 且 `parent_id` 非空 → 422 `INVALID_VARIATION`；父题不存在 → 404 `QUESTION_NOT_FOUND`；自引用 → 422 `SELF_VARIATION`；多级环 → 422 `VARIATION_CYCLE`；`variation: null` 清除；有其他题以它为父题时 DELETE → 409 `QUESTION_HAS_VARIANTS`；`GET ?parent_id=`/`?variation_type=` 过滤。
- AI 信息字段：`ai_info{generated, model, prompt_version, generated_at, validated, notes}` 6 子字段完整保留与校验，`generated_at` 带时区统一转 UTC 毫秒；`ownership`（local/personal/global，默认 local）与 `owner_account_id`（可空、可显式 null 清空）。
- 测试：`server/tests/test_questions_api.py` 481 条（最小/全字段创建 + jsonschema 校验、严格子模型缺子字段 422、哈希固定向量与独立重算、去重与 PATCH 冲突回滚、并发去重、变式全规则、PATCH 逐字段/显式 null/version 自增、过滤分页、与 sources/knowledge 共存、SQL 注入、特殊/超长 id、错误格式、持久化）；全量 `pytest server/tests -q` → `1748 passed`。
- 文档：`docs/plans/TASK-S1-D5.md` 三卡 done + 验证/复核记录 + “D5 差异登记与遗留项”；新建第六天任务卡 `docs/plans/TASK-S1-D6.md`（把关台状态机、轻量 `X-Actor-Id` 身份、审计留痕、审计查询与待审列表规格）。

### Changed（2026-12-29，S1 第五天）

- `server/app/main.py` 追加 `questions_router` 挂载并更新 docstring；`server/app/api/__init__.py` 追加导出 `questions_router`。
- `docs/plans/STATUS.md` 任务看板 12-29 done、下一步指向 `TASK-S1-D6-01`、环境事实（1748 passed、已实现 API）与交接日志更新；`docs/plans/PLAN-20261225-正式开工.md` 追加 12-29 日志；`docs/plans/START-HERE.md`、`server/README.md` 同步（题库 API 清单、内容哈希与严格子模型口径、目录）。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约、`.gitignore`、`pyproject.toml`、D3/D4 基础设施文件与既有测试；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

### Added（2026-12-28，S1 第四天：知识库节点/关系 CRUD 与教学路径 D4）

- 知识库 API（前缀 `/api/v1`）：`POST /knowledge-nodes`（201）、`GET /knowledge-nodes`（过滤 `subject`/`stage`/`node_type`/`teaching_path`/`status`/`parent_id`/`root_only` + `limit` 1..200 + `cursor`）、`GET /knowledge-nodes/{id}`、`PATCH /knowledge-nodes/{id}`（部分更新，`model_fields_set` 区分显式 null；`version` 自增、`updated_at` 刷新）、`DELETE /knowledge-nodes/{id}`（204）；`POST /knowledge-edges`（201）、`GET /knowledge-edges`（过滤 `from_node_id`/`to_node_id`/`relation_type` + 分页）、`GET /knowledge-edges/{id}`、`PATCH /knowledge-edges/{id}`、`DELETE /knowledge-edges/{id}`（204）。
- 模型与规则：`app/schemas/knowledge.py`（7 枚举 + `NodeDescription`/`TextbookMapping`/`SupplementaryMapping` 子模型 + 节点/关系 Create/Update/Out/ListOut，`extra="forbid"`）；`app/repositories/knowledge.py`（参数化 SQL、`kn_`/`ke_`+uuid4、`*_checked` 单事务校验回调、`IntegrityError` 兜底转译）；`app/api/knowledge.py`（10 路由）。父节点不存在 404；自父 422 `SELF_PARENT`；多级环 422 `PARENT_CYCLE`（深度上限 1000，混字段请求整体回滚）；`parent_id: null` 清除父节点；删除有子节点 409 `KNOWLEDGE_NODE_HAS_CHILDREN`；删除有边节点（from/to 两侧）级联删边；边自环 422 `SELF_LOOP_EDGE`、端点不存在 404 `KNOWLEDGE_NODE_NOT_FOUND`、重复 409 `KNOWLEDGE_EDGE_EXISTS`；`root_only` 与 `parent_id` 同给 422 `INVALID_FILTER`；空更新 400 `EMPTY_UPDATE`。
- 教学路径标记 `normal`/`skip`/`pending` 与 `teaching_path_note`；物理样例（按 Schema `prerequisite`：from 是 to 的前置）：必修三 `skip`（学校教学跳过）、选必二 `pending`（需先补修必修三）、选必一 `normal` 且前置恰为必修一力学/必修二力学/初中光学、不含必修三；`GET /knowledge-edges?to_node_id=<选必一>&relation_type=prerequisite` 返回 3 条、`to_node_id=<选必二>` 返回必修三。仅标记与筛选，不硬编码教材规则。
- 测试：`server/tests/test_knowledge_api.py` 485 条（最小/全字段创建 + jsonschema 校验、83 组非法创建、父子/重挂/清父/自父/多级环/异常环深度上限、过滤分页、PATCH 逐字段/显式 null/version 自增、DELETE 409/级联、边 CRUD 全部错误码、物理样例、SQL 注入、18 组特殊/超长 id、错误格式、持久化、`IntegrityError` 兜底）；全量 `pytest server/tests -q` → `1267 passed`。
- 文档：`docs/plans/TASK-S1-D4.md` 三卡 done + 验证/复核记录 + “D4 差异登记与遗留项”；新建第五天任务卡 `docs/plans/TASK-S1-D5.md`（题库 CRUD、内容哈希去重、变式关系、AI 信息字段规格）。

### Changed（2026-12-28，S1 第四天）

- `server/app/main.py` 追加 `knowledge_router` 挂载并更新 `create_app` docstring；`server/app/api/__init__.py` 追加导出 `knowledge_router`。
- `docs/plans/STATUS.md` 任务看板 12-28 done、下一步指向 `TASK-S1-D5-01`、环境事实（1267 passed、已实现 API）与交接日志更新；`docs/plans/PLAN-20261225-正式开工.md` 追加 12-28 日志；`docs/plans/START-HERE.md`、`server/README.md` 同步（知识库 API 清单与目录）。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约、`.gitignore`、`pyproject.toml`、D3 基础设施文件与既有测试；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

### Added（2026-12-27，S1 第三天：出处簿 CRUD/API D3）

- 出处簿 API（前缀 `/api/v1`）：`POST /sources`（201）、`GET /sources`（`level`/`status`/`source_type`/`usage_scope` 过滤 + `limit` 1..200 + `cursor` 分页，按 `id` 升序）、`GET /sources/{id}`、`PATCH /sources/{id}`（部分更新，`model_fields_set` 区分未提供与显式 null，不可空字段显式 null 422，空 `{}` 400 `EMPTY_UPDATE`）、`DELETE /sources/{id}`（204）、`POST /sources/{id}/verifications`（201，追加核验记录，`verified_at` 省略填服务端 UTC、带偏移统一转 UTC 毫秒）。
- 许可规则 `validate_usage_scope`：`usage_scope=global` 仅允许 `level in (A,B)` 且 `source_type not in (user_upload, web)` 且 `status in (approved, approved_with_changes)`；`local_only`/`personal` 不限；创建与 PATCH 合并后状态均校验，违反返回 422 `USAGE_SCOPE_NOT_ALLOWED`。
- 基础设施：`app/errors.py`（`AppError`/`BadRequestError`/`NotFoundError`/`ConflictError`/`UnprocessableError` + main 统一处理器）、`app/db/transaction.py`（显式 `BEGIN IMMEDIATE`/`COMMIT`/异常与 BaseException 回滚、拒绝嵌套）、`app/deps.py`（`get_db` 连接 + 懒迁移 + 关闭，health/capabilities 不建库）、`app/schemas/sources.py`（Pydantic v2 严格模型、`DateTimeUTC`、`HttpUrlString`）、`app/repositories/sources.py`（参数化 SQL、白名单列、`src_`+uuid4 ID、UTC 毫秒时间、cursor 分页）、`app/api/sources.py`；`main.py` 追加 `AppError` 处理器与 `sources_router` 挂载。
- 并发加固：`update_source_checked` 在单个 `BEGIN IMMEDIATE` 事务内重读最新行 → 合并 patch → `check` 回调（许可校验）→ UPDATE → 回读，回调抛 `AppError` 整体回滚；路由改用该函数，关闭并发 PATCH 下旧快照放行 `global` 的窗口。
- 测试：`server/tests/test_sources_api.py` 256 条（最小/全字段创建、49 组非法创建、许可矩阵、过滤与分页、PATCH 显式 null/不可空 null/未知字段、核验追加与时间转换、DELETE、跨 TestClient 持久化、懒建库、SQL 注入、特殊/超长 id、`update_source_checked` 回滚、两线程并发降级 vs global 必须 422、并发 PATCH+DELETE 8 轮只出现允许结果）；全量 `pytest server/tests -q` → `782 passed`。
- 文档：`docs/plans/TASK-S1-D3.md` 三卡 done + 验证/复核记录 + “D3 差异登记与遗留项”；新建第四天任务卡 `docs/plans/TASK-S1-D4.md`（知识库节点/关系 CRUD、教学路径标记、物理样例规格）。

### Changed（2026-12-27，S1 第三天）

- `docs/plans/STATUS.md` 任务看板 12-27 done、下一步指向 `TASK-S1-D4-01`、环境事实（782 passed、已实现 API）与交接日志更新；`docs/plans/PLAN-20261225-正式开工.md` 追加 12-27 日志；`docs/plans/START-HERE.md`、`server/README.md` 同步（出处簿 API 清单与目录）。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约、`.gitignore`、`pyproject.toml`；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

### Added（2026-12-26，S1 第二天：数据库 schema/迁移 D2）

- 迁移 `0002_business_core`：业务核心 10 表——`sources`（出处簿）、`knowledge_nodes`、`knowledge_edges`、`question_types`、`questions`、`rubrics`、`audit_logs`、`jobs`、`users`、`sessions`；含枚举/JSON 类型/64 位小写 hex 内容哈希 CHECK、外键（`knowledge_edges`/`rubrics`/`sessions` 级联、`knowledge_nodes.parent_id` 自引用）、唯一约束（`users.username`、`sessions.token_hash`、`knowledge_edges(from,to,type)`、`rubrics(question_id,version)`、`jobs.idempotency_key`）与 22 条显式索引；down 按依赖逆序 DROP。
- 迁移 `0003_ai_skeleton`：`ai_providers`、`ai_model_routes`、`prompt_templates`、`prompt_versions`、`memory_settings`（默认行 `id=1`）、`memories`、`memories_fts`（FTS5 外部内容表 + `tokenize='trigram'`，同步触发器 `memories_ai`/`memories_ad`/`memories_au`）、`ai_baselines`、`ai_usage_logs`；6 条显式索引；无跨迁移外键。安全红线：`ai_providers` 无明文 `api_key` 列（仅 `api_key_ref`/`api_key_masked`），`ai_usage_logs` 无原文/密钥列。
- 测试：`server/tests/test_db_business.py` 360 条（表结构/约束/外键/索引/往返）；`server/tests/test_db_ai.py` 33 条（含修复后新增的 TEXT 主键非空与 NULL/重复主键拒绝 15 条、FTS5 同步中文子串/更新/删除/集成校验）；`server/tests/test_db.py` 5 处改为 `only_0001_dir` 隔离迁移目录（仍 17 条）。全量 `pytest server/tests -q` → `526 passed, 1 warning`。
- 文档：`docs/plans/TASK-S1-D2.md` 四卡 done + 验证记录 + “D2 差异登记与遗留项”；新建第三天任务卡 `docs/plans/TASK-S1-D3.md`（出处簿 CRUD/API 规格、许可规则、错误码、测试要求）。

### Fixed（2026-12-26，D2 复核修复）

- Verifier 独立复核查出 `0003_ai_skeleton.up.sql` 7 张 AI 表的 `TEXT PRIMARY KEY` 漏写 `NOT NULL`（SQLite 允许 NULL 且可重复插入）→ 7 处改为 `TEXT PRIMARY KEY NOT NULL`，补 15 条回归测试；Verifier 复测通过（NULL/重复主键均被拒，默认注册表 `0001→0003` 迁移往返与回滚仍成立）。

### Changed（2026-12-26，S1 第二天）

- `docs/plans/STATUS.md` 任务看板 12-26 done、下一步指向 `TASK-S1-D3-01`、环境事实（迁移/测试现状）与交接日志更新；`docs/plans/PLAN-20261225-正式开工.md` 追加 12-26 日志；`docs/plans/START-HERE.md`、`server/README.md` 同步。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、`shared/` 契约、`.gitignore`；未触碰并行会话的 `corpus/`、`tools/data_prep/`、`docs/architecture/data-preprocessing-v0.1.md`。

### Added（2026-12-25，S1 首日开工：D1-01～D1-05）

- 服务端包骨架：`server/pyproject.toml`（`paimon-notes-server 0.1.0`，Python 3.12，运行时 fastapi/uvicorn，dev extra pytest/httpx/jsonschema/ruff）、`server/app/__init__.py`、`server/tests/__init__.py`、`server/.env.example`、`server/README.md`。
- FastAPI 最小可运行：`create_app()` + 模块级 `app`；`GET /api/v1/health` → `{"status":"ok","version":"0.1.0"}`；`GET /api/v1/capabilities` 默认 `{"instance_role":"self_hosted","upstream_publish":false,"features":[]}`；自建实例恒不可推送，`official` 仅显式配置；404/405/422/500 统一错误格式。
- SQLite 骨架：`connect(path)`（WAL、`foreign_keys=ON`、`busy_timeout=5000`、`sqlite3.Row`）；迁移工具 `apply_migrations`/`rollback_last`（显式事务、逐条执行、幂等、失败原子回滚）；首个迁移 `0001_init` 建 `app_meta`。
- 契约首批：`shared/schemas/` 12 个 JSON Schema 2020-12（`source`、`knowledge_node`、`knowledge_edge`、`question`、`question_type`、`rubric`、`audit_log` + `ai_provider_config`、`model_route`、`prompt_template`、`memory_item`、`ai_baseline_package`，`$id` 用 `urn:q1:schema:<name>:v1`；AI Schema 无明文 `api_key` 字段）；`shared/openapi/q1-server-v1.yaml`（OpenAPI 3.1.0，health/capabilities/ErrorResponse）；`shared/README.md` 登记 13 条契约未明确枚举/字段补充。
- 测试：`server/tests/test_health.py` 52、`test_db.py` 17、`test_contracts.py` 60、`test_smoke.py` 4，共 133 条离线测试；`server/tests/conftest.py` 隔离 `Q1_*` 环境变量并提供 `client` fixture。
- 第二天任务卡 `docs/plans/TASK-S1-D2.md`（2026-12-26：`0002_business_core` 业务核心表、`0003_ai_skeleton` AI 表骨架、Verifier 复核、Lead 收尾）。
- 开工日志写入 `docs/plans/PLAN-20261225-正式开工.md`。

### Changed（2026-12-25，S1 首日开工）

- `docs/plans/STATUS.md` 任务看板首日五卡 done、下一步指向 `TASK-S1-D2-01`、环境事实与交接日志更新；`docs/plans/START-HERE.md` 状态同步。
- 未创建 commit/push；未改 `website/`、`index.html`、`AGENTS.md`、`docs/standards/`、契约草案与 `.gitignore`。

### Added（2026-12-24，第六轮：V4 数据处理方案草案）

- 新增 [docs/architecture/data-preprocessing-v0.1.md](docs/architecture/data-preprocessing-v0.1.md)：依据用户手写《V4 数据处理》需求与资料目录只读探测出的首版方案（draft，待用户确认）。要点：全部 5 个 PDF 为纯图像无文本层，物理四册 430–450 DPI 估算且书签只是逐页自动书签，数学知识清单 552 页无书签且页图尺寸不一；五层数据模型 L0–L4；保留原书目录框架；`summary_profile` 模板化“按文档要求总结”；多 agent 按目录语义分块直接读原页并独立复核；质量门槛、工具选型候选、试点排期与风险。
- 本轮只出方案：未安装 OCR/渲染工具、未处理任何页、未改动 `D:\归档\资料`；工作区另有并行进行中的 D1 开工改动（`server/`、`shared/schemas/` 等），非本轮改动、未触碰；本轮改动在工作区未提交未推送。

### Added（2026-12-24，第五轮：用户资料目录约定）

- 约定本机 `D:\归档\资料`（仓库外）为**用户资料根目录**：用户搜集的资料与以后初步的新资料默认都放这里；仅本地、只读、不入库、不对外分发。写入 [AGENTS.md](AGENTS.md) 硬规则 4/5 与目录速查、[规范 01](docs/standards/01-directory-and-naming.md) 第 1/3/6 节、[规范 03](docs/standards/03-engineering-standards.md)、[规范 04](docs/standards/04-security-and-privacy.md)、[规范 07](docs/standards/07-brand-and-release.md)、[README.md](README.md)、[STATUS.md](docs/plans/STATUS.md)。
- 只读核实资料目录现状：5 个 PDF、约 1.46 GB——2026 版 5·3 高中同步物理选必一（主书 117 页 / 答案册 89 页 / 疑难破 78 页 / 增分测评卷 25 页）与 2026 版 53 高中知识清单（数学，552 页）。未改动、未复制资料文件。
- 计划 [PLAN-20261224-资料目录约定与归档说明.md](docs/plans/PLAN-20261224-资料目录约定与归档说明.md)。

### Changed（2026-12-24，第五轮：用户资料目录约定）

- 旧仓库内资料目录 `docs/research/intake/`、`docs/research/sources/` 保留现状（被 `.gitignore` 忽略，仍不入库）；新资料不再放入仓库内。
- 派生/脱敏/切图/OCR 输出写 `.cache/` 或任务指定目录，不写回资料目录；公开文档只写摘要与来源定位，不贴原文、原图或下载链接。
- 推送：用户回复“推送”；提交 `94a75f2`（`docs: 登记用户资料目录约定与只读归档说明`）已推送 `origin main`（`f131402..94a75f2`），记录提交见 `git log --oneline -1`；网页 HTML 未改。

### Fixed（2026-12-24，第四轮：文档修订与错误检查）

- 过时版本引用：[需求 v1.5](docs/product/requirements-v1.5.md) 8A 节“设计方案 v0.4 第 12 节”改为 [设计方案 v0.5](docs/product/design-proposal-v0.5.md) 第 12 节；[规范 07](docs/standards/07-brand-and-release.md) 命名细节改引设计方案 v0.5 第 1 节；[课标研究](docs/product/research-kebiao-53-v1.1.md) 关联补现行基线、第 9 节改引 v0.5 第 9 节（注明内容沿用 v0.3）；[路线图 v1.4](docs/product/roadmap-v1.4.md) 已完成事项规范清单改为“01–06、07”并补第三轮开工准备条目。
- 历史文档状态：[需求 v1.1](docs/product/requirements-v1.1.md)、[需求 v1.2](docs/product/requirements-v1.2.md) 由 `accepted` 改为 `superseded`（分别被 v1.2、v1.3 取代），说明与关联指向现行 v1.5。
- 契约：[contracts-v3.md](shared/contracts-v3.md) 中 `retry|cancel` 未转义导致表格列数错误，拆成两个 POST 路径；`AIProviderConfig` 明确客户端本地（本节，`scope: client_local`）与服务端实例级（[AI 契约](shared/contracts-ai-v3.md) 1.1，`scope: server`）两种定义，示例 scope 改为 `client_local`；[contracts-ai-v3.md](shared/contracts-ai-v3.md) 错误码 `AI_UPSTREAM_PUBLISH_FORBIDDEN` 统一为 V3 契约的 `UPSTREAM_PUBLISH_FORBIDDEN`（403）。
- 模块 README：[android/README.md](android/README.md) 必读改需求 v1.5、路线图 v1.4、技术路线图 v1.2；[desktop/README.md](desktop/README.md) 技术栈改为 Tauri 2 + Vue 3（pywebview 备选，技术路线图 3.3）；[firmware/README.md](firmware/README.md) 必读改路线图 v1.4（BOM 细节参考 roadmap-v1.1 第 5 节）；[website/README.md](website/README.md) 关联改现行 v1.5/v0.5/v1.4，注明网页文案仍为 v0.3 审核版（HTML 未改）。
- ADR-0001～0006 保留原历史关联，追加现行基线链接（需求 v1.5、设计方案 v0.5、架构总览 v0.6）。
- `.gitignore` 增 `server/data/`、`*.db`、`*.db-wal`、`*.db-shm`；规范 03 不提交列表同步；首日任务卡 D1-01 白名单加 `.gitignore`（仅追加忽略规则），D1-03 验收加 `git check-ignore server/data/q1.db` 命中。
- 规范 01 命名示例改 `requirements-v1.5.md`。
- 计划 [PLAN-20261224-文档修订与错误检查.md](docs/plans/PLAN-20261224-文档修订与错误检查.md)。

### Changed（2026-12-24，第四轮：文档修订与错误检查）

- 修订提交 `473b201`（`docs: 修订开工文档、统一契约与规范引用并补错误检查`）已推送 `origin main`（`1215874..473b201`）；STATUS/START-HERE/README/本计划同步记录；网页 HTML 未改。

### Added（2026-12-24，第三轮：开工前文档、规范与交接准备）

- 新规范 [06 新会话开工与交接](docs/standards/06-session-startup-and-handoff.md)：新对话必读顺序、开工自检、任务领取、收工交接字段、上下文压缩恢复、自检清单与禁止项。
- 开工交接三件套：[STATUS.md](docs/plans/STATUS.md)（唯一进度事实来源：当前快照、任务看板、环境事实、未决问题、交接日志）、[START-HERE.md](docs/plans/START-HERE.md)（一页入口与首日顺序）、[TASK-S1-D1.md](docs/plans/TASK-S1-D1.md)（首日五张自包含任务卡：输入、允许写路径、产出、验收、依赖）。
- 环境自检脚本 [tools/check_env.py](tools/check_env.py)（只读、不联网）：检查 Python 版本、SQLite/FTS5、运行时与开发依赖、开工文件、Git 状态；支持 `--strict`。
- 本地开发环境 `.venv/`（已 gitignore，不入库）已装 fastapi 0.168.4、uvicorn 0.58.0、pydantic 2.14.4、pytest 9.2.0、httpx 0.29.0、jsonschema 4.26.0、ruff 0.17.8 及其传递依赖。
- 计划 [PLAN-20261224-开工前文档规范与交接准备.md](docs/plans/PLAN-20261224-开工前文档规范与交接准备.md)。

### Changed（2026-12-24，第三轮：开工前文档、规范与交接准备）

- [AGENTS.md](AGENTS.md)：开头加新对话必读 STATUS/START-HERE/规范 06；新增硬规则 24（状态同步与交接）；目录速查、多 Agent 摘要、常用命令、文档索引同步。
- [规范 03](docs/standards/03-engineering-standards.md)：服务端目录布局统一为 `server/app/` + `server/tests/`（与开工计划 D1-1 一致）；测试框架改为 pytest（dev 依赖）+ httpx/TestClient + jsonschema，运行时核心不依赖 pytest；运行环境明确 `.venv/`、依赖写 `pyproject.toml`、开工自检命令。
- 规范 [01](docs/standards/01-directory-and-naming.md)/[02](docs/standards/02-documentation-and-versioning.md)/[04](docs/standards/04-security-and-privacy.md)/[05](docs/standards/05-multi-agent-collaboration.md)/[README](docs/standards/README.md)：补规范 06 索引；`shared/` 状态改为草案已先行；`docs/` 子树补 `adr/`；历史版本保留原位并标 `superseded`；来源分级引用需求 v1.5；多 Agent 必读与复核清单加入 STATUS；DoD 加状态交接。
- [开工计划 PLAN-20261225](docs/plans/PLAN-20261225-正式开工.md)：头部关联更新为技术路线图 v1.2/路线图 v1.4/需求 v1.5/AI 契约；新增“开工前准备（2026-12-24 已完成）”；首日任务加 TASK-S1-D1-0x 编号；验收、协作与风险补交接要求。
- [README.md](README.md)、[shared/README.md](shared/README.md)、[server/README.md](server/README.md)、[contracts-v3.md](shared/contracts-v3.md)、[contracts-ai-v3.md](shared/contracts-ai-v3.md) 同步当前基线、开工入口与 S1 契约落地说明；**本轮不改网页**。

### Added（2026-12-24，第二轮：服务端 AI 配置、记忆与项目级 AI 基线）

- 需求 [v1.5](docs/product/requirements-v1.5.md)：新增 FR-30 服务端 AI 配置中心、FR-31 AI 记忆与轻量依赖分层、FR-32 项目级 AI 基线与上线前配置；非功能、验收标准与变更记录同步。
- 设计方案 [v0.5](docs/product/design-proposal-v0.5.md)：第 13 节服务端 AI 配置与记忆、第 14 节项目级 AI 基线与上线前配置（自定义内容清单、种子记忆示例、上线评测门禁、教学原则后期可修改）。
- 路线图 [v1.4](docs/product/roadmap-v1.4.md)：S1 只落 AI 配置/记忆/基线表骨架；S3 基础；V3.3 完整实例级配置与上线门禁；V3.4 评估 Mem0/LangMem extras；**V4 远期规划记忆大后端**（Mem0 self-hosted server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等，按触发条件评估，不默认引入）；新增模块 M10、风险 R21–R25。
- 架构总览 [v0.6](docs/architecture/overview.md)、技术路线图 [v1.2](docs/architecture/tech-roadmap-v1.2.md)（5.9 服务端 AI 配置/提示词/记忆/项目级基线技术设计、依赖分层、实现顺序）。
- [AI 契约草案](shared/contracts-ai-v3.md)：`AIProviderConfig`、`ModelRoute`、`PromptTemplate/PromptVersion`、`ToolPolicy`、`MemorySettings/MemoryItem/MemoryProvider`、`AIBaselinePackage`、`AIUsageLog`、`AIEvalCase/Result` 与接口清单。
- [ADR-0007](docs/adr/ADR-0007-服务端AI配置中心与提示词版本管理.md) 服务端 AI 配置中心与提示词版本管理；[ADR-0008](docs/adr/ADR-0008-AI记忆轻量依赖分层与大后端后期规划.md) AI 记忆轻量依赖分层与大后端后期规划；[ADR-0009](docs/adr/ADR-0009-项目级AI基线与上线前配置.md) 项目级 AI 基线与上线前配置。
- 计划 [PLAN-20261224-AI配置与记忆规划补充.md](docs/plans/PLAN-20261224-AI配置与记忆规划补充.md)。

### Changed（2026-12-24，第二轮：服务端 AI 配置、记忆与项目级 AI 基线）

- **服务端 AI 配置中心**：仅实例管理员可改；provider/接口、任务路由与模型参数、提示词模板（草稿/发布/回滚/测试沙盒/防注入）、记忆策略、检索/工具策略、用量/日志脱敏、配置版本/审计；API Key 加密/环境变量引用、只显示掩码、不回显、不下发客户端、不写日志。
- **AI 记忆轻量依赖分层**：默认自建 `MemoryStore`（SQLite + FTS5，预留向量）；可选 extras 仅轻量用法——`memory-mem0`（Mem0 OSS Apache-2.0 库模式：嵌入式 Qdrant 单进程、SQLite 历史库、OpenAI 兼容/Ollama、关闭 PostHog 遥测、不启用 server/Postgres/graph）与 `memory-langmem`（LangMem MIT 仅 functional primitives，用于离线记忆提取评估/提示词优化，不启用 LangGraph 存储/运行时）；核心安装不包含两者；**大后端列入 V4 远期版本规划**。
- **项目级 AI 基线（上线前配置）**：`AIBaselinePackage` 随软件/主库版本发布，含项目级提示词、种子记忆、默认模型路由、工具/安全规则、上线评测用例；客户端/服务端启动加载只读；无账号客户端也可用内置基线 + 本地 API；层级：安全红线/项目级基线 → 实例管理员覆盖（白名单项）→ 用户个人偏好/个人记忆；安全红线不可覆盖。
- **教学原则后期可修改**：教学原则（学段/学科范围、一阶段范围、教学路径、分步提示/直接讲解策略、错因口径、难度上限、AI 生成标注等）属于项目级基线的可编辑项，不是不可变安全红线；后期通过新基线版本修改，保留版本、评测与回滚，不写死一阶段范围。
- 旧版标 `superseded`：需求 v1.4、设计方案 v0.4、路线图 v1.3、技术路线图 v1.1（保留历史）。
- 同步 `README.md`、`AGENTS.md`（设计基线 v0.5/v1.5、硬规则 21–23）、`docs/standards/04`、`07`、`README.md`、`shared/README.md`、[开工计划](docs/plans/PLAN-20261225-正式开工.md)（S1 增加 AI 配置/提示词/记忆/基线表骨架预留）；**本轮不改网页，介绍网页保持 v0.3 文案与星空 UI**。

### Added（2026-12-24）

- **V3 规划定稿**（用户 2026-12-24 审核通过）：[需求 v1.4](docs/product/requirements-v1.4.md)（新增 FR-20～FR-29）、[设计方案 v0.4](docs/product/design-proposal-v0.4.md)（第 12 节）、[路线图 v1.3](docs/product/roadmap-v1.3.md)（V3.1–V3.4、2026-12-25 开工）、[架构总览 v0.5](docs/architecture/overview.md)、[技术路线图 v1.1](docs/architecture/tech-roadmap-v1.1.md)（5.8 V3 技术设计）。
- [V3 契约草案](shared/contracts-v3.md)：主库数据包/内容分享包/完整备份包、无账号本地档案与合并、个性化覆盖与 AI 修改手动批量上传、分享与主库贡献、问派蒙 AI Agent 与本地 API 配置、客户端 Agent（设备代理）配对/心跳/任务/回执/管理、打印机/打印任务、接口清单。
- [ADR-0001～0006](docs/adr/)：单一电脑服务端与官方主库推送权；无账号本地档案与绑定合并；主库数据包随版本分发与自建服务端导出导入；问派蒙核心 AI Agent 与客户端本地 API 配置；客户端 Agent（设备代理）；AI 修改仅手动批量上传。
- [开工计划 PLAN-20261225](docs/plans/PLAN-20261225-正式开工.md)：首日（12-25）环境/骨架/health/capabilities/契约首批、第一周三餐式日任务、第二周录入管线与教学路径、第三周备份/评测/验收；[V3 文档同步计划](docs/plans/PLAN-20261224-V3规划定稿与文档同步.md)。
- 介绍网页 v0.3 文案（**星空 UI、布局、配色、字体、动画全部沿用 v0.1，不改风格**）：首屏导语、浮动卡片、功能卡片 07/08、路线图（2026-12-24 V3 定稿与 2026-12-25 开工、S1、硬件、S3 + V3）、架构区块、开源/页脚版本更新为 V3 规划；新增 `website/preview/desktop-v0.3.png`、`mobile-v0.3.png`；根 `index.html` 与 `website/index.html` 同步；GitHub Pages 构建完成后线上验证通过（HTTP 200、长度 28441，命中 V3 文案）。

### Changed（2026-12-24）

- 服务端形态收敛为**单一电脑服务端**（用户可自建、功能完整），取消“普通服务端”；客户端数据直通所连接的服务端；只有官方服务端（项目维护者实例）可推送 GitHub 主库，自建服务端不能推送，但可导出/导入内容分享包并在本实例内修改、审核、发布。
- 主库数据库以**版本化数据包随版本更新分发**（GitHub Release + manifest + SHA-256 + 官方签名）；电脑服务端默认每天检查更新、失败回滚；客户端可本地拉取或从所连服务端拉取；不覆盖本地个性化修改。
- **无账号运行**：本地档案不登录、不联网可用；本地账户可绑定并合并到所连接服务端账号（勾选批量上传、哈希去重、冲突保留双方、本地副本保留）。
- **问派蒙升格为核心 AI Agent**：随时呼出、划词解释文本、增补知识（草稿确认后写入个人笔记/知识卡/星点批注/个人知识库）、改个人手账/回响、提交总库建议；总库只走把关台。与客户端 Agent（设备代理）分为两类。
- **客户端本地 API 配置**：未连接服务端或无账号也可配置自己的 OpenAI 兼容 API 调用问派蒙/本地 AI；密钥存系统加密凭据、不写日志、不上传服务端；已连接可选本地或服务端 AI 配置；不预置任何 provider。
- **AI 修改只存本地、只提供手动批量上传**到个人库，不提供自动上传/自动上传开关；可撤回，不自动进总库/主库。
- **客户端 Agent（设备代理）完整规划**：配对/凭证/心跳/能力授权/任务白名单/队列与幂等/回执/取消/重试/管理后台/审计/吊销；打印控制（服务端）与打印机基础设置（客户端）；禁止远程桌面/任意命令/静默读文件。
- **双端 UI**：保留电脑端与手机端的布局/交互差异，统一整体星空风格与设计 token，不做页面同构。
- 旧版标 `superseded`：需求 v1.3、设计方案 v0.3、路线图 v1.2、技术路线图 v1.0（保留历史）。
- 规范/README 同步：`AGENTS.md`（设计基线 v0.4/v1.4、硬规则 2/11/17 更新、新增 18 AI 接口与出网、19 主库推送权、20 AI 修改上传）、`docs/standards/04`、`07`、`README`、根 `README.md`、`website/README.md`、`shared/README.md`。
- 进度：本体代码 `server/`、`android/`、`desktop/`、`firmware/` 截至 2026-12-24 仍未开工（占位 README），**2026-12-25 正式开工**。

### Added（2026-12-23）

- 本体设计方案 v0.3 定稿：[design-proposal-v0.3.md](docs/product/design-proposal-v0.3.md)（多轮讨论 v0.1 → v0.2 → v0.3）。命名体系：后端知识库/题库；三大板块**知识星图**（知识梳理）、**万卷库**（题型总结）、**卷轴工坊**（做题中心）；题型卡、选题单、回响（个人题库+四阶重做）、我的行囊（成就）、新题型、批阅台/批阅笺/解析卡、问派蒙、出处簿/出处签、把关台；小功能启程手册、留声机、冒险沙漏、热身小练、星卡、派蒙的每日一问、绘图板、冒险日程、冒险小队。
- 需求规格 [v1.3](docs/product/requirements-v1.3.md)（本体设计定稿版，当前基线）；总体规划 [v1.2](docs/product/roadmap-v1.2.md)；架构总览 [v0.4](docs/architecture/overview.md)；技术路线图 [v1.0](docs/architecture/tech-roadmap-v1.0.md)。
- A 级权威来源核对锚点候选清单 [authoritative-sources-v0.1.md](docs/research/authoritative-sources-v0.1.md)（来源策略改为任意来源但内容须证明正确，A/B/C 分级审核）。
- 计划 [PLAN-20261223-本体设计方案定稿与全量文档更新.md](docs/plans/PLAN-20261223-本体设计方案定稿与全量文档更新.md)。
- 一阶段样板定稿：数学人教 A 版必修第二册平面向量（教材第六章，学校教学中的必修二第一章）；物理人教版 2019 选择性必修第一册全册（动量守恒定律、机械振动、机械波、光）。学校跳过必修三，教学路径可配置。
- 小功能优先级：一阶段先做热身小练（从题库随机抽选基础题）、星卡、冒险沙漏；启程手册随打印模板一阶段做；派蒙的每日一问、绘图板、冒险日程、冒险小队后期；留声机英语阶段。
- 回响四阶：原题、改题（A 档换数据 / B 档换条件 / C 档换情境或结构）、同类型题、同方法难题（上限清北强基计划参考难度并标注）；可一次生成多个阶段供用户勾选；攻克后移入我的行囊。
- 知识树 × 星图合并入知识星图板块：知识树保留课标/教材/章节/知识点/题型的层级与可生长，星图把前置/后继/易混/跨章/方法关联连成星座连线，同一份数据可切树视图与星图视图；已写入设计方案 3.1、需求 FR-13、架构总览与技术路线图。
- 程序 UI 视觉方向：沿用介绍网页 v0.1 的星空风格（深蓝星空、星图/星座连线、冒险手账/羽毛笔/星尘，金色/天蓝/紫点缀，原创素材）；写入设计方案、需求、架构、技术路线图、[07-brand-and-release.md](docs/standards/07-brand-and-release.md) 与 AGENTS 硬规则 17；具体界面另按 UI 审批 gate 出效果图。
- 介绍网页 v0.2 文案同步（星空 UI 设计不改，仅文字与 meta）：首屏导语、浮动卡片、8 张功能卡片、路线图、架构、开源/页脚版本全部对齐设计方案 v0.3；效果图 `website/preview/desktop-v0.2.png`（1440×4100）与 `mobile-v0.2.png`（600×6200）于 2026-12-23 获用户审核通过（“推送”）并随 commit `8d35976` 推送；GitHub Pages 线上验证包含 v0.2 文案；根 `index.html` 与 `website/index.html` 已同步。
- 计划 [PLAN-20261223-网页v0.2文案同步与推送.md](docs/plans/PLAN-20261223-网页v0.2文案同步与推送.md)（已审核并推送记录）。

### Changed（2026-12-23）

- 来源与版权边界：用户上传或自行搜集的未授权扫描件可用（个人学习，仅本地/个人库），不进入公开仓库、公开网页、公开构建，不对外分发；公开仓库只保留摘要、链接与自建内容。更新 [AGENTS.md](AGENTS.md) 硬规则 5/16、[04-security-and-privacy.md](docs/standards/04-security-and-privacy.md)、[07-brand-and-release.md](docs/standards/07-brand-and-release.md)、规范总览与 README。
- 全量文档同步：README、AGENTS.md、规范 01/04/07/README、课标研究、website/README、CHANGELOG；旧版 roadmap-v1.1、需求 v1.2 标注历史/基线关系；设计方案 v0.1/v0.2 已标 superseded。
- 产品命名与信息架构以设计方案 v0.3 为准；旧称（招式图鉴、招式卡、试炼场、错题回响、新境探路、卷轴车、星图手记）不再使用。
- 进度如实记录：本体代码 `server/`、`android/`、`desktop/`、`firmware/` 截至 2026-12-23 仍未开工，为占位 README；S1 起按技术路线图实施。
- 介绍网页首页文案已更新为 v0.2（星空 UI 沿用 v0.1，不改 CSS/SVG/布局）；效果图经用户 2026-12-23 审核通过并已推送 GitHub/Pages（commit `8d35976`），线上验证包含 v0.2 文案。website/README、README、AGENTS 第 11 条与 07 规范已记录审核与推送结果。

### Added（2026-12-22）

- 反代模块独立私有仓库完成独立 Android App（私人自用，不随本体发布）：界面、账号管理、启动/停止与扩展功能已实现；APK 不内置账号；用户 2026-12-22 反馈真机验证成功。实现细节、代码、素材与上游资料均在私有仓库，本主仓库不包含。
- 文档全量更新（2026-12-22）：本体 README、AGENTS.md、架构总览、需求增补 v1.2、路线图 v1.1、规范总览、品牌与发布规范、CHANGELOG 与本计划；反代私有仓库的 README、ADR、架构、规范、计划、验证报告与 UI 说明同步更新（详见私有仓库）。
- 新增计划 `docs/plans/PLAN-20261222-全量文档更新.md`。

### Changed（2026-12-22）

- 反代模块状态：由“独立仓库/独立目录”更新为“已独立为私有仓库并完成独立 Android App（私人自用，不对外公开）”；主仓库继续不包含反代代码、素材、上游资料与实现细节。
- 反代私有 App 的界面设计稿于 2026-12-21 审核并选定方案，2026-12-22 实现；详见私有仓库记录。
- 进度如实记录：本体软件 `server/`、`android/`、`desktop/`、`firmware/` 截至 2026-12-22 仍未开工，为占位 README；P1 评测待 5·3 扫描件、P2 知识树样张待启动。
- 新增硬规则 14（私人素材边界）：反代私有 App 的表情等素材仅私人自用，不对外分发，不进入主仓库、公开网页或公开构建；原“发布渠道”顺延为 15。
- 2026-12-22 真机反馈：用户确认真机验证成功；后续体验优化项（动画、应用图标）记录在反代私有仓库待办，不进入主仓库；本体文档同步更新真机状态。

### Added（2026-12-21）

- 介绍网页正式版：设计稿 v0.1 经用户审批通过；正式版发布到 GitHub，并启用 GitHub Pages（入口 `index.html`）。
- 品牌声明：在项目主页、README、规范、需求与发布物中加入“本项目为个人非商业开源项目，与原神、米哈游及其关联公司无关；不使用官方素材”的声明。
- 发布政策：默认只通过 GitHub 发布完整源码与构建，不上应用商城；网页通过 GitHub Pages 发布。
- 发布计划 `docs/plans/PLAN-20261227-公开发布.md`。
- 首次公开发布（2026-12-21）：GitHub 仓库 `shenqidehu/paimon-adventure-notes`，提交 `f031866ffe7dd1fc265e2d3f7b8e263753d8beee`（33 个文件）；GitHub Pages 已启用并构建成功：https://shenqidehu.github.io/paimon-adventure-notes/ （首页含品牌与无关声明）。
- 推送前隐私扫描：上游名称/端口/模型名/网关代码关键词 0 命中，密钥模式 0 命中，PII 0 命中；用户素材、课标原始文件、反代模块均未入库。

### Changed（2026-12-21）

- **反代模块移出主仓库**：反代模块、接口契约、上游调研、适配与验证资料整体迁移至独立仓库/独立目录，不随本体发布；主仓库不再包含任何反代代码或上游逆向资料。
- 主仓库文档改为公开版：移除上游名称、端口、模型名、本地路径与个人路径；`docs/product/` 重写为公开版需求/路线图/课标研究摘要。
- 用户上传素材与课标原始文件整体改为仅本地保留（`docs/research/intake/`、`docs/research/sources/` 在 `.gitignore` 中忽略）；主仓库不含用户图片、姓名、班级、原始 PDF/zip 或教辅电子版下载链接。
- 介绍网页文案同步：移除上游名称；架构图改为抽象的“可插拔 AI 接口”；页脚与开源区块加入无关声明；页脚改为正式发布状态。

### Added（2026-12-20）

- 建立项目规范体系：根 `AGENTS.md`、`docs/standards/`（目录与命名、文档与版本、工程、安全与隐私、多 Agent 协作、品牌与发布）。
- 项目品牌与许可：项目名暂定“派蒙的冒险笔记”（Paimon's Adventure Notes），发布者“提瓦特闪光”，项目本体 MIT（根目录 `LICENSE`）；需求增补 v1.2。
- 介绍网页设计稿 `website/index.html`、`website/README.md`、效果图 `website/preview/desktop-v0.1.png` 与 `mobile-v0.1.png`（待用户审批）。
- 归档用户上传素材到本地 `docs/research/intake/2026-12-20-用户素材/`（含 INDEX 与手写需求稿转录；仅本地，不入库）。
- 工具 `tools/check_links.py`（忽略代码块/行内代码的 Markdown 相对链接检查）。
- 课标原文（教育部 2017 年版 2020 年修订，数学/物理）下载到本地 `docs/research/sources/`（仅本地，不入库）；整理数学/物理核心素养、学分、课程结构与知识树映射摘要。

### Removed（2026-12-20）

- 移除重复解压的乱码文件名目录（保留清理后的课标资料，仅本地）。

## 历史

- v1.2（2026-12-20）：项目命名、发布者、MIT 许可、GitHub 发布、介绍网页、UI 效果图审批 gate。
- v1.1（2026-12-20）：时间表调整（软件现在开工、打印机 2027-01-25 后开工）、题库三层模型、打印机断联独立模式、课标资料整理。
- v1.0（2026-12-20）：四轮需求问答定稿，需求规格与总体规划初版（历史版本已随反代相关文档移出主仓库）。
