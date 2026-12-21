# AGENTS.md — 项目级协作规范（所有 Agent 必读）

> 本文件对本仓库内所有人类开发者与 AI Agent（含子 Agent）生效。开始任何任务前先读本文件，再读 [docs/standards/README.md](docs/standards/README.md) 与任务卡。冲突时优先级：用户当前指令 > 本文件 > 规范细则 > 任务卡。

## 1. 项目一句话

**派蒙的冒险笔记（Paimon's Adventure Notes）**，发布者 **提瓦特闪光**，项目本体 **MIT** 开源。以知识体系整理为核心的错题/题库系统：Android App + Windows 服务端/控制中心 + 便携打印机（2027-01-25 后开工）。

> **声明**：本项目为个人非商业开源项目，**与原神、米哈游及其关联公司无关**；“派蒙”等名称仅用于同人风格的项目命名，不使用官方图片、Logo、角色立绘、音乐或其他官方素材。项目不冒充官方，不使用“官方”“正版授权”等表述。

## 2. 发布范围与时间边界

- **默认只会在 GitHub 发布完整源码和构建，不上任何应用商城**（除非用户另有明确说明）。
- 介绍网页随仓库发布，并通过 **GitHub Pages** 提供访问；Pages 源为 `main` 分支根目录的 `index.html`（与 `website/index.html` 同步）。
- **反代模块不在本仓库**：反代模块已独立为**私有仓库**（私人自用，不对外公开），并完成独立 Android App（用户 2026-12-22 反馈真机验证成功）。其接口契约、上游适配代码、上游调研、验证资料、实现细节与素材均在私有仓库，**不随本体仓库发布**。本仓库不包含任何反代代码、上游逆向资料、实现细节或反代素材，也不要将它们提交进来。
- 软件部分（本体 App、服务端、桌面端、打印模板/模拟器）现在可开工；**打印机硬件（采购、焊接、组装、点亮）2027-01-25 之后才可开工**。

## 3. 目录速查

| 路径 | 用途 | 谁能改 |
| --- | --- | --- |
| `docs/standards/` | 项目规范（01–05、07） | Lead 统一维护；子 Agent 只读 |
| `docs/product/` | 需求、路线图、课标研究（公开版） | Lead / 文档任务负责人 |
| `docs/architecture/` | 本体架构总览 | Lead / 架构任务负责人 |
| `docs/plans/` | 阶段计划与任务卡 | Lead |
| `docs/research/` | 公开调研；`intake/`、`sources/` 仅本地保留且不入库 | 调研任务负责人；原始资料只读 |
| `website/` | 介绍网页正式版与效果图 | 网页/设计任务负责人 |
| `shared/` | 本体跨模块契约（打印协议、题库 Schema 等，后续） | 契约任务负责人 |
| `server/`、`android/`、`desktop/`、`firmware/` | 后续模块（当前占位 README） | 对应模块负责人 |
| `tools/` | 可复用脚本（链接检查、课标研究脚本） | 脚本作者 |
| `.tools/`、`.cache/`、`.dsh-highres-vision/` | 本地依赖/工具缓存，**不入库** | 任何人本地使用 |

完整目录与命名规则见 [01-directory-and-naming.md](docs/standards/01-directory-and-naming.md)。

## 4. 硬规则（违反即返工）

