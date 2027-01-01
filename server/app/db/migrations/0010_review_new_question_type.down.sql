-- 0010_review_new_question_type.down.sql
-- 回滚：audit_logs.target_type 的 CHECK 枚举恢复原 13 项（去掉 'new_question_type'）。
-- 若已存在 target_type = 'new_question_type' 的审计行，回滚时归并为 'other'，并在 details 写入
-- original_target_type='new_question_type' 标记（其余 details 原样保留），保证旧约束下不失败；
-- 再次执行 up 时按该标记恢复为 'new_question_type' 并去掉标记键（可往返，不丢目标类型）。
-- 其余行与两条索引保持不变。
CREATE TABLE audit_logs_old (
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

INSERT INTO audit_logs_old (
    id, target_type, target_id, action, submitted_by, reviewed_by, decision, comment,
    details, target_version, created_at
)
SELECT
    id,
    CASE WHEN target_type = 'new_question_type' THEN 'other' ELSE target_type END,
    target_id,
    action,
    submitted_by,
    reviewed_by,
    decision,
    comment,
    CASE
        WHEN target_type = 'new_question_type' AND json_valid(details) AND json_type(details) = 'object'
            THEN json_set(details, '$.original_target_type', 'new_question_type')
        ELSE details
    END,
    target_version,
    created_at
FROM audit_logs;

DROP TABLE audit_logs;

ALTER TABLE audit_logs_old RENAME TO audit_logs;

CREATE INDEX idx_audit_logs_target ON audit_logs (target_type, target_id);
CREATE INDEX idx_audit_logs_created_at ON audit_logs (created_at);
