//! M-13 卷轴工坊 · 选题单只读（P2）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m13.png`（代表态：8 题 / 46 分 / 35′ 只读清单）
//! 与 `mobile-m13-empty.png`（关键状态：空选题单）：
//! 顶栏「卷轴工坊 · 选题单」+「只读」胶囊；摘要卡（草稿胶囊 + 选题单 ID + 标题 + 副行 +
//! 题量 / 总分 / 限时三统计 + 版式胶囊）；「只读清单 · N 题（顺序即卷面顺序）」+ 分值合计；
//! 清单行（序号 / 题型 / 题干 / 分值 · 难度 / 右侧标记）；口径说明；底部固定条
//! 「调整顺序与版式请在电脑端」+ 置灰「打印 · 概念扩展」。
//!
//! **数据口径**：
//! - 在线：`GET /selection-sheets`（列表，`RemoteData.sheets`）+ `GET /selection-sheets/{id}`（详情，
//!   含 `items` 与题目摘要，顺序即卷面顺序）。列表 / 详情都在连接线程里拉，过期响应按 `open_id` 丢弃。
//!   服务端选题单**没有**限时、版式、原错题 / 拓展标记字段：真实分支「限时」显示「—」，
//!   版式胶囊只列难度分布（由条目统计）与「版式 · 请在电脑端」，不编造版式；右侧标记显示「—」。
//! - 离线：自编演示 `sheet_demo01`「动量守恒 · 周末小卷」8 题 46 分 35′（与效果图一致）；
//!   `Q1_SHEET_PRESET=empty` 或在线真实空列表 / 空条目 → 空态（`mobile-m13-empty.png`）。
//! - 只读：手机端不调整顺序与版式、不打印（「打印 · 概念扩展」置灰；打印机硬件 2027-01-25 后开工）。

use egui::{Align2, Color32, Painter, Sense, Stroke, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::pages;
use crate::remote;
use crate::state::{AppState, Screen};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, LINE_STRONG, MUTED, PANEL, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 演示选题单清单行（题型, 题干, 「分值 · 难度」, 右侧标记）。
const DEMO_ROWS: [(&str, &str, &str, &str); 8] = [
    ("选择题", "动量变化量（矢量方向）", "3 分 · 基础", ""),
    ("选择题", "碰撞中的动量守恒", "3 分 · 基础", ""),
    ("实验题", "验证动量守恒（气垫导轨）", "6 分 · 中档", ""),
    ("解答题", "滑块与弹簧（原错题）", "8 分 · 中档", "原错题"),
    ("解答题", "碰撞与能量损失", "8 分 · 中档", ""),
    ("解答题", "板块模型中的相对位移", "6 分 · 中档", ""),
    ("解答题", "反冲：火箭的速度", "6 分 · 中档", ""),
    ("解答题", "压轴选做：多次碰撞", "6 分 · 拓展", "拓展"),
];

/// 演示版式胶囊（前 3 个一行、难度一行）。
const DEMO_LAYOUTS: [&str; 4] = [
    "A4 · 双栏",
    "空白版",
    "答案另附",
    "难度 基础 2 / 中档 5 / 拓展 1",
];

/// 演示选题单 ID / 标题 / 副行 / 限时。
const DEMO_ID: &str = "sheet_demo01";
const DEMO_TITLE: &str = "动量守恒 · 周末小卷";
const DEMO_META: &str = "物理 · 选必一 第一章 · 自编示例 · 组卷只读";
const DEMO_LIMIT: &str = "35′";

/// 清单行高（逻辑像素）。
const ROW_H: f32 = 50.0;
/// 清单可视区高度。
const LIST_H: f32 = 418.0;

/// 一行的展示数据（演示与真实统一）。
struct RowView {
    no: String,
    form: String,
    title: String,
    meta: String,
    tag: String,
    tag_warn: bool,
}

/// 页面展示模型（由 [`build_view`] 从在线真实详情或离线演示生成）。
struct SheetView {
    is_real: bool,
    is_demo: bool,
    id: String,
    title: String,
    status_label: &'static str,
    meta: String,
    count: u32,
    total_score: String,
    limit: String,
    layouts: Vec<String>,
    rows: Vec<RowView>,
    total_line: String,
}

/// 题型中文长名（效果图用「选择题 / 填空题 / 解答题 / 实验题」）。
fn form_long(s: &str) -> String {
    match s {
        "" => "—".to_owned(),
        "choice" => "选择题".to_owned(),
        "fill_blank" => "填空题".to_owned(),
        "solution" => "解答题".to_owned(),
        "experiment" => "实验题".to_owned(),
        other => other.to_owned(),
    }
}

/// 选题单状态中文名。
fn sheet_status_zh(s: &str) -> &'static str {
    match s {
        "draft" => "草稿",
        "assembled" => "已组卷",
        "archived" => "已归档",
        _ => "—",
    }
}

