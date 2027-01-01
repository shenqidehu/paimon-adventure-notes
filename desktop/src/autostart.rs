//! 开机自启：`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 下 `REG_SZ` 值 `PaimonAdventureNotes`。
//!
//! 约定：
//! - 只有显式 CLI（`--enable-autostart` / `--disable-autostart`）才写注册表；
//!   `--autostart-status` 只读；默认启动与 `--autostart` 标志都不触碰注册表。
//! - 只写当前用户（HKCU），不需要管理员权限；卸载/禁用即删除该值。
//! - 值数据为命令行 `"<当前 exe 路径>" --autostart`，与 [`crate::args::parse`] 的 `--autostart` 对应。
//! - 单元测试只验证命令行构造，不实际读写注册表（真实注册表往返验证见 `desktop/README.md`）。

use std::path::Path;

/// HKCU 下的 Run 子键（相对 `HKEY_CURRENT_USER`）。
pub const RUN_SUBKEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
/// 开机自启值名。
pub const VALUE_NAME: &str = "PaimonAdventureNotes";
/// 自启时附加的命令行标志。
pub const AUTOSTART_ARG: &str = "--autostart";

/// 构造开机自启命令行：`"<exe 路径>" --autostart`（路径加引号，兼容带空格的路径）。
pub fn command_line_for(exe: &Path) -> String {
    format!("\"{}\" {AUTOSTART_ARG}", exe.display())
}

#[cfg(windows)]
mod imp {
    use super::{RUN_SUBKEY, VALUE_NAME};
    use windows_sys::Win32::Foundation::{ERROR_FILE_NOT_FOUND, ERROR_SUCCESS};
    use windows_sys::Win32::System::Registry::{
        HKEY, HKEY_CURRENT_USER, KEY_QUERY_VALUE, KEY_SET_VALUE, KEY_WOW64_64KEY, REG_EXPAND_SZ,
        REG_SZ, REG_VALUE_TYPE, RegCloseKey, RegDeleteValueW, RegOpenKeyExW, RegQueryValueExW,
        RegSetValueExW,
    };

    /// UTF-16 编码并以 NUL 结尾。
    fn wide(text: &str) -> Vec<u16> {
        text.encode_utf16().chain(std::iter::once(0)).collect()
    }

    fn open_run_key(access: u32) -> Result<HKEY, String> {
        let subkey = wide(RUN_SUBKEY);
        let mut hkey: HKEY = std::ptr::null_mut();
        // 显式使用 64 位视图：本程序是 x86_64，避免注册表重定向到 Wow6432Node 造成读写不一致。
        let rc = unsafe {
            RegOpenKeyExW(
                HKEY_CURRENT_USER,
                subkey.as_ptr(),
                0,
                access | KEY_WOW64_64KEY,
                &mut hkey,
            )
        };
        if rc == ERROR_SUCCESS {
            Ok(hkey)
        } else {
            Err(format!(
                "打开注册表键 HKCU\\{RUN_SUBKEY} 失败（错误码 {rc}）"
            ))
        }
    }

    /// 写入自启命令行（`REG_SZ`）。调用方必须已经获得用户显式 CLI 意图。
    pub fn enable(command_line: &str) -> Result<(), String> {
        let hkey = open_run_key(KEY_SET_VALUE | KEY_QUERY_VALUE)?;
        let name = wide(VALUE_NAME);
        let data = wide(command_line);
        let bytes = data.len() * std::mem::size_of::<u16>();
        let rc = unsafe {
            RegSetValueExW(
                hkey,
                name.as_ptr(),
                0,
                REG_SZ,
                data.as_ptr() as *const u8,
                bytes as u32,
            )
        };
        unsafe {
            RegCloseKey(hkey);
        }
        if rc == ERROR_SUCCESS {
            Ok(())
        } else {
            Err(format!("写入注册表值 {VALUE_NAME} 失败（错误码 {rc}）"))
        }
    }

    /// 删除自启值。返回 `Ok(true)` 表示确实删除了一个存在的值，`Ok(false)` 表示本来就不存在。
    pub fn disable() -> Result<bool, String> {
        let hkey = match open_run_key(KEY_SET_VALUE | KEY_QUERY_VALUE) {
            Ok(hkey) => hkey,
            // Run 键本身不存在 => 自启未启用，视为成功。
            Err(_) => return Ok(false),
        };
        let name = wide(VALUE_NAME);
        let rc = unsafe { RegDeleteValueW(hkey, name.as_ptr()) };
        unsafe {
            RegCloseKey(hkey);
        }
        if rc == ERROR_SUCCESS {
            Ok(true)
        } else if rc == ERROR_FILE_NOT_FOUND {
            Ok(false)
        } else {
            Err(format!("删除注册表值 {VALUE_NAME} 失败（错误码 {rc}）"))
        }
    }

