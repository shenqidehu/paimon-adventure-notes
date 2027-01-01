//! D-10 教学路径配置：左（册次规则 + 节点覆盖）· 右（本地预览 apply-preview + apply 结果）。
//!
//! - 真实：`GET /teaching-paths`、`POST /teaching-paths/{id}/apply-preview`（只读）、
//!   `POST /teaching-paths/{id}/apply`（单事务 · 写审计 · 幂等）；离线用 `demo_p12` 演示配置。
//! - 规则编辑（PATCH 写回）本轮未接：行内 chips 只展示当前生效值；配置的增删改在服务端接口已实现（见报告）。

use egui::{Align2, Color32, Ui};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo_p12;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_W: f32 = 576.0;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const RIGHT_W: f32 = 1420.0 - RIGHT_X;
const CARD_Y1: f32 = 112.0;
const CARD_H: f32 = 330.0;
const CARD_Y2: f32 = 454.0;

/// 绘制 D-10。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let items = st.teaching_view();
    let sel = if items.is_empty() {
        0
    } else {
        st.teaching.list.selected.min(items.len() - 1)
    };
    let cur = items.get(sel).cloned();
    let preview = if real {
        st.teaching.preview.clone()
    } else {
        Some(demo_p12::preview())
    };
    let applied = if real {
        st.teaching.applied.clone()
    } else {
        Some(demo_p12::applied())
    };

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_top(ui, c, st, &items, sel, real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_rules(ui, c, st, cur.as_ref(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_preview(ui, c, st, cur.as_ref(), preview.as_ref(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        draw_applied(ui, c, st, cur.as_ref(), applied.as_ref(), real);
    });
}

fn path_pill(p: &egui::Painter, c: &Canvas, x: f32, y: f32, path: &str, active: bool) -> f32 {
    let label = views::path_zh(path);
    let (fg, bg, bd) = if active {
        match path {
            "skip" => (WARN, with_alpha(WARN, 26), Some(with_alpha(WARN, 140))),
            "pending" => (
                Color32::from_rgb(190, 160, 255),
                with_alpha(Color32::from_rgb(190, 160, 255), 24),
                Some(with_alpha(Color32::from_rgb(190, 160, 255), 130)),
            ),
            _ => (SKY, with_alpha(SKY, 30), Some(with_alpha(SKY, 140))),
        }
    } else {
        (
            with_alpha(DIM, 190),
            with_alpha(PANEL2, 160),
            Some(with_alpha(LINE, 180)),
        )
    };
    kit::pill_at(p, c, x, y, label, fg, bg, bd, 10.0)
}

fn draw_top(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    items: &[views::TeachingPathView],
    sel: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    kit::klabel(&p, c, INNER_X0, y, "配置");
    let mut x = INNER_X0 + 38.0;
    for (i, it) in items.iter().enumerate().take(3) {
        let label = format!(
            "{} · {} · v{}",
            crate::ui::remote::subject_zh(&it.subject),
            crate::ui::remote::clip_chars(&it.name, 14),
            it.version
        );
        let w = kit::pill_w(&label, 10.5).max(90.0);
        if kit::chip_btn(ui, c, x, y - 12.0, w, 24.0, &label, i == sel, reduce) {
            st.select_teaching_path(i);
        }
        x += w + 6.0;
    }
    let right = if real {
        format!("真实 · 共 {} 份配置 · 刷新", items.len())
    } else {
        format!("演示数据 · 未连接 · {} 份配置", items.len())
    };
    text(
        &p,
        c.pt(1420.0 - 92.0, y),
        Align2::RIGHT_CENTER,
        right,
        c.px(11.0),
        if real { SKY } else { MUTED },
    );
    if kit::btn(
        ui,
        c,
        1420.0 - 84.0,
        y - 14.0,
        84.0,
        28.0,
        "刷新",
        ButtonKind::Ghost,
        reduce,
        !st.teaching.list.loading,
    ) {
        st.refresh_page(Page::TeachingPaths);
    }
    text(
        &p,
        c.pt(INNER_X0, 104.0),
        Align2::LEFT_CENTER,
        "顺序：先册次规则（后出现覆盖先出现）→ 节点覆盖（优先）",
        c.px(10.0),
        DIM,
    );
}

fn draw_rules(
    ui: &mut Ui,
    c: &Canvas,
    _st: &mut DesktopState,
    cur: Option<&views::TeachingPathView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let _ = ui;
    kit::panel_dense(&p, c.rect(INNER_X0, CARD_Y1, LEFT_W, CARD_H), 15.0);
    let x = INNER_X0 + 14.0;
    let w = LEFT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        CARD_Y1 + 24.0,
        w,
        "册次规则 · volume rules",
        &format!(
            "{} 条 · 后出现覆盖先出现",
            cur.map(|c| c.volume_rules.len()).unwrap_or(0)
        ),
    );
    let Some(cfg) = cur else {
        text(
            &p,
            c.pt(x, CARD_Y1 + 60.0),
            Align2::LEFT_CENTER,
            "没有教学路径配置：请在服务端 POST /teaching-paths 新建",
            c.px(11.5),
            MUTED,
        );
        return;
    };
    // 「选必一 · 一阶段样板」在效果图里是 R1：规则排序按原顺序 R1..Rn（演示数据为 必修三/必修三/选必二/选必一）。
    let mut y = CARD_Y1 + 54.0;
    for (i, r) in cfg.volume_rules.iter().take(4).enumerate() {
        let _ = kit::pill_at(
            &p,
            c,
            x,
            y + 12.0,
            &format!("R{}", i + 1),
            MUTED,
            with_alpha(PANEL2, 200),
            Some(with_alpha(LINE, 180)),
            9.5,
        );
        text(
            &p,
            c.pt(x + 34.0, y + 12.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&r.volume, 12),
            c.px(12.0),
            INK,
        );
        let mut px = x + 150.0;
        for path in ["normal", "skip", "pending"] {
            px += path_pill(&p, c, px, y + 12.0, path, r.path == path) + 5.0;
        }
        let mut note = r.note.clone();
        if i > 0
            && cfg.volume_rules[..i]
                .iter()
                .any(|prev| prev.volume == r.volume)
        {
            note = format!(
                "重复规则 · 与上一条同册次，后者生效：本条覆盖 R{}（{}）",
                prev_index(&cfg.volume_rules, i),
                r.path
            );
        }
        text(
            &p,
            c.pt(x + 34.0, y + 32.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&note, 48),
            c.px(10.0),
            if note.contains("覆盖") || note.contains("重复") {
                WARN
            } else {
                DIM
            },
        );
        y += 54.0;
    }
    text(
        &p,
        c.pt(x, y + 14.0),
        Align2::LEFT_CENTER,
        "同 subject + stage 范围内比对；规则编辑（PATCH）本轮未接，行内只展示当前生效值。",
        c.px(10.0),
        DIM,
    );

    // 节点覆盖卡
    let y2 = CARD_Y2;
    kit::panel_dense(&p, c.rect(INNER_X0, y2, LEFT_W, CARD_H), 15.0);
    kit::section(
        &p,
        c,
        x,
        y2 + 24.0,
        w,
        "节点覆盖 · node overrides",
        &format!("{} 条 · 优先于册次规则", cfg.node_overrides.len()),
    );
    let mut ny = y2 + 56.0;
    for (i, o) in cfg.node_overrides.iter().take(4).enumerate() {
        let _ = kit::pill_at(
            &p,
            c,
            x,
            ny + 12.0,
            &format!("N{}", i + 1),
            MUTED,
            with_alpha(PANEL2, 200),
            Some(with_alpha(LINE, 180)),
            9.5,
        );
        let name = if o.node_name.is_empty() {
            o.node_id.clone()
        } else {
            o.node_name.clone()
        };
        text(
            &p,
            c.pt(x + 34.0, ny + 12.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&name, 14),
            c.px(12.0),
            INK,
        );
        let mut px = x + 170.0;
        for path in ["normal", "skip", "pending"] {
            px += path_pill(&p, c, px, ny + 12.0, path, o.path == path) + 5.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            x + w - 30.0,
            ny + 12.0,
            "优先",
            SKY,
            with_alpha(SKY, 18),
            Some(with_alpha(SKY, 100)),
            9.5,
        );
        text(
            &p,
            c.pt(x + 34.0, ny + 32.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(
                &format!(
                    "{} · {}",
                    o.node_id,
                    if o.note.is_empty() { "—" } else { &o.note }
                ),
                52,
            ),
            c.px(10.0),
            DIM,
        );
        ny += 52.0;
    }
    if cfg.node_overrides.is_empty() {
        text(
            &p,
            c.pt(x + 34.0, ny + 12.0),
            Align2::LEFT_CENTER,
            "没有节点覆盖：全部按册次规则。",
            c.px(10.5),
            DIM,
        );
        ny += 26.0;
    }
    text(
        &p,
        c.pt(x, ny + 10.0),
        Align2::LEFT_CENTER,
        format!(
            "先算册次规则，再用节点覆盖改写单个节点。{}",
            if real {
                "GET /teaching-paths"
            } else {
                "演示配置"
            }
        ),
        c.px(10.0),
        DIM,
    );
}

fn prev_index(rules: &[views::VolumeRuleView], i: usize) -> usize {
    rules[..i]
        .iter()
        .rposition(|p| p.volume == rules[i].volume)
        .map(|n| n + 1)
        .unwrap_or(i)
}

fn draw_preview(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    _cur: Option<&views::TeachingPathView>,
    preview: Option<&views::PreviewView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(RIGHT_X, CARD_Y1, RIGHT_W, CARD_H), 15.0);
    let x = RIGHT_X + 14.0;
    let w = RIGHT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        CARD_Y1 + 24.0,
        w,
        "本地预览",
        "POST /teaching-paths/{id}/apply-preview · 只读",
    );
    let note = "本地计算，以应用结果为准。先在本地按同样口径推演，再点「应用（写库）」。";
    kit::note_line(
        &p,
        c,
        x,
        CARD_Y1 + 40.0,
        w,
        30.0,
        note,
        NoteKind::Info,
        10.5,
    );

    if real && st.teaching.preview_busy && preview.is_none() {
        text(
            &p,
            c.pt(x, CARD_Y1 + 90.0),
            Align2::LEFT_CENTER,
            "正在计算本地预览…",
            c.px(11.0),
            SKY,
        );
        return;
    }
    if let Some(e) = st.teaching.preview_error.clone().filter(|_| real) {
        kit::note_line(
            &p,
            c,
            x,
            CARD_Y1 + 80.0,
            w,
            44.0,
            &format!("本地预览失败：{e}"),
            NoteKind::Danger,
            10.5,
        );
        if kit::btn(
            ui,
            c,
            x,
            CARD_Y1 + 134.0,
            96.0,
            28.0,
            "重新预览",
            ButtonKind::Ghost,
            reduce,
            !st.teaching.preview_busy,
        ) {
            st.request_teaching_preview();
        }
        return;
    }
    let Some(pv) = preview else {
        text(
            &p,
            c.pt(x, CARD_Y1 + 90.0),
            Align2::LEFT_CENTER,
            if real {
                "尚未预览：点「重新本地预览」"
            } else {
                "没有可预览的配置"
            },
            c.px(11.0),
            MUTED,
        );
        return;
    };
    let mut px = x;
    px += kit::pill_at(
        &p,
        c,
        px,
        CARD_Y1 + 84.0,
        &format!("将变更 {} 个节点", pv.would_change),
        GOLD,
        with_alpha(GOLD, 22),
        Some(with_alpha(GOLD, 110)),
        10.0,
    ) + 6.0;
    let _ = kit::pill_at(
        &p,
        c,
        px,
        CARD_Y1 + 84.0,
        &format!("不变 {} 个", pv.unchanged),
        MUTED,
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 180)),
        10.0,
    );
    text(
        &p,
        c.pt(x + w, CARD_Y1 + 84.0),
        Align2::RIGHT_CENTER,
        format!(
            "预览 {} 个节点 · {}",
            pv.nodes.len(),
            if real {
                "服务端返回"
            } else {
                "自编示例"
            }
        ),
        c.px(10.0),
        DIM,
    );
    // 表头
    let ty = CARD_Y1 + 102.0;
    for (label, off) in [
        ("节点", 0.0),
        ("现路径", 150.0),
        ("预览结果", 250.0),
        ("依据", 372.0),
    ] {
        text(
            &p,
            c.pt(x + off, ty),
            Align2::LEFT_CENTER,
            label,
            c.px(9.5),
            DIM,
        );
    }
    kit::hline(&p, c, x, x + w, ty + 10.0, with_alpha(LINE, 160));
    let mut y = ty + 26.0;
    for n in pv.nodes.iter().take(7) {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&n.name, 11),
            c.px(11.0),
            INK,
        );
        let fg1 = path_fg(&n.from_path);
        p.circle_filled(c.pt(x + 152.0, y), c.px(2.5), fg1);
        text(
            &p,
            c.pt(x + 160.0, y),
            Align2::LEFT_CENTER,
            views::path_zh(&n.from_path),
            c.px(10.5),
            fg1,
        );
        let fg2 = path_fg(&n.to_path);
        p.circle_filled(c.pt(x + 252.0, y), c.px(2.5), fg2);
        text(
            &p,
            c.pt(x + 260.0, y),
            Align2::LEFT_CENTER,
            views::path_zh(&n.to_path),
            c.px(10.5),
            fg2,
        );
        let (bl, bc) = if n.changed {
            ("变更", GOLD)
        } else {
            ("不变", MUTED)
        };
        let _ = kit::pill_at(
            &p,
            c,
            x + 302.0,
            y,
            bl,
            bc,
            with_alpha(bc, 20),
            Some(with_alpha(bc, 100)),
            9.0,
        );
        text(
            &p,
            c.pt(x + 372.0, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&n.basis, 20),
            c.px(9.5),
            DIM,
        );
        y += 26.0;
    }
    text(
        &p,
        c.pt(x, CARD_Y1 + CARD_H - 20.0),
        Align2::LEFT_CENTER,
        "● normal 在学（实线） · ● skip 跳过（断线） · ○ pending 待补（半透明）　应用后以服务端返回的 nodes[] 重画差异。",
        c.px(9.5),
        DIM,
    );
}

