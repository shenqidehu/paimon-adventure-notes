//! 本地数据自动接入（2027-01-01 PC 实测反馈）：发现并自动启动本机服务端。
//!
//! 两种布局（`detect` 优先识别便携包）：
//! - **便携包**：exe 同目录有 `python/python.exe`、`server/app/main.py`、`demo-data/q1.db` →
//!   用包内 Python 启动 uvicorn，`Q1_DB_PATH`/`Q1_FILES_DIR` 指向包内 `demo-data`（自建演示库）。
//! - **仓库**：向上找到含 `server/app/main.py` 的仓库根 → 用 `.venv/Scripts/python.exe`（或 PATH 的
//!   python）启动；数据用服务端默认（`server/data/q1.db` 本地库；进程环境已设
//!   `Q1_DB_PATH`/`Q1_FILES_DIR` 时沿用）。
//!
//! 自动接入只针对回环地址（`127.0.0.1` / `localhost` / `::1`）；若已有服务端在运行则直接复用（不重复启动）。
//! 本模块不保存任何口令或令牌。

use std::path::{Path, PathBuf};

use crate::service::{self, HttpTarget, ManagedServer, PROBE_TIMEOUT};

/// 本地数据来源（`label` 用于 UI/日志展示；不含口令）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LocalPlan {
    /// 便携包布局（内置 Python + 包内 demo-data 演示库）。
    Bundle {
        /// 便携包根目录（exe 所在目录）。
        root: PathBuf,
        /// 包内 Python。
        python: PathBuf,
        /// 包内演示库 `demo-data/q1.db`。
        db: PathBuf,
        /// 包内演示数据文件目录 `demo-data/files`。
        files: PathBuf,
    },
    /// 仓库布局（`.venv`/PATH python + 服务端默认数据路径）。
    Repo {
        /// 仓库根。
        root: PathBuf,
        /// Python 可执行文件（`.venv/Scripts/python.exe` 或 `python`）。
        python: String,
    },
}

impl LocalPlan {
    /// 展示标签（不含密钥）。
    pub fn label(&self) -> String {
        match self {
            LocalPlan::Bundle { db, .. } => format!(
                "本地数据 · 便携包内置库（{}）",
                db.file_name().and_then(|s| s.to_str()).unwrap_or("q1.db")
            ),
            LocalPlan::Repo { .. } => {
                let db = std::env::var("Q1_DB_PATH")
                    .ok()
                    .filter(|v| !v.trim().is_empty())
                    .unwrap_or_else(|| "server/data/q1.db".to_string());
                format!("本地数据 · 本机库（{db}）")
            }
        }
    }

    /// 根目录（`--app-dir <root>/server`、cwd）。
    fn root(&self) -> &Path {
        match self {
            LocalPlan::Bundle { root, .. } | LocalPlan::Repo { root, .. } => root,
        }
    }

    /// Python 可执行文件。
    fn program(&self) -> String {
        match self {
            LocalPlan::Bundle { python, .. } => python.to_string_lossy().into_owned(),
            LocalPlan::Repo { python, .. } => python.clone(),
        }
    }

    /// uvicorn 参数（只监听回环，端口取 base_url 的端口）。
    fn args(&self, port: u16) -> Vec<String> {
        let server_dir = self.root().join("server");
        vec![
            "-m".to_string(),
            "uvicorn".to_string(),
            "app.main:app".to_string(),
            "--app-dir".to_string(),
            server_dir.to_string_lossy().into_owned(),
            "--host".to_string(),
            "127.0.0.1".to_string(),
            "--port".to_string(),
            port.to_string(),
        ]
    }

    /// 附加环境变量（便携包指向包内演示库；仓库沿用默认/外部环境）。
    fn envs(&self) -> Vec<(String, String)> {
        match self {
            LocalPlan::Bundle { db, files, .. } => vec![
                ("Q1_DB_PATH".to_string(), db.to_string_lossy().into_owned()),
                (
                    "Q1_FILES_DIR".to_string(),
                    files.to_string_lossy().into_owned(),
                ),
            ],
            LocalPlan::Repo { .. } => Vec::new(),
        }
    }
}

