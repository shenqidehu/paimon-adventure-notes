//! D-09 出处簿 / 出处签：三栏（出处列表 + 详情 / 核验 / 追加 + 出处签小组件）。
//!
//! - 真实：`GET /sources`、`GET /sources/{id}`、`POST /sources/{id}/verifications`、`PATCH /sources/{id}`、
//!   `DELETE /sources/{id}`；离线时用 `demo_p12::sources()` 演示数据。
//! - 核验记录只追加；总库（global）使用范围在状态非「已通过」时置灰并写明 422 `USAGE_SCOPE_NOT_ALLOWED`。

use egui::{Align2, Color32, Sense, Stroke, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit;
use crate::ui::remote;
use crate::ui::state::{DesktopState, INNER_X0};
use crate::ui::views;

const LEFT_X: f32 = INNER_X0;
const LEFT_W: f32 = 300.0;
const MID_X: f32 = LEFT_X + LEFT_W + 12.0;
const MID_W: f32 = 556.0;
const RIGHT_X: f32 = MID_X + MID_W + 12.0;
const BODY_Y: f32 = 138.0;
const BODY_H: f32 = 668.0;
const ROW_H: f32 = 58.0;

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 304）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 主体面板高度：跟到主内容底部再留 46（1440×900 时 668）。
fn body_h(c: &Canvas) -> f32 {
    c.bottom() - 46.0 - BODY_Y
}

/// 绘制 D-09。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let all = st.sources_view();
    let total = all.len();
    let filtered: Vec<(usize, views::SourceView)> = all
        .iter()
        .enumerate()
        .filter(|(_, s)| {
            let lv = match st.sources.level {
                1 => s.level == "A",
                2 => s.level == "B",
                3 => s.level == "C",
                _ => true,
            };
            let sc = match st.sources.scope {
                1 => s.usage_scope == "personal",
                2 => s.usage_scope == "global",
                3 => s.usage_scope == "local_only",
                _ => true,
            };
            lv && sc
        })
        .map(|(i, v)| (i, v.clone()))
        .collect();
    if filtered.is_empty() {
        st.sources.list.selected = 0;
    }
    let sel = if filtered.is_empty() {
        0
    } else {
        st.sources.list.selected.min(filtered.len() - 1)
    };
    let cur = filtered.get(sel).map(|(_, s)| s.clone());

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_filter_row(ui, c, st, total, filtered.len(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_list(ui, c, st, &filtered, sel, total, real);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_detail(ui, c, st, cur.as_ref(), real);
    });
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        draw_widget(ui, c, st, cur.as_ref());
    });
    if st.sources.confirm_delete && cur.is_some() {
        draw_delete_modal(ui, c, st, cur.as_ref());
    }
    if st.sources.new_open {
        draw_new_source_modal(ui, c, st);
    }
}

fn draw_filter_row(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    total: usize,
    shown: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    kit::klabel(&p, c, INNER_X0, y, "等级");
    let mut x = INNER_X0 + 40.0;
    let labels = [("全部", total), ("A", 0), ("B", 0), ("C", 0)];
    for (i, (label, _)) in labels.iter().enumerate() {
        let txt = if i == 0 {
            format!("全部 {total}")
        } else {
            (*label).to_owned()
        };
        let w = kit::pill_w(&txt, 10.5).max(40.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            &txt,
            st.sources.level == i,
            reduce,
        ) {
            st.sources.level = i;
            st.sources.list.selected = 0;
        }
        x += w + 6.0;
    }
    x += 10.0;
    kit::klabel(&p, c, x, y, "来源类型");
    x += 54.0;
    let types = [
        "课标",
        "教材",
        "教辅",
        "高考真题",
        "用户上传",
        "网络",
        "自建",
        "AI 生成",
    ];
    for t in types {
        let w = kit::pill_w(t, 10.0);
        widgets::pill(
            &p,
            c.rect(x, y - 11.0, w, 22.0),
            t,
            with_alpha(INK2, 190),
            with_alpha(PANEL2, 200),
            Some(with_alpha(LINE, 200)),
            c.px(10.0),
        );
        x += w + 5.0;
    }
    // 右上：刷新 + 真实 / 演示标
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
        !st.sources.list.loading,
    ) {
        st.refresh_page(crate::ui::state::Page::Sources);
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 84.0 - 8.0 - 104.0,
        y - 14.0,
        104.0,
        28.0,
        "＋ 新建出处",
        ButtonKind::Primary,
        reduce,
        !st.sources.list.busy,
    ) {
        st.open_new_source();
    }
    let tag = if real {
        format!("真实 · GET /sources · 显示 {shown}/{total}")
    } else {
        format!("离线示例 · 未连接 · {shown}/{total}")
    };
    text(
        &p,
        c.pt(c.inner_x1() - 84.0 - 8.0 - 104.0 - 10.0, y),
        Align2::RIGHT_CENTER,
        tag,
        c.px(11.0),
        if real { SKY } else { MUTED },
    );
    // 第二行说明
    text(
        &p,
        c.pt(INNER_X0, 116.0),
        Align2::LEFT_CENTER,
        "等级筛选本地生效；来源类型为 8 类只读图例（服务端列表无类型过滤参数）。核验只追加，不提供编辑 / 删除。",
        c.px(10.5),
        DIM,
    );
    if let Some(e) = st.sources.list.error.clone() {
        text(
            &p,
            c.pt(INNER_X0 + 560.0, 116.0),
            Align2::LEFT_CENTER,
            remote_clip(&e, 48),
            c.px(10.5),
            DANGER,
        );
    }
    if st.sources.list.loading {
        text(
            &p,
            c.pt(INNER_X0, 132.0),
            Align2::LEFT_CENTER,
            "正在读取出处列表…",
            c.px(10.5),
            SKY,
        );
    }
}

