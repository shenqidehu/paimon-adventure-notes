//! M-01 星图首页 + M-02 星点详情抽屉。

use egui::{Align2, Color32, Painter, Sense, Stroke, StrokeKind, Ui};

use crate::canvas::Canvas;
use crate::demo;
use crate::pages::{self, tabbar};
use crate::remote;
use crate::state::{AppState, Screen};
use q1_ui::motion::{breathe, ease_out_cubic};
use q1_ui::starmap::{self, hit_test};
use q1_ui::theme::{
    self, BG2, DIM, GOLD, GOLD_DEEP, GOLD_SOFT, INK, INK2, LINE, LINE_STRONG, MUTED, OK, PANEL,
    PANEL_SOLID, PANEL2, SCRIM, SKY, SKY_SOFT, VIOLET,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 绘制 M-01（含 M-02 抽屉）。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);

    // 设置入口（齿轮）
    let gear_rect = c.rect(346.0, 34.0, 36.0, 30.0);
    let gear_resp = ui.interact(gear_rect, ui.scope_id().with("home-gear"), Sense::click());
    pages::icon_gear(
        &p,
        c.pt(364.0, 49.0),
        c.px(7.5),
        if gear_resp.hovered() { INK } else { MUTED },
    );
    if gear_resp.clicked() {
        st.goto(Screen::Settings);
    }

    // ---- 顶部问候 ----
    text(
        &p,
        c.pt(18.0, 52.0),
        Align2::LEFT_CENTER,
        "晚上好，阿星",
        c.px(20.0),
        INK,
    );
    let pill_rect = c.rect(318.0, 40.0, 58.0, 24.0);
    widgets::pill(
        &p,
        pill_rect,
        "今日 3/5",
        GOLD,
        with_alpha(GOLD, 24),
        Some(with_alpha(GOLD, 120)),
        c.px(10.5),
    );
    text(
        &p,
        c.pt(18.0, 76.0),
        Align2::LEFT_CENTER,
        "今天点了 3 颗星 · 还差 2 件",
        c.px(11.5),
        MUTED,
    );
    // 今日进度条 60%
    let meter = c.rect(18.0, 92.0, 354.0, 4.0);
    p.rect_filled(meter, theme::cr(2.0), with_alpha(SKY, 36));
    p.rect_filled(c.rect(18.0, 92.0, 354.0 * 0.6, 4.0), theme::cr(2.0), SKY);

    // ---- AppBar：学科 / 视图切换 / 搜索 ----
    draw_seg(
        ui,
        c,
        &p,
        18.0,
        108.0,
        104.0,
        &["物理", "数学"],
        0,
        st,
        "home-seg-subject",
        |st, i| {
            if i == 1 {
                st.toast.show("数学 · 示例数据未载入");
            }
        },
    );
    draw_seg(
        ui,
        c,
        &p,
        246.0,
        108.0,
        104.0,
        &["星图", "知识树"],
        0,
        st,
        "home-seg-view",
        |st, i| {
            if i == 1 {
                st.toast.show("知识树视图开发中 · 星图继续显示");
            }
        },
    );
    let search_rect = c.rect(352.0, 104.0, 32.0, 30.0);
    let search_resp = ui.interact(
        search_rect,
        ui.scope_id().with("home-search"),
        Sense::click(),
    );
    pages::icon_search(
        &p,
        c.pt(368.0, 119.0),
        c.px(8.0),
        if search_resp.hovered() { INK } else { MUTED },
    );
    if search_resp.clicked() {
        st.toast.show("输入星点名即可定位");
    }

    // ---- 图例 ----
    let legend1 = "● 前置 / 后继　● 跨章同源 / 方法关联　● 教学路径 · 跳过";
    let legend2 = "● 薄弱 · 迷雾区　● 走过的余晖";
    text(
        &p,
        c.pt(18.0, 142.0),
        Align2::LEFT_CENTER,
        legend1,
        c.px(8.6),
        DIM,
    );
    text(
        &p,
        c.pt(18.0, 156.0),
        Align2::LEFT_CENTER,
        legend2,
        c.px(8.6),
        DIM,
    );

    // ---- 星图区域 ----
    let map_rect = c.rect(0.0, 170.0, 390.0, 486.0);
    if st.empty_archive {
        draw_empty_archive(ui, c, &p, st);
    } else {
        // 星图组件按画布缩放等比绘制（节点半径 / 标签字号 / 平移偏移）；pan 仍以逻辑像素存储。
        st.map_view.scale = c.scale;
        let map_resp = ui.interact(
            map_rect,
            ui.scope_id().with("home-starmap"),
            Sense::click_and_drag(),
        );
        // 拖拽平移
        if map_resp.dragged() {
            let d = map_resp.drag_delta();
            st.map_view.pan += egui::vec2(d.x / c.scale, d.y / c.scale);
            st.map_view.pan.x = st.map_view.pan.x.clamp(-120.0, 120.0);
            st.map_view.pan.y = st.map_view.pan.y.clamp(-120.0, 120.0);
            log::info!(
                "q1-app: starmap drag delta=({:.1},{:.1}) pan=({:.1},{:.1})",
                d.x,
                d.y,
                st.map_view.pan.x,
                st.map_view.pan.y
            );
        }
        // 滚轮缩放（仅悬停时）
        if map_resp.hovered() {
            let scroll = ui.ctx().input(|i| i.smooth_scroll_delta.y);
            if scroll.abs() > 0.01 {
                let z = st.map_view.zoom_target + scroll * 0.0018;
                st.map_view.set_zoom_target(z);
                log::info!(
                    "q1-app: starmap scroll={:.2} zoom_target={:.2}",
                    scroll,
                    st.map_view.zoom_target
                );
            }
        }
        let positions = starmap::draw(
            &p,
            map_rect,
            &st.star_map,
            &st.map_view,
            st.time,
            st.reduce_motion,
            false,
        );
        if map_resp.clicked()
            && let Some(pos) = map_resp.interact_pointer_pos()
            && let Some(i) = hit_test(&positions, pos, c.px(24.0))
        {
            st.open_star(i);
        }
    }

    // ---- 今日任务浮卡 / 收起徽标 ----
    if st.task_card_collapsed {
        let badge = c.rect(268.0, 690.0, 108.0, 34.0);
        let resp = ui.interact(badge, ui.scope_id().with("today-badge"), Sense::click());
        widgets::card(
            &p,
            badge,
            17.0,
            with_alpha(PANEL, 235),
            Some(with_alpha(SKY, 100)),
        );
        widgets::star_icon(&p, c.pt(286.0, 707.0), c.px(6.0), GOLD);
        text(
            &p,
            c.pt(298.0, 707.0),
            Align2::LEFT_CENTER,
            "今日 3/5 · 展开",
            c.px(10.5),
            INK2,
        );
        if resp.clicked() {
            st.task_card_collapsed = false;
        }
    } else {
        draw_today_card(ui, c, &p, st);
    }

    // ---- 底部导航 ----
    tabbar(ui, c, &p, st);

    // ---- M-02 星点详情抽屉 ----
    let t = ease_out_cubic(st.drawer.value());
    if t > 0.001 {
        draw_drawer(ui, c, &p, st, t);
    }
}

