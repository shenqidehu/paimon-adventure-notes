# 派蒙的冒险笔记

**Paimon's Adventure Notes** · 发布者：**提瓦特闪光** · 开源许可：[MIT](LICENSE)

把每一道错题，变成冒险笔记里的星图。

> **声明**：本项目为个人非商业开源项目，**与原神、米哈游及其关联公司无关**。“派蒙”等名称仅用于同人风格的项目命名；本项目不使用官方图片、Logo、角色立绘、音乐或其他官方素材，也不冒充官方。

- 项目主页（GitHub Pages）：https://shenqidehu.github.io/paimon-adventure-notes/
- 源码仓库：https://github.com/shenqidehu/paimon-adventure-notes
- 发布方式：**默认只在 GitHub 发布完整源码与构建，不上任何应用商城**（除非另有说明）。

## 当前状态（2026-12-23）

- **本体设计方案 v0.3 定稿**：[design-proposal-v0.3.md](docs/product/design-proposal-v0.3.md)；需求基线 [requirements-v1.3.md](docs/product/requirements-v1.3.md)、路线图 [roadmap-v1.2.md](docs/product/roadmap-v1.2.md)、架构总览 [overview.md](docs/architecture/overview.md) v0.4、技术路线图 [tech-roadmap-v1.0.md](docs/architecture/tech-roadmap-v1.0.md)。
- **设计结论**：知识库 + 题库双底座；三大板块 **知识星图**（知识梳理）、**万卷库**（题型总结）、**卷轴工坊**（做题中心）；题型卡；选题单；**回响**（个人错题与待巩固题 + 四阶重做）；**我的行囊**（成就）；**新题型**；**批阅台**（高考标准批改）；**问派蒙**（全局 AI 助手）；**出处簿/出处签**、**把关台**；小功能 **启程手册、留声机、冒险沙漏、热身小练、星卡、派蒙的每日一问、绘图板、冒险日程、冒险小队**。
- **一阶段样板**：数学人教 A 版必修第二册平面向量（教材第六章“平面向量及其应用”，学校教学中的必修二第一章）；物理人教版 2019 选择性必修第一册全册（动量守恒定律、机械振动、机械波、光）。学校教学直接跳过必修三，教学路径可配置。
- **小功能优先级**：一阶段先做热身小练（随机基础题）、星卡、冒险沙漏；启程手册随打印模板一阶段做；每日一问、绘图板、冒险日程、冒险小队放后期；留声机英语阶段。
- **来源策略**：可下载任意来源资料但内容须证明正确；A/B/C 分级审核（A 级权威来源更严格）；用户上传或搜集的未授权扫描件可用，但仅个人本地/个人库，不入公开仓库、公开网页、公开构建，不对外分发。
- **项目规范**：`AGENTS.md` + `docs/standards/`（目录与命名、文档与版本、工程、安全与隐私、多 Agent 协作、品牌与发布）。
- **反代模块不在本仓库**：反代模块已独立为私有仓库（私人自用，不对外公开），并完成独立 Android App（用户 2026-12-22 反馈真机验证成功）；其代码、契约、上游调研、验证资料、实现细节与素材均不在本仓库，不随本体发布。本仓库只保留抽象的“可插拔 AI 接口”设计。
- **实际进度（2026-12-23）**：本体软件 `server/`、`android/`、`desktop/`、`firmware/` 仍未开工，为占位 README；下一步 S1 内容底座（契约、服务端骨架、双库/出处簿/把关台/录入管线）。打印机硬件 **2027-01-25 后**开工。
- **介绍网页**：v0.1 已审批并发布；v0.2 文案已同步新设计（**星空 UI 设计沿用 v0.1，不改**），效果图 `website/preview/desktop-v0.2.png`（1440×4100）与 `mobile-v0.2.png`（600×6200）于 2026-12-23 获用户审核通过并已推送（commit `8d35976`），GitHub Pages 线上已验证包含 v0.2 文案。
- **视觉风格**：程序 UI（Android、Windows 控制中心等）沿用介绍网页的星空风格；知识树与星图合并为知识星图的树视图/星图视图。
- **变更记录**：[CHANGELOG.md](CHANGELOG.md)；本次全量文档更新见 [PLAN-20261223-本体设计方案定稿与全量文档更新.md](docs/plans/PLAN-20261223-本体设计方案定稿与全量文档更新.md)。

## 产品要点

