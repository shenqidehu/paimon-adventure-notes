//! 本地存储：`LocalStore` 抽象、文件实现（`FileLocalStore`）与内存实现（`MemoryLocalStore`）。
//!
//! S3 选择文件实现而不是 SQLite（`rusqlite` 留给后续按需评估，避免 Windows/Android
//! 交叉编译 bundled SQLite 的风险）；缓存/本地档案/离线队列共用 [`StoreError`] 与原子写。
//!
//! 权限：Unix 下新建文件固定 `0600`（先写同目录临时文件再 `rename` 原子替换）；
//! Windows 下没有等价的 Unix 权限位，安全性依赖调用方选择的应用私有目录 ACL。
//! 本模块不写日志，也不在错误消息里输出存储内容。

use std::collections::BTreeMap;
use std::fmt;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};

static TEMP_COUNTER: AtomicU64 = AtomicU64::new(1);

/// 本地存储 / 凭据 / 离线队列的错误类型（不含任何存储内容或令牌）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StoreError {
    /// 文件系统读写失败（说明中可能包含路径，但不包含令牌或文件内容）。
    Io(String),
    /// 文件内容不符合预期格式（不包含文件内容）。
    Corrupt(String),
    /// 存储键非法（空、过长、含路径分隔符或以点开头等）。
    InvalidKey(String),
    /// 调用参数非法（例如空令牌、空 operation id 或空重试错误）。
    InvalidInput(String),
}

impl fmt::Display for StoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(message) => write!(f, "本地存储 I/O 失败: {message}"),
            Self::Corrupt(message) => write!(f, "本地存储内容损坏: {message}"),
            Self::InvalidKey(message) => write!(f, "非法存储键: {message}"),
            Self::InvalidInput(message) => write!(f, "非法输入: {message}"),
        }
    }
}

impl std::error::Error for StoreError {}

pub(crate) fn io_error(context: &str, error: io::Error) -> StoreError {
    StoreError::Io(format!("{context}: {error}"))
}

pub(crate) fn next_temp_counter() -> u64 {
    TEMP_COUNTER.fetch_add(1, Ordering::Relaxed)
}

/// 原子写：同目录临时文件（Unix `0600`）→ 写入 → flush → sync → rename 覆盖目标。
/// 父目录不存在时自动创建。失败时尽力清理临时文件，不留下半截目标文件。
pub(crate) fn write_private_atomic(path: &Path, bytes: &[u8]) -> io::Result<()> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    let file_name = path
        .file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "存储路径缺少文件名"))?;
    let tmp_name = format!(
        ".{}.tmp-{}-{}",
        file_name.to_string_lossy(),
        std::process::id(),
        next_temp_counter()
    );
    let tmp_path = path.with_file_name(tmp_name);
    let mut options = fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let result = (|| -> io::Result<()> {
        let mut file = options.open(&tmp_path)?;
        file.write_all(bytes)?;
        file.flush()?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp_path, path)?;
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(&tmp_path);
    }
    result
}

/// 键值型本地存储抽象（字节值为准，JSON 序列化由调用方决定）。
///
/// 实现需保证键被校验（不允许路径穿越）与并发安全；`FileLocalStore` 为单进程内每次
/// 读写直接落盘（原子替换），`MemoryLocalStore` 用于测试或临时状态。
pub trait LocalStore {
    /// 读取键对应的字节；不存在返回 `Ok(None)`。
    fn get(&self, key: &str) -> Result<Option<Vec<u8>>, StoreError>;
    /// 写入（覆盖）键对应的字节。
    fn put(&self, key: &str, value: &[u8]) -> Result<(), StoreError>;
    /// 删除键；返回是否存在并被删除。
    fn remove(&self, key: &str) -> Result<bool, StoreError>;
    /// 列出全部合法键（升序）。
    fn list_keys(&self) -> Result<Vec<String>, StoreError>;
}

/// 校验存储键：非空、不超过 128 字节、仅 `[A-Za-z0-9._-]`、不能以 `.` 开头、不能是 `..`。
fn validate_key(key: &str) -> Result<(), StoreError> {
    if key.is_empty() {
        return Err(StoreError::InvalidKey("键不能为空".to_string()));
    }
    if key.len() > 128 {
        return Err(StoreError::InvalidKey(
            "键长度不能超过 128 字节".to_string(),
        ));
    }
    let valid = key
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-' | b'_'));
    if !valid || key.starts_with('.') || key.contains("..") {
        return Err(StoreError::InvalidKey(format!(
            "键 {key:?} 只允许 ASCII 字母、数字、点、短横线与下划线（不能以点开头或包含 ..）"
        )));
    }
    Ok(())
}

