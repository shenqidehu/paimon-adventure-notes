# Q1 导入模板：JSON 纯文本 + 题目图像（q1-import-v1）

本目录定义「样板导入包」的公开格式、校验脚本与通用导入器：一个导入包是一组 UTF-8 JSONL 纯文本（出处、知识节点、知识关系、题目、审计记录）加若干题目图像，配一个 `manifest.json`。校验脚本只读不写；导入器把校验通过的包幂等写入 SQLite 与内容寻址资产目录。

- 本目录只放**通用模板与自建示例**。示例包里的 3 道短题、知识节点、出处与 PNG 图全部自编自建，不含任何用户上传/搜集的素材，也不引用 `corpus/` 或 `tools/data_prep/` 的内容。
- 字段口径以 [shared/schemas/](../schemas/) 的 JSON Schema 与迁移 SQL [0002_business_core.up.sql](../../server/app/db/migrations/0002_business_core.up.sql)、[0004_week2_pipeline.up.sql](../../server/app/db/migrations/0004_week2_pipeline.up.sql) 的 CHECK 为准；校验脚本按这些口径手写轻量校验，**不依赖 jsonschema**，系统 Python 也能运行校验脚本。
- 导入器只依赖标准库 + `sqlite3`，运行时把仓库 `server/` 加入 `sys.path` 并复用 `app.db.connect` / `app.db.apply_migrations`，不复制迁移逻辑。

## 1. 目录结构

标准布局（推荐；`manifest.entities` 指向 `entities/` 子目录）：

```text
<包目录>/
  manifest.json
  entities/
    sources.jsonl
    knowledge_nodes.jsonl
    knowledge_edges.jsonl
    questions.jsonl
    audit_logs.jsonl          # 可为空文件（0 字节）或省略空行
  figures.jsonl               # 无图像时可为空文件
  figures/
    <自建或自有图像>.png      # 也支持 .jpg/.jpeg/.webp
```

示例包 [sample-import/](sample-import/) 使用紧凑布局：五个实体 JSONL 与 `figures.jsonl` 直接放在包根，`manifest.entities` 显式指向包根文件名（`"sources": "sources.jsonl"` 等）。两种布局都由 `manifest.entities` 的相对路径映射决定，校验脚本与导入器不写死目录名；`figures.jsonl` 的路径由 `entities.figures` 给出（缺省为包根 `figures.jsonl`）。

`figures.jsonl` 的 `image_file` 是相对**包根**（`--package` 模式）或 `--root`（`--entities-dir` 模式）的路径；必须用 `/` 分隔，不得以 `/` 开头、不得含反斜杠、盘符、空段、`.` 段或 `..` 段，解析后必须仍在包根/`--root` 内。

## 2. manifest.json

JSON Schema：[manifest.schema.json](manifest.schema.json)（draft 2020-12，`$id: urn:q1:import:manifest:v1`）。校验脚本同时做文件存在性、路径安全与图像字节比对，schema 只描述结构。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `format_version` | string | 是 | 固定 `"q1-import-v1"`；其他值报 `UNSUPPORTED_FORMAT_VERSION` |
| `name` | string | 是 | 非空导入包名称 |
| `subject` | string | 是 | 学科枚举：`chinese`/`math`/`english`/`physics`/`chemistry`/`biology`/`politics`/`history`/`geography`/`other` |
| `description` | string | 否 | 说明文字 |
| `entities` | object | 是 | 实体 JSONL 文件名映射；只允许键 `sources`、`knowledge_nodes`、`knowledge_edges`、`questions`、`audit_logs`、`figures`（`figures` 可选）；前五个键必填；值为相对包根的非空路径，指向的文件必须存在 |
| `figures` | array | 否 | 图像清单；每项见下表。给出后清单中的 `figure_id` 必须在 `figures.jsonl` 中存在，且 `file`/`media_type`/`sha256`/`size_bytes` 必须与实际图像文件及 `figures.jsonl` 的 `image_file` 一致 |

`figures[]` 清单项（全部必填、不允许额外键）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `figure_id` | string | 对应 `figures.jsonl` 的 `id`，清单内唯一 |
| `file` | string | 相对包根的图像路径，须与 `figures.jsonl` 的 `image_file` 完全相同 |
| `media_type` | string | `image/png`、`image/jpeg`、`image/webp` 之一，须与扩展名匹配（`.png`↔`image/png`；`.jpg`/`.jpeg`↔`image/jpeg`；`.webp`↔`image/webp`） |
| `sha256` | string | 64 位小写十六进制，等于图像字节的 SHA-256 |
| `size_bytes` | integer | ≥ 1，等于图像字节数（空图报 `FIGURE_FILE_EMPTY`） |