fn remote_clip(s: &str, max: usize) -> String {
    crate::ui::remote::clip_chars(s, max)
}

fn level_color(level: &str) -> Color32 {
    match level {
        "A" => OK,
        "B" => SKY,
        _ => WARN,
    }
}

fn draw_list(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    items: &[(usize, views::SourceView)],
    sel: usize,
    total: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let list_h = 430.0 + (body_h(c) - BODY_H);
    kit::panel_dense(&p, c.rect(LEFT_X, BODY_Y, LEFT_W, list_h), 15.0);
    kit::section(
        &p,
        c,
        LEFT_X + 14.0,
        BODY_Y + 24.0,
        LEFT_W - 28.0,
        "出处列表",
        &format!("共 {total} 条"),
    );
    if items.is_empty() {
        let msg = if real && st.sources.list.loading {
            "正在读取…"
        } else {
            "没有符合条件的出处条目。换个等级 / 范围筛选，或点「刷新」。"
        };
        widgets::paragraph(
            &p,
            c.rect(LEFT_X + 16.0, BODY_Y + 70.0, LEFT_W - 32.0, 60.0),
            msg,
            c.px(11.5),
            MUTED,
            c.px(19.0),
        );
        return;
    }
    let max_rows = ((list_h - 44.0) / ROW_H).floor() as usize;
    for (i, (_, s)) in items.iter().take(max_rows).enumerate() {
        let top = BODY_Y + 42.0 + i as f32 * ROW_H;
        let r = c.rect(LEFT_X + 8.0, top + 1.0, LEFT_W - 16.0, ROW_H - 4.0);
        let resp = ui.interact(r, ui.scope_id().with(("src-row", i)), Sense::click());
        let active = i == sel;
        if active {
            p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(GOLD, 16));
            kit::outline(&p, r, 8.0, with_alpha(GOLD, 150));
        } else if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(SKY, 12));
        }
        let lv = if s.level.is_empty() {
            "—"
        } else {
            s.level.as_str()
        };
        let lw = kit::pill_at(
            &p,
            c,
            LEFT_X + 16.0,
            top + 17.0,
            &format!("{lv} 级"),
            level_color(lv),
            with_alpha(level_color(lv), 20),
            Some(with_alpha(level_color(lv), 110)),
            10.0,
        );
        let name = crate::ui::remote::clip_chars(&s.name, 17);
        text(
            &p,
            c.pt(LEFT_X + 20.0 + lw, top + 17.0),
            Align2::LEFT_CENTER,
            name,
            c.px(12.0),
            if active { INK } else { INK2 },
        );
        let meta = format!(
            "{} · {} · {}",
            views::source_type_zh(&s.source_type),
            remote::status_zh(&s.status),
            views::scope_zh(&s.usage_scope)
        );
        text(
            &p,
            c.pt(LEFT_X + 18.0, top + 36.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&meta, 28),
            c.px(10.5),
            MUTED,
        );
        widgets::text_mono(
            &p,
            c.pt(LEFT_X + LEFT_W - 16.0, top + 36.0),
            Align2::RIGHT_CENTER,
            crate::ui::remote::clip_chars(&s.id, 14),
            c.px(10.0),
            DIM,
        );
        if resp.clicked() {
            st.select_source(i);
        }
    }
    if items.len() > max_rows {
        text(
            &p,
            c.pt(LEFT_X + 16.0, BODY_Y + list_h - 12.0),
            Align2::LEFT_CENTER,
            format!("仅显示前 {max_rows} 条（共 {} 条）", items.len()),
            c.px(10.0),
            DIM,
        );
    }

    // 等级与使用范围说明卡
    let cy = BODY_Y + list_h + 12.0;
    let ch = body_h(c) - list_h - 12.0;
    kit::panel_dense(&p, c.rect(LEFT_X, cy, LEFT_W, ch), 15.0);
    kit::section(
        &p,
        c,
        LEFT_X + 14.0,
        cy + 24.0,
        LEFT_W - 28.0,
        "等级与使用范围",
        "许可规则",
    );
    let mut px = LEFT_X + 14.0;
    let mut py = cy + 54.0;
    for (label, col) in [
        ("A 级 · 权威来源", OK),
        ("B 级 · 正规教育 / 出版资源", SKY),
        ("C 级 · 一般网络内容", WARN),
    ] {
        let w = kit::pill_w(label, 10.0) + 6.0;
        if px + w > LEFT_X + LEFT_W - 10.0 {
            px = LEFT_X + 14.0;
            py += 26.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            px,
            py,
            label,
            col,
            with_alpha(col, 18),
            Some(with_alpha(col, 100)),
            10.0,
        );
        px += w + 4.0;
    }
    kit::para(
        &p,
        c,
        LEFT_X + 14.0,
        py + 24.0,
        LEFT_W - 28.0,
        "A / B 级逐条验算；C 级只作线索，须交叉验证或独立验算。用户上传 / 网络来源只留个人库或仅本地，不进总库。",
        10.5,
        INK2,
        17.0,
    );
    kit::para(
        &p,
        c,
        LEFT_X + 14.0,
        py + 92.0,
        LEFT_W - 28.0,
        "global 仅接受 A / B 级、非用户上传 / 网络、状态已通过；否则 422 USAGE_SCOPE_NOT_ALLOWED。核验记录只追加，不提供编辑 / 删除。",
        10.5,
        DIM,
        17.0,
    );
}

