//! D-10 教学路径配置：左（册次规则 + 节点覆盖）· 右（本地预览 apply-preview + apply 结果）。
//!
//! - 真实：`GET /teaching-paths`、`POST /teaching-paths/{id}/apply-preview`（只读）、
//!   `POST /teaching-paths/{id}/apply`（单事务 · 写审计 · 幂等）；离线用 `demo_p12` 演示配置。
//! - 规则编辑（PATCH 写回）本轮未接：行内 chips 只展示当前生效值；配置的增删改在服务端接口已实现（见报告）。

use egui::{Align2, Color32, Ui};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo_p12;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_W: f32 = 576.0;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const CARD_Y1: f32 = 112.0;
const CARD_H: f32 = 330.0;

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 594）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 卡片高度：随画布高延伸（1440×900 时 330）。
fn card_h(c: &Canvas) -> f32 {
    CARD_H + (c.vh - crate::ui::state::LOGICAL_H).max(0.0)
}

/// 第二排卡片起点：第一排下沿再留 12（1440×900 时 454）。
fn card_y2(c: &Canvas) -> f32 {
    CARD_Y1 + card_h(c) + 12.0
}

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
    if st.teaching.new_open {
        draw_new_teaching_modal(ui, c, st);
    } else if st.teaching.edit_open {
        draw_edit_teaching_modal(ui, c, st);
    } else if st.teaching.confirm_delete {
        draw_delete_teaching_modal(ui, c, st);
    }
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
        format!("离线示例 · 未连接 · {} 份配置", items.len())
    };
    text(
        &p,
        c.pt(c.inner_x1() - 92.0, y),
        Align2::RIGHT_CENTER,
        right,
        c.px(11.0),
        if real { SKY } else { MUTED },
    );
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 84.0,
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
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 550.0,
        y - 14.0,
        96.0,
        28.0,
        "＋ 新建配置",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.open_new_teaching();
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 446.0,
        y - 14.0,
        64.0,
        28.0,
        "编辑",
        ButtonKind::Ghost,
        reduce,
        !items.is_empty(),
    ) {
        st.start_teaching_edit();
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 374.0,
        y - 14.0,
        64.0,
        28.0,
        "删除",
        ButtonKind::Danger,
        reduce,
        !items.is_empty(),
    ) {
        st.teaching.confirm_delete = true;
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
    kit::panel_dense(&p, c.rect(INNER_X0, CARD_Y1, LEFT_W, card_h(c)), 15.0);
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
        "同 subject + stage 范围内比对；规则与节点覆盖可在「编辑」中逐行修改并保存（PATCH）。",
        c.px(10.0),
        DIM,
    );

    // 节点覆盖卡
    let y2 = card_y2(c);
    kit::panel_dense(&p, c.rect(INNER_X0, y2, LEFT_W, card_h(c)), 15.0);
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
                "离线示例配置"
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
    kit::panel_dense(&p, c.rect(RIGHT_X, CARD_Y1, right_w(c), card_h(c)), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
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
                "本地预览"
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
        c.pt(x, CARD_Y1 + card_h(c) - 20.0),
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
    kit::panel_dense(&p, c.rect(RIGHT_X, card_y2(c), right_w(c), card_h(c)), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    kit::section(
        &p,
        c,
        x,
        card_y2(c) + 24.0,
        w,
        "apply 结果",
        "POST /teaching-paths/{id}/apply · 单事务 · 写审计",
    );
    let mut y = card_y2(c) + 56.0;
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
                "离线示例：未连接服务端。连接后 apply 写节点并写审计。"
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
        card_y2(c) + card_h(c) - 132.0,
        w,
        40.0,
        idem,
        NoteKind::Ok,
        10.0,
    );
    text(
        &p,
        c.pt(x, card_y2(c) + card_h(c) - 74.0),
        Align2::LEFT_CENTER,
        "实际应用后，再用服务端返回的 nodes[] 重画一遍，让差异可见。节点覆盖优先于册次规则。",
        c.px(9.5),
        DIM,
    );
    let by = card_y2(c) + card_h(c) - 52.0;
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

fn draw_new_teaching_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        620.0,
        380.0,
        "新建教学路径配置",
        "POST /teaching-paths · 创建后为草稿（v1），可在「编辑」中逐行配置册次规则与节点覆盖",
    );
    let ix = x + 22.0;
    let iw = 620.0 - 44.0;
    let mut yy = y + 76.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "名称 *",
        &mut st.teaching.new_name,
        "如：物理 · 一阶段样板",
    );
    yy += 42.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "学科",
        &[("physics", "物理"), ("math", "数学")],
        &st.teaching.new_subject,
        reduce,
    ) {
        st.teaching.new_subject = v;
    }
    yy += 42.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "说明",
        &mut st.teaching.new_description,
        "用途说明（可空）",
    );
    let by = y + 380.0 - 48.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        120.0,
        32.0,
        "创建配置",
        ButtonKind::Primary,
        reduce,
        !st.teaching.list.busy,
    ) {
        st.create_teaching_path();
    }
    if kit::btn(
        ui,
        c,
        ix + 130.0,
        by,
        80.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.teaching.new_open = false;
    }
}

