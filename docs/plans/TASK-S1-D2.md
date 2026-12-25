# TASK-S1-D2 第二天任务卡（2026-12-26：数据库 schema 与迁移）

- 状态：active（2026-12-26 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-25 制定（首日收尾时）
- 负责人：Lead（建卡、分派、验收）；Implementer（D2-01 / D2-02）；Verifier（D2-03）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 4 节 12-26 行、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4 节与 5.9、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 2.5/13.2/13.4 节、[需求 v1.5](../product/requirements-v1.5.md) FR-10/FR-11/FR-30～FR-32、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[首日任务卡](TASK-S1-D1.md)、[V3 契约草案](../../shared/contracts-v3.md)、[AI 契约草案](../../shared/contracts-ai-v3.md)、[shared/README.md](../../shared/README.md) 第 2/3 节（命名、枚举与字段补充登记）

## 0. 通用约束（四张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外的文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改已装版本；不改 `server/pyproject.toml`；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；不读 `D:\归档\资料`。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`。
- 首日已交付并在用：`server/app/db/connection.py`（`connect`）、`server/app/db/migrations.py`（`load_migrations` / `apply_migrations` / `rollback_last`，支持 `migrations_dir=` 与 `migrations=` 注入）、迁移 `0001_init`、`server/tests/test_db.py`、`server/tests/test_smoke.py`（默认注册表全量迁移往返）、`shared/schemas/*.schema.json`（12 个）、`shared/README.md` 第 3 节枚举登记。
- 迁移脚本约定（来自 `migrations.py` docstring，必须遵守）：文件名 `<版本号>_<小写标识符>.up.sql` / `.down.sql` 成对；版本号递增（0002、0003）；每条语句以分号结束；多行语句（如 `CREATE TRIGGER … BEGIN … END;`）连续书写，不在同一行写多条语句；脚本自身不得包含 `BEGIN` / `COMMIT` / `ROLLBACK` 等事务控制语句；**不要在 `server/app/db/migrations/` 里放 `__init__.py`**（会遮蔽 `migrations.py`）。
- 表结构只建表/约束/索引/触发器，不做 CRUD/API/业务逻辑（S1 后续任务按日实现）；字段名与 `shared/schemas/*.schema.json` 对齐（同一语义用同一列名；JSON 数组/对象存 `TEXT` 并写 `CHECK (json_valid(col))`；布尔映射为 `INTEGER` 0/1 并 `CHECK (col IN (0,1))`；枚举用 `CHECK (col IN (…))`，枚举值以 Schema 与 `shared/README.md` 第 3 节为准）。
- 类型映射细则（Verifier 复核后明确，按 `shared/schemas/*.schema.json` 实际类型）：JSON 数组/对象列一律 `TEXT NOT NULL DEFAULT '[]'/'{}'` + `CHECK (json_valid(col))`；Schema 中 `type: "object"` 的字段（如 `sources.locator`/`ai_info`、`knowledge_nodes.description`、`questions.rubric`/`ai_info`、`audit_logs.details`、`ai_baselines.tool_policy`）不得建成普通文本或可空；`version` 只有 knowledge_node/question/question_type/rubric 是整数版本号（`INTEGER NOT NULL DEFAULT 1`）；`sources.version` 是来源版次字符串（`TEXT NULL`）；`ai_baselines.version` 是 TEXT 主键。布尔映射为 `INTEGER` 0/1 并 `CHECK (col IN (0,1))`；枚举用 `CHECK (col IN (…))`，枚举值以 Schema 与 `shared/README.md` 第 3 节为准。
- 并行隔离：`0003_ai_skeleton` 不得引用 0002 的表（`memories.owner_account_id`、`ai_usage_logs.account_id`、`prompt_versions.created_by` 不加 `REFERENCES users(id)` 等跨迁移 FK）；`0002_business_core` 不引用 AI 表。各自测试用隔离迁移目录（0001+本迁移），并行验收时只跑各自测试文件，全量留 D2-03/D2-04。
- 完成后把本卡状态改为 `done` 并写验证输出摘要由 Lead 汇总；子 Agent 不直接改 `STATUS.md` / `CHANGELOG.md` / 任务卡。

## TASK-S1-D2-01 业务核心表迁移 `0002_business_core`

