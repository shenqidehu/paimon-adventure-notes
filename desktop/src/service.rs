//! 本地服务端（同机 FastAPI/uvicorn）管理：地址解析、最小 HTTP/1.1 健康检查、
//! 启动子进程、轮询就绪、退出前清理。
//!
//! 设计取舍（MVP）：
//! - 不引入 tokio / reqwest / ureq；健康检查用 `std::net::TcpStream` 手写最小 HTTP/1.1 GET，
//!   JSON 解析用 `serde_json`（workspace 已有）。
//! - 只支持 `http://`（本地/局域网）；不支持 https/tls。
//! - 默认启动命令：优先仓库内 `.venv/Scripts/python.exe`，否则 `python`；
//!   `-m uvicorn app.main:app --app-dir <仓库>/server --port <URL 端口>`，cwd 为仓库根。
//! - 默认启动应用不会拉起服务端；只有显式 `--start-server` 才会。
//! - Windows 下子进程用 `CREATE_NO_WINDOW`，标准流重定向到 null，避免弹出控制台窗口/管道阻塞。
//! - 服务端由本进程启动时，`ManagedServer` 在 drop 时终止子进程（kill + wait）。

use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use q1_core::{USER_AGENT, normalize_base_url};

/// 健康检查路径（与 `q1_core::API_V1_PREFIX` 组合得到）。
pub const HEALTH_PATH: &str = "/api/v1/health";
/// 单次健康探测（连接 + 读）的超时上限。
pub const PROBE_TIMEOUT: Duration = Duration::from_secs(2);
/// `--start-server` 等待服务端就绪的总超时。
pub const DEFAULT_START_TIMEOUT: Duration = Duration::from_secs(20);
/// `wait_ready` 的轮询间隔。
pub const POLL_INTERVAL: Duration = Duration::from_millis(250);
/// 读取响应体的上限，防止异常服务端把内存打满。
const MAX_RESPONSE_BYTES: usize = 64 * 1024;

/// 健康检查地址（用于打印）。
pub fn health_url(base_url: &str) -> String {
    format!("{}{}", normalize_base_url(base_url), HEALTH_PATH)
}

/// 解析后的 `http://host[:port][/prefix]` 目标。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HttpTarget {
    /// 主机名或 IP（IPv6 不带方括号）。
    pub host: String,
    pub port: u16,
    /// base 路径前缀（已去末尾 `/`；无前缀时为空串）。
    pub path_prefix: String,
}

impl HttpTarget {
    /// Host 头 / 展示用：`host:port`（IPv6 加方括号）。
    pub fn host_header(&self) -> String {
        if self.host.contains(':') {
            format!("[{}]:{}", self.host, self.port)
        } else {
            format!("{}:{}", self.host, self.port)
        }
    }
}

/// 解析服务端 base URL。只接受 `http://`；scheme/host/port 不合法时返回可读错误。
pub fn parse_http_url(input: &str) -> Result<HttpTarget, String> {
    // 注意：q1_core::normalize_base_url 对空输入会回退默认地址；这里要求显式输入非空，
    // 避免空串被悄悄当作默认地址。
    if input.trim().is_empty() {
        return Err("服务端地址为空".to_string());
    }
    let s = normalize_base_url(input);
    if s.is_empty() {
        return Err("服务端地址为空".to_string());
    }
    let rest = if let Some(r) = s.strip_prefix("http://") {
        r
    } else if s.starts_with("https://") {
        return Err("仅支持 http:// 本地服务端地址（不支持 https）".to_string());
    } else {
        return Err(format!("服务端地址必须以 http:// 开头：{s}"));
    };
    let (authority, path) = match rest.find('/') {
        Some(i) => (&rest[..i], &rest[i..]),
        None => (rest, ""),
    };
    if authority.is_empty() {
        return Err(format!("服务端地址缺少主机：{s}"));
    }
    if authority.contains('@') {
        return Err("服务端地址不支持用户信息（user@host）".to_string());
    }
    if path.contains('?') || path.contains('#') {
        return Err("服务端地址不能带查询串或锚点".to_string());
    }
    let (host, port): (String, u16) = if let Some(stripped) = authority.strip_prefix('[') {
        // IPv6 字面量：[::1] 或 [::1]:8000
        let end = stripped
            .find(']')
            .ok_or_else(|| format!("IPv6 地址缺少 ]：{authority}"))?;
        let host = &stripped[..end];
        let after = &stripped[end + 1..];
        let port = if after.is_empty() {
            80
        } else if let Some(p) = after.strip_prefix(':') {
            parse_port(p)?
        } else {
            return Err(format!("主机格式无效：{authority}"));
        };
        (host.to_string(), port)
    } else if let Some(i) = authority.rfind(':') {
        (authority[..i].to_string(), parse_port(&authority[i + 1..])?)
    } else {
        (authority.to_string(), 80)
    };
    if host.is_empty() {
        return Err(format!("服务端地址缺少主机：{s}"));
    }
    if host.chars().any(|c| c.is_whitespace() || c == '/') {
        return Err(format!("主机名不合法：{host}"));
    }
    Ok(HttpTarget {
        host,
        port,
        path_prefix: path.trim_end_matches('/').to_string(),
    })
}

