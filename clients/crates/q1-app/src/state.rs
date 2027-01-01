//! 手机端应用状态：屏幕路由、动画量、演示数据与交互状态（全部可单测）。

use q1_ui::motion::{Animated01, Toast};
use q1_ui::starmap::{StarMap, StarMapView};

use crate::demo;
use crate::remote::{self, RemoteData, RemoteEvent, RemoteState, RemoteStatus};

/// 手机端屏幕（P0 九页 + 占位页 + 设置）。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Screen {
    /// M-01 星图首页。
    Home,
    /// M-03 手机笔记。
    Notes,
    /// M-04 问派蒙浮层（背景为笔记页）。
    Paimon,
    /// M-05 拍照批改 · 取景与提交。
    Capture,
    /// M-06 批改结果总览。
    Overview,
    /// M-07 逐采分点批阅。
    PointDetail,
    /// M-08 刷题模式（专注态）。
    Focus,
    /// M-09 冒险沙漏 · 计时器（专注态）。
    Hourglass,
    /// 设置（验收：动效开关、AI 连接状态、细则有无等）。
    Settings,
    /// 万卷库（P1 占位）。
    Library,
    /// 回响（P1 占位）。
    Echo,
    /// 我的行囊（P1 占位）。
    Bag,
}

impl Screen {
    /// 是否专注态（无 tabbar、无悬浮球、无星点）。
    pub fn is_focus(self) -> bool {
        matches!(self, Screen::Focus | Screen::Hourglass)
    }

    /// 是否显示底部导航。
    pub fn shows_tabbar(self) -> bool {
        matches!(
            self,
            Screen::Home | Screen::Notes | Screen::Library | Screen::Echo | Screen::Bag
        )
    }
}

/// 拍照/识别阶段（M-05 的未出图状态）。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum CapturePhase {
    /// 取景中。
    Framing,
    /// 上传中（进度条 + spinner）。
    Uploading,
    /// 识别中（spinner + 文案）。
    Recognizing,
    /// 识别失败（错误条 + 重试）。
    Failed,
}

/// 笔记页 AI diff 卡状态。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum DiffState {
    /// 待确认（草稿未写入）。
    Pending,
    /// 已应用（可撤销）。
    Applied,
    /// 已撤销。
    Undone,
}

