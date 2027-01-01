//! M-16 拍试卷 → 新星点候选（P2 · 演示样例 · 概念扩展）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m16.png`（切题结果 3 题：2 勾选 1 未勾 + 归属建议）
//! 与 `mobile-m16-map.png`（新星点候选落图：虚线金圈 + 「新」+ 候选卡）。
//!
//! **数据口径（概念扩展 · 不宣称真实识别）**：
//! - 服务端没有切题 / 新星点候选接口（录入管线只有 `POST /assets`、`/ingest/...` 的 mock 识别）。
//!   本页全部是自编演示样例（`demo::EXTRACT_CARDS` 三题、`demo::EXTRACT_CANDIDATES` 两个候选），
//!   banner 明写「演示样例 · 概念扩展」「识别器：mock · 置信度 0.00 · 占位识别器」。
//! - 步骤：第 1 / 2 页「拍试卷 · 切题结果」→（「留用 N 题并落图」）→ 第 2 / 2 页「星图 · 新星点候选」；
//!   顶栏返回：落图页回切题结果，切题结果页回上一屏。
//! - 勾选：三题默认 [✓, ✓, 空白]；可点勾选框切换；「只留第 2 题」只勾第 2 题；「丢弃本页」清空并回行囊。
//!   全不勾选时「留用」不可点并提示。
//! - 落图：候选只来自被勾选的来源题（候选 0「弹簧—滑块模型」← 第 2 题；候选 1「碰撞中的能量损失」
//!   ← 第 1 题）；「忽略 / 先放个人库 / 确认加入个人星图」都是本机内存动作（`ExtractState`），
//!   **不写总库、不上传、不调任何接口**；「确认前不写入总库，总库改动走「提交把关台」」。

use egui::{Align2, Color32, Painter, Shape, Stroke, Ui};

use crate::canvas::Canvas;
use crate::demo::{self, ExtractCardDemo};
use crate::pages;
use crate::state::{AppState, CandidateStatus, ExtractStep};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 落图页当前可见且未被忽略的候选数。
fn live_candidates(st: &AppState) -> usize {
    (0..2)
        .filter(|i| {
            st.extract.candidate_visible(*i)
                && st.extract.candidates[*i] != CandidateStatus::Ignored
        })
        .count()
}

/// 绘制 M-16。
pub fn draw_extract(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    handle_scroll(ui, c, st);
    let step = st.extract.step;
    let title = match step {
        ExtractStep::Result => "拍试卷 · 切题结果",
        ExtractStep::Map => "星图 · 新星点候选",
    };
    let right = match step {
        ExtractStep::Result => "第 1 / 2 页".to_owned(),
        ExtractStep::Map => format!("{} 个候选", live_candidates(st)),
    };
    if pages::top_bar(
        ui,
        c,
        &p,
        title,
        Some(right.as_str()),
        step == ExtractStep::Map,
    ) {
        match step {
            ExtractStep::Result => st.back(),
            ExtractStep::Map => st.extract_back_to_result(),
        }
        return;
    }

    match step {
        ExtractStep::Result => draw_result(ui, c, st, &p),
        ExtractStep::Map => draw_map(ui, c, st, &p),
    }
}

// ============================================================================
// 第 1 / 2 页：拍试卷 · 切题结果
// ============================================================================