/// 在线：把真实选题单详情转成展示模型。
fn view_from_real(d: &remote::RemoteSheetDetail) -> SheetView {
    let subject = d
        .items
        .iter()
        .map(|it| it.subject.as_str())
        .find(|s| !s.is_empty())
        .unwrap_or("");
    let subj = if subject.is_empty() {
        "—".to_owned()
    } else {
        pages::subject_zh(subject).to_owned()
    };
    let rows: Vec<RowView> = d
        .items
        .iter()
        .enumerate()
        .map(|(i, it)| {
            let no = if it.order == 0 {
                (i + 1) as u32
            } else {
                it.order
            };
            RowView {
                no: format!("{no:02}"),
                form: form_long(&it.form),
                title: if it.stem.is_empty() {
                    format!("（题干未提供 · {}）", clip_chars(&it.question_id, 16))
                } else {
                    it.stem.clone()
                },
                meta: format!(
                    "{} 分 · {}",
                    remote::fmt_score(it.estimated_score),
                    pages::difficulty_zh(&it.difficulty)
                ),
                tag: "—".to_owned(),
                tag_warn: false,
            }
        })
        .collect();
    let mut layouts: Vec<String> = Vec::new();
    let counts = d.difficulty_counts();
    if counts.is_empty() {
        layouts.push("难度 —".to_owned());
    } else {
        let mut s = String::from("难度 ");
        for (i, (diff, n)) in counts.iter().enumerate() {
            if i > 0 {
                s.push_str(" / ");
            }
            s.push_str(pages::difficulty_zh(diff));
            s.push(' ');
            s.push_str(&n.to_string());
        }
        layouts.push(s);
    }
    layouts.push("版式 · 请在电脑端".to_owned());
    let total = remote::fmt_score(d.total_score());
    SheetView {
        is_real: true,
        is_demo: false,
        id: d.id.clone(),
        title: d.title.clone(),
        status_label: sheet_status_zh(&d.status),
        meta: format!("{subj} · 真实选题单（只读）· 组卷只读"),
        count: d.items.len() as u32,
        total_score: total.clone(),
        limit: "—".to_owned(),
        layouts,
        rows,
        total_line: format!("分值合计 {total}"),
    }
}

/// 离线：演示选题单展示模型（8 题 46 分 35′）。
fn view_demo() -> SheetView {
    let rows: Vec<RowView> = DEMO_ROWS
        .iter()
        .enumerate()
        .map(|(i, (form, title, meta, tag))| RowView {
            no: format!("{:02}", i + 1),
            form: (*form).to_owned(),
            title: (*title).to_owned(),
            meta: (*meta).to_owned(),
            tag: if tag.is_empty() {
                "—".to_owned()
            } else {
                (*tag).to_owned()
            },
            tag_warn: *tag == "原错题",
        })
        .collect();
    SheetView {
        is_real: false,
        is_demo: true,
        id: DEMO_ID.to_owned(),
        title: DEMO_TITLE.to_owned(),
        status_label: "草稿",
        meta: DEMO_META.to_owned(),
        count: 8,
        total_score: "46".to_owned(),
        limit: DEMO_LIMIT.to_owned(),
        layouts: DEMO_LAYOUTS.iter().map(|s| (*s).to_owned()).collect(),
        rows,
        total_line: "分值合计 46".to_owned(),
    }
}

