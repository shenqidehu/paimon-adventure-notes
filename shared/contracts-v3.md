# V3 契约草案（数据包、无账号、AI Agent、客户端 Agent、打印）

> 实现状态（2026-12-29，S1 第三周）：本注记只记录实现进度，不改下文草案契约语义（正文 §0～§8 保持 2026-12-24 草案原文）。
> - 已实现（S1，`/api/v1`，共 59 个 HTTP 操作；静态 `shared/openapi/q1-server-v1.yaml` 与运行时 `create_app().openapi()` 的 paths × methods 一致，422 统一引用 `ErrorResponse`）：health/capabilities（能力协商；自建实例 `self_hosted`、`upstream_publish=false`；`features` 当前为空数组，不声称未实现能力）、出处簿 `sources`（6）、知识节点/关系 `knowledge-nodes`/`knowledge-edges`（5+5）、题库 `questions`（5）、把关台 `reviews` 与审计日志查询（7）、后台任务队列 `jobs`（5）、本地账户/会话 `auth`（4）、录入管线/资产 `assets`/`figures`/`ingest`（14，含 mock 识别器与人工校对）、教学路径配置 `teaching-paths`（6，含物理/数学样板）。另有 S1 导入模板与离线导入器（`shared/import-templates/`、`tools/import_template/`），不是 V3 `ExportPackage`/`ImportJob` 接口。
> - 未实现（V3 草案范围，S1 未落 HTTP 接口/运行时实现）：§1 数据包与同步（`LibraryManifest`、`SyncState`、签名校验）、§1.2 `ExportPackage`、§1.3 `ImportJob` 与 `/api/v1/admin/imports*`、§1.4 `BackupPackage` 与 `/api/v1/admin/backups*`；§2 无账号本地档案与合并（`LocalProfile`、`MergeRequest`、`/api/v1/me/merge-local-profile`）；§3 `PersonalOverride` 与 `/api/v1/personal-overrides/batch-upload|withdraw`；§4 `Share`/`Contribution` 与主库贡献；§5 问派蒙 `AIProviderConfig`（`client_local`）/`AssistantSession`/`AssistantToolCall`/`AssistantSuggestion` 与服务端 AI 配置/提示词/记忆/基线（S3 起）；§6 客户端 `Agent`/`AgentTask`（配对、注册、凭证轮换、WS/心跳、任务回执、管理）；§7 打印机 `Printer`/`PrintJob` 与 `/api/v1/printers*`、`/api/v1/print-jobs*`。`GET /api/v1/capabilities` 的 `features` 未列出 `sharing`、`library_sync`、`export_import`、`printers`、`agents`、`assistant_server_ai` 等 V3 能力。
> - 草案语义未改：以上实现状态不影响下文接口路径、字段与语义；V3 接口仍以正文草案为准，后续阶段实现时再落对应 Schema/OpenAPI 与测试。

- 状态：draft（2026-12-24 V3 规划定稿；S1 首日按 [TASK-S1-D1-04](../docs/plans/TASK-S1-D1.md) 落首批 JSON Schema/OpenAPI，按 `/api/v1` 版本化）
- 负责人：Lead / 契约任务负责人
- 关联：[需求 v1.5](../docs/product/requirements-v1.5.md)、[设计方案 v0.5](../docs/product/design-proposal-v0.5.md) 第 12 节、[架构总览 v0.6](../docs/architecture/overview.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md) 5.8、[AI 契约草案](contracts-ai-v3.md)、[规范 06](../docs/standards/06-session-startup-and-handoff.md)
- 规则：契约先行；破坏性变更新建版本；密钥只放占位符；实现与测试以契约为准。

## 0. 通用约定

- 所有接口前缀 `/api/v1`；除配对/注册等明确说明外，使用 `Authorization: Bearer <session_or_agent_token>`。
- 时间统一 UTC ISO 8601；ID 用不可猜测字符串（ULID/UUID）；分页 `cursor/limit`。
- 错误响应：`{"error": {"code": "STRING_CODE", "message": "human readable", "details": {}}}`。
- 实例能力协商：`GET /api/v1/capabilities` →

