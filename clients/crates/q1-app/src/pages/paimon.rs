//! M-04 问派蒙浮层：本地 OpenAI 兼容 AI（仅内存配置、后台线程调用）+ 未配置/失败时演示降级。
//!
//! - 不预置任何服务商、密钥或默认云端地址；配置在浮层内填写（地址 / 模型 / 密钥掩码），
//!   只保存在本次运行内存（`AiState`），由 `AppState::configure_ai` 同步给独立 AI 线程。
//! - 回答区三态：真实回复（打字机）/ 等待中（spinner）/ 失败（脱敏错误 + 重试 + 改用演示回答）。
//! - 未配置：「演示回答」或（设置页关闭演示回答时）「未连接 AI」降级条 + 去配置引导。
//! - 首次/切换接口地址时提示「将向所填地址发送必要上下文」；输入条上方常驻出网对象提示。

use egui::{Align2, Color32, Painter, Sense, Stroke, StrokeKind, Ui};

use crate::ai::{clip_chars, host_of};
use crate::canvas::Canvas;
use crate::demo;
use crate::pages::{self, notes::draw_notes, password_field, text_field};
use crate::state::AppState;
use q1_ui::copy;
use q1_ui::motion::ease_out_cubic;
use q1_ui::theme::{
    self, DANGER, DANGER_SOFT, DIM, INK, INK2, LINE, MUTED, OK, PANEL, PANEL2, SKY, SKY_SOFT,
    VIOLET, VIOLET_SOFT, WARN,
};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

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
        return;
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

    // 右上角状态 pill：配置面板开/关入口。
    let pill_label = if st.ai.configured {
        format!("{} · 已配置 ⌄", clip_chars(st.ai.model.trim(), 12))
    } else if st.ai_connected {
        "未配置 AI · 点此配置".to_owned()
    } else {
        "未连接 AI · 点此配置".to_owned()
    };
    let pill_w = widgets::estimate_text_width(&pill_label, 10.0) + 22.0;
    let pill_rect = c.rect(376.0 - pill_w, top + 27.0, pill_w, 22.0);
    let pill_resp = ui.interact(
        pill_rect,
        ui.scope_id().with("paimon-ai-pill"),
        Sense::click(),
    );
    if st.ai.configured {
        widgets::pill(
            &p,
            pill_rect,
            &pill_label,
            SKY,
            SKY_SOFT,
            Some(with_alpha(SKY, 100)),
            c.px(10.0),
        );
    } else {
        widgets::pill(
            &p,
            pill_rect,
            &pill_label,
            WARN,
            with_alpha(WARN, 24),
            Some(with_alpha(WARN, 120)),
            c.px(10.0),
        );
    }
    if pill_resp.clicked() {
        st.ai.config_open = !st.ai.config_open;
    }

    if st.ai.config_open {
        draw_config(ui, c, &p, st, top);
    } else {
        draw_chat_area(ui, c, &p, st, top);
    }

    // 输入条（两种模式下都保留：配置保存后可立即提问）。
    let input = c.rect(14.0, top + 476.0, 300.0, 42.0);
    let hint = if st.ai.configured {
        "问派蒙（将发往所填地址）"
    } else {
        "问派蒙，或先选一段文字"
    };
    text_field(ui, c, &p, input, &mut st.paimon_input, hint, 12.0);
    let send = widgets::button(
        ui,
        c.rect(322.0, top + 476.0, 54.0, 42.0),
        "发送",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if send.clicked() {
        st.send_paimon();
    }
}