/// 当前页应展示的模型（在线真实详情优先；否则演示）。
fn build_view(st: &AppState) -> SheetView {
    if st.remote.is_ready()
        && let Some(d) = st.sheet.detail.as_ref()
    {
        return view_from_real(d);
    }
    view_demo()
}

/// 虚线圆（`dash` / `gap` 为逻辑像素）。
fn dashed_circle(p: &Painter, c: &Canvas, center: egui::Pos2, r: f32, stroke: Stroke) {
    let mut pts: Vec<egui::Pos2> = (0..28)
        .map(|i| {
            let a = i as f32 / 28.0 * std::f32::consts::TAU;
            egui::pos2(center.x + r * a.cos(), center.y + r * a.sin())
        })
        .collect();
    if let Some(first) = pts.first().copied() {
        pts.push(first);
    }
    p.extend(egui::Shape::dashed_line(&pts, stroke, c.px(2.6), c.px(2.2)));
}

/// 虚线矩形（四条边，低 alpha 细描边）。
fn dashed_rect(p: &Painter, c: &Canvas, rect: egui::Rect, stroke: Stroke) {
    let a = rect.left_top();
    let b = rect.right_top();
    let d = rect.right_bottom();
    let e = rect.left_bottom();
    for (s, t) in [(a, b), (b, d), (d, e), (e, a)] {
        p.extend(egui::Shape::dashed_line(
            &[s, t],
            stroke,
            c.px(3.0),
            c.px(2.6),
        ));
    }
}

/// 绘制 M-13。
pub fn draw_sheet(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(ui, c, &p, "卷轴工坊 · 选题单", Some("只读"), false) {
        st.back();
        return;
    }

    let online = st.remote.is_ready();
    if online {
        let loaded = st.remote.data.as_ref().is_some_and(|d| d.sheets_loaded);
        if !loaded {
            if st.sheet.list_loading {
                draw_hint(ui, c, &p, "正在加载选题单…", None, false);
            } else if let Some(err) = st.sheet.list_error.clone() {
                if draw_hint(ui, c, &p, "选题单列表加载失败", Some(&err), true) {
                    st.sheet_reload();
                }
            } else {
                draw_hint(ui, c, &p, "正在加载选题单…", None, false);
            }
            return;
        }
        if st.sheet_count() == 0 {
            draw_empty(ui, c, st, &p);
            return;
        }
        if st.sheet.detail.is_none() {
            if let Some(err) = st.sheet.error.clone() {
                if draw_hint(ui, c, &p, "选题单详情加载失败", Some(&err), true) {
                    st.sheet_retry_detail();
                }
            } else {
                draw_hint(ui, c, &p, "正在加载选题单详情…", None, false);
            }
            return;
        }
    } else if st.sheet.demo_empty {
        draw_empty(ui, c, st, &p);
        return;
    }

    let view = build_view(st);
    if view.rows.is_empty() {
        draw_empty(ui, c, st, &p);
        return;
    }
    draw_detail(ui, c, st, &p, &view, online);
}

/// 加载 / 失败提示卡；`show_retry=true` 时带「重试」按钮并返回是否点击。
fn draw_hint(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    title: &str,
    err: Option<&str>,
    show_retry: bool,
) -> bool {
    let card = c.rect(16.0, 96.0, 358.0, 118.0);
    widgets::card(p, card, 16.0, with_alpha(PANEL, 232), Some(LINE));
    text(
        p,
        c.pt(195.0, 128.0),
        Align2::CENTER_CENTER,
        title,
        c.px(14.0),
        INK,
    );
    if let Some(e) = err {
        pages::para_centered(p, c, 195.0, 148.0, 320.0, e, 11.0, MUTED, 17.0);
    }
    if show_retry {
        return widgets::button(
            ui,
            c.rect(140.0, 172.0, 110.0, 32.0),
            "重试",
            ButtonKind::GoldOutline,
            false,
            true,
        )
        .clicked();
    }
    false
}

