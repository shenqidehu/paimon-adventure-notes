//! M-08 刷题模式（专注态）与 M-09 冒险沙漏 · 计时器（专注态）。
//!
//! - 离线/未连接：演示题（`demo::QUIZ_*`）与原演示交互，10 题固定题号。
//! - 已连接且拿到数据：进入 M-08 时走真实 practice 会话（热身小练：随机 5 道 approved 题；
//!   点下一题提交当前作答 → `practice_submit_answer`，最后一题交卷 → `practice_finish_session`，
//!   结果页展示服务端汇总）；真实练习不可用（题量不足等）自动降级演示题并提示。
//! - 专注态：无 tabbar、无悬浮球、无星点、无装饰动效；全屏唯一金色为进度线 / 计时环上的 3px 金点。
//! - M-09 沙漏：本地真实计时；已连接时显示练习关联（已答/完成情况），结束时可把本轮练习完成
//!   情况写入小结。

use egui::{Align2, Color32, Painter, Stroke, StrokeKind, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::demo;
use crate::pages::{self, confirm_dialog};
use crate::state::{AppState, Screen};
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 秒 → mm:ss。
pub fn fmt_mmss(secs: f32) -> String {
    let s = secs.max(0.0).round() as u32;
    format!("{:02}:{:02}", s / 60, s % 60)
}

/// 作答形式中文短标签。
fn form_label(form: &str) -> &'static str {
    match form {
        "choice" => "选择",
        "fill_blank" => "填空",
        "solution" => "解答",
        "experiment" => "实验",
        _ => "练习",
    }
}

/// 专注态背景（深色 + 顶部微光，无星点）。
fn focus_background(p: &Painter, c: &Canvas) {
    p.rect_filled(c.bounds(), 0.0, Color32::from_rgb(5, 9, 24));
    p.rect_filled(
        c.rect(0.0, 30.0, 390.0, 120.0),
        0.0,
        Color32::from_rgba_unmultiplied(20, 40, 96, 60),
    );
}

// ============================================================================
// M-08 刷题模式（专注态）
// ============================================================================

/// 绘制 M-08。
pub fn draw_focus(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    if st.practice.finished.is_some() {
        draw_focus_result(ui, c, st);
    } else if st.practice.is_real() {
        draw_focus_real(ui, c, st);
    } else if st.practice.loading {
        draw_focus_loading(ui, c, st);
    } else {
        draw_focus_demo(ui, c, st);
    }
}

