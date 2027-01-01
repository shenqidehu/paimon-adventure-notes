//! 用户自配的 OpenAI 兼容对话接口客户端（问派蒙、批阅辅助、解释划词等）。
//!
//! 约定（硬规则 18 / 需求 v1.5 FR-30）：
//! - **不预置任何 provider、密钥或默认云端地址**；端点、模型、密钥全部由用户在客户端本地填写。
//! - 密钥只存在于内存中的 [`AiConfig`] 与 `Authorization` 请求头里：`Debug` 脱敏、不写日志、不落盘、
//!   不上传服务端。调用方负责在首次/切换云端接口时提示出网。
//! - 同步阻塞调用（q1-core 不启异步运行时），调用方应放在后台线程；失败返回脱敏 [`ClientError`]。
//! - 离线/不可达时由调用方降级（本模块只把错误分类成超时 / 网络 / HTTP 状态）。

use std::fmt;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::error::ClientError;

/// 默认对话请求超时（秒）。
pub const DEFAULT_AI_TIMEOUT_SECS: u64 = 60;
/// 允许的最大对话请求超时（秒）。
pub const MAX_AI_TIMEOUT_SECS: u64 = 300;

/// 对话角色（OpenAI 兼容 `role` 字段）。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum AiRole {
    /// 系统指令。
    System,
    /// 用户输入。
    User,
    /// 助手回复（多轮上下文）。
    Assistant,
}

impl AiRole {
    /// API 使用的角色字符串。
    pub fn as_str(self) -> &'static str {
        match self {
            Self::System => "system",
            Self::User => "user",
            Self::Assistant => "assistant",
        }
    }
}

/// 一条对话消息。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AiMessage {
    /// 角色。
    pub role: AiRole,
    /// 文本内容（用户输入 / 检索内容 / 模型输出；不拼进系统红线）。
    pub content: String,
}

impl AiMessage {
    /// 构造消息。
    pub fn new(role: AiRole, content: impl Into<String>) -> Self {
        Self {
            role,
            content: content.into(),
        }
    }

    /// system 消息。
    pub fn system(content: impl Into<String>) -> Self {
        Self::new(AiRole::System, content)
    }

    /// user 消息。
    pub fn user(content: impl Into<String>) -> Self {
        Self::new(AiRole::User, content)
    }

    /// assistant 消息。
    pub fn assistant(content: impl Into<String>) -> Self {
        Self::new(AiRole::Assistant, content)
    }
}

/// 对话回复。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AiReply {
    /// 助手文本。
    pub content: String,
    /// 响应里的模型名（缺失时回退为请求配置的模型名）。
    pub model: String,
}

/// OpenAI 兼容接口配置（仅内存；`Debug` 脱敏）。
#[derive(Clone)]
pub struct AiConfig {
    base_url: String,
    model: String,
    api_key: String,
    timeout_secs: u64,
}

impl fmt::Debug for AiConfig {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("AiConfig")
            .field("base_url", &self.base_url)
            .field("model", &self.model)
            .field(
                "api_key",
                &if self.api_key.is_empty() {
                    "<empty>"
                } else {
                    "***"
                },
            )
            .field("timeout_secs", &self.timeout_secs)
            .finish()
    }
}

impl AiConfig {
    /// 构造配置并校验：`base_url` 须是 http/https 地址（去首尾空白与末尾 `/`），
    /// `model` 非空，`api_key` 可为空（例如本机免鉴权的本地模型服务）。
    pub fn new(
        base_url: impl Into<String>,
        model: impl Into<String>,
        api_key: impl Into<String>,
    ) -> Result<Self, ClientError> {
        let base_url = base_url.into().trim().trim_end_matches('/').to_string();
        if base_url.is_empty() {
            return Err(ClientError::config("请填写 AI 接口地址（OpenAI 兼容）"));
        }
        let lower = base_url.to_ascii_lowercase();
        if !(lower.starts_with("http://") || lower.starts_with("https://")) {
            return Err(ClientError::config(
                "AI 接口地址需以 http:// 或 https:// 开头",
            ));
        }
        if base_url.len() > 2048 {
            return Err(ClientError::config("AI 接口地址过长"));
        }
        let model = model.into().trim().to_string();
        if model.is_empty() {
            return Err(ClientError::config("请填写模型名"));
        }
        Ok(Self {
            base_url,
            model,
            api_key: api_key.into().trim().to_string(),
            timeout_secs: DEFAULT_AI_TIMEOUT_SECS,
        })
    }

