# S1 验收报告（内容底座，2026-12-25 ～ 2026-12-29 实际三周收口）

- 状态：`final`（S1 第三周收口；计划窗口 2026-12-25～2027-01-13，实际 2026-12-25 开工、2026-12-29 完成三周任务；**2026-12-30 注记：S2 样板范围再缩为物理选必一第一、二章，见 [TASK-S2-01.md](TASK-S2-01.md) 与 [规范 08](../standards/08-content-processing-format.md)；本报告 S1 结论不变**）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 7 节 S1 验收标准、[第三周任务卡](TASK-S1-W3-01.md)、[第二周周报](WEEK2-REPORT.md)、[第一周周报](WEEK1-REPORT-20261231.md)、[S2 准备清单](S2-PREP.md)、[STATUS](STATUS.md)

## 1. 结论

S1 内容底座（三周）完成：**迁移 0001～0004（31 表）、59 个 HTTP 操作、离线测试全量通过、静态 OpenAPI 与运行时一致（59 操作 + 统一 422 `ErrorResponse`）、备份/恢复工具与演练通过、P1 评测脚本与黄金样例骨架就绪、S2 准备清单已出**。真实物理选必一第一、二章样板（264 题 + 5 张题目图像 + 645 出处 + 141 节点 + 139 边 + 264 审计）已导入本地个人库（仅本地、gitignore、不入库）。客户端/Android/Windows 界面未开工（S3 起）；UI 概念稿（minimax-m4 子代理产出 5 版）在 `docs/design/ui-concepts/` 保留为历史参考；UI 总体方案（`docs/design/ui-overall/`）已于 2026-12-30 23:26 经用户审核通过。S1 验收标准 10 项全部满足（见第 2 节）。

## 2. S1 验收标准对照（开工计划第 7 节）

