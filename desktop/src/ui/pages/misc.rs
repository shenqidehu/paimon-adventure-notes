//! 设置页（验收用演示开关，不写盘）与 P1/P2 占位页。

use egui::{Align2, Color32, Painter, Ui};
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote::{self, RemoteStatus};
use crate::ui::state::{
    DesktopState, DiffState, INNER_W, INNER_X0, ItemState, LOGICAL_H, LOGICAL_W, PAD, Page,
    Perspective, StarView, TOPBAR_H,
};

/// 左列顶部「连接与 AI」面板高度（真实连接区 + 两个演示开关）。
const CONNECT_H: f32 = 408.0;

/// 设置页：验收时切换连接 / 降级 / 空态 / 未出图状态（全部为本地演示开关，不写盘、不上传）。
pub fn draw_settings(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let x0 = INNER_X0;
    let y0 = TOPBAR_H + 14.0;
    let left_w = 580.0;
    let right_x = x0 + left_w + 20.0;
    let right_w = INNER_W - left_w - 20.0;
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;

    // ---------- 左列 · 连接与 AI（真实服务端 + 两个演示开关） ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_connection(ui, c, st);
    });

    // ---------- 左列 · 动效与未出图状态（两列 × 6 行，全部 11 个验收开关仍可见） ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        let top = y0 + CONNECT_H + 14.0;
        let (x, y, w, h) = (x0, top, left_w, LOGICAL_H - 28.0 - PAD - top - 8.0);
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            y + 22.0,
            w - 32.0,
            "动效与未出图状态",
            "Q6 状态补全",
        );
        let rows: [(&str, &str, bool); 11] = [
            (
                "减少动效",
                "关闭全部装饰动画；交互反馈仍即时",
                st.reduce_motion,
            ),
            (
                "待办为空（D-01 空态）",
                "待审 0 · 失败任务 0 · 摘要空态",
                st.todos_empty,
            ),
            (
                "无评分细则（D-08 降级）",
                "整栏参考解析，不给分、不显总分",
                !st.has_rubric,
            ),
            (
                "批量框选态（D-02）",
                "已选 3 个星点，批量按钮置灰",
                st.batch_mode(),
            ),
            (
                "知识树视图（D-02）",
                "缩进列表替代星图画布",
                st.star_view == StarView::Tree,
            ),
            (
                "问派蒙侧栏收起（D-04）",
                "收成 44px 窄条，可点 › 展开",
                st.paimon_collapsed,
            ),
            ("拖拽悬停（D-05）", "上传区显示悬停态", st.drag_hover),
            (
                "导入失败回滚（D-05）",
                "错误条 + 回滚说明，不产生数据",
                st.import_rollback,
            ),
            (
                "批阅存疑已定（D-08）",
                "「列出动量守恒式」给 2 分 → 6/8",
                st.point_scores[2] == Some(2),
            ),
            (
                "笔记 diff 已应用（D-03）",
                "笔记 1 显示「已应用 · 可撤销」",
                st.diff_state == DiffState::Applied,
            ),
            (
                "已回写回响（D-08）",
                "回写区显示已回写 · 可改判",
                st.echo_written,
            ),
        ];
        let row_h = 47.0;
        let col_gap = 14.0;
        let col_w = (w - 32.0 - col_gap) * 0.5;
        for (i, (title, desc, on)) in rows.iter().enumerate() {
            let col = i / 6;
            let row = i % 6;
            let cx = x + 16.0 + col as f32 * (col_w + col_gap);
            let ry = y + 62.0 + row as f32 * row_h;
            if ry + 26.0 > y + h - 4.0 {
                break;
            }
            text(
                &p,
                c.pt(cx + 2.0, ry),
                Align2::LEFT_CENTER,
                *title,
                c.px(12.5),
                INK,
            );
            text(
                &p,
                c.pt(cx + 2.0, ry + 17.0),
                Align2::LEFT_CENTER,
                *desc,
                c.px(10.0),
                MUTED,
            );
            if kit::toggle(
                ui,
                c,
                cx + col_w - 46.0,
                ry - 11.0,
                46.0,
                24.0,
                *on,
                reduce,
                ("set", i + 2),
            ) {
                toggle_setting(st, i);
            }
        }
    });

    // ---------- 右列 · 录入校对条目状态 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        let (x, y, w, h) = (right_x, y0, right_w, 150.0);
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            y + 22.0,
            w - 32.0,
            "录入校对 · 条目状态（D-06）",
            "顶栏 / 字段 / 按钮联动",
        );
        text(
            &p,
            c.pt(x + 18.0, y + 52.0),
            Align2::LEFT_CENTER,
            format!(
                "当前条目：题 {} · {}",
                st.current_item + 1,
                st.item_state().label()
            ),
            c.px(11.5),
            MUTED,
        );
        let states = [
            ItemState::Pending,
            ItemState::Edited,
            ItemState::Locked,
            ItemState::Discarded,
        ];
        let labels = ["待校对", "已校对", "锁定", "丢弃"];
        let mut cx = x + 18.0;
        for (i, state) in states.iter().enumerate() {
            let cw = 92.0;
            let active = st.item_state() == *state;
            if kit::chip_btn(ui, c, cx, y + 82.0, cw, 28.0, labels[i], active, reduce) {
                match state {
                    ItemState::Pending => {
                        st.current_item = 2;
                        st.item_states[2] = ItemState::Pending;
                    }
                    ItemState::Edited => {
                        st.current_item = 1;
                        st.item_states[1] = ItemState::Edited;
                    }
                    ItemState::Locked => {
                        st.current_item = 0;
                        st.item_states[0] = ItemState::Locked;
                    }
                    ItemState::Discarded => {
                        st.current_item = 1;
                        st.item_states[1] = ItemState::Discarded;
                    }
                }
                st.toast.show(format!("条目状态 → {}", state.label()));
            }
            cx += cw + 8.0;
        }
        text(
            &p,
            c.pt(x + 18.0, y + 128.0),
            Align2::LEFT_CENTER,
            "丢弃 / 锁定后字段只读；提交审核需 rubric.scoring_points 已填",
            c.px(10.5),
            DIM,
        );
    });

    // ---------- 右列 · 把关台演示视角 ----------
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        let (x, y, w, h) = (right_x, y0 + 164.0, right_w, 150.0);
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            y + 22.0,
            w - 32.0,
            "把关台 · 演示视角（D-07）",
            "非 admin / 自审 / 非法流转",
        );
        let mut cx = x + 18.0;
        for persp in Perspective::ALL.iter() {
            let label = persp.label();
            let cw = kit::est_w(label, 11.5) + 26.0;
            let active = st.perspective == *persp;
            if kit::chip_btn(ui, c, cx, y + 54.0, cw, 28.0, label, active, reduce) {
                st.perspective = *persp;
                st.toast.show(format!("把关台视角 → {}", label));
            }
            cx += cw + 8.0;
        }
        let reason = st.decide_disabled_reason().unwrap_or(
            "当前视角：admin 阿星，不是提交人，状态 = 待审 → 通过 / 修改后通过 / 驳回可用",
        );
        let hh = kit::note_h(&p, c, reason, w - 36.0, 11.0);
        kit::note_line(
            &p,
            c,
            x + 18.0,
            y + 92.0,
            w - 36.0,
            hh.max(30.0),
            reason,
            if st.can_decide() {
                NoteKind::Ok
            } else {
                NoteKind::Warn
            },
            11.0,
        );
    });

    // ---------- 右列 · 验收环境变量 ----------
    kit::staggered(ui, c, elapsed, reduce, 4, |ui, c| {
        let p = ui.painter().clone();
        let (x, y, w, h) = (
            right_x,
            y0 + 328.0,
            right_w,
            LOGICAL_H - 28.0 - PAD - (y0 + 328.0) - 8.0,
        );
        kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
        kit::section(
            &p,
            c,
            x + 16.0,
            y + 22.0,
            w - 32.0,
            "验收环境变量",
            "启动前设置即可直接进入状态",
        );
        let lines: [(&str, &str); 16] = [
            (
                "Q1_DESKTOP_SCREEN",
                "d01..d08 | settings | library | workshop | echo | bag | sources | jobs",
            ),
            ("Q1_REDUCE_MOTION=1", "关闭全部装饰动效"),
            (
                "Q1_OFFLINE=1",
                "未连接服务端（D-01 未连接态 / D-03·D-04 提交置灰）",
            ),
            ("Q1_AI_OFF=1", "D-04 未连接 AI 降级态"),
            ("Q1_EMPTY=1", "D-01 待办为空"),
            ("Q1_NO_RUBRIC=1", "D-08 无评分细则降级"),
            ("Q1_DIFF_APPLIED=1", "D-03「已应用 · 可撤销」"),
            ("Q1_BATCH=1", "D-02 批量框选态"),
            ("Q1_TREE=1", "D-02 知识树视图"),
            ("Q1_COLLAPSED=1", "D-04 收成 44px 窄条"),
            ("Q1_DRAG=1", "D-05 拖拽悬停态"),
            ("Q1_IMPORT_FAIL=1", "D-05 导入失败回滚态"),
            ("Q1_ITEM=pending|edited|locked|discarded", "D-06 条目状态"),
            (
                "Q1_PERSPECTIVE=admin|nonadmin|self|illegal",
                "D-07 演示视角",
            ),
            ("Q1_MODAL=1", "D-07 决定确认弹窗（遮罩淡入）"),
            (
                "Q1_SCORE=resolved|partial",
                "D-08 存疑已定 2 分 / 部分分 1 分",
            ),
        ];
        let mut ly = y + 52.0;
        for (k, desc) in lines {
            if ly + 22.0 > y + h - 8.0 {
                break;
            }
            widgets::text_mono(
                &p,
                c.pt(x + 18.0, ly),
                Align2::LEFT_CENTER,
                k,
                c.px(10.5),
                SKY,
            );
            text(
                &p,
                c.pt(x + 282.0, ly),
                Align2::LEFT_CENTER,
                desc,
                c.px(10.5),
                MUTED,
            );
            ly += 24.0;
        }
        let _ = (GOLD, INK2, LINE, PANEL2, theme::RADIUS_S);
    });

    let _ = (
        LOGICAL_W,
        PAD,
        WARN,
        with_alpha(Color32::BLACK, 0),
        demo::ACCOUNT,
        st.import_done,
    );
}

