//! 设置页（服务端连接 / 验收用状态开关）与 P1 占位页。

use egui::{Align2, Color32, Painter, Sense, Stroke, StrokeKind, Ui};

use crate::canvas::Canvas;
use crate::pages;
use crate::remote::{self, RemoteStatus};
use crate::state::{AppState, Screen};
use q1_ui::motion::lerp;
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL, PANEL2, SKY};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 设置页：页签「服务端连接」（真实 API）/「演示开关」（验收用本地开关）。
pub fn draw_settings(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(ui, c, &p, "设置", Some("本地"), false) {
        st.back();
        return;
    }
    for (i, name) in ["服务端连接", "演示开关"].iter().enumerate() {
        let rect = c.rect(14.0 + i as f32 * 184.0, 84.0, 176.0, 34.0);
        let active = st.settings_tab == i as u8;
        let resp = widgets::chip(ui, rect, name, active, st.reduce_motion);
        if resp.clicked() {
            st.settings_tab = i as u8;
        }
    }
    if st.settings_tab == 0 {
        draw_connection(ui, c, &p, st);
    } else {
        draw_demo_switches(ui, c, &p, st);
    }
}

/// 服务端连接区：地址/用户名/密码 + 登录/注册/刷新/断开 + 真实连接状态与数据统计。
fn draw_connection(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    let connected = st.remote.is_connected();
    let connecting = st.remote.is_connecting();
    let (status_line, color) = match &st.remote.status {
        RemoteStatus::Offline => ("未连接 · 当前为演示数据".to_owned(), MUTED),
        RemoteStatus::Connecting => ("连接中…".to_owned(), SKY),
        RemoteStatus::Connected { username, role } => (format!("已连接：{username}（{role}）"), OK),
        RemoteStatus::Error(msg) => (format!("连接失败：{msg}"), DANGER),
    };

    let card = c.rect(14.0, 128.0, 362.0, 76.0);
    widgets::card(p, card, 12.0, with_alpha(PANEL, 220), Some(LINE));
    // 状态点随连接态闪烁（减少动效时静止）。
    let dot_phase = if connecting && !st.reduce_motion {
        0.45 + 0.55 * ((st.time * 4.0).sin() * 0.5 + 0.5)
    } else {
        1.0
    };
    widgets::dot_label(
        p,
        c.pt(28.0, 148.0),
        with_alpha(color, (color.a() as f32 * dot_phase) as u8),
        &status_line,
        c.px(11.0),
        color,
    );
    let stats = match &st.remote.data {
        Some(d) => format!(
            "节点 {} · 关系 {} · 笔记 {} · 新题型 {} · 选题单 {}",
            d.nodes.len(),
            d.edges.len(),
            d.notes.len(),
            d.new_question_types.len(),
            d.sheets.len()
        ),
        None => "连接后星图 / 笔记 / 回响使用真实数据；离线保持自编演示".to_owned(),
    };
    text(
        p,
        c.pt(28.0, 178.0),
        Align2::LEFT_CENTER,
        &stats,
        c.px(8.8),
        MUTED,
    );
    if let Some(n) = remote::to_redo(
        st.remote
            .data
            .as_ref()
            .and_then(|d| d.echo_summary.as_ref()),
    ) {
        text(
            p,
            c.pt(362.0, 178.0),
            Align2::RIGHT_CENTER,
            format!("回响待重做 {n}"),
            c.px(8.8),
            GOLD,
        );
    }

    text(
        p,
        c.pt(18.0, 222.0),
        Align2::LEFT_CENTER,
        "服务端地址",
        c.px(10.0),
        MUTED,
    );
    let url_rect = c.rect(14.0, 232.0, 362.0, 38.0);
    pages::text_field(
        ui,
        c,
        p,
        url_rect,
        &mut st.remote.base_url,
        "http://127.0.0.1:8000",
        12.0,
    );
    text(
        p,
        c.pt(18.0, 286.0),
        Align2::LEFT_CENTER,
        "用户名",
        c.px(10.0),
        MUTED,
    );
    let user_rect = c.rect(14.0, 296.0, 362.0, 38.0);
    pages::text_field(ui, c, p, user_rect, &mut st.remote.username, "用户名", 12.0);
    text(
        p,
        c.pt(18.0, 350.0),
        Align2::LEFT_CENTER,
        "密码（仅本次内存，不落盘、不写日志）",
        c.px(10.0),
        MUTED,
    );
    let pass_rect = c.rect(14.0, 360.0, 362.0, 38.0);
    pages::password_field(ui, c, p, pass_rect, &mut st.remote.password, "密码");

    let login_label = if connecting { "连接中…" } else { "登录" };
    let login = widgets::button(
        ui,
        c.rect(14.0, 412.0, 170.0, 42.0),
        login_label,
        ButtonKind::Primary,
        st.reduce_motion,
        !connecting,
    );
    if login.clicked() {
        st.remote.register = false;
        st.connect_remote();
    }
    let reg = widgets::button(
        ui,
        c.rect(192.0, 412.0, 184.0, 42.0),
        "注册并登录",
        ButtonKind::Ghost,
        st.reduce_motion,
        !connecting,
    );
    if reg.clicked() {
        st.remote.register = true;
        st.connect_remote();
    }

    if connected {
        let refresh = widgets::button(
            ui,
            c.rect(14.0, 462.0, 170.0, 38.0),
            "刷新数据",
            ButtonKind::Soft,
            st.reduce_motion,
            true,
        );
        if refresh.clicked() {
            st.refresh_remote();
        }
        let off = widgets::button(
            ui,
            c.rect(192.0, 462.0, 184.0, 38.0),
            "断开（回到演示）",
            ButtonKind::Danger,
            st.reduce_motion,
            true,
        );
        if off.clicked() {
            st.disconnect_remote();
        }
    }

    widgets::paragraph(
        p,
        c.rect(18.0, 512.0, 354.0, 80.0),
        "连接本地/局域网服务端后，星图、知识总结卡正文、个人笔记、回响、题目、刷题与批阅改用真实数据；断开即回到自编演示数据。不预置任何 AI provider 或密钥（问派蒙在浮层内单独配置、仅内存），密码只保留在本次进程内存。",
        c.px(9.5),
        DIM,
        c.px(15.5),
    );

    // 已连接时显示真实节点名（最多 6 个）。
    if let Some(d) = st.remote.data.as_ref() {
        let names: Vec<String> = d
            .nodes
            .iter()
            .filter_map(|n| n.get("name").and_then(|v| v.as_str()).map(str::to_owned))
            .take(6)
            .collect();
        if !names.is_empty() {
            let line = format!("真实节点：{}", names.join(" · "));
            widgets::paragraph(
                p,
                c.rect(18.0, 606.0, 354.0, 60.0),
                &line,
                c.px(9.2),
                MUTED,
                c.px(15.0),
            );
        }
    }
}

