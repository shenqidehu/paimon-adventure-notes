<img src="assets/icons/cel-shading-curious/icon-128.png" width="88" alt="派蒙的冒险笔记 图标">

# 派蒙的冒险笔记

**Paimon's Adventure Notes** · 发布者：**提瓦特闪光** · 开源许可：[MIT](LICENSE)

把每一道错题，变成冒险笔记里的星图。

> **声明**：本项目为个人非商业开源项目，**与原神、米哈游及其关联公司无关**。“派蒙”等名称仅用于同人风格的项目命名；本项目不使用官方图片、Logo、角色立绘、音乐或其他官方素材，也不冒充官方。

- 项目主页（GitHub Pages）：https://shenqidehu.github.io/paimon-adventure-notes/
- 源码仓库：https://github.com/shenqidehu/paimon-adventure-notes
- 发布方式：**默认只在 GitHub 发布完整源码与构建，不上任何应用商城**（除非另有说明）。

## 当前状态（2026-12-29 S1 三周收口）

- **V3 规划定稿 + AI 配置/记忆补充（2026-12-24 两轮）**：[本体设计方案 v0.5](docs/product/design-proposal-v0.5.md)；需求基线 [requirements-v1.5.md](docs/product/requirements-v1.5.md)、路线图 [roadmap-v1.4.md](docs/product/roadmap-v1.4.md)、架构总览 [overview.md](docs/architecture/overview.md) v0.6、技术路线图 [tech-roadmap-v1.2.md](docs/architecture/tech-roadmap-v1.2.md)、[V3 契约草案](shared/contracts-v3.md)、[AI 契约草案](shared/contracts-ai-v3.md)、[ADR-0001～0009](docs/adr/)。**2026-12-25 正式开工**；S1 第一周（2026-12-25～2026-12-31）D1～D7 已完成并推送 `origin main`（`0a5b030`、`dd1580e`），第二周（计划窗口 2027-01-01～01-07，2026-12-27～28 提前完成）已完成并推送 `origin main`（`0854808`，含网页 v0.4 文案同步与第二章 107 题导入记录）；**S1 第三周（2026-12-29 提前完成，任务卡 [TASK-S1-W3-01.md](docs/plans/TASK-S1-W3-01.md)）已完成并推送 `origin main`（`689f44a`，记录 `da3b8a2`）**：备份/恢复工具与真实库只读演练、静态 OpenAPI 41 paths / 59 operations + 统一 422 `ErrorResponse`、`manifest.schema.json` 纳入契约测试、P1 评测骨架、S1 验收报告与 S2 准备清单；全量 **2894 passed**；**UI 概念稿 5 版（minimax-m4 子代理，`docs/design/ui-concepts/`）保留为历史参考；UI 总体方案（`docs/design/ui-overall/`）已于 2026-12-30 23:26 经用户审核通过**；**S2 已完成并推送 `origin main`（`3ad33ca`，2026-12-31）：技术准备（2026-12-30）——`tools/content_pack/` 校验/导入器（202 测试）、rubrics/question-types 4 个读接口（18 测试；静态 OpenAPI 45 paths / 63 operations / 111 schemas / 59 个 422）、备份 counts 扩展、`test_s2_acceptance.py` 1 条自建示例全链路；全量 3115 passed；S2-C 文件处理已完成（2026-12-31，S2 全部完成，见 [S2 验收报告](docs/plans/S2-ACCEPTANCE-REPORT.md)）**；S1 首日/首周/三周计划见 [PLAN-20261225-正式开工.md](docs/plans/PLAN-20261225-正式开工.md)，第一周周报见 [WEEK1-REPORT-20261231.md](docs/plans/WEEK1-REPORT-20261231.md)，第二周周报见 [WEEK2-REPORT.md](docs/plans/WEEK2-REPORT.md)，S1 验收报告见 [S1-ACCEPTANCE-REPORT.md](docs/plans/S1-ACCEPTANCE-REPORT.md)，S2 准备清单见 [S2-PREP.md](docs/plans/S2-PREP.md)。
- **开工准备（2026-12-24 完成）**：新对话从 [START-HERE.md](docs/plans/START-HERE.md) 开始，进度只看 [STATUS.md](docs/plans/STATUS.md)；新增 [规范 06 新会话开工与交接](docs/standards/06-session-startup-and-handoff.md)、首日五张自包含任务卡 [TASK-S1-D1.md](docs/plans/TASK-S1-D1.md)；`tools/check_env.py` 可只读自检；本地 `.venv/`（不入库）已装 fastapi/uvicorn/pydantic/pytest/httpx/jsonschema/ruff，版本见 STATUS“环境事实”。网页未改。
- **文档修订（2026-12-24 第四轮）**：清理现行文档的过时版本引用与历史文档状态，统一两份契约的 `AIProviderConfig` 定义与错误码，修正 Markdown 表格、模块 README 旧技术栈与旧链接，补运行期 SQLite 忽略规则；记录见 [PLAN-20261224-文档修订与错误检查.md](docs/plans/PLAN-20261224-文档修订与错误检查.md)。已提交 `473b201` 并推送 `origin main`；网页 HTML 未改。
- **设计结论**：知识库 + 题库双底座；三大板块 **知识星图**（知识梳理）、**万卷库**（题型总结）、**卷轴工坊**（做题中心）；题型卡；选题单；**回响**（个人错题与待巩固题 + 四阶重做）；**我的行囊**（成就）；**新题型**；**批阅台**（高考标准批改）；**问派蒙**（核心 AI Agent，随时解释文本、增补知识、讲解、改写、改个人笔记）；**出处簿/出处签**、**把关台**；小功能 **启程手册、留声机、冒险沙漏、热身小练、星卡、派蒙的每日一问、绘图板、冒险日程、冒险小队**。
- **V3 规划要点**：只有一种 **电脑服务端**（Windows 主机，功能完整，用户可自建），客户端数据直通所连接的服务端；**只有官方服务端可推送 GitHub 主库**，自建服务端不能推送主库但可导出/导入数据库分享包并在本实例内修改、审核、发布。主库数据库以**版本化数据包随版本更新分发**（官方签名、校验、失败回滚）。客户端**可无账号本地运行**，本地账户可绑定并合并到所连服务端账号；**AI 修改只存本地，只提供手动批量上传，不提供自动上传**。**问派蒙**是核心 AI Agent，可在使用中随时调用；**未连接服务端的客户端也可配置自己的 API（OpenAI 兼容）直接调用**。客户端 **Agent（设备代理）**负责配对、心跳、能力上报、任务执行与回执、管理后台可吊销；电脑服务端提供打印机控制，客户端提供打印机基础设置。双端 UI 保留各自差异，整体星空风格一致。
- **一阶段样板（2026-12-29 改为本地物理选必一文件；2026-12-30 用户再缩 S2 样板为第一、二章）**：物理人教版 2019 选择性必修第一册**第一、二章**（第一章动量守恒定律 157 题 + 第二章机械振动 107 题 = 本地已有 264 题；S2 只补 rubric/题型卡/新题型/前置关系与教学路径）。**第三、四章（机械波、光）、疑难破、增分测评卷移出 S2**，本地文件保留只读，以后另立任务；数学人教 A 版必修二平面向量移出一阶段样板（需求/设计基线正文为 2026-12-24 历史版本，范围以 roadmap v1.4 为准）。学校教学直接跳过必修三，教学路径可配置。S2 任务卡 [TASK-S2-01.md](docs/plans/TASK-S2-01.md)，处理标准格式 [规范 08](docs/standards/08-content-processing-format.md)，内容补全包模板 [content-pack-v1](shared/import-templates/content-pack-v1/README.md)。
- **小功能优先级**：一阶段先做热身小练（随机基础题）、星卡、冒险沙漏；启程手册随打印模板一阶段做；每日一问、绘图板、冒险日程、冒险小队放后期；留声机英语阶段。
- **来源策略**：可下载任意来源资料但内容须证明正确；A/B/C 分级审核（A 级权威来源更严格）；用户上传或搜集的未授权扫描件可用，但仅个人本地/个人库，不入公开仓库、公开网页、公开构建，不对外分发。
- **项目规范**：`AGENTS.md` + `docs/standards/`（目录与命名、文档与版本、工程、安全与隐私、多 Agent 协作、新会话开工与交接、品牌与发布、**08 内容处理标准格式 q1-content-v1**）。
- **反代模块不在本仓库**：反代模块已独立为私有仓库（私人自用，不对外公开），并完成独立 Android App（用户 2026-12-22 反馈真机验证成功）；其代码、契约、上游调研、验证资料、实现细节与素材均不在本仓库，不随本体发布。本仓库只保留抽象的“可插拔 AI 接口”设计。
- **实际进度（2026-12-31：S1 三周收口 + S2 完成并推送 `3ad33ca`）**：S1 第一周（2026-12-25～2026-12-31）D1～D7 全部 done，已推送 `origin main`：`0a5b030`（`feat(server): S1 第一周开工——服务端骨架、契约、数据库迁移与五组业务 API`）、`dd1580e`（`docs: 记录 S1 第一周推送结果`）。`server/` 已实现（包 `paimon-notes-server 0.1.0`，源码包 `app`，editable 安装进 `.venv`）：FastAPI 应用工厂 `create_app()`、`GET /api/v1/health`、`GET /api/v1/capabilities`（默认 `self_hosted`/`upstream_publish=false`/`features=[]`）、统一错误格式；SQLite WAL 连接与迁移工具（`connect`/`apply_migrations`/`rollback_last`），迁移 `0001_init`/`0002_business_core`（业务 10 表 + 22 索引）/`0003_ai_skeleton`（AI 8 表 + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引），共 25 张表（含影子表）；12 个 JSON Schema（基础 7 + AI 5，JSON Schema 2020-12，AI Schema 无明文 `api_key` 属性）与 `shared/openapi/q1-server-v1.yaml`（OpenAPI 3.1.0 骨架，仅 health/capabilities；业务路由未补静态 yaml，FastAPI 自动 `/openapi.json` 已含 35 个 HTTP 操作）；35 个 HTTP 操作：health/capabilities 2、出处簿 `/sources*` 6、知识库 `/knowledge-nodes*` 5 + `/knowledge-edges*` 5、题库 `/questions*` 5、把关台 `/reviews/*` 7、任务队列 `/jobs*` 5 + `app/worker.py`（asyncio `JobWorker`）。全量 `pytest server/tests -q` → `2533 passed`（第一周收口）。**第二周（W2-01，任务卡 [TASK-S1-W2-01.md](docs/plans/TASK-S1-W2-01.md)）新增**：迁移 `0004_week2_pipeline`（6 表：`assets`、`figures`、`ingest_batches`、`ingest_pages`、`ingest_items`、`teaching_paths`，共 31 表）；24 个 HTTP 操作（账户/会话 `/auth/*` 4、录入管线与资产 14、教学路径配置 6；合计 59）；`app/storage.py` 内容寻址存储、`app/ingest/`（MockRecognizer、handlers）、把关台写路由改 Bearer 会话、三实体 PATCH 收紧 `status`；全量 `pytest server/tests -q` → **2813 passed**（约 4.5～6 分钟）；`ruff check` / `ruff format --check`（62 files + tools/import_template 3 files）通过。真实样板（`corpus/entities/questions.jsonl`：第一章 157 题 + 第二章新增 107 题 = **264 题** + 5 张题目图像 + 645 出处 / 141 节点 / 139 边 / 264 审计）已导入本地个人库 `server/data/q1.db` 与 `server/data/files`（仅本地、gitignore、不入库；第一章 2026-12-28 00:16、第二章 00:50 左右导入，`--rehash` 重算 264 题 content_hash）；`corpus/`、`tools/data_prep/` 仍仅本地。**第三周（W3-01，2026-12-29 提前完成）新增**：`server/app/backup.py` + `tools/backup_restore.py`（`q1-backup-v1` 备份/校验/恢复/演练；真实库只读演练通过，恢复库 264/141/139/645/264/5/5 + 5 blob 哈希一致）；静态 `shared/openapi/q1-server-v1.yaml` 41 paths / 59 operations / 102 schemas + 1 response（NotFound） + 统一 422 `ErrorResponse`（`tools/gen_openapi.py --check` 幂等）；`manifest.schema.json` 纳入契约测试；`shared/contracts-v3.md` 顶部实现状态注记；`shared/samples/eval-p1/` + `tools/eval_p1.py`（P1 评测骨架 3 case/5 题，mock 满分 / imperfect 下降）；`S1-ACCEPTANCE-REPORT.md`、`S2-PREP.md`；全量 `pytest server/tests -q` → **2894 passed**（约 5～6 分钟）；`ruff check`/`format --check` 通过（server/app + server/tests 67 files；tools 6 files 以 `--config server/pyproject.toml`）；第三周改动已按用户 2026-12-29 要求提交推送 `origin main`（`689f44a`，记录 `da3b8a2`）；**UI 概念稿 5 版（`docs/design/ui-concepts/`：A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对，每版 concept.md + prototype.html + preview.png；minimax-m4 子代理产出，概念稿待用户审批）**。**S2 技术准备（2026-12-30）**：`tools/content_pack/` 校验/导入器（202 测试）、rubrics/question-types 4 个读接口（18 测试）、备份 counts 扩展、`test_s2_acceptance.py` 1 条自建示例全链路；静态 OpenAPI 45 paths / 63 operations / 111 schemas + 1 response + 59 个 422；全量 **3115 passed**；S2-C 文件处理已完成（2026-12-31，S2 全部完成，见 [S2 验收报告](docs/plans/S2-ACCEPTANCE-REPORT.md)）。详细见 [WEEK1-REPORT-20261231.md](docs/plans/WEEK1-REPORT-20261231.md)、[WEEK2-REPORT.md](docs/plans/WEEK2-REPORT.md)、[S1-ACCEPTANCE-REPORT.md](docs/plans/S1-ACCEPTANCE-REPORT.md)、[S2-PREP.md](docs/plans/S2-PREP.md) 与 [STATUS.md](docs/plans/STATUS.md)。
- **下一步（S2 已完成并推送 `3ad33ca`；S3 已开工（2026-12-31 用户“S3开工，开多agent”；任务卡 [TASK-S3-01.md](docs/plans/TASK-S3-01.md) doing；开工日 8 个 Agent 交回；**P0 效果图 2026-12-31 获批；2027-01-01 S3 收口（done）：服务端 S3-A/S3-D 闭环 + 后置收口（新题型可见性/五列表 total/备份 33 表/受控 AI 执行与用量；OpenAPI 107 paths / 156 ops / 20 tags）、双端 P0 生产 UI 接真实 API（手机 M-04～M-09 本地 AI/批阅/练习/沙漏；桌面 D-01/D-04～D-08 真实接线含上传识别、校对 PATCH、把关台、批阅台）、自建演示数据包（16 题/13 节点/11 rubric/4 题型卡/3 新题型）、P1/P2 效果图 `docs/design/ui-p12/`（19 页 30 图，review 待用户审批，未写生产 UI）、v0.1 预览候选 `dist/`（APK 14,078,780 B + Windows 便携 zip 25,116,355 B + SHA-256 + RELEASE-NOTES，先审后发未发布）、S3-V 独立复核、验收报告 `docs/plans/S3-ACCEPTANCE-REPORT.md`；全量 pytest 3347 passed、cargo workspace 254 passed；应用图标（主图标 cel-shading-curious）已接入；2027-01-01 晚：用户批准 P1/P2 效果图并指示发布 v0.1 → **P1/P2 全部落地（手机 M-10～M-18、电脑 D-09～D-18）、PC 多分辨率 + 本地数据自动接入修复、v0.1 预览版（tag `v0.1.0-preview`）已发布推送**（APK 14,598,972 B、Windows 便携 zip 25,680,971 B、SHA-256 见 `dist/SHA256SUMS-0.1.0-preview.20270101.txt`；[RELEASE-NOTES](docs/releases/RELEASE-NOTES-v0.1-preview.md) 与 [V0.1-RELEASE-REPORT](docs/plans/V0.1-RELEASE-REPORT.md)）；余下：真实 OCR、打印机硬件、P1/P2 未接写接口与概念扩展（RELEASE-NOTES §5.9）、服务端若干后置**；详见 [STATUS](docs/plans/STATUS.md)）；V1 预览先审后发；下一步计划见 [PLAN-20261231-下一步与双端v0.1预览版.md](docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md)（confirmed））**：S1 三周已收口（[S1 验收报告](docs/plans/S1-ACCEPTANCE-REPORT.md)）。S2 技术准备已完成（2026-12-30）：S2-A `tools/content_pack/` 校验/导入器（202 测试）、S2-B rubrics/question-types 4 个读接口 + OpenAPI（18 测试）、备份 counts 扩展、`test_s2_acceptance.py` 1 条自建示例全链路；全量 3115 passed。S2-C 文件处理已完成（2026-12-31，S2 全部完成，见 [S2 验收报告](docs/plans/S2-ACCEPTANCE-REPORT.md)）。S2 按 [TASK-S2-01.md](docs/plans/TASK-S2-01.md)、[S2-PREP.md](docs/plans/S2-PREP.md) 与 [规范 08](docs/standards/08-content-processing-format.md)（**2026-12-30 用户再缩样板为物理选必一第一、二章，264 题；第三、四章、疑难破、增分测评卷移出 S2；数学平面向量已移出一阶段样板**）：S2a（2027-01-14～01-27）内容补全包校验器/导入器（`tools/content_pack/`）+ rubric/题型卡读接口 + OpenAPI；第一章 rubric 43 题（全部 solution 32 + experiment 11）、第二章 rubric 24 题（全部 solution 16 + experiment 8）+ ≥6 道 choice/fill_blank 简版；第一章题型卡 5–8 张；审核发布首批。S2b（2027-01-28～02-17）第二章 rubric 补齐至 ≥30（合计 ≥73 approved）；题型卡每章 5–10 张；新题型 5–8 个；必修一/必修二前置锚点节点 + `prerequisite` 边（每章 knowledge_point 覆盖 ≥80%，不挂必修三）；物理教学路径配置 apply；全链路演练、备份/恢复、`S2-ACCEPTANCE-REPORT.md`。验收：全部 solution+experiment 67 题 rubric 全覆盖；必做实验“验证动量守恒定律”“用单摆测量重力加速度”全覆盖；264 题仍 approved、`content_hash` 不变；校验器 0 errors；独立抽检通过。账号分工（member 录入 / admin ≥2 审核，自审禁止）与每批导入前后备份；真实 P1 评测素材（3–5 页真实试卷 + 手写/公式/擦除对照，脱敏）待用户提供，不属 S2。**UI：概念稿 5 版已出；用户 2026-12-29 决定综合方向**（A 为总体 UI 与问派蒙、手机端笔记、知识星图；B 为电脑端笔记页但不要仿书页特效；C 采用手机端批改设计并与 E 综合完成电脑端数据处理与管理（数据上传、批改、控制中心）；D 作为刷题模式与计时器 UI）；总体方案由 minimax-m4 子代理产出（[docs/design/ui-overall/README.md](docs/design/ui-overall/README.md)），**2026-12-30 23:26 经用户审核通过**（README、screens.md、handoff.md、index.html、design-system.css、prototype-mobile/desktop.html、preview-overall/mobile/desktop.png）；5 版概念稿见 [docs/design/ui-concepts/README.md](docs/design/ui-concepts/README.md)（历史参考）；生产界面按批准方案与规范 07 逐批出效果图审批后实现，不改网页（网页 v0.4 已上线）。之后 S3 基础 AI 配置/记忆/基线加载、V3.1～V3.4；打印机硬件 **2027-01-25 后**开工。遗留加固（认证覆盖统一、仓储层移除 `status` 白名单、真实识别器接入评估、`assets/{id}/content` 的 OpenAPI 200 补 `response_class`、懒迁移并发等）见 S1 验收报告第 9 节与各任务卡。
- **介绍网页**：v0.1 已审批并发布；v0.2 文案已同步（commit `8d35976`）；v0.3 文案于 2026-12-24 经用户审核通过并推送（commit `e34befd`，**星空 UI 设计沿用 v0.1，不改 CSS/SVG/布局/风格**），新增 V3 规划、问派蒙核心 AI Agent、本地 API、无账号本地、数据包更新、自建服务端导出导入与 2026-12-25 开工信息；预览图 `website/preview/desktop-v0.3.png`、`mobile-v0.3.png`；GitHub Pages 线上已验证包含 v0.3 文案。**v0.4 文案同步（2026-12-28，用户指示“更新网页（不大改UI，无需审核）”）**：只改路线图引导句、S1 里程碑文字与页脚/徽章版本号，同步 S1 第二周收口与两章 264 题入本地个人库摘要；星空 UI/CSS/SVG/布局沿用 v0.1，未重拍效果图；`website/index.html` 与根 `index.html` 同步（SHA-256 `B184C650…63D884`）。
- **视觉风格**：程序 UI（Android、Windows 控制中心等）沿用介绍网页的星空风格；各端保留布局/交互差异，统一设计 token、组件样式基调与文案规范；知识树与星图合并为知识星图的树视图/星图视图。
- **变更记录**：[CHANGELOG.md](CHANGELOG.md)；V3 规划定稿见 [PLAN-20261224-V3规划定稿与文档同步.md](docs/plans/PLAN-20261224-V3规划定稿与文档同步.md)，AI 配置/记忆补充见 [PLAN-20261224-AI配置与记忆规划补充.md](docs/plans/PLAN-20261224-AI配置与记忆规划补充.md)。