- **双数据底座**：知识库（课标主干 + 教材章节 + 教辅考点 + 知识点关系 + 教学路径）与题库（真题、教材教辅题、用户上传、网络审核、AI 生成审核、自建）；每条内容带出处签（来源等级 A/B/C、精确定位、审核与核验记录）。
- **知识星图（知识梳理）**：思维导图（课标/教材/题型/思考方式视图）、知识总结卡、知识清单/小抄、个人批注；星点随掌握度点亮。
- **万卷库（题型总结）**：题型卡按知识点与思考方式两种索引，讲清同类题相似点、做题流程、易错与规范、典型例题与变式；AI 归纳初稿，人工审核，版本化。
- **卷轴工坊（做题中心）**：选题单（任意板块加入，统一组卷）与分类成套（回响/新题型/知识点/题型卡）；空白卷、答案卷、解析卷；A4 PDF/系统打印/折叠小册/58mm 热敏/自制便携打印机（硬件 2027-01-25 后开工）。
- **回响（四阶重做）**：原题空白版 → 改题（A 档换数据、B 档换条件、C 档换情境/结构）→ 同类型题 → 同方法难题（上限清华、北大强基计划参考难度并标注）；一次生成多阶段供用户勾选；不限于错题。
- **新题型**：紧跟高考的新题型、重点题型、典题例题，不局限于错题。
- **批阅台**：手写答卷为主；按高考评分细则逐采分点批改，指出错误与不规范处；用户可复核修改；解析卡给出标准答案、分步解析、评分细则、一题多解与体现的知识点。
- **问派蒙**：全局 AI 助手，带上下文提问、修改个人手账/总结、生成题与归纳知识体系；总库改动必须经把关台人工审核。
- **我的行囊**：成就收藏——已解决错题、已攻克题型、点亮星点、里程碑徽章；可取出复测。
- **小功能**：启程手册（预习小册）、热身小练（随机基础题）、星卡（抽认卡）、冒险沙漏（专注计时）、留声机（英语单词音频/听力，英语阶段）、每日一问、绘图板、冒险日程、冒险小队。
- **AI 接口**：本体通过 OpenAI 兼容接口调用独立 AI 网关；网关可独立部署与替换，不随本仓库发布；默认本地/局域网，云端默认关闭。

## 目录结构

```text
Q1/
├── AGENTS.md / README.md / CHANGELOG.md / LICENSE（MIT）
├── index.html                  # GitHub Pages 入口（与 website/index.html 同步）
├── .gitignore / .editorconfig
├── docs/
│   ├── standards/              # 规范：目录命名、文档版本、工程、安全隐私、多 Agent、品牌与发布
│   ├── product/                # 需求 v1.1/v1.2/v1.3、路线图 v1.1/v1.2、设计方案 v0.1-v0.3、课标研究摘要
│   ├── architecture/           # 架构总览 v0.4、技术路线图 v1.0
│   ├── plans/                  # 阶段计划与任务卡
│   └── research/               # 公开调研与来源锚点；intake/ 与 sources/ 仅本地且不入库
├── website/                    # 介绍网页源码、README、preview/ 效果图
├── shared/                     # 本体跨模块契约（后续）
├── server/ android/ desktop/ firmware/   # 后续模块（当前占位 README）
├── tools/                      # check_links.py、research/kebiao/ 课标脚本
└── .tools/ .cache/ .dsh-highres-vision/  # 本地缓存（不入库）
```

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 项目级硬规则：目录、密钥、时间边界、多 Agent、UI 审批、品牌声明、发布范围、来源与版权边界 |
| [docs/standards/README.md](docs/standards/README.md) | 规范总览 |
| [docs/product/requirements-v1.3.md](docs/product/requirements-v1.3.md) | 需求规格 v1.3（本体设计定稿版，当前基线） |
| [docs/product/requirements-v1.1.md](docs/product/requirements-v1.1.md) / [v1.2](docs/product/requirements-v1.2.md) | 历史需求规格与增补 |
| [docs/product/design-proposal-v0.3.md](docs/product/design-proposal-v0.3.md) | 本体设计方案 v0.3（定稿）：双库、三大板块、回响/行囊、小功能、来源策略、一阶段样板 |
| [docs/product/roadmap-v1.2.md](docs/product/roadmap-v1.2.md) | 项目总体规划 v1.2：S0–S4、一阶段范围、小功能排期、风险 |
| [docs/product/research-kebiao-53-v1.1.md](docs/product/research-kebiao-53-v1.1.md) | 数学/物理课标要点与知识树映射；一阶段样板与教学路径 |
| [docs/architecture/overview.md](docs/architecture/overview.md) | 本体架构总览 v0.4 |
| [docs/architecture/tech-roadmap-v1.0.md](docs/architecture/tech-roadmap-v1.0.md) | 技术路线图 v1.0：技术栈、数据契约、关键流程、实施路线、评测与风险 |
| [docs/research/authoritative-sources-v0.1.md](docs/research/authoritative-sources-v0.1.md) | A 级权威来源核对锚点候选清单（待用户审核） |
| [docs/standards/07-brand-and-release.md](docs/standards/07-brand-and-release.md) | 品牌、产品命名体系、声明、MIT、GitHub 发布、Pages、UI 审批 |
| [website/README.md](website/README.md) | 介绍网页说明与效果图（v0.2 已审核并推送；v0.1 已发布） |
| [CHANGELOG.md](CHANGELOG.md) | 变更日志 |

## 开源许可

项目本体采用 [MIT License](LICENSE)（Copyright (c) 2026 提瓦特闪光）。第三方依赖各自保留其许可；本仓库不包含任何上游反代源码、账号数据或未授权素材；用户上传/搜集的未授权扫描件仅个人本地使用，不入公开仓库、不对外分发。
