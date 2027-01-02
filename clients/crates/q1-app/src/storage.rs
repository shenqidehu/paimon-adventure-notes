//! 本机轻量持久化：星卡进度（`starcard_progress.json`）与行囊本机状态（`bag_state.json`）。
//!
//! - 目录解析：`Q1_DATA_DIR` 优先（Android 壳启动时设为应用内部数据目录），其次 `Q1_HOME`；
//!   都未设置时不落盘（内存态，离线演示 / 单元测试默认如此）。
//! - 只写两个小 JSON；标准库 + `serde_json`，不引入额外依赖；任何 IO / 解析失败都静默降级为内存态，
//!   不 panic、不影响界面。
//! - 上传：这两份状态只在本机，不上传服务端。

use std::path::{Path, PathBuf};

use serde_json::Value;

/// 星卡进度文件名。
pub const STAR_FILE: &str = "starcard_progress.json";
/// 行囊本机状态文件名。
pub const BAG_FILE: &str = "bag_state.json";

/// 本机数据目录（`Q1_DATA_DIR` → `Q1_HOME`；都没有 / 为空 → None）。
pub fn data_dir() -> Option<PathBuf> {
    for key in ["Q1_DATA_DIR", "Q1_HOME"] {
        if let Ok(raw) = std::env::var(key) {
            let trimmed = raw.trim();
            if !trimmed.is_empty() {
                return Some(PathBuf::from(trimmed));
            }
        }
    }
    None
}

/// 读取 `dir/name` 的 JSON；缺失 / 不可读 / 解析失败返回 None。
pub fn load_json(dir: &Path, name: &str) -> Option<Value> {
    let text = std::fs::read_to_string(dir.join(name)).ok()?;
    serde_json::from_str(&text).ok()
}

/// 写入 `dir/name`（先写临时文件再原子重命名）；失败返回 false（不 panic）。
pub fn save_json(dir: &Path, name: &str, value: &Value) -> bool {
    if std::fs::create_dir_all(dir).is_err() {
        return false;
    }
    let tmp = dir.join(format!("{name}.tmp"));
    let target = dir.join(name);
    if std::fs::write(&tmp, value.to_string()).is_err() {
        let _ = std::fs::remove_file(&tmp);
        return false;
    }
    if std::fs::rename(&tmp, &target).is_err() {
        let _ = std::fs::remove_file(&tmp);
        return false;
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn temp_dir(tag: &str) -> PathBuf {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        std::env::temp_dir().join(format!(
            "q1app-storage-{tag}-{}-{nanos}",
            std::process::id()
        ))
    }

    #[test]
    fn save_then_load_roundtrips() {
        let dir = temp_dir("roundtrip");
        let v = json!({"version": 1, "index": 2, "marks": ["remembered"]});
        assert!(save_json(&dir, STAR_FILE, &v));
        assert_eq!(load_json(&dir, STAR_FILE), Some(v));
        // 覆盖写（再次保存）也成功。
        let v2 = json!({"version": 1, "index": 3});
        assert!(save_json(&dir, STAR_FILE, &v2));
        assert_eq!(load_json(&dir, STAR_FILE), Some(v2));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn missing_or_corrupt_file_returns_none() {
        let dir = temp_dir("corrupt");
        assert_eq!(load_json(&dir, STAR_FILE), None);
        assert!(std::fs::create_dir_all(&dir).is_ok());
        assert!(std::fs::write(dir.join(BAG_FILE), "{not json").is_ok());
        assert_eq!(load_json(&dir, BAG_FILE), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn save_into_file_path_fails_without_panic() {
        // 目录位置被一个普通文件占用：create_dir_all 失败 → 返回 false，不 panic。
        let dir = temp_dir("blocked");
        let parent = dir.parent().expect("parent").to_path_buf();
        let blocker = parent.join(format!("q1app-storage-blocker-{}.txt", std::process::id()));
        assert!(std::fs::write(&blocker, "x").is_ok());
        assert!(!save_json(&blocker, STAR_FILE, &json!({"a": 1})));
        let _ = std::fs::remove_file(&blocker);
    }
}
