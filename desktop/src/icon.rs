//! 应用图标数据（用户 2027-01-01 提供的图标包 `cel-shading-curious`，见 `assets/icons/README.md`）。
//!
//! - 托盘图标：32×32 RGBA（`icon_data::TRAY_ICON_32_RGBA`）；
//! - 窗口 / 任务栏图标：64×64 RGBA（`icon_data::APP_ICON_64_RGBA`，交给 `ViewportBuilder::with_icon`）；
//! - exe 文件图标：`desktop/icons/app.ico` 由 `desktop/build.rs` 用 windres 编入资源段。
//!
//! 像素常量在 `icon_data.rs`（由 `.tools/apply_icons.py` 从 `assets/icons/cel-shading-curious/`
//! 的 `icon-32.png` / `icon-64.png` 生成）；不再使用程序化圆盘图标。

use crate::icon_data::{APP_ICON_64_RGBA, APP_ICON_SIZE, TRAY_ICON_32_RGBA};

/// 托盘图标边长（像素）。
pub use crate::icon_data::TRAY_ICON_SIZE;

/// 托盘图标 32×32 RGBA（每像素 R,G,B,A；非预乘）。
pub fn tray_icon_rgba() -> Vec<u8> {
    TRAY_ICON_32_RGBA.to_vec()
}

/// 窗口 / 任务栏图标（64×64 RGBA，非预乘）。
pub fn app_icon() -> eframe::egui::IconData {
    eframe::egui::IconData {
        rgba: APP_ICON_64_RGBA.to_vec(),
        width: APP_ICON_SIZE,
        height: APP_ICON_SIZE,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pixel(rgba: &[u8], x: u32, y: u32) -> [u8; 4] {
        let idx = ((y * TRAY_ICON_SIZE + x) * 4) as usize;
        [rgba[idx], rgba[idx + 1], rgba[idx + 2], rgba[idx + 3]]
    }

    #[test]
    fn icon_has_expected_dimensions() {
        let rgba = tray_icon_rgba();
        assert_eq!(rgba.len(), (TRAY_ICON_SIZE * TRAY_ICON_SIZE * 4) as usize);
        assert_eq!(TRAY_ICON_SIZE, 32);
        // 同一输入每次生成结果一致（常量数据的拷贝）。
        assert_eq!(rgba, tray_icon_rgba());
        let app = app_icon();
        assert_eq!(app.width, 64);
        assert_eq!(app.height, 64);
        assert_eq!(app.rgba.len(), (64 * 64 * 4) as usize);
    }

    #[test]
    fn icon_is_opaque_full_bleed_square() {
        let rgba = tray_icon_rgba();
        // 图标为满幅方形（RGBA，alpha 全 255），四角不透明（圆角由系统遮罩处理）。
        for (x, y) in [(0, 0), (31, 0), (0, 31), (31, 31), (16, 16)] {
            assert_eq!(pixel(&rgba, x, y)[3], 255, "({x},{y}) 应不透明");
        }
        assert!(rgba.as_chunks::<4>().0.iter().all(|p| p[3] == 255));
    }

    #[test]
    fn icon_has_starry_blue_background_and_bright_figure() {
        let rgba = tray_icon_rgba();
        let pixels = rgba.as_chunks::<4>().0;
        // 深蓝星空底：蓝色分量明显高于红色。
        let blueish = pixels
            .iter()
            .filter(|p| p[2] as i32 > p[0] as i32 + 40)
            .count();
        // 奶白头发 / 金色星芒 / 肤色：亮且偏暖（红 > 绿 > 蓝）。
        let bright_warm = pixels
            .iter()
            .filter(|p| p[0] > 180 && p[1] > 140 && p[0] >= p[2])
            .count();
        assert!(blueish > 150, "blueish={blueish}");
        assert!(bright_warm > 150, "bright_warm={bright_warm}");
        // 不是单色图。
        assert!(pixels.iter().any(|p| p[0] > 200 && p[2] > 180));
        // 角落为深蓝（不是纯白/黑底）。
        let corner = pixel(&rgba, 0, 0);
        assert!(corner[2] > corner[0] && corner[0] < 80, "{corner:?}");
    }
}
