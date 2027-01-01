//! q1-app —— 手机端（Android）应用装配层：状态 + 路由 + 页面（自研纯 Rust + egui，无 Web）。
//!
//! 2026-12-31 P0 效果图（`docs/design/ui-p0/`）经用户批准；本 crate 实现手机端 P0 全部页面：
//! M-01 星图首页、M-02 星点详情抽屉、M-03 手机笔记、M-04 问派蒙浮层、M-05 拍照批改 · 取景与提交、
//! M-06 批改结果总览、M-07 逐采分点批阅、M-08 刷题模式（专注态）、M-09 冒险沙漏 · 计时器（专注态），
//! 以及 Q6 未出图状态与设置页（验收用开关）。全部动效时间驱动（`q1_ui::motion`）。
//!
//! 演示数据全部自编（`demo.rs`），不含真实教辅、真实题库或用户数据；不预置 AI provider / 密钥。
//! 字体使用本机系统中文字体（`q1_ui::theme::install_fonts`），不把字体文件入库。

pub mod canvas;
pub mod demo;
pub mod pages;
pub mod remote;
pub mod state;

use std::time::{Duration, Instant};

use eframe::egui;
use q1_ui::starfield::{self, Star};

use crate::canvas::Canvas;
use crate::state::AppState;

/// 窗口标题（英文，避免无中文字体时缺字；界面内标题为中文）。
pub const APP_TITLE: &str = "Paimon's Adventure Notes";

/// 共享应用根对象。
pub struct Q1App {
    state: AppState,
    stars: Vec<Star>,
    font_path: Option<String>,
    last_frame: Option<Instant>,
}

impl Q1App {
    /// 由 eframe 创建入口调用。
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        // UI 审批 gate：P0 效果图已于 2026-12-31 经用户批准（编译期校验审批常量）。
        const _: () = assert!(q1_ui::UI_IMPLEMENTATION_APPROVED);
        q1_ui::theme::apply_style(&cc.egui_ctx);
        let font_path = q1_ui::theme::install_fonts(&cc.egui_ctx);
        let mut state = AppState::new();
        apply_env_overrides(&mut state);
        Self {
            state,
            stars: starfield::generate_stars(0x51A7_2026, 90),
            font_path,
            last_frame: None,
        }
    }

    /// 当前应用版本。
    pub fn version(&self) -> &'static str {
        q1_core::PRODUCT_VERSION
    }

    /// 当前状态（测试/验收用）。
    pub fn state(&self) -> &AppState {
        &self.state
    }

    /// 可变状态（测试/验收用）。
    pub fn state_mut(&mut self) -> &mut AppState {
        &mut self.state
    }

    /// 实际加载到的系统中文字体路径（没有找到时为 `None`，回退 egui 默认字体）。
    pub fn font_path(&self) -> Option<&str> {
        self.font_path.as_deref()
    }
}

impl eframe::App for Q1App {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        let now = Instant::now();
        let dt = self
            .last_frame
            .map(|t| now.duration_since(t).as_secs_f32())
            .unwrap_or(0.016)
            .min(0.1);
        self.last_frame = Some(now);
        if !self.state.freeze {
            self.state.tick(dt);
        } else {
            // 冻结时间（截图/验收辅助）时仍消费后台连接事件，便于截到真实数据画面。
            self.state.poll_remote();
        }

        let full = ui.max_rect();
        let painter = ui.painter().clone();
        // 全屏星空背景（垂直渐变 + 光晕 + 确定性星点；reduce_motion 时星点静止）。
        starfield::paint_background(
            &painter,
            full,
            self.state.time,
            self.state.reduce_motion,
            &self.stars,
        );
        // 手机逻辑画布 390×844，等比缩放居中。
        let c = Canvas::new(full);
        if std::env::var_os("Q1_DEBUG_UI").is_some() && self.state.time <= 0.05 {
            eprintln!(
                "Q1_DEBUG_UI full={:?} clip={:?} scale={} origin={:?} ppp={} font={:?}",
                full,
                ui.clip_rect(),
                c.scale,
                c.origin,
                ctx.pixels_per_point(),
                self.font_path
            );
        }
        // 画布外暗角（左右/上下留白处压暗，突出手机画面）。
        let bounds = c.bounds();
        if bounds != full {
            painter.rect_filled(
                egui::Rect::from_min_max(full.left_top(), egui::pos2(full.right(), bounds.top())),
                0.0,
                egui::Color32::from_rgba_unmultiplied(2, 5, 16, 120),
            );
        }
        pages::draw(ui, &c, &mut self.state);

        if self.state.wants_repaint() {
            ctx.request_repaint_after(Duration::from_millis(16));
        } else {
            ctx.request_repaint_after(Duration::from_millis(250));
        }
    }
}

/// 共享窗口标题。
pub fn app_title() -> &'static str {
    APP_TITLE
}

