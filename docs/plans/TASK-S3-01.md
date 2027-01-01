# TASK-S3-01 S3 任务卡（三大板块闭环 + Android/Windows 双端客户端 + 服务端 AI/打印基础 + 双端 v0.1 预览版候选）

- 状态：**done（2027-01-01 S3 收口；P1/P2 生产 UI 按 UI 审批 gate 待用户批准 `docs/design/ui-p12/`（19 页 30 图，review）后实现；v0.1 预览候选已产出 `dist/`，先审后发、未发布/未打 tag）**。历史：doing（2026-12-31 建卡并开工；**S3 提前启动**；排期估算 2026-12-31～2027-01-27，V1 预览候选/审阅/发布 2027-01-28～02-03；日期按实际滚动；**2026-12-31 用户“S3开工，开多agent”，多 Agent 并行开工**；**2026-12-31 P0 效果图经用户批准（Q1 可以，Q2–Q4 Lead 自定，Q5 符合逻辑，Q6 实现时补全状态并全部加动画，Q7 无所谓），UI gate 放开；S3-D 三路并行开工（s3-mobile-ui / s3-desktop-ui / s3d-backend）**）
- 负责人：Lead（建卡、契约、整合、验收、双端 v0.1 预览版候选）；Implementer（S3-A 服务端、S3-B Android、S3-C Windows、S3-D 功能闭环/打印）；Verifier（S3-V 独立复核）
- 关联：[下一步计划与双端 v0.1 预览版规划](PLAN-20261231-下一步与双端v0.1预览版.md)（已按用户 2026-12-31 拍板更新为 confirmed）、[S2 验收报告](S2-ACCEPTANCE-REPORT.md)、[S2 任务卡](TASK-S2-01.md)、[路线图 v1.4](../product/roadmap-v1.4.md)、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md)、[UI 总体方案](../design/ui-overall/README.md)、[UI 交接要点](../design/ui-overall/handoff.md)、[需求 v1.5](../product/requirements-v1.5.md)、[设计方案 v0.5](../product/design-proposal-v0.5.md)、[AI 契约草案](../../shared/contracts-ai-v3.md)、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[规范 07](../standards/07-brand-and-release.md)、[规范 08](../standards/08-content-processing-format.md)

**最新进展（2027-01-01 晚，发布）**：用户批准 P1/P2 效果图（`docs/design/ui-p12/`）并回复「PC端实测：要增加对多分辨率的支持，以及接入本地数据，发布v0.1，全量推送」（补充「先做完后再发布也行」）。P1/P2 全部实现：手机 M-10～M-18（q1-app 95 tests）、电脑 D-09～D-18（desktop 133 tests；导航 4 组 20 项；Page::Exam 全屏做题区）；PC 修复：多分辨率 + 本地数据自动接入；`cargo test --workspace` **329 passed**、clippy/fmt 通过；服务端未改（pytest 3347 沿用）。**v0.1 已发布**：APK 14,598,972 B（SHA-256 `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`）、Windows 便携 zip 25,680,971 B（SHA-256 `f663ac1382ae03669e4c152b7d144ee0c918826f225cdfddf5ea6bd87c612678`）、SHA256SUMS、RELEASE-NOTES；全量 commit + push `origin main`、tag `v0.1.0-preview`、GitHub Release 附件。详 [V0.1-RELEASE-REPORT](V0.1-RELEASE-REPORT.md)、[TASK-UI-P12-01](TASK-UI-P12-01.md)（done）、[RELEASE-NOTES](../releases/RELEASE-NOTES-v0.1-preview.md) §5.9（未接写接口/概念扩展边界）。

**最新进展（2027-01-01 收口）**：用户「开多agent完成S3」→ 5 子代理（`s3-backend-finish`、`s3-mobile-wire`、`s3-desktop-wire`、`s3-ui-p12`、`s3-demo-pack`）+ Lead 整合 + `s3-verifier` 独立复核。① 服务端后置收口：新题型可见性、五列表全量 `total`、备份 counts 33 表、受控 AI 执行 `POST /api/v1/ai/chat` + `GET /api/v1/admin/ai/usage`（无默认 provider/密钥、密钥不落响应/审计/用量/错误、出网 allowlist、用量落库）；OpenAPI **107 paths / 156 operations / 141 个 422 / 20 tags**。② 手机端 q1-app M-04～M-09 真实接线（本地 OpenAI 兼容问派蒙、批阅 grading、练习 practice、沙漏联动、笔记改删、回响推进；49 tests）。③ 桌面端 desktop D-01/D-04～D-08 真实接线（D-01 总览、D-04 本地 AI 含云端确认、D-05 上传→建页→mock 识别、D-06 PATCH 校对 + 提交审核、D-07 把关台、D-08 批阅台；105 tests）。④ q1-core 75 tests（新增 `ai.rs`、`patch_raw`、`post_raw_bytes`、`notes_*`）；`cargo test --workspace` **254 passed**；clippy/fmt 通过；全量 pytest **3347 passed in 937.16s**；ruff 121 files + `gen_openapi --check` 通过。⑤ 自建演示数据包 `shared/samples/demo-pack/`（16 题/13 节点/18 边/4 出处/11 rubric/4 题型卡/3 新题型/2 演示账号/116 审计）+ `tools/demo_data/build_demo_db.py` + `test_demo_pack.py` 4 passed；演示库 839,680 B。⑥ **P1/P2 效果图** `docs/design/ui-p12/`（19 页 30 图 + 30 HTML + index + README + `_build/`；30/30 渲染无溢出；**状态 review 待用户审批，未写生产 UI**）。⑦ **v0.1 预览候选 `dist/`（先审后发，未发布/未打 tag）**：APK `0.1.0-preview.20270101` **14,078,780 B**（SHA-256 `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3`；Verifies v2/v3、11 entries 无 dex）、Windows 便携 zip **25,116,355 B**（SHA-256 `a12026a0dc00687c9124b78d39471ca15c5b9652a9d09834a9bfaa5e34ad7a89`；`q1-desktop.exe` 28,345,194 B + `server/app` + Python 3.12.10 embeddable + 14 依赖包 + 自建演示库 + start 脚本 + `使用说明.txt` + RELEASE-NOTES；包内文件计数 631）+ `SHA256SUMS-0.1.0-preview.20270101.txt`；便携包冒烟通过（health 200、16 题、`demo_member` 登录、rubric 11/题型卡 4/新题型 3/节点 13）。⑧ 验收报告 `docs/plans/S3-ACCEPTANCE-REPORT.md`、复核报告 `docs/plans/S3-V-REVIEW.md`、发布说明 `docs/releases/RELEASE-NOTES-v0.1-preview.md`、`tools/release/build_preview.py`。**S3 任务卡 done**；未完成/后置见验收报告 §10（P1/P2 生产 UI 待审批、Android 真机未验证、桌面 GUI 运行态未截图、真实 OCR/打印机硬件、服务端后置）。**本轮改动未 commit/push**（用户未要求）。详见 STATUS 交接日志与下方执行记录。

## 0. 用户拍板（2026-12-31）与范围

用户 2026-12-31 决定：**S3 提前启动；V1 预览先审后发；演示数据用本地自建数据；OCR 素材开工后会发；其余按推荐方案做。**

- **S3 提前启动**：本卡建卡即开工；S3 排期提前到 2026-12-31～2027-01-27（估算），V1 预览（双端 v0.1 预览版）候选构建/审阅/发布 2027-01-28～02-03；原路线图 S3 日期（2027-02-18～03-17）由本次提前启动取代，V3.1 起仍按路线图滚动（可随 S3 提前完成再议）。
- **V1 预览先审后发**：S3 验收通过后先生成候选构建与验收材料（Android 预览 APK + Windows 预览包 + 本地自建演示数据包 + RELEASE-NOTES），交用户审阅（先审）；用户明确批准后再发布（后发：GitHub Release 附件/候选 tag `v0.1.0-preview`）；**不自动发布、不上架应用商城、不自动打 tag**。
- **演示数据**：用本地自建数据（`shared/import-templates/sample-import/`、`content-pack-v1/sample-content-pack/` 及扩展自建样例；全部自建、可公开）；**真实本地题库/教辅内容/用户数据不入预览包**。
- **OCR 素材**：用户开工后会发真实 OCR/多模态 P1 素材（3–5 页真实试卷 + 手写/公式/擦除对照，脱敏）；到达后按 P1 评测流程接入（`tools/eval_p1.py`、`shared/samples/eval-p1/`），不阻塞 S3 主线；S3 先走 mock 识别/人工录入路径。
- **其余按推荐方案**：权限口径按服务端实现（首个注册 admin、其余 member；`decide`/`archive` 仅 admin；自审禁止）；UI 总体方案 §9 六条按方案当前建议执行（权限按服务端；存疑/存疑下架不排进 S3、界面置灰说明；真实 OCR 前 mock 原样显示 + 人工框选/人工录入；专注态内星点归零；紫色沿用三义；待审列表标题摘要由 S3-A 补服务端字段）；不预置 AI provider/密钥；不新增重依赖；打印机硬件 2027-01-25 后开工。

