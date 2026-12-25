# TASK-S1-D4 第四天任务卡（2026-12-28：知识库节点/关系 CRUD 与教学路径标记）

- 状态：active（2026-12-28 执行；实时进度以 [STATUS.md](STATUS.md) 为准）
- 日期：2026-12-27 制定（D3 实现落盘、Verifier 复核期间）
- 负责人：Lead（建卡、分派、验收、收尾）；Implementer（D4-01）；Verifier（D4-02）
- 关联：[开工计划](PLAN-20261225-正式开工.md) 第 4 节 12-28 行、[技术路线图 v1.2](../architecture/tech-roadmap-v1.2.md) 第 3.1/4 节、[需求 v1.5](../product/requirements-v1.5.md) FR-9（知识库，约第 38–44 行）、FR-13（知识星图）、第 9 节一阶段范围（数学平面向量、物理选必一；物理必修三跳过）、[设计方案 v0.5](../product/design-proposal-v0.5.md) 第 2.1/2.5 节、[规范 03](../standards/03-engineering-standards.md)、[规范 04](../standards/04-security-and-privacy.md)、[规范 05](../standards/05-multi-agent-collaboration.md)、[规范 06](../standards/06-session-startup-and-handoff.md)、[V3 契约草案](../../shared/contracts-v3.md) 第 0 节、[knowledge_node.schema.json](../../shared/schemas/knowledge_node.schema.json)、[knowledge_edge.schema.json](../../shared/schemas/knowledge_edge.schema.json)、[shared/README.md](../../shared/README.md) 第 2/3 节、[第三天任务卡](TASK-S1-D3.md)

## 0. 通用约束（三张卡都适用）

- 只写本卡“允许写的路径”；其他文件只读。需要改白名单外文件时，在交接里写“建议”，由 Lead 处理。
- 不创建 git commit/push；不装全局依赖、不往 `.venv` 装包、不改已装版本；不改 `server/pyproject.toml`；缺依赖报告 Lead。
- 不写真实密钥、个人信息、用户素材、反代资料；不读 `D:\归档\资料` 与 `corpus/`（并行会话的 V4 数据处理试点产物，非本轮）。
- 不改 `website/` 与根 `index.html`；不做 UI；不碰打印机硬件（2027-01-25 前）；不改 `shared/` 契约（发现契约缺口写在交接“建议”）。
- 解释器统一用 `.\.venv\Scripts\python.exe`；测试统一用 `.\.venv\Scripts\python.exe -m pytest server/tests -q`（实现者交付前跑全量，确认 D1/D2/D3 回归）。
- 现有基础设施（D1/D2/D3 已交付）：`app.errors`（`AppError`/`BadRequestError`/`NotFoundError`/`ConflictError`/`UnprocessableError`，main 已注册统一处理器）、`app.db.transaction.transaction(conn)`（显式 `BEGIN IMMEDIATE`/`COMMIT`/异常 `ROLLBACK`）、`app.deps.get_db`（连接 + `apply_migrations` 懒迁移 + 关闭）、`app.schemas.sources` 的 `DateTimeUTC`/`HttpUrlString` 等可复用（只读引用，不改它）、`app.repositories.sources` 的写法范式（参数化 SQL、白名单列、`now_utc_iso()`、cursor 分页、`model_fields_set` 区分显式 null）、`app.api.sources` 的路由范式与 `sources_router` 挂载方式、`server/tests/test_sources_api.py` 的 `api_client` fixture 范式（`monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / ...))` + `TestClient(create_app())`）。
- 数据库：`0002_business_core` 的 `knowledge_nodes`（25 列）与 `knowledge_edges`（9 列）已存在；`0003_ai_skeleton` 的 AI 表与本任务无关；`sources` 表已存在（D3）。`knowledge_nodes` 外键：`parent_id REFERENCES knowledge_nodes(id)`（NO ACTION）；`knowledge_edges.from_node_id/to_node_id REFERENCES knowledge_nodes(id) ON DELETE CASCADE`；`UNIQUE(from_node_id, to_node_id, relation_type)`；`CHECK (from_node_id <> to_node_id)`。JSON 列（`aliases`/`curriculum_basis`/`textbook_mapping`/`supplementary_mapping`/`literacy_tags`/`description`/`sources`）存 TEXT，带 `json_valid`+`json_type` CHECK；`key_point`/`difficult_point` 为 INTEGER 0/1。
- 所有 SQL 必须参数化；不得把数据库路径、SQL、堆栈、内部异常原文返回给客户端或写进日志；请求/响应模型用 Pydantic v2（`BaseModel`，`extra="forbid"` 拒绝未知字段）。
- 完成后由 Lead 把任务卡状态改 `done` 并汇总；子 Agent 不直接改 `TASK-S1-D4.md` / `STATUS.md` / `CHANGELOG.md` / `START-HERE.md` / `PLAN-20261225-正式开工.md`。

## TASK-S1-D4-01 知识库节点/关系数据层、校验与 API（Implementer）

