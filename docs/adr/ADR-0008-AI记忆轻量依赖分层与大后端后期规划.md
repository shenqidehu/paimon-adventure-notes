# ADR-0008 AI 记忆轻量依赖分层与大后端后期规划

- 状态：accepted
- 日期：2026-12-24
- 实现状态（2026-12-31，S1 第一周）：仅契约与表骨架——已落 `memory_item` Schema 与 `memories`、`memory_settings`（默认行 `id=1`）、`memories_fts`（FTS5 外部内容表 trigram + `memories_ai`/`memories_ad`/`memories_au` 3 触发器）等 AI 8 表；未装 Mem0/LangMem，无 `MemoryStore`/`MemoryProvider` 实现、无写入确认/检索/删除接口；完整记忆功能自 S3 起。见 [STATUS](../plans/STATUS.md) 与 [第一周周报](../plans/WEEK1-REPORT-20261231.md)。
- 决策者：用户 / Lead
- 关联：[需求 v1.5](../product/requirements-v1.5.md) FR-31、[设计方案 v0.5](../product/design-proposal-v0.5.md) 13.4–13.5、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 5.9.3–5.9.4、[AI 契约草案](../../shared/contracts-ai-v3.md)

## 背景

用户要求评估 LangMem 与 Mem0 OSS，在合理范围内添加依赖但只取轻量应用；记忆功能的大后端加入后期版本规划。项目是单机 Windows 服务端（FastAPI + SQLite WAL，≤10 人），核心原则是不引入重依赖。

## 备选方案

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 直接默认接入 Mem0 自托管 server | 功能完整 | 需 Postgres+pgvector/向量库/多组件，违背单机轻量 | 否（列入 V4 远期评估） |
| 默认引入 LangMem 全包 | 记忆提取/提示词优化现成 | 依赖带入 LangChain/LangGraph/LangSmith/Anthropic 等，较重 | 否（仅可选 extra 离线评估） |
| 自建轻量 MemoryStore + 可选轻量适配 | 零额外服务、可控、可编辑/删除/审计 | 需自己实现提取/检索/注入逻辑 | 采用 |

## 决策

1. 默认核心：自建 `MemoryStore`（SQLite 表 + FTS5，预留可选向量/embedding），零额外重依赖；`MemoryProvider` 统一接口 `add/search/update/delete/list/clear`。
2. 可选 extra `memory-mem0`：Mem0 OSS（Apache-2.0）**库模式** `Memory.from_config`——本地嵌入式 Qdrant + SQLite history + OpenAI 兼容 LLM/embedding（可配 Ollama）；关闭 `MEM0_TELEMETRY=false`；嵌入式 Qdrant 单进程独占锁，仅单进程 FastAPI；不启用 Mem0 self-hosted server、Postgres+pgvector、图数据库。
3. 可选 extra `memory-langmem`：LangMem（MIT）只取 functional primitives（`create_memory_manager`、`create_prompt_optimizer` 等，不读写数据库、不依赖特定存储），用于离线记忆提取评估/提示词优化候选；不启用 LangGraph BaseStore/runtime/平台；包依赖较重，默认不装、不进运行时记忆后端。
4. 核心安装不包含 `mem0ai`/`langmem`；依赖写入 `pyproject.toml` optional extras，实现时锁定版本并记录理由；评估安装体积、许可、遥测、单进程限制、中文记忆提取质量。
5. **大后端列入 V4 远期版本规划**：Mem0 self-hosted server/Postgres+pgvector、Graphiti（Zep）+ Neo4j/FalkorDB、Letta、Memobase 等；触发条件：单机 SQLite/FTS5 不足、记忆规模/多租户/图谱关系需求；届时单独 ADR 评估许可、依赖、部署、隐私与迁移，不默认引入。
6. 记忆写入默认需用户确认（可配置自动保存/关闭）；可编辑/删除/清空/导出；删除同步索引；按账号隔离；管理员默认不读他人原文。

## 后果

- 正面：核心保持单机轻量；需要时可显式安装 Mem0/LangMem 轻量用法；大后端有明确后期规划与触发条件。
- 负面：内置记忆的语义检索/自动提取能力需自建；Mem0/LangMem 适配需额外测试与依赖评估；未来迁移大后端需设计。
- 后续：S1 契约/表骨架；S3 内置记忆基础；V3.3 记忆策略/审计；V3.4 评估 extras；V4 按触发条件评估大后端。