fn path_fg(path: &str) -> Color32 {
    match path {
        "skip" => WARN,
        "pending" => Color32::from_rgb(170, 140, 240),
        _ => SKY,
    }
}

fn draw_applied(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::TeachingPathView>,
    applied: Option<&views::AppliedView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(RIGHT_X, CARD_Y2, RIGHT_W, CARD_H), 15.0);
    let x = RIGHT_X + 14.0;
    let w = RIGHT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        CARD_Y2 + 24.0,
        w,
        "apply 结果",
        "POST /teaching-paths/{id}/apply · 单事务 · 写审计",
    );
    let mut y = CARD_Y2 + 56.0;
    let mut has_result = false;
    if let Some(e) = st.teaching.apply_error.clone().filter(|_| real) {
        kit::note_line(
            &p,
            c,
            x,
            y - 12.0,
            w,
            40.0,
            &format!("应用失败：{e}"),
            NoteKind::Danger,
            10.5,
        );
        y += 38.0;
    }
    if let Some(a) = applied {
        has_result = true;
        let mut px = x;
        px += kit::pill_at(
            &p,
            c,
            px,
            y,
            &format!("applied {}", a.applied),
            OK,
            with_alpha(OK, 22),
            Some(with_alpha(OK, 110)),
            10.0,
        ) + 6.0;
        let _ = kit::pill_at(
            &p,
            c,
            px,
            y,
            &format!("unchanged {}", a.unchanged),
            MUTED,
            with_alpha(PANEL2, 180),
            Some(with_alpha(LINE, 180)),
            10.0,
        );
        if a.applied == 0 {
            text(
                &p,
                c.pt(x + w, y),
                Align2::RIGHT_CENTER,
                "幂等：无需变更 applied=0",
                c.px(10.0),
                OK,
            );
        }
        y += 26.0;
        for (name, from, to) in a.nodes.iter().take(3) {
            text(
                &p,
                c.pt(x, y),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(name, 12),
                c.px(11.0),
                INK2,
            );
            text(
                &p,
                c.pt(x + 150.0, y),
                Align2::LEFT_CENTER,
                format!("{} → {}", views::path_zh(from), views::path_zh(to)),
                c.px(10.5),
                INK2,
            );
            let _ = kit::pill_at(
                &p,
                c,
                x + w - 52.0,
                y,
                "applied",
                OK,
                with_alpha(OK, 20),
                Some(with_alpha(OK, 100)),
                9.5,
            );
            y += 24.0;
        }
    }
    if !has_result {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            if real {
                "尚未应用：点「应用（写库）」后显示服务端返回的 applied / unchanged 与节点差异。"
            } else {
                "演示：未连接服务端。连接后 apply 写节点并写审计。"
            },
            c.px(11.0),
            MUTED,
        );
    }
    let idem = "第二次点「应用」：无需变更（幂等）· applied=0 · 不报失败；只更新有变化的节点，审计 action=apply_teaching_path。";
    kit::note_line(
        &p,
        c,
        x,
        CARD_Y2 + CARD_H - 132.0,
        w,
        40.0,
        idem,
        NoteKind::Ok,
        10.0,
    );
    text(
        &p,
        c.pt(x, CARD_Y2 + CARD_H - 74.0),
        Align2::LEFT_CENTER,
        "实际应用后，再用服务端返回的 nodes[] 重画一遍，让差异可见。节点覆盖优先于册次规则。",
        c.px(9.5),
        DIM,
    );
    let by = CARD_Y2 + CARD_H - 52.0;
    if kit::btn(
        ui,
        c,
        x + w - 104.0 - 10.0 - 108.0,
        by,
        104.0,
        32.0,
        "重新本地预览",
        ButtonKind::Ghost,
        reduce,
        cur.is_some() && !st.teaching.preview_busy,
    ) {
        st.request_teaching_preview();
    }
    if kit::btn(
        ui,
        c,
        x + w - 108.0,
        by,
        108.0,
        32.0,
        "应用（写库）",
        ButtonKind::Primary,
        reduce,
        cur.is_some() && !st.teaching.apply_busy,
    ) {
        st.apply_teaching_path();
    }
}
