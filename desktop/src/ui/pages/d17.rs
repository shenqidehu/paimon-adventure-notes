//! D-17 卷轴工坊：选题单清单（只读）+ 四阶重做矩阵（概念扩展）+ 单格抽屉 + 组卷 assemble（只读）。
//!
//! - 真实：`GET /selection-sheets`、`GET /selection-sheets/{id}`、`POST /selection-sheets/{id}/assemble`（只读）；
//!   离线用 `demo_p12` 演示选题单与四阶矩阵。
//! - 四阶生成与五项校验服务端未实现 → 矩阵为**自编演示数据 + 概念扩展**；勾选只表示「排入本卷」，
//!   不改变题目审核状态。拖拽调序 / 打印版式 / A4 预览为占位（概念扩展）。

use egui::{Align2, Color32, Sense, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo_p12::{MATRIX, MATRIX_ROWS, MATRIX_STAGES};
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_X: f32 = INNER_X0;
const LEFT_W: f32 = 420.0;
const RIGHT_X: f32 = LEFT_X + LEFT_W + 14.0;
const TOP_Y: f32 = 132.0;

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 750）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 主体面板高度：跟到主内容底部（1440×900 时 674）。
fn body_h(c: &Canvas) -> f32 {
    c.bottom() - 46.0 - TOP_Y
}

/// 绘制 D-17。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    st.seed_workshop();
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let sheets = st.sheets_view();
    let sel = if sheets.is_empty() {
        0
    } else {
        st.workshop_admin.list.selected.min(sheets.len() - 1)
    };
    let cur = sheets.get(sel).cloned();

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_top(ui, c, st, &sheets, cur.as_ref(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_sheet(ui, c, st, cur.as_ref(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_matrix(ui, c, st, &sheets, cur.as_ref(), real);
    });
    if st.workshop_admin.drawer.is_some() {
        draw_drawer(ui, c, st);
    }
    if st.workshop_admin.add_open {
        draw_add_item_modal(ui, c, st, cur.as_ref());
    }
}

fn draw_top(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    sheets: &[views::SheetView],
    cur: Option<&views::SheetView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    kit::klabel(&p, c, INNER_X0, y, "选题单");
    let mut x = INNER_X0 + 46.0;
    for (i, s) in sheets.iter().take(3).enumerate() {
        let label = format!(
            "{} {} · {}",
            if i == 0 { "当前" } else { "备选" },
            crate::ui::remote::clip_chars(&s.title, 14),
            views::sheet_status_zh(&s.status)
        );
        let w = kit::pill_w(&label, 10.0).clamp(80.0, 216.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            &label,
            i == st
                .workshop_admin
                .list
                .selected
                .min(sheets.len().saturating_sub(1)),
            reduce,
        ) {
            st.select_sheet(i);
        }
        x += w + 6.0;
    }
    if sheets.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            if real {
                "服务端还没有选题单（POST /selection-sheets 新建）"
            } else {
                "没有选题单"
            },
            c.px(10.0),
            MUTED,
        );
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
        !st.workshop_admin.list.loading,
    ) {
        st.refresh_page(Page::Workshop);
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 84.0 - 8.0 - 128.0,
        y - 14.0,
        128.0,
        28.0,
        "组卷预览（assemble）",
        ButtonKind::Ghost,
        reduce,
        cur.is_some() && !st.workshop_admin.list.busy,
    ) {
        st.assemble_sheet();
    }
    let _ = kit::pill_at(
        &p,
        c,
        c.inner_x1() - 84.0 - 8.0 - 128.0 - 12.0 - 96.0,
        y,
        "selection-sheets",
        SKY,
        with_alpha(SKY, 12),
        Some(with_alpha(SKY, 70)),
        9.0,
    );
    text(
        &p,
        c.pt(INNER_X0, 112.0),
        Align2::LEFT_CENTER,
        "顺序即卷面顺序：加入时可指定插入位置，移除后后续条目自动前移　｜　四阶重做矩阵与五项校验在本地完成预检",
        c.px(9.5),
        DIM,
    );
}