## 产品要点

- **双数据底座**：知识库（课标主干 + 教材章节 + 教辅考点 + 知识点关系 + 教学路径）与题库（真题、教材教辅题、用户上传、网络审核、AI 生成审核、自建）；每条内容带出处签（来源等级 A/B/C、精确定位、审核与核验记录）。
- **知识星图（知识梳理）**：思维导图（课标/教材/题型/思考方式视图）、知识总结卡、知识清单/小抄、个人批注；星点随掌握度点亮。
- **万卷库（题型总结）**：题型卡按知识点与思考方式两种索引，讲清同类题相似点、做题流程、易错与规范、典型例题与变式；AI 归纳初稿，人工审核，版本化。
- **卷轴工坊（做题中心）**：选题单（任意板块加入，统一组卷）与分类成套（回响/新题型/知识点/题型卡）；空白卷、答案卷、解析卷；A4 PDF/系统打印/折叠小册/58mm 热敏/自制便携打印机（硬件 2027-01-25 后开工）。
- **回响（四阶重做）**：原题空白版 → 改题（A 档换数据、B 档换条件、C 档换情境/结构）→ 同类型题 → 同方法难题（上限清华、北大强基计划参考难度并标注）；一次生成多阶段供用户勾选；不限于错题。
- **新题型**：紧跟高考的新题型、重点题型、典题例题，不局限于错题。
- **批阅台**：手写答卷为主；按高考评分细则逐采分点批改，指出错误与不规范处；用户可复核修改；解析卡给出标准答案、分步解析、评分细则、一题多解与体现的知识点。
- **问派蒙（核心 AI Agent）**：随时呼出，划词/选中文本解释、增补知识（草稿确认后写入个人笔记/知识卡/星点批注/个人知识库）、带上下文提问、修改个人手账/总结、生成题与归纳知识体系；总库改动必须经把关台人工审核；无账号/未连接可用客户端本地 API 配置，已连接可选本地或服务端 AI 配置。
- **AI 接口与本地 API**：OpenAI 兼容；不预置任何 provider/密钥/默认云端地址；用户可在客户端“设置 → AI 接口”配置自己的 API（密钥存系统加密凭据，不写日志、不上传服务端）；未连接服务端或无账号也可用；云端出网前提示。
- **服务端 AI 配置中心（V3 增补）**：电脑服务端管理员后台“AI 配置”——接口与模型（多套 OpenAI 兼容 provider、密钥加密/掩码、测试连接）、任务路由与模型参数、提示词模板（版本/发布/回滚/测试/防注入）、记忆策略、检索与工具、用量与日志脱敏、配置版本/审计；仅管理员可改，密钥不回显、不下发客户端、不写日志。
- **项目级 AI 基线（上线前配置）**：`AIBaselinePackage` 随软件/主库版本发布——项目级提示词、种子记忆（角色/教学原则/课程范围/术语/示例/常见误区/输出偏好）、默认模型路由、工具与安全规则、上线评测用例；客户端/服务端启动加载只读，无账号客户端也可用内置基线 + 本地 API。层级：安全红线/项目级基线 → 实例管理员覆盖（白名单项）→ 用户个人偏好/个人记忆。教学原则属于可编辑项，后期通过新基线版本修改并评测/回滚。
- **AI 记忆（轻量分层）**：默认内置 `MemoryStore`（SQLite + FTS5，预留向量）；记忆默认需用户确认后写入，可编辑/删除/清空/导出，删除同步索引；按账号隔离，管理员默认不读他人原文。可选 extras 只取轻量用法：Mem0 OSS 库模式（嵌入式 Qdrant 单进程、SQLite 历史库、关闭遥测、OpenAI 兼容/Ollama）与 LangMem functional primitives（离线评估/提示词优化，不启用 LangGraph 存储/运行时）；核心不装重依赖；记忆大后端（Mem0 server/Postgres+pgvector、Graphiti/Neo4j、Letta、Memobase 等）列入 V4 远期规划。
- **客户端 Agent（设备代理）**：电脑/手机客户端上的后台代理，经用户授权配对后向所连电脑服务端上报能力/心跳、执行白名单任务（打印、题库同步、导入导出、拍照扫描上传、备份辅助、诊断）并回执；服务端后台可查看、解绑、吊销、轮换凭证；禁止远程桌面/任意命令/静默读文件。与问派蒙（AI 助手 Agent）是两类 Agent。
- **服务端与数据包（V3）**：单一电脑服务端形态（官方实例/自建实例）；官方主库数据包随 GitHub Release 版本发布并签名；电脑服务端定时检查更新、失败回滚；自建服务端可导出内容分享包/完整备份包、导入他人分享包并在本实例修改；AI 修改只手动批量上传到个人库，不自动上传；无账号本地档案可绑定合并到账号。
- **我的行囊**：成就收藏——已解决错题、已攻克题型、点亮星点、里程碑徽章；可取出复测。
- **小功能**：启程手册（预习小册）、热身小练（随机基础题）、星卡（抽认卡）、冒险沙漏（专注计时）、留声机（英语单词音频/听力，英语阶段）、每日一问、绘图板、冒险日程、冒险小队。
- **AI 接口**：本体通过 OpenAI 兼容接口调用独立 AI 网关/模型服务；不预置任何 provider/密钥；用户可在客户端配置本地/局域网/云端 API（未连接服务端也可用）；网关独立可部署与替换，不随本仓库发布。

