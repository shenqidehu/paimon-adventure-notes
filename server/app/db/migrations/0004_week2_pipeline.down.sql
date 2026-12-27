-- 0004_week2_pipeline（down）：逆序删除第二周新增的索引与 5 张表（不触碰既有表）。

DROP INDEX IF EXISTS idx_teaching_paths_status;
DROP INDEX IF EXISTS idx_teaching_paths_subject;
DROP INDEX IF EXISTS idx_ingest_items_question;
DROP INDEX IF EXISTS idx_ingest_items_status;
DROP INDEX IF EXISTS idx_ingest_items_page;
DROP INDEX IF EXISTS idx_ingest_items_batch;
DROP INDEX IF EXISTS idx_ingest_pages_asset;
DROP INDEX IF EXISTS idx_ingest_pages_batch;
DROP INDEX IF EXISTS idx_ingest_batches_subject;
DROP INDEX IF EXISTS idx_ingest_batches_status;
DROP INDEX IF EXISTS idx_figures_book;
DROP INDEX IF EXISTS idx_figures_asset;
DROP INDEX IF EXISTS idx_assets_kind;

DROP TABLE IF EXISTS teaching_paths;
DROP TABLE IF EXISTS ingest_items;
DROP TABLE IF EXISTS ingest_pages;
DROP TABLE IF EXISTS ingest_batches;
DROP TABLE IF EXISTS figures;
DROP TABLE IF EXISTS assets;
