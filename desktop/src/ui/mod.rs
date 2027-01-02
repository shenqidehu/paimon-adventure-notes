//! 桌面端生产 UI（Rust + egui 0.38，无 Web/HTML/JS/WebView）。
//!
//! - 响应式逻辑画布：短边按 1440×900 基准等比缩放（`scale = min(w/1440, h/900)`），
//!   长边方向扩展为 `vw × vh`（≥ 1440×900），画布左上角贴窗口左上角、铺满整窗、无黑边；
//!   全屏星空底（`q1_ui::starfield`）。
//! - 左侧导航 216 + 顶栏 56 + 主内容区 + 底部状态行 28。
//! - 页面：D-01～D-08（P0）+ D-09～D-18（P1/P2 电脑页，2027-01-01 批准稿）+ 设置 + 2 个手机端对应占位。
//! - 动效全部时间驱动（`q1_ui::motion::Animated01`），`reduce_motion` 下装饰动画全关。

pub mod demo;
pub mod demo_p12;
pub mod kit;
pub mod pages;
pub mod remote;
pub mod state;
pub mod views;

use std::time::{Duration, Instant};

use eframe::egui::{self, Align2, Color32, Painter, Pos2, Rect, Sense, Stroke, Ui, pos2, vec2};
use q1_ui::motion::ease_out_cubic;
use q1_ui::starfield::{self, Star};
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::state::{
    DesktopState, INNER_X0, LOGICAL_H, LOGICAL_W, Modal, NAV_GROUP_H, NAV_ITEM_H, NAV_TOP, PAD,
    Page, SIDEBAR_W, STATUS_H, TOPBAR_H, apply_env_overrides, endpoint_label, modal_offset,
    modal_scrim_alpha, nav_centers, nav_index, nav_indicator_y,
};

/// 逻辑画布 → 窗口坐标映射（等比缩放、铺满；长边方向逻辑尺寸扩展为 `vw × vh`）。
///
/// - 1440×900 基准：`scale = clamp(min(w/1440, h/900), 0.3, 3.0)`；
/// - `vw = max(w/scale, 1440)`、`vh = max(h/scale, 900)`：窗口比 16:10 更宽时 `vw > 1440`，
///   更高时 `vh > 900`；`bounds()` 等于（或在小窗口 scale 被下限截断时覆盖）窗口 `full`；
/// - 页面按 `c.vw` / `c.vh` 布局（主内容右边界 `inner_x1()`、可用宽 `inner_w()`、底部 `bottom()`）。
#[derive(Clone, Copy, Debug)]
pub struct Canvas {
    /// 逻辑 (0,0) 在窗口中的位置。
    pub origin: Pos2,
    /// 逻辑 1 像素对应的窗口像素。
    pub scale: f32,
    /// 逻辑画布宽度（≥ `LOGICAL_W`）。
    pub vw: f32,
    /// 逻辑画布高度（≥ `LOGICAL_H`）。
    pub vh: f32,
}

impl Canvas {
    /// 由窗口可用矩形创建：`scale = clamp((w/1440).min(h/900), 0.3, 3.0)`，origin 贴左上角，
    /// 逻辑宽高 `vw = max(w/scale, 1440)`、`vh = max(h/scale, 900)`。
    pub fn new(full: Rect) -> Self {
        let w = full.width().max(1.0);
        let h = full.height().max(1.0);
        let scale = (w / LOGICAL_W).min(h / LOGICAL_H).clamp(0.3, 3.0);
        let vw = (w / scale).max(LOGICAL_W);
        let vh = (h / scale).max(LOGICAL_H);
        Self {
            origin: full.left_top(),
            scale,
            vw,
            vh,
        }
    }

    /// 逻辑点 → 窗口坐标。
    pub fn pt(&self, x: f32, y: f32) -> Pos2 {
        pos2(
            self.origin.x + x * self.scale,
            self.origin.y + y * self.scale,
        )
    }

    /// 逻辑矩形 → 窗口矩形。
    pub fn rect(&self, x: f32, y: f32, w: f32, h: f32) -> Rect {
        Rect::from_min_size(self.pt(x, y), vec2(w * self.scale, h * self.scale))
    }

    /// 逻辑长度 → 窗口长度。
    pub fn px(&self, v: f32) -> f32 {
        v * self.scale
    }

    /// 整块画布区域（`vw × vh`，铺满窗口）。
    pub fn bounds(&self) -> Rect {
        self.rect(0.0, 0.0, self.vw, self.vh)
    }

    /// 竖直平移（页面切换入场 / 卡片错峰用）。
    pub fn shifted_y(&self, dy: f32) -> Self {
        Self {
            origin: pos2(self.origin.x, self.origin.y + dy * self.scale),
            scale: self.scale,
            vw: self.vw,
            vh: self.vh,
        }
    }