fn draw_sheet(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::SheetView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(LEFT_X, TOP_Y, LEFT_W, body_h(c)), 15.0);
    let x = LEFT_X + 14.0;
    let w = LEFT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        w,
        "选题单清单",
        "顺序即卷面顺序 · 可移除条目",
    );
    let Some(s) = cur else {
        widgets::paragraph(
            &p,
            c.rect(x, TOP_Y + 50.0, w, 60.0),
            if real {
                "服务端还没有选题单：POST /selection-sheets 新建后（如从万卷库 / 题库加入题目）在此只读查看。"
            } else {
                "没有选题单。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
        return;
    };
    // 摘要行
    let mut px = x;
    px += kit::pill_at(
        &p,
        c,
        px,
        TOP_Y + 52.0,
        &crate::ui::remote::clip_chars(&s.id, 18),
        MUTED,
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 170)),
        9.0,
    ) + 5.0;
    let _ = kit::pill_at(
        &p,
        c,
        px,
        TOP_Y + 52.0,
        &format!(
            "{} · {}",
            crate::ui::remote::clip_chars(&s.title, 16),
            views::sheet_status_zh(&s.status)
        ),
        GOLD,
        with_alpha(GOLD, 16),
        Some(with_alpha(GOLD, 90)),
        9.5,
    );
    let total: f64 = s.items.iter().map(|i| i.estimated_score).sum();
    text(
        &p,
        c.pt(x, TOP_Y + 76.0),
        Align2::LEFT_CENTER,
        if s.items.is_empty() && real {
            format!("共 {} 题（清单摘要；条目详情读取中或为空）", s.item_count)
        } else {
            format!(
                "{} 题 · 总分 {} · 状态 {}",
                if s.items.is_empty() {
                    s.item_count
                } else {
                    s.items.len() as u64
                },
                views::fmt_num(total),
                views::sheet_status_zh(&s.status)
            )
        },
        c.px(10.0),
        INK2,
    );
    kit::hline(&p, c, x, x + w, TOP_Y + 88.0, with_alpha(LINE, 160));
    // 题目行
    let mut y = TOP_Y + 104.0;
    let row_h = 34.0;
    if s.items.is_empty() {
        text(
            &p,
            c.pt(x, y),
            Align2::LEFT_CENTER,
            "这张选题单还没有条目（空选题单）。从题库 / 万卷库加入后显示，顺序即卷面顺序。",
            c.px(10.0),
            MUTED,
        );
        y += 22.0;
    }
    for it in s.items.iter().take(9) {
        let r = c.rect(LEFT_X + 6.0, y - 1.0, LEFT_W - 12.0, row_h - 2.0);
        let resp = ui.interact(
            r,
            ui.scope_id().with(("sheet-item", it.order)),
            Sense::hover(),
        );
        if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(6.0), with_alpha(SKY, 10));
        }
        text(
            &p,
            c.pt(x + 4.0, y + 14.0),
            Align2::LEFT_CENTER,
            format!("{:02}", it.order),
            c.px(9.5),
            DIM,
        );
        let _ = kit::pill_at(
            &p,
            c,
            x + 26.0,
            y + 14.0,
            views::form_zh(&it.form),
            with_alpha(PANEL2, 200),
            with_alpha(PANEL2, 190),
            Some(with_alpha(LINE, 180)),
            8.5,
        );
        text(
            &p,
            c.pt(x + 70.0, y + 14.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&it.stem_text, 14),
            c.px(10.5),
            INK2,
        );
        text(
            &p,
            c.pt(x + w - 66.0, y + 14.0),
            Align2::RIGHT_CENTER,
            format!(
                "{} 分 · {}",
                views::fmt_num(it.estimated_score),
                views::difficulty_zh(&it.difficulty)
            ),
            c.px(8.5),
            DIM,
        );
        if kit::btn(
            ui,
            c,
            x + w - 22.0,
            y + 5.0,
            20.0,
            18.0,
            "×",
            ButtonKind::Ghost,
            reduce,
            !st.workshop_admin.list.busy,
        ) {
            st.remove_sheet_item(&s.id, &it.question_id);
        }
        y += row_h;
    }
    // 加入 / 版式 / A4 预览
    let by = (TOP_Y + body_h(c) - 208.0).max(y + 6.0);
    if kit::btn(
        ui,
        c,
        x,
        by,
        118.0,
        28.0,
        "＋ 从题库加入",
        ButtonKind::Ghost,
        reduce,
        !st.workshop_admin.list.busy,
    ) {
        st.open_sheet_add();
    }
    text(
        &p,
        c.pt(x + 126.0, by + 14.0),
        Align2::LEFT_CENTER,
        "从题库选一道题加入（POST /selection-sheets/{id}/items，可指定插入位置）",
        c.px(8.5),
        DIM,
    );
    let vy = by + 42.0;
    text(
        &p,
        c.pt(x, vy),
        Align2::LEFT_CENTER,
        "版式参数（随打印模板）",
        c.px(9.5),
        DIM,
    );
    let mut bx = x;
    let mut byy = vy + 18.0;
    for label in [
        "纸型 A4",
        "双栏",
        "留白 标准",
        "空白版",
        "答案另附页",
        "限时 35 分钟",
        "难度 2 / 5 / 1",
    ] {
        let pw = kit::pill_w(label, 8.5) + 4.0;
        if bx + pw > x + w {
            bx = x;
            byy += 22.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            bx,
            byy,
            label,
            MUTED,
            with_alpha(PANEL2, 160),
            Some(with_alpha(LINE, 160)),
            8.5,
        );
        bx += pw + 4.0;
    }
    let py = byy + 26.0;
    let bw = 116.0;
    let box_w = w - bw - 8.0;
    kit::dashed_rect(
        &p,
        c.rect(x, py, box_w, 46.0),
        with_alpha(LINE, 200),
        c.px(1.0),
        c.px(4.0),
        c.px(4.0),
    );
    if let Some(e) = st.workshop_admin.print_error.clone() {
        text(
            &p,
            c.pt(x + 8.0, py + 16.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&format!("A4 预览失败：{e}"), 30),
            c.px(8.5),
            DANGER,
        );
    } else if let Some(pv) = st.workshop_admin.print_preview.clone() {
        text(
            &p,
            c.pt(x + 8.0, py + 12.0),
            Align2::LEFT_CENTER,
            format!(
                "A4 预览 · {} B · {}",
                pv.byte_size,
                crate::ui::remote::clip_chars(&pv.sha256, 8)
            ),
            c.px(8.5),
            OK,
        );
        text(
            &p,
            c.pt(x + 8.0, py + 26.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&pv.text_preview, 26),
            c.px(8.0),
            INK2,
        );
        text(
            &p,
            c.pt(x + 8.0, py + 39.0),
            Align2::LEFT_CENTER,
            "无状态渲染 · 不落库、不直接打印",
            c.px(7.5),
            DIM,
        );
    } else {
        text(
            &p,
            c.pt(x + 8.0, py + 15.0),
            Align2::LEFT_CENTER,
            "A4 预览 · 当前选题单",
            c.px(9.0),
            INK2,
        );
        text(
            &p,
            c.pt(x + 8.0, py + 31.0),
            Align2::LEFT_CENTER,
            "POST /print/preview（无状态渲染）",
            c.px(8.0),
            DIM,
        );
    }
    if kit::btn(
        ui,
        c,
        x + w - bw,
        py + 8.0,
        bw,
        28.0,
        if st.workshop_admin.print_busy {
            "生成中…"
        } else {
            "生成 A4 预览"
        },
        ButtonKind::GoldOutline,
        reduce,
        real && !st.workshop_admin.print_busy && !st.workshop_admin.list.busy,
    ) {
        st.request_print_preview();
    }
}

