//! 桌面端应用状态：路由、动画量、各页交互状态与演示动作（全部可单测）。
//!
//! 所有动效量都是 `Animated01`（时间驱动、`reduce_motion` 下直接到位）；
//! 状态迁移全部走本文件的方法，页面层只读取状态并调用动作。

use q1_ui::copy;
use q1_ui::motion::{Animated01, Toast, ease_out_cubic, lerp};
use q1_ui::starmap::{StarMap, StarMapView};

use crate::ui::demo;
use crate::ui::remote::{self, RemoteData, RemoteEvent, RemoteState, RemoteStatus};

/// 逻辑画布宽度。
pub const LOGICAL_W: f32 = 1440.0;
/// 逻辑画布高度。
pub const LOGICAL_H: f32 = 900.0;
/// 左侧导航栏宽度（208–220）。
pub const SIDEBAR_W: f32 = 216.0;
/// 顶栏高度。
pub const TOPBAR_H: f32 = 56.0;
/// 底部状态行高度。
pub const STATUS_H: f32 = 28.0;
/// 主内容区内边距（左右）。
pub const PAD: f32 = 20.0;
/// 主内容区左边界（逻辑）。
pub const INNER_X0: f32 = SIDEBAR_W + PAD;
/// 主内容区右边界（逻辑）。
pub const INNER_X1: f32 = LOGICAL_W - PAD;
/// 主内容区可用宽度（逻辑）。
pub const INNER_W: f32 = INNER_X1 - INNER_X0;

/// 导航项高度。
pub const NAV_ITEM_H: f32 = 38.0;
/// 导航分组标题高度。
pub const NAV_GROUP_H: f32 = 22.0;
/// 导航列表起始 y。
pub const NAV_TOP: f32 = 72.0;

/// 桌面端页面（15 个导航项：8 个 P0 生产页 + 设置 + 6 个 P1/P2 占位）。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum Page {
    /// D-01 控制中心总览。
    #[default]
    Control,
    /// D-02 知识星图工作台。
    StarMap,
    /// D-03 电脑端笔记页。
    Notes,
    /// D-04 问派蒙侧栏。
    Paimon,
    /// D-05 数据上传 / 导入。
    Upload,
    /// D-06 录入校对工位。
    Proofread,
    /// D-07 把关台审核。
    Review,
    /// D-08 批阅台。
    Grading,
    /// 设置（验收开关）。
    Settings,
    /// 万卷库（占位）。
    Library,
    /// 卷轴工坊（占位）。
    Workshop,
    /// 回响（占位）。
    Echo,
    /// 我的行囊（占位）。
    Bag,
    /// 出处簿（占位）。
    Sources,
    /// 任务队列（占位）。
    Jobs,
}

impl Page {
    /// 是否 P0 生产页（D-01～D-08）。
    pub fn is_p0(self) -> bool {
        matches!(
            self,
            Page::Control
                | Page::StarMap
                | Page::Notes
                | Page::Paimon
                | Page::Upload
                | Page::Proofread
                | Page::Review
                | Page::Grading
        )
    }

    /// 是否 P1/P2 占位页。
    pub fn is_placeholder(self) -> bool {
        matches!(
            self,
            Page::Library | Page::Workshop | Page::Echo | Page::Bag | Page::Sources | Page::Jobs
        )
    }

    /// 占位页标题与副标题（P0 页返回 `None`）。
    pub fn placeholder_copy(self) -> Option<(&'static str, &'static str)> {
        match self {
            Page::Library => Some(("万卷库", "题型卡 · 典型题 · 新题型")),
            Page::Workshop => Some(("卷轴工坊", "选题单 · 组卷 · 打印模板")),
            Page::Echo => Some(("回响", "个人题库 · 四阶重做 · 错因复盘")),
            Page::Bag => Some(("我的行囊", "成就 · 连续专注 · 收集星卡")),
            Page::Sources => Some(("出处簿", "出处签 · 核验记录 · 只追加")),
            Page::Jobs => Some(("任务队列", "JobWorker · 失败重试 · 取消")),
            _ => None,
        }
    }
}

/// 环境变量 / 验收路由名 → 页面。
pub fn page_route(name: &str) -> Option<Page> {
    let key = name.trim().to_ascii_lowercase();
    match key.as_str() {
        "d01" | "control" | "control-center" | "overview" => Some(Page::Control),
        "d02" | "starmap" | "star" => Some(Page::StarMap),
        "d03" | "notes" | "note" => Some(Page::Notes),
        "d04" | "paimon" => Some(Page::Paimon),
        "d05" | "upload" | "import" => Some(Page::Upload),
        "d06" | "proofread" | "proof" => Some(Page::Proofread),
        "d07" | "review" => Some(Page::Review),
        "d08" | "grading" | "grade" => Some(Page::Grading),
        "settings" | "setting" => Some(Page::Settings),
        "library" => Some(Page::Library),
        "workshop" => Some(Page::Workshop),
        "echo" => Some(Page::Echo),
        "bag" => Some(Page::Bag),
        "sources" => Some(Page::Sources),
        "jobs" => Some(Page::Jobs),
        _ => None,
    }
}

/// 导航布局：每个导航项中心的 y 坐标（逻辑像素），顺序与 `demo::NAV_GROUPS` 扁平顺序一致。
pub fn nav_centers() -> Vec<f32> {
    let mut out = Vec::new();
    let mut y = NAV_TOP;
    for (_, items) in demo::NAV_GROUPS.iter() {
        y += NAV_GROUP_H;
        for _ in items.iter() {
            out.push(y + NAV_ITEM_H * 0.5);
            y += NAV_ITEM_H;
        }
    }
    out
}

/// 导航项下标（按扁平顺序）。
pub fn nav_index(page: Page) -> Option<usize> {
    let mut idx = 0usize;
    for (_, items) in demo::NAV_GROUPS.iter() {
        for item in items.iter() {
            if item.page == page {
                return Some(idx);
            }
            idx += 1;
        }
    }
    None
}

/// 导航项总数。
pub fn nav_count() -> usize {
    demo::NAV_GROUPS.iter().map(|(_, items)| items.len()).sum()
}

/// 选中态滑动指示条的 y 坐标：`pos01` 是 `Animated01` 的 0..1 位置（index/(N-1)）。
pub fn nav_indicator_y(pos01: f32, centers: &[f32]) -> f32 {
    if centers.is_empty() {
        return NAV_TOP;
    }
    if centers.len() == 1 {
        return centers[0];
    }
    let f = pos01.clamp(0.0, 1.0) * (centers.len() - 1) as f32;
    let i0 = (f.floor() as usize).min(centers.len() - 1);
    let i1 = (i0 + 1).min(centers.len() - 1);
    let frac = f - i0 as f32;
    lerp(centers[i0], centers[i1], frac)
}

/// 卡片错峰淡入：第 `index` 张卡在 `elapsed` 秒时的透明度（0..1）。
pub fn stagger_alpha(index: usize, elapsed: f32, reduce: bool) -> f32 {
    if reduce {
        return 1.0;
    }
    let delay = index as f32 * 0.04;
    ease_out_cubic(((elapsed - delay) / 0.28).clamp(0.0, 1.0))
}

/// 卡片错峰淡入的轻微上移距离（逻辑像素，0..10）。
pub fn stagger_dy(index: usize, elapsed: f32, reduce: bool) -> f32 {
    if reduce {
        return 0.0;
    }
    (1.0 - stagger_alpha(index, elapsed, reduce)) * 10.0
}

/// 问派蒙侧栏宽度：`t=0` 收成 44px 窄条，`t=1` 展开 380px。
pub fn paimon_panel_width(t: f32) -> f32 {
    lerp(44.0, 380.0, t.clamp(0.0, 1.0))
}

/// diff 行的淡入透明度：`anim` 是整体进度 0..1，逐行错峰。
pub fn diff_line_alpha(line_index: usize, anim: f32, reduce: bool) -> f32 {
    if reduce {
        return 1.0;
    }
    let delay = line_index as f32 * 0.14;
    ease_out_cubic(((anim - delay) / 0.55).clamp(0.0, 1.0))
}

/// 弹窗遮罩透明度。
pub fn modal_scrim_alpha(anim: f32) -> f32 {
    anim.clamp(0.0, 1.0) * 0.72
}

/// 弹窗卡片入场位移（逻辑像素）。
pub fn modal_offset(anim: f32, reduce: bool) -> f32 {
    if reduce {
        return 0.0;
    }
    (1.0 - ease_out_cubic(anim)) * 14.0
}

/// 得分占比（0..1）。
pub fn score_fraction(earned: u32, full: u32) -> f32 {
    if full == 0 {
        return 0.0;
    }
    (earned as f32 / full as f32).clamp(0.0, 1.0)
}

/// 把 `base_url` 变成顶栏显示用的 `host:port`。
pub fn endpoint_label(base_url: &str) -> String {
    let s = base_url.trim();
    let s = s
        .strip_prefix("http://")
        .or_else(|| s.strip_prefix("https://"))
        .unwrap_or(s);
    s.trim_end_matches('/').to_string()
}

/// 笔记页 AI diff 状态。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum DiffState {
    /// 草稿 · 未应用。
    #[default]
    Pending,
    /// 已应用 · 可撤销。
    Applied,
}

/// 教学路径筛选。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum PathFilter {
    /// 全部。
    #[default]
    All,
    /// 已学。
    Learned,
    /// 在学。
    Learning,
    /// 跳过。
    Skipped,
    /// 待补。
    Pending,
}

impl PathFilter {
    /// 筛选胶囊顺序。
    pub const ALL: [PathFilter; 5] = [
        PathFilter::All,
        PathFilter::Learned,
        PathFilter::Learning,
        PathFilter::Skipped,
        PathFilter::Pending,
    ];

    /// 显示名。
    pub fn label(self) -> &'static str {
        match self {
            PathFilter::All => "全部",
            PathFilter::Learned => "已学",
            PathFilter::Learning => "在学",
            PathFilter::Skipped => "跳过",
            PathFilter::Pending => "待补",
        }
    }
}

/// D-02 视图。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum StarView {
    /// 星图。
    #[default]
    Map,
    /// 知识树（缩进列表）。
    Tree,
}

/// D-06 条目状态。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum ItemState {
    /// 待校对。
    Pending,
    /// 已校对（edited）。
    #[default]
    Edited,
    /// 已提交 · 锁定（submitted）。
    Locked,
    /// 已丢弃（discarded）。
    Discarded,
}

impl ItemState {
    /// 状态短标签。
    pub fn label(self) -> &'static str {
        match self {
            ItemState::Pending => "待校对",
            ItemState::Edited => "已校对",
            ItemState::Locked => "锁定",
            ItemState::Discarded => "已丢弃",
        }
    }

    /// 只读状态字段值。
    pub fn status_value(self) -> &'static str {
        match self {
            ItemState::Pending => "pending · 待校对",
            ItemState::Edited => "edited · 已校对",
            ItemState::Locked => "submitted · 已锁定",
            ItemState::Discarded => "discarded · 已丢弃",
        }
    }
}

/// D-07 演示视角。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum Perspective {
    /// 当前管理员，且不是提交人。
    #[default]
    Admin,
    /// 非 admin（member）。
    NonAdmin,
    /// 自审（提交人就是自己）。
    SelfReview,
    /// 非法流转（已通过 → 驳回）。
    Illegal,
}

impl Perspective {
    /// 全部视角（切换胶囊顺序）。
    pub const ALL: [Perspective; 4] = [
        Perspective::Admin,
        Perspective::NonAdmin,
        Perspective::SelfReview,
        Perspective::Illegal,
    ];

    /// 胶囊显示名。
    pub fn label(self) -> &'static str {
        match self {
            Perspective::Admin => "admin · 阿星",
            Perspective::NonAdmin => "非 admin",
            Perspective::SelfReview => "自审",
            Perspective::Illegal => "非法流转",
        }
    }
}

/// D-07 决定。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Decision {
    /// 通过。
    Approve,
    /// 修改后通过。
    ApproveWithChanges,
    /// 驳回。
    Reject,
}

