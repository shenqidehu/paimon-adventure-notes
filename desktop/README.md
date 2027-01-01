# desktop/ — Windows 控制中心（S3-D2 桌面端 P0 生产 UI）

Rust + egui/eframe 0.38 原生 exe（x86_64 GNU 工具链 + winlibs MinGW-w64）。**无 Tauri / WebView2 / Vue / Vite / TypeScript / pywebview / Node 构建链**。

- **当前状态（2027-01-01 晚，v0.1 发布，最新）**：用户批准 P1/P2 效果图并反馈 PC 实测两项 → ① **P1/P2 十页全部实现**：D-09 出处簿、D-10 教学路径配置、D-11 知识库管理、D-12 题库管理、D-13 万卷库题型卡、D-14 账户与角色、D-15 任务队列、D-16 备份与恢复、D-17 卷轴工坊选题单与四阶矩阵、D-18 全屏做题区（新 `ui/{views.rs,demo_p12.rs,pages/d09..d18.rs}`；导航 4 组 20 项；`Page::Exam` 全屏无侧栏；`Q1_DESKTOP_SCREEN=d09..d18` 与关键态 `Q1_D11_MODAL`/`Q1_D12_DUP`/`Q1_D17_DRAWER`/`Q1_EXAM_CONFIRM`/`Q1_EXAM_ELAPSED`；未接写接口/概念扩展按效果图口径置灰或演示，见 RELEASE-NOTES §5.9；DELETE 走 desktop 自研最小 HTTP/1.1 仅 http://）。② **多分辨率支持**（Lead）：`ui/mod.rs::fit_window_size` 首帧按主显示器逻辑尺寸自适应窗口（默认 1440×900 放不下时缩为屏宽 94%×屏高 88%，下限 960×560 不超屏）、`with_clamp_size_to_monitor_size(true)`、最小窗 960×560、逻辑画布 1440×900 等比缩放居中、**F11 全屏 / Esc 退出全屏**、设置页显示当前窗口逻辑尺寸+系统 DPI+全屏按钮。③ **接入本地数据**（Lead）：`local_data.rs` 启动自动探测/复用或拉起本机服务端——便携包（`python/` + `server/app` + `demo-data/q1.db`）用内置 Python 指向 demo-data；仓库（`.venv` + `server/data/q1.db`，尊重 `Q1_DB_PATH`）；`ui/state.rs::auto_connect_local` 对演示库自动登录 `demo_admin` 并加载，真实本地库 401 回退「请登录或注册」（不报连接失败）；`Q1_AUTO_LOCAL_OFF=1` / `Q1_OFFLINE=1` / `Q1_REMOTE_URL` / 指定 `Q1_DESKTOP_SCREEN` 跳过；自动拉起的服务端随窗口退出终止；设置页显示本地来源与规则；`--help` 文案更新（去掉「开发占位窗口」）。**验证**：`cargo test -p q1-desktop` 105→**133 passed**、clippy/fmt 通过；子代理离线性进程冒烟 14 次 + 真实服务端副本联调 168 条访问无 4xx/5xx；Lead 自动接入本地冒烟通过（新 exe 启动自动拉起本地服务端→health 200、16 题→清理后关闭）。**release**：`q1-desktop.exe` **29,812,443 B**（SHA-256 `a8cacc014abfaaabfe82e267159e8eb3eaddf25b1191f71b6998d644002427ff`），随 v0.1 便携 zip（25,680,971 B，SHA-256 `f663ac1382ae03669e4c152b7d144ee0c918826f225cdfddf5ea6bd87c612678`）发布。未做 GUI 运行态截图（本机硬件 GL 白屏）。
- **当前状态（2027-01-01 S3 收口）**：D-01、D-04～D-08 真实 API 接线完成（`s3-desktop-wire` 两轮；离线/未连接回原演示态与验收开关）：D-01 真实待审（`include_meta` 标题摘要、分页累计总数与 6 类分布）、任务（总数/失败）、备份（仅 admin，403 显示无权限）、health/capabilities；D-04 本地 OpenAI 兼容 AI 配置（`AiForm` 仅内存、Key 掩码、Debug 脱敏、云端地址首次/切换需确认、错误只显示状态码+错误码、不阻塞 UI 的 `q1-ai` 线程、演示降级）；D-05 真实批次列表/新建/详情 + 资产上传（`POST /assets` raw body）→ 建页 → mock 识别 → 自动刷新（路径输入或内置示例图 `ticker-tape-sample.png`；预检空文件 422/20 MiB/类型白名单+魔数）；D-06 真实条目字段只读展示、提交审核、题干/答案可编辑并 `PATCH /ingest/items/{id}`（只发 `stem`（含原 latex/figure_refs）与 `answer`，`edited`/version+1 回填）、锁态拦截；D-07 真实待审列表/类型筛选/详情（按对象类型 + 审计 20 条）/确认弹窗/决定（admin 才可点、自审 403 `SELF_REVIEW_FORBIDDEN`、非法流转 409 toast）；D-08 真实批阅会话/创建（用题目内联 rubric）/判点（路径用 `point_id`）/定稿/写回（pending 定稿、已定稿判分本地预检 + 服务端 409；无 rubric 降级保留）。`active_batch_id` 修复 Data 刷新打回第一个批次。`cargo test -p q1-desktop` **105 passed**（+19 新测试）、clippy/fmt 通过；release exe `target/release/q1-desktop.exe` **28,345,194 B**（`.rsrc` 0x2adb8；`--help` exit 0）。**仍未接/边界**：D-02 批量框选与 D-03 演示辅助；D-05 手动建条目/导入包 CLI（识别仅 mock）；D-06 只可编辑题干与答案（其余字段只读）；D-07 无「已通过对象」列表入口（archive 命令与权限已接，按钮在真实待审面板恒置灰）；D-08 未接 `rubric_id` 选择、`summary`（阅笺）编辑、`asset_id` 答卷；D-01 待审/任务总数由分页累计（上限 2000 条，服务端两接口无 `total`）；未做 GUI 运行态截图（本机硬件 GL 白屏）。**v0.1 预览候选**已打包到 `dist/paimon-adventure-notes-0.1.0-preview.20270101-windows-x64{,.zip}`（先审后发未发布）；P1/P2 页面待用户审批 `docs/design/ui-p12/`。
- 当前状态（2027-01-01，S3-D2）：**桌面端 P0 生产 UI 已落地**——`docs/design/ui-p0/` 的 P0 效果图于 2026-12-31 经用户批准后，本 crate 用自研 `ui/` 模块（Rust + egui 0.38，Painter 自绘）实现 D-01～D-08 八个生产页面 + 设置 + 6 个 P1/P2 占位页；托盘、开机自启、本地服务管理（健康检查/拉起/轮询/退出清理）与 CLI 原样保留。
- **2027-01-01 后续（真实 API 接线 + 图标）**：`src/ui/remote.rs` 后台线程接真实服务端 API（连接/断开/刷新/写笔记/入回响；真实星图、知识总结卡、按节点过滤的笔记、回响 summary.total、新题型/选题单摘要；离线/连接中/失败回演示数据；`Q1_REMOTE_URL/USER/PASS/REGISTER` 验收变量）；应用图标改用用户提供的 `cel-shading-curious`（exe 资源 ico + 窗口 64×64 `with_icon` + 托盘 32×32 嵌入像素，`build.rs` 用 windres 编 `.rsrc`）。D-01 内容、D-04～D-08 当时仍为演示数据；测试 86 passed。（第一轮记录；当日 S3 收口中已完成真实接线，见上一行）。
- 复用共享 `q1-ui`（`theme` 颜色/圆角/字体、`motion::{Animated01,Toast,ease_out_cubic,breathe,twinkle}`、`widgets::*`、`starmap::{StarMap,StarMapView,draw,hit_test}`、`starfield::{generate_stars,paint_background}`）；未改 `q1-ui`/`q1-app`/`q1-core`。`q1-app` 仅保留用于窗口标题 `app_title()`，不再实例化 `Q1App`。
- 边界：不包含反代/上游适配代码；不预置任何 AI provider/密钥/云端地址；不读取/不写入 `server/data/`（真实库）；未使用官方素材（图标为用户提供的图标包 cel-shading-curious：exe 资源 ico + 窗口 64×64 + 托盘 32×32；未连接/离线时界面用自编演示数据）。
- 必读：[AGENTS.md](../AGENTS.md)、[TASK-S3-01](../docs/plans/TASK-S3-01.md)（S3-01-C）、[规范 04 安全与隐私](../docs/standards/04-security-and-privacy.md)、[STATUS](../docs/plans/STATUS.md)。

