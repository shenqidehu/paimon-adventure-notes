//! D-11 知识库管理：节点列表 + 详情编辑 + 关系，删除确认弹窗（有子节点 409 / 无子节点级联）。
//!
//! - 真实：列表 / 关系来自 `RemoteData`（`GET /knowledge-nodes`、`GET /knowledge-edges`），
//!   `PATCH /knowledge-nodes/{id}`（不含 status）、`DELETE /knowledge-nodes/{id}`、
//!   `POST /knowledge-edges`、`DELETE /knowledge-edges/{id}`；离线用 `demo_p12`。
//! - 删除有子节点：服务端 409 `KNOWLEDGE_NODE_HAS_CHILDREN`，节点与子节点、关系边全部保留（弹窗写明并置灰确认）。

use egui::{Align2, Color32, Sense, Stroke, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LIST_X: f32 = INNER_X0;
const LIST_W: f32 = 420.0;
const RIGHT_X: f32 = LIST_X + LIST_W + 14.0;
const TOP_Y: f32 = 118.0;
const LIST_H: f32 = 468.0;
const REL_Y: f32 = 598.0;
const REL_H: f32 = 208.0;
const ROW_H: f32 = 45.0;

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 750）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 主内容底部（1440×900 时 806，状态行上沿再留 46）。
fn content_bottom(c: &Canvas) -> f32 {
    c.bottom() - 46.0
}

/// 关系面板高度：随画布高延伸（1440×900 时 208）。
fn rel_h(c: &Canvas) -> f32 {
    REL_H + (c.vh - crate::ui::state::LOGICAL_H).max(0.0)
}

/// 列表高度：随画布高延伸（1440×900 时 468）。
fn list_h(c: &Canvas) -> f32 {
    LIST_H + (c.vh - crate::ui::state::LOGICAL_H).max(0.0)
}

fn status_color(s: &str) -> Color32 {
    match s {
        "approved" | "approved_with_changes" => OK,
        "pending_review" => GOLD,
        "rejected" => DANGER,
        _ => MUTED,
    }
}

/// 绘制 D-11。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    st.sync_knowledge_edit();
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let all = st.knowledge_nodes_view();
    let edges = st.knowledge_edges_view();
    let sel = if all.is_empty() {
        0
    } else {
        st.knowledge.selected.min(all.len() - 1)
    };
    let cur = all.get(sel).cloned();
    let filtered: Vec<(usize, views::KnowledgeNodeView)> = all
        .iter()
        .enumerate()
        .filter(|(_, n)| {
            let subj = match st.knowledge.subject_filter {
                1 => n.subject == "physics",
                2 => n.subject == "math",
                _ => true,
            };
            let path = match st.knowledge.path_filter {
                1 => n.teaching_path == "normal",
                2 => n.teaching_path == "skip",
                3 => n.teaching_path == "pending",
                _ => true,
            };
            let root = !st.knowledge.only_root || n.parent_id.is_empty();
            subj && path && root
        })
        .map(|(i, v)| (i, v.clone()))
        .collect();

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_filter(ui, c, st, &all, edges.len(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_list(ui, c, st, &filtered, sel, all.len(), real);
        draw_ring_card(ui, c);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_detail(ui, c, st, cur.as_ref(), &all, real);
    });
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        draw_relations(ui, c, st, cur.as_ref(), &all, &edges, reduce);
    });
    if st.knowledge.confirm_delete && cur.is_some() {
        draw_delete_modal(ui, c, st, cur.as_ref(), &all, &edges);
    }
    if st.knowledge.new_open {
        draw_new_knowledge_modal(ui, c, st);
    }
    if st.knowledge.pick_parent && cur.is_some() && !st.knowledge.new_open {
        draw_parent_picker(ui, c, st, cur.as_ref(), &all);
    }
}