impl Decision {
    /// 按钮文字。
    pub fn label(self) -> &'static str {
        match self {
            Decision::Approve => "通过",
            Decision::ApproveWithChanges => "修改后通过",
            Decision::Reject => "驳回",
        }
    }

    /// 弹窗确认文字。
    pub fn confirm_label(self) -> &'static str {
        match self {
            Decision::Approve => "确认通过",
            Decision::ApproveWithChanges => "确认修改后通过",
            Decision::Reject => "确认驳回",
        }
    }

    /// 审计动作名。
    pub fn audit_action(self) -> &'static str {
        match self {
            Decision::Approve => "approve",
            Decision::ApproveWithChanges => "approve_with_changes",
            Decision::Reject => "reject",
        }
    }

    /// 决定后的状态名。
    pub fn resulting_status(self) -> &'static str {
        match self {
            Decision::Approve => "approved",
            Decision::ApproveWithChanges => "approved_with_changes",
            Decision::Reject => "rejected",
        }
    }

    /// 弹窗说明。
    pub fn modal_body(self) -> &'static str {
        match self {
            Decision::Approve => {
                "通过后状态变为 approved；每步写审计，审核人不能是提交人。下架仅对已通过内容开放。"
            }
            Decision::ApproveWithChanges => {
                "修改后通过：状态变为 approved_with_changes；修改内容另存版本并写审计。"
            }
            Decision::Reject => "驳回：状态变为 rejected；不改原内容，写审计并通知提交人。",
        }
    }
}

/// D-07 当前审核对象状态。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum ReviewStatus {
    /// 待审。
    #[default]
    Pending,
    /// 通过。
    Approved,
    /// 修改后通过。
    ApprovedWithChanges,
    /// 驳回。
    Rejected,
}

impl ReviewStatus {
    /// 显示名。
    pub fn label(self) -> &'static str {
        match self {
            ReviewStatus::Pending => "待审",
            ReviewStatus::Approved => "通过",
            ReviewStatus::ApprovedWithChanges => "修改后通过",
            ReviewStatus::Rejected => "驳回",
        }
    }
}

/// 待确认的决定弹窗。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Modal {
    /// 待确认的决定。
    pub decision: Decision,
}

/// 决定后追加的一条审计记录。
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AuditExtra {
    /// 动作 · 结果。
    pub action: String,
    /// 审核人 / 时间 / 版本流转。
    pub meta: String,
}

/// D-08 采分点（名称与满分）。
pub struct GradingPoint {
    /// 采分点名称。
    pub name: &'static str,
    /// 满分。
    pub max: u8,
}

/// 桌面端应用状态。
pub struct DesktopState {
    /// 当前页。
    pub page: Page,
    /// 运行时钟（秒）。
    pub time: f32,
    /// 当前页进入后经过的时间（卡片错峰淡入用）。
    pub screen_elapsed: f32,
    /// 减少动效开关（关闭全部装饰动画；交互反馈仍即时）。
    pub reduce_motion: bool,
    /// 服务端连接状态（演示可切换；设置页可真实探测）。
    pub server_connected: bool,
    /// AI 是否已配置（未连接时 D-04 降级）。
    pub ai_connected: bool,
    /// 服务端 base URL（设置页探测用）。
    pub base_url: String,
    /// 顶栏显示的 host:port。
    pub server_url: String,
    /// 轻提示。
    pub toast: Toast,
    /// 页面切换入场动画 0→1。
    pub screen_anim: Animated01,
    /// 导航选中指示条位置 0..1。
    pub nav_pos: Animated01,
    /// 顶栏搜索框。
    pub search_input: String,
    // ---- D-01 ----
    /// 待办为空（D-01 空态）。
    pub todos_empty: bool,
    // ---- D-02 ----
    /// 星图数据。
    pub star_map: StarMap,
    /// 星图视图（缩放 / 平移 / 选中）。
    pub map_view: StarMapView,
    /// 当前选中星点。
    pub selected_star: usize,
    /// 节点列表搜索词。
    pub star_query: String,
    /// 星图 / 知识树。
    pub star_view: StarView,
    /// 批量框选已选节点（shift 点击或框选）。
    pub batch: Vec<usize>,
    /// 掌握度进度条动画 0→0.42。
    pub star_progress: Animated01,
    /// 顺着连线走一遍的游标。
    pub walk_cursor: usize,
    /// 星图框选矩形（窗口坐标起止点；拖拽中）。
    pub drag_box: Option<(egui::Pos2, egui::Pos2)>,
    // ---- D-03 / D-04 ----
    /// 个人笔记输入条。
    pub note_input: String,
    /// 笔记 1 正文（应用 diff 后变化）。
    pub note1_body: String,
    /// AI diff 状态。
    pub diff_state: DiffState,
    /// diff 高亮淡入 0→1。
    pub diff_anim: Animated01,
    /// 教学路径筛选。
    pub note_filter: PathFilter,
    /// 问派蒙侧栏是否收起。
    pub paimon_collapsed: bool,
    /// 问派蒙侧栏宽度动画：0=44px 窄条，1=380px 展开。
    pub paimon_panel: Animated01,
    /// 回答打字机进度 0→1。
    pub answer_anim: Animated01,
    /// 问派蒙输入条。
    pub paimon_input: String,
    /// 被问页面里的个人输入。
    pub asked_note_input: String,
    // ---- D-05 ----
    /// 第 3 页上传进度动画（目标 0.62）。
    pub upload_progress: Animated01,
    /// 拖拽悬停态（真实拖拽悬停或验收开关）。
    pub drag_hover: bool,
    /// 导入失败回滚态。
    pub import_rollback: bool,
    /// 已 --rehash。
    pub rehash_done: bool,
    /// 已正式导入。
    pub import_done: bool,
    /// 第 3 页 failed 已重试。
    pub batch_retried: bool,
    /// 重试进度动画 0→1。
    pub retry_anim: Animated01,
    // ---- D-06 ----
    /// 当前条目下标（0..3）。
    pub current_item: usize,
    /// 三个条目的状态。
    pub item_states: [ItemState; 3],
    /// 题干。
    pub stem_input: String,
    /// 公式。
    pub formula_input: String,
    /// 图。
    pub figure_input: String,
    /// 选项。
    pub options_input: String,
    /// 答案。
    pub answer_input: String,
    /// 解析。
    pub analysis_input: String,
    /// 评分细则（空 = 未填，提交会被拦）。
    pub rubric_input: String,
    // ---- D-07 ----
    /// 对象类型筛选（None = 全部）。
    pub review_type_filter: Option<usize>,
    /// 状态筛选下标（0 = 待审）。
    pub review_status_filter: usize,
    /// 当前选中的待审行。
    pub review_selected: usize,
    /// 演示视角。
    pub perspective: Perspective,
    /// 审核意见。
    pub review_comment: String,
    /// 当前对象审核状态。
    pub review_status: ReviewStatus,
    /// 决定后追加的审计记录。
    pub audit_extra: Vec<AuditExtra>,
    /// 待确认弹窗。
    pub modal: Option<Modal>,
    /// 弹窗遮罩淡入 0→1。
    pub modal_anim: Animated01,
    // ---- D-08 ----
    /// 5 个采分点得分（None = 存疑待定）。
    pub point_scores: [Option<u8>; 5],
    /// 是否有评分细则（无则整栏降级）。
    pub has_rubric: bool,
    /// 得分动画 0→1（数字滚动 + 进度条）。
    pub score_anim: Animated01,
    /// 隐藏总分。
    pub hide_total: bool,
    /// 错因归类选中下标。
    pub error_tag: Option<usize>,
    /// 新建评分细则内联表单是否展开。
    pub new_rubric_form: bool,
    /// 新建评分细则名称。
    pub new_rubric_name: String,
    /// 识别文本 4 行（可校对）。
    pub ocr_lines: [String; 4],
    /// 已回写回响。
    pub echo_written: bool,
    /// 存疑行已人工定分。
    pub point_decided: bool,
    // ---- 真实服务端连接（离线时页面保持演示数据）----
    /// 服务端连接状态、表单与最近一次拉取的数据。
    pub remote: RemoteState,
    /// 后台连接线程（首次连接时启动，进程内复用；丢弃后线程自然退出）。
    pub remote_handle: Option<remote::RemoteHandle>,
    /// 真实知识节点明细（离线为空；索引与 `star_map` / `selected_star` 一致）。
    pub remote_nodes: Vec<remote::RemoteNode>,
    /// 验收截图辅助：冻结时间推进（仍轮询后台连接事件；不用于生产交互）。
    pub freeze: bool,
}

impl Default for DesktopState {
    fn default() -> Self {
        Self::new()
    }
}

impl DesktopState {
    /// 初始状态：D-01 控制中心总览，演示代表态（已连接服务端 · 有待办）。
    pub fn new() -> Self {
        let mut map_view = StarMapView::default();
        map_view.select(Some(0));
        let ocr = demo::OCR_LINES.map(str::to_owned);
        Self {
            page: Page::Control,
            time: 0.0,
            screen_elapsed: 1.0,
            reduce_motion: false,
            server_connected: true,
            ai_connected: true,
            base_url: "http://127.0.0.1:8000".to_string(),
            server_url: "127.0.0.1:8000".to_string(),
            toast: Toast::default(),
            screen_anim: Animated01::new(1.0).with_speed(10.0),
            nav_pos: Animated01::new(0.0),
            search_input: String::new(),
            todos_empty: false,
            star_map: demo::star_map(),
            map_view,
            selected_star: 0,
            star_query: String::new(),
            star_view: StarView::Map,
            batch: Vec::new(),
            star_progress: Animated01::new(0.42).with_speed(5.0),
            walk_cursor: 0,
            drag_box: None,
            note_input: String::new(),
            note1_body: demo::NOTE1_ORIGINAL.to_string(),
            diff_state: DiffState::Pending,
            diff_anim: Animated01::new(1.0).with_speed(2.6),
            note_filter: PathFilter::All,
            paimon_collapsed: false,
            paimon_panel: Animated01::new(1.0).with_speed(9.0),
            answer_anim: Animated01::new(1.0).with_speed(1.6),
            paimon_input: String::new(),
            asked_note_input: String::new(),
            upload_progress: Animated01::new(0.62).with_speed(1.6),
            drag_hover: false,
            import_rollback: false,
            rehash_done: false,
            import_done: false,
            batch_retried: false,
            retry_anim: Animated01::new(0.0).with_speed(3.0),
            current_item: 1,
            item_states: [ItemState::Locked, ItemState::Edited, ItemState::Pending],
            stem_input: demo::PROOF_STEM.to_string(),
            formula_input: demo::PROOF_FORMULA.to_string(),
            figure_input: demo::PROOF_FIGURE.to_string(),
            options_input: demo::PROOF_OPTIONS.to_string(),
            answer_input: demo::PROOF_ANSWER.to_string(),
            analysis_input: demo::PROOF_ANALYSIS.to_string(),
            rubric_input: String::new(),
            review_type_filter: None,
            review_status_filter: 0,
            review_selected: 0,
            perspective: Perspective::Admin,
            review_comment: demo::REVIEW_COMMENT.to_string(),
            review_status: ReviewStatus::Pending,
            audit_extra: Vec::new(),
            modal: None,
            modal_anim: Animated01::new(0.0).with_speed(10.0),
            point_scores: [Some(2), Some(1), None, Some(0), Some(1)],
            has_rubric: true,
            score_anim: Animated01::new(1.0).with_speed(4.0),
            hide_total: false,
            error_tag: Some(0),
            new_rubric_form: false,
            new_rubric_name: String::new(),
            ocr_lines: ocr,
            echo_written: false,
            point_decided: false,
            remote: RemoteState::default(),
            remote_handle: None,
            remote_nodes: Vec::new(),
            freeze: false,
        }
    }

    /// 切换页面并重播入场动画（同页不重复触发）。
    pub fn goto(&mut self, page: Page) {
        if self.page == page {
            return;
        }
        self.page = page;
        self.screen_elapsed = 0.0;
        self.screen_anim.snap(0.0);
        self.screen_anim.set_target(1.0);
        if let Some(idx) = nav_index(page) {
            let n = nav_count();
            let target = if n > 1 {
                idx as f32 / (n - 1) as f32
            } else {
                0.0
            };
            self.nav_pos.set_target(target);
        }
        match page {
            Page::Notes => {
                self.diff_anim.snap(0.0);
                self.diff_anim.set_target(1.0);
            }
            Page::Paimon => {
                self.answer_anim.snap(0.0);
                self.answer_anim.set_target(1.0);
            }
            Page::Upload => {
                self.upload_progress.snap(0.0);
                self.upload_progress.set_target(0.62);
            }
            Page::StarMap => {
                let mastery = demo::star_mastery(self.selected_star);
                self.star_progress.snap(0.0);
                self.star_progress.set_target(mastery);
            }
            Page::Grading => {
                self.score_anim.snap(0.0);
                self.score_anim.set_target(1.0);
            }
            _ => {}
        }
        if self.reduce_motion {
            self.snap_all();
        }
    }

