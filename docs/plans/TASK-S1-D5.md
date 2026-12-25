# TASK-S1-D5 第五天任务卡（2026-12-29：题库 CRUD、内容哈希去重、变式关系、AI 信息字段）

- 状态：active（2026-12-29 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-28 制定（D4 实现落盘、Verifier 复核期间）
- 负责人：Lead（建卡、分派、验收、收尾）；Implementer（D5-01）；Verifier（D5-02）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 4 节 12-29 行、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4 节、[需求 v1.5](../product/requirements-v1.5.md) FR-10（题库，约第 46–51 行）、FR-11（出处签/来源分级）、FR-12（归属）、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 2.2/2.5 节、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[question.schema.json](../../shared/schemas/question.schema.json)、[rubric.schema.json](../../shared/schemas/rubric.schema.json)、[shared/README.md](../../shared/README.md) 第 2/3 节（尤其第 1、5、6、7 条）、[第四天任务卡](TASK-S1-D4.md)

## 0. 通用约束（三张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改已装版本；不改 `server/pyproject.toml`；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；不读 `D:\归档\资料` 与 `corpus/`（并行会话的 V4 数据处理试点产物，非本轮）。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）；不改 `shared/` 契约（发现契约缺口写在交接“建议”）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`（实现者交付前跑全量，确认 D1～D4 回归）。
- 现有基础设施（D1～D4 已交付）：`app.errors`（`AppError`/`BadRequestError`/`NotFoundError`/`ConflictError`/`UnprocessableError` + main 统一处理器）、`app.db.transaction.transaction(conn)`（显式 `BEGIN IMMEDIATE`/`COMMIT`/异常与 BaseException 回滚）、`app.deps.get_db`（连接 + 懒迁移 + 关闭；health/capabilities 不建库）、`app.schemas.sources` 的 `DateTimeUTC`/`HttpUrlString`、`app.schemas.knowledge` 的子模型全必填 + 默认工厂范式、`app.repositories.knowledge` 的 `*_checked` 单事务校验回调与 `IntegrityError` 兜底转译范式、`app.repositories.sources` 的 `now_utc_iso()`/参数化/白名单列/cursor 分页、`server/tests/test_knowledge_api.py` 的 fixture 与 `_assert_*_schema` 辅助范式（均可只读复用，不改它们）。
- 数据库：`0002_business_core` 的 `questions` 表（24 列）已存在；列顺序见 `server/app/db/migrations/0002_business_core.up.sql`。JSON 列（`stem`/`options`/`analysis`/`rubric`/`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`sources`/`variation`/`ai_info`/`original_image_refs`）存 TEXT，带 `json_valid`+`json_type` CHECK；`variation` 可空 object；`questions.owner_account_id` 可空、无跨表 FK；`idx_questions_content_hash` 为非唯一索引（表允许同 hash 多行，去重由应用层保证）；`questions.version` 整数默认 1；`status` 审核枚举 6 项；`ownership` 枚举 `local|personal|global` 默认 `local`。
- 所有 SQL 必须参数化；不得把数据库路径、SQL、堆栈、内部异常原文返回给客户端或写进日志；请求/响应模型用 Pydantic v2（`BaseModel`，`extra="forbid"` 拒绝未知字段）。
- 完成后由 Lead 把任务卡状态改 `done` 并汇总；子 Agent 不直接改 `TASK-S1-D5.md` / `STATUS.md` / `CHANGELOG.md` / `START-HERE.md` / `PLAN-20261225-正式开工.md`。

## TASK-S1-D5-01 题库数据层、校验与 API（Implementer）

| 字段 | 内容 |
| --- | --- |
| 目标 | 在已有 `questions` 表上实现题目 CRUD/API：严格 Schema 模型（题干/选项/解析/评分细则/AI 信息）、服务端 SHA-256 内容哈希去重、变式关系（父题存在性/自引用/环检测/删除保护）、过滤与分页、离线 API 测试 |
| 输入 | `shared/schemas/question.schema.json`（全文，字段/子结构/枚举/required）、`shared/schemas/rubric.schema.json`（内联 rubric 字段对照）、`shared/README.md` 第 2/3 节（第 1、5 条）、需求 v1.5 FR-10/FR-11/FR-12、`server/app/errors.py`、`server/app/db/transaction.py`、`server/app/deps.py`、`server/app/schemas/sources.py`、`server/app/schemas/knowledge.py`、`server/app/repositories/knowledge.py`、`server/app/api/knowledge.py`、`server/app/api/__init__.py`、`server/app/main.py`、`server/app/db/migrations/0002_business_core.up.sql`（`questions` 定义）、`server/tests/test_knowledge_api.py` |
| 允许写的路径 | 新建：`server/app/schemas/questions.py`、`server/app/repositories/questions.py`、`server/app/api/questions.py`、`server/tests/test_questions_api.py`；修改：`server/app/api/__init__.py`（仅追加导出 `questions_router`，保留 `health_router`/`sources_router`/`knowledge_router`）、`server/app/main.py`（仅追加 `include_router(questions_router, prefix=API_V1_PREFIX)`，不改其他行为） |
| 产出/验收 | 见下方“D5-01 实现规格”与“D5-01 测试要求”。全量 `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（≥1267 + 新增）；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过；`git status --short` 无 `*.db` 残留（测试库全在 `tmp_path`；`server/data/` 不被创建）。 |
| 依赖/并行 | 依赖 D2-01 的 `questions` 表与 D3/D4 的基础设施（均已交付）；单独执行。 |
| 负责人/状态 | implementer-d501 / done |