    /// 设置请求超时（1..=300 秒）；越界自动夹紧。
    pub fn with_timeout_secs(mut self, secs: u64) -> Self {
        self.timeout_secs = secs.clamp(1, MAX_AI_TIMEOUT_SECS);
        self
    }

    /// 接口根地址（已规范化，不含末尾 `/`）。
    pub fn base_url(&self) -> &str {
        &self.base_url
    }

    /// 模型名。
    pub fn model(&self) -> &str {
        &self.model
    }

    /// 是否已填写密钥（不暴露密钥本身）。
    pub fn has_api_key(&self) -> bool {
        !self.api_key.is_empty()
    }

    /// 超时秒数。
    pub fn timeout_secs(&self) -> u64 {
        self.timeout_secs
    }

    /// 实际请求的 `chat/completions` 地址。
    pub fn chat_url(&self) -> String {
        chat_completions_url(&self.base_url)
    }

    /// 发起一次非流式对话，返回助手文本。
    pub fn chat(&self, messages: &[AiMessage]) -> Result<AiReply, ClientError> {
        if messages.is_empty() {
            return Err(ClientError::invalid_request("对话消息不能为空"));
        }
        let url = self.chat_url();
        let body = json!({
            "model": self.model,
            "messages": messages,
            "stream": false,
        });
        let client = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(self.timeout_secs))
            .user_agent(crate::USER_AGENT)
            .build()
            .map_err(|_| ClientError::network("无法初始化 AI 接口客户端"))?;
        let mut request = client.post(&url).json(&body);
        if !self.api_key.is_empty() {
            request = request.bearer_auth(&self.api_key);
        }
        let response = request.send().map_err(|err| {
            if err.is_timeout() {
                ClientError::timeout(format!("AI 接口在 {} 秒内未响应", self.timeout_secs))
            } else if err.is_connect() {
                ClientError::network("无法连接 AI 接口（请检查地址与网络）")
            } else {
                ClientError::network("AI 接口请求失败（网络错误）")
            }
        })?;
        let status = response.status();
        let text = response
            .text()
            .map_err(|_| ClientError::network("读取 AI 接口响应失败"))?;
        if !status.is_success() {
            return Err(http_error(status.as_u16(), &text, &self.api_key));
        }
        parse_reply(&text, &self.model)
    }
}

/// 把用户填写的接口根地址拼成 `chat/completions` 地址。
///
/// - 已以 `/chat/completions` 结尾：原样使用；
/// - 路径为空或只有 `/`（例如 `https://host`）：补 `/v1/chat/completions`；
/// - 其它（例如 `https://host/v1`、`http://127.0.0.1:11434/v1`、带网关前缀）：补 `/chat/completions`。
pub fn chat_completions_url(base_url: &str) -> String {
    let base = base_url.trim().trim_end_matches('/');
    if base.to_ascii_lowercase().ends_with("/chat/completions") {
        return base.to_string();
    }
    let after_scheme = base.split_once("://").map(|(_, rest)| rest).unwrap_or(base);
    let has_path = after_scheme
        .split_once('/')
        .map(|(_, path)| !path.is_empty())
        .unwrap_or(false);
    if has_path {
        format!("{base}/chat/completions")
    } else {
        format!("{base}/v1/chat/completions")
    }
}

