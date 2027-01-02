//! 后台连接线程：把 `q1_core::ApiClient` 的阻塞调用放到独立线程，UI 通过 mpsc 收发。
//!
//! - 命令 [`RemoteCommand`] / 事件 [`RemoteEvent`] 均为普通数据；`RemoteCommand` 不实现 `Debug`，
//!   避免密码/AI 密钥进入日志；错误文本经 [`short_error`] 截断脱敏（不含令牌/密码）。
//! - 未连接时 UI 继续使用 `demo.rs` 的演示数据；连接成功后以真实数据替换星图、笔记、回响等。
//! - 线程在命令通道关闭（[`RemoteHandle`] 被丢弃）后自然退出；不 join，避免阻塞 UI 线程。
//! - 问派蒙的本地 AI 对话（`ConfigureAi` / `AskAi`）在**独立的 AI 线程**里执行：一次 60 秒
//!   超时的 AI 请求不会阻塞服务端刷新/提交命令；AI 线程同样在通道关闭后自然退出。
//! - 练习 / 批阅的当前会话 ID 保存在连接线程内（按会话串行：创建 → 作答/判点 → 交卷/定稿）。

use std::collections::HashMap;
use std::f32::consts::TAU;
use std::sync::mpsc::{self, Receiver, Sender};

use q1_core::{
    AiConfig, AiMessage, ApiClient, EchoItemQuery, GradingSessionQuery, KnowledgeEdgeQuery,
    KnowledgeNodeQuery, LoginRequest, NewQuestionTypeQuery, PendingQuery, PracticeSessionQuery,
    QuestionQuery, QuestionTypeQuery, RegisterRequest, SelectionSheetQuery, User,
};
use q1_ui::starmap::{EdgeKind, NodeKind, StarEdge, StarMap, StarNode};
use serde_json::{Value, json};

use crate::ai::clip_chars;

/// 后台线程命令。刻意不派生 `Debug`（`Connect` 携带口令、`ConfigureAi` 携带密钥）。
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
    AddEcho {
        /// 题目 ID。
        question_id: String,
        /// 错因/备注（可空）。
        reason: Option<String>,
    },
    /// 更新个人笔记正文（已连接时有效）。
    UpdateNote {
        /// 笔记 ID。
        note_id: String,
        /// 新正文。
        content: String,
    },
    /// 删除个人笔记（已连接时有效）。
    DeleteNote {
        /// 笔记 ID。
        note_id: String,
    },
    /// 回响条目推进一阶（`passed=true` 通过 / `false` 回落）。
    EchoAdvance {
        /// 回响条目 ID。
        item_id: String,
        /// 是否通过。
        passed: bool,
    },
    /// 创建练习会话（热身小练：随机抽 approved 题）。
    PracticeCreate {
        /// 模式（`warmup`/`echo`/`focus`）。
        mode: String,
        /// 抽题数量（5..10）。
        count: u32,
    },
    /// 重新读取练习会话详情（题目 + 已提交作答）。
    PracticeLoad {
        /// 练习会话 ID。
        session_id: String,
    },
    /// 提交（或覆盖）一题作答。
    PracticeSubmit {
        /// 题目 ID。
        question_id: String,
        /// 作答（字符串/数组/数字等 JSON 值）。
        answer: Value,
    },
    /// 交卷（幂等）；`echo_wrong=true` 时把自动判错的题写入回响。
    PracticeFinish {
        /// 是否把错题写入回响。
        echo_wrong: bool,
    },
    /// 创建批阅会话（按题目 rubric 初始化采分点；可带文本录入的作答）。
    GradingCreate {
        /// 题目 ID。
        question_id: String,
        /// 识别/录入的作答文本（可空）。
        recognized_text: Option<String>,
    },
    /// 重新读取批阅会话详情（含采分点）。
    GradingLoad {
        /// 批阅会话 ID。
        session_id: String,
    },
    /// 逐采分点人工定夺。
    GradingJudge {
        /// 会话内采分点行 ID（`points[].id`）。
        point_id: String,
        /// `hit` / `miss` / `pending`（None 表示不改状态，仅改备注）。
        status: Option<String>,
        /// 得分（None 表示不改分值）。
        awarded_score: Option<f64>,
        /// 备注（None 表示不改）。
        note: Option<String>,
    },
    /// 更新草稿会话的识别文本 / 阅笺摘要（错因归类、建议写法、短评）。
    GradingUpdate {
        /// 识别文本（None 表示不改）。
        recognized_text: Option<String>,
        /// 阅笺摘要对象（None 表示不改）。
        summary: Option<Value>,
    },
    /// 定稿（有 pending 采分点会被服务端拒绝）。
    GradingFinalize,
    /// 写回回响（幂等；需已定稿）。
    GradingWriteback {
        /// 可选错因/备注（None 用服务端默认）。
        reason: Option<String>,
    },
    /// 重新拉取已通过审核的题型卡列表（M-12 万卷库：`GET /question-types?status=approved&limit=50`）。
    LoadQuestionTypes,
    /// 读取单个题型卡详情（M-12 万卷库 · 七段详情：`GET /question-types/{id}`）。
    LoadQuestionType {
        /// 题型卡 ID。
        id: String,
    },
    /// 重新拉取当前用户的选题单列表（M-13 卷轴工坊：`GET /selection-sheets?limit=50`）。
    LoadSelectionSheets,
    /// 读取选题单详情（M-13：`GET /selection-sheets/{id}`，含条目与题目摘要，顺序即卷面顺序）。
    LoadSelectionSheet {
        /// 选题单 ID。
        id: String,
    },
    /// 读取最近录入批次及其页面（M-17 拍照录入只读：`GET /ingest/batches` → `GET /ingest/batches/{id}`）。
    LoadIngest,
    /// 重新识别某一页（M-17：`POST /ingest/pages/{page_id}/recognize`；成功后 worker 会重读最近批次）。
    RecognizePage {
        /// 页面 ID。
        page_id: String,
    },
    /// 向选题单加入一道题（M-12：`POST /selection-sheets/{sheet_id}/items`，幂等；返回最新详情）。
    AddSheetItem {
        /// 选题单 ID。
        sheet_id: String,
        /// 题目 ID。
        question_id: String,
    },
    /// 读取本人的练习会话与批阅会话列表（M-15 我的行囊统计「已练 / 已批阅」，只读）。
    LoadBagActivity,
    /// 读取待审列表（M-18：`GET /reviews/pending?include_meta=true&limit=50`）。
    LoadPendingReviews,
    /// 提交审核决定（M-18：`POST /reviews/{target_type}/{target_id}/decide`）。
    DecideReview {
        /// 可审核对象类型（白名单见 q1-core `review_decide_path`）。
        target_type: String,
        /// 对象 ID。
        target_id: String,
        /// `approved` / `rejected`（手机端只发这两种）。
        decision: String,
    },
    /// 配置问派蒙本地 AI 接口（`None` = 清空配置）。由 AI 线程消费。
    ConfigureAi {
        /// 已校验的配置或空。
        config: Option<AiConfig>,
    },
    /// 向问派蒙发送对话消息。由 AI 线程消费。
    AskAi {
        /// 消息列表（system → 可选上下文 → 用户问题）。
        messages: Vec<AiMessage>,
    },
}

/// 后台线程事件（UI 线程消费）。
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
    /// 练习会话详情（创建/读取成功）。
    PracticeSession {
        /// `GET /practice/sessions/{id}` 响应（含 `questions` 与 `answers`）。
        detail: Value,
    },
    /// 一题作答结果（含服务端自动判分 `is_correct`）。
    PracticeAnswer {
        /// `PracticeAnswerOut`。
        result: Value,
    },
    /// 交卷成功。
    PracticeFinished {
        /// `PracticeSummaryOut`。
        summary: Value,
        /// `PracticeSessionDetailOut`（题目 + 作答）。
        session: Value,
    },
    /// 练习失败（创建/提交/交卷；脱敏）。
    PracticeError(String),
    /// 批阅会话详情（创建/读取/更新成功）。
    GradingSession {
        /// `GradingSessionDetailOut`（含 `points`）。
        detail: Value,
    },
    /// 采分点判定结果（`GradingPointOut`）。
    GradingPointUpdated {
        /// 更新后的采分点。
        point: Value,
    },
    /// 定稿成功（`GradingSessionDetailOut`）。
    GradingFinalized {
        /// 定稿后的会话详情。
        detail: Value,
    },
    /// 写回回响成功（`GradingWritebackOut`）。
    GradingWriteback {
        /// 写回结果。
        result: Value,
    },
    /// 批阅失败（创建/判点/定稿/写回；脱敏）。
    GradingError(String),
    /// 已通过审核的题型卡列表（`QuestionTypeListOut.items`；M-12 万卷库）。
    QuestionTypes {
        /// 题型卡（`QuestionTypeOut` 原样 JSON，由 UI 层解析）。
        items: Vec<Value>,
    },
    /// 题型卡列表加载失败（脱敏、截断；不影响连接状态）。
    QuestionTypesError(String),
    /// 单个题型卡详情（`QuestionTypeOut`；M-12 详情七段）。
    QuestionType {
        /// 详情 JSON。
        detail: Value,
    },
    /// 题型卡详情加载失败（脱敏、截断；不影响连接状态）。
    QuestionTypeError(String),
    /// 当前用户的选题单列表（`GET /selection-sheets` 的 items；M-13）。
    SelectionSheets {
        /// 选题单摘要（`SelectionSheetOut` 原样 JSON，由 UI 层解析）。
        items: Vec<Value>,
    },
    /// 选题单列表加载失败（脱敏、截断；不影响连接状态）。
    SelectionSheetsError(String),
    /// 选题单详情（`SelectionSheetDetailOut` 原样 JSON；M-13）。
    SelectionSheet {
        /// 详情 JSON（含 `items`）。
        detail: Value,
    },
    /// 选题单详情加载失败（脱敏、截断；不影响连接状态）。
    SelectionSheetError(String),
    /// 最近录入批次详情（`BatchDetailOut` 原样 JSON；M-17）。
    IngestBatch {
        /// 批次详情；`None` = 服务端暂无批次（页面回退演示样例）。
        detail: Option<Value>,
    },
    /// 录入批次读取失败（脱敏、截断；不影响连接状态）。
    IngestError(String),
    /// 单页重新识别成功（M-17；随后会收到刷新后的 `IngestBatch`）。
    PageRecognized {
        /// 被识别的页面 ID。
        page_id: String,
    },
    /// 单页重新识别失败（脱敏、截断；不影响连接状态）。
    PageRecognizeError {
        /// 被识别的页面 ID。
        page_id: String,
        /// 脱敏后的失败原因。
        message: String,
    },
    /// 加入选题单成功（M-12；`detail` 为服务端返回的最新选题单详情 `SelectionSheetDetailOut`）。
    SheetItemAdded {
        /// 选题单 ID。
        sheet_id: String,
        /// 最新详情 JSON。
        detail: Value,
    },
    /// 加入选题单失败（脱敏、截断；不影响连接状态）。
    SheetItemError(String),
    /// 本人的练习 / 批阅会话列表（M-15 我的行囊客户端统计；失败的一边为空）。
    BagActivity {
        /// `GET /practice/sessions?limit=50` 的 items。
        practice: Vec<Value>,
        /// `GET /grading/sessions?limit=50` 的 items。
        grading: Vec<Value>,
    },
    /// 待审列表（`PendingItemOut` 原样 JSON，含 `include_meta=true` 的 `title`/`summary`；M-18）。
    PendingReviews {
        /// 待审条目。
        items: Vec<Value>,
    },
    /// 待审列表加载失败（脱敏、截断；不影响连接状态）。
    PendingReviewsError(String),
    /// 审核决定成功（M-18；`ReviewActionOut`）。
    ReviewDecided {
        /// `ReviewActionOut`（`status` / `version` / `audit_log`）。
        result: Value,
        /// 目标类型（回传用于从本地列表移除）。
        target_type: String,
        /// 目标 ID。
        target_id: String,
        /// 提交的决定（`approved` / `rejected`）。
        decision: String,
    },
    /// 审核决定失败（脱敏；带稳定错误码与 HTTP 状态，供 UI 置灰自审 / 刷新列表）。
    ReviewDecideError {
        /// 脱敏后的错误说明（≤160 字符）。
        message: String,
        /// 服务端稳定错误码（网络 / 解析错误为 None）。
        code: Option<String>,
        /// HTTP 状态码（网络错误为 None）。
        status: Option<u16>,
        /// 目标类型。
        target_type: String,
        /// 目标 ID。
        target_id: String,
    },
    /// AI 回复（独立 AI 线程）。
    AiReply {
        /// 助手文本。
        text: String,
        /// 响应里的模型名。
        model: String,
    },
    /// AI 失败（已截断；密钥由 UI 线程再擦除后展示）。
    AiError(String),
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
    /// 选题单列表是否成功拉取过（区分「真实空列表」与「未拉取 / 拉取失败」）。
    pub sheets_loaded: bool,
    /// 练习会话（`GET /practice/sessions?limit=50` 的 items；M-15 我的行囊统计「已练」）。
    pub practice_sessions: Vec<Value>,
    /// 批阅会话（`GET /grading/sessions?limit=50` 的 items；M-15 我的行囊统计「已批阅」）。
    pub grading_sessions: Vec<Value>,
    /// 已通过审核的题目（`GET /questions?status=approved&limit=50` 的 items；批阅/刷题选题用）。
    pub questions: Vec<Value>,
    /// 已通过审核的题型卡（`GET /question-types?status=approved&limit=50` 的 items；M-12 万卷库）。
    pub question_types: Vec<Value>,
    /// 题型卡列表是否成功拉取过（区分「真实空列表」与「未拉取 / 拉取失败」）。
    pub question_types_loaded: bool,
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
    /// 当前登录用户 ID（`Connected.user.id`；未连接为空串。M-18 判定「提交人就是自己」用）。
    pub user_id: String,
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
            user_id: String::new(),
            data: None,
            base_url: "http://127.0.0.1:8000".to_owned(),
            username: String::new(),
            password: String::new(),
            register: false,
        }
    }
}

