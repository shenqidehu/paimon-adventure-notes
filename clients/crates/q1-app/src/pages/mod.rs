//! 手机端页面：M-01～M-09（P0）+ M-10 / M-11 / M-12 / M-14（P1）+ M-13 / M-15 / M-16 / M-17 / M-18（P2）
//! + 设置；公共状态栏、顶栏、底部导航、确认弹窗与 P1/P2 共用的排版 / 文案辅助。

pub mod bag;
pub mod echo_chain;
pub mod extract;
pub mod focus;
pub mod grading;
pub mod home;
pub mod ingest;
pub mod library;
pub mod misc;
pub mod notes;
pub mod paimon;
pub mod review;
pub mod sheet;
pub mod starcard;
pub mod warmup;

use egui::{Align2, Color32, Painter, Pos2, Rect, Sense, Stroke, Ui};

use crate::canvas::Canvas;
use crate::state::{AppState, Screen};
use q1_ui::motion::ease_out_cubic;
use q1_ui::theme::{
    self, BG0, DIM, GOLD, GOLD_DEEP, INK, INK2, LINE, MUTED, PANEL_SOLID, PANEL2, SCRIM, SKY,
    SKY_SOFT,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 绘制当前屏幕（含屏幕切换入场动画与 Toast）。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let t = ease_out_cubic(st.screen_anim.value());
    let dy = if st.reduce_motion {
        0.0
    } else {
        (1.0 - t) * 16.0
    };
    let cc = c.shifted_y(dy);
    ui.scope(|ui| {
        ui.multiply_opacity(t.clamp(0.0, 1.0));
        match st.screen {
            Screen::Home => home::draw(ui, &cc, st),
            Screen::Notes => notes::draw_notes(ui, &cc, st),
            Screen::Paimon => paimon::draw_paimon(ui, &cc, st),
            Screen::Capture => grading::draw_capture(ui, &cc, st),
            Screen::Overview => grading::draw_overview(ui, &cc, st),
            Screen::PointDetail => grading::draw_point(ui, &cc, st),
            Screen::Focus => focus::draw_focus(ui, &cc, st),
            Screen::Hourglass => focus::draw_hourglass(ui, &cc, st),
            Screen::Settings => misc::draw_settings(ui, &cc, st),
            Screen::StarCard => starcard::draw_starcard(ui, &cc, st),
            Screen::Warmup => warmup::draw_warmup(ui, &cc, st),
            Screen::Library => library::draw_library(ui, &cc, st),
            Screen::Echo => echo_chain::draw_echo_chain(ui, &cc, st),
            Screen::Sheet => sheet::draw_sheet(ui, &cc, st),
            Screen::Bag => bag::draw_bag(ui, &cc, st),
            Screen::Extract => extract::draw_extract(ui, &cc, st),
            Screen::Ingest => ingest::draw_ingest(ui, &cc, st),
            Screen::Review => review::draw_review(ui, &cc, st),
        }
        if st.toast.is_active() {
            widgets::toast(ui.painter(), cc.pt(195.0, 700.0), &st.toast);
        }
    });
}

/// 顶部系统状态栏（仿效果图的三段式；正式落地可换成系统栏）。
pub fn status_bar(p: &Painter, c: &Canvas) {
    text(
        p,
        c.pt(18.0, 16.0),
        Align2::LEFT_CENTER,
        "22:41",
        c.px(10.5),
        INK2,
    );
    text(
        p,
        c.pt(195.0, 16.0),
        Align2::CENTER_CENTER,
        q1_ui::copy::DESIGN_APPROVED,
        c.px(8.8),
        with_alpha(DIM, 200),
    );
    text(
        p,
        c.pt(372.0, 16.0),
        Align2::RIGHT_CENTER,
        "本地档案 · 未登录",
        c.px(10.5),
        MUTED,
    );
}

/// 专注态状态栏：只保留「屏幕常亮」。
pub fn status_bar_focus(p: &Painter, c: &Canvas) {
    text(
        p,
        c.pt(18.0, 16.0),
        Align2::LEFT_CENTER,
        "22:41",
        c.px(10.5),
        INK2,
    );
    text(
        p,
        c.pt(372.0, 16.0),
        Align2::RIGHT_CENTER,
        "屏幕常亮",
        c.px(10.5),
        MUTED,
    );
}

