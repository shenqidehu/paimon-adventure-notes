# AGENTS.md — 项目级协作规范（所有 Agent 必读）

> 本文件对本仓库内所有人类开发者与 AI Agent（含子 Agent）生效。开始任何任务前先读本文件，再读 [docs/standards/README.md](docs/standards/README.md) 与任务卡。**新对话、新 Agent 或上下文压缩之后**，先读 [docs/plans/STATUS.md](docs/plans/STATUS.md)（唯一进度事实来源）与 [docs/plans/START-HERE.md](docs/plans/START-HERE.md)，按 [规范 06](docs/standards/06-session-startup-and-handoff.md) 做开工自检并领取任务。冲突时优先级：用户当前指令 > 本文件 > 规范细则 > 任务卡。

## 1. 项目一句话

**派蒙的冒险笔记（Paimon's Adventure Notes）**，发布者 **提瓦特闪光**，项目本体 **MIT** 开源。以**知识库 + 题库**为双底座，前端三大板块 **知识星图**（知识梳理）、**万卷库**（题型总结）、**卷轴工坊**（做题中心），配 **批阅台**、**问派蒙**（核心 AI Agent）、**回响**（个人题库+四阶重做）、**我的行囊**（成就）；Android App + Windows 服务端/控制中心 + 便携打印机（2027-01-25 后开工）。设计基线见 [本体设计方案 v0.5](docs/product/design-proposal-v0.5.md) 与 [需求 v1.5](docs/product/requirements-v1.5.md)。

> **声明**：本项目为个人非商业开源项目，**与原神、米哈游及其关联公司无关**；“派蒙”等名称仅用于同人风格的项目命名，不使用官方图片、Logo、角色立绘、音乐或其他官方素材。项目不冒充官方，不使用“官方”“正版授权”等表述。

## 2. 发布范围与时间边界