## 1. 文件结构

| 文件 | 职责 |
| --- | --- |
| `src/main.rs` | 入口：解析 CLI → 自启 CLI → 服务管理 CLI → 打开 `eframe` 窗口（1440×900，可缩放，最小 1100×700）；`DesktopApp` 持 `ui::DesktopUi`，在 `eframe::App::logic` 中轮询托盘命令并用 `ViewportCommand` 操作主窗口；持有 `ManagedServer` 守卫（退出即终止子进程） |
| `src/ui/mod.rs` | 桌面 UI 根：`Canvas`（逻辑 1440×900 等比缩放居中）、全屏星空底、左侧导航 216（15 项 + 选中态滑动指示条）、顶栏 56（标题/副标题、连接状态、账号、搜索、动效开关）、底部状态行 28、Toast、D-07 决定确认弹窗（遮罩淡入 + 卡片滑入） |
| `src/ui/state.rs` | `DesktopState`（页面路由、动效量、各页交互状态与动作）、`Page`（8 P0 + 设置 + 6 占位）、`page_route`、`apply_env_overrides`、纯函数（错峰淡入、导航指示条插值、侧栏宽度、diff 行淡入、弹窗遮罩/位移、得分占比）与新增单测 |
| `src/ui/demo.rs` | 自编演示数据（导航分组、D-01 待审摘要/能力清单/备份、D-02 18 节点星图与知识树、D-03/04 笔记与问派蒙、D-05 文件队列/校验、D-06 字段/校验、D-07 待审行/审计、D-08 采分点/识别文本） |
| `src/ui/kit.rs` | 桌面绘制辅助：卡片/标题/胶囊/键值/段落、按钮与筛选胶囊包装、单行/多行输入框、开关、进度条、提示条、虚线框、流程条（当前站 7s 呼吸）、答卷照片示意（浅色纸 + 手写线 + 金色题号框 + 打码块）、卡片错峰淡入 |
| `src/ui/pages/` | `d01.rs` 控制中心总览、`d02.rs` 知识星图工作台、`d03.rs` 笔记页 + 问派蒙侧栏、`d05.rs` 数据上传/导入、`d06.rs` 录入校对工位、`d07.rs` 把关台审核、`d08.rs` 批阅台、`misc.rs` 设置（验收开关）+ 占位页；`mod.rs` 页面元信息、底部状态行文案与分发 |
| `src/args.rs` | 纯函数参数解析与 `--help` 用法文本（未知参数/缺值/自启动作冲突报错；不触碰注册表/网络/进程） |
| `src/autostart.rs` | 开机自启：`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 下 `REG_SZ` 值 `PaimonAdventureNotes`，数据为 `"<当前 exe 路径>" --autostart`（windows-sys 0.61 直调 `RegOpenKeyExW/RegSetValueExW/RegDeleteValueW/RegQueryValueExW`，64 位视图 `KEY_WOW64_64KEY`） |
| `src/service.rs` | 本地服务端管理：URL 解析、手写最小 HTTP/1.1 GET 健康检查、响应解析（Content-Length / chunked）、健康 JSON 校验、`ManagedServer` 启动/轮询就绪/退出终止、默认 uvicorn 命令构造、`--server-command` 切分 |
| `src/tray.rs` | Windows 系统托盘：`tray-icon` 0.29 在独立线程创建托盘图标/菜单并跑 Win32 消息泵；菜单（显示窗口/退出）与左键单击事件经 `std::sync::mpsc` 发回主线程；egui `Context::request_repaint()` 唤醒主循环 |
| `src/icon.rs` | 应用图标入口：`tray_icon_rgba()`（32×32 RGBA）与 `app_icon()`（`egui::IconData` 64×64），像素来自 `icon_data.rs`；主图标 cel-shading-curious（`assets/icons/`） |
| `src/icon_data.rs` | 图标像素常量（`APP_ICON_64_RGBA`、`TRAY_ICON_32_RGBA`，由 `.tools/apply_icons.py` 从 `assets/icons/cel-shading-curious/icon-64.png` / `icon-32.png` 生成） |
| `build.rs` + `icons/app.rc` / `icons/app.ico` | 构建脚本：windres 把多尺寸 ico（16–256）以 COFF 目标编入 exe 资源（`.rsrc`）；找不到 windres 时只 warning |
| `src/ui/remote.rs` | 真实 API 接线：后台线程 mpsc（Connect/Refresh/Disconnect/CreateNote/AddEcho → Connected/Data/Notes/Echo/Info/Error/Disconnected）、`RemoteData`/`RemoteState`（口令 Debug 脱敏、`is_ready`）、`build_star_map`/`parse_note`/`relation_groups` 等与单测 |

## 2. 依赖（尽量轻、纯 Rust）

- 新增（`desktop/Cargo.toml`，仅 `cfg(windows)` 目标）：
  - `tray-icon = "0.29"`（`default-features = false`，关掉 Linux 的 libappindicator/GTK 依赖；其传递依赖为 `muda`、`crossbeam-channel` 等；不引入 winit/tao/WebView）。
  - `windows-sys = "0.61"`，特性 `Win32_Foundation`、`Win32_System_Registry`、`Win32_System_Threading`、`Win32_UI_WindowsAndMessaging`（注册表、`CREATE_NO_WINDOW`、托盘线程消息泵）。
- 新增（workspace 已有定义）：`serde_json`（健康检查 JSON 解析）、`q1-core`（`DEFAULT_LOCAL_BASE_URL`、`normalize_base_url`、`USER_AGENT`、`API_V1_PREFIX`）、`q1-ui`（主题/动效/组件/星图/星空）、`egui`（直接依赖，与 eframe 0.38.1 同版本；未引入新 crate）。
- 未引入：tokio、reqwest、ureq、hyper、openssl、任何 Web/JS/Node 工具链。
- `Cargo.lock`（仓库根，Lead 维护）由 cargo 在首次构建时自动更新以锁定 `tray-icon 0.29.0` / `muda 0.22.3` / 新启用的 windows-sys 特性；未手工编辑。
- 环境：Rust 1.101.0 `stable-x86_64-pc-windows-gnu`；`PATH` 需含 `$HOME/.cargo/bin` 与 `$HOME/.local/mingw64/bin`（winlibs gcc/as/dlltool）。构建产物在 workspace 的 `target/release/q1-desktop.exe`（workspace 共享 target，`desktop/` 下没有独立 target 目录）。

## 3. 当前能力

### 3.1 窗口与生产 UI（P0 D-01～D-08）

- `eframe::run_native`：窗口标题 `Paimon's Adventure Notes`，初始 1440×900（可缩放），最小 1100×700；逻辑画布 1440×900，`scale = min(w/1440, h/900)`，等比缩放居中；全屏星空底（`q1_ui::starfield::paint_background`，120 颗确定性星点）。
- 布局：左侧导航 216（学习 / 个人 / 数据处理 / 后台 4 组 15 项，可点击；选中态金色滑动指示条 + 淡金底）+ 顶栏 56（面包屑/标题/副标题、连接状态「已连接服务端 · 本地 127.0.0.1:8000」/「未连接服务端」、账号 `admin · 阿星（虚构）`、搜索（演示 toast）、动效开关）+ 主内容区 + 底部状态行 28（各页状态段 + 固定「总体方案 · 2026-12-30 审核通过」）。
- 页面：
  - **D-01 控制中心**：三统计卡（待审 3 / 失败任务 1 / 上次备份 昨天 03:12 · 校验通过）+ 待审摘要 3 条（标题摘要）+ 任务与备份（失败 1 + 重试 + 备份校验/演练/恢复）+ 能力清单 14 项（按 S3 已落地能力更新；未实现项集中置灰说明）。状态：未连接（`Q1_OFFLINE=1`）/ 待办为空（`Q1_EMPTY=1`）。
  - **D-02 知识星图工作台**：节点列表 232（可搜索/选中）+ 星图画布（复用 `q1_ui::starmap::draw`：滚轮缩放 0.8–1.8、拖拽平移、24px 命中、7s 呼吸、选中星环；知识树缩进列表可切换；课标/题型/思考方式置灰「接口未开放」；导出 toast）+ 详情 384（动量守恒：掌握度 42% / 题量 9 / 回响错题 3 / 笔记 2；知识总结四段；关联星点 chips；出处与状态；加入选题单（已落地，可点，toast 演示）/ 记一笔 → D-03 / 问派蒙 → D-04）。批量框选态：shift 点击或空白拖拽框选，显示「已选 N 个」，批量按钮置灰「概念扩展」。
  - **D-03 电脑端笔记页**（无仿书页特效）：左右深蓝面板 + 1px 描边 + 中缝 1px 竖线 + 3px 金点；左「总库只读」知识总结卡 + 典型例题（参考解析，非高考评分口径）+ 采分点解析；右「个人笔记」可写 + 输入条 + 附件（受力示意自绘 / 采分点对照表）+ AI 改写 diff 卡（−/＋ 前缀 + 左边线 + 删除线；只留草稿 / 撤销 / 确认应用；「已应用 · 可撤销」态）；教学路径筛选胶囊；未连接服务端时「提交把关台」置灰并写明原因。
  - **D-04 问派蒙侧栏**：常驻 380px（可收成 44px 窄条，宽度动画 44↔380）；被问笔记选中句紫色高亮 + 「就这个问」；上下文 chips；提示条（仅发送所选上下文 / 云端出网提示 / AI 只改个人数据）；用户气泡；AI 回答（AI 生成紫标 + 打字机 + 依据行）；建议动作 4 枚；写入个人笔记 / 提交把关台（未连接置灰）；未连接 AI 降级态（固定文案「未连接 AI · 可在设置里配置本地 API」）。
  - **D-05 数据上传 / 导入**：三栏（拖拽区空闲/悬停 + 文件队列 201/200/上传中 62%/415/413；导入包 manifest 通过 / dry-run 已完成 / 旧口径需 --rehash / 正式导入 / 重跑 dry-run / --rehash / 会拦校验 5 条 + 导入失败回滚态；批次三层 failed 重试 / edited 进工位 / submitted 锁定 + 三统计卡）。
  - **D-06 录入校对工位**：三栏 318 / 1fr / 300（原图对照：题号框「人工框选」、姓名班级打码「录入时已切掉」、识别器 mock/置信度 0.00/bbox=null、条目列表；结构化字段按 payload 顺序，评分细则未填 warn；状态只读「状态只能经把关台流转」；校验提示服务端 4 条 + 本地预检 4 条；保存校对 / 丢弃条目 / 提交审核）。待校对 / 已校对 / 锁定 / 丢弃态可切换；提交审核需 rubric 已填（否则 422 提示）。
  - **D-07 把关台审核**：对象类型/状态筛选胶囊（存疑只读占位）；待审 3 行（标题摘要）；对象详情；规则条 4 条；状态链；四动作（通过 / 修改后通过 / 驳回 可点 → 确认弹窗；存疑下架置灰「概念扩展」）；审核意见 2000 字计数 + 模板；审计时间线 3 条 + 决定后追加；置灰口径卡 + 演示视角切换（admin / 非 admin / 自审 / 非法流转）。
  - **D-08 批阅台**：三栏（答卷照片示意 + 识别文本 4 行可校对、存疑行 warn 虚线高亮；评分细则 v2 · 总分 8 + 5 采分点表（命中 3 / 存疑 1 / 未命中 1，合计 4/8，存疑 2 分待定）+ 存疑行「我来定」给 2/1/0 分或标存疑 + 新建评分细则内联表单 / 改这一条；批阅笺：得分 4/8、可隐藏总分、错因归类、不规范处清单、建议写法、回写区、回写回响 / 申诉修改）；无评分细则降级（`Q1_NO_RUBRIC=1`：整栏「参考解析，非高考评分口径」，不给分、不显示总分）。