`manifest.json` 不允许未知顶层字段。示例见 [sample-import/manifest.json](sample-import/manifest.json)。

## 3. JSONL 通用约定

- 文件为 UTF-8（容忍 BOM）；每行一个 JSON 对象；空行（含仅空白行）跳过；物理行号从 1 起用于错误报告。
- 拒绝 `NaN`/`Infinity` 等非标准 JSON 常量（`INVALID_JSON`）；拒绝同一对象内重复键（`DUPLICATE_KEY`）；非对象行报 `INVALID_OBJECT`。
- 每个实体的字段集合是封闭的：**必填字段一个不能少，未知字段一律报错**（与 `shared/schemas/*.schema.json` 的 `required` + `additionalProperties: false` 一致）。
- 同一文件内 `id` 必须唯一（`DUPLICATE_ID`）；`knowledge_edges` 的 `(from_node_id, to_node_id, relation_type)` 必须唯一（`DUPLICATE_EDGE`）。
- 字符串的 `minLength: 1` 口径为「非空字符串」；可为 `null` 的字符串字段不要求非空；`integer` 不接受布尔值；`number` 必须有限（拒绝 `NaN`/`Infinity`）。
- 时间字段（`created_at`、`updated_at`、`retrieved_at`、`verified_at`、`generated_at`）为 UTC ISO 8601 字符串，例如 `2027-01-01T00:00:00.000+00:00`；校验脚本只校验字符串类型/非空，不强制时区解析。

## 4. 实体字段定义

### 4.1 sources（出处簿，17 个字段；SQL 表 17 列）

对应 [source.schema.json](../schemas/source.schema.json)。

| 字段 | 类型 | 必填 | 枚举 / 约束 |
| --- | --- | --- | --- |
| `id` | string | 是 | 非空，文件内唯一 |
| `level` | string | 是 | `A`/`B`/`C` |
| `source_type` | string | 是 | `curriculum_standard`/`textbook`/`study_guide`/`gaokao_real`/`user_upload`/`web`/`self_authored`/`ai_generated` |
| `name` | string | 是 | 非空 |
| `version` | string \| null | 是 | 可为 null |
| `locator` | object | 是 | 六键全部必填、不允许额外键：`page`、`question_no`、`chapter`、`section`、`clause`、`note`，值均为 string \| null |
| `url` | string \| null | 是 | 本地/纸质来源为 null |
| `retrieved_at` | string \| null | 是 | 获取时间或 null |
| `entered_by` | string | 是 | 非空 |
| `reviewed_by` | string \| null | 是 | 未审核为 null |
| `status` | string | 是 | `draft`/`pending_review`/`approved`/`approved_with_changes`/`rejected`/`archived` |
| `verification_records` | array | 是 | 每项对象五键全必填：`method`（`independent_recalculation`/`cross_source_agreement`/`textbook_cross_check`/`manual_review`/`other`）、`verified_at`（非空 string）、`verified_by`（非空 string）、`result`（非空 string）、`note`（string \| null）；草稿可为 `[]` |
| `license_note` | string \| null | 是 | 许可/使用范围备注 |
| `usage_scope` | string | 是 | `local_only`/`personal`/`global` |
| `ai_info` | object | 是 | 六键全必填：`generated`（bool）、`model`（string \| null）、`prompt_version`（string \| null）、`generated_at`（string \| null）、`validated`（bool \| null）、`notes`（string \| null） |
| `created_at` | string | 是 | 非空 UTC 时间字符串 |
| `updated_at` | string | 是 | 非空 UTC 时间字符串 |

### 4.2 knowledge_nodes（知识节点，25 个字段；SQL 表 25 列）

对应 [knowledge_node.schema.json](../schemas/knowledge_node.schema.json)。