    /// 所有动画量立即取目标值（`reduce_motion` / 验收截图）。
    pub fn snap_all(&mut self) {
        for a in [
            &mut self.screen_anim,
            &mut self.nav_pos,
            &mut self.star_progress,
            &mut self.diff_anim,
            &mut self.paimon_panel,
            &mut self.answer_anim,
            &mut self.upload_progress,
            &mut self.retry_anim,
            &mut self.modal_anim,
            &mut self.score_anim,
        ] {
            a.update_or_snap(0.0, true);
        }
        self.map_view.update(0.0, true);
    }

    /// 每帧推进（dt 秒）。
    pub fn tick(&mut self, dt: f32) {
        // 先消费后台连接线程的事件；freeze 只停时间推进，不断事件轮询。
        self.poll_remote();
        if self.freeze {
            return;
        }
        let dt = dt.clamp(0.0, 0.1);
        self.time += dt;
        self.screen_elapsed += dt;
        let r = self.reduce_motion;
        self.screen_anim.update_or_snap(dt, r);
        self.nav_pos.update_or_snap(dt, r);
        self.star_progress.update_or_snap(dt, r);
        self.diff_anim.update_or_snap(dt, r);
        self.paimon_panel.update_or_snap(dt, r);
        self.answer_anim.update_or_snap(dt, r);
        self.upload_progress.update_or_snap(dt, r);
        self.retry_anim.update_or_snap(dt, r);
        self.modal_anim.update_or_snap(dt, r);
        self.score_anim.update_or_snap(dt, r);
        self.map_view.update(dt, r);
        self.toast.update(dt);
    }

