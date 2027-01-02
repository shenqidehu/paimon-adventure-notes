//! q1-desktop —— Windows 控制中心（Rust 原生；egui/eframe + 自研 UI；无 Tauri/WebView2/Vue/TS/pywebview）。
//!
//! S3-D2 桌面端 P0 生产 UI（2026-12-31，P0 效果图已批准）：
//! - 窗口：默认 1440×900（可缩放，最小 960×560，首帧按显示器尺寸自适应）；响应式逻辑画布
//!   `scale = clamp(min(w/1440, h/900), 0.3, 3.0)`、逻辑尺寸 `vw × vh`（≥ 1440×900，长边随窗口
//!   铺满，无黑边）；全屏星空底（`q1_ui::starfield`）+ 左侧导航 216 + 顶栏 56 + 主内容区 + 状态行 28；
//! - 页面（`ui/` 模块）：D-01 控制中心总览、D-02 知识星图工作台、D-03 电脑端笔记页、
//!   D-04 问派蒙侧栏、D-05 数据上传 / 导入、D-06 录入校对工位、D-07 把关台审核、D-08 批阅台，
//!   以及设置（验收开关）与 6 个 P1/P2 占位页；动效全部时间驱动（`q1_ui::motion`），
//!   `reduce_motion`（顶栏开关 / `Q1_REDUCE_MOTION=1`）下装饰动画全关；
//! - 系统托盘：`tray.rs` 独立线程 + `std::sync::mpsc` → egui 主线程用 `ViewportCommand` 处理；
//! - 开机自启：`autostart.rs`（HKCU Run 值 `PaimonAdventureNotes`，仅 `--enable-autostart`/`--disable-autostart` 写注册表）；
//! - 本地服务管理：`service.rs`（手写最小 HTTP/1.1 健康检查、uvicorn 子进程启动/轮询/退出清理，仅 `--start-server` 才拉起）；
//! - CLI：`args.rs`（`--help` / `--check-server` / `--enable-autostart` / `--disable-autostart` / `--autostart-status` 等）。
//!
//! 默认启动应用**不修改注册表、不拉起服务端**；`--autostart` 只是开机自启拉起时附加的被动标志。

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod args;
mod autostart;
mod icon;
mod icon_data;
mod local_data;
mod service;
mod tray;
mod ui;
mod win_ime;

use std::process::ExitCode;

use args::AutostartAction;

fn main() -> ExitCode {
    let cli = match args::parse(std::env::args().skip(1)) {
        Ok(cli) => cli,
        Err(err) => {
            eprintln!("参数错误：{err}");
            eprintln!();
            eprint!("{}", args::USAGE);
            return ExitCode::from(2);
        }
    };
    if cli.help {
        print!("{}", args::USAGE);
        return ExitCode::SUCCESS;
    }
    let base_url = cli.base_url();
    if let Err(err) = service::parse_http_url(&base_url) {
        eprintln!("参数错误：{err}");
        return ExitCode::from(2);
    }

    // 自启 CLI：只有显式传入 --enable-autostart / --disable-autostart 才写注册表；--autostart-status 只读。
    if let Some(action) = cli.autostart_action() {
        let code = run_autostart(action);
        if !cli.check_server && !cli.start_server {
            return code;
        }
        if code != ExitCode::SUCCESS {
            return code;
        }
    }

    // 本地服务管理：`--start-server` 显式拉起；否则默认尝试自动接入本地数据（见 `auto_local_plan`）。
    let mut managed: Option<service::ManagedServer> = None;
    let mut auto_local: Option<String> = None;
    if cli.start_server {
        let repo_root = std::env::current_exe()
            .ok()
            .and_then(|exe| service::locate_repo_root(&exe));
        match service::ManagedServer::spawn(
            &base_url,
            repo_root.as_deref(),
            cli.server_command.as_deref(),
        ) {
            Ok(mut server) => {
                println!(
                    "已启动本地服务端：pid={} 命令={}",
                    server.pid(),
                    server.command_line()
                );
                match server.wait_ready(service::DEFAULT_START_TIMEOUT) {
                    Ok(info) => {
                        println!(
                            "本地服务端可用：{}（status={}，version={}）",
                            service::health_url(&base_url),
                            info.status,
                            info.version
                        );
                        managed = Some(server);
                    }
                    Err(err) => {
                        // server 离开作用域时由 Drop 终止子进程。
                        println!("本地服务端不可用：{err}");
                        drop(server);
                        return ExitCode::from(1);
                    }
                }
            }
            Err(err) => {
                println!("无法启动本地服务端：{err}");
                return ExitCode::from(1);
            }
        }
        if cli.check_server {
            // 自检用法：启动 → 探测 → 打印 → 终止子进程并退出（不打开窗口）。
            drop(managed);
            return ExitCode::SUCCESS;
        }
    } else if cli.check_server {
        return check_server(&base_url);
    } else if let Some((server, label)) = auto_local_plan(&base_url) {
        managed = server;
        auto_local = label;
    }

    // 进入窗口：`managed`（若有）随 DesktopApp 存活，窗口/应用退出时 Drop 终止子进程。
    run_gui(managed, &base_url, auto_local)
}