fn loc_box(p: &egui::Painter, c: &Canvas, x: f32, y: f32, w: f32, key: &str, val: &str) {
    let r = c.rect(x, y, w, 44.0);
    p.rect(
        r,
        q1_ui::theme::cr(7.0),
        with_alpha(PANEL2, 190),
        Stroke::new(1.0, with_alpha(LINE, 200)),
        egui::StrokeKind::Inside,
    );
    text(
        p,
        c.pt(x + 8.0, y + 13.0),
        Align2::LEFT_CENTER,
        key,
        c.px(9.5),
        DIM,
    );
    let shown = if val.trim().is_empty() {
        "—"
    } else {
        val.trim()
    };
    text(
        p,
        c.pt(x + 8.0, y + 30.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(shown, 7),
        c.px(11.0),
        INK2,
    );
}

fn draw_detail(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::SourceView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(MID_X, BODY_Y, MID_W, body_h(c)), 15.0);
    let Some(s) = cur else {
        widgets::paragraph(
            &p,
            c.rect(MID_X + 18.0, BODY_Y + 30.0, MID_W - 36.0, 60.0),
            "没有选中的出处：先在左栏选择，或点「刷新」。",
            c.px(12.5),
            MUTED,
            c.px(20.0),
        );
        return;
    };
    let x = MID_X + 14.0;
    let w = MID_W - 28.0;
    let top = BODY_Y;

    // 标题行 + 操作按钮
    let title = crate::ui::remote::clip_chars(&s.name, 22);
    kit::text_bold(
        &p,
        c.pt(x, top + 26.0),
        Align2::LEFT_CENTER,
        title,
        c.px(14.5),
        INK,
    );
    let del_w = 52.0;
    let edit_w = 52.0;
    if kit::btn(
        ui,
        c,
        MID_X + MID_W - 14.0 - del_w,
        top + 12.0,
        del_w,
        28.0,
        "删除",
        ButtonKind::Danger,
        reduce,
        true,
    ) {
        st.sources.confirm_delete = true;
    }
    if kit::btn(
        ui,
        c,
        MID_X + MID_W - 14.0 - del_w - 6.0 - edit_w,
        top + 12.0,
        edit_w,
        28.0,
        "编辑",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.start_source_edit();
    }
    if st.sources.editing {
        draw_edit_form(ui, c, st, s);
        return;
    }

    // 状态 pills 行
    let mut px = x;
    let status = if s.status.is_empty() {
        "—"
    } else {
        s.status.as_str()
    };
    let sc = match status {
        "approved" | "approved_with_changes" => OK,
        "pending_review" => GOLD,
        "draft" => MUTED,
        "rejected" => DANGER,
        _ => MUTED,
    };
    px += kit::pill_at(
        &p,
        c,
        px,
        top + 52.0,
        &format!("● {}", remote::status_zh(status)),
        sc,
        with_alpha(sc, 20),
        Some(with_alpha(sc, 110)),
        10.0,
    ) + 6.0;
    widgets::text_mono(
        &p,
        c.pt(px, top + 52.0),
        Align2::LEFT_CENTER,
        &s.id,
        c.px(10.5),
        DIM,
    );
    px += kit::est_w(&s.id, 10.5) + 10.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        top + 52.0,
        &format!(
            "{}（{}）",
            views::source_type_zh(&s.source_type),
            s.source_type
        ),
        SKY,
        with_alpha(SKY, 14),
        Some(with_alpha(SKY, 80)),
        10.0,
    ) + 6.0;
    let scope = views::scope_zh(&s.usage_scope);
    let _ = kit::pill_at(
        &p,
        c,
        px,
        top + 52.0,
        &format!("范围 {}（{scope}）", s.usage_scope),
        SKY,
        with_alpha(SKY, 12),
        Some(with_alpha(SKY, 70)),
        10.0,
    );

    // locator 六个子字段
    text(
        &p,
        c.pt(x, top + 84.0),
        Align2::LEFT_CENTER,
        "定位 locator · 六个子字段一起画，空值写「—」",
        c.px(12.0),
        INK2,
    );
    let gap = 6.0;
    let bw = (w - gap * 5.0) / 6.0;
    let cells = [
        ("页码", s.loc_page.as_str()),
        ("题号", s.loc_question_no.as_str()),
        ("章节", s.loc_chapter.as_str()),
        ("小节", s.loc_section.as_str()),
        ("条款", s.loc_clause.as_str()),
        ("备注", s.loc_note.as_str()),
    ];
    for (i, (k, v)) in cells.iter().enumerate() {
        loc_box(&p, c, x + i as f32 * (bw + gap), top + 96.0, bw, k, v);
    }

    // 来源信息两列四行
    let col_w = (w - 12.0) / 2.0;
    let rows: [(&str, String, &str, String); 4] = [
        (
            "来源名称",
            s.name.clone(),
            "来源类型",
            s.source_type.clone(),
        ),
        (
            "URL",
            if s.url.is_empty() {
                "—（无）".to_owned()
            } else {
                s.url.clone()
            },
            "retrieved_at",
            if s.retrieved_at.is_empty() {
                "—（非网络获取）".to_owned()
            } else {
                crate::ui::remote::short_time(&s.retrieved_at)
            },
        ),
        (
            "entered_by",
            if s.entered_by.is_empty() {
                "—".to_owned()
            } else {
                s.entered_by.clone()
            },
            "reviewed_by",
            if s.reviewed_by.is_empty() {
                "—（未审核）".to_owned()
            } else {
                s.reviewed_by.clone()
            },
        ),
        (
            "license_note",
            if s.license_note.is_empty() {
                "—".to_owned()
            } else {
                s.license_note.clone()
            },
            "status",
            format!("{status}（{}）", remote::status_zh(status)),
        ),
    ];
    for (i, (k1, v1, k2, v2)) in rows.iter().enumerate() {
        let y = top + 164.0 + i as f32 * 23.0;
        text(&p, c.pt(x, y), Align2::LEFT_CENTER, *k1, c.px(10.0), DIM);
        text(
            &p,
            c.pt(x + 66.0, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(v1, 28),
            c.px(11.5),
            INK2,
        );
        text(
            &p,
            c.pt(x + col_w + 12.0, y),
            Align2::LEFT_CENTER,
            *k2,
            c.px(10.0),
            DIM,
        );
        text(
            &p,
            c.pt(x + col_w + 12.0 + 74.0, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(v2, 26),
            c.px(11.5),
            INK2,
        );
    }

    // 使用范围
    let uy = top + 268.0;
    kit::outline(&p, c.rect(x, uy, w, 104.0), 10.0, with_alpha(LINE, 200));
    text(
        &p,
        c.pt(x + 12.0, uy + 18.0),
        Align2::LEFT_CENTER,
        "使用范围 usage_scope",
        c.px(12.0),
        INK2,
    );
    let approved = matches!(status, "approved" | "approved_with_changes");
    let mut sx = x + 12.0;
    for (key, label) in [
        ("local_only", "仅本地 local_only"),
        ("personal", "个人库 personal"),
        ("global", "总库（可公开）global"),
    ] {
        let is_cur = s.usage_scope == key;
        let blocked = key == "global" && !approved;
        let txt = if is_cur {
            format!("{label} · 当前")
        } else {
            label.to_owned()
        };
        let (fg, bg, bd) = if is_cur {
            (GOLD, with_alpha(GOLD, 26), Some(with_alpha(GOLD, 140)))
        } else if blocked {
            (
                with_alpha(DIM, 150),
                with_alpha(PANEL2, 120),
                Some(with_alpha(LINE, 120)),
            )
        } else {
            (INK2, with_alpha(PANEL2, 170), Some(with_alpha(LINE, 180)))
        };
        sx += kit::pill_at(&p, c, sx, uy + 42.0, &txt, fg, bg, bd, 10.0) + 6.0;
    }
    if approved {
        text(
            &p,
            c.pt(x + 12.0, uy + 70.0),
            Align2::LEFT_CENTER,
            "已通过：总库（可公开）可选（仍需 A / B 级、非用户上传 / 网络来源）。",
            c.px(10.5),
            DIM,
        );
    } else {
        widgets::paragraph(
            &p,
            c.rect(x + 12.0, uy + 60.0, w - 24.0, 40.0),
            &format!(
                "「总库（可公开）」置灰：当前状态「{}」不满足「已通过」→ 422 USAGE_SCOPE_NOT_ALLOWED。global 仅接受 A / B 级、非用户上传 / 网络、状态已通过的来源。",
                remote::status_zh(status)
            ),
            c.px(10.5),
            WARN,
            c.px(16.0),
        );
    }

    // 核验记录（只读）
    let ny = top + 388.0;
    text(
        &p,
        c.pt(x, ny),
        Align2::LEFT_CENTER,
        "核验记录 · 只读（只能追加）",
        c.px(12.5),
        INK,
    );
    text(
        &p,
        c.pt(x + w, ny),
        Align2::RIGHT_CENTER,
        format!("{} 条 · 写错追加一条更正记录", s.verifications.len()),
        c.px(10.5),
        DIM,
    );
    let mut vy = ny + 22.0;
    for (i, v) in s.verifications.iter().take(4).enumerate() {
        let mark = if v.result.contains("通过") {
            OK
        } else {
            DANGER
        };
        let _ = i;
        p.circle_filled(c.pt(x + 6.0, vy), c.px(3.0), mark);
        text(
            &p,
            c.pt(x + 16.0, vy),
            Align2::LEFT_CENTER,
            format!(
                "{} · {} · 结果 {}",
                views::method_zh(&v.method),
                if v.verified_by.is_empty() {
                    "—"
                } else {
                    v.verified_by.as_str()
                },
                v.result
            ),
            c.px(11.0),
            INK2,
        );
        text(
            &p,
            c.pt(x + w, vy),
            Align2::RIGHT_CENTER,
            crate::ui::remote::short_time(&v.verified_at),
            c.px(10.0),
            DIM,
        );
        vy += 20.0;
        if !v.note.is_empty() {
            text(
                &p,
                c.pt(x + 16.0, vy),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(&v.note, 52),
                c.px(10.0),
                MUTED,
            );
            vy += 18.0;
        }
        if vy > ny + 120.0 {
            break;
        }
    }
    if s.verifications.is_empty() {
        text(
            &p,
            c.pt(x + 16.0, vy),
            Align2::LEFT_CENTER,
            "暂无核验记录（A / B 级需逐条验算）",
            c.px(10.5),
            MUTED,
        );
    }

    // 追加核验记录
    let form_y = top + 548.0;
    let methods = ["独立验算", "教材对照", "人工复核"];
    let mut fx = x;
    for (i, m) in methods.iter().enumerate() {
        let mw = kit::pill_w(m, 10.0).max(66.0);
        if kit::chip_btn(
            ui,
            c,
            fx,
            form_y - 12.0,
            mw,
            24.0,
            m,
            st.sources.ver_method == i,
            reduce,
        ) {
            st.sources.ver_method = i;
        }
        fx += mw + 5.0;
    }
    fx += 6.0;
    for (i, r) in ["通过", "不通过"].iter().enumerate() {
        let mw = kit::pill_w(r, 10.0).max(50.0);
        if kit::chip_btn(
            ui,
            c,
            fx,
            form_y - 12.0,
            mw,
            24.0,
            r,
            st.sources.ver_result == i,
            reduce,
        ) {
            st.sources.ver_result = i;
        }
        fx += mw + 5.0;
    }
    let note_x = fx + 6.0;
    let add_w = 58.0;
    let note_w = (MID_X + MID_W - 14.0 - add_w - 8.0 - note_x).max(80.0);
    let _ = kit::text_field(
        ui,
        c,
        note_x,
        form_y - 15.0,
        note_w,
        30.0,
        &mut st.sources.ver_note,
        "备注：写清依据与范围",
        11.0,
        true,
    );
    if kit::btn(
        ui,
        c,
        MID_X + MID_W - 14.0 - add_w,
        form_y - 15.0,
        add_w,
        30.0,
        "追加",
        ButtonKind::Primary,
        reduce,
        !st.sources.list.busy,
    ) {
        st.add_source_verification();
    }
    text(
        &p,
        c.pt(x, form_y + 32.0),
        Align2::LEFT_CENTER,
        "POST /sources/{id}/verifications · 只追加，不提供核验记录的编辑 / 删除。SOURCE_NOT_FOUND 404 · EMPTY_UPDATE 400 · USAGE_SCOPE_NOT_ALLOWED 422。",
        c.px(9.5),
        DIM,
    );
    let _ = real;
}

fn draw_edit_form(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, s: &views::SourceView) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let x = MID_X + 14.0;
    let top = BODY_Y;
    text(
        &p,
        c.pt(x, top + 84.0),
        Align2::LEFT_CENTER,
        format!(
            "编辑出处 {}（PATCH /sources/{{id}}，只提交名称 / 版本 / 许可备注）",
            s.id
        ),
        c.px(11.0),
        SKY,
    );
    let mut y = top + 104.0;
    for (label, hint) in [
        ("来源名称", "必填，非空"),
        ("版本", "如：2026 版"),
        ("许可备注", "许可与使用范围说明"),
    ] {
        text(
            &p,
            c.pt(x, y + 15.0),
            Align2::LEFT_CENTER,
            label,
            c.px(11.0),
            DIM,
        );
        let target = match label {
            "来源名称" => &mut st.sources.edit_name,
            "版本" => &mut st.sources.edit_version,
            _ => &mut st.sources.edit_license,
        };
        let _ = kit::text_field(
            ui,
            c,
            x + 76.0,
            y,
            MID_W - 28.0 - 76.0,
            32.0,
            target,
            hint,
            12.0,
            true,
        );
        y += 44.0;
    }
    if kit::btn(
        ui,
        c,
        x,
        y + 12.0,
        120.0,
        32.0,
        "保存修改",
        ButtonKind::Primary,
        reduce,
        !st.sources.list.busy,
    ) {
        st.save_source_edit();
    }
    if kit::btn(
        ui,
        c,
        x + 130.0,
        y + 12.0,
        80.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.sources.editing = false;
    }
    kit::para(
        &p,
        c,
        x,
        y + 62.0,
        MID_W - 28.0,
        "状态只能经把关台流转（PATCH 不带 status）；核验记录只追加。「总库（可公开）」由服务端按状态 / 等级 / 来源校验。",
        10.5,
        DIM,
        17.0,
    );
}

