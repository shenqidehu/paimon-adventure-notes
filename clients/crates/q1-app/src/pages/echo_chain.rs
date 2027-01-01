//! M-14 回响 · 四阶链（P1）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m14.png`：顶栏「回响 · 四阶链」+ 右侧「第 3 阶 / 4」
//! 胶囊、条目卡（错题标签 + 标题 + 条目 ID + 原题 / 学科 / 错因 / 上次 + 四阶进度链 + 图例）、
//! 候选题目区（概念扩展演示）、口径说明、底部「已选 x / 2 张 · 再出 1 张 · 概念扩展（置灰）·
//! 加入本阶回响（金）」+ tabbar。
//!
//! - **在线真实分支**：条目来自 `GET /echo/items`（`echo_items`；含 stage 1..4、status
//!   pending/doing/mastered/dropped、question_id、reason、updated_at）；标题 / 学科从已拉取的
//!   `questions` 匹配题干与学科。「加入本阶回响」→ `POST /echo/items/{id}/advance {passed:true}`
//!   （已有 `EchoAdvance`；成功后刷新条目与汇总）。条目多条时可切换。
//! - **离线演示分支**：自编演示条目（`demo::echo_item()`：第 3 阶 / 同类挑战 / 错因「漏判地面摩擦」）；
//!   「加入本阶回响」只推进本地内存阶段（第 4 阶通过 → 完成态），不联网。
//! - **概念扩展**：四阶候选生成与五项校验（答案验算 / 唯一性 / LaTeX 编译 / 去重 / 超纲）服务端
//!   未实现 → 候选两张为静态自编演示样例（不宣称真实生成）；校验未过的第二张不可勾选（写明原因）；
//!   「再出 1 张 · 概念扩展」置灰；第 4 阶「强基 · 清北参考」口径为说明文字。

