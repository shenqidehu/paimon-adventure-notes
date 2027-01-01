//! M-11 热身小练（P1）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m11.png`（做题中，复用 M-08 专注外壳）与
//! `mobile-m11-summary.png`（小结：正确率环 + 逐题 + 错题卡 + 加入回响）。
//!
//! - **在线真实分支**：复用 `AppState::practice`（`POST /practice/sessions {mode:"warmup",count:5}`
//!   → 作答 `POST .../answers` → 交卷 `POST .../finish {echo_wrong:false}`），小结显示服务端汇总
//!   （正确 / 错误 / 待定 / 未答 / 用时）。错题 = `is_correct == false` 的题；「加入回响」逐题
//!   `POST /echo/items`（幂等）。服务端练习接口不下发正确答案与解析 → 错题卡只显示「你答」。
//! - **离线 / 降级分支**（未连接，或服务端 409 `PRACTICE_INSUFFICIENT_QUESTIONS`）：自编演示题组
//!   `demo::WARMUP_QUESTIONS` 5 题，本地判分与自编解析；「加入回响」只做本地记录（不联网）。
//! - M-08（`Q1_SCREEN=focus`）行为保持不变；本页与它共用 practice 状态机与 `quiz_*` 输入状态。

use egui::{Align2, Color32, Painter, Ui};
use serde_json::Value;

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::demo::{self, WarmupDemoQuestion};
use crate::pages::{self, confirm_dialog, focus::fmt_mmss};
use crate::remote::{RemotePracticeAnswer, RemotePracticeQuestion};
use crate::state::{AppState, Screen};
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 绘制 M-11（按当前状态分派：真实小结 / 真实做题 / 加载 / 演示小结 / 演示做题）。
pub fn draw_warmup(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    if st.practice.finished.is_some() {
        draw_summary_real(ui, c, st);
    } else if st.practice.is_real() {
        draw_real(ui, c, st);
    } else if st.practice.loading {
        draw_loading(ui, c, st);
    } else if st.warmup.demo_finished {
        draw_summary_demo(ui, c, st);
    } else {
        draw_demo(ui, c, st);
    }
}

/// 专注态顶栏「退出」文字按钮：返回是否点击。
fn quit_hit(ui: &mut Ui, c: &Canvas, p: &Painter) -> bool {
    pages::text_action(
        ui,
        c,
        p,
        c.rect(10.0, 36.0, 62.0, 34.0),
        "退出",
        15.5,
        INK2,
        0,
        true,
        ("warmup-quit", 0),
    )
}

/// 专注态顶栏（中间标题 / 右侧用时）+ 进度线 + 金点（「退出」按钮由 `quit_hit` 单独绘制）。
fn focus_header(c: &Canvas, p: &Painter, title: &str, elapsed: f32, frac: f32) {
    widgets::text_mono(
        p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        title,
        c.px(13.0),
        INK2,
    );
    widgets::text_mono(
        p,
        c.pt(374.0, 54.0),
        Align2::RIGHT_CENTER,
        fmt_mmss(elapsed),
        c.px(15.0),
        INK,
    );
    widgets::progress_line(p, c.rect(18.0, 88.0, 354.0, 2.0), frac, Some(GOLD));
}