## 目录结构

```text
Q1/
├── AGENTS.md / README.md / CHANGELOG.md / LICENSE（MIT）
├── index.html                  # GitHub Pages 入口（与 website/index.html 同步）
├── .gitignore / .editorconfig
├── docs/
│   ├── standards/              # 规范：目录命名、文档版本、工程、安全隐私、多 Agent、新会话开工与交接、品牌与发布、08 内容处理标准格式（q1-content-v1）
│   ├── product/                # 需求 v1.5（历史 v1.1-v1.4）、路线图 v1.4、设计方案 v0.5、课标研究摘要
│   ├── architecture/           # 架构总览 v0.6、技术路线图 v1.2
│   ├── adr/                    # ADR-0001～0009（V3 规划、AI 配置/记忆、项目级基线决策）
│   ├── plans/                  # 阶段计划、任务卡（TASK-S1-D1～D7、TASK-S1-W2-01、TASK-S1-W3-01、TASK-S2-01、TASK-S3-01）、周报（WEEK1-REPORT-20261231.md、WEEK2-REPORT.md）、S1-ACCEPTANCE-REPORT.md、S2-PREP.md、STATUS.md 进度台账、START-HERE.md 开工入口
│   ├── design/                 # UI 设计稿（ui-concepts/：minimax-m4 子代理产出的 A～E 五版概念稿，历史参考；ui-overall/：总体方案，2026-12-30 23:26 经用户审核通过；不含生产代码）
│   └── research/               # 公开调研与来源锚点；intake/ 与 sources/ 为旧本地资料目录（不入库）
├── website/                    # 介绍网页源码、README、preview/ 效果图
├── shared/                     # 本体跨模块契约（V3/AI 契约草案；12 个 JSON Schema + 静态 OpenAPI 59 操作 + 统一 422；import-templates/ 导入模板与自建示例 + content-pack-v1/ 内容补全包 q1-content-v1 模板与自建示例；samples/teaching-paths/ 样板；samples/eval-p1/ P1 评测黄金样例骨架）
├── server/                     # Windows 服务端（S1 三周 + S2 技术准备：FastAPI + SQLite WAL、63 个 HTTP 操作、备份/恢复（counts 11 表）、3115 passed）
├── android/ desktop/ firmware/ # android/、desktop/ 为 S3 提前启动待建工程（当前占位 README）；firmware/ 后续
├── tools/                      # check_links.py、check_env.py、import_template/ 校验与导入、backup_restore.py 备份/恢复 CLI、eval_p1.py P1 评测、gen_openapi.py 静态 OpenAPI 生成/校验、content_pack/ 内容补全包校验与导入（S2-A 已实现）、research/kebiao/ 课标脚本
└── .tools/ .cache/ .dsh-highres-vision/  # 本地缓存（不入库）
```

