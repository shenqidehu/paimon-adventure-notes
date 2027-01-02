//! D-06 录入校对工位：三栏 318 / 1fr / 300（原图对照 / 结构化字段 / 校验提示）。
//!
//! 状态：待校对（pending）/ 已校对（edited）/ 锁定（submitted）/ 丢弃（discarded）可切换（本地状态）；
//! 字段只读时不再接收输入；状态只能经把关台流转；提交审核需 rubric.scoring_points 已填。

use egui::{Align2, Color32, Sense, Stroke, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote;
use crate::ui::state::{DesktopState, INNER_X0, ItemState, Page};

const BODY_Y: f32 = 108.0;
/// 三栏（原图对照 / 结构化字段 / 校验提示）宽度比例：1440 宽时为 318 / 538 / 300。
const COL_RATIOS: [f32; 3] = [318.0 / 1156.0, 538.0 / 1156.0, 300.0 / 1156.0];

/// 响应式三栏：按可用宽等比例分配，列间隔 14。
fn cols(c: &Canvas) -> (f32, f32, f32, f32, f32, f32) {
    let avail = (c.inner_w() - 28.0).max(700.0);
    let w1 = avail * COL_RATIOS[0];
    let w2 = avail * COL_RATIOS[1];
    let w3 = avail - w1 - w2;
    let x1 = INNER_X0;
    let x2 = x1 + w1 + 14.0;
    let x3 = x2 + w2 + 14.0;
    (x1, w1, x2, w2, x3, w3)
}

/// 三栏面板高度：到主内容底部（1440×900 时 744）。
fn body_h(c: &Canvas) -> f32 {
    (c.bottom() - BODY_Y).max(360.0)
}

/// 绘制 D-06。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    // 已连接服务端：显示真实录入条目（离线时保持原演示态）。
    if st.remote.is_ready() {
        draw_real(ui, c, st);
        return;
    }
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let (col1_x, col1_w, col2_x, col2_w, col3_x, col3_w) = cols(c);
    let body_h = body_h(c);

    // ---------- 流程条（位置指示，当前站 7s 呼吸） ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        kit::flow_bar(
            &p,
            c,
            INNER_X0,
            82.0,
            c.inner_w(),
            &demo::PROOF_FLOW,
            st.time,
            reduce,
        );
    });

    // ---------- 左栏：原图对照 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col1_x, BODY_Y, col1_w, body_h), 15.0);
        let ix = col1_x + 14.0;
        let iw = col1_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "原图对照",
            "第 2 页 / 共 3 页",
        );
        // 答卷照片示意：题号框「人工框选」+ 姓名班级打码块「录入时已切掉」
        kit::paper(
            &p,
            c,
            ix,
            BODY_Y + 42.0,
            iw,
            208.0,
            "题 2 · 人工框选",
            "姓名班级 · 录入时已切掉",
            100.0,
            56.0,
        );
        // 识别器提示（warn）
        let note = "识别器：mock · 置信度 0.00 · bbox=null\n题号框没有服务端坐标，由人工拖出并如实标注「人工框选」；姓名班级位置固定打码，不提供「显示原文」。";
        let nh = kit::note_h(&p, c, note, iw, 10.5).max(50.0);
        let mut y = BODY_Y + 42.0 + 208.0 + 10.0;
        kit::note_line(&p, c, ix, y, iw, nh, note, NoteKind::Warn, 10.5);
        y += nh + 12.0;
        // 条目列表
        let cur = st.current_item;
        for i in 0..3 {
            let ry = y + i as f32 * 44.0;
            let row = c.rect(ix, ry, iw, 40.0);
            let id = ui.scope_id().with(("d06-item", i));
            let resp = ui.interact(row, id, Sense::click());
            let active = cur == i;
            if active {
                p.rect_filled(row, q1_ui::theme::cr(8.0), with_alpha(GOLD, 20));
            } else if resp.hovered() {
                p.rect_filled(row, q1_ui::theme::cr(8.0), with_alpha(SKY, 16));
            }
            let state = st.item_states[i];
            let (dotc, sub_t, pill_fg, pill_bg) = match state {
                ItemState::Locked => (OK, "已提交 · 锁定", MUTED, with_alpha(PANEL2, 200)),
                ItemState::Edited => (GOLD, "已校对 · 字段圆点全亮", GOLD, with_alpha(GOLD, 22)),
                ItemState::Pending => (SKY, "待校对 · 字段圆点全亮", SKY, with_alpha(SKY, 22)),
                ItemState::Discarded => (
                    DANGER,
                    "已丢弃 · 不可改不可提交",
                    DANGER,
                    with_alpha(DANGER, 22),
                ),
            };
            let (sub_t, pill_fg, pill_bg) = if active {
                match state {
                    ItemState::Locked => ("已提交 · 锁定", pill_fg, pill_bg),
                    ItemState::Discarded => ("已丢弃 · 当前", pill_fg, pill_bg),
                    ItemState::Edited => ("已校对 · 当前", pill_fg, pill_bg),
                    ItemState::Pending => ("待校对 · 当前", pill_fg, pill_bg),
                }
            } else {
                (sub_t, pill_fg, pill_bg)
            };
            widgets::dot_label(&p, c.pt(ix + 8.0, ry + 14.0), dotc, "", c.px(11.0), dotc);
            text(
                &p,
                c.pt(ix + 20.0, ry + 14.0),
                Align2::LEFT_CENTER,
                format!("题 {}", i + 1),
                c.px(12.5),
                if active { INK } else { MUTED },
            );
            text(
                &p,
                c.pt(ix + 20.0, ry + 30.0),
                Align2::LEFT_CENTER,
                sub_t,
                c.px(10.5),
                MUTED,
            );
            let label = match state {
                ItemState::Locked => "锁定",
                ItemState::Edited => {
                    if active {
                        "当前"
                    } else {
                        "已校对"
                    }
                }
                ItemState::Pending => "待校对",
                ItemState::Discarded => "丢弃",
            };
            let pw = kit::pill_w(label, 10.5);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 9.0, pw, 21.0),
                label,
                pill_fg,
                pill_bg,
                Some(with_alpha(pill_fg, 110)),
                c.px(10.5),
            );
            if resp.clicked() {
                st.select_item(i);
            }
        }
        let why = "条目状态：待校对 → 已校对 → 提交审核锁定；丢弃后不可改不可提交。题 1 已提交审核，只读 + 锁标。";
        kit::para(&p, c, ix, y + 3.0 * 44.0 + 8.0, iw, why, 10.5, DIM, 16.5);
    });

    // ---------- 中栏：结构化字段 ----------
    let can_edit = st.proof_can_edit();
    let state_now = st.item_state();
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col2_x, BODY_Y, col2_w, body_h), 15.0);
        let ix = col2_x + 14.0;
        let iw = col2_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "结构化字段",
            "PATCH /api/v1/ingest/items/{id} · 按 payload 真实字段顺序",
        );
        let mut y = BODY_Y + 42.0;
        // 题干
        field_label(
            &p,
            c,
            ix,
            y,
            "题干 stem.text",
            true,
            !st.stem_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.stem_input,
            "必填",
            12.0,
            can_edit,
        );
        y += 40.0;
        // 公式 + 图
        let fig_w = 120.0;
        let col_w = (iw - 10.0 - fig_w).max(80.0);
        field_label(&p, c, ix, y, "公式 stem.latex", false, true, "");
        field_label(
            &p,
            c,
            ix + col_w + 10.0,
            y,
            "图 stem.figure_refs",
            false,
            true,
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            col_w,
            30.0,
            &mut st.formula_input,
            "",
            12.0,
            can_edit,
        );
        let _ = kit::text_field(
            ui,
            c,
            ix + col_w + 10.0,
            y,
            fig_w,
            30.0,
            &mut st.figure_input,
            "",
            12.0,
            can_edit,
        );
        y += 40.0;
        // 选项 + 答案
        let ans_w = 118.0;
        let opt_w = (iw - 10.0 - ans_w).max(80.0);
        field_label(&p, c, ix, y, "选项 options", false, true, "");
        field_label(
            &p,
            c,
            ix + opt_w + 10.0,
            y,
            "答案 answer",
            true,
            !st.answer_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            opt_w,
            30.0,
            &mut st.options_input,
            "",
            12.0,
            can_edit,
        );
        let _ = kit::text_field(
            ui,
            c,
            ix + opt_w + 10.0,
            y,
            ans_w,
            30.0,
            &mut st.answer_input,
            "必填",
            12.0,
            can_edit,
        );
        y += 40.0;
        // 解析
        field_label(&p, c, ix, y, "解析 analysis.steps", false, true, "");
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.analysis_input,
            "",
            12.0,
            can_edit,
        );
        y += 40.0;
        // 评分细则（未填 warn）
        let rubric_filled = !st.rubric_input.trim().is_empty();
        field_label(
            &p,
            c,
            ix,
            y,
            "评分细则 rubric.scoring_points",
            true,
            rubric_filled,
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.rubric_input,
            "未填 · 提交时会拦（服务端必填口径）",
            12.0,
            can_edit,
        );
        if !rubric_filled {
            text(
                &p,
                c.pt(ix + 2.0, y + 39.0),
                Align2::LEFT_CENTER,
                "未填 · 提交时会拦（422 INGEST_PAYLOAD_INCOMPLETE）",
                c.px(10.5),
                WARN,
            );
            y += 64.0;
        } else {
            y += 40.0;
        }
        // 知识点 / 题型 / 思考方式 / 素养
        field_label(
            &p,
            c,
            ix,
            y,
            "知识点 / 题型 / 思考方式 / 素养",
            false,
            true,
            "",
        );
        y += 16.0;
        let mut cx = ix;
        for (i, tag) in demo::PROOF_TAGS.iter().enumerate() {
            let gold = i < 2;
            let (fg, bg) = if gold {
                (GOLD, with_alpha(GOLD, 22))
            } else {
                (MUTED, with_alpha(PANEL2, 200))
            };
            cx += kit::pill_at(
                &p,
                c,
                cx,
                y + 9.0,
                tag,
                fg,
                bg,
                Some(with_alpha(fg, 110)),
                10.5,
            ) + 5.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            cx,
            y + 9.0,
            "＋",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            10.5,
        );
        y += 30.0;
        // 难度 + 归属
        let half = (iw - 10.0) * 0.5;
        field_label(&p, c, ix, y, "难度 difficulty", false, true, "");
        field_label(
            &p,
            c,
            ix + half + 10.0,
            y,
            "归属 ownership",
            false,
            true,
            "",
        );
        y += 14.0;
        let mut diff_txt = "basic · 基础".to_string();
        let mut own_txt = "local · 本地".to_string();
        let _ = kit::text_field(ui, c, ix, y, half, 30.0, &mut diff_txt, "", 12.0, false);
        let _ = kit::text_field(
            ui,
            c,
            ix + half + 10.0,
            y,
            half,
            30.0,
            &mut own_txt,
            "",
            12.0,
            false,
        );
        y += 40.0;
        // 出处签
        field_label(&p, c, ix, y, "出处签 sources", false, true, "");
        y += 15.0;
        let sw = kit::pill_at(
            &p,
            c,
            ix,
            y + 9.0,
            "A 级 · 自建内容 · 定位：第 2 页 / 题 2",
            SKY,
            with_alpha(SKY, 20),
            Some(with_alpha(SKY, 90)),
            10.5,
        );
        let _ = kit::pill_at(
            &p,
            c,
            ix + sw + 5.0,
            y + 9.0,
            "＋",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            10.5,
        );
        y += 28.0;
        // 状态（只读）
        field_label(
            &p,
            c,
            ix,
            y,
            "状态 status",
            false,
            true,
            "只读 · 状态只能经把关台流转（PATCH 传 status 一律 422）",
        );
        y += 14.0;
        let mut sv = state_now.status_value().to_string();
        let _ = kit::text_field(ui, c, ix, y, iw, 30.0, &mut sv, "", 12.0, false);
        let _ = (can_edit, INK2, INK, LINE);
    });

    // ---------- 右栏：校验提示 ----------
    let rubric_filled = !st.rubric_input.trim().is_empty();
    let can_submit = st.proof_can_submit();
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col3_x, BODY_Y, col3_w, body_h), 15.0);
        let ix = col3_x + 14.0;
        let iw = col3_w - 28.0;
        kit::section(&p, c, ix, BODY_Y + 24.0, iw, "校验提示", "两组分开");
        let mut y = BODY_Y + 44.0;
        kit::klabel(&p, c, ix, y, "服务端会拦（现状已有）");
        y += 12.0;
        for (title, desc, danger) in demo::PROOF_SERVER_CHECKS {
            let dotc = if danger { DANGER } else { WARN };
            widgets::dot_label(&p, c.pt(ix + 4.0, y + 10.0), dotc, "", c.px(10.5), dotc);
            text(
                &p,
                c.pt(ix + 16.0, y + 10.0),
                Align2::LEFT_CENTER,
                title,
                c.px(12.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, y + 26.0),
                Align2::LEFT_CENTER,
                desc,
                c.px(10.5),
                MUTED,
            );
            y += 40.0;
        }
        y += 4.0;
        kit::klabel(&p, c, ix, y, "本地预检（服务端尚未提供）");
        y += 12.0;
        for (title, desc) in demo::PROOF_LOCAL_CHECKS {
            widgets::dot_label(&p, c.pt(ix + 4.0, y + 10.0), SKY, "", c.px(10.5), SKY);
            text(
                &p,
                c.pt(ix + 16.0, y + 10.0),
                Align2::LEFT_CENTER,
                title,
                c.px(12.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, y + 26.0),
                Align2::LEFT_CENTER,
                desc,
                c.px(10.5),
                MUTED,
            );
            y += 38.0;
        }
        y += 6.0;
        // 提交前不完整字段提示
        let (msg, kind) = if rubric_filled {
            ("必填字段齐全 · 可提交审核", NoteKind::Ok)
        } else {
            ("提交前不完整字段：rubric.scoring_points", NoteKind::Warn)
        };
        let nh = kit::note_h(&p, c, msg, iw, 11.0).max(30.0);
        kit::note_line(&p, c, ix, y, iw, nh, msg, kind, 11.0);
        y += nh + 12.0;
        // 按钮
        let bw = (iw - 8.0) * 0.5;
        if kit::btn(
            ui,
            c,
            ix,
            y,
            bw,
            32.0,
            "保存校对",
            ButtonKind::Ghost,
            reduce,
            can_edit,
        ) {
            st.save_proof();
        }
        if kit::btn(
            ui,
            c,
            ix + bw + 8.0,
            y,
            bw,
            32.0,
            "丢弃条目",
            ButtonKind::Danger,
            reduce,
            can_edit,
        ) {
            st.discard_item();
        }
        y += 40.0;
        if kit::btn(
            ui,
            c,
            ix,
            y,
            iw,
            34.0,
            "提交审核",
            ButtonKind::Primary,
            reduce,
            can_submit,
        ) {
            st.submit_proof();
        }
        y += 44.0;
        let why = match state_now {
            ItemState::Locked => {
                "条目已提交审核 · 锁定只读（409 INGEST_ITEM_LOCKED）：状态只能经把关台流转。"
            }
            ItemState::Discarded => "条目已丢弃 · 不可改不可提交（409 INGEST_ITEM_DISCARDED）。",
            _ if !st.server_connected => "未连接服务端 · 仅本地编辑；提交审核需连接服务端。",
            _ => {
                "提交后单事务建草稿题 → pending_review（version=2）→ 写审计 → 条目锁定。需另一位管理员审核。"
            }
        };
        let why_col = if state_now == ItemState::Locked || state_now == ItemState::Discarded {
            WARN
        } else {
            DIM
        };
        kit::para(&p, c, ix, y, iw, why, 10.5, why_col, 16.5);
        let _ = (OK, Page::Proofread, with_alpha(GOLD, 10));
    });
}