/// 真实服务端连接区（左列顶部）：
/// 状态行 + 数据统计 + 两个演示开关 + 地址 / 用户名 / 密码（掩码）+ 登录 / 注册并登录 / 刷新数据 / 断开 / 重新探测。
fn draw_connection(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let x = INNER_X0;
    let y = TOPBAR_H + 14.0;
    let w = 580.0;
    let h = CONNECT_H;
    let p = ui.painter().clone();
    kit::panel_dense(&p, c.rect(x, y, w, h), 15.0);
    // 多分辨率：标题右侧显示当前窗口逻辑尺寸与系统 DPI（首帧前为 0，回退为说明文案）。
    let display_note = if st.diag_size.0 > 0.0 && st.diag_size.1 > 0.0 {
        format!(
            "窗口 {:.0}×{:.0} · DPI {:.2}× · F11 全屏",
            st.diag_size.0, st.diag_size.1, st.diag_ppp
        )
    } else {
        "真实服务端 · 离线保持演示".to_owned()
    };
    kit::section(
        &p,
        c,
        x + 16.0,
        y + 22.0,
        w - 32.0,
        "连接与 AI",
        &display_note,
    );
    let connected = st.remote.is_connected();
    let connecting = st.remote.is_connecting();
    let color: Color32 = match &st.remote.status {
        RemoteStatus::Offline => MUTED,
        RemoteStatus::Connecting => SKY,
        RemoteStatus::Connected { .. } => OK,
        RemoteStatus::Error(_) => DANGER,
    };
    let status_line = match &st.remote.status {
        RemoteStatus::Error(msg) => format!(
            "连接失败：{}",
            remote::clip_chars(&remote::short_error(msg), 36)
        ),
        _ => st.remote.status_text(),
    };
    // 状态点：连接中低频闪烁（减少动效时静止）。
    let dot_phase = if connecting && !reduce {
        0.45 + 0.55 * ((st.time * 4.0).sin() * 0.5 + 0.5)
    } else {
        1.0
    };
    widgets::dot_label(
        &p,
        c.pt(x + 28.0, y + 50.0),
        with_alpha(color, (color.a() as f32 * dot_phase) as u8),
        &status_line,
        c.px(11.5),
        color,
    );
    let stats = match &st.remote.data {
        Some(d) => format!(
            "节点 {} · 关系 {} · 笔记 {} · 新题型 {} · 选题单 {} · 回响待重做 {}",
            d.nodes.len(),
            d.edges.len(),
            d.notes.len(),
            d.new_question_types.len(),
            d.sheets.len(),
            remote::to_redo(d.echo_summary.as_ref())
                .map(|n| n.to_string())
                .unwrap_or_else(|| "—".to_owned())
        ),
        None => match st.auto_local_note.as_deref() {
            Some(note) => format!(
                "{} · 等待接入（演示库自动登录；真实本地库请登录/注册）",
                remote::clip_chars(note, 30)
            ),
            None => "连接后星图 / 知识总结卡 / 笔记 / 回响与万卷库列表使用真实数据；离线保持演示"
                .to_owned(),
        },
    };
    text(
        &p,
        c.pt(x + 28.0, y + 74.0),
        Align2::LEFT_CENTER,
        &stats,
        c.px(10.5),
        MUTED,
    );

    // 两个演示开关（保留既有验收能力；与真实连接分开：真实连接由 remote.status 驱动）。
    let rows: [(&str, &str, bool); 2] = [
        (
            "服务端连接（演示开关）",
            "顶栏与各页按钮联动；默认演示代表态「已连接」",
            st.server_connected,
        ),
        (
            "AI 已配置（本地 API）",
            "关闭后 D-04 显示「未连接 AI」降级条，入口不隐藏",
            st.ai_connected,
        ),
    ];
    for (i, (title, desc, on)) in rows.iter().enumerate() {
        let ry = y + 100.0 + i as f32 * 44.0;
        text(
            &p,
            c.pt(x + 18.0, ry),
            Align2::LEFT_CENTER,
            *title,
            c.px(13.0),
            INK,
        );
        text(
            &p,
            c.pt(x + 18.0, ry + 17.0),
            Align2::LEFT_CENTER,
            *desc,
            c.px(10.5),
            MUTED,
        );
        if kit::toggle(
            ui,
            c,
            x + w - 18.0 - 46.0,
            ry - 10.0,
            46.0,
            24.0,
            *on,
            reduce,
            ("set", i),
        ) {
            if i == 0 {
                st.server_connected = !st.server_connected;
                st.toast.show(if st.server_connected {
                    "已切为：已连接服务端（演示）"
                } else {
                    "已切为：未连接服务端（演示）"
                });
            } else {
                st.ai_connected = !st.ai_connected;
                st.toast.show(if st.ai_connected {
                    "已连接 AI（本地 API · 演示）"
                } else {
                    "已切换为未连接 AI · 降级条生效"
                });
            }
        }
    }
    kit::hline(&p, c, x + 18.0, x + w - 18.0, y + 178.0, LINE);
    kit::klabel(
        &p,
        c,
        x + 18.0,
        y + 192.0,
        "真实服务端（本地 / 局域网 · 密码仅本次进程内存）",
    );

    kit::klabel(
        &p,
        c,
        x + 18.0,
        y + 208.0,
        "服务端地址（默认 http://127.0.0.1:8000，可用 Q1_REMOTE_URL）",
    );
    kit::text_field(
        ui,
        c,
        x + 18.0,
        y + 218.0,
        w - 36.0,
        30.0,
        &mut st.remote.base_url,
        "http://127.0.0.1:8000",
        12.0,
        true,
    );

    kit::klabel(&p, c, x + 18.0, y + 260.0, "用户名");
    kit::text_field(
        ui,
        c,
        x + 18.0,
        y + 270.0,
        262.0,
        30.0,
        &mut st.remote.username,
        "用户名",
        12.0,
        true,
    );
    kit::klabel(
        &p,
        c,
        x + 290.0,
        y + 260.0,
        "密码（仅本次内存，不落盘、不写日志）",
    );
    password_field(
        ui,
        c,
        &p,
        x + 290.0,
        y + 270.0,
        272.0,
        30.0,
        &mut st.remote.password,
        "密码",
    );

    let by = y + 310.0;
    let login_label = if connecting { "连接中…" } else { "登录" };
    if kit::btn(
        ui,
        c,
        x + 18.0,
        by,
        96.0,
        32.0,
        login_label,
        ButtonKind::Primary,
        reduce,
        !connecting,
    ) {
        st.remote.register = false;
        st.connect_remote();
    }
    if kit::btn(
        ui,
        c,
        x + 122.0,
        by,
        110.0,
        32.0,
        "注册并登录",
        ButtonKind::Ghost,
        reduce,
        !connecting,
    ) {
        st.remote.register = true;
        st.connect_remote();
    }
    if kit::btn(
        ui,
        c,
        x + 240.0,
        by,
        96.0,
        32.0,
        "刷新数据",
        ButtonKind::Soft,
        reduce,
        connected,
    ) {
        st.refresh_remote();
    }
    if kit::btn(
        ui,
        c,
        x + 344.0,
        by,
        128.0,
        32.0,
        "断开（回到演示）",
        ButtonKind::Danger,
        reduce,
        connected || connecting,
    ) {
        st.disconnect_remote();
    }
    if kit::btn(
        ui,
        c,
        x + 18.0,
        y + 352.0,
        132.0,
        28.0,
        "重新探测服务端",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        probe_server(st);
    }
    let fs_label = if st.fullscreen {
        "退出全屏（Esc）"
    } else {
        "全屏（F11）"
    };
    if kit::btn(
        ui,
        c,
        x + 440.0,
        y + 352.0,
        122.0,
        28.0,
        fs_label,
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.toggle_fullscreen();
    }
    let probe_url = st.remote.base_url.trim();
    text(
        &p,
        c.pt(x + 160.0, y + 366.0),
        Align2::LEFT_CENTER,
        format!("GET {probe_url}/api/v1/health · 阻塞 ≤ 2s"),
        c.px(10.0),
        DIM,
    );
    text(
        &p,
        c.pt(x + 18.0, y + 396.0),
        Align2::LEFT_CENTER,
        "本地数据自动接入：便携包=demo-data（演示库）· 仓库=server/data/q1.db（本地库）；Q1_AUTO_LOCAL_OFF=1 关闭。",
        c.px(9.5),
        DIM,
    );
    let _ = (GOLD, INK2);
}