/// 浮层内配置面板：地址 / 模型 / 密钥（掩码）+ 出网提示 + 保存/清空/收起。
fn draw_config(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState, top: f32) {
    let card = c.rect(14.0, top + 62.0, 362.0, 394.0);
    widgets::card(
        p,
        card,
        14.0,
        with_alpha(PANEL, 235),
        Some(with_alpha(VIOLET, 70)),
    );
    text(
        p,
        c.pt(26.0, top + 80.0),
        Align2::LEFT_CENTER,
        "本地 API 配置 · 仅本次运行内存",
        c.px(11.5),
        INK,
    );
    widgets::paragraph(
        p,
        c.rect(26.0, top + 92.0, 338.0, 40.0),
        "不预置任何服务商与密钥；地址、模型、密钥只保存在内存，不写盘、不写日志、不上传服务端。",
        c.px(9.0),
        DIM,
        c.px(13.5),
    );
    text(
        p,
        c.pt(26.0, top + 150.0),
        Align2::LEFT_CENTER,
        "接口地址（OpenAI 兼容）",
        c.px(9.5),
        MUTED,
    );
    pages::text_field(
        ui,
        c,
        p,
        c.rect(14.0, top + 158.0, 362.0, 36.0),
        &mut st.ai.base_url,
        "如 https://host/v1 或本机地址",
        11.5,
    );
    text(
        p,
        c.pt(26.0, top + 206.0),
        Align2::LEFT_CENTER,
        "模型",
        c.px(9.5),
        MUTED,
    );
    pages::text_field(
        ui,
        c,
        p,
        c.rect(14.0, top + 214.0, 362.0, 36.0),
        &mut st.ai.model,
        "模型名（如自建网关的模型 ID）",
        11.5,
    );
    text(
        p,
        c.pt(26.0, top + 262.0),
        Align2::LEFT_CENTER,
        "API Key（可空 · 仅内存 · 掩码）",
        c.px(9.5),
        MUTED,
    );
    password_field(
        ui,
        c,
        p,
        c.rect(14.0, top + 270.0, 362.0, 36.0),
        &mut st.ai.api_key,
        "API Key（不写日志 / 不落盘）",
    );

    // 出网提示条（首次/切换地址都会提示：将向所填地址发送必要上下文）。
    let nrect = c.rect(14.0, top + 316.0, 362.0, 50.0);
    p.rect(
        nrect,
        theme::cr(10.0),
        with_alpha(VIOLET, 20),
        Stroke::new(1.0, with_alpha(VIOLET, 80)),
        StrokeKind::Inside,
    );
    widgets::paragraph(
        p,
        c.rect(26.0, top + 321.0, 338.0, 42.0),
        &st.ai.notice_text(),
        c.px(8.6),
        VIOLET,
        c.px(13.0),
    );

    let save = widgets::button(
        ui,
        c.rect(14.0, top + 374.0, 176.0, 38.0),
        "保存并启用",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if save.clicked() {
        st.configure_ai();
    }
    let clear = widgets::button(
        ui,
        c.rect(198.0, top + 374.0, 84.0, 38.0),
        "清空",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if clear.clicked() {
        st.clear_ai_config();
    }
    let close = widgets::button(
        ui,
        c.rect(290.0, top + 374.0, 86.0, 38.0),
        "收起",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if close.clicked() {
        st.ai.config_open = false;
    }
    if let Some(err) = st.ai.last_error.clone() {
        widgets::paragraph(
            p,
            c.rect(26.0, top + 420.0, 338.0, 28.0),
            &clip_chars(&err, 64),
            c.px(8.8),
            DANGER,
            c.px(13.0),
        );
    } else {
        text(
            p,
            c.pt(26.0, top + 428.0),
            Align2::LEFT_CENTER,
            if st.ai.configured {
                "当前：已启用（改完点「保存并启用」生效）"
            } else {
                "当前：未配置（保存后即可向所填地址提问）"
            },
            c.px(8.8),
            DIM,
        );
    }
}

/// 对话区：上下文 chips、问题气泡、回答卡（真实/等待/失败/演示/降级）、动作行、出网提示。
fn draw_chat_area(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState, top: f32) {
    let real_node = if st.remote.is_ready() {
        st.remote_nodes
            .get(st.selected_star)
            .or_else(|| st.remote_nodes.first())
    } else {
        None
    };
    let node_label = match real_node {
        Some(n) => format!("{} · 知识总结", clip_chars(&n.name, 6)),
        None => "动量守恒 · 知识总结".to_owned(),
    };
    let note_count = if st.remote.is_ready() {
        let nid = st.current_remote_node_id();
        st.remote
            .data
            .as_ref()
            .map(|d| {
                d.notes
                    .iter()
                    .filter(|n| {
                        nid.is_some() && n.get("node_id").and_then(|v| v.as_str()) == nid.as_deref()
                    })
                    .count()
            })
            .unwrap_or(0)
    } else {
        1
    };
    let note_label = format!("我的笔记 · {note_count} 条");

    // ---- 上下文 chips（点按开关；只发送开启的上下文）----
    let chips: [(&str, bool, bool); 2] = [
        (&node_label, st.ai.ctx_node, true),
        (&note_label, st.ai.ctx_note, false),
    ];
    let mut x = 14.0;
    for (i, (label, on, is_node)) in chips.iter().enumerate() {
        let shown = format!("{} {}", label, if *on { "×" } else { "＋" });
        let w = widgets::estimate_text_width(&shown, 9.5) + 16.0;
        let rect = c.rect(x, top + 62.0, w, 24.0);
        let resp = ui.interact(rect, ui.scope_id().with(("paimon-chip", i)), Sense::click());
        let (fg, bg, bd) = if *on {
            (VIOLET, with_alpha(VIOLET, 22), with_alpha(VIOLET, 90))
        } else {
            (MUTED, PANEL2, LINE)
        };
        p.rect(
            rect,
            theme::cr(12.0),
            bg,
            Stroke::new(1.0, bd),
            StrokeKind::Inside,
        );
        text(
            p,
            rect.center(),
            Align2::CENTER_CENTER,
            &shown,
            c.px(9.5),
            fg,
        );
        if resp.clicked() {
            let now_on = if *is_node {
                st.ai.ctx_node = !st.ai.ctx_node;
                st.ai.ctx_node
            } else {
                st.ai.ctx_note = !st.ai.ctx_note;
                st.ai.ctx_note
            };
            st.toast.show(if now_on {
                "上下文已加入 · 将随问题发送"
            } else {
                "上下文已移除 · 不会发送"
            });
        }
        x += w + 6.0;
    }
    let add_rect = c.rect(x, top + 62.0, 66.0, 24.0);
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
        p,
        add_rect.center(),
        Align2::CENTER_CENTER,
        "＋ 加上下文",
        c.px(9.5),
        if add_resp.hovered() { INK } else { MUTED },
    );
    if add_resp.clicked() {
        st.ai.ctx_node = true;
        st.ai.ctx_note = true;
        st.toast.show("已带上节点与笔记上下文");
    }

    // ---- 引用句（真实节点用概念正文；演示用固定句）----
    let quote = match real_node {
        Some(n) if !n.concept.is_empty() => format!("「{}」", clip_chars(&n.concept, 24)),
        Some(_) => "「该节点暂无概念正文」".to_owned(),
        None => "「内力远大于外力时可近似守恒」".to_owned(),
    };
    text(
        p,
        c.pt(18.0, top + 104.0),
        Align2::LEFT_CENTER,
        &quote,
        c.px(10.0),
        DIM,
    );

    // ---- 用户气泡（右对齐）：最近一次提问；未提问时显示演示问题 ----
    let question = if st.ai.last_question.is_empty() {
        demo::PAIMON_QUESTION.to_owned()
    } else {
        clip_chars(&st.ai.last_question, 56)
    };
    let q_rect = c.rect(120.0, top + 120.0, 256.0, 42.0);
    p.rect(
        q_rect,
        theme::cr(14.0),
        with_alpha(SKY, 34),
        Stroke::new(1.0, with_alpha(SKY, 80)),
        StrokeKind::Inside,
    );
    widgets::paragraph(
        p,
        c.rect(132.0, top + 127.0, 232.0, 32.0),
        &question,
        c.px(11.5),
        INK,
        c.px(18.0),
    );

    // ---- 回答卡 ----
    let ans_rect = c.rect(14.0, top + 174.0, 362.0, 204.0);
    widgets::card(
        p,
        ans_rect,
        15.0,
        with_alpha(PANEL, 230),
        Some(with_alpha(VIOLET, 60)),
    );
    let demo_mode = !st.ai.configured || st.ai.demo_fallback;
    if st.ai.busy {
        widgets::spinner(
            p,
            c.pt(195.0, top + 246.0),
            c.px(18.0),
            c.px(2.6),
            st.time,
            SKY,
        );
        text(
            p,
            c.pt(195.0, top + 290.0),
            Align2::CENTER_CENTER,
            format!("正在请求 {}…", clip_chars(st.ai.model.trim(), 18)),
            c.px(12.0),
            INK,
        );
        text(
            p,
            c.pt(195.0, top + 314.0),
            Align2::CENTER_CENTER,
            "后台线程请求中 · 不阻塞界面",
            c.px(9.5),
            MUTED,
        );
    } else if !demo_mode && st.ai.last_error.is_some() {
        let err = st.ai.last_error.clone().unwrap_or_default();
        widgets::dot_label(
            p,
            c.pt(26.0, top + 198.0),
            DANGER,
            "请求失败（已脱敏）",
            c.px(10.5),
            DANGER,
        );
        widgets::paragraph(
            p,
            c.rect(26.0, top + 212.0, 336.0, 48.0),
            &clip_chars(&err, 76),
            c.px(10.0),
            INK2,
            c.px(16.0),
        );
        let retry = widgets::button(
            ui,
            c.rect(26.0, top + 268.0, 96.0, 34.0),
            "重试",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.retry_ai_question();
        }
        let demo_btn = widgets::button(
            ui,
            c.rect(130.0, top + 268.0, 116.0, 34.0),
            "改用演示回答",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if demo_btn.clicked() {
            st.use_demo_answer();
        }
        let cfg_btn = widgets::button(
            ui,
            c.rect(254.0, top + 268.0, 108.0, 34.0),
            "改配置",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if cfg_btn.clicked() {
            st.ai.config_open = true;
        }
        widgets::paragraph(
            p,
            c.rect(26.0, top + 316.0, 336.0, 40.0),
            "可重试、改用演示回答，或点右上角改接口地址 / 模型 / 密钥。",
            c.px(9.2),
            DIM,
            c.px(14.0),
        );
    } else if demo_mode {
        if st.paimon_failed && !st.ai.configured {
            // Q1_PAIMON_FAILED 验收：演示失败态。
            let bar = c.rect(26.0, top + 186.0, 338.0, 34.0);
            p.rect(
                bar,
                theme::cr(8.0),
                DANGER_SOFT,
                Stroke::new(1.0, with_alpha(DANGER, 100)),
                StrokeKind::Inside,
            );
            widgets::dot_label(
                p,
                c.pt(40.0, top + 203.0),
                DANGER,
                "请求失败 · 请检查本地 API 地址与密钥后重试",
                c.px(10.0),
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
                st.toast.show("已重试（演示）· 未配置真实 AI 接口");
            }
            text(
                p,
                c.pt(134.0, top + 253.0),
                Align2::LEFT_CENTER,
                "演示失败态 · 点右上角配置真实接口",
                c.px(9.2),
                DIM,
            );
        } else if !st.ai_connected {
            // 未配置真实接口且演示回答被关闭 → 降级条 + 引导配置。
            let bar = c.rect(26.0, top + 186.0, 338.0, 34.0);
            p.rect(
                bar,
                theme::cr(8.0),
                with_alpha(WARN, 22),
                Stroke::new(1.0, with_alpha(WARN, 100)),
                StrokeKind::Inside,
            );
            widgets::dot_label(
                p,
                c.pt(40.0, top + 203.0),
                WARN,
                copy::AI_DISCONNECTED,
                c.px(10.5),
                WARN,
            );
            widgets::paragraph(
                p,
                c.rect(26.0, top + 232.0, 336.0, 96.0),
                "未配置真实 AI 接口，也未启用演示回答。点右上角或下方「去配置」填写本地/云端 OpenAI 兼容接口（仅内存保存、不预置密钥）；知识总结卡与个人笔记不受影响。",
                c.px(11.0),
                MUTED,
                c.px(18.0),
            );
            let go = widgets::button(
                ui,
                c.rect(26.0, top + 330.0, 96.0, 34.0),
                "去配置",
                ButtonKind::Primary,
                st.reduce_motion,
                true,
            );
            if go.clicked() {
                st.ai.config_open = true;
            }
        } else {
            // 演示回答（明确标注演示；不冒充真实 AI）。
            widgets::pill(
                p,
                c.rect(26.0, top + 186.0, 60.0, 20.0),
                "演示回答",
                WARN,
                with_alpha(WARN, 24),
                Some(with_alpha(WARN, 110)),
                c.px(9.2),
            );
            text(
                p,
                c.pt(94.0, top + 196.0),
                Align2::LEFT_CENTER,
                "未配置真实 AI 接口 · 自编演示数据",
                c.px(9.6),
                MUTED,
            );
            let shown = widgets::typewriter(demo::PAIMON_ANSWER, st.answer_anim.value());
            widgets::paragraph(
                p,
                c.rect(26.0, top + 214.0, 336.0, 84.0),
                &shown,
                c.px(12.0),
                INK2,
                c.px(20.0),
            );
            widgets::paragraph(
                p,
                c.rect(26.0, top + 306.0, 336.0, 60.0),
                "演示依据：自编示例。点右上角配置本地/云端 OpenAI 兼容接口后，这里显示真实回复。",
                c.px(9.2),
                DIM,
                c.px(14.5),
            );
            if st.answer_anim.is_animating() && !st.reduce_motion {
                let blink = ((st.time * 2.4).sin() * 0.5 + 0.5) > 0.5;
                if blink {
                    p.rect_filled(
                        c.rect(
                            26.0 + 336.0 * st.answer_anim.value().clamp(0.0, 1.0),
                            top + 216.0,
                            2.0,
                            14.0,
                        ),
                        1.0,
                        VIOLET,
                    );
                }
            }
        }
    } else if !st.ai.last_reply.is_empty() {
        // 真实回复（打字机 + 模型名 + 来源说明）。
        widgets::pill(
            p,
            c.rect(26.0, top + 186.0, 54.0, 20.0),
            "AI 生成",
            VIOLET,
            VIOLET_SOFT,
            Some(with_alpha(VIOLET, 110)),
            c.px(9.2),
        );
        let model_label = if st.ai.reply_model.is_empty() {
            st.ai.model.as_str()
        } else {
            st.ai.reply_model.as_str()
        };
        text(
            p,
            c.pt(88.0, top + 196.0),
            Align2::LEFT_CENTER,
            format!("{} · 仅作学习参考", clip_chars(model_label, 18)),
            c.px(9.5),
            MUTED,
        );
        let shown =
            widgets::typewriter(&clip_chars(&st.ai.last_reply, 150), st.answer_anim.value());
        widgets::paragraph(
            p,
            c.rect(26.0, top + 214.0, 336.0, 110.0),
            &shown,
            c.px(12.0),
            INK2,
            c.px(20.0),
        );
        widgets::paragraph(
            p,
            c.rect(26.0, top + 334.0, 336.0, 36.0),
            &format!(
                "来自 {} · 真实接口回复 · 仅发送了问题与所选上下文",
                host_of(&st.ai.base_url)
            ),
            c.px(9.2),
            DIM,
            c.px(14.0),
        );
    } else {
        // 已配置但还没提问过。
        widgets::dot_label(
            p,
            c.pt(26.0, top + 198.0),
            OK,
            &format!("已配置 {}", clip_chars(st.ai.model.trim(), 18)),
            c.px(10.5),
            OK,
        );
        widgets::paragraph(
            p,
            c.rect(26.0, top + 216.0, 336.0, 110.0),
            "在下方输入问题并点「发送」：真实请求在后台线程执行，回复会显示在这里。默认只带上你勾选的节点 / 笔记上下文。",
            c.px(11.5),
            MUTED,
            c.px(19.0),
        );
        widgets::paragraph(
            p,
            c.rect(26.0, top + 330.0, 336.0, 36.0),
            &format!("将向 {} 发送必要上下文", host_of(&st.ai.base_url)),
            c.px(9.2),
            DIM,
            c.px(14.0),
        );
    }

    // ---- 建议动作（演示动作；真实回复成功后也可点）----
    let actions_enabled = !st.ai.busy
        && !st.paimon_failed
        && (st.ai.configured || st.ai_connected)
        && !(st.ai.configured && st.ai.last_error.is_some() && !st.ai.demo_fallback);
    let mut ax = 14.0;
    for action in demo::PAIMON_ACTIONS.iter() {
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
        ax += w + 6.0;
    }

    // ---- 出网对象提示 / 未配置提示 ----
    if let Some(notice) = st.ai.short_notice() {
        text(
            p,
            c.pt(195.0, top + 430.0),
            Align2::CENTER_CENTER,
            clip_chars(&notice, 44),
            c.px(8.8),
            DIM,
        );
    } else if !st.ai.configured && st.ai_connected {
        text(
            p,
            c.pt(195.0, top + 430.0),
            Align2::CENTER_CENTER,
            "未配置真实 AI 接口 · 当前为自编演示回答",
            c.px(8.8),
            DIM,
        );
    }
}
