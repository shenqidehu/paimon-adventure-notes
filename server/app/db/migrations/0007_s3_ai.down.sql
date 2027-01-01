-- 0007_s3_ai（down）：先删触发器，再删索引与表（与 up 逆序）。
DROP TRIGGER IF EXISTS prompt_versions_published_no_delete;
DROP TRIGGER IF EXISTS prompt_versions_published_immutable;
DROP TABLE IF EXISTS ai_baseline_overrides;
DROP INDEX IF EXISTS idx_memory_confirmations_state;
DROP TABLE IF EXISTS memory_confirmations;