/// 文件型 [`LocalStore`]：每个键是 `root` 下的一个文件。
#[derive(Debug, Clone)]
pub struct FileLocalStore {
    root: PathBuf,
}

impl FileLocalStore {
    /// 以 `root` 为根目录创建（目录在首次写入时创建）。
    pub fn new(root: impl Into<PathBuf>) -> Self {
        Self { root: root.into() }
    }

    /// 根目录。
    pub fn root(&self) -> &Path {
        &self.root
    }

    fn resolve(&self, key: &str) -> Result<PathBuf, StoreError> {
        validate_key(key)?;
        Ok(self.root.join(key))
    }
}

impl LocalStore for FileLocalStore {
    fn get(&self, key: &str) -> Result<Option<Vec<u8>>, StoreError> {
        let path = self.resolve(key)?;
        match fs::read(&path) {
            Ok(bytes) => Ok(Some(bytes)),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
            Err(error) => Err(io_error("读取本地存储失败", error)),
        }
    }

    fn put(&self, key: &str, value: &[u8]) -> Result<(), StoreError> {
        let path = self.resolve(key)?;
        write_private_atomic(&path, value).map_err(|error| io_error("写入本地存储失败", error))
    }

    fn remove(&self, key: &str) -> Result<bool, StoreError> {
        let path = self.resolve(key)?;
        match fs::remove_file(&path) {
            Ok(()) => Ok(true),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(false),
            Err(error) => Err(io_error("删除本地存储失败", error)),
        }
    }

    fn list_keys(&self) -> Result<Vec<String>, StoreError> {
        let entries = match fs::read_dir(&self.root) {
            Ok(entries) => entries,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
            Err(error) => return Err(io_error("读取本地存储目录失败", error)),
        };
        let mut keys = Vec::new();
        for entry in entries {
            let entry = entry.map_err(|error| io_error("读取本地存储目录失败", error))?;
            let file_type = entry
                .file_type()
                .map_err(|error| io_error("读取本地存储目录失败", error))?;
            if !file_type.is_file() {
                continue;
            }
            let Some(name) = entry.file_name().into_string().ok() else {
                continue;
            };
            if validate_key(&name).is_ok() {
                keys.push(name);
            }
        }
        keys.sort();
        Ok(keys)
    }
}

/// 内存型 [`LocalStore`]（进程内；不持久化），用于测试或临时缓存。
#[derive(Debug, Default)]
pub struct MemoryLocalStore {
    entries: Mutex<BTreeMap<String, Vec<u8>>>,
}

impl MemoryLocalStore {
    /// 空存储。
    pub fn new() -> Self {
        Self::default()
    }

    fn lock(&self) -> Result<std::sync::MutexGuard<'_, BTreeMap<String, Vec<u8>>>, StoreError> {
        self.entries
            .lock()
            .map_err(|_| StoreError::Io("本地存储内部锁已损坏".to_string()))
    }
}

impl LocalStore for MemoryLocalStore {
    fn get(&self, key: &str) -> Result<Option<Vec<u8>>, StoreError> {
        validate_key(key)?;
        Ok(self.lock()?.get(key).cloned())
    }

    fn put(&self, key: &str, value: &[u8]) -> Result<(), StoreError> {
        validate_key(key)?;
        self.lock()?.insert(key.to_string(), value.to_vec());
        Ok(())
    }

    fn remove(&self, key: &str) -> Result<bool, StoreError> {
        validate_key(key)?;
        Ok(self.lock()?.remove(key).is_some())
    }

    fn list_keys(&self) -> Result<Vec<String>, StoreError> {
        Ok(self.lock()?.keys().cloned().collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn key_validation_rejects_traversal() {
        let long = "k".repeat(129);
        for bad in [
            "",
            "../x",
            "a/b",
            "a\\b",
            "..",
            ".hidden",
            "a..b",
            "中文",
            long.as_str(),
        ] {
            assert!(validate_key(bad).is_err(), "应拒绝键 {bad:?}");
        }
        for good in ["a", "a.b", "a-b", "a_b", "A1"] {
            assert!(validate_key(good).is_ok(), "应接受键 {good:?}");
        }
    }
}