    /// 主内容区右边界（逻辑）：`vw - PAD`。
    pub fn inner_x1(&self) -> f32 {
        self.vw - PAD
    }

    /// 主内容区可用宽度（逻辑）：`vw - PAD - INNER_X0`（1440 宽时为 1184）。
    pub fn inner_w(&self) -> f32 {
        self.vw - PAD - INNER_X0
    }

    /// 主内容区底部（逻辑）：状态行上沿再留 `PAD`（`vh - STATUS_H - PAD`，900 高时为 852）。
    pub fn bottom(&self) -> f32 {
        self.vh - STATUS_H - PAD
    }
}

/// 按主显示器逻辑尺寸（egui points）给出窗口建议尺寸：
/// 默认 1440×900 放不下时收小为显示器宽 94%、高 88%（上限 1440×900，下限 960×560 且不超屏）；
/// 放得下（或尺寸未知）时返回 `None`，保持默认窗口。
pub fn fit_window_size(monitor: Option<egui::Vec2>) -> Option<(f32, f32)> {
    let m = monitor?;
    if !(m.x.is_finite() && m.y.is_finite()) || m.x < 320.0 || m.y < 240.0 {
        return None;
    }
    if m.x * 0.94 >= LOGICAL_W && m.y * 0.88 >= LOGICAL_H {
        return None;
    }
    let min_w = 960.0_f32.min(m.x * 0.98);
    let min_h = 560.0_f32.min(m.y * 0.92);
    let w = (m.x * 0.94).clamp(min_w, LOGICAL_W);
    let h = (m.y * 0.88).clamp(min_h, LOGICAL_H);
    Some((w.round(), h.round()))
}

/// 桌面端 UI 根对象（状态 + 星点 + 帧时钟）。
pub struct DesktopUi {
    /// 应用状态。
    pub state: DesktopState,
    stars: Vec<Star>,
    last_frame: Option<Instant>,
    /// 上一帧下发的全屏状态（仅在变化时发 `ViewportCommand::Fullscreen`）。
    last_fullscreen: bool,
    /// Windows IME 上下文兜底（见 `crate::win_ime`）：按 egui 本帧是否请求 IME 同步窗口关联。
    ime: crate::win_ime::ImeGuard,
    /// `Q1_PTR_DIAG=1` 时的指针诊断去重状态（正常运行时恒为 `None`）。
    diag_ptr: Option<((i32, i32), bool, bool)>,
}

impl DesktopUi {
    /// 由 eframe 创建入口调用。
    ///
    /// `auto_local`：启动时若已发现/拉起本机服务端，传入本地数据来源标签；`None` 表示不自动接入
    /// （验收开关、显式 `Q1_REMOTE_URL` 或找不到本地服务端时）。
    pub fn new(cc: &eframe::CreationContext<'_>, base_url: &str, auto_local: Option<&str>) -> Self {
        const _: () = assert!(q1_ui::UI_IMPLEMENTATION_APPROVED);
        q1_ui::theme::apply_style(&cc.egui_ctx);
        let _ = q1_ui::theme::install_fonts(&cc.egui_ctx);
        let mut state = DesktopState::new();
        state.base_url = base_url.to_string();
        state.server_url = endpoint_label(base_url);
        apply_env_overrides(&mut state, |k| std::env::var(k).ok());
        if let Some(note) = auto_local {
            state.auto_connect_local(note);
        }
        Self {
            state,
            stars: starfield::generate_stars(0xD35C_2026, 120),
            last_frame: None,
            last_fullscreen: false,
            ime: crate::win_ime::ImeGuard::new(),
            diag_ptr: None,
        }
    }