**S3 交付**：

1. **S3-A 服务端补齐 + AI 配置/记忆/基线基础 + 打印任务/模板基础**（写接口、待审摘要、apply 预览、备份/恢复 HTTP、知识总结卡正文、个人笔记与版本、AI 配置/提示词/记忆/基线、打印任务/模板）。
2. **S3-B Android App**（**Rust 自研**：Rust + egui/eframe + OpenGL ES/NativeActivity，无 Java/Kotlin/Gradle、无 Web 前端；UI 总体方案手机端 M-01～M-18，P0 优先 M-01～M-09）。
3. **S3-C Windows 控制中心**（**Rust 自研**：Rust + egui/eframe + 自研 UI，无 Tauri/WebView2/Vue/TypeScript、无 Web 前端；UI 总体方案电脑端 D-01～D-18，P0 优先 D-01～D-08）。
4. **S3-D 功能闭环**：知识星图、万卷库、卷轴工坊（选题单 + 分类成套、回响四阶、新题型落库、打印 A4 PDF/系统打印/58mm 热敏模拟器、启程手册）、批阅台、问派蒙、热身小练/星卡/冒险沙漏。
5. **S3-F 验收 + 双端 v0.1 预览版（V1 预览）候选构建**（先审后发）。

**不在 S3**：V3.1 无账号本地档案完整版、V3.2 账号直连/个人库/总库/分享包、V3.3 服务端完整版/主库数据包/客户端 Agent/打印机控制、V3.4 扩展、V4 记忆大后端；真实打印机硬件（2027-01-25 后另行）；真实 OCR 素材接入（到达后按 P1 流程，不阻塞）；真实教辅内容/未授权扫描件入预览包；真实用户个人信息。

### 0.1 排期（估算，按实际滚动）

| 时间 | 重点 | 出口 |
| --- | --- | --- |
| 2026-12-31（建卡日） | 建 S3 任务卡；启动；确认工具链缺口与安装计划；P0 效果图（手机 M-01～M-09、电脑 D-01～D-08）交用户审批 | 任务卡；P0 效果图审批记录；构建环境准备清单 |
| S3 第 1 周（2027-01-01～01-07） | S3-A 服务端补齐（内容/审核写接口、待审摘要、apply 预览、备份/恢复 HTTP、知识总结卡、笔记/版本）；S3-A2 AI 配置/记忆/基线基础；Android/Windows 工程骨架；P0 页面骨架 | S3-A 测试通过；双端工程可构建；P0 页面骨架 |
| S3 第 2 周（01-08～01-14） | 三大板块主干（知识星图、万卷库、卷轴工坊）、批阅台、问派蒙、双端联调（本地服务端/自建演示数据） | 三大板块 + 批阅台 + 问派蒙可走通 |
| S3 第 3 周（01-15～01-21） | 回响四阶、新题型落库、打印模板/模拟器、启程手册、热身小练/星卡/冒险沙漏；真机冒烟；OCR 素材到达则接入 P1 评测 | 小功能与打印/回响可跑；真机冒烟通过 |
| S3 第 4 周（01-22～01-27） | S3-F 验收：全量测试/契约/OpenAPI/隐私扫描/备份恢复/UI 对照/双端冒烟；S3 验收报告；缺陷修复 | S3 任务卡 done；S3 验收报告 |
| V1 预览（01-28～02-03） | 候选构建（Android 预览 APK + Windows 预览包 + 本地自建演示数据包 + RELEASE-NOTES）→ 门禁验收 → 用户审阅（先审）→ 批准后发布（后发：GitHub Release 附件；不自动发布） | 候选包与审阅材料；用户批准后发布记录 |

注：2027-01-25 后打印机硬件可开工（用户边界，另行）；S3 提前启动与硬件并行注意人力；OCR 素材到达时间不定，接入不阻塞主线。

### 0.2 通用约束

- 只写本卡“允许写的路径”；其他文件只读，需要时在交接里写“建议”。子 Agent 不改 `TASK-S3-01.md`、`STATUS.md`、`CHANGELOG.md`、`START-HERE.md`、`AGENTS.md`、`README.md`、`server/README.md`、`shared/README.md`、`S2-ACCEPTANCE-REPORT.md`、`S3-ACCEPTANCE-REPORT.md`（Lead 统一汇总）。
- 不创建 git commit/push；不装全局运行期依赖（开发工具链 Rust/Android SDK/NDK 已由 Lead 本地安装，不属于运行期重依赖）；**客户端不用 Java 环境**（不装不引 Gradle、Kotlin、JDK、Android Studio、cmdline-tools、apksigner.jar；本机已有 JDK 17 仅保留现状、不参与构建）；**前端不使用 Web/WebView**（不用 HTML/CSS/JS、Tauri、Vue、Vite、TypeScript、pywebview、Compose）；不改 `website/`、`index.html`、`docs/design/`（设计稿只读参考）、`corpus/`（已有文件只读）、`tools/data_prep/`、`server/data/`（真实库仅本地、只读演练；Implementer/Verifier 用 `tmp_path`/`.cache/` 副本）。
- 真实 OCR 素材到达后仅本地、脱敏、不入库、不上传第三方；不写真实密钥/个人信息/真实教辅内容进公开文件；预览包只带本地自建演示数据。
- UI：按已审核通过的 UI 总体方案（`docs/design/ui-overall/`）与规范 07 逐批出效果图交用户审批后再写生产界面；手机/电脑不做页面同构；电脑端笔记页去仿书页特效（无纸纹/横线/翻页/卷角/页码/丝带/羽毛笔）。
- 解释器 `.\.venv\Scripts\python.exe`；服务端测试 `pytest server/tests/<...> -q`、全量 `pytest server/tests -q`；ruff；客户端统一 Rust：`cargo test`、`cargo build --release`、`cargo fmt --check`、`cargo clippy -- -D warnings`（可选）；Android 用 `python android/build.py`（内部 `cargo ndk` + `aapt2` + `zipalign` + 纯 Rust `apksigner`）；**不用 Gradle/JDK/Kotlin/Node/Tauri CLI**；交付前跑各自测试与构建；命令行优先用 bash，尽量不用 pwsh（用户 2026-12-31 指示）。
- 错误统一格式、密钥不回显/不下发/不写日志、AI 不预置 provider；离线/不可达降级。
- **工具链已安装（2026-12-31 Lead 实测，替代原“缺口”段）**：Rust 1.101.0 stable（host `x86_64-pc-windows-gnu`；rustup 装在 `C:\Users\kangq\.cargo` / `.rustup`，用户 PATH 已加 `%USERPROFILE%\.cargo\bin`；GNU 工具链自带链接器，未装 MSVC Build Tools）；Android targets：`aarch64-linux-android`、`armv7-linux-androideabi`、`x86_64-linux-android`、`i686-linux-android`；Android SDK 在 `C:\Users\kangq\AppData\Local\Android\Sdk`（build-tools `36.1.0`、platforms `android-36`、platform-tools `37.0.4`、ndk `28.2.13676358` = r28c）；用户环境变量 `ANDROID_HOME`、`ANDROID_SDK_ROOT`、`ANDROID_NDK_HOME`、`ANDROID_NDK_ROOT` 已设置，用户 PATH 已加 SDK 的 `platform-tools` 与 `build-tools\36.1.0`；`cargo-ndk` 4.1.2 与 `apksigner` 1.0.2（纯 Rust AOSP 移植）已装。**未安装/未使用** Gradle、Kotlin、Android Studio、cmdline-tools、apksigner.jar；本机已有 JDK 17（Temurin 17.0.20）与 Node v26.13.1 保留现状、不参与客户端构建。下载缓存（zip）在 `.tools/android-downloads/`（本地、不入库，可删）。Android 预览签名用自签名（本地密钥不入库；发布说明注明非正式签名/侧载）。

---

### 0.3 多 Agent 开工分工（2026-12-31，Lead）

用户 2026-12-31：“S3开工，开多agent”。Lead 把 S3 拆为下列并行任务；每个子任务只写自己的路径，**不改共享文件**：`server/app/main.py`（挂载由 Lead 统一维护，已加开发期动态挂载）、`shared/openapi/`、`server/tests/test_week3_contracts.py` 等契约常量、`STATUS.md`、`CHANGELOG.md`、本任务卡、`AGENTS.md`、`README.md`、`server/README.md`、`shared/README.md`、`docs/`（UI Agent 的新目录除外）、`website/`、`server/data/`（真实库只读，测试用 `tmp_path`）；不创建 commit/push。

