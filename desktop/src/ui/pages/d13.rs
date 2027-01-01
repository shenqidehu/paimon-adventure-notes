//! D-13 万卷库 · 题型卡：表格 + 详情七段 + 按思考方式聚类（本地聚合）。
//!
//! - 真实：`GET /question-types?status=approved`、`GET /question-types/{id}`；离线用 `demo_p12`。
//! - 学科 / 难度筛选与「按思考方式聚类」「我的关联」为客户端本地聚合（概念扩展）。
//! - 新建 / 编辑题型卡本轮桌面端未接（服务端 `POST /question-types`、`PATCH /question-types/{id}` 已实现）。

use egui::{Align2, Color32, Sense, Ui};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit;
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_W: f32 = 400.0;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const RIGHT_W: f32 = 1420.0 - RIGHT_X;
const TOP_Y: f32 = 136.0;
const TABLE_H: f32 = 484.0;
const ROW_H: f32 = 58.0;

fn status_color(s: &str) -> Color32 {
    match s {
        "approved" | "approved_with_changes" => OK,
        "pending_review" => GOLD,
        "rejected" => Color32::from_rgb(220, 120, 110),
        "draft" => SKY,
        _ => MUTED,
    }
}

/// 绘制 D-13。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let all = st.question_types_view();
    let sel = if all.is_empty() {
        0
    } else {
        st.library.list.selected.min(all.len() - 1)
    };
    let cur = all.get(sel).cloned();
    let q = st.library.query.trim().to_ascii_lowercase();
    let filtered: Vec<(usize, views::QuestionTypeView)> = all
        .iter()
        .enumerate()
        .filter(|(_, it)| {
            let st_ok = match st.library.status_filter {
                1 => matches!(it.status.as_str(), "approved" | "approved_with_changes"),
                2 => it.status == "pending_review",
                3 => it.status == "draft",
                _ => true,
            };
            let diff_ok = match st.library.difficulty_filter {
                1 => it.difficulty_min == "basic",
                2 => it.difficulty_min == "medium" || it.difficulty_max == "medium",
                _ => true,
            };
            let q_ok = q.is_empty()
                || it.name.to_ascii_lowercase().contains(&q)
                || it
                    .knowledge_points
                    .iter()
                    .any(|k| k.to_ascii_lowercase().contains(&q))
                || it
                    .thinking_methods
                    .iter()
                    .any(|k| k.to_ascii_lowercase().contains(&q));
            st_ok && diff_ok && q_ok
        })
        .map(|(i, v)| (i, v.clone()))
        .collect();

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_top(ui, c, st, &all, filtered.len(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_table(ui, c, st, &filtered, sel, all.len(), real);
        draw_cluster(ui, c, &all);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_detail(ui, c, st, cur.as_ref(), real);
    });
}

fn draw_top(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    all: &[views::QuestionTypeView],
    shown: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    // 索引切换
    for (i, label) in ["按知识点", "按思考方式"].iter().enumerate() {
        let w = 78.0;
        if kit::chip_btn(
            ui,
            c,
            1010.0 + i as f32 * 82.0,
            y - 13.0,
            w,
            26.0,
            label,
            st.library.index_by == i,
            reduce,
        ) {
            st.library.index_by = i;
        }
    }
    // 搜索
    let _ = kit::text_field(
        ui,
        c,
        1180.0,
        y - 15.0,
        150.0,
        30.0,
        &mut st.library.query,
        "搜索题型 / 知识点 / 思考方式",
        10.5,
        true,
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
        !st.library.list.loading,
    ) {
        st.refresh_page(Page::Library);
    }
    text(
        &p,
        c.pt(INNER_X0, 116.0),
        Align2::LEFT_CENTER,
        format!(
            "结果数实时：{shown} 张 · 已通过 {} · {}",
            all.iter()
                .filter(|t| t.status == "approved" || t.status == "approved_with_changes")
                .count(),
            if real {
                "真实 · GET /question-types?status=approved"
            } else {
                "演示数据 · 自编示例"
            }
        ),
        c.px(10.0),
        DIM,
    );
}