/// 是否回环主机名（仅回环允许自动接入本地数据）。
pub fn is_loopback(host: &str) -> bool {
    let h = host.trim().trim_matches(['[', ']']).to_ascii_lowercase();
    h == "127.0.0.1" || h == "localhost" || h == "::1"
}

/// 发现本地数据布局：优先便携包（exe 同目录），否则仓库布局。
pub fn detect(exe_dir: &Path) -> Option<LocalPlan> {
    let python = exe_dir.join("python").join("python.exe");
    let server_main = exe_dir.join("server").join("app").join("main.py");
    let demo_db = exe_dir.join("demo-data").join("q1.db");
    if python.is_file() && server_main.is_file() && demo_db.is_file() {
        let files = exe_dir.join("demo-data").join("files");
        return Some(LocalPlan::Bundle {
            root: exe_dir.to_path_buf(),
            python,
            db: demo_db,
            files,
        });
    }
    let root = service::locate_repo_root(exe_dir)?;
    let python = service::pick_python(&root);
    Some(LocalPlan::Repo { root, python })
}

/// 以给定计划启动本地服务端子进程。
fn spawn_plan(plan: &LocalPlan, target: &HttpTarget) -> Result<ManagedServer, String> {
    let host = if target.host.contains(':') {
        format!("[{}]", target.host)
    } else {
        target.host.clone()
    };
    let base_url = format!("http://{host}:{}", target.port);
    ManagedServer::spawn_with_env(
        &plan.program(),
        &plan.args(target.port),
        Some(plan.root()),
        &plan.envs(),
        &base_url,
    )
}

/// 启动决策结果。
pub enum AutoLocal {
    /// 本机服务端已在运行（复用，不启动新进程）。
    Reused {
        /// 本地数据来源标签。
        label: String,
    },
    /// 已启动本地服务端（`server` 持有子进程；Drop 即终止）。
    Started {
        /// 子进程句柄。
        server: ManagedServer,
        /// 本地数据来源标签。
        label: String,
    },
    /// 无需 / 无法自动接入（非回环、找不到布局、启动失败等；`0` 为脱敏原因）。
    #[allow(dead_code)]
    Skipped(String),
}