fn draw_filter(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    all: &[views::KnowledgeNodeView],
    edge_count: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    kit::klabel(&p, c, INNER_X0, y, "筛选");
    let mut x = INNER_X0 + 34.0;
    for (i, label) in ["学科 全部", "物理", "数学"].iter().enumerate() {
        let w = kit::pill_w(label, 10.0).max(48.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            label,
            st.knowledge.subject_filter == i,
            reduce,
        ) {
            st.knowledge.subject_filter = i;
        }
        x += w + 5.0;
    }
    x += 8.0;
    for (i, label) in ["教学路径 全部", "在学", "跳过", "待补"].iter().enumerate() {
        let w = kit::pill_w(label, 10.0).max(52.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            label,
            st.knowledge.path_filter == i,
            reduce,
        ) {
            st.knowledge.path_filter = i;
        }
        x += w + 5.0;
    }
    x += 8.0;
    let root_label = "仅根节点";
    let rw = kit::pill_w(root_label, 10.0).max(72.0);
    if kit::chip_btn(
        ui,
        c,
        x,
        y - 12.0,
        rw,
        24.0,
        &format!("□ {root_label}"),
        st.knowledge.only_root,
        reduce,
    ) {
        st.knowledge.only_root = !st.knowledge.only_root;
    }
    // 右上：统计 + 刷新
    let physics = all.iter().filter(|n| n.subject == "physics").count();
    text(
        &p,
        c.pt(c.inner_x1() - 84.0 - 8.0 - 104.0 - 10.0, y),
        Align2::RIGHT_CENTER,
        format!(
            "物理 · {physics} 节点 · {edge_count} 关系 · {}",
            if real { "真实" } else { "离线示例" }
        ),
        c.px(10.5),
        if real { SKY } else { MUTED },
    );
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 84.0 - 8.0 - 104.0,
        y - 14.0,
        104.0,
        28.0,
        "＋ 新建节点",
        ButtonKind::Primary,
        reduce,
        !st.knowledge.busy,
    ) {
        st.open_new_knowledge();
    }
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
        !st.knowledge.busy,
    ) {
        st.refresh_page(Page::KnowledgeAdmin);
    }
    text(
        &p,
        c.pt(INNER_X0, 104.0),
        Align2::LEFT_CENTER,
        "状态只能经把关台流转（编辑表单不画状态字段，PATCH 带 status → 422）；仅为显示层本地筛选（服务端 INVALID_FILTER 422 指非法枚举 / 仅根与父节点互斥）。",
        c.px(9.5),
        DIM,
    );
}

fn draw_list(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    filtered: &[(usize, views::KnowledgeNodeView)],
    sel: usize,
    total: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    kit::panel_dense(&p, c.rect(LIST_X, TOP_Y, LIST_W, list_h(c)), 15.0);
    let x = LIST_X + 12.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        LIST_W - 24.0,
        "节点列表",
        &format!("GET /knowledge-nodes · 共 {total} 条"),
    );
    let ty = TOP_Y + 46.0;
    for (label, off) in [
        ("节点（名称 · ID · 类型 · 版本）", 6.0),
        ("教学路径", 262.0),
        ("状态", 330.0),
    ] {
        text(
            &p,
            c.pt(LIST_X + off, ty),
            Align2::LEFT_CENTER,
            label,
            c.px(9.5),
            DIM,
        );
    }
    kit::hline(
        &p,
        c,
        LIST_X + 8.0,
        LIST_X + LIST_W - 8.0,
        ty + 8.0,
        with_alpha(LINE, 170),
    );
    let y0 = ty + 14.0;
    let max_rows = ((list_h(c) - 70.0) / ROW_H).floor() as usize;
    if filtered.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(x, y0 + 20.0, LIST_W - 24.0, 60.0),
            if real && st.knowledge_nodes_view().is_empty() {
                "服务端还没有知识节点（空列表）。可先经录入 / 导入写入。"
            } else {
                "没有符合筛选条件的节点。清除筛选或换一个学科 / 教学路径。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
        return;
    }
    for (row, (orig, n)) in filtered.iter().take(max_rows).enumerate() {
        let top = y0 + row as f32 * ROW_H;
        let r = c.rect(LIST_X + 6.0, top + 1.0, LIST_W - 12.0, ROW_H - 3.0);
        let resp = ui.interact(r, ui.scope_id().with(("kn-row", row)), Sense::click());
        let active = *orig == sel;
        if active {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(GOLD, 15));
            kit::outline(&p, r, 7.0, with_alpha(GOLD, 140));
        } else if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(SKY, 12));
        }
        text(
            &p,
            c.pt(LIST_X + 14.0, top + 14.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&n.name, 18),
            c.px(11.5),
            if active { INK } else { INK2 },
        );
        let sub = format!(
            "{} · {} · v{}",
            crate::ui::remote::clip_chars(&n.id, 16),
            crate::ui::remote::node_type_zh(&n.node_type),
            n.version
        );
        widgets::text_mono(
            &p,
            c.pt(LIST_X + 14.0, top + 32.0),
            Align2::LEFT_CENTER,
            sub,
            c.px(9.5),
            DIM,
        );
        let pc = match n.teaching_path.as_str() {
            "skip" => WARN,
            "pending" => Color32::from_rgb(170, 140, 240),
            _ => SKY,
        };
        p.circle_filled(c.pt(LIST_X + 266.0, top + 22.0), c.px(2.5), pc);
        text(
            &p,
            c.pt(LIST_X + 274.0, top + 22.0),
            Align2::LEFT_CENTER,
            views::path_zh(&n.teaching_path),
            c.px(10.5),
            pc,
        );
        let sc = status_color(&n.status);
        p.circle_filled(c.pt(LIST_X + 334.0, top + 22.0), c.px(2.5), sc);
        text(
            &p,
            c.pt(LIST_X + 342.0, top + 22.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(crate::ui::remote::status_zh(&n.status), 6),
            c.px(10.5),
            sc,
        );
        if resp.clicked() {
            st.select_knowledge(*orig);
        }
    }
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 42.0),
        Align2::LEFT_CENTER,
        format!(
            "第 1 页 · 显示 {}/{} 条 · 本地筛选",
            filtered.len().min(max_rows),
            total
        ),
        c.px(9.5),
        DIM,
    );
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 24.0),
        Align2::LEFT_CENTER,
        "KNOWLEDGE_NODE_NOT_FOUND 404 · 编辑表单不画状态字段；状态只能经把关台流转（PATCH 带 status → 422）。",
        c.px(9.0),
        DIM,
    );
    let _ = real;
}

