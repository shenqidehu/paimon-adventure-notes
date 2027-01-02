//! D-18 全屏做题区：无侧栏 / 顶栏 / 状态行的专注模式。
//!
//! - 从 D-08 批阅台「全屏做题」进入；Esc 退出回批阅台（交卷确认弹窗打开时 Esc 先关弹窗）。
//! - 真实：`POST /practice/sessions {mode:"warmup",count:5}` → `GET /practice/sessions/{id}` →
//!   `POST /practice/sessions/{id}/answers` → `POST /practice/sessions/{id}/finish {echo_wrong:false}`（幂等）；
//!   未连接 / 创建失败（如 409 PRACTICE_INSUFFICIENT_QUESTIONS 不足 5 题）回演示题并提示原因。
//! - 左侧题号条 / 顶部计时 / 右侧计时侧栏（Tab 折叠）/ 底部动作条 / 交卷确认弹窗（`desktop-d18-confirm`）。

use egui::{Align2, Color32, Key, Modifiers, Sense, Stroke, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, LOGICAL_H, LOGICAL_W};
use crate::ui::views;

const COL_X: f32 = 120.0;
const COL_W: f32 = 760.0;
const SIDE_X: f32 = 1010.0;
const SIDE_W: f32 = 360.0;
const LIMIT_SECS: f32 = 2700.0;

/// 宽屏时整块 1440 基准布局的水平居中偏移（1440 宽时 0）。
fn ox(c: &Canvas) -> f32 {
    ((c.vw - LOGICAL_W) * 0.5).max(0.0)
}

/// 高屏时整块 900 基准布局的垂直居中偏移（900 高时 0）。
fn oy(c: &Canvas) -> f32 {
    ((c.vh - LOGICAL_H) * 0.5).max(0.0)
}

/// 做题列左边界（随画布宽居中；1440 宽时 120）。
fn col_x(c: &Canvas) -> f32 {
    ox(c) + COL_X
}

/// 右侧计时侧栏左边界（随画布宽居中；1440 宽时 1010）。
fn side_x(c: &Canvas) -> f32 {
    ox(c) + SIDE_X
}

/// 绘制 D-18。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    handle_keys(ui, st);
    draw_topbar(ui, c, st);
    if let Some(sum) = st.exam.summary.clone() {
        draw_summary(ui, c, st, &sum);
        return;
    }
    if st.exam.loading {
        let p = ui.painter().clone();
        text(
            &p,
            c.pt(c.vw * 0.5, oy(c) + 420.0),
            Align2::CENTER_CENTER,
            "正在创建热身小练会话…",
            c.px(16.0),
            INK2,
        );
        text(
            &p,
            c.pt(c.vw * 0.5, oy(c) + 448.0),
            Align2::CENTER_CENTER,
            "POST /practice/sessions {mode:\"warmup\", count:5} → GET /practice/sessions/{id}",
            c.px(10.5),
            DIM,
        );
        return;
    }
    if st.exam.questions.is_empty() {
        let p = ui.painter().clone();
        text(
            &p,
            c.pt(c.vw * 0.5, oy(c) + 420.0),
            Align2::CENTER_CENTER,
            "没有可做的题：退出后重试，或检查服务端题量。",
            c.px(15.0),
            MUTED,
        );
        if kit::btn(
            ui,
            c,
            c.vw * 0.5 - 60.0,
            oy(c) + 460.0,
            120.0,
            34.0,
            "返回批阅台",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        ) {
            st.exit_exam();
        }
        return;
    }
    draw_question(ui, c, st);
    if st.exam.side_open {
        draw_side(ui, c, st);
    }
    draw_bottom(ui, c, st);
    if st.exam.confirm {
        draw_confirm(ui, c, st);
    }
    if st.exam.exit_confirm {
        draw_exit_confirm(ui, c, st);
    }
}

