//! M-15 我的行囊（P2 · 总览）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m15.png`：
//! 标题「我的行囊」+ 右侧来源胶囊；总览卡（行囊里的星光 / 件数 + 本周新增 / 进度条 / 下一里程碑，
//! 右上角星座点缀）；三统计（已解决错题 / 已攻克题型 / 点亮星点）；「已解决错题 · 可取出复测」
//! 列表（已解决胶囊 + 取出复测按钮）；「已攻克题型」chips；「里程碑」时间线；底部 tabbar。
//!
//! **数据口径**（无专属接口 → 客户端统计）：
//! - 在线：从已拉取的个人数据计算 —— 回响 `echo/summary`（`total` / `mastered` / `to_redo`）与
//!   `echo/items`（`status=mastered` 的条目 → 已解决错题行）；`question_types`（已通过题型卡张数
//!   与名称）；`nodes`（已加载知识节点数）；`practice_sessions`（`status=finished` 的已练次数）；
//!   `grading_sessions`（`status=finalized` 的已批阅次数）。真实分支的胶囊写「真实统计 · {用户名}」。
//! - 离线 / 演示：自编演示数据（17 件 · 本周 +4 · 9 / 4 / 12 · 3 行已解决 · 4 张题型卡 · 3 条里程碑），
//!   胶囊写「自编示例 · 阿星」。
//! - **里程碑是本地规则 / 演示**（服务端无里程碑接口）：真实分支仍显示本地里程碑并标注
//!   「本地演示 · 3 条」；阈值「收满 20 件 → 「动量手账 · 银」」为本地里程碑定义。
//! - 「取出复测」是本地动作（仅内存，不写盘、不上传）：点击后该行变「复测中」，再点同一行放回。
//! - 保留 P1 / P0 入口：里程碑卡底的「更多入口」展开面板（星卡翻卡、热身小练、刷题模式、P2 各页）。

