//! 离线队列集成测试：幂等入队、列出/删除、失败记录、重试、文件持久化与错误脱敏。

mod common;

use std::fs;

use common::TempDir;
use q1_core::{OfflineQueue, StoreError, sanitize_error};
use serde_json::json;

#[test]
fn memory_queue_enqueue_is_idempotent_by_operation_id() {
    let queue = OfflineQueue::new_memory();
    assert!(queue.is_empty().unwrap());
    assert_eq!(queue.backend_path(), None);

    let op = queue
        .enqueue_with_id("op-1", "post", "/questions", Some(json!({"stem": "1+1"})))
        .unwrap();
    assert_eq!(op.operation_id, "op-1");
    assert_eq!(op.method, "POST");
    assert_eq!(op.path, "/questions");
    assert_eq!(op.attempts, 0);
    assert!(op.last_error.is_none());
    assert!(op.last_attempt_at_ms.is_none());
    assert_eq!(op.body, Some(json!({"stem": "1+1"})));
    assert!(op.created_at_ms > 0);

    // 同 id 重复入队：返回已有记录，不追加、不覆盖 body/重试状态。
    queue.mark_failed("op-1", "network down").unwrap();
    let again = queue
        .enqueue_with_id("op-1", "DELETE", "/other", None)
        .unwrap();
    assert_eq!(again.method, "POST");
    assert_eq!(again.path, "/questions");
    assert_eq!(again.attempts, 1);
    assert_eq!(again.last_error.as_deref(), Some("network down"));
    assert!(again.last_attempt_at_ms.is_some());
    assert_eq!(again.body, Some(json!({"stem": "1+1"})));
    assert_eq!(queue.len().unwrap(), 1);

    let second = queue
        .enqueue_with_id("op-2", "patch", "/questions/q-1", None)
        .unwrap();
    assert_eq!(second.method, "PATCH");
    assert_eq!(second.path, "/questions/q-1");
    assert_eq!(second.body, None);
    let list = queue.list().unwrap();
    assert_eq!(
        list.iter()
            .map(|op| op.operation_id.as_str())
            .collect::<Vec<_>>(),
        vec!["op-1", "op-2"]
    );
}

#[test]
fn auto_enqueue_generates_unique_ids_and_validates_input() {
    let queue = OfflineQueue::new_memory();
    let first = queue.enqueue("post", "/questions", None).unwrap();
    let second = queue.enqueue("post", "/questions", None).unwrap();
    assert_ne!(first.operation_id, second.operation_id);
    assert!(first.operation_id.starts_with("op-"));
    assert_eq!(first.method, "POST");
    assert_eq!(queue.len().unwrap(), 2);

    assert!(matches!(
        queue.enqueue_with_id("  ", "POST", "/x", None),
        Err(StoreError::InvalidInput(_))
    ));
    assert!(matches!(
        queue.enqueue_with_id("op-x", "", "/x", None),
        Err(StoreError::InvalidInput(_))
    ));
    assert!(matches!(
        queue.enqueue_with_id("op-x", "P0ST", "/x", None),
        Err(StoreError::InvalidInput(_))
    ));
    assert!(matches!(
        queue.enqueue_with_id("op-x", "POST", "  ", None),
        Err(StoreError::InvalidInput(_))
    ));
    assert!(matches!(
        queue.enqueue_with_id("op-x", "POST", "/a\nb", None),
        Err(StoreError::InvalidInput(_))
    ));
    assert!(matches!(
        queue.mark_failed("op-x", "   "),
        Err(StoreError::InvalidInput(_))
    ));
    assert_eq!(queue.len().unwrap(), 2);
    assert!(queue.get("op-x").unwrap().is_none());
}

#[test]
fn remove_and_missing_operations_are_handled() {
    let queue = OfflineQueue::new_memory();
    let op = queue.enqueue_with_id("op-1", "POST", "/x", None).unwrap();
    assert_eq!(
        queue.get(&op.operation_id).unwrap().unwrap().operation_id,
        "op-1"
    );
    assert!(queue.remove("op-1").unwrap());
    assert!(!queue.remove("op-1").unwrap());
    assert!(queue.get("op-1").unwrap().is_none());
    assert!(queue.is_empty().unwrap());
    // 失败记录针对不存在的操作：返回 None，不新增条目。
    assert!(queue.mark_failed("missing", "boom").unwrap().is_none());
    assert_eq!(queue.len().unwrap(), 0);
}

