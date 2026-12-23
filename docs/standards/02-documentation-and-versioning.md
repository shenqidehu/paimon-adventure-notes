# 02 文档与版本规范

## 1. 文档头部

所有正式文档（产品、架构、ADR、模块 README）以一级标题开头，标题下给出元数据块：

```markdown
# 标题

- 状态：draft | review | accepted | superseded
- 版本：v1.1
- 日期：2026-12-20
- 负责人：Lead / 角色名
- 关联：`[相关文档](relative-path.md)`
```

状态含义：

- `draft`：草稿，内容可能大改；
- `review`：待评审；
- `accepted`：已采纳，可作为实现依据；
- `superseded`：已被新版本取代，仅作历史留存。

规范文件（`docs/standards/NN-topic.md`）以编号标题开头，[AGENTS.md](../../AGENTS.md) 以项目级标题开头，两者的元数据可省略；新增规范建议在标题下写状态/版本/日期。

## 2. 版本规则

- 产品文档（需求、路线图）：`vMAJOR.MINOR`。需求范围/时间表/数据模型等实质变更升 MINOR（如 v1.0 → v1.1）；架构重写或不兼容变更升 MAJOR。
- 规范文档：同样用 `vX.Y`，可在 `CHANGELOG.md` 记录变更；小修可直接改，实质变更记日志。
- 代码模块：SemVer `MAJOR.MINOR.PATCH`；对外接口不兼容升 MAJOR，新增能力升 MINOR，修复升 PATCH。
- 接口契约：路径带 `/v1`；破坏性变更新建 `/v2` 或新契约文件，不原地改语义。
- 文件名带版本的产品文档（如 `requirements-v1.4.md`）历史版本保留在 `docs/product/` 原位置，头部标 `superseded` 并链接新版；不带版本的规范/架构文档用头部版本 + 变更日志。

## 3. 变更记录

- 每个产品文档末尾保留“变更记录”表（版本/日期/说明）。
- 项目级变更写根目录 [CHANGELOG.md](../../CHANGELOG.md)，采用 Keep a Changelog 分组：`Added / Changed / Fixed / Removed / Security`。
- 每次交付更新 CHANGELOG 对应条目，不写“各种优化”这类空话，写具体改了什么。

## 4. ADR（架构决策记录）

路径：`docs/adr/ADR-000N-kebab-title.md`。模板：

```markdown
# ADR-000N 标题

- 状态：proposed | accepted | rejected | superseded
- 日期：YYYY-MM-DD
- 决策者：Lead
- 关联：任务卡 / 文档

## 背景
为什么需要决策，约束是什么。

## 备选方案
| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |

## 决策
选了什么，为什么。

## 后果
正面/负面影响，后续要做什么，什么情况下重新评估。
```

重大决策必须写 ADR：顶层目录变更、技术栈选型、网关移植路线、数据模型/协议不兼容变更、安全边界变化。

## 5. 阶段计划与任务卡

阶段计划：`docs/plans/PLAN-YYYYMMDD-<topic>.md`，包含目标、范围（做什么/不做什么）、任务拆解、角色分工、文件所有权、里程碑、验收标准。

进度与交接：[STATUS.md](../plans/STATUS.md) 是唯一进度事实来源（当前快照、任务看板、环境事实、未决问题、交接日志），由 Lead 维护；[START-HERE.md](../plans/START-HERE.md) 是新对话一页入口。新对话按 [06 规范](06-session-startup-and-handoff.md) 开工与收工。

任务卡：`docs/plans/TASK-<scope>-<NN>.md` 或在计划内表格定义，字段：

| 字段 | 说明 |
| --- | --- |
| 任务 ID | 如 `TASK-GW-01` |
| 目标 | 一句话可验收的结果 |
| 输入 | 必读文档、上游目录、可用数据 |
| 允许写的路径 | 白名单；其余只读 |
| 产出 | 具体文件/命令/报告 |
| 验收标准 | 可检查的条件（测试通过、链接可点、字段齐全） |
| 依赖/并行 | 依赖哪些任务；能否并行 |
| 负责人/状态 | Agent 名或角色；todo/doing/done/blocked（阻塞时写原因） |

## 6. 写作要求

- 中文正文；代码标识符、命令、日志保持原文。
- 结论先行；表格用于对比与清单；不写空泛形容。
- 引用文件用相对 Markdown 链接；引用外部资料给出来源 URL 与访问日期。
- 事实与推测分开；未验证的内容标注“未验证/待实测”。
- 不把真实密钥、个人敏感信息写入文档。
- 交接记录、STATUS、任务卡同样不写密钥、个人信息、用户素材原文。
