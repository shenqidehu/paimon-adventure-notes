-- 0009_s3_d（up）：S3-D 功能闭环——回响四阶（echo_items/echo_events）、练习会话（practice_sessions/practice_answers）、
-- 批阅台（grading_sessions/grading_points）、卷轴工坊选题单（selection_sheets/selection_sheet_items）、
-- 新题型落库（new_question_types）。只新增表/索引，不改既有表结构与数据。
-- 约定：ID 为 TEXT 主键；时间为 UTC ISO 8601 毫秒文本；枚举用 CHECK；JSON 用 TEXT + json_valid/json_type 校验；
-- 个人数据表（echo/practice/grading/selection）按 user_id 归属账号，新题型是总库内容（公开读、Bearer 写草稿）。

CREATE TABLE echo_items (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES questions (id) ON DELETE CASCADE,
    source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'practice', 'grading')),
    stage INTEGER NOT NULL DEFAULT 1 CHECK (stage BETWEEN 1 AND 4),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'doing', 'mastered', 'dropped')
    ),
    reason TEXT NULL CHECK (reason IS NULL OR length(reason) <= 2000),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 同一账号同一题至多一条 active（未 dropped）回响；dropped 后再次加入回响会新建一条。
CREATE UNIQUE INDEX uq_echo_items_active
    ON echo_items (user_id, question_id)
    WHERE status <> 'dropped';
CREATE INDEX idx_echo_items_user_status ON echo_items (user_id, status);
CREATE INDEX idx_echo_items_user_stage ON echo_items (user_id, stage);

CREATE TABLE echo_events (
    id TEXT PRIMARY KEY NOT NULL,
    item_id TEXT NOT NULL REFERENCES echo_items (id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK (
        event_type IN ('created', 'updated', 'advanced', 'regressed', 'mastered', 'status_changed')
    ),
    from_stage INTEGER NULL CHECK (from_stage IS NULL OR from_stage BETWEEN 1 AND 4),
    to_stage INTEGER NULL CHECK (to_stage IS NULL OR to_stage BETWEEN 1 AND 4),
    from_status TEXT NULL CHECK (
        from_status IS NULL OR from_status IN ('pending', 'doing', 'mastered', 'dropped')
    ),
    to_status TEXT NULL CHECK (
        to_status IS NULL OR to_status IN ('pending', 'doing', 'mastered', 'dropped')
    ),
    passed INTEGER NULL CHECK (passed IS NULL OR passed IN (0, 1)),
    note TEXT NULL CHECK (note IS NULL OR length(note) <= 2000),
    created_at TEXT NOT NULL
);
CREATE INDEX idx_echo_events_item ON echo_events (item_id, created_at);
CREATE INDEX idx_echo_events_user ON echo_events (user_id);

CREATE TABLE practice_sessions (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    mode TEXT NOT NULL CHECK (mode IN ('warmup', 'echo', 'focus')),
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    question_ids TEXT NOT NULL CHECK (
        json_valid(question_ids) AND json_type(question_ids) = 'array'
    ),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'finished')),
    created_at TEXT NOT NULL,
    finished_at TEXT NULL
);
CREATE INDEX idx_practice_sessions_user ON practice_sessions (user_id, status);

CREATE TABLE practice_answers (
    id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES practice_sessions (id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES questions (id) ON DELETE CASCADE,
    answer_json TEXT NOT NULL CHECK (json_valid(answer_json)),
    is_correct INTEGER NULL CHECK (is_correct IS NULL OR is_correct IN (0, 1)),
    submitted_at TEXT NOT NULL,
    order_index INTEGER NOT NULL CHECK (order_index >= 1),
    UNIQUE (session_id, question_id)
);
CREATE INDEX idx_practice_answers_session ON practice_answers (session_id, order_index);

CREATE TABLE grading_sessions (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES questions (id) ON DELETE CASCADE,
    rubric_id TEXT NULL REFERENCES rubrics (id) ON DELETE SET NULL,
    asset_id TEXT NULL REFERENCES assets (id) ON DELETE SET NULL,
    recognized_text TEXT NULL CHECK (
        recognized_text IS NULL OR length(recognized_text) <= 50000
    ),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'finalized')),
    has_rubric INTEGER NOT NULL DEFAULT 0 CHECK (has_rubric IN (0, 1)),
    score REAL NULL CHECK (score IS NULL OR score >= 0),
    full_score REAL NULL CHECK (full_score IS NULL OR full_score >= 0),
    summary TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(summary) AND json_type(summary) = 'object'
    ),
    echo_item_id TEXT NULL REFERENCES echo_items (id) ON DELETE SET NULL,
    writeback_at TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    finalized_at TEXT NULL
);
CREATE INDEX idx_grading_sessions_user ON grading_sessions (user_id, status);
CREATE INDEX idx_grading_sessions_question ON grading_sessions (question_id);

CREATE TABLE grading_points (
    id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES grading_sessions (id) ON DELETE CASCADE,
    point_id TEXT NOT NULL,
    order_index INTEGER NOT NULL CHECK (order_index >= 1),
    name TEXT NOT NULL,
    max_score REAL NOT NULL CHECK (max_score >= 0),
    awarded_score REAL NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('hit', 'miss', 'pending')),
    note TEXT NULL CHECK (note IS NULL OR length(note) <= 2000),
    basis TEXT NULL CHECK (basis IS NULL OR length(basis) <= 2000),
    updated_at TEXT NOT NULL,
    UNIQUE (session_id, point_id),
    CHECK (awarded_score IS NULL OR (awarded_score >= 0 AND awarded_score <= max_score))
);
CREATE INDEX idx_grading_points_session ON grading_points (session_id, order_index);

CREATE TABLE selection_sheets (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'assembled', 'archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_selection_sheets_user ON selection_sheets (user_id, status);

CREATE TABLE selection_sheet_items (
    sheet_id TEXT NOT NULL REFERENCES selection_sheets (id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES questions (id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL CHECK (order_index >= 1),
    added_at TEXT NOT NULL,
    PRIMARY KEY (sheet_id, question_id)
);
CREATE INDEX idx_selection_sheet_items_order
    ON selection_sheet_items (sheet_id, order_index);

CREATE TABLE new_question_types (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    chapter TEXT NULL CHECK (chapter IS NULL OR length(chapter) <= 100),
    category TEXT NULL CHECK (category IS NULL OR length(category) <= 100),
    source_question_ids TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(source_question_ids) AND json_type(source_question_ids) = 'array'
    ),
    new_where TEXT NOT NULL CHECK (length(new_where) BETWEEN 1 AND 5000),
    test_what TEXT NOT NULL CHECK (length(test_what) BETWEEN 1 AND 5000),
    how_to_solve TEXT NOT NULL CHECK (length(how_to_solve) BETWEEN 1 AND 5000),
    related_question_type_ids TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(related_question_type_ids) AND json_type(related_question_type_ids) = 'array'
    ),
    sources TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(sources) AND json_type(sources) = 'array'
    ),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_review', 'approved', 'approved_with_changes', 'rejected', 'archived')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    ai_info TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(ai_info) AND json_type(ai_info) = 'object'
    ),
    created_by TEXT NULL REFERENCES users (id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_new_question_types_status ON new_question_types (status);
CREATE INDEX idx_new_question_types_chapter ON new_question_types (chapter);
