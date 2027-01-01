# TASK-UI-P12-01 — P1/P2 生产 UI 实现（手机 M-10～M-18 · 电脑 D-09～D-18）＋ PC 实测反馈修复

- 状态：done（2027-01-01 完成：P1/P2 全部实现并测试、PC 两项修复完成、v0.1 预览版获批发布）
- 关联：[TASK-S3-01](TASK-S3-01.md)（S3 收口，P1/P2 为 S3 余下的审批后实现项）、[ui-p12 效果图 README](../design/ui-p12/README.md)、[S3-ACCEPTANCE-REPORT](S3-ACCEPTANCE-REPORT.md)
- 用户指令（2027-01-01 16:07 前后）：**「批准效果图。PC端实测：要增加对多分辨率的支持，以及接入本地数据，发布v0.1，全量推送。」** 随后：「**先做完后再发布也行**」。
- 审批结论：`docs/design/ui-p12/`（19 页 30 图 + 30 HTML + index + README）经用户批准，UI 审批 gate 对其开放；**未出图的次要状态**按 P0 口径在实现时补全并加动画；效果图 README 的 6 个待拍板问题（Q1–Q6）按推荐项执行（用户回复「批准效果图」未反对推荐项）。

## 1. 范围

### 1.1 手机端 P1/P2（`clients/crates/q1-app` + `q1-core` 读接口）

| 页 | 名称 | 实现要点 | 数据 |
| --- | --- | --- | --- |
| M-10 | 星卡翻卡 | 翻面、记住/待记/跳过、进度、翻面动画 | 客户端自编演示卡组（无服务端接口，概念扩展口径） |
| M-11 | 热身小练 | 复用 M-08 practice 状态机；小结 + 错题卡加入回响 | 真实 `practice` + `echo/items`（离线演示降级） |
| M-12 | 万卷库 · 题型卡 | 列表 + 详情七段 | 真实 `GET /question-types`、`/{id}`（离线演示卡） |
| M-13 | 卷轴工坊 · 选题单（只读） | 选题单列表 + 条目/分数/时长 | 真实 `GET /selection-sheets`、`/{id}` |
| M-14 | 回响 · 四阶链 | 四阶进度链 + 条目 + 推进一阶 | 真实 `echo/items`、`echo/summary`、`advance` |
| M-15 | 我的行囊 | 总览 + 统计 + 里程碑 | 真实数据统计或演示（无专属接口） |
| M-16 | 拍试卷 → 新星点候选 | 切题结果 + 新星点落图 | 无服务端接口（概念扩展，演示/占位口径） |
| M-17 | 手机拍照录入 | 批次 + 页面状态 + 失败重试 | 真实 ingest 批次读（或占位/演示，以实现为准） |
| M-18 | 待审精简决定卡 | 待审卡片 + 通过/驳回（admin、自审置灰） | 真实 `reviews/pending` + `decide` |

### 1.2 电脑端 P1/P2（`desktop/`）

| 页 | 名称 | 实现要点 | 数据 |
| --- | --- | --- | --- |
| D-09 | 出处簿 / 出处签 | 列表 + 详情（locator、核验、许可） | 真实 `GET /sources`、`/{id}` |
| D-10 | 教学路径配置 | 规则/覆盖列表 + 预览 + 应用（仅 admin） | 真实 `teaching-paths`、`apply-preview`、`apply` |
| D-11 | 知识库管理 | 节点表 + 详情 + 删除确认/级联口径 + 关系 | 真实 `knowledge-nodes`、`knowledge-edges`、`DELETE` |
| D-12 | 题库管理 | 题目表 + 详情 + 重复错误码 | 真实 `questions`、`/{id}` |
| D-13 | 万卷库 · 题型卡 | 列表 + 详情 + 加入选题单 | 真实 `question-types`（加入选题单按可用接口） |
| D-14 | 账户与角色 | 账号列表/权限表；无接口部分置灰并注明 | 当前登录账号真实；其余静态说明 |
| D-15 | 任务队列 | 列表/状态/失败详情 + 取消/重试（若接口已提供） | 真实 `jobs`（+ cancel/retry 若存在） |
| D-16 | 备份与恢复 | 列表/创建/校验/受控恢复（仅 admin） | 真实 `backups*`（含 `confirm=RESTORE`） |
| D-17 | 卷轴工坊 · 选题单与四阶矩阵 | 选题单 + 条目 + assemble；四阶矩阵概念扩展标注 | 真实 `selection-sheets`、`assemble`；矩阵演示 |
| D-18 | 全屏做题区 | 无侧栏/顶栏专注做题 + 交卷确认 | 真实 `practice`（离线演示题） |