fn parse_port(text: &str) -> Result<u16, String> {
    let port: u16 = text
        .parse()
        .map_err(|_| format!("端口无效：{text:?}（应为 1-65535）"))?;
    if port == 0 {
        return Err("端口无效：0".to_string());
    }
    Ok(port)
}

/// 解析后的 HTTP 响应（仅健康检查所需的最小子集）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HttpResponse {
    pub status: u16,
    pub reason: String,
    pub body: Vec<u8>,
}

/// 解析原始 HTTP/1.x 响应字节：状态行、`Content-Length`、`Transfer-Encoding: chunked`。
pub fn parse_http_response(raw: &[u8]) -> Result<HttpResponse, String> {
    let split = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .ok_or_else(|| "HTTP 响应缺少头部结束标记".to_string())?;
    let head =
        std::str::from_utf8(&raw[..split]).map_err(|_| "HTTP 响应头不是合法 UTF-8".to_string())?;
    let body = &raw[split + 4..];
    let mut lines = head.split("\r\n");
    let status_line = lines.next().ok_or_else(|| "HTTP 响应为空".to_string())?;
    let mut parts = status_line.splitn(3, ' ');
    let proto = parts.next().unwrap_or("");
    if !proto.starts_with("HTTP/1.") {
        return Err(format!("非法 HTTP 状态行：{status_line}"));
    }
    let status: u16 = parts
        .next()
        .and_then(|code| code.parse().ok())
        .ok_or_else(|| format!("非法 HTTP 状态码：{status_line}"))?;
    let reason = parts.next().unwrap_or("").to_string();

    let mut content_length: Option<usize> = None;
    let mut chunked = false;
    for line in lines {
        if let Some((name, value)) = line.split_once(':') {
            let name = name.trim().to_ascii_lowercase();
            let value = value.trim();
            if name == "content-length" {
                content_length = value.parse::<usize>().ok();
            } else if name == "transfer-encoding" && value.to_ascii_lowercase().contains("chunked")
            {
                chunked = true;
            }
        }
    }

    let body: Vec<u8> = if chunked {
        decode_chunked(body)?
    } else if let Some(len) = content_length {
        if body.len() < len {
            return Err(format!(
                "HTTP 响应体不完整：期望 {len} 字节，实际 {} 字节",
                body.len()
            ));
        }
        body[..len].to_vec()
    } else {
        body.to_vec()
    };
    Ok(HttpResponse {
        status,
        reason,
        body,
    })
}

fn decode_chunked(mut data: &[u8]) -> Result<Vec<u8>, String> {
    let mut out = Vec::new();
    loop {
        let pos = data
            .windows(2)
            .position(|w| w == b"\r\n")
            .ok_or_else(|| "chunked 响应块头不完整".to_string())?;
        let line = std::str::from_utf8(&data[..pos])
            .map_err(|_| "chunked 块头不是合法 UTF-8".to_string())?;
        let size_text = line.split(';').next().unwrap_or("").trim();
        let size = usize::from_str_radix(size_text, 16)
            .map_err(|_| format!("非法 chunked 块大小：{size_text:?}"))?;
        data = &data[pos + 2..];
        if size == 0 {
            break;
        }
        if data.len() < size + 2 {
            return Err("chunked 响应块不完整".to_string());
        }
        out.extend_from_slice(&data[..size]);
        data = &data[size + 2..];
    }
    Ok(out)
}