    /// 读取自启值（只读）。`Ok(None)` 表示未启用；`Ok(Some(cmd))` 为当前命令行。
    pub fn query() -> Result<Option<String>, String> {
        let hkey = match open_run_key(KEY_QUERY_VALUE) {
            Ok(hkey) => hkey,
            Err(_) => return Ok(None),
        };
        let name = wide(VALUE_NAME);
        let mut value_type: REG_VALUE_TYPE = 0;
        let mut size: u32 = 0;
        let rc = unsafe {
            RegQueryValueExW(
                hkey,
                name.as_ptr(),
                std::ptr::null_mut(),
                &mut value_type,
                std::ptr::null_mut(),
                &mut size,
            )
        };
        if rc == ERROR_FILE_NOT_FOUND {
            unsafe {
                RegCloseKey(hkey);
            }
            return Ok(None);
        }
        if rc != ERROR_SUCCESS {
            unsafe {
                RegCloseKey(hkey);
            }
            return Err(format!(
                "读取注册表值 {VALUE_NAME} 的大小失败（错误码 {rc}）"
            ));
        }
        if value_type != REG_SZ && value_type != REG_EXPAND_SZ {
            unsafe {
                RegCloseKey(hkey);
            }
            return Err(format!(
                "注册表值 {VALUE_NAME} 不是字符串类型（类型码 {value_type}）"
            ));
        }
        let mut buf = vec![0u16; (size as usize).div_ceil(2) + 1];
        let mut size_in = (buf.len() * std::mem::size_of::<u16>()) as u32;
        let rc = unsafe {
            RegQueryValueExW(
                hkey,
                name.as_ptr(),
                std::ptr::null_mut(),
                &mut value_type,
                buf.as_mut_ptr() as *mut u8,
                &mut size_in,
            )
        };
        unsafe {
            RegCloseKey(hkey);
        }
        if rc != ERROR_SUCCESS {
            return Err(format!("读取注册表值 {VALUE_NAME} 失败（错误码 {rc}）"));
        }
        let units = (size_in as usize) / 2;
        let mut text = String::from_utf16_lossy(&buf[..units.min(buf.len())]);
        while text.ends_with('\0') {
            text.pop();
        }
        Ok(Some(text))
    }
}

#[cfg(not(windows))]
mod imp {
    pub fn enable(_command_line: &str) -> Result<(), String> {
        Err("开机自启仅支持 Windows".to_string())
    }

    pub fn disable() -> Result<bool, String> {
        Err("开机自启仅支持 Windows".to_string())
    }

    pub fn query() -> Result<Option<String>, String> {
        Err("开机自启仅支持 Windows".to_string())
    }
}

pub use imp::{disable, enable, query};

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    #[test]
    fn command_line_quotes_path_and_appends_flag() {
        let exe = PathBuf::from(r"C:\Program Files\Paimon Notes\q1-desktop.exe");
        let line = command_line_for(&exe);
        assert_eq!(
            line,
            "\"C:\\Program Files\\Paimon Notes\\q1-desktop.exe\" --autostart"
        );
        assert!(line.starts_with('"'));
        assert!(line.ends_with("\" --autostart"));
    }

    #[test]
    fn command_line_round_trips_through_cli_parser() {
        // 由 `command_line_for` 生成的命令行（去掉 exe 部分）必须能被参数解析器接受为被动 --autostart 标志。
        let line = command_line_for(&PathBuf::from(r"D:\Apps\q1\q1-desktop.exe"));
        let suffix = line.split("\" ").nth(1).expect("引号后的参数");
        let cli = crate::args::parse(suffix.split_whitespace().map(|s| s.to_string()))
            .expect("自启命令行应可解析");
        assert!(cli.autostart);
        assert_eq!(
            cli.autostart_action(),
            None,
            "自启标志不得触发任何注册表写操作"
        );
        assert!(!cli.help && !cli.check_server && !cli.start_server);
    }

    #[test]
    fn constants_are_stable() {
        assert_eq!(RUN_SUBKEY, r"Software\Microsoft\Windows\CurrentVersion\Run");
        assert_eq!(VALUE_NAME, "PaimonAdventureNotes");
        assert_eq!(AUTOSTART_ARG, "--autostart");
    }
}
