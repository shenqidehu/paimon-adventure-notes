//! D-03 电脑端笔记页（无仿书页特效：左右深蓝面板 + 1px 描边 + 中缝 1px 竖线 + 3px 金点）
//! 与 D-04 问派蒙侧栏（常驻 380px，可收成 44px 窄条；未连接 AI 降级）。

use egui::{Align2, Color32, Rect, Sense, Stroke, Ui};
use q1_ui::copy;
use q1_ui::motion::ease_out_cubic;
use q1_ui::theme::{
    self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote;
use crate::ui::state::{
    DesktopState, DiffState, INNER_X0, Page, PathFilter, diff_line_alpha, paimon_panel_width,
};

const BODY_Y: f32 = 148.0;
/// 主体高度：顶栏下方 `BODY_Y` 到底部留白（1440×900 时 704）。
fn body_h(c: &Canvas) -> f32 {
    (c.bottom() - BODY_Y).max(360.0)
}

/// 绘制 D-03 / D-04。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let is_paimon = st.page == Page::Paimon;
    let inner_x1 = c.inner_x1();
    let panel_w = if is_paimon {
        paimon_panel_width(st.paimon_panel.value())
    } else {
        0.0
    };
    // 真实模式：已连接且选中真实节点时，标题 / 教学路径 / 版本取真实节点；离线保持演示。
    let real_node = if st.remote.is_ready() {
        st.remote_nodes.get(st.selected_star).cloned()
    } else {
        None
    };

    // ---------- 工具行 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 84.0;
        let title = real_node
            .as_ref()
            .map(|n| n.name.as_str())
            .unwrap_or("动量守恒");
        let r = kit::text_bold(
            &p,
            c.pt(INNER_X0, y),
            Align2::LEFT_CENTER,
            title,
            c.px(20.0),
            INK,
        );
        let mut x = (r.right() - c.origin.x) / c.scale + 12.0;
        let path_label = real_node
            .as_ref()
            .map(|n| remote::path_zh(&n.teaching_path))
            .unwrap_or("在学");
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            path_label,
            GOLD,
            with_alpha(GOLD, 22),
            Some(with_alpha(GOLD, 110)),
            11.0,
        ) + 6.0;
        let version_label = match real_node.as_ref() {
            Some(n) => format!("总库 v{}", n.version),
            None => "个人版本 v3".to_owned(),
        };
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            &version_label,
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            11.0,
        ) + 6.0;
        if is_paimon {
            let (label, fg) = if st.paimon_collapsed {
                ("问派蒙 · 已收起", MUTED)
            } else {
                ("问派蒙 · 已展开", VIOLET)
            };
            let _ = kit::pill_at(
                &p,
                c,
                x,
                y,
                label,
                fg,
                with_alpha(VIOLET, 22),
                Some(with_alpha(VIOLET, 110)),
                11.0,
            );
        }
        // 右侧按钮
        let by = y - 15.0;
        if kit::btn(
            ui,
            c,
            inner_x1 - 84.0,
            by,
            84.0,
            30.0,
            "导出小抄",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast.show("已导出小抄 · 个人笔记与知识总结");
        }
        if kit::btn(
            ui,
            c,
            inner_x1 - 84.0 - 8.0 - 78.0,
            by,
            78.0,
            30.0,
            "去组卷",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.goto(Page::Workshop);
        }
        if kit::btn(
            ui,
            c,
            inner_x1 - 84.0 - 8.0 - 78.0 - 8.0 - 96.0,
            by,
            96.0,
            30.0,
            "加入选题单",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast.show("已加入选题单· 选题单组卷已落地");
        }
    });

    // ---------- 教学路径筛选（D-03 专有） ----------
    if !is_paimon {
        kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
            let p = ui.painter().clone();
            let y = 122.0;
            kit::klabel(&p, c, INNER_X0, y, "教学路径筛选");
            let mut x = INNER_X0 + 84.0;
            for f in PathFilter::ALL {
                let active = st.note_filter == f;
                if kit::chip_btn(ui, c, x, y - 12.0, 52.0, 24.0, f.label(), active, reduce) {
                    st.note_filter = f;
                }
                x += 58.0;
            }
            text(
                &p,
                c.pt(inner_x1, y),
                Align2::RIGHT_CENTER,
                "左页总库只读 · 右页个人笔记可写",
                c.px(12.0),
                DIM,
            );
            let _ = with_alpha(GOLD, 20);
        });
    }

    let main_right = if is_paimon {
        inner_x1 - panel_w - 12.0
    } else {
        inner_x1
    };
    let main_w = main_right - INNER_X0;

    // ---------- 主区 ----------
    if !is_paimon {
        draw_notes_body(ui, c, st, INNER_X0, main_w);
    } else {
        draw_asked_body(ui, c, st, INNER_X0, main_w);
    }

    // ---------- 问派蒙侧栏（D-04） ----------
    if is_paimon {
        draw_paimon_panel(ui, c, st, panel_w);
    }
}

