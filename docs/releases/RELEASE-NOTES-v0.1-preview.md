# 派蒙的冒险笔记 · v0.1 预览版发布说明

> **状态：已获用户批准并发布（2027-01-01）。** 用户 2027-01-01 审阅候选后回复「批准效果图。PC端实测：要增加对多分辨率的支持，以及接入本地数据，发布v0.1，全量推送。」并补充「先做完后再发布也行」。发布内容 = 候选 + P1/P2 生产页面（批准效果图落地）+ PC 实测反馈修复（多分辨率支持、本地数据自动接入）；tag `v0.1.0-preview`；GitHub Release 附件：Android APK、Windows 便携 zip、SHA256SUMS、本说明。

- 版本号：`0.1.0-preview.20270101`（构建日期 2027-01-01）
- 发布者：提瓦特闪光 · 许可：MIT
- 产物：Android 预览 APK（侧载，预览自签名）＋ Windows x64 便携包（桌面端 + 本地服务端 + 内置 Python 运行时 + 自建演示数据）
- 数据：**只带自建演示数据**；不含 `corpus/`、`server/data/`、真实教辅内容、用户个人信息、任何密钥

## 1. 产物与校验

| 产物 | 文件 | 大小（字节） | SHA-256 |
| --- | --- | --- | --- |
| Android 预览 APK（arm64-v8a） | `paimon-adventure-notes-0.1.0-preview.20270101-android-arm64.apk` | 14,598,972 | `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab` |
| Windows x64 便携包 | `paimon-adventure-notes-0.1.0-preview.20270101-windows-x64.zip` | 见 `SHA256SUMS-0.1.0-preview.20270101.txt` | 见 `SHA256SUMS-0.1.0-preview.20270101.txt` |

校验值同时写在 `SHA256SUMS-0.1.0-preview.20270101.txt`（另含包内 `q1-desktop.exe`、`demo-data/q1.db`、`python/python.exe`、`server/app/main.py` 的 SHA-256；Windows zip 自身的大小与 SHA-256 也写在该文件，因为包内说明无法自指 zip 的校验值）。候选物位于本地 `dist/`（gitignore、不入库）。

## 2. 安装与启动

### 2.1 Windows 10/11 x64（便携包）

1. 解压 `paimon-adventure-notes-0.1.0-preview.20270101-windows-x64.zip` 到任意目录（无需安装、不写注册表）。
2. 双击 `start-demo.bat`：先最小化启动本地服务端（演示数据，`http://127.0.0.1:8000`），等健康检查通过后打开 `q1-desktop.exe`。
3. 在桌面端「设置 → 服务端连接」填 `http://127.0.0.1:8000`，用演示账号登录：
   - 管理员 `demo_admin` / `demo-admin-2027`
   - 普通成员 `demo_member` / `demo-member-2027`
   - 以上仅为演示口令、非真实凭据；也可自行注册（演示库首个注册账号为管理员）。
4. 停止：关闭桌面端；在任务栏找到最小化的「Q1 本地服务端」窗口并关闭。整个目录可直接删除（回滚 = 重新解压）。

包内结构：`q1-desktop.exe`、`server/app/`（服务端源码）、`python/`（Python 3.12.10 embeddable + fastapi 0.168.4 / uvicorn 0.58.0 等 14 个发行包）、`demo-data/`（`q1.db` + `files/`）、`start-demo.bat`、`start-server.bat`、`使用说明.txt`、`RELEASE-NOTES-v0.1-preview.md`、`LICENSE`。

### 2.2 Android（侧载 APK）

