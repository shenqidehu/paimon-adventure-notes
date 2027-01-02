//! 自绘组件库（egui Painter）：卡片、按钮、胶囊、圆点标签、进度线、得分环、计时环、
//! 沙漏、星形图标、Toast 等。全部为纯 Rust 几何绘制，不含 Web 资源。

use std::f32::consts::{PI, TAU};

use egui::{
    Align2, Color32, Painter, Pos2, Rect, Response, Sense, Shape, Stroke, StrokeKind, Ui, pos2,
    vec2,
};

use crate::motion::{Toast, breathe, ease_out_cubic, lerp};
use crate::theme::{
    self, BG0, DANGER, DIM, GOLD, GOLD_DEEP, GOLD_MID, GOLD_SOFT, INK, INK2, LINE, LINE_STRONG,
    MUTED, PANEL, PANEL2, SKY, SKY_SOFT,
};

/// 颜色线性混合（a→b，t∈[0,1]）。
pub fn mix(a: Color32, b: Color32, t: f32) -> Color32 {
    let t = t.clamp(0.0, 1.0);
    Color32::from_rgba_unmultiplied(
        lerp(a.r() as f32, b.r() as f32, t).round() as u8,
        lerp(a.g() as f32, b.g() as f32, t).round() as u8,
        lerp(a.b() as f32, b.b() as f32, t).round() as u8,
        lerp(a.a() as f32, b.a() as f32, t).round() as u8,
    )
}

/// 设置透明度（保持色相）。
pub fn with_alpha(c: Color32, alpha: u8) -> Color32 {
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha)
}

/// 单行文字（比例字体），返回绘制矩形。
pub fn text(
    p: &Painter,
    pos: Pos2,
    anchor: Align2,
    s: impl ToString,
    size: f32,
    color: Color32,
) -> Rect {
    p.text(pos, anchor, s, theme::font(size), color)
}

/// 单行文字（等宽字体）。
pub fn text_mono(
    p: &Painter,
    pos: Pos2,
    anchor: Align2,
    s: impl ToString,
    size: f32,
    color: Color32,
) -> Rect {
    p.text(pos, anchor, s, theme::mono(size), color)
}

/// 自动换行文字（按行高 `line_h` 逐行绘制，精确控制行距）。返回绘制总高度。
pub fn paragraph(p: &Painter, rect: Rect, s: &str, size: f32, color: Color32, line_h: f32) -> f32 {
    let mut y = rect.top();
    for line in wrap_lines(p, s, size, rect.width()) {
        text(
            p,
            pos2(rect.left(), y),
            Align2::LEFT_TOP,
            &line,
            size,
            color,
        );
        y += line_h;
    }
    y - rect.top()
}

/// 按宽度把字符串折成行（逐字符，支持中文；保留换行符）。
pub fn wrap_lines(p: &Painter, s: &str, size: f32, width: f32) -> Vec<String> {
    let mut out = Vec::new();
    let font = theme::font(size);
    for raw in s.split('\n') {
        if raw.is_empty() {
            out.push(String::new());
            continue;
        }
        let mut cur = String::new();
        for ch in raw.chars() {
            let mut probe = cur.clone();
            probe.push(ch);
            let w = p.layout_no_wrap(probe.clone(), font.clone(), INK).size().x;
            if w > width && !cur.is_empty() {
                out.push(std::mem::take(&mut cur));
            }
            cur.push(ch);
        }
        if !cur.is_empty() {
            out.push(cur);
        }
    }
    out
}

/// 卡片：圆角填充 + 1px 描边。
pub fn card(p: &Painter, rect: Rect, radius: f32, fill: Color32, border: Option<Color32>) {
    p.rect(
        rect,
        theme::cr(radius),
        fill,
        Stroke::new(1.0, border.unwrap_or(LINE)),
        StrokeKind::Inside,
    );
}

/// 卡片（深色面板默认）。
pub fn panel(p: &Painter, rect: Rect, radius: f32) {
    card(p, rect, radius, PANEL, Some(LINE));
}

/// 胶囊/标签（自绘，非交互）。
pub fn pill(
    p: &Painter,
    rect: Rect,
    label: &str,
    fg: Color32,
    bg: Color32,
    border: Option<Color32>,
    size: f32,
) {
    let r = rect.height() * 0.5;
    p.rect(
        rect,
        theme::cr(r),
        bg,
        Stroke::new(1.0, border.unwrap_or(with_alpha(fg, 70))),
        StrokeKind::Inside,
    );
    text(p, rect.center(), Align2::CENTER_CENTER, label, size, fg);
}