```json
{
  "instance_role": "official",
  "upstream_publish": true,
  "features": ["accounts", "sharing", "library_sync", "export_import", "printers", "agents", "assistant_server_ai"]
}
```

自建实例 `instance_role: "self_hosted"`、`upstream_publish: false`；服务端必须拒绝任何来自自建实例的主库推送请求（403 `UPSTREAM_PUBLISH_FORBIDDEN`）。

## 1. 数据包

### 1.1 LibraryManifest（主库数据包，随 GitHub Release 发布）

```json
{
  "schema_version": "v3",
  "library_version": "library-v2026.12.0",
  "published_at": "2026-12-24T00:00:00Z",
  "min_client_version": "0.1.0",
  "min_server_version": "0.1.0",
  "chunks": [
    {"id": "knowledge-0001", "path": "chunks/knowledge-0001.jsonl", "sha256": "REPLACE_ME", "size": 0, "entities": ["knowledge_nodes", "knowledge_edges"]},
    {"id": "questions-0001", "path": "chunks/questions-0001.jsonl", "sha256": "REPLACE_ME", "size": 0, "entities": ["questions", "rubrics", "sources"]}
  ],
  "signature": "REPLACE_ME"
}
```

- `signature` 为官方私钥对 manifest 规范化字节的签名；客户端/服务端内置官方公钥验证。`REPLACE_ME` 仅占位，真实值不进仓库。
- 分片内容为版本化导出（JSONL 或 SQLite dump + 资源包，S1 实现时定）；资源文件按内容哈希寻址。
- `SyncState`：`{"source": "github|server", "installed_version": "library-v2026.12.0", "last_checked_at": "...", "last_error": null}`。

### 1.2 ExportPackage（自建服务端内容分享包）

```json
{
  "package_type": "content_share",
  "schema_version": "v3",
  "content_version": "2026-12-24.1",
  "exported_at": "2026-12-24T00:00:00Z",
  "source_instance": {"instance_id": "REPLACE_ME", "name": "my-server", "role": "self_hosted"},
  "scope": {"subjects": ["math", "physics"], "entities": ["knowledge", "questions", "question_types", "summaries", "sources", "assets"]},
  "excludes": ["accounts", "personal_data", "logs", "secrets", "printers", "agents"],
  "chunks": [{"id": "content-0001", "path": "chunks/content-0001.jsonl", "sha256": "REPLACE_ME", "size": 0}],
  "signature": null
}
```

- 默认不含账号、个人库、回响、行囊、日志、密钥、打印机与 Agent 配置；未授权扫描件/教辅电子版/个人信息必须排除或导入时强提示。
- 自建实例导出包无官方签名（`signature` 可为 null 或实例自签）；导入方标记“来自自建实例分享包”，不视为官方主库。

### 1.3 ImportJob（导入任务）

```json
{
  "id": "imp_xxx",
  "source_type": "content_share|backup|server_library|file",
  "source_ref": "upload_id_or_path",
  "target": "global|subject|new_copy",
  "conflict_policy": "skip|overwrite|keep_both|new_copy",
  "status": "validating|preview_ready|importing|succeeded|failed|rolled_back",
  "stats": {"items": 0, "duplicates": 0, "conflicts": 0, "imported": 0, "skipped": 0},
  "preview": [{"entity": "question", "id": "...", "status": "new|duplicate|conflict", "source_label": "self_hosted_share"}],
  "error": null
}
```

接口：`POST /api/v1/admin/imports`（上传/引用包，校验并生成预览）、`GET /api/v1/admin/imports/{id}`、`POST /api/v1/admin/imports/{id}/apply`（带 `conflict_policy`，事务应用）、`POST /api/v1/admin/imports/{id}/rollback`（若支持）。仅管理员。

### 1.4 BackupPackage（完整备份包）

