# TASK-S3-FINISH-01 — S3 功能补齐 + v0.1 实测问题统一自检自修

- 状态：doing（2027-01-01 18:15 用户指示建卡）
- 关联：[TASK-S3-01](TASK-S3-01.md)、[TASK-UI-P12-01](TASK-UI-P12-01.md)、[V0.1-RELEASE-REPORT](V0.1-RELEASE-REPORT.md)、[RELEASE-NOTES v0.1](../releases/RELEASE-NOTES-v0.1-preview.md) §5.9、[S3-V-REVIEW](S3-V-REVIEW.md)
- 用户原话（2027-01-01 18:15）：**「全屏还是有黑边，PC的演示库有问题，UI十分粗糙，有些概念图的字眼都在上面，同时，手机的系统返回也无法使用，只能点按钮。双端都没能输入中文。这个版本还有大量BUG。你先完成S3后再来自检自修。以后也先做好功能再统一修复，还有，电脑端要加签名。」**
- 流程要求（长期有效，写入规范与 STATUS）：**先做好功能，再统一自检自修**；S3 功能未补齐前不再发布。

## 1. 用户报的问题与根因定位（Lead 初查）

| # | 现象 | 根因（初查） | 处理方向 |
| --- | --- | --- | --- |
| 1 | 全屏黑边 | `desktop/src/ui/mod.rs` 固定逻辑画布 1440×900 等比缩放居中（`Canvas::new` = min(w/1440,h/900)），画布外画暗角并填充深色 → 非 16:10 窗口/全屏必有黑边 | Canvas 响应式：`scale=min(w/1440,h/900)`，逻辑宽高 `vw=w/scale≥1440`、`vh=h/scale≥900`，侧栏/顶栏/状态行/页面按 `vw/vh` 铺满，去掉暗角 |
| 2 | PC 演示库有问题 | 便携包 `demo-data/q1.db` 仅 16 题/13 节点/18 边/4 出处/11 rubric/4 题型卡/3 新题型/2 用户；教学路径、选题单、回响、练习、批阅、任务、笔记、提示词全为 0 → D-02/D-03/D-08/D-10/D-15/D-16/D-17 等页空态；数据文案带「（虚构）」「自编示例」「仅用于版式演示」 | 扩演示数据包（`shared/samples/demo-pack/` + `tools/demo_data/build_demo_db.py`）覆盖全部页面；文案改自然；重建 `demo-data` |
| 3 | UI 粗糙、概念图字眼在界面上 | `q1_ui::copy::DESIGN_APPROVED = "总体方案 · 2026-12-30 审核通过"` 被画在桌面状态行右下角；页面/演示数据中大量「（演示）」「概念扩展」「演示档」「占位」「（虚构）」「自编示例」「仅用于版式演示」「待接」；侧栏/顶栏若干演示口径文案 | 清理全部面向用户的「设计稿/概念稿/演示注释」字眼，改正式产品文案；按已批准效果图打磨页面细节 |
| 4 | 手机系统返回键无效 | winit 0.30 Android 把 Back 映射为 `NamedKey::BrowserBack`（egui `Key::BrowserBack`），q1-app 未处理；页面只有按钮导航 | q1-app 页面历史栈 `go_back()` + 处理 `Key::BrowserBack`（先关浮层→返回上一页→主页面关闭视图）；shell 单测 |
| 5 | Android 不能输入中文 | winit 0.30.13 Android 后端无 `WindowEvent::Ime`，只有按 `KeyCharacterMap` 映射的硬件键；NativeActivity 下系统输入法提交的中文进不了 egui | `android/src/ime_bridge.rs`：JNI `EditText` 输入代理（透明/隐藏），egui 请求 IME 时显示并 `showSoftInput`，轮询文本差异注入 `egui::Event::Text` 等；无法真机验证需写清验证步骤 |
| 6 | 桌面端不能输入中文 | 待查：egui-winit 0.38.1 在 Windows 的 IME 链路（`WindowEvent::Ime` → `ImeEvent`）与项目自绘 `TextEdit` 的组合；需确认是否项目侧原因（焦点/`ui.put`/样式） | 调查 + 修复；egui 事件注入单测；如属 winit/egui 上游限制则给出可落地补救（自绘输入/原生编辑框） |
| 7 | 大量其他 BUG | 发布前仅子代理自测+冒烟，未做真机/GUI 走查 | 功能补齐后统一回归：桌面 GUI 运行态截图（Mesa llvmpipe）、手机端 `mobile_preview` 截图、真实服务端副本联调、全量测试、独立 Verifier 走查 |
| 8 | 电脑端要加签名 | release exe 未签名 | 自签名 Authenticode（证书私钥不入库，公钥 `.cer` 可入库；脚本 + 签名后构建便携包 + `Get-AuthenticodeSignature` 验证）；文档说明自签名需用户手动信任 |