验证记录（Lead 验收，2026-12-29）：首轮 `test_questions_api.py` 449 passed、全量 `1716 passed`；Lead 复核发现子模型“显式提供但省略必填子字段取默认”的宽松口径与 `question.schema.json` required / D4 严格口径不一致，裁决收紧（Lead 已更新本卡第 37–45 行与第 91 行）；`implementer-d501` 修正：`Stem`（text/latex/figure_refs）、`AnalysisStep`（index/content/basis）、`Analysis`（steps/note）、`InlineRubric`（rubric_id/total_points/scoring_points）、`Variation`（parent_id/variation_type/change_note）、`QuestionAiInfo`（6 子字段）全部无默认必填；显式提供子对象缺任一 required 子字段 → 422，只有省略整个 `analysis`/`rubric`/`ai_info` 才走默认工厂；`{"variation": null}` 仍合法清除；PATCH 同样严格；测试补创建/PATCH 缺子字段 422 与显式 null 值合法用例。修正后 `test_questions_api.py` → 481 passed；全量 `pytest server/tests -q` → `1748 passed`（1267 基线 + 481；Lead 复跑 282.86s）；`ruff check`/`format --check` 通过（33 files）；真实 uvicorn 冒烟通过并清理。实现：`schemas/questions.py`（6 枚举 + 8 子模型 + Create/Update/Out/ListOut）、`repositories/questions.py`（`compute_content_hash`、`create_question_checked`/`update_question_checked`/`delete_question_checked`、`list_questions`、`variation_parent_chain_contains`、`_translate_integrity_error`）、`api/questions.py`（5 路由 + 变式校验）、`test_questions_api.py` 481 条；`main.py`/`api/__init__.py` 仅追加 `questions_router`。Verifier 复核通过（无必须修复项），见下。

### D5-01 实现规格

**1. Pydantic 模型（`server/app/schemas/questions.py`，Pydantic v2，`ConfigDict(extra="forbid")`，枚举用 `StrEnum`）**

枚举：`QuestionSubject`（与 `knowledge_node.subject` 同 10 项：`chinese|math|english|physics|chemistry|biology|politics|history|geography|other`，可复用 `knowledge.Subject` 或自定义同值）、`QuestionForm`（`choice|fill_blank|solution|experiment`）、`QuestionDifficulty`（`basic|medium|gaokao_final|qiangji_reference|extension`）、`QuestionStatus`（`draft|pending_review|approved|approved_with_changes|rejected|archived`）、`QuestionOwnership`（`local|personal|global`）、`VariationType`（`original|variant_a|variant_b|variant_c|same_type|same_method_hard`）。