impl RemoteState {
    /// 是否已连接（仅看状态；页面渲染请用 [`RemoteState::is_ready`]）。
    pub fn is_connected(&self) -> bool {
        matches!(self.status, RemoteStatus::Connected { .. })
    }

    /// 是否已连接**且**已拿到首屏数据（页面切到真实数据分支的唯一判据）。
    ///
    /// `Connected` 事件先于 `Data` 事件到达；这段窗口内 `is_ready()` 为 false，页面继续显示
    /// 演示数据，避免「已连接但数据为空」的假空态。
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
            RemoteStatus::Offline => "未连接 · 当前为示例数据".to_owned(),
            RemoteStatus::Connecting => "连接中…".to_owned(),
            RemoteStatus::Connected { username, role } => format!("已连接：{username}（{role}）"),
            RemoteStatus::Error(msg) => format!("连接失败：{msg}"),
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

fn opt_str(v: &Value, key: &str) -> Option<String> {
    v.get(key)
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_owned)
}

fn bool_at(v: &Value, key: &str) -> bool {
    v.get(key).and_then(Value::as_bool).unwrap_or(false)
}

fn f64_at(v: &Value, key: &str) -> Option<f64> {
    v.get(key).and_then(Value::as_f64).filter(|x| x.is_finite())
}

fn u64_at(v: &Value, key: &str) -> Option<u64> {
    v.get(key).and_then(Value::as_u64)
}

fn clamp_u32(v: u64) -> u32 {
    v.min(u32::MAX as u64) as u32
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
        version: u64_at(v, "version").map(clamp_u32).unwrap_or(1),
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
        .map(clamp_u32)
}

/// 回响总数：优先 `echo/summary.total`；缺失时回退到当前页条数。
pub fn echo_total(summary: Option<&Value>, items_len: usize) -> u32 {
    summary
        .and_then(|s| s.get("total"))
        .and_then(Value::as_u64)
        .map(clamp_u32)
        .unwrap_or_else(|| clamp_u32(items_len as u64))
}

/// 分值显示：整数不带小数点（`2.0` → `2`），小数最多两位并去掉尾零（`2.50` → `2.5`）。
pub fn fmt_score(v: f64) -> String {
    if !v.is_finite() {
        return "0".to_owned();
    }
    let r = (v * 100.0).round() / 100.0;
    if (r - r.round()).abs() < 1e-9 {
        format!("{}", r.round() as i64)
    } else {
        let s = format!("{r:.2}");
        s.trim_end_matches('0').trim_end_matches('.').to_owned()
    }
}

// ---------------------------------------------------------------------------
// P2：选题单（M-13）/ 录入批次（M-17）/ 待审列表（M-18）解析
// ---------------------------------------------------------------------------

/// 目标 ID / 路径段安全校验：非空、≤128 字符、仅 `A-Za-z0-9-_.`（防止把任意字符串拼进路径）。
pub fn safe_path_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 128
        && id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'))
        && id != "."
        && id != ".."
}

/// 选题单条目（`SelectionSheetItemOut` 解析结果；题目摘要只读、不含答案）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteSheetItem {
    /// 卷面顺序（从 1 起）。
    pub order: u32,
    /// 题目 ID。
    pub question_id: String,
    /// 作答形式（`choice`/`fill_blank`/`solution`/`experiment`）。
    pub form: String,
    /// 难度（`basic`/`medium`/`hard`/`extension`/…）。
    pub difficulty: String,
    /// 学科原文。
    pub subject: String,
    /// 题干文本（压缩空白后的单行；缺失为空串）。
    pub stem: String,
    /// 分值估计（`estimated_score`）。
    pub estimated_score: f64,
}

/// 选题单详情（`SelectionSheetDetailOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteSheetDetail {
    /// 选题单 ID。
    pub id: String,
    /// 标题。
    pub title: String,
    /// `draft` / `assembled` / `archived`。
    pub status: String,
    /// 服务端 `item_count`（缺失时回退 items 长度）。
    pub item_count: u32,
    /// 更新时间（UTC ISO 串）。
    pub updated_at: String,
    /// 条目（按 `order` 升序，即卷面顺序）。
    pub items: Vec<RemoteSheetItem>,
}

impl RemoteSheetDetail {
    /// 分值合计（各题 `estimated_score` 之和）。
    pub fn total_score(&self) -> f64 {
        self.items.iter().map(|it| it.estimated_score).sum()
    }

    /// 难度分布（`difficulty` 原文 → 题数）。
    pub fn difficulty_counts(&self) -> Vec<(String, usize)> {
        let mut out: Vec<(String, usize)> = Vec::new();
        for it in &self.items {
            if it.difficulty.is_empty() {
                continue;
            }
            if let Some(slot) = out.iter_mut().find(|(d, _)| *d == it.difficulty) {
                slot.1 += 1;
            } else {
                out.push((it.difficulty.clone(), 1));
            }
        }
        out
    }
}

/// 解析一条选题单条目；缺 `question_id`（且 `question.id` 也缺）或 `question` 非对象时返回 None。
pub fn parse_sheet_item(v: &Value) -> Option<RemoteSheetItem> {
    let q = v.get("question")?;
    let qid = {
        let a = str_at(v, "question_id");
        if a.is_empty() { str_at(q, "id") } else { a }
    };
    if qid.is_empty() {
        return None;
    }
    let stem_raw = q
        .get("stem")
        .and_then(|s| s.get("text"))
        .and_then(Value::as_str)
        .unwrap_or("");
    let stem = stem_raw.split_whitespace().collect::<Vec<_>>().join(" ");
    Some(RemoteSheetItem {
        order: v
            .get("order")
            .and_then(Value::as_u64)
            .map(clamp_u32)
            .unwrap_or(0),
        question_id: qid,
        form: str_at(q, "question_form"),
        difficulty: str_at(q, "difficulty"),
        subject: str_at(q, "subject"),
        stem,
        estimated_score: f64_at(q, "estimated_score").unwrap_or(0.0),
    })
}

/// 解析选题单详情；缺 `id` 返回 None；`items` 非数组按空处理（不 panic）。
pub fn parse_sheet_detail(v: &Value) -> Option<RemoteSheetDetail> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let items: Vec<RemoteSheetItem> = v
        .get("items")
        .and_then(Value::as_array)
        .map(|arr| arr.iter().filter_map(parse_sheet_item).collect())
        .unwrap_or_default();
    let title = {
        let t = str_at(v, "title");
        if t.is_empty() {
            "未命名选题单".to_owned()
        } else {
            t
        }
    };
    Some(RemoteSheetDetail {
        id,
        title,
        status: str_at(v, "status"),
        item_count: v
            .get("item_count")
            .and_then(Value::as_u64)
            .map(clamp_u32)
            .unwrap_or(items.len() as u32),
        updated_at: str_at(v, "updated_at"),
        items,
    })
}

/// 录入批次的一页（`PageOut` 解析结果 + 该页的条目计数）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteIngestPage {
    /// 页面 ID。
    pub id: String,
    /// 页号（从 1 起）。
    pub page_no: u32,
    /// `uploaded` / `queued` / `recognizing` / `recognized` / `failed`。
    pub status: String,
    /// 识别器名（如 `mock`；未记录为空）。
    pub recognizer: String,
    /// 服务端错误文本（已脱敏；正常为 None）。
    pub error: Option<String>,
    /// 原始资产 ID。
    pub asset_id: String,
    /// 本页条目数（由 `items` 中 `page_id` 匹配计数）。
    pub item_count: usize,
}

/// 录入批次详情（`BatchDetailOut`：批次字段 + 页面 + 条目计数）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteIngestBatch {
    /// 批次 ID。
    pub id: String,
    /// 批次标题。
    pub title: String,
    /// 学科原文。
    pub subject: String,
    /// `open` / `processing` / `ready` / `closed` / `archived`。
    pub status: String,
    /// 更新时间（UTC ISO 串）。
    pub updated_at: String,
    /// 页面（按 `page_no` 升序）。
    pub pages: Vec<RemoteIngestPage>,
    /// 批次条目总数。
    pub item_count: usize,
}