/// 把非 2xx 响应转为脱敏的 API 错误：只取 `error.message`（截断 200 字）与错误码。
///
/// 有些 OpenAI 兼容网关会在错误 message 里回显部分或全部 API Key；一旦 message
/// 含有本次请求的密钥（或长度 ≥ 8 的密钥片段），整段 message 一律丢弃，只保留状态码。
fn http_error(status: u16, body: &str, secret: &str) -> ClientError {
    let parsed: Option<Value> = serde_json::from_str(body).ok();
    let err_obj = parsed.as_ref().and_then(|v| v.get("error"));
    let raw_message = err_obj
        .and_then(|e| e.get("message"))
        .and_then(|m| m.as_str())
        .filter(|m| !m.trim().is_empty())
        .map(|m| clip(m.trim(), 200))
        .unwrap_or_else(|| format!("AI 接口返回 HTTP {status}"));
    let echoes_secret = !secret.is_empty() && raw_message.match_indices(secret).next().is_some();
    let echoes_fragment = secret.len() >= 8 && {
        // 也防被截断的密钥前缀/后缀（取前后各 8 个字符做探针）。
        let chars: Vec<char> = secret.chars().collect();
        let head: String = chars.iter().take(8).collect();
        let tail: String = chars.iter().skip(chars.len() - 8).collect();
        raw_message.contains(&head) || raw_message.contains(&tail)
    };
    let message = if echoes_secret || echoes_fragment {
        format!("AI 接口认证失败（HTTP {status}）；上游错误信息含敏感内容，已隐藏")
    } else {
        raw_message
    };
    let code = err_obj
        .and_then(|e| e.get("code").or_else(|| e.get("type")))
        .and_then(|c| c.as_str())
        .filter(|c| !c.trim().is_empty())
        .map(|c| clip(c.trim(), 64))
        .unwrap_or_else(|| format!("HTTP_{status}"));
    ClientError::api(status, code, message, json!({}))
}

/// 解析 `choices[0].message.content`（字符串或 `[{type:"text",text:...}]` 数组）。
fn parse_reply(body: &str, requested_model: &str) -> Result<AiReply, ClientError> {
    let value: Value =
        serde_json::from_str(body).map_err(|_| ClientError::decode(200, "AI 接口响应不是 JSON"))?;
    let choice = value
        .get("choices")
        .and_then(|c| c.as_array())
        .and_then(|arr| arr.first())
        .ok_or_else(|| ClientError::decode(200, "AI 接口响应缺少 choices"))?;
    let message = choice.get("message");
    let content = match message.and_then(|m| m.get("content")) {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Array(parts)) => parts
            .iter()
            .filter_map(|p| p.get("text").and_then(|t| t.as_str()))
            .collect::<Vec<_>>()
            .join(""),
        _ => choice
            .get("text")
            .and_then(|t| t.as_str())
            .map(str::to_string)
            .unwrap_or_default(),
    };
    let content = content.trim().to_string();
    if content.is_empty() {
        return Err(ClientError::decode(200, "AI 接口返回了空内容"));
    }
    let model = value
        .get("model")
        .and_then(|m| m.as_str())
        .filter(|m| !m.trim().is_empty())
        .map(str::to_string)
        .unwrap_or_else(|| requested_model.to_string());
    Ok(AiReply { content, model })
}