/// 探测并（必要时）自动启动本机服务端。
pub fn ensure_local(base_url: &str, exe_dir: &Path) -> AutoLocal {
    let Ok(target) = service::parse_http_url(base_url) else {
        return AutoLocal::Skipped("服务端地址无效（不自动接入）".to_string());
    };
    if !is_loopback(&target.host) {
        return AutoLocal::Skipped("非本机地址（不自动接入）".to_string());
    }
    if service::probe_health(base_url, PROBE_TIMEOUT).is_ok() {
        // 已在运行：若当前目录是便携包，仍标出本地数据来源。
        let label = match detect(exe_dir) {
            Some(LocalPlan::Bundle { .. }) => "本地数据 · 便携包内置库".to_string(),
            _ => "本地数据 · 本机服务端".to_string(),
        };
        return AutoLocal::Reused { label };
    }
    let Some(plan) = detect(exe_dir) else {
        return AutoLocal::Skipped("未找到本地服务端（便携包或仓库布局）".to_string());
    };
    match spawn_plan(&plan, &target) {
        Ok(mut server) => match server.wait_ready(service::DEFAULT_START_TIMEOUT) {
            Ok(_info) => AutoLocal::Started {
                label: plan.label(),
                server,
            },
            Err(e) => {
                server.shutdown();
                AutoLocal::Skipped(format!("本地服务端未就绪：{e}"))
            }
        },
        Err(e) => AutoLocal::Skipped(e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::thread;
    use std::time::Duration;

    fn tmp_dir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "q1-local-data-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0)
        ));
        fs::create_dir_all(&dir).expect("创建临时目录");
        dir
    }

    #[test]
    fn loopback_hosts_are_recognized() {
        for h in ["127.0.0.1", "localhost", "LOCALHOST", "::1", "[::1]"] {
            assert!(is_loopback(h), "{h}");
        }
        for h in ["192.168.1.5", "10.0.0.2", "example.com", "127.0.0.2", ""] {
            assert!(!is_loopback(h), "{h}");
        }
    }

    #[test]
    fn detect_prefers_bundle_layout_then_repo() {
        let dir = tmp_dir("bundle");
        fs::create_dir_all(dir.join("python")).unwrap();
        fs::create_dir_all(dir.join("server/app")).unwrap();
        fs::create_dir_all(dir.join("demo-data")).unwrap();
        fs::write(dir.join("python/python.exe"), b"").unwrap();
        fs::write(dir.join("server/app/main.py"), b"").unwrap();
        fs::write(dir.join("demo-data/q1.db"), b"").unwrap();
        let plan = detect(&dir).expect("应识别便携包布局");
        match &plan {
            LocalPlan::Bundle {
                python, db, files, ..
            } => {
                assert_eq!(python, &dir.join("python/python.exe"));
                assert_eq!(db, &dir.join("demo-data/q1.db"));
                assert_eq!(files, &dir.join("demo-data/files"));
            }
            other => panic!("应为 Bundle，实际 {other:?}"),
        }
        assert!(plan.label().contains("便携包内置库"));
        let args = plan.args(8000);
        assert!(args.windows(2).any(|w| w == ["--port", "8000"]));
        assert!(args.windows(2).any(|w| w == ["--host", "127.0.0.1"]));
        assert!(args.iter().any(|a| a.ends_with("server")));
        assert_eq!(
            plan.envs(),
            vec![
                (
                    "Q1_DB_PATH".to_string(),
                    dir.join("demo-data")
                        .join("q1.db")
                        .to_string_lossy()
                        .into_owned()
                ),
                (
                    "Q1_FILES_DIR".to_string(),
                    dir.join("demo-data")
                        .join("files")
                        .to_string_lossy()
                        .into_owned()
                )
            ]
        );
        let _ = fs::remove_dir_all(&dir);

        // 仓库布局：desktop/ 目录向上找到仓库根（含 server/app/main.py）。
        let repo = detect(Path::new(env!("CARGO_MANIFEST_DIR"))).expect("应识别仓库布局");
        match &repo {
            LocalPlan::Repo { root, python } => {
                assert!(root.join("server/app/main.py").is_file());
                assert!(!python.trim().is_empty());
            }
            other => panic!("应为 Repo，实际 {other:?}"),
        }
        assert!(repo.label().contains("本机库"));
        assert!(repo.envs().is_empty());
        let args = repo.args(8123);
        assert!(args.windows(2).any(|w| w == ["--port", "8123"]));
    }

    #[test]
    fn ensure_local_skips_non_loopback_without_network() {
        match ensure_local("http://192.0.2.10:8000", Path::new(".")) {
            AutoLocal::Skipped(reason) => assert!(reason.contains("非本机")),
            _ => panic!("非回环地址不应自动接入"),
        }
        // 非法地址：直接跳过。
        assert!(matches!(
            ensure_local("not-a-url", Path::new(".")),
            AutoLocal::Skipped(_)
        ));
    }

    #[test]
    fn ensure_local_reuses_running_server() {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind stub");
        let addr = listener.local_addr().unwrap();
        thread::spawn(move || {
            for _ in 0..2 {
                let Ok((mut stream, _)) = listener.accept() else {
                    break;
                };
                let mut buf = [0u8; 2048];
                let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
                let _ = stream.read(&mut buf);
                let body = r#"{"status":"ok","version":"0.1.0"}"#;
                let resp = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                let _ = stream.write_all(resp.as_bytes());
                let _ = stream.flush();
            }
        });
        let url = format!("http://127.0.0.1:{}", addr.port());
        match ensure_local(&url, Path::new(env!("CARGO_MANIFEST_DIR"))) {
            AutoLocal::Reused { label } => assert!(label.contains("本地数据")),
            _ => panic!("已在运行的服务端应被复用"),
        }
    }
}