/// 对 `base_url + path` 发一个最小 HTTP/1.1 GET（`Connection: close`），读取完整响应并解析。
pub fn http_get(base_url: &str, path: &str, timeout: Duration) -> Result<HttpResponse, String> {
    let target = parse_http_url(base_url)?;
    let request_path = format!("{}{}", target.path_prefix, path);
    let request = format!(
        "GET {request_path} HTTP/1.1\r\nHost: {}\r\nUser-Agent: {}\r\nAccept: application/json\r\nConnection: close\r\n\r\n",
        target.host_header(),
        USER_AGENT
    );

    let addrs: Vec<_> = (target.host.as_str(), target.port)
        .to_socket_addrs()
        .map_err(|e| format!("解析主机 {} 失败：{e}", target.host))?
        .collect();
    if addrs.is_empty() {
        return Err(format!("解析主机 {} 没有得到地址", target.host));
    }
    let mut stream: Option<TcpStream> = None;
    let mut last_error = String::new();
    for addr in &addrs {
        match TcpStream::connect_timeout(addr, timeout) {
            Ok(s) => {
                stream = Some(s);
                break;
            }
            Err(e) => last_error = e.to_string(),
        }
    }
    let mut stream =
        stream.ok_or_else(|| format!("无法连接 {}：{last_error}", target.host_header()))?;
    let _ = stream.set_read_timeout(Some(timeout));
    let _ = stream.set_write_timeout(Some(timeout));
    let _ = stream.set_nodelay(true);
    stream
        .write_all(request.as_bytes())
        .map_err(|e| format!("发送请求失败：{e}"))?;
    let _ = stream.flush();

    let mut raw = Vec::new();
    let mut buf = [0u8; 4096];
    loop {
        match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                raw.extend_from_slice(&buf[..n]);
                if raw.len() > MAX_RESPONSE_BYTES {
                    return Err(format!("HTTP 响应超过 {MAX_RESPONSE_BYTES} 字节上限"));
                }
            }
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(format!("读取响应失败：{e}")),
        }
    }
    if raw.is_empty() {
        return Err("服务端未返回任何数据".to_string());
    }
    parse_http_response(&raw)
}

/// `/api/v1/health` 的响应内容。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HealthInfo {
    pub status: String,
    pub version: String,
}

/// 解析健康检查 JSON：要求 `status == "ok"`；`version` 可缺省（空串）。
pub fn parse_health_body(body: &[u8]) -> Result<HealthInfo, String> {
    let value: serde_json::Value =
        serde_json::from_slice(body).map_err(|e| format!("健康检查响应不是合法 JSON：{e}"))?;
    let status = value
        .get("status")
        .and_then(|v| v.as_str())
        .ok_or_else(|| "健康检查响应缺少字符串字段 status".to_string())?;
    if status != "ok" {
        return Err(format!("服务端 status={status:?}，不是 ok"));
    }
    let version = value
        .get("version")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    Ok(HealthInfo {
        status: status.to_string(),
        version,
    })
}

/// 探测一次健康检查：连接失败、超时、非 200、非 ok 都返回 `Err(原因)`。
pub fn probe_health(base_url: &str, timeout: Duration) -> Result<HealthInfo, String> {
    let response = http_get(base_url, HEALTH_PATH, timeout)?;
    if response.status != 200 {
        let reason = response.reason.trim();
        return Err(if reason.is_empty() {
            format!("HTTP {}", response.status)
        } else {
            format!("HTTP {} {}", response.status, reason)
        });
    }
    parse_health_body(&response.body)
}

/// 轮询健康检查直到成功或总超时；每次探测的单次超时为 [`PROBE_TIMEOUT`]。
///
/// 供自检/测试与后续 UI 复用（`--start-server` 走 [`ManagedServer::wait_ready`]，额外检查子进程是否提前退出）。
#[allow(dead_code)]
pub fn wait_for_health(
    base_url: &str,
    timeout: Duration,
    interval: Duration,
) -> Result<HealthInfo, String> {
    let deadline = Instant::now() + timeout;
    loop {
        let last_error = match probe_health(base_url, PROBE_TIMEOUT) {
            Ok(info) => return Ok(info),
            Err(e) => e,
        };
        let now = Instant::now();
        if now >= deadline {
            return Err(format!(
                "等待服务端就绪超时（{} ms）：{last_error}",
                timeout.as_millis()
            ));
        }
        let remaining = deadline - now;
        std::thread::sleep(interval.min(remaining));
    }
}

/// 服务端启动命令（程序 + 参数 + 工作目录）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LaunchCommand {
    pub program: String,
    pub args: Vec<String>,
    pub cwd: Option<PathBuf>,
}

