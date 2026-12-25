-- 0003_ai_skeleton（up）：AI 表骨架（服务端 AI 配置、提示词版本、记忆、项目级基线、用量）。
-- S1 只建表/约束/索引/触发器，不实现 CRUD 或后台逻辑。约定：
--   * ID 为 TEXT；时间为 TEXT（UTC ISO 8601，默认 UTC now）；布尔为 INTEGER 0/1。
--   * JSON 数组/对象列存 TEXT，CHECK json_valid 且限定 json_type（array/object）。
--   * 枚举用 CHECK 限定；外键关系见各表 REFERENCES。
--   * 安全红线：ai_providers 不存明文 api_key，仅 api_key_ref（引用）+ 可选 api_key_masked（掩码）；
--     ai_usage_logs 不存 prompt/响应原文或密钥列。
--   * 并行隔离：本迁移不引用 0002 的表；owner_account_id/account_id/created_by 不加跨迁移外键。

CREATE TABLE ai_providers (
    id TEXT PRIMARY KEY NOT NULL,
    scope TEXT NOT NULL DEFAULT 'server' CHECK (scope IN ('server')),
    name TEXT NOT NULL CHECK (length(name) > 0),
    kind TEXT NOT NULL DEFAULT 'openai_compatible' CHECK (kind IN ('openai_compatible')),
    base_url TEXT NOT NULL CHECK (length(base_url) > 0),
    api_key_ref TEXT NOT NULL CHECK (length(api_key_ref) > 0),
    api_key_masked TEXT,
    default_model TEXT NOT NULL CHECK (length(default_model) > 0),
    models TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(models) AND json_type(models) = 'array'),
    timeout_s INTEGER NOT NULL DEFAULT 60 CHECK (timeout_s BETWEEN 1 AND 600),
    max_retries INTEGER NOT NULL DEFAULT 2 CHECK (max_retries BETWEEN 0 AND 10),
    concurrency INTEGER NOT NULL DEFAULT 2 CHECK (concurrency BETWEEN 1 AND 64),
    stream INTEGER NOT NULL DEFAULT 1 CHECK (stream IN (0, 1)),
    proxy TEXT,
    egress_allowlist TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(egress_allowlist) AND json_type(egress_allowlist) = 'array'),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE ai_model_routes (
    task TEXT PRIMARY KEY NOT NULL CHECK (task IN (
        'assistant_chat', 'explain_text', 'add_knowledge', 'ocr', 'grading',
        'question_type_summary', 'review_generate', 'embedding', 'tts'
    )),
    provider_id TEXT NOT NULL REFERENCES ai_providers(id),
    model TEXT NOT NULL CHECK (length(model) > 0),
    params TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(params) AND json_type(params) = 'object'),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE prompt_templates (
    id TEXT PRIMARY KEY NOT NULL,
    task TEXT NOT NULL CHECK (task IN (
        'assistant_chat', 'explain_text', 'add_knowledge', 'ocr', 'grading',
        'question_type_summary', 'review_generate', 'embedding', 'tts'
    )),
    name TEXT NOT NULL CHECK (length(name) > 0),
    variables TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(variables) AND json_type(variables) = 'array'),
    active_version INTEGER CHECK (active_version IS NULL OR active_version >= 1),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CONSTRAINT uq_prompt_templates_task_name UNIQUE (task, name)
);

CREATE INDEX idx_prompt_templates_task ON prompt_templates(task);