    /// 每帧绘制（由 `DesktopApp::ui` 调用）。
    pub fn frame(&mut self, ui: &mut Ui) {
        let ctx = ui.ctx().clone();
        // —— 多分辨率 / 高 DPI 支持（2027-01-01 PC 实测反馈）——
        // 首帧按主显示器逻辑尺寸（egui points）自适应窗口：默认 1440×900 放不下时缩到屏幕内。
        if !self.state.initial_fit_done {
            self.state.initial_fit_done = true;
            if std::env::var_os("Q1_WINDOW").is_none() {
                let monitor = ctx.input(|i| i.viewport().monitor_size);
                if let Some((w, h)) = fit_window_size(monitor) {
                    ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(vec2(w, h)));
                }
            }
        }
        // F11 切换全屏 / 退出全屏（文本输入时不拦截）；Esc：D-18 交卷弹窗 → 关闭 / 退出做题区回批阅台，
        // D-17 抽屉 → 关闭，其余在全屏时退出全屏。
        if !ctx.egui_wants_keyboard_input() {
            let f11 = ctx.input_mut(|i| i.consume_key(egui::Modifiers::NONE, egui::Key::F11));
            if f11 {
                self.state.toggle_fullscreen();
            }
            let esc = ctx.input_mut(|i| i.consume_key(egui::Modifiers::NONE, egui::Key::Escape));
            if esc {
                if self.state.page == Page::Exam {
                    if self.state.exam.confirm {
                        self.state.exam_cancel_finish();
                    } else {
                        self.state.exit_exam();
                    }
                } else if self.state.page == Page::Workshop
                    && self.state.workshop_admin.drawer.is_some()
                {
                    self.state.close_matrix_drawer();
                } else if self.state.fullscreen {
                    self.state.fullscreen = false;
                }
            }
        }
        if self.state.fullscreen != self.last_fullscreen {
            self.last_fullscreen = self.state.fullscreen;
            ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(self.state.fullscreen));
        }
        // 当前窗口逻辑尺寸与系统 DPI（设置页「显示与缩放」展示；不参与布局）。
        let rect = ctx.content_rect();
        self.state.diag_size = (rect.width(), rect.height());
        self.state.diag_ppp = ctx.pixels_per_point();

        let now = Instant::now();
        let dt = self
            .last_frame
            .map(|t| now.duration_since(t).as_secs_f32())
            .unwrap_or(0.016)
            .min(0.1);
        self.last_frame = Some(now);
        self.state.tick(dt);

        let full = ui.max_rect();
        if self.state.time <= dt && std::env::var_os("Q1_DEBUG_UI").is_some() {
            eprintln!(
                "Q1_DESKTOP_UI first frame full={full:?} clip={:?} page={:?}",
                ui.clip_rect(),
                self.state.page
            );
        }
        let painter = ui.painter().clone();
        // 全屏星空底（星点密度较手机端略低）：铺满整个窗口 `full`，无画布外留边、无暗角。
        starfield::paint_background(
            &painter,
            full,
            self.state.time,
            self.state.reduce_motion,
            &self.stars,
        );
        let c = Canvas::new(full);
        debug_assert!(c.bounds().width() >= full.width() - 0.5 || c.scale == 0.3);

        // D-18 全屏做题区：无侧栏、无顶栏、无底部状态行（专注模式）；画布仍为 `vw × vh` 铺满整窗。
        let exam = self.state.page == Page::Exam;
        if !exam {
            draw_sidebar(ui, &c, &mut self.state);
            draw_topbar(ui, &c, &mut self.state);
        }

        // 页面切换：淡入 + 轻微位移（reduce_motion 时直接到位）。
        let t = ease_out_cubic(self.state.screen_anim.value());
        let dy = if self.state.reduce_motion {
            0.0
        } else {
            (1.0 - t) * 10.0
        };
        let cc = c.shifted_y(dy);
        let page = self.state.page;
        ui.scope(|ui| {
            ui.multiply_opacity(t.clamp(0.0, 1.0));
            pages::draw_page(ui, &cc, &mut self.state);
        });

        if !exam {
            draw_statusline(&painter, &c, &self.state, page);
        }

        // 弹窗（D-07 决定确认）：遮罩淡入 + 卡片滑入。
        if let Some(modal) = self.state.modal {
            draw_decision_modal(ui, &c, &mut self.state, modal);
        }
        // Toast 淡入淡出：底部居中（随 `vw/vh` 自适应）。
        if self.state.toast.is_active() {
            widgets::toast(&painter, c.pt(c.vw * 0.5, c.vh - 62.0), &self.state.toast);
        }

        // Windows IME 兜底：本帧有文本框获得焦点时 egui 输出 `PlatformOutput.ime`；据此同步窗口
        // 的 IME 上下文关联（winit 0.30 在 `SM_IMMENABLED == 0` 的机器上会跳过这一步）。
        self.ime.sync(ctx.output(|o| o.ime.is_some()));
        // 指针诊断（仅 `Q1_PTR_DIAG=1`）：记录 egui 收到的指针位置 / 点击 / 键盘焦点变化。
        if std::env::var_os("Q1_PTR_DIAG").is_some() {
            let (pos, clicked, down) = ctx.input(|i| {
                (
                    i.pointer.interact_pos(),
                    i.pointer.any_click(),
                    i.pointer.any_down(),
                )
            });
            let sig = (
                pos.map(|p| (p.x as i32, p.y as i32)).unwrap_or((-1, -1)),
                clicked,
                down,
            );
            if self.diag_ptr != Some(sig) {
                self.diag_ptr = Some(sig);
                eprintln!(
                    "Q1_PTR diag: pos={pos:?} click={clicked} down={down} kb={} ime={}",
                    ctx.egui_wants_keyboard_input(),
                    ctx.output(|o| o.ime.is_some())
                );
            }
        }

        if self.state.wants_repaint() {
            ctx.request_repaint_after(Duration::from_millis(16));
        } else {
            ctx.request_repaint_after(Duration::from_millis(250));
        }
    }
}