/// 应用状态。
pub struct AppState {
    /// 当前屏幕。
    pub screen: Screen,
    /// 星图数据。
    pub star_map: StarMap,
    /// 星图视图（缩放/平移/选中）。
    pub map_view: StarMapView,
    /// 当前选中的星点（0 = 动量守恒）。
    pub selected_star: usize,
    /// M-02 抽屉是否打开。
    pub drawer_open: bool,
    /// 抽屉动画 0→1。
    pub drawer: Animated01,
    /// 屏幕切换动画 0→1（淡入 + 上移）。
    pub screen_anim: Animated01,
    /// 运行时钟（秒，用于呼吸/闪烁）。
    pub time: f32,
    /// 减少动效（全部装饰动画关闭；计时仍走）。
    pub reduce_motion: bool,
    /// AI 是否已配置（未连接时显示降级条）。
    pub ai_connected: bool,
    /// 是否有评分细则（无细则降级：参考解析，不给分）。
    pub has_rubric: bool,
    /// 空档案（M-01 空态）。
    pub empty_archive: bool,
    /// 今日任务浮卡收起（M-01 浮卡收起态）。
    pub task_card_collapsed: bool,
    /// 底部输入条文本（笔记页）。
    pub note_input: String,
    /// AI 草稿 diff 状态。
    pub diff_state: DiffState,
    /// 问派蒙输入条文本。
    pub paimon_input: String,
    /// 问派蒙回答逐字显现进度（0→1）。
    pub answer_anim: Animated01,
    /// 问派蒙请求失败态。
    pub paimon_failed: bool,
    /// 逐采分点得分：None=存疑待定，Some(n)=已定分。
    pub point_scores: [Option<u8>; 5],
    /// 当前采分点下标（0..5）。
    pub point_index: usize,
    /// 采分点切换动画。
    pub point_anim: Animated01,
    /// 批注文本。
    pub point_note: String,
    /// 选中的错因胶囊下标。
    pub point_error_tag: Option<usize>,
    /// 得分环动画 0→1。
    pub ring_anim: Animated01,
    /// 轻提示。
    pub toast: Toast,
    /// 刷题：已选选项。
    pub quiz_choice: Option<usize>,
    /// 刷题：题号（1 起）。
    pub quiz_index: usize,
    /// 刷题：是否标记存疑。
    pub quiz_marked: bool,
    /// 刷题：本题草稿。
    pub quiz_draft: String,
    /// 刷题：交卷确认弹窗。
    pub quiz_confirm: bool,
    /// 刷题：已用时间（秒）。
    pub quiz_elapsed: f32,
    /// 刷题：退出确认弹窗。
    pub quiz_exit_confirm: bool,
    /// 沙漏：本轮总时长（秒）。
    pub hg_total: f32,
    /// 沙漏：剩余（秒）。
    pub hg_left: f32,
    /// 沙漏：是否计时中。
    pub hg_running: bool,
    /// 沙漏：是否已结束（小结态）。
    pub hg_finished: bool,
    /// 沙漏：小结文本。
    pub hg_summary: String,
    /// 拍照阶段。
    pub capture_phase: CapturePhase,
    /// 上传进度动画 0→1。
    pub capture_progress: Animated01,
    /// 上传/识别阶段已用时间（秒）。
    pub capture_elapsed: f32,
    /// 拍照：当前页（1..3）。
    pub capture_page: usize,
    /// 是否曾写入回响。
    pub echo_saved: bool,
    /// 设置：下次拍照是否模拟失败（验收识别失败态）。
    pub capture_fail_next: bool,
    /// 设置：下次进入批阅是否用无细则降级。
    pub no_rubric_next: bool,
    /// 验收/截图辅助：冻结时间推进（不用于生产交互）。
    pub freeze: bool,
    /// 设置页页签（0=服务端连接，1=演示开关）。
    pub settings_tab: u8,
    /// 服务端连接状态与表单（离线时页面用演示数据）。
    pub remote: RemoteState,
    /// 后台连接线程（首次连接时启动，进程内复用）。
    pub remote_handle: Option<remote::RemoteHandle>,
    /// 真实知识节点明细（离线为空；索引与 `star_map` / `selected_star` 一致）。
    pub remote_nodes: Vec<remote::RemoteNode>,
}

impl Default for AppState {
    fn default() -> Self {
        Self::new()
    }
}

impl AppState {
    /// 初始状态：M-01 星图首页。
    pub fn new() -> Self {
        let star_map = demo::star_map();
        let mut map_view = StarMapView::default();
        map_view.select(Some(0));
        Self {
            screen: Screen::Home,
            star_map,
            map_view,
            selected_star: 0,
            drawer_open: false,
            drawer: Animated01::new(0.0).with_speed(9.0),
            screen_anim: Animated01::new(1.0).with_speed(10.0),
            time: 0.0,
            reduce_motion: false,
            ai_connected: true,
            has_rubric: true,
            empty_archive: false,
            task_card_collapsed: false,
            note_input: String::new(),
            diff_state: DiffState::Pending,
            paimon_input: String::new(),
            answer_anim: Animated01::new(1.0).with_speed(1.6),
            paimon_failed: false,
            point_scores: [Some(2), Some(1), Some(0), None, Some(1)],
            point_index: 3,
            point_anim: Animated01::new(1.0).with_speed(10.0),
            point_note: String::new(),
            point_error_tag: None,
            ring_anim: Animated01::new(0.0).with_speed(3.2),
            toast: Toast::default(),
            quiz_choice: Some(1),
            quiz_index: 3,
            quiz_marked: false,
            quiz_draft: String::new(),
            quiz_confirm: false,
            quiz_elapsed: 252.0,
            quiz_exit_confirm: false,
            hg_total: 25.0 * 60.0,
            hg_left: 18.0 * 60.0 + 20.0,
            hg_running: true,
            hg_finished: false,
            hg_summary: String::new(),
            capture_phase: CapturePhase::Framing,
            capture_progress: Animated01::new(0.0).with_speed(1.4),
            capture_elapsed: 0.0,
            capture_page: 2,
            echo_saved: false,
            capture_fail_next: false,
            no_rubric_next: false,
            freeze: false,
            settings_tab: 0,
            remote: RemoteState::default(),
            remote_handle: None,
            remote_nodes: Vec::new(),
        }
    }