impl LaunchCommand {
    /// 展示用字符串（含空格的参数加引号；不含任何密钥）。
    pub fn display(&self) -> String {
        let mut parts = vec![quote_if_needed(&self.program)];
        parts.extend(self.args.iter().map(|a| quote_if_needed(a)));
        parts.join(" ")
    }
}

fn quote_if_needed(text: &str) -> String {
    if text.is_empty() || text.chars().any(|c| c.is_whitespace() || c == '"') {
        format!("\"{}\"", text.replace('"', "\\\""))
    } else {
        text.to_string()
    }
}

/// 把 `--server-command` 的字符串按空白切分成参数；支持双引号与单引号包裹（引号内的空白保留），
/// 反斜杠按字面保留（Windows 路径直接写即可）。引号未闭合返回错误。
pub fn split_command_line(input: &str) -> Result<Vec<String>, String> {
    let mut out = Vec::new();
    let mut current = String::new();
    let mut in_token = false;
    let mut quote: Option<char> = None;
    for ch in input.chars() {
        match quote {
            Some(q) => {
                if ch == q {
                    quote = None;
                } else {
                    current.push(ch);
                }
            }
            None => match ch {
                '"' | '\'' => {
                    quote = Some(ch);
                    in_token = true;
                }
                c if c.is_whitespace() => {
                    if in_token {
                        out.push(std::mem::take(&mut current));
                        in_token = false;
                    }
                }
                c => {
                    current.push(c);
                    in_token = true;
                }
            },
        }
    }
    if quote.is_some() {
        return Err("--server-command 中的引号未闭合".to_string());
    }
    if in_token {
        out.push(current);
    }
    Ok(out)
}

/// 选择默认 python：优先仓库内虚拟环境，否则 PATH 上的 `python`。
pub fn pick_python(repo_root: &Path) -> String {
    let venv_python = repo_root.join(".venv").join("Scripts").join("python.exe");
    if venv_python.is_file() {
        venv_python.to_string_lossy().into_owned()
    } else {
        "python".to_string()
    }
}

/// 构造默认的 uvicorn 启动命令：`<python> -m uvicorn app.main:app --app-dir <仓库>/server --port <端口>`。
pub fn default_launch_command(repo_root: &Path, port: u16) -> LaunchCommand {
    let server_dir = repo_root.join("server");
    LaunchCommand {
        program: pick_python(repo_root),
        args: vec![
            "-m".to_string(),
            "uvicorn".to_string(),
            "app.main:app".to_string(),
            "--app-dir".to_string(),
            server_dir.to_string_lossy().into_owned(),
            "--port".to_string(),
            port.to_string(),
        ],
        cwd: Some(repo_root.to_path_buf()),
    }
}

/// 构造要执行的启动命令：`command_override` 优先；否则使用默认 uvicorn 命令（要求仓库根含 `server/app/main.py`）。
pub fn build_launch_command(
    target: &HttpTarget,
    repo_root: Option<&Path>,
    command_override: Option<&str>,
) -> Result<LaunchCommand, String> {
    if let Some(custom) = command_override {
        let parts = split_command_line(custom)?;
        if parts.is_empty() {
            return Err("--server-command 为空".to_string());
        }
        return Ok(LaunchCommand {
            program: parts[0].clone(),
            args: parts[1..].to_vec(),
            cwd: None,
        });
    }
    let root = repo_root.ok_or_else(|| {
        "找不到仓库根目录（需要包含 server/app/main.py）；请用 --server-command 指定启动命令"
            .to_string()
    })?;
    let server_dir = root.join("server");
    if !server_dir.join("app").join("main.py").is_file() {
        return Err(format!(
            "服务端目录不存在：{}（缺 app/main.py）",
            server_dir.display()
        ));
    }
    Ok(default_launch_command(root, target.port))
}

/// 从给定路径（通常是当前 exe）向上查找仓库根：包含 `server/app/main.py` 的目录。
/// 找不到时回退到编译期 `CARGO_MANIFEST_DIR` 的父目录（开发构建/cargo run 场景）。
pub fn locate_repo_root(start: &Path) -> Option<PathBuf> {
    let start_dir = if start.is_dir() {
        start.to_path_buf()
    } else {
        start.parent()?.to_path_buf()
    };
    let mut dir: Option<&Path> = Some(start_dir.as_path());
    while let Some(d) = dir {
        if d.join("server").join("app").join("main.py").is_file() {
            return Some(d.to_path_buf());
        }
        dir = d.parent();
    }
    let manifest_root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()?
        .to_path_buf();
    if manifest_root
        .join("server")
        .join("app")
        .join("main.py")
        .is_file()
    {
        return Some(manifest_root);
    }
    None
}