    /// 是否仍需持续重绘（动画进行中 / Toast / 星空与星点呼吸）。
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
        if !self.reduce_motion {
            // 星点 7s 呼吸 / 星空闪烁 / 流程条当前站呼吸常驻。
            return true;
        }
        self.screen_anim.is_animating()
            || self.nav_pos.is_animating()
            || self.star_progress.is_animating()
            || self.diff_anim.is_animating()
            || self.paimon_panel.is_animating()
            || self.answer_anim.is_animating()
            || self.upload_progress.is_animating()
            || self.retry_anim.is_animating()
            || self.modal_anim.is_animating()
            || self.score_anim.is_animating()
            || self.map_view.is_animating()
    }

    /// 切换动效开关。
    pub fn toggle_reduce_motion(&mut self) {
        self.reduce_motion = !self.reduce_motion;
        if self.reduce_motion {
            self.snap_all();
            self.toast.show("已开启减少动效 · 装饰动画关闭");
        } else {
            self.toast.show("已开启动效");
        }
    }

    /// 顶栏搜索（演示）。
    pub fn submit_search(&mut self) {
        let q = self.search_input.trim().to_string();
        if q.is_empty() {
            self.toast.show("搜索（演示）· 输入关键词后回车");
        } else {
            self.toast.show(format!("搜索「{q}」（演示）"));
        }
    }

    // ---------------- D-02 ----------------

    /// 选中星点（同步星图视图与掌握度进度条）。
    pub fn select_star(&mut self, idx: usize) {
        if idx >= self.star_map.nodes.len() {
            return;
        }
        self.selected_star = idx;
        self.map_view.select(Some(idx));
        self.walk_cursor = 0;
        self.star_progress.snap(0.0);
        self.star_progress.set_target(demo::star_mastery(idx));
        if self.reduce_motion {
            self.snap_all();
        }
    }

    /// shift 点击 / 框选：切换批量选择集合。
    pub fn toggle_batch(&mut self, idx: usize) {
        if idx >= self.star_map.nodes.len() {
            return;
        }
        if let Some(pos) = self.batch.iter().position(|x| *x == idx) {
            self.batch.remove(pos);
        } else {
            self.batch.push(idx);
        }
    }

    /// 框选：把矩形内（中心点落入）的节点加入批量选择；返回选中数量。
    pub fn batch_select_in_rect(&mut self, positions: &[egui::Pos2], rect: egui::Rect) -> usize {
        self.batch.clear();
        for (i, pos) in positions.iter().enumerate() {
            if rect.contains(*pos) {
                self.batch.push(i);
            }
        }
        self.batch.len()
    }

    /// 清空批量选择。
    pub fn clear_batch(&mut self) {
        self.batch.clear();
    }

    /// 是否处于批量框选态。
    pub fn batch_mode(&self) -> bool {
        !self.batch.is_empty()
    }

    /// 按名称搜索定位星点；返回是否命中。
    pub fn locate_star(&mut self, query: &str) -> bool {
        let q = query.trim();
        if q.is_empty() {
            return false;
        }
        let found = self.star_map.nodes.iter().position(|n| n.label.contains(q));
        match found {
            Some(idx) => {
                self.select_star(idx);
                self.map_view.reset();
                self.map_view.select(Some(idx));
                self.toast
                    .show(format!("已定位到「{}」", self.star_map.nodes[idx].label));
                true
            }
            None => {
                self.toast.show(format!("没有匹配「{q}」的星点"));
                false
            }
        }
    }

    /// 滚轮缩放（倍率增量，自动夹在 0.8..1.8）。
    pub fn zoom_by(&mut self, factor: f32) {
        let z = (self.map_view.zoom_target * factor).clamp(0.8, 1.8);
        self.map_view.set_zoom_target(z);
    }

    /// 拖拽平移（逻辑像素增量），限制在 ±360 内。
    pub fn pan_by(&mut self, dx: f32, dy: f32) {
        self.map_view.pan.x = (self.map_view.pan.x + dx).clamp(-360.0, 360.0);
        self.map_view.pan.y = (self.map_view.pan.y + dy).clamp(-360.0, 360.0);
    }

    /// 顺着连线走一遍：选中当前节点的下一个邻居。
    pub fn walk_next(&mut self) {
        let sel = self.selected_star;
        let mut neighbors: Vec<usize> = Vec::new();
        for e in &self.star_map.edges {
            if e.a == sel && !neighbors.contains(&e.b) {
                neighbors.push(e.b);
            } else if e.b == sel && !neighbors.contains(&e.a) {
                neighbors.push(e.a);
            }
        }
        if neighbors.is_empty() {
            self.toast.show("这个星点暂时没有连线");
            return;
        }
        let idx = neighbors[self.walk_cursor % neighbors.len()];
        self.walk_cursor += 1;
        self.selected_star = idx;
        self.map_view.select(Some(idx));
        self.star_progress.snap(0.0);
        self.star_progress.set_target(demo::star_mastery(idx));
        self.toast.show(format!(
            "顺着连线走一遍：{}（演示）",
            self.star_map.nodes[idx].label
        ));
    }

    // ---------------- D-03 / D-04 ----------------

    /// 确认应用 AI diff：笔记 1 正文替换为应用后的文本。
    pub fn apply_diff(&mut self) {
        self.diff_state = DiffState::Applied;
        self.note1_body = demo::NOTE1_APPLIED.to_string();
        self.toast.show("已应用到个人笔记 · 可撤销");
    }

    /// 撤销 AI diff：恢复原文。
    pub fn undo_diff(&mut self) {
        self.diff_state = DiffState::Pending;
        self.note1_body = demo::NOTE1_ORIGINAL.to_string();
        self.diff_anim.snap(0.0);
        self.diff_anim.set_target(1.0);
        if self.reduce_motion {
            self.diff_anim.update_or_snap(0.0, true);
        }
        self.toast.show("已撤销 · 恢复原文");
    }

    /// 只留草稿（不应用）。
    pub fn keep_draft(&mut self) {
        self.toast.show("已保留草稿 · 未应用（演示）");
    }

    /// 提交把关台（总库改动唯一出口）；未连接服务端时拒绝。
    pub fn submit_to_review(&mut self) {
        if !self.server_connected {
            self.toast.show("未连接服务端，暂不能提交总库改动；只读");
        } else {
            self.toast.show("已提交把关台 · 待另一位管理员决定（演示）");
        }
    }

    /// 收起 / 展开问派蒙侧栏（44px ↔ 380px）。
    pub fn toggle_paimon(&mut self) {
        self.paimon_collapsed = !self.paimon_collapsed;
        self.paimon_panel
            .set_target(if self.paimon_collapsed { 0.0 } else { 1.0 });
        if self.reduce_motion {
            self.paimon_panel.update_or_snap(0.0, true);
        }
        if self.paimon_collapsed {
            self.toast.show("已收成 44px 窄条 · 点 › 展开");
        } else {
            self.toast.show("已展开问派蒙侧栏");
        }
    }

    /// 发送问派蒙（演示）：未连接 AI 时固定降级文案。
    pub fn send_paimon(&mut self) {
        if !self.ai_connected {
            self.toast.show(copy::AI_DISCONNECTED);
        } else if self.paimon_input.trim().is_empty() {
            self.toast.show("先输入问题或选中一段文字");
        } else {
            self.paimon_input.clear();
            self.answer_anim.snap(0.0);
            self.answer_anim.set_target(1.0);
            if self.reduce_motion {
                self.answer_anim.update_or_snap(0.0, true);
            }
            self.toast.show("已发送（演示）· 仅发送所选上下文");
        }
    }

    /// 建议动作（演示）：写入个人笔记草稿前需确认。
    pub fn paimon_action(&mut self, label: &str) {
        if !self.ai_connected {
            self.toast.show(copy::AI_DISCONNECTED);
        } else {
            self.toast.show(format!(
                "已生成「{label}」草稿 · 写入个人笔记前需确认（演示）"
            ));
        }
    }

    /// 写入个人笔记（AI 只改个人数据）。
    pub fn write_personal_note(&mut self) {
        self.toast.show("已写入个人笔记（演示）· 可撤销");
    }

    // ---------------- D-05 ----------------

    /// 正式导入（演示）。导入失败回滚态下不产生数据。
    pub fn import_formal(&mut self) {
        if self.import_rollback {
            self.toast
                .show("导入失败 · 事务已回滚，请修复后重试（演示）");
        } else {
            self.import_done = true;
            self.toast.show("已正式导入：新增 2 题 · 更新 1 题（演示）");
        }
    }

    /// 重跑 dry-run（演示）。
    pub fn rerun_dry_run(&mut self) {
        self.toast
            .show("已重跑 dry-run：将新增 2 题 · 更新 1 题 · 冲突 0（演示）");
    }

    /// --rehash 重算旧口径内容哈希（演示）。
    pub fn rehash(&mut self) {
        self.rehash_done = true;
        self.toast.show("已 --rehash 重算内容哈希（演示）");
    }

    /// 重试 failed 页（演示）。
    pub fn retry_page(&mut self) {
        if self.batch_retried {
            self.toast.show("第 3 页已识别 · 无需重试");
            return;
        }
        self.batch_retried = true;
        self.retry_anim.snap(0.0);
        self.retry_anim.set_target(1.0);
        if self.reduce_motion {
            self.retry_anim.update_or_snap(0.0, true);
        }
        self.toast.show("已重试第 3 页 · 识别成功（演示）");
    }

    /// 选文件（演示）：白名单外的类型在选文件时就被拦下。
    pub fn pick_files(&mut self) {
        self.toast
            .show("已选择 3 个文件：2 个受理、1 个被白名单拦下（演示）");
    }

    // ---------------- D-06 ----------------

    /// 当前条目状态。
    pub fn item_state(&self) -> ItemState {
        self.item_states[self.current_item.min(2)]
    }

    /// 当前条目是否可编辑（待校对 / 已校对）。
    pub fn proof_can_edit(&self) -> bool {
        matches!(self.item_state(), ItemState::Pending | ItemState::Edited)
    }

    /// 当前条目是否可提交审核。
    pub fn proof_can_submit(&self) -> bool {
        self.server_connected && matches!(self.item_state(), ItemState::Pending | ItemState::Edited)
    }

    /// 选择条目（不改其状态）。
    pub fn select_item(&mut self, idx: usize) {
        if idx < 3 {
            self.current_item = idx;
        }
    }

    /// 保存校对：待校对 → 已校对。
    pub fn save_proof(&mut self) {
        match self.item_state() {
            ItemState::Locked => self.toast.show("条目已锁定（409 INGEST_ITEM_LOCKED）"),
            ItemState::Discarded => self.toast.show("条目已丢弃（409 INGEST_ITEM_DISCARDED）"),
            ItemState::Pending | ItemState::Edited => {
                self.item_states[self.current_item] = ItemState::Edited;
                self.toast.show("已保存校对 · version 2（演示）");
            }
        }
    }

    /// 丢弃条目。
    pub fn discard_item(&mut self) {
        match self.item_state() {
            ItemState::Locked => self.toast.show("条目已锁定（409 INGEST_ITEM_LOCKED）"),
            ItemState::Discarded => self.toast.show("条目已丢弃（409 INGEST_ITEM_DISCARDED）"),
            ItemState::Pending | ItemState::Edited => {
                self.item_states[self.current_item] = ItemState::Discarded;
                self.toast.show("已丢弃条目 · 不可改不可提交（演示）");
            }
        }
    }

    /// 提交审核：rubric 必填；通过后条目锁定。
    pub fn submit_proof(&mut self) {
        if !self.server_connected {
            self.toast.show("未连接服务端，暂不能提交审核");
            return;
        }
        match self.item_state() {
            ItemState::Locked => {
                self.toast.show("条目已锁定（409 INGEST_ITEM_LOCKED）");
                return;
            }
            ItemState::Discarded => {
                self.toast.show("条目已丢弃（409 INGEST_ITEM_DISCARDED）");
                return;
            }
            ItemState::Pending | ItemState::Edited => {}
        }
        if self.rubric_input.trim().is_empty() {
            self.toast
                .show("提交被拦：rubric.scoring_points 未填（422 INGEST_PAYLOAD_INCOMPLETE）");
            return;
        }
        self.item_states[self.current_item] = ItemState::Locked;
        self.toast
            .show("已提交审核 · pending_review · 条目锁定（演示）");
    }

    // ---------------- D-07 ----------------

    /// 决定按钮是否可用：仅 admin、非提交人、待审、且已连接服务端。
    pub fn can_decide(&self) -> bool {
        self.server_connected
            && self.perspective == Perspective::Admin
            && self.review_status == ReviewStatus::Pending
    }

    /// 按钮置灰原因（`None` 表示可点）。
    pub fn decide_disabled_reason(&self) -> Option<&'static str> {
        if !self.server_connected {
            return Some("未连接服务端 · 决定需在线提交");
        }
        match self.perspective {
            Perspective::Admin => match self.review_status {
                ReviewStatus::Pending => None,
                _ => Some("当前对象已决定：只有待审可决定（409 INVALID_STATUS_TRANSITION）"),
            },
            Perspective::NonAdmin => Some("仅管理员可决定（403 FORBIDDEN）"),
            Perspective::SelfReview => {
                Some("你是这条的提交人：自审被拒（403 SELF_REVIEW_FORBIDDEN）")
            }
            Perspective::Illegal => {
                Some("从「通过」到「驳回」不允许（409 INVALID_STATUS_TRANSITION）")
            }
        }
    }

    /// 请求决定：可用时打开确认弹窗（遮罩淡入）。
    pub fn request_decision(&mut self, decision: Decision) {
        if !self.can_decide() {
            let reason = self.decide_disabled_reason().unwrap_or("当前不可决定");
            self.toast.show(reason);
            return;
        }
        self.modal = Some(Modal { decision });
        self.modal_anim.snap(0.0);
        self.modal_anim.set_target(1.0);
        if self.reduce_motion {
            self.modal_anim.update_or_snap(0.0, true);
        }
    }

    /// 确认弹窗里的决定：更新状态、追加审计、关闭弹窗。
    pub fn confirm_decision(&mut self) {
        let Some(modal) = self.modal.take() else {
            return;
        };
        let d = modal.decision;
        self.review_status = match d {
            Decision::Approve => ReviewStatus::Approved,
            Decision::ApproveWithChanges => ReviewStatus::ApprovedWithChanges,
            Decision::Reject => ReviewStatus::Rejected,
        };
        self.audit_extra.push(AuditExtra {
            action: format!("{} · {}", d.audit_action(), d.resulting_status()),
            meta: format!(
                "审核人 阿星（admin）· 12-31 00:05 · v2 → v3 · target_version 3 · 意见 {} 字",
                self.review_comment.chars().count()
            ),
        });
        self.modal_anim.set_target(0.0);
        if self.reduce_motion {
            self.modal_anim.update_or_snap(0.0, true);
        }
        self.toast
            .show(format!("已{} · 已写审计（演示）", d.label()));
    }

    /// 取消弹窗。
    pub fn cancel_modal(&mut self) {
        self.modal = None;
        self.modal_anim.set_target(0.0);
        if self.reduce_motion {
            self.modal_anim.update_or_snap(0.0, true);
        }
    }

    /// 审核意见：限制 2000 字符。
    pub fn set_review_comment(&mut self, text: String) {
        if text.chars().count() > 2000 {
            self.review_comment = text.chars().take(2000).collect();
        } else {
            self.review_comment = text;
        }
    }

    /// 插入审核意见模板。
    pub fn insert_template(&mut self, which: usize) {
        let tpl = match which {
            0 => "【存疑点】采分点 4「碰后共速的说明」分值口径待核，先标存疑不硬判。",
            _ => "【补依据】请补出处签与教材定位（自编示例：第 2 页 / 题 2）。",
        };
        let mut next = self.review_comment.clone();
        if !next.is_empty() && !next.ends_with('\n') {
            next.push('\n');
        }
        next.push_str(tpl);
        self.set_review_comment(next);
        self.toast.show("已插入审核意见模板");
    }

    /// 按当前筛选返回可见的待审行下标。
    pub fn review_visible_rows(&self) -> Vec<usize> {
        if self.review_status_filter != 0 {
            // 草稿 / 通过 / 修改后通过 / 驳回 / 下架 / 存疑：演示列表为空（存疑只读占位）。
            return Vec::new();
        }
        demo::REVIEW_ROWS
            .iter()
            .enumerate()
            .filter(|(_, r)| match self.review_type_filter {
                None => true,
                Some(k) => r.kind == demo::REVIEW_KINDS[k],
            })
            .map(|(i, _)| i)
            .collect()
    }

    // ---------------- D-08 ----------------

    /// 已得分数（全部已定分项之和）。
    pub fn earned_score(&self) -> u32 {
        self.point_scores.iter().flatten().map(|v| *v as u32).sum()
    }

    /// 存疑待定分数。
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

    /// 命中数（满分）。
    pub fn hit_count(&self) -> u32 {
        self.point_scores
            .iter()
            .enumerate()
            .filter(|(i, s)| matches!(s, Some(v) if *v == demo::GRADING_POINTS[*i].max && *v > 0))
            .count() as u32
    }

    /// 未命中数（0 分）。
    pub fn miss_count(&self) -> u32 {
        self.point_scores
            .iter()
            .filter(|s| matches!(s, Some(0)))
            .count() as u32
    }

    /// 部分分点数。
    pub fn partial_count(&self) -> u32 {
        self.point_scores
            .iter()
            .enumerate()
            .filter(|(i, s)| match s {
                Some(v) => *v > 0 && *v < demo::GRADING_POINTS[*i].max,
                None => false,
            })
            .count() as u32
    }

    /// 存疑点数。
    pub fn pending_count(&self) -> u32 {
        self.point_scores.iter().filter(|s| s.is_none()).count() as u32
    }

    /// 是否显示总分（无评分细则时不给分、不显示总分）。
    pub fn shows_total(&self) -> bool {
        self.has_rubric
    }

    /// 存疑行下标（第一个 None）。
    pub fn pending_index(&self) -> Option<usize> {
        self.point_scores.iter().position(|s| s.is_none())
    }

    /// 人工定夺某采分点：`None` = 标存疑；重播得分动画。
    pub fn award_point(&mut self, idx: usize, score: Option<u8>) {
        if idx >= self.point_scores.len() {
            return;
        }
        let max = demo::GRADING_POINTS[idx].max;
        self.point_scores[idx] = score.map(|s| s.min(max));
        if score.is_some() {
            self.point_decided = true;
        }
        self.score_anim.snap(0.0);
        self.score_anim.set_target(1.0);
        if self.reduce_motion {
            self.score_anim.update_or_snap(0.0, true);
        }
        match score {
            Some(v) => self.toast.show(format!(
                "已人工定分 {}/{} 分 · 覆盖 AI 判定并留痕（演示）",
                v.min(max),
                max
            )),
            None => self.toast.show("已标存疑 · 待人工定夺，AI 不硬判"),
        }
    }

    /// 回写回响（无细则时不生成得分回写）。
    pub fn write_back(&mut self) {
        if !self.has_rubric {
            self.toast
                .show("无评分细则：不给分、不生成得分回写（参考解析，非高考评分口径）");
            return;
        }
        if self.echo_written {
            self.toast.show("已回写回响（演示）");
        } else {
            self.echo_written = true;
            self.toast.show("已回写回响 · 加入第 1 阶「原题」（演示）");
        }
    }

    /// 申诉修改（改判留痕）。
    pub fn appeal(&mut self) {
        if !self.has_rubric {
            self.toast.show("无评分细则 · 仅参考解析，可申诉补充细则");
        } else {
            self.toast.show("已发起申诉修改 · 改判留痕（演示）");
        }
    }

    /// 保存新建的评分细则草稿（演示）。
    pub fn save_new_rubric(&mut self) {
        let name = self.new_rubric_name.trim().to_string();
        if name.is_empty() {
            self.toast.show("先填写评分细则名称");
            return;
        }
        self.new_rubric_form = false;
        self.new_rubric_name.clear();
        self.has_rubric = true;
        self.toast
            .show(format!("已新建评分细则「{name}」草稿（演示）"));
    }

    // ------------------------------------------------------------------
    // 真实服务端连接（后台线程 + 事件轮询；离线时页面保持演示数据）
    // ------------------------------------------------------------------

    /// 消费后台线程已到达的事件（不阻塞）。每帧 `tick` 开头调用。
    pub fn poll_remote(&mut self) {
        let Some(handle) = self.remote_handle.as_ref() else {
            return;
        };
        let events = handle.poll();
        for event in events {
            self.handle_remote_event(event);
        }
    }

    /// 处理一条后台事件（拆出来便于不联网的状态机单测）。
    pub(crate) fn handle_remote_event(&mut self, event: RemoteEvent) {
        match event {
            RemoteEvent::Connected { user } => {
                self.remote.status = RemoteStatus::Connected {
                    username: user.username.clone(),
                    role: user.role.clone(),
                };
                self.remote.password.clear();
                self.server_connected = true;
                self.server_url = endpoint_label(&self.remote.base_url);
                self.toast.show(format!("已连接服务端 · {}", user.username));
            }
            RemoteEvent::Data(data) => self.apply_remote_data(data),
            RemoteEvent::Notes(items) => {
                let count = items.len();
                if let Some(d) = self.remote.data.as_mut() {
                    d.notes = items;
                }
                self.toast.show(format!("笔记已刷新 · {count} 条"));
            }
            RemoteEvent::Echo { summary, items } => {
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
                // 仅连接尝试失败时把连接态置 Error；已连接后的单次操作失败只提示，不断开。
                if self.remote.is_connecting() {
                    self.clear_remote_view();
                    self.remote.status = RemoteStatus::Error(msg.clone());
                }
                self.toast.show(format!("服务端：{msg}"));
            }
            RemoteEvent::Disconnected => {
                self.reset_remote_local();
                self.toast.show("已断开 · 回到演示数据");
            }
        }
    }

    /// 清掉本地真实数据、星图回到演示、连接态置 Offline（不动内存口令）。
    fn clear_remote_view(&mut self) {
        self.remote.status = RemoteStatus::Offline;
        self.remote.data = None;
        self.remote_nodes.clear();
        self.star_map = demo::star_map();
        self.selected_star = 0;
        self.map_view.select(Some(0));
        self.map_view.reset();
        self.batch.clear();
        self.walk_cursor = 0;
        self.star_query.clear();
        self.drag_box = None;
        self.star_progress.snap(0.0);
        self.star_progress.set_target(demo::star_mastery(0));
        self.server_connected = false;
    }

    /// 断开：在 [`DesktopState::clear_remote_view`] 基础上再清掉内存口令。
    fn reset_remote_local(&mut self) {
        self.clear_remote_view();
        self.remote.password.clear();
    }

    /// 用真实数据替换星图与节点明细；服务端无节点时保留 / 回到演示星图与演示节点。
    fn apply_remote_data(&mut self, data: RemoteData) {
        let (map, nodes) = remote::build_star_map(&data.nodes, &data.edges);
        if nodes.is_empty() {
            self.remote_nodes.clear();
            self.star_map = demo::star_map();
            self.selected_star = 0;
            self.map_view.select(Some(0));
            self.map_view.reset();
            self.batch.clear();
            self.walk_cursor = 0;
            self.star_query.clear();
            self.drag_box = None;
            self.star_progress.snap(0.0);
            self.star_progress.set_target(demo::star_mastery(0));
        } else {
            self.star_map = map;
            self.remote_nodes = nodes;
            self.selected_star = self.selected_star.min(self.remote_nodes.len() - 1);
            self.map_view.select(Some(self.selected_star));
            self.map_view.reset();
            self.batch.clear();
            self.walk_cursor = 0;
            self.star_query.clear();
            self.drag_box = None;
            self.star_progress.snap(0.0);
            self.star_progress
                .set_target(demo::star_mastery(self.selected_star));
        }
        let n = self.remote_nodes.len();
        self.remote.data = Some(data);
        self.toast
            .show(format!("已加载服务端数据 · {n} 个知识节点"));
    }

    /// 以当前表单值发起连接（后台线程执行）。
    pub fn connect_remote(&mut self) {
        // 换新通道：旧 handle 连同在途事件一起丢弃（先尽力让旧 worker 退出登录）。
        if let Some(old) = self.remote_handle.take() {
            let _ = old.send(remote::RemoteCommand::Disconnect);
        }
        let base_url = self.remote.base_url.trim().to_owned();
        let cmd = remote::RemoteCommand::Connect {
            base_url: base_url.clone(),
            username: self.remote.username.trim().to_owned(),
            password: self.remote.password.clone(),
            register: self.remote.register,
        };
        // 连接期间页面回到演示数据，直到 Connected + Data 都到达（is_ready）。
        self.clear_remote_view();
        let Some(handle) = remote::RemoteHandle::spawn() else {
            self.remote.status = RemoteStatus::Error("无法启动后台连接线程".to_owned());
            self.toast.show("服务端：无法启动后台连接线程");
            return;
        };
        if handle.send(cmd) {
            self.remote_handle = Some(handle);
            self.remote.status = RemoteStatus::Connecting;
            self.server_url = endpoint_label(&base_url);
            self.toast.show("正在连接服务端…");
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
        self.reset_remote_local();
        self.toast.show("已断开 · 回到演示数据");
    }

    /// 重新拉取全部数据（已连接时有效）。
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

    /// 当前选中的真实节点 ID（离线 / 无真实数据时为 None）。
    pub fn current_remote_node_id(&self) -> Option<String> {
        if !self.remote.is_ready() {
            return None;
        }
        self.remote_nodes
            .get(self.selected_star)
            .or_else(|| self.remote_nodes.first())
            .map(|n| n.id.clone())
    }

    /// 当前选中的真实节点（仅真实连接且已加载节点时）。
    pub fn real_node(&self) -> Option<&remote::RemoteNode> {
        if !self.remote.is_ready() {
            return None;
        }
        self.remote_nodes.get(self.selected_star)
    }

    /// 顶栏 / 状态行的账号显示：真实连接时为 `username · role`，否则沿用演示账号。
    pub fn account_label(&self) -> String {
        match &self.remote.status {
            RemoteStatus::Connected { username, role } => format!("{username} · {role}"),
            _ => demo::ACCOUNT.to_owned(),
        }
    }

    /// 写入一条个人笔记（真实 POST /notes；由后台线程刷新列表并 toast）。
    /// 返回是否已投递到后台线程（false 时调用方保留输入框内容）。
    pub fn create_remote_note(&mut self, content: String) -> bool {
        let content = content.trim().to_owned();
        if content.is_empty() {
            self.toast.show("先写点内容再写入笔记");
            return false;
        }
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端");
            return false;
        }
        let node_id = self.current_remote_node_id();
        let Some(handle) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return false;
        };
        let sent = handle.send(remote::RemoteCommand::CreateNote { node_id, content });
        if sent {
            self.toast.show("正在写入个人笔记…");
            true
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
            false
        }
    }
}