| # | 标准 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | `shared/` 契约（JSON Schema/OpenAPI）首批落地并通过校验测试 | **done** | 12 个 JSON Schema（基础 7 + AI 5，Draft 2020-12）+ 静态 `shared/openapi/q1-server-v1.yaml`（OpenAPI 3.1.0，41 paths / **59 operations** / 102 schemas + 1 response（NotFound），与运行时 `create_app().openapi()` 的 paths×methods、operationId、tags 一致；55 个 422 全部引用 `ErrorResponse`，无 `HTTPValidationError`）+ `shared/import-templates/manifest.schema.json` + 物理/数学教学路径样板；测试 `test_contracts.py` 60 条 + `test_week3_contracts.py` 31 条 |
| 2 | FastAPI 服务可启动，`/api/v1/health`、`/api/v1/capabilities` 正常 | **done** | `test_health.py` 52 条；真实 uvicorn 启动在 D1 已验证；`/openapi.json` 200 且 59 操作 |
| 3 | SQLite WAL + 迁移可回滚；外键/索引/约束生效 | **done** | 迁移 `0001_init`→`0002_business_core`（业务 10 表 + 22 索引）→`0003_ai_skeleton`（AI 8 表 + `memories_fts` + 3 触发器 + 6 索引）→`0004_week2_pipeline`（6 表 + 13 索引）；默认注册表 apply `[1,2,3,4]` 共 31 表、回滚 `4/3/2/1/None`、`PRAGMA foreign_key_check` 空、`integrity_check` ok；`test_db.py` 17 + `test_db_business.py` 360 + `test_db_ai.py` 33 + `test_week1_acceptance.py` 10 |
| 4 | 出处簿、知识库、题库、把关台、任务队列 API 与离线测试通过 | **done** | 五组业务 API 35 操作 + 第二周新增账户/会话 4、录入管线与资产 14、教学路径配置 6，合计 **59**；`test_sources_api.py` 266、`test_knowledge_api.py` 495、`test_questions_api.py` 489、`test_reviews_api.py` 413、`test_jobs.py` 366、`test_auth.py` 95、`test_ingest_api.py` 50、`test_teaching_paths.py` 39 |
| 5 | 录入管线（上传→识别/校对→打标→审核）接口走通；教学路径可配置 | **done** | `app/storage.py` 内容寻址（`sha256/<前2位>/<sha256>`）、`app/ingest/recognizers.py` 可插拔 MockRecognizer、`app/ingest/handlers.py`、`api/ingest.py` 14 路由、`submit_item` 单事务建题 pending_review + 审计；`api/teaching_paths.py` 6 路由 + 物理/数学样板 JSON；`test_week2_acceptance.py` 7 条全链路（上传→mock 识别→校对/打标→提交→审核 approved→发布可见）；`test_import_package.py` 57 条 |
| 6 | 备份/恢复演练通过 | **done** | `server/app/backup.py`（`create_backup`/`verify_backup`/`restore_backup`/`drill_backup`，格式 `q1-backup-v1`）、`tools/backup_restore.py`（backup/verify/restore/drill CLI）、`test_backup_restore.py` 21 条、`test_week3_acceptance.py` 3 条（示例数据入库→审核→发布→备份→恢复→恢复库可读；篡改包拒绝与回滚；drill 只读源）；真实本地库只读演练见第 5 节 |
| 7 | `python tools/check_links.py` 通过；仓库无密钥/个人信息/未授权素材 | **通过** | `check_links` 见第 8 节；`md_check` 0 issues；推送/提交前敏感扫描无真实密钥、无 corpus 真实实体 id/题干片段/图像字节、无本机绝对路径进入公开改动；`corpus/`、`tools/data_prep/`、`server/data/` 均 gitignore、仅本地 |
| 8 | 开工前自检通过（`tools/check_env.py`、`tools/check_links.py`）；每轮交接记录在 STATUS | **done** | 每次开工/收尾实测 `check_env`（通过 12–13 / 警告 0–1（未提交改动，预期）/ 失败 0）；STATUS 第 6 节按轮次记录交接日志（D1～D7、W2-01、第二章导入 + 网页 v0.4、第三周） |
| 9 | 形成 S1 验收报告与 S2 开工清单 | **done** | 本报告 + [S2-PREP.md](S2-PREP.md)（物理选必一本地文件样板：主书/答案册/疑难破/增分测评卷；评分细则/题型卡、真实评测素材缺口与排期；2026-12-29 用户调整后数学平面向量移出一阶段样板；**2026-12-30 再调整：S2 样板缩为物理选必一第一、二章，第三、四章、疑难破、增分测评卷移出 S2；任务卡 [TASK-S2-01.md](TASK-S2-01.md)、处理标准格式 [规范 08](../standards/08-content-processing-format.md) 已出**） |
| 10 | AI 配置/提示词/记忆/项目级基线契约与表骨架迁移/校验测试通过（不实现完整功能） | **done（S1 范围）** | 5 个 AI Schema（`ai_provider_config`、`model_route`、`prompt_template`、`memory_item`、`ai_baseline_package`）+ `0003_ai_skeleton`（`ai_providers`、`ai_model_routes`、`prompt_templates`、`prompt_versions`、`memories`、`memory_settings`、`ai_baselines`、`ai_usage_logs` + `memories_fts` FTS5 trigram + 3 触发器 + `memory_settings` 默认行 + 6 索引）；`ai_providers` 无明文 `api_key` 列；`test_db_ai.py` 33 条 + `test_contracts.py` 60 条；未实现后台/自动提取/基线加载（S3 起，遗留见第 9 节） |

## 3. 三周交付概览