| 字段 | 内容 |
| --- | --- |
| 目标 | 用迁移 `0002_business_core` 建业务核心表骨架（约束/外键/索引），并让首日迁移测试与多迁移共存 |
| 输入 | 技术路线图 v1.2 第 3.1/4 节、设计方案 v0.5 第 2.5 节、需求 v1.5 FR-10/FR-11、`shared/schemas/{source,knowledge_node,knowledge_edge,question,question_type,rubric,audit_log}.schema.json`、`shared/README.md` 第 3 节、`server/app/db/migrations.py`、`server/tests/test_db.py` |
| 允许写的路径 | `server/app/db/migrations/0002_business_core.up.sql`、`server/app/db/migrations/0002_business_core.down.sql`、`server/tests/test_db_business.py`、`server/tests/test_db.py`（仅限把依赖“只有 0001”的用例改为隔离迁移目录/动态断言，不削弱原有覆盖） |
| 产出 | 见下方“D2-01 表清单”。up 建 10 张表 + 约束/外键/索引；down 按依赖逆序 `DROP TABLE IF EXISTS`（子表先于父表），回滚后这 10 张表消失、`app_meta` 仍在；可重新 apply。`server/tests/test_db_business.py` 覆盖：表/列存在、关键 CHECK 拒绝非法枚举、外键生效（非法引用 `IntegrityError`、`ON DELETE CASCADE` 行为）、唯一约束（`users.username`、`sessions.token_hash`、`knowledge_edges(from,to,type)`）、索引存在、up/down 往返与重复 apply 幂等。测试用临时迁移目录（复制 0001 与 0002 的 SQL 到 `tmp_path`）或 `migrations=` 注入，避免依赖并行中的 0003。`server/tests/test_db.py` 需隔离的 5 处硬编码用例：`test_apply_migrations_creates_app_meta_and_record`、`test_apply_migrations_is_idempotent`、`test_rollback_last_drops_table_and_allows_reapply`、`test_rollback_last_returns_none_when_nothing_applied`、`test_apply_migrations_rejects_open_caller_transaction`（`test_load_migrations_default_registry` 只断言“包含 0001”，可不改）；改为对 0001 隔离目录断言（或动态断言），保留原有 17 条总数与断言语义，不依赖后续迁移数量。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pytest server/tests/test_db_business.py server/tests/test_db.py -q` 全绿；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/tests/test_db_business.py server/tests/test_db.py` 通过；`git status --short` 无 `*.db` 文件；不修改 `migrations.py` / `connection.py`（需要改时在交接里提建议）。 |
| 依赖/并行 | 依赖 D1-03（已交付）；可与 D2-02 并行（不同 SQL 文件与测试文件；各自的测试用隔离迁移目录）。 |
| 负责人/状态 | implementer-d201 / done |

验证记录（Lead 验收，2026-12-26）：`.\.venv\Scripts\python.exe -m pytest server/tests/test_db_business.py server/tests/test_db.py -q` → 377 passed（`test_db_business.py` 360 + `test_db.py` 17）；`ruff check` / `ruff format --check` 通过；全量 `pytest server/tests -q` 最终 526 passed。覆盖 10 表列/类型/可空性/默认值、22 条显式索引、全部枚举合法+非法值、JSON 类型与非法 JSON、`content_hash` 64 位小写十六进制、外键与 `ON DELETE CASCADE`/NO ACTION、唯一约束、PK 非空、up/down 往返与幂等。`test_db.py` 仅 5 处用例改用 `only_0001_dir` 隔离迁移目录，17 条总数与断言语义保留。D2-03 Verifier 复核通过（无必须修复项）。

### D2-01 表清单（列名与 `shared/schemas` 对齐；未列的细节按 Schema 的可空性/类型映射）

统一：ID 为 `TEXT PRIMARY KEY`；时间为 `TEXT NOT NULL`（UTC ISO 8601）；`version` 为 `INTEGER NOT NULL DEFAULT 1`；JSON 列 `TEXT NOT NULL DEFAULT '[]'/'{}'` 并 `CHECK (json_valid(col))`；审核状态枚举 `draft|pending_review|approved|approved_with_changes|rejected|archived`；布尔用 `INTEGER NOT NULL DEFAULT 0/1 CHECK (col IN (0,1))`。