子模型（严格对应 Schema，`extra="forbid"`，**全部 required 子字段无默认值**：显式提供子对象时缺任一子字段 422、多余字段 422；**省略整个子对象**时由 Create/Update 的默认工厂补全完整合法对象，同 D4 范式。Lead 2026-12-29 裁决：统一采用 D4 严格口径，不允许“显式提供子对象但省略部分必填子字段”）：
- `Stem`：`text: str`（min_length 1）、`latex: list[str]`、`figure_refs: list[str]`（每项 min_length 1）——三者全部必填、无默认；`stem` 在 Create 中必填（不能省略整个对象）。
- `QuestionOption`：`key: str`（min_length 1）、`content: str`（min_length 1）——两者必填。
- `AnalysisStep`：`index: int`（ge=1）、`content: str`（min_length 1）、`basis: str | None`——三者全部必填（`basis` 可为 null）。
- `Analysis`：`steps: list[AnalysisStep]`、`note: str | None`——两者全部必填（`note` 可为 null）。
- `ScoringPoint`：`id: str`（min_length 1）、`description: str`（min_length 1）、`points: float`（ge=0；Schema `number`，Pydantic `float`/`int|float` 均可，输出数值）、`award_conditions: str`（min_length 1）、`deduction_conditions: str | None`、`norm_requirements: str | None`——6 子字段全部必填（后两者可为 null）。
- `InlineRubric`：`rubric_id: str | None`、`total_points: float | None`（ge=0，None 允许）、`scoring_points: list[ScoringPoint]`（可为空数组，非主观题）——三者全部必填。
- `Variation`：`parent_id: str | None`、`variation_type: VariationType`、`change_note: str`（min_length 1）——三者全部必填（`parent_id` 可为 null；`change_note` 是 Schema required，`original`/无变式题也需给出，可为说明性文本如“原题”；`variation` 整体可为 `null`（无关系题））。
- `QuestionAiInfo`：`generated: bool`、`model: str | None`、`prompt_version: str | None`、`generated_at: DateTimeUTC | None`、`validated: bool | None`、`notes: str | None`——6 子字段全部必填（`generated_at` 带时区，统一转 UTC 毫秒串存储）。
- 默认工厂（**仅用于“省略整个子对象”**）：`Analysis(steps=[], note=None)`、`InlineRubric(rubric_id=None, total_points=None, scoring_points=[])`、`QuestionAiInfo(generated=False, model=None, prompt_version=None, generated_at=None, validated=None, notes=None)`；Create 中 `analysis=Analysis()`、`rubric=InlineRubric()`、`ai_info=QuestionAiInfo()`、`variation=None`；`stem` 必填无默认。
- 字符串列表项（`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`sources`/`original_image_refs`/`latex`/`figure_refs`）：`list[str]`，每项 `min_length 1`（`latex` 项按 Schema `items: {"type":"string"}` 不强制非空；其余按 Schema minLength 1 校验）。

请求模型：
- `QuestionCreate`：`subject: QuestionSubject`、`question_form: QuestionForm`、`stem: Stem`（必填；或省略给默认工厂？Schema stem required object 且 text minLength 1，定为**必填**，不给默认，避免产生空题干）、`options: list[QuestionOption] = []`、`answer: str`（min_length 1，必填）、`analysis: Analysis = Analysis()`、`rubric: InlineRubric = InlineRubric()`、`knowledge_points: list[str] = []`、`question_types: list[str] = []`、`thinking_methods: list[str] = []`、`literacies: list[str] = []`、`difficulty: QuestionDifficulty = QuestionDifficulty.basic`、`sources: list[str] = []`、`variation: Variation | None = None`、`ai_info: QuestionAiInfo = QuestionAiInfo()`、`ownership: QuestionOwnership = QuestionOwnership.local`、`owner_account_id: str | None = None`、`original_image_refs: list[str] = []`。不接受 `id`/`content_hash`/`status`/`version`/`created_at`/`updated_at`（`extra="forbid"` → 422）。创建后 `status="draft"`、`version=1`、`content_hash` 由服务端计算。
- `QuestionUpdate`：所有可更新字段可选默认 None，`model_fields_set` 区分未提供与显式 null：`subject`、`question_form`、`stem`、`options`、`answer`、`analysis`、`rubric`、`knowledge_points`、`question_types`、`thinking_methods`、`literacies`、`difficulty`、`sources`、`variation`（可显式 null 清除变式关系）、`ai_info`、`status`、`ownership`、`owner_account_id`（可显式 null）、`original_image_refs`。不可空字段（`subject`/`question_form`/`stem`/`options`/`answer`/`analysis`/`rubric`/`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`difficulty`/`sources`/`ai_info`/`status`/`ownership`/`original_image_refs`）显式 null → 422；不允许 `id`/`content_hash`/`version`/`created_at`/`updated_at`（422）；空 `{}` → 400 `EMPTY_UPDATE`。
- `QuestionOut`：与 `question.schema.json` 的 24 个字段一一对应（`id`、`subject`、`question_form`、`stem`、`options`、`answer`、`analysis`、`rubric`、`knowledge_points`、`question_types`、`thinking_methods`、`literacies`、`difficulty`、`sources`、`variation`、`ai_info`、`status`、`ownership`、`owner_account_id`、`content_hash`、`original_image_refs`、`version`、`created_at`、`updated_at`），`extra="forbid"`；子模型复用上面定义；`variation` 为 `Variation | None`；时间为 `str`（存库 UTC ISO 原样）。
- `QuestionListOut`：`items: list[QuestionOut]`、`next_cursor: str | None = None`。

**2. 内容哈希与去重（服务端权威，`repositories/questions.py` 或 `schemas/questions.py` 纯函数）**

- `compute_content_hash(data: dict) -> str`：取规范化内容的 canonical JSON，字段固定为 `subject`、`question_form`、`stem`、`options`、`answer` 五项（`json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`），UTF-8 编码后 `hashlib.sha256(...).hexdigest()`（64 位小写十六进制，符合表 CHECK）。`stem` 含 `text`/`latex`/`figure_refs` 全量；`options` 按顺序（顺序不同视为不同题）；`answer` 原文；`subject`/`question_form` 参与。`knowledge_points`/`question_types`/`difficulty`/`sources`/`ai_info`/`variation`/`ownership` 等**不参与**哈希（改这些不改 hash）。在 `repositories/questions.py` 模块 docstring 与 `server/README.md`（Lead 收尾时）写明此规范化口径。
- 创建去重：在 `create_question_checked` 的单个 `BEGIN IMMEDIATE` 事务内先算 hash，再 `SELECT id FROM questions WHERE content_hash = ? ORDER BY id LIMIT 1`；存在 → 抛 `ConflictError("QUESTION_DUPLICATE", ..., details={"existing_id": existing_id})`（409）；不存在 → INSERT（`id = "q_" + uuid4().hex`、`status='draft'`、`version=1`、`created_at=updated_at=now`）→ 回读返回。并发相同内容创建：`BEGIN IMMEDIATE` 写锁串行化，后到者见已有行 → 409（测试需确定性覆盖，见下）。
- PATCH 重算：若 patch 含任一哈希输入字段（`subject`/`question_form`/`stem`/`options`/`answer`），在 `update_question_checked` 的同一 `BEGIN IMMEDIATE` 事务内基于“最新现有行 + patch”合并后的完整内容重算 hash；若新 hash 与**其他**题目（`id <> 当前id`）重复 → 409 `QUESTION_DUPLICATE`（details `{"existing_id": ...}`）且整体回滚、数据不变；与自身相同不报；未改哈希输入字段时 hash 不变。更新成功 `version = version + 1`、`updated_at = now`。
- `GET /api/v1/questions?content_hash=<64hex>`：按 hash 精确过滤（用于查重结果定位）；hash 非 64 位小写 hex 由 query 校验 → 422 `VALIDATION_ERROR`（可用 `Query(pattern=r"^[0-9a-f]{64}$")`）。

