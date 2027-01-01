//! 错误类型：服务端统一错误体的类型化表示、网络/超时/解析错误与配置错误。
//!
//! 统一错误契约：非 2xx 响应体为 `{"error":{"code","message","details"}}`。
//! 解析失败时降级为 `HTTP_<状态码>`，不回显响应体原文，避免把未知响应里的敏感内容带进错误。

use std::fmt;

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

/// 服务端统一错误体（附带 HTTP 状态码）解析后的类型化表示。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ApiErrorBody {
    /// HTTP 状态码（如 401、422）。
    pub status: u16,
    /// 稳定错误码（如 `VALIDATION_ERROR`）；非统一格式响应降级为 `HTTP_<status>`。
    pub code: String,
    /// 人类可读错误说明（服务端契约保证不含密钥、堆栈或内部路径）。
    pub message: String,
    /// 附加细节；统一错误体缺失 `details` 时为空对象 `{}`。
    pub details: Value,
}

/// q1-core 客户端操作的统一错误类型。
#[derive(Debug, Clone, PartialEq)]
pub enum ClientError {
    /// 服务端返回非 2xx（统一错误体已解析，或降级为 `HTTP_<status>`）。
    Api(ApiErrorBody),
    /// 请求在配置的时限内未完成。
    Timeout {
        /// 脱敏后的说明（不含请求头与令牌）。
        message: String,
    },
    /// 连接失败或其他传输层错误。
    Network {
        /// 脱敏后的说明（不含请求头与令牌）。
        message: String,
    },
    /// 2xx 响应体不是契约约定的 JSON 结构。
    Decode {
        /// HTTP 状态码。
        status: u16,
        /// 不含响应体原文的说明。
        message: String,
    },
    /// 调用方传入了非法参数（例如空 ID 或非法配置）。
    InvalidRequest {
        /// 说明。
        message: String,
    },
    /// 配置非法（例如 base URL 不是 http/https）。
    Config {
        /// 说明。
        message: String,
    },
}

impl ClientError {
    /// 构造服务端 API 错误。
    pub fn api(
        status: u16,
        code: impl Into<String>,
        message: impl Into<String>,
        details: Value,
    ) -> Self {
        Self::Api(ApiErrorBody {
            status,
            code: code.into(),
            message: message.into(),
            details,
        })
    }

    /// 构造超时错误。
    pub fn timeout(message: impl Into<String>) -> Self {
        Self::Timeout {
            message: message.into(),
        }
    }

    /// 构造网络错误。
    pub fn network(message: impl Into<String>) -> Self {
        Self::Network {
            message: message.into(),
        }
    }

    /// 构造响应解析错误。
    pub fn decode(status: u16, message: impl Into<String>) -> Self {
        Self::Decode {
            status,
            message: message.into(),
        }
    }

    /// 构造非法请求错误。
    pub fn invalid_request(message: impl Into<String>) -> Self {
        Self::InvalidRequest {
            message: message.into(),
        }
    }

    /// 构造配置错误。
    pub fn config(message: impl Into<String>) -> Self {
        Self::Config {
            message: message.into(),
        }
    }

    /// HTTP 状态码：API 错误或解析错误时存在。
    pub fn status(&self) -> Option<u16> {
        match self {
            Self::Api(body) => Some(body.status),
            Self::Decode { status, .. } => Some(*status),
            _ => None,
        }
    }

    /// 服务端稳定错误码（仅 API 错误）。
    pub fn code(&self) -> Option<&str> {
        match self {
            Self::Api(body) => Some(body.code.as_str()),
            _ => None,
        }
    }

    /// 服务端错误附加细节（仅 API 错误）。
    pub fn details(&self) -> Option<&Value> {
        match self {
            Self::Api(body) => Some(&body.details),
            _ => None,
        }
    }

    /// 是否为未认证 / 会话失效（HTTP 401 或 `UNAUTHENTICATED`）。
    pub fn is_unauthorized(&self) -> bool {
        match self {
            Self::Api(body) => body.status == 401 || body.code == "UNAUTHENTICATED",
            _ => false,
        }
    }