fn draw_widget(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, cur: Option<&views::SourceView>) {
    let p = ui.painter().clone();
    let _ = st;
    kit::panel_dense(&p, c.rect(RIGHT_X, BODY_Y, right_w(c), body_h(c)), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    let top = BODY_Y;
    kit::section(
        &p,
        c,
        x,
        top + 24.0,
        w,
        "出处签小组件",
        "三处复用 · 同一份数据",
    );
    let (level, name, loc) = match cur {
        Some(s) => (
            s.level.clone(),
            s.name.clone(),
            format!(
                "locator：{} / {} / {}",
                if s.loc_page.is_empty() {
                    "—"
                } else {
                    &s.loc_page
                },
                if s.loc_section.is_empty() {
                    "—"
                } else {
                    &s.loc_section
                },
                if s.loc_note.is_empty() {
                    "—"
                } else {
                    &s.loc_note
                }
            ),
        ),
        None => (
            "—".to_owned(),
            "（未选择出处）".to_owned(),
            "locator：—".to_owned(),
        ),
    };
    let lc = level_color(&level);
    let mut y = top + 44.0;
    for (n, title) in [
        ("①", "列表项右侧（紧凑）"),
        ("②", "决定面板顶部"),
        ("③", "录入工位中栏"),
    ] {
        text(
            &p,
            c.pt(x, y + 12.0),
            Align2::LEFT_CENTER,
            format!("{n} {title}"),
            c.px(10.5),
            DIM,
        );
        let r = c.rect(x, y + 22.0, w, 62.0);
        kit::outline(&p, r, 9.0, with_alpha(LINE, 210));
        let pw = kit::pill_at(
            &p,
            c,
            x + 10.0,
            y + 40.0,
            &format!("{level} 级"),
            lc,
            with_alpha(lc, 18),
            Some(with_alpha(lc, 100)),
            9.5,
        );
        text(
            &p,
            c.pt(x + 14.0 + pw, y + 40.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&name, 16),
            c.px(10.5),
            INK2,
        );
        text(
            &p,
            c.pt(x + 10.0, y + 62.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&loc, 34),
            c.px(9.5),
            MUTED,
        );
        if n == "①" {
            text(
                &p,
                c.pt(x + w - 10.0, y + 40.0),
                Align2::RIGHT_CENTER,
                "已核验",
                c.px(9.5),
                OK,
            );
        }
        y += 96.0;
    }
    kit::hline(&p, c, x, x + w, y - 6.0, with_alpha(LINE, 200));
    y += 10.0;
    text(
        &p,
        c.pt(x, y + 8.0),
        Align2::LEFT_CENTER,
        "AI 生成内容固定标注",
        c.px(11.0),
        INK2,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x,
        y + 30.0,
        "AI 生成",
        with_alpha(SKY, 220),
        with_alpha(SKY, 14),
        Some(with_alpha(SKY, 80)),
        9.5,
    );
    kit::para(
        &p,
        c,
        x,
        y + 46.0,
        w,
        "依据：出处签 A 级 · 已核验来源，或写「推断」。AI 生成题、AI 归纳的题型卡条目、AI 起算的解析都必须带此标；人工复核后仍保留标。",
        10.0,
        MUTED,
        16.0,
    );
    y += 132.0;
    text(
        &p,
        c.pt(x, y + 8.0),
        Align2::LEFT_CENTER,
        "用户上传素材（个人信息打码）",
        c.px(11.0),
        INK2,
    );
    let mask = c.rect(x, y + 22.0, w, 46.0);
    p.rect_filled(
        mask,
        q1_ui::theme::cr(8.0),
        Color32::from_rgb(0xdf, 0xe6, 0xf5),
    );
    for (i, label) in ["姓名 [已打码]", "班级 [已打码]"].iter().enumerate() {
        let rect = c.rect(x + 12.0 + i as f32 * 118.0, y + 34.0, 108.0, 22.0);
        p.rect_filled(
            rect,
            q1_ui::theme::cr(4.0),
            Color32::from_rgba_unmultiplied(124, 196, 255, 90),
        );
        text(
            &p,
            rect.center(),
            Align2::CENTER_CENTER,
            *label,
            c.px(9.5),
            Color32::from_rgb(30, 44, 80),
        );
    }
    kit::para(
        &p,
        c,
        x,
        y + 76.0,
        w,
        "打码 +「录入时已切掉」；不提供「显示原文」开关（固定文案，不随权限开放）。",
        10.0,
        MUTED,
        16.0,
    );
    y += 128.0;
    let mut px = x;
    for label in [
        "source_type 8 类",
        "level A / B / C",
        "verification 5 法",
        "scope 3 值",
    ] {
        let pw = kit::pill_w(label, 9.5) + 4.0;
        if px + pw > x + w {
            px = x;
            y += 26.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            px,
            y + 8.0,
            label,
            DIM,
            with_alpha(PANEL2, 180),
            Some(with_alpha(LINE, 180)),
            9.5,
        );
        px += pw + 4.0;
    }
}

fn draw_delete_modal(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::SourceView>,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    p.rect_filled(
        c.bounds(),
        0.0,
        Color32::from_rgba_unmultiplied(2, 6, 20, 180),
    );
    let w = 460.0;
    let h = 220.0;
    let x = (c.vw - w) * 0.5;
    let y = (c.vh - h) * 0.5;
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        16.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(DANGER, 120)),
    );
    let name = cur.map(|s| s.name.as_str()).unwrap_or("—");
    kit::text_bold(
        &p,
        c.pt(x + 22.0, y + 32.0),
        Align2::LEFT_CENTER,
        format!("删除出处「{}」？", crate::ui::remote::clip_chars(name, 18)),
        c.px(16.0),
        INK,
    );
    widgets::paragraph(
        &p,
        c.rect(x + 22.0, y + 54.0, w - 44.0, 64.0),
        "删除后不可恢复；已引用该出处的题目 / 知识点会失去出处签（服务端 404 SOURCE_NOT_FOUND）。核验记录随出处一起删除。",
        c.px(11.5),
        MUTED,
        c.px(19.0),
    );
    let bx = x + w - 22.0;
    if kit::btn(
        ui,
        c,
        bx - 108.0,
        y + h - 48.0,
        108.0,
        32.0,
        "确认删除",
        ButtonKind::Danger,
        reduce,
        !st.sources.list.busy,
    ) {
        st.delete_source();
    }
    if kit::btn(
        ui,
        c,
        bx - 108.0 - 8.0 - 76.0,
        y + h - 48.0,
        76.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.sources.confirm_delete = false;
    }
}

