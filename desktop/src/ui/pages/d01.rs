//! D-01 控制中心总览：三统计卡 + 待审摘要（标题摘要）+ 任务与备份 + 能力清单单列。
//!
//! 状态：已连接服务端 · 有待办（代表态）/ 未连接服务端（`Q1_OFFLINE=1`）/ 待办为空（`Q1_EMPTY=1`）。

use egui::{Align2, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};
use serde_json::Value;

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote;
use crate::ui::state::{DesktopState, INNER_X0, Page};

const GAP: f32 = 14.0;
/// 左列宽度：按可用宽等比例（1440 宽时 618 / 1184 ≈ 51.3%），保证右列能力清单至少 330 宽。
fn left_w(c: &Canvas) -> f32 {
    (c.inner_w() * (618.0 / 1184.0)).clamp(380.0, (c.inner_w() - GAP - 330.0).max(380.0))
}

/// 三张统计卡的单卡宽度（可用宽三等分，间隔 14）。
fn card_w(c: &Canvas) -> f32 {
    ((c.inner_w() - GAP * 2.0) / 3.0).max(240.0)
}

/// 绘制 D-01。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    // 已连接服务端：显示真实数据总览（离线时保持原演示态）。
    if st.real_review_mode() {
        draw_real(ui, c, st);
        return;
    }
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let connected = st.server_connected;
    let empty = st.todos_empty;
    let inner_w = c.inner_w();
    let card_w = card_w(c);
    let left_w = left_w(c);
    // 内容底部：状态行上沿再留 PAD（1440×900 时 852）。
    let bottom = c.bottom();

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
            "本地数据 · 12 题 · 18 节点",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            11.0,
        );
        let right = if connected {
            "本地档案 · 已连接服务端"
        } else {
            "未连接服务端 · 本地数据"
        };
        text(
            &p,
            c.pt(c.inner_x1(), y),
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
        kit::panel_dense(&p, c.rect(x, card_y, card_w, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "待审");
        if kit::btn(
            ui,
            c,
            x + card_w - 16.0 - 74.0,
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
        let x = INNER_X0 + card_w + GAP;
        kit::panel_dense(&p, c.rect(x, card_y, card_w, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "失败任务");
        if kit::btn(
            ui,
            c,
            x + card_w - 16.0 - 86.0,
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
        let x = INNER_X0 + (card_w + GAP) * 2.0;
        kit::panel_dense(&p, c.rect(x, card_y, card_w, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "上次备份");
        let pw = kit::pill_w("校验通过", 11.0);
        widgets::pill(
            &p,
            c.rect(x + card_w - 16.0 - pw, card_y + 11.0, pw, 22.0),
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
        kit::panel_dense(&p, c.rect(x, sum_y, left_w, sum_h), 15.0);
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
            left_w - 32.0,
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
            let hh = kit::note_h(&p, c, msg, left_w - 32.0, 11.5).max(44.0);
            kit::note_line(
                &p,
                c,
                x + 16.0,
                sum_y + 52.0,
                left_w - 32.0,
                hh,
                msg,
                kind,
                11.5,
            );
        } else {
            let row_h = 52.0;
            for (i, item) in demo::PENDING_SUMMARY.iter().enumerate() {
                let ry = sum_y + 46.0 + i as f32 * row_h;
                let row = c.rect(x + 14.0, ry, left_w - 28.0, row_h - 6.0);
                if i == 0 {
                    p.rect_filled(row, q1_ui::theme::cr(8.0), with_alpha(SKY, 10));
                }
                if i + 1 < demo::PENDING_SUMMARY.len() {
                    kit::hline(&p, c, x + 18.0, x + left_w - 18.0, ry + row_h - 4.0, LINE);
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
                    x + left_w - 16.0 - 62.0,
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
            c.rect(x + 16.0, sum_y + sum_h - 62.0, left_w - 32.0, 52.0),
            why,
            c.px(11.0),
            DIM,
            c.px(17.0),
        );
    });

    // ---------- 左列 · 任务与备份 ----------
    let job_y = sum_y + sum_h + GAP;
    let job_h = bottom - job_y;
    kit::staggered(ui, c, elapsed, reduce, 5, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        kit::panel_dense(&p, c.rect(x, job_y, left_w, job_h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            job_y + 24.0,
            left_w - 32.0,
            "任务与备份",
            "GET /api/v1/jobs · q1-backup-v1（HTTP + CLI）",
        );
        let sub_w = (left_w - 28.0 - 12.0) * 0.5;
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
                st.toast.show("已重试任务 ingest.recognize");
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
            st.toast.show("已校验 q1-backup-20261230.zip · 校验通过");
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
            st.toast.show("只读源演练通过");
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
            st.toast.show("恢复前先写 .pre-restore-<ts>；失败自动回滚");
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
    let cap_x = INNER_X0 + left_w + GAP;
    let cap_w = inner_w - left_w - GAP;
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
        let why = "能力清单来自服务端能力声明与已上线接口，只列已实现能力；自建实例不推送主库。";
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

/// 已连接服务端：D-01 真实数据总览（待审 / 任务 / 备份 / 能力）。
///
/// 数字全部来自服务端：待审与任务为分页累计（服务端列表接口没有 `total` 字段），
/// 备份取 `GET /backups`（仅 admin），能力取 `GET /capabilities`，版本取 `GET /health`。
fn draw_real(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let inner_w = c.inner_w();
    let card_w = card_w(c);
    let left_w = left_w(c);
    let bottom = c.bottom();
    let Some(d) = st.remote.data.as_ref() else {
        return;
    };
    let pending_total = d.pending_total;
    let pending_by_type = d.pending_by_type.clone();
    let pending_rows: Vec<remote::PendingRow> = d
        .pending_reviews
        .iter()
        .filter_map(remote::parse_pending)
        .collect();
    let jobs: Vec<(String, String, String)> = d
        .jobs
        .iter()
        .map(|j| {
            (
                j.get("type")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_owned(),
                j.get("status")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_owned(),
                j.get("error")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_owned(),
            )
        })
        .collect();
    let jobs_total = d.jobs_total;
    let jobs_failed = d.jobs_failed;
    let backups: Vec<(String, String, String, u64)> = d
        .backups
        .iter()
        .map(|b| {
            (
                b.get("filename")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_owned(),
                b.get("created_at")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_owned(),
                b.get("id").and_then(Value::as_str).unwrap_or("").to_owned(),
                b.get("size_bytes").and_then(Value::as_u64).unwrap_or(0),
            )
        })
        .collect();
    let backups_forbidden = d.backups_forbidden;
    let health = d.health.clone();
    let caps = d.capabilities.clone();

    // ---------- 顶部待办摘要行 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 84.0;
        kit::klabel(&p, c, INNER_X0, y, "待办摘要");
        let mut x = INNER_X0 + 54.0;
        let (fg, bg) = if pending_total > 0 {
            (WARN, with_alpha(WARN, 22))
        } else {
            (OK, with_alpha(OK, 22))
        };
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            &format!("待审 {pending_total}"),
            fg,
            bg,
            Some(with_alpha(fg, 110)),
            11.0,
        ) + 8.0;
        let (fg, bg) = if jobs_failed > 0 {
            (DANGER, with_alpha(DANGER, 22))
        } else {
            (OK, with_alpha(OK, 22))
        };
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            &format!("失败任务 {jobs_failed}"),
            fg,
            bg,
            Some(with_alpha(fg, 110)),
            11.0,
        ) + 8.0;
        let backup_label = if backups_forbidden {
            "备份：无权限（仅 admin）".to_owned()
        } else if let Some((file, at, _, _)) = backups.last() {
            format!(
                "上次备份 {} · {}",
                remote::short_time(at),
                remote::clip_chars(file, 26)
            )
        } else {
            "暂无备份记录".to_owned()
        };
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            &backup_label,
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            11.0,
        ) + 8.0;
        let role = caps
            .as_ref()
            .and_then(|v| v.get("instance_role"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let ver = health
            .as_ref()
            .and_then(|v| v.get("version"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let _ = kit::pill_at(
            &p,
            c,
            x,
            y,
            &format!("{role} · 服务端 v{ver}"),
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            11.0,
        );
        text(
            &p,
            c.pt(INNER_X0 + inner_w, y),
            Align2::RIGHT_CENTER,
            "本地档案 · 已连接服务端（真实数据）",
            c.px(12.0),
            DIM,
        );
    });

    // ---------- 三统计卡 ----------
    let card_y = 102.0;
    let card_h = 106.0;
    // 卡 1：待审
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        kit::panel_dense(&p, c.rect(x, card_y, card_w, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "待审");
        if kit::btn(
            ui,
            c,
            x + card_w - 16.0 - 74.0,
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
        let big = format!("{pending_total}");
        let sub = "条 · 待审对象（服务端分页累计）";
        let mut parts: Vec<String> = Vec::new();
        for (k, n) in &pending_by_type {
            if *n > 0 {
                parts.push(format!("{k} {n}"));
            }
        }
        let foot = if parts.is_empty() {
            "暂无待审对象 · 自审禁止".to_owned()
        } else {
            format!("{} · 自审禁止", parts.join(" · "))
        };
        let r = kit::text_bold(
            &p,
            c.pt(x + 16.0, card_y + 54.0),
            Align2::LEFT_CENTER,
            &big,
            c.px(30.0),
            INK,
        );
        let bw = (r.right() - c.origin.x) / c.scale - (x + 16.0);
        text(
            &p,
            c.pt(x + 16.0 + bw + 8.0, card_y + 60.0),
            Align2::LEFT_CENTER,
            sub,
            c.px(12.0),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 16.0, card_y + 86.0),
            Align2::LEFT_CENTER,
            remote::clip_chars(&foot, 54),
            c.px(11.0),
            DIM,
        );
    });
    // 卡 2：失败任务
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0 + card_w + GAP;
        kit::panel_dense(&p, c.rect(x, card_y, card_w, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "失败任务");
        if kit::btn(
            ui,
            c,
            x + card_w - 16.0 - 86.0,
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
        let big = format!("{jobs_failed}");
        let sub = "条 · status = failed";
        let foot = format!("任务共 {jobs_total} 条 · 重试仅 failed / 取消仅 queued、running");
        let r = kit::text_bold(
            &p,
            c.pt(x + 16.0, card_y + 54.0),
            Align2::LEFT_CENTER,
            &big,
            c.px(30.0),
            INK,
        );
        let bw = (r.right() - c.origin.x) / c.scale - (x + 16.0);
        text(
            &p,
            c.pt(x + 16.0 + bw + 8.0, card_y + 60.0),
            Align2::LEFT_CENTER,
            sub,
            c.px(12.0),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 16.0, card_y + 86.0),
            Align2::LEFT_CENTER,
            remote::clip_chars(&foot, 54),
            c.px(11.0),
            DIM,
        );
    });
    // 卡 3：上次备份
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0 + (card_w + GAP) * 2.0;
        kit::panel_dense(&p, c.rect(x, card_y, card_w, card_h), 15.0);
        kit::klabel(&p, c, x + 16.0, card_y + 22.0, "上次备份");
        let (pill_label, pill_fg, big, sub, foot) = if backups_forbidden {
            (
                "无权限",
                WARN,
                "—".to_owned(),
                "非 admin：403 FORBIDDEN".to_owned(),
                "备份列表仅管理员可读（GET /backups）".to_owned(),
            )
        } else if let Some((file, at, id, size)) = backups.last() {
            (
                "最新一条",
                OK,
                remote::short_time(at),
                remote::clip_chars(file, 26),
                format!(
                    "{:.1} MiB · {}（共 {} 条）",
                    *size as f64 / 1_048_576.0,
                    remote::clip_chars(id, 28),
                    backups.len()
                ),
            )
        } else {
            (
                "暂无",
                MUTED,
                "—".to_owned(),
                "暂无本地备份记录".to_owned(),
                "GET /backups 返回 0 条".to_owned(),
            )
        };
        let pw = kit::pill_w(pill_label, 11.0);
        widgets::pill(
            &p,
            c.rect(x + card_w - 16.0 - pw, card_y + 11.0, pw, 22.0),
            pill_label,
            pill_fg,
            with_alpha(pill_fg, 22),
            Some(with_alpha(pill_fg, 110)),
            c.px(11.0),
        );
        let r = kit::text_bold(
            &p,
            c.pt(x + 16.0, card_y + 54.0),
            Align2::LEFT_CENTER,
            &big,
            c.px(24.0),
            INK,
        );
        let bw = (r.right() - c.origin.x) / c.scale - (x + 16.0);
        text(
            &p,
            c.pt(x + 16.0 + bw + 8.0, card_y + 60.0),
            Align2::LEFT_CENTER,
            &sub,
            c.px(11.5),
            MUTED,
        );
        text(
            &p,
            c.pt(x + 16.0, card_y + 86.0),
            Align2::LEFT_CENTER,
            remote::clip_chars(&foot, 56),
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
        kit::panel_dense(&p, c.rect(x, sum_y, left_w, sum_h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            sum_y + 24.0,
            left_w - 32.0,
            "待审摘要",
            &format!("GET /api/v1/reviews/pending?include_meta=true · 待审 {pending_total}"),
        );
        if pending_rows.is_empty() {
            let msg = "待审为空 · 当前没有待审对象。待审列表按标题摘要展示；决定 / 下架仅管理员，自审被拒（403 SELF_REVIEW_FORBIDDEN）。";
            let hh = kit::note_h(&p, c, msg, left_w - 32.0, 11.5).max(44.0);
            kit::note_line(
                &p,
                c,
                x + 16.0,
                sum_y + 52.0,
                left_w - 32.0,
                hh,
                msg,
                NoteKind::Ok,
                11.5,
            );
        } else {
            let row_h = 52.0;
            let shown = pending_rows.len().min(3);
            for (i, item) in pending_rows.iter().take(3).enumerate() {
                let ry = sum_y + 46.0 + i as f32 * row_h;
                let row = c.rect(x + 14.0, ry, left_w - 28.0, row_h - 6.0);
                if i == 0 {
                    p.rect_filled(row, q1_ui::theme::cr(8.0), with_alpha(SKY, 10));
                }
                if i + 1 < shown {
                    kit::hline(&p, c, x + 18.0, x + left_w - 18.0, ry + row_h - 4.0, LINE);
                }
                let (fg, bg) = if item.target_type == "question" {
                    (GOLD, with_alpha(GOLD, 22))
                } else {
                    (MUTED, with_alpha(PANEL2, 200))
                };
                let pw = kit::pill_w(&item.target_type, 10.5);
                widgets::pill(
                    &p,
                    c.rect(x + 24.0, ry + 14.0, pw, 21.0),
                    &item.target_type,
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
                    remote::clip_chars(&item.target_id, 22),
                    c.px(13.0),
                    INK,
                );
                let id_w = (r.right() - c.origin.x) / c.scale - tx;
                text(
                    &p,
                    c.pt(tx + id_w + 8.0, ry + 15.0),
                    Align2::LEFT_CENTER,
                    format!("· v{}", item.version),
                    c.px(12.0),
                    DIM,
                );
                let title = if item.title.is_empty() {
                    item.summary.clone()
                } else {
                    item.title.clone()
                };
                let line2 = format!(
                    "{} · {}",
                    remote::short_time(&item.updated_at),
                    remote::clip_chars(&title, 28)
                );
                text(
                    &p,
                    c.pt(tx, ry + 34.0),
                    Align2::LEFT_CENTER,
                    &line2,
                    c.px(11.5),
                    MUTED,
                );
                if kit::btn(
                    ui,
                    c,
                    x + left_w - 16.0 - 62.0,
                    ry + 12.0,
                    62.0,
                    24.0,
                    "去决定",
                    ButtonKind::Ghost,
                    reduce,
                    true,
                ) {
                    st.review_type_filter = None;
                    st.review_selected = i;
                    st.goto(Page::Review);
                }
            }
        }
        let why = "数字为服务端待审总数（分页累计；列表接口无 total 字段）。决定 / 下架仅管理员（403 FORBIDDEN），自审被拒（403 SELF_REVIEW_FORBIDDEN）。";
        widgets::paragraph(
            &p,
            c.rect(x + 16.0, sum_y + sum_h - 62.0, left_w - 32.0, 52.0),
            why,
            c.px(11.0),
            DIM,
            c.px(17.0),
        );
    });

    // ---------- 左列 · 任务与备份 ----------
    let job_y = sum_y + sum_h + GAP;
    let job_h = bottom - job_y;
    kit::staggered(ui, c, elapsed, reduce, 5, |ui, c| {
        let p = ui.painter().clone();
        let x = INNER_X0;
        kit::panel_dense(&p, c.rect(x, job_y, left_w, job_h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            job_y + 24.0,
            left_w - 32.0,
            "任务与备份",
            "GET /api/v1/jobs · GET /api/v1/backups（仅 admin）",
        );
        let sub_w = (left_w - 28.0 - 12.0) * 0.5;
        let sub_y = job_y + 44.0;
        let sub_h = job_h - 44.0 - 14.0;
        // 任务队列
        let sx = x + 14.0;
        kit::sub_card(&p, c.rect(sx, sub_y, sub_w, sub_h), 10.0);
        kit::klabel(
            &p,
            c,
            sx + 12.0,
            sub_y + 20.0,
            &format!("任务队列 · 失败 {jobs_failed} / 共 {jobs_total}"),
        );
        let failed: Vec<&(String, String, String)> =
            jobs.iter().filter(|j| j.1 == "failed").take(3).collect();
        let mut ly = sub_y + 44.0;
        if failed.is_empty() {
            widgets::paragraph(
                &p,
                c.rect(sx + 12.0, ly, sub_w - 24.0, 44.0),
                "没有失败任务（GET /jobs 分页累计）。",
                c.px(11.5),
                DIM,
                c.px(18.0),
            );
        } else {
            for (jtype, status, err) in failed {
                let label = format!("{} · {}", remote::clip_chars(jtype, 20), status);
                widgets::dot_label(
                    &p,
                    c.pt(sx + 16.0, ly + 8.0),
                    DANGER,
                    "",
                    c.px(11.0),
                    DANGER,
                );
                widgets::text_mono(
                    &p,
                    c.pt(sx + 28.0, ly + 8.0),
                    Align2::LEFT_CENTER,
                    &label,
                    c.px(11.5),
                    INK,
                );
                let reason = if err.trim().is_empty() {
                    "（无错误信息）".to_owned()
                } else {
                    remote::clip_chars(err, 46)
                };
                widgets::paragraph(
                    &p,
                    c.rect(sx + 28.0, ly + 16.0, sub_w - 40.0, 34.0),
                    &reason,
                    c.px(10.5),
                    MUTED,
                    c.px(15.0),
                );
                ly += 52.0;
                if ly > sub_y + sub_h - 80.0 {
                    break;
                }
            }
        }
        widgets::paragraph(
            &p,
            c.rect(sx + 12.0, sub_y + sub_h - 70.0, sub_w - 24.0, 62.0),
            "重试仅 failed 可点（409 JOB_NOT_RETRYABLE）；取消仅 queued / running 可点（409 JOB_NOT_CANCELLABLE）。本页为只读总览。",
            c.px(10.5),
            DIM,
            c.px(16.0),
        );
        // 备份
        let bx = sx + sub_w + 12.0;
        kit::sub_card(&p, c.rect(bx, sub_y, sub_w, sub_h), 10.0);
        kit::klabel(&p, c, bx + 12.0, sub_y + 20.0, "备份 · GET /api/v1/backups");
        if backups_forbidden {
            widgets::paragraph(
                &p,
                c.rect(bx + 12.0, sub_y + 42.0, sub_w - 24.0, 80.0),
                "当前账号无备份权限：GET /backups 返回 403 FORBIDDEN。仅管理员可查看 / 创建 / 校验 / 恢复本地备份。",
                c.px(11.0),
                WARN,
                c.px(17.0),
            );
        } else if let Some((file, at, id, size)) = backups.last() {
            text(
                &p,
                c.pt(bx + 12.0, sub_y + 48.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(file, 30),
                c.px(12.5),
                INK,
            );
            let meta = format!(
                "{} · {:.1} MiB · {}",
                remote::short_time(at),
                *size as f64 / 1_048_576.0,
                remote::clip_chars(id, 30)
            );
            widgets::paragraph(
                &p,
                c.rect(bx + 12.0, sub_y + 60.0, sub_w - 24.0, 40.0),
                &meta,
                c.px(10.5),
                MUTED,
                c.px(16.0),
            );
            widgets::paragraph(
                &p,
                c.rect(bx + 12.0, sub_y + 104.0, sub_w - 24.0, 96.0),
                &format!(
                    "共 {} 条备份记录（按 ID 升序，最新在上）。校验 / 演练 / 恢复请用 CLI tools/backup_restore.py 或 POST /backups/verify、/restore（仅 admin）。",
                    backups.len()
                ),
                c.px(10.5),
                DIM,
                c.px(16.0),
            );
        } else {
            widgets::paragraph(
                &p,
                c.rect(bx + 12.0, sub_y + 42.0, sub_w - 24.0, 70.0),
                "暂无本地备份记录（GET /backups 返回 0 条）。管理员可用 POST /backups 创建。",
                c.px(11.0),
                DIM,
                c.px(17.0),
            );
        }
    });

    // ---------- 右列 · 能力清单 ----------
    let cap_x = INNER_X0 + left_w + GAP;
    let cap_w = inner_w - left_w - GAP;
    kit::staggered(ui, c, elapsed, reduce, 6, |ui, c| {
        let p = ui.painter().clone();
        let cap_y = 222.0;
        let cap_h = bottom - cap_y;
        kit::panel_dense(&p, c.rect(cap_x, cap_y, cap_w, cap_h), 15.0);
        kit::section(
            &p,
            c,
            cap_x + 16.0,
            cap_y + 24.0,
            cap_w - 32.0,
            "能力清单",
            "GET /api/v1/capabilities · GET /api/v1/health",
        );
        let role = caps
            .as_ref()
            .and_then(|v| v.get("instance_role"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let upstream = caps
            .as_ref()
            .and_then(|v| v.get("upstream_publish"))
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let ver = health
            .as_ref()
            .and_then(|v| v.get("version"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let hstatus = health
            .as_ref()
            .and_then(|v| v.get("status"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let features: Vec<String> = caps
            .as_ref()
            .and_then(|v| v.get("features"))
            .and_then(Value::as_array)
            .map(|a| {
                a.iter()
                    .filter_map(|x| x.as_str().map(str::to_owned))
                    .collect()
            })
            .unwrap_or_default();
        let mut cx = cap_x + 16.0;
        for label in [
            format!("instance_role {role}"),
            format!("upstream_publish {upstream}"),
            format!("health {hstatus} · v{ver}"),
        ] {
            cx += kit::pill_at(
                &p,
                c,
                cx,
                cap_y + 48.0,
                &label,
                MUTED,
                with_alpha(PANEL2, 200),
                Some(LINE),
                10.5,
            ) + 6.0;
        }
        let row_h = 27.0;
        let mut ly = cap_y + 72.0;
        let fcolor = if features.is_empty() { WARN } else { OK };
        widgets::dot_label(
            &p,
            c.pt(cap_x + 20.0, ly + 10.0),
            fcolor,
            "",
            c.px(11.0),
            fcolor,
        );
        text(
            &p,
            c.pt(cap_x + 32.0, ly + 10.0),
            Align2::LEFT_CENTER,
            if features.is_empty() {
                "features 为空：服务端尚未声明可协商能力（不提前声称）"
            } else {
                "features（服务端声明）"
            },
            c.px(11.5),
            INK2,
        );
        ly += row_h;
        for f in features.iter().take(6) {
            widgets::dot_label(&p, c.pt(cap_x + 20.0, ly + 10.0), OK, "", c.px(11.0), OK);
            text(
                &p,
                c.pt(cap_x + 32.0, ly + 10.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(f, 48),
                c.px(11.5),
                INK2,
            );
            ly += row_h;
        }
        let shown_features = features.len().min(6);
        let base_y = cap_y + 82.0 + shown_features as f32 * row_h;
        kit::klabel(&p, c, cap_x + 16.0, base_y, "已落地接口清单（静态说明）");
        let mut cy = base_y + 14.0;
        for (i, (cap, page)) in demo::CAPABILITIES.iter().enumerate() {
            if cy + row_h > bottom - 34.0 {
                break;
            }
            widgets::dot_label(&p, c.pt(cap_x + 20.0, cy + 10.0), OK, "", c.px(11.0), OK);
            text(
                &p,
                c.pt(cap_x + 32.0, cy + 10.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(cap, 46),
                c.px(11.0),
                INK2,
            );
            text(
                &p,
                c.pt(cap_x + cap_w - 16.0, cy + 10.0),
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
                    cy + row_h - 3.0,
                    with_alpha(LINE, 150),
                );
            }
            cy += row_h;
        }
        let _ = (SKY, GOLD);
    });
}