/// 解析录入批次详情；缺 `id` 返回 None；`pages`/`items` 非数组按空处理。
pub fn parse_ingest_batch(v: &Value) -> Option<RemoteIngestBatch> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let items: Vec<Value> = v
        .get("items")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let mut pages: Vec<RemoteIngestPage> = Vec::new();
    if let Some(arr) = v.get("pages").and_then(Value::as_array) {
        for p in arr {
            let pid = str_at(p, "id");
            if pid.is_empty() {
                continue;
            }
            let item_count = items
                .iter()
                .filter(|it| str_at(it, "page_id") == pid)
                .count();
            pages.push(RemoteIngestPage {
                page_no: p
                    .get("page_no")
                    .and_then(Value::as_u64)
                    .map(clamp_u32)
                    .unwrap_or(0),
                status: str_at(p, "status"),
                recognizer: str_at(p, "recognizer"),
                error: opt_str(p, "error")
                    .map(|s| s.trim().to_owned())
                    .filter(|s| !s.is_empty()),
                asset_id: str_at(p, "asset_id"),
                id: pid,
                item_count,
            });
        }
    }
    pages.sort_by_key(|p| p.page_no);
    Some(RemoteIngestBatch {
        id,
        title: str_at(v, "title"),
        subject: str_at(v, "subject"),
        status: str_at(v, "status"),
        updated_at: str_at(v, "updated_at"),
        pages,
        item_count: items.len(),
    })
}

/// 待审列表的一条（`PendingItemOut`；`include_meta=true` 时才有 `title`/`summary`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemotePendingReview {
    /// 可审核对象类型（`question`/`rubric`/`source`/...）。
    pub target_type: String,
    /// 对象 ID。
    pub target_id: String,
    /// 审核状态（待审为 `pending_review`）。
    pub status: String,
    /// 版本号（审计链维护）。
    pub version: u32,
    /// 更新时间（UTC ISO 串）。
    pub updated_at: String,
    /// 标题摘要（`include_meta=true` 且实体可提取时才有）。
    pub title: Option<String>,
    /// 文本摘要（同上）。
    pub summary: Option<String>,
    /// 提交人（若服务端条目附带 `created_by`/`submitted_by`/`submitter` 才解析；当前 pending 不返回）。
    pub submitter: Option<String>,
    /// 提交人显示名（服务端 `GET /reviews/pending?include_meta=true` 的 `submitted_by_name`；可为空）。
    pub submitter_name: Option<String>,
}

/// 解析一条待审条目；缺 `target_type` 或 `target_id` 返回 None。
pub fn parse_pending_review(v: &Value) -> Option<RemotePendingReview> {
    let target_type = str_at(v, "target_type");
    let target_id = str_at(v, "target_id");
    if target_type.is_empty() || target_id.is_empty() {
        return None;
    }
    let submitter = ["submitted_by", "created_by", "submitter"]
        .iter()
        .find_map(|k| opt_str(v, k))
        .map(|s| s.trim().to_owned())
        .filter(|s| !s.is_empty());
    let submitter_name = ["submitted_by_name", "created_by_name", "submitter_name"]
        .iter()
        .find_map(|k| opt_str(v, k))
        .map(|s| s.trim().to_owned())
        .filter(|s| !s.is_empty());
    Some(RemotePendingReview {
        target_type,
        target_id,
        status: {
            let s = str_at(v, "status");
            if s.is_empty() {
                "pending_review".to_owned()
            } else {
                s
            }
        },
        version: v
            .get("version")
            .and_then(Value::as_u64)
            .map(clamp_u32)
            .unwrap_or(0),
        updated_at: str_at(v, "updated_at"),
        title: opt_str(v, "title")
            .map(|s| s.trim().to_owned())
            .filter(|s| !s.is_empty()),
        summary: opt_str(v, "summary")
            .map(|s| s.trim().to_owned())
            .filter(|s| !s.is_empty()),
        submitter,
        submitter_name,
    })
}

/// 解析待审列表（坏条目被跳过，不 panic）。
pub fn parse_pending_reviews(items: &[Value]) -> Vec<RemotePendingReview> {
    items.iter().filter_map(parse_pending_review).collect()
}

// ---------------------------------------------------------------------------
// 批阅（grading）解析
// ---------------------------------------------------------------------------

/// 真实批阅采分点（`GradingPointOut` 解析结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteGradingPoint {
    /// 会话内采分点行 ID（`points/{point_id}` 判分路径用）。
    pub id: String,
    /// 评分细则里的采分点 ID。
    pub point_id: String,
    /// 顺序（从 1 起）。
    pub order: u32,
    /// 采分点名称。
    pub name: String,
    /// 满分。
    pub max_score: f64,
    /// 已给分（`null`/缺失为 None）。
    pub awarded_score: Option<f64>,
    /// `hit` / `miss` / `pending`。
    pub status: String,
    /// 备注。
    pub note: String,
    /// 依据。
    pub basis: String,
}

/// 解析一个采分点；缺 `id` 返回 None。
pub fn parse_grading_point(v: &Value) -> Option<RemoteGradingPoint> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let status = str_at(v, "status");
    Some(RemoteGradingPoint {
        id,
        point_id: str_at(v, "point_id"),
        order: u64_at(v, "order").map(clamp_u32).unwrap_or(0),
        name: str_at(v, "name"),
        max_score: f64_at(v, "max_score").unwrap_or(0.0),
        awarded_score: f64_at(v, "awarded_score"),
        status: if status.is_empty() {
            "pending".to_owned()
        } else {
            status
        },
        note: str_at(v, "note"),
        basis: str_at(v, "basis"),
    })
}

/// 真实批阅会话（`GradingSessionDetailOut` 解析结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteGradingSession {
    /// 会话 ID。
    pub id: String,
    /// 题目 ID。
    pub question_id: String,
    /// `draft` / `finalized`。
    pub status: String,
    /// 是否有评分细则（无细则为降级模式，不给分）。
    pub has_rubric: bool,
    /// 总分（定稿后才有值）。
    pub score: Option<f64>,
    /// 满分（有细则时）。
    pub full_score: Option<f64>,
    /// 识别/录入的作答文本。
    pub recognized_text: String,
    /// 已写回的回响条目 ID。
    pub echo_item_id: Option<String>,
    /// 写回时间。
    pub writeback_at: Option<String>,
    /// 采分点列表（无细则时为空）。
    pub points: Vec<RemoteGradingPoint>,
    /// 阅笺摘要：错因归类。
    pub error_categories: Vec<String>,
    /// 阅笺摘要：不规范处。
    pub nonstandard_points: Vec<String>,
    /// 阅笺摘要：建议写法。
    pub suggested_solution: String,
    /// 阅笺摘要：短评。
    pub comment: String,
}

/// 解析批阅会话详情；缺 `id` 返回 None。`points` 缺失时为空。
pub fn parse_grading_session(v: &Value) -> Option<RemoteGradingSession> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let points = v
        .get("points")
        .and_then(Value::as_array)
        .map(|arr| arr.iter().filter_map(parse_grading_point).collect())
        .unwrap_or_default();
    let summary = v.get("summary");
    let error_categories = summary
        .and_then(|s| s.get("error_categories"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned)
                .collect()
        })
        .unwrap_or_default();
    let nonstandard_points = summary
        .and_then(|s| s.get("nonstandard_points"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned)
                .collect()
        })
        .unwrap_or_default();
    let status = str_at(v, "status");
    Some(RemoteGradingSession {
        id,
        question_id: str_at(v, "question_id"),
        status: if status.is_empty() {
            "draft".to_owned()
        } else {
            status
        },
        has_rubric: bool_at(v, "has_rubric"),
        score: f64_at(v, "score"),
        full_score: f64_at(v, "full_score"),
        recognized_text: str_at(v, "recognized_text"),
        echo_item_id: opt_str(v, "echo_item_id"),
        writeback_at: opt_str(v, "writeback_at"),
        points,
        error_categories,
        nonstandard_points,
        suggested_solution: summary
            .map(|s| str_at(s, "suggested_solution"))
            .unwrap_or_default(),
        comment: summary.map(|s| str_at(s, "comment")).unwrap_or_default(),
    })
}

// ---------------------------------------------------------------------------
// 回响条目（echo items）解析
// ---------------------------------------------------------------------------

/// 回响条目（`EchoItemOut` 解析结果；M-14 四阶链）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteEchoItem {
    /// 条目 ID。
    pub id: String,
    /// 题目 ID。
    pub question_id: String,
    /// 来源（`manual`/`practice`/`grading`）。
    pub source: String,
    /// 当前阶段（1..=4）。
    pub stage: u32,
    /// 状态（`pending`/`doing`/`mastered`/`dropped`）。
    pub status: String,
    /// 错因 / 备注（空字符串表示无）。
    pub reason: String,
    /// 最近更新时间（原样 UTC ISO 字符串，可空）。
    pub updated_at: String,
}

/// 解析一条回响条目；缺 `id` 或 `question_id` 返回 None（缺字段容错：stage 夹到 1..=4）。
pub fn parse_echo_item(v: &Value) -> Option<RemoteEchoItem> {
    let id = str_at(v, "id");
    let question_id = str_at(v, "question_id");
    if id.is_empty() || question_id.is_empty() {
        return None;
    }
    let stage = u64_at(v, "stage").unwrap_or(1).clamp(1, 4) as u32;
    let source = {
        let s = str_at(v, "source");
        if s.is_empty() { "manual".to_owned() } else { s }
    };
    let status = {
        let s = str_at(v, "status");
        if s.is_empty() {
            "pending".to_owned()
        } else {
            s
        }
    };
    Some(RemoteEchoItem {
        id,
        question_id,
        source,
        stage,
        status,
        reason: str_at(v, "reason"),
        updated_at: str_at(v, "updated_at"),
    })
}

/// 解析回响条目列表（忽略坏条目）。
pub fn parse_echo_items(items: &[Value]) -> Vec<RemoteEchoItem> {
    items.iter().filter_map(parse_echo_item).collect()
}

// ---------------------------------------------------------------------------
// 题型卡（question-types）解析
// ---------------------------------------------------------------------------

/// 题型卡做题流程的一步（`SolutionFlowStep` 解析结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteFlowStep {
    /// 步骤序号（1 起）。
    pub step: u32,
    /// 做什么。
    pub action: String,
    /// 依据。
    pub basis: String,
    /// 易错（可空）。
    pub pitfall: Option<String>,
}

/// 题型卡（`QuestionTypeOut` 19 字段解析结果；M-12 列表与详情共用）。
///
/// 字段与 `shared/schemas/question_type.schema.json` 一一对应；`similarity_points` /
/// `solution_flow` / `pitfalls_and_norms` / `difficulty_range` / `ai_info` 拆平为便于绘制的字段。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemoteQuestionType {
    /// 题型卡 ID。
    pub id: String,
    /// 题型名。
    pub name: String,
    /// 学科（枚举原文，如 `physics`）。
    pub subject: String,
    /// 适用作答形式（`choice`/`fill_blank`/`solution`/`experiment`）。
    pub applicable_forms: Vec<String>,
    /// 知识锚点（ID 或名称）。
    pub knowledge_points: Vec<String>,
    /// 思考方法。
    pub thinking_methods: Vec<String>,
    /// 题眼信号。
    pub question_signals: Vec<String>,
    /// 相似点 · 题干结构。
    pub stem_structure: String,
    /// 相似点 · 已知与所求。
    pub known_asked: String,
    /// 相似点 · 关键条件。
    pub key_conditions: String,
    /// 相似点 · 设问方式。
    pub asking_style: String,
    /// 相似点 · 常见陷阱。
    pub common_traps: Vec<String>,
    /// 做题流程。
    pub solution_flow: Vec<RemoteFlowStep>,
    /// 易错与规范 · 常见错误。
    pub common_mistakes: Vec<String>,
    /// 易错与规范 · 规范要求。
    pub normative_requirements: Vec<String>,
    /// 难度区间下界（枚举原文）。
    pub difficulty_min: String,
    /// 难度区间上界（枚举原文）。
    pub difficulty_max: String,
    /// 考频（枚举原文）。
    pub exam_frequency: String,
    /// 典型题 ID。
    pub typical_question_ids: Vec<String>,
    /// 审核状态（枚举原文）。
    pub status: String,
    /// 版本号（>=1）。
    pub version: u32,
    /// 来源。
    pub sources: Vec<String>,
    /// AI 信息 · 是否 AI 生成。
    pub ai_generated: bool,
    /// AI 信息 · 模型名。
    pub ai_model: String,
    /// AI 信息 · 提示词模板版本。
    pub ai_prompt_version: String,
    /// AI 信息 · 是否已验证（可空）。
    pub ai_validated: Option<bool>,
    /// AI 信息 · 备注。
    pub ai_notes: String,
    /// 创建时间（原样 UTC）。
    pub created_at: String,
    /// 更新时间（原样 UTC）。
    pub updated_at: String,
}