- 动效（全部时间驱动；`reduce_motion` 下装饰动画全关）：页面切换淡入 + 轻微位移、导航选中指示条滑动、问派蒙侧栏宽度滑入、卡片错峰淡入（逐卡 0.04s 错峰）、按钮/胶囊 hover 过渡与 press、上传进度条与得分进度条/数字平滑、星图节点 7s 呼吸与选中星环、流程条当前站 7s 呼吸、Toast 淡入淡出、diff 行错峰淡入、弹窗遮罩淡入 + 卡片滑入。
- 未做页面（万卷库 / 卷轴工坊 / 回响 / 我的行囊 / 出处簿 / 任务队列）点击显示占位页（「P1/P2 页面 · 待出图审批后实现」+ 回控制中心按钮）。
- 关闭窗口（标题栏 × 或 `ViewportCommand::Close`）即退出应用；从 `run_native` 返回后 `DesktopApp` 被 drop → 托盘线程 join、`ManagedServer`（若有）kill + wait。
- 尚未实现：关闭到托盘/最小化到托盘、单实例、托盘常驻后台运行（当前关闭窗口=整体退出）。

### 3.1.1 验收环境变量与截图

- `Q1_DESKTOP_SCREEN`（别名 `Q1_SCREEN`）：`d01`～`d08` | `settings` | `library` | `workshop` | `echo` | `bag` | `sources` | `jobs`，直接进入指定页。
- `Q1_REDUCE_MOTION=1`：关闭全部装饰动效（也可点顶栏「动效 开/关」或设置页开关）。
- 状态开关：`Q1_OFFLINE=1`（未连接服务端）、`Q1_AI_OFF=1`（D-04 未连接 AI）、`Q1_EMPTY=1`（D-01 待办为空）、`Q1_NO_RUBRIC=1`（D-08 无细则降级）、`Q1_DIFF_APPLIED=1`（D-03 已应用）、`Q1_BATCH=1`（D-02 批量框选）、`Q1_TREE=1`（D-02 知识树）、`Q1_COLLAPSED=1`（D-04 窄条）、`Q1_DRAG=1`（D-05 拖拽悬停）、`Q1_IMPORT_FAIL=1`（D-05 导入失败回滚）、`Q1_ITEM=pending|edited|locked|discarded`（D-06 条目状态）、`Q1_PERSPECTIVE=admin|nonadmin|self|illegal`（D-07 视角）、`Q1_MODAL=1`（D-07 确认弹窗）、`Q1_SCORE=resolved|partial`（D-08 存疑已定 2 分 / 部分分 1 分）、`Q1_ECHO=1`（D-08 已回写）。
- 设置页（后台 / 设置）提供上述全部开关的点击切换，以及「重新探测服务端」（真实 `GET {base_url}/api/v1/health`，阻塞 ≤ 2s）。
- `Q1_WINDOW=1440x680`：验收辅助，覆盖窗口初始尺寸（默认 1440×900；仅用于小屏截图时让窗口外框落在屏幕内，逻辑画布仍 1440×900 等比缩放居中）。
- 截图：`.tools/desktop-shots.ps1`（PowerShell 7 运行；设置 `Q1_WINDOW=1440x680`、启动 debug exe、调用 `.tools/desk-printwin.ps1` 先移到 (0,0) 再 `PrintWindow` 到 `.tools/dsk-*.png`，共 31 个状态）。本机虚拟显示 1544×720 上需把 Mesa llvmpipe 的 `opengl32sw.dll` 复制为 `target/debug/opengl32.dll`（仅本机 `.tools` 验收环境，gitignored，不进仓库/构建）。

