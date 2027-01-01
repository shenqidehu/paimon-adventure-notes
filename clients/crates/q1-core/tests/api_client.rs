//! API 客户端集成测试：本地 mock HTTP 服务器（std::net::TcpListener）验证
//! 成功/统一错误/401/非统一错误/超时/连接失败/参数编码/凭据脱敏。

mod common;

use std::time::Duration;

use common::{MockReply, MockServer};
use q1_core::{
    ApiClient, AppConfig, ClientError, KnowledgeEdgeQuery, KnowledgeNodeQuery, LoginRequest,
    PendingQuery, QuestionQuery, QuestionTypeQuery, RegisterRequest, RubricQuery, SessionToken,
    TeachingPathQuery,
};
use serde_json::{Value, json};

fn user_json() -> Value {
    json!({
        "id": "u-1",
        "username": "alice",
        "role": "admin",
        "display_name": "Alice",
        "created_at": "2026-12-31T00:00:00Z"
    })
}

#[test]
fn health_and_capabilities_success_with_headers() {
    let server = MockServer::start(|req| match req.path.as_str() {
        "/api/v1/health" => MockReply::json(200, json!({"status": "ok", "version": "0.1.0"})),
        "/api/v1/capabilities" => MockReply::json(
            200,
            json!({"instance_role": "self_hosted", "upstream_publish": false, "features": ["health"]}),
        ),
        _ => MockReply::json(
            404,
            json!({"error": {"code": "NOT_FOUND", "message": "not found", "details": {}}}),
        ),
    });
    let client = ApiClient::with_base_url(&server.base_url).unwrap();

    let health = client.health().unwrap();
    assert_eq!(health.status, "ok");
    assert_eq!(health.version, "0.1.0");

    let capabilities = client.capabilities().unwrap();
    assert_eq!(capabilities.instance_role, "self_hosted");
    assert!(!capabilities.upstream_publish);
    assert_eq!(capabilities.features, vec!["health".to_string()]);

    let requests = server.requests();
    assert_eq!(requests.len(), 2);
    assert_eq!(requests[0].method, "GET");
    assert_eq!(requests[0].path, "/api/v1/health");
    assert_eq!(requests[0].query, "");
    assert_eq!(requests[0].header("authorization"), None);
    assert!(
        requests[0]
            .header("user-agent")
            .unwrap()
            .starts_with("PaimonAdventureNotes/")
    );
    assert_eq!(requests[1].method, "GET");
    assert_eq!(requests[1].path, "/api/v1/capabilities");
}