/// 小圆点 + 文字（状态不靠颜色单独传达）。
pub fn dot_label(
    p: &Painter,
    left_center: Pos2,
    dot: Color32,
    label: &str,
    size: f32,
    color: Color32,
) {
    p.circle_filled(left_center, (size * 0.28).max(2.5), dot);
    text(
        p,
        pos2(left_center.x + size * 0.62, left_center.y),
        Align2::LEFT_CENTER,
        label,
        size,
        color,
    );
}

/// 四角星形图标（星点/星卡）。
pub fn star_icon(p: &Painter, center: Pos2, r: f32, color: Color32) {
    let mut pts = Vec::with_capacity(8);
    for i in 0..8 {
        let a = -PI / 2.0 + i as f32 * PI / 4.0;
        let rad = if i % 2 == 0 { r } else { r * 0.36 };
        pts.push(pos2(center.x + a.cos() * rad, center.y + a.sin() * rad));
    }
    p.add(Shape::convex_polygon(pts, color, Stroke::NONE));
}

/// 按钮类型。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ButtonKind {
    /// 金渐变主按钮（深色文字）。
    Primary,
    /// 金描边（透明底，金字）。
    GoldOutline,
    /// 普通描边（透明底，浅色字）。
    Ghost,
    /// 面板底 + 描边。
    Soft,
    /// 危险/退出（浅红）。
    Danger,
}

/// 自绘按钮（带 hover 动画；`enabled=false` 时置灰且不响应点击）。
///
/// 返回 `Response`；调用方根据 `clicked()` 处理动作。
pub fn button(
    ui: &mut Ui,
    rect: Rect,
    label: &str,
    kind: ButtonKind,
    reduce_motion: bool,
    enabled: bool,
) -> Response {
    let id = ui.scope_id().with((
        "q1btn",
        label,
        (rect.min.x * 4.0) as i32,
        (rect.min.y * 4.0) as i32,
    ));
    let sense = if enabled {
        Sense::click()
    } else {
        Sense::hover()
    };
    let resp = ui.interact(rect, id, sense);
    let hover = enabled && resp.hovered();
    let t = if reduce_motion {
        if hover { 1.0 } else { 0.0 }
    } else {
        ui.ctx()
            .animate_bool_with_time(id.with("hover"), hover, 0.12)
    };
    let pressed = enabled && resp.is_pointer_button_down_on();
    let p = ui.painter().clone();
    let radius = (rect.height() * 0.5).min(14.0).min(rect.width() * 0.5);
    // 字号随按钮实际高度等比缩放：不设绝对下限，否则缩放画布（真机 0.4~0.8）上文字会溢出按钮。
    let size = (rect.height() * 0.36).clamp(3.0, 17.0);

    if !enabled {
        p.rect(
            rect,
            theme::cr(radius),
            Color32::from_rgba_unmultiplied(20, 32, 66, 120),
            Stroke::new(1.0, with_alpha(LINE, 60)),
            StrokeKind::Inside,
        );
        text(
            &p,
            rect.center(),
            Align2::CENTER_CENTER,
            label,
            size,
            with_alpha(DIM, 170),
        );
        return resp;
    }

    match kind {
        ButtonKind::Primary => {
            let base = mix(GOLD_MID, GOLD, t * 0.6);
            let fill = if pressed {
                mix(base, GOLD_DEEP, 0.35)
            } else {
                base
            };
            p.rect_filled(rect, theme::cr(radius), fill);
            // 顶部高光细线
            let hl = Rect::from_min_max(
                rect.left_top() + vec2(radius * 0.6, 1.0),
                rect.right_top() + vec2(-radius * 0.6, 2.0),
            );
            p.rect_filled(hl, theme::cr(1.0), with_alpha(Color32::WHITE, 60));
            text(&p, rect.center(), Align2::CENTER_CENTER, label, size, BG0);
        }
        ButtonKind::GoldOutline => {
            let border = mix(with_alpha(GOLD, 150), GOLD, t);
            let fill = with_alpha(GOLD, (t * 26.0) as u8);
            p.rect(
                rect,
                theme::cr(radius),
                fill,
                Stroke::new(1.0, border),
                StrokeKind::Inside,
            );
            text(
                &p,
                rect.center(),
                Align2::CENTER_CENTER,
                label,
                size,
                mix(GOLD, Color32::WHITE, t * 0.35),
            );
        }
        ButtonKind::Ghost => {
            let border = mix(LINE_STRONG, SKY, t * 0.7);
            let fill = with_alpha(SKY, (t * 22.0) as u8);
            p.rect(
                rect,
                theme::cr(radius),
                fill,
                Stroke::new(1.0, border),
                StrokeKind::Inside,
            );
            text(
                &p,
                rect.center(),
                Align2::CENTER_CENTER,
                label,
                size,
                mix(INK2, INK, t),
            );
        }
        ButtonKind::Soft => {
            let fill = mix(PANEL, theme::PANEL_SOLID, t * 0.7);
            let border = mix(LINE, SKY, t * 0.6);
            p.rect(
                rect,
                theme::cr(radius),
                fill,
                Stroke::new(1.0, border),
                StrokeKind::Inside,
            );
            text(
                &p,
                rect.center(),
                Align2::CENTER_CENTER,
                label,
                size,
                mix(INK2, INK, t),
            );
        }
        ButtonKind::Danger => {
            let fill = mix(with_alpha(DANGER, 14), with_alpha(DANGER, 40), t);
            let border = mix(with_alpha(DANGER, 110), DANGER, t);
            p.rect(
                rect,
                theme::cr(radius),
                fill,
                Stroke::new(1.0, border),
                StrokeKind::Inside,
            );
            text(
                &p,
                rect.center(),
                Align2::CENTER_CENTER,
                label,
                size,
                mix(DANGER, Color32::WHITE, t * 0.2),
            );
        }
    }
    resp
}