/// 子页面顶栏：返回 + 标题 + 可选右侧胶囊。返回 `true` 表示点了返回。
pub fn top_bar(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    title: &str,
    right: Option<&str>,
    right_gold: bool,
) -> bool {
    let back = c.rect(0.0, 30.0, 58.0, 46.0);
    let resp = ui.interact(
        back,
        ui.scope_id().with(("topbar-back", title)),
        Sense::click(),
    );
    let col = if resp.hovered() { INK } else { INK2 };
    text(
        p,
        c.pt(22.0, 53.0),
        Align2::CENTER_CENTER,
        "‹",
        c.px(25.0),
        col,
    );
    text(
        p,
        c.pt(40.0, 53.0),
        Align2::LEFT_CENTER,
        title,
        c.px(16.0),
        INK,
    );
    if let Some(r) = right {
        let w = widgets::estimate_text_width(r, 10.0) + 18.0;
        let rect = c.rect(376.0 - w, 43.0, w, 20.0);
        if right_gold {
            widgets::pill(
                p,
                rect,
                r,
                GOLD,
                with_alpha(GOLD, 22),
                Some(with_alpha(GOLD, 110)),
                c.px(10.0),
            );
        } else {
            widgets::pill(
                p,
                rect,
                r,
                SKY,
                SKY_SOFT,
                Some(with_alpha(SKY, 90)),
                c.px(10.0),
            );
        }
    }
    resp.clicked()
}

/// 底部导航（知识星图 / 万卷库 / 拍 / 回响 / 我的行囊）。
pub fn tabbar(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let bar = c.rect(0.0, 772.0, 390.0, 72.0);
    p.rect_filled(bar, 0.0, Color32::from_rgb(7, 14, 34));
    p.line_segment([bar.left_top(), bar.right_top()], Stroke::new(1.0, LINE));

    let items: [(&str, Screen, i32); 4] = [
        ("知识星图", Screen::Home, 0),
        ("万卷库", Screen::Library, 1),
        ("回响", Screen::Echo, 3),
        ("我的行囊", Screen::Bag, 4),
    ];
    for (label, target, idx) in items {
        let cx = 39.0 + idx as f32 * 78.0;
        let rect = c.rect(cx - 39.0, 772.0, 78.0, 72.0);
        let resp = ui.interact(rect, ui.scope_id().with(("tab", label)), Sense::click());
        let active = st.screen == target;
        let color = if active {
            GOLD
        } else if resp.hovered() {
            INK
        } else {
            MUTED
        };
        let center = c.pt(cx, 794.0);
        match idx {
            0 => widgets::star_icon(p, center, c.px(8.0), color),
            1 => icon_book(p, center, c.px(9.0), color),
            3 => icon_echo(p, center, c.px(9.0), color),
            _ => icon_bag(p, center, c.px(9.0), color),
        }
        text(
            p,
            c.pt(cx, 818.0),
            Align2::CENTER_CENTER,
            label,
            c.px(9.5),
            color,
        );
        if resp.clicked() {
            st.goto(target);
        }
    }

    // 中央「拍」：金色渐变圆钮，上凸半个身位。
    let center = c.pt(195.0, 792.0);
    let radius = c.px(25.0);
    let hit = Rect::from_center_size(center, egui::vec2(radius * 2.4, radius * 2.4));
    let resp = ui.interact(hit, ui.scope_id().with("tab-camera"), Sense::click());
    let hover = if st.reduce_motion {
        if resp.hovered() { 1.0 } else { 0.0 }
    } else {
        ui.ctx().animate_bool_with_time(
            ui.scope_id().with("tab-camera-hover"),
            resp.hovered(),
            0.12,
        )
    };
    let fill = widgets::mix(GOLD_DEEP, GOLD, 0.35 + hover * 0.55);
    p.circle_filled(center, radius + c.px(4.0), with_alpha(GOLD, 22));
    p.circle_filled(center, radius, fill);
    p.circle_stroke(
        center,
        radius,
        Stroke::new(1.2, with_alpha(Color32::WHITE, 90)),
    );
    icon_camera(p, center, c.px(10.0), BG0);
    text(
        p,
        c.pt(195.0, 828.0),
        Align2::CENTER_CENTER,
        "拍",
        c.px(9.5),
        MUTED,
    );
    if resp.clicked() {
        st.goto(Screen::Capture);
    }
}