fn draw_table(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    filtered: &[(usize, views::QuestionTypeView)],
    sel: usize,
    total: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(INNER_X0, TOP_Y, LEFT_W, TABLE_H), 15.0);
    let x = INNER_X0 + 12.0;
    let w = LEFT_W - 24.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        w,
        "题型卡列表",
        &format!("GET /question-types · 共 {total} 张"),
    );
    // 筛选 chips（状态 / 难度）放在表头下方一行
    let mut cx = x;
    for (i, label) in ["状态 全部", "已通过", "待审", "草稿"].iter().enumerate() {
        let cw = kit::pill_w(label, 9.0).max(48.0);
        if kit::chip_btn(
            ui,
            c,
            cx,
            TOP_Y + 44.0,
            cw,
            22.0,
            label,
            st.library.status_filter == i,
            reduce,
        ) {
            st.library.status_filter = i;
        }
        cx += cw + 4.0;
    }
    cx += 8.0;
    for (i, label) in ["难度 全部", "基础", "中档"].iter().enumerate() {
        let cw = kit::pill_w(label, 9.0).max(48.0);
        if kit::chip_btn(
            ui,
            c,
            cx,
            TOP_Y + 44.0,
            cw,
            22.0,
            label,
            st.library.difficulty_filter == i,
            reduce,
        ) {
            st.library.difficulty_filter = i;
        }
        cx += cw + 4.0;
    }
    // 表头
    let ty = TOP_Y + 74.0;
    for (label, off) in [
        ("题型名 / 知识点", 4.0),
        ("思考方式", 190.0),
        ("难度 / 考频", 272.0),
        ("状态", 336.0),
    ] {
        text(
            &p,
            c.pt(INNER_X0 + off, ty),
            Align2::LEFT_CENTER,
            label,
            c.px(9.0),
            DIM,
        );
    }
    kit::hline(
        &p,
        c,
        INNER_X0 + 8.0,
        INNER_X0 + LEFT_W - 8.0,
        ty + 9.0,
        with_alpha(LINE, 170),
    );
    let y0 = ty + 16.0;
    let max_rows = ((TOP_Y + TABLE_H - y0 - 16.0) / ROW_H).floor() as usize;
    if filtered.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(x + 4.0, y0 + 22.0, w - 8.0, 60.0),
            if total == 0 {
                "服务端还没有已通过的题型卡。可先在内容包导入题型卡，或切到「草稿」状态看未通过项。"
            } else {
                "没有符合筛选条件的题型卡。试着放宽状态 / 难度，或换一个知识点。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
    }
    let idx_by = st.library.index_by;
    for (row, (orig, it)) in filtered.iter().take(max_rows).enumerate() {
        let top = y0 + row as f32 * ROW_H;
        let r = c.rect(INNER_X0 + 5.0, top + 1.0, LEFT_W - 10.0, ROW_H - 3.0);
        let resp = ui.interact(r, ui.scope_id().with(("qt-row", row)), Sense::click());
        let active = *orig == sel;
        if active {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(GOLD, 15));
            kit::outline(&p, r, 7.0, with_alpha(GOLD, 140));
        } else if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(SKY, 12));
        }
        text(
            &p,
            c.pt(INNER_X0 + 14.0, top + 16.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&it.name, 14),
            c.px(11.5),
            if active { INK } else { INK2 },
        );
        if idx_by == 1 {
            let method = it
                .thinking_methods
                .first()
                .cloned()
                .unwrap_or_else(|| "—".to_owned());
            text(
                &p,
                c.pt(INNER_X0 + 194.0, top + 16.0),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(&format!("[{}]", method), 10),
                c.px(10.5),
                SKY,
            );
        } else {
            let kp = it
                .knowledge_points
                .first()
                .cloned()
                .unwrap_or_else(|| "—".to_owned());
            text(
                &p,
                c.pt(INNER_X0 + 14.0, top + 34.0),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(&format!("知识点：{kp}"), 22),
                c.px(9.5),
                MUTED,
            );
        }
        let method = it.thinking_methods.join(" · ");
        text(
            &p,
            c.pt(
                INNER_X0 + 194.0,
                top + (if idx_by == 1 { 34.0 } else { 20.0 }),
            ),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&method, 8),
            c.px(10.0),
            INK2,
        );
        let d = views::difficulty_zh(&it.difficulty_min);
        text(
            &p,
            c.pt(INNER_X0 + 276.0, top + 20.0),
            Align2::LEFT_CENTER,
            d,
            c.px(10.0),
            INK2,
        );
        text(
            &p,
            c.pt(INNER_X0 + 276.0, top + 36.0),
            Align2::LEFT_CENTER,
            views::frequency_zh(&it.exam_frequency),
            c.px(9.0),
            DIM,
        );
        let sc = status_color(&it.status);
        p.circle_filled(c.pt(INNER_X0 + 340.0, top + 20.0), c.px(2.5), sc);
        text(
            &p,
            c.pt(INNER_X0 + 348.0, top + 20.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::status_zh(&it.status),
            c.px(10.0),
            sc,
        );
        if it.ai_generated {
            kit::pill_at(
                &p,
                c,
                INNER_X0 + 340.0,
                top + 37.0,
                "AI 归纳",
                VIOLET,
                with_alpha(VIOLET, 16),
                Some(with_alpha(VIOLET, 80)),
                8.0,
            );
        }
        if resp.clicked() {
            st.select_question_type(*orig);
        }
    }
    text(
        &p,
        c.pt(x, TOP_Y + TABLE_H - 22.0),
        Align2::LEFT_CENTER,
        format!(
            "共 {} 张 · 每页 20 · 状态只能经把关台流转 · 筛选为本地聚合",
            total
        ),
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(x, TOP_Y + TABLE_H - 10.0),
        Align2::LEFT_CENTER,
        "「新建题型卡」S3 已补 POST /question-types（创建草稿）与 PATCH；桌面端表单本轮未接，列表 / 详情只读。",
        c.px(8.5),
        DIM,
    );
    let _ = (real, c);
}