- 仅 `arm64-v8a`，`minSdk 26`、`targetSdk 36`；**预览自签名**（非正式签名、不上应用商店）。
- 连接方式：`adb install paimon-adventure-notes-0.1.0-preview.20270101-android-arm64.apk`，或把 APK 拷到手机后允许「安装未知应用」从文件管理器安装。
- 首次打开后在「设置 → 服务端连接」填服务端地址（手机访问电脑上的服务端需用电脑局域网地址；本机回环 `127.0.0.1` 只在服务端与 App 同机时可用），用同一演示账号登录；未连接时使用内置演示数据。
- 本机无 Android 设备（`adb devices` 为空），**真机安装/启动/GLES 渲染未在构建环境验证**；已做 `apksigner verify`、`aapt2 dump badging`、APK 内容白名单（无 `classes.dex`）与图标资源核对。

## 3. 本版包含

### 3.1 服务端（S1–S3 收口）

- 迁移 0001–0010；静态 OpenAPI **107 paths / 156 operations / 141 个 422 / 20 tags**（`tools/gen_openapi.py --check` 通过）。
- 内容底座（出处簿、知识节点/关系、题库、把关台状态机与审计、任务队列、录入管线与资产、账户会话、教学路径）；S2 内容补全包（rubric / 题型卡）；S3-A 写接口与待审摘要、备份/恢复 HTTP、打印任务/模板（A4 模板 + 58mm 热敏位图 + ESC/POS 模拟器，无真实硬件）；AI 配置/提示词版本化/记忆（SQLite + FTS5）/项目级基线。
- S3-D：回响四阶、练习会话（热身小练）、批阅台（逐采分点判分/定稿/写回回响）、选题单（分类成套）、新题型落库；五个列表返回全量 `total`。
- 新题型公开读口径：匿名/其他成员只看到公开状态（`approved` / `approved_with_changes`）及本人草稿，管理员可见全部；非公开详情对无权者 404。
- 受控 AI 执行：`POST /api/v1/ai/chat` 按管理员配置的任务路由调用 OpenAI 兼容 provider（无配置时 409，不预置 provider/密钥/地址；密钥仅服务端内存解析、响应/审计/用量不回显；出网允许列表、不跟重定向）；每次执行写入 `ai_usage_logs`；`GET /api/v1/admin/ai/usage` 仅管理员可查（分页 + 聚合摘要）。
- 备份 counts 覆盖 33 张表（旧备份缺新表键仍可校验）；批阅定稿/写回幂等，个人批阅结果不写回总库 `questions.rubric`。

### 3.2 手机端 App（Android，Rust 自研：egui/eframe + OpenGL ES/NativeActivity，无 Java/Kotlin/Gradle、无 Web 前端、APK 无 `classes.dex`）

