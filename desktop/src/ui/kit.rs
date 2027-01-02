//! 桌面端绘制辅助（逻辑坐标 1440×900 下的卡片、标题、胶囊、输入框、流程条、答卷示意等）。

use egui::{Align2, Color32, Painter, Pos2, Rect, Response, Sense, Stroke, StrokeKind, Ui, pos2};
use q1_ui::theme::{self, BG0, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, with_alpha};

use crate::ui::Canvas;
use crate::ui::state::{stagger_alpha, stagger_dy};

/// 粗体字体：`q1-ui` 的粗体族（有系统粗体中文字体时为真粗体，否则回退常规中文字体）。
pub fn bold(size: f32) -> egui::FontId {
    theme::bold(size)
}

/// 粗体单行文字。
pub fn text_bold(
    p: &Painter,
    pos: Pos2,
    anchor: Align2,
    s: impl ToString,
    size: f32,
    color: Color32,
) -> Rect {
    p.text(pos, anchor, s, bold(size), color)
}

/// 单行文字（等宽字体），返回绘制矩形。
pub fn text_mono(
    p: &Painter,
    pos: Pos2,
    anchor: Align2,
    s: impl ToString,
    size: f32,
    color: Color32,
) -> Rect {
    widgets::text_mono(p, pos, anchor, s, size, color)
}

/// 逻辑字号下的文本宽度估算。
pub fn est_w(s: &str, size: f32) -> f32 {
    widgets::estimate_text_width(s, size)
}

/// 胶囊宽度（文字宽 + 左右内边距）。
pub fn pill_w(label: &str, size: f32) -> f32 {
    est_w(label, size) + size * 1.7
}

/// 胶囊高度。
pub fn pill_h(size: f32) -> f32 {
    (size * 2.0).round()
}

/// 在 `(x, y_center)` 画一个胶囊，返回其逻辑宽度。
#[allow(clippy::too_many_arguments)]
pub fn pill_at(
    p: &Painter,
    c: &Canvas,
    x: f32,
    y_center: f32,
    label: &str,
    fg: Color32,
    bg: Color32,
    border: Option<Color32>,
    size: f32,
) -> f32 {
    let w = pill_w(label, size);
    let h = pill_h(size);
    let rect = c.rect(x, y_center - h * 0.5, w, h);
    widgets::pill(p, rect, label, fg, bg, border, c.px(size));
    w
}

/// 面板卡片（dense 深底，工作台页面用）。
pub fn panel_dense(p: &Painter, rect: Rect, radius: f32) {
    widgets::card(p, rect, radius, with_alpha(PANEL2, 228), Some(LINE));
}

/// 小卡片（面板内嵌）。
pub fn sub_card(p: &Painter, rect: Rect, radius: f32) {
    widgets::card(p, rect, radius, with_alpha(PANEL2, 196), Some(LINE));
}

/// 输入框底色。
pub fn input_bg(p: &Painter, rect: Rect, enabled: bool) {
    widgets::card(
        p,
        rect,
        8.0,
        Color32::from_rgba_unmultiplied(8, 16, 40, 220),
        Some(if enabled { LINE } else { with_alpha(LINE, 90) }),
    );
}

/// 水平线（逻辑坐标）。
pub fn hline(p: &Painter, c: &Canvas, x0: f32, x1: f32, y: f32, color: Color32) {
    p.line_segment([c.pt(x0, y), c.pt(x1, y)], Stroke::new(1.0, color));
}

/// 垂直线（逻辑坐标）。
pub fn vline(p: &Painter, c: &Canvas, x: f32, y0: f32, y1: f32, color: Color32) {
    p.line_segment([c.pt(x, y0), c.pt(x, y1)], Stroke::new(1.0, color));
}

/// 卡片/面板小标题行：左标题（粗体 14px）+ 右侧 more（11px 天蓝）。`y` 为行中心。
pub fn section(p: &Painter, c: &Canvas, x: f32, y: f32, w: f32, title: &str, more: &str) {
    text_bold(p, c.pt(x, y), Align2::LEFT_CENTER, title, c.px(14.0), INK);
    if !more.is_empty() {
        widgets::text(
            p,
            c.pt(x + w, y),
            Align2::RIGHT_CENTER,
            more,
            c.px(11.0),
            with_alpha(SKY, 205),
        );
    }
}

