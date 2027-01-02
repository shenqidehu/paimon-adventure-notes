//! q1-app —— 手机端（Android）应用装配层：状态 + 路由 + 页面（自研纯 Rust + egui，无 Web）。
//!
//! 2026-12-31 P0 效果图（`docs/design/ui-p0/`）经用户批准；本 crate 实现手机端 P0 全部页面：
//! M-01 星图首页、M-02 星点详情抽屉、M-03 手机笔记、M-04 问派蒙浮层、M-05 拍照批改 · 取景与提交、
//! M-06 批改结果总览、M-07 逐采分点批阅、M-08 刷题模式（专注态）、M-09 冒险沙漏 · 计时器（专注态），
//! 以及 Q6 未出图状态与设置页（验收用开关）。全部动效时间驱动（`q1_ui::motion`）。
//!
//! 演示数据全部自编（`demo.rs`），不含真实教辅、真实题库或用户数据；不预置 AI provider / 密钥。
//! 字体使用本机系统中文字体（`q1_ui::theme::install_fonts`），不把字体文件入库。

pub mod ai;
pub mod canvas;
pub mod demo;
pub mod pages;
pub mod platform;
pub mod remote;
pub mod state;
pub mod storage;

#[cfg(test)]
mod back_nav_tests;
#[cfg(test)]
mod test_support;

use std::time::{Duration, Instant};

use eframe::egui;
use q1_ui::starfield::{self, Star};

