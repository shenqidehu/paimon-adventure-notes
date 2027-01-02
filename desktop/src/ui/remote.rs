//! 桌面端后台连接线程：把 `q1_core::ApiClient` 的阻塞调用放到独立线程，UI 通过 mpsc 收发。
//!
//! - 命令 [`RemoteCommand`] / 事件 [`RemoteEvent`] 均为普通数据；`RemoteCommand` 不实现 `Debug`，
//!   避免密码进入日志；错误文本经 [`short_error`] 截断脱敏（不含令牌/密码）。
//! - 未连接时桌面端继续使用 `demo.rs` 的演示数据；连接成功后以真实数据替换星图、总结卡、笔记、
//!   回响 / 万卷库 / 卷轴工坊列表摘要。
//! - 线程在命令通道关闭（[`RemoteHandle`] 被丢弃）后自然退出；不 join，避免阻塞 UI 线程。
//! - 手机端（`clients/crates/q1-app/src/remote.rs`）与本文件各自独立：只共享 `q1-core` / `q1-ui`，
//!   桌面端不依赖 `q1-app`。

use std::collections::HashMap;
use std::f32::consts::TAU;
use std::sync::mpsc::{self, Receiver, Sender};

use q1_core::{
    AiConfig, AiMessage, ApiClient, ClientError, EchoItemQuery, GradingSessionQuery,
    KnowledgeEdgeQuery, KnowledgeNodeQuery, LoginRequest, NewQuestionTypeQuery, QuestionQuery,
    RegisterRequest, SelectionSheetQuery, User,
};
use q1_ui::starmap::{EdgeKind, NodeKind, StarEdge, StarMap, StarNode};
use serde_json::{Value, json};

/// 后台线程命令。刻意不派生 `Debug`（`Connect` 携带口令）。
pub enum RemoteCommand {
    /// 连接（可选先注册）并拉取首屏数据。
    Connect {
        /// 服务端根地址（如 `http://127.0.0.1:8000`）。
        base_url: String,
        /// 用户名。
        username: String,
        /// 口令（仅在本进程内存中；不写日志、不落盘）。
        password: String,
        /// 为真时先尝试注册再登录。
        register: bool,
    },
    /// 重新拉取全部数据（已连接时有效）。
    Refresh,
    /// 断开（尝试退出登录并清本地令牌）。
    Disconnect,
    /// 创建个人笔记。
    CreateNote {
        /// 关联的知识节点 ID（可空）。
        node_id: Option<String>,
        /// 正文。
        content: String,
    },
    /// 把一道题加入回响。
    #[allow(dead_code)]
    AddEcho {
        /// 题目 ID。
        question_id: String,
        /// 错因/备注（可空）。
        reason: Option<String>,
    },
    /// 让用户自配的 OpenAI 兼容接口回答（独立子线程执行，不阻塞本线程的服务端请求）。
    AskAi {
        /// 仅在内存中的 AI 配置（`Debug` 脱敏；不落盘、不写日志）。
        config: AiConfig,
        /// 对话消息。
        messages: Vec<AiMessage>,
    },
    /// 读取待审对象详情与审计时间线。
    LoadReviewDetail {
        /// 对象类型（source / knowledge_node / question / question_type / rubric / new_question_type）。
        target_type: String,
        /// 对象 ID。
        target_id: String,
    },
    /// 审核决定（仅 admin、禁自审；approve 对应 approved / approved_with_changes / rejected）。
    DecideReview {
        /// 对象类型。
        target_type: String,
        /// 对象 ID。
        target_id: String,
        /// `approved` / `approved_with_changes` / `rejected`。
        decision: String,
        /// 审核意见（可空）。
        comment: String,
    },
    /// 下架已通过对象（仅 admin）。
    ArchiveReview {
        /// 对象类型。
        target_type: String,
        /// 对象 ID。
        target_id: String,
    },
    /// 读取录入批次详情（含页面与条目）。
    LoadBatch {
        /// 批次 ID。
        batch_id: String,
    },
    /// 创建录入批次（只建批次头，不传文件）。
    CreateBatch {
        /// 批次标题。
        title: String,
        /// 学科（如 physics）。
        subject: String,
    },
    /// 提交录入条目审核（建题并置待审）。
    SubmitIngestItem {
        /// 条目 ID。
        item_id: String,
    },
    /// 读取单个批阅会话详情（含采分点）。
    LoadGrading {
        /// 批阅会话 ID。
        session_id: String,
    },
    /// 创建批阅会话（按评分细则初始化采分点；无 rubric 时服务端降级 has_rubric=false）。
    CreateGrading {
        /// 题目 ID。
        question_id: String,
        /// 识别后的作答文本。
        recognized_text: String,
    },
    /// 逐采分点人工定夺。
    JudgePoint {
        /// 批阅会话 ID。
        session_id: String,
        /// 采分点行 ID（`GradingPointOut.id`）。
        point_id: String,
        /// 判定体（status / awarded_score / note 等）。
        body: Value,
    },
    /// 定稿批阅会话。
    FinalizeGrading {
        /// 批阅会话 ID。
        session_id: String,
    },
    /// 写回回响（幂等）。
    WritebackGrading {
        /// 批阅会话 ID。
        session_id: String,
    },
    /// D-06：保存校对（`PATCH /ingest/items/{id}`；只带题干与答案两个顶层字段）。
    UpdateIngestItem {
        /// 所属批次 ID（成功后用它重读批次详情）。
        batch_id: String,
        /// 条目 ID。
        item_id: String,
        /// PATCH 请求体（`stem` 为完整三子字段；`answer`）。
        body: Value,
    },
    /// D-05：上传本地图片为原始字节资产 → 在批次建页 → 同步识别（mock 识别器）。
    UploadAndRecognize {
        /// 目标批次 ID。
        batch_id: String,
        /// 白名单媒体类型（image/jpeg、image/png、image/webp、application/pdf）。
        content_type: String,
        /// 文件字节（由 UI 线程 `std::fs::read` 读入，大小已本地预检）。
        bytes: Vec<u8>,
    },
    // ---------------- P1/P2 电脑页（D-09～D-18） ----------------
    /// D-09：列出出处（`GET /sources?limit=100`）。
    LoadSources,
    /// D-09：出处详情（`GET /sources/{id}`）。
    LoadSourceDetail {
        /// 出处 ID。
        source_id: String,
    },
    /// D-09：追加核验记录（`POST /sources/{id}/verifications`）。
    AddSourceVerification {
        /// 出处 ID。
        source_id: String,
        /// 请求体（method / result / verified_by / note）。
        body: Value,
    },
    /// D-09：更新出处（`PATCH /sources/{id}`）。
    UpdateSource {
        /// 出处 ID。
        source_id: String,
        /// 请求体（只带要改的字段）。
        body: Value,
    },
    /// D-09：删除出处（`DELETE /sources/{id}`）。
    DeleteSource {
        /// 出处 ID。
        source_id: String,
    },
    /// D-10：列出教学路径配置（`GET /teaching-paths?limit=100`）。
    LoadTeachingPaths,
    /// D-10：应用预览（`POST /teaching-paths/{id}/apply-preview`）。
    ApplyPreview {
        /// 配置 ID。
        path_id: String,
    },
    /// D-10：应用（`POST /teaching-paths/{id}/apply`）。
    ApplyTeachingPath {
        /// 配置 ID。
        path_id: String,
    },
    /// D-11：保存节点修改（`PATCH /knowledge-nodes/{id}`）。
    UpdateKnowledgeNode {
        /// 节点 ID。
        node_id: String,
        /// 请求体（name / description 等）。
        body: Value,
    },
    /// D-11：删除节点（`DELETE /knowledge-nodes/{id}`）。
    DeleteKnowledgeNode {
        /// 节点 ID。
        node_id: String,
    },
    /// D-11：添加关系（`POST /knowledge-edges`）。
    CreateKnowledgeEdge {
        /// 请求体（from_node_id / to_node_id / relation_type）。
        body: Value,
    },
    /// D-11：删除关系（`DELETE /knowledge-edges/{id}`）。
    DeleteKnowledgeEdge {
        /// 关系 ID。
        edge_id: String,
    },
    /// D-12：题目详情（`GET /questions/{id}`）。
    LoadQuestionDetail {
        /// 题目 ID。
        question_id: String,
    },
    /// D-12：删除题目（`DELETE /questions/{id}`）。
    DeleteQuestion {
        /// 题目 ID。
        question_id: String,
    },
    /// D-13：列出题型卡（`GET /question-types?limit=100`）。
    LoadQuestionTypes,
    /// D-13：题型卡详情（`GET /question-types/{id}`）。
    LoadQuestionTypeDetail {
        /// 题型卡 ID。
        type_id: String,
    },
    /// D-14：读取当前登录（`GET /auth/me`）。
    WhoAmI,
    /// D-15：列出任务（`GET /jobs?limit=100`）。
    LoadJobs,
    /// D-15：取消任务（`POST /jobs/{id}/cancel`）。
    CancelJob {
        /// 任务 ID。
        job_id: String,
    },
    /// D-15：重试失败任务（`POST /jobs/{id}/retry`）。
    RetryJob {
        /// 任务 ID。
        job_id: String,
    },
    /// D-16：列出备份（`GET /backups?limit=50`）。
    LoadBackups,
    /// D-16：创建备份（`POST /backups`）。
    CreateBackup,
    /// D-16：校验备份（`POST /backups/verify`）。
    VerifyBackup {
        /// 备份 ID。
        backup_id: String,
    },
    /// D-16：恢复到受控恢复目录（`POST /backups/restore`，confirm 固定 RESTORE）。
    RestoreBackup {
        /// 备份 ID。
        backup_id: String,
        /// 目标文件名（None = 服务端默认名）。
        target_name: Option<String>,
    },
    /// D-17：选题单详情（`GET /selection-sheets/{id}`）。
    LoadSheetDetail {
        /// 选题单 ID。
        sheet_id: String,
    },
    /// D-17：列出选题单（`GET /selection-sheets?limit=50`）。
    LoadSheets,
    /// D-17：组卷只读（`POST /selection-sheets/{id}/assemble`）。
    AssembleSheet {
        /// 选题单 ID。
        sheet_id: String,
    },
    /// D-18：创建练习会话（`POST /practice/sessions`，mode=warmup、count=5）。
    ExamCreate,
    /// D-18：提交一题作答（`POST /practice/sessions/{id}/answers`）。
    ExamAnswer {
        /// 练习会话 ID。
        session_id: String,
        /// 题目 ID。
        question_id: String,
        /// 作答值（文本）。
        answer: Value,
    },
    /// D-18：交卷（`POST /practice/sessions/{id}/finish`，echo_wrong=false）。
    ExamFinish {
        /// 练习会话 ID。
        session_id: String,
    },
    // ---------------- 写接口补齐（D-09～D-18） ----------------
    /// D-09：新建出处（`POST /sources`）。
    CreateSource {
        /// 请求体（level / source_type / name / locator / entered_by 等）。
        body: Value,
    },
    /// D-10：新建教学路径配置（`POST /teaching-paths`）。
    CreateTeachingPath {
        /// 请求体（name / subject / stage / description 等）。
        body: Value,
    },
    /// D-10：更新教学路径配置（`PATCH /teaching-paths/{id}`）。
    UpdateTeachingPath {
        /// 配置 ID。
        path_id: String,
        /// 请求体（name / volume_rules / node_overrides 等）。
        body: Value,
    },
    /// D-10：删除教学路径配置（`DELETE /teaching-paths/{id}`）。
    DeleteTeachingPath {
        /// 配置 ID。
        path_id: String,
    },
    /// D-11：新建知识节点（`POST /knowledge-nodes`）。
    CreateKnowledgeNode {
        /// 请求体（name / subject / stage / node_type / parent_id 等）。
        body: Value,
    },
    /// D-12：新建题目（`POST /questions`）。
    CreateQuestion {
        /// 请求体（subject / question_form / stem / answer 等）。
        body: Value,
    },
    /// D-12：更新题目（`PATCH /questions/{id}`）。
    UpdateQuestion {
        /// 题目 ID。
        question_id: String,
        /// 请求体（stem / answer / analysis / difficulty 等）。
        body: Value,
    },
    /// D-13：新建题型卡草稿（`POST /question-types`）。
    CreateQuestionType {
        /// 请求体（name / subject / similarity_points 等）。
        body: Value,
    },
    /// D-13：更新题型卡草稿（`PATCH /question-types/{id}`）。
    UpdateQuestionType {
        /// 题型卡 ID。
        type_id: String,
        /// 请求体（name / thinking_methods 等）。
        body: Value,
    },
    /// D-13 / D-17：向选题单加入题目（`POST /selection-sheets/{id}/items`）。
    AddSheetItem {
        /// 选题单 ID。
        sheet_id: String,
        /// 题目 ID。
        question_id: String,
        /// 插入位置（None = 追加到末尾）。
        order: Option<i64>,
    },
    /// D-17：从选题单移除题目（`DELETE /selection-sheets/{id}/items/{question_id}`）。
    RemoveSheetItem {
        /// 选题单 ID。
        sheet_id: String,
        /// 题目 ID。
        question_id: String,
    },
    /// D-17：A4 预览渲染（`POST /print/preview`，无状态）。
    PrintPreview {
        /// 请求体（template_id / target / payload）。
        body: Value,
    },
    /// D-14：管理员账号列表（`GET /admin/users`）。
    LoadAdminUsers,
    /// D-14：修改账号角色（`PATCH /admin/users/{id}`，仅 admin）。
    UpdateUserRole {
        /// 用户 ID。
        user_id: String,
        /// 目标角色（admin / member）。
        role: String,
    },
    /// D-15：新建任务（`POST /jobs`）。
    CreateJob {
        /// 请求体（type / 可选 idempotency_key / payload_ref）。
        body: Value,
    },
    /// D-18：恢复已保留的练习会话（`GET /practice/sessions/{id}`）。
    ExamResume {
        /// 练习会话 ID。
        session_id: String,
    },
}