| 子任务 | 负责 Agent | 写范围（仅此） | 目标 |
| --- | --- | --- | --- |
| S3-A1 内容/审核写接口 | s3-content | 新文件 `server/app/api/s3_content.py`、`app/schemas/s3_content.py`、`app/repositories/s3_content.py`（或 `app/s3_content/` 包）；可改 `app/api/reviews.py`、`app/api/teaching_paths.py`、`app/api/rubrics.py`、`app/api/question_types.py` 及其 repositories/schemas；迁移 `server/app/db/migrations/0005_s3_content.up.sql` / `.down.sql`；测试 `server/tests/test_s3_content_*.py` | rubric/question_type 草稿写接口（status 仍只经把关台；版本/审计）；待审列表加标题/摘要（向后兼容）；教学路径 apply 只读预览（不写库） |
| S3-A2 知识总结卡 + 个人笔记/版本 | s3-notes | 新文件 `server/app/api/s3_notes.py`、`app/schemas/s3_notes.py`、`app/repositories/s3_notes.py`；可改 `app/api/knowledge.py`（仅知识总结卡正文/聚合）；迁移 `0006_s3_notes.*.sql`；测试 `server/tests/test_s3_notes_*.py` | 知识总结卡正文/聚合接口（节点 description 的 concept/formula/applicable_conditions/common_mistakes/note）；个人笔记 CRUD + 版本历史（按账号隔离；AI 修改只写个人数据；可编辑/删除/历史） |
| S3-A3 AI 配置/记忆/基线基础 | s3-ai | 新文件 `server/app/api/s3_ai.py`、`app/schemas/s3_ai.py`、`app/repositories/s3_ai.py`（或 `app/s3_ai/` 包）；迁移 `0007_s3_ai.*.sql`（先读现有 AI 骨架表，勿重复建同名表）；测试 `server/tests/test_s3_ai_*.py` | 服务端 AI 配置（仅 admin；密钥加密/环境变量引用，只显示掩码，不回显/不下发/不写日志；provider/任务路由；提示词模板版本化：草稿/发布/回滚/测试，发布不可改）；内置 MemoryStore（SQLite+FTS5；写入默认需确认、编辑/删除/清空/导出、按账号隔离、删除同步索引）；项目级 AI 基线只读加载（签名占位 REPLACE_ME 必须拒绝；安全红线不可覆盖；种子记忆只读）；不预置 provider/密钥/默认云端地址 |
| S3-A4 备份/恢复 HTTP + 打印基础 | s3-ops | 新文件 `server/app/api/s3_ops.py`、`app/schemas/s3_ops.py`、`app/repositories/s3_ops.py`、`app/s3_ops/`（打印模板/热敏/PDF 模块）；迁移 `0008_s3_ops.*.sql`；测试 `server/tests/test_s3_ops_*.py` | 备份/恢复 HTTP（仅 admin；创建/列表/校验/恢复或等价；备份仅本地；不返回整库/密钥）；打印任务/队列（幂等）与模板基础（A4 模板/系统打印、58mm 热敏位图 + ESC/POS 模拟器、启程手册模板、测试；不接真实硬件；无 Chromium 时用等价占位并记录） |
| S3-B/C 客户端基座与实现 | lead（基座）→ s3-core / s3-android / s3-desktop | `Cargo.toml`、`.gitignore`、`clients/**`、`android/**`、`desktop/**`；`docs/design/ui-p0/**` 仅 UI Agent | Lead 先建 Rust workspace 基座并验证 `cargo build` + `python android/build.py`；随后三个客户端 Agent 分别实现 core / android / desktop；生产 UI 编码须等 P0 效果图审批 |
| P0 效果图 | s3-ui | 仅 `docs/design/ui-p0/**`（新目录；不改 `docs/design/ui-overall/**` 与其它文件） | 按 UI 总体方案出手机 M-01～M-09、电脑 D-01～D-08 效果图（HTML + PNG + 索引 README）交用户审批 |

规则：

- 服务端路由：新模块 `server/app/api/s3_<name>.py` 暴露 `router = APIRouter()`；Lead 已在 `server/app/main.py` 加开发期容错的动态挂载（模块名 `s3_content`、`s3_notes`、`s3_ai`、`s3_ops`）；子 Agent **不得改 `main.py`**；全部完成后 Lead 收紧为严格导入并重生成 OpenAPI。
- 迁移自动扫描 `server/app/db/migrations/<版本>_<slug>.up.sql` / `.down.sql`；编号分配：s3-content `0005`、s3-notes `0006`、s3-ai `0007`、s3-ops `0008`；每份迁移一个 up + 一个 down，遵守 `migrations.py` 约定（不写事务控制语句、语句完整）；需要多份时先与 Lead 沟通，不占用其他模块编号。
- 测试：自己的测试用 `./.venv/Scripts/python.exe -m pytest server/tests/<自己的测试> -q`（Git Bash；仓库根目录）；不要改他人测试；`server/tests/test_week3_contracts.py` 的 operations/paths/422 常量在新增路由后会暂时失败，由 Lead 整合时更新（Agent 不改、不跑该测试）；**不跑全量 3115 测试**（6 分钟、并行争抢），由 Lead 最终全量。ruff：格式/检查仅自己文件。
- 现有模式：`APIRouter`、依赖 `app.deps`（会话/权限）、`AppError`、`app.db.connection`；表结构见 `server/app/db/migrations/`；测试 fixture 见 `server/tests/conftest.py`；ruff 配置见 `server/pyproject.toml`。密钥/隐私：不写真实密钥/个人信息/日志，不读真实库 `server/data/`。
- 子 Agent 完成后按交接格式返回：完成摘要 / 产出文件 / 验证命令与真实输出 / 未完成与风险 / 建议；Lead 汇总进 STATUS/CHANGELOG。S3-V 独立复核在实现完成后由 Verifier 执行。

---

## S3-01-A 服务端补齐 + AI 配置/记忆/基线基础 + 打印任务/模板基础（Implementer；2026-12-31 A1–A4 主体完成，doing；后置项见执行记录）

**允许写的路径**：`server/app/**`（含新模块、迁移 `0005_*` 等）、`server/tests/**`、`shared/openapi/q1-server-v1.yaml`、`shared/schemas/**`（仅新增/必要契约）、`tools/gen_openapi.py`、`server/README.md`（仅模块说明，Lead 可汇总）、`shared/README.md`（仅契约说明）；不改其他文件；不改 `reviews.py` 既有语义（可复用/扩展目标类型，不破坏 5 类目标流转）。

**A1 内容与审核补齐**（按 UI handoff §4 与 S3 范围）：