### 3.2 系统托盘

- 线程模型：`tray::TrayHandle::spawn(repaint)` 起独立线程，`TrayIconBuilder` 创建程序化图标 + 菜单（`显示窗口`、分隔符、`退出`），设置 `with_menu_on_left_click(false)`（左键单击/双击 → 显示窗口；右键 → 弹出菜单）；线程内循环：取 `muda::MenuEvent` / `tray_icon::TrayIconEvent`（`try_recv`，非阻塞）→ 经 `std::sync::mpsc::Sender<TrayCommand>` 发 `ShowWindow`/`Quit` → 调 `egui::Context::request_repaint()` → 用 `PeekMessageW/TranslateMessage/DispatchMessageW` 泵本线程 Win32 消息（托盘隐藏窗口与菜单回调需要）→ sleep 20ms。
- egui 侧：`DesktopApp::logic(&mut self, ctx, _frame)`（egui 0.38 的 `App::logic`，每次 `ui` 前调用、窗口隐藏时由 `request_repaint` 唤醒也会调用）轮询 `TrayHandle::try_recv()`：
  - `ShowWindow` → `ViewportCommand::Visible(true)` + `Minimized(false)` + `Focus`；
  - `Quit` → `ViewportCommand::Close`（与标题栏关闭同一退出路径）。
