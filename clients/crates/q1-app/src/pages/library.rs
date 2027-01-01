//! M-12 万卷库 · 题型卡（P1）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m12.png`（列表：双索引 / 首卡展开 / 筛选 + 搜索）
//! 与 `mobile-m12-detail.png`（详情七段）。
//!
//! - **在线真实分支**：`GET /question-types?status=approved&limit=50`（首屏 `fetch_all` 里拉；
//!   失败或未拉时进入页面自动 `LoadQuestionTypes` 重试）；点开详情 `GET /question-types/{id}`
//!   （`LoadQuestionType`）。加载失败显示脱敏错误 + 重试，不断开连接。
//! - **离线 / 未连接分支**：自编演示题型卡 `demo::question_types()` 3 张，整页标注「演示数据」。
//! - 题型卡 19 字段映射：① 基本信息（id/name/subject/sources/status/version/时间）② 题眼信号
//!   （question_signals）③ 相似点（similarity_points 五子字段）④ 做题流程（solution_flow step/
//!   action/basis/pitfall）⑤ 易错与规范（pitfalls_and_norms）⑥ 典型例题与变式
//!   （typical_question_ids）⑦ 我的关联（本地概念扩展：回响中命中典型题数；掌握度 / 笔记为「—」）。
//! - 学科 / 知识点 / 思考方式筛选与「按知识点 / 按思考方式」双索引为客户端本地聚合（概念扩展）；
//!   服务端列表只支持 status / limit / cursor。「加入选题单」为概念扩展（只提示，不写服务端）。

