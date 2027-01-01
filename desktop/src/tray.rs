//! Windows 系统托盘：在独立线程里创建托盘图标（`tray-icon` crate）与右键菜单
//! （显示窗口 / 退出），并在该线程跑 Win32 消息循环；托盘事件通过
//! `std::sync::mpsc` 通道发回 egui 主线程，主线程在 `eframe::App::logic` 中轮询，
//! 再用 `egui::ViewportCommand`（Visible/Focus/Minimized/Close）操作窗口。
//!
//! 为什么用独立线程：eframe/winit 占着主线程的事件循环，托盘需要自己的消息泵；
//! `tray-icon` 在 Windows 上要求创建图标的线程持续泵消息。egui 的 `Context` 可跨线程
//! `request_repaint()`，因此托盘线程在投递命令后顺便唤醒主循环，主循环无需空转轮询。
//!
//! 失败降级：托盘初始化失败不影响窗口/CLI 主流程（`spawn` 返回 `Err`，调用方继续运行）。

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, Sender};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use tray_icon::menu::{Menu, MenuEvent, MenuItem, PredefinedMenuItem};
use tray_icon::{Icon, MouseButton, TrayIcon, TrayIconBuilder, TrayIconEvent};

use crate::icon::{TRAY_ICON_SIZE, tray_icon_rgba};

/// 托盘菜单项 ID（显示窗口）。
pub const MENU_ID_SHOW: &str = "q1-tray.show";
/// 托盘菜单项 ID（退出）。
pub const MENU_ID_QUIT: &str = "q1-tray.quit";

/// 托盘线程 → egui 主线程的命令。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TrayCommand {
    /// 显示并聚焦主窗口。
    ShowWindow,
    /// 退出应用（主线程发送 `ViewportCommand::Close`）。
    Quit,
}

/// 托盘线程消息泵的轮询间隔。
const TRAY_POLL_INTERVAL: Duration = Duration::from_millis(20);
/// 等待托盘初始化握手结果的超时。
const TRAY_READY_TIMEOUT: Duration = Duration::from_secs(5);