    /// 切换屏幕并重启进入动画。
    pub fn goto(&mut self, screen: Screen) {
        if self.screen == screen {
            return;
        }
        // 离开首页时收起抽屉
        if self.screen == Screen::Home {
            self.drawer_open = false;
            self.drawer.set_target(0.0);
        }
        self.screen = screen;
        self.screen_anim.snap(0.0);
        self.screen_anim.set_target(1.0);
        if self.reduce_motion {
            // 减少动效：直接到位，不做入场过渡。
            self.screen_anim.snap(1.0);
            self.drawer.snap(self.drawer.target());
        }
        match screen {
            Screen::Overview => {
                self.ring_anim.snap(0.0);
                self.ring_anim.set_target(1.0);
            }
            Screen::Paimon => {
                self.answer_anim.snap(0.0);
                self.answer_anim.set_target(1.0);
            }
            Screen::PointDetail => {
                self.point_anim.snap(0.0);
                self.point_anim.set_target(1.0);
            }
            Screen::Capture => {
                self.capture_phase = CapturePhase::Framing;
                self.capture_progress.snap(0.0);
                self.capture_elapsed = 0.0;
                self.capture_page = 2;
            }
            Screen::Focus => {
                self.quiz_confirm = false;
                self.quiz_exit_confirm = false;
            }
            Screen::Hourglass => {
                if self.hg_finished {
                    self.hg_finished = false;
                    self.hg_left = self.hg_total;
                }
                self.hg_running = true;
            }
            _ => {}
        }
    }

    /// 返回上一屏。
    pub fn back(&mut self) {
        let target = match self.screen {
            Screen::Notes
            | Screen::Capture
            | Screen::Focus
            | Screen::Hourglass
            | Screen::Settings => Screen::Home,
            Screen::Paimon | Screen::PointDetail => Screen::Notes,
            Screen::Overview => Screen::Capture,
            Screen::Library | Screen::Echo | Screen::Bag => Screen::Home,
            Screen::Home => Screen::Home,
        };
        if self.screen == Screen::Paimon {
            self.goto(Screen::Notes);
        } else if self.screen == Screen::PointDetail {
            self.goto(Screen::Overview);
        } else {
            self.goto(target);
        }
    }

    /// 打开星点详情抽屉。
    pub fn open_star(&mut self, index: usize) {
        self.selected_star = index;
        self.map_view.select(Some(index));
        self.drawer_open = true;
        self.drawer.set_target(1.0);
    }

    /// 关闭星点详情抽屉。
    pub fn close_drawer(&mut self) {
        self.drawer_open = false;
        self.drawer.set_target(0.0);
    }

    /// 已得分数（全部已定分项之和）。
    pub fn earned_score(&self) -> u32 {
        self.point_scores.iter().flatten().map(|v| *v as u32).sum()
    }

    /// 存疑待定分数（None 项的满分之和）。
    pub fn pending_score(&self) -> u32 {
        self.point_scores
            .iter()
            .enumerate()
            .filter(|(_, s)| s.is_none())
            .map(|(i, _)| demo::GRADING_POINTS[i].max as u32)
            .sum()
    }

    /// 满分。
    pub fn full_score(&self) -> u32 {
        demo::GRADING_POINTS.iter().map(|p| p.max as u32).sum()
    }

    /// 是否全部采分点已定夺。
    pub fn all_resolved(&self) -> bool {
        self.point_scores.iter().all(|s| s.is_some())
    }

