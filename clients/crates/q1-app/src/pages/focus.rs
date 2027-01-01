//! M-08 刷题模式（专注态）与 M-09 冒险沙漏 · 计时器（专注态）。
//!
//! 专注态：无 tabbar、无悬浮球、无星点、无装饰动效；全屏唯一金色为进度线 / 计时环上的 3px 金点。

use egui::{Align2, Color32, Painter, Sense, Stroke, StrokeKind, Ui};

use crate::canvas::Canvas;
use crate::demo;
use crate::pages::{self, confirm_dialog};
use crate::state::{AppState, Screen};
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 秒 → mm:ss。
pub fn fmt_mmss(secs: f32) -> String {
    let s = secs.max(0.0).round() as u32;
    format!("{:02}:{:02}", s / 60, s % 60)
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
        let resp = ui.interact(rect, ui.scope_id().with(("quiz-option", i)), Sense::click());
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

    // 底部说明
    text(
        &p,
        c.pt(195.0, 818.0),
        Align2::CENTER_CENTER,
        "导航已收起 · 星点归零 · 无动效 · 屏幕常亮",
        c.px(8.8),
        with_alpha(DIM, 200),
    );

    // 交卷确认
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

    // 当前任务
    widgets::paragraph(
        &p,
        c.rect(34.0, 478.0, 322.0, 44.0),
        demo::HOURGLASS_TASK,
        c.px(10.5),
        MUTED,
        c.px(17.0),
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
            st.hg_running = false;
            st.hg_finished = true;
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
        text(
            &p,
            c.pt(28.0, 710.0),
            Align2::LEFT_CENTER,
            format!(
                "本轮已专注 {} · 计入今日专注时长",
                fmt_mmss(st.hg_total - st.hg_left)
            ),
            c.px(9.5),
            MUTED,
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

    let _ = (DANGER, OK, INK2, GOLD);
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
}
