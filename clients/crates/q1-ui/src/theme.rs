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
///
/// 注意：`.ttc` 是字体集合（多个 face）。Android 的 `NotoSansCJK-Regular.ttc` 依次是
/// JP / KR / **SC** / TC / HK —— 直接用 index 0 会拿到日文字形（「设」「门」等字形不对），
/// 所以这里按 face 的族名选简体中文（SC / YaHei / PingFang SC）那一个。
pub fn install_fonts(ctx: &Context) -> Option<String> {
    let mut found: Option<(&'static str, Vec<u8>)> = None;
    for path in font_candidates() {
        let Ok(bytes) = std::fs::read(path) else {
            continue;
        };
        if bytes.len() < 1024 {
            continue;
        }
        found = Some((path, bytes));
        break;
    }
    let (path, regular_bytes) = found?;

    let mut defs = FontDefinitions::default();
    // egui 默认拉丁字体保留在后面作 fallback；中文（SC）放首位。
    let default_prop = defs
        .families
        .get(&FontFamily::Proportional)
        .cloned()
        .unwrap_or_default();
    let regular_index = ttc_face_index(&regular_bytes);
    let mut regular = FontData::from_owned(regular_bytes);
    regular.index = regular_index;
    defs.font_data
        .insert("q1-cjk".to_owned(), Arc::new(regular));
    for family in [FontFamily::Proportional, FontFamily::Monospace] {
        defs.families
            .entry(family)
            .or_default()
            .insert(0, "q1-cjk".to_owned());
    }
    // 粗体族（标题/强调）：有系统粗体中文字体就用真粗体，否则回退到常规中文字体。
    let mut bold_family: Vec<String> = Vec::new();
    for bpath in bold_font_candidates() {
        let Ok(bytes) = std::fs::read(bpath) else {
            continue;
        };
        if bytes.len() < 1024 {
            continue;
        }
        let bold_index = ttc_face_index(&bytes);
        let mut bold = FontData::from_owned(bytes);
        bold.index = bold_index;
        defs.font_data
            .insert("q1-cjk-bold".to_owned(), Arc::new(bold));
        bold_family.push("q1-cjk-bold".to_owned());
        break;
    }
    bold_family.push("q1-cjk".to_owned());
    bold_family.extend(default_prop);
    defs.families
        .insert(FontFamily::Name("bold".into()), bold_family);
    ctx.set_fonts(defs);
    Some(path.to_owned())
}

/// 粗体中文字体候选（只列本机粗体文件；找不到时粗体族回退到常规中文字体）。
pub fn bold_font_candidates() -> &'static [&'static str] {
    &[
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyhbd.ttf",
        r"C:\Windows\Fonts\Dengb.ttf",
        r"C:\Windows\Fonts\simhei.ttf",
        "/system/fonts/NotoSansCJK-Bold.ttc",
        "/system/fonts/NotoSansCJKsc-Bold.otf",
        "/system/fonts/NotoSansSC-Bold.otf",
        "/System/Library/Fonts/PingFang.ttc",
    ]
}

/// 从 `.ttc` 字体集合里选简体中文 face 的 index；不是 `.ttc` 或解析失败返回 0。
///
/// 只支持 TTC v1/v2（`ttcf` 头）的 name 表解析：优先选择族名含 `SC` / `YaHei` /
/// `PingFang SC` 的 face；否则取第一个 `Sans CJK` face；再否则 0。
fn ttc_face_index(bytes: &[u8]) -> u32 {
    if bytes.len() < 16 || &bytes[0..4] != b"ttcf" {
        return 0;
    }
    let num = u32::from_be_bytes([bytes[8], bytes[9], bytes[10], bytes[11]]) as usize;
    if num == 0 || num > 64 {
        return 0;
    }
    let mut first_sans = None;
    for i in 0..num {
        let p = 12 + i * 4;
        if p + 4 > bytes.len() {
            break;
        }
        let off = u32::from_be_bytes([bytes[p], bytes[p + 1], bytes[p + 2], bytes[p + 3]]) as usize;
        let Some(name) = ttc_face_family(bytes, off) else {
            continue;
        };
        if name.contains(" SC") || name.contains("YaHei") || name.contains("PingFang SC") {
            return i as u32;
        }
        if name.contains("Sans CJK") && first_sans.is_none() {
            first_sans = Some(i as u32);
        }
    }
    first_sans.unwrap_or(0)
}