1. **不创建 git commit、不 push**，除非用户明确要求（本次发布已获用户批准）。
2. **密钥不入库、不进日志、不进截图、不进文档**。真实密钥只从环境变量或本机凭据运行期读取；仓库只放 `.env.example` 占位符。
3. **子 Agent 只写任务卡指定的目录/文件**；不改 `AGENTS.md`、`docs/standards/`、他人负责的文件；发现问题写“建议”。
4. **原始资料只读**：`docs/research/sources/`、`docs/research/intake/` 中的原始文件不改写；这两个目录**整体不入库**（`.gitignore` 已忽略）。
5. **敏感素材仅本地**：用户上传的试卷含姓名/班级等个人信息，只用于本地评测，不上传第三方、不放入公开仓库/文档/截图。
6. **契约先行**：跨模块接口先写进 `shared/` 再实现；实现与测试以契约为准。
7. **先验证再汇报**：运行测试/命令并给出真实输出摘要；失败就写失败原因与下一步。
8. **中文文档**；代码标识符、命令、日志保持原文。
9. **打印机硬件禁令**：2027-01-25 前不得采购、焊接、组装硬件；软件侧模板/模拟器不在此限。
10. **不引入重依赖**：核心优先标准库或轻量依赖；新增依赖写入模块的 `pyproject.toml` 并说明理由。
11. **UI 审批 gate**：任何 UI（Android App、Windows 控制中心、介绍网页、打印机屏幕）设计前，必须先产出效果图交用户审批；未获明确批准不得开始 UI 编码、样式实现或推送网页。介绍网页 v0.1 已于 2026-12-21 获用户审批通过；反代私有 App 的界面设计稿已于 2026-12-21 审核并按审批结果实现（详见私有仓库记录）。详见 [07-brand-and-release.md](docs/standards/07-brand-and-release.md)。
12. **品牌与声明**：项目名“派蒙的冒险笔记”、发布者“提瓦特闪光”、项目本体 MIT；**“与原神、米哈游及其关联公司无关”的声明必须保留在项目主页、README、规范与发布物中**；不得使用官方素材，不得冒充官方。
13. **反代不进主仓库**：反代模块及其代码、契约、上游调研、适配、验证资料、实现细节与素材不得提交到本仓库；本仓库只保留抽象的“可插拔 AI 接口”说明。
14. **私人素材边界**：反代私有 App 使用的表情等素材仅限私人自用，不对外分发；主仓库、公开网页与公开构建继续不使用任何官方素材，也不得带入反代私有仓库的素材。
15. **发布渠道**：默认只通过 GitHub 发布完整源码与构建，不上应用商城；网页通过 GitHub Pages 发布。发布前必须通过隐私/敏感信息扫描。

## 5. 多 Agent 协作协议（摘要）

- 角色：**Lead**（拆分、契约、整合、最终验收）；**Researcher**（调研与对比）；**Implementer**（实现）；**Verifier**（独立测试与验收）；**Archivist**（资料归档，按需）。
- 每个子任务必须有任务卡（`docs/plans/`），写明：目标、输入、允许写的路径、产出、验收标准。
- 子 Agent 开工前必须读本文件、规范索引、任务卡；完成后按“交接格式”返回：完成摘要 / 产出文件 / 验证命令与结果 / 未决问题与风险 / 建议。
- 详细规范见 [05-multi-agent-collaboration.md](docs/standards/05-multi-agent-collaboration.md)。

## 6. 常用命令

```powershell
Set-Location D:\deepseekproject\Q1
python --version                          # 3.12
python tools/check_links.py               # Markdown 相对链接检查
# 课标研究脚本（原始课标仅本地，不入库）
python tools/research/kebiao/query_kebiao.py math
```

## 7. 文档索引

- 规范总览：[docs/standards/README.md](docs/standards/README.md)
- 需求：[docs/product/requirements-v1.1.md](docs/product/requirements-v1.1.md)、增补 [v1.2](docs/product/requirements-v1.2.md)
- 路线图：[docs/product/roadmap-v1.1.md](docs/product/roadmap-v1.1.md)
- 课标研究：[docs/product/research-kebiao-53-v1.1.md](docs/product/research-kebiao-53-v1.1.md)
- 架构：[docs/architecture/overview.md](docs/architecture/overview.md)
- 品牌与发布规范：[docs/standards/07-brand-and-release.md](docs/standards/07-brand-and-release.md)
- 介绍网页：[website/](website/README.md)（根目录 `index.html` 为 Pages 入口）
- 发布计划：[docs/plans/PLAN-20261221-公开发布.md](docs/plans/PLAN-20261221-公开发布.md)
- 变更日志：[CHANGELOG.md](CHANGELOG.md)