/// 后台线程事件（UI 线程消费）。
///
/// `Data(RemoteData)` 携带首屏全部列表，体积明显大于 `Disconnected` 等信号变体；
/// 事件经 mpsc 逐条传递、数量很少，不为此装箱（保持调用方直接解构）。
#[allow(clippy::large_enum_variant)]
pub enum RemoteEvent {
    /// 登录成功。
    Connected {
        /// 当前用户。
        user: User,
    },
    /// 全部数据拉取完成。
    Data(RemoteData),
    /// 笔记列表刷新。
    Notes(Vec<Value>),
    /// 回响汇总与列表刷新。
    Echo {
        /// `GET /echo/summary` 响应。
        summary: Option<Value>,
        /// `GET /echo/items` 的 items。
        items: Vec<Value>,
    },
    /// 操作成功提示（toast）。
    Info(String),
    /// 失败（脱敏、截断）。
    Error(String),
    /// 已断开。
    Disconnected,
    /// D-05 上传 + 建页 + 识别完成：请切到该批次并读取详情。
    IngestUploaded {
        /// 完成上传识别的批次 ID。
        batch_id: String,
    },
    /// AI 回复。
    AiReply {
        /// 助手文本。
        text: String,
        /// 响应里的模型名。
        model: String,
    },
    /// AI 调用失败（脱敏、截断）。
    AiError(String),
    /// 待审对象详情 + 审计（`detail` 为 None 时 `error` 说明原因）。
    ReviewDetail {
        /// 对象类型。
        target_type: String,
        /// 对象 ID。
        target_id: String,
        /// 对象详情（读取失败为 None）。
        detail: Option<Value>,
        /// 最近 20 条审计记录（失败为空）。
        audit: Vec<Value>,
        /// 详情读取失败原因（脱敏）。
        error: Option<String>,
    },
    /// 审核动作成功（提示文案）。
    ReviewDone(String),
    /// 录入批次详情（读取失败为 None）。
    IngestDetail(Option<Value>),
    /// 批阅会话详情（含采分点；失败为 None 并另发 `Error`）。
    Grading(Option<Value>),
    // ---------------- P1/P2 电脑页（D-09～D-18） ----------------
    /// D-09：出处列表。
    Sources(Vec<Value>),
    /// D-09：出处详情 / 写操作后的最新详情（失败为 None + 脱敏错误）。
    SourceDetail {
        /// 出处 ID。
        source_id: String,
        /// 最新 `SourceOut`。
        detail: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-10：教学路径配置列表。
    TeachingPaths(Vec<Value>),
    /// D-10：apply-preview 结果。
    ApplyPreview {
        /// 配置 ID。
        path_id: String,
        /// `ApplyPreviewOut`。
        preview: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-10：apply 结果。
    ApplyDone {
        /// 配置 ID。
        path_id: String,
        /// `ApplyResultOut`。
        result: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-12：题目详情。
    QuestionDetail {
        /// 题目 ID。
        question_id: String,
        /// `QuestionOut`。
        detail: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-13：题型卡列表。
    QuestionTypes(Vec<Value>),
    /// D-13：题型卡详情。
    QuestionTypeDetail {
        /// 题型卡 ID。
        type_id: String,
        /// `QuestionTypeOut`。
        detail: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-15：任务列表。
    Jobs(Vec<Value>),
    /// D-16：备份列表。
    Backups(Vec<Value>),
    /// D-16：备份校验结果。
    BackupVerify {
        /// 备份 ID。
        backup_id: String,
        /// 是否有效（`valid`；损坏时仍 200 + false）。
        valid: bool,
        /// 提示文案（error_code / message）。
        message: String,
    },
    /// D-16：备份操作结果（创建 / 恢复）。
    BackupAction {
        /// 是否成功。
        ok: bool,
        /// 提示文案。
        message: String,
    },
    /// D-17：选题单详情。
    SheetDetail {
        /// 选题单 ID。
        sheet_id: String,
        /// `SelectionSheetDetailOut`。
        detail: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-17：选题单列表。
    Sheets(Vec<Value>),
    /// D-17：组卷结果。
    SheetAssembled {
        /// 选题单 ID。
        sheet_id: String,
        /// `SelectionAssembleOut`。
        result: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-18：练习会话（创建 / 读取 / 失败）。
    ExamSession {
        /// `PracticeSessionDetailOut`。
        detail: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-18：一题作答结果。
    ExamAnswer {
        /// 题目 ID。
        question_id: String,
        /// 自动判分（None = 主观题不自动判分）。
        is_correct: Option<bool>,
    },
    /// D-18：交卷结果。
    ExamFinished {
        /// `PracticeSummaryOut`。
        summary: Option<Value>,
        /// 交卷后的会话详情。
        session: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// 通用动作结果（P1/P2 写操作成功 / 失败提示）。
    Action {
        /// 是否成功。
        ok: bool,
        /// 提示文案（脱敏）。
        message: String,
    },
    /// D-17：A4 预览渲染结果（失败为 None + error）。
    PrintPreview {
        /// `PrintPreviewOut`。
        result: Option<Value>,
        /// 失败原因（脱敏）。
        error: Option<String>,
    },
    /// D-14：管理员账号列表。
    AdminUsers {
        /// `GET /admin/users` 的 items。
        items: Vec<Value>,
        /// 总数（服务端 `total`，缺省取 items 数）。
        total: u32,
        /// 当前账号不是管理员（403 FORBIDDEN）。
        forbidden: bool,
        /// 其他失败原因（脱敏）。
        error: Option<String>,
    },
}

/// 从服务端拉回的真实数据（首屏 + 主要板块列表）。
#[derive(Clone, Debug, Default)]
pub struct RemoteData {
    /// 知识节点（`GET /knowledge-nodes` 的 items，最多 200 条）。
    pub nodes: Vec<Value>,
    /// 知识关系（`GET /knowledge-edges` 的 items，最多 200 条）。
    pub edges: Vec<Value>,
    /// 个人笔记（`GET /notes` 的 items）。
    pub notes: Vec<Value>,
    /// 回响汇总（`GET /echo/summary`）。
    pub echo_summary: Option<Value>,
    /// 回响条目（`GET /echo/items` 的 items）。
    pub echo_items: Vec<Value>,
    /// 新题型（`GET /new-question-types` 的 items）。
    pub new_question_types: Vec<Value>,
    /// 选题单（`GET /selection-sheets` 的 items）。
    pub sheets: Vec<Value>,
    /// 待审对象（`GET /reviews/pending?include_meta=true`，分页拉全量）。
    pub pending_reviews: Vec<Value>,
    /// 待审总数（分页累计；服务端列表无 `total` 字段）。
    pub pending_total: u32,
    /// 待审按对象类型计数（固定 6 类顺序，含 0）。
    pub pending_by_type: Vec<(String, u32)>,
    /// 任务队列（`GET /jobs`，最多保留前 50 条）。
    pub jobs: Vec<Value>,
    /// 任务总数（分页累计）。
    pub jobs_total: u32,
    /// 失败任务数（分页累计，`status == "failed"`）。
    pub jobs_failed: u32,
    /// 本地备份元数据（`GET /backups`，仅 admin；最多 50 条）。
    pub backups: Vec<Value>,
    /// 当前账号无备份权限（非 admin → 403）。
    pub backups_forbidden: bool,
    /// `GET /health` → `{"status","version"}`。
    pub health: Option<Value>,
    /// `GET /capabilities` → `{"instance_role","upstream_publish","features"}`。
    pub capabilities: Option<Value>,
    /// 录入批次（`GET /ingest/batches`，最多 50 条）。
    pub ingest_batches: Vec<Value>,
    /// 首个批次的详情（创建/选中批次后由 `IngestDetail` 事件更新）。
    pub ingest_detail: Option<Value>,
    /// 本人批阅会话（`GET /grading/sessions`，最多 50 条）。
    pub grading_sessions: Vec<Value>,
    /// 题目（`GET /questions?limit=50`，供批阅台选题）。
    pub questions: Vec<Value>,
}

/// 服务端连接状态。
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub enum RemoteStatus {
    /// 未连接（使用演示数据）。
    #[default]
    Offline,
    /// 连接中（已提交 Connect，等待事件）。
    Connecting,
    /// 已连接。
    Connected {
        /// 用户名。
        username: String,
        /// 角色（admin / member）。
        role: String,
    },
    /// 最近一次连接失败（脱敏原因）。
    Error(String),
}

/// 连接状态 + 表单 + 最近一次拉取的数据。
#[derive(Clone)]
pub struct RemoteState {
    /// 当前状态。
    pub status: RemoteStatus,
    /// 最近一次拉取到的数据（未连接时为 None）。
    pub data: Option<RemoteData>,
    /// 设置页输入：服务端根地址。
    pub base_url: String,
    /// 设置页输入：用户名。
    pub username: String,
    /// 设置页输入：口令（仅内存；不写日志、不落盘）。
    pub password: String,
    /// 设置页开关：先注册再登录。
    pub register: bool,
}

impl std::fmt::Debug for RemoteState {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RemoteState")
            .field("status", &self.status)
            .field("data", &self.data)
            .field("base_url", &self.base_url)
            .field("username", &self.username)
            .field("password", &"<redacted>")
            .field("register", &self.register)
            .finish()
    }
}

impl Default for RemoteState {
    fn default() -> Self {
        Self {
            status: RemoteStatus::Offline,
            data: None,
            base_url: "http://127.0.0.1:8000".to_owned(),
            username: String::new(),
            password: String::new(),
            register: false,
        }
    }
}

impl RemoteState {
    /// 是否已连接（只看状态；页面渲染请用 [`RemoteState::is_ready`]）。
    pub fn is_connected(&self) -> bool {
        matches!(self.status, RemoteStatus::Connected { .. })
    }

    /// 是否已连接**且**已拿到首屏数据（页面切到真实数据分支的判据）。
    pub fn is_ready(&self) -> bool {
        self.is_connected() && self.data.is_some()
    }

    /// 是否正在连接。
    pub fn is_connecting(&self) -> bool {
        matches!(self.status, RemoteStatus::Connecting)
    }

    /// 状态行文案。
    pub fn status_text(&self) -> String {
        match &self.status {
            RemoteStatus::Offline => "未连接 · 当前为离线示例数据".to_owned(),
            RemoteStatus::Connecting => "连接中…".to_owned(),
            RemoteStatus::Connected { username, role } => format!("已连接：{username}（{role}）"),
            RemoteStatus::Error(msg) => format!("连接失败：{msg}"),
        }
    }

    /// 已连接时的用户名（未连接为 None）。
    pub fn status_username(&self) -> Option<String> {
        match &self.status {
            RemoteStatus::Connected { username, .. } => Some(username.clone()),
            _ => None,
        }
    }
}

/// 真实知识节点（解析后的最小字段）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteNode {
    /// 节点 ID。
    pub id: String,
    /// 名称（星图标签）。
    pub name: String,
    /// 节点类型（theme/chapter/knowledge_point/method/experiment/question_type_anchor）。
    pub node_type: String,
    /// 审核状态。
    pub status: String,
    /// 内容版本号（服务端 `version`）。
    pub version: u32,
    /// 学科。
    pub subject: String,
    /// 学段。
    pub stage: String,
    /// 教学路径标记（normal/skip/pending）。
    pub teaching_path: String,
    /// 是否重点。
    pub key_point: bool,
    /// 是否难点。
    pub difficult_point: bool,
    /// 概念。
    pub concept: String,
    /// 公式定理。
    pub formula: String,
    /// 适用条件。
    pub applicable_conditions: String,
    /// 常见误区（合并成一段）。
    pub common_mistakes: String,
    /// 备注。
    pub note: String,
}

fn str_at(v: &Value, key: &str) -> String {
    v.get(key)
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .unwrap_or("")
        .to_owned()
}

fn bool_at(v: &Value, key: &str) -> bool {
    v.get(key).and_then(Value::as_bool).unwrap_or(false)
}

/// 解析一个节点 JSON；缺 `id`/`name` 时返回 None。
pub fn parse_node(v: &Value) -> Option<RemoteNode> {
    let id = str_at(v, "id");
    let name = str_at(v, "name");
    if id.is_empty() || name.is_empty() {
        return None;
    }
    let desc = v.get("description");
    let d = |key: &str| desc.map(|x| str_at(x, key)).unwrap_or_default();
    let mistakes = desc
        .and_then(|x| x.get("common_mistakes"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>()
                .join("；")
        })
        .unwrap_or_default();
    Some(RemoteNode {
        id,
        name,
        node_type: str_at(v, "node_type"),
        status: str_at(v, "status"),
        version: v
            .get("version")
            .and_then(Value::as_u64)
            .unwrap_or(1)
            .min(u32::MAX as u64) as u32,
        subject: str_at(v, "subject"),
        stage: str_at(v, "stage"),
        teaching_path: {
            let t = str_at(v, "teaching_path");
            if t.is_empty() { "normal".to_owned() } else { t }
        },
        key_point: bool_at(v, "key_point"),
        difficult_point: bool_at(v, "difficult_point"),
        concept: d("concept"),
        formula: d("formula"),
        applicable_conditions: d("applicable_conditions"),
        common_mistakes: mistakes,
        note: d("note"),
    })
}

/// `{"items": [...]}` 中的数组；缺失或类型不符时返回空。
pub fn items_of(v: &Value) -> Vec<Value> {
    v.get("items")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
}

/// 从 `echo/summary` 读 `to_redo`。
pub fn to_redo(summary: Option<&Value>) -> Option<u32> {
    summary
        .and_then(|s| s.get("to_redo"))
        .and_then(Value::as_u64)
        .map(|n| n.min(u32::MAX as u64) as u32)
}

/// 把真实节点/关系映射为星图（确定性环形布局，归一化 0..1）与节点明细。
pub fn build_star_map(nodes: &[Value], edges: &[Value]) -> (StarMap, Vec<RemoteNode>) {
    let parsed: Vec<RemoteNode> = nodes.iter().filter_map(parse_node).collect();
    let n = parsed.len();
    let mut star_nodes = Vec::with_capacity(n);
    for (i, node) in parsed.iter().enumerate() {
        let angle = if n == 0 {
            0.0
        } else {
            (i as f32 / n as f32) * TAU - std::f32::consts::FRAC_PI_2
        };
        // 两圈错开：偶数在外圈、奇数在内圈，减少重叠。
        let ring = if i % 2 == 0 { 0.40 } else { 0.26 };
        let x = (0.5 + ring * angle.cos() * 0.95).clamp(0.06, 0.94);
        let y = (0.5 + ring * angle.sin() * 0.85).clamp(0.08, 0.92);
        let kind = match node.teaching_path.as_str() {
            "skip" => NodeKind::Skip,
            "pending" => NodeKind::Pending,
            _ if i == 0 => NodeKind::Learning,
            _ if node.difficult_point => NodeKind::Cross,
            _ => NodeKind::Normal,
        };
        let major = node.key_point || node.difficult_point || i == 0;
        star_nodes.push(StarNode {
            x,
            y,
            label: node.name.clone(),
            sub: Some(node.node_type.clone()).filter(|s| !s.is_empty()),
            kind,
            major,
        });
    }
    let index_of: HashMap<&str, usize> = parsed
        .iter()
        .enumerate()
        .map(|(i, node)| (node.id.as_str(), i))
        .collect();
    let mut star_edges = Vec::new();
    for e in edges {
        let from = str_at(e, "from_node_id");
        let to = str_at(e, "to_node_id");
        let (Some(&a), Some(&b)) = (index_of.get(from.as_str()), index_of.get(to.as_str())) else {
            continue;
        };
        if a == b {
            continue;
        }
        let kind = match str_at(e, "relation_type").as_str() {
            "cross_chapter_same_origin" | "method_related" | "easily_confused" => EdgeKind::Cross,
            _ => EdgeKind::Prereq,
        };
        star_edges.push(StarEdge { a, b, kind });
    }
    (
        StarMap {
            nodes: star_nodes,
            edges: star_edges,
        },
        parsed,
    )
}

/// 错误文本截断（≤160 字符），避免把长响应或内部细节带进 UI/toast。
pub fn short_error(text: &str) -> String {
    let cleaned = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let mut out: String = cleaned.chars().take(160).collect();
    if cleaned.chars().count() > 160 {
        out.push('…');
    }
    out
}

fn u32_at(v: &Value, key: &str) -> u32 {
    v.get(key)
        .and_then(Value::as_u64)
        .unwrap_or(0)
        .min(u32::MAX as u64) as u32
}

fn str_list(v: &Value, key: &str, sep: &str) -> String {
    v.get(key)
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|x| x.as_str().map(str::trim))
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>()
                .join(sep)
        })
        .unwrap_or_default()
}

/// 可审核对象类型（与 `ReviewTargetType` 一致，顺序固定）。
pub const REVIEW_TYPES: [&str; 6] = [
    "source",
    "knowledge_node",
    "question",
    "question_type",
    "rubric",
    "new_question_type",
];

/// 对象类型的中文短标签（未知值原样返回）。
pub fn review_type_zh(target_type: &str) -> &str {
    match target_type {
        "source" => "出处",
        "knowledge_node" => "知识节点",
        "question" => "题目",
        "question_type" => "题型卡",
        "rubric" => "评分细则",
        "new_question_type" => "新题型",
        other => other,
    }
}

/// 待审对象的一行（`GET /reviews/pending?include_meta=true` 的 item）。
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct PendingRow {
    /// 对象类型。
    pub target_type: String,
    /// 对象 ID。
    pub target_id: String,
    /// 当前状态。
    pub status: String,
    /// 审核版本号。
    pub version: u32,
    /// 更新时间（ISO 字符串）。
    pub updated_at: String,
    /// 标题摘要（`include_meta=true` 才返回，可空）。
    pub title: String,
    /// 正文摘要（可空）。
    pub summary: String,
}

/// 解析一条待审对象；缺 `target_type`/`target_id` 时返回 None。
pub fn parse_pending(v: &Value) -> Option<PendingRow> {
    let target_type = str_at(v, "target_type");
    let target_id = str_at(v, "target_id");
    if target_type.is_empty() || target_id.is_empty() {
        return None;
    }
    Some(PendingRow {
        target_type,
        target_id,
        status: str_at(v, "status"),
        version: u32_at(v, "version"),
        updated_at: str_at(v, "updated_at"),
        title: str_at(v, "title"),
        summary: str_at(v, "summary"),
    })
}

/// 按对象类型统计待审数量（固定 6 类顺序，缺失为 0）。
pub fn pending_type_counts(items: &[Value]) -> Vec<(String, u32)> {
    let mut counts = vec![0u32; REVIEW_TYPES.len()];
    for v in items {
        let t = str_at(v, "target_type");
        if let Some(i) = REVIEW_TYPES.iter().position(|k| *k == t) {
            counts[i] = counts[i].saturating_add(1);
        }
    }
    REVIEW_TYPES
        .iter()
        .zip(counts)
        .map(|(k, n)| ((*k).to_owned(), n))
        .collect()
}

/// 录入条目的最小视图（字段来自 `ItemOut.payload`）。
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct IngestItemView {
    /// 条目 ID。
    pub id: String,
    /// 条目序号。
    pub item_no: u32,
    /// 条目状态（pending / edited / submitted / discarded）。
    pub status: String,
    /// 版本号。
    pub version: u32,
    /// 题干文本。
    pub stem_text: String,
    /// LaTeX 片段（合并）。
    pub latex: String,
    /// 图引用（合并）。
    pub figure_refs: String,
    /// 选项（合并）。
    pub options: String,
    /// 答案（字符串或数组合并）。
    pub answer: String,
    /// 解析步骤（合并）。
    pub analysis: String,
    /// 评分细则采分点（合并）。
    pub rubric: String,
    /// 知识点（合并）。
    pub knowledge_points: String,
    /// 已建题 ID（提交后回填）。
    pub question_id: String,
}

fn text_of(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.trim().to_owned(),
        Some(Value::Array(arr)) => arr
            .iter()
            .filter_map(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .collect::<Vec<_>>()
            .join("；"),
        _ => String::new(),
    }
}

/// 解析一个录入条目；缺 `id` 时返回 None。
pub fn parse_ingest_item(v: &Value) -> Option<IngestItemView> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let payload = v.get("payload").cloned().unwrap_or(Value::Null);
    let stem = payload.get("stem");
    let options = payload
        .get("options")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|o| {
                    let key = str_at(o, "key");
                    let content = str_at(o, "content");
                    if key.is_empty() {
                        content
                    } else {
                        format!("{key} {content}")
                    }
                })
                .filter(|s| !s.trim().is_empty())
                .collect::<Vec<_>>()
                .join("　")
        })
        .unwrap_or_default();
    let analysis = payload
        .get("analysis")
        .and_then(|a| a.get("steps"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|s| {
                    let idx = u32_at(s, "index");
                    let content = str_at(s, "content");
                    if idx == 0 {
                        content
                    } else {
                        format!("{idx} {content}")
                    }
                })
                .filter(|s| !s.trim().is_empty())
                .collect::<Vec<_>>()
                .join("；")
        })
        .unwrap_or_default();
    let rubric = payload
        .get("rubric")
        .and_then(|r| r.get("scoring_points"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|p| {
                    let points = p.get("points").and_then(Value::as_f64).unwrap_or(0.0);
                    format!("{}（{} 分）", str_at(p, "description"), fmt_num(points))
                })
                .filter(|s| !s.starts_with('（'))
                .collect::<Vec<_>>()
                .join("；")
        })
        .unwrap_or_default();
    Some(IngestItemView {
        id,
        item_no: u32_at(v, "item_no"),
        status: str_at(v, "status"),
        version: u32_at(v, "version"),
        stem_text: stem.map(|s| str_at(s, "text")).unwrap_or_default(),
        latex: stem.map(|s| str_list(s, "latex", "；")).unwrap_or_default(),
        figure_refs: stem
            .map(|s| str_list(s, "figure_refs", "、"))
            .unwrap_or_default(),
        options,
        answer: text_of(payload.get("answer")),
        analysis,
        rubric,
        knowledge_points: str_list(&payload, "knowledge_points", "、"),
        question_id: str_at(v, "question_id"),
    })
}

