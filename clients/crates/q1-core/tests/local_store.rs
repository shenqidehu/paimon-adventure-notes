//! 本地存储（FileLocalStore / MemoryLocalStore）集成测试。

mod common;

#[cfg(unix)]
use std::fs;

use common::TempDir;
use q1_core::{FileLocalStore, LocalStore, MemoryLocalStore, StoreError};

#[test]
fn file_store_put_get_remove_list() {
    let dir = TempDir::new("local-store");
    let root = dir.join("cache");
    let store = FileLocalStore::new(&root);
    assert_eq!(store.root(), root.as_path());
    assert!(store.get("k1").unwrap().is_none());
    assert_eq!(store.list_keys().unwrap(), Vec::<String>::new());
    assert!(!store.remove("k1").unwrap());

    store.put("questions.page1", b"{\"items\":[]}").unwrap();
    store.put("knowledge.raw", b"\x00\x01binary").unwrap();
    assert_eq!(
        store.get("questions.page1").unwrap().unwrap(),
        b"{\"items\":[]}"
    );
    assert_eq!(
        store.get("knowledge.raw").unwrap().unwrap(),
        b"\x00\x01binary"
    );
    assert_eq!(
        store.list_keys().unwrap(),
        vec!["knowledge.raw".to_string(), "questions.page1".to_string()]
    );

    // 覆盖写。
    store.put("questions.page1", b"updated").unwrap();
    assert_eq!(store.get("questions.page1").unwrap().unwrap(), b"updated");

    assert!(store.remove("questions.page1").unwrap());
    assert!(store.get("questions.page1").unwrap().is_none());
    assert_eq!(
        store.list_keys().unwrap(),
        vec!["knowledge.raw".to_string()]
    );
}

#[test]
fn file_store_rejects_traversal_keys() {
    let dir = TempDir::new("local-store-bad");
    let store = FileLocalStore::new(dir.join("cache"));
    for bad in [
        "",
        "../escape",
        "a/b",
        "a\\b",
        "..",
        ".hidden",
        "a..b",
        "中文",
    ] {
        assert!(
            matches!(store.get(bad), Err(StoreError::InvalidKey(_))),
            "get 应拒绝 {bad:?}"
        );
        assert!(
            matches!(store.put(bad, b"x"), Err(StoreError::InvalidKey(_))),
            "put 应拒绝 {bad:?}"
        );
        assert!(
            matches!(store.remove(bad), Err(StoreError::InvalidKey(_))),
            "remove 应拒绝 {bad:?}"
        );
    }
    // 没有在根目录之外产生文件，也没有写入任何条目。
    assert!(!dir.join("escape").exists());
    assert_eq!(store.list_keys().unwrap(), Vec::<String>::new());
}

#[test]
fn file_store_persists_across_instances() {
    let dir = TempDir::new("local-store-persist");
    let root = dir.join("cache");
    {
        let store = FileLocalStore::new(&root);
        store.put("note.1", b"hello").unwrap();
    }
    let reopened = FileLocalStore::new(&root);
    assert_eq!(reopened.get("note.1").unwrap().unwrap(), b"hello");
}

#[cfg(unix)]
#[test]
fn file_store_uses_0600_permissions_on_unix() {
    use std::os::unix::fs::PermissionsExt;

    let dir = TempDir::new("local-store-mode");
    let store = FileLocalStore::new(dir.join("cache"));
    store.put("secret.note", b"local-only").unwrap();
    let path = dir.join("cache").join("secret.note");
    let mode = fs::metadata(&path).unwrap().permissions().mode() & 0o777;
    assert_eq!(mode, 0o600, "本地存储文件权限应为 0600，实际 {mode:o}");
}

#[test]
fn memory_store_roundtrip_and_validation() {
    let store = MemoryLocalStore::new();
    assert!(store.get("b").unwrap().is_none());
    store.put("b", b"2").unwrap();
    store.put("a", b"1").unwrap();
    store.put("b", b"two").unwrap();
    assert_eq!(store.get("b").unwrap().unwrap(), b"two");
    assert_eq!(
        store.list_keys().unwrap(),
        vec!["a".to_string(), "b".to_string()]
    );
    assert!(matches!(
        store.put("../x", b"x"),
        Err(StoreError::InvalidKey(_))
    ));
    assert!(store.remove("a").unwrap());
    assert!(!store.remove("a").unwrap());
    assert_eq!(store.list_keys().unwrap(), vec!["b".to_string()]);
}
