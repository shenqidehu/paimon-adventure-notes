//! 离线操作队列：幂等 operation id、入队/列出/删除/失败记录/重试；内存与 JSON 文件实现。
//!
//! 设计（S3-B MVP）：
//! - 队列是一份有序操作日志（`Vec<QueuedOperation>`）；`enqueue_with_id` 对相同
//!   `operation_id` 幂等：已存在时原样返回已有记录，不重复追加、不覆盖已有的重试状态；
//! - 文件实现把整份队列原子写到调用方给定的 JSON 文件（`{"version":1,"operations":[...]}`；
//!   Unix 权限 `0600`），每次变更保存失败时回滚内存状态并返回错误；
//! - 不入队 Authorization 头或令牌；重试失败信息经 [`sanitize_error`] 脱敏（Bearer 令牌、
//!   `token=...` / `"token": "..."` 键值）并截断到 300 字符；
//! - `retry_with` 按入队顺序逐个调用调用方提供的发送闭包：成功即从队列删除，失败则
//!   `attempts + 1` 并记录脱敏后的 `last_error`；没有后台线程或自动发送，何时重试由调用方决定；
//! - `Debug` 只输出后端与待处理数量，不打印操作内容。
//!
//! 注意：`operation_id` 用于服务端幂等去重的前提是服务端支持；客户端保证同一 operation id
//! 在本地队列中只存在一条。跨进程同时写同一个队列文件不在 MVP 保证范围内。

use std::fmt;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::store::{StoreError, io_error, write_private_atomic};

/// 队列文件格式版本。
const QUEUE_FILE_VERSION: u32 = 1;
/// `last_error` 最大字符数（超出截断并追加省略号）。
const MAX_ERROR_CHARS: usize = 300;

static OPERATION_COUNTER: AtomicU64 = AtomicU64::new(1);

/// 队列中的一条离线操作。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct QueuedOperation {
    /// 幂等操作 ID（`enqueue` 自动生成；`enqueue_with_id` 由调用方提供）。
    pub operation_id: String,
    /// HTTP 方法（大写，如 `POST`、`PATCH`）。
    pub method: String,
    /// 相对服务端 API 前缀的路径（如 `/questions`）。
    pub path: String,
    /// 可选 JSON 请求体。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub body: Option<Value>,
    /// 入队时间（Unix 毫秒）。
    #[serde(default)]
    pub created_at_ms: u64,
    /// 已失败次数。
    #[serde(default)]
    pub attempts: u32,
    /// 最近一次失败时间（Unix 毫秒）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_attempt_at_ms: Option<u64>,
    /// 最近一次失败的脱敏说明（≤300 字符，不含令牌）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_error: Option<String>,
}

/// 一次重试中失败的操作及其脱敏后的错误说明。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct QueuedFailure {
    /// 操作 ID。
    pub operation_id: String,
    /// 脱敏并截断后的错误说明。
    pub message: String,
}

/// `OfflineQueue::retry_with` 的结果报告。
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct RetryReport {
    /// 本次成功发送并从队列删除的操作 ID（按入队顺序）。
    pub succeeded: Vec<String>,
    /// 本次发送失败的操作（按入队顺序）。
    pub failed: Vec<QueuedFailure>,
}

impl RetryReport {
    /// 是否所有待重试操作都成功（没有失败项）。
    pub fn is_complete(&self) -> bool {
        self.failed.is_empty()
    }
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_millis() as u64)
        .unwrap_or(0)
}

fn new_operation_id() -> String {
    format!(
        "op-{:x}-{:x}-{:x}",
        now_ms(),
        std::process::id(),
        OPERATION_COUNTER.fetch_add(1, Ordering::Relaxed)
    )
}

fn is_secret_delimiter(byte: u8) -> bool {
    byte.is_ascii_whitespace()
        || matches!(
            byte,
            b',' | b';' | b'"' | b'\'' | b')' | b'(' | b'}' | b']' | b'<' | b'>'
        )
}