#[test]
fn register_login_me_logout_flow_and_token_redaction() {
    let server = MockServer::start(|req| match (req.method.as_str(), req.path.as_str()) {
        ("POST", "/api/v1/auth/register") => MockReply::json(201, user_json()),
        ("POST", "/api/v1/auth/login") => MockReply::json(
            200,
            json!({
                "token": "tok-secret-123",
                "token_type": "bearer",
                "expires_at": "2027-01-01T00:00:00Z",
                "user": {
                    "id": "u-1",
                    "username": "alice",
                    "role": "admin",
                    "display_name": null,
                    "created_at": "2026-12-31T00:00:00Z"
                }
            }),
        ),
        ("GET", "/api/v1/auth/me") => MockReply::json(
            200,
            json!({
                "id": "u-1",
                "username": "alice",
                "role": "admin",
                "display_name": null,
                "created_at": "2026-12-31T00:00:00Z"
            }),
        ),
        ("POST", "/api/v1/auth/logout") => MockReply::empty(204),
        ("GET", "/api/v1/health") => {
            MockReply::json(200, json!({"status": "ok", "version": "0.1.0"}))
        }
        _ => MockReply::json(
            404,
            json!({"error": {"code": "NOT_FOUND", "message": "not found", "details": {}}}),
        ),
    });
    let mut client = ApiClient::with_base_url(&server.base_url).unwrap();

    // 注册：公开请求，不附 Authorization；请求体字段正确。
    let register = RegisterRequest::new("alice", "password123").with_display_name("Alice");
    assert!(!format!("{register:?}").contains("password123"));
    let user = client.register(&register).unwrap();
    assert_eq!(user.id, "u-1");
    assert_eq!(user.role, "admin");
    assert_eq!(user.display_name.as_deref(), Some("Alice"));
    assert!(!client.has_token());

    // 登录：成功后客户端持有令牌；Debug 输出脱敏。
    let login = LoginRequest::new("alice", "password123");
    assert!(!format!("{login:?}").contains("password123"));
    let session = client.login(&login).unwrap();
    assert_eq!(session.token.expose_secret(), "tok-secret-123");
    assert_eq!(session.token_type, "bearer");
    assert_eq!(session.user.username, "alice");
    assert!(client.has_token());
    assert_eq!(client.token().unwrap().expose_secret(), "tok-secret-123");

    let debug_text = format!("{client:?} | {session:?} | {user:?}");
    assert!(
        !debug_text.contains("tok-secret-123"),
        "Debug 不应泄露令牌: {debug_text}"
    );
    assert!(debug_text.contains("<redacted>"));

    // 需要认证的请求带 Bearer。
    let me = client.me().unwrap();
    assert_eq!(me.username, "alice");
    assert_eq!(me.display_name, None);

    // 退出：204 无响应体，成功后清除本地令牌。
    client.logout().unwrap();
    assert!(!client.has_token());
    assert!(client.token().is_none());

    // 退出后请求不再携带 Authorization。
    client.health().unwrap();

    let requests = server.requests();
    assert_eq!(requests.len(), 5);

    assert_eq!(requests[0].method, "POST");
    assert_eq!(requests[0].path, "/api/v1/auth/register");
    assert_eq!(requests[0].header("authorization"), None);
    assert!(
        requests[0]
            .header("content-type")
            .unwrap()
            .starts_with("application/json")
    );
    let body = requests[0].json_body();
    assert_eq!(body["username"], "alice");
    assert_eq!(body["password"], "password123");
    assert_eq!(body["display_name"], "Alice");

    assert_eq!(requests[1].method, "POST");
    assert_eq!(requests[1].path, "/api/v1/auth/login");
    assert_eq!(requests[1].header("authorization"), None);
    assert_eq!(requests[1].json_body()["username"], "alice");
    assert_eq!(requests[1].json_body()["password"], "password123");

    assert_eq!(requests[2].method, "GET");
    assert_eq!(requests[2].path, "/api/v1/auth/me");
    assert_eq!(
        requests[2].header("authorization"),
        Some("Bearer tok-secret-123")
    );

    assert_eq!(requests[3].method, "POST");
    assert_eq!(requests[3].path, "/api/v1/auth/logout");
    assert_eq!(
        requests[3].header("authorization"),
        Some("Bearer tok-secret-123")
    );

    assert_eq!(requests[4].path, "/api/v1/health");
    assert_eq!(requests[4].header("authorization"), None);
}

#[test]
fn unified_error_is_parsed_into_typed_error() {
    let server = MockServer::start(|_| {
        MockReply::json(
            422,
            json!({
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "limit 超出范围",
                    "details": {"field": "limit"}
                }
            }),
        )
    });
    let client = ApiClient::with_base_url(&server.base_url).unwrap();
    let error = client.health().unwrap_err();

    assert!(error.is_api());
    assert!(!error.is_unauthorized());
    assert_eq!(error.status(), Some(422));
    assert_eq!(error.code(), Some("VALIDATION_ERROR"));
    assert_eq!(error.details(), Some(&json!({"field": "limit"})));
    let ClientError::Api(body) = &error else {
        panic!("应为类型化 API 错误: {error:?}");
    };
    assert_eq!(body.status, 422);
    assert_eq!(body.message, "limit 超出范围");

    let text = error.to_string();
    assert!(text.contains("422"));
    assert!(text.contains("VALIDATION_ERROR"));
    assert!(text.contains("limit 超出范围"));
}

#[test]
fn unauthorized_401_is_detected_and_logout_keeps_token_on_failure() {
    let server = MockServer::start(|_| {
        MockReply::json(
            401,
            json!({"error": {"code": "UNAUTHENTICATED", "message": "missing or invalid token", "details": {}}}),
        )
    });
    let mut client = ApiClient::with_base_url(&server.base_url).unwrap();
    client.set_token(Some(SessionToken::new("tok-expired-xyz")));

    let error = client.me().unwrap_err();
    assert!(error.is_unauthorized());
    assert_eq!(error.status(), Some(401));
    assert_eq!(error.code(), Some("UNAUTHENTICATED"));
    assert!(!format!("{error:?} {error}").contains("tok-expired-xyz"));

    // 服务端 401：logout 返回错误且不清本地令牌（调用方可 clear_token 强制本地登出）。
    let error = client.logout().unwrap_err();
    assert!(error.is_unauthorized());
    assert!(client.has_token());

    // 未登录时 logout 在客户端直接拒绝，不发请求。
    client.clear_token();
    let error = client.logout().unwrap_err();
    assert!(matches!(error, ClientError::InvalidRequest { .. }));
    assert_eq!(server.request_count(), 2);
}