/// 可点击的筛选胶囊（选中态：天蓝描边 + 淡蓝底；hover 提亮）。
pub fn chip(ui: &mut Ui, rect: Rect, label: &str, active: bool, reduce_motion: bool) -> Response {
    let id = ui.scope_id().with((
        "q1chip",
        label,
        (rect.min.x * 4.0) as i32,
        (rect.min.y * 4.0) as i32,
    ));
    let resp = ui.interact(rect, id, Sense::click());
    let t = if reduce_motion {
        if resp.hovered() { 1.0 } else { 0.0 }
    } else {
        ui.ctx()
            .animate_bool_with_time(id.with("hover"), resp.hovered(), 0.1)
    };
    let p = ui.painter().clone();
    let r = rect.height() * 0.5;
    let (fg, bg, border) = if active {
        (SKY, with_alpha(SKY, 34), SKY)
    } else {
        (
            mix(MUTED, INK, t),
            mix(PANEL2, PANEL, t),
            mix(LINE, LINE_STRONG, t),
        )
    };
    p.rect(
        rect,
        theme::cr(r),
        bg,
        Stroke::new(1.0, border),
        StrokeKind::Inside,
    );
    text(
        &p,
        rect.center(),
        Align2::CENTER_CENTER,
        label,
        (rect.height() * 0.42).clamp(3.0, 15.0),
        fg,
    );
    resp
}

/// 进度线（圆角底轨 + 已走 + 3px 当前点）。`frac ∈ [0,1]`。
pub fn progress_line(p: &Painter, rect: Rect, frac: f32, dot_color: Option<Color32>) {
    let frac = frac.clamp(0.0, 1.0);
    let r = rect.height() * 0.5;
    p.rect_filled(rect, theme::cr(r), with_alpha(SKY, 40));
    let done = Rect::from_min_size(rect.min, vec2(rect.width() * frac, rect.height()));
    if frac > 0.0 {
        p.rect_filled(done, theme::cr(r), SKY);
    }
    if let Some(c) = dot_color {
        let cx = rect.left() + rect.width() * frac;
        let dot_r = (rect.height() * 1.5).max(3.0);
        // 金点带一层柔光
        p.circle_filled(pos2(cx, rect.center().y), dot_r * 2.2, with_alpha(c, 36));
        p.circle_filled(pos2(cx, rect.center().y), dot_r, c);
    }
}

