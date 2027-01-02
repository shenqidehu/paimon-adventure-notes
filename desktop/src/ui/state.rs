//! 桌面端应用状态：路由、动画量、各页交互状态与演示动作（全部可单测）。
//!
//! 所有动效量都是 `Animated01`（时间驱动、`reduce_motion` 下直接到位）；
//! 状态迁移全部走本文件的方法，页面层只读取状态并调用动作。

use q1_core::{AiConfig, AiMessage};
use q1_ui::copy;
use q1_ui::motion::{Animated01, Toast, ease_out_cubic, lerp};
use q1_ui::starmap::{StarMap, StarMapView};

use crate::ui::demo;
use crate::ui::demo_p12;
use crate::ui::remote::{self, RemoteData, RemoteEvent, RemoteState, RemoteStatus};
use crate::ui::views;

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
#[allow(dead_code)]
pub const INNER_X1: f32 = LOGICAL_W - PAD;
/// 主内容区可用宽度（逻辑）。
#[allow(dead_code)]
pub const INNER_W: f32 = INNER_X1 - INNER_X0;

/// 导航项高度（20 项 4 组：72 + 4×20 + 20×32 = 792 < 814 底部状态线）。
pub const NAV_ITEM_H: f32 = 32.0;
/// 导航分组标题高度。
pub const NAV_GROUP_H: f32 = 20.0;
/// 导航列表起始 y。
pub const NAV_TOP: f32 = 72.0;

/// 桌面端页面（21 个：P0 8 个 + 设置 + P1/P2 电脑页 D-09～D-18 + 2 个手机端对应占位）。
///
/// D-18 全屏做题区（[`Page::Exam`]）不在侧栏导航里，从批阅台进入 / Esc 退出。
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
    /// D-13 万卷库 · 题型卡。
    Library,
    /// D-17 卷轴工坊 · 选题单与四阶矩阵。
    Workshop,
    /// 回响（占位）。
    Echo,
    /// 我的行囊（占位）。
    Bag,
    /// D-09 出处簿 / 出处签。
    Sources,
    /// D-15 任务队列。
    Jobs,
    /// D-10 教学路径配置。
    TeachingPaths,
    /// D-11 知识库管理。
    KnowledgeAdmin,
    /// D-12 题库管理。
    QuestionsAdmin,
    /// D-14 账户与角色。
    Accounts,
    /// D-16 备份与恢复。
    Backups,
    /// D-18 全屏做题区（无侧栏 / 顶栏 / 状态行）。
    Exam,
}

impl Page {
    /// 是否 P0 生产页（D-01～D-08）。
    #[allow(dead_code)]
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

    /// 是否占位页（仅手机端对应的 Echo / Bag 两个桌面占位；P1/P2 电脑页已落地）。
    pub fn is_placeholder(self) -> bool {
        matches!(self, Page::Echo | Page::Bag)
    }

    /// 页面标题与副标题（顶栏 / 占位页共用；21 页全部有）。
    pub fn page_copy(self) -> (&'static str, &'static str) {
        match self {
            Page::Control => ("控制中心", "总览 · 待办摘要 · 能力清单"),
            Page::StarMap => ("知识星图", "星图 / 知识树 · 节点详情"),
            Page::Notes => ("电脑端笔记页", "左页总库只读 · 右页个人笔记可写"),
            Page::Paimon => (
                "电脑端笔记页 · 问派蒙",
                "右侧常驻栏 380px · 可收成 44px 窄条",
            ),
            Page::Upload => ("数据上传 / 导入", "上传区 · 导入包 · 批次三层"),
            Page::Proofread => ("录入校对工位", "bat_1a2b · 第 2 页 · 条目 2"),
            Page::Review => ("把关台审核", "待审列表 + 决定面板"),
            Page::Grading => ("批阅台", "答卷 · 自编第 1 章 · 第 2 题"),
            Page::Settings => ("设置", "界面偏好、连接与诊断 · 不写盘、不上传"),
            Page::Library => ("万卷库 · 题型卡", "卡片表格 · 七段详情 · 按思考方式聚类"),
            Page::Workshop => (
                "卷轴工坊 · 选题单与四阶矩阵",
                "选题单清单 · 四阶重做矩阵 · 组卷只读",
            ),
            Page::Echo => ("回响", "个人题库 · 四阶重做 · 错因复盘"),
            Page::Bag => ("我的行囊", "成就 · 连续专注 · 收集星卡"),
            Page::Sources => ("出处簿 · 出处签", "出处列表 · 详情 · 核验记录只追加"),
            Page::Jobs => ("任务队列", "JobWorker · 失败重试 · 取消"),
            Page::TeachingPaths => ("教学路径配置", "册次规则 · 节点覆盖 · 本地预览 · apply"),
            Page::KnowledgeAdmin => ("知识库管理", "节点列表 · 详情编辑 · 关系与级联口径"),
            Page::QuestionsAdmin => ("题库管理", "题目列表 · 详情 · 变式父题链 · 严格子模型"),
            Page::Accounts => ("账户与角色", "当前登录 · 账号列表 · 权限说明"),
            Page::Backups => (
                "备份与恢复",
                "备份列表 · 校验 / 演练 · HTTP 受控恢复 + 本机 CLI",
            ),
            Page::Exam => ("全屏做题区", "无侧栏 · 无顶栏 · 760 做题列 · Tab 计时侧栏"),
        }
    }

