//! D-12 题库管理：题目列表 + 详情（变式 / 细则 / AI 信息 / 状态留痕）+ 删除 + 409 重复口径弹窗。
//!
//! - 真实：列表来自 `RemoteData.questions`（`GET /questions?limit=50`）、详情 `GET /questions/{id}`、
//!   删除 `DELETE /questions/{id}`（有变式子题 409 `QUESTION_HAS_VARIANTS`）；离线用 `demo_p12`。
//! - 新建 / 编辑题目表单本轮桌面端未接（`POST /questions`、`PATCH /questions/{id}` 已在服务端实现）：
//!   按钮置灰并写明；`duplicate` 弹窗只在演示态打开（效果图关键状态 409 `QUESTION_DUPLICATE` 口径）。

use egui::{Align2, Color32, Sense, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_W: f32 = 440.0;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const RIGHT_W: f32 = 1420.0 - RIGHT_X;
const TOP_Y: f32 = 118.0;
const LIST_H: f32 = 480.0;
const ROW_H: f32 = 46.0;

fn status_color(s: &str) -> Color32 {
    match s {
        "approved" | "approved_with_changes" => OK,
        "pending_review" => GOLD,
        "rejected" => DANGER,
        "draft" => SKY,
        _ => MUTED,
    }
}

/// 绘制 D-12。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let all = st.questions_view();
    let sel = if all.is_empty() {
        0
    } else {
        st.questions_admin.list.selected.min(all.len() - 1)
    };
    let cur = all.get(sel).cloned();
    let filtered: Vec<(usize, views::QuestionView)> = all
        .iter()
        .enumerate()
        .filter(|(_, q)| {
            let f = match st.questions_admin.form_filter {
                1 => q.question_form == "choice",
                2 => q.question_form == "fill_blank",
                3 => q.question_form == "solution",
                4 => q.question_form == "experiment",
                _ => true,
            };
            let d = match st.questions_admin.difficulty_filter {
                1 => q.difficulty == "basic",
                2 => q.difficulty == "medium",
                3 => q.difficulty == "gaokao_final",
                4 => q.difficulty == "qiangji_reference",
                5 => q.difficulty == "extension",
                _ => true,
            };
            f && d
        })
        .map(|(i, v)| (i, v.clone()))
        .collect();

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_top(ui, c, st, all.len(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_list(ui, c, st, &filtered, sel, all.len(), &all);
        draw_rules_card(ui, c);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_detail(ui, c, st, cur.as_ref(), &all, real);
    });
    if st.questions_admin.duplicate {
        draw_duplicate_modal(ui, c, st);
    }
}

fn draw_top(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, total: usize, real: bool) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    kit::klabel(&p, c, INNER_X0, y, "筛选");
    let mut x = INNER_X0 + 34.0;
    for (i, label) in ["题型 全部", "选择", "填空", "解答", "实验"]
        .iter()
        .enumerate()
    {
        let w = kit::pill_w(label, 10.0).max(48.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            label,
            st.questions_admin.form_filter == i,
            reduce,
        ) {
            st.questions_admin.form_filter = i;
        }
        x += w + 5.0;
    }
    x += 8.0;
    for (i, label) in ["难度 全部", "基础", "中档", "压轴", "强基", "拓展"]
        .iter()
        .enumerate()
    {
        let w = kit::pill_w(label, 10.0).max(46.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            label,
            st.questions_admin.difficulty_filter == i,
            reduce,
        ) {
            st.questions_admin.difficulty_filter = i;
        }
        x += w + 5.0;
    }
    // 右上：统计 + 刷新 + 置灰的新建 / 导入
    text(
        &p,
        c.pt(1130.0, y),
        Align2::RIGHT_CENTER,
        format!(
            "共 {total} 题 · {}",
            if real {
                "真实 · GET /questions"
            } else {
                "演示数据"
            }
        ),
        c.px(10.5),
        if real { SKY } else { MUTED },
    );
    if kit::btn(
        ui,
        c,
        1420.0 - 76.0,
        y - 14.0,
        76.0,
        28.0,
        "刷新",
        ButtonKind::Ghost,
        reduce,
        !st.questions_admin.list.busy,
    ) {
        st.refresh_page(Page::QuestionsAdmin);
    }
    if kit::btn(
        ui,
        c,
        1420.0 - 76.0 - 8.0 - 92.0,
        y - 14.0,
        92.0,
        28.0,
        "导入题目",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰：不响应
    }
    if kit::btn(
        ui,
        c,
        1420.0 - 76.0 - 8.0 - 92.0 - 8.0 - 92.0,
        y - 14.0,
        92.0,
        28.0,
        "新建题目",
        ButtonKind::Primary,
        reduce,
        false,
    ) {
        // 置灰：不响应
    }
    text(
        &p,
        c.pt(INNER_X0, 104.0),
        Align2::LEFT_CENTER,
        "新建 / 编辑题目表单本轮未接（POST /questions、PATCH /questions/{id} 已在服务端实现）；导入题目走「数据上传 / 导入」。",
        c.px(9.5),
        DIM,
    );
}