fn draw_ring_card(_ui: &mut Ui, c: &Canvas) {
    let p = _ui.painter().clone();
    let y = TOP_Y + list_h(c) + 12.0;
    let h = content_bottom(c) - y;
    kit::panel_dense(&p, c.rect(LIST_X, y, LIST_W, h), 15.0);
    let x = LIST_X + 14.0;
    kit::section(
        &p,
        c,
        x,
        y + 22.0,
        LIST_W - 28.0,
        "环检测与级联口径",
        "服务端校验",
    );
    let mut px = x;
    let mut py = y + 48.0;
    for label in [
        "SELF_LOOP_EDGE 422",
        "SELF_PARENT 422",
        "PARENT_CYCLE 422",
        "KNOWLEDGE_EDGE_EXISTS 409",
        "KNOWLEDGE_NODE_HAS_CHILDREN 409",
    ] {
        let w = kit::pill_w(label, 9.0) + 4.0;
        if px + w > LIST_X + LIST_W - 10.0 {
            px = x;
            py += 23.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            px,
            py,
            label,
            SKY,
            with_alpha(SKY, 12),
            Some(with_alpha(SKY, 80)),
            9.0,
        );
        px += w + 4.0;
    }
    widgets::paragraph(
        &p,
        c.rect(x, py + 20.0, LIST_W - 28.0, h - (py - y) - 26.0),
        "关系 6 类：contains / prerequisite / successor / easily_confused / cross_chapter_same_origin / method_related。prerequisite 的 from 是 to 的前置；成环（含自指）整笔回滚。\n删除：有子节点 → 409，节点、子节点、关系边都保留；无子节点 → 删除成功，相关关系边由外键级联删除（确认弹窗先列出）。",
        c.px(10.0),
        INK2,
        c.px(16.5),
    );
}