fn handle_keys(ui: &mut Ui, st: &mut DesktopState) {
    if ui.ctx().egui_wants_keyboard_input() {
        return;
    }
    let (left, right, m, enter, tab) = ui.input_mut(|i| {
        (
            i.consume_key(Modifiers::NONE, Key::ArrowLeft),
            i.consume_key(Modifiers::NONE, Key::ArrowRight),
            i.consume_key(Modifiers::NONE, Key::M),
            i.consume_key(Modifiers::NONE, Key::Enter),
            i.consume_key(Modifiers::NONE, Key::Tab),
        )
    });
    if st.exam.confirm {
        if enter {
            st.exam_confirm_finish();
        }
        return;
    }
    if st.exam.exit_confirm {
        if enter {
            st.confirm_exit_exam();
        }
        return;
    }
    if st.exam.summary.is_some() || !st.exam.active {
        return;
    }
    if left {
        st.exam_prev();
    }
    if right {
        st.exam_next();
    }
    if m {
        st.exam_toggle_mark();
    }
    if enter {
        st.exam_request_finish();
    }
    if tab {
        st.exam.side_open = !st.exam.side_open;
    }
}

fn q_state(st: &DesktopState, i: usize) -> (bool, bool, bool) {
    let q = st.exam.questions.get(i);
    let answered = q.is_some_and(|q| {
        st.exam
            .answers
            .iter()
            .find(|a| a.question_id == q.id)
            .is_some_and(|a| a.submitted && !a.answer.trim().is_empty())
    });
    let marked = st.exam.marked.get(i).copied().unwrap_or(false);
    (answered, marked, i == st.exam.index)
}

fn draw_topbar(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    p.rect_filled(
        c.rect(0.0, 0.0, c.vw, 72.0),
        0.0,
        Color32::from_rgba_unmultiplied(6, 11, 30, 200),
    );
    kit::hline(&p, c, 0.0, c.vw, 72.0, with_alpha(LINE, 200));
    if kit::btn(
        ui,
        c,
        24.0,
        20.0,
        126.0,
        32.0,
        "退出全屏 · Esc",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exit_exam();
    }
    // 题号条
    let n = st.exam.questions.len();
    let mut x = 166.0;
    for i in 0..n.min(14) {
        let (answered, marked, current) = q_state(st, i);
        let r = c.rect(x, 19.0, 34.0, 34.0);
        let resp = ui.interact(r, ui.scope_id().with(("exam-num", i)), Sense::click());
        let (col, fill) = if current {
            (GOLD, with_alpha(GOLD, 28))
        } else if marked && !answered {
            (WARN, with_alpha(WARN, 20))
        } else if answered {
            (OK, with_alpha(OK, 20))
        } else {
            (MUTED, Color32::from_rgba_unmultiplied(10, 18, 42, 160))
        };
        p.rect_filled(r, q1_ui::theme::cr(7.0), fill);
        if current || answered || marked {
            p.rect_stroke(
                r,
                q1_ui::theme::cr(7.0),
                Stroke::new(1.2, col),
                egui::StrokeKind::Inside,
            );
        } else {
            kit::dashed_rect(
                &p,
                r,
                with_alpha(MUTED, 140),
                c.px(1.0),
                c.px(3.0),
                c.px(3.0),
            );
        }
        text(
            &p,
            r.center(),
            Align2::CENTER_CENTER,
            format!("{}", i + 1),
            c.px(11.5),
            col,
        );
        if resp.clicked() {
            st.exam_goto(i);
        }
        x += 40.0;
    }
    // 右侧：计时 + Tab 提示
    let clock = format!("{} / 45:00", views::mmss(st.exam.elapsed));
    widgets::text_mono(
        &p,
        c.pt(c.inner_x1() - 154.0, 36.0),
        Align2::RIGHT_CENTER,
        &clock,
        c.px(14.0),
        INK,
    );
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 144.0,
        22.0,
        144.0,
        28.0,
        if st.exam.side_open {
            "Tab 折叠计时侧栏"
        } else {
            "Tab 展开计时侧栏"
        },
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exam.side_open = !st.exam.side_open;
    }
}