/// 启动时自动接入本地数据（2027-01-01 PC 实测反馈，默认行为）：
/// 本机服务端已在运行 → 直接复用；否则按便携包（内置 Python + demo-data）/ 仓库（.venv + 本地库）布局拉起。
/// 跳过条件：`Q1_OFFLINE=1`、`Q1_AUTO_LOCAL_OFF=1`、显式 `Q1_REMOTE_URL`、或指定了验收页面
/// `Q1_DESKTOP_SCREEN`/`Q1_SCREEN`（保持演示截图行为）。
fn auto_local_plan(base_url: &str) -> Option<(Option<service::ManagedServer>, Option<String>)> {
    // 与 `apply_env_overrides` 共用同一套判定（验收开关 / Q1_REMOTE_URL / 指定验收页面时跳过）。
    if !ui::state::auto_local_enabled(|k| std::env::var(k).ok()) {
        return None;
    }
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?;
    match local_data::ensure_local(base_url, dir) {
        local_data::AutoLocal::Reused { label } => Some((None, Some(label))),
        local_data::AutoLocal::Started { server, label } => Some((Some(server), Some(label))),
        local_data::AutoLocal::Skipped(_) => None,
    }
}

/// `--check-server`：探测并打印可用/不可用；退出码 0=可用，1=不可用。
fn check_server(base_url: &str) -> ExitCode {
    let url = service::health_url(base_url);
    match service::probe_health(base_url, service::PROBE_TIMEOUT) {
        Ok(info) => {
            println!(
                "服务端可用：{url}（status={}，version={}）",
                info.status, info.version
            );
            ExitCode::SUCCESS
        }
        Err(err) => {
            println!("服务端不可用：{url}（{err}）");
            ExitCode::from(1)
        }
    }
}

/// 执行自启 CLI 动作并打印结果。
fn run_autostart(action: AutostartAction) -> ExitCode {
    match action {
        AutostartAction::Enable => {
            let exe = match std::env::current_exe() {
                Ok(exe) => exe,
                Err(err) => {
                    println!("开机自启启用失败：无法确定当前程序路径（{err}）");
                    return ExitCode::from(1);
                }
            };
            let command_line = autostart::command_line_for(&exe);
            match autostart::enable(&command_line) {
                Ok(()) => {
                    println!(
                        "已启用开机自启：HKCU\\{} 的 {} = {}",
                        autostart::RUN_SUBKEY,
                        autostart::VALUE_NAME,
                        command_line
                    );
                    ExitCode::SUCCESS
                }
                Err(err) => {
                    println!("开机自启启用失败：{err}");
                    ExitCode::from(1)
                }
            }
        }
        AutostartAction::Disable => match autostart::disable() {
            Ok(true) => {
                println!("已禁用开机自启（已删除注册表值 {}）", autostart::VALUE_NAME);
                ExitCode::SUCCESS
            }
            Ok(false) => {
                println!(
                    "开机自启未启用（注册表中没有 {}，无需删除）",
                    autostart::VALUE_NAME
                );
                ExitCode::SUCCESS
            }
            Err(err) => {
                println!("禁用开机自启失败：{err}");
                ExitCode::from(1)
            }
        },
        AutostartAction::Status => match autostart::query() {
            Ok(Some(command_line)) => {
                println!(
                    "开机自启：已启用（HKCU\\{} 的 {} = {}）",
                    autostart::RUN_SUBKEY,
                    autostart::VALUE_NAME,
                    command_line
                );
                ExitCode::SUCCESS
            }
            Ok(None) => {
                println!("开机自启：未启用");
                ExitCode::SUCCESS
            }
            Err(err) => {
                println!("查询开机自启状态失败：{err}");
                ExitCode::from(1)
            }
        },
    }
}

/// 桌面壳应用：桌面端生产 UI（`ui::DesktopUi`：D-01～D-08 + 设置 + 占位页），
/// 并在 egui 主循环里处理托盘命令与本地服务端子进程的生命周期。
struct DesktopApp {
    ui: ui::DesktopUi,
    tray: Option<tray::TrayHandle>,
    /// `--start-server` 拉起的本地服务端子进程；Drop 时终止（窗口退出即清理）。
    _managed: Option<service::ManagedServer>,
}