| 周 | 任务卡 | 交付 | 测试增量 |
| --- | --- | --- | --- |
| 第一周（2026-12-25～12-31） | [TASK-S1-D1](TASK-S1-D1.md)～[D7](TASK-S1-D7.md) | 包骨架与 FastAPI 最小可运行；迁移 0001～0003（25 表）；12 JSON Schema + OpenAPI 骨架；出处簿/知识库/题库/把关台/任务队列 35 个 HTTP 操作；asyncio `JobWorker`；周报 | 2533 |
| 第二周（计划 2027-01-01～07，实际 2026-12-27～28） | [TASK-S1-W2-01](TASK-S1-W2-01.md) | 账户/会话（scrypt + Bearer，4 路由）；把关台写路由换 Bearer、三实体 PATCH 收紧 `status`；录入管线（内容寻址资产 + 批次/页面/条目 + MockRecognizer + 校对/打标 + 提交审核，14 路由）；教学路径配置（6 路由 + 物理/数学样板）；导入模板（JSON 纯文本 + 题目图像）、校验脚本、通用导入器（`--rehash`）与自建示例包；迁移 0004（6 表，共 31 表）；真实第一章 157 题 + 第二章 107 题导入本地个人库；周报；`verifier-w2` 独立复核 336 项 0 失败 | +280（含既有测试 +32）→ 2813 |
| 第三周（计划 2027-01-08～13，实际 2026-12-29） | [TASK-S1-W3-01](TASK-S1-W3-01.md) | 备份/恢复工具与 CLI（`q1-backup-v1`）；静态 OpenAPI 59 操作 + 统一 422 `ErrorResponse`（`tools/gen_openapi.py` 可重生成/校验）；`manifest.schema.json` 纳入契约测试；`contracts-v3.md` 顶部实现状态注记；P1 评测脚本 + 自建黄金样例（3 case/5 题）；S1 验收演练测试 3 条 + 真实库只读备份/恢复演练；本报告 + S2 准备清单；UI 概念稿（minimax-m4 子代理，独立进行） | +81（backup 21、week3_contracts 31、eval_p1 26、week3_acceptance 3）→ **2894** |

- 第二周后的提交：`0854808`（第二周收口 + 第二章 107 题导入记录 + 网页 v0.4 文案）与 `53da504`（推送记录），已推送 `origin main`；第三周改动**未提交、未推送**（硬规则：不自动 commit/push；待用户明确要求）。
- 介绍网页 v0.4 文案同步（2026-12-28，用户“不大改 UI，无需审核”）：只改 3 处文字节点，星空 UI 沿用 v0.1；GitHub Pages 线上已验证。

## 4. 数据资产现状（本地个人库）

- `server/data/q1.db` + `server/data/files`（均 gitignore、仅本地、不入库、不对外分发）：questions **264**（全 approved：choice 195 / experiment 19 / fill_blank 2 / solution 48）、knowledge_nodes **141**（全 normal，volume 均「人教版 选择性必修第一册」）、knowledge_edges **139**（全 contains）、sources **645**（全 approved、`local_only`）、audit_logs **264**（全 approve）、figures **5**、assets **5**（5 个 blob 哈希/大小一致）；`content_hash` 均为现行 D5 口径且无重复；`PRAGMA foreign_key_check` 空、`integrity_check` ok。第一章 157 题（2026-12-28 00:16）+ 第二章 107 题（00:50 左右）；两章 `--rehash` 重算旧口径哈希 157 + 107。
- 教学路径：物理样板（必修三 skip、选必一 normal、选必二 pending）与数学样板 JSON 已入库 `shared/samples/teaching-paths/`；本地库节点全 normal（选必一规则即 normal）；必修三/选必二节点与 prerequisite 关系待 S2 补。
- 出处/许可/审核口径：第一章第 1 讲 `reviewed_by=user`，其余 `lead-qa`（用户授权）；第二章 `lead-qa`；不伪称用户逐题审核。公开仓库不含用户上传数据的任何内容。

## 5. 备份/恢复演练记录（2026-12-29）