/// 本进程拉起的本地服务端子进程句柄（drop 时终止）。
#[derive(Debug)]
pub struct ManagedServer {
    child: Child,
    base_url: String,
    command: LaunchCommand,
}

impl ManagedServer {
    /// 以显式程序 / 参数 / 工作目录 / 附加环境变量启动服务端子进程（自动本地数据接入用）。
    pub fn spawn_with_env(
        program: &str,
        args: &[String],
        cwd: Option<&Path>,
        envs: &[(String, String)],
        base_url: &str,
    ) -> Result<Self, String> {
        let mut cmd = Command::new(program);
        cmd.args(args);
        if let Some(cwd) = cwd {
            cmd.current_dir(cwd);
        }
        for (k, v) in envs {
            cmd.env(k, v);
        }
        cmd.stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        let child = cmd
            .spawn()
            .map_err(|e| format!("启动服务端进程失败（{program}）：{e}"))?;
        Ok(Self {
            child,
            base_url: normalize_base_url(base_url),
            command: LaunchCommand {
                program: program.to_string(),
                args: args.to_vec(),
                cwd: cwd.map(Path::to_path_buf),
            },
        })
    }

    /// 启动子进程（Windows 下带 `CREATE_NO_WINDOW`，标准流指向 null）。
    pub fn spawn(
        base_url: &str,
        repo_root: Option<&Path>,
        command_override: Option<&str>,
    ) -> Result<Self, String> {
        let target = parse_http_url(base_url)?;
        let command = build_launch_command(&target, repo_root, command_override)?;
        let mut cmd = Command::new(&command.program);
        cmd.args(&command.args);
        if let Some(cwd) = &command.cwd {
            cmd.current_dir(cwd);
        }
        cmd.stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        let child = cmd
            .spawn()
            .map_err(|e| format!("启动服务端进程失败（{}）：{e}", command.program))?;
        Ok(Self {
            child,
            base_url: normalize_base_url(base_url),
            command,
        })
    }

    /// 子进程 pid。
    pub fn pid(&self) -> u32 {
        self.child.id()
    }

    /// 启动命令的展示字符串。
    pub fn command_line(&self) -> String {
        self.command.display()
    }

    /// 服务端 base URL。
    #[allow(dead_code)]
    pub fn base_url(&self) -> &str {
        &self.base_url
    }

    /// 轮询健康检查直到就绪、子进程提前退出或总超时。
    pub fn wait_ready(&mut self, timeout: Duration) -> Result<HealthInfo, String> {
        let deadline = Instant::now() + timeout;
        let mut last_error = String::from("未探测");
        loop {
            match self.child.try_wait() {
                Ok(Some(status)) => {
                    return Err(format!(
                        "服务端进程已退出（{status}），未通过健康检查：{last_error}"
                    ));
                }
                Ok(None) => {}
                Err(e) => return Err(format!("查询服务端进程状态失败：{e}")),
            }
            match probe_health(&self.base_url, PROBE_TIMEOUT) {
                Ok(info) => return Ok(info),
                Err(e) => last_error = e,
            }
            let now = Instant::now();
            if now >= deadline {
                return Err(format!(
                    "等待服务端就绪超时（{} 秒）：{last_error}",
                    timeout.as_secs()
                ));
            }
            std::thread::sleep(POLL_INTERVAL.min(deadline - now));
        }
    }

