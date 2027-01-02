//! D-02 知识星图工作台：左侧节点列表（可搜索 / 选中）+ 中间星图（星图 / 知识树）+ 右侧详情 384。
//!
//! 星图复用 `q1_ui::starmap::draw`（节点 7s 呼吸、选中星环、滚轮缩放、拖拽平移、24px 命中）；
//! 批量框选态：shift 点击或空白处拖拽框选，显示「已选 N 个」，批量按钮置灰「概念扩展」。

use egui::{Align2, Color32, Rect, Sense, Stroke, Ui, pos2};
use q1_ui::starmap::{self, EdgeKind, NodeKind};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote;
use crate::ui::state::{DesktopState, INNER_X0, StarView};

/// 三栏间隔。
const COL_GAP: f32 = 12.0;
/// 左栏（节点列表）固定宽。
const LIST_W_BASE: f32 = 232.0;
/// 右栏（星点详情）固定宽。
const DETAIL_W_BASE: f32 = 384.0;
/// 三栏主体起始 y。
const BODY_Y_BASE: f32 = 146.0;

/// 绘制 D-02。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    // 已连接且选中了真实节点：左栏 / 详情显示真实数据（离线或无真实节点时保持演示）。
    let real_mode = st.real_node().is_some();
    // 响应式三栏：左栏 232 + 右栏 384 固定，中间星图吸收剩余宽度（1440 宽时 544）；主体到底部 `c.bottom()`。
    let list_x = INNER_X0;
    let list_w = LIST_W_BASE;
    let detail_w = DETAIL_W_BASE;
    let map_x = list_x + list_w + COL_GAP;
    let map_w = (c.inner_w() - list_w - COL_GAP * 2.0 - detail_w).max(300.0);
    let detail_x = map_x + map_w + COL_GAP;
    let body_y = BODY_Y_BASE;
    let body_h = (c.bottom() - body_y).max(360.0);

    // ---------- 工具行 1：视图切换 + 搜索定位 + 导出 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 70.0;
        let h = 32.0;
        // 视图 seg
        let tabs: [(&str, Option<StarView>); 5] = [
            ("星图", Some(StarView::Map)),
            ("知识树", Some(StarView::Tree)),
            ("课标", None),
            ("题型", None),
            ("思考方式", None),
        ];
        let widths: Vec<f32> = tabs
            .iter()
            .map(|(t, _)| kit::est_w(t, 12.0) + 24.0)
            .collect();
        let total: f32 = widths.iter().sum::<f32>() + 6.0;
        widgets::card(
            &p,
            c.rect(INNER_X0, y, total, h),
            16.0,
            with_alpha(PANEL2, 210),
            Some(with_alpha(LINE, 200)),
        );
        let mut tx = INNER_X0 + 3.0;
        for (i, (label, target)) in tabs.iter().enumerate() {
            let r = c.rect(tx, y + 3.0, widths[i], h - 6.0);
            let id = ui.scope_id().with(("d02-view", i));
            let resp = ui.interact(r, id, Sense::click());
            match target {
                Some(view) => {
                    let active = st.star_view == *view;
                    if active {
                        p.rect_filled(r, q1_ui::theme::cr(13.0), with_alpha(GOLD, 26));
                        text(
                            &p,
                            r.center(),
                            Align2::CENTER_CENTER,
                            *label,
                            c.px(12.0),
                            GOLD,
                        );
                    } else {
                        let col = if resp.hovered() { INK } else { MUTED };
                        text(
                            &p,
                            r.center(),
                            Align2::CENTER_CENTER,
                            *label,
                            c.px(12.0),
                            col,
                        );
                    }
                    if resp.clicked() && !active {
                        st.star_view = *view;
                        st.toast.show(if *view == StarView::Tree {
                            "已切到知识树视图"
                        } else {
                            "已切到星图视图"
                        });
                    }
                }
                None => {
                    text(
                        &p,
                        r.center(),
                        Align2::CENTER_CENTER,
                        *label,
                        c.px(12.0),
                        with_alpha(DIM, 120),
                    );
                    if resp.clicked() {
                        st.toast.show(format!("「{label}」视图暂未开放"));
                    }
                }
            }
            tx += widths[i];
        }
        // 搜索定位星点
        let sx = INNER_X0 + total + 12.0;
        let resp = kit::text_field(
            ui,
            c,
            sx,
            y + 1.0,
            170.0,
            30.0,
            &mut st.star_query,
            "搜索定位星点（回车）",
            12.0,
            true,
        );
        if resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
            let q = st.star_query.clone();
            st.locate_star(&q);
        }
        if kit::btn(
            ui,
            c,
            sx + 178.0,
            y + 1.0,
            58.0,
            30.0,
            "导出",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast.show("已导出星图");
        }
        let _ = (h, 0);
    });

    // ---------- 工具行 2：学科 + 已选 + 批量动作（置灰） ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let y = 120.0;
        kit::klabel(&p, c, INNER_X0, y, "学科");
        let mut x = INNER_X0 + 34.0;
        x += kit::pill_at(
            &p,
            c,
            x,
            y,
            "物理",
            GOLD,
            with_alpha(GOLD, 22),
            Some(with_alpha(GOLD, 110)),
            11.0,
        ) + 6.0;
        let math_w = kit::pill_w("数学", 11.0);
        let math_rect = c.rect(x, y - 11.0, math_w, 22.0);
        let math_resp = ui.interact(math_rect, ui.scope_id().with("d02-math"), Sense::click());
        widgets::pill(
            &p,
            math_rect,
            "数学",
            if math_resp.hovered() { INK } else { MUTED },
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(11.0),
        );
        if math_resp.clicked() {
            st.toast.show("数学学科 · 当前本地库仅含物理");
        }
        x += math_w + 14.0;
        if st.batch_mode() {
            text(
                &p,
                c.pt(x, y),
                Align2::LEFT_CENTER,
                format!("批量框选 · 已选 {} 个星点", st.batch.len()),
                c.px(12.0),
                VIOLET,
            );
        } else {
            let name = st
                .star_map
                .nodes
                .get(st.selected_star)
                .map(|n| n.label.as_str())
                .unwrap_or("—");
            text(
                &p,
                c.pt(x, y),
                Align2::LEFT_CENTER,
                format!("已选 1 个星点 · {name}"),
                c.px(12.0),
                MUTED,
            );
        }
        let bx = x + 190.0;
        let _ = kit::btn(
            ui,
            c,
            bx,
            y - 12.0,
            172.0,
            24.0,
            "批量加入选题单",
            ButtonKind::Ghost,
            reduce,
            false,
        );
        let _ = kit::btn(
            ui,
            c,
            bx + 180.0,
            y - 12.0,
            134.0,
            24.0,
            "批量组卷",
            ButtonKind::Ghost,
            reduce,
            false,
        );
        text(
            &p,
            c.pt(c.inner_x1(), y),
            Align2::RIGHT_CENTER,
            "课标 / 题型 / 思考方式三视图：暂未开放",
            c.px(11.0),
            DIM,
        );
    });

    // ---------- 左栏：节点列表 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(list_x, body_y, list_w, body_h), 15.0);
        kit::section(
            &p,
            c,
            list_x + 14.0,
            body_y + 24.0,
            list_w - 28.0,
            "节点列表",
            &format!("{}", st.star_map.nodes.len()),
        );
        let _ = kit::text_field(
            ui,
            c,
            list_x + 12.0,
            body_y + 40.0,
            list_w - 24.0,
            28.0,
            &mut st.star_query,
            "搜索节点",
            11.5,
            true,
        );
        let query = st.star_query.trim().to_string();
        let mut ly = body_y + 78.0;
        let row_h = 33.0;
        let mut shown = 0usize;
        let shift = ui.input(|i| i.modifiers.shift);
        let node_count = st.star_map.nodes.len();
        for idx in 0..node_count {
            let node_label = st.star_map.nodes[idx].label.clone();
            let node_kind = st.star_map.nodes[idx].kind;
            if !query.is_empty() && !node_label.contains(&query) {
                continue;
            }
            if ly + row_h > body_y + body_h - 6.0 {
                break;
            }
            shown += 1;
            let r = c.rect(list_x + 8.0, ly, list_w - 16.0, row_h - 2.0);
            let id = ui.scope_id().with(("d02-node", idx));
            let resp = ui.interact(r, id, Sense::click());
            let selected = st.selected_star == idx;
            let batched = st.batch.contains(&idx);
            if batched {
                p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(VIOLET, 26));
                kit::outline(&p, r, 8.0, with_alpha(VIOLET, 150));
            } else if selected {
                p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(GOLD, 22));
            } else if resp.hovered() {
                p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(SKY, 16));
            }
            let dc = match node_kind {
                NodeKind::Normal => GOLD,
                NodeKind::Learning => SKY,
                NodeKind::Cross => VIOLET,
                NodeKind::Skip | NodeKind::Pending => DIM,
                NodeKind::Mist => with_alpha(DIM, 140),
            };
            widgets::dot_label(
                &p,
                c.pt(list_x + 22.0, ly + row_h * 0.5 - 1.0),
                dc,
                "",
                c.px(11.0),
                dc,
            );
            let fg = if batched {
                VIOLET
            } else if selected {
                GOLD
            } else if resp.hovered() {
                INK
            } else {
                MUTED
            };
            text(
                &p,
                c.pt(list_x + 34.0, ly + row_h * 0.5 - 1.0),
                Align2::LEFT_CENTER,
                &node_label,
                c.px(12.0),
                fg,
            );
            let pct_text = if real_mode {
                "—".to_owned()
            } else {
                format!("{}%", (demo::star_mastery(idx) * 100.0).round() as u32)
            };
            widgets::text_mono(
                &p,
                c.pt(list_x + list_w - 16.0, ly + row_h * 0.5 - 1.0),
                Align2::RIGHT_CENTER,
                &pct_text,
                c.px(10.0),
                if selected { with_alpha(GOLD, 210) } else { DIM },
            );
            if resp.clicked() {
                if shift {
                    st.toggle_batch(idx);
                    if st.batch_mode() {
                        st.toast
                            .show(format!("批量框选态 · 已选 {} 个星点", st.batch.len()));
                    }
                } else {
                    st.clear_batch();
                    st.select_star(idx);
                }
            }
            ly += row_h;
        }
        if shown == 0 {
            text(
                &p,
                c.pt(list_x + list_w * 0.5, body_y + 120.0),
                Align2::CENTER_CENTER,
                "没有匹配的节点",
                c.px(12.0),
                DIM,
            );
        }
        let _ = NoteKind::Info;
    });

    // 知识树行：真实连接时列出真实节点（level 0），离线为演示树。
    let tree_rows: Vec<(u8, String, usize)> = if real_mode {
        st.star_map
            .nodes
            .iter()
            .enumerate()
            .map(|(i, n)| (0u8, remote::clip_chars(&n.label, 24), i))
            .collect()
    } else {
        demo::STAR_TREE
            .iter()
            .map(|(level, label, idx)| (*level, (*label).to_owned(), *idx))
            .collect()
    };

    // ---------- 中间：星图 / 知识树 ----------
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(map_x, body_y, map_w, body_h), 15.0);
        let map_rect = c.rect(map_x + 8.0, body_y + 42.0, map_w - 16.0, body_h - 54.0);
        if st.star_view == StarView::Map {
            kit::section(
                &p,
                c,
                map_x + 14.0,
                body_y + 24.0,
                map_w - 28.0,
                "星图视图",
                "滚轮缩放 · 拖拽平移 · 24px 命中 · 7s 呼吸",
            );
            let resp = ui.interact(
                map_rect,
                ui.scope_id().with("d02-map"),
                Sense::click_and_drag(),
            );
            // 滚轮缩放
            if resp.hovered() {
                let scroll = ui.input(|i| i.smooth_scroll_delta.y);
                if scroll.abs() > 0.1 {
                    st.zoom_by(1.0 + scroll * 0.0015);
                }
            }
            // 拖拽：起点在节点上 → 平移；空白处 → 框选
            if resp.drag_started()
                && let Some(pos) = ui.input(|i| i.pointer.interact_pos())
            {
                let positions = starmap::node_positions(map_rect, &st.star_map, &st.map_view);
                let on_node = starmap::hit_test(&positions, pos, c.px(24.0)).is_some();
                st.drag_box = if on_node { None } else { Some((pos, pos)) };
            }
            if resp.dragged() {
                if let Some((a, _)) = st.drag_box {
                    if let Some(cur) = ui.input(|i| i.pointer.interact_pos()) {
                        st.drag_box = Some((a, cur));
                    }
                } else {
                    let d = resp.drag_delta();
                    st.pan_by(d.x / c.scale, d.y / c.scale);
                }
            }
            if resp.drag_stopped()
                && let Some((a, b)) = st.drag_box.take()
            {
                let r = Rect::from_two_pos(a, b);
                if r.width() > c.px(6.0) && r.height() > c.px(6.0) {
                    let positions = starmap::node_positions(map_rect, &st.star_map, &st.map_view);
                    let n = st.batch_select_in_rect(&positions, r);
                    if n > 0 {
                        st.toast.show(format!("框选 {n} 个星点 · 批量操作暂未开放"));
                    } else {
                        st.clear_batch();
                    }
                }
            }
            // 点击命中（shift 点击 = 批量选择）
            if resp.clicked()
                && let Some(pos) = resp.interact_pointer_pos()
            {
                let positions = starmap::node_positions(map_rect, &st.star_map, &st.map_view);
                match starmap::hit_test(&positions, pos, c.px(24.0)) {
                    Some(idx) => {
                        if ui.input(|i| i.modifiers.shift) {
                            st.toggle_batch(idx);
                            st.toast
                                .show(format!("批量框选态 · 已选 {} 个星点", st.batch.len()));
                        } else {
                            st.clear_batch();
                            st.select_star(idx);
                        }
                    }
                    None => st.clear_batch(),
                }
            }
            // 画星图（q1-ui 共用组件）
            let positions = starmap::draw(
                &p,
                map_rect,
                &st.star_map,
                &st.map_view,
                st.time,
                st.reduce_motion,
                false,
            );
            // 批量选中环
            for &idx in &st.batch {
                if let Some(&pos) = positions.get(idx) {
                    p.circle_stroke(pos, c.px(12.0), Stroke::new(c.px(1.6), VIOLET));
                    p.circle_filled(pos, c.px(3.0), VIOLET);
                }
            }
            // 框选矩形（虚线 + 淡蓝底）
            if let Some((a, b)) = st.drag_box {
                let r = Rect::from_two_pos(a, b);
                p.rect_filled(r, 2.0, with_alpha(SKY, 22));
                kit::dashed_rect(&p, r, with_alpha(SKY, 200), c.px(1.0), c.px(5.0), c.px(4.0));
            }
            // 左上角状态徽标
            let badge = if st.batch_mode() {
                format!("批量框选态 · 已选 {} 个", st.batch.len())
            } else {
                let name = st
                    .star_map
                    .nodes
                    .get(st.selected_star)
                    .map(|n| n.label.as_str())
                    .unwrap_or("—");
                format!("选中 · {name}")
            };
            let bw = kit::pill_w(&badge, 10.5);
            let badge_rect = c.rect(map_x + 16.0, body_y + 48.0, bw, 22.0);
            widgets::pill(
                &p,
                badge_rect,
                &badge,
                if st.batch_mode() { VIOLET } else { GOLD },
                with_alpha(if st.batch_mode() { VIOLET } else { GOLD }, 24),
                Some(with_alpha(if st.batch_mode() { VIOLET } else { GOLD }, 120)),
                c.px(10.5),
            );
            // 图例（左下角）
            let legend = c.rect(map_x + 16.0, body_y + body_h - 62.0, 392.0, 46.0);
            widgets::card(
                &p,
                legend,
                10.0,
                Color32::from_rgba_unmultiplied(9, 17, 42, 205),
                Some(LINE),
            );
            let items: [(&str, Color32, f32, f32); 5] = [
                ("前置 / 后继", SKY, 0.0, 0.0),
                ("跨章同源 / 方法关联", VIOLET, 168.0, 0.0),
                ("教学路径 · 跳过", WARN, 0.0, 20.0),
                ("薄弱 · 迷雾区", DIM, 150.0, 20.0),
                ("走过的余晖", GOLD, 250.0, 20.0),
            ];
            for (label, col, dx, dy) in items {
                let cx = map_x + 26.0 + dx;
                let cy = body_y + body_h - 62.0 + 14.0 + dy;
                widgets::dot_label(&p, c.pt(cx, cy), col, label, c.px(10.0), MUTED);
            }
            // 右下角：缩放倍率 + 复位
            let zoom_label = format!("{:.1}×", st.map_view.zoom);
            widgets::text_mono(
                &p,
                c.pt(map_x + map_w - 66.0, body_y + 60.0),
                Align2::RIGHT_CENTER,
                &zoom_label,
                c.px(10.5),
                DIM,
            );
            if kit::btn(
                ui,
                c,
                map_x + map_w - 60.0,
                body_y + 48.0,
                48.0,
                22.0,
                "复位",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.map_view.reset();
                st.toast.show("星图视图已复位");
            }
        } else {
            // 知识树：缩进列表（真实连接时列出真实节点，离线为演示树）
            kit::section(
                &p,
                c,
                map_x + 14.0,
                body_y + 24.0,
                map_w - 28.0,
                "知识树视图",
                "缩进列表 · 点击选中星点",
            );
            let mut ty = body_y + 62.0;
            let row_h = 40.0;
            for (level, label, idx) in tree_rows {
                if ty + row_h > body_y + body_h - 12.0 {
                    break;
                }
                let r = c.rect(map_x + 14.0, ty, map_w - 28.0, row_h - 4.0);
                let id = ui.scope_id().with(("d02-tree", idx));
                let resp = ui.interact(r, id, Sense::click());
                let selected = st.selected_star == idx;
                if selected {
                    p.rect_filled(r, q1_ui::theme::cr(9.0), with_alpha(GOLD, 22));
                } else if resp.hovered() {
                    p.rect_filled(r, q1_ui::theme::cr(9.0), with_alpha(SKY, 16));
                }
                let ix = map_x + 30.0 + level as f32 * 26.0;
                // 层级连接短线
                if level > 0 {
                    p.line_segment(
                        [
                            c.pt(ix - 14.0, ty + row_h * 0.5 - 2.0),
                            c.pt(ix - 4.0, ty + row_h * 0.5 - 2.0),
                        ],
                        Stroke::new(c.px(1.0), with_alpha(LINE, 200)),
                    );
                }
                let dc = st
                    .star_map
                    .nodes
                    .get(idx)
                    .map(|n| match n.kind {
                        NodeKind::Normal => GOLD,
                        NodeKind::Learning => SKY,
                        NodeKind::Cross => VIOLET,
                        NodeKind::Skip | NodeKind::Pending => DIM,
                        NodeKind::Mist => with_alpha(DIM, 150),
                    })
                    .unwrap_or(DIM);
                widgets::dot_label(&p, c.pt(ix, ty + row_h * 0.5 - 2.0), dc, "", c.px(11.0), dc);
                let fg = if selected {
                    GOLD
                } else if level == 0 {
                    INK
                } else {
                    MUTED
                };
                if level == 0 {
                    kit::text_bold(
                        &p,
                        c.pt(ix + 12.0, ty + row_h * 0.5 - 2.0),
                        Align2::LEFT_CENTER,
                        &label,
                        c.px(13.5),
                        fg,
                    );
                } else {
                    text(
                        &p,
                        c.pt(ix + 12.0, ty + row_h * 0.5 - 2.0),
                        Align2::LEFT_CENTER,
                        &label,
                        c.px(12.5),
                        fg,
                    );
                }
                let pct_text = if real_mode {
                    "—".to_owned()
                } else {
                    format!("{}%", (demo::star_mastery(idx) * 100.0).round() as u32)
                };
                widgets::text_mono(
                    &p,
                    c.pt(map_x + map_w - 28.0, ty + row_h * 0.5 - 2.0),
                    Align2::RIGHT_CENTER,
                    &pct_text,
                    c.px(10.5),
                    DIM,
                );
                if resp.clicked() {
                    st.clear_batch();
                    st.select_star(idx);
                }
                ty += row_h;
            }
        }
    });

    // ---------- 右栏：星点详情 384（真实节点优先；离线 / 无真实节点回退演示常量） ----------
    let detail = detail_view(st);
    kit::staggered(ui, c, elapsed, reduce, 4, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(detail_x, body_y, detail_w, body_h), 15.0);
        let ix = detail_x + 16.0;
        let iw = detail_w - 32.0;
        // 头部
        kit::text_bold(
            &p,
            c.pt(ix, body_y + 28.0),
            Align2::LEFT_CENTER,
            &detail.label,
            c.px(18.0),
            INK,
        );
        let kw = kit::pill_w(detail.kind_label, 11.0);
        let (kfg, kbg) = match detail.kind {
            NodeKind::Learning => (GOLD, with_alpha(GOLD, 24)),
            NodeKind::Cross => (VIOLET, with_alpha(VIOLET, 24)),
            NodeKind::Skip | NodeKind::Pending | NodeKind::Mist => (MUTED, with_alpha(PANEL2, 200)),
            NodeKind::Normal => (OK, with_alpha(OK, 22)),
        };
        widgets::pill(
            &p,
            c.rect(detail_x + detail_w - 16.0 - kw, body_y + 17.0, kw, 22.0),
            detail.kind_label,
            kfg,
            kbg,
            Some(with_alpha(kfg, 110)),
            c.px(11.0),
        );
        // 三个动作
        let ay = body_y + 46.0;
        if kit::btn(
            ui,
            c,
            ix,
            ay,
            108.0,
            26.0,
            "顺着连线走一遍",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.walk_next();
        }
        if kit::btn(
            ui,
            c,
            ix + 114.0,
            ay,
            78.0,
            26.0,
            "看题型卡",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast.show("题型卡 · 可在万卷库查看");
        }
        if kit::btn(
            ui,
            c,
            ix + 198.0,
            ay,
            70.0,
            26.0,
            "就这个问",
            ButtonKind::Soft,
            reduce,
            true,
        ) {
            st.goto(crate::ui::state::Page::Paimon);
        }
        // chips（真实：学科/学段 · 类型 · 版本/状态 · 教学路径；离线：演示标签）
        let cy = body_y + 88.0;
        let mut cx = ix;
        for chip in detail.chips.iter() {
            let cw = kit::pill_w(chip, 10.5);
            if cx + cw > ix + iw {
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
            ) + 5.0;
        }
        // 统计 4 小卡（真实节点：掌握度 / 题量服务端无统计，显示「—」并注明演示占位；回响 / 笔记为真实计数）
        let sy = body_y + 106.0;
        let cw = (iw - 24.0) / 4.0;
        for (i, (k, v, note)) in detail.stats.iter().enumerate() {
            let sx = ix + i as f32 * (cw + 8.0);
            kit::sub_card(&p, c.rect(sx, sy, cw, 66.0), 10.0);
            text(
                &p,
                c.pt(sx + 9.0, sy + 16.0),
                Align2::LEFT_CENTER,
                *k,
                c.px(10.5),
                DIM,
            );
            widgets::text_mono(
                &p,
                c.pt(sx + 9.0, sy + 36.0),
                Align2::LEFT_CENTER,
                v,
                c.px(16.0),
                INK,
            );
            if i == 0 {
                if let Some(frac) = detail.mastery_bar {
                    kit::bar(&p, c, sx + 9.0, sy + 52.0, cw - 18.0, 5.0, frac, SKY);
                } else if !note.is_empty() {
                    text(
                        &p,
                        c.pt(sx + 9.0, sy + 53.0),
                        Align2::LEFT_CENTER,
                        *note,
                        c.px(8.5),
                        DIM,
                    );
                }
            } else if !note.is_empty() {
                text(
                    &p,
                    c.pt(sx + 9.0, sy + 53.0),
                    Align2::LEFT_CENTER,
                    *note,
                    c.px(8.5),
                    DIM,
                );
            }
        }
        // 知识总结（真实节点：该节点 description 的概念 / 公式 / 适用条件 / 常见误区；离线：演示）
        let ky = body_y + 190.0;
        kit::klabel(&p, c, ix, ky, "知识总结 · 总库只读");
        let card = c.rect(ix, ky + 12.0, iw, 186.0);
        kit::sub_card(&p, card, 10.0);
        if detail.show_summary {
            let tx = ix + 12.0;
            let tw = iw - 24.0;
            let mut ty = ky + 24.0;
            for (tag, body, mono) in detail.summary.iter() {
                if *mono {
                    kit::text_bold(
                        &p,
                        c.pt(tx, ty + 8.0),
                        Align2::LEFT_CENTER,
                        *tag,
                        c.px(11.5),
                        INK,
                    );
                    let h = kit::para(&p, c, tx, ty + 18.0, tw, body, 11.0, SKY, 16.0);
                    ty += 18.0 + h + 4.0;
                } else {
                    let line = format!("{tag}　{body}");
                    let h = kit::para(&p, c, tx, ty, tw, &line, 12.0, INK2, 18.5);
                    ty += h + 5.0;
                }
            }
        } else if let Some(msg) = detail.placeholder {
            widgets::paragraph(
                &p,
                c.rect(ix + 12.0, ky + 28.0, iw - 24.0, 70.0),
                msg,
                c.px(11.5),
                MUTED,
                c.px(18.0),
            );
        }
        // 关联星点（真实：由服务端边生成的分组 chips；离线：演示常量）
        let ry = body_y + 404.0;
        kit::klabel(&p, c, ix, ry, "关联星点");
        if detail.related.is_empty() {
            text(
                &p,
                c.pt(ix, ry + 20.0),
                Align2::LEFT_CENTER,
                if detail.mastery_bar.is_none() {
                    "服务端暂无与该节点关联的边"
                } else {
                    "—"
                },
                c.px(11.0),
                DIM,
            );
        }
        for (i, (tag, chips, violet)) in detail.related.iter().take(3).enumerate() {
            let cy = ry + 20.0 + i as f32 * 26.0;
            text(&p, c.pt(ix, cy), Align2::LEFT_CENTER, tag, c.px(11.0), DIM);
            let mut chx = ix + 88.0;
            for chip in chips.iter() {
                let cw = kit::pill_w(chip, 10.5);
                if chx + cw > ix + iw {
                    break;
                }
                let (fg, bg, border) = if *violet {
                    (VIOLET, with_alpha(VIOLET, 20), with_alpha(VIOLET, 120))
                } else {
                    (INK2, with_alpha(SKY, 18), with_alpha(SKY, 80))
                };
                chx += kit::pill_at(&p, c, chx, cy, chip, fg, bg, Some(border), 10.5) + 5.0;
            }
        }
        // 出处与状态（真实：节点 ID / 审核状态 / 版本 / 真实笔记与回响计数）
        let oy = body_y + 498.0;
        kit::klabel(&p, c, ix, oy, "出处与状态");
        kit::kv(&p, c, ix, oy + 20.0, "出处签", &detail.source_line);
        kit::kv(&p, c, ix, oy + 42.0, "状态", &detail.status_line);
        kit::kv(&p, c, ix, oy + 64.0, "个人记录", &detail.personal_line);
        // 底部动作
        let by = body_y + body_h - 46.0;
        if kit::btn(
            ui,
            c,
            ix,
            by,
            100.0,
            32.0,
            "加入选题单",
            ButtonKind::Soft,
            reduce,
            true,
        ) {
            st.toast.show("已加入选题单");
        }
        if kit::btn(
            ui,
            c,
            ix + 108.0,
            by,
            76.0,
            32.0,
            "记一笔",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.goto(crate::ui::state::Page::Notes);
        }
        if kit::btn(
            ui,
            c,
            ix + 192.0,
            by,
            76.0,
            32.0,
            "问派蒙",
            ButtonKind::Soft,
            reduce,
            true,
        ) {
            st.goto(crate::ui::state::Page::Paimon);
        }
        let _ = (EdgeKind::Prereq, pos2(0.0, 0.0), with_alpha(OK, 20));
    });
}

