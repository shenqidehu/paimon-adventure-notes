//! q1-android —— Android 壳（Rust，原生）。
//!
//! 设计（2026-12-31 用户指示：Rust 自研、不用 Java 环境、前端不用 Web）：
//! - 入口是 `android_main`（android-activity 的 NativeActivity 胶水），APK `hasCode=false`、
//!   没有 classes.dex，也没有 Kotlin/Java/Gradle/JDK、没有 WebView/HTML/CSS/JS。
//! - 绘制/输入基元：eframe/egui 0.38，Android 用 `glow`（OpenGL ES）。
//! - 页面与设计系统：`q1-app` + `q1-ui`（P0 效果图 2026-12-31 经用户批准；生产 UI 已落地：
//!   手机 M-01～M-09 + Q6 未出图状态 + 设置页，全部动效时间驱动）。
//! - 构建：`python android/build.py`（cargo-ndk → aapt2 → zipalign → 纯 Rust apksigner）。
//!
//! 本文件只做壳层：日志、panic 记录、把 `AndroidApp` 交给 eframe；生产 UI 在 `q1-ui` / `q1-app`。
//! 日志 tag 固定 `q1-android`，真机可用 `adb logcat -s q1-android`（或 `adb logcat | grep -i q1`）查看。
//!
//! 注意：非 Android 目标下本 crate 只保留日志级别/ tag 这类可测试的小逻辑（便于 Windows 上
//! `cargo test -p q1-android` 与 `cargo check --workspace`）；`android_main` 仅在 Android 目标编译。

pub mod ime_bridge;

/// logcat 日志 tag（android_logger 的 tag；与 `adb logcat -s q1-android` 对应）。
pub const LOG_TAG: &str = "q1-android";

/// 选择 android_logger 的最大日志级别：debug 构建 `Debug`（方便真机排障）、release 构建 `Info`。
pub const fn max_log_level(debug_assertions: bool) -> log::LevelFilter {
    if debug_assertions {
        log::LevelFilter::Debug
    } else {
        log::LevelFilter::Info
    }
}

/// Android 进程入口（由 android-activity 的 NativeActivity glue 调用）。
///
/// 只负责壳层：初始化日志 → 安装 panic 日志钩子 → 启动 eframe（glow / OpenGL ES）。
/// 启动失败写入 `log::error!`（logcat），不会静默退出。
#[cfg(target_os = "android")]
#[unsafe(no_mangle)]
fn android_main(app: winit::platform::android::activity::AndroidApp) {
    use log::{error, info, warn};

    // init_once：Activity 重建再次进入 android_main 时不会重复注册 logger。
    android_logger::init_once(
        android_logger::Config::default()
            .with_tag(LOG_TAG)
            .with_max_level(max_log_level(cfg!(debug_assertions))),
    );
    install_panic_log_hook();
    info!(
        "q1-android: android_main entered ({}; profile={}; log={})",
        q1_app::app_title(),
        if cfg!(debug_assertions) {
            "debug"
        } else {
            "release"
        },
        max_log_level(cfg!(debug_assertions)),
    );

    // 本机数据目录（星卡进度 starcard_progress.json / 行囊状态 bag_state.json 写这里）：
    // `AndroidApp::internal_data_path()` = 应用内部存储 `<data>/files`；再建 `q1/` 子目录。
    if let Some(data) = app.internal_data_path() {
        let dir = data.join("q1");
        // SAFETY: 启动阶段在 eframe 运行前设置进程级环境变量，此时无并发读线程；q1-app 的
        // AppState::new() 读取 Q1_DATA_DIR / Q1_HOME 决定本机数据目录。
        unsafe {
            std::env::set_var("Q1_DATA_DIR", &dir);
        }
        info!("q1-android: data dir = {}", dir.display());
    } else {
        warn!("q1-android: internal_data_path() unavailable; progress will stay in memory");
    }

    // Android 中文输入桥：注册每帧 IME 泵（q1-app 的 Q1App::ui 开头调用），并在 Java 主线程
    // 异步创建 JNI EditText 输入代理（启动早期完成，不阻塞 eframe）。
    ime_bridge::install(app.clone());

    let options = eframe::NativeOptions {
        // android_app 是 winit/eframe 在 Android 上创建事件循环的必需项（缺失时 eframe 报错）。
        android_app: Some(app),
        // 本项目只启用 eframe 的 glow 后端（无 wgpu/accesskit）；显式写出渲染器便于审阅。
        renderer: eframe::Renderer::Glow,
        ..Default::default()
    };
    match eframe::run_native(
        q1_app::app_title(),
        options,
        Box::new(|cc| Ok(Box::new(q1_app::Q1App::new(cc)))),
    ) {
        Ok(()) => info!("q1-android: eframe event loop exited"),
        Err(err) => error!("q1-android: failed to start eframe (glow): {err}"),
    }
}

/// 把 panic 写进 logcat（默认 panic 输出走 stderr，部分设备/工具链下不按 app tag 归档，不易检索）。
///
/// 只安装一次；仍链式调用原有 hook，保留默认的 panic 信息输出。
#[cfg(target_os = "android")]
fn install_panic_log_hook() {
    use std::sync::Once;
    static ONCE: Once = Once::new();
    ONCE.call_once(|| {
        let previous = std::panic::take_hook();
        std::panic::set_hook(Box::new(move |info| {
            log::error!("{LOG_TAG}: panic: {info}");
            previous(info);
        }));
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use log::LevelFilter;

    #[test]
    fn log_level_debug_and_release() {
        assert_eq!(max_log_level(true), LevelFilter::Debug);
        assert_eq!(max_log_level(false), LevelFilter::Info);
    }

    #[test]
    fn log_tag_is_stable() {
        assert_eq!(LOG_TAG, "q1-android");
    }

    #[test]
    fn ime_bridge_install_is_a_safe_noop_off_android() {
        // 非 Android 目标：`install()` 是无操作（真正的 JNI 桥只在 Android 目标编译）。
        crate::ime_bridge::install();
    }
}
