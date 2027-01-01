//! M-05 拍照批改 · 取景与提交 / M-06 批改结果总览 / M-07 逐采分点批阅。

use egui::{Align2, Color32, Painter, Sense, Stroke, StrokeKind, Ui};

use crate::canvas::Canvas;
use crate::demo;
use crate::pages;
use crate::state::{AppState, CapturePhase, Screen};
use q1_ui::copy;
use q1_ui::motion::breathe;
use q1_ui::theme::{
    self, BG2, DANGER, DANGER_SOFT, DIM, GOLD, GOLD_DEEP, GOLD_SOFT, INK, INK2, LINE, LINE_STRONG,
    MUTED, OK, PANEL, PANEL_SOLID, PANEL2, SKY, SKY_SOFT, VIOLET, VIOLET_SOFT, WARN, WARN_SOFT,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

// ============================================================================
// M-05 拍照批改 · 取景与提交
// ============================================================================

/// 绘制 M-05。
pub fn draw_capture(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(ui, c, &p, "拍答卷", Some("草稿"), false) {
        st.back();
        return;
    }

    // 四步流程条：草稿 → 拍答卷 → 切题 → 逐点批阅 → 批阅笺
    draw_steps(ui, c, &p, st);

    // 取景区
    let frame = c.rect(14.0, 126.0, 362.0, 404.0);
    widgets::card(
        &p,
        frame,
        18.0,
        Color32::from_rgb(8, 15, 36),
        Some(LINE_STRONG),
    );
    // 四角标
    let corner = with_alpha(SKY, 200);
    let (l, t, r, b) = (frame.left(), frame.top(), frame.right(), frame.bottom());
    let arm = c.px(22.0);
    for (cx, cy, sx, sy) in [
        (l + c.px(12.0), t + c.px(12.0), 1.0, 1.0),
        (r - c.px(12.0), t + c.px(12.0), -1.0, 1.0),
        (l + c.px(12.0), b - c.px(12.0), 1.0, -1.0),
        (r - c.px(12.0), b - c.px(12.0), -1.0, -1.0),
    ] {
        p.line_segment(
            [egui::pos2(cx, cy), egui::pos2(cx + arm * sx, cy)],
            Stroke::new(2.0, corner),
        );
        p.line_segment(
            [egui::pos2(cx, cy), egui::pos2(cx, cy + arm * sy)],
            Stroke::new(2.0, corner),
        );
    }

    // 纸页示意（答卷）
    let paper = c.rect(84.0, 154.0, 222.0, 320.0);
    widgets::card(&p, paper, 8.0, Color32::from_rgb(13, 24, 54), Some(LINE));
    // 纸页上的手写示意线条
    for i in 0..8 {
        let y = 190.0 + i as f32 * 30.0;
        let w = if i % 3 == 2 { 150.0 } else { 180.0 };
        p.line_segment(
            [c.pt(102.0, y), c.pt(102.0 + w, y)],
            Stroke::new(1.2, with_alpha(MUTED, 70)),
        );
    }
    // 手写笔迹示意（天蓝）
    p.line_segment(
        [c.pt(112.0, 250.0), c.pt(190.0, 244.0)],
        Stroke::new(1.6, with_alpha(SKY, 120)),
    );
    p.line_segment(
        [c.pt(112.0, 286.0), c.pt(230.0, 280.0)],
        Stroke::new(1.6, with_alpha(SKY, 100)),
    );
    // 署名打码块
    let redact = c.rect(236.0, 168.0, 58.0, 18.0);
    p.rect(
        redact,
        theme::cr(4.0),
        Color32::from_rgb(28, 42, 78),
        Stroke::new(1.0, with_alpha(DANGER, 80)),
        StrokeKind::Inside,
    );
    text(
        &p,
        redact.center(),
        Align2::CENTER_CENTER,
        "已打码",
        c.px(8.5),
        with_alpha(DANGER, 200),
    );
    text(
        &p,
        c.pt(84.0, 150.0),
        Align2::LEFT_BOTTOM,
        "署名 · 录入时已切掉",
        c.px(8.8),
        DIM,
    );

    // 取景提示
    text(
        &p,
        c.pt(195.0, 494.0),
        Align2::CENTER_CENTER,
        "对齐答题页，四角入框",
        c.px(11.5),
        INK2,
    );

    // 阶段覆盖
    match st.capture_phase {
        CapturePhase::Framing => {}
        CapturePhase::Uploading => {
            p.rect_filled(
                frame,
                theme::cr(18.0),
                with_alpha(Color32::from_rgb(4, 8, 22), 170),
            );
            let t = st.time;
            widgets::spinner(&p, c.pt(195.0, 300.0), c.px(20.0), c.px(3.0), t, SKY);
            text(
                &p,
                c.pt(195.0, 348.0),
                Align2::CENTER_CENTER,
                format!("上传中 {}%", (st.capture_progress.value() * 100.0) as u32),
                c.px(14.0),
                INK,
            );
            widgets::progress_line(
                &p,
                c.rect(84.0, 372.0, 222.0, 4.0),
                st.capture_progress.value(),
                None,
            );
            text(
                &p,
                c.pt(195.0, 400.0),
                Align2::CENTER_CENTER,
                "正在上传第 2 页 · 保持屏幕常亮",
                c.px(10.0),
                MUTED,
            );
        }
        CapturePhase::Recognizing => {
            p.rect_filled(
                frame,
                theme::cr(18.0),
                with_alpha(Color32::from_rgb(4, 8, 22), 170),
            );
            widgets::spinner(&p, c.pt(195.0, 300.0), c.px(20.0), c.px(3.0), st.time, SKY);
            text(
                &p,
                c.pt(195.0, 348.0),
                Align2::CENTER_CENTER,
                "识别中…",
                c.px(14.0),
                INK,
            );
            text(
                &p,
                c.pt(195.0, 374.0),
                Align2::CENTER_CENTER,
                "占位识别器 · 文本需人工校对",
                c.px(10.0),
                MUTED,
            );
        }
        CapturePhase::Failed => {
            p.rect_filled(
                frame,
                theme::cr(18.0),
                with_alpha(Color32::from_rgb(4, 8, 22), 190),
            );
            let bar = c.rect(34.0, 250.0, 322.0, 62.0);
            p.rect(
                bar,
                theme::cr(12.0),
                DANGER_SOFT,
                Stroke::new(1.0, with_alpha(DANGER, 110)),
                StrokeKind::Inside,
            );
            widgets::dot_label(
                &p,
                c.pt(48.0, 268.0),
                DANGER,
                "识别失败",
                c.px(12.0),
                DANGER,
            );
            text(
                &p,
                c.pt(48.0, 292.0),
                Align2::LEFT_CENTER,
                "图片模糊或不是答卷，请重拍后重试。",
                c.px(10.5),
                MUTED,
            );
            let retry = widgets::button(
                ui,
                c.rect(120.0, 340.0, 150.0, 40.0),
                "重试识别",
                ButtonKind::Primary,
                st.reduce_motion,
                true,
            );
            if retry.clicked() {
                st.start_capture();
            }
        }
    }

    // 页码缩略条
    let pages_info = [
        ("第 1 页 · 已拍", OK),
        ("第 2 页 · 当前取景", SKY),
        ("第 3 页 · 待拍", DIM),
    ];
    for (i, (label, color)) in pages_info.iter().enumerate() {
        let x = 14.0 + i as f32 * 124.0;
        let rect = c.rect(x, 544.0, 114.0, 46.0);
        let active = i + 1 == st.capture_page;
        widgets::card(
            &p,
            rect,
            10.0,
            if active {
                with_alpha(SKY, 26)
            } else {
                with_alpha(PANEL2, 220)
            },
            Some(if active { SKY } else { LINE }),
        );
        p.circle_filled(c.pt(x + 14.0, 567.0), c.px(2.6), *color);
        text(
            &p,
            c.pt(x + 24.0, 567.0),
            Align2::LEFT_CENTER,
            *label,
            c.px(9.8),
            if active { INK } else { MUTED },
        );
        let r = ui.interact(
            rect,
            ui.scope_id().with(("capture-page", i)),
            Sense::click(),
        );
        if r.clicked() {
            st.capture_page = i + 1;
            st.toast.show(format!("已切到第 {} 页（演示）", i + 1));
        }
    }

    // 识别器提示（两行）
    text(
        &p,
        c.pt(18.0, 612.0),
        Align2::LEFT_CENTER,
        copy::MOCK_RECOGNIZER_LINE1,
        c.px(10.5),
        MUTED,
    );
    widgets::paragraph(
        &p,
        c.rect(18.0, 624.0, 354.0, 30.0),
        copy::MOCK_RECOGNIZER_LINE2,
        c.px(9.2),
        DIM,
        c.px(14.5),
    );
    text(
        &p,
        c.pt(18.0, 656.0),
        Align2::LEFT_CENTER,
        "可提交：jpeg · png · webp · pdf　单页 ≤ 20 MiB；超限在选文件时拦下",
        c.px(9.0),
        DIM,
    );

    // 主按钮：拍这张
    let shoot_label = match st.capture_phase {
        CapturePhase::Framing => "拍这张",
        CapturePhase::Uploading => "上传中…",
        CapturePhase::Recognizing => "识别中…",
        CapturePhase::Failed => "重拍这张",
    };
    let shoot_enabled = matches!(
        st.capture_phase,
        CapturePhase::Framing | CapturePhase::Failed
    );
    let shoot = widgets::button(
        ui,
        c.rect(14.0, 678.0, 362.0, 48.0),
        shoot_label,
        ButtonKind::Primary,
        st.reduce_motion,
        shoot_enabled,
    );
    if shoot.clicked() {
        st.start_capture();
    }
    let again = widgets::button(
        ui,
        c.rect(14.0, 738.0, 174.0, 38.0),
        "重拍",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let album = widgets::button(
        ui,
        c.rect(202.0, 738.0, 174.0, 38.0),
        "从相册选",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if again.clicked() {
        st.capture_phase = CapturePhase::Framing;
        st.capture_progress.snap(0.0);
        st.toast.show("已重拍第 2 页");
    }
    if album.clicked() {
        st.toast.show("已从相册选择（演示）");
    }
}

/// 四步流程条（当前工位 7s 呼吸）。
fn draw_steps(ui: &mut Ui, c: &Canvas, p: &Painter, st: &AppState) {
    let steps = ["草稿", "拍答卷", "切题", "逐点批阅", "批阅笺"];
    let current = 1usize;
    let br = if st.reduce_motion {
        0.0
    } else {
        breathe(st.time, 7.0)
    };
    let y = 92.0;
    for (i, label) in steps.iter().enumerate() {
        let cx = 38.0 + i as f32 * 78.0;
        let color = if i == current {
            widgets::mix(SKY, Color32::WHITE, br * 0.35)
        } else if i < current {
            OK
        } else {
            DIM
        };
        if i < steps.len() - 1 {
            let line_col = if i < current {
                with_alpha(OK, 110)
            } else {
                LINE
            };
            p.line_segment(
                [c.pt(cx + 26.0, y), c.pt(cx + 52.0, y)],
                Stroke::new(1.0, line_col),
            );
        }
        if i == current {
            p.circle_filled(
                c.pt(cx - 18.0, y),
                c.px(6.0 + br * 1.5),
                with_alpha(SKY, 40),
            );
            p.circle_filled(c.pt(cx - 18.0, y), c.px(4.0), color);
        } else {
            p.circle_filled(c.pt(cx - 18.0, y), c.px(3.0), color);
        }
        text(
            p,
            c.pt(cx - 8.0, y),
            Align2::LEFT_CENTER,
            *label,
            c.px(9.8),
            if i == current { INK } else { MUTED },
        );
        let _ = ui;
    }
}

// ============================================================================
// M-06 批改结果总览
// ============================================================================

/// 绘制 M-06。
pub fn draw_overview(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(
        ui,
        c,
        &p,
        "批阅笺 · 第 2 题",
        Some("自编示例 · Q-0107"),
        false,
    ) {
        st.back();
        return;
    }

    text(
        &p,
        c.pt(18.0, 94.0),
        Align2::LEFT_CENTER,
        "碰撞与动量守恒",
        c.px(17.0),
        INK,
    );
    let sub = if st.has_rubric {
        "评分细则 v2 · 推导 · 自编示例"
    } else {
        "无评分细则 · 仅参考解析"
    };
    text(
        &p,
        c.pt(18.0, 116.0),
        Align2::LEFT_CENTER,
        sub,
        c.px(10.0),
        MUTED,
    );

    if st.has_rubric {
        draw_overview_scored(ui, c, &p, st);
    } else {
        draw_overview_no_rubric(ui, c, &p, st);
    }
}

/// 有评分细则：给分视图。
fn draw_overview_scored(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let earned = st.earned_score();
    let pending = st.pending_score();
    let full = st.full_score();
    let frac = if full > 0 {
        earned as f32 / full as f32
    } else {
        0.0
    };
    let anim_frac = frac * st.ring_anim.value();
    let center = c.pt(92.0, 200.0);
    widgets::score_ring(
        p,
        center,
        c.px(44.0),
        c.px(5.5),
        anim_frac,
        SKY,
        &format!("{earned}/{full}"),
        "得分",
        c.px(22.0),
    );
    text(
        p,
        c.pt(158.0, 170.0),
        Align2::LEFT_CENTER,
        format!(
            "已得 {earned} 分 · 存疑 {pending} 分待定（最高 {} 分）",
            earned + pending
        ),
        c.px(11.5),
        INK,
    );
    text(
        p,
        c.pt(158.0, 194.0),
        Align2::LEFT_CENTER,
        format!(
            "命中 {}　漏点 {}　存疑 {}",
            st.hit_count(),
            st.miss_count(),
            st.pending_count()
        ),
        c.px(10.5),
        MUTED,
    );
    // 状态点标签（圆点 + 文字）
    let mut dx = 158.0;
    for (label, color) in [("命中", OK), ("漏点", DANGER), ("存疑", WARN)] {
        widgets::dot_label(p, c.pt(dx, 218.0), color, label, c.px(10.0), MUTED);
        dx += widgets::estimate_text_width(label, 10.0) + 22.0;
    }

    // 错因归类
    text(
        p,
        c.pt(18.0, 262.0),
        Align2::LEFT_CENTER,
        "错因归类",
        c.px(10.0),
        MUTED,
    );
    let mut tx = 76.0;
    for (i, tag) in demo::ERROR_TAGS.iter().enumerate() {
        let w = widgets::estimate_text_width(tag, 9.5) + 18.0;
        let rect = c.rect(tx, 250.0, w, 24.0);
        let resp = ui.interact(rect, ui.scope_id().with(("ov-tag", i)), Sense::click());
        let active = i == 0 || i == 1;
        let (fg, bg, bd) = if active {
            (SKY, with_alpha(SKY, 30), Some(with_alpha(SKY, 100)))
        } else {
            (MUTED, PANEL2, Some(LINE))
        };
        widgets::pill(p, rect, tag, fg, bg, bd, c.px(9.5));
        if resp.clicked() {
            st.toast.show(format!("错因：{tag}（演示）"));
        }
        tx += w + 5.0;
    }

    // 逐采分点
    text(
        p,
        c.pt(18.0, 292.0),
        Align2::LEFT_CENTER,
        "逐采分点",
        c.px(11.0),
        INK,
    );
    text(
        p,
        c.pt(372.0, 292.0),
        Align2::RIGHT_CENTER,
        "点一项看解析 · 存疑项点「我来定」",
        c.px(9.0),
        DIM,
    );
    for (i, g) in demo::GRADING_POINTS.iter().enumerate() {
        let y = 304.0 + i as f32 * 52.0;
        let row = c.rect(14.0, y, 362.0, 48.0);
        let resp = ui.interact(row, ui.scope_id().with(("ov-row", i)), Sense::click());
        let (border, fill) = if resp.hovered() {
            (with_alpha(SKY, 120), with_alpha(PANEL, 250))
        } else {
            (LINE, with_alpha(PANEL, 215))
        };
        widgets::card(p, row, 12.0, fill, Some(border));
        let score = st.point_scores[i];
        let (status_label, status_color) = match (g.kind, score) {
            (2, None) => ("我来定", WARN),
            (2, Some(v)) => {
                if v == g.max {
                    ("已定 · 满分", OK)
                } else if v == 0 {
                    ("已定 · 0 分", DANGER)
                } else {
                    ("已定 · 部分", SKY)
                }
            }
            (0, _) => ("命中", OK),
            _ => ("漏点", DANGER),
        };
        text(
            p,
            c.pt(26.0, y + 16.0),
            Align2::LEFT_CENTER,
            g.name,
            c.px(12.5),
            INK,
        );
        text(
            p,
            c.pt(26.0, y + 34.0),
            Align2::LEFT_CENTER,
            g.summary,
            c.px(9.8),
            MUTED,
        );
        // 右侧状态 + 得分
        let score_text = match score {
            Some(v) => format!("{v}/{}", g.max),
            None => "存疑 · 2 分待定".to_owned(),
        };
        text(
            p,
            c.pt(364.0, y + 16.0),
            Align2::RIGHT_CENTER,
            score_text,
            c.px(11.0),
            if score.is_none() { WARN } else { INK2 },
        );
        text(
            p,
            c.pt(364.0, y + 34.0),
            Align2::RIGHT_CENTER,
            status_label,
            c.px(9.8),
            status_color,
        );
        // 状态点（不靠颜色单独传达：文字已在）
        p.circle_filled(c.pt(264.0, y + 34.0), c.px(2.4), status_color);
        if resp.clicked() {
            st.point_index = i;
            st.point_anim.snap(0.0);
            st.point_anim.set_target(1.0);
            st.goto(Screen::PointDetail);
        }
    }

    // 建议写法
    let sug = c.rect(14.0, 572.0, 362.0, 92.0);
    widgets::card(p, sug, 14.0, with_alpha(PANEL, 220), Some(LINE));
    text(
        p,
        c.pt(26.0, 588.0),
        Align2::LEFT_CENTER,
        "建议写法",
        c.px(11.0),
        SKY,
    );
    text(
        p,
        c.pt(92.0, 588.0),
        Align2::LEFT_CENTER,
        "依据错因与采分点 · 自编示例",
        c.px(9.2),
        DIM,
    );
    widgets::paragraph(
        p,
        c.rect(26.0, 600.0, 338.0, 56.0),
        demo::SUGGESTED_ANSWER,
        c.px(10.5),
        INK2,
        c.px(17.0),
    );

    // 底部动作
    let go_point = widgets::button(
        ui,
        c.rect(14.0, 690.0, 132.0, 44.0),
        "逐点看",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    let ask = widgets::button(
        ui,
        c.rect(152.0, 690.0, 106.0, 44.0),
        "问派蒙",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let echo_label = if st.echo_saved {
        "已在回响"
    } else {
        "存入回响"
    };
    let echo = widgets::button(
        ui,
        c.rect(264.0, 690.0, 112.0, 44.0),
        echo_label,
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if go_point.clicked() {
        // 跳到第一个存疑项（演示为第 4 点）
        let target = st
            .point_scores
            .iter()
            .position(|s| s.is_none())
            .unwrap_or(0);
        st.point_index = target;
        st.goto(Screen::PointDetail);
    }
    if ask.clicked() {
        st.goto(Screen::Paimon);
    }
    if echo.clicked() {
        if st.echo_saved {
            st.toast.show("已在回响 · 四阶重做");
        } else {
            st.echo_saved = true;
            st.toast.show("已存入回响 · 四阶重做");
        }
    }
    text(
        p,
        c.pt(195.0, 756.0),
        Align2::CENTER_CENTER,
        "有评分细则才给分；无细则整页只出「参考解析，非高考评分口径」。",
        c.px(9.2),
        DIM,
    );
}

/// 无评分细则：整页降级（不给分、不显示总分）。
fn draw_overview_no_rubric(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let bar = c.rect(14.0, 132.0, 362.0, 40.0);
    p.rect(
        bar,
        theme::cr(10.0),
        with_alpha(WARN, 22),
        Stroke::new(1.0, with_alpha(WARN, 110)),
        StrokeKind::Inside,
    );
    widgets::dot_label(
        p,
        c.pt(28.0, 152.0),
        WARN,
        copy::NO_RUBRIC,
        c.px(12.0),
        WARN,
    );
    text(
        p,
        c.pt(18.0, 190.0),
        Align2::LEFT_CENTER,
        "无评分细则 · 不给分 · 仅展示参考解析与建议写法",
        c.px(10.5),
        MUTED,
    );

    for (i, g) in demo::GRADING_POINTS.iter().enumerate() {
        let y = 212.0 + i as f32 * 62.0;
        let row = c.rect(14.0, y, 362.0, 56.0);
        widgets::card(p, row, 12.0, with_alpha(PANEL, 215), Some(LINE));
        text(
            p,
            c.pt(26.0, y + 18.0),
            Align2::LEFT_CENTER,
            format!("要点 {}", i + 1),
            c.px(10.0),
            SKY,
        );
        text(
            p,
            c.pt(80.0, y + 18.0),
            Align2::LEFT_CENTER,
            g.name,
            c.px(12.0),
            INK,
        );
        text(
            p,
            c.pt(26.0, y + 38.0),
            Align2::LEFT_CENTER,
            g.summary,
            c.px(9.8),
            MUTED,
        );
    }

    let sug = c.rect(14.0, 532.0, 362.0, 108.0);
    widgets::card(p, sug, 14.0, with_alpha(PANEL, 220), Some(LINE));
    text(
        p,
        c.pt(26.0, 548.0),
        Align2::LEFT_CENTER,
        "参考解析",
        c.px(11.0),
        SKY,
    );
    text(
        p,
        c.pt(92.0, 548.0),
        Align2::LEFT_CENTER,
        "非高考评分口径 · 自编示例",
        c.px(9.2),
        DIM,
    );
    widgets::paragraph(
        p,
        c.rect(26.0, 562.0, 338.0, 70.0),
        demo::SUGGESTED_ANSWER,
        c.px(10.5),
        INK2,
        c.px(17.0),
    );

    let echo_label = if st.echo_saved {
        "已在回响"
    } else {
        "存入回响"
    };
    let echo = widgets::button(
        ui,
        c.rect(190.0, 676.0, 186.0, 44.0),
        echo_label,
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    let ask = widgets::button(
        ui,
        c.rect(14.0, 676.0, 166.0, 44.0),
        "问派蒙",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if ask.clicked() {
        st.goto(Screen::Paimon);
    }
    if echo.clicked() {
        st.echo_saved = true;
        st.toast.show("已存入回响 · 四阶重做");
    }
    text(
        p,
        c.pt(195.0, 744.0),
        Align2::CENTER_CENTER,
        "无细则时不能逐点给分；可先「问派蒙」或等细则补齐。",
        c.px(9.2),
        DIM,
    );
}

// ============================================================================
// M-07 逐采分点批阅
// ============================================================================

/// 绘制 M-07。
pub fn draw_point(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    let idx = st.point_index.min(demo::GRADING_POINTS.len() - 1);
    let g = demo::GRADING_POINTS[idx];
    let title = format!("采分点 {} / 5", idx + 1);
    if pages::top_bar(ui, c, &p, "逐点批阅", Some(&title), false) {
        st.back();
        return;
    }

    // 当前状态 pill
    let status = st.point_scores[idx];
    let (label, color) = match status {
        None => ("存疑待定", WARN),
        Some(v) if v == g.max => ("已定分 · 满分", OK),
        Some(0) => ("已定分 · 0 分", DANGER),
        Some(_) => ("已定分 · 部分", SKY),
    };
    let w = widgets::estimate_text_width(label, 10.0) + 20.0;
    widgets::pill(
        &p,
        c.rect(18.0, 84.0, w, 22.0),
        label,
        color,
        with_alpha(color, 26),
        Some(with_alpha(color, 110)),
        c.px(10.0),
    );

    // ---- 作答局部卡 ----
    let ans = c.rect(14.0, 116.0, 362.0, 124.0);
    widgets::card(&p, ans, 14.0, with_alpha(PANEL, 220), Some(LINE));
    text(
        &p,
        c.pt(26.0, 132.0),
        Align2::LEFT_CENTER,
        "作答局部 · 示意",
        c.px(10.5),
        MUTED,
    );
    text(
        &p,
        c.pt(364.0, 132.0),
        Align2::RIGHT_CENTER,
        "框选 · 人工",
        c.px(9.2),
        SKY,
    );
    // 框选虚线框
    let sel = c.rect(28.0, 148.0, 218.0, 52.0);
    dashed_rect(&p, sel, with_alpha(SKY, 160));
    text(
        &p,
        c.pt(38.0, 166.0),
        Align2::LEFT_CENTER,
        "2×3 = (2+1)v，碰后共速",
        c.px(11.5),
        INK2,
    );
    text(
        &p,
        c.pt(38.0, 186.0),
        Align2::LEFT_CENTER,
        "（第 4 点作答片段）",
        c.px(9.0),
        DIM,
    );
    widgets::pill(
        &p,
        c.rect(286.0, 162.0, 76.0, 22.0),
        "整页 · 第 2 题",
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.0),
    );

    // ---- 采分点卡 ----
    let card = c.rect(14.0, 250.0, 362.0, 122.0);
    widgets::card(&p, card, 14.0, with_alpha(PANEL, 220), Some(LINE));
    text(
        &p,
        c.pt(26.0, 266.0),
        Align2::LEFT_CENTER,
        format!("采分点 · 第 {} 点", idx + 1),
        c.px(10.0),
        SKY,
    );
    text(
        &p,
        c.pt(26.0, 290.0),
        Align2::LEFT_CENTER,
        g.name,
        c.px(16.0),
        INK,
    );
    text(
        &p,
        c.pt(26.0, 312.0),
        Align2::LEFT_CENTER,
        format!("{} 分 · 评分细则 v2 · 推导", g.max),
        c.px(10.0),
        MUTED,
    );
    let desc = if idx == 3 {
        demo::POINT4_DESC
    } else {
        g.summary
    };
    widgets::paragraph(
        &p,
        c.rect(26.0, 328.0, 338.0, 40.0),
        desc,
        c.px(10.8),
        INK2,
        c.px(17.0),
    );

    // ---- 我的作答片段 + AI 复核 ----
    let frag = c.rect(14.0, 382.0, 362.0, 96.0);
    widgets::card(&p, frag, 14.0, with_alpha(PANEL, 215), Some(LINE));
    text(
        &p,
        c.pt(26.0, 398.0),
        Align2::LEFT_CENTER,
        "我的作答片段（识别自写）",
        c.px(10.0),
        MUTED,
    );
    text(
        &p,
        c.pt(26.0, 422.0),
        Align2::LEFT_CENTER,
        demo::POINT4_SNIPPET,
        c.px(12.5),
        INK,
    );
    widgets::pill(
        &p,
        c.rect(26.0, 442.0, 92.0, 20.0),
        "AI 生成 · 待复核",
        VIOLET,
        VIOLET_SOFT,
        Some(with_alpha(VIOLET, 110)),
        c.px(9.0),
    );
    text(
        &p,
        c.pt(126.0, 452.0),
        Align2::LEFT_CENTER,
        demo::POINT4_BASIS,
        c.px(9.2),
        DIM,
    );

    // 提示条
    let hint = c.rect(14.0, 488.0, 362.0, 36.0);
    p.rect(
        hint,
        theme::cr(8.0),
        with_alpha(VIOLET, 20),
        Stroke::new(1.0, with_alpha(VIOLET, 70)),
        StrokeKind::Inside,
    );
    text(
        &p,
        c.pt(24.0, 506.0),
        Align2::LEFT_CENTER,
        "存疑项必须人工定夺才能定稿，AI 不硬判；人工点一次即覆盖并留痕。",
        c.px(9.2),
        VIOLET,
    );

    // ---- 本点得分 · 我来定 ----
    let score_card = c.rect(14.0, 534.0, 362.0, 118.0);
    widgets::card(
        &p,
        score_card,
        14.0,
        with_alpha(PANEL, 235),
        Some(with_alpha(WARN, 70)),
    );
    text(
        &p,
        c.pt(26.0, 550.0),
        Align2::LEFT_CENTER,
        "本点得分 · 我来定",
        c.px(10.5),
        MUTED,
    );
    // 步进器：− 1 ＋ / N 分
    let minus = widgets::button(
        ui,
        c.rect(26.0, 564.0, 34.0, 30.0),
        "−",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let plus = widgets::button(
        ui,
        c.rect(70.0, 564.0, 34.0, 30.0),
        "＋",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let shown_score = status.unwrap_or(1);
    text(
        &p,
        c.pt(114.0, 579.0),
        Align2::LEFT_CENTER,
        format!("{} / {} 分", shown_score, g.max),
        c.px(12.0),
        INK,
    );
    text(
        &p,
        c.pt(364.0, 579.0),
        Align2::RIGHT_CENTER,
        if status.is_none() {
            "存疑待定"
        } else {
            "已人工定分"
        },
        c.px(10.0),
        if status.is_none() { WARN } else { OK },
    );
    if minus.clicked() {
        let cur = status.unwrap_or(1);
        st.point_scores[idx] = Some(cur.saturating_sub(1).min(g.max));
    }
    if plus.clicked() {
        let cur = status.unwrap_or(0);
        st.point_scores[idx] = Some((cur + 1).min(g.max));
    }
    // 三个定分按钮：给 N 分 / 给 1 分 / 给 0 分
    let mut labels: Vec<String> = vec![format!("给 {} 分", g.max)];
    if g.max >= 2 {
        labels.push("给 1 分".to_owned());
    }
    labels.push("给 0 分".to_owned());
    let mut bx = 26.0;
    for (i, lab) in labels.iter().enumerate() {
        let score_val = if i == 0 {
            g.max
        } else if g.max >= 2 && i == 1 {
            1
        } else {
            0
        };
        let bw = if i == 0 { 82.0 } else { 66.0 };
        let kind = if status == Some(score_val) {
            ButtonKind::GoldOutline
        } else {
            ButtonKind::Ghost
        };
        let b = widgets::button(
            ui,
            c.rect(bx, 606.0, bw, 32.0),
            lab,
            kind,
            st.reduce_motion,
            true,
        );
        if b.clicked() {
            st.point_scores[idx] = Some(score_val);
            st.toast.show(format!("已人工定分 · {} 分", score_val));
        }
        bx += bw + 6.0;
    }

    // 上一处 / 下一处
    let prev = widgets::button(
        ui,
        c.rect(14.0, 664.0, 174.0, 34.0),
        "‹ 上一处",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let next = widgets::button(
        ui,
        c.rect(202.0, 664.0, 174.0, 34.0),
        "下一处 ›",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if prev.clicked() {
        st.step_point(-1);
        return;
    }
    if next.clicked() {
        st.step_point(1);
        return;
    }

    // 批注 + 错因
    let note = c.rect(14.0, 706.0, 362.0, 38.0);
    pages::text_field(
        ui,
        c,
        &p,
        note,
        &mut st.point_note,
        "批注：写一句：错在哪、怎么改",
        11.0,
    );
    let mut ex = 14.0;
    for (i, tag) in demo::ERROR_TAGS.iter().enumerate() {
        let w = widgets::estimate_text_width(tag, 9.2) + 16.0;
        let rect = c.rect(ex, 750.0, w, 24.0);
        let r = widgets::chip(
            ui,
            rect,
            tag,
            st.point_error_tag == Some(i),
            st.reduce_motion,
        );
        if r.clicked() {
            st.point_error_tag = if st.point_error_tag == Some(i) {
                None
            } else {
                Some(i)
            };
        }
        ex += w + 5.0;
    }

    // 底部动作
    let skip = widgets::button(
        ui,
        c.rect(14.0, 786.0, 140.0, 42.0),
        "跳过这一处",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if st.all_resolved() {
        let done = widgets::button(
            ui,
            c.rect(162.0, 786.0, 214.0, 42.0),
            "全部判完 · 生成阅笺",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        if done.clicked() {
            st.goto(Screen::Overview);
        }
    } else {
        let save = widgets::button(
            ui,
            c.rect(162.0, 786.0, 214.0, 42.0),
            "存这一处",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        if save.clicked() {
            if st.point_scores[idx].is_some() {
                st.toast.show("已存这一处 · 记入批阅笺");
            } else {
                st.toast.show("仍为存疑待定 · 定稿前必须人工定夺");
            }
        }
    }
    if skip.clicked() {
        st.step_point(1);
    }

    let _ = (
        BG2,
        GOLD,
        GOLD_DEEP,
        GOLD_SOFT,
        PANEL_SOLID,
        SKY_SOFT,
        WARN_SOFT,
    );
}

/// 虚线矩形（框选示意）。
fn dashed_rect(p: &Painter, rect: egui::Rect, color: Color32) {
    let stroke = Stroke::new(1.2, color);
    let dash = 5.0;
    let gap = 4.0;
    let draw_edge = |a: egui::Pos2, b: egui::Pos2| {
        let len = a.distance(b);
        let dir = (b - a) / len.max(0.001);
        let mut t = 0.0;
        while t < len {
            let t1 = (t + dash).min(len);
            p.line_segment([a + dir * t, a + dir * t1], stroke);
            t += dash + gap;
        }
    };
    draw_edge(rect.left_top(), rect.right_top());
    draw_edge(rect.right_top(), rect.right_bottom());
    draw_edge(rect.right_bottom(), rect.left_bottom());
    draw_edge(rect.left_bottom(), rect.left_top());
}