#[test]
fn non_unified_error_does_not_echo_response_body() {
    let server =
        MockServer::start(|_| MockReply::text(500, "INTERNAL_SECRET_STACKTRACE_DO_NOT_ECHO"));
    let client = ApiClient::with_base_url(&server.base_url).unwrap();
    let error = client.health().unwrap_err();

    let ClientError::Api(body) = &error else {
        panic!("应降级为 API 错误: {error:?}");
    };
    assert_eq!(body.status, 500);
    assert_eq!(body.code, "HTTP_500");
    assert_eq!(body.details, json!({}));
    assert_eq!(error.status(), Some(500));
    let text = format!("{error} / {error:?}");
    assert!(!text.contains("INTERNAL_SECRET_STACKTRACE_DO_NOT_ECHO"));
}

#[test]
fn success_with_invalid_json_is_decode_error() {
    let server = MockServer::start(|_| MockReply::json(200, json!({"unexpected": true})));
    let client = ApiClient::with_base_url(&server.base_url).unwrap();
    let error = client.health().unwrap_err();
    assert!(matches!(error, ClientError::Decode { status: 200, .. }));
    assert!(!error.to_string().contains("unexpected"));
}

#[test]
fn slow_response_is_timeout_error() {
    let server = MockServer::start(|_| {
        MockReply::json(200, json!({"status": "ok", "version": "0.1.0"}))
            .with_delay(Duration::from_millis(600))
    });
    let config = AppConfig::with_base_url(&server.base_url)
        .unwrap()
        .with_timeout(Duration::from_millis(120));
    let client = ApiClient::new(config).unwrap();

    let error = client.health().unwrap_err();
    assert!(error.is_timeout(), "应为超时错误: {error:?}");
    assert!(matches!(error, ClientError::Timeout { .. }));
    assert_eq!(error.status(), None);
    assert!(!error.is_network());
    server.wait_for_requests(1);
}

#[test]
fn refused_connection_is_network_error() {
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    drop(listener);
    let config = AppConfig::with_base_url(&format!("http://{addr}"))
        .unwrap()
        // Windows 对回环未监听端口的拒绝可能先经历约 2 秒重试，这里给足时间让
        // 操作系统返回连接拒绝（is_connect），而不是客户端超时（is_timeout）。
        .with_timeout(Duration::from_millis(10_000));
    let client = ApiClient::new(config).unwrap();

    let error = client.health().unwrap_err();
    assert!(error.is_network(), "应为网络错误: {error:?}");
    assert!(matches!(error, ClientError::Network { .. }));
    assert!(!error.is_timeout());
    assert_eq!(error.status(), None);
}

