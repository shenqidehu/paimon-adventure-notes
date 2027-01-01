//! 设计 token 与字体（对齐 `docs/design/ui-overall/design-system.css` 与 README §6）。
//!
//! 值不随平台改变；所有尺寸在页面层按逻辑坐标（手机 390×844、电脑 1440×900）缩放。

use std::sync::Arc;

use egui::{Color32, Context, FontData, FontDefinitions, FontFamily, FontId, Stroke, Visuals};

// ---- 背景 ----
pub const BG0: Color32 = Color32::from_rgb(5, 8, 23);
pub const BG1: Color32 = Color32::from_rgb(8, 17, 41);
pub const BG2: Color32 = Color32::from_rgb(10, 22, 52);

// ---- 文字 ----
pub const INK: Color32 = Color32::from_rgb(238, 243, 255);
pub const INK2: Color32 = Color32::from_rgb(200, 213, 244);
pub const MUTED: Color32 = Color32::from_rgb(174, 187, 224);
pub const DIM: Color32 = Color32::from_rgb(127, 143, 189);

// ---- 主色 ----
pub const GOLD: Color32 = Color32::from_rgb(255, 217, 138);
pub const GOLD_DEEP: Color32 = Color32::from_rgb(255, 184, 92);
pub const SKY: Color32 = Color32::from_rgb(124, 196, 255);
pub const VIOLET: Color32 = Color32::from_rgb(183, 156, 255);

// ---- 状态 ----
pub const OK: Color32 = Color32::from_rgb(143, 224, 138);
pub const WARN: Color32 = Color32::from_rgb(255, 184, 92);
pub const DANGER: Color32 = Color32::from_rgb(255, 143, 143);

// ---- 半透明表面 ----
pub const LINE: Color32 = Color32::from_rgba_unmultiplied_const(124, 196, 255, 41);
pub const LINE_STRONG: Color32 = Color32::from_rgba_unmultiplied_const(124, 196, 255, 90);
pub const PANEL: Color32 = Color32::from_rgba_unmultiplied_const(15, 27, 62, 184);
pub const PANEL2: Color32 = Color32::from_rgba_unmultiplied_const(9, 17, 42, 209);
pub const PANEL_SOLID: Color32 = Color32::from_rgb(13, 24, 56);
pub const GOLD_SOFT: Color32 = Color32::from_rgba_unmultiplied_const(255, 217, 138, 34);
pub const SKY_SOFT: Color32 = Color32::from_rgba_unmultiplied_const(124, 196, 255, 34);
pub const VIOLET_SOFT: Color32 = Color32::from_rgba_unmultiplied_const(183, 156, 255, 34);
pub const DANGER_SOFT: Color32 = Color32::from_rgba_unmultiplied_const(255, 143, 143, 30);
pub const OK_SOFT: Color32 = Color32::from_rgba_unmultiplied_const(143, 224, 138, 30);
pub const WARN_SOFT: Color32 = Color32::from_rgba_unmultiplied_const(255, 184, 92, 30);
pub const SCRIM: Color32 = Color32::from_rgba_unmultiplied_const(2, 6, 20, 170);
pub const GOLD_MID: Color32 = Color32::from_rgb(255, 201, 115);

// ---- 圆角 / 间距 ----
pub const RADIUS: f32 = 22.0;
pub const RADIUS_M: f32 = 15.0;
pub const RADIUS_S: f32 = 10.0;
pub const S1: f32 = 4.0;
pub const S2: f32 = 8.0;
pub const S3: f32 = 12.0;
pub const S4: f32 = 16.0;
pub const S5: f32 = 24.0;
pub const S6: f32 = 32.0;
pub const S7: f32 = 48.0;

/// 圆角构造（逻辑像素 → `CornerRadius` 的 u8 口径）。
pub fn cr(radius: f32) -> egui::CornerRadius {
    egui::CornerRadius::same(radius.round().clamp(0.0, 255.0) as u8)
}

/// 描边快捷构造。
pub fn stroke(width: f32, color: Color32) -> Stroke {
    Stroke::new(width, color)
}

/// 系统字体候选（按优先级）。只读取本机已有字体，不入库任何字体文件。
pub fn font_candidates() -> &'static [&'static str] {
    &[
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\Deng.ttf",
        "/system/fonts/NotoSansCJK-Regular.ttc",
        "/system/fonts/NotoSansCJKsc-Regular.otf",
        "/system/fonts/NotoSansSC-Regular.otf",
        "/system/fonts/DroidSansFallback.ttf",
        "/System/Library/Fonts/PingFang.ttc",
    ]
}