1. `sources`（出处簿）：`id`、`level`（NOT NULL，CHECK A/B/C）、`source_type`（NOT NULL，CHECK `curriculum_standard|textbook|study_guide|gaokao_real|user_upload|web|self_authored|ai_generated`）、`name`（NOT NULL）、`version`（**TEXT NULL**，来源版次/年份字符串，如 `"2020年修订"`，不是整数版本号）、`locator`（**JSON object，TEXT NOT NULL DEFAULT '{}' + json_valid**，内部子字段可 null）、`url`（可空）、`retrieved_at`（可空）、`entered_by`（NOT NULL）、`reviewed_by`（可空）、`status`（NOT NULL DEFAULT 'draft'，审核状态 CHECK）、`verification_records`（NOT NULL DEFAULT '[]'，JSON 数组）、`license_note`（可空）、`usage_scope`（NOT NULL，CHECK `local_only|personal|global`）、`ai_info`（**JSON object，TEXT NOT NULL DEFAULT '{}' + json_valid**）、`created_at`、`updated_at`（NOT NULL）。索引：`idx_sources_level`、`idx_sources_status`、`idx_sources_source_type`。
2. `knowledge_nodes`（知识节点）：`id`、`name`（NOT NULL）、`aliases`（JSON 数组，默认 '[]'）、`subject`（NOT NULL，CHECK 学科枚举，见 Schema）、`stage`（CHECK `junior|senior|other`）、`module`（可空）、`volume`（可空）、`node_type`（NOT NULL，CHECK `theme|chapter|knowledge_point|method|experiment|question_type_anchor`）、`parent_id`（`REFERENCES knowledge_nodes(id)`，可空）、`curriculum_basis`/`textbook_mapping`/`supplementary_mapping`/`literacy_tags`/`sources`（JSON 数组，默认 '[]'）、`key_point`/`difficult_point`（0/1，默认 0）、`exam_frequency`（按 Schema 枚举）、`difficulty`（CHECK 1..5）、`description`（**JSON object，TEXT NOT NULL DEFAULT '{}' + json_valid**，含 concept/formula/applicable_conditions/common_mistakes/note 子字段，不是普通文本）、`teaching_path`（NOT NULL，CHECK `normal|skip|pending`）、`teaching_path_note`（可空）、`status`（NOT NULL，审核状态 CHECK）、`version`（INTEGER NOT NULL DEFAULT 1）、`created_at`、`updated_at`。索引：`idx_knowledge_nodes_parent`、`idx_knowledge_nodes_subject`、`idx_knowledge_nodes_teaching_path`、`idx_knowledge_nodes_status`。
3. `knowledge_edges`（知识关系）：`id`、`from_node_id`、`to_node_id`（均 `NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE`）、`relation_type`（CHECK `contains|prerequisite|successor|easily_confused|cross_chapter_same_origin|method_related`）、`description`、`version`、`sources`（JSON）、`created_at`、`updated_at`；`UNIQUE(from_node_id, to_node_id, relation_type)`；`CHECK (from_node_id <> to_node_id)`；索引 `idx_knowledge_edges_from`、`idx_knowledge_edges_to`。
4. `question_types`（题型卡）：`id`、`name`、`subject`、`applicable_forms`、`knowledge_points`、`thinking_methods`、`question_signals`、`similarity_points`、`solution_flow`、`pitfalls_and_norms`、`difficulty_range`、`exam_frequency`、`typical_question_ids`、`status`、`version`、`sources`、`ai_info`、`created_at`、`updated_at`（JSON 列按 Schema 类型）。索引：`idx_question_types_status`、`idx_question_types_subject`。
5. `questions`（题目）：`id`、`subject`（NOT NULL）、`question_form`（NOT NULL，CHECK `choice|fill_blank|solution|experiment`）、`stem`（NOT NULL）、`options`（JSON 数组）、`answer`（NOT NULL）、`analysis`（按 Schema 非空/可空）、`rubric`（**JSON object，NOT NULL**，内联评分细则）、`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`sources`/`original_image_refs`（JSON 数组）、`difficulty`（NOT NULL，CHECK `basic|medium|gaokao_final|qiangji_reference|extension`）、`variation`（**JSON object，可空或默认 '{}'，按 Schema 可空性**）、`ai_info`（**JSON object，NOT NULL**）、`status`（NOT NULL，审核状态 CHECK）、`ownership`（NOT NULL，CHECK `local|personal|global`，默认 `local`）、`owner_account_id`（可空）、`content_hash`（NOT NULL，SHA-256 小写十六进制 64 位：`CHECK (length(content_hash) = 64 AND content_hash NOT GLOB '*[^0-9a-f]*')`）、`version`（INTEGER NOT NULL DEFAULT 1）、`created_at`、`updated_at`。索引：`idx_questions_content_hash`（非唯一，去重查询用）、`idx_questions_status`、`idx_questions_subject`、`idx_questions_ownership`。
6. `rubrics`（评分细则）：`id`、`question_id`（可空，`REFERENCES questions(id) ON DELETE CASCADE`）、`scoring_points`（JSON 数组，`CHECK (json_valid(scoring_points) AND json_type(scoring_points) = 'array' AND json_array_length(scoring_points) >= 1)`）、`total_points`（REAL NOT NULL CHECK (total_points >= 0)）、`basis_sources`（JSON 数组）、`status`（NOT NULL，审核状态 CHECK）、`version`（INTEGER NOT NULL DEFAULT 1）、`ai_info`（JSON object）、`created_at`、`updated_at`；`UNIQUE(question_id, version)`；索引 `idx_rubrics_question`。
7. `audit_logs`（把关/审计）：`id`、`target_type`（NOT NULL，CHECK 以下 13 项：`source|knowledge_node|knowledge_edge|question|question_type|rubric|ai_provider_config|model_route|prompt_template|prompt_version|memory_item|ai_baseline_package|other`；注意**不含 `audit_log`、含 `prompt_version`**）、`target_id`（NOT NULL）、`action`（NOT NULL，自由文本，`CHECK (length(action) > 0)`，建议值见 Schema description）、`submitted_by`（NOT NULL）、`reviewed_by`（可空）、`decision`（NOT NULL，CHECK `pending|approved|approved_with_changes|rejected|published|rolled_back|archived|not_applicable`）、`comment`（可空）、`details`（**JSON object，TEXT NOT NULL DEFAULT '{}' + json_valid**）、`target_version`（NOT NULL，CHECK `target_version >= 1`）、`created_at`（NOT NULL）。索引：`idx_audit_logs_target (target_type, target_id)`、`idx_audit_logs_created_at`。
8. `jobs`（任务队列骨架，技术路线图 3.4）：`id`、`type`（NOT NULL）、`status`（NOT NULL DEFAULT 'queued'，CHECK `queued|running|done|failed|cancelled`）、`attempts`（INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0)）、`payload_ref`、`result_ref`、`error`、`model`、`prompt_version`、`tokens`（INTEGER NOT NULL DEFAULT 0 CHECK (tokens >= 0)）、`idempotency_key`（UNIQUE，可空）、`created_at`、`started_at`、`finished_at`、`updated_at`。索引：`idx_jobs_status`、`idx_jobs_type`。
9. `users`（账户骨架）：`id`、`username`（NOT NULL UNIQUE）、`password_hash`（NOT NULL，只存哈希）、`role`（CHECK `admin|member`，默认 `member`）、`display_name`（可空）、`created_at`、`updated_at`。
10. `sessions`（会话骨架）：`id`、`user_id`（NOT NULL `REFERENCES users(id) ON DELETE CASCADE`）、`token_hash`（NOT NULL UNIQUE，只存哈希）、`expires_at`（NOT NULL）、`created_at`（NOT NULL）、`revoked_at`（可空）。索引：`idx_sessions_user_id`、`idx_sessions_expires_at`。

down 逆序：`sessions`、`users`、`audit_logs`、`jobs`、`rubrics`、`questions`、`question_types`、`knowledge_edges`、`knowledge_nodes`、`sources`。

## TASK-S1-D2-02 AI 表骨架迁移 `0003_ai_skeleton`

| 字段 | 内容 |
| --- | --- |
| 目标 | 用迁移 `0003_ai_skeleton` 建 AI 配置/提示词/记忆/基线/用量表骨架（仅建表与迁移测试，不实现后台/自动提取） |
| 输入 | 技术路线图 v1.2 5.9、设计方案 v0.5 第 13.2/13.4 节、需求 v1.5 FR-30～FR-32、`shared/schemas/{ai_provider_config,model_route,prompt_template,memory_item,ai_baseline_package}.schema.json`、`shared/contracts-ai-v3.md` 1.1～1.5/2.1～2.2/3.1、`shared/README.md` 第 3 节、`server/app/db/migrations.py` |
| 允许写的路径 | `server/app/db/migrations/0003_ai_skeleton.up.sql`、`server/app/db/migrations/0003_ai_skeleton.down.sql`、`server/tests/test_db_ai.py` |
| 产出 | 见下方“D2-02 表清单”。up 建表 + 约束/外键/索引 + `memories_fts`（FTS5 虚表，trigram）与同步触发器；down 先 DROP 触发器、再 DROP `memories_fts`、再按依赖逆序 DROP 表；回滚后表消失、可重新 apply。`server/tests/test_db_ai.py` 覆盖：表/关键列存在；`ai_providers` 列名集合不含 `api_key`、含 `api_key_ref`（`PRAGMA table_info`）；CHECK 拒绝非法枚举（`prompt_versions.status`、`memories.scope/type/source/status`、`ai_model_routes.task`、`ai_usage_logs.status`）；`memories` 条件约束（project 必须 `source='baseline'` 且 `owner_account_id IS NULL`；account/session 必须有 owner）；外键（`prompt_versions.template_id` 引用 `prompt_templates`、`ai_model_routes.provider_id` 引用 `ai_providers`、非法引用被拒）；FTS5 同步（插入中文内容 ≥3 字后 `MATCH` 命中；更新后新内容命中旧内容不命中；删除后不再命中）；up/down 往返与重复 apply 幂等。测试用隔离迁移目录（复制 0001 与 0003 的 SQL 到 `tmp_path`）或 `migrations=` 注入，避免依赖并行中的 0002。 |
| 验收标准 | `.\.venv\Scripts\python.exe -m pytest server/tests/test_db_ai.py -q` 全绿；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/tests/test_db_ai.py` 通过；`git status --short` 无 `*.db` 文件；不修改 `migrations.py` / `connection.py` / `pyproject.toml`（需要改时在交接里提建议）。 |
| 依赖/并行 | 依赖 D1-03（已交付）；可与 D2-01 并行（不同 SQL 文件与测试文件；各自的测试用隔离迁移目录）。 |
| 负责人/状态 | implementer-d202 / done |