fn clip(text: &str, max_chars: usize) -> String {
    let mut out: String = text.chars().take(max_chars).collect();
    if text.chars().count() > max_chars {
        out.push('…');
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::sync::mpsc;
    use std::thread;

    /// 起一个只服务一次的极简 HTTP 服务器：返回 (base_url, 收到的原始请求)。
    fn mock_server(
        status_line: &'static str,
        body: &'static str,
    ) -> (String, mpsc::Receiver<String>) {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind");
        let addr = listener.local_addr().expect("addr");
        let (tx, rx) = mpsc::channel();
        thread::spawn(move || {
            let (mut stream, _) = listener.accept().expect("accept");
            stream
                .set_read_timeout(Some(Duration::from_secs(5)))
                .expect("timeout");
            let mut raw = Vec::new();
            let mut buf = [0u8; 4096];
            let mut header_end = None;
            let mut content_len = 0usize;
            loop {
                let n = match stream.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => n,
                    Err(_) => break,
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
            let request = String::from_utf8_lossy(&raw).to_string();
            let response = format!(
                "HTTP/1.1 {status_line}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            let _ = stream.write_all(response.as_bytes());
            let _ = stream.flush();
            let _ = tx.send(request);
        });
        (format!("http://{}", addr), rx)
    }

    #[test]
    fn chat_url_rules() {
        assert_eq!(
            chat_completions_url("https://host"),
            "https://host/v1/chat/completions"
        );
        assert_eq!(
            chat_completions_url("https://host/"),
            "https://host/v1/chat/completions"
        );
        assert_eq!(
            chat_completions_url("https://host/v1"),
            "https://host/v1/chat/completions"
        );
        assert_eq!(
            chat_completions_url("http://127.0.0.1:11434/v1/"),
            "http://127.0.0.1:11434/v1/chat/completions"
        );
        assert_eq!(
            chat_completions_url("https://host/compatible-mode/v1"),
            "https://host/compatible-mode/v1/chat/completions"
        );
        assert_eq!(
            chat_completions_url("https://host/v1/chat/completions"),
            "https://host/v1/chat/completions"
        );
    }

    #[test]
    fn config_validates_and_debug_masks_key() {
        assert!(matches!(
            AiConfig::new("", "m", ""),
            Err(ClientError::Config { .. })
        ));
        assert!(matches!(
            AiConfig::new("ftp://host/v1", "m", ""),
            Err(ClientError::Config { .. })
        ));
        assert!(matches!(
            AiConfig::new("https://host/v1", "  ", ""),
            Err(ClientError::Config { .. })
        ));
        let cfg = AiConfig::new(" https://host/v1/ ", " qwen-test ", "secret-key-abc").unwrap();
        assert_eq!(cfg.base_url(), "https://host/v1");
        assert_eq!(cfg.model(), "qwen-test");
        assert!(cfg.has_api_key());
        assert_eq!(cfg.timeout_secs(), DEFAULT_AI_TIMEOUT_SECS);
        let dbg = format!("{cfg:?}");
        assert!(!dbg.contains("secret-key-abc"), "{dbg}");
        assert!(dbg.contains("***"), "{dbg}");
        let no_key = AiConfig::new("http://127.0.0.1:11434/v1", "local", "").unwrap();
        assert!(!no_key.has_api_key());
        assert!(format!("{no_key:?}").contains("<empty>"));
        assert_eq!(cfg.clone().with_timeout_secs(0).timeout_secs(), 1);
        assert_eq!(
            cfg.clone().with_timeout_secs(9999).timeout_secs(),
            MAX_AI_TIMEOUT_SECS
        );
    }

    #[test]
    fn chat_success_sends_bearer_and_parses_reply() {
        let (base, rx) = mock_server(
            "200 OK",
            r#"{"model":"qwen-test","choices":[{"message":{"role":"assistant","content":" 先把动量守恒写出来。 "}}]}"#,
        );
        let cfg = AiConfig::new(format!("{base}/v1"), "qwen-test", "test-key-123").unwrap();
        let reply = cfg
            .chat(&[
                AiMessage::system("只输出解题提示"),
                AiMessage::user("这道题怎么入手？"),
            ])
            .expect("chat ok");
        assert_eq!(reply.content, "先把动量守恒写出来。");
        assert_eq!(reply.model, "qwen-test");
        let req = rx.recv_timeout(Duration::from_secs(5)).unwrap();
        let head = req.split("\r\n\r\n").next().unwrap();
        let head_lower = head.to_ascii_lowercase();
        assert!(
            head_lower.starts_with("post /v1/chat/completions "),
            "{head}"
        );
        assert!(
            head_lower.contains("authorization: bearer test-key-123"),
            "{head}"
        );
        let body: Value = serde_json::from_str(req.split("\r\n\r\n").nth(1).unwrap()).unwrap();
        assert_eq!(body["model"], "qwen-test");
        assert_eq!(body["stream"], false);
        assert_eq!(body["messages"][0]["role"], "system");
        assert_eq!(body["messages"][1]["content"], "这道题怎么入手？");
    }

    #[test]
    fn chat_without_key_omits_authorization_and_joins_text_parts() {
        let (base, rx) = mock_server(
            "200 OK",
            r#"{"choices":[{"message":{"content":[{"type":"text","text":"A"},{"type":"text","text":"B"}]}}]}"#,
        );
        let cfg = AiConfig::new(format!("{base}/v1/chat/completions"), "local-model", "").unwrap();
        let reply = cfg.chat(&[AiMessage::user("hi")]).expect("chat ok");
        assert_eq!(reply.content, "AB");
        assert_eq!(reply.model, "local-model");
        let req = rx.recv_timeout(Duration::from_secs(5)).unwrap();
        let head = req.split("\r\n\r\n").next().unwrap().to_ascii_lowercase();
        assert!(head.starts_with("post /v1/chat/completions "), "{head}");
        assert!(!head.contains("authorization:"), "{head}");
    }

    #[test]
    fn chat_http_error_is_truncated_and_never_echoes_key() {
        let (base, _rx) = mock_server(
            "401 Unauthorized",
            r#"{"error":{"message":"Incorrect API key provided: test-key-123","type":"invalid_request_error","code":"invalid_api_key"}}"#,
        );
        let cfg = AiConfig::new(format!("{base}/v1"), "m", "test-key-123").unwrap();
        let err = cfg.chat(&[AiMessage::user("hi")]).unwrap_err();
        match err {
            ClientError::Api(body) => {
                assert_eq!(body.status, 401);
                assert_eq!(body.code, "invalid_api_key");
                // 上游 message 回显了密钥 → 整段丢弃，不回显任何片段。
                assert!(!body.message.contains("test-key-123"), "{}", body.message);
                assert!(!body.message.contains("test-key"), "{}", body.message);
                assert!(body.message.contains("401"), "{}", body.message);
                assert!(body.message.chars().count() <= 201);
            }
            other => panic!("expected api error, got {other:?}"),
        }
    }

    #[test]
    fn chat_error_paths() {
        let cfg = AiConfig::new("http://127.0.0.1:9/v1", "m", "").unwrap();
        assert!(matches!(
            cfg.chat(&[]),
            Err(ClientError::InvalidRequest { .. })
        ));
        let (base, _rx) = mock_server("200 OK", "not-json");
        let cfg = AiConfig::new(format!("{base}/v1"), "m", "").unwrap();
        assert!(matches!(
            cfg.chat(&[AiMessage::user("hi")]),
            Err(ClientError::Decode { .. })
        ));
        let (base, _rx) = mock_server("200 OK", r#"{"choices":[]}"#);
        let cfg = AiConfig::new(format!("{base}/v1"), "m", "").unwrap();
        assert!(matches!(
            cfg.chat(&[AiMessage::user("hi")]),
            Err(ClientError::Decode { .. })
        ));
        let (base, _rx) = mock_server("500 Internal Server Error", "plain text");
        let cfg = AiConfig::new(format!("{base}/v1"), "m", "").unwrap();
        match cfg.chat(&[AiMessage::user("hi")]).unwrap_err() {
            ClientError::Api(b) => {
                assert_eq!(b.status, 500);
                assert_eq!(b.code, "HTTP_500");
            }
            other => panic!("unexpected {other:?}"),
        }
    }
}