/// 字段标签：名称 + 必填标记 + 完成圆点 + 可选 hint。
#[allow(clippy::too_many_arguments)]
fn field_label(
    p: &egui::Painter,
    c: &Canvas,
    x: f32,
    y: f32,
    label: &str,
    required: bool,
    done: bool,
    hint: &str,
) {
    let r = text(p, c.pt(x, y), Align2::LEFT_CENTER, label, c.px(12.0), MUTED);
    let mut cx = (r.right() - c.origin.x) / c.scale + 6.0;
    if required {
        text(
            p,
            c.pt(cx, y),
            Align2::LEFT_CENTER,
            "必填",
            c.px(10.5),
            WARN,
        );
        cx += kit::est_w("必填", 10.5) + 6.0;
    }
    // 完成圆点：未完成 = warn 实心；已完成 = 空心细圈
    if done {
        p.circle_stroke(
            c.pt(cx + 3.0, y),
            c.px(3.0),
            Stroke::new(c.px(1.0), with_alpha(DIM, 200)),
        );
    } else {
        p.circle_filled(c.pt(cx + 3.0, y), c.px(3.0), WARN);
    }
    if !hint.is_empty() {
        text(
            p,
            c.pt(cx + 12.0, y),
            Align2::LEFT_CENTER,
            hint,
            c.px(10.5),
            DIM,
        );
    }
    let _ = (INK, OK, Color32::TRANSPARENT);
}