fn draw_detail(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::KnowledgeNodeView>,
    all: &[views::KnowledgeNodeView],
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y0 = TOP_Y;
    let h = 436.0;
    kit::panel_dense(&p, c.rect(RIGHT_X, y0, right_w(c), h), 15.0);
    let Some(n) = cur else {
        text(
            &p,
            c.pt(RIGHT_X + 16.0, y0 + 40.0),
            Align2::LEFT_CENTER,
            "没有选中的知识节点。",
            c.px(12.0),
            MUTED,
        );
        return;
    };
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    // 标题行
    kit::text_bold(
        &p,
        c.pt(x, y0 + 26.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&n.name, 18),
        c.px(16.0),
        INK,
    );
    let mut px = x + kit::est_w(&n.name, 16.0).min(220.0) + 12.0;
    let sc = status_color(&n.status);
    px += kit::pill_at(
        &p,
        c,
        px,
        y0 + 26.0,
        crate::ui::remote::status_zh(&n.status),
        sc,
        with_alpha(sc, 20),
        Some(with_alpha(sc, 100)),
        9.5,
    ) + 6.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        y0 + 26.0,
        &format!("版本 v{}", n.version),
        MUTED,
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 180)),
        9.5,
    ) + 6.0;
    text(
        &p,
        c.pt(px, y0 + 26.0),
        Align2::LEFT_CENTER,
        "状态只读 · 只能经把关台流转",
        c.px(9.5),
        DIM,
    );
    // 右上按钮：删除节点… / 保存修改
    if kit::btn(
        ui,
        c,
        RIGHT_X + right_w(c) - 14.0 - 92.0 - 8.0 - 78.0,
        y0 + 12.0,
        92.0,
        28.0,
        "删除节点…",
        ButtonKind::Danger,
        reduce,
        !st.knowledge.busy,
    ) {
        st.request_delete_knowledge();
    }
    if kit::btn(
        ui,
        c,
        RIGHT_X + right_w(c) - 14.0 - 78.0,
        y0 + 12.0,
        78.0,
        28.0,
        "保存修改",
        ButtonKind::Primary,
        reduce,
        !st.knowledge.busy,
    ) {
        st.save_knowledge_node();
    }
    text(
        &p,
        c.pt(x, y0 + 50.0),
        Align2::LEFT_CENTER,
        format!(
            "编辑表单不画状态字段；PATCH 带 status → 422。状态只读徽标（当前 {}，{}）；修改后需经把关台 submit → decide。",
            crate::ui::remote::status_zh(&n.status),
            n.id
        ),
        c.px(9.5),
        DIM,
    );

    // 行 1：名称 / 节点类型
    let r1 = y0 + 74.0;
    text(
        &p,
        c.pt(x, r1),
        Align2::LEFT_CENTER,
        "名称 *",
        c.px(10.0),
        DIM,
    );
    let _ = kit::text_field(
        ui,
        c,
        x,
        r1 + 10.0,
        250.0,
        32.0,
        &mut st.knowledge.edit_name,
        "节点名称（必填）",
        12.0,
        true,
    );
    let tx = x + 270.0;
    text(
        &p,
        c.pt(tx, r1),
        Align2::LEFT_CENTER,
        "节点类型 *",
        c.px(10.0),
        DIM,
    );
    let types: [(&str, &str); 6] = [
        ("chapter", "章节"),
        ("knowledge_point", "知识点"),
        ("method", "方法"),
        ("experiment", "实验"),
        ("theme", "主题"),
        ("question_type_anchor", "题型挂载"),
    ];
    let mut cx = tx;
    for (i, (key, label)) in types.iter().enumerate() {
        let w = kit::pill_w(label, 9.5).max(46.0);
        if cx + w > x + w && i > 0 {
            cx = tx;
        }
        let active = st.knowledge.edit_type == *key;
        if kit::chip_btn(ui, c, cx, r1 + 10.0, w, 28.0, label, active, reduce) {
            st.knowledge.edit_type = (*key).to_owned();
        }
        cx += w + 5.0;
    }

    // 行 2：学科 / 学段 / 教学路径
    let r2 = y0 + 150.0;
    text(
        &p,
        c.pt(x, r2),
        Align2::LEFT_CENTER,
        "学科",
        c.px(10.0),
        DIM,
    );
    let mut cx = x + 34.0;
    for (key, label) in [("physics", "物理"), ("math", "数学")] {
        let cw = kit::pill_w(label, 9.5).max(46.0);
        if kit::chip_btn(
            ui,
            c,
            cx,
            r2 - 14.0,
            cw,
            28.0,
            label,
            st.knowledge.edit_subject == key,
            reduce,
        ) {
            st.knowledge.edit_subject = key.to_owned();
        }
        cx += cw + 5.0;
    }
    cx += 10.0;
    text(
        &p,
        c.pt(cx, r2),
        Align2::LEFT_CENTER,
        "学段",
        c.px(10.0),
        DIM,
    );
    cx += 32.0;
    for (key, label) in [("senior", "高中"), ("junior", "初中")] {
        let cw = kit::pill_w(label, 9.5).max(46.0);
        if kit::chip_btn(
            ui,
            c,
            cx,
            r2 - 14.0,
            cw,
            28.0,
            label,
            st.knowledge.edit_stage == key,
            reduce,
        ) {
            st.knowledge.edit_stage = key.to_owned();
        }
        cx += cw + 5.0;
    }
    cx += 10.0;
    text(
        &p,
        c.pt(cx, r2),
        Align2::LEFT_CENTER,
        "教学路径 normal / skip / pending",
        c.px(10.0),
        DIM,
    );
    cx += 196.0;
    for (key, label) in [("normal", "在学"), ("skip", "跳过"), ("pending", "待补")] {
        let col = if st.knowledge.edit_path == key {
            match key {
                "skip" => WARN,
                "pending" => Color32::from_rgb(170, 140, 240),
                _ => SKY,
            }
        } else {
            MUTED
        };
        let cw = kit::pill_w(label, 9.5).max(44.0);
        let r = c.rect(cx, r2 - 14.0, cw, 28.0);
        let resp = ui.interact(r, ui.scope_id().with(("kn-path", key)), Sense::click());
        p.rect(
            r,
            q1_ui::theme::cr(14.0),
            if st.knowledge.edit_path == key {
                with_alpha(col, 30)
            } else {
                with_alpha(PANEL2, 160)
            },
            Stroke::new(
                1.0,
                if st.knowledge.edit_path == key {
                    col
                } else {
                    with_alpha(LINE, 170)
                },
            ),
            egui::StrokeKind::Inside,
        );
        text(&p, r.center(), Align2::CENTER_CENTER, label, c.px(9.5), col);
        if resp.clicked() {
            st.knowledge.edit_path = key.to_owned();
        }
        cx += cw + 5.0;
    }

    // 行 3：父节点（只读） + 简介 / 备注
    let r3 = y0 + 202.0;
    let parent_name = if st.knowledge.edit_parent.is_empty() {
        "无（根节点）".to_owned()
    } else {
        all.iter()
            .find(|p| p.id == st.knowledge.edit_parent)
            .map(|p| p.name.clone())
            .unwrap_or_else(|| st.knowledge.edit_parent.clone())
    };
    text(
        &p,
        c.pt(x, r3),
        Align2::LEFT_CENTER,
        "父节点",
        c.px(10.0),
        DIM,
    );
    text(
        &p,
        c.pt(x + 58.0, r3),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&parent_name, 16),
        c.px(11.0),
        INK2,
    );
    if kit::btn(
        ui,
        c,
        x + 236.0,
        r3 - 13.0,
        54.0,
        24.0,
        "更换",
        ButtonKind::Ghost,
        reduce,
        !st.knowledge.busy,
    ) {
        st.knowledge.pick_parent = true;
    }
    text(
        &p,
        c.pt(x + 330.0, r3),
        Align2::LEFT_CENTER,
        "简介 / 备注（description.note）",
        c.px(10.0),
        DIM,
    );
    let _ = kit::text_field(
        ui,
        c,
        x,
        r3 + 12.0,
        w,
        32.0,
        &mut st.knowledge.edit_note,
        "一句话备注（真实模式：整对象回传 description，仅改 note）",
        11.5,
        true,
    );

    let _ = real;
    text(
        &p,
        c.pt(x, y0 + h - 22.0),
        Align2::LEFT_CENTER,
        "GET /knowledge-nodes/{id} 已有（本页只编辑节点字段；知识总结卡正文不在本页编辑）。编辑并保存后版本 +1。",
        c.px(9.5),
        DIM,
    );
}