/// D-03 对开两页（左总库只读 / 右个人笔记可写）。
fn draw_notes_body(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, x0: f32, w: f32) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let body_h = body_h(c);
    // 中缝：按主区宽度居中（1440 宽时 x0+592，与原 827.5 基本一致）。
    let mid_x = x0 + w * 0.5;
    let left_w = (w - 1.0) * 0.5;
    let right_x = x0 + left_w + 1.0;
    let right_w = w - left_w - 1.0;
    // 真实模式（已连接）：左页知识总结卡读选中真实节点；右页个人笔记读 remote.data.notes。
    let remote_mode = st.remote.is_ready();
    let real_node = if remote_mode {
        st.remote_nodes.get(st.selected_star).cloned()
    } else {
        None
    };
    let real_notes: Vec<remote::RemoteNote> = if remote_mode {
        // 只列当前选中节点的笔记（与 D-02 详情的「我的笔记」同口径）。
        let cur_id = st.current_remote_node_id();
        st.remote
            .data
            .as_ref()
            .map(|d| {
                d.notes
                    .iter()
                    .map(remote::parse_note)
                    .filter(|n| Some(n.node_id.as_str()) == cur_id.as_deref())
                    .collect()
            })
            .unwrap_or_default()
    } else {
        Vec::new()
    };

    // 中缝：一条 1px 竖线 + 3px 金点（当前对象标记）
    let p0 = ui.painter().clone();
    kit::vline(&p0, c, mid_x, BODY_Y, BODY_Y + body_h, LINE);
    p0.circle_filled(c.pt(mid_x, BODY_Y + body_h * 0.46), c.px(1.8), GOLD);

    // ---------- 左页：总库只读 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let lx = x0 + 22.0;
        let lw = left_w - 44.0;
        // 标题行（真实节点：审核状态 + 真实版本号；离线：演示「已通过 / v3」）
        kit::klabel(&p, c, lx, 162.0, "总库只读 · 知识总结卡");
        let status_label = real_node
            .as_ref()
            .map(|n| remote::status_zh(&n.status).to_owned())
            .unwrap_or_else(|| "已通过".to_owned());
        let status_ok = real_node
            .as_ref()
            .map(|n| n.status == "approved" || n.status == "approved_with_changes")
            .unwrap_or(true);
        let (sfg, sbg) = if status_ok {
            (OK, with_alpha(OK, 22))
        } else {
            (WARN, with_alpha(WARN, 22))
        };
        let vw = kit::pill_w(&status_label, 10.5);
        widgets::pill(
            &p,
            c.rect(x0 + left_w - 22.0 - vw, 151.0, vw, 21.0),
            &status_label,
            sfg,
            sbg,
            Some(with_alpha(sfg, 110)),
            c.px(10.5),
        );
        let version_label = real_node
            .as_ref()
            .map(|n| format!("v{}", n.version))
            .unwrap_or_else(|| "v3".to_owned());
        let v3w = kit::pill_w(&version_label, 10.5);
        widgets::pill(
            &p,
            c.rect(x0 + left_w - 22.0 - vw - 6.0 - v3w, 151.0, v3w, 21.0),
            &version_label,
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(10.5),
        );

        // 知识总结卡（真实节点：服务端 description；离线：演示自编示例）
        let card = c.rect(lx, 176.0, lw, 226.0);
        kit::panel_dense(&p, card, 15.0);
        let tx = lx + 14.0;
        let tw = lw - 28.0;
        let source_value = match real_node.as_ref() {
            Some(n) => format!(
                "总库节点 {} · {} · {}",
                remote::clip_chars(&n.id, 20),
                remote::subject_zh(&n.subject),
                remote::stage_zh(&n.stage)
            ),
            None => "A 级 · 自建内容 · 已核验 · 哈希 9f2c…a41d".to_owned(),
        };
        kit::kv(&p, c, tx, 196.0, "出处签", &source_value);
        kit::hline(&p, c, tx, tx + tw, 212.0, LINE);
        let mut ty = 222.0;
        let or_na = |s: &str, max: usize| -> String {
            let s = s.trim();
            if s.is_empty() {
                "暂无（服务端未填写）".to_owned()
            } else {
                remote::clip_chars(s, max)
            }
        };
        if let Some(n) = real_node.as_ref() {
            ty += kit::para(
                &p,
                c,
                tx,
                ty,
                tw,
                &format!("概念定义　{}", or_na(&n.concept, 60)),
                12.5,
                INK2,
                19.0,
            ) + 4.0;
            let formula_line = format!("公式　{}", or_na(&n.formula, 44));
            kit::text_mono(
                &p,
                c.pt(tx, ty + 8.0),
                Align2::LEFT_CENTER,
                &formula_line,
                c.px(12.0),
                SKY,
            );
            ty += 22.0;
            ty += kit::para(
                &p,
                c,
                tx,
                ty,
                tw,
                &format!("适用条件　{}", or_na(&n.applicable_conditions, 60)),
                12.5,
                INK2,
                19.0,
            ) + 4.0;
            let _ = kit::para(
                &p,
                c,
                tx,
                ty,
                tw,
                &format!("常见误区　{}", or_na(&n.common_mistakes, 60)),
                12.5,
                INK2,
                19.0,
            );
        } else {
            ty += kit::para(
                &p,
                c,
                tx,
                ty,
                tw,
                &format!("概念定义　{}", demo::NOTE_CARD_CONCEPT),
                12.5,
                INK2,
                19.0,
            ) + 4.0;
            kit::text_mono(
                &p,
                c.pt(tx, ty + 8.0),
                Align2::LEFT_CENTER,
                demo::NOTE_CARD_FORMULA,
                c.px(12.0),
                SKY,
            );
            ty += 22.0;
            ty += kit::para(
                &p,
                c,
                tx,
                ty,
                tw,
                &format!("适用条件　{}", demo::NOTE_CARD_CONDITIONS),
                12.5,
                INK2,
                19.0,
            ) + 4.0;
            let _ = kit::para(
                &p,
                c,
                tx,
                ty,
                tw,
                &format!("常见误区　{}", demo::NOTE_CARD_MISTAKES),
                12.5,
                INK2,
                19.0,
            );
        }

        // 典型例题卡
        let ex = c.rect(lx, 414.0, lw, 458.0);
        kit::panel_dense(&p, ex, 15.0);
        kit::klabel(&p, c, tx, 434.0, "典型例题 · 自建内容");
        let qw = kit::pill_w("q_9f3c", 10.5);
        widgets::pill(
            &p,
            c.rect(lx + lw - 14.0 - qw, 423.0, qw, 21.0),
            "q_9f3c",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(10.5),
        );
        let sh = kit::para(&p, c, tx, 450.0, tw, demo::EXAMPLE_STEM, 12.5, INK2, 19.0);
        let note_y = 450.0 + sh + 6.0;
        kit::note_line(
            &p,
            c,
            tx,
            note_y,
            tw,
            24.0,
            "参考解析，非高考评分口径（本题无评分细则，不给分）",
            NoteKind::Info,
            11.0,
        );
        let mut sy = note_y + 34.0;
        kit::klabel(&p, c, tx, sy, "采分点解析");
        sy += 16.0;
        for (main_t, sub_t) in demo::EXAMPLE_STEPS {
            widgets::dot_label(&p, c.pt(tx + 4.0, sy + 8.0), OK, "", c.px(11.0), OK);
            text(
                &p,
                c.pt(tx + 16.0, sy + 8.0),
                Align2::LEFT_CENTER,
                main_t,
                c.px(12.5),
                INK2,
            );
            text(
                &p,
                c.pt(tx + 16.0, sy + 25.0),
                Align2::LEFT_CENTER,
                sub_t,
                c.px(11.0),
                MUTED,
            );
            kit::hline(&p, c, tx, tx + tw, sy + 36.0, with_alpha(LINE, 140));
            sy += 38.0;
        }
        // 知识点 chips
        let cy = sy + 14.0;
        text(
            &p,
            c.pt(tx, cy),
            Align2::LEFT_CENTER,
            "知识点",
            c.px(11.0),
            DIM,
        );
        let mut cx = tx + 44.0;
        for chip in ["动量守恒", "碰撞", "守恒思想"] {
            cx += kit::pill_at(
                &p,
                c,
                cx,
                cy,
                chip,
                GOLD,
                with_alpha(GOLD, 20),
                Some(with_alpha(GOLD, 90)),
                10.5,
            ) + 5.0;
        }
        // 底部动作
        let by = 812.0;
        let connected = st.server_connected;
        if kit::btn(
            ui,
            c,
            tx,
            by,
            96.0,
            32.0,
            "加入选题单",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast.show("已加入选题单");
        }
        if kit::btn(
            ui,
            c,
            tx + 104.0,
            by,
            100.0,
            32.0,
            "提交把关台",
            ButtonKind::Soft,
            reduce,
            connected,
        ) {
            st.submit_to_review();
        }
        let hint = if connected {
            "提交总库改动走把关台 · 需另一位管理员决定"
        } else {
            "未连接服务端，暂不能提交总库改动；只读"
        };
        text(
            &p,
            c.pt(tx + 214.0, by + 16.0),
            Align2::LEFT_CENTER,
            hint,
            c.px(11.0),
            if connected { DIM } else { WARN },
        );
        let _ = theme::RADIUS_S;
    });

    // ---------- 右页：个人笔记可写 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        let rx = right_x + 22.0;
        let rw = right_w - 44.0;
        let applied = st.diff_state == DiffState::Applied;
        kit::klabel(&p, c, rx, 162.0, "个人笔记 · 可写");
        // 真实模式：来源「服务端」+ 笔记条数；离线：演示「只存本地 / 30 天历史版本」。
        let (pill_text, meta_text) = if remote_mode {
            ("服务端", format!("{} 条笔记", real_notes.len()))
        } else {
            ("只存本地", "30 天历史版本".to_owned())
        };
        let meta_w = kit::est_w(&meta_text, 11.0);
        text(
            &p,
            c.pt(rx + rw, 162.0),
            Align2::RIGHT_CENTER,
            &meta_text,
            c.px(11.0),
            DIM,
        );
        let lw = kit::pill_w(pill_text, 10.5);
        widgets::pill(
            &p,
            c.rect(rx + rw - meta_w - 8.0 - lw, 151.0, lw, 21.0),
            pill_text,
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(10.5),
        );

        if remote_mode {
            // ---- 真实个人笔记列表（GET /notes，最多显示前 3 条；其余在服务端完整列出）----
            if real_notes.is_empty() {
                let card = c.rect(rx, 176.0, rw, 112.0);
                kit::panel_dense(&p, card, 15.0);
                kit::text_bold(
                    &p,
                    c.pt(rx + 16.0, 200.0),
                    Align2::LEFT_CENTER,
                    "服务端还没有你的个人笔记",
                    c.px(13.0),
                    INK,
                );
                text(
                    &p,
                    c.pt(rx + 16.0, 224.0),
                    Align2::LEFT_CENTER,
                    "在下方输入条写一句，回车或点「写」新增一条（关联当前选中节点）",
                    c.px(10.5),
                    MUTED,
                );
            }
            for (i, note) in real_notes.iter().take(3).enumerate() {
                let ny = 176.0 + i as f32 * 92.0;
                let card = c.rect(rx, ny, rw, 86.0);
                kit::panel_dense(&p, card, 15.0);
                let title_line =
                    format!("{} · {}", note.title, remote::note_status_zh(&note.status));
                text(
                    &p,
                    c.pt(rx + 14.0, ny + 19.0),
                    Align2::LEFT_CENTER,
                    remote::clip_chars(&title_line, 28),
                    c.px(11.5),
                    MUTED,
                );
                let ts = remote::short_time(&note.updated_at);
                if !ts.is_empty() {
                    widgets::text_mono(
                        &p,
                        c.pt(rx + rw - 14.0, ny + 19.0),
                        Align2::RIGHT_CENTER,
                        &ts,
                        c.px(10.0),
                        DIM,
                    );
                }
                let body = remote::clip_chars(&note.content.replace('\n', " "), 84);
                kit::para(
                    &p,
                    c,
                    rx + 14.0,
                    ny + 33.0,
                    rw - 28.0,
                    &body,
                    12.5,
                    INK,
                    19.0,
                );
            }
            if real_notes.len() > 3 {
                text(
                    &p,
                    c.pt(rx + rw, 452.0),
                    Align2::RIGHT_CENTER,
                    format!("共 {} 条 · 仅显示前 3 条", real_notes.len()),
                    c.px(10.0),
                    DIM,
                );
            }
        } else {
            // 笔记 1
            let n1 = c.rect(rx, 176.0, rw, 86.0);
            kit::panel_dense(&p, n1, 15.0);
            text(
                &p,
                c.pt(rx + 14.0, 195.0),
                Align2::LEFT_CENTER,
                "笔记 1 · 今天 22:12",
                c.px(11.5),
                MUTED,
            );
            let pw = kit::pill_w(if applied { "已应用" } else { "草稿" }, 10.5);
            let (pfg, pbg) = if applied {
                (OK, with_alpha(OK, 22))
            } else {
                (MUTED, with_alpha(PANEL2, 200))
            };
            widgets::pill(
                &p,
                c.rect(rx + rw - 14.0 - pw, 185.0, pw, 21.0),
                if applied { "已应用" } else { "草稿" },
                pfg,
                pbg,
                Some(with_alpha(pfg, 100)),
                c.px(10.5),
            );
            kit::para(
                &p,
                c,
                rx + 14.0,
                210.0,
                rw - 28.0,
                &st.note1_body,
                12.5,
                INK,
                19.0,
            );

            // 笔记 2
            let n2 = c.rect(rx, 270.0, rw, 74.0);
            kit::panel_dense(&p, n2, 15.0);
            text(
                &p,
                c.pt(rx + 14.0, 288.0),
                Align2::LEFT_CENTER,
                "笔记 2 · 昨天 21:14",
                c.px(11.5),
                MUTED,
            );
            let pw2 = kit::pill_w("个人", 10.5);
            widgets::pill(
                &p,
                c.rect(rx + rw - 14.0 - pw2, 278.0, pw2, 21.0),
                "个人",
                MUTED,
                with_alpha(PANEL2, 200),
                Some(LINE),
                c.px(10.5),
            );
            kit::para(
                &p,
                c,
                rx + 14.0,
                304.0,
                rw - 28.0,
                demo::NOTE2_BODY,
                12.5,
                INK,
                19.0,
            );

            // 附件两卡
            let att_y = 352.0;
            let att_w = (rw - 10.0) * 0.5;
            let a1 = c.rect(rx, att_y, att_w, 104.0);
            kit::panel_dense(&p, a1, 12.0);
            kit::klabel(&p, c, rx + 12.0, att_y + 18.0, "附件 · 受力示意（自绘）");
            // 自绘受力示意：地面 + 两方块 + 推力箭头 + 摩擦箭头
            let gx0 = rx + 14.0;
            let gw = att_w - 28.0;
            let gy = att_y + 72.0;
            let line_col = INK2;
            p.line_segment(
                [c.pt(gx0, gy), c.pt(gx0 + gw, gy)],
                Stroke::new(c.px(1.5), line_col),
            );
            let b1 = c.rect(gx0 + gw * 0.18, gy - 20.0, gw * 0.2, 20.0);
            let b2 = c.rect(gx0 + gw * 0.52, gy - 20.0, gw * 0.2, 20.0);
            p.rect_stroke(
                b1,
                theme::cr(2.0),
                Stroke::new(c.px(1.5), line_col),
                egui::StrokeKind::Middle,
            );
            p.rect_stroke(
                b2,
                theme::cr(2.0),
                Stroke::new(c.px(1.5), line_col),
                egui::StrokeKind::Middle,
            );
            let ay = gy - 10.0;
            p.line_segment(
                [c.pt(gx0 + gw * 0.42, ay), c.pt(gx0 + gw * 0.50, ay)],
                Stroke::new(c.px(1.5), SKY),
            );
            p.line_segment(
                [c.pt(gx0 + gw * 0.50, ay), c.pt(gx0 + gw * 0.46, ay - 4.0)],
                Stroke::new(c.px(1.5), SKY),
            );
            p.line_segment(
                [c.pt(gx0 + gw * 0.50, ay), c.pt(gx0 + gw * 0.46, ay + 4.0)],
                Stroke::new(c.px(1.5), SKY),
            );
            p.line_segment(
                [
                    c.pt(gx0 + gw * 0.28, gy - 20.0),
                    c.pt(gx0 + gw * 0.28, gy - 34.0),
                ],
                Stroke::new(c.px(1.5), WARN),
            );
            text(
                &p,
                c.pt(rx + 12.0, att_y + 88.0),
                Align2::LEFT_CENTER,
                "fig-01.svg · 本地附件",
                c.px(10.5),
                DIM,
            );
            let a2 = c.rect(rx + att_w + 10.0, att_y, att_w, 104.0);
            kit::panel_dense(&p, a2, 12.0);
            kit::klabel(
                &p,
                c,
                rx + att_w + 22.0,
                att_y + 18.0,
                "附件 · 采分点对照表",
            );
            // 迷你表：采分点 | 分值
            let tx2 = rx + att_w + 22.0;
            let tw2 = att_w - 20.0;
            text(
                &p,
                c.pt(tx2, att_y + 42.0),
                Align2::LEFT_CENTER,
                "采分点",
                c.px(10.0),
                DIM,
            );
            text(
                &p,
                c.pt(tx2 + tw2, att_y + 42.0),
                Align2::RIGHT_CENTER,
                "分值",
                c.px(10.0),
                DIM,
            );
            kit::hline(&p, c, tx2, tx2 + tw2, att_y + 51.0, LINE);
            for (i, (name, score)) in demo::ATTACH_TABLE.iter().enumerate() {
                let ry = att_y + 62.0 + i as f32 * 15.0;
                text(
                    &p,
                    c.pt(tx2, ry),
                    Align2::LEFT_CENTER,
                    *name,
                    c.px(10.5),
                    INK2,
                );
                widgets::text_mono(
                    &p,
                    c.pt(tx2 + tw2, ry),
                    Align2::RIGHT_CENTER,
                    *score,
                    c.px(10.5),
                    MUTED,
                );
            }
        }

        // AI diff 卡
        let dcard = c.rect(rx, 466.0, rw, 262.0);
        widgets::card(
            &p,
            dcard,
            15.0,
            with_alpha(PANEL2, 228),
            Some(with_alpha(VIOLET, 95)),
        );
        let pw = kit::pill_w("AI 生成", 10.5);
        let (tag, tag_fg, tag_bg) = if applied {
            ("已应用", OK, with_alpha(OK, 24))
        } else {
            ("AI 生成", VIOLET, with_alpha(VIOLET, 26))
        };
        widgets::pill(
            &p,
            c.rect(rx + 14.0, 478.0, pw, 21.0),
            tag,
            tag_fg,
            tag_bg,
            Some(with_alpha(tag_fg, 120)),
            c.px(10.5),
        );
        // 真实模式下问派蒙仍未接真实 AI（不预置 provider）：diff 卡明确标注为演示内容。
        let state_txt = if remote_mode {
            if applied {
                "问派蒙尚未接入真实 AI · 已应用 · 可撤销"
            } else {
                "问派蒙尚未接入真实 AI · diff 预览 · 草稿 · 未应用"
            }
        } else if applied {
            "问派蒙 · 改这段 · 已应用 · 可撤销"
        } else {
            "问派蒙 · 改这段 · diff 预览 · 草稿 · 未应用"
        };
        text(
            &p,
            c.pt(rx + 14.0 + pw + 8.0, 489.0),
            Align2::LEFT_CENTER,
            state_txt,
            c.px(11.0),
            MUTED,
        );

        // diff 块：1 删除行 + 2 新增行（−/＋ 前缀 + 左边线；逐行淡入）
        let anim = st.diff_anim.value();
        let lines: [(&str, &str, u8); 3] = [
            ("−", demo::DIFF_MINUS, 0),
            ("＋", demo::DIFF_PLUS_1, 1),
            ("＋", demo::DIFF_PLUS_2, 2),
        ];
        let mut dy = 506.0;
        for (i, (sign, body, kind)) in lines.iter().enumerate() {
            let la = diff_line_alpha(i, anim, reduce);
            let lr = c.rect(rx + 14.0, dy, rw - 28.0, 36.0);
            let (bg, accent, fg) = if *kind == 0 {
                (
                    with_alpha(DANGER, (22.0 * la) as u8),
                    with_alpha(DANGER, (230.0 * la) as u8),
                    with_alpha(DANGER, (235.0 * la) as u8),
                )
            } else {
                (
                    with_alpha(OK, (20.0 * la) as u8),
                    with_alpha(OK, (230.0 * la) as u8),
                    with_alpha(INK, (240.0 * la) as u8),
                )
            };
            p.rect_filled(lr, theme::cr(6.0), bg);
            p.rect_filled(c.rect(rx + 14.0, dy, 2.0, 36.0), theme::cr(1.0), accent);
            text(
                &p,
                c.pt(rx + 24.0, dy + 18.0),
                Align2::LEFT_CENTER,
                *sign,
                c.px(12.0),
                accent,
            );
            let tr = text(
                &p,
                c.pt(rx + 40.0, dy + 18.0),
                Align2::LEFT_CENTER,
                *body,
                c.px(12.0),
                fg,
            );
            if *kind == 0 && la > 0.2 {
                p.line_segment(
                    [tr.left_center(), tr.right_center()],
                    Stroke::new(c.px(1.0), with_alpha(DANGER, (170.0 * la) as u8)),
                );
            }
            dy += 38.0;
        }
        // 依据行
        text(
            &p,
            c.pt(rx + 14.0, 634.0),
            Align2::LEFT_CENTER,
            demo::DIFF_BASIS,
            c.px(10.5),
            DIM,
        );
        // 按钮行
        let by = 660.0;
        if applied {
            let aw = kit::pill_w("已应用 · 可撤销", 11.0);
            widgets::pill(
                &p,
                c.rect(rx + 14.0, by + 5.0, aw, 22.0),
                "已应用 · 可撤销",
                OK,
                with_alpha(OK, 22),
                Some(with_alpha(OK, 110)),
                c.px(11.0),
            );
            if kit::btn(
                ui,
                c,
                rx + rw - 14.0 - 84.0 - 6.0 - 64.0,
                by,
                64.0,
                32.0,
                "撤销",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.undo_diff();
            }
            let _ = kit::btn(
                ui,
                c,
                rx + rw - 14.0 - 84.0,
                by,
                84.0,
                32.0,
                "已应用",
                ButtonKind::Primary,
                reduce,
                false,
            );
        } else {
            let bw = (rw - 28.0 - 12.0) / 3.0;
            if kit::btn(
                ui,
                c,
                rx + 14.0,
                by,
                bw,
                32.0,
                "只留草稿",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.keep_draft();
            }
            if kit::btn(
                ui,
                c,
                rx + 14.0 + bw + 6.0,
                by,
                bw,
                32.0,
                "撤销",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.undo_diff();
            }
            if kit::btn(
                ui,
                c,
                rx + 14.0 + (bw + 6.0) * 2.0,
                by,
                bw,
                32.0,
                "确认应用",
                ButtonKind::Primary,
                reduce,
                true,
            ) {
                st.apply_diff();
            }
        }
        text(
            &p,
            c.pt(rx + 14.0, 708.0),
            Align2::LEFT_CENTER,
            "只写入个人笔记；总库改动走「提交把关台」。",
            c.px(10.5),
            DIM,
        );

        // 输入条（虚线）：真实模式回车或点「写」→ POST /notes；离线保持演示。
        let ir = c.rect(rx, 740.0, rw, 40.0);
        kit::dashed_rect(
            &p,
            ir,
            with_alpha(SKY, 110),
            c.px(1.0),
            c.px(5.0),
            c.px(4.0),
        );
        let inner = Rect::from_min_max(c.pt(rx + 12.0, 746.0), c.pt(rx + rw - 78.0, 774.0));
        let hint = if remote_mode {
            "写一条个人笔记，回车或点「写」存入服务端"
        } else {
            "写点什么，或选中一段让问派蒙改"
        };
        let edit = egui::TextEdit::singleline(&mut st.note_input)
            .frame(egui::Frame::NONE)
            .font(theme::font(c.px(12.5)))
            .text_color(INK)
            .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(12.5)))
            .margin(egui::Margin::same(0));
        let resp = ui.put(inner, edit);
        let mut submit = resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
        if remote_mode {
            if kit::btn(
                ui,
                c,
                rx + rw - 64.0,
                746.0,
                52.0,
                28.0,
                "写",
                ButtonKind::Soft,
                reduce,
                true,
            ) {
                submit = true;
            }
            if submit {
                let content = st.note_input.trim().to_owned();
                if content.is_empty() {
                    st.toast.show("先写点内容再写入笔记");
                } else if st.create_remote_note(content) {
                    // 投递成功才清空输入；投递失败时保留用户输入。
                    st.note_input.clear();
                }
            }
        } else {
            text(
                &p,
                c.pt(rx + rw - 12.0, 760.0),
                Align2::RIGHT_CENTER,
                "个人笔记",
                c.px(11.0),
                DIM,
            );
        }
    });
}