| 字段 | 内容 |
| --- | --- |
| 目标 | 在已有 `knowledge_nodes`/`knowledge_edges` 表上实现节点与关系 CRUD/API：节点层级（父子）、关系类型、教学路径标记（正常/跳过/待补）、环检测与删除保护、离线 API 测试与物理教学路径样例 |
| 输入 | `shared/schemas/knowledge_node.schema.json`、`shared/schemas/knowledge_edge.schema.json`（全文，字段/子结构/枚举/required）、`shared/README.md` 第 3 节第 3、4 条、需求 v1.5 FR-9/FR-13/第 9 节、`server/app/errors.py`、`server/app/db/transaction.py`、`server/app/deps.py`、`server/app/schemas/sources.py`、`server/app/repositories/sources.py`、`server/app/api/sources.py`、`server/app/api/__init__.py`、`server/app/main.py`、`server/app/db/migrations/0002_business_core.up.sql`（`knowledge_nodes`/`knowledge_edges` 定义）、`server/tests/test_sources_api.py` |
| 允许写的路径 | 新建：`server/app/schemas/knowledge.py`、`server/app/repositories/knowledge.py`、`server/app/api/knowledge.py`、`server/tests/test_knowledge_api.py`；修改：`server/app/api/__init__.py`（仅追加导出 `knowledge_router`，保留 `health_router`、`sources_router`）、`server/app/main.py`（仅追加 `include_router(knowledge_router, prefix=API_V1_PREFIX)`，不改其他行为） |
| 产出/验收 | 见下方“D4-01 实现规格”与“D4-01 测试要求”。全量 `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（≥776 + 新增）；`.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过；`git status --short` 无 `*.db` 残留（测试库全在 `tmp_path`；`server/data/` 不被创建）。 |
| 依赖/并行 | 依赖 D2-01 的 `knowledge_nodes`/`knowledge_edges` 表与 D3-01 的 errors/transaction/deps 基础设施（均已交付）；单独执行。 |
| 负责人/状态 | implementer-d401 / done |

验证记录（Lead 验收，2026-12-28）：`.\.venv\Scripts\python.exe -m pytest server/tests/test_knowledge_api.py -q` → 485 passed；全量 `pytest server/tests -q` → `1267 passed`（782 基线 + 485 新增）；`ruff check` / `format --check` 通过（29 files）；真实 uvicorn 冒烟通过并清理（health 200、capabilities `features: []`、创建 skip/pending 节点、contains 边、过滤、删父 409、删边/删子/删父 204、再 GET 404）。实现：`schemas/knowledge.py`（7 枚举 + `NodeDescription`/`TextbookMapping`/`SupplementaryMapping` 子模型 + 节点/关系 Create/Update/Out/ListOut，`extra="forbid"`、`model_fields_set`）、`repositories/knowledge.py`（参数化 SQL、`kn_`/`ke_`+uuid4、`*_checked` 单事务校验回调、`delete_node` 同事务检查子节点、`parent_chain_contains` 环检测深度上限 1000、`IntegrityError` 兜底转译）、`api/knowledge.py`（节点 5 路由 + 关系 5 路由）、`test_knowledge_api.py` 485 条；`main.py`/`api/__init__.py` 仅追加 `knowledge_router`。物理样例方向按 Schema `prerequisite`（from 是 to 的前置）落实：必修一力学/必修二力学/初中光学 → 选必一；必修三 → 选必二；选必一不以必修三为前置。Verifier 复核通过（无必须修复项），见下。

### D4-01 实现规格

**1. Pydantic 模型（`server/app/schemas/knowledge.py`，Pydantic v2，`ConfigDict(extra="forbid")`，枚举用 `StrEnum`）**

枚举：`Subject`（`chinese|math|english|physics|chemistry|biology|politics|history|geography|other`）、`Stage`（`junior|senior|other`）、`NodeType`（`theme|chapter|knowledge_point|method|experiment|question_type_anchor`）、`ExamFrequency`（`high|medium|low|unknown`）、`TeachingPath`（`normal|skip|pending`）、`NodeStatus`（`draft|pending_review|approved|approved_with_changes|rejected|archived`，与 `source.schema.json` 同套审核枚举）、`RelationType`（`contains|prerequisite|successor|easily_confused|cross_chapter_same_origin|method_related`）。

子模型（严格对应 Schema，`extra="forbid"`，全部 required 子字段）：
- `NodeDescription`：`concept: str`（必填）、`formula: str | None = None`、`applicable_conditions: str | None = None`、`common_mistakes: list[str] = []`、`note: str | None = None`。
- `TextbookMapping`：`textbook: str`（min_length 1）、`volume: str | None = None`、`chapter: str`（min_length 1）、`section: str | None = None`、`page_hint: str | None = None`。
- `SupplementaryMapping`：`guide: str`（min_length 1）、`volume: str | None = None`、`chapter: str | None = None`、`page_hint: str | None = None`。
- 字符串列表项（`aliases`/`curriculum_basis`/`literacy_tags`/`sources`）：`list[str]`，每项 `min_length 1`（可用 `Annotated[str, Field(min_length=1)]` 或 `field_validator` 校验空串）。`common_mistakes` 每项 `str`（允许空串与否按 Schema：`items: {"type":"string"}`，不额外收紧）。
- `difficulty: int = Field(ge=1, le=5)`；`key_point`/`difficult_point`: `bool = False`。