fn draw_new_source_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        720.0,
        720.0,
        "新建出处",
        "POST /sources · 新条目为草稿（状态经把关台流转）；使用范围默认仅本地",
    );
    let p = ui.painter().clone();
    let ix = x + 22.0;
    let iw = 720.0 - 44.0;
    let mut yy = y + 72.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "名称 *",
        &mut st.sources.new_name,
        "来源名称（必填）",
    );
    yy += 40.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "等级",
        &[("A", "A 级"), ("B", "B 级"), ("C", "C 级")],
        &st.sources.new_level,
        reduce,
    ) {
        st.sources.new_level = v;
    }
    yy += 38.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "使用范围",
        &[("local_only", "仅本地"), ("personal", "个人库")],
        &st.sources.new_scope,
        reduce,
    ) {
        st.sources.new_scope = v;
    }
    yy += 38.0;
    let types1 = [
        ("curriculum_standard", "课标"),
        ("textbook", "教材"),
        ("study_guide", "教辅"),
        ("gaokao_real", "高考真题"),
    ];
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "来源类型",
        &types1,
        &st.sources.new_type,
        reduce,
    ) {
        st.sources.new_type = v;
    }
    yy += 36.0;
    let types2 = [
        ("user_upload", "用户上传"),
        ("web", "网络"),
        ("self_authored", "自建"),
        ("ai_generated", "AI 生成"),
    ];
    if let Some(v) =
        crate::ui::pages::modal_chips(ui, c, ix, yy, "", &types2, &st.sources.new_type, reduce)
    {
        st.sources.new_type = v;
    }
    yy += 34.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "版本",
        &mut st.sources.new_version,
        "如：2026 版（可空）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "许可备注",
        &mut st.sources.new_license,
        "许可与使用范围说明（可空）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "定位·页码",
        &mut st.sources.new_page,
        "如：42（可空）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "定位·题号",
        &mut st.sources.new_question_no,
        "如：第 4 题（可空）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "定位·章节",
        &mut st.sources.new_chapter,
        "如：第一章 动量（可空）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "定位·备注",
        &mut st.sources.new_loc_note,
        "定位补充说明（可空）",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "录入人 *",
        &mut st.sources.new_entered_by,
        "默认当前登录账号",
    );
    yy += 40.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "URL",
        &mut st.sources.new_url,
        "http(s)://…（可空）",
    );
    text(
        &p,
        c.pt(ix, y + 640.0),
        Align2::LEFT_CENTER,
        "草稿不开放「总库」范围；保存后可在详情里继续编辑、追加核验或提交把关台。",
        c.px(9.0),
        DIM,
    );
    let by = y + 720.0 - 48.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        120.0,
        32.0,
        "创建出处",
        ButtonKind::Primary,
        reduce,
        !st.sources.list.busy,
    ) {
        st.create_source();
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
        st.sources.new_open = false;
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
        assert!((right_w(&base) - 304.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&base) - base.inner_x1()).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((right_w(&wide) - 464.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&wide) - wide.inner_x1()).abs() < 1e-3);
    }

    #[test]
    fn body_height_extends_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((body_h(&base) - 668.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((body_h(&tall) - 848.0).abs() < 1e-3);
        assert!((BODY_Y + body_h(&tall) - (tall.bottom() - 46.0)).abs() < 1e-3);
    }
}
