# TASK-ICON-01 应用图标设计

- 状态：closed（**用户 2027-01-01 提供了最终图标两版**：`派蒙的冒险笔记-图标-赛璐璐与铜版俏皮.zip`，放在仓库根；本卡 A–D 四方案设计稿**未采用**，保留为历史参考。最终图标已按 `assets/icons/` 接入 Android / Windows / 网页 favicon / README）
- 日期：2027-01-01
- 负责人：Lead
- 关联：[规范 07 §6 UI 审批 Gate](../standards/07-brand-and-release.md)、[UI 总体方案 §6.4 图标与插画](../design/ui-overall/README.md)、[品牌与发布规范 §1](../standards/07-brand-and-release.md)

## 目标

为「派蒙的冒险笔记」设计一套原创应用图标：给出可审批的效果图与 SVG 源文件，覆盖 Android 启动图标、Windows 程序图标与托盘、网页 favicon、GitHub 头像四类用途。审批通过后再按批准方案导出各尺寸 PNG / ICO / 自适应图标资源并接入各端。

## 输入

- 必读：`AGENTS.md`（硬规则 11、12、17）、规范 07、规范 04 §6、UI 总体方案 §6.1 / §6.4、design-tokens v0.1 §1 / §4。
- 现有品牌资产（只读）：`website/index.html` 导航栏金色五角星描边（第 243–246 行）与 hero 星图插画（第 279–365 行）；`desktop/src/icon.rs` 程序化托盘图标（深蓝圆盘 + 四角星）。
- 环境：本机 Edge 无头 + Node 26 内置 `fetch` / `WebSocket`（与 `docs/design/ui-p0/_build/capture.mjs` 同一套，零新增依赖）；`.venv` Python 3.12。

## 允许写的路径

- `docs/design/icon/**`（设计稿、SVG 源、效果图板、构建与截图脚本）
- `docs/plans/TASK-ICON-01.md`（本卡）
- `docs/plans/STATUS.md`、`CHANGELOG.md`（仅 Lead 汇总时更新交接日志与条目）

其余只读。**不改** `website/`、根 `index.html`、`android/`、`desktop/`、`clients/`、`server/`、`shared/`、`docs/standards/`、`docs/design/ui-overall/`、`docs/design/ui-p0/`、`docs/design/ui-concepts/`。

## 产出

| 产出 | 路径 |
| --- | --- |
| 设计说明（方案对比、取舍、待审批问题、自检记录） | `docs/design/icon/README.md` |
| 效果图板（自包含 HTML：内联 SVG，无脚本、无外链、无图片文件） | `docs/design/icon/icon-board.html` |
| 效果图板截图 | `docs/design/icon/icon-board.png` |
| SVG 源（每方案 4 变体 + 共用背景层） | `docs/design/icon/svg/*.svg` |
| 生成脚本（可复现 SVG 与 HTML） | `docs/design/icon/_build/build_icons.py` |
| 截图脚本（Edge 无头整页截图） | `docs/design/icon/_build/capture.mjs` |

## 验收标准

1. 四个方案均为原创几何与贝塞尔路径；**不含任何角色形象**、官方素材、外部字体、图标库、CDN 或网络资源。
2. 用色只取设计 token（`--gold` / `--gold-deep` / `--sky` / `--violet` / `--ink` / `--bg-0..2`），不新增主色。
3. 每个方案给出完整版、32px 以下小尺寸简化版、Android 自适应前景层、单色版四种变体；图形关键内容落在自适应图标安全区（108dp 画布中心 66dp 直径圆）内。
4. 效果图板在同一页展示 256 / 128 / 64 / 48 / 32 / 24 / 16 实际尺寸、深浅底对照、Android 三种裁切与安全区、单色版；截图可打开、尺寸正确。
5. 目视复核：16px 与 32px 下主体图形可辨认；逐张记录结论。
6. 脚本可复现：在仓库根目录重跑生成与截图命令，产出与本轮一致。
7. 未创建 commit / push；未改生产代码与网页。

## 依赖 / 并行

- 依赖：无。可与 S3 其它任务并行；本卡只读现有资产。
- 后续（**不在本卡范围**，审批通过后另立任务）：导出 PNG（512 / 256 / 192 / 128 / 64 / 48 / 32 / 16）、ICO（16 / 32 / 48 / 256）、Android 自适应图标资源（`mipmap-anydpi-v26` 前景/背景 + 传统 `mipmap-*` PNG）、网页 favicon 接入、`desktop/src/icon.rs` 托盘图标改用批准方案（替换前保留原程序化图标以便回滚）。

## 负责人 / 状态

| 阶段 | 负责人 | 状态 |
| --- | --- | --- |
| 设计稿与效果图 | Lead | doing |
| 用户审批 | 用户 | todo |
| 导出与接入 | Lead（审批通过后另立任务） | todo |

## 执行记录

- 2027-01-01 建卡；开工自检 `tools/check_env.py` 通过 12 / 警告 1（工作区 87 项未提交改动，均为 S3 既有改动，本轮不覆盖、不回滚）/ 失败 0。
- 2027-01-01 设计稿完成：4 方案 × 4 变体 + 共用自适应背景层 = 17 个 SVG；效果图板 `icon-board.html`（148 个内联 SVG、无脚本、无外链、无重复 id）；整页与 9 张分区截图；设计说明 `README.md`（含 5 条待审批问题）。目视复核通过，细节见 [设计说明 §5](../design/icon/README.md)。
- 2027-01-01 状态 → **review（待用户审批）**。导出与接入不在本卡范围，审批通过后另立任务。
- 2027-01-01 用户提供最终图标（生图模型原创同人风格两版：`cel-shading-curious` 赛璐璐·好奇、`engraving-wink` 铜版·俏皮，各含 16–1024 PNG、favicon.ico、圆角方形版与 2048 母版，README 见 zip 内）；本卡 A–D 设计稿未采用。接入记录见 STATUS「2027-01-01 应用图标接入」与 `assets/icons/README.md`；主图标选 `cel-shading-curious`（小尺寸更易辨认），`engraving-wink` 作为备选留存仓库。zip 原件保留在仓库根（未纳入 git）。
