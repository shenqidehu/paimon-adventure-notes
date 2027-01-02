//! Windows IME 上下文兜底（v0.1 反馈「桌面端不能输入中文」的补救）。
//!
//! 链路：egui `TextEdit` 有焦点 → `PlatformOutput.ime = Some(IMEOutput)` →
//! egui-winit 调 `window.set_ime_allowed(true)` → winit 0.30.13 的
//! `ime::ImeContext::set_ime_allowed` 先检查 `GetSystemMetrics(SM_IMMENABLED) != 0`，
//! 为 0 时**直接返回**（Windows 10/11 上该指标可能为 0，即使系统装有中文输入法；
//! 本机实测 `SM_IMMENABLED=0`、但存在简体中文键盘布局 0x0804）→ `ImmAssociateContextEx`
//! 不会被调用，窗口 IME 上下文无法按 egui 的请求启用/恢复，中文的预编辑/提交消息进不来。
//!
//! 本模块不依赖 winit 的那个检查：在 egui 请求 / 释放 IME 时，直接对本进程主窗口调
//! `ImmAssociateContextEx`（`IACE_DEFAULT` 启用、`IACE_CHILDREN` 释放），与 winit 正常路径
//! （`SM_IMMENABLED != 0` 的机器）行为一致且幂等。只调用系统 DLL：user32 走 windows-sys
//! 现有 feature（`Win32_UI_WindowsAndMessaging`），imm32 用 raw `extern "system"`，不新增依赖。
//!
//! 设置环境变量 `Q1_IME_DIAG=1` 时把窗口初始 IME 上下文状态与每次切换打到 stderr（仅诊断）。

#[cfg(target_os = "windows")]
mod imp {
    use std::ffi::c_void;

    use windows_sys::Win32::Foundation::{HWND, LPARAM};
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        EnumWindows, GetWindowThreadProcessId, IsWindowVisible,
    };
    use windows_sys::core::BOOL;

    /// `ImmAssociateContextEx` 标志：仅子窗口保留上下文（释放本窗口的 IME 上下文）。
    const IACE_CHILDREN: u32 = 0x0001;
    /// `ImmAssociateContextEx` 标志：恢复系统默认 IME 上下文（启用本窗口的 IME）。
    const IACE_DEFAULT: u32 = 0x0010;
    /// `SM_IMMENABLED`：winit 用来判断是否调用 `ImmAssociateContextEx` 的指标。
    const SM_IMMENABLED: i32 = 66;

    #[link(name = "imm32")]
    unsafe extern "system" {
        fn ImmAssociateContextEx(hwnd: HWND, himc: *mut c_void, flags: u32) -> BOOL;
        fn ImmGetContext(hwnd: HWND) -> *mut c_void;
        fn ImmReleaseContext(hwnd: HWND, himc: *mut c_void) -> BOOL;
    }

    #[link(name = "user32")]
    unsafe extern "system" {
        fn GetSystemMetrics(nindex: i32) -> i32;
    }

    #[repr(C)]
    struct FindCtx {
        pid: u32,
        found: HWND,
    }

    unsafe extern "system" fn enum_proc(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let ctx = unsafe { &mut *(lparam as *mut FindCtx) };
        if unsafe { IsWindowVisible(hwnd) } == 0 {
            return 1;
        }
        let mut pid = 0u32;
        unsafe { GetWindowThreadProcessId(hwnd, &mut pid) };
        if pid == ctx.pid {
            ctx.found = hwnd;
            return 0;
        }
        1
    }

    /// 本进程的主窗口：枚举本进程可见的顶层窗口（托盘隐藏消息窗口不可见，会被跳过；
    /// 主窗口最小化到托盘时也为不可见，此时不触碰 IME 状态）。
    fn main_window() -> HWND {
        unsafe {
            let mut ctx = FindCtx {
                pid: std::process::id(),
                found: std::ptr::null_mut(),
            };
            EnumWindows(Some(enum_proc), &mut ctx as *mut FindCtx as LPARAM);
            ctx.found
        }
    }

    fn diag_enabled() -> bool {
        static DIAG: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        *DIAG.get_or_init(|| std::env::var_os("Q1_IME_DIAG").is_some())
    }

    /// Windows IME 上下文守卫：记录最近一次已应用到窗口的 IME 开关，仅在变化时调用 API。
    pub struct ImeGuard {
        hwnd: HWND,
        applied: Option<bool>,
        diag_logged: bool,
        diag_last_wanted: Option<bool>,
    }

    // 只在 egui 主线程（DesktopUi::frame）里使用；裸指针不跨线程。
    impl ImeGuard {
        /// 新建守卫（尚未绑定窗口）。
        pub fn new() -> Self {
            Self {
                hwnd: std::ptr::null_mut(),
                applied: None,
                diag_logged: false,
                diag_last_wanted: None,
            }
        }

        /// 按本帧 egui 是否请求 IME（`true` = 有文本框获得焦点）同步窗口的 IME 上下文关联。
        pub fn sync(&mut self, wanted: bool) {
            if self.hwnd.is_null() {
                self.hwnd = main_window();
            }
            if self.hwnd.is_null() {
                return;
            }
            if diag_enabled() && !self.diag_logged {
                self.diag_logged = true;
                let himc = unsafe { ImmGetContext(self.hwnd) };
                if !himc.is_null() {
                    unsafe { ImmReleaseContext(self.hwnd, himc) };
                }
                eprintln!(
                    "Q1_IME diag initial: hwnd={:?} ImmGetContext_null={} SM_IMMENABLED={}",
                    self.hwnd,
                    himc.is_null(),
                    unsafe { GetSystemMetrics(SM_IMMENABLED) }
                );
            }
            if diag_enabled() && self.diag_last_wanted != Some(wanted) {
                self.diag_last_wanted = Some(wanted);
                eprintln!(
                    "Q1_IME diag: wanted={wanted} (applied={:?}, hwnd={:?})",
                    self.applied, self.hwnd
                );
            }
            let current = self.applied.unwrap_or(false);
            if wanted == current {
                return;
            }
            let flags = if wanted { IACE_DEFAULT } else { IACE_CHILDREN };
            let ok = unsafe { ImmAssociateContextEx(self.hwnd, std::ptr::null_mut(), flags) };
            self.applied = Some(wanted);
            if diag_enabled() {
                let himc = unsafe { ImmGetContext(self.hwnd) };
                if !himc.is_null() {
                    unsafe { ImmReleaseContext(self.hwnd, himc) };
                }
                eprintln!(
                    "Q1_IME diag apply: wanted={wanted} ImmAssociateContextEx_ok={ok} ImmGetContext_null={}",
                    himc.is_null()
                );
            }
        }
    }
}

#[cfg(not(target_os = "windows"))]
mod imp {
    /// 非 Windows 平台的空实现（IME 由平台后端处理）。
    pub struct ImeGuard;

    impl ImeGuard {
        /// 新建守卫。
        pub fn new() -> Self {
            Self
        }

        /// 空实现。
        pub fn sync(&mut self, _wanted: bool) {}
    }
}

pub use imp::ImeGuard;