- 初始化握手：托盘线程先建图标/菜单/注册托盘，成功后才向主线程回报 `Ok(())`（`TrayHandle::spawn` 最多等 5 秒）；失败时 `spawn` 返回 `Err(原因)`，`main` 把原因打到 stderr 并**继续运行窗口**（托盘不可用不阻塞核心窗口/CLI）。
- Drop：`TrayHandle` drop 时置停止标志并 join 托盘线程，线程在创建它的同一线程内销毁 `TrayIcon` 与菜单。
- 已验证：GUI 运行时进程内存在主窗口（class `Window Class`，标题 `Paimon's Adventure Notes`，visible）与 tray-icon 的隐藏消息窗口（class `tray_icon_app`，不可见）；stderr 无“系统托盘不可用”输出（说明托盘注册成功）；菜单 ID→命令映射有单测。
- **未验证（如实记录）**：本环境无法用鼠标在通知区域真实点击托盘图标/菜单项，所以“点击『退出』窗口关闭、点击『显示窗口』窗口恢复/聚焦、左键单击显示窗口”这三条真实交互路径**没有人工点击验证**；其逻辑路径（菜单/左键事件 → `TrayCommand` → `ViewportCommand`）由代码与单测覆盖。交付后建议在桌面会话中人工点一次。

### 3.3 开机自启

- 位置：`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`，值名 `PaimonAdventureNotes`，类型 `REG_SZ`，数据 `"<当前 exe 路径>" --autostart`（路径带引号；命令行与 `args::parse` 的被动 `--autostart` 标志对应）。只写当前用户，不需要管理员权限。
- 只有显式 CLI 才写注册表：`--enable-autostart`（写/覆盖）、`--disable-autostart`（删，值不存在也算成功）。`--autostart-status` 只读查询。默认启动、`--autostart`、`--check-server`、`--start-server` 等都不改注册表。
- `--autostart` 本身只是被动标志：正常进入窗口，不触发任何写操作。
- 已实测（真实注册表往返，2026-12-31）：
  1. 实测前 `--autostart-status` → `开机自启：未启用`（`reg query … /v PaimonAdventureNotes` 返回“找不到”，初始无该值，无需备份原值）；
  2. `q1-desktop.exe --enable-autostart` → `已启用开机自启：… PaimonAdventureNotes = "D:\deepseekproject\Q1\target\release\q1-desktop.exe" --autostart`（rc 0）；
  3. `--autostart-status` 与 `reg query` 均显示 `REG_SZ` 值 `"D:\deepseekproject\Q1\target\release\q1-desktop.exe" --autostart`；
  4. `q1-desktop.exe --disable-autostart` → `已禁用开机自启（已删除注册表值 PaimonAdventureNotes）`（rc 0）；
  5. 再次 `--autostart-status` → `开机自启：未启用`，`reg query` 找不到该值（**已恢复到实测前状态**）；
  6. 再次 `--disable-autostart` → `开机自启未启用（注册表中没有 PaimonAdventureNotes，无需删除）`（rc 0，幂等）；
  7. `timeout 3 q1-desktop.exe --autostart` → 124（正常存活，不写注册表）。
- 单元测试只测命令行构造/常量/经由参数解析器的往返，不实际读写注册表。

### 3.4 本地服务管理