    /// 终止子进程并等待回收（幂等；已退出时只是回收状态）。
    pub fn shutdown(&mut self) {
        if let Ok(Some(_)) = self.child.try_wait() {
            return;
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Drop for ManagedServer {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::thread;

    /// 本地桩 HTTP 服务：按连接顺序返回预设响应（超出后复用最后一个）。
    fn spawn_stub(responses: Vec<(u16, String)>) -> (String, Arc<AtomicUsize>) {
        let listener = TcpListener::bind(("127.0.0.1", 0)).expect("绑定本地桩端口");
        let addr = listener.local_addr().unwrap();
        let hits = Arc::new(AtomicUsize::new(0));
        let hits_thread = Arc::clone(&hits);
        thread::spawn(move || {
            for stream in listener.incoming() {
                let mut stream = match stream {
                    Ok(s) => s,
                    Err(_) => continue,
                };
                let index = hits_thread.fetch_add(1, Ordering::SeqCst);
                let (status, body) = responses
                    .get(index)
                    .or_else(|| responses.last())
                    .cloned()
                    .unwrap_or((500, String::new()));
                let mut request = [0u8; 1024];
                let _ = std::io::Read::read(&mut stream, &mut request);
                let reason = match status {
                    200 => "OK",
                    503 => "Service Unavailable",
                    _ => "Error",
                };
                let response = format!(
                    "HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                let _ = std::io::Write::write_all(&mut stream, response.as_bytes());
            }
        });
        (format!("http://127.0.0.1:{}", addr.port()), hits)
    }

    const OK_BODY: &str = r#"{"status":"ok","version":"0.1.0"}"#;

    fn temp_dir(tag: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("q1-desktop-test-{}-{tag}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn health_path_matches_core_prefix() {
        assert_eq!(HEALTH_PATH, format!("{}/health", q1_core::API_V1_PREFIX));
        assert_eq!(
            health_url("http://127.0.0.1:8000/"),
            "http://127.0.0.1:8000/api/v1/health"
        );
    }

    #[test]
    fn parse_http_url_accepts_local_forms() {
        let t = parse_http_url("http://127.0.0.1:8000").unwrap();
        assert_eq!(
            t,
            HttpTarget {
                host: "127.0.0.1".into(),
                port: 8000,
                path_prefix: String::new()
            }
        );
        assert_eq!(t.host_header(), "127.0.0.1:8000");
        assert_eq!(parse_http_url("http://127.0.0.1:8000/").unwrap(), t);
        let t2 = parse_http_url("  http://localhost:9000/sub/ ").unwrap();
        assert_eq!(t2.host, "localhost");
        assert_eq!(t2.port, 9000);
        assert_eq!(t2.path_prefix, "/sub");
        assert_eq!(parse_http_url("http://127.0.0.1").unwrap().port, 80);
        let v6 = parse_http_url("http://[::1]:8000").unwrap();
        assert_eq!(v6.host, "::1");
        assert_eq!(v6.port, 8000);
        assert_eq!(v6.host_header(), "[::1]:8000");
    }

    #[test]
    fn parse_http_url_rejects_bad_forms() {
        for bad in [
            "",
            "https://127.0.0.1:8000",
            "127.0.0.1:8000",
            "http://",
            "http:///path",
            "http://127.0.0.1:0",
            "http://127.0.0.1:70000",
            "http://127.0.0.1:abc",
            "http://user@127.0.0.1:8000",
            "http://127.0.0.1:8000/?x=1",
            "http://[::1:8000",
            "http://host with space:8000",
        ] {
            match parse_http_url(bad) {
                Ok(target) => panic!("非法地址被接受：{bad:?} -> {target:?}"),
                Err(err) => assert!(!err.is_empty(), "应给出错误原因：{bad:?}"),
            }
        }
    }
    #[test]
    fn parse_http_response_with_content_length() {
        let body = r#"{"status":"ok","version":"0.1.0"}"#;
        let raw = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        );
        let resp = parse_http_response(raw.as_bytes()).unwrap();
        assert_eq!(resp.status, 200);
        assert_eq!(resp.reason, "OK");
        assert_eq!(resp.body, body.as_bytes());
        assert_eq!(parse_health_body(&resp.body).unwrap().version, "0.1.0");
    }

    #[test]
    fn parse_http_response_supports_chunked() {
        let body = OK_BODY;
        let (a, b) = body.split_at(12);
        let raw = format!(
            "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n{:x}\r\n{a}\r\n{:x}\r\n{b}\r\n0\r\n\r\n",
            a.len(),
            b.len()
        );
        let resp = parse_http_response(raw.as_bytes()).unwrap();
        assert_eq!(resp.body, body.as_bytes());
        assert_eq!(parse_health_body(&resp.body).unwrap().status, "ok");
    }

    #[test]
    fn parse_http_response_reports_errors() {
        assert!(parse_http_response(b"").is_err());
        assert!(parse_http_response(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}").is_ok());
        // 缺头部结束标记
        assert!(parse_http_response(b"HTTP/1.1 200 OK\r\n").is_err());
        // 非法状态行
        assert!(parse_http_response(b"NOT-HTTP\r\n\r\n").is_err());
        // Content-Length 大于实际长度
        let err =
            parse_http_response(b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{}").unwrap_err();
        assert!(err.contains("不完整"), "{err}");
        // 非 200 状态码保留
        let resp =
            parse_http_response(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n")
                .unwrap();
        assert_eq!(resp.status, 503);
        assert_eq!(resp.reason, "Service Unavailable");
    }

    #[test]
    fn parse_health_body_validates_status() {
        assert_eq!(
            parse_health_body(OK_BODY.as_bytes()).unwrap(),
            HealthInfo {
                status: "ok".into(),
                version: "0.1.0".into()
            }
        );
        // version 缺省
        assert_eq!(
            parse_health_body(br#"{"status":"ok"}"#).unwrap().version,
            ""
        );
        assert!(parse_health_body(br#"{"status":"degraded","version":"1"}"#).is_err());
        assert!(parse_health_body(br#"{"version":"1"}"#).is_err());
        assert!(parse_health_body(b"not json").is_err());
        assert!(parse_health_body(b"").is_err());
    }

    #[test]
    fn probe_health_ok_against_local_stub() {
        let (base, hits) = spawn_stub(vec![(200, OK_BODY.to_string())]);
        let info = probe_health(&base, Duration::from_secs(2)).unwrap();
        assert_eq!(info.status, "ok");
        assert_eq!(info.version, "0.1.0");
        assert_eq!(hits.load(Ordering::SeqCst), 1);
    }

    #[test]
    fn probe_health_reports_http_error_status() {
        let (base, _) = spawn_stub(vec![(503, r#"{"status":"down"}"#.to_string())]);
        let err = probe_health(&base, Duration::from_secs(2)).unwrap_err();
        assert!(err.contains("HTTP 503"), "{err}");
    }

    #[test]
    fn probe_health_reports_connection_refused() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        drop(listener);
        let base = format!("http://127.0.0.1:{port}");
        let err = probe_health(&base, Duration::from_millis(500)).unwrap_err();
        assert!(!err.is_empty());
    }

    #[test]
    fn wait_for_health_retries_until_ready() {
        let (base, hits) = spawn_stub(vec![
            (503, "{}".to_string()),
            (503, "{}".to_string()),
            (200, OK_BODY.to_string()),
        ]);
        let info =
            wait_for_health(&base, Duration::from_secs(5), Duration::from_millis(10)).unwrap();
        assert_eq!(info.status, "ok");
        assert_eq!(hits.load(Ordering::SeqCst), 3, "应在第 3 次探测才就绪");
    }

    #[test]
    fn wait_for_health_times_out_when_never_ready() {
        let (base, hits) = spawn_stub(vec![(503, "{}".to_string())]);
        let start = Instant::now();
        let err = wait_for_health(&base, Duration::from_millis(250), Duration::from_millis(20))
            .unwrap_err();
        let elapsed = start.elapsed();
        assert!(err.contains("超时"), "{err}");
        assert!(hits.load(Ordering::SeqCst) >= 2, "超时前应至少重试一次");
        assert!(
            elapsed < Duration::from_secs(4),
            "轮询不应明显超时：{elapsed:?}"
        );
    }

    #[test]
    fn split_command_line_handles_quotes() {
        let parts = split_command_line(
            r#"python -m uvicorn app.main:app --app-dir "C:\Program Files\Q1\server" --port 9000"#,
        )
        .unwrap();
        assert_eq!(
            parts,
            vec![
                "python",
                "-m",
                "uvicorn",
                "app.main:app",
                "--app-dir",
                r"C:\Program Files\Q1\server",
                "--port",
                "9000"
            ]
        );
        assert_eq!(split_command_line("  a   b  ").unwrap(), vec!["a", "b"]);
        assert_eq!(
            split_command_line("a 'b c' d").unwrap(),
            vec!["a", "b c", "d"]
        );
        assert!(
            split_command_line("a \"b c")
                .unwrap_err()
                .contains("引号未闭合")
        );
        assert!(split_command_line("   ").unwrap().is_empty());
    }

    #[test]
    fn default_launch_command_uses_uvicorn_and_server_dir() {
        let root = temp_dir("uvicorn");
        std::fs::create_dir_all(root.join("server").join("app")).unwrap();
        std::fs::write(root.join("server").join("app").join("main.py"), "# stub\n").unwrap();
        let target = parse_http_url("http://127.0.0.1:8123").unwrap();
        let cmd = build_launch_command(&target, Some(&root), None).unwrap();
        assert_eq!(cmd.program, "python", "无 .venv 时应回退 PATH 上的 python");
        let server_dir = root.join("server");
        assert_eq!(
            cmd.args,
            vec![
                "-m".to_string(),
                "uvicorn".to_string(),
                "app.main:app".to_string(),
                "--app-dir".to_string(),
                server_dir.to_string_lossy().into_owned(),
                "--port".to_string(),
                "8123".to_string(),
            ]
        );
        assert_eq!(cmd.cwd.as_deref(), Some(root.as_path()));
        let shown = cmd.display();
        assert!(shown.contains("uvicorn app.main:app"), "{shown}");
        assert!(shown.contains("--port 8123"), "{shown}");
        std::fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn default_launch_command_prefers_repo_venv_python() {
        let root = temp_dir("venv");
        std::fs::create_dir_all(root.join("server").join("app")).unwrap();
        std::fs::write(root.join("server").join("app").join("main.py"), "# stub\n").unwrap();
        std::fs::create_dir_all(root.join(".venv").join("Scripts")).unwrap();
        let venv_python = root.join(".venv").join("Scripts").join("python.exe");
        std::fs::write(&venv_python, b"").unwrap();
        let target = parse_http_url("http://127.0.0.1:8000").unwrap();
        let cmd = build_launch_command(&target, Some(&root), None).unwrap();
        assert_eq!(cmd.program, venv_python.to_string_lossy());
        std::fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn override_command_takes_priority_and_needs_no_repo() {
        let target = parse_http_url("http://127.0.0.1:8000").unwrap();
        let cmd = build_launch_command(
            &target,
            None,
            Some(r#""C:\Tools\my server.exe" --port 8000 "#),
        )
        .unwrap();
        assert_eq!(cmd.program, r"C:\Tools\my server.exe");
        assert_eq!(cmd.args, vec!["--port", "8000"]);
        assert!(cmd.cwd.is_none());
        // 自定义命令存在引号错误
        assert!(build_launch_command(&target, None, Some("a \"b")).is_err());
    }

    #[test]
    fn missing_repo_root_is_an_error_with_hint() {
        let target = parse_http_url("http://127.0.0.1:8000").unwrap();
        let err = build_launch_command(&target, None, None).unwrap_err();
        assert!(err.contains("--server-command"), "{err}");
        let empty = temp_dir("no-server");
        let err = build_launch_command(&target, Some(&empty), None).unwrap_err();
        assert!(err.contains("服务端目录不存在"), "{err}");
        std::fs::remove_dir_all(&empty).unwrap();
    }

    #[test]
    fn locate_repo_root_walks_up_from_exe_path() {
        let root = temp_dir("locate");
        std::fs::create_dir_all(root.join("server").join("app")).unwrap();
        std::fs::write(root.join("server").join("app").join("main.py"), "# stub\n").unwrap();
        std::fs::create_dir_all(root.join("target").join("release")).unwrap();
        let exe = root.join("target").join("release").join("q1-desktop.exe");
        assert_eq!(locate_repo_root(&exe), Some(root.clone()));
        let other = temp_dir("locate-none");
        // 空目录向上找不到 server/app/main.py 时，回退到编译期仓库根（存在）。
        let fallback = locate_repo_root(&other.join("x.exe"));
        if let Some(found) = fallback {
            assert!(found.join("server").join("app").join("main.py").is_file());
        }
        std::fs::remove_dir_all(&root).unwrap();
        std::fs::remove_dir_all(&other).unwrap();
    }

    #[test]
    fn managed_server_reports_child_exit_quickly() {
        // 不依赖任何真实服务端/真实库：启动一个立刻退出的本地命令。
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        drop(listener);
        let base = format!("http://127.0.0.1:{port}");
        let mut server = ManagedServer::spawn(&base, None, Some("cmd /C exit 3")).unwrap();
        assert_eq!(server.base_url(), base);
        assert!(server.pid() > 0);
        let start = Instant::now();
        let err = server.wait_ready(Duration::from_secs(5)).unwrap_err();
        assert!(err.contains("已退出"), "{err}");
        assert!(
            start.elapsed() < Duration::from_secs(4),
            "应立即发现子进程退出"
        );
        server.shutdown(); // 幂等
        drop(server);
    }

    #[test]
    fn managed_server_spawn_failure_is_reported() {
        let err = ManagedServer::spawn(
            "http://127.0.0.1:8000",
            None,
            Some(r"C:\definitely\not\a\real\program.exe --x"),
        )
        .unwrap_err();
        assert!(err.contains("启动服务端进程失败"), "{err}");
    }
}