/// 确认弹窗：返回 `Some(true)` 确认、`Some(false)` 取消、`None` 尚未选择。
#[allow(clippy::too_many_arguments)]
pub fn confirm_dialog(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    title: &str,
    body: &str,
    ok_label: &str,
    cancel_label: &str,
    reduce: bool,
) -> Option<bool> {
    p.rect_filled(c.bounds(), 0.0, SCRIM);
    let card = c.rect(36.0, 296.0, 318.0, 212.0);
    widgets::card(p, card, 18.0, PANEL_SOLID, Some(LINE));
    text(
        p,
        c.pt(195.0, 330.0),
        Align2::CENTER_CENTER,
        title,
        c.px(17.0),
        INK,
    );
    widgets::paragraph(
        p,
        c.rect(60.0, 356.0, 270.0, 80.0),
        body,
        c.px(12.5),
        MUTED,
        c.px(20.0),
    );
    let cancel = widgets::button(
        ui,
        c.rect(58.0, 444.0, 126.0, 40.0),
        cancel_label,
        ButtonKind::Ghost,
        reduce,
        true,
    );
    let ok = widgets::button(
        ui,
        c.rect(206.0, 444.0, 126.0, 40.0),
        ok_label,
        ButtonKind::Primary,
        reduce,
        true,
    );
    if ok.clicked() {
        Some(true)
    } else if cancel.clicked() {
        Some(false)
    } else {
        None
    }
}

/// 书（万卷库）图标。
fn icon_book(p: &Painter, c: Pos2, r: f32, color: Color32) {
    let stroke = Stroke::new(1.3, color);
    let left = Rect::from_min_max(
        Pos2::new(c.x - r, c.y - r * 0.8),
        Pos2::new(c.x - 0.5, c.y + r * 0.85),
    );
    let right = Rect::from_min_max(
        Pos2::new(c.x + 0.5, c.y - r * 0.8),
        Pos2::new(c.x + r, c.y + r * 0.85),
    );
    p.rect_stroke(left, theme::cr(2.0), stroke, egui::StrokeKind::Middle);
    p.rect_stroke(right, theme::cr(2.0), stroke, egui::StrokeKind::Middle);
    p.line_segment(
        [
            Pos2::new(c.x - r * 0.55, c.y - r * 0.25),
            Pos2::new(c.x - r * 0.18, c.y - r * 0.25),
        ],
        stroke,
    );
}

/// 回响图标（环形箭头）。
fn icon_echo(p: &Painter, c: Pos2, r: f32, color: Color32) {
    let stroke = Stroke::new(1.3, color);
    let pts = widgets::arc_points(c, r * 0.9, -std::f32::consts::PI * 0.85, 0.72, 28);
    p.add(egui::Shape::line(pts, stroke));
    let tip = Pos2::new(c.x + r * 0.62, c.y - r * 0.42);
    p.line_segment([tip, Pos2::new(tip.x - r * 0.36, tip.y - r * 0.1)], stroke);
    p.line_segment([tip, Pos2::new(tip.x - r * 0.05, tip.y - r * 0.42)], stroke);
}

/// 行囊图标（圆角包 + 提手）。
fn icon_bag(p: &Painter, c: Pos2, r: f32, color: Color32) {
    let stroke = Stroke::new(1.3, color);
    let body = Rect::from_min_max(
        Pos2::new(c.x - r * 0.9, c.y - r * 0.4),
        Pos2::new(c.x + r * 0.9, c.y + r * 0.9),
    );
    p.rect_stroke(body, theme::cr(3.0), stroke, egui::StrokeKind::Middle);
    let pts = widgets::arc_points(
        Pos2::new(c.x, c.y - r * 0.4),
        r * 0.45,
        -std::f32::consts::PI,
        0.5,
        12,
    );
    p.add(egui::Shape::line(pts, stroke));
}

/// 相机图标（圆角矩形 + 镜头圆 + 取景凸起）。
pub fn icon_camera(p: &Painter, c: Pos2, r: f32, color: Color32) {
    let stroke = Stroke::new(1.5, color);
    let body = Rect::from_min_max(
        Pos2::new(c.x - r, c.y - r * 0.68),
        Pos2::new(c.x + r, c.y + r * 0.72),
    );
    p.rect_stroke(body, theme::cr(2.5), stroke, egui::StrokeKind::Middle);
    p.circle_stroke(c, r * 0.42, stroke);
    p.line_segment(
        [
            Pos2::new(c.x - r * 0.55, c.y - r * 0.68),
            Pos2::new(c.x - r * 0.32, c.y - r * 0.98),
        ],
        stroke,
    );
    p.line_segment(
        [
            Pos2::new(c.x - r * 0.32, c.y - r * 0.98),
            Pos2::new(c.x + r * 0.32, c.y - r * 0.98),
        ],
        stroke,
    );
    p.line_segment(
        [
            Pos2::new(c.x + r * 0.32, c.y - r * 0.98),
            Pos2::new(c.x + r * 0.55, c.y - r * 0.68),
        ],
        stroke,
    );
}