验证记录（Lead 验收，2026-12-26）：首轮 `test_db_ai.py` 18 passed；Verifier 复核发现 7 个 TEXT 主键漏写 `NOT NULL`（SQLite 的 TEXT 主键默认允许 NULL 且可重复插入）后，`implementer-d202` 将 `ai_providers.id`、`ai_model_routes.task`、`prompt_templates.id`、`prompt_versions.id`、`memories.id`、`ai_baselines.version`、`ai_usage_logs.id` 改为 `TEXT PRIMARY KEY NOT NULL`，并在 `test_db_ai.py` 增加 15 个回归用例（7 列 `notnull==1` 断言、7 表 NULL 主键被拒、7 表重复主键被拒）。修复后 `.\.venv\Scripts\python.exe -m pytest server/tests/test_db_ai.py -q` → 33 passed；全量 `pytest server/tests -q` → 526 passed, 1 warning；`ruff check` / `format --check` 通过；Verifier 复测通过。`memory_settings.id` 保持 `INTEGER PRIMARY KEY CHECK (id = 1)`，默认行 `id=1` 已插入。`ai_providers` 无 `api_key` 列、`ai_usage_logs` 无原文/密钥列、0003 无跨迁移外键。

### D2-02 表清单

统一约定同 D2-01。**`ai_providers` 不得出现名为 `api_key` 的列**（只允许 `api_key_ref`、`api_key_masked`）；`ai_usage_logs` 不含 prompt/响应原文或密钥列。