1. **rubric / question_type 写接口**：新增创建/更新草稿接口（POST/PATCH，`draft` 起步；`status` 仍只能经把关台流转；`version` 递增规则与审计；不破坏 S2 读接口）；题型卡/评分细则编辑/新建的最小闭环（供 M-12、D-13、D-08）。若评审后认为编辑只需导入器+读接口，须在任务卡执行记录写明取舍并保持 UI 置灰口径一致。
2. **待审列表标题摘要字段**：`GET /api/v1/reviews/pending` 增加可选标题/摘要字段（向后兼容；不破坏现有 `PendingListOut` 既有字段），供 D-07、M-18。
3. **教学路径 apply 预览接口**：只读预览（不写库）`POST /api/v1/teaching-paths/{id}/apply-preview` 或等价只读接口，返回将变更/不变更的节点清单；`apply` 仍为写操作。
4. **备份/恢复 HTTP 接口**：仅 admin；至少 `POST /api/v1/backups`（创建，返回本地路径/校验信息，不泄漏敏感绝对路径到公开响应？本地服务端可返回本地路径但日志脱敏）、`GET /api/v1/backups`（列出本地备份）、`POST /api/v1/backups/verify` / `POST /api/v1/backups/restore`（或等价；恢复必须二次确认/仅本地，注意安全；不得把整库/密钥返回客户端；备份文件仅本地）。若不实现 restore HTTP（高风险），可只做创建/校验/列表并说明；验收以“D-16 可用/置灰说明一致”为准。
5. **知识总结卡正文内容接口**：节点 `description`（concept/formula/applicable_conditions/common_mistakes/note）读取/聚合接口（或复用 `GET /knowledge-nodes/{id}`；如已有则补批量/聚合端点供 M-02、D-03）。
6. **个人笔记与版本历史**：S3 起实现（迁移新增表/版本；按账号隔离；AI 修改只写个人数据；草稿确认后写入；可编辑/删除/历史版本；不写真实密钥/个人信息）；对应 M-03、D-03。
7. **权限口径**：按服务端现状（首个注册 admin、其余 member；`decide`/`archive` 仅 admin；自审禁止）；不改为全员管理员；文档同步。
8. **存疑状态不排期**：不新增存疑/存疑下架状态；界面置灰说明（S3 不做）。
9. **打印任务/模板基础（A3）**：A4 PDF 生成（HTML/CSS + Chromium headless 或等价；KaTeX/MathJax 公式）、系统打印/导出、58mm 热敏位图渲染 + ESC/POS 位图指令模拟器（不接真实硬件）；打印任务/队列基础（`jobs` 或新表；幂等）；启程手册模板；模板/模拟器测试；不采购/不焊接硬件。
10. **A2 AI 配置/记忆/基线基础**（按需求 v1.5 FR-30～FR-32、AI 契约草案、ADR-0007～0009）：
    - 服务端 AI 配置：provider（OpenAI 兼容 baseUrl/model；API Key 加密/环境变量引用；只显示掩码、不回显、不下发客户端、不写日志）、任务路由（视觉/文本/嵌入/TTS 等）、提示词模板版本化（草稿/发布/回滚/测试；发布版本不可改）、用量/审计（脱敏）；仅实例管理员可改。
    - 记忆：内置 `MemoryStore`（SQLite + FTS5；预留向量）；手动记忆/会话摘要；写入默认需用户确认；可编辑/删除/清空/导出；删除同步索引；按账号隔离；管理员默认不读他人原文；不引入 Mem0/LangMem 重依赖（optional extras 后置）。
    - 项目级 AI 基线：`AIBaselinePackage` 随版本/主库只读加载；层级：安全红线/项目级基线 → 实例覆盖（白名单）→ 用户个人偏好/记忆；安全红线不可覆盖；种子记忆只读；教学原则为可编辑项；上线前评测门禁；签名占位 `REPLACE_ME` 必须拒绝。
    - 不预置 provider/密钥/默认云端地址；无账号/未连接可用本地 API（客户端）；云端出网前提示。
    - 测试：密钥掩码/不回显/不写日志/不下发；仅 admin 可改；记忆隔离/删除同步索引/导出；提示词版本发布不可改/回滚；基线加载只读/签名校验；离线降级。
11. 迁移与契约：新增迁移（如 0005+）；`tools/gen_openapi.py` 重生成静态 OpenAPI；更新 `test_week3_contracts.py` 常量（operations/paths/422/分组，若变更）；不破坏既有 3115 项测试（新增测试覆盖新接口）。

**验收**：新增接口/迁移/测试全绿；全量 `pytest server/tests -q` 通过（新增测试后总数记录）；ruff check/format 通过；`tools/gen_openapi.py --check` 通过；密钥/隐私测试通过；文档（server/README、shared/README 由 Lead 汇总）更新。

---

## S3-01-B Android App（Implementer；2026-12-31 q1-core / Android 壳与构建完成；**P0 已获批，手机端生产 UI（q1-ui 设计系统/动效/组件/星图/星空 + q1-app M-01～M-09 + Q6 未出图状态 + 设置页）由 Lead 完成（s3-mobile-ui 因 429 未产出）：q1-ui 23 tests + q1-app 12 tests，release APK 8,704,422 B、Verifies；待接 q1-core 真实 API；2027-01-01 M-04～M-09 真实 API 接线完成（q1-app 49 tests）、release APK `0.1.0-preview.20270101` 14,078,780 B、Verifies；P1/P2 生产 UI 待用户审批 `docs/design/ui-p12/`；Android 真机未验证（无设备），done（P0 范围）**）

**允许写的路径**：`android/**`（Rust Android 壳 crate、`AndroidManifest.xml`、资源、`android/build.py`、`android/README.md`）；`clients/**`（与 S3-C 共享的 Rust 核心/UI crate，由 S3-B 首先建立；S3-C 只读依赖，确需修改共享接口由 Lead 协调或经 Lead 同意）；不改 `docs/`、`server/`、`shared/`（只读契约/设计稿参考）。

**APP 技术方案（2026-12-31 用户指示变更：Rust 自研、不用 Java 环境、前端不用 Web）**：

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 语言/UI | **Rust（edition 2024，stable 1.101）+ 自研 UI** | UI 全部自研 Rust 代码：星空设计系统（token 对齐 `design-system.css`/README §6：色板、字体、间距、圆角、描边）、布局、组件封装（按钮/卡片/输入/标签/导航/浮层/弹层）、页面、路由与状态（自研 `AppState`/路由栈，单向数据流）；**不用 Kotlin/Jetpack Compose/XML 布局/Java**；**不用 Web 前端**（无 HTML/CSS/JS/WebView/浏览器内核/Tauri/Vue/React）；绘制底层用 `eframe`/`egui` 0.38（纯 Rust 即时模式 GUI 库，只作窗口/输入/绘制基元），Android 用 `glow`（OpenGL ES）+ `android-native-activity`（winit/android-activity 0.6）；不启用 `accesskit`（与 native-activity 不兼容） |
| 架构 | Rust workspace + 分层 | 共享层 `clients/crates/q1-core`（领域模型/API 客户端/本地存储/状态机）、`q1-ui`（设计系统/组件/星图/页面）、`q1-app`（应用装配/导航/用例）；Android 壳 `android/`（cdylib，`android_main` 入口，无 DEX）；按 feature 划模块：starmap/notes/ingest/bank/workshop/review/assistant/profile（可先合并，保留边界）；依赖注入用构造注入/`OnceLock`，不引重框架 |
| 网络 | `reqwest`（rustls-tls，不依赖系统 OpenSSL）+ `serde`/`serde_json` + `tokio`（或阻塞客户端+线程） | 调用本地/局域网 FastAPI `/api/v1`；Bearer 会话；统一错误格式映射；超时/重试；BASE_URL 可配置；不预置 AI provider；本地 API 直连 OpenAI 兼容（可选） |
| 本地存储 | `rusqlite`（bundled SQLite）或等价嵌入式库 + 自研设置/凭据文件 | 缓存/离线队列/本地档案预留；API Key/会话存应用私有目录（0600），Keystore 加密经 JNI 调 Android 系统类（实现时验证；不行则先 0600 文件并记录）；不写日志、不上传服务端 |
| 后台/同步 | Rust 线程 + tokio/自研任务队列 | 上传/同步重试；离线降级；幂等键；仅进程内后台重试，不引入 Java WorkManager |
| 相机/图片 | 系统相机 Intent / Camera2 NDK（不依赖 JDK）+ 系统相册/文件选择 | 先相册/手动选图导入→上传 `/api/v1/assets`→批次/页面/识别/校对/打标/提交审核（真实 OCR 到达后接 P1）；相机能力真机验证，短期受阻先用系统相机 Intent + 图片选择并在交接记录取舍 |
| 星图/可视化 | egui Painter 自绘（节点/连线/缩放/平移/点击命中 24px/标签按缩放显隐） | 星图视图 + 知识树视图；不依赖 WebView/重型图表库；对照手机可用性风险（handoff §5） |
| 笔记 | 自研块模型/Markdown 存储 + egui 渲染（LaTeX 用服务端 SVG/位图或自研，按需） | 手机端笔记（A 版）；AI 只写个人数据；版本/历史（S3-A 笔记接口） |
| 问派蒙 | 自研半屏浮层（egui Area/Window）+ 本地 API 配置 | 悬浮球；流式/非流式；云端出网提示；离线降级；总库改动只走把关台 |
| 刷题/计时 | 专注态主题 + egui 自绘动画 | 刷题模式、冒险沙漏、星卡；专注态星点归零/动效关闭；退出恢复 |
| 打印 | 58mm 热敏位图预览/模拟器自绘；A4 PDF 由服务端生成后打开/分享（系统 Intent 或内置查看） | 真实打印机 BLE/WiFi 2027-01-25 后另行 |
| 测试/质量 | `cargo test`（状态机/星图命中与缩放/网络/存储/密钥脱敏/离线降级）+ `cargo fmt --check` + `cargo clippy -- -D warnings`（可选）；`egui_kittest`（可选，UI 冒烟） | 关键页面真机手动冒烟；不写真实密钥/教辅数据进测试与 APK |
| 构建（无 Java） | `cargo-ndk` 4.1.2（NDK r28c clang 编 aarch64-linux-android 等）+ `aapt2.exe`/`zipalign.exe`（SDK build-tools 36.1.0 原生 exe）+ `apksigner` 1.0.2（纯 Rust AOSP 移植）; 自研 `android/build.py` 串联 | **不装/不用 Gradle、Kotlin 编译器、JDK、Android Studio、cmdline-tools、apksigner.jar**；minSdk 26、targetSdk 36（platform 36）；NativeActivity：`android:name="android.app.NativeActivity"`、`android:hasCode="false"`、`android.app.lib_name`，APK 无 `classes.dex`；预览自签名（本地密钥不入库；发布说明注明非正式签名/侧载）；产物 `android/build/q1-android-0.1.0-preview.apk` |