## 2. 阶段 A：S3 功能补齐（子代理并行）

| 子代理 | 负责 | 写范围 |
| --- | --- | --- |
| `f-server` | 服务端后置（S3-V S1–S13 余项、rubric 回写内联、AI 提示词/基线接入执行器、`/reviews/pending` 与 `/jobs` 加 `total`、pending 提交人字段、账户管理 API `GET/PATCH /admin/users`） | `server/app/**`、`server/tests/**`（`test_demo_pack.py` 除外）、`shared/openapi/q1-server-v1.yaml`（经 `tools/gen_openapi.py`）、`docs/plans/S3-V-FOLLOWUP-20270101.md` |
| `f-desktop-func` | 桌面 P1/P2 写接口补齐（D-09/D-10/D-11/D-12/D-13/D-14/D-15/D-17/D-18）、概念扩展转正、页面文案清理 | `desktop/src/ui/state.rs`、`remote.rs`、`views.rs`、`demo_p12.rs`、`pages/mod.rs`、`pages/d09..d18.rs` |
| `f-desktop-layout` | 桌面黑边（响应式 Canvas）、侧栏/顶栏/状态行/弹窗/toast、D-01～D-08 与设置页响应式与文案清理、`q1-ui` 文案常量、桌面中文输入调查修复、UI 打磨 | `desktop/src/ui/mod.rs`、`kit.rs`、`demo.rs`、`pages/d01..d08.rs`、`pages/misc.rs`、`desktop/src/main.rs`、`args.rs`、`clients/crates/q1-ui/src/**` |
| `f-mobile` | 手机 M-12 加入选题单真实写、M-10/M-15 本地持久化、M-18 提交人提前置灰、M-17 真实上传/重试（最大可行）、返回键、Android 中文输入 IME 桥、文案清理 | `clients/crates/q1-app/**`、`clients/crates/q1-core/**`、`android/**` |
| `f-demo` | 演示数据包扩充（教学路径/选题单/回响/练习/批阅/任务/笔记/提示词）+ 文案自然化 + 重建演示库 | `shared/samples/demo-pack/**`、`tools/demo_data/**`、`server/tests/test_demo_pack.py` |

接口契约（并行双方按此对齐，最终以 f-server 实际 OpenAPI 为准）：
- `GET /api/v1/admin/users`（admin）→ `{"items":[{"id","username","display_name","role","created_at","updated_at"}],"total":N}`；`PATCH /api/v1/admin/users/{user_id}` body `{"role":"admin"|"member"}` → 用户对象；不能移除最后一个 admin；非 admin 403。
- `GET /api/v1/reviews/pending?include_meta=true` 每项增加 `submitted_by`（用户 id）与 `submitted_by_name`（显示名，可空）。
- `GET /api/v1/reviews/pending`、`GET /api/v1/jobs` 返回 `total`。
- 其余新增/变更以 `shared/openapi/q1-server-v1.yaml` 与 `docs/plans/S3-V-FOLLOWUP-20270101.md` 为准。

## 3. 阶段 B：Lead 自检自修与发布前回归（功能补齐后）

1. 桌面端签名：`tools/release/sign_windows.ps1`（自动用当前用户证书存储中的 `Q1 Preview Code Signing` 自签名证书；无则生成；私钥/证书不入库，导出公钥 `tools/release/q1-preview-codesign.cer` 可入库）；`target/release/q1-desktop.exe` 签名 → `Get-AuthenticodeSignature` 验证 → `build_preview.py` 重打包（zip 内 exe 为已签名版）→ 更新 SHA256SUMS。
2. 桌面黑边与布局：在 llvmpipe 下对 1280×720 / 1440×900 / 1920×1080 / 2560×1440 及全屏截运行态图核对（`Q1_WINDOW`/F11）。
3. 桌面中文输入与 Phone 中文输入、返回键：代码级单测 + 真机步骤（无设备，如实说明）。
4. 演示库：重建 `demo-data`，便携包冒烟 + 桌面端真实副本联调逐页（确认 D-02/D-03/D-08/D-10/D-15/D-16/D-17 有内容）。
5. 全量回归：`cargo fmt --all -- --check`、`cargo clippy --workspace --all-targets -- -D warnings`、`cargo test --workspace`、服务端全量 `pytest`、ruff、`gen_openapi.py --check`、重建 APK 与便携包并冒烟。
6. 独立 Verifier 走查（新代理 `f-verifier`）对照用户 8 条问题逐项复核。
7. 文档：STATUS、CHANGELOG、RELEASE-NOTES（v0.1 预览已发布后的说明）、AGENTS 流程要求「先功能后统一修复」；更新后是否发布由用户决定（本轮不 commit/push，除非用户指示）。