CREATE TABLE prompt_versions (
    id TEXT PRIMARY KEY NOT NULL,
    template_id TEXT NOT NULL REFERENCES prompt_templates(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version >= 1),
    template TEXT NOT NULL CHECK (length(template) > 0),
    status TEXT NOT NULL CHECK (status IN ('draft', 'published', 'archived')),
    changelog TEXT NOT NULL,
    created_by TEXT NOT NULL CHECK (length(created_by) > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    published_at TEXT,
    CONSTRAINT uq_prompt_versions_template_version UNIQUE (template_id, version)
);

CREATE INDEX idx_prompt_versions_template ON prompt_versions(template_id);

CREATE TABLE memory_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    provider TEXT NOT NULL DEFAULT 'builtin' CHECK (provider IN ('builtin', 'mem0', 'langmem_eval')),
    auto_extract INTEGER NOT NULL DEFAULT 0 CHECK (auto_extract IN (0, 1)),
    require_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (require_confirmation IN (0, 1)),
    retention_days INTEGER NOT NULL DEFAULT 180,
    max_items INTEGER NOT NULL DEFAULT 500,
    top_k INTEGER NOT NULL DEFAULT 6,
    inject_token_budget INTEGER NOT NULL DEFAULT 800,
    vector_enabled INTEGER NOT NULL DEFAULT 0 CHECK (vector_enabled IN (0, 1)),
    embedding_provider_id TEXT REFERENCES ai_providers(id),
    sensitive_filter TEXT NOT NULL DEFAULT '["name","school","api_key","image"]'
        CHECK (json_valid(sensitive_filter) AND json_type(sensitive_filter) = 'array'),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 单行实例策略的默认行：其余列走默认值，updated_at 用列默认 UTC now。
INSERT INTO memory_settings (id) VALUES (1);

CREATE TABLE memories (
    id TEXT PRIMARY KEY NOT NULL,
    owner_account_id TEXT CHECK (owner_account_id IS NULL OR length(owner_account_id) > 0),
    scope TEXT NOT NULL CHECK (scope IN ('project', 'account', 'session')),
    type TEXT NOT NULL CHECK (type IN (
        'preference', 'goal', 'learning_state', 'weak_point', 'fact', 'session_summary', 'interaction_pref'
    )),
    content TEXT NOT NULL CHECK (length(content) > 0),
    source TEXT NOT NULL CHECK (source IN ('user', 'ai_extracted', 'imported', 'baseline')),
    confidence REAL NOT NULL DEFAULT 0.8 CHECK (confidence >= 0 AND confidence <= 1),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled', 'expired')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT,
    embedding TEXT CHECK (embedding IS NULL OR (json_valid(embedding) AND json_type(embedding) = 'array')),
    CONSTRAINT chk_memories_scope_owner CHECK (
        (scope = 'project' AND source = 'baseline' AND owner_account_id IS NULL)
        OR (scope IN ('account', 'session') AND owner_account_id IS NOT NULL)
    )
);

CREATE INDEX idx_memories_owner_scope ON memories(owner_account_id, scope, status);
CREATE INDEX idx_memories_status ON memories(status);

-- 全文索引：FTS5 外部内容表（trigram 分词，支持中文子串检索）。
CREATE VIRTUAL TABLE memories_fts USING fts5(
    content,
    type,
    source,
    content='memories',
    content_rowid='rowid',
    tokenize='trigram'
);

-- 同步触发器：memories 插入时写入索引行。
CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content, type, source)
    VALUES (new.rowid, new.content, new.type, new.source);
END;

-- 同步触发器：memories 删除时用外部内容表的 'delete' 写法移除索引行。
CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, type, source)
    VALUES ('delete', old.rowid, old.content, old.type, old.source);
END;

-- 同步触发器：memories 更新时先按旧值 'delete'，再插入新值（不能残留旧索引行）。
CREATE TRIGGER memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, type, source)
    VALUES ('delete', old.rowid, old.content, old.type, old.source);
    INSERT INTO memories_fts(rowid, content, type, source)
    VALUES (new.rowid, new.content, new.type, new.source);
END;

CREATE TABLE ai_baselines (
    version TEXT PRIMARY KEY NOT NULL,
    schema_version TEXT NOT NULL DEFAULT 'v1' CHECK (schema_version = 'v1'),
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    min_client_version TEXT NOT NULL CHECK (length(min_client_version) > 0),
    min_server_version TEXT NOT NULL CHECK (length(min_server_version) > 0),
    prompts TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(prompts) AND json_type(prompts) = 'array'),
    seed_memories TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(seed_memories) AND json_type(seed_memories) = 'array'),
    routes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(routes) AND json_type(routes) = 'array'),
    safety_rules TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(safety_rules) AND json_type(safety_rules) = 'array'),
    eval_cases TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(eval_cases) AND json_type(eval_cases) = 'array'),
    tool_policy TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(tool_policy) AND json_type(tool_policy) = 'object'),
    signature TEXT NOT NULL DEFAULT 'REPLACE_ME' CHECK (length(signature) > 0),
    is_builtin INTEGER NOT NULL DEFAULT 0 CHECK (is_builtin IN (0, 1)),
    loaded_at TEXT
);

CREATE TABLE ai_usage_logs (
    id TEXT PRIMARY KEY NOT NULL,
    account_id TEXT,
    task TEXT NOT NULL CHECK (task IN (
        'assistant_chat', 'explain_text', 'add_knowledge', 'ocr', 'grading',
        'question_type_summary', 'review_generate', 'embedding', 'tts'
    )),
    provider_id TEXT REFERENCES ai_providers(id) ON DELETE SET NULL,
    model TEXT,
    prompt_version TEXT,
    baseline_version TEXT,
    tokens_in INTEGER NOT NULL DEFAULT 0 CHECK (tokens_in >= 0),
    tokens_out INTEGER NOT NULL DEFAULT 0 CHECK (tokens_out >= 0),
    latency_ms INTEGER NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
    status TEXT NOT NULL CHECK (status IN ('ok', 'error', 'degraded')),
    error_code TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX idx_ai_usage_logs_created_at ON ai_usage_logs(created_at);
CREATE INDEX idx_ai_usage_logs_task ON ai_usage_logs(task);