- **示例数据全链路（`test_week3_acceptance.py`，3 passed）**：示例包导入临时库（sources 3 / nodes 4 / edges 3 / questions 3 / assets 1 / figures 1）→ member 提交 + admin 审核 approved → `create_backup` → `verify_backup` → `restore_backup` 到新目录 → 恢复库计数/完整性/外键一致、`GET /questions?status=approved` 可见、figure + content_url 200 且字节一致；篡改 blob 的备份 `verify_backup` 拒绝（`CHECKSUM_MISMATCH` 类）、`force=True` 恢复失败后原目标哈希不变；`TARGET_EXISTS` 不写目标；`drill_backup` 源库/源资产哈希不变。
- **真实本地库只读演练（Lead，`.cache/w3_drill/real-run/`）**：`tools/backup_restore.py drill --db server/data/q1.db --files-dir server/data/files --work-dir .cache/w3_drill/real-run` → `ok: true`；manifest：`format=q1-backup-v1`、`db sha256=1761284a1970b577…`、`size_bytes=4132864`、`files=5`、`counts={assets:5, figures:5, questions:264, sources:645, knowledge_nodes:141, knowledge_edges:139, audit_logs:264, jobs:0, users:0}`；checks：`integrity_check=ok`、`foreign_key_check=ok`、`schema_migrations=[1,2,3,4]`、`db_sha256_matches_manifest=True`、`counts_match_source=True`、`counts_match_manifest=True`、`blobs_verified=5`、`blobs_match_manifest=True`、`source_unchanged=True`。
- 恢复库（`.cache/w3_drill/real-run/restored/q1.db` + `files/`）只读检查：sources 645 / knowledge_nodes 141 / knowledge_edges 139 / questions 264（全 approved）/ audit_logs 264 / figures 5 / assets 5；`PRAGMA foreign_key_check` 空、`integrity_check` ok；5 个 blob 重算哈希全部匹配；用 TestClient 指向恢复库：`GET /questions?status=approved&limit=200` 两页 200+64=264、`GET /knowledge-nodes?limit=200` 141、`GET /knowledge-edges?limit=200` 139、5 个 figure + content_url 全部 200（字节大小 45870/20922/30542/36007/32244）。
- 源库未被修改：`server/data/q1.db` SHA-256 `531c1ba9f8d59384…` 前后一致、`server/data/files` 5 个 blob 哈希不变；只读打开 WAL 库时 SQLite 生成 0 字节 `q1.db-wal` 与 32 KB `q1.db-shm` 伴随文件（正常现象，`server/data/` 已 gitignore）。备份 zip 与恢复副本位于 `.cache/w3_drill/real-run/`（本地缓存、不入库）。
- 备注：备份包含整库（含 `users`/`sessions` 的密码哈希/会话摘要，若有账号）与资产文件，属本地灾备包，需本地妥善保管、不入库、不公开分发；当前真实库 `users`/`sessions` 为空。

## 6. 契约与 OpenAPI 现状（第三周）

- `shared/openapi/q1-server-v1.yaml`：41 paths / 59 operations / 102 schemas + 1 response（NotFound）（OpenAPI 3.1.0）；9 组路由：health/capabilities（2）、sources（6）、knowledge-nodes（5）+ knowledge-edges（5）、questions（5）、reviews（7）、jobs（5）、auth（4）、ingest 与资产（14）、teaching-paths（6）。由 `tools/gen_openapi.py` 从运行时 `create_app().openapi()` 生成，`--check` 幂等；路由变更后需重跑。
- 统一 422：`server/app/main.py` 的 `_unify_error_responses()` / `custom_openapi()` 仅改 OpenAPI 文档（不改路由行为）；静态与运行时 55 个 422 全部引用 `#/components/schemas/ErrorResponse`（`error: {code, message, details}`），移除 `HTTPValidationError`/`ValidationError` 组件。health/capabilities/logout/me 无 422。
- `server/pyproject.toml` dev 依赖新增 `pyyaml>=6.0,<7`（契约测试解析 YAML、生成脚本输出 YAML；`.venv` 原已有 6.0.2，显式声明便于独立环境复现）。
- `shared/contracts-v3.md` 顶部新增“实现状态（2026-12-29）”注记（+5 行，含标题与空行）（S1 已实现/未实现），草案 §0～§8 正文未改。
- `shared/import-templates/manifest.schema.json` 元校验通过、示例包 manifest 通过、15 个坏 manifest 被拒；物理/数学教学路径样板通过 `TeachingPathCreate.model_validate` 与 round-trip。
- 已知口径：`GET /api/v1/assets/{asset_id}/content` 运行时 OpenAPI 自动生成的 200 响应为 `application/json` + 空 schema（实际响应为二进制 `Response`）；静态 YAML 为与运行时完全一致沿用；建议后续在路由层补 `response_class=Response`/`application/octet-stream`。