/// 切题结果页（演示样例）。
fn draw_result(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter) {
    let oy = -st.extract.scroll;
    let checking = st.extract.checked;
    let picked: Vec<Option<&'static str>> = (0..3).map(|i| st.extract_picked_assign(i)).collect();

    // ---- banner：mock 识别器 + 演示样例 · 概念扩展 ----
    let banner = c.rect(16.0, 74.0 + oy, 358.0, 48.0);
    widgets::card(
        p,
        banner,
        12.0,
        with_alpha(PANEL, 226),
        Some(with_alpha(GOLD, 70)),
    );
    widgets::star_icon(p, c.pt(32.0, 92.0 + oy), c.px(6.0), GOLD);
    widgets::star_icon(p, c.pt(38.0, 104.0 + oy), c.px(3.5), with_alpha(GOLD, 180));
    text(
        p,
        c.pt(48.0, 91.0 + oy),
        Align2::LEFT_CENTER,
        "识别器：mock · 置信度 0.00　演示样例 · 概念扩展",
        c.px(11.0),
        INK2,
    );
    text(
        p,
        c.pt(48.0, 107.0 + oy),
        Align2::LEFT_CENTER,
        "当前为占位识别器，切题与归属建议先人工确认",
        c.px(10.5),
        DIM,
    );

    // ---- 标题行：切题结果 · 3 题（自编示例页）｜已勾选 2 / 3 ----
    let checked_n = st.extract.checked_count();
    let hy = 138.0 + oy;
    text(
        p,
        c.pt(18.0, hy),
        Align2::LEFT_CENTER,
        "切题结果 · 3 题（自编示例页）",
        c.px(10.5),
        MUTED,
    );
    text(
        p,
        c.pt(374.0, hy),
        Align2::RIGHT_CENTER,
        format!("已勾选 {checked_n} / 3"),
        c.px(11.0),
        INK2,
    );

    // ---- 三张切题卡（高度动态）----
    let mut y = 150.0;
    for (i, card) in demo::EXTRACT_CARDS.iter().enumerate() {
        let on = checking[i];
        let h = card_height(p, c, card, picked[i]);
        let rect = c.rect(16.0, y + oy, 358.0, h);
        let border = if on {
            with_alpha(GOLD, 96)
        } else {
            with_alpha(LINE, 170)
        };
        let fill = if on {
            with_alpha(PANEL, 234)
        } else {
            with_alpha(PANEL2, 220)
        };
        widgets::card(p, rect, 16.0, fill, Some(border));
        draw_result_card(ui, c, st, p, i, card, y + oy, on, picked[i]);
        y += h + 7.0;
    }

    // ---- 说明条（金框）：候选只写个人库 ----
    let note_text = "候选只写进个人库：确认前不写入总库，\n总库改动走「提交把关台」；姓名、班级等个人信息在录入时打码。";
    let note_lines = widgets::wrap_lines(p, note_text, c.px(11.0), c.px(338.0)).len() as f32;
    let note_h = note_lines * 16.0 + 14.0;
    let note = c.rect(16.0, y + 3.0 + oy, 358.0, note_h);
    widgets::card(
        p,
        note,
        12.0,
        with_alpha(GOLD, 10),
        Some(with_alpha(GOLD, 80)),
    );
    pages::para(
        p,
        c,
        26.0,
        y + 10.0 + oy,
        338.0,
        note_text,
        11.0,
        GOLD,
        16.0,
    );
    y += note_h + 12.0;

    // ---- 底部三按钮：丢弃本页 / 只留第 2 题 / 留用 N 题并落图 ----
    let discard = widgets::button(
        ui,
        c.rect(16.0, y + oy, 76.0, 36.0),
        "丢弃本页",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let keep = widgets::button(
        ui,
        c.rect(100.0, y + oy, 118.0, 36.0),
        "只留第 2 题",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let use_label = format!("留用 {checked_n} 题并落图");
    let use_btn = widgets::button(
        ui,
        c.rect(226.0, y + oy, 148.0, 36.0),
        &use_label,
        ButtonKind::Primary,
        st.reduce_motion,
        checked_n > 0,
    );
    if discard.clicked() {
        st.extract_discard();
        return;
    }
    if keep.clicked() {
        st.extract_keep_only(1);
        st.toast.show("已只保留第 2 题（本地演示）");
    }
    if use_btn.clicked() {
        st.extract_use_to_map();
    }
    y += 36.0 + 12.0;

    // ---- 尾部说明（随勾选变化）----
    let footer = match (checking[0], checking[1]) {
        (true, true) => {
            "留用后：第 1 题归入「动量守恒」；\n第 2 题生成 1 个新星点候选（虚线金圈 + 「新」）。"
        }
        (false, true) => {
            "留用后：只落第 2 题 →\n生成 1 个新星点候选「弹簧—滑块模型」（虚线金圈 + 「新」）。"
        }
        (true, false) => {
            "留用后：只落第 1 题 →\n生成 1 个新星点候选「碰撞中的能量损失」（虚线金圈 + 「新」）。"
        }
        _ => "未勾选任何题：留用按钮不可点；\n可点勾选框勾选，或丢弃本页。",
    };
    pages::para_centered(p, c, 195.0, y + oy, 350.0, footer, 10.5, DIM, 16.0);
    y += 34.0;

    clamp_scroll(&mut st.extract.scroll, y + 8.0);
}

/// 一张切题卡的内容（先画背景后调用；`top` 为卡顶逻辑 y）。
#[allow(clippy::too_many_arguments)]
fn draw_result_card(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    p: &Painter,
    idx: usize,
    card: &ExtractCardDemo,
    top: f32,
    on: bool,
    picked: Option<&'static str>,
) {
    let text_main = if on { INK } else { INK2 };
    let text_sub = if on { MUTED } else { with_alpha(MUTED, 200) };

    // ---- 勾选框（点击切换）----
    let cb = ui.interact(
        c.rect(28.0, top + 8.0, 28.0, 28.0),
        ui.scope_id().with(("extract-check", idx)),
        egui::Sense::click(),
    );
    let box_r = c.rect(31.0, top + 11.0, 21.0, 21.0);
    if on {
        p.rect(
            box_r,
            egui::CornerRadius::same(6),
            with_alpha(GOLD, 26),
            Stroke::new(1.4, GOLD),
            egui::StrokeKind::Inside,
        );
        // ✓
        let a = c.pt(36.0, top + 22.0);
        let b = c.pt(40.5, top + 27.0);
        let d = c.pt(49.0, top + 16.0);
        p.line_segment([a, b], Stroke::new(2.0, GOLD));
        p.line_segment([b, d], Stroke::new(2.0, GOLD));
    } else {
        // 半透明 + 中心小点（未勾选）
        p.rect(
            box_r,
            egui::CornerRadius::same(6),
            with_alpha(PANEL2, 200),
            Stroke::new(1.2, with_alpha(MUTED, 130)),
            egui::StrokeKind::Inside,
        );
        p.circle_filled(c.pt(41.5, top + 21.5), c.px(1.6), with_alpha(MUTED, 200));
    }
    if cb.clicked() {
        st.extract_toggle(idx);
    }

    // ---- 标题行：第 N 题 · 题型 + 分值胶囊 ----
    text(
        p,
        c.pt(58.0, top + 20.0),
        Align2::LEFT_CENTER,
        card.heading,
        c.px(13.0),
        if on { text_main } else { MUTED },
    );
    let score_label = if on {
        card.score_label.to_owned()
    } else {
        format!("{} · 未勾选", card.score_label)
    };
    let sw = pages::pill_w(&score_label, 10.0, 20.0);
    if on {
        widgets::pill(
            p,
            c.rect(362.0 - sw, top + 10.0, sw, 22.0),
            &score_label,
            SKY,
            with_alpha(SKY, 24),
            Some(with_alpha(SKY, 100)),
            c.px(10.0),
        );
    } else {
        widgets::pill(
            p,
            c.rect(362.0 - sw, top + 10.0, sw, 22.0),
            &score_label,
            INK2,
            PANEL2,
            Some(LINE),
            c.px(10.0),
        );
    }

    // ---- 题干（自动换行）----
    let stem_lines = pages::para(
        p,
        c,
        58.0,
        top + 39.0,
        300.0,
        card.stem,
        12.0,
        text_sub,
        18.0,
    );
    let cy = top + 39.0 + stem_lines.max(18.0) + 8.0;

    if card.uncertain {
        // 归属不确定：warn 胶囊 + 「不勾选则不落图」。
        let label = "归属不确定 · 待人工指定";
        let w = pages::pill_w(label, 10.0, 18.0);
        widgets::pill(
            p,
            c.rect(58.0, cy, w, 24.0),
            label,
            WARN,
            with_alpha(WARN, 22),
            Some(with_alpha(WARN, 120)),
            c.px(10.0),
        );
        if !on {
            text(
                p,
                c.pt(58.0 + w + 8.0, cy + 12.0),
                Align2::LEFT_CENTER,
                "不勾选则不落图",
                c.px(10.5),
                MUTED,
            );
        }
        return;
    }

    // ---- 知识点归属建议行 + 「改归属」 ----
    text(
        p,
        c.pt(58.0, cy + 11.0),
        Align2::LEFT_CENTER,
        "知识点归属建议",
        c.px(10.0),
        MUTED,
    );
    let adjust = widgets::button(
        ui,
        c.rect(304.0, cy, 58.0, 22.0),
        "改归属",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if adjust.clicked() {
        st.extract_next_assign(idx);
    }

    // ---- 归属建议 chips（自动换行）----
    let chips = chip_layout(card, picked);
    for (label, kind, dx, dy) in &chips {
        let w = pages::pill_w(label, 10.0, 18.0);
        let rect = c.rect(58.0 + dx, cy + 24.0 + dy, w, 24.0);
        match kind {
            0 => widgets::pill(
                p,
                rect,
                label,
                SKY,
                with_alpha(SKY, 30),
                Some(with_alpha(SKY, 120)),
                c.px(10.0),
            ),
            2 => widgets::pill(
                p,
                rect,
                label,
                GOLD,
                with_alpha(GOLD, 20),
                Some(with_alpha(GOLD, 90)),
                c.px(10.0),
            ),
            _ => widgets::pill(p, rect, label, INK2, PANEL2, Some(LINE), c.px(10.0)),
        }
    }
}

/// 归属建议 chips 的布局：返回 (label, kind, dx, dy)。kind：0 选中（sky）/ 1 普通 / 2 新星点候选（金）/
/// 3 归属不确定（warn）。`dx`/`dy` 相对于 chips 区左上（x=58, y=归属行 + 24）。
fn chip_layout(
    card: &ExtractCardDemo,
    picked: Option<&'static str>,
) -> Vec<(String, u8, f32, f32)> {
    let mut out: Vec<(String, u8, f32, f32)> = Vec::new();
    if card.uncertain {
        out.push(("归属不确定 · 待人工指定".to_owned(), 3, 0.0, 0.0));
        return out;
    }
    let max_w = 304.0;
    let mut x = 0.0_f32;
    let mut y = 0.0_f32;
    for a in card.assigns {
        let selected = picked == Some(a.name);
        let label = format!("{} · {}", a.name, a.score);
        let w = pages::pill_w(&label, 10.0, 18.0);
        if x > 0.0 && x + w > max_w {
            x = 0.0;
            y += 28.0;
        }
        out.push((label, if selected { 0 } else { 1 }, x, y));
        x += w + 4.0;
    }
    if !card.candidate_label.is_empty() {
        let label = card.candidate_label.to_owned();
        let w = pages::pill_w(&label, 10.0, 18.0);
        if x > 0.0 && x + w > max_w {
            x = 0.0;
            y += 28.0;
        }
        out.push((label, 2, x, y));
    }
    out
}

/// 切题卡高度（由题干行数、chips 行数动态决定）。
fn card_height(
    p: &Painter,
    c: &Canvas,
    card: &ExtractCardDemo,
    picked: Option<&'static str>,
) -> f32 {
    let stem_lines = widgets::wrap_lines(p, card.stem, c.px(12.0), c.px(300.0))
        .len()
        .max(1) as f32;
    let base = 10.0 + 22.0 + 7.0 + stem_lines * 18.0 + 8.0;
    if card.uncertain {
        base + 24.0 + 10.0
    } else {
        let chips = chip_layout(card, picked);
        let max_dy = chips.iter().map(|x| x.3).fold(0.0_f32, f32::max);
        let chips_h = max_dy + 24.0;
        base + 22.0 + 24.0 + chips_h + 10.0
    }
}

// ============================================================================
// 第 2 / 2 页：星图 · 新星点候选（落图）
// ============================================================================

/// 候选落图页（演示样例）。
fn draw_map(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter) {
    let oy = -st.extract.scroll;
    let checked = st.extract.checked;
    let live = live_candidates(st);

    // 小注（两行）。
    pages::para(
        p,
        c,
        16.0,
        80.0 + oy,
        358.0,
        "候选只在个人库：虚线金圈 +「新」。确认前不写入总库；\n总库改动走「提交把关台」。",
        10.5,
        MUTED,
        16.0,
    );

    // ---- 星图局部（390×300 坐标系，缩放 0.92）----
    let y0 = 122.0;
    let s = 0.92;
    let ox = (390.0 - 390.0 * s) * 0.5;
    let m = |x: f32, y: f32| c.pt(ox + x * s, y0 + oy + y * s);
    let edge = Stroke::new(1.3, with_alpha(SKY, 80));
    for (a, b) in [
        ((60.0, 70.0), (170.0, 110.0)),
        ((170.0, 110.0), (290.0, 66.0)),
        ((170.0, 110.0), (100.0, 200.0)),
        ((170.0, 110.0), (300.0, 180.0)),
        ((290.0, 66.0), (300.0, 180.0)),
    ] {
        p.line_segment([m(a.0, a.1), m(b.0, b.1)], edge);
    }
    // 候选 0（弹簧—滑块模型）← 第 2 题（checked[1]）；候选 1（碰撞中的能量损失）← 第 1 题（checked[0]）。
    let show0 = checked[1] && st.extract.candidates[0] != CandidateStatus::Ignored;
    let show1 = checked[0] && st.extract.candidates[1] != CandidateStatus::Ignored;
    let dashed_gold = Stroke::new(1.3, with_alpha(GOLD, 200));
    if show0 {
        p.extend(Shape::dashed_line(
            &[m(170.0, 110.0), m(232.0, 142.0)],
            dashed_gold,
            c.px(3.0),
            c.px(3.4),
        ));
    }
    if show1 {
        p.extend(Shape::dashed_line(
            &[m(300.0, 180.0), m(322.0, 248.0)],
            dashed_gold,
            c.px(3.0),
            c.px(3.4),
        ));
    }

    // 普通星点 + 标签。
    let blue = with_alpha(SKY, 230);
    for (x, y, label, lx, ly, lsize) in [
        (60.0, 70.0, "动量定理", 60.0, 52.0, 11.0),
        (290.0, 66.0, "碰撞", 290.0, 48.0, 11.0),
        (100.0, 200.0, "反冲", 100.0, 216.0, 11.0),
        (300.0, 180.0, "机械能守恒", 300.0, 196.0, 11.0),
    ] {
        p.circle_filled(m(x, y), c.px(5.0 * s), blue);
        text(
            p,
            m(lx, ly),
            Align2::CENTER_CENTER,
            label,
            c.px(lsize),
            INK2,
        );
    }
    // 当前知识点「动量守恒」：光晕 + 金环 + 金心。
    let sel = m(170.0, 110.0);
    p.circle_filled(sel, c.px(17.0 * s), with_alpha(GOLD, 30));
    p.circle_stroke(sel, c.px(12.0 * s), Stroke::new(1.4, with_alpha(GOLD, 220)));
    p.circle_filled(sel, c.px(7.0 * s), GOLD);
    text(
        p,
        m(170.0, 134.0),
        Align2::CENTER_CENTER,
        "动量守恒",
        c.px(11.5),
        INK,
    );

    // 候选：「新」虚线金圈 + 标签（已确认 → 实线金圈；已忽略 → 不画）。
    let cands = [
        (232.0_f32, 142.0_f32, 232.0, 174.0, 0usize),
        (322.0, 248.0, 304.0, 280.0, 1usize),
    ];
    for (cx, cy, lx, ly, idx) in cands {
        if !st.extract.candidate_visible(idx) {
            continue;
        }
        let status = st.extract.candidates[idx];
        if status == CandidateStatus::Ignored {
            continue;
        }
        let center = m(cx, cy);
        let r = 14.0 * s;
        if status == CandidateStatus::Confirmed {
            p.circle_filled(center, c.px(r), with_alpha(GOLD, 40));
            p.circle_stroke(center, c.px(r), Stroke::new(1.4, GOLD));
            widgets::star_icon(p, center, c.px(5.5), GOLD);
        } else {
            p.circle_filled(center, c.px(r), with_alpha(GOLD, 22));
            let mut pts: Vec<egui::Pos2> = (0..26)
                .map(|k| {
                    let a = k as f32 / 26.0 * std::f32::consts::TAU;
                    egui::pos2(center.x + c.px(r) * a.cos(), center.y + c.px(r) * a.sin())
                })
                .collect();
            if let Some(first) = pts.first().copied() {
                pts.push(first);
            }
            p.extend(Shape::dashed_line(
                &pts,
                Stroke::new(1.4, GOLD),
                c.px(2.6),
                c.px(2.2),
            ));
            text(p, center, Align2::CENTER_CENTER, "新", c.px(10.5), GOLD);
        }
        text(
            p,
            m(lx, ly),
            Align2::CENTER_CENTER,
            demo::EXTRACT_CANDIDATES[idx].name,
            c.px(11.0),
            GOLD,
        );
    }
    // 图例。
    text(
        p,
        m(14.0, 290.0),
        Align2::LEFT_CENTER,
        "虚线金圈 = 新星点候选（仅个人库）",
        c.px(10.0),
        DIM,
    );

    // ---- 候选卡 ----
    let mut y = 410.0;
    if live == 0 {
        let card = c.rect(16.0, y + oy, 358.0, 96.0);
        widgets::card(p, card, 16.0, with_alpha(PANEL, 232), Some(LINE));
        text(
            p,
            c.pt(195.0, y + 36.0 + oy),
            Align2::CENTER_CENTER,
            "没有可落图的新星点候选",
            c.px(13.0),
            INK,
        );
        text(
            p,
            c.pt(195.0, y + 60.0 + oy),
            Align2::CENTER_CENTER,
            "回上一步勾选要留用的题；不勾选则不落图。",
            c.px(11.0),
            MUTED,
        );
        y += 96.0 + 8.0;
    }
    for idx in 0..2 {
        if !st.extract.candidate_visible(idx) {
            continue;
        }
        let cand = &demo::EXTRACT_CANDIDATES[idx];
        let status = st.extract.candidates[idx];
        let lines = widgets::wrap_lines(p, cand.source, c.px(11.0), c.px(310.0))
            .len()
            .max(1) as f32;
        let h = 10.0 + 22.0 + 6.0 + lines * 16.0 + 8.0 + 28.0 + 10.0;
        let rect = c.rect(16.0, y + oy, 358.0, h);
        let border = if status == CandidateStatus::New {
            with_alpha(GOLD, 90)
        } else {
            with_alpha(LINE, 190)
        };
        widgets::card(p, rect, 16.0, with_alpha(PANEL, 232), Some(border));
        let dim = status == CandidateStatus::Ignored;
        text(
            p,
            c.pt(28.0, y + 21.0 + oy),
            Align2::LEFT_CENTER,
            cand.name,
            c.px(13.5),
            if dim { MUTED } else { INK },
        );
        // 右上状态胶囊。
        let (plabel, pfg, pbg, pbd): (&str, Color32, Color32, Color32) = match status {
            CandidateStatus::New => (
                "候选 · 新",
                GOLD,
                with_alpha(GOLD, 24),
                with_alpha(GOLD, 110),
            ),
            CandidateStatus::Staged => (
                "个人库 · 待确认",
                SKY,
                with_alpha(SKY, 24),
                with_alpha(SKY, 110),
            ),
            CandidateStatus::Confirmed => (
                "已加入个人星图",
                OK,
                with_alpha(OK, 24),
                with_alpha(OK, 110),
            ),
            CandidateStatus::Ignored => ("已忽略", MUTED, PANEL2, LINE),
        };
        let pw = pages::pill_w(plabel, 10.0, 20.0);
        widgets::pill(
            p,
            c.rect(362.0 - pw, y + 10.0 + oy, pw, 22.0),
            plabel,
            pfg,
            pbg,
            Some(pbd),
            c.px(10.0),
        );
        pages::para(
            p,
            c,
            28.0,
            y + 38.0 + oy,
            310.0,
            cand.source,
            11.0,
            MUTED,
            16.0,
        );
        let by = y + 10.0 + 22.0 + 6.0 + lines * 16.0 + 8.0 + oy;
        match status {
            CandidateStatus::New | CandidateStatus::Staged => {
                if status == CandidateStatus::New {
                    let ignore = widgets::button(
                        ui,
                        c.rect(28.0, by, 52.0, 26.0),
                        "忽略",
                        ButtonKind::Ghost,
                        st.reduce_motion,
                        true,
                    );
                    if ignore.clicked() {
                        st.extract_candidate_action(idx, 0);
                        continue;
                    }
                    let stage = widgets::button(
                        ui,
                        c.rect(86.0, by, 86.0, 26.0),
                        "先放个人库",
                        ButtonKind::Ghost,
                        st.reduce_motion,
                        true,
                    );
                    if stage.clicked() {
                        st.extract_candidate_action(idx, 1);
                        continue;
                    }
                } else {
                    text(
                        p,
                        c.pt(28.0, by + 13.0),
                        Align2::LEFT_CENTER,
                        "已放个人库 · 未确认",
                        c.px(10.5),
                        SKY,
                    );
                }
                let confirm_kind = if idx == 0 {
                    ButtonKind::Primary
                } else {
                    ButtonKind::Ghost
                };
                let confirm = widgets::button(
                    ui,
                    c.rect(238.0, by, 124.0, 26.0),
                    "确认加入个人星图",
                    confirm_kind,
                    st.reduce_motion,
                    true,
                );
                if confirm.clicked() {
                    st.extract_candidate_action(idx, 2);
                }
            }
            CandidateStatus::Confirmed => {
                text(
                    p,
                    c.pt(28.0, by + 13.0),
                    Align2::LEFT_CENTER,
                    "已加入个人星图（本地演示 · 仅本机内存；不进总库）",
                    c.px(10.5),
                    GOLD,
                );
            }
            CandidateStatus::Ignored => {
                text(
                    p,
                    c.pt(28.0, by + 13.0),
                    Align2::LEFT_CENTER,
                    "已忽略 · 不落图（本地演示）",
                    c.px(10.5),
                    MUTED,
                );
            }
        }
        y += h + 8.0;
    }

    // 尾部说明。
    pages::para_centered(
        p,
        c,
        195.0,
        y + 2.0 + oy,
        340.0,
        "新星点先在个人星图点亮；想进总库 → 在电脑端把关台提交审核。",
        10.5,
        DIM,
        16.0,
    );
    y += 40.0;

    clamp_scroll(&mut st.extract.scroll, y + 8.0);
}

/// 滚动上限：内容底超过可视区（844）才可滚，否则归零。
fn clamp_scroll(scroll: &mut f32, content_bottom: f32) {
    let max = (content_bottom - 844.0).max(0.0);
    if max <= 0.0 {
        *scroll = 0.0;
    } else if *scroll > max {
        *scroll = max;
    } else if *scroll < 0.0 {
        *scroll = 0.0;
    }
}

/// 让 M-16 的两页可拖动 / 滚轮滚动（由 `draw_extract` 包裹调用；默认内容不溢出则无效果）。
pub fn handle_scroll(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let zone = c.rect(14.0, 80.0, 362.0, 760.0);
    let drag = ui.interact(
        zone,
        ui.scope_id().with("extract-scroll"),
        egui::Sense::drag(),
    );
    if drag.dragged() {
        st.extract.scroll = (st.extract.scroll - drag.drag_delta().y / c.scale).max(0.0);
    }
    if ui.rect_contains_pointer(zone) {
        let delta = ui.input(|i| i.smooth_scroll_delta.y);
        if delta != 0.0 {
            st.extract.scroll = (st.extract.scroll - delta / c.scale).max(0.0);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::ExtractState;

    #[test]
    fn demo_extract_cards_match_effect_diagram() {
        assert_eq!(demo::EXTRACT_CARDS.len(), 3);
        let s = ExtractState::default();
        assert_eq!(s.checked, [true, true, false]);
        assert_eq!(s.checked_count(), 2);
        assert_eq!(s.step, ExtractStep::Result);
        assert_eq!(demo::EXTRACT_CARDS[0].heading, "第 1 题 · 选择题");
        assert_eq!(demo::EXTRACT_CARDS[1].heading, "第 2 题 · 解答题");
        assert_eq!(demo::EXTRACT_CARDS[2].heading, "第 3 题 · 填空题");
        assert_eq!(demo::EXTRACT_CARDS[1].score_label, "8 分");
        assert_eq!(demo::EXTRACT_CARDS[2].score_label, "4 分");
        assert!(
            demo::EXTRACT_CARDS[1]
                .candidate_label
                .contains("弹簧—滑块模型")
        );
        assert!(demo::EXTRACT_CARDS[2].uncertain);
        assert!(demo::EXTRACT_CARDS[2].assigns.is_empty());
        // 归属建议：第 1 题 3 个带置信度，第 2 题 2 个。
        assert_eq!(demo::EXTRACT_CARDS[0].assigns.len(), 3);
        assert_eq!(demo::EXTRACT_CARDS[0].assigns[0].name, "动量守恒");
        assert_eq!(demo::EXTRACT_CARDS[0].assigns[0].score, "0.62");
        assert_eq!(demo::EXTRACT_CARDS[1].assigns[0].score, "0.58");
        // 两个候选：弹簧—滑块模型（第 2 题）、碰撞中的能量损失（第 1 题）。
        assert_eq!(demo::EXTRACT_CANDIDATES[0].name, "弹簧—滑块模型");
        assert_eq!(demo::EXTRACT_CANDIDATES[1].name, "碰撞中的能量损失");
        assert!(demo::EXTRACT_CANDIDATES[0].source.contains("第 2 题"));
        assert!(demo::EXTRACT_CANDIDATES[1].source.contains("第 1 题"));
    }

    #[test]
    fn extract_scroll_clamp_helper() {
        let mut s = 30.0;
        clamp_scroll(&mut s, 800.0);
        assert_eq!(s, 0.0, "内容不超过 844 时不可滚");
        let mut s = 999.0;
        clamp_scroll(&mut s, 900.0);
        assert_eq!(s, 56.0);
        let mut s = -5.0;
        clamp_scroll(&mut s, 900.0);
        assert_eq!(s, 0.0);
    }
}