- **默认只会在 GitHub 发布完整源码和构建，不上任何应用商城**（除非用户另有明确说明）。
- 介绍网页随仓库发布，并通过 **GitHub Pages** 提供访问；Pages 源为 `main` 分支根目录的 `index.html`（与 `website/index.html` 同步）。
- **反代模块不在本仓库**：反代模块已独立为**私有仓库**（私人自用，不对外公开），并完成独立 Android App（用户 2026-12-22 反馈真机验证成功）。其接口契约、上游适配代码、上游调研、验证资料、实现细节与素材均在私有仓库，**不随本体仓库发布**。本仓库不包含任何反代代码、上游逆向资料、实现细节或反代素材，也不要将它们提交进来。
- 软件部分（本体 App、服务端、桌面端、打印模板/模拟器）现在可开工；**打印机硬件（采购、焊接、组装、点亮）2027-01-25 之后才可开工**。
- V3 规划于 2026-12-24 定稿并完成第二轮 AI 配置/记忆补充（[需求 v1.5](docs/product/requirements-v1.5.md)、[设计方案 v0.5](docs/product/design-proposal-v0.5.md)、[路线图 v1.4](docs/product/roadmap-v1.4.md)、[架构总览 v0.6](docs/architecture/overview.md)、[技术路线图 v1.2](docs/architecture/tech-roadmap-v1.2.md)、[V3 契约草案](shared/contracts-v3.md)、[AI 契约草案](shared/contracts-ai-v3.md)、ADR-0001～0009）；一阶段样板（2026-12-29 改为本地已有的物理选必一文件；**2026-12-30 再缩 S2 样板为物理选必一第一、二章**：第一章动量守恒定律 157 题 + 第二章机械振动 107 题 = 264 题，补 rubric/题型卡/新题型/前置关系与教学路径，第三、四章、疑难破、增分测评卷移出 S2 以后另立任务；学校跳过必修三，教学路径可配置；数学平面向量移出一阶段样板；S2 任务卡 [TASK-S2-01](docs/plans/TASK-S2-01.md)，处理标准格式 [规范 08](docs/standards/08-content-processing-format.md)）；本体代码已于 2026-12-25 正式开工，**S1 第一周（2026-12-25～2026-12-31）D1～D7 已完成并推送 `origin main`（`0a5b030` feat(server)…、`dd1580e` docs: 记录 S1 第一周推送结果）**；**S1 第二周（计划窗口 2027-01-01～2027-01-07，2026-12-27～28 提前完成，任务卡 [TASK-S1-W2-01](docs/plans/TASK-S1-W2-01.md)）已完成**：账户/会话骨架（scrypt + Bearer 会话）、录入管线（内容寻址资产 + 批次/页面/条目 + 可插拔 mock 识别 + 校对/打标 + 提交审核）、教学路径配置 API 与物理/数学样板、导入模板（JSON 纯文本 + 题目图像）与通用导入器（`--rehash` 兼容旧口径）、迁移 0004 新增 6 表（共 31 表）、新增 24 个 HTTP 操作（合计 59）；**S1 第三周（2026-12-29 提前完成，任务卡 [TASK-S1-W3-01](docs/plans/TASK-S1-W3-01.md)）已完成**：备份/恢复工具（`server/app/backup.py`、`tools/backup_restore.py`，真实库只读演练通过）、静态 OpenAPI 41 paths / 59 operations + 统一 422 `ErrorResponse`（`tools/gen_openapi.py`）、`manifest.schema.json` 纳入契约测试、P1 评测骨架（`shared/samples/eval-p1/`、`tools/eval_p1.py`）、`S1-ACCEPTANCE-REPORT.md`、`S2-PREP.md`；全量 **`2894 passed`**；第三周已按用户要求提交推送 `origin main`（`689f44a`，记录 `da3b8a2`）；**UI 概念稿 5 版已由 minimax-m4 子代理产出（`docs/design/ui-concepts/`）；用户 2026-12-29 决定综合方向（A 总体 UI/问派蒙/手机笔记/知识星图；B 电脑端笔记页去仿书页特效；C 手机批改 + C/E 电脑端数据上传、批改、控制中心；D 刷题模式与计时器），总体方案已产出（`docs/design/ui-overall/`：README、screens.md、handoff.md、index.html、design-system.css、prototype-mobile/desktop.html、preview-overall/mobile/desktop.png），**2026-12-30 23:26 经用户审核通过**；生产界面按批准方案与规范 07 逐批出效果图审批后实现，介绍网页不改**；第二周改动已按用户 2026-12-28 指示提交并推送 `origin main`（`0854808` feat(server)…；同步网页 v0.4 文案）；真实样板（用户指定 `corpus/entities/questions.jsonl`：第一章 157 题 + 第二章新增 107 题 = **264 题** + 5 张题目图像 + 配套出处 645 / 节点 141 / 关系 139 / 审计 264）已导入本地个人库 `server/data/q1.db` 与 `server/data/files`（仅本地、gitignore、不入库、不对外分发；第一章 2026-12-28 00:16、第二章 00:50 左右导入，`--rehash` 重算 264 题 content_hash）；介绍网页 v0.4 文案同步（2026-12-28，用户指示“不大改 UI，无需审核”，只改文字节点，星空 UI 沿用 v0.1，`website/index.html` 与根 `index.html` 同步）；S1 按 [技术路线图 v1.2](docs/architecture/tech-roadmap-v1.2.md)、[开工计划](docs/plans/PLAN-20261225-正式开工.md) 与任务卡实施，第一周周报见 [WEEK1-REPORT-20261231.md](docs/plans/WEEK1-REPORT-20261231.md)、第二周周报见 [WEEK2-REPORT.md](docs/plans/WEEK2-REPORT.md)；**S2 已完成（2026-12-31）：技术准备（2026-12-30）——`tools/content_pack/` 校验/导入器（S2-A）、rubrics/question-types 4 个读接口（S2-B，合计 63 operations / 45 paths）、备份 counts 扩展、自建示例验收测试（`test_s2_acceptance.py`）；S2-C 内容处理（本地 `corpus/s2/s2-c12-20261230-01/`：rubrics 75、题型卡 16、新题型附件 7、锚点 15 + prerequisite 边 85 覆盖 100%、教学路径）、S2-D 真实本地库导入审核（107 目标 approved、无自审、audit_logs 576）、S2-V 独立复核与二次复验通过（必须修复项已修订，22 条勘误审计）、S2-E 收尾；全量 3115 passed；[S2 验收报告](docs/plans/S2-ACCEPTANCE-REPORT.md)；已提交推送 `origin main`（`3ad33ca`，2026-12-31）；**2026-12-31 用户拍板 S3 提前启动，任务卡 [TASK-S3-01](docs/plans/TASK-S3-01.md)（todo；S3 2026-12-31～2027-01-27；V1 预览先审后发 2027-01-28～02-03；客户端技术栈 2026-12-31 按用户指示改为 **Rust 自研**（不用 Java 环境、无 Web 前端：Android Rust + egui/eframe + OpenGL ES/NativeActivity，无 DEX；Windows Rust + egui/eframe 原生 exe；不用 Kotlin/Compose/Gradle/Tauri/WebView2/Vue/TS/pywebview；工具链 Rust 1.101.0 + Android targets + SDK build-tools 36.1.0/platform 36/platform-tools 37.0.4 + NDK r28c + cargo-ndk 4.1.2 + 纯 Rust apksigner 1.0.2 已安装）；演示数据用本地自建数据；OCR 素材开工后发）**）**；**2027-01-01：S3-D 服务端闭环（`s3_d.py` 30 路由 + 迁移 0009；新题型接入把关台 + 迁移 0010）、手机端/桌面端 P0 生产 UI（q1-ui + q1-app + desktop）完成并接入真实服务端 API（离线回演示数据）、S3-V 独立复核「不通过→7 项必须修复修订→复验通过」、全量 pytest 3331 passed、`cargo test --workspace` 196 passed；应用图标（用户提供，主图标 cel-shading-curious，`assets/icons/`）已接入 Android / Windows / 网页 favicon / README；目录清理释放 34.5 GB（`target/`、`.cache` 浏览器 profile、临时目录等可重建产物已删）；**2027-01-01 下午 S3 收口（用户「开多agent完成S3」；5 子代理 + Lead 整合 + S3-V 独立复核）**：服务端后置收口（新题型可见性、五列表 `total`、备份 counts 33 表、受控 AI 执行 `POST /api/v1/ai/chat` 与 `GET /api/v1/admin/ai/usage`；OpenAPI **107 paths / 156 ops / 141 个 422 / 20 tags**）；手机端 M-04 问派蒙本地 OpenAI 兼容接口、M-05～M-07 真实批阅、M-08 真实练习、M-09 沙漏联动（q1-app 49 tests）；桌面端 D-01/D-04～D-08 真实接线（含 D-05 上传→建页→mock 识别、D-06 PATCH 校对与提交、D-07 把关台、D-08 批阅台；105 tests）；`q1-core` 新增 `ai.rs`/`patch_raw`/`post_raw_bytes`/`notes_*`（75 tests）；`cargo test --workspace` **254 passed**、clippy/fmt 通过；全量 pytest **3347 passed in 937.16s**；ruff 121 files + gen_openapi --check 通过；自建演示数据包 `shared/samples/demo-pack/`（16 题/13 节点/18 边/11 rubric/4 题型卡/3 新题型，`tools/demo_data/build_demo_db.py`，test_demo_pack 4 passed）；P1/P2 效果图 `docs/design/ui-p12/`（19 页 30 图，30/30 渲染无溢出，**状态 review 待用户审批，未写生产 UI**）；**v0.1 预览候选已产出 `dist/`（先审后发，未发布/未打 tag）**：APK 14,078,780 B（SHA-256 `c02cfb1b…`）、Windows 便携 zip 25,116,355 B（SHA-256 `a12026a0…`；内置 Python 3.12.10 embeddable + 14 依赖包 + 自建演示库 + start 脚本；便携包冒烟通过：health 200、16 题、demo_member 登录）；`docs/plans/S3-ACCEPTANCE-REPORT.md`、`docs/plans/S3-V-REVIEW.md`、`docs/releases/RELEASE-NOTES-v0.1-preview.md`。S3 任务卡 **done**（P1/P2 生产 UI 待用户批准效果图后实现；真实 OCR/打印机硬件后置；本轮改动未 commit/push）；**2027-01-01 晚更新：用户批准 P1/P2 效果图并指示发布 v0.1 → P1/P2 全部落地（手机 M-10～M-18、电脑 D-09～D-18；cargo 329 passed）、PC 多分辨率 + 本地数据自动接入修复、v0.1 预览版（tag v0.1.0-preview）已发布推送（APK 14,598,972 B、Windows 便携 zip 25,680,971 B、SHA256SUMS、RELEASE-NOTES；见 docs/plans/V0.1-RELEASE-REPORT.md）**；**2027-01-02 上午更新：S3 功能补齐 + 自检自修完成（工作区未 commit/push）→ 服务端 S3-V 后置收口（OpenAPI 109/158/143/20）、桌面 D-09～D-18 写接口与响应式 Canvas（去黑边）、手机返回键 + JNI 中文输入桥 + 字体 SC face/粗体、`widgets::button` 字号与 `starmap` 缩放、演示库扩充、文案去设计稿字眼、桌面 Authenticode 自签名；pytest 3367 passed、cargo 382 passed；修订候选 `0.1.0-preview.20270102` 在 `dist/`（未发布）；详见 docs/plans/V0.1.1-PRERELEASE-REPORT.md**；**2027-01-02 10:40 V4 拍板开工（版本 v2）**：用户拍板「记忆按你建议，agent直接做全能力，回响等都要作为真实页面，导航按逻辑顺序重组。把演示包单独打包，用户可导入。题库按你的来，完善就行。版本号直接v2」→ [V4-EXTENSION-PLAN-20270102](docs/plans/V4-EXTENSION-PLAN-20270102.md) 第三版 + [TASK-V4-01](docs/plans/TASK-V4-01.md)（doing）；新对话从 [START-HERE](docs/plans/START-HERE.md) 开始，进度以 [STATUS](docs/plans/STATUS.md) 为准。