/// 数字的短显示：整数不带小数，其余保留最多两位小数。
pub fn fmt_num(v: f64) -> String {
    if (v - v.round()).abs() < 1e-9 {
        format!("{}", v.round() as i64)
    } else {
        let s = format!("{v:.2}");
        s.trim_end_matches('0').trim_end_matches('.').to_owned()
    }
}

/// 采分点视图。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct GradingPointView {
    /// 采分点 ID（rubric 内的 `point_id`，`POST …/points/{point_id}` 的路径参数）。
    pub id: String,
    /// 采分点行 ID（`GradingPointOut.id`，仅展示 / 排错用）。
    pub row_id: String,
    /// 采分点名称。
    pub name: String,
    /// 满分。
    pub max_score: f64,
    /// 已给分（None = 未定/待定）。
    pub awarded_score: Option<f64>,
    /// 状态（hit / miss / pending）。
    pub status: String,
    /// 备注。
    pub note: String,
}

/// 批阅会话详情视图（`GET /grading/sessions/{id}`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct GradingView {
    /// 会话 ID。
    pub id: String,
    /// 题目 ID。
    pub question_id: String,
    /// 状态（draft / finalized）。
    pub status: String,
    /// 是否有评分细则（false = 降级：不给分）。
    pub has_rubric: bool,
    /// 得分（定稿后）。
    pub score: Option<f64>,
    /// 满分。
    pub full_score: Option<f64>,
    /// 识别文本。
    pub recognized_text: String,
    /// 阅笺短评。
    pub comment: String,
    /// 采分点。
    pub points: Vec<GradingPointView>,
    /// 回写后回响条目 ID。
    pub echo_item_id: String,
}

/// 解析批阅会话详情；缺 `id` 时返回 None。
pub fn parse_grading_detail(v: &Value) -> Option<GradingView> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let points = v
        .get("points")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|p| {
                    // 判定路径参数是 rubric 内的 `point_id`（不是行 ID `id`）；缺失时回退到行 ID。
                    let row_id = str_at(p, "id");
                    let id = {
                        let pid = str_at(p, "point_id");
                        if pid.is_empty() { row_id.clone() } else { pid }
                    };
                    if id.is_empty() {
                        return None;
                    }
                    Some(GradingPointView {
                        id,
                        row_id,
                        name: str_at(p, "name"),
                        max_score: p.get("max_score").and_then(Value::as_f64).unwrap_or(0.0),
                        awarded_score: p.get("awarded_score").and_then(Value::as_f64),
                        status: str_at(p, "status"),
                        note: str_at(p, "note"),
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    Some(GradingView {
        id,
        question_id: str_at(v, "question_id"),
        status: str_at(v, "status"),
        has_rubric: bool_at(v, "has_rubric"),
        score: v.get("score").and_then(Value::as_f64),
        full_score: v.get("full_score").and_then(Value::as_f64),
        recognized_text: str_at(v, "recognized_text"),
        comment: v
            .get("summary")
            .map(|s| str_at(s, "comment"))
            .unwrap_or_default(),
        points,
        echo_item_id: str_at(v, "echo_item_id"),
    })
}

/// 是否为回环 / 局域网本机地址（用于判断是否属于"云端出网"）。
///
/// 仅 `localhost`、`127.*`、`[::1]`、`0.0.0.0`、`10.*`、`192.168.*`、`172.16-31.*` 视为本地；
/// 其它主机名与公网地址一律按云端处理（首次 / 切换时提示出网）。
pub fn is_local_ai_endpoint(base_url: &str) -> bool {
    let lower = base_url.trim().to_ascii_lowercase();
    let rest = lower
        .strip_prefix("http://")
        .or_else(|| lower.strip_prefix("https://"))
        .unwrap_or(&lower);
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    let host_port = authority.rsplit('@').next().unwrap_or(authority);
    let host = if let Some(stripped) = host_port.strip_prefix('[') {
        stripped.split(']').next().unwrap_or(stripped)
    } else {
        host_port.split(':').next().unwrap_or(host_port)
    };
    if host == "localhost" || host == "::1" || host == "0.0.0.0" {
        return true;
    }
    let octets: Vec<u8> = host
        .split('.')
        .filter_map(|p| p.parse::<u8>().ok())
        .collect();
    if host.split('.').count() == 4 && octets.len() == 4 {
        return match octets[0] {
            127 | 10 => true,
            192 => octets[1] == 168,
            172 => (16..=31).contains(&octets[1]),
            _ => false,
        };
    }
    false
}

/// 从接口地址取 host:port（用于 UI 短标签；解析失败返回原串截断）。
pub fn endpoint_host(base_url: &str) -> String {
    let lower = base_url.trim().to_ascii_lowercase();
    let rest = lower
        .strip_prefix("http://")
        .or_else(|| lower.strip_prefix("https://"))
        .unwrap_or(&lower);
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    let host_port = authority.rsplit('@').next().unwrap_or(authority);
    clip_chars(host_port, 40)
}

/// 节点审核状态的中文短标签（未知值原样返回）。
pub fn status_zh(status: &str) -> &str {
    match status {
        "approved" => "已通过",
        "approved_with_changes" => "修改后通过",
        "pending_review" => "待审",
        "rejected" => "驳回",
        "archived" => "归档",
        "draft" => "草稿",
        other => other,
    }
}

/// 教学路径标记的中文短标签（normal → 在学）。
pub fn path_zh(path: &str) -> &'static str {
    match path {
        "skip" => "跳过",
        "pending" => "待补",
        _ => "在学",
    }
}

/// 个人笔记状态的中文短标签（未知值原样返回）。
pub fn note_status_zh(status: &str) -> &str {
    match status {
        "confirmed" => "已确认",
        "draft" => "草稿",
        other => other,
    }
}

/// 学科显示名（未知值原样返回）。
pub fn subject_zh(subject: &str) -> String {
    match subject {
        "physics" => "物理".to_owned(),
        "math" | "mathematics" => "数学".to_owned(),
        "" => "—".to_owned(),
        other => other.to_owned(),
    }
}

/// 学段显示名（未知值原样返回）。
pub fn stage_zh(stage: &str) -> String {
    match stage {
        "senior" => "高中".to_owned(),
        "junior" => "初中".to_owned(),
        "" => "—".to_owned(),
        other => other.to_owned(),
    }
}

/// 节点类型显示名（未知值原样返回）。
pub fn node_type_zh(node_type: &str) -> String {
    match node_type {
        "theme" => "主题".to_owned(),
        "chapter" => "章节".to_owned(),
        "knowledge_point" => "知识点".to_owned(),
        "method" => "方法".to_owned(),
        "experiment" => "实验".to_owned(),
        "question_type_anchor" => "题型挂载点".to_owned(),
        "" => "知识节点".to_owned(),
        other => other.to_owned(),
    }
}

/// 按字符数截断（超出时加 `…`），用于固定高度卡片里的长正文。
pub fn clip_chars(s: &str, max: usize) -> String {
    let n = s.chars().count();
    if n <= max {
        return s.to_owned();
    }
    let mut out: String = s.chars().take(max).collect();
    out.push('…');
    out
}

/// 个人笔记的最小视图（`title` 缺省「个人笔记」、`status` 缺省 `draft`）。
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct RemoteNote {
    /// 标题（服务端可为空）。
    pub title: String,
    /// 正文。
    pub content: String,
    /// 更新时间（服务端 ISO 字符串，可能为空）。
    pub updated_at: String,
    /// 状态（draft / confirmed）。
    pub status: String,
    /// 关联节点 ID（可空）。
    pub node_id: String,
}

/// 解析一条笔记 JSON；`content` 缺失时返回空串（仍保留标题与状态）。
pub fn parse_note(v: &Value) -> RemoteNote {
    let title = str_at(v, "title");
    RemoteNote {
        title: if title.is_empty() {
            "个人笔记".to_owned()
        } else {
            title
        },
        content: str_at(v, "content"),
        updated_at: str_at(v, "updated_at"),
        status: {
            let s = str_at(v, "status");
            if s.is_empty() { "draft".to_owned() } else { s }
        },
        node_id: str_at(v, "node_id"),
    }
}

/// UTC ISO 时间截短成 `YYYY-MM-DD HH:MM`（长度不足或非预期格式时原样返回）。
pub fn short_time(ts: &str) -> String {
    let s = ts.trim();
    if s.len() >= 16 && s.is_ascii() {
        format!("{} {}", &s[..10], &s[11..16])
    } else {
        s.to_owned()
    }
}

/// 关联星点分组名（固定三组，顺序稳定）。
pub const RELATION_GROUPS: [&str; 3] = ["前置 / 后继", "跨章 / 方法", "易混"];

/// 由真实边生成当前节点的关联星点：`(组名, 节点名列表)`，只返回非空组。
///
/// - `prerequisite` / `successor` / `contains` → 前置 / 后继
/// - `cross_chapter_same_origin` / `method_related` → 跨章 / 方法
/// - `easily_confused` → 易混
///
/// 边上另一端不在已加载节点里时跳过；同一组内按节点名去重。
pub fn relation_groups(
    node_id: &str,
    edges: &[Value],
    nodes: &[RemoteNode],
) -> Vec<(String, Vec<String>)> {
    let mut groups: [Vec<String>; 3] = [Vec::new(), Vec::new(), Vec::new()];
    if node_id.is_empty() {
        return Vec::new();
    }
    for e in edges {
        let from = str_at(e, "from_node_id");
        let to = str_at(e, "to_node_id");
        if from != node_id && to != node_id {
            continue;
        }
        let other = if from == node_id { &to } else { &from };
        if other == node_id {
            continue;
        }
        let Some(name) = nodes
            .iter()
            .find(|n| n.id == *other)
            .map(|n| n.name.clone())
        else {
            continue;
        };
        let gi = match str_at(e, "relation_type").as_str() {
            "easily_confused" => 2,
            "cross_chapter_same_origin" | "method_related" => 1,
            _ => 0,
        };
        if !groups[gi].iter().any(|x| x == &name) {
            groups[gi].push(name);
        }
    }
    groups
        .into_iter()
        .enumerate()
        .filter(|(_, names)| !names.is_empty())
        .map(|(i, names)| (RELATION_GROUPS[i].to_owned(), names))
        .collect()
}

/// 某节点关联的个人笔记数量。
pub fn note_count_of(notes: &[Value], node_id: &str) -> usize {
    notes
        .iter()
        .filter(|n| n.get("node_id").and_then(Value::as_str) == Some(node_id))
        .count()
}

fn short_client_error(err: &q1_core::ClientError) -> String {
    short_error(&err.to_string())
}

/// 最小 HTTP/1.1 `DELETE`（仅 `http://` 端点）。
///
/// 背景：`q1_core::ApiClient` 的通用泛型只有 GET / POST / PATCH（`delete_no_content` 为私有，
/// 而 `clients/` 不在桌面端任务写范围内）。桌面端删除出处 / 节点 / 关系 / 题目时用这份最小实现：
/// 带 Bearer 发 `DELETE /api/v1{path}`，读回状态行与错误码；失败文案只含状态码 + `error.code`
/// （不回显响应原文、不含令牌）。
fn http_delete(base_url: &str, token: Option<&str>, path: &str) -> Result<(), String> {
    use std::io::{Read as _, Write as _};
    let base = base_url.trim().trim_end_matches('/');
    let Some(rest) = base.strip_prefix("http://") else {
        return Err("删除仅支持本机 http 服务端（当前地址不是 http://）".to_owned());
    };
    let host_port = rest.split('/').next().unwrap_or(rest);
    if host_port.is_empty() {
        return Err("服务端地址缺少主机名".to_owned());
    }
    let addr = if host_port.contains(':') {
        host_port.to_owned()
    } else {
        format!("{host_port}:80")
    };
    let mut stream = std::net::TcpStream::connect(addr.as_str())
        .map_err(|e| format!("删除请求连接失败：{}", e.kind()))?;
    let timeout = Some(std::time::Duration::from_secs(15));
    let _ = stream.set_read_timeout(timeout);
    let _ = stream.set_write_timeout(timeout);
    let mut req = format!(
        "DELETE /api/v1{path} HTTP/1.1\r\nHost: {host_port}\r\nAccept: application/json\r\nConnection: close\r\nContent-Length: 0\r\n"
    );
    if let Some(t) = token.filter(|t| !t.is_empty()) {
        req.push_str(&format!("Authorization: Bearer {t}\r\n"));
    }
    req.push_str("\r\n");
    stream
        .write_all(req.as_bytes())
        .map_err(|e| format!("删除请求发送失败：{}", e.kind()))?;
    let mut buf = Vec::new();
    stream
        .read_to_end(&mut buf)
        .map_err(|e| format!("删除请求读取失败：{}", e.kind()))?;
    let text = String::from_utf8_lossy(&buf);
    let status: u16 = text
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);
    if (200..300).contains(&status) {
        return Ok(());
    }
    let body = text.split("\r\n\r\n").nth(1).unwrap_or("");
    if let Ok(v) = serde_json::from_str::<Value>(body.trim()) {
        let code = v
            .pointer("/error/code")
            .and_then(Value::as_str)
            .unwrap_or("");
        if !code.is_empty() {
            return Err(format!("服务端错误 HTTP {status} [{code}]"));
        }
    }
    Err(format!("删除请求失败 HTTP {status}"))
}

