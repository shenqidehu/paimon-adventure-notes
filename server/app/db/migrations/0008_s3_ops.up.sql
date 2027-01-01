-- 0008_s3_ops（up）：S3 运维基础——打印任务表 print_jobs。
-- 只新增表与索引，不改既有表结构与数据。模板内置在服务端代码中，不建模板表。
-- 约定：ID 为 TEXT 主键；时间为 UTC ISO 8601 毫秒文本；枚举用 CHECK；
-- JSON 用 TEXT + json_valid/json_type 校验；idempotency_key 按创建者唯一（NULL 不参与）。

CREATE TABLE print_jobs (
    id TEXT PRIMARY KEY NOT NULL,
    template_id TEXT NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('thermal_58', 'a4')),
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'done', 'failed', 'cancelled')
    ),
    payload_json TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(payload_json) AND json_type(payload_json) = 'object'
    ),
    result_json TEXT NULL CHECK (
        result_json IS NULL OR (json_valid(result_json) AND json_type(result_json) = 'object')
    ),
    error TEXT NULL,
    idempotency_key TEXT NULL,
    created_by TEXT NOT NULL REFERENCES users (id),
    created_at TEXT NOT NULL,
    started_at TEXT NULL,
    finished_at TEXT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX uq_print_jobs_creator_key
    ON print_jobs (created_by, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX idx_print_jobs_status ON print_jobs (status);
CREATE INDEX idx_print_jobs_created_by ON print_jobs (created_by);
CREATE INDEX idx_print_jobs_created_at ON print_jobs (created_at);