#[test]
fn read_only_endpoints_route_query_and_encoding() {
    let server = MockServer::start(|req| {
        let list_paths = [
            "/api/v1/questions",
            "/api/v1/knowledge-nodes",
            "/api/v1/knowledge-edges",
            "/api/v1/reviews/pending",
            "/api/v1/rubrics",
            "/api/v1/question-types",
            "/api/v1/teaching-paths",
        ];
        if list_paths.contains(&req.path.as_str()) {
            MockReply::json(200, json!({"items": [{"id": "x"}], "next_cursor": "cur-2"}))
        } else {
            MockReply::json(200, json!({"id": "detail-1"}))
        }
    });
    let mut client = ApiClient::with_base_url(&server.base_url).unwrap();
    client.set_token(Some(SessionToken::new("tok-ro")));

    let page = client
        .list_questions(&QuestionQuery {
            subject: Some("physics".into()),
            limit: Some(10),
            cursor: Some("cur-1".into()),
            ..Default::default()
        })
        .unwrap();
    assert_eq!(page.items.len(), 1);
    assert_eq!(page.next_cursor.as_deref(), Some("cur-2"));

    client
        .list_knowledge_nodes(&KnowledgeNodeQuery {
            subject: Some("physics".into()),
            root_only: Some(true),
            limit: Some(5),
            ..Default::default()
        })
        .unwrap();
    client
        .list_knowledge_edges(&KnowledgeEdgeQuery {
            from_node_id: Some("n-1".into()),
            ..Default::default()
        })
        .unwrap();
    client
        .list_pending_reviews(&PendingQuery {
            target_type: Some("question".into()),
            limit: Some(2),
            ..Default::default()
        })
        .unwrap();
    client
        .list_rubrics(&RubricQuery {
            question_id: Some("q-1".into()),
            status: Some("approved".into()),
            ..Default::default()
        })
        .unwrap();
    client
        .list_question_types(&QuestionTypeQuery {
            status: Some("approved".into()),
            ..Default::default()
        })
        .unwrap();
    client
        .list_teaching_paths(&TeachingPathQuery {
            subject: Some("physics".into()),
            limit: Some(3),
            ..Default::default()
        })
        .unwrap();

    assert_eq!(client.get_question("q-1").unwrap()["id"], "detail-1");
    assert_eq!(
        client.get_knowledge_node("n 1/β").unwrap()["id"],
        "detail-1"
    );
    assert_eq!(client.get_knowledge_edge("e-1").unwrap()["id"], "detail-1");
    assert_eq!(client.get_rubric("r-1").unwrap()["id"], "detail-1");
    assert_eq!(client.get_question_type("qt-1").unwrap()["id"], "detail-1");
    assert_eq!(client.get_teaching_path("tp-1").unwrap()["id"], "detail-1");

    let requests = server.requests();
    assert_eq!(requests.len(), 13);

    assert_eq!(requests[0].method, "GET");
    assert_eq!(requests[0].path, "/api/v1/questions");
    let query = requests[0].query_pairs();
    assert_eq!(query.get("subject").map(String::as_str), Some("physics"));
    assert_eq!(query.get("limit").map(String::as_str), Some("10"));
    assert_eq!(query.get("cursor").map(String::as_str), Some("cur-1"));
    assert!(
        !query.contains_key("difficulty"),
        "None 字段不应出现在查询串中"
    );
    assert!(!query.contains_key("question_form"));
    assert_eq!(requests[0].header("authorization"), Some("Bearer tok-ro"));

    assert_eq!(requests[1].path, "/api/v1/knowledge-nodes");
    let query = requests[1].query_pairs();
    assert_eq!(query.get("subject").map(String::as_str), Some("physics"));
    assert_eq!(query.get("root_only").map(String::as_str), Some("true"));
    assert_eq!(query.get("limit").map(String::as_str), Some("5"));

    assert_eq!(requests[2].path, "/api/v1/knowledge-edges");
    assert_eq!(
        requests[2]
            .query_pairs()
            .get("from_node_id")
            .map(String::as_str),
        Some("n-1")
    );

    assert_eq!(requests[3].path, "/api/v1/reviews/pending");
    let query = requests[3].query_pairs();
    assert_eq!(
        query.get("target_type").map(String::as_str),
        Some("question")
    );
    assert_eq!(query.get("limit").map(String::as_str), Some("2"));

    assert_eq!(requests[4].path, "/api/v1/rubrics");
    let query = requests[4].query_pairs();
    assert_eq!(query.get("question_id").map(String::as_str), Some("q-1"));
    assert_eq!(query.get("status").map(String::as_str), Some("approved"));

    assert_eq!(requests[5].path, "/api/v1/question-types");
    assert_eq!(
        requests[5].query_pairs().get("status").map(String::as_str),
        Some("approved")
    );

    assert_eq!(requests[6].path, "/api/v1/teaching-paths");
    assert_eq!(
        requests[6].query_pairs().get("limit").map(String::as_str),
        Some("3")
    );

    let detail_paths: Vec<&str> = requests[7..].iter().map(|req| req.path.as_str()).collect();
    assert_eq!(
        detail_paths,
        vec![
            "/api/v1/questions/q-1",
            "/api/v1/knowledge-nodes/n%201%2F%CE%B2",
            "/api/v1/knowledge-edges/e-1",
            "/api/v1/rubrics/r-1",
            "/api/v1/question-types/qt-1",
            "/api/v1/teaching-paths/tp-1",
        ]
    );
    for req in &requests[7..] {
        assert_eq!(req.method, "GET");
        assert_eq!(req.header("authorization"), Some("Bearer tok-ro"));
        assert_eq!(req.query, "");
    }
}

#[test]
fn invalid_resource_id_fails_before_sending() {
    let server = MockServer::start(|_| MockReply::json(200, json!({})));
    let client = ApiClient::with_base_url(&server.base_url).unwrap();
    for bad in ["", ".", ".."] {
        let error = client.get_question(bad).unwrap_err();
        assert!(matches!(error, ClientError::InvalidRequest { .. }));
    }
    assert_eq!(server.request_count(), 0);
}

#[test]
fn query_parameters_are_optional() {
    // 空 Query 结构不产生查询串。
    let server =
        MockServer::start(|_| MockReply::json(200, json!({"items": [], "next_cursor": null})));
    let client = ApiClient::with_base_url(&server.base_url).unwrap();
    let page = client.list_questions(&QuestionQuery::default()).unwrap();
    assert!(page.items.is_empty());
    assert_eq!(page.next_cursor, None);
    let requests = server.requests();
    assert_eq!(requests.len(), 1);
    assert_eq!(requests[0].path, "/api/v1/questions");
    assert_eq!(requests[0].query, "");
}