/// 已连接服务端：D-06 真实录入条目（只读字段 + 提交审核）。
fn draw_real(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let (col1_x, col1_w, col2_x, col2_w, col3_x, col3_w) = cols(c);
    let body_h = body_h(c);
    let items = st.real_ingest_items();
    let idx = if items.is_empty() {
        0
    } else {
        st.real_item_idx.min(items.len() - 1)
    };
    if !items.is_empty() && st.stem_input.is_empty() {
        st.select_real_item(idx);
    }
    let items = st.real_ingest_items();
    let current = items.get(idx).cloned();
    // 可编辑 / 可提交：非 submitted、非 discarded，且没有在途请求。
    let can_edit = current
        .as_ref()
        .is_some_and(|it| !matches!(it.status.as_str(), "submitted" | "discarded"))
        && !st.proof_busy;
    let can_submit = can_edit;

    // ---------- 流程条（位置指示） ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        kit::flow_bar(
            &p,
            c,
            INNER_X0,
            82.0,
            c.inner_w(),
            &demo::PROOF_FLOW,
            st.time,
            reduce,
        );
    });

    // ---------- 左栏：真实条目列表 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col1_x, BODY_Y, col1_w, body_h), 15.0);
        let ix = col1_x + 14.0;
        let iw = col1_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "录入条目（真实）",
            "GET /ingest/batches/{id} → items",
        );
        let mut y = BODY_Y + 48.0;
        if items.is_empty() {
            widgets::paragraph(
                &p,
                c.rect(ix, y, iw, 80.0),
                "当前批次没有条目。请先在「数据上传 / 导入」选择有页面与条目的批次。",
                c.px(11.5),
                DIM,
                c.px(17.0),
            );
            return;
        }
        for (i, it) in items.iter().enumerate() {
            if y + 46.0 > BODY_Y + body_h - 110.0 {
                break;
            }
            let rr = c.rect(ix, y, iw, 42.0);
            let resp = ui.interact(rr, ui.scope_id().with(("d06-real-item", i)), Sense::click());
            let active = i == idx;
            if active {
                p.rect_filled(rr, q1_ui::theme::cr(8.0), with_alpha(GOLD, 20));
                kit::outline(&p, rr, 8.0, with_alpha(GOLD, 130));
            } else if resp.hovered() {
                p.rect_filled(rr, q1_ui::theme::cr(8.0), with_alpha(SKY, 16));
            }
            let (dotc, pill_fg) = match it.status.as_str() {
                "submitted" => (OK, MUTED),
                "edited" => (GOLD, GOLD),
                "discarded" => (DANGER, DANGER),
                _ => (SKY, SKY),
            };
            widgets::dot_label(&p, c.pt(ix + 8.0, y + 14.0), dotc, "", c.px(11.0), dotc);
            text(
                &p,
                c.pt(ix + 20.0, y + 14.0),
                Align2::LEFT_CENTER,
                format!("条目 {} · {}", it.item_no, it.status),
                c.px(12.0),
                if active { INK } else { INK2 },
            );
            text(
                &p,
                c.pt(ix + 20.0, y + 30.0),
                Align2::LEFT_CENTER,
                format!(
                    "v{} · {} · {}",
                    it.version,
                    remote::clip_chars(&it.id, 18),
                    remote::clip_chars(&it.stem_text, 16)
                ),
                c.px(10.5),
                MUTED,
            );
            let _ = pill_fg;
            if resp.clicked() {
                st.select_real_item(i);
            }
            y += 44.0;
        }
        let why = "点条目把真实 payload 回填到中栏；题干与答案可改，右栏「保存校对」走 PATCH /ingest/items/{id}（成功 status=edited、version+1），「提交审核」走 POST …/submit。其余字段只读。";
        kit::para(&p, c, ix, BODY_Y + body_h - 76.0, iw, why, 10.5, DIM, 16.5);
    });

    // ---------- 中栏：结构化字段（只读） ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col2_x, BODY_Y, col2_w, body_h), 15.0);
        let ix = col2_x + 14.0;
        let iw = col2_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "结构化字段（题干 / 答案可改）",
            "PATCH /ingest/items/{id}：只更新 stem.text 与 answer，其余只读",
        );
        let Some(it) = &current else {
            widgets::paragraph(
                &p,
                c.rect(ix, BODY_Y + 48.0, iw, 60.0),
                "没有选中的真实条目。",
                c.px(11.5),
                DIM,
                c.px(17.0),
            );
            return;
        };
        let mut y = BODY_Y + 44.0;
        field_label(
            &p,
            c,
            ix,
            y,
            "题干 stem.text",
            false,
            !st.stem_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.stem_input,
            "（空）",
            11.5,
            can_edit,
        );
        y += 37.0;
        field_label(
            &p,
            c,
            ix,
            y,
            "公式 stem.latex",
            false,
            !st.formula_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.formula_input,
            "（空）",
            11.5,
            false,
        );
        y += 37.0;
        field_label(
            &p,
            c,
            ix,
            y,
            "图引用 stem.figure_refs",
            false,
            !st.figure_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.figure_input,
            "（空）",
            11.5,
            false,
        );
        y += 37.0;
        field_label(
            &p,
            c,
            ix,
            y,
            "选项 options",
            false,
            !st.options_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.options_input,
            "（空）",
            11.5,
            false,
        );
        y += 37.0;
        field_label(
            &p,
            c,
            ix,
            y,
            "答案 answer",
            false,
            !st.answer_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.answer_input,
            "（空）",
            11.5,
            can_edit,
        );
        y += 37.0;
        field_label(
            &p,
            c,
            ix,
            y,
            "解析 analysis.steps",
            false,
            !st.analysis_input.trim().is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.analysis_input,
            "（空）",
            11.5,
            false,
        );
        y += 37.0;
        let rubric_filled = !st.rubric_input.trim().is_empty();
        field_label(
            &p,
            c,
            ix,
            y,
            "评分细则 rubric.scoring_points",
            false,
            rubric_filled,
            "",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.rubric_input,
            "（空）",
            11.5,
            false,
        );
        y += 37.0;
        let mut kp = it.knowledge_points.clone();
        field_label(
            &p,
            c,
            ix,
            y,
            "知识点 knowledge_points",
            false,
            !kp.is_empty(),
            "",
        );
        y += 14.0;
        let _ = kit::text_field(ui, c, ix, y, iw, 30.0, &mut kp, "（空）", 11.5, false);
        y += 37.0;
        let mut sv = format!("{} · v{}", it.status, it.version);
        field_label(
            &p,
            c,
            ix,
            y,
            "状态 status",
            false,
            true,
            "只读 · 状态只能经把关台流转",
        );
        y += 14.0;
        let _ = kit::text_field(ui, c, ix, y, iw, 30.0, &mut sv, "", 11.5, false);
        let _ = y;
    });

    // ---------- 右栏：提交审核 ----------
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col3_x, BODY_Y, col3_w, body_h), 15.0);
        let ix = col3_x + 14.0;
        let iw = col3_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "提交审核（真实）",
            "POST /api/v1/ingest/items/{id}/submit",
        );
        let mut y = BODY_Y + 48.0;
        if let Some(it) = &current {
            kit::kv(&p, c, ix, y, "条目", &remote::clip_chars(&it.id, 26));
            y += 24.0;
            kit::kv(
                &p,
                c,
                ix,
                y,
                "状态",
                &format!("{} · v{}", it.status, it.version),
            );
            y += 24.0;
            if !it.question_id.is_empty() {
                kit::kv(
                    &p,
                    c,
                    ix,
                    y,
                    "题目",
                    &remote::clip_chars(&it.question_id, 26),
                );
                y += 24.0;
            }
        } else {
            text(
                &p,
                c.pt(ix, y),
                Align2::LEFT_CENTER,
                "没有选中的真实条目",
                c.px(12.0),
                DIM,
            );
            y += 24.0;
        }
        let note = "保存校对：PATCH /ingest/items/{id}，只改 stem.text 与 answer（其余字段只读带回原值）→ 成功后 status=edited、version+1。提交审核：POST …/submit → 单事务建草稿题并置 pending_review → 条目 submitted 锁定。服务端会拦：422 INGEST_PAYLOAD_INCOMPLETE / VALIDATION_ERROR、409 QUESTION_DUPLICATE、409 INGEST_ITEM_LOCKED / DISCARDED；失败保留输入并 toast 显示。";
        let nh = kit::note_h(&p, c, note, iw, 10.5).max(76.0);
        kit::note_line(&p, c, ix, y, iw, nh, note, NoteKind::Info, 10.5);
        y += nh + 12.0;
        if kit::btn(
            ui,
            c,
            ix,
            y,
            iw,
            34.0,
            "保存校对（真实）",
            ButtonKind::Ghost,
            reduce,
            can_edit,
        ) {
            st.save_real_item();
        }
        y += 42.0;
        if kit::btn(
            ui,
            c,
            ix,
            y,
            iw,
            36.0,
            "提交审核（真实）",
            ButtonKind::Primary,
            reduce,
            can_submit,
        ) {
            st.submit_real_item();
        }
        y += 46.0;
        kit::para(
            &p,
            c,
            ix,
            y,
            iw,
            "在途时按钮置灰防重复；submitted / discarded 条目不可编辑、不可提交。错误提示见 Toast（含 HTTP 状态与错误码）。",
            10.5,
            DIM,
            16.5,
        );
    });
}