fn draw_edit_teaching_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        760.0,
        620.0,
        "编辑教学路径配置",
        "PATCH /teaching-paths/{id} · 规则逐行编辑：每行「册次|路径|备注」；覆盖：每行「节点 ID|路径|备注」",
    );
    let p = ui.painter().clone();
    let ix = x + 22.0;
    let iw = 760.0 - 44.0;
    let mut yy = y + 76.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "名称 *",
        &mut st.teaching.edit_name,
        "配置名称",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "说明",
        &mut st.teaching.edit_description,
        "用途说明（可空）",
    );
    yy += 42.0;
    kit::klabel(
        &p,
        c,
        ix,
        yy,
        "册次规则（每行：册次|normal、skip 或 pending|备注）",
    );
    yy += 14.0;
    let _ = kit::text_area(
        ui,
        c,
        ix,
        yy,
        iw,
        140.0,
        &mut st.teaching.edit_rules,
        "选必一|normal|一阶段样板",
        11.0,
        true,
        4000,
    );
    yy += 152.0;
    kit::klabel(
        &p,
        c,
        ix,
        yy,
        "节点覆盖（每行：节点 ID|normal、skip 或 pending|备注）",
    );
    yy += 14.0;
    let _ = kit::text_area(
        ui,
        c,
        ix,
        yy,
        iw,
        120.0,
        &mut st.teaching.edit_overrides,
        "kn_xxx|skip|实验不作要求",
        11.0,
        true,
        4000,
    );
    yy += 132.0;
    text(
        &p,
        c.pt(ix, yy + 6.0),
        Align2::LEFT_CENTER,
        "保存后版本号 +1；同册次后出现的规则覆盖先出现的，节点覆盖优先于册次规则。",
        c.px(9.0),
        DIM,
    );
    let by = y + 620.0 - 48.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        120.0,
        32.0,
        "保存修改",
        ButtonKind::Primary,
        reduce,
        !st.teaching.list.busy,
    ) {
        st.save_teaching_edit();
    }
    if kit::btn(
        ui,
        c,
        ix + 130.0,
        by,
        80.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.teaching.edit_open = false;
        st.teaching.edit_key.clear();
    }
}

fn draw_delete_teaching_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        520.0,
        250.0,
        "删除教学路径配置",
        "DELETE /teaching-paths/{id} · 仅删除配置本身，不改已应用到知识节点的教学路径",
    );
    let p = ui.painter().clone();
    let name = st.teaching_selected().map(|c| c.name).unwrap_or_default();
    widgets::paragraph(
        &p,
        c.rect(x + 22.0, y + 76.0, 476.0, 52.0),
        &format!(
            "确认删除「{}」？删除后不可恢复。",
            crate::ui::remote::clip_chars(&name, 24)
        ),
        c.px(11.5),
        INK2,
        c.px(17.0),
    );
    let by = y + 250.0 - 48.0;
    if kit::btn(
        ui,
        c,
        x + 520.0 - 22.0 - 112.0,
        by,
        112.0,
        32.0,
        "确认删除",
        ButtonKind::Danger,
        reduce,
        !st.teaching.list.busy,
    ) {
        st.delete_teaching_path();
    }
    if kit::btn(
        ui,
        c,
        x + 520.0 - 22.0 - 112.0 - 8.0 - 80.0,
        by,
        80.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.teaching.confirm_delete = false;
    }
}

#[cfg(test)]
mod layout_tests {
    use super::*;
    use egui::pos2;

    fn cv(vw: f32, vh: f32) -> Canvas {
        Canvas {
            origin: pos2(0.0, 0.0),
            scale: 1.0,
            vw,
            vh,
        }
    }

    #[test]
    fn right_panel_tracks_canvas_width() {
        let base = cv(1440.0, 900.0);
        assert!((right_w(&base) - 594.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&base) - base.inner_x1()).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((right_w(&wide) - 754.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&wide) - wide.inner_x1()).abs() < 1e-3);
    }

    #[test]
    fn cards_extend_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((card_h(&base) - 330.0).abs() < 1e-3);
        assert!((card_y2(&base) - 454.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((card_h(&tall) - 510.0).abs() < 1e-3);
        assert!((card_y2(&tall) - 634.0).abs() < 1e-3);
    }
}