/// 圆弧上的点列（从 `start` 弧度开始，顺时针到 `start + frac * TAU`）。
pub fn arc_points(center: Pos2, radius: f32, start: f32, frac: f32, segments: usize) -> Vec<Pos2> {
    let frac = frac.clamp(0.0, 1.0);
    let n = ((segments as f32 * frac).ceil() as usize).max(2);
    let mut pts = Vec::with_capacity(n + 1);
    for i in 0..=n {
        let a = start + TAU * frac * (i as f32 / n as f32);
        pts.push(pos2(
            center.x + radius * a.cos(),
            center.y + radius * a.sin(),
        ));
    }
    pts
}

/// 环形进度（底环 + 弧）。`start` 弧度，默认从正上方（-PI/2）。
#[allow(clippy::too_many_arguments)]
pub fn ring(
    p: &Painter,
    center: Pos2,
    radius: f32,
    width: f32,
    frac: f32,
    color: Color32,
    track: Color32,
    start: f32,
) {
    p.circle_stroke(center, radius, Stroke::new(width, track));
    let frac = frac.clamp(0.0, 1.0);
    if frac > 0.002 {
        let pts = arc_points(center, radius, start, frac, 96);
        p.add(Shape::line(pts, Stroke::new(width, color)));
        // 弧终点圆头
        let end_a = start + TAU * frac;
        let end = pos2(
            center.x + radius * end_a.cos(),
            center.y + radius * end_a.sin(),
        );
        p.circle_filled(end, width * 0.5, color);
    }
}

/// 得分环：中央大分数 + 小标签。
#[allow(clippy::too_many_arguments)]
pub fn score_ring(
    p: &Painter,
    center: Pos2,
    radius: f32,
    width: f32,
    frac: f32,
    color: Color32,
    big: &str,
    small: &str,
    big_size: f32,
) {
    ring(
        p,
        center,
        radius,
        width,
        frac,
        color,
        with_alpha(SKY, 34),
        -PI / 2.0,
    );
    text(
        p,
        pos2(center.x, center.y - big_size * 0.22),
        Align2::CENTER_CENTER,
        big,
        big_size,
        INK,
    );
    text(
        p,
        pos2(center.x, center.y + big_size * 0.72),
        Align2::CENTER_CENTER,
        small,
        big_size * 0.34,
        MUTED,
    );
}

/// 沙漏线稿 + 半透明蓝沙（上下排布；`phase` 为已流逝比例 0..1）。
///
/// `reduce_motion=false` 时沙粒下落带相位微动（低频、克制）。
pub fn hourglass(p: &Painter, rect: Rect, phase: f32, time: f32, reduce_motion: bool) {
    let phase = phase.clamp(0.0, 1.0);
    let outline = SKY;
    let sand = Color32::from_rgba_unmultiplied(124, 196, 255, 120);
    let sand_hi = Color32::from_rgba_unmultiplied(124, 196, 255, 190);
    let cx = rect.center().x;
    let top = rect.top();
    let bottom = rect.bottom();
    let half_h = rect.height() * 0.5;
    let cy = rect.center().y;
    let half_w = rect.width() * 0.42;
    let neck = rect.width() * 0.07;

    // 外框：顶边 → 右腰 → 底边 → 左腰（两段闭合轮廓）。
    let frame = vec![
        pos2(cx - half_w, top),
        pos2(cx + half_w, top),
        pos2(cx + neck, cy),
        pos2(cx + half_w, bottom),
        pos2(cx - half_w, bottom),
        pos2(cx - neck, cy),
    ];
    p.add(Shape::closed_line(frame.clone(), Stroke::new(1.6, outline)));
    // 顶/底横梁
    p.line_segment(
        [
            pos2(cx - half_w * 1.12, top - 2.0),
            pos2(cx + half_w * 1.12, top - 2.0),
        ],
        Stroke::new(2.4, outline),
    );
    p.line_segment(
        [
            pos2(cx - half_w * 1.12, bottom + 2.0),
            pos2(cx + half_w * 1.12, bottom + 2.0),
        ],
        Stroke::new(2.4, outline),
    );

    // 上腔剩余的沙（顶部向下的梯形/三角）
    let remain = 1.0 - phase;
    if remain > 0.01 {
        let level = top + half_h * remain;
        let w_at = half_w * remain;
        let pts = vec![
            pos2(cx - w_at, level),
            pos2(cx + w_at, level),
            pos2(cx + neck, cy),
            pos2(cx - neck, cy),
        ];
        p.add(Shape::convex_polygon(pts, sand, Stroke::NONE));
        // 沙面高光线
        p.line_segment(
            [pos2(cx - w_at, level), pos2(cx + w_at, level)],
            Stroke::new(1.2, sand_hi),
        );
    }
    // 下腔堆积的沙（底部向上的三角堆）
    if phase > 0.01 {
        let height = half_h * phase;
        let base_y = bottom;
        let tip_y = bottom - height;
        let base_w = half_w;
        let pts = vec![
            pos2(cx - base_w, base_y),
            pos2(cx + base_w, base_y),
            pos2(cx + neck, tip_y + height * 0.15),
            pos2(cx - neck, tip_y + height * 0.15),
        ];
        p.add(Shape::convex_polygon(pts, sand, Stroke::NONE));
        // 堆顶的小三角
        let pts2 = vec![
            pos2(cx - neck, tip_y + height * 0.15),
            pos2(cx + neck, tip_y + height * 0.15),
            pos2(cx, tip_y),
        ];
        p.add(Shape::convex_polygon(pts2, sand_hi, Stroke::NONE));
    }
    // 落沙细线（随相位轻微流动）
    let flow = if reduce_motion {
        0.0
    } else {
        (time * 3.0).sin() * 0.5 + 0.5
    };
    let line_a = (70.0 + 90.0 * flow) as u8;
    p.line_segment(
        [pos2(cx, cy), pos2(cx, cy + half_h * 0.45)],
        Stroke::new(1.2, Color32::from_rgba_unmultiplied(124, 196, 255, line_a)),
    );
}