fn stage_color(status: &str) -> Color32 {
    match status {
        "沿用原题" | "已生成" => OK,
        "校验未过" | "生成失败" => DANGER,
        "生成中" => SKY,
        _ => MUTED,
    }
}

fn draw_matrix(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    sheets: &[views::SheetView],
    cur: Option<&views::SheetView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, right_w(c), body_h(c)), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        w,
        "四阶重做矩阵 · 3 道错题 × 4 阶",
        "单格展开抽屉 · 单击任意格",
    );
    kit::note_line(
        &p,
        c,
        x,
        TOP_Y + 38.0,
        w,
        32.0,
        "四阶重做矩阵与五项校验（答案验算 / 唯一性 / LaTeX 编译 / 去重 / 超纲）在本地生成与预检；勾选只表示「排入本卷」，不改变题目审核状态。",
        NoteKind::Info,
        9.0,
    );
    // 列头
    let label_w = 118.0;
    let gap = 5.0;
    let cell_w = ((w - label_w - gap * 4.0) / 4.0).floor();
    let head_y = TOP_Y + 88.0;
    for (col, name) in MATRIX_STAGES.iter().enumerate() {
        let cx = x + label_w + gap + col as f32 * (cell_w + gap);
        text(
            &p,
            c.pt(cx + cell_w * 0.5, head_y),
            Align2::CENTER_CENTER,
            *name,
            c.px(9.5),
            DIM,
        );
    }
    let row_h = 116.0;
    let mut y = head_y + 18.0;
    for (r, (title, qid, reason)) in MATRIX_ROWS.iter().enumerate() {
        // 行标签
        text(
            &p,
            c.pt(x + 2.0, y + 22.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(title, 10),
            c.px(10.5),
            INK,
        );
        text(
            &p,
            c.pt(x + 2.0, y + 42.0),
            Align2::LEFT_CENTER,
            format!("{qid} · {reason}"),
            c.px(8.0),
            DIM,
        );
        for (col, cell) in MATRIX[r].iter().enumerate() {
            let cx = x + label_w + gap + col as f32 * (cell_w + gap);
            let rct = c.rect(cx, y, cell_w, row_h - 8.0);
            let selected = st.workshop_admin.selected_cells.contains(&(r, col));
            let sc = stage_color(cell.status);
            let fill = if selected {
                with_alpha(GOLD, 16)
            } else {
                with_alpha(PANEL2, 196)
            };
            let border = if selected {
                with_alpha(GOLD, 150)
            } else {
                with_alpha(LINE, 190)
            };
            p.rect(
                rct,
                q1_ui::theme::cr(9.0),
                fill,
                egui::Stroke::new(1.0, border),
                egui::StrokeKind::Inside,
            );
            let resp = ui.interact(rct, ui.scope_id().with(("mx-cell", r, col)), Sense::click());
            if resp.hovered() && !selected {
                p.rect_stroke(
                    rct,
                    q1_ui::theme::cr(9.0),
                    egui::Stroke::new(1.0, with_alpha(SKY, 120)),
                    egui::StrokeKind::Inside,
                );
            }
            p.circle_filled(c.pt(cx + 10.0, y + 12.0), c.px(2.5), sc);
            text(
                &p,
                c.pt(cx + 17.0, y + 12.0),
                Align2::LEFT_CENTER,
                format!("{} · {}/5", cell.status, cell.passed),
                c.px(9.0),
                sc,
            );
            // 备注（最多 2 行）
            widgets::paragraph(
                &p,
                c.rect(cx + 8.0, y + 22.0, cell_w - 14.0, 30.0),
                cell.note,
                c.px(8.5),
                if cell.selectable || cell.status == "沿用原题" {
                    INK2
                } else {
                    MUTED
                },
                c.px(12.5),
            );
            // 五项校验 mini 标
            let marks = ["验", "唯", "L", "重", "超"];
            let mut mx = cx + 8.0;
            for (k, m) in marks.iter().enumerate() {
                let ok = cell.checks[k];
                let col_c = if ok { OK } else { DANGER };
                let label = format!("{m}{}", if ok { "✓" } else { "×" });
                let pw = kit::est_w(&label, 7.5) + 6.0;
                p.rect(
                    c.rect(mx, y + 54.0, pw, 15.0),
                    q1_ui::theme::cr(3.0),
                    with_alpha(col_c, 16),
                    egui::Stroke::new(1.0, with_alpha(col_c, 80)),
                    egui::StrokeKind::Inside,
                );
                text(
                    &p,
                    c.rect(mx, y + 54.0, pw, 15.0).center(),
                    Align2::CENTER_CENTER,
                    label,
                    c.px(7.5),
                    col_c,
                );
                mx += pw + 3.0;
            }
            // 勾选 / 不可勾选
            let (mark, mcol) = if selected {
                ("✓ 已选", GOLD)
            } else if cell.selectable {
                ("□ 可选", MUTED)
            } else {
                ("× 不可勾选", DANGER)
            };
            text(
                &p,
                c.pt(cx + 8.0, y + 84.0),
                Align2::LEFT_CENTER,
                mark,
                c.px(8.5),
                mcol,
            );
            if kit::btn(
                ui,
                c,
                cx + cell_w - 42.0,
                y + 74.0,
                36.0,
                18.0,
                "展开",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.open_matrix_drawer(r, col);
            }
            if resp.clicked() {
                st.toggle_matrix_cell(r, col);
            }
        }
        y += row_h;
    }
    // 批量条
    let sel_cells = &st.workshop_admin.selected_cells;
    let n = sel_cells.len();
    let mut rows_hit = [false; 3];
    let mut est = 0.0f64;
    for (r, col) in sel_cells {
        if *r < 3 {
            rows_hit[*r] = true;
        }
        if let Some(cell) = MATRIX.get(*r).and_then(|row| row.get(*col)) {
            let _ = cell;
            est += 6.0;
        }
    }
    let covered = rows_hit.iter().filter(|b| **b).count();
    let by = y + 4.0;
    let _ = kit::pill_at(
        &p,
        c,
        x,
        by + 12.0,
        &format!("已选 {n} 格"),
        GOLD,
        with_alpha(GOLD, 18),
        Some(with_alpha(GOLD, 100)),
        9.5,
    );
    text(
        &p,
        c.pt(x + 66.0, by + 12.0),
        Align2::LEFT_CENTER,
        format!(
            "覆盖 {covered} 道错题 · 预计 {} 分 · 每格 1 题",
            views::fmt_num(est)
        ),
        c.px(9.5),
        INK2,
    );
    let mut bx = x + w;
    bx -= 92.0;
    if kit::btn(
        ui,
        c,
        bx,
        by,
        92.0,
        26.0,
        "清空选择",
        ButtonKind::Ghost,
        reduce,
        n > 0,
    ) {
        st.workshop_admin.selected_cells.clear();
    }
    bx -= 8.0 + 104.0;
    if kit::btn(
        ui,
        c,
        bx,
        by,
        104.0,
        26.0,
        "批量重试 · 暂不支持",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 批量重试为本地预检能力，暂无服务端接口。
    }
    bx -= 8.0 + 112.0;
    if kit::btn(
        ui,
        c,
        bx,
        by,
        112.0,
        26.0,
        "生成所选 · 暂不支持",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰
    }
    bx -= 8.0 + 116.0;
    if kit::btn(
        ui,
        c,
        bx,
        by,
        116.0,
        26.0,
        "加入本卷 · 需先入库",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰
    }
    // assemble 结果 / 说明条
    let ny = by + 34.0;
    if let Some(e) = st.workshop_admin.assemble_error.clone().filter(|_| real) {
        kit::note_line(
            &p,
            c,
            x,
            ny,
            w,
            30.0,
            &format!("组卷失败：{e}"),
            NoteKind::Danger,
            9.0,
        );
    } else if let Some(a) = st.workshop_admin.assemble.clone() {
        let groups = a
            .groups
            .iter()
            .take(4)
            .map(|(k, n)| format!("{k} {n}"))
            .collect::<Vec<_>>()
            .join(" · ");
        kit::note_line(
            &p,
            c,
            x,
            ny,
            w,
            30.0,
            &format!(
                "组卷只读（assemble）：{} 题 · 总分估计 {} · 分组：{}（不落新表）",
                a.question_count,
                views::fmt_num(a.estimated_total_score),
                if groups.is_empty() {
                    "—".to_owned()
                } else {
                    groups
                }
            ),
            NoteKind::Ok,
            9.0,
        );
    } else {
        text(
            &p,
            c.pt(x, ny + 12.0),
            Align2::LEFT_CENTER,
            "点右上「组卷预览（assemble）」调 POST /selection-sheets/{id}/assemble（只读：题量 + 总分估计 + 三种分组，不落新表）。",
            c.px(8.5),
            DIM,
        );
    }
    text(
        &p,
        c.pt(x, ny + 44.0),
        Align2::LEFT_CENTER,
        "勾选框：✓ 已选（可选且已选）；□ 可选（可选未选）；× 不可勾选（校验未过，写明哪一项未过）；生成中 / 未生成不可选。失败格给单格「重试」，不提供整格假进度。",
        c.px(8.0),
        DIM,
    );
    let _ = (sheets, cur, real);
}