/// D-04 左主区：被问笔记（选中句紫色高亮）+ 输入 + 侧栏用法说明。
fn draw_asked_body(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, x0: f32, w: f32) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let inner_x = x0 + 22.0;
    let inner_w = (w - 44.0).max(200.0);
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        // 标题行
        kit::klabel(&p, c, inner_x, 162.0, "被问页面 · 个人笔记（选中内容高亮）");
        if kit::btn(
            ui,
            c,
            inner_x + inner_w - 78.0,
            149.0,
            78.0,
            26.0,
            "就这个问",
            ButtonKind::Soft,
            reduce,
            true,
        ) {
            st.answer_anim.snap(0.0);
            st.answer_anim.set_target(1.0);
            if reduce {
                st.answer_anim.update_or_snap(0.0, true);
            }
            st.toast.show("已把选中句作为上下文 · 仅发送所选上下文");
        }

        // 笔记 2（选中句紫色高亮）
        let n2 = c.rect(inner_x, 180.0, inner_w, 92.0);
        kit::panel_dense(&p, n2, 15.0);
        text(
            &p,
            c.pt(inner_x + 16.0, 200.0),
            Align2::LEFT_CENTER,
            "笔记 2 · 昨天 21:14 · 个人",
            c.px(11.5),
            MUTED,
        );
        let pw = kit::pill_w("个人", 10.5);
        widgets::pill(
            &p,
            c.rect(inner_x + inner_w - 16.0 - pw, 189.0, pw, 21.0),
            "个人",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(10.5),
        );
        let tx = inner_x + 16.0;
        let ly = 232.0;
        let fs = 14.0;
        let r1 = text(
            &p,
            c.pt(tx, ly),
            Align2::LEFT_CENTER,
            demo::NOTE2_PREFIX,
            c.px(fs),
            INK2,
        );
        let w1 = (r1.right() - c.origin.x) / c.scale - tx;
        let hx = tx + w1;
        let hw =
            p.layout_no_wrap(
                demo::NOTE2_HIGHLIGHT.to_string(),
                theme::font(c.px(fs)),
                INK,
            )
            .size()
            .x / c.scale
                + 6.0;
        let hrect = c.rect(hx, ly - 11.0, hw, 23.0);
        p.rect_filled(hrect, theme::cr(3.0), with_alpha(VIOLET, 48));
        p.line_segment(
            [c.pt(hx, ly + 12.0), c.pt(hx + hw, ly + 12.0)],
            Stroke::new(c.px(1.0), VIOLET),
        );
        text(
            &p,
            c.pt(hx + 3.0, ly),
            Align2::LEFT_CENTER,
            demo::NOTE2_HIGHLIGHT,
            c.px(fs),
            INK,
        );
        text(
            &p,
            c.pt(hx + hw + 1.0, ly),
            Align2::LEFT_CENTER,
            demo::NOTE2_SUFFIX,
            c.px(fs),
            INK2,
        );
        text(
            &p,
            c.pt(tx, 256.0),
            Align2::LEFT_CENTER,
            "选中句：「就这个问」→ 进入右侧问派蒙上下文",
            c.px(10.5),
            DIM,
        );

        // 笔记 1
        let n1 = c.rect(inner_x, 280.0, inner_w, 74.0);
        kit::panel_dense(&p, n1, 15.0);
        text(
            &p,
            c.pt(inner_x + 16.0, 298.0),
            Align2::LEFT_CENTER,
            "笔记 1 · 今天 22:12 · 草稿",
            c.px(11.5),
            MUTED,
        );
        let pw2 = kit::pill_w("草稿", 10.5);
        widgets::pill(
            &p,
            c.rect(inner_x + inner_w - 16.0 - pw2, 288.0, pw2, 21.0),
            "草稿",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(10.5),
        );
        kit::para(
            &p,
            c,
            inner_x + 16.0,
            314.0,
            inner_w - 32.0,
            &st.note1_body,
            12.5,
            INK,
            19.0,
        );

        // 输入卡（虚线）
        let ic = c.rect(inner_x, 362.0, inner_w, 70.0);
        kit::dashed_rect(
            &p,
            ic,
            with_alpha(SKY, 100),
            c.px(1.0),
            c.px(5.0),
            c.px(4.0),
        );
        text(
            &p,
            c.pt(inner_x + 14.0, 380.0),
            Align2::LEFT_CENTER,
            "写点什么，或选中一段让问派蒙改",
            c.px(11.5),
            MUTED,
        );
        let inner = Rect::from_min_max(
            c.pt(inner_x + 12.0, 392.0),
            c.pt(inner_x + inner_w - 12.0, 422.0),
        );
        let edit = egui::TextEdit::singleline(&mut st.asked_note_input)
            .frame(egui::Frame::NONE)
            .font(theme::font(c.px(12.5)))
            .text_color(INK)
            .hint_text(
                egui::RichText::new("在这里写个人笔记…")
                    .color(DIM)
                    .size(c.px(12.5)),
            )
            .margin(egui::Margin::same(0));
        ui.put(inner, edit);

        // 侧栏用法说明卡
        let hc = c.rect(inner_x, 440.0, inner_w, 158.0);
        kit::panel_dense(&p, hc, 15.0);
        kit::klabel(&p, c, inner_x + 16.0, 460.0, "这条侧栏怎么用");
        let mut cx = inner_x + 16.0;
        let cy = 486.0;
        for chip in [
            "右侧常驻栏 380px",
            "可收成 44px 窄条",
            "快捷键呼出",
            "右键选中内容 → 就这个问",
        ] {
            let cw = kit::pill_w(chip, 10.5);
            if cx + cw > inner_x + inner_w - 16.0 {
                break;
            }
            cx += kit::pill_at(
                &p,
                c,
                cx,
                cy,
                chip,
                MUTED,
                with_alpha(PANEL2, 200),
                Some(LINE),
                10.5,
            ) + 6.0;
        }
        kit::para(
            &p,
            c,
            inner_x + 16.0,
            506.0,
            inner_w - 32.0,
            demo::PAIMON_HOWTO,
            11.5,
            MUTED,
            18.0,
        );

        // 底部状态提示
        kit::note_line(
            &p,
            c,
            inner_x,
            612.0,
            inner_w,
            32.0,
            "仅发送所选上下文 · AI 只改个人数据，总库改动走「提交把关台」",
            NoteKind::Info,
            11.0,
        );
    });
}