/// 分段切换控件（自绘）。
#[allow(clippy::too_many_arguments)]
fn draw_seg(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    x: f32,
    y: f32,
    w: f32,
    labels: &[&str],
    active: usize,
    st: &mut AppState,
    id_salt: &str,
    mut on_change: impl FnMut(&mut AppState, usize),
) {
    let rect = c.rect(x, y, w, 28.0);
    p.rect(
        rect,
        theme::cr(14.0),
        with_alpha(PANEL2, 220),
        Stroke::new(1.0, LINE),
        StrokeKind::Inside,
    );
    let n = labels.len() as f32;
    let cell_w = w / n;
    for (i, label) in labels.iter().enumerate() {
        let cell = c.rect(x + i as f32 * cell_w + 2.0, y + 2.0, cell_w - 4.0, 24.0);
        let resp = ui.interact(cell, ui.scope_id().with((id_salt, i)), Sense::click());
        if i == active {
            p.rect(
                cell,
                theme::cr(12.0),
                with_alpha(SKY, 30),
                Stroke::new(1.0, with_alpha(SKY, 120)),
                StrokeKind::Inside,
            );
        }
        text(
            p,
            cell.center(),
            Align2::CENTER_CENTER,
            *label,
            c.px(11.0),
            if i == active {
                SKY
            } else if resp.hovered() {
                INK
            } else {
                MUTED
            },
        );
        if resp.clicked() && i != active {
            on_change(st, i);
        }
    }
}