## 7. P1 评测脚本与黄金样例骨架（第三周）

- `shared/samples/eval-p1/`：`README.md`（格式、指标口径、错误码、报告结构、真实素材接入字段映射）+ `cases.jsonl`（3 个自建 case、共 5 题：选择/解答/带公式与手写占位）+ `predictions-mock.jsonl`（与黄金一致）+ `predictions-imperfect.jsonl`（故意错字/LaTeX/答案/手写/擦除/漏切 1 题）。全部自编短题，无真实图片/用户素材。
- `tools/eval_p1.py`（标准库）：按 id 对齐，指标 `cut_count_exact`、`cut_match`、`stem_similarity`、`stem_exact`、`latex_exact`、`answer_exact`、`handwriting_exact`、`erased_exact`；`overall` 为成功评估 case 的 macro 平均；`latency_ms`/`tokens` 总/平均；`thresholds` 与 `passed`（门禁卡 `stem_similarity`、`latex_exact`、`answer_exact` 三项，其余为观测项）；报告只含 id/题号/指标/差异字段名/错误码，不回显题干、答案、LaTeX、手写或 `page_ref` 原文；缺/多/坏预测、重复 id、坏阈值 → errors 并 exit 1；`--self-check` 用黄金样例生成 mock 预测自检满分。
- 实测：mock 预测 exit 0、8 项 overall 全 1.0、passed true、latency 5079 ms、tokens 2097；imperfect 预测 exit 1、passed false（`cut_count_exact 0.666667`、`cut_match 0.833333`、`stem_similarity 0.997268`、`latex_exact/answer_exact/handwriting_exact/erased_exact 0.666667`、`missing_question_nos=[2]`）；`test_eval_p1.py` 26 passed。
- 真实 OCR/多模态评测待素材：真实试卷 3–5 页（切题、OCR、公式 LaTeX、手写、擦除、耗时/token）与人工校对黄金样例待用户提供并脱敏；本卡不接真实模型、不读用户数据。

## 8. 质量门禁（实测）

| 项 | 结果 |
| --- | --- |
| 全量 `pytest server/tests -q` | **2894 passed in 340.98s**（Lead 实测；收集 2894 条 = 2813 + backup_restore 21 + week3_contracts 31 + eval_p1 26 + week3_acceptance 3） |
| `ruff check --no-cache server/app server/tests` | All checks passed!（67 files） |
| `ruff format --check server/app server/tests` | 67 files already formatted |
| `ruff check --config server/pyproject.toml tools/import_template tools/eval_p1.py tools/gen_openapi.py tools/backup_restore.py` | All checks passed!（6 files；`ruff format --check` 6 files already formatted） |
| `tools/gen_openapi.py --check` | OpenAPI check passed（幂等） |
| `tools/eval_p1.py` mock / imperfect | exit 0 全 1.0 / exit 1 passed false |
| 真实库只读备份/恢复演练 | `ok: true`；源库/源资产未改；恢复库 264/141/139/645/264/5/5 与 API 可读 |
| `tools/check_env.py` | 通过 12 / 警告 1（工作区有未提交改动，预期）/ 失败 0 |
| `python tools/check_links.py` / `.cache/md_check.py` | checked 1068 relative links in 86 markdown files（含 `docs/design/ui-concepts/` 与 `S2-PREP.md`）/ markdown files 136 / issues 0 |
| 敏感扫描 | 无真实密钥、无 corpus 真实实体 id/题干片段/图像字节、无本机绝对路径进入公开改动（`server/data`、`corpus/`、`tools/data_prep/` 均 gitignore） |

