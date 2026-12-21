# 派蒙的冒险笔记

**Paimon's Adventure Notes** · 发布者：**提瓦特闪光** · 开源许可：[MIT](LICENSE)

把整页试卷、手写题干和公式题自动切题、识别、校对后，挂到可生长的知识树上，完成同类题聚组、错因诊断、间隔复习与错题打印。

> **声明**：本项目为个人非商业开源项目，**与原神、米哈游及其关联公司无关**。“派蒙”等名称仅用于同人风格的项目命名；本项目不使用官方图片、Logo、角色立绘、音乐或其他官方素材，也不冒充官方。

- 项目主页（GitHub Pages）：https://shenqidehu.github.io/paimon-adventure-notes/
- 源码仓库：https://github.com/shenqidehu/paimon-adventure-notes
- 发布方式：**默认只在 GitHub 发布完整源码与构建，不上任何应用商城**（除非另有说明）。

## 当前状态（2026-12-22）

- **项目规范**：`AGENTS.md` + `docs/standards/`（目录与命名、文档与版本、工程、安全与隐私、多 Agent 协作、品牌与发布）。
- **品牌与许可**：项目名“派蒙的冒险笔记”、发布者“提瓦特闪光”、项目本体 MIT；需求增补见 [requirements-v1.2.md](docs/product/requirements-v1.2.md)。
- **介绍网页**：设计稿 v0.1 于 2026-12-21 获用户审批通过；正式版已发布到 GitHub 与 GitHub Pages（入口为仓库根目录 `index.html`，与 [website/index.html](website/index.html) 同步）。
- **反代模块不在本仓库**：反代模块已独立为**私有仓库**（私人自用，不对外公开），并完成独立 Android App（用户 2026-12-22 反馈真机验证成功）；其接口契约、上游适配代码、上游调研、验证资料、实现细节与素材均不在本仓库，**不随本体仓库发布**；本仓库不包含任何反代代码或上游逆向资料。本体只保留抽象的“可插拔 AI 接口”设计。
- **软件与硬件时间表**：软件部分现在可开工；打印机硬件 **2027-01-25 后**才开工。首期覆盖数学、物理；其他科目后期适配。
- **实际进度（2026-12-22）**：2026-12-21/22 的开发投入在独立反代 Android App（私有仓库）；**本体软件 `server/`、`android/`、`desktop/`、`firmware/` 仍未开工，为占位 README**。下一步本体优先做服务端契约与骨架、Android 录入原型、真实试卷评测（待 5·3 扫描件）、知识树样张与打印软件预备。
- **当前仓库内容**：规范、产品需求与路线图、课标研究摘要、介绍网页、文档索引；`server/`、`android/`、`desktop/`、`firmware/` 为后续模块占位。用户上传素材与课标原始文件仅本地保留，不入库。
- **文档**：2026-12-22 完成本体与反代模块文档全量更新；记录见 [CHANGELOG.md](CHANGELOG.md) 与 [PLAN-20261222-全量文档更新.md](docs/plans/PLAN-20261222-全量文档更新.md)。

## 产品要点

- **整页切题与校对**：整页试卷/练习册拍照自动切题；切题框可拖动、合并、拆分；手写/批改痕迹擦除；原图永久对照；公式转 LaTeX 实时预览；手写批注/解题过程单独识别。
- **会生长的知识树**：课标主干 + 教材章节映射 + 5·3 题型叶子；知识点挂题型模型、素养标签、前置与易混关联、典型例题/易错点/考频/难度；AI 只提议，人工审核入树，人可直接编辑。
- **同类题体系**：按知识点 + 题型模型聚组，自动选典型例题、变式题与我的错题；跨章节同源关联。
- **错因、复习与变式**：错因诊断、薄弱点报告、按知识点随机抽题 + 间隔重复、遮答案重做、AI 生成同类变式题（人工审核入库）、网络题源接口预留。
- **题库与共享**：服务端总题库 + 客户端本地按账户保存 + 选择性上传 + 共享（指定用户/组/公共）。
- **打印**：自研 58mm 便携热敏打印机（电池 + BLE，2027-01-25 后开工）；A4 错题册走现有普通打印机；题卡带二维码回 App；规划手机断联后经局域网服务端或云端 API 完成 OCR 与基础错题打印。
- **AI 接口**：本体通过 OpenAI 兼容接口调用独立 AI 网关；网关可独立部署与替换，不随本仓库发布。

## 目录结构

```text
Q1/
├── AGENTS.md / README.md / CHANGELOG.md / LICENSE（MIT）
├── index.html                  # GitHub Pages 入口（与 website/index.html 同步）
├── .gitignore / .editorconfig
├── docs/
│   ├── standards/              # 规范：目录命名、文档版本、工程、安全隐私、多 Agent、品牌与发布
│   ├── product/                # 需求 v1.1（公开版）、增补 v1.2、路线图 v1.1、课标研究摘要
│   ├── architecture/           # 本体架构总览
│   ├── plans/                  # 阶段计划与任务卡
│   └── research/               # 公开调研；intake/ 与 sources/ 仅本地且不入库
├── website/                    # 介绍网页源码、README、preview/ 效果图
├── shared/                     # 本体跨模块契约（后续）
├── server/ android/ desktop/ firmware/   # 后续模块（当前占位 README）
├── tools/                      # check_links.py、research/kebiao/ 课标脚本
└── .tools/ .cache/ .dsh-highres-vision/  # 本地缓存（不入库）
```

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 项目级硬规则：目录、密钥、时间边界、多 Agent、UI 审批、品牌声明、发布范围 |
| [docs/standards/README.md](docs/standards/README.md) | 规范总览 |
| [docs/product/requirements-v1.1.md](docs/product/requirements-v1.1.md) | 需求规格 v1.1（公开版） |
| [docs/product/requirements-v1.2.md](docs/product/requirements-v1.2.md) | 需求增补 v1.2：品牌、MIT、发布渠道、声明、反代独立仓库 |
| [docs/product/roadmap-v1.1.md](docs/product/roadmap-v1.1.md) | 路线图（公开版）：时间表、技术路线、题库模型、打印方案、BOM |
| [docs/product/research-kebiao-53-v1.1.md](docs/product/research-kebiao-53-v1.1.md) | 数学/物理课标要点与知识树映射（不含教辅电子版链接） |
| [docs/architecture/overview.md](docs/architecture/overview.md) | 本体架构总览 |
| [docs/standards/07-brand-and-release.md](docs/standards/07-brand-and-release.md) | 品牌、声明、MIT、GitHub 发布、Pages、UI 审批 |
| [website/README.md](website/README.md) | 介绍网页说明与已审批效果图 |
| [CHANGELOG.md](CHANGELOG.md) | 变更日志 |

## 开源许可

项目本体采用 [MIT License](LICENSE)（Copyright (c) 2026 提瓦特闪光）。第三方依赖各自保留其许可；本仓库不包含任何上游反代源码、账号数据或未授权素材。