fn draw_cluster(ui: &mut Ui, c: &Canvas, all: &[views::QuestionTypeView]) {
    let p = ui.painter().clone();
    let y = TOP_Y + TABLE_H + 12.0;
    let h = 126.0;
    kit::panel_dense(&p, c.rect(INNER_X0, y, LEFT_W, h), 15.0);
    let x = INNER_X0 + 14.0;
    let w = LEFT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        y + 22.0,
        w,
        "按思考方式看同一批题型卡",
        "双索引 · 另一维",
    );
    let mut counts: Vec<(String, usize)> = Vec::new();
    for it in all {
        for m in &it.thinking_methods {
            if let Some(slot) = counts.iter_mut().find(|(k, _)| k == m) {
                slot.1 += 1;
            } else {
                counts.push((m.clone(), 1));
            }
        }
    }
    counts.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    let mut px = x;
    let mut py = y + 48.0;
    for (label, n) in counts.iter().take(6) {
        let txt = format!("{label} · {n} 张");
        let pw = kit::pill_w(&txt, 9.5) + 6.0;
        if px + pw > x + w && px > x {
            px = x;
            py += 26.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            px,
            py,
            &txt,
            SKY,
            with_alpha(SKY, 14),
            Some(with_alpha(SKY, 80)),
            9.5,
        );
        px += pw + 4.0;
    }
    if counts.is_empty() {
        text(
            &p,
            c.pt(x, py),
            Align2::LEFT_CENTER,
            "0 张的标签保留，不隐藏。",
            c.px(9.5),
            DIM,
        );
    }
    text(
        &p,
        c.pt(x, y + h - 14.0),
        Align2::LEFT_CENTER,
        "同一张题型卡可挂多个思考方式；按知识点看「这类题长什么样」，按思考方式看「这种思路用在哪类题上」。",
        c.px(8.5),
        DIM,
    );
}

