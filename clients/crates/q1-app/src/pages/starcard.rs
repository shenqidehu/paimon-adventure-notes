//! M-10 星卡翻卡（P1 · 专注态）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m10.png`（正面）与 `mobile-m10-back.png`（背面）：
//! 顶栏「退出 · 星卡 3 / 8 · 计时」、1px 进度线 + 3px 金点、组名行、「正面 · 问题 / 背面 · 答案」
//! 胶囊、大星卡（右下 3px 星点）、计数行、底部两个按钮。
//!
//! **数据口径**：服务端没有星卡接口；卡组是客户端本地的自编演示数据（`demo::STAR_CARDS`，8 张，
//! 围绕物理动量 / 机械能 / 振动），来源行「题型卡 · …」是自编题型卡名，不冒充服务端数据。
//! 「已记住 / 待记」只存在内存（`AppState::star`），不写盘、不上传。翻面动画受 reduce motion /
//! `Q1_FREEZE` 控制。

use egui::{Align2, Painter, Sense, Stroke, Ui};

use crate::canvas::Canvas;
use crate::demo::{self, StarCardDemo};
use crate::pages::{self, focus::fmt_mmss};
use crate::state::{AppState, Screen};
use q1_ui::theme::{DIM, GOLD, INK, INK2, LINE, MUTED, PANEL2};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 大星卡区域（逻辑坐标，对照效果图：卡顶 y≈122、卡底 y≈739）。
const CARD_X: f32 = 16.0;
const CARD_Y: f32 = 128.0;
const CARD_W: f32 = 358.0;
const CARD_H: f32 = 606.0;

