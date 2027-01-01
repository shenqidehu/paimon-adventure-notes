//! 命令行参数解析（纯函数：不触碰注册表、网络或子进程，便于单元测试）。
//!
//! 只有显式传入 `--enable-autostart` / `--disable-autostart` 才会读写注册表；
//! 默认启动（无参数或仅 `--autostart`）不改任何系统设置。

use q1_core::DEFAULT_LOCAL_BASE_URL;

/// `--help` / 参数错误时输出的用法说明。
pub const USAGE: &str = r#"派蒙的冒险笔记 —— Windows 控制中心（q1-desktop，Rust + egui 原生窗口）

用法:
  q1-desktop.exe [选项]

窗口:
  (无参数)                  打开控制中心窗口（D-01～D-08 生产 UI + 占位入口）；默认自动接入本地数据
  --autostart               由 Windows 开机自启拉起时附加的标志（正常启动，本身不改注册表）

本地服务（同机 FastAPI 服务端，默认 http://127.0.0.1:8000）:
  --server-url <URL>        服务端 base URL（仅支持 http://；默认 http://127.0.0.1:8000）
  --check-server            探测 GET /api/v1/health，打印“可用/不可用”后退出
                            退出码：0=可用，1=不可用
  --start-server            启动本地服务端（默认 uvicorn）并轮询健康检查；
                            就绪后打开窗口，窗口退出时终止该子进程
  --server-command <CMD>    自定义服务端启动命令（配合 --start-server；按空白/引号切分）
                            与 --check-server 同用：服务就绪后打印并终止子进程退出（自检用）

开机自启（HKCU\Software\Microsoft\Windows\CurrentVersion\Run，值名 PaimonAdventureNotes）:
  --enable-autostart        写入开机自启，命令行: "<当前 exe 路径>" --autostart
  --disable-autostart       删除开机自启值（不存在也算成功）
  --autostart-status        查询开机自启状态并打印后退出（只读）

其他:
  -h, --help                显示本帮助后退出

说明:
  * 默认启动应用不修改注册表；会自动探测本机服务端，未运行且找到便携包（内置 python + demo-data）
    或仓库布局（.venv + server/data/q1.db）时自动拉起；Q1_AUTO_LOCAL_OFF=1 可关闭自动接入；
  * 窗口：默认 1440×900，首帧按主显示器逻辑尺寸自适应缩小（不超屏）、最小 960×560；F11 全屏 / Esc 退出全屏；
  * 托盘菜单（显示窗口/退出）由窗口应用内的后台托盘线程处理，无对应 CLI；
  * 三个自启操作互斥；--help 优先于其余全部选项。
"#;

/// 自启相关的 CLI 动作（三选一）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AutostartAction {
    Enable,
    Disable,
    Status,
}

/// 解析后的命令行选项。
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Cli {
    pub help: bool,
    /// 开机自启拉起时附加；仅作标记，不触发任何写操作。
    pub autostart: bool,
    pub enable_autostart: bool,
    pub disable_autostart: bool,
    pub autostart_status: bool,
    pub check_server: bool,
    pub start_server: bool,
    pub server_url: Option<String>,
    pub server_command: Option<String>,
}

impl Cli {
    /// 生效的服务端 base URL（已去空白与末尾 `/`）。
    pub fn base_url(&self) -> String {
        let raw = self.server_url.as_deref().unwrap_or(DEFAULT_LOCAL_BASE_URL);
        q1_core::normalize_base_url(raw)
    }

    /// 自启动作；三个互斥标志已被 `parse` 校验。
    pub fn autostart_action(&self) -> Option<AutostartAction> {
        if self.enable_autostart {
            Some(AutostartAction::Enable)
        } else if self.disable_autostart {
            Some(AutostartAction::Disable)
        } else if self.autostart_status {
            Some(AutostartAction::Status)
        } else {
            None
        }
    }
}

fn non_empty<'a>(flag: &str, value: &'a str) -> Result<&'a str, String> {
    if value.trim().is_empty() {
        Err(format!("{flag} 的值不能为空"))
    } else {
        Ok(value)
    }
}