- P0 生产 UI M-01～M-09 + 未出图状态 + 设置页（已按 2026-12-31 批准的 P0 效果图实现，动效齐备）。
- 真实服务端 API 接线（离线/未连接回演示数据）：星图与知识总结卡、按节点过滤的笔记（新建/改/删）、回响列表/推进一阶、新题型摘要。
- M-04 问派蒙：浮层内配置本地 OpenAI 兼容接口（地址/模型/Key，仅内存、Key 掩码、不落盘不写日志、不预置），支持上下文消息、真实回复打字机、脱敏错误与重试、演示降级。
- M-05～M-07 批阅：真实 grading 接口（文本录入自编答卷 → 创建会话 → 逐采分点判分 → finalize → 写回回响；无细则降级口径保留）。
- M-08 刷题 / M-09 冒险沙漏：真实练习会话（warmup 5 题；不足 5 题 approved 自动降级演示并提示）；沙漏计时与练习小结联动。
- **P1/P2 页面（2027-01-01 用户批准效果图后落地，19 页 30 图设计稿见 `docs/design/ui-p12/`）**：
  - M-10 星卡翻卡（专注态：正面问题 / 背面答案、记住/待记/跳过、翻面动画；自编演示卡组 8 张，不冒充服务端数据）；M-11 热身小练（复用 M-08 practice 真实 warmup 5 题 + 小结 + 错题加入回响；离线演示题本地判分）；M-12 万卷库题型卡（真实 `GET /question-types` 列表 + 详情七段；离线 3 张演示卡）；M-14 回响四阶链（真实 echo items/summary/advance + 四阶进度链；候选生成与五项校验按「概念扩展」演示样例标注）。
  - M-13 卷轴工坊选题单只读（真实 `GET /selection-sheets`、`/{id}`；离线 `sheet_demo01` 8 题 46 分 35′；空态）；M-15 我的行囊（客户端统计真实 echo/question_types/nodes + 已练/已批阅按需只读拉取；里程碑本地演示；保留星卡/热身/P2 入口）；M-16 拍试卷→新星点候选（全演示 · 概念扩展：切题结果 3 题 + 新星点落图）；M-17 手机拍照录入（在线只读真实 `GET /ingest/batches` + 最近批次详情，否则演示批次 3 页五值状态；失败态 `RECOGNITION_FAILED（500）` + 重试仅演示；不接相机/上传/识别）；M-18 待审精简决定卡（真实 `GET /reviews/pending?include_meta=true` + `POST /reviews/{type}/{id}/decide`，admin 才可决定，自审经 403 `SELF_REVIEW_FORBIDDEN` 后置灰；离线演示卡；空态/失败态）。
  - 验收路由 `Q1_SCREEN` 扩展：`starcard|warmup|library|echo|echochain|sheet|workshop|bag|extract|ingest|review`（另有 `paimon|focus|capture|overview|point|hourglass|notes|settings`）；预设 `Q1_STAR_PRESET=mid|back`、`Q1_WARMUP_PRESET=mid|summary`、`Q1_LIBRARY_OPEN=<id>`、`Q1_SHEET_PRESET=empty`、`Q1_BAG_PRESET=entries`、`Q1_EXTRACT_PRESET=map`、`Q1_INGEST_PRESET=fail`、`Q1_REVIEW_PRESET=self|member|detail`。

### 3.3 Windows 控制中心（Rust 自研：eframe/egui 原生 exe，无 Tauri/WebView2/Vue/TS/pywebview）

- P0 生产 UI D-01～D-08 + 设置 + 占位页（按批准效果图实现）；托盘、开机自启、本地服务管理（`--start-server` 等 CLI）、应用图标（exe 资源 / 窗口 / 托盘）。
- 真实服务端 API 接线（未连接/离线回原演示态与验收开关）：D-01 真实待审摘要/任务/备份（仅 admin，403 显示无权限）/能力清单与健康；D-02 星图；D-03 笔记（按节点过滤、写入）；D-05 上传资产（raw body）→ 建页 → mock 识别、新建批次/查看页面与条目；D-06 真实条目字段与提交审核、题干/答案 PATCH 保存校对（`edited`/version+1）；D-07 真实待审列表（`include_meta` 标题摘要）、详情与审计、通过/修改后通过/驳回（仅 admin、自审禁止、409 提示刷新）；D-08 批阅会话/判点/定稿/写回。
- D-04 问派蒙侧栏：本地 OpenAI 兼容接口配置（仅内存、Key 掩码、云端首次/切换地址需确认）、后台线程调用、真实回复/脱敏错误/重试，未配置时保持演示降级。
- **P1/P2 页面（2027-01-01 用户批准效果图后落地，D-09～D-18，导航 4 组 20 项）**：
  - D-09 出处簿（真实列表/详情/追加核验/改名与许可备注 PATCH/删除；离线 6 条演示）；D-10 教学路径配置（真实列表、`apply-preview` 预览、`apply` 仅 admin 写库；离线演示配置）；D-11 知识库管理（真实节点/边列表、PATCH 编辑、删除确认弹窗与级联关系、`POST/DELETE /knowledge-edges`；离线 9 节点演示）；D-12 题库管理（真实列表/详情/删除；离线 7 题演示；409 `QUESTION_DUPLICATE` 弹窗演示）；D-13 万卷库题型卡（真实 `GET /question-types` + 详情七段 + 本地聚类；离线 6 张演示）。
  - D-14 账户与角色（当前登录账号真实（含 `/auth/me` 刷新）、退出登录；账号列表只有演示 4 个；改角色/删账号/其它会话列表置灰「接口未开放」；权限表静态）；D-15 任务队列（真实 `jobs` 列表 + `cancel`/`retry`，离线 7 条演示；新建任务置灰；进度/并发概念扩展）；D-16 备份与恢复（仅 admin；真实 `/backups` 列表、创建、校验、`restore` 需 `confirm=RESTORE` + `target_name`；member 403 显示无权限；只读演练 drill 仅 CLI 口径）；D-17 卷轴工坊（真实选题单列表/详情/`assemble` 只读组卷；四阶重做矩阵与五项校验为自编演示 · 概念扩展；单格抽屉 `Q1_D17_DRAWER=1`；加入题目/移除/调序/A4 预览置灰）；D-18 全屏做题区（无侧栏/顶栏；真实 `practice` warmup 5 题：创建→作答→交卷；离线演示 10 题；题号条、计时侧栏、交卷确认弹窗（`Q1_EXAM_CONFIRM=1`、`Q1_EXAM_ELAPSED=522`）；从 D-08 两处「全屏做题」入口进入，Esc 关弹窗/退出）。
  - 路由 `Q1_DESKTOP_SCREEN=d09..d18`（及别名 `sources|teaching|paths|knowledge|questions|accounts|jobs|backups|workshop|sheets|exam|focus`）；关键状态环境变量 `Q1_D11_MODAL=1`、`Q1_D12_DUP=1`、`Q1_D17_DRAWER=1`、`Q1_EXAM_CONFIRM=1`、`Q1_EXAM_ELAPSED=<秒>`。
  - 删除接口：`q1-core::ApiClient` 暂无公开 DELETE 泛型，桌面端在 `ui/remote.rs` 内实现最小 HTTP/1.1 DELETE（仅 `http://` 本机/局域网，带 Bearer，15s 超时）。