/// 左侧导航（216 宽）：品牌 + 4 组 20 项 + 选中态滑动指示条 + 底部状态。
fn draw_sidebar(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let rect = c.rect(0.0, 0.0, SIDEBAR_W, c.vh);
    p.rect_filled(rect, 0.0, Color32::from_rgba_unmultiplied(6, 11, 30, 216));
    kit::vline(&p, c, SIDEBAR_W - 0.5, 0.0, c.vh, LINE);
    // 品牌区
    widgets::star_icon(&p, c.pt(25.0, 28.0), c.px(7.0), GOLD);
    kit::text_bold(
        &p,
        c.pt(40.0, 22.0),
        Align2::LEFT_CENTER,
        "派蒙的冒险笔记",
        c.px(14.5),
        INK,
    );
    text(
        &p,
        c.pt(40.0, 40.0),
        Align2::LEFT_CENTER,
        "控制中心 · v0.1",
        c.px(10.0),
        DIM,
    );
    kit::hline(&p, c, 0.0, SIDEBAR_W, TOPBAR_H, LINE);

    let centers = nav_centers();
    // 选中态淡金底（当前项）
    if let Some(sel) = nav_index(st.page)
        && let Some(&cy) = centers.get(sel)
    {
        let r = c.rect(
            10.0,
            cy - (NAV_ITEM_H - 6.0) * 0.5,
            SIDEBAR_W - 18.0,
            NAV_ITEM_H - 6.0,
        );
        p.rect_filled(r, theme::cr(9.0), with_alpha(GOLD, 20));
    }
    // 选中态滑动指示条（跟随 nav_pos 动画）
    let ind_y = nav_indicator_y(st.nav_pos.value(), &centers);
    let ind = c.rect(4.0, ind_y - (NAV_ITEM_H - 8.0) * 0.5, 3.0, NAV_ITEM_H - 8.0);
    p.rect_filled(ind, theme::cr(1.5), GOLD);

    let mut y = NAV_TOP;
    let mut idx = 0usize;
    for (group, items) in demo::NAV_GROUPS.iter() {
        text(
            &p,
            c.pt(22.0, y + NAV_GROUP_H * 0.5),
            Align2::LEFT_CENTER,
            *group,
            c.px(11.0),
            DIM,
        );
        y += NAV_GROUP_H;
        for item in items.iter() {
            let cy = y + NAV_ITEM_H * 0.5;
            let r = c.rect(10.0, y + 2.0, SIDEBAR_W - 18.0, NAV_ITEM_H - 4.0);
            let id = ui.scope_id().with(("nav-item", idx));
            let resp = ui.interact(r, id, Sense::click());
            let active = st.page == item.page;
            let hover = resp.hovered();
            if hover && !active {
                p.rect_filled(r, theme::cr(9.0), with_alpha(SKY, 16));
            }
            let ic = if active {
                GOLD
            } else if hover {
                INK2
            } else {
                with_alpha(MUTED, 205)
            };
            if item.page == Page::StarMap {
                widgets::star_icon(&p, c.pt(27.0, cy), c.px(5.0), ic);
            } else {
                p.circle_stroke(c.pt(27.0, cy), c.px(3.5), Stroke::new(c.px(1.2), ic));
                p.circle_filled(c.pt(27.0, cy), c.px(1.3), ic);
            }
            let fg = if active {
                GOLD
            } else if hover {
                INK
            } else {
                MUTED
            };
            let font = if active {
                kit::bold(c.px(12.5))
            } else {
                theme::font(c.px(12.5))
            };
            p.text(c.pt(39.0, cy), Align2::LEFT_CENTER, item.label, font, fg);
            if let Some(badge) = item.badge {
                widgets::text_mono(
                    &p,
                    c.pt(SIDEBAR_W - 16.0, cy),
                    Align2::RIGHT_CENTER,
                    badge,
                    c.px(11.0),
                    if active { with_alpha(GOLD, 210) } else { DIM },
                );
            }
            if resp.clicked() {
                st.goto(item.page);
            }
            idx += 1;
            y += NAV_ITEM_H;
        }
    }

    // 底部状态：贴底（原 900 高时为 814 / 832 / 852 / 872）。
    kit::hline(&p, c, 12.0, SIDEBAR_W - 12.0, c.vh - 86.0, LINE);
    let conn = if st.server_connected {
        "本地档案 · 已连接服务端"
    } else {
        "本地档案 · 未连接服务端"
    };
    text(
        &p,
        c.pt(22.0, c.vh - 68.0),
        Align2::LEFT_CENTER,
        conn,
        c.px(11.0),
        DIM,
    );
    let ai = if st.ai_connected {
        "问派蒙 · 本地 API 已配置"
    } else {
        "问派蒙 · 未连接 AI"
    };
    text(
        &p,
        c.pt(22.0, c.vh - 48.0),
        Align2::LEFT_CENTER,
        ai,
        c.px(11.0),
        DIM,
    );
    text(
        &p,
        c.pt(22.0, c.vh - 28.0),
        Align2::LEFT_CENTER,
        "自建实例 · 不推送主库",
        c.px(11.0),
        DIM,
    );
}