/// 演示开关（验收用；不写盘、不上传）。
fn draw_demo_switches(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState) {
    text(
        p,
        c.pt(18.0, 138.0),
        Align2::LEFT_CENTER,
        "验收用 · 本地演示开关（不写盘、不上传）",
        c.px(10.5),
        MUTED,
    );
    let rows: [(&str, &str, bool); 7] = [
        (
            "减少动效",
            "关闭全部装饰动画（星点呼吸、转场、按钮过渡）；计时仍走",
            st.reduce_motion,
        ),
        (
            "演示回答（未配置真实 AI 时）",
            "开：M-04 展示自编演示回答并标注；关：显示「未连接 AI」降级条",
            st.ai_connected,
        ),
        (
            "下次批阅：有评分细则",
            "关闭后 M-06 显示「参考解析，非高考评分口径」不给分",
            !st.no_rubric_next,
        ),
        ("空档案", "M-01 显示空态、M-03 显示空笔记", st.empty_archive),
        (
            "下次拍照模拟识别失败",
            "M-05 识别阶段后进入「识别失败」态",
            st.capture_fail_next,
        ),
        (
            "今日任务浮卡收起",
            "M-01 右下显示收起徽标",
            st.task_card_collapsed,
        ),
        (
            "笔记 AI 草稿已写入",
            "M-03 显示「已应用 · 可撤销」",
            st.diff_state == crate::state::DiffState::Applied,
        ),
    ];
    let mut y = 156.0;
    for (i, (title, desc, on)) in rows.iter().enumerate() {
        let rect = c.rect(14.0, y, 362.0, 64.0);
        widgets::card(p, rect, 12.0, with_alpha(PANEL, 220), Some(LINE));
        text(
            p,
            c.pt(26.0, y + 18.0),
            Align2::LEFT_CENTER,
            *title,
            c.px(12.0),
            INK,
        );
        text(
            p,
            c.pt(26.0, y + 40.0),
            Align2::LEFT_CENTER,
            *desc,
            c.px(9.0),
            MUTED,
        );
        if draw_toggle(
            ui,
            c,
            p,
            c.rect(318.0, y + 20.0, 46.0, 24.0),
            *on,
            st.reduce_motion,
            ("setting-toggle", i),
        ) {
            match i {
                0 => st.reduce_motion = !st.reduce_motion,
                1 => st.ai_connected = !st.ai_connected,
                2 => st.no_rubric_next = !st.no_rubric_next,
                3 => st.empty_archive = !st.empty_archive,
                4 => st.capture_fail_next = !st.capture_fail_next,
                5 => st.task_card_collapsed = !st.task_card_collapsed,
                6 => {
                    st.diff_state = if st.diff_state == crate::state::DiffState::Applied {
                        crate::state::DiffState::Pending
                    } else {
                        crate::state::DiffState::Applied
                    }
                }
                _ => {}
            }
        }
        y += 70.0;
    }

    text(
        p,
        c.pt(195.0, y + 22.0),
        Align2::CENTER_CENTER,
        "真实 AI 配置在 M-04 问派蒙浮层内（仅本次内存，不预置 provider / 密钥）",
        c.px(9.2),
        DIM,
    );
}