/// D-04 右侧问派蒙栏：380 展开 / 44 窄条（`panel_w` 由 `paimon_panel` 动画驱动）。
fn draw_paimon_panel(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, panel_w: f32) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let inner_x1 = c.inner_x1();
    let body_h = body_h(c);
    let x0 = inner_x1 - panel_w;
    let full = Rect::from_min_max(c.pt(x0, BODY_Y), c.pt(inner_x1, BODY_Y + body_h));
    p.rect_filled(full, 0.0, Color32::from_rgba_unmultiplied(6, 11, 30, 226));
    kit::vline(&p, c, x0, BODY_Y, BODY_Y + body_h, LINE);

    if panel_w < 120.0 {
        // 窄条：展开按钮 + 竖排「问派蒙」
        let cx = x0 + panel_w * 0.5;
        let er = c.rect(cx - 13.0, BODY_Y + 14.0, 26.0, 26.0);
        let id = ui.scope_id().with("d04-expand");
        let resp = ui.interact(er, id, Sense::click());
        p.circle_stroke(
            er.center(),
            c.px(12.0),
            Stroke::new(c.px(1.0), if resp.hovered() { SKY } else { LINE }),
        );
        text(
            &p,
            er.center(),
            Align2::CENTER_CENTER,
            "‹",
            c.px(14.0),
            if resp.hovered() { INK } else { MUTED },
        );
        if resp.clicked() {
            st.toggle_paimon();
        }
        for (i, ch) in ["问", "派", "蒙"].iter().enumerate() {
            kit::text_bold(
                &p,
                c.pt(cx, BODY_Y + 62.0 + i as f32 * 20.0),
                Align2::CENTER_CENTER,
                *ch,
                c.px(13.0),
                MUTED,
            );
        }
        widgets::dot_label(
            &p,
            c.pt(cx - 8.0, BODY_Y + body_h - 24.0),
            if st.ai_connected || st.ai.is_configured() {
                VIOLET
            } else {
                WARN
            },
            "",
            c.px(10.0),
            VIOLET,
        );
        text(
            &p,
            c.pt(cx, BODY_Y + body_h - 24.0),
            Align2::CENTER_CENTER,
            "AI",
            c.px(9.5),
            DIM,
        );
        return;
    }

    // 展开态（宽度随动画收敛到 380）
    let ix = x0 + 16.0;
    let iw = panel_w - 32.0;
    let right = inner_x1 - 16.0;
    // 头部
    kit::text_bold(
        &p,
        c.pt(ix, BODY_Y + 24.0),
        Align2::LEFT_CENTER,
        "问派蒙",
        c.px(16.0),
        INK,
    );
    let tw = p
        .layout_no_wrap("问派蒙".to_string(), kit::bold(c.px(16.0)), INK)
        .size()
        .x
        / c.scale;
    let (ai_label, ai_fg, ai_bg): (String, Color32, Color32) = if st.ai.is_configured() {
        let host = st
            .ai
            .config
            .as_ref()
            .map(|c| remote::endpoint_host(c.base_url()))
            .unwrap_or_default();
        (
            format!("AI · {} · 配置", remote::clip_chars(&host, 12)),
            VIOLET,
            with_alpha(VIOLET, 24),
        )
    } else if st.ai_connected {
        (
            "未配置 AI · 点此配置".to_owned(),
            MUTED,
            with_alpha(PANEL2, 200),
        )
    } else {
        (
            "未连接 AI · 点此配置".to_owned(),
            WARN,
            with_alpha(WARN, 22),
        )
    };
    let aw = kit::pill_w(&ai_label, 10.5);
    if ix + tw + 10.0 + aw <= right - 34.0 {
        widgets::pill(
            &p,
            c.rect(ix + tw + 10.0, BODY_Y + 13.0, aw, 22.0),
            &ai_label,
            ai_fg,
            ai_bg,
            Some(with_alpha(ai_fg, 120)),
            c.px(10.5),
        );
        let presp = ui.interact(
            c.rect(ix + tw + 10.0, BODY_Y + 13.0, aw, 22.0),
            ui.scope_id().with("d04-ai-pill"),
            Sense::click(),
        );
        if presp.clicked() {
            st.ai.show_config = !st.ai.show_config;
        }
    }
    // 收起按钮
    let cr = c.rect(right - 26.0, BODY_Y + 11.0, 26.0, 26.0);
    let cresp = ui.interact(cr, ui.scope_id().with("d04-collapse"), Sense::click());
    p.circle_stroke(
        cr.center(),
        c.px(12.0),
        Stroke::new(c.px(1.0), if cresp.hovered() { SKY } else { LINE }),
    );
    text(
        &p,
        cr.center(),
        Align2::CENTER_CENTER,
        "›",
        c.px(14.0),
        if cresp.hovered() { INK } else { MUTED },
    );
    if cresp.clicked() {
        st.toggle_paimon();
    }
    kit::hline(&p, c, x0, inner_x1, BODY_Y + 50.0, LINE);

    let mut y = BODY_Y + 60.0;

    // ---------- 本地 AI 配置面板（仅内存；不预置任何 provider / 密钥 / 云端地址） ----------
    if st.ai.show_config {
        kit::klabel(&p, c, ix, y, "本地 AI 配置（仅内存，不落盘、不上传）");
        y += 14.0;
        text(
            &p,
            c.pt(ix, y),
            Align2::LEFT_CENTER,
            "接口地址（OpenAI 兼容，如 https://host/v1 或 http://127.0.0.1:11434/v1）",
            c.px(9.5),
            MUTED,
        );
        y += 8.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.ai.base_url,
            "https://你的接口/v1",
            11.5,
            true,
        );
        y += 36.0;
        text(
            &p,
            c.pt(ix, y),
            Align2::LEFT_CENTER,
            "模型名",
            c.px(9.5),
            MUTED,
        );
        y += 8.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw,
            30.0,
            &mut st.ai.model,
            "模型名",
            11.5,
            true,
        );
        y += 36.0;
        text(
            &p,
            c.pt(ix, y),
            Align2::LEFT_CENTER,
            "API Key（掩码输入；仅内存；本机免鉴权可留空）",
            c.px(9.5),
            MUTED,
        );
        y += 8.0;
        let key_rect = c.rect(ix, y, iw, 30.0);
        kit::input_bg(&p, key_rect, true);
        let key_inner = widgets::inset(key_rect, c.px(9.0), c.px(4.0));
        let key_edit = egui::TextEdit::singleline(&mut st.ai.api_key)
            .password(true)
            .frame(egui::Frame::NONE)
            .font(theme::font(c.px(11.5)))
            .text_color(INK)
            .hint_text(
                egui::RichText::new("sk-…（可留空）")
                    .color(DIM)
                    .size(c.px(11.5)),
            )
            .margin(egui::Margin::same(0));
        ui.put(key_inner, key_edit);
        y += 38.0;
        if kit::btn(
            ui,
            c,
            ix,
            y,
            96.0,
            30.0,
            "保存配置",
            ButtonKind::Primary,
            reduce,
            true,
        ) {
            st.save_ai_config();
        }
        if kit::btn(
            ui,
            c,
            ix + 102.0,
            y,
            84.0,
            30.0,
            "清空配置",
            ButtonKind::Ghost,
            reduce,
            st.ai.is_configured() || !st.ai.api_key.is_empty(),
        ) {
            st.clear_ai_config();
        }
        if kit::btn(
            ui,
            c,
            ix + 192.0,
            y,
            72.0,
            30.0,
            "收起",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.ai.show_config = false;
        }
        y += 40.0;
        let now = if st.ai.is_configured() {
            let host = st
                .ai
                .config
                .as_ref()
                .map(|c| remote::endpoint_host(c.base_url()))
                .unwrap_or_default();
            let model = st
                .ai
                .config
                .as_ref()
                .map(|c| c.model().to_owned())
                .unwrap_or_default();
            format!("当前：{host} · {model}")
        } else {
            "当前未配置：离线回答模式；清空 = 未配置".to_owned()
        };
        text(
            &p,
            c.pt(ix, y),
            Align2::LEFT_CENTER,
            remote::clip_chars(&now, 46),
            c.px(10.0),
            MUTED,
        );
        y += 18.0;
        let cfg_tip = "不预置任何 provider / 密钥 / 云端地址；密钥只在内存与请求头里，Debug / 日志不输出；云端接口首次与切换地址时提示出网，只发送问题与所选上下文。";
        let cth = kit::note_h(&p, c, cfg_tip, iw, 10.0).max(34.0);
        kit::note_line(&p, c, ix, y, iw, cth, cfg_tip, NoteKind::Info, 10.0);
        return;
    }

    // 未连接 AI：顶部固定降级条（入口不隐藏、个人笔记仍可写）
    if !st.ai.is_configured() && !st.ai_connected {
        let dh = kit::note_h(&p, c, copy::AI_DISCONNECTED, iw, 11.5).max(32.0);
        kit::note_line(
            &p,
            c,
            ix,
            y,
            iw,
            dh,
            copy::AI_DISCONNECTED,
            NoteKind::Warn,
            11.5,
        );
        y += dh + 8.0;
    }

    // 上下文 chips（两行：chip1 / chip2 + 加上下文）
    let chip1 = format!("{} ×", demo::PAIMON_CHIPS[0]);
    let w1 = kit::pill_w(&chip1, 10.5);
    let r1 = c.rect(ix, y, w1, 22.0);
    let id1 = ui.scope_id().with("d04-chip1");
    let resp1 = ui.interact(r1, id1, Sense::click());
    p.rect(
        r1,
        theme::cr(11.0),
        with_alpha(SKY, 18),
        Stroke::new(c.px(1.0), with_alpha(SKY, 80)),
        egui::StrokeKind::Inside,
    );
    text(
        &p,
        r1.center(),
        Align2::CENTER_CENTER,
        &chip1,
        c.px(10.5),
        INK2,
    );
    if resp1.clicked() {
        st.toast.show("已移除上下文");
    }
    y += 28.0;
    let chip2 = format!("{} ×", demo::PAIMON_CHIPS[1]);
    let w2 = kit::pill_w(&chip2, 10.5);
    let r2 = c.rect(ix, y, w2, 22.0);
    let id2 = ui.scope_id().with("d04-chip2");
    let resp2 = ui.interact(r2, id2, Sense::click());
    p.rect(
        r2,
        theme::cr(11.0),
        with_alpha(SKY, 18),
        Stroke::new(c.px(1.0), with_alpha(SKY, 80)),
        egui::StrokeKind::Inside,
    );
    text(
        &p,
        r2.center(),
        Align2::CENTER_CENTER,
        &chip2,
        c.px(10.5),
        INK2,
    );
    if resp2.clicked() {
        st.toast.show("已移除上下文");
    }
    let ar = c.rect(ix + w2 + 6.0, y, 86.0, 22.0);
    let ida = ui.scope_id().with("d04-addctx");
    let respa = ui.interact(ar, ida, Sense::click());
    kit::dashed_rect(
        &p,
        ar,
        if respa.hovered() {
            SKY
        } else {
            with_alpha(SKY, 110)
        },
        c.px(1.0),
        c.px(4.0),
        c.px(3.0),
    );
    text(
        &p,
        ar.center(),
        Align2::CENTER_CENTER,
        "＋ 加上下文",
        c.px(10.5),
        if respa.hovered() { INK } else { MUTED },
    );
    if respa.clicked() {
        st.toast.show("已添加上下文：星点「动量守恒」· 出处签");
    }
    y += 30.0;

    // 提示条：仅发送所选上下文 / 云端出网提示 / AI 只改个人数据
    let th = kit::note_h(&p, c, demo::PAIMON_TIP, iw, 10.5).max(30.0);
    kit::note_line(&p, c, ix, y, iw, th, demo::PAIMON_TIP, NoteKind::Info, 10.5);
    y += th + 10.0;

    // 用户气泡（右对齐）：真实配置时显示最近一次提问与接口位置。
    let (quote_txt, question_txt) = if st.ai.is_configured() && !st.ai.last_question.is_empty() {
        (
            format!(
                "· {}",
                if st.ai.is_local() {
                    "本地接口"
                } else {
                    "云端接口"
                }
            ),
            st.ai.last_question.clone(),
        )
    } else {
        (
            demo::PAIMON_QUOTE.to_owned(),
            demo::PAIMON_QUESTION.to_owned(),
        )
    };
    let qw = (kit::est_w(&question_txt, 12.5) + 26.0).min(iw - 24.0);
    let qr = c.rect(right - qw, y, qw, 62.0);
    p.rect(
        qr,
        theme::cr(14.0),
        with_alpha(SKY, 26),
        Stroke::new(c.px(1.0), with_alpha(SKY, 70)),
        egui::StrokeKind::Inside,
    );
    text(
        &p,
        c.pt(qr.left() + 12.0, y + 18.0),
        Align2::LEFT_CENTER,
        remote::clip_chars(&quote_txt, 28),
        c.px(10.5),
        DIM,
    );
    kit::para(
        &p,
        c,
        qr.left() + 12.0,
        y + 28.0,
        qw - 24.0,
        &question_txt,
        12.5,
        INK,
        18.0,
    );
    y += 62.0 + 10.0;

    // AI 气泡：未配置且演示开关关 → 降级；已配置 → 真实回复 / 错误 / 出网确认；否则演示示例。
    let ai_on = st.ai.is_configured() || st.ai_connected;
    if !ai_on {
        let bh = 128.0;
        let br = c.rect(ix, y, iw, bh);
        widgets::card(
            &p,
            br,
            15.0,
            with_alpha(PANEL2, 226),
            Some(with_alpha(WARN, 90)),
        );
        kit::note_line(
            &p,
            c,
            ix + 12.0,
            y + 12.0,
            iw - 24.0,
            34.0,
            copy::AI_DISCONNECTED,
            NoteKind::Warn,
            11.0,
        );
        kit::para(
            &p,
            c,
            ix + 12.0,
            y + 54.0,
            iw - 24.0,
            demo::PAIMON_DEGRADE_BODY,
            11.5,
            MUTED,
            18.0,
        );
        y += bh + 10.0;
    } else if st.ai.is_configured() {
        let bh = 196.0;
        let br = c.rect(ix, y, iw, bh);
        widgets::card(
            &p,
            br,
            15.0,
            with_alpha(PANEL2, 226),
            Some(with_alpha(VIOLET, 95)),
        );
        let pw = kit::pill_w("AI 生成", 10.5);
        widgets::pill(
            &p,
            c.rect(ix + 12.0, y + 12.0, pw, 21.0),
            "AI 生成",
            VIOLET,
            with_alpha(VIOLET, 26),
            Some(with_alpha(VIOLET, 120)),
            c.px(10.5),
        );
        let model = st
            .ai
            .config
            .as_ref()
            .map(|cc| cc.model().to_owned())
            .unwrap_or_default();
        let host = st
            .ai
            .config
            .as_ref()
            .map(|cc| remote::endpoint_host(cc.base_url()))
            .unwrap_or_default();
        text(
            &p,
            c.pt(ix + 12.0 + pw + 8.0, y + 23.0),
            Align2::LEFT_CENTER,
            remote::clip_chars(&format!("{model} · {host}"), 30),
            c.px(10.0),
            MUTED,
        );
        if st.ai.confirm_cloud {
            let tip = format!(
                "将向 {host} 发送：你的问题 + 当前选中节点的概念/公式（必要上下文）；不发送账号、口令、整库数据。"
            );
            kit::para(
                &p,
                c,
                ix + 12.0,
                y + 42.0,
                iw - 24.0,
                &tip,
                11.0,
                INK2,
                18.0,
            );
            if kit::btn(
                ui,
                c,
                ix + 12.0,
                y + 148.0,
                92.0,
                30.0,
                "确认发送",
                ButtonKind::Primary,
                reduce,
                true,
            ) {
                st.confirm_ai_cloud_send();
            }
            if kit::btn(
                ui,
                c,
                ix + 110.0,
                y + 148.0,
                72.0,
                30.0,
                "取消",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.cancel_ai_cloud_send();
            }
        } else if st.ai.pending {
            text(
                &p,
                c.pt(ix + 12.0, y + 60.0),
                Align2::LEFT_CENTER,
                "派蒙正在思考…（后台线程请求中，界面不阻塞）",
                c.px(11.5),
                MUTED,
            );
        } else if let Some(err) = &st.ai.error {
            kit::note_line(
                &p,
                c,
                ix + 12.0,
                y + 42.0,
                iw - 24.0,
                46.0,
                &format!("AI 调用失败：{err}"),
                NoteKind::Danger,
                10.5,
            );
            if kit::btn(
                ui,
                c,
                ix + 12.0,
                y + 148.0,
                72.0,
                28.0,
                "重试",
                ButtonKind::Ghost,
                reduce,
                !st.ai.last_question.is_empty(),
            ) {
                st.retry_ai();
            }
            if kit::btn(
                ui,
                c,
                ix + 90.0,
                y + 148.0,
                96.0,
                28.0,
                "去改配置",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.ai.show_config = true;
            }
        } else if let Some((reply, model)) = &st.ai.reply {
            let progress = ease_out_cubic(st.answer_anim.value());
            let shown = widgets::typewriter(reply, progress);
            let _ = kit::para(
                &p,
                c,
                ix + 12.0,
                y + 42.0,
                iw - 24.0,
                &shown,
                12.5,
                INK2,
                20.0,
            );
            let basis = format!("经由 {model} · 仅发送了你的问题与所选上下文 · 非高考评分口径");
            kit::para(
                &p,
                c,
                ix + 12.0,
                y + 142.0,
                iw - 24.0,
                &remote::clip_chars(&basis, 46),
                10.0,
                DIM,
                15.0,
            );
        } else {
            kit::para(
                &p,
                c,
                ix + 12.0,
                y + 44.0,
                iw - 24.0,
                "配置已就绪：输入问题后回车或点「发送」，真实回答会显示在这里。",
                11.5,
                MUTED,
                18.0,
            );
        }
        y += bh + 10.0;
    } else {
        let bh = 196.0;
        let br = c.rect(ix, y, iw, bh);
        widgets::card(
            &p,
            br,
            15.0,
            with_alpha(PANEL2, 226),
            Some(with_alpha(VIOLET, 95)),
        );
        let pw = kit::pill_w("AI 生成", 10.5);
        widgets::pill(
            &p,
            c.rect(ix + 12.0, y + 12.0, pw, 21.0),
            "AI 生成",
            VIOLET,
            with_alpha(VIOLET, 26),
            Some(with_alpha(VIOLET, 120)),
            c.px(10.5),
        );
        text(
            &p,
            c.pt(ix + 12.0 + pw + 8.0, y + 23.0),
            Align2::LEFT_CENTER,
            "参考解析，非高考评分口径",
            c.px(10.5),
            MUTED,
        );
        // 打字机
        let progress = ease_out_cubic(st.answer_anim.value());
        let shown = widgets::typewriter(demo::PAIMON_ANSWER, progress);
        let text_h = kit::para(
            &p,
            c,
            ix + 12.0,
            y + 42.0,
            iw - 24.0,
            &shown,
            12.5,
            INK2,
            20.0,
        );
        // 打字光标（未完成且未减少动效）
        if st.answer_anim.is_animating() && !reduce {
            let blink = ((st.time * 2.4).sin() * 0.5 + 0.5) > 0.5;
            if blink {
                let cy = y + 42.0 + text_h.min(80.0) - 4.0;
                p.rect_filled(c.rect(ix + 16.0, cy, 6.0, 2.0), theme::cr(1.0), VIOLET);
            }
        }
        let basis_y = y + 130.0;
        kit::hline(
            &p,
            c,
            ix + 12.0,
            ix + iw - 12.0,
            basis_y,
            with_alpha(VIOLET, 80),
        );
        kit::para(
            &p,
            c,
            ix + 12.0,
            basis_y + 8.0,
            iw - 24.0,
            demo::PAIMON_BASIS,
            10.5,
            DIM,
            16.0,
        );
        y += bh + 10.0;
    }

    // 建议动作 4 枚
    let actions_enabled = st.ai.is_configured() || st.ai_connected;
    let mut ax = ix;
    for action in demo::PAIMON_ACTIONS {
        let aw = kit::est_w(action, 11.0) + 22.0;
        if kit::btn(
            ui,
            c,
            ax,
            y,
            aw,
            26.0,
            action,
            ButtonKind::Soft,
            reduce,
            actions_enabled,
        ) {
            st.paimon_action(action);
        }
        ax += aw + 6.0;
    }
    y += 34.0;

    // 写入个人笔记 / 提交把关台
    if kit::btn(
        ui,
        c,
        ix,
        y,
        108.0,
        28.0,
        "写入个人笔记",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.write_personal_note();
    }
    let submit_label = if st.server_connected {
        "提交把关台"
    } else {
        "提交把关台 · 未连接服务端"
    };
    let sw = kit::est_w(submit_label, 10.0) + 26.0;
    if kit::btn(
        ui,
        c,
        ix + 116.0,
        y,
        sw,
        28.0,
        submit_label,
        ButtonKind::Ghost,
        reduce,
        st.server_connected,
    ) {
        st.submit_to_review();
    }
    if !st.server_connected {
        text(
            &p,
            c.pt(ix, y + 40.0),
            Align2::LEFT_CENTER,
            "未连接服务端：只改个人笔记；总库改动待连接后提交",
            c.px(10.0),
            DIM,
        );
    }

    // 底部输入条
    let foot_y = BODY_Y + body_h - 52.0;
    kit::hline(&p, c, x0, inner_x1, foot_y - 8.0, LINE);
    // 麦克风小圆钮
    let mic = c.rect(ix, foot_y + 2.0, 28.0, 28.0);
    let mresp = ui.interact(mic, ui.scope_id().with("d04-mic"), Sense::click());
    p.circle_stroke(
        mic.center(),
        c.px(13.0),
        Stroke::new(c.px(1.0), if mresp.hovered() { SKY } else { LINE }),
    );
    p.circle_filled(mic.center(), c.px(2.5), MUTED);
    p.line_segment(
        [
            c.pt(ix + 14.0, foot_y + 24.0),
            c.pt(ix + 14.0, foot_y + 28.0),
        ],
        Stroke::new(c.px(1.2), MUTED),
    );
    if mresp.clicked() {
        st.toast.show("语音输入 · 暂未开放");
    }
    // 输入框
    let ir = c.rect(ix + 34.0, foot_y, iw - 34.0 - 50.0, 32.0);
    kit::input_bg(&p, ir, true);
    let inner = widgets::inset(ir, c.px(9.0), c.px(4.0));
    let edit = egui::TextEdit::singleline(&mut st.paimon_input)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(12.0)))
        .text_color(INK)
        .hint_text(
            egui::RichText::new("问派蒙，或先选一段文字")
                .color(DIM)
                .size(c.px(12.0)),
        )
        .margin(egui::Margin::same(0));
    let resp = ui.put(inner, edit);
    let enter = resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
    if enter
        || kit::btn(
            ui,
            c,
            right - 44.0,
            foot_y,
            44.0,
            32.0,
            "发送",
            ButtonKind::Soft,
            reduce,
            true,
        )
    {
        st.send_paimon();
    }
    let _ = (SKY, GOLD, WARN);
}
