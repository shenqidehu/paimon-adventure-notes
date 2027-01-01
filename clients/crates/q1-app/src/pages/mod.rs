//! 手机端页面：M-01～M-09 + 设置 + P1 占位页；公共状态栏、顶栏、底部导航、确认弹窗。

pub mod focus;
pub mod grading;
pub mod home;
pub mod misc;
pub mod notes;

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
            Screen::Paimon => notes::draw_paimon(ui, &cc, st),
            Screen::Capture => grading::draw_capture(ui, &cc, st),
            Screen::Overview => grading::draw_overview(ui, &cc, st),
            Screen::PointDetail => grading::draw_point(ui, &cc, st),
            Screen::Focus => focus::draw_focus(ui, &cc, st),
            Screen::Hourglass => focus::draw_hourglass(ui, &cc, st),
            Screen::Settings => misc::draw_settings(ui, &cc, st),
            Screen::Library => misc::draw_placeholder(
                ui,
                &cc,
                st,
                "万卷库",
                "题型卡 · 典型题 · 新题型",
                "P1 页面 · 待出图审批后实现",
            ),
            Screen::Echo => misc::draw_placeholder(
                ui,
                &cc,
                st,
                "回响",
                "个人题库 · 四阶重做 · 错因复盘",
                "P1 页面 · 待出图审批后实现",
            ),
            Screen::Bag => misc::draw_placeholder(
                ui,
                &cc,
                st,
                "我的行囊",
                "成就 · 连续专注 · 收集星卡",
                "P1 页面 · 待出图审批后实现",
            ),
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
