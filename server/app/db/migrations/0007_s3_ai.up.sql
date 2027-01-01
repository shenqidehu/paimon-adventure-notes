-- 0007_s3_ai（up）：S3 AI 基础补齐（不重复建 0003_ai_skeleton 已有的 ai_* / memories / memories_fts 表）。
--   1) memory_confirmations：记忆写入确认状态（pending/confirmed）；旧记忆无记录时按 confirmed 兼容处理。
--   2) ai_baseline_overrides：实例管理员对项目级基线的白名单覆盖（单行 JSON；不回写项目级基线）。
--   3) prompt_versions 发布版本不可修改/删除的触发器（仅保护内容列；status/published_at 可变更以支持发布、归档、回滚）。
-- 约定：每条语句以分号结尾，不写事务控制语句；时间列为 UTC ISO 8601 文本；布尔/枚举用 CHECK 限定。

CREATE TABLE memory_confirmations (
    memory_id TEXT PRIMARY KEY NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'confirmed')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    confirmed_at TEXT
);

CREATE INDEX idx_memory_confirmations_state ON memory_confirmations(state);

CREATE TABLE ai_baseline_overrides (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    payload TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload) AND json_type(payload) = 'object'),
    updated_by TEXT,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 单行实例覆盖的默认空行。
INSERT INTO ai_baseline_overrides (id, payload) VALUES (1, '{}');

-- 发布/归档的提示词版本：正文、changelog、作者、时间、版本号、模板归属一律不可改。
CREATE TRIGGER prompt_versions_published_immutable
BEFORE UPDATE OF template, changelog, created_by, created_at, version, template_id ON prompt_versions
WHEN OLD.status IN ('published', 'archived')
BEGIN
    SELECT RAISE(ABORT, 'PROMPT_VERSION_IMMUTABLE');
END;

-- 发布/归档的提示词版本：不可删除（历史可追溯）。
CREATE TRIGGER prompt_versions_published_no_delete
BEFORE DELETE ON prompt_versions
WHEN OLD.status IN ('published', 'archived')
BEGIN
    SELECT RAISE(ABORT, 'PROMPT_VERSION_IMMUTABLE');
END;