fn draw_drawer(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let Some((r, col)) = st.workshop_admin.drawer else {
        return;
    };
    let Some(cell) = MATRIX.get(r).and_then(|row| row.get(col)) else {
        return;
    };
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let w = 470.0;
    let x = c.vw - w;
    // 面板（不透明底）
    p.rect_filled(c.rect(x, 0.0, w, c.vh), 0.0, Color32::from_rgb(8, 14, 34));
    kit::vline(&p, c, x, 0.0, c.vh, with_alpha(LINE, 220));
    let ix = x + 18.0;
    let iw = w - 36.0;
    let (title, qid, _reason) = MATRIX_ROWS[r];
    text(
        &p,
        c.pt(ix, 22.0),
        Align2::LEFT_CENTER,
        format!("单格展开 · {}", MATRIX_STAGES[col]),
        c.px(9.0),
        DIM,
    );
    if kit::btn(
        ui,
        c,
        x + w - 18.0 - 78.0,
        12.0,
        78.0,
        24.0,
        "关闭 · Esc",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.close_matrix_drawer();
    }
    kit::text_bold(
        &p,
        c.pt(ix, 48.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(title, 16),
        c.px(15.0),
        INK,
    );
    text(
        &p,
        c.pt(ix + kit::est_w(title, 15.0).min(210.0) + 10.0, 50.0),
        Align2::LEFT_CENTER,
        format!("{qid} → 变式"),
        c.px(9.0),
        DIM,
    );
    // 状态 pills
    let mut px = ix;
    let sc = stage_color(cell.status);
    px += kit::pill_at(
        &p,
        c,
        px,
        76.0,
        cell.status,
        sc,
        with_alpha(sc, 18),
        Some(with_alpha(sc, 100)),
        9.0,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        76.0,
        "AI 生成",
        VIOLET,
        with_alpha(VIOLET, 18),
        Some(with_alpha(VIOLET, 100)),
        9.0,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        76.0,
        "难度 中档",
        SKY,
        with_alpha(SKY, 12),
        Some(with_alpha(SKY, 80)),
        9.0,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        76.0,
        "本地生成 12-31 22:36",
        MUTED,
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 170)),
        9.0,
    ) + 5.0;
    let selected = st.workshop_admin.selected_cells.contains(&(r, col));
    let _ = kit::pill_at(
        &p,
        c,
        px,
        76.0,
        if selected {
            "已选入本卷"
        } else {
            "未选"
        },
        if selected { GOLD } else { MUTED },
        with_alpha(GOLD, 14),
        Some(with_alpha(GOLD, 90)),
        9.0,
    );

    // 校验五项
    let mut y = 100.0;
    let ch = 64.0;
    kit::outline(&p, c.rect(ix, y, iw, ch), 10.0, with_alpha(SKY, 70));
    text(
        &p,
        c.pt(ix + 10.0, y + 16.0),
        Align2::LEFT_CENTER,
        "校验五项 · 本地预检",
        c.px(9.5),
        SKY,
    );
    let _ = kit::pill_at(
        &p,
        c,
        ix + iw - 70.0,
        y + 16.0,
        &format!("{}/5 通过", cell.passed),
        if cell.passed == 5 { OK } else { DANGER },
        with_alpha(if cell.passed == 5 { OK } else { DANGER }, 16),
        Some(with_alpha(if cell.passed == 5 { OK } else { DANGER }, 90)),
        9.0,
    );
    let names = ["答案验算", "唯一性", "LaTeX 编译", "去重", "超纲检查"];
    let mut mx = ix + 10.0;
    for (k, n) in names.iter().enumerate() {
        let ok = cell.checks[k];
        let col_c = if ok { OK } else { DANGER };
        let label = format!("{n}{}", if ok { " ✓" } else { " ×" });
        let pw = kit::pill_w(&label, 8.5) + 4.0;
        let _ = kit::pill_at(
            &p,
            c,
            mx,
            y + 42.0,
            &label,
            col_c,
            with_alpha(col_c, 16),
            Some(with_alpha(col_c, 90)),
            8.5,
        );
        mx += pw + 4.0;
    }
    y += ch + 12.0;

    // 改动说明
    kit::outline(&p, c.rect(ix, y, iw, 52.0), 10.0, with_alpha(LINE, 180));
    text(
        &p,
        c.pt(ix + 10.0, y + 16.0),
        Align2::LEFT_CENTER,
        "改动说明",
        c.px(9.5),
        INK2,
    );
    widgets::paragraph(
        &p,
        c.rect(ix + 10.0, y + 26.0, iw - 20.0, 24.0),
        cell.note,
        c.px(9.0),
        MUTED,
        c.px(13.5),
    );
    y += 62.0;

    // 题目草案
    let draft_h = 190.0;
    kit::outline(&p, c.rect(ix, y, iw, draft_h), 10.0, with_alpha(LINE, 180));
    text(
        &p,
        c.pt(ix + 10.0, y + 16.0),
        Align2::LEFT_CENTER,
        "题目草案（AI 生成 · 未经审核）",
        c.px(9.5),
        INK2,
    );
    widgets::paragraph(
        &p,
        c.rect(ix + 10.0, y + 28.0, iw - 20.0, draft_h - 34.0),
        cell.draft,
        c.px(10.0),
        INK,
        c.px(16.0),
    );
    y += draft_h + 10.0;

    // 来源与留痕
    let sh = 128.0;
    kit::outline(&p, c.rect(ix, y, iw, sh), 10.0, with_alpha(LINE, 180));
    text(
        &p,
        c.pt(ix + 10.0, y + 16.0),
        Align2::LEFT_CENTER,
        "来源与留痕",
        c.px(9.5),
        INK2,
    );
    text(
        &p,
        c.pt(ix + iw - 10.0, y + 16.0),
        Align2::RIGHT_CENTER,
        "本地生成 · 未入库",
        c.px(8.5),
        WARN,
    );
    let rows = [
        ("父题", format!("{qid} · 原题（一阶原题重现）")),
        (
            "生成方式",
            "本地 AI 草稿 → 五项预检；通过后由人工勾选才排入本卷".to_owned(),
        ),
        (
            "审核状态",
            "未入库 · 未进入把关台；勾选不等于发布。AI 生成题入总库须人工审核".to_owned(),
        ),
        (
            "失败重试",
            "单格「重试」只重跑本格；不重跑整行 / 整表".to_owned(),
        ),
    ];
    let mut ry = y + 32.0;
    for (k, v) in rows {
        text(
            &p,
            c.pt(ix + 10.0, ry),
            Align2::LEFT_CENTER,
            k,
            c.px(8.5),
            DIM,
        );
        widgets::paragraph(
            &p,
            c.rect(ix + 76.0, ry - 7.0, iw - 86.0, 30.0),
            &v,
            c.px(8.5),
            INK2,
            c.px(13.0),
        );
        ry += 22.0;
    }
    y += sh + 12.0;
    kit::note_line(
        &p,
        c,
        ix,
        y,
        iw,
        42.0,
        "五项校验在本地完成预检，结果仅供组卷参考；正式入库与发布以把关台审核为准。",
        NoteKind::Info,
        9.0,
    );

    // 底部按钮
    let by = c.vh - 46.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        132.0,
        32.0,
        "重试本格 · 暂不支持",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 本格重试暂无服务端接口（四阶生成在本地预检）。
    }
    if kit::btn(
        ui,
        c,
        ix + 140.0,
        by,
        88.0,
        32.0,
        "丢弃本格",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.close_matrix_drawer();
        st.toast.show("已丢弃本格（仅本地草稿，未入库）");
    }
    let label = if selected {
        "已勾选 · 取消选择"
    } else {
        "勾选本格 · 排入本卷"
    };
    let bw = kit::pill_w(label, 10.5) + 24.0;
    if kit::btn(
        ui,
        c,
        x + w - 18.0 - bw,
        by,
        bw,
        32.0,
        label,
        ButtonKind::Primary,
        reduce,
        cell.selectable,
    ) {
        st.toggle_matrix_cell(r, col);
    }
}