- **PC 实测反馈修复（2027-01-01）**：
  - **多分辨率支持**：启动首帧按主显示器逻辑尺寸（egui points）自适应窗口——默认 1440×900 放不下时缩为显示器宽 94% × 高 88%（上限 1440×900，下限 960×560 且不超屏）；`with_clamp_size_to_monitor_size(true)`；最小窗口 1100×700 → 960×560；逻辑画布 1440×900 等比缩放居中（任意窗口/宽高比/DPI）；**F11 全屏 · Esc 退出全屏**；设置页显示当前窗口逻辑尺寸与系统 DPI 并提供全屏按钮；`fit_window_size` 纯函数 + 9 个新单测。
  - **接入本地数据**：启动时默认自动接入本机数据——本机服务端已在运行则直接复用；否则自动发现并拉起本地服务端（**便携包**：exe 同目录内置 `python/` + `server/app` + `demo-data/q1.db` → 用内置 Python 启动 uvicorn 并指向包内演示库；**仓库**：向上找到仓库根 → `.venv` Python 启动，数据用 `server/data/q1.db` 本地库，尊重 `Q1_DB_PATH`/`Q1_FILES_DIR`）。演示库自动用公开演示账号登录并加载真实数据（toast「已接入本地数据」）；真实本地库（401）回到「本机服务端已就绪 · 请登录或注册」，不报连接失败。自动拉起的服务端随窗口退出而终止。`Q1_AUTO_LOCAL_OFF=1` / `Q1_OFFLINE=1` / `Q1_REMOTE_URL` / 指定 `Q1_DESKTOP_SCREEN` 时跳过自动接入。设置页显示本地数据来源与规则。

### 3.4 自建演示数据（`shared/samples/demo-pack/` 构建产物）