请求模型：
- `KnowledgeNodeCreate`：`name`（min_length 1）、`aliases: list[str] = []`、`subject: Subject`、`stage: Stage = Stage.senior`、`module: str | None = None`、`volume: str | None = None`、`node_type: NodeType`、`parent_id: str | None = None`、`curriculum_basis: list[str] = []`、`textbook_mapping: list[TextbookMapping] = []`、`supplementary_mapping: list[SupplementaryMapping] = []`、`key_point: bool = False`、`difficult_point: bool = False`、`literacy_tags: list[str] = []`、`exam_frequency: ExamFrequency = ExamFrequency.unknown`、`difficulty: int | None = None`（Schema required 整数 1–5；创建时未给默认 1 或必填？定为默认 `1`：`difficulty: int = Field(default=1, ge=1, le=5)`）、`description: NodeDescription = NodeDescription(concept="")`（`concept` 允许空串按 Schema：`type: string` 无 minLength）、`teaching_path: TeachingPath = TeachingPath.normal`、`teaching_path_note: str | None = None`、`sources: list[str] = []`。不接受 `id`/`status`/`version`/`created_at`/`updated_at`（`extra="forbid"` → 422）。创建后 `status="draft"`、`version=1`。
- `KnowledgeNodeUpdate`：所有可更新字段可选，默认 `None`，用 `model_fields_set`/`model_dump(exclude_unset=True)` 区分“未提供”与“显式 null”：`name`、`aliases`、`subject`、`stage`、`module`（可显式 null）、`volume`（可显式 null）、`node_type`、`parent_id`（可显式 null 清除父节点）、`curriculum_basis`、`textbook_mapping`、`supplementary_mapping`、`key_point`、`difficult_point`、`literacy_tags`、`exam_frequency`、`difficulty`、`description`、`teaching_path`、`teaching_path_note`（可显式 null）、`status`、`sources`。不可空字段（`name`/`aliases`/`subject`/`stage`/`node_type`/`curriculum_basis`/`textbook_mapping`/`supplementary_mapping`/`key_point`/`difficult_point`/`literacy_tags`/`exam_frequency`/`difficulty`/`description`/`teaching_path`/`status`/`sources`）显式传 `None` 应 422；不允许 `id`/`version`/`created_at`/`updated_at`（422）。空 `{}` → 400 `EMPTY_UPDATE`。
- `KnowledgeNodeOut`：与 `knowledge_node.schema.json` 的 25 个字段一一对应（`id`、`name`、`aliases`、`subject`、`stage`、`module`、`volume`、`node_type`、`parent_id`、`curriculum_basis`、`textbook_mapping`、`supplementary_mapping`、`key_point`、`difficult_point`、`literacy_tags`、`exam_frequency`、`difficulty`、`description`、`teaching_path`、`teaching_path_note`、`status`、`version`、`sources`、`created_at`、`updated_at`），`extra="forbid"`；`description` 为 `NodeDescription`、映射列表为子模型列表；时间字段为 `str`（存库 UTC ISO 原样）。
- `KnowledgeNodeListOut`：`items: list[KnowledgeNodeOut]`、`next_cursor: str | None = None`。
- `KnowledgeEdgeCreate`：`from_node_id`（min_length 1）、`to_node_id`（min_length 1）、`relation_type: RelationType`、`description: str | None = None`、`sources: list[str] = []`。不接受 `id`/`version`/`created_at`/`updated_at`。
- `KnowledgeEdgeUpdate`：`relation_type`、`description`（可显式 null）、`sources` 可选；空 `{}` → 400 `EMPTY_UPDATE`；端点 `from_node_id`/`to_node_id` 不可改（422）。
- `KnowledgeEdgeOut`：与 `knowledge_edge.schema.json` 的 9 个字段一一对应（`id`、`from_node_id`、`to_node_id`、`relation_type`、`description`、`version`、`sources`、`created_at`、`updated_at`）。
- `KnowledgeEdgeListOut`：`items`、`next_cursor`。

**2. 仓储层（`server/app/repositories/knowledge.py`，只用 `sqlite3.Connection` + 参数化 SQL，返回 dict 或模型）**

- 常量：`NODE_COLUMNS`（25 列固定顺序）、`EDGE_COLUMNS`（9 列）。ID：节点 `kn_` + `uuid.uuid4().hex`；边 `ke_` + `uuid.uuid4().hex`。时间用 `app.repositories.sources.now_utc_iso` 或同语义实现（UTC ISO 毫秒）。
- 节点：`create_node(conn, data)`（事务内 INSERT，`status='draft'`、`version=1`、`created_at=updated_at=now`；返回完整行）、`get_node(conn, node_id)`、`list_nodes(conn, *, subject=None, stage=None, node_type=None, teaching_path=None, status=None, parent_id=None, root_only=False, limit, cursor=None)`（过滤列白名单拼接、值参数化；`root_only` 时 `parent_id IS NULL`；`parent_id` 过滤与 `root_only` 同时给 → 由 API 层 422；按 `id` 升序，`cursor` 用 `id > ?`，`LIMIT limit+1`，返回 `(items, next_cursor)`）、`update_node(conn, node_id, patch)`（白名单列；`updated_at=now`、`version = version + 1`；事务内先查存在再 UPDATE 再回读；JSON 列 `json.dumps(ensure_ascii=False)`）、`delete_node(conn, node_id) -> bool`、`count_children(conn, node_id) -> int`、`node_exists(conn, node_id) -> bool`、`has_edge_reference(conn, node_id)`（可选，删除有边节点按级联处理则不需要）。
- 边：`create_edge(conn, data)`、`get_edge(conn, edge_id)`、`list_edges(conn, *, from_node_id=None, to_node_id=None, relation_type=None, limit, cursor=None)`、`update_edge(conn, edge_id, patch)`（`updated_at=now`、`version+1`）、`delete_edge(conn, edge_id) -> bool`。
- 唯一/外键 `sqlite3.IntegrityError` 可在仓储内转译为 `ConflictError`/`UnprocessableError`，或由 API 层先检查再兜底捕获；两条路径都要有（先检查给明确错误码，捕获兜底防并发）。