/// 把错误文本里的凭据形式替换为 `***`：
/// - `Bearer <token>`（大小写不敏感；scheme 后可跟一个或多个空格/制表符）；
/// - `token=<value>`、`token: <value>`、`"token": "<value>"`（以及前接 `_` 的
///   `access_token=...` 之类；`token` 后紧跟字母数字或下划线的不匹配）。
fn redact_secrets(input: &str) -> String {
    let bytes = input.as_bytes();
    let lower = input.to_ascii_lowercase();
    let lower_bytes = lower.as_bytes();
    let mut out = String::with_capacity(input.len());
    let mut i = 0;
    while i < bytes.len() {
        let bearer_separator = if lower_bytes[i..].starts_with(b"bearer ") {
            Some(b' ')
        } else if lower_bytes[i..].starts_with(b"bearer\t") {
            Some(b'\t')
        } else {
            None
        };
        if bearer_separator.is_some() {
            out.push_str(&input[i..i + 7]);
            i += 7;
            // 跳过并保留 scheme 与凭据之间的连续空白（避免多个空格/制表符混排时漏脱敏）。
            while i < bytes.len() && matches!(bytes[i], b' ' | b'\t') {
                out.push(bytes[i] as char);
                i += 1;
            }
            let start = i;
            while i < bytes.len() && !is_secret_delimiter(bytes[i]) {
                i += 1;
            }
            if i > start {
                out.push_str("***");
            }
            continue;
        }
        // token 键名：前一个字符不是 ASCII 字母数字（允许下划线/引号/空白，
        // 覆盖 access_token 等），后一个字符不是字母数字或下划线。
        if lower_bytes[i..].starts_with(b"token")
            && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric())
            && (i + 5 >= bytes.len()
                || !(bytes[i + 5].is_ascii_alphanumeric() || bytes[i + 5] == b'_'))
        {
            out.push_str(&input[i..i + 5]);
            i += 5;
            // 收集键名后可能紧跟的引号/空白（如 `"token": "..."` 的闭合引号）。
            let mut wrapper = String::new();
            let mut j = i;
            while j < bytes.len() && matches!(bytes[j], b'"' | b'\'' | b' ' | b'\t') {
                wrapper.push(bytes[j] as char);
                j += 1;
            }
            if j < bytes.len() && matches!(bytes[j], b'=' | b':') {
                out.push_str(&wrapper);
                out.push(bytes[j] as char);
                j += 1;
                while j < bytes.len() && matches!(bytes[j], b' ' | b'\t' | b'"' | b'\'') {
                    out.push(bytes[j] as char);
                    j += 1;
                }
                let start = j;
                while j < bytes.len() && !is_secret_delimiter(bytes[j]) {
                    j += 1;
                }
                if j > start {
                    out.push_str("***");
                }
                i = j;
            } else {
                // 不是键值对形式：原样保留已收集的后缀并继续。
                out.push_str(&wrapper);
                i = j;
            }
            continue;
        }
        // 普通字符按 UTF-8 字符整体拷贝（i 始终位于字符边界）。
        let ch = input[i..].chars().next().expect("i 位于字符边界内");
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

/// 脱敏并截断错误文本（不用于日志落盘，只用于 `QueuedOperation::last_error` 与重试报告）。
///
/// 把 `Bearer <令牌>`、`token=...`、`token: ...`、`"token": "..."` 的值替换为 `***`，
/// 然后截断到 300 个字符（超出时末尾加 `…`）。
pub fn sanitize_error(input: &str) -> String {
    let redacted = redact_secrets(input);
    let mut out: String = redacted.chars().take(MAX_ERROR_CHARS).collect();
    if redacted.chars().count() > MAX_ERROR_CHARS {
        out.push('…');
    }
    out
}

fn validate_operation(operation_id: &str, method: &str, path: &str) -> Result<(), StoreError> {
    if operation_id.trim().is_empty() {
        return Err(StoreError::InvalidInput(
            "operation id 不能为空".to_string(),
        ));
    }
    if operation_id.len() > 128 || operation_id.chars().any(|c| c.is_control()) {
        return Err(StoreError::InvalidInput(
            "operation id 过长或包含控制字符".to_string(),
        ));
    }
    let method = method.trim();
    if method.is_empty() || method.len() > 16 || !method.bytes().all(|b| b.is_ascii_alphabetic()) {
        return Err(StoreError::InvalidInput("HTTP 方法非法".to_string()));
    }
    let path = path.trim();
    if path.is_empty() || path.len() > 2048 || path.chars().any(|c| c.is_control()) {
        return Err(StoreError::InvalidInput("请求路径非法".to_string()));
    }
    Ok(())
}

#[derive(Serialize)]
struct QueueFileRef<'a> {
    version: u32,
    operations: &'a [QueuedOperation],
}