- 16 道自编题（choice 6 / fill_blank 5 / solution 4 / experiment 1；物理 12 + 数学 4）；13 个知识节点（2 章根 + 8 知识点 + 2 方法 + 1 实验）；18 条关系边；4 条出处；1 张程序生成示意图。
- 11 条评分细则（rubric）、4 张题型卡、11 条题目关联；3 个自编新题型（member 创建 → admin 审批，状态机/审计留痕）。
- 演示账号 2 个（`demo_admin` 管理员、`demo_member` 成员）；审计 116 条；全部关键资源 `approved`；无真实教辅、无用户素材、无个人信息。
- 可用 `tools/demo_data/build_demo_db.py --out <目录> --fresh` 从自建数据集重建（全部走导入器 + 服务端 API 状态机）。

### 3.5 打印软件侧（不含硬件）

- 服务端打印任务/模板：A4 模板、系统打印/导出、58mm 热敏位图 + ESC/POS 指令模拟器、启程手册模板与单测。真实打印机硬件按用户边界 2027-01-25 之后另行。

## 4. 验证摘要（构建时真实结果）

| 项 | 结果 |
| --- | --- |
| 全量 Python 测试 `pytest server/tests -q -p no:cacheprovider` | **3347 passed in 937.16s（0:15:37）**，exit 0（2027-01-01 全量；本轮 P1/P2 与 PC 修复未改服务端，沿用；服务端定向用例由 `test_demo_pack.py` 等覆盖） |
| `ruff check` / `ruff format --check` | All checks passed! / 121 files already formatted（服务端未改） |
| `tools/gen_openapi.py --check` | OpenAPI check passed（107 paths / 156 operations / 141 个 422 / 20 tags） |
| `cargo test --workspace` | **329 passed**（android 2、q1-app 95、q1-core 76 = 43+14+7+4+8、desktop 133、q1-ui 23），0 failed |
| `cargo clippy --workspace --all-targets -- -D warnings` / `cargo fmt --all -- --check` | 通过（0 warning / exit 0） |
| Android release APK | **14,598,972 B**；`apksigner verify`：Verifies（v2 + v3）；`APK contents OK: 11 entries, no classes.dex`；`zipalign -c -P 16 4` OK；SHA-256 `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`（版本名 `0.1.0-preview.20270101` / versionCode 20270101；`lib/arm64-v8a/libq1_android.so` 14,441,768 B） |
| 桌面端 release exe | `target/release/q1-desktop.exe` **29,812,443 B**（`cargo build -p q1-desktop --release`，Finished in 3m 39s；构建输出 `.cache/target-lead/release/` 后复制到 `target/release/`） |
| 便携包自检（内置 Python 启动服务端 + 演示库） | 解压 zip → 包内 `python/python.exe -m uvicorn app.main:app --app-dir server`（`Q1_DB_PATH`/`Q1_FILES_DIR` 指向包内 `demo-data`）→ `/api/v1/health` 200 `{"status":"ok","version":"0.1.0"}`；`/questions?status=approved` 16 题；`demo_member` 登录成功；`rubrics` 11、`question-types` 4、`new-question-types` 3（`total` 3）、`knowledge-nodes` 13 |
| 桌面端自动接入本地数据冒烟 | 新 exe `--server-url http://127.0.0.1:18097`（`Q1_DB_PATH`/`Q1_FILES_DIR` 指向演示库副本）→ 自动拉起本地服务端：`/api/v1/health` 200、16 题 approved；清理后端口关闭（`.tools/p12-autolocal-smoke2.log`） |

## 5. 已知限制与未包含项

