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
    ApiClient, EchoItemQuery, KnowledgeEdgeQuery, KnowledgeNodeQuery, LoginRequest,
    NewQuestionTypeQuery, RegisterRequest, SelectionSheetQuery, User,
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
            RemoteStatus::Offline => "未连接 · 当前为演示数据".to_owned(),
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
}