use egui::{Align2, Color32, Painter, Sense, Ui};
use serde_json::Value;

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::demo;
use crate::pages;
use crate::remote::{self, RemoteEchoItem};
use crate::state::{AppState, Screen};
use q1_ui::theme::{
    self, DANGER, DIM, GOLD, INK, INK2, LINE, LINE_STRONG, MUTED, OK, PANEL, PANEL2, SKY, VIOLET,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 四阶名称（链上短标签）。
const STAGE_NAMES: [&str; 4] = ["原题重现", "改题试炼", "同类挑战", "同方法难题"];

/// 候选演示卡（概念扩展 · 静态自编样例；服务端未生成候选）。
struct DemoCandidate {
    title: &'static str,
    diff: &'static str,
    badge: &'static str,
    verdict: &'static str,
    verdict_ok: bool,
    desc: &'static str,
    error_line: &'static str,
    checks: [(&'static str, bool); 5],
    basis: &'static str,
    selectable: bool,
}

/// 两张自编演示候选（对应效果图：一张 5/5 通过；一张 4/5 未过 · 唯一性）。
const DEMO_CANDIDATES: [DemoCandidate; 2] = [
    DemoCandidate {
        title: "滑块—弹簧：动量与机械能同时守恒吗？",
        diff: "难度 中档",
        badge: "",
        verdict: "校验 5 / 5 通过",
        verdict_ok: true,
        desc: "由原题改为两滑块夹弹簧；设问改为判断动量 / 机械能是否守恒，并求最大弹性势能。",
        error_line: "",
        checks: [
            ("答案验算", true),
            ("唯一性", true),
            ("LaTeX", true),
            ("去重", true),
            ("超纲", true),
        ],
        basis: "依据：变式父题 q_demo03 · variation = same_type · 演示样例",
        selectable: true,
    },
    DemoCandidate {
        title: "碰撞后共速的动能损失",
        diff: "",
        badge: "拓展",
        verdict: "校验 4 / 5 未过",
        verdict_ok: false,
        desc: "",
        error_line: "唯一性未过：选项 B 与 C 等价。校验未过，不可勾选。",
        checks: [
            ("答案验算", true),
            ("唯一性", false),
            ("LaTeX", true),
            ("去重", true),
            ("超纲", true),
        ],
        basis: "依据：变式父题 q_demo03 · variation = extended · 演示样例",
        selectable: false,
    },
];

/// `updated_at`（UTC ISO 串）→ `MM-DD`；缺失给「—」。
fn short_date(s: &str) -> String {
    let chars: Vec<char> = s.chars().collect();
    if chars.len() >= 10 {
        chars[5..10].iter().collect()
    } else if s.is_empty() {
        "—".to_owned()
    } else {
        s.to_owned()
    }
}

/// 在线：从已拉取的 `questions` 里匹配题干短标题与学科中文名；找不到时回退题号 / 「—」。
fn online_q_meta(st: &AppState, qid: &str) -> (String, String) {
    if let Some(d) = st.remote.data.as_ref()
        && let Some(q) = d
            .questions
            .iter()
            .find(|q| q.get("id").and_then(Value::as_str) == Some(qid))
    {
        let title = q
            .get("stem")
            .and_then(|s| s.get("text"))
            .and_then(Value::as_str)
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .map(|s| clip_chars(s, 14))
            .unwrap_or_else(|| clip_chars(qid, 14));
        let subject = q
            .get("subject")
            .and_then(Value::as_str)
            .map(pages::subject_zh)
            .unwrap_or("—")
            .to_owned();
        return (title, subject);
    }
    (clip_chars(qid, 14), "—".to_owned())
}

/// 绘制 M-14。
pub fn draw_echo_chain(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let online = st.remote.is_ready();
    let entries: Vec<RemoteEchoItem> = if online {
        st.remote
            .data
            .as_ref()
            .map(|d| remote::parse_echo_items(&d.echo_items))
            .unwrap_or_default()
    } else {
        vec![demo::echo_item()]
    };
    if online && entries.is_empty() {
        draw_empty(ui, c, st);
        return;
    }
    let n = entries.len();
    let sel = if online {
        st.echo.selected.min(n - 1)
    } else {
        0
    };
    let it = entries[sel].clone();
    let (stage, status, mastered) = if online {
        (
            it.stage.clamp(1, 4),
            it.status.clone(),
            it.status == "mastered",
        )
    } else {
        (
            st.echo.demo_stage.clamp(1, 4),
            if st.echo.demo_mastered {
                "mastered".to_owned()
            } else {
                "doing".to_owned()
            },
            st.echo.demo_mastered,
        )
    };
    let dropped = status == "dropped";
    let (title, subject) = if online {
        online_q_meta(st, &it.question_id)
    } else {
        (
            demo::ECHO_DEMO_TITLE.to_owned(),
            demo::ECHO_DEMO_SUBJECT.to_owned(),
        )
    };

    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);

    // ---- 标题 + 阶段胶囊 ----
    text(
        &p,
        c.pt(18.0, 62.0),
        Align2::LEFT_CENTER,
        "回响 · 四阶链",
        c.px(21.0),
        INK,
    );
    let (pill_label, pill_col): (String, Color32) = if mastered {
        ("已掌握".to_owned(), OK)
    } else if dropped {
        ("已丢弃".to_owned(), MUTED)
    } else {
        (format!("第 {stage} 阶 / 4"), GOLD)
    };
    let pw = pages::pill_w(&pill_label, 10.0, 22.0);
    widgets::pill(
        &p,
        c.rect(374.0 - pw, 42.0, pw, 26.0),
        &pill_label,
        pill_col,
        with_alpha(pill_col, 22),
        Some(with_alpha(pill_col, 110)),
        c.px(10.0),
    );

    // ---- 条目卡：错题标签 + 标题 + 条目 ID + 原题 / 学科 / 错因 / 上次 + 四阶链 + 图例 ----
    let card_y = 82.0;
    let card_h = 148.0;
    widgets::card(
        &p,
        c.rect(14.0, card_y, 362.0, card_h),
        16.0,
        with_alpha(PANEL, 232),
        Some(LINE),
    );
    let ix = 26.0;
    let iw = 338.0;
    let src_label = match it.source.as_str() {
        "practice" | "grading" => "错题",
        _ => "手动",
    };
    let sw = pages::pill_w(src_label, 9.0, 16.0);
    widgets::pill(
        &p,
        c.rect(ix, card_y + 10.0, sw, 21.0),
        src_label,
        SKY,
        with_alpha(SKY, 24),
        Some(with_alpha(SKY, 100)),
        c.px(9.0),
    );
    text(
        &p,
        c.pt(ix + sw + 7.0, card_y + 20.5),
        Align2::LEFT_CENTER,
        title.clone(),
        c.px(13.5),
        INK,
    );
    widgets::text_mono(
        &p,
        c.pt(ix + iw, card_y + 20.5),
        Align2::RIGHT_CENTER,
        clip_chars(&it.id, 14),
        c.px(9.0),
        DIM,
    );
    let reason = if it.reason.trim().is_empty() {
        "—".to_owned()
    } else {
        clip_chars(it.reason.trim(), 14)
    };
    let meta = format!(
        "原题 {} · {} · 错因「{}」 · 上次 {}",
        clip_chars(&it.question_id, 14),
        subject,
        reason,
        short_date(&it.updated_at)
    );
    text(
        &p,
        c.pt(ix, card_y + 44.0),
        Align2::LEFT_CENTER,
        clip_chars(&meta, 38),
        c.px(10.0),
        MUTED,
    );

    // 四阶进度链：done = OK 实心；cur = 金实心 + 光晕；未到 = 空心描边
    let xs = [64.0, 148.0, 232.0, 316.0];
    let ny = card_y + 74.0;
    let cur_idx: Option<usize> = if dropped || mastered {
        None
    } else {
        Some((stage.clamp(1, 4) - 1) as usize)
    };
    for i in 0..4 {
        let done = !dropped && (mastered || (i as u32 + 1) < stage);
        if i < 3 {
            p.line_segment(
                [c.pt(xs[i] + 11.0, ny), c.pt(xs[i + 1] - 11.0, ny)],
                egui::Stroke::new(1.2, with_alpha(LINE_STRONG, 160)),
            );
        }
        let center = c.pt(xs[i], ny);
        if cur_idx == Some(i) {
            p.circle_filled(center, c.px(9.0), with_alpha(GOLD, 42));
            p.circle_filled(center, c.px(4.6), GOLD);
        } else if done {
            p.circle_filled(center, c.px(4.4), OK);
        } else {
            p.circle_stroke(
                center,
                c.px(4.4),
                egui::Stroke::new(1.4, with_alpha(DIM, 200)),
            );
        }
        let label_col = if cur_idx == Some(i) {
            GOLD
        } else if done {
            INK2
        } else {
            MUTED
        };
        text(
            &p,
            c.pt(xs[i], ny + 18.0),
            Align2::CENTER_CENTER,
            STAGE_NAMES[i],
            c.px(10.0),
            label_col,
        );
    }

    // 图例 + 右侧难度口径
    let ly = card_y + 128.0;
    let mut lx = ix;
    p.circle_filled(c.pt(lx + 3.0, ly), c.px(2.6), OK);
    text(
        &p,
        c.pt(lx + 10.0, ly),
        Align2::LEFT_CENTER,
        "已过阶",
        c.px(9.5),
        MUTED,
    );
    lx += 52.0;
    p.circle_filled(c.pt(lx + 3.0, ly), c.px(2.6), GOLD);
    text(
        &p,
        c.pt(lx + 10.0, ly),
        Align2::LEFT_CENTER,
        "当前阶",
        c.px(9.5),
        GOLD,
    );
    lx += 52.0;
    p.circle_stroke(c.pt(lx + 3.0, ly), c.px(2.6), egui::Stroke::new(1.2, DIM));
    text(
        &p,
        c.pt(lx + 10.0, ly),
        Align2::LEFT_CENTER,
        "未到阶",
        c.px(9.5),
        MUTED,
    );
    text(
        &p,
        c.pt(ix + iw, ly),
        Align2::RIGHT_CENTER,
        "难度 中档 → 拓展（示意）",
        c.px(9.0),
        DIM,
    );
    let mut y = card_y + card_h + 8.0;

    // ---- 多条目时：上一条 / 下一条 ----
    if online && n > 1 {
        let prev = pages::text_action(
            ui,
            c,
            &p,
            c.rect(12.0, y, 70.0, 24.0),
            "‹ 上一条",
            11.0,
            SKY,
            0,
            sel > 0,
            ("echo-prev", 0),
        );
        let next = pages::text_action(
            ui,
            c,
            &p,
            c.rect(308.0, y, 70.0, 24.0),
            "下一条 ›",
            11.0,
            SKY,
            2,
            sel + 1 < n,
            ("echo-next", 0),
        );
        let to_redo = remote::to_redo(
            st.remote
                .data
                .as_ref()
                .and_then(|d| d.echo_summary.as_ref()),
        )
        .unwrap_or(0);
        text(
            &p,
            c.pt(195.0, y + 12.0),
            Align2::CENTER_CENTER,
            format!("条目 {} / {} · 待重做 {} 题", sel + 1, n, to_redo),
            c.px(9.5),
            MUTED,
        );
        if prev {
            st.echo_select(sel.saturating_sub(1));
        }
        if next {
            st.echo_select(sel + 1);
        }
        y += 28.0;
    }

    // ---- 完成态（四阶全部通过 → 移入我的行囊）；否则显示候选区 ----
    if mastered {
        draw_mastered(ui, c, st, y, online && n > 1);
        return;
    }

    // 候选区标题行
    let stage_name = STAGE_NAMES[(stage.clamp(1, 4) - 1) as usize];
    text(
        &p,
        c.pt(20.0, y + 8.0),
        Align2::LEFT_CENTER,
        format!("第 {stage} 阶 · {stage_name} · 候选题目（2）"),
        c.px(10.5),
        INK2,
    );
    text(
        &p,
        c.pt(372.0, y + 8.0),
        Align2::RIGHT_CENTER,
        "勾选后加入回响",
        c.px(9.5),
        DIM,
    );
    y += 20.0;
    text(
        &p,
        c.pt(20.0, y + 7.0),
        Align2::LEFT_CENTER,
        "演示候选 · 客户端本地预检 · 概念扩展（服务端未生成候选）",
        c.px(8.8),
        VIOLET,
    );
    y += 20.0;

    // 两张候选卡（概念扩展演示）
    let checked = st.echo.candidate_checked;
    y += candidate_card(
        ui,
        c,
        &p,
        st,
        14.0,
        y,
        362.0,
        &DEMO_CANDIDATES[0],
        checked,
        0,
    );
    y += 8.0;
    y += candidate_card(ui, c, &p, st, 14.0, y, 362.0, &DEMO_CANDIDATES[1], false, 1);
    y += 8.0;

    // 口径说明框
    let note = "第 4 阶标「强基 · 清北参考」；AI 生成的写「AI 生成 · 强基难度参考」，不冒充强基真题。四阶全部通过后，提示移入「我的行囊」。四阶候选生成与五项校验为客户端本地演示 · 概念扩展（服务端未实现）。";
    let note_w = 318.0;
    let note_lines = widgets::wrap_lines(&p, note, c.px(10.0), c.px(note_w)).len() as f32;
    let note_h = note_lines * 15.5 + 12.0;
    p.rect(
        c.rect(16.0, y, 358.0, note_h),
        theme::cr(10.0),
        with_alpha(SKY, 14),
        egui::Stroke::new(1.0, with_alpha(SKY, 60)),
        egui::StrokeKind::Inside,
    );
    pages::para(&p, c, 26.0, y + 6.0, note_w, note, 10.0, MUTED, 15.5);
    y += note_h + 8.0;

    // ---- 底部操作行：已选 x / 2 张 · 再出 1 张 · 概念扩展（置灰）· 加入本阶回响 ----
    let oy = y.min(706.0);
    let checked_n = usize::from(checked);
    text(
        &p,
        c.pt(18.0, oy + 17.0),
        Align2::LEFT_CENTER,
        format!("已选 {checked_n} / 2 张"),
        c.px(10.0),
        MUTED,
    );
    let _ = widgets::button(
        ui,
        c.rect(116.0, oy, 138.0, 34.0),
        "再出 1 张 · 概念扩展",
        ButtonKind::Ghost,
        st.reduce_motion,
        false,
    );
    let adv_label = if dropped {
        "已丢弃"
    } else {
        "加入本阶回响"
    };
    let adv = widgets::button(
        ui,
        c.rect(260.0, oy, 116.0, 34.0),
        adv_label,
        ButtonKind::Primary,
        st.reduce_motion,
        !dropped,
    );
    if adv.clicked() {
        st.echo_advance();
    }
    if !online {
        text(
            &p,
            c.pt(195.0, oy + 48.0),
            Align2::CENTER_CENTER,
            "演示数据（自编）· 本地推进只存在内存，不写入服务端",
            c.px(8.8),
            with_alpha(DIM, 210),
        );
    } else if dropped {
        text(
            &p,
            c.pt(195.0, oy + 48.0),
            Align2::CENTER_CENTER,
            "该条目已丢弃，不再推进",
            c.px(8.8),
            MUTED,
        );
    }

    pages::tabbar(ui, c, &p, st);
}

/// 候选演示卡（概念扩展 · 静态自编样例）。返回卡片高度（含与下一项的间距）。
#[allow(clippy::too_many_arguments)]
fn candidate_card(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    st: &mut AppState,
    x: f32,
    y: f32,
    w: f32,
    cand: &DemoCandidate,
    checked: bool,
    salt: usize,
) -> f32 {
    let ix = x + 12.0;
    let iw = w - 24.0;
    let content_x = ix + 30.0;
    let content_w = iw - 30.0;

    // 预算高度（与下方绘制使用同一套行数）
    let title_lines = widgets::wrap_lines(p, cand.title, c.px(13.0), c.px(content_w)).len() as f32;
    let desc_text = if cand.desc.is_empty() {
        String::new()
    } else {
        format!("改动说明　{}", cand.desc)
    };
    let desc_lines = if desc_text.is_empty() {
        0.0
    } else {
        widgets::wrap_lines(p, &desc_text, c.px(11.0), c.px(content_w)).len() as f32
    };
    let err_lines = if cand.error_line.is_empty() {
        0.0
    } else {
        widgets::wrap_lines(p, cand.error_line, c.px(11.0), c.px(content_w)).len() as f32
    };
    let basis_lines = widgets::wrap_lines(p, cand.basis, c.px(9.5), c.px(content_w)).len() as f32;
    let h = 10.0
        + title_lines * 19.0
        + 5.0
        + 21.0
        + 5.0
        + if desc_lines > 0.0 {
            desc_lines * 16.5 + 3.0
        } else {
            0.0
        }
        + if err_lines > 0.0 {
            err_lines * 16.5 + 3.0
        } else {
            0.0
        }
        + 19.0
        + 4.0
        + basis_lines * 14.5
        + 10.0;

    let border = if checked && cand.selectable {
        with_alpha(GOLD, 110)
    } else {
        LINE
    };
    widgets::card(
        p,
        c.rect(x, y, w, h),
        14.0,
        with_alpha(PANEL, 232),
        Some(border),
    );
    let resp = ui.interact(
        c.rect(x, y, w, h),
        ui.scope_id().with(("echo-cand", salt)),
        Sense::click(),
    );

    // 勾选框：√ 已选（金）/ 空白未选 / × 不可勾选（红）。
    // 勾号用「√」（U+221A）：系统中文字体（微软雅黑等）不含 U+2713，会渲染成缺字方块。
    let brect = c.rect(ix, y + 10.0, 20.0, 20.0);
    if !cand.selectable {
        p.rect(
            brect,
            theme::cr(5.0),
            with_alpha(DANGER, 18),
            egui::Stroke::new(1.2, with_alpha(DANGER, 170)),
            egui::StrokeKind::Inside,
        );
        text(
            p,
            brect.center(),
            Align2::CENTER_CENTER,
            "×",
            c.px(12.0),
            DANGER,
        );
    } else if checked {
        p.rect(
            brect,
            theme::cr(5.0),
            with_alpha(GOLD, 26),
            egui::Stroke::new(1.4, GOLD),
            egui::StrokeKind::Inside,
        );
        text(
            p,
            brect.center(),
            Align2::CENTER_CENTER,
            "√",
            c.px(12.0),
            GOLD,
        );
    } else {
        p.rect(
            brect,
            theme::cr(5.0),
            Color32::TRANSPARENT,
            egui::Stroke::new(1.2, LINE_STRONG),
            egui::StrokeKind::Inside,
        );
    }

    let mut cy = y + 10.0;
    // 标题
    cy += pages::para(
        p,
        c,
        content_x,
        cy,
        content_w,
        cand.title,
        13.0,
        if cand.selectable { INK } else { INK2 },
        19.0,
    ) + 5.0;
    // 胶囊行
    let mut px = content_x;
    let add_pill = |px: &mut f32, label: &str, fg: Color32, bg: Color32, border: Color32| {
        let w = pages::pill_w(label, 9.0, 16.0);
        widgets::pill(
            p,
            c.rect(*px, cy, w, 21.0),
            label,
            fg,
            bg,
            Some(border),
            c.px(9.0),
        );
        *px += w + 5.0;
    };
    if !cand.diff.is_empty() {
        add_pill(
            &mut px,
            cand.diff,
            SKY,
            with_alpha(SKY, 24),
            with_alpha(SKY, 100),
        );
    }
    add_pill(
        &mut px,
        "AI 生成 · 演示样例",
        VIOLET,
        with_alpha(VIOLET, 22),
        with_alpha(VIOLET, 100),
    );
    if cand.verdict_ok {
        add_pill(
            &mut px,
            cand.verdict,
            OK,
            with_alpha(OK, 24),
            with_alpha(OK, 100),
        );
    } else {
        add_pill(
            &mut px,
            cand.verdict,
            DANGER,
            with_alpha(DANGER, 22),
            with_alpha(DANGER, 100),
        );
    }
    if !cand.badge.is_empty() {
        let bw = pages::pill_w(cand.badge, 9.0, 16.0);
        widgets::pill(
            p,
            c.rect(ix + iw - bw, cy, bw, 21.0),
            cand.badge,
            MUTED,
            PANEL2,
            Some(LINE),
            c.px(9.0),
        );
    }
    cy += 21.0 + 5.0;
    // 改动说明 / 未过原因
    if !desc_text.is_empty() {
        cy += pages::para(
            p, c, content_x, cy, content_w, &desc_text, 11.0, MUTED, 16.5,
        ) + 3.0;
    }
    if !cand.error_line.is_empty() {
        cy += pages::para(
            p,
            c,
            content_x,
            cy,
            content_w,
            cand.error_line,
            11.0,
            DANGER,
            16.5,
        ) + 3.0;
    }
    // 五项校验小胶囊
    let mut qx = content_x;
    for (name, ok) in &cand.checks {
        let label = format!("{name} {}", if *ok { "√" } else { "×" });
        let w = pages::pill_w(&label, 8.5, 12.0);
        let (fg, bg, border) = if *ok {
            (OK, with_alpha(OK, 18), with_alpha(OK, 80))
        } else {
            (DANGER, with_alpha(DANGER, 18), with_alpha(DANGER, 90))
        };
        widgets::pill(
            p,
            c.rect(qx, cy, w, 19.0),
            &label,
            fg,
            bg,
            Some(border),
            c.px(8.5),
        );
        qx += w + 4.0;
    }
    cy += 19.0 + 4.0;
    // 依据行
    pages::para(p, c, content_x, cy, content_w, cand.basis, 9.5, MUTED, 14.5);

    if resp.clicked() {
        if cand.selectable {
            st.echo_toggle_candidate();
        } else {
            st.toast.show("校验未过（唯一性）：不可勾选");
        }
    }
    h + 10.0
}

/// 四阶全部通过（mastered）：完成态（§6 未出图状态）。
fn draw_mastered(ui: &mut Ui, c: &Canvas, st: &mut AppState, y: f32, has_other: bool) {
    let p = ui.painter().with_clip_rect(c.bounds());
    let card_y = y + 6.0;
    let card_h = 190.0;
    widgets::card(
        &p,
        c.rect(14.0, card_y, 362.0, card_h),
        16.0,
        with_alpha(PANEL, 232),
        Some(with_alpha(OK, 110)),
    );
    widgets::star_icon(
        &p,
        c.pt(195.0, card_y + 46.0),
        c.px(13.0),
        with_alpha(OK, 210),
    );
    text(
        &p,
        c.pt(195.0, card_y + 84.0),
        Align2::CENTER_CENTER,
        "四阶全部通过",
        c.px(17.0),
        OK,
    );
    text(
        &p,
        c.pt(195.0, card_y + 112.0),
        Align2::CENTER_CENTER,
        "已移入「我的行囊」",
        c.px(13.0),
        INK,
    );
    pages::para_centered(
        &p,
        c,
        195.0,
        card_y + 130.0,
        310.0,
        "四阶全部通过后提示移入「我的行囊」（P2 页面待后续批次实现）。",
        10.0,
        MUTED,
        16.0,
    );
    let home = widgets::button(
        ui,
        c.rect(14.0, card_y + card_h + 12.0, 174.0, 40.0),
        "回到今日任务",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let next_label = if has_other {
        "看下一条"
    } else {
        "去热身小练"
    };
    let next = widgets::button(
        ui,
        c.rect(202.0, card_y + card_h + 12.0, 174.0, 40.0),
        next_label,
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    if home.clicked() {
        st.goto(Screen::Home);
    }
    if next.clicked() {
        if has_other {
            let n = st.echo_entry_count();
            st.echo_select((st.echo.selected + 1).min(n.saturating_sub(1)));
        } else {
            st.goto(Screen::Warmup);
        }
    }
    if !st.remote.is_ready() {
        text(
            &p,
            c.pt(195.0, card_y + card_h + 74.0),
            Align2::CENTER_CENTER,
            "演示数据（自编）· 本地推进只存在内存，不写入服务端",
            c.px(8.8),
            with_alpha(DIM, 210),
        );
    }
    let p2 = ui.painter().with_clip_rect(c.bounds());
    pages::tabbar(ui, c, &p2, st);
}

/// 在线但回响为空：空态（不显示假条目）。
fn draw_empty(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    text(
        &p,
        c.pt(18.0, 62.0),
        Align2::LEFT_CENTER,
        "回响 · 四阶链",
        c.px(21.0),
        INK,
    );
    let pw = pages::pill_w("0 条", 10.0, 22.0);
    widgets::pill(
        &p,
        c.rect(374.0 - pw, 42.0, pw, 26.0),
        "0 条",
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(10.0),
    );
    widgets::card(
        &p,
        c.rect(22.0, 168.0, 346.0, 260.0),
        20.0,
        with_alpha(PANEL, 230),
        Some(LINE),
    );
    widgets::star_icon(&p, c.pt(195.0, 214.0), c.px(13.0), with_alpha(SKY, 150));
    text(
        &p,
        c.pt(195.0, 252.0),
        Align2::CENTER_CENTER,
        "回响里还没有条目",
        c.px(16.0),
        INK,
    );
    pages::para_centered(
        &p,
        c,
        195.0,
        276.0,
        290.0,
        "批阅定稿后可写回回响；热身小练小结的错题可点「加入回响」；也支持手动把错题存入回响。条目从第 1 阶「原题重现」开始四阶重做。",
        10.5,
        MUTED,
        17.5,
    );
    let warm = widgets::button(
        ui,
        c.rect(40.0, 368.0, 150.0, 40.0),
        "去热身小练",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    let home = widgets::button(
        ui,
        c.rect(200.0, 368.0, 150.0, 40.0),
        "回到今日任务",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if warm.clicked() {
        st.goto(Screen::Warmup);
    }
    if home.clicked() {
        st.goto(Screen::Home);
    }
    pages::para_centered(
        &p,
        c,
        195.0,
        446.0,
        350.0,
        "四阶：一阶原题重现 → 二阶改题试炼 → 三阶同类挑战 → 四阶强基 · 清北参考。",
        9.5,
        DIM,
        15.5,
    );
    pages::tabbar(ui, c, &p, st);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_date_reads_month_and_day() {
        assert_eq!(short_date("2026-12-30T22:00:00Z"), "12-30");
        assert_eq!(short_date(""), "—");
        assert_eq!(short_date("短"), "短");
    }

    #[test]
    fn demo_candidates_cover_pass_and_blocked_states() {
        assert_eq!(DEMO_CANDIDATES.len(), 2);
        let ok = &DEMO_CANDIDATES[0];
        assert!(ok.selectable);
        assert!(ok.verdict_ok);
        assert!(ok.checks.iter().all(|(_, passed)| *passed));
        assert_eq!(ok.verdict, "校验 5 / 5 通过");
        let bad = &DEMO_CANDIDATES[1];
        assert!(!bad.selectable);
        assert!(!bad.verdict_ok);
        assert_eq!(bad.checks.iter().filter(|(_, p)| *p).count(), 4);
        assert!(bad.error_line.contains("唯一性未过"));
        assert!(bad.error_line.contains("不可勾选"));
        // 所有候选都标「演示样例」，不宣称真实 AI 生成。
        assert!(ok.basis.contains("演示样例"));
        assert!(bad.basis.contains("演示样例"));
    }

    #[test]
    fn stage_names_follow_four_stage_chain() {
        assert_eq!(
            STAGE_NAMES,
            ["原题重现", "改题试炼", "同类挑战", "同方法难题"]
        );
    }
}