/// 密码输入框（自绘底 + `TextEdit::singleline(...).password(true)`；口令只留在内存）。
#[allow(clippy::too_many_arguments)]
fn password_field(
    ui: &mut Ui,
    c: &Canvas,
    p: &Painter,
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    value: &mut String,
    hint: &str,
) {
    let rect = c.rect(x, y, w, h);
    kit::input_bg(p, rect, true);
    let inner = widgets::inset(rect, c.px(9.0), c.px(4.0));
    let edit = egui::TextEdit::singleline(value)
        .password(true)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(12.0)))
        .text_color(INK)
        .hint_text(egui::RichText::new(hint).color(DIM).size(c.px(12.0)))
        .margin(egui::Margin::same(0));
    ui.put(inner, edit);
}

/// 重新探测服务端健康检查（真实 HTTP GET /api/v1/health；阻塞 ≤ 2s）。
///
/// 口径：这只是健康可达性探测，不登录、不拉数据；探测地址取设置页输入框并同步到 `base_url`。
/// 真实数据加载仍以「登录」后的 `remote.status` 为准。
fn probe_server(st: &mut DesktopState) {
    let url = st.remote.base_url.trim().to_owned();
    if !url.is_empty() {
        st.base_url = url.clone();
        st.server_url = crate::ui::state::endpoint_label(&url);
    }
    match crate::service::probe_health(&st.base_url, crate::service::PROBE_TIMEOUT) {
        Ok(info) => {
            st.server_connected = true;
            st.toast.show(format!(
                "服务端健康检查通过 · version {}（登录后加载真实数据）",
                info.version
            ));
        }
        Err(err) => {
            st.server_connected = false;
            st.toast.show(format!("服务端不可用：{err}"));
        }
    }
}

