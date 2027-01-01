//! M-05 拍照批改 · 取景与提交 / M-06 批改结果总览 / M-07 逐采分点批阅。
//!
//! - 离线/未连接：三页沿用自编演示数据（`demo::GRADING_POINTS`）。
//! - 已连接且拿到数据：M-05 识别结束后以「文本录入自编答卷」创建真实 grading 会话（`AppState::
//!   start_real_grading`），M-06 展示服务端采分点/得分/阅笺摘要，M-07 逐点人工定夺
//!   （命中/部分/未命中 → `grading_judge_point`）、定稿（`grading_finalize`）、写回回响
//!   （`grading_writeback`）。无细则（`has_rubric=false`）整页降级，不给分。

use egui::{Align2, Color32, Painter, Sense, Stroke, StrokeKind, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::demo;
use crate::pages;
use crate::remote::fmt_score;
use crate::state::{AppState, CapturePhase, Screen};
use q1_ui::copy;
use q1_ui::motion::breathe;
use q1_ui::theme::{
    self, DANGER, DANGER_SOFT, DIM, INK, INK2, LINE, LINE_STRONG, MUTED, OK, PANEL, PANEL2, SKY,
    VIOLET, VIOLET_SOFT, WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

// ============================================================================
// 统一视图：真实采分点 / 演示采分点 → 同一套展示行
// ============================================================================

/// 采分点展示行（真实/演示统一视图）。
struct GradingRow {
    name: String,
    sub: String,
    desc: String,
    max: f64,
    awarded: Option<f64>,
    /// `hit` / `miss` / `pending`。
    status: String,
    /// 演示数据的 kind（0 命中 / 1 漏点 / 2 存疑）；真实数据为 None。
    demo_tier: Option<u8>,
}

fn grading_rows(st: &AppState) -> Vec<GradingRow> {
    if st.grading.is_real() {
        return st
            .grading
            .points
            .iter()
            .map(|p| {
                let status = match p.status.as_str() {
                    "hit" => "hit",
                    "miss" => "miss",
                    _ => "pending",
                };
                let sub = if !p.note.is_empty() {
                    p.note.clone()
                } else if !p.basis.is_empty() {
                    p.basis.clone()
                } else if status == "pending" {
                    "待人工定夺 · 服务端不自动给分".to_owned()
                } else {
                    "人工定分 · 服务端留痕".to_owned()
                };
                let desc = if !p.basis.is_empty() {
                    p.basis.clone()
                } else if !p.note.is_empty() {
                    p.note.clone()
                } else {
                    "按评分细则逐点人工定夺；存疑项定稿前必须定夺。".to_owned()
                };
                GradingRow {
                    name: if p.name.is_empty() {
                        format!("采分点 {}", p.order.max(1))
                    } else {
                        p.name.clone()
                    },
                    sub,
                    desc,
                    max: p.max_score.max(0.0),
                    awarded: p.awarded_score,
                    status: status.to_owned(),
                    demo_tier: None,
                }
            })
            .collect();
    }
    demo::GRADING_POINTS
        .iter()
        .enumerate()
        .map(|(i, g)| {
            let score = st.point_scores[i];
            let status = match score {
                None => "pending",
                Some(0) => "miss",
                Some(_) => "hit",
            };
            let desc = if i == 3 { demo::POINT4_DESC } else { g.summary };
            GradingRow {
                name: g.name.to_owned(),
                sub: g.summary.to_owned(),
                desc: desc.to_owned(),
                max: g.max as f64,
                awarded: score.map(|v| v as f64),
                status: status.to_owned(),
                demo_tier: Some(g.kind),
            }
        })
        .collect()
}

/// 采分点状态标签（列表右侧 / 圆圈颜色）。
fn row_status_text(row: &GradingRow) -> (String, Color32) {
    match row.status.as_str() {
        "pending" => (
            if row.demo_tier.is_some() {
                "我来定".to_owned()
            } else {
                "待定夺".to_owned()
            },
            WARN,
        ),
        "miss" => (
            if row.demo_tier == Some(1) {
                "漏点".to_owned()
            } else {
                "已定 · 0 分".to_owned()
            },
            DANGER,
        ),
        _ => {
            let v = row.awarded.unwrap_or(0.0);
            let full = (v - row.max).abs() < 1e-9;
            if row.demo_tier == Some(2) {
                if full {
                    ("已定 · 满分".to_owned(), OK)
                } else {
                    ("已定 · 部分".to_owned(), SKY)
                }
            } else if row.demo_tier.is_some() {
                ("命中".to_owned(), OK)
            } else if full {
                ("命中 · 满分".to_owned(), OK)
            } else {
                ("已定 · 部分".to_owned(), SKY)
            }
        }
    }
}

/// 列表右侧得分文案。
fn row_score_text(row: &GradingRow) -> String {
    if row.status == "pending" {
        return format!("存疑 · {} 分待定", fmt_score(row.max));
    }
    format!(
        "{}/{}",
        fmt_score(row.awarded.unwrap_or(0.0)),
        fmt_score(row.max)
    )
}

/// M-06「存入回响」按钮文案（真实：已写回 / 写回中；演示：已在回响）。
fn echo_button_label(st: &AppState) -> &'static str {
    if st.grading.is_real() {
        if st.grading.echo_item_id.is_some() {
            "已在回响"
        } else if st.grading.writeback_pending {
            "写回中…"
        } else {
            "存入回响"
        }
    } else if st.echo_saved {
        "已在回响"
    } else {
        "存入回响"
    }
}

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
                if st.capture_real_next {
                    "将提交文本录入的自编答卷 · 创建真实批阅会话"
                } else {
                    "占位识别器 · 文本需人工校对"
                },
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

    // 真实批阅：正在创建（后台线程）→ 加载态。
    if st.grading.creating && !st.grading.is_real() {
        if pages::top_bar(ui, c, &p, "批阅笺", Some("真实批阅"), false) {
            st.back();
            return;
        }
        let card = c.rect(24.0, 280.0, 342.0, 200.0);
        widgets::card(&p, card, 20.0, with_alpha(PANEL, 225), Some(LINE));
        widgets::spinner(&p, c.pt(195.0, 340.0), c.px(20.0), c.px(2.8), st.time, SKY);
        text(
            &p,
            c.pt(195.0, 392.0),
            Align2::CENTER_CENTER,
            "正在创建批阅会话…",
            c.px(14.0),
            INK,
        );
        text(
            &p,
            c.pt(195.0, 416.0),
            Align2::CENTER_CENTER,
            "向服务端提交文本录入的自编答卷 · 后台线程",
            c.px(9.8),
            MUTED,
        );
        return;
    }

    // 真实批阅创建失败（尚无可展示会话）→ 错误卡 + 重试 / 回退演示。
    if !st.grading.is_real() && st.grading.error.is_some() {
        if pages::top_bar(ui, c, &p, "批阅笺", Some("真实批阅"), false) {
            st.back();
            return;
        }
        let card = c.rect(24.0, 230.0, 342.0, 300.0);
        widgets::card(&p, card, 20.0, with_alpha(PANEL, 225), Some(LINE));
        widgets::dot_label(
            &p,
            c.pt(42.0, 268.0),
            DANGER,
            "真实批阅未创建",
            c.px(12.5),
            DANGER,
        );
        let err = st.grading.error.clone().unwrap_or_default();
        widgets::paragraph(
            &p,
            c.rect(42.0, 284.0, 306.0, 64.0),
            &clip_chars(&err, 120),
            c.px(10.5),
            INK2,
            c.px(17.0),
        );
        widgets::paragraph(
            &p,
            c.rect(42.0, 352.0, 306.0, 44.0),
            "可重试创建；或切回自编演示数据继续预览。离线/未连接时始终为演示数据。",
            c.px(9.5),
            MUTED,
            c.px(15.0),
        );
        let retry = widgets::button(
            ui,
            c.rect(42.0, 420.0, 140.0, 44.0),
            "重试创建",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.retry_real_grading();
        }
        let demo_btn = widgets::button(
            ui,
            c.rect(196.0, 420.0, 152.0, 44.0),
            "用演示数据",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if demo_btn.clicked() {
            st.grading.reset();
            st.has_rubric = true;
            st.toast.show("已切回演示批阅数据");
        }
        return;
    }

    let real = st.grading.is_real();
    let finalized = real && st.grading.is_finalized();
    let top_title = if real {
        format!("批阅笺 · {}", clip_chars(&st.grading.question_title, 14))
    } else {
        "批阅笺 · 第 2 题".to_owned()
    };
    let badge = if real {
        if finalized {
            "已定稿"
        } else {
            "真实批阅"
        }
    } else {
        "自编示例 · Q-0107"
    };
    if pages::top_bar(ui, c, &p, &top_title, Some(badge), false) {
        st.back();
        return;
    }

    let heading = if real {
        clip_chars(&st.grading.question_title, 20)
    } else {
        "碰撞与动量守恒".to_owned()
    };
    text(
        &p,
        c.pt(18.0, 94.0),
        Align2::LEFT_CENTER,
        &heading,
        c.px(17.0),
        INK,
    );
    let sub = if st.has_rubric {
        if real {
            format!(
                "真实评分细则 · 采分点 {} 个 · 文本录入答卷",
                st.grading.points.len()
            )
        } else {
            "评分细则 v2 · 推导 · 自编示例".to_owned()
        }
    } else if real {
        "无评分细则 · 仅参考解析（服务端 has_rubric=false）".to_owned()
    } else {
        "无评分细则 · 仅参考解析".to_owned()
    };
    text(
        &p,
        c.pt(18.0, 116.0),
        Align2::LEFT_CENTER,
        &sub,
        c.px(10.0),
        MUTED,
    );

    if st.has_rubric {
        draw_overview_scored(ui, c, &p, st);
    } else {
        draw_overview_no_rubric(ui, c, &p, st);
    }
}

/// 有评分细则：给分视图（真实/演示共用）。
fn draw_overview_scored(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let rows = grading_rows(st);
    let real = st.grading.is_real();
    let (earned, pending, full, hit, miss, pending_n) = if real {
        (
            st.real_earned(),
            st.real_pending(),
            st.real_full(),
            st.real_hit_count(),
            st.real_miss_count(),
            st.real_pending_count(),
        )
    } else {
        (
            st.earned_score() as f64,
            st.pending_score() as f64,
            st.full_score() as f64,
            st.hit_count(),
            st.miss_count(),
            st.pending_count(),
        )
    };
    let frac = if full > 0.0 {
        (earned / full).clamp(0.0, 1.0) as f32
    } else {
        0.0
    };
    let anim_frac = frac * st.ring_anim.value();
    let center = c.pt(92.0, 200.0);
    let earned_text = format!("{}/{}", fmt_score(earned), fmt_score(full));
    widgets::score_ring(
        p,
        center,
        c.px(44.0),
        c.px(5.5),
        anim_frac,
        SKY,
        &earned_text,
        "得分",
        c.px(22.0),
    );
    text(
        p,
        c.pt(158.0, 170.0),
        Align2::LEFT_CENTER,
        format!(
            "已得 {} 分 · 存疑 {} 分待定（最高 {} 分）",
            fmt_score(earned),
            fmt_score(pending),
            fmt_score(earned + pending)
        ),
        c.px(11.5),
        INK,
    );
    text(
        p,
        c.pt(158.0, 194.0),
        Align2::LEFT_CENTER,
        format!("命中 {hit}　漏点 {miss}　存疑 {pending_n}"),
        c.px(10.5),
        MUTED,
    );
    // 状态点标签（圆点 + 文字）
    let mut dx = 158.0;
    for (label, color) in [("命中", OK), ("漏点", DANGER), ("存疑", WARN)] {
        widgets::dot_label(p, c.pt(dx, 218.0), color, label, c.px(10.0), MUTED);
        dx += widgets::estimate_text_width(label, 10.0) + 22.0;
    }

    // 错因归类（真实：点选后定稿前写入阅笺摘要 error_categories）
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
        let active = if real {
            st.grading.summary_tags.iter().any(|t| t == tag)
        } else {
            i == 0 || i == 1
        };
        let (fg, bg, bd) = if active {
            (SKY, with_alpha(SKY, 30), Some(with_alpha(SKY, 100)))
        } else {
            (MUTED, PANEL2, Some(LINE))
        };
        widgets::pill(p, rect, tag, fg, bg, bd, c.px(9.5));
        if resp.clicked() {
            if real {
                if st.grading.is_finalized() {
                    st.toast.show("阅笺已定稿 · 只读");
                } else {
                    st.toggle_grading_tag(tag);
                    st.toast.show(format!("错因：{tag} · 定稿时写入阅笺摘要"));
                }
            } else {
                st.toast.show(format!("错因：{tag}（演示）"));
            }
        }
        tx += w + 5.0;
    }

    // 逐采分点（最多显示 5 行；真实采分点更多时进「逐点看」逐个批阅）
    text(
        p,
        c.pt(18.0, 292.0),
        Align2::LEFT_CENTER,
        "逐采分点",
        c.px(11.0),
        INK,
    );
    let hint_right = if real && rows.len() > 5 {
        format!("共 {} 点 · 仅列前 5 点 · 点「逐点看」全部", rows.len())
    } else {
        "点一项看解析 · 存疑项点「我来定」".to_owned()
    };
    text(
        p,
        c.pt(372.0, 292.0),
        Align2::RIGHT_CENTER,
        &hint_right,
        c.px(9.0),
        DIM,
    );
    for (i, row) in rows.iter().take(5).enumerate() {
        let y = 304.0 + i as f32 * 52.0;
        let row_rect = c.rect(14.0, y, 362.0, 48.0);
        let resp = ui.interact(row_rect, ui.scope_id().with(("ov-row", i)), Sense::click());
        let (border, fill) = if resp.hovered() {
            (with_alpha(SKY, 120), with_alpha(PANEL, 250))
        } else {
            (LINE, with_alpha(PANEL, 215))
        };
        widgets::card(p, row_rect, 12.0, fill, Some(border));
        let (status_label, status_color) = row_status_text(row);
        text(
            p,
            c.pt(26.0, y + 16.0),
            Align2::LEFT_CENTER,
            &row.name,
            c.px(12.5),
            INK,
        );
        text(
            p,
            c.pt(26.0, y + 34.0),
            Align2::LEFT_CENTER,
            clip_chars(&row.sub, 24),
            c.px(9.8),
            MUTED,
        );
        // 右侧状态 + 得分
        text(
            p,
            c.pt(364.0, y + 16.0),
            Align2::RIGHT_CENTER,
            row_score_text(row),
            c.px(11.0),
            if row.status == "pending" { WARN } else { INK2 },
        );
        text(
            p,
            c.pt(364.0, y + 34.0),
            Align2::RIGHT_CENTER,
            &status_label,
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
        if real {
            "来自批阅会话摘要 · 服务端未填则留空"
        } else {
            "依据错因与采分点 · 自编示例"
        },
        c.px(9.2),
        DIM,
    );
    let suggestion = if real {
        if st.grading.suggested_solution.is_empty() {
            "服务端未返回建议写法（可在逐点批阅里写批注）。".to_owned()
        } else {
            clip_chars(&st.grading.suggested_solution, 110)
        }
    } else {
        demo::SUGGESTED_ANSWER.to_owned()
    };
    widgets::paragraph(
        p,
        c.rect(26.0, 600.0, 338.0, 56.0),
        &suggestion,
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
    let echo = widgets::button(
        ui,
        c.rect(264.0, 690.0, 112.0, 44.0),
        echo_button_label(st),
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if go_point.clicked() {
        // 跳到第一个存疑项（没有则第 0 项）
        let target = rows.iter().position(|r| r.status == "pending").unwrap_or(0);
        st.point_index = target;
        st.point_anim.snap(0.0);
        st.point_anim.set_target(1.0);
        st.goto(Screen::PointDetail);
    }
    if ask.clicked() {
        st.goto(Screen::Paimon);
    }
    if echo.clicked() {
        // 演示：本地标记；真实未定稿：AddEcho 手动加入；真实已定稿：grading_writeback。
        st.save_grading_to_echo();
    }
    let footer = if real && st.grading.error.is_some() {
        format!(
            "批阅：{}",
            clip_chars(st.grading.error.as_deref().unwrap_or(""), 34)
        )
    } else if real {
        "有评分细则才给分；定稿后只读，可写回回响。".to_owned()
    } else {
        "有评分细则才给分；无细则整页只出「参考解析，非高考评分口径」。".to_owned()
    };
    text(
        p,
        c.pt(195.0, 756.0),
        Align2::CENTER_CENTER,
        &footer,
        c.px(9.2),
        if real && st.grading.error.is_some() {
            DANGER
        } else {
            DIM
        },
    );
}

/// 无评分细则：整页降级（不给分、不显示总分）。
fn draw_overview_no_rubric(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let real = st.grading.is_real();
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

    if real {
        // 真实无细则：服务端不返回采分点（不给分）；只展示文本录入的作答与摘要里的参考建议。
        let card = c.rect(14.0, 212.0, 362.0, 236.0);
        widgets::card(p, card, 14.0, with_alpha(PANEL, 215), Some(LINE));
        text(
            p,
            c.pt(26.0, 232.0),
            Align2::LEFT_CENTER,
            "本次作答文本 · 人工录入（自编答卷）",
            c.px(10.0),
            SKY,
        );
        let body = if st.grading.recognized_text.is_empty() {
            "（未提供识别文本）".to_owned()
        } else {
            clip_chars(&st.grading.recognized_text, 170)
        };
        widgets::paragraph(
            p,
            c.rect(26.0, 246.0, 338.0, 110.0),
            &body,
            c.px(10.5),
            INK2,
            c.px(17.0),
        );
        widgets::paragraph(
            p,
            c.rect(26.0, 366.0, 338.0, 70.0),
            "服务端未返回评分细则（has_rubric=false）：本卷不给分、不显示总分，也不生成采分点；可先「问派蒙」或等细则补齐后再逐点批阅。",
            c.px(9.5),
            MUTED,
            c.px(15.5),
        );

        let sug = c.rect(14.0, 464.0, 362.0, 150.0);
        widgets::card(p, sug, 14.0, with_alpha(PANEL, 220), Some(LINE));
        text(
            p,
            c.pt(26.0, 480.0),
            Align2::LEFT_CENTER,
            "参考解析",
            c.px(11.0),
            SKY,
        );
        text(
            p,
            c.pt(92.0, 480.0),
            Align2::LEFT_CENTER,
            "服务端摘要 · 非高考评分口径",
            c.px(9.2),
            DIM,
        );
        let ref_text = if st.grading.suggested_solution.is_empty() {
            "服务端未返回参考解析。".to_owned()
        } else {
            clip_chars(&st.grading.suggested_solution, 150)
        };
        widgets::paragraph(
            p,
            c.rect(26.0, 496.0, 338.0, 104.0),
            &ref_text,
            c.px(10.5),
            INK2,
            c.px(17.0),
        );
    } else {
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
    }

    let echo = widgets::button(
        ui,
        c.rect(190.0, 660.0, 186.0, 44.0),
        echo_button_label(st),
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    let ask = widgets::button(
        ui,
        c.rect(14.0, 660.0, 166.0, 44.0),
        "问派蒙",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if ask.clicked() {
        st.goto(Screen::Paimon);
    }
    if echo.clicked() {
        st.save_grading_to_echo();
    }
    let footer = if real {
        "无细则时不给分、不生成阅笺总分；可手动「存入回响」或先「问派蒙」。"
    } else {
        "无细则时不能逐点给分；可先「问派蒙」或等细则补齐。"
    };
    text(
        p,
        c.pt(195.0, 730.0),
        Align2::CENTER_CENTER,
        footer,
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
    let rows = grading_rows(st);
    let real = st.grading.is_real();
    let n = rows.len();
    let idx = st.point_index.min(n.saturating_sub(1));
    let Some(row) = rows.get(idx) else {
        // 没有采分点（真实无细则时不展示逐点批阅）：回总览。
        if pages::top_bar(ui, c, &p, "逐点批阅", None, false) {
            st.back();
        }
        return;
    };
    let title = format!("采分点 {} / {n}", idx + 1);
    if pages::top_bar(ui, c, &p, "逐点批阅", Some(&title), false) {
        st.back();
        return;
    }

    // 当前状态 pill
    let (pill_label, pill_color) = match row.status.as_str() {
        "pending" => ("存疑待定", WARN),
        "miss" => ("已定分 · 0 分", DANGER),
        _ => {
            let v = row.awarded.unwrap_or(0.0);
            if (v - row.max).abs() < 1e-9 {
                ("已定分 · 满分", OK)
            } else {
                ("已定分 · 部分", SKY)
            }
        }
    };
    let w = widgets::estimate_text_width(pill_label, 10.0) + 20.0;
    widgets::pill(
        &p,
        c.rect(18.0, 84.0, w, 22.0),
        pill_label,
        pill_color,
        with_alpha(pill_color, 26),
        Some(with_alpha(pill_color, 110)),
        c.px(10.0),
    );

    // ---- 作答局部卡 ----
    let ans = c.rect(14.0, 116.0, 362.0, 124.0);
    widgets::card(&p, ans, 14.0, with_alpha(PANEL, 220), Some(LINE));
    text(
        &p,
        c.pt(26.0, 132.0),
        Align2::LEFT_CENTER,
        if real {
            "作答文本 · 人工录入（自编答卷）"
        } else {
            "作答局部 · 示意"
        },
        c.px(10.5),
        MUTED,
    );
    text(
        &p,
        c.pt(364.0, 132.0),
        Align2::RIGHT_CENTER,
        if real {
            "文本录入"
        } else {
            "框选 · 人工"
        },
        c.px(9.2),
        SKY,
    );
    // 框选虚线框
    let sel = c.rect(28.0, 148.0, 218.0, 52.0);
    dashed_rect(&p, sel, with_alpha(SKY, 160));
    if real {
        let snippet = if st.grading.recognized_text.is_empty() {
            "（未提供识别文本）".to_owned()
        } else {
            clip_chars(&st.grading.recognized_text, 36)
        };
        widgets::paragraph(
            &p,
            c.rect(38.0, 156.0, 198.0, 38.0),
            &snippet,
            c.px(10.0),
            INK2,
            c.px(15.5),
        );
    } else {
        text(
            &p,
            c.pt(38.0, 166.0),
            Align2::LEFT_CENTER,
            "2×3 = (2+1)v，碰后共速",
            c.px(11.5),
            INK2,
        );
    }
    text(
        &p,
        c.pt(38.0, 186.0),
        Align2::LEFT_CENTER,
        format!("（第 {} 点作答片段）", idx + 1),
        c.px(9.0),
        DIM,
    );
    widgets::pill(
        &p,
        c.rect(266.0, 162.0, 96.0, 22.0),
        if real {
            "整份 · 文本"
        } else {
            "整页 · 第 2 题"
        },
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
        clip_chars(&row.name, 18),
        c.px(16.0),
        INK,
    );
    text(
        &p,
        c.pt(26.0, 312.0),
        Align2::LEFT_CENTER,
        if real {
            format!("{} 分 · 真实评分细则 · 服务端采分点", fmt_score(row.max))
        } else {
            format!("{} 分 · 评分细则 v2 · 推导", fmt_score(row.max))
        },
        c.px(10.0),
        MUTED,
    );
    widgets::paragraph(
        &p,
        c.rect(26.0, 328.0, 338.0, 40.0),
        &clip_chars(&row.desc, 76),
        c.px(10.8),
        INK2,
        c.px(17.0),
    );

    // ---- 我的作答片段 + 判定依据 ----
    let frag = c.rect(14.0, 382.0, 362.0, 96.0);
    widgets::card(&p, frag, 14.0, with_alpha(PANEL, 215), Some(LINE));
    text(
        &p,
        c.pt(26.0, 398.0),
        Align2::LEFT_CENTER,
        if real {
            "判定记录（人工定分 · 服务端留痕）"
        } else {
            "我的作答片段（识别自写）"
        },
        c.px(10.0),
        MUTED,
    );
    if real {
        let rec = if !row.sub.is_empty() {
            clip_chars(&row.sub, 64)
        } else {
            "尚未留痕".to_owned()
        };
        widgets::paragraph(
            &p,
            c.rect(26.0, 416.0, 330.0, 40.0),
            &rec,
            c.px(11.5),
            INK,
            c.px(17.0),
        );
    } else {
        text(
            &p,
            c.pt(26.0, 422.0),
            Align2::LEFT_CENTER,
            demo::POINT4_SNIPPET,
            c.px(12.5),
            INK,
        );
    }
    widgets::pill(
        &p,
        c.rect(26.0, 442.0, 92.0, 20.0),
        if real {
            "人工定分 · 留痕"
        } else {
            "AI 生成 · 待复核"
        },
        if real { SKY } else { VIOLET },
        if real {
            with_alpha(SKY, 26)
        } else {
            VIOLET_SOFT
        },
        Some(if real {
            with_alpha(SKY, 110)
        } else {
            with_alpha(VIOLET, 110)
        }),
        c.px(9.0),
    );
    let basis_text = if real {
        if row.sub.is_empty() {
            "服务端记录人工判定".to_owned()
        } else {
            clip_chars(&row.sub, 22)
        }
    } else {
        demo::POINT4_BASIS.to_owned()
    };
    text(
        &p,
        c.pt(126.0, 452.0),
        Align2::LEFT_CENTER,
        &basis_text,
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
        if real {
            "存疑项必须人工定夺才能定稿；服务端不自动给分，人工点一次即留痕。"
        } else {
            "存疑项必须人工定夺才能定稿，AI 不硬判；人工点一次即覆盖并留痕。"
        },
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
    let locked = real && st.grading.is_finalized();
    let minus = widgets::button(
        ui,
        c.rect(26.0, 564.0, 34.0, 30.0),
        "−",
        ButtonKind::Ghost,
        st.reduce_motion,
        !locked,
    );
    let plus = widgets::button(
        ui,
        c.rect(70.0, 564.0, 34.0, 30.0),
        "＋",
        ButtonKind::Ghost,
        st.reduce_motion,
        !locked,
    );
    let shown_score = row.awarded.unwrap_or(1.0);
    text(
        &p,
        c.pt(114.0, 579.0),
        Align2::LEFT_CENTER,
        format!("{} / {} 分", fmt_score(shown_score), fmt_score(row.max)),
        c.px(12.0),
        INK,
    );
    text(
        &p,
        c.pt(364.0, 579.0),
        Align2::RIGHT_CENTER,
        if row.status == "pending" {
            "存疑待定"
        } else if locked {
            "已人工定分 · 已定稿"
        } else {
            "已人工定分"
        },
        c.px(10.0),
        if row.status == "pending" { WARN } else { OK },
    );
    if minus.clicked() {
        let cur = row.awarded.unwrap_or(1.0);
        let next = (cur - 1.0).clamp(0.0, row.max);
        if real {
            st.judge_grading_point(idx, next, None);
        } else {
            st.point_scores[idx] = Some(next as u8);
        }
    }
    if plus.clicked() {
        let cur = row.awarded.unwrap_or(0.0);
        let next = (cur + 1.0).min(row.max);
        if real {
            st.judge_grading_point(idx, next, None);
        } else {
            st.point_scores[idx] = Some(next as u8);
        }
    }
    // 三个定分按钮：给 N 分 / 给 1 分 / 给 0 分
    let max = row.max;
    let mut options: Vec<(String, f64)> = vec![(format!("给 {} 分", fmt_score(max)), max)];
    if max >= 2.0 {
        options.push(("给 1 分".to_owned(), 1.0));
    }
    options.push(("给 0 分".to_owned(), 0.0));
    let mut bx = 26.0;
    for (i, (lab, val)) in options.iter().enumerate() {
        let bw = if i == 0 { 82.0 } else { 66.0 };
        let active = row.awarded.is_some_and(|v| (v - val).abs() < 1e-6);
        let kind = if active {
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
            !locked,
        );
        if b.clicked() {
            if real {
                st.judge_grading_point(idx, *val, None);
            } else {
                st.point_scores[idx] = Some(*val as u8);
                st.toast
                    .show(format!("已人工定分 · {} 分", fmt_score(*val)));
            }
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
        if real {
            "批注：错在哪、怎么改（随「存这一处」提交）"
        } else {
            "批注：写一句：错在哪、怎么改"
        },
        11.0,
    );
    let mut ex = 14.0;
    for (i, tag) in demo::ERROR_TAGS.iter().enumerate() {
        let w = widgets::estimate_text_width(tag, 9.2) + 16.0;
        let rect = c.rect(ex, 750.0, w, 24.0);
        let active = if real {
            st.grading.summary_tags.iter().any(|t| t == tag)
        } else {
            st.point_error_tag == Some(i)
        };
        let r = widgets::chip(ui, rect, tag, active, st.reduce_motion);
        if r.clicked() {
            if real {
                if st.grading.is_finalized() {
                    st.toast.show("阅笺已定稿 · 只读");
                } else {
                    st.toggle_grading_tag(tag);
                    st.toast.show(format!("错因：{tag} · 定稿时写入阅笺摘要"));
                }
            } else if st.point_error_tag == Some(i) {
                st.point_error_tag = None;
            } else {
                st.point_error_tag = Some(i);
            }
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
    if skip.clicked() {
        st.step_point(1);
    }
    if real && st.grading.is_finalized() {
        let done = widgets::button(
            ui,
            c.rect(162.0, 786.0, 214.0, 42.0),
            "已定稿 · 回总览",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        if done.clicked() {
            st.goto(Screen::Overview);
        }
    } else if st.all_resolved() {
        let label = if real && st.grading.finalizing {
            "定稿中…"
        } else {
            "全部判完 · 生成阅笺"
        };
        let done = widgets::button(
            ui,
            c.rect(162.0, 786.0, 214.0, 42.0),
            label,
            ButtonKind::Primary,
            st.reduce_motion,
            !(real && st.grading.finalizing),
        );
        if done.clicked() {
            if real {
                st.finalize_grading();
            } else {
                st.goto(Screen::Overview);
            }
        }
    } else {
        let save = widgets::button(
            ui,
            c.rect(162.0, 786.0, 214.0, 42.0),
            "存这一处",
            ButtonKind::Primary,
            st.reduce_motion,
            !locked,
        );
        if save.clicked() {
            if real {
                st.save_grading_note(idx);
            } else if st.point_scores[idx].is_some() {
                st.toast.show("已存这一处 · 记入批阅笺");
            } else {
                st.toast.show("仍为存疑待定 · 定稿前必须人工定夺");
            }
        }
    }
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

/// 供验收/单测检查：M-06 概览行（真实/演示统一）的文案（不参与 UI 流程）。
#[cfg(test)]
pub(crate) fn overview_row_texts(st: &AppState) -> Vec<(String, String, String)> {
    grading_rows(st)
        .iter()
        .map(|r| (r.name.clone(), row_score_text(r), row_status_text(r).0))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::remote::{RemoteData, RemoteEvent, RemoteStatus};
    use serde_json::json;

    fn connected_with_grading() -> AppState {
        let mut st = AppState::new();
        st.remote.status = RemoteStatus::Connected {
            username: "demo_user".to_owned(),
            role: "admin".to_owned(),
        };
        st.remote.data = Some(RemoteData::default());
        st
    }

    #[test]
    fn demo_rows_keep_effect_diagram_semantics() {
        let rows = grading_rows(&AppState::new());
        assert_eq!(rows.len(), 5);
        let texts: Vec<(String, String, String)> = rows
            .iter()
            .map(|r| (r.name.clone(), row_score_text(r), row_status_text(r).0))
            .collect();
        assert_eq!(
            texts[0],
            ("判定系统合外力为零".into(), "2/2".into(), "命中".into())
        );
        assert_eq!(
            texts[2],
            ("列出动量守恒式".into(), "0/2".into(), "漏点".into())
        );
        assert_eq!(texts[3].2, "我来定");
        assert_eq!(texts[3].1, "存疑 · 2 分待定");
        // M-06 演示按钮文案（离线）。
        let st = AppState::new();
        assert_eq!(echo_button_label(&st), "存入回响");
        assert_eq!(fmt_score(2.0), "2");
    }

    #[test]
    fn real_rows_follow_server_points() {
        let mut st = connected_with_grading();
        let detail = json!({
            "id": "gs_1", "question_id": "q_1", "status": "draft", "has_rubric": true,
            "score": null, "full_score": 3.0, "recognized_text": "自编答卷",
            "summary": {}, "echo_item_id": null, "writeback_at": null,
            "points": [
                {"id": "gp_1", "point_id": "sp_1", "order": 1, "name": "写出动量守恒式",
                 "max_score": 2.0, "awarded_score": null, "status": "pending", "note": null, "basis": null},
                {"id": "gp_2", "point_id": "sp_2", "order": 2, "name": "标明正方向",
                 "max_score": 1.0, "awarded_score": 1.0, "status": "hit", "note": "方向对", "basis": null},
                {"id": "gp_3", "point_id": "sp_3", "order": 3, "name": "结果与单位",
                 "max_score": 2.5, "awarded_score": 1.5, "status": "hit", "note": null, "basis": "部分分"}
            ]
        });
        st.handle_remote_event(RemoteEvent::GradingSession { detail });
        let rows = grading_rows(&st);
        assert_eq!(rows.len(), 3);
        assert_eq!(rows[0].status, "pending");
        assert_eq!(row_score_text(&rows[0]), "存疑 · 2 分待定");
        assert_eq!(row_status_text(&rows[0]).0, "待定夺");
        assert_eq!(rows[1].status, "hit");
        assert_eq!(row_score_text(&rows[1]), "1/1");
        assert_eq!(row_status_text(&rows[1]).0, "命中 · 满分");
        assert_eq!(rows[1].sub, "方向对");
        assert_eq!(rows[2].status, "hit");
        assert_eq!(row_score_text(&rows[2]), "1.5/2.5");
        assert_eq!(row_status_text(&rows[2]).0, "已定 · 部分");
        assert_eq!(rows[2].sub, "部分分");
        // 字面：更多真实采分点（>5）概览只列前 5 个，但逐点页用全部行。
        assert_eq!(overview_row_texts(&st).len(), 3);
    }
}
