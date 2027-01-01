//! 构建脚本：把 `desktop/icons/app.ico` 作为 Windows 资源（exe 文件图标）编入。
//!
//! - 用 MinGW 的 `windres` 把 `icons/app.rc` 编译为 COFF 目标文件，再通过
//!   `cargo:rustc-link-arg` 交给链接器（GNU 工具链）；找不到 windres 时只打印警告、不阻塞构建。
//! - 图标来源：用户提供的 `cel-shading-curious`（见 `assets/icons/README.md`）。
//! - `desktop/` 只面向 Windows 宿主构建；其它平台跳过。

use std::path::{Path, PathBuf};
use std::process::Command;

fn find_windres() -> Option<PathBuf> {
    if let Some(path) = std::env::var_os("WINDRES") {
        let p = PathBuf::from(path);
        if p.is_file() {
            return Some(p);
        }
    }
    if let Some(home) = std::env::var_os("USERPROFILE") {
        let p = PathBuf::from(home).join(".local/mingw64/bin/windres.exe");
        if p.is_file() {
            return Some(p);
        }
    }
    for candidate in [
        r"C:\Program Files\Git\mingw64\bin\windres.exe",
        r"C:\msys64\ucrt64\bin\windres.exe",
        r"C:\msys64\mingw64\bin\windres.exe",
    ] {
        let p = PathBuf::from(candidate);
        if p.is_file() {
            return Some(p);
        }
    }
    // 最后回退到 PATH（`where windres` 等价）。
    let out = Command::new("where").arg("windres").output().ok()?;
    if out.status.success() {
        let text = String::from_utf8_lossy(&out.stdout);
        if let Some(first) = text.lines().next() {
            let p = PathBuf::from(first.trim());
            if p.is_file() {
                return Some(p);
            }
        }
    }
    None
}

fn main() {
    println!("cargo:rerun-if-changed=icons/app.ico");
    println!("cargo:rerun-if-changed=icons/app.rc");
    if !cfg!(target_os = "windows") {
        return;
    }
    let manifest_dir = PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap_or_default());
    let out_dir = PathBuf::from(std::env::var("OUT_DIR").unwrap_or_default());
    let rc = manifest_dir.join("icons").join("app.rc");
    let ico = manifest_dir.join("icons").join("app.ico");
    if !rc.is_file() || !ico.is_file() {
        println!("cargo:warning=desktop/icons/app.rc 或 app.ico 缺失，跳过 exe 图标资源");
        return;
    }
    let Some(windres) = find_windres() else {
        println!("cargo:warning=未找到 windres，跳过 exe 文件图标资源（窗口/托盘图标不受影响）");
        return;
    };
    let out_obj: PathBuf = out_dir.join("q1_app_icon.o");
    // app.rc 里写的是相对路径 icons/app.ico，所以工作目录设为 manifest_dir。
    let status = Command::new(&windres)
        .current_dir(&manifest_dir)
        .arg("-O")
        .arg("coff")
        .arg("-i")
        .arg(Path::new("icons").join("app.rc"))
        .arg("-o")
        .arg(&out_obj)
        .status();
    match status {
        Ok(s) if s.success() && out_obj.is_file() => {
            println!("cargo:rustc-link-arg={}", out_obj.display());
        }
        Ok(s) => {
            println!("cargo:warning=windres 编译 app.rc 失败（status={s}），跳过 exe 图标资源")
        }
        Err(err) => println!("cargo:warning=无法运行 windres（{err}），跳过 exe 图标资源"),
    }
}
