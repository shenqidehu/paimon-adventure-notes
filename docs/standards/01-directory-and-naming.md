# 01 目录与命名规范

## 1. 顶层目录职责

| 目录/文件 | 职责 | 当前状态 |
| --- | --- | --- |
| `docs/` | 所有公开文档：规范、产品、架构、计划、公开调研 | 已有 |
| `server/` | Windows 服务端（FastAPI + SQLite） | 占位；2026-12-25 开工（S1） |
| `desktop/` | Windows 桌面壳/控制中心（Tauri 2 + Vue 3，后续） | 占位；S3 起 |
| `android/` | Android App（Kotlin + Compose，后续） | 占位；S3 起 |
| `firmware/` | 打印机固件与协议（2027-01-25 后才动手） | 占位 |
| `shared/` | 本体跨模块契约：V3 与 AI 契约草案；S1 起落 JSON Schema/OpenAPI、错误码表、事件定义 | 草案已先行 |
| `website/` | 项目介绍网页正式版、说明与效果图 | 已有 |
| `index.html` | GitHub Pages 入口（与 `website/index.html` 同步） | 已有 |
| `tools/` | 可复用开发/研究脚本：`check_links.py`、`check_env.py`、`research/kebiao/` 课标处理脚本 | 已有 |
| `LICENSE` | 项目本体 MIT 许可（Copyright (c) 2026 提瓦特闪光） | 已有 |
| `.tools/`、`.cache/`、`.dsh-highres-vision/` | 本地依赖/工具缓存，**不入库** | 本地 |

**不入库/不放在本仓库的内容**：

- 反代模块、其契约、上游适配代码、上游调研/验证资料：独立仓库/独立目录，不随本体发布。
- 用户上传素材（`docs/research/intake/`）与课标原始文件（`docs/research/sources/`）：仅本地保留，整体被 `.gitignore` 忽略。
- 任何密钥、账号数据、未授权素材、教辅电子版下载链接。

新增顶层目录必须先写 ADR 或在计划中说明理由，由 Lead 批准。

## 2. `docs/` 子目录

```text
docs/
├── standards/          # 项目规范（01–06、07）
├── product/            # 公开版产品文档：需求、路线图、课标研究摘要
├── architecture/       # 本体架构总览
├── adr/                # 架构决策记录（ADR-0001～0009）
├── plans/              # 阶段计划、任务卡（PLAN-YYYYMMDD-*.md、TASK-*.md）、STATUS.md、START-HERE.md
└── research/           # 公开调研；intake/ 与 sources/ 仅本地且被 gitignore
```

## 3. 文件分类规则（新文件放哪里）

| 文件类型 | 位置 | 例子 |
| --- | --- | --- |
| 需求、路线图、研究摘要、产品设计 | `docs/product/` | `requirements-v1.5.md`、`roadmap-v1.4.md`、`design-proposal-v0.5.md` |
| 规范 | `docs/standards/` | `07-brand-and-release.md` |
| 架构设计、技术路线图 | `docs/architecture/` | `overview.md`、`tech-roadmap-v1.2.md` |
| 阶段计划/任务卡 | `docs/plans/` | `PLAN-20261225-正式开工.md`、`TASK-S1-D1.md` |
| 进度台账/开工入口 | `docs/plans/` | `STATUS.md`、`START-HERE.md` |
| 公开调研 | `docs/research/` | 脱敏后的调研报告 |
| 用户素材/原始资料 | 本地 `docs/research/intake/`、`docs/research/sources/`（不入库） | 试卷照片、课标 PDF/zip |
| 跨模块契约 | `shared/` | `shared/contracts-v3.md`、`shared/contracts-ai-v3.md`、`shared/schemas/*.schema.json`（S1 起） |
| 模块代码/测试 | 对应模块源码目录、`tests/` | `server/app/`、`server/tests/`、`android/app/` |
| 介绍网页 | `website/index.html`、`website/preview/` | 效果图 `desktop-v0.1.png` |
| 可复用脚本 | `tools/` | `tools/check_links.py` |
| 一次性脚本/临时产物 | `.cache/` 或任务指定输出目录 | 不长期保留、不入库 |

## 4. 命名规则

- 目录名、代码文件名：小写英文 `kebab-case` 或 `snake_case`，不含空格、中文。
- 文档文件名：`<主题>-v<MAJOR>.<MINOR>.md`（如 `requirements-v1.5.md`）；规范文件 `NN-topic.md`。
- 计划：`PLAN-YYYYMMDD-kebab-title.md`；任务卡：`TASK-<scope>-<NN>.md`。
- 日期：`YYYY-MM-DD`；版本：`vMAJOR.MINOR[.PATCH]`。
- 图片/素材：`中文主题-序号.jpg` 或英文 kebab-case；派生/脱敏文件加后缀 `-derived` / `-redacted`。
- 禁止：`新建文档`、`最终版2`、`test1`、`copy` 等无意义名称。

## 5. 代码命名

| 语言/类型 | 约定 |
| --- | --- |
| Python | 包 `snake_case`；模块 `snake_case.py`；类 `PascalCase`；函数/变量 `snake_case`；常量 `UPPER_SNAKE`；测试 `test_*.py` |
| Kotlin（后续） | 包 `com.q1.*`；类 `PascalCase`；Compose 组件同；资源 `snake_case` |
| 固件 C++（后续） | 目录 `firmware/src/`；文件 `snake_case.cpp/.h`；类 `PascalCase` |
| TypeScript（后续） | 文件 `kebab-case.ts`；组件 `PascalCase.tsx` |

## 6. 原始资料与用户素材（仅本地）

- 用户上传的图片/文件只读复制进 `docs/research/intake/YYYY-MM-DD-主题/`，不得改写、覆盖；整个 `docs/research/intake/` 被 `.gitignore` 忽略，**不进入公开仓库**。
- 公开原始资料（课标 PDF/zip/提取文本）放 `docs/research/sources/`，整个目录被忽略；主仓库只保留脱敏摘要与来源链接。
- 含姓名、班级、学号、学校等个人信息的素材只用于本地评测，不上传第三方云、不放入公开文档/截图。
- 大文件（zip/PDF/模型）不得直接提交到普通 Git。

## 7. 归档与清理

- 被取代的产品文档保留在 `docs/product/` 原位置（如 `requirements-v1.4.md`），头部标注 `superseded` 并链接新版；不移动历史文件，避免破坏既有链接；如需移入 `archive/`，先更新全部引用。
- 缓存目录不提交、不归档；`.gitignore` 已覆盖。
- 反代相关历史文档已随独立模块迁出，不得再复制回主仓库。