/// 本地验收辅助：通过环境变量直接进入指定页面 / 状态（不写盘、不影响默认行为）。
///
/// - `Q1_SCREEN=notes|paimon|capture|overview|point|focus|hourglass|settings|library|echo|bag`
/// - `Q1_DRAWER=1`（打开 M-02 抽屉）、`Q1_REDUCE_MOTION=1`、`Q1_AI_OFF=1`、`Q1_NO_RUBRIC=1`、
///   `Q1_EMPTY=1`、`Q1_CAPTURE_FAIL=1`、`Q1_COLLAPSED=1`、`Q1_PAIMON_FAILED=1`、`Q1_CAPTURE_PHASE=upload|recognize|failed`
fn apply_env_overrides(st: &mut AppState) {
    let flag = |name: &str| {
        std::env::var(name)
            .map(|v| v == "1" || v == "true")
            .unwrap_or(false)
    };
    if flag("Q1_REDUCE_MOTION") {
        st.reduce_motion = true;
    }
    if flag("Q1_AI_OFF") {
        st.ai_connected = false;
    }
    if flag("Q1_NO_RUBRIC") {
        st.no_rubric_next = true;
    }
    if flag("Q1_EMPTY") {
        st.empty_archive = true;
    }
    if flag("Q1_CAPTURE_FAIL") {
        st.capture_fail_next = true;
    }
    if flag("Q1_COLLAPSED") {
        st.task_card_collapsed = true;
    }
    if flag("Q1_PAIMON_FAILED") {
        st.paimon_failed = true;
    }
    if let Ok(screen) = std::env::var("Q1_SCREEN") {
        let target = match screen.as_str() {
            "notes" => Some(state::Screen::Notes),
            "paimon" => Some(state::Screen::Paimon),
            "capture" => Some(state::Screen::Capture),
            "overview" => Some(state::Screen::Overview),
            "point" => Some(state::Screen::PointDetail),
            "focus" => Some(state::Screen::Focus),
            "hourglass" => Some(state::Screen::Hourglass),
            "settings" => Some(state::Screen::Settings),
            "library" => Some(state::Screen::Library),
            "echo" => Some(state::Screen::Echo),
            "bag" => Some(state::Screen::Bag),
            _ => None,
        };
        if let Some(target) = target {
            st.goto(target);
            st.screen_anim.snap(1.0);
        }
    }
    if flag("Q1_DRAWER") {
        st.open_star(0);
        st.drawer.snap(1.0);
    }
    if let Ok(phase) = std::env::var("Q1_CAPTURE_PHASE")
        && st.screen == state::Screen::Capture
    {
        match phase.as_str() {
            "upload" => {
                st.capture_phase = state::CapturePhase::Uploading;
                st.capture_progress.snap(0.62);
            }
            "recognize" => {
                st.capture_phase = state::CapturePhase::Recognizing;
            }
            "failed" => {
                st.capture_phase = state::CapturePhase::Failed;
            }
            _ => {}
        }
    }
    // 无细则批阅：直接进入无细则降级视图。
    if flag("Q1_NO_RUBRIC") && st.screen == state::Screen::Overview {
        st.has_rubric = false;
    }
    // 已应用 diff（M-03 的“已应用 · 可撤销”态）。
    if flag("Q1_DIFF_APPLIED") {
        st.diff_state = state::DiffState::Applied;
    }
    // 批阅全部判完（M-07 的“全部判完 → 生成阅笺”态）。
    if flag("Q1_ALL_RESOLVED") {
        st.point_scores = [Some(2), Some(1), Some(0), Some(2), Some(1)];
    }
    // 沙漏结束（M-09 的结束小结态）。
    if flag("Q1_HG_FINISHED") {
        st.hg_finished = true;
        st.hg_running = false;
        st.hg_left = 0.0;
    }
    // 刷题交卷确认弹窗。
    if flag("Q1_QUIZ_CONFIRM") {
        st.quiz_confirm = true;
    }
    // 截图/验收辅助：冻结时间并把所有动画直接落到终点（便于 PrintWindow 抓到完整静态帧）。
    if flag("Q1_FREEZE") {
        st.freeze = true;
        st.screen_anim.snap(1.0);
        st.drawer.snap(st.drawer.target());
        st.ring_anim.snap(1.0);
        st.answer_anim.snap(1.0);
        st.point_anim.snap(1.0);
        st.capture_progress.snap(1.0);
        st.map_view.zoom = st.map_view.zoom_target;
        st.map_view.select_anim.snap(1.0);
    }
    // 服务端连接（仅本地验收）：Q1_REMOTE_URL / Q1_REMOTE_USER / Q1_REMOTE_PASS / Q1_REMOTE_REGISTER。
    if let Ok(user) = std::env::var("Q1_REMOTE_USER")
        && !user.trim().is_empty()
    {
        if let Ok(url) = std::env::var("Q1_REMOTE_URL")
            && !url.trim().is_empty()
        {
            st.remote.base_url = url;
        }
        st.remote.username = user.trim().to_owned();
        st.remote.password = std::env::var("Q1_REMOTE_PASS").unwrap_or_default();
        st.remote.register = flag("Q1_REMOTE_REGISTER");
        st.connect_remote();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn title_is_stable() {
        assert_eq!(app_title(), "Paimon's Adventure Notes");
    }

    #[test]
    fn ui_gate_open_and_state_defaults() {
        let open = q1_ui::UI_IMPLEMENTATION_APPROVED;
        assert!(open);
        let st = AppState::new();
        assert_eq!(st.screen, state::Screen::Home);
        assert!(st.ai_connected);
        assert_eq!(st.earned_score(), 4);
        assert_eq!(st.star_map.nodes.len(), 14);
    }
}