fn draw_list(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    filtered: &[(usize, views::QuestionView)],
    sel: usize,
    total: usize,
    all: &[views::QuestionView],
) {
    let p = ui.painter().clone();
    kit::panel_dense(&p, c.rect(INNER_X0, TOP_Y, LEFT_W, LIST_H), 15.0);
    let x = INNER_X0 + 12.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        LEFT_W - 24.0,
        "题目列表",
        &format!("GET /questions · 本地筛选 {total} 题"),
    );
    let ty = TOP_Y + 44.0;
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0 + 10.0,
        ty,
        "题型",
        MUTED,
        with_alpha(PANEL2, 190),
        Some(with_alpha(LINE, 170)),
        9.0,
    );
    text(
        &p,
        c.pt(INNER_X0 + 250.0, ty),
        Align2::LEFT_CENTER,
        "形式",
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(INNER_X0 + 296.0, ty),
        Align2::LEFT_CENTER,
        "难度",
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(INNER_X0 + 336.0, ty),
        Align2::LEFT_CENTER,
        "状态",
        c.px(9.0),
        DIM,
    );
    kit::hline(
        &p,
        c,
        INNER_X0 + 8.0,
        INNER_X0 + LEFT_W - 8.0,
        ty + 9.0,
        with_alpha(LINE, 170),
    );
    let y0 = ty + 14.0;
    let max_rows = ((LIST_H - 70.0) / ROW_H).floor() as usize;
    if filtered.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(x, y0 + 20.0, LEFT_W - 24.0, 60.0),
            if all.is_empty() {
                "服务端还没有题目（空列表）。可先经「数据上传 / 导入」或录入校对提交。"
            } else {
                "没有符合筛选条件的题目。换一个题型 / 难度，或点「刷新」。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
        return;
    }
    for (row, (orig, q)) in filtered.iter().take(max_rows).enumerate() {
        let top = y0 + row as f32 * ROW_H;
        let r = c.rect(INNER_X0 + 5.0, top + 1.0, LEFT_W - 10.0, ROW_H - 3.0);
        let resp = ui.interact(r, ui.scope_id().with(("q-row", row)), Sense::click());
        let active = *orig == sel;
        if active {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(GOLD, 15));
            kit::outline(&p, r, 7.0, with_alpha(GOLD, 140));
        } else if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(SKY, 12));
        }
        widgets::text_mono(
            &p,
            c.pt(INNER_X0 + 14.0, top + 14.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&q.id, 10),
            c.px(10.0),
            DIM,
        );
        if q.ai_generated {
            kit::pill_at(
                &p,
                c,
                INNER_X0 + 78.0,
                top + 14.0,
                "AI",
                VIOLET,
                with_alpha(VIOLET, 18),
                Some(with_alpha(VIOLET, 90)),
                8.5,
            );
        }
        text(
            &p,
            c.pt(INNER_X0 + 14.0, top + 32.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&q.stem_text.replace('\n', " "), 26),
            c.px(10.5),
            if active { INK } else { INK2 },
        );
        text(
            &p,
            c.pt(INNER_X0 + 250.0, top + 22.0),
            Align2::LEFT_CENTER,
            views::form_zh(&q.question_form),
            c.px(10.0),
            INK2,
        );
        let dc = match q.difficulty.as_str() {
            "basic" => SKY,
            "medium" => GOLD,
            "gaokao_final" => Color32::from_rgb(200, 120, 90),
            _ => DANGER,
        };
        text(
            &p,
            c.pt(INNER_X0 + 296.0, top + 22.0),
            Align2::LEFT_CENTER,
            views::difficulty_zh(&q.difficulty),
            c.px(10.0),
            dc,
        );
        let sc = status_color(&q.status);
        p.circle_filled(c.pt(INNER_X0 + 340.0, top + 22.0), c.px(2.5), sc);
        text(
            &p,
            c.pt(INNER_X0 + 348.0, top + 22.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(crate::ui::remote::status_zh(&q.status), 6),
            c.px(10.0),
            sc,
        );
        if !q.parent_id.is_empty() {
            let child = all
                .iter()
                .any(|o| o.parent_id == q.parent_id && o.id != q.id);
            let tip = if child { "子题" } else { "子" };
            text(
                &p,
                c.pt(INNER_X0 + 398.0, top + 22.0),
                Align2::LEFT_CENTER,
                tip,
                c.px(9.0),
                DIM,
            );
        }
        if resp.clicked() {
            st.select_question(*orig);
        }
    }
    text(
        &p,
        c.pt(x, TOP_Y + LIST_H - 24.0),
        Align2::LEFT_CENTER,
        format!(
            "第 1 页 · 显示 {}/{} 条 · content_hash 由服务端计算、客户端只读",
            filtered.len().min(max_rows),
            total
        ),
        c.px(9.0),
        DIM,
    );
}

