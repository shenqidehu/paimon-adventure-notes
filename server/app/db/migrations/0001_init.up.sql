-- 0001_init（up）：最小占位元数据表。完整业务表由后续迁移追加。
CREATE TABLE app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