**3. 业务校验（API 层或 `repositories/knowledge.py` 纯函数；抛 `AppError` 子类）**

- 节点创建：`parent_id` 非空时父节点必须存在，否则 404 `KNOWLEDGE_NODE_NOT_FOUND`（`details={"field": "parent_id"}` 或 `{}`，选一种并在测试固定）。
- 节点 PATCH（先取现有节点，不存在 404 `KNOWLEDGE_NODE_NOT_FOUND`；空 patch 400 `EMPTY_UPDATE`）：
  - `parent_id` 变更（显式提供时）：若为非空且不存在 → 404 `KNOWLEDGE_NODE_NOT_FOUND`；若 `parent_id == node_id` → 422 `SELF_PARENT`；若新父节点沿 `parent_id` 链向上能走到当前节点（含直接子节点设为父）→ 422 `PARENT_CYCLE`（在事务内/或同一连接内读取链，带深度上限防异常数据死循环，如 1000 步）。
  - 其余字段按模型校验；合并后写入；`version` 自增。
- 节点 DELETE：不存在 → 404 `KNOWLEDGE_NODE_NOT_FOUND`；若 `count_children(conn, node_id) > 0` → 409 `KNOWLEDGE_NODE_HAS_CHILDREN`（不删除）；否则事务内删除节点（`knowledge_edges` 通过 `ON DELETE CASCADE` 自动删除相关边），返回 204 无 body。测试需覆盖级联删边与 409。
- 边创建：`from_node_id == to_node_id` → 422 `SELF_LOOP_EDGE`；`from_node_id`/`to_node_id` 任一不存在 → 404 `KNOWLEDGE_NODE_NOT_FOUND`（details 可含 `{"field": "from_node_id"}` 等）；`(from,to,type)` 已存在 → 409 `KNOWLEDGE_EDGE_EXISTS`；创建后 `version=1`。
- 边 PATCH：不存在 404 `KNOWLEDGE_EDGE_NOT_FOUND`；空 400 `EMPTY_UPDATE`；若改 `relation_type` 导致 `(from,to,new_type)` 与另一条边冲突 → 409 `KNOWLEDGE_EDGE_EXISTS`；`version` 自增、`updated_at` 刷新。
- 边 DELETE：不存在 404 `KNOWLEDGE_EDGE_NOT_FOUND`；成功 204 无 body。
- 教学路径：`teaching_path` 为 `normal`（正常）/`skip`（跳过，如学校教学跳过物理必修三）/`pending`（待补，如选必二需先补修必修三）；`teaching_path_note` 可记录原因（如“学校教学跳过”“需先补修必修三”）。D4 只提供标记与筛选，不硬编码任何教材路径规则；不修改 `sources`/`audit_logs`。D4 不写审计日志（状态机与审计留痕由 D6 统一）。

**4. 路由（`server/app/api/knowledge.py`，`APIRouter(tags=["knowledge"])`，前缀 `/api/v1` 由 main 挂载）**

| 方法/路径 | 行为 |
| --- | --- |
| `POST /knowledge-nodes` | 201 + `KnowledgeNodeOut` |
| `GET /knowledge-nodes` | 200 + `KnowledgeNodeListOut`；query：`subject`、`stage`、`node_type`、`teaching_path`、`status`（可选枚举，非法 422）、`parent_id`（可选 str）、`root_only`（bool 默认 false；与 `parent_id` 同给 → 422 `INVALID_FILTER`）、`limit`（默认 50，ge=1 le=200）、`cursor` |
| `GET /knowledge-nodes/{node_id}` | 200 + `KnowledgeNodeOut`；不存在 404 `KNOWLEDGE_NODE_NOT_FOUND` |
| `PATCH /knowledge-nodes/{node_id}` | 200 + `KnowledgeNodeOut`；规则见上 |
| `DELETE /knowledge-nodes/{node_id}` | 204 无 body；404/409 见上 |
| `POST /knowledge-edges` | 201 + `KnowledgeEdgeOut` |
| `GET /knowledge-edges` | 200 + `KnowledgeEdgeListOut`；query：`from_node_id`、`to_node_id`、`relation_type`、`limit`、`cursor` |
| `GET /knowledge-edges/{edge_id}` | 200 + `KnowledgeEdgeOut`；404 `KNOWLEDGE_EDGE_NOT_FOUND` |
| `PATCH /knowledge-edges/{edge_id}` | 200 + `KnowledgeEdgeOut`；规则见上 |
| `DELETE /knowledge-edges/{edge_id}` | 204 无 body；404 |