fn draw_rules_card(ui: &mut Ui, c: &Canvas) {
    let p = ui.painter().clone();
    let y = TOP_Y + LIST_H + 12.0;
    let h = 806.0 - y;
    kit::panel_dense(&p, c.rect(INNER_X0, y, LEFT_W, h), 15.0);
    let x = INNER_X0 + 14.0;
    kit::section(
        &p,
        c,
        x,
        y + 22.0,
        LEFT_W - 28.0,
        "严格子模型与错误码",
        "界面把错误码翻成中文",
    );
    let mut px = x;
    let mut py = y + 48.0;
    for label in [
        "QUESTION_NOT_FOUND 404",
        "QUESTION_DUPLICATE 409",
        "QUESTION_HAS_VARIANTS 409",
        "SELF_VARIATION 422",
        "VARIATION_CYCLE 422",
        "INVALID_VARIATION 422",
        "EMPTY_UPDATE 400",
    ] {
        let w = kit::pill_w(label, 9.0) + 4.0;
        if px + w > INNER_X0 + LEFT_W - 10.0 {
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
        c.rect(x, py + 20.0, LEFT_W - 28.0, h - (py - y) - 24.0),
        "严格子模型：显式提供 stem / analysis / rubric / variation / ai_info 时，required 子字段必须齐全（缺一 422）；省略整个对象才用默认工厂。\n变式约束：SELF_VARIATION 422（以自己为父题）；VARIATION_CYCLE 422（多级成环）；QUESTION_HAS_VARIANTS 409（有子题不可删）。",
        c.px(10.0),
        INK2,
        c.px(16.5),
    );
}

fn draw_detail(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::QuestionView>,
    all: &[views::QuestionView],
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, RIGHT_W, 806.0 - TOP_Y), 15.0);
    let Some(q) = cur else {
        text(
            &p,
            c.pt(RIGHT_X + 16.0, TOP_Y + 40.0),
            Align2::LEFT_CENTER,
            "没有选中的题目。",
            c.px(12.0),
            MUTED,
        );
        return;
    };
    let x = RIGHT_X + 14.0;
    let lw = 404.0;
    let rx = x + lw + 14.0;
    let rw = RIGHT_W - 28.0 - lw - 14.0;
    let top = TOP_Y;
    // 标题行
    widgets::text_mono(
        &p,
        c.pt(x, top + 26.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&q.id, 24),
        c.px(15.0),
        INK,
    );
    let mut px = x + kit::est_w(&q.id, 15.0).min(220.0) + 10.0;
    if q.ai_generated {
        px += kit::pill_at(
            &p,
            c,
            px,
            top + 26.0,
            "AI 生成",
            VIOLET,
            with_alpha(VIOLET, 20),
            Some(with_alpha(VIOLET, 100)),
            9.5,
        ) + 5.0;
    }
    let sc = status_color(&q.status);
    px += kit::pill_at(
        &p,
        c,
        px,
        top + 26.0,
        crate::ui::remote::status_zh(&q.status),
        sc,
        with_alpha(sc, 20),
        Some(with_alpha(sc, 100)),
        9.5,
    ) + 5.0;
    if !q.variation_type.is_empty() {
        let _ = kit::pill_at(
            &p,
            c,
            px,
            top + 26.0,
            &format!("变式 · {}", views::variation_zh(&q.variation_type)),
            SKY,
            with_alpha(SKY, 14),
            Some(with_alpha(SKY, 80)),
            9.5,
        );
    }
    // 右上：删除（真实可点 / 演示提示）+ 置灰的保存修改
    if kit::btn(
        ui,
        c,
        RIGHT_X + RIGHT_W - 14.0 - 110.0,
        top + 12.0,
        110.0,
        28.0,
        "保存修改（未接）",
        ButtonKind::Primary,
        reduce,
        false,
    ) {
        // 置灰：本轮未接编辑
    }
    if kit::btn(
        ui,
        c,
        RIGHT_X + RIGHT_W - 14.0 - 110.0 - 8.0 - 54.0,
        top + 12.0,
        54.0,
        28.0,
        "删除",
        ButtonKind::Danger,
        reduce,
        !st.questions_admin.list.busy,
    ) {
        st.delete_question();
    }
    text(
        &p,
        c.pt(x, top + 50.0),
        Align2::LEFT_CENTER,
        format!(
            "归属 {}（{}）· 版本 v{} · 更新 {} · {}",
            views::ownership_zh(&q.ownership),
            q.ownership,
            q.version,
            crate::ui::remote::short_time(&q.updated_at),
            if real {
                "真实 · GET /questions/{id}"
            } else {
                "演示数据 · 自编示例"
            }
        ),
        c.px(9.5),
        DIM,
    );
    kit::hline(
        &p,
        c,
        x,
        RIGHT_X + RIGHT_W - 14.0,
        top + 62.0,
        with_alpha(LINE, 170),
    );

    // 左列：题干 / 答案 / 解析 / 元信息
    let mut y = top + 80.0;
    text(
        &p,
        c.pt(x, y),
        Align2::LEFT_CENTER,
        "题干 stem.text（严格子模型：显式给 stem 时 text / latex / figure_refs 必填）",
        c.px(9.5),
        DIM,
    );
    y += 14.0;
    let stem = q.stem_text.replace('\n', " ");
    let stem_h = kit::para_h(&p, c, &stem, lw, 11.5, 18.0).min(74.0);
    let boxr = c.rect(x, y, lw, stem_h + 12.0);
    kit::outline(&p, boxr, 8.0, with_alpha(LINE, 190));
    widgets::paragraph(
        &p,
        c.rect(x + 8.0, y + 6.0, lw - 16.0, stem_h + 4.0),
        &stem,
        c.px(11.5),
        INK,
        c.px(18.0),
    );
    y += stem_h + 18.0;
    let mut mx = x;
    if !q.stem_latex.is_empty() {
        mx += kit::pill_at(
            &p,
            c,
            mx,
            y,
            &format!(
                "stem.latex: {}",
                crate::ui::remote::clip_chars(&q.stem_latex.join(" ; "), 24)
            ),
            SKY,
            with_alpha(SKY, 12),
            Some(with_alpha(SKY, 80)),
            9.0,
        ) + 5.0;
    } else {
        mx += kit::pill_at(
            &p,
            c,
            mx,
            y,
            "stem.latex: —",
            MUTED,
            with_alpha(PANEL2, 170),
            Some(with_alpha(LINE, 170)),
            9.0,
        ) + 5.0;
    }
    let _ = kit::pill_at(
        &p,
        c,
        mx,
        y,
        "figure_refs: —",
        MUTED,
        with_alpha(PANEL2, 170),
        Some(with_alpha(LINE, 170)),
        9.0,
    );
    y += 24.0;
    let mut px = x;
    px += kit::pill_at(
        &p,
        c,
        px,
        y,
        &format!("题型：{}", views::form_zh(&q.question_form)),
        SKY,
        with_alpha(SKY, 12),
        Some(with_alpha(SKY, 80)),
        9.5,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        y,
        &format!("难度：{}", views::difficulty_zh(&q.difficulty)),
        GOLD,
        with_alpha(GOLD, 14),
        Some(with_alpha(GOLD, 80)),
        9.5,
    ) + 5.0;
    for kp in q.knowledge_points.iter().take(2) {
        px += kit::pill_at(
            &p,
            c,
            px,
            y,
            kp,
            INK2,
            with_alpha(PANEL2, 180),
            Some(with_alpha(LINE, 180)),
            9.5,
        ) + 5.0;
        if px > x + lw - 60.0 {
            break;
        }
    }
    y += 26.0;
    text(
        &p,
        c.pt(x, y),
        Align2::LEFT_CENTER,
        "答案 answer",
        c.px(9.5),
        DIM,
    );
    y += 14.0;
    let ans = crate::ui::remote::clip_chars(&q.answer.replace('\n', " "), 96);
    let ans_h = kit::para_h(&p, c, &ans, lw, 11.5, 18.0).min(40.0);
    widgets::paragraph(
        &p,
        c.rect(x, y, lw, ans_h + 4.0),
        &ans,
        c.px(11.5),
        INK,
        c.px(18.0),
    );
    y += ans_h + 10.0;
    text(
        &p,
        c.pt(x, y),
        Align2::LEFT_CENTER,
        "解析 analysis.steps（可选；显式给出时每步子字段齐全）",
        c.px(9.5),
        DIM,
    );
    y += 14.0;
    if q.analysis_steps.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            "—（无解析步骤）",
            c.px(10.5),
            MUTED,
        );
        y += 18.0;
    } else {
        for step in q.analysis_steps.iter().take(3) {
            text(
                &p,
                c.pt(x, y),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(step, 56),
                c.px(10.5),
                INK2,
            );
            y += 18.0;
        }
    }
    y += 4.0;
    if !q.thinking_methods.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            format!("思考方式：{}", q.thinking_methods.join(" / ")),
            c.px(10.0),
            INK2,
        );
        y += 18.0;
    }
    if !q.sources.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            format!(
                "出处签：{}",
                crate::ui::remote::clip_chars(&q.sources.join("、"), 40)
            ),
            c.px(10.0),
            INK2,
        );
        y += 18.0;
    }
    let _ = kit::pill_at(
        &p,
        c,
        x,
        y + 4.0,
        &format!(
            "content_hash {}",
            crate::ui::remote::clip_chars(&q.content_hash, 26)
        ),
        MUTED,
        with_alpha(PANEL2, 170),
        Some(with_alpha(LINE, 170)),
        9.0,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + lw - 60.0,
        y + 4.0,
        &format!("版本 v{}", q.version),
        MUTED,
        with_alpha(PANEL2, 170),
        Some(with_alpha(LINE, 170)),
        9.0,
    );

    // 右列：变式 / 评分细则 / AI 信息 / 状态与留痕
    let mut ry = top + 80.0;
    // 变式卡
    let children: Vec<&views::QuestionView> = all.iter().filter(|o| o.parent_id == q.id).collect();
    let vh = 108.0;
    kit::outline(&p, c.rect(rx, ry, rw, vh), 10.0, with_alpha(VIOLET, 80));
    text(
        &p,
        c.pt(rx + 10.0, ry + 16.0),
        Align2::LEFT_CENTER,
        "变式 variation",
        c.px(10.5),
        VIOLET,
    );
    if q.parent_id.is_empty() && q.variation_type.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(rx + 10.0, ry + 30.0, rw - 20.0, 60.0),
            "非变式题：没有父题，variation 省略或为空。",
            c.px(10.0),
            MUTED,
            c.px(16.0),
        );
    } else {
        let parent = if q.parent_id.is_empty() {
            "—".to_owned()
        } else {
            q.parent_id.clone()
        };
        text(
            &p,
            c.pt(rx + 10.0, ry + 34.0),
            Align2::LEFT_CENTER,
            format!(
                "父题 {} → 本页 {}",
                crate::ui::remote::clip_chars(&parent, 12),
                crate::ui::remote::clip_chars(&q.id, 12)
            ),
            c.px(10.0),
            INK2,
        );
        widgets::paragraph(
            &p,
            c.rect(rx + 10.0, ry + 46.0, rw - 20.0, 34.0),
            &format!(
                "parent_id: {} · variation_type: {} · 改动说明：{}",
                if q.parent_id.is_empty() {
                    "—"
                } else {
                    q.parent_id.as_str()
                },
                if q.variation_type.is_empty() {
                    "—"
                } else {
                    q.variation_type.as_str()
                },
                if q.change_note.is_empty() {
                    "—"
                } else {
                    q.change_note.as_str()
                }
            ),
            c.px(9.0),
            DIM,
            c.px(13.5),
        );
        let _ = kit::pill_at(
            &p,
            c,
            rx + 10.0,
            ry + 92.0,
            &format!(
                "子题 {} · {}",
                children.len(),
                if children.is_empty() {
                    "无子题 · 可删除"
                } else {
                    "有子题 409"
                }
            ),
            if children.is_empty() { OK } else { WARN },
            with_alpha(PANEL2, 170),
            Some(with_alpha(LINE, 170)),
            9.0,
        );
        if !q.parent_id.is_empty()
            && kit::btn(
                ui,
                c,
                rx + rw - 66.0,
                ry + 80.0,
                56.0,
                24.0,
                "查看父题",
                ButtonKind::Ghost,
                reduce,
                all.iter().any(|o| o.id == q.parent_id),
            )
            && let Some(pos) = all.iter().position(|o| o.id == q.parent_id)
        {
            st.select_question(pos);
        }
    }
    ry += vh + 10.0;
    // 评分细则卡
    let rh = 124.0;
    kit::outline(&p, c.rect(rx, ry, rw, rh), 10.0, with_alpha(LINE, 180));
    text(
        &p,
        c.pt(rx + 10.0, ry + 16.0),
        Align2::LEFT_CENTER,
        "评分细则 rubric",
        c.px(10.5),
        INK,
    );
    let rubric_label = if q.rubric_id.is_empty() {
        "无细则"
    } else {
        q.rubric_id.as_str()
    };
    let _ = kit::pill_at(
        &p,
        c,
        rx + rw - 86.0,
        ry + 16.0,
        rubric_label,
        MUTED,
        with_alpha(PANEL2, 170),
        Some(with_alpha(LINE, 170)),
        8.5,
    );
    let mut yy = ry + 34.0;
    if q.rubric_points.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(rx + 10.0, yy, rw - 20.0, 50.0),
            "无评分细则：批阅时降级为参考解析，不给分、不显示总分。",
            c.px(9.5),
            WARN,
            c.px(15.0),
        );
    } else {
        text(
            &p,
            c.pt(rx + 10.0, yy),
            Align2::LEFT_CENTER,
            format!(
                "{} 分 · {} 采分点{}",
                if q.rubric_total.is_empty() {
                    "—"
                } else {
                    q.rubric_total.as_str()
                },
                q.rubric_points.len(),
                if q.ai_validated == Some(true) {
                    " · 已人工复核"
                } else {
                    ""
                }
            ),
            c.px(9.5),
            OK,
        );
        yy += 16.0;
        for pt in q.rubric_points.iter().take(4) {
            text(
                &p,
                c.pt(rx + 10.0, yy),
                Align2::LEFT_CENTER,
                format!(
                    "{} 分 · {}",
                    pt.points,
                    crate::ui::remote::clip_chars(&pt.description, 22)
                ),
                c.px(9.0),
                INK2,
            );
            yy += 15.0;
        }
        if q.rubric_points.len() > 4 {
            text(
                &p,
                c.pt(rx + 10.0, yy),
                Align2::LEFT_CENTER,
                format!("… 共 {} 个采分点", q.rubric_points.len()),
                c.px(9.0),
                DIM,
            );
        }
    }
    ry += rh + 10.0;
    // AI 信息卡
    let ah = 86.0;
    kit::outline(&p, c.rect(rx, ry, rw, ah), 10.0, with_alpha(VIOLET, 70));
    text(
        &p,
        c.pt(rx + 10.0, ry + 16.0),
        Align2::LEFT_CENTER,
        "AI 信息 ai_info",
        c.px(10.5),
        VIOLET,
    );
    let _ = kit::pill_at(
        &p,
        c,
        rx + rw - 68.0,
        ry + 16.0,
        if q.ai_generated {
            "AI 生成"
        } else {
            "非 AI"
        },
        VIOLET,
        with_alpha(VIOLET, 18),
        Some(with_alpha(VIOLET, 90)),
        8.5,
    );
    widgets::paragraph(
        &p,
        c.rect(rx + 10.0, ry + 28.0, rw - 20.0, 52.0),
        &format!(
            "generated={} · 依据父题 {} · 模型 {} · 提示词模板 {} · 人工复核 {}",
            q.ai_generated,
            if q.parent_id.is_empty() {
                "—"
            } else {
                q.parent_id.as_str()
            },
            if q.ai_model.is_empty() {
                "—"
            } else {
                q.ai_model.as_str()
            },
            if q.ai_prompt.is_empty() {
                "—"
            } else {
                q.ai_prompt.as_str()
            },
            match q.ai_validated {
                Some(true) => "通过",
                Some(false) => "未通过",
                None => "未复核",
            }
        ),
        c.px(9.0),
        INK2,
        c.px(13.5),
    );
    ry += ah + 10.0;
    // 状态与留痕卡
    let sh = 806.0 - ry - 12.0;
    kit::outline(
        &p,
        c.rect(rx, ry, rw, sh.max(64.0)),
        10.0,
        with_alpha(LINE, 180),
    );
    text(
        &p,
        c.pt(rx + 10.0, ry + 16.0),
        Align2::LEFT_CENTER,
        "状态与留痕",
        c.px(10.5),
        INK,
    );
    widgets::paragraph(
        &p,
        c.rect(rx + 10.0, ry + 30.0, rw - 20.0, sh.max(64.0) - 34.0),
        "状态只读，只能经把关台流转；编辑表单不画状态字段。PATCH 带 status → 422。AI 生成题须经人工审核后才可「已通过」；AI 只写个人库，不自动进入总库。",
        c.px(9.0),
        DIM,
        c.px(14.0),
    );
    let _ = (NoteKind::Info, Sense::click());
}