**3. 变式关系校验（`api/questions.py` 纯函数或 `repositories/questions.py`，全部在写事务内基于最新行）**

- `variation` 为 `null`：无变式关系，合法。
- `variation` 非 null：`variation_type == "original"` 时 `parent_id` 必须为 `null`，否则 422 `INVALID_VARIATION`（`details={"field": "variation.parent_id"}`）；`variation_type != "original"` 且 `parent_id` 非空时：父题必须存在，否则 404 `QUESTION_NOT_FOUND`（`details={"field": "variation.parent_id"}`）；`parent_id == 当前题目 id` → 422 `SELF_VARIATION`（`details={"field": "variation.parent_id"}`）；沿父题 `variation.parent_id` 链向上（用 `json_extract(variation, '$.parent_id')` 逐级查询，深度上限 1000 防异常数据死循环）若遇到当前题目 id → 422 `VARIATION_CYCLE`（`details={"field": "variation.parent_id"}`）。非 original 且 `parent_id` 为 null（如无父题的同类型题）允许。
- 节点/来源引用（`knowledge_points`/`question_types`/`sources` 等）只存字符串 ID 引用，**不校验存在性**（与 D4 `sources` 字段口径一致）。
- 删除保护：`DELETE /api/v1/questions/{id}` 不存在 → 404 `QUESTION_NOT_FOUND`；若有其他题目 `variation.parent_id == id`（`SELECT 1 FROM questions WHERE json_extract(variation, '$.parent_id') = ? LIMIT 1`，在删除事务内检查）→ 409 `QUESTION_HAS_VARIANTS`（`details={}`）不删除；否则事务内删除 → 204 无 body。
- `PATCH` 删除/清除变式关系：`{"variation": null}` 允许（清除），不影响曾引用它的子题（子题仍指向它，作为父题被保护）。

**4. 仓储层（`server/app/repositories/questions.py`，参数化 SQL、固定列清单）**

- `QUESTION_COLUMNS`（24 列，顺序与表一致）；`new_question_id()` → `q_` + uuid4 hex；`now_utc_iso()`（复用或同语义 UTC 毫秒）；JSON 列 `json.dumps(ensure_ascii=False)`/`json.loads`；`create_question_checked(conn, data, check)` / `update_question_checked(conn, question_id, patch, check)` / `delete_question_checked(conn, question_id, check)`（或等价命名，单事务内“读/合并→check 回调（可抛 AppError 整体回滚）→写→回读”，回调纯计算快速；参照 D4 `repositories/knowledge.py` 的 `*_checked` 与 `_translate_*_integrity_error` 兜底）；`get_question(conn, id)`、`list_questions(conn, *, subject=None, question_form=None, difficulty=None, status=None, ownership=None, knowledge_point=None, content_hash=None, parent_id=None, variation_type=None, limit, cursor=None)`、`question_exists`、`count_variants(conn, id)`（可选）。`list_questions` 过滤：`knowledge_point` 用 `EXISTS (SELECT 1 FROM json_each(questions.knowledge_points) WHERE value = ?)`；`parent_id` 用 `json_extract(variation, '$.parent_id') = ?`；`variation_type` 用 `json_extract(variation, '$.variation_type') = ?`；均按 `id` 升序、`cursor` 用 `id > ?`、`LIMIT limit+1`。`IntegrityError` 兜底转译为 409/422（不得 500）。

**5. 路由（`server/app/api/questions.py`，`APIRouter(tags=["questions"])`，前缀 `/api/v1` 由 main 挂载）**

| 方法/路径 | 行为 |
| --- | --- |
| `POST /questions` | 201 + `QuestionOut`；计算 hash → 查重（重复 409 `QUESTION_DUPLICATE`，`details={"existing_id": ...}`）→ 变式校验 → 落库 |
| `GET /questions` | 200 + `QuestionListOut`；query：`subject`、`question_form`、`difficulty`、`status`、`ownership`（可选枚举，非法 422）、`knowledge_point`（可选 str）、`content_hash`（可选，pattern 64 位小写 hex，非法 422）、`parent_id`（可选 str）、`variation_type`（可选枚举）、`limit`（默认 50，ge=1 le=200）、`cursor` |
| `GET /questions/{question_id}` | 200 + `QuestionOut`；404 `QUESTION_NOT_FOUND` |
| `PATCH /questions/{question_id}` | 200 + `QuestionOut`；404/400/422/409 规则见上；`version` 自增、`updated_at` 刷新 |
| `DELETE /questions/{question_id}` | 204 无 body；404/409 `QUESTION_HAS_VARIANTS` |

- 错误 message 用稳定英文短句（如 `"Question not found"`），不含内部信息；404 `details={}`；`QUESTION_DUPLICATE` 的 `details` 仅含 `{"existing_id": "<id>"}`（安全的结构化字段，不回显题目原文）。
- `main.py` 仅追加 `questions_router` 的 import 与 `include_router(questions_router, prefix=API_V1_PREFIX)`。

**6. 测试（`server/tests/test_questions_api.py`，pytest 离线，全部 `tmp_path`）**