    /// 占位页标题与副标题（非占位页返回 `None`）。
    pub fn placeholder_copy(self) -> Option<(&'static str, &'static str)> {
        match self {
            Page::Echo => Some(("回响", "个人题库 · 四阶重做 · 错因复盘")),
            Page::Bag => Some(("我的行囊", "成就 · 连续专注 · 收集星卡")),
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
        "d09" | "sources" | "source" => Some(Page::Sources),
        "d10" | "teaching" | "teaching-paths" | "paths" => Some(Page::TeachingPaths),
        "d11" | "knowledge" | "knowledge-admin" => Some(Page::KnowledgeAdmin),
        "d12" | "questions" | "questions-admin" => Some(Page::QuestionsAdmin),
        "d13" | "library" | "question-types" => Some(Page::Library),
        "d14" | "accounts" | "account" | "roles" => Some(Page::Accounts),
        "d15" | "jobs" => Some(Page::Jobs),
        "d16" | "backups" | "backup" => Some(Page::Backups),
        "d17" | "workshop" | "sheets" => Some(Page::Workshop),
        "d18" | "exam" | "focus" => Some(Page::Exam),
        "echo" => Some(Page::Echo),
        "bag" => Some(Page::Bag),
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

/// D-04 问派蒙的本地 AI 配置与最近一次结果（**仅内存**：API Key 掩码输入、Debug 脱敏、不落盘）。
#[derive(Default)]
pub struct AiForm {
    /// 接口根地址（OpenAI 兼容；`https://host/v1` 或完整 `…/chat/completions`）。
    pub base_url: String,
    /// 模型名。
    pub model: String,
    /// API Key（可为空 = 本机免鉴权服务）。
    pub api_key: String,
    /// 当前生效配置（None = 未配置）。
    pub config: Option<AiConfig>,
    /// 是否展开配置面板。
    pub show_config: bool,
    /// 是否有 AI 请求在途。
    pub pending: bool,
    /// 最近一次真实回复：(文本, 模型名)。
    pub reply: Option<(String, String)>,
    /// 最近一次失败（脱敏）。
    pub error: Option<String>,
    /// 云端接口出网提示是否已确认。
    pub cloud_ack: bool,
    /// 已确认出网的接口地址（地址变化后需重新确认）。
    pub ack_base_url: String,
    /// 是否正在等待用户确认向云端接口发送。
    pub confirm_cloud: bool,
    /// 最近一次真实提问（失败后重试用）。
    pub last_question: String,
}

impl std::fmt::Debug for AiForm {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("AiForm")
            .field("base_url", &self.base_url)
            .field("model", &self.model)
            .field(
                "api_key",
                &if self.api_key.is_empty() {
                    "<empty>"
                } else {
                    "<redacted>"
                },
            )
            .field("configured", &self.config.is_some())
            .field("pending", &self.pending)
            .field("has_reply", &self.reply.is_some())
            .field("error", &self.error)
            .finish()
    }
}

impl AiForm {
    /// 是否已配置可用接口。
    pub fn is_configured(&self) -> bool {
        self.config.is_some()
    }

    /// 当前配置是否为本机 / 局域网地址。
    pub fn is_local(&self) -> bool {
        self.config
            .as_ref()
            .is_some_and(|c| remote::is_local_ai_endpoint(c.base_url()))
    }

    /// 本次发送是否需要先向用户确认"出网"（云端接口首次 / 切换地址后）。
    pub fn needs_cloud_ack(&self) -> bool {
        match &self.config {
            Some(c) => {
                !remote::is_local_ai_endpoint(c.base_url())
                    && !(self.cloud_ack && self.ack_base_url == c.base_url())
            }
            None => false,
        }
    }

    /// 保存表单为生效配置：校验失败返回脱敏错误，旧配置保持不变。
    ///
    /// 接口地址变化（切到另一个云端 / 本地地址）会清掉先前的出网确认。
    pub fn save(&mut self) -> Result<(), String> {
        match AiConfig::new(
            self.base_url.as_str(),
            self.model.as_str(),
            self.api_key.as_str(),
        ) {
            Ok(c) => {
                let base = c.base_url().to_owned();
                let same_endpoint = self
                    .config
                    .as_ref()
                    .is_some_and(|old| old.base_url() == base);
                if !same_endpoint {
                    self.cloud_ack = false;
                    self.ack_base_url.clear();
                }
                self.base_url = base;
                self.config = Some(c);
                self.reply = None;
                self.error = None;
                self.confirm_cloud = false;
                Ok(())
            }
            Err(e) => Err(e.to_string()),
        }
    }

    /// 清空配置与全部 AI 结果（只清内存；API Key 一并清掉）。
    pub fn clear(&mut self) {
        self.config = None;
        self.api_key.clear();
        self.reply = None;
        self.error = None;
        self.cloud_ack = false;
        self.ack_base_url.clear();
        self.confirm_cloud = false;
        self.last_question.clear();
        self.pending = false;
    }
}

/// D-08 采分点（名称与满分）。
pub struct GradingPoint {
    /// 采分点名称。
    pub name: &'static str,
    /// 满分。
    pub max: u8,
}

// ==========================================================================
// P1/P2 电脑页（D-09～D-18）子状态
// ==========================================================================

/// 通用服务端列表状态：`items` 为服务端原始 `Value`（页面用 `views::parse_*` 解析）；
/// `loaded/loading/busy/error` 用于防重复请求与失败提示；`detail_key` 记录已发详情请求的对象 ID。
#[derive(Clone, Debug, Default)]
pub struct P12List {
    /// 列表原始项。
    pub items: Vec<serde_json::Value>,
    /// 是否已成功加载过（真实模式）。
    pub loaded: bool,
    /// 列表请求在途。
    pub loading: bool,
    /// 选中下标。
    pub selected: usize,
    /// 详情缓存（服务端返回的最新对象）。
    pub detail: Option<serde_json::Value>,
    /// 已发详情请求（或已接受）的对象 ID。
    pub detail_key: String,
    /// 写操作在途 / 详情在途。
    pub busy: bool,
    /// 最近一次列表错误（脱敏）。
    pub error: Option<String>,
}

impl P12List {
    /// 第 `idx` 项的 `id`（缺失为空串）。
    pub fn id_at(&self, idx: usize) -> String {
        self.items
            .get(idx)
            .and_then(|v| v.get("id"))
            .and_then(serde_json::Value::as_str)
            .unwrap_or("")
            .to_owned()
    }
}

/// D-09 出处簿状态。
#[derive(Clone, Debug, Default)]
pub struct SourcesUi {
    /// 列表 + 选中 + 详情。
    pub list: P12List,
    /// 等级筛选（0 全部 / 1 A / 2 B / 3 C）。
    pub level: usize,
    /// 范围筛选（0 全部 / 1 个人库 / 2 总库）。
    pub scope: usize,
    /// 追加核验：方式下标（0 独立验算 / 1 教材对照 / 2 人工复核）。
    pub ver_method: usize,
    /// 追加核验：结果下标（0 通过 / 1 不通过）。
    pub ver_result: usize,
    /// 追加核验：备注输入。
    pub ver_note: String,
    /// 编辑态。
    pub editing: bool,
    /// 编辑：名称。
    pub edit_name: String,
    /// 编辑：版本。
    pub edit_version: String,
    /// 编辑：许可备注。
    pub edit_license: String,
    /// 删除确认弹窗。
    pub confirm_delete: bool,
    // ---- 新建出处（POST /sources）----
    /// 新建模态是否打开。
    pub new_open: bool,
    /// 新建：名称。
    pub new_name: String,
    /// 新建：等级（A/B/C）。
    pub new_level: String,
    /// 新建：来源类型（枚举值）。
    pub new_type: String,
    /// 新建：使用范围（local_only/personal）。
    pub new_scope: String,
    /// 新建：版本（可空）。
    pub new_version: String,
    /// 新建：许可备注（可空）。
    pub new_license: String,
    /// 新建：录入人（默认当前登录账号）。
    pub new_entered_by: String,
    /// 新建：定位·页码（可空）。
    pub new_page: String,
    /// 新建：定位·章节（可空）。
    pub new_chapter: String,
    /// 新建：定位·题号（可空）。
    pub new_question_no: String,
    /// 新建：定位·备注（可空）。
    pub new_loc_note: String,
    /// 新建：URL（可空）。
    pub new_url: String,
}

/// D-10 教学路径配置状态。
#[derive(Clone, Debug, Default)]
pub struct TeachingUi {
    /// 配置列表。
    pub list: P12List,
    /// 真实模式下的节点名映射（node_id → name），用于把覆盖项显示成节点名。
    pub node_names: Vec<(String, String)>,
    /// 本地预览（`apply-preview` 结果）；演示态为演示预览。
    pub preview: Option<views::PreviewView>,
    /// 预览失败原因。
    pub preview_error: Option<String>,
    /// 预览在途。
    pub preview_busy: bool,
    /// 已预览的配置 ID。
    pub previewed_id: String,
    /// `apply` 结果。
    pub applied: Option<views::AppliedView>,
    /// `apply` 失败原因。
    pub apply_error: Option<String>,
    /// `apply` 在途。
    pub apply_busy: bool,
    // ---- 新建 / 编辑 / 删除（POST / PATCH / DELETE /teaching-paths）----
    /// 新建模态。
    pub new_open: bool,
    /// 新建：名称。
    pub new_name: String,
    /// 新建：学科（physics/math）。
    pub new_subject: String,
    /// 新建：说明（可空）。
    pub new_description: String,
    /// 编辑模态。
    pub edit_open: bool,
    /// 编辑：名称。
    pub edit_name: String,
    /// 编辑：说明。
    pub edit_description: String,
    /// 编辑：册次规则文本（每行 `册次|路径|备注`）。
    pub edit_rules: String,
    /// 编辑：节点覆盖文本（每行 `node_id|路径|备注`）。
    pub edit_overrides: String,
    /// 编辑表单已载入的键（`id#version`）。
    pub edit_key: String,
    /// 删除确认弹窗。
    pub confirm_delete: bool,
}

/// D-11 知识库管理状态。
#[derive(Clone, Debug, Default)]
pub struct KnowledgeUi {
    /// 列表选中下标（列表来自 `RemoteData.nodes`，离线为演示节点）。
    pub selected: usize,
    /// 写操作在途。
    pub busy: bool,
    /// 编辑表单：名称。
    pub edit_name: String,
    /// 编辑表单：节点类型。
    pub edit_type: String,
    /// 编辑表单：学科。
    pub edit_subject: String,
    /// 编辑表单：学段。
    pub edit_stage: String,
    /// 编辑表单：教学路径。
    pub edit_path: String,
    /// 编辑表单：简介 / 备注。
    pub edit_note: String,
    /// 编辑表单已载入的键（`id#version`）；不同则从选中节点重填。
    pub edit_key: String,
    /// 删除确认弹窗。
    pub confirm_delete: bool,
    /// 删除确认输入（需输入节点名称）。
    pub delete_input: String,
    /// 添加关系：关系类型下标（6 类）。
    pub edge_relation: usize,
    /// 添加关系：目标节点下标。
    pub edge_to: usize,
    /// 关注节点筛选（0 全部 / 1 仅根节点）。
    pub only_root: bool,
    /// 学科筛选（0 全部 / 1 物理 / 2 数学）。
    pub subject_filter: usize,
    /// 教学路径筛选（0 全部 / 1 在学 / 2 跳过 / 3 待补）。
    pub path_filter: usize,
    // ---- 新建 / 父节点编辑 / 父节点选择（POST / PATCH /knowledge-nodes）----
    /// 新建节点模态。
    pub new_open: bool,
    /// 新建：名称。
    pub new_name: String,
    /// 新建：节点类型。
    pub new_type: String,
    /// 新建：学科。
    pub new_subject: String,
    /// 新建：学段。
    pub new_stage: String,
    /// 新建：教学路径。
    pub new_path: String,
    /// 新建：父节点 ID（空 = 根节点）。
    pub new_parent: String,
    /// 新建：简介 / 备注。
    pub new_note: String,
    /// 编辑：父节点 ID（空 = 根节点）。
    pub edit_parent: String,
    /// 父节点选择面板。
    pub pick_parent: bool,
}

/// D-12 题库管理状态。
#[derive(Clone, Debug, Default)]
pub struct QuestionsUi {
    /// 列表（来自 `RemoteData.questions`，最多 50 条）+ 选中 + 详情。
    pub list: P12List,
    /// 题型筛选（0 全部 / 1 选择 / 2 填空 / 3 解答 / 4 实验）。
    pub form_filter: usize,
    /// 难度筛选（0 全部 / 1 基础 / 2 中档 / 3 压轴 / 4 强基 / 5 拓展）。
    pub difficulty_filter: usize,
    /// 内容重复 409 演示弹窗（效果图关键状态 `desktop-d12-duplicate`；
    /// 真实模式由服务端 409 `QUESTION_DUPLICATE` 触发；离线由关键态开关打开）。
    pub duplicate: bool,
    // ---- 新建 / 编辑（POST / PATCH /questions）----
    /// 新建题目模态。
    pub new_open: bool,
    /// 新建：学科。
    pub new_subject: String,
    /// 新建：题型。
    pub new_form: String,
    /// 新建：难度。
    pub new_difficulty: String,
    /// 新建：题干。
    pub new_stem: String,
    /// 新建：答案。
    pub new_answer: String,
    /// 新建：解析（每行一步）。
    pub new_analysis: String,
    /// 新建：知识点（逗号 / 顿号分隔）。
    pub new_knowledge: String,
    /// 详情编辑态。
    pub editing: bool,
    /// 编辑：题干。
    pub edit_stem: String,
    /// 编辑：答案。
    pub edit_answer: String,
    /// 编辑：解析（每行一步）。
    pub edit_analysis: String,
    /// 编辑：题型。
    pub edit_form: String,
    /// 编辑：难度。
    pub edit_difficulty: String,
    /// 编辑：知识点（逗号 / 顿号分隔）。
    pub edit_knowledge: String,
}

/// D-13 万卷库 · 题型卡状态。
#[derive(Clone, Debug, Default)]
pub struct LibraryUi {
    /// 列表 + 选中 + 详情。
    pub list: P12List,
    /// 索引维度（0 按知识点 / 1 按思考方式）。
    pub index_by: usize,
    /// 状态筛选（0 全部 / 1 已通过 / 2 待审 / 3 草稿）。
    pub status_filter: usize,
    /// 难度筛选（0 全部 / 1 基础 / 2 中档）。
    pub difficulty_filter: usize,
    /// 搜索词（题型名 / 知识点 / 思考方式，本地过滤）。
    pub query: String,
    // ---- 新建 / 编辑题型卡 / 加入选题单 ----
    /// 新建题型卡模态。
    pub new_open: bool,
    /// 新建：名称。
    pub new_name: String,
    /// 新建：学科。
    pub new_subject: String,
    /// 新建：考频。
    pub new_freq: String,
    /// 新建：难度下限。
    pub new_dmin: String,
    /// 新建：难度上限。
    pub new_dmax: String,
    /// 新建：知识点（逗号分隔）。
    pub new_knowledge: String,
    /// 新建：思考方式（逗号分隔）。
    pub new_methods: String,
    /// 新建：题眼信号（逗号分隔）。
    pub new_signals: String,
    /// 新建：相似点·题干结构。
    pub new_sim_stem: String,
    /// 新建：相似点·已知 / 设问。
    pub new_sim_known: String,
    /// 新建：相似点·关键条件。
    pub new_sim_cond: String,
    /// 新建：相似点·设问方式。
    pub new_sim_style: String,
    /// 新建：共同陷阱（逗号分隔）。
    pub new_traps: String,
    /// 新建：常见错误（逗号分隔）。
    pub new_mistakes: String,
    /// 新建：规范要求（逗号分隔）。
    pub new_norms: String,
    /// 编辑题型卡态。
    pub editing: bool,
    /// 编辑：名称。
    pub edit_name: String,
    /// 编辑：知识点。
    pub edit_knowledge: String,
    /// 编辑：思考方式。
    pub edit_methods: String,
    /// 编辑：题眼信号。
    pub edit_signals: String,
    /// 编辑：考频。
    pub edit_freq: String,
    /// 加入选题单模态。
    pub pick_sheet: bool,
    /// 加入选题单：所选典型例题下标。
    pub pick_question: usize,
    /// 加入选题单：所选选题单下标。
    pub pick_target: usize,
}

/// D-15 任务队列状态。
#[derive(Clone, Debug, Default)]
pub struct JobsUi {
    /// 列表（来自 `RemoteData.jobs` / `LoadJobs`）+ 选中。
    pub list: P12List,
    /// 状态筛选（None = 全部）。
    pub status_filter: Option<usize>,
    /// 类型筛选（None = 全部）。
    pub type_filter: Option<String>,
    // ---- 新建任务（POST /jobs）----
    /// 新建任务模态。
    pub new_open: bool,
    /// 新建：任务类型。
    pub new_type: String,
    /// 新建：幂等键（可空）。
    pub new_idempotency: String,
    /// 新建：payload_ref（可空）。
    pub new_payload_ref: String,
}

/// D-16 备份与恢复状态。
#[derive(Clone, Debug, Default)]
pub struct BackupsUi {
    /// 列表 + 选中。
    pub list: P12List,
    /// 本次会话内 `verify` 结果（备份 ID → valid）。
    pub verify: std::collections::HashMap<String, bool>,
    /// 当前账号无备份权限（非 admin → 403）。
    pub forbidden: bool,
    /// 受控恢复目标文件名输入（空 = 服务端默认名）。
    pub target_name: String,
    /// 最近一次备份操作结果：(ok, message)。
    pub last_action: Option<(bool, String)>,
    /// 最近一次受控恢复完成的目标名（展示在「最近记录」）。
    pub restored: Option<String>,
}

/// D-17 卷轴工坊状态。
#[derive(Clone, Debug, Default)]
pub struct WorkshopUi {
    /// 选题单列表 + 选中 + 详情（`GET /selection-sheets/{id}` 含条目）。
    pub list: P12List,
    /// 四阶矩阵已选格 `(错题行, 阶 0..3)`（本地概念扩展）。
    pub selected_cells: Vec<(usize, usize)>,
    /// 单格抽屉 `(错题行, 阶 0..3)`。
    pub drawer: Option<(usize, usize)>,
    /// 演示选择已初始化（默认 5 格）。
    pub seeded: bool,
    /// `assemble` 组卷结果。
    pub assemble: Option<views::AssembleView>,
    /// `assemble` 失败原因。
    pub assemble_error: Option<String>,
    // ---- 加入 / 移除条目（POST / DELETE /selection-sheets/{id}/items）----
    /// 从题库加入模态。
    pub add_open: bool,
    /// 加入：所选题目下标。
    pub add_pick: usize,
    /// 加入：插入位置 order（留空 = 追加末尾）。
    pub add_order: String,
    // ---- A4 预览（POST /print/preview）----
    /// A4 预览在途。
    pub print_busy: bool,
    /// A4 预览结果。
    pub print_preview: Option<views::PrintPreviewView>,
    /// A4 预览失败原因。
    pub print_error: Option<String>,
}

/// D-18 一条作答。
#[derive(Clone, Debug, Default)]
pub struct ExamAnswerState {
    /// 题目 ID。
    pub question_id: String,
    /// 作答文本。
    pub answer: String,
    /// 是否已提交（服务端已收）。
    pub submitted: bool,
    /// 自动判分（None = 未判 / 主观题）。
    pub is_correct: Option<bool>,
}

/// D-18 全屏做题区状态。
#[derive(Clone, Debug, Default)]
pub struct ExamUi {
    /// 是否已开始（有题可做）。
    pub active: bool,
    /// 是否真实练习会话（`POST /practice/sessions`）。
    pub real: bool,
    /// 是否演示题（离线降级 / 不足 5 题回退）。
    pub demo: bool,
    /// 会话 ID。
    pub session_id: String,
    /// 标题。
    pub title: String,
    /// 题目（真实 `PracticeQuestionOut` 或演示题）。
    pub questions: Vec<views::ExamQuestionView>,
    /// 作答记录（按题目 ID）。
    pub answers: Vec<ExamAnswerState>,
    /// 当前题下标（0 起）。
    pub index: usize,
    /// 当前题草稿（切题时保存）。
    pub draft: String,
    /// 每题是否标记存疑。
    pub marked: Vec<bool>,
    /// 交卷确认弹窗。
    pub confirm: bool,
    /// 交卷在途。
    pub finishing: bool,
    /// 创建 / 读取会话在途。
    pub loading: bool,
    /// 交卷汇总（Some 时显示成绩页）。
    pub summary: Option<views::ExamSummaryView>,
    /// 已用秒数。
    pub elapsed: f32,
    /// 最近一次错误（脱敏；回退演示题时显示原因）。
    pub error: Option<String>,
    /// 右侧计时侧栏是否展开。
    pub side_open: bool,
    /// 退出确认弹窗（有进行中会话时退出先提示保留 / 继续）。
    pub exit_confirm: bool,
}

/// D-14 账户与角色状态（管理员账号列表）。
#[derive(Clone, Debug, Default)]
pub struct AccountsUi {
    /// 真实账号列表（`GET /admin/users`）。
    pub list: P12List,
    /// 服务端总数。
    pub total: u32,
    /// 当前账号不是管理员（403 FORBIDDEN）。
    pub forbidden: bool,
    /// 是否已成功加载过真实账号列表。
    pub loaded: bool,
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
    /// 问派蒙本地 AI 配置与最近一次结果（仅内存）。
    pub ai: AiForm,
    /// D-07 真实待审：选中对象详情（None = 未加载 / 不可用）。
    pub review_detail: Option<serde_json::Value>,
    /// D-07 真实待审：选中对象的审计时间线。
    pub review_audit: Vec<serde_json::Value>,
    /// D-07 真实待审：详情对应的 `target_type/target_id`。
    pub review_detail_key: String,
    /// 真实审核请求在途（决定 / 下架）。
    pub review_busy: bool,
    /// D-06 真实条目下标（`ingest_detail.items`）。
    pub real_item_idx: usize,
    /// D-05 新建批次标题输入。
    pub batch_title_input: String,
    /// D-05 真实批次选中下标（`ingest_batches`）。
    pub batch_selected: usize,
    /// D-08 真实选题下标（`questions`）。
    pub grading_question_idx: usize,
    /// D-08 真实答卷文本输入。
    pub grading_text: String,
    /// D-08 当前批阅会话详情（由 `Grading` 事件更新）。
    pub grading_detail: Option<serde_json::Value>,
    /// D-08 真实批阅请求在途。
    pub grading_busy: bool,
    /// D-05 上传图片的本地路径（或「使用示例图」填入的仓库内置自建示例图路径）。
    pub upload_path: String,
    /// D-05 上传资产 + 建页 + 识别在途。
    pub upload_busy: bool,
    /// D-06 保存校对 / 提交审核在途。
    pub proof_busy: bool,
    /// 当前选中批次的 ID（全量刷新后据此恢复选中批次与详情，不让 Data 打回第一个批次）。
    pub active_batch_id: String,
    /// 验收截图辅助：冻结时间推进（仍轮询后台连接事件；不用于生产交互）。
    pub freeze: bool,
    // ---- 显示与缩放（2027-01-01 PC 实测反馈：多分辨率 / 高 DPI）----
    /// 全屏（F11 切换）。
    pub fullscreen: bool,
    /// 首帧自适应窗口：是否已应用（或无需应用）。
    pub initial_fit_done: bool,
    /// 窗口逻辑尺寸与系统 DPI（每帧由 `DesktopUi::frame` 写入，设置页展示）。
    pub diag_size: (f32, f32),
    /// 系统缩放因子（egui pixels_per_point）。
    pub diag_ppp: f32,
    // ---- 本地数据自动接入（2027-01-01 PC 实测反馈）----
    /// 本地数据来源标签（自动接入时显示；None = 未自动接入，走演示或手动登录）。
    pub auto_local_note: Option<String>,
    /// 正在尝试「演示库自动登录」：失败（如本机是真实本地库）回到需登录状态，不显示为连接错误。
    pub auto_login: bool,
    // ---- P1/P2 电脑页（D-09～D-18）----
    /// D-09 出处簿。
    pub sources: SourcesUi,
    /// D-10 教学路径配置。
    pub teaching: TeachingUi,
    /// D-11 知识库管理。
    pub knowledge: KnowledgeUi,
    /// D-12 题库管理。
    pub questions_admin: QuestionsUi,
    /// D-13 万卷库 · 题型卡。
    pub library: LibraryUi,
    /// D-15 任务队列。
    pub jobs_admin: JobsUi,
    /// D-16 备份与恢复。
    pub backups_admin: BackupsUi,
    /// D-17 卷轴工坊。
    pub workshop_admin: WorkshopUi,
    /// D-18 全屏做题区。
    pub exam: ExamUi,
    /// D-14 账户与角色。
    pub accounts: AccountsUi,
    /// D-18 退出时保留的练习会话（session_id, title）；再次进入时恢复读取。
    pub exam_resume: Option<(String, String)>,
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
            ai: AiForm::default(),
            review_detail: None,
            review_audit: Vec::new(),
            review_detail_key: String::new(),
            review_busy: false,
            real_item_idx: 0,
            batch_title_input: String::new(),
            batch_selected: 0,
            grading_question_idx: 0,
            grading_text: demo::OCR_LINES.join("\n"),
            grading_detail: None,
            grading_busy: false,
            upload_path: String::new(),
            upload_busy: false,
            proof_busy: false,
            active_batch_id: String::new(),
            freeze: false,
            fullscreen: false,
            initial_fit_done: false,
            diag_size: (0.0, 0.0),
            diag_ppp: 1.0,
            auto_local_note: None,
            auto_login: false,
            sources: SourcesUi::default(),
            teaching: TeachingUi::default(),
            knowledge: KnowledgeUi::default(),
            questions_admin: QuestionsUi {
                list: P12List {
                    selected: 4,
                    ..Default::default()
                },
                ..Default::default()
            },
            library: LibraryUi::default(),
            jobs_admin: JobsUi::default(),
            backups_admin: BackupsUi::default(),
            workshop_admin: WorkshopUi::default(),
            exam: ExamUi::default(),
            accounts: AccountsUi::default(),
            exam_resume: None,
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
        // P1/P2：进入页面时按需拉一次数据（已连接时）；D-18 进入即开始练习会话或演示题。
        if page == Page::Exam {
            self.begin_exam();
        } else {
            self.ensure_page_data(page);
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
        // D-18 全屏做题区：进行中计时（交卷后 / 创建会话中停表）。
        if self.page == Page::Exam
            && self.exam.active
            && !self.exam.loading
            && !self.exam.finishing
            && self.exam.summary.is_none()
        {
            self.exam.elapsed += dt;
        }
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
        // D-18 计时进行中：每帧刷新计时 / 进度条。
        if self.page == Page::Exam && self.exam.active && self.exam.summary.is_none() {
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
            self.toast.show("搜索 · 输入关键词后回车");
        } else {
            self.toast.show(format!("搜索「{q}」"));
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
            "顺着连线走一遍：{}",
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
        self.toast.show("已保留草稿 · 未应用");
    }

    /// 提交把关台（总库改动唯一出口）；未连接服务端时拒绝。
    pub fn submit_to_review(&mut self) {
        if !self.server_connected {
            self.toast.show("未连接服务端，暂不能提交总库改动；只读");
        } else {
            self.toast.show("已提交把关台 · 待另一位管理员决定");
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

    /// 发送问派蒙：已配置本地 AI 接口时走真实后台请求；未配置时保持原演示行为。
    pub fn send_paimon(&mut self) {
        if !self.ai.is_configured() {
            // 未配置真实接口：沿用演示态（`ai_connected` 为演示开关）。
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
                self.toast
                    .show("已发送 · 仅发送所选上下文；配置 AI 后可得到真实回答");
            }
            return;
        }
        if self.ai.pending {
            self.toast.show("AI 正在思考，稍候…");
            return;
        }
        let question = self.paimon_input.trim().to_owned();
        if question.is_empty() {
            self.toast.show("先输入问题或选中一段文字");
            return;
        }
        self.paimon_input.clear();
        self.ai.last_question = question;
        self.ai.error = None;
        self.ai.reply = None;
        if self.ai.needs_cloud_ack() {
            // 云端接口首次 / 切换地址：先提示出网，确认后才发送。
            self.ai.confirm_cloud = true;
            self.toast.show("云端接口：确认后才发送问题与所选上下文");
            return;
        }
        self.dispatch_ai();
    }

    /// 建议动作：未配置 AI 时保持演示提示；已配置时提示需用户确认后才写入。
    pub fn paimon_action(&mut self, label: &str) {
        if !self.ai_connected && !self.ai.is_configured() {
            self.toast.show(copy::AI_DISCONNECTED);
        } else if self.ai.is_configured() {
            self.toast.show(format!(
                "「{label}」为 AI 建议入口 · 真实 AI 修改需你确认后才写入个人数据"
            ));
        } else {
            self.toast
                .show(format!("已生成「{label}」草稿 · 写入个人笔记前需确认"));
        }
    }

    /// 写入个人笔记（AI 只改个人数据）。
    pub fn write_personal_note(&mut self) {
        self.toast.show("已写入个人笔记 · 可撤销");
    }

    // ---------------- D-05 ----------------

    /// 正式导入（演示）。导入失败回滚态下不产生数据。
    pub fn import_formal(&mut self) {
        if self.import_rollback {
            self.toast.show("导入失败 · 事务已回滚，请修复后重试");
        } else {
            self.import_done = true;
            self.toast.show("已正式导入：新增 2 题 · 更新 1 题");
        }
    }

    /// 重跑 dry-run（演示）。
    pub fn rerun_dry_run(&mut self) {
        self.toast
            .show("已重跑 dry-run：将新增 2 题 · 更新 1 题 · 冲突 0");
    }

    /// --rehash 重算旧口径内容哈希（演示）。
    pub fn rehash(&mut self) {
        self.rehash_done = true;
        self.toast.show("已 --rehash 重算内容哈希");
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
        self.toast.show("已重试第 3 页 · 识别成功");
    }

    /// 选文件（演示）：白名单外的类型在选文件时就被拦下。
    pub fn pick_files(&mut self) {
        self.toast
            .show("已选择 3 个文件：2 个受理、1 个被白名单拦下");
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
                self.toast.show("已保存校对 · version 2");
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
                self.toast.show("已丢弃条目 · 不可改不可提交");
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
        self.toast.show("已提交审核 · pending_review · 条目锁定");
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

    /// 确认弹窗里的决定：真实连接时提交 `POST /reviews/{type}/{id}/decide`；否则走演示状态机。
    pub fn confirm_decision(&mut self) {
        let Some(modal) = self.modal.take() else {
            return;
        };
        let d = modal.decision;
        if self.remote.is_ready() {
            self.modal_anim.set_target(0.0);
            if self.reduce_motion {
                self.modal_anim.update_or_snap(0.0, true);
            }
            let Some(row) = self.selected_real_review() else {
                self.toast.show("没有选中的待审对象，请刷新");
                return;
            };
            if self.review_busy {
                self.toast.show("上一次审核请求还在途中…");
                return;
            }
            let Some(h) = self.remote_handle.as_ref() else {
                self.toast.show("未连接服务端");
                return;
            };
            let sent = h.send(remote::RemoteCommand::DecideReview {
                target_type: row.target_type.clone(),
                target_id: row.target_id.clone(),
                decision: d.resulting_status().to_owned(),
                comment: self.review_comment.clone(),
            });
            if sent {
                self.review_busy = true;
                self.toast.show(format!("正在提交「{}」…", d.label()));
            } else {
                self.remote_handle = None;
                self.toast.show("未连接服务端");
            }
            return;
        }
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
        self.toast.show(format!("已{} · 已写审计", d.label()));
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
            _ => "【补依据】请补出处签与教材定位（第 2 页 / 题 2）。",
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
                "已人工定分 {}/{} 分 · 覆盖 AI 判定并留痕",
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
            self.toast.show("已回写回响");
        } else {
            self.echo_written = true;
            self.toast.show("已回写回响 · 加入第 1 阶「原题」");
        }
    }

    /// 申诉修改（改判留痕）。
    pub fn appeal(&mut self) {
        if !self.has_rubric {
            self.toast.show("无评分细则 · 仅参考解析，可申诉补充细则");
        } else {
            self.toast.show("已发起申诉修改 · 改判留痕");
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
        self.toast.show(format!("已新建评分细则「{name}」草稿"));
    }

    // ------------------------------------------------------------------
    // 真实 AI（D-04 问派蒙）：仅内存配置 + 后台线程调用
    // ------------------------------------------------------------------

    /// 保存 AI 配置表单（仅内存；校验失败保留旧配置）。
    pub fn save_ai_config(&mut self) {
        match self.ai.save() {
            Ok(()) => {
                let host = self
                    .ai
                    .config
                    .as_ref()
                    .map(|c| remote::endpoint_host(c.base_url()))
                    .unwrap_or_default();
                self.toast.show(format!("AI 配置已保存（仅内存）· {host}"));
            }
            Err(e) => {
                let msg = remote::short_error(&e);
                self.toast.show(format!("AI 配置未保存：{msg}"));
            }
        }
    }

    /// 清空 AI 配置（只清内存；回到未配置态）。
    pub fn clear_ai_config(&mut self) {
        self.ai.clear();
        self.toast.show("已清空 AI 配置 · 仅内存，未落盘");
    }

    /// 确认向云端接口发送（首次 / 切换地址后的出网提示）。
    pub fn confirm_ai_cloud_send(&mut self) {
        let Some(cfg) = self.ai.config.clone() else {
            self.ai.confirm_cloud = false;
            return;
        };
        self.ai.cloud_ack = true;
        self.ai.ack_base_url = cfg.base_url().to_owned();
        self.ai.confirm_cloud = false;
        self.dispatch_ai();
    }

    /// 取消云端发送（不发任何内容）。
    pub fn cancel_ai_cloud_send(&mut self) {
        self.ai.confirm_cloud = false;
        self.toast.show("已取消发送 · 未向云端发出任何内容");
    }

    /// 失败后重试最近一次提问。
    pub fn retry_ai(&mut self) {
        if self.ai.last_question.is_empty() {
            self.toast.show("还没有可重试的提问");
            return;
        }
        if self.ai.pending {
            self.toast.show("AI 正在思考，稍候…");
            return;
        }
        self.ai.error = None;
        if self.ai.needs_cloud_ack() {
            self.ai.confirm_cloud = true;
            return;
        }
        self.dispatch_ai();
    }

    fn ensure_remote_handle(&mut self) -> bool {
        if self.remote_handle.is_none() {
            self.remote_handle = remote::RemoteHandle::spawn();
        }
        self.remote_handle.is_some()
    }

    /// 把最近一次提问发给真实 AI（后台线程，不阻塞 UI）。
    fn dispatch_ai(&mut self) {
        let Some(cfg) = self.ai.config.clone() else {
            return;
        };
        let question = self.ai.last_question.clone();
        if question.is_empty() {
            return;
        }
        // 只发送必要上下文：当前选中真实节点的概念 / 公式（若有）。
        let mut context = String::new();
        if let Some(n) = self.real_node() {
            let mut parts: Vec<String> = Vec::new();
            if !n.concept.is_empty() {
                parts.push(format!("概念：{}", n.concept));
            }
            if !n.formula.is_empty() {
                parts.push(format!("公式：{}", n.formula));
            }
            if !parts.is_empty() {
                context = format!("【当前知识节点 · {}】{}\n\n", n.name, parts.join("；"));
            }
        }
        let messages = vec![
            AiMessage::system(
                "你是「派蒙的冒险笔记」的学习助手派蒙。用简洁中文回答；只依据用户给出的上下文作答；不确定时直说；总库改动只能提示用户走「把关台」，不要声称已修改总库。",
            ),
            AiMessage::user(format!("{context}问题：{question}")),
        ];
        if !self.ensure_remote_handle() {
            self.toast.show("AI：无法启动后台线程");
            return;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::AskAi {
                config: cfg,
                messages,
            })
        });
        if sent {
            self.ai.pending = true;
            self.ai.error = None;
            self.toast.show("已发送到 AI 接口 · 仅发送问题与所选上下文");
        } else {
            self.remote_handle = None;
            self.ai.pending = false;
            self.toast.show("AI：后台线程不可用，请重试");
        }
    }

    // ------------------------------------------------------------------
    // 真实把关台（D-07）
    // ------------------------------------------------------------------

    /// 真实待审行（已连接且已加载数据时；否则为空）。
    pub fn real_pending_rows(&self) -> Vec<remote::PendingRow> {
        if !self.remote.is_ready() {
            return Vec::new();
        }
        let Some(d) = self.remote.data.as_ref() else {
            return Vec::new();
        };
        d.pending_reviews
            .iter()
            .filter_map(remote::parse_pending)
            .collect()
    }

    /// 按当前类型筛选的真实待审行（下标与 `review_selected` 对应）。
    pub fn real_pending_filtered(&self) -> Vec<remote::PendingRow> {
        self.real_pending_rows()
            .into_iter()
            .filter(|r| match self.review_type_filter {
                None => true,
                Some(i) => demo::REVIEW_KINDS
                    .get(i)
                    .is_some_and(|k| *k == r.target_type),
            })
            .collect()
    }

    /// 是否处于真实把关台模式（已连接并拿到服务端数据）。
    pub fn real_review_mode(&self) -> bool {
        self.remote.is_ready()
    }

    /// 当前选中的真实待审行。
    pub fn selected_real_review(&self) -> Option<remote::PendingRow> {
        let rows = self.real_pending_filtered();
        // 与 D-07 真实面板的选中规则一致：下标在界内取下标的行，否则取第一行。
        rows.get(self.review_selected)
            .or_else(|| rows.first())
            .cloned()
    }

    /// 当前真实连接的角色（未连接为空串）。
    pub fn remote_role(&self) -> &str {
        match &self.remote.status {
            RemoteStatus::Connected { role, .. } => role.as_str(),
            _ => "",
        }
    }

    /// 真实决定按钮是否可用（仅 admin、待审、非请求在途）。
    pub fn real_can_decide(&self) -> bool {
        self.remote.is_ready()
            && self.remote_role() == "admin"
            && !self.review_busy
            && self
                .selected_real_review()
                .is_some_and(|r| r.status == "pending_review")
    }

    /// 真实决定按钮置灰原因（None = 可点）。
    pub fn real_decide_reason(&self) -> Option<String> {
        if !self.remote.is_ready() {
            return Some("未连接服务端".to_owned());
        }
        if self.remote_role() != "admin" {
            return Some("当前账号不是管理员：仅管理员可决定 / 下架（403 FORBIDDEN）".to_owned());
        }
        match self.selected_real_review() {
            None => Some("没有符合条件的待审对象".to_owned()),
            Some(r) if r.status != "pending_review" => Some(format!(
                "当前状态 {} 不可决定：只有待审可决定（409 INVALID_STATUS_TRANSITION），请刷新",
                r.status
            )),
            Some(_) if self.review_busy => Some("上一次审核请求还在途中…".to_owned()),
            Some(_) => None,
        }
    }

    /// 选择真实待审行（触发对象详情 + 审计读取）。
    pub fn select_real_review(&mut self, idx: usize) {
        self.review_selected = idx;
        // 重新点击（含同一行）时允许重读详情（例如上次读取失败后重试）。
        self.review_detail_key.clear();
        self.load_selected_review_detail();
    }

    /// 读取选中真实待审对象的详情（同一对象已加载时不重复请求）。
    pub fn load_selected_review_detail(&mut self) {
        let Some(row) = self.selected_real_review() else {
            return;
        };
        let key = format!("{}/{}", row.target_type, row.target_id);
        // 同一对象只请求一次：失败时保留 key，避免每帧重试；重新点行或刷新后可再读。
        if self.review_detail_key == key {
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            return;
        };
        if h.send(remote::RemoteCommand::LoadReviewDetail {
            target_type: row.target_type.clone(),
            target_id: row.target_id.clone(),
        }) {
            self.review_detail_key = key;
            self.review_detail = None;
            self.review_audit.clear();
        }
    }

    /// 打开真实审核决定的确认弹窗。
    pub fn request_real_decision(&mut self, decision: Decision) {
        if !self.real_can_decide() {
            let why = self
                .real_decide_reason()
                .unwrap_or_else(|| "当前不可决定".to_owned());
            self.toast.show(why);
            return;
        }
        self.modal = Some(Modal { decision });
        self.modal_anim.snap(0.0);
        self.modal_anim.set_target(1.0);
        if self.reduce_motion {
            self.modal_anim.update_or_snap(0.0, true);
        }
    }

    /// 下架当前选中的真实已通过对象（`POST /reviews/{type}/{id}/archive`，仅 admin）。
    pub fn archive_real_review(&mut self) {
        let Some(row) = self.selected_real_review() else {
            self.toast.show("没有选中的对象");
            return;
        };
        if self.remote_role() != "admin" {
            self.toast.show("仅管理员可下架（403 FORBIDDEN）");
            return;
        }
        if !matches!(row.status.as_str(), "approved" | "approved_with_changes") {
            self.toast.show(format!(
                "{} 不可下架：仅已通过 / 修改后通过可下架（409 INVALID_STATUS_TRANSITION）",
                row.status
            ));
            return;
        }
        if self.review_busy {
            self.toast.show("上一次审核请求还在途中…");
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        let sent = h.send(remote::RemoteCommand::ArchiveReview {
            target_type: row.target_type.clone(),
            target_id: row.target_id.clone(),
        });
        if sent {
            self.review_busy = true;
            self.toast.show("正在下架…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    // ------------------------------------------------------------------
    // 真实录入（D-05 批次 / D-06 条目）
    // ------------------------------------------------------------------

    /// 当前批次详情里的真实条目（未连接 / 未加载时为空）。
    pub fn real_ingest_items(&self) -> Vec<remote::IngestItemView> {
        if !self.remote.is_ready() {
            return Vec::new();
        }
        self.remote
            .data
            .as_ref()
            .and_then(|d| d.ingest_detail.as_ref())
            .and_then(|d| d.get("items"))
            .and_then(serde_json::Value::as_array)
            .map(|arr| arr.iter().filter_map(remote::parse_ingest_item).collect())
            .unwrap_or_default()
    }

    /// 当前分批详情里的页面数量。
    pub fn real_ingest_page_count(&self) -> usize {
        self.remote
            .data
            .as_ref()
            .and_then(|d| d.ingest_detail.as_ref())
            .and_then(|d| d.get("pages"))
            .and_then(serde_json::Value::as_array)
            .map(Vec::len)
            .unwrap_or(0)
    }

    /// 选择真实录入条目并把字段填进输入框（只读展示；不写服务端）。
    pub fn select_real_item(&mut self, idx: usize) {
        let items = self.real_ingest_items();
        if items.is_empty() {
            self.real_item_idx = 0;
            return;
        }
        let idx = idx.min(items.len() - 1);
        let Some(item) = items.get(idx) else {
            return;
        };
        self.real_item_idx = idx;
        self.stem_input = item.stem_text.clone();
        self.formula_input = item.latex.clone();
        self.figure_input = item.figure_refs.clone();
        self.options_input = item.options.clone();
        self.answer_input = item.answer.clone();
        self.analysis_input = item.analysis.clone();
        self.rubric_input = item.rubric.clone();
    }

    /// D-05：选择真实批次并读取详情（旧详情先清空，等 `IngestDetail` 事件回填）。
    pub fn select_batch(&mut self, idx: usize) {
        let Some(batches) = self
            .remote
            .is_ready()
            .then(|| self.remote.data.as_ref().map(|d| d.ingest_batches.clone()))
            .flatten()
        else {
            return;
        };
        let Some(batch_id) = batches
            .get(idx)
            .and_then(|b| b.get("id"))
            .and_then(serde_json::Value::as_str)
            .map(str::to_owned)
        else {
            return;
        };
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::LoadBatch {
            batch_id: batch_id.clone(),
        }) {
            self.batch_selected = idx;
            self.active_batch_id = batch_id;
            if let Some(d) = self.remote.data.as_mut() {
                d.ingest_detail = None;
            }
            self.real_item_idx = 0;
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// D-05：创建真实录入批次（标题取自输入框；学科默认 physics）。
    pub fn create_batch(&mut self) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端");
            return;
        }
        let title = self.batch_title_input.trim().to_owned();
        if title.is_empty() {
            self.toast.show("先填写批次标题");
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::CreateBatch {
            title,
            subject: "physics".to_owned(),
        }) {
            self.batch_title_input.clear();
            self.toast.show("正在创建录入批次…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// D-06：提交当前真实条目审核（`POST /ingest/items/{id}/submit`）。
    pub fn submit_real_item(&mut self) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端，暂不能提交审核");
            return;
        }
        if self.proof_busy {
            self.toast.show("上一次保存 / 提交还在途中…");
            return;
        }
        let items = self.real_ingest_items();
        if items.is_empty() {
            self.toast.show("没有可提交的真实条目");
            return;
        }
        let item = &items[self.real_item_idx.min(items.len() - 1)];
        if item.status == "submitted" {
            self.toast.show("条目已锁定（409 INGEST_ITEM_LOCKED）");
            return;
        }
        if item.status == "discarded" {
            self.toast.show("条目已丢弃（409 INGEST_ITEM_DISCARDED）");
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::SubmitIngestItem {
            item_id: item.id.clone(),
        }) {
            self.proof_busy = true;
            self.toast.show("正在提交条目审核…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// D-06：保存校对（`PATCH /ingest/items/{id}`）。
    ///
    /// 只更新 `stem.text` 与 `answer` 两个顶层字段；`stem.latex` / `stem.figure_refs` 等未在
    /// 界面编辑的子字段从原 payload 原样带回，不覆盖。成功后由 `IngestDetail` 事件回填新条目
    /// （`status=edited`、`version+1`）；422 / 409 经 `Error` 事件 toast 显示并保留输入。
    pub fn save_real_item(&mut self) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端，暂不能保存校对");
            return;
        }
        if self.proof_busy {
            self.toast.show("上一次保存 / 提交还在途中…");
            return;
        }
        let items = self.real_ingest_items();
        if items.is_empty() {
            self.toast.show("没有可保存的真实条目");
            return;
        }
        let item = items[self.real_item_idx.min(items.len() - 1)].clone();
        if item.status == "submitted" {
            self.toast
                .show("条目已锁定（409 INGEST_ITEM_LOCKED），不可编辑");
            return;
        }
        if item.status == "discarded" {
            self.toast
                .show("条目已丢弃（409 INGEST_ITEM_DISCARDED），不可编辑");
            return;
        }
        let stem_text = self.stem_input.trim().to_owned();
        let answer = self.answer_input.trim().to_owned();
        if stem_text.is_empty() || answer.is_empty() {
            self.toast
                .show("题干与答案不能为空（服务端会 422 VALIDATION_ERROR），已保留输入");
            return;
        }
        // 原有 latex / figure_refs 数组原样带回，避免清空未在界面编辑的子字段。
        let raw_stem = self
            .remote
            .data
            .as_ref()
            .and_then(|d| d.ingest_detail.as_ref())
            .and_then(|d| d.get("items"))
            .and_then(serde_json::Value::as_array)
            .and_then(|arr| {
                arr.iter().find(|it| {
                    it.get("id").and_then(serde_json::Value::as_str) == Some(item.id.as_str())
                })
            })
            .and_then(|it| it.get("payload"))
            .and_then(|p| p.get("stem"));
        let latex = raw_stem
            .and_then(|s| s.get("latex"))
            .filter(|v| v.is_array())
            .cloned()
            .unwrap_or_else(|| serde_json::json!([]));
        let figure_refs = raw_stem
            .and_then(|s| s.get("figure_refs"))
            .filter(|v| v.is_array())
            .cloned()
            .unwrap_or_else(|| serde_json::json!([]));
        let body = serde_json::json!({
            "stem": {"text": stem_text, "latex": latex, "figure_refs": figure_refs},
            "answer": answer,
        });
        let batch_id = if self.active_batch_id.is_empty() {
            self.remote
                .data
                .as_ref()
                .and_then(|d| d.ingest_detail.as_ref())
                .and_then(|d| d.get("id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or("")
                .to_owned()
        } else {
            self.active_batch_id.clone()
        };
        if batch_id.is_empty() {
            self.toast.show("批次信息缺失：请刷新数据后重试");
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::UpdateIngestItem {
            batch_id,
            item_id: item.id.clone(),
            body,
        }) {
            self.proof_busy = true;
            self.toast.show("正在保存校对（PATCH /ingest/items/{id}）…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// D-05：把 `upload_path` 指向的本地文件读为字节并上传（raw body）→ 建页 → 同步识别（mock）。
    ///
    /// 本地预检：空路径 / 读文件失败 / 空文件（422）/ 超过 20 MiB（413）/ 类型不在白名单（415）。
    /// 服务端错误（如 404 批次不存在、422 EMPTY_UPLOAD、413）经 `Error` 事件 toast 显示（含 code）。
    pub fn upload_and_recognize(&mut self) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端");
            return;
        }
        if self.upload_busy {
            self.toast.show("上一次上传还在处理中…");
            return;
        }
        let Some(batch_id) = self
            .remote
            .data
            .as_ref()
            .and_then(|d| d.ingest_batches.get(self.batch_selected))
            .and_then(|b| b.get("id"))
            .and_then(serde_json::Value::as_str)
            .map(str::to_owned)
        else {
            self.toast.show("先新建或选择一个批次");
            return;
        };
        let path = self.upload_path.trim().to_owned();
        if path.is_empty() {
            self.toast
                .show("先填写本地图片路径，或点「使用示例图」（内置自建示例）");
            return;
        }
        let bytes = match std::fs::read(&path) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(format!("读取文件失败：{}", e.kind()));
                return;
            }
        };
        if bytes.is_empty() {
            self.toast.show("文件为空（422 EMPTY_UPLOAD）");
            return;
        }
        if bytes.len() > 20 * 1024 * 1024 {
            self.toast
                .show("文件超过 20 MiB 上限（413 PAYLOAD_TOO_LARGE）");
            return;
        }
        let Some(content_type) = remote::guess_image_media_type(&path, &bytes) else {
            self.toast
                .show("类型不在白名单（jpeg / png / webp / pdf → 415 UNSUPPORTED_MEDIA_TYPE）");
            return;
        };
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::UploadAndRecognize {
            batch_id,
            content_type: content_type.to_owned(),
            bytes,
        }) {
            self.upload_busy = true;
            self.toast.show("正在上传资产 → 创建页面 → 同步识别…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// D-05：填入内置自建示例图的路径（`shared/import-templates/sample-import/figures/ticker-tape-sample.png`）。
    pub fn use_sample_image(&mut self) {
        match sample_image_path() {
            Some(p) => {
                self.upload_path = p.display().to_string();
                self.toast
                    .show("已填入内置自建示例图路径 · 点「上传并识别」");
            }
            None => self.toast.show("未找到内置示例图：请手动填写本地图片路径"),
        }
    }

    // ------------------------------------------------------------------
    // 真实批阅台（D-08）
    // ------------------------------------------------------------------

    /// 当前真实批阅会话详情（已解析）。
    pub fn real_grading_view(&self) -> Option<remote::GradingView> {
        self.grading_detail
            .as_ref()
            .and_then(remote::parse_grading_detail)
    }

    /// 当前选中的真实题目 ID（`questions` 下标越界时取第一个）。
    pub fn real_question_id(&self) -> Option<String> {
        if !self.remote.is_ready() {
            return None;
        }
        let qs = &self.remote.data.as_ref()?.questions;
        if qs.is_empty() {
            return None;
        }
        let i = self.grading_question_idx.min(qs.len() - 1);
        qs.get(i)?
            .get("id")
            .and_then(serde_json::Value::as_str)
            .map(str::to_owned)
    }

    /// 创建真实批阅会话（所选题目 + 当前答卷文本）。
    pub fn create_real_grading(&mut self) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端");
            return;
        }
        if self.grading_busy {
            self.toast.show("批阅请求还在途中…");
            return;
        }
        let Some(question_id) = self.real_question_id() else {
            self.toast.show("服务端没有题目：无法创建批阅会话");
            return;
        };
        let recognized_text = self.grading_text.trim().to_owned();
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::CreateGrading {
            question_id,
            recognized_text,
        }) {
            self.grading_busy = true;
            self.toast.show("正在创建批阅会话…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 加载指定真实批阅会话（点击会话行）。
    pub fn load_real_grading(&mut self, session_id: &str) {
        if self.grading_busy {
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::LoadGrading {
            session_id: session_id.to_owned(),
        }) {
            self.grading_busy = true;
            self.toast.show("正在读取批阅会话…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 逐采分点人工定夺：`kind` = 1 得分（满分）/ 0 零分 / 其它 = 存疑。
    pub fn judge_real_point(&mut self, point_id: &str, kind: i8) {
        if self.grading_busy {
            self.toast.show("批阅请求还在途中…");
            return;
        }
        let Some(g) = self.real_grading_view() else {
            self.toast.show("先创建或选择一个批阅会话");
            return;
        };
        if g.status != "draft" {
            self.toast.show("已定稿：只读（409 GRADING_FINALIZED）");
            return;
        }
        if !g.has_rubric {
            self.toast
                .show("无评分细则：不给分（has_rubric=false，降级为参考）");
            return;
        }
        let Some(pt) = g.points.iter().find(|p| p.id == point_id) else {
            self.toast.show("采分点不存在，请刷新会话");
            return;
        };
        let body = match kind {
            1 => serde_json::json!({"status": "hit", "awarded_score": pt.max_score}),
            0 => serde_json::json!({"status": "miss", "awarded_score": 0.0}),
            _ => serde_json::json!({"status": "pending"}),
        };
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::JudgePoint {
            session_id: g.id.clone(),
            point_id: point_id.to_owned(),
            body,
        }) {
            self.grading_busy = true;
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 定稿当前真实批阅会话（仍有 pending 采分点 → 服务端 409）。
    pub fn finalize_real_grading(&mut self) {
        if self.grading_busy {
            self.toast.show("批阅请求还在途中…");
            return;
        }
        let Some(g) = self.real_grading_view() else {
            self.toast.show("先创建或选择一个批阅会话");
            return;
        };
        if g.status == "finalized" {
            self.toast.show("已定稿（幂等）");
            return;
        }
        if g.points.iter().any(|p| p.status == "pending") {
            self.toast
                .show("仍有存疑采分点：服务端会 409 GRADING_PENDING_UNRESOLVED，先逐点定夺");
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::FinalizeGrading {
            session_id: g.id.clone(),
        }) {
            self.grading_busy = true;
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 写回回响（已定稿才可；幂等）。
    pub fn writeback_real_grading(&mut self) {
        if self.grading_busy {
            self.toast.show("批阅请求还在途中…");
            return;
        }
        let Some(g) = self.real_grading_view() else {
            self.toast.show("先创建或选择一个批阅会话");
            return;
        };
        if g.status != "finalized" {
            self.toast
                .show("未定稿：服务端会 409 GRADING_NOT_FINALIZED，先定稿");
            return;
        }
        let Some(h) = self.remote_handle.as_ref() else {
            self.toast.show("未连接服务端");
            return;
        };
        if h.send(remote::RemoteCommand::WritebackGrading {
            session_id: g.id.clone(),
        }) {
            self.grading_busy = true;
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 真实数据刷新后对齐各页选中态（越界归零、自动读详情 / 回填字段；保留 active 批次）。
    fn sync_real_selection(&mut self) {
        if self.review_comment == demo::REVIEW_COMMENT {
            // 进入真实把关台时清掉演示默认意见，避免误把演示文案提交为审核意见。
            self.review_comment.clear();
        }
        // 全量刷新（Data）到达：上一次保存 / 提交已有结果，在途标记复位。
        self.proof_busy = false;
        let pending_len = self.real_pending_filtered().len();
        if self.review_selected >= pending_len {
            self.review_selected = 0;
        }
        self.load_selected_review_detail();
        // 批次：优先保留 active_batch_id 对应的批次；详情不属于它时重新读取
        // （避免全量刷新把选中批次与详情打回第一个）。
        let batches: Vec<serde_json::Value> = self
            .remote
            .data
            .as_ref()
            .map(|d| d.ingest_batches.clone())
            .unwrap_or_default();
        if !self.active_batch_id.is_empty() {
            match batches.iter().position(|b| {
                b.get("id").and_then(serde_json::Value::as_str)
                    == Some(self.active_batch_id.as_str())
            }) {
                Some(pos) => self.batch_selected = pos,
                None => {
                    self.active_batch_id.clear();
                    self.batch_selected = 0;
                }
            }
        }
        if self.batch_selected >= batches.len() {
            self.batch_selected = 0;
        }
        if self.active_batch_id.is_empty()
            && let Some(id) = batches
                .get(self.batch_selected)
                .and_then(|b| b.get("id"))
                .and_then(serde_json::Value::as_str)
        {
            self.active_batch_id = id.to_owned();
        }
        let detail_id = self
            .remote
            .data
            .as_ref()
            .and_then(|d| d.ingest_detail.as_ref())
            .and_then(|d| d.get("id"))
            .and_then(serde_json::Value::as_str)
            .unwrap_or("")
            .to_owned();
        let need_reload = !self.active_batch_id.is_empty() && detail_id != self.active_batch_id;
        if need_reload
            && let Some(h) = self.remote_handle.as_ref()
            && h.send(remote::RemoteCommand::LoadBatch {
                batch_id: self.active_batch_id.clone(),
            })
            && let Some(d) = self.remote.data.as_mut()
        {
            // 旧详情属于别的批次：先清空，等 IngestDetail 回填当前批次。
            d.ingest_detail = None;
        }
        let items_len = self.real_ingest_items().len();
        if self.real_item_idx >= items_len {
            self.real_item_idx = 0;
        }
        if items_len > 0 {
            let idx = self.real_item_idx;
            self.select_real_item(idx);
        }
        let qlen = self
            .remote
            .data
            .as_ref()
            .map(|d| d.questions.len())
            .unwrap_or(0);
        if self.grading_question_idx >= qlen {
            self.grading_question_idx = 0;
        }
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
                let was_auto = self.auto_login;
                self.auto_login = false;
                self.remote.status = RemoteStatus::Connected {
                    username: user.username.clone(),
                    role: user.role.clone(),
                };
                self.remote.password.clear();
                self.server_connected = true;
                self.server_url = endpoint_label(&self.remote.base_url);
                if was_auto && self.auto_local_note.is_some() {
                    self.toast
                        .show(format!("已接入本地数据 · {}", user.username));
                } else {
                    self.toast.show(format!("已连接服务端 · {}", user.username));
                }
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
                // 自动接入时先尝试演示库账号：若本机是真实本地库（401 等），退回「需登录」而不报连接失败。
                let mut auto_fallback = false;
                if self.auto_login && self.remote.is_connecting() {
                    auto_fallback = true;
                    self.auto_login = false;
                    self.clear_remote_view();
                    self.remote.username.clear();
                    self.remote.password.clear();
                    self.remote.register = false;
                    self.server_url = endpoint_label(&self.remote.base_url);
                    self.toast
                        .show("本机服务端已就绪 · 请登录或注册后接入本地数据");
                }
                // 仅连接尝试失败时把连接态置 Error；已连接后的单次操作失败只提示，不断开。
                if !auto_fallback && self.remote.is_connecting() {
                    self.clear_remote_view();
                    self.remote.status = RemoteStatus::Error(msg.clone());
                }
                // 单次请求失败：让在途标记复位，按钮可再次点击。
                self.review_busy = false;
                self.grading_busy = false;
                self.upload_busy = false;
                self.proof_busy = false;
                self.clear_p12_busy();
                if !auto_fallback {
                    self.toast.show(format!("服务端：{msg}"));
                }
            }
            RemoteEvent::AiReply { text, model } => {
                self.ai.pending = false;
                self.ai.error = None;
                self.ai.confirm_cloud = false;
                self.ai.reply = Some((text, model.clone()));
                self.answer_anim.snap(0.0);
                self.answer_anim.set_target(1.0);
                if self.reduce_motion {
                    self.answer_anim.update_or_snap(0.0, true);
                }
                self.toast.show(format!("AI 已回复 · {model}"));
            }
            RemoteEvent::AiError(msg) => {
                self.ai.pending = false;
                self.ai.error = Some(msg.clone());
                self.toast.show(format!("AI 调用失败：{msg}"));
            }
            RemoteEvent::ReviewDetail {
                target_type,
                target_id,
                detail,
                audit,
                error,
            } => {
                // 只接受当前选中对象的详情：忽略切换行后才到达的迟到事件。
                let key = format!("{target_type}/{target_id}");
                let current = self
                    .selected_real_review()
                    .map(|r| format!("{}/{}", r.target_type, r.target_id));
                if current.as_deref() == Some(key.as_str()) {
                    self.review_detail = detail;
                    self.review_audit = audit;
                    self.review_detail_key = key;
                    if let Some(e) = error {
                        self.toast.show(format!("对象详情读取失败：{e}"));
                    }
                }
            }
            RemoteEvent::ReviewDone(msg) => {
                self.review_busy = false;
                self.modal = None;
                self.review_detail = None;
                self.review_audit.clear();
                self.review_detail_key.clear();
                self.toast.show(msg);
            }
            RemoteEvent::IngestDetail(detail) => {
                let Some(d) = detail else {
                    return;
                };
                // 核对批次 id：忽略选中批次已切换后才到达的迟到详情。
                let want = if self.active_batch_id.is_empty() {
                    self.remote
                        .data
                        .as_ref()
                        .and_then(|data| data.ingest_batches.get(self.batch_selected))
                        .and_then(|b| b.get("id"))
                        .and_then(serde_json::Value::as_str)
                        .map(str::to_owned)
                } else {
                    Some(self.active_batch_id.clone())
                };
                let got = d
                    .get("id")
                    .and_then(serde_json::Value::as_str)
                    .map(str::to_owned);
                if want.is_some() && want == got {
                    if let Some(data) = self.remote.data.as_mut() {
                        data.ingest_detail = Some(d);
                    }
                    self.proof_busy = false;
                    let items_len = self.real_ingest_items().len();
                    if self.real_item_idx >= items_len {
                        self.real_item_idx = 0;
                    }
                    if items_len > 0 {
                        let idx = self.real_item_idx;
                        self.select_real_item(idx);
                    }
                }
            }
            RemoteEvent::IngestUploaded { batch_id } => {
                self.upload_busy = false;
                let idx = self.remote.data.as_ref().and_then(|d| {
                    d.ingest_batches.iter().position(|b| {
                        b.get("id").and_then(serde_json::Value::as_str) == Some(batch_id.as_str())
                    })
                });
                match idx {
                    Some(i) => {
                        // 切到上传的批次并读取新详情（含新页面与识别条目）。
                        self.select_batch(i);
                        self.toast.show("上传并识别完成 · 正在读取该批次详情");
                    }
                    None => {
                        self.toast
                            .show("上传并识别完成，但批次列表里没找到该批次：请刷新数据");
                    }
                }
            }
            RemoteEvent::Grading(detail) => {
                self.grading_busy = false;
                let Some(d) = detail else {
                    self.grading_detail = None;
                    return;
                };
                if let Some(g) = remote::parse_grading_detail(&d) {
                    if let Some(data) = self.remote.data.as_mut()
                        && !data.grading_sessions.iter().any(|s| {
                            s.get("id").and_then(serde_json::Value::as_str) == Some(g.id.as_str())
                        })
                    {
                        // 新建的会话插到列表最前（等下次 Refresh 与服务端顺序对齐）。
                        data.grading_sessions.insert(
                            0,
                            serde_json::json!({
                                "id": g.id,
                                "question_id": g.question_id,
                                "status": g.status,
                                "has_rubric": g.has_rubric,
                                "score": g.score,
                                "full_score": g.full_score,
                            }),
                        );
                    }
                    self.grading_detail = Some(d);
                }
            }
            // ---------------- P1/P2 电脑页（D-09～D-18） ----------------
            RemoteEvent::Sources(items) => {
                let l = &mut self.sources.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = None;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
                if self.page == Page::Sources {
                    self.ensure_detail(Page::Sources);
                }
            }
            RemoteEvent::SourceDetail {
                source_id,
                detail,
                error,
            } => {
                self.sources.list.busy = false;
                if let Some(e) = error {
                    self.sources.list.error = Some(e.clone());
                    if self.page == Page::Sources {
                        self.toast.show(format!("出处读取失败：{e}"));
                    }
                }
                if let Some(d) = detail {
                    let l = &mut self.sources.list;
                    if let Some(pos) = l.items.iter().position(|it| {
                        it.get("id").and_then(serde_json::Value::as_str) == Some(source_id.as_str())
                    }) {
                        l.items[pos] = d.clone();
                    }
                    if l.detail_key == source_id {
                        l.detail = Some(d);
                    }
                }
            }
            RemoteEvent::TeachingPaths(items) => {
                self.teaching.node_names = self
                    .knowledge_nodes_view()
                    .iter()
                    .map(|n| (n.id.clone(), n.name.clone()))
                    .collect();
                let l = &mut self.teaching.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = None;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
                if self.page == Page::TeachingPaths
                    && self.teaching.preview.is_none()
                    && !self.teaching.preview_busy
                {
                    self.request_teaching_preview();
                }
            }
            RemoteEvent::ApplyPreview {
                path_id,
                preview,
                error,
            } => {
                self.teaching.preview_busy = false;
                if let Some(e) = error {
                    self.teaching.preview = None;
                    self.teaching.preview_error = Some(e.clone());
                    self.toast.show(format!("本地预览失败：{e}"));
                } else if let Some(v) = preview {
                    self.teaching.preview = Some(views::parse_preview(&v));
                    self.teaching.preview_error = None;
                    self.teaching.previewed_id = path_id;
                }
            }
            RemoteEvent::ApplyDone {
                path_id,
                result,
                error,
            } => {
                let _ = &path_id;
                self.teaching.apply_busy = false;
                if let Some(e) = error {
                    self.teaching.apply_error = Some(e.clone());
                    self.toast.show(format!("应用失败：{e}"));
                } else if let Some(v) = result {
                    let a = views::parse_applied(&v);
                    self.toast.show(if a.applied == 0 {
                        format!("无需变更（幂等）· applied=0 · 不变 {} 个节点", a.unchanged)
                    } else {
                        format!(
                            "已应用 · applied {} · unchanged {} · 配置 v{}",
                            a.applied, a.unchanged, a.version
                        )
                    });
                    self.teaching.applied = Some(a);
                    self.teaching.apply_error = None;
                    // 配置 version+1 且节点已变：重拉配置列表与预览（服务端返回的 nodes 重画差异）。
                    if self.send_cmd(remote::RemoteCommand::LoadTeachingPaths) {
                        self.teaching.list.loading = true;
                    }
                    self.request_teaching_preview();
                }
            }
            RemoteEvent::QuestionDetail {
                question_id,
                detail,
                error,
            } => {
                self.questions_admin.list.busy = false;
                if let Some(e) = error {
                    self.questions_admin.list.error = Some(e.clone());
                    if self.page == Page::QuestionsAdmin {
                        self.toast.show(format!("题目读取失败：{e}"));
                    }
                }
                if let Some(d) = detail {
                    let l = &mut self.questions_admin.list;
                    if let Some(pos) = l.items.iter().position(|it| {
                        it.get("id").and_then(serde_json::Value::as_str)
                            == Some(question_id.as_str())
                    }) {
                        l.items[pos] = d.clone();
                    }
                    if l.detail_key == question_id {
                        l.detail = Some(d);
                    }
                }
            }
            RemoteEvent::QuestionTypes(items) => {
                let l = &mut self.library.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = None;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
                if self.page == Page::Library {
                    self.ensure_detail(Page::Library);
                }
            }
            RemoteEvent::QuestionTypeDetail {
                type_id,
                detail,
                error,
            } => {
                self.library.list.busy = false;
                if let Some(e) = error {
                    self.library.list.error = Some(e.clone());
                    if self.page == Page::Library {
                        self.toast.show(format!("题型卡读取失败：{e}"));
                    }
                }
                if let Some(d) = detail {
                    let l = &mut self.library.list;
                    if let Some(pos) = l.items.iter().position(|it| {
                        it.get("id").and_then(serde_json::Value::as_str) == Some(type_id.as_str())
                    }) {
                        l.items[pos] = d.clone();
                    }
                    if l.detail_key == type_id {
                        l.detail = Some(d);
                    }
                }
            }
            RemoteEvent::Jobs(items) => {
                let total = items.len() as u32;
                let failed = items
                    .iter()
                    .filter(|j| {
                        j.get("status").and_then(serde_json::Value::as_str) == Some("failed")
                    })
                    .count() as u32;
                if let Some(d) = self.remote.data.as_mut() {
                    d.jobs = items.clone();
                    d.jobs_total = total;
                    d.jobs_failed = failed;
                }
                let l = &mut self.jobs_admin.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = None;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
            }
            RemoteEvent::Backups(items) => {
                if let Some(d) = self.remote.data.as_mut() {
                    d.backups = items.clone();
                }
                self.backups_admin.forbidden = false;
                let l = &mut self.backups_admin.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = None;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
            }
            RemoteEvent::BackupVerify {
                backup_id,
                valid,
                message,
            } => {
                self.backups_admin.list.busy = false;
                self.backups_admin.verify.insert(backup_id, valid);
                self.backups_admin.last_action = Some((valid, message.clone()));
                self.toast.show(message);
            }
            RemoteEvent::BackupAction { ok, message } => {
                self.backups_admin.list.busy = false;
                if ok && message.starts_with("已恢复") {
                    self.backups_admin.restored = Some(message.clone());
                }
                self.backups_admin.last_action = Some((ok, message.clone()));
                self.toast.show(message);
            }
            RemoteEvent::Sheets(items) => {
                let l = &mut self.workshop_admin.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = None;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
                if self.page == Page::Workshop {
                    self.ensure_detail(Page::Workshop);
                }
            }
            RemoteEvent::SheetDetail {
                sheet_id,
                detail,
                error,
            } => {
                self.workshop_admin.list.busy = false;
                if let Some(e) = error {
                    self.toast.show(format!("选题单读取失败：{e}"));
                }
                if let Some(d) = detail {
                    let l = &mut self.workshop_admin.list;
                    if let Some(pos) = l.items.iter().position(|it| {
                        it.get("id").and_then(serde_json::Value::as_str) == Some(sheet_id.as_str())
                    }) {
                        l.items[pos] = d.clone();
                    }
                    if l.detail_key == sheet_id {
                        l.detail = Some(d);
                    }
                }
            }
            RemoteEvent::SheetAssembled {
                sheet_id,
                result,
                error,
            } => {
                let _ = &sheet_id;
                self.workshop_admin.list.busy = false;
                if let Some(e) = error {
                    self.workshop_admin.assemble_error = Some(e.clone());
                    self.toast.show(format!("组卷失败：{e}"));
                } else if let Some(v) = result {
                    let a = views::parse_assemble(&v);
                    self.toast.show(format!(
                        "组卷只读：{} 题 · 总分估计 {}（不落新表）",
                        a.question_count,
                        views::fmt_num(a.estimated_total_score)
                    ));
                    self.workshop_admin.assemble = Some(a);
                    self.workshop_admin.assemble_error = None;
                }
            }
            RemoteEvent::ExamSession { detail, error } => {
                self.handle_exam_session(detail, error);
            }
            RemoteEvent::ExamAnswer {
                question_id,
                is_correct,
            } => {
                if let Some(a) = self
                    .exam
                    .answers
                    .iter_mut()
                    .find(|a| a.question_id == question_id)
                {
                    a.is_correct = is_correct;
                    a.submitted = true;
                }
            }
            RemoteEvent::ExamFinished {
                summary,
                session,
                error,
            } => {
                self.exam.finishing = false;
                if let Some(e) = error {
                    self.exam.error = Some(e.clone());
                    self.toast.show(format!("交卷失败：{e}"));
                } else {
                    if let Some(s) = summary.as_ref().and_then(views::parse_exam_summary) {
                        self.toast.show(format!(
                            "已交卷 · 正确 {}/{} · 用时 {} 秒",
                            s.correct, s.total, s.duration_seconds
                        ));
                        self.exam.summary = Some(s);
                        self.exam.error = None;
                    } else {
                        self.exam.error = Some("交卷响应解析失败".to_owned());
                        self.toast.show("交卷响应解析失败");
                    }
                    if let Some(sess) = session.as_ref().and_then(views::parse_exam_session)
                        && !sess.questions.is_empty()
                    {
                        self.exam.answers = sess
                            .answers
                            .iter()
                            .map(|a| ExamAnswerState {
                                question_id: a.question_id.clone(),
                                answer: a.answer.clone(),
                                submitted: true,
                                is_correct: a.is_correct,
                            })
                            .collect();
                        self.exam.questions = sess.questions;
                    }
                }
            }
            RemoteEvent::Action { ok, message } => {
                // 记录关闭前各页写操作在途标志：成功时关闭对应表单并清详情缓存。
                let sources_busy = self.sources.list.busy;
                let teaching_busy = self.teaching.list.busy;
                let knowledge_busy = self.knowledge.busy;
                let questions_busy = self.questions_admin.list.busy;
                let library_busy = self.library.list.busy;
                let jobs_busy = self.jobs_admin.list.busy;
                let workshop_busy = self.workshop_admin.list.busy;
                // P1/P2 通用动作结果：清各页在途标记并提示（失败仅 toast，不断开连接态）。
                self.clear_p12_busy();
                if ok {
                    if sources_busy {
                        self.sources.new_open = false;
                    }
                    if teaching_busy {
                        self.teaching.new_open = false;
                        self.teaching.edit_open = false;
                        self.teaching.edit_key.clear();
                        self.teaching.preview = None;
                        self.teaching.previewed_id.clear();
                        self.teaching.applied = None;
                    }
                    if knowledge_busy {
                        self.knowledge.new_open = false;
                        self.knowledge.pick_parent = false;
                        self.knowledge.edit_key.clear();
                    }
                    if questions_busy {
                        self.questions_admin.new_open = false;
                        self.questions_admin.editing = false;
                        self.questions_admin.list.detail = None;
                        self.questions_admin.list.detail_key.clear();
                    }
                    if library_busy {
                        self.library.new_open = false;
                        self.library.editing = false;
                        self.library.pick_sheet = false;
                        self.library.list.detail = None;
                        self.library.list.detail_key.clear();
                        self.ensure_page_data(Page::Library);
                    }
                    if jobs_busy {
                        self.jobs_admin.new_open = false;
                    }
                    if workshop_busy {
                        self.workshop_admin.add_open = false;
                    }
                } else if message.contains("QUESTION_DUPLICATE") {
                    self.questions_admin.duplicate = true;
                }
                self.toast.show(message);
            }
            RemoteEvent::PrintPreview { result, error } => {
                self.workshop_admin.print_busy = false;
                self.workshop_admin.list.busy = false;
                if let Some(e) = error {
                    self.workshop_admin.print_error = Some(e.clone());
                    self.toast.show(format!("A4 预览失败：{e}"));
                } else if let Some(v) = result {
                    let pv = views::parse_print_preview(&v);
                    self.toast.show(format!(
                        "A4 预览已生成 · {} 字节 · sha256 {}",
                        pv.byte_size,
                        remote::clip_chars(&pv.sha256, 12)
                    ));
                    self.workshop_admin.print_preview = Some(pv);
                    self.workshop_admin.print_error = None;
                }
            }
            RemoteEvent::AdminUsers {
                items,
                total,
                forbidden,
                error,
            } => {
                let err = error.clone();
                let l = &mut self.accounts.list;
                l.items = items;
                l.loaded = true;
                l.loading = false;
                l.busy = false;
                l.error = error;
                if l.selected >= l.items.len() {
                    l.selected = 0;
                }
                self.accounts.total = total;
                self.accounts.forbidden = forbidden;
                self.accounts.loaded = true;
                if forbidden {
                    self.toast.show("仅管理员可管理账号（403 FORBIDDEN）");
                } else if let Some(e) = err {
                    self.toast.show(format!("读取账号列表失败：{e}"));
                }
            }
            RemoteEvent::Disconnected => {
                self.reset_remote_local();
                self.toast.show("已断开 · 已切换到离线示例数据");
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
        // 真实页面的选中详情 / 在途标记一并复位（回到演示态）。
        self.review_detail = None;
        self.review_audit.clear();
        self.review_detail_key.clear();
        self.review_busy = false;
        self.grading_detail = None;
        self.grading_busy = false;
        self.real_item_idx = 0;
        self.batch_selected = 0;
        self.upload_busy = false;
        self.proof_busy = false;
        self.active_batch_id.clear();
        // P1/P2 页面：断开 / 连接失败 / 重新连接时全部回到演示态。
        self.sources = SourcesUi::default();
        self.teaching = TeachingUi::default();
        self.knowledge = KnowledgeUi::default();
        self.questions_admin = QuestionsUi::default();
        self.library = LibraryUi::default();
        self.jobs_admin = JobsUi::default();
        self.backups_admin = BackupsUi::default();
        self.workshop_admin = WorkshopUi::default();
        self.exam = ExamUi::default();
        self.accounts = AccountsUi::default();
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
        self.sync_real_selection();
        // P1/P2：D-12 / D-15 / D-16 的列表随首屏数据同步（真实模式），再按当前页按需拉取。
        if let Some(data) = self.remote.data.as_ref() {
            let questions = data.questions.clone();
            let jobs = data.jobs.clone();
            let backups = data.backups.clone();
            let forbidden = data.backups_forbidden;
            self.questions_admin.list.items = questions;
            self.questions_admin.list.loaded = true;
            self.jobs_admin.list.items = jobs;
            self.jobs_admin.list.loaded = true;
            self.backups_admin.list.items = backups;
            self.backups_admin.list.loaded = true;
            self.backups_admin.forbidden = forbidden;
        }
        if self.questions_admin.list.selected >= self.questions_admin.list.items.len() {
            self.questions_admin.list.selected = 0;
        }
        if self.jobs_admin.list.selected >= self.jobs_admin.list.items.len() {
            self.jobs_admin.list.selected = 0;
        }
        if self.backups_admin.list.selected >= self.backups_admin.list.items.len() {
            self.backups_admin.list.selected = 0;
        }
        let page = self.page;
        self.ensure_page_data(page);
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
        self.toast.show("已断开 · 已切换到离线示例数据");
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

    /// 切到全屏 / 恢复窗口（F11 或设置页按钮）；下一帧由 `DesktopUi::frame` 发 `ViewportCommand::Fullscreen`。
    pub fn toggle_fullscreen(&mut self) {
        self.fullscreen = !self.fullscreen;
    }

    // ==================================================================
    // P1/P2 电脑页（D-09～D-18）：数据视图、按需加载与动作
    // ==================================================================

    /// 是否处于「真实数据」模式（已连接且已拿到首屏数据）。未连接时各页走 `demo_p12` 演示数据。
    pub fn real_mode(&self) -> bool {
        self.remote.is_ready() && self.server_connected
    }

    /// 发一条后台命令（无后台句柄 / 线程已退出时返回 false 并清理句柄）。
    fn send_cmd(&mut self, cmd: remote::RemoteCommand) -> bool {
        match self.remote_handle.as_ref() {
            Some(h) => {
                if h.send(cmd) {
                    true
                } else {
                    self.remote_handle = None;
                    false
                }
            }
            None => false,
        }
    }

    /// 清掉 P1/P2 页面全部在途标记（失败 / 通用动作结果后让按钮可再点）。
    fn clear_p12_busy(&mut self) {
        self.sources.list.busy = false;
        self.sources.list.loading = false;
        self.sources.list.error = None;
        self.teaching.list.busy = false;
        self.teaching.list.loading = false;
        self.teaching.preview_busy = false;
        self.teaching.apply_busy = false;
        self.questions_admin.list.busy = false;
        self.questions_admin.list.loading = false;
        self.library.list.busy = false;
        self.library.list.loading = false;
        self.jobs_admin.list.busy = false;
        self.jobs_admin.list.loading = false;
        self.backups_admin.list.busy = false;
        self.backups_admin.list.loading = false;
        self.workshop_admin.list.busy = false;
        self.workshop_admin.list.loading = false;
        self.knowledge.busy = false;
        self.accounts.list.busy = false;
        self.accounts.list.loading = false;
        self.workshop_admin.print_busy = false;
        self.exam.loading = false;
        self.exam.finishing = false;
    }

    /// 进入页面时的按需拉取（每页一次；已加载 / 在途不重复发）。
    pub fn ensure_page_data(&mut self, page: Page) {
        if !self.remote.is_ready() {
            return;
        }
        match page {
            Page::Sources => {
                let l = &self.sources.list;
                if !l.loaded && !l.loading && !l.busy {
                    if self.send_cmd(remote::RemoteCommand::LoadSources) {
                        let l = &mut self.sources.list;
                        l.loading = true;
                        l.error = None;
                    }
                } else if l.loaded {
                    self.ensure_detail(Page::Sources);
                }
            }
            Page::TeachingPaths => {
                let need = {
                    let l = &self.teaching.list;
                    !l.loaded && !l.loading && !l.busy
                };
                if need && self.send_cmd(remote::RemoteCommand::LoadTeachingPaths) {
                    let l = &mut self.teaching.list;
                    l.loading = true;
                    l.error = None;
                }
            }
            Page::QuestionsAdmin => self.ensure_detail(Page::QuestionsAdmin),
            Page::Library => {
                let l = &self.library.list;
                if !l.loaded && !l.loading && !l.busy {
                    if self.send_cmd(remote::RemoteCommand::LoadQuestionTypes) {
                        let l = &mut self.library.list;
                        l.loading = true;
                        l.error = None;
                    }
                } else if l.loaded {
                    self.ensure_detail(Page::Library);
                }
            }
            Page::Workshop => {
                let l = &self.workshop_admin.list;
                if !l.loaded && !l.loading && !l.busy {
                    if self.send_cmd(remote::RemoteCommand::LoadSheets) {
                        let l = &mut self.workshop_admin.list;
                        l.loading = true;
                        l.error = None;
                    }
                } else if l.loaded {
                    self.ensure_detail(Page::Workshop);
                }
            }
            Page::Exam => {
                // 连接前已进入 D-18、连接时被 clear_remote_view 清回默认（`Q1_DESKTOP_SCREEN=d18` + 真实连接）：
                // 连接成功后自动开始一组（已连接 → 真实热身小练；无后台指针才回演示题）。
                if !self.exam.active
                    && !self.exam.loading
                    && self.exam.session_id.is_empty()
                    && self.exam.summary.is_none()
                {
                    self.begin_exam();
                    return;
                }
                // 进入时未连接、之后才连上：演示题且还没建立真实会话（也无失败原因）→ 自动升级为真实练习会话。
                let can_upgrade = self.exam.demo
                    && self.exam.active
                    && self.exam.error.is_none()
                    && self.exam.session_id.is_empty()
                    && self.exam.summary.is_none();
                if can_upgrade
                    && !self.exam.loading
                    && self.send_cmd(remote::RemoteCommand::ExamCreate)
                {
                    self.exam.loading = true;
                    self.exam.error = None;
                }
            }
            Page::Accounts => {
                let need = !self.accounts.loaded
                    && !self.accounts.list.loading
                    && !self.accounts.list.busy;
                if need && self.send_cmd(remote::RemoteCommand::LoadAdminUsers) {
                    self.accounts.list.loading = true;
                    self.accounts.list.error = None;
                }
            }
            _ => {}
        }
    }

    /// 选中行变化后拉一次详情（同一对象只请求一次；失败时保留 key，重新点行或刷新可再读）。
    fn ensure_detail(&mut self, page: Page) {
        if !self.remote.is_ready() {
            return;
        }
        match page {
            Page::Sources => {
                let l = &self.sources.list;
                if l.busy || l.items.is_empty() {
                    return;
                }
                let id = l.id_at(l.selected.min(l.items.len() - 1));
                if id.is_empty() || l.detail_key == id {
                    return;
                }
                if self.send_cmd(remote::RemoteCommand::LoadSourceDetail {
                    source_id: id.clone(),
                }) {
                    let l = &mut self.sources.list;
                    l.detail_key = id;
                    l.detail = None;
                }
            }
            Page::QuestionsAdmin => {
                let l = &self.questions_admin.list;
                if l.busy || l.items.is_empty() {
                    return;
                }
                let id = l.id_at(l.selected.min(l.items.len() - 1));
                if id.is_empty() || l.detail_key == id {
                    return;
                }
                if self.send_cmd(remote::RemoteCommand::LoadQuestionDetail {
                    question_id: id.clone(),
                }) {
                    let l = &mut self.questions_admin.list;
                    l.detail_key = id;
                    l.detail = None;
                }
            }
            Page::Library => {
                let l = &self.library.list;
                if l.busy || l.items.is_empty() {
                    return;
                }
                let id = l.id_at(l.selected.min(l.items.len() - 1));
                if id.is_empty() || l.detail_key == id {
                    return;
                }
                if self.send_cmd(remote::RemoteCommand::LoadQuestionTypeDetail {
                    type_id: id.clone(),
                }) {
                    let l = &mut self.library.list;
                    l.detail_key = id;
                    l.detail = None;
                }
            }
            Page::Workshop => {
                let l = &self.workshop_admin.list;
                if l.busy || l.items.is_empty() {
                    return;
                }
                let id = l.id_at(l.selected.min(l.items.len() - 1));
                if id.is_empty() || l.detail_key == id {
                    return;
                }
                if self.send_cmd(remote::RemoteCommand::LoadSheetDetail {
                    sheet_id: id.clone(),
                }) {
                    let l = &mut self.workshop_admin.list;
                    l.detail_key = id;
                    l.detail = None;
                }
            }
            _ => {}
        }
    }

    /// 页面「刷新」按钮：按页重新拉取（已连接时）；未连接给出演示提示。
    pub fn refresh_page(&mut self, page: Page) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端 · 当前为离线示例数据");
            return;
        }
        match page {
            Page::Sources => {
                if self.send_cmd(remote::RemoteCommand::LoadSources) {
                    let l = &mut self.sources.list;
                    l.loading = true;
                    l.loaded = false;
                    l.detail_key.clear();
                    l.detail = None;
                    self.toast.show("正在刷出处列表…");
                }
            }
            Page::TeachingPaths => {
                if self.send_cmd(remote::RemoteCommand::LoadTeachingPaths) {
                    let l = &mut self.teaching.list;
                    l.loading = true;
                    l.loaded = false;
                    self.teaching.preview = None;
                    self.teaching.previewed_id.clear();
                    self.toast.show("正在刷新教学路径配置…");
                }
            }
            Page::QuestionsAdmin | Page::KnowledgeAdmin => {
                self.refresh_remote();
            }
            Page::Library => {
                if self.send_cmd(remote::RemoteCommand::LoadQuestionTypes) {
                    let l = &mut self.library.list;
                    l.loading = true;
                    l.loaded = false;
                    l.detail_key.clear();
                    l.detail = None;
                    self.toast.show("正在刷新题型卡…");
                }
            }
            Page::Jobs => {
                if self.send_cmd(remote::RemoteCommand::LoadJobs) {
                    self.jobs_admin.list.loading = true;
                    self.toast.show("正在刷新任务队列…");
                }
            }
            Page::Backups => {
                if self.send_cmd(remote::RemoteCommand::LoadBackups) {
                    self.backups_admin.list.loading = true;
                    self.toast.show("正在刷新备份列表…");
                }
            }
            Page::Workshop => {
                if self.send_cmd(remote::RemoteCommand::LoadSheets) {
                    let l = &mut self.workshop_admin.list;
                    l.loading = true;
                    l.loaded = false;
                    l.detail_key.clear();
                    l.detail = None;
                    self.toast.show("正在刷新选题单…");
                }
            }
            Page::Accounts => {
                if self.send_cmd(remote::RemoteCommand::LoadAdminUsers) {
                    self.accounts.loaded = false;
                    self.accounts.list.loading = true;
                    self.toast.show("正在刷新账号列表…");
                }
            }
            _ => self.refresh_remote(),
        }
    }

    // ---------------- 数据视图（真实 → 解析服务端数据；离线 → demo_p12） ----------------

    /// D-09 出处条目（真实：`sources.list.items` + 详情覆盖；离线：演示）。
    pub fn sources_view(&self) -> Vec<views::SourceView> {
        if !self.real_mode() {
            return demo_p12::sources();
        }
        let l = &self.sources.list;
        let mut out: Vec<views::SourceView> =
            l.items.iter().filter_map(views::parse_source).collect();
        if let Some(d) = l.detail.as_ref().and_then(views::parse_source)
            && let Some(slot) = out.iter_mut().find(|s| s.id == d.id)
        {
            *slot = d;
        }
        out
    }

    /// 当前选中的出处（真实 / 演示统一）。
    pub fn source_selected(&self) -> Option<views::SourceView> {
        let items = self.sources_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.sources.list.selected.min(items.len() - 1))
            .cloned()
    }

    /// D-10 教学路径配置（真实：`teaching.list.items`；离线：演示）。
    pub fn teaching_view(&self) -> Vec<views::TeachingPathView> {
        if !self.real_mode() {
            return demo_p12::teaching_paths();
        }
        self.teaching
            .list
            .items
            .iter()
            .filter_map(|v| views::parse_teaching_path(v, &self.teaching.node_names))
            .collect()
    }

    /// D-10 选中的配置。
    pub fn teaching_selected(&self) -> Option<views::TeachingPathView> {
        let items = self.teaching_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.teaching.list.selected.min(items.len() - 1))
            .cloned()
    }

    /// D-11 知识节点（真实：`remote.data.nodes`；离线：演示）。
    pub fn knowledge_nodes_view(&self) -> Vec<views::KnowledgeNodeView> {
        if !self.real_mode() {
            return demo_p12::knowledge_nodes();
        }
        self.remote
            .data
            .as_ref()
            .map(|d| {
                d.nodes
                    .iter()
                    .filter_map(views::parse_knowledge_node)
                    .collect()
            })
            .unwrap_or_default()
    }

    /// D-11 知识关系（真实：`remote.data.edges`；离线：演示）。
    pub fn knowledge_edges_view(&self) -> Vec<views::EdgeView> {
        if !self.real_mode() {
            return demo_p12::knowledge_edges();
        }
        self.remote
            .data
            .as_ref()
            .map(|d| d.edges.iter().filter_map(views::parse_edge).collect())
            .unwrap_or_default()
    }

    /// D-11 当前选中节点。
    pub fn knowledge_selected(&self) -> Option<views::KnowledgeNodeView> {
        let items = self.knowledge_nodes_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.knowledge.selected.min(items.len() - 1))
            .cloned()
    }

    /// D-11 某节点的子节点数（`parent_id == id`）。
    pub fn knowledge_child_count(&self, node_id: &str) -> usize {
        self.knowledge_nodes_view()
            .iter()
            .filter(|n| n.parent_id == node_id)
            .count()
    }

    /// D-12 题目（真实：`questions_admin.list.items`（来源 `RemoteData.questions`）+ 详情覆盖；离线：演示）。
    pub fn questions_view(&self) -> Vec<views::QuestionView> {
        if !self.real_mode() {
            return demo_p12::questions();
        }
        let l = &self.questions_admin.list;
        let mut out: Vec<views::QuestionView> =
            l.items.iter().filter_map(views::parse_question).collect();
        if let Some(d) = l.detail.as_ref().and_then(views::parse_question)
            && let Some(slot) = out.iter_mut().find(|q| q.id == d.id)
        {
            *slot = d;
        }
        out
    }

    /// D-12 当前选中的题目。
    pub fn question_selected(&self) -> Option<views::QuestionView> {
        let items = self.questions_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.questions_admin.list.selected.min(items.len() - 1))
            .cloned()
    }

    /// D-13 题型卡（真实：`library.list.items` + 详情覆盖；离线：演示）。
    pub fn question_types_view(&self) -> Vec<views::QuestionTypeView> {
        if !self.real_mode() {
            return demo_p12::question_types();
        }
        let l = &self.library.list;
        let mut out: Vec<views::QuestionTypeView> = l
            .items
            .iter()
            .filter_map(views::parse_question_type)
            .collect();
        if let Some(d) = l.detail.as_ref().and_then(views::parse_question_type)
            && let Some(slot) = out.iter_mut().find(|q| q.id == d.id)
        {
            *slot = d;
        }
        out
    }

    /// D-15 任务（真实：`jobs_admin.list.items`；离线：演示）。
    pub fn jobs_view(&self) -> Vec<views::JobView> {
        if !self.real_mode() {
            return demo_p12::jobs();
        }
        self.jobs_admin
            .list
            .items
            .iter()
            .filter_map(views::parse_job)
            .collect()
    }

    /// D-13 当前选中的题型卡（真实 / 离线统一）。
    pub fn question_type_selected(&self) -> Option<views::QuestionTypeView> {
        let items = self.question_types_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.library.list.selected.min(items.len() - 1))
            .cloned()
    }

    /// D-16 备份（真实：`backups_admin.list.items` + 本次会话校验结果；离线：演示）。
    pub fn backups_view(&self) -> Vec<views::BackupView> {
        if !self.real_mode() {
            let mut items = demo_p12::backups();
            for b in items.iter_mut() {
                if let Some(v) = self.backups_admin.verify.get(&b.id) {
                    b.valid = Some(*v);
                }
            }
            return items;
        }
        self.backups_admin
            .list
            .items
            .iter()
            .filter_map(views::parse_backup)
            .map(|mut b| {
                b.valid = self.backups_admin.verify.get(&b.id).copied();
                b
            })
            .collect()
    }

    /// D-16 当前选中的备份。
    pub fn backup_selected(&self) -> Option<views::BackupView> {
        let items = self.backups_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.backups_admin.list.selected.min(items.len() - 1))
            .cloned()
    }

    /// D-17 选题单（真实：`workshop_admin.list.items` + 详情覆盖；离线：演示）。
    pub fn sheets_view(&self) -> Vec<views::SheetView> {
        if !self.real_mode() {
            return demo_p12::sheets();
        }
        let l = &self.workshop_admin.list;
        let mut out: Vec<views::SheetView> =
            l.items.iter().filter_map(views::parse_sheet).collect();
        if let Some(d) = l.detail.as_ref().and_then(views::parse_sheet)
            && let Some(slot) = out.iter_mut().find(|s| s.id == d.id)
        {
            *slot = d;
        }
        out
    }

    /// D-17 当前选中的选题单。
    pub fn sheet_selected(&self) -> Option<views::SheetView> {
        let items = self.sheets_view();
        if items.is_empty() {
            return None;
        }
        items
            .get(self.workshop_admin.list.selected.min(items.len() - 1))
            .cloned()
    }

    // ---------------- D-09 出处簿 ----------------

    /// 打开新建出处表单（默认：B 级 / 教材 / 仅本地 / 录入人 = 当前登录名）。
    pub fn open_new_source(&mut self) {
        let who = self
            .remote
            .status_username()
            .unwrap_or_else(|| "本机账号".to_owned());
        self.sources.new_open = true;
        self.sources.new_name.clear();
        self.sources.new_level = "B".to_owned();
        self.sources.new_type = "textbook".to_owned();
        self.sources.new_scope = "local_only".to_owned();
        self.sources.new_version.clear();
        self.sources.new_license.clear();
        self.sources.new_entered_by = who;
        self.sources.new_page.clear();
        self.sources.new_chapter.clear();
        self.sources.new_question_no.clear();
        self.sources.new_loc_note.clear();
        self.sources.new_url.clear();
    }

    /// 构造 `POST /sources` 请求体（纯函数，便于单测）。
    pub fn source_create_body(ui: &SourcesUi) -> Result<serde_json::Value, String> {
        let name = ui.new_name.trim();
        if name.is_empty() {
            return Err("来源名称不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let entered_by = ui.new_entered_by.trim();
        if entered_by.is_empty() {
            return Err("录入人不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let opt = |s: &str| {
            let t = s.trim();
            if t.is_empty() {
                serde_json::Value::Null
            } else {
                serde_json::json!(t)
            }
        };
        let mut body = serde_json::json!({
            "level": ui.new_level,
            "source_type": ui.new_type,
            "name": name,
            "locator": {
                "page": opt(&ui.new_page),
                "question_no": opt(&ui.new_question_no),
                "chapter": opt(&ui.new_chapter),
                "section": serde_json::Value::Null,
                "clause": serde_json::Value::Null,
                "note": opt(&ui.new_loc_note),
            },
            "entered_by": entered_by,
            "usage_scope": ui.new_scope,
        });
        if !ui.new_version.trim().is_empty() {
            body["version"] = serde_json::json!(ui.new_version.trim());
        }
        if !ui.new_license.trim().is_empty() {
            body["license_note"] = serde_json::json!(ui.new_license.trim());
        }
        if !ui.new_url.trim().is_empty() {
            body["url"] = serde_json::json!(ui.new_url.trim());
        }
        Ok(body)
    }

    /// 新建出处（真实：`POST /sources`，新条目为草稿；离线不写入）。
    pub fn create_source(&mut self) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法新建出处（已保留输入）");
            return;
        }
        if self.sources.list.busy {
            self.toast.show("上一次出处请求还在途中…");
            return;
        }
        let body = match Self::source_create_body(&self.sources) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::CreateSource { body }) {
            self.sources.list.busy = true;
            self.toast.show("正在新建出处…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 选择出处并（真实模式）拉取详情。
    pub fn select_source(&mut self, idx: usize) {
        let len = self.sources_view().len();
        if len == 0 {
            return;
        }
        let idx = idx.min(len - 1);
        if self.sources.list.selected != idx {
            let l = &mut self.sources.list;
            l.selected = idx;
            l.detail_key.clear();
            l.detail = None;
        }
        self.sources.editing = false;
        self.sources.confirm_delete = false;
        self.ensure_detail(Page::Sources);
    }

    /// 进入编辑态（从选中出处回填名称 / 版本 / 许可备注）。
    pub fn start_source_edit(&mut self) {
        let Some(s) = self.source_selected() else {
            return;
        };
        self.sources.edit_name = s.name.clone();
        self.sources.edit_version = s.version.clone();
        self.sources.edit_license = s.license_note.clone();
        self.sources.editing = true;
    }

    /// 追加核验记录（真实：`POST /sources/{id}/verifications`；演示：本地 toast）。
    pub fn add_source_verification(&mut self) {
        let Some(s) = self.source_selected() else {
            self.toast.show("先选择一条出处");
            return;
        };
        let methods = [
            "independent_recalculation",
            "textbook_cross_check",
            "manual_review",
        ];
        let method = methods[self.sources.ver_method.min(methods.len() - 1)];
        let result = if self.sources.ver_result == 0 {
            "通过"
        } else {
            "不通过"
        };
        let note = self.sources.ver_note.trim().to_owned();
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，核验记录未写入（连接后写服务端）");
            return;
        }
        if self.sources.list.busy {
            self.toast.show("上一次出处请求还在途中…");
            return;
        }
        let who = self
            .remote
            .status_username()
            .unwrap_or_else(|| "demo_admin".to_owned());
        let mut body = serde_json::json!({
            "method": method,
            "result": result,
            "verified_by": who,
        });
        if !note.is_empty() {
            body["note"] = serde_json::json!(note);
        }
        if self.send_cmd(remote::RemoteCommand::AddSourceVerification {
            source_id: s.id.clone(),
            body,
        }) {
            self.sources.list.busy = true;
            self.sources.ver_note.clear();
            self.toast.show("正在追加核验记录…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 保存出处修改（真实：`PATCH /sources/{id}`；演示：本地提示）。
    pub fn save_source_edit(&mut self) {
        let Some(s) = self.source_selected() else {
            return;
        };
        let name = self.sources.edit_name.trim().to_owned();
        if name.is_empty() {
            self.toast.show("来源名称不能为空（422 VALIDATION_ERROR）");
            return;
        }
        self.sources.editing = false;
        if !self.real_mode() {
            self.toast.show("未连接服务端，出处修改未保存");
            return;
        }
        if self.sources.list.busy {
            self.toast.show("上一次出处请求还在途中…");
            return;
        }
        let body = serde_json::json!({
            "name": name,
            "version": self.sources.edit_version.trim(),
            "license_note": self.sources.edit_license.trim(),
        });
        if self.send_cmd(remote::RemoteCommand::UpdateSource {
            source_id: s.id.clone(),
            body,
        }) {
            self.sources.list.busy = true;
            self.toast.show("正在保存出处修改…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 删除当前选中的出处（真实：`DELETE /sources/{id}`）。
    pub fn delete_source(&mut self) {
        self.sources.confirm_delete = false;
        let Some(s) = self.source_selected() else {
            return;
        };
        if !self.real_mode() {
            self.toast.show("未连接服务端，删除未执行");
            return;
        }
        if self.sources.list.busy {
            self.toast.show("上一次出处请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::DeleteSource {
            source_id: s.id.clone(),
        }) {
            self.sources.list.busy = true;
            self.toast.show("正在删除出处…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-10 教学路径配置 ----------------

    /// 打开新建教学路径配置表单。
    pub fn open_new_teaching(&mut self) {
        self.teaching.new_open = true;
        self.teaching.edit_open = false;
        self.teaching.confirm_delete = false;
        self.teaching.new_name.clear();
        self.teaching.new_subject = "physics".to_owned();
        self.teaching.new_description.clear();
    }

    /// 打开编辑配置表单（从选中配置回填名称、说明、规则与覆盖的逐行文本）。
    pub fn start_teaching_edit(&mut self) {
        let Some(cfg) = self.teaching_selected() else {
            return;
        };
        self.teaching.new_open = false;
        self.teaching.confirm_delete = false;
        self.teaching.edit_open = true;
        self.teaching.edit_name = cfg.name.clone();
        self.teaching.edit_description = cfg.description.clone();
        self.teaching.edit_rules = cfg
            .volume_rules
            .iter()
            .map(|r| format!("{}|{}|{}", r.volume, r.path, r.note))
            .collect::<Vec<_>>()
            .join("\n");
        self.teaching.edit_overrides = cfg
            .node_overrides
            .iter()
            .map(|o| format!("{}|{}|{}", o.node_id, o.path, o.note))
            .collect::<Vec<_>>()
            .join("\n");
        self.teaching.edit_key = format!("{}#{}", cfg.id, cfg.version);
    }

    /// 把逐行规则文本解析为 `volume_rules`（每行 `册次|路径|备注`，备注可留空）。
    pub fn teaching_rules_from_text(text: &str) -> Result<Vec<serde_json::Value>, String> {
        let mut out = Vec::new();
        for (i, raw) in text.lines().enumerate() {
            let line = raw.trim();
            if line.is_empty() {
                continue;
            }
            let mut parts = line.splitn(3, '|');
            let volume = parts.next().unwrap_or("").trim();
            let path = parts.next().unwrap_or("").trim();
            let note = parts.next().unwrap_or("").trim();
            if volume.is_empty() {
                return Err(format!("册次规则第 {} 行：册次不能为空", i + 1));
            }
            if !matches!(path, "normal" | "skip" | "pending") {
                return Err(format!(
                    "册次规则第 {} 行：路径只能是 normal / skip / pending",
                    i + 1
                ));
            }
            out.push(serde_json::json!({
                "volume": volume,
                "teaching_path": path,
                "note": if note.is_empty() { serde_json::Value::Null } else { serde_json::json!(note) },
            }));
        }
        Ok(out)
    }

    /// 把逐行覆盖文本解析为 `node_overrides`（每行 `node_id|路径|备注`，备注可留空）。
    pub fn teaching_overrides_from_text(text: &str) -> Result<Vec<serde_json::Value>, String> {
        let mut out = Vec::new();
        for (i, raw) in text.lines().enumerate() {
            let line = raw.trim();
            if line.is_empty() {
                continue;
            }
            let mut parts = line.splitn(3, '|');
            let node_id = parts.next().unwrap_or("").trim();
            let path = parts.next().unwrap_or("").trim();
            let note = parts.next().unwrap_or("").trim();
            if node_id.is_empty() {
                return Err(format!("节点覆盖第 {} 行：节点 ID 不能为空", i + 1));
            }
            if !matches!(path, "normal" | "skip" | "pending") {
                return Err(format!(
                    "节点覆盖第 {} 行：路径只能是 normal / skip / pending",
                    i + 1
                ));
            }
            out.push(serde_json::json!({
                "node_id": node_id,
                "teaching_path": path,
                "note": if note.is_empty() { serde_json::Value::Null } else { serde_json::json!(note) },
            }));
        }
        Ok(out)
    }

    /// 新建教学路径配置（真实：`POST /teaching-paths`）。
    pub fn create_teaching_path(&mut self) {
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法新建教学路径配置（已保留输入）");
            return;
        }
        if self.teaching.list.busy {
            self.toast.show("上一次教学路径请求还在途中…");
            return;
        }
        let name = self.teaching.new_name.trim().to_owned();
        if name.is_empty() {
            self.toast.show("配置名称不能为空（422 VALIDATION_ERROR）");
            return;
        }
        let mut body = serde_json::json!({
            "name": name,
            "subject": self.teaching.new_subject,
            "stage": "senior",
        });
        let desc = self.teaching.new_description.trim();
        if !desc.is_empty() {
            body["description"] = serde_json::json!(desc);
        }
        if self.send_cmd(remote::RemoteCommand::CreateTeachingPath { body }) {
            self.teaching.list.busy = true;
            self.toast.show("正在新建教学路径配置…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 保存教学路径配置编辑（真实：`PATCH /teaching-paths/{id}`）。
    pub fn save_teaching_edit(&mut self) {
        let Some(cfg) = self.teaching_selected() else {
            return;
        };
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法保存教学路径配置（已保留输入）");
            return;
        }
        if self.teaching.list.busy {
            self.toast.show("上一次教学路径请求还在途中…");
            return;
        }
        let name = self.teaching.edit_name.trim().to_owned();
        if name.is_empty() {
            self.toast.show("配置名称不能为空（422 VALIDATION_ERROR）");
            return;
        }
        let rules = match Self::teaching_rules_from_text(&self.teaching.edit_rules) {
            Ok(v) => v,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        let overrides = match Self::teaching_overrides_from_text(&self.teaching.edit_overrides) {
            Ok(v) => v,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        let body = serde_json::json!({
            "name": name,
            "description": self.teaching.edit_description.trim(),
            "volume_rules": rules,
            "node_overrides": overrides,
        });
        if self.send_cmd(remote::RemoteCommand::UpdateTeachingPath {
            path_id: cfg.id.clone(),
            body,
        }) {
            self.teaching.list.busy = true;
            self.teaching.edit_key.clear();
            self.toast.show("正在保存教学路径配置（version+1）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 确认删除当前教学路径配置（真实：`DELETE /teaching-paths/{id}`）。
    pub fn delete_teaching_path(&mut self) {
        self.teaching.confirm_delete = false;
        let Some(cfg) = self.teaching_selected() else {
            return;
        };
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法删除教学路径配置");
            return;
        }
        if self.teaching.list.busy {
            self.toast.show("上一次教学路径请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::DeleteTeachingPath {
            path_id: cfg.id.clone(),
        }) {
            self.teaching.list.busy = true;
            self.toast.show("正在删除教学路径配置…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 选择配置并（真实模式）拉取本地预览。
    pub fn select_teaching_path(&mut self, idx: usize) {
        let len = self.teaching_view().len();
        if len == 0 {
            return;
        }
        let idx = idx.min(len - 1);
        if self.teaching.list.selected != idx {
            self.teaching.list.selected = idx;
            self.teaching.preview = None;
            self.teaching.previewed_id.clear();
            self.teaching.applied = None;
            self.teaching.apply_error = None;
        }
        self.request_teaching_preview();
    }

    /// 请求本地预览（真实：`POST /teaching-paths/{id}/apply-preview`）。
    pub fn request_teaching_preview(&mut self) {
        if !self.real_mode() || self.teaching.preview_busy {
            return;
        }
        let Some(cfg) = self.teaching_selected() else {
            return;
        };
        if self.send_cmd(remote::RemoteCommand::ApplyPreview {
            path_id: cfg.id.clone(),
        }) {
            self.teaching.preview_busy = true;
            self.teaching.preview_error = None;
            self.teaching.previewed_id = cfg.id;
        }
    }

    /// 请求应用（真实：`POST /teaching-paths/{id}/apply`；演示：toast）。
    pub fn apply_teaching_path(&mut self) {
        let Some(cfg) = self.teaching_selected() else {
            self.toast.show("先选择一份教学路径配置");
            return;
        };
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，未执行 apply（连接后写节点并写审计）");
            return;
        }
        if self.teaching.apply_busy {
            self.toast.show("上一次 apply 还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::ApplyTeachingPath {
            path_id: cfg.id.clone(),
        }) {
            self.teaching.apply_busy = true;
            self.teaching.apply_error = None;
            self.toast.show("正在应用教学路径（单事务 · 写审计）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-11 知识库管理 ----------------

    /// 打开新建节点表单。
    pub fn open_new_knowledge(&mut self) {
        self.knowledge.new_open = true;
        self.knowledge.pick_parent = false;
        self.knowledge.new_name.clear();
        self.knowledge.new_type = "knowledge_point".to_owned();
        self.knowledge.new_subject = "physics".to_owned();
        self.knowledge.new_stage = "senior".to_owned();
        self.knowledge.new_path = "normal".to_owned();
        self.knowledge.new_parent.clear();
        self.knowledge.new_note.clear();
    }

    /// 构造 `POST /knowledge-nodes` 请求体（纯函数，便于单测）。
    pub fn knowledge_create_body(ui: &KnowledgeUi) -> Result<serde_json::Value, String> {
        let name = ui.new_name.trim();
        if name.is_empty() {
            return Err("节点名称不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let note = ui.new_note.trim();
        let parent = ui.new_parent.trim();
        Ok(serde_json::json!({
            "name": name,
            "subject": if ui.new_subject.is_empty() { "physics" } else { ui.new_subject.as_str() },
            "stage": if ui.new_stage.is_empty() { "senior" } else { ui.new_stage.as_str() },
            "node_type": if ui.new_type.is_empty() { "knowledge_point" } else { ui.new_type.as_str() },
            "parent_id": if parent.is_empty() { serde_json::Value::Null } else { serde_json::json!(parent) },
            "teaching_path": if ui.new_path.is_empty() { "normal" } else { ui.new_path.as_str() },
            "description": {
                "concept": "",
                "formula": serde_json::Value::Null,
                "applicable_conditions": serde_json::Value::Null,
                "common_mistakes": [],
                "note": if note.is_empty() { serde_json::Value::Null } else { serde_json::json!(note) },
            },
        }))
    }

    /// 新建知识节点（真实：`POST /knowledge-nodes`，新节点为草稿）。
    pub fn create_knowledge_node(&mut self) {
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法新建知识节点（已保留输入）");
            return;
        }
        if self.knowledge.busy {
            self.toast.show("上一次节点请求还在途中…");
            return;
        }
        let body = match Self::knowledge_create_body(&self.knowledge) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::CreateKnowledgeNode { body }) {
            self.knowledge.busy = true;
            self.toast.show("正在新建知识节点…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 把选中节点的当前值填进编辑表单（同一 `id#version` 不重复覆盖用户输入）。
    pub fn sync_knowledge_edit(&mut self) {
        let Some(n) = self.knowledge_selected() else {
            return;
        };
        let key = format!("{}#{}", n.id, n.version);
        if self.knowledge.edit_key == key {
            return;
        }
        self.knowledge.edit_key = key;
        self.knowledge.edit_name = n.name;
        self.knowledge.edit_type = if n.node_type.is_empty() {
            "knowledge_point".to_owned()
        } else {
            n.node_type
        };
        self.knowledge.edit_subject = n.subject;
        self.knowledge.edit_stage = n.stage;
        self.knowledge.edit_path = n.teaching_path;
        self.knowledge.edit_note = n.note;
        self.knowledge.edit_parent = n.parent_id;
        self.knowledge.confirm_delete = false;
        self.knowledge.delete_input.clear();
    }

    /// 选择知识节点。
    pub fn select_knowledge(&mut self, idx: usize) {
        let len = self.knowledge_nodes_view().len();
        if len == 0 {
            return;
        }
        let idx = idx.min(len - 1);
        if self.knowledge.selected != idx {
            self.knowledge.selected = idx;
            self.knowledge.edit_key.clear();
            self.knowledge.edge_to = 0;
        }
        self.sync_knowledge_edit();
    }

    /// 保存节点修改（真实：`PATCH /knowledge-nodes/{id}`；不含 status 字段，编辑表单不画状态）。
    pub fn save_knowledge_node(&mut self) {
        self.sync_knowledge_edit();
        let Some(n) = self.knowledge_selected() else {
            return;
        };
        let name = self.knowledge.edit_name.trim().to_owned();
        if name.is_empty() {
            self.toast.show("节点名称不能为空（422 VALIDATION_ERROR）");
            return;
        }
        if !self.real_mode() {
            self.toast.show("未连接服务端，节点修改未保存");
            return;
        }
        if self.knowledge.busy {
            self.toast.show("上一次节点请求还在途中…");
            return;
        }
        let mut body = serde_json::json!({
            "name": name,
            "node_type": self.knowledge.edit_type,
            "subject": self.knowledge.edit_subject,
            "stage": self.knowledge.edit_stage,
            "teaching_path": self.knowledge.edit_path,
        });
        let parent = self.knowledge.edit_parent.trim().to_owned();
        body["parent_id"] = if parent.is_empty() {
            serde_json::Value::Null
        } else {
            serde_json::json!(parent)
        };
        // description 是严格子模型（5 个子字段全部必填）：仅当原对象五键齐全时整对象带回（只改 note）。
        if let Some(orig) = self
            .remote
            .data
            .as_ref()
            .and_then(|d| d.nodes.get(self.knowledge.selected))
            .and_then(|v| v.get("description"))
            .and_then(|x| x.as_object())
            && [
                "concept",
                "formula",
                "applicable_conditions",
                "common_mistakes",
                "note",
            ]
            .iter()
            .all(|k| orig.contains_key(*k))
        {
            let mut desc = orig.clone();
            desc.insert(
                "note".to_owned(),
                serde_json::json!(self.knowledge.edit_note.trim()),
            );
            body["description"] = serde_json::Value::Object(desc);
        }
        if self.send_cmd(remote::RemoteCommand::UpdateKnowledgeNode {
            node_id: n.id.clone(),
            body,
        }) {
            self.knowledge.busy = true;
            self.toast.show("正在保存知识节点修改…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 打开删除确认弹窗（清空确认输入）。
    pub fn request_delete_knowledge(&mut self) {
        if self.knowledge_selected().is_none() {
            return;
        }
        self.knowledge.confirm_delete = true;
        self.knowledge.delete_input.clear();
    }

    /// 有子节点时删除会被服务端拒绝的原因（`None` = 无子节点可删）。
    pub fn delete_knowledge_blocked(&self) -> Option<String> {
        let n = self.knowledge_selected()?;
        let children = self.knowledge_child_count(&n.id);
        if children == 0 {
            None
        } else {
            Some(format!(
                "该节点有 {children} 个子节点：服务端将返回 409 KNOWLEDGE_NODE_HAS_CHILDREN，节点与子节点、关系边全部保留；请先迁移或删除子节点"
            ))
        }
    }

    /// 确认删除节点（真实：`DELETE /knowledge-nodes/{id}`；有子节点时服务端 409 全部保留）。
    pub fn confirm_delete_knowledge(&mut self) {
        let Some(n) = self.knowledge_selected() else {
            self.knowledge.confirm_delete = false;
            return;
        };
        if let Some(why) = self.delete_knowledge_blocked() {
            self.toast.show(why);
            return;
        }
        if self.knowledge.delete_input.trim() != n.name {
            self.toast
                .show("确认输入与节点名称不一致：请输入完整节点名称");
            return;
        }
        self.knowledge.confirm_delete = false;
        self.knowledge.delete_input.clear();
        if !self.real_mode() {
            self.toast.show("未连接服务端，删除未执行");
            return;
        }
        if self.knowledge.busy {
            self.toast.show("上一次节点请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::DeleteKnowledgeNode {
            node_id: n.id.clone(),
        }) {
            self.knowledge.busy = true;
            self.toast
                .show("正在删除节点（无子节点成功并级联删关系边；有子节点 409 全部保留）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 添加关系（真实：`POST /knowledge-edges`，from = 选中节点）。
    pub fn add_knowledge_edge(&mut self) {
        let Some(from) = self.knowledge_selected() else {
            return;
        };
        let nodes = self.knowledge_nodes_view();
        let Some(to) = nodes.get(self.knowledge.edge_to.min(nodes.len().saturating_sub(1))) else {
            self.toast.show("先选择目标节点");
            return;
        };
        if to.id == from.id {
            self.toast
                .show("SELF_LOOP_EDGE（422）：from 与 to 不能是同一节点");
            return;
        }
        let rel = views::RELATION_TYPES[self.knowledge.edge_relation % views::RELATION_TYPES.len()];
        if !self.real_mode() {
            self.toast.show("未连接服务端，未添加关系");
            return;
        }
        if self.knowledge.busy {
            self.toast.show("上一次节点请求还在途中…");
            return;
        }
        let body = serde_json::json!({
            "from_node_id": from.id,
            "to_node_id": to.id,
            "relation_type": rel,
        });
        if self.send_cmd(remote::RemoteCommand::CreateKnowledgeEdge { body }) {
            self.knowledge.busy = true;
            self.toast.show("正在添加关系…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 删除一条关系（真实：`DELETE /knowledge-edges/{id}`）。
    pub fn delete_knowledge_edge(&mut self, edge_id: &str) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，未删除关系");
            return;
        }
        if self.knowledge.busy {
            self.toast.show("上一次节点请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::DeleteKnowledgeEdge {
            edge_id: edge_id.to_owned(),
        }) {
            self.knowledge.busy = true;
            self.toast.show("正在删除关系…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-12 题库管理 ----------------

    /// 打开新建题目表单。
    pub fn open_new_question(&mut self) {
        let qa = &mut self.questions_admin;
        qa.new_open = true;
        qa.editing = false;
        qa.duplicate = false;
        qa.new_subject = "physics".to_owned();
        qa.new_form = "choice".to_owned();
        qa.new_difficulty = "basic".to_owned();
        qa.new_stem.clear();
        qa.new_answer.clear();
        qa.new_analysis.clear();
        qa.new_knowledge.clear();
    }

    /// 构造 `POST /questions` 请求体（纯函数，便于单测）。
    pub fn question_create_body(ui: &QuestionsUi) -> Result<serde_json::Value, String> {
        let stem = ui.new_stem.trim();
        if stem.is_empty() {
            return Err("题干不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let answer = ui.new_answer.trim();
        if answer.is_empty() {
            return Err("答案不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let mut body = serde_json::json!({
            "subject": if ui.new_subject.is_empty() { "physics" } else { ui.new_subject.as_str() },
            "question_form": if ui.new_form.is_empty() { "choice" } else { ui.new_form.as_str() },
            "difficulty": if ui.new_difficulty.is_empty() { "basic" } else { ui.new_difficulty.as_str() },
            "stem": {"text": stem, "latex": [], "figure_refs": []},
            "answer": answer,
            "knowledge_points": split_tags(&ui.new_knowledge),
        });
        if !ui.new_analysis.trim().is_empty() {
            body["analysis"] = serde_json::json!({
                "steps": analysis_steps_json(&ui.new_analysis),
                "note": serde_json::Value::Null,
            });
        }
        Ok(body)
    }

    /// 新建题目（真实：`POST /questions`，新题目为草稿；离线不写入）。
    pub fn create_question(&mut self) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法新建题目（已保留输入）");
            return;
        }
        if self.questions_admin.list.busy {
            self.toast.show("上一次题目请求还在途中…");
            return;
        }
        let body = match Self::question_create_body(&self.questions_admin) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::CreateQuestion { body }) {
            self.questions_admin.list.busy = true;
            self.toast.show("正在新建题目…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 进入题目编辑态（从选中题目回填题干 / 答案 / 解析 / 题型 / 难度 / 知识点）。
    pub fn start_question_edit(&mut self) {
        let Some(q) = self.question_selected() else {
            return;
        };
        let qa = &mut self.questions_admin;
        qa.editing = true;
        qa.new_open = false;
        qa.duplicate = false;
        qa.edit_stem = q.stem_text.clone();
        qa.edit_answer = q.answer.clone();
        qa.edit_analysis = q.analysis_steps.join("\n");
        qa.edit_form = if q.question_form.is_empty() {
            "choice".to_owned()
        } else {
            q.question_form.clone()
        };
        qa.edit_difficulty = if q.difficulty.is_empty() {
            "basic".to_owned()
        } else {
            q.difficulty.clone()
        };
        qa.edit_knowledge = q.knowledge_points.join("、");
    }

    /// 退出题目编辑态。
    pub fn cancel_question_edit(&mut self) {
        self.questions_admin.editing = false;
    }

    /// 构造 `PATCH /questions/{id}` 请求体（只带可编辑字段；`stem` 三个子字段齐全）。
    pub fn question_edit_body(
        ui: &QuestionsUi,
        q: &views::QuestionView,
    ) -> Result<serde_json::Value, String> {
        let stem = ui.edit_stem.trim();
        if stem.is_empty() {
            return Err("题干不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let answer = ui.edit_answer.trim();
        if answer.is_empty() {
            return Err("答案不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        Ok(serde_json::json!({
            "stem": {
                "text": stem,
                "latex": q.stem_latex,
                "figure_refs": q.stem_figure_refs,
            },
            "answer": answer,
            "question_form": if ui.edit_form.is_empty() { "choice" } else { ui.edit_form.as_str() },
            "difficulty": if ui.edit_difficulty.is_empty() { "basic" } else { ui.edit_difficulty.as_str() },
            "knowledge_points": split_tags(&ui.edit_knowledge),
            "analysis": {
                "steps": analysis_steps_json(&ui.edit_analysis),
                "note": serde_json::Value::Null,
            },
        }))
    }

    /// 保存题目修改（真实：`PATCH /questions/{id}`；409 `QUESTION_DUPLICATE` 打开重复弹窗）。
    pub fn save_question_edit(&mut self) {
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法保存题目修改（已保留输入）");
            return;
        }
        if self.questions_admin.list.busy {
            self.toast.show("上一次题目请求还在途中…");
            return;
        }
        let Some(q) = self.question_selected() else {
            return;
        };
        let body = match Self::question_edit_body(&self.questions_admin, &q) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::UpdateQuestion {
            question_id: q.id.clone(),
            body,
        }) {
            self.questions_admin.list.busy = true;
            self.toast.show("正在保存题目修改…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 选择题目并（真实模式）拉取详情。
    pub fn select_question(&mut self, idx: usize) {
        let len = self.questions_view().len();
        if len == 0 {
            return;
        }
        let idx = idx.min(len - 1);
        if self.questions_admin.list.selected != idx {
            let l = &mut self.questions_admin.list;
            l.selected = idx;
            l.detail_key.clear();
            l.detail = None;
        }
        self.ensure_detail(Page::QuestionsAdmin);
    }

    /// 删除当前题目（真实：`DELETE /questions/{id}`；有变式子题 409 QUESTION_HAS_VARIANTS）。
    pub fn delete_question(&mut self) {
        let Some(q) = self.question_selected() else {
            return;
        };
        if !self.real_mode() {
            self.toast.show("未连接服务端，删除未执行");
            return;
        }
        if self.questions_admin.list.busy {
            self.toast.show("上一次题目请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::DeleteQuestion {
            question_id: q.id.clone(),
        }) {
            self.questions_admin.list.busy = true;
            self.toast
                .show("正在删除题目（有变式子题时服务端会 409 QUESTION_HAS_VARIANTS）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-13 万卷库 · 题型卡 ----------------

    /// 打开新建题型卡表单。
    pub fn open_new_question_type(&mut self) {
        let l = &mut self.library;
        l.new_open = true;
        l.editing = false;
        l.pick_sheet = false;
        l.new_name.clear();
        l.new_subject = "physics".to_owned();
        l.new_freq = "medium".to_owned();
        l.new_dmin = "basic".to_owned();
        l.new_dmax = "medium".to_owned();
        l.new_knowledge.clear();
        l.new_methods.clear();
        l.new_signals.clear();
        l.new_sim_stem.clear();
        l.new_sim_known.clear();
        l.new_sim_cond.clear();
        l.new_sim_style.clear();
        l.new_traps.clear();
        l.new_mistakes.clear();
        l.new_norms.clear();
    }

    /// 构造 `POST /question-types` 请求体（必填子模型齐全；空串字段允许）。
    pub fn question_type_create_body(ui: &LibraryUi) -> Result<serde_json::Value, String> {
        let name = ui.new_name.trim();
        if name.is_empty() {
            return Err("题型名称不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        Ok(serde_json::json!({
            "name": name,
            "subject": if ui.new_subject.is_empty() { "physics" } else { ui.new_subject.as_str() },
            "applicable_forms": [],
            "knowledge_points": split_tags(&ui.new_knowledge),
            "thinking_methods": split_tags(&ui.new_methods),
            "question_signals": split_tags(&ui.new_signals),
            "similarity_points": {
                "stem_structure": ui.new_sim_stem.trim(),
                "known_asked": ui.new_sim_known.trim(),
                "key_conditions": ui.new_sim_cond.trim(),
                "asking_style": ui.new_sim_style.trim(),
                "common_traps": split_tags(&ui.new_traps),
            },
            "solution_flow": [],
            "pitfalls_and_norms": {
                "common_mistakes": split_tags(&ui.new_mistakes),
                "normative_requirements": split_tags(&ui.new_norms),
            },
            "difficulty_range": {
                "min": if ui.new_dmin.is_empty() { "basic" } else { ui.new_dmin.as_str() },
                "max": if ui.new_dmax.is_empty() { "medium" } else { ui.new_dmax.as_str() },
            },
            "exam_frequency": if ui.new_freq.is_empty() { "unknown" } else { ui.new_freq.as_str() },
            "typical_question_ids": [],
            "sources": [],
        }))
    }

    /// 新建题型卡草稿（真实：`POST /question-types`）。
    pub fn create_question_type(&mut self) {
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法新建题型卡（已保留输入）");
            return;
        }
        if self.library.list.busy {
            self.toast.show("上一次题型卡请求还在途中…");
            return;
        }
        let body = match Self::question_type_create_body(&self.library) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::CreateQuestionType { body }) {
            self.library.list.busy = true;
            self.toast.show("正在新建题型卡…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 进入题型卡编辑态（从选中题型卡回填可编辑字段）。
    pub fn start_question_type_edit(&mut self) {
        let Some(t) = self.question_type_selected() else {
            return;
        };
        let l = &mut self.library;
        l.editing = true;
        l.new_open = false;
        l.pick_sheet = false;
        l.edit_name = t.name.clone();
        l.edit_knowledge = t.knowledge_points.join("、");
        l.edit_methods = t.thinking_methods.join("、");
        l.edit_signals = t.question_signals.join("、");
        l.edit_freq = if t.exam_frequency.is_empty() {
            "unknown".to_owned()
        } else {
            t.exam_frequency.clone()
        };
    }

    /// 退出题型卡编辑态。
    pub fn cancel_question_type_edit(&mut self) {
        self.library.editing = false;
    }

    /// 保存题型卡修改（真实：`PATCH /question-types/{id}`；仅 draft / rejected 可改）。
    pub fn save_question_type_edit(&mut self) {
        let Some(t) = self.question_type_selected() else {
            return;
        };
        if !matches!(t.status.as_str(), "draft" | "rejected") {
            self.toast.show(format!(
                "当前状态「{}」不可编辑：仅草稿 / 驳回状态可改（409 CONTENT_NOT_EDITABLE）",
                remote::status_zh(&t.status)
            ));
            return;
        }
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法保存题型卡修改（已保留输入）");
            return;
        }
        if self.library.list.busy {
            self.toast.show("上一次题型卡请求还在途中…");
            return;
        }
        let name = self.library.edit_name.trim().to_owned();
        if name.is_empty() {
            self.toast.show("题型名称不能为空（422 VALIDATION_ERROR）");
            return;
        }
        let body = serde_json::json!({
            "name": name,
            "knowledge_points": split_tags(&self.library.edit_knowledge),
            "thinking_methods": split_tags(&self.library.edit_methods),
            "question_signals": split_tags(&self.library.edit_signals),
            "exam_frequency": self.library.edit_freq,
        });
        if self.send_cmd(remote::RemoteCommand::UpdateQuestionType {
            type_id: t.id.clone(),
            body,
        }) {
            self.library.list.busy = true;
            self.toast.show("正在保存题型卡修改…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 可加入的选题单列表（真实：已加载的选题单；离线：示例选题单）。
    pub fn available_sheets(&self) -> Vec<(String, String)> {
        if self.real_mode() {
            self.workshop_admin
                .list
                .items
                .iter()
                .filter_map(views::parse_sheet)
                .map(|s| (s.id, s.title))
                .collect()
        } else {
            demo_p12::sheets()
                .into_iter()
                .map(|s| (s.id, s.title))
                .collect()
        }
    }

    /// 打开「加入选题单」选择框（题型卡的典型例题 → 选题单）。
    pub fn open_question_type_sheet_pick(&mut self) {
        let Some(t) = self.question_type_selected() else {
            return;
        };
        if t.typical_question_ids.is_empty() {
            self.toast
                .show("该题型卡没有典型例题：先补充典型例题后再加入选题单");
            return;
        }
        self.library.new_open = false;
        self.library.editing = false;
        self.library.pick_sheet = true;
        self.library.pick_question = 0;
        self.library.pick_target = 0;
        if self.real_mode()
            && !self.workshop_admin.list.loaded
            && !self.workshop_admin.list.loading
            && self.send_cmd(remote::RemoteCommand::LoadSheets)
        {
            self.workshop_admin.list.loading = true;
        }
    }

    /// 把题型卡的典型例题加入所选选题单（`POST /selection-sheets/{id}/items`，幂等）。
    pub fn add_question_type_to_sheet(&mut self) {
        let Some(t) = self.question_type_selected() else {
            return;
        };
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法写入选题单（请先在设置页连接服务端）");
            return;
        }
        if self.library.list.busy {
            self.toast.show("上一次请求还在途中…");
            return;
        }
        let Some(qid) = t
            .typical_question_ids
            .get(
                self.library
                    .pick_question
                    .min(t.typical_question_ids.len().saturating_sub(1)),
            )
            .cloned()
        else {
            self.toast.show("该题型卡没有典型例题");
            return;
        };
        let sheets = self.available_sheets();
        let Some((sheet_id, _title)) = sheets
            .get(self.library.pick_target.min(sheets.len().saturating_sub(1)))
            .cloned()
        else {
            self.toast.show("还没有选题单：请先到卷轴工坊新建选题单");
            return;
        };
        if self.send_cmd(remote::RemoteCommand::AddSheetItem {
            sheet_id,
            question_id: qid,
            order: None,
        }) {
            self.library.list.busy = true;
            self.toast.show("正在加入选题单…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 选择题型卡并（真实模式）拉取详情。
    pub fn select_question_type(&mut self, idx: usize) {
        let len = self.question_types_view().len();
        if len == 0 {
            return;
        }
        let idx = idx.min(len - 1);
        if self.library.list.selected != idx {
            let l = &mut self.library.list;
            l.selected = idx;
            l.detail_key.clear();
            l.detail = None;
        }
        self.ensure_detail(Page::Library);
    }

    // ---------------- D-15 任务队列 ----------------

    /// D-14：真实账号列表（未连接 / 非管理员为空）。
    pub fn admin_users_view(&self) -> Vec<views::AdminUserView> {
        if !self.real_mode() {
            return Vec::new();
        }
        self.accounts
            .list
            .items
            .iter()
            .filter_map(views::parse_admin_user)
            .collect()
    }

    /// D-14：调整账号角色（真实：`PATCH /admin/users/{id}`，仅 admin；不能移除最后一个 admin）。
    pub fn set_user_role(&mut self, user_id: &str, role: &str) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法调整账号角色");
            return;
        }
        if self.remote_role() != "admin" {
            self.toast.show("仅管理员可调整账号角色（403 FORBIDDEN）");
            return;
        }
        if self.accounts.list.busy {
            self.toast.show("上一次账号请求还在途中…");
            return;
        }
        if !matches!(role, "admin" | "member") {
            self.toast.show("角色参数不合法");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::UpdateUserRole {
            user_id: user_id.to_owned(),
            role: role.to_owned(),
        }) {
            self.accounts.list.busy = true;
            self.toast.show("正在调整账号角色…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// D-15：打开新建任务表单。
    pub fn open_new_job(&mut self) {
        self.jobs_admin.new_open = true;
        self.jobs_admin.new_type = "noop".to_owned();
        self.jobs_admin.new_idempotency.clear();
        self.jobs_admin.new_payload_ref.clear();
    }

    /// 构造 `POST /jobs` 请求体（纯函数，便于单测）。
    pub fn job_create_body(ui: &JobsUi) -> Result<serde_json::Value, String> {
        let job_type = ui.new_type.trim();
        if job_type.is_empty() {
            return Err("任务类型不能为空（422 VALIDATION_ERROR）".to_owned());
        }
        let mut body = serde_json::json!({"type": job_type});
        let key = ui.new_idempotency.trim();
        if !key.is_empty() {
            body["idempotency_key"] = serde_json::json!(key);
        }
        let payload = ui.new_payload_ref.trim();
        if !payload.is_empty() {
            body["payload_ref"] = serde_json::json!(payload);
        }
        Ok(body)
    }

    /// D-15：新建任务（真实：`POST /jobs`；幂等键一致时返回既有任务）。
    pub fn create_job(&mut self) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法新建任务（已保留输入）");
            return;
        }
        if self.jobs_admin.list.busy {
            self.toast.show("上一次任务请求还在途中…");
            return;
        }
        let body = match Self::job_create_body(&self.jobs_admin) {
            Ok(b) => b,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::CreateJob { body }) {
            self.jobs_admin.list.busy = true;
            self.toast.show("正在创建任务…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// D-14：刷新当前登录身份（`GET /auth/me`；真实模式）。
    pub fn whoami(&mut self) {
        if self.send_cmd(remote::RemoteCommand::WhoAmI) {
            self.toast.show("正在读取 /auth/me…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 取消任务（仅 queued / running；终态 409 JOB_NOT_CANCELLABLE）。
    pub fn cancel_job(&mut self, job_id: &str, status: &str) {
        if !matches!(status, "queued" | "running") {
            self.toast
                .show("仅 queued / running 可取消（终态 409 JOB_NOT_CANCELLABLE）");
            return;
        }
        if !self.real_mode() {
            self.toast.show("未连接服务端，取消未执行");
            return;
        }
        if self.jobs_admin.list.busy {
            self.toast.show("上一次任务请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::CancelJob {
            job_id: job_id.to_owned(),
        }) {
            self.jobs_admin.list.busy = true;
            self.toast.show("正在取消任务…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 重试失败任务（仅 failed；其它 409 JOB_NOT_RETRYABLE）。
    pub fn retry_job(&mut self, job_id: &str, status: &str) {
        if status != "failed" {
            self.toast
                .show("仅 failed 可重试（其它 409 JOB_NOT_RETRYABLE）");
            return;
        }
        if !self.real_mode() {
            self.toast.show("未连接服务端，重试未执行");
            return;
        }
        if self.jobs_admin.list.busy {
            self.toast.show("上一次任务请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::RetryJob {
            job_id: job_id.to_owned(),
        }) {
            self.jobs_admin.list.busy = true;
            self.toast.show("正在重试失败任务（重新入队）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-16 备份与恢复 ----------------

    /// 创建备份（真实：`POST /backups`，仅 admin）。
    pub fn create_backup(&mut self) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，未创建备份");
            return;
        }
        if self.backups_admin.list.busy {
            self.toast.show("上一次备份请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::CreateBackup) {
            self.backups_admin.list.busy = true;
            self.toast
                .show("正在创建备份（SQLite + 资产目录一致备份并立即校验）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 校验备份（真实：`POST /backups/verify`；损坏仍 200 + `valid=false`，界面按 valid 显示）。
    pub fn verify_backup(&mut self, backup_id: &str) {
        if !self.real_mode() {
            let valid = backup_id != "bk_demo05";
            self.backups_admin
                .verify
                .insert(backup_id.to_owned(), valid);
            self.toast.show(if valid {
                "离线示例：校验通过（valid=true）"
            } else {
                "离线示例：校验失败（valid=false · BACKUP_CORRUPT）"
            });
            return;
        }
        if self.backups_admin.list.busy {
            self.toast.show("上一次备份请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::VerifyBackup {
            backup_id: backup_id.to_owned(),
        }) {
            self.backups_admin.list.busy = true;
            self.toast.show("正在校验备份…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 执行 HTTP 受控恢复（仅 admin；只写 `restore/<target_name>`，不覆盖运行库；需 valid=true）。
    pub fn restore_backup(&mut self) {
        let Some(b) = self.backup_selected() else {
            return;
        };
        let valid = self.backups_admin.verify.get(&b.id).copied().or(b.valid);
        match valid {
            Some(true) => {}
            Some(false) => {
                self.toast
                    .show("校验失败（valid=false）的备份不可恢复：先修复或换一个备份");
                return;
            }
            None => {
                self.toast
                    .show("尚未校验：先点「校验」，valid=true 才可恢复");
                return;
            }
        }
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，未执行受控恢复（只写 restore/<target_name>，不覆盖运行库）");
            return;
        }
        if self.backups_admin.list.busy {
            self.toast.show("上一次备份请求还在途中…");
            return;
        }
        let target = self.backups_admin.target_name.trim().to_owned();
        let target_name = if target.is_empty() {
            None
        } else {
            Some(target)
        };
        if self.send_cmd(remote::RemoteCommand::RestoreBackup {
            backup_id: b.id.clone(),
            target_name,
        }) {
            self.backups_admin.list.busy = true;
            self.toast
                .show("正在恢复到受控恢复目录（不覆盖运行库；confirm=RESTORE）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-17 卷轴工坊 ----------------

    /// 打开「从题库加入」表单。
    pub fn open_sheet_add(&mut self) {
        if self.sheet_selected().is_none() {
            self.toast.show("先选择一张选题单");
            return;
        }
        self.workshop_admin.add_open = true;
        self.workshop_admin.add_pick = 0;
        self.workshop_admin.add_order.clear();
    }

    /// 解析插入位置：空 → `None`（追加末尾）；否则 1..=1000 的整数。
    pub fn parse_sheet_order(text: &str) -> Result<Option<i64>, String> {
        let t = text.trim();
        if t.is_empty() {
            return Ok(None);
        }
        match t.parse::<i64>() {
            Ok(n) if (1..=1000).contains(&n) => Ok(Some(n)),
            _ => Err("插入位置需为 1..1000 的整数（留空 = 追加到末尾）".to_owned()),
        }
    }

    /// 从题库选一道题加入当前选题单（真实：`POST /selection-sheets/{id}/items`）。
    pub fn add_sheet_item(&mut self) {
        let Some(s) = self.sheet_selected() else {
            return;
        };
        if !self.real_mode() {
            self.toast
                .show("未连接服务端，无法修改选题单（已保留输入）");
            return;
        }
        if self.workshop_admin.list.busy {
            self.toast.show("上一次选题单请求还在途中…");
            return;
        }
        let questions = self.questions_view();
        let Some(q) = questions.get(
            self.workshop_admin
                .add_pick
                .min(questions.len().saturating_sub(1)),
        ) else {
            self.toast.show("题库为空：请先到「题库管理」刷新题目列表");
            return;
        };
        let order = match Self::parse_sheet_order(&self.workshop_admin.add_order) {
            Ok(o) => o,
            Err(e) => {
                self.toast.show(e);
                return;
            }
        };
        if self.send_cmd(remote::RemoteCommand::AddSheetItem {
            sheet_id: s.id.clone(),
            question_id: q.id.clone(),
            order,
        }) {
            self.workshop_admin.list.busy = true;
            self.toast.show("正在加入选题单…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 从当前选题单移除一道题（真实：`DELETE /selection-sheets/{id}/items/{question_id}`）。
    pub fn remove_sheet_item(&mut self, sheet_id: &str, question_id: &str) {
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法修改选题单");
            return;
        }
        if self.workshop_admin.list.busy {
            self.toast.show("上一次选题单请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::RemoveSheetItem {
            sheet_id: sheet_id.to_owned(),
            question_id: question_id.to_owned(),
        }) {
            self.workshop_admin.list.busy = true;
            self.toast.show("正在移除条目…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 构造 A4 预览请求体（`POST /print/preview`：模板 a4_sheet、target a4）。
    pub fn print_preview_body(s: &views::SheetView) -> serde_json::Value {
        let title: String = if s.title.trim().is_empty() {
            "选题单".chars().collect()
        } else {
            s.title.trim().chars().take(60).collect()
        };
        let total: f64 = s.items.iter().map(|i| i.estimated_score).sum();
        let subtitle: String = format!("{} 题 · 总分估计 {}", s.items.len(), views::fmt_num(total))
            .chars()
            .take(120)
            .collect();
        let questions: Vec<String> = s
            .items
            .iter()
            .take(30)
            .map(|it| {
                let stem = it.stem_text.trim();
                let body: String = if stem.is_empty() {
                    format!("题目 {}", it.question_id)
                } else {
                    stem.to_owned()
                };
                format!(
                    "{}. {}",
                    it.order,
                    body.chars().take(180).collect::<String>()
                )
            })
            .collect();
        let notes: String = "先独立作答，再对照笔记检查；把仍不确定的地方圈出来。"
            .chars()
            .take(500)
            .collect();
        serde_json::json!({
            "template_id": "a4_sheet",
            "target": "a4",
            "payload": {
                "title": title,
                "subtitle": subtitle,
                "questions": questions,
                "notes": notes,
            },
        })
    }

    /// 生成 A4 预览（真实：`POST /print/preview`，无状态渲染、不落库、不直接打印）。
    pub fn request_print_preview(&mut self) {
        let Some(s) = self.sheet_selected() else {
            self.toast.show("先选择一张选题单");
            return;
        };
        if !self.real_mode() {
            self.toast.show("未连接服务端，无法生成 A4 预览");
            return;
        }
        if self.workshop_admin.list.busy || self.workshop_admin.print_busy {
            self.toast.show("上一次请求还在途中…");
            return;
        }
        let body = Self::print_preview_body(&s);
        if self.send_cmd(remote::RemoteCommand::PrintPreview { body }) {
            self.workshop_admin.print_busy = true;
            self.workshop_admin.print_error = None;
            self.toast.show("正在生成 A4 预览…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    /// 填充演示态的四阶矩阵勾选（默认与演示矩阵一致：5 格）。
    pub fn seed_workshop(&mut self) {
        if self.workshop_admin.seeded {
            return;
        }
        self.workshop_admin.seeded = true;
        let mut cells = Vec::new();
        for (r, row) in demo_p12::MATRIX.iter().enumerate() {
            for (c, cell) in row.iter().enumerate() {
                if cell.selected {
                    cells.push((r, c));
                }
            }
        }
        self.workshop_admin.selected_cells = cells;
    }

    /// 选择选题单并（真实模式）拉取详情。
    pub fn select_sheet(&mut self, idx: usize) {
        let len = self.sheets_view().len();
        if len == 0 {
            return;
        }
        let idx = idx.min(len - 1);
        if self.workshop_admin.list.selected != idx {
            let l = &mut self.workshop_admin.list;
            l.selected = idx;
            l.detail_key.clear();
            l.detail = None;
            self.workshop_admin.assemble = None;
            self.workshop_admin.assemble_error = None;
        }
        self.ensure_detail(Page::Workshop);
    }

    /// 勾选 / 取消四阶矩阵一格（`§5` 概念扩展：勾选只表示「排入本卷」，不改变题目审核状态）。
    pub fn toggle_matrix_cell(&mut self, row: usize, col: usize) {
        let Some(cell) = demo_p12::MATRIX.get(row).and_then(|r| r.get(col)) else {
            return;
        };
        if !cell.selectable {
            self.toast.show(format!(
                "「{}」不可勾选：{}",
                cell.status,
                if cell.note.is_empty() {
                    "校验未过 / 生成中 / 未生成"
                } else {
                    cell.note
                }
            ));
            return;
        }
        let key = (row, col);
        if let Some(pos) = self
            .workshop_admin
            .selected_cells
            .iter()
            .position(|c| *c == key)
        {
            self.workshop_admin.selected_cells.remove(pos);
        } else {
            self.workshop_admin.selected_cells.push(key);
        }
    }

    /// 打开单格抽屉。
    pub fn open_matrix_drawer(&mut self, row: usize, col: usize) {
        if demo_p12::MATRIX.get(row).and_then(|r| r.get(col)).is_some() {
            self.workshop_admin.drawer = Some((row, col));
        }
    }

    /// 关闭抽屉（Esc / 关闭）。
    pub fn close_matrix_drawer(&mut self) {
        self.workshop_admin.drawer = None;
    }

    /// 组卷只读（真实：`POST /selection-sheets/{id}/assemble`；演示：按演示条目本地汇总）。
    pub fn assemble_sheet(&mut self) {
        let Some(s) = self.sheet_selected() else {
            return;
        };
        if !self.real_mode() {
            let count = s.items.len() as u64;
            let total: f64 = s.items.iter().map(|i| i.estimated_score).sum();
            self.workshop_admin.assemble = Some(views::AssembleView {
                question_count: count,
                estimated_total_score: total,
                groups: vec![
                    ("动量守恒".to_owned(), 4),
                    ("机械能守恒".to_owned(), 3),
                    ("其他".to_owned(), 1),
                ],
            });
            self.workshop_admin.assemble_error = None;
            self.toast.show("离线示例：组卷只读汇总（题量 / 总分估计）");
            return;
        }
        if self.workshop_admin.list.busy {
            self.toast.show("上一次组卷请求还在途中…");
            return;
        }
        if self.send_cmd(remote::RemoteCommand::AssembleSheet {
            sheet_id: s.id.clone(),
        }) {
            self.workshop_admin.list.busy = true;
            self.workshop_admin.assemble_error = None;
            self.toast.show("正在组卷（assemble 只读）…");
        } else {
            self.toast.show("未连接服务端");
        }
    }

    // ---------------- D-18 全屏做题区 ----------------

    /// 进入全屏做题区（已在 Exam 则重开一组）。
    pub fn enter_exam(&mut self) {
        if self.page == Page::Exam {
            self.begin_exam();
        } else {
            self.goto(Page::Exam);
        }
    }

    /// 开始一组练习：已连接 → 创建真实会话（warmup · count=5）；离线 → 演示题。
    pub fn begin_exam(&mut self) {
        let resume = self.exam_resume.take();
        self.exam = ExamUi::default();
        self.exam.active = true;
        self.exam.side_open = true;
        self.exam.title = "热身小练".to_owned();
        if self.remote.is_ready() {
            self.exam.real = true;
            self.exam.loading = true;
            // 上次退出时保留的会话：先恢复读取（GET /practice/sessions/{id}），不新建一组。
            if let Some((sid, title)) = resume.filter(|(sid, _)| !sid.is_empty()) {
                self.exam.title = if title.is_empty() {
                    "热身小练".to_owned()
                } else {
                    title
                };
                if self.send_cmd(remote::RemoteCommand::ExamResume {
                    session_id: sid.clone(),
                }) {
                    return;
                }
                self.exam_resume = Some((sid, self.exam.title.clone()));
            }
            if !self.send_cmd(remote::RemoteCommand::ExamCreate) {
                self.load_exam_demo(Some("未连接服务端".to_owned()));
            }
        } else {
            self.load_exam_demo(None);
        }
    }

    /// 载入演示题（10 题；第 5 题草稿、7 题已答、第 5 题存疑、9 / 10 未答，与 D-18 代表态一致）。
    pub fn load_exam_demo(&mut self, err: Option<String>) {
        self.exam.demo = true;
        self.exam.real = false;
        self.exam.loading = false;
        self.exam.title = "热身小练".to_owned();
        self.exam.questions = demo_p12::exam_questions();
        let (answered, marked_idx) = demo_p12::exam_demo_state();
        self.exam.answers = self
            .exam
            .questions
            .iter()
            .enumerate()
            .map(|(i, q)| {
                let hit = answered.iter().find(|(idx, _)| *idx == i).map(|(_, a)| *a);
                ExamAnswerState {
                    question_id: q.id.clone(),
                    answer: hit.unwrap_or("").to_owned(),
                    submitted: hit.is_some(),
                    is_correct: None,
                }
            })
            .collect();
        self.exam.marked = vec![false; self.exam.questions.len()];
        for i in marked_idx {
            if let Some(m) = self.exam.marked.get_mut(i) {
                *m = true;
            }
        }
        self.exam.index = if self.exam.questions.len() > 4 { 4 } else { 0 };
        self.exam.draft = demo_p12::EXAM_DEMO_DRAFT.to_owned();
        self.exam.error = err;
        self.exam.confirm = false;
        self.exam.summary = None;
        self.exam.finishing = false;
        self.exam.session_id.clear();
        self.exam.elapsed = 0.0;
        self.exam.active = !self.exam.questions.is_empty();
    }

    /// 退出全屏做题区：练习进行中先弹确认（不静默丢弃），确认后回批阅台（D-08）。
    ///
    /// 窗口层的 Esc 与本页「退出全屏」按钮都调用这里：第一次调用打开确认弹窗，
    /// 弹窗打开期间再次调用（再次 Esc / 确认按钮）才真正退出。
    pub fn exit_exam(&mut self) {
        if self.exam.active && self.exam.summary.is_none() && !self.exam.exit_confirm {
            self.exam.exit_confirm = true;
            return;
        }
        self.confirm_exit_exam();
    }

    /// 确认退出：真实会话保留为进行中（下次进入可继续作答）；离线 / 已交卷直接回批阅台。
    pub fn confirm_exit_exam(&mut self) {
        if self.exam.real && !self.exam.session_id.is_empty() && self.exam.summary.is_none() {
            self.exam_resume = Some((self.exam.session_id.clone(), self.exam.title.clone()));
            self.toast
                .show("已退出全屏 · 本次练习已保留，可从批阅台再次进入继续作答");
        }
        self.exam = ExamUi::default();
        if self.page == Page::Exam {
            self.goto(Page::Grading);
        }
    }

    /// 继续作答（关闭退出确认弹窗）。
    pub fn cancel_exit_exam(&mut self) {
        self.exam.exit_confirm = false;
    }

    /// 处理 `ExamSession` 事件（创建 / 读取成功或失败 → 失败回演示题并标明原因）。
    fn handle_exam_session(&mut self, detail: Option<serde_json::Value>, error: Option<String>) {
        self.exam.loading = false;
        if let Some(e) = error {
            self.load_exam_demo(Some(e.clone()));
            self.toast.show(format!("练习：{e} · 已载入离线示例题"));
            return;
        }
        let Some(d) = detail else {
            return;
        };
        let Some(sess) = views::parse_exam_session(&d) else {
            let e = "练习会话响应解析失败".to_owned();
            self.load_exam_demo(Some(e.clone()));
            self.toast.show(format!("练习：{e} · 已载入离线示例题"));
            return;
        };
        let is_new = self.exam.session_id != sess.id;
        let prev = std::mem::take(&mut self.exam.answers);
        self.exam.session_id = sess.id.clone();
        self.exam.title = if sess.title.is_empty() {
            "热身小练".to_owned()
        } else {
            sess.title.clone()
        };
        self.exam.questions = sess.questions;
        self.exam.answers = self
            .exam
            .questions
            .iter()
            .map(|q| {
                if let Some(a) = sess.answers.iter().find(|a| a.question_id == q.id) {
                    ExamAnswerState {
                        question_id: q.id.clone(),
                        answer: a.answer.clone(),
                        submitted: true,
                        is_correct: a.is_correct,
                    }
                } else if let Some(p) = prev.iter().find(|p| p.question_id == q.id) {
                    p.clone()
                } else {
                    ExamAnswerState {
                        question_id: q.id.clone(),
                        answer: String::new(),
                        submitted: false,
                        is_correct: None,
                    }
                }
            })
            .collect();
        self.exam.marked = vec![false; self.exam.questions.len()];
        self.exam.real = true;
        self.exam.demo = false;
        self.exam.active = !self.exam.questions.is_empty();
        self.exam.error = None;
        if self.exam.index >= self.exam.questions.len() {
            self.exam.index = 0;
        }
        self.restore_exam_draft();
        if is_new {
            self.toast
                .show(format!("已载入练习 · {} 题", self.exam.questions.len()));
        }
    }

    /// 把当前题已存的作答（或空）读入草稿框。
    pub fn restore_exam_draft(&mut self) {
        self.exam.draft = self
            .exam
            .answers
            .get(self.exam.index)
            .map(|a| a.answer.clone())
            .unwrap_or_default();
    }

    /// 切题前把草稿写回当前题（不算提交）。
    pub fn exam_save_draft(&mut self) {
        let idx = self.exam.index;
        let draft = self.exam.draft.clone();
        if let Some(a) = self.exam.answers.get_mut(idx) {
            a.answer = draft;
        }
    }

    /// 跳到第 `i` 题（0 起）。
    pub fn exam_goto(&mut self, i: usize) {
        if i >= self.exam.questions.len() || i == self.exam.index {
            return;
        }
        self.exam_save_draft();
        self.exam.index = i;
        self.restore_exam_draft();
    }

    /// 上一题。
    pub fn exam_prev(&mut self) {
        if self.exam.index > 0 {
            let i = self.exam.index - 1;
            self.exam_goto(i);
        } else {
            self.toast.show("已是第 1 题");
        }
    }

    /// 下一题。
    pub fn exam_next(&mut self) {
        let n = self.exam.questions.len();
        if self.exam.index + 1 < n {
            let i = self.exam.index + 1;
            self.exam_goto(i);
        } else {
            self.toast.show("已是最后一题 · 可交卷");
        }
    }

    /// 标记 / 取消存疑（M 键）。
    pub fn exam_toggle_mark(&mut self) {
        let idx = self.exam.index;
        if let Some(m) = self.exam.marked.get_mut(idx) {
            *m = !*m;
            let on = *m;
            self.toast.show(if on {
                format!("第 {} 题已标记存疑", idx + 1)
            } else {
                format!("第 {} 题已取消存疑", idx + 1)
            });
        }
    }

    /// 提交当前题作答（真实：`POST /practice/sessions/{id}/answers`；演示：本地记录）。
    pub fn exam_submit_current(&mut self) {
        if self.exam.questions.is_empty() {
            return;
        }
        let idx = self.exam.index.min(self.exam.questions.len() - 1);
        let draft = self.exam.draft.trim().to_owned();
        if draft.is_empty() {
            self.toast.show("先作答再提交（草稿可留空）");
            return;
        }
        let qid = self.exam.questions[idx].id.clone();
        if let Some(a) = self.exam.answers.get_mut(idx) {
            a.answer = draft.clone();
            a.submitted = true;
        }
        if self.exam.real && !self.exam.session_id.is_empty() {
            let sid = self.exam.session_id.clone();
            if self.send_cmd(remote::RemoteCommand::ExamAnswer {
                session_id: sid,
                question_id: qid,
                answer: serde_json::json!(draft),
            }) {
                self.toast.show("已提交本题作答…");
            } else {
                self.toast.show("未连接服务端");
            }
        } else {
            self.toast.show("已记录作答（离线示例，不判分）");
        }
    }

    /// 作答统计：(已答题数, 存疑题号（1 起）, 未答题号（1 起）)。
    pub fn exam_counts(&self) -> (usize, Vec<usize>, Vec<usize>) {
        let answered = self
            .exam
            .answers
            .iter()
            .filter(|a| a.submitted && !a.answer.trim().is_empty())
            .count();
        let mut marked = Vec::new();
        let mut unanswered = Vec::new();
        for (i, q) in self.exam.questions.iter().enumerate() {
            if self.exam.marked.get(i).copied().unwrap_or(false) {
                marked.push(i + 1);
            }
            let has = self
                .exam
                .answers
                .iter()
                .find(|a| a.question_id == q.id)
                .is_some_and(|a| a.submitted && !a.answer.trim().is_empty());
            if !has {
                unanswered.push(i + 1);
            }
        }
        (answered, marked, unanswered)
    }

    /// 请求交卷：打开交卷确认弹窗。
    pub fn exam_request_finish(&mut self) {
        if self.exam.questions.is_empty() || self.exam.finishing {
            return;
        }
        self.exam.confirm = true;
    }

    /// 继续作答：关闭交卷确认弹窗。
    pub fn exam_cancel_finish(&mut self) {
        self.exam.confirm = false;
    }

    /// 确认交卷（真实：`POST /practice/sessions/{id}/finish {echo_wrong:false}` 幂等；演示：本地汇总）。
    pub fn exam_confirm_finish(&mut self) {
        self.exam.confirm = false;
        if self.exam.finishing {
            return;
        }
        self.exam_save_draft();
        if self.exam.real && !self.exam.session_id.is_empty() {
            let sid = self.exam.session_id.clone();
            if self.send_cmd(remote::RemoteCommand::ExamFinish { session_id: sid }) {
                self.exam.finishing = true;
                self.toast.show("正在交卷（幂等）…");
            } else {
                self.exam.finishing = false;
                self.toast.show("未连接服务端");
            }
            return;
        }
        let total = self.exam.questions.len() as u32;
        let answered = self
            .exam
            .answers
            .iter()
            .filter(|a| a.submitted && !a.answer.trim().is_empty())
            .count() as u32;
        self.exam.summary = Some(views::ExamSummaryView {
            total,
            answered,
            correct: 0,
            wrong: 0,
            pending: 0,
            unanswered: total.saturating_sub(answered),
            score: 0.0,
            max_score: total as f64,
            duration_seconds: self.exam.elapsed as u64,
        });
        self.exam.finishing = false;
        self.toast.show("已交卷 · 未连接服务端不判分（离线示例）");
    }

    /// 再来一组（重置并重新开始）。
    pub fn exam_again(&mut self) {
        self.begin_exam();
    }

    /// 启动时自动接入本机数据：对演示库（demo_admin）自动登录并加载；对真实本地库（401）回退到「请登录」。
    pub fn auto_connect_local(&mut self, note: &str) {
        self.auto_local_note = Some(note.to_owned());
        if self.remote.status != RemoteStatus::Offline {
            return;
        }
        self.remote.username = "demo_admin".to_owned();
        self.remote.password = "demo-admin-2027".to_owned();
        self.remote.register = false;
        self.auto_login = true;
        self.connect_remote();
        self.toast.show("正在接入本地数据…");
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

/// 把逗号 / 顿号 / 分号 / 换行分隔的文本切成去重后的非空标签列表。
pub fn split_tags(text: &str) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for part in text.split([',', '，', '、', ';', '；', '\n', '\r']) {
        let t = part.trim();
        if !t.is_empty() && !out.iter().any(|x| x == t) {
            out.push(t.to_owned());
        }
    }
    out
}

/// 把多行解析文本转成题目解析步骤数组（每行一步，index 从 1 起，basis 为 null）。
pub fn analysis_steps_json(text: &str) -> Vec<serde_json::Value> {
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .enumerate()
        .map(|(i, l)| {
            serde_json::json!({
                "index": i + 1,
                "content": l,
                "basis": serde_json::Value::Null,
            })
        })
        .collect()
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
    // P1/P2 关键状态（验收截图用）：
    // Q1_D11_MODAL=1 删除确认弹窗 · Q1_D12_DUP=1 内容重复 409 演示弹窗 ·
    // Q1_D17_DRAWER=1 单格抽屉 · Q1_EXAM_CONFIRM=1 交卷确认 · Q1_EXAM_ELAPSED=秒数
    if flag("Q1_D11_MODAL") {
        // 关键状态取「反冲」（无子节点、3 条关系边），与效果图 d11-cascade 同一演示。
        st.knowledge.selected = 4;
        st.knowledge.edit_key.clear();
        st.sync_knowledge_edit();
        st.request_delete_knowledge();
    }
    if flag("Q1_D12_DUP") {
        st.questions_admin.duplicate = true;
    }
    if flag("Q1_D17_DRAWER") {
        st.open_matrix_drawer(0, 1);
    }
    if flag("Q1_EXAM_CONFIRM") {
        st.exam.confirm = true;
    }
    if let Some(sec) = get("Q1_EXAM_ELAPSED").and_then(|v| v.trim().parse::<f32>().ok()) {
        st.exam.elapsed = sec.max(0.0);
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

/// 启动时是否自动接入本地数据：验收开关（`Q1_OFFLINE` / `Q1_AUTO_LOCAL_OFF`）、显式
/// `Q1_REMOTE_URL` 或指定验收页面（`Q1_DESKTOP_SCREEN` / `Q1_SCREEN`）时关闭。
pub fn auto_local_enabled(get: impl Fn(&str) -> Option<String>) -> bool {
    let flag = |name: &str| {
        get(name)
            .map(|v| v == "1" || v.eq_ignore_ascii_case("true"))
            .unwrap_or(false)
    };
    if flag("Q1_OFFLINE") || flag("Q1_AUTO_LOCAL_OFF") {
        return false;
    }
    if get("Q1_REMOTE_URL").is_some_and(|v| !v.trim().is_empty()) {
        return false;
    }
    get("Q1_DESKTOP_SCREEN")
        .or_else(|| get("Q1_SCREEN"))
        .is_none()
}

/// 内置自建示例图相对仓库根的路径（公开自建示例，非真实教辅）。
pub const SAMPLE_IMAGE_REL: &str =
    "shared/import-templates/sample-import/figures/ticker-tape-sample.png";

/// 定位内置自建示例图的绝对路径：`Q1_SAMPLE_IMAGE` 优先 → 从当前 exe 向上找仓库根。
///
/// 找不到仓库根（例如脱离仓库单独运行 exe）时返回 None，UI 提示手动填写路径。
pub fn sample_image_path() -> Option<std::path::PathBuf> {
    if let Ok(raw) = std::env::var("Q1_SAMPLE_IMAGE") {
        let p = std::path::PathBuf::from(raw.trim());
        if p.is_file() {
            return Some(p);
        }
    }
    let exe = std::env::current_exe().ok()?;
    let root = crate::service::locate_repo_root(&exe)?;
    let p = root.join(SAMPLE_IMAGE_REL);
    p.is_file().then_some(p)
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

    /// 全部 21 个页面（P0 8 + 设置 + P1/P2 电脑页 10 + 占位 2）。
    pub(crate) const ALL_PAGES: [Page; 21] = [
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
        Page::TeachingPaths,
        Page::KnowledgeAdmin,
        Page::QuestionsAdmin,
        Page::Accounts,
        Page::Backups,
        Page::Exam,
    ];

    #[test]
    fn nav_has_20_unique_items_covering_all_sidebar_pages() {
        assert_eq!(nav_count(), 20);
        let centers = nav_centers();
        assert_eq!(centers.len(), 20);
        for w in centers.windows(2) {
            assert!(w[1] > w[0], "导航中心 y 必须递增");
        }
        // 20 项 + 4 组标题全部落在底部状态线（814）以上，不压底部文案。
        assert!(
            *centers.last().unwrap() < 814.0 - 14.0,
            "导航项不得压到底部状态区"
        );
        let mut seen = Vec::new();
        for (_, items) in demo::NAV_GROUPS.iter() {
            for it in items.iter() {
                assert!(!seen.contains(&it.page), "重复导航项 {:?}", it.page);
                seen.push(it.page);
            }
        }
        for p in ALL_PAGES {
            if p == Page::Exam {
                // D-18 全屏做题区不进侧栏导航（从批阅台进入）。
                assert!(!seen.contains(&p));
                assert!(nav_index(p).is_none());
            } else {
                assert!(seen.contains(&p), "导航缺 {:?}", p);
                assert!(nav_index(p).is_some());
            }
        }
        assert_eq!(seen.len(), 20);
        let p0 = seen.iter().filter(|p| p.is_p0()).count();
        assert_eq!(p0, 8, "P0 生产页应为 8 个");
        let ph = seen.iter().filter(|p| p.is_placeholder()).count();
        assert_eq!(ph, 2, "占位页只剩 Echo / Bag 两个");
        // 每个页面（含 Exam）都有标题 / 副标题 / 面包屑
        for p in ALL_PAGES {
            let meta = page_meta(p);
            assert!(!meta.title.is_empty() && !meta.crumb.is_empty(), "{:?}", p);
            assert!(!meta.subtitle.is_empty(), "{:?}", p);
            let (t, s) = p.page_copy();
            assert_eq!(t, meta.title);
            assert_eq!(s, meta.subtitle);
        }
        // D-09 系列：导航分组与顺序（学习 / 个人 / 数据处理 / 后台）。
        let groups: Vec<&str> = demo::NAV_GROUPS.iter().map(|(g, _)| *g).collect();
        assert_eq!(groups, vec!["学习", "个人", "数据处理", "后台"]);
        let flat: Vec<Page> = demo::NAV_GROUPS
            .iter()
            .flat_map(|(_, items)| items.iter().map(|it| it.page))
            .collect();
        assert_eq!(
            &flat[..5],
            &[
                Page::StarMap,
                Page::Library,
                Page::Workshop,
                Page::Notes,
                Page::Grading
            ]
        );
        assert_eq!(&flat[5..8], &[Page::Echo, Page::Bag, Page::Paimon]);
        assert_eq!(
            &flat[8..13],
            &[
                Page::Upload,
                Page::Proofread,
                Page::Review,
                Page::Sources,
                Page::TeachingPaths
            ]
        );
        assert_eq!(
            &flat[13..20],
            &[
                Page::Control,
                Page::KnowledgeAdmin,
                Page::QuestionsAdmin,
                Page::Accounts,
                Page::Jobs,
                Page::Backups,
                Page::Settings
            ]
        );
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
        assert!(st.toast.text().contains("搜索 · 输入关键词"));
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
            ..RemoteData::default()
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
        assert_eq!(st.remote.status_text(), "未连接 · 当前为离线示例数据");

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

    // ---------------- 真实 AI / 审核 / 录入 / 批阅（不联网） ----------------

    fn real_pending_data() -> RemoteData {
        let rows = vec![serde_json::json!({
            "target_type": "question",
            "target_id": "q_1",
            "status": "pending_review",
            "version": 2,
            "updated_at": "2027-01-01T00:00:00Z",
            "title": "动量守恒 · 碰撞",
            "summary": "摘要"
        })];
        RemoteData {
            pending_by_type: remote::pending_type_counts(&rows),
            pending_total: 1,
            pending_reviews: rows,
            ..RemoteData::default()
        }
    }

    #[test]
    fn ai_form_saves_masks_key_and_clears() {
        let mut f = AiForm::default();
        assert!(!f.is_configured());
        assert!(f.save().is_err(), "空地址/模型保存失败");
        f.base_url = "https://api.example.com/v1".to_owned();
        f.model = "demo-model".to_owned();
        f.api_key = "sk-secret-should-never-leak".to_owned();
        f.save().expect("save ok");
        assert!(f.is_configured());
        assert!(!f.is_local());
        assert!(f.needs_cloud_ack(), "云端首次需确认出网");
        let dbg = format!("{f:?}");
        assert!(!dbg.contains("sk-secret-should-never-leak"), "{dbg}");
        assert!(dbg.contains("<redacted>"), "{dbg}");
        // 同一地址再次保存：保留出网确认
        f.cloud_ack = true;
        f.ack_base_url = "https://api.example.com/v1".to_owned();
        assert!(!f.needs_cloud_ack());
        f.save().expect("save same endpoint");
        assert!(f.cloud_ack && !f.needs_cloud_ack());
        // 切到本地地址：旧出网确认作废，本地地址不需要确认
        f.base_url = "http://127.0.0.1:11434/v1".to_owned();
        f.save().expect("save local");
        assert!(f.is_local());
        assert!(!f.needs_cloud_ack());
        assert!(!f.cloud_ack, "切换地址后旧的出网确认作废");
        // 清空：回到未配置，API Key 一并清掉
        f.clear();
        assert!(!f.is_configured());
        assert!(f.api_key.is_empty());
        // 非法地址：保存失败且保留未配置
        f.base_url = "ftp://bad".to_owned();
        f.model = "m".to_owned();
        assert!(f.save().is_err());
        assert!(!f.is_configured());
    }

    #[test]
    fn ai_events_update_reply_error_and_retry() {
        let mut st = DesktopState::new();
        st.answer_anim.snap(1.0);
        st.handle_remote_event(RemoteEvent::AiReply {
            text: "先选系统再判受力。".to_owned(),
            model: "mock-model".to_owned(),
        });
        assert_eq!(
            st.ai.reply.as_ref().map(|(t, m)| (t.as_str(), m.as_str())),
            Some(("先选系统再判受力。", "mock-model"))
        );
        assert!(st.ai.error.is_none());
        assert!(!st.ai.pending);
        assert!(st.answer_anim.is_animating(), "真实回复重播打字机");
        assert!(st.toast.text().contains("AI 已回复"));
        st.ai.pending = true;
        st.handle_remote_event(RemoteEvent::AiError(
            "AI 接口返回 HTTP 401 [invalid_api_key]".to_owned(),
        ));
        assert!(!st.ai.pending);
        assert!(st.ai.error.as_deref().unwrap().contains("401"));
        assert!(st.toast.text().contains("AI 调用失败"));
        // 没有历史提问时重试只提示
        st.retry_ai();
        assert!(st.toast.text().contains("还没有可重试的提问"));
    }

    #[test]
    fn configured_cloud_ai_asks_for_confirmation_before_sending() {
        let mut st = DesktopState::new();
        st.ai.base_url = "https://api.example.com/v1".to_owned();
        st.ai.model = "cloud-model".to_owned();
        st.ai.api_key = "k".to_owned();
        st.ai.save().expect("save");
        assert!(st.ai.needs_cloud_ack());
        st.paimon_input = "为什么动量守恒？".to_owned();
        st.send_paimon();
        assert!(st.ai.confirm_cloud, "云端首次发送先弹确认");
        assert!(!st.ai.pending);
        assert_eq!(st.ai.last_question, "为什么动量守恒？");
        assert!(st.paimon_input.is_empty());
        assert!(st.remote_handle.is_none(), "确认前不发请求、不启线程");
        st.cancel_ai_cloud_send();
        assert!(!st.ai.confirm_cloud);
        assert!(st.toast.text().contains("取消发送"));
        // 本地地址：不需要出网确认
        st.ai.base_url = "http://127.0.0.1:11434/v1".to_owned();
        st.ai.save().expect("save local");
        assert!(st.ai.is_local());
        assert!(!st.ai.needs_cloud_ack());
        // 清空配置：回到演示态，Key 一并清掉
        st.clear_ai_config();
        assert!(!st.ai.is_configured());
        assert!(st.ai.api_key.is_empty());
        assert!(st.toast.text().contains("清空 AI 配置"));
    }

    #[test]
    fn real_review_events_and_role_gate() {
        let mut st = DesktopState::new();
        assert!(!st.real_review_mode());
        st.remote.status = connected_status();
        st.apply_remote_data(real_pending_data());
        assert!(st.real_review_mode());
        let rows = st.real_pending_rows();
        assert_eq!(rows.len(), 1);
        assert_eq!(st.selected_real_review().unwrap().title, "动量守恒 · 碰撞");
        assert!(st.real_can_decide());
        assert_eq!(st.real_decide_reason(), None);
        // 详情事件：错对象的迟到事件被忽略
        st.handle_remote_event(RemoteEvent::ReviewDetail {
            target_type: "question".to_owned(),
            target_id: "q_other".to_owned(),
            detail: Some(serde_json::json!({"id": "q_other"})),
            audit: vec![serde_json::json!({"action": "x"})],
            error: None,
        });
        assert!(st.review_detail.is_none(), "迟到/错对象的详情被忽略");
        assert!(st.review_audit.is_empty());
        st.handle_remote_event(RemoteEvent::ReviewDetail {
            target_type: "question".to_owned(),
            target_id: "q_1".to_owned(),
            detail: Some(serde_json::json!({"id": "q_1", "stem": {"text": "题干"}})),
            audit: vec![serde_json::json!({"action": "submit_review", "decision": "pending"})],
            error: None,
        });
        assert_eq!(
            st.review_detail
                .as_ref()
                .unwrap()
                .get("id")
                .and_then(|v| v.as_str()),
            Some("q_1")
        );
        assert_eq!(st.review_audit.len(), 1);
        // 真实模式下确认决定：无后台句柄 → 不改演示状态机，只提示未连接
        st.review_status = ReviewStatus::Pending;
        st.modal = Some(Modal {
            decision: Decision::Approve,
        });
        st.confirm_decision();
        assert_eq!(
            st.review_status,
            ReviewStatus::Pending,
            "真实模式不改演示状态机"
        );
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(st.modal.is_none());
        // ReviewDone：复位在途与详情
        st.review_busy = true;
        st.handle_remote_event(RemoteEvent::ReviewDone(
            "已提交审核决定 · 已写审计".to_owned(),
        ));
        assert!(!st.review_busy);
        assert!(st.review_detail.is_none());
        assert!(st.toast.text().contains("已提交审核决定"));
        // 非管理员：决定置灰原因含 FORBIDDEN
        st.remote.status = RemoteStatus::Connected {
            username: "member_1".to_owned(),
            role: "member".to_owned(),
        };
        assert!(!st.real_can_decide());
        assert!(st.real_decide_reason().unwrap().contains("FORBIDDEN"));
        // 状态不为待审：不可决定（409 口径）
        st.remote.status = connected_status();
        st.apply_remote_data(RemoteData {
            pending_reviews: vec![serde_json::json!({
                "target_type": "rubric",
                "target_id": "rub_1",
                "status": "approved",
                "version": 1
            })],
            ..RemoteData::default()
        });
        assert!(!st.real_can_decide());
        assert!(
            st.real_decide_reason()
                .unwrap()
                .contains("INVALID_STATUS_TRANSITION")
        );
    }

    #[test]
    fn real_ingest_and_grading_events_update_state() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        let item = serde_json::json!({
            "id": "itm_1",
            "item_no": 1,
            "status": "pending",
            "version": 1,
            "payload": {
                "stem": {"text": "真实题干", "latex": ["v = at"], "figure_refs": []},
                "options": [{"key": "A", "content": "1 m/s"}],
                "answer": "A",
                "analysis": {"steps": [{"index": 1, "content": "先选系统", "basis": null}], "note": null},
                "rubric": {
                    "rubric_id": null,
                    "total_points": 2,
                    "scoring_points": [{"id": "s1", "description": "判定合外力", "points": 2, "award_conditions": "x"}]
                },
                "knowledge_points": ["动量守恒"]
            }
        });
        let data = RemoteData {
            ingest_batches: vec![serde_json::json!({
                "id": "bat_1",
                "title": "批次一",
                "status": "open",
                "subject": "physics"
            })],
            ingest_detail: Some(serde_json::json!({
                "id": "bat_1",
                "title": "批次一",
                "status": "open",
                "pages": [],
                "items": [item.clone()]
            })),
            ..RemoteData::default()
        };
        st.apply_remote_data(data);
        assert_eq!(st.real_ingest_items().len(), 1);
        assert_eq!(st.real_ingest_items()[0].stem_text, "真实题干");
        assert_eq!(
            st.stem_input, "真实题干",
            "apply_remote_data 自动回填第一个条目"
        );
        assert_eq!(st.answer_input, "A");
        assert!(st.rubric_input.contains("判定合外力"));
        st.submit_real_item();
        assert!(st.toast.text().contains("未连接服务端"));
        // 迟到批次详情被忽略（id 不匹配）
        st.handle_remote_event(RemoteEvent::IngestDetail(Some(serde_json::json!({
            "id": "bat_other",
            "items": []
        }))));
        assert_eq!(st.real_ingest_items().len(), 1);
        // 匹配的批次详情生效
        st.handle_remote_event(RemoteEvent::IngestDetail(Some(serde_json::json!({
            "id": "bat_1",
            "items": [item]
        }))));
        assert_eq!(st.real_ingest_items().len(), 1);
        // 批阅事件：新会话写入详情并插入列表
        st.handle_remote_event(RemoteEvent::Grading(Some(serde_json::json!({
            "id": "gs_1",
            "question_id": "q_1",
            "status": "draft",
            "has_rubric": true,
            "score": null,
            "full_score": 2,
            "points": [
                {"id": "gp_1", "point_id": "s1", "name": "判定合外力", "max_score": 2, "awarded_score": null, "status": "pending"}
            ]
        }))));
        assert!(!st.grading_busy);
        let g = st.real_grading_view().expect("grading view");
        assert_eq!(g.id, "gs_1");
        assert_eq!(g.points.len(), 1);
        assert_eq!(st.remote.data.as_ref().unwrap().grading_sessions.len(), 1);
        // 有存疑采分点：本地先拦，提示 409 GRADING_PENDING_UNRESOLVED
        st.finalize_real_grading();
        assert!(st.toast.text().contains("409"));
        // 定稿事件（finalized）后：逐点判定被拒、写回需要后台句柄
        st.handle_remote_event(RemoteEvent::Grading(Some(serde_json::json!({
            "id": "gs_1",
            "question_id": "q_1",
            "status": "finalized",
            "has_rubric": true,
            "score": 2,
            "full_score": 2,
            "echo_item_id": null,
            "points": [
                {"id": "gp_1", "point_id": "s1", "name": "判定合外力", "max_score": 2, "awarded_score": 2, "status": "hit"}
            ]
        }))));
        assert_eq!(st.real_grading_view().unwrap().score, Some(2.0));
        assert_eq!(
            st.remote.data.as_ref().unwrap().grading_sessions.len(),
            1,
            "同一会话不重复插入列表"
        );
        st.judge_real_point("gp_1", 1);
        assert!(st.toast.text().contains("GRADING_FINALIZED"));
        st.writeback_real_grading();
        assert!(st.toast.text().contains("未连接服务端"));
        // Grading(None) 清空详情
        st.handle_remote_event(RemoteEvent::Grading(None));
        assert!(st.grading_detail.is_none());
    }

    // ---------------- 第二轮：D-05 上传 / D-06 保存校对（不联网） ----------------

    fn item_json(status: &str) -> serde_json::Value {
        serde_json::json!({
            "id": "itm_1",
            "item_no": 1,
            "status": status,
            "version": 1,
            "payload": {
                "stem": {"text": "旧题干", "latex": ["v = at"], "figure_refs": ["fig_1"]},
                "answer": "A",
                "analysis": {"steps": [{"index": 1, "content": "先选系统", "basis": null}], "note": null},
                "rubric": {
                    "rubric_id": null,
                    "total_points": 2,
                    "scoring_points": [{"id": "s1", "description": "判定合外力", "points": 2, "award_conditions": "x"}]
                },
                "knowledge_points": ["动量守恒"]
            }
        })
    }

    fn ingest_data(status: &str) -> RemoteData {
        RemoteData {
            ingest_batches: vec![serde_json::json!({
                "id": "bat_1",
                "title": "批次一",
                "status": "open",
                "subject": "physics"
            })],
            ingest_detail: Some(serde_json::json!({
                "id": "bat_1",
                "title": "批次一",
                "status": "processing",
                "pages": [],
                "items": [item_json(status)]
            })),
            ..RemoteData::default()
        }
    }

    #[test]
    fn save_real_item_validates_state_and_requires_handle() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(ingest_data("pending"));
        assert_eq!(st.stem_input, "旧题干");
        assert_eq!(st.active_batch_id, "bat_1");
        // 空题干 / 空答案：本地拦下（明确 422 口径），不改状态、不置在途
        st.stem_input = "   ".to_owned();
        st.save_real_item();
        assert!(st.toast.text().contains("422"));
        assert!(!st.proof_busy);
        st.stem_input = "新题干".to_owned();
        st.answer_input = String::new();
        st.save_real_item();
        assert!(st.toast.text().contains("422"));
        assert_eq!(st.stem_input, "新题干", "校验失败保留输入");
        // 合法输入：无后台句柄 → 提示未连接，输入保留、在途不置位
        st.answer_input = "B".to_owned();
        st.save_real_item();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(!st.proof_busy);
        assert_eq!(st.stem_input, "新题干");
        assert_eq!(st.answer_input, "B");
        // submitted / discarded 不可编辑
        for (status, needle) in [
            ("submitted", "INGEST_ITEM_LOCKED"),
            ("discarded", "INGEST_ITEM_DISCARDED"),
        ] {
            let mut s2 = DesktopState::new();
            s2.remote.status = connected_status();
            s2.apply_remote_data(ingest_data(status));
            s2.stem_input = "改".to_owned();
            s2.answer_input = "改".to_owned();
            s2.save_real_item();
            assert!(
                s2.toast.text().contains(needle),
                "{status}: {}",
                s2.toast.text()
            );
            assert!(!s2.proof_busy);
        }
    }

    #[test]
    fn save_real_item_busy_and_error_keep_input_then_detail_refills() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(ingest_data("pending"));
        st.proof_busy = true;
        st.stem_input = "新题干".to_owned();
        st.answer_input = "B".to_owned();
        st.save_real_item();
        assert!(st.toast.text().contains("还在途中"));
        st.submit_real_item();
        assert!(st.toast.text().contains("还在途中"));
        // 模拟服务端 422 错误事件：复位在途，保留用户输入
        st.handle_remote_event(RemoteEvent::Error(
            "服务端错误 HTTP 422 [VALIDATION_ERROR]: bad stem".to_owned(),
        ));
        assert!(!st.proof_busy);
        assert_eq!(st.stem_input, "新题干");
        assert_eq!(st.answer_input, "B");
        assert!(st.toast.text().contains("422"));
        // 保存成功后的 IngestDetail（status=edited、version=2）回填输入框并复位在途
        st.proof_busy = true;
        st.handle_remote_event(RemoteEvent::IngestDetail(Some(serde_json::json!({
            "id": "bat_1",
            "status": "processing",
            "pages": [],
            "items": [{
                "id": "itm_1",
                "item_no": 1,
                "status": "edited",
                "version": 2,
                "payload": {
                    "stem": {"text": "新题干", "latex": ["v = at"], "figure_refs": ["fig_1"]},
                    "answer": "B"
                }
            }]
        }))));
        assert!(!st.proof_busy);
        assert_eq!(st.real_ingest_items()[0].status, "edited");
        assert_eq!(st.real_ingest_items()[0].version, 2);
        assert_eq!(st.stem_input, "新题干");
        assert_eq!(st.answer_input, "B");
        assert_eq!(st.formula_input, "v = at");
    }

    #[test]
    fn upload_and_recognize_local_prechecks_and_events() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(RemoteData {
            ingest_batches: vec![serde_json::json!({
                "id": "bat_1",
                "title": "批次一",
                "status": "open",
                "subject": "physics"
            })],
            ..RemoteData::default()
        });
        // 空路径
        st.upload_path.clear();
        st.upload_and_recognize();
        assert!(st.toast.text().contains("先填写本地图片路径"));
        // 路径不存在
        st.upload_path = "Z:/definitely/not/exists/nope.png".to_owned();
        st.upload_and_recognize();
        assert!(st.toast.text().contains("读取文件失败"));
        // 临时目录里造文件：空文件 / 非白名单 / 合法 PNG（无句柄 → 未连接）
        let dir = std::env::temp_dir().join("q1-desktop-test-upload");
        let _ = std::fs::create_dir_all(&dir);
        let empty = dir.join("empty.png");
        std::fs::write(&empty, b"").unwrap();
        st.upload_path = empty.display().to_string();
        st.upload_and_recognize();
        assert!(st.toast.text().contains("EMPTY_UPLOAD"));
        let bmp = dir.join("bad.bmp");
        std::fs::write(&bmp, b"BM-not-allowed").unwrap();
        st.upload_path = bmp.display().to_string();
        st.upload_and_recognize();
        assert!(st.toast.text().contains("415"));
        let png = dir.join("ok.png");
        std::fs::write(&png, b"\x89PNG\r\n\x1a\nfake").unwrap();
        st.upload_path = png.display().to_string();
        st.upload_and_recognize();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(!st.upload_busy);
        let _ = std::fs::remove_dir_all(&dir);
        // 没有批次：明确提示
        let mut s2 = DesktopState::new();
        s2.remote.status = connected_status();
        s2.apply_remote_data(RemoteData::default());
        s2.upload_path = "whatever.png".to_owned();
        s2.upload_and_recognize();
        assert!(s2.toast.text().contains("先新建或选择一个批次"));
        // 事件：IngestUploaded 复位在途；Error 复位 upload_busy / proof_busy
        st.upload_busy = true;
        st.proof_busy = true;
        st.handle_remote_event(RemoteEvent::Error("上传资产失败：网络错误".to_owned()));
        assert!(!st.upload_busy && !st.proof_busy);
        st.upload_busy = true;
        st.handle_remote_event(RemoteEvent::IngestUploaded {
            batch_id: "bat_other".to_owned(),
        });
        assert!(!st.upload_busy);
        assert!(st.toast.text().contains("没找到该批次"));
    }

    #[test]
    fn active_batch_survives_data_refresh_and_detail_is_checked() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        let two_batches = |detail_id: &str, detail_items: Vec<serde_json::Value>| RemoteData {
            ingest_batches: vec![
                serde_json::json!({"id": "bat_1", "title": "一", "status": "open", "subject": "physics"}),
                serde_json::json!({"id": "bat_2", "title": "二", "status": "open", "subject": "physics"}),
            ],
            ingest_detail: Some(serde_json::json!({
                "id": detail_id,
                "title": "x",
                "status": "open",
                "pages": [],
                "items": detail_items
            })),
            ..RemoteData::default()
        };
        // 首次：选中第一个，active 记住 bat_1
        st.apply_remote_data(two_batches("bat_1", vec![item_json("pending")]));
        assert_eq!(st.active_batch_id, "bat_1");
        assert_eq!(st.batch_selected, 0);
        // 切到第二个批次后，Data 全量刷新（默认带第一个批次详情）不把选中打回第一个
        st.active_batch_id = "bat_2".to_owned();
        st.batch_selected = 1;
        st.apply_remote_data(two_batches("bat_1", vec![item_json("pending")]));
        assert_eq!(st.batch_selected, 1, "Data 刷新不把选中批次打回第一个");
        assert_eq!(st.active_batch_id, "bat_2");
        // want=bat_2：bat_1 的迟到详情被忽略；bat_2 的详情被接受
        st.handle_remote_event(RemoteEvent::IngestDetail(Some(serde_json::json!({
            "id": "bat_1",
            "items": [item_json("pending"), item_json("pending")]
        }))));
        assert_eq!(st.real_ingest_items().len(), 1, "bat_1 的详情被忽略");
        st.handle_remote_event(RemoteEvent::IngestDetail(Some(serde_json::json!({
            "id": "bat_2",
            "pages": [],
            "items": [item_json("pending")]
        }))));
        assert_eq!(
            st.remote
                .data
                .as_ref()
                .unwrap()
                .ingest_detail
                .as_ref()
                .unwrap()
                .get("id")
                .and_then(|v| v.as_str()),
            Some("bat_2")
        );
        // active 指向不存在的批次：回落到第一个
        st.active_batch_id = "bat_gone".to_owned();
        st.apply_remote_data(two_batches("bat_1", vec![item_json("pending")]));
        assert_eq!(st.active_batch_id, "bat_1");
        assert_eq!(st.batch_selected, 0);
    }

    #[test]
    fn sample_image_path_points_to_bundled_png() {
        let p = sample_image_path().expect("仓库内置自建示例图应可定位");
        assert!(p.is_file(), "{}", p.display());
        let bytes = std::fs::read(&p).expect("read sample image");
        assert!(bytes.starts_with(b"\x89PNG\r\n\x1a\n"), "应为 PNG 字节");
        assert_eq!(
            remote::guess_image_media_type(&p.display().to_string(), &bytes),
            Some("image/png")
        );
        let mut st = DesktopState::new();
        st.use_sample_image();
        assert!(!st.upload_path.is_empty());
        assert!(st.upload_path.ends_with("ticker-tape-sample.png"));
        assert!(st.toast.text().contains("内置自建示例图"));
    }

    #[test]
    fn auto_local_enabled_respects_acceptance_switches() {
        let none = |_k: &str| None::<String>;
        assert!(auto_local_enabled(none));
        let off = |k: &str| (k == "Q1_OFFLINE").then(|| "1".to_string());
        assert!(!auto_local_enabled(off));
        let auto_off = |k: &str| (k == "Q1_AUTO_LOCAL_OFF").then(|| "1".to_string());
        assert!(!auto_local_enabled(auto_off));
        let remote = |k: &str| (k == "Q1_REMOTE_URL").then(|| "http://127.0.0.1:8000".to_string());
        assert!(!auto_local_enabled(remote));
        let screen = |k: &str| (k == "Q1_DESKTOP_SCREEN").then(|| "d05".to_string());
        assert!(!auto_local_enabled(screen));
        let screen2 = |k: &str| (k == "Q1_SCREEN").then(|| "d05".to_string());
        assert!(!auto_local_enabled(screen2));
    }

    #[test]
    fn auto_login_falls_back_to_login_prompt_on_real_local_db() {
        let mut st = DesktopState::new();
        st.auto_local_note = Some("本地数据 · 本机库（server/data/q1.db）".to_string());
        st.remote.base_url = "http://127.0.0.1:8000".to_string();
        st.remote.username = "demo_admin".to_string();
        st.remote.password = "demo-admin-2027".to_string();
        st.auto_login = true;
        st.remote.status = RemoteStatus::Connecting;
        // 真实本地库没有 demo_admin → 401：回到未连接 + 提示登录/注册，不显示连接失败。
        st.handle_remote_event(RemoteEvent::Error(
            "服务端错误 HTTP 401 [INVALID_CREDENTIALS]: 用户名或口令错误".to_string(),
        ));
        assert!(matches!(st.remote.status, RemoteStatus::Offline));
        assert!(!st.auto_login);
        assert!(st.remote.username.is_empty());
        assert!(st.remote.password.is_empty());
        assert!(!st.remote.register);
        assert_eq!(
            st.auto_local_note.as_deref(),
            Some("本地数据 · 本机库（server/data/q1.db）")
        );
        assert!(st.toast.text().contains("请登录"), "{}", st.toast.text());
        assert!(!st.toast.text().contains("连接失败"), "{}", st.toast.text());
        // 之后用户手动登录成功 → 普通「已连接服务端」提示（不是「已接入本地数据」）。
        st.remote.username = "local_user".to_string();
        st.remote.status = RemoteStatus::Connecting;
        st.handle_remote_event(RemoteEvent::Connected { user: user() });
        assert!(st.remote.is_connected());
        assert!(
            st.toast.text().contains("已连接服务端"),
            "{}",
            st.toast.text()
        );
    }

    #[test]
    fn auto_login_success_reports_local_data_and_clears_password() {
        let mut st = DesktopState::new();
        st.auto_local_note = Some("本地数据 · 便携包内置库（q1.db）".to_string());
        st.auto_login = true;
        st.remote.password = "demo-admin-2027".to_string();
        st.remote.status = RemoteStatus::Connecting;
        st.handle_remote_event(RemoteEvent::Connected { user: user() });
        assert!(!st.auto_login);
        assert!(st.remote.is_connected());
        assert!(st.remote.password.is_empty());
        assert!(
            st.toast.text().contains("已接入本地数据"),
            "{}",
            st.toast.text()
        );
        assert!(!format!("{:?}", st.remote).contains("demo-admin-2027"));
    }

    #[test]
    fn fullscreen_toggle_defaults_off_and_flips() {
        let mut st = DesktopState::new();
        assert!(!st.fullscreen);
        assert!(!st.initial_fit_done);
        assert_eq!(st.diag_ppp, 1.0);
        st.toggle_fullscreen();
        assert!(st.fullscreen);
        st.toggle_fullscreen();
        assert!(!st.fullscreen);
    }

    // ---------------- P1/P2 电脑页（D-09～D-18，不联网） ----------------

    #[test]
    fn page_route_maps_d09_to_d18_and_aliases() {
        for (name, page) in [
            ("d09", Page::Sources),
            ("sources", Page::Sources),
            ("d10", Page::TeachingPaths),
            ("teaching", Page::TeachingPaths),
            ("paths", Page::TeachingPaths),
            ("d11", Page::KnowledgeAdmin),
            ("knowledge", Page::KnowledgeAdmin),
            ("d12", Page::QuestionsAdmin),
            ("questions", Page::QuestionsAdmin),
            ("d13", Page::Library),
            ("library", Page::Library),
            ("d14", Page::Accounts),
            ("accounts", Page::Accounts),
            ("d15", Page::Jobs),
            ("jobs", Page::Jobs),
            ("d16", Page::Backups),
            ("backups", Page::Backups),
            ("d17", Page::Workshop),
            ("workshop", Page::Workshop),
            ("d18", Page::Exam),
            ("exam", Page::Exam),
        ] {
            assert_eq!(page_route(name), Some(page), "{name}");
        }
        assert!(!Page::Sources.is_placeholder());
        assert!(!Page::Library.is_placeholder());
        assert!(!Page::Workshop.is_placeholder());
        assert!(!Page::Jobs.is_placeholder());
        assert!(!Page::TeachingPaths.is_placeholder());
        assert!(!Page::KnowledgeAdmin.is_placeholder());
        assert!(!Page::QuestionsAdmin.is_placeholder());
        assert!(!Page::Accounts.is_placeholder());
        assert!(!Page::Backups.is_placeholder());
        assert!(!Page::Exam.is_placeholder());
        assert!(Page::Echo.is_placeholder() && Page::Bag.is_placeholder());
        assert_eq!(Page::Exam.page_copy().0, "全屏做题区");
    }

    #[test]
    fn p12_demo_defaults_and_selection() {
        let st = DesktopState::new();
        // 未连接：全部走演示数据。
        assert!(!st.real_mode());
        assert_eq!(st.sources_view().len(), 6);
        assert_eq!(st.source_selected().unwrap().id, "src_demo01");
        assert_eq!(st.teaching_view().len(), 2);
        assert_eq!(st.teaching_view()[0].volume_rules.len(), 4);
        assert_eq!(st.teaching_view()[0].node_overrides.len(), 3);
        assert_eq!(st.knowledge_nodes_view().len(), 9);
        assert_eq!(st.knowledge_edges_view().len(), 8);
        assert_eq!(st.knowledge_selected().unwrap().name, "第一章 动量守恒定律");
        // 题库默认选中第 5 条 q_demo05（效果图 D-12 代表态）。
        assert_eq!(st.questions_admin.list.selected, 4);
        assert_eq!(st.questions_view().len(), 7);
        assert_eq!(st.question_selected().unwrap().id, "q_demo05");
        assert_eq!(st.question_types_view().len(), 6);
        assert_eq!(st.jobs_view().len(), 7);
        assert_eq!(st.jobs_view()[3].status, "failed");
        assert_eq!(st.backups_view().len(), 5);
        assert_eq!(st.backups_view()[4].valid, Some(false));
        let sheets = st.sheets_view();
        assert_eq!(sheets.len(), 1);
        assert_eq!(sheets[0].items.len(), 8);
        let total: f64 = sheets[0].items.iter().map(|i| i.estimated_score).sum();
        assert_eq!(total, 46.0);
    }

    #[test]
    fn sources_demo_select_edit_verify_delete() {
        let mut st = DesktopState::new();
        st.select_source(1);
        assert_eq!(st.source_selected().unwrap().id, "src_demo02");
        assert_eq!(st.source_selected().unwrap().status, "pending_review");
        st.start_source_edit();
        assert!(st.sources.editing);
        assert!(st.sources.edit_name.contains("物理"));
        st.save_source_edit();
        assert!(!st.sources.editing, "保存后退出编辑态");
        assert!(st.toast.text().contains("未连接服务端"));
        st.sources.ver_note = "验算通过".to_owned();
        st.add_source_verification();
        assert!(st.toast.text().contains("未连接服务端"));
        assert_eq!(st.sources.ver_note, "验算通过", "演示态不清空输入");
        st.sources.confirm_delete = true;
        st.delete_source();
        assert!(!st.sources.confirm_delete);
        assert!(st.toast.text().contains("未连接服务端"));
        // 筛选：只看待审（演示态 id）
        assert_eq!(
            st.sources_view()
                .iter()
                .filter(|s| s.id == "src_demo02")
                .count(),
            1
        );
    }

    #[test]
    fn teaching_demo_actions_report_offline() {
        let mut st = DesktopState::new();
        st.select_teaching_path(1);
        assert_eq!(st.teaching.list.selected, 1);
        assert_eq!(st.teaching_selected().unwrap().subject, "math");
        st.apply_teaching_path();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(!st.teaching.apply_busy);
        st.request_teaching_preview();
        assert!(!st.teaching.preview_busy, "演示态不发预览请求");
    }

    #[test]
    fn knowledge_edit_sync_and_delete_gate() {
        // 演示：编辑表单从选中节点回填；确认输入需与节点名一致。
        let mut st = DesktopState::new();
        st.select_knowledge(4);
        st.sync_knowledge_edit();
        assert_eq!(st.knowledge_selected().unwrap().id, "kn_demo05");
        assert_eq!(st.knowledge.edit_name, "反冲");
        assert_eq!(st.knowledge.edit_type, "knowledge_point");
        st.request_delete_knowledge();
        assert!(st.knowledge.confirm_delete);
        st.knowledge.delete_input = "错的".to_owned();
        st.confirm_delete_knowledge();
        assert!(st.knowledge.confirm_delete, "输入不一致不关闭弹窗");
        assert!(st.toast.text().contains("不一致"));
        st.knowledge.delete_input = "反冲".to_owned();
        st.confirm_delete_knowledge();
        assert!(!st.knowledge.confirm_delete);
        assert!(st.toast.text().contains("未连接服务端"));
        // 添加关系：to == 自己 → SELF_LOOP_EDGE。
        st.knowledge.edge_to = 4;
        st.add_knowledge_edge();
        assert!(st.toast.text().contains("SELF_LOOP_EDGE"));
        // 删除关系：演示提示。
        st.delete_knowledge_edge("ke_demo03");
        assert!(st.toast.text().contains("未连接服务端"));

        // 真实：父节点有子节点 → 删除被 409 口径拦下（弹窗不关闭）。
        let mut r = DesktopState::new();
        r.remote.status = connected_status();
        let parent = serde_json::json!({
            "id": "kn_p", "name": "动量守恒", "node_type": "knowledge_point", "subject": "physics",
            "stage": "senior", "teaching_path": "normal", "status": "approved", "version": 2,
            "description": {"concept": "c", "formula": null, "applicable_conditions": null, "common_mistakes": [], "note": "旧备注"}
        });
        let child = serde_json::json!({
            "id": "kn_c", "name": "反冲", "node_type": "knowledge_point", "subject": "physics",
            "stage": "senior", "teaching_path": "normal", "status": "approved", "version": 1, "parent_id": "kn_p"
        });
        r.apply_remote_data(RemoteData {
            nodes: vec![parent, child],
            ..RemoteData::default()
        });
        assert!(r.real_mode());
        r.select_knowledge(0);
        r.sync_knowledge_edit();
        assert_eq!(r.knowledge.edit_name, "动量守恒");
        assert_eq!(r.knowledge.edit_note, "旧备注");
        assert_eq!(r.knowledge_child_count("kn_p"), 1);
        let why = r.delete_knowledge_blocked().unwrap();
        assert!(why.contains("KNOWLEDGE_NODE_HAS_CHILDREN"), "{why}");
        r.request_delete_knowledge();
        r.knowledge.delete_input = "动量守恒".to_owned();
        r.confirm_delete_knowledge();
        assert!(r.knowledge.confirm_delete, "有子节点时不关弹窗");
        assert!(r.toast.text().contains("KNOWLEDGE_NODE_HAS_CHILDREN"));
        // 无指针：真实动作只提示未连接，不置在途。
        r.select_knowledge(1);
        r.knowledge.edit_name = "反冲（改）".to_owned();
        r.save_knowledge_node();
        assert!(r.toast.text().contains("未连接服务端"));
        assert!(!r.knowledge.busy);
        r.confirm_delete_knowledge();
        assert!(r.toast.text().contains("不一致"));
        r.request_delete_knowledge();
        r.knowledge.delete_input = "反冲".to_owned();
        r.confirm_delete_knowledge();
        assert!(!r.knowledge.confirm_delete);
        assert!(r.toast.text().contains("未连接服务端") || r.toast.text().contains("删除"));
    }

    #[test]
    fn question_select_and_delete_flow() {
        let mut st = DesktopState::new();
        st.select_question(0);
        assert_eq!(st.question_selected().unwrap().id, "q_demo01");
        assert_eq!(
            st.question_selected().unwrap().content_hash,
            "sha256:7f3a…c12e"
        );
        st.delete_question();
        assert!(st.toast.text().contains("未连接服务端"));
        // 真实：删除走命令；无指针时仅提示。
        let mut r = DesktopState::new();
        r.remote.status = connected_status();
        r.apply_remote_data(RemoteData {
            questions: vec![serde_json::json!({
                "id": "q_real", "subject": "physics", "question_form": "solution", "difficulty": "medium",
                "status": "approved", "ownership": "personal", "stem": {"text": "真实题干"}, "answer": "A"
            })],
            ..RemoteData::default()
        });
        assert!(r.real_mode());
        assert_eq!(r.question_selected().unwrap().id, "q_real");
        assert_eq!(r.question_selected().unwrap().stem_text, "真实题干");
        r.delete_question();
        assert!(r.toast.text().contains("未连接服务端"));
        assert!(!r.questions_admin.list.busy);
    }

    #[test]
    fn real_p12_list_events_update_state() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(RemoteData {
            nodes: vec![serde_json::json!({"id": "kn_p", "name": "动量守恒"})],
            ..RemoteData::default()
        });
        assert!(st.real_mode());

        // D-09：列表 + 详情 + 通用动作失败提示。
        st.handle_remote_event(RemoteEvent::Sources(vec![serde_json::json!({
            "id": "src_1", "name": "真实教材", "level": "B", "source_type": "textbook",
            "status": "approved", "usage_scope": "personal", "version": "2026",
            "locator": {"page": "42"}, "entered_by": "u_1"
        })]));
        assert!(st.sources.list.loaded && !st.sources.list.loading);
        assert_eq!(st.sources_view().len(), 1);
        assert_eq!(st.source_selected().unwrap().name, "真实教材");
        st.sources.list.detail_key = "src_1".to_owned();
        st.handle_remote_event(RemoteEvent::SourceDetail {
            source_id: "src_1".to_owned(),
            detail: Some(serde_json::json!({
                "id": "src_1", "name": "真实教材（修订）", "level": "B", "source_type": "textbook",
                "status": "approved", "usage_scope": "personal"
            })),
            error: None,
        });
        assert_eq!(st.source_selected().unwrap().name, "真实教材（修订）");
        st.sources.list.busy = true;
        st.handle_remote_event(RemoteEvent::Action {
            ok: false,
            message: "删除出处失败：服务端错误 HTTP 409 [SOURCE_IN_USE]".to_owned(),
        });
        assert!(!st.sources.list.busy);
        assert!(st.toast.text().contains("409"));

        // D-10：教学路径列表 + 预览 + apply 结果。
        st.handle_remote_event(RemoteEvent::TeachingPaths(vec![serde_json::json!({
            "id": "tp_1", "name": "物理 · 一阶段样板", "subject": "physics", "stage": "senior",
            "volume_rules": [{"volume": "选必一", "teaching_path": "normal", "note": "一阶段"}],
            "node_overrides": [{"node_id": "kn_p", "teaching_path": "skip", "note": "覆盖"}],
            "is_default": true, "status": "draft", "version": 3
        })]));
        assert_eq!(st.teaching_view().len(), 1);
        assert_eq!(
            st.teaching_view()[0].node_overrides[0].node_name,
            "动量守恒",
            "节点 ID 解析成名称"
        );
        st.handle_remote_event(RemoteEvent::ApplyPreview {
            path_id: "tp_1".to_owned(),
            preview: Some(serde_json::json!({
                "would_change": 1, "unchanged": 0,
                "nodes": [{"node_id": "kn_p", "name": "动量守恒", "from_path": "pending", "to_path": "normal", "to_note": "册次规则 R1", "changed": true}]
            })),
            error: None,
        });
        let pv = st.teaching.preview.clone().expect("preview");
        assert_eq!(pv.would_change, 1);
        assert!(pv.nodes[0].changed);
        st.handle_remote_event(RemoteEvent::ApplyDone {
            path_id: "tp_1".to_owned(),
            result: Some(serde_json::json!({
                "applied": 1, "unchanged": 0, "version": 4,
                "nodes": [{"name": "动量守恒", "from_path": "pending", "to_path": "normal", "changed": true}]
            })),
            error: None,
        });
        assert_eq!(st.teaching.applied.as_ref().map(|a| a.applied), Some(1));
        assert!(!st.teaching.apply_busy);
        st.handle_remote_event(RemoteEvent::ApplyPreview {
            path_id: "tp_1".to_owned(),
            preview: None,
            error: Some("服务端错误 HTTP 404 [TEACHING_PATH_NOT_FOUND]".to_owned()),
        });
        assert!(st.teaching.preview.is_none());
        let perr = st.teaching.preview_error.clone().unwrap_or_default();
        assert!(perr.contains("TEACHING_PATH_NOT_FOUND"));

        // D-12：题目详情覆盖列表项。
        st.handle_remote_event(RemoteEvent::QuestionDetail {
            question_id: "q_missing".to_owned(),
            detail: Some(serde_json::json!({"id": "q_missing", "stem": {"text": "x"}})),
            error: None,
        });
        assert!(
            st.questions_view().is_empty(),
            "列表里没有的题目不会被塞进列表"
        );

        // D-13：题型卡列表 + 详情。
        st.handle_remote_event(RemoteEvent::QuestionTypes(vec![serde_json::json!({
            "id": "qt_1", "name": "碰撞中的动量守恒", "subject": "physics", "status": "approved", "version": 2,
            "question_signals": ["时间极短"], "similarity_points": {"stem_structure": "两物体", "known_asked": "初末速度", "key_conditions": "合外力为零", "asking_style": "求共速"}
        })]));
        assert_eq!(st.question_types_view().len(), 1);
        st.library.list.detail_key = "qt_1".to_owned();
        st.handle_remote_event(RemoteEvent::QuestionTypeDetail {
            type_id: "qt_1".to_owned(),
            detail: Some(serde_json::json!({"id": "qt_1", "name": "碰撞中的动量守恒（修订）", "status": "approved"})),
            error: None,
        });
        assert_eq!(st.question_types_view()[0].name, "碰撞中的动量守恒（修订）");

        // D-15：任务列表事件同步 data 与统计。
        st.handle_remote_event(RemoteEvent::Jobs(vec![
            serde_json::json!({"id": "job_1", "type": "ingest.recognize", "status": "queued", "attempts": 0}),
            serde_json::json!({"id": "job_2", "type": "grading.finalize", "status": "failed", "attempts": 3, "error": "超时"}),
        ]));
        assert_eq!(st.jobs_view().len(), 2);
        let d = st.remote.data.as_ref().unwrap();
        assert_eq!(d.jobs_total, 2);
        assert_eq!(d.jobs_failed, 1);

        // D-16：备份列表 / 校验 / 操作结果。
        st.handle_remote_event(RemoteEvent::Backups(vec![serde_json::json!({
            "id": "bk_1", "filename": "q1-backup-20270101-031200.zip", "size_bytes": 13212058, "created_at": "2027-01-01T03:12:00Z"
        })]));
        assert_eq!(st.backups_view().len(), 1);
        assert_eq!(st.backups_view()[0].valid, None);
        st.handle_remote_event(RemoteEvent::BackupVerify {
            backup_id: "bk_1".to_owned(),
            valid: false,
            message: "校验失败（valid=false · BACKUP_CORRUPT）".to_owned(),
        });
        assert_eq!(st.backups_view()[0].valid, Some(false));
        assert!(st.toast.text().contains("valid=false"));
        st.handle_remote_event(RemoteEvent::BackupAction {
            ok: true,
            message: "已恢复到受控恢复目录：restored-1.db（3 个文件）· 运行库未改动".to_owned(),
        });
        assert!(
            st.backups_admin
                .restored
                .as_ref()
                .unwrap()
                .contains("restored-1.db")
        );

        // D-17：选题单列表 + 详情 + 组卷结果。
        st.handle_remote_event(RemoteEvent::Sheets(vec![serde_json::json!({
            "id": "sh_1", "title": "周末小卷", "status": "draft", "item_count": 2
        })]));
        assert_eq!(st.sheets_view().len(), 1);
        st.workshop_admin.list.detail_key = "sh_1".to_owned();
        st.handle_remote_event(RemoteEvent::SheetDetail {
            sheet_id: "sh_1".to_owned(),
            detail: Some(serde_json::json!({
                "id": "sh_1", "title": "周末小卷", "status": "draft", "item_count": 1,
                "items": [{"question_id": "q_1", "order": 1, "question": {"question_form": "choice", "difficulty": "basic", "stem": {"text": "题干"}, "estimated_score": 3}}]
            })),
            error: None,
        });
        assert_eq!(st.sheet_selected().unwrap().items.len(), 1);
        st.handle_remote_event(RemoteEvent::SheetAssembled {
            sheet_id: "sh_1".to_owned(),
            result: Some(serde_json::json!({"question_count": 1, "estimated_total_score": 3.0, "groups": {"by_knowledge_point": [{"label": "动量守恒", "count": 1}]}})),
            error: None,
        });
        let a = st.workshop_admin.assemble.clone().expect("assemble");
        assert_eq!(a.question_count, 1);
        assert_eq!(a.estimated_total_score, 3.0);

        // 断开：P1/P2 状态全部回到演示。
        st.handle_remote_event(RemoteEvent::Disconnected);
        assert!(!st.sources.list.loaded);
        assert!(!st.library.list.loaded);
        assert!(st.backups_admin.restored.is_none());
        assert_eq!(st.sources_view().len(), 6, "断开后回到演示数据");
    }

    #[test]
    fn jobs_cancel_retry_gate() {
        let mut st = DesktopState::new();
        st.cancel_job("job_demo03", "done");
        assert!(st.toast.text().contains("JOB_NOT_CANCELLABLE"));
        st.cancel_job("job_demo01", "queued");
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(!st.jobs_admin.list.busy);
        st.retry_job("job_demo03", "done");
        assert!(st.toast.text().contains("JOB_NOT_RETRYABLE"));
        st.retry_job("job_demo04", "failed");
        assert!(st.toast.text().contains("未连接服务端"));
        // 真实：无指针 → 提示未连接、不置在途。
        let mut r = DesktopState::new();
        r.remote.status = connected_status();
        r.apply_remote_data(RemoteData::default());
        r.cancel_job("job_1", "running");
        assert!(r.toast.text().contains("未连接服务端"));
        assert!(!r.jobs_admin.list.busy);
        r.retry_job("job_2", "failed");
        assert!(r.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn backups_verify_restore_gate() {
        let mut st = DesktopState::new();
        // 未校验 → 不可恢复。
        st.backups_admin.list.selected = 2;
        assert_eq!(st.backup_selected().unwrap().id, "bk_demo03");
        st.restore_backup();
        assert!(st.toast.text().contains("尚未校验"));
        // 校验通过后（演示）→ 恢复仍提示未连接。
        st.verify_backup("bk_demo03");
        assert_eq!(st.backups_admin.verify.get("bk_demo03"), Some(&true));
        st.restore_backup();
        assert!(st.toast.text().contains("未连接服务端"));
        // 校验失败（演示第 5 条）→ 恢复不可用。
        st.backups_admin.list.selected = 4;
        st.verify_backup("bk_demo05");
        assert_eq!(st.backups_admin.verify.get("bk_demo05"), Some(&false));
        st.restore_backup();
        assert!(st.toast.text().contains("校验失败"));
        st.create_backup();
        assert!(st.toast.text().contains("未连接服务端"));
        // 真实：非 admin（backups_forbidden）由页面提示 403；操作无指针 → 未连接。
        let mut r = DesktopState::new();
        r.remote.status = connected_status();
        r.apply_remote_data(RemoteData {
            backups_forbidden: true,
            ..RemoteData::default()
        });
        assert!(r.backups_admin.forbidden);
        r.create_backup();
        assert!(r.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn workshop_matrix_toggle_and_assemble_demo() {
        let mut st = DesktopState::new();
        st.seed_workshop();
        assert_eq!(st.workshop_admin.selected_cells.len(), 5);
        st.toggle_matrix_cell(0, 1);
        assert_eq!(st.workshop_admin.selected_cells.len(), 4);
        st.toggle_matrix_cell(0, 2); // 校验未过：不可勾选
        assert_eq!(st.workshop_admin.selected_cells.len(), 4);
        assert!(st.toast.text().contains("不可勾选"));
        st.toggle_matrix_cell(1, 1); // 生成失败：不可勾选
        assert_eq!(st.workshop_admin.selected_cells.len(), 4);
        st.toggle_matrix_cell(0, 1);
        assert_eq!(st.workshop_admin.selected_cells.len(), 5);
        st.open_matrix_drawer(0, 1);
        assert_eq!(st.workshop_admin.drawer, Some((0, 1)));
        st.close_matrix_drawer();
        assert_eq!(st.workshop_admin.drawer, None);
        st.assemble_sheet();
        let a = st.workshop_admin.assemble.clone().expect("assemble demo");
        assert_eq!(a.question_count, 8);
        assert_eq!(a.estimated_total_score, 46.0);
        assert!(st.toast.text().contains("组卷"));
    }

    #[test]
    fn exam_demo_flow_counts_finish_and_exit() {
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[("Q1_DESKTOP_SCREEN", "d18"), ("Q1_EXAM_ELAPSED", "522")]),
        );
        assert_eq!(st.page, Page::Exam);
        assert!(st.exam.active && st.exam.demo && !st.exam.real);
        assert_eq!(st.exam.questions.len(), 10);
        assert_eq!(st.exam.index, 4);
        assert!((st.exam.elapsed - 522.0).abs() < 1e-3);
        assert!(st.exam.side_open);
        assert_eq!(st.exam.questions[4].options.len(), 0, "第 5 题为解答题");
        let (answered, marked, unanswered) = st.exam_counts();
        assert_eq!(answered, 7);
        assert_eq!(marked, vec![5]);
        assert_eq!(unanswered, vec![5, 9, 10]);
        // 切题保存草稿、恢复已答内容。
        st.exam.draft = "新草稿".to_owned();
        st.exam_next();
        assert_eq!(st.exam.index, 5);
        assert_eq!(st.exam.draft, "A", "第 6 题已答 A");
        st.exam_prev();
        assert_eq!(st.exam.index, 4);
        assert_eq!(st.exam.draft, "新草稿");
        // 存疑标记.
        st.exam_toggle_mark();
        assert!(!st.exam.marked[4]);
        st.exam_toggle_mark();
        assert!(st.exam.marked[4]);
        // 交卷确认 → 仍要交卷 → 演示汇总（不判分）。
        st.exam_request_finish();
        assert!(st.exam.confirm);
        st.exam_cancel_finish();
        assert!(!st.exam.confirm);
        st.exam_request_finish();
        st.exam_confirm_finish();
        assert!(!st.exam.confirm);
        let s = st.exam.summary.clone().expect("summary");
        assert_eq!(s.total, 10);
        assert_eq!(s.answered, 7);
        assert_eq!(s.unanswered, 3);
        assert_eq!(s.correct, 0, "演示题不判分");
        // 再来一组 → 重置；退出 → 回批阅台并清空做题态。
        st.exam_again();
        assert!(st.exam.summary.is_none());
        assert_eq!(st.exam.index, 4);
        assert_eq!(st.page, Page::Exam);
        st.exit_exam();
        assert_eq!(st.page, Page::Exam, "第一次退出先弹确认弹窗");
        assert!(st.exam.exit_confirm);
        st.confirm_exit_exam();
        assert_eq!(st.page, Page::Grading);
        assert!(!st.exam.active);
        assert!(st.exam.questions.is_empty());
    }

    #[test]
    fn exam_real_events_build_session_answer_and_summary() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(RemoteData::default());
        st.begin_exam();
        // 无后台指针：创建命令发不出去 → 回演示题并带原因。
        assert!(st.exam.demo && !st.exam.real);
        assert!(
            st.exam
                .error
                .as_deref()
                .unwrap_or("")
                .contains("未连接服务端")
        );
        st.handle_remote_event(RemoteEvent::ExamSession {
            detail: Some(serde_json::json!({
                "id": "ps_1", "title": "热身小练", "status": "active",
                "questions": [{"id": "q_1", "subject": "physics", "question_form": "choice", "difficulty": "basic",
                    "stem": {"text": "小球撞墙"}, "options": [{"key": "A", "content": "-7 kg·m/s"}], "knowledge_points": ["动量"]}],
                "answers": [{"question_id": "q_1", "answer": "A", "is_correct": true}]
            })),
            error: None,
        });
        assert!(st.exam.real && !st.exam.demo && st.exam.active);
        assert_eq!(st.exam.session_id, "ps_1");
        assert_eq!(st.exam.questions.len(), 1);
        assert_eq!(st.exam.draft, "A", "从会话作答恢复草稿");
        assert!(st.exam.error.is_none());
        assert_eq!(st.exam_counts(), (1, vec![], vec![]));
        st.handle_remote_event(RemoteEvent::ExamAnswer {
            question_id: "q_1".to_owned(),
            is_correct: Some(false),
        });
        assert_eq!(st.exam.answers[0].is_correct, Some(false));
        st.handle_remote_event(RemoteEvent::ExamFinished {
            summary: Some(serde_json::json!({
                "session_id": "ps_1", "status": "finished", "total": 1, "answered": 1, "correct": 0,
                "wrong": 1, "pending": 0, "unanswered": 0, "score": 0.0, "max_score": 1.0, "duration_seconds": 30
            })),
            session: Some(serde_json::json!({"id": "ps_1", "questions": [], "answers": []})),
            error: None,
        });
        let s = st.exam.summary.clone().expect("summary");
        assert_eq!(s.total, 1);
        assert_eq!(s.wrong, 1);
        assert_eq!(s.duration_seconds, 30);
        assert!(st.toast.text().contains("已交卷"));
        // 创建失败（不足 5 题 409）→ 回演示题 + 原因。
        st.handle_remote_event(RemoteEvent::ExamSession {
            detail: None,
            error: Some("服务端错误 HTTP 409 [PRACTICE_INSUFFICIENT_QUESTIONS]".to_owned()),
        });
        assert!(st.exam.demo && !st.exam.real);
        assert_eq!(st.exam.questions.len(), 10, "回退到演示题");
        assert!(
            st.exam
                .error
                .unwrap()
                .contains("PRACTICE_INSUFFICIENT_QUESTIONS")
        );
    }

    #[test]
    fn env_overrides_p12_key_states() {
        // D-11 删除确认弹窗（选中「反冲」）。
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[("Q1_DESKTOP_SCREEN", "d11"), ("Q1_D11_MODAL", "1")]),
        );
        assert_eq!(st.page, Page::KnowledgeAdmin);
        assert!(st.knowledge.confirm_delete);
        assert_eq!(st.knowledge_selected().unwrap().id, "kn_demo05");
        assert_eq!(st.knowledge.edit_name, "反冲");
        // D-12 内容重复弹窗。
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[("Q1_DESKTOP_SCREEN", "d12"), ("Q1_D12_DUP", "1")]),
        );
        assert_eq!(st.page, Page::QuestionsAdmin);
        assert!(st.questions_admin.duplicate);
        // D-17 抽屉。
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[("Q1_DESKTOP_SCREEN", "d17"), ("Q1_D17_DRAWER", "1")]),
        );
        assert_eq!(st.page, Page::Workshop);
        assert_eq!(st.workshop_admin.drawer, Some((0, 1)));
        // D-18 交卷确认。
        let mut st = DesktopState::new();
        apply_env_overrides(
            &mut st,
            env(&[
                ("Q1_DESKTOP_SCREEN", "d18"),
                ("Q1_EXAM_CONFIRM", "1"),
                ("Q1_EXAM_ELAPSED", "522"),
            ]),
        );
        assert!(st.exam.confirm);
        let (a, m, u) = st.exam_counts();
        assert_eq!((a, m, u), (7, vec![5], vec![5, 9, 10]));
        // 其余路由经环境变量可达（D-09/10/13/14/15/16）。
        for (name, page) in [
            ("d09", Page::Sources),
            ("d10", Page::TeachingPaths),
            ("d13", Page::Library),
            ("d14", Page::Accounts),
            ("d15", Page::Jobs),
            ("d16", Page::Backups),
        ] {
            let mut s = DesktopState::new();
            apply_env_overrides(&mut s, env(&[("Q1_DESKTOP_SCREEN", name)]));
            assert_eq!(s.page, page, "{name}");
        }
    }

    // ---------------- 阶段 A：P1/P2 写接口表单与事件（不联网） ----------------

    #[test]
    fn source_create_body_and_offline_gate() {
        let mut st = DesktopState::new();
        st.open_new_source();
        assert!(st.sources.new_open);
        assert_eq!(st.sources.new_level, "B");
        assert_eq!(st.sources.new_type, "textbook");
        assert_eq!(st.sources.new_scope, "local_only");
        // 未连接：不发请求、保留表单并提示
        st.sources.new_name = "物理课程标准".into();
        st.create_source();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(st.sources.new_open);
        // 缺必填
        st.sources.new_name.clear();
        assert!(DesktopState::source_create_body(&st.sources).is_err());
        st.sources.new_name = "物理课程标准".into();
        st.sources.new_entered_by.clear();
        assert!(DesktopState::source_create_body(&st.sources).is_err());
        st.sources.new_entered_by = "阿星".into();
        st.sources.new_scope = "personal".into();
        st.sources.new_page = " 42 ".into();
        st.sources.new_chapter = "第一章".into();
        st.sources.new_version = "2026 版".into();
        st.sources.new_license = "内部使用".into();
        st.sources.new_url = "https://example.test/doc".into();
        let body = DesktopState::source_create_body(&st.sources).expect("body");
        assert_eq!(body["level"], "B");
        assert_eq!(body["source_type"], "textbook");
        assert_eq!(body["name"], "物理课程标准");
        assert_eq!(body["usage_scope"], "personal");
        assert_eq!(body["entered_by"], "阿星");
        assert_eq!(body["locator"]["page"], "42");
        assert_eq!(body["locator"]["question_no"], serde_json::Value::Null);
        assert_eq!(body["locator"]["chapter"], "第一章");
        assert_eq!(body["locator"]["section"], serde_json::Value::Null);
        assert_eq!(body["version"], "2026 版");
        assert_eq!(body["license_note"], "内部使用");
        assert_eq!(body["url"], "https://example.test/doc");
        assert!(body.get("status").is_none(), "status 由服务端管理");
    }

    #[test]
    fn teaching_rule_parsers_and_edit_body() {
        let rules =
            DesktopState::teaching_rules_from_text("选必一|normal|一阶段\n必修三|skip|\n\n")
                .expect("rules");
        assert_eq!(rules.len(), 2);
        assert_eq!(rules[0]["volume"], "选必一");
        assert_eq!(rules[0]["teaching_path"], "normal");
        assert_eq!(rules[0]["note"], "一阶段");
        assert_eq!(rules[1]["note"], serde_json::Value::Null);
        assert!(
            DesktopState::teaching_rules_from_text("选必一|bad|x")
                .unwrap_err()
                .contains("第 1 行")
        );
        let ov = DesktopState::teaching_overrides_from_text("kn_1|pending|拓展").expect("ov");
        assert_eq!(ov[0]["node_id"], "kn_1");
        assert_eq!(ov[0]["teaching_path"], "pending");
        assert!(DesktopState::teaching_overrides_from_text("|normal|").is_err());
        // 离线不写：new / edit / delete 都提示未连接且保留输入
        let mut st = DesktopState::new();
        st.open_new_teaching();
        st.teaching.new_name = "物理 · 测试".into();
        st.create_teaching_path();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(st.teaching.new_open);
        st.start_teaching_edit();
        assert!(st.teaching.edit_open);
        assert!(!st.teaching.edit_rules.is_empty());
        st.teaching.edit_name = "改名".into();
        st.save_teaching_edit();
        assert!(st.toast.text().contains("未连接服务端"));
        assert_eq!(st.teaching.edit_name, "改名");
        st.delete_teaching_path();
        assert!(st.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn knowledge_create_body_and_parent_edit() {
        let mut st = DesktopState::new();
        st.open_new_knowledge();
        assert!(st.knowledge.new_open);
        st.knowledge.new_name = "动量定理".into();
        st.knowledge.new_parent = "kn_demo01".into();
        st.knowledge.new_note = "合外力冲量".into();
        let body = DesktopState::knowledge_create_body(&st.knowledge).expect("body");
        assert_eq!(body["name"], "动量定理");
        assert_eq!(body["parent_id"], "kn_demo01");
        assert_eq!(body["node_type"], "knowledge_point");
        assert_eq!(body["teaching_path"], "normal");
        assert_eq!(body["description"]["concept"], "");
        assert_eq!(body["description"]["formula"], serde_json::Value::Null);
        assert_eq!(
            body["description"]["common_mistakes"],
            serde_json::json!([])
        );
        assert_eq!(body["description"]["note"], "合外力冲量");
        st.knowledge.new_parent.clear();
        let body = DesktopState::knowledge_create_body(&st.knowledge).expect("body2");
        assert_eq!(body["parent_id"], serde_json::Value::Null);
        assert!(DesktopState::knowledge_create_body(&KnowledgeUi::default()).is_err());
        st.create_knowledge_node();
        assert!(st.toast.text().contains("未连接服务端"));
        // 编辑：sync 回填 edit_parent（根节点为空）
        st.select_knowledge(4);
        st.sync_knowledge_edit();
        assert_eq!(st.knowledge.edit_parent, "");
        st.knowledge.edit_parent = "kn_demo03".into();
        assert_eq!(&st.knowledge.edit_parent, "kn_demo03");
    }

    #[test]
    fn question_create_edit_bodies_and_duplicate_modal() {
        let mut st = DesktopState::new();
        st.open_new_question();
        assert!(st.questions_admin.new_open);
        assert!(DesktopState::question_create_body(&st.questions_admin).is_err());
        st.questions_admin.new_stem = "小球撞墙的动量变化量".into();
        st.questions_admin.new_answer = "-7 kg·m/s".into();
        st.questions_admin.new_analysis = "取向右为正\n末动量 p=-3\nΔp=-7".into();
        st.questions_admin.new_knowledge = "动量定理、动量".into();
        st.questions_admin.new_form = "fill_blank".into();
        st.questions_admin.new_difficulty = "medium".into();
        let body = DesktopState::question_create_body(&st.questions_admin).expect("create body");
        assert_eq!(body["question_form"], "fill_blank");
        assert_eq!(body["difficulty"], "medium");
        assert_eq!(body["stem"]["text"], "小球撞墙的动量变化量");
        assert_eq!(body["stem"]["latex"], serde_json::json!([]));
        assert_eq!(body["answer"], "-7 kg·m/s");
        assert_eq!(
            body["knowledge_points"],
            serde_json::json!(["动量定理", "动量"])
        );
        assert_eq!(
            body["analysis"]["steps"].as_array().map(|a| a.len()),
            Some(3)
        );
        assert_eq!(body["analysis"]["steps"][0]["index"], 1);
        assert_eq!(
            body["analysis"]["steps"][0]["basis"],
            serde_json::Value::Null
        );
        assert!(body.get("status").is_none());
        st.create_question();
        assert!(st.toast.text().contains("未连接服务端"));
        // 编辑回填与 PATCH 体
        st.select_question(4);
        st.start_question_edit();
        assert!(st.questions_admin.editing);
        assert!(st.questions_admin.edit_stem.contains("滑块 A"));
        assert_eq!(
            st.questions_admin.edit_answer,
            "(1) v = 1.5 m/s   (2) E_p = 4.5 J"
        );
        let q = st.question_selected().unwrap();
        st.questions_admin.edit_stem = "新题干".into();
        let body = DesktopState::question_edit_body(&st.questions_admin, &q).expect("edit body");
        assert_eq!(body["stem"]["text"], "新题干");
        assert!(body["stem"].get("latex").is_some());
        assert!(body["stem"].get("figure_refs").is_some());
        assert_eq!(
            body["knowledge_points"],
            serde_json::json!(["动量守恒", "机械能守恒"])
        );
        assert!(body.get("status").is_none());
        st.save_question_edit();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(st.questions_admin.editing, "离线保存失败保留编辑态");
        st.cancel_question_edit();
        // 真实模式 409 QUESTION_DUPLICATE → 打开重复弹窗
        let mut r = DesktopState::new();
        r.remote.status = connected_status();
        r.apply_remote_data(RemoteData::default());
        r.handle_remote_event(RemoteEvent::Action {
            ok: false,
            message: "新建题目失败：服务端错误 HTTP 409 [QUESTION_DUPLICATE]".to_owned(),
        });
        assert!(r.questions_admin.duplicate);
    }

    #[test]
    fn question_type_create_edit_and_sheet_pick() {
        let mut st = DesktopState::new();
        st.open_new_question_type();
        assert!(st.library.new_open);
        assert!(DesktopState::question_type_create_body(&st.library).is_err());
        st.library.new_name = "碰撞中的动量守恒".into();
        st.library.new_knowledge = "动量守恒、碰撞".into();
        st.library.new_methods = "守恒思想".into();
        st.library.new_signals = "时间极短".into();
        st.library.new_sim_stem = "两物体作用".into();
        st.library.new_traps = "漏判摩擦、未定正向".into();
        st.library.new_mistakes = "不规定正方向".into();
        st.library.new_norms = "写单位".into();
        st.library.new_dmax = "extension".into();
        let body = DesktopState::question_type_create_body(&st.library).expect("qt body");
        assert_eq!(body["name"], "碰撞中的动量守恒");
        assert_eq!(body["subject"], "physics");
        assert_eq!(body["exam_frequency"], "medium");
        assert_eq!(body["difficulty_range"]["min"], "basic");
        assert_eq!(body["difficulty_range"]["max"], "extension");
        assert_eq!(body["similarity_points"]["stem_structure"], "两物体作用");
        assert_eq!(
            body["similarity_points"]["common_traps"],
            serde_json::json!(["漏判摩擦", "未定正向"])
        );
        assert_eq!(
            body["pitfalls_and_norms"]["common_mistakes"],
            serde_json::json!(["不规定正方向"])
        );
        assert_eq!(
            body["pitfalls_and_norms"]["normative_requirements"],
            serde_json::json!(["写单位"])
        );
        assert_eq!(body["applicable_forms"], serde_json::json!([]));
        assert_eq!(body["solution_flow"], serde_json::json!([]));
        assert!(body.get("status").is_none());
        st.create_question_type();
        assert!(st.toast.text().contains("未连接服务端"));
        // 编辑：只有 draft / rejected 可改；已通过示例被本地拦下
        st.select_question_type(0);
        st.start_question_type_edit();
        assert!(st.library.editing);
        let before = st.library.edit_name.clone();
        st.save_question_type_edit();
        assert!(st.toast.text().contains("CONTENT_NOT_EDITABLE"));
        assert_eq!(st.library.edit_name, before);
        st.cancel_question_type_edit();
        assert!(!st.library.editing);
        // 选择草稿卡（第 5 张）可进入保存路径；离线提示未连接
        st.select_question_type(4);
        st.start_question_type_edit();
        st.library.edit_methods = "能量观点".into();
        st.save_question_type_edit();
        assert!(st.toast.text().contains("未连接服务端"));
        // 加入选题单：离线提示；选题单选择模态打开
        st.cancel_question_type_edit();
        st.select_question_type(0);
        st.open_question_type_sheet_pick();
        assert!(st.library.pick_sheet);
        let sheets = st.available_sheets();
        assert!(!sheets.is_empty());
        st.add_question_type_to_sheet();
        assert!(st.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn admin_users_event_and_role_gate() {
        let mut st = DesktopState::new();
        st.handle_remote_event(RemoteEvent::AdminUsers {
            items: vec![
                serde_json::json!({"id": "u_1", "username": "demo_admin", "display_name": "阿星", "role": "admin", "created_at": "2027-01-01T00:00:00Z", "updated_at": "2027-01-01T00:00:00Z"}),
                serde_json::json!({"id": "u_2", "username": "demo_member", "display_name": null, "role": "member"}),
            ],
            total: 2,
            forbidden: false,
            error: None,
        });
        assert!(!st.real_mode(), "未连接时页面仍用离线示例");
        assert!(st.admin_users_view().is_empty());
        // 真实连接（状态 + 首屏数据）
        st.remote.status = connected_status();
        st.apply_remote_data(RemoteData::default());
        assert_eq!(st.admin_users_view().len(), 2);
        assert_eq!(st.admin_users_view()[0].label(), "阿星");
        assert_eq!(st.admin_users_view()[1].label(), "demo_member");
        assert_eq!(st.accounts.total, 2);
        // 无后台句柄：真实模式下只提示未连接
        st.set_user_role("u_2", "admin");
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(!st.accounts.list.busy);
        // 非管理员：403 口径
        st.remote.status = RemoteStatus::Connected {
            username: "demo_member".into(),
            role: "member".into(),
        };
        st.set_user_role("u_2", "admin");
        assert!(st.toast.text().contains("403 FORBIDDEN"));
        // 非法的目标角色
        st.remote.status = connected_status();
        st.set_user_role("u_2", "owner");
        assert!(st.toast.text().contains("角色参数不合法"));
        // 403 事件：标记 forbidden
        st.handle_remote_event(RemoteEvent::AdminUsers {
            items: vec![],
            total: 0,
            forbidden: true,
            error: None,
        });
        assert!(st.accounts.forbidden);
        assert!(st.toast.text().contains("403 FORBIDDEN"));
        // 失败的 Action 只清在途并保留错误码，不弹假成功
        st.accounts.list.busy = true;
        st.handle_remote_event(RemoteEvent::Action {
            ok: false,
            message: "调整账号角色失败：服务端错误 HTTP 409 [LAST_ADMIN_REQUIRED]".into(),
        });
        assert!(!st.accounts.list.busy);
        assert!(st.toast.text().contains("409"));
    }

    #[test]
    fn job_create_body_and_new_job_modal() {
        let mut st = DesktopState::new();
        st.open_new_job();
        assert!(st.jobs_admin.new_open);
        assert_eq!(st.jobs_admin.new_type, "noop");
        let body = DesktopState::job_create_body(&st.jobs_admin).expect("job body");
        assert_eq!(body["type"], "noop");
        assert!(body.get("idempotency_key").is_none());
        assert!(body.get("payload_ref").is_none());
        st.jobs_admin.new_idempotency = "manual-001".into();
        st.jobs_admin.new_payload_ref = "sheet_demo01:v1".into();
        let body = DesktopState::job_create_body(&st.jobs_admin).expect("job body 2");
        assert_eq!(body["idempotency_key"], "manual-001");
        assert_eq!(body["payload_ref"], "sheet_demo01:v1");
        st.jobs_admin.new_type.clear();
        assert!(DesktopState::job_create_body(&st.jobs_admin).is_err());
        st.jobs_admin.new_type = "noop".into();
        st.create_job();
        assert!(st.toast.text().contains("未连接服务端"));
    }

    #[test]
    fn sheet_item_add_remove_and_print_preview_bodies() {
        let mut st = DesktopState::new();
        // sheet order 解析
        assert_eq!(DesktopState::parse_sheet_order("  ").unwrap(), None);
        assert_eq!(DesktopState::parse_sheet_order("3").unwrap(), Some(3));
        assert!(DesktopState::parse_sheet_order("0").is_err());
        assert!(DesktopState::parse_sheet_order("1001").is_err());
        assert!(DesktopState::parse_sheet_order("abc").is_err());
        // 离线 add / remove 均提示未连接且保留输入
        st.open_sheet_add();
        assert!(st.workshop_admin.add_open);
        st.workshop_admin.add_order = "2".into();
        st.add_sheet_item();
        assert!(st.toast.text().contains("未连接服务端"));
        assert_eq!(st.workshop_admin.add_order, "2");
        st.remove_sheet_item("sheet_demo01", "q_demo01");
        assert!(st.toast.text().contains("未连接服务端"));
        // A4 预览请求体
        let sheet = st.sheet_selected().expect("demo sheet");
        let body = DesktopState::print_preview_body(&sheet);
        assert_eq!(body["template_id"], "a4_sheet");
        assert_eq!(body["target"], "a4");
        assert_eq!(body["payload"]["title"], "动量守恒 · 周末小卷");
        assert!(
            body["payload"]["subtitle"]
                .as_str()
                .unwrap()
                .contains("8 题")
        );
        let qs = body["payload"]["questions"].as_array().unwrap();
        assert_eq!(qs.len(), 8);
        assert!(qs[0].as_str().unwrap().starts_with("1. "));
        assert!(body["payload"]["notes"].is_string());
        st.request_print_preview();
        assert!(st.toast.text().contains("未连接服务端"));
        assert!(!st.workshop_admin.print_busy);
        // 真实模式成功事件：解析结果并展示
        let mut r = DesktopState::new();
        r.remote.status = connected_status();
        r.apply_remote_data(RemoteData::default());
        r.workshop_admin.print_busy = true;
        r.handle_remote_event(RemoteEvent::PrintPreview {
            result: Some(serde_json::json!({
                "template_id": "a4_sheet", "target": "a4", "content_type": "text/html; charset=utf-8",
                "byte_size": 2048, "sha256": "abcdef0123456789",
                "html": "<html><body><h1>动量守恒 · 周末小卷</h1><p>第 1 题</p></body></html>"
            })),
            error: None,
        });
        assert!(!r.workshop_admin.print_busy);
        let pv = r.workshop_admin.print_preview.clone().expect("preview");
        assert_eq!(pv.byte_size, 2048);
        assert!(pv.text_preview.contains("动量守恒"));
        assert!(r.toast.text().contains("A4 预览已生成"));
        r.handle_remote_event(RemoteEvent::PrintPreview {
            result: None,
            error: Some("服务端错误 HTTP 422 [VALIDATION_ERROR]".into()),
        });
        assert!(
            r.workshop_admin
                .print_error
                .as_deref()
                .unwrap()
                .contains("422")
        );
    }

    #[test]
    fn exam_exit_confirm_keeps_real_session_for_resume() {
        let mut st = DesktopState::new();
        st.remote.status = connected_status();
        st.apply_remote_data(RemoteData::default());
        st.goto(Page::Exam);
        st.handle_remote_event(RemoteEvent::ExamSession {
            detail: Some(serde_json::json!({
                "id": "ps_9", "title": "热身小练", "status": "active",
                "questions": [{"id": "q_1", "subject": "physics", "question_form": "choice", "difficulty": "basic", "stem": {"text": "题干"}, "knowledge_points": []}],
                "answers": []
            })),
            error: None,
        });
        assert!(st.exam.real && st.exam.active);
        assert_eq!(st.exam.session_id, "ps_9");
        // 第一次 exit_exam：只弹确认，不丢会话
        st.exit_exam();
        assert!(st.exam.exit_confirm);
        assert!(st.exam.active);
        assert_eq!(st.page, Page::Exam);
        // 取消：留在做题区
        st.cancel_exit_exam();
        assert!(!st.exam.exit_confirm);
        assert!(st.exam.active);
        // 再次退出并确认：保留 (session_id, title) 供下次恢复
        st.exit_exam();
        st.confirm_exit_exam();
        assert_eq!(st.page, Page::Grading);
        assert!(!st.exam.active);
        assert_eq!(
            st.exam_resume.as_ref().map(|(sid, _)| sid.as_str()),
            Some("ps_9")
        );
        assert!(st.toast.text().contains("已保留"));
        // 再次进入：有保留会话时优先尝试恢复（无后台线程时保留恢复点并回退示例）
        st.goto(Page::Exam);
        assert!(st.exam.active);
        assert!(st.exam_resume.is_some(), "无后台线程时保留恢复点");
        assert_eq!(st.exam_resume.as_ref().unwrap().0, "ps_9");
    }
}