/// 顶栏（高 56）：当前页标题/副标题 + 连接状态 + 账号 + 搜索 + 动效开关。
fn draw_topbar(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let p = ui.painter().clone();
    let rect = c.rect(SIDEBAR_W, 0.0, c.vw - SIDEBAR_W, TOPBAR_H);
    p.rect_filled(rect, 0.0, Color32::from_rgba_unmultiplied(5, 8, 23, 196));
    kit::hline(&p, c, SIDEBAR_W, c.vw, TOPBAR_H, LINE);

    let meta = pages::page_meta(st.page);
    let x = INNER_X0;
    text(
        &p,
        c.pt(x, 28.0),
        Align2::LEFT_CENTER,
        meta.crumb,
        c.px(12.0),
        DIM,
    );
    let cw = kit::est_w(meta.crumb, 12.0);
    let tx = x + cw + 10.0;
    let title_rect = kit::text_bold(
        &p,
        c.pt(tx, 28.0),
        Align2::LEFT_CENTER,
        meta.title,
        c.px(19.0),
        INK,
    );
    let title_right = (title_rect.right() - c.origin.x) / c.scale;

    // 右侧从右往左（自 `vw - PAD` 起）：动效开关 / 搜索 / 账号 / 连接状态
    let mut rx = c.vw - PAD;
    let reduce = st.reduce_motion;
    let toggle_label = if reduce { "动效 关" } else { "动效 开" };
    let tw = 74.0;
    rx -= tw;
    if kit::btn(
        ui,
        c,
        rx,
        14.0,
        tw,
        28.0,
        toggle_label,
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.toggle_reduce_motion();
    }
    rx -= 8.0;

    // 搜索框：回车提交（toast 提示）
    let sw = 160.0;
    rx -= sw;
    let search_rect = c.rect(rx, 13.0, sw, 30.0);
    kit::input_bg(&p, search_rect, true);
    let ic = c.pt(rx + 14.0, 27.0);
    p.circle_stroke(ic, c.px(4.0), Stroke::new(c.px(1.3), MUTED));
    p.line_segment(
        [c.pt(rx + 17.0, 30.0), c.pt(rx + 20.5, 33.5)],
        Stroke::new(c.px(1.3), MUTED),
    );
    let inner = widgets::inset(search_rect, c.px(26.0), c.px(4.0));
    let edit = egui::TextEdit::singleline(&mut st.search_input)
        .frame(egui::Frame::NONE)
        .font(theme::font(c.px(12.0)))
        .text_color(INK)
        .hint_text(egui::RichText::new("搜索").color(DIM).size(c.px(12.0)))
        .margin(egui::Margin::same(0));
    let resp = ui.put(inner, edit);
    if resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
        st.submit_search();
    }
    rx -= 10.0;

    // 账号（真实连接时为 username · role；离线时为本地默认账号）
    let account = st.account_label();
    let acc_w = kit::pill_w(&account, 11.5);
    rx -= acc_w;
    widgets::pill(
        &p,
        c.rect(rx, 16.5, acc_w, 23.0),
        &account,
        if st.remote.is_connected() {
            INK2
        } else {
            MUTED
        },
        with_alpha(PANEL2, 210),
        Some(LINE),
        c.px(11.5),
    );
    rx -= 14.0;

    // 连接状态：`server_connected` 为已连接本地服务端或真实连接成功；`server_url` 在真实连接时已换成真实 host:port。
    let (dotc, conn_text) = if st.server_connected {
        (OK, format!("已连接服务端 · 本地 {}", st.server_url))
    } else {
        (DANGER, "未连接服务端".to_string())
    };
    let conn_w = kit::est_w(&conn_text, 12.0) + 16.0;
    rx -= conn_w;
    widgets::dot_label(
        &p,
        c.pt(rx + 4.0, 28.0),
        dotc,
        &conn_text,
        c.px(12.0),
        if st.server_connected { INK2 } else { DANGER },
    );

    // 副标题（空间足够时显示）
    let sub_x = title_right + 14.0;
    let avail = rx - 10.0 - sub_x;
    if !meta.subtitle.is_empty() && kit::est_w(meta.subtitle, 12.0) <= avail {
        text(
            &p,
            c.pt(sub_x, 29.0),
            Align2::LEFT_CENTER,
            meta.subtitle,
            c.px(12.0),
            with_alpha(DIM, 215),
        );
    }
}