/// 旋转加载弧（上传中 / 思考中 / 识别中）。
pub fn spinner(p: &Painter, center: Pos2, radius: f32, width: f32, time: f32, color: Color32) {
    let start = time * 3.2;
    let pts = arc_points(center, radius, start, 0.28, 24);
    p.add(Shape::line(pts, Stroke::new(width, color)));
}

/// 左下角 Toast（淡入淡出 + 轻微上浮）。
pub fn toast(p: &Painter, anchor: Pos2, toast: &Toast) {
    if !toast.is_active() {
        return;
    }
    let a = toast.alpha();
    let size = 13.0;
    let w = (toast.text().chars().count() as f32 * size * 0.95 + 36.0).clamp(120.0, 360.0);
    let h = 34.0;
    let rise = (1.0 - a) * 8.0;
    let rect = Rect::from_center_size(pos2(anchor.x, anchor.y - rise), vec2(w, h));
    p.rect_filled(
        rect,
        theme::cr(h * 0.5),
        with_alpha(Color32::from_rgb(18, 32, 70), (a * 235.0) as u8),
    );
    p.rect_stroke(
        rect,
        theme::cr(h * 0.5),
        Stroke::new(1.0, with_alpha(SKY, (a * 120.0) as u8)),
        StrokeKind::Inside,
    );
    text(
        p,
        rect.center(),
        Align2::CENTER_CENTER,
        toast.text(),
        size,
        with_alpha(INK, (a * 255.0) as u8),
    );
}

/// 细分割线。
pub fn hairline(p: &Painter, rect: Rect, color: Color32) {
    p.line_segment(
        [rect.left_center(), rect.right_center()],
        Stroke::new(1.0, color),
    );
}

/// 垂直进度条/竖线。
pub fn vline(p: &Painter, top: Pos2, bottom: Pos2, width: f32, color: Color32) {
    p.line_segment([top, bottom], Stroke::new(width, color));
}

/// 打字机效果：返回按进度截断的字符串（按字符数）。
pub fn typewriter(s: &str, progress: f32) -> String {
    let n = s.chars().count();
    let k = (n as f32 * progress.clamp(0.0, 1.0)).ceil() as usize;
    s.chars().take(k).collect()
}

/// 逐字淡入的段落（按时间 + 序号错峰；`reduce_motion` 时全显）。返回总高度。
#[allow(clippy::too_many_arguments)]
pub fn paragraph_staggered(
    p: &Painter,
    rect: Rect,
    s: &str,
    size: f32,
    color: Color32,
    line_h: f32,
    elapsed: f32,
    reduce_motion: bool,
) -> f32 {
    let mut y = rect.top();
    for (i, line) in wrap_lines(p, s, size, rect.width()).into_iter().enumerate() {
        let a = if reduce_motion {
            1.0
        } else {
            ease_out_cubic(((elapsed - i as f32 * 0.06) / 0.35).clamp(0.0, 1.0))
        };
        let dy = (1.0 - a) * 6.0;
        text(
            p,
            pos2(rect.left(), y + dy),
            Align2::LEFT_TOP,
            &line,
            size,
            with_alpha(color, (a * color.a() as f32) as u8),
        );
        y += line_h;
    }
    y - rect.top()
}