**功能范围**：UI 总体方案手机端 M-01～M-18（P0 优先 M-01～M-09：星图首页、星点详情、知识星图/知识树、手机笔记、问派蒙、拍照/录入校对、刷题/计时等；P1/P2 按 handoff §6）。按规范 07 逐批出效果图交用户审批后写生产界面；P0 效果图审批是第 1 周出口。

**验收**：`python android/build.py` 产出自签名 APK；`apksigner verify` 与 `aapt2 dump badging` 通过，APK 清单无 `classes.dex`（`unzip -l` 核对）；`cargo test` 通过；关键页面真机冒烟（安装/启动/星图/笔记/拍照或相册导入/问派蒙/刷题/计时）；UI 对照已审批效果图；星图手机可用性与笔记页可读性真机验证；无真实教辅数据/密钥入包；APK 作为 V1 预览候选（先审后发）。

---

## S3-01-C Windows 控制中心（Implementer；2026-12-31 原生壳 MVP 完成；**P0 已获批，桌面端生产 UI（D-01～D-08 + 设置 + 占位页 + 全部动效 + 未出图状态）由 s3-desktop-ui2 完成（2027-01-01）：69 tests、release 26,679,478 B；待接 q1-core 真实 API；2027-01-01 D-01/D-04～D-08 真实 API 接线完成（含 D-05 上传→建页→mock 识别、D-06 PATCH 校对 + 提交，desktop 105 tests）、release exe 28,345,194 B；P1/P2 生产 UI 待用户审批；D-07 已通过对象列表/archive 等边界见验收报告 §10，done（P0 范围）**）

**允许写的路径**：`desktop/**`（Rust 桌面 crate：托盘/自启/本地服务管理/窗口/页面装配、`desktop/README.md`）；共享 `clients/**` 只读依赖（接口改动由 Lead/S3-B 处理；确需桌面侧独立的界面代码写在 `desktop/`）。不改其他目录。

**技术方案（2026-12-31 用户指示变更：Rust 自研、前端不用 Web）**：**Rust 单栈桌面客户端**：`eframe`/`egui` 0.38（Windows 用 wgpu 或 glow 后端，纯 Rust）+ 共享 `clients/crates/q1-core`、`q1-ui`、`q1-app`；**不用 Tauri/WebView2/HTML/CSS/JS/Vue/Vite/TypeScript/pywebview/Node 构建链**；系统托盘（`tray-icon` 或等价 crate）、开机自启（HKCU Run 注册表键/任务计划，可关闭）、本地服务管理（拉起/监控同机 FastAPI 服务端 sidecar 或连用户配置的地址）、多面板窗口；调用同机 FastAPI `/api/v1`；与 Android 共享 API 契约/设计 token/文案/核心层，不做页面同构；电脑端笔记页去仿书页特效（对开/笔记流/diff；深蓝面板+1px 描边+中缝竖线；无纸纹/横线/翻页/卷角/页码/丝带/羽毛笔）。构建：`cargo build --release`（GNU 工具链，不依赖 MSVC Build Tools），产物 `desktop/target/release/q1-desktop.exe`（或 workspace target），V1 预览包形态（安装包或便携 zip）候选时定。

**功能范围**：UI 总体方案电脑端 D-01～D-18（P0 优先 D-01～D-08：控制中心总览、数据上传、录入校对、把关台、问派蒙右侧栏、电脑端笔记页去仿书页特效、知识星图工作台等；P1/P2 按 handoff §6）；D-01～D-18 中依赖服务端补齐的能力（写接口、待审摘要、apply 预览、备份/恢复、知识总结卡、笔记/版本、AI 配置/记忆）在 S3-A 完成后启用，未完成的按设计置灰并说明原因。

**验收**：`cargo build --release` 出 exe 并可启动（Windows 10/11 x64）；控制中心/上传/校对/把关台/问派蒙/笔记页/星图工作台关键流程冒烟；UI 对照已审批效果图；作为 V1 预览候选（先审后发）。

---

## S3-01-D 功能闭环与打印/小功能（跨端，由 S3-A/B/C 实现，Lead 验收，**2026-12-31 doing：三路并行；2027-01-01 服务端 30 路由 + 打印 7 路由 + AI 执行/用量 + 双端 P0 页面真实闭环完成；P1/P2 完整页面待用户审批 → done（P0 范围）**）

**2026-12-31 S3-D 第一批分工（Lead）**：

| 子任务 | Agent | 写范围（仅此） | 目标 |
| --- | --- | --- | --- |
| S3-D1 移动端生产 UI | s3-mobile-ui | `clients/crates/q1-ui/**`、`clients/crates/q1-app/**`、`android/src/lib.rs`（必要时 `android/Cargo.toml`） | q1-ui 自研设计系统/tokens/系统中文字体/动效模块/组件/星图画布；q1-app `AppState`+路由+手机 P0 M-01～M-09 生产页 + Q6 未出图状态 + 全量动画；android 入口接 `Q1App`；单测 + `android/build.py --release` |
| S3-D2 电脑端生产 UI | s3-desktop-ui | `desktop/**` | desktop `theme`/`motion`/组件 + P0 D-01～D-08 生产页 + 未出图状态（批量框选/知识树/未连接/自审/非 admin/无细则降级/锁定/丢弃等）+ 全量动画；保留托盘/自启/服务/CLI 与 40 测试；单测 + `cargo build -p q1-desktop --release` |
| S3-D3 服务端闭环 + q1-core | s3d-backend | `server/app/api/s3_d.py`、`server/app/schemas/s3_d.py`、`server/app/repositories/s3_d.py`（或 `app/s3_d/` 包）、迁移 `0009_s3_d.*.sql`、`server/tests/test_s3_d_*.py`、`clients/crates/q1-core/src/api.rs`（追加 S3-D 方法 + 测试） | 回响四阶、练习会话/热身小练、批阅台（阅笺/逐采分点/存疑定夺/回写回响）、卷轴工坊（选题单/条目/分类成套）、新题型落库（表+接口）；q1-core 扩展；只跑自己的测试 + `cargo test -p q1-core` |

Lead 在 Agent 交付后：`server/app/main.py` 挂载 `s3_d` router、重生成 OpenAPI、更新 `test_week3_contracts.py` 常量、全量 pytest/ruff/客户端测试与构建、UI 数据接线与复核；再推进 S3-V 独立复核、S3-F 验收 + 双端 v0.1 预览候选（先审后发）、S3-Z。

- 知识星图（星图 + 知识树、节点详情、个人笔记）、万卷库（题型卡浏览/详情/典型题/新题型）、卷轴工坊（选题单、分类成套、回响四阶生成与校验、新题型落库、A4 PDF/系统打印/58mm 热敏模拟器、启程手册）。
- 批阅台（拍照/上传→mock 识别/人工录入→按 rubric 逐采分点批改/评分→解析卡；真实 OCR 素材到达后接 P1）；问派蒙（本地 API 配置/划词解释/增补知识写个人笔记/知识卡；总库只走把关台）；热身小练（随机基础题 5–10 题）、星卡（抽认卡）、冒险沙漏（专注计时）。
- 新题型 7 条附件（S2 产出，本地）在 S3 建表后落库（经审核）；真实样板数据仅本地、不入预览包。
- 验收：三大板块 + 批阅台 + 问派蒙 + 小功能可跑通；S3 验收报告对照。

## S3-01-F Lead：S3 验收 + 双端 v0.1 预览版（V1 预览）候选（done：2027-01-01 候选已产出——APK 14,078,780 B、Windows 便携 zip 25,116,355 B、自建演示库、SHA256SUMS、RELEASE-NOTES；便携包冒烟通过；**先审后发：未发布/未打 tag**；验收报告 `docs/plans/S3-ACCEPTANCE-REPORT.md`）