| 字段 | 类型 | 必填 | 枚举 / 约束 |
| --- | --- | --- | --- |
| `id` | string | 是 | 非空，文件内唯一 |
| `name` | string | 是 | 非空 |
| `aliases` | array | 是 | 每项非空 string；无则 `[]` |
| `subject` | string | 是 | 与 `manifest.subject` 同一组 10 项枚举 |
| `stage` | string | 是 | `junior`/`senior`/`other` |
| `module` | string \| null | 是 | 课程模块 |
| `volume` | string \| null | 是 | 册次，如 `人教版 选择性必修第一册` |
| `node_type` | string | 是 | `theme`/`chapter`/`knowledge_point`/`method`/`experiment`/`question_type_anchor` |
| `parent_id` | string \| null | 是 | 非空时必须指向本包 `knowledge_nodes.id`；根节点为 null；不得成环 |
| `curriculum_basis` | array | 是 | 非空 string 列表 |
| `textbook_mapping` | array | 是 | 每项对象五键全必填：`textbook`（非空 string）、`volume`（string \| null）、`chapter`（非空 string）、`section`（string \| null）、`page_hint`（string \| null） |
| `supplementary_mapping` | array | 是 | 每项对象四键全必填：`guide`（非空 string）、`volume`（string \| null）、`chapter`（string \| null）、`page_hint`（string \| null） |
| `key_point` | boolean | 是 | 是否重点 |
| `difficult_point` | boolean | 是 | 是否难点 |
| `literacy_tags` | array | 是 | 非空 string 列表 |
| `exam_frequency` | string | 是 | `high`/`medium`/`low`/`unknown` |
| `difficulty` | integer | 是 | 1–5 |
| `description` | object | 是 | 五键全必填：`concept`（string）、`formula`（string \| null）、`applicable_conditions`（string \| null）、`common_mistakes`（string 数组）、`note`（string \| null） |
| `teaching_path` | string | 是 | `normal`/`skip`/`pending` |
| `teaching_path_note` | string \| null | 是 | 教学路径说明或 null |
| `status` | string | 是 | 六项审核状态枚举（同 sources） |
| `version` | integer | 是 | ≥ 1 |
| `sources` | array | 是 | 每项非空 string，必须指向本包 `sources.id` |
| `created_at` | string | 是 | 非空时间字符串 |
| `updated_at` | string | 是 | 非空时间字符串 |

### 4.3 knowledge_edges（知识关系，9 个字段；SQL 表 9 列）

对应 [knowledge_edge.schema.json](../schemas/knowledge_edge.schema.json)。

| 字段 | 类型 | 必填 | 枚举 / 约束 |
| --- | --- | --- | --- |
| `id` | string | 是 | 非空，文件内唯一 |
| `from_node_id` | string | 是 | 必须指向本包 `knowledge_nodes.id` |
| `to_node_id` | string | 是 | 必须指向本包 `knowledge_nodes.id`；不得等于 `from_node_id`（自环 `SELF_LOOP_EDGE`） |
| `relation_type` | string | 是 | `contains`/`prerequisite`/`successor`/`easily_confused`/`cross_chapter_same_origin`/`method_related`；`(from,to,relation_type)` 不得重复 |
| `description` | string \| null | 是 | 关系说明或 null |
| `version` | integer | 是 | ≥ 1 |
| `sources` | array | 是 | 每项非空 string，必须指向本包 `sources.id` |
| `created_at` | string | 是 | 非空时间字符串 |
| `updated_at` | string | 是 | 非空时间字符串 |

### 4.4 questions（题目，24 个字段；SQL 表 24 列）

对应 [question.schema.json](../schemas/question.schema.json)。