impl DesktopApp {
    /// 在 egui 主线程上轮询托盘线程投递的命令，并用 `ViewportCommand` 操作主窗口。
    fn handle_tray_commands(&mut self, ctx: &eframe::egui::Context) {
        let Some(tray) = self.tray.as_ref() else {
            return;
        };
        while let Some(command) = tray.try_recv() {
            match command {
                tray::TrayCommand::ShowWindow => {
                    // 恢复最小化/隐藏的窗口并聚焦。
                    ctx.send_viewport_cmd(eframe::egui::ViewportCommand::Visible(true));
                    ctx.send_viewport_cmd(eframe::egui::ViewportCommand::Minimized(false));
                    ctx.send_viewport_cmd(eframe::egui::ViewportCommand::Focus);
                }
                tray::TrayCommand::Quit => {
                    // 与点击窗口关闭按钮同路径：ViewportCommand::Close 结束 eframe 主循环。
                    ctx.send_viewport_cmd(eframe::egui::ViewportCommand::Close);
                }
            }
        }
    }
}

impl eframe::App for DesktopApp {
    fn logic(&mut self, ctx: &eframe::egui::Context, _frame: &mut eframe::Frame) {
        // egui 0.38：logic 在每次 ui 之前调用；窗口隐藏时由 request_repaint 唤醒后也会调用，
        // 因此托盘的“显示窗口/退出”命令都在这里处理。
        self.handle_tray_commands(ctx);
    }

    fn ui(&mut self, ui: &mut eframe::egui::Ui, _frame: &mut eframe::Frame) {
        // 桌面端生产 UI：全屏星空底 + 响应式逻辑画布（vw×vh 铺满窗口）+ 左侧导航 + 顶栏 + 页面。
        self.ui.frame(ui);
    }
}

/// 打开原生窗口（eframe/egui，默认 1440×900，可缩放，最小 960×560；首帧按显示器尺寸自适应，
/// 不超出屏幕）；界面按窗口比例响应式铺满（无黑边）；托盘初始化失败只记录，不阻塞窗口。
fn run_gui(
    managed: Option<service::ManagedServer>,
    base_url: &str,
    auto_local: Option<String>,
) -> ExitCode {
    // 验收辅助：Q1_WINDOW=1100x700 可在小屏上覆盖窗口初始尺寸（默认 1440×900）。
    let override_window = std::env::var("Q1_WINDOW").is_ok();
    let (win_w, win_h) = std::env::var("Q1_WINDOW")
        .ok()
        .and_then(|s| {
            let mut it = s.split('x');
            let w: f32 = it.next()?.trim().parse().ok()?;
            let h: f32 = it.next()?.trim().parse().ok()?;
            (w >= 400.0 && h >= 300.0).then_some((w, h))
        })
        .unwrap_or((1440.0, 900.0));
    let min_size = if override_window {
        [640.0, 480.0]
    } else {
        [960.0, 560.0]
    };
    let options = eframe::NativeOptions {
        viewport: eframe::egui::ViewportBuilder::default()
            .with_title(q1_app::app_title())
            // 窗口 / 任务栏图标：用户提供的图标包（cel-shading-curious）。
            .with_icon(icon::app_icon())
            .with_inner_size([win_w, win_h])
            .with_min_inner_size(min_size)
            // 多分辨率：窗口不超出显示器工作区（首帧再按 monitor_size 自适应缩小）。
            .with_clamp_size_to_monitor_size(true),
        ..Default::default()
    };
    let base_url_owned = base_url.to_string();
    let auto_local_owned = auto_local;
    let result = eframe::run_native(
        q1_app::app_title(),
        options,
        Box::new(move |cc| {
            let ctx = cc.egui_ctx.clone();
            // 托盘线程独立运行；菜单/左键事件 → mpsc → 主线程 logic() 轮询 → ViewportCommand。
            let tray = match tray::TrayHandle::spawn(move || ctx.request_repaint()) {
                Ok(handle) => Some(handle),
                Err(err) => {
                    eprintln!("系统托盘不可用（窗口仍可正常使用）：{err}");
                    None
                }
            };
            Ok(Box::new(DesktopApp {
                ui: ui::DesktopUi::new(cc, &base_url_owned, auto_local_owned.as_deref()),
                tray,
                _managed: managed,
            }))
        }),
    );
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("窗口运行失败：{err}");
            ExitCode::from(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn probe_timeout_constant_is_short() {
        // 健康探测超时应足够短，避免 --check-server 在无人监听端口时长时间挂起。
        assert!(service::PROBE_TIMEOUT <= Duration::from_secs(3));
        assert_eq!(Duration::from_secs(2), service::PROBE_TIMEOUT);
    }
}