/// 真实练习：正在创建会话（后台线程）。
fn draw_focus_loading(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    focus_background(&p, c);
    pages::status_bar_focus(&p, c);
    let quit = widgets::button(
        ui,
        c.rect(14.0, 38.0, 64.0, 32.0),
        "退出",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if quit.clicked() {
        st.goto(Screen::Home);
        return;
    }
    text(
        &p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        "热身小练",
        c.px(14.0),
        INK,
    );
    widgets::spinner(&p, c.pt(195.0, 330.0), c.px(22.0), c.px(3.0), st.time, SKY);
    text(
        &p,
        c.pt(195.0, 388.0),
        Align2::CENTER_CENTER,
        "正在准备练习…",
        c.px(15.0),
        INK,
    );
    text(
        &p,
        c.pt(195.0, 414.0),
        Align2::CENTER_CENTER,
        "向服务端请求随机基础题（5 题）· 后台线程执行，不阻塞界面",
        c.px(9.8),
        MUTED,
    );
}

/// 真实练习：逐题作答（服务端题目）。
fn draw_focus_real(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    focus_background(&p, c);
    pages::status_bar_focus(&p, c);

    let total = st.practice.total();
    let idx = st.practice.index.min(total.saturating_sub(1));
    let Some(q) = st.practice.questions.get(idx).cloned() else {
        st.goto(Screen::Home);
        return;
    };

    // 顶栏：退出 / 题号 / 用时
    let quit = widgets::button(
        ui,
        c.rect(14.0, 38.0, 64.0, 32.0),
        "退出",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if quit.clicked() {
        st.quiz_exit_confirm = true;
    }
    widgets::text_mono(
        &p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        format!("{} / {}", idx + 1, total),
        c.px(13.0),
        INK2,
    );
    widgets::text_mono(
        &p,
        c.pt(376.0, 54.0),
        Align2::RIGHT_CENTER,
        fmt_mmss(st.quiz_elapsed),
        c.px(15.0),
        INK,
    );

    // 进度线 + 3px 金点（全屏唯一金色）
    let prog = (idx + 1) as f32 / total.max(1) as f32;
    widgets::progress_line(&p, c.rect(18.0, 88.0, 354.0, 2.0), prog, Some(GOLD));

    // 题干标签
    let subject = if q.subject.is_empty() {
        "真实练习"
    } else {
        q.subject.as_str()
    };
    let tag = format!("{} · {}", subject, form_label(&q.question_form));
    let tag_w = (widgets::estimate_text_width(&tag, 9.5) + 18.0).min(220.0);
    widgets::pill(
        &p,
        c.rect(18.0, 108.0, tag_w, 22.0),
        &tag,
        SKY,
        with_alpha(SKY, 26),
        Some(with_alpha(SKY, 100)),
        c.px(9.5),
    );
    widgets::pill(
        &p,
        c.rect(26.0 + tag_w, 108.0, 44.0, 22.0),
        "真实",
        SKY,
        with_alpha(SKY, 26),
        Some(with_alpha(SKY, 100)),
        c.px(9.5),
    );

    // 题干（自适应字号：15.5px / 行高 24，最多约 170 字）
    let stem_text = if q.stem.trim().is_empty() {
        "（题干为空）".to_owned()
    } else {
        clip_chars(q.stem.trim(), 170)
    };
    widgets::paragraph(
        &p,
        c.rect(18.0, 140.0, 354.0, 222.0),
        &stem_text,
        c.px(15.5),
        INK,
        c.px(24.0),
    );

    // 选项（选择题）或作答提示（填空/主观）
    let max_opts = 4usize;
    if !q.options.is_empty() {
        for (i, (key, content)) in q.options.iter().take(max_opts).enumerate() {
            let y = 370.0 + i as f32 * 57.0;
            let rect = c.rect(18.0, y, 354.0, 48.0);
            let selected = st.quiz_choice == Some(i);
            let resp = ui.interact(
                rect,
                ui.scope_id().with(("rquiz-opt", i)),
                egui::Sense::click(),
            );
            let hover = resp.hovered();
            let (fill, border) = if selected {
                (with_alpha(SKY, 30), SKY)
            } else if hover {
                (with_alpha(PANEL2, 240), with_alpha(SKY, 110))
            } else {
                (Color32::from_rgba_unmultiplied(9, 17, 42, 200), LINE)
            };
            p.rect(
                rect,
                theme::cr(12.0),
                fill,
                Stroke::new(if selected { 1.4 } else { 1.0 }, border),
                StrokeKind::Inside,
            );
            let dot_center = c.pt(38.0, y + 24.0);
            p.circle_stroke(
                dot_center,
                c.px(7.0),
                Stroke::new(1.2, if selected { SKY } else { DIM }),
            );
            if selected {
                p.circle_filled(dot_center, c.px(3.6), SKY);
            }
            let label = format!("{key}　{}", clip_chars(content, 44));
            widgets::paragraph(
                &p,
                c.rect(58.0, y + 7.0, 304.0, 36.0),
                &label,
                c.px(11.0),
                if selected { INK } else { INK2 },
                c.px(16.0),
            );
            if resp.clicked() {
                st.quiz_choice = Some(i);
            }
        }
        if q.options.len() > max_opts {
            text(
                &p,
                c.pt(195.0, 604.0),
                Align2::CENTER_CENTER,
                format!(
                    "选项较多：仅显示前 {} 个（共 {} 个）",
                    max_opts,
                    q.options.len()
                ),
                c.px(8.8),
                DIM,
            );
        }
    } else {
        widgets::paragraph(
            &p,
            c.rect(18.0, 370.0, 354.0, 40.0),
            if q.question_form == "fill_blank" {
                "填空题：在下方作答区写出答案（客观题，服务端自动判分）。"
            } else {
                "主观题：在下方作答区写下关键步骤（服务端不自动判分，交卷后计入待定）。"
            },
            c.px(10.5),
            MUTED,
            c.px(16.0),
        );
    }

    // 本题草稿卡（选择题选填补充；填空/主观题为作答区）
    let draft_card = c.rect(18.0, 616.0, 354.0, 116.0);
    widgets::card(
        &p,
        draft_card,
        14.0,
        Color32::from_rgba_unmultiplied(9, 17, 42, 220),
        Some(LINE),
    );
    let choice_label = match st.quiz_choice {
        Some(i) => q
            .options
            .get(i)
            .map(|(k, _)| k.clone())
            .unwrap_or_else(|| format!("选项 {}", i + 1)),
        None => "未选".to_owned(),
    };
    let draft_title = if q.options.is_empty() {
        format!(
            "本题作答 · 已写 {} 字",
            st.quiz_draft.trim().chars().count()
        )
    } else {
        format!("本题草稿 · 已存本机（{choice_label}）")
    };
    text(
        &p,
        c.pt(32.0, 634.0),
        Align2::LEFT_CENTER,
        &draft_title,
        c.px(10.0),
        MUTED,
    );
    if st.quiz_marked {
        widgets::pill(
            &p,
            c.rect(300.0, 623.0, 58.0, 20.0),
            "存疑",
            WARN,
            with_alpha(WARN, 26),
            Some(with_alpha(WARN, 110)),
            c.px(9.0),
        );
    }
    let draft_rect = c.rect(30.0, 652.0, 330.0, 68.0);
    pages::text_area(
        ui,
        c,
        &p,
        draft_rect,
        &mut st.quiz_draft,
        if q.options.is_empty() {
            "作答区：写出答案 / 关键步骤（交卷前可改）"
        } else {
            "选填：补一句推导（不会就标存疑）"
        },
        11.0,
    );

    // 底部导航
    let prev = widgets::button(
        ui,
        c.rect(18.0, 752.0, 120.0, 40.0),
        "‹ 上一题",
        ButtonKind::Ghost,
        st.reduce_motion,
        idx > 0,
    );
    let mark_label = if st.quiz_marked {
        "已标存疑"
    } else {
        "标记存疑"
    };
    let mark = widgets::button(
        ui,
        c.rect(146.0, 752.0, 98.0, 40.0),
        mark_label,
        ButtonKind::Soft,
        st.reduce_motion,
        true,
    );
    let next_label = if idx + 1 >= total {
        "交卷 ›"
    } else {
        "下一题 ›"
    };
    let next = widgets::button(
        ui,
        c.rect(252.0, 752.0, 120.0, 40.0),
        next_label,
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if prev.clicked() {
        st.practice_prev();
    }
    if mark.clicked() {
        st.quiz_marked = !st.quiz_marked;
        st.toast.show(if st.quiz_marked {
            "已标记存疑 · 交卷前可回来再看"
        } else {
            "已取消存疑标记"
        });
    }
    if next.clicked() {
        st.practice_next();
    }

    // 底部说明（有错误时显示脱敏原因）
    let (foot, foot_color) = if let Some(err) = &st.practice.error {
        (format!("练习：{}", clip_chars(err, 32)), WARN)
    } else {
        (
            "真实练习 · 点「下一题」自动提交本题作答 · 交卷前可返回修改".to_owned(),
            with_alpha(DIM, 200),
        )
    };
    text(
        &p,
        c.pt(195.0, 818.0),
        Align2::CENTER_CENTER,
        &foot,
        c.px(8.8),
        foot_color,
    );

    // 交卷确认
    if st.quiz_confirm {
        let answered_n = st.practice.answers.len().min(total);
        let body = format!(
            "已答 {} 题 · 未答 {} 题。交卷后由服务端汇总对错与得分，不可再改；本轮草稿保留。",
            answered_n,
            total - answered_n
        );
        if let Some(ok) = confirm_dialog(
            ui,
            c,
            &p,
            "交卷确认",
            &body,
            "交卷",
            "继续作答",
            st.reduce_motion,
        ) {
            st.quiz_confirm = false;
            if ok {
                st.practice_finish();
            }
        }
    }
    // 退出确认
    if st.quiz_exit_confirm
        && let Some(ok) = confirm_dialog(
            ui,
            c,
            &p,
            "保存草稿并退出？",
            "本题草稿已存本机，退出后可继续；本轮专注时长会保留。",
            "保存并退出",
            "取消",
            st.reduce_motion,
        )
    {
        st.quiz_exit_confirm = false;
        if ok {
            st.toast.show("草稿已保存 · 已退出刷题");
            st.goto(Screen::Home);
        }
    }
}

/// 真实练习：交卷结果页（服务端汇总）。
fn draw_focus_result(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    focus_background(&p, c);
    pages::status_bar_focus(&p, c);
    let quit = widgets::button(
        ui,
        c.rect(14.0, 38.0, 64.0, 32.0),
        "退出",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if quit.clicked() {
        st.goto(Screen::Home);
        return;
    }
    text(
        &p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        "交卷小结",
        c.px(14.0),
        INK,
    );
    let Some(s) = st.practice.finished.clone() else {
        st.goto(Screen::Home);
        return;
    };

    // 得分卡
    let card = c.rect(14.0, 112.0, 362.0, 230.0);
    widgets::card(&p, card, 18.0, with_alpha(PANEL, 225), Some(LINE));
    let frac = if s.max_score > 0.0 {
        (s.score / s.max_score).clamp(0.0, 1.0) as f32
    } else {
        0.0
    };
    let score_text = format!(
        "{}/{}",
        crate::remote::fmt_score(s.score),
        crate::remote::fmt_score(s.max_score)
    );
    widgets::score_ring(
        &p,
        c.pt(92.0, 212.0),
        c.px(44.0),
        c.px(5.5),
        frac * st.ring_anim.value(),
        SKY,
        &score_text,
        "得分",
        c.px(20.0),
    );
    text(
        &p,
        c.pt(158.0, 186.0),
        Align2::LEFT_CENTER,
        format!("共 {} 题 · 已答 {} 题", s.total, s.answered),
        c.px(11.5),
        INK,
    );
    let acc = match s.accuracy {
        Some(a) => format!("正确率 {:.0}%", (a * 100.0).clamp(0.0, 100.0)),
        None => "正确率 —（无已判分题）".to_owned(),
    };
    text(
        &p,
        c.pt(158.0, 210.0),
        Align2::LEFT_CENTER,
        &acc,
        c.px(10.5),
        MUTED,
    );
    let duration = crate::remote::fmt_score(s.duration_seconds as f64);
    text(
        &p,
        c.pt(158.0, 234.0),
        Align2::LEFT_CENTER,
        format!(
            "用时 {duration} 秒 ≈ {}",
            fmt_mmss(s.duration_seconds as f32)
        ),
        c.px(10.5),
        MUTED,
    );
    text(
        &p,
        c.pt(30.0, 320.0),
        Align2::LEFT_CENTER,
        "结果来自服务端交卷汇总：客观题自动判分，主观题计入「待定」。",
        c.px(9.0),
        DIM,
    );

    // 四格：正确 / 错误 / 待定 / 未答
    let cells = [
        ("正确", s.correct, OK),
        ("错误", s.wrong, DANGER),
        ("待定", s.pending, WARN),
        ("未答", s.unanswered, MUTED),
    ];
    for (i, (label, value, color)) in cells.iter().enumerate() {
        let x = 14.0 + i as f32 * 92.0;
        let rect = c.rect(x, 362.0, 86.0, 70.0);
        widgets::card(&p, rect, 12.0, with_alpha(PANEL2, 220), Some(LINE));
        text(
            &p,
            c.pt(x + 14.0, 382.0),
            Align2::LEFT_CENTER,
            *label,
            c.px(10.0),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 14.0, 406.0),
            Align2::LEFT_CENTER,
            value.to_string(),
            c.px(20.0),
            *color,
        );
    }

    // 说明
    widgets::paragraph(
        &p,
        c.rect(18.0, 456.0, 354.0, 60.0),
        "「再练一轮」会重新向服务端请求一组随机基础题；错题可在回响页查看（本页不自动写入回响）。",
        c.px(10.0),
        MUTED,
        c.px(17.0),
    );

    let again = widgets::button(
        ui,
        c.rect(14.0, 720.0, 174.0, 46.0),
        "再练一轮",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    let home = widgets::button(
        ui,
        c.rect(202.0, 720.0, 174.0, 46.0),
        "返回星图",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if again.clicked() {
        st.practice_start();
    }
    if home.clicked() {
        st.goto(Screen::Home);
    }
    text(
        &p,
        c.pt(195.0, 818.0),
        Align2::CENTER_CENTER,
        "专注态 · 无动效 · 屏幕常亮",
        c.px(8.8),
        with_alpha(DIM, 200),
    );
}

/// 离线 / 真实练习不可用时的演示刷题（原演示交互）。
fn draw_focus_demo(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    focus_background(&p, c);
    pages::status_bar_focus(&p, c);

    // 顶栏：退出 / 3 / 10 / 04:12
    let quit = widgets::button(
        ui,
        c.rect(14.0, 38.0, 64.0, 32.0),
        "退出",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if quit.clicked() {
        st.quiz_exit_confirm = true;
    }
    widgets::text_mono(
        &p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        format!("{} / 10", st.quiz_index),
        c.px(13.0),
        INK2,
    );
    widgets::text_mono(
        &p,
        c.pt(376.0, 54.0),
        Align2::RIGHT_CENTER,
        fmt_mmss(st.quiz_elapsed),
        c.px(15.0),
        INK,
    );

    // 进度线 + 3px 金点（全屏唯一金色）
    let prog = st.quiz_index as f32 / 10.0;
    widgets::progress_line(&p, c.rect(18.0, 88.0, 354.0, 2.0), prog, Some(GOLD));

    // 题干标签
    widgets::pill(
        &p,
        c.rect(18.0, 108.0, 116.0, 22.0),
        demo::QUIZ_SUBJECT,
        SKY,
        with_alpha(SKY, 26),
        Some(with_alpha(SKY, 100)),
        c.px(9.5),
    );
    widgets::pill(
        &p,
        c.rect(142.0, 108.0, 44.0, 22.0),
        "在学",
        SKY,
        with_alpha(SKY, 26),
        Some(with_alpha(SKY, 100)),
        c.px(9.5),
    );

    // 题干（20px / 行高 34）
    widgets::paragraph(
        &p,
        c.rect(18.0, 146.0, 354.0, 220.0),
        demo::QUIZ_STEM,
        c.px(19.0),
        INK,
        c.px(33.0),
    );

    // 选项
    for (i, option) in demo::QUIZ_OPTIONS.iter().enumerate() {
        let y = 372.0 + i as f32 * 58.0;
        let rect = c.rect(18.0, y, 354.0, 48.0);
        let selected = st.quiz_choice == Some(i);
        let resp = ui.interact(
            rect,
            ui.scope_id().with(("quiz-option", i)),
            egui::Sense::click(),
        );
        let hover = resp.hovered();
        let (fill, border) = if selected {
            (with_alpha(SKY, 30), SKY)
        } else if hover {
            (with_alpha(PANEL2, 240), with_alpha(SKY, 110))
        } else {
            (Color32::from_rgba_unmultiplied(9, 17, 42, 200), LINE)
        };
        p.rect(
            rect,
            theme::cr(12.0),
            fill,
            Stroke::new(if selected { 1.4 } else { 1.0 }, border),
            StrokeKind::Inside,
        );
        // 左侧单选圆点
        let dot_center = c.pt(38.0, y + 24.0);
        p.circle_stroke(
            dot_center,
            c.px(7.0),
            Stroke::new(1.2, if selected { SKY } else { DIM }),
        );
        if selected {
            p.circle_filled(dot_center, c.px(3.6), SKY);
        }
        text(
            &p,
            c.pt(58.0, y + 24.0),
            Align2::LEFT_CENTER,
            *option,
            c.px(12.5),
            if selected { INK } else { INK2 },
        );
        if resp.clicked() {
            st.quiz_choice = Some(i);
        }
    }

    // 本题草稿卡
    let draft_card = c.rect(18.0, 616.0, 354.0, 116.0);
    widgets::card(
        &p,
        draft_card,
        14.0,
        Color32::from_rgba_unmultiplied(9, 17, 42, 220),
        Some(LINE),
    );
    let choice_label = match st.quiz_choice {
        Some(i) => format!("选 {}", ["A", "B", "C", "D"].get(i).copied().unwrap_or("?")),
        None => "未选".to_owned(),
    };
    text(
        &p,
        c.pt(32.0, 634.0),
        Align2::LEFT_CENTER,
        format!("本题草稿 · 已存本机（{choice_label}）"),
        c.px(10.0),
        MUTED,
    );
    if st.quiz_marked {
        widgets::pill(
            &p,
            c.rect(300.0, 623.0, 58.0, 20.0),
            "存疑",
            WARN,
            with_alpha(WARN, 26),
            Some(with_alpha(WARN, 110)),
            c.px(9.0),
        );
    }
    let draft_rect = c.rect(30.0, 652.0, 330.0, 68.0);
    pages::text_area(
        ui,
        c,
        &p,
        draft_rect,
        &mut st.quiz_draft,
        "选填：补一句推导（不会就标存疑）",
        11.0,
    );

    // 底部导航
    let prev = widgets::button(
        ui,
        c.rect(18.0, 752.0, 120.0, 40.0),
        "‹ 上一题",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let mark_label = if st.quiz_marked {
        "已标存疑"
    } else {
        "标记存疑"
    };
    let mark = widgets::button(
        ui,
        c.rect(146.0, 752.0, 98.0, 40.0),
        mark_label,
        ButtonKind::Soft,
        st.reduce_motion,
        true,
    );
    let next = widgets::button(
        ui,
        c.rect(252.0, 752.0, 120.0, 40.0),
        "下一题 ›",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if prev.clicked() {
        st.quiz_index = st.quiz_index.saturating_sub(1).max(1);
    }
    if mark.clicked() {
        st.quiz_marked = !st.quiz_marked;
        st.toast.show(if st.quiz_marked {
            "已标记存疑 · 交卷前可回来再看"
        } else {
            "已取消存疑标记"
        });
    }
    if next.clicked() {
        if st.quiz_index >= 10 {
            st.quiz_confirm = true;
        } else {
            st.quiz_index += 1;
        }
    }

    // 底部说明（真实练习降级时说明原因）
    let (foot, foot_color) = if let Some(err) = &st.practice.error {
        (
            format!("真实练习不可用：{} · 当前为示例题", clip_chars(err, 26)),
            WARN,
        )
    } else {
        (
            "导航已收起 · 星点归零 · 无动效 · 屏幕常亮".to_owned(),
            with_alpha(DIM, 200),
        )
    };
    text(
        &p,
        c.pt(195.0, 818.0),
        Align2::CENTER_CENTER,
        &foot,
        c.px(8.8),
        foot_color,
    );

    // 交卷确认（演示）
    if st.quiz_confirm
        && let Some(ok) = confirm_dialog(
            ui,
            c,
            &p,
            "交卷确认",
            "已答 8 题 · 未答 2 题 · 存疑 1 题。交卷后生成批阅笺，本卷草稿保留。",
            "交卷",
            "继续作答",
            st.reduce_motion,
        )
    {
        st.quiz_confirm = false;
        if ok {
            st.toast.show("已交卷 · 生成批阅笺");
            st.goto(Screen::Overview);
        }
    }
    // 退出确认
    if st.quiz_exit_confirm
        && let Some(ok) = confirm_dialog(
            ui,
            c,
            &p,
            "保存草稿并退出？",
            "本题草稿已存本机，退出后可继续；本轮专注时长会保留。",
            "保存并退出",
            "取消",
            st.reduce_motion,
        )
    {
        st.quiz_exit_confirm = false;
        if ok {
            st.toast.show("草稿已保存 · 已退出刷题");
            st.goto(Screen::Home);
        }
    }
}

// ============================================================================
// M-09 冒险沙漏 · 计时器（专注态）
// ============================================================================

/// 绘制 M-09。
pub fn draw_hourglass(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    focus_background(&p, c);
    pages::status_bar_focus(&p, c);

    let quit = widgets::button(
        ui,
        c.rect(14.0, 38.0, 64.0, 32.0),
        "退出",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if quit.clicked() {
        st.toast.show("已保存草稿 · 退出沙漏");
        st.goto(Screen::Home);
        return;
    }
    text(
        &p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        "冒险沙漏",
        c.px(14.0),
        INK,
    );
    widgets::pill(
        &p,
        c.rect(316.0, 42.0, 60.0, 24.0),
        "第 3 轮",
        SKY,
        with_alpha(SKY, 24),
        Some(with_alpha(SKY, 100)),
        c.px(9.5),
    );

    // 沙漏线稿（上下排布在计时环之上）
    let hg_rect = c.rect(140.0, 96.0, 110.0, 132.0);
    let phase = if st.hg_total > 0.0 {
        1.0 - (st.hg_left / st.hg_total).clamp(0.0, 1.0)
    } else {
        0.0
    };
    widgets::hourglass(&p, hg_rect, phase, st.time, st.reduce_motion);

    // 环形倒计时
    let center = c.pt(195.0, 376.0);
    let radius = c.px(80.0);
    let width = c.px(1.8);
    let frac_left = if st.hg_total > 0.0 {
        (st.hg_left / st.hg_total).clamp(0.0, 1.0)
    } else {
        0.0
    };
    let elapsed = 1.0 - frac_left;
    // 底环
    p.circle_stroke(center, radius, Stroke::new(width, with_alpha(SKY, 46)));
    // 已走天蓝弧（从正上方顺时针）
    if elapsed > 0.002 {
        let pts = widgets::arc_points(center, radius, -std::f32::consts::FRAC_PI_2, elapsed, 96);
        p.add(egui::Shape::line(pts, Stroke::new(width, SKY)));
    }
    // 3px 金点（全屏唯一金色）
    let a = -std::f32::consts::FRAC_PI_2 + std::f32::consts::TAU * elapsed;
    let dot = egui::pos2(center.x + radius * a.cos(), center.y + radius * a.sin());
    p.circle_filled(dot, c.px(8.0), with_alpha(GOLD, 30));
    p.circle_filled(dot, c.px(3.0), GOLD);

    // 中央剩余时间
    let time_label = if st.hg_finished {
        "00:00".to_owned()
    } else {
        fmt_mmss(st.hg_left)
    };
    widgets::text_mono(
        &p,
        c.pt(195.0, 368.0),
        Align2::CENTER_CENTER,
        time_label,
        c.px(30.0),
        INK,
    );
    text(
        &p,
        c.pt(195.0, 398.0),
        Align2::CENTER_CENTER,
        if st.hg_running {
            "剩余"
        } else if st.hg_finished {
            "本轮结束"
        } else {
            "已暂停"
        },
        c.px(10.0),
        if st.hg_finished { GOLD } else { MUTED },
    );

    // 当前任务（已连接时显示练习关联情况，不冒充演示任务）
    let task_text = st.hourglass_task();
    widgets::paragraph(
        &p,
        c.rect(34.0, 470.0, 322.0, 52.0),
        &task_text,
        c.px(10.5),
        MUTED,
        c.px(16.5),
    );

    // 操作按钮
    if st.hg_finished {
        let finish = widgets::button(
            ui,
            c.rect(14.0, 540.0, 174.0, 44.0),
            "完成",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        let again = widgets::button(
            ui,
            c.rect(202.0, 540.0, 174.0, 44.0),
            "再来一轮",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if finish.clicked() {
            st.toast.show("已记录今日专注 · 小结已保存");
            st.goto(Screen::Home);
        }
        if again.clicked() {
            st.hg_finished = false;
            st.hg_left = st.hg_total;
            st.hg_running = true;
            st.hg_summary.clear();
            st.toast.show("新的一轮 · 25:00 开始");
        }
    } else {
        let pause_label = if st.hg_running { "暂停" } else { "继续" };
        let pause = widgets::button(
            ui,
            c.rect(14.0, 540.0, 174.0, 44.0),
            pause_label,
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        let stop = widgets::button(
            ui,
            c.rect(202.0, 540.0, 174.0, 44.0),
            "结束",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if pause.clicked() {
            st.hg_running = !st.hg_running;
            st.toast.show(if st.hg_running {
                "已继续计时"
            } else {
                "已暂停 · 随时可以继续"
            });
        }
        if stop.clicked() {
            st.finish_hourglass();
            st.toast.show("本轮结束 · 写一句小结吧");
        }
    }

    // 「结束以后」小结卡
    let card = c.rect(14.0, 598.0, 362.0, 132.0);
    widgets::card(
        &p,
        card,
        14.0,
        Color32::from_rgba_unmultiplied(9, 17, 42, 220),
        Some(LINE),
    );
    text(
        &p,
        c.pt(28.0, 616.0),
        Align2::LEFT_CENTER,
        "结束以后",
        c.px(10.5),
        SKY,
    );
    widgets::pill(
        &p,
        c.rect(300.0, 605.0, 64.0, 20.0),
        "草稿自动保存",
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(8.8),
    );
    if st.hg_finished {
        let input = c.rect(26.0, 632.0, 338.0, 64.0);
        pages::text_area(
            ui,
            c,
            &p,
            input,
            &mut st.hg_summary,
            "写一句小结：做了几题、卡在哪…",
            11.0,
        );
        // 本轮已专注时长 + （已连接时）练习关联反馈
        let focused = fmt_mmss(st.hg_total - st.hg_left);
        let (footer, color) = match st.practice_result_line() {
            Some(line) => (format!("{line} · {}", focused), SKY),
            None => (format!("本轮已专注 {focused} · 计入今日专注时长"), MUTED),
        };
        text(
            &p,
            c.pt(28.0, 710.0),
            Align2::LEFT_CENTER,
            &footer,
            c.px(9.5),
            color,
        );
    } else {
        widgets::paragraph(
            &p,
            c.rect(28.0, 636.0, 336.0, 52.0),
            demo::HOURGLASS_SUMMARY_HINT,
            c.px(10.5),
            MUTED,
            c.px(18.0),
        );
        text(
            &p,
            c.pt(28.0, 710.0),
            Align2::LEFT_CENTER,
            "中途退出会先问：保存草稿并退出？",
            c.px(9.5),
            DIM,
        );
    }

    // 底部说明
    text(
        &p,
        c.pt(195.0, 770.0),
        Align2::CENTER_CENTER,
        "· 屏幕常亮 · 无动效 · 星点归零 ·",
        c.px(9.0),
        with_alpha(DIM, 200),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mmss_formats_minutes_and_seconds() {
        assert_eq!(fmt_mmss(252.0), "04:12");
        assert_eq!(fmt_mmss(1100.0), "18:20");
        assert_eq!(fmt_mmss(0.0), "00:00");
        assert_eq!(fmt_mmss(-5.0), "00:00");
        assert_eq!(fmt_mmss(59.6), "01:00");
    }

    #[test]
    fn form_labels_are_chinese() {
        assert_eq!(form_label("choice"), "选择");
        assert_eq!(form_label("fill_blank"), "填空");
        assert_eq!(form_label("solution"), "解答");
        assert_eq!(form_label("experiment"), "实验");
        assert_eq!(form_label("other"), "练习");
    }
}
