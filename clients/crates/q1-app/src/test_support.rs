//! 测试专用本地 mock HTTP 服务器（仅 `#[cfg(test)]`；`std::net::TcpListener`，不引入依赖）。
//!
//! 供 `remote.rs` 的协议/线程测试与 `state.rs` 的 AI / 批阅 / 练习流程测试使用：
//! 每个连接处理一个请求后回 `Connection: close`；handler 是无状态闭包，按 `(method, path)` 返回
//! 固定响应；请求原文被记录供断言（路径、Bearer 头、JSON 请求体）。
#![allow(dead_code)]

use std::collections::HashMap;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use serde_json::Value;

/// 记录到的 HTTP 请求。
#[derive(Clone, Debug)]
pub struct RecordedRequest {
    /// 方法（GET/POST/PATCH/DELETE）。
    pub method: String,
    /// 不含查询串的路径。
    pub path: String,
    /// 原始查询串（无 `?`）。
    pub query: String,
    /// 小写头名 → 值。
    pub headers: HashMap<String, String>,
    /// 请求体原文。
    pub body: String,
}

impl RecordedRequest {
    /// 取请求头（大小写不敏感）。
    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .get(&name.to_ascii_lowercase())
            .map(String::as_str)
    }

    /// 请求体解析为 JSON（非 JSON 返回 Null）。
    pub fn json_body(&self) -> Value {
        serde_json::from_str(&self.body).unwrap_or(Value::Null)
    }
}

/// mock 响应。
#[derive(Clone, Debug)]
pub struct MockReply {
    /// 状态码。
    pub status: u16,
    /// 响应体。
    pub body: String,
    /// Content-Type。
    pub content_type: String,
}

impl MockReply {
    /// JSON 响应。
    pub fn json(status: u16, body: Value) -> Self {
        Self {
            status,
            body: body.to_string(),
            content_type: "application/json".to_owned(),
        }
    }

    /// 无响应体（204）。
    pub fn empty(status: u16) -> Self {
        Self {
            status,
            body: String::new(),
            content_type: String::new(),
        }
    }

    /// 文本响应。
    pub fn text(status: u16, body: &str) -> Self {
        Self {
            status,
            body: body.to_owned(),
            content_type: "text/plain; charset=utf-8".to_owned(),
        }
    }
}

type Handler = Arc<dyn Fn(&RecordedRequest) -> MockReply + Send + Sync + 'static>;

/// 本地 mock 服务器（Drop 时停掉 accept 线程）。
pub struct MockServer {
    /// 根地址（`http://127.0.0.1:<port>`）。
    pub base_url: String,
    requests: Arc<Mutex<Vec<RecordedRequest>>>,
    stop: Arc<AtomicBool>,
    accept: Option<JoinHandle<()>>,
}

impl MockServer {
    /// 启动 mock 服务器。
    pub fn start<F>(handler: F) -> Self
    where
        F: Fn(&RecordedRequest) -> MockReply + Send + Sync + 'static,
    {
        let listener = TcpListener::bind("127.0.0.1:0").expect("绑定 mock 端口");
        listener.set_nonblocking(true).expect("设置非阻塞");
        let addr = listener.local_addr().expect("读取 mock 地址");
        let requests = Arc::new(Mutex::new(Vec::new()));
        let stop = Arc::new(AtomicBool::new(false));
        let handler: Handler = Arc::new(handler);
        let requests_for_thread = Arc::clone(&requests);
        let stop_for_thread = Arc::clone(&stop);
        let accept = thread::spawn(move || {
            while !stop_for_thread.load(Ordering::SeqCst) {
                match listener.accept() {
                    Ok((stream, _)) => {
                        let handler = Arc::clone(&handler);
                        let requests = Arc::clone(&requests_for_thread);
                        thread::spawn(move || handle_connection(stream, handler, requests));
                    }
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        thread::sleep(Duration::from_millis(2));
                    }
                    Err(_) => break,
                }
            }
        });
        Self {
            base_url: format!("http://{addr}"),
            requests,
            stop,
            accept: Some(accept),
        }
    }

    /// 已记录请求的快照。
    pub fn requests(&self) -> Vec<RecordedRequest> {
        self.requests.lock().expect("请求记录锁").clone()
    }

    /// 已记录请求数。
    pub fn count(&self) -> usize {
        self.requests.lock().expect("请求记录锁").len()
    }

    /// 等到至少记录 `n` 个请求（最多 5 秒）；返回是否等到。
    pub fn wait_for(&self, n: usize) -> bool {
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            if self.count() >= n {
                return true;
            }
            thread::sleep(Duration::from_millis(5));
        }
        false
    }
}