- 所有路由 `db: sqlite3.Connection = Depends(get_db)`；声明 `response_model` 与状态码；`DELETE` 返回 `Response(status_code=204)`；`root_only` 与 `parent_id` 互斥校验用 422 `INVALID_FILTER`（`details={"field": "root_only"}` 或 `{}`，测试固定一种）。
- 错误 message 用稳定英文短句（如 `"Knowledge node not found"`），不含内部信息。

**5. 测试（`server/tests/test_knowledge_api.py`，pytest 离线，全部 `tmp_path`）**

- fixture 参考 `test_sources_api.py`：`monkeypatch.setenv("Q1_DB_PATH", str(tmp_path / "knowledge-test.db"))` + `with TestClient(create_app())`；辅助函数 `make_node(client, **overrides)`、`make_edge(client, from_id, to_id, relation_type="prerequisite", **overrides)`。每条用例独立 DB（function-scoped tmp_path）。
- 至少覆盖（建议 120+ 用例）：
  1. 最小创建节点 201：默认值（`aliases=[]`、`stage="senior"`、`key_point=False`、`difficult_point=False`、`exam_frequency="unknown"`、`difficulty=1`、`description` 子字段齐全（concept 默认空串、其余 null/[]）、`teaching_path="normal"`、`status="draft"`、`version=1`、`sources=[]`、`created_at`/`updated_at` UTC ISO 带时区）；`id` 以 `kn_` 开头；响应 JSON 用 `jsonschema` 对 `shared/schemas/knowledge_node.schema.json` 校验通过（`FormatChecker` 不必强依赖，但时间字符串需可解析为带时区时间）。
  2. 全字段创建 201：含 `aliases`、`module`/`volume`、`parent_id`（先建父节点）、`curriculum_basis`、`textbook_mapping`（含全部 5 子字段）、`supplementary_mapping`（4 子字段）、`key_point`/`difficult_point=True`、`literacy_tags`、`exam_frequency="high"`、`difficulty=4`、`description` 完整、`teaching_path="skip"` + `teaching_path_note`、`sources=["src_x"]`；读回一致；响应通过 `knowledge_node.schema.json` 校验。
  3. 创建校验 422：缺 `name`、空 `name`、非法 `subject`/`stage`/`node_type`/`exam_frequency`/`teaching_path`、`difficulty=0`/`6`、`aliases` 含空串、`textbook_mapping` 缺子字段或多余字段、`description` 多余子字段、未知顶层字段（`id`/`status`/`version`/`created_at`/`parent_id` 类型错如 int）、`key_point="yes"` 字符串（Pydantic 布尔解析？如接受则不强求拒绝，测试以明确非法值如 `"maybe"`/2 为准）。
  4. 父节点规则：`parent_id` 不存在 → 404 `KNOWLEDGE_NODE_NOT_FOUND`；创建多级树（根→章→节）；`GET /knowledge-nodes?parent_id=根id` 返回直接子节点；`root_only=true` 只返回 `parent_id IS NULL`；`root_only=true&parent_id=x` → 422 `INVALID_FILTER`；PATCH 改 `parent_id` 到另一合法节点成功；PATCH `{"parent_id": null}` 清除父节点（变根）；PATCH `{"parent_id": 自己}` → 422 `SELF_PARENT`；PATCH 把父节点设为自己的后代 → 422 `PARENT_CYCLE`；数据不变。
  5. 列表过滤与分页：`subject`/`stage`/`node_type`/`teaching_path`/`status`/`parent_id` 单用与组合；非法枚举 422；`limit` 0/201 422；cursor 翻页无重复无遗漏、最后 `next_cursor is None`；随机大 cursor 返回空列表。
  6. PATCH 节点：逐字段部分更新（`name`/`aliases`/`subject`/`stage`/`module`/`volume`/`node_type`/`curriculum_basis`/`textbook_mapping`/`supplementary_mapping`/`key_point`/`difficult_point`/`literacy_tags`/`exam_frequency`/`difficulty`/`description`/`teaching_path`/`teaching_path_note`/`status`/`sources`），其余字段不变；`version` 自增（1→2→3）；`updated_at` 刷新且可解析；显式 null 清空 `module`/`volume`/`teaching_path_note`；不可空字段显式 null（如 `{"name": null}`、`{"description": null}`、`{"aliases": null}`）→ 422；带 `id`/`version`/`created_at` → 422；空 `{}` → 400 `EMPTY_UPDATE`；不存在 → 404。
  7. DELETE 节点：204 无 body；再 GET 404；再 DELETE 404；有子节点 → 409 `KNOWLEDGE_NODE_HAS_CHILDREN` 且节点仍在；有边引用（作为 from 或 to）→ 204 且相关边被级联删除（GET 边 404、列表不含）；先删子节点再删父节点成功。
  8. 边 CRUD：`POST /knowledge-edges` 201（`id` 以 `ke_` 开头、`version=1`、`description=None`、`sources=[]`、时间合法），响应通过 `knowledge_edge.schema.json` 校验；`from==to` → 422 `SELF_LOOP_EDGE`；`from`/`to` 不存在 → 404 `KNOWLEDGE_NODE_NOT_FOUND`；重复 `(from,to,type)` → 409 `KNOWLEDGE_EDGE_EXISTS`；同 from/to 不同类型可共存、反向同类型可共存；`GET /knowledge-edges?from_node_id=&to_node_id=&relation_type=` 过滤与 cursor 分页；`GET /knowledge-edges/{id}` 200/404 `KNOWLEDGE_EDGE_NOT_FOUND`；`PATCH` 改 `description`/`sources`/`relation_type` 生效、`version` 自增；改 `relation_type` 成已存在组合 → 409；显式 null 清 `description` 生效；`from_node_id`/`to_node_id` 传入 → 422；空 `{}` → 400 `EMPTY_UPDATE`；`DELETE` 204/404。
  9. **教学路径样例（物理）**：构造一阶段样例——根/章节点“物理·选择性必修第一册”`teaching_path="normal"`；节点“必修第三册（学校跳过）”`teaching_path="skip"`、`teaching_path_note="学校教学跳过"`；节点“选择性必修第二册·需补修必修三”`teaching_path="pending"`、`teaching_path_note="需先补修必修三"`；**关系方向按 Schema 语义 `prerequisite`：from 是 to 的前置**——建前置边：`from=必修一力学/必修二力学/初中光学 → to=选必一`（`prerequisite`）、`from=必修三 → to=选必二`（`prerequisite`）；验证 `GET /knowledge-nodes?subject=physics&teaching_path=skip` 只返回必修三节点、`teaching_path=pending` 返回选必二节点、`teaching_path=normal` 返回其余；`GET /knowledge-edges?to_node_id=<选必一id>&relation_type=prerequisite` 返回 `from` 为必修一力学/必修二力学/初中光学的挂接前置边、**不包含** `from=必修三`；`GET /knowledge-edges?to_node_id=<选必二id>&relation_type=prerequisite` 返回 `from=必修三`；断言选必一没有以必修三为前置的边。
  10. 与 sources 共存与回归：创建 source 后创建 node 引用其 `id` 到 `sources` 字段（仅字符串引用，不校验存在性——Schema 中 sources 是字符串数组）；health/capabilities 仍正常且 `features: []`；未知字段 422；SQL 注入字符串作为 `name` 可创建读回、表完好；畸形/超长 id 路径 404 不 500；错误响应统一 `{"error":{"code","message","details"}}` 且无堆栈/路径/SQL。
