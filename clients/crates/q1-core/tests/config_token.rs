//! 配置规范化与凭据存储（内存/文件）集成测试。

mod common;

use std::fs;
use std::time::Duration;

use common::TempDir;
use q1_core::{
    AppConfig, DEFAULT_LOCAL_BASE_URL, DEFAULT_REQUEST_TIMEOUT, FileTokenStore, MemoryTokenStore,
    SessionToken, StoreError, TokenStore,
};

#[test]
fn app_config_defaults_to_local_and_is_editable() {
    let mut config = AppConfig::default();
    assert_eq!(config.base_url(), DEFAULT_LOCAL_BASE_URL);
    assert_eq!(config.timeout(), DEFAULT_REQUEST_TIMEOUT);
    assert_eq!(config.timeout_ms(), 15_000);
    assert_eq!(
        config.api_url("/health"),
        "http://127.0.0.1:8000/api/v1/health"
    );

    config
        .set_base_url("  http://127.0.0.1:8080/api/v1/ ")
        .unwrap();
    assert_eq!(config.base_url(), "http://127.0.0.1:8080");
    assert_eq!(
        config.api_url("/questions"),
        "http://127.0.0.1:8080/api/v1/questions"
    );
    assert_eq!(config.api_url(""), "http://127.0.0.1:8080/api/v1");

    // 非法地址不会污染已有配置。
    let error = config.set_base_url("ftp://bad.example").unwrap_err();
    assert!(error.message().contains("http"));
    assert_eq!(config.base_url(), "http://127.0.0.1:8080");
}

#[test]
fn app_config_keeps_reverse_proxy_prefix_and_timeout() {
    let config = AppConfig::with_base_url(" https://example.test/q1/ ")
        .unwrap()
        .with_timeout(Duration::from_secs(2));
    assert_eq!(config.base_url(), "https://example.test/q1");
    assert_eq!(config.timeout(), Duration::from_secs(2));
    assert_eq!(config.timeout_ms(), 2_000);
    assert_eq!(
        config.api_url("/health"),
        "https://example.test/q1/api/v1/health"
    );

    let json = serde_json::to_value(&config).unwrap();
    assert_eq!(json["base_url"], "https://example.test/q1");
    assert_eq!(json["timeout_ms"], 2_000);
    let text = json.to_string();
    for forbidden in ["token", "api_key", "secret", "password", "openai"] {
        assert!(
            !text.to_ascii_lowercase().contains(forbidden),
            "配置不应包含 {forbidden}"
        );
    }
}

#[test]
fn app_config_empty_input_uses_local_default() {
    let config = AppConfig::with_base_url("   ").unwrap();
    assert_eq!(config.base_url(), DEFAULT_LOCAL_BASE_URL);
    let config = AppConfig::with_base_url("http://127.0.0.1:9000/api/v1").unwrap();
    assert_eq!(config.base_url(), "http://127.0.0.1:9000");
}

#[test]
fn app_config_rejects_invalid_base_urls() {
    for bad in [
        "ftp://example.test",
        "ws://example.test",
        "not a url",
        "http://",
        "http:///only-path",
        "http://user:pass@example.test",
        "http://example.test/?x=1",
        "http://example.test/#fragment",
    ] {
        assert!(
            AppConfig::with_base_url(bad).is_err(),
            "应拒绝非法 base URL: {bad}"
        );
    }
}

#[test]
fn memory_token_store_roundtrip_and_empty_rejected() {
    let store = MemoryTokenStore::new();
    assert!(store.load().unwrap().is_none());

    let token = SessionToken::new("mem-secret-token");
    store.save(&token).unwrap();
    assert_eq!(
        store.load().unwrap().unwrap().expose_secret(),
        "mem-secret-token"
    );

    // Debug 不泄露令牌。
    let text = format!("{store:?}");
    assert!(!text.contains("mem-secret-token"));
    assert!(text.contains("<redacted>"));

    let error = store.save(&SessionToken::new("")).unwrap_err();
    assert!(matches!(error, StoreError::InvalidInput(_)));

    store.clear().unwrap();
    assert!(store.load().unwrap().is_none());
    // 重复清除视为成功。
    store.clear().unwrap();
}

#[test]
fn file_token_store_persists_across_instances() {
    let dir = TempDir::new("token");
    let path = dir.join("private/credentials.json");
    let store = FileTokenStore::new(&path);
    assert_eq!(store.path(), path.as_path());
    assert!(store.load().unwrap().is_none());

    store.save(&SessionToken::new("file-secret-token")).unwrap();
    assert!(path.exists());

    // 文件内容用于重启后恢复会话（明文令牌只存在于本地凭据文件）。
    let raw = fs::read_to_string(&path).unwrap();
    let parsed: serde_json::Value = serde_json::from_str(&raw).unwrap();
    assert_eq!(parsed["version"], 1);
    assert_eq!(parsed["token"], "file-secret-token");

    // 重新打开：读回同一令牌；Debug 不泄露令牌。
    let reopened = FileTokenStore::new(&path);
    assert_eq!(
        reopened.load().unwrap().unwrap().expose_secret(),
        "file-secret-token"
    );
    let text = format!("{reopened:?}");
    assert!(!text.contains("file-secret-token"));
    assert!(text.contains("credentials.json"));

    // 覆盖保存最新令牌。
    reopened
        .save(&SessionToken::new("file-secret-token-2"))
        .unwrap();
    assert_eq!(
        reopened.load().unwrap().unwrap().expose_secret(),
        "file-secret-token-2"
    );

    // 清除：文件删除，重复清除成功，读取返回 None。
    reopened.clear().unwrap();
    assert!(!path.exists());
    assert!(reopened.load().unwrap().is_none());
    reopened.clear().unwrap();

    // 空令牌拒绝保存。
    let error = reopened.save(&SessionToken::new("")).unwrap_err();
    assert!(matches!(error, StoreError::InvalidInput(_)));
}

#[test]
fn file_token_store_corrupt_file_is_reported_without_content() {
    let dir = TempDir::new("token-corrupt");
    let path = dir.join("credentials.json");
    fs::write(&path, "not-json SECRET_FILE_CONTENT").unwrap();
    let store = FileTokenStore::new(&path);

    let error = store.load().unwrap_err();
    assert!(matches!(error, StoreError::Corrupt(_)));
    assert!(!error.to_string().contains("SECRET_FILE_CONTENT"));
    assert!(!format!("{error:?}").contains("SECRET_FILE_CONTENT"));
    // 损坏文件不被覆盖。
    assert_eq!(
        fs::read_to_string(&path).unwrap(),
        "not-json SECRET_FILE_CONTENT"
    );

    for bad in [
        r#"{"version":99,"token":"tok-abc"}"#,
        r#"{"version":1,"token":""}"#,
        r#"{"token":123}"#,
    ] {
        fs::write(&path, bad).unwrap();
        let error = store.load().unwrap_err();
        assert!(matches!(error, StoreError::Corrupt(_)), "应报告损坏: {bad}");
        assert!(!error.to_string().contains("tok-abc"));
    }
}

#[cfg(unix)]
#[test]
fn file_token_store_uses_0600_permissions_on_unix() {
    use std::os::unix::fs::PermissionsExt;

    let dir = TempDir::new("token-mode");
    let path = dir.join("credentials.json");
    let store = FileTokenStore::new(&path);
    store.save(&SessionToken::new("mode-test-token")).unwrap();
    let mode = fs::metadata(&path).unwrap().permissions().mode() & 0o777;
    assert_eq!(mode, 0o600, "凭据文件权限应为 0600，实际 {mode:o}");
}