impl Drop for MockServer {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(handle) = self.accept.take() {
            let _ = handle.join();
        }
    }
}

fn reason_phrase(status: u16) -> &'static str {
    match status {
        200 => "OK",
        201 => "Created",
        204 => "No Content",
        400 => "Bad Request",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        409 => "Conflict",
        422 => "Unprocessable Entity",
        500 => "Internal Server Error",
        _ => "Status",
    }
}

fn handle_connection(
    mut stream: TcpStream,
    handler: Handler,
    requests: Arc<Mutex<Vec<RecordedRequest>>>,
) {
    let _ = stream.set_nonblocking(false);
    let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
    let Some(request) = read_request(&mut stream) else {
        return;
    };
    let reply = handler(&request);
    requests.lock().expect("请求记录锁").push(request);
    let reason = reason_phrase(reply.status);
    let body = if reply.status == 204 {
        ""
    } else {
        reply.body.as_str()
    };
    let mut head = format!(
        "HTTP/1.1 {} {}\r\nConnection: close\r\nContent-Length: {}\r\n",
        reply.status,
        reason,
        body.len()
    );
    if reply.status != 204 {
        head.push_str(&format!("Content-Type: {}\r\n", reply.content_type));
    }
    head.push_str("\r\n");
    let _ = stream.write_all(head.as_bytes());
    let _ = stream.write_all(body.as_bytes());
    let _ = stream.flush();
}

fn read_request(stream: &mut TcpStream) -> Option<RecordedRequest> {
    let mut buffer: Vec<u8> = Vec::new();
    let mut chunk = [0u8; 4096];
    let header_end = loop {
        if let Some(position) = find_subslice(&buffer, b"\r\n\r\n") {
            break position;
        }
        if buffer.len() > 256 * 1024 {
            return None;
        }
        match stream.read(&mut chunk) {
            Ok(0) => return None,
            Ok(n) => buffer.extend_from_slice(&chunk[..n]),
            Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(_) => return None,
        }
    };
    let head = String::from_utf8_lossy(&buffer[..header_end]).into_owned();
    let mut lines = head.split("\r\n");
    let request_line = lines.next()?;
    let mut parts = request_line.split_whitespace();
    let method = parts.next()?.to_owned();
    let target = parts.next()?.to_owned();
    let mut headers = HashMap::new();
    for line in lines {
        if let Some((name, value)) = line.split_once(':') {
            headers.insert(name.trim().to_ascii_lowercase(), value.trim().to_owned());
        }
    }
    let content_length: usize = headers
        .get("content-length")
        .and_then(|value| value.parse().ok())
        .unwrap_or(0);
    let mut body = buffer[header_end + 4..].to_vec();
    while body.len() < content_length {
        match stream.read(&mut chunk) {
            Ok(0) => break,
            Ok(n) => body.extend_from_slice(&chunk[..n]),
            Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(_) => break,
        }
    }
    body.truncate(content_length);
    let (path, query) = match target.split_once('?') {
        Some((path, query)) => (path.to_owned(), query.to_owned()),
        None => (target.clone(), String::new()),
    };
    Some(RecordedRequest {
        method,
        path,
        query,
        headers,
        body: String::from_utf8_lossy(&body).into_owned(),
    })
}

fn find_subslice(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack
        .windows(needle.len())
        .position(|window| window == needle)
}