use egui::{Align2, Color32, Painter, Stroke, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::demo;
use crate::pages;
use crate::remote;
use crate::state::{AppState, Screen};
use q1_ui::theme::{
    GOLD, INK, INK2, LINE, LINE_STRONG, MUTED, OK, PANEL, PANEL2, SCRIM, SKY, WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 一行的已解决错题（标题 + 副说明）。
pub struct BagSolved {
    /// 错题标题（题干短名 / 演示标题）。
    pub title: String,
    /// 副说明（通关时间等）。
    pub sub: String,
}

/// 行囊展示模型（由 [`build_view`] 在线统计或离线演示生成）。
pub struct BagView {
    /// 是否在线真实统计。
    pub is_real: bool,
    /// 行囊件数。
    pub total: u32,
    /// 本周新增（仅演示有；真实无时间口径 → None）。
    pub week_delta: Option<u32>,
    /// 已解决错题数。
    pub mastered: u32,
    /// 已攻克题型（已通过题型卡）数。
    pub topics: u32,
    /// 点亮星点（已加载知识节点）数。
    pub nodes: u32,
    /// 回响待重做数。
    pub redo: u32,
    /// 已练（已交卷练习会话）次数。
    pub practice_done: u32,
    /// 已批阅（已定稿批阅会话）次数。
    pub grading_done: u32,
    /// 已解决错题行（最多 3 条）。
    pub solved: Vec<BagSolved>,
    /// 已攻克题型 chips（最多 4 个）。
    pub chips: Vec<String>,
}

/// ISO 时间串 → `MM-DD`（缺失给「—」）。
fn mm_dd(s: &str) -> String {
    let chars: Vec<char> = s.chars().collect();
    if chars.len() >= 10 {
        chars[5..10].iter().collect()
    } else if s.is_empty() {
        "—".to_owned()
    } else {
        s.to_owned()
    }
}

/// 在线：回响条目里已掌握的数量（优先 `summary.mastered`；缺失时按当前页条目数）。
fn mastered_count(d: &remote::RemoteData) -> u32 {
    d.echo_summary
        .as_ref()
        .and_then(|s| s.get("mastered"))
        .and_then(|v| v.as_u64())
        .map(|v| v.min(u32::MAX as u64) as u32)
        .unwrap_or_else(|| {
            remote::parse_echo_items(&d.echo_items)
                .iter()
                .filter(|it| it.status == "mastered")
                .count() as u32
        })
}

/// 在线：某道题在当前已加载题目里的短标题（找不到回退题号）。
fn lookup_title(d: &remote::RemoteData, qid: &str) -> String {
    d.questions
        .iter()
        .find(|q| q.get("id").and_then(|v| v.as_str()) == Some(qid))
        .map(remote::question_title)
        .unwrap_or_else(|| clip_chars(qid, 16))
}

/// 生成展示模型：在线按真实个人数据统计；离线 / 未就绪用自编演示数据。
pub fn build_view(st: &AppState) -> BagView {
    if st.remote.is_ready()
        && let Some(d) = st.remote.data.as_ref()
    {
        let items = remote::parse_echo_items(&d.echo_items);
        let mut mastered_items: Vec<&remote::RemoteEchoItem> =
            items.iter().filter(|it| it.status == "mastered").collect();
        // 最近通关的在前（updated_at 倒序；空串靠后）。
        mastered_items.sort_by(|a, b| b.updated_at.cmp(&a.updated_at));
        let solved: Vec<BagSolved> = mastered_items
            .iter()
            .take(3)
            .map(|it| BagSolved {
                title: lookup_title(d, &it.question_id),
                sub: format!("四阶通关 · {}", mm_dd(&it.updated_at)),
            })
            .collect();
        let chips: Vec<String> = d
            .question_types
            .iter()
            .filter_map(|qt| qt.get("name").and_then(|v| v.as_str()))
            .filter(|s| !s.trim().is_empty())
            .take(4)
            .map(|s| clip_chars(s.trim(), 14))
            .collect();
        let practice_done = d
            .practice_sessions
            .iter()
            .filter(|p| p.get("status").and_then(|v| v.as_str()) == Some("finished"))
            .count() as u32;
        let grading_done = d
            .grading_sessions
            .iter()
            .filter(|g| g.get("status").and_then(|v| v.as_str()) == Some("finalized"))
            .count() as u32;
        return BagView {
            is_real: true,
            total: remote::echo_total(d.echo_summary.as_ref(), d.echo_items.len()),
            week_delta: None,
            mastered: mastered_count(d),
            topics: d.question_types.len() as u32,
            nodes: d.nodes.len() as u32,
            redo: remote::to_redo(d.echo_summary.as_ref()).unwrap_or(0),
            practice_done,
            grading_done,
            solved,
            chips,
        };
    }
    BagView {
        is_real: false,
        total: demo::BAG_DEMO_TOTAL,
        week_delta: Some(demo::BAG_DEMO_WEEK_DELTA),
        mastered: 9,
        topics: demo::BAG_DEMO_TOPICS.len() as u32,
        nodes: 12,
        redo: 0,
        practice_done: 0,
        grading_done: 0,
        solved: demo::BAG_DEMO_SOLVED
            .iter()
            .map(|(t, s)| BagSolved {
                title: (*t).to_owned(),
                sub: (*s).to_owned(),
            })
            .collect(),
        chips: demo::BAG_DEMO_TOPICS
            .iter()
            .map(|s| (*s).to_owned())
            .collect(),
    }
}

/// 绘制 M-15。
pub fn draw_bag(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);

    let view = build_view(st);
    let scroll = st.bag.scroll;
    let oy = -scroll;

    // ---- AppBar：我的行囊 + 来源胶囊 ----
    text(
        &p,
        c.pt(18.0, 58.0),
        Align2::LEFT_CENTER,
        "我的行囊",
        c.px(21.0),
        INK,
    );
    let pill_label = if view.is_real {
        let who = match &st.remote.status {
            remote::RemoteStatus::Connected { username, .. } => clip_chars(username, 10),
            _ => "已连接".to_owned(),
        };
        format!("真实统计 · {who}")
    } else {
        "自编示例 · 阿星".to_owned()
    };
    let pw = pages::pill_w(&pill_label, 10.0, 22.0);
    widgets::pill(
        &p,
        c.rect(374.0 - pw, 46.0, pw, 24.0),
        &pill_label,
        INK2,
        PANEL2,
        Some(LINE),
        c.px(10.0),
    );

    // ---- 总览卡 ----
    let top = 82.0;
    let card = c.rect(16.0, top + oy, 358.0, 118.0);
    widgets::card(&p, card, 16.0, with_alpha(PANEL, 232), Some(LINE));
    draw_constellation(&p, c, 290.0, top + 10.0 + oy);
    text(
        &p,
        c.pt(30.0, top + 18.0 + oy),
        Align2::LEFT_CENTER,
        "行囊里的星光",
        c.px(10.5),
        MUTED,
    );
    let total_s = view.total.to_string();
    text(
        &p,
        c.pt(30.0, top + 46.0 + oy),
        Align2::LEFT_CENTER,
        &total_s,
        c.px(26.0),
        INK,
    );
    let sub_label = match view.week_delta {
        Some(d) => format!("件已收进 · 本周 +{d}"),
        None => format!("件已收进 · 已掌握 {} · 待重做 {}", view.mastered, view.redo),
    };
    text(
        &p,
        c.pt(30.0 + 40.0, top + 51.0 + oy),
        Align2::LEFT_CENTER,
        &sub_label,
        c.px(12.0),
        MUTED,
    );
    // 进度条（相对本地里程碑阈值 20 件）。
    let goal = demo::BAG_MILESTONE_GOAL.max(1);
    let frac = (view.total as f32 / goal as f32).clamp(0.0, 1.0);
    let meter = c.rect(30.0, top + 70.0 + oy, 206.0, 5.0);
    p.rect_filled(meter, egui::CornerRadius::same(3), with_alpha(SKY, 40));
    if frac > 0.0 {
        p.rect_filled(
            c.rect(30.0, top + 70.0 + oy, (206.0 * frac).max(3.0), 5.0),
            egui::CornerRadius::same(3),
            SKY,
        );
    }
    let milestone_line = if view.total >= goal {
        format!("已达成：收满 {goal} 件 → 「动量手账 · 银」")
    } else {
        format!("下一个里程碑：收满 {goal} 件 → 「动量手账 · 银」")
    };
    text(
        &p,
        c.pt(30.0, top + 94.0 + oy),
        Align2::LEFT_CENTER,
        &milestone_line,
        c.px(12.0),
        MUTED,
    );

    // ---- 三统计 ----
    let sy = 208.0;
    let cw = (358.0 - 12.0) / 3.0;
    let stats: [(&str, u32); 3] = [
        ("已解决错题", view.mastered),
        ("已攻克题型", view.topics),
        ("点亮星点", view.nodes),
    ];
    for (i, (label, value)) in stats.iter().enumerate() {
        let x = 16.0 + i as f32 * (cw + 6.0);
        let cell = c.rect(x, sy + oy, cw, 70.0);
        widgets::card(&p, cell, 12.0, with_alpha(PANEL, 226), Some(LINE));
        text(
            &p,
            c.pt(x + cw * 0.5, sy + 17.0 + oy),
            Align2::CENTER_CENTER,
            *label,
            c.px(10.5),
            MUTED,
        );
        widgets::text_mono(
            &p,
            c.pt(x + cw * 0.5, sy + 44.0 + oy),
            Align2::CENTER_CENTER,
            value.to_string(),
            c.px(17.0),
            INK,
        );
    }

    // ---- 已解决错题 · 可取出复测 ----
    let mut y = 286.0;
    text(
        &p,
        c.pt(18.0, y + oy),
        Align2::LEFT_CENTER,
        "已解决错题 · 可取出复测",
        c.px(10.5),
        MUTED,
    );
    text(
        &p,
        c.pt(374.0, y + oy),
        Align2::RIGHT_CENTER,
        "复测错了自动回「回响」",
        c.px(11.0),
        INK2,
    );
    y += 10.0;

    // 行高：标题 18 + 副说明按宽度 170 换行（每行 15）+ 上下留白。
    let sub_w = 170.0;
    let mut row_heights: Vec<f32> = Vec::new();
    for row in &view.solved {
        let lines = widgets::wrap_lines(&p, &row.sub, c.px(10.5), c.px(sub_w))
            .len()
            .max(1) as f32;
        row_heights.push((8.0 + 18.0 + lines * 15.0 + 8.0).max(48.0));
    }
    let list_h = if view.solved.is_empty() {
        52.0
    } else {
        4.0 + row_heights.iter().sum::<f32>() + 4.0
    };
    widgets::card(
        &p,
        c.rect(16.0, y + oy, 358.0, list_h),
        16.0,
        with_alpha(PANEL, 232),
        Some(LINE),
    );
    if view.solved.is_empty() {
        text(
            &p,
            c.pt(30.0, y + 26.0 + oy),
            Align2::LEFT_CENTER,
            "还没有已解决的错题 · 回响四阶通关后收进行囊",
            c.px(11.0),
            MUTED,
        );
    }
    let mut ry = y + 4.0;
    for (i, row) in view.solved.iter().enumerate() {
        let rh = row_heights[i];
        let taken = st.bag.retest == Some(i);
        // 圆点。
        p.circle_filled(
            c.pt(36.0, ry + 13.0 + oy),
            c.px(3.0),
            if taken { WARN } else { OK },
        );
        // 标题 + 副说明（自动换行）。
        text(
            &p,
            c.pt(50.0, ry + 12.0 + oy),
            Align2::LEFT_CENTER,
            clip_chars(&row.title, 15),
            c.px(13.5),
            INK,
        );
        pages::para(
            &p,
            c,
            50.0,
            ry + 22.0 + oy,
            sub_w,
            &row.sub,
            10.5,
            MUTED,
            15.0,
        );
        // 右侧：状态胶囊 + 取出复测按钮。
        let st_label = if taken { "复测中" } else { "已解决" };
        let (s_fg, s_bg, s_bd) = if taken {
            (WARN, with_alpha(WARN, 24), Some(with_alpha(WARN, 120)))
        } else {
            (OK, with_alpha(OK, 24), Some(with_alpha(OK, 110)))
        };
        let spw = pages::pill_w(st_label, 10.0, 20.0);
        widgets::pill(
            &p,
            c.rect(282.0 - spw, ry + 6.0 + oy, spw, 22.0),
            st_label,
            s_fg,
            s_bg,
            s_bd,
            c.px(10.0),
        );
        let btn = widgets::button(
            ui,
            c.rect(288.0, ry + 4.0 + oy, 74.0, 26.0),
            "取出复测",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if btn.clicked() {
            st.bag_take_retest(i);
        }
        // 行分隔线。
        if i + 1 < view.solved.len() {
            p.line_segment(
                [
                    c.pt(28.0, ry + rh - 1.0 + oy),
                    c.pt(362.0, ry + rh - 1.0 + oy),
                ],
                Stroke::new(1.0, with_alpha(LINE, 170)),
            );
        }
        ry += rh;
    }
    y += list_h + 6.0;

    // 取出复测后的去向（本地演示 / 在线真实都指向回响第 1 阶重做）。
    if let Some(idx) = st.bag.retest
        && idx < view.solved.len()
    {
        let go = pages::text_action(
            ui,
            c,
            &p,
            c.rect(16.0, y + oy, 358.0, 24.0),
            "已取出复测 · 去回响第 1 阶重做 ›",
            11.0,
            GOLD,
            2,
            true,
            ("bag-go-echo", 0),
        );
        if go {
            st.goto(Screen::Echo);
            return;
        }
        y += 28.0;
    }

    // ---- 已攻克题型 ----
    let ty = y + 8.0;
    text(
        &p,
        c.pt(18.0, ty + oy),
        Align2::LEFT_CENTER,
        "已攻克题型",
        c.px(10.5),
        MUTED,
    );
    text(
        &p,
        c.pt(374.0, ty + oy),
        Align2::RIGHT_CENTER,
        format!("{} 张题型卡", view.topics),
        c.px(11.0),
        INK2,
    );
    y = ty + 22.0;
    if view.chips.is_empty() {
        text(
            &p,
            c.pt(18.0, y + 12.0 + oy),
            Align2::LEFT_CENTER,
            "暂无已通过的题型卡（在线按已通过审核的题型卡统计）",
            c.px(11.0),
            MUTED,
        );
        y += 30.0;
    } else {
        let mut x = 18.0;
        for label in &view.chips {
            let w = pages::pill_w(label, 10.5, 22.0);
            if x + w > 376.0 && x > 18.0 {
                x = 18.0;
                y += 32.0;
            }
            widgets::pill(
                &p,
                c.rect(x, y + oy, w, 26.0),
                label,
                INK2,
                PANEL2,
                Some(LINE_STRONG),
                c.px(10.5),
            );
            x += w + 6.0;
        }
        y += 26.0;
    }

    // ---- 里程碑（本地 / 演示） ----
    let my = y + 22.0;
    text(
        &p,
        c.pt(18.0, my + oy),
        Align2::LEFT_CENTER,
        "里程碑",
        c.px(10.5),
        MUTED,
    );
    let milestone_right = if view.is_real {
        format!("本地演示 · {} 条", demo::BAG_DEMO_MILESTONES.len())
    } else {
        format!("近 30 天 · {} 条", demo::BAG_DEMO_MILESTONES.len())
    };
    text(
        &p,
        c.pt(374.0, my + oy),
        Align2::RIGHT_CENTER,
        &milestone_right,
        c.px(11.0),
        INK2,
    );
    let mtop = my + 12.0;
    let mut mh = 8.0;
    for _ in &demo::BAG_DEMO_MILESTONES {
        mh += 38.0;
    }
    mh += 34.0 + 6.0; // 「更多入口」行
    widgets::card(
        &p,
        c.rect(16.0, mtop + oy, 358.0, mh),
        12.0,
        with_alpha(PANEL2, 220),
        Some(LINE),
    );
    // 时间线竖线 + 点。
    let first_dot = mtop + 22.0 + oy;
    let last_dot = mtop + 22.0 + 38.0 * (demo::BAG_DEMO_MILESTONES.len() - 1) as f32 + oy;
    p.line_segment(
        [c.pt(32.0, first_dot), c.pt(32.0, last_dot)],
        Stroke::new(1.0, with_alpha(LINE_STRONG, 160)),
    );
    for (i, (title, meta)) in demo::BAG_DEMO_MILESTONES.iter().enumerate() {
        let ey = mtop + 12.0 + i as f32 * 38.0 + oy;
        let dot_col = if i == 0 { GOLD } else { with_alpha(SKY, 200) };
        p.circle_filled(
            c.pt(32.0, ey + 10.0),
            c.px(if i == 0 { 3.0 } else { 2.6 }),
            dot_col,
        );
        text(
            &p,
            c.pt(46.0, ey + 10.0),
            Align2::LEFT_CENTER,
            clip_chars(title, 22),
            c.px(12.0),
            INK,
        );
        widgets::text_mono(
            &p,
            c.pt(46.0, ey + 27.0),
            Align2::LEFT_CENTER,
            *meta,
            c.px(10.0),
            MUTED,
        );
    }
    // 「更多入口」：保留 P1 / P0 入口与 P2 页面入口。
    let entries_rect = c.rect(16.0, mtop + mh - 34.0 + oy, 358.0, 32.0);
    let entries = pages::text_action(
        ui,
        c,
        &p,
        entries_rect,
        "更多入口 · 星卡翻卡 / 热身小练 / 刷题模式 / P2 页面 ›",
        10.5,
        SKY,
        1,
        true,
        ("bag-entries", 0),
    );
    if entries {
        st.bag_toggle_entries();
    }
    let content_bottom = mtop + mh + 10.0;

    // 页面滚动（真数据内容超出 772 时；演示默认不溢出）。
    let visible_bottom = 772.0;
    let max_scroll = (content_bottom - visible_bottom).max(0.0);
    if max_scroll > 0.0 {
        let zone = c.rect(0.0, 80.0, 390.0, 692.0);
        let hovered = ui.rect_contains_pointer(zone);
        if hovered {
            let delta = ui.input(|i| i.smooth_scroll_delta.y);
            if delta != 0.0 {
                st.bag.scroll = (st.bag.scroll - delta / c.scale).clamp(0.0, max_scroll);
            }
        }
    } else {
        st.bag.scroll = 0.0;
    }

    // ---- 底部 tabbar（active = 我的行囊）----
    pages::tabbar(ui, c, &p, st);

    // ---- 「更多入口」面板（覆盖层）----
    if st.bag.entries_open {
        draw_entries_panel(ui, c, st);
    }
}

/// 总览卡右上角的星座点缀（纯装饰；不参与交互）。
fn draw_constellation(p: &Painter, c: &Canvas, x: f32, y: f32) {
    let pts = [
        c.pt(x + 2.0, y + 44.0),
        c.pt(x + 26.0, y + 18.0),
        c.pt(x + 54.0, y + 30.0),
        c.pt(x + 82.0, y + 10.0),
    ];
    let e = Stroke::new(1.0, with_alpha(SKY, 80));
    p.line_segment([pts[0], pts[1]], e);
    p.line_segment([pts[2], pts[3]], e);
    p.line_segment([pts[1], pts[2]], Stroke::new(1.2, with_alpha(GOLD, 140)));
    p.circle_filled(pts[0], c.px(2.4), with_alpha(SKY, 220));
    p.circle_filled(pts[2], c.px(2.4), with_alpha(SKY, 220));
    p.circle_filled(pts[3], c.px(2.4), with_alpha(GOLD, 220));
    widgets::star_icon(p, pts[1], c.px(5.5), GOLD);
    p.circle_filled(pts[1], c.px(2.6), GOLD);
}

/// 「更多入口」面板：保留 P1 星卡 / 热身小练 / 刷题模式入口，并挂 P2 四页（M-13 / M-16 / M-17 / M-18）。
fn draw_entries_panel(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    p.rect_filled(c.bounds(), 0.0, SCRIM);
    // 点面板外关闭（后画的条目按钮优先命中）。
    let outside = ui.interact(
        c.rect(0.0, 0.0, 390.0, 330.0),
        ui.scope_id().with("bag-entries-outside"),
        egui::Sense::click(),
    );
    if outside.clicked() {
        st.bag_toggle_entries();
        return;
    }
    let panel = c.rect(12.0, 318.0, 366.0, 448.0);
    widgets::card(
        &p,
        panel,
        18.0,
        Color32::from_rgb(11, 20, 46),
        Some(LINE_STRONG),
    );
    text(
        &p,
        c.pt(30.0, 342.0),
        Align2::LEFT_CENTER,
        "更多入口",
        c.px(15.0),
        INK,
    );
    text(
        &p,
        c.pt(104.0, 342.0),
        Align2::LEFT_CENTER,
        "本机 · 仅入口 · 不写盘",
        c.px(10.0),
        MUTED,
    );
    let close = pages::text_action(
        ui,
        c,
        &p,
        c.rect(300.0, 330.0, 74.0, 24.0),
        "关闭",
        11.0,
        SKY,
        2,
        true,
        ("bag-entries-close", 0),
    );
    if close {
        st.bag_toggle_entries();
        return;
    }
    let items: [(&str, &str, Screen); 7] = [
        ("星卡翻卡", "自编演示 8 张 · 焦点态", Screen::StarCard),
        ("热身小练", "在线走真实练习 / 离线演示", Screen::Warmup),
        ("刷题模式", "M-08 保留入口", Screen::Focus),
        ("卷轴工坊 · 选题单", "M-13 · 只读清单 / 空态", Screen::Sheet),
        (
            "拍试卷 → 新星点候选",
            "M-16 · 演示样例 · 概念扩展",
            Screen::Extract,
        ),
        ("拍照录入", "M-17 · 弱化入口 · 演示样例", Screen::Ingest),
        (
            "待审 · 精简决定",
            "M-18 · 弱化入口 · 在线 / 演示",
            Screen::Review,
        ),
    ];
    let mut y = 364.0;
    for (i, (label, sub, target)) in items.iter().enumerate() {
        let rect = c.rect(22.0, y, 346.0, 48.0);
        let resp = ui.interact(
            rect,
            ui.scope_id().with(("bag-entry", i)),
            egui::Sense::click(),
        );
        let hover = resp.hovered();
        widgets::card(
            &p,
            rect,
            11.0,
            if hover {
                with_alpha(SKY, 22)
            } else {
                with_alpha(PANEL2, 200)
            },
            Some(if hover { with_alpha(SKY, 110) } else { LINE }),
        );
        text(
            &p,
            c.pt(36.0, y + 17.0),
            Align2::LEFT_CENTER,
            *label,
            c.px(12.5),
            INK,
        );
        text(
            &p,
            c.pt(36.0, y + 34.0),
            Align2::LEFT_CENTER,
            *sub,
            c.px(9.5),
            MUTED,
        );
        text(
            &p,
            c.pt(354.0, y + 24.0),
            Align2::RIGHT_CENTER,
            "›",
            c.px(15.0),
            MUTED,
        );
        if resp.clicked() {
            st.bag.entries_open = false;
            st.goto(*target);
            return;
        }
        y += 54.0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::remote::RemoteStatus;
    use serde_json::json;

    #[test]
    fn offline_view_matches_effect_diagram_numbers() {
        let st = AppState::new();
        let v = build_view(&st);
        assert!(!v.is_real);
        assert_eq!(v.total, 17);
        assert_eq!(v.week_delta, Some(4));
        assert_eq!((v.mastered, v.topics, v.nodes), (9, 4, 12));
        assert_eq!(v.solved.len(), 3);
        assert_eq!(v.solved[0].title, "碰撞中的动量守恒");
        assert!(v.solved[0].sub.contains("12-31 22:10"));
        assert_eq!(v.solved[1].title, "滑块—弹簧的最大弹性势能");
        assert_eq!(v.solved[2].title, "板块模型中的相对位移");
        assert_eq!(v.chips.len(), 4);
        assert_eq!(v.chips[0], "碰撞中的动量守恒");
    }

    #[test]
    fn online_view_is_computed_from_real_personal_data() {
        let mut st = AppState::new();
        st.remote.status = RemoteStatus::Connected {
            username: "demo_admin".to_owned(),
            role: "admin".to_owned(),
        };
        let data = remote::RemoteData {
            nodes: vec![
                json!({"id": "kn_a", "name": "动量守恒", "node_type": "knowledge_point"}),
                json!({"id": "kn_b", "name": "机械能守恒", "node_type": "knowledge_point"}),
            ],
            echo_summary: Some(json!({"total": 6, "mastered": 2, "to_redo": 3})),
            echo_items: vec![
                json!({"id": "ei_1", "question_id": "q_1", "stage": 4, "status": "mastered",
                       "updated_at": "2026-12-31T22:10:00Z"}),
                json!({"id": "ei_2", "question_id": "q_2", "stage": 4, "status": "mastered",
                       "updated_at": "2026-12-30T10:00:00Z"}),
                json!({"id": "ei_3", "question_id": "q_3", "stage": 2, "status": "doing",
                       "updated_at": "2026-12-29T10:00:00Z"}),
            ],
            questions: vec![
                json!({"id": "q_1", "stem": {"text": "碰撞中的动量守恒"}}),
                json!({"id": "q_2", "stem": {"text": "滑块—弹簧的最大弹性势能"}}),
            ],
            question_types: vec![
                json!({"id": "qt_1", "name": "碰撞中的动量守恒"}),
                json!({"id": "qt_2", "name": "爆炸与反冲模型"}),
            ],
            practice_sessions: vec![
                json!({"id": "ps_1", "status": "finished"}),
                json!({"id": "ps_2", "status": "active"}),
            ],
            grading_sessions: vec![
                json!({"id": "gs_1", "status": "finalized"}),
                json!({"id": "gs_2", "status": "draft"}),
            ],
            ..Default::default()
        };
        st.remote.data = Some(data);

        let v = build_view(&st);
        assert!(v.is_real);
        assert_eq!(v.total, 6, "件数 = 回响总数（echo/summary.total）");
        assert_eq!(v.week_delta, None, "服务端无本周口径 → 不编造");
        assert_eq!(v.mastered, 2);
        assert_eq!(v.redo, 3);
        assert_eq!(v.topics, 2);
        assert_eq!(v.nodes, 2);
        assert_eq!(v.practice_done, 1);
        assert_eq!(v.grading_done, 1);
        assert_eq!(v.solved.len(), 2, "只列已掌握（mastered）条目");
        assert_eq!(v.solved[0].title, "碰撞中的动量守恒");
        assert!(v.solved[0].sub.contains("12-31"));
        assert_eq!(v.solved[1].title, "滑块—弹簧的最大弹性势能");
        assert_eq!(v.chips, vec!["碰撞中的动量守恒", "爆炸与反冲模型"]);
    }

    #[test]
    fn online_view_with_empty_personal_data_has_no_fake_rows() {
        let mut st = AppState::new();
        st.remote.status = RemoteStatus::Connected {
            username: "demo_admin".to_owned(),
            role: "admin".to_owned(),
        };
        st.remote.data = Some(remote::RemoteData::default());
        let v = build_view(&st);
        assert!(v.is_real);
        assert_eq!(v.total, 0);
        assert_eq!((v.mastered, v.topics, v.nodes), (0, 0, 0));
        assert!(v.solved.is_empty());
        assert!(v.chips.is_empty());
    }
}