## 3. 目录速查

| 路径 | 用途 | 谁能改 |
| --- | --- | --- |
| `docs/standards/` | 项目规范（01–06、07、08；06 为新会话开工与交接；08 为内容处理标准格式 q1-content-v1） | Lead 统一维护；子 Agent 只读 |
| `docs/product/` | 需求、路线图、产品设计、课标研究（公开版） | Lead / 文档任务负责人 |
| `docs/architecture/` | 本体架构总览、技术路线图 | Lead / 架构任务负责人 |
| `docs/adr/` | 架构决策记录（ADR） | Lead |
| `docs/plans/` | 阶段计划、任务卡（TASK-*，含 S2 任务卡 [TASK-S2-01](docs/plans/TASK-S2-01.md)）、周报（WEEK1/WEEK2-REPORT-*）、S1 验收报告、S2 准备清单、进度台账 STATUS.md、开工入口 START-HERE.md | Lead（STATUS 仅 Lead 更新） |
| `docs/design/` | UI 设计稿（`ui-concepts/`：minimax-m4 子代理产出的 A～E 五版概念稿，每版 concept.md + prototype.html + preview.png + 共用 design-tokens.md；`ui-overall/`：按用户 2026-12-29 综合决定产出的**总体方案**——A 总体 UI/问派蒙/手机笔记/知识星图；B 电脑端笔记页去仿书页特效；C 手机批改 + C/E 电脑端数据上传、批改、控制中心；D 刷题模式与计时器；含 README、screens.md、handoff.md、index.html、design-system.css、prototype-mobile/desktop.html、preview-overall/mobile/desktop.png；**UI 总体方案已于 2026-12-30 23:26 经用户审核通过；概念稿 5 版保留为参考；生产界面按批准方案与规范 07 逐批出效果图审批后实现**） | 设计任务负责人（概念稿/总体方案由 UI 子代理产出；生产 UI 须审批后按规范 07 实现） |
| `docs/research/` | 公开调研；`intake/`、`sources/` 仅本地保留且不入库 | 调研任务负责人；原始资料只读 |
| `D:\归档\资料`（仓库外） | **新资料根目录**：用户搜集与后续初步的新资料默认放这里；仅本地、只读、不入库（详见规范 01 第 6 节） | 用户放置；Agent 只读，不改写/不移动/不删除 |
| `website/` | 介绍网页正式版与效果图 | 网页/设计任务负责人 |
| `shared/` | 本体跨模块契约（V3 契约草案 contracts-v3.md、AI 契约草案 contracts-ai-v3.md；已落 12 个 JSON Schema + 静态 OpenAPI 45 paths / 63 operations + 统一 422 `ErrorResponse`（S1 59 + S2 4 个读接口）；`import-templates/`（`manifest.schema.json`、README、自建示例包；**`content-pack-v1/` 为 S2 内容补全包 q1-content-v1 的模板、manifest Schema 与自建示例**）、`samples/teaching-paths/`（物理/数学样板）、`samples/eval-p1/`（P1 黄金样例骨架），见 [shared/README.md](shared/README.md)） | 契约任务负责人 |
| `server/` | Windows 服务端（FastAPI + SQLite WAL）；S1 三周（D1～D7、W2-01、W3-01）已实现：迁移 0001～0004（31 表）、12 个 JSON Schema + 静态 OpenAPI（45 paths / 63 operations + 统一 422 `ErrorResponse`）、**63 个 HTTP 操作**（health/capabilities、出处簿、知识库、题库、把关台、任务队列、账户/会话、录入管线与资产、教学路径配置）+ asyncio `JobWorker` + 内容寻址资产存储 + mock 识别器 + 备份/恢复（`app/backup.py`，counts 11 表含 rubrics/question_types）+ P1 评测骨架 + S2 技术准备（`tools/content_pack/` 校验/导入器、rubrics/question-types 4 个读接口、`test_s2_acceptance.py` 自建示例全链路），全量 `3115 passed`；详见 [server/README.md](server/README.md) | 服务端负责人 |
| `android/`、`desktop/`、`firmware/` | **S3 提前启动（2026-12-31，TASK-S3-01）**：客户端改 **Rust 自研**（用户 2026-12-31 指示：不用 Java 环境、前端不用 Web）——`android/`（Rust + egui/eframe + OpenGL ES/NativeActivity，APK 无 classes.dex；cargo-ndk + aapt2 + zipalign + 纯 Rust apksigner）、`desktop/`（Rust + egui/eframe 原生 exe；无 Tauri/WebView2/Vue/TS/pywebview）、共享层 `clients/`（q1-core/q1-ui/q1-app）；工程已建并 S3 收口（2027-01-01）：`clients/crates/{q1-core,q1-ui,q1-app}`（测试 75 / 23 / 49）、`android/`（release APK `0.1.0-preview.20270101` 14,078,780 B，含 5 密度启动图标，无 dex）、`desktop/`（release exe 28,345,194 B，105 tests，含 exe 资源/窗口/托盘图标）；`shared/samples/demo-pack/` 自建演示数据 + `tools/demo_data/build_demo_db.py`；应用图标资源在 `assets/icons/`（主图标 cel-shading-curious，备选 engraving-wink）；`firmware/` 后续 | 对应模块负责人 |
| `tools/` | 可复用脚本（`check_links.py`、`check_env.py`、`import_template/` 校验与导入、`backup_restore.py` 备份/恢复 CLI、`eval_p1.py` P1 评测、`gen_openapi.py` 生成/校验静态 OpenAPI、`content_pack/` 内容补全包校验与导入（S2-A）、`research/kebiao/` 课标脚本） | 脚本作者 |
| `.tools/`、`.cache/`、`.dsh-highres-vision/` | 本地依赖/工具缓存，**不入库** | 任何人本地使用 |