/// 用当前会话令牌对 `path`（相对 `/api/v1`）发 DELETE。
fn delete_with_client(client: &ApiClient, path: &str) -> Result<(), String> {
    let token = client.token().map(|t| t.expose_secret().to_owned());
    http_delete(client.config().base_url(), token.as_deref(), path)
}

/// AI 调用失败文案：只显示状态码 / 错误码与脱敏后的分类说明，**不回显服务端错误原文**
///（部分 OpenAI 兼容网关会在 401 消息里回显部分密钥）。
fn ai_error_text(err: &ClientError) -> String {
    match err {
        ClientError::Api(body) => format!("AI 接口返回 HTTP {} [{}]", body.status, body.code),
        ClientError::Timeout { message } => format!("AI 请求超时：{message}"),
        ClientError::Network { message } => format!("AI 网络错误：{message}"),
        other => short_error(&other.to_string()),
    }
}

/// 沿 `next_cursor` 拉全列表（每页 200，最多 `max_pages` 页），返回（全部 items, 服务端 `total`, 是否完整）。
///
/// 服务端列表带 `total` 时以它为准（不受分页 / 展示上限影响）；旧响应没有 `total` 时为 None，
/// 调用方回退到已拉取的 items 数。
fn fetch_all_items(
    client: &ApiClient,
    path: &str,
    base_query: Value,
    max_pages: usize,
) -> (Vec<Value>, Option<u32>, bool) {
    let mut out = Vec::new();
    let mut total: Option<u32> = None;
    let mut query = if base_query.is_object() {
        base_query
    } else {
        json!({})
    };
    query["limit"] = json!(200);
    let mut cursor: Option<String> = None;
    for _ in 0..max_pages.max(1) {
        match &cursor {
            Some(c) => query["cursor"] = json!(c),
            None => {
                if let Some(obj) = query.as_object_mut() {
                    obj.remove("cursor");
                }
            }
        }
        match client.get_raw::<Value, _>(path, Some(&query)) {
            Ok(v) => {
                out.extend(items_of(&v));
                if let Some(t) = v.get("total").and_then(Value::as_u64) {
                    total = Some(t.min(u32::MAX as u64) as u32);
                }
                cursor = v
                    .get("next_cursor")
                    .and_then(Value::as_str)
                    .map(str::to_owned);
                if cursor.is_none() {
                    break;
                }
            }
            Err(_) => return (out, total, false),
        }
    }
    (out, total, true)
}

fn safe_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 200
        && id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
}

/// 把多步操作里的失败归到具体步骤（脱敏、截断）。
fn step_error(step: &str, err: &ClientError) -> String {
    format!("{step}失败：{}", short_error(&err.to_string()))
}

/// 由文件路径 / 字节魔数推断上传媒体类型；不在服务端白名单时返回 None。
///
/// 先看扩展名（jpeg/jpg/png/webp/pdf），扩展名不认识时再看魔数（PNG / JPEG / PDF / WebP）。
pub fn guess_image_media_type(path: &str, bytes: &[u8]) -> Option<&'static str> {
    let ext = std::path::Path::new(path)
        .extension()
        .and_then(|e| e.to_str())
        .map(|s| s.to_ascii_lowercase());
    match ext.as_deref() {
        Some("png") => return Some("image/png"),
        Some("jpg") | Some("jpeg") => return Some("image/jpeg"),
        Some("webp") => return Some("image/webp"),
        Some("pdf") => return Some("application/pdf"),
        _ => {}
    }
    if bytes.starts_with(b"\x89PNG\r\n\x1a\n") {
        return Some("image/png");
    }
    if bytes.starts_with(&[0xFF, 0xD8, 0xFF]) {
        return Some("image/jpeg");
    }
    if bytes.starts_with(b"%PDF-") {
        return Some("application/pdf");
    }
    if bytes.len() >= 12 && &bytes[0..4] == b"RIFF" && &bytes[8..12] == b"WEBP" {
        return Some("image/webp");
    }
    None
}

fn valid_review_target(target_type: &str) -> bool {
    REVIEW_TYPES.contains(&target_type)
}

fn load_review_target(
    client: &ApiClient,
    target_type: &str,
    target_id: &str,
) -> Result<Value, ClientError> {
    if !safe_id(target_id) {
        return Err(ClientError::invalid_request("对象 ID 不合法"));
    }
    let path = match target_type {
        "source" => format!("/sources/{target_id}"),
        "knowledge_node" => format!("/knowledge-nodes/{target_id}"),
        "question" => format!("/questions/{target_id}"),
        "question_type" => format!("/question-types/{target_id}"),
        "rubric" => format!("/rubrics/{target_id}"),
        "new_question_type" => format!("/new-question-types/{target_id}"),
        _ => return Err(ClientError::invalid_request("未知审核对象类型")),
    };
    client.get_raw::<Value, _>(&path, None::<&()>)
}

fn fetch_all(client: &ApiClient) -> RemoteData {
    let mut data = RemoteData::default();
    if let Ok(page) = client.list_knowledge_nodes(&KnowledgeNodeQuery {
        limit: Some(200),
        ..Default::default()
    }) {
        data.nodes = page.items;
    }
    if let Ok(page) = client.list_knowledge_edges(&KnowledgeEdgeQuery {
        limit: Some(200),
        ..Default::default()
    }) {
        data.edges = page.items;
    }
    if let Ok(v) = client.get_raw::<Value, _>("/notes", Some(&json!({"limit": 100}))) {
        data.notes = items_of(&v);
    }
    if let Ok(v) = client.echo_summary() {
        data.echo_summary = Some(v);
    }
    if let Ok(v) = client.echo_list_items(&EchoItemQuery {
        limit: Some(50),
        ..Default::default()
    }) {
        data.echo_items = items_of(&v);
    }
    if let Ok(v) = client.new_question_types_list(&NewQuestionTypeQuery {
        limit: Some(50),
        ..Default::default()
    }) {
        data.new_question_types = items_of(&v);
    }
    if let Ok(v) = client.selection_sheet_list(&SelectionSheetQuery {
        limit: Some(50),
        ..Default::default()
    }) {
        data.sheets = items_of(&v);
    }
    // ---- D-01 / D-07：待审（带标题摘要；分页累计总数，服务端列表无 total 字段）----
    let (pending, pending_total, _complete) = fetch_all_items(
        client,
        "/reviews/pending",
        json!({"include_meta": true}),
        10,
    );
    data.pending_by_type = pending_type_counts(&pending);
    data.pending_total = pending_total.unwrap_or(pending.len().min(u32::MAX as usize) as u32);
    data.pending_reviews = pending;
    // ---- D-01：任务队列（优先用服务端 total；失败数按已拉取条目统计；只保留前 50 条供展示）----
    let (jobs, jobs_total, _complete) = fetch_all_items(client, "/jobs", json!({}), 10);
    data.jobs_total = jobs_total.unwrap_or(jobs.len().min(u32::MAX as usize) as u32);
    data.jobs_failed = jobs
        .iter()
        .filter(|j| str_at(j, "status") == "failed")
        .count()
        .min(u32::MAX as usize) as u32;
    data.jobs = jobs.into_iter().take(50).collect();
    // ---- D-01：备份列表（仅 admin；非 admin 403 → 置灰无权限）----
    match client.get_raw::<Value, _>("/backups", Some(&json!({"limit": 50}))) {
        Ok(v) => data.backups = items_of(&v),
        Err(e) if e.status() == Some(403) || e.code() == Some("FORBIDDEN") => {
            data.backups_forbidden = true;
        }
        Err(_) => {}
    }
    // ---- D-01：健康与能力 ----
    if let Ok(h) = client.health() {
        data.health = Some(json!({"status": h.status, "version": h.version}));
    }
    if let Ok(c) = client.capabilities() {
        data.capabilities = Some(json!({
            "instance_role": c.instance_role,
            "upstream_publish": c.upstream_publish,
            "features": c.features,
        }));
    }
    // ---- D-05 / D-06：录入批次 + 首个批次详情 ----
    if let Ok(v) = client.get_raw::<Value, _>("/ingest/batches", Some(&json!({"limit": 50}))) {
        data.ingest_batches = items_of(&v);
    }
    if let Some(first) = data
        .ingest_batches
        .first()
        .and_then(|b| b.get("id"))
        .and_then(Value::as_str)
        && safe_id(first)
        && let Ok(d) = client.get_raw::<Value, _>(&format!("/ingest/batches/{first}"), None::<&()>)
    {
        data.ingest_detail = Some(d);
    }
    // ---- D-08：题目（选题用）与批阅会话列表 ----
    if let Ok(page) = client.list_questions(&QuestionQuery {
        limit: Some(50),
        ..Default::default()
    }) {
        data.questions = page.items;
    }
    if let Ok(v) = client.grading_list_sessions(&GradingSessionQuery {
        limit: Some(50),
        ..Default::default()
    }) {
        data.grading_sessions = items_of(&v);
    }
    data
}

fn refresh_notes(tx: &Sender<RemoteEvent>, client: &ApiClient) {
    if let Ok(v) = client.get_raw::<Value, _>("/notes", Some(&json!({"limit": 100}))) {
        let _ = tx.send(RemoteEvent::Notes(items_of(&v)));
    }
}