use egui::{Align2, Color32, Painter, Sense, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::demo;
use crate::remote::{self, RemoteEchoItem, RemoteQuestionType};
use crate::state::{AppState, Screen};
use q1_ui::theme::{
    self, DANGER, DIM, GOLD, INK, INK2, LINE, LINE_STRONG, MUTED, OK, PANEL, PANEL2, SKY, VIOLET,
    WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 绘制 M-12：`open_id` 有值时画详情七段，否则画列表。
pub fn draw_library(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    if st.library.open_id.is_some() {
        draw_detail(ui, c, st);
    } else {
        draw_list(ui, c, st);
    }
}

// ============================================================================
// 公共小工具
// ============================================================================

fn status_fg(status: &str) -> Color32 {
    match status {
        "approved" | "approved_with_changes" => OK,
        "draft" => MUTED,
        "pending_review" => WARN,
        "rejected" => DANGER,
        "archived" => DIM,
        _ => SKY,
    }
}

fn forms_label(qt: &RemoteQuestionType) -> String {
    if qt.applicable_forms.is_empty() {
        return "—".to_owned();
    }
    qt.applicable_forms
        .iter()
        .map(|f| pages_form_zh(f))
        .collect::<Vec<_>>()
        .join(" / ")
}

fn pages_form_zh(f: &str) -> String {
    crate::pages::form_zh(f).to_owned()
}

/// 难度简述：「难度 中」或在区间不一致时「难度 基础–中档」。
fn diff_brief(qt: &RemoteQuestionType) -> String {
    let a = qt.difficulty_min.as_str();
    let b = qt.difficulty_max.as_str();
    match (a.is_empty(), b.is_empty()) {
        (true, true) => "难度 —".to_owned(),
        (false, true) => format!("难度 {}", crate::pages::difficulty_zh(a)),
        (true, false) => format!("难度 {}", crate::pages::difficulty_zh(b)),
        _ if a == b => format!("难度 {}", crate::pages::difficulty_zh(b)),
        _ => format!(
            "难度 {}–{}",
            crate::pages::difficulty_zh(a),
            crate::pages::difficulty_zh(b)
        ),
    }
}

fn forms_label_zh(qt: &RemoteQuestionType) -> String {
    forms_label(qt)
}

/// 静态小胶囊（不可点），`x` 自动右移；超出右边界时不画。
#[allow(clippy::too_many_arguments)]
fn static_chip(
    p: &Painter,
    c: &Canvas,
    x: &mut f32,
    y: f32,
    label: &str,
    fg: Color32,
    bg: Color32,
    border: Color32,
    size: f32,
) {
    let w = crate::pages::pill_w(label, size, 14.0);
    if *x + w > 374.0 {
        return;
    }
    widgets::pill(
        p,
        c.rect(*x, y, w, 21.0),
        label,
        fg,
        bg,
        Some(border),
        c.px(size),
    );
    *x += w + 4.0;
}

/// 不可交互的状态胶囊（圆点/文字同色系；状态不只靠颜色）。
fn status_pill(p: &Painter, c: &Canvas, right: f32, cy: f32, status: &str) {
    let label = crate::pages::status_zh(status);
    let w = crate::pages::pill_w(label, 9.0, 16.0);
    let fg = status_fg(status);
    widgets::pill(
        p,
        c.rect(right - w, cy - 9.5, w, 19.0),
        label,
        fg,
        with_alpha(fg, 22),
        Some(with_alpha(fg, 100)),
        c.px(9.0),
    );
}

/// 自动换行段落高度（逻辑 px）。
fn text_h(p: &Painter, c: &Canvas, s: &str, size: f32, line_h: f32, w: f32) -> f32 {
    widgets::wrap_lines(p, s, c.px(size), c.px(w)).len() as f32 * line_h
}

fn date_only(s: &str) -> String {
    if s.is_empty() {
        "—".to_owned()
    } else {
        s.chars().take(10).collect()
    }
}

// ============================================================================
// 列表视图
// ============================================================================

/// 在线：解析真实题型卡列表（坏条目跳过）。
fn real_cards(st: &AppState) -> Vec<RemoteQuestionType> {
    st.remote
        .data
        .as_ref()
        .map(|d| {
            d.question_types
                .iter()
                .filter_map(remote::parse_question_type)
                .collect()
        })
        .unwrap_or_default()
}

/// 页脚 + 底部导航（列表各状态共用）。
fn list_footer(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    st: &mut AppState,
    demo_mode: bool,
    total: usize,
) {
    let left = if demo_mode {
        format!("共 {total} 张 · 演示数据（自编）")
    } else {
        format!("共 {total} 张 · 总库只读 · 新建/编辑在电脑端")
    };
    text(
        p,
        c.pt(16.0, 754.0),
        Align2::LEFT_CENTER,
        &left,
        c.px(9.5),
        MUTED,
    );
    let other = if st.library.index_mode == 0 {
        "按思考方式 →"
    } else {
        "按知识点 →"
    };
    if crate::pages::text_action(
        ui,
        c,
        p,
        c.rect(286.0, 740.0, 90.0, 28.0),
        other,
        10.0,
        SKY,
        2,
        true,
        ("lib-switch-index", 0),
    ) {
        st.library.index_mode = if st.library.index_mode == 0 { 1 } else { 0 };
        st.library.filter = None;
    }
    crate::pages::tabbar(ui, c, p, st);
}

fn draw_list(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    crate::pages::status_bar(&p, c);

    let demo_mode = !st.remote.is_ready();
    let all: Vec<RemoteQuestionType> = if demo_mode {
        demo::question_types()
    } else {
        real_cards(st)
    };
    let total_all = all.len();
    let loaded = demo_mode
        || st
            .remote
            .data
            .as_ref()
            .is_some_and(|d| d.question_types_loaded);

    // ---- 标题 + 搜索按钮 ----
    text(
        &p,
        c.pt(18.0, 62.0),
        Align2::LEFT_CENTER,
        "万卷库 · 题型卡",
        c.px(21.0),
        INK,
    );
    let srect = c.rect(340.0, 42.0, 36.0, 36.0);
    let sresp = ui.interact(srect, ui.scope_id().with("lib-search"), Sense::click());
    p.circle_stroke(
        srect.center(),
        c.px(16.0),
        egui::Stroke::new(1.0, if sresp.hovered() { SKY } else { LINE_STRONG }),
    );
    crate::pages::icon_search(
        &p,
        srect.center(),
        c.px(7.0),
        if sresp.hovered() { INK } else { MUTED },
    );
    if sresp.clicked() {
        st.library.search_open = !st.library.search_open;
    }
    let mut y = 84.0;
    if st.library.search_open {
        crate::pages::text_field(
            ui,
            c,
            &p,
            c.rect(14.0, y, 362.0, 34.0),
            &mut st.library.query,
            "搜索题型卡：名称 / 题眼 / 思考方式",
            11.5,
        );
        y += 42.0;
    }

    // ---- 双索引分段：按知识点 / 按思考方式 + 右侧「学科 · N 张」 ----
    let seg_rect = c.rect(14.0, y, 204.0, 30.0);
    p.rect(
        seg_rect,
        theme::cr(15.0),
        with_alpha(PANEL2, 220),
        egui::Stroke::new(1.0, LINE),
        egui::StrokeKind::Inside,
    );
    for (i, label) in ["按知识点", "按思考方式"].iter().enumerate() {
        let cell = c.rect(14.0 + 2.0 + i as f32 * 100.0, y + 2.5, 98.0, 25.0);
        let resp = ui.interact(cell, ui.scope_id().with(("lib-seg", i)), Sense::click());
        if st.library.index_mode == i as u8 {
            p.rect(
                cell,
                theme::cr(12.5),
                with_alpha(SKY, 30),
                egui::Stroke::new(1.0, with_alpha(SKY, 120)),
                egui::StrokeKind::Inside,
            );
        }
        text(
            &p,
            cell.center(),
            Align2::CENTER_CENTER,
            *label,
            c.px(11.5),
            if st.library.index_mode == i as u8 {
                SKY
            } else if resp.hovered() {
                INK
            } else {
                MUTED
            },
        );
        if resp.clicked() && st.library.index_mode != i as u8 {
            st.library.index_mode = i as u8;
            st.library.filter = None;
        }
    }
    let subject_names: Vec<&str> = {
        let mut names: Vec<&str> = Vec::new();
        for qt in &all {
            let n = crate::pages::subject_zh(&qt.subject);
            if !names.contains(&n) {
                names.push(n);
            }
        }
        names
    };
    let subject_label = match subject_names.as_slice() {
        [] => "—".to_owned(),
        [one] => (*one).to_owned(),
        _ => "多学科".to_owned(),
    };
    text(
        &p,
        c.pt(374.0, y + 15.0),
        Align2::RIGHT_CENTER,
        format!("{subject_label} · {total_all} 张"),
        c.px(11.0),
        MUTED,
    );
    y += 38.0;

    // ---- 筛选 chips（知识点 / 思考方式；本地聚合） ----
    let tokens: Vec<String> = {
        let mut out: Vec<String> = Vec::new();
        for qt in &all {
            let source: Vec<String> = if st.library.index_mode == 0 {
                if qt.knowledge_points.is_empty() {
                    vec![qt.name.clone()]
                } else {
                    qt.knowledge_points.clone()
                }
            } else {
                qt.thinking_methods.clone()
            };
            for t in source {
                if !out.contains(&t) && out.len() < 6 {
                    out.push(t);
                }
            }
        }
        out
    };
    let mut chips_used = 0;
    let mut cx = 14.0;
    for tok in &tokens {
        let selected = st.library.filter.as_deref() == Some(tok.as_str());
        let label = if selected {
            format!("{} ×", clip_chars(tok, 8))
        } else {
            clip_chars(tok, 9)
        };
        let w = crate::pages::pill_w(&label, 10.0, 18.0);
        if cx + w > 376.0 {
            break;
        }
        let rect = c.rect(cx, y, w, 24.0);
        let resp = ui.interact(
            rect,
            ui.scope_id().with(("lib-chip", chips_used)),
            Sense::click(),
        );
        let (fg, bg, border) = if selected {
            (GOLD, with_alpha(GOLD, 22), with_alpha(GOLD, 140))
        } else if resp.hovered() {
            (INK, with_alpha(PANEL, 230), with_alpha(SKY, 110))
        } else {
            (INK2, with_alpha(PANEL2, 200), LINE_STRONG)
        };
        widgets::pill(&p, rect, &label, fg, bg, Some(border), c.px(10.0));
        if resp.clicked() {
            if selected {
                st.library.filter = None;
            } else {
                st.library.filter = Some(tok.clone());
            }
        }
        cx += w + 6.0;
        chips_used += 1;
    }
    if chips_used > 0 {
        y += 32.0;
    }

    // ---- 数据态：错误 / 加载中 / 空列表 / 筛选空结果 ----
    if !demo_mode && st.library.list_error.is_some() && !st.library.list_loading {
        let err = st.library.list_error.clone().unwrap_or_default();
        let card = c.rect(20.0, y + 30.0, 350.0, 190.0);
        widgets::card(&p, card, 18.0, with_alpha(PANEL, 230), Some(LINE));
        text(
            &p,
            c.pt(195.0, y + 62.0),
            Align2::CENTER_CENTER,
            "题型卡列表加载失败",
            c.px(15.0),
            INK,
        );
        let err_text = clip_chars(&err, 80);
        crate::pages::para_centered(&p, c, 195.0, y + 82.0, 310.0, &err_text, 10.5, WARN, 17.0);
        text(
            &p,
            c.pt(195.0, y + 126.0),
            Align2::CENTER_CENTER,
            "连接保持 · 仅题型卡列表不可用（脱敏错误）",
            c.px(9.5),
            MUTED,
        );
        let retry = widgets::button(
            ui,
            c.rect(88.0, y + 148.0, 100.0, 36.0),
            "重试",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        let home = widgets::button(
            ui,
            c.rect(202.0, y + 148.0, 100.0, 36.0),
            "回星图",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.library_reload();
        }
        if home.clicked() {
            st.goto(Screen::Home);
            return;
        }
        list_footer(ui, c, &p, st, demo_mode, total_all);
        return;
    }
    if !demo_mode && !loaded {
        // 未拉取成功 / 加载中：发起请求并显示转圈；若在途等事件。
        st.library_ensure_loaded();
        widgets::spinner(
            &p,
            c.pt(195.0, y + 110.0),
            c.px(20.0),
            c.px(3.0),
            st.time,
            SKY,
        );
        text(
            &p,
            c.pt(195.0, y + 156.0),
            Align2::CENTER_CENTER,
            if st.library.list_loading || st.library.list_error.is_none() {
                "正在加载题型卡…"
            } else {
                "点击重试加载题型卡"
            },
            c.px(12.0),
            MUTED,
        );
        if st.library.list_error.is_some() && !st.library.list_loading {
            let retry = widgets::button(
                ui,
                c.rect(145.0, y + 180.0, 100.0, 36.0),
                "重试",
                ButtonKind::Primary,
                st.reduce_motion,
                true,
            );
            if retry.clicked() {
                st.library_reload();
            }
        }
        list_footer(ui, c, &p, st, demo_mode, total_all);
        return;
    }
    if all.is_empty() {
        let card = c.rect(20.0, y + 30.0, 350.0, 176.0);
        widgets::card(&p, card, 18.0, with_alpha(PANEL, 230), Some(LINE));
        widgets::star_icon(&p, c.pt(195.0, y + 70.0), c.px(11.0), with_alpha(SKY, 130));
        text(
            &p,
            c.pt(195.0, y + 100.0),
            Align2::CENTER_CENTER,
            "还没有已通过的题型卡",
            c.px(14.0),
            INK,
        );
        crate::pages::para_centered(
            &p,
            c,
            195.0,
            y + 118.0,
            300.0,
            "题型卡可先经内容包导入，并在把关台通过后出现在这里（status=approved）。",
            10.5,
            MUTED,
            17.0,
        );
        let retry = widgets::button(
            ui,
            c.rect(145.0, y + 156.0, 100.0, 34.0),
            "重新拉取",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.library_reload();
        }
        list_footer(ui, c, &p, st, demo_mode, total_all);
        return;
    }

    // ---- 本地筛选（搜索词 + 知识点 / 思考方式 chip） ----
    let query = st.library.query.trim().to_lowercase();
    let filter = st.library.filter.clone();
    let filtered: Vec<&RemoteQuestionType> = all
        .iter()
        .filter(|qt| {
            if let Some(f) = &filter {
                let ok = if st.library.index_mode == 0 {
                    qt.knowledge_points.iter().any(|k| k == f)
                        || (qt.knowledge_points.is_empty() && &qt.name == f)
                } else {
                    qt.thinking_methods.iter().any(|m| m == f)
                };
                if !ok {
                    return false;
                }
            }
            if query.is_empty() {
                return true;
            }
            let hay = format!(
                "{} {} {} {} {}",
                qt.name,
                qt.question_signals.join(" "),
                qt.thinking_methods.join(" "),
                qt.knowledge_points.join(" "),
                qt.subject
            );
            hay.to_lowercase().contains(&query)
        })
        .collect();

    if filtered.is_empty() {
        let card = c.rect(20.0, y + 16.0, 350.0, 126.0);
        widgets::card(&p, card, 16.0, with_alpha(PANEL, 228), Some(LINE));
        text(
            &p,
            c.pt(195.0, y + 48.0),
            Align2::CENTER_CENTER,
            "没有符合条件的题型卡",
            c.px(13.5),
            INK,
        );
        text(
            &p,
            c.pt(195.0, y + 72.0),
            Align2::CENTER_CENTER,
            "可清除搜索词或换一个知识点筛选",
            c.px(10.0),
            MUTED,
        );
        let clear = widgets::button(
            ui,
            c.rect(140.0, y + 90.0, 110.0, 34.0),
            "清除筛选",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if clear.clicked() {
            st.library.filter = None;
            st.library.query.clear();
        }
        list_footer(ui, c, &p, st, demo_mode, total_all);
        return;
    }

    // ---- 首卡展开 ----
    y += draw_featured(ui, c, &p, st, filtered[0], y);
    if st.library.open_id.is_some() {
        return;
    }

    // ---- 其余按知识点 / 思考方式分组 ----
    if y < 744.0 {
        let mut groups: Vec<(String, Vec<usize>)> = Vec::new();
        for (i, qt) in filtered.iter().enumerate() {
            let key = if st.library.index_mode == 0 {
                qt.knowledge_points
                    .first()
                    .cloned()
                    .unwrap_or_else(|| "未分组".to_owned())
            } else {
                qt.thinking_methods
                    .first()
                    .cloned()
                    .unwrap_or_else(|| "未分类".to_owned())
            };
            if let Some(g) = groups.iter_mut().find(|(k, _)| *k == key) {
                g.1.push(i);
            } else {
                groups.push((key, vec![i]));
            }
        }
        let mut remaining = 744.0 - y - 16.0;
        let mut shown: Vec<(String, Vec<usize>)> = Vec::new();
        let mut omitted = 0usize;
        for (key, idxs) in groups {
            if remaining < 24.0 + 46.0 {
                omitted += idxs.len();
                continue;
            }
            remaining -= 24.0;
            let mut rows = Vec::new();
            for i in idxs {
                if remaining < 46.0 {
                    omitted += 1;
                    continue;
                }
                remaining -= 46.0;
                rows.push(i);
            }
            if rows.is_empty() {
                remaining += 24.0;
            } else {
                shown.push((key, rows));
            }
        }
        let rows_total: usize = shown.iter().map(|(_, r)| r.len()).sum();
        let card_h = 10.0
            + shown.len() as f32 * 24.0
            + rows_total as f32 * 46.0
            + if omitted > 0 { 22.0 } else { 4.0 };
        widgets::card(
            &p,
            c.rect(14.0, y, 362.0, card_h),
            16.0,
            with_alpha(PANEL, 228),
            Some(LINE),
        );
        let ix = 26.0;
        let iw = 338.0;
        let mut gy = y + 10.0;
        for (key, rows) in &shown {
            let total_in_group = filtered
                .iter()
                .filter(|qt| {
                    if st.library.index_mode == 0 {
                        qt.knowledge_points
                            .first()
                            .cloned()
                            .unwrap_or_else(|| "未分组".to_owned())
                            == *key
                    } else {
                        qt.thinking_methods
                            .first()
                            .cloned()
                            .unwrap_or_else(|| "未分类".to_owned())
                            == *key
                    }
                })
                .count();
            text(
                &p,
                c.pt(ix, gy + 11.0),
                Align2::LEFT_CENTER,
                format!("{} · {} 张", clip_chars(key, 14), total_in_group),
                c.px(10.0),
                DIM,
            );
            gy += 24.0;
            for &i in rows {
                let qt = filtered[i];
                let cy = gy + 22.0;
                let row_rect = c.rect(14.0, gy, 362.0, 45.0);
                let resp =
                    ui.interact(row_rect, ui.scope_id().with(("lib-row", i)), Sense::click());
                if resp.hovered() {
                    p.rect_filled(
                        c.rect(18.0, gy + 2.0, 354.0, 40.0),
                        theme::cr(9.0),
                        with_alpha(SKY, 14),
                    );
                }
                let dot = status_fg(&qt.status);
                p.circle_filled(c.pt(ix + 4.0, cy - 6.0), c.px(3.0), dot);
                text(
                    &p,
                    c.pt(ix + 14.0, cy - 6.0),
                    Align2::LEFT_CENTER,
                    clip_chars(&qt.name, 16),
                    c.px(12.5),
                    INK,
                );
                text(
                    &p,
                    c.pt(ix + 14.0, cy + 10.0),
                    Align2::LEFT_CENTER,
                    format!(
                        "考频 {} · 版本 v{}",
                        crate::pages::freq_zh(&qt.exam_frequency),
                        qt.version
                    ),
                    c.px(9.0),
                    DIM,
                );
                status_pill(&p, c, ix + iw, cy - 1.0, &qt.status);
                p.line_segment(
                    [c.pt(ix, gy + 45.0), c.pt(ix + iw, gy + 45.0)],
                    egui::Stroke::new(1.0, with_alpha(LINE, 100)),
                );
                if resp.clicked() {
                    st.library_open(qt.id.clone());
                }
                gy += 46.0;
            }
        }
        if omitted > 0 {
            text(
                &p,
                c.pt(195.0, gy + 11.0),
                Align2::CENTER_CENTER,
                format!("还有 {omitted} 张未显示 · 用筛选或搜索缩小范围"),
                c.px(9.0),
                DIM,
            );
        }
    }

    list_footer(ui, c, &p, st, demo_mode, total_all);
}

/// 首卡展开（效果图列表页第一张卡）：返回卡片高度。点击「七段详情」会设置 `library.open_id`。
fn draw_featured(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    st: &mut AppState,
    qt: &RemoteQuestionType,
    y: f32,
) -> f32 {
    let ix = 26.0;
    let iw = 338.0;
    let sig = qt.question_signals.first().cloned().unwrap_or_default();
    let sig_text = format!(
        "题眼：{}",
        if sig.is_empty() {
            "—".to_owned()
        } else {
            clip_chars(&sig, 42)
        }
    );
    let sig_lines = widgets::wrap_lines(p, &sig_text, c.px(11.5), c.px(iw)).len() as f32;
    let h = 10.0 + 22.0 + 4.0 + 24.0 + 4.0 + sig_lines * 17.0 + 6.0 + 22.0 + 8.0 + 28.0 + 10.0;
    widgets::card(
        p,
        c.rect(14.0, y, 362.0, h),
        16.0,
        with_alpha(PANEL, 232),
        Some(with_alpha(GOLD, 90)),
    );
    // 行 1：在学 + 状态胶囊；右侧 考频 · 难度
    let mut px = ix;
    let w = crate::pages::pill_w("在学", 9.0, 16.0);
    widgets::pill(
        p,
        c.rect(px, y + 10.0, w, 21.0),
        "在学",
        GOLD,
        with_alpha(GOLD, 22),
        Some(with_alpha(GOLD, 110)),
        c.px(9.0),
    );
    px += w + 5.0;
    let slabel = crate::pages::status_zh(&qt.status);
    let sw = crate::pages::pill_w(slabel, 9.0, 16.0);
    let sfg = status_fg(&qt.status);
    widgets::pill(
        p,
        c.rect(px, y + 10.0, sw, 21.0),
        slabel,
        sfg,
        with_alpha(sfg, 22),
        Some(with_alpha(sfg, 100)),
        c.px(9.0),
    );
    text(
        p,
        c.pt(ix + iw, y + 20.5),
        Align2::RIGHT_CENTER,
        format!(
            "考频 {} · {}",
            crate::pages::freq_zh(&qt.exam_frequency),
            diff_brief(qt)
        ),
        c.px(9.5),
        MUTED,
    );
    // 标题
    text(
        p,
        c.pt(ix, y + 46.0),
        Align2::LEFT_CENTER,
        clip_chars(&qt.name, 18),
        c.px(17.0),
        INK,
    );
    // 题眼
    let sig_y = y + 61.0;
    crate::pages::para(p, c, ix, sig_y, iw, &sig_text, 11.5, MUTED, 17.0);
    // 思考方式 + 适用
    let chip_y = sig_y + sig_lines * 17.0 + 6.0;
    let mut cx = ix;
    for m in qt.thinking_methods.iter().take(2) {
        static_chip(
            p,
            c,
            &mut cx,
            chip_y,
            &clip_chars(m, 10),
            INK2,
            with_alpha(PANEL2, 200),
            LINE_STRONG,
            9.5,
        );
    }
    static_chip(
        p,
        c,
        &mut cx,
        chip_y,
        &format!("适用：{}", clip_chars(&forms_label_zh(qt), 14)),
        INK2,
        with_alpha(PANEL2, 200),
        LINE_STRONG,
        9.5,
    );
    // 底行：AI 标记 + 归纳依据；右侧按钮
    let by = chip_y + 22.0 + 8.0;
    let mut bx = ix;
    if qt.ai_generated {
        let lab = "AI 生成";
        let bw = crate::pages::pill_w(lab, 9.0, 16.0);
        widgets::pill(
            p,
            c.rect(bx, by, bw, 20.0),
            lab,
            VIOLET,
            with_alpha(VIOLET, 22),
            Some(with_alpha(VIOLET, 100)),
            c.px(9.0),
        );
        bx += bw + 5.0;
    }
    text(
        p,
        c.pt(bx, by + 10.0),
        Align2::LEFT_CENTER,
        format!("归纳 · 依据 {} 题", qt.typical_question_ids.len()),
        c.px(9.5),
        MUTED,
    );
    let btn_y = by - 3.0;
    let detail = widgets::button(
        ui,
        c.rect(ix + iw - 160.0, btn_y, 68.0, 26.0),
        "七段详情",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let add = widgets::button(
        ui,
        c.rect(ix + iw - 86.0, btn_y, 86.0, 26.0),
        "加入选题单",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    if detail.clicked() {
        st.library_open(qt.id.clone());
    }
    if add.clicked() {
        st.toast
            .show("加入选题单 · 概念扩展（选题单编辑在电脑端卷轴工坊）");
    }
    h + 10.0
}

// ============================================================================
// 详情七段（滚动）
// ============================================================================

fn related_echo_count(st: &AppState, qt: &RemoteQuestionType) -> usize {
    let items: Vec<RemoteEchoItem> = if st.remote.is_ready() {
        st.remote
            .data
            .as_ref()
            .map(|d| remote::parse_echo_items(&d.echo_items))
            .unwrap_or_default()
    } else {
        vec![demo::echo_item()]
    };
    items
        .iter()
        .filter(|it| it.status != "dropped" && qt.typical_question_ids.contains(&it.question_id))
        .count()
}

/// 详情页上半部：返回栏 + 状态胶囊；按在线/离线/加载/错误分派。
fn draw_detail(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    crate::pages::status_bar(&p, c);
    if crate::pages::top_bar(ui, c, &p, "题型卡 · 详情", None, false) {
        st.library_close();
        return;
    }
    let online = st.remote.is_ready();
    let demo_mode = !online;

    if online {
        if st.library.detail_loading {
            widgets::spinner(&p, c.pt(195.0, 300.0), c.px(20.0), c.px(3.0), st.time, SKY);
            text(
                &p,
                c.pt(195.0, 344.0),
                Align2::CENTER_CENTER,
                "正在加载题型卡详情…",
                c.px(13.0),
                MUTED,
            );
            return;
        }
        if let Some(err) = st.library.detail_error.clone() {
            let card = c.rect(20.0, 200.0, 350.0, 200.0);
            widgets::card(&p, card, 18.0, with_alpha(PANEL, 230), Some(LINE));
            text(
                &p,
                c.pt(195.0, 236.0),
                Align2::CENTER_CENTER,
                "题型卡详情加载失败",
                c.px(15.0),
                INK,
            );
            crate::pages::para_centered(
                &p,
                c,
                195.0,
                258.0,
                300.0,
                &clip_chars(&err, 80),
                10.5,
                WARN,
                17.0,
            );
            text(
                &p,
                c.pt(195.0, 306.0),
                Align2::CENTER_CENTER,
                "连接保持 · 仅本次详情请求失败（脱敏错误）",
                c.px(9.5),
                MUTED,
            );
            let retry = widgets::button(
                ui,
                c.rect(88.0, 336.0, 100.0, 36.0),
                "重试",
                ButtonKind::Primary,
                st.reduce_motion,
                true,
            );
            let back = widgets::button(
                ui,
                c.rect(202.0, 336.0, 100.0, 36.0),
                "返回列表",
                ButtonKind::Ghost,
                st.reduce_motion,
                true,
            );
            if retry.clicked() {
                st.library_retry_detail();
            }
            if back.clicked() {
                st.library_close();
            }
            return;
        }
    }

    let qt = if demo_mode {
        let id = st.library.open_id.clone().unwrap_or_default();
        let Some(found) = demo::question_types().into_iter().find(|q| q.id == id) else {
            st.library_close();
            return;
        };
        found
    } else {
        let Some(detail) = st.library.detail.clone() else {
            st.library_close();
            return;
        };
        detail
    };

    // 顶栏右侧状态胶囊：已通过 · v2
    let status_label = format!("{} · v{}", crate::pages::status_zh(&qt.status), qt.version);
    let sw = crate::pages::pill_w(&status_label, 10.0, 22.0);
    let sf = status_fg(&qt.status);
    widgets::pill(
        &p,
        c.rect(374.0 - sw, 42.0, sw, 24.0),
        &status_label,
        sf,
        with_alpha(sf, 26),
        Some(with_alpha(sf, 112)),
        c.px(10.0),
    );

    // 滚动区域（拖动 / 滚轮）
    let view = c.rect(0.0, 80.0, 390.0, 668.0);
    let scroll_resp = ui.interact(view, ui.scope_id().with("lib-detail-scroll"), Sense::drag());
    if scroll_resp.dragged() {
        st.library.detail_scroll -= scroll_resp.drag_delta().y / c.scale;
    }
    let hovered = ui
        .input(|i| i.pointer.hover_pos())
        .is_some_and(|pos| view.contains(pos));
    if hovered {
        let delta = ui.input(|i| i.smooth_scroll_delta.y);
        if delta.abs() > 0.01 {
            st.library.detail_scroll -= delta / c.scale;
        }
    }
    st.library.detail_scroll = st.library.detail_scroll.max(0.0);

    // 内容（裁剪到滚动区域；只读）
    let cp = ui.painter().with_clip_rect(view);
    let scroll = st.library.detail_scroll;
    let total = draw_detail_content(&cp, c, st, &qt, scroll);
    let visible_h = 668.0;
    let max_scroll = (total - visible_h).max(0.0);
    if st.library.detail_scroll > max_scroll {
        st.library.detail_scroll = max_scroll;
    }
    if max_scroll > 0.0 {
        // 细滚动条（右侧）：提示「可以上下拖动 / 滚轮查看」。
        let track_y = 92.0;
        let track_h = 640.0;
        p.rect_filled(
            c.rect(383.0, track_y, 2.5, track_h),
            theme::cr(1.2),
            with_alpha(LINE, 150),
        );
        let thumb_h = (track_h * (visible_h / total)).max(26.0);
        let off = (st.library.detail_scroll / max_scroll) * (track_h - thumb_h);
        p.rect_filled(
            c.rect(383.0, track_y + off, 2.5, thumb_h),
            theme::cr(1.2),
            with_alpha(SKY, 170),
        );
    }

    // 底部固定操作条（不随内容滚动）
    p.line_segment(
        [c.pt(14.0, 752.0), c.pt(376.0, 752.0)],
        egui::Stroke::new(1.0, with_alpha(LINE, 170)),
    );
    let add = widgets::button(
        ui,
        c.rect(14.0, 760.0, 108.0, 34.0),
        "加入选题单",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let notes = widgets::button(
        ui,
        c.rect(128.0, 760.0, 108.0, 34.0),
        "看我的笔记",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let ask = widgets::button(
        ui,
        c.rect(242.0, 760.0, 128.0, 34.0),
        "就这个问",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    if add.clicked() {
        st.toast
            .show("加入选题单 · 概念扩展（选题单编辑在电脑端卷轴工坊）");
    }
    if notes.clicked() {
        st.goto(Screen::Notes);
    }
    if ask.clicked() {
        st.paimon_input = format!("就这个问：{} 的题眼是什么？", qt.name);
        st.goto(Screen::Paimon);
    }
    text(
        &p,
        c.pt(374.0, 811.0),
        Align2::RIGHT_CENTER,
        "组卷 · 概念扩展 ｜ 关联展示为本地概念扩展",
        c.px(8.8),
        DIM,
    );
}

/// 详情七段内容（`scroll` 为逻辑滚动偏移）；返回内容总高。只读绘制。
fn draw_detail_content(
    p: &Painter,
    c: &Canvas,
    st: &AppState,
    qt: &RemoteQuestionType,
    scroll: f32,
) -> f32 {
    let ix = 24.0;
    let iw = 342.0;
    let top = 84.0 - scroll;
    let mut y = top;

    // ---- 头部卡：标题 + ID + chips + 底行 ----
    let chips: Vec<String> = {
        let mut v = vec![crate::pages::subject_zh(&qt.subject).to_owned()];
        for k in qt.knowledge_points.iter().take(2) {
            v.push(clip_chars(k, 8));
        }
        for m in qt.thinking_methods.iter().take(2) {
            v.push(clip_chars(m, 8));
        }
        v.truncate(4);
        v
    };
    let head_h = 98.0;
    widgets::card(
        p,
        c.rect(14.0, y, 362.0, head_h),
        14.0,
        with_alpha(PANEL, 232),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 24.0),
        Align2::LEFT_CENTER,
        clip_chars(&qt.name, 22),
        c.px(17.0),
        INK,
    );
    widgets::text_mono(
        p,
        c.pt(366.0, y + 24.0),
        Align2::RIGHT_CENTER,
        clip_chars(&qt.id, 16),
        c.px(9.0),
        DIM,
    );
    let mut cx = ix;
    for ch in &chips {
        static_chip(
            p,
            c,
            &mut cx,
            y + 40.0,
            ch,
            INK2,
            with_alpha(PANEL2, 200),
            LINE_STRONG,
            9.5,
        );
    }
    text(
        p,
        c.pt(ix, y + 82.0),
        Align2::LEFT_CENTER,
        format!(
            "{} · 考频 {} · 适用 {}",
            diff_brief(qt),
            crate::pages::freq_zh(&qt.exam_frequency),
            clip_chars(&forms_label_zh(qt), 12)
        ),
        c.px(9.5),
        MUTED,
    );
    if qt.ai_generated {
        let lab = format!("AI 生成 · 依据 {} 题", qt.typical_question_ids.len());
        let w = crate::pages::pill_w(&lab, 9.0, 16.0);
        widgets::pill(
            p,
            c.rect(366.0 - w, y + 71.0, w, 21.0),
            &lab,
            VIOLET,
            with_alpha(VIOLET, 22),
            Some(with_alpha(VIOLET, 100)),
            c.px(9.0),
        );
    } else {
        let lab = format!("依据 {} 题", qt.typical_question_ids.len());
        let w = crate::pages::pill_w(&lab, 9.0, 16.0);
        widgets::pill(
            p,
            c.rect(366.0 - w, y + 71.0, w, 21.0),
            &lab,
            MUTED,
            PANEL2,
            Some(LINE),
            c.px(9.0),
        );
    }
    y += head_h + 5.0;

    // 段落卡：标题行 24 高 + 内容 + 8 底部内边距
    let card_w = 362.0;

    // ---- ① 基本信息 ----
    let src = if qt.sources.is_empty() {
        "—".to_owned()
    } else {
        qt.sources.join("；")
    };
    let basic = format!(
        "ID：{} · 学科：{} · 来源：{} · 状态：{}（只读）· 版本 v{} · 创建 {} · 更新 {}",
        qt.id,
        crate::pages::subject_zh(&qt.subject),
        src,
        crate::pages::status_zh(&qt.status),
        qt.version,
        date_only(&qt.created_at),
        date_only(&qt.updated_at)
    );
    let bh = text_h(p, c, &basic, 11.0, 17.0, iw);
    let ch = 24.0 + bh + 8.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "① 基本信息",
        c.px(10.5),
        SKY,
    );
    crate::pages::para(p, c, ix, y + 24.0, iw, &basic, 11.0, INK2, 17.0);
    y += ch + 5.0;

    // ---- ② 题眼信号 ----
    let sig_text = if qt.question_signals.is_empty() {
        "—".to_owned()
    } else {
        qt.question_signals.join("；")
    };
    let bh = text_h(p, c, &sig_text, 11.0, 17.0, iw);
    let ch = 24.0 + bh + 8.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "② 题眼信号",
        c.px(10.5),
        SKY,
    );
    crate::pages::para(p, c, ix, y + 24.0, iw, &sig_text, 11.0, INK2, 17.0);
    y += ch + 5.0;

    // ---- ③ 相似点（五子字段；空显示「—」） ----
    let show = |s: &str| -> String {
        if s.is_empty() {
            "—".to_owned()
        } else {
            s.to_owned()
        }
    };
    let traps = if qt.common_traps.is_empty() {
        "—".to_owned()
    } else {
        qt.common_traps.join("；")
    };
    let sim_rows: [(&str, String); 5] = [
        ("题干结构", show(&qt.stem_structure)),
        ("已知所求", show(&qt.known_asked)),
        ("关键条件", show(&qt.key_conditions)),
        ("设问方式", show(&qt.asking_style)),
        ("常见陷阱", traps),
    ];
    let mut body_h = 0.0;
    for (label, val) in &sim_rows {
        let line = format!("· {label}：{val}");
        body_h += text_h(p, c, &line, 11.0, 17.0, iw) + 2.0;
    }
    let ch = 24.0 + body_h + 6.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "③ 相似点",
        c.px(10.5),
        SKY,
    );
    let mut ry = y + 24.0;
    for (label, val) in &sim_rows {
        let line = format!("· {label}：{val}");
        let h = crate::pages::para(p, c, ix, ry, iw, &line, 11.0, INK2, 17.0);
        ry += h + 2.0;
    }
    y += ch + 5.0;

    // ---- ④ 做题流程 ----
    let mut flow_h = 0.0;
    for stp in &qt.solution_flow {
        let action = format!("{}. {}", stp.step, stp.action);
        flow_h += text_h(p, c, &action, 11.5, 17.0, iw);
        if !stp.basis.is_empty() {
            let basis = format!("依据：{}", stp.basis);
            flow_h += text_h(p, c, &basis, 10.0, 15.0, iw);
        }
        if let Some(pit) = &stp.pitfall
            && !pit.is_empty()
        {
            let pit = format!("易错：{pit}");
            flow_h += text_h(p, c, &pit, 10.0, 15.0, iw);
        }
        flow_h += 3.0;
    }
    if qt.solution_flow.is_empty() {
        flow_h = 17.0;
    }
    let ch = 24.0 + flow_h + 6.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "④ 做题流程",
        c.px(10.5),
        SKY,
    );
    let mut ry = y + 24.0;
    if qt.solution_flow.is_empty() {
        crate::pages::para(p, c, ix, ry, iw, "—", 11.0, INK2, 17.0);
    }
    for stp in &qt.solution_flow {
        let action = format!("{}. {}", stp.step, stp.action);
        ry += crate::pages::para(p, c, ix, ry, iw, &action, 11.5, INK, 17.0);
        if !stp.basis.is_empty() {
            let basis = format!("依据：{}", stp.basis);
            ry += crate::pages::para(p, c, ix, ry, iw, &basis, 10.0, MUTED, 15.0);
        }
        if let Some(pit) = &stp.pitfall
            && !pit.is_empty()
        {
            let pit = format!("易错：{pit}");
            ry += crate::pages::para(p, c, ix, ry, iw, &pit, 10.0, WARN, 15.0);
        }
        ry += 3.0;
    }
    y += ch + 5.0;

    // ---- ⑤ 易错与规范 ----
    let mistakes = if qt.common_mistakes.is_empty() {
        "—".to_owned()
    } else {
        qt.common_mistakes.join("；")
    };
    let norms = if qt.normative_requirements.is_empty() {
        "—".to_owned()
    } else {
        qt.normative_requirements.join("；")
    };
    let line1 = format!("常见错误：{mistakes}");
    let line2 = format!("规范要求：{norms}");
    let bh = text_h(p, c, &line1, 11.0, 17.0, iw) + 3.0 + text_h(p, c, &line2, 11.0, 17.0, iw);
    let ch = 24.0 + bh + 8.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "⑤ 易错与规范",
        c.px(10.5),
        SKY,
    );
    let h1 = crate::pages::para(p, c, ix, y + 24.0, iw, &line1, 11.0, INK2, 17.0);
    crate::pages::para(p, c, ix, y + 24.0 + h1 + 3.0, iw, &line2, 11.0, INK2, 17.0);
    y += ch + 5.0;

    // ---- ⑥ 典型例题与变式 ----
    let typ_lines: Vec<String> = if qt.typical_question_ids.is_empty() {
        vec!["—（暂无典型题）".to_owned()]
    } else {
        qt.typical_question_ids
            .iter()
            .take(8)
            .enumerate()
            .map(|(i, id)| format!("例 {} · {}", i + 1, id))
            .collect()
    };
    let extra = qt.typical_question_ids.len().saturating_sub(8);
    let bh = typ_lines.len() as f32 * 18.0 + if extra > 0 { 16.0 } else { 0.0 };
    let ch = 24.0 + bh + 8.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "⑥ 典型例题与变式",
        c.px(10.5),
        SKY,
    );
    let mut ry = y + 24.0;
    for line in &typ_lines {
        text(
            p,
            c.pt(ix, ry + 9.0),
            Align2::LEFT_CENTER,
            line,
            c.px(11.0),
            INK2,
        );
        ry += 18.0;
    }
    if extra > 0 {
        text(
            p,
            c.pt(ix, ry + 8.0),
            Align2::LEFT_CENTER,
            format!("另有 {extra} 道典型题（仅显示前 8 道）"),
            c.px(9.0),
            DIM,
        );
    }
    y += ch + 5.0;

    // ---- ⑦ 我的关联（本地概念扩展） ----
    let echo_n = related_echo_count(st, qt);
    let rel_line = format!("回响中 {echo_n} 题 · 掌握度 — · 我的笔记 —");
    let rel_note = "本地关联 · 概念扩展：服务端未提供题型卡与个人回响 / 笔记 / 掌握度的关联；掌握度与笔记数暂无数据。";
    let bh = 17.0 + 3.0 + text_h(p, c, rel_note, 9.5, 15.0, iw) + 18.0;
    let ch = 24.0 + bh + 8.0;
    widgets::card(
        p,
        c.rect(14.0, y, card_w, ch),
        11.0,
        with_alpha(PANEL2, 228),
        Some(LINE),
    );
    text(
        p,
        c.pt(ix, y + 12.0),
        Align2::LEFT_CENTER,
        "⑦ 我的关联",
        c.px(10.5),
        SKY,
    );
    text(
        p,
        c.pt(ix, y + 24.0 + 8.0),
        Align2::LEFT_CENTER,
        &rel_line,
        c.px(11.0),
        INK2,
    );
    let lab = "个人数据 · 概念扩展";
    let lw = crate::pages::pill_w(lab, 8.5, 14.0);
    widgets::pill(
        p,
        c.rect(366.0 - lw, y + 24.0 - 2.0, lw, 19.0),
        lab,
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(8.5),
    );
    crate::pages::para(p, c, ix, y + 24.0 + 20.0, iw, rel_note, 9.5, DIM, 15.0);
    y += ch + 10.0;

    y - top
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demo_question_types_have_three_complete_cards() {
        let cards = demo::question_types();
        assert_eq!(cards.len(), 3);
        assert_eq!(cards[0].id, "qt_demo01");
        assert_eq!(cards[0].name, "碰撞中的动量守恒");
        assert_eq!(cards[0].status, "approved");
        assert_eq!(cards[0].version, 2);
        assert!(cards[0].ai_generated);
        assert!(!cards[0].solution_flow.is_empty());
        assert!(!cards[0].common_mistakes.is_empty());
        assert!(!cards[0].typical_question_ids.is_empty());
        assert_eq!(cards[2].status, "draft");
        for qt in &cards {
            assert!(!qt.id.is_empty());
            assert!(!qt.name.is_empty());
            assert_eq!(qt.subject, "physics");
            assert!(!qt.thinking_methods.is_empty());
            assert!(!qt.question_signals.is_empty());
        }
    }

    #[test]
    fn status_and_difficulty_labels_are_chinese() {
        assert_eq!(crate::pages::status_zh("approved"), "已通过");
        assert_eq!(crate::pages::status_zh("draft"), "草稿");
        assert_eq!(crate::pages::status_zh("pending_review"), "待审");
        assert_eq!(crate::pages::difficulty_zh("basic"), "基础");
        assert_eq!(crate::pages::difficulty_zh("medium"), "中档");
        assert_eq!(
            crate::pages::difficulty_zh("qiangji_reference"),
            "强基·清北参考"
        );
        assert_eq!(crate::pages::freq_zh("high"), "高");
        assert_eq!(crate::pages::subject_zh("physics"), "物理");
        assert_eq!(date_only("2027-01-01T00:00:00Z"), "2027-01-01");
        assert_eq!(date_only(""), "—");
    }

    #[test]
    fn diff_brief_formats_range_and_single() {
        let mut qt = RemoteQuestionType::default();
        assert_eq!(diff_brief(&qt), "难度 —");
        qt.difficulty_min = "basic".to_owned();
        qt.difficulty_max = "basic".to_owned();
        assert_eq!(diff_brief(&qt), "难度 基础");
        qt.difficulty_max = "medium".to_owned();
        assert_eq!(diff_brief(&qt), "难度 基础–中档");
        qt.difficulty_min.clear();
        assert_eq!(diff_brief(&qt), "难度 中档");
    }
}