#[test]
fn retry_with_removes_success_keeps_failures_and_redacts_errors() {
    let queue = OfflineQueue::new_memory();
    queue.enqueue_with_id("op-ok", "POST", "/a", None).unwrap();
    queue
        .enqueue_with_id("op-fail", "POST", "/b", Some(json!({"x": 1})))
        .unwrap();
    queue
        .enqueue_with_id("op-ok-2", "PATCH", "/c", None)
        .unwrap();

    let mut seen: Vec<String> = Vec::new();
    let report = queue
        .retry_with(|op| -> Result<(), String> {
            seen.push(op.operation_id.clone());
            if op.operation_id == "op-fail" {
                Err("HTTP 401 Authorization: Bearer leaked-token-abc (token=leaked-2)".to_string())
            } else {
                Ok(())
            }
        })
        .unwrap();
    assert_eq!(seen, vec!["op-ok", "op-fail", "op-ok-2"]);
    assert_eq!(report.succeeded, vec!["op-ok", "op-ok-2"]);
    assert!(!report.is_complete());
    assert_eq!(report.failed.len(), 1);
    assert_eq!(report.failed[0].operation_id, "op-fail");
    assert!(!report.failed[0].message.contains("leaked-token-abc"));
    assert!(!report.failed[0].message.contains("leaked-2"));
    assert!(report.failed[0].message.contains("Bearer ***"));
    assert!(report.failed[0].message.contains("token=***"));

    // 队列只剩失败项：attempts=1，错误已脱敏，记录了尝试时间。
    let remaining = queue.list().unwrap();
    assert_eq!(remaining.len(), 1);
    let failed = &remaining[0];
    assert_eq!(failed.operation_id, "op-fail");
    assert_eq!(failed.attempts, 1);
    assert!(failed.last_attempt_at_ms.is_some());
    let last_error = failed.last_error.as_deref().unwrap();
    assert!(!last_error.contains("leaked-token-abc"));
    assert!(!last_error.contains("leaked-2"));
    assert!(!format!("{failed:?}").contains("leaked-token-abc"));
    // 队列 Debug 只显示后端与数量，不打印操作内容/请求体。
    let queue_debug = format!("{queue:?}");
    assert!(queue_debug.contains("pending: Some(1)"));
    assert!(!queue_debug.contains("\"x\""));

    // 第二次重试仍失败 → attempts=2。
    let report = queue
        .retry_with(|_op| -> Result<(), String> { Err("还是失败".to_string()) })
        .unwrap();
    assert!(report.succeeded.is_empty());
    assert_eq!(report.failed.len(), 1);
    assert_eq!(report.failed[0].message, "还是失败");
    assert_eq!(queue.list().unwrap()[0].attempts, 2);

    // 第三次重试成功 → 从队列移除，报告完成。
    let report = queue
        .retry_with(|_op| -> Result<(), String> { Ok(()) })
        .unwrap();
    assert_eq!(report.succeeded, vec!["op-fail"]);
    assert!(report.is_complete());
    assert!(queue.is_empty().unwrap());
}

#[test]
fn retry_with_handles_empty_error_message() {
    let queue = OfflineQueue::new_memory();
    queue.enqueue_with_id("op-1", "POST", "/a", None).unwrap();
    let report = queue
        .retry_with(|_op| -> Result<(), String> { Err(String::new()) })
        .unwrap();
    assert_eq!(report.failed.len(), 1);
    assert!(!report.failed[0].message.is_empty());
    assert_eq!(queue.list().unwrap()[0].attempts, 1);
}