fn draw_question(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let idx = st.exam.index.min(st.exam.questions.len().saturating_sub(1));
    let q = st.exam.questions[idx].clone();
    let ans = st.exam.answers.get(idx).cloned().unwrap_or_default();
    let marked = st.exam.marked.get(idx).copied().unwrap_or(false);
    let n = st.exam.questions.len();
    let mut y = 100.0 + oy(c);
    // pills 行
    let mut px = col_x(c);
    let subj = crate::ui::remote::subject_zh(&q.subject);
    let kp = q.knowledge_points.first().cloned().unwrap_or_default();
    let label1 = if kp.is_empty() {
        subj.clone()
    } else {
        format!("{subj} · {kp}")
    };
    px += kit::pill_at(
        &p,
        c,
        px,
        y,
        &label1,
        SKY,
        with_alpha(SKY, 14),
        Some(with_alpha(SKY, 80)),
        9.0,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        y,
        &format!("第 {} / {} 题", idx + 1, n),
        INK2,
        with_alpha(PANEL2, 190),
        Some(with_alpha(LINE, 180)),
        9.0,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        y,
        &format!(
            "{} · {}",
            views::form_zh(&q.form),
            views::difficulty_zh(&q.difficulty)
        ),
        GOLD,
        with_alpha(GOLD, 16),
        Some(with_alpha(GOLD, 90)),
        9.0,
    ) + 5.0;
    if marked {
        let _ = kit::pill_at(
            &p,
            c,
            px,
            y,
            "已标记存疑 · M",
            WARN,
            with_alpha(WARN, 18),
            Some(with_alpha(WARN, 100)),
            9.0,
        );
    }
    text(
        &p,
        c.pt(col_x(c) + COL_W, y),
        Align2::RIGHT_CENTER,
        "无侧栏导航 · 无标题栏 · 做题列最大宽 760",
        c.px(9.0),
        DIM,
    );
    if let Some(e) = st.exam.error.clone() {
        text(
            &p,
            c.pt(col_x(c), y + 22.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&format!("离线示例题：{e}"), 76),
            c.px(9.5),
            WARN,
        );
        y += 18.0;
    }
    y += 34.0;
    // 题干
    let stem_h = kit::para(&p, c, col_x(c), y, COL_W, &q.stem_text, 15.0, INK, 27.0);
    y += stem_h + 14.0;
    // 选项（选择题）
    let mut draft = st.exam.draft.clone();
    if !q.options.is_empty() {
        for (key, content) in q.options.iter().take(5) {
            let r = c.rect(col_x(c), y, COL_W, 34.0);
            let resp = ui.interact(r, ui.scope_id().with(("exam-opt", key)), Sense::click());
            let active = draft.trim() == key.as_str();
            p.rect(
                r,
                q1_ui::theme::cr(8.0),
                if active {
                    with_alpha(GOLD, 20)
                } else if resp.hovered() {
                    with_alpha(SKY, 12)
                } else {
                    with_alpha(PANEL2, 150)
                },
                Stroke::new(
                    1.0,
                    if active {
                        with_alpha(GOLD, 140)
                    } else {
                        with_alpha(LINE, 160)
                    },
                ),
                egui::StrokeKind::Inside,
            );
            text(
                &p,
                c.pt(col_x(c) + 14.0, y + 17.0),
                Align2::LEFT_CENTER,
                key,
                c.px(12.0),
                if active { GOLD } else { SKY },
            );
            text(
                &p,
                c.pt(col_x(c) + 40.0, y + 17.0),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(content, 60),
                c.px(12.0),
                if active { INK } else { INK2 },
            );
            if resp.clicked() {
                draft = key.clone();
            }
            y += 38.0;
        }
        y += 6.0;
    }
    // 作答草稿
    text(
        &p,
        c.pt(col_x(c), y),
        Align2::LEFT_CENTER,
        "作答草稿 · 已存本机（切题自动保存 · 交卷前不判对错）",
        c.px(9.5),
        DIM,
    );
    text(
        &p,
        c.pt(col_x(c) + COL_W, y),
        Align2::RIGHT_CENTER,
        format!("本题 {}", views::mmss(st.exam.elapsed)),
        c.px(9.0),
        DIM,
    );
    y += 10.0;
    let area_h = 132.0f32.min(760.0 + oy(c) - y - 56.0 + 70.0).max(90.0);
    let _ = kit::text_area(
        ui,
        c,
        col_x(c),
        y,
        COL_W,
        area_h,
        &mut draft,
        "在此写答案或草稿（切题自动保存）",
        12.0,
        true,
        4000,
    );
    y += area_h + 12.0;
    // 提交本题 + 状态
    let submitted = ans.submitted && !ans.answer.trim().is_empty();
    if submitted {
        let verdict = match ans.is_correct {
            Some(true) => "已提交 · 自动判分：✓ 正确".to_owned(),
            Some(false) => "已提交 · 自动判分：✗ 错误".to_owned(),
            None => {
                if st.exam.real {
                    "已提交 · 主观题不自动判分（is_correct=null）".to_owned()
                } else {
                    "已记录（离线示例）· 未连接服务端不判分".to_owned()
                }
            }
        };
        text(
            &p,
            c.pt(col_x(c), y + 12.0),
            Align2::LEFT_CENTER,
            verdict,
            c.px(10.5),
            if ans.is_correct == Some(false) {
                DANGER
            } else {
                OK
            },
        );
    } else if marked {
        text(
            &p,
            c.pt(col_x(c), y + 12.0),
            Align2::LEFT_CENTER,
            "本题已标记存疑：可先跳过，交卷前可再回来",
            c.px(10.5),
            WARN,
        );
    }
    if kit::btn(
        ui,
        c,
        col_x(c) + COL_W - 116.0,
        y,
        116.0,
        30.0,
        "提交本题作答",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exam.draft = draft.clone();
        st.exam_submit_current();
    }
    if !st.exam.summary.is_some() {
        st.exam.draft = draft;
    }
}