/// 右侧详情面板的展示视图（真实节点或演示常量；全部为 owned 数据，便于绘制闭包借用）。
struct DetailView {
    label: String,
    kind: NodeKind,
    kind_label: &'static str,
    chips: Vec<String>,
    stats: Vec<(&'static str, String, &'static str)>,
    mastery_bar: Option<f32>,
    summary: Vec<(&'static str, String, bool)>,
    show_summary: bool,
    related: Vec<(String, Vec<String>, bool)>,
    source_line: String,
    status_line: String,
    personal_line: String,
    placeholder: Option<&'static str>,
}

/// 已连接且选中真实节点 → 读 `remote_nodes[selected]` 与 `remote.data`（真实边、笔记计数、回响条目）；
/// 否则回退演示常量（动量守恒）。
fn detail_view(st: &DesktopState) -> DetailView {
    let selected = st.selected_star;
    let node = st.star_map.nodes.get(selected);
    let label = node
        .map(|n| n.label.clone())
        .unwrap_or_else(|| "—".to_string());
    let kind = node.map(|n| n.kind).unwrap_or(NodeKind::Normal);
    let kind_label = demo::star_kind_label(kind);
    if let Some(rv) = st.real_node() {
        let chips = vec![
            format!(
                "{} · {}",
                remote::subject_zh(&rv.subject),
                remote::stage_zh(&rv.stage)
            ),
            remote::node_type_zh(&rv.node_type),
            format!("v{} · {}", rv.version, remote::status_zh(&rv.status)),
            remote::path_zh(&rv.teaching_path).to_owned(),
        ];
        let mut related: Vec<(String, Vec<String>, bool)> = Vec::new();
        if let Some(d) = st.remote.data.as_ref() {
            for (group, names) in remote::relation_groups(&rv.id, &d.edges, &st.remote_nodes) {
                let violet = group != "前置 / 后继";
                related.push((group, names, violet));
            }
        }
        let echo_count = st
            .remote
            .data
            .as_ref()
            .map(|d| {
                // 总数从 /echo/summary 的 total 取（echo_items 只是 limit=50 的一页）。
                d.echo_summary
                    .as_ref()
                    .and_then(|s| s.get("total"))
                    .and_then(|v| v.as_u64())
                    .unwrap_or(d.echo_items.len() as u64)
                    .min(u32::MAX as u64) as u32
            })
            .unwrap_or(0);
        let note_count = st
            .remote
            .data
            .as_ref()
            .map(|d| remote::note_count_of(&d.notes, &rv.id))
            .unwrap_or(0);
        let or_na = |s: &str, max: usize| -> String {
            if s.trim().is_empty() {
                "暂无（服务端未填写）".to_owned()
            } else {
                remote::clip_chars(s, max)
            }
        };
        let summary = vec![
            ("概念", or_na(&rv.concept, 54), false),
            ("公式", or_na(&rv.formula, 40), true),
            ("适用条件", or_na(&rv.applicable_conditions, 54), false),
            ("常见误区", or_na(&rv.common_mistakes, 54), false),
        ];
        let stats = vec![
            ("掌握度", "—".to_owned(), "暂无统计"),
            ("题量", "—".to_owned(), "暂无统计"),
            ("回响错题", echo_count.to_string(), ""),
            ("我的笔记", note_count.to_string(), ""),
        ];
        return DetailView {
            label: rv.name.clone(),
            kind,
            kind_label,
            chips,
            stats,
            mastery_bar: None,
            summary,
            show_summary: true,
            related,
            source_line: format!("总库节点 {} · 只读", rv.id),
            status_line: format!(
                "{} · 版本 v{}（只读，只能经把关台流转）",
                remote::status_zh(&rv.status),
                rv.version
            ),
            personal_line: format!("{note_count} 条笔记 · 回响 {echo_count} 条"),
            placeholder: None,
        };
    }
    // 离线演示（动量守恒演示态；仅选中 0 显示完整知识总结正文）。
    let full = selected == 0;
    let chips = vec![
        "选必一 · 第一章".to_owned(),
        "kn_1a2b".to_owned(),
        "考频 高".to_owned(),
        "难度 中".to_owned(),
    ];
    let stats = vec![
        (
            "掌握度",
            format!("{}%", (demo::star_mastery(selected) * 100.0).round() as u32),
            "",
        ),
        ("题量", demo::star_questions(selected).to_string(), ""),
        ("回响错题", demo::star_echo(selected).to_string(), ""),
        ("我的笔记", demo::star_notes(selected).to_string(), ""),
    ];
    let summary = vec![
        ("概念", demo::STAR_CONCEPT.to_owned(), false),
        ("公式", demo::STAR_FORMULA.to_owned(), true),
        ("适用条件", demo::STAR_CONDITIONS.to_owned(), false),
        ("常见误区", demo::STAR_MISTAKES.to_owned(), false),
    ];
    let related = demo::STAR_RELATED
        .iter()
        .map(|(group, names, violet)| {
            (
                (*group).to_owned(),
                names.iter().map(|s| (*s).to_owned()).collect(),
                *violet,
            )
        })
        .collect();
    DetailView {
        label,
        kind,
        kind_label,
        chips,
        stats,
        mastery_bar: Some(st.star_progress.value()),
        summary,
        show_summary: full,
        related,
        source_line: demo::STAR_SOURCE.to_owned(),
        status_line: if full {
            demo::STAR_STATUS.to_owned()
        } else {
            "通过 · 版本 v3（只读，只能经把关台流转）".to_owned()
        },
        personal_line: if full {
            demo::STAR_PERSONAL.to_owned()
        } else {
            format!("{} 条笔记 · 0 条 AI 草稿", demo::star_notes(selected))
        },
        placeholder: if full {
            None
        } else {
            Some(
                "该星点暂无知识总结正文。知识总结卡接入后，此处显示概念 / 公式 / 适用条件 / 常见误区。",
            )
        },
    }
}