1. `ai_providers`（服务端 AI provider）：`id`、`scope`（CHECK `server`，默认 `server`）、`name`、`kind`（CHECK `openai_compatible`，默认 `openai_compatible`）、`base_url`、`api_key_ref`（NOT NULL）、`api_key_masked`（可空）、`default_model`、`models`（JSON）、`timeout_s`（CHECK 1..600，默认 60）、`max_retries`（CHECK 0..10，默认 2）、`concurrency`（CHECK 1..64，默认 2）、`stream`（0/1，默认 1）、`proxy`（可空）、`egress_allowlist`（JSON，默认 `'[]'`）、`enabled`（0/1，默认 1）、`created_at`、`updated_at`。
2. `ai_model_routes`：`task`（`TEXT PRIMARY KEY`，CHECK 9 项任务枚举：`assistant_chat|explain_text|add_knowledge|ocr|grading|question_type_summary|review_generate|embedding|tts`）、`provider_id`（`NOT NULL REFERENCES ai_providers(id)`）、`model`、`params`（JSON，默认 `'{}'`）、`enabled`（0/1，默认 1）、`updated_at`。
3. `prompt_templates`：`id`、`task`（NOT NULL，CHECK 9 项任务枚举：`assistant_chat|explain_text|add_knowledge|ocr|grading|question_type_summary|review_generate|embedding|tts`）、`name`（NOT NULL）、`variables`（JSON 数组）、`active_version`（可空 INTEGER，CHECK `active_version IS NULL OR active_version >= 1`）、`created_at`、`updated_at`；`UNIQUE(task, name)`；索引 `idx_prompt_templates_task`。
4. `prompt_versions`：`id`、`template_id`（`NOT NULL REFERENCES prompt_templates(id) ON DELETE CASCADE`）、`version`（NOT NULL，CHECK ≥ 1）、`template`（NOT NULL）、`status`（NOT NULL，CHECK `draft|published|archived`）、`changelog`（NOT NULL）、`created_by`（NOT NULL；**不加跨迁移 FK**，无 users 引用）、`created_at`（NOT NULL）、`published_at`（可空）；`UNIQUE(template_id, version)`；索引 `idx_prompt_versions_template`。可选：为 `published` 行加 UPDATE 保护触发器（发布版本不可改），若实现需测试覆盖。
5. `memory_settings`（单行实例策略）：`id`（`INTEGER PRIMARY KEY CHECK (id = 1)`）、`enabled`（0/1，默认 1）、`provider`（CHECK `builtin|mem0|langmem_eval`，默认 `builtin`）、`auto_extract`（0/1，默认 0）、`require_confirmation`（0/1，默认 1）、`retention_days`（默认 180）、`max_items`（默认 500）、`top_k`（默认 6）、`inject_token_budget`（默认 800）、`vector_enabled`（0/1，默认 0）、`embedding_provider_id`（可空，`REFERENCES ai_providers(id)`）、`sensitive_filter`（JSON，默认 `'["name","school","api_key","image"]'`，按 AI 契约 2.1 示例）、`updated_at`（NOT NULL，默认 UTC now）。up 中插入默认行 `id=1`（`INSERT INTO memory_settings (id) VALUES (1)`，其余走列默认值），并测试该行存在。
6. `memories`：`id`、`owner_account_id`（可空；**不加 `REFERENCES users(id)` 跨迁移 FK**，users 在 0002）、`scope`（NOT NULL，CHECK `project|account|session`）、`type`（NOT NULL，CHECK `preference|goal|learning_state|weak_point|fact|session_summary|interaction_pref`）、`content`（NOT NULL）、`source`（NOT NULL，CHECK `user|ai_extracted|imported|baseline`）、`confidence`（REAL，CHECK 0..1，默认 0.8）、`status`（NOT NULL DEFAULT 'active'，CHECK `active|disabled|expired`）、`created_at`、`updated_at`、`expires_at`（可空）、`embedding`（可空 JSON，`CHECK (embedding IS NULL OR json_type(embedding) = 'array')`）；表级 `CHECK`：`(scope = 'project' AND source = 'baseline' AND owner_account_id IS NULL) OR (scope IN ('account','session') AND owner_account_id IS NOT NULL)`。索引：`idx_memories_owner_scope (owner_account_id, scope, status)`、`idx_memories_status`。
7. `memories_fts`：FTS5 虚表（`USING fts5(content, type, source, content='memories', content_rowid='rowid', tokenize='trigram')`，外部内容表）＋ `AFTER INSERT` / `AFTER DELETE` / `AFTER UPDATE` 三个同步触发器（外部内容表删除写法：`INSERT INTO memories_fts(memories_fts, rowid, content, type, source) VALUES ('delete', old.rowid, old.content, old.type, old.source);`）。**UPDATE 触发器必须先按 `old.rowid/old.content/old.type/old.source` 执行 `'delete'`，再插入 `new` 行**；Verifier 已在当前 SQLite 3.49.1 内存实测该方案可行。若外部内容表 + trigram 组合实测不可行，可改为普通 FTS5 虚表（同列名，存 `rowid` 对齐）并在交接里说明；但中文子串检索（≥3 字）必须可用。
8. `ai_baselines`：`version`（TEXT PRIMARY KEY）、`schema_version`（NOT NULL DEFAULT 'v1' CHECK (schema_version = 'v1')）、`published_at`（NOT NULL）、`min_client_version`（NOT NULL）、`min_server_version`（NOT NULL）、`prompts`/`seed_memories`/`routes`/`safety_rules`/`eval_cases`（JSON 数组，默认 '[]'）、`tool_policy`（**JSON object，TEXT NOT NULL DEFAULT '{}' + json_valid**）、`signature`（**TEXT NOT NULL DEFAULT 'REPLACE_ME'**，Schema required 非空；真实签名由发布流程注入，不入库）、`is_builtin`（0/1，默认 0）、`loaded_at`（可空）。
9. `ai_usage_logs`：`id`、`account_id`（可空；不加跨迁移 FK）、`task`（NOT NULL，CHECK 9 项任务枚举）、`provider_id`（可空，`REFERENCES ai_providers(id) ON DELETE SET NULL`）、`model`、`prompt_version`、`baseline_version`、`tokens_in`（INTEGER ≥ 0，默认 0）、`tokens_out`（INTEGER ≥ 0，默认 0）、`latency_ms`（INTEGER ≥ 0，默认 0）、`status`（NOT NULL，CHECK `ok|error|degraded`）、`error_code`（可空）、`created_at`。索引：`idx_ai_usage_logs_created_at`、`idx_ai_usage_logs_task`。
10. 可选（不强制；若建则加测试）：`tool_policies`（单行：`allowed_tools`/`forbidden_tools`/`require_confirmation`/`retrieval_scope` JSON + `updated_at`）、`ai_settings`（单行实例级设置，字段自定并在交接说明）。