fn draw_relations(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::KnowledgeNodeView>,
    all: &[views::KnowledgeNodeView],
    edges: &[views::EdgeView],
    reduce: bool,
) {
    let p = ui.painter().clone();
    kit::panel_dense(&p, c.rect(RIGHT_X, REL_Y, right_w(c), rel_h(c)), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    let Some(n) = cur else {
        return;
    };
    let name_of = |id: &str| {
        all.iter()
            .find(|k| k.id == id)
            .map(|k| k.name.clone())
            .unwrap_or_else(|| id.to_owned())
    };
    let related: Vec<&views::EdgeView> = edges
        .iter()
        .filter(|e| e.from == n.id || e.to == n.id)
        .collect();
    kit::section(
        &p,
        c,
        x,
        REL_Y + 22.0,
        w,
        &format!("关系列表 · {} 条", related.len()),
        "GET /knowledge-edges?from_node_id=&to_node_id=",
    );
    let mut y = REL_Y + 48.0;
    if related.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            "该节点还没有关系边：在下方选关系类型与目标节点后「添加关系」。",
            c.px(10.5),
            MUTED,
        );
        y += 26.0;
    }
    for (i, e) in related.iter().take(5).enumerate() {
        let rel = views::relation_zh(&e.relation_type);
        let rw = kit::pill_at(
            &p,
            c,
            x,
            y,
            rel,
            SKY,
            with_alpha(SKY, 12),
            Some(with_alpha(SKY, 80)),
            9.0,
        ) + 6.0;
        let txt = format!("{} → {}", name_of(&e.from), name_of(&e.to));
        text(
            &p,
            c.pt(x + rw + 4.0, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&txt, 30),
            c.px(10.5),
            INK2,
        );
        text(
            &p,
            c.pt(x + w - 50.0, y),
            Align2::RIGHT_CENTER,
            if e.relation_type == "prerequisite" {
                "from 是 to 的前置"
            } else {
                "语义"
            },
            c.px(9.0),
            DIM,
        );
        if kit::btn(
            ui,
            c,
            x + w - 40.0,
            y - 11.0,
            40.0,
            22.0,
            "删除",
            ButtonKind::Ghost,
            reduce,
            !st.knowledge.busy,
        ) {
            st.delete_knowledge_edge(&e.id);
        }
        let _ = i;
        y += 23.0;
    }
    // 添加关系行
    let ay = REL_Y + rel_h(c) - 52.0;
    let _ = kit::pill_at(
        &p,
        c,
        x,
        ay,
        &format!(
            "from：{}",
            crate::ui::remote::clip_chars(&name_of(&n.id), 12)
        ),
        GOLD,
        with_alpha(GOLD, 18),
        Some(with_alpha(GOLD, 90)),
        9.0,
    );
    let mut rx = x + 150.0;
    for (i, key) in views::RELATION_TYPES.iter().enumerate() {
        let label = views::relation_zh(key);
        let rw = kit::pill_w(label, 9.0).max(44.0);
        if kit::chip_btn(
            ui,
            c,
            rx,
            ay - 12.0,
            rw,
            24.0,
            label,
            st.knowledge.edge_relation == i,
            reduce,
        ) {
            st.knowledge.edge_relation = i;
        }
        rx += rw + 4.0;
    }
    // 目标节点：点一下循环下一个（跳过自己）
    let n_nodes = all.len();
    let to_idx = if n_nodes == 0 {
        0
    } else {
        st.knowledge.edge_to.min(n_nodes - 1)
    };
    let to_label = all
        .get(to_idx)
        .map(|t| format!("to：{}", crate::ui::remote::clip_chars(&t.name, 12)))
        .unwrap_or_else(|| "to：—".to_owned());
    let tw = 150.0;
    if kit::btn(
        ui,
        c,
        rx,
        ay - 13.0,
        tw,
        26.0,
        &to_label,
        ButtonKind::Ghost,
        reduce,
        n_nodes > 1,
    ) {
        // 循环到下一个不是自己的节点
        let mut next = (to_idx + 1) % n_nodes.max(1);
        for _ in 0..n_nodes {
            if all.get(next).is_some_and(|t| t.id != n.id) {
                break;
            }
            next = (next + 1) % n_nodes.max(1);
        }
        st.knowledge.edge_to = next;
    }
    if kit::btn(
        ui,
        c,
        x + w - 92.0,
        ay - 14.0,
        92.0,
        28.0,
        "添加关系",
        ButtonKind::Primary,
        reduce,
        !st.knowledge.busy && n_nodes > 1,
    ) {
        st.add_knowledge_edge();
    }
    text(
        &p,
        c.pt(x, REL_Y + rel_h(c) - 16.0),
        Align2::LEFT_CENTER,
        "校验：自指 / 成环 / 重复 / 6 类枚举（SELF_LOOP_EDGE 422 · PARENT_CYCLE 422 · KNOWLEDGE_EDGE_EXISTS 409）。prerequisite：from 是 to 的前置；successor 为反向。",
        c.px(9.0),
        DIM,
    );
    let _ = w;
}