fn draw_detail(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::QuestionTypeView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let h = 806.0 - TOP_Y;
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, RIGHT_W, h), 15.0);
    let Some(t) = cur else {
        widgets::paragraph(
            &p,
            c.rect(RIGHT_X + 18.0, TOP_Y + 30.0, RIGHT_W - 36.0, 60.0),
            "没有选中的题型卡。左侧表格选一张，或放宽筛选 / 点「刷新」。",
            c.px(12.0),
            MUTED,
            c.px(20.0),
        );
        return;
    };
    let x = RIGHT_X + 16.0;
    let w = RIGHT_W - 32.0;
    // 标题 + 操作
    kit::text_bold(
        &p,
        c.pt(x, TOP_Y + 26.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&t.name, 22),
        c.px(16.0),
        INK,
    );
    let mut px = x + kit::est_w(&t.name, 16.0).min(250.0) + 10.0;
    if t.ai_generated {
        px += kit::pill_at(
            &p,
            c,
            px,
            TOP_Y + 26.0,
            "AI 归纳 · 依据题号",
            VIOLET,
            with_alpha(VIOLET, 20),
            Some(with_alpha(VIOLET, 100)),
            9.0,
        ) + 5.0;
    }
    let sc = status_color(&t.status);
    let _ = kit::pill_at(
        &p,
        c,
        px,
        TOP_Y + 26.0,
        &format!(
            "● {} · v{}",
            crate::ui::remote::status_zh(&t.status),
            t.version
        ),
        sc,
        with_alpha(sc, 20),
        Some(with_alpha(sc, 100)),
        9.0,
    );
    if kit::btn(
        ui,
        c,
        RIGHT_X + RIGHT_W - 16.0 - 110.0,
        TOP_Y + 12.0,
        110.0,
        28.0,
        "加入选题单",
        ButtonKind::GoldOutline,
        reduce,
        true,
    ) {
        if real {
            st.toast.show("加入选题单：本页按钮未接 POST /selection-sheets/{id}/items（在 D-17 卷轴工坊查看选题单）");
        } else {
            st.toast
                .show("演示：加入选题单（概念扩展）· 请在 D-17 卷轴工坊查看");
        }
    }
    if kit::btn(
        ui,
        c,
        RIGHT_X + RIGHT_W - 16.0 - 110.0 - 8.0 - 96.0,
        TOP_Y + 12.0,
        96.0,
        28.0,
        "编辑题型卡",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰：本轮未接编辑表单
    }
    // 基本信息 pills
    let mut y = TOP_Y + 52.0;
    let mut mx = x;
    for label in [
        t.id.clone(),
        crate::ui::remote::subject_zh(&t.subject),
        format!("知识点 {}", t.knowledge_points.join(" / ")),
        format!("思考方式 {}", t.thinking_methods.join(" / ")),
    ] {
        let pw = kit::pill_w(&label, 9.0) + 4.0;
        if mx + pw > x + w {
            mx = x;
            y += 22.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            mx,
            y,
            &crate::ui::remote::clip_chars(&label, 22),
            INK2,
            with_alpha(PANEL2, 180),
            Some(with_alpha(LINE, 170)),
            9.0,
        );
        mx += pw + 4.0;
    }
    y += 24.0;
    let mut mx = x;
    for label in [
        format!(
            "适用题型 {}",
            t.applicable_forms
                .iter()
                .map(|f| views::form_zh(f))
                .collect::<Vec<_>>()
                .join(" / ")
        ),
        format!(
            "难度区间 {}–{}",
            views::difficulty_zh(&t.difficulty_min),
            views::difficulty_zh(&t.difficulty_max)
        ),
        views::frequency_zh(&t.exam_frequency).to_owned(),
        format!("状态 {}（只读）", crate::ui::remote::status_zh(&t.status)),
    ] {
        let pw = kit::pill_w(&label, 9.0) + 4.0;
        if mx + pw > x + w {
            mx = x;
            y += 22.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            mx,
            y,
            &label,
            MUTED,
            with_alpha(PANEL2, 170),
            Some(with_alpha(LINE, 170)),
            9.0,
        );
        mx += pw + 4.0;
    }
    y += 26.0;
    kit::hline(&p, c, x, x + w, y, with_alpha(LINE, 170));
    y += 16.0;

    // ① 题眼信号 ② 相似点
    let two_col = |p: &egui::Painter,
                   c: &Canvas,
                   y: &mut f32,
                   no: &str,
                   title: &str,
                   body: String,
                   color: Color32| {
        text(
            p,
            c.pt(x, *y),
            Align2::LEFT_CENTER,
            format!("{no} {title}"),
            c.px(9.5),
            SKY,
        );
        let bh = kit::para_h(p, c, &body, w - 6.0, 10.5, 17.0);
        widgets::paragraph(
            p,
            c.rect(x, *y + 14.0, w, bh + 4.0),
            &body,
            c.px(10.5),
            color,
            c.px(17.0),
        );
        *y += 18.0 + bh + 8.0;
    };
    if !t.question_signals.is_empty() {
        two_col(
            &p,
            c,
            &mut y,
            "①",
            "题眼信号",
            t.question_signals.join("；"),
            INK2,
        );
    }
    if !t.similarity.is_empty() {
        let body = t
            .similarity
            .iter()
            .filter(|(_, v)| !v.is_empty())
            .map(|(k, v)| format!("{k}：{v}"))
            .collect::<Vec<_>>()
            .join("；");
        let mut body = body;
        if !t.common_traps.is_empty() {
            body.push_str(&format!("。共同陷阱：{}", t.common_traps.join(" / ")));
        }
        two_col(&p, c, &mut y, "②", "相似点", body, INK2);
    }
    // ③ 做题流程
    if !t.solution_flow.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            "③ 做题流程",
            c.px(9.5),
            SKY,
        );
        y += 16.0;
        for s in t.solution_flow.iter().take(4) {
            let _ = kit::pill_at(
                &p,
                c,
                x,
                y + 2.0,
                &s.step.to_string(),
                GOLD,
                with_alpha(GOLD, 20),
                Some(with_alpha(GOLD, 100)),
                8.5,
            );
            let line = format!(
                "{}  —— 依据：{}{}",
                s.action,
                s.basis,
                if s.pitfall.is_empty() {
                    String::new()
                } else {
                    format!(" · 易错：{}", s.pitfall)
                }
            );
            text(
                &p,
                c.pt(x + 26.0, y + 2.0),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(&line, 64),
                c.px(10.0),
                INK2,
            );
            y += 20.0;
        }
        y += 4.0;
    }
    // ④ 易错与规范
    if !t.common_mistakes.is_empty() || !t.normative_requirements.is_empty() {
        let mut body = String::new();
        if !t.common_mistakes.is_empty() {
            body.push_str(&format!("常见错误：{}", t.common_mistakes.join("；")));
        }
        if !t.normative_requirements.is_empty() {
            if !body.is_empty() {
                body.push('。');
            }
            body.push_str(&format!(
                "规范要求：{}",
                t.normative_requirements.join("；")
            ));
        }
        two_col(&p, c, &mut y, "④", "易错与规范", body, INK2);
    }
    // ⑤ 典型例题与变式
    text(
        &p,
        c.pt(x, y),
        Align2::LEFT_CENTER,
        "⑤ 典型例题与变式",
        c.px(9.5),
        SKY,
    );
    if t.typical_question_ids.is_empty() {
        text(
            &p,
            c.pt(x + 104.0, y),
            Align2::LEFT_CENTER,
            "—（未挂典型例题）",
            c.px(10.0),
            MUTED,
        );
        y += 20.0;
    } else {
        let mut qx = x + 112.0;
        for id in t.typical_question_ids.iter().take(5) {
            let pw = kit::pill_at(
                &p,
                c,
                qx,
                y,
                &crate::ui::remote::clip_chars(id, 14),
                GOLD,
                with_alpha(GOLD, 14),
                Some(with_alpha(GOLD, 80)),
                9.0,
            ) + 5.0;
            qx += pw;
            if qx > x + w - 60.0 {
                break;
            }
        }
        y += 22.0;
    }
    // ⑥ 我的关联（本地概念扩展）
    text(
        &p,
        c.pt(x, y),
        Align2::LEFT_CENTER,
        "⑥ 我的关联（本地概念扩展）",
        c.px(9.5),
        SKY,
    );
    text(
        &p,
        c.pt(x + 160.0, y),
        Align2::LEFT_CENTER,
        crate::ui::demo_p12::QT_MY_LINKS,
        c.px(10.0),
        INK2,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + w - 78.0,
        y,
        "概念扩展",
        WARN,
        with_alpha(WARN, 16),
        Some(with_alpha(WARN, 90)),
        8.5,
    );
    y += 26.0;

    // 底部：AI 归纳依据 + 来源 + 七段说明
    let by = (TOP_Y + h - 74.0).max(y);
    kit::hline(&p, c, x, x + w, by - 8.0, with_alpha(LINE, 170));
    widgets::paragraph(
        &p,
        c.rect(x, by, w, 70.0),
        &format!(
            "AI 归纳依据：相似点 / 做题流程 / 易错点由 AI 对比 3 道已审题归纳（{}），每条结论带题号；人工审核后发布 v{}。\n七段：① 基本信息 ② 题眼信号 ③ 相似点 ④ 做题流程 ⑤ 易错与规范 ⑥ 典型例题与变式 ⑦ 我的关联（本地概念扩展）。来源：{} · 模型 {} · 模板 {}。",
            t.typical_question_ids
                .iter()
                .take(3)
                .cloned()
                .collect::<Vec<_>>()
                .join("、"),
            t.version,
            if t.sources.is_empty() {
                "—".to_owned()
            } else {
                t.sources.join("、")
            },
            if t.ai_model.is_empty() {
                "—"
            } else {
                t.ai_model.as_str()
            },
            if t.ai_prompt.is_empty() {
                "—"
            } else {
                t.ai_prompt.as_str()
            },
        ),
        c.px(9.0),
        DIM,
        c.px(14.5),
    );
}