/// 齿轮（设置）图标。
pub fn icon_gear(p: &Painter, c: Pos2, r: f32, color: Color32) {
    let stroke = Stroke::new(1.3, color);
    p.circle_stroke(c, r * 0.55, stroke);
    p.circle_filled(c, r * 0.16, color);
    for k in 0..8 {
        let a = k as f32 * std::f32::consts::TAU / 8.0;
        let p0 = Pos2::new(c.x + r * 0.78 * a.cos(), c.y + r * 0.78 * a.sin());
        let p1 = Pos2::new(c.x + r * 1.05 * a.cos(), c.y + r * 1.05 * a.sin());
        p.line_segment([p0, p1], Stroke::new(1.8, color));
    }
}

/// 放大镜（搜索）图标。
pub fn icon_search(p: &Painter, c: Pos2, r: f32, color: Color32) {
    let stroke = Stroke::new(1.4, color);
    p.circle_stroke(Pos2::new(c.x - r * 0.15, c.y - r * 0.15), r * 0.6, stroke);
    p.line_segment(
        [
            Pos2::new(c.x + r * 0.3, c.y + r * 0.3),
            Pos2::new(c.x + r * 0.85, c.y + r * 0.85),
        ],
        stroke,
    );
}

/// 顶栏下面的细分割线。
pub fn divider(p: &Painter, c: &Canvas, y: f32) {
    p.line_segment(
        [c.pt(14.0, y), c.pt(376.0, y)],
        Stroke::new(1.0, with_alpha(LINE, 180)),
    );
}

/// 用于占位页的柔和面板。
pub fn soft_panel(p: &Painter, c: &Canvas, x: f32, y: f32, w: f32, h: f32) -> Rect {
    let r = c.rect(x, y, w, h);
    widgets::card(p, r, 15.0, with_alpha(PANEL2, 220), Some(LINE));
    r
}

/// 文本输入框：自绘底 + egui TextEdit（隐藏原生边框）。
pub fn text_field(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    rect: Rect,
    text: &mut String,
    hint: &str,
    font_size: f32,
) {
    widgets::card(
        p,
        rect,
        12.0,
        Color32::from_rgba_unmultiplied(8, 16, 40, 220),
        Some(LINE),
    );
    let inner = widgets::inset(rect, c.px(10.0), c.px(4.0));
    let edit = egui::TextEdit::singleline(text)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(font_size)))
        .text_color(INK)
        .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(font_size)))
        .margin(egui::Margin::same(0));
    ui.put(inner, edit);
}

/// 密钥/口令输入框（自绘底 + `TextEdit::password(true)` 掩码；同一套用于服务端口令与 AI Key）。
pub fn password_field(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    rect: Rect,
    value: &mut String,
    hint: &str,
) {
    widgets::card(
        p,
        rect,
        12.0,
        Color32::from_rgba_unmultiplied(8, 16, 40, 220),
        Some(LINE),
    );
    let inner = widgets::inset(rect, c.px(10.0), c.px(4.0));
    let edit = egui::TextEdit::singleline(value)
        .password(true)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(11.5)))
        .text_color(INK)
        .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(11.0)))
        .margin(egui::Margin::same(0));
    ui.put(inner, edit);
}

/// 多行输入框。
#[allow(clippy::too_many_arguments)]
pub fn text_area(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    rect: Rect,
    text: &mut String,
    hint: &str,
    font_size: f32,
) {
    widgets::card(
        p,
        rect,
        12.0,
        Color32::from_rgba_unmultiplied(8, 16, 40, 220),
        Some(LINE),
    );
    let inner = widgets::inset(rect, c.px(10.0), c.px(6.0));
    let edit = egui::TextEdit::multiline(text)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(font_size)))
        .text_color(INK)
        .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(font_size)))
        .margin(egui::Margin::same(0));
    ui.put(inner, edit);
}

// ============================================================================
// P1（M-10 / M-11 / M-12 / M-14）共用排版与文案辅助
// ============================================================================

/// 专注态背景（深色 + 顶部微光；与 M-08 外观一致，无星点、无装饰动效）。
pub fn focus_bg(p: &Painter, c: &Canvas) {
    p.rect_filled(c.bounds(), 0.0, Color32::from_rgb(5, 9, 24));
    p.rect_filled(
        c.rect(0.0, 30.0, 390.0, 120.0),
        0.0,
        Color32::from_rgba_unmultiplied(20, 40, 96, 60),
    );
}