- S3-F 验收：全量 `pytest server/tests -q`、ruff、`tools/gen_openapi.py --check`；客户端 `cargo test`、`cargo fmt --check`、clippy（可选）、`python android/build.py` 出 APK 且 `apksigner verify`/`aapt2 dump badging` 通过（APK 无 classes.dex）、`cargo build --release`（desktop）；Windows 构建/启动冒烟、UI 对照已审批效果图、隐私/敏感扫描（无真实教辅/密钥/个人信息）、备份/恢复演练、双端真机/桌面冒烟；写 `docs/plans/S3-ACCEPTANCE-REPORT.md`；S3 任务卡置 done。
- **V1 预览候选构建（S3 验收通过后）**：Android 预览 APK（侧载/预览签名）+ Windows 预览包（控制中心 + 本地服务端；安装包或便携 zip）+ 本地自建演示数据包（`shared/import-templates/` 自建样例扩展，全部自建；不含真实题库/教辅/用户数据）+ `RELEASE-NOTES-v0.1-preview.md` + 验收清单 + 已知问题 + 安装/回滚说明 + SHA-256 校验值；版本号 `0.1.0-preview.<build>`。
- **先审后发**：候选构建与验收材料交用户审阅；用户明确批准后才发布（GitHub Release 附件/候选 tag `v0.1.0-preview`）；不自动发布、不上架应用商城、不自动打 tag；发布物不含真实数据；介绍网页如需改另按 UI 审批 gate。
- 双端 v0.1 预览版范围：S3 验收通过的三大板块、批阅台、问派蒙、启程手册、热身小练/星卡/冒险沙漏、打印软件侧模板/模拟器；不含 V3.1–V3.4/V4、真实 OCR（素材到达后接入不阻塞）、真实打印机硬件、真实教辅数据。

## S3-01-V 独立复核（Verifier，done：2027-01-01 整卡复核 通过（0 项必须修复；13 条建议；详见 docs/plans/S3-V-REVIEW.md），报告 `docs/plans/S3-V-REVIEW.md`；此前 2027-01-01 首轮复核服务端把关台 + 手机端接线「不通过→7 项修订→复验通过」）

只读复核 S3-A/B/C/D：接口/迁移/契约/测试；Android/Windows 构建与关键页面冒烟；密钥/隐私/权限（仅 admin 改 AI 配置、密钥不回显/不下发/不写日志、记忆隔离、自审禁止）；UI 对照已审批效果图；双端 v0.1 预览候选包（数据边界：仅本地自建演示数据、无真实教辅/密钥/个人信息）；跑全量 pytest、ruff、gen_openapi --check、check_links、md_check、check_env；输出“通过 / 必须修复项 / 建议”。

## S3-01-Z Lead 收尾（done：2027-01-01 文档全量同步——STATUS/CHANGELOG/AGENTS/README/START-HERE/TASK-S3-01/各模块 README/验收报告/复核报告/RELEASE-NOTES；不自动 commit/push——本轮未要求）

文档同步（STATUS/CHANGELOG/START-HERE/AGENTS/README/server/README/shared/README/roadmap/验收报告/预览版发布记录）；不自动 commit/push（用户明确要求时再提交推送）；双端 v0.1 预览版先审后发。

## 执行记录

- **2026-12-31 建卡（todo，S3 提前启动）**：用户 2026-12-31 拍板：S3 提前启动；V1 预览先审后发；演示数据用本地自建数据；OCR 素材开工后会发；其余按推荐方案做；并要求“现在做 S3 任务卡，再告诉我 APP 使用的技术方案”。本轮只建卡与更新计划/文档（`TASK-S3-01.md`、计划文档 confirmed、roadmap/STATUS/START-HERE/README/AGENTS/CHANGELOG 同步）；**未写代码、未装 Android SDK/Rust、未构建、未提交未推送**。工具链只读检查：JDK 17 已有、Node 26 已有；Gradle/adb/Android SDK/Rust 未装（S3 第 1 周先补）。
- **2026-12-31 客户端技术栈变更（用户指示）+ 工具链安装/验证**：用户追加指示“改成APP架构自己写，不使用JAVA环境，先安装必要环境（rust为主）”“前端不使用web，自研”“以后命令也尽量不用 pwsh”。① **方案**：S3-01-B 改为 Rust（edition 2024）+ egui/eframe 0.38（glow/OpenGL ES，android-native-activity）+ 自研设计系统/组件/状态/页面；入口 `#[no_mangle] android_main` + NativeActivity，`hasCode=false`、APK 无 classes.dex；共享层 `clients/crates/q1-core`、`q1-ui`、`q1-app`（待建）；S3-01-C 改为 Rust + egui/eframe 原生 exe（无 Tauri/WebView2/Vue/TS/pywebview）；无 Kotlin/Compose/Gradle/JDK、无 Web 前端（详见重写后的 S3-01-B/C 方案表与验收）。② **已安装并验证（2026-12-31）**：Rust 1.101.0（stable-x86_64-pc-windows-gnu，rustup 官方源；4 个 Android targets：aarch64/armv7/x86_64/i686）；Android SDK（build-tools 36.1.0 / platforms android-36 / platform-tools 37.0.4 / NDK 28.2.13676358 = r28c；用户环境变量 ANDROID_HOME/ANDROID_SDK_ROOT/ANDROID_NDK_HOME/ANDROID_NDK_ROOT 已设）；cargo-ndk 4.1.2；apksigner 1.0.2（纯 Rust）；winlibs MinGW-w64 GCC 16.2.0（msvcrt）到 `%USERPROFILE%\.local\mingw64`（PATH 前插 gcc/as/dlltool/ld；原因是 rust-mingw self-contained 的 dlltool 缺 as.exe，parking_lot_core/getrandom 构建报 CreateProcess 失败）；未安装/未用 Gradle、Kotlin、cmdline-tools、apksigner.jar；本机 JDK 17、Node 26 不参与客户端构建。③ **环境探针**（`.cache/android-probe/`，本地不入库、非产品代码）：桌面 `cargo build --release --bin q1_probe_desktop` 成功（2m 58s，exe 3,911,168 字节；`timeout 3` → run_exit=124 存活无崩溃；1 个 deprecation warning 见 STATUS）；Android `cargo ndk -t arm64-v8a --platform 26 -o jniLibs build --lib` 成功（dev 2m 18s，libq1_probe.so 162,529,272 字节）；APK 无 Java 打包：aapt2 link → zipfile STORED 写入 .so → zipalign -f -P 16 4 → apksigner sign --ks q1.p12（PEM --key/--cert 对 OpenSSL 3.5 生成的 PKCS#8/PKCS#1/EC 私钥均报 “Not an RSA, EC, or DSA private key”，改用 PKCS#12 keystore 成功）→ out/q1-probe.apk 162,554,270 字节；apksigner verify → Verifies（v2 true、v3 true、v1 false 符合 minSdk 26）；aapt2 dump badging → com.q1.probe、minSdk 26、targetSdk 36、compileSdk 36、launchable-activity android.app.NativeActivity；dump xmltree → hasCode=false、NativeActivity、android.app.lib_name；APK 条目仅 AndroidManifest.xml + lib/arm64-v8a/libq1_probe.so（**无 classes.dex**）；zipalign -c -P 16 4 通过。④ **踩坑**：cargo-ndk 4.1.2 与 aapt2.exe 不接受 MSYS 风格 `/c/...` 路径（NDK 版本探测/I/O 报错）→ 环境变量与 -I 用 Windows 路径；openssl 需 MSYS_NO_PATHCONV=1 才能写对 -subj；rsproxy 镜像首次 504 → 官方源成功。⑤ **文档**：本卡 S3-01-B/C 方案表与验收、工具链段、本记录；PLAN-20261231 confirmed-2；roadmap-v1.4、tech-roadmap-v1.2（3.2/3.3 重写及零散条目）、requirements-v1.5/design-proposal-v0.5 的 token 句、规范 01/03/README、AGENTS/README/START-HERE/STATUS/CHANGELOG、android/README、desktop/README。⑥ **未做**：未建产品工程（clients/android/desktop 骨架、android/build.py 待建）；未连真机 adb install/启动画面验证；未写服务端/客户端业务代码；未提交未推送。⑦ 详见 STATUS 交接日志与 CHANGELOG（Changed 条目）。
- **2026-12-31 S3 开工日主体交付（8 个 Agent 并行 + Lead 整合）**：用户“S3开工，开多agent”。① **Agent 交接**：`s3-content`（S3-A1：rubric/question_type 草稿写接口 4 写操作、reviews/pending `include_meta` 标题摘要（默认仍 5 字段不变）、teaching-paths apply-preview 公开只读；新增测试 59 passed；**无迁移 0005**）；`s3-notes`（S3-A2：知识总结卡单节点/聚合/批量 3 操作 + notes/versions 8 操作；67 passed；迁移 0006）；`s3-ai`（S3-A3：34 路由 AI 配置/提示词版本/记忆/项目级基线；37 passed；迁移 0007）；`s3-ops`（S3-A4：backups 4 + print 7 操作；15 passed；迁移 0008；Edge headless 真实 PDF 53,639 B）；`s3-core`（q1-core：API 客户端/配置/token/本地存储/离线队列；59 passed；Android arm64 交叉编译通过）；`s3-android`（Android 壳 + build.py；debug APK 167,580,070 B / release APK 8,442,278 B；无 classes.dex；签名/对齐/清单校验通过；`adb devices` 空→真机未验）；`s3-desktop`（托盘/自启/服务管理/CLI；40 tests；release exe 26,087,253 B）；`s3-ui`（P0 效果图：手机 M-01～M-09 9 张 780×1688 + 电脑 D-01～D-08 8 张 2880×1800 + 17 HTML + gallery + README，全部 clipped=0/overflow=0，**待用户审批**）。② **Lead 整合**：`server/app/main.py` 收紧为严格挂载 `s3_content`/`s3_notes`/`s3_ai`/`s3_ops` 四个 router；`tools/gen_openapi.py` 更新 TAGS/描述并重生成 `shared/openapi/q1-server-v1.yaml`（**85 paths / 124 operations / 110 个 422 / 15 tags**；`--check` 通过）；`test_week3_contracts.py` 常量与 15 组计数更新（31 passed）；既有测试适配（`test_backup_restore.py` 动态迁移版本、`test_week1/2_acceptance.py` 固定 0001–0004 历史子集、`test_s2_content_api.py` 允许写方法并存）；`cargo test --workspace` → 102 passed；最终 `python android/build.py --release`（8,442,278 B，`Verifies`）与 `cargo build -p q1-desktop --release` 通过；ruff check/format（server 109 files formatted + tools/gen_openapi.py）通过；`tools/check_env.py` 通过 12 / 警告 1 / 失败 0；`check_links` 1311/96、`md_check` 150/0；全量 `pytest server/tests -q` → **3292 passed, 1 failed in 432.93s**（唯一失败 `test_jobs.py::test_worker_concurrent_first_run_once_on_new_db` 的旧迁移版本断言；已改动态并单测复验 1 passed；全量复跑未重做）；`cargo clippy --workspace --all-targets -- -D warnings` 通过。`q1-app` clippy 警告与 `q1-ui` 未使用依赖已清。③ **后置/未完成**：S3 整卡仍 doing——**生产 UI 未实现（等 P0 效果图经用户审批，规范 07）**；S3-A 后置项（AI usage/tool-policy/eval/config 导入导出、真实 provider 调用与路由执行、记忆自动提取/向量（显式拒绝）、备份 counts 未含新表、打印无后台 worker/公式渲染/真实硬件、rubric 写不回写 `questions.rubric` 内联 JSON、pending `include_meta` 需显式）；q1-core 无 SQLite；Android 真机安装/启动/GLES 未验；desktop 托盘菜单未人工点击、未拉真实 uvicorn、未做常驻托盘；S3-D 功能闭环（三大板块/回响四阶/新题型落库/批阅台/问派蒙/启程手册等）、S3-V 独立复核、S3-F 验收与 V1 预览候选、S3-Z 未完成；未 commit/push。

