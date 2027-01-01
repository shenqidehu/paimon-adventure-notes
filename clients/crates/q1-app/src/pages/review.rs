//! M-18 待审精简决定卡（P2 · 弱化入口）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m18.png`（admin · 阿星，非提交人：通过 / 驳回 / 看详情）
//! 与 `mobile-m18-selfreview.png`（自审：通过 / 驳回置灰 + `SELF_REVIEW_FORBIDDEN`）：
//! 顶栏「待审 · 精简决定」+ 当前身份胶囊；target_type 徽标 +「待审」+ `v2 · 12-31 22:10`；
//! 主卡（短 ID、提交人、摘要待补 / 标题摘要、出处签、审核版本、版次）；决定卡（三按钮 + 手机端说明）；
//! 状态提示卡；常驻规则；上一条 / 下一条；底部「存疑下架只在电脑端」说明；「看详情」只读浮层。
//!
//! **数据口径**：
//! - 在线：`GET /reviews/pending?include_meta=true&limit=50`（`q1-core::PendingQuery.include_meta`）。
//!   服务端实际只返回 `target_type` / `target_id` / `status` / `version` / `updated_at`（+ 可选的
//!   `title` / `summary`，可为 null），**不回提交人 / 出处签 / 版次串**：真实分支对应行显示「—（pending 未返回）」
//!   或「摘要待补」+ 口径说明，不编造；`title`/`summary` 有值时直接展示。
//! - 决定：`POST /reviews/{target_type}/{target_id}/decide`，body `{"decision":"approved"|"rejected"}`
//!   （`q1-core::ApiClient::review_decide`，路径白名单 + 段编码）。仅 admin 可决定；失败（403 / 409）
//!   脱敏 toast（错误码 + 中文说明），并重新拉取待审列表。成功 → 从本地列表移除并重新拉取。
//! - 自审：服务端返回 `SELF_REVIEW_FORBIDDEN` 后该目标记入本机置灰名单（通过 / 驳回置灰，提示
//!   `SELF_REVIEW_FORBIDDEN`，「看详情」保持可点）；若条目自带提交人字段且等于当前账号也直接判自审。
//! - 离线 / 演示：1 张自编演示待审卡（`demo::review_pending()`：question · v2 · 12-31 22:10 ·
//!   摘要待补）。`Q1_REVIEW_PRESET=self` → 自审视角（提交人小光，通过 / 驳回置灰）；
//!   `Q1_REVIEW_PRESET=member` → 普通成员（403 FORBIDDEN 提示）；默认 admin 阿星视角，演示决定只改本机列表。
//! - 「修改后通过」「存疑下架」不在手机端；「存疑下架（概念扩展）」+「现状仅支持对已通过内容下架」只在电脑端。

