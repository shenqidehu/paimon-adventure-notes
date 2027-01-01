//! 服务端 API 客户端（阻塞式，`reqwest` + rustls，不启动异步运行时）。
//!
//! 契约来源：`shared/openapi/q1-server-v1.yaml`（前缀 `/api/v1`，统一错误体
//! `{"error":{"code","message","details"}}`）。已覆盖：
//! health、capabilities、auth（注册/登录/退出/当前用户，实际路径 `/auth/*`）、
//! questions 列表/详情、knowledge-nodes/edges 列表/详情、reviews/pending、rubrics 列表/详情、
//! question-types 列表/详情、teaching-paths 列表/详情。
//!
//! 设计取舍（S3-B MVP）：
//! - 除少量核心结构（`Health`、`Capabilities`、`User`、`Session`、分页 `Page<T>`）外，
//!   内容实体用 `serde_json::Value` 承载，避免为全部契约手写巨量结构；后续按页面需要再逐步类型化；
//! - 接受 `AppConfig`：base URL 默认 [`crate::DEFAULT_LOCAL_BASE_URL`]，可配置；每次请求超时；
//! - 不自动跟随重定向（避免 Bearer 被带到其他位置，3xx 按非 2xx 错误处理）；
//! - `ApiClient` 的 `Debug` 只显示 base URL、超时与是否已认证；不显示令牌或请求头；
//! - 传输错误只保留脱敏后的分类说明（超时/连接失败/其他），不带请求头。

use std::fmt;

use reqwest::blocking::{Client as HttpClient, RequestBuilder, Response};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::USER_AGENT;
use crate::config::AppConfig;
use crate::error::{ClientError, parse_api_error};
use crate::token::SessionToken;

/// `GET /api/v1/health` 响应。
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Health {
    /// 服务状态（正常为 `"ok"`）。
    pub status: String,
    /// 服务端版本号。
    pub version: String,
}

/// `GET /api/v1/capabilities` 响应。
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Capabilities {
    /// 实例角色（`official` / `self_hosted` 等）。
    pub instance_role: String,
    /// 是否允许推送主库（自建实例恒为 false）。
    pub upstream_publish: bool,
    /// 真实已实现的能力列表。
    #[serde(default)]
    pub features: Vec<String>,
}

/// `UserOut`：用户公开表示（不含密码哈希）。
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct User {
    /// 用户 ID。
    pub id: String,
    /// 用户名。
    pub username: String,
    /// 角色（`admin` / `member`）。
    pub role: String,
    /// 显示名（可为 null）。
    #[serde(default)]
    pub display_name: Option<String>,
    /// 创建时间（UTC 毫秒字符串）。
    pub created_at: String,
}

/// `SessionOut`：登录成功响应。`token` 的 `Debug` 输出脱敏；本类型不实现 `Serialize`。
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Session {
    /// 明文会话令牌（只在登录响应中出现一次；请交给 `TokenStore` 保存）。
    pub token: SessionToken,
    /// 令牌类型，恒为 `"bearer"`。
    #[serde(default = "default_token_type")]
    pub token_type: String,
    /// 过期时间（UTC 毫秒字符串）。
    pub expires_at: String,
    /// 当前用户。
    pub user: User,
}

fn default_token_type() -> String {
    "bearer".to_string()
}

/// `POST /api/v1/auth/register` 请求体。`Debug` 中密码脱敏。
#[derive(Clone, Serialize)]
pub struct RegisterRequest {
    /// 用户名（3..64，`^[A-Za-z0-9_.-]+$`）。
    pub username: String,
    /// 密码（8..128）。`Debug` 始终显示 `<redacted>`。
    pub password: String,
    /// 可选显示名（≤100）。
    #[serde(skip_serializing_if = "Option::is_none")]
    pub display_name: Option<String>,
}

impl RegisterRequest {
    /// 构造注册请求（无显示名）。
    pub fn new(username: impl Into<String>, password: impl Into<String>) -> Self {
        Self {
            username: username.into(),
            password: password.into(),
            display_name: None,
        }
    }

    /// 设置显示名。
    pub fn with_display_name(mut self, display_name: impl Into<String>) -> Self {
        self.display_name = Some(display_name.into());
        self
    }
}

impl fmt::Debug for RegisterRequest {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("RegisterRequest")
            .field("username", &self.username)
            .field("password", &"<redacted>")
            .field("display_name", &self.display_name)
            .finish()
    }
}

/// `POST /api/v1/auth/login` 请求体。`Debug` 中密码脱敏。
#[derive(Clone, Serialize)]
pub struct LoginRequest {
    /// 用户名。
    pub username: String,
    /// 密码（1..128）。`Debug` 始终显示 `<redacted>`。
    pub password: String,
}

impl LoginRequest {
    /// 构造登录请求。
    pub fn new(username: impl Into<String>, password: impl Into<String>) -> Self {
        Self {
            username: username.into(),
            password: password.into(),
        }
    }
}

impl fmt::Debug for LoginRequest {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("LoginRequest")
            .field("username", &self.username)
            .field("password", &"<redacted>")
            .finish()
    }
}

/// 游标分页响应（`{"items":[...],"next_cursor":null|string}`）。
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Page<T> {
    /// 当前页条目。
    #[serde(default)]
    pub items: Vec<T>,
    /// 下一页游标；null 表示已到末页。
    #[serde(default)]
    pub next_cursor: Option<String>,
}