## 4. 验收标准

- 用户 8 条问题逐条有修复代码与验证证据（不能验证的如实写明原因与真机步骤）。
- S3 范围内原「未接写接口/概念扩展/服务端后置」清单逐项为「已接/已修/明确不做并说明」；界面不再出现设计稿/概念稿字眼。
- 全量测试通过；构建产物已签名（exe）、SHA-256 记录；工作区改动由 Lead 汇总进 STATUS。

## 5. 完成记录（2027-01-02 上午）

### 5.1 阶段 A：S3 功能补齐（多子代理 + Lead 整合）

| 子代理 | 产出 | 状态 |
| --- | --- | --- |
| `f-server` | 服务端 S3-V 后置收口（见 [S3-V-FOLLOWUP-20270101](S3-V-FOLLOWUP-20270101.md)）：新题型 PATCH 所有权 403、`/ai/chat` max_tokens clamp + provider 并发 + 账号 30 次/60s 限流、出网 allowlist 默认拒绝、执行器整体 deadline / 3xx / 4 MiB / 慢滴流、备份 counts 版本区分、17 个 cursor 列表 `total` + pending 提交人、rubric 审核通过回写内联 rubric、已发布提示词 + 基线注入执行器、`GET/PATCH /api/v1/admin/users`；OpenAPI **109 paths / 158 ops / 143 个 422 / 20 tags** | done（Lead 复跑全量 3367 passed） |
| `f-desktop-func` | D-09 新建出处；D-10 路径新建/编辑/删除；D-11 新建节点/父节点编辑；D-12 新建/编辑题目；D-13 新建/编辑题型卡/加入选题单；D-14 账号列表与改角色（`/admin/users`）；D-15 新建任务；D-17 加入/移除条目/A4 预览；D-18 交卷与退出保护；P1/P2 页面与演示数据文案清理 | done |
| `f-desktop-layout` | 响应式 `Canvas`（`vw/vh` 铺满，去暗角，侧栏/顶栏/状态行/弹窗按 `vw/vh`）；P0 页面与设置页响应式；`q1-ui::copy` 文案改产品口径；`win_ime.rs` 桌面 IME 兜底（ImmAssociateContextEx） | done |
| `f-mobile` | 系统返回键（`Key::BrowserBack` → 浮层 → 历史栈 → 首页退出）；Android JNI `EditText` 输入代理（`android/src/ime_bridge.rs`，jni 0.22）；M-12 加入选题单真实写；M-18 提交人提前置灰；M-10/M-15 本地持久化（`storage.rs`）；M-17 真实重试识别；文案清理 | done |
| `f-demo` | 演示库扩充（教学路径 1、选题单 2/11 项、回响 12、练习 4、批阅 4、任务 5、笔记 6/7 版本、提示词 1/1、备份 1）；展示文案自然化；`test_demo_pack.py` 4→5 | done |
| `f-desktop-adapt` | D-09～D-18 写死坐标改 `Canvas` 响应式辅助（`right_w/body_h/col_x` 等，1440×900 基准不变） | done |

### 5.2 阶段 B：Lead 自检自修（对应用户 8 条反馈）