- 内容：SQLite 数据库 + 文件资源 + 账号/个人数据/配置；加密（密码或密钥）；`package_type: "full_backup"`；仅管理员本地迁移/灾备，不作为公开分享包，不通过分享接口分发。
- 导出：`POST /api/v1/admin/backups`；恢复：`POST /api/v1/admin/backups/restore`（二次确认、校验、迁移、失败回滚）。

## 2. 无账号本地档案与合并

```json
{
  "LocalProfile": {"id": "lp_xxx", "name": "本机档案", "created_at": "...", "bound_account_id": null},
  "MergeRequest": {"profile_id": "lp_xxx", "account_id": "acc_xxx", "items": [{"type": "question|override|note|review_item", "id": "...", "include": true}], "conflict_policy": "keep_both"}
}
```

- 客户端本地档案不产生服务端用户；无账号不调用分享/上传/推送/Agent 注册接口。
- 绑定合并：`POST /api/v1/me/merge-local-profile`（分片/幂等 operation id）→ 逐条返回 `imported|duplicate|conflict|rejected`；服务端按内容哈希去重，冲突保留双方；本地副本保留；退出/解绑后本地档案仍可用。
- 已登录离线：客户端 `op_log` 保存操作，联网后按幂等 id 补传。

## 3. 个性化覆盖与 AI 修改

```json
{
  "PersonalOverride": {
    "id": "po_xxx",
    "base_item_type": "question|knowledge_node|question_type|summary",
    "base_item_id": "q_xxx",
    "base_version": 3,
    "patch": [{"op": "replace", "path": "/analysis", "value": "..."}],
    "origin": "manual|ai",
    "ai_meta": {"model": "REPLACE_ME", "prompt_version": "v1", "generated_at": "...", "validated": true},
    "status": "draft|adopted",
    "visibility": "local|server",
    "sync_state": "local_only|uploaded|conflict",
    "conflict": null
  }
}
```

- 默认 `visibility: local`、`sync_state: local_only`。
- 手动批量上传：`POST /api/v1/personal-overrides/batch-upload`，请求 `{"override_ids": ["po_1", "po_2"], "preview": false}`；响应逐条 `{"id": "po_1", "result": "uploaded|conflict|rejected", "server_id": "...", "reason": null}`；支持进度查询/失败重试。**不得提供自动上传定时器/开关/后台自动任务。**
- 撤回：`POST /api/v1/personal-overrides/{id}/withdraw`（删除服务端副本，本地保留）。
- 主库更新重放：按 `base_version` 重放 patch；失败标 `conflict`，保留双方。

## 4. 分享与主库贡献

```json
{
  "Share": {"id": "sh_xxx", "owner_id": "acc_xxx", "target": {"type": "user|group|public", "id": "..."}, "permission": "read|edit", "expires_at": null, "revoked_at": null, "items": [{"type": "question", "id": "..."}]},
  "Contribution": {"id": "ct_xxx", "submitter_id": "acc_xxx", "target": "server_global|github_upstream", "item_ids": ["..."], "status": "draft|validating|reviewing|approved|rejected|published", "reviewer_id": null, "review_notes": null, "published_library_version": null}
}
```

- `github_upstream` 目标仅官方实例可创建/发布；自建实例返回 403 `UPSTREAM_PUBLISH_FORBIDDEN`。
- 分享权限、有效期、撤回、接收方引用/导入副本；导入时保留出处签/来源等级/许可范围。
- 未授权扫描件/教辅电子版/含个人信息内容不得进入分享包、总库、主库（校验/审核拒绝）。

## 5. 问派蒙 AI Agent 与本地 API 配置