macro_rules! query_struct {
    (
        $(#[$meta:meta])*
        pub struct $name:ident {
            $(
                $(#[$field_meta:meta])*
                pub $field:ident : $ty:ty
            ),* $(,)?
        }
    ) => {
        $(#[$meta])*
        #[derive(Debug, Clone, Default, Serialize)]
        pub struct $name {
            $(
                $(#[$field_meta])*
                #[serde(skip_serializing_if = "Option::is_none")]
                pub $field: $ty
            ),*
        }
    };
}

query_struct! {
    /// `GET /api/v1/questions` 查询参数（字段名与契约一致，均为可选）。
    pub struct QuestionQuery {
        /// 学科。
        pub subject: Option<String>,
        /// 作答形式。
        pub question_form: Option<String>,
        /// 难度标签。
        pub difficulty: Option<String>,
        /// 审核状态。
        pub status: Option<String>,
        /// 归属。
        pub ownership: Option<String>,
        /// 知识点 ID（数组精确包含）。
        pub knowledge_point: Option<String>,
        /// 内容哈希（64 位小写十六进制）。
        pub content_hash: Option<String>,
        /// 变式父题 ID。
        pub parent_id: Option<String>,
        /// 变式类型。
        pub variation_type: Option<String>,
        /// 每页条数（1..200，默认 50）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/knowledge-nodes` 查询参数。
    pub struct KnowledgeNodeQuery {
        /// 学科。
        pub subject: Option<String>,
        /// 学段。
        pub stage: Option<String>,
        /// 节点类型。
        pub node_type: Option<String>,
        /// 教学路径标记。
        pub teaching_path: Option<String>,
        /// 审核状态。
        pub status: Option<String>,
        /// 父节点 ID。
        pub parent_id: Option<String>,
        /// 只返回根节点（不能与 `parent_id` 同时给出）。
        pub root_only: Option<bool>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/knowledge-edges` 查询参数。
    pub struct KnowledgeEdgeQuery {
        /// 起点节点 ID。
        pub from_node_id: Option<String>,
        /// 终点节点 ID。
        pub to_node_id: Option<String>,
        /// 关系类型。
        pub relation_type: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/reviews/pending` 查询参数。
    pub struct PendingQuery {
        /// 按对象类型过滤（如 `question`、`rubric`；可选 5 类可审核对象）。
        pub target_type: Option<String>,
        /// 是否附带 `title` / `summary` 摘要字段（服务端 S3 新增；默认 false 保持旧响应结构）。
        pub include_meta: Option<bool>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/rubrics` 查询参数。
    pub struct RubricQuery {
        /// 按题目 ID 精确过滤。
        pub question_id: Option<String>,
        /// 审核状态（6 项枚举）。
        pub status: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/question-types` 查询参数。
    pub struct QuestionTypeQuery {
        /// 审核状态（6 项枚举）。
        pub status: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/teaching-paths` 查询参数。
    pub struct TeachingPathQuery {
        /// 学科。
        pub subject: Option<String>,
        /// 学段。
        pub stage: Option<String>,
        /// 配置状态。
        pub status: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/echo/items` 查询参数（Bearer）。
    pub struct EchoItemQuery {
        /// 状态（`pending`/`doing`/`mastered`/`dropped`）。
        pub status: Option<String>,
        /// 阶段（1..4）。
        pub stage: Option<u32>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/practice/sessions` 查询参数（Bearer）。
    pub struct PracticeSessionQuery {
        /// 状态（`active`/`finished`）。
        pub status: Option<String>,
        /// 模式（`warmup`/`echo`/`focus`）。
        pub mode: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/grading/sessions` 查询参数（Bearer）。
    pub struct GradingSessionQuery {
        /// 状态（`draft`/`finalized`）。
        pub status: Option<String>,
        /// 按题目 ID 精确过滤。
        pub question_id: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/selection-sheets` 查询参数（Bearer）。
    pub struct SelectionSheetQuery {
        /// 状态（`draft`/`assembled`/`archived`）。
        pub status: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

query_struct! {
    /// `GET /api/v1/new-question-types` 查询参数（公开只读）。
    pub struct NewQuestionTypeQuery {
        /// 审核状态（6 项枚举）。
        pub status: Option<String>,
        /// 章节（如 `ch1`/`ch2`）。
        pub chapter: Option<String>,
        /// 分类（如 `新情境`/`建模`）。
        pub category: Option<String>,
        /// 每页条数（1..200）。
        pub limit: Option<u32>,
        /// 上一页返回的 `next_cursor`。
        pub cursor: Option<String>,
    }
}

/// 服务端 API 客户端。`Debug` 不输出令牌与请求头。
pub struct ApiClient {
    http: HttpClient,
    config: AppConfig,
    token: Option<SessionToken>,
}

impl fmt::Debug for ApiClient {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ApiClient")
            .field("base_url", &self.config.base_url())
            .field("timeout_ms", &self.config.timeout_ms())
            .field("authenticated", &self.has_token())
            .finish()
    }
}

impl ApiClient {
    /// 用配置创建客户端（未登录状态；超时同时作用于连接与整体请求）。
    pub fn new(config: AppConfig) -> Result<Self, ClientError> {
        let timeout = config.timeout();
        let http = HttpClient::builder()
            .timeout(timeout)
            .connect_timeout(timeout)
            .user_agent(USER_AGENT)
            // 不自动跟随重定向：避免把 Bearer 令牌带到配置之外的地址。
            .redirect(reqwest::redirect::Policy::none())
            .build()
            .map_err(|error| {
                ClientError::config(format!("HTTP 客户端初始化失败: {}", error.without_url()))
            })?;
        Ok(Self {
            http,
            config,
            token: None,
        })
    }

    /// 便捷构造：用给定 base URL 创建客户端（自动规范化）。
    pub fn with_base_url(base_url: &str) -> Result<Self, ClientError> {
        let config = AppConfig::with_base_url(base_url)?;
        Self::new(config)
    }

    /// 当前配置。
    pub fn config(&self) -> &AppConfig {
        &self.config
    }

    /// 当前会话令牌（`Debug` 脱敏）；需要持久化时交给 `TokenStore`。
    pub fn token(&self) -> Option<&SessionToken> {
        self.token.as_ref()
    }

    /// 设置或清除会话令牌。
    pub fn set_token(&mut self, token: Option<SessionToken>) {
        self.token = token;
    }

    /// 清除本地会话令牌（不调用服务端）。
    pub fn clear_token(&mut self) {
        self.token = None;
    }

    /// 是否持有非空会话令牌。
    pub fn has_token(&self) -> bool {
        self.token.as_ref().is_some_and(|token| !token.is_empty())
    }

    // ---------- health / capabilities ----------

    /// `GET /api/v1/health`。
    pub fn health(&self) -> Result<Health, ClientError> {
        self.get_no_query("/health")
    }

    /// `GET /api/v1/capabilities`。
    pub fn capabilities(&self) -> Result<Capabilities, ClientError> {
        self.get_no_query("/capabilities")
    }

    // ---------- auth ----------

    /// `POST /api/v1/auth/register`（公开；不附带当前令牌）。成功（201）返回用户公开信息。
    pub fn register(&self, request: &RegisterRequest) -> Result<User, ClientError> {
        self.post_public_json("/auth/register", request)
    }

    /// `POST /api/v1/auth/login`：成功（200）后自动把令牌设为本客户端当前会话令牌。
    pub fn login(&mut self, request: &LoginRequest) -> Result<Session, ClientError> {
        let session: Session = self.post_public_json("/auth/login", request)?;
        if session.token.is_empty() {
            return Err(ClientError::decode(200, "登录响应缺少会话令牌"));
        }
        self.token = Some(session.token.clone());
        Ok(session)
    }

    /// `POST /api/v1/auth/logout`（Bearer，204）：成功后清除本地会话令牌。
    ///
    /// 服务端返回错误（如 401）时不清除本地令牌并返回该错误；调用方可随后调用
    /// [`ApiClient::clear_token`] 强制本地登出。
    pub fn logout(&mut self) -> Result<(), ClientError> {
        if !self.has_token() {
            return Err(ClientError::invalid_request("尚未登录，无法退出登录"));
        }
        let request = self.authorize(self.http.post(self.url("/auth/logout")));
        self.finish_no_content(request)?;
        self.token = None;
        Ok(())
    }

    /// `GET /api/v1/auth/me`（Bearer）：当前登录用户。
    pub fn me(&self) -> Result<User, ClientError> {
        self.get_no_query("/auth/me")
    }

    // ---------- questions ----------

    /// `GET /api/v1/questions`（游标分页）。
    pub fn list_questions(&self, query: &QuestionQuery) -> Result<Page<Value>, ClientError> {
        self.get_json("/questions", Some(query))
    }

    /// `GET /api/v1/questions/{question_id}`。
    pub fn get_question(&self, question_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/questions", question_id)
    }

    // ---------- knowledge ----------

    /// `GET /api/v1/knowledge-nodes`（游标分页）。
    pub fn list_knowledge_nodes(
        &self,
        query: &KnowledgeNodeQuery,
    ) -> Result<Page<Value>, ClientError> {
        self.get_json("/knowledge-nodes", Some(query))
    }

    /// `GET /api/v1/knowledge-nodes/{node_id}`。
    pub fn get_knowledge_node(&self, node_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/knowledge-nodes", node_id)
    }

    /// `GET /api/v1/knowledge-edges`（游标分页）。
    pub fn list_knowledge_edges(
        &self,
        query: &KnowledgeEdgeQuery,
    ) -> Result<Page<Value>, ClientError> {
        self.get_json("/knowledge-edges", Some(query))
    }

    /// `GET /api/v1/knowledge-edges/{edge_id}`。
    pub fn get_knowledge_edge(&self, edge_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/knowledge-edges", edge_id)
    }

    // ---------- reviews ----------

    /// `GET /api/v1/reviews/pending`（游标分页；`include_meta=true` 时每项附带 `title`/`summary`）。
    pub fn list_pending_reviews(&self, query: &PendingQuery) -> Result<Page<Value>, ClientError> {
        self.get_json("/reviews/pending", Some(query))
    }

    /// `POST /api/v1/reviews/{target_type}/{target_id}/decide`：审核决定（仅 admin、禁自审）。
    ///
    /// `decision` 为 `approved` / `approved_with_changes` / `rejected`；`comment` 可空（最长 2000
    /// 字符，仅写入审计记录）。成功返回 `ReviewActionOut`（`target_type`/`target_id`/`status`/
    /// `version`/`audit_log`）；`member` → 403 `FORBIDDEN`、自审 → 403 `SELF_REVIEW_FORBIDDEN`、
    /// 非待审 → 409 `INVALID_STATUS_TRANSITION`。`target_type` 先按白名单校验，`target_id`
    /// 做路径段编码（拒绝空 ID 与 `.`/`..`），不把任意字符串拼进路径。
    pub fn review_decide(
        &self,
        target_type: &str,
        target_id: &str,
        decision: &str,
        comment: Option<&str>,
    ) -> Result<Value, ClientError> {
        let path = review_decide_path(target_type, target_id, decision)?;
        let mut body = serde_json::Map::new();
        body.insert("decision".to_owned(), json!(decision));
        if let Some(c) = comment {
            body.insert("comment".to_owned(), json!(c));
        }
        self.post_json(&path, Some(&Value::Object(body)))
    }

    // ---------- rubrics / question-types ----------

    /// `GET /api/v1/rubrics`（游标分页）。
    pub fn list_rubrics(&self, query: &RubricQuery) -> Result<Page<Value>, ClientError> {
        self.get_json("/rubrics", Some(query))
    }

    /// `GET /api/v1/rubrics/{rubric_id}`。
    pub fn get_rubric(&self, rubric_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/rubrics", rubric_id)
    }

    /// `GET /api/v1/question-types`（游标分页）。
    pub fn list_question_types(
        &self,
        query: &QuestionTypeQuery,
    ) -> Result<Page<Value>, ClientError> {
        self.get_json("/question-types", Some(query))
    }

    /// `GET /api/v1/question-types/{question_type_id}`。
    pub fn get_question_type(&self, question_type_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/question-types", question_type_id)
    }

    // ---------- teaching-paths ----------

    /// `GET /api/v1/teaching-paths`（游标分页）。
    pub fn list_teaching_paths(
        &self,
        query: &TeachingPathQuery,
    ) -> Result<Page<Value>, ClientError> {
        self.get_json("/teaching-paths", Some(query))
    }

    /// `GET /api/v1/teaching-paths/{path_id}`。
    pub fn get_teaching_path(&self, path_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/teaching-paths", path_id)
    }

    // ---------- S3-D：回响四阶（Bearer） ----------

    /// `POST /api/v1/echo/items`：加入回响（幂等；响应 `{created, item}`）。
    ///
    /// 请求体示例：`{"question_id": "q_...", "source": "manual", "reason": "..."}`。
    pub fn echo_add_item(&self, body: &Value) -> Result<Value, ClientError> {
        self.post_json("/echo/items", Some(body))
    }

    /// `GET /api/v1/echo/items`（游标分页，仅本人）。
    pub fn echo_list_items(&self, query: &EchoItemQuery) -> Result<Value, ClientError> {
        self.get_json("/echo/items", Some(query))
    }

    /// `GET /api/v1/echo/items/{item_id}`。
    pub fn echo_get_item(&self, item_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/echo/items", item_id)
    }

    /// `PATCH /api/v1/echo/items/{item_id}`：改 `status`/`reason`。
    pub fn echo_update_item(&self, item_id: &str, body: &Value) -> Result<Value, ClientError> {
        let path = path_for_id("/echo/items", item_id)?;
        self.patch_json(&path, body)
    }

    /// `POST /api/v1/echo/items/{item_id}/advance`：`{"passed": bool}` 推进一阶。
    pub fn echo_advance_item(&self, item_id: &str, passed: bool) -> Result<Value, ClientError> {
        let path = path_for_sub("/echo/items", item_id, "advance")?;
        self.post_json(&path, Some(&json!({ "passed": passed })))
    }

    /// `GET /api/v1/echo/summary`：各 stage/status 计数（含 `to_redo`）。
    pub fn echo_summary(&self) -> Result<Value, ClientError> {
        self.get_no_query("/echo/summary")
    }

    // ---------- S3-D：练习会话 / 热身小练（Bearer） ----------

    /// `POST /api/v1/practice/sessions`：创建练习会话（`mode`/`count`/`question_ids`/`title`）。
    pub fn practice_create_session(&self, body: &Value) -> Result<Value, ClientError> {
        self.post_json("/practice/sessions", Some(body))
    }

    /// `GET /api/v1/practice/sessions`（游标分页，仅本人）。
    pub fn practice_list_sessions(
        &self,
        query: &PracticeSessionQuery,
    ) -> Result<Value, ClientError> {
        self.get_json("/practice/sessions", Some(query))
    }

    /// `GET /api/v1/practice/sessions/{session_id}`（含题目与作答）。
    pub fn practice_get_session(&self, session_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/practice/sessions", session_id)
    }

    /// `POST /api/v1/practice/sessions/{session_id}/answers`：`{"question_id", "answer"}`。
    pub fn practice_submit_answer(
        &self,
        session_id: &str,
        body: &Value,
    ) -> Result<Value, ClientError> {
        let path = path_for_sub("/practice/sessions", session_id, "answers")?;
        self.post_json(&path, Some(body))
    }

    /// `POST /api/v1/practice/sessions/{session_id}/finish`：交卷（幂等）。
    ///
    /// `body` 可省略；可选 `{"echo_wrong": true}` 把自动判错的题写入回响。
    pub fn practice_finish_session(
        &self,
        session_id: &str,
        body: Option<&Value>,
    ) -> Result<Value, ClientError> {
        let path = path_for_sub("/practice/sessions", session_id, "finish")?;
        match body {
            Some(body) => self.post_json(&path, Some(body)),
            None => self.post_json(&path, None::<&Value>),
        }
    }

    // ---------- S3-D：批阅台（Bearer） ----------

    /// `POST /api/v1/grading/sessions`：创建批阅会话（`question_id`/`rubric_id`/`asset_id`/`recognized_text`）。
    pub fn grading_create_session(&self, body: &Value) -> Result<Value, ClientError> {
        self.post_json("/grading/sessions", Some(body))
    }

    /// `GET /api/v1/grading/sessions`（游标分页，仅本人）。
    pub fn grading_list_sessions(&self, query: &GradingSessionQuery) -> Result<Value, ClientError> {
        self.get_json("/grading/sessions", Some(query))
    }

    /// `GET /api/v1/grading/sessions/{session_id}`（含采分点）。
    pub fn grading_get_session(&self, session_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/grading/sessions", session_id)
    }

    /// `POST /api/v1/grading/sessions/{session_id}/points/{point_id}`：逐采分点人工定夺。
    pub fn grading_judge_point(
        &self,
        session_id: &str,
        point_id: &str,
        body: &Value,
    ) -> Result<Value, ClientError> {
        let path = path_for_child("/grading/sessions", session_id, "points", point_id)?;
        self.post_json(&path, Some(body))
    }

    /// `PATCH /api/v1/grading/sessions/{session_id}`：改识别文本 / 阅笺摘要（草稿）。
    pub fn grading_update_session(
        &self,
        session_id: &str,
        body: &Value,
    ) -> Result<Value, ClientError> {
        let path = path_for_id("/grading/sessions", session_id)?;
        self.patch_json(&path, body)
    }

    /// `POST /api/v1/grading/sessions/{session_id}/finalize`：定稿（幂等）。
    pub fn grading_finalize_session(&self, session_id: &str) -> Result<Value, ClientError> {
        let path = path_for_sub("/grading/sessions", session_id, "finalize")?;
        self.post_json(&path, None::<&Value>)
    }

    /// `POST /api/v1/grading/sessions/{session_id}/writeback`：写回回响（幂等）。
    ///
    /// `body` 可省略；可选 `{"reason": "..."}` 覆盖回响条目的错因备注。
    pub fn grading_writeback(
        &self,
        session_id: &str,
        body: Option<&Value>,
    ) -> Result<Value, ClientError> {
        let path = path_for_sub("/grading/sessions", session_id, "writeback")?;
        match body {
            Some(body) => self.post_json(&path, Some(body)),
            None => self.post_json(&path, None::<&Value>),
        }
    }

    // ---------- S3-D：卷轴工坊选题单（Bearer） ----------

    /// `POST /api/v1/selection-sheets`：创建选题单（`{"title": "..."}` 可省略字段）。
    pub fn selection_sheet_create(&self, body: &Value) -> Result<Value, ClientError> {
        self.post_json("/selection-sheets", Some(body))
    }

    /// `GET /api/v1/selection-sheets`（游标分页，仅本人）。
    pub fn selection_sheet_list(&self, query: &SelectionSheetQuery) -> Result<Value, ClientError> {
        self.get_json("/selection-sheets", Some(query))
    }

    /// `GET /api/v1/selection-sheets/{sheet_id}`（含条目与题目摘要）。
    pub fn selection_sheet_get(&self, sheet_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/selection-sheets", sheet_id)
    }

    /// `PATCH /api/v1/selection-sheets/{sheet_id}`：改标题 / 状态。
    pub fn selection_sheet_update(
        &self,
        sheet_id: &str,
        body: &Value,
    ) -> Result<Value, ClientError> {
        let path = path_for_id("/selection-sheets", sheet_id)?;
        self.patch_json(&path, body)
    }

    /// `DELETE /api/v1/selection-sheets/{sheet_id}`（204，条目级联）。
    pub fn selection_sheet_delete(&self, sheet_id: &str) -> Result<(), ClientError> {
        let path = path_for_id("/selection-sheets", sheet_id)?;
        self.delete_no_content(&path)
    }

    /// `POST /api/v1/selection-sheets/{sheet_id}/items`：`{"question_id", "order"?}`（幂等）。
    pub fn selection_sheet_add_item(
        &self,
        sheet_id: &str,
        body: &Value,
    ) -> Result<Value, ClientError> {
        let path = path_for_sub("/selection-sheets", sheet_id, "items")?;
        self.post_json(&path, Some(body))
    }

    /// `DELETE /api/v1/selection-sheets/{sheet_id}/items/{question_id}`（204）。
    pub fn selection_sheet_remove_item(
        &self,
        sheet_id: &str,
        question_id: &str,
    ) -> Result<(), ClientError> {
        let path = path_for_child("/selection-sheets", sheet_id, "items", question_id)?;
        self.delete_no_content(&path)
    }

    /// `POST /api/v1/selection-sheets/{sheet_id}/assemble`：组卷（只读，不落新表）。
    pub fn selection_sheet_assemble(&self, sheet_id: &str) -> Result<Value, ClientError> {
        let path = path_for_sub("/selection-sheets", sheet_id, "assemble")?;
        self.post_json(&path, None::<&Value>)
    }

    // ---------- S3-D：新题型落库（读公开 / 写 Bearer） ----------

    /// `GET /api/v1/new-question-types`（游标分页，公开只读）。
    pub fn new_question_types_list(
        &self,
        query: &NewQuestionTypeQuery,
    ) -> Result<Value, ClientError> {
        self.get_json("/new-question-types", Some(query))
    }

    /// `GET /api/v1/new-question-types/{nqt_id}`（公开只读）。
    pub fn new_question_types_get(&self, nqt_id: &str) -> Result<Value, ClientError> {
        self.get_by_id("/new-question-types", nqt_id)
    }

    /// `POST /api/v1/new-question-types`：创建新题型草稿（status 固定 draft）。
    pub fn new_question_types_create(&self, body: &Value) -> Result<Value, ClientError> {
        self.post_json("/new-question-types", Some(body))
    }

    /// `PATCH /api/v1/new-question-types/{nqt_id}`：部分更新（仅 draft/rejected 可改）。
    pub fn new_question_types_update(
        &self,
        nqt_id: &str,
        body: &Value,
    ) -> Result<Value, ClientError> {
        let path = path_for_id("/new-question-types", nqt_id)?;
        self.patch_json(&path, body)
    }

    // ---------- S3-A2：个人笔记（Bearer） ----------

    /// `POST /api/v1/notes`：创建个人笔记（`content` 必填；`node_id`/`title` 可选）。
    pub fn notes_create(&self, body: &Value) -> Result<Value, ClientError> {
        self.post_json("/notes", Some(body))
    }

    /// `PATCH /api/v1/notes/{note_id}`：修改个人笔记（只更新给出的字段；`version` 由服务端自增）。
    pub fn notes_update(&self, note_id: &str, body: &Value) -> Result<Value, ClientError> {
        let path = path_for_id("/notes", note_id)?;
        self.patch_json(&path, body)
    }

    /// `DELETE /api/v1/notes/{note_id}`：删除个人笔记（204，历史版本级联）。
    pub fn notes_delete(&self, note_id: &str) -> Result<(), ClientError> {
        let path = path_for_id("/notes", note_id)?;
        self.delete_no_content(&path)
    }

    // ---------- 通用逃生口（供后续 S3 新接口复用） ----------

    /// 通用 GET：`path` 相对 `/api/v1`（如 `"/health"`），自动附带 Bearer（若已登录）。
    pub fn get_raw<T: DeserializeOwned, Q: Serialize>(
        &self,
        path: &str,
        query: Option<&Q>,
    ) -> Result<T, ClientError> {
        self.get_json(path, query)
    }

    /// 通用 POST（JSON 请求体与 JSON 响应），自动附带 Bearer（若已登录）。
    pub fn post_raw<T: DeserializeOwned, B: Serialize>(
        &self,
        path: &str,
        body: &B,
    ) -> Result<T, ClientError> {
        self.post_json(path, Some(body))
    }

    /// 通用 PATCH（JSON 请求体与 JSON 响应），自动附带 Bearer（若已登录）。
    pub fn patch_raw<T: DeserializeOwned, B: Serialize>(
        &self,
        path: &str,
        body: &B,
    ) -> Result<T, ClientError> {
        self.patch_json(path, body)
    }

    /// 通用 POST 原始字节（如 `POST /api/v1/assets` 上传题目图片/附件）：自动附带 Bearer
    /// 与超时；`Content-Type` 由调用方给出（如 `image/png`）；非 2xx 走统一错误解析，
    /// 2xx 响应体按 JSON 解析。
    pub fn post_raw_bytes<T: DeserializeOwned>(
        &self,
        path: &str,
        content_type: &str,
        body: &[u8],
    ) -> Result<T, ClientError> {
        let request = self
            .http
            .post(self.url(path))
            .header(reqwest::header::CONTENT_TYPE, content_type)
            .body(body.to_vec());
        self.finish_json(self.authorize(request))
    }

    // ---------- 内部实现 ----------

    fn url(&self, path: &str) -> String {
        self.config.api_url(path)
    }

    fn authorize(&self, request: RequestBuilder) -> RequestBuilder {
        match &self.token {
            Some(token) if !token.is_empty() => request.bearer_auth(token.expose_secret()),
            _ => request,
        }
    }

    fn get_no_query<T: DeserializeOwned>(&self, path: &str) -> Result<T, ClientError> {
        self.get_json(path, None::<&()>)
    }

    fn get_by_id(&self, base_path: &str, id: &str) -> Result<Value, ClientError> {
        let path = path_for_id(base_path, id)?;
        self.get_no_query(&path)
    }

    fn get_json<T: DeserializeOwned, Q: Serialize>(
        &self,
        path: &str,
        query: Option<&Q>,
    ) -> Result<T, ClientError> {
        let mut request = self.http.get(self.url(path));
        if let Some(query) = query {
            request = request.query(query);
        }
        self.finish_json(self.authorize(request))
    }

    fn post_json<T: DeserializeOwned, B: Serialize>(
        &self,
        path: &str,
        body: Option<&B>,
    ) -> Result<T, ClientError> {
        let mut request = self.http.post(self.url(path));
        if let Some(body) = body {
            request = request.json(body);
        }
        self.finish_json(self.authorize(request))
    }

    fn patch_json<T: DeserializeOwned, B: Serialize>(
        &self,
        path: &str,
        body: &B,
    ) -> Result<T, ClientError> {
        let request = self.http.patch(self.url(path)).json(body);
        self.finish_json(self.authorize(request))
    }

    fn delete_no_content(&self, path: &str) -> Result<(), ClientError> {
        let request = self.http.delete(self.url(path));
        self.finish_no_content(self.authorize(request))
    }

    fn post_public_json<T: DeserializeOwned, B: Serialize>(
        &self,
        path: &str,
        body: &B,
    ) -> Result<T, ClientError> {
        let request = self.http.post(self.url(path)).json(body);
        self.finish_json(request)
    }

    fn finish_json<T: DeserializeOwned>(&self, request: RequestBuilder) -> Result<T, ClientError> {
        let response = request.send().map_err(map_reqwest_error)?;
        decode_json(response)
    }

    fn finish_no_content(&self, request: RequestBuilder) -> Result<(), ClientError> {
        let response = request.send().map_err(map_reqwest_error)?;
        let status = response.status();
        let bytes = response.bytes().map_err(map_reqwest_error)?;
        if status.is_success() {
            Ok(())
        } else {
            Err(parse_api_error(status.as_u16(), &bytes))
        }
    }
}

/// 非 2xx → 类型化 API 错误；2xx → 解析 JSON，失败为 `Decode`（不回显响应体）。
fn decode_json<T: DeserializeOwned>(response: Response) -> Result<T, ClientError> {
    let status = response.status();
    let status_code = status.as_u16();
    let bytes = response.bytes().map_err(map_reqwest_error)?;
    if status.is_success() {
        serde_json::from_slice::<T>(&bytes)
            .map_err(|_| ClientError::decode(status_code, "响应不是契约约定的 JSON 结构"))
    } else {
        Err(parse_api_error(status_code, &bytes))
    }
}

/// 传输层错误映射为 `Timeout` / `Network`；只保留脱敏后的说明（`without_url` 去掉 URL，
/// 且 error 不包含请求头或令牌）。
fn map_reqwest_error(error: reqwest::Error) -> ClientError {
    if error.is_timeout() {
        ClientError::timeout("请求超时")
    } else if error.is_connect() {
        ClientError::network(format!("无法连接服务端: {}", error.without_url()))
    } else {
        ClientError::network(format!("网络请求失败: {}", error.without_url()))
    }
}

/// 校验并编码单个资源 ID 路径段：拒绝空 ID 与 `.`/`..`，其余百分号编码。
/// 审核决定路径（纯函数，便于单测）：`/reviews/{target_type}/{encoded_id}/decide`。
///
/// `target_type` 只允许服务端 6 类可审核对象；`decision` 只允许三值；`target_id` 做路径段编码
/// 并拒绝空 ID 与 `.`/`..`。任何一项不合法都返回 [`ClientError::InvalidRequest`]，不发请求。
pub fn review_decide_path(
    target_type: &str,
    target_id: &str,
    decision: &str,
) -> Result<String, ClientError> {
    if !matches!(
        target_type,
        "source" | "knowledge_node" | "question" | "question_type" | "rubric" | "new_question_type"
    ) {
        return Err(ClientError::invalid_request(
            "target_type 不在可审核对象白名单内（source / knowledge_node / question / question_type / rubric / new_question_type）",
        ));
    }
    if !matches!(decision, "approved" | "approved_with_changes" | "rejected") {
        return Err(ClientError::invalid_request(
            "decision 只能是 approved / approved_with_changes / rejected",
        ));
    }
    let id = encode_id(target_id)?;
    Ok(format!("/reviews/{target_type}/{id}/decide"))
}

fn encode_id(id: &str) -> Result<String, ClientError> {
    if id.is_empty() || id == "." || id == ".." {
        return Err(ClientError::invalid_request("资源 ID 不能为空或为 . / .."));
    }
    Ok(encode_path_segment(id))
}

/// 构造资源路径：`{base_path}/{percent-encoded id}`；拒绝空 ID 与 `.`/`..`。
fn path_for_id(base_path: &str, id: &str) -> Result<String, ClientError> {
    Ok(format!("{}/{}", base_path, encode_id(id)?))
}

/// 构造子资源路径：`{base_path}/{id}/{sub}`（`sub` 只来自本模块的固定常量）。
fn path_for_sub(base_path: &str, id: &str, sub: &str) -> Result<String, ClientError> {
    Ok(format!("{}/{}", path_for_id(base_path, id)?, sub))
}

/// 构造两级子资源路径：`{base_path}/{id}/{child}/{child_id}`（`child` 为固定常量，
/// `child_id` 做与资源 ID 相同的校验与编码）。
fn path_for_child(
    base_path: &str,
    id: &str,
    child: &str,
    child_id: &str,
) -> Result<String, ClientError> {
    Ok(format!(
        "{}/{}",
        path_for_sub(base_path, id, child)?,
        encode_id(child_id)?
    ))
}

/// 对单个路径段做百分号编码（保留未保留字符 `A-Za-z0-9-_.~`）。
fn encode_path_segment(segment: &str) -> String {
    use std::fmt::Write as _;

    let mut out = String::with_capacity(segment.len());
    for byte in segment.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b'~') {
            out.push(byte as char);
        } else {
            // 写入 String 不会失败。
            let _ = write!(out, "%{byte:02X}");
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn request_debug_redacts_passwords() {
        let register = RegisterRequest::new("alice", "super-secret-pw").with_display_name("Alice");
        let text = format!("{register:?}");
        assert!(text.contains("<redacted>"));
        assert!(!text.contains("super-secret-pw"));
        assert_eq!(register.display_name.as_deref(), Some("Alice"));

        let login = LoginRequest::new("alice", "another-secret-pw");
        let text = format!("{login:?}");
        assert!(text.contains("<redacted>"));
        assert!(!text.contains("another-secret-pw"));
    }

    #[test]
    fn path_segment_encoding_is_safe() {
        assert_eq!(encode_path_segment("abc-123_x.y~"), "abc-123_x.y~");
        assert_eq!(encode_path_segment("../a b?c"), "..%2Fa%20b%3Fc");
        assert_eq!(encode_path_segment("中文"), "%E4%B8%AD%E6%96%87");
    }

    #[test]
    fn path_for_id_rejects_dot_segments() {
        for bad in ["", ".", ".."] {
            assert!(matches!(
                path_for_id("/questions", bad),
                Err(ClientError::InvalidRequest { .. })
            ));
        }
        assert_eq!(path_for_id("/questions", "q-1").unwrap(), "/questions/q-1");
    }

    #[test]
    fn api_client_debug_does_not_leak_token() {
        let mut client = ApiClient::new(AppConfig::default()).unwrap();
        client.set_token(Some(SessionToken::new("secret-token-abc")));
        let text = format!("{client:?}");
        assert!(text.contains("authenticated: true"));
        assert!(!text.contains("secret-token-abc"));
    }

    #[test]
    fn s3d_query_structs_skip_none_and_keep_provided_fields() {
        let query = EchoItemQuery {
            status: Some("doing".to_string()),
            stage: Some(2),
            limit: Some(20),
            cursor: None,
        };
        assert_eq!(
            serde_json::to_value(&query).unwrap(),
            json!({"status": "doing", "stage": 2, "limit": 20})
        );
        let empty = PracticeSessionQuery::default();
        assert_eq!(serde_json::to_value(&empty).unwrap(), json!({}));
        let grading = GradingSessionQuery {
            question_id: Some("q_1".to_string()),
            ..Default::default()
        };
        assert_eq!(
            serde_json::to_value(&grading).unwrap(),
            json!({"question_id": "q_1"})
        );
        let sheet = SelectionSheetQuery {
            status: Some("draft".to_string()),
            ..Default::default()
        };
        assert_eq!(
            serde_json::to_value(&sheet).unwrap(),
            json!({"status": "draft"})
        );
        let nqt = NewQuestionTypeQuery {
            status: Some("approved".to_string()),
            chapter: Some("ch1".to_string()),
            category: None,
            limit: Some(50),
            cursor: Some("nqt_x".to_string()),
        };
        assert_eq!(
            serde_json::to_value(&nqt).unwrap(),
            json!({"status": "approved", "chapter": "ch1", "limit": 50, "cursor": "nqt_x"})
        );
    }

    #[test]
    fn s3d_subresource_paths_encode_ids() {
        assert_eq!(
            path_for_sub("/echo/items", "ei_1", "advance").unwrap(),
            "/echo/items/ei_1/advance"
        );
        assert_eq!(
            path_for_sub("/practice/sessions", "ps 1", "answers").unwrap(),
            "/practice/sessions/ps%201/answers"
        );
        assert_eq!(
            path_for_child("/grading/sessions", "gs_1", "points", "sp/1").unwrap(),
            "/grading/sessions/gs_1/points/sp%2F1"
        );
        assert_eq!(
            path_for_child("/selection-sheets", "ss_1", "items", "中文").unwrap(),
            "/selection-sheets/ss_1/items/%E4%B8%AD%E6%96%87"
        );
    }

    #[test]
    fn s3d_path_helpers_reject_dot_and_empty_segments() {
        for bad in ["", ".", ".."] {
            assert!(matches!(
                path_for_sub("/echo/items", bad, "advance"),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                path_for_child("/grading/sessions", "gs_1", "points", bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                path_for_child("/selection-sheets", bad, "items", "q_1"),
                Err(ClientError::InvalidRequest { .. })
            ));
        }
    }

    #[test]
    fn s3d_methods_reject_invalid_ids_before_network() {
        let client = ApiClient::new(AppConfig::default()).unwrap();
        for bad in ["", ".", ".."] {
            assert!(matches!(
                client.echo_get_item(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.echo_update_item(bad, &json!({"status": "doing"})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.echo_advance_item(bad, true),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.practice_get_session(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.practice_submit_answer(bad, &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.practice_finish_session(bad, None),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.grading_get_session(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.grading_judge_point("gs_1", bad, &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.grading_judge_point(bad, "p1", &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.grading_update_session(bad, &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.grading_finalize_session(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.grading_writeback(bad, None),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_get(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_update(bad, &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_delete(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_add_item(bad, &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_remove_item(bad, "q_1"),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_remove_item("ss_1", bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.selection_sheet_assemble(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.new_question_types_get(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.new_question_types_update(bad, &json!({})),
                Err(ClientError::InvalidRequest { .. })
            ));
        }
    }

    #[test]
    fn s3d_method_signatures_are_stable() {
        // 编译期签名检查：新增 S3-D 方法均为 &ApiClient + JSON Value / Query 结构。
        let _: fn(&ApiClient) -> Result<Value, ClientError> = ApiClient::echo_summary;
        let _: fn(&ApiClient, &EchoItemQuery) -> Result<Value, ClientError> =
            ApiClient::echo_list_items;
        let _: fn(&ApiClient, &PracticeSessionQuery) -> Result<Value, ClientError> =
            ApiClient::practice_list_sessions;
        let _: fn(&ApiClient, &GradingSessionQuery) -> Result<Value, ClientError> =
            ApiClient::grading_list_sessions;
        let _: fn(&ApiClient, &SelectionSheetQuery) -> Result<Value, ClientError> =
            ApiClient::selection_sheet_list;
        let _: fn(&ApiClient, &NewQuestionTypeQuery) -> Result<Value, ClientError> =
            ApiClient::new_question_types_list;
        // 无令牌也可构造客户端（公开读接口由服务端决定是否要求认证）。
        let client = ApiClient::with_base_url("http://127.0.0.1:1").unwrap();
        assert!(client.token().is_none());
        assert!(matches!(
            client.new_question_types_get(""),
            Err(ClientError::InvalidRequest { .. })
        ));
    }

    #[test]
    fn notes_methods_reject_invalid_ids_before_network() {
        let client = ApiClient::new(AppConfig::default()).unwrap();
        for bad in ["", ".", ".."] {
            assert!(matches!(
                client.notes_update(bad, &json!({"content": "x"})),
                Err(ClientError::InvalidRequest { .. })
            ));
            assert!(matches!(
                client.notes_delete(bad),
                Err(ClientError::InvalidRequest { .. })
            ));
        }
    }

    #[test]
    fn notes_paths_encode_ids() {
        assert_eq!(path_for_id("/notes", "ns_1").unwrap(), "/notes/ns_1");
        assert_eq!(path_for_id("/notes", "n/1 2").unwrap(), "/notes/n%2F1%202");
    }

    #[test]
    fn escape_hatch_patch_and_bytes_post_signatures_are_stable() {
        // 编译期签名检查：patch_raw 与 post_raw_bytes 可对 `Value` 单态化，路径为 &str。
        let _: fn(&ApiClient, &str, &Value) -> Result<Value, ClientError> =
            ApiClient::patch_raw::<Value, Value>;
        let _: fn(&ApiClient, &str, &str, &[u8]) -> Result<Value, ClientError> =
            ApiClient::post_raw_bytes::<Value>;
    }
}