/// 自动换行段落（左上对齐），返回逻辑高度。
#[allow(clippy::too_many_arguments)]
pub fn para(
    p: &Painter,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    s: &str,
    size: f32,
    color: Color32,
    line_h: f32,
) -> f32 {
    let h = widgets::paragraph(p, c.rect(x, y, w, 1.0), s, c.px(size), color, c.px(line_h));
    h / c.scale
}

/// 自动换行段落（以 `cx` 水平居中），返回逻辑高度。
#[allow(clippy::too_many_arguments)]
pub fn para_centered(
    p: &Painter,
    c: &Canvas,
    cx: f32,
    y: f32,
    w: f32,
    s: &str,
    size: f32,
    color: Color32,
    line_h: f32,
) -> f32 {
    let mut yy = y;
    for line in widgets::wrap_lines(p, s, c.px(size), c.px(w)) {
        text(
            p,
            c.pt(cx, yy + line_h * 0.5),
            Align2::CENTER_CENTER,
            &line,
            c.px(size),
            color,
        );
        yy += line_h;
    }
    yy - y
}

/// 纯文字动作（无边框；hover 提亮；返回是否点击）。
///
/// `align`：0 左对齐 / 1 居中 / 2 右对齐（相对 `rect`）。`enabled=false` 时置灰且不响应点击。
#[allow(clippy::too_many_arguments)]
pub fn text_action(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    rect: Rect,
    label: &str,
    size: f32,
    color: Color32,
    align: u8,
    enabled: bool,
    id_salt: (&str, usize),
) -> bool {
    let id = ui.scope_id().with(id_salt);
    let resp = ui.interact(
        rect,
        id,
        if enabled {
            Sense::click()
        } else {
            Sense::hover()
        },
    );
    let hovered = enabled && resp.hovered();
    let col = if !enabled {
        with_alpha(DIM, 150)
    } else if hovered {
        INK
    } else {
        color
    };
    let (pos, anchor) = match align {
        0 => (
            egui::pos2(rect.left() + c.px(2.0), rect.center().y),
            Align2::LEFT_CENTER,
        ),
        1 => (rect.center(), Align2::CENTER_CENTER),
        _ => (
            egui::pos2(rect.right() - c.px(2.0), rect.center().y),
            Align2::RIGHT_CENTER,
        ),
    };
    text(p, pos, anchor, label, c.px(size), col);
    enabled && resp.clicked()
}

/// 胶囊宽度估算（文本估算宽 + 左右内边距）。
pub fn pill_w(label: &str, size: f32, pad: f32) -> f32 {
    widgets::estimate_text_width(label, size) + pad
}

/// 学科中文名（未知回退原文，空为「—」）。
pub fn subject_zh(s: &str) -> &str {
    match s {
        "" => "—",
        "physics" => "物理",
        "math" => "数学",
        "chinese" => "语文",
        "english" => "英语",
        "chemistry" => "化学",
        "biology" => "生物",
        "politics" => "政治",
        "history" => "历史",
        "geography" => "地理",
        "other" => "其他",
        other => other,
    }
}

/// 难度中文名（服务端 5 项枚举；测试 / 旧口径里的 easy/hard 兼容）。
pub fn difficulty_zh(s: &str) -> &str {
    match s {
        "" => "—",
        "basic" | "easy" => "基础",
        "medium" => "中档",
        "hard" => "困难",
        "gaokao_final" => "高考压轴",
        "qiangji_reference" => "强基·清北参考",
        "extension" => "拓展",
        other => other,
    }
}

/// 考频中文名。
pub fn freq_zh(s: &str) -> &str {
    match s {
        "" => "—",
        "high" => "高",
        "medium" => "中",
        "low" => "低",
        other => other,
    }
}

/// 内容审核状态中文名（「状态不只靠颜色」：圆点 / 胶囊总带文字）。
pub fn status_zh(s: &str) -> &str {
    match s {
        "" => "—",
        "draft" => "草稿",
        "pending_review" => "待审",
        "approved" => "已通过",
        "approved_with_changes" => "修改后通过",
        "rejected" => "驳回",
        "archived" => "归档",
        other => other,
    }
}

/// 作答形式中文短名。
pub fn form_zh(s: &str) -> &str {
    match s {
        "" => "—",
        "choice" => "选择",
        "fill_blank" => "填空",
        "solution" => "解答",
        "experiment" => "实验",
        other => other,
    }
}