- fixture 参考 `test_knowledge_api.py`：`monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "questions-test.db"))` + `with TestClient(create_app())`；辅助 `make_question(client, **overrides)`、`_assert_question_schema(payload)`（用 `Draft202012Validator(question.schema.json)` 校验，不依赖可选 format 插件）、`_assert_error(resp, status, code)`。每条用例独立 DB。
- 至少覆盖（建议 150+ 用例）：
  1. 最小创建 201：`subject`、`question_form`、`stem{text, latex: [], figure_refs: []}`（三个必填子字段齐全）、`answer` → 默认 `options=[]`、`analysis={steps:[],note:null}`、`rubric={rubric_id:null,total_points:null,scoring_points:[]}`、`knowledge_points=[]`、`question_types=[]`、`thinking_methods=[]`、`literacies=[]`、`difficulty="basic"`、`sources=[]`、`variation=null`、`ai_info={generated:false,其余 null}`、`status="draft"`、`ownership="local"`、`owner_account_id=null`、`original_image_refs=[]`、`version=1`、`id` 以 `q_` 开头（长度 34）、`content_hash` 为 64 位小写 hex 且等于独立按规格重算的值、时间 UTC ISO 带时区；响应通过 `question.schema.json` 校验。
  2. 全字段创建 201：含完整 `stem{text,latex,figure_refs}`、`options`（多选）、`analysis.steps`（多步含 basis）、`rubric`（`rubric_id`、`total_points`、多个 `scoring_points` 含全部 6 子字段）、`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`sources`/`original_image_refs`、`difficulty="medium"`、`variation={parent_id: 先建的父题 id, variation_type:"variant_a", change_note:"换数据"}`、`ai_info={generated:true, model:"REPLACE_ME", prompt_version:"v1", generated_at:"2026-12-29T08:00:00+08:00", validated:true, notes:"..."}`、`ownership="personal"`、`owner_account_id="acc_1"`；读回一致；`generated_at` 转 UTC 毫秒串；响应通过 schema 校验。
  3. 创建校验 422（`VALIDATION_ERROR`）：缺 `subject`/`question_form`/`stem`/`answer`；空 `answer`；`stem` 缺 `text`/空 `text`/多余子字段；`options` 缺 `key`/`content`/空串/多余子字段；`analysis.steps` 项缺字段/`index=0`/空 `content`/多余字段；`rubric.scoring_points` 项缺字段/`points=-1`/空 `description`；`total_points=-1`；`difficulty`/`subject`/`question_form`/`ownership` 非法枚举；`knowledge_points` 含空串；`variation` 缺 `change_note`/非法 `variation_type`/多余字段；`ai_info` 缺子字段/`generated_at` naive 无时区/多余字段；未知顶层字段（`id`/`content_hash`/`status`/`version`/`created_at`）；`ai_info` 显式 null 值（`model:null` 允许，`generated:null` 422）。错误格式统一且无堆栈/路径/SQL。
  4. 内容哈希与去重：同内容（同 subject/question_form/stem/options/answer）第二次 POST → 409 `QUESTION_DUPLICATE`，`details={"existing_id": <第一题 id>}`，列表中仍 1 条；改 `answer` 再 POST → 201 且 hash 不同；改 `options` 顺序 → hash 不同可创建；改 `stem.latex` → hash 不同；改 `knowledge_points`/`sources`/`difficulty`/`ai_info` → hash 不变（同内容仍重复 409）；不同 `subject` 或不同 `question_form` → hash 不同可创建；`GET /questions?content_hash=<hash>` 精确返回该题、随机 hash 返回空列表、非法 hash（长度/大写/非 hex）→ 422；`GET /questions?content_hash=<hash>&subject=math` 组合过滤；PATCH 改 `answer` → hash 变化且新值等于独立重算；PATCH 改 `answer` 为与另一题相同 → 409 `QUESTION_DUPLICATE` 且数据不变；PATCH 只改 `difficulty`/`knowledge_points` → hash 不变、version 自增；PATCH 把内容改回原值（与自身 hash 相同）不报重复。
  5. 并发去重（确定性）：两线程各自 `TestClient` 并发 POST 相同内容（`threading.Barrier`/Event 同步，带超时保护、join、连接关闭），结果恰为 1 个 201 + 1 个 409 `QUESTION_DUPLICATE`（或等价只出现允许结果），最终该 hash 只有 1 条；不出现 500。
  6. 变式关系：父题存在时创建 `variant_a`/`variant_b`/`variant_c`/`same_type`/`same_method_hard` 子题 201；`original` + `parent_id=null` 201；`original` + 非空 `parent_id` → 422 `INVALID_VARIATION`；`parent_id` 不存在 → 404 `QUESTION_NOT_FOUND`（details `{"field": "variation.parent_id"}`）；自引用 → 422 `SELF_VARIATION`；两题互相为父（A 改 parent=B，B 的 parent=A）→ 422 `VARIATION_CYCLE`；三级环（A←B←C，PATCH A.parent=C）→ 422 `VARIATION_CYCLE` 且数据不变；`GET /questions?parent_id=<父id>` 返回所有直接子题（含各变式类型）；`GET /questions?variation_type=variant_a` 过滤；`GET /questions?parent_id=<父>&variation_type=variant_b` 组合；`PATCH {"variation": null}` 清除变式关系（变回无关系题，`parent_id` 过滤不再命中）；清除后父题无子题即可删除；有子题引用的父题 DELETE → 409 `QUESTION_HAS_VARIANTS` 且父题仍在；先删子题再删父题 204；`PATCH` 把子题 `variation` 改为另一父题成功；`PATCH` 改父题 `parent_id` 到自己的后代 → 422。
  7. PATCH：逐字段部分更新（`subject`/`question_form`/`stem`/`options`/`answer`/`analysis`/`rubric`/`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`difficulty`/`sources`/`variation`/`ai_info`/`status`/`ownership`/`owner_account_id`/`original_image_refs`）生效且其余不变；`{"owner_account_id": null}`、`{"variation": null}` 清空；不可空字段显式 null（`name` 式如 `{"stem": null}`、`{"answer": null}`、`{"options": null}`、`{"ai_info": null}`、`{"subject": null}`）→ 422；带 `id`/`content_hash`/`version`/`created_at` → 422；空 `{}` → 400 `EMPTY_UPDATE`；不存在 → 404 `QUESTION_NOT_FOUND`；`version` 1→2→3；`updated_at` 刷新；PATCH `stem` 后 `content_hash` 重算正确。
  8. 列表过滤与分页：`subject`/`question_form`/`difficulty`/`status`/`ownership`/`knowledge_point`/`content_hash`/`parent_id`/`variation_type` 单用与组合；`knowledge_point` 用 `json_each` 精确匹配（数组含该节点 id 才命中，前缀/子串不命中）；非法枚举/`limit=0`/`limit=201` → 422；cursor 翻页无重复无遗漏、最后 `next_cursor is None`；随机大 cursor 返回空列表；`limit=1` 分页覆盖全部。
  9. 与既有资源共存与回归：创建 source（`POST /sources`）与 knowledge node（`POST /knowledge-nodes`）后，创建 question 引用其 id 到 `sources`/`knowledge_points`（仅字符串引用，不校验存在性）；health/capabilities 仍 200 且 `features=[]`；未知路径/405 统一错误格式；SQL 注入字符串作为 `answer`/`stem.text`/过滤参数可存取且表完好；特殊字符/超长 id 路径 404 不 500；跨 `TestClient` 重启持久化；错误响应不含 `Traceback`/`sqlite3`/路径/SQL。