> **用户资料目录（仓库外，2026-12-24 约定）**：本机 `D:\归档\资料` 是用户搜集资料与以后初步新资料的默认存放处，仅本地、只读、不入库；现有 2026 版 5·3 高中同步物理选必一（主书/答案册/疑难破/增分测评卷）与 2026 版 53 高中知识清单（数学）PDF。详见 [规范 01](docs/standards/01-directory-and-naming.md) 第 6 节与 [STATUS](docs/plans/STATUS.md)。

## 常用命令（服务端，仓库根执行）

```powershell
.\.venv\Scripts\python.exe -m pip install -e "server[dev]"          # 首次安装（已执行，不重复下载）
.\.venv\Scripts\python.exe -m pytest server/tests -q               # 全量离线测试（3115 passed，约 6 分钟）
.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests
.\.venv\Scripts\python.exe -m ruff format --check server/app server/tests
.\.venv\Scripts\python.exe tools/check_env.py                      # 开工环境自检（只读、不联网）
python tools/check_links.py                                        # Markdown 相对链接检查
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server --port 8000   # 启动服务端
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

接口清单、环境变量、迁移与测试说明见 [server/README.md](server/README.md)。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 项目级硬规则：目录、密钥、时间边界、多 Agent、UI 审批、品牌声明、发布范围、来源与版权边界 |
| [docs/standards/README.md](docs/standards/README.md) | 规范总览 |
| [docs/standards/06-session-startup-and-handoff.md](docs/standards/06-session-startup-and-handoff.md) | 新会话开工与交接规范：必读顺序、开工自检、任务领取、收工交接、上下文压缩恢复 |
| [docs/plans/STATUS.md](docs/plans/STATUS.md) | 项目状态台账（唯一进度事实来源）：当前快照、任务看板、环境事实、未决问题、交接日志 |
| [docs/plans/START-HERE.md](docs/plans/START-HERE.md) | 新对话开工入口（2026-12-30 指向 S2 第一、二章任务卡与规范 08）：5 分钟必读、当前状态、下一步、环境与硬边界速查 |
| [docs/plans/TASK-S1-W3-01.md](docs/plans/TASK-S1-W3-01.md) | 第三周任务卡（W3-01-A/B/C/D/V/E，已完成）：备份/恢复、契约补齐、P1 评测骨架、S1 验收演练规格 |
| [docs/plans/S1-ACCEPTANCE-REPORT.md](docs/plans/S1-ACCEPTANCE-REPORT.md) | S1 验收报告（2026-12-29 三周收口）：验收标准 10 项逐条结论与证据、三周交付、数据资产、备份/恢复演练记录、契约/评测现状、遗留问题、S2 摘要 |
| [docs/plans/S2-PREP.md](docs/plans/S2-PREP.md) | S2 准备清单（2026-12-30 再缩范围）：物理选必一第一、二章样板（本地已有 264 题）；rubric/题型卡/新题型/前置关系/教学路径、q1-content-v1 工具与读接口、账号分工、排期与风险；第三、四章、疑难破、增分测评卷移出 S2 |
| [docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md](docs/plans/PLAN-20261231-下一步与双端v0.1预览版.md) | **下一步计划与双端 v0.1 预览版规划（2026-12-31，confirmed）**：S3 工作包/里程碑；双端 v0.1 预览版在 S3 验收通过后生成（Android 预览 APK + Windows 预览包 + 自建演示数据；门禁→用户批准→GitHub Release 附件；不早于 S3 收口、不自动发布）；**客户端技术栈按用户追加指示改为 Rust 自研（不用 Java、无 Web 前端）** |
| [docs/plans/TASK-S3-01.md](docs/plans/TASK-S3-01.md) | **S3 任务卡（2026-12-31 建卡并开工 → 2027-01-01 S3 收口 done；客户端改 Rust 自研；P0 效果图已获批；服务端闭环 + 后置收口、双端 P0 接真实 API、自建演示数据、P1/P2 效果图待审批（`docs/design/ui-p12/`）、v0.1 预览候选 `dist/`（先审后发未发布）；pytest 3347 passed、cargo 254 passed；余下见验收报告 §10）**：S3-A 服务端补齐 + AI 配置/记忆/基线基础 + 打印任务/模板基础；S3-B Android App（**Rust + egui/eframe + OpenGL ES/NativeActivity，无 Java/Kotlin/Gradle、无 Web 前端、APK 无 classes.dex**）；S3-C Windows 控制中心（**Rust + egui/eframe 原生 exe，无 Tauri/WebView2/Vue/TS/pywebview**）；S3-D 功能闭环与打印/小功能；S3-F 验收 + 双端 v0.1 预览版（V1 预览）候选（先审后发）；排期估算 S3 2026-12-31～2027-01-27、V1 预览 2027-01-28～02-03；**P0 效果图已获批；P1/P2 效果图 30 张待审：`docs/design/ui-p12/`** |
| [docs/plans/TASK-S2-01.md](docs/plans/TASK-S2-01.md) | **S2 任务卡（2026-12-30 建卡，todo）**：S2-A 内容补全包校验器/导入器、S2-B rubric/题型卡读接口 + OpenAPI、S2-C 第一、二章内容处理（rubric ≥73、题型卡每章 5–10、新题型 5–8、前置锚点/边）、S2-D Lead 导入审核与全链路、S2-V 独立复核、S2-E 收尾；验收口径与排期 |
| [docs/standards/08-content-processing-format.md](docs/standards/08-content-processing-format.md) | **内容处理标准格式（q1-content-v1，2026-12-30）**：批次目录、标识符、rubrics/question_types/question_links 字段与编写规则、G0–G6 流程、校验门禁、验收口径；模板与自建示例在 [shared/import-templates/content-pack-v1/](shared/import-templates/content-pack-v1/README.md) |
| [docs/design/ui-overall/README.md](docs/design/ui-overall/README.md) | **UI 总体方案（综合 A/B/C/D/E，2026-12-30 23:26 经用户审核通过）**：一句话总纲、融合取舍表、B 电脑端笔记页去仿书页特效处理、双端信息架构/页面清单（screens.md）、关键流程、与 S1 服务端能力对应、统一 token/组件、开放问题、主入口 index.html + design-system.css + prototype-mobile/desktop.html + preview-overall/mobile/desktop.png（preview 为审核时快照） |
| [docs/design/ui-concepts/README.md](docs/design/ui-concepts/README.md) | UI 概念稿总览（5 版：A 星图导航、B 冒险手账、C 卷轴工坊/任务台、D 星尘极简、E 把关台与录入校对；每版 concept.md + prototype.html + preview.png；minimax-m4 子代理产出，历史参考；总体方案已于 2026-12-30 23:26 审核通过） |
| [docs/plans/WEEK1-REPORT-20261231.md](docs/plans/WEEK1-REPORT-20261231.md) | 第一周周报与问题清单（2026-12-25～12-31）：完成项、交付物、测试统计、S1 验收标准对照、遗留问题、S2 准备清单 |
| [docs/plans/TASK-S1-W2-01.md](docs/plans/TASK-S1-W2-01.md) | 第二周任务卡（W2-01-A1/A2/B/C/D/V/E，已完成）：账户/会话、录入管线、教学路径配置、导入模板与验收规格 |
| [docs/plans/WEEK2-REPORT.md](docs/plans/WEEK2-REPORT.md) | 第二周周报与问题清单（2027-01-01～07 计划窗口，2026-12-27～28 提前完成）：完成项、真实第一章样板导入、测试统计、遗留问题、第三周下一步 |
| [docs/product/requirements-v1.5.md](docs/product/requirements-v1.5.md) | 需求规格 v1.5（当前基线）：FR-20～FR-29 V3 规划；FR-30～FR-32 服务端 AI 配置中心、AI 记忆、项目级 AI 基线 |
| [docs/product/requirements-v1.4.md](docs/product/requirements-v1.4.md) | 需求 v1.4（已被 v1.5 取代，历史） |
| [docs/product/design-proposal-v0.5.md](docs/product/design-proposal-v0.5.md) | 本体设计方案 v0.5：第 12 节 V3 部署/数据包/Agent；第 13 节服务端 AI 配置与记忆；第 14 节项目级 AI 基线与上线前配置 |
| [docs/product/roadmap-v1.4.md](docs/product/roadmap-v1.4.md) | 项目总体规划 v1.4：S0–S4、V3.1–V3.4、V4 远期记忆大后端、2026-12-25 开工、一阶段范围、风险 |
| [docs/product/research-kebiao-53-v1.1.md](docs/product/research-kebiao-53-v1.1.md) | 数学/物理课标要点与知识树映射；一阶段样板与教学路径 |
| [docs/architecture/overview.md](docs/architecture/overview.md) | 本体架构总览 v0.6 |
| [docs/architecture/tech-roadmap-v1.2.md](docs/architecture/tech-roadmap-v1.2.md) | 技术路线图 v1.2：技术栈、数据契约、V3 技术设计、5.9 服务端 AI 配置/记忆/项目级基线、实施路线、评测与风险 |
| [docs/architecture/data-preprocessing-v0.1.md](docs/architecture/data-preprocessing-v0.1.md) | V4 数据处理方案 v0.1（草案，待审）：教辅 PDF → 分层纯文本数据、保留目录框架、按文档要求总结 profile、多 agent 分块读原文件、质量门槛与试点排期 |
| [shared/contracts-v3.md](shared/contracts-v3.md) | V3 契约草案：数据包、无账号、AI Agent、客户端 Agent、打印 |
| [shared/contracts-ai-v3.md](shared/contracts-ai-v3.md) | AI 契约草案：服务端 AI 配置、提示词、记忆、项目级 AI 基线、评测门禁 |
| [shared/README.md](shared/README.md) | 契约清单：12 个 JSON Schema（基础 7 + AI 5）、静态 OpenAPI（45 paths / 63 operations + 统一 422）、import-templates/eval-p1/teaching-paths 样例、命名与 `$id` 规则、枚举补充 |
| [server/README.md](server/README.md) | 服务端模块说明（S1 三周）：目录布局、环境变量、已实现 API 清单、迁移约定、备份/恢复与 P1 评测工具、测试命令 |
| [docs/adr/](docs/adr/) | ADR-0001～0009：V3 架构、AI 配置/记忆、项目级基线决策 |
| [docs/plans/PLAN-20261225-正式开工.md](docs/plans/PLAN-20261225-正式开工.md) | 2026-12-25 开工计划（首日/首周/三周；S1 第一、二周已完成） |
| [docs/plans/TASK-S1-D1.md](docs/plans/TASK-S1-D1.md) | 首日五张自包含任务卡（环境骨架、health/capabilities、SQLite 迁移、契约首批、冒烟测试；已完成留档） |
| [docs/plans/TASK-S1-D2.md](docs/plans/TASK-S1-D2.md)～[TASK-S1-D7.md](docs/plans/TASK-S1-D7.md) | 第一周后续每日任务卡（D2 迁移、D3 出处簿、D4 知识库、D5 题库、D6 把关台、D7 任务队列与周验收；均已完成留档） |
| [docs/plans/PLAN-20261224-开工前文档规范与交接准备.md](docs/plans/PLAN-20261224-开工前文档规范与交接准备.md) | 开工前文档、规范与交接准备记录（含验证结果） |
| [docs/plans/PLAN-20261224-文档修订与错误检查.md](docs/plans/PLAN-20261224-文档修订与错误检查.md) | 推送前文档修订与错误检查记录（过时引用、契约、Markdown、README、忽略规则） |
| [docs/plans/PLAN-20261224-资料目录约定与归档说明.md](docs/plans/PLAN-20261224-资料目录约定与归档说明.md) | 用户资料目录约定（本机 `D:\归档\资料`，新资料默认存放、只读、不入库）与现有资料只读清单 |
| [docs/research/authoritative-sources-v0.1.md](docs/research/authoritative-sources-v0.1.md) | A 级权威来源核对锚点候选清单（待用户审核） |
| [docs/standards/07-brand-and-release.md](docs/standards/07-brand-and-release.md) | 品牌、产品命名体系、声明、MIT、GitHub 发布、Pages、UI 审批 |
| [website/README.md](website/README.md) | 介绍网页说明与效果图（v0.4 文案同步已推送；v0.3 及更早为历史） |
| [CHANGELOG.md](CHANGELOG.md) | 变更日志 |

## 开源许可

项目本体采用 [MIT License](LICENSE)（Copyright (c) 2026 提瓦特闪光）。第三方依赖各自保留其许可；本仓库不包含任何上游反代源码、账号数据或未授权素材；用户上传/搜集的未授权扫描件仅个人本地使用，不入公开仓库、不对外分发。