- **2026-12-31 深夜～2027-01-01 凌晨 S3-D 开工（P0 获批 + 手机端生产 UI + S3-D 服务端闭环）**：① **用户审批**：P0 效果图获批（Q1 可以；Q2/Q3/Q4 由 Lead 自定；Q5 符合逻辑即可；Q6 未出图状态在制作 UI 时补上，所有 UI 动画都要加上；Q7 命名无所谓）；UI gate 放开（`UI_IMPLEMENTATION_APPROVED=true`）。② **首轮 3 个子 Agent（s3-mobile-ui / s3-desktop-ui / s3d-backend）因 RATE_LIMIT(429) 未产出**；重跑 `s3d-backend2` 成功。③ **Lead 落地 `q1-ui`**（theme/motion/widgets/starmap/starfield；23 tests）与 **`q1-app` 手机端 P0 生产 UI**（M-01～M-09 + Q6 未出图状态 + 设置页 + P1 占位页；全部动效时间驱动、reduce_motion 全关；12 tests；PrintWindow 截图 21 张核对，`.tools/m-*.png`）。④ **S3-D 服务端**（s3d-backend2）：`app/api/s3_d.py` 30 路由（echo 6 / practice 5 / grading 7 / selection-sheets 8 / new-question-types 4）+ 迁移 `0009_s3_d`（9 表 14 索引）+ `test_s3_d_*.py` 27 passed；q1-core +30 方法 / +5 Query 类型，64 passed。⑤ **Lead 整合**：main.py 挂载 s3_d；gen_openapi 更新（20 组 / 154 操作 / 139 个 422 / 20 tags；105 paths）；`shared/openapi/q1-server-v1.yaml` 重生成 --check 通过；`test_week3_contracts.py` 31 passed；`test_s3_d_api.py` 去重复挂载后 27 passed。⑥ **s3-desktop-ui2 完成**：`desktop/src/ui/{mod,state,demo,kit}.rs` + `ui/pages/{mod,d01,d02,d03,d05,d06,d07,d08,misc}.rs`，`main.rs` 改 `DesktopApp` 持 `ui::DesktopUi`，托盘/自启/服务/CLI 与既有 40 测试保留；D-01～D-08 + 设置 + 6 占位页 + 全部动效 + 未出图状态；`cargo test -p q1-desktop` 69 passed；clippy 通过；release exe 26,679,478 B；截图 31 张 `.tools/dsk-*.png`（本机硬件 GL 白屏 → `target` 下 `opengl32.dll` 用 Mesa llvmpipe，gitignored）。⑦ **Lead 复核**：`cargo test --workspace` → 170 passed；`cargo clippy --workspace --all-targets -- -D warnings` 通过；`cargo fmt --all -- --check` 通过；release CLI 冒烟正常；全量 `pytest server/tests -q` → **3320 passed in 599.26s**；android release APK 8,704,422 B、Verifies；ruff/check_env/check_links/md_check 通过。⑧ **未做/待办**：手机/桌面 UI 接 q1-core 真实 API（当前演示数据）；新题型接把关台；P1/P2 页面先出效果图审批；S3-V 独立复核、S3-F 验收 + 双端 v0.1 预览候选（先审后发）、S3-Z；未 commit/push。详见 STATUS 交接日志「2027-01-01 S3-D 进展 1」。

- **2027-01-01 中午 S3-D 进展 2（手机端接真实服务端 API；新题型接把关台；迁移 0010）**：① **手机端 q1-app 接真实 API（Lead）**：新增 `clients/crates/q1-app/src/remote.rs`（后台线程 mpsc：Connect/Refresh/Disconnect/CreateNote/AddEcho；事件 Connected/Data/Notes/Echo/Info/Error/Disconnected；`RemoteData`、`RemoteState`/`RemoteStatus`、`build_star_map`/`parse_node`/`items_of`/`to_redo`/`short_error`；5 单测）；`state.rs` 增 `remote`/`remote_handle`/`remote_nodes`/`settings_tab` 与 `poll_remote`/`apply_remote_data`/`connect_remote`/`disconnect_remote`/`refresh_remote`/`current_remote_node_id`/`create_remote_note`/`add_remote_echo`；`pages/misc.rs` 设置页两页签（服务端连接：地址/用户名/密码掩码/登录/注册并登录/刷新/断开/状态/统计；演示开关 7 项），占位页在线显示真实回响与新题型摘要；`pages/home.rs` 浮卡 `echo/summary.to_redo`、抽屉 `DrawerView`（真实节点/总结卡正文/关联星点/笔记数）；`pages/notes.rs` 真实笔记列表与写入（POST /notes）；`apply_env_overrides` 增 `Q1_REMOTE_URL/USER/PASS/REGISTER`；`examples/mobile_preview.rs` 本地预览示例。`cargo test -p q1-app` → **17 passed**；真实临时服务端（8765，`.tools/wire-mobile/`）+ 自建 3 节点/2 边/2 笔记/1 题/1 回响/1 新题型，`mobile_preview.exe` 截图 6 张（`.tools/wm-*.png`）核对设置页「已连接：wire_admin（admin）· 节点 3 · 关系 2 · 笔记 2 · 新题型 1 · 回响待重做 1」、真实抽屉/笔记页/回响页。② **新题型接把关台（Lead）**：`REVIEW_TARGETS` + `new_question_type→new_question_types`；`ReviewTargetType` 6 项；`AuditTargetType` 14 项 + `shared/schemas/audit_log.schema.json` enum 加 `new_question_type`；`reviews.py` `_attach_pending_meta` 新题型分支；`s3_d.py` 新题型审计 target_type 改 `new_question_type`；迁移 `0010_review_new_question_type.{up,down}.sql` 重建 `audit_logs` CHECK（旧行/索引保留；down 归并 other）；新增 `test_s3_gate_review.py` **6 passed**，同步 `test_reviews_api.py`/`test_s3_d_api.py`/`test_s3_d_migration.py`；OpenAPI 重生成 `--check` 通过（105 paths / 154 ops / 139 个 422 / 20 tags）。③ **客户端**：`TEMP` 指向 `.tools/tmp` 后 `cargo test --workspace` → **175 passed**；clippy/fmt 通过；Android release 重建 **13,578,662 B**、`Verifies`、无 classes.dex。④ **进行中**：`s3-wire-desktop2`（桌面端接真实 API；此前 429 未产出）。⑤ **待办**：桌面端接线复核；全量 pytest 结果回填；手机端批阅/练习接真实接口（后置）；S3-V/S3-F/S3-Z；未 commit/push。