最终复跑（2026-12-29，Lead）：`pytest server/tests -q` → **2894 passed in 340.98s**（收尾最终复跑 483.70s，2026-12-29 23:47，数量一致）；`ruff check` 通过（server/app + server/tests 67 files；tools 6 files 以 `--config server/pyproject.toml`）；`ruff format --check` 通过；`tools/gen_openapi.py --check` 通过；`tools/check_env.py` 通过 12 / 警告 1（未提交改动，预期）/ 失败 0；`check_links.py` 1098 链接 / 86 文件（收尾后）；`.cache/md_check.py` 136 文件 0 问题。`verifier-w3` 独立复核：**通过（有建议），无必须修复项**——独立脚本 6 个共 **754 项检查 0 失败**（v_backup 282、v_contracts 113、v_eval 99、v_acceptance 91、v_api_restored 55、v_ui_security 114）；全量复跑 **2894 passed in 379.80s**（并行负载下较慢，数量一致）；建议已处理（口径改“102 schemas + 1 response（NotFound）”、`contracts-v3.md` 注记“+5 行，含标题与空行”、本报告数字已填）；复核确认 `website/`、`index.html` 与 HEAD 一致，真实库 sha `531c1ba9…` 未变，第三周文件敏感扫描 0 命中，UI 5 版 HTML 无外链/脚本、preview.png 为真实 PNG。

## 9. 遗留问题与风险（S1 收口汇总）

1. **录入识别为同步 mock**：`recognize_page` 在 `BEGIN IMMEDIATE` 事务内调用识别器并写一条 `jobs` done 记录；真实慢 OCR 应改 queued job + `JobWorker`（`make_ingest_handlers` 已提供入口）；不接真实 AI/OCR。
2. **上传协议**：`POST /assets` 为 raw body + `Content-Type`（非 multipart，未引入 `python-multipart`），最大 20 MiB 可配（`Q1_MAX_UPLOAD_BYTES`，上限 100 MiB），不解析图片宽高。
3. **PATCH `status` 收紧只在 HTTP 层**：`repositories/knowledge.py` 的 `NODE_UPDATABLE_COLUMNS` 与 `repositories/questions.py` 的 `QUESTION_UPDATABLE_COLUMNS` 仍含 `status`（仓储直调可写）；建议后续在仓储层移除并更新相关测试。
4. **认证覆盖范围**：把关台写路由、录入管线写路由、教学路径写路由要求 Bearer；既有 sources/knowledge/questions/jobs 的 CRUD 写接口与资产/图读接口仍公开（S1 本地单机边界）；后续统一收紧时需更新既有测试。
5. **教学路径配置无 status 流转 API**（创建后固定 draft，apply 不检查 status；`is_default` 互斥已实现）；物理样板含 3 条无空格人教版 volume 规则（兼容 D4 口径）；必修三/选必二节点与 prerequisite 关系待 S2 补。
6. **OpenAPI 静态为运行时生成**：路由变更后需重跑 `tools/gen_openapi.py`；`GET /assets/{id}/content` 的 200 自动 schema 为 JSON/空（实际二进制），建议后续补 `response_class`；`manifest.schema.json` 的路径正则不拒绝 `..`（由 `validate_import_package.py` 补足）。
7. **备份/恢复**：`verify_backup` 不强制校验 `questions.original_image_refs` 的 `fig-phy-` 引用（可选宽松）；备份包含整库（含 users/sessions 密码哈希/会话摘要，若有）与资产文件，属本地灾备包需妥善保管、不入库；drill 的 `work_dir/restored` 需为空目录（重跑换目录）；只读打开 WAL 库会产生 0 字节 `-wal` 与 `-shm` 伴随文件（正常）。
8. **P1 评测**：真实 OCR/多模态素材待用户提供并脱敏；门禁只卡 `stem_similarity`/`latex_exact`/`answer_exact`，切题数/手写/擦除为观测项；缺/坏预测不计入 overall，只通过 errors/counts 反映；不接真实模型。
9. **AI 表骨架（S3 前处理）**：`prompt_versions` 发布版本只读保护未实现；可选表 `tool_policies`/`ai_settings` 未建；`seed_memories` 与 `memories.type` 映射待明确；`ai_baselines.signature` 默认 `REPLACE_ME` 须拒绝；JSON 内部结构应用层校验；AI 配置中心/提示词/记忆/基线加载未实现（S3 起）。
10. **基础层遗留**：跨进程首次并发 WAL/迁移竞争（D3 登记；D7 同进程锁已加固）、外部直插坏行读回 500、环/变式链深度上限 1000、`source` 审核版本由审计链维护、`jobs` 无 `available_at`/租约/心跳不保证 exactly-once、`JobResult` 错误脱敏边界、`sleep(0.02)` 时间断言等（详见第一周周报第 6 节与各任务卡）。
11. **内容缺口**：物理选必一第三、四章、疑难破、增分测评卷已按 2026-12-30 用户决定移出 S2（不再作为 S2 验收量；本地文件保留只读，以后另立任务）；数学平面向量已按 2026-12-29 用户决定移出一阶段样板；评分细则（rubric）与题型卡（question_types）当前为空（S2 补：第一、二章全部 solution+experiment 67 题 + 第二章 ≥6 道选择/填空 → ≥73 approved）；`prerequisite` 关系与教材映射/课标依据未补（S2 补锚点节点与边、教学路径）；第一章仅 5 张题目图像（其余文字图意）。
12. **客户端/UI**：Android、Windows 控制中心未开工（S3 起）；`docs/design/ui-concepts/` 5 版概念稿（minimax-m4 子代理）保留为历史参考；**UI 总体方案（`docs/design/ui-overall/`）已于 2026-12-30 23:26 经用户审核通过**，生产界面按批准方案与规范 07 逐批出效果图审批后实现；网页 v0.4 已上线。
13. **测试耗时**：全量约 5～11 分钟（并行任务时更长）；第三方 `StarletteDeprecationWarning` 1 条（不影响）。