fn draw_delete_modal(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::KnowledgeNodeView>,
    all: &[views::KnowledgeNodeView],
    edges: &[views::EdgeView],
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let scrim = ui.interact(
        c.bounds(),
        ui.scope_id().with("kn-del-scrim"),
        Sense::click(),
    );
    p.rect_filled(
        c.bounds(),
        0.0,
        Color32::from_rgba_unmultiplied(2, 6, 20, 178),
    );
    let Some(n) = cur else {
        return;
    };
    let children = st.knowledge_child_count(&n.id);
    let related: Vec<&views::EdgeView> = edges
        .iter()
        .filter(|e| e.from == n.id || e.to == n.id)
        .collect();
    let w = 560.0;
    let h = if children == 0 { 470.0 } else { 400.0 };
    let x = (c.vw - w) * 0.5;
    let y = (c.vh - h) * 0.5;
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        16.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(GOLD, 110)),
    );
    kit::text_bold(
        &p,
        c.pt(x + 24.0, y + 34.0),
        Align2::LEFT_CENTER,
        format!(
            "删除节点「{}」？",
            crate::ui::remote::clip_chars(&n.name, 16)
        ),
        c.px(16.5),
        INK,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + w - 24.0 - 62.0,
        y + 34.0,
        "不可恢复",
        DANGER,
        with_alpha(DANGER, 20),
        Some(with_alpha(DANGER, 110)),
        9.5,
    );
    text(
        &p,
        c.pt(x + 24.0, y + 62.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(
            &format!(
                "DELETE /api/v1/knowledge-nodes/{} · {} · {} · {} v{}",
                n.id,
                n.name,
                crate::ui::remote::node_type_zh(&n.node_type),
                crate::ui::remote::status_zh(&n.status),
                n.version
            ),
            62,
        ),
        c.px(10.0),
        MUTED,
    );
    kit::hline(
        &p,
        c,
        x + 24.0,
        x + w - 24.0,
        y + 78.0,
        with_alpha(LINE, 180),
    );
    let mut cy = y + 100.0;
    if children == 0 {
        let _ = kit::pill_at(
            &p,
            c,
            x + 24.0,
            cy,
            "可删除",
            OK,
            with_alpha(OK, 20),
            Some(with_alpha(OK, 110)),
            9.5,
        );
        widgets::paragraph(
            &p,
            c.rect(x + 24.0, cy + 14.0, w - 48.0, 36.0),
            "该节点没有子节点，服务端允许删除；删除时相关关系边由外键 ON DELETE CASCADE 自动删除（不可恢复）。",
            c.px(11.0),
            INK2,
            c.px(17.0),
        );
        cy += 62.0;
        // 将被级联删除的关系边
        let bh = 34.0 + related.len() as f32 * 24.0 + 8.0;
        kit::outline(
            &p,
            c.rect(x + 24.0, cy, w - 48.0, bh),
            10.0,
            with_alpha(SKY, 70),
        );
        text(
            &p,
            c.pt(x + 36.0, cy + 16.0),
            Align2::LEFT_CENTER,
            format!("将被级联删除的关系边 · {} 条", related.len()),
            c.px(10.5),
            SKY,
        );
        let name_of = |id: &str| {
            all.iter()
                .find(|k| k.id == id)
                .map(|k| k.name.clone())
                .unwrap_or_else(|| id.to_owned())
        };
        for (i, e) in related.iter().take(6).enumerate() {
            let ry = cy + 38.0 + i as f32 * 24.0;
            let rw = kit::pill_at(
                &p,
                c,
                x + 36.0,
                ry,
                views::relation_zh(&e.relation_type),
                SKY,
                with_alpha(SKY, 12),
                Some(with_alpha(SKY, 80)),
                9.0,
            ) + 6.0;
            text(
                &p,
                c.pt(x + 40.0 + rw, ry),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(
                    &format!("{} → {}", name_of(&e.from), name_of(&e.to)),
                    34,
                ),
                c.px(10.5),
                INK2,
            );
        }
    } else {
        let _ = kit::pill_at(
            &p,
            c,
            x + 24.0,
            cy,
            "不可删除",
            DANGER,
            with_alpha(DANGER, 20),
            Some(with_alpha(DANGER, 110)),
            9.5,
        );
        cy += 16.0;
        kit::note_line(
            &p,
            c,
            x + 24.0,
            cy,
            w - 48.0,
            66.0,
            &format!(
                "若节点有子节点：服务端返回 409 KNOWLEDGE_NODE_HAS_CHILDREN，节点与子节点、关系边全部保留、不删任何数据。当前该节点有 {children} 个子节点；需先迁移或删除子节点（确认按钮置灰）。"
            ),
            NoteKind::Warn,
            10.5,
        );
    }
    // 确认输入
    let input_y = y + h - 72.0;
    let _ = kit::text_field(
        ui,
        c,
        x + 24.0,
        input_y,
        w - 48.0 - 52.0,
        32.0,
        &mut st.knowledge.delete_input,
        &format!(
            "输入节点名称「{}」以确认",
            crate::ui::remote::clip_chars(&n.name, 14)
        ),
        11.5,
        children == 0,
    );
    text(
        &p,
        c.pt(x + w - 24.0, input_y + 16.0),
        Align2::RIGHT_CENTER,
        "必填",
        c.px(9.5),
        DIM,
    );
    // 按钮
    let by = y + h - 34.0;
    let ok_ready = children == 0 && st.knowledge.delete_input.trim() == n.name.as_str();
    let ok_label = if children == 0 {
        format!("确认删除（级联 {} 条关系）", related.len())
    } else {
        "确认删除（有子节点不可删）".to_owned()
    };
    let ok_w = kit::pill_w(&ok_label, 11.0) + 20.0;
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - ok_w,
        by - 28.0,
        ok_w,
        32.0,
        &ok_label,
        ButtonKind::Danger,
        reduce,
        ok_ready && !st.knowledge.busy,
    ) {
        st.confirm_delete_knowledge();
    }
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - ok_w - 8.0 - 64.0,
        by - 28.0,
        64.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.knowledge.confirm_delete = false;
        st.knowledge.delete_input.clear();
    }
    let _ = (scrim, WARN, VIOLET, NoteKind::Info);
}

