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
use crate::ui::remote;
use crate::ui::state::{Decision, DesktopState, INNER_X0, Perspective, ReviewStatus, TOPBAR_H};

/// 左列（待审列表 + 口径卡）宽度：按可用宽比例分配（1440 宽时 607.6）。
fn left_w(c: &Canvas) -> f32 {
    (c.inner_w() - 14.0).max(600.0) * (607.6 / 1170.0)
}

/// 右列（对象详情 + 决定面板）起点（1440 宽时 236 + 607.6 + 14 = 857.6）。
fn right_x(c: &Canvas) -> f32 {
    INNER_X0 + left_w(c) + 14.0
}

/// 右列宽度：吸收剩余可用宽（1440 宽时 562.4）。
fn right_w(c: &Canvas) -> f32 {
    (c.inner_w() - left_w(c) - 14.0).max(360.0)
}

/// 绘制 D-07。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    // 已连接服务端：显示真实待审列表与决定面板（离线时保持原演示态）。
    if st.real_review_mode() {
        draw_real(ui, c, st);
        return;
    }
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let left_w = left_w(c);
    let right_x = right_x(c);
    let right_w = right_w(c);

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
        let w = left_w;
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
            "GET /api/v1/reviews/pending · 含标题摘要",
        );
        let note = "「存疑」筛选当前为空：服务端尚无存疑状态；存疑点先记在审核意见里。";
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
                "没有符合条件的待审对象（存疑筛选为空）",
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
        let w = left_w;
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
        kit::klabel(&p, c, ix, y + 228.0, "视角预览（切换后决定按钮联动置灰）");
        let _ = 0;
        let mut cx = ix;
        for persp in Perspective::ALL {
            let label = persp.label();
            let cw = kit::pill_w(label, 10.5) + 8.0;
            let active = st.perspective == persp;
            if kit::chip_btn(ui, c, cx, y + 238.0, cw, 26.0, label, active, reduce) {
                st.perspective = persp;
                st.toast.show(format!("已切换把关台视角 → {}", label));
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
        let x = right_x;
        let y = 112.0;
        let w = right_w;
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
                "{reason}。「存疑下架」置灰：现状仅支持对已通过内容下架（archive：approved / approved_with_changes → archived）；存疑点写进审核意见。"
            ),
            None => "「存疑下架」置灰：现状仅支持对已通过内容下架（archive：approved / approved_with_changes → archived）；存疑点写进审核意见。当前视角：admin 阿星，不是提交人，状态 = 待审 → 通过 / 修改后通过 / 驳回可用。".to_string(),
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

fn field<'a>(v: &'a serde_json::Value, key: &str) -> &'a str {
    v.get(key).and_then(|x| x.as_str()).unwrap_or("")
}

/// 从对象详情 JSON 里摘出可读的关键字段（最多展示 5 行）。
fn detail_lines(v: &serde_json::Value) -> Vec<(String, String)> {
    let mut out: Vec<(String, String)> = Vec::new();
    let mut push = |k: &str, val: String| {
        if !val.trim().is_empty() {
            out.push((k.to_owned(), val));
        }
    };
    push("id", field(v, "id").to_owned());
    push("name", field(v, "name").to_owned());
    push("title", field(v, "title").to_owned());
    let status = field(v, "status");
    if !status.is_empty() {
        push(
            "status",
            format!("{status} · {}", remote::status_zh(status)),
        );
    }
    if let Some(stem) = v.get("stem") {
        push("stem", field(stem, "text").to_owned());
    }
    if let Some(desc) = v.get("description") {
        push("concept", field(desc, "concept").to_owned());
    }
    if let Some(rubric) = v.get("rubric")
        && let Some(sp) = rubric.get("scoring_points").and_then(|x| x.as_array())
    {
        push("采分点", format!("{} 个", sp.len()));
    }
    out
}

