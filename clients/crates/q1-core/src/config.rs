//! 应用配置：服务端 base URL（默认本地地址，可改）与请求超时。
//!
//! 不包含任何 AI provider、密钥或云端默认地址；`AppConfig` 只保存可公开的配置项。

use std::fmt;
use std::time::Duration;

use serde::Serialize;

use crate::error::ClientError;
use crate::{API_V1_PREFIX, DEFAULT_LOCAL_BASE_URL, normalize_base_url};

/// 默认请求超时（15 秒）。
pub const DEFAULT_REQUEST_TIMEOUT: Duration = Duration::from_secs(15);
/// 默认请求超时（毫秒）。
pub const DEFAULT_TIMEOUT_MS: u64 = 15_000;
/// 允许配置的最大请求超时（10 分钟）。
pub const MAX_TIMEOUT_MS: u64 = 600_000;

/// 配置错误（例如 base URL 不是 http/https）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ConfigError {
    message: String,
}

impl ConfigError {
    fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }

    /// 错误说明。
    pub fn message(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for ConfigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "配置错误: {}", self.message)
    }
}

impl std::error::Error for ConfigError {}

impl From<ConfigError> for ClientError {
    fn from(value: ConfigError) -> Self {
        ClientError::config(value.message)
    }
}

/// 客户端应用配置。
///
/// - `base_url`：服务端根地址，不含 `/api/v1`；默认 [`DEFAULT_LOCAL_BASE_URL`]。
/// - `timeout_ms`：单次请求超时（含连接），1..=600000 毫秒，默认 15000。
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct AppConfig {
    base_url: String,
    timeout_ms: u64,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            base_url: DEFAULT_LOCAL_BASE_URL.to_string(),
            timeout_ms: DEFAULT_TIMEOUT_MS,
        }
    }
}

impl AppConfig {
    /// 默认配置：本地 `http://127.0.0.1:8000`，超时 15 秒。
    pub fn new() -> Self {
        Self::default()
    }

    /// 用给定 base URL 构造配置（自动规范化并校验；空白输入回退默认本地地址）。
    pub fn with_base_url(base_url: &str) -> Result<Self, ConfigError> {
        let mut config = Self::default();
        config.set_base_url(base_url)?;
        Ok(config)
    }

    /// 修改 base URL（自动规范化并校验）。
    pub fn set_base_url(&mut self, base_url: &str) -> Result<(), ConfigError> {
        let normalized = normalize_base_url(base_url);
        validate_base_url(&normalized)?;
        self.base_url = normalized;
        Ok(())
    }

    /// 设置请求超时；小于 1 毫秒按 1 毫秒，大于 10 分钟按 10 分钟。
    pub fn with_timeout(mut self, timeout: Duration) -> Self {
        let ms = timeout.as_millis().clamp(1, u128::from(MAX_TIMEOUT_MS)) as u64;
        self.timeout_ms = ms;
        self
    }

    /// 规范化后的 base URL（不含末尾 `/`，不含 `/api/v1`）。
    pub fn base_url(&self) -> &str {
        &self.base_url
    }

    /// 请求超时。
    pub fn timeout(&self) -> Duration {
        Duration::from_millis(self.timeout_ms.max(1))
    }

    /// 请求超时（毫秒）。
    pub fn timeout_ms(&self) -> u64 {
        self.timeout_ms
    }

    /// 拼接 API 地址：`{base_url}/api/v1/{path}`；`path` 应相对 API 前缀（如 `/health`）。
    pub fn api_url(&self, path: &str) -> String {
        let path = path.trim().trim_start_matches('/');
        if path.is_empty() {
            format!("{}{}", self.base_url, API_V1_PREFIX)
        } else {
            format!("{}{}/{}", self.base_url, API_V1_PREFIX, path)
        }
    }
}

/// 校验规范化后的 base URL：必须是 http/https、有主机名、不含用户信息/查询串/片段/空白。
fn validate_base_url(url: &str) -> Result<(), ConfigError> {
    if url.chars().any(|c| c.is_whitespace() || c.is_control()) {
        return Err(ConfigError::new("base URL 不能包含空白或控制字符"));
    }
    // 先检查 scheme 与 authority 的分界：拒绝 `http:///path` 这类被 URL 解析器
    // 宽容处理成 host=path 的写法，以及缺少主机名的 `http://`。
    let lower = url.to_ascii_lowercase();
    let rest = if let Some(rest) = lower.strip_prefix("http://") {
        rest
    } else if let Some(rest) = lower.strip_prefix("https://") {
        rest
    } else {
        return Err(ConfigError::new("base URL 必须以 http:// 或 https:// 开头"));
    };
    if rest.is_empty() || rest.starts_with('/') {
        return Err(ConfigError::new("base URL 缺少主机名"));
    }
    let parsed = reqwest::Url::parse(url)
        .map_err(|_| ConfigError::new("base URL 不是合法的 http/https 地址"))?;
    if !matches!(parsed.scheme(), "http" | "https") {
        return Err(ConfigError::new("base URL 必须以 http:// 或 https:// 开头"));
    }
    if parsed.host_str().is_none() {
        return Err(ConfigError::new("base URL 缺少主机名"));
    }
    if parsed.query().is_some() || parsed.fragment().is_some() {
        return Err(ConfigError::new("base URL 不能包含查询串（?）或片段（#）"));
    }
    if !parsed.username().is_empty() || parsed.password().is_some() {
        return Err(ConfigError::new(
            "base URL 不应包含用户信息（user:pass@host）",
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_is_local_and_not_cloud() {
        let config = AppConfig::default();
        assert_eq!(config.base_url(), DEFAULT_LOCAL_BASE_URL);
        assert_eq!(config.timeout(), DEFAULT_REQUEST_TIMEOUT);
    }

    #[test]
    fn normalizes_and_joins_api_path() {
        let config = AppConfig::with_base_url("  http://127.0.0.1:9000/api/v1/ ").unwrap();
        assert_eq!(config.base_url(), "http://127.0.0.1:9000");
        assert_eq!(
            config.api_url("/health"),
            "http://127.0.0.1:9000/api/v1/health"
        );
        assert_eq!(
            config.api_url("questions"),
            "http://127.0.0.1:9000/api/v1/questions"
        );
        assert_eq!(config.api_url("/"), "http://127.0.0.1:9000/api/v1");
    }

    #[test]
    fn keeps_path_prefix_for_reverse_proxy() {
        let config = AppConfig::with_base_url("https://example.test/q1/").unwrap();
        assert_eq!(
            config.api_url("/health"),
            "https://example.test/q1/api/v1/health"
        );
    }

    #[test]
    fn empty_input_falls_back_to_default() {
        let config = AppConfig::with_base_url("   ").unwrap();
        assert_eq!(config.base_url(), DEFAULT_LOCAL_BASE_URL);
    }

    #[test]
    fn rejects_non_http_or_cloudish_garbage() {
        for bad in [
            "ftp://example.test",
            "ws://example.test",
            "example.test",
            "http://",
            "http:///path",
            "http://user:pass@example.test",
            "http://example.test/?a=b",
            "http://example.test/#frag",
            "http://exa mple.test",
        ] {
            assert!(AppConfig::with_base_url(bad).is_err(), "应拒绝: {bad}");
        }
    }

    #[test]
    fn timeout_is_clamped() {
        let config = AppConfig::default().with_timeout(Duration::ZERO);
        assert_eq!(config.timeout(), Duration::from_millis(1));
        let config = AppConfig::default().with_timeout(Duration::from_secs(999_999));
        assert_eq!(config.timeout_ms(), MAX_TIMEOUT_MS);
    }
}