    /// 命中数。
    pub fn hit_count(&self) -> u32 {
        self.point_scores
            .iter()
            .enumerate()
            .filter(|(i, s)| match s {
                Some(v) => *v == demo::GRADING_POINTS[*i].max && *v > 0,
                None => false,
            })
            .count() as u32
    }

    /// 漏点数（已定 0 分）。
    pub fn miss_count(&self) -> u32 {
        self.point_scores
            .iter()
            .filter(|s| matches!(s, Some(0)))
            .count() as u32
    }

    /// 存疑数。
    pub fn pending_count(&self) -> u32 {
        self.point_scores.iter().filter(|s| s.is_none()).count() as u32
    }

    /// 给某采分点定分（人工定夺）。
    pub fn award_point(&mut self, score: u8) {
        let max = demo::GRADING_POINTS[self.point_index].max;
        self.point_scores[self.point_index] = Some(score.min(max));
    }

    /// 跳到上一个/下一个采分点（带切换动画）。
    pub fn step_point(&mut self, delta: i32) {
        let n = self.point_scores.len() as i32;
        let next = (self.point_index as i32 + delta).rem_euclid(n) as usize;
        self.point_index = next;
        self.point_anim.snap(0.0);
        self.point_anim.set_target(1.0);
        self.point_note.clear();
        self.point_error_tag = None;
    }

    /// 开始拍照上传（M-05）。
    pub fn start_capture(&mut self) {
        self.capture_phase = CapturePhase::Uploading;
        self.capture_progress.snap(0.0);
        self.capture_elapsed = 0.0;
    }

    /// 每秒/每帧推进（dt 秒）。
    pub fn tick(&mut self, dt: f32) {
        let dt = dt.clamp(0.0, 0.1);
        self.poll_remote();
        self.time += dt;
        let reduce = self.reduce_motion;
        self.screen_anim.update_or_snap(dt, reduce);
        self.drawer.update_or_snap(dt, reduce);
        self.ring_anim.update_or_snap(dt, reduce);
        self.answer_anim.update_or_snap(dt, reduce);
        self.point_anim.update_or_snap(dt, reduce);
        self.capture_progress.update_or_snap(dt, reduce);
        self.map_view.update(dt, reduce);
        self.toast.update(dt);

        match self.screen {
            Screen::Focus => {
                self.quiz_elapsed += dt;
            }
            Screen::Hourglass => {
                if self.hg_running && !self.hg_finished {
                    self.hg_left = (self.hg_left - dt).max(0.0);
                    if self.hg_left <= 0.0 {
                        self.hg_finished = true;
                        self.hg_running = false;
                        self.toast.show("本轮沙漏结束 · 写一句小结吧");
                    }
                }
            }
            Screen::Capture => match self.capture_phase {
                CapturePhase::Uploading => {
                    self.capture_elapsed += dt;
                    self.capture_progress.set_target(1.0);
                    if self.capture_progress.value() >= 0.999 || self.capture_elapsed > 2.5 {
                        self.capture_phase = CapturePhase::Recognizing;
                        self.capture_elapsed = 0.0;
                    }
                }
                CapturePhase::Recognizing => {
                    self.capture_elapsed += dt;
                    if self.capture_elapsed > 1.4 {
                        if self.capture_fail_next {
                            self.capture_fail_next = false;
                            self.capture_phase = CapturePhase::Failed;
                        } else {
                            // 有细则给分 / 无细则降级
                            self.has_rubric = !self.no_rubric_next;
                            self.no_rubric_next = false;
                            self.goto(Screen::Overview);
                        }
                    }
                }
                _ => {}
            },
            _ => {}
        }
    }

    /// 是否应当持续重绘（动画中 / 计时中 / Toast）。
    pub fn wants_repaint(&self) -> bool {
        if self.freeze {
            return false;
        }
        if self.remote.is_connecting() {
            return true;
        }
        if self.toast.is_active() {
            return true;
        }
        if self.screen == Screen::Focus || (self.screen == Screen::Hourglass && self.hg_running) {
            return true;
        }
        if self.screen == Screen::Capture && self.capture_phase != CapturePhase::Framing {
            return true;
        }
        if self.reduce_motion {
            return false;
        }
        self.screen_anim.is_animating()
            || self.drawer.is_animating()
            || self.ring_anim.is_animating()
            || self.answer_anim.is_animating()
            || self.point_anim.is_animating()
            || self.map_view.is_animating()
            || self.drawer_open
    }

