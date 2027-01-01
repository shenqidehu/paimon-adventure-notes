-- 0008_s3_ops（down）：回滚 S3 运维基础打印任务表。

DROP INDEX IF EXISTS idx_print_jobs_created_at;
DROP INDEX IF EXISTS idx_print_jobs_created_by;
DROP INDEX IF EXISTS idx_print_jobs_status;
DROP INDEX IF EXISTS uq_print_jobs_creator_key;
DROP TABLE IF EXISTS print_jobs;