fn refresh_echo(tx: &Sender<RemoteEvent>, client: &ApiClient) {
    let summary = client.echo_summary().ok();
    let items = client
        .echo_list_items(&EchoItemQuery {
            limit: Some(50),
            ..Default::default()
        })
        .map(|v| items_of(&v))
        .unwrap_or_default();
    let _ = tx.send(RemoteEvent::Echo { summary, items });
}

fn do_connect(
    tx: &Sender<RemoteEvent>,
    base_url: &str,
    username: &str,
    password: &str,
    register: bool,
) -> Option<ApiClient> {
    let mut client = match ApiClient::with_base_url(base_url) {
        Ok(c) => c,
        Err(e) => {
            let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
            return None;
        }
    };
    if register {
        // 注册失败（如用户名已存在）不致命：继续尝试登录。
        let _ = client.register(&RegisterRequest::new(username, password));
    }
    let session = match client.login(&LoginRequest::new(username, password)) {
        Ok(s) => s,
        Err(e) => {
            let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
            return None;
        }
    };
    let _ = tx.send(RemoteEvent::Connected {
        user: session.user.clone(),
    });
    let data = fetch_all(&client);
    let _ = tx.send(RemoteEvent::Data(data));
    Some(client)
}

fn worker(rx: Receiver<RemoteCommand>, tx: Sender<RemoteEvent>) {
    let mut client: Option<ApiClient> = None;
    while let Ok(cmd) = rx.recv() {
        match cmd {
            RemoteCommand::Connect {
                base_url,
                username,
                password,
                register,
            } => {
                if client.is_some()
                    && let Some(mut old) = client.take()
                {
                    let _ = old.logout();
                }
                client = do_connect(&tx, &base_url, &username, &password, register);
            }
            RemoteCommand::Refresh => {
                if let Some(c) = client.as_ref() {
                    let data = fetch_all(c);
                    let _ = tx.send(RemoteEvent::Data(data));
                } else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                }
            }
            RemoteCommand::Disconnect => {
                if let Some(mut c) = client.take() {
                    let _ = c.logout();
                }
                let _ = tx.send(RemoteEvent::Disconnected);
            }
            RemoteCommand::CreateNote { node_id, content } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                let mut body = json!({ "content": content });
                if let Some(nid) = node_id.filter(|s| !s.is_empty()) {
                    body["node_id"] = json!(nid);
                }
                match c.post_raw::<Value, _>("/notes", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Info("已写入个人笔记".to_owned()));
                        refresh_notes(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::AddEcho {
                question_id,
                reason,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                let body = json!({ "question_id": question_id, "reason": reason });
                match c.post_raw::<Value, _>("/echo/items", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Info("已存入回响".to_owned()));
                        refresh_echo(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::AskAi { config, messages } => {
                // 独立子线程执行网络请求：AI 最长 60 秒超时期间不阻塞服务端请求命令。
                let tx_ai = tx.clone();
                let spawned = std::thread::Builder::new().name("q1-ai".to_owned()).spawn(
                    move || match config.chat(&messages) {
                        Ok(reply) => {
                            let _ = tx_ai.send(RemoteEvent::AiReply {
                                text: reply.content,
                                model: reply.model,
                            });
                        }
                        Err(e) => {
                            let _ = tx_ai.send(RemoteEvent::AiError(ai_error_text(&e)));
                        }
                    },
                );
                if spawned.is_err() {
                    let _ = tx.send(RemoteEvent::AiError("无法启动 AI 请求线程".to_owned()));
                }
            }
            RemoteCommand::LoadReviewDetail {
                target_type,
                target_id,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                let (detail, error) = match load_review_target(c, &target_type, &target_id) {
                    Ok(v) => (Some(v), None),
                    Err(e) => (None, Some(short_client_error(&e))),
                };
                let audit = if valid_review_target(&target_type) && safe_id(&target_id) {
                    c.get_raw::<Value, _>(
                        "/reviews/audit-logs",
                        Some(&json!({
                            "target_type": target_type,
                            "target_id": target_id,
                            "limit": 20,
                        })),
                    )
                    .map(|v| items_of(&v))
                    .unwrap_or_default()
                } else {
                    Vec::new()
                };
                let _ = tx.send(RemoteEvent::ReviewDetail {
                    target_type,
                    target_id,
                    detail,
                    audit,
                    error,
                });
            }
            RemoteCommand::DecideReview {
                target_type,
                target_id,
                decision,
                comment,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !valid_review_target(&target_type)
                    || !safe_id(&target_id)
                    || !matches!(
                        decision.as_str(),
                        "approved" | "approved_with_changes" | "rejected"
                    )
                {
                    let _ = tx.send(RemoteEvent::Error("审核参数不合法".to_owned()));
                    continue;
                }
                let body = if comment.trim().is_empty() {
                    json!({"decision": decision})
                } else {
                    json!({"decision": decision, "comment": comment})
                };
                match c.post_raw::<Value, _>(
                    &format!("/reviews/{target_type}/{target_id}/decide"),
                    &body,
                ) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::ReviewDone(
                            "已提交审核决定 · 已写审计".to_owned(),
                        ));
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::ArchiveReview {
                target_type,
                target_id,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !valid_review_target(&target_type) || !safe_id(&target_id) {
                    let _ = tx.send(RemoteEvent::Error("审核参数不合法".to_owned()));
                    continue;
                }
                match c.post_raw::<Value, _>(
                    &format!("/reviews/{target_type}/{target_id}/archive"),
                    &json!({}),
                ) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::ReviewDone("已下架 · 已写审计".to_owned()));
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadBatch { batch_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&batch_id) {
                    let _ = tx.send(RemoteEvent::Error("批次 ID 不合法".to_owned()));
                    continue;
                }
                match c.get_raw::<Value, _>(&format!("/ingest/batches/{batch_id}"), None::<&()>) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::IngestDetail(Some(v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::CreateBatch { title, subject } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                let title = title.trim().to_owned();
                if title.is_empty() {
                    let _ = tx.send(RemoteEvent::Error("先填写批次标题".to_owned()));
                    continue;
                }
                let body = json!({"title": title, "subject": subject});
                match c.post_raw::<Value, _>("/ingest/batches", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Info("已创建录入批次".to_owned()));
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::SubmitIngestItem { item_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&item_id) {
                    let _ = tx.send(RemoteEvent::Error("条目 ID 不合法".to_owned()));
                    continue;
                }
                match c.post_raw::<Value, _>(&format!("/ingest/items/{item_id}/submit"), &json!({}))
                {
                    Ok(v) => {
                        let qid = str_at(&v, "question_id");
                        let msg = if qid.is_empty() {
                            "已提交条目审核 · 待审".to_owned()
                        } else {
                            format!("已提交条目审核 · 待审题目 {qid}")
                        };
                        let _ = tx.send(RemoteEvent::Info(msg));
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadGrading { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) {
                    let _ = tx.send(RemoteEvent::Error("批阅会话 ID 不合法".to_owned()));
                    continue;
                }
                match c.grading_get_session(&session_id) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Grading(Some(v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Grading(None));
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::CreateGrading {
                question_id,
                recognized_text,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::Error("题目 ID 不合法".to_owned()));
                    continue;
                }
                let mut body = json!({"question_id": question_id});
                if !recognized_text.trim().is_empty() {
                    body["recognized_text"] = json!(recognized_text);
                }
                match c.grading_create_session(&body) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Grading(Some(v)));
                        let _ = tx.send(RemoteEvent::Info("已创建批阅会话".to_owned()));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::JudgePoint {
                session_id,
                point_id,
                body,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) || !safe_id(&point_id) {
                    let _ = tx.send(RemoteEvent::Error("采分点参数不合法".to_owned()));
                    continue;
                }
                match c.grading_judge_point(&session_id, &point_id, &body) {
                    Ok(point) => {
                        let _ = tx.send(RemoteEvent::Info(format!(
                            "已记录采分点判定 · {}",
                            str_at(&point, "status")
                        )));
                        match c.grading_get_session(&session_id) {
                            Ok(v) => {
                                let _ = tx.send(RemoteEvent::Grading(Some(v)));
                            }
                            Err(e) => {
                                let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                            }
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::FinalizeGrading { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) {
                    let _ = tx.send(RemoteEvent::Error("批阅会话 ID 不合法".to_owned()));
                    continue;
                }
                match c.grading_finalize_session(&session_id) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Grading(Some(v)));
                        let _ = tx.send(RemoteEvent::Info("已定稿阅笺".to_owned()));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::WritebackGrading { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) {
                    let _ = tx.send(RemoteEvent::Error("批阅会话 ID 不合法".to_owned()));
                    continue;
                }
                match c.grading_writeback(&session_id, None) {
                    Ok(v) => {
                        let already = v
                            .get("already_written")
                            .and_then(Value::as_bool)
                            .unwrap_or(false);
                        let _ = tx.send(RemoteEvent::Info(if already {
                            "已回写回响 · 此前已回写（幂等）".to_owned()
                        } else {
                            "已回写回响 · 加入第 1 阶「原题」".to_owned()
                        }));
                        refresh_echo(&tx, c);
                        match c.grading_get_session(&session_id) {
                            Ok(d) => {
                                let _ = tx.send(RemoteEvent::Grading(Some(d)));
                            }
                            Err(e) => {
                                let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                            }
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::UpdateIngestItem {
                batch_id,
                item_id,
                body,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&batch_id) || !safe_id(&item_id) {
                    let _ = tx.send(RemoteEvent::Error("条目参数不合法".to_owned()));
                    continue;
                }
                // PATCH /ingest/items/{id}：成功返回新 ItemOut（status=edited、version+1）。
                match c.patch_raw::<Value, _>(&format!("/ingest/items/{item_id}"), &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Info("已保存校对 · edited".to_owned()));
                        match c.get_raw::<Value, _>(
                            &format!("/ingest/batches/{batch_id}"),
                            None::<&()>,
                        ) {
                            Ok(d) => {
                                let _ = tx.send(RemoteEvent::IngestDetail(Some(d)));
                            }
                            Err(e) => {
                                let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                            }
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::UploadAndRecognize {
                batch_id,
                content_type,
                bytes,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&batch_id) {
                    let _ = tx.send(RemoteEvent::Error("批次 ID 不合法".to_owned()));
                    continue;
                }
                if bytes.is_empty() {
                    let _ = tx.send(RemoteEvent::Error(
                        "EMPTY_UPLOAD（422）：文件为空".to_owned(),
                    ));
                    continue;
                }
                if !matches!(
                    content_type.as_str(),
                    "image/jpeg" | "image/png" | "image/webp" | "application/pdf"
                ) {
                    let _ = tx.send(RemoteEvent::Error(
                        "UNSUPPORTED_MEDIA_TYPE（415）：类型不在白名单".to_owned(),
                    ));
                    continue;
                }
                // 第 1 步：raw body 上传资产（POST /assets，201 新建 / 200 同内容复用）。
                let asset = match c.post_raw_bytes::<Value>("/assets", &content_type, &bytes) {
                    Ok(v) => v,
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(step_error("上传资产", &e)));
                        continue;
                    }
                };
                let Some(asset_id) = asset.get("id").and_then(Value::as_str).map(str::to_owned)
                else {
                    let _ = tx.send(RemoteEvent::Error("上传资产响应缺少 asset id".to_owned()));
                    continue;
                };
                // 第 2 步：在批次内建页（页码省略 = max+1）。
                let page = match c.post_raw::<Value, _>(
                    &format!("/ingest/batches/{batch_id}/pages"),
                    &json!({"asset_id": asset_id}),
                ) {
                    Ok(v) => v,
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(step_error("创建页面", &e)));
                        continue;
                    }
                };
                let Some(page_id) = page.get("id").and_then(Value::as_str).map(str::to_owned)
                else {
                    let _ = tx.send(RemoteEvent::Error("创建页面响应缺少 page id".to_owned()));
                    continue;
                };
                // 第 3 步：同步识别（mock 识别器固定返回 1 条占位条目）。
                match c
                    .post_raw::<Value, _>(&format!("/ingest/pages/{page_id}/recognize"), &json!({}))
                {
                    Ok(v) => {
                        let n = items_of(&v).len();
                        let _ = tx.send(RemoteEvent::Info(format!(
                            "已上传资产并识别 {n} 个条目（mock）"
                        )));
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                        let _ = tx.send(RemoteEvent::IngestUploaded { batch_id });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(step_error("识别", &e)));
                    }
                }
            }
            // ---------------- P1/P2 电脑页（D-09～D-18） ----------------
            RemoteCommand::LoadSources => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_raw::<Value, _>("/sources", Some(&json!({"limit": 100}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Sources(items_of(&v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("读取出处失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::LoadSourceDetail { source_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&source_id) {
                    let _ = tx.send(RemoteEvent::SourceDetail {
                        source_id,
                        detail: None,
                        error: Some("出处 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.get_raw::<Value, _>(&format!("/sources/{source_id}"), None::<&()>) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::SourceDetail {
                            source_id,
                            detail: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::SourceDetail {
                            source_id,
                            detail: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::AddSourceVerification { source_id, body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&source_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "出处 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.post_raw::<Value, _>(&format!("/sources/{source_id}/verifications"), &body)
                {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已追加核验记录（只追加 · 不可编辑 / 删除）".to_owned(),
                        });
                        if let Ok(v) =
                            c.get_raw::<Value, _>(&format!("/sources/{source_id}"), None::<&()>)
                        {
                            let _ = tx.send(RemoteEvent::SourceDetail {
                                source_id,
                                detail: Some(v),
                                error: None,
                            });
                        }
                        if let Ok(v) =
                            c.get_raw::<Value, _>("/sources", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Sources(items_of(&v)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("追加核验记录失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::UpdateSource { source_id, body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&source_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "出处 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.patch_raw::<Value, _>(&format!("/sources/{source_id}"), &body) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已保存出处修改".to_owned(),
                        });
                        let _ = tx.send(RemoteEvent::SourceDetail {
                            source_id,
                            detail: Some(v),
                            error: None,
                        });
                        if let Ok(v) =
                            c.get_raw::<Value, _>("/sources", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Sources(items_of(&v)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("保存出处失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::DeleteSource { source_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&source_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "出处 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match delete_with_client(c, &format!("/sources/{source_id}")) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已删除出处条目".to_owned(),
                        });
                        if let Ok(v) =
                            c.get_raw::<Value, _>("/sources", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Sources(items_of(&v)));
                        }
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("删除出处失败：{msg}"),
                        });
                    }
                }
            }
            RemoteCommand::LoadTeachingPaths => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_raw::<Value, _>("/teaching-paths", Some(&json!({"limit": 100}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::TeachingPaths(items_of(&v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("读取教学路径配置失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::ApplyPreview { path_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&path_id) {
                    let _ = tx.send(RemoteEvent::ApplyPreview {
                        path_id,
                        preview: None,
                        error: Some("配置 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.post_raw::<Value, _>(
                    &format!("/teaching-paths/{path_id}/apply-preview"),
                    &json!({}),
                ) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::ApplyPreview {
                            path_id,
                            preview: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::ApplyPreview {
                            path_id,
                            preview: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::ApplyTeachingPath { path_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&path_id) {
                    let _ = tx.send(RemoteEvent::ApplyDone {
                        path_id,
                        result: None,
                        error: Some("配置 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c
                    .post_raw::<Value, _>(&format!("/teaching-paths/{path_id}/apply"), &json!({}))
                {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::ApplyDone {
                            path_id,
                            result: Some(v),
                            error: None,
                        });
                        // 应用会改知识节点的教学路径标记：刷新全量数据（星图 / 知识库管理随之更新）。
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::ApplyDone {
                            path_id,
                            result: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::UpdateKnowledgeNode { node_id, body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&node_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "节点 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.patch_raw::<Value, _>(&format!("/knowledge-nodes/{node_id}"), &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已保存知识节点修改（version+1）".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("保存知识节点失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::DeleteKnowledgeNode { node_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&node_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "节点 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match delete_with_client(c, &format!("/knowledge-nodes/{node_id}")) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已删除节点（相关关系边由外键级联删除）".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("删除节点失败：{msg}"),
                        });
                    }
                }
            }
            RemoteCommand::CreateKnowledgeEdge { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/knowledge-edges", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已添加关系".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("添加关系失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::DeleteKnowledgeEdge { edge_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&edge_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "关系 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match delete_with_client(c, &format!("/knowledge-edges/{edge_id}")) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已删除关系".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("删除关系失败：{msg}"),
                        });
                    }
                }
            }
            RemoteCommand::LoadQuestionDetail { question_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::QuestionDetail {
                        question_id,
                        detail: None,
                        error: Some("题目 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.get_raw::<Value, _>(&format!("/questions/{question_id}"), None::<&()>) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::QuestionDetail {
                            question_id,
                            detail: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::QuestionDetail {
                            question_id,
                            detail: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::DeleteQuestion { question_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "题目 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match delete_with_client(c, &format!("/questions/{question_id}")) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已删除题目".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("删除题目失败：{msg}"),
                        });
                    }
                }
            }
            RemoteCommand::LoadQuestionTypes => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_raw::<Value, _>("/question-types", Some(&json!({"limit": 100}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::QuestionTypes(items_of(&v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("读取题型卡失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::LoadQuestionTypeDetail { type_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&type_id) {
                    let _ = tx.send(RemoteEvent::QuestionTypeDetail {
                        type_id,
                        detail: None,
                        error: Some("题型卡 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.get_raw::<Value, _>(&format!("/question-types/{type_id}"), None::<&()>) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::QuestionTypeDetail {
                            type_id,
                            detail: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::QuestionTypeDetail {
                            type_id,
                            detail: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::WhoAmI => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.me() {
                    Ok(u) => {
                        let _ = tx.send(RemoteEvent::Info(format!(
                            "当前登录：{}（{}）· GET /auth/me",
                            u.username, u.role
                        )));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadJobs => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_raw::<Value, _>("/jobs", Some(&json!({"limit": 100}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Jobs(items_of(&v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("读取任务队列失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::CancelJob { job_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&job_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "任务 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.post_raw::<Value, _>(&format!("/jobs/{job_id}/cancel"), &json!({})) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已取消任务".to_owned(),
                        });
                        if let Ok(v) = c.get_raw::<Value, _>("/jobs", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Jobs(items_of(&v)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("取消任务失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::RetryJob { job_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&job_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "任务 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.post_raw::<Value, _>(&format!("/jobs/{job_id}/retry"), &json!({})) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已重试失败任务（重新入队）".to_owned(),
                        });
                        if let Ok(v) = c.get_raw::<Value, _>("/jobs", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Jobs(items_of(&v)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("重试任务失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::LoadBackups => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_raw::<Value, _>("/backups", Some(&json!({"limit": 50}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Backups(items_of(&v)));
                    }
                    Err(e) if e.status() == Some(403) || e.code() == Some("FORBIDDEN") => {
                        let _ = tx.send(RemoteEvent::Backups(Vec::new()));
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: "备份与恢复仅 admin（403 FORBIDDEN）：当前账号无权限"
                                .to_owned(),
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("读取备份列表失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::CreateBackup => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/backups", &json!({})) {
                    Ok(v) => {
                        let filename = str_at(&v, "filename");
                        let verified = v.get("verified").and_then(Value::as_bool).unwrap_or(false);
                        let _ = tx.send(RemoteEvent::BackupAction {
                            ok: true,
                            message: format!(
                                "已创建备份 {filename}（创建后校验{}）",
                                if verified { "通过" } else { "未通过" }
                            ),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/backups", Some(&json!({"limit": 50})))
                        {
                            let _ = tx.send(RemoteEvent::Backups(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::BackupAction {
                            ok: false,
                            message: format!("创建备份失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::VerifyBackup { backup_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&backup_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "备份 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.post_raw::<Value, _>("/backups/verify", &json!({"id": backup_id})) {
                    Ok(v) => {
                        let (valid, code, _msg) = crate::ui::views::parse_verify(&v);
                        let _ = tx.send(RemoteEvent::BackupVerify {
                            backup_id,
                            valid,
                            message: if valid {
                                "校验通过".to_owned()
                            } else if code.is_empty() {
                                "校验失败（valid=false）".to_owned()
                            } else {
                                format!("校验失败（valid=false · {code}）")
                            },
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("校验备份失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::RestoreBackup {
                backup_id,
                target_name,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&backup_id) {
                    let _ = tx.send(RemoteEvent::BackupAction {
                        ok: false,
                        message: "备份 ID 不合法".to_owned(),
                    });
                    continue;
                }
                let mut body = json!({"id": backup_id, "confirm": "RESTORE"});
                if let Some(name) = target_name.filter(|s| !s.trim().is_empty()) {
                    body["target_name"] = json!(name.trim());
                }
                match c.post_raw::<Value, _>("/backups/restore", &body) {
                    Ok(v) => {
                        let name = str_at(&v, "target_name");
                        let files = v.get("files_count").and_then(Value::as_u64).unwrap_or(0);
                        let _ = tx.send(RemoteEvent::BackupAction {
                            ok: true,
                            message: format!(
                                "已恢复到受控恢复目录：{name}（{files} 个文件）· 运行库未改动"
                            ),
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::BackupAction {
                            ok: false,
                            message: format!("受控恢复失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::LoadSheetDetail { sheet_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&sheet_id) {
                    let _ = tx.send(RemoteEvent::SheetDetail {
                        sheet_id,
                        detail: None,
                        error: Some("选题单 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.get_raw::<Value, _>(&format!("/selection-sheets/{sheet_id}"), None::<&()>) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::SheetDetail {
                            sheet_id,
                            detail: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::SheetDetail {
                            sheet_id,
                            detail: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::LoadSheets => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_raw::<Value, _>("/selection-sheets", Some(&json!({"limit": 50}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Sheets(items_of(&v)));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("读取选题单失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::AssembleSheet { sheet_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&sheet_id) {
                    let _ = tx.send(RemoteEvent::SheetAssembled {
                        sheet_id,
                        result: None,
                        error: Some("选题单 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.selection_sheet_assemble(&sheet_id) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::SheetAssembled {
                            sheet_id,
                            result: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::SheetAssembled {
                            sheet_id,
                            result: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::ExamCreate => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                // 创建热身小练会话（mode=warmup、count=5）→ 再读详情（含题目，不含答案）。
                match c.practice_create_session(&json!({"mode": "warmup", "count": 5})) {
                    Ok(v) => {
                        let sid = str_at(&v, "id");
                        if sid.is_empty() {
                            let _ = tx.send(RemoteEvent::ExamSession {
                                detail: None,
                                error: Some("创建练习会话响应缺少会话 id".to_owned()),
                            });
                            continue;
                        }
                        match c.practice_get_session(&sid) {
                            Ok(d) => {
                                let _ = tx.send(RemoteEvent::ExamSession {
                                    detail: Some(d),
                                    error: None,
                                });
                            }
                            Err(e) => {
                                let _ = tx.send(RemoteEvent::ExamSession {
                                    detail: None,
                                    error: Some(short_client_error(&e)),
                                });
                            }
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::ExamSession {
                            detail: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::ExamAnswer {
                session_id,
                question_id,
                answer,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) || !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "作答参数不合法".to_owned(),
                    });
                    continue;
                }
                match c.practice_submit_answer(
                    &session_id,
                    &json!({"question_id": question_id, "answer": answer}),
                ) {
                    Ok(v) => {
                        let is_correct = v.get("is_correct").and_then(Value::as_bool);
                        let _ = tx.send(RemoteEvent::ExamAnswer {
                            question_id,
                            is_correct,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("提交作答失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::ExamFinish { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) {
                    let _ = tx.send(RemoteEvent::ExamFinished {
                        summary: None,
                        session: None,
                        error: Some("练习会话 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.practice_finish_session(&session_id, Some(&json!({"echo_wrong": false}))) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::ExamFinished {
                            summary: v.get("summary").cloned(),
                            session: v.get("session").cloned(),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::ExamFinished {
                            summary: None,
                            session: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            // ---------------- 写接口补齐（D-09～D-18） ----------------
            RemoteCommand::CreateSource { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/sources", &body) {
                    Ok(v) => {
                        let id = str_at(&v, "id");
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已新建出处（草稿）".to_owned(),
                        });
                        let _ = tx.send(RemoteEvent::SourceDetail {
                            source_id: id,
                            detail: Some(v),
                            error: None,
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/sources", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Sources(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("新建出处失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::CreateTeachingPath { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/teaching-paths", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已新建教学路径配置（草稿）".to_owned(),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/teaching-paths", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::TeachingPaths(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("新建教学路径配置失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::UpdateTeachingPath { path_id, body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&path_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "配置 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.patch_raw::<Value, _>(&format!("/teaching-paths/{path_id}"), &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已保存教学路径配置（version+1）".to_owned(),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/teaching-paths", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::TeachingPaths(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("保存教学路径配置失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::DeleteTeachingPath { path_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&path_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "配置 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match delete_with_client(c, &format!("/teaching-paths/{path_id}")) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已删除教学路径配置".to_owned(),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/teaching-paths", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::TeachingPaths(items_of(&list)));
                        }
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("删除教学路径配置失败：{msg}"),
                        });
                    }
                }
            }
            RemoteCommand::CreateKnowledgeNode { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/knowledge-nodes", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已新建知识节点（草稿）".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("新建知识节点失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::CreateQuestion { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/questions", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已新建题目（草稿）".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("新建题目失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::UpdateQuestion { question_id, body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "题目 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.patch_raw::<Value, _>(&format!("/questions/{question_id}"), &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已保存题目修改".to_owned(),
                        });
                        let data = fetch_all(c);
                        let _ = tx.send(RemoteEvent::Data(data));
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("保存题目失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::CreateQuestionType { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/question-types", &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已新建题型卡（草稿）".to_owned(),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/question-types", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::QuestionTypes(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("新建题型卡失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::UpdateQuestionType { type_id, body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&type_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "题型卡 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match c.patch_raw::<Value, _>(&format!("/question-types/{type_id}"), &body) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已保存题型卡修改（version+1）".to_owned(),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/question-types", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::QuestionTypes(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("保存题型卡失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::AddSheetItem {
                sheet_id,
                question_id,
                order,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&sheet_id) || !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "选题单或题目 ID 不合法".to_owned(),
                    });
                    continue;
                }
                let mut body = json!({"question_id": question_id});
                if let Some(o) = order {
                    body["order"] = json!(o);
                }
                match c.post_raw::<Value, _>(&format!("/selection-sheets/{sheet_id}/items"), &body)
                {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已加入选题单".to_owned(),
                        });
                        let _ = tx.send(RemoteEvent::SheetDetail {
                            sheet_id,
                            detail: Some(v),
                            error: None,
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/selection-sheets", Some(&json!({"limit": 50})))
                        {
                            let _ = tx.send(RemoteEvent::Sheets(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("加入选题单失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::RemoveSheetItem {
                sheet_id,
                question_id,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&sheet_id) || !safe_id(&question_id) {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "选题单或题目 ID 不合法".to_owned(),
                    });
                    continue;
                }
                match delete_with_client(
                    c,
                    &format!("/selection-sheets/{sheet_id}/items/{question_id}"),
                ) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: "已从选题单移除题目（后续条目自动前移）".to_owned(),
                        });
                        if let Ok(v) = c.get_raw::<Value, _>(
                            &format!("/selection-sheets/{sheet_id}"),
                            None::<&()>,
                        ) {
                            let _ = tx.send(RemoteEvent::SheetDetail {
                                sheet_id,
                                detail: Some(v),
                                error: None,
                            });
                        }
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/selection-sheets", Some(&json!({"limit": 50})))
                        {
                            let _ = tx.send(RemoteEvent::Sheets(items_of(&list)));
                        }
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("移除选题单条目失败：{msg}"),
                        });
                    }
                }
            }
            RemoteCommand::PrintPreview { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/print/preview", &body) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::PrintPreview {
                            result: Some(v),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PrintPreview {
                            result: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::LoadAdminUsers => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                send_admin_users(&tx, c);
            }
            RemoteCommand::UpdateUserRole { user_id, role } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&user_id) || !matches!(role.as_str(), "admin" | "member") {
                    let _ = tx.send(RemoteEvent::Action {
                        ok: false,
                        message: "账号或角色参数不合法".to_owned(),
                    });
                    continue;
                }
                match c.patch_raw::<Value, _>(
                    &format!("/admin/users/{user_id}"),
                    &json!({"role": role}),
                ) {
                    Ok(u) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: format!(
                                "已调整账号角色：{} → {}",
                                str_at(&u, "username"),
                                str_at(&u, "role")
                            ),
                        });
                        send_admin_users(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("调整账号角色失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::CreateJob { body } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.post_raw::<Value, _>("/jobs", &body) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: true,
                            message: format!(
                                "已创建任务 {}（{}）· 状态 {}",
                                str_at(&v, "id"),
                                str_at(&v, "type"),
                                str_at(&v, "status")
                            ),
                        });
                        if let Ok(list) =
                            c.get_raw::<Value, _>("/jobs", Some(&json!({"limit": 100})))
                        {
                            let _ = tx.send(RemoteEvent::Jobs(items_of(&list)));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Action {
                            ok: false,
                            message: format!("创建任务失败：{}", short_client_error(&e)),
                        });
                    }
                }
            }
            RemoteCommand::ExamResume { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_id(&session_id) {
                    let _ = tx.send(RemoteEvent::ExamSession {
                        detail: None,
                        error: Some("练习会话 ID 不合法".to_owned()),
                    });
                    continue;
                }
                match c.practice_get_session(&session_id) {
                    Ok(d) => {
                        let _ = tx.send(RemoteEvent::ExamSession {
                            detail: Some(d),
                            error: None,
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::ExamSession {
                            detail: None,
                            error: Some(short_client_error(&e)),
                        });
                    }
                }
            }
        }
    }
}

/// 拉取管理员账号列表并发送 `AdminUsers`（403 单独标为无权限）。
fn send_admin_users(tx: &Sender<RemoteEvent>, client: &ApiClient) {
    match client.get_raw::<Value, _>("/admin/users", Some(&json!({"limit": 100}))) {
        Ok(v) => {
            let items = items_of(&v);
            let total = v
                .get("total")
                .and_then(Value::as_u64)
                .map(|n| n.min(u32::MAX as u64) as u32)
                .unwrap_or(items.len().min(u32::MAX as usize) as u32);
            let _ = tx.send(RemoteEvent::AdminUsers {
                items,
                total,
                forbidden: false,
                error: None,
            });
        }
        Err(e) if e.status() == Some(403) || e.code() == Some("FORBIDDEN") => {
            let _ = tx.send(RemoteEvent::AdminUsers {
                items: Vec::new(),
                total: 0,
                forbidden: true,
                error: None,
            });
        }
        Err(e) => {
            let _ = tx.send(RemoteEvent::AdminUsers {
                items: Vec::new(),
                total: 0,
                forbidden: false,
                error: Some(short_client_error(&e)),
            });
        }
    }
}

/// 后台线程句柄：发送命令 + 轮询事件；被丢弃后命令通道关闭，线程自然退出。
pub struct RemoteHandle {
    tx: Sender<RemoteCommand>,
    rx: Receiver<RemoteEvent>,
}

impl RemoteHandle {
    /// 启动后台线程。
    pub fn spawn() -> Option<Self> {
        let (tx_cmd, rx_cmd) = mpsc::channel::<RemoteCommand>();
        let (tx_evt, rx_evt) = mpsc::channel::<RemoteEvent>();
        std::thread::Builder::new()
            .name("q1-remote".to_owned())
            .spawn(move || worker(rx_cmd, tx_evt))
            .ok()?;
        Some(Self {
            tx: tx_cmd,
            rx: rx_evt,
        })
    }

    /// 发送命令；线程已退出时返回 false。
    pub fn send(&self, cmd: RemoteCommand) -> bool {
        self.tx.send(cmd).is_ok()
    }

    /// 取走当前已到达的全部事件（非阻塞）。
    pub fn poll(&self) -> Vec<RemoteEvent> {
        let mut out = Vec::new();
        while let Ok(event) = self.rx.try_recv() {
            out.push(event);
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn node(id: &str, name: &str, path: &str) -> Value {
        json!({
            "id": id,
            "name": name,
            "node_type": "knowledge_point",
            "status": "approved",
            "subject": "physics",
            "stage": "senior",
            "teaching_path": path,
            "key_point": true,
            "difficult_point": false,
            "description": {
                "concept": "概念正文",
                "formula": "F = ma",
                "applicable_conditions": "条件",
                "common_mistakes": ["误区一", "误区二"],
                "note": "备注"
            }
        })
    }

    #[test]
    fn parse_node_reads_description_and_flags() {
        let n = parse_node(&node("kn_1", "动量守恒", "normal")).expect("node");
        assert_eq!(n.id, "kn_1");
        assert_eq!(n.name, "动量守恒");
        assert_eq!(n.concept, "概念正文");
        assert_eq!(n.formula, "F = ma");
        assert_eq!(n.common_mistakes, "误区一；误区二");
        assert!(n.key_point);
        assert!(!n.difficult_point);
        assert_eq!(n.teaching_path, "normal");
        assert!(parse_node(&json!({"id": "x"})).is_none());
    }

    #[test]
    fn build_star_map_maps_nodes_and_edges() {
        let nodes = vec![
            node("kn_a", "动量守恒", "normal"),
            node("kn_b", "机械能守恒", "skip"),
            node("kn_c", "简谐运动", "pending"),
        ];
        let edges = vec![
            json!({"from_node_id": "kn_a", "to_node_id": "kn_b", "relation_type": "prerequisite"}),
            json!({"from_node_id": "kn_a", "to_node_id": "kn_c", "relation_type": "method_related"}),
            json!({"from_node_id": "kn_a", "to_node_id": "kn_missing", "relation_type": "prerequisite"}),
        ];
        let (map, parsed) = build_star_map(&nodes, &edges);
        assert_eq!(parsed.len(), 3);
        assert_eq!(map.nodes.len(), 3);
        assert_eq!(map.nodes[0].label, "动量守恒");
        assert_eq!(map.nodes[1].kind, NodeKind::Skip);
        assert_eq!(map.nodes[2].kind, NodeKind::Pending);
        assert_eq!(map.edges.len(), 2);
        assert!(map.edges.iter().any(|e| e.kind == EdgeKind::Cross));
        assert!(
            map.nodes
                .iter()
                .all(|n| (0.0..=1.0).contains(&n.x) && (0.0..=1.0).contains(&n.y))
        );
    }

    #[test]
    fn empty_nodes_yield_empty_star_map() {
        let (map, parsed) = build_star_map(&[], &[]);
        assert!(map.nodes.is_empty());
        assert!(map.edges.is_empty());
        assert!(parsed.is_empty());
    }

    #[test]
    fn items_and_to_redo_are_tolerant() {
        assert_eq!(items_of(&json!({"items": [{"a": 1}]})).len(), 1);
        assert!(items_of(&json!("nope")).is_empty());
        assert_eq!(to_redo(Some(&json!({"to_redo": 3}))), Some(3));
        assert_eq!(to_redo(Some(&json!({}))), None);
        assert_eq!(to_redo(None), None);
    }

    #[test]
    fn short_error_truncates_and_flattens() {
        let long = "x".repeat(300);
        let out = short_error(&format!("line1\nline2  {long}"));
        assert!(out.chars().count() <= 161);
        assert!(!out.contains('\n'));
        assert!(out.ends_with('…'));
    }

    #[test]
    fn zh_labels_fall_back_to_raw_values() {
        assert_eq!(status_zh("approved"), "已通过");
        assert_eq!(status_zh("pending_review"), "待审");
        assert_eq!(status_zh("weird"), "weird");
        assert_eq!(path_zh("normal"), "在学");
        assert_eq!(path_zh("skip"), "跳过");
        assert_eq!(path_zh("pending"), "待补");
        assert_eq!(note_status_zh("confirmed"), "已确认");
        assert_eq!(note_status_zh("draft"), "草稿");
        assert_eq!(subject_zh("physics"), "物理");
        assert_eq!(subject_zh("math"), "数学");
        assert_eq!(subject_zh(""), "—");
        assert_eq!(subject_zh("art"), "art");
        assert_eq!(stage_zh("senior"), "高中");
        assert_eq!(stage_zh(""), "—");
        assert_eq!(node_type_zh("knowledge_point"), "知识点");
        assert_eq!(node_type_zh(""), "知识节点");
        assert_eq!(node_type_zh("x"), "x");
    }

    #[test]
    fn parse_note_defaults_and_short_time() {
        let n = parse_note(&json!({
            "title": null,
            "content": "先选系统，再判受力。",
            "updated_at": "2027-01-01T04:19:33Z",
            "status": "confirmed",
            "node_id": "kn_1"
        }));
        assert_eq!(n.title, "个人笔记");
        assert_eq!(n.content, "先选系统，再判受力。");
        assert_eq!(n.status, "confirmed");
        assert_eq!(n.node_id, "kn_1");
        assert_eq!(short_time(&n.updated_at), "2027-01-01 04:19");
        let d = parse_note(&json!({"content": "x"}));
        assert_eq!(d.title, "个人笔记");
        assert_eq!(d.status, "draft");
        assert_eq!(d.updated_at, "");
        assert_eq!(short_time("bad"), "bad");
        assert_eq!(short_time(""), "");
        assert_eq!(note_status_zh(&d.status), "草稿");
    }

    #[test]
    fn clip_chars_counts_unicode_scalars() {
        assert_eq!(clip_chars("动量守恒", 4), "动量守恒");
        assert_eq!(clip_chars("动量守恒定律", 4), "动量守恒…");
        assert_eq!(clip_chars("", 3), "");
    }

    #[test]
    fn relation_groups_follow_relation_type() {
        let nodes: Vec<RemoteNode> = [
            node("kn_a", "动量守恒", "normal"),
            node("kn_b", "碰撞", "normal"),
            node("kn_c", "守恒思想", "normal"),
            node("kn_d", "机械能守恒", "normal"),
        ]
        .iter()
        .filter_map(parse_node)
        .collect();
        let edges = vec![
            json!({"from_node_id": "kn_b", "to_node_id": "kn_a", "relation_type": "prerequisite"}),
            json!({"from_node_id": "kn_a", "to_node_id": "kn_c", "relation_type": "method_related"}),
            json!({"from_node_id": "kn_a", "to_node_id": "kn_d", "relation_type": "easily_confused"}),
            json!({"from_node_id": "kn_a", "to_node_id": "kn_a", "relation_type": "contains"}),
            json!({"from_node_id": "kn_a", "to_node_id": "kn_missing", "relation_type": "successor"}),
            json!({"from_node_id": "kn_b", "to_node_id": "kn_c", "relation_type": "cross_chapter_same_origin"}),
        ];
        let groups = relation_groups("kn_a", &edges, &nodes);
        assert_eq!(groups.len(), 3);
        assert_eq!(groups[0].0, "前置 / 后继");
        assert_eq!(groups[0].1, vec!["碰撞".to_owned()]);
        assert_eq!(groups[1].0, "跨章 / 方法");
        assert_eq!(groups[1].1, vec!["守恒思想".to_owned()]);
        assert_eq!(groups[2].0, "易混");
        assert_eq!(groups[2].1, vec!["机械能守恒".to_owned()]);
        // 只有前置组时只返回一组
        let only = relation_groups("kn_d", &edges, &nodes);
        assert_eq!(only.len(), 1);
        assert_eq!(only[0].1, vec!["动量守恒".to_owned()]);
        assert!(relation_groups("", &edges, &nodes).is_empty());
        // 未加载的节点 id 出现在边上时，从另一端仍能看到它（kn_missing 作为 to）。
        let orphan = relation_groups("kn_missing", &edges, &nodes);
        assert_eq!(orphan.len(), 1);
        assert_eq!(orphan[0].1, vec!["动量守恒".to_owned()]);
        // 完全不在任何边上的节点：空。
        assert!(relation_groups("kn_zzz", &edges, &nodes).is_empty());
    }

    #[test]
    fn note_count_of_filters_by_node() {
        let notes = vec![
            json!({"node_id": "kn_1", "content": "a"}),
            json!({"node_id": "kn_2", "content": "b"}),
            json!({"node_id": "kn_1", "content": "c"}),
            json!({"node_id": null, "content": "d"}),
        ];
        assert_eq!(note_count_of(&notes, "kn_1"), 2);
        assert_eq!(note_count_of(&notes, "kn_2"), 1);
        assert_eq!(note_count_of(&notes, "kn_x"), 0);
    }

    #[test]
    fn parse_pending_reads_meta_and_counts_types() {
        let row = parse_pending(&json!({
            "target_type": "question",
            "target_id": "q_1",
            "status": "pending_review",
            "version": 2,
            "updated_at": "2027-01-01T04:00:00Z",
            "title": "动量守恒 · 碰撞",
            "summary": "题干摘要"
        }))
        .expect("pending row");
        assert_eq!(row.target_type, "question");
        assert_eq!(row.target_id, "q_1");
        assert_eq!(row.version, 2);
        assert_eq!(row.title, "动量守恒 · 碰撞");
        assert_eq!(row.summary, "题干摘要");
        // 旧响应（无摘要字段 / 缺 id）容忍
        let old = parse_pending(&json!({"target_type": "rubric", "target_id": "rub_1"}))
            .expect("old row");
        assert_eq!(old.title, "");
        assert_eq!(old.summary, "");
        assert!(parse_pending(&json!({"target_type": "question"})).is_none());
        let counts = pending_type_counts(&[
            json!({"target_type": "question"}),
            json!({"target_type": "question"}),
            json!({"target_type": "rubric"}),
            json!({"target_type": "new_question_type"}),
            json!({"target_type": "weird"}),
        ]);
        assert_eq!(counts.len(), 6);
        assert_eq!(counts[2], ("question".to_owned(), 2));
        assert_eq!(counts[4], ("rubric".to_owned(), 1));
        assert_eq!(counts[5], ("new_question_type".to_owned(), 1));
        assert_eq!(counts[0], ("source".to_owned(), 0));
        assert_eq!(review_type_zh("question"), "题目");
        assert_eq!(review_type_zh("x"), "x");
    }

    #[test]
    fn parse_ingest_item_reads_payload_fields() {
        let item = parse_ingest_item(&json!({
            "id": "itm_1",
            "item_no": 2,
            "status": "edited",
            "version": 3,
            "question_id": null,
            "payload": {
                "stem": {"text": "题干", "latex": ["F = ma", "v = at"], "figure_refs": ["fig_1"]},
                "options": [{"key": "A", "content": "1 m/s"}, {"key": "B", "content": "2 m/s"}],
                "answer": "B",
                "analysis": {"steps": [
                    {"index": 1, "content": "选系统", "basis": null},
                    {"index": 2, "content": "列守恒式", "basis": null}
                ], "note": null},
                "rubric": {"rubric_id": null, "total_points": 4, "scoring_points": [
                    {"description": "判定合外力", "points": 2, "id": "s1", "award_conditions": "x"}
                ]},
                "knowledge_points": ["动量守恒", "碰撞"]
            }
        }))
        .expect("item");
        assert_eq!(item.id, "itm_1");
        assert_eq!(item.item_no, 2);
        assert_eq!(item.status, "edited");
        assert_eq!(item.version, 3);
        assert_eq!(item.stem_text, "题干");
        assert_eq!(item.latex, "F = ma；v = at");
        assert_eq!(item.figure_refs, "fig_1");
        assert_eq!(item.options, "A 1 m/s　B 2 m/s");
        assert_eq!(item.answer, "B");
        assert_eq!(item.analysis, "1 选系统；2 列守恒式");
        assert_eq!(item.rubric, "判定合外力（2 分）");
        assert_eq!(item.knowledge_points, "动量守恒、碰撞");
        assert_eq!(item.question_id, "");
        assert!(parse_ingest_item(&json!({"item_no": 1})).is_none());
        // 空 payload 容忍为全空串
        let empty = parse_ingest_item(&json!({"id": "itm_2", "payload": {}})).expect("empty");
        assert_eq!(empty.stem_text, "");
        assert_eq!(empty.options, "");
    }

    #[test]
    fn parse_grading_detail_reads_points_and_scores() {
        let g = parse_grading_detail(&json!({
            "id": "gs_1",
            "question_id": "q_1",
            "status": "draft",
            "has_rubric": true,
            "score": null,
            "full_score": 8,
            "recognized_text": "解：v = 2 m/s",
            "summary": {"comment": "步骤完整"},
            "echo_item_id": null,
            "points": [
                {"id": "gp_1", "point_id": "s1", "name": "判定合外力", "max_score": 2, "awarded_score": 2, "status": "hit", "note": null},
                {"id": "gp_2", "point_id": "s2", "name": "列守恒式", "max_score": 2, "awarded_score": null, "status": "pending", "note": "存疑"}
            ]
        }))
        .expect("grading");
        assert_eq!(g.id, "gs_1");
        assert!(g.has_rubric);
        assert_eq!(g.full_score, Some(8.0));
        assert_eq!(g.score, None);
        assert_eq!(g.comment, "步骤完整");
        assert_eq!(g.points.len(), 2);
        assert_eq!(g.points[0].id, "s1", "判定路径参数用 point_id，不是行 id");
        assert_eq!(g.points[0].row_id, "gp_1");
        assert_eq!(g.points[0].awarded_score, Some(2.0));
        assert_eq!(g.points[1].status, "pending");
        assert_eq!(g.points[1].note, "存疑");
        // 无 rubric 降级
        let none = parse_grading_detail(&json!({"id": "gs_2", "has_rubric": false, "points": []}))
            .expect("degraded");
        assert!(!none.has_rubric);
        assert_eq!(none.status, "");
        assert!(none.points.is_empty());
        assert!(parse_grading_detail(&json!({"status": "draft"})).is_none());
        assert_eq!(fmt_num(2.0), "2");
        assert_eq!(fmt_num(2.5), "2.5");
        assert_eq!(fmt_num(1.25), "1.25");
    }

    #[test]
    fn ai_endpoint_locality_and_host_label() {
        for local in [
            "http://127.0.0.1:11434/v1",
            "http://localhost:8080",
            "https://[::1]:8443/v1",
            "http://192.168.1.20:1234/v1",
            "http://10.0.0.5/v1",
            "http://172.16.3.4/v1",
            "http://172.31.0.1/v1",
            "http://0.0.0.0:9000",
        ] {
            assert!(is_local_ai_endpoint(local), "{local}");
        }
        for cloud in [
            "https://api.example.com/v1",
            "https://172.32.0.1/v1",
            "https://8.8.8.8/v1",
            "http://example.org/compatible-mode/v1",
        ] {
            assert!(!is_local_ai_endpoint(cloud), "{cloud}");
        }
        assert_eq!(
            endpoint_host("https://api.example.com/v1/"),
            "api.example.com"
        );
        assert_eq!(
            endpoint_host("http://127.0.0.1:11434/v1"),
            "127.0.0.1:11434"
        );
        assert_eq!(endpoint_host("http://user:pw@host:1/v1"), "host:1");
    }

    #[test]
    fn review_target_ids_are_validated() {
        assert!(valid_review_target("question"));
        assert!(valid_review_target("new_question_type"));
        assert!(!valid_review_target("users"));
        assert!(safe_id("q_abc-123"));
        assert!(!safe_id("q/../x"));
        assert!(!safe_id(""));
        assert!(!safe_id("q?x=1"));
        assert!(!safe_id(&"x".repeat(201)));
    }

    /// 极简单次 HTTP mock：返回（根地址，收到请求的通道）。
    fn mock_http(
        status_line: &'static str,
        body: &'static str,
    ) -> (String, mpsc::Receiver<String>) {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").expect("bind");
        let addr = listener.local_addr().expect("addr");
        let (tx, rx) = mpsc::channel();
        std::thread::spawn(move || {
            let Ok((mut stream, _)) = listener.accept() else {
                return;
            };
            let _ = stream.set_read_timeout(Some(std::time::Duration::from_secs(5)));
            let mut raw = Vec::new();
            let mut buf = [0u8; 4096];
            let mut header_end = None;
            let mut content_len = 0usize;
            loop {
                let n = match stream.read(&mut buf) {
                    Ok(0) | Err(_) => break,
                    Ok(n) => n,
                };
                raw.extend_from_slice(&buf[..n]);
                if header_end.is_none()
                    && let Some(pos) = raw.windows(4).position(|w| w == b"\r\n\r\n")
                {
                    header_end = Some(pos + 4);
                    let head = String::from_utf8_lossy(&raw[..pos]);
                    for line in head.lines() {
                        if let Some(v) = line.to_ascii_lowercase().strip_prefix("content-length:") {
                            content_len = v.trim().parse().unwrap_or(0);
                        }
                    }
                }
                if let Some(end) = header_end
                    && raw.len() >= end + content_len
                {
                    break;
                }
            }
            let _ = tx.send(String::from_utf8_lossy(&raw).to_string());
            let response = format!(
                "HTTP/1.1 {status_line}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            let _ = stream.write_all(response.as_bytes());
            let _ = stream.flush();
        });
        (format!("http://{addr}"), rx)
    }

    fn wait_event(handle: &RemoteHandle, within: std::time::Duration) -> Vec<RemoteEvent> {
        let start = std::time::Instant::now();
        let mut all = Vec::new();
        while start.elapsed() < within {
            all.extend(handle.poll());
            if !all.is_empty() {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(15));
        }
        all
    }

    #[test]
    fn worker_ask_ai_runs_off_thread_and_emits_reply() {
        let (base, rx) = mock_http(
            "200 OK",
            r#"{"model":"mock-model","choices":[{"message":{"role":"assistant","content":"先选系统再判受力。"}}]}"#,
        );
        let handle = RemoteHandle::spawn().expect("spawn");
        let cfg = AiConfig::new(format!("{base}/v1"), "mock-model", "test-key-123").unwrap();
        assert!(handle.send(RemoteCommand::AskAi {
            config: cfg,
            messages: vec![AiMessage::user("这道题怎么入手？")],
        }));
        let events = wait_event(&handle, std::time::Duration::from_secs(8));
        let reply = events.iter().find_map(|e| match e {
            RemoteEvent::AiReply { text, model } => Some((text.clone(), model.clone())),
            _ => None,
        });
        assert_eq!(
            reply,
            Some(("先选系统再判受力。".to_owned(), "mock-model".to_owned()))
        );
        let req = rx
            .recv_timeout(std::time::Duration::from_secs(5))
            .expect("request");
        let head = req.split("\r\n\r\n").next().unwrap().to_ascii_lowercase();
        assert!(head.starts_with("post /v1/chat/completions "), "{head}");
        assert!(
            head.contains("authorization: bearer test-key-123"),
            "{head}"
        );
        let body: Value = serde_json::from_str(req.split("\r\n\r\n").nth(1).unwrap()).unwrap();
        assert_eq!(body["model"], "mock-model");
        assert_eq!(body["messages"][0]["content"], "这道题怎么入手？");
    }

    #[test]
    fn worker_ask_ai_reports_masked_error() {
        let (base, _rx) = mock_http(
            "401 Unauthorized",
            r#"{"error":{"message":"invalid key test-key-123","code":"invalid_api_key"}}"#,
        );
        let handle = RemoteHandle::spawn().expect("spawn");
        let cfg = AiConfig::new(format!("{base}/v1"), "m", "test-key-123").unwrap();
        assert!(handle.send(RemoteCommand::AskAi {
            config: cfg,
            messages: vec![AiMessage::user("hi")],
        }));
        let events = wait_event(&handle, std::time::Duration::from_secs(8));
        let err = events
            .iter()
            .find_map(|e| match e {
                RemoteEvent::AiError(msg) => Some(msg.clone()),
                _ => None,
            })
            .expect("ai error");
        assert!(err.contains("401"), "{err}");
        assert!(err.contains("invalid_api_key"), "{err}");
        assert!(!err.contains("test-key-123"), "不得回显密钥：{err}");
        // 未连接服务端时：待审决定 / 批阅命令给出明确错误，不 panic
        assert!(handle.send(RemoteCommand::DecideReview {
            target_type: "question".to_owned(),
            target_id: "q_1".to_owned(),
            decision: "approved".to_owned(),
            comment: String::new(),
        }));
        let events = wait_event(&handle, std::time::Duration::from_secs(5));
        assert!(events.iter().any(|e| matches!(
            e,
            RemoteEvent::Error(msg) if msg.contains("尚未连接服务端")
        )));
    }

    #[test]
    fn guess_media_type_by_extension_or_magic() {
        assert_eq!(guess_image_media_type("a.PNG", b""), Some("image/png"));
        assert_eq!(guess_image_media_type("a.jpg", b""), Some("image/jpeg"));
        assert_eq!(guess_image_media_type("a.JPEG", b""), Some("image/jpeg"));
        assert_eq!(guess_image_media_type("a.webp", b""), Some("image/webp"));
        assert_eq!(
            guess_image_media_type("a.pdf", b""),
            Some("application/pdf")
        );
        assert_eq!(guess_image_media_type("a.bmp", b"xx"), None);
        assert_eq!(
            guess_image_media_type("noext", b"\x89PNG\r\n\x1a\nrest"),
            Some("image/png")
        );
        assert_eq!(
            guess_image_media_type("noext", &[0xFF, 0xD8, 0xFF, 0xE0]),
            Some("image/jpeg")
        );
        assert_eq!(
            guess_image_media_type("noext", b"%PDF-1.7"),
            Some("application/pdf")
        );
        assert_eq!(
            guess_image_media_type("noext", b"RIFF1234WEBPVP8 "),
            Some("image/webp")
        );
        assert_eq!(guess_image_media_type("noext", b"plain text"), None);
        // 扩展名不认识但魔数是白名单图片 → 按魔数
        assert_eq!(
            guess_image_media_type("scan.bin", b"\x89PNG\r\n\x1a\n..."),
            Some("image/png")
        );
    }

    #[test]
    fn worker_new_ingest_commands_require_connection() {
        let handle = RemoteHandle::spawn().expect("spawn");
        assert!(handle.send(RemoteCommand::UpdateIngestItem {
            batch_id: "bat_1".to_owned(),
            item_id: "itm_1".to_owned(),
            body: json!({"answer": "B"}),
        }));
        let events = wait_event(&handle, std::time::Duration::from_secs(5));
        assert!(events.iter().any(|e| matches!(
            e,
            RemoteEvent::Error(msg) if msg.contains("尚未连接服务端")
        )));
        assert!(handle.send(RemoteCommand::UploadAndRecognize {
            batch_id: "bat_1".to_owned(),
            content_type: "image/png".to_owned(),
            bytes: vec![1, 2, 3],
        }));
        let events = wait_event(&handle, std::time::Duration::from_secs(5));
        assert!(events.iter().any(|e| matches!(
            e,
            RemoteEvent::Error(msg) if msg.contains("尚未连接服务端")
        )));
    }

    #[test]
    fn fetch_all_items_uses_server_total_when_present() {
        let (base, rx) = mock_http("200 OK", r#"{"items":[{"id":"a"},{"id":"b"}],"total":42}"#);
        let client = ApiClient::with_base_url(&base).expect("client");
        let (items, total, complete) = fetch_all_items(&client, "/jobs", json!({}), 3);
        assert_eq!(items.len(), 2);
        assert_eq!(total, Some(42), "服务端 total 优先于已拉取条数");
        assert!(complete);
        let req = rx
            .recv_timeout(std::time::Duration::from_secs(5))
            .expect("request");
        let head = req.lines().next().unwrap_or("");
        assert!(head.starts_with("GET /api/v1/jobs?"), "{head}");
        assert!(head.contains("limit=200"), "{head}");
        // 旧响应无 total：返回 None，调用方回退到 items 数
        let (base2, _rx2) = mock_http("200 OK", r#"{"items":[{"id":"a"}]}"#);
        let client2 = ApiClient::with_base_url(&base2).expect("client");
        let (items2, total2, complete2) = fetch_all_items(
            &client2,
            "/reviews/pending",
            json!({"include_meta": true}),
            3,
        );
        assert_eq!(items2.len(), 1);
        assert_eq!(total2, None);
        assert!(complete2);
    }

    #[test]
    fn new_write_commands_require_connection() {
        let handle = RemoteHandle::spawn().expect("spawn");
        let commands = vec![
            RemoteCommand::CreateSource {
                body: json!({"name": "x"}),
            },
            RemoteCommand::CreateTeachingPath {
                body: json!({"name": "x"}),
            },
            RemoteCommand::UpdateTeachingPath {
                path_id: "tp_1".to_owned(),
                body: json!({"name": "x"}),
            },
            RemoteCommand::DeleteTeachingPath {
                path_id: "tp_1".to_owned(),
            },
            RemoteCommand::CreateKnowledgeNode {
                body: json!({"name": "x"}),
            },
            RemoteCommand::CreateQuestion {
                body: json!({"answer": "A"}),
            },
            RemoteCommand::UpdateQuestion {
                question_id: "q_1".to_owned(),
                body: json!({"answer": "B"}),
            },
            RemoteCommand::CreateQuestionType {
                body: json!({"name": "x"}),
            },
            RemoteCommand::UpdateQuestionType {
                type_id: "qt_1".to_owned(),
                body: json!({"name": "x"}),
            },
            RemoteCommand::AddSheetItem {
                sheet_id: "sh_1".to_owned(),
                question_id: "q_1".to_owned(),
                order: Some(2),
            },
            RemoteCommand::RemoveSheetItem {
                sheet_id: "sh_1".to_owned(),
                question_id: "q_1".to_owned(),
            },
            RemoteCommand::PrintPreview {
                body: json!({"template_id": "a4_sheet"}),
            },
            RemoteCommand::LoadAdminUsers,
            RemoteCommand::UpdateUserRole {
                user_id: "u_1".to_owned(),
                role: "admin".to_owned(),
            },
            RemoteCommand::CreateJob {
                body: json!({"type": "noop"}),
            },
            RemoteCommand::ExamResume {
                session_id: "ps_1".to_owned(),
            },
        ];
        for cmd in commands {
            assert!(handle.send(cmd));
            let events = wait_event(&handle, std::time::Duration::from_secs(5));
            assert!(
                events.iter().any(|e| matches!(
                    e,
                    RemoteEvent::Error(msg) if msg.contains("尚未连接服务端")
                )),
                "未连接时新写命令应返回尚未连接服务端"
            );
        }
    }
}