/// 题目标签行：基础题（sky）/ 学科 · 知识点 / 限时 8:00 / 右「不计入掌握度」。
fn draw_tag_row(p: &Painter, c: &Canvas, first: &str, second: &str, note: &str) {
    let mut x = 16.0;
    let mut place = |label: &str, fg: Color32, bg: Color32, border: Color32| {
        let w = pages::pill_w(label, 9.5, 18.0);
        widgets::pill(
            p,
            c.rect(x, 98.0, w, 24.0),
            label,
            fg,
            bg,
            Some(border),
            c.px(9.5),
        );
        x += w + 6.0;
    };
    place(first, SKY, with_alpha(SKY, 24), with_alpha(SKY, 100));
    place(second, MUTED, PANEL2, LINE);
    place("限时 8:00", MUTED, PANEL2, LINE);
    let w = pages::pill_w(note, 9.5, 18.0);
    widgets::pill(
        p,
        c.rect(374.0 - w, 98.0, w, 24.0),
        note,
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
}

/// 自绘选项（全宽卡片：左字母 + 内容；选中天蓝描边）。返回是否点击。
#[allow(clippy::too_many_arguments)]
fn draw_option(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    key: &str,
    content: &str,
    selected: bool,
    size: f32,
    id: (&str, usize),
) -> bool {
    let rect = c.rect(x, y, w, h);
    let resp = ui.interact(rect, ui.scope_id().with(id), egui::Sense::click());
    let (fill, border) = if selected {
        (with_alpha(SKY, 30), SKY)
    } else if resp.hovered() {
        (with_alpha(PANEL2, 240), with_alpha(SKY, 110))
    } else {
        (Color32::from_rgba_unmultiplied(9, 17, 42, 205), LINE)
    };
    p.rect(
        rect,
        theme::cr(12.0),
        fill,
        egui::Stroke::new(if selected { 1.4 } else { 1.0 }, border),
        egui::StrokeKind::Inside,
    );
    text(
        p,
        c.pt(x + 14.0, y + h * 0.5),
        Align2::LEFT_CENTER,
        key,
        c.px(12.5),
        if selected { SKY } else { MUTED },
    );
    let clipped = clip_chars(content, 60);
    let lines = widgets::wrap_lines(p, &clipped, c.px(size), c.px(w - 48.0));
    let lh = size + 5.0;
    let total_h = lines.len() as f32 * lh;
    let mut ty = y + (h - total_h) * 0.5;
    for line in lines {
        text(
            p,
            c.pt(x + 36.0, ty + lh * 0.5),
            Align2::LEFT_CENTER,
            line,
            c.px(size),
            if selected { INK } else { INK2 },
        );
        ty += lh;
    }
    resp.clicked()
}

/// 正在准备练习（在线创建会话在途）。
fn draw_loading(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::focus_bg(&p, c);
    pages::status_bar_focus(&p, c);
    if quit_hit(ui, c, &p) {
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
        "正在准备热身小练…",
        c.px(15.0),
        INK,
    );
    pages::para_centered(
        &p,
        c,
        195.0,
        412.0,
        330.0,
        "向服务端请求随机基础题（5 题）· 不计入掌握度",
        10.0,
        MUTED,
        16.0,
    );
}

// ============================================================================
// 在线真实分支：做题中 / 真实小结
// ============================================================================

/// 真实练习：逐题作答（服务端题目），M-11 视觉。
fn draw_real(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::focus_bg(&p, c);
    pages::status_bar_focus(&p, c);
    let total = st.practice.total();
    let idx = st.practice.index.min(total.saturating_sub(1));
    let Some(q) = st.practice.questions.get(idx).cloned() else {
        st.goto(Screen::Home);
        return;
    };
    if quit_hit(ui, c, &p) {
        st.quiz_exit_confirm = true;
    }
    let frac = (idx + 1) as f32 / total.max(1) as f32;
    focus_header(
        c,
        &p,
        &format!("热身小练 · {} / {}", idx + 1, total),
        st.quiz_elapsed,
        frac,
    );

    // 标签行：难度（基础题 / 中档题 / …）+ 学科 · 知识点 + 限时 + 不计入掌握度
    let diff_label = match pages::difficulty_zh(&q.difficulty) {
        "—" => "基础题".to_owned(),
        other => format!("{other}题"),
    };
    let kp = q
        .knowledge_points
        .first()
        .map(|s| clip_chars(s, 8))
        .unwrap_or_else(|| pages::form_zh(&q.question_form).to_owned());
    let subject_tag = format!("{} · {}", pages::subject_zh(&q.subject), kp);
    draw_tag_row(&p, c, &diff_label, &subject_tag, "不计入掌握度");

    // 题干（按长度自适应字号；超长截断提示保留在末尾省略号）
    let stem_raw = q.stem.trim();
    let n_chars = stem_raw.chars().count();
    let (stem_size, stem_lh) = if n_chars <= 64 {
        (18.0, 32.0)
    } else if n_chars <= 100 {
        (16.5, 27.0)
    } else {
        (15.0, 24.0)
    };
    let stem = if stem_raw.is_empty() {
        "（题干为空）".to_owned()
    } else {
        clip_chars(stem_raw, 160)
    };
    let stem_h = pages::para(&p, c, 18.0, 138.0, 354.0, &stem, stem_size, INK, stem_lh);
    let mut y = 138.0 + stem_h + 12.0;

    // 选项（最多 4 个）或主观题提示
    if !q.options.is_empty() {
        for (i, (key, content)) in q.options.iter().take(4).enumerate() {
            if draw_option(
                ui,
                c,
                &p,
                18.0,
                y,
                354.0,
                46.0,
                key,
                content,
                st.quiz_choice == Some(i),
                12.5,
                ("warm-real-opt", i),
            ) {
                st.quiz_choice = Some(i);
            }
            y += 54.0;
        }
        if q.options.len() > 4 {
            text(
                &p,
                c.pt(195.0, y + 6.0),
                Align2::CENTER_CENTER,
                format!("仅显示前 4 个选项（共 {} 个）", q.options.len()),
                c.px(9.0),
                DIM,
            );
            y += 18.0;
        }
    } else {
        pages::para(
            &p,
            c,
            18.0,
            y,
            354.0,
            if q.question_form == "fill_blank" {
                "填空题：在下方作答区写出答案（客观题，服务端自动判分）。"
            } else {
                "主观题：在下方作答区写下关键步骤（服务端不自动判分，交卷后计入「待定」）。"
            },
            10.5,
            MUTED,
            16.0,
        );
        y += 34.0;
    }

    // 本题草稿卡（虚线感：浅描边 + 深底；选择题选填推导，填空 / 主观题必填）
    let draft_h = if q.options.is_empty() { 190.0 } else { 84.0 };
    let draft = c.rect(18.0, y, 354.0, draft_h);
    widgets::card(
        &p,
        draft,
        12.0,
        Color32::from_rgba_unmultiplied(9, 17, 42, 215),
        Some(with_alpha(LINE, 220)),
    );
    let choice_label = match st.quiz_choice {
        Some(i) => q
            .options
            .get(i)
            .map(|(k, _)| k.clone())
            .unwrap_or_else(|| format!("选项 {}", i + 1)),
        None => "未选".to_owned(),
    };
    let head = if q.options.is_empty() {
        format!(
            "本题作答 · 已写 {} 字",
            st.quiz_draft.trim().chars().count()
        )
    } else {
        format!("本题草稿 · 已存本机（选 {choice_label}）")
    };
    text(
        &p,
        c.pt(30.0, y + 18.0),
        Align2::LEFT_CENTER,
        &head,
        c.px(10.0),
        MUTED,
    );
    if st.quiz_marked {
        widgets::pill(
            &p,
            c.rect(272.0, y + 7.0, 52.0, 20.0),
            "存疑",
            WARN,
            with_alpha(WARN, 26),
            Some(with_alpha(WARN, 110)),
            c.px(9.0),
        );
    }
    widgets::text_mono(
        &p,
        c.pt(358.0, y + 18.0),
        Align2::RIGHT_CENTER,
        fmt_mmss(st.quiz_elapsed),
        c.px(9.5),
        MUTED,
    );
    pages::text_area(
        ui,
        c,
        &p,
        c.rect(28.0, y + 34.0, 334.0, draft_h - 44.0),
        &mut st.quiz_draft,
        if q.options.is_empty() {
            "作答区：写出答案 / 关键步骤（交卷前可改）"
        } else {
            "选填：补一句推导或关键步骤（不会就标存疑）"
        },
        11.0,
    );
    y += draft_h + 16.0;

    // 底部说明（真实练习降级时的原因用警示色）
    let (note, note_col) = if let Some(err) = &st.practice.error {
        (
            format!("真实练习不可用：{} · 已切到演示题", clip_chars(err, 30)),
            WARN,
        )
    } else {
        (
            "热身小练 · 从基础题里随机抽 5 题 · 交卷后给一行小结".to_owned(),
            with_alpha(DIM, 220),
        )
    };
    pages::para_centered(
        &p,
        c,
        195.0,
        (y + 6.0).max(696.0),
        350.0,
        &note,
        10.5,
        note_col,
        17.0,
    );

    // 底部文字动作：‹ 上一题 ｜ 标记存疑 ｜ 下一题 › / 交卷 ›
    let prev = pages::text_action(
        ui,
        c,
        &p,
        c.rect(12.0, 774.0, 110.0, 38.0),
        "‹ 上一题",
        13.0,
        INK2,
        0,
        idx > 0,
        ("warm-real-prev", 0),
    );
    let mark_label = if st.quiz_marked {
        "已标存疑"
    } else {
        "标记存疑"
    };
    let mark = pages::text_action(
        ui,
        c,
        &p,
        c.rect(140.0, 774.0, 110.0, 38.0),
        mark_label,
        14.0,
        if st.quiz_marked { WARN } else { INK2 },
        1,
        true,
        ("warm-real-mark", 0),
    );
    let next_label = if idx + 1 >= total {
        "交卷 ›"
    } else {
        "下一题 ›"
    };
    let next = pages::text_action(
        ui,
        c,
        &p,
        c.rect(266.0, 774.0, 112.0, 38.0),
        next_label,
        14.0,
        INK,
        2,
        true,
        ("warm-real-next", 0),
    );
    if prev {
        st.practice_prev();
    }
    if mark {
        st.quiz_marked = !st.quiz_marked;
        st.toast.show(if st.quiz_marked {
            "已标记存疑 · 交卷前可回来再看"
        } else {
            "已取消存疑标记"
        });
    }
    if next {
        st.practice_next();
    }

    // 交卷确认
    if st.quiz_confirm {
        let answered_n = st.practice.answers.len().min(total);
        let body = format!(
            "已答 {} 题 · 未答 {} 题。交卷后由服务端汇总对错与得分，不可再改；错题可在小结里逐题加入回响。",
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
            "退出热身小练？",
            "本轮练习会话保留，回到这里可继续作答；已提交的作答不会丢失。",
            "保存并退出",
            "取消",
            st.reduce_motion,
        )
    {
        st.quiz_exit_confirm = false;
        if ok {
            st.toast.show("已退出 · 可回热身小练继续");
            st.goto(Screen::Home);
        }
    }
}

/// 真实分支：作答显示文本（客观题优先映射选项 key → 选项内容）。
fn answer_label(q: &RemotePracticeQuestion, ans: &RemotePracticeAnswer) -> String {
    match &ans.answer {
        Value::String(s) => {
            if !q.options.is_empty()
                && let Some((_, content)) = q.options.iter().find(|(k, _)| k == s)
            {
                format!("{s}（{}）", clip_chars(content, 16))
            } else {
                clip_chars(s, 24)
            }
        }
        Value::Null => "（空）".to_owned(),
        other => clip_chars(&other.to_string(), 24),
    }
}

/// 真实分支：逐题状态 → 文案与颜色。
fn status_of(ans: Option<&RemotePracticeAnswer>) -> (&'static str, Color32) {
    match ans {
        None => ("未答", MUTED),
        Some(a) => match a.is_correct {
            Some(true) => ("对", OK),
            Some(false) => ("错", DANGER),
            None => ("待定", WARN),
        },
    }
}

/// 小结顶部返回栏（「‹ 热身小练 · 小结」+ 右侧绿色「已完成」胶囊），返回是否点击返回。
fn summary_top(ui: &mut Ui, c: &Canvas) -> bool {
    let p = ui.painter().with_clip_rect(c.bounds());
    let back = pages::top_bar(ui, c, &p, "热身小练 · 小结", None, false);
    let w = pages::pill_w("已完成", 10.0, 22.0);
    widgets::pill(
        &p,
        c.rect(374.0 - w, 42.0, w, 24.0),
        "已完成",
        OK,
        with_alpha(OK, 26),
        Some(with_alpha(OK, 112)),
        c.px(10.0),
    );
    back
}

/// 小结头部正确率卡（通用）：环形正确率 + 数字 + 用时 + 统计胶囊。
#[allow(clippy::too_many_arguments)]
fn draw_summary_header(
    p: &Painter,
    c: &Canvas,
    total: u32,
    correct: u32,
    wrong: u32,
    pending: u32,
    unanswered: u32,
    elapsed_secs: f32,
    avg_per_q: f32,
) {
    let card = c.rect(14.0, 76.0, 362.0, 148.0);
    widgets::card(p, card, 18.0, with_alpha(PANEL, 232), Some(LINE));
    let frac = if total > 0 {
        (correct as f32 / total as f32).clamp(0.0, 1.0)
    } else {
        0.0
    };
    let center = c.pt(84.0, 146.0);
    widgets::ring(
        p,
        center,
        c.px(40.0),
        c.px(5.5),
        frac,
        SKY,
        with_alpha(SKY, 34),
        -std::f32::consts::FRAC_PI_2,
    );
    text(
        p,
        c.pt(84.0, 146.0),
        Align2::CENTER_CENTER,
        format!("{correct} / {total}"),
        c.px(18.0),
        INK,
    );

    let rx = 136.0;
    text(
        p,
        c.pt(rx, 100.0),
        Align2::LEFT_CENTER,
        "本次正确率",
        c.px(9.5),
        DIM,
    );
    let big = format!("{correct}");
    text(
        p,
        c.pt(rx, 126.0),
        Align2::LEFT_CENTER,
        &big,
        c.px(26.0),
        INK,
    );
    let bw = widgets::estimate_text_width(&big, 26.0);
    text(
        p,
        c.pt(rx + bw + 4.0, 132.0),
        Align2::LEFT_CENTER,
        format!("/ {total} 题 · 基础题"),
        c.px(11.0),
        MUTED,
    );
    text(
        p,
        c.pt(rx, 156.0),
        Align2::LEFT_CENTER,
        format!(
            "用时 {} · 平均 {} 秒 / 题",
            fmt_mmss(elapsed_secs),
            avg_per_q.round().max(0.0) as u32
        ),
        c.px(10.5),
        MUTED,
    );

    // 统计胶囊（自动换行到第二行；只显示非零的待定 / 未答）
    let mut pills: Vec<(String, Color32)> = vec![
        (format!("对 {correct}"), OK),
        (format!("错 {wrong}"), DANGER),
    ];
    if pending > 0 {
        pills.push((format!("待定 {pending}"), WARN));
    }
    if unanswered > 0 {
        pills.push((format!("未答 {unanswered}"), MUTED));
    }
    pills.push(("限时 8:00".to_owned(), MUTED));
    let mut px = rx;
    let mut py = 176.0;
    for (label, color) in &pills {
        let w = pages::pill_w(label, 9.0, 16.0);
        if px + w > 368.0 {
            px = rx;
            py += 22.0;
        }
        let is_plain = *color == MUTED;
        widgets::pill(
            p,
            c.rect(px, py, w, 19.0),
            label,
            *color,
            if is_plain {
                PANEL2
            } else {
                with_alpha(*color, 24)
            },
            Some(if is_plain {
                LINE
            } else {
                with_alpha(*color, 100)
            }),
            c.px(9.0),
        );
        px += w + 5.0;
    }
}

/// 小结：逐题卡（通用行绘制），返回卡片高度。`rows` 的每一项为 (短标题, 状态文案, 颜色)。
/// 错题行（状态「错」）带「加入回响」小按钮：`echo_states[i] = (是否已加入, 是否可点)`。
#[allow(clippy::too_many_arguments)]
fn draw_summary_rows(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    st: &mut AppState,
    y: f32,
    rows: &[(String, &'static str, Color32)],
    echo_done: &[bool],
    mut on_echo: impl FnMut(&mut AppState, usize),
    source_note: &str,
) -> f32 {
    let n = rows.len();
    let h = 34.0 + 30.0 * n as f32 + 8.0;
    widgets::card(
        p,
        c.rect(14.0, y, 362.0, h),
        18.0,
        with_alpha(PANEL, 225),
        Some(LINE),
    );
    text(
        p,
        c.pt(28.0, y + 18.0),
        Align2::LEFT_CENTER,
        "逐题",
        c.px(13.0),
        INK,
    );
    text(
        p,
        c.pt(362.0, y + 18.0),
        Align2::RIGHT_CENTER,
        format!("{source_note} · {} 题", n),
        c.px(10.0),
        SKY,
    );
    for (i, (title, word, color)) in rows.iter().enumerate() {
        let cy = y + 36.0 + 30.0 * i as f32 + 14.0;
        widgets::text_mono(
            p,
            c.pt(28.0, cy),
            Align2::LEFT_CENTER,
            format!("{}", i + 1),
            c.px(10.5),
            DIM,
        );
        let is_wrong = *word == "错";
        let pw = pages::pill_w(word, 9.0, 16.0);
        let pill_x = 362.0 - pw;
        if is_wrong {
            let done = echo_done.get(i).copied().unwrap_or(false);
            let label = if done {
                "已加入回响"
            } else {
                "加入回响"
            };
            let bw = if done { 78.0 } else { 62.0 };
            let bx = pill_x - 6.0 - bw;
            let resp = widgets::button(
                ui,
                c.rect(bx, cy - 11.0, bw, 22.0),
                label,
                ButtonKind::Ghost,
                st.reduce_motion,
                !done,
            );
            if resp.clicked() {
                on_echo(st, i);
            }
        }
        let title_clip = clip_chars(title, if is_wrong { 11 } else { 15 });
        text(
            p,
            c.pt(48.0, cy),
            Align2::LEFT_CENTER,
            title_clip,
            c.px(12.0),
            if is_wrong { INK } else { INK2 },
        );
        widgets::pill(
            p,
            c.rect(pill_x, cy - 10.0, pw, 20.0),
            word,
            *color,
            with_alpha(*color, 24),
            Some(with_alpha(*color, 100)),
            c.px(9.0),
        );
        if i + 1 < n {
            p.line_segment(
                [c.pt(28.0, cy + 15.0), c.pt(362.0, cy + 15.0)],
                egui::Stroke::new(1.0, with_alpha(LINE, 110)),
            );
        }
    }
    h
}

/// 真实小结：服务端交卷汇总 + 错题卡（来自 `is_correct == false` 的题）。
fn draw_summary_real(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if summary_top(ui, c) {
        st.goto(Screen::Home);
        return;
    }
    let Some(s) = st.practice.finished.clone() else {
        st.goto(Screen::Home);
        return;
    };
    let total = s.total.max(1);
    let avg = s.duration_seconds as f32 / total as f32;
    draw_summary_header(
        &p,
        c,
        s.total,
        s.correct,
        s.wrong,
        s.pending,
        s.unanswered,
        s.duration_seconds as f32,
        avg,
    );

    let questions = st.practice.questions.clone();
    let answers = st.practice.answers.clone();
    // 每题：(题干, 状态文案, 颜色) + 错题原下标
    let mut rows: Vec<(String, &'static str, Color32)> = Vec::new();
    let mut wrongs: Vec<usize> = Vec::new();
    for (i, q) in questions.iter().enumerate() {
        let ans = answers.iter().find(|a| a.question_id == q.id);
        let (word, color) = status_of(ans);
        if word == "错" {
            wrongs.push(i);
        }
        let title = if q.stem.trim().is_empty() {
            q.id.clone()
        } else {
            q.stem.trim().to_owned()
        };
        rows.push((title, word, color));
    }
    // 错题已加入回响的状态（按行）
    let echo_done: Vec<bool> = rows
        .iter()
        .enumerate()
        .map(|(i, (_, word, _))| {
            *word == "错" && questions.get(i).is_some_and(|q| st.warmup_in_echo(&q.id))
        })
        .collect();
    let mut on_echo = |st: &mut AppState, row: usize| {
        if let Some(q) = st.practice.questions.get(row) {
            st.warmup_add_echo(q.id.clone());
        }
    };
    let mut y = 232.0;
    let h = draw_summary_rows(
        ui,
        c,
        &p,
        st,
        y,
        &rows,
        &echo_done,
        &mut on_echo,
        "服务端汇总",
    );
    y += h + 10.0;

    // 错题卡（第一道错题；多道错题在逐题行逐个加入回响）
    if let Some(&wi) = wrongs.first()
        && let Some(q) = questions.get(wi)
    {
        let card_h = 222.0;
        widgets::card(
            &p,
            c.rect(14.0, y, 362.0, card_h),
            16.0,
            Color32::from_rgba_unmultiplied(16, 24, 52, 230),
            Some(with_alpha(WARN, 100)),
        );
        let ix = 26.0;
        let iw = 338.0;
        let mut cy = y + 10.0;
        let tag = format!("错题 · 第 {} 题", wi + 1);
        let tw = pages::pill_w(&tag, 9.5, 18.0);
        widgets::pill(
            &p,
            c.rect(ix, cy, tw, 22.0),
            &tag,
            WARN,
            with_alpha(WARN, 26),
            Some(with_alpha(WARN, 110)),
            c.px(9.5),
        );
        let short = if q.stem.trim().is_empty() {
            q.id.clone()
        } else {
            clip_chars(q.stem.trim(), 10)
        };
        text(
            &p,
            c.pt(ix + iw, cy + 11.0),
            Align2::RIGHT_CENTER,
            &short,
            c.px(10.0),
            MUTED,
        );
        cy += 30.0;
        let stem = clip_chars(q.stem.trim(), 80);
        let sh = if stem.is_empty() {
            pages::para(&p, c, ix, cy, iw, "（题干为空）", 12.5, INK, 18.0)
        } else {
            pages::para(&p, c, ix, cy, iw, &stem, 12.5, INK, 18.0)
        };
        cy += sh + 4.0;
        let your = answers
            .iter()
            .find(|a| a.question_id == q.id)
            .map(|a| answer_label(q, a))
            .unwrap_or_else(|| "未答".to_owned());
        text(
            &p,
            c.pt(ix, cy + 9.0),
            Align2::LEFT_CENTER,
            format!("你答：{your}　·　正确答案与解析：服务端未下发"),
            c.px(10.5),
            MUTED,
        );
        cy += 22.0;
        let box_text = "服务端练习接口不返回正确答案与解析；点「加入回响」后从第 1 阶重做。";
        let lines = widgets::wrap_lines(&p, box_text, c.px(11.0), c.px(iw - 20.0)).len() as f32;
        let box_h = lines * 17.0 + 12.0;
        p.rect(
            c.rect(ix, cy, iw, box_h),
            theme::cr(10.0),
            with_alpha(WARN, 10),
            egui::Stroke::new(1.0, with_alpha(WARN, 60)),
            egui::StrokeKind::Inside,
        );
        pages::para(
            &p,
            c,
            ix + 10.0,
            cy + 6.0,
            iw - 20.0,
            box_text,
            11.0,
            MUTED,
            17.0,
        );
        cy += box_h + 8.0;
        let _ = widgets::button(
            ui,
            c.rect(ix, cy, 150.0, 34.0),
            "看解析",
            ButtonKind::Ghost,
            st.reduce_motion,
            false,
        );
        let in_echo = st.warmup_in_echo(&q.id);
        let echo_label = if in_echo {
            "已在回响"
        } else {
            "加入回响"
        };
        if widgets::button(
            ui,
            c.rect(ix + 160.0, cy, iw - 160.0, 34.0),
            echo_label,
            ButtonKind::Primary,
            st.reduce_motion,
            !in_echo,
        )
        .clicked()
        {
            st.warmup_add_echo(q.id.clone());
        }
        y += card_h + 6.0;
        if wrongs.len() > 1 {
            text(
                &p,
                c.pt(195.0, y + 8.0),
                Align2::CENTER_CENTER,
                format!(
                    "另有 {} 道错题 · 在逐题行逐个「加入回响」",
                    wrongs.len() - 1
                ),
                c.px(9.5),
                MUTED,
            );
            y += 18.0;
        }
    } else {
        // 没有自动判错的题：提示（待定 / 未答不计入错题）。
        widgets::card(
            &p,
            c.rect(14.0, y, 362.0, 52.0),
            14.0,
            with_alpha(PANEL2, 220),
            Some(LINE),
        );
        pages::para(
            &p,
            c,
            28.0,
            y + 16.0,
            334.0,
            "本轮没有判错的题（待定 / 未答不计入错题）。",
            11.0,
            MUTED,
            17.0,
        );
        y += 60.0;
    }

    // 底部按钮：再来一组 / 回到今日任务
    let by = y.clamp(660.0, 700.0);
    let again = widgets::button(
        ui,
        c.rect(14.0, by, 174.0, 42.0),
        "再来一组",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let home = widgets::button(
        ui,
        c.rect(202.0, by, 174.0, 42.0),
        "回到今日任务",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if again.clicked() {
        st.warmup.echo_error = None;
        st.practice_start();
    }
    if home.clicked() {
        st.goto(Screen::Home);
    }
    pages::para_centered(
        &p,
        c,
        195.0,
        by + 52.0,
        350.0,
        "热身小练不计入掌握度；错题可加入回响从第 1 阶重做。",
        10.5,
        MUTED,
        17.0,
    );
    if let Some(err) = &st.warmup.echo_error {
        pages::para_centered(
            &p,
            c,
            195.0,
            by + 72.0,
            350.0,
            &format!("回响：{}", clip_chars(err, 36)),
            10.0,
            WARN,
            16.0,
        );
    }
}

// ============================================================================
// 演示分支（离线 / 服务端不足 5 题降级）：做题中 / 本地小结
// ============================================================================

/// 演示分支：当前题。
fn draw_demo(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::focus_bg(&p, c);
    pages::status_bar_focus(&p, c);
    let total = demo::WARMUP_QUESTIONS.len();
    let idx = st.warmup.demo_index.min(total - 1);
    let q: &WarmupDemoQuestion = &demo::WARMUP_QUESTIONS[idx];
    let chosen = st.warmup.demo_choices[idx];
    if quit_hit(ui, c, &p) {
        st.quiz_exit_confirm = true;
    }
    focus_header(
        c,
        &p,
        &format!("热身小练 · {} / {}", idx + 1, total),
        st.warmup.demo_elapsed,
        (idx + 1) as f32 / total as f32,
    );
    draw_tag_row(&p, c, "基础题", q.subject, "不计入掌握度");

    // 题干（18px / 32 行高，演示题均为自编短题干）
    let stem_h = pages::para(&p, c, 18.0, 138.0, 354.0, q.stem, 18.0, INK, 32.0);
    let mut y = 138.0 + stem_h + 20.0;

    // 四个选项（自编）
    for (i, (key, opt)) in demo::WARMUP_KEYS.iter().zip(q.options.iter()).enumerate() {
        if draw_option(
            ui,
            c,
            &p,
            18.0,
            y,
            354.0,
            48.0,
            key,
            opt,
            chosen == Some(i),
            14.0,
            ("warm-demo-opt", i),
        ) {
            st.warmup_demo_select(i);
        }
        y += 57.0;
    }
    y += 4.0;

    // 本题草稿卡（虚线感：浅描边 + 深底）
    let draft_h = 78.0;
    widgets::card(
        &p,
        c.rect(18.0, y, 354.0, draft_h),
        12.0,
        Color32::from_rgba_unmultiplied(9, 17, 42, 215),
        Some(with_alpha(LINE, 220)),
    );
    let head = match chosen {
        Some(i) => format!("本题草稿 · 已存本机（选 {}）", demo::WARMUP_KEYS[i]),
        None => "本题草稿 · 尚未选择".to_owned(),
    };
    text(
        &p,
        c.pt(30.0, y + 18.0),
        Align2::LEFT_CENTER,
        &head,
        c.px(10.0),
        MUTED,
    );
    if st.quiz_marked {
        widgets::pill(
            &p,
            c.rect(270.0, y + 7.0, 52.0, 20.0),
            "存疑",
            WARN,
            with_alpha(WARN, 26),
            Some(with_alpha(WARN, 110)),
            c.px(9.0),
        );
    }
    widgets::text_mono(
        &p,
        c.pt(358.0, y + 18.0),
        Align2::RIGHT_CENTER,
        fmt_mmss(st.warmup.demo_elapsed),
        c.px(9.5),
        MUTED,
    );
    // 第二行：已选后给出该题推导（自编解析截短）；未选给提示。
    let draft_line = match chosen {
        Some(_) => q.draft.to_owned(),
        None => "先在心里推一遍，再选一个选项（可标存疑）".to_owned(),
    };
    pages::para(&p, c, 30.0, y + 40.0, 330.0, &draft_line, 11.0, INK2, 16.0);
    y += draft_h + 14.0;

    // 底部说明
    let (note, note_col) = if let Some(err) = &st.practice.error {
        (
            format!("真实练习不可用：{} · 当前为演示题", clip_chars(err, 28)),
            WARN,
        )
    } else {
        (
            "热身小练 · 从基础题里随机抽 5 题 · 交卷后给一行小结 · 自编演示".to_owned(),
            with_alpha(DIM, 220),
        )
    };
    pages::para_centered(
        &p,
        c,
        195.0,
        (y + 6.0).max(700.0),
        352.0,
        &note,
        10.0,
        note_col,
        17.0,
    );

    // 底部文字动作
    let prev = pages::text_action(
        ui,
        c,
        &p,
        c.rect(12.0, 774.0, 110.0, 38.0),
        "‹ 上一题",
        13.0,
        INK2,
        0,
        idx > 0,
        ("warm-demo-prev", 0),
    );
    let mark_label = if st.quiz_marked {
        "已标存疑"
    } else {
        "标记存疑"
    };
    let mark = pages::text_action(
        ui,
        c,
        &p,
        c.rect(140.0, 774.0, 110.0, 38.0),
        mark_label,
        14.0,
        if st.quiz_marked { WARN } else { INK2 },
        1,
        true,
        ("warm-demo-mark", 0),
    );
    let next_label = if idx + 1 >= total {
        "交卷 ›"
    } else {
        "下一题 ›"
    };
    let next = pages::text_action(
        ui,
        c,
        &p,
        c.rect(266.0, 774.0, 112.0, 38.0),
        next_label,
        14.0,
        INK,
        2,
        true,
        ("warm-demo-next", 0),
    );
    if prev {
        st.warmup_demo_prev();
    }
    if mark {
        st.quiz_marked = !st.quiz_marked;
        st.toast.show(if st.quiz_marked {
            "已标记存疑 · 交卷前可回来再看"
        } else {
            "已取消存疑标记"
        });
    }
    if next {
        st.warmup_demo_next();
    }

    // 交卷确认（演示本地判分）
    if st.quiz_confirm {
        let answered = st
            .warmup
            .demo_choices
            .iter()
            .filter(|c| c.is_some())
            .count();
        let body = format!(
            "已答 {answered} 题 · 未答 {} 题。交卷后在本地判分并给出小结；错题可加入回响（演示分支只记本机，不写入服务端）。",
            total - answered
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
                st.warmup_demo_finish();
            }
        }
    }
    // 退出确认（演示进度不保存）
    if st.quiz_exit_confirm
        && let Some(ok) = confirm_dialog(
            ui,
            c,
            &p,
            "退出热身小练？",
            "当前为自编演示题：退出后本轮演示进度不保存，再进入会从第 1 题重新开始。",
            "退出",
            "取消",
            st.reduce_motion,
        )
    {
        st.quiz_exit_confirm = false;
        if ok {
            st.warmup_demo_restart();
            st.toast.show("已退出热身小练（演示）");
            st.goto(Screen::Home);
        }
    }
}

/// 演示小结：本地判分 + 自编解析；错题可本地「加入回响」。
fn draw_summary_demo(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if summary_top(ui, c) {
        st.goto(Screen::Home);
        return;
    }
    let total = demo::WARMUP_QUESTIONS.len() as u32;
    let (correct, wrong, unanswered) = st.warmup_demo_grade();
    let elapsed = st.warmup.demo_elapsed;
    draw_summary_header(
        &p,
        c,
        total,
        correct,
        wrong,
        0,
        unanswered,
        elapsed,
        elapsed / total as f32,
    );

    let rows: Vec<(String, &'static str, Color32)> = demo::WARMUP_QUESTIONS
        .iter()
        .enumerate()
        .map(|(i, q)| {
            let (word, color) = match st.warmup.demo_choices[i] {
                None => ("未答", MUTED),
                Some(ci) if ci == q.answer => ("对", OK),
                Some(_) => ("错", DANGER),
            };
            (q.title.to_owned(), word, color)
        })
        .collect();
    let echo_done: Vec<bool> = demo::WARMUP_QUESTIONS
        .iter()
        .enumerate()
        .map(|(i, q)| {
            matches!(st.warmup.demo_choices[i], Some(ci) if ci != q.answer)
                && st.warmup.demo_echo_added[i]
        })
        .collect();
    let mut on_echo = |st: &mut AppState, row: usize| {
        if st.warmup.demo_echo_added[row] {
            return;
        }
        st.warmup_demo_add_echo(row);
        st.toast.show("演示：错题已记入本地回响（不写入服务端）");
    };
    let mut y = 232.0;
    let h = draw_summary_rows(
        ui,
        c,
        &p,
        st,
        y,
        &rows,
        &echo_done,
        &mut on_echo,
        "自编示例",
    );
    y += h + 10.0;

    let wrongs = st.warmup_demo_wrong_indexes();
    if let Some(&wi) = wrongs.first() {
        let q = &demo::WARMUP_QUESTIONS[wi];
        let your = st.warmup.demo_choices[wi].unwrap_or(q.answer);
        let card_h = 222.0;
        widgets::card(
            &p,
            c.rect(14.0, y, 362.0, card_h),
            16.0,
            Color32::from_rgba_unmultiplied(16, 24, 52, 230),
            Some(with_alpha(WARN, 100)),
        );
        let ix = 26.0;
        let iw = 338.0;
        let mut cy = y + 10.0;
        let tag = format!("错题 · 第 {} 题", wi + 1);
        let tw = pages::pill_w(&tag, 9.5, 18.0);
        widgets::pill(
            &p,
            c.rect(ix, cy, tw, 22.0),
            &tag,
            WARN,
            with_alpha(WARN, 26),
            Some(with_alpha(WARN, 110)),
            c.px(9.5),
        );
        text(
            &p,
            c.pt(ix + iw, cy + 11.0),
            Align2::RIGHT_CENTER,
            q.title,
            c.px(10.0),
            MUTED,
        );
        cy += 30.0;
        let sh = pages::para(&p, c, ix, cy, iw, q.stem, 12.5, INK, 18.0);
        cy += sh + 4.0;
        text(
            &p,
            c.pt(ix, cy + 9.0),
            Align2::LEFT_CENTER,
            format!(
                "你答：{}（{}）　正确：{}（{}）",
                demo::WARMUP_KEYS[your],
                q.options[your],
                demo::WARMUP_KEYS[q.answer],
                q.options[q.answer]
            ),
            c.px(10.5),
            MUTED,
        );
        cy += 22.0;
        let box_text = if st.warmup.show_analysis {
            format!("解析：{}", q.analysis)
        } else {
            format!("错因：{}", q.error_hint)
        };
        let lines = widgets::wrap_lines(&p, &box_text, c.px(11.0), c.px(iw - 20.0)).len() as f32;
        let box_h = lines * 17.0 + 12.0;
        p.rect(
            c.rect(ix, cy, iw, box_h),
            theme::cr(10.0),
            with_alpha(WARN, 10),
            egui::Stroke::new(1.0, with_alpha(WARN, 60)),
            egui::StrokeKind::Inside,
        );
        pages::para(
            &p,
            c,
            ix + 10.0,
            cy + 6.0,
            iw - 20.0,
            &box_text,
            11.0,
            MUTED,
            17.0,
        );
        cy += box_h + 8.0;
        let toggle_label = if st.warmup.show_analysis {
            "收起解析"
        } else {
            "看解析"
        };
        if widgets::button(
            ui,
            c.rect(ix, cy, 150.0, 34.0),
            toggle_label,
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        )
        .clicked()
        {
            st.warmup.show_analysis = !st.warmup.show_analysis;
        }
        let added = st.warmup.demo_echo_added[wi];
        let echo_label = if added {
            "已加入回响"
        } else {
            "加入回响"
        };
        if widgets::button(
            ui,
            c.rect(ix + 160.0, cy, iw - 160.0, 34.0),
            echo_label,
            ButtonKind::Primary,
            st.reduce_motion,
            !added,
        )
        .clicked()
        {
            st.warmup_demo_add_echo(wi);
            st.toast.show("演示：错题已记入本地回响（不写入服务端）");
        }
        y += card_h + 6.0;
        if wrongs.len() > 1 {
            text(
                &p,
                c.pt(195.0, y + 8.0),
                Align2::CENTER_CENTER,
                format!(
                    "另有 {} 道错题 · 在逐题行逐个「加入回响」",
                    wrongs.len() - 1
                ),
                c.px(9.5),
                MUTED,
            );
            y += 18.0;
        }
    } else {
        widgets::card(
            &p,
            c.rect(14.0, y, 362.0, 52.0),
            14.0,
            with_alpha(PANEL2, 220),
            Some(LINE),
        );
        let msg = if unanswered > 0 {
            format!("本轮没有错题（另有 {unanswered} 题未答，不计入错题）。")
        } else {
            "本轮没有错题 · 5 题全对。".to_owned()
        };
        pages::para(&p, c, 28.0, y + 16.0, 334.0, &msg, 11.0, MUTED, 17.0);
        y += 60.0;
    }

    let by = y.clamp(660.0, 700.0);
    let again = widgets::button(
        ui,
        c.rect(14.0, by, 174.0, 42.0),
        "再来一组",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let home = widgets::button(
        ui,
        c.rect(202.0, by, 174.0, 42.0),
        "回到今日任务",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if again.clicked() {
        st.warmup_demo_restart();
        st.toast.show("新的一组 · 5 题自编演示题");
    }
    if home.clicked() {
        st.goto(Screen::Home);
    }
    pages::para_centered(
        &p,
        c,
        195.0,
        by + 52.0,
        350.0,
        "热身小练不计入掌握度；错题可加入回响从第 1 阶重做。",
        10.5,
        MUTED,
        17.0,
    );
    pages::para_centered(
        &p,
        c,
        195.0,
        by + 70.0,
        350.0,
        "演示小结：自编示例 · 本地判分 · 未写入服务端",
        9.5,
        with_alpha(DIM, 210),
        15.0,
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demo_warmup_has_five_valid_questions() {
        assert_eq!(demo::WARMUP_QUESTIONS.len(), 5);
        for q in &demo::WARMUP_QUESTIONS {
            assert!(!q.title.is_empty());
            assert!(!q.stem.is_empty());
            assert!(!q.analysis.is_empty());
            assert!(!q.error_hint.is_empty());
            assert!(q.answer < q.options.len());
            assert_eq!(q.options.len(), 4);
        }
        // 效果图主图第 2 题：小球撞墙，正确选项 A（−7 kg·m/s）。
        let q2 = &demo::WARMUP_QUESTIONS[1];
        assert_eq!(q2.answer, 0);
        assert_eq!(q2.options[0], "−7 kg·m/s");
        // 效果图错题第 4 题：正确 5 J（C），误答 0 J（A）。
        let q4 = &demo::WARMUP_QUESTIONS[3];
        assert_eq!(q4.answer, 2);
        assert_eq!(q4.options[0], "0 J");
        assert_eq!(q4.options[2], "5 J");
    }

    #[test]
    fn answer_label_maps_option_key_to_content() {
        let q = RemotePracticeQuestion {
            id: "q_1".to_owned(),
            subject: "physics".to_owned(),
            question_form: "choice".to_owned(),
            stem: "自编题干".to_owned(),
            options: vec![("A".to_owned(), "选项甲".to_owned())],
            difficulty: "basic".to_owned(),
            knowledge_points: vec![],
        };
        let ans = RemotePracticeAnswer {
            question_id: "q_1".to_owned(),
            answer: Value::String("A".to_owned()),
            is_correct: Some(false),
        };
        assert_eq!(answer_label(&q, &ans), "A（选项甲）");
        // 主观题：原样截短。
        let q2 = RemotePracticeQuestion {
            options: vec![],
            question_form: "solution".to_owned(),
            ..q
        };
        let ans2 = RemotePracticeAnswer {
            answer: Value::String("先写动量守恒式".to_owned()),
            ..ans
        };
        assert_eq!(answer_label(&q2, &ans2), "先写动量守恒式");
    }
}