/// 验收 / 测试用的环境变量覆盖（不写盘、不影响默认行为）。
///
/// - `Q1_DESKTOP_SCREEN`（别名 `Q1_SCREEN`）= `d01..d08 | settings | library | workshop | echo | bag | sources | jobs`
/// - `Q1_REDUCE_MOTION=1`、`Q1_OFFLINE=1`、`Q1_AI_OFF=1`、`Q1_EMPTY=1`、`Q1_NO_RUBRIC=1`、
///   `Q1_DIFF_APPLIED=1`、`Q1_BATCH=1`、`Q1_TREE=1`、`Q1_COLLAPSED=1`、`Q1_DRAG=1`、
///   `Q1_IMPORT_FAIL=1`、`Q1_ITEM=pending|edited|locked|discarded`、
///   `Q1_PERSPECTIVE=admin|nonadmin|self|illegal`、`Q1_MODAL=1`、`Q1_SCORE=resolved|partial`、`Q1_ECHO=1`
pub fn apply_env_overrides(st: &mut DesktopState, get: impl Fn(&str) -> Option<String>) {
    let flag = |name: &str| {
        get(name)
            .map(|v| v == "1" || v.eq_ignore_ascii_case("true"))
            .unwrap_or(false)
    };
    if let Some(screen) = get("Q1_DESKTOP_SCREEN").or_else(|| get("Q1_SCREEN"))
        && let Some(page) = page_route(&screen)
    {
        st.goto(page);
    }
    if flag("Q1_REDUCE_MOTION") {
        st.reduce_motion = true;
    }
    if flag("Q1_OFFLINE") {
        st.server_connected = false;
    }
    if flag("Q1_AI_OFF") {
        st.ai_connected = false;
    }
    if flag("Q1_EMPTY") {
        st.todos_empty = true;
    }
    if flag("Q1_NO_RUBRIC") {
        st.has_rubric = false;
    }
    if flag("Q1_DIFF_APPLIED") {
        st.diff_state = DiffState::Applied;
        st.note1_body = demo::NOTE1_APPLIED.to_string();
    }
    if flag("Q1_BATCH") {
        st.batch = vec![0, 3, 5];
    }
    if flag("Q1_TREE") {
        st.star_view = StarView::Tree;
    }
    if flag("Q1_COLLAPSED") {
        st.paimon_collapsed = true;
        st.paimon_panel.snap(0.0);
    }
    if flag("Q1_DRAG") {
        st.drag_hover = true;
    }
    if flag("Q1_IMPORT_FAIL") {
        st.import_rollback = true;
    }
    if let Some(item) = get("Q1_ITEM") {
        let state = match item.as_str() {
            "pending" => ItemState::Pending,
            "locked" => ItemState::Locked,
            "discarded" => ItemState::Discarded,
            _ => ItemState::Edited,
        };
        if state == ItemState::Locked {
            st.current_item = 0;
        } else {
            st.current_item = if state == ItemState::Pending { 2 } else { 1 };
            st.item_states[st.current_item] = state;
        }
    }
    if let Some(p) = get("Q1_PERSPECTIVE") {
        st.perspective = match p.as_str() {
            "nonadmin" | "non-admin" => Perspective::NonAdmin,
            "self" | "selfreview" | "self-review" => Perspective::SelfReview,
            "illegal" => Perspective::Illegal,
            _ => Perspective::Admin,
        };
    }
    if flag("Q1_MODAL") {
        st.modal = Some(Modal {
            decision: Decision::Approve,
        });
    }
    if let Some(score) = get("Q1_SCORE") {
        match score.as_str() {
            "resolved" => {
                st.point_scores[2] = Some(2);
                st.point_decided = true;
            }
            "partial" => {
                st.point_scores[2] = Some(1);
                st.point_decided = true;
            }
            _ => {}
        }
    }
    if flag("Q1_ECHO") {
        st.echo_written = true;
    }
    if flag("Q1_FREEZE") {
        st.freeze = true;
        // 冻结时间推进时让卡片错峰淡入直接完成（否则 screen_elapsed=0 会把卡片停在透明态）。
        st.screen_elapsed = 2.0;
    }
    // 真实服务端连接（验收环境变量）：Q1_REMOTE_URL / Q1_REMOTE_USER / Q1_REMOTE_PASS / Q1_REMOTE_REGISTER。
    // 口令只写入内存表单，不打印、不落盘；用户名非空时自动 connect_remote()。
    if let Some(url) = get("Q1_REMOTE_URL") {
        let url = url.trim();
        if !url.is_empty() {
            st.remote.base_url = url.to_owned();
            st.base_url = url.to_owned();
            st.server_url = endpoint_label(url);
        }
    }
    if let Some(user) = get("Q1_REMOTE_USER") {
        let user = user.trim();
        if !user.is_empty() {
            st.remote.username = user.to_owned();
            st.remote.password = get("Q1_REMOTE_PASS").unwrap_or_default();
            st.remote.register = flag("Q1_REMOTE_REGISTER");
            st.connect_remote();
        }
    }
    // 验收截图：所有动画直接到目标值（不留中间态）。
    st.snap_all();
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ui::pages::page_meta;

    fn env(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Option<String> + use<> {
        let owned: Vec<(String, String)> = pairs
            .iter()
            .map(|(k, v)| ((*k).to_string(), (*v).to_string()))
            .collect();
        move |k: &str| {
            owned
                .iter()
                .find(|(key, _)| key == k)
                .map(|(_, value)| value.clone())
        }
    }

    #[test]
    fn page_route_maps_d01_to_d08_and_aliases() {
        assert_eq!(page_route("d01"), Some(Page::Control));
        assert_eq!(page_route("D02"), Some(Page::StarMap));
        assert_eq!(page_route("d03"), Some(Page::Notes));
        assert_eq!(page_route("d04"), Some(Page::Paimon));
        assert_eq!(page_route("d05"), Some(Page::Upload));
        assert_eq!(page_route("d06"), Some(Page::Proofread));
        assert_eq!(page_route("d07"), Some(Page::Review));
        assert_eq!(page_route("d08"), Some(Page::Grading));
        assert_eq!(page_route(" settings "), Some(Page::Settings));
        assert_eq!(page_route("library"), Some(Page::Library));
        assert_eq!(page_route("nope"), None);
        assert_eq!(page_route(""), None);
    }

    #[test]
    fn nav_has_15_unique_items_covering_all_pages() {
        assert_eq!(nav_count(), 15);
        let centers = nav_centers();
        assert_eq!(centers.len(), 15);
        for w in centers.windows(2) {
            assert!(w[1] > w[0], "导航中心 y 必须递增");
        }
        let mut seen = Vec::new();
        for (_, items) in demo::NAV_GROUPS.iter() {
            for it in items.iter() {
                assert!(!seen.contains(&it.page), "重复导航项 {:?}", it.page);
                seen.push(it.page);
            }
        }
        for p in [
            Page::Control,
            Page::StarMap,
            Page::Notes,
            Page::Paimon,
            Page::Upload,
            Page::Proofread,
            Page::Review,
            Page::Grading,
            Page::Settings,
            Page::Library,
            Page::Workshop,
            Page::Echo,
            Page::Bag,
            Page::Sources,
            Page::Jobs,
        ] {
            assert!(seen.contains(&p), "导航缺 {:?}", p);
            assert!(nav_index(p).is_some());
        }
        let p0 = seen.iter().filter(|p| p.is_p0()).count();
        assert_eq!(p0, 8, "P0 生产页应为 8 个");
        let ph = seen.iter().filter(|p| p.is_placeholder()).count();
        assert_eq!(ph, 6, "占位页应为 6 个");
        // 每个页面都有标题 / 面包屑
        for p in seen {
            let meta = page_meta(p);
            assert!(!meta.title.is_empty() && !meta.crumb.is_empty(), "{:?}", p);
        }
    }

    #[test]
    fn nav_indicator_interpolates_between_centers() {
        let centers = vec![100.0, 138.0, 176.0];
        assert_eq!(nav_indicator_y(0.0, &centers), 100.0);
        assert_eq!(nav_indicator_y(1.0, &centers), 176.0);
        assert!((nav_indicator_y(0.25, &centers) - 119.0).abs() < 1e-4);
        assert!((nav_indicator_y(0.5, &centers) - 138.0).abs() < 1e-4);
        assert_eq!(nav_indicator_y(0.5, &[]), NAV_TOP);
    }

    #[test]
    fn default_state_matches_effect_diagram_d01() {
        let st = DesktopState::new();
        assert_eq!(st.page, Page::Control);
        assert!(st.server_connected && st.ai_connected);
        assert!(!st.todos_empty);
        assert_eq!(st.server_url, "127.0.0.1:8000");
        assert_eq!(st.selected_star, 0);
        assert_eq!(st.star_map.nodes.len(), 18);
        assert_eq!(st.diff_state, DiffState::Pending);
        assert_eq!(
            st.item_states,
            [ItemState::Locked, ItemState::Edited, ItemState::Pending]
        );
        assert_eq!(st.current_item, 1);
        assert_eq!(st.review_status, ReviewStatus::Pending);
        assert!(st.can_decide());
    }

    #[test]
    fn goto_restarts_enter_animation_and_nav_indicator() {
        let mut st = DesktopState::new();
        st.goto(Page::Grading);
        assert_eq!(st.page, Page::Grading);
        assert!(st.screen_anim.is_animating());
        assert_eq!(st.screen_elapsed, 0.0);
        let idx = nav_index(Page::Grading).unwrap();
        let target = idx as f32 / (nav_count() - 1) as f32;
        assert!((st.nav_pos.target() - target).abs() < 1e-6);
        // 同页不重播
        st.screen_anim.update_or_snap(0.05, false);
        let v = st.screen_anim.value();
        st.goto(Page::Grading);
        assert_eq!(st.screen_anim.value(), v);
        // 收敛
        for _ in 0..300 {
            st.tick(0.016);
        }
        assert!(!st.screen_anim.is_animating());
        assert!(!st.nav_pos.is_animating());
        assert!(st.screen_anim.value() > 0.99);
    }

    #[test]
    fn reduce_motion_snaps_every_animation() {
        let mut st = DesktopState::new();
        st.reduce_motion = true;
        st.goto(Page::Grading);
        assert_eq!(st.screen_anim.value(), 1.0);
        assert!(!st.screen_anim.is_animating());
        assert_eq!(st.nav_pos.value(), st.nav_pos.target());
        assert_eq!(st.score_anim.value(), 1.0);
        assert_eq!(stagger_alpha(9, 0.0, true), 1.0);
        assert_eq!(stagger_dy(9, 0.0, true), 0.0);
        assert_eq!(diff_line_alpha(2, 0.0, true), 1.0);
    }

    #[test]
    fn toggle_reduce_motion_shows_toast() {
        let mut st = DesktopState::new();
        assert!(!st.reduce_motion);
        st.toggle_reduce_motion();
        assert!(st.reduce_motion);
        assert!(st.toast.is_active());
        assert!(st.toast.text().contains("减少动效"));
        st.toggle_reduce_motion();
        assert!(!st.reduce_motion);
    }

    #[test]
    fn stagger_is_monotonic_and_finishes() {
        let a0 = stagger_alpha(0, 0.0, false);
        let a1 = stagger_alpha(0, 0.14, false);
        let a2 = stagger_alpha(0, 0.5, false);
        assert!(a0 < a1 && a1 < a2);
        assert!((a2 - 1.0).abs() < 1e-6);
        // 后面的卡片晚出现
        assert!(stagger_alpha(4, 0.1, false) < stagger_alpha(0, 0.1, false));
        assert!(stagger_dy(4, 0.1, false) > stagger_dy(0, 0.1, false));
        assert_eq!(stagger_alpha(0, 10.0, false), 1.0);
    }

    #[test]
    fn diff_line_alpha_is_staggered() {
        let l0 = diff_line_alpha(0, 0.3, false);
        let l1 = diff_line_alpha(1, 0.3, false);
        let l2 = diff_line_alpha(2, 0.3, false);
        assert!(l0 >= l1 && l1 >= l2);
        assert_eq!(diff_line_alpha(0, 0.0, false), 0.0);
        assert!((diff_line_alpha(2, 5.0, false) - 1.0).abs() < 1e-6);
    }

    #[test]
    fn modal_and_score_helpers() {
        assert_eq!(modal_scrim_alpha(0.0), 0.0);
        assert!((modal_scrim_alpha(1.0) - 0.72).abs() < 1e-6);
        assert!(modal_offset(0.0, false) > 0.0);
        assert_eq!(modal_offset(0.0, true), 0.0);
        assert!((modal_offset(1.0, false)).abs() < 1e-6);
        assert_eq!(score_fraction(4, 8), 0.5);
        assert_eq!(score_fraction(0, 0), 0.0);
        assert_eq!(endpoint_label("http://127.0.0.1:8000/"), "127.0.0.1:8000");
        assert_eq!(endpoint_label("https://example.test"), "example.test");
    }

    #[test]
    fn search_submits_and_shows_toast() {
        let mut st = DesktopState::new();
        st.submit_search();
        assert!(st.toast.text().contains("搜索（演示）"));
        st.search_input = "动量守恒".to_string();
        st.submit_search();
        assert!(st.toast.text().contains("动量守恒"));
    }

    #[test]
    fn d02_select_locate_zoom_pan_and_batch() {
        let mut st = DesktopState::new();
        st.goto(Page::StarMap);
        st.snap_all();
        assert!(st.locate_star("碰撞"));
        assert_eq!(st.selected_star, 3);
        assert_eq!(st.map_view.selected, Some(3));
        assert!(!st.locate_star("不存在的星点"));
        assert_eq!(st.selected_star, 3);

        st.zoom_by(10.0);
        assert_eq!(st.map_view.zoom_target, 1.8);
        st.zoom_by(0.01);
        assert_eq!(st.map_view.zoom_target, 0.8);
        st.pan_by(1000.0, -1000.0);
        assert_eq!(st.map_view.pan.x, 360.0);
        assert_eq!(st.map_view.pan.y, -360.0);

        // shift 点击切换批量选择
        assert!(!st.batch_mode());
        st.toggle_batch(0);
        st.toggle_batch(3);
        assert_eq!(st.batch, vec![0, 3]);
        st.toggle_batch(0);
        assert_eq!(st.batch, vec![3]);
        st.clear_batch();
        assert!(!st.batch_mode());

        // 框选：中心点落入矩形的节点被选中
        let positions = vec![
            egui::pos2(10.0, 10.0),
            egui::pos2(50.0, 50.0),
            egui::pos2(90.0, 90.0),
            egui::pos2(300.0, 300.0),
        ];
        let rect = egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(100.0, 100.0));
        assert_eq!(st.batch_select_in_rect(&positions, rect), 3);
        assert_eq!(st.batch, vec![0, 1, 2]);
        assert!(st.batch_mode());
    }

    #[test]
    fn d02_walk_next_cycles_neighbors() {
        let mut st = DesktopState::new();
        st.walk_next();
        assert_ne!(st.selected_star, 0);
        let first = st.selected_star;
        // 走回起点后继续沿邻居循环
        for _ in 0..20 {
            st.walk_next();
        }
        assert!(st.selected_star < st.star_map.nodes.len());
        assert_ne!(st.selected_star, first);
    }

    #[test]
    fn d03_diff_apply_and_undo_restores_note() {
        let mut st = DesktopState::new();
        assert_eq!(st.note1_body, demo::NOTE1_ORIGINAL);
        st.apply_diff();
        assert_eq!(st.diff_state, DiffState::Applied);
        assert_eq!(st.note1_body, demo::NOTE1_APPLIED);
        assert!(st.toast.text().contains("可撤销"));
        st.undo_diff();
        assert_eq!(st.diff_state, DiffState::Pending);
        assert_eq!(st.note1_body, demo::NOTE1_ORIGINAL);
        st.keep_draft();
        assert!(st.toast.text().contains("草稿"));
    }

    #[test]
    fn submit_to_review_requires_server_connection() {
        let mut st = DesktopState::new();
        st.server_connected = false;
        st.submit_to_review();
        assert!(st.toast.text().contains("未连接服务端"));
        st.server_connected = true;
        st.submit_to_review();
        assert!(st.toast.text().contains("已提交把关台"));
    }

    #[test]
    fn paimon_panel_collapses_and_expands_with_animation() {
        let mut st = DesktopState::new();
        assert_eq!(paimon_panel_width(st.paimon_panel.value()), 380.0);
        st.toggle_paimon();
        assert!(st.paimon_collapsed);
        assert!(st.paimon_panel.is_animating());
        for _ in 0..200 {
            st.tick(0.016);
        }
        assert!((paimon_panel_width(st.paimon_panel.value()) - 44.0).abs() < 0.5);
        st.toggle_paimon();
        assert!(!st.paimon_collapsed);
        for _ in 0..200 {
            st.tick(0.016);
        }
        assert!((paimon_panel_width(st.paimon_panel.value()) - 380.0).abs() < 0.5);
        // reduce_motion 直接到位
        st.reduce_motion = true;
        st.toggle_paimon();
        assert_eq!(st.paimon_panel.value(), 0.0);
    }

    #[test]
    fn paimon_send_degrades_when_ai_off_or_input_empty() {
        let mut st = DesktopState::new();
        st.ai_connected = false;
        st.send_paimon();
        assert_eq!(st.toast.text(), copy::AI_DISCONNECTED);
        st.ai_connected = true;
        st.send_paimon();
        assert!(st.toast.text().contains("先输入"));
        st.paimon_input = "为什么动能定理不能直接用？".to_string();
        st.send_paimon();
        assert!(st.paimon_input.is_empty());
        assert!(st.answer_anim.is_animating());
        assert!(st.toast.text().contains("已发送"));
        st.paimon_action("拆题");
        assert!(st.toast.text().contains("拆题"));
    }

    #[test]
    fn d05_import_retry_rehash_and_rollback() {
        let mut st = DesktopState::new();
        st.goto(Page::Upload);
        st.upload_progress.update_or_snap(0.1, false);
        assert!(st.upload_progress.value() < 0.62);
        for _ in 0..400 {
            st.tick(0.016);
        }
        assert!((st.upload_progress.value() - 0.62).abs() < 0.01);
        st.import_formal();
        assert!(st.import_done);
        st.rerun_dry_run();
        assert!(st.toast.text().contains("dry-run"));
        st.rehash();
        assert!(st.rehash_done);
        assert!(st.toast.text().contains("--rehash"));
        st.retry_page();
        assert!(st.batch_retried);
        st.retry_page();
        assert!(st.toast.text().contains("无需重试"));
        // 回滚态：正式导入不产生数据
        let mut st2 = DesktopState::new();
        st2.import_rollback = true;
        st2.import_formal();
        assert!(!st2.import_done);
        assert!(st2.toast.text().contains("回滚"));
    }

    #[test]
    fn d06_item_state_machine_and_rubric_gate() {
        let mut st = DesktopState::new();
        assert_eq!(st.item_state(), ItemState::Edited);
        // 题 3 待校对 → 保存 → 已校对
        st.select_item(2);
        assert_eq!(st.item_state(), ItemState::Pending);
        st.save_proof();
        assert_eq!(st.item_state(), ItemState::Edited);
        // rubric 未填：提交被拦
        st.submit_proof();
        assert_eq!(st.item_state(), ItemState::Edited);
        assert!(st.toast.text().contains("422"));
        // 填了 rubric：提交成功并锁定
        st.rubric_input = "采分点：判定合外力 2 分；列守恒式 2 分".to_string();
        st.submit_proof();
        assert_eq!(st.item_state(), ItemState::Locked);
        assert!(!st.proof_can_edit());
        assert!(!st.proof_can_submit());
        // 锁定后保存 / 丢弃 / 提交都拒绝
        st.save_proof();
        assert!(st.toast.text().contains("INGEST_ITEM_LOCKED"));
        st.discard_item();
        assert_eq!(st.item_state(), ItemState::Locked);
        // 题 2 丢弃
        st.select_item(1);
        st.discard_item();
        assert_eq!(st.item_state(), ItemState::Discarded);
        st.submit_proof();
        assert!(st.toast.text().contains("INGEST_ITEM_DISCARDED"));
        // 题 1 初始锁定
        st.select_item(0);
        assert_eq!(st.item_state(), ItemState::Locked);
    }

    #[test]
    fn d06_submit_requires_server_connection() {
        let mut st = DesktopState::new();
        st.rubric_input = "采分点".to_string();
        st.server_connected = false;
        st.submit_proof();
        assert_eq!(st.item_state(), ItemState::Edited);
        assert!(st.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn d07_permissions_and_decision_flow() {
        let mut st = DesktopState::new();
        assert!(st.can_decide());
        assert_eq!(st.decide_disabled_reason(), None);
        for (p, needle) in [
            (Perspective::NonAdmin, "FORBIDDEN"),
            (Perspective::SelfReview, "SELF_REVIEW_FORBIDDEN"),
            (Perspective::Illegal, "INVALID_STATUS_TRANSITION"),
        ] {
            st.perspective = p;
            assert!(!st.can_decide());
            assert!(st.decide_disabled_reason().unwrap().contains(needle));
            st.request_decision(Decision::Approve);
            assert!(st.modal.is_none(), "置灰视角不应打开弹窗");
        }
        st.perspective = Perspective::Admin;
        st.request_decision(Decision::Reject);
        assert!(st.modal.is_some());
        assert!(st.modal_anim.is_animating());
        st.cancel_modal();
        assert!(st.modal.is_none());
        // 确认驳回
        st.request_decision(Decision::Reject);
        st.confirm_decision();
        assert_eq!(st.review_status, ReviewStatus::Rejected);
        assert_eq!(st.audit_extra.len(), 1);
        assert!(st.audit_extra[0].action.contains("reject"));
        assert!(st.audit_extra[0].action.contains("rejected"));
        assert!(!st.can_decide());
        assert!(st.modal.is_none());
        // 已决定后不能再次决定
        st.request_decision(Decision::Approve);
        assert!(st.modal.is_none());
        // 离线不可决定
        let mut st2 = DesktopState::new();
        st2.server_connected = false;
        assert!(!st2.can_decide());
        assert!(
            st2.decide_disabled_reason()
                .unwrap()
                .contains("未连接服务端")
        );
    }

    #[test]
    fn d07_comment_limit_templates_and_filters() {
        let mut st = DesktopState::new();
        st.set_review_comment("字".repeat(2500));
        assert_eq!(st.review_comment.chars().count(), 2000);
        st.review_comment.clear();
        st.insert_template(0);
        assert!(st.review_comment.contains("存疑点"));
        st.insert_template(1);
        assert!(st.review_comment.contains("补依据"));
        assert!(st.review_comment.contains('\n'));
        // 筛选
        assert_eq!(st.review_visible_rows(), vec![0, 1, 2]);
        st.review_type_filter = Some(
            demo::REVIEW_KINDS
                .iter()
                .position(|k| *k == "question")
                .unwrap(),
        );
        assert_eq!(st.review_visible_rows(), vec![0, 1]);
        st.review_type_filter = Some(
            demo::REVIEW_KINDS
                .iter()
                .position(|k| *k == "knowledge_node")
                .unwrap(),
        );
        assert_eq!(st.review_visible_rows(), vec![2]);
        st.review_type_filter = Some(
            demo::REVIEW_KINDS
                .iter()
                .position(|k| *k == "rubric")
                .unwrap(),
        );
        assert!(st.review_visible_rows().is_empty());
        st.review_type_filter = None;
        st.review_status_filter = 6; // 存疑（只读占位）
        assert!(st.review_visible_rows().is_empty());
    }

    #[test]
    fn d08_score_math_and_manual_award() {
        let mut st = DesktopState::new();
        assert_eq!(st.earned_score(), 4);
        assert_eq!(st.pending_score(), 2);
        assert_eq!(st.full_score(), 8);
        assert_eq!(st.hit_count(), 3);
        assert_eq!(st.miss_count(), 1);
        assert_eq!(st.pending_count(), 1);
        assert_eq!(st.partial_count(), 0);
        assert_eq!(st.pending_index(), Some(2));
        assert!(st.shows_total());
        // 给 2 分：6/8，存疑 0，命中 4
        st.award_point(2, Some(2));
        assert_eq!(st.earned_score(), 6);
        assert_eq!(st.pending_score(), 0);
        assert_eq!(st.hit_count(), 4);
        assert_eq!(st.pending_count(), 0);
        assert_eq!(st.partial_count(), 0);
        assert!(st.point_decided);
        // 改判 1 分：5/8，部分 1
        st.award_point(2, Some(1));
        assert_eq!(st.earned_score(), 5);
        assert_eq!(st.hit_count(), 3);
        assert_eq!(st.partial_count(), 1);
        assert_eq!(st.miss_count(), 1);
        // 标存疑：回到 4/8
        st.award_point(2, None);
        assert_eq!(st.earned_score(), 4);
        assert_eq!(st.pending_count(), 1);
        assert_eq!(st.pending_index(), Some(2));
        // 超额被夹到满分
        st.award_point(0, Some(99));
        assert_eq!(st.point_scores[0], Some(2));
        // 越界下标无效果
        st.award_point(99, Some(1));
    }

    #[test]
    fn d08_no_rubric_degrades_and_hides_total() {
        let mut st = DesktopState::new();
        st.has_rubric = false;
        assert!(!st.shows_total());
        st.write_back();
        assert!(!st.echo_written);
        assert!(st.toast.text().contains("参考解析"));
        st.appeal();
        assert!(st.toast.text().contains("申诉"));
        // 有细则可回写
        st.has_rubric = true;
        st.write_back();
        assert!(st.echo_written);
        st.write_back();
        assert!(st.toast.text().contains("已回写"));
    }

    #[test]
    fn d08_new_rubric_form_and_error_tag() {
        let mut st = DesktopState::new();
        st.new_rubric_form = true;
        st.save_new_rubric();
        assert!(st.new_rubric_form, "名称为空不关闭表单");
        assert!(st.toast.text().contains("名称"));
        st.new_rubric_name = "动量守恒 · 8 分细则".to_string();
        st.save_new_rubric();
        assert!(!st.new_rubric_form);
        assert!(st.has_rubric);
        assert!(st.toast.text().contains("动量守恒"));
        st.error_tag = None;
        assert_eq!(st.error_tag, None);
        st.hide_total = true;
        assert!(st.hide_total);
    }

    #[test]
    fn env_overrides_route_and_flags() {
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[
                ("Q1_DESKTOP_SCREEN", "d07"),
                ("Q1_REDUCE_MOTION", "1"),
                ("Q1_OFFLINE", "1"),
                ("Q1_AI_OFF", "1"),
                ("Q1_EMPTY", "1"),
                ("Q1_NO_RUBRIC", "1"),
                ("Q1_DIFF_APPLIED", "1"),
                ("Q1_BATCH", "1"),
                ("Q1_TREE", "1"),
                ("Q1_COLLAPSED", "1"),
                ("Q1_DRAG", "1"),
                ("Q1_IMPORT_FAIL", "1"),
                ("Q1_PERSPECTIVE", "self"),
                ("Q1_MODAL", "1"),
                ("Q1_SCORE", "resolved"),
                ("Q1_ECHO", "1"),
            ]),
        );
        assert_eq!(st.page, Page::Review);
        assert!(st.reduce_motion);
        assert!(!st.server_connected && !st.ai_connected);
        assert!(st.todos_empty);
        assert!(!st.has_rubric);
        assert_eq!(st.diff_state, DiffState::Applied);
        assert_eq!(st.note1_body, demo::NOTE1_APPLIED);
        assert_eq!(st.batch, vec![0, 3, 5]);
        assert_eq!(st.star_view, StarView::Tree);
        assert!(st.paimon_collapsed);
        assert_eq!(st.paimon_panel.value(), 0.0);
        assert!(st.drag_hover && st.import_rollback);
        assert_eq!(st.perspective, Perspective::SelfReview);
        assert_eq!(
            st.modal,
            Some(Modal {
                decision: Decision::Approve
            })
        );
        assert_eq!(st.point_scores[2], Some(2));
        assert!(st.echo_written);
        assert_eq!(st.screen_anim.value(), 1.0);
        // 其它路由
        for (name, page) in [
            ("d01", Page::Control),
            ("d02", Page::StarMap),
            ("d03", Page::Notes),
            ("d04", Page::Paimon),
            ("d05", Page::Upload),
            ("d06", Page::Proofread),
            ("d08", Page::Grading),
            ("settings", Page::Settings),
            ("library", Page::Library),
        ] {
            let mut s = DesktopState::new();
            apply_env_overrides(&mut s, env(&[("Q1_DESKTOP_SCREEN", name)]));
            assert_eq!(s.page, page, "{name}");
        }
        // Q1_ITEM
        for (name, idx, state) in [
            ("pending", 2, ItemState::Pending),
            ("edited", 1, ItemState::Edited),
            ("discarded", 1, ItemState::Discarded),
            ("locked", 0, ItemState::Locked),
        ] {
            let mut s = DesktopState::new();
            apply_env_overrides(&mut s, env(&[("Q1_ITEM", name)]));
            assert_eq!(s.current_item, idx, "{name}");
            assert_eq!(s.item_state(), state, "{name}");
        }
    }

    // ---------------- 真实服务端连接状态机（不联网） ----------------

    fn node_json(id: &str, name: &str) -> serde_json::Value {
        serde_json::json!({
            "id": id,
            "name": name,
            "node_type": "knowledge_point",
            "status": "approved",
            "subject": "physics",
            "stage": "senior",
            "teaching_path": "normal",
            "key_point": true,
            "difficult_point": false,
            "version": 2,
            "description": {
                "concept": "概念",
                "formula": "F = -kx",
                "applicable_conditions": "条件",
                "common_mistakes": ["误区一", "误区二"],
                "note": "备注"
            }
        })
    }

    fn sample_data() -> RemoteData {
        RemoteData {
            nodes: vec![
                node_json("kn_a", "动量守恒定律"),
                node_json("kn_b", "机械能守恒定律"),
                node_json("kn_c", "简谐运动"),
            ],
            edges: vec![
                serde_json::json!({"from_node_id": "kn_b", "to_node_id": "kn_a", "relation_type": "prerequisite"}),
                serde_json::json!({"from_node_id": "kn_a", "to_node_id": "kn_c", "relation_type": "method_related"}),
            ],
            notes: vec![
                serde_json::json!({"id": "n1", "node_id": "kn_a", "title": "我的批注", "content": "先选系统", "updated_at": "2027-01-01T04:19:33Z", "status": "confirmed"}),
                serde_json::json!({"id": "n2", "node_id": "kn_a", "title": "易错提醒", "content": "动能转内能", "updated_at": "2027-01-01T04:20:00Z", "status": "draft"}),
            ],
            echo_summary: Some(serde_json::json!({"to_redo": 1})),
            echo_items: vec![
                serde_json::json!({"question_id": "q_1", "stage": 1, "status": "doing"}),
            ],
            new_question_types: vec![
                serde_json::json!({"title": "自建新题型：情境建模", "status": "draft"}),
            ],
            sheets: vec![],
        }
    }

    fn user() -> q1_core::User {
        q1_core::User {
            id: "u_1".to_owned(),
            username: "wire_admin".to_owned(),
            role: "admin".to_owned(),
            display_name: Some("线接验收".to_owned()),
            created_at: "2027-01-01T00:00:00Z".to_owned(),
        }
    }

    fn connected_status() -> RemoteStatus {
        RemoteStatus::Connected {
            username: "wire_admin".to_owned(),
            role: "admin".to_owned(),
        }
    }

    #[test]
    fn connected_and_data_replace_starmap_and_reset_view_state() {
        let mut st = DesktopState::new();
        // 默认：演示代表态、无真实数据。
        assert_eq!(st.remote.status, RemoteStatus::Offline);
        assert!(st.remote_nodes.is_empty());
        assert!(st.remote_handle.is_none());
        assert!(st.real_node().is_none());
        assert_eq!(st.account_label(), demo::ACCOUNT);
        assert_eq!(st.remote.status_text(), "未连接 · 当前为演示数据");

        st.remote.base_url = "http://127.0.0.1:8766/".to_owned();
        st.remote.password = "secret-in-memory".to_owned();
        st.handle_remote_event(RemoteEvent::Connected { user: user() });
        assert_eq!(st.remote.status, connected_status());
        assert!(st.remote.is_connected());
        assert!(st.remote.password.is_empty(), "连接成功后清空内存口令");
        assert!(st.server_connected);
        assert_eq!(st.server_url, "127.0.0.1:8766");
        assert_eq!(st.account_label(), "wire_admin · admin");
        assert_eq!(st.remote.status_text(), "已连接：wire_admin（admin）");
        assert!(st.toast.text().contains("wire_admin"));

        // 先把演示态的交互量弄乱，Data 到达后应被重置。
        st.selected_star = 7;
        st.batch = vec![0, 3, 5];
        st.walk_cursor = 4;
        st.star_query = "动量".to_owned();
        st.drag_box = Some((egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)));
        st.apply_remote_data(sample_data());
        assert_eq!(st.remote_nodes.len(), 3);
        assert_eq!(st.star_map.nodes.len(), 3);
        assert_eq!(st.star_map.edges.len(), 2);
        assert_eq!(st.star_map.nodes[0].label, "动量守恒定律");
        assert_eq!(st.selected_star, 2, "原 7 越界，夹到最大下标");
        assert_eq!(st.map_view.selected, Some(2));
        assert!(st.batch.is_empty());
        assert_eq!(st.walk_cursor, 0);
        assert!(st.star_query.is_empty());
        assert!(st.drag_box.is_none());
        assert!(st.remote.data.is_some());
        let d = st.remote.data.as_ref().unwrap();
        assert_eq!(d.notes.len(), 2);
        assert_eq!(remote::to_redo(d.echo_summary.as_ref()), Some(1));
        assert_eq!(remote::note_count_of(&d.notes, "kn_a"), 2);
        assert_eq!(remote::note_count_of(&d.notes, "kn_c"), 0);
        assert_eq!(st.current_remote_node_id().as_deref(), Some("kn_c"));
        let n = st.real_node().expect("real node");
        assert_eq!(n.name, "简谐运动");
        assert_eq!(n.common_mistakes, "误区一；误区二");
        assert_eq!(
            remote::relation_groups(&n.id, &d.edges, &st.remote_nodes),
            vec![("跨章 / 方法".to_owned(), vec!["动量守恒定律".to_owned()])]
        );

        // 再次 Data（刷新）：合法 selected_star 保持不变，乱值被清掉。
        st.selected_star = 1;
        st.star_query = "简谐".to_owned();
        st.apply_remote_data(sample_data());
        assert_eq!(st.selected_star, 1);
        assert_eq!(st.map_view.selected, Some(1));
        assert_eq!(st.current_remote_node_id().as_deref(), Some("kn_b"));
        assert!(st.star_query.is_empty());
        assert!(st.toast.text().contains("3 个知识节点"));
    }

    #[test]
    fn empty_nodes_keep_demo_starmap_and_nodes() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        let data = RemoteData {
            new_question_types: vec![serde_json::json!({"title": "自建新题型", "status": "draft"})],
            ..Default::default()
        };
        st.apply_remote_data(data);
        assert_eq!(st.star_map.nodes.len(), 18, "空节点保留演示星图");
        assert_eq!(st.selected_star, 0);
        assert!(st.remote_nodes.is_empty());
        assert!(st.real_node().is_none());
        assert_eq!(st.current_remote_node_id(), None);
        // 其它列表数据仍然保存（占位页可显示真实摘要）。
        assert_eq!(
            st.remote.data.as_ref().map(|d| d.new_question_types.len()),
            Some(1)
        );
        assert!(st.toast.text().contains("0 个知识节点"));

        // 之前有真实数据、刷新后变空：回到演示星图与演示节点。
        st.apply_remote_data(sample_data());
        assert_eq!(st.remote_nodes.len(), 3);
        st.selected_star = 2;
        st.apply_remote_data(RemoteData::default());
        assert!(st.remote_nodes.is_empty());
        assert_eq!(st.star_map.nodes.len(), 18);
        assert_eq!(st.selected_star, 0);
        assert_eq!(st.map_view.selected, Some(0));
        assert!(st.remote.data.is_some());
    }

    #[test]
    fn disconnected_event_restores_demo_and_offline_status() {
        let mut st = DesktopState::new();
        st.remote.base_url = "http://127.0.0.1:8766".to_owned();
        st.handle_remote_event(RemoteEvent::Connected { user: user() });
        st.apply_remote_data(sample_data());
        st.selected_star = 1;
        st.batch = vec![1, 2];
        st.walk_cursor = 3;
        st.star_query = "简谐".to_owned();
        st.handle_remote_event(RemoteEvent::Disconnected);
        assert_eq!(st.remote.status, RemoteStatus::Offline);
        assert!(st.remote.data.is_none());
        assert!(!st.remote.is_connected());
        assert!(!st.server_connected);
        assert!(st.remote_nodes.is_empty());
        assert_eq!(st.star_map.nodes.len(), 18);
        assert_eq!(st.selected_star, 0);
        assert_eq!(st.map_view.selected, Some(0));
        assert!(st.batch.is_empty());
        assert_eq!(st.walk_cursor, 0);
        assert!(st.star_query.is_empty());
        assert!(st.real_node().is_none());
        assert_eq!(st.account_label(), demo::ACCOUNT);
        assert!(st.toast.text().contains("已断开"));

        // disconnect_remote：没有 handle 也安全，立即回到演示并清掉内存口令。
        st.remote.password = "secret-in-memory".to_owned();
        st.disconnect_remote();
        assert_eq!(st.remote.status, RemoteStatus::Offline);
        assert!(st.remote.password.is_empty());
        assert_eq!(st.star_map.nodes.len(), 18);
    }

    #[test]
    fn error_event_sets_error_only_when_connecting() {
        let mut st = DesktopState::new();
        st.remote.status = RemoteStatus::Connecting;
        st.handle_remote_event(RemoteEvent::Error("连接被拒绝".to_owned()));
        assert_eq!(
            st.remote.status,
            RemoteStatus::Error("连接被拒绝".to_owned())
        );
        assert!(!st.server_connected);
        assert!(st.toast.text().contains("连接被拒绝"));
        assert!(st.remote.status_text().starts_with("连接失败："));

        // 已连接后的单次操作失败：保持 Connected，只 toast，不清真实数据。
        st.handle_remote_event(RemoteEvent::Connected { user: user() });
        st.apply_remote_data(sample_data());
        st.handle_remote_event(RemoteEvent::Error("写入失败".to_owned()));
        assert!(st.remote.is_connected());
        assert!(st.server_connected);
        assert!(st.toast.text().contains("写入失败"));
        assert_eq!(st.star_map.nodes.len(), 3);
        assert_eq!(st.remote_nodes.len(), 3);
    }

    #[test]
    fn notes_and_echo_events_refresh_remote_data() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(sample_data());
        st.handle_remote_event(RemoteEvent::Notes(vec![serde_json::json!({
            "title": "新笔记",
            "content": "刚写的一句",
            "updated_at": "2027-01-01T05:00:00Z",
            "status": "draft",
            "node_id": "kn_a"
        })]));
        let d = st.remote.data.as_ref().unwrap();
        assert_eq!(d.notes.len(), 1);
        assert_eq!(remote::parse_note(&d.notes[0]).title, "新笔记");
        assert!(st.toast.text().contains("笔记已刷新"));

        st.handle_remote_event(RemoteEvent::Echo {
            summary: Some(serde_json::json!({"to_redo": 4})),
            items: vec![serde_json::json!({"question_id": "q_9", "stage": 2, "status": "doing"})],
        });
        let d = st.remote.data.as_ref().unwrap();
        assert_eq!(remote::to_redo(d.echo_summary.as_ref()), Some(4));
        assert_eq!(d.echo_items.len(), 1);
        st.handle_remote_event(RemoteEvent::Info("已写入个人笔记".to_owned()));
        assert!(st.toast.text().contains("已写入个人笔记"));

        // 未连接（data 为 None）时 Notes / Echo 事件不 panic、不造数据。
        let mut off = DesktopState::new();
        off.handle_remote_event(RemoteEvent::Notes(vec![]));
        off.handle_remote_event(RemoteEvent::Echo {
            summary: None,
            items: vec![],
        });
        assert!(off.remote.data.is_none());
    }

    #[test]
    fn create_note_and_refresh_require_connection() {
        let mut st = DesktopState::new();
        st.create_remote_note("   ".to_owned());
        assert!(st.toast.text().contains("先写点内容"));
        st.create_remote_note("先选系统".to_owned());
        assert!(st.toast.text().contains("未连接服务端"));
        st.refresh_remote();
        assert!(st.toast.text().contains("未连接服务端"));
        assert_eq!(st.current_remote_node_id(), None);
        // Connected 但没有后台句柄（如纯状态测试）：给出明确提示而不 panic。
        st.handle_remote_event(RemoteEvent::Connected { user: user() });
        st.create_remote_note("先选系统".to_owned());
        assert!(st.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn env_overrides_remote_fields_and_autoconnect() {
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[
                ("Q1_DESKTOP_SCREEN", "settings"),
                ("Q1_REMOTE_URL", "http://127.0.0.1:1/"),
            ]),
        );
        assert_eq!(st.page, Page::Settings);
        assert_eq!(st.remote.base_url, "http://127.0.0.1:1/");
        assert_eq!(st.server_url, "127.0.0.1:1");
        assert_eq!(st.base_url, "http://127.0.0.1:1/");
        assert_eq!(
            st.remote.status,
            RemoteStatus::Offline,
            "只给 URL 不自动连接"
        );
        assert!(st.remote_handle.is_none());

        // 有 Q1_REMOTE_USER 即自动 connect_remote()（后台线程；本机回环 127.0.0.1:1 不可达，不出外网）。
        apply_env_overrides(
            &mut st,
            env(&[
                ("Q1_REMOTE_URL", "http://127.0.0.1:1/"),
                ("Q1_REMOTE_USER", " wire_admin "),
                ("Q1_REMOTE_PASS", "Wire-mobile-test-pass-1"),
            ]),
        );
        assert_eq!(st.remote.username, "wire_admin");
        assert_eq!(st.remote.password, "Wire-mobile-test-pass-1");
        assert!(!st.remote.register);
        assert!(st.remote_handle.is_some());
        assert!(st.remote.is_connecting());

        // Q1_REMOTE_REGISTER=1：自动发起连接（后台线程；本机回环 127.0.0.1:1 不可达，不出外网）。
        let mut st2 = DesktopState::new();
        apply_env_overrides(
            &mut st2,
            env(&[
                ("Q1_REMOTE_URL", "http://127.0.0.1:1"),
                ("Q1_REMOTE_USER", "wire_admin"),
                ("Q1_REMOTE_PASS", "p"),
                ("Q1_REMOTE_REGISTER", "1"),
                ("Q1_FREEZE", "1"),
            ]),
        );
        assert!(st2.remote.register);
        assert!(st2.remote_handle.is_some());
        assert!(
            st2.remote.is_connecting() || matches!(st2.remote.status, RemoteStatus::Error(_)),
            "自动连接后状态为 Connecting（或已被轮询到的 Error）"
        );
        assert!(st2.freeze);
        assert!(
            stagger_alpha(4, st2.screen_elapsed, false) >= 0.99,
            "freeze 下错峰淡入直接完成，卡片不会停在透明态"
        );
        let t = st2.time;
        st2.tick(0.016);
        assert_eq!(st2.time, t, "freeze 下 tick 不推进时间");
        assert!(!st2.wants_repaint(), "freeze 下不请求持续重绘");
    }
}