/// 底部状态行（高 28）：左侧各页状态段 + 右下角产品标语。
fn draw_statusline(p: &Painter, c: &Canvas, st: &DesktopState, page: Page) {
    let y0 = c.vh - STATUS_H;
    p.rect_filled(
        c.rect(SIDEBAR_W, y0, c.vw - SIDEBAR_W, STATUS_H),
        0.0,
        Color32::from_rgba_unmultiplied(5, 8, 23, 170),
    );
    kit::hline(p, c, SIDEBAR_W, c.vw, y0, LINE);
    let segs = pages::status_segments(page, st);
    let mut x = INNER_X0;
    // 右下角固定产品标语（不再显示设计稿 / 审核口径）。
    let plan_w = kit::est_w(q1_ui::copy::DESIGN_APPROVED, 11.0) + 24.0;
    for s in segs {
        let w = kit::est_w(&s, 11.0);
        if x + w > c.vw - PAD - plan_w {
            break;
        }
        text(
            p,
            c.pt(x, y0 + 14.0),
            Align2::LEFT_CENTER,
            &s,
            c.px(11.0),
            DIM,
        );
        x += w + 20.0;
    }
    text(
        p,
        c.pt(c.vw - PAD, y0 + 14.0),
        Align2::RIGHT_CENTER,
        q1_ui::copy::DESIGN_APPROVED,
        c.px(11.0),
        with_alpha(SKY, 160),
    );
}

/// 截断到 `max` 个字符（加省略号）。
fn truncate_chars(s: &str, max: usize) -> String {
    let n = s.chars().count();
    if n <= max {
        s.to_string()
    } else {
        let mut out: String = s.chars().take(max).collect();
        out.push('…');
        out
    }
}