| 用户反馈 | 修复 | 验证 |
| --- | --- | --- |
| 全屏还是有黑边 | 响应式 `Canvas`：`scale=min(w/1440,h/900)`，逻辑宽高 `vw≥1440`、`vh≥900` 铺满窗口；删画布外暗角；侧栏/顶栏/状态行/toast/弹窗/D-01～D-18 全部按 `vw/vh` 布局 | `desktop` 167 tests（含 `canvas_is_full_bleed_at_common_resolutions` 等）；f-desktop-layout 在 1280×720 实窗口截图 d01/d03 无黑边 |
| PC 演示库有问题 | 演示库补全到各页有内容（见 5.1 f-demo）；`.cache/demo-build/demo-data/q1.db` 重建 856,064 B（SHA-256 `b0aa9287…`），含 `backups/` | 便携包冒烟（见 5.3）；f-demo 两账号 TestClient 各接口 200 且条数合理 |
| UI 十分粗糙、概念图字眼在界面上 | 状态行右下角 `DESIGN_APPROVED` 改为「本地优先 · 自建实例」；界面/演示数据去「概念扩展 /（演示）/ 占位 / 待接 /（虚构）/ 自编示例 / 仅用于版式演示 / 总体方案 · 审核通过」等；`widgets::button` 等字号下限（10pt）导致小画布文字溢出→改为随高度等比（`clamp(3.0, …)`）；`starmap` 节点半径/标签/pan 按 `Canvas::scale` 缩放 | 文案扫描：非注释字符串 0 处设计稿字眼（`.tools/scan-copy.txt`）；MuMu 竖屏截图：万卷库首卡「七段详情 / 加入选题单」不再重叠；星图 14 节点正常 |
| 手机系统返回无法使用 | `q1-app` `system_back()`：关浮层 → 历史栈回退 → 首页 `ViewportCommand::Close`；`Q1App::ui` 处理 `Key::BrowserBack`（输入焦点时先收键盘） | `q1-app` 111 tests（含 `system_back_closes_overlay_then_walks_history_then_exits`）；MuMu 实测 logcat `back key → Page (screen=Home, history=0)` 且截图回到首页星图正常 |
| 双端都不能输入中文（手机） | 根因：winit 0.30.13 Android 无 `WindowEvent::Ime`。新增 JNI `EditText` 输入代理（透明 1×1，`showSoftInput`，每帧轮询文本 diff → `Event::Text/Backspace` 注入 egui）；输入期间 50ms 重绘 | `platform::text_delta_events` 单测 + egui TextEdit 集成测试；MuMu：点输入框 `mInputShown=true` / `onShown`（需 `settings put secure show_ime_with_hard_keyboard 1`，模拟器默认隐藏软键盘）、`input text demo_admin` 经 JNI 桥进入 egui 输入框 |
| 双端都不能输入中文（桌面） | 根因：winit Windows `set_ime_allowed` 以 `SM_IMMENABLED` 为门（本机为 0）跳过 `ImmAssociateContextEx`。新增 `desktop/src/win_ime.rs` 兜底（按 egui `IMEOutput` 意图切 `IACE_DEFAULT/IACE_CHILDREN`）；`kit.rs` 加 IME 事件注入测试 | `desktop` 167 tests（`ui::kit::ime_tests` 2 条）；真实窗口点击输入框后 `ImmAssociateContextEx_ok=1` + `SendInput(UNICODE)` 中文进入输入框；**未做真实输入法键盘交互验证** |
| 大量其他 BUG | 手机字体：`install_fonts` 选 `.ttc` 的 SC face（NotoSansCJK index 2，原 index 0 是日文字形）并新增 `theme::bold` 真粗体族（`kit::bold` 接入）；桌面 IME 兜底；星图缩放适配；见上 | MuMu 竖屏截图：标题粗体、简体字形正确；`q1-ui` 25 tests（含 `ttc_face_index_picks_sc_face_when_local_font_is_available`） |
| 电脑端要加签名 | `tools/release/sign_windows.ps1`（自签名代码签名证书，私钥只在本机 `Cert:\CurrentUser\My`，只导出公钥 `.cer`）；`build_preview.py` 默认调用并复制 `.cer` 进便携包；`USAGE_TXT` 增加代码签名说明 | `SIGN_OK`（证书 `CN=Q1 Preview Code Signing (Paimon Adventure Notes), O=Teyvat Sparkle`，指纹 `7C2D153038D4C5CCB258CF919367A5530FE3CD77`）；`Get-AuthenticodeSignature` 显示 SignerCertificate 匹配；状态 `UnknownError`（自签名根不受信任，属正常，导入受信任根后为 Valid） |

### 5.3 最终验证（2027-01-02）

- 服务端全量 pytest：**3367 passed in 674.12s**（exit 0）；ruff check `All checks passed!`；ruff format `125 files already formatted`；`gen_openapi --check` 通过（109 paths / 158 ops / 143 个 422 / 20 tags）。
- Rust：`cargo fmt --all -- --check` 通过；`cargo clippy --workspace --all-targets -- -D warnings` 通过；`cargo test --workspace` **382 passed**（android 3、q1-app 111、q1-core 76、desktop 167、q1-ui 25），0 failed。
- 产物：见 [V0.1.1-PRERELEASE-REPORT](V0.1.1-PRERELEASE-REPORT.md)（Android arm64 APK 0.1.0-preview.20270102、桌面签名 exe、Windows 便携 zip、SHA256SUMS；便携包冒烟与桌面自动接入冒烟）。
- 未验证/边界：真实中文输入法 commitText（模拟器无中文键盘，链路已通）；桌面真实输入法（仅事件注入 + 兜底，需用户实测）；桌面 GUI 逐页运行态截图（仅 d01/d03 1280×720 与本次模拟器验证）；arm64 真机（本机无设备，MuMu 为 x86_64 测试包）；`d09..d18` 的 `modal_panel` 已改 `c.vw/c.vh` 居中。
- 本轮**未 commit / 未 push / 未发布**（用户未指示）；改动在工作区，由 Lead 汇总进 STATUS。