/// 绘制 M-10。
pub fn draw_starcard(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::focus_bg(&p, c);
    pages::status_bar_focus(&p, c);

    let total = demo::STAR_CARDS.len();

    // ---- 顶栏：退出 / 星卡 · 3 / 8 / 02:18 ----
    if pages::text_action(
        ui,
        c,
        &p,
        c.rect(10.0, 36.0, 62.0, 34.0),
        "退出",
        15.5,
        INK2,
        0,
        true,
        ("star-quit", 0),
    ) {
        st.goto(Screen::Home);
        return;
    }
    let idx = st.star.index.min(total.saturating_sub(1));
    let header = if st.star.done {
        format!("星卡 · {total} / {total}")
    } else {
        format!("星卡 · {} / {}", idx + 1, total)
    };
    widgets::text_mono(
        &p,
        c.pt(195.0, 54.0),
        Align2::CENTER_CENTER,
        header,
        c.px(13.0),
        INK2,
    );
    widgets::text_mono(
        &p,
        c.pt(374.0, 54.0),
        Align2::RIGHT_CENTER,
        fmt_mmss(st.star.elapsed),
        c.px(15.0),
        INK,
    );

    // ---- 1px 进度线 + 3px 金点（专注态唯一装饰性金色） ----
    let frac = if st.star.done {
        1.0
    } else {
        (idx + 1) as f32 / total.max(1) as f32
    };
    widgets::progress_line(&p, c.rect(18.0, 88.0, 354.0, 2.0), frac, Some(GOLD));

    if st.star.done {
        draw_done(ui, c, st);
        return;
    }

    let card = &demo::STAR_CARDS[idx];
    // 翻面动画：f < 0.5 画正面（渐隐），f >= 0.5 画背面（渐显）。
    let f = st.star.flip_anim.value();
    let face_back = f >= 0.5;
    let face_alpha = if face_back {
        ((f - 0.5) * 2.0).clamp(0.0, 1.0)
    } else {
        (1.0 - f * 2.0).clamp(0.0, 1.0)
    };

    // ---- 组名行：动量守恒 · 星卡组（自编演示）+ 正面 / 背面胶囊 ----
    text(
        &p,
        c.pt(20.0, 112.0),
        Align2::LEFT_CENTER,
        format!("{} · 自编演示", demo::STAR_GROUP),
        c.px(12.5),
        INK2,
    );
    let pill_label = if face_back {
        "背面 · 答案"
    } else {
        "正面 · 问题"
    };
    let pw = pages::pill_w(pill_label, 10.0, 22.0);
    if face_back {
        widgets::pill(
            &p,
            c.rect(374.0 - pw, 100.0, pw, 24.0),
            pill_label,
            MUTED,
            PANEL2,
            Some(LINE),
            c.px(10.0),
        );
    } else {
        widgets::pill(
            &p,
            c.rect(374.0 - pw, 100.0, pw, 24.0),
            pill_label,
            GOLD,
            with_alpha(GOLD, 22),
            Some(with_alpha(GOLD, 110)),
            c.px(10.0),
        );
    }

    // ---- 大星卡 ----
    let card_rect = c.rect(CARD_X, CARD_Y, CARD_W, CARD_H);
    // 点击卡面翻到背面（背面时点卡不动作，用「再翻一次」翻回）。
    let tap = ui.interact(
        card_rect,
        ui.scope_id().with(("star-card-tap", 0)),
        Sense::click(),
    );
    if tap.clicked() && !face_back && !st.star.flipped {
        st.star_flip();
    }
    let card_fill = if tap.hovered() && !face_back {
        egui::Color32::from_rgba_unmultiplied(11, 21, 50, 240)
    } else {
        egui::Color32::from_rgba_unmultiplied(9, 17, 42, 235)
    };
    widgets::card(&p, card_rect, 18.0, card_fill, Some(with_alpha(LINE, 190)));

    // 卡面内容随翻面动画淡入淡出（reduce motion 时 flip_anim 直接到位 → alpha 恒为 1）。
    ui.scope(|ui| {
        ui.multiply_opacity(face_alpha);
        let p2 = ui.painter().with_clip_rect(c.bounds());
        if face_back {
            draw_back_face(&p2, c, card);
        } else {
            draw_front_face(&p2, c, card);
        }
    });
    // 卡右下 3px 星点（背面同样保留，对应效果图卡背星点）。
    let dot = c.pt(CARD_X + CARD_W - 16.0, CARD_Y + CARD_H - 16.0);
    p.circle_filled(dot, c.px(5.0), with_alpha(GOLD, 30));
    p.circle_filled(dot, c.px(1.6), GOLD);

    // ---- 计数行：本组 8 张 · 已记住 2 · 待记 6 ｜ 第 3 张 / 02:34 ----
    text(
        &p,
        c.pt(20.0, 756.0),
        Align2::LEFT_CENTER,
        format!(
            "本组 {total} 张 · 已记住 {} · 待记 {}",
            st.star.remembered(),
            st.star.pending()
        ),
        c.px(13.0),
        INK2,
    );
    if face_back {
        widgets::text_mono(
            &p,
            c.pt(374.0, 756.0),
            Align2::RIGHT_CENTER,
            fmt_mmss(st.star.elapsed),
            c.px(12.5),
            INK,
        );
    } else {
        widgets::text_mono(
            &p,
            c.pt(374.0, 756.0),
            Align2::RIGHT_CENTER,
            format!("第 {} 张", idx + 1),
            c.px(12.5),
            MUTED,
        );
    }

    // ---- 底部按钮：正面「先跳过 · 记为待记 / 翻面看答案」；背面「再翻一次 / 记住了」 ----
    let (left_label, right_label) = if face_back {
        ("再翻一次", "记住了")
    } else {
        ("先跳过 · 记为待记", "翻面看答案")
    };
    let left = widgets::button(
        ui,
        c.rect(16.0, 778.0, 172.0, 42.0),
        left_label,
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    let right = widgets::button(
        ui,
        c.rect(202.0, 778.0, 172.0, 42.0),
        right_label,
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    if left.clicked() {
        if face_back {
            st.star_flip_back();
        } else {
            st.star_mark(false);
        }
    }
    if right.clicked() {
        if face_back {
            st.star_mark(true);
        } else {
            st.star_flip();
        }
    }
}

/// 卡正面：来源行 + 大号问题 + 提示。
fn draw_front_face(p: &Painter, c: &Canvas, card: &StarCardDemo) {
    text(
        p,
        c.pt(CARD_X + 26.0, 352.0),
        Align2::LEFT_CENTER,
        format!("题型卡 · {}", card.source),
        c.px(11.5),
        MUTED,
    );
    let qh = pages::para_centered(p, c, 195.0, 384.0, 314.0, card.question, 24.0, INK, 38.0);
    pages::para_centered(
        p,
        c,
        195.0,
        384.0 + qh + 18.0,
        314.0,
        "先在心里答一遍，再翻面核对",
        12.5,
        MUTED,
        19.0,
    );
}

/// 卡背面：来源行 + 问句 + 答案要点 + 分隔线 + 易错 / 依据。
fn draw_back_face(p: &Painter, c: &Canvas, card: &StarCardDemo) {
    text(
        p,
        c.pt(CARD_X + 26.0, 340.0),
        Align2::LEFT_CENTER,
        format!("背面 · 题型卡「{}」", card.source),
        c.px(11.5),
        MUTED,
    );
    let mut y = 360.0;
    let question = card.question.replace('\n', "");
    y += pages::para_centered(
        p,
        c,
        195.0,
        y,
        310.0,
        &format!("问：{question}"),
        13.5,
        MUTED,
        20.0,
    ) + 8.0;
    y += pages::para_centered(p, c, 195.0, y, 316.0, card.answer, 22.5, INK, 34.0) + 12.0;
    p.line_segment(
        [c.pt(CARD_X + 26.0, y), c.pt(CARD_X + CARD_W - 26.0, y)],
        Stroke::new(1.0, with_alpha(LINE, 210)),
    );
    y += 14.0;

    // 易错行
    widgets::pill(
        p,
        c.rect(CARD_X + 26.0, y, 44.0, 22.0),
        "易错",
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
    let h = pages::para(
        p,
        c,
        CARD_X + 78.0,
        y + 1.0,
        CARD_W - 104.0,
        card.pitfall,
        12.5,
        MUTED,
        20.0,
    );
    y += h.max(22.0) + 10.0;

    // 依据行
    widgets::pill(
        p,
        c.rect(CARD_X + 26.0, y, 44.0, 22.0),
        "依据",
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
    pages::para(
        p,
        c,
        CARD_X + 78.0,
        y + 1.0,
        CARD_W - 104.0,
        card.basis,
        12.5,
        MUTED,
        20.0,
    );
}

/// 完成态（§6 未出图状态）：本组 8 张翻完 → 记住 / 待记 / 用时 + 再来一组。
fn draw_done(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    text(
        &p,
        c.pt(20.0, 112.0),
        Align2::LEFT_CENTER,
        format!("{} · 本轮结束", demo::STAR_GROUP),
        c.px(12.5),
        INK2,
    );
    let pill_label = "本组完成";
    let pw = pages::pill_w(pill_label, 10.0, 22.0);
    widgets::pill(
        &p,
        c.rect(374.0 - pw, 100.0, pw, 24.0),
        pill_label,
        GOLD,
        with_alpha(GOLD, 22),
        Some(with_alpha(GOLD, 110)),
        c.px(10.0),
    );

    let card = c.rect(CARD_X, CARD_Y, CARD_W, CARD_H);
    widgets::card(
        &p,
        card,
        18.0,
        egui::Color32::from_rgba_unmultiplied(9, 17, 42, 235),
        Some(with_alpha(LINE, 190)),
    );
    widgets::star_icon(&p, c.pt(195.0, 340.0), c.px(15.0), with_alpha(GOLD, 210));
    let remembered = st.star.remembered();
    let pending = st.star.pending();
    text(
        &p,
        c.pt(195.0, 390.0),
        Align2::CENTER_CENTER,
        "本组 8 张已翻完",
        c.px(22.0),
        INK,
    );
    text(
        &p,
        c.pt(195.0, 432.0),
        Align2::CENTER_CENTER,
        format!(
            "已记住 {remembered} · 待记 {pending} · 用时 {}",
            fmt_mmss(st.star.elapsed)
        ),
        c.px(13.0),
        MUTED,
    );
    let note = if pending == 0 {
        "全部记住 · 本组完成（自编演示卡组 · 仅本机内存）"
    } else {
        "待记的卡可下一轮再翻（自编演示卡组 · 仅本机内存）"
    };
    pages::para_centered(&p, c, 195.0, 470.0, 310.0, note, 11.5, DIM, 18.0);
    let dot = c.pt(CARD_X + CARD_W - 16.0, CARD_Y + CARD_H - 16.0);
    p.circle_filled(dot, c.px(5.0), with_alpha(GOLD, 30));
    p.circle_filled(dot, c.px(1.6), GOLD);

    let again = widgets::button(
        ui,
        c.rect(16.0, 778.0, 172.0, 42.0),
        "再来一组",
        ButtonKind::GoldOutline,
        st.reduce_motion,
        true,
    );
    let home = widgets::button(
        ui,
        c.rect(202.0, 778.0, 172.0, 42.0),
        "退出",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if again.clicked() {
        st.star_restart();
    }
    if home.clicked() {
        st.goto(Screen::Home);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demo_star_deck_has_eight_complete_cards() {
        assert_eq!(demo::STAR_CARDS.len(), 8);
        for card in &demo::STAR_CARDS {
            assert!(!card.source.is_empty());
            assert!(!card.question.is_empty());
            assert!(!card.answer.is_empty());
            assert!(!card.pitfall.is_empty());
            assert!(!card.basis.is_empty());
        }
        // 效果图第 1 张：来源 / 问题 / 答案要点 / 依据口径一致。
        assert_eq!(demo::STAR_CARDS[0].source, "碰撞中的动量守恒");
        assert!(demo::STAR_CARDS[0].question.contains("第一步该先看什么"));
        assert_eq!(
            demo::STAR_CARDS[0].answer,
            "先看动量：选系统 → 判外力 → 定正方向。"
        );
        assert!(demo::STAR_CARDS[0].basis.contains("题型卡 v2"));
    }
}
