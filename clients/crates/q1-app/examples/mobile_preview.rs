//! 本地预览入口（开发/验收用）：以桌面窗口运行手机端 `q1_app::Q1App`。
//!
//! Android 真机构建仍由 `android/` 的 `android_main` 入口启动同一 `Q1App`，本示例只是让
//! 开发机可以不连设备就截图/走查手机端页面：`cargo run -p q1-app --example mobile_preview`。
//! 支持与 `q1-app` 相同的 `Q1_*` 验收环境变量（如 `Q1_SCREEN`、`Q1_REMOTE_USER`、`Q1_FREEZE`）。

fn main() -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: eframe::egui::ViewportBuilder::default()
            .with_title(q1_app::app_title())
            .with_inner_size([420.0, 700.0])
            .with_min_inner_size([360.0, 600.0]),
        ..Default::default()
    };
    eframe::run_native(
        q1_app::app_title(),
        options,
        Box::new(|cc| Ok(Box::new(q1_app::Q1App::new(cc)))),
    )
}