- 服务端地址：`--server-url <URL>`（或 `--server-url=<URL>`）；默认 `q1_core::DEFAULT_LOCAL_BASE_URL` = `http://127.0.0.1:8000`。只支持 `http://`（不支持 https；`parse_http_url` 拒绝非法 scheme/端口/用户信息/查询串）。规范化沿用 `q1_core::normalize_base_url`（去首尾空白、末尾 `/` 与 `/api/v1` 后缀；空输入回退默认——`parse_http_url` 额外拒绝空串）。
- 健康检查（`service.rs`，纯标准库 `std::net::TcpStream`，未拉 tokio/http 客户端）：
  - `GET {base}/api/v1/health HTTP/1.1`，头含 `Host`、`User-Agent: q1_core::USER_AGENT`、`Accept: application/json`、`Connection: close`；
  - 连接超时/读/写超时均为 2 秒（`PROBE_TIMEOUT`）；响应上限 64 KiB；解析状态行、头、`Content-Length` 或 `Transfer-Encoding: chunked`；JSON 用 `serde_json` 解析，要求 `status == "ok"`（`version` 可缺省），非 200/非 ok/非 JSON/连接失败均返回可读 `Err(原因)`；
  - `--check-server`：探测一次并打印 `服务端可用：http://127.0.0.1:8000/api/v1/health（status=ok，version=…）` 或 `服务端不可用：…（原因）`，随后退出；退出码 0=可用、1=不可用；不崩溃。
- 启动服务端（仅 `--start-server` 显式触发；默认启动应用**不自动拉起**）：
  - 找仓库根：从当前 exe 路径向上查找包含 `server/app/main.py` 的目录；开发期（cargo run）回退到编译期 `CARGO_MANIFEST_DIR` 的父目录（workspace 根）；找不到则报错并提示用 `--server-command`；
  - 默认命令：若 `<仓库>/.venv/Scripts/python.exe` 存在则用它，否则用 `PATH` 上的 `python`；参数 `-m uvicorn app.main:app --app-dir <仓库>/server --port <URL 端口>`；工作目录 = 仓库根；
  - `--server-command <CMD>` 覆盖默认命令（按空白切分，支持双引号/单引号包裹含空格的参数，反斜杠按字面保留；不经过 shell，无通配/管道展开；引号未闭合报错）；
  - `std::process::Command` 启动，Windows 下 `creation_flags(CREATE_NO_WINDOW)`，`stdin/stdout/stderr = null`（不弹控制台、不因管道阻塞；代价是看不到 uvicorn 的标准输出/错误，见“已知限制”）；
  - `ManagedServer` 记录 `Child`、启动命令（`pid` / `command_line()` 打印）、base URL；`wait_ready(20s)` 每 250ms 轮询健康检查（每次探测 2s 超时），并检查子进程是否提前退出（退出则立刻报 `服务端进程已退出（exit code: N）…`），总超时 20 秒；
  - 就绪后打印 `本地服务端可用：…（status=ok，version=…）` 并打开窗口；`ManagedServer` 作为 `DesktopApp` 字段存活，窗口正常退出（`run_native` 返回）时 `Drop` → `kill()` + `wait()`；
  - `--start-server --check-server` 组合 = 自检模式：启动 → 轮询就绪 → 打印 → 终止子进程并退出（不开窗口；退出码 0=就绪，1=失败）；用于自动化冒烟。
- 已实测（端到端用临时桩服务端，不启动仓库真实 FastAPI 应用、不触碰 `server/data/`）：
  - `q1-desktop.exe --server-url http://127.0.0.1:8123 --start-server --check-server --server-command "python <TEMP>\q1_stub_health.py 8123"` → `已启动本地服务端：pid=… 命令=python …\q1_stub_health.py 8123`、`本地服务端可用：http://127.0.0.1:8123/api/v1/health（status=ok，version=stub-health-0.1）`，rc 0；
  - 随后 `--check-server --server-url http://127.0.0.1:8123` → `服务端不可用：…（无法连接 …：connection timed out）`，rc 1；`netstat` 无 127.0.0.1:8123 LISTENING（只有 TIME_WAIT），进程列表无 `q1_stub_health` 残留 → 子进程已被终止；
  - 默认模式（不带 `--check-server`）：`--start-server --server-command "python <TEMP>\q1_stub_health.py 8124"` 启动后窗口存活、桩端口在监听；枚举到主窗口后发送 `WM_CLOSE` → exe 退出码 0 → 1 秒内桩端口关闭 → 子进程被终止（验证退出清理链路）；
  - 默认 uvicorn 命令的构造（程序名/python 选择/参数顺序/`--app-dir`/`--port`/cwd）、`--server-command` 优先级与引号切分、仓库根定位由单元测试覆盖；
  - **未实测**：真实启动仓库 uvicorn（避免触碰真实库 `server/data/` 与迁移写入；且 S3 期间服务端代码仍在变动）。首次真实联调时如遇 `.venv` 缺 uvicorn 或端口占用，按打印的 `启动服务端进程失败（…）：…`/`服务端进程已退出（exit code: N）` 排查。
- 未实现（MVP 范围外，记录）：后台常驻守护/崩溃自动重启/健康状态持续监控（当前只在启动时轮询一次，窗口存活期间不轮询服务健康）、服务端日志采集与展示（子进程标准流为 null）、sidecar 打包/安装形态（正式预览包是把服务端与 Python 运行时一起打包还是要求本机自备 Python/venv，待 Lead 在 V1 预览包形态确定后定；当前要求用户机器上已有 Python 3.12 + uvicorn 的 venv 或 PATH 上的 python）。

## 4. CLI

`q1-desktop.exe --help` 的输出（退出码 0）：