### 1.3 PC 端实测反馈（Lead 亲自实现，desktop）

1. **多分辨率支持**（`desktop/src/ui/mod.rs`、`ui/state.rs`、`main.rs`、`ui/pages/misc.rs`、`args.rs`）：
   - 首帧按主显示器逻辑尺寸（egui points，`ViewportInfo::monitor_size`）自适应窗口：默认 1440×900 放不下时缩为显示器宽 94%、高 88%（上限 1440×900、下限 960×560 且不超屏）；`ViewportBuilder::with_clamp_size_to_monitor_size(true)`；最小窗口 1100×700 → **960×560**；`Q1_WINDOW` 覆盖保持。
   - `Canvas` 保持逻辑 1440×900 等比缩放居中（任意窗口尺寸/宽高比/DPI）；`fit_window_size` 纯函数 + 单测（1280×720、1366×768、1024×600、4:3、带鱼屏、竖屏、非法值）。
   - **F11 全屏 / Esc 退出全屏**（`ViewportCommand::Fullscreen`，仅状态变化时下发）；设置页显示「当前窗口逻辑尺寸 · 系统 DPI · F11 全屏」并提供「全屏 / 退出全屏」按钮；`diag_size`/`diag_ppp` 每帧更新。
2. **接入本地数据**（`desktop/src/local_data.rs`、`service.rs::ManagedServer::spawn_with_env`、`main.rs::auto_local_plan`、`ui/state.rs::auto_connect_local`、`ui/mod.rs::DesktopUi::new`）：
   - 启动时（默认）对回环地址自动接入：本机服务端已在运行 → 直接复用；否则发现本地布局并拉起——**便携包**（exe 同目录 `python/python.exe` + `server/app/main.py` + `demo-data/q1.db` → 内置 Python 启动 uvicorn，`Q1_DB_PATH`/`Q1_FILES_DIR` 指向包内 demo-data 演示库）或**仓库**（向上找到含 `server/app/main.py` 的仓库根 → `.venv/Scripts/python.exe` 或 PATH python，数据用服务端默认 `server/data/q1.db` 本地库，尊重外部 `Q1_DB_PATH`）。
   - UI 自动接入：对演示库用公开演示账号 `demo_admin / demo-admin-2027` 自动登录（`auto_login`），成功后 toast「已接入本地数据 · demo_admin」+ 加载真实数据；若本机是真实本地库（401），退回「本机服务端已就绪 · 请登录或注册后接入本地数据」，清空演示账号并保留登录表单（不显示为连接错误）。
   - 跳过自动接入：`Q1_OFFLINE=1`、`Q1_AUTO_LOCAL_OFF=1`、显式 `Q1_REMOTE_URL`、指定验收页面 `Q1_DESKTOP_SCREEN`/`Q1_SCREEN`（保持演示截图）。
   - 设置页连接区：标题右侧显示窗口尺寸/DPI；状态行显示本地数据来源（`本地数据 · 便携包演示库（q1.db）` 或 `本地数据 · 本机库（server/data/q1.db）`）；底部写明自动接入规则与关闭开关。
   - `--help`（args.rs USAGE）同步：去掉「开发占位窗口」，写明自动接入、窗口自适应、F11/Esc 等（Verifier S8 顺手关闭）。
   - 该自动拉起的服务端进程随应用退出（`ManagedServer` Drop）终止。

## 2. 验收标准