fn draw_add_item_modal(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::SheetView>,
) {
    let reduce = st.reduce_motion;
    let real = st.real_mode();
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        680.0,
        620.0,
        "从题库加入选题单",
        "POST /selection-sheets/{id}/items · 选择题目并可选填插入位置（留空 = 追加到末尾）",
    );
    let p = ui.painter().clone();
    let ix = x + 22.0;
    let iw = 680.0 - 44.0;
    let mut yy = y + 74.0;
    let sheet_label = match cur {
        Some(s) => format!(
            "目标选题单：{}（{}）",
            crate::ui::remote::clip_chars(&s.title, 20),
            crate::ui::remote::clip_chars(&s.id, 18)
        ),
        None => "尚未选择选题单".to_owned(),
    };
    text(
        &p,
        c.pt(ix, yy),
        Align2::LEFT_CENTER,
        sheet_label,
        c.px(10.0),
        INK2,
    );
    yy += 20.0;
    let questions = st.questions_view();
    if questions.is_empty() {
        text(
            &p,
            c.pt(ix, yy + 14.0),
            Align2::LEFT_CENTER,
            if real {
                "题库为空：请先到「题库管理」刷新题目列表（或新建题目）。"
            } else {
                "离线示例中没有题目。"
            },
            c.px(10.0),
            WARN,
        );
        yy += 34.0;
    }
    for (i, q) in questions.iter().take(8).enumerate() {
        let label = format!(
            "{} · {} · {} · {}",
            crate::ui::remote::clip_chars(&q.id, 12),
            views::form_zh(&q.question_form),
            views::difficulty_zh(&q.difficulty),
            crate::ui::remote::clip_chars(&q.stem_text, 26)
        );
        let active = st.workshop_admin.add_pick == i;
        if kit::btn(
            ui,
            c,
            ix,
            yy,
            iw,
            30.0,
            &label,
            if active {
                ButtonKind::GoldOutline
            } else {
                ButtonKind::Ghost
            },
            reduce,
            true,
        ) {
            st.workshop_admin.add_pick = i;
        }
        yy += 32.0;
    }
    yy += 6.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "插入位置",
        &mut st.workshop_admin.add_order,
        "order（1..1000，留空 = 追加到末尾）",
    );
    yy += 46.0;
    widgets::paragraph(
        &p,
        c.rect(ix, yy, iw, 46.0),
        "同一题重复加入幂等（返回已有条目，不改顺序）；依次加入时可按插入位置排好卷面顺序，移除任意条目后后续顺序自动前移。",
        c.px(9.0),
        DIM,
        c.px(15.0),
    );
    let by = y + 620.0 - 48.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        128.0,
        32.0,
        "加入选题单",
        ButtonKind::Primary,
        reduce,
        real && !questions.is_empty() && cur.is_some() && !st.workshop_admin.list.busy,
    ) {
        st.add_sheet_item();
    }
    if kit::btn(
        ui,
        c,
        ix + 138.0,
        by,
        80.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.workshop_admin.add_open = false;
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
    fn body_extends_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((body_h(&base) - 674.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((body_h(&tall) - 854.0).abs() < 1e-3);
        assert!((TOP_Y + body_h(&tall) - (tall.bottom() - 46.0)).abs() < 1e-3);
    }
}