完整目录与命名规则见 [01-directory-and-naming.md](docs/standards/01-directory-and-naming.md)。

## 4. 硬规则（违反即返工）

1. **不创建 git commit、不 push**，除非用户明确要求（本次发布已获用户批准）。
2. **密钥不入库、不进日志、不进截图、不进文档**。真实密钥只从环境变量或本机凭据运行期读取；仓库只放 `.env.example` 占位符。客户端本地 API 密钥存设备加密凭据（Windows 凭据管理器/Android Keystore），不写日志、不上传服务端；官方实例主库签名密钥只从部署环境注入。
3. **子 Agent 只写任务卡指定的目录/文件**；不改 `AGENTS.md`、`docs/standards/`、他人负责的文件；发现问题写“建议”。
4. **原始资料只读**：本机新资料根目录 `D:\归档\资料`（仓库外，仅本地，不入库；用户以后初步的新资料都放这里）以及旧目录 `docs/research/sources/`、`docs/research/intake/` 中的原始文件不改写、不移动、不重命名、不覆盖；旧目录**整体不入库**（`.gitignore` 已忽略）。需要派生/脱敏/切图时写到 `.cache/` 或任务指定输出目录，不写回资料目录。
5. **敏感素材仅本地**：用户上传的试卷含姓名/班级等个人信息，只用于本地评测，不上传第三方、不放入公开仓库/文档/截图。用户上传或搜集的未授权扫描件/教辅电子版（含 `D:\归档\资料` 下的 PDF）可用于个人学习（本地/个人库），但不得进入公开仓库、公开网页与公开构建，不对外分发；公开文档只写摘要与来源，不贴原文、原图或下载链接。
6. **契约先行**：跨模块接口先写进 `shared/` 再实现；实现与测试以契约为准。
7. **先验证再汇报**：运行测试/命令并给出真实输出摘要；失败就写失败原因与下一步。
8. **中文文档**；代码标识符、命令、日志保持原文。
9. **打印机硬件禁令**：2027-01-25 前不得采购、焊接、组装硬件；软件侧模板/模拟器不在此限。
10. **不引入重依赖**：核心优先标准库或轻量依赖；新增依赖写入模块的 `pyproject.toml` 并说明理由。
11. **UI 审批 gate**：任何 UI（Android App、Windows 控制中心、介绍网页、打印机屏幕）设计前，必须先产出效果图交用户审批；未获明确批准不得开始 UI 编码、样式实现或推送网页。介绍网页 v0.1 已于 2026-12-21 获用户审批通过；v0.2 文案同步（星空 UI 沿用 v0.1）于 2026-12-23 获用户审核通过（“推送”）并已推送 GitHub/Pages（提交 `8d35976`）；v0.3 文案（V3 规划与开工信息，星空 UI 与布局沿用 v0.1，不改风格）于 2026-12-24 获用户审核通过（“没问题……直接推送”）并已推送；v0.4 文案同步（S1 第二周收口与两章样板入本地库摘要，星空 UI 与布局沿用 v0.1，只改文字节点）于 2026-12-28 按用户指示“更新网页（不大改UI，无需审核）”更新并推送。**UI 概念稿 5 版（`docs/design/ui-concepts/`：A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对）于 2026-12-29 由 minimax-m4 子代理产出；用户 2026-12-29 决定综合方向：A 为总体 UI 与问派蒙、手机端笔记、知识星图；B 为电脑端笔记页（不要仿书页特效）；C 采用手机端批改设计并与 E 综合完成电脑端数据处理与管理（数据上传、批改、控制中心）；D 作为刷题模式与计时器 UI；总体方案由子代理产出（`docs/design/ui-overall/`），**2026-12-30 23:26 经用户审核通过**；生产界面按批准方案与规范 07 逐批出效果图审批后实现；**P0 效果图（`docs/design/ui-p0/`：手机 M-01～M-09、电脑 D-01～D-08）于 2026-12-31 经用户明确批准（Q1 可以；Q2/Q3/Q4 由 Lead 自定；Q5 符合逻辑即可；Q6 未出图状态实现 UI 时补上并全部加动画；Q7 命名无所谓）；生产 UI 自 2026-12-31 起可先在 q1-ui / q1-app / desktop / android 落地 P0（P1/P2 仍按审批 gate 先出效果图）**；介绍网页不改（仍 v0.1 星空 UI）。** 反代私有 App 的界面设计稿已于 2026-12-21 审核并按审批结果实现（详见私有仓库记录）。详见 [07-brand-and-release.md](docs/standards/07-brand-and-release.md)。
12. **品牌与声明**：项目名“派蒙的冒险笔记”、发布者“提瓦特闪光”、项目本体 MIT；**“与原神、米哈游及其关联公司无关”的声明必须保留在项目主页、README、规范与发布物中**；不得使用官方素材，不得冒充官方。
13. **反代不进主仓库**：反代模块及其代码、契约、上游调研、适配、验证资料、实现细节与素材不得提交到本仓库；本仓库只保留抽象的“可插拔 AI 接口”说明。
14. **私人素材边界**：反代私有 App 使用的表情等素材仅限私人自用，不对外分发；主仓库、公开网页与公开构建继续不使用任何官方素材，也不得带入反代私有仓库的素材。
15. **发布渠道**：默认只通过 GitHub 发布完整源码与构建，不上应用商城；网页通过 GitHub Pages 发布。发布前必须通过隐私/敏感信息扫描。
16. **来源与版权边界**：可下载任意来源资料但内容须证明正确；来源分 A/B/C 级，A 级权威来源审核更严格；不主动抓取来源不明的小站、内容农场。用户上传/搜集的未授权扫描件仅个人本地/个人库使用；公开仓库、公开网页、公开构建只保留摘要、链接与自建内容。
17. **视觉风格统一**：介绍网页 v0.1 的星空 UI 不改；程序 UI（Android、Windows 控制中心等）沿用同一套星空风格（深蓝星空、星图/星座连线、冒险手账/羽毛笔/星尘，原创素材）；各端保留布局/交互差异，统一设计 token、组件样式基调与文案规范，不做页面同构；具体界面仍须按 UI 审批 gate 先出效果图。
18. **AI 接口与出网**：不预置任何 AI provider/密钥/默认云端地址；用户可在客户端本地配置 OpenAI 兼容 API，未连接服务端或无账号也可调用问派蒙与本地 AI；已连接可选本地或所连服务端 AI 配置；首次/切换云端接口时提示出网，只发必要上下文；离线/不可达时降级。
19. **主库推送权**：只有官方服务端（项目维护者实例）可推送 GitHub 主库；自建服务端功能完整但不能推送主库，管理员也不能开启；自建服务端可导出内容分享包、导入他人分享包并在本实例内修改，修改只在本实例生效；分享包无官方签名，不冒充主库。
20. **AI 修改上传**：AI 修改默认只存本地；只提供用户手动发起的批量上传到所连服务端个人库，不提供自动上传功能/自动上传开关/后台自动上传；上传仅进个人库，可手动撤回，不自动进总库或主库。
21. **服务端 AI 配置与提示词**：仅实例管理员可改服务端 AI 配置；API Key 加密/环境变量引用、只显示掩码、不回显、不下发客户端、不写日志；配置导出不含密钥；提示词模板版本化（草稿/发布/回滚/测试），发布版本不可改；用户输入、检索内容、记忆内容作为数据分区，不拼进系统指令，防提示注入。
22. **AI 记忆**：默认内置 `MemoryStore`（SQLite + FTS5，预留向量）；写入默认需用户确认，可编辑/删除/清空/导出，删除同步索引；按账号隔离，管理员默认不读他人原文；核心安装不包含 Mem0/LangMem；`memory-mem0`/`memory-langmem` 仅 optional extras 轻量用法（Mem0 库模式嵌入式 Qdrant 单进程、关闭遥测；LangMem 仅 functional primitives 离线评估，不启用 LangGraph 存储/运行时）；记忆大后端（Mem0 server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等）列入 V4 远期规划，不默认引入。
23. **项目级 AI 基线**：`AIBaselinePackage` 随软件/主库版本发布，客户端/服务端加载只读；无账号客户端也可用内置基线 + 本地 API；层级：安全红线/项目级基线 → 实例管理员覆盖（白名单项）→ 用户个人偏好/个人记忆；安全红线不可覆盖，项目级种子记忆只读；教学原则属于可编辑项，后期通过新基线版本修改并评测/回滚，不得写死一阶段范围；上线前评测门禁。
24. **状态同步与交接**：新对话/上下文压缩后先读 `STATUS.md`、`START-HERE.md` 与当前任务卡，再跑 `tools/check_env.py`；进度只认 STATUS + 任务卡 + `git log`，不凭旧对话记忆。每完成一张任务卡或每轮结束，更新任务卡状态与 `STATUS.md` 交接日志（完成摘要/产出/验证/未决问题/下一步/环境变化）；子 Agent 不直接改 `STATUS.md`，由 Lead 汇总；未更新 STATUS 不得结束一轮工作。详见 [规范 06](docs/standards/06-session-startup-and-handoff.md)。
25. **先功能后修复、先完成再发布**（2027-01-01 用户指示，长期有效）：每轮先把计划内功能做完（含未接的写接口、概念扩展转正、服务端后置），再统一自检自修（双端中文输入、手机系统返回、全屏/多分辨率、演示数据、界面文案、桌面签名、真机/运行态走查）；不要功能未齐就发预览版。发布前必须有统一回归证据（全量测试 + 真实数据联调 + 运行态/真机走查 + 产物校验）。面向用户的界面与演示数据**不得出现设计稿/概念稿/验收标注字眼**（「概念扩展」「（演示）」「占位」「待接」「效果图」「审核通过」「（虚构）」「自编示例」「仅用于版式演示」等）；界面只写自然的产品文案。Windows 桌面端 exe 发布前必须做 Authenticode 签名（自签名预览证书私钥只在本机证书存储，不入库；公钥 `.cer` 可入库；`tools/release/sign_windows.ps1`，`build_preview.py` 默认调用）。