- 手机/桌面 P1/P2 页面按批准效果图落地；真实接口优先、离线/失败降级清晰；不破坏既有 P0 页面与所有旧测试。
- `cargo test --workspace` 全过（原 254 + 新增）；`cargo clippy --workspace --all-targets -- -D warnings`、`cargo fmt --all -- --check` 通过。
- 重新构建：Android release APK（`0.1.0-preview.20270101`，重新打包）、Windows 便携包（新 exe）、SHA256SUMS、RELEASE-NOTES 更新；便携包冒烟通过；桌面端自动接入本地数据在真实进程中冒烟（可用 `--server-url` + `Q1_DB_PATH` 指向演示库副本，验证 exe 启动后端口被拉起、退出后释放）。
- 全量 pytest（若服务端未改则沿用 3347 passed；若改动则重跑）、ruff、gen_openapi --check、文档检查（check_links/md_check/check_env）。
- 发布 v0.1（先审后发已获批准）：`git add -A` + commit + push `origin main`；打 tag `v0.1.0-preview` 并 push；GitHub Release 附件（APK、Windows zip、SHA256SUMS、RELEASE-NOTES）。
- 文档同步：STATUS/CHANGELOG/AGENTS/README/START-HERE/TASK-S3-01/本卡/server·android·desktop README/S3-ACCEPTANCE-REPORT/RELEASE-NOTES/ui-p12 README。

## 3. 执行记录

- **2027-01-01 16:07 用户批准效果图 + PC 实测反馈 + 发布/推送指令；随后「先做完后再发布也行」**：建本卡（doing）。
- **PC 修复（Lead，同日）**：`local_data.rs`（新）+ `service.rs::spawn_with_env` + `main.rs::auto_local_plan` + `ui/mod.rs`（`fit_window_size`、首帧自适应、F11/Esc 全屏、`diag_size/diag_ppp`）+ `ui/state.rs`（`fullscreen/initial_fit_done/diag_size/diag_ppp/auto_local_note/auto_login`、`auto_connect_local/toggle_fullscreen`、`auto_local_enabled`、Error 回退逻辑）+ `ui/pages/misc.rs`（设置页显示信息/全屏按钮/本地来源）+ `args.rs` USAGE。`cargo test -p q1-desktop` **114 passed**（原 105 + 9 新）、`cargo clippy -p q1-desktop --all-targets -- -D warnings` 通过、`cargo fmt -p q1-desktop -- --check` 通过。
- **并行子代理**：`s3-mobile-p1`（M-10/M-11/M-12/M-14；q1-app 71 tests）→ `s3-mobile-p2`（M-13/M-15/M-16/M-17/M-18；q1-app **95 tests**、q1-core **76 tests**）；`s3-desktop-p12`（D-09～D-18 全部；desktop **133 tests**）。手机端 `mobile_preview` 逐页截图目视（P1 7 张 + P2 12 张，修正若干排版）；桌面端子代理离线性冒烟 14 次与真实服务端副本联调 168 条访问日志无 4xx/5xx。实现口径与边界见 [V0.1-RELEASE-REPORT.md](V0.1-RELEASE-REPORT.md) §4 与 [RELEASE-NOTES](../releases/RELEASE-NOTES-v0.1-preview.md) §5.9。
- **整合与验证（Lead）**：`cargo fmt --all -- --check` 通过、`cargo clippy --workspace --all-targets -- -D warnings` 通过、`cargo test --workspace` → **329 passed**（android 2、q1-app 95、q1-core 76、desktop 133、q1-ui 23）；重建 Android APK **14,598,972 B**（SHA-256 `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`）、desktop release exe **29,812,443 B**（SHA-256 `a8cacc014abfaaabfe82e267159e8eb3eaddf25b1191f71b6998d644002427ff`）、Windows 便携 zip **25,680,971 B**（SHA-256 `f663ac1382ae03669e4c152b7d144ee0c918826f225cdfddf5ea6bd87c612678`）；便携包冒烟通过（health 200、16 题、demo_member 登录、rubric 11/题型卡 4/新题型 3/节点 13）；桌面自动接入本地数据冒烟通过（`auto_started=1`、`after_cleanup=closed`）。服务端未改（pytest 3347 passed 沿用）。
- **发布**：用户批准后全量 commit + push `origin main`；tag `v0.1.0-preview`；GitHub Release 附件（APK、Windows 便携 zip、SHA256SUMS、RELEASE-NOTES）。发布报告 [V0.1-RELEASE-REPORT.md](V0.1-RELEASE-REPORT.md)。