fn str_vec(v: Option<&Value>, key: &str) -> Vec<String> {
    v.and_then(|o| o.get(key))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned)
                .collect()
        })
        .unwrap_or_default()
}

/// 解析一张题型卡；缺 `id` 或 `name` 返回 None；可选子字段缺失时给空值（容错，不 panic）。
pub fn parse_question_type(v: &Value) -> Option<RemoteQuestionType> {
    let id = str_at(v, "id");
    let name = str_at(v, "name");
    if id.is_empty() || name.is_empty() {
        return None;
    }
    let sim = v.get("similarity_points");
    let pitfalls = v.get("pitfalls_and_norms");
    let diff = v.get("difficulty_range");
    let ai = v.get("ai_info");
    let solution_flow = v
        .get("solution_flow")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|st| {
                    let action = str_at(st, "action");
                    if action.is_empty() {
                        return None;
                    }
                    Some(RemoteFlowStep {
                        step: u64_at(st, "step").map(clamp_u32).unwrap_or(0),
                        action,
                        basis: str_at(st, "basis"),
                        pitfall: opt_str(st, "pitfall"),
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    Some(RemoteQuestionType {
        id,
        name,
        subject: str_at(v, "subject"),
        applicable_forms: str_vec(Some(v), "applicable_forms"),
        knowledge_points: str_vec(Some(v), "knowledge_points"),
        thinking_methods: str_vec(Some(v), "thinking_methods"),
        question_signals: str_vec(Some(v), "question_signals"),
        stem_structure: sim.map(|s| str_at(s, "stem_structure")).unwrap_or_default(),
        known_asked: sim.map(|s| str_at(s, "known_asked")).unwrap_or_default(),
        key_conditions: sim.map(|s| str_at(s, "key_conditions")).unwrap_or_default(),
        asking_style: sim.map(|s| str_at(s, "asking_style")).unwrap_or_default(),
        common_traps: str_vec(sim, "common_traps"),
        solution_flow,
        common_mistakes: str_vec(pitfalls, "common_mistakes"),
        normative_requirements: str_vec(pitfalls, "normative_requirements"),
        difficulty_min: diff.map(|d| str_at(d, "min")).unwrap_or_default(),
        difficulty_max: diff.map(|d| str_at(d, "max")).unwrap_or_default(),
        exam_frequency: str_at(v, "exam_frequency"),
        typical_question_ids: str_vec(Some(v), "typical_question_ids"),
        status: str_at(v, "status"),
        version: u64_at(v, "version").map(clamp_u32).unwrap_or(1),
        sources: str_vec(Some(v), "sources"),
        ai_generated: ai.map(|a| bool_at(a, "generated")).unwrap_or(false),
        ai_model: ai.map(|a| str_at(a, "model")).unwrap_or_default(),
        ai_prompt_version: ai.map(|a| str_at(a, "prompt_version")).unwrap_or_default(),
        ai_validated: ai.and_then(|a| a.get("validated")).and_then(Value::as_bool),
        ai_notes: ai.map(|a| str_at(a, "notes")).unwrap_or_default(),
        created_at: str_at(v, "created_at"),
        updated_at: str_at(v, "updated_at"),
    })
}

// ---------------------------------------------------------------------------
// 练习（practice）解析
// ---------------------------------------------------------------------------

/// 练习会话中的一道题（`PracticeQuestionOut` 解析结果；不含答案/解析）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemotePracticeQuestion {
    /// 题目 ID。
    pub id: String,
    /// 学科。
    pub subject: String,
    /// 作答形式（`choice`/`fill_blank`/`solution`/`experiment`）。
    pub question_form: String,
    /// 题干文本（`stem.text`）。
    pub stem: String,
    /// 选项 `(key, content)`；非选择题为空。
    pub options: Vec<(String, String)>,
    /// 难度。
    pub difficulty: String,
    /// 知识点（ID 或名称；可空）。
    pub knowledge_points: Vec<String>,
}

/// 解析练习题目；缺 `id` 返回 None。
pub fn parse_practice_question(v: &Value) -> Option<RemotePracticeQuestion> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let stem = v.get("stem").map(|s| str_at(s, "text")).unwrap_or_default();
    let options = v
        .get("options")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|o| {
                    let key = str_at(o, "key");
                    let content = str_at(o, "content");
                    if key.is_empty() && content.is_empty() {
                        None
                    } else {
                        Some((key, content))
                    }
                })
                .collect()
        })
        .unwrap_or_default();
    Some(RemotePracticeQuestion {
        id,
        subject: str_at(v, "subject"),
        question_form: str_at(v, "question_form"),
        stem,
        options,
        difficulty: str_at(v, "difficulty"),
        knowledge_points: str_vec(Some(v), "knowledge_points"),
    })
}

/// 练习作答记录（`PracticeAnswerOut` 解析结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemotePracticeAnswer {
    /// 题目 ID。
    pub question_id: String,
    /// 提交的作答 JSON 值。
    pub answer: Value,
    /// 自动判分结果：`None` 表示主观题不自动判分。
    pub is_correct: Option<bool>,
}

/// 解析一条作答；缺 `question_id` 返回 None。
pub fn parse_practice_answer(v: &Value) -> Option<RemotePracticeAnswer> {
    let question_id = str_at(v, "question_id");
    if question_id.is_empty() {
        return None;
    }
    Some(RemotePracticeAnswer {
        question_id,
        answer: v.get("answer").cloned().unwrap_or(Value::Null),
        is_correct: v.get("is_correct").and_then(Value::as_bool),
    })
}

/// 练习会话详情（`PracticeSessionDetailOut` 解析结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemotePracticeSession {
    /// 会话 ID。
    pub id: String,
    /// 模式（`warmup`/`echo`/`focus`）。
    pub mode: String,
    /// 标题。
    pub title: String,
    /// `active` / `finished`。
    pub status: String,
    /// 题目列表（按会话出题顺序）。
    pub questions: Vec<RemotePracticeQuestion>,
    /// 已提交的作答。
    pub answers: Vec<RemotePracticeAnswer>,
}

/// 解析练习会话详情；缺 `id` 返回 None。
pub fn parse_practice_session(v: &Value) -> Option<RemotePracticeSession> {
    let id = str_at(v, "id");
    if id.is_empty() {
        return None;
    }
    let questions = v
        .get("questions")
        .and_then(Value::as_array)
        .map(|arr| arr.iter().filter_map(parse_practice_question).collect())
        .unwrap_or_default();
    let answers = v
        .get("answers")
        .and_then(Value::as_array)
        .map(|arr| arr.iter().filter_map(parse_practice_answer).collect())
        .unwrap_or_default();
    let status = str_at(v, "status");
    Some(RemotePracticeSession {
        id,
        mode: str_at(v, "mode"),
        title: str_at(v, "title"),
        status: if status.is_empty() {
            "active".to_owned()
        } else {
            status
        },
        questions,
        answers,
    })
}

/// 交卷汇总（`PracticeSummaryOut` 解析结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RemotePracticeSummary {
    /// `finished`。
    pub status: String,
    /// 总题数。
    pub total: u32,
    /// 已答题数。
    pub answered: u32,
    /// 自动判对题数。
    pub correct: u32,
    /// 自动判错题数。
    pub wrong: u32,
    /// 主观题未自动判分的已答题数。
    pub pending: u32,
    /// 未答题数。
    pub unanswered: u32,
    /// 得分（每题 1 分）。
    pub score: f64,
    /// 满分（= 总题数）。
    pub max_score: f64,
    /// 正确率（无已判分题时为 None）。
    pub accuracy: Option<f64>,
    /// 用时（秒）。
    pub duration_seconds: u32,
}

/// 解析交卷汇总；入参可以是 `PracticeSummaryOut` 或 `{summary, session}`；缺 `total` 返回 None。
pub fn parse_practice_summary(v: &Value) -> Option<RemotePracticeSummary> {
    let s = v.get("summary").unwrap_or(v);
    let total = u64_at(s, "total")?;
    Some(RemotePracticeSummary {
        status: {
            let st = str_at(s, "status");
            if st.is_empty() {
                "finished".to_owned()
            } else {
                st
            }
        },
        total: clamp_u32(total),
        answered: u64_at(s, "answered").map(clamp_u32).unwrap_or(0),
        correct: u64_at(s, "correct").map(clamp_u32).unwrap_or(0),
        wrong: u64_at(s, "wrong").map(clamp_u32).unwrap_or(0),
        pending: u64_at(s, "pending").map(clamp_u32).unwrap_or(0),
        unanswered: u64_at(s, "unanswered").map(clamp_u32).unwrap_or(0),
        score: f64_at(s, "score").unwrap_or(0.0),
        max_score: f64_at(s, "max_score").unwrap_or(0.0),
        accuracy: f64_at(s, "accuracy"),
        duration_seconds: u64_at(s, "duration_seconds").map(clamp_u32).unwrap_or(0),
    })
}

/// 从题目列表里挑一道可批阅的题：优先 `approved`，否则第一道有 `id` 的题。
pub fn pick_question_id(questions: &[Value]) -> Option<String> {
    let approved = questions
        .iter()
        .find(|q| str_at(q, "status") == "approved" && !str_at(q, "id").is_empty());
    approved
        .or_else(|| questions.iter().find(|q| !str_at(q, "id").is_empty()))
        .map(|q| str_at(q, "id"))
}