use egui::{Align2, Color32, Painter, Stroke, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::pages;
use crate::remote::RemotePendingReview;
use crate::state::{AppState, ReviewDemo};
use q1_ui::theme::{
    DANGER, DIM, GOLD, INK, INK2, LINE, LINE_STRONG, MUTED, OK, PANEL, PANEL2, SCRIM, SKY, WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 状态胶囊配色。
#[derive(Clone, Copy, PartialEq, Eq)]
enum RoleKind {
    Ok,
    Gold,
    Sky,
}

/// 中间省略的短 ID（如 `q_2b7e…c09f`）。
fn short_mid(s: &str, head: usize, tail: usize) -> String {
    let chars: Vec<char> = s.chars().collect();
    if chars.len() <= head + tail + 1 {
        return s.to_owned();
    }
    let h: String = chars[..head].iter().collect();
    let t: String = chars[chars.len() - tail..].iter().collect();
    format!("{h}…{t}")
}

/// ISO 时间串 → `MM-DD HH:MM`（UTC 原样；缺失给「—」）。
fn fmt_when(iso: &str) -> String {
    let chars: Vec<char> = iso.chars().collect();
    if chars.len() >= 16 {
        format!(
            "{} {}",
            chars[5..10].iter().collect::<String>(),
            chars[11..16].iter().collect::<String>()
        )
    } else if iso.trim().is_empty() {
        "—".to_owned()
    } else {
        iso.to_owned()
    }
}

/// 绘制 M-18。
pub fn draw_review(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(ui, c, &p, "待审 · 精简决定", None, false) {
        st.back();
        return;
    }

    let online = st.remote.is_ready();
    let (is_admin, _role, username, is_self) = st.review_identity();

    // ---- 顶栏右侧：当前身份胶囊 ----
    let (pill_label, kind) = if online {
        if is_self {
            (format!("提交人 · {username}（当前账号）"), RoleKind::Gold)
        } else if is_admin {
            (format!("admin · {username}（当前账号）"), RoleKind::Ok)
        } else {
            (format!("member · {username}（当前账号）"), RoleKind::Sky)
        }
    } else {
        match st.review.demo_mode {
            ReviewDemo::Admin => ("admin · 阿星（当前账号）".to_owned(), RoleKind::Ok),
            ReviewDemo::SelfReview => ("提交人 · 小光（当前账号）".to_owned(), RoleKind::Gold),
            ReviewDemo::Member => ("member · 小光（当前账号）".to_owned(), RoleKind::Sky),
        }
    };
    let pw = pages::pill_w(&pill_label, 10.0, 22.0);
    let (fg, bg, bd) = match kind {
        RoleKind::Ok => (OK, with_alpha(OK, 26), with_alpha(OK, 115)),
        RoleKind::Gold => (GOLD, with_alpha(GOLD, 24), with_alpha(GOLD, 115)),
        RoleKind::Sky => (SKY, with_alpha(SKY, 26), with_alpha(SKY, 110)),
    };
    widgets::pill(
        &p,
        c.rect(374.0 - pw, 43.0, pw, 20.0),
        &pill_label,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );

    // ---- 列表未就绪：加载 / 失败 / 空 ----
    let Some(item) = st.review_current().cloned() else {
        draw_list_state(ui, c, st, &p, online);
        return;
    };

    // ---- meta 行：target_type + 状态胶囊 ｜ v{version} · MM-DD HH:MM ----
    let tt = clip_chars(&item.target_type, 18);
    let tw = pages::pill_w(&tt, 10.0, 20.0);
    widgets::pill(
        &p,
        c.rect(16.0, 72.0, tw, 22.0),
        &tt,
        GOLD,
        with_alpha(GOLD, 24),
        Some(with_alpha(GOLD, 110)),
        c.px(10.0),
    );
    let st_label = pages::status_zh(&item.status);
    let st_col = match item.status.as_str() {
        "pending_review" => INK2,
        "approved" | "approved_with_changes" => OK,
        "rejected" => DANGER,
        _ => MUTED,
    };
    let sw = pages::pill_w(st_label, 10.0, 20.0);
    widgets::pill(
        &p,
        c.rect(16.0 + tw + 5.0, 72.0, sw.max(36.0), 22.0),
        st_label,
        st_col,
        PANEL2,
        Some(LINE),
        c.px(10.0),
    );
    let when = if item.updated_at.trim().is_empty() {
        "—".to_owned()
    } else {
        format!("v{} · {}", item.version, fmt_when(&item.updated_at))
    };
    widgets::text_mono(
        &p,
        c.pt(374.0, 83.0),
        Align2::RIGHT_CENTER,
        when,
        c.px(10.5),
        INK2,
    );

    // ---- 当前身份 / 自审 / 非管理员 ----
    let demo_self = !online && st.review.demo_mode == ReviewDemo::SelfReview;
    let self_review = is_self || demo_self;
    let admin_ok = is_admin && !self_review;
    let can_decide = st.review_can_decide();

    // ---- 主卡 ----
    let top = 102.0;
    let desc = if let Some(sum) = item.summary.as_deref() {
        sum.to_owned()
    } else if online {
        "include_meta=true 下服务端未返回\n标题 / 摘要（可为 null）。".to_owned()
    } else {
        "GET /reviews/pending 只回 target_type /\ntarget_id / status / version / updated_at，\n不回标题。"
            .to_owned()
    };
    let desc_lines = widgets::wrap_lines(&p, &desc, c.px(11.5), c.px(318.0))
        .len()
        .max(1) as f32;
    let card_h = 130.0 + desc_lines * 17.0;
    widgets::card(
        &p,
        c.rect(16.0, top, 358.0, card_h),
        16.0,
        with_alpha(PANEL, 234),
        Some(LINE),
    );
    // 短 ID + 提交人。
    widgets::text_mono(
        &p,
        c.pt(28.0, top + 20.0),
        Align2::LEFT_CENTER,
        short_mid(&item.target_id, 6, 4),
        c.px(12.5),
        INK,
    );
    let submitter_line = if online {
        match item.submitter.as_deref() {
            Some(s) if s == username => format!("提交人 {s}（当前账号）"),
            Some(s) => format!("提交人 {s}"),
            None => "提交人 · pending 未返回".to_owned(),
        }
    } else {
        match st.review.demo_mode {
            ReviewDemo::SelfReview => "提交人 小光（当前账号）· member".to_owned(),
            _ => "提交人 小光（member）· 非当前账号".to_owned(),
        }
    };
    text(
        &p,
        c.pt(362.0, top + 20.0),
        Align2::RIGHT_CENTER,
        clip_chars(&submitter_line, 22),
        c.px(10.5),
        MUTED,
    );
    p.line_segment(
        [c.pt(28.0, top + 34.0), c.pt(362.0, top + 34.0)],
        Stroke::new(1.0, with_alpha(LINE, 190)),
    );
    // 摘要头 + 摘要 / 口径说明。
    let (sum_head, sum_head_col) = match item.title.as_deref() {
        Some(t) => (clip_chars(t, 20), INK),
        None => ("摘要待补".to_owned(), INK2),
    };
    text(
        &p,
        c.pt(28.0, top + 52.0),
        Align2::LEFT_CENTER,
        &sum_head,
        c.px(12.5),
        sum_head_col,
    );
    pages::para(&p, c, 28.0, top + 62.0, 318.0, &desc, 11.5, DIM, 17.0);

    // 三行：出处签 / 审核版本 / 版次（真实分支服务端未返回的一律写「—（pending 未返回…）」，不编造）。
    let mut ry = top + 62.0 + desc_lines * 17.0 + 8.0;
    let draw_kv = |p: &Painter, c: &Canvas, y: f32, k: &str, v: &str, vcol: Color32| {
        text(p, c.pt(28.0, y), Align2::LEFT_CENTER, k, c.px(10.5), MUTED);
        text(p, c.pt(362.0, y), Align2::RIGHT_CENTER, v, c.px(11.0), vcol);
    };
    if online {
        draw_kv(&p, c, ry, "出处签", "—（pending 未返回出处签）", MUTED);
        ry += 22.0;
        draw_kv(
            &p,
            c,
            ry,
            "审核版本",
            &format!("v{}（审计链维护）", item.version),
            INK2,
        );
        ry += 22.0;
        draw_kv(&p, c, ry, "版次", "—（pending 未返回版次串）", MUTED);
    } else {
        text(
            &p,
            c.pt(28.0, ry),
            Align2::LEFT_CENTER,
            "出处签",
            c.px(10.5),
            MUTED,
        );
        let src_label = "A 级 · 自编示例 · 已核验";
        let src_w = widgets::estimate_text_width(src_label, 11.0) + 12.0;
        p.circle_filled(c.pt(362.0 - src_w, ry), c.px(3.0), OK);
        text(
            &p,
            c.pt(362.0, ry),
            Align2::RIGHT_CENTER,
            src_label,
            c.px(11.0),
            INK2,
        );
        ry += 22.0;
        draw_kv(
            &p,
            c,
            ry,
            "审核版本",
            &format!("v{}（审计链维护）", item.version),
            INK2,
        );
        ry += 22.0;
        draw_kv(&p, c, ry, "版次", "自编示例 · 第 2 版（TEXT 版次串）", INK2);
    }

    // ---- 决定卡 ----
    let dy = top + card_h + 10.0;
    let d_h = 146.0;
    widgets::card(
        &p,
        c.rect(16.0, dy, 358.0, d_h),
        16.0,
        with_alpha(PANEL, 234),
        Some(LINE),
    );
    text(
        &p,
        c.pt(28.0, dy + 20.0),
        Align2::LEFT_CENTER,
        "决定 · 手机端只保留三枚按钮",
        c.px(10.5),
        MUTED,
    );
    text(
        &p,
        c.pt(362.0, dy + 20.0),
        Align2::RIGHT_CENTER,
        "通过 / 驳回 / 看详情",
        c.px(10.5),
        INK2,
    );
    let bw = (334.0 - 12.0) / 3.0;
    let approve_label = if st.review.deciding {
        "提交中…"
    } else {
        "通过"
    };
    let approve = widgets::button(
        ui,
        c.rect(28.0, dy + 36.0, bw, 36.0),
        approve_label,
        ButtonKind::Primary,
        st.reduce_motion,
        can_decide,
    );
    let reject = widgets::button(
        ui,
        c.rect(28.0 + bw + 6.0, dy + 36.0, bw, 36.0),
        "驳回",
        ButtonKind::Danger,
        st.reduce_motion,
        can_decide,
    );
    let detail = widgets::button(
        ui,
        c.rect(28.0 + (bw + 6.0) * 2.0, dy + 36.0, bw, 36.0),
        "看详情",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if approve.clicked() {
        st.review_decide("approved");
    }
    if reject.clicked() {
        st.review_decide("rejected");
    }
    if detail.clicked() {
        st.review_open_detail();
    }
    pages::para(
        &p,
        c,
        28.0,
        dy + 82.0,
        318.0,
        "「修改后通过」「存疑下架」不在手机端：\n修改需要编辑能力，存疑需要写清存疑点，\n都留给电脑端把关台。",
        11.5,
        MUTED,
        17.0,
    );

    // ---- 状态提示卡（admin 蓝 / 自审金 / member 橙）----
    let (note_text, note_fg, note_bd, note_bg): (String, Color32, Color32, Color32) = if st
        .review
        .deciding
    {
        (
            "正在提交审核决定…\n（通过 / 驳回暂不可点；响应到达后自动刷新待审列表）".to_owned(),
            SKY,
            with_alpha(SKY, 90),
            with_alpha(SKY, 14),
        )
    } else if self_review {
        (
            "你是这条的提交人。自审被拒\n（SELF_REVIEW_FORBIDDEN），需另一位管理员审核。\n通过 / 驳回置灰；看详情为只读入口，保持可点。"
                .to_owned(),
            GOLD,
            with_alpha(GOLD, 95),
            with_alpha(GOLD, 12),
        )
    } else if admin_ok {
        (
            format!(
                "当前身份 admin（{username}）且不是提交人、\n状态为{} → 通过 / 驳回可点。\n若你是提交人：两个决定按钮置灰并提示\nSELF_REVIEW_FORBIDDEN；\nmember 打开则提示 403 FORBIDDEN。",
                pages::status_zh(&item.status)
            ),
            SKY,
            with_alpha(SKY, 85),
            with_alpha(SKY, 14),
        )
    } else {
        (
            format!(
                "当前身份 member（{username}）：只有管理员可决定 / 下架\n（服务端 403 FORBIDDEN）。通过 / 驳回置灰；\n看详情为只读入口。"
            ),
            WARN,
            with_alpha(WARN, 100),
            with_alpha(WARN, 12),
        )
    };
    let ny = dy + d_h + 10.0;
    let n_lines = widgets::wrap_lines(&p, &note_text, c.px(11.5), c.px(318.0))
        .len()
        .max(1) as f32;
    let n_h = n_lines * 17.0 + 18.0;
    widgets::card(
        &p,
        c.rect(16.0, ny, 358.0, n_h),
        12.0,
        note_bg,
        Some(note_bd),
    );
    pages::para(
        &p,
        c,
        28.0,
        ny + 9.0,
        318.0,
        &note_text,
        11.5,
        note_fg,
        17.0,
    );
    let mut y = ny + n_h;

    // 上次决定失败原因（脱敏；toast 同时提示过）。
    if let Some(err) = st.review.last_error.clone() {
        y += 8.0;
        let e_lines = widgets::wrap_lines(&p, &err, c.px(10.5), c.px(354.0))
            .len()
            .max(1) as f32;
        pages::para(
            &p,
            c,
            18.0,
            y,
            354.0,
            &format!("上次决定失败：{err}"),
            10.5,
            DANGER,
            15.5,
        );
        y += e_lines * 15.5 + 4.0;
    }

    // ---- 常驻规则 ----
    y += 10.0;
    let rules = "常驻规则：① 审核人不能是提交人　② 只有待审可决定　③ 每步写审计　④ 只有管理员可决定 / 下架。";
    let r_lines = widgets::wrap_lines(&p, rules, c.px(10.5), c.px(354.0))
        .len()
        .max(1) as f32;
    pages::para(&p, c, 18.0, y, 354.0, rules, 10.5, DIM, 15.5);
    y += r_lines * 15.5 + 12.0;

    // ---- 上一条 / 下一条 ----
    let n = st.review_list().len();
    let sel = st.review.selected.min(n.saturating_sub(1));
    let prev = widgets::button(
        ui,
        c.rect(16.0, y, 171.0, 36.0),
        "上一条",
        ButtonKind::Ghost,
        st.reduce_motion,
        sel > 0,
    );
    let next = widgets::button(
        ui,
        c.rect(203.0, y, 171.0, 36.0),
        "下一条",
        ButtonKind::Ghost,
        st.reduce_motion,
        sel + 1 < n,
    );
    if prev.clicked() {
        st.review_step(-1);
    }
    if next.clicked() {
        st.review_step(1);
    }
    y += 36.0 + 12.0;

    // ---- 底部说明 ----
    pages::para(
        &p,
        c,
        16.0,
        y,
        358.0,
        "「存疑下架（概念扩展）」+「现状仅支持对已通过内容下架」\n只在电脑端显示；存疑点先写进审核意见。",
        10.5,
        DIM,
        16.0,
    );

    // ---- 「看详情」只读浮层 ----
    if st.review.detail_open {
        draw_detail_overlay(ui, c, st, &item, online);
    }
}

/// 列表为空 / 加载中 / 加载失败的页面状态。
fn draw_list_state(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter, online: bool) {
    let card = c.rect(16.0, 110.0, 358.0, 190.0);
    widgets::card(p, card, 18.0, with_alpha(PANEL, 232), Some(LINE));
    // 状态点 / 图标（自绘圆环 + 对勾，表示清空）。
    let center = c.pt(195.0, 160.0);
    p.circle_stroke(center, c.px(15.0), Stroke::new(1.4, with_alpha(OK, 200)));
    p.line_segment(
        [c.pt(188.0, 160.0), c.pt(193.0, 166.0)],
        Stroke::new(2.0, OK),
    );
    p.line_segment(
        [c.pt(193.0, 166.0), c.pt(203.0, 154.0)],
        Stroke::new(2.0, OK),
    );

    if online && st.review.loading {
        text(
            p,
            c.pt(195.0, 202.0),
            Align2::CENTER_CENTER,
            "正在加载待审列表…",
            c.px(14.0),
            INK,
        );
        pages::para_centered(
            p,
            c,
            195.0,
            224.0,
            310.0,
            "GET /reviews/pending?include_meta=true&limit=50",
            10.0,
            MUTED,
            16.0,
        );
        return;
    }
    if online && st.review.error.is_some() {
        text(
            p,
            c.pt(195.0, 200.0),
            Align2::CENTER_CENTER,
            "待审列表加载失败",
            c.px(14.0),
            INK,
        );
        let err = st.review.error.clone().unwrap_or_default();
        pages::para_centered(p, c, 195.0, 220.0, 310.0, &err, 10.5, MUTED, 16.0);
        let retry = widgets::button(
            ui,
            c.rect(135.0, 252.0, 120.0, 34.0),
            "重试",
            ButtonKind::GoldOutline,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.review_reload();
        }
        return;
    }
    // 空态（在线：待审队列已清空；离线演示：决定后清空）。
    text(
        p,
        c.pt(195.0, 202.0),
        Align2::CENTER_CENTER,
        "没有待审条目",
        c.px(14.0),
        INK,
    );
    let note = if online {
        "待审队列已清空（GET /reviews/pending 返回空）；新的提交会出现在这里。"
    } else {
        "演示：本地列表已清空（不写服务端审计）。可以刷新重看，或回我的行囊。"
    };
    pages::para_centered(p, c, 195.0, 222.0, 310.0, note, 10.5, MUTED, 16.0);
    let refresh = widgets::button(
        ui,
        c.rect(80.0, 252.0, 110.0, 34.0),
        "刷新",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    let back = widgets::button(
        ui,
        c.rect(200.0, 252.0, 110.0, 34.0),
        "回我的行囊",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if refresh.clicked() {
        if online {
            st.review_reload();
        } else {
            st.toast.show("演示：列表已清空 · 无更多待审条目");
        }
    }
    if back.clicked() {
        st.back();
    }
}

/// 「看详情」只读浮层（只读展示当前条目字段；不提供编辑）。
fn draw_detail_overlay(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    item: &RemotePendingReview,
    online: bool,
) {
    let p = ui.painter().with_clip_rect(c.bounds());
    p.rect_filled(c.bounds(), 0.0, SCRIM);
    // 全屏点击拦截（后注册 → 优先命中；点在卡外关闭）。
    let full = ui.interact(
        c.rect(0.0, 0.0, 390.0, 844.0),
        ui.scope_id().with("review-detail-scrim"),
        egui::Sense::click(),
    );
    let card = c.rect(24.0, 140.0, 342.0, 520.0);
    if full.clicked()
        && let Some(pos) = ui.input(|i| i.pointer.interact_pos())
        && !card.contains(pos)
    {
        st.review_close_detail();
        return;
    }
    widgets::card(
        &p,
        card,
        18.0,
        Color32::from_rgb(12, 22, 50),
        Some(LINE_STRONG),
    );
    text(
        &p,
        c.pt(42.0, 166.0),
        Align2::LEFT_CENTER,
        "待审条目 · 只读详情",
        c.px(15.0),
        INK,
    );
    widgets::pill(
        &p,
        c.rect(288.0, 154.0, 62.0, 22.0),
        "只读",
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
    p.line_segment(
        [c.pt(42.0, 182.0), c.pt(348.0, 182.0)],
        Stroke::new(1.0, with_alpha(LINE, 190)),
    );
    let mut y = 200.0;
    let mut kv = |label: &str, value: &str, wrap: bool| {
        text(
            &p,
            c.pt(42.0, y),
            Align2::LEFT_CENTER,
            label,
            c.px(10.5),
            MUTED,
        );
        if wrap {
            let h = pages::para(&p, c, 112.0, y - 8.0, 236.0, value, 11.0, INK, 16.0);
            y += h.max(16.0) + 8.0;
        } else {
            text(
                &p,
                c.pt(348.0, y),
                Align2::RIGHT_CENTER,
                clip_chars(value, 28),
                c.px(11.0),
                INK,
            );
            y += 24.0;
        }
    };
    let kind_note = online_note(online);
    kv(
        "对象类型",
        &format!("{}（{}）", item.target_type, kind_note),
        false,
    );
    kv("对象 ID", &item.target_id, true);
    kv(
        "审核状态",
        &format!("{}（{}）", item.status, pages::status_zh(&item.status)),
        true,
    );
    kv("版本", &format!("v{}（审计链维护）", item.version), false);
    kv("更新时间", &fmt_when(&item.updated_at), false);
    kv(
        "标题",
        item.title.as_deref().unwrap_or("—（pending 未返回）"),
        true,
    );
    kv(
        "摘要",
        item.summary.as_deref().unwrap_or("—（pending 未返回）"),
        true,
    );
    // 说明。
    let note = "只读 · 手机端不提供编辑 / 修改后通过 / 存疑下架；完整详情与编辑在电脑端把关台。";
    let nh = pages::para(&p, c, 42.0, 560.0, 306.0, note, 10.5, DIM, 16.0);
    let _ = nh;
    let close_btn = widgets::button(
        ui,
        c.rect(135.0, 612.0, 120.0, 36.0),
        "关闭",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    if close_btn.clicked() {
        st.review_close_detail();
    }
}

/// 详情浮层里的来源短注。
fn online_note(online: bool) -> &'static str {
    if online {
        "在线 · 真实"
    } else {
        "离线演示"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_mid_and_time_format_match_effect_diagram() {
        // 演示 target_id "q_2b7e_demo_c09f" → 前 6 后 4。
        assert_eq!(short_mid("q_2b7e_demo_c09f", 6, 4), "q_2b7e…c09f");
        // 短 ID 不截断。
        assert_eq!(short_mid("q_1", 6, 4), "q_1");
        // 更新时间 UTC 串 → MM-DD HH:MM。
        assert_eq!(fmt_when("2026-12-31T22:10:00Z"), "12-31 22:10");
        assert_eq!(fmt_when(""), "—");
        assert_eq!(fmt_when("2026-12-31"), "2026-12-31");
    }

    #[test]
    fn demo_card_fields_match_effect_diagram() {
        let items = crate::demo::review_pending();
        assert_eq!(items.len(), 1);
        let it = &items[0];
        assert_eq!(it.target_type, "question");
        assert_eq!(short_mid(&it.target_id, 6, 4), "q_2b7e…c09f");
        assert_eq!(it.status, "pending_review");
        assert_eq!(pages::status_zh(&it.status), "待审");
        assert_eq!(it.version, 2);
        assert_eq!(fmt_when(&it.updated_at), "12-31 22:10");
        // pending 不回标题 / 摘要 / 提交人：演示卡全部 None → 界面显示「摘要待补」。
        assert!(it.title.is_none());
        assert!(it.summary.is_none());
        assert!(it.submitter.is_none());
    }
}