use crate::canvas::Canvas;
use crate::state::{AppState, BackAction};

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
        // 平台输入泵（Android：把系统输入法提交的文本增量注入本帧 egui 事件；桌面为空操作）。
        platform::pump_ime(&ctx);
        // 系统返回键（Android 手势 / 返回键 → winit BrowserBack → egui Key::BrowserBack）。
        // 优先收起输入法焦点；否则交给页面状态机：关浮层 → 返回上一页 → 首页关闭应用。
        if ctx.input(|i| i.key_pressed(egui::Key::BrowserBack)) {
            if ctx.egui_wants_keyboard_input() {
                ctx.memory_mut(|m| {
                    if let Some(id) = m.focused() {
                        m.surrender_focus(id);
                    }
                });
                log::info!("q1-app: back key → 收起输入焦点");
            } else {
                let action = self.state.system_back();
                log::info!(
                    "q1-app: back key → {:?} (screen={:?}, history={})",
                    action,
                    self.state.screen,
                    self.state.history_len()
                );
                if action == BackAction::Exit {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                }
            }
        }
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

        if ctx.output(|o| o.ime.is_some()) {
            // 输入期间高频重绘：Android 的系统输入法提交不会被 winit 感知，只能定时轮询
            // 输入代理（`platform::pump_ime`）读取增量。
            ctx.request_repaint_after(Duration::from_millis(50));
        } else if self.state.wants_repaint() {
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
/// - `Q1_SCREEN=notes|paimon|capture|overview|point|focus|hourglass|settings|starcard|warmup|
///   library|echo|echochain|sheet|workshop|bag|extract|ingest|review`
///   （P1：`starcard`=M-10 星卡翻卡、`warmup`=M-11 热身小练、`library`=M-12 万卷库 · 题型卡、
///   `echo` / `echochain`=M-14 回响 · 四阶链；P2：`sheet` / `workshop`=M-13 卷轴工坊 · 选题单只读、
///   `bag`=M-15 我的行囊、`extract`=M-16 拍试卷 → 新星点候选、`ingest`=M-17 手机拍照录入、
///   `review`=M-18 待审精简决定卡；`focus`=M-08 保留）
/// - `Q1_STAR_PRESET=mid|back`（M-10 效果图中途态 / 背面态）、
///   `Q1_WARMUP_PRESET=mid|summary`（M-11 效果图做题中 / 小结态）、
///   `Q1_SHEET_PRESET=empty`（M-13 空选题单）、`Q1_EXTRACT_PRESET=map`（M-16 新星点候选落图）、
///   `Q1_INGEST_PRESET=fail`（M-17 识别失败 + 单页重试）、
///   `Q1_REVIEW_PRESET=self|member|detail`（M-18 自审置灰 / 普通成员 403 / 看详情只读浮层）、
///   `Q1_BAG_PRESET=entries`（M-15 更多入口面板展开）——仅本机验收预设，离线演示分支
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
    if let Ok(screen) = std::env::var("Q1_SCREEN")
        && let Some(target) = screen_from_name(&screen)
    {
        st.goto(target);
        st.screen_anim.snap(1.0);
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
    // 问派蒙本地 AI（仅本地验收）：Q1_AI_BASE_URL / Q1_AI_MODEL / Q1_AI_KEY（可空，本地免鉴权）。
    // 密钥只从环境变量读入内存：不打印、不落盘、不写日志。
    if let (Ok(url), Ok(model)) = (
        std::env::var("Q1_AI_BASE_URL"),
        std::env::var("Q1_AI_MODEL"),
    ) && !url.trim().is_empty()
        && !model.trim().is_empty()
    {
        st.ai.base_url = url.trim().to_owned();
        st.ai.model = model.trim().to_owned();
        st.ai.api_key = std::env::var("Q1_AI_KEY").unwrap_or_default();
        st.configure_ai();
    }
    // P1 效果图静态对照预设（仅验收辅助；在连接之后应用，避免被 clear_remote_data 清掉）。
    if st.screen == state::Screen::StarCard {
        match std::env::var("Q1_STAR_PRESET").as_deref() {
            Ok("mid") => st.star.preset_mid(),
            Ok("back") => st.star.preset_back(),
            _ => {}
        }
    }
    if st.screen == state::Screen::Warmup {
        match std::env::var("Q1_WARMUP_PRESET").as_deref() {
            Ok("mid") => st.warmup.preset_mid(),
            Ok("summary") => st.warmup.preset_summary(),
            _ => {}
        }
    }
    if st.screen == state::Screen::Library
        && let Ok(id) = std::env::var("Q1_LIBRARY_OPEN")
        && !id.trim().is_empty()
    {
        // 验收辅助：Q1_SCREEN=library + Q1_LIBRARY_OPEN=qt_demo01 直达详情七段。
        st.library_open(id.trim().to_owned());
    }
    // P2 效果图静态对照预设（仅验收辅助；离线演示分支）。
    if st.screen == state::Screen::Sheet
        && std::env::var("Q1_SHEET_PRESET").as_deref() == Ok("empty")
    {
        // 空选题单（mobile-m13-empty.png）。
        st.sheet.demo_empty = true;
    }
    if st.screen == state::Screen::Extract
        && std::env::var("Q1_EXTRACT_PRESET").as_deref() == Ok("map")
    {
        // 新星点候选落图（mobile-m16-map.png）。
        st.extract.step = state::ExtractStep::Map;
    }
    if std::env::var("Q1_INGEST_PRESET").as_deref() == Ok("fail") {
        // 识别失败（mobile-m17-fail.png）。
        st.ingest.preset_fail = true;
        st.ingest.demo_retried = false;
    }
    if st.screen == state::Screen::Review {
        match std::env::var("Q1_REVIEW_PRESET").as_deref() {
            // 自审置灰（mobile-m18-selfreview.png）。
            Ok("self") => st.review.demo_mode = state::ReviewDemo::SelfReview,
            // 普通 member（403 FORBIDDEN 提示）。
            Ok("member") => st.review.demo_mode = state::ReviewDemo::Member,
            // 「看详情」只读浮层展开态（验收辅助）。
            Ok("detail") => st.review.detail_open = true,
            _ => {}
        }
    }
    if st.screen == state::Screen::Bag && std::env::var("Q1_BAG_PRESET").as_deref() == Ok("entries")
    {
        // 「更多入口」面板展开态（保留入口对照）。
        st.bag.entries_open = true;
    }
}

/// `Q1_SCREEN` 取值 → 屏幕（纯函数，便于单测）。
fn screen_from_name(name: &str) -> Option<state::Screen> {
    Some(match name {
        "home" => state::Screen::Home,
        "notes" => state::Screen::Notes,
        "paimon" => state::Screen::Paimon,
        "capture" => state::Screen::Capture,
        "overview" => state::Screen::Overview,
        "point" => state::Screen::PointDetail,
        "focus" => state::Screen::Focus,
        "hourglass" => state::Screen::Hourglass,
        "settings" => state::Screen::Settings,
        "starcard" => state::Screen::StarCard,
        "warmup" => state::Screen::Warmup,
        "library" => state::Screen::Library,
        "echo" | "echochain" => state::Screen::Echo,
        // P2：`sheet` / `workshop` = M-13 卷轴工坊 · 选题单；`bag` = M-15 我的行囊；
        // `extract` = M-16 拍试卷 → 新星点候选；`ingest` = M-17 手机拍照录入；`review` = M-18 待审精简决定卡。
        "sheet" | "workshop" => state::Screen::Sheet,
        "bag" => state::Screen::Bag,
        "extract" => state::Screen::Extract,
        "ingest" => state::Screen::Ingest,
        "review" => state::Screen::Review,
        _ => return None,
    })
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

    #[test]
    fn q1_screen_names_map_to_new_and_existing_pages() {
        assert_eq!(screen_from_name("starcard"), Some(state::Screen::StarCard));
        assert_eq!(screen_from_name("warmup"), Some(state::Screen::Warmup));
        assert_eq!(screen_from_name("library"), Some(state::Screen::Library));
        assert_eq!(screen_from_name("echo"), Some(state::Screen::Echo));
        assert_eq!(screen_from_name("echochain"), Some(state::Screen::Echo));
        // P0 旧取值保持可用。
        assert_eq!(screen_from_name("focus"), Some(state::Screen::Focus));
        assert_eq!(
            screen_from_name("hourglass"),
            Some(state::Screen::Hourglass)
        );
        assert_eq!(screen_from_name("notes"), Some(state::Screen::Notes));
        assert_eq!(screen_from_name("bag"), Some(state::Screen::Bag));
        // P2：M-13（sheet / workshop）、M-15（bag）、M-16（extract）、M-17（ingest）、M-18（review）。
        assert_eq!(screen_from_name("sheet"), Some(state::Screen::Sheet));
        assert_eq!(screen_from_name("workshop"), Some(state::Screen::Sheet));
        assert_eq!(screen_from_name("extract"), Some(state::Screen::Extract));
        assert_eq!(screen_from_name("ingest"), Some(state::Screen::Ingest));
        assert_eq!(screen_from_name("review"), Some(state::Screen::Review));
        assert_eq!(screen_from_name("unknown-page"), None);
    }
}
