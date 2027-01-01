//! M-03 手机笔记（M-04 问派蒙浮层在 `pages/paimon.rs`）。

use egui::{Align2, Stroke, StrokeKind, Ui};

use crate::canvas::Canvas;
use crate::demo;
use crate::pages::{self, tabbar, text_field};
use crate::state::{AppState, DiffState, Screen};
use q1_ui::theme::{
    self, DANGER, DANGER_SOFT, DIM, INK, INK2, LINE, MUTED, OK, OK_SOFT, PANEL, PANEL2, SKY,
    VIOLET, VIOLET_SOFT,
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
    let remote_notes: Vec<(String, String, String, String, String)> = if remote_mode {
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
                            n.get("id")
                                .and_then(|v| v.as_str())
                                .unwrap_or("")
                                .to_owned(),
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
    if remote_mode
        && let Some(id) = st.note_edit_id.clone()
        && !remote_notes.iter().any(|n| n.0 == id)
    {
        // 正在编辑的笔记已不在最新列表（被删除/换节点）：退出编辑态。
        st.note_edit_id = None;
    }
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
        for (i, (nid, title, content, updated, status)) in remote_notes.iter().take(2).enumerate() {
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
                if st.note_edit_id.as_deref() == Some(nid.as_str()) {
                    "编辑中"
                } else {
                    "个人笔记"
                },
                MUTED,
                PANEL2,
                Some(LINE),
                c.px(9.0),
            );
            // 编辑 / 删除（两步确认，避免误删）。
            let editing = st.note_edit_id.as_deref() == Some(nid.as_str());
            let edit_btn = widgets::button(
                ui,
                c.rect(266.0, y + 152.0, 44.0, 26.0),
                if editing { "取消" } else { "改" },
                ButtonKind::Ghost,
                st.reduce_motion,
                true,
            );
            if edit_btn.clicked() {
                st.note_delete_confirm = None;
                if editing {
                    st.note_edit_id = None;
                    st.note_input.clear();
                    st.toast.show("已退出编辑");
                } else {
                    st.note_edit_id = Some(nid.clone());
                    st.note_input = content.clone();
                    st.toast.show("编辑模式：改完点底部「存」");
                }
            }
            let confirming = st.note_delete_confirm.as_deref() == Some(nid.as_str());
            let del_btn = widgets::button(
                ui,
                c.rect(316.0, y + 152.0, if confirming { 58.0 } else { 44.0 }, 26.0),
                if confirming { "确认删" } else { "删" },
                if confirming {
                    ButtonKind::Danger
                } else {
                    ButtonKind::Ghost
                },
                st.reduce_motion,
                true,
            );
            if del_btn.clicked() {
                if confirming {
                    st.delete_remote_note(nid.clone());
                } else {
                    st.note_delete_confirm = Some(nid.clone());
                    st.toast.show("再点一次「确认删」删除这条笔记");
                }
            }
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
    let editing_note = remote_mode && st.note_edit_id.is_some();
    text_field(
        ui,
        c,
        &p,
        input,
        &mut st.note_input,
        if editing_note {
            "修改这条个人笔记，点「存」保存"
        } else if remote_mode {
            "写一条个人笔记，点「写」存入服务端"
        } else {
            "写点什么，或长按正文选一段问派蒙"
        },
        12.0,
    );
    let ask = widgets::button(
        ui,
        c.rect(338.0, 708.0, 38.0, 42.0),
        if editing_note {
            "存"
        } else if remote_mode {
            "写"
        } else {
            "问"
        },
        ButtonKind::Soft,
        st.reduce_motion,
        true,
    );
    if ask.clicked() {
        if remote_mode {
            let content = st.note_input.trim().to_owned();
            if let Some(note_id) = st.note_edit_id.clone() {
                if content.is_empty() {
                    st.toast.show("先写点内容再保存笔记");
                } else if st.update_remote_note(note_id, content) {
                    // 投递成功才清空输入并退出编辑态；失败时保留用户输入。
                    st.note_input.clear();
                    st.note_edit_id = None;
                }
            } else if content.is_empty() {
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