    // ------------------------------------------------------------------
    // 服务端连接（后台线程 + 事件轮询；离线时页面保持演示数据）
    // ------------------------------------------------------------------

    /// 消费后台线程已到达的事件（不阻塞）。每帧调用。
    pub fn poll_remote(&mut self) {
        let Some(handle) = self.remote_handle.as_ref() else {
            return;
        };
        let events = handle.poll();
        for event in events {
            self.handle_remote_event(event);
        }
    }

    /// 清掉真实数据并回到演示星图（不改 `remote.status`）。
    fn clear_remote_data(&mut self) {
        self.remote.data = None;
        self.remote_nodes.clear();
        self.star_map = demo::star_map();
        self.selected_star = 0;
        self.map_view.select(Some(0));
        self.map_view.reset();
        self.drawer_open = false;
        self.drawer.set_target(0.0);
    }

    /// 断开 / 连接失败：清真实数据并把状态置回 Offline。
    fn reset_remote_to_demo(&mut self) {
        self.clear_remote_data();
        self.remote.status = RemoteStatus::Offline;
    }

    /// 处理一条后台事件（`poll_remote` 与单元测试共用）。
    ///
    /// 旧连接的在途事件不会到达这里：`connect_remote` / `disconnect_remote` 每次都换掉
    /// `remote_handle`（旧通道连同未消费事件一起丢弃），所以无需事件级世代号。
    /// `Connected` 只在连接中接受、`Data`/`Notes`/`Echo` 只在已连接时接受；
    /// 仅看状态、不看「已拿到数据」的窗口由 [`RemoteState::is_ready`] 兜住。
    pub(crate) fn handle_remote_event(&mut self, event: RemoteEvent) {
        match event {
            RemoteEvent::Connected { user } => {
                if !self.remote.is_connecting() {
                    return;
                }
                self.remote.status = RemoteStatus::Connected {
                    username: user.username.clone(),
                    role: user.role.clone(),
                };
                self.remote.password.clear();
                self.toast.show(format!("已连接服务端 · {}", user.username));
            }
            RemoteEvent::Data(data) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.apply_remote_data(data);
            }
            RemoteEvent::Notes(items) => {
                if !self.remote.is_connected() {
                    return;
                }
                let count = items.len();
                if let Some(d) = self.remote.data.as_mut() {
                    d.notes = items;
                }
                self.toast.show(format!("笔记已刷新 · {count} 条"));
            }
            RemoteEvent::Echo { summary, items } => {
                if !self.remote.is_connected() {
                    return;
                }
                if let Some(d) = self.remote.data.as_mut() {
                    if summary.is_some() {
                        d.echo_summary = summary;
                    }
                    d.echo_items = items;
                }
                self.toast.show("回响已刷新");
            }
            RemoteEvent::Info(msg) => self.toast.show(msg),
            RemoteEvent::Error(msg) => {
                if self.remote.is_connecting() {
                    // 连接失败：旧数据已不可用，立刻回到演示数据并显示失败原因。
                    self.clear_remote_data();
                    self.remote.status = RemoteStatus::Error(msg.clone());
                }
                self.toast.show(format!("服务端：{msg}"));
            }
            RemoteEvent::Disconnected => {
                self.reset_remote_to_demo();
                self.toast.show("已断开 · 回到演示数据");
            }
        }
    }

    /// 用真实数据替换星图与节点明细（空节点时保留演示星图）。
    fn apply_remote_data(&mut self, data: RemoteData) {
        let (map, nodes) = remote::build_star_map(&data.nodes, &data.edges);
        if !nodes.is_empty() {
            self.star_map = map;
            self.remote_nodes = nodes;
            self.selected_star = self.selected_star.min(self.remote_nodes.len() - 1);
            self.map_view.select(Some(self.selected_star));
            self.map_view.reset();
        }
        let n = self.remote_nodes.len();
        self.remote.data = Some(data);
        self.toast
            .show(format!("已加载服务端数据 · {n} 个知识节点"));
    }

    /// 以当前表单值发起连接（后台线程执行）。
    pub fn connect_remote(&mut self) {
        // 丢弃旧连接：先尽力让旧 worker 退出登录，再换新通道（旧通道的在途事件随之丢弃）。
        if let Some(old) = self.remote_handle.take() {
            let _ = old.send(remote::RemoteCommand::Disconnect);
        }
        // 连接期间显示演示数据，直到 Connected + Data 都到达（is_ready）。
        self.clear_remote_data();
        let Some(handle) = remote::RemoteHandle::spawn() else {
            self.remote.status = RemoteStatus::Error("无法启动后台连接线程".to_owned());
            self.toast.show("服务端：无法启动后台连接线程");
            return;
        };
        let cmd = remote::RemoteCommand::Connect {
            base_url: self.remote.base_url.trim().to_owned(),
            username: self.remote.username.trim().to_owned(),
            password: self.remote.password.clone(),
            register: self.remote.register,
        };
        if handle.send(cmd) {
            self.remote_handle = Some(handle);
            self.remote.status = RemoteStatus::Connecting;
        } else {
            self.remote.status = RemoteStatus::Error("后台连接线程不可用".to_owned());
            self.toast.show("服务端：后台连接线程不可用");
        }
    }

    /// 断开连接并立即回到演示数据（不等后台线程回 `Disconnected`）。
    pub fn disconnect_remote(&mut self) {
        if let Some(handle) = self.remote_handle.take() {
            let _ = handle.send(remote::RemoteCommand::Disconnect);
        }
        self.reset_remote_to_demo();
        self.remote.password.clear();
    }

    /// 重新拉取全部数据。
    pub fn refresh_remote(&mut self) {
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::Refresh));
        if sent {
            self.toast.show("正在刷新服务端数据…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 当前选中的真实节点 ID（离线/无真实数据时为 None）。
    pub fn current_remote_node_id(&self) -> Option<String> {
        if !self.remote.is_ready() {
            return None;
        }
        self.remote_nodes
            .get(self.selected_star)
            .or_else(|| self.remote_nodes.first())
            .map(|n| n.id.clone())
    }

    /// 写入一条个人笔记（真实模式）。返回是否已投递到后台线程（false 时调用方保留输入）。
    pub fn create_remote_note(&mut self, content: String) -> bool {
        let content = content.trim().to_owned();
        if content.is_empty() {
            self.toast.show("先写点内容再写入笔记");
            return false;
        }
        let node_id = self.current_remote_node_id();
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::CreateNote { node_id, content }));
        if sent {
            self.toast.show("正在写入个人笔记…");
            true
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
            false
        }
    }

    /// 把一道题存入回响（真实模式；演示模式由界面直接改 `echo_saved`）。
    pub fn add_remote_echo(&mut self, question_id: String, reason: Option<String>) {
        let reason = reason.map(|r| r.chars().take(2000).collect::<String>());
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::AddEcho {
                question_id,
                reason,
            })
        });
        if sent {
            self.toast.show("正在存入回响…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn score_math_matches_effect_diagram() {
        let st = AppState::new();
        // 命中 2+1+1=4；漏点 0；存疑 2 分待定
        assert_eq!(st.earned_score(), 4);
        assert_eq!(st.pending_score(), 2);
        assert_eq!(st.full_score(), 8);
        assert_eq!(st.hit_count(), 3);
        assert_eq!(st.miss_count(), 1);
        assert_eq!(st.pending_count(), 1);
        assert!(!st.all_resolved());
    }

    #[test]
    fn awarding_pending_point_updates_totals() {
        let mut st = AppState::new();
        st.point_index = 3;
        st.award_point(2);
        assert!(st.all_resolved());
        assert_eq!(st.earned_score(), 6);
        assert_eq!(st.pending_score(), 0);
        assert_eq!(st.hit_count(), 4);
        // 超额被夹到满分
        st.award_point(99);
        assert_eq!(st.point_scores[3], Some(2));
    }

    #[test]
    fn navigation_and_drawer() {
        let mut st = AppState::new();
        assert_eq!(st.screen, Screen::Home);
        st.open_star(0);
        assert!(st.drawer_open);
        assert!(st.drawer.is_animating());
        st.goto(Screen::Notes);
        assert!(!st.drawer_open);
        st.goto(Screen::Paimon);
        assert_eq!(st.screen, Screen::Paimon);
        st.back();
        assert_eq!(st.screen, Screen::Notes);
        st.back();
        assert_eq!(st.screen, Screen::Home);
    }

    #[test]
    fn capture_flow_reaches_overview() {
        let mut st = AppState::new();
        st.goto(Screen::Capture);
        assert_eq!(st.capture_phase, CapturePhase::Framing);
        st.start_capture();
        for _ in 0..400 {
            st.tick(0.016);
        }
        assert_eq!(st.screen, Screen::Overview);
        assert!(st.has_rubric);
    }

    #[test]
    fn capture_failure_state_is_reachable() {
        let mut st = AppState::new();
        st.capture_fail_next = true;
        st.goto(Screen::Capture);
        st.start_capture();
        for _ in 0..400 {
            st.tick(0.016);
        }
        assert_eq!(st.capture_phase, CapturePhase::Failed);
        assert_eq!(st.screen, Screen::Capture);
    }

    #[test]
    fn hourglass_counts_down_and_finishes() {
        let mut st = AppState::new();
        st.goto(Screen::Hourglass);
        st.hg_left = 0.05;
        st.tick(0.05);
        st.tick(0.05);
        assert!(st.hg_finished);
        assert!(!st.hg_running);
        assert_eq!(st.hg_left, 0.0);
    }

    #[test]
    fn reduce_motion_snaps_animations() {
        let mut st = AppState::new();
        st.reduce_motion = true;
        st.goto(Screen::Notes);
        assert_eq!(st.screen_anim.value(), 1.0);
        assert!(!st.screen_anim.is_animating());
    }

    // ---- 服务端连接状态机（S3-V 复核 M1/M2/M3 的回归测试）----

    fn sample_user() -> q1_core::User {
        q1_core::User {
            id: "usr_1".to_owned(),
            username: "wire_admin".to_owned(),
            role: "admin".to_owned(),
            display_name: None,
            created_at: "2027-01-01T00:00:00Z".to_owned(),
        }
    }

    fn sample_data() -> RemoteData {
        RemoteData {
            nodes: vec![serde_json::json!({
                "id": "kn_a",
                "name": "动量守恒定律",
                "node_type": "knowledge_point",
                "status": "approved",
                "version": 1,
                "teaching_path": "normal",
                "description": {"concept": "c", "formula": "f", "applicable_conditions": "a",
                                "common_mistakes": [], "note": null}
            })],
            edges: vec![],
            notes: vec![],
            echo_summary: Some(serde_json::json!({"to_redo": 2, "total": 3})),
            echo_items: vec![],
            new_question_types: vec![],
            sheets: vec![],
        }
    }

    fn connected_state(data: Option<RemoteData>) -> AppState {
        let mut st = AppState::new();
        st.remote.status = RemoteStatus::Connected {
            username: "wire_admin".to_owned(),
            role: "admin".to_owned(),
        };
        if let Some(d) = data {
            st.remote.data = Some(d);
            st.remote_nodes = vec![remote::parse_node(&sample_data().nodes[0]).expect("node")];
            st.star_map = remote::build_star_map(&sample_data().nodes, &[]).0;
            st.selected_star = 0;
        }
        st
    }

    #[test]
    fn disconnect_immediately_restores_demo_state() {
        let mut st = connected_state(Some(sample_data()));
        let demo_nodes = demo::star_map().nodes.len();
        assert!(st.remote.is_ready());
        assert_eq!(st.star_map.nodes.len(), 1);
        st.remote.password = "secret-in-memory".to_owned();
        st.drawer_open = true;

        st.disconnect_remote();

        assert_eq!(st.remote.status, RemoteStatus::Offline);
        assert!(st.remote.data.is_none());
        assert!(st.remote_nodes.is_empty());
        assert_eq!(st.star_map.nodes.len(), demo_nodes);
        assert_eq!(st.selected_star, 0);
        assert!(!st.drawer_open);
        assert!(st.remote.password.is_empty());
        assert!(!st.remote.is_ready());
        assert!(st.current_remote_node_id().is_none());
    }

    #[test]
    fn stale_or_out_of_order_events_are_ignored() {
        let mut st = AppState::new();
        // 未发起连接时 Connected 不被接受（旧连接事件/伪造事件）。
        st.handle_remote_event(RemoteEvent::Connected {
            user: sample_user(),
        });
        assert_eq!(st.remote.status, RemoteStatus::Offline);
        // 未连接时 Data 不被接受。
        st.handle_remote_event(RemoteEvent::Data(sample_data()));
        assert!(st.remote.data.is_none());
        assert!(st.remote_nodes.is_empty());

        // 正常顺序：Connecting → Connected → Data。
        st.remote.status = RemoteStatus::Connecting;
        st.remote.password = "secret".to_owned();
        st.handle_remote_event(RemoteEvent::Connected {
            user: sample_user(),
        });
        assert!(st.remote.is_connected());
        assert!(!st.remote.is_ready(), "Connected 但数据未到 → 不切真实分支");
        assert!(st.remote.password.is_empty());
        st.handle_remote_event(RemoteEvent::Data(sample_data()));
        assert!(st.remote.is_ready());
        assert_eq!(st.remote_nodes.len(), 1);
        assert_eq!(st.star_map.nodes[0].label, "动量守恒定律");

        // 断开后迟到的 Notes / Echo 事件不会再造出真实数据。
        st.disconnect_remote();
        st.handle_remote_event(RemoteEvent::Notes(vec![serde_json::json!({"title": "x"})]));
        st.handle_remote_event(RemoteEvent::Echo {
            summary: Some(serde_json::json!({"to_redo": 9})),
            items: vec![serde_json::json!({"question_id": "q"})],
        });
        assert!(st.remote.data.is_none());
        assert!(st.remote_nodes.is_empty());
    }

    #[test]
    fn error_while_connecting_clears_stale_real_data() {
        // 已连接旧数据后重新连接失败：必须清掉旧真实数据，页面走演示分支。
        let mut st = connected_state(Some(sample_data()));
        let demo_nodes = demo::star_map().nodes.len();
        st.remote.status = RemoteStatus::Connecting;
        st.handle_remote_event(RemoteEvent::Error("服务端错误 HTTP 401".to_owned()));
        assert_eq!(
            st.remote.status,
            RemoteStatus::Error("服务端错误 HTTP 401".to_owned())
        );
        assert!(st.remote.data.is_none());
        assert!(st.remote_nodes.is_empty());
        assert_eq!(st.star_map.nodes.len(), demo_nodes);
        assert!(!st.remote.is_ready());
        assert!(st.toast.text().contains("401"));

        // 已连接后的单次操作失败：只 toast，不清数据、不断开。
        let mut st = connected_state(Some(sample_data()));
        st.handle_remote_event(RemoteEvent::Error("写入失败".to_owned()));
        assert!(st.remote.is_ready());
        assert_eq!(st.remote_nodes.len(), 1);
        assert!(st.toast.text().contains("写入失败"));
    }

    #[test]
    fn debug_redacts_remote_password() {
        let rs = RemoteState {
            username: "wire_admin".to_owned(),
            password: "super-secret-pw-123".to_owned(),
            ..Default::default()
        };
        let shown = format!("{rs:?}");
        assert!(!shown.contains("super-secret-pw-123"), "{shown}");
        assert!(shown.contains("<redacted>"), "{shown}");
    }
}