fn default_queue_version() -> u32 {
    QUEUE_FILE_VERSION
}

#[derive(Deserialize)]
struct QueueFile {
    #[serde(default = "default_queue_version")]
    version: u32,
    #[serde(default)]
    operations: Vec<QueuedOperation>,
}

fn read_queue_file(path: &Path) -> Result<Vec<QueuedOperation>, StoreError> {
    let bytes = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(error) => return Err(io_error("读取离线队列文件失败", error)),
    };
    if bytes.is_empty() {
        return Ok(Vec::new());
    }
    let parsed: QueueFile = serde_json::from_slice(&bytes)
        .map_err(|_| StoreError::Corrupt("离线队列文件格式无效".to_string()))?;
    if parsed.version != QUEUE_FILE_VERSION {
        return Err(StoreError::Corrupt("离线队列文件版本不受支持".to_string()));
    }
    Ok(parsed.operations)
}

#[derive(Debug)]
enum Backend {
    Memory,
    File(PathBuf),
}

/// 离线操作队列（线程安全；内存或 JSON 文件后端）。
pub struct OfflineQueue {
    backend: Backend,
    inner: Mutex<Vec<QueuedOperation>>,
}

impl fmt::Debug for OfflineQueue {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let pending = self.inner.lock().map(|guard| guard.len()).ok();
        let backend = match &self.backend {
            Backend::Memory => "memory".to_string(),
            Backend::File(path) => format!("file({})", path.display()),
        };
        f.debug_struct("OfflineQueue")
            .field("backend", &backend)
            .field("pending", &pending)
            .finish()
    }
}

impl OfflineQueue {
    /// 创建空的进程内队列。
    pub fn new_memory() -> Self {
        Self {
            backend: Backend::Memory,
            inner: Mutex::new(Vec::new()),
        }
    }

    /// 打开（或创建）JSON 文件队列：文件不存在视为空队列；文件损坏或版本不支持时报错，
    /// 不会覆盖原文件。
    pub fn open_file(path: impl Into<PathBuf>) -> Result<Self, StoreError> {
        let path = path.into();
        let operations = read_queue_file(&path)?;
        Ok(Self {
            backend: Backend::File(path),
            inner: Mutex::new(operations),
        })
    }

    /// 文件后端路径；内存后端返回 `None`。
    pub fn backend_path(&self) -> Option<&Path> {
        match &self.backend {
            Backend::Memory => None,
            Backend::File(path) => Some(path.as_path()),
        }
    }

    /// 列出当前队列（按入队顺序）。
    pub fn list(&self) -> Result<Vec<QueuedOperation>, StoreError> {
        Ok(self.lock()?.clone())
    }

    /// 当前待处理数量。
    pub fn len(&self) -> Result<usize, StoreError> {
        Ok(self.lock()?.len())
    }

    /// 队列是否为空。
    pub fn is_empty(&self) -> Result<bool, StoreError> {
        Ok(self.lock()?.is_empty())
    }

    /// 按 operation id 查找。
    pub fn get(&self, operation_id: &str) -> Result<Option<QueuedOperation>, StoreError> {
        Ok(self
            .lock()?
            .iter()
            .find(|op| op.operation_id == operation_id)
            .cloned())
    }