down 逆序：先三条独立语句 `DROP TRIGGER IF EXISTS memories_au;`、`DROP TRIGGER IF EXISTS memories_ad;`、`DROP TRIGGER IF EXISTS memories_ai;`（不能合并成一条），再 `DROP TABLE IF EXISTS memories_fts;`，再 `memories`、`ai_usage_logs`、`ai_baselines`、`memory_settings`、`prompt_versions`、`prompt_templates`、`ai_model_routes`、`ai_providers`（可选表一并 DROP）。

## TASK-S1-D2-03 独立复核（Verifier）

| 字段 | 内容 |
| --- | --- |
| 目标 | 独立验证 D2-01/D2-02 的迁移正确性、契约字段对齐与安全边界，不替实现者改代码 |
| 输入 | 全部首日产出 + D2-01/D2-02 产出、`shared/schemas/*.schema.json`、`shared/README.md` 第 3 节、规范 03/04/05 |
| 允许写的路径 | 无（只读复核；报告作为交接消息返回，由 Lead 写入台账） |
| 产出 | 复核报告：① `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全量结果；② 默认注册表全量迁移 up（0001→0003）→ 逐个 `rollback_last` 直到空 → 再 apply 往返结果；③ `PRAGMA foreign_key_check` 为空；④ 业务 10 表 + AI 9 表（+可选）与 `shared/schemas` 字段对照：列出“Schema 字段 → 表列”差异（JSON 列、派生列、有意省略列；已知基线：`memories.owner_account_id`/`ai_usage_logs.account_id` 不加跨迁移 FK、JSON 内部结构由应用层校验、表级只做 json_valid/json_type 约束），确认无漏掉核心字段、无擅自改语义；⑤ `ai_providers` 无 `api_key` 明文列、`ai_usage_logs` 无原文/密钥列；⑥ 测试隔离（仓库无 `*.db`/`*.db-wal`/`*.db-shm` 残留，`git status --short` 无缓存/临时文件）；⑦ D1 回归是否仍覆盖原语义（`test_db.py` 未被削弱）；⑧ 给出“通过/不通过 + 必须修复项（若有）”结论。 |
| 验收标准 | 报告基于实际命令输出；发现问题写清文件/行/复现命令；不修改任何文件、不创建 commit/push。 |
| 依赖/并行 | 依赖 D2-01、D2-02 均完成；与 D2-04 串行（先复核后收尾）。 |
| 负责人/状态 | verifier-d2 / done |

复核记录（verifier-d2，只读；2026-12-26）：首轮结论“不通过（1 项必须修复，其余全部通过）”——全量 `511 passed`、ruff/format、`check_env`、`check_links`、`md_check` 通过；默认注册表 `0001→0003` 全量迁移往返与回滚干净（`apply [1,2,3]` → `rollback 3,2,1,None` → 再 `apply [1,2,3]`、`PRAGMA foreign_key_check []`、`integrity_check ok`）；业务 10 表 + AI 8 表 + `memories_fts` 与 `shared/schemas` 字段/枚举对照无缺漏；`questions.analysis` 确认为 JSON object（Schema 一致）；安全与白名单扫描通过（无 `api_key` 列、无跨迁移 FK、无密钥/个人信息/真实外部域名、受保护文件未改、无 `*.db` 残留、`test_db.py` 17 条未削弱）。唯一必须修复项为 `0003_ai_skeleton.up.sql` 7 处 `TEXT PRIMARY KEY` 未写 `NOT NULL`。修复后复测通过：7 列 `type=TEXT notnull=1 pk=1`、7 表 NULL 主键均 `IntegrityError`（`NOT NULL constraint failed`）、重复主键被拒、`memory_settings` 单行约束与默认行正常、全量 `526 passed`、`0001→0003` 往返与回滚仍成立。复核列出的可接受差异与遗留项见文末“D2 差异登记”。

## TASK-S1-D2-04 收尾与台账（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 全量验证、更新任务状态与台账、写交接，保证 12-26 可交接给 12-27 |
| 输入 | D2-01～D2-03 产出与复核报告 |
| 允许写的路径 | `docs/plans/TASK-S1-D2.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md` |
| 产出 | ① 跑 `.\.venv\Scripts\python.exe -m pytest server/tests -q`、`ruff check`、`tools/check_env.py`、`python tools/check_links.py` 并记录真实结果；② 四张卡状态改 `done`（或写清 doing 进度）；③ STATUS 任务看板（12-26 行 done，12-27 行 todo/下一步）、环境事实、未决问题、交接日志（最新在上）；④ CHANGELOG 追加 12-26 条目；⑤ 开工计划 12-26 行标注完成并追加当日日志；⑥ START-HERE 状态同步；⑦ 无 commit/push。 |
| 验收标准 | 全量 pytest 全绿、check_env 无失败、check_links 通过、`git status --short` 无密钥/缓存/数据库文件；任务卡/STATUS/CHANGELOG 一致。 |
| 依赖/并行 | 依赖 D2-01、D2-02、D2-03。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-26）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `526 passed, 1 warning`（133 首日 + 360 test_db_business + 33 test_db_ai）；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check server/app server/tests` → `16 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区有未提交改动，预期）/ 失败 0；`python tools/check_links.py` 与 `.cache/md_check.py` 收尾复跑通过（见 STATUS 交接日志）；`git status --short` 无 `*.db`/`*.db-wal`/`*.db-shm`/缓存/密钥/用户素材；未创建 commit/push。已更新本任务卡、STATUS、CHANGELOG、开工计划、START-HERE、server/README；已建第三天任务卡 `TASK-S1-D3.md`。

## 1. 第二天完成标准（Lead 验收）

- D2-01、D2-02 迁移脚本 up/down 往返通过；`server/tests` 全量绿；ruff 通过。
- 业务表与 AI 表骨架字段与 `shared/schemas` 对齐（差异有登记），`ai_providers` 无明文 `api_key` 列。
- Verifier 复核报告结论为通过（或必须修复项已修复并复测）。
- STATUS / CHANGELOG / 任务卡 / 开工计划 / START-HERE 已更新；未创建 commit/push；未改网页、未写密钥、未碰硬件。

## 2. D2 差异登记与遗留项（Lead 汇总 Verifier 复核结论）

**可接受差异（与任务卡/Schema 的映射说明）**

1. 主键加固：业务 10 表 `id` 与 AI 7 个 TEXT 主键（`ai_providers.id`、`ai_model_routes.task`、`prompt_templates.id`、`prompt_versions.id`、`memories.id`、`ai_baselines.version`、`ai_usage_logs.id`）均为 `TEXT PRIMARY KEY NOT NULL`；`memory_settings.id` 为 `INTEGER PRIMARY KEY CHECK (id = 1)`（rowid 别名）。
2. JSON 列除 `json_valid` 外追加 `json_type(col)='object'/'array'`；可空 JSON（`questions.variation`、`memories.embedding`）用 `IS NULL OR (json_valid AND json_type=…)`。JSON 内部 required 子字段、`uniqueItems`、`minItems`、semver/版本格式等由应用层/Pydantic 校验（DB 只做任务卡要求的约束）；默认 `'{}'`/`'[]'` 只作占位，不代表合法业务对象。
3. `jobs.updated_at NOT NULL`、`started_at`/`finished_at` 可空、`status DEFAULT 'queued'`；`questions.analysis` 为 JSON object NOT NULL DEFAULT `'{}'`（`question.schema.json` 确认 `analysis` 为 object，非 string，不冲突）。
4. `memory_settings` 在 0003 up 中插入 `id=1` 默认行（值符合 AI 契约 2.1：`enabled=1, provider='builtin', require_confirmation=1, retention_days=180, max_items=500, top_k=6, inject_token_budget=800, vector_enabled=0, sensitive_filter='["name","school","api_key","image"]'`）。
5. 0003 的 NOT NULL 时间列默认 `strftime('%Y-%m-%dT%H:%M:%SZ','now')`（UTC 秒精度）；0002 时间列无默认、写入须显式给 UTC 时间；所有 `updated_at` 由应用层维护（无自动刷新触发器）。
6. 派生列：`ai_model_routes.updated_at`、`prompt_templates.created_at`/`updated_at`、`prompt_versions.created_at`、`ai_baselines.is_builtin`/`loaded_at`；无对应 Schema 的表（`jobs`、`users`、`sessions`、`memory_settings`、`ai_usage_logs`、`memories_fts`）按任务卡/契约/技术路线图建。
7. 账号列无外键：`sources.entered_by`/`reviewed_by`、`questions.owner_account_id`、`audit_logs.submitted_by`/`reviewed_by`、`memories.owner_account_id`、`ai_usage_logs.account_id`、`prompt_versions.created_by` 均不加 `REFERENCES users(id)`；归属与账号校验由应用层完成。`ai_usage_logs.provider_id` 为 `ON DELETE SET NULL`；`prompt_versions.template_id` 为 `ON DELETE CASCADE`；`ai_model_routes.provider_id`/`memory_settings.embedding_provider_id` 默认 NO ACTION（阻止删除被引用 provider）；`memories.owner_account_id` 非 NULL 时禁空串。
8. `memories.type` 按 AI 契约 2.2 的 7 项（`preference|goal|learning_state|weak_point|fact|session_summary|interaction_pref`）；`ai_baseline_package.seed_memories` 的 6 项（`identity|teaching_principle|…`）仅存 `ai_baselines.seed_memories` JSON，不进 `memories.type`；S3 前需明确种子记忆若入 `memories` 的映射（建议保留在基线 JSON 内，不改 7 项枚举）。
9. `ai_baselines.signature` 为 `TEXT NOT NULL DEFAULT 'REPLACE_ME'`（Schema required 非空；真实签名由发布流程注入）；发布/加载流程必须拒绝把 `REPLACE_ME` 当作已签名基线。
10. 应用层校验清单（DB 不强制）：`ai_providers.models` 至少 1 项、`base_url` 为 URI、`prompt_templates.variables` 不重复、`ai_baselines.version` 形如 `ai-baseline-vX.Y.Z`、`min_client_version`/`min_server_version` 为 semver、`rubrics` 通用评分细则多条 `(question_id NULL, version)` 允许存在（Schema/任务卡允许）、`sources`/`questions` 等实体写入前按 `shared/schemas/*.schema.json` 校验 JSON 内部结构。

**遗留项（不阻塞 D2 验收，S1 后续或 S3 前处理）**

- `prompt_versions` 发布后不可改（AI 契约 1.3）：DB 层尚未加保护触发器/服务层约束；S3 提示词管理实现前必须补（新迁移 `0004_*` 或服务层拦截并测试）。
- 可选表 `tool_policies`、`ai_settings` 未建（任务卡标可选；目前工具策略只在 `ai_baselines.tool_policy` JSON）；后续 AI 配置中心任务再建。
- `seed_memories` 6 类 vs `memories.type` 7 类的映射（S3 前明确）。
- `ai_baselines.signature` 占位符拒绝、`published_at` 以发布流程显式写入（不依赖默认 now）在发布/加载实现中落实。
