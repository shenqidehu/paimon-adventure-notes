-- 0003_ai_skeleton（down）：先删三条同步触发器（各自独立语句），再删 FTS5 虚表，最后按依赖逆序删表。
DROP TRIGGER IF EXISTS memories_au;
DROP TRIGGER IF EXISTS memories_ad;
DROP TRIGGER IF EXISTS memories_ai;
DROP TABLE IF EXISTS memories_fts;
DROP TABLE IF EXISTS memories;
DROP TABLE IF EXISTS ai_usage_logs;
DROP TABLE IF EXISTS ai_baselines;
DROP TABLE IF EXISTS memory_settings;
DROP TABLE IF EXISTS prompt_versions;
DROP TABLE IF EXISTS prompt_templates;
DROP TABLE IF EXISTS ai_model_routes;
DROP TABLE IF EXISTS ai_providers;