/// 题目短标题：题干文本压平截短（≤26 字）；无题干时回退题目 ID。
pub fn question_title(q: &Value) -> String {
    let stem = q.get("stem").map(|s| str_at(s, "text")).unwrap_or_default();
    if stem.is_empty() {
        return str_at(q, "id");
    }
    let flat = stem.split_whitespace().collect::<Vec<_>>().join(" ");
    clip_chars(&flat, 26)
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

fn short_client_error(err: &q1_core::ClientError) -> String {
    short_error(&err.to_string())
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
        data.sheets_loaded = true;
    }
    // 练习 / 批阅会话列表不在这里拉：M-15 进入「我的行囊」时单独只读拉取（LoadBagActivity），
    // 避免拖慢每次首屏连接、也不改变既有首屏请求序列。
    if let Ok(page) = client.list_questions(&QuestionQuery {
        status: Some("approved".to_owned()),
        limit: Some(50),
        ..Default::default()
    }) {
        data.questions = page.items;
    }
    if let Ok(page) = client.list_question_types(&QuestionTypeQuery {
        status: Some("approved".to_owned()),
        limit: Some(50),
        cursor: None,
    }) {
        data.question_types = page.items;
        data.question_types_loaded = true;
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

/// 审核决定的失败三元组：脱敏说明 + 稳定错误码 + HTTP 状态码。
type DecideFailure = (String, Option<String>, Option<u16>);

/// 执行一次审核决定（M-18）；手机端只发 `approved` / `rejected`。
fn c_decide(
    client: Option<&ApiClient>,
    target_type: &str,
    target_id: &str,
    decision: &str,
) -> Result<Value, DecideFailure> {
    let Some(c) = client else {
        return Err(("尚未连接服务端".to_owned(), None, None));
    };
    if !matches!(decision, "approved" | "rejected") {
        return Err((
            "手机端只支持 approved / rejected 两种决定".to_owned(),
            None,
            None,
        ));
    }
    c.review_decide(target_type, target_id, decision, None)
        .map_err(|e| {
            let code = e.code().map(str::to_owned);
            let status = e.status();
            (short_client_error(&e), code, status)
        })
}

/// 读取最近录入批次详情（`GET /ingest/batches` 取 `updated_at` 最新的一条 → `GET /ingest/batches/{id}`）。
///
/// `Ok(None)` = 服务端暂无批次；`Err(脱敏原因)` = 请求失败或批次 ID 非法。
fn fetch_latest_ingest(c: &ApiClient) -> Result<Option<Value>, String> {
    let v = c
        .get_raw::<Value, _>("/ingest/batches", Some(&json!({"limit": 20})))
        .map_err(|e| short_client_error(&e))?;
    let mut items = items_of(&v);
    items.sort_by_key(|b| std::cmp::Reverse(str_at(b, "updated_at")));
    let bid = items.first().map(|b| str_at(b, "id")).unwrap_or_default();
    if bid.is_empty() {
        return Ok(None);
    }
    if !safe_path_id(&bid) {
        return Err("录入批次 ID 含非法字符，未发起请求".to_owned());
    }
    c.get_raw::<Value, _>(&format!("/ingest/batches/{bid}"), None::<&()>)
        .map(Some)
        .map_err(|e| short_client_error(&e))
}

fn worker(rx: Receiver<RemoteCommand>, tx: Sender<RemoteEvent>) {
    let mut client: Option<ApiClient> = None;
    // 当前练习 / 批阅会话（按会话串行：一个连接同一时间只有一个在做的练习与批阅）。
    let mut practice_session: Option<String> = None;
    let mut grading_session: Option<String> = None;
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
                practice_session = None;
                grading_session = None;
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
                practice_session = None;
                grading_session = None;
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
            RemoteCommand::UpdateNote { note_id, content } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.notes_update(&note_id, &json!({ "content": content })) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Info("已更新个人笔记".to_owned()));
                        refresh_notes(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::DeleteNote { note_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.notes_delete(&note_id) {
                    Ok(()) => {
                        let _ = tx.send(RemoteEvent::Info("已删除个人笔记".to_owned()));
                        refresh_notes(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::EchoAdvance { item_id, passed } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::Error("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.echo_advance_item(&item_id, passed) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::Info(if passed {
                            "回响已推进一阶".to_owned()
                        } else {
                            "回响已回落一阶".to_owned()
                        }));
                        refresh_echo(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::Error(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadQuestionTypes => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::QuestionTypesError("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.list_question_types(&QuestionTypeQuery {
                    status: Some("approved".to_owned()),
                    limit: Some(50),
                    cursor: None,
                }) {
                    Ok(page) => {
                        let _ = tx.send(RemoteEvent::QuestionTypes { items: page.items });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::QuestionTypesError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadQuestionType { id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::QuestionTypeError("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.get_question_type(&id) {
                    Ok(detail) => {
                        let _ = tx.send(RemoteEvent::QuestionType { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::QuestionTypeError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::PracticeCreate { mode, count } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::PracticeError("尚未连接服务端".to_owned()));
                    continue;
                };
                let body = json!({ "mode": mode, "count": count });
                match c.practice_create_session(&body) {
                    Ok(sess) => {
                        let sid = str_at(&sess, "id");
                        if sid.is_empty() {
                            let _ = tx.send(RemoteEvent::PracticeError(
                                "服务端未返回练习会话 ID".to_owned(),
                            ));
                            continue;
                        }
                        practice_session = Some(sid.clone());
                        match c.practice_get_session(&sid) {
                            Ok(detail) => {
                                let _ = tx.send(RemoteEvent::PracticeSession { detail });
                            }
                            Err(e) => {
                                let _ = tx.send(RemoteEvent::PracticeError(short_client_error(&e)));
                            }
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PracticeError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::PracticeLoad { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::PracticeError("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.practice_get_session(&session_id) {
                    Ok(detail) => {
                        practice_session = Some(session_id);
                        let _ = tx.send(RemoteEvent::PracticeSession { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PracticeError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::PracticeSubmit {
                question_id,
                answer,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::PracticeError("尚未连接服务端".to_owned()));
                    continue;
                };
                let Some(sid) = practice_session.clone() else {
                    let _ = tx.send(RemoteEvent::PracticeError("尚未创建练习会话".to_owned()));
                    continue;
                };
                let body = json!({ "question_id": question_id, "answer": answer });
                match c.practice_submit_answer(&sid, &body) {
                    Ok(result) => {
                        let _ = tx.send(RemoteEvent::PracticeAnswer { result });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PracticeError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::PracticeFinish { echo_wrong } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::PracticeError("尚未连接服务端".to_owned()));
                    continue;
                };
                let Some(sid) = practice_session.clone() else {
                    let _ = tx.send(RemoteEvent::PracticeError("尚未创建练习会话".to_owned()));
                    continue;
                };
                let body = json!({ "echo_wrong": echo_wrong });
                match c.practice_finish_session(&sid, Some(&body)) {
                    Ok(v) => {
                        practice_session = None;
                        let summary = v.get("summary").cloned().unwrap_or(Value::Null);
                        let session = v.get("session").cloned().unwrap_or(Value::Null);
                        let _ = tx.send(RemoteEvent::PracticeFinished { summary, session });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PracticeError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::GradingCreate {
                question_id,
                recognized_text,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未连接服务端".to_owned()));
                    continue;
                };
                let mut body = json!({ "question_id": question_id });
                if let Some(text) = recognized_text.filter(|s| !s.trim().is_empty()) {
                    body["recognized_text"] = json!(text);
                }
                match c.grading_create_session(&body) {
                    Ok(detail) => {
                        let sid = str_at(&detail, "id");
                        if sid.is_empty() {
                            let _ = tx.send(RemoteEvent::GradingError(
                                "服务端未返回批阅会话 ID".to_owned(),
                            ));
                            continue;
                        }
                        grading_session = Some(sid);
                        let _ = tx.send(RemoteEvent::GradingSession { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::GradingError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::GradingLoad { session_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未连接服务端".to_owned()));
                    continue;
                };
                match c.grading_get_session(&session_id) {
                    Ok(detail) => {
                        grading_session = Some(session_id);
                        let _ = tx.send(RemoteEvent::GradingSession { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::GradingError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::GradingJudge {
                point_id,
                status,
                awarded_score,
                note,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未连接服务端".to_owned()));
                    continue;
                };
                let Some(sid) = grading_session.clone() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未创建批阅会话".to_owned()));
                    continue;
                };
                let mut body = serde_json::Map::new();
                if let Some(st) = status.filter(|s| !s.is_empty()) {
                    body.insert("status".to_owned(), json!(st));
                }
                if let Some(score) = awarded_score {
                    body.insert("awarded_score".to_owned(), json!(score));
                }
                if let Some(n) = note.filter(|s| !s.trim().is_empty()) {
                    body.insert("note".to_owned(), json!(n));
                }
                if body.is_empty() {
                    let _ = tx.send(RemoteEvent::GradingError("没有可提交的判定字段".to_owned()));
                    continue;
                }
                match c.grading_judge_point(&sid, &point_id, &Value::Object(body)) {
                    Ok(point) => {
                        let _ = tx.send(RemoteEvent::GradingPointUpdated { point });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::GradingError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::GradingUpdate {
                recognized_text,
                summary,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未连接服务端".to_owned()));
                    continue;
                };
                let Some(sid) = grading_session.clone() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未创建批阅会话".to_owned()));
                    continue;
                };
                let mut body = serde_json::Map::new();
                if let Some(text) = recognized_text {
                    body.insert("recognized_text".to_owned(), json!(text));
                }
                if let Some(s) = summary {
                    body.insert("summary".to_owned(), s);
                }
                if body.is_empty() {
                    let _ = tx.send(RemoteEvent::GradingError("没有要更新的字段".to_owned()));
                    continue;
                }
                // PATCH 只返回会话摘要（不含采分点）：随后 GET 详情统一回传 GradingSession。
                match c
                    .grading_update_session(&sid, &Value::Object(body))
                    .and_then(|_| c.grading_get_session(&sid))
                {
                    Ok(detail) => {
                        let _ = tx.send(RemoteEvent::GradingSession { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::GradingError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::GradingFinalize => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未连接服务端".to_owned()));
                    continue;
                };
                let Some(sid) = grading_session.clone() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未创建批阅会话".to_owned()));
                    continue;
                };
                match c.grading_finalize_session(&sid) {
                    Ok(detail) => {
                        let _ = tx.send(RemoteEvent::GradingFinalized { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::GradingError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::GradingWriteback { reason } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未连接服务端".to_owned()));
                    continue;
                };
                let Some(sid) = grading_session.clone() else {
                    let _ = tx.send(RemoteEvent::GradingError("尚未创建批阅会话".to_owned()));
                    continue;
                };
                let body = reason
                    .filter(|r| !r.trim().is_empty())
                    .map(|r| json!({ "reason": r }));
                match c.grading_writeback(&sid, body.as_ref()) {
                    Ok(result) => {
                        let _ = tx.send(RemoteEvent::GradingWriteback { result });
                        refresh_echo(&tx, c);
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::GradingError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadSelectionSheets => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::SelectionSheetsError(
                        "尚未连接服务端".to_owned(),
                    ));
                    continue;
                };
                match c.selection_sheet_list(&SelectionSheetQuery {
                    limit: Some(50),
                    ..Default::default()
                }) {
                    Ok(v) => {
                        let _ = tx.send(RemoteEvent::SelectionSheets {
                            items: items_of(&v),
                        });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::SelectionSheetsError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadSelectionSheet { id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::SelectionSheetError(
                        "尚未连接服务端".to_owned(),
                    ));
                    continue;
                };
                if !safe_path_id(&id) {
                    let _ = tx.send(RemoteEvent::SelectionSheetError(
                        "选题单 ID 含非法字符，未发起请求".to_owned(),
                    ));
                    continue;
                }
                match c.selection_sheet_get(&id) {
                    Ok(detail) => {
                        let _ = tx.send(RemoteEvent::SelectionSheet { detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::SelectionSheetError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadIngest => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::IngestError("尚未连接服务端".to_owned()));
                    continue;
                };
                // 批次列表是公开读；取 updated_at 最新的一条，再读详情（含 pages + items）。
                match fetch_latest_ingest(c) {
                    Ok(detail) => {
                        let _ = tx.send(RemoteEvent::IngestBatch { detail });
                    }
                    Err(msg) => {
                        let _ = tx.send(RemoteEvent::IngestError(msg));
                    }
                }
            }
            RemoteCommand::RecognizePage { page_id } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::PageRecognizeError {
                        page_id,
                        message: "尚未连接服务端".to_owned(),
                    });
                    continue;
                };
                if !safe_path_id(&page_id) {
                    let _ = tx.send(RemoteEvent::PageRecognizeError {
                        page_id,
                        message: "页面 ID 含非法字符，未发起请求".to_owned(),
                    });
                    continue;
                }
                // 同步识别一页（Bearer；请求体可省略或为 `RecognizeRequest{recognizer?}`）。
                let path = format!("/ingest/pages/{page_id}/recognize");
                match c.post_raw::<Value, _>(&path, &json!({})) {
                    Ok(_) => {
                        let _ = tx.send(RemoteEvent::PageRecognized {
                            page_id: page_id.clone(),
                        });
                        // 识别完成后重读最近批次，页面状态（recognized/failed）与条目数随详情刷新。
                        match fetch_latest_ingest(c) {
                            Ok(detail) => {
                                let _ = tx.send(RemoteEvent::IngestBatch { detail });
                            }
                            Err(msg) => {
                                let _ = tx.send(RemoteEvent::IngestError(msg));
                            }
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PageRecognizeError {
                            page_id,
                            message: short_client_error(&e),
                        });
                    }
                }
            }
            RemoteCommand::AddSheetItem {
                sheet_id,
                question_id,
            } => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::SheetItemError("尚未连接服务端".to_owned()));
                    continue;
                };
                if !safe_path_id(&sheet_id) {
                    let _ = tx.send(RemoteEvent::SheetItemError(
                        "选题单 ID 含非法字符，未发起请求".to_owned(),
                    ));
                    continue;
                }
                if !safe_path_id(&question_id) {
                    let _ = tx.send(RemoteEvent::SheetItemError(
                        "题目 ID 含非法字符，未发起请求".to_owned(),
                    ));
                    continue;
                }
                let body = json!({ "question_id": question_id });
                match c.selection_sheet_add_item(&sheet_id, &body) {
                    Ok(detail) => {
                        let _ = tx.send(RemoteEvent::SheetItemAdded { sheet_id, detail });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::SheetItemError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::LoadBagActivity => {
                let Some(c) = client.as_ref() else {
                    continue;
                };
                let practice = c
                    .practice_list_sessions(&PracticeSessionQuery {
                        limit: Some(50),
                        ..Default::default()
                    })
                    .map(|v| items_of(&v))
                    .unwrap_or_default();
                let grading = c
                    .grading_list_sessions(&GradingSessionQuery {
                        limit: Some(50),
                        ..Default::default()
                    })
                    .map(|v| items_of(&v))
                    .unwrap_or_default();
                let _ = tx.send(RemoteEvent::BagActivity { practice, grading });
            }
            RemoteCommand::LoadPendingReviews => {
                let Some(c) = client.as_ref() else {
                    let _ = tx.send(RemoteEvent::PendingReviewsError(
                        "尚未连接服务端".to_owned(),
                    ));
                    continue;
                };
                match c.list_pending_reviews(&PendingQuery {
                    include_meta: Some(true),
                    limit: Some(50),
                    ..Default::default()
                }) {
                    Ok(page) => {
                        let _ = tx.send(RemoteEvent::PendingReviews { items: page.items });
                    }
                    Err(e) => {
                        let _ = tx.send(RemoteEvent::PendingReviewsError(short_client_error(&e)));
                    }
                }
            }
            RemoteCommand::DecideReview {
                target_type,
                target_id,
                decision,
            } => match c_decide(client.as_ref(), &target_type, &target_id, &decision) {
                Ok(result) => {
                    let _ = tx.send(RemoteEvent::ReviewDecided {
                        result,
                        target_type,
                        target_id,
                        decision,
                    });
                }
                Err((message, code, status)) => {
                    let _ = tx.send(RemoteEvent::ReviewDecideError {
                        message,
                        code,
                        status,
                        target_type,
                        target_id,
                    });
                }
            },
            // AI 命令由 `RemoteHandle::send` 分流到独立 AI 线程，不会进入本通道。
            RemoteCommand::ConfigureAi { .. } | RemoteCommand::AskAi { .. } => {}
        }
    }
}

/// AI 线程命令。
enum AiCommand {
    /// 设置或清空当前 AI 配置。
    Configure { config: Option<AiConfig> },
    /// 发起一次对话（阻塞直到回复/超时/错误）。
    Ask { messages: Vec<AiMessage> },
}

/// AI 线程事件。
enum AiEvent {
    /// 回复成功。
    Reply { text: String, model: String },
    /// 失败（已截断；密钥原文由 UI 线程擦除）。
    Error(String),
}

/// AI 调用的脱敏错误文案：HTTP 错误只显示状态码与错误码（不回显服务端 `message` 原文，
/// 防止上游把密钥/片段带进 UI）；解析失败只给状态码；超时/网络/配置用固定短句。
fn ai_error_text(err: &q1_core::ClientError) -> String {
    use q1_core::ClientError;
    match err {
        ClientError::Api(body) => {
            format!("AI 接口返回 HTTP {}（{}）", body.status, body.code)
        }
        ClientError::Timeout { message } => format!("AI 请求超时：{message}"),
        ClientError::Network { message } => format!("AI 网络错误：{message}"),
        ClientError::Decode { status, .. } => {
            format!("AI 接口响应格式不符合预期（HTTP {status}）")
        }
        ClientError::InvalidRequest { message } | ClientError::Config { message } => {
            format!("AI 配置/请求无效：{message}")
        }
    }
}

/// 独立的 AI 线程：阻塞调用 `AiConfig::chat`，不阻塞服务端连接线程。
fn ai_worker(rx: Receiver<AiCommand>, tx: Sender<AiEvent>) {
    let mut config: Option<AiConfig> = None;
    while let Ok(cmd) = rx.recv() {
        match cmd {
            AiCommand::Configure { config: c } => config = c,
            AiCommand::Ask { messages } => {
                let Some(cfg) = config.clone() else {
                    let _ = tx.send(AiEvent::Error(
                        "尚未配置 AI 接口（不预置任何服务商与密钥）".to_owned(),
                    ));
                    continue;
                };
                match cfg.chat(&messages) {
                    Ok(reply) => {
                        let _ = tx.send(AiEvent::Reply {
                            text: reply.content,
                            model: reply.model,
                        });
                    }
                    Err(err) => {
                        let _ = tx.send(AiEvent::Error(short_error(&ai_error_text(&err))));
                    }
                }
            }
        }
    }
}

/// 后台线程句柄：发送命令 + 轮询事件；被丢弃后命令通道关闭，两个线程自然退出。
pub struct RemoteHandle {
    tx: Sender<RemoteCommand>,
    rx: Receiver<RemoteEvent>,
    ai_tx: Sender<AiCommand>,
    ai_rx: Receiver<AiEvent>,
}

impl RemoteHandle {
    /// 启动服务端连接线程与独立 AI 线程。
    pub fn spawn() -> Option<Self> {
        let (tx_cmd, rx_cmd) = mpsc::channel::<RemoteCommand>();
        let (tx_evt, rx_evt) = mpsc::channel::<RemoteEvent>();
        std::thread::Builder::new()
            .name("q1-remote".to_owned())
            .spawn(move || worker(rx_cmd, tx_evt))
            .ok()?;
        let (ai_tx, rx_ai_cmd) = mpsc::channel::<AiCommand>();
        let (ai_tx_evt, rx_ai_evt) = mpsc::channel::<AiEvent>();
        if std::thread::Builder::new()
            .name("q1-ai".to_owned())
            .spawn(move || ai_worker(rx_ai_cmd, ai_tx_evt))
            .is_err()
        {
            return None;
        }
        Some(Self {
            tx: tx_cmd,
            rx: rx_evt,
            ai_tx,
            ai_rx: rx_ai_evt,
        })
    }

    /// 发送命令；线程已退出时返回 false。AI 命令分流到独立 AI 线程。
    pub fn send(&self, cmd: RemoteCommand) -> bool {
        match cmd {
            RemoteCommand::ConfigureAi { config } => {
                self.ai_tx.send(AiCommand::Configure { config }).is_ok()
            }
            RemoteCommand::AskAi { messages } => {
                self.ai_tx.send(AiCommand::Ask { messages }).is_ok()
            }
            other => self.tx.send(other).is_ok(),
        }
    }

    /// 取走当前已到达的全部事件（非阻塞；含 AI 线程事件）。
    pub fn poll(&self) -> Vec<RemoteEvent> {
        let mut out = Vec::new();
        while let Ok(event) = self.rx.try_recv() {
            out.push(event);
        }
        while let Ok(event) = self.ai_rx.try_recv() {
            out.push(match event {
                AiEvent::Reply { text, model } => RemoteEvent::AiReply { text, model },
                AiEvent::Error(msg) => RemoteEvent::AiError(msg),
            });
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
    fn echo_total_prefers_summary_total() {
        let summary = json!({"total": 7, "to_redo": 2});
        assert_eq!(echo_total(Some(&summary), 3), 7);
        assert_eq!(echo_total(Some(&json!({})), 3), 3);
        assert_eq!(echo_total(None, 0), 0);
    }

    #[test]
    fn fmt_score_strips_trailing_zeros() {
        assert_eq!(fmt_score(2.0), "2");
        assert_eq!(fmt_score(2.5), "2.5");
        assert_eq!(fmt_score(1.25), "1.25");
        assert_eq!(fmt_score(0.0), "0");
        assert_eq!(fmt_score(f64::NAN), "0");
    }

    #[test]
    fn parse_grading_session_reads_points_and_summary() {
        let v = json!({
            "id": "gs_1",
            "question_id": "q_1",
            "rubric_id": null,
            "asset_id": null,
            "recognized_text": "自编答卷文本",
            "status": "draft",
            "has_rubric": true,
            "score": null,
            "full_score": 3.0,
            "summary": {
                "error_categories": ["概念不清", "表达不规范"],
                "nonstandard_points": ["单位漏写"],
                "suggested_solution": "建议写法示例",
                "comment": "短评"
            },
            "echo_item_id": null,
            "writeback_at": null,
            "points": [
                {"id": "gp_1", "point_id": "sp_1", "order": 1, "name": "写出动量守恒式",
                 "max_score": 2.0, "awarded_score": null, "status": "pending",
                 "note": null, "basis": null},
                {"id": "gp_2", "point_id": "sp_2", "order": 2, "name": "标明正方向",
                 "max_score": 1.0, "awarded_score": 1.0, "status": "hit",
                 "note": "好", "basis": "细则第 2 点"}
            ]
        });
        let gs = parse_grading_session(&v).expect("grading session");
        assert_eq!(gs.id, "gs_1");
        assert_eq!(gs.question_id, "q_1");
        assert_eq!(gs.status, "draft");
        assert!(gs.has_rubric);
        assert_eq!(gs.score, None);
        assert_eq!(gs.full_score, Some(3.0));
        assert_eq!(gs.recognized_text, "自编答卷文本");
        assert_eq!(gs.error_categories, vec!["概念不清", "表达不规范"]);
        assert_eq!(gs.nonstandard_points, vec!["单位漏写"]);
        assert_eq!(gs.suggested_solution, "建议写法示例");
        assert_eq!(gs.comment, "短评");
        assert_eq!(gs.points.len(), 2);
        assert_eq!(gs.points[0].status, "pending");
        assert_eq!(gs.points[0].awarded_score, None);
        assert_eq!(gs.points[1].max_score, 1.0);
        assert_eq!(gs.points[1].awarded_score, Some(1.0));
        assert_eq!(gs.points[1].note, "好");
        assert!(parse_grading_session(&json!({"points": []})).is_none());
        // 缺字段容错：status 回退 pending，分数回退 0。
        let p = parse_grading_point(&json!({"id": "gp_x"})).expect("point");
        assert_eq!(p.status, "pending");
        assert_eq!(p.max_score, 0.0);
        // 无细则会话：points 为空、full_score=null。
        let bare = parse_grading_session(&json!({"id": "gs_2", "has_rubric": false, "points": []}))
            .expect("bare");
        assert!(!bare.has_rubric);
        assert!(bare.points.is_empty());
        assert_eq!(bare.status, "draft");
    }

    #[test]
    fn parse_practice_session_and_summary() {
        let detail = json!({
            "id": "ps_1",
            "mode": "warmup",
            "title": "热身小练",
            "question_ids": ["q_1", "q_2"],
            "status": "active",
            "questions": [
                {"id": "q_1", "subject": "physics", "question_form": "choice",
                 "stem": {"text": "自编题干一", "latex": [], "figure_refs": []},
                 "options": [{"key": "A", "content": "选项甲"}, {"key": "B", "content": "选项乙"}],
                 "difficulty": "easy", "knowledge_points": [], "question_types": [], "status": "approved"},
                {"id": "q_2", "subject": "physics", "question_form": "solution",
                 "stem": {"text": "自编题干二", "latex": [], "figure_refs": []},
                 "options": [], "difficulty": "medium", "knowledge_points": [], "question_types": [], "status": "approved"}
            ],
            "answers": [
                {"id": "pa_1", "session_id": "ps_1", "question_id": "q_1", "answer": "A",
                 "is_correct": true, "submitted_at": "2027-01-01T00:00:00Z", "order": 1}
            ]
        });
        let ps = parse_practice_session(&detail).expect("practice session");
        assert_eq!(ps.id, "ps_1");
        assert_eq!(ps.title, "热身小练");
        assert_eq!(ps.questions.len(), 2);
        assert_eq!(ps.questions[0].stem, "自编题干一");
        assert_eq!(ps.questions[0].options.len(), 2);
        assert_eq!(ps.questions[0].options[0].0, "A");
        assert_eq!(ps.questions[0].options[0].1, "选项甲");
        assert!(ps.questions[1].options.is_empty());
        assert_eq!(ps.answers.len(), 1);
        assert_eq!(ps.answers[0].answer, json!("A"));
        assert_eq!(ps.answers[0].is_correct, Some(true));
        assert!(parse_practice_session(&json!({"questions": []})).is_none());

        let summary = json!({
            "summary": {
                "session_id": "ps_1", "status": "finished", "total": 5, "answered": 4,
                "correct": 2, "wrong": 1, "pending": 1, "unanswered": 1,
                "score": 2.0, "max_score": 5.0, "accuracy": 0.6667,
                "started_at": "", "finished_at": "", "duration_seconds": 95
            },
            "session": {"id": "ps_1"}
        });
        let s = parse_practice_summary(&summary).expect("summary");
        assert_eq!(s.total, 5);
        assert_eq!(s.answered, 4);
        assert_eq!(s.correct, 2);
        assert_eq!(s.wrong, 1);
        assert_eq!(s.pending, 1);
        assert_eq!(s.unanswered, 1);
        assert_eq!(s.score, 2.0);
        assert_eq!(s.max_score, 5.0);
        assert_eq!(s.duration_seconds, 95);
        assert!((s.accuracy.unwrap() - 0.6667).abs() < 1e-9);
        assert!(parse_practice_summary(&json!({"status": "finished"})).is_none());
    }

    #[test]
    fn question_pick_and_title() {
        let qs = vec![
            json!({"id": "q_draft", "status": "draft", "stem": {"text": "草稿题"}}),
            json!({"id": "q_ok", "status": "approved", "stem": {"text": "自编：  光滑水平面上  A 撞 B"}}),
            json!({"id": "q_ok2", "status": "approved", "stem": {"text": "第二题"}}),
        ];
        assert_eq!(pick_question_id(&qs).as_deref(), Some("q_ok"));
        assert_eq!(question_title(&qs[1]), "自编： 光滑水平面上 A 撞 B");
        assert_eq!(pick_question_id(&[]), None);
        // 无 approved 时退回第一道有 id 的题；无题干回退题号。
        let fallback = vec![json!({"id": "q_x", "status": "draft"})];
        assert_eq!(pick_question_id(&fallback).as_deref(), Some("q_x"));
        assert_eq!(question_title(&fallback[0]), "q_x");
        // 长题干截短加省略号。
        let long = json!({"id": "q_long", "stem": {"text": "题".repeat(60)}});
        let title = question_title(&long);
        assert_eq!(title.chars().count(), 27);
        assert!(title.ends_with('…'));
    }

    #[test]
    fn ai_error_text_hides_server_message_and_keeps_code() {
        let api_err = q1_core::ClientError::api(
            401,
            "invalid_api_key",
            "Incorrect API key provided: sk-secret-value",
            json!({}),
        );
        let text = ai_error_text(&api_err);
        assert_eq!(text, "AI 接口返回 HTTP 401（invalid_api_key）");
        assert!(!text.contains("Incorrect"), "{text}");
        assert!(!text.contains("sk-secret-value"), "{text}");

        let timeout = q1_core::ClientError::timeout("AI 接口在 60 秒内未响应");
        let t = ai_error_text(&timeout);
        assert!(t.contains("超时") && t.contains("60"), "{t}");

        let net = q1_core::ClientError::network("无法连接 AI 接口（请检查地址与网络）");
        let n = ai_error_text(&net);
        assert!(n.contains("无法连接 AI 接口"), "{n}");

        let decode = q1_core::ClientError::decode(200, "AI 接口响应缺少 choices");
        assert_eq!(
            ai_error_text(&decode),
            "AI 接口响应格式不符合预期（HTTP 200）"
        );

        let cfg = q1_core::ClientError::config("请填写模型名");
        assert!(ai_error_text(&cfg).contains("请填写模型名"));
    }

    fn question_type_json() -> Value {
        json!({
            "id": "qt_1",
            "name": "碰撞中的动量守恒",
            "subject": "physics",
            "applicable_forms": ["choice", "solution"],
            "knowledge_points": ["动量守恒"],
            "thinking_methods": ["守恒思想", "模型建构"],
            "question_signals": ["作用时间极短", "只给初末速度或求共同速度"],
            "similarity_points": {
                "stem_structure": "两物体相互作用",
                "known_asked": "已知初速度求共同速度",
                "key_conditions": "系统合外力为零",
                "asking_style": "求速度或判断方向",
                "common_traps": ["漏判地面摩擦", "不规定正方向"]
            },
            "solution_flow": [
                {"step": 1, "action": "选系统", "basis": "内力成对出现", "pitfall": null},
                {"step": 2, "action": "判外力、定正向", "basis": "合外力为零", "pitfall": "漏判地面摩擦"}
            ],
            "pitfalls_and_norms": {
                "common_mistakes": ["把内力远大于外力当成合外力为零", "只写数值不写单位"],
                "normative_requirements": ["写明正方向", "写全单位与方向"]
            },
            "difficulty_range": {"min": "basic", "max": "medium"},
            "exam_frequency": "high",
            "typical_question_ids": ["q_demo01", "q_demo03"],
            "status": "approved",
            "version": 2,
            "sources": ["A 级"],
            "ai_info": {
                "generated": true, "model": "demo-writer", "prompt_version": "demo-v1",
                "generated_at": "2027-01-01T00:00:00Z", "validated": true, "notes": "示例"
            },
            "created_at": "2027-01-01T00:00:00Z",
            "updated_at": "2027-01-01T01:00:00Z"
        })
    }

    #[test]
    fn parse_question_type_reads_all_19_fields() {
        let qt = parse_question_type(&question_type_json()).expect("question type");
        assert_eq!(qt.id, "qt_1");
        assert_eq!(qt.name, "碰撞中的动量守恒");
        assert_eq!(qt.subject, "physics");
        assert_eq!(qt.applicable_forms, vec!["choice", "solution"]);
        assert_eq!(qt.knowledge_points, vec!["动量守恒"]);
        assert_eq!(qt.thinking_methods, vec!["守恒思想", "模型建构"]);
        assert_eq!(qt.question_signals.len(), 2);
        assert_eq!(qt.stem_structure, "两物体相互作用");
        assert_eq!(qt.known_asked, "已知初速度求共同速度");
        assert_eq!(qt.key_conditions, "系统合外力为零");
        assert_eq!(qt.asking_style, "求速度或判断方向");
        assert_eq!(qt.common_traps, vec!["漏判地面摩擦", "不规定正方向"]);
        assert_eq!(qt.solution_flow.len(), 2);
        assert_eq!(qt.solution_flow[0].step, 1);
        assert_eq!(qt.solution_flow[0].action, "选系统");
        assert_eq!(qt.solution_flow[0].basis, "内力成对出现");
        assert_eq!(qt.solution_flow[0].pitfall, None);
        assert_eq!(qt.solution_flow[1].pitfall.as_deref(), Some("漏判地面摩擦"));
        assert_eq!(qt.common_mistakes.len(), 2);
        assert_eq!(
            qt.normative_requirements,
            vec!["写明正方向", "写全单位与方向"]
        );
        assert_eq!(qt.difficulty_min, "basic");
        assert_eq!(qt.difficulty_max, "medium");
        assert_eq!(qt.exam_frequency, "high");
        assert_eq!(qt.typical_question_ids, vec!["q_demo01", "q_demo03"]);
        assert_eq!(qt.status, "approved");
        assert_eq!(qt.version, 2);
        assert_eq!(qt.sources, vec!["A 级"]);
        assert!(qt.ai_generated);
        assert_eq!(qt.ai_model, "demo-writer");
        assert_eq!(qt.ai_prompt_version, "demo-v1");
        assert_eq!(qt.ai_validated, Some(true));
        assert_eq!(qt.ai_notes, "示例");
        assert_eq!(qt.created_at, "2027-01-01T00:00:00Z");
        assert_eq!(qt.updated_at, "2027-01-01T01:00:00Z");
    }

    #[test]
    fn parse_question_type_tolerates_missing_and_bad_fields() {
        // 缺 id / name → None。
        assert!(parse_question_type(&json!({"name": "x"})).is_none());
        assert!(parse_question_type(&json!({"id": "qt_x"})).is_none());
        assert!(parse_question_type(&json!("nope")).is_none());
        // 只给 id/name：其余给默认，不 panic。
        let bare = parse_question_type(&json!({"id": "qt_bare", "name": "空卡"})).expect("bare");
        assert_eq!(bare.id, "qt_bare");
        assert!(bare.knowledge_points.is_empty());
        assert!(bare.solution_flow.is_empty());
        assert!(bare.typical_question_ids.is_empty());
        assert!(!bare.ai_generated);
        assert_eq!(bare.ai_validated, None);
        assert_eq!(bare.version, 1);
        assert_eq!(bare.status, "");
        // 流程里缺 action 的坏步骤被忽略；非字符串条目被过滤。
        let partial = json!({
            "id": "qt_p", "name": "部分卡",
            "question_signals": ["有效", 3, "", "  "],
            "solution_flow": [{"step": 1, "action": ""}, {"step": 2, "action": "列式", "basis": "守恒"}]
        });
        let p = parse_question_type(&partial).expect("partial");
        assert_eq!(p.question_signals, vec!["有效"]);
        assert_eq!(p.solution_flow.len(), 1);
        assert_eq!(p.solution_flow[0].action, "列式");
        assert_eq!(p.solution_flow[0].pitfall, None);
    }

    #[test]
    fn parse_echo_item_is_tolerant_and_clamps_stage() {
        let e = parse_echo_item(&json!({
            "id": "ei_1", "question_id": "q_1", "source": "practice", "stage": 3,
            "status": "doing", "reason": "漏判地面摩擦", "updated_at": "2026-12-30T22:00:00Z"
        }))
        .expect("echo item");
        assert_eq!(e.id, "ei_1");
        assert_eq!(e.question_id, "q_1");
        assert_eq!(e.source, "practice");
        assert_eq!(e.stage, 3);
        assert_eq!(e.status, "doing");
        assert_eq!(e.reason, "漏判地面摩擦");
        assert_eq!(e.updated_at, "2026-12-30T22:00:00Z");
        // 缺 id / question_id → None；缺可选字段 → 默认；stage 越界 → 夹到 1..=4。
        assert!(parse_echo_item(&json!({"id": "ei_x"})).is_none());
        assert!(parse_echo_item(&json!({"question_id": "q_x"})).is_none());
        let bare = parse_echo_item(&json!({"id": "ei_2", "question_id": "q_2", "stage": 99}))
            .expect("bare");
        assert_eq!(bare.source, "manual");
        assert_eq!(bare.status, "pending");
        assert_eq!(bare.stage, 4);
        assert!(bare.reason.is_empty());
        let low =
            parse_echo_item(&json!({"id": "ei_3", "question_id": "q_3", "stage": 0})).expect("low");
        assert_eq!(low.stage, 1);
        let list = parse_echo_items(&[
            json!({"id": "ei_a", "question_id": "q_a"}),
            json!({"id": "bad"}),
            json!({"id": "ei_b", "question_id": "q_b", "stage": 2, "status": "mastered"}),
        ]);
        assert_eq!(list.len(), 2);
        assert_eq!(list[1].status, "mastered");
    }

    // ---- P2 解析：选题单（M-13）/ 录入批次（M-17）/ 待审（M-18）----

    #[test]
    fn parse_sheet_detail_reads_items_and_tolerates_bad_input() {
        let v = json!({
            "id": "sheet_1", "title": "动量守恒 · 周末小卷", "status": "draft",
            "item_count": 2, "updated_at": "2026-12-31T22:00:00Z",
            "items": [
                {"question_id": "q_1", "order": 1, "added_at": "",
                 "question": {"id": "q_1", "subject": "physics", "question_form": "choice",
                              "difficulty": "basic", "status": "approved",
                              "stem": {"text": "光滑水平面上   A 撞 B", "latex": [], "figure_refs": []},
                              "estimated_score": 3.0}},
                {"question_id": "q_2", "order": 2, "added_at": "",
                 "question": {"id": "q_2", "subject": "physics", "question_form": "solution",
                              "difficulty": "medium", "status": "approved",
                              "stem": {"text": "自编题干二"}, "estimated_score": 8.5}},
                {"order": 3, "question": {"id": "q_3", "question_form": "experiment"}},
                {"question_id": "q_no_question"},
                "not-an-object"
            ]
        });
        let d = parse_sheet_detail(&v).expect("sheet detail");
        assert_eq!(d.id, "sheet_1");
        assert_eq!(d.title, "动量守恒 · 周末小卷");
        assert_eq!(d.status, "draft");
        assert_eq!(d.item_count, 2);
        assert_eq!(
            d.items.len(),
            3,
            "缺 question 与坏条目被跳过；缺 question_id 时回退 question.id"
        );
        assert_eq!(d.items[0].order, 1);
        assert_eq!(d.items[0].form, "choice");
        assert_eq!(d.items[0].difficulty, "basic");
        assert_eq!(d.items[0].stem, "光滑水平面上 A 撞 B", "题干空白被压缩");
        assert_eq!(d.items[0].estimated_score, 3.0);
        assert_eq!(d.items[1].estimated_score, 8.5);
        assert_eq!(d.items[2].question_id, "q_3");
        assert_eq!(d.items[2].form, "experiment");
        assert_eq!(d.items[2].estimated_score, 0.0, "缺 estimated_score → 0");
        assert!((d.total_score() - 11.5).abs() < 1e-9);
        let counts = d.difficulty_counts();
        assert_eq!(counts.len(), 2, "q_3 缺 difficulty 不参与难度分布");
        assert!(counts.contains(&("basic".to_owned(), 1)));
        assert!(counts.contains(&("medium".to_owned(), 1)));

        // 缺 id → None；无 items → 空；非对象 → None；title 缺失回退。
        assert!(parse_sheet_detail(&json!({"title": "x"})).is_none());
        assert!(parse_sheet_detail(&json!("nope")).is_none());
        let bare = parse_sheet_detail(&json!({"id": "sheet_x"})).expect("bare");
        assert_eq!(bare.title, "未命名选题单");
        assert_eq!(bare.item_count, 0);
        assert!(bare.items.is_empty());
        assert_eq!(bare.total_score(), 0.0);
        assert!(bare.difficulty_counts().is_empty());
    }

    #[test]
    fn parse_ingest_batch_counts_items_per_page_and_clamps() {
        let v = json!({
            "id": "batch_1", "title": "周末错题整理", "subject": "physics", "status": "open",
            "updated_at": "2026-12-31T10:00:00Z",
            "pages": [
                {"id": "pg_2", "batch_id": "batch_1", "asset_id": "asset_2", "page_no": 2,
                 "status": "failed", "recognizer": "mock", "job_id": null,
                 "error": "RECOGNITION_FAILED", "version": 1},
                {"id": "pg_1", "batch_id": "batch_1", "asset_id": "asset_1", "page_no": 1,
                 "status": "recognized", "recognizer": "mock", "job_id": null,
                 "error": null, "version": 1},
                {"id": "", "page_no": 3, "status": "uploaded"},
                "bad"
            ],
            "items": [
                {"id": "it_1", "page_id": "pg_1"},
                {"id": "it_2", "page_id": "pg_1"},
                {"id": "it_3", "page_id": "pg_2"},
                {"id": "it_4", "page_id": null}
            ]
        });
        let b = parse_ingest_batch(&v).expect("batch");
        assert_eq!(b.id, "batch_1");
        assert_eq!(b.title, "周末错题整理");
        assert_eq!(b.pages.len(), 2, "空 id 页与坏条目被跳过");
        assert_eq!(b.pages[0].page_no, 1, "按 page_no 升序");
        assert_eq!(b.pages[0].status, "recognized");
        assert_eq!(b.pages[0].item_count, 2);
        assert_eq!(b.pages[0].error, None);
        assert_eq!(b.pages[0].recognizer, "mock");
        assert_eq!(b.pages[1].page_no, 2);
        assert_eq!(b.pages[1].status, "failed");
        assert_eq!(b.pages[1].error.as_deref(), Some("RECOGNITION_FAILED"));
        assert_eq!(b.pages[1].item_count, 1);
        assert_eq!(b.item_count, 4);

        assert!(parse_ingest_batch(&json!({"title": "x"})).is_none());
        assert!(parse_ingest_batch(&json!(42)).is_none());
        let bare = parse_ingest_batch(&json!({"id": "batch_x"})).expect("bare");
        assert!(bare.pages.is_empty());
        assert_eq!(bare.item_count, 0);
        assert!(bare.title.is_empty());
    }

    #[test]
    fn parse_pending_review_reads_meta_and_tolerates_partial() {
        let items = vec![
            json!({"target_type": "question", "target_id": "q_1", "status": "pending_review",
                   "version": 2, "updated_at": "2026-12-31T22:10:00Z",
                   "title": "自编标题", "summary": "自编摘要"}),
            json!({"target_type": "rubric", "target_id": "rb_1", "version": 1}),
            json!({"target_type": "question"}),
            json!({"target_id": "q_2"}),
            json!("bad"),
        ];
        let parsed = parse_pending_reviews(&items);
        assert_eq!(parsed.len(), 2);
        assert_eq!(parsed[0].target_type, "question");
        assert_eq!(parsed[0].target_id, "q_1");
        assert_eq!(parsed[0].status, "pending_review");
        assert_eq!(parsed[0].version, 2);
        assert_eq!(parsed[0].updated_at, "2026-12-31T22:10:00Z");
        assert_eq!(parsed[0].title.as_deref(), Some("自编标题"));
        assert_eq!(parsed[0].summary.as_deref(), Some("自编摘要"));
        assert_eq!(parsed[0].submitter, None, "pending 不返回提交人");
        // 缺 status → 回退 pending_review；缺 updated_at → 空；title/summary → None。
        assert_eq!(parsed[1].status, "pending_review");
        assert_eq!(parsed[1].updated_at, "");
        assert_eq!(parsed[1].title, None);
        assert_eq!(parsed[1].summary, None);
        // 空字符串的 title/summary 视为 None（不显示空摘要）。
        // S3 提交人字段：`submitted_by`（用户 id）与 `submitted_by_name`（显示名）都能解析。
        let blank = parse_pending_review(&json!({"target_type": "source", "target_id": "s_1",
            "title": "  ", "summary": "", "submitted_by": "usr_9",
            "submitted_by_name": " 小光 "}))
        .expect("blank");
        assert!(blank.title.is_none());
        assert!(blank.summary.is_none());
        assert_eq!(blank.submitter.as_deref(), Some("usr_9"));
        assert_eq!(blank.submitter_name.as_deref(), Some("小光"));
        // 缺提交人字段（旧版服务端 / 未附带）：两者均 None → UI 走「点击后 403 再置灰」的兼容路径。
        let no_submitter =
            parse_pending_review(&json!({"target_type": "question", "target_id": "q_9"}))
                .expect("no submitter");
        assert_eq!(no_submitter.submitter, None);
        assert_eq!(no_submitter.submitter_name, None);
        assert!(parse_pending_reviews(&[]).is_empty());
    }

    #[test]
    fn safe_path_id_rejects_traversal_and_long_ids() {
        assert!(safe_path_id("sheet_1"));
        assert!(safe_path_id("q_2b7e-c09f.v2"));
        assert!(!safe_path_id(""));
        assert!(!safe_path_id("."));
        assert!(!safe_path_id(".."));
        assert!(!safe_path_id("a/b"));
        assert!(!safe_path_id("a b"));
        assert!(!safe_path_id("a?x=1"));
        assert!(!safe_path_id(&"x".repeat(129)));
        assert!(safe_path_id(&"x".repeat(128)));
    }
}
