-- 0002_business_core（up）：业务核心 10 张表（出处簿、知识星图、万卷库题型卡、题库、评分细则、把关审计、任务队列、账户、会话）。
-- 约定：ID 为 TEXT 主键；时间为 UTC ISO 8601 文本；枚举用 CHECK；JSON 数组/对象用 TEXT 加 json_valid/json_type 校验；整数 version 为内容版本号，从 1 起。

CREATE TABLE sources (
    id TEXT PRIMARY KEY NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('A', 'B', 'C')),
    source_type TEXT NOT NULL CHECK (
        source_type IN (
            'curriculum_standard',
            'textbook',
            'study_guide',
            'gaokao_real',
            'user_upload',
            'web',
            'self_authored',
            'ai_generated'
        )
    ),
    name TEXT NOT NULL,
    version TEXT NULL,
    locator TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(locator) AND json_type(locator) = 'object'),
    url TEXT NULL,
    retrieved_at TEXT NULL,
    entered_by TEXT NOT NULL,
    reviewed_by TEXT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_review', 'approved', 'approved_with_changes', 'rejected', 'archived')
    ),
    verification_records TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(verification_records) AND json_type(verification_records) = 'array'
    ),
    license_note TEXT NULL,
    usage_scope TEXT NOT NULL CHECK (usage_scope IN ('local_only', 'personal', 'global')),
    ai_info TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(ai_info) AND json_type(ai_info) = 'object'),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE knowledge_nodes (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(aliases) AND json_type(aliases) = 'array'),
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
    module TEXT NULL,
    volume TEXT NULL,
    node_type TEXT NOT NULL CHECK (
        node_type IN ('theme', 'chapter', 'knowledge_point', 'method', 'experiment', 'question_type_anchor')
    ),
    parent_id TEXT NULL REFERENCES knowledge_nodes (id),
    curriculum_basis TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(curriculum_basis) AND json_type(curriculum_basis) = 'array'
    ),
    textbook_mapping TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(textbook_mapping) AND json_type(textbook_mapping) = 'array'
    ),
    supplementary_mapping TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(supplementary_mapping) AND json_type(supplementary_mapping) = 'array'
    ),
    key_point INTEGER NOT NULL DEFAULT 0 CHECK (key_point IN (0, 1)),
    difficult_point INTEGER NOT NULL DEFAULT 0 CHECK (difficult_point IN (0, 1)),
    literacy_tags TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(literacy_tags) AND json_type(literacy_tags) = 'array'
    ),
    exam_frequency TEXT NOT NULL CHECK (exam_frequency IN ('high', 'medium', 'low', 'unknown')),
    difficulty INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 5),
    description TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(description) AND json_type(description) = 'object'),
    teaching_path TEXT NOT NULL CHECK (teaching_path IN ('normal', 'skip', 'pending')),
    teaching_path_note TEXT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_review', 'approved', 'approved_with_changes', 'rejected', 'archived')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    sources TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sources) AND json_type(sources) = 'array'),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE knowledge_edges (
    id TEXT PRIMARY KEY NOT NULL,
    from_node_id TEXT NOT NULL REFERENCES knowledge_nodes (id) ON DELETE CASCADE,
    to_node_id TEXT NOT NULL REFERENCES knowledge_nodes (id) ON DELETE CASCADE,
    relation_type TEXT NOT NULL CHECK (
        relation_type IN (
            'contains',
            'prerequisite',
            'successor',
            'easily_confused',
            'cross_chapter_same_origin',
            'method_related'
        )
    ),
    description TEXT NULL,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    sources TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sources) AND json_type(sources) = 'array'),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (from_node_id, to_node_id, relation_type),
    CHECK (from_node_id <> to_node_id)
);