fn draw_side(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let mut y = 86.0 + oy(c);
    let sx = side_x(c);
    // 卡 1：本轮计时
    kit::panel_dense(&p, c.rect(sx, y, SIDE_W, 102.0), 14.0);
    text(
        &p,
        c.pt(sx + 16.0, y + 20.0),
        Align2::LEFT_CENTER,
        "本轮计时",
        c.px(10.0),
        DIM,
    );
    if kit::btn(
        ui,
        c,
        sx + SIDE_W - 88.0,
        y + 8.0,
        76.0,
        24.0,
        "折叠 · Tab",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exam.side_open = false;
    }
    widgets::text_mono(
        &p,
        c.pt(sx + 16.0, y + 48.0),
        Align2::LEFT_CENTER,
        views::mmss(st.exam.elapsed),
        c.px(28.0),
        INK,
    );
    text(
        &p,
        c.pt(sx + 16.0, y + 72.0),
        Align2::LEFT_CENTER,
        format!(
            "已用 {} / 45:00 · 共 {} 题",
            views::mmss(st.exam.elapsed),
            st.exam.questions.len()
        ),
        c.px(9.0),
        DIM,
    );
    kit::bar(
        &p,
        c,
        sx + 16.0,
        y + 86.0,
        SIDE_W - 32.0,
        4.0,
        st.exam.elapsed / LIMIT_SECS,
        GOLD,
    );
    y += 114.0;
    // 卡 2：题号
    let n = st.exam.questions.len();
    let h2 = 96.0 + n.div_ceil(6) as f32 * 34.0;
    kit::panel_dense(&p, c.rect(sx, y, SIDE_W, h2), 14.0);
    text(
        &p,
        c.pt(sx + 16.0, y + 20.0),
        Align2::LEFT_CENTER,
        format!("题号 · {n} 题"),
        c.px(10.0),
        DIM,
    );
    let mut gx = sx + 16.0;
    let mut gy = y + 34.0;
    for i in 0..n {
        let (answered, marked, current) = q_state(st, i);
        let col = if current {
            GOLD
        } else if marked && !answered {
            WARN
        } else if answered {
            OK
        } else {
            MUTED
        };
        let r = c.rect(gx, gy, 30.0, 28.0);
        let resp = ui.interact(r, ui.scope_id().with(("exam-side-num", i)), Sense::click());
        p.rect_filled(
            r,
            q1_ui::theme::cr(6.0),
            if current {
                with_alpha(GOLD, 22)
            } else {
                with_alpha(PANEL2, 160)
            },
        );
        if current || answered || marked {
            p.rect_stroke(
                r,
                q1_ui::theme::cr(6.0),
                Stroke::new(1.0, col),
                egui::StrokeKind::Inside,
            );
        } else {
            kit::dashed_rect(
                &p,
                r,
                with_alpha(MUTED, 130),
                c.px(1.0),
                c.px(3.0),
                c.px(3.0),
            );
        }
        text(
            &p,
            r.center(),
            Align2::CENTER_CENTER,
            format!("{}", i + 1),
            c.px(10.5),
            col,
        );
        if resp.clicked() {
            st.exam_goto(i);
        }
        gx += 54.0;
        if (i + 1) % 6 == 0 {
            gx = sx + 16.0;
            gy += 34.0;
        }
    }
    y += h2 + 12.0;
    // 卡 3：快捷键
    kit::panel_dense(&p, c.rect(sx, y, SIDE_W, 110.0), 14.0);
    text(
        &p,
        c.pt(sx + 16.0, y + 20.0),
        Align2::LEFT_CENTER,
        "快捷键",
        c.px(10.0),
        DIM,
    );
    for (i, line) in [
        "← / →  上一题 / 下一题",
        "M  标记存疑（再按取消）",
        "Enter  交卷（弹确认）",
        "Tab  折叠计时侧栏　Esc  退出全屏",
    ]
    .iter()
    .enumerate()
    {
        widgets::text_mono(
            &p,
            c.pt(sx + 16.0, y + 42.0 + i as f32 * 17.0),
            Align2::LEFT_CENTER,
            *line,
            c.px(9.0),
            INK2,
        );
    }
}