| 字段 | 类型 | 必填 | 枚举 / 约束 |
| --- | --- | --- | --- |
| `id` | string | 是 | 非空，文件内唯一 |
| `subject` | string | 是 | 10 项学科枚举 |
| `question_form` | string | 是 | `choice`/`fill_blank`/`solution`/`experiment` |
| `stem` | object | 是 | 三键全必填：`text`（非空 string）、`latex`（string 数组，元素可为空串）、`figure_refs`（非空 string 数组，每项必须指向本包 `figures.id`） |
| `options` | array | 是 | 每项对象两键全必填：`key`（非空 string）、`content`（非空 string）；非选择题为 `[]` |
| `answer` | string | 是 | 非空 |
| `analysis` | object | 是 | 两键全必填：`steps`（数组，每项对象三键全必填：`index` 为 ≥1 的 integer、`content` 非空 string、`basis` 为 string \| null）、`note`（string \| null） |
| `rubric` | object | 是 | 三键全必填：`rubric_id`（string \| null）、`total_points`（有限 number ≥ 0 或 null）、`scoring_points`（数组；每项对象六键全必填：`id` 非空 string、`description` 非空 string、`points` 有限 number ≥ 0、`award_conditions` 非空 string、`deduction_conditions` string \| null、`norm_requirements` string \| null） |
| `knowledge_points` | array | 是 | 每项非空 string，必须指向本包 `knowledge_nodes.id` |
| `question_types` | array | 是 | 每项非空 string（题型卡 ID；题型卡不在导入包内，不做包内闭合） |
| `thinking_methods` | array | 是 | 每项非空 string |
| `literacies` | array | 是 | 每项非空 string |
| `difficulty` | string | 是 | `basic`/`medium`/`gaokao_final`/`qiangji_reference`/`extension` |
| `sources` | array | 是 | 每项非空 string，必须指向本包 `sources.id` |
| `variation` | object \| null | 是 | 三键全必填：`parent_id`（string \| null）、`variation_type`（`original`/`variant_a`/`variant_b`/`variant_c`/`same_type`/`same_method_hard`）、`change_note`（非空 string）；无变式关系时为 null。`parent_id` 不做包内闭合校验（可为包外题或 null） |
| `ai_info` | object | 是 | 六键全必填，同 sources.ai_info；`generated=true` 的题须在界面标注“AI 生成”并经人工审核 |
| `status` | string | 是 | 六项审核状态枚举 |
| `ownership` | string | 是 | `local`/`personal`/`global` |
| `owner_account_id` | string \| null | 是 | 非空 string 或 null |
| `content_hash` | string | 是 | 64 位小写十六进制，默认必须等于按下文现行口径重算的值（不一致报 `CONTENT_HASH_MISMATCH`）；旧口径哈希仅在导入器显式加 `--rehash` 时兼容重算 |
| `original_image_refs` | array | 是 | 每项非空 string，必须指向本包 `figures.id`；无则 `[]` |
| `version` | integer | 是 | ≥ 1 |
| `created_at` | string | 是 | 非空时间字符串 |
| `updated_at` | string | 是 | 非空时间字符串 |

**content_hash 口径**（与服务端 `app.repositories.questions.compute_content_hash` 一致）：