/// 空态（`mobile-m13-empty.png`）：星座线稿 + 虚线空卡 + 「空选题单时仍可做的事」+ 底部条。
fn draw_empty(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter) {
    // 星座线稿（viewBox 260×118 → 逻辑 230×104，居中 x0=80 y0=90）。
    let s = 230.0 / 260.0;
    let x0 = 80.0;
    let y0 = 90.0;
    let m = |u: f32, v: f32| c.pt(x0 + u * s, y0 + v * s);
    let e1 = Stroke::new(1.0, with_alpha(SKY, 95));
    p.line_segment([m(48.0, 84.0), m(104.0, 46.0)], e1);
    p.line_segment([m(158.0, 68.0), m(212.0, 34.0)], e1);
    p.line_segment(
        [m(104.0, 46.0), m(158.0, 68.0)],
        Stroke::new(1.2, with_alpha(GOLD, 150)),
    );
    p.circle_filled(m(48.0, 84.0), c.px(3.6), SKY);
    p.circle_filled(m(104.0, 46.0), c.px(3.6), GOLD);
    p.circle_filled(m(158.0, 68.0), c.px(3.6), SKY);
    dashed_circle(p, c, m(212.0, 34.0), 7.0 * s, Stroke::new(1.2, GOLD));
    text(
        p,
        c.pt(x0 + 212.0 * s, y0 + 62.0 * s),
        Align2::CENTER_CENTER,
        "下一张卷子",
        c.px(10.0),
        MUTED,
    );
    text(
        p,
        c.pt(x0 + 130.0 * s, y0 + 108.0 * s),
        Align2::CENTER_CENTER,
        "还没有选题单 · 从一道题开始",
        c.px(10.0),
        DIM,
    );

    // 虚线空卡。
    let empty = c.rect(16.0, 204.0, 358.0, 152.0);
    dashed_rect(p, c, empty, Stroke::new(1.0, with_alpha(LINE_STRONG, 150)));
    text(
        p,
        c.pt(195.0, 232.0),
        Align2::CENTER_CENTER,
        "这张选题单还是空的",
        c.px(16.0),
        INK,
    );
    pages::para_centered(
        p,
        c,
        195.0,
        252.0,
        300.0,
        "在万卷库或题库里点「加入选题单」，或到电脑端卷轴工坊拖拽调序、设版式。",
        12.0,
        MUTED,
        19.0,
    );
    let b1 = widgets::button(
        ui,
        c.rect(74.0, 310.0, 126.0, 36.0),
        "去万卷库挑题",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    let b2 = widgets::button(
        ui,
        c.rect(208.0, 310.0, 108.0, 36.0),
        "回今日任务",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if b1.clicked() {
        st.goto(Screen::Library);
    }
    if b2.clicked() {
        st.goto(Screen::Home);
    }

    // 「空选题单时仍可做的事」。
    let card = c.rect(16.0, 370.0, 358.0, 126.0);
    widgets::card(p, card, 16.0, with_alpha(PANEL, 232), Some(LINE));
    text(
        p,
        c.pt(28.0, 392.0),
        Align2::LEFT_CENTER,
        "空选题单时仍可做的事",
        c.px(10.5),
        MUTED,
    );
    widgets::pill(
        p,
        c.rect(322.0, 382.0, 40.0, 21.0),
        "只读",
        INK2,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
    pages::para(
        p,
        c,
        28.0,
        420.0,
        206.0,
        "在电脑端新建选题单 / 调整顺序与版式",
        11.0,
        INK2,
        16.0,
    );
    let _ = widgets::button(
        ui,
        c.rect(240.0, 414.0, 122.0, 26.0),
        "新建 · 请在电脑端",
        ButtonKind::Ghost,
        st.reduce_motion,
        false,
    );
    pages::para(
        p,
        c,
        28.0,
        452.0,
        214.0,
        "打印入口本轮不做（打印机 2027-01-25 后开工）",
        11.0,
        INK2,
        15.5,
    );
    let _ = widgets::button(
        ui,
        c.rect(258.0, 450.0, 104.0, 26.0),
        "打印 · 概念扩展",
        ButtonKind::Ghost,
        st.reduce_motion,
        false,
    );

    text(
        p,
        c.pt(18.0, 516.0),
        Align2::LEFT_CENTER,
        "空态不写「敬请期待」；没有的东西就写现状与下一步去哪做。",
        c.px(10.5),
        DIM,
    );

    bottom_bar(ui, c, p, st);
}

/// 底部固定条：「调整顺序与版式请在电脑端」+ 置灰「打印 · 概念扩展」。
fn bottom_bar(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let bar = c.rect(0.0, 798.0, 390.0, 46.0);
    p.rect_filled(bar, 0.0, Color32::from_rgb(7, 14, 34));
    p.line_segment(
        [c.pt(0.0, 798.0), c.pt(390.0, 798.0)],
        Stroke::new(1.0, LINE),
    );
    text(
        p,
        c.pt(18.0, 821.0),
        Align2::LEFT_CENTER,
        "调整顺序与版式请在电脑端",
        c.px(11.5),
        INK2,
    );
    let _ = widgets::button(
        ui,
        c.rect(252.0, 803.0, 122.0, 36.0),
        "打印 · 概念扩展",
        ButtonKind::Ghost,
        st.reduce_motion,
        false,
    );
}

/// 详情页（有题）：摘要卡 + 只读清单 + 口径说明 + 底部条。
fn draw_detail(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    p: &Painter,
    view: &SheetView,
    online: bool,
) {
    // ---- 摘要卡（高度按版式胶囊行数动态：演示 2 行 = 206）----
    let pill_rows = if view.layouts.len() >= 2 { 2.0 } else { 1.0 };
    let card_h = 150.0 + pill_rows * 28.0 + 4.0;
    let top = 72.0;
    widgets::card(
        p,
        c.rect(16.0, top, 358.0, card_h),
        16.0,
        with_alpha(PANEL, 232),
        Some(LINE),
    );

    // 草稿 / 已组卷 / 已归档胶囊（金 = 草稿；其余 plain）。
    let (s_fg, s_bg, s_bd) = if view.is_demo || view.status_label == "草稿" {
        (GOLD, with_alpha(GOLD, 24), Some(with_alpha(GOLD, 110)))
    } else {
        (INK2, PANEL2, Some(LINE))
    };
    let sw = pages::pill_w(view.status_label, 10.0, 22.0);
    widgets::pill(
        p,
        c.rect(28.0, top + 10.0, sw, 22.0),
        view.status_label,
        s_fg,
        s_bg,
        s_bd,
        c.px(10.0),
    );

    // 右上：单张 → 选题单 ID；多张（在线切换态）→ ‹ 1/N ›。
    let multi = online && st.sheet_count() > 1;
    if multi {
        let n = st.sheet_count();
        let idx = st.sheet.selected.min(n - 1);
        let prev = pages::text_action(
            ui,
            c,
            p,
            c.rect(292.0, top + 10.0, 20.0, 22.0),
            "‹",
            12.0,
            SKY,
            1,
            idx > 0,
            ("sheet-prev", 0),
        );
        widgets::text_mono(
            p,
            c.pt(331.0, top + 21.0),
            Align2::CENTER_CENTER,
            format!("{} / {n}", idx + 1),
            c.px(10.0),
            INK2,
        );
        let next = pages::text_action(
            ui,
            c,
            p,
            c.rect(342.0, top + 10.0, 20.0, 22.0),
            "›",
            12.0,
            SKY,
            1,
            idx + 1 < n,
            ("sheet-next", 0),
        );
        if prev && idx > 0 {
            st.sheet_select(idx - 1);
        }
        if next && idx + 1 < n {
            st.sheet_select(idx + 1);
        }
    } else {
        widgets::text_mono(
            p,
            c.pt(362.0, top + 21.0),
            Align2::RIGHT_CENTER,
            clip_chars(&view.id, 18),
            c.px(10.5),
            INK2,
        );
    }

    // 标题（衬线感 17px）+ 副行。
    text(
        p,
        c.pt(28.0, top + 48.0),
        Align2::LEFT_CENTER,
        clip_chars(&view.title, 20),
        c.px(17.0),
        INK,
    );
    text(
        p,
        c.pt(28.0, top + 68.0),
        Align2::LEFT_CENTER,
        clip_chars(&view.meta, 30),
        c.px(11.5),
        MUTED,
    );

    // 三统计：题量 / 总分 / 限时。
    let count_s = view.count.to_string();
    let stats: [(&str, &str); 3] = [
        ("题量", count_s.as_str()),
        ("总分", &view.total_score),
        ("限时", &view.limit),
    ];
    for (i, (label, value)) in stats.iter().enumerate() {
        let x = 28.0 + i as f32 * 112.0;
        let cell = c.rect(x, top + 80.0, 106.0, 56.0);
        widgets::card(
            p,
            cell,
            10.0,
            with_alpha(PANEL2, 215),
            Some(with_alpha(LINE, 210)),
        );
        text(
            p,
            c.pt(x + 53.0, top + 94.0),
            Align2::CENTER_CENTER,
            *label,
            c.px(10.5),
            MUTED,
        );
        widgets::text_mono(
            p,
            c.pt(x + 53.0, top + 116.0),
            Align2::CENTER_CENTER,
            *value,
            c.px(16.0),
            INK,
        );
    }

    // 版式胶囊（最后一项在第二行；与效果图一致：A4 · 双栏 / 空白版 / 答案另附 ‖ 难度 …）。
    let wrap_at = if view.layouts.len() >= 2 {
        view.layouts.len() - 1
    } else {
        view.layouts.len()
    };
    let mut row_y = top + 144.0;
    let mut x = 28.0;
    for (i, label) in view.layouts.iter().enumerate() {
        if i == wrap_at {
            row_y += 28.0;
            x = 28.0;
        }
        let w = pages::pill_w(label, 10.0, 20.0);
        widgets::pill(
            p,
            c.rect(x, row_y, w, 24.0),
            label,
            INK2,
            PANEL2,
            Some(LINE),
            c.px(10.0),
        );
        x += w + 6.0;
    }

    // ---- 标题行：只读清单 · N 题（顺序即卷面顺序）｜分值合计 ----
    let list_y = top + card_h + 30.0;
    text(
        p,
        c.pt(18.0, list_y - 14.0),
        Align2::LEFT_CENTER,
        format!("只读清单 · {} 题（顺序即卷面顺序）", view.count),
        c.px(10.5),
        MUTED,
    );
    text(
        p,
        c.pt(374.0, list_y - 14.0),
        Align2::RIGHT_CENTER,
        &view.total_line,
        c.px(11.0),
        INK2,
    );

    // ---- 只读清单卡（内部可滚动；演示 8 行恰好放下）----
    let list_rect = c.rect(16.0, list_y, 358.0, LIST_H);
    widgets::card(p, list_rect, 16.0, with_alpha(PANEL, 232), Some(LINE));

    let pad_top = 4.0;
    let content_h = view.rows.len() as f32 * ROW_H + pad_top + 8.0;
    let max_scroll = (content_h - LIST_H).max(0.0);

    // 拖动 / 滚轮滚动（仅当内容溢出时才响应）。
    if max_scroll > 0.0 {
        let drag = ui.interact(
            list_rect,
            ui.scope_id().with("sheet-list-drag"),
            Sense::drag(),
        );
        if drag.dragged() {
            st.sheet.scroll -= drag.drag_delta().y / c.scale;
        }
        let hovered = ui.rect_contains_pointer(list_rect);
        if hovered {
            let delta = ui.input(|i| i.smooth_scroll_delta.y);
            if delta != 0.0 {
                st.sheet.scroll -= delta / c.scale;
            }
        }
        st.sheet.scroll = st.sheet.scroll.clamp(0.0, max_scroll);
    } else {
        st.sheet.scroll = 0.0;
    }
    let scroll = st.sheet.scroll;

    let cp = p.with_clip_rect(egui::Rect::from_min_max(
        c.pt(17.0, list_y + 1.0),
        c.pt(373.0, list_y + LIST_H - 1.0),
    ));
    for (i, row) in view.rows.iter().enumerate() {
        let ry = list_y + pad_top + i as f32 * ROW_H - scroll;
        if ry + ROW_H < list_y || ry > list_y + LIST_H {
            continue;
        }
        draw_row(&cp, c, row, ry, list_y, list_y + LIST_H);
    }

    // 滚动条（仅溢出时）。
    if max_scroll > 0.0 {
        let track_h = LIST_H - 16.0;
        let track_x = 369.0;
        let track = c.rect(track_x, list_y + 8.0, 2.5, track_h);
        p.rect_filled(track, theme_cr(1.2), with_alpha(SKY, 40));
        let thumb_h = (track_h * LIST_H / content_h).max(24.0);
        let off = (scroll / max_scroll) * (track_h - thumb_h);
        p.rect_filled(
            c.rect(track_x, list_y + 8.0 + off, 2.5, thumb_h),
            theme_cr(1.2),
            with_alpha(SKY, 160),
        );
    }

    // ---- 口径说明 ----
    let info_y = list_y + LIST_H + 8.0;
    let info = c.rect(16.0, info_y, 358.0, 46.0);
    widgets::card(
        p,
        info,
        12.0,
        with_alpha(SKY, 16),
        Some(with_alpha(SKY, 80)),
    );
    let info_text = if view.is_real {
        "真实选题单只读：条目顺序即卷面顺序（GET /selection-sheets/{id}）；限时 / 版式服务端未提供，打印本轮占位。"
    } else {
        "组卷（assemble）只读：分组 / 题量 / 总分估计；打印链路本轮占位（打印机硬件 2027-01-25 后开工）。"
    };
    pages::para(p, c, 26.0, info_y + 7.0, 338.0, info_text, 11.0, INK2, 16.0);

    bottom_bar(ui, c, p, st);
}

/// 圆角半径（像素）小工具（避免在绘制层直接引用 `q1_ui::theme::cr`）。
fn theme_cr(px: f32) -> egui::CornerRadius {
    egui::CornerRadius::same(px.max(0.0) as u8)
}

/// 清单一行（序号 / 题型胶囊 / 题干 + 分值 · 难度 / 右侧标记）。
fn draw_row(p: &Painter, c: &Canvas, row: &RowView, ry: f32, clip_top: f32, clip_bottom: f32) {
    let divider_y = ry + ROW_H - 1.0;
    if divider_y > clip_top + 1.0 && divider_y < clip_bottom - 1.0 {
        p.line_segment(
            [c.pt(28.0, divider_y), c.pt(362.0, divider_y)],
            Stroke::new(1.0, with_alpha(LINE, 170)),
        );
    }
    widgets::text_mono(
        p,
        c.pt(28.0, ry + 19.0),
        Align2::LEFT_CENTER,
        &row.no,
        c.px(10.5),
        DIM,
    );
    let fw = pages::pill_w(&row.form, 10.5, 20.0);
    widgets::pill(
        p,
        c.rect(54.0, ry + 8.0, fw, 22.0),
        &row.form,
        SKY,
        with_alpha(SKY, 24),
        Some(with_alpha(SKY, 100)),
        c.px(10.5),
    );
    let title_x = 118.0;
    // 右侧标记胶囊。
    let tag_w = pages::pill_w(&row.tag, 10.0, 18.0).max(34.0);
    let tag_x = 362.0 - tag_w;
    let (t_fg, t_bg, t_bd) = if row.tag_warn {
        (WARN, with_alpha(WARN, 22), Some(with_alpha(WARN, 120)))
    } else {
        (INK2, PANEL2, Some(LINE))
    };
    widgets::pill(
        p,
        c.rect(tag_x, ry + 13.0, tag_w, 22.0),
        &row.tag,
        t_fg,
        t_bg,
        t_bd,
        c.px(10.0),
    );
    let avail = tag_x - 8.0 - title_x;
    let max_chars = ((avail / 13.5).floor() as usize).max(4);
    text(
        p,
        c.pt(title_x, ry + 16.0),
        Align2::LEFT_CENTER,
        clip_chars(&row.title, max_chars),
        c.px(13.0),
        INK,
    );
    text(
        p,
        c.pt(title_x, ry + 35.0),
        Align2::LEFT_CENTER,
        clip_chars(&row.meta, 22),
        c.px(10.5),
        MUTED,
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demo_view_matches_effect_diagram_8_rows_46_points_35_minutes() {
        let v = view_demo();
        assert!(v.is_demo && !v.is_real);
        assert_eq!(v.count, 8);
        assert_eq!(v.rows.len(), 8);
        assert_eq!(v.total_score, "46");
        assert_eq!(v.limit, "35′");
        assert_eq!(v.status_label, "草稿");
        assert_eq!(v.id, "sheet_demo01");
        assert_eq!(v.title, "动量守恒 · 周末小卷");
        // 8 行分值合计 = 46。
        let sum: u32 = v
            .rows
            .iter()
            .map(|r| {
                r.meta
                    .split(' ')
                    .next()
                    .unwrap_or("0")
                    .parse::<u32>()
                    .unwrap_or(0)
            })
            .sum();
        assert_eq!(sum, 46, "演示清单 8 行分值之和应为 46");
        // 第 4 行原错题（warn）、第 8 行拓展。
        assert_eq!(v.rows[3].tag, "原错题");
        assert!(v.rows[3].tag_warn);
        assert_eq!(v.rows[7].tag, "拓展");
        assert!(!v.rows[7].tag_warn);
        assert_eq!(v.rows[0].form, "选择题");
        assert_eq!(v.rows[0].meta, "3 分 · 基础");
        assert_eq!(v.layouts.len(), 4);
        assert!(v.layouts[3].starts_with("难度 基础 2 / 中档 5 / 拓展 1"));
    }

    #[test]
    fn real_view_uses_server_fields_and_does_not_invent_limit_or_layout() {
        let d = remote::RemoteSheetDetail {
            id: "sheet_real_1".to_owned(),
            title: "真实选题单".to_owned(),
            status: "assembled".to_owned(),
            item_count: 2,
            updated_at: "2026-12-31T22:00:00Z".to_owned(),
            items: vec![
                remote::RemoteSheetItem {
                    order: 1,
                    question_id: "q_a".to_owned(),
                    form: "choice".to_owned(),
                    difficulty: "basic".to_owned(),
                    subject: "physics".to_owned(),
                    stem: "自编题干甲".to_owned(),
                    estimated_score: 3.0,
                },
                remote::RemoteSheetItem {
                    order: 2,
                    question_id: "q_b".to_owned(),
                    form: "solution".to_owned(),
                    difficulty: "medium".to_owned(),
                    subject: "physics".to_owned(),
                    stem: "自编题干乙".to_owned(),
                    estimated_score: 8.5,
                },
            ],
        };
        let v = view_from_real(&d);
        assert!(v.is_real && !v.is_demo);
        assert_eq!(v.count, 2);
        assert_eq!(v.total_score, "11.5");
        assert_eq!(v.limit, "—", "服务端未提供限时：不得编造");
        assert!(v.meta.contains("真实选题单"));
        assert_eq!(v.status_label, "已组卷");
        assert_eq!(v.rows[0].form, "选择题");
        assert_eq!(v.rows[0].meta, "3 分 · 基础");
        assert_eq!(v.rows[1].meta, "8.5 分 · 中档");
        assert_eq!(v.rows[0].tag, "—");
        assert_eq!(v.total_line, "分值合计 11.5");
        assert_eq!(v.layouts.len(), 2);
        assert_eq!(v.layouts[0], "难度 基础 1 / 中档 1");
        assert_eq!(v.layouts[1], "版式 · 请在电脑端");
    }

    #[test]
    fn form_and_status_labels() {
        assert_eq!(form_long("choice"), "选择题");
        assert_eq!(form_long("fill_blank"), "填空题");
        assert_eq!(form_long("solution"), "解答题");
        assert_eq!(form_long("experiment"), "实验题");
        assert_eq!(form_long(""), "—");
        assert_eq!(sheet_status_zh("draft"), "草稿");
        assert_eq!(sheet_status_zh("assembled"), "已组卷");
        assert_eq!(sheet_status_zh("archived"), "已归档");
        assert_eq!(sheet_status_zh("x"), "—");
    }
}
