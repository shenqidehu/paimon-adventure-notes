//! M-03 手机笔记 + M-04 问派蒙浮层。

use egui::{Align2, Color32, Sense, Stroke, StrokeKind, Ui};

use crate::canvas::Canvas;
use crate::demo;
use crate::pages::{self, tabbar, text_field};
use crate::state::{AppState, DiffState, Screen};
use q1_ui::copy;
use q1_ui::motion::ease_out_cubic;
use q1_ui::theme::{
    self, DANGER, DANGER_SOFT, DIM, GOLD, INK, INK2, LINE, MUTED, OK, OK_SOFT, PANEL, PANEL_SOLID,
    PANEL2, SCRIM, SKY, SKY_SOFT, VIOLET, VIOLET_SOFT, WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// M-03 手机笔记。
pub fn draw_notes(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);

    let remote_mode = st.remote.is_ready();
    let cur_node = if remote_mode {
        st.remote_nodes
            .get(st.selected_star)
            .or_else(|| st.remote_nodes.first())
    } else {
        None
    };
    let remote_node_id: Option<&str> = cur_node.map(|n| n.id.as_str());
    let remote_notes: Vec<(String, String, String, String)> = if remote_mode {
        st.remote
            .data
            .as_ref()
            .map(|d| {
                d.notes
                    .iter()
                    // 只列当前选中节点的笔记（与抽屉「我的笔记」同口径）。
                    .filter(|n| n.get("node_id").and_then(|v| v.as_str()) == remote_node_id)
                    .map(|n| {
                        (
                            n.get("title")
                                .and_then(|v| v.as_str())
                                .filter(|s| !s.trim().is_empty())
                                .map(str::to_owned)
                                .unwrap_or_else(|| "个人笔记".to_owned()),
                            n.get("content")
                                .and_then(|v| v.as_str())
                                .unwrap_or("")
                                .to_owned(),
                            n.get("updated_at")
                                .and_then(|v| v.as_str())
                                .unwrap_or("")
                                .to_owned(),
                            n.get("status")
                                .and_then(|v| v.as_str())
                                .unwrap_or("draft")
                                .to_owned(),
                        )
                    })
                    .collect()
            })
            .unwrap_or_default()
    } else {
        Vec::new()
    };
    let header = if remote_mode {
        format!(
            "{} · 我的笔记",
            cur_node.map(|n| n.name.as_str()).unwrap_or("我的笔记")
        )
    } else {
        "动量守恒 · 我的笔记".to_owned()
    };
    if pages::top_bar(ui, c, &p, &header, Some("在学"), false) {
        st.back();
        return;
    }
    let count_text = if remote_mode {
        format!("{} 条笔记 · 来自服务端", remote_notes.len())
    } else {
        "2 条笔记 · 1 条改写待确认".to_owned()
    };
    text(
        &p,
        c.pt(18.0, 88.0),
        Align2::LEFT_CENTER,
        &count_text,
        c.px(10.5),
        MUTED,
    );
    widgets::pill(
        &p,
        c.rect(318.0, 78.0, 58.0, 20.0),
        if remote_mode {
            "服务端"
        } else {
            "只存本地"
        },
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.2),
    );

    if st.empty_archive || (remote_mode && remote_notes.is_empty()) {
        // 空笔记态
        let card = c.rect(24.0, 240.0, 342.0, 230.0);
        widgets::card(&p, card, 20.0, with_alpha(PANEL, 225), Some(LINE));
        widgets::star_icon(&p, c.pt(195.0, 300.0), c.px(16.0), with_alpha(SKY, 150));
        text(
            &p,
            c.pt(195.0, 342.0),
            Align2::CENTER_CENTER,
            "这枚星点还没有你的笔记",
            c.px(15.0),
            INK,
        );
        text(
            &p,
            c.pt(195.0, 368.0),
            Align2::CENTER_CENTER,
            "写下第一句批注，或让问派蒙帮你整理",
            c.px(11.0),
            MUTED,
        );
        let b = widgets::button(
            ui,
            c.rect(125.0, 404.0, 140.0, 40.0),
            if remote_mode {
                "刷新数据"
            } else {
                "问派蒙"
            },
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if b.clicked() {
            if remote_mode {
                st.refresh_remote();
            } else {
                st.goto(Screen::Paimon);
            }
        }
    } else if remote_mode {
        // ---- 真实笔记列表（最多显示 2 条；其余在服务端完整列出）----
        for (i, (title, content, updated, status)) in remote_notes.iter().take(2).enumerate() {
            let y = 100.0 + i as f32 * 196.0;
            let card = c.rect(14.0, y, 362.0, 184.0);
            widgets::card(&p, card, 15.0, with_alpha(PANEL, 220), Some(LINE));
            text(
                &p,
                c.pt(26.0, y + 18.0),
                Align2::LEFT_CENTER,
                format!("{title} · {status}"),
                c.px(10.0),
                DIM,
            );
            text(
                &p,
                c.pt(364.0, y + 18.0),
                Align2::RIGHT_CENTER,
                short_time(updated),
                c.px(8.8),
                DIM,
            );
            widgets::paragraph(
                &p,
                c.rect(26.0, y + 34.0, 336.0, 116.0),
                content,
                c.px(13.5),
                INK2,
                c.px(22.0),
            );
            widgets::pill(
                &p,
                c.rect(26.0, y + 154.0, 64.0, 20.0),
                "个人笔记",
                MUTED,
                PANEL2,
                Some(LINE),
                c.px(9.0),
            );
        }
        if remote_notes.len() > 2 {
            text(
                &p,
                c.pt(195.0, 100.0 + 2.0 * 196.0 + 8.0),
                Align2::CENTER_CENTER,
                format!("还有 {} 条 · 在服务端完整列出", remote_notes.len() - 2),
                c.px(9.5),
                DIM,
            );
        }
        text(
            &p,
            c.pt(26.0, 640.0),
            Align2::LEFT_CENTER,
            "来自所连服务端 · 在下方输入后点「写」新增一条个人笔记",
            c.px(9.2),
            DIM,
        );
    } else {
        // ---- 笔记 1：个人批注 ----
        let c1 = c.rect(14.0, 100.0, 362.0, 154.0);
        widgets::card(&p, c1, 15.0, with_alpha(PANEL, 220), Some(LINE));
        text(
            &p,
            c.pt(26.0, 118.0),
            Align2::LEFT_CENTER,
            demo::NOTE_1_TIME,
            c.px(10.0),
            DIM,
        );
        widgets::paragraph(
            &p,
            c.rect(26.0, 134.0, 336.0, 80.0),
            demo::NOTE_1_BODY,
            c.px(14.0),
            INK2,
            c.px(24.0),
        );
        // 手写附件占位块
        let att = c.rect(26.0, 222.0, 130.0, 22.0);
        p.rect(
            att,
            theme::cr(6.0),
            with_alpha(SKY, 22),
            Stroke::new(1.0, with_alpha(SKY, 80)),
            StrokeKind::Inside,
        );
        text(
            &p,
            c.pt(36.0, 233.0),
            Align2::LEFT_CENTER,
            "▤",
            c.px(11.0),
            SKY,
        );
        text(
            &p,
            c.pt(52.0, 233.0),
            Align2::LEFT_CENTER,
            demo::NOTE_1_ATTACH,
            c.px(10.0),
            SKY,
        );

        // ---- 错题记录 ----
        let c2 = c.rect(14.0, 264.0, 362.0, 88.0);
        widgets::card(&p, c2, 15.0, with_alpha(PANEL, 220), Some(LINE));
        text(
            &p,
            c.pt(26.0, 282.0),
            Align2::LEFT_CENTER,
            demo::NOTE_2_TIME,
            c.px(10.0),
            DIM,
        );
        widgets::paragraph(
            &p,
            c.rect(26.0, 298.0, 336.0, 44.0),
            demo::NOTE_2_BODY,
            c.px(12.0),
            INK2,
            c.px(19.0),
        );

        // ---- AI 增补草稿 diff 卡 ----
        let c3 = c.rect(14.0, 362.0, 362.0, 332.0);
        widgets::card(
            &p,
            c3,
            15.0,
            with_alpha(PANEL, 235),
            Some(with_alpha(VIOLET, 70)),
        );
        widgets::pill(
            &p,
            c.rect(26.0, 374.0, 54.0, 20.0),
            "AI 生成",
            VIOLET,
            VIOLET_SOFT,
            Some(with_alpha(VIOLET, 110)),
            c.px(9.2),
        );
        let draft_note = match st.diff_state {
            DiffState::Pending => "问派蒙 · 增补知识 · 草稿未写入",
            DiffState::Applied => "问派蒙 · 增补知识 · 已应用",
            DiffState::Undone => "问派蒙 · 增补知识 · 已撤销",
        };
        text(
            &p,
            c.pt(88.0, 384.0),
            Align2::LEFT_CENTER,
            draft_note,
            c.px(10.0),
            MUTED,
        );

        // 草稿正文（逐行错峰淡入）
        widgets::paragraph_staggered(
            &p,
            c.rect(26.0, 404.0, 336.0, 70.0),
            demo::AI_DRAFT_BODY,
            c.px(12.5),
            INK2,
            c.px(21.0),
            st.time,
            st.reduce_motion,
        );

        // diff 块
        let d_top = 482.0;
        // − 行
        let minus_rect = c.rect(26.0, d_top, 338.0, 44.0);
        p.rect(
            minus_rect,
            theme::cr(8.0),
            DANGER_SOFT,
            Stroke::NONE,
            StrokeKind::Inside,
        );
        p.line_segment(
            [c.pt(26.0, d_top + 4.0), c.pt(26.0, d_top + 40.0)],
            Stroke::new(2.0, DANGER),
        );
        let minus_txt = format!("− {}", demo::AI_DIFF_MINUS);
        let mrect = text(
            &p,
            c.pt(38.0, d_top + 22.0),
            Align2::LEFT_CENTER,
            minus_txt,
            c.px(11.5),
            with_alpha(DANGER, 220),
        );
        // 删除线
        p.line_segment(
            [mrect.left_center(), mrect.right_center()],
            Stroke::new(1.0, with_alpha(DANGER, 180)),
        );
        // ＋ 行
        let plus_rect = c.rect(26.0, d_top + 50.0, 338.0, 52.0);
        p.rect(
            plus_rect,
            theme::cr(8.0),
            OK_SOFT,
            Stroke::NONE,
            StrokeKind::Inside,
        );
        p.line_segment(
            [c.pt(26.0, d_top + 54.0), c.pt(26.0, d_top + 98.0)],
            Stroke::new(2.0, OK),
        );
        let plus_txt = format!("＋ {}", demo::AI_DIFF_PLUS);
        widgets::paragraph(
            &p,
            c.rect(38.0, d_top + 58.0, 320.0, 44.0),
            &plus_txt,
            c.px(11.5),
            OK,
            c.px(18.0),
        );

        // 依据行
        widgets::paragraph(
            &p,
            c.rect(26.0, 590.0, 336.0, 34.0),
            demo::AI_DRAFT_BASIS,
            c.px(9.8),
            DIM,
            c.px(15.0),
        );
        text(
            &p,
            c.pt(26.0, 630.0),
            Align2::LEFT_CENTER,
            "只写入个人笔记；总库改动走「提交把关台」。",
            c.px(9.8),
            DIM,
        );

        // 状态标记 + 按钮
        match st.diff_state {
            DiffState::Pending => {
                let b1 = widgets::button(
                    ui,
                    c.rect(26.0, 650.0, 92.0, 34.0),
                    "再改一版",
                    ButtonKind::Ghost,
                    st.reduce_motion,
                    true,
                );
                let b2 = widgets::button(
                    ui,
                    c.rect(124.0, 650.0, 72.0, 34.0),
                    "撤销",
                    ButtonKind::Ghost,
                    st.reduce_motion,
                    true,
                );
                let b3 = widgets::button(
                    ui,
                    c.rect(202.0, 650.0, 164.0, 34.0),
                    "写入笔记",
                    ButtonKind::Primary,
                    st.reduce_motion,
                    true,
                );
                if b1.clicked() {
                    st.toast.show("已重新生成草稿（演示）");
                }
                if b2.clicked() {
                    st.diff_state = DiffState::Undone;
                    st.toast.show("已撤销草稿");
                }
                if b3.clicked() {
                    st.diff_state = DiffState::Applied;
                    st.toast.show("已写入个人笔记 · 可撤销");
                }
            }
            DiffState::Applied => {
                widgets::pill(
                    &p,
                    c.rect(26.0, 654.0, 112.0, 22.0),
                    "已应用 · 可撤销",
                    OK,
                    OK_SOFT,
                    Some(with_alpha(OK, 90)),
                    c.px(9.5),
                );
                let b1 = widgets::button(
                    ui,
                    c.rect(240.0, 650.0, 60.0, 34.0),
                    "撤销",
                    ButtonKind::Ghost,
                    st.reduce_motion,
                    true,
                );
                let b2 = widgets::button(
                    ui,
                    c.rect(304.0, 650.0, 62.0, 34.0),
                    "已写入",
                    ButtonKind::Primary,
                    st.reduce_motion,
                    false,
                );
                if b1.clicked() {
                    st.diff_state = DiffState::Undone;
                    st.toast.show("已撤销 · 恢复草稿");
                }
                let _ = b2;
            }
            DiffState::Undone => {
                widgets::pill(
                    &p,
                    c.rect(26.0, 654.0, 70.0, 22.0),
                    "已撤销",
                    MUTED,
                    PANEL2,
                    Some(LINE),
                    c.px(9.5),
                );
                let b1 = widgets::button(
                    ui,
                    c.rect(202.0, 650.0, 164.0, 34.0),
                    "重新写入",
                    ButtonKind::Primary,
                    st.reduce_motion,
                    true,
                );
                if b1.clicked() {
                    st.diff_state = DiffState::Applied;
                    st.toast.show("已写入个人笔记 · 可撤销");
                }
            }
        }
    }

    // ---- 底部输入条（tabbar 上方）----
    let input = c.rect(14.0, 708.0, 318.0, 42.0);
    text_field(
        ui,
        c,
        &p,
        input,
        &mut st.note_input,
        if remote_mode {
            "写一条个人笔记，点「写」存入服务端"
        } else {
            "写点什么，或长按正文选一段问派蒙"
        },
        12.0,
    );
    let ask = widgets::button(
        ui,
        c.rect(338.0, 708.0, 38.0, 42.0),
        if remote_mode { "写" } else { "问" },
        ButtonKind::Soft,
        st.reduce_motion,
        true,
    );
    if ask.clicked() {
        if remote_mode {
            let content = st.note_input.trim().to_owned();
            if content.is_empty() {
                st.toast.show("先写点内容再写入笔记");
            } else if st.create_remote_note(content) {
                // 投递成功才清空输入；投递失败时保留用户输入。
                st.note_input.clear();
            }
        } else {
            st.goto(Screen::Paimon);
        }
    }

    tabbar(ui, c, &p, st);
}

