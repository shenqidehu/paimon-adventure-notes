-- 0006_s3_notes（up）：S3-01-A 个人笔记与版本历史——notes、note_versions 两张表（按账号隔离）。
-- 约定：ID 为 TEXT 主键；时间为 UTC ISO 8601 文本；枚举用 CHECK；不触碰 knowledge_nodes 等总库内容表（仅 notes.node_id 只读引用，节点删除时置 NULL 不删笔记）。

CREATE TABLE notes (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    node_id TEXT NULL REFERENCES knowledge_nodes (id) ON DELETE SET NULL,
    title TEXT NULL CHECK (title IS NULL OR length(title) <= 200),
    content TEXT NOT NULL CHECK (length(content) BETWEEN 1 AND 20000),
    source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'ai')),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'confirmed')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE note_versions (
    id TEXT PRIMARY KEY NOT NULL,
    note_id TEXT NOT NULL REFERENCES notes (id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version >= 1),
    title TEXT NULL CHECK (title IS NULL OR length(title) <= 200),
    content TEXT NOT NULL CHECK (length(content) BETWEEN 1 AND 20000),
    source TEXT NOT NULL CHECK (source IN ('manual', 'ai')),
    status TEXT NOT NULL CHECK (status IN ('draft', 'confirmed')),
    operation TEXT NOT NULL CHECK (
        operation IN ('create', 'update', 'ai_edit', 'confirm', 'restore')
    ),
    created_at TEXT NOT NULL,
    UNIQUE (note_id, version)
);

CREATE INDEX idx_notes_owner ON notes (owner_id);
CREATE INDEX idx_notes_owner_node ON notes (owner_id, node_id);
CREATE INDEX idx_notes_owner_status ON notes (owner_id, status);
CREATE INDEX idx_note_versions_owner ON note_versions (owner_id);