fn draw_new_knowledge_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        680.0,
        600.0,
        "新建知识节点",
        "POST /knowledge-nodes · 新节点为草稿（v1），状态经把关台流转；编辑表单不含状态字段",
    );
    let p = ui.painter().clone();
    let ix = x + 22.0;
    let iw = 680.0 - 44.0;
    let mut yy = y + 74.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "名称 *",
        &mut st.knowledge.new_name,
        "节点名称（必填）",
    );
    yy += 40.0;
    let types1 = [
        ("chapter", "章节"),
        ("knowledge_point", "知识点"),
        ("method", "方法"),
    ];
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "节点类型",
        &types1,
        &st.knowledge.new_type,
        reduce,
    ) {
        st.knowledge.new_type = v;
    }
    yy += 36.0;
    let types2 = [
        ("experiment", "实验"),
        ("theme", "主题"),
        ("question_type_anchor", "题型挂载"),
    ];
    if let Some(v) =
        crate::ui::pages::modal_chips(ui, c, ix, yy, "", &types2, &st.knowledge.new_type, reduce)
    {
        st.knowledge.new_type = v;
    }
    yy += 36.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "学科",
        &[("physics", "物理"), ("math", "数学")],
        &st.knowledge.new_subject,
        reduce,
    ) {
        st.knowledge.new_subject = v;
    }
    yy += 38.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "学段",
        &[("senior", "高中"), ("junior", "初中")],
        &st.knowledge.new_stage,
        reduce,
    ) {
        st.knowledge.new_stage = v;
    }
    yy += 38.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "教学路径",
        &[("normal", "在学"), ("skip", "跳过"), ("pending", "待补")],
        &st.knowledge.new_path,
        reduce,
    ) {
        st.knowledge.new_path = v;
    }
    yy += 38.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "父节点",
        &mut st.knowledge.new_parent,
        "父节点 ID（留空 = 根节点）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "简介备注",
        &mut st.knowledge.new_note,
        "一句话备注（可空，写入 description.note）",
    );
    text(
        &p,
        c.pt(ix, y + 600.0 - 86.0),
        Align2::LEFT_CENTER,
        "父节点不能是自己或自己的子节点（服务端 422 SELF_PARENT / PARENT_CYCLE）。",
        c.px(9.0),
        DIM,
    );
    let by = y + 600.0 - 48.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        120.0,
        32.0,
        "创建节点",
        ButtonKind::Primary,
        reduce,
        !st.knowledge.busy,
    ) {
        st.create_knowledge_node();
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
        st.knowledge.new_open = false;
    }
}