## 5. 多 Agent 协作协议（摘要）

- 角色：**Lead**（拆分、契约、整合、最终验收）；**Researcher**（调研与对比）；**Implementer**（实现）；**Verifier**（独立测试与验收）；**Archivist**（资料归档，按需）。
- 每个子任务必须有任务卡（`docs/plans/`），写明：目标、输入、允许写的路径、产出、验收标准。
- 子 Agent 开工前必须读本文件、`STATUS.md`、`START-HERE.md`、规范索引、任务卡；完成后按“交接格式”返回：完成摘要 / 产出文件 / 验证命令与结果 / 未决问题与风险 / 建议；由 Lead 汇总进 STATUS。
- 详细规范见 [05-multi-agent-collaboration.md](docs/standards/05-multi-agent-collaboration.md)。

## 6. 常用命令

```powershell
Set-Location D:\deepseekproject\Q1
python --version                          # 3.12
python tools/check_links.py               # Markdown 相对链接检查
.\.venv\Scripts\python.exe tools/check_env.py   # 开工环境自检（只读、不联网）
.\.venv\Scripts\python.exe -m pytest server/tests -q   # 服务端全量离线测试（2026-12-30 S2 技术准备后 3115 passed，约 6 分钟）
.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests
.\.venv\Scripts\python.exe -m ruff format --check server/app server/tests
.\.venv\Scripts\python.exe .cache/md_check.py   # 本地 Markdown 表格/代码围栏检查（脚本仅本地）
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000   # 启动服务端
# 用户资料（仅本地、只读；新资料默认放这里，不入库）
Get-ChildItem -LiteralPath 'D:\归档\资料'
# 课标研究脚本（原始课标仅本地，不入库）
python tools/research/kebiao/query_kebiao.py math
```