fn draw_bottom(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let by = 828.0 + oy(c);
    let cx = col_x(c);
    if kit::btn(
        ui,
        c,
        cx,
        by,
        104.0,
        34.0,
        "‹ 上一题",
        ButtonKind::Ghost,
        reduce,
        st.exam.index > 0,
    ) {
        st.exam_prev();
    }
    if kit::btn(
        ui,
        c,
        cx + 250.0,
        by,
        158.0,
        34.0,
        "标记 / 取消存疑 · M",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exam_toggle_mark();
    }
    if kit::btn(
        ui,
        c,
        cx + 418.0,
        by,
        118.0,
        34.0,
        "交卷 · Enter",
        ButtonKind::GoldOutline,
        reduce,
        !st.exam.finishing,
    ) {
        st.exam_request_finish();
    }
    if kit::btn(
        ui,
        c,
        cx + COL_W - 104.0,
        by,
        104.0,
        34.0,
        "下一题 ›",
        ButtonKind::Ghost,
        reduce,
        st.exam.index + 1 < st.exam.questions.len(),
    ) {
        st.exam_next();
    }
    text(
        &p,
        c.pt(c.vw * 0.5, oy(c) + 884.0),
        Align2::CENTER_CENTER,
        "← / → 上一题 / 下一题　　M 标记存疑　　Enter 交卷　　Tab 折叠计时侧栏　　Esc 退出全屏",
        c.px(9.5),
        DIM,
    );
}

fn join_nums(nums: &[usize]) -> String {
    nums.iter()
        .map(|n| n.to_string())
        .collect::<Vec<_>>()
        .join("、")
}

fn draw_confirm(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    p.rect_filled(
        c.bounds(),
        0.0,
        Color32::from_rgba_unmultiplied(2, 6, 20, 188),
    );
    let _ = ui.interact(
        c.bounds(),
        ui.scope_id().with("exam-confirm-scrim"),
        Sense::click(),
    );
    let w = 580.0;
    let h = 300.0;
    let x = (c.vw - w) * 0.5;
    let y = (c.vh - h) * 0.5;
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        16.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(GOLD, 120)),
    );
    let (answered, marked, unanswered) = st.exam_counts();
    let n = st.exam.questions.len();
    kit::text_bold(
        &p,
        c.pt(x + 24.0, y + 32.0),
        Align2::LEFT_CENTER,
        "交卷确认",
        c.px(17.0),
        INK,
    );
    text(
        &p,
        c.pt(x + 24.0, y + 56.0),
        Align2::LEFT_CENTER,
        format!(
            "第 {} / {} 题 · 已用 {} / 45:00",
            st.exam.index.min(n.saturating_sub(1)) + 1,
            n,
            views::mmss(st.exam.elapsed)
        ),
        c.px(10.0),
        DIM,
    );
    let mut parts: Vec<String> = Vec::new();
    if !marked.is_empty() {
        parts.push(format!(
            "{} 题存疑（第 {} 题）",
            marked.len(),
            join_nums(&marked)
        ));
    }
    if !unanswered.is_empty() {
        parts.push(format!(
            "{} 题未作答（第 {} 题）",
            unanswered.len(),
            join_nums(&unanswered)
        ));
    }
    let line = if parts.is_empty() {
        "所有题已作答。仍交卷？".to_owned()
    } else {
        format!("还有 {}。仍交卷？", parts.join("、"))
    };
    kit::text_bold(
        &p,
        c.pt(x + 24.0, y + 84.0),
        Align2::LEFT_CENTER,
        line,
        c.px(12.5),
        INK,
    );
    let mut px = x + 24.0;
    if !marked.is_empty() {
        px += kit::pill_at(
            &p,
            c,
            px,
            y + 110.0,
            &format!("存疑 · 第 {} 题", join_nums(&marked)),
            WARN,
            with_alpha(WARN, 18),
            Some(with_alpha(WARN, 100)),
            9.0,
        ) + 5.0;
    }
    if !unanswered.is_empty() {
        px += kit::pill_at(
            &p,
            c,
            px,
            y + 110.0,
            &format!("未答 · 第 {} 题", join_nums(&unanswered)),
            SKY,
            with_alpha(SKY, 12),
            Some(with_alpha(SKY, 80)),
            9.0,
        ) + 5.0;
    }
    px += kit::pill_at(
        &p,
        c,
        px,
        y + 110.0,
        &format!("已答 · {answered} 题"),
        OK,
        with_alpha(OK, 14),
        Some(with_alpha(OK, 80)),
        9.0,
    ) + 5.0;
    let _ = kit::pill_at(
        &p,
        c,
        px,
        y + 110.0,
        &format!("已标记存疑 {} 题", marked.len()),
        MUTED,
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 170)),
        9.0,
    );
    kit::note_line(
        &p,
        c,
        x + 24.0,
        y + 132.0,
        w - 48.0,
        46.0,
        "交卷后按作答汇总对错 / 得分 / 用时（POST /practice/sessions/{id}/finish，幂等），并生成批阅笺；作答与计时已存本机草稿。",
        NoteKind::Info,
        9.5,
    );
    let by = y + h - 52.0;
    let primary = if st.exam.finishing {
        "交卷中…"
    } else {
        "仍要交卷"
    };
    let pw = 112.0;
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw,
        by,
        pw,
        34.0,
        primary,
        ButtonKind::Primary,
        reduce,
        !st.exam.finishing,
    ) {
        st.exam_confirm_finish();
    }
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw - 8.0 - 100.0,
        by,
        100.0,
        34.0,
        "继续作答",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exam_cancel_finish();
    }
}