fn draw_duplicate_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    p.rect_filled(
        c.bounds(),
        0.0,
        Color32::from_rgba_unmultiplied(2, 6, 20, 182),
    );
    let _ = ui.interact(
        c.bounds(),
        ui.scope_id().with("q-dup-scrim"),
        Sense::click(),
    );
    let w = 620.0;
    let h = 330.0;
    let x = (1440.0 - w) * 0.5;
    let y = (900.0 - h) * 0.5;
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        16.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(DANGER, 140)),
    );
    kit::text_bold(
        &p,
        c.pt(x + 24.0, y + 34.0),
        Align2::LEFT_CENTER,
        "保存被拒 · 内容重复",
        c.px(17.0),
        INK,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + w - 24.0 - 140.0,
        y + 34.0,
        "409 QUESTION_DUPLICATE",
        DANGER,
        with_alpha(DANGER, 20),
        Some(with_alpha(DANGER, 120)),
        9.5,
    );
    text(
        &p,
        c.pt(x + 24.0, y + 60.0),
        Align2::LEFT_CENTER,
        "POST /api/v1/questions（新建）或 PATCH /api/v1/questions/{id}（改题）",
        c.px(9.5),
        DIM,
    );
    text(
        &p,
        c.pt(x + 24.0, y + 84.0),
        Align2::LEFT_CENTER,
        "本次提交的题目与已有题目 q_demo01 内容重复，未写入。",
        c.px(11.5),
        INK,
    );
    let bx = x + 24.0;
    let by = y + 102.0;
    let bw = w - 48.0;
    kit::outline(&p, c.rect(bx, by, bw, 104.0), 10.0, with_alpha(LINE, 200));
    let rows = [
        (
            "existing_id",
            "q_demo01",
            "已有题目",
            "已通过 · 选择 · 易 · 3 分",
        ),
        (
            "本次内容哈希",
            "sha256:7f3a…c12e",
            "已有内容哈希",
            "sha256:7f3a…c12e",
        ),
        (
            "重复字段",
            "stem.text · options · answer",
            "口径",
            "服务端规范化后计算，客户端不算哈希",
        ),
    ];
    for (i, (k1, v1, k2, v2)) in rows.iter().enumerate() {
        let ry = by + 18.0 + i as f32 * 28.0;
        text(
            &p,
            c.pt(bx + 12.0, ry),
            Align2::LEFT_CENTER,
            *k1,
            c.px(9.5),
            DIM,
        );
        widgets::text_mono(
            &p,
            c.pt(bx + 88.0, ry),
            Align2::LEFT_CENTER,
            *v1,
            c.px(9.5),
            INK2,
        );
        text(
            &p,
            c.pt(bx + 300.0, ry),
            Align2::LEFT_CENTER,
            *k2,
            c.px(9.5),
            DIM,
        );
        text(
            &p,
            c.pt(bx + 376.0, ry),
            Align2::LEFT_CENTER,
            *v2,
            c.px(9.5),
            INK2,
        );
    }
    kit::note_line(
        &p,
        c,
        bx,
        by + 114.0,
        bw,
        40.0,
        "去重依据：content_hash 相同（前 8 位 7f3a 相同，完整哈希 64 位小写十六进制）。请改题干 / 选项 / 答案使内容不同；或打开已有题目查看、加入选题单。",
        NoteKind::Warn,
        9.5,
    );
    text(
        &p,
        c.pt(bx, y + h - 54.0),
        Align2::LEFT_CENTER,
        "演示弹窗：新建 / 编辑题目表单本轮桌面端未接，此弹窗按效果图展示 409 口径，未调用写接口。",
        c.px(9.0),
        DIM,
    );
    let by2 = y + h - 40.0;
    let primary = "查看已有题目 q_demo01";
    let pw = kit::pill_w(primary, 10.5) + 20.0;
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw,
        by2,
        pw,
        30.0,
        primary,
        ButtonKind::Primary,
        reduce,
        true,
    ) {
        st.questions_admin.duplicate = false;
        st.select_question(0);
        st.toast.show("已选中 q_demo01（演示）");
    }
    let g2 = "对比差异";
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw - 8.0 - 76.0,
        by2,
        76.0,
        30.0,
        g2,
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.toast.show("差异对比本轮未接（演示）");
    }
    let g1 = "返回修改";
    if kit::btn(
        ui,
        c,
        x + w - 24.0 - pw - 8.0 - 76.0 - 8.0 - 88.0,
        by2,
        88.0,
        30.0,
        g1,
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.questions_admin.duplicate = false;
    }
}