/// 托盘线程句柄：主线程持有它来接收 [`TrayCommand`]；drop 时通知托盘线程退出并 join。
pub struct TrayHandle {
    rx: Receiver<TrayCommand>,
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl TrayHandle {
    /// 启动托盘线程。`repaint` 在投递命令后被调用（通常为 `egui::Context::request_repaint`）。
    ///
    /// 等待托盘线程完成初始化握手（创建图标/菜单/注册托盘）后才返回：
    /// 返回 `Err` 表示托盘不可用（原因写入错误串），调用方应继续运行窗口。
    pub fn spawn(repaint: impl Fn() + Send + 'static) -> Result<Self, String> {
        let (tx, rx) = mpsc::channel::<TrayCommand>();
        let (ready_tx, ready_rx) = mpsc::channel::<Result<(), String>>();
        let stop = Arc::new(AtomicBool::new(false));
        let stop_thread = Arc::clone(&stop);
        let thread = thread::spawn(move || {
            tray_thread(tx, Box::new(repaint), ready_tx, stop_thread);
        });
        match ready_rx.recv_timeout(TRAY_READY_TIMEOUT) {
            Ok(Ok(())) => Ok(Self {
                rx,
                stop,
                thread: Some(thread),
            }),
            Ok(Err(err)) => {
                let _ = thread.join();
                Err(err)
            }
            Err(_) => {
                stop.store(true, Ordering::SeqCst);
                Err("托盘线程初始化超时".to_string())
            }
        }
    }

    /// 非阻塞取出下一条托盘命令；没有则返回 `None`。
    pub fn try_recv(&self) -> Option<TrayCommand> {
        self.rx.try_recv().ok()
    }
}

impl Drop for TrayHandle {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

/// 构建托盘图标与菜单（必须在托盘线程内调用；返回的 `TrayIcon` 需在该线程存活到退出）。
fn build_tray() -> Result<TrayIcon, String> {
    let menu = Menu::new();
    let show_item = MenuItem::with_id(MENU_ID_SHOW, "显示窗口", true, None);
    let quit_item = MenuItem::with_id(MENU_ID_QUIT, "退出", true, None);
    let separator = PredefinedMenuItem::separator();
    menu.append(&show_item)
        .map_err(|e| format!("托盘菜单创建失败：{e}"))?;
    menu.append(&separator)
        .map_err(|e| format!("托盘菜单创建失败：{e}"))?;
    menu.append(&quit_item)
        .map_err(|e| format!("托盘菜单创建失败：{e}"))?;

    let icon = Icon::from_rgba(tray_icon_rgba(), TRAY_ICON_SIZE, TRAY_ICON_SIZE)
        .map_err(|e| format!("托盘图标数据无效：{e}"))?;
    TrayIconBuilder::new()
        .with_tooltip("派蒙的冒险笔记")
        .with_icon(icon)
        .with_menu(Box::new(menu))
        // 左键单击直接显示窗口；右键弹出菜单（显示窗口 / 退出）。
        .with_menu_on_left_click(false)
        .build()
        .map_err(|e| format!("系统托盘注册失败：{e}"))
}

/// 把菜单项 ID 映射为托盘命令（纯函数，便于单测）。
fn menu_command_for(id: &str) -> Option<TrayCommand> {
    match id {
        MENU_ID_SHOW => Some(TrayCommand::ShowWindow),
        MENU_ID_QUIT => Some(TrayCommand::Quit),
        _ => None,
    }
}

/// 托盘线程主体：初始化 → 握手 → 事件循环（菜单事件 + 图标点击 + Win32 消息泵）→ 退出时销毁图标。
fn tray_thread(
    tx: Sender<TrayCommand>,
    repaint: Box<dyn Fn() + Send>,
    ready_tx: Sender<Result<(), String>>,
    stop: Arc<AtomicBool>,
) {
    let tray = match build_tray() {
        Ok(tray) => tray,
        Err(err) => {
            let _ = ready_tx.send(Err(err));
            return;
        }
    };
    if ready_tx.send(Ok(())).is_err() {
        // 主线程已不再等待（例如初始化超时）：直接销毁托盘退出。
        drop(tray);
        return;
    }

    while !stop.load(Ordering::SeqCst) {
        // 1) 菜单事件（显示窗口 / 退出）。
        while let Ok(event) = MenuEvent::receiver().try_recv() {
            let id: &str = event.id().as_ref();
            if let Some(command) = menu_command_for(id) {
                let _ = tx.send(command);
                repaint();
            }
        }
        // 2) 托盘图标点击：左键单击/双击 => 显示窗口。
        while let Ok(event) = TrayIconEvent::receiver().try_recv() {
            let show = matches!(
                event,
                TrayIconEvent::Click {
                    button: MouseButton::Left,
                    ..
                } | TrayIconEvent::DoubleClick {
                    button: MouseButton::Left,
                    ..
                }
            );
            if show {
                let _ = tx.send(TrayCommand::ShowWindow);
                repaint();
            }
        }
        // 3) 泵本线程的 Win32 消息（托盘隐藏窗口的回调、菜单弹出都需要它）。
        pump_messages();
        thread::sleep(TRAY_POLL_INTERVAL);
    }

    // 在创建它的线程里销毁托盘图标与菜单。
    drop(tray);
}

/// 非阻塞地取出并分发当前线程的 Win32 消息。
fn pump_messages() {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        DispatchMessageW, MSG, PM_REMOVE, PeekMessageW, TranslateMessage,
    };
    unsafe {
        let mut msg: MSG = std::mem::zeroed();
        while PeekMessageW(&mut msg, std::ptr::null_mut(), 0, 0, PM_REMOVE) != 0 {
            let _ = TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn menu_ids_are_distinct_and_stable() {
        assert_ne!(MENU_ID_SHOW, MENU_ID_QUIT);
        assert_eq!(MENU_ID_SHOW, "q1-tray.show");
        assert_eq!(MENU_ID_QUIT, "q1-tray.quit");
    }

    #[test]
    fn tray_icon_data_is_valid_for_tray_icon_crate() {
        // 与 build_tray 中相同的构造路径：程序化 RGBA 必须能被 tray-icon 接受。
        let rgba = tray_icon_rgba();
        let icon = Icon::from_rgba(rgba, TRAY_ICON_SIZE, TRAY_ICON_SIZE);
        assert!(icon.is_ok(), "托盘图标数据应合法：{:?}", icon.err());
    }

    #[test]
    fn menu_ids_map_to_commands() {
        assert_eq!(
            menu_command_for(MENU_ID_SHOW),
            Some(TrayCommand::ShowWindow)
        );
        assert_eq!(menu_command_for(MENU_ID_QUIT), Some(TrayCommand::Quit));
        assert_eq!(menu_command_for("q1-tray.unknown"), None);
        assert_eq!(menu_command_for(""), None);
    }

    #[test]
    fn tray_command_is_copy_and_comparable() {
        let cmd = TrayCommand::ShowWindow;
        let copied = cmd;
        assert_eq!(cmd, copied);
        assert_ne!(TrayCommand::ShowWindow, TrayCommand::Quit);
    }
}