1. **P1/P2 已实现（2027-01-01 批准后落地），但有「概念扩展 / 未接写接口」边界**（详见 §5.9）：手机 M-10～M-18、电脑 D-09～D-18 均按批准效果图实现并可达；效果图 README 列出的次要「未出图状态」未逐一出图；`docs/design/ui-p12/` 保持为设计稿与验收对照。启程手册的客户端入口仍以服务端打印模板/任务呈现，未做独立页面。
2. **Android 真机未验证**：本机无连接设备；安装、启动、GLES 渲染、交互与真机字体需在有设备时复核。APK 为 arm64-v8a 单 ABI、预览自签名、未做 Android 8+ 自适应图标（传统多密度 PNG）。
3. **真实 OCR 未接入**：识别走服务端 mock 识别器或人工文本录入；真实 OCR 素材到达后按 P1 评测流程接入。D-05 上传界面用本地文件路径或内置示例图（便携包内不含仓库 `shared/` 示例图，请自选一张 PNG 并填写路径）。
4. **真实打印机硬件**不在本预览版（2027-01-25 后另行）；服务端 A4/热敏为软件模拟与模板。
5. **AI**：不预置 provider/密钥/默认云端地址；问派蒙等需自行填写 OpenAI 兼容接口，离线/失败自动降级演示或提示。服务端 `/ai/chat` 需管理员先配置 provider 与任务路由。
6. **桌面端已接/未接边界**：D-05 识别仅 mock；D-05 手动建条目与导入包 CLI 无 UI；D-06 只可编辑题干与答案（其余字段只读）；D-07 无「已通过对象」列表入口（下架按钮在真实待审面板中恒置灰，命令与权限已接）；D-08 仅用题目内联 rubric、最多显示前 6 个采分点/前 4 题，未接 `rubric_id` 选择与阅笺摘要编辑；D-01 待审/任务总数由分页累计（上限 2000 条，服务端该两接口暂无 `total`）。
7. **服务端后置**：S3-A1 新建/修改 rubric 经把关台通过后不会回写 `questions.rubric` 内联（批阅显式传 `rubric_id` 时可用新 rubric；是否同步与对 `content_hash` 的影响需产品规则）；新题型 PATCH 未按所有者收紧（沿用 s3_content 任意登录用户可改 draft/rejected）；AI 执行限非流式对话 6 个任务，不注入提示词模板版本；问派蒙的服务端 AI 路由未接到客户端（客户端走自填本地接口）。
8. **UI 运行态截图**：本机硬件 GL 环境下 eframe 桌面窗口白屏（需 Mesa llvmpipe 兼容层），本轮未逐页截桌面运行态与效果图目视对照；以 `desktop` 133 tests、子代理进程级冒烟（离线 d09..d18 共 14 次启动全部存活无 panic；真实服务端副本联调 10 页与 168 条访问日志无 4xx/5xx）为证。手机端 `mobile_preview` 已逐页截图目视（P1 四页 7 张、P2 五页 12 张，本地临时）。
9. **P1/P2 实现边界（已实现）**：桌面端未接入的写/编辑接口按效果图口径置灰或演示（不假装成功）：D-09 无新建出处表单；D-10 规则行内编辑/新建/删除配置（PATCH/DELETE 接口存在未接）；D-11 新建节点表单、父节点编辑；D-12 新建/导入题目、保存修改（POST/PATCH）；D-13 新建/编辑题型卡、「加入选题单」真实写；D-15 新建任务（POST /jobs）；D-17 从题库加入/移除条目/拖拽调序/打印 A4 预览；D-18 退出全屏做题不自动交卷（保留服务端 active 会话）。概念扩展（本地演示/预检）：D-15 进度百分比/并发上限；D-16 drill 仅本机 CLI；D-17 四阶矩阵/五项校验/勾选/批量条/预计分；D-13 聚类与我的关联；D-09「总库」置灰判定；D-14 无账号管理 API（改角色/删账号/其它会话置灰）。手机端：M-10 星卡本地自编 8 张；M-13 真实选题单无「限时/版式/原错题标记」字段（显示 —）；M-15 统计为已加载范围（echo mastered / approved 题型卡 / 已加载节点；已练/已批阅按需只读拉取），里程碑本地演示；M-16 全演示概念扩展；M-17 只读真实批次，重试/上传仅演示；M-18 自审在收到 403 后置灰（pending 不返回提交人）。桌面端 DELETE 走自研最小 HTTP/1.1（仅 `http://`）。两端问派蒙仍走本地自填 AI 配置（未接服务端 `/ai/chat`）；AI 配置仅进程内存。