/// 小标签（11px DIM）。
pub fn klabel(p: &Painter, c: &Canvas, x: f32, y: f32, s: &str) {
    widgets::text(p, c.pt(x, y), Align2::LEFT_CENTER, s, c.px(11.0), DIM);
}

/// 自动换行段落（逻辑坐标），返回逻辑高度。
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
    let h = widgets::paragraph(
        p,
        c.rect(x, y, w, 4000.0),
        s,
        c.px(size),
        color,
        c.px(line_h),
    );
    h / c.scale.max(0.01)
}

/// 预估自动换行段落的高度（逻辑像素）。
pub fn para_h(p: &Painter, c: &Canvas, s: &str, w: f32, size: f32, line_h: f32) -> f32 {
    widgets::wrap_lines(p, s, c.px(size), c.px(w)).len() as f32 * line_h
}

/// 键值行：key 固定宽 64（DIM 12.5），value 在 x+64（INK2 12.5）。`y` 为中心。
pub fn kv(p: &Painter, c: &Canvas, x: f32, y: f32, key: &str, value: &str) {
    widgets::text(p, c.pt(x, y), Align2::LEFT_CENTER, key, c.px(12.5), DIM);
    widgets::text(
        p,
        c.pt(x + 64.0, y),
        Align2::LEFT_CENTER,
        value,
        c.px(12.5),
        INK2,
    );
}

/// 自绘按钮（逻辑坐标），返回是否被点击。
#[allow(clippy::too_many_arguments)]
pub fn btn(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    label: &str,
    kind: ButtonKind,
    reduce: bool,
    enabled: bool,
) -> bool {
    widgets::button(ui, c.rect(x, y, w, h), label, kind, reduce, enabled).clicked()
}

/// 自绘筛选胶囊（逻辑坐标），返回是否被点击。
#[allow(clippy::too_many_arguments)]
pub fn chip_btn(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    label: &str,
    active: bool,
    reduce: bool,
) -> bool {
    widgets::chip(ui, c.rect(x, y, w, h), label, active, reduce).clicked()
}

/// 单行输入框（逻辑坐标）。禁用时只画只读文本，不接收输入。
#[allow(clippy::too_many_arguments)]
pub fn text_field(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    text: &mut String,
    hint: &str,
    size: f32,
    enabled: bool,
) -> Response {
    let rect = c.rect(x, y, w, h);
    let p = ui.painter().clone();
    input_bg(&p, rect, enabled);
    let inner = widgets::inset(rect, c.px(9.0), c.px(4.0));
    if !enabled {
        let shown = if text.is_empty() { hint } else { text.as_str() };
        widgets::text(
            &p,
            pos2(inner.left(), inner.center().y),
            Align2::LEFT_CENTER,
            shown,
            c.px(size),
            with_alpha(DIM, 180),
        );
        return ui.interact(
            rect,
            ui.scope_id()
                .with(("ro", (x * 4.0) as i32, (y * 4.0) as i32)),
            Sense::hover(),
        );
    }
    let edit = egui::TextEdit::singleline(text)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(size)))
        .text_color(INK)
        .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(size)))
        .margin(egui::Margin::same(0));
    ui.put(inner, edit)
}

/// 多行输入框（逻辑坐标）。
#[allow(clippy::too_many_arguments)]
pub fn text_area(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    text: &mut String,
    hint: &str,
    size: f32,
    enabled: bool,
    char_limit: usize,
) -> Response {
    let rect = c.rect(x, y, w, h);
    let p = ui.painter().clone();
    input_bg(&p, rect, enabled);
    let inner = widgets::inset(rect, c.px(10.0), c.px(6.0));
    if !enabled {
        let shown = if text.is_empty() { hint } else { text.as_str() };
        widgets::paragraph(
            &p,
            inner,
            shown,
            c.px(size),
            with_alpha(DIM, 180),
            c.px(size * 1.6),
        );
        return ui.interact(
            rect,
            ui.scope_id()
                .with(("roa", (x * 4.0) as i32, (y * 4.0) as i32)),
            Sense::hover(),
        );
    }
    let mut edit = egui::TextEdit::multiline(text)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(size)))
        .text_color(INK)
        .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(size)))
        .margin(egui::Margin::same(0));
    if char_limit > 0 {
        edit = edit.char_limit(char_limit);
    }
    ui.put(inner, edit)
}