- 不得修改既有测试文件；D4 测试文件全用 `tmp_path`；不产生仓库 DB。

### D4-01 验收命令（必须亲自运行并贴真实输出摘要）

1. `.\.venv\Scripts\python.exe -m pytest server/tests -q` 全绿（记录总数，≥776 + 新增）。
2. `.\.venv\Scripts\python.exe -m ruff check --no-cache server/app server/tests` 与 `ruff format --check server/app server/tests` 通过（需要时只 `ruff format` 自己白名单内文件）。
3. `git status --short --untracked-files=all` 只多出白名单文件；扫描（排除 `.venv/.git/.cache/.tools/.dsh-highres-vision/corpus`）无 `*.db`/`*.db-wal`/`*.db-shm` 新增残留；`server/data/` 未被创建。
4. 可选：真实 uvicorn 冒烟（`Q1_DB_PATH` 指向系统临时目录，测完清理进程与临时目录），记在交接里。

## TASK-S1-D4-02 独立复核（Verifier）

| 字段 | 内容 |
| --- | --- |
| 目标 | 只读独立验证知识库节点/关系 API 的契约一致性、树/环/级联规则、教学路径样例、SQL 安全、错误格式与测试质量，不替实现者改代码 |
| 输入 | D4-01 产出、`shared/schemas/knowledge_node.schema.json`、`shared/schemas/knowledge_edge.schema.json`、`shared/README.md` 第 3 节、需求 v1.5 FR-9/FR-13/第 9 节、规范 03/04/05、`TASK-S1-D4.md` |
| 允许写的路径 | 无（只读；报告作为消息返回） |
| 产出 | 复核报告：① 全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`、`.cache/md_check.py` 实测；② 逐路由核对（状态码、字段、默认值、错误码 `KNOWLEDGE_NODE_NOT_FOUND`/`KNOWLEDGE_EDGE_NOT_FOUND`/`KNOWLEDGE_EDGE_EXISTS`/`SELF_LOOP_EDGE`/`SELF_PARENT`/`PARENT_CYCLE`/`KNOWLEDGE_NODE_HAS_CHILDREN`/`EMPTY_UPDATE`/`INVALID_FILTER`/`VALIDATION_ERROR`、统一错误格式、无内部信息泄露）；③ 用临时目录/`python -c` 额外实测关键边界：多级树与 parent 环（A→B→C→A、自父、把父设为后代）、删除有子节点 409、删除有边节点级联删边、边唯一/自环/不存在节点、过滤组合与 cursor 分页、显式 null 与未提供字段区分、version 自增、教学路径 skip/pending/normal 样例；④ 响应 JSON 用 jsonschema 对 `knowledge_node.schema.json`/`knowledge_edge.schema.json` 校验（含 `description`/`textbook_mapping`/`supplementary_mapping` 子结构与 `date-time` 带时区）；⑤ 代码审查：参数化 SQL、事务边界（写操作显式事务、异常回滚）、连接关闭、`extra="forbid"`、环检测深度上限、错误 message 无泄露、无真实密钥/个人信息/用户素材；⑥ 白名单核对（无 `server/data/` 创建、无 `*.db` 残留、未改受保护文件/既有测试）；⑦ 结论“通过/不通过 + 必须修复项（文件:行、复现）”。 |
| 验收标准 | 报告基于实际命令输出；发现问题写清文件/行/复现命令；不修改任何文件、不创建 commit/push、不装依赖、不读 `corpus/`。 |
| 依赖/并行 | 依赖 D4-01 完成；与 D4-03 串行（先复核后收尾）。 |
| 负责人/状态 | verifier-d4 / done |

复核记录（verifier-d4，只读；2026-12-28）：**通过，无必须修复项**。独立复跑全量 `1267 passed`（knowledge_api 485 + 既有 782）、`ruff check`/`format --check` 通过（29 files）、`check_env`（12/1/0）、`check_links`（745 链接/69 文件）、`md_check`（73 文件/0 问题）；独立主脚本 1761 项检查 0 失败、并发/交错脚本 14 项检查 0 失败。核对结论：10 条路由与错误码（`KNOWLEDGE_NODE_NOT_FOUND`/`KNOWLEDGE_EDGE_NOT_FOUND`/`KNOWLEDGE_EDGE_EXISTS`/`SELF_LOOP_EDGE`/`SELF_PARENT`/`PARENT_CYCLE`/`KNOWLEDGE_NODE_HAS_CHILDREN`/`EMPTY_UPDATE`/`INVALID_FILTER`/`VALIDATION_ERROR`）全部符合；节点响应 154 个 + 边响应 66 个通过 `knowledge_node.schema.json`/`knowledge_edge.schema.json`；多级树/重挂/清父/自父/直接与多级环/混字段原子回滚/异常环有限步结束；删有子节点 409 且数据不变、删有边节点（from 与 to 两侧）级联删边、无关边保留；边唯一/自环/端点不存在/改类型冲突；物理样例 4 条前置边方向正确（选必一恰 3 条前置：必修一力学/必修二力学/初中光学，不含必修三；选必二前置为必修三），且仅标记与筛选、不硬编码规则；SQL 注入 5 组原样存取、表完好；18 组特殊/超长 id 404 不 500；254 个错误响应统一格式无泄露；写操作全在显式事务、`*_checked` 回调 `conn.in_transaction=True`、回调抛错整体回滚、`IntegrityError` 兜底转译非 500；连接请求后关闭、health/capabilities 不建库；12 线程并发建同边恰 1×201+11×409、并发互设父/三节点环/并发 PATCH/并发 PATCH+DELETE/并发建子+删父均无环无孤儿无 500、无 lost update；485 条测试无空洞、全 `tmp_path`、无默认 DB 命中。其余登记项见文末“D4 差异登记与遗留项”。

## TASK-S1-D4-03 收尾与台账（Lead）

| 字段 | 内容 |
| --- | --- |
| 目标 | 全量验证、更新接口文档与台账、写交接，保证 12-28 可交接给 12-29 |
| 输入 | D4-01/D4-02 产出与复核报告 |
| 允许写的路径 | `docs/plans/TASK-S1-D4.md`、`docs/plans/STATUS.md`、`docs/plans/PLAN-20261225-正式开工.md`、`CHANGELOG.md`、`docs/plans/START-HERE.md`、`server/README.md` |
| 产出 | ① 跑全量 pytest、ruff check/format、`tools/check_env.py`、`python tools/check_links.py`（及 `.cache/md_check.py` 若在）并记录真实结果；② 任务卡三卡状态改 `done` 并写验证记录；③ STATUS 任务看板 12-28 行 `done`、下一步 12-29、环境事实、未决问题、交接日志（最新在上）；④ CHANGELOG 追加 12-28 条目；⑤ 开工计划 12-28 行标注完成并追加当日日志；⑥ `server/README.md` 补知识库 API 清单与目录；⑦ START-HERE 状态同步；无 commit/push。 |
| 验收标准 | 全量 pytest 全绿、check_env 无失败、check_links 通过、`git status --short` 无密钥/缓存/数据库文件；任务卡/STATUS/CHANGELOG 一致。 |
| 依赖/并行 | 依赖 D4-01、D4-02。 |
| 负责人/状态 | Lead / done |

验证记录（Lead，2026-12-28）：`.\.venv\Scripts\python.exe -m pytest server/tests -q` → `1267 passed`；`ruff check --no-cache server/app server/tests` → `All checks passed!`；`ruff format --check` → `29 files already formatted`；`tools/check_env.py` → 通过 12 / 警告 1（工作区未提交改动，预期）/ 失败 0；`python tools/check_links.py` 与 `.cache/md_check.py` 收尾复跑通过（数字见 STATUS 交接日志）；`git status --short` 无 `*.db`/缓存/密钥/用户素材；未创建 commit/push。已更新本任务卡、STATUS、CHANGELOG、开工计划、START-HERE、server/README、`main.py` docstring（补列 knowledge 路由）；第五天任务卡 `TASK-S1-D5.md` 已建。

## 1. 第四天完成标准（Lead 验收）

- `POST/GET /api/v1/knowledge-nodes`、`GET/PATCH/DELETE /api/v1/knowledge-nodes/{id}`、`POST/GET /api/v1/knowledge-edges`、`GET/PATCH/DELETE /api/v1/knowledge-edges/{id}` 离线测试全绿；字段与 `knowledge_node.schema.json`/`knowledge_edge.schema.json` 一致。
- 父节点存在性、自父/环检测、删除有子节点 409、删除有边节点级联删边、边唯一/自环/不存在节点等规则符合规格；`version` 自增、`updated_at` 刷新。
- 教学路径标记 normal/skip/pending 与物理样例（必修三 skip、选必二 pending、选必一 normal 且前置不挂必修三）测试通过。
- 独立复核通过（或必须修复项已修复复测）；全量回归全绿（含 D1/D2/D3 既有测试）。
- 台账（任务卡/STATUS/CHANGELOG/开工计划/START-HERE/server/README）已更新；未创建 commit/push；未改网页、未写密钥、未碰硬件、未触碰 `corpus/` 与 `docs/architecture/data-preprocessing-v0.1.md`。

## 2. D4 差异登记与遗留项（Lead 汇总 Verifier 复核结论）

**可接受语义/约定（Verifier 已核实与 Schema/任务卡一致）**

1. 物理样例边方向按 Schema `prerequisite` 语义：**from 是 to 的前置**——`from=必修一力学/必修二力学/初中光学 → to=选必一`，`from=必修三 → to=选必二`；`GET /knowledge-edges?to_node_id=<选必一>&relation_type=prerequisite` 恰 3 条且不含必修三。
2. 子模型严格度：`NodeDescription`/`TextbookMapping`/`SupplementaryMapping` 显式提供时子字段全部必填（缺一 422、多余 422），省略整个 `description` 时补默认对象（concept=""、其余 null/[]）；`common_mistakes` 允许空串项、`concept` 允许空串，与 Schema 一致。
3. 固定 `details` 约定：父节点相关 404/`SELF_PARENT`/`PARENT_CYCLE` → `{"field":"parent_id"}`；边端点不存在 → `{"field":"from_node_id"}`/`{"field":"to_node_id"}`；`INVALID_FILTER` → `{"field":"root_only"}`；`KNOWLEDGE_NODE_HAS_CHILDREN`/`KNOWLEDGE_EDGE_EXISTS`/`SELF_LOOP_EDGE`/`EMPTY_UPDATE`/通用 404/`VALIDATION_ERROR` → `{}`。
4. 仓储 `delete_node`：同一 `BEGIN IMMEDIATE` 事务内检查子节点与删除（有子节点 409 回滚；无子节点 True；不存在 False）；`delete_edge` 不存在 False。`_translate_edge_integrity_error` 将 CHECK 统一映射 `SELF_LOOP_EDGE`（当前表 CHECK 仅自环/枚举/JSON/version 且模型已前置校验，暂可接受；未来新增 CHECK 需细分）。
5. `parent_id=""` 在创建/PATCH 时按“不存在”处理 → 404 `KNOWLEDGE_NODE_NOT_FOUND`（非 422），可接受。
6. `status` 在 PATCH 中可按枚举修改，审核状态机与 `audit_logs` 留痕由 D6 把关台统一收紧/补齐；D4 不写审计日志。`sources`/`knowledge_points` 等 ID 列表仅存字符串引用、不校验存在性（与 D4 口径一致）。

**登记项与低风险边界（不阻塞 D4 验收，后续处理）**

- 环检测深度上限 1000 的边界：直接 SQL/逐级构造 >1000 深度的链后，把根挂到最深叶会因走满 1000 步未命中而放行成环（Verifier 实测 1002 节点链返回 200）；正常教学树深度远小于上限，规格允许“深度上限如 1000 步”。建议后续把上限提高到远超业务最大深度，或改用带 visited 集合/递归 CTE 的有界环检测；异常环数据下允许把无关节点挂到环上（有限步结束，符合“只保证不死循环”）。
- 外部 SQL 直插 `description='{}'` 坏行读回 500 `INTERNAL_ERROR`（统一格式无泄露；API 创建不会产生，与 D3 的 `sources.locator='{}'` 同类）；建议后续 `_decode_node_row` 补默认子字段或迁移收紧默认。
- `main.py` docstring 已由 Lead 收尾补列 knowledge 路由；`schemas/__init__.py`/`repositories/__init__.py` 未做 knowledge 包级导出（路由/测试直接从子模块导入，不影响功能）；静态 `shared/openapi/q1-server-v1.yaml` 未含 knowledge 路由（FastAPI 自动 `/openapi.json` 已含 10 条 knowledge 路由），留后续契约任务补齐（含 sources 与统一 422 `ErrorResponse`）。
- 测试文件无并发/交错回归用例（D4 单事务设计经 Verifier 并发脚本 14 项实测通过）；建议后续补 2～3 条确定性并发用例进正式测试（如并发互设父、并发同边、并发建子+删父）。4 处 `time.sleep(0.02)` 后严格 `updated_at >` 断言与 D3 同类 flaky 风险。
- D3 既有遗留未改（`deps.py`/`migrations.py` 未动）：懒迁移并发无锁（本次 5 轮×8 线程并发首请求全 200，未复现 500，风险仍在）、OpenAPI 422 默认 `HTTPValidationError`、静态 yaml 未补 sources。
