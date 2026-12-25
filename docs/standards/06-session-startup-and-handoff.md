# 06 新会话开工与交接规范

> 目的：任何新对话、新 Agent 或上下文压缩之后，不靠旧对话记忆，只靠仓库文件就能接续工作。与 [AGENTS.md](../../AGENTS.md) 冲突时以 AGENTS.md 为准；本规范由 Lead 维护。

## 1. 新对话第一轮必读顺序

1. [AGENTS.md](../../AGENTS.md)：硬规则、时间边界、发布范围。
2. [STATUS.md](../plans/STATUS.md)：当前阶段、任务看板、环境事实、未决问题、交接日志——**唯一进度事实来源**。
3. [START-HERE.md](../plans/START-HERE.md)：一页开工入口（2026-12-31 第一周收口后当前指向第二周 2027-01-01～01-07）。
4. 当前任务卡（如第二周任务卡 `TASK-S1-W2-01.md`，待建；第一周 [TASK-S1-D1.md](../plans/TASK-S1-D1.md)～[TASK-S1-D7.md](../plans/TASK-S1-D7.md) 已完成留档）与所属阶段计划（[PLAN-20261225-正式开工.md](../plans/PLAN-20261225-正式开工.md)）。
5. [规范总览](README.md) 与任务相关规范（至少 03、04、05）。
6. 任务卡“输入”列出的契约/架构章节；不需要一次读完所有产品文档。

读完先做第 2 节自检，再领取任务；不要凭旧对话里的“我记得已经改过”直接开工。

> 当前状态（2026-12-31）：S1 第一周（2026-12-25～12-31）D1～D7 已完成并推送 `origin main`（`0a5b030`/`dd1580e`），全量 `2533 passed`；START-HERE 当前指向第二周，第一周周报见 [WEEK1-REPORT-20261231.md](../plans/WEEK1-REPORT-20261231.md)，进度以 [STATUS.md](../plans/STATUS.md) 为准。

## 2. 开工自检

```powershell
git status --short
git log --oneline -3
.\.venv\Scripts\python.exe tools/check_env.py
python tools/check_links.py
```

- 工作区有未提交改动：先 `git diff --stat` 判断是否上一轮遗留，**不覆盖、不回滚**，记入 STATUS 的“未决问题”。
- 环境缺依赖：按 START-HERE 的说明处理；不装全局包，不改系统 Python。
- 自检失败不跳过：先修复环境或换可行路径；无法解决时写入 STATUS 并标 `blocked`，不假装通过。

## 3. 状态与任务领取

- 进度以 [STATUS.md](../plans/STATUS.md) + `git log` + 任务卡状态为准；三者与旧摘要冲突时，以仓库文件与命令输出为准。
- 只领取 STATUS“下一步”或任务卡中 `todo`/`doing` 的任务。开工前把任务卡状态改为 `doing`；完成后改为 `done` 并写验证结果。
- 没有任务卡的任务，先由 Lead 建卡（字段按 [02 规范](02-documentation-and-versioning.md) 第 5 节），不直接开工。
- 子 Agent 不直接改 `STATUS.md`，由 Lead 汇总；子 Agent 在自己的任务卡或交接中写结果。

## 4. 工作过程中的记录

- 每完成一个可验收单元：跑验证 → 更新任务卡状态与验证记录 → 更新 STATUS（任务看板、下一步、未决问题）→ 更新 [CHANGELOG.md](../../CHANGELOG.md)（用户可见变更）。
- 一轮结束仍有半成品时，必须写清：改了哪些文件、已完成什么、未完成什么、下一条命令是什么。不留“进行中”给下一轮猜。
- 发现规范/契约冲突：停止写入冲突文件，在 STATUS“未决问题”记录，由 Lead 裁决；子 Agent 不自行改规范。

## 5. 收工交接（每轮结束前必做）

更新 [STATUS.md](../plans/STATUS.md) 的“交接日志”（最新在上），包含：

| 字段 | 要求 |
| --- | --- |
| 日期 / 执行者 / 任务 ID | 如 `2026-12-25 / Lead / TASK-S1-D1-01` |
| 完成摘要 | 2–5 句，做了什么、结论是什么 |
| 产出文件 | 新增/修改的路径清单 |
| 验证 | 命令与真实结果（通过/失败数量），不含密钥 |
| 未决问题与风险 | 阻塞、待裁决、未验证项；没有就写“无” |
| 下一步 | 具体到任务 ID 或命令 |
| 环境变化 | 新装依赖、版本变化、数据迁移；没有就写“无” |

跨天阶段或跨模块交付，另写 `docs/plans/HANDOFF-YYYYMMDD-<topic>.md`，正文用 [05 规范](05-multi-agent-collaboration.md) 第 5 节的交接格式，STATUS 里链接它。小任务只在 STATUS 记录即可。

## 6. 上下文压缩或新对话恢复

1. 重读 AGENTS.md、STATUS.md、START-HERE.md、当前任务卡。
2. `git status --short` 与 `git log --oneline -5` 核对实际状态。
3. 看 STATUS 最新一条交接日志的“下一步”，从那里继续。
4. 摘要里提到的文件改动，以 `git diff` / 文件内容为准；不确定的先只读核对。

## 7. 新会话自检清单

- [ ] 已读 AGENTS.md、STATUS.md、START-HERE.md、当前任务卡
- [ ] 已运行 `tools/check_env.py` 与 `tools/check_links.py`
- [ ] 已核对 git 状态与最新提交
- [ ] 已把领取的任务卡状态改为 `doing`
- [ ] 结束前已更新任务卡状态与 STATUS 交接日志
- [ ] 未创建 commit/push（除非用户明确要求）

## 8. 禁止

- 不凭旧对话记忆改文件；不跳过验证汇报“已完成”。
- 不把密钥、个人信息、用户素材写进 STATUS、任务卡或交接记录。
- 不覆盖或回滚上一轮未提交的改动。
- 不在未更新 STATUS 的情况下结束一轮工作。
- 不把“建议”直接变成跨范围改动；额外发现写进交接，由 Lead 决定是否建新卡。