/// UTC ISO 时间截短成 `YYYY-MM-DD HH:MM`（其余原样）。
fn short_time(ts: &str) -> String {
    // 只对 ASCII 时间戳按字节切片（非 ASCII 输入原样返回，避免在 char 边界 panic）。
    if ts.is_ascii() && ts.len() >= 16 {
        format!("{} {}", &ts[..10], &ts[11..16])
    } else {
        ts.to_owned()
    }
}

/// M-04 问派蒙浮层（背景为笔记页）。
pub fn draw_paimon(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    // 背景：笔记页（不带 tabbar 响应：遮罩会盖住）
    draw_notes(ui, c, st);
    let p = ui.painter().with_clip_rect(c.bounds());

    let t = ease_out_cubic(st.screen_anim.value());
    let top = 844.0 - 540.0 * t;
    let scrim = c.rect(0.0, 0.0, 390.0, top);
    p.rect_filled(
        scrim,
        0.0,
        with_alpha(Color32::from_rgb(2, 6, 20), (140.0 * t) as u8),
    );
    if ui
        .interact(scrim, ui.scope_id().with("paimon-scrim"), Sense::click())
        .clicked()
    {
        st.back();
    }

    let sheet = c.rect(0.0, top, 390.0, 540.0);
    p.rect(
        sheet,
        theme::cr(22.0),
        Color32::from_rgb(11, 21, 50),
        Stroke::new(1.0, LINE),
        StrokeKind::Inside,
    );
    p.rect_filled(
        c.rect(171.0, top + 9.0, 48.0, 4.0),
        theme::cr(2.0),
        with_alpha(MUTED, 120),
    );

    text(
        &p,
        c.pt(18.0, top + 38.0),
        Align2::LEFT_CENTER,
        "问派蒙",
        c.px(20.0),
        INK,
    );
    let ai_label = if st.ai_connected {
        "AI 已配置 · 本地 API ⌄"
    } else {
        "未连接 AI · 点此配置"
    };
    let pill_w = widgets::estimate_text_width(ai_label, 10.0) + 20.0;
    let pill_rect = c.rect(376.0 - pill_w, top + 27.0, pill_w, 22.0);
    let pill_resp = ui.interact(
        pill_rect,
        ui.scope_id().with("paimon-ai-pill"),
        Sense::click(),
    );
    if st.ai_connected {
        widgets::pill(
            &p,
            pill_rect,
            ai_label,
            SKY,
            SKY_SOFT,
            Some(with_alpha(SKY, 100)),
            c.px(10.0),
        );
    } else {
        widgets::pill(
            &p,
            pill_rect,
            ai_label,
            WARN,
            with_alpha(WARN, 24),
            Some(with_alpha(WARN, 120)),
            c.px(10.0),
        );
    }
    if pill_resp.clicked() {
        st.ai_connected = !st.ai_connected;
        st.paimon_failed = false;
        st.toast.show(if st.ai_connected {
            "已连接本地 API（演示）"
        } else {
            "已切换为未连接 AI"
        });
    }

    // 上下文 chips
    let mut x = 14.0;
    for (i, chip) in demo::PAIMON_CHIPS.iter().enumerate() {
        let label = format!("{chip} ×");
        let w = widgets::estimate_text_width(&label, 9.5) + 16.0;
        let rect = c.rect(x, top + 62.0, w, 24.0);
        let resp = ui.interact(rect, ui.scope_id().with(("paimon-chip", i)), Sense::click());
        p.rect(
            rect,
            theme::cr(12.0),
            with_alpha(VIOLET, 22),
            Stroke::new(1.0, with_alpha(VIOLET, 90)),
            StrokeKind::Inside,
        );
        text(
            &p,
            rect.center(),
            Align2::CENTER_CENTER,
            &label,
            c.px(9.5),
            VIOLET,
        );
        if resp.clicked() {
            st.toast.show("已移除上下文（演示）");
        }
        x += w + 6.0;
    }
    let add_rect = c.rect(x, top + 62.0, 62.0, 24.0);
    let add_resp = ui.interact(
        add_rect,
        ui.scope_id().with("paimon-add-ctx"),
        Sense::click(),
    );
    p.rect(
        add_rect,
        theme::cr(12.0),
        PANEL2,
        Stroke::new(1.0, LINE),
        StrokeKind::Inside,
    );
    text(
        &p,
        add_rect.center(),
        Align2::CENTER_CENTER,
        "＋ 加上下文",
        c.px(9.5),
        if add_resp.hovered() { INK } else { MUTED },
    );
    if add_resp.clicked() {
        st.toast.show("已添加上下文（演示）");
    }

    // 引用句
    text(
        &p,
        c.pt(18.0, top + 104.0),
        Align2::LEFT_CENTER,
        "「内力远大于外力时可近似守恒」",
        c.px(10.0),
        DIM,
    );

    // 用户气泡（右对齐）
    let q_rect = c.rect(120.0, top + 120.0, 256.0, 42.0);
    p.rect(
        q_rect,
        theme::cr(14.0),
        with_alpha(SKY, 34),
        Stroke::new(1.0, with_alpha(SKY, 80)),
        StrokeKind::Inside,
    );
    widgets::paragraph(
        &p,
        c.rect(132.0, top + 127.0, 232.0, 32.0),
        demo::PAIMON_QUESTION,
        c.px(11.5),
        INK,
        c.px(18.0),
    );

    // AI 回答卡
    let ans_rect = c.rect(14.0, top + 174.0, 362.0, 204.0);
    widgets::card(
        &p,
        ans_rect,
        15.0,
        with_alpha(PANEL, 230),
        Some(with_alpha(VIOLET, 60)),
    );
    if !st.ai_connected {
        // 未连接 AI 降级态
        let bar = c.rect(26.0, top + 186.0, 338.0, 34.0);
        p.rect(
            bar,
            theme::cr(8.0),
            with_alpha(WARN, 22),
            Stroke::new(1.0, with_alpha(WARN, 100)),
            StrokeKind::Inside,
        );
        widgets::dot_label(
            &p,
            c.pt(40.0, top + 203.0),
            WARN,
            copy::AI_DISCONNECTED,
            c.px(11.0),
            WARN,
        );
        widgets::paragraph(
            &p,
            c.rect(26.0, top + 234.0, 336.0, 120.0),
            "未连接 AI，暂时无法生成回答。可到设置里配置本地 API；知识总结卡与个人笔记仍可正常使用，离线内容不受影响。",
            c.px(12.5),
            MUTED,
            c.px(21.0),
        );
    } else if st.paimon_failed {
        let bar = c.rect(26.0, top + 186.0, 338.0, 34.0);
        p.rect(
            bar,
            theme::cr(8.0),
            DANGER_SOFT,
            Stroke::new(1.0, with_alpha(DANGER, 100)),
            StrokeKind::Inside,
        );
        widgets::dot_label(
            &p,
            c.pt(40.0, top + 203.0),
            DANGER,
            "请求失败 · 请检查本地 API 地址与密钥后重试",
            c.px(10.5),
            DANGER,
        );
        let retry = widgets::button(
            ui,
            c.rect(26.0, top + 236.0, 96.0, 34.0),
            "重试",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.paimon_failed = false;
            st.answer_anim.snap(0.0);
            st.answer_anim.set_target(1.0);
            st.toast.show("正在重试…（演示）");
        }
    } else {
        widgets::pill(
            &p,
            c.rect(26.0, top + 186.0, 54.0, 20.0),
            "AI 生成",
            VIOLET,
            VIOLET_SOFT,
            Some(with_alpha(VIOLET, 110)),
            c.px(9.2),
        );
        text(
            &p,
            c.pt(88.0, top + 196.0),
            Align2::LEFT_CENTER,
            "参考解析，非高考评分口径",
            c.px(9.8),
            MUTED,
        );
        // 打字机正文
        let shown = widgets::typewriter(demo::PAIMON_ANSWER, st.answer_anim.value());
        widgets::paragraph(
            &p,
            c.rect(26.0, top + 216.0, 336.0, 110.0),
            &shown,
            c.px(12.5),
            INK2,
            c.px(21.0),
        );
        widgets::paragraph(
            &p,
            c.rect(26.0, top + 336.0, 336.0, 34.0),
            demo::PAIMON_BASIS,
            c.px(9.5),
            DIM,
            c.px(15.0),
        );
        // 光标闪烁（打字未完成时）
        if st.answer_anim.is_animating() && !st.reduce_motion {
            let blink = ((st.time * 2.4).sin() * 0.5 + 0.5) > 0.5;
            if blink {
                p.rect_filled(
                    c.rect(
                        26.0 + 336.0 * st.answer_anim.value().clamp(0.0, 1.0),
                        top + 218.0,
                        2.0,
                        14.0,
                    ),
                    1.0,
                    VIOLET,
                );
            }
        }
    }

    // 建议动作
    let actions_enabled = st.ai_connected && !st.paimon_failed;
    let mut ax = 14.0;
    for (i, action) in demo::PAIMON_ACTIONS.iter().enumerate() {
        let w = widgets::estimate_text_width(action, 10.0) + 22.0;
        let rect = c.rect(ax, top + 388.0, w, 30.0);
        let resp = widgets::button(
            ui,
            rect,
            action,
            ButtonKind::Soft,
            st.reduce_motion,
            actions_enabled,
        );
        if resp.clicked() {
            st.toast
                .show(format!("{} · 演示（写入个人笔记草稿）", action));
        }
        let _ = i;
        ax += w + 6.0;
    }

    // 输入条
    let input = c.rect(14.0, top + 476.0, 300.0, 42.0);
    text_field(
        ui,
        c,
        &p,
        input,
        &mut st.paimon_input,
        "问派蒙，或先选一段文字",
        12.0,
    );
    let send = widgets::button(
        ui,
        c.rect(322.0, top + 476.0, 54.0, 42.0),
        "发送",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if send.clicked() {
        if !st.ai_connected {
            st.toast.show(copy::AI_DISCONNECTED);
        } else if st.paimon_input.trim().is_empty() {
            st.toast.show("先输入问题或选中一段文字");
        } else {
            st.paimon_input.clear();
            st.toast.show("已发送（演示）");
        }
    }

    let _ = (GOLD, PANEL_SOLID, SCRIM);
}