/// D-07 决定确认弹窗：遮罩淡入 + 卡片滑入；按钮在遮罩之后注册（优先命中）。
fn draw_decision_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, modal: Modal) {
    let a = st.modal_anim.value().clamp(0.0, 1.0);
    let p = ui.painter().clone();
    let scrim = with_alpha(
        Color32::from_rgb(2, 6, 20),
        (modal_scrim_alpha(a) * 255.0) as u8,
    );
    p.rect_filled(c.bounds(), 0.0, scrim);
    let scrim_resp = ui.interact(
        c.bounds(),
        ui.scope_id().with("modal-scrim"),
        Sense::click(),
    );

    let dy = modal_offset(a, st.reduce_motion);
    let w = 520.0;
    let h = 240.0;
    let x = (c.vw - w) * 0.5;
    let y = (c.vh - h) * 0.5 + dy;
    let card = c.rect(x, y, w, h);
    widgets::card(
        &p,
        card,
        18.0,
        Color32::from_rgb(13, 24, 56),
        Some(with_alpha(GOLD, 110)),
    );
    kit::text_bold(
        &p,
        c.pt(x + 24.0, y + 34.0),
        Align2::LEFT_CENTER,
        format!("{}？", modal.decision.confirm_label()),
        c.px(18.0),
        INK,
    );
    widgets::paragraph(
        &p,
        c.rect(x + 24.0, y + 58.0, w - 48.0, 58.0),
        modal.decision.modal_body(),
        c.px(12.5),
        MUTED,
        c.px(20.0),
    );
    let summary = format!(
        "审核意见（{} 字）：{}",
        st.review_comment.chars().count(),
        truncate_chars(&st.review_comment, 56)
    );
    widgets::paragraph(
        &p,
        c.rect(x + 24.0, y + 122.0, w - 48.0, 44.0),
        &summary,
        c.px(11.5),
        DIM,
        c.px(18.0),
    );
    let reduce = st.reduce_motion;
    let by = y + h - 52.0;
    let cancel_x = x + w - 24.0 - 104.0;
    let confirm_w = 136.0;
    let confirm_x = cancel_x - 10.0 - confirm_w;
    let confirm_label = modal.decision.confirm_label();
    if kit::btn(
        ui,
        c,
        cancel_x,
        by,
        104.0,
        34.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.cancel_modal();
        return;
    }
    if kit::btn(
        ui,
        c,
        confirm_x,
        by,
        confirm_w,
        34.0,
        confirm_label,
        ButtonKind::Primary,
        reduce,
        true,
    ) {
        st.confirm_decision();
        return;
    }
    if scrim_resp.clicked() {
        let inside = scrim_resp
            .interact_pointer_pos()
            .map(|pos| card.contains(pos))
            .unwrap_or(false);
        if !inside {
            st.cancel_modal();
        }
    }
    let _ = (DANGER, WARN);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fit_window_size_adapts_to_monitor_and_never_exceeds_it() {
        // 大屏 / 2K / 4K：默认 1440×900 放得下 → 不改窗口。
        assert_eq!(fit_window_size(None), None);
        assert_eq!(fit_window_size(Some(vec2(1920.0, 1080.0))), None);
        assert_eq!(fit_window_size(Some(vec2(2560.0, 1440.0))), None);
        assert_eq!(fit_window_size(Some(vec2(3840.0, 2160.0))), None);
        // 1080p @150% → 逻辑 1280×720：收小到屏幕内（宽 94%、高 88%）。
        assert_eq!(
            fit_window_size(Some(vec2(1280.0, 720.0))),
            Some((1203.0, 634.0))
        );
        // 1366×768 @100%
        assert_eq!(
            fit_window_size(Some(vec2(1366.0, 768.0))),
            Some((1284.0, 676.0))
        );
        // 1024×600 小屏：下限不超屏。
        let (w, h) = fit_window_size(Some(vec2(1024.0, 600.0))).expect("小屏需收小");
        assert!(w <= 1024.0 && h <= 600.0, "{w}x{h}");
        assert!(w >= 960.0 && h >= 540.0, "{w}x{h}");
        // 4:3 / 800×600 / 带鱼屏 / 竖屏：都不超过显示器逻辑尺寸。
        for (mw, mh) in [
            (1024.0_f32, 768.0_f32),
            (800.0, 600.0),
            (3440.0, 1440.0),
            (1080.0, 1920.0),
            (600.0, 1024.0),
        ] {
            if let Some((w, h)) = fit_window_size(Some(vec2(mw, mh))) {
                assert!(w <= mw && h <= mh, "{mw}x{mh} -> {w}x{h}");
                assert!(w >= 300.0 && h >= 220.0, "{mw}x{mh} -> {w}x{h}");
            }
        }
        // 非法值不参与适配。
        assert_eq!(fit_window_size(Some(vec2(f32::NAN, 720.0))), None);
        assert_eq!(fit_window_size(Some(vec2(0.0, 0.0))), None);
    }

    #[test]
    fn canvas_fits_and_centers_desktop_1440x900() {
        let full = Rect::from_min_size(pos2(0.0, 0.0), vec2(1440.0, 900.0));
        let c = Canvas::new(full);
        assert!((c.scale - 1.0).abs() < 1e-6);
        assert_eq!((c.vw, c.vh), (LOGICAL_W, LOGICAL_H));
        assert_eq!(c.pt(0.0, 0.0), pos2(0.0, 0.0));
        assert_eq!(c.bounds(), full);
        assert_eq!(
            c.rect(236.0, 70.0, 100.0, 40.0),
            Rect::from_min_size(pos2(236.0, 70.0), vec2(100.0, 40.0))
        );
        // 内容区辅助：1440×900 下为右边界 1420、可用宽 1184、底部 852。
        assert!((c.inner_x1() - 1420.0).abs() < 1e-4);
        assert!((c.inner_w() - 1184.0).abs() < 1e-4);
        assert!((c.bottom() - 852.0).abs() < 1e-4);
    }

    #[test]
    fn canvas_scales_uniformly_and_fills_other_sizes() {
        // 1920×1080（16:9）：按高度适配 1.2，逻辑宽扩展为 1600、高 900；左上角贴窗、整窗铺满。
        let wide = Rect::from_min_size(pos2(0.0, 0.0), vec2(1920.0, 1080.0));
        let c = Canvas::new(wide);
        assert!((c.scale - 1.2).abs() < 1e-6);
        assert!(c.origin.x.abs() < 1e-3);
        assert!(c.origin.y.abs() < 1e-3);
        assert!((c.vw - 1600.0).abs() < 1e-3);
        assert!((c.vh - 900.0).abs() < 1e-3);
        assert!((c.bounds().width() - 1920.0).abs() < 1e-2);
        assert!((c.bounds().height() - 1080.0).abs() < 1e-2);
        // 1100×700（小于基准 16:10 的窗口）：按宽度适配，逻辑高扩展（无上下黑边）。
        let small = Rect::from_min_size(pos2(0.0, 0.0), vec2(1100.0, 700.0));
        let c2 = Canvas::new(small);
        let expect = 1100.0_f32 / 1440.0;
        assert!((c2.scale - expect).abs() < 1e-5);
        assert!(c2.origin.x.abs() < 1e-3);
        assert!(c2.origin.y.abs() < 1e-3);
        assert!((c2.vw - 1440.0).abs() < 1e-2);
        assert!(c2.vh > 900.0);
        assert!((c2.bounds().height() - 700.0).abs() < 1e-2);
        // 极小窗口：scale 下限 0.3
        let tiny = Rect::from_min_size(pos2(0.0, 0.0), vec2(60.0, 40.0));
        assert_eq!(Canvas::new(tiny).scale, 0.3);
    }

    #[test]
    fn canvas_is_full_bleed_at_common_resolutions() {
        // 常见窗口 / 全屏分辨率：画布必须等于（覆盖）整窗，不留黑边；逻辑尺寸不小于 1440×900。
        let cases = [
            (1024.0_f32, 768.0_f32), // 4:3
            (1280.0, 720.0),         // 16:9
            (1600.0, 900.0),         // 16:9
            (1920.0, 1080.0),        // 16:9 FHD
            (1920.0, 1200.0),        // 16:10
            (2560.0, 1080.0),        // 21:9 带鱼屏
            (2560.0, 1440.0),        // 16:9 QHD
            (1440.0, 1080.0),        // 4:3（基准宽、更高）
            (1440.0, 900.0),         // 基准
            (3840.0, 2160.0),        // 4K（scale 上限 3.0 以内：2.4）
            (3000.0, 2000.0),        // 大于 scale 上限 3.0 的窗口
            (1600.0, 1000.0),        // 16:10
        ];
        for (w, h) in cases {
            let full = Rect::from_min_size(pos2(10.0, 20.0), vec2(w, h));
            let c = Canvas::new(full);
            let b = c.bounds();
            assert!(c.vw >= LOGICAL_W - 1e-3, "{w}x{h}: vw={}", c.vw);
            assert!(c.vh >= LOGICAL_H - 1e-3, "{w}x{h}: vh={}", c.vh);
            assert!(
                b.width() >= w - 0.5 && b.height() >= h - 0.5,
                "{w}x{h}: bounds={b:?} scale={}",
                c.scale
            );
            // 铺满而非溢出成大面积：画布至多超出窗口 1 个逻辑像素以内（浮点误差）。
            assert!(
                b.width() <= w + c.scale.max(1.0) && b.height() <= h + c.scale.max(1.0),
                "{w}x{h}: bounds={b:?} scale={}",
                c.scale
            );
            assert_eq!(c.origin, full.left_top());
            // 画布左上角 = 0 逻辑坐标在窗口左上角；右下角贴窗口右下角。
            assert!((b.right() - full.right()).abs() <= c.scale.max(1.0));
            assert!((b.bottom() - full.bottom()).abs() <= c.scale.max(1.0));
            // 内容区随逻辑尺寸铺开：右边界 / 可用宽 / 底部都以 vw、vh 为基准。
            assert!((c.inner_x1() - (c.vw - PAD)).abs() < 1e-3);
            assert!((c.inner_w() - (c.vw - PAD - INNER_X0)).abs() < 1e-3);
            assert!((c.bottom() - (c.vh - STATUS_H - PAD)).abs() < 1e-3);
            assert!(c.inner_w() >= 1184.0 - 1e-3);
            assert!(c.bottom() >= 852.0 - 1e-3);
        }
        // 具体期望值：1440×1080 → 纵向扩展 180；1024×768 → 纵向扩展 180。
        let c = Canvas::new(Rect::from_min_size(pos2(0.0, 0.0), vec2(1440.0, 1080.0)));
        assert!(
            (c.scale - 1.0).abs() < 1e-6
                && (c.vw - 1440.0).abs() < 1e-3
                && (c.vh - 1080.0).abs() < 1e-3
        );
        let c = Canvas::new(Rect::from_min_size(pos2(0.0, 0.0), vec2(1024.0, 768.0)));
        assert!((c.vw - 1440.0).abs() < 1e-2 && (c.vh - 1080.0).abs() < 1e-2);
    }

    #[test]
    fn shifted_canvas_moves_origin_by_logical_dy() {
        let c = Canvas::new(Rect::from_min_size(pos2(0.0, 0.0), vec2(1440.0, 900.0)));
        let cc = c.shifted_y(6.0);
        assert!((cc.pt(0.0, 0.0).y - 6.0).abs() < 1e-5);
        assert_eq!(cc.scale, c.scale);
        assert_eq!((cc.vw, cc.vh), (c.vw, c.vh));
        let c2 = Canvas::new(Rect::from_min_size(pos2(0.0, 0.0), vec2(720.0, 450.0)));
        let cc2 = c2.shifted_y(6.0);
        assert!((cc2.pt(0.0, 0.0).y - 3.0).abs() < 1e-5);
        assert_eq!((cc2.vw, cc2.vh), (c2.vw, c2.vh));
    }
}