```
派蒙的冒险笔记 —— Windows 控制中心（q1-desktop，Rust + egui 原生窗口）

用法:
  q1-desktop.exe [选项]

窗口:
  (无参数)                  打开控制中心窗口（当前为开发占位窗口；不自动启动本地服务端）
  --autostart               由 Windows 开机自启拉起时附加的标志（正常启动，本身不改注册表）

本地服务（同机 FastAPI 服务端，默认 http://127.0.0.1:8000）:
  --server-url <URL>        服务端 base URL（仅支持 http://；默认 http://127.0.0.1:8000）
  --check-server            探测 GET /api/v1/health，打印“可用/不可用”后退出
                            退出码：0=可用，1=不可用
  --start-server            启动本地服务端（默认 uvicorn）并轮询健康检查；
                            就绪后打开窗口，窗口退出时终止该子进程
  --server-command <CMD>    自定义服务端启动命令（配合 --start-server；按空白/引号切分）
                            与 --check-server 同用：服务就绪后打印并终止子进程退出（自检用）

开机自启（HKCU\Software\Microsoft\Windows\CurrentVersion\Run，值名 PaimonAdventureNotes）:
  --enable-autostart        写入开机自启，命令行: "<当前 exe 路径>" --autostart
  --disable-autostart       删除开机自启值（不存在也算成功）
  --autostart-status        查询开机自启状态并打印后退出（只读）

其他:
  -h, --help                显示本帮助后退出

说明:
  * 默认启动应用不会修改注册表，也不会自动拉起服务端；
  * 托盘菜单（显示窗口/退出）由窗口应用内的后台托盘线程处理，无对应 CLI；
  * 三个自启操作互斥；--help 优先于其余全部选项。
```

- 退出码约定：`0` = 成功/服务可用/自启操作成功；`1` = 服务不可用、子进程启动失败、窗口运行失败或自启操作失败；`2` = 参数错误（未知参数、缺值、自启操作冲突、非法 `--server-url`）。
- 组合语义：`--start-server --check-server` = 启动→探测→打印→终止子进程→退出（自检，不开窗口）；自启动作可与 `--check-server`/`--start-server` 同用（先执行自启动作，成功后再做服务检查/启动）。
- release 构建为 Windows GUI 子系统（`windows_subsystem = "windows"`），不带控制台窗口；在 bash/管道/重定向下 CLI 文本（UTF-8）可正常被捕获（本 README 的验证即如此）；交互式双击 exe 不会打开控制台（正常，窗口模式）。在 cmd 交互窗口直接运行 `q1-desktop.exe --help` 看不到输出属 GUI 子系统的正常现象，请用 bash 重定向或 `> out.txt` 查看。

## 5. 验证记录（2026-12-31，命令均在 Git Bash + `PATH=$HOME/.cargo/bin:$HOME/.local/mingw64/bin:$PATH` 下，工作目录 = 仓库根）

| 命令 | 结果 |
| --- | --- |
| `cargo build -p q1-desktop --release` | `Finished release profile [optimized] target(s) in 2m 10s`（首次，含 tray-icon/muda 等依赖编译）；最终产物 `target/release/q1-desktop.exe`，26,087,253 字节（约 26.1 MB）；改动 tray/icon 后增量重建 `4.25s`–`22.30s` 通过 |
| `cargo test -p q1-desktop` | `test result: ok. 40 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 2.29s` |
| `cargo fmt -p q1-desktop -- --check` | 通过（无输出） |
| `cargo clippy -p q1-desktop --all-targets` | 本包 0 警告（仅共享 `q1-app` 有 1 条既有 `assertions_on_constants` 警告，不在本包写范围，未改） |
| `timeout 3 target/release/q1-desktop.exe` | 退出码 `124`（3 秒内存活、不崩溃、无 stderr 输出） |
| GUI 窗口枚举（Python ctypes 启动并枚举该进程窗口） | `window class='Window Class' title="Paimon's Adventure Notes" visible=True`；`window class='tray_icon_app' title='' visible=False`；`Winit Thread Event Target`；stderr 为空；`terminate` 后进程结束 |
| `q1-desktop.exe --help` | 打印上方用法，退出码 0 |
| `q1-desktop.exe --check-server`（后端未启动） | `服务端不可用：http://127.0.0.1:8000/api/v1/health（无法连接 127.0.0.1:8000：connection timed out）`，退出码 1，不崩溃 |
| `--start-server --check-server --server-command "python …\q1_stub_health.py 8123"` | 启动 pid 并打印命令；`本地服务端可用：http://127.0.0.1:8123/api/v1/health（status=ok，version=stub-health-0.1）`；退出码 0；随后同地址 `--check-server` 不可用（rc 1）、端口无 LISTENING、无桩进程残留 |
| `--start-server --server-command "python …\q1_stub_health.py 8124"` + 对主窗口 `WM_CLOSE` | exe 启动后存活、桩端口监听中；`WM_CLOSE` 后 exe 退出码 0；1 秒后桩端口已关闭（子进程被终止） |
| `--autostart-status` / `--enable-autostart` / `--disable-autostart` / `--autostart-status`（真实注册表） | 初始未启用 → 启用后 `reg query` 显示 `REG_SZ "D:\deepseekproject\Q1\target\release\q1-desktop.exe" --autostart` → 禁用后 `--autostart-status` 显示未启用、`reg query` 找不到该值（恢复初始态）；再次 disable 幂等成功 |
| `timeout 3 target/release/q1-desktop.exe --autostart` | 退出码 `124`（正常存活） |

单元测试（40 个，`cargo test -p q1-desktop`）覆盖：参数解析（默认/全部标志/等号形式/未知参数/缺值/空值/自启互斥/`--help` 优先/base_url 归一化）、自启命令行构造与经解析器往返/常量、托盘图标尺寸与像素断言/图标数据被 tray-icon 接受/菜单 ID 映射、URL 解析（合法与 12 种非法形态）、HTTP 响应解析（Content-Length、chunked、截断、非法状态行、非 200）、健康 JSON 校验（ok/degraded/缺字段/非 JSON）、本地桩服务上的探测成功/HTTP 503/连接被拒、轮询重试至就绪与超时、`--server-command` 引号切分、默认 uvicorn 命令构造（含 `.venv` 优先）、仓库根向上查找、`ManagedServer` 子进程提前退出报告与启动失败报告。

### 5.1 S3-D2 桌面端生产 UI 验证记录（2027-01-01）