fn draw_summary(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, s: &views::ExamSummaryView) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let w = 600.0;
    let h = 330.0;
    let x = (c.vw - w) * 0.5;
    let y = 236.0 + oy(c);
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        18.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(GOLD, 110)),
    );
    kit::text_bold(
        &p,
        c.pt(x + 26.0, y + 36.0),
        Align2::LEFT_CENTER,
        "已交卷 · 热身小练",
        c.px(18.0),
        INK,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + w - 26.0 - 96.0,
        y + 36.0,
        if st.exam.real {
            "真实会话"
        } else {
            "离线示例题"
        },
        if st.exam.real { OK } else { MUTED },
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 170)),
        9.0,
    );
    if st.exam.real {
        let score = format!(
            "{} / {}",
            views::fmt_num(s.score),
            views::fmt_num(s.max_score)
        );
        widgets::text_mono(
            &p,
            c.pt(x + 26.0, y + 88.0),
            Align2::LEFT_CENTER,
            &score,
            c.px(30.0),
            GOLD,
        );
        text(
            &p,
            c.pt(x + 26.0 + 150.0, y + 96.0),
            Align2::LEFT_CENTER,
            "得分 / 满分（每题 1 分）",
            c.px(10.0),
            DIM,
        );
    } else {
        widgets::text_mono(
            &p,
            c.pt(x + 26.0, y + 88.0),
            Align2::LEFT_CENTER,
            "—（未判分）",
            c.px(24.0),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 26.0 + 200.0, y + 96.0),
            Align2::LEFT_CENTER,
            "离线示例题不判分：连接服务端后交卷返回对错 / 得分 / 用时",
            c.px(9.5),
            DIM,
        );
    }
    let rows: [(&str, String); 4] = [
        (
            "总题 / 已答 / 未答",
            format!("{} / {} / {}", s.total, s.answered, s.unanswered),
        ),
        (
            "对 / 错 / 待定",
            format!("{} / {} / {}", s.correct, s.wrong, s.pending),
        ),
        ("用时", views::mmss(s.duration_seconds as f32)),
        (
            "交卷幂等",
            "重复交卷返回同一份汇总；echo_wrong=false（不写回响）".to_owned(),
        ),
    ];
    let mut y2 = y + 132.0;
    for (k, v) in rows {
        text(
            &p,
            c.pt(x + 26.0, y2),
            Align2::LEFT_CENTER,
            k,
            c.px(9.5),
            DIM,
        );
        text(
            &p,
            c.pt(x + 150.0, y2),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&v, 40),
            c.px(10.5),
            INK2,
        );
        y2 += 24.0;
    }
    kit::note_line(
        &p,
        c,
        x + 26.0,
        y + 250.0,
        w - 52.0,
        30.0,
        "交卷后按作答汇总对错 / 得分 / 用时；可在批阅台继续阅卷与逐点核对。",
        NoteKind::Info,
        9.0,
    );
    if kit::btn(
        ui,
        c,
        x + w - 26.0 - 112.0,
        y + h - 48.0,
        112.0,
        32.0,
        "再来一组",
        ButtonKind::Primary,
        reduce,
        true,
    ) {
        st.exam_again();
    }
    if kit::btn(
        ui,
        c,
        x + w - 26.0 - 112.0 - 8.0 - 112.0,
        y + h - 48.0,
        112.0,
        32.0,
        "返回批阅台",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.exit_exam();
    }
    let _ = Sense::click();
}

