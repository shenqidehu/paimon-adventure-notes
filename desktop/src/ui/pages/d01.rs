//! D-01 控制中心总览：三统计卡 + 待审摘要（标题摘要）+ 任务与备份 + 能力清单单列。
//!
//! 状态：已连接服务端 · 有待办（代表态）/ 未连接服务端（`Q1_OFFLINE=1`）/ 待办为空（`Q1_EMPTY=1`）。

use egui::{Align2, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_W, INNER_X0, Page};

const CARD_W: f32 = (INNER_W - 28.0) / 3.0;
const LEFT_W: f32 = 618.0;
const GAP: f32 = 14.0;

/// 绘制 D-01。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let connected = st.server_connected;
    let empty = st.todos_empty;

    // ---------- 顶部待办摘要行 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 84.0;
        kit::klabel(&p, c, INNER_X0, y, "待办摘要");
        let mut x = INNER_X0 + 54.0;
        let (pending_label, pending_fg, pending_bg) = if !connected {
            ("待审 —".to_string(), MUTED, with_alpha(PANEL2, 200))
        } else if empty {
            ("待审 0".to_string(), OK, with_alpha(OK, 22))
        } else {
            ("待审 3".to_string(), WARN, with_alpha(WARN, 22))
        };
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            &pending_label,
            pending_fg,
            pending_bg,
            Some(with_alpha(pending_fg, 110)),
            11.0,
        ) + 8.0;
        let (fail_label, fail_fg, fail_bg) = if !connected {
            ("失败任务 —".to_string(), MUTED, with_alpha(PANEL2, 200))
        } else if empty {
            ("失败任务 0".to_string(), OK, with_alpha(OK, 22))
        } else {
            ("失败任务 1".to_string(), DANGER, with_alpha(DANGER, 22))
        };
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            &fail_label,
            fail_fg,
            fail_bg,
            Some(with_alpha(fail_fg, 110)),
            11.0,
        ) + 8.0;
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            "上次备份 昨天 03:12 · 校验通过",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            11.0,
        ) + 8.0;
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            "自编示例库 · 12 题 · 18 节点",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            11.0,
        );
        let right = if connected {
            "本地档案 · 已连接服务端"
        } else {
            "未连接服务端 · 本地演示数据"
        };
        text(
            &p,
            c.pt(INNER_X0 + INNER_W, y),
            Align2::RIGHT_CENTER,
            right,
            c.px(12.0),
            if connected { DIM } else { DANGER },
        );
        let _ = x;
    });

    // ---------- 三统计卡 ----------
    let card_y = 102.0;
    let card_h = 106.0;
    // 卡 1：待审
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        kit::panel_dense(&p, c.rect(x, card_y, CARD_W, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "待审");
        if kit::btn(
            ui,
            c,
            x + CARD_W - 16.0 - 74.0,
            card_y + 10.0,
            74.0,
            24.0,
            "去把关台",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.goto(Page::Review);
        }
        let (big, sub_line, foot) = if !connected {
            (
                "—",
                "未连接服务端，待审数量未知",
                "连接后读取 GET /api/v1/reviews/pending",
            )
        } else if empty {
            ("0", "条 · 待办为空", "没有需要决定的对象 · 自审禁止")
        } else {
            (
                "3",
                "条 · 需要另一位管理员决定",
                "question 2 · knowledge_node 1 · 自审禁止",
            )
        };
        let r = kit::text_bold(
            &p,
            c.pt(x + 16.0, card_y + 54.0),
            Align2::LEFT_CENTER,
            big,
            c.px(30.0),
            INK,
        );
        let bw = (r.right() - c.origin.x) / c.scale - (x + 16.0);
        text(
            &p,
            c.pt(x + 16.0 + bw + 8.0, card_y + 60.0),
            Align2::LEFT_CENTER,
            sub_line,
            c.px(12.0),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 16.0, card_y + 86.0),
            Align2::LEFT_CENTER,
            foot,
            c.px(11.0),
            DIM,
        );
    });
    // 卡 2：失败任务
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0 + CARD_W + GAP;
        kit::panel_dense(&p, c.rect(x, card_y, CARD_W, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "失败任务");
        if kit::btn(
            ui,
            c,
            x + CARD_W - 16.0 - 86.0,
            card_y + 10.0,
            86.0,
            24.0,
            "去任务队列",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.goto(Page::Jobs);
        }
        let (big, sub_line, foot) = if !connected {
            (
                "—",
                "未连接服务端，任务状态未知",
                "连接后读取 GET /api/v1/jobs",
            )
        } else if empty {
            (
                "0",
                "条 · 没有失败任务",
                "重试仅 failed 可点；取消仅 queued / running 可点",
            )
        } else {
            (
                "1",
                "条 · 最近失败 ingest.recognize",
                "重试仅 failed 可点；取消仅 queued / running 可点",
            )
        };
        let r = kit::text_bold(
            &p,
            c.pt(x + 16.0, card_y + 54.0),
            Align2::LEFT_CENTER,
            big,
            c.px(30.0),
            INK,
        );
        let bw = (r.right() - c.origin.x) / c.scale - (x + 16.0);
        text(
            &p,
            c.pt(x + 16.0 + bw + 8.0, card_y + 60.0),
            Align2::LEFT_CENTER,
            sub_line,
            c.px(12.0),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 16.0, card_y + 86.0),
            Align2::LEFT_CENTER,
            foot,
            c.px(11.0),
            DIM,
        );
    });
    // 卡 3：上次备份
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0 + (CARD_W + GAP) * 2.0;
        kit::panel_dense(&p, c.rect(x, card_y, CARD_W, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "上次备份");
        let pw = kit::pill_w("校验通过", 11.0);
        widgets::pill(
            &p,
            c.rect(x + CARD_W - 16.0 - pw, card_y + 11.0, pw, 22.0),
            "校验通过",
            OK,
            with_alpha(OK, 22),
            Some(with_alpha(OK, 110)),
            c.px(11.0),
        );
        let r = kit::text_bold(
            &p,
            c.pt(x + 16.0, card_y + 54.0),
            Align2::LEFT_CENTER,
            "昨天 03:12",
            c.px(24.0),
            INK,
        );
        let bw = (r.right() - c.origin.x) / c.scale - (x + 16.0);
        text(
            &p,
            c.pt(x + 16.0 + bw + 8.0, card_y + 60.0),
            Align2::LEFT_CENTER,
            demo::BACKUP_FILE,
            c.px(11.5),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 16.0, card_y + 86.0),
            Align2::LEFT_CENTER,
            "12.4 MiB · drill 只读源通过 · 恢复前先写 .pre-restore-<ts>",
            c.px(11.0),
            DIM,
        );
    });

    // ---------- 左列 · 待审摘要 ----------
    let sum_y = 222.0;
    let sum_h = 254.0;
    kit::staggered(ui, c, elapsed, reduce, 4, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        kit::panel_dense(&p, c.rect(x, sum_y, LEFT_W, sum_h), 15.0);
        let more = if connected {
            format!(
                "GET /api/v1/reviews/pending · 待审 {}",
                if empty { 0 } else { 3 }
            )
        } else {
            "GET /api/v1/reviews/pending".to_string()
        };
        kit::section(
            &p,
            c,
            x + 16.0,
            sum_y + 24.0,
            LEFT_W - 32.0,
            "待审摘要",
            &more,
        );
        if !connected || empty {
            let (msg, kind) = if !connected {
                (
                    "未连接服务端 · 待审摘要不可用；连接后读取 GET /api/v1/reviews/pending，决定 / 下架仅管理员（403 FORBIDDEN），自审被拒（403 SELF_REVIEW_FORBIDDEN）。",
                    NoteKind::Warn,
                )
            } else {
                (
                    "待办为空 · 当前没有待审对象。待审列表按标题摘要展示；决定 / 下架仅管理员，自审被拒（403 SELF_REVIEW_FORBIDDEN）。",
                    NoteKind::Ok,
                )
            };
            let hh = kit::note_h(&p, c, msg, LEFT_W - 32.0, 11.5).max(44.0);
            kit::note_line(
                &p,
                c,
                x + 16.0,
                sum_y + 52.0,
                LEFT_W - 32.0,
                hh,
                msg,
                kind,
                11.5,
            );
        } else {
            let row_h = 52.0;
            for (i, item) in demo::PENDING_SUMMARY.iter().enumerate() {
                let ry = sum_y + 46.0 + i as f32 * row_h;
                let row = c.rect(x + 14.0, ry, LEFT_W - 28.0, row_h - 6.0);
                if i == 0 {
                    p.rect_filled(row, q1_ui::theme::cr(8.0), with_alpha(SKY, 10));
                }
                if i + 1 < demo::PENDING_SUMMARY.len() {
                    kit::hline(&p, c, x + 18.0, x + LEFT_W - 18.0, ry + row_h - 4.0, LINE);
                }
                let (fg, bg) = if item.kind == "question" {
                    (GOLD, with_alpha(GOLD, 22))
                } else {
                    (MUTED, with_alpha(PANEL2, 200))
                };
                let pw = kit::pill_w(item.kind, 10.5);
                widgets::pill(
                    &p,
                    c.rect(x + 24.0, ry + 14.0, pw, 21.0),
                    item.kind,
                    fg,
                    bg,
                    Some(with_alpha(fg, 110)),
                    c.px(10.5),
                );
                let tx = x + 24.0 + pw + 10.0;
                let r = text(
                    &p,
                    c.pt(tx, ry + 15.0),
                    Align2::LEFT_CENTER,
                    item.id,
                    c.px(13.0),
                    INK,
                );
                let id_w = (r.right() - c.origin.x) / c.scale - tx;
                text(
                    &p,
                    c.pt(tx + id_w + 8.0, ry + 15.0),
                    Align2::LEFT_CENTER,
                    format!("· {}", item.version),
                    c.px(12.0),
                    DIM,
                );
                let line2 = format!("{} · {}", item.meta, item.summary);
                text(
                    &p,
                    c.pt(tx, ry + 34.0),
                    Align2::LEFT_CENTER,
                    line2,
                    c.px(11.5),
                    MUTED,
                );
                if kit::btn(
                    ui,
                    c,
                    x + LEFT_W - 16.0 - 62.0,
                    ry + 12.0,
                    62.0,
                    24.0,
                    "去决定",
                    ButtonKind::Ghost,
                    reduce,
                    true,
                ) {
                    st.review_selected = i;
                    st.goto(Page::Review);
                }
            }
        }
        let why = "现状 GET /reviews/pending 只回 target_type / target_id / status / version / updated_at；S3-A 已补标题摘要字段，摘要列显示标题摘要。决定 / 下架仅管理员（403 FORBIDDEN），自审被拒（403 SELF_REVIEW_FORBIDDEN）。";
        widgets::paragraph(
            &p,
            c.rect(x + 16.0, sum_y + sum_h - 62.0, LEFT_W - 32.0, 52.0),
            why,
            c.px(11.0),
            DIM,
            c.px(17.0),
        );
    });

    // ---------- 左列 · 任务与备份 ----------
    let job_y = sum_y + sum_h + GAP;
    let job_h = 872.0 - job_y;
    kit::staggered(ui, c, elapsed, reduce, 5, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        kit::panel_dense(&p, c.rect(x, job_y, LEFT_W, job_h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            job_y + 24.0,
            LEFT_W - 32.0,
            "任务与备份",
            "GET /api/v1/jobs · q1-backup-v1（HTTP + CLI）",
        );
        let sub_w = (LEFT_W - 28.0 - 12.0) * 0.5;
        let sub_y = job_y + 44.0;
        let sub_h = job_h - 44.0 - 14.0;
        // 任务队列
        let sx = x + 14.0;
        kit::sub_card(&p, c.rect(sx, sub_y, sub_w, sub_h), 10.0);
        kit::klabel(&p, c, sx + 12.0, sub_y + 20.0, "任务队列 · 失败 1");
        text(
            &p,
            c.pt(sx + sub_w - 12.0, sub_y + 20.0),
            Align2::RIGHT_CENTER,
            "jobs",
            c.px(10.5),
            DIM,
        );
        if connected {
            let ry = sub_y + 50.0;
            widgets::dot_label(&p, c.pt(sx + 16.0, ry), DANGER, "", c.px(11.0), DANGER);
            widgets::text_mono(
                &p,
                c.pt(sx + 30.0, ry),
                Align2::LEFT_CENTER,
                "ingest.recognize · failed",
                c.px(12.0),
                INK,
            );
            widgets::paragraph(
                &p,
                c.rect(sx + 30.0, ry + 14.0, sub_w - 92.0, 44.0),
                &format!("失败原因（脱敏，500 字上限）：{}", demo::JOB_FAIL_REASON),
                c.px(11.0),
                MUTED,
                c.px(17.0),
            );
            if kit::btn(
                ui,
                c,
                sx + sub_w - 12.0 - 46.0,
                ry - 12.0,
                46.0,
                24.0,
                "重试",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.toast.show("已重试任务 ingest.recognize（演示）");
            }
        } else {
            widgets::paragraph(
                &p,
                c.rect(sx + 12.0, sub_y + 42.0, sub_w - 24.0, 60.0),
                "未连接服务端 · 无法读取 GET /api/v1/jobs。连接后可查看失败任务并重试（仅 failed 可重试）。",
                c.px(11.5),
                DIM,
                c.px(18.0),
            );
        }
        widgets::paragraph(
            &p,
            c.rect(sx + 12.0, sub_y + sub_h - 78.0, sub_w - 24.0, 70.0),
            "取消仅 queued / running 可点（409 JOB_NOT_CANCELLABLE）；重试仅 failed 可点（409 JOB_NOT_RETRYABLE）。失败原因不显示堆栈。",
            c.px(10.5),
            DIM,
            c.px(16.0),
        );
        // 上次备份
        let bx = sx + sub_w + 12.0;
        kit::sub_card(&p, c.rect(bx, sub_y, sub_w, sub_h), 10.0);
        kit::klabel(&p, c, bx + 12.0, sub_y + 20.0, "上次备份");
        let pw = kit::pill_w("drill 通过", 10.5);
        widgets::pill(
            &p,
            c.rect(bx + sub_w - 12.0 - pw, sub_y + 10.0, pw, 21.0),
            "drill 通过",
            OK,
            with_alpha(OK, 22),
            Some(with_alpha(OK, 110)),
            c.px(10.5),
        );
        text(
            &p,
            c.pt(bx + 12.0, sub_y + 50.0),
            Align2::LEFT_CENTER,
            demo::BACKUP_FILE,
            c.px(13.0),
            INK,
        );
        widgets::paragraph(
            &p,
            c.rect(bx + 12.0, sub_y + 62.0, sub_w - 24.0, 44.0),
            demo::BACKUP_META,
            c.px(11.0),
            MUTED,
            c.px(17.0),
        );
        let by = sub_y + 116.0;
        if kit::btn(
            ui,
            c,
            bx + 12.0,
            by,
            54.0,
            24.0,
            "校验",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast
                .show("已校验 q1-backup-20261230.zip · 校验通过（演示）");
        }
        if kit::btn(
            ui,
            c,
            bx + 12.0 + 60.0,
            by,
            54.0,
            24.0,
            "演练",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast.show("只读源演练通过（演示）");
        }
        if kit::btn(
            ui,
            c,
            bx + 12.0 + 120.0,
            by,
            54.0,
            24.0,
            "恢复",
            ButtonKind::Danger,
            reduce,
            true,
        ) {
            st.toast
                .show("恢复前先写 .pre-restore-<ts>；失败自动回滚（演示）");
        }
        widgets::paragraph(
            &p,
            c.rect(bx + 12.0, sub_y + 152.0, sub_w - 24.0, 110.0),
            demo::RESTORE_NOTE,
            c.px(10.5),
            DIM,
            c.px(16.5),
        );
    });

    // ---------- 右列 · 能力清单 ----------
    let cap_x = INNER_X0 + LEFT_W + GAP;
    let cap_w = INNER_W - LEFT_W - GAP;
    kit::staggered(ui, c, elapsed, reduce, 6, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(cap_x, sum_y, cap_w, job_y + job_h - sum_y), 15.0);
        kit::section(
            &p,
            c,
            cap_x + 16.0,
            sum_y + 24.0,
            cap_w - 32.0,
            "能力清单",
            "GET /api/v1/capabilities · 只列真实已实现",
        );
        let mut cx = cap_x + 16.0;
        for label in [
            "instance_role self_hosted",
            "upstream_publish false",
            "features · 实有能力见下",
        ] {
            cx += kit::pill_at(
                &p,
                c,
                cx,
                sum_y + 48.0,
                label,
                MUTED,
                with_alpha(PANEL2, 200),
                Some(LINE),
                10.5,
            ) + 6.0;
        }
        let mut ly = sum_y + 72.0;
        let row_h = 27.0;
        for (i, (cap, page)) in demo::CAPABILITIES.iter().enumerate() {
            if ly + row_h > sum_y + 456.0 {
                break;
            }
            widgets::dot_label(&p, c.pt(cap_x + 20.0, ly + 10.0), OK, "", c.px(11.0), OK);
            text(
                &p,
                c.pt(cap_x + 32.0, ly + 10.0),
                Align2::LEFT_CENTER,
                *cap,
                c.px(11.5),
                INK2,
            );
            text(
                &p,
                c.pt(cap_x + cap_w - 16.0, ly + 10.0),
                Align2::RIGHT_CENTER,
                *page,
                c.px(10.0),
                DIM,
            );
            if i + 1 < demo::CAPABILITIES.len() {
                kit::hline(
                    &p,
                    c,
                    cap_x + 16.0,
                    cap_x + cap_w - 16.0,
                    ly + row_h - 3.0,
                    with_alpha(LINE, 150),
                );
            }
            ly += row_h;
        }
        let note_y = sum_y + 466.0;
        let note_w = cap_w - 32.0;
        let nh = kit::note_h(&p, c, demo::UNIMPLEMENTED, note_w, 11.0).max(40.0);
        kit::note_line(
            &p,
            c,
            cap_x + 16.0,
            note_y,
            note_w,
            nh,
            demo::UNIMPLEMENTED,
            NoteKind::Warn,
            11.0,
        );
        let why = "能力清单来自 GET /capabilities 与 S3-A 已落地接口，只列已实现能力；自建实例不推送主库。";
        widgets::paragraph(
            &p,
            c.rect(cap_x + 16.0, note_y + nh + 10.0, note_w, 52.0),
            why,
            c.px(10.5),
            DIM,
            c.px(16.5),
        );
        let _ = (SKY, GOLD);
    });
}