/// 自绘开关（轨道 + 圆点，带滑动动画）。
fn draw_toggle(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    rect: egui::Rect,
    on: bool,
    reduce: bool,
    id_salt: (&str, usize),
) -> bool {
    let id = ui.scope_id().with(id_salt);
    let resp = ui.interact(rect, id, Sense::click());
    let t = if reduce {
        if on { 1.0 } else { 0.0 }
    } else {
        ui.ctx().animate_bool_with_time(id.with("on"), on, 0.15)
    };
    let h = rect.height();
    let fill = widgets::mix(Color32::from_rgb(16, 28, 60), with_alpha(SKY, 70), t);
    let border = widgets::mix(LINE, SKY, t);
    p.rect(
        rect,
        theme::cr(h * 0.5),
        fill,
        Stroke::new(1.0, border),
        StrokeKind::Inside,
    );
    let knob_r = h * 0.5 - c.px(3.0);
    let x = lerp(rect.left() + h * 0.5, rect.right() - h * 0.5, t);
    let knob = egui::pos2(x, rect.center().y);
    p.circle_filled(knob, knob_r, widgets::mix(MUTED, INK, t));
    if t > 0.5 {
        p.circle_filled(knob, knob_r * 0.38, SKY);
    }
    resp.clicked()
}

/// P1 占位页（万卷库 / 回响 / 我的行囊）；已连接且有真实数据时显示真实列表摘要。
pub fn draw_placeholder(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    title: &str,
    subtitle: &str,
    note: &str,
) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(ui, c, &p, title, None, false) {
        st.back();
        return;
    }

    // 真实数据摘要（仅在线时）。每行 = (文本, 可选的回响条目 ID：可「推进一阶」)。
    let mut real_lines: Vec<(String, Option<String>)> = Vec::new();
    let mut real_subtitle: Option<String> = None;
    if let Some(d) = st.remote.data.as_ref().filter(|_| st.remote.is_ready()) {
        match title {
            "回响" => {
                // 总数以 /echo/summary 的 total 为准（echo_items 只是 limit=50 的一页）。
                let total = remote::echo_total(d.echo_summary.as_ref(), d.echo_items.len());
                real_subtitle = Some(format!(
                    "共 {} 条 · 待重做 {} 条",
                    total,
                    remote::to_redo(d.echo_summary.as_ref()).unwrap_or(0)
                ));
                for it in d.echo_items.iter().take(5) {
                    let item_id = it
                        .get("id")
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_owned();
                    let qid = it
                        .get("question_id")
                        .and_then(|v| v.as_str())
                        .unwrap_or("?");
                    let stage = it.get("stage").and_then(|v| v.as_u64()).unwrap_or(0);
                    let status = it.get("status").and_then(|v| v.as_str()).unwrap_or("");
                    // 已掌握/已丢弃的不再显示推进按钮（服务端也会拒绝非法推进）。
                    let advance =
                        if !item_id.is_empty() && !matches!(status, "mastered" | "dropped") {
                            Some(item_id)
                        } else {
                            None
                        };
                    real_lines.push((format!("{qid} · 第 {stage} 阶 · {status}"), advance));
                }
            }
            "万卷库" => {
                real_subtitle = Some(format!("新题型 {} 个", d.new_question_types.len()));
                for it in d.new_question_types.iter().take(5) {
                    let t = it.get("title").and_then(|v| v.as_str()).unwrap_or("?");
                    let status = it.get("status").and_then(|v| v.as_str()).unwrap_or("");
                    real_lines.push((format!("{t} · {status}"), None));
                }
            }
            _ => {}
        }
    }

    let card = c.rect(24.0, 220.0, 342.0, 236.0);
    widgets::card(&p, card, 22.0, with_alpha(PANEL, 225), Some(LINE));
    widgets::star_icon(&p, c.pt(195.0, 280.0), c.px(16.0), with_alpha(SKY, 150));
    text(
        &p,
        c.pt(195.0, 326.0),
        Align2::CENTER_CENTER,
        title,
        c.px(18.0),
        INK,
    );
    text(
        &p,
        c.pt(195.0, 354.0),
        Align2::CENTER_CENTER,
        real_subtitle.clone().unwrap_or_else(|| subtitle.to_owned()),
        c.px(11.0),
        INK2,
    );
    widgets::pill(
        &p,
        c.rect(105.0, 374.0, 180.0, 24.0),
        note,
        MUTED,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
    let back = widgets::button(
        ui,
        c.rect(135.0, 408.0, 120.0, 38.0),
        "回星图",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if back.clicked() {
        st.goto(Screen::Home);
    }

    if !real_lines.is_empty() {
        let list = c.rect(24.0, 470.0, 342.0, 200.0);
        widgets::card(&p, list, 15.0, with_alpha(PANEL, 220), Some(LINE));
        text(
            &p,
            c.pt(38.0, 490.0),
            Align2::LEFT_CENTER,
            "来自所连服务端的真实数据",
            c.px(10.0),
            SKY,
        );
        let mut y = 514.0;
        for (line, advance) in &real_lines {
            let row_w = if advance.is_some() { 244.0 } else { 314.0 };
            widgets::paragraph(
                &p,
                c.rect(38.0, y - 8.0, row_w, 26.0),
                line,
                c.px(10.0),
                INK2,
                c.px(15.0),
            );
            if let Some(item_id) = advance {
                // 回响四阶：推进一阶（passed=true）→ 后台线程 echo_advance_item + 刷新列表/汇总。
                let btn = widgets::button(
                    ui,
                    c.rect(288.0, y - 8.0, 64.0, 24.0),
                    "推进一阶",
                    ButtonKind::Ghost,
                    st.reduce_motion,
                    true,
                );
                if btn.clicked() {
                    st.advance_echo_item(item_id.clone());
                }
            }
            y += 30.0;
        }
    }

    // 「我的行囊」占位页（P2 待实现）：提供 P1 星卡翻卡与 P0 M-08 保留入口，保证主界面可达。
    if title == "我的行囊" && real_lines.is_empty() {
        let entry = c.rect(24.0, 476.0, 342.0, 150.0);
        widgets::card(&p, entry, 15.0, with_alpha(PANEL, 220), Some(LINE));
        text(
            &p,
            c.pt(38.0, 494.0),
            Align2::LEFT_CENTER,
            "本机入口 · P1 已实现",
            c.px(9.5),
            SKY,
        );
        let star = widgets::button(
            ui,
            c.rect(103.0, 510.0, 214.0, 40.0),
            "星卡翻卡 · 自编演示 8 张 →",
            ButtonKind::GoldOutline,
            st.reduce_motion,
            true,
        );
        let focus = widgets::button(
            ui,
            c.rect(103.0, 558.0, 214.0, 34.0),
            "刷题模式（M-08 · 保留入口）",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if star.clicked() {
            st.goto(Screen::StarCard);
        }
        if focus.clicked() {
            st.goto(Screen::Focus);
        }
    }
    let _ = (PANEL2, DIM, LINE, INK2);
}