## 10. S2 开工清单（摘要，详见 [S2-PREP.md](S2-PREP.md) 与 [TASK-S2-01.md](TASK-S2-01.md)）
- **2026-12-29 用户调整：样板内容改为本地已有的物理选必一文件（主书/答案册/疑难破/增分测评卷）；数学平面向量移出一阶段样板。2026-12-30 用户再调整：S2 样板缩为物理选必一第一、二章（第一章 157 题 + 第二章 107 题 = 264 题）；第三、四章、疑难破、增分测评卷移出 S2，以后另立任务**（详见 [S2-PREP.md](S2-PREP.md)、[TASK-S2-01.md](TASK-S2-01.md) 与 [roadmap v1.4](../product/roadmap-v1.4.md)）。
- **内容处理标准格式**：新增 [规范 08](../standards/08-content-processing-format.md)（q1-content-v1 内容补全包：rubrics/question_types/question_links；G0–G6 流程、校验门禁、验收口径）；模板与自建示例 `shared/import-templates/content-pack-v1/`。
- S2a（2027-01-14～01-27）：S2-A 内容补全包校验器/导入器（`tools/content_pack/`）；S2-B rubric/question-types 读接口 + OpenAPI；第一、二章 rubric 首批（第一章 43 题全部 solution+experiment；第二章 24 题全部 solution+experiment + ≥6 道 choice/fill_blank 简版起草）；第一章题型卡 5–8 张；审核发布首批。
- S2b（2027-01-28～02-17）：第二章 rubric 补齐至 ≥30（合计 ≥73 approved）；题型卡每章 5–10 张；新题型 5–8 个；锚点节点 + `prerequisite` 边（每章 knowledge_point 覆盖 ≥80%，不挂必修三）；物理教学路径配置 apply；全链路演练与 `S2-ACCEPTANCE-REPORT.md`。
- 真实 P1 素材：3–5 页真实试卷（含手写/公式/擦除对照）与人工校对黄金样例（脱敏后）；真实 OCR/多模态评测接入评估（用户自备识别方式，不自动上传用户素材到第三方）——不属 S2。
- 账号分工（member 录入 / admin 审核，至少两位 admin）、每批导入前后备份；S2 全链路验收与文档；不伪称用户审核。