- **2027-01-01 下午 S3-D 进展 3（S3-V 复核修订 + 桌面端接线）**：① **s3-wire-desktop2 完成**：`desktop/src/ui/remote.rs` + `state.rs`（remote/remote_handle/remote_nodes/freeze；poll_remote/handle_remote_event/apply_remote_data/connect_remote/disconnect_remote/refresh_remote/current_remote_node_id/create_remote_note/real_node/account_label；`Q1_REMOTE_URL/USER/PASS/REGISTER`、`Q1_FREEZE`）；设置页「连接与 AI」面板 408 高（状态/统计/地址/用户名/密码掩码/登录/注册并登录/刷新/断开/重新探测）；D-02/D-03/占位页/顶栏真实数据；`cargo test -p q1-desktop` 86 passed、clippy/fmt 通过；临时服务端 8766 + 11 张 `.tools/wd-*.png`。② **S3-V 独立复核（s3v-review，只读，服务端+手机端）结论「不通过」**：7 项必须修复（M1 断开不复位/迟到事件、M2 重连失败旧数据、M3 RemoteState Debug 明文口令、M4 笔记不按节点过滤、M5 short_time 字节切片、M6 回响总数、M7 0010 未回填历史审计行/down 有损）+ 19 条建议；实测 43/439/17 passed、clippy/fmt/ruff/gen_openapi --check 通过。③ **Lead 修订 7 项**：两端 remote.rs 手写 Debug 脱敏 + `is_ready()`；两端 connect/disconnect 换 handle + 立即复位 + 连接中/失败清真实数据；q1-app handle_remote_event 守卫；笔记按节点过滤（q1-app notes.rs、desktop d03）；q1-app short_time is_ascii；回响总数用 summary.total（q1-app misc、desktop misc/d02）；0010 up 回填 `other+details.target='new_question_type'` 与 down 标记 `original_target_type` 可逆，down 写标记；注释 13→14/5→6。新增 q1-app state 4 个回归测试。④ **验证**：`cargo test --workspace` 196 passed（android 2、app 21、core 64、desktop 86、ui 23）；clippy workspace、fmt 通过；desktop release 27,422,895 B；Android release 13,578,662 B、Verifies、SHA-256 2c40ae46…；定向 pytest（gate_review + s3_d_migration + week3_contracts + s3_d_api + reviews_api）482 passed in 271.87s；gen_openapi 重生成 --check 通过；ruff 115 files formatted；全量 pytest 第三次运行中。⑤ **事故记录**：修订注释时 PowerShell 批替换误伤 `schemas/reviews.py`(1→3) 与 `repositories/s3_d.py`(审→计)，从 DSH 会话日志重放重建原文恢复（`.tools/recovered/`），回归 482 passed；后续文本修改一律 apply_patch。⑥ **未做/后置**：复核建议中 fetch_all 错误汇总、新题型公开读按 approved 过滤、add_remote_echo UI 调用、D-01/D-04～D-08 真实数据、手机端 M-05～M-09 真实接口；S3-F 验收报告 + 双端 v0.1 预览候选、S3-Z、commit/push。

- **2027-01-01 下午 S3-V 复验与全量回归**：① **S3-V 复验（s3v-review 第二轮）**：**通过**（M1–M7 逐项通过；43 passed；q1-app 21 + q1-desktop 86 passed；clippy/gen_openapi --check/ruff 全过）。② **第三次全量 pytest**（可写 TEMP、-p no:cacheprovider）：**3330 passed, 1 failed in 871.99s**；唯一失败 `test_s3_notes_api.py::test_concurrent_patch_does_not_lose_versions`（两线程共用同一 TestClient → `sqlite3.ProgrammingError: SQLite objects created in a thread…`，偶发 flake）。**修复**：`_worker` 内每线程 `TestClient(client.app)`；单测 6/6、文件 53 passed、ruff 通过。③ **第四次全量**运行中（`.tools/s3e-full-pytest4.log`）。④ 待办：S3-F 验收报告 + 双端 v0.1 预览候选（先审后发）、S3-Z；未 commit/push。
- **2027-01-01 收尾**：第四次全量 `pytest server/tests -q -p no:cacheprovider`（TEMP=.tools/tmp）→ **3331 passed in 719.27s（0:11:59），exit=0**。
- **2027-01-01 S3 收口（多 Agent + Lead 整合 + S3-V 独立复核）**：用户「开多agent完成S3」。5 子代理：`s3-backend-finish`（新题型可见性、五列表全量 `total`、备份 counts 33 表、受控 AI 执行 `POST /api/v1/ai/chat` + `GET /api/v1/admin/ai/usage`、`test_s3_ai_chat.py` 9、定向 567 passed）；`s3-mobile-wire`（q1-app M-04～M-09 真实接线 + q1-core `patch_raw`/`post_raw_bytes`/`notes_*`；q1-app 49、q1-core 75）；`s3-desktop-wire` 两轮（D-01/D-04～D-08 真实接线 + D-05 上传→建页→mock 识别 + D-06 PATCH 校对；desktop 105）；`s3-ui-p12`（`docs/design/ui-p12/` 19 页 30 图 + 30 HTML + index + README + `_build/`；30/30 渲染无溢出；**未写生产 UI，状态 review 待用户审批**）；`s3-demo-pack`（`shared/samples/demo-pack/`、`tools/demo_data/build_demo_db.py`、`shared/samples/README.md`、`test_demo_pack.py` 4 passed；演示库 839,680 B + files 1,259 B）。Lead：`q1-core/src/ai.rs`（AiConfig + 密钥脱敏 + 错误含密钥丢弃）、`tools/release/build_preview.py`、Python 3.12.10 embeddable + 14 依赖包 495 文件（`.cache/preview-build/python`）、`docs/releases/RELEASE-NOTES-v0.1-preview.md`、`docs/plans/S3-ACCEPTANCE-REPORT.md`、候选构建与便携包冒烟、全量回归与文档同步。**验证**：全量 `pytest server/tests -q -p no:cacheprovider` → **3347 passed in 937.16s（0:15:37）**，EXIT=0；`cargo test --workspace` → **254 passed**（android 2、q1-app 49、q1-core 75、desktop 105、q1-ui 23）；`cargo clippy --workspace --all-targets -- -D warnings` 与 `cargo fmt --all -- --check` 通过；ruff `All checks passed!` / `121 files already formatted`；`gen_openapi.py --check` 通过（**107 paths / 156 operations / 141 个 422 / 20 tags**）；APK `0.1.0-preview.20270101` **14,078,780 B**（SHA-256 `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3`；Verifies v2/v3、11 entries 无 dex、zipalign OK、badging versionCode 20270101 / 5 个 mipmap 图标 / arm64-v8a）；desktop release exe **28,345,194 B**（`.rsrc` 0x2adb8；`--help` exit 0）；便携 zip **25,116,355 B**（SHA-256 `a12026a0dc00687c9124b78d39471ca15c5b9652a9d09834a9bfaa5e34ad7a89`；631 entries）；`SHA256SUMS-0.1.0-preview.20270101.txt`；便携包冒烟通过（解压到 `.cache/preview-smoke`，包内 python 起 uvicorn：health 200 `{"status":"ok","version":"0.1.0"}`、16 题、`demo_member` 登录成功、rubric 11/题型卡 4/新题型 3（total 3）/节点 13）。**S3-V**：通过（0 项必须修复；13 条建议；详见 docs/plans/S3-V-REVIEW.md）（`docs/plans/S3-V-REVIEW.md`）。**状态 done**（P1/P2 生产 UI 待用户审批后实现；Android 真机未验证、桌面 GUI 运行态未截图、真实 OCR/打印机硬件/服务端后置见验收报告 §10）；**本轮改动未 commit / 未 push**（用户未要求）。
