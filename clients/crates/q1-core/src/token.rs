//! 会话凭据：`SessionToken`（脱敏）与 `TokenStore`（内存/文件实现）。
//!
//! 安全约定：
//! - `SessionToken` 的 `Debug`/`Display` 永远输出 `SessionToken(<redacted>)`，且**不实现
//!   `Serialize`**，避免令牌意外进入日志、错误或 JSON；只有显式
//!   [`SessionToken::expose_secret`] 才返回明文（用于设置 Authorization 头与凭据落盘）。
//! - `FileTokenStore` 把令牌写入调用方给定的本地凭据文件（JSON，Unix 权限 `0600`，
//!   原子替换写入）；文件路径应由应用选择私有目录（Windows 依赖该目录 ACL）。
//! - 本模块不写日志；错误消息只含分类与路径，不含令牌或文件内容。

use std::fmt;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use serde::{Deserialize, Deserializer, Serialize};

use crate::store::{StoreError, io_error, write_private_atomic};

/// 凭据文件格式版本。
const TOKEN_FILE_VERSION: u32 = 1;

/// 会话 Bearer 令牌。
///
/// `Debug`/`Display` 始终脱敏；不实现 `Serialize`。
#[derive(Clone, PartialEq, Eq)]
pub struct SessionToken(String);

impl SessionToken {
    /// 包装明文令牌。
    pub fn new(token: impl Into<String>) -> Self {
        Self(token.into())
    }

    /// 取明文令牌（仅用于 Authorization 头或显式凭据落盘）。
    pub fn expose_secret(&self) -> &str {
        &self.0
    }

    /// 是否为空令牌。
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

impl fmt::Debug for SessionToken {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("SessionToken(<redacted>)")
    }
}

impl fmt::Display for SessionToken {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("SessionToken(<redacted>)")
    }
}

impl<'de> Deserialize<'de> for SessionToken {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let raw = String::deserialize(deserializer)?;
        Ok(Self(raw))
    }
}

/// 会话令牌存储接口。
pub trait TokenStore {
    /// 读取已保存令牌；不存在返回 `Ok(None)`。
    fn load(&self) -> Result<Option<SessionToken>, StoreError>;
    /// 保存令牌（空令牌返回 `InvalidInput`）。
    fn save(&self, token: &SessionToken) -> Result<(), StoreError>;
    /// 清除令牌；本来就不存在时视为成功。
    fn clear(&self) -> Result<(), StoreError>;
}

/// 进程内内存令牌存储（不持久化，`Debug` 中令牌脱敏）。
#[derive(Debug, Default)]
pub struct MemoryTokenStore {
    token: Mutex<Option<SessionToken>>,
}

impl MemoryTokenStore {
    /// 空存储。
    pub fn new() -> Self {
        Self::default()
    }

    fn lock(&self) -> Result<std::sync::MutexGuard<'_, Option<SessionToken>>, StoreError> {
        self.token
            .lock()
            .map_err(|_| StoreError::Io("凭据存储内部锁已损坏".to_string()))
    }
}

impl TokenStore for MemoryTokenStore {
    fn load(&self) -> Result<Option<SessionToken>, StoreError> {
        Ok(self.lock()?.clone())
    }

    fn save(&self, token: &SessionToken) -> Result<(), StoreError> {
        if token.is_empty() {
            return Err(StoreError::InvalidInput("会话令牌不能为空".to_string()));
        }
        *self.lock()? = Some(token.clone());
        Ok(())
    }

    fn clear(&self) -> Result<(), StoreError> {
        *self.lock()? = None;
        Ok(())
    }
}

/// 文件型令牌存储：JSON `{"version":1,"token":"..."}`，Unix 权限 `0600`，原子替换写入。
#[derive(Debug, Clone)]
pub struct FileTokenStore {
    path: PathBuf,
}

#[derive(Serialize)]
struct TokenFileRef<'a> {
    version: u32,
    token: &'a str,
}

#[derive(Deserialize)]
struct TokenFile {
    #[serde(default)]
    version: Option<u32>,
    token: String,
}

impl FileTokenStore {
    /// 以给定凭据文件路径创建（文件在首次 `save` 时创建，父目录自动创建）。
    pub fn new(path: impl Into<PathBuf>) -> Self {
        Self { path: path.into() }
    }

    /// 凭据文件路径。
    pub fn path(&self) -> &Path {
        &self.path
    }
}

impl TokenStore for FileTokenStore {
    fn load(&self) -> Result<Option<SessionToken>, StoreError> {
        let bytes = match fs::read(&self.path) {
            Ok(bytes) => bytes,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
            Err(error) => return Err(io_error("读取凭据文件失败", error)),
        };
        let parsed: TokenFile = serde_json::from_slice(&bytes)
            .map_err(|_| StoreError::Corrupt("凭据文件格式无效".to_string()))?;
        if parsed.version.unwrap_or(TOKEN_FILE_VERSION) != TOKEN_FILE_VERSION {
            return Err(StoreError::Corrupt("凭据文件版本不受支持".to_string()));
        }
        if parsed.token.is_empty() {
            return Err(StoreError::Corrupt("凭据文件中的令牌为空".to_string()));
        }
        Ok(Some(SessionToken::new(parsed.token)))
    }

    fn save(&self, token: &SessionToken) -> Result<(), StoreError> {
        if token.is_empty() {
            return Err(StoreError::InvalidInput("会话令牌不能为空".to_string()));
        }
        let file = TokenFileRef {
            version: TOKEN_FILE_VERSION,
            token: token.expose_secret(),
        };
        let bytes =
            serde_json::to_vec(&file).map_err(|_| StoreError::Io("序列化凭据失败".to_string()))?;
        write_private_atomic(&self.path, &bytes)
            .map_err(|error| io_error("写入凭据文件失败", error))
    }

    fn clear(&self) -> Result<(), StoreError> {
        match fs::remove_file(&self.path) {
            Ok(()) => Ok(()),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(error) => Err(io_error("清除凭据文件失败", error)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_debug_and_display_are_redacted() {
        let token = SessionToken::new("secret-token-value-123");
        assert_eq!(token.expose_secret(), "secret-token-value-123");
        assert_eq!(format!("{token:?}"), "SessionToken(<redacted>)");
        assert_eq!(format!("{token}"), "SessionToken(<redacted>)");
        assert!(!format!("{token:?} {token}").contains("secret-token-value-123"));
    }

    #[test]
    fn memory_store_roundtrip() {
        let store = MemoryTokenStore::new();
        assert!(store.load().unwrap().is_none());
        let token = SessionToken::new("tok-1");
        store.save(&token).unwrap();
        assert_eq!(
            store.load().unwrap().as_ref().map(|t| t.expose_secret()),
            Some("tok-1")
        );
        assert!(!format!("{store:?}").contains("tok-1"));
        store.clear().unwrap();
        assert!(store.load().unwrap().is_none());
    }

    #[test]
    fn memory_store_rejects_empty_token() {
        let store = MemoryTokenStore::new();
        assert!(matches!(
            store.save(&SessionToken::new("")),
            Err(StoreError::InvalidInput(_))
        ));
    }
}