/// 设置页开关动作（与 `rows` 下标一一对应）。
fn toggle_setting(st: &mut DesktopState, i: usize) {
    match i {
        0 => st.toggle_reduce_motion(),
        1 => {
            st.todos_empty = !st.todos_empty;
            st.toast.show(if st.todos_empty {
                "待办为空（演示）"
            } else {
                "有待办（演示）"
            });
        }
        2 => {
            st.has_rubric = !st.has_rubric;
            st.toast.show(if st.has_rubric {
                "有评分细则"
            } else {
                "无评分细则 · 整栏降级为参考解析"
            });
        }
        3 => {
            if st.batch_mode() {
                st.clear_batch();
                st.toast.show("已退出批量框选态");
            } else {
                st.batch = vec![0, 3, 5];
                st.toast.show("批量框选态 · 已选 3 个星点");
            }
        }
        4 => {
            st.star_view = if st.star_view == StarView::Tree {
                StarView::Map
            } else {
                StarView::Tree
            };
            st.toast.show(if st.star_view == StarView::Tree {
                "知识树视图（演示）"
            } else {
                "星图视图"
            });
        }
        5 => {
            if !st.paimon_collapsed {
                st.paimon_collapsed = true;
                st.paimon_panel.set_target(0.0);
            } else {
                st.paimon_collapsed = false;
                st.paimon_panel.set_target(1.0);
            }
            if st.reduce_motion {
                st.paimon_panel.update_or_snap(0.0, true);
            }
        }
        6 => {
            st.drag_hover = !st.drag_hover;
            st.toast.show(if st.drag_hover {
                "拖拽悬停态（演示）"
            } else {
                "拖拽空闲态"
            });
        }
        7 => {
            st.import_rollback = !st.import_rollback;
            st.toast.show(if st.import_rollback {
                "导入失败回滚态（演示）"
            } else {
                "导入正常态"
            });
        }
        8 => {
            let resolved = st.point_scores[2] == Some(2);
            st.award_point(2, if resolved { None } else { Some(2) });
        }
        9 => {
            if st.diff_state == DiffState::Applied {
                st.undo_diff();
            } else {
                st.apply_diff();
            }
        }
        10 => {
            st.echo_written = !st.echo_written;
            st.toast.show(if st.echo_written {
                "已回写回响（演示）"
            } else {
                "未回写回响"
            });
        }
        _ => {}
    }
}