| 命令 / 检查 | 结果 |
| --- | --- |
| `cargo test -p q1-desktop` | `test result: ok. 69 passed; 0 failed; 0 ignored`（既有 40 + 新增 29：Canvas 缩放居中、路由、导航 15 项、状态机、D-02 缩放/平移/框选/搜索、D-03 diff 应用/撤销、D-04 侧栏折叠与降级、D-05 导入/重试/回滚、D-06 条目状态机与 rubric 门禁、D-07 权限视角与决定弹窗/审计、D-08 得分与无细则降级、环境变量覆盖等） |
| `cargo clippy -p q1-desktop --all-targets -- -D warnings` | 通过（0 警告） |
| `rustfmt --edition 2024`（`src/main.rs`、`src/ui/**`） | 通过（既有 `args.rs`/`autostart.rs`/`service.rs`/`tray.rs`/`icon.rs` 未改） |
| `cargo build -p q1-desktop --release` | `Finished release profile [optimized]`，产物 `target/release/q1-desktop.exe`（26,679,478 字节） |
| PrintWindow 截图（`.tools/desktop-shots.ps1`，debug exe + `Q1_WINDOW=1440x680`） | 31 张：D-01（代表态/未连接/待办为空/减少动效）、D-02（星图/批量框选/知识树）、D-03（草稿/已应用/未连接）、D-04（展开/未连接 AI/44px 窄条）、D-05（代表态/拖拽悬停/导入失败回滚）、D-06（已校对/待校对/锁定/丢弃）、D-07（代表态/弹窗/非 admin/自审/非法流转）、D-08（代表态/存疑已定/部分分/无细则降级）、设置、占位页；逐张核对无文字重叠、无内容被裁 |
| release exe 启动 | 进程存活、窗口标题 `Paimon's Adventure Notes`（本机虚拟显示下 PrintWindow 对 release 窗口阻塞，截图用 debug exe 完成） |

## 6. 已知限制与风险

1. **托盘真实点击未人工验证**：托盘注册成功、隐藏消息窗口存在、事件映射单测通过；但“右键菜单点击显示窗口/退出、左键单击显示窗口”需在有桌面会话的机器上人工确认（自动化脚本无法定位通知区域的托盘图标）。
2. **关闭窗口 = 退出应用**：未实现关闭到托盘/最小化到托盘；`--autostart` 时窗口会直接显示而不是最小化到托盘。若产品需要“常驻托盘”，后续在 `DesktopApp::logic` 中拦截关闭请求（`ViewportCommand::CancelClose` + `Visible(false)`）即可，当前未做。
3. **服务健康只在启动时轮询一次**：窗口运行期间不持续监控服务端状态；服务端中途崩溃不会自动重启；设置页提供手动「重新探测服务端」，顶栏连接状态与各页置灰随演示开关 / 探测结果联动。
4. **服务端日志不可见**：子进程 stdin/stdout/stderr 为 null（避免控制台弹窗与管道阻塞）；uvicorn 报错只能通过 `--server-command` 自行重定向或在 bash 里手工运行观察。
5. **需要本机已有 Python + uvicorn**：默认命令优先 `.venv\Scripts\python.exe`，否则 PATH 上的 `python`；没有随包分发 Python/uvicorn（sidecar 形态待定）。若 `.venv` 存在但没装 uvicorn，子进程会立即退出并报 `服务端进程已退出（exit code: N）`。
6. **仅 `http://`**：健康检查不支持 https/TLS、代理、认证；`Host` 头直接取 URL。
7. **仅 Windows**：`tray.rs`/`autostart.rs` 依赖 Windows API 与 `cfg(windows)` 依赖，本 crate 只针对 Windows 构建；Linux/macOS 构建不在支持范围（`autostart` 有非 Windows 的报错桩，但 `tray.rs` 未做非 Windows 适配）。
8. **构建依赖网络**：首次构建需从 crates.io 下载 `tray-icon`/`muda` 等；`Cargo.lock` 更新由 cargo 自动完成。
9. **`--server-command` 不经过 shell**：不支持通配符、管道、`%VAR%` 展开；含空格的参数用引号包裹即可。
10. **打包与安装形态未定**：无安装包/卸载器/便携 zip 生成脚本；开机自启只写当前 exe 路径，若移动了 exe 位置需重新 `--enable-autostart` 覆盖。
11. **未实现单实例**：与自启/托盘常驻有关的单实例保护未做；重复启动会打开多个进程（自启值只有一个，不影响注册表正确性）。

## 7. 后续建议

- UI 审批通过后：在 `clients/crates/q1-ui` 实现批准的设计 token/组件与中文字体，在 `q1-app` 组装页面；本 crate 只需要把 `DesktopApp` 的 `inner` 装配保持即可，托盘/自启/服务管理代码无需改动；可在页面中展示服务状态（把 `service::probe_health` 的结果接入 egui 状态）。
- 若需要“关闭到托盘常驻”：给 `DesktopApp` 增加 `close_requested` 拦截（egui `ctx.input(|i| i.viewport().close_requested())` + `CancelClose` + `Visible(false)`），托盘“退出”时置标志再 `Close`。
- 预览包定型时确定 sidecar 形态：把服务端（Python 运行时 + 依赖）随包或改为单文件打包，并在 `service.rs` 增加对应的默认命令/路径解析。
- 在有桌面会话的机器上人工点一遍托盘菜单（显示窗口/退出/左键）并记录结果。

## 8. UI 审批 gate 说明

- P0 效果图（`docs/design/ui-p0/`）于 2026-12-31 经用户明确批准（Q1 可以；Q2–Q4 由 Lead 自定；Q5 符合逻辑；Q6 未出图状态实现时补上并全部加动画；Q7 命名无所谓）；本目录据此实现桌面端 P0 生产 UI（D-01～D-08 + Q6 状态 + 动画）。
- 托盘图标（`icon.rs`）是程序化生成的几何图形（深蓝圆盘 + 四角星），不使用官方素材。
- P1/P2 页面仍按规范 07：先出效果图 → 用户批准 → 再实现；当前点击导航显示占位页。