fn draw_exit_confirm(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    p.rect_filled(
        c.bounds(),
        0.0,
        Color32::from_rgba_unmultiplied(2, 6, 20, 188),
    );
    let w = 560.0;
    let h = 280.0;
    let x = (c.vw - w) * 0.5;
    let y = (c.vh - h) * 0.5;
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        16.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(GOLD, 120)),
    );
    kit::text_bold(
        &p,
        c.pt(x + 24.0, y + 32.0),
        Align2::LEFT_CENTER,
        "退出全屏做题区？",
        c.px(16.0),
        INK,
    );
    let keep = st.exam.real && !st.exam.session_id.is_empty();
    let (answered, _marked, unanswered) = st.exam_counts();
    let body = if keep {
        format!(
            "当前练习尚未交卷：已提交 {answered} 题，{} 题未作答。退出后本次会话保留为进行中，已提交的作答保存在服务端；下次从批阅台再次进入可继续作答。",
            unanswered.len()
        )
    } else {
        format!(
            "当前练习尚未交卷：已提交 {answered} 题，{} 题未作答。本次为离线示例题，退出后本次作答不会保存。",
            unanswered.len()
        )
    };
    widgets::paragraph(
        &p,
        c.rect(x + 24.0, y + 58.0, w - 48.0, 80.0),
        &body,
        c.px(11.0),
        INK2,
        c.px(18.0),
    );
    kit::note_line(
        &p,
        c,
        x + 24.0,
        y + 150.0,
        w - 48.0,
        42.0,
        "继续作答将回到当前题目；退出不会交卷，也不会清空服务端已保存的作答。",
        NoteKind::Info,
        9.0,
    );
    let by = y + h - 52.0;
    let primary = if keep {
        "退出并保留会话"
    } else {
        "仍要退出"
    };
    let pw = 136.0;
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw,
        by,
        pw,
        34.0,
        primary,
        ButtonKind::Primary,
        reduce,
        true,
    ) {
        st.confirm_exit_exam();
    }
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw - 8.0 - 100.0,
        by,
        100.0,
        34.0,
        "继续作答",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.cancel_exit_exam();
    }
}

#[cfg(test)]
mod layout_tests {
    use super::*;
    use egui::pos2;

    fn cv(vw: f32, vh: f32) -> Canvas {
        Canvas {
            origin: pos2(0.0, 0.0),
            scale: 1.0,
            vw,
            vh,
        }
    }

    #[test]
    fn layout_stays_centered_on_wide_and_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((ox(&base) - 0.0).abs() < 1e-3);
        assert!((oy(&base) - 0.0).abs() < 1e-3);
        assert!((col_x(&base) - 120.0).abs() < 1e-3);
        assert!((side_x(&base) - 1010.0).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((ox(&wide) - 80.0).abs() < 1e-3);
        assert!((oy(&wide) - 0.0).abs() < 1e-3);
        assert!((col_x(&wide) - 200.0).abs() < 1e-3);
        assert!((side_x(&wide) - 1090.0).abs() < 1e-3);
        // 整块 1440 基准布局在宽屏水平居中：右侧留白 = ox + 原 70。
        let right = wide.vw - (side_x(&wide) + SIDE_W);
        assert!((right - (ox(&wide) + 70.0)).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((oy(&tall) - 90.0).abs() < 1e-3);
        assert!((col_x(&tall) - 120.0).abs() < 1e-3);
        assert!((side_x(&tall) - 1010.0).abs() < 1e-3);
    }
}