/// 读 TTC 内某个 face 的族名（name 表 nameID 1，Windows Unicode BMP 英文记录）。
fn ttc_face_family(bytes: &[u8], face_off: usize) -> Option<String> {
    if face_off + 12 > bytes.len() {
        return None;
    }
    let num_tables = u16::from_be_bytes([bytes[face_off + 4], bytes[face_off + 5]]) as usize;
    let mut name_off = None;
    for t in 0..num_tables {
        let rec = face_off + 12 + t * 16;
        if rec + 16 > bytes.len() {
            break;
        }
        if &bytes[rec..rec + 4] == b"name" {
            name_off = Some(u32::from_be_bytes([
                bytes[rec + 8],
                bytes[rec + 9],
                bytes[rec + 10],
                bytes[rec + 11],
            ]) as usize);
            break;
        }
    }
    let no = name_off?;
    if no + 6 > bytes.len() {
        return None;
    }
    let count = u16::from_be_bytes([bytes[no + 2], bytes[no + 3]]) as usize;
    let str_off = u16::from_be_bytes([bytes[no + 4], bytes[no + 5]]) as usize;
    for r in 0..count {
        let rec = no + 6 + r * 12;
        if rec + 12 > bytes.len() {
            break;
        }
        let platform = u16::from_be_bytes([bytes[rec], bytes[rec + 1]]);
        let lang = u16::from_be_bytes([bytes[rec + 4], bytes[rec + 5]]);
        let name_id = u16::from_be_bytes([bytes[rec + 6], bytes[rec + 7]]);
        if platform != 3 || lang != 0x0409 || name_id != 1 {
            continue;
        }
        let len = u16::from_be_bytes([bytes[rec + 8], bytes[rec + 9]]) as usize;
        let off = u16::from_be_bytes([bytes[rec + 10], bytes[rec + 11]]) as usize;
        let start = no + str_off + off;
        let end = start.saturating_add(len).min(bytes.len());
        if start >= end || len % 2 != 0 {
            continue;
        }
        let units: Vec<u16> = bytes[start..end]
            .as_chunks::<2>()
            .0
            .iter()
            .map(|c| u16::from_be_bytes(*c))
            .collect();
        return Some(String::from_utf16_lossy(&units));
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

/// 粗体（标题 / 强调）：命中系统粗体中文字体时是真粗体，否则回退到常规中文字体。
pub fn bold(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("bold".into()))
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
        let b = bold_font_candidates();
        assert!(b.iter().any(|p| p.ends_with("msyhbd.ttc")));
        assert!(b.iter().any(|p| p.contains("Bold")));
    }

    #[test]
    fn ttc_face_index_is_zero_for_non_collection() {
        assert_eq!(ttc_face_index(b""), 0);
        assert_eq!(ttc_face_index(b"\x00\x01\x00\x00 not a ttc"), 0);
    }

    #[test]
    fn ttc_face_index_picks_sc_face_when_local_font_is_available() {
        // 本地开发缓存里有模拟器拉下来的 NotoSansCJK-Regular.ttc（不入库）；存在时验证选到 SC face。
        let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../../.cache/fonts/NotoSansCJK-Regular.ttc");
        let Ok(bytes) = std::fs::read(p) else {
            return;
        };
        if bytes.len() < 1024 || &bytes[0..4] != b"ttcf" {
            return;
        }
        // 该 TTC 的 face 顺序为 JP / KR / SC / TC / HK。
        assert_eq!(ttc_face_index(&bytes), 2);
    }
}