#[test]
fn file_queue_persists_idempotency_and_attempts() {
    let dir = TempDir::new("queue");
    let path = dir.join("offline/queue.json");
    {
        let queue = OfflineQueue::open_file(&path).unwrap();
        assert!(queue.is_empty().unwrap());
        assert_eq!(queue.backend_path(), Some(path.as_path()));
        queue
            .enqueue_with_id(
                "op-persist",
                "post",
                "/questions",
                Some(json!({"stem": "persist me"})),
            )
            .unwrap();
        queue
            .enqueue_with_id(
                "op-persist",
                "post",
                "/questions",
                Some(json!({"stem": "dup"})),
            )
            .unwrap();
        let report = queue
            .retry_with(|_op| -> Result<(), String> { Err("offline".to_string()) })
            .unwrap();
        assert_eq!(report.failed.len(), 1);
    }

    // 重新打开：幂等状态、重试次数与脱敏错误都还在。
    let reopened = OfflineQueue::open_file(&path).unwrap();
    let list = reopened.list().unwrap();
    assert_eq!(list.len(), 1);
    assert_eq!(list[0].operation_id, "op-persist");
    assert_eq!(list[0].method, "POST");
    assert_eq!(list[0].attempts, 1);
    assert_eq!(list[0].last_error.as_deref(), Some("offline"));
    assert_eq!(list[0].body, Some(json!({"stem": "persist me"})));

    // 文件是带 version 的 JSON，Debug 不泄露操作内容。
    let raw = fs::read_to_string(&path).unwrap();
    let parsed: serde_json::Value = serde_json::from_str(&raw).unwrap();
    assert_eq!(parsed["version"], 1);
    assert_eq!(parsed["operations"][0]["operation_id"], "op-persist");
    assert!(!format!("{reopened:?}").contains("persist me"));

    // 幂等重复入队不覆盖已有 body/attempts。
    let again = reopened
        .enqueue_with_id("op-persist", "DELETE", "/ignored", None)
        .unwrap();
    assert_eq!(again.body, Some(json!({"stem": "persist me"})));
    assert_eq!(again.attempts, 1);
    assert_eq!(reopened.len().unwrap(), 1);

    // 删除后持久化。
    assert!(reopened.remove("op-persist").unwrap());
    drop(reopened);
    let third = OfflineQueue::open_file(&path).unwrap();
    assert!(third.is_empty().unwrap());
}

#[test]
fn corrupt_queue_file_is_not_overwritten() {
    let dir = TempDir::new("queue-corrupt");
    let path = dir.join("queue.json");
    fs::write(&path, "definitely not json SECRET").unwrap();
    let error = OfflineQueue::open_file(&path).unwrap_err();
    assert!(matches!(error, StoreError::Corrupt(_)));
    assert!(!error.to_string().contains("SECRET"));
    assert_eq!(
        fs::read_to_string(&path).unwrap(),
        "definitely not json SECRET"
    );

    fs::write(&path, r#"{"version":99,"operations":[]}"#).unwrap();
    let error = OfflineQueue::open_file(&path).unwrap_err();
    assert!(matches!(error, StoreError::Corrupt(_)));
    assert_eq!(
        fs::read_to_string(&path).unwrap(),
        r#"{"version":99,"operations":[]}"#
    );

    // 空文件视为空队列（不下结论为损坏）。
    fs::write(&path, "").unwrap();
    let queue = OfflineQueue::open_file(&path).unwrap();
    assert!(queue.is_empty().unwrap());
}

#[cfg(unix)]
#[test]
fn file_queue_uses_0600_permissions_on_unix() {
    use std::os::unix::fs::PermissionsExt;

    let dir = TempDir::new("queue-mode");
    let path = dir.join("queue.json");
    let queue = OfflineQueue::open_file(&path).unwrap();
    queue.enqueue("POST", "/questions", None).unwrap();
    let mode = fs::metadata(&path).unwrap().permissions().mode() & 0o777;
    assert_eq!(mode, 0o600, "离线队列文件权限应为 0600，实际 {mode:o}");
}

#[test]
fn sanitize_error_redacts_and_truncates() {
    let out = sanitize_error("request failed: Authorization: Bearer abc.def-123 (401)");
    assert!(!out.contains("abc.def-123"));
    assert!(out.contains("Bearer ***"));
    assert!(out.contains("(401)"));

    let long = format!("Bearer top-secret {}", "x".repeat(500));
    let out = sanitize_error(&long);
    assert!(!out.contains("top-secret"));
    assert!(out.chars().count() <= 301);
    assert!(out.ends_with('…'));

    let out = sanitize_error(r#"{"access_token": "abc123", "x": 1}"#);
    assert!(!out.contains("abc123"));
    assert!(out.contains("***"));
}