/// 安装系统中文字体：成功返回使用的路径，找不到可用字体时返回 `None`（回退 egui 默认字体）。
///
/// egui 默认字体不含中文；本函数只读本机字体文件到内存，不写盘、不入库。
pub fn install_fonts(ctx: &Context) -> Option<String> {
    for path in font_candidates() {
        let Ok(bytes) = std::fs::read(path) else {
            continue;
        };
        if bytes.len() < 1024 {
            continue;
        }
        let mut defs = FontDefinitions::default();
        let name = "q1-cjk".to_owned();
        defs.font_data
            .insert(name.clone(), Arc::new(FontData::from_owned(bytes)));
        for family in [FontFamily::Proportional, FontFamily::Monospace] {
            defs.families
                .entry(family)
                .or_default()
                .insert(0, name.clone());
        }
        ctx.set_fonts(defs);
        return Some((*path).to_owned());
    }
    None
}

/// 全局样式：暗色底、面板/控件色对齐星空 token（自绘为主，标准控件也保持同一基调）。
pub fn apply_style(ctx: &Context) {
    let mut visuals = Visuals::dark();
    visuals.panel_fill = BG0;
    visuals.window_fill = BG1;
    visuals.faint_bg_color = PANEL2;
    visuals.extreme_bg_color = PANEL2;
    visuals.override_text_color = Some(INK);
    visuals.selection.bg_fill = SKY_SOFT;
    visuals.selection.stroke = Stroke::new(1.0, SKY);
    visuals.widgets.noninteractive.bg_fill = PANEL;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0, LINE);
    visuals.widgets.inactive.bg_fill = PANEL2;
    visuals.widgets.inactive.bg_stroke = Stroke::new(1.0, LINE);
    visuals.widgets.hovered.bg_fill = PANEL;
    visuals.widgets.hovered.bg_stroke = Stroke::new(1.0, SKY);
    visuals.widgets.active.bg_fill = PANEL;
    visuals.widgets.active.bg_stroke = Stroke::new(1.0, GOLD);
    ctx.set_theme(egui::ThemePreference::Dark);
    ctx.set_visuals(visuals);
    ctx.all_styles_mut(|style| {
        style.spacing.item_spacing = egui::vec2(S2, S2);
        style.spacing.button_padding = egui::vec2(S3, S2);
        style.spacing.window_margin = egui::Margin::same(0);
    });
}

/// 比例字体。
pub fn font(size: f32) -> FontId {
    FontId::proportional(size)
}

/// 等宽字体（时间、数字、ID）。
pub fn mono(size: f32) -> FontId {
    FontId::monospace(size)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tokens_match_design_system() {
        assert_eq!(BG0, Color32::from_rgb(0x05, 0x08, 0x17));
        assert_eq!(BG1, Color32::from_rgb(0x08, 0x11, 0x29));
        assert_eq!(BG2, Color32::from_rgb(0x0a, 0x16, 0x34));
        assert_eq!(INK, Color32::from_rgb(0xee, 0xf3, 0xff));
        assert_eq!(GOLD, Color32::from_rgb(0xff, 0xd9, 0x8a));
        assert_eq!(GOLD_DEEP, Color32::from_rgb(0xff, 0xb8, 0x5c));
        assert_eq!(SKY, Color32::from_rgb(0x7c, 0xc4, 0xff));
        assert_eq!(VIOLET, Color32::from_rgb(0xb7, 0x9c, 0xff));
        assert_eq!(OK, Color32::from_rgb(0x8f, 0xe0, 0x8a));
        assert_eq!(DANGER, Color32::from_rgb(0xff, 0x8f, 0x8f));
        assert_eq!(RADIUS, 22.0);
        assert_eq!(RADIUS_M, 15.0);
        assert_eq!(RADIUS_S, 10.0);
    }

    #[test]
    fn corner_radius_clamps() {
        assert_eq!(cr(22.0).nw, 22);
        assert_eq!(cr(-3.0).nw, 0);
        assert_eq!(cr(999.0).nw, 255);
    }

    #[test]
    fn font_candidates_include_windows_and_android() {
        let c = font_candidates();
        assert!(c.iter().any(|p| p.ends_with("msyh.ttc")));
        assert!(c.iter().any(|p| p.contains("NotoSansCJK")));
    }
}