```json
{
  "AIProviderConfig": {"id": "ai_xxx", "scope": "client_local", "name": "my-api", "base_url": "https://example.invalid/v1", "api_key_ref": "system_credential:ai_xxx", "model": "REPLACE_ME", "timeout_s": 60, "max_retries": 2, "is_default": true},
  "AssistantSession": {"id": "as_xxx", "title": "...", "messages": [{"role": "user|assistant|tool", "content": "...", "refs": ["source_id"], "model": "REPLACE_ME"}], "created_at": "...", "synced": false},
  "AssistantToolCall": {"id": "at_xxx", "session_id": "as_xxx", "tool": "read_context|search_library|draft_note|add_personal_knowledge|edit_personal_item|submit_to_review", "arguments": {}, "status": "proposed|confirmed|applied|rejected|reverted", "requires_confirmation": true},
  "AssistantSuggestion": {"id": "sg_xxx", "type": "note|knowledge_card|question|summary|edit_diff", "target": "personal_note|personal_knowledge|personal_review|draft", "diff": null, "status": "draft|adopted|discarded|reverted"}
}
```

- `AIProviderConfig` 按 scope 分两处定义：客户端本地（本节示例，`scope: client_local`，密钥存系统加密凭据 `api_key_ref`）与服务端实例级（[AI 契约草案](contracts-ai-v3.md) 1.1，`scope: server`，仅管理员可改，字段以该文为准）；两者都只允许引用/掩码，服务端/文档/日志不出现明文；服务端配置的密钥不下发客户端。
- 未连接/无账号：客户端直接调用本地配置的 OpenAI 兼容接口；不调用服务端 AI 接口。
- 已连接：客户端可选本地配置或服务端 AI 配置；`submit_to_review` 仅在有账号且已连接时可用。
- 写操作必须 `requires_confirmation: true` → 用户确认 → 应用 → 可撤销；总库/主库/他人数据不可直接写。
- 无自动上传：`AssistantSession`/`AssistantSuggestion`/`PersonalOverride` 均不自动同步到服务端。

## 6. 客户端 Agent（设备代理）

### 6.1 实体

```json
{
  "Agent": {"id": "ag_xxx", "name": "书房电脑", "platform": "windows|android|printer_gateway|simulator", "client_version": "0.1.0", "agent_version": "0.1.0", "account_id": "acc_xxx", "capabilities": ["print.a4", "sync.library"], "status": "online|offline|busy|revoked", "last_seen_at": "...", "token_id": "tk_xxx", "revoked_at": null},
  "AgentTask": {"id": "task_xxx", "agent_id": "ag_xxx", "type": "print|library_sync|file_import|file_export|scan_upload|backup_assist|diagnose|notify", "payload": {}, "priority": 10, "timeout_s": 120, "retry": {"max_attempts": 3, "backoff_s": 5}, "idempotency_key": "task_xxx", "status": "queued|assigned|running|succeeded|failed|cancelled|expired", "progress": 0, "result": null, "error": null, "created_by": "acc_xxx", "created_at": "...", "updated_at": "..."}
}
```

### 6.2 接口