/// 解析参数（不含 argv[0]）。未知参数、缺值、自启标志冲突都返回 `Err`。
pub fn parse<I>(args: I) -> Result<Cli, String>
where
    I: IntoIterator<Item = String>,
{
    let args: Vec<String> = args.into_iter().collect();
    let mut cli = Cli::default();
    let mut i = 0usize;
    while i < args.len() {
        let arg = args[i].as_str();
        match arg {
            "-h" | "--help" => cli.help = true,
            "--autostart" => cli.autostart = true,
            "--enable-autostart" => cli.enable_autostart = true,
            "--disable-autostart" => cli.disable_autostart = true,
            "--autostart-status" => cli.autostart_status = true,
            "--check-server" => cli.check_server = true,
            "--start-server" => cli.start_server = true,
            "--server-url" => {
                i += 1;
                let value = args
                    .get(i)
                    .ok_or_else(|| "--server-url 缺少值".to_string())?;
                cli.server_url = Some(non_empty("--server-url", value)?.to_string());
            }
            "--server-command" => {
                i += 1;
                let value = args
                    .get(i)
                    .ok_or_else(|| "--server-command 缺少值".to_string())?;
                cli.server_command = Some(non_empty("--server-command", value)?.to_string());
            }
            _ => {
                if let Some(value) = arg.strip_prefix("--server-url=") {
                    cli.server_url = Some(non_empty("--server-url", value)?.to_string());
                } else if let Some(value) = arg.strip_prefix("--server-command=") {
                    cli.server_command = Some(non_empty("--server-command", value)?.to_string());
                } else {
                    return Err(format!("未知参数：{arg}"));
                }
            }
        }
        i += 1;
    }

    let autostart_ops = [
        cli.enable_autostart,
        cli.disable_autostart,
        cli.autostart_status,
    ]
    .iter()
    .filter(|flag| **flag)
    .count();
    if autostart_ops > 1 {
        return Err(
            "--enable-autostart、--disable-autostart、--autostart-status 只能选一个".to_string(),
        );
    }
    Ok(cli)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse_str(args: &[&str]) -> Result<Cli, String> {
        parse(args.iter().map(|s| s.to_string()))
    }

    #[test]
    fn no_args_is_default_gui_mode() {
        let cli = parse_str(&[]).expect("空参数应可解析");
        assert_eq!(cli, Cli::default());
        assert_eq!(cli.base_url(), DEFAULT_LOCAL_BASE_URL);
        assert_eq!(cli.autostart_action(), None);
        assert!(!cli.help && !cli.check_server && !cli.start_server);
        assert!(!cli.enable_autostart && !cli.disable_autostart && !cli.autostart_status);
    }

    #[test]
    fn autostart_flag_is_passive() {
        let cli = parse_str(&["--autostart"]).expect("--autostart 应被接受");
        assert!(cli.autostart);
        assert_eq!(cli.autostart_action(), None);
        assert_eq!(
            cli,
            Cli {
                autostart: true,
                ..Cli::default()
            }
        );
    }

    #[test]
    fn all_flags_parse() {
        let cli = parse_str(&[
            "--check-server",
            "--start-server",
            "--server-url",
            "http://127.0.0.1:9001/",
            "--server-command",
            "python -m uvicorn app.main:app --port 9001",
        ])
        .unwrap();
        assert!(cli.check_server && cli.start_server);
        assert_eq!(cli.base_url(), "http://127.0.0.1:9001");
        assert_eq!(
            cli.server_command.as_deref(),
            Some("python -m uvicorn app.main:app --port 9001")
        );
        assert_eq!(cli.autostart_action(), None);
    }

    #[test]
    fn equals_form_is_accepted() {
        let cli = parse_str(&[
            "--server-url=http://127.0.0.1:9100",
            "--server-command=my-server --port 9100",
        ])
        .unwrap();
        assert_eq!(cli.base_url(), "http://127.0.0.1:9100");
        assert_eq!(cli.server_command.as_deref(), Some("my-server --port 9100"));
    }

    #[test]
    fn autostart_actions_are_exclusive_and_resolved() {
        let enable = parse_str(&["--enable-autostart"]).unwrap();
        assert_eq!(enable.autostart_action(), Some(AutostartAction::Enable));
        let disable = parse_str(&["--disable-autostart"]).unwrap();
        assert_eq!(disable.autostart_action(), Some(AutostartAction::Disable));
        let status = parse_str(&["--autostart-status"]).unwrap();
        assert_eq!(status.autostart_action(), Some(AutostartAction::Status));

        for pair in [
            ["--enable-autostart", "--disable-autostart"],
            ["--enable-autostart", "--autostart-status"],
            ["--disable-autostart", "--autostart-status"],
        ] {
            let err = parse_str(&pair).unwrap_err();
            assert!(err.contains("只能选一个"), "冲突应报错: {err}");
        }
    }

    #[test]
    fn help_wins_and_is_parsed_with_other_flags() {
        let cli = parse_str(&["--check-server", "--help"]).unwrap();
        assert!(cli.help && cli.check_server);
        let cli = parse_str(&["-h"]).unwrap();
        assert!(cli.help);
        assert!(USAGE.contains("--enable-autostart"));
        assert!(USAGE.contains("--check-server"));
        assert!(USAGE.contains("PaimonAdventureNotes"));
    }

    #[test]
    fn unknown_argument_is_rejected() {
        let err = parse_str(&["--nope"]).unwrap_err();
        assert!(err.contains("未知参数"), "{err}");
        let err = parse_str(&["positional"]).unwrap_err();
        assert!(err.contains("未知参数"), "{err}");
    }

    #[test]
    fn missing_or_empty_values_are_rejected() {
        assert!(parse_str(&["--server-url"]).unwrap_err().contains("缺少值"));
        assert!(
            parse_str(&["--server-command"])
                .unwrap_err()
                .contains("缺少值")
        );
        assert!(
            parse_str(&["--server-url="])
                .unwrap_err()
                .contains("不能为空")
        );
        assert!(
            parse_str(&["--server-url", "   "])
                .unwrap_err()
                .contains("不能为空")
        );
        assert!(
            parse_str(&["--server-command="])
                .unwrap_err()
                .contains("不能为空")
        );
    }

    #[test]
    fn base_url_is_trimmed() {
        let cli = parse_str(&["--server-url", "  http://127.0.0.1:8000/  "]).unwrap();
        assert_eq!(cli.base_url(), "http://127.0.0.1:8000");
    }
}