## 7. 文档索引

- 规范总览：[docs/standards/README.md](docs/standards/README.md)；**内容处理标准格式（q1-content-v1，2026-12-30 制定）：[docs/standards/08-content-processing-format.md](docs/standards/08-content-processing-format.md)**
- 新会话开工与交接规范：[docs/standards/06-session-startup-and-handoff.md](docs/standards/06-session-startup-and-handoff.md)
- 进度台账（唯一进度事实来源）：[docs/plans/STATUS.md](docs/plans/STATUS.md)
- 新对话开工入口：[docs/plans/START-HERE.md](docs/plans/START-HERE.md)（2026-12-30 指向 S2 第一、二章任务卡、规范 08 与已审核通过的 UI 总体方案）
- 需求：[docs/product/requirements-v1.5.md](docs/product/requirements-v1.5.md)（当前基线）；历史 [v1.4](docs/product/requirements-v1.4.md)、[v1.3](docs/product/requirements-v1.3.md)、[v1.2](docs/product/requirements-v1.2.md)、[v1.1](docs/product/requirements-v1.1.md)
- 产品设计：[docs/product/design-proposal-v0.5.md](docs/product/design-proposal-v0.5.md)（V3 规划 + AI 配置/记忆；v0.1～v0.4 已被取代）
- 路线图：[docs/product/roadmap-v1.4.md](docs/product/roadmap-v1.4.md)（v1.1～v1.3 已被取代）
- 课标研究：[docs/product/research-kebiao-53-v1.1.md](docs/product/research-kebiao-53-v1.1.md)
- 架构：[docs/architecture/overview.md](docs/architecture/overview.md)（v0.6）
- 技术路线图：[docs/architecture/tech-roadmap-v1.2.md](docs/architecture/tech-roadmap-v1.2.md)
- V3 契约草案：[shared/contracts-v3.md](shared/contracts-v3.md)
- AI 契约草案：[shared/contracts-ai-v3.md](shared/contracts-ai-v3.md)
- 契约说明（12 个 JSON Schema + OpenAPI 骨架、枚举补充）：[shared/README.md](shared/README.md)
- 架构决策：[docs/adr/](docs/adr/)（ADR-0001～0009）
- AI 配置/记忆补充计划：[docs/plans/PLAN-20261224-AI配置与记忆规划补充.md](docs/plans/PLAN-20261224-AI配置与记忆规划补充.md)
- 开工计划：[docs/plans/PLAN-20261225-正式开工.md](docs/plans/PLAN-20261225-正式开工.md)（S1 三周已完成）
- 第一周任务卡（D1～D7，已完成留档）：[TASK-S1-D1.md](docs/plans/TASK-S1-D1.md)、[TASK-S1-D2.md](docs/plans/TASK-S1-D2.md)、[TASK-S1-D3.md](docs/plans/TASK-S1-D3.md)、[TASK-S1-D4.md](docs/plans/TASK-S1-D4.md)、[TASK-S1-D5.md](docs/plans/TASK-S1-D5.md)、[TASK-S1-D6.md](docs/plans/TASK-S1-D6.md)、[TASK-S1-D7.md](docs/plans/TASK-S1-D7.md)
- 第一周周报与问题清单：[docs/plans/WEEK1-REPORT-20261231.md](docs/plans/WEEK1-REPORT-20261231.md)
- 第二周任务卡（W2-01，已完成）：[docs/plans/TASK-S1-W2-01.md](docs/plans/TASK-S1-W2-01.md)
- 第二周周报与问题清单：[docs/plans/WEEK2-REPORT.md](docs/plans/WEEK2-REPORT.md)
- 第三周任务卡（W3-01，已完成）：[docs/plans/TASK-S1-W3-01.md](docs/plans/TASK-S1-W3-01.md)
- S1 验收报告：[docs/plans/S1-ACCEPTANCE-REPORT.md](docs/plans/S1-ACCEPTANCE-REPORT.md)；S2 准备清单：[docs/plans/S2-PREP.md](docs/plans/S2-PREP.md)；**S2 任务卡（物理选必一第一、二章，2026-12-30 建卡并开工；2026-12-31 全部 done，见 S2 验收报告）：[docs/plans/TASK-S2-01.md](docs/plans/TASK-S2-01.md)**
- **S3 任务卡（2026-12-31 建卡并开工 → 2027-01-01 收口 done；客户端改 Rust 自研；P0 效果图已获批；服务端 S3-A/S3-D 闭环 + 后置收口（新题型可见性/五列表 total/备份 33 表/受控 AI 执行与用量；OpenAPI 107 paths / 156 ops / 141 个 422 / 20 tags）；双端 P0 生产 UI 并接真实 API（q1-app 49、desktop 105、q1-core 75、q1-ui 23、android 2 → cargo 254 passed）；全量 pytest 3347 passed；自建演示数据包；P1/P2 效果图 `docs/design/ui-p12/`（19 页 30 图，review 待用户审批，未写生产 UI）；v0.1 预览候选 `dist/` 已产出（APK 14,078,780 B、Windows zip 25,116,355 B、SHA256SUMS、RELEASE-NOTES；先审后发未发布）；S3-V 独立复核 + S3-F 验收报告 `docs/plans/S3-ACCEPTANCE-REPORT.md`；余下：P1/P2 生产 UI（待审批）、真实 OCR、打印机硬件、服务端若干后置；本轮未 commit/push）：[docs/plans/TASK-S3-01.md](docs/plans/TASK-S3-01.md)**（S3-A 服务端补齐 + AI 配置/记忆/基线基础 + 打印任务/模板基础；S3-B Android App（Rust + egui/eframe + OpenGL ES/NativeActivity，无 Java/Kotlin/Gradle，无 Web 前端）；S3-C Windows 控制中心（Rust + egui/eframe 原生 exe，无 Tauri/WebView2/Vue/TS/pywebview）；S3-D 功能闭环与打印/小功能；S3-F 验收 + 双端 v0.1 预览版（V1 预览）候选（先审后发）；S3 排期 2026-12-31～2027-01-27，V1 预览 2027-01-28～02-03）
- **下一步计划与双端 v0.1 预览版规划（2026-12-31，confirmed）：[docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md](docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md)**（用户拍板：S3 提前启动；V1 预览先审后发；演示数据本地自建；OCR 素材开工后发；其余按推荐方案）
- UI 概念稿总览（5 版，历史参考）：[docs/design/ui-concepts/README.md](docs/design/ui-concepts/README.md)；**UI 总体方案（综合 A/B/C/D/E，2026-12-30 23:26 经用户审核通过）：[docs/design/ui-overall/README.md](docs/design/ui-overall/README.md)**
- 导入模板说明：[shared/import-templates/README.md](shared/import-templates/README.md)；**内容补全包模板 q1-content-v1（S2）：[shared/import-templates/content-pack-v1/README.md](shared/import-templates/content-pack-v1/README.md)**；教学路径样板：[shared/samples/teaching-paths/](shared/samples/teaching-paths/physics-senior.json)
- 服务端模块说明：[server/README.md](server/README.md)（目录布局、环境变量、已实现 API 清单、迁移与测试命令）
- 开工前文档规范与交接准备计划：[docs/plans/PLAN-20261224-开工前文档规范与交接准备.md](docs/plans/PLAN-20261224-开工前文档规范与交接准备.md)
- 来源锚点：[docs/research/authoritative-sources-v0.1.md](docs/research/authoritative-sources-v0.1.md)
- 用户资料根目录（仓库外、仅本地、只读、不入库）：`D:\归档\资料`（约定见 [规范 01](docs/standards/01-directory-and-naming.md) 第 6 节；现状见 [STATUS](docs/plans/STATUS.md)）
- 品牌与发布规范：[docs/standards/07-brand-and-release.md](docs/standards/07-brand-and-release.md)
- 介绍网页：[website/](website/README.md)（根目录 `index.html` 为 Pages 入口）
- 发布计划：[docs/plans/PLAN-20261221-公开发布.md](docs/plans/PLAN-20261221-公开发布.md)
- 变更日志：[CHANGELOG.md](CHANGELOG.md)