/// 自绘开关（轨道 + 圆点，带滑动动画），返回是否被点击。
#[allow(clippy::too_many_arguments)]
pub fn toggle(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    on: bool,
    reduce: bool,
    salt: (&'static str, usize),
) -> bool {
    let rect = c.rect(x, y, w, h);
    let id = ui.scope_id().with(("q1toggle", salt.0, salt.1));
    let resp = ui.interact(rect, id, Sense::click());
    let t = if reduce {
        if on { 1.0 } else { 0.0 }
    } else {
        ui.ctx().animate_bool_with_time(id.with("on"), on, 0.15)
    };
    let p = ui.painter().clone();
    let fill = widgets::mix(Color32::from_rgb(16, 28, 60), with_alpha(SKY, 70), t);
    let border = widgets::mix(LINE, SKY, t);
    p.rect(
        rect,
        theme::cr(h * 0.5),
        fill,
        Stroke::new(1.0, border),
        StrokeKind::Inside,
    );
    let knob_r = h * 0.5 - c.px(3.0);
    let a = rect.left() + h * 0.5;
    let b = rect.right() - h * 0.5;
    let cx = a + (b - a) * t;
    let knob = pos2(cx, rect.center().y);
    p.circle_filled(knob, knob_r, widgets::mix(MUTED, INK, t));
    if t > 0.5 {
        p.circle_filled(knob, knob_r * 0.38, SKY);
    }
    resp.clicked()
}

/// 圆角进度条。
#[allow(clippy::too_many_arguments)]
pub fn bar(p: &Painter, c: &Canvas, x: f32, y: f32, w: f32, h: f32, frac: f32, color: Color32) {
    let frac = frac.clamp(0.0, 1.0);
    let rect = c.rect(x, y, w, h);
    p.rect_filled(rect, theme::cr(h * 0.5), with_alpha(SKY, 40));
    if frac > 0.002 {
        p.rect_filled(c.rect(x, y, w * frac, h), theme::cr(h * 0.5), color);
    }
}

/// 提示条类别。
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum NoteKind {
    /// 天蓝信息条。
    Info,
    /// 暖黄警示条。
    Warn,
    /// 绿色通过条。
    Ok,
    /// 浅红错误条。
    Danger,
}

/// 提示条（圆角底 + 1px 描边 + 自动换行文字）。
#[allow(clippy::too_many_arguments)]
pub fn note_line(
    p: &Painter,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    s: &str,
    kind: NoteKind,
    size: f32,
) {
    let (fg, bg, border) = match kind {
        NoteKind::Info => (SKY, with_alpha(SKY, 18), with_alpha(SKY, 80)),
        NoteKind::Warn => (WARN, with_alpha(WARN, 18), with_alpha(WARN, 110)),
        NoteKind::Ok => (OK, with_alpha(OK, 18), with_alpha(OK, 90)),
        NoteKind::Danger => (DANGER, with_alpha(DANGER, 20), with_alpha(DANGER, 110)),
    };
    let rect = c.rect(x, y, w, h);
    p.rect(
        rect,
        theme::cr(8.0),
        bg,
        Stroke::new(1.0, border),
        StrokeKind::Inside,
    );
    widgets::paragraph(
        p,
        c.rect(x + 9.0, y + 5.0, w - 18.0, h - 8.0),
        s,
        c.px(size),
        fg,
        c.px(size * 1.6),
    );
}

/// 提示条所需高度（逻辑像素）。
pub fn note_h(p: &Painter, c: &Canvas, s: &str, w: f32, size: f32) -> f32 {
    para_h(p, c, s, w - 18.0, size, size * 1.6) + 12.0
}

/// 虚线线段。
fn dashed_seg(p: &Painter, a: Pos2, b: Pos2, dash: f32, gap: f32, stroke: Stroke) {
    let len = a.distance(b);
    if len <= 0.5 {
        return;
    }
    let dir = (b - a) / len;
    let mut t = 0.0;
    while t < len {
        let t1 = (t + dash).min(len);
        p.line_segment([a + dir * t, a + dir * t1], stroke);
        t += dash + gap;
    }
}

/// 虚线矩形（屏幕坐标，dash/gap 为屏幕像素）。
pub fn dashed_rect(p: &Painter, rect: Rect, color: Color32, width: f32, dash: f32, gap: f32) {
    let s = Stroke::new(width, color);
    dashed_seg(p, rect.left_top(), rect.right_top(), dash, gap, s);
    dashed_seg(p, rect.right_top(), rect.right_bottom(), dash, gap, s);
    dashed_seg(p, rect.right_bottom(), rect.left_bottom(), dash, gap, s);
    dashed_seg(p, rect.left_bottom(), rect.left_top(), dash, gap, s);
}

/// 卡片错峰淡入包装：`index` 越小越早出现；`reduce_motion` 时直接全显。
pub fn staggered(
    ui: &mut Ui,
    c: &Canvas,
    elapsed: f32,
    reduce: bool,
    index: usize,
    f: impl FnOnce(&mut Ui, &Canvas),
) {
    let a = stagger_alpha(index, elapsed, reduce);
    if a <= 0.002 {
        return;
    }
    let dy = stagger_dy(index, elapsed, reduce);
    let cc = c.shifted_y(dy);
    ui.scope(|ui| {
        ui.multiply_opacity(a.clamp(0.0, 1.0));
        f(ui, &cc);
    });
}

/// 流程条（位置指示，不可点击）：当前站 7s 低频呼吸。
#[allow(clippy::too_many_arguments)]
pub fn flow_bar(
    p: &Painter,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    steps: &[(&str, u8)],
    time: f32,
    reduce: bool,
) {
    let n = steps.len();
    if n == 0 {
        return;
    }
    let text_w: Vec<f32> = steps.iter().map(|(s, _)| est_w(s, 12.0)).collect();
    let used: f32 = text_w.iter().map(|t| t + 26.0).sum::<f32>();
    let line_w = ((w - used) / (n - 1) as f32).max(8.0);
    let mut cx = x;
    for (i, (label, state)) in steps.iter().enumerate() {
        let (fg, dotc) = match state {
            1 => (SKY, SKY),
            2 => (GOLD, GOLD),
            _ => (DIM, DIM),
        };
        let dc = c.pt(cx + 5.0, y);
        if *state == 2 {
            let glow = if reduce {
                0.5
            } else {
                0.5 + 0.5 * widgets::breath_alpha(time, 7.0, reduce)
            };
            p.circle_filled(
                dc,
                c.px(6.5 + 2.0 * glow),
                with_alpha(GOLD, (26.0 + 34.0 * glow) as u8),
            );
            p.circle_filled(dc, c.px(4.0), GOLD);
        } else if *state == 1 {
            p.circle_filled(dc, c.px(4.0), SKY);
        } else {
            p.circle_stroke(dc, c.px(4.0), Stroke::new(c.px(1.0), with_alpha(DIM, 170)));
        }
        widgets::text(
            p,
            c.pt(cx + 16.0, y),
            Align2::LEFT_CENTER,
            *label,
            c.px(12.0),
            fg,
        );
        let _ = dotc;
        cx += 16.0 + text_w[i] + 10.0;
        if i + 1 < n {
            p.line_segment(
                [c.pt(cx, y), c.pt(cx + line_w, y)],
                Stroke::new(c.px(1.0), with_alpha(SKY, 80)),
            );
            cx += line_w;
        }
    }
}

/// 答卷照片示意（自绘几何：浅色纸 + 印刷横线 + 手写线 + 金色题号框 + 署名打码块）。
#[allow(clippy::too_many_arguments)]
pub fn paper(
    p: &Painter,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    tag: &str,
    mask: &str,
    box_top: f32,
    box_h: f32,
) {
    let rect = c.rect(x, y, w, h);
    p.rect_filled(rect, theme::cr(10.0), Color32::from_rgb(0xdf, 0xe6, 0xf5));
    let ink_soft = Color32::from_rgba_unmultiplied(27, 36, 64, 120);
    let ink_hard = Color32::from_rgba_unmultiplied(27, 36, 64, 190);
    // 印刷横线（标题/题干）
    for (t, l, ww) in [
        (0.17, 0.12, 0.42),
        (0.27, 0.12, 0.56),
        (0.37, 0.12, 0.38),
        (0.76, 0.12, 0.50),
        (0.87, 0.12, 0.34),
    ] {
        let ly = y + h * t;
        p.line_segment(
            [c.pt(x + w * l, ly), c.pt(x + w * (l + ww), ly)],
            Stroke::new(c.px(2.0), ink_soft),
        );
    }
    // 手写线
    for (t, l, ww) in [(0.50, 0.14, 0.46), (0.58, 0.14, 0.58), (0.66, 0.14, 0.36)] {
        let ly = y + h * t;
        p.line_segment(
            [c.pt(x + w * l, ly), c.pt(x + w * (l + ww), ly)],
            Stroke::new(c.px(2.0), ink_hard),
        );
    }
    // 题号框（人工框选，金色）
    let bx0 = x + w * 0.08;
    let bw = w * 0.84;
    let brect = c.rect(bx0, y + box_top, bw, box_h);
    p.rect_stroke(
        brect,
        theme::cr(4.0),
        Stroke::new(c.px(1.5), GOLD),
        StrokeKind::Inside,
    );
    // 题号标签
    let tw = est_w(tag, 10.0) + 14.0;
    let trect = c.rect(bx0, y + box_top - 20.0, tw, 17.0);
    p.rect_filled(trect, theme::cr(4.0), GOLD);
    widgets::text(
        p,
        trect.center(),
        Align2::CENTER_CENTER,
        tag,
        c.px(10.0),
        BG0,
    );
    // 姓名班级打码块（不提供显示原文）
    let mw = est_w(mask, 11.0) + 16.0;
    let mrect = c.rect(x + (w - mw) * 0.5, y + 6.0, mw, 18.0);
    p.rect_filled(
        mrect,
        theme::cr(4.0),
        Color32::from_rgba_unmultiplied(124, 196, 255, 60),
    );
    widgets::text(
        p,
        mrect.center(),
        Align2::CENTER_CENTER,
        mask,
        c.px(11.0),
        Color32::from_rgb(40, 56, 96),
    );
}

/// 圆角细边框（只描边）。
pub fn outline(p: &Painter, rect: Rect, radius: f32, color: Color32) {
    p.rect_stroke(
        rect,
        theme::cr(radius),
        Stroke::new(1.0, color),
        StrokeKind::Inside,
    );
}

/// 选中态透明度（0..1）：给当前选中行 / 卡片描边做轻微呼吸（克制）。
pub fn select_breath(time: f32, reduce: bool) -> f32 {
    if reduce {
        0.5
    } else {
        0.5 + 0.5 * widgets::breath_alpha(time, 7.0, reduce)
    }
}

#[cfg(test)]
mod ime_tests {
    use super::*;
    use egui::{Event, ImeEvent, Modifiers, PointerButton, RawInput, vec2};

    // 1280×800 窗口：Canvas::new 把 full 作为整窗，根 Ui（与 eframe `App::ui` → `DesktopUi::frame` 同一环境）。
    const TEST_W: f32 = 1280.0;
    const TEST_H: f32 = 800.0;
    const FIELD_X: f32 = 236.0;
    const FIELD_Y: f32 = 120.0;
    const FIELD_W: f32 = 360.0;
    const FIELD_H: f32 = 34.0;

    /// 跑一帧：铺 `Canvas` 并放一个 `kit::text_field`（与页面输入框同一条路径），返回帧输出与该输入框的屏幕矩形。
    fn step(
        ctx: &egui::Context,
        events: Vec<Event>,
        text: &mut String,
    ) -> (egui::FullOutput, Rect) {
        let raw = RawInput {
            screen_rect: Some(Rect::from_min_size(pos2(0.0, 0.0), vec2(TEST_W, TEST_H))),
            events,
            ..Default::default()
        };
        let mut field = Rect::NOTHING;
        let mut out = ctx.run_ui(raw, |ui| {
            let c = Canvas::new(ui.max_rect());
            field = c.rect(FIELD_X, FIELD_Y, FIELD_W, FIELD_H);
            let _ = text_field(
                ui,
                &c,
                FIELD_X,
                FIELD_Y,
                FIELD_W,
                FIELD_H,
                text,
                "输入中文",
                13.0,
                true,
            );
        });
        // 无头测试没有渲染后端：纹理增量必须显式清掉，否则 epaint 在 Drop 时 panic。
        out.textures_delta.clear();
        (out, field)
    }

    fn pointer(center: egui::Pos2, pressed: bool) -> Vec<Event> {
        vec![
            Event::PointerMoved(center),
            Event::PointerButton {
                pos: center,
                button: PointerButton::Primary,
                pressed,
                modifiers: Modifiers::NONE,
            },
        ]
    }

    /// 桌面中文输入（v0.1 反馈）的代码级验证：`kit::text_field`（全部页面输入框与顶栏搜索共用的
    /// `ui.put(inner, TextEdit)`）点击后可获得焦点、输出 `PlatformOutput.ime`（egui-winit 据此
    /// `window.set_ime_allowed(true)`），并在 `Event::Ime(ImeEvent::Commit("汉字"))` 注入时把中文写入绑定文本。
    ///
    /// 事件序列取自 egui-winit 0.38.1 文档对 Windows 11 微软拼音实测的记录：
    /// `Preedit("…") → Preedit("") → Commit("…") → Disabled`；`Enabled/Disabled` 已被 egui 忽略，这里只注入前三者。
    #[test]
    fn kit_text_field_focuses_and_accepts_ime_commit() {
        let ctx = egui::Context::default();
        let mut text = String::new();
        // 1. 布局帧：没有文本框聚焦时不得请求 IME。
        let (out, field) = step(&ctx, Vec::new(), &mut text);
        assert!(
            field.width() > 0.0 && field.height() > 0.0,
            "field={field:?}"
        );
        assert!(
            out.platform_output.ime.is_none(),
            "未聚焦时不应输出 IMEOutput"
        );
        // 2. 指针移入 + 按下；3. 抬起 → clicked → TextEdit 获得焦点。
        let center = field.center();
        let _ = step(&ctx, pointer(center, true), &mut text);
        let (out, _) = step(&ctx, pointer(center, false), &mut text);
        let focused = ctx.memory(|m| m.focused());
        assert!(focused.is_some(), "点击输入框后应获得焦点");
        assert!(
            out.platform_output.ime.is_some(),
            "聚焦的 TextEdit 必须输出 IMEOutput（否则 egui-winit 不会启用窗口 IME）"
        );
        // 4. 预编辑（拼音 "han"）：egui 把预编辑串临时写入文本并高亮。
        let _ = step(
            &ctx,
            vec![Event::Ime(ImeEvent::Preedit {
                text: "han".into(),
                active_range_chars: Some(0..3),
            })],
            &mut text,
        );
        // 5. 清空预编辑 + 提交 "汉字"：预编辑串被清掉，提交文本写入。
        let (out, _) = step(
            &ctx,
            vec![
                Event::Ime(ImeEvent::Preedit {
                    text: String::new(),
                    active_range_chars: None,
                }),
                Event::Ime(ImeEvent::Commit("汉字".into())),
            ],
            &mut text,
        );
        assert_eq!(text, "汉字", "IME Commit 文本应写入绑定的 String");
        assert!(
            out.platform_output.ime.is_some(),
            "提交后焦点仍在输入框，应继续请求 IME"
        );
    }

    /// 对照：没有焦点时 `Event::Ime(Commit)` 不得写入任何输入框（egui 只把 Ime 事件交给有焦点的 TextEdit）。
    #[test]
    fn ime_commit_without_focus_is_ignored() {
        let ctx = egui::Context::default();
        let mut text = String::new();
        let _ = step(&ctx, Vec::new(), &mut text);
        let (out, _) = step(
            &ctx,
            vec![Event::Ime(ImeEvent::Commit("汉字".into()))],
            &mut text,
        );
        assert!(text.is_empty());
        assert!(out.platform_output.ime.is_none());
    }
}