/// 空档案态（M-01 未出图状态）。
fn draw_empty_archive(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let card = c.rect(30.0, 300.0, 330.0, 230.0);
    widgets::card(p, card, 22.0, with_alpha(PANEL, 230), Some(LINE));
    widgets::star_icon(p, c.pt(195.0, 356.0), c.px(18.0), with_alpha(SKY, 150));
    text(
        p,
        c.pt(195.0, 404.0),
        Align2::CENTER_CENTER,
        "还没有星点",
        c.px(16.0),
        INK,
    );
    text(
        p,
        c.pt(195.0, 430.0),
        Align2::CENTER_CENTER,
        "从拍一张题或导入内容开始，星图会一点点亮起来",
        c.px(11.0),
        MUTED,
    );
    let btn = widgets::button(
        ui,
        c.rect(125.0, 464.0, 140.0, 42.0),
        "拍一张",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if btn.clicked() {
        st.goto(Screen::Capture);
    }
}

/// 今日任务浮卡（低频呼吸 6–8s）。
fn draw_today_card(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let br = if st.reduce_motion {
        0.0
    } else {
        breathe(st.time, 7.0)
    };
    let card = c.rect(14.0, 672.0, 362.0, 90.0);
    // 呼吸微光（很轻）
    p.rect_filled(
        c.rect(18.0, 676.0, 354.0, 86.0),
        theme::cr(22.0),
        with_alpha(SKY, (br * 10.0) as u8),
    );
    widgets::card(
        p,
        card,
        18.0,
        with_alpha(PANEL, 245),
        Some(widgets::mix(LINE_STRONG, SKY, br * 0.5)),
    );
    text(
        p,
        c.pt(30.0, 692.0),
        Align2::LEFT_CENTER,
        "今日任务",
        c.px(12.5),
        INK,
    );
    // 收起按钮
    let collapse = c.rect(300.0, 682.0, 64.0, 22.0);
    let resp = ui.interact(
        collapse,
        ui.scope_id().with("today-collapse"),
        Sense::click(),
    );
    text(
        p,
        c.pt(360.0, 692.0),
        Align2::RIGHT_CENTER,
        "收起 ›",
        c.px(10.0),
        if resp.hovered() { INK } else { SKY },
    );
    if resp.clicked() {
        st.task_card_collapsed = true;
    }

    // 今日任务：回响待重做 → M-14；热身小练 → M-11（在线走真实 practice）；冒险沙漏 → M-09。
    // M-08 刷题模式保留（Q1_SCREEN=focus；另见「我的行囊」占位页的保留入口）。
    let targets = [Screen::Echo, Screen::Warmup, Screen::Hourglass];
    let remote_redo = remote::to_redo(
        st.remote
            .data
            .as_ref()
            .and_then(|d| d.echo_summary.as_ref()),
    );
    for (i, (title, sub)) in demo::TODAY_TASKS.iter().enumerate() {
        let x = 28.0 + i as f32 * 114.0;
        let cell = c.rect(x, 706.0, 106.0, 46.0);
        let r = ui.interact(cell, ui.scope_id().with(("today-task", i)), Sense::click());
        if r.hovered() {
            p.rect_filled(cell, theme::cr(10.0), with_alpha(SKY, 18));
        }
        // 标题与副标题：副标题金色数字更醒目
        text(
            p,
            c.pt(x + 2.0, 719.0),
            Align2::LEFT_CENTER,
            *title,
            c.px(10.5),
            MUTED,
        );
        let sub_text = if i == 0 && st.remote.is_ready() {
            match remote_redo {
                Some(n) => format!("{n} 题"),
                None => (*sub).to_owned(),
            }
        } else {
            (*sub).to_owned()
        };
        text(
            p,
            c.pt(x + 2.0, 738.0),
            Align2::LEFT_CENTER,
            sub_text,
            c.px(13.5),
            INK,
        );
        if r.clicked() {
            st.goto(targets[i]);
        }
    }
}

/// 抽屉展示数据（真实节点或演示常量）。
struct DrawerView {
    title: String,
    meta: String,
    state_label: &'static str,
    badge: String,
    path: [(String, bool); 4],
    concept: String,
    formula: String,
    conditions: String,
    source_tag: String,
    related: Vec<(String, Vec<String>)>,
    mastery: u32,
    echo_count: u32,
    note_count: u32,
}

fn status_zh(status: &str) -> &str {
    match status {
        "approved" => "已通过",
        "approved_with_changes" => "修改后通过",
        "pending_review" => "待审",
        "rejected" => "驳回",
        "archived" => "归档",
        "draft" => "草稿",
        other => other,
    }
}

/// 已连接且有真实节点时取真实数据；否则回退演示（动量守恒）。
fn drawer_view(st: &AppState) -> DrawerView {
    if st.remote.is_ready()
        && let Some(node) = st.remote_nodes.get(st.selected_star)
    {
        let mut path = [
            ("已学".to_owned(), false),
            ("在学".to_owned(), false),
            ("跳过".to_owned(), false),
            ("待补".to_owned(), false),
        ];
        let state_label = match node.teaching_path.as_str() {
            "skip" => {
                path[2].1 = true;
                "跳过"
            }
            "pending" => {
                path[3].1 = true;
                "待补"
            }
            _ => {
                path[1].1 = true;
                "在学"
            }
        };
        let mut related: Vec<(String, Vec<String>)> = Vec::new();
        if let Some(data) = st.remote.data.as_ref() {
            for e in data.edges.iter() {
                let from = e.get("from_node_id").and_then(|v| v.as_str()).unwrap_or("");
                let to = e.get("to_node_id").and_then(|v| v.as_str()).unwrap_or("");
                if from != node.id && to != node.id {
                    continue;
                }
                let other = if from == node.id { to } else { from };
                let Some(name) = st
                    .remote_nodes
                    .iter()
                    .find(|n| n.id == other)
                    .map(|n| n.name.clone())
                else {
                    continue;
                };
                let rt = e
                    .get("relation_type")
                    .and_then(|v| v.as_str())
                    .unwrap_or("");
                let group = match rt {
                    "easily_confused" => "易混",
                    "cross_chapter_same_origin" | "method_related" => "跨章",
                    "prerequisite" | "successor" | "contains" => "关联",
                    _ => "关联",
                };
                if let Some(entry) = related.iter_mut().find(|(g, _)| g == group) {
                    if !entry.1.iter().any(|x| x == &name) {
                        entry.1.push(name);
                    }
                } else {
                    related.push((group.to_owned(), vec![name]));
                }
            }
        }
        let node_id = node.id.as_str();
        let note_count = st
            .remote
            .data
            .as_ref()
            .map(|d| {
                d.notes
                    .iter()
                    .filter(|n| n.get("node_id").and_then(|v| v.as_str()) == Some(node_id))
                    .count() as u32
            })
            .unwrap_or(0);
        // 回响总数以 /echo/summary 的 total 为准（echo_items 只是 limit=50 的一页）。
        let echo_count = st
            .remote
            .data
            .as_ref()
            .map(|d| remote::echo_total(d.echo_summary.as_ref(), d.echo_items.len()))
            .unwrap_or(0);
        return DrawerView {
            title: node.name.clone(),
            meta: format!(
                "{} · {} · {}",
                if node.subject.is_empty() {
                    "—"
                } else {
                    &node.subject
                },
                if node.stage.is_empty() {
                    "—"
                } else {
                    &node.stage
                },
                if node.node_type.is_empty() {
                    "知识节点"
                } else {
                    &node.node_type
                }
            ),
            state_label,
            badge: format!("v{} · {}", node.version, status_zh(&node.status)),
            path,
            concept: if node.concept.is_empty() {
                "暂无".to_owned()
            } else {
                node.concept.clone()
            },
            formula: if node.formula.is_empty() {
                "暂无".to_owned()
            } else {
                node.formula.clone()
            },
            conditions: if node.applicable_conditions.is_empty() {
                "暂无".to_owned()
            } else {
                node.applicable_conditions.clone()
            },
            source_tag: "总库节点 · 只读 · 自建数据".to_owned(),
            related,
            mastery: 0,
            echo_count,
            note_count,
        };
    }
    let d = &demo::MOMENTUM_DETAIL;
    DrawerView {
        title: d.title.to_owned(),
        meta: d.meta.to_owned(),
        state_label: "在学",
        badge: "v3 · 已通过".to_owned(),
        path: d.path.map(|(label, active)| (label.to_owned(), active)),
        concept: d.concept.to_owned(),
        formula: d.formula.to_owned(),
        conditions: d.conditions.to_owned(),
        source_tag: d.source_tag.to_owned(),
        related: d
            .related
            .iter()
            .filter(|(group, _)| !group.is_empty())
            .map(|(group, names)| {
                (
                    (*group).to_owned(),
                    names.iter().map(|s| (*s).to_owned()).collect(),
                )
            })
            .collect(),
        mastery: d.mastery,
        echo_count: d.echo_count,
        note_count: d.note_count,
    }
}

/// 抽屉内容（M-02）。
fn draw_drawer(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState, t: f32) {
    // 遮罩（只覆盖抽屉上方；随动画淡入）
    let top = 844.0 - 600.0 * t;
    let scrim = c.rect(0.0, 0.0, 390.0, top);
    p.rect_filled(
        scrim,
        0.0,
        with_alpha(Color32::from_rgb(2, 6, 20), (150.0 * t) as u8),
    );
    if ui
        .interact(scrim, ui.scope_id().with("drawer-scrim"), Sense::click())
        .clicked()
    {
        st.close_drawer();
    }

    let body = c.rect(0.0, top, 390.0, 600.0);
    p.rect(
        body,
        theme::cr(22.0),
        Color32::from_rgb(11, 21, 50),
        Stroke::new(1.0, LINE_STRONG),
        StrokeKind::Inside,
    );
    // 顶部高光
    p.line_segment(
        [c.pt(24.0, top + 1.0), c.pt(366.0, top + 1.0)],
        Stroke::new(1.0, with_alpha(SKY, 70)),
    );
    // 把手
    p.rect_filled(
        c.rect(171.0, top + 9.0, 48.0, 4.0),
        theme::cr(2.0),
        with_alpha(MUTED, 120),
    );

    let d = drawer_view(st);

    // 标题
    text(
        p,
        c.pt(18.0, top + 38.0),
        Align2::LEFT_CENTER,
        &d.title,
        c.px(22.0),
        INK,
    );
    widgets::pill(
        p,
        c.rect(322.0, top + 27.0, 54.0, 22.0),
        d.state_label,
        SKY,
        SKY_SOFT,
        Some(with_alpha(SKY, 100)),
        c.px(10.0),
    );
    text(
        p,
        c.pt(18.0, top + 62.0),
        Align2::LEFT_CENTER,
        &d.meta,
        c.px(10.5),
        MUTED,
    );

    // 教学路径四态
    for (i, (label, active)) in d.path.iter().enumerate() {
        let rect = c.rect(18.0 + i as f32 * 66.0, top + 78.0, 58.0, 22.0);
        if *active {
            widgets::pill(
                p,
                rect,
                label.as_str(),
                SKY,
                SKY_SOFT,
                Some(SKY),
                c.px(10.0),
            );
        } else {
            widgets::pill(
                p,
                rect,
                label.as_str(),
                MUTED,
                PANEL2,
                Some(LINE),
                c.px(10.0),
            );
        }
    }
    text(
        p,
        c.pt(18.0, top + 112.0),
        Align2::LEFT_CENTER,
        "已学 · 前两章　在学 · 当前　跳过 · 必修三　待补 · 先补必修三",
        c.px(9.2),
        DIM,
    );

    // 知识总结卡
    let card = c.rect(14.0, top + 126.0, 362.0, 186.0);
    widgets::card(p, card, 15.0, with_alpha(PANEL, 220), Some(LINE));
    text(
        p,
        c.pt(26.0, top + 143.0),
        Align2::LEFT_CENTER,
        "知识总结卡 · 总库只读",
        c.px(11.0),
        MUTED,
    );
    widgets::pill(
        p,
        c.rect(298.0, top + 133.0, 66.0, 20.0),
        &d.badge,
        OK,
        with_alpha(OK, 22),
        Some(with_alpha(OK, 90)),
        c.px(9.2),
    );

    // 概念
    text(
        p,
        c.pt(26.0, top + 168.0),
        Align2::LEFT_TOP,
        "概念",
        c.px(10.0),
        SKY,
    );
    widgets::paragraph(
        p,
        c.rect(60.0, top + 167.0, 302.0, 44.0),
        &d.concept,
        c.px(12.5),
        INK2,
        c.px(19.0),
    );
    // 公式
    text(
        p,
        c.pt(26.0, top + 210.0),
        Align2::LEFT_TOP,
        "公式",
        c.px(10.0),
        SKY,
    );
    p.text(
        c.pt(60.0, top + 209.0),
        Align2::LEFT_TOP,
        d.formula.as_str(),
        theme::mono(c.px(12.0)),
        GOLD,
    );
    // 适用条件
    text(
        p,
        c.pt(26.0, top + 240.0),
        Align2::LEFT_TOP,
        "适用条件",
        c.px(10.0),
        SKY,
    );
    widgets::paragraph(
        p,
        c.rect(78.0, top + 239.0, 284.0, 36.0),
        &d.conditions,
        c.px(12.0),
        INK2,
        c.px(18.0),
    );
    // 出处签 + 提交把关台
    text(
        p,
        c.pt(26.0, top + 292.0),
        Align2::LEFT_CENTER,
        "出处签",
        c.px(9.5),
        DIM,
    );
    text(
        p,
        c.pt(64.0, top + 292.0),
        Align2::LEFT_CENTER,
        &d.source_tag,
        c.px(9.8),
        MUTED,
    );
    let submit_enabled = st.ai_connected;
    let submit = widgets::button(
        ui,
        c.rect(288.0, top + 280.0, 78.0, 26.0),
        "提交把关台",
        ButtonKind::Ghost,
        st.reduce_motion,
        submit_enabled,
    );
    if submit.clicked() {
        st.toast.show("已提交把关台");
    }

    // 关联星点
    text(
        p,
        c.pt(18.0, top + 330.0),
        Align2::LEFT_CENTER,
        "关联星点",
        c.px(12.0),
        INK,
    );
    let walk = c.rect(280.0, top + 318.0, 96.0, 24.0);
    let walk_resp = ui.interact(walk, ui.scope_id().with("drawer-walk"), Sense::click());
    text(
        p,
        c.pt(372.0, top + 330.0),
        Align2::RIGHT_CENTER,
        "顺着连线走一遍 ›",
        c.px(10.0),
        if walk_resp.hovered() { INK } else { SKY },
    );
    if walk_resp.clicked() {
        st.toast.show("顺着连线走一遍");
    }
    let mut ry = top + 352.0;
    for (group, names) in d.related.iter() {
        if group.is_empty() {
            continue;
        }
        text(
            p,
            c.pt(18.0, ry),
            Align2::LEFT_CENTER,
            group.as_str(),
            c.px(10.0),
            DIM,
        );
        text(
            p,
            c.pt(58.0, ry),
            Align2::LEFT_CENTER,
            names.join(" · "),
            c.px(11.0),
            INK2,
        );
        ry += 20.0;
    }

    // 三统计卡
    let stats = [
        ("我的掌握度", format!("{}%", d.mastery)),
        ("回响错题", d.echo_count.to_string()),
        ("我的笔记", d.note_count.to_string()),
    ];
    for (i, (label, value)) in stats.iter().enumerate() {
        let x = 14.0 + i as f32 * 122.0;
        let rect = c.rect(x, top + 458.0, 116.0, 50.0);
        widgets::card(p, rect, 12.0, with_alpha(PANEL2, 220), Some(LINE));
        text(
            p,
            c.pt(x + 12.0, top + 472.0),
            Align2::LEFT_CENTER,
            *label,
            c.px(9.5),
            MUTED,
        );
        text(
            p,
            c.pt(x + 12.0, top + 492.0),
            Align2::LEFT_CENTER,
            value.clone(),
            c.px(16.0),
            if i == 0 { GOLD } else { INK },
        );
    }

    // 三动作
    let b1 = widgets::button(
        ui,
        c.rect(14.0, top + 524.0, 112.0, 44.0),
        "记一笔",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let b2 = widgets::button(
        ui,
        c.rect(132.0, top + 524.0, 126.0, 44.0),
        "去练",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    let b3 = widgets::button(
        ui,
        c.rect(264.0, top + 524.0, 112.0, 44.0),
        "问派蒙",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if b1.clicked() {
        st.goto(Screen::Notes);
    }
    if b2.clicked() {
        st.goto(Screen::Focus);
    }
    if b3.clicked() {
        st.goto(Screen::Paimon);
    }

    let _ = (BG2, GOLD_DEEP, GOLD_SOFT, PANEL_SOLID, SCRIM, VIOLET);
}
