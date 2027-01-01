//! D-07 把关台审核：筛选胶囊 + 待审列表 3 行（标题摘要）+ 对象详情 + 置灰口径卡 + 决定面板。
//!
//! - 四动作：通过 / 修改后通过 / 驳回 可点（打开确认弹窗，遮罩淡入）；存疑下架置灰「概念扩展」。
//! - 演示视角（admin / 非 admin / 自审 / 非法流转）切换后按钮置灰并写明原因。
//! - 审核意见 2000 字计数；审计时间线 3 条 + 决定后追加记录。

use egui::{Align2, Color32, Sense, Stroke, Ui};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{Decision, DesktopState, INNER_X0, Perspective, ReviewStatus, TOPBAR_H};

const LEFT_W: f32 = 607.6;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const RIGHT_W: f32 = 1184.0 - LEFT_W - 14.0;

/// 绘制 D-07。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;

    // ---------- 筛选行：对象类型 / 状态 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 82.0;
        kit::klabel(&p, c, INNER_X0, y, "对象类型");
        let mut x = INNER_X0 + 56.0;
        let all_label = "全部 3";
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            kit::pill_w(all_label, 10.5).max(52.0),
            24.0,
            all_label,
            st.review_type_filter.is_none(),
            reduce,
        ) {
            st.review_type_filter = None;
        }
        x += 58.0;
        for (i, kind) in demo::REVIEW_KINDS.iter().enumerate() {
            let w = kit::pill_w(kind, 10.5).max(44.0);
            if kit::chip_btn(
                ui,
                c,
                x,
                y - 12.0,
                w,
                24.0,
                kind,
                st.review_type_filter == Some(i),
                reduce,
            ) {
                st.review_type_filter = if st.review_type_filter == Some(i) {
                    None
                } else {
                    Some(i)
                };
            }
            x += w + 6.0;
        }
        x += 12.0;
        kit::klabel(&p, c, x, y, "状态");
        x += 34.0;
        for (i, label) in demo::REVIEW_STATUSES.iter().enumerate() {
            let w = kit::pill_w(label, 10.5).max(44.0);
            let active = st.review_status_filter == i;
            let resp = ui.interact(
                c.rect(x, y - 12.0, w, 24.0),
                ui.scope_id().with(("d07-status", i)),
                Sense::click(),
            );
            let t = if reduce {
                if resp.hovered() { 1.0 } else { 0.0 }
            } else {
                ui.ctx().animate_bool_with_time(
                    ui.scope_id().with(("d07-status-h", i)),
                    resp.hovered(),
                    0.1,
                )
            };
            let (fg, bg, border) = if i == 6 {
                (
                    with_alpha(DIM, 150),
                    with_alpha(PANEL2, 120),
                    with_alpha(LINE, 120),
                )
            } else if active {
                (SKY, with_alpha(SKY, 34), SKY)
            } else {
                (
                    widgets::mix(MUTED, INK, t),
                    widgets::mix(PANEL2, PANEL2, t),
                    widgets::mix(LINE, with_alpha(SKY, 120), t),
                )
            };
            p.rect(
                c.rect(x, y - 12.0, w, 24.0),
                q1_ui::theme::cr(12.0),
                bg,
                Stroke::new(c.px(1.0), border),
                egui::StrokeKind::Inside,
            );
            text(
                &p,
                c.pt(x + w * 0.5, y),
                Align2::CENTER_CENTER,
                *label,
                c.px(10.5),
                fg,
            );
            if resp.clicked() {
                st.review_status_filter = i;
            }
            x += w + 6.0;
        }
    });

    let rows = st.review_visible_rows();
    let sel = if rows.contains(&st.review_selected) {
        st.review_selected
    } else {
        rows.first().copied().unwrap_or(usize::MAX)
    };
    let row = if sel < demo::REVIEW_ROWS.len() {
        Some(&demo::REVIEW_ROWS[sel])
    } else {
        None
    };
    let status_label = st.review_status.label();

    // ---------- 左列上：待审列表 + 对象详情 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        let y = 112.0;
        let w = LEFT_W;
        let h = 420.0;
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        let ix = x + 14.0;
        let iw = w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            y + 24.0,
            iw,
            "待审列表",
            "GET /api/v1/reviews/pending · 已补标题摘要",
        );
        let note =
            "「存疑」筛选为只读占位：服务端尚无存疑状态，选中后列表为空；存疑点先记在审核意见里。";
        kit::note_line(&p, c, ix, y + 38.0, iw, 32.0, note, NoteKind::Warn, 10.5);
        // 表头
        let hy = y + 78.0;
        let cols = [ix + 8.0, ix + 116.0, ix + 232.0, ix + 264.0, ix + 356.0];
        p.rect_filled(
            c.rect(ix, hy, iw, 26.0),
            q1_ui::theme::cr(6.0),
            with_alpha(PANEL2, 180),
        );
        for (i, title) in ["类型", "ID", "版本", "更新时间", "摘要"]
            .iter()
            .enumerate()
        {
            text(
                &p,
                c.pt(cols[i], hy + 13.0),
                Align2::LEFT_CENTER,
                *title,
                c.px(10.5),
                DIM,
            );
        }
        let mut ry = hy + 30.0;
        if rows.is_empty() {
            text(
                &p,
                c.pt(ix + iw * 0.5, ry + 24.0),
                Align2::CENTER_CENTER,
                "没有符合条件的待审对象（存疑筛选为只读占位）",
                c.px(12.0),
                DIM,
            );
        } else {
            for &i in &rows {
                let r = &demo::REVIEW_ROWS[i];
                let rr = c.rect(ix, ry, iw, 38.0);
                let id = ui.scope_id().with(("d07-row", i));
                let resp = ui.interact(rr, id, Sense::click());
                let active = i == sel;
                if active {
                    p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(GOLD, 18));
                    kit::outline(&p, rr, 6.0, with_alpha(GOLD, 130));
                    p.rect_filled(c.rect(ix, ry + 4.0, 2.0, 30.0), q1_ui::theme::cr(1.0), GOLD);
                } else if resp.hovered() {
                    p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(SKY, 12));
                }
                let (fg, bg) = if r.kind == "question" {
                    (GOLD, with_alpha(GOLD, 22))
                } else {
                    (MUTED, with_alpha(PANEL2, 200))
                };
                let pw = kit::pill_w(r.kind, 10.0);
                widgets::pill(
                    &p,
                    c.rect(cols[0], ry + 9.0, pw, 20.0),
                    r.kind,
                    fg,
                    bg,
                    Some(with_alpha(fg, 110)),
                    c.px(10.0),
                );
                widgets::text_mono(
                    &p,
                    c.pt(cols[1], ry + 19.0),
                    Align2::LEFT_CENTER,
                    r.id,
                    c.px(11.0),
                    DIM,
                );
                widgets::text_mono(
                    &p,
                    c.pt(cols[2], ry + 19.0),
                    Align2::LEFT_CENTER,
                    r.version,
                    c.px(11.5),
                    MUTED,
                );
                widgets::text_mono(
                    &p,
                    c.pt(cols[3], ry + 19.0),
                    Align2::LEFT_CENTER,
                    r.updated,
                    c.px(11.0),
                    MUTED,
                );
                text(
                    &p,
                    c.pt(cols[4], ry + 19.0),
                    Align2::LEFT_CENTER,
                    r.summary,
                    c.px(11.0),
                    INK2,
                );
                kit::hline(&p, c, ix, ix + iw, ry + 38.0, with_alpha(LINE, 120));
                if resp.clicked() {
                    st.review_selected = i;
                }
                ry += 40.0;
            }
        }
        let why = "决定 / 下架仅管理员（403 FORBIDDEN）；自审被拒（403 SELF_REVIEW_FORBIDDEN）；摘要列显示标题摘要。";
        kit::para(&p, c, ix, y + 242.0, iw, why, 10.5, DIM, 16.0);
        kit::hline(&p, c, ix, ix + iw, y + 264.0, LINE);
        kit::klabel(&p, c, ix, y + 282.0, "对象详情（另取一次）");
        if let Some(r) = row {
            let ver = format!("v{}（由审计链维护）", r.version);
            kit::kv(&p, c, ix, y + 304.0, "审核版本", &ver);
            kit::kv(&p, c, ix, y + 326.0, "版次", r.edition);
            kit::kv(&p, c, ix, y + 348.0, "提交人", r.submitter);
            kit::kv(&p, c, ix, y + 370.0, "出处签", r.source);
            kit::kv(
                &p,
                c,
                ix,
                y + 392.0,
                "当前状态",
                &format!("{} · 审核版本 v{}", status_label, r.version),
            );
        } else {
            kit::kv(&p, c, ix, y + 304.0, "审核版本", "—");
            kit::kv(&p, c, ix, y + 326.0, "版次", "—");
            kit::kv(&p, c, ix, y + 348.0, "提交人", "—");
            kit::kv(&p, c, ix, y + 370.0, "出处签", "—");
            kit::kv(&p, c, ix, y + 392.0, "当前状态", "—");
        }
    });

    // ---------- 左列下：置灰口径卡 + 演示视角 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        let y = 546.0;
        let w = LEFT_W;
        let h = 326.0;
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        let ix = x + 14.0;
        let iw = w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            y + 24.0,
            iw,
            "置灰口径 · 点击之前就说明",
            "非 admin / 自审 / 非法流转",
        );
        for (i, (tag, title, desc)) in demo::REVIEW_GREY_RULES.iter().enumerate() {
            let ry = y + 44.0 + i as f32 * 58.0;
            let tag_fg = if i == 1 { WARN } else { MUTED };
            let tag_bg = if i == 1 {
                with_alpha(WARN, 20)
            } else {
                with_alpha(PANEL2, 200)
            };
            widgets::pill(
                &p,
                c.rect(ix, ry + 4.0, kit::pill_w(tag, 10.5), 21.0),
                tag,
                tag_fg,
                tag_bg,
                Some(with_alpha(tag_fg, 100)),
                c.px(10.5),
            );
            text(
                &p,
                c.pt(ix + 78.0, ry + 14.0),
                Align2::LEFT_CENTER,
                *title,
                c.px(12.0),
                INK2,
            );
            kit::para(
                &p,
                c,
                ix + 78.0,
                ry + 26.0,
                iw - 78.0,
                desc,
                10.5,
                MUTED,
                16.0,
            );
            if i + 1 < demo::REVIEW_GREY_RULES.len() {
                kit::hline(&p, c, ix, ix + iw, ry + 52.0, with_alpha(LINE, 120));
            }
        }
        kit::klabel(&p, c, ix, y + 228.0, "演示视角（切换后决定按钮联动置灰）");
        let _ = 0;
        let mut cx = ix;
        for persp in Perspective::ALL {
            let label = persp.label();
            let cw = kit::pill_w(label, 10.5) + 8.0;
            let active = st.perspective == persp;
            if kit::chip_btn(ui, c, cx, y + 238.0, cw, 26.0, label, active, reduce) {
                st.perspective = persp;
                st.toast.show(format!("把关台演示视角 → {}", label));
            }
            cx += cw + 6.0;
        }
        let reason = st.decide_disabled_reason().unwrap_or(
            "当前视角：admin 阿星，不是提交人，状态 = 待审 → 通过 / 修改后通过 / 驳回可用。",
        );
        let kind = if st.can_decide() {
            NoteKind::Ok
        } else {
            NoteKind::Warn
        };
        let nh = kit::note_h(&p, c, reason, iw, 11.0).max(30.0);
        kit::note_line(&p, c, ix, y + 274.0, iw, nh.min(44.0), reason, kind, 11.0);
    });

    // ---------- 右列：决定面板 ----------
    let can = st.can_decide() && row.is_some();
    let review_status = st.review_status;
    let comment_len = st.review_comment.chars().count();
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        let x = RIGHT_X;
        let y = 112.0;
        let w = RIGHT_W;
        let h = 760.0;
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        let ix = x + 14.0;
        let iw = w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            y + 24.0,
            iw,
            "决定面板",
            "按钮可用性 = 角色 + 是否提交人 + 当前状态",
        );
        // 规则条 4 条
        let rb = c.rect(ix, y + 40.0, iw, 28.0);
        p.rect_filled(rb, q1_ui::theme::cr(8.0), with_alpha(PANEL2, 190));
        kit::outline(&p, rb, 8.0, LINE);
        let rule_txt = format!(
            "① {}　② {}　③ {}　④ {}",
            demo::REVIEW_RULES[0],
            demo::REVIEW_RULES[1],
            demo::REVIEW_RULES[2],
            demo::REVIEW_RULES[3]
        );
        text(
            &p,
            c.pt(ix + 10.0, y + 54.0),
            Align2::LEFT_CENTER,
            &rule_txt,
            c.px(11.0),
            MUTED,
        );
        // 状态链
        let flow: [(&str, u8); 3] = match review_status {
            ReviewStatus::Pending => [
                ("待审", 2),
                ("通过 / 修改后通过 / 驳回", 0),
                ("下架（仅对已通过内容）", 0),
            ],
            _ => [
                ("待审", 1),
                ("通过 / 修改后通过 / 驳回", 1),
                ("下架（仅对已通过内容）", 2),
            ],
        };
        kit::flow_bar(&p, c, ix, y + 90.0, iw, &flow, st.time, reduce);
        // 四动作
        let bw = (iw - 18.0) / 4.0;
        let by = y + 110.0;
        if kit::btn(
            ui,
            c,
            ix,
            by,
            bw,
            36.0,
            "通过",
            ButtonKind::Primary,
            reduce,
            can,
        ) {
            st.request_decision(Decision::Approve);
        }
        if kit::btn(
            ui,
            c,
            ix + bw + 6.0,
            by,
            bw,
            36.0,
            "修改后通过",
            ButtonKind::Ghost,
            reduce,
            can,
        ) {
            st.request_decision(Decision::ApproveWithChanges);
        }
        if kit::btn(
            ui,
            c,
            ix + (bw + 6.0) * 2.0,
            by,
            bw,
            36.0,
            "驳回",
            ButtonKind::Danger,
            reduce,
            can,
        ) {
            st.request_decision(Decision::Reject);
        }
        let _ = kit::btn(
            ui,
            c,
            ix + (bw + 6.0) * 3.0,
            by,
            bw,
            36.0,
            "存疑下架",
            ButtonKind::Ghost,
            reduce,
            false,
        );
        let why = match st.decide_disabled_reason() {
            Some(reason) => format!(
                "{reason}。「存疑下架（概念扩展）」置灰：现状仅支持对已通过内容下架（archive：approved / approved_with_changes → archived）；存疑点写进审核意见。"
            ),
            None => "「存疑下架（概念扩展）」置灰：现状仅支持对已通过内容下架（archive：approved / approved_with_changes → archived）；存疑点写进审核意见。当前视角：admin 阿星，不是提交人，状态 = 待审 → 通过 / 修改后通过 / 驳回可用。".to_string(),
        };
        let why_h = kit::para(
            &p,
            c,
            ix,
            by + 44.0,
            iw,
            &why,
            10.5,
            if can { DIM } else { WARN },
            16.0,
        );
        let mut fy = by + 44.0 + why_h + 8.0;
        // 审核意见
        text(
            &p,
            c.pt(ix, fy + 6.0),
            Align2::LEFT_CENTER,
            "审核意见",
            c.px(12.0),
            MUTED,
        );
        text(
            &p,
            c.pt(ix + 56.0, fy + 6.0),
            Align2::LEFT_CENTER,
            "2000 字符上限",
            c.px(10.5),
            DIM,
        );
        fy += 16.0;
        let _ = kit::text_area(
            ui,
            c,
            ix,
            fy,
            iw,
            66.0,
            &mut st.review_comment,
            "写下审核意见（2000 字符上限）",
            12.0,
            true,
            2000,
        );
        fy += 74.0;
        // 模板胶囊 + 计数
        let mut tx = ix;
        for (i, label) in ["＋ 插入存疑点模板", "＋ 插入补依据模板"]
            .iter()
            .enumerate()
        {
            let cw = kit::pill_w(label, 10.5) + 6.0;
            let resp = ui.interact(
                c.rect(tx, fy, cw, 24.0),
                ui.scope_id().with(("d07-tpl", i)),
                Sense::click(),
            );
            let hover = resp.hovered();
            p.rect(
                c.rect(tx, fy, cw, 24.0),
                q1_ui::theme::cr(12.0),
                with_alpha(PANEL2, if hover { 220 } else { 160 }),
                Stroke::new(c.px(1.0), if hover { SKY } else { LINE }),
                egui::StrokeKind::Inside,
            );
            text(
                &p,
                c.pt(tx + cw * 0.5, fy + 12.0),
                Align2::CENTER_CENTER,
                *label,
                c.px(10.5),
                if hover { INK } else { MUTED },
            );
            if resp.clicked() {
                st.insert_template(i);
            }
            tx += cw + 6.0;
        }
        text(
            &p,
            c.pt(ix + iw, fy + 12.0),
            Align2::RIGHT_CENTER,
            format!("{comment_len} / 2000"),
            c.px(10.5),
            DIM,
        );
        fy += 36.0;
        kit::hline(&p, c, ix, ix + iw, fy, LINE);
        fy += 16.0;
        kit::klabel(&p, c, ix, fy, "审计时间线 · GET /api/v1/reviews/audit-logs");
        fy += 14.0;
        // 时间线：决定后新增的记录在最上（当前）
        let mut entries: Vec<(String, String, bool)> = Vec::new();
        for (i, extra) in st.audit_extra.iter().rev().enumerate() {
            entries.push((extra.action.clone(), extra.meta.clone(), i == 0));
        }
        for (i, (action, meta)) in demo::REVIEW_AUDIT.iter().enumerate() {
            entries.push((
                (*action).to_string(),
                (*meta).to_string(),
                st.audit_extra.is_empty() && i == 0,
            ));
        }
        let tl_x = ix + 6.0;
        let line_top = fy + 8.0;
        let line_bottom = (fy + 8.0 + entries.len() as f32 * 42.0).min(y + h - 12.0);
        p.line_segment(
            [c.pt(tl_x, line_top), c.pt(tl_x, line_bottom)],
            Stroke::new(c.px(1.0), LINE),
        );
        for (i, (action, meta, cur)) in entries.iter().enumerate() {
            let ey = fy + 8.0 + i as f32 * 42.0;
            if ey + 34.0 > y + h - 6.0 {
                break;
            }
            if *cur {
                let glow = kit::select_breath(st.time, reduce);
                p.circle_filled(
                    c.pt(tl_x, ey + 8.0),
                    c.px(5.0 + glow * 1.5),
                    with_alpha(GOLD, 40),
                );
            }
            p.circle_filled(
                c.pt(tl_x, ey + 8.0),
                c.px(3.5),
                if *cur { GOLD } else { DIM },
            );
            text(
                &p,
                c.pt(ix + 18.0, ey + 8.0),
                Align2::LEFT_CENTER,
                action,
                c.px(12.0),
                if *cur { INK } else { INK2 },
            );
            text(
                &p,
                c.pt(ix + 18.0, ey + 25.0),
                Align2::LEFT_CENTER,
                meta,
                c.px(10.5),
                DIM,
            );
        }
        let _ = (TOPBAR_H, OK, Color32::TRANSPARENT);
    });
}
