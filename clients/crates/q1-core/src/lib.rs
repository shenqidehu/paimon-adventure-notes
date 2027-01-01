//! q1-core —— 平台无关核心层（产品常量、API 客户端、配置/凭据、本地存储、离线队列）。
//!
//! S3 基座（2026-12-31，`s3-core` 扩充）：Android 与 Windows 客户端共享本 crate；
//! 不依赖 UI，不启动异步运行时；网络用 `reqwest` 阻塞客户端 + 纯 Rust TLS
//! （rustls + ring + webpki-roots，不链接系统 OpenSSL），文件存储用标准库。
//!
//! 模块一览：
//! - [`ai`]：用户自配 OpenAI 兼容对话接口（`AiConfig`，不预置 provider/密钥，`Debug` 脱敏）；
//! - [`config`]：`AppConfig`（base URL 规范化，默认 [`DEFAULT_LOCAL_BASE_URL`]，可改）与超时；
//! - [`error`]：`ClientError` / `ApiErrorBody`，把服务端统一错误体
//!   `{"error":{"code","message","details"}}` 解析为类型化错误；
//! - [`token`]：`SessionToken`（Debug/Display 始终脱敏）与 `TokenStore`（内存/文件实现）；
//! - [`api`]：`ApiClient`（Bearer 会话；health、capabilities、auth、questions、
//!   knowledge-nodes/edges、reviews/pending、rubrics、question-types、teaching-paths；
//!   S3-D 追加回响四阶、练习会话、批阅台、选题单与新题型落库方法）；
//! - [`offline`]：`OfflineQueue`（幂等 operation id、入队/列出/删除/重试；内存/文件实现）；
//! - [`store`]：`LocalStore` 抽象、文件实现与 `StoreError`。
//!
//! 本 crate 不预置任何 AI provider、密钥或云端地址，不写日志；会话令牌只在显式
//! [`token::SessionToken::expose_secret`] 或凭据落盘时出现；本地存储方案为文件实现，
//! 未引入 SQLite（`rusqlite` 留给后续按需评估，避免 Windows/Android 交叉编译风险）。

pub mod ai;
pub mod api;
pub mod config;
pub mod error;
pub mod offline;
pub mod store;
pub mod token;

pub use ai::{AiConfig, AiMessage, AiReply, AiRole, chat_completions_url};
pub use api::{
    ApiClient, Capabilities, EchoItemQuery, GradingSessionQuery, Health, KnowledgeEdgeQuery,
    KnowledgeNodeQuery, LoginRequest, NewQuestionTypeQuery, Page, PendingQuery,
    PracticeSessionQuery, QuestionQuery, QuestionTypeQuery, RegisterRequest, RubricQuery,
    SelectionSheetQuery, Session, TeachingPathQuery, User,
};
pub use config::{AppConfig, ConfigError, DEFAULT_REQUEST_TIMEOUT};
pub use error::{ApiErrorBody, ClientError};
pub use offline::{OfflineQueue, QueuedFailure, QueuedOperation, RetryReport, sanitize_error};
pub use store::{FileLocalStore, LocalStore, MemoryLocalStore, StoreError};
pub use token::{FileTokenStore, MemoryTokenStore, SessionToken, TokenStore};

/// 产品中文名（界面显示用；egui 需先内置中文字体）。
pub const PRODUCT_NAME: &str = "派蒙的冒险笔记";
/// 产品英文名（窗口标题/占位用）。
pub const PRODUCT_NAME_EN: &str = "Paimon's Adventure Notes";
/// 版本号（来自 workspace.package）。
pub const PRODUCT_VERSION: &str = env!("CARGO_PKG_VERSION");
/// 服务端 API 前缀。
pub const API_V1_PREFIX: &str = "/api/v1";
/// 本机服务端默认地址（仅本地默认；不预置任何云端 AI 地址）。
pub const DEFAULT_LOCAL_BASE_URL: &str = "http://127.0.0.1:8000";
/// HTTP User-Agent。
pub const USER_AGENT: &str = concat!("PaimonAdventureNotes/", env!("CARGO_PKG_VERSION"));

/// 规范化服务端 base URL：去首尾空白与末尾 `/`，并去掉误加的 `/api/v1` 后缀；
/// 输入为空（或只剩前缀）时回退到 [`DEFAULT_LOCAL_BASE_URL`]。
pub fn normalize_base_url(input: &str) -> String {
    let trimmed = input.trim().trim_end_matches('/');
    let trimmed = trimmed.strip_suffix(API_V1_PREFIX).unwrap_or(trimmed);
    let trimmed = trimmed.trim_end_matches('/');
    if trimmed.is_empty() {
        DEFAULT_LOCAL_BASE_URL.to_string()
    } else {
        trimmed.to_string()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base_url_is_trimmed() {
        assert_eq!(
            normalize_base_url("  http://127.0.0.1:8000/ "),
            "http://127.0.0.1:8000"
        );
    }

    #[test]
    fn base_url_strips_api_prefix_suffix() {
        assert_eq!(
            normalize_base_url("http://127.0.0.1:8000/api/v1/"),
            "http://127.0.0.1:8000"
        );
        assert_eq!(
            normalize_base_url("https://example.test/q1/api/v1"),
            "https://example.test/q1"
        );
    }

    #[test]
    fn base_url_empty_falls_back_to_local_default() {
        assert_eq!(normalize_base_url(""), DEFAULT_LOCAL_BASE_URL);
        assert_eq!(normalize_base_url("   /  "), DEFAULT_LOCAL_BASE_URL);
        assert_eq!(normalize_base_url("/api/v1/"), DEFAULT_LOCAL_BASE_URL);
    }

    #[test]
    fn product_constants_are_present() {
        assert_eq!(API_V1_PREFIX, "/api/v1");
        assert!(USER_AGENT.starts_with("PaimonAdventureNotes/"));
        assert!(!PRODUCT_VERSION.is_empty());
    }
}