/// 已连接服务端：D-07 真实把关台（待审列表 / 对象详情 / 决定面板 / 审计时间线）。
fn draw_real(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let left_w = left_w(c);
    let right_x = right_x(c);
    let right_w = right_w(c);
    // 选中对象详情（同一对象已加载时不重复请求；离线无句柄时静默跳过）。
    st.load_selected_review_detail();
    let rows = st.real_pending_filtered();
    let total = st.real_pending_rows().len();
    let counts: Vec<(String, u32)> = st
        .remote
        .data
        .as_ref()
        .map(|d| d.pending_by_type.clone())
        .unwrap_or_default();
    let sel = if st.review_selected < rows.len() {
        st.review_selected
    } else {
        0
    };
    let row = rows.get(sel).cloned();
    let role = st.remote_role().to_owned();
    let busy = st.review_busy;
    let detail = st.review_detail.clone();
    let detail_key = st.review_detail_key.clone();
    let audit = st.review_audit.clone();
    let row_key = row
        .as_ref()
        .map(|r| format!("{}/{}", r.target_type, r.target_id))
        .unwrap_or_default();

    // ---------- 筛选行：对象类型（真实计数） ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 82.0;
        kit::klabel(&p, c, INNER_X0, y, "对象类型");
        let mut x = INNER_X0 + 56.0;
        let all_label = format!("全部 {total}");
        let aw = kit::pill_w(&all_label, 10.5).max(52.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            aw,
            24.0,
            &all_label,
            st.review_type_filter.is_none(),
            reduce,
        ) {
            st.review_type_filter = None;
        }
        x += aw + 6.0;
        for (i, kind) in demo::REVIEW_KINDS.iter().enumerate() {
            let n = counts
                .iter()
                .find(|(k, _)| k == kind)
                .map(|(_, n)| *n)
                .unwrap_or(0);
            let label = format!("{} {n}", remote::review_type_zh(kind));
            let w = kit::pill_w(&label, 10.5).max(44.0);
            if kit::chip_btn(
                ui,
                c,
                x,
                y - 12.0,
                w,
                24.0,
                &label,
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
        text(
            &p,
            c.pt(c.inner_x1(), y),
            Align2::RIGHT_CENTER,
            format!("真实待审 {total} 条 · 仅 pending_review"),
            c.px(11.0),
            DIM,
        );
    });

    // ---------- 左列上：待审列表 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        let y = 112.0;
        let w = left_w;
        let h = 470.0;
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        let ix = x + 14.0;
        let iw = w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            y + 24.0,
            iw,
            "待审列表（真实）",
            "GET /api/v1/reviews/pending?include_meta=true",
        );
        let note = "只有 pending_review 对象可决定；决定 / 下架仅管理员（403 FORBIDDEN），自审被拒（403 SELF_REVIEW_FORBIDDEN），非法流转 409。";
        kit::note_line(&p, c, ix, y + 38.0, iw, 32.0, note, NoteKind::Info, 10.5);
        let hy = y + 78.0;
        let cols = [ix + 8.0, ix + 112.0, ix + 356.0, ix + 392.0];
        p.rect_filled(
            c.rect(ix, hy, iw, 26.0),
            q1_ui::theme::cr(6.0),
            with_alpha(PANEL2, 180),
        );
        for (i, title) in ["类型", "标题 / 摘要（include_meta）", "版本", "更新时间"]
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
        let mut ry = hy + 28.0;
        if rows.is_empty() {
            text(
                &p,
                c.pt(ix + iw * 0.5, ry + 24.0),
                Align2::CENTER_CENTER,
                "没有符合条件的待审对象（真实待审为空）",
                c.px(12.0),
                DIM,
            );
        } else {
            for (i, r) in rows.iter().enumerate() {
                if ry + 36.0 > y + h - 30.0 {
                    break;
                }
                let rr = c.rect(ix, ry, iw, 36.0);
                let id = ui.scope_id().with(("d07-real-row", i));
                let resp = ui.interact(rr, id, Sense::click());
                let active = i == sel;
                if active {
                    p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(GOLD, 18));
                    kit::outline(&p, rr, 6.0, with_alpha(GOLD, 130));
                    p.rect_filled(c.rect(ix, ry + 4.0, 2.0, 28.0), q1_ui::theme::cr(1.0), GOLD);
                } else if resp.hovered() {
                    p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(SKY, 12));
                }
                let (fg, bg) = if r.target_type == "question" {
                    (GOLD, with_alpha(GOLD, 22))
                } else {
                    (MUTED, with_alpha(PANEL2, 200))
                };
                let tlabel = remote::review_type_zh(&r.target_type);
                let pw = kit::pill_w(tlabel, 10.0);
                widgets::pill(
                    &p,
                    c.rect(cols[0], ry + 8.0, pw, 20.0),
                    tlabel,
                    fg,
                    bg,
                    Some(with_alpha(fg, 110)),
                    c.px(10.0),
                );
                let title = if r.title.is_empty() {
                    r.summary.clone()
                } else {
                    r.title.clone()
                };
                text(
                    &p,
                    c.pt(cols[1], ry + 18.0),
                    Align2::LEFT_CENTER,
                    remote::clip_chars(&title, 34),
                    c.px(11.0),
                    INK2,
                );
                widgets::text_mono(
                    &p,
                    c.pt(cols[2], ry + 18.0),
                    Align2::LEFT_CENTER,
                    format!("v{}", r.version),
                    c.px(11.0),
                    MUTED,
                );
                widgets::text_mono(
                    &p,
                    c.pt(cols[3], ry + 18.0),
                    Align2::LEFT_CENTER,
                    remote::short_time(&r.updated_at),
                    c.px(10.0),
                    MUTED,
                );
                kit::hline(&p, c, ix, ix + iw, ry + 36.0, with_alpha(LINE, 120));
                if resp.clicked() {
                    st.select_real_review(i);
                }
                ry += 38.0;
            }
        }
        kit::para(
            &p,
            c,
            ix,
            y + h - 24.0,
            iw,
            "点击行读取对象详情与审计；决定在右侧面板提交，成功后自动刷新待审列表。",
            10.0,
            DIM,
            15.0,
        );
    });

    // ---------- 左列下：对象详情 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        let y = 596.0;
        let w = left_w;
        let h = 276.0;
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        let ix = x + 14.0;
        let iw = w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            y + 24.0,
            iw,
            "对象详情（另取一次）",
            "GET /api/v1/{对象类型}/{id}",
        );
        let Some(r) = &row else {
            kit::kv(&p, c, ix, y + 56.0, "对象", "—");
            kit::kv(&p, c, ix, y + 78.0, "说明", "当前筛选下没有待审对象");
            return;
        };
        let mut dy = y + 52.0;
        kit::kv(
            &p,
            c,
            ix,
            dy,
            "对象",
            &format!(
                "{} · {}",
                r.target_type,
                remote::clip_chars(&r.target_id, 30)
            ),
        );
        dy += 21.0;
        kit::kv(
            &p,
            c,
            ix,
            dy,
            "审核版本",
            &format!("v{}（由审计链维护）", r.version),
        );
        dy += 21.0;
        kit::kv(
            &p,
            c,
            ix,
            dy,
            "状态",
            &format!("{} · {}", r.status, remote::status_zh(&r.status)),
        );
        dy += 21.0;
        kit::kv(
            &p,
            c,
            ix,
            dy,
            "更新时间",
            &remote::short_time(&r.updated_at),
        );
        dy += 24.0;
        let same = detail_key == row_key && !row_key.is_empty();
        match &detail {
            Some(v) if same => {
                let lines = detail_lines(v);
                if lines.is_empty() {
                    text(
                        &p,
                        c.pt(ix, dy),
                        Align2::LEFT_CENTER,
                        "对象详情为空",
                        c.px(11.0),
                        DIM,
                    );
                }
                for (k, val) in lines.iter().take(4) {
                    kit::kv(&p, c, ix, dy, k, &remote::clip_chars(val, 36));
                    dy += 21.0;
                }
            }
            _ => {
                text(
                    &p,
                    c.pt(ix, dy),
                    Align2::LEFT_CENTER,
                    "正在读取对象详情…（若长期为空请刷新数据）",
                    c.px(11.0),
                    MUTED,
                );
            }
        }
    });

    // ---------- 右列：决定面板 ----------
    let can = st.real_can_decide() && row.is_some();
    let reason_text = match st.real_decide_reason() {
        Some(r) => r,
        None => format!(
            "当前账号 {role}，状态 pending_review → 通过 / 修改后通过 / 驳回可用；已通过对象才可下架。"
        ),
    };
    let archive_ok = role == "admin"
        && !busy
        && row
            .as_ref()
            .is_some_and(|r| matches!(r.status.as_str(), "approved" | "approved_with_changes"));
    let comment_len = st.review_comment.chars().count();
    let status_txt = row.as_ref().map(|r| r.status.clone()).unwrap_or_default();
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        let x = right_x;
        let y = 112.0;
        let w = right_w;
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
            "决定面板（真实审核）",
            "POST /reviews/{type}/{id}/decide · archive",
        );
        let rb = c.rect(ix, y + 40.0, iw, 28.0);
        p.rect_filled(rb, q1_ui::theme::cr(8.0), with_alpha(PANEL2, 190));
        kit::outline(&p, rb, 8.0, LINE);
        text(
            &p,
            c.pt(ix + 10.0, y + 54.0),
            Align2::LEFT_CENTER,
            "① 审核人不能是提交人　② 只有待审可决定　③ 每步写审计　④ 只有管理员可决定 / 下架",
            c.px(10.5),
            MUTED,
        );
        let flow: [(&str, u8); 3] = [
            (
                "待审 pending_review",
                if status_txt == "pending_review" { 2 } else { 1 },
            ),
            (
                "通过 / 修改后通过 / 驳回",
                if status_txt == "pending_review" { 0 } else { 1 },
            ),
            ("下架（仅对已通过内容）", 0),
        ];
        kit::flow_bar(&p, c, ix, y + 90.0, iw, &flow, st.time, reduce);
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
            st.request_real_decision(Decision::Approve);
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
            st.request_real_decision(Decision::ApproveWithChanges);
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
            st.request_real_decision(Decision::Reject);
        }
        if kit::btn(
            ui,
            c,
            ix + (bw + 6.0) * 3.0,
            by,
            bw,
            36.0,
            "下架",
            ButtonKind::Ghost,
            reduce,
            archive_ok,
        ) {
            st.archive_real_review();
        }
        let why_h = kit::para(
            &p,
            c,
            ix,
            by + 44.0,
            iw,
            &reason_text,
            10.5,
            if can { DIM } else { WARN },
            16.0,
        );
        let mut fy = by + 44.0 + why_h + 8.0;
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
            "2000 字符上限 · 仅写入审计",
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
        let mut tx = ix;
        for (i, label) in ["＋ 插入存疑点模板", "＋ 插入补依据模板"]
            .iter()
            .enumerate()
        {
            let cw = kit::pill_w(label, 10.5) + 6.0;
            let resp = ui.interact(
                c.rect(tx, fy, cw, 24.0),
                ui.scope_id().with(("d07-real-tpl", i)),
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
        kit::klabel(
            &p,
            c,
            ix,
            fy,
            "审计时间线 · GET /api/v1/reviews/audit-logs?target_type&target_id",
        );
        fy += 14.0;
        let mut entries: Vec<(String, String, bool)> = Vec::new();
        for (i, a) in audit.iter().rev().enumerate() {
            let action = format!("{} · {}", field(a, "action"), field(a, "decision"));
            let who = if !field(a, "reviewed_by").is_empty() {
                format!("审核人 {}", field(a, "reviewed_by"))
            } else {
                format!("提交人 {}", field(a, "submitted_by"))
            };
            let meta = format!(
                "{who} · {} · target_version {}",
                remote::short_time(field(a, "created_at")),
                a.get("target_version")
                    .map(|v| v.to_string())
                    .unwrap_or_default()
            );
            entries.push((action, meta, i == 0));
        }
        if entries.is_empty() {
            text(
                &p,
                c.pt(ix + 4.0, fy + 12.0),
                Align2::LEFT_CENTER,
                if row.is_some() {
                    "暂无审计记录（或读取中…）"
                } else {
                    "没有选中的对象"
                },
                c.px(11.5),
                DIM,
            );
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
            p.circle_filled(
                c.pt(tl_x, ey + 8.0),
                c.px(3.5),
                if *cur { GOLD } else { DIM },
            );
            text(
                &p,
                c.pt(ix + 18.0, ey + 8.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(action, 44),
                c.px(12.0),
                if *cur { INK } else { INK2 },
            );
            text(
                &p,
                c.pt(ix + 18.0, ey + 25.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(meta, 56),
                c.px(10.5),
                DIM,
            );
        }
    });
}