- 不得修改既有测试文件；D5 测试文件全用 `tmp_path`；不产生仓库 DB。

### D5-01 验收命令（必须亲自运行并贴真实输出摘要）

1. `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（记录总数，≥1267 + 新增）。
2. `.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过（需要时只 `ruff format` 自己白名单内文件）。
3. `git status --short --untracked-files=all` 只多出白名单文件；扫描（排除 `.venv/.git/.cache/.tools/.dsh-highres-vision/corpus`）无 `*.db`/`*.db-wal`/`*.db-shm` 新增残留；`server/data/` 未被创建。
4. 可选：真实 uvicorn 冒烟（`Q1_DB_PATH` 指向系统临时目录，测完清理进程与临时目录），记在交接里。

## TASK-S1-D5-02 独立复核（Verifier）

| 字段 | 内容 |
| --- | --- |
| 目标 | 只读独立验证题库 API 的契约一致性、内容哈希去重（含并发）、变式关系（父题/自引用/环/删除保护）、AI 信息字段、SQL 安全、错误格式与测试质量，不替实现者改代码 |
| 输入 | D5-01 产出、`shared/schemas/question.schema.json`、`shared/schemas/rubric.schema.json`、`shared/README.md` 第 3 节、需求 v1.5 FR-10～FR-12、规范 03/04/05、`TASK-S1-D5.md` |
| 允许写的路径 | 无（只读；报告作为消息返回） |
| 产出 | 复核报告：① 全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py` 实测；② 逐路由核对（状态码、字段、默认值、错误码 `QUESTION_NOT_FOUND`/`QUESTION_DUPLICATE`/`QUESTION_HAS_VARIANTS`/`SELF_VARIATION`/`VARIATION_CYCLE`/`INVALID_VARIATION`/`EMPTY_UPDATE`/`VALIDATION_ERROR`、统一错误格式、无内部信息泄露）；③ 用临时目录/`python -c` 额外实测：哈希规范化口径（独立重算与响应一致；哪些字段影响/不影响 hash）、去重 409 的 `details.existing_id`、PATCH 重算与冲突回滚、并发相同内容创建恰 1 成功 1 冲突无 500、变式父题/自引用/多级环/清除/删除保护、过滤（`json_each` 精确匹配）与 cursor 分页、显式 null 与未提供字段区分、`version` 自增、`ai_info` 字段与时间 UTC 转换；④ 响应 JSON 用 jsonschema 对 `question.schema.json` 校验（最小/全字段/变式/AI 生成题；`date-time` 带时区手动解析确认）；⑤ 代码审查：参数化 SQL、事务边界（写操作显式事务、`*_checked` 单事务、异常回滚）、连接关闭、`extra="forbid"`、环检测深度上限、错误 message 无泄露、无真实密钥/个人信息/用户素材；⑥ 白名单核对（无 `server/data/` 创建、无 `*.db` 残留、未改受保护文件/既有测试/D3/D4 文件）；⑦ 结论“通过/不通过 + 必须修复项（文件:行、复现）”。 |
| 验收标准 | 报告基于实际命令输出；发现问题写清文件/行/复现命令；不修改任何文件、不创建 commit/push、不装依赖、不读 `corpus/`。 |
| 依赖/并行 | 依赖 D5-01 完成；与 D5-03 串行（先复核后收尾）。 |
| 负责人/状态 | verifier-d5 / done |

复核记录（verifier-d5，只读；2026-12-29）：**通过，无必须修复项**。独立复跑全量 `1748 passed`（test_questions_api 481 + 既有 1267）、`ruff check`/`format --check` 通过（33 files）、`check_env`（12/1/0）、`check_links`（766 链接/70 文件）、`md_check`（74 文件；发现 Lead 新建的 `TASK-S1-D6.md` 表格未转义 `|` 一处，已由 Lead 修复为 0 问题）。独立主脚本 7062 项检查 0 失败（153 个响应通过 `question.schema.json`、165 个错误响应格式通过）；并发/交错脚本 464 项检查 0 失败。核对结论：5 路由与错误码（`QUESTION_NOT_FOUND`/`QUESTION_DUPLICATE`/`QUESTION_HAS_VARIANTS`/`SELF_VARIATION`/`VARIATION_CYCLE`/`INVALID_VARIATION`/`EMPTY_UPDATE`/`VALIDATION_ERROR`）全部符合；最小/全字段创建默认值正确；严格子模型口径实测：POST/PATCH 显式给 `stem`/`analysis`/`rubric`/`variation`/`ai_info` 缺 required 子字段均 422 不落库，显式 null 值字段齐全 201/200，省略整个 `analysis`/`rubric`/`ai_info` 走默认工厂，`{"variation": null}` 200；独立重算 `content_hash` 与响应一致（含中文/latex/figure_refs/多选项顺序）；改 answer/options 顺序/stem.latex/figure_refs/text/subject/question_form → hash 不同可创建，改 knowledge_points/question_types/thinking_methods/literacies/sources/difficulty/original_image_refs/ownership/owner_account_id/ai_info/variation → hash 不变仍 409；同内容第二次 POST → 409 `details.existing_id` 为第一题；PATCH 改 answer 重算、改成与另一题相同 → 409 整体回滚（version 不变）、只改 difficulty/knowledge_points → hash 不变 version+1；2 线程×6 轮、8 线程×2 轮、混合 10 线程并发 POST → 每轮恰 1×201 + 其余 409 无 500；并发 PATCH 同内容/互设父/环与清除/挂父与删父/改 hash 与 POST 同内容 → 恰一成功或允许结果、无环无孤儿无 lost update；变式 5 类型、`original` 规则、父题不存在 404、自引用/两题/三级环 422、`parent_id`/`variation_type` 过滤、`variation: null` 清除、有子题父题删除 409、先删子再删父 204；AI 信息 6 字段保留、`generated_at` `+08:00` 转 UTC 毫秒；`ownership`/`owner_account_id` 规则正确；SQL 注入 5 组原样存取表完好、14 组特殊/超长 id 404 不 500、165 个错误响应统一格式无泄露；写操作全在显式事务、`*_checked` 回调 `conn.in_transaction=True`、回调抛错整体回滚、`IntegrityError` 兜底（UNIQUE→409、CHECK/NOT NULL→422、其他→500 通用）非 500；连接请求后关闭、health/capabilities 不建库；481 条测试无空洞、全部 `tmp_path`、0 个使用默认 `client`；白名单与 mtime 核对无越权、无 DB 残留。其余登记项见文末“D5 差异登记与遗留项”。

## TASK-S1-D5-03 收尾与台账（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 全量验证、更新接口文档与台账、写交接，保证 12-29 可交接给 12-30 |
| 输入 | D5-01/D5-02 产出与复核报告 |
| 允许写的路径 | `docs/plans/TASK-S1-D5.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md` |
| 产出 | ① 跑全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`（及 `.cache/md_check.py` 若在）并记录真实结果；② 任务卡三卡状态改 `done` 并写验证记录；③ STATUS 任务看板 12-29 行 `done`、下一步 12-30、环境事实、未决问题、交接日志（最新在上）；④ CHANGELOG 追加 12-29 条目；⑤ 开工计划 12-29 行标注完成并追加当日日志；⑥ `server/README.md` 补题库 API 清单、目录与内容哈希口径；⑦ START-HERE 状态同步；无 commit/push。 |
| 验收标准 | 全量 pytest 全绿、check_env 无失败、check_links 通过、`git status --short` 无密钥/缓存/数据库文件；任务卡/STATUS/CHANGELOG 一致。 |
| 依赖/并行 | 依赖 D5-01、D5-02。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-29）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `1748 passed`；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `33 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区未提交改动，预期）/ 失败 0；`python tools/check_links.py` 与 `.cache/md_check.py` 收尾复跑通过（数字见 STATUS 交接日志）；`git status --short` 无 `*.db`/缓存/密钥/用户素材；未创建 commit/push。已更新本任务卡、STATUS、CHANGELOG、开工计划、START-HERE、server/README（题库 API 清单与内容哈希口径）；第六天任务卡 `TASK-S1-D6.md` 已建（并修正其表格转义）。

## 1. 第五天完成标准（Lead 验收）

- `POST/GET /api/v1/questions`、`GET/PATCH/DELETE /api/v1/questions/{id}` 离线测试全绿；字段与 `question.schema.json` 一致（含 `stem`/`options`/`analysis`/`rubric`/`variation`/`ai_info` 子结构与枚举）。
- 内容哈希由服务端按固定规范化口径计算（`subject`+`question_form`+`stem`+`options`+`answer`）；重复创建 409 `QUESTION_DUPLICATE`（`details.existing_id`）；PATCH 重算并冲突回滚；并发相同内容只成功一条。
- 变式关系：父题存在性、自引用、多级环、`original` 不可带父题、`variation: null` 清除、有子题引用时删除 409 `QUESTION_HAS_VARIANTS` 均符合规格。
- AI 信息字段（`generated`/`model`/`prompt_version`/`generated_at`/`validated`/`notes`）完整保留与校验；`ownership`/`owner_account_id` 默认与显式 null 规则正确。
- 独立复核通过（或必须修复项已修复复测）；全量回归全绿（含 D1～D4 既有测试）。
- 台账（任务卡/STATUS/CHANGELOG/开工计划/START-HERE/server/README）已更新；未创建 commit/push；未改网页、未写密钥、未碰硬件、未触碰 `corpus/` 与 `docs/architecture/data-preprocessing-v0.1.md`。

## 2. D5 差异登记与遗留项（Lead 汇总 Verifier 复核结论）

**可接受语义/约定（Verifier 已核实与 Schema/任务卡一致）**

1. 内容哈希规范化口径：`sha256(json.dumps({"subject","question_form","stem","options","answer"}, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode("utf-8"))`，小写 hex 64 位；`stem` 含 `text`/`latex`/`figure_refs` 全量；`options` 顺序敏感；其余字段（`knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`difficulty`/`sources`/`variation`/`ai_info`/`ownership`/`owner_account_id`/`original_image_refs`）不参与。`content_hash` 由服务端计算，客户端传入 → 422。
2. 严格子模型口径（Lead 裁决）：显式提供子对象时 `question.schema.json` required 子字段必须齐全（缺一 422，可空字段可显式 `null` 但必须出现）；省略整个 `analysis`/`rubric`/`ai_info` 时用默认工厂补全；`stem` 必填无默认；`variation` 省略或 `null` 表示无变式关系；PATCH 显式给子对象同样严格、省略表示不修改。
3. 去重错误：正常路径 409 `QUESTION_DUPLICATE` 的 `details` 必带 `{"existing_id": "<id>"}`；仓储 `IntegrityError` UNIQUE 兜底路径（极端并发）`details={}` 无 `existing_id`，仍 409 不回退为 500。
4. 删除保护：有其他题 `json_extract(variation,'$.parent_id') == id` → 409 `QUESTION_HAS_VARIANTS`；`variation: null` 清除子题关系后父题可删。
5. 边界：`variation.parent_id=""` 按不存在处理 → 404 `QUESTION_NOT_FOUND`（details `{"field":"variation.parent_id"}`）；`PATCH` 不存在 id + 非法 body → 422（FastAPI body 校验先于路由 404）；`owner_account_id=""` → 422；PATCH `ownership` 不自动联动 `owner_account_id`；`ownership=global` 创建 201（任务卡未要求业务限制）；PATCH `status` 6 状态枚举均可改（与任务卡 `QuestionUpdate` 字段列表一致，状态机与审计留痕由 D6 统一收紧——D6 卡已登记“既有 PATCH 的 status 字段暂保留、第二周账户/会话统一后收紧”）。
6. `knowledge_points`/`question_types`/`thinking_methods`/`literacies`/`sources`/`original_image_refs` 只存字符串 ID/标签引用，不校验存在性（与 D4 口径一致）。

**登记项与低风险边界（不阻塞 D5 验收，后续处理）**

- 变式链深度上限 1000：Verifier 实测 1000 边链 PATCH 根挂最深叶 → 422，1001 边链 → 200 成环（与任务卡“深度上限 1000”一致，正常教学数据远小于上限）；建议后续改带 `visited` 集合的有界环检测或提高上限并对超深链直接拒绝（D4 同类）。
- 外部 SQL 直插坏行（如 `stem='{}'`/`ai_info='{}'` 缺子字段）读回 500 `INTERNAL_ERROR`（统一格式无泄露，API 创建不会产生；DELETE 可删）；建议后续 `_decode_row` 补默认子字段或迁移收紧默认（D3/D4 同类）。
- `sleep(0.02)` 后严格 `updated_at >` 断言（`test_questions_api.py:3742,3747`）依赖墙钟毫秒前进，极端时钟下可能 flaky（D3/D4 同类）。
- 静态 `shared/openapi/q1-server-v1.yaml` 未补 questions 路由（FastAPI 自动 `/openapi.json` 已含 5 路由与参数，测试已断言）；422 仍引用默认 `HTTPValidationError`（D3/D4 同类）；`repositories/__init__.py`/`schemas/__init__.py` 包级导出可补（D4 knowledge 也未导出）。
- 未实现 DB 层内容哈希唯一索引/触发器（当前由应用层 `BEGIN IMMEDIATE` 单事务查重 + 并发测试保证；如需 DB 层强制可在后续迁移加唯一索引/触发器）。
- D3/D4 既有遗留（懒迁移并发无锁、外部直插 `{}` 坏行 500、OpenAPI 422 默认 schema、环检测深度上限）未改。