/// P1/P2 占位页：说明 + 回控制中心。已连接且加载到真实数据时显示真实列表摘要
/// （回响 → echo_items + to_redo；万卷库 → new_question_types；卷轴工坊 → sheets），离线保持占位文案。
pub fn draw_placeholder(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, page: Page) {
    let (title, subtitle) = page.placeholder_copy().unwrap_or(("页面", ""));
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;

    // 真实列表摘要（仅真实连接且已拉到数据时）。
    let mut real_subtitle: Option<String> = None;
    let mut real_lines: Vec<String> = Vec::new();
    if st.remote.is_ready()
        && let Some(d) = st.remote.data.as_ref()
    {
        match page {
            Page::Echo => {
                // 总数以 /echo/summary 的 total 为准（echo_items 只是 limit=50 的一页）。
                let total = d
                    .echo_summary
                    .as_ref()
                    .and_then(|s| s.get("total"))
                    .and_then(|v| v.as_u64())
                    .unwrap_or(d.echo_items.len() as u64);
                real_subtitle = Some(format!(
                    "共 {} 条 · 待重做 {} 条",
                    total,
                    remote::to_redo(d.echo_summary.as_ref()).unwrap_or(0)
                ));
                for it in d.echo_items.iter() {
                    // question_id 为长 id（q_ + 32 hex）：先压到 16 字符，保证同行的「第 N 阶 · 状态」不被截掉。
                    let qid = remote::clip_chars(
                        it.get("question_id")
                            .and_then(|v| v.as_str())
                            .unwrap_or("?"),
                        16,
                    );
                    let stage = it.get("stage").and_then(|v| v.as_u64()).unwrap_or(0);
                    let status = it.get("status").and_then(|v| v.as_str()).unwrap_or("");
                    real_lines.push(format!("{qid} · 第 {stage} 阶 · {status}"));
                }
            }
            Page::Library => {
                real_subtitle = Some(format!("新题型 {} 个", d.new_question_types.len()));
                for it in d.new_question_types.iter() {
                    let t = it.get("title").and_then(|v| v.as_str()).unwrap_or("?");
                    let status = it.get("status").and_then(|v| v.as_str()).unwrap_or("");
                    real_lines.push(format!("{t} · {status}"));
                }
            }
            Page::Workshop => {
                real_subtitle = Some(format!("选题单 {} 个", d.sheets.len()));
                for it in d.sheets.iter() {
                    let t = it.get("title").and_then(|v| v.as_str()).unwrap_or("?");
                    let status = it.get("status").and_then(|v| v.as_str()).unwrap_or("");
                    real_lines.push(format!("{t} · {status}"));
                }
            }
            _ => {}
        }
    }

    let w = 480.0;
    let h = 286.0;
    let x = INNER_X0 + (INNER_W - w) * 0.5;
    let y = 70.0 + (802.0 - h) * 0.5 - 16.0;
    let shown_subtitle = real_subtitle.unwrap_or_else(|| subtitle.to_owned());
    // 列表卡最多显示 5 行，长文本按字符截断。
    let lines: Vec<String> = real_lines
        .iter()
        .take(5)
        .map(|l| remote::clip_chars(l, 36))
        .collect();
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        widgets::card(
            &p,
            c.rect(x, y, w, h),
            22.0,
            with_alpha(PANEL2, 228),
            Some(LINE),
        );
        widgets::star_icon(
            &p,
            c.pt(x + w * 0.5, y + 62.0),
            c.px(15.0),
            with_alpha(SKY, 170),
        );
        kit::text_bold(
            &p,
            c.pt(x + w * 0.5, y + 104.0),
            Align2::CENTER_CENTER,
            title,
            c.px(22.0),
            INK,
        );
        text(
            &p,
            c.pt(x + w * 0.5, y + 134.0),
            Align2::CENTER_CENTER,
            &shown_subtitle,
            c.px(12.5),
            INK2,
        );
        let note = "P1/P2 页面 · 待出图审批后实现";
        let pw = kit::pill_w(note, 11.5);
        widgets::pill(
            &p,
            c.rect(x + (w - pw) * 0.5, y + 156.0, pw, 23.0),
            note,
            WARN,
            with_alpha(WARN, 20),
            Some(with_alpha(WARN, 110)),
            c.px(11.5),
        );
        text(
            &p,
            c.pt(x + w * 0.5, y + 200.0),
            Align2::CENTER_CENTER,
            "P0 已落地：控制中心 · 知识星图 · 笔记 · 问派蒙 · 数据上传 · 录入校对 · 把关台 · 批阅台",
            c.px(10.5),
            DIM,
        );
        if kit::btn(
            ui,
            c,
            x + (w - 150.0) * 0.5,
            y + 224.0,
            150.0,
            36.0,
            "回控制中心",
            ButtonKind::Primary,
            reduce,
            true,
        ) {
            st.goto(Page::Control);
        }
        // 真实数据摘要卡（列表为空时不显示，副标题已换成真实计数）。
        if !lines.is_empty() {
            let ly = y + h + 16.0;
            let lh = 44.0 + lines.len() as f32 * 27.0;
            widgets::card(
                &p,
                c.rect(x, ly, w, lh),
                15.0,
                with_alpha(PANEL2, 222),
                Some(LINE),
            );
            kit::text_bold(
                &p,
                c.pt(x + 18.0, ly + 22.0),
                Align2::LEFT_CENTER,
                "来自所连服务端的真实数据",
                c.px(11.5),
                SKY,
            );
            for (i, line) in lines.iter().enumerate() {
                text(
                    &p,
                    c.pt(x + 18.0, ly + 46.0 + i as f32 * 27.0),
                    Align2::LEFT_CENTER,
                    line,
                    c.px(11.5),
                    INK2,
                );
            }
        }
    });
}