    /// 入队一条操作（自动生成唯一 operation id；方法会归一化为大写）。
    pub fn enqueue(
        &self,
        method: &str,
        path: &str,
        body: Option<Value>,
    ) -> Result<QueuedOperation, StoreError> {
        let operation_id = new_operation_id();
        self.enqueue_with_id(&operation_id, method, path, body)
    }

    /// 用指定 operation id 幂等入队：若该 id 已存在，原样返回已有记录（不重复追加、
    /// 不覆盖 attempts/last_error/body）；否则追加新记录并持久化。
    pub fn enqueue_with_id(
        &self,
        operation_id: &str,
        method: &str,
        path: &str,
        body: Option<Value>,
    ) -> Result<QueuedOperation, StoreError> {
        let operation_id = operation_id.trim().to_string();
        validate_operation(&operation_id, method, path)?;
        let method = method.trim().to_ascii_uppercase();
        let path = path.trim().to_string();
        self.modify(move |ops| {
            if let Some(existing) = ops.iter().find(|op| op.operation_id == operation_id) {
                return Ok((existing.clone(), false));
            }
            let operation = QueuedOperation {
                operation_id,
                method,
                path,
                body,
                created_at_ms: now_ms(),
                attempts: 0,
                last_attempt_at_ms: None,
                last_error: None,
            };
            ops.push(operation.clone());
            Ok((operation, true))
        })
    }

    /// 删除一条操作；返回它是否存在并被删除。
    pub fn remove(&self, operation_id: &str) -> Result<bool, StoreError> {
        self.modify(|ops| {
            if let Some(position) = ops.iter().position(|op| op.operation_id == operation_id) {
                ops.remove(position);
                Ok((true, true))
            } else {
                Ok((false, false))
            }
        })
    }

    /// 记录一次失败：`attempts + 1`、写入当前时间与脱敏截断后的错误说明。
    /// 操作不存在时返回 `Ok(None)`。空错误文本返回 `InvalidInput`。
    pub fn mark_failed(
        &self,
        operation_id: &str,
        error: &str,
    ) -> Result<Option<QueuedOperation>, StoreError> {
        if error.trim().is_empty() {
            return Err(StoreError::InvalidInput("失败信息不能为空".to_string()));
        }
        let message = sanitize_error(error);
        self.modify(|ops| {
            if let Some(op) = ops.iter_mut().find(|op| op.operation_id == operation_id) {
                op.attempts = op.attempts.saturating_add(1);
                op.last_attempt_at_ms = Some(now_ms());
                op.last_error = Some(message.clone());
                Ok((Some(op.clone()), true))
            } else {
                Ok((None, false))
            }
        })
    }

    /// 依次重试队列中的每条操作：`send` 返回 `Ok(())` 的操作从队列删除（记入
    /// `succeeded`）；返回 `Err(e)` 的操作留在队列并记录 `attempts + 1` 与脱敏后的错误
    /// （记入 `failed`）。继续尝试后续操作；不自动重试、不启动后台线程。
    ///
    /// 若中途持久化失败，立即返回 `Err`（已成功发送但未删除的操作会留在队列中，
    /// 依赖 operation id 的幂等性在下次重试时去重）。
    pub fn retry_with<E, F>(&self, mut send: F) -> Result<RetryReport, StoreError>
    where
        E: fmt::Display,
        F: FnMut(&QueuedOperation) -> Result<(), E>,
    {
        let snapshot = self.list()?;
        let mut report = RetryReport::default();
        for operation in snapshot {
            match send(&operation) {
                Ok(()) => {
                    self.remove(&operation.operation_id)?;
                    report.succeeded.push(operation.operation_id);
                }
                Err(error) => {
                    let raw = format!("{error}");
                    let raw = if raw.trim().is_empty() {
                        "未知错误".to_string()
                    } else {
                        raw
                    };
                    let fallback = sanitize_error(&raw);
                    let updated = self.mark_failed(&operation.operation_id, &raw)?;
                    let message = updated.and_then(|op| op.last_error).unwrap_or(fallback);
                    report.failed.push(QueuedFailure {
                        operation_id: operation.operation_id,
                        message,
                    });
                }
            }
        }
        Ok(report)
    }