```python
payload = {"subject": q["subject"], "question_form": q["question_form"], "stem": q["stem"], "options": q["options"], "answer": q["answer"]}
canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
content_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

只有这五项参与哈希；`knowledge_points`、`difficulty`、`sources`、`variation`、`ai_info`、`status` 等不参与。`stem` 用完整三子字段对象、`options` 用完整选项数组（顺序敏感）。

**旧口径与 `--rehash` 兼容开关**：旧版产出脚本曾使用另一套口径——`sha256(json.dumps({"subject": "physics", "stem": <stem.text 纯文本 str>, "options": [...], "answer": <answer str>}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))`，即 `stem` 用纯文本而不是 `stem` 对象，也没有 `question_form`。默认校验与默认导入都按现行口径严格比对，旧口径包会报 `CONTENT_HASH_MISMATCH`。只有导入器显式加 `--rehash` 时才兼容：见第 6 节；校验脚本命令行没有放宽开关。

### 4.5 audit_logs（审计记录，11 个字段；SQL 表 11 列）

对应 [audit_log.schema.json](../schemas/audit_log.schema.json)。审核记录只追加；导入包里的审计记录只做历史留痕，不触发审核状态流转。

| 字段 | 类型 | 必填 | 枚举 / 约束 |
| --- | --- | --- | --- |
| `id` | string | 是 | 非空，文件内唯一 |
| `target_type` | string | 是 | `source`/`knowledge_node`/`knowledge_edge`/`question`/`question_type`/`rubric`/`ai_provider_config`/`model_route`/`prompt_template`/`prompt_version`/`memory_item`/`ai_baseline_package`/`other` |
| `target_id` | string | 是 | 非空；`target_type` 为 `source`/`knowledge_node`/`knowledge_edge`/`question` 时必须指向包内对应实体 `id`（其余类型不要求在包内闭合） |
| `action` | string | 是 | 非空自由字符串（建议 `create`/`submit_review`/`approve`/`reject` 等） |
| `submitted_by` | string | 是 | 非空 |
| `reviewed_by` | string \| null | 是 | 可为 null |
| `decision` | string | 是 | `pending`/`approved`/`approved_with_changes`/`rejected`/`published`/`rolled_back`/`archived`/`not_applicable` |
| `comment` | string \| null | 是 | 可为 null |
| `details` | object | 是 | 任意 JSON 对象（不得含密钥、令牌、题目原文或个人信息） |
| `target_version` | integer | 是 | ≥ 1 |
| `created_at` | string | 是 | 非空时间字符串 |

### 4.6 figures.jsonl（题目图像，17 个允许键；SQL 表 18 列）

`figures.jsonl` 不在 `shared/schemas/` 的 12 个契约 schema 内，按 `figures` 表口径定义。每行只允许以下键；`id`、`image_file` 必填，其余可缺省（缺省值：`question_refs`/`source_refs` 为 `[]`，其余为 null）。`asset_id`、`created_at` 由导入器生成，**不得**出现在包内（出现报 `UNKNOWN_FIELD`）；`image_file` 只用于定位图像字节，不写入 `figures` 表。

| 键 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 非空，文件内唯一；被 `stem.figure_refs`、`original_image_refs` 引用 |
| `book_id` | string \| null | 否 | 书籍/资料 ID |
| `pdf_page` | integer \| null | 否 | ≥ 1 或 null |
| `printed_page` | string \| null | 否 | 印刷页码 |
| `label` | string \| null | 否 | 图号/标签 |
| `caption` | string \| null | 否 | 图注 |
| `kind` | string \| null | 否 | 图像类别（自由字符串） |
| `question_refs` | array | 否 | 非空 string 列表（关联题目 ID） |
| `image_file` | string | 是 | 相对包根/`--root` 的图像路径（只用于读取图像字节） |
| `image_type` | string \| null | 否 | 图像类型说明（自由字符串） |
| `image_bytes` | integer \| null | 否 | ≥ 0 或 null |
| `image_px` | string \| null | 否 | 像素尺寸文本，如 `320x120` |
| `original_bbox_px` | array \| null | 否 | JSON 数组或 null |
| `description_md` | string \| null | 否 | Markdown 说明 |
| `drawing_spec` | object \| null | 否 | JSON 对象或 null（写入同名列时由导入器 `json.dumps(ensure_ascii=False)` 序列化） |
| `source_refs` | array | 否 | 非空 string 列表（出处 ID） |
| `status` | string \| null | 否 | 自由字符串或 null |

图像校验：文件必须存在、非空；扩展名只能是 `.png`/`.jpg`/`.jpeg`/`.webp`；manifest 给出 `figures` 清单时，`image_file` 必须与清单 `file` 一致、扩展名推断的 media_type 必须与清单 `media_type` 一致、实际字节的 SHA-256 与大小必须等于清单 `sha256`/`size_bytes`。

## 5. 校验脚本

[tools/import_template/validate_import_package.py](../../tools/import_template/validate_import_package.py)，纯标准库（Python 3.12+）：

```powershell
.\.venv\Scripts\python.exe tools/import_template/validate_import_package.py shared/import-templates/sample-import
.\.venv\Scripts\python.exe tools/import_template/validate_import_package.py --entities-dir <实体目录> --root <根目录>
```

- 成功：stdout 输出 `{"ok": true, "errors": [], "counts": {"sources": n, "knowledge_nodes": n, "knowledge_edges": n, "questions": n, "audit_logs": n, "figures": n}}`，退出码 0。
- 失败：`ok=false`，`errors` 每项为 `{"file": 相对文件, "line": 行号或 0, "code": 错误码, "message": 固定说明}`，退出码 1。`message` 只含字段路径/期望类型/错误码说明，**不含字段值、题干、答案、图像内容或路径以外的东西**；`file` 为相对路径（manifest 错误为 `manifest.json`，文件级错误行号为 0）。
- `--entities-dir <dir> --root <dir>` 模式：读取 `<dir>/*.jsonl`（五个实体文件与 `figures.jsonl` 可缺省，按空处理）；`figures.jsonl.image_file` 相对 `--root`；没有 manifest 清单时 media_type 由扩展名推断。该模式用于把 `corpus/entities` 之类的实体目录直接交给导入器（本仓库不包含、不读取该目录内容）。
- 默认严格校验 `questions.content_hash` 与现行口径重算值一致；校验脚本命令行不提供放宽开关。导入器 `--rehash` 在内部以 `allow_legacy_content_hash=True` 调用同一套加载逻辑，仅跳过“哈希值与现行口径不一致”这一项检查（字段类型/格式、引用闭合、图像等其余校验照常）。

错误码一览：

| code | 含义 |
| --- | --- |
| `PACKAGE_NOT_FOUND` | 包目录/实体目录/根目录不存在 |
| `MANIFEST_MISSING` | `manifest.json` 不存在 |
| `MANIFEST_INVALID_JSON` | `manifest.json` 不可读或不是合法 JSON |
| `MANIFEST_NOT_OBJECT` | `manifest.json` 顶层不是对象 |
| `UNSUPPORTED_FORMAT_VERSION` | `format_version` 不是 `q1-import-v1` |
| `MISSING_FIELD` / `UNKNOWN_FIELD` / `INVALID_TYPE` / `INVALID_VALUE` | 字段缺失 / 未知字段 / 类型错 / 枚举、范围、格式不满足 |
| `INVALID_JSON` / `DUPLICATE_KEY` / `INVALID_OBJECT` / `INVALID_ENCODING` | JSONL 行非法 / 对象内重复键 / 行不是对象 / 文件不可读为 UTF-8 |
| `ENTITY_FILE_MISSING` | `manifest.entities` 指向的 JSONL 文件不存在 |
| `INVALID_PATH` | manifest/figures 中的路径是绝对路径、含反斜杠、含 `..`/`.`/空段或越出包根/`--root` |
| `DUPLICATE_ID` / `DUPLICATE_EDGE` / `SELF_LOOP_EDGE` / `PARENT_CYCLE` | id 重复 / 边重复 / 边自环 / `parent_id` 成环 |
| `BROKEN_REF` | 引用闭合失败（`parent_id`、`sources`、`knowledge_points`、`figure_refs`、`original_image_refs`、边两端、`audit_logs.target_id`） |
| `CONTENT_HASH_MISMATCH` | `questions.content_hash` 与现行口径重算值不一致（默认严格；`--rehash` 由导入器重算覆盖） |
| `DUPLICATE_CONTENT_HASH` | 仅 `--rehash` 导入器：重算后的 `content_hash` 在包内重复，或与库中其他题目（不同 id）重复；整体回滚、退出 1 |
| `REHASH_UNAVAILABLE` | 仅 `--rehash` 导入器：无法加载服务端现行口径的 `compute_content_hash` |
| `FIGURE_FILE_MISSING` / `FIGURE_FILE_EMPTY` / `FIGURE_TYPE_UNSUPPORTED` | 图像不存在 / 为空 / 扩展名不受支持 |
| `FIGURE_FILE_MISMATCH` / `FIGURE_TYPE_MISMATCH` / `FIGURE_SHA256_MISMATCH` / `FIGURE_SIZE_MISMATCH` | 图像与 manifest `figures` 清单的 file / media_type / sha256 / size_bytes 不一致 |
| `MANIFEST_FIGURE_UNKNOWN` | manifest `figures` 清单里的 `figure_id` 不在 `figures.jsonl` 中 |

## 6. 通用导入器

[tools/import_template/import_entities.py](../../tools/import_template/import_entities.py)，标准库 + `sqlite3`：

```powershell
# 包目录模式
.\.venv\Scripts\python.exe tools/import_template/import_entities.py --package shared/import-templates/sample-import --db <sqlite 路径> --files-dir <资产目录>
# 实体目录模式（figures.jsonl.image_file 相对 --root）
.\.venv\Scripts\python.exe tools/import_template/import_entities.py --entities-dir <实体目录> --root <根目录> --db <sqlite 路径> --files-dir <资产目录>
# 只校验不写库不写文件
.\.venv\Scripts\python.exe tools/import_template/import_entities.py --package shared/import-templates/sample-import --db <sqlite 路径> --files-dir <资产目录> --dry-run
# 旧口径 content_hash 兼容：按现行口径重算并覆盖（默认关闭，不带时严格校验）
.\.venv\Scripts\python.exe tools/import_template/import_entities.py --entities-dir <实体目录> --root <根目录> --db <sqlite 路径> --files-dir <资产目录> --rehash
# 旧口径包先 dry-run 看重算计划（不写库不写文件；输出 rehashed 为按现行口径重算后哈希发生变化的题目行数）
.\.venv\Scripts\python.exe tools/import_template/import_entities.py --entities-dir <实体目录> --root <根目录> --db <sqlite 路径> --files-dir <资产目录> --dry-run --rehash
```

流程与语义：

1. 先调用校验脚本同一套加载逻辑做完整校验；有错误直接退出 1，不连接数据库、不写文件。
2. 通过后把仓库 `server/` 加入 `sys.path`，`from app.db import connect, apply_migrations`；`connect(db)` 后 `apply_migrations(conn)`。再用 `PRAGMA table_info(<表>)` 逐表核对列清单与迁移 SQL 完全一致（不一致报 `SCHEMA_MISMATCH` 并退出 1）；所有 INSERT 的列名来自该实际列清单，表名只来自白名单常量，值全部参数化绑定。
3. 单事务 `BEGIN IMMEDIATE` 内按依赖顺序导入：
   - `assets`：图像字节 → SHA-256 → 落盘 `<files-dir>/sha256/<前2位>/<sha256>`（临时文件 + `os.replace` 原子写入；已存在且哈希一致则复用）。`assets` 行按 `sha256` 去重：不存在才新建（`id = "ast_" + uuid4().hex`、`kind = 'crop'`、`media_type` 取 manifest 声明或扩展名推断、`size_bytes` 为实际字节数、`width`/`height` 对 PNG 从 IHDR 读取、`original_filename` 为图像 basename 截断 200 字符、`created_at` 为当前 UTC 毫秒）；已存在则复用其 `id`。
   - `figures`：`asset_id` 取对应资产行 id，`created_at` 为导入时刻；`drawing_spec`/`original_bbox_px`/`question_refs`/`source_refs` 以 JSON 文本写入；`image_file` 不落表。
   - `sources` → `knowledge_nodes`（按 `parent_id` 拓扑排序：父先于子，同层保持文件顺序，环直接报错）→ `knowledge_edges` → `questions` → `audit_logs`。
   - JSON 列以 `json.dumps(value, ensure_ascii=False, allow_nan=False)` 序列化；`variation` 为 null 时写 SQL NULL；`key_point`/`difficult_point` 布尔转 0/1。
4. 幂等与冲突：每张表按主键 `id` 查已有行。已存在且内容一致（JSON 列按解析后的对象语义比较；`figures.created_at` 等导入器生成列不参与比较）→ 计入 `skipped`；同 `id` 但内容不同 → 报 `CONFLICT_EXISTING_ROW`（message 只含表名与首个不同列名，不含值/原文），整体 `ROLLBACK`，本次新写入的资产文件被删除，退出码 1。`assets` 以 `sha256` 复用，同一图像被多个 figure 引用只产生一条资产行。
5. `--dry-run`：只做校验；不调用 `connect`、不创建/迁移数据库、不创建 `files-dir`，输出 `imported`/`skipped` 全 0、`assets_written: 0` 的报告。带 `--rehash` 时同样执行重算与包内重复检测（不写库）：`rehashed` 为按现行口径重算后哈希发生变化的包内题目行数（即首次真实导入将重算改写的计划数）；包内重算后重复同样报 `DUPLICATE_CONTENT_HASH`、退出 1（库内重复无法在 dry-run 检查，因为不连接数据库）。
6. `--rehash`（兼容开关，默认关闭）：关闭时行为不变——旧口径 `content_hash` 与现行口径重算值不一致仍报 `CONTENT_HASH_MISMATCH` 并退出 1。开启后：
   - 加载包时不再因旧口径哈希与现行口径重算值不同而报 `CONTENT_HASH_MISMATCH`（字段格式/引用/其他校验照常）。
   - 写入任何行之前，对每道题调用 `app.repositories.questions.compute_content_hash(row)`（现行口径：`subject`、`question_form`、`stem` 对象、`options`、`answer` 五项规范化 JSON 的 SHA-256）重算并覆盖 `content_hash`，不修改其他字段。
   - 重算后若出现重复 `content_hash`：包内两题相同，或与库中其他题目（不同 `id`）相同 → 报 `DUPLICATE_CONTENT_HASH`（message 只含 `table 'questions'` 与 `content_hash`，不含原文），整体 `ROLLBACK`、清理本次新写的资产文件、退出 1。
   - `rehashed` 计数：真实运行时计本次**新建写入**且 `content_hash` 被重算改写的题目数（已存在同 `id` 内容一致被 `skipped` 的不计，所以首次修正为 n，重复导入同一旧口径包为 0）；`--dry-run` 时计按现行口径重算后哈希发生变化的包内题目行数（计划值）。关闭 `--rehash` 时恒为 0。
   - 幂等：首次 `--rehash` 导入后库中 `content_hash` 为现行口径；重复导入同一旧口径包（仍带 `--rehash`）时，包内哈希被重算为相同新值、与库中已有行逐列一致 → 全部 `skipped`、`imported` 全 0、`rehashed` 0。
7. 输出：stdout 一行 JSON。成功 `{"ok": true, "dry_run": false, "imported": {表: 新建行数}, "skipped": {表: 已存在跳过数}, "assets_written": 本次新写入资产文件数, "rehashed": 本次重算改写题目数}`；`imported`/`skipped` 的键固定为 `assets`、`figures`、`sources`、`knowledge_nodes`、`knowledge_edges`、`questions`、`audit_logs`。失败 `{"ok": false, "errors": [{file, line, code, message}]}`，退出码 1；数据库错误统一为 `DATABASE_ERROR`/`MIGRATION_FAILED`/`IO_ERROR`/`IMPORT_FAILED`，重算相关为 `DUPLICATE_CONTENT_HASH`/`REHASH_UNAVAILABLE`，不输出 SQL、堆栈、内部路径或用户原文。

导入器只把包写入 `--db` 指定的 SQLite 与 `--files-dir` 指定的目录，不会向仓库写入任何文件。请把本地数据库与资产目录放在仓库外的本地数据目录或已 gitignore 的 `server/data/`；公开仓库只提交自建模板与自建示例。

SQL 表列数（以迁移 SQL 为准，导入器启动时逐表用 `PRAGMA table_info` 核对）：

| 表 | 列数 | 说明 |
| --- | --- | --- |
| `assets` | 9 | `id`、`sha256`、`media_type`、`size_bytes`、`kind`、`width`、`height`、`original_filename`、`created_at` |
| `figures` | 18 | `id`、`asset_id`、`book_id`、`pdf_page`、`printed_page`、`label`、`caption`、`kind`、`description_md`、`drawing_spec`、`image_type`、`image_bytes`、`image_px`、`original_bbox_px`、`question_refs`、`source_refs`、`status`、`created_at` |
| `sources` | 17 | 与 4.1 的 17 个字段一一对应 |
| `knowledge_nodes` | 25 | 与 4.2 的 25 个字段一一对应 |
| `knowledge_edges` | 9 | 与 4.3 的 9 个字段一一对应 |
| `questions` | 24 | 与 4.4 的 24 个字段一一对应 |
| `audit_logs` | 11 | 与 4.5 的 11 个字段一一对应 |

## 7. 示例包

[sample-import/](sample-import/) 为自建示例（主题：匀变速直线运动位移），全部内容自编：

- `sources.jsonl`：3 条出处（2 条 `self_authored` + 1 条 `textbook` 目录占位，均 `usage_scope=local_only`、`status=draft`）。
- `knowledge_nodes.jsonl`：4 个节点（1 章 + 3 知识点，`volume=人教版 选择性必修第一册`）；文件中子节点故意排在章节点之前，用于验证导入器的 `parent_id` 拓扑排序。
- `knowledge_edges.jsonl`：3 条关系（2 条 `contains` + 1 条 `prerequisite`）。
- `questions.jsonl`：3 道自编短题（选择、解答、实验各 1；实验题 `stem.figure_refs` 与 `original_image_refs` 引用示例图；`content_hash` 已按口径计算）。
- `figures.jsonl` + `figures/ticker-tape-sample.png`：1 条图像记录与 1 张用标准库 `zlib`/`struct` 自建的 320×120 PNG 示意图（486 字节）。
- `audit_logs.jsonl`：空文件（0 字节）。
- `manifest.json`：`format_version=q1-import-v1`，`subject=physics`，`entities` 指向包根下的五个实体 JSONL（`figures.jsonl` 按缺省约定位于包根），`figures` 清单给出图像文件、`media_type=image/png`、`sha256` 与 `size_bytes`。

示例数据经服务端 API 的入库 → 提交审核 → 审核通过 → 按 `status=approved` 查询的链路验证见 `server/tests/test_import_package.py`（注册的首个用户为 admin、其后为 member；member 提交、admin 审核）。

## 8. 边界与注意

- 导入包不执行审核流转：包内 `status` 按原值写入（示例均为 `draft`）；需要发布时走把关台 API（Bearer 认证，`submit_review` / `decide`），审计记录由服务端追加。
- 审计记录只对 `source`/`knowledge_node`/`knowledge_edge`/`question` 四类 `target_type` 做包内闭合；其余类型（题型卡、评分细则、AI 配置等）不在导入包实体范围内。
- `variation.parent_id`、`question_types`、`thinking_methods` 等不要求在包内闭合（可为包外 ID 或标签文本）。
- 旧口径 `content_hash` 只通过导入器 `--rehash` 显式兼容；默认校验/导入保持严格。`--rehash` 不改写除 `questions.content_hash` 之外的任何字段，也不修改库中已存在的其他题目行；重算后重复会整体回滚。
- 校验与导入都不读取 `corpus/`、`tools/data_prep/`、仓库外本地资料根目录（见 AGENTS.md）等本地资料目录；它们只处理命令行显式给出的包目录或实体目录。导入真实资料时，数据库与 `--files-dir` 应指向本地/已忽略路径，不得把其内容提交到仓库或公开文档。