| 方法与路径 | 说明 |
| --- | --- |
| `POST /api/v1/agents/pair/start` | 客户端发起配对，返回一次性配对码/二维码（短有效期） |
| `POST /api/v1/agents/pair/confirm` | 登录用户确认配对 |
| `POST /api/v1/agents/register` | 上报元数据与能力，返回 `agent_id` 与凭证（一次性） |
| `POST /api/v1/agents/{id}/token/rotate` | 轮换凭证 |
| `GET /api/v1/agents/ws` | WebSocket over TLS（主） |
| `POST /api/v1/agents/{id}/heartbeat` | HTTPS 轮询兜底心跳 |
| `GET /api/v1/agents/{id}/tasks?status=queued` | 拉取待执行任务 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/ack` | 接单确认 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/progress` | 进度上报 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/result` | 成功/失败回执 |
| `POST /api/v1/agents/{id}/tasks/{task_id}/cancel` | 服务端下发取消（经 WS 或任务接口） |
| `GET /api/v1/admin/agents`、`GET /api/v1/admin/agents/{id}` | 管理列表/详情 |
| `PATCH /api/v1/admin/agents/{id}` | 重命名/设默认 |
| `POST /api/v1/admin/agents/{id}/revoke`、`.../rotate-token`、`.../diagnose` | 吊销/轮换/诊断 |
| `DELETE /api/v1/admin/agents/{id}` | 解绑（保留历史任务/审计） |
| `GET /api/v1/admin/agent-tasks`、`POST /api/v1/admin/agent-tasks/{id}/retry`、`POST /api/v1/admin/agent-tasks/{id}/cancel` | 任务中心 |

### 6.3 消息与状态

- 消息：`{"type": "task.assign|task.cancel|task.progress|task.result|agent.heartbeat|capabilities.update|ping|pong", "id": "msg_xxx", "ts": "...", "payload": {}}`。
- 状态机：`queued → assigned → running → succeeded / failed / cancelled / expired`；终态不可回退。
- 错误码：`PRINTER_OFFLINE`、`PAPER_OUT`、`PRINT_FAILED`、`FILE_TOO_LARGE`、`PERMISSION_DENIED`、`UNSUPPORTED`、`TIMEOUT`、`CANCELLED`。
- 幂等：`idempotency_key` 由服务端生成；Agent 本地记录已执行终态任务，重连后不重复执行打印等有副作用任务；离线期间任务结果补报。
- 能力：`print.a4`、`print.thermal`、`scan.camera`、`files.import`、`files.export`、`storage.local`、`render.pdf`、`render.bitmap`、`sync.library`、`backup.assist`、`notify`、`diagnose`。
- 安全：配对码一次性短有效期；用户显式授权；凭证与用户会话分离、可轮换/吊销；能力逐项开关；仅授权目录；任务参数校验/路径穿越防护/大小限制；禁止远程桌面/任意命令/静默读文件/后台偷拍录音/绕过系统权限；审计脱敏。
- 管理权限：管理员管理本实例全部 Agent；普通成员仅管理自己账号绑定的 Agent 与自己的任务。

## 7. 打印机与打印任务

```json
{
  "Printer": {"id": "pr_xxx", "name": "书房 58mm", "kind": "a4_system|network|thermal_58|simulator", "connection": {"type": "ble|wifi|usb|system|ip", "ref": "REPLACE_ME"}, "capabilities": {"paper_width_mm": 58, "dpi": 203, "color": false}, "defaults": {"density": 80, "speed": 4}, "status": "online|offline|paper_out|error", "agent_id": null},
  "PrintJob": {"id": "pj_xxx", "printer_id": "pr_xxx", "source": {"type": "selection|review|new_types|manual", "ref": "..."}, "format": "blank|answer|analysis", "params": {}, "status": "queued|rendering|sending|printing|done|failed|cancelled", "progress": 0, "error": null, "created_by": "acc_xxx"}
}
```

- 接口：`GET/POST /api/v1/printers`、`PATCH/DELETE /api/v1/printers/{id}`、`POST /api/v1/print-jobs`、`GET /api/v1/print-jobs/{id}`、`POST /api/v1/print-jobs/{id}/cancel|retry`；客户端本地直连打印不经过服务端接口。
- 基础设置分层：设备默认 < 服务端打印机档案策略 < 本地用户设置（直连时）；任务参数随任务下发并回显，按能力校验。

## 8. 实现顺序（S1 起）

1. 先落 JSON Schema/OpenAPI：基础实体（Source/KnowledgeNode/Question/QuestionType/Rubric/…）+ 本文件 V3 实体。
2. 服务端：`/api/v1/capabilities`、账号/会话、`/api/v1/admin/imports`、`/api/v1/admin/backups`、`/api/v1/personal-overrides/batch-upload`、`/api/v1/admin/agents*`、`/api/v1/printers*`。
3. 客户端：本地档案、本地 API 配置、问派蒙运行时、Agent 配对/心跳/任务循环。
4. 契约测试覆盖：官方/自建能力差异、导入校验/回滚、合并去重、批量上传无自动路径、Agent 幂等/吊销、打印设置分层。