/// 呼吸亮度（0..1 的额外提亮量）。
pub fn breath_alpha(t: f32, period: f32, reduce_motion: bool) -> f32 {
    if reduce_motion {
        0.0
    } else {
        breathe(t, period)
    }
}

/// 水平居中胶囊宽度估算（中文按 1em、ASCII 按 0.55em）。
pub fn estimate_text_width(s: &str, size: f32) -> f32 {
    s.chars()
        .map(|c| if c.is_ascii() { size * 0.56 } else { size })
        .sum()
}

/// 绘制一个带圆点的徽标胶囊（如「● 可收成徽标」）。
pub fn badge(p: &Painter, rect: Rect, label: &str, fg: Color32, bg: Color32) {
    let r = rect.height() * 0.5;
    p.rect(
        rect,
        theme::cr(r),
        bg,
        Stroke::new(1.0, with_alpha(fg, 90)),
        StrokeKind::Inside,
    );
    let size = (rect.height() * 0.42).clamp(3.0, 13.0);
    p.circle_filled(pos2(rect.left() + size * 0.9, rect.center().y), 2.5, fg);
    text(
        p,
        pos2(rect.left() + size * 1.7, rect.center().y),
        Align2::LEFT_CENTER,
        label,
        size,
        fg,
    );
}

/// 金色预算提示：主按钮悬停亮度（供页面复用，避免魔法数）。
pub fn hover_gold(t: f32) -> Color32 {
    mix(GOLD_DEEP, GOLD, t)
}

/// 计算一个矩形在父矩形内居中放置后的结果。
pub fn center_rect(parent: Rect, size: egui::Vec2) -> Rect {
    Rect::from_center_size(parent.center(), size)
}

/// 简单水平/垂直分割。
pub fn inset(rect: Rect, dx: f32, dy: f32) -> Rect {
    Rect::from_min_max(
        pos2(rect.left() + dx, rect.top() + dy),
        pos2(rect.right() - dx, rect.bottom() - dy),
    )
}

/// 只保留给测试/外部使用的常量引用，避免未使用导入警告。
pub const _TOKEN_REFS: (Color32, Color32, Color32, Color32) = (GOLD_SOFT, PANEL2, SKY_SOFT, DIM);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mix_and_alpha() {
        let a = Color32::from_rgb(0, 0, 0);
        let b = Color32::from_rgb(100, 200, 40);
        assert_eq!(mix(a, b, 0.0), a);
        assert_eq!(mix(a, b, 1.0), b);
        assert_eq!(mix(a, b, 0.5), Color32::from_rgb(50, 100, 20));
        assert_eq!(with_alpha(b, 7).a(), 7);
    }

    #[test]
    fn arc_points_endpoints() {
        let c = pos2(0.0, 0.0);
        let pts = arc_points(c, 10.0, 0.0, 0.25, 48);
        assert!(pts.len() >= 3);
        let first = pts[0];
        let last = *pts.last().unwrap();
        assert!((first.x - 10.0).abs() < 1e-3 && first.y.abs() < 1e-3);
        assert!(last.x.abs() < 1e-2 && (last.y - 10.0).abs() < 1e-2);
        // frac=0 也至少有 2 个点（不 panic）
        assert!(arc_points(c, 10.0, 0.0, 0.0, 48).len() >= 2);
    }

    #[test]
    fn estimate_width_scales_with_chars() {
        assert!(estimate_text_width("动量守恒", 14.0) > estimate_text_width("ab", 14.0));
        assert_eq!(estimate_text_width("", 14.0), 0.0);
    }

    #[test]
    fn typewriter_reveals_prefix() {
        assert_eq!(typewriter("动量守恒", 0.0), "");
        assert_eq!(typewriter("动量守恒", 1.0), "动量守恒");
        assert_eq!(typewriter("动量守恒", 0.5).chars().count(), 2);
    }

    #[test]
    fn breath_alpha_disabled_when_reduced() {
        assert_eq!(breath_alpha(1.23, 7.0, true), 0.0);
        assert!(breath_alpha(1.75, 7.0, false) > 0.0);
    }
}