    /// 是否为超时。
    pub fn is_timeout(&self) -> bool {
        matches!(self, Self::Timeout { .. })
    }

    /// 是否为传输层网络错误（不含超时）。
    pub fn is_network(&self) -> bool {
        matches!(self, Self::Network { .. })
    }

    /// 是否为服务端返回的非 2xx 错误。
    pub fn is_api(&self) -> bool {
        matches!(self, Self::Api(_))
    }
}

impl fmt::Display for ClientError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Api(body) => {
                write!(
                    f,
                    "服务端错误 HTTP {} [{}]: {}",
                    body.status, body.code, body.message
                )
            }
            Self::Timeout { message } => write!(f, "请求超时: {message}"),
            Self::Network { message } => write!(f, "网络错误: {message}"),
            Self::Decode { status, message } => {
                write!(f, "响应解析失败（HTTP {status}）: {message}")
            }
            Self::InvalidRequest { message } => write!(f, "非法请求: {message}"),
            Self::Config { message } => write!(f, "配置错误: {message}"),
        }
    }
}

impl std::error::Error for ClientError {}

/// 反序列化统一错误体；`details` 缺失视为空对象。
#[derive(Deserialize)]
struct ErrorEnvelope {
    error: ErrorPayload,
}

#[derive(Deserialize)]
struct ErrorPayload {
    code: String,
    message: String,
    #[serde(default)]
    details: Option<Value>,
}

/// 把非 2xx 响应体解析为类型化错误；不是统一格式（或 code/message 为空）时降级为
/// `HTTP_<status>`，且**不回显响应体原文**。
pub(crate) fn parse_api_error(status: u16, body: &[u8]) -> ClientError {
    if let Ok(envelope) = serde_json::from_slice::<ErrorEnvelope>(body) {
        let payload = envelope.error;
        if !payload.code.trim().is_empty() && !payload.message.trim().is_empty() {
            return ClientError::Api(ApiErrorBody {
                status,
                code: payload.code,
                message: payload.message,
                details: payload.details.unwrap_or_else(|| json!({})),
            });
        }
    }
    ClientError::Api(ApiErrorBody {
        status,
        code: format!("HTTP_{status}"),
        message: format!("服务端返回了非统一格式错误（HTTP {status}）"),
        details: json!({}),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_unified_error() {
        let err = parse_api_error(
            422,
            br#"{"error":{"code":"VALIDATION_ERROR","message":"bad limit","details":{"field":"limit"}}}"#,
        );
        let ClientError::Api(body) = &err else {
            panic!("应解析为 API 错误");
        };
        assert_eq!(body.status, 422);
        assert_eq!(body.code, "VALIDATION_ERROR");
        assert_eq!(body.message, "bad limit");
        assert_eq!(body.details, json!({"field": "limit"}));
        assert!(!err.is_unauthorized());
    }

    #[test]
    fn missing_details_becomes_empty_object() {
        let err = parse_api_error(
            409,
            br#"{"error":{"code":"USERNAME_TAKEN","message":"taken"}}"#,
        );
        assert_eq!(err.details(), Some(&json!({})));
    }

    #[test]
    fn non_unified_error_does_not_echo_body() {
        let err = parse_api_error(500, b"<html>SECRET_LEAK_DO_NOT_ECHO</html>");
        let ClientError::Api(body) = &err else {
            panic!("应降级为 API 错误");
        };
        assert_eq!(body.code, "HTTP_500");
        assert!(!err.to_string().contains("SECRET_LEAK_DO_NOT_ECHO"));
    }

    #[test]
    fn empty_code_or_message_falls_back() {
        let err = parse_api_error(400, br#"{"error":{"code":"","message":"x","details":{}}}"#);
        assert_eq!(err.code(), Some("HTTP_400"));
    }

    #[test]
    fn unauthorized_detection() {
        let err = ClientError::api(401, "UNAUTHENTICATED", "missing token", json!({}));
        assert!(err.is_unauthorized());
        assert_eq!(err.status(), Some(401));
        let err2 = ClientError::api(403, "FORBIDDEN", "no", json!({}));
        assert!(!err2.is_unauthorized());
    }
}
