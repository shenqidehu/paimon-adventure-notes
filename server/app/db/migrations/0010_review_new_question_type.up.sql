-- 0010_review_new_question_type.up.sql
-- 新题型落库接入把关台：audit_logs.target_type 的 CHECK 枚举增加 'new_question_type'。
-- SQLite 不能直接修改 CHECK 约束：按「建新表 → 复制全部旧数据 → 删旧表 → 重命名 → 重建索引」重建，
-- 保留 audit_logs 的 11 列、全部既有行、CHECK 约束与两条索引（idx_audit_logs_target / idx_audit_logs_created_at）。
-- 本迁移不涉及外键：仓库内没有任何表 REFERENCES audit_logs（grep 全部迁移确认）。
--
-- 历史行回填（S3-V 复核 M7）：
--   0010 之前由 s3_d 写入的新题型审计是 target_type='other' + details.target='new_question_type'；
--   up 时把这类行（以及 0010 down 留下的 original_target_type 标记行）归到 'new_question_type'，
--   使同一新题型的审计链连续、可按 target_type=new_question_type 查到全部历史。
--   down 会给 new_question_type 行打 details.original_target_type='new_question_type' 标记，
--   再次 up 时按该标记恢复并去掉标记键（见下方 details 列）。
CREATE TABLE audit_logs_new (
    id TEXT PRIMARY KEY NOT NULL,
    target_type TEXT NOT NULL CHECK (
        target_type IN (
            'source',
            'knowledge_node',
            'knowledge_edge',
            'question',
            'question_type',
            'rubric',
            'ai_provider_config',
            'model_route',
            'prompt_template',
            'prompt_version',
            'memory_item',
            'ai_baseline_package',
            'new_question_type',
            'other'
        )
    ),
    target_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (length(action) > 0),
    submitted_by TEXT NOT NULL,
    reviewed_by TEXT NULL,
    decision TEXT NOT NULL CHECK (
        decision IN (
            'pending',
            'approved',
            'approved_with_changes',
            'rejected',
            'published',
            'rolled_back',
            'archived',
            'not_applicable'
        )
    ),
    comment TEXT NULL,
    details TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details) AND json_type(details) = 'object'),
    target_version INTEGER NOT NULL CHECK (target_version >= 1),
    created_at TEXT NOT NULL
);

INSERT INTO audit_logs_new (
    id, target_type, target_id, action, submitted_by, reviewed_by, decision, comment,
    details, target_version, created_at
)
SELECT
    id,
    CASE
        WHEN target_type = 'new_question_type' THEN 'new_question_type'
        WHEN target_type = 'other'
             AND json_valid(details)
             AND json_type(details) = 'object'
             AND COALESCE(json_extract(details, '$.target'), '') = 'new_question_type'
            THEN 'new_question_type'
        WHEN target_type = 'other'
             AND json_valid(details)
             AND json_type(details) = 'object'
             AND COALESCE(json_extract(details, '$.original_target_type'), '') = 'new_question_type'
            THEN 'new_question_type'
        ELSE target_type
    END,
    target_id,
    action,
    submitted_by,
    reviewed_by,
    decision,
    comment,
    CASE
        WHEN json_valid(details)
             AND json_type(details) = 'object'
             AND COALESCE(json_extract(details, '$.original_target_type'), '') = 'new_question_type'
            THEN json_remove(details, '$.original_target_type')
        ELSE details
    END,
    target_version,
    created_at
FROM audit_logs;

DROP TABLE audit_logs;

ALTER TABLE audit_logs_new RENAME TO audit_logs;

CREATE INDEX idx_audit_logs_target ON audit_logs (target_type, target_id);
CREATE INDEX idx_audit_logs_created_at ON audit_logs (created_at);
