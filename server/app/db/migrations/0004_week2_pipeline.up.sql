-- 0004_week2_pipeline（up）：第二周（S1-W2）新增 6 张表——
-- 内容寻址资产 assets、题目图像 figures、录入批次 ingest_batches、录入页面 ingest_pages、
-- 录入条目 ingest_items、教学路径配置 teaching_paths。只新增表/索引，不改既有表结构与数据。
-- 约定：ID 为 TEXT 主键；时间为 UTC ISO 8601 文本；枚举用 CHECK；JSON 用 TEXT + json_valid/json_type 校验。

CREATE TABLE assets (
    id TEXT PRIMARY KEY NOT NULL,
    sha256 TEXT NOT NULL UNIQUE CHECK (
        length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'
    ),
    media_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    kind TEXT NOT NULL DEFAULT 'original' CHECK (kind IN ('original', 'crop', 'export', 'other')),
    width INTEGER NULL CHECK (width IS NULL OR width > 0),
    height INTEGER NULL CHECK (height IS NULL OR height > 0),
    original_filename TEXT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE figures (
    id TEXT PRIMARY KEY NOT NULL,
    asset_id TEXT NOT NULL REFERENCES assets (id),
    book_id TEXT NULL,
    pdf_page INTEGER NULL CHECK (pdf_page IS NULL OR pdf_page >= 1),
    printed_page TEXT NULL,
    label TEXT NULL,
    caption TEXT NULL,
    kind TEXT NULL,
    description_md TEXT NULL,
    drawing_spec TEXT NULL CHECK (
        drawing_spec IS NULL OR (json_valid(drawing_spec) AND json_type(drawing_spec) = 'object')
    ),
    image_type TEXT NULL,
    image_bytes INTEGER NULL CHECK (image_bytes IS NULL OR image_bytes >= 0),
    image_px TEXT NULL,
    original_bbox_px TEXT NULL CHECK (
        original_bbox_px IS NULL
        OR (json_valid(original_bbox_px) AND json_type(original_bbox_px) = 'array')
    ),
    question_refs TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(question_refs) AND json_type(question_refs) = 'array'
    ),
    source_refs TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(source_refs) AND json_type(source_refs) = 'array'
    ),
    status TEXT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE ingest_batches (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (
        subject IN (
            'chinese',
            'math',
            'english',
            'physics',
            'chemistry',
            'biology',
            'politics',
            'history',
            'geography',
            'other'
        )
    ),
    source_id TEXT NULL,
    note TEXT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'processing', 'ready', 'closed', 'archived')
    ),
    created_by TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1)
);

CREATE TABLE ingest_pages (
    id TEXT PRIMARY KEY NOT NULL,
    batch_id TEXT NOT NULL REFERENCES ingest_batches (id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES assets (id),
    page_no INTEGER NOT NULL CHECK (page_no >= 1),
    status TEXT NOT NULL DEFAULT 'uploaded' CHECK (
        status IN ('uploaded', 'queued', 'recognizing', 'recognized', 'failed')
    ),
    recognizer TEXT NULL,
    job_id TEXT NULL,
    error TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    UNIQUE (batch_id, page_no)
);

CREATE TABLE ingest_items (
    id TEXT PRIMARY KEY NOT NULL,
    batch_id TEXT NOT NULL REFERENCES ingest_batches (id) ON DELETE CASCADE,
    page_id TEXT NULL REFERENCES ingest_pages (id) ON DELETE SET NULL,
    item_no INTEGER NOT NULL CHECK (item_no >= 1),
    origin TEXT NOT NULL DEFAULT 'manual' CHECK (origin IN ('recognized', 'manual')),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'recognized', 'edited', 'submitted', 'discarded')
    ),
    payload TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(payload) AND json_type(payload) = 'object'
    ),
    bbox TEXT NULL CHECK (
        bbox IS NULL OR (json_valid(bbox) AND json_type(bbox) = 'object')
    ),
    confidence REAL NULL CHECK (
        confidence IS NULL OR (confidence >= 0 AND confidence <= 1)
    ),
    question_id TEXT NULL REFERENCES questions (id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    UNIQUE (batch_id, item_no)
);

CREATE TABLE teaching_paths (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (
        subject IN (
            'chinese',
            'math',
            'english',
            'physics',
            'chemistry',
            'biology',
            'politics',
            'history',
            'geography',
            'other'
        )
    ),
    stage TEXT NOT NULL CHECK (stage IN ('junior', 'senior', 'other')),
    description TEXT NULL,
    volume_rules TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(volume_rules) AND json_type(volume_rules) = 'array'
    ),
    node_overrides TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(node_overrides) AND json_type(node_overrides) = 'array'
    ),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'archived')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_by TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_assets_kind ON assets (kind);
CREATE INDEX idx_figures_asset ON figures (asset_id);
CREATE INDEX idx_figures_book ON figures (book_id);
CREATE INDEX idx_ingest_batches_status ON ingest_batches (status);
CREATE INDEX idx_ingest_batches_subject ON ingest_batches (subject);
CREATE INDEX idx_ingest_pages_batch ON ingest_pages (batch_id);
CREATE INDEX idx_ingest_pages_asset ON ingest_pages (asset_id);
CREATE INDEX idx_ingest_items_batch ON ingest_items (batch_id);
CREATE INDEX idx_ingest_items_page ON ingest_items (page_id);
CREATE INDEX idx_ingest_items_status ON ingest_items (status);
CREATE INDEX idx_ingest_items_question ON ingest_items (question_id);
CREATE INDEX idx_teaching_paths_subject ON teaching_paths (subject);
CREATE INDEX idx_teaching_paths_status ON teaching_paths (status);