## 6. 数据边界与隐私

- 预览包只含自建演示数据（`shared/samples/demo-pack/`，全部自编；见其 README）；不含 `corpus/`、`server/data/`、`.cache/`、`D:\归档\资料`、真实题库/教辅/扫描件/个人信息/密钥。
- 演示库内的演示账号口令为公开演示口令（仅本地演示库的 scrypt 哈希），不用于任何真实服务。
- 无遥测、无自动上传；默认服务端只监听 `127.0.0.1:8000`；问派蒙仅向用户自填的接口发送必要上下文。

## 7. 复现构建（仓库根，Git Bash）

```bash
# 1) 服务端依赖：.venv（Python 3.12.10）+ server/pyproject.toml
# 2) 桌面端（默认 target；若设置了 CARGO_TARGET_DIR，把 <target>/release/q1-desktop.exe 复制到 target/release/）
cargo build -p q1-desktop --release
# 3) Android（cargo-ndk + aapt2 + zipalign + 纯 Rust apksigner；TEMP 指向可写目录）
./.venv/Scripts/python.exe android/build.py --release --version 0.1.0-preview.20270101 --version-code 20270101
# 4) 自建演示库
./.venv/Scripts/python.exe tools/demo_data/build_demo_db.py --out .cache/demo-build/demo-data --fresh
# 5) Python 3.12.10 embeddable + 依赖（.cache/preview-build/python：python-3.12.10-embed-amd64.zip + fastapi/uvicorn 依赖拷贝）
# 6) 组装候选包（仅本地；不联网、不发布）
./.venv/Scripts/python.exe tools/release/build_preview.py --build-id 20270101
```

复现说明详见 `docs/plans/V0.1-RELEASE-REPORT.md`、`docs/plans/S3-ACCEPTANCE-REPORT.md` 与 `tools/release/build_preview.py` 头部注释。

## 8. 发布记录（已获批准）

- 用户 2027-01-01 审阅候选后批准发布（「批准效果图。PC端实测：要增加对多分辨率的支持，以及接入本地数据，发布v0.1，全量推送。」并补充「先做完后再发布也行」）；先完成 P1/P2 生产页面（按批准效果图）与 PC 实测两项修复，再重新构建并发布。
- 发布：本轮改动全量提交并推送 `origin main`；tag `v0.1.0-preview`；GitHub Release 附件：Android APK、Windows 便携 zip、SHA256SUMS、RELEASE-NOTES（源码在仓库 tag 中；自建演示数据在便携 zip 的 `demo-data/` 内）。
- 最终校验（`dist/SHA256SUMS-0.1.0-preview.20270101.txt`）：Android APK `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`（14,598,972 B）；包内 `q1-desktop.exe` `a8cacc014abfaaabfe82e267159e8eb3eaddf25b1191f71b6998d644002427ff`（29,812,443 B）；`demo-data/q1.db` `84bf26b9c55d790abfd265fbd66d242da35bc3678a0e4303ff5afecd8a01ed0b`；**Windows 便携 zip 自身的大小与 SHA-256 见外置 `SHA256SUMS-0.1.0-preview.20270101.txt`**（包内说明无法自指 zip 的校验值）。
- 发布后如发现问题：修订并重新构建，更新本说明与校验值后再发布补丁版本；不上任何应用商店。

## 9. 声明与许可

本项目「派蒙的冒险笔记（Paimon's Adventure Notes）」为个人非商业开源项目（发布者：提瓦特闪光，MIT License），**与原神、米哈游及其关联公司无关**；不使用官方图片、Logo、角色立绘、音乐或其他官方素材，不冒充官方。演示数据、题目、人名、截图均为自编虚构。应用图标为用户提供的原创同人风格图（`assets/icons/`，主图标 cel-shading-curious，备选 engraving-wink）。