fn draw_parent_picker(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::KnowledgeNodeView>,
    all: &[views::KnowledgeNodeView],
) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        460.0,
        470.0,
        "选择父节点",
        "选择「无」把节点设为根节点；保存时随 PATCH /knowledge-nodes/{id} 一并提交",
    );
    let ix = x + 22.0;
    let iw = 460.0 - 44.0;
    let self_id = cur.map(|n| n.id.as_str()).unwrap_or("");
    let mut yy = y + 74.0;
    if kit::btn(
        ui,
        c,
        ix,
        yy,
        iw,
        30.0,
        "无（根节点）",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.knowledge.edit_parent.clear();
        st.knowledge.pick_parent = false;
    }
    yy += 34.0;
    for n in all.iter().filter(|n| n.id != self_id).take(10) {
        let label = format!(
            "{} · {}",
            crate::ui::remote::clip_chars(&n.name, 16),
            crate::ui::remote::clip_chars(&n.id, 14)
        );
        if kit::btn(
            ui,
            c,
            ix,
            yy,
            iw,
            30.0,
            &label,
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.knowledge.edit_parent = n.id.clone();
            st.knowledge.pick_parent = false;
        }
        yy += 34.0;
    }
    if kit::btn(
        ui,
        c,
        x + 460.0 - 22.0 - 80.0,
        y + 470.0 - 44.0,
        80.0,
        30.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.knowledge.pick_parent = false;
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
        assert!((right_w(&base) - 750.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&base) - base.inner_x1()).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((right_w(&wide) - 910.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&wide) - wide.inner_x1()).abs() < 1e-3);
    }

    #[test]
    fn panels_extend_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((list_h(&base) - 468.0).abs() < 1e-3);
        assert!((rel_h(&base) - 208.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((list_h(&tall) - 648.0).abs() < 1e-3);
        assert!((rel_h(&tall) - 388.0).abs() < 1e-3);
    }
}