    fn lock(&self) -> Result<std::sync::MutexGuard<'_, Vec<QueuedOperation>>, StoreError> {
        self.inner
            .lock()
            .map_err(|_| StoreError::Io("离线队列内部锁已损坏".to_string()))
    }

    /// 串行修改内存队列；闭包返回 `(result, dirty)`。闭包报错或持久化失败时回滚内存状态。
    fn modify<R, F>(&self, f: F) -> Result<R, StoreError>
    where
        F: FnOnce(&mut Vec<QueuedOperation>) -> Result<(R, bool), StoreError>,
    {
        let mut guard = self.lock()?;
        let backup = guard.clone();
        let (result, dirty) = match f(&mut guard) {
            Ok(value) => value,
            Err(error) => {
                *guard = backup;
                return Err(error);
            }
        };
        if dirty && let Err(error) = self.persist(guard.as_slice()) {
            *guard = backup;
            return Err(error);
        }
        Ok(result)
    }

    fn persist(&self, operations: &[QueuedOperation]) -> Result<(), StoreError> {
        match &self.backend {
            Backend::Memory => Ok(()),
            Backend::File(path) => {
                let file = QueueFileRef {
                    version: QUEUE_FILE_VERSION,
                    operations,
                };
                let bytes = serde_json::to_vec(&file)
                    .map_err(|_| StoreError::Io("序列化离线队列失败".to_string()))?;
                write_private_atomic(path, &bytes)
                    .map_err(|error| io_error("写入离线队列文件失败", error))
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitize_redacts_bearer_tokens() {
        let out = sanitize_error("request failed: Authorization: Bearer abc.def-123 (401)");
        assert!(!out.contains("abc.def-123"));
        assert!(out.contains("Bearer ***"));
        assert!(out.contains("(401)"));

        // 多空格/制表符混排与大小写变化也不能漏脱敏。
        for input in [
            "Bearer  abc.def-123",
            "bearer\tabc.def-123",
            "BEARER \t abc.def-123",
        ] {
            let out = sanitize_error(input);
            assert!(!out.contains("abc.def-123"), "未脱敏: {input} -> {out}");
            assert!(out.contains("***"), "缺少掩码: {input} -> {out}");
        }
    }

    #[test]
    fn sanitize_redacts_key_value_tokens() {
        for input in [
            "token=abc123&x=1",
            "access_token=abc123; next",
            "body {\"token\": \"abc123\", \"name\": \"x\"}",
            "token: abc123",
            "access_token: 'abc123'",
        ] {
            let out = sanitize_error(input);
            assert!(!out.contains("abc123"), "未脱敏: {input} -> {out}");
            assert!(out.contains("***"), "缺少掩码: {input} -> {out}");
        }
    }

    #[test]
    fn sanitize_keeps_unrelated_words() {
        let input = "tokenizer failed; tokens=3; my_token_count=7; the bearer";
        let out = sanitize_error(input);
        assert_eq!(out, input);
    }

    #[test]
    fn sanitize_truncates_long_messages() {
        let input = "x".repeat(1000);
        let out = sanitize_error(&input);
        assert_eq!(out.chars().count(), MAX_ERROR_CHARS + 1);
        assert!(out.ends_with('…'));
    }

    #[test]
    fn sanitize_handles_multibyte_text() {
        let input = format!("失败：Bearer 密钥中文 {}", "啊".repeat(400));
        let out = sanitize_error(&input);
        assert!(!out.contains("密钥中文"));
        assert!(out.chars().count() <= MAX_ERROR_CHARS + 1);
    }

    #[test]
    fn auto_ids_are_unique() {
        let a = new_operation_id();
        let b = new_operation_id();
        assert_ne!(a, b);
        assert!(a.starts_with("op-"));
    }
}