CREATE TABLE question_types (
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
    applicable_forms TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(applicable_forms) AND json_type(applicable_forms) = 'array'
    ),
    knowledge_points TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(knowledge_points) AND json_type(knowledge_points) = 'array'
    ),
    thinking_methods TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(thinking_methods) AND json_type(thinking_methods) = 'array'
    ),
    question_signals TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(question_signals) AND json_type(question_signals) = 'array'
    ),
    similarity_points TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(similarity_points) AND json_type(similarity_points) = 'object'
    ),
    solution_flow TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(solution_flow) AND json_type(solution_flow) = 'array'
    ),
    pitfalls_and_norms TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(pitfalls_and_norms) AND json_type(pitfalls_and_norms) = 'object'
    ),
    difficulty_range TEXT NOT NULL DEFAULT '{}' CHECK (
        json_valid(difficulty_range) AND json_type(difficulty_range) = 'object'
    ),
    exam_frequency TEXT NOT NULL CHECK (exam_frequency IN ('high', 'medium', 'low', 'unknown')),
    typical_question_ids TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(typical_question_ids) AND json_type(typical_question_ids) = 'array'
    ),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_review', 'approved', 'approved_with_changes', 'rejected', 'archived')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    sources TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sources) AND json_type(sources) = 'array'),
    ai_info TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(ai_info) AND json_type(ai_info) = 'object'),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE questions (
    id TEXT PRIMARY KEY NOT NULL,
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
    question_form TEXT NOT NULL CHECK (question_form IN ('choice', 'fill_blank', 'solution', 'experiment')),
    stem TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(stem) AND json_type(stem) = 'object'),
    options TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(options) AND json_type(options) = 'array'),
    answer TEXT NOT NULL,
    analysis TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(analysis) AND json_type(analysis) = 'object'),
    rubric TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(rubric) AND json_type(rubric) = 'object'),
    knowledge_points TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(knowledge_points) AND json_type(knowledge_points) = 'array'
    ),
    question_types TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(question_types) AND json_type(question_types) = 'array'
    ),
    thinking_methods TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(thinking_methods) AND json_type(thinking_methods) = 'array'
    ),
    literacies TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(literacies) AND json_type(literacies) = 'array'
    ),
    difficulty TEXT NOT NULL CHECK (
        difficulty IN ('basic', 'medium', 'gaokao_final', 'qiangji_reference', 'extension')
    ),
    sources TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sources) AND json_type(sources) = 'array'),
    variation TEXT NULL CHECK (
        variation IS NULL OR (json_valid(variation) AND json_type(variation) = 'object')
    ),
    ai_info TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(ai_info) AND json_type(ai_info) = 'object'),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_review', 'approved', 'approved_with_changes', 'rejected', 'archived')
    ),
    ownership TEXT NOT NULL DEFAULT 'local' CHECK (ownership IN ('local', 'personal', 'global')),
    owner_account_id TEXT NULL,
    content_hash TEXT NOT NULL CHECK (
        length(content_hash) = 64 AND content_hash NOT GLOB '*[^0-9a-f]*'
    ),
    original_image_refs TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(original_image_refs) AND json_type(original_image_refs) = 'array'
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE rubrics (
    id TEXT PRIMARY KEY NOT NULL,
    question_id TEXT NULL REFERENCES questions (id) ON DELETE CASCADE,
    scoring_points TEXT NOT NULL CHECK (
        json_valid(scoring_points)
        AND json_type(scoring_points) = 'array'
        AND json_array_length(scoring_points) >= 1
    ),
    total_points REAL NOT NULL CHECK (total_points >= 0),
    basis_sources TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(basis_sources) AND json_type(basis_sources) = 'array'
    ),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_review', 'approved', 'approved_with_changes', 'rejected', 'archived')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    ai_info TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(ai_info) AND json_type(ai_info) = 'object'),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (question_id, version)
);

CREATE TABLE audit_logs (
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

CREATE TABLE jobs (
    id TEXT PRIMARY KEY NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'done', 'failed', 'cancelled')
    ),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    payload_ref TEXT NULL,
    result_ref TEXT NULL,
    error TEXT NULL,
    model TEXT NULL,
    prompt_version TEXT NULL,
    tokens INTEGER NOT NULL DEFAULT 0 CHECK (tokens >= 0),
    idempotency_key TEXT NULL UNIQUE,
    created_at TEXT NOT NULL,
    started_at TEXT NULL,
    finished_at TEXT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE users (
    id TEXT PRIMARY KEY NOT NULL,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
    display_name TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE sessions (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT NULL
);

CREATE INDEX idx_sources_level ON sources (level);
CREATE INDEX idx_sources_status ON sources (status);
CREATE INDEX idx_sources_source_type ON sources (source_type);

CREATE INDEX idx_knowledge_nodes_parent ON knowledge_nodes (parent_id);
CREATE INDEX idx_knowledge_nodes_subject ON knowledge_nodes (subject);
CREATE INDEX idx_knowledge_nodes_teaching_path ON knowledge_nodes (teaching_path);
CREATE INDEX idx_knowledge_nodes_status ON knowledge_nodes (status);

CREATE INDEX idx_knowledge_edges_from ON knowledge_edges (from_node_id);
CREATE INDEX idx_knowledge_edges_to ON knowledge_edges (to_node_id);

CREATE INDEX idx_question_types_status ON question_types (status);
CREATE INDEX idx_question_types_subject ON question_types (subject);

CREATE INDEX idx_questions_content_hash ON questions (content_hash);
CREATE INDEX idx_questions_status ON questions (status);
CREATE INDEX idx_questions_subject ON questions (subject);
CREATE INDEX idx_questions_ownership ON questions (ownership);

CREATE INDEX idx_rubrics_question ON rubrics (question_id);

CREATE INDEX idx_audit_logs_target ON audit_logs (target_type, target_id);
CREATE INDEX idx_audit_logs_created_at ON audit_logs (created_at);

CREATE INDEX idx_jobs_status ON jobs (status);
CREATE INDEX idx_jobs_type ON jobs (type);

CREATE INDEX idx_sessions_user_id ON sessions (user_id);
CREATE INDEX idx_sessions_expires_at ON sessions (expires_at);
