//! 手机端应用状态：屏幕路由、动画量、演示/真实数据与交互状态（全部可单测）。
//!
//! 真实数据只在「已连接且已拿到首屏数据」（`remote.is_ready()`）时进入页面；离线/未连接
//! 保持自编演示数据或清晰降级。练习（M-08）、批阅（M-05～M-07）与问派蒙（M-04）的运行态
//! 都在本模块，由后台线程事件驱动（`remote.rs`）。

use std::path::PathBuf;

use q1_core::{AiConfig, AiMessage};
use q1_ui::motion::{Animated01, Toast};
use q1_ui::starmap::{StarMap, StarMapView};
use serde_json::{Value, json};

use crate::ai::{AiState, build_ai_messages, clip_chars, scrub_secret};
use crate::demo;
use crate::remote::{
    self, RemoteData, RemoteEvent, RemoteGradingPoint, RemoteGradingSession, RemotePracticeAnswer,
    RemotePracticeQuestion, RemotePracticeSummary, RemoteQuestionType, RemoteState, RemoteStatus,
};
use crate::storage;

/// 真实刷题（热身小练）每次抽取的题数（服务端允许 5..10）。
pub const PRACTICE_WARMUP_COUNT: u32 = 5;

/// 真实批阅（文本录入）使用的自编作答文本；不含真实教辅或个人信息。
pub const GRADING_SAMPLE_ANSWER: &str = "取 A、B 为系统，水平方向合外力为零，规定向右为正。碰后两物共速 v：2×3 + 1×0 = (2+1)v，解得 v = 2 m/s。";

/// 页面历史栈上限（系统返回键；防止长时间使用无限增长）。
const HISTORY_LIMIT: usize = 32;

/// 系统返回键（Android 手势返回 / 返回键）的处理结果。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum BackAction {
    /// 关闭了一个浮层 / 面板 / 页内子视图（不切屏）。
    Overlay,
    /// 已返回上一页。
    Page,
    /// 已在顶层主页面（首页）：界面层应退出应用。
    Exit,
}

/// 手机端屏幕（P0 九页 + P1 四页 + 占位页 + 设置）。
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
    /// M-10 星卡翻卡（P1，专注态；自编演示卡组 8 张，本地进度仅内存）。
    StarCard,
    /// M-11 热身小练（P1；在线走真实 practice 会话，离线 / 不足 5 题回演示题）。
    Warmup,
    /// M-12 万卷库 · 题型卡（P1；在线走 GET /question-types，离线自编演示卡）。
    Library,
    /// M-14 回响 · 四阶链（P1；在线走 GET /echo/items + advance，离线演示条目）。
    Echo,
    /// M-13 卷轴工坊 · 选题单只读（P2；在线走 GET /selection-sheets + /{id}，离线演示 8 题 46 分）。
    Sheet,
    /// M-15 我的行囊（P2；客户端统计：在线按个人数据聚合，离线自编演示）。
    Bag,
    /// M-16 拍试卷 → 新星点候选（P2；演示样例 · 概念扩展，不接真实切题 / 识别）。
    Extract,
    /// M-17 手机拍照录入（P2 弱化；在线只读最近批次，离线演示 3 页；不接真实上传 / 识别）。
    Ingest,
    /// M-18 手机待审精简决定卡（P2 弱化；在线走 GET /reviews/pending + POST decide）。
    Review,
}

impl Screen {
    /// 是否专注态（无 tabbar、无悬浮球、无星点）。
    pub fn is_focus(self) -> bool {
        matches!(
            self,
            Screen::Focus | Screen::Hourglass | Screen::StarCard | Screen::Warmup
        )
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

/// 真实批阅运行态（M-05～M-07）。离线/未创建时保持 `Default`（页面走演示分支）。
#[derive(Clone, Debug, Default)]
pub struct GradingState {
    /// 是否已成功创建真实批阅会话。
    pub real: bool,
    /// 批阅会话 ID。
    pub session_id: Option<String>,
    /// 题目 ID。
    pub question_id: Option<String>,
    /// 题目短标题（服务端题目题干截短或题号）。
    pub question_title: String,
    /// `draft` / `finalized`。
    pub status: String,
    /// 是否有评分细则（无细则降级：不给分）。
    pub has_rubric: bool,
    /// 采分点（服务端返回）。
    pub points: Vec<RemoteGradingPoint>,
    /// 定稿总分。
    pub score: Option<f64>,
    /// 满分。
    pub full_score: Option<f64>,
    /// 识别/录入的作答文本。
    pub recognized_text: String,
    /// 已勾选的错因归类（定稿前 PATCH 进阅笺摘要 `error_categories`）。
    pub summary_tags: Vec<String>,
    /// 服务端已有或本地的「不规范处」。
    pub nonstandard_points: Vec<String>,
    /// 服务端已有或本地的建议写法。
    pub suggested_solution: String,
    /// 服务端已有或本地的短评。
    pub comment: String,
    /// 已写回的回响条目 ID。
    pub echo_item_id: Option<String>,
    /// 正在创建批阅会话。
    pub creating: bool,
    /// 正在定稿。
    pub finalizing: bool,
    /// 摘要已提交、等待响应后继续 finalize。
    pub pending_finalize: bool,
    /// 写回回响在途。
    pub writeback_pending: bool,
    /// 最近一次错误（脱敏）。
    pub error: Option<String>,
    /// 上次创建使用的题目 ID（重试用）。
    pub create_question_id: Option<String>,
}

impl GradingState {
    /// 清回默认（演示）状态。
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    /// 是否真实批阅会话。
    pub fn is_real(&self) -> bool {
        self.real && self.session_id.is_some()
    }

    /// 是否已定稿。
    pub fn is_finalized(&self) -> bool {
        self.status == "finalized"
    }
}

/// 真实练习运行态（M-08 刷题 / M-09 沙漏关联）。离线时保持 `Default`（页面走演示题）。
#[derive(Clone, Debug, Default)]
pub struct PracticeState {
    /// 是否已载入真实练习会话。
    pub real: bool,
    /// 会话 ID（交卷后清空）。
    pub session_id: Option<String>,
    /// 标题（如「热身小练」）。
    pub title: String,
    /// 题目列表。
    pub questions: Vec<RemotePracticeQuestion>,
    /// 已提交的作答（按题目 ID 去重）。
    pub answers: Vec<RemotePracticeAnswer>,
    /// 当前题下标（0 起）。
    pub index: usize,
    /// 正在创建/读取会话。
    pub loading: bool,
    /// 正在交卷。
    pub finishing: bool,
    /// 交卷汇总（Some 时页面显示结果页）。
    pub finished: Option<RemotePracticeSummary>,
    /// 最近一次错误（脱敏）。
    pub error: Option<String>,
}

impl PracticeState {
    /// 清回默认（演示）状态。
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    /// 是否有可作答的真实会话（已载入题目）。
    pub fn is_real(&self) -> bool {
        self.real && self.session_id.is_some() && !self.questions.is_empty()
    }

    /// 题量。
    pub fn total(&self) -> usize {
        self.questions.len()
    }

    /// 当前题。
    pub fn current(&self) -> Option<&RemotePracticeQuestion> {
        self.questions.get(self.index)
    }

    /// 某题的作答记录。
    pub fn answer_of(&self, qid: &str) -> Option<&RemotePracticeAnswer> {
        self.answers.iter().find(|a| a.question_id == qid)
    }
}

/// 星卡标记（M-10 本地进度；只在本机持久化，不上传）。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum StarMark {
    /// 待记（初始 / 先跳过）。
    #[default]
    Pending,
    /// 已记住。
    Remembered,
}

/// M-10 星卡翻卡的本地进度（示例卡组 8 张；写 `starcard_progress.json`，不上传）。
#[derive(Clone, Debug)]
pub struct StarState {
    /// 当前卡下标（0..8）。
    pub index: usize,
    /// 每张的标记。
    pub marks: [StarMark; 8],
    /// 当前是否翻到背面（意图态；绘制按翻面动画量）。
    pub flipped: bool,
    /// 翻面动画 0 正面 → 1 背面。
    pub flip_anim: Animated01,
    /// 本轮已用时（秒）。
    pub elapsed: f32,
    /// 本组 8 张是否已全部处理（完成态）。
    pub done: bool,
}

impl Default for StarState {
    fn default() -> Self {
        Self {
            index: 0,
            marks: [StarMark::Pending; 8],
            flipped: false,
            flip_anim: Animated01::new(0.0).with_speed(6.0),
            elapsed: 0.0,
            done: false,
        }
    }
}

impl StarState {
    /// 序列化为本机进度 JSON（`starcard_progress.json`）。
    pub fn to_json(&self) -> Value {
        let marks: Vec<&str> = self
            .marks
            .iter()
            .map(|m| match m {
                StarMark::Remembered => "remembered",
                StarMark::Pending => "pending",
            })
            .collect();
        json!({
            "version": 1,
            "index": self.index,
            "marks": marks,
            "done": self.done,
            "elapsed": self.elapsed,
        })
    }

    /// 从本机进度 JSON 恢复（字段缺失 / 非法条目不生效）；返回是否恢复成功。
    pub fn restore_json(&mut self, v: &Value) -> bool {
        let Some(arr) = v.get("marks").and_then(Value::as_array) else {
            return false;
        };
        if arr.len() != self.marks.len() {
            return false;
        }
        let mut marks = [StarMark::Pending; 8];
        for (slot, raw) in marks.iter_mut().zip(arr.iter()) {
            if raw.as_str() == Some("remembered") {
                *slot = StarMark::Remembered;
            }
        }
        let done = v.get("done").and_then(Value::as_bool).unwrap_or(false);
        let index = v
            .get("index")
            .and_then(Value::as_u64)
            .map(|n| n as usize)
            .unwrap_or(0)
            .min(self.marks.len() - 1);
        let elapsed = v
            .get("elapsed")
            .and_then(Value::as_f64)
            .filter(|e| e.is_finite() && *e >= 0.0)
            .unwrap_or(0.0) as f32;
        self.index = index;
        self.marks = marks;
        self.done = done;
        self.elapsed = elapsed;
        self.flipped = false;
        self.flip_anim.snap(0.0);
        true
    }

    /// 已记住张数。
    pub fn remembered(&self) -> usize {
        self.marks
            .iter()
            .filter(|m| **m == StarMark::Remembered)
            .count()
    }

    /// 待记张数。
    pub fn pending(&self) -> usize {
        self.marks
            .iter()
            .filter(|m| **m == StarMark::Pending)
            .count()
    }

    /// 重置为新一轮（第 1 张、全部待记、计时归零、正面）。
    pub fn reset_session(&mut self) {
        *self = Self::default();
    }

    /// 效果图中途态：第 3 张正面、已记住 2、待记 6、已用时 02:18（验收辅助）。
    pub fn preset_mid(&mut self) {
        *self = Self::default();
        self.index = 2;
        self.marks[0] = StarMark::Remembered;
        self.marks[1] = StarMark::Remembered;
        self.elapsed = 138.0;
    }

    /// 效果图背面态：第 3 张背面、已记住 2、待记 6、已用时 02:34（验收辅助）。
    pub fn preset_back(&mut self) {
        self.preset_mid();
        self.flipped = true;
        self.flip_anim.snap(1.0);
        self.elapsed = 154.0;
    }
}

/// M-11 热身小练的补充状态（在线真实分支复用 `PracticeState`；这里放演示分支与回响记录）。
#[derive(Clone, Debug)]
pub struct WarmupState {
    /// 演示分支：当前题下标（0..5）。
    pub demo_index: usize,
    /// 演示分支：每题所选项（None = 未答）。
    pub demo_choices: [Option<usize>; 5],
    /// 演示分支：是否已交卷（显示小结）。
    pub demo_finished: bool,
    /// 演示分支：已加入回响的错题（下标）。
    pub demo_echo_added: [bool; 5],
    /// 演示分支：是否展开解析。
    pub show_analysis: bool,
    /// 演示分支：计时（秒）。
    pub demo_elapsed: f32,
    /// 真实分支：已发过「加入回响」的题目 ID。
    pub echo_added: Vec<String>,
    /// 真实分支：最近一次加入回响失败的原因（脱敏）。
    pub echo_error: Option<String>,
}

impl Default for WarmupState {
    fn default() -> Self {
        Self {
            demo_index: 0,
            demo_choices: [None; 5],
            demo_finished: false,
            demo_echo_added: [false; 5],
            show_analysis: false,
            demo_elapsed: 0.0,
            echo_added: Vec::new(),
            echo_error: None,
        }
    }
}

impl WarmupState {
    /// 重置演示分支（第 1 题、未选、未交卷、计时归零）。
    pub fn reset_demo(&mut self) {
        *self = Self::default();
    }

    /// 演示预设：做题中第 2 题（小球撞墙题）已选 A、已用时 01:06（验收辅助）。
    pub fn preset_mid(&mut self) {
        self.reset_demo();
        self.demo_index = 1;
        self.demo_choices[1] = Some(0);
        self.demo_elapsed = 66.0;
    }

    /// 演示预设：小结（第 4 题错选 A，其余答对；4/5 对、用时 03:12）（验收辅助）。
    pub fn preset_summary(&mut self) {
        self.reset_demo();
        self.demo_choices = [Some(2), Some(0), Some(1), Some(0), Some(2)];
        self.demo_finished = true;
        self.demo_elapsed = 192.0;
    }
}

/// M-12 万卷库 · 题型卡页面状态。
#[derive(Clone, Debug, Default)]
pub struct LibraryState {
    /// 索引方式：0 按知识点 / 1 按思考方式。
    pub index_mode: u8,
    /// 搜索栏是否展开。
    pub search_open: bool,
    /// 搜索关键词。
    pub query: String,
    /// 选中的知识点 / 思考方式筛选。
    pub filter: Option<String>,
    /// 已打开的题型卡 ID（None = 列表）。
    pub open_id: Option<String>,
    /// 详情请求在途。
    pub detail_loading: bool,
    /// 详情（解析后）。
    pub detail: Option<RemoteQuestionType>,
    /// 详情加载失败（脱敏）。
    pub detail_error: Option<String>,
    /// 详情滚动偏移（逻辑像素）。
    pub detail_scroll: f32,
    /// 列表请求在途。
    pub list_loading: bool,
    /// 列表加载失败（脱敏）。
    pub list_error: Option<String>,
}

impl LibraryState {
    /// 回到列表并清掉详情（保留索引方式、筛选与搜索词）。
    pub fn close_detail(&mut self) {
        self.open_id = None;
        self.detail = None;
        self.detail_loading = false;
        self.detail_error = None;
        self.detail_scroll = 0.0;
    }
}

/// M-14 回响 · 四阶链页面状态。
#[derive(Clone, Debug)]
pub struct EchoState {
    /// 在线真实分支选中条目下标。
    pub selected: usize,
    /// 候选演示卡（第一张，5/5 通过）是否勾选（概念扩展 · 本地演示）。
    pub candidate_checked: bool,
    /// 离线演示条目当前阶段（1..=4）。
    pub demo_stage: u32,
    /// 离线演示条目是否已全部通过。
    pub demo_mastered: bool,
}

impl Default for EchoState {
    fn default() -> Self {
        Self {
            selected: 0,
            candidate_checked: true,
            demo_stage: 3,
            demo_mastered: false,
        }
    }
}

/// M-13 卷轴工坊 · 选题单页面状态（只读；在线走真实选题单，离线自编演示）。
#[derive(Clone, Debug, Default)]
pub struct SheetState {
    /// 在线多张选题单时选中的下标（§6 多张切换态）。
    pub selected: usize,
    /// 当前打开 / 在途的选题单 ID（在线）。
    pub open_id: Option<String>,
    /// 选题单详情（在线真实；None 且非空列表 → 页面走演示 / 加载中）。
    pub detail: Option<remote::RemoteSheetDetail>,
    /// 详情请求在途。
    pub loading: bool,
    /// 列表请求在途。
    pub list_loading: bool,
    /// 列表加载失败（脱敏）。
    pub list_error: Option<String>,
    /// 详情加载失败（脱敏）。
    pub error: Option<String>,
    /// 离线演示空态（`Q1_SHEET_PRESET=empty` 验收预设）。
    pub demo_empty: bool,
    /// 清单滚动偏移（逻辑像素）。
    pub scroll: f32,
}

/// M-15 我的行囊的本机状态（保留入口面板 / 取出复测 / 滚动）。
#[derive(Clone, Debug, Default)]
pub struct BagState {
    /// 「更多入口」面板是否展开（星卡翻卡、热身小练、刷题模式、P2 各页入口）。
    pub entries_open: bool,
    /// 已取出复测的行下标（本地动作；写 `bag_state.json`，不上传）。
    pub retest: Option<usize>,
    /// 练习 / 批阅会话列表是否已请求过（在线进入行囊时只读拉一次）。
    pub activity_loaded: bool,
    /// 页面滚动偏移（逻辑像素；真实数据较长时）。
    pub scroll: f32,
}

impl BagState {
    /// 序列化为本机状态 JSON（`bag_state.json`）。
    pub fn to_json(&self) -> Value {
        json!({
            "version": 1,
            "retest": self.retest,
            "entries_open": self.entries_open,
        })
    }

    /// 从本机状态 JSON 恢复；返回是否恢复成功。
    pub fn restore_json(&mut self, v: &Value) -> bool {
        if !v.is_object() {
            return false;
        }
        self.retest = v.get("retest").and_then(Value::as_u64).map(|n| n as usize);
        self.entries_open = v
            .get("entries_open")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        true
    }
}

/// M-16 拍试卷 → 切题结果的步骤。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum ExtractStep {
    /// 切题结果 + 勾选留用（第 1 / 2 页）。
    #[default]
    Result,
    /// 新星点候选落图（第 2 / 2 页）。
    Map,
}

/// 新星点候选的本地状态（概念扩展 · 仅本机内存，不写总库）。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum CandidateStatus {
    /// 候选 · 新（尚未处理）。
    #[default]
    New,
    /// 已忽略。
    Ignored,
    /// 先放个人库（未确认加入星图）。
    Staged,
    /// 已确认加入个人星图（本地演示）。
    Confirmed,
}

/// M-16 拍试卷 → 新星点候选页面状态（全部为自编演示 / 本地动作；不接真实识别）。
#[derive(Clone, Debug)]
pub struct ExtractState {
    /// 当前步骤（切题结果 / 新星点候选落图）。
    pub step: ExtractStep,
    /// 三题勾选状态（对应演示切题结果；初始第 1、2 题勾选、第 3 题未勾选）。
    pub checked: [bool; 3],
    /// 两个候选的状态：0 弹簧—滑块模型（来自第 2 题）、1 碰撞中的能量损失（来自第 1 题）。
    pub candidates: [CandidateStatus; 2],
    /// 每题「归属建议」当前选中的选项下标（演示：点击「改归属」循环切换）。
    pub assign_pick: [usize; 3],
    /// 页面滚动偏移（逻辑像素）。
    pub scroll: f32,
}

impl Default for ExtractState {
    fn default() -> Self {
        Self {
            step: ExtractStep::Result,
            checked: [true, true, false],
            candidates: [CandidateStatus::New; 2],
            assign_pick: [0, 0, 0],
            scroll: 0.0,
        }
    }
}

impl ExtractState {
    /// 已勾选题数。
    pub fn checked_count(&self) -> usize {
        self.checked.iter().filter(|c| **c).count()
    }

    /// 将落图的新星点候选数（候选 0 依赖第 2 题、候选 1 依赖第 1 题；未勾选则不落图）。
    pub fn candidates_live(&self) -> usize {
        usize::from(self.checked[0]) + usize::from(self.checked[1])
    }

    /// 某候选是否应显示（来源题被勾选）。
    pub fn candidate_visible(&self, idx: usize) -> bool {
        match idx {
            0 => self.checked[1],
            1 => self.checked[0],
            _ => false,
        }
    }
}

/// M-17 手机拍照录入状态（弱化入口；只读真实批次，或自编演示批次；不接真实上传 / 识别）。
#[derive(Clone, Debug, Default)]
pub struct IngestState {
    /// 在线是否已取过一次真实批次（避免重复请求）。
    pub loaded: bool,
    /// 批次读取在途。
    pub loading: bool,
    /// 批次读取失败（脱敏）。
    pub error: Option<String>,
    /// 真实批次（在线且至少 1 页时）；None → 演示样例。
    pub real: Option<remote::RemoteIngestBatch>,
    /// 演示失败态（预设 `Q1_INGEST_PRESET=fail`）。
    pub preset_fail: bool,
    /// 演示重试后回到正常态（本机内存）。
    pub demo_retried: bool,
    /// 在线真实分支：正在重试识别的页面 ID（`None` = 无在途重试）。
    pub recognizing: Option<String>,
}

impl IngestState {
    /// 是否显示「识别失败」演示态（第 3 页 failed + 单页重试）。
    pub fn shows_fail(&self) -> bool {
        self.real.is_none() && self.preset_fail && !self.demo_retried
    }
}

/// 离线演示待审卡片的视角（`Q1_REVIEW_PRESET`）。
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum ReviewDemo {
    /// admin 阿星（当前账号），提交人小光（非当前账号）→ 通过 / 驳回可点。
    #[default]
    Admin,
    /// 当前账号即提交人小光 → 自审置灰（SELF_REVIEW_FORBIDDEN）。
    SelfReview,
    /// 普通 member → 只有管理员可决定（403 FORBIDDEN）。
    Member,
}

/// M-18 待审精简决定卡状态。
#[derive(Clone, Debug)]
pub struct ReviewState {
    /// 在线真实待审列表（`GET /reviews/pending?include_meta=true`）。
    pub items: Vec<remote::RemotePendingReview>,
    /// 是否已成功加载真实列表。
    pub loaded: bool,
    /// 列表加载在途。
    pub loading: bool,
    /// 列表加载失败（脱敏）。
    pub error: Option<String>,
    /// 当前卡片下标。
    pub selected: usize,
    /// 审核决定请求在途。
    pub deciding: bool,
    /// 服务端返回 SELF_REVIEW_FORBIDDEN（或条目自带提交人 = 当前用户）的目标键 `type:id`。
    pub self_blocked: Vec<String>,
    /// 最近一次决定失败的原因（脱敏；toast 同时提示）。
    pub last_error: Option<String>,
    /// 「看详情」只读浮层是否打开。
    pub detail_open: bool,
    /// 离线演示列表（初始 1 张 admin 视角演示卡；演示决定后从本机列表移除）。
    pub demo: Vec<remote::RemotePendingReview>,
    /// 离线演示视角。
    pub demo_mode: ReviewDemo,
}

impl Default for ReviewState {
    fn default() -> Self {
        Self {
            items: Vec::new(),
            loaded: false,
            loading: false,
            error: None,
            selected: 0,
            deciding: false,
            self_blocked: Vec::new(),
            last_error: None,
            detail_open: false,
            demo: demo::review_pending(),
            demo_mode: ReviewDemo::Admin,
        }
    }
}

impl ReviewState {
    /// 当前列表长度（在线传真实列表，离线传演示列表）。
    pub fn len(&self, online: bool) -> usize {
        if online {
            self.items.len()
        } else {
            self.demo.len()
        }
    }

    /// 当前列表是否为空。
    pub fn is_empty(&self, online: bool) -> bool {
        self.len(online) == 0
    }

    /// 当前卡片（下标越界时回退到最后一条）。
    pub fn current(&self, online: bool) -> Option<&remote::RemotePendingReview> {
        let list: &[remote::RemotePendingReview] = if online { &self.items } else { &self.demo };
        if list.is_empty() {
            return None;
        }
        list.get(self.selected.min(list.len() - 1))
    }
}

/// 应用状态。
pub struct AppState {
    /// 当前屏幕。
    pub screen: Screen,
    /// 页面历史栈（系统返回键用；栈顶 = 上一个访问过的屏幕）。
    history: Vec<Screen>,
    /// 本机持久化目录（`None` = 不落盘：测试 / 未设置 `Q1_DATA_DIR`）。
    data_dir: Option<PathBuf>,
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
    /// 演示开关：未配置真实 AI 时是否展示演示回答（关闭 → 「未连接 AI」降级条）。
    pub ai_connected: bool,
    /// 是否有评分细则（无细则降级：参考解析，不给分）。
    pub has_rubric: bool,
    /// 空档案（M-01 空态）。
    pub empty_archive: bool,
    /// 今日任务浮卡收起（M-01 浮卡收起态）。
    pub task_card_collapsed: bool,
    /// 底部输入条文本（笔记页）。
    pub note_input: String,
    /// 正在编辑的真实笔记 ID（None = 新增）。
    pub note_edit_id: Option<String>,
    /// 等待二次确认删除的真实笔记 ID。
    pub note_delete_confirm: Option<String>,
    /// AI 草稿 diff 状态。
    pub diff_state: DiffState,
    /// 问派蒙输入条文本。
    pub paimon_input: String,
    /// 问派蒙回答逐字显现进度（0→1）。
    pub answer_anim: Animated01,
    /// 问派蒙请求失败态（演示开关 Q1_PAIMON_FAILED 用）。
    pub paimon_failed: bool,
    /// 逐采分点得分：None=存疑待定，Some(n)=已定分（演示数据）。
    pub point_scores: [Option<u8>; 5],
    /// 当前采分点下标。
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
    /// 刷题：题号（1 起，演示数据）。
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
    /// 本次「拍这张」是否走真实批阅（取景开始时锁定）。
    pub(crate) capture_real_next: bool,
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
    /// 后台连接线程（首次连接/AI 配置时启动，进程内复用）。
    pub remote_handle: Option<remote::RemoteHandle>,
    /// 真实知识节点明细（离线为空；索引与 `star_map` / `selected_star` 一致）。
    pub remote_nodes: Vec<remote::RemoteNode>,
    /// 真实批阅运行态（M-05～M-07）。
    pub grading: GradingState,
    /// 真实练习运行态（M-08 / M-09）。
    pub practice: PracticeState,
    /// M-10 星卡翻卡本地进度（仅内存）。
    pub star: StarState,
    /// M-11 热身小练补充状态（演示分支 / 回响记录）。
    pub warmup: WarmupState,
    /// M-12 万卷库 · 题型卡页面状态。
    pub library: LibraryState,
    /// M-14 回响 · 四阶链页面状态。
    pub echo: EchoState,
    /// M-13 卷轴工坊 · 选题单页面状态。
    pub sheet: SheetState,
    /// M-15 我的行囊本机状态（入口面板 / 取出复测 / 滚动）。
    pub bag: BagState,
    /// M-16 拍试卷 → 新星点候选页面状态（演示概念扩展）。
    pub extract: ExtractState,
    /// M-17 手机拍照录入状态。
    pub ingest: IngestState,
    /// M-18 待审精简决定卡状态。
    pub review: ReviewState,
    /// 问派蒙本地 AI 配置与最近一次对话（仅内存）。
    pub ai: AiState,
}

impl Default for AppState {
    fn default() -> Self {
        Self::new()
    }
}

/// 判分路径用的采分点 ID：服务端 `POST /grading/sessions/{id}/points/{point_id}` 按**细则采分点
/// ID**（`GradingPointOut.point_id`）匹配，而不是会话内采分点行 ID（`GradingPointOut.id`）。
/// `point_id` 缺失时兜底用行 ID。
fn grading_judge_id(pt: &RemoteGradingPoint) -> String {
    if pt.point_id.is_empty() {
        pt.id.clone()
    } else {
        pt.point_id.clone()
    }
}

impl AppState {
    /// 初始状态：M-01 星图首页。
    ///
    /// 生产构建从 `Q1_DATA_DIR` / `Q1_HOME` 指定的目录恢复星卡进度与行囊状态；单元测试默认
    /// 不读写磁盘（需要落盘的用例用 [`AppState::new_with_data_dir`] 指定临时目录）。
    pub fn new() -> Self {
        #[cfg(test)]
        let dir = None;
        #[cfg(not(test))]
        let dir = storage::data_dir();
        Self::new_with_data_dir(dir)
    }

    /// 以指定本机数据目录构造（`None` = 不落盘），并尝试恢复星卡进度 / 行囊状态。
    pub fn new_with_data_dir(dir: Option<PathBuf>) -> Self {
        let star_map = demo::star_map();
        let mut map_view = StarMapView::default();
        map_view.select(Some(0));
        let mut st = Self {
            screen: Screen::Home,
            history: Vec::new(),
            data_dir: dir,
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
            note_edit_id: None,
            note_delete_confirm: None,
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
            capture_real_next: false,
            capture_page: 2,
            echo_saved: false,
            capture_fail_next: false,
            no_rubric_next: false,
            freeze: false,
            settings_tab: 0,
            remote: RemoteState::default(),
            remote_handle: None,
            remote_nodes: Vec::new(),
            grading: GradingState::default(),
            practice: PracticeState::default(),
            star: StarState::default(),
            warmup: WarmupState::default(),
            library: LibraryState::default(),
            echo: EchoState::default(),
            sheet: SheetState::default(),
            bag: BagState::default(),
            extract: ExtractState::default(),
            ingest: IngestState::default(),
            review: ReviewState::default(),
            ai: AiState::default(),
        };
        st.restore_persisted();
        st
    }

    /// 从本机数据目录恢复星卡进度与行囊状态（缺失 / 损坏 → 保持默认，不报错）。
    fn restore_persisted(&mut self) {
        let Some(dir) = self.data_dir.clone() else {
            return;
        };
        if let Some(v) = storage::load_json(&dir, storage::STAR_FILE) {
            let _ = self.star.restore_json(&v);
        }
        if let Some(v) = storage::load_json(&dir, storage::BAG_FILE) {
            let _ = self.bag.restore_json(&v);
        }
    }

    /// 保存星卡进度到本机（未配置数据目录 / 写失败时静默，不 panic）。
    fn persist_star(&self) {
        if let Some(dir) = self.data_dir.as_ref() {
            let _ = storage::save_json(dir, storage::STAR_FILE, &self.star.to_json());
        }
    }

    /// 保存行囊本机状态（未配置数据目录 / 写失败时静默，不 panic）。
    fn persist_bag(&self) {
        if let Some(dir) = self.data_dir.as_ref() {
            let _ = storage::save_json(dir, storage::BAG_FILE, &self.bag.to_json());
        }
    }

    /// 切换屏幕并重启进入动画。
    pub fn goto(&mut self, screen: Screen) {
        self.goto_inner(screen, true);
    }

    /// 切换屏幕（`push_history=true` 时记录当前屏到历史栈）。
    fn goto_inner(&mut self, screen: Screen, push_history: bool) {
        if self.screen == screen {
            return;
        }
        if push_history {
            self.push_history(self.screen);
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
                self.capture_real_next = false;
            }
            Screen::Focus => {
                self.quiz_confirm = false;
                self.quiz_exit_confirm = false;
                self.enter_focus();
            }
            Screen::StarCard => {
                // M-10：保留上次进度（本地持久化 / 内存）；重新开始用「再来一组」。
            }
            Screen::Warmup => {
                // M-11：在线走真实 practice 会话（复用 M-08 的 enter_focus）；离线 / 降级用演示题。
                self.quiz_confirm = false;
                self.quiz_exit_confirm = false;
                self.warmup.show_analysis = false;
                self.warmup.echo_error = None;
                let ready = self.remote.is_ready();
                self.enter_focus();
                if !ready {
                    self.warmup.reset_demo();
                }
            }
            Screen::Library => {
                self.library_ensure_loaded();
            }
            Screen::Sheet => self.sheet_enter(),
            Screen::Extract => {
                self.extract.scroll = 0.0;
            }
            Screen::Bag => {
                self.bag.scroll = 0.0;
                self.bag_enter();
            }
            Screen::Ingest => self.ingest_enter(),
            Screen::Review => self.review_enter(),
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

    /// 当前屏的静态上级（顶栏返回按钮与系统返回键的兜底）。
    fn parent_screen(&self) -> Screen {
        match self.screen {
            Screen::Notes
            | Screen::Capture
            | Screen::Focus
            | Screen::Hourglass
            | Screen::Settings => Screen::Home,
            Screen::Paimon => Screen::Notes,
            Screen::PointDetail => Screen::Overview,
            Screen::Overview => Screen::Capture,
            Screen::StarCard | Screen::Warmup | Screen::Library | Screen::Echo | Screen::Bag => {
                Screen::Home
            }
            // P2 四页（M-13 / M-16 / M-17 / M-18）的入口宿主是「我的行囊」的更多入口面板。
            Screen::Sheet | Screen::Extract | Screen::Ingest | Screen::Review => Screen::Bag,
            Screen::Home => Screen::Home,
        }
    }

    /// 记录一次页面切换（栈顶去重，超过上限丢最旧）。
    fn push_history(&mut self, screen: Screen) {
        if self.history.last() == Some(&screen) {
            return;
        }
        if self.history.len() >= HISTORY_LIMIT {
            self.history.remove(0);
        }
        self.history.push(screen);
    }

    /// 返回上一屏（页面顶栏的「‹」按钮）：按静态层级返回，并同步裁剪历史栈。
    pub fn back(&mut self) {
        let target = self.parent_screen();
        if target == self.screen {
            return;
        }
        // 历史栈同步：丢弃末尾直到遇到目标屏（或清空），避免系统返回键退回已离开的页面。
        while let Some(prev) = self.history.pop() {
            if prev == target {
                break;
            }
        }
        self.goto_inner(target, false);
    }

    /// 关闭当前最上层浮层 / 面板 / 页内子视图；返回是否消费了这次返回。
    fn close_overlay(&mut self) -> bool {
        // 1. 确认弹窗（交卷 / 退出刷题 / 退出热身 / 删除笔记确认）。
        if self.quiz_confirm {
            self.quiz_confirm = false;
            return true;
        }
        if self.quiz_exit_confirm {
            self.quiz_exit_confirm = false;
            return true;
        }
        if self.note_delete_confirm.is_some() {
            self.note_delete_confirm = None;
            return true;
        }
        // 2. 首页星点详情抽屉。
        if self.drawer_open {
            self.close_drawer();
            return true;
        }
        // 3. 只读浮层 / 面板。
        if self.review.detail_open {
            self.review_close_detail();
            return true;
        }
        if self.bag.entries_open {
            self.bag.entries_open = false;
            self.persist_bag();
            return true;
        }
        // 4. 页内子视图：题型卡详情 → 列表；切题落图 → 切题结果。
        if self.screen == Screen::Library && self.library.open_id.is_some() {
            self.library_close();
            return true;
        }
        if self.screen == Screen::Extract && self.extract.step == ExtractStep::Map {
            self.extract_back_to_result();
            return true;
        }
        // 5. 题型卡搜索栏。
        if self.screen == Screen::Library && self.library.search_open {
            self.library.search_open = false;
            return true;
        }
        false
    }

    /// 系统返回键（Android 手势返回 / 返回键；egui `Key::BrowserBack`）。
    ///
    /// 优先级：关闭浮层 / 面板 / 页内子视图 → 按页面历史栈返回上一页 → 顶层主页面（首页）时
    /// 返回 [`BackAction::Exit`]（由界面层发 `ViewportCommand::Close` 关闭应用）。
    pub fn system_back(&mut self) -> BackAction {
        if self.close_overlay() {
            return BackAction::Overlay;
        }
        while let Some(prev) = self.history.pop() {
            if prev == self.screen {
                continue;
            }
            self.goto_inner(prev, false);
            return BackAction::Page;
        }
        if self.screen == Screen::Home {
            return BackAction::Exit;
        }
        let target = self.parent_screen();
        if target == self.screen {
            return BackAction::Exit;
        }
        self.goto_inner(target, false);
        BackAction::Page
    }

    /// 历史栈深度（测试 / 诊断用）。
    pub fn history_len(&self) -> usize {
        self.history.len()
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

    /// 已得分数（全部已定分项之和，演示数据）。
    pub fn earned_score(&self) -> u32 {
        self.point_scores.iter().flatten().map(|v| *v as u32).sum()
    }

    /// 存疑待定分数（None 项的满分之和，演示数据）。
    pub fn pending_score(&self) -> u32 {
        self.point_scores
            .iter()
            .enumerate()
            .filter(|(_, s)| s.is_none())
            .map(|(i, _)| demo::GRADING_POINTS[i].max as u32)
            .sum()
    }

    /// 满分（演示数据）。
    pub fn full_score(&self) -> u32 {
        demo::GRADING_POINTS.iter().map(|p| p.max as u32).sum()
    }

    /// 当前采分点数（真实批阅用服务端采分点；否则演示 5 个）。
    pub fn point_count(&self) -> usize {
        if self.grading.is_real() && !self.grading.points.is_empty() {
            self.grading.points.len()
        } else {
            demo::GRADING_POINTS.len()
        }
    }

    /// 是否全部采分点已定夺（真实批阅看服务端采分点状态；演示看本地数组）。
    pub fn all_resolved(&self) -> bool {
        if self.grading.is_real() {
            return !self.grading.points.is_empty()
                && self
                    .grading
                    .points
                    .iter()
                    .all(|p| p.status == "hit" || p.status == "miss");
        }
        self.point_scores.iter().all(|s| s.is_some())
    }

    /// 命中数（演示数据）。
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

    /// 漏点数（已定 0 分，演示数据）。
    pub fn miss_count(&self) -> u32 {
        self.point_scores
            .iter()
            .filter(|s| matches!(s, Some(0)))
            .count() as u32
    }

    /// 存疑数（演示数据）。
    pub fn pending_count(&self) -> u32 {
        self.point_scores.iter().filter(|s| s.is_none()).count() as u32
    }

    /// 真实批阅：已得总分（`hit` 采分点的已给分之和）。
    pub fn real_earned(&self) -> f64 {
        self.grading
            .points
            .iter()
            .filter(|p| p.status == "hit")
            .filter_map(|p| p.awarded_score)
            .sum()
    }

    /// 真实批阅：存疑待定分（`pending` 采分点的满分之和）。
    pub fn real_pending(&self) -> f64 {
        self.grading
            .points
            .iter()
            .filter(|p| p.status == "pending")
            .map(|p| p.max_score)
            .sum()
    }

    /// 真实批阅：满分（服务端 `full_score`，缺省时取各采分点满分之和）。
    pub fn real_full(&self) -> f64 {
        self.grading
            .full_score
            .unwrap_or_else(|| self.grading.points.iter().map(|p| p.max_score).sum())
    }

    /// 真实批阅：命中（`hit`）采分点数。
    pub fn real_hit_count(&self) -> u32 {
        self.grading
            .points
            .iter()
            .filter(|p| p.status == "hit")
            .count() as u32
    }

    /// 真实批阅：漏点（`miss`，0 分）采分点数。
    pub fn real_miss_count(&self) -> u32 {
        self.grading
            .points
            .iter()
            .filter(|p| p.status == "miss")
            .count() as u32
    }

    /// 真实批阅：存疑待定采分点数。
    pub fn real_pending_count(&self) -> u32 {
        self.grading
            .points
            .iter()
            .filter(|p| p.status == "pending")
            .count() as u32
    }

    /// 给某采分点定分（人工定夺，演示数据）。
    pub fn award_point(&mut self, score: u8) {
        let max = demo::GRADING_POINTS[self.point_index].max;
        self.point_scores[self.point_index] = Some(score.min(max));
    }

    /// 跳到上一个/下一个采分点（带切换动画）。
    pub fn step_point(&mut self, delta: i32) {
        let n = self.point_count() as i32;
        if n <= 0 {
            return;
        }
        let next = (self.point_index as i32 + delta).rem_euclid(n) as usize;
        self.point_index = next;
        self.point_anim.snap(0.0);
        self.point_anim.set_target(1.0);
        self.point_note.clear();
        self.point_error_tag = None;
    }

    /// 开始拍照上传（M-05）。已连接且已拿到数据时锁定为「真实批阅」流程。
    pub fn start_capture(&mut self) {
        self.capture_phase = CapturePhase::Uploading;
        self.capture_progress.snap(0.0);
        self.capture_elapsed = 0.0;
        self.capture_real_next = self.remote.is_ready();
        self.grading.error = None;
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
        self.star.flip_anim.update_or_snap(dt, reduce);
        self.map_view.update(dt, reduce);
        self.toast.update(dt);

        match self.screen {
            Screen::Focus => {
                self.quiz_elapsed += dt;
            }
            Screen::StarCard => {
                if !self.star.done {
                    self.star.elapsed += dt;
                }
            }
            Screen::Warmup => {
                // 真实练习计时复用 `quiz_elapsed`；演示分支独立计时（真实小结态不再累加）。
                if self.practice.is_real() {
                    self.quiz_elapsed += dt;
                } else if self.practice.finished.is_none() && !self.warmup.demo_finished {
                    self.warmup.demo_elapsed += dt;
                }
            }
            Screen::Hourglass => {
                if self.hg_running && !self.hg_finished {
                    self.hg_left = (self.hg_left - dt).max(0.0);
                    if self.hg_left <= 0.0 {
                        self.finish_hourglass();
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
                        } else if self.capture_real_next {
                            // 真实批阅：以文本录入的自编答卷创建 grading 会话（M-06 显示加载态）。
                            self.capture_real_next = false;
                            self.capture_phase = CapturePhase::Framing;
                            self.goto(Screen::Overview);
                            self.start_real_grading();
                        } else {
                            // 演示：有细则给分 / 无细则降级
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

    /// 是否应当持续重绘（动画中 / 计时中 / Toast / 后台请求中）。
    pub fn wants_repaint(&self) -> bool {
        if self.freeze {
            return false;
        }
        if self.remote.is_connecting()
            || self.ai.busy
            || self.grading.creating
            || self.grading.finalizing
            || self.practice.loading
            || self.practice.finishing
            || self.sheet.loading
            || self.sheet.list_loading
            || self.ingest.loading
            || self.ingest.recognizing.is_some()
            || self.review.loading
            || self.review.deciding
        {
            return true;
        }
        if self.toast.is_active() {
            return true;
        }
        if matches!(
            self.screen,
            Screen::Focus | Screen::StarCard | Screen::Warmup
        ) || (self.screen == Screen::Hourglass && self.hg_running)
        {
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
            || self.star.flip_anim.is_animating()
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
        self.grading.reset();
        self.practice.reset();
        self.warmup.reset_demo();
        self.library = LibraryState::default();
        self.echo = EchoState::default();
        self.sheet = SheetState::default();
        self.ingest = IngestState::default();
        self.review = ReviewState::default();
        // M-15 我的行囊 / M-16 拍试卷候选是本地演示与本地动作，不随连接状态清空；
        // 只重置会话活动统计的加载标记与滚动位置（重新连接后再只读拉取）。
        self.bag.activity_loaded = false;
        self.bag.scroll = 0.0;
        self.capture_real_next = false;
        self.note_edit_id = None;
        self.note_delete_confirm = None;
        self.has_rubric = true;
        self.echo_saved = false;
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
    /// 练习/批阅事件同样只在已连接时接受；AI 事件（`AiReply`/`AiError`）与连接无关，离线也接受。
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
                self.remote.user_id = user.id.clone();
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
                    let n = d.echo_items.len();
                    if self.echo.selected >= n {
                        self.echo.selected = n.saturating_sub(1);
                    }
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
                self.toast.show("已断开 · 回到示例数据");
            }
            RemoteEvent::PracticeSession { detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                match remote::parse_practice_session(&detail) {
                    Some(sess) => {
                        let is_new_session =
                            self.practice.session_id.as_deref() != Some(sess.id.as_str());
                        self.practice.real = true;
                        self.practice.loading = false;
                        self.practice.error = None;
                        self.practice.session_id = Some(sess.id.clone());
                        self.practice.title = sess.title.clone();
                        self.practice.questions = sess.questions;
                        self.practice.answers = sess.answers;
                        if self.practice.index >= self.practice.questions.len() {
                            self.practice.index = 0;
                        }
                        self.restore_practice_input();
                        if is_new_session {
                            self.toast
                                .show(format!("已载入练习 · {} 题", self.practice.questions.len()));
                        }
                    }
                    None => {
                        self.practice.loading = false;
                        self.practice.real = false;
                        self.practice.error = Some("练习会话响应解析失败".to_owned());
                        self.toast.show("练习：响应解析失败 · 已用示例题");
                    }
                }
            }
            RemoteEvent::PracticeAnswer { result } => {
                if !self.remote.is_connected() {
                    return;
                }
                if let Some(ans) = remote::parse_practice_answer(&result) {
                    self.practice_upsert_answer(ans);
                }
            }
            RemoteEvent::PracticeFinished { summary, session } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.practice.finishing = false;
                match remote::parse_practice_summary(&summary) {
                    Some(s) => {
                        self.practice.error = None;
                        self.practice.finished = Some(s.clone());
                        self.practice.session_id = None;
                        self.toast
                            .show(format!("已交卷 · 正确 {}/{}", s.correct, s.total));
                    }
                    None => {
                        self.practice.error = Some("交卷响应解析失败".to_owned());
                        self.toast.show("练习：交卷响应解析失败");
                    }
                }
                if let Some(sess) = remote::parse_practice_session(&session) {
                    if !sess.questions.is_empty() {
                        self.practice.questions = sess.questions;
                    }
                    if !sess.answers.is_empty() {
                        self.practice.answers = sess.answers;
                    }
                }
            }
            RemoteEvent::PracticeError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                let was_loading = self.practice.loading;
                self.practice.loading = false;
                self.practice.finishing = false;
                if was_loading || !self.practice.is_real() {
                    // 创建/恢复失败：降级演示题（页面显示演示题 + 顶部原因）。
                    self.practice.real = false;
                    self.practice.session_id = None;
                    self.practice.questions.clear();
                    self.practice.error = Some(msg.clone());
                    // M-11 降级演示分支从第 1 题重新开始（避免残留上一轮演示进度）。
                    self.warmup.reset_demo();
                    self.toast.show(format!("练习：{msg} · 已用示例题"));
                } else {
                    self.practice.error = Some(msg.clone());
                    self.toast.show(format!("练习：{msg}"));
                }
            }
            RemoteEvent::QuestionTypes { items } => {
                if !self.remote.is_connected() {
                    return;
                }
                if let Some(d) = self.remote.data.as_mut() {
                    d.question_types = items;
                    d.question_types_loaded = true;
                }
                self.library.list_loading = false;
                self.library.list_error = None;
            }
            RemoteEvent::QuestionTypesError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.library.list_loading = false;
                self.library.list_error = Some(msg);
            }
            RemoteEvent::QuestionType { detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                let Some(open) = self.library.open_id.clone() else {
                    return; // 已返回列表：过期响应丢弃。
                };
                let id = detail.get("id").and_then(Value::as_str).unwrap_or("");
                if !id.is_empty() && id != open {
                    return; // 已打开别的卡：旧卡的响应丢弃。
                }
                self.library.detail_loading = false;
                match remote::parse_question_type(&detail) {
                    Some(qt) => {
                        self.library.detail = Some(qt);
                        self.library.detail_error = None;
                        self.library.detail_scroll = 0.0;
                    }
                    None => {
                        self.library.detail = None;
                        self.library.detail_error = Some("题型卡详情响应解析失败".to_owned());
                    }
                }
            }
            RemoteEvent::QuestionTypeError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.library.detail_loading = false;
                self.library.detail_error = Some(msg);
            }
            RemoteEvent::GradingSession { detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                match remote::parse_grading_session(&detail) {
                    Some(gs) => {
                        let was_creating = self.grading.creating;
                        let had_session = self.grading.session_id.is_some();
                        self.apply_grading_session(gs);
                        if was_creating && !had_session {
                            if self.grading.has_rubric {
                                self.toast.show(format!(
                                    "已创建批阅会话 · {} 个采分点",
                                    self.grading.points.len()
                                ));
                            } else {
                                self.toast.show("服务端暂无评分细则 · 按无细则降级");
                            }
                        }
                        // 摘要已更新：继续定稿。
                        if self.grading.pending_finalize && !self.grading.is_finalized() {
                            self.send_grading_finalize();
                        }
                    }
                    None => {
                        self.grading.creating = false;
                        self.grading.finalizing = false;
                        self.grading.pending_finalize = false;
                        self.grading.error = Some("批阅会话响应解析失败".to_owned());
                        self.toast.show("批阅：响应解析失败");
                    }
                }
            }
            RemoteEvent::GradingPointUpdated { point } => {
                if !self.remote.is_connected() {
                    return;
                }
                if let Some(updated) = remote::parse_grading_point(&point)
                    && let Some(slot) = self.grading.points.iter_mut().find(|p| p.id == updated.id)
                {
                    *slot = updated;
                    self.grading.error = None;
                }
            }
            RemoteEvent::GradingFinalized { detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.grading.finalizing = false;
                self.grading.pending_finalize = false;
                match remote::parse_grading_session(&detail) {
                    Some(gs) => {
                        self.apply_grading_session(gs);
                        self.grading.finalizing = false;
                        self.grading.pending_finalize = false;
                        if self.grading.has_rubric {
                            self.toast.show(format!(
                                "阅笺已定稿 · 得分 {}/{}",
                                remote::fmt_score(self.grading.score.unwrap_or(0.0)),
                                remote::fmt_score(self.grading.full_score.unwrap_or(0.0))
                            ));
                        } else {
                            self.toast.show("阅笺已定稿 · 无细则不给分");
                        }
                        if self.screen == Screen::PointDetail {
                            self.goto(Screen::Overview);
                        }
                    }
                    None => {
                        self.grading.error = Some("定稿响应解析失败".to_owned());
                        self.toast.show("批阅：定稿响应解析失败");
                    }
                }
            }
            RemoteEvent::GradingWriteback { result } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.grading.writeback_pending = false;
                if let Some(id) = result
                    .get("echo_item_id")
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                {
                    self.grading.echo_item_id = Some(id.to_owned());
                }
                self.echo_saved = true;
                let already = result
                    .get("already_written")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let created = result
                    .get("created")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                if already && !created {
                    self.toast.show("已在回响 · 四阶重做");
                } else {
                    self.toast.show("已写回回响 · 四阶重做");
                }
            }
            RemoteEvent::GradingError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.grading.creating = false;
                self.grading.finalizing = false;
                self.grading.pending_finalize = false;
                self.grading.writeback_pending = false;
                self.grading.error = Some(msg.clone());
                self.toast.show(format!("批阅：{msg}"));
            }
            RemoteEvent::AiReply { text, model } => {
                // AI 与服务端连接无关：离线也接受。
                self.ai.busy = false;
                self.ai.last_error = None;
                self.ai.demo_fallback = false;
                self.ai.last_reply = text;
                self.ai.reply_model = model;
                self.answer_anim.snap(0.0);
                self.answer_anim.set_target(1.0);
            }
            RemoteEvent::AiError(msg) => {
                // 脱敏：任何可能回显的密钥原文都替换为 <redacted>，再截断。
                let clean = scrub_secret(&msg, &self.ai.api_key);
                self.ai.busy = false;
                self.ai.last_error = Some(clean.clone());
                self.ai.demo_fallback = false;
                self.toast.show(format!("问派蒙：{clean}"));
            }
            // ---- P2：M-13 选题单只读（列表 / 详情；过期响应丢弃，失败只提示不改连接态）----
            RemoteEvent::SelectionSheets { items } => {
                if !self.remote.is_connected() {
                    return;
                }
                if let Some(d) = self.remote.data.as_mut() {
                    d.sheets = items;
                    d.sheets_loaded = true;
                }
                self.sheet.list_loading = false;
                self.sheet.list_error = None;
                if self.screen == Screen::Sheet {
                    let ids = self.sheet_list_ids();
                    if ids.is_empty() {
                        self.sheet.open_id = None;
                        self.sheet.detail = None;
                        self.sheet.loading = false;
                    } else if let Some(cur) =
                        self.sheet.open_id.clone().filter(|id| ids.contains(id))
                    {
                        // 列表刷新后保留同一张：重新拉详情，拿到最新条目。
                        self.sheet_open(&cur);
                    } else {
                        self.sheet.selected = self.sheet.selected.min(ids.len() - 1);
                        self.sheet_open_selected();
                    }
                }
            }
            RemoteEvent::SelectionSheetsError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.sheet.list_loading = false;
                self.sheet.list_error = Some(msg.clone());
                self.toast.show(format!("选题单列表：{msg}"));
            }
            RemoteEvent::SelectionSheet { detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                // 已切到别的选题单 / 已离开：旧详情响应丢弃。
                let id = detail.get("id").and_then(Value::as_str).unwrap_or("");
                if self.sheet.open_id.as_deref() != Some(id) {
                    return;
                }
                self.sheet.loading = false;
                match remote::parse_sheet_detail(&detail) {
                    Some(d) => {
                        self.sheet.detail = Some(d);
                        self.sheet.error = None;
                    }
                    None => {
                        self.sheet.detail = None;
                        self.sheet.error = Some("选题单详情响应解析失败".to_owned());
                    }
                }
            }
            RemoteEvent::SelectionSheetError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.sheet.loading = false;
                self.sheet.error = Some(msg.clone());
                self.toast.show(format!("选题单：{msg}"));
            }
            // ---- P2：M-17 拍照录入（只读最近批次；无批次时回退演示样例）----
            RemoteEvent::IngestBatch { detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.ingest.loading = false;
                self.ingest.loaded = true;
                self.ingest.error = None;
                self.ingest.recognizing = None;
                // 没有批次 / 解析失败 / 批次暂无页面 → 回退演示样例（不混入真实批次）。
                self.ingest.real = detail
                    .as_ref()
                    .and_then(remote::parse_ingest_batch)
                    .filter(|b| !b.pages.is_empty());
            }
            RemoteEvent::IngestError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.ingest.loading = false;
                self.ingest.loaded = true;
                self.ingest.real = None;
                self.ingest.recognizing = None;
                self.ingest.error = Some(msg.clone());
                self.toast.show(format!("录入批次：{msg}"));
            }
            // ---- M-17：单页重新识别（真实写入；成功后随 `IngestBatch` 刷新页面状态）----
            RemoteEvent::PageRecognized { page_id } => {
                if !self.remote.is_connected() {
                    return;
                }
                if self.ingest.recognizing.as_deref() == Some(page_id.as_str()) {
                    self.toast.show("已重新识别该页 · 正在刷新批次…");
                }
            }
            RemoteEvent::PageRecognizeError { page_id, message } => {
                if !self.remote.is_connected() {
                    return;
                }
                if self.ingest.recognizing.as_deref() == Some(page_id.as_str()) {
                    self.ingest.recognizing = None;
                }
                self.toast.show(format!("重试识别失败：{message}"));
            }
            // ---- M-12：题型卡加入选题单（真实写入；服务端返回最新详情）----
            RemoteEvent::SheetItemAdded { sheet_id, detail } => {
                if !self.remote.is_connected() {
                    return;
                }
                let parsed = remote::parse_sheet_detail(&detail);
                let item_count = detail.get("item_count").and_then(Value::as_u64);
                if let Some(d) = self.remote.data.as_mut()
                    && let Some(item) = d
                        .sheets
                        .iter_mut()
                        .find(|s| s.get("id").and_then(Value::as_str) == Some(sheet_id.as_str()))
                    && let Some(n) = item_count
                {
                    item["item_count"] = json!(n);
                }
                let title = parsed
                    .as_ref()
                    .map(|d| d.title.clone())
                    .filter(|t| !t.is_empty())
                    .unwrap_or_else(|| "选题单".to_owned());
                if self.sheet.open_id.as_deref() == Some(sheet_id.as_str()) {
                    if parsed.is_some() {
                        self.sheet.detail = parsed;
                    }
                    self.sheet.loading = false;
                    self.sheet.error = None;
                }
                self.toast.show(format!("已加入选题单「{title}」"));
            }
            RemoteEvent::SheetItemError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.toast.show(format!("加入选题单失败：{msg}"));
            }
            // ---- P2：M-15 我的行囊的练习 / 批阅会话列表（只读统计）----
            RemoteEvent::BagActivity { practice, grading } => {
                if !self.remote.is_connected() {
                    return;
                }
                if let Some(d) = self.remote.data.as_mut() {
                    d.practice_sessions = practice;
                    d.grading_sessions = grading;
                }
            }
            // ---- P2：M-18 待审精简决定卡 ----
            RemoteEvent::PendingReviews { items } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.review.loading = false;
                self.review.loaded = true;
                self.review.error = None;
                self.review.items = remote::parse_pending_reviews(&items);
                let n = self.review.items.len();
                if n == 0 {
                    self.review.selected = 0;
                    self.review.detail_open = false;
                } else if self.review.selected >= n {
                    self.review.selected = n - 1;
                }
            }
            RemoteEvent::PendingReviewsError(msg) => {
                if !self.remote.is_connected() {
                    return;
                }
                self.review.loading = false;
                self.review.error = Some(msg.clone());
                self.toast.show(format!("待审列表：{msg}"));
            }
            RemoteEvent::ReviewDecided {
                result,
                target_type,
                target_id,
                decision,
            } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.review.deciding = false;
                self.review.last_error = None;
                self.review
                    .items
                    .retain(|it| !(it.target_type == target_type && it.target_id == target_id));
                let n = self.review.items.len();
                if n == 0 {
                    self.review.selected = 0;
                    self.review.detail_open = false;
                } else if self.review.selected >= n {
                    self.review.selected = n - 1;
                }
                let label = if decision == "approved" {
                    "通过"
                } else {
                    "驳回"
                };
                let status = result.get("status").and_then(Value::as_str).unwrap_or("");
                let extra = if status.is_empty() || status == decision {
                    String::new()
                } else {
                    format!("（{status}）")
                };
                self.toast.show(format!("已{label}{extra} · 已写审计"));
                // 成功决定后刷新待审列表（重新发 LoadPendingReviews）。
                if self.screen == Screen::Review {
                    self.review_reload();
                }
            }
            RemoteEvent::ReviewDecideError {
                message,
                code,
                status: _,
                target_type,
                target_id,
            } => {
                if !self.remote.is_connected() {
                    return;
                }
                self.review.deciding = false;
                let code_s = code.unwrap_or_default();
                let text = match code_s.as_str() {
                    "SELF_REVIEW_FORBIDDEN" => {
                        // 自审被拒：把该目标记入本机置灰名单（通过 / 驳回置灰，看详情保持可点）。
                        let key = format!("{target_type}:{target_id}");
                        if !self.review.self_blocked.contains(&key) {
                            self.review.self_blocked.push(key);
                        }
                        "SELF_REVIEW_FORBIDDEN · 不能审核自己提交的内容，请由另一位管理员审核"
                            .to_owned()
                    }
                    "FORBIDDEN" => "FORBIDDEN · 只有管理员可以审核（403）".to_owned(),
                    "INVALID_STATUS_TRANSITION" => {
                        "INVALID_STATUS_TRANSITION · 条目状态已变化，已刷新待审列表（409）"
                            .to_owned()
                    }
                    "REVIEW_TARGET_NOT_FOUND" => {
                        "REVIEW_TARGET_NOT_FOUND · 条目已不存在，已刷新待审列表（404）".to_owned()
                    }
                    "UNAUTHENTICATED" => {
                        "UNAUTHENTICATED · 会话已失效，请重新连接（401）".to_owned()
                    }
                    _ => remote::short_error(&message),
                };
                self.review.last_error = Some(text.clone());
                self.toast.show(format!("审核：{text}"));
                // 失败后刷新待审列表（重新发 LoadPendingReviews）。
                if self.screen == Screen::Review {
                    self.review_reload();
                }
            }
        }
    }

    /// 用最新数据替换星图与节点明细（最新为准：空节点时清掉旧真实节点，星图回演示布局）。
    fn apply_remote_data(&mut self, data: RemoteData) {
        let (map, nodes) = remote::build_star_map(&data.nodes, &data.edges);
        if nodes.is_empty() {
            // 与桌面端一致：服务端这次没有节点 → 不再保留过期真实节点。
            self.remote_nodes.clear();
            self.star_map = demo::star_map();
            self.selected_star = 0;
            self.map_view.select(Some(0));
            self.map_view.reset();
        } else {
            self.star_map = map;
            self.remote_nodes = nodes;
            self.selected_star = self.selected_star.min(self.remote_nodes.len() - 1);
            self.map_view.select(Some(self.selected_star));
            self.map_view.reset();
        }
        let n = self.remote_nodes.len();
        self.remote.data = Some(data);
        if self
            .remote
            .data
            .as_ref()
            .is_some_and(|d| d.question_types_loaded)
        {
            // 首屏 / 刷新已带回题型卡列表：清掉列表失败态（M-12）。
            self.library.list_loading = false;
            self.library.list_error = None;
        }
        self.toast
            .show(format!("已加载服务端数据 · {n} 个知识节点"));
        // P2：首屏 / 刷新数据到达时，若当前正停在 P2 页面则同步（在线取真实数据）。
        match self.screen {
            Screen::Sheet => self.sheet_sync_list(),
            Screen::Ingest
                if self.remote.is_ready() && !self.ingest.loaded && !self.ingest.loading =>
            {
                self.ingest_reload();
            }
            Screen::Review
                if self.remote.is_ready() && !self.review.loaded && !self.review.loading =>
            {
                self.review_reload();
            }
            _ => {}
        }
    }

    /// 启动新 worker（服务端连接线程 + 独立 AI 线程），并把内存里的 AI 配置重放给 AI 线程。
    fn spawn_worker(&mut self) -> bool {
        let Some(handle) = remote::RemoteHandle::spawn() else {
            return false;
        };
        if self.ai.configured {
            match AiConfig::new(&self.ai.base_url, &self.ai.model, &self.ai.api_key) {
                Ok(cfg) => {
                    if !handle.send(remote::RemoteCommand::ConfigureAi { config: Some(cfg) }) {
                        return false;
                    }
                }
                Err(_) => {
                    // 保存后输入框又被改成非法值：新 AI 线程不重放配置，界面回到未配置并提示。
                    self.ai.configured = false;
                    self.ai.last_error = Some("AI 配置无效，请重新填写并保存".to_owned());
                }
            }
        }
        self.remote_handle = Some(handle);
        true
    }

    /// 确保后台线程存在（问派蒙本地 AI 在未连接服务端时也能独立使用）。
    fn ensure_worker(&mut self) -> bool {
        if self.remote_handle.is_some() {
            return true;
        }
        self.spawn_worker()
    }

    /// 换 worker 时中断在途 AI 请求（配置会在新 worker 上重放）。
    fn mark_ai_interrupted(&mut self) {
        if self.ai.busy {
            self.ai.busy = false;
            self.ai.last_reply.clear();
            self.ai.last_error = Some("AI 请求已中断，请重试".to_owned());
        }
    }

    /// 以当前表单值发起连接（后台线程执行）。
    pub fn connect_remote(&mut self) {
        // 丢弃旧连接：先尽力让旧 worker 退出登录，再换新通道（旧通道的在途事件随之丢弃）。
        if let Some(old) = self.remote_handle.take() {
            let _ = old.send(remote::RemoteCommand::Disconnect);
        }
        self.mark_ai_interrupted();
        // 连接期间显示演示数据，直到 Connected + Data 都到达（is_ready）。
        self.clear_remote_data();
        if !self.spawn_worker() {
            self.remote.status = RemoteStatus::Error("无法启动后台连接线程".to_owned());
            self.toast.show("服务端：无法启动后台连接线程");
            return;
        }
        let cmd = remote::RemoteCommand::Connect {
            base_url: self.remote.base_url.trim().to_owned(),
            username: self.remote.username.trim().to_owned(),
            password: self.remote.password.clone(),
            register: self.remote.register,
        };
        let sent = self.remote_handle.as_ref().is_some_and(|h| h.send(cmd));
        if sent {
            self.remote.status = RemoteStatus::Connecting;
        } else {
            self.remote_handle = None;
            self.remote.status = RemoteStatus::Error("后台连接线程不可用".to_owned());
            self.toast.show("服务端：后台连接线程不可用");
        }
    }

    /// 断开连接并立即回到演示数据（不等后台线程回 `Disconnected`）。
    ///
    /// 问派蒙的本地 AI 配置只存在内存：断开服务端后为它重建独立 AI 线程（不丢配置）。
    pub fn disconnect_remote(&mut self) {
        if let Some(handle) = self.remote_handle.take() {
            let _ = handle.send(remote::RemoteCommand::Disconnect);
        }
        self.mark_ai_interrupted();
        self.reset_remote_to_demo();
        self.remote.password.clear();
        if self.ai.configured && !self.spawn_worker() {
            self.ai.configured = false;
            self.ai.last_error = Some("AI 后台线程不可用".to_owned());
        }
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

    /// 更新一条个人笔记正文（真实模式）。返回是否已投递（成功后由调用方清编辑态）。
    pub fn update_remote_note(&mut self, note_id: String, content: String) -> bool {
        let content = content.trim().to_owned();
        if content.is_empty() {
            self.toast.show("先写点内容再保存笔记");
            return false;
        }
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端");
            return false;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::UpdateNote { note_id, content }));
        if sent {
            self.toast.show("正在保存个人笔记…");
            true
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
            false
        }
    }

    /// 删除一条个人笔记（真实模式）。
    pub fn delete_remote_note(&mut self, note_id: String) {
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端");
            return;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::DeleteNote {
                note_id: note_id.clone(),
            })
        });
        if sent {
            if self.note_edit_id.as_deref() == Some(note_id.as_str()) {
                self.note_edit_id = None;
            }
            self.note_delete_confirm = None;
            self.toast.show("正在删除个人笔记…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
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
            self.echo_saved = true;
            self.toast.show("正在存入回响…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    /// 回响条目推进一阶（`passed=true`）并刷新列表/汇总（后台线程）。
    pub fn advance_echo_item(&mut self, item_id: String) {
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::EchoAdvance {
                item_id,
                passed: true,
            })
        });
        if sent {
            self.toast.show("正在推进回响…");
        } else {
            self.remote_handle = None;
            self.toast.show("未连接服务端");
        }
    }

    // ------------------------------------------------------------------
    // M-10 星卡翻卡（演示卡组 · 本地进度仅内存；不写盘、不上传）
    // ------------------------------------------------------------------

    /// 翻到背面（看答案）。减少动效时直接到位。
    pub fn star_flip(&mut self) {
        if self.star.done || self.star.flipped {
            return;
        }
        self.star.flipped = true;
        self.star.flip_anim.set_target(1.0);
        if self.reduce_motion {
            self.star.flip_anim.snap(1.0);
        }
    }

    /// 再翻一次（翻回正面）。
    pub fn star_flip_back(&mut self) {
        if !self.star.flipped {
            return;
        }
        self.star.flipped = false;
        self.star.flip_anim.set_target(0.0);
        if self.reduce_motion {
            self.star.flip_anim.snap(0.0);
        }
    }

    /// 记住了（true）/ 先跳过 · 记为待记（false），并进入下一张；最后一张后进入完成态。
    pub fn star_mark(&mut self, remembered: bool) {
        if self.star.done {
            return;
        }
        let idx = self.star.index.min(self.star.marks.len() - 1);
        self.star.marks[idx] = if remembered {
            StarMark::Remembered
        } else {
            StarMark::Pending
        };
        self.star.flipped = false;
        self.star.flip_anim.snap(0.0);
        if idx + 1 >= self.star.marks.len() {
            self.star.done = true;
        } else {
            self.star.index = idx + 1;
        }
        // 本地持久化（记住 / 待记 / 当前位置）；失败静默降级为内存态。
        self.persist_star();
    }

    /// 再来一组：重置本轮进度与计时。
    pub fn star_restart(&mut self) {
        self.star.reset_session();
        self.persist_star();
    }

    // ------------------------------------------------------------------
    // M-11 热身小练（演示分支本地状态机；在线真实分支复用 practice 方法）
    // ------------------------------------------------------------------

    /// 演示分支：选择当前题的一个选项。
    pub fn warmup_demo_select(&mut self, choice: usize) {
        if self.warmup.demo_finished {
            return;
        }
        let idx = self.warmup.demo_index.min(demo::WARMUP_QUESTIONS.len() - 1);
        if choice < demo::WARMUP_QUESTIONS[idx].options.len() {
            self.warmup.demo_choices[idx] = Some(choice);
        }
    }

    /// 演示分支：上一题。
    pub fn warmup_demo_prev(&mut self) {
        if self.warmup.demo_index > 0 {
            self.warmup.demo_index -= 1;
            self.quiz_marked = false;
            self.quiz_confirm = false;
        }
    }

    /// 演示分支：下一题；最后一题时弹交卷确认。
    pub fn warmup_demo_next(&mut self) {
        if self.warmup.demo_finished {
            return;
        }
        if self.warmup.demo_index + 1 < demo::WARMUP_QUESTIONS.len() {
            self.warmup.demo_index += 1;
            self.quiz_marked = false;
        } else {
            self.quiz_confirm = true;
        }
    }

    /// 演示分支：交卷（本地判分，进入小结）。
    pub fn warmup_demo_finish(&mut self) {
        self.quiz_confirm = false;
        self.warmup.demo_finished = true;
        self.warmup.show_analysis = false;
    }

    /// 演示分支：再来一组（重置演示进度与计时）。
    pub fn warmup_demo_restart(&mut self) {
        self.warmup.reset_demo();
        self.quiz_confirm = false;
        self.quiz_exit_confirm = false;
        self.quiz_marked = false;
    }

    /// 演示分支：把一道错题记入本地回响（离线不联网，仅本地记录）。
    pub fn warmup_demo_add_echo(&mut self, idx: usize) {
        if idx < demo::WARMUP_QUESTIONS.len() {
            self.warmup.demo_echo_added[idx] = true;
        }
    }

    /// 演示分支：本地判分（正确 / 错误 / 未答 / 正确率）。
    pub fn warmup_demo_grade(&self) -> (u32, u32, u32) {
        let mut correct = 0u32;
        let mut wrong = 0u32;
        let mut unanswered = 0u32;
        for (i, q) in demo::WARMUP_QUESTIONS.iter().enumerate() {
            match self.warmup.demo_choices[i] {
                None => unanswered += 1,
                Some(c) if c == q.answer => correct += 1,
                Some(_) => wrong += 1,
            }
        }
        (correct, wrong, unanswered)
    }

    /// 演示分支：错题下标（按题序）。
    pub fn warmup_demo_wrong_indexes(&self) -> Vec<usize> {
        demo::WARMUP_QUESTIONS
            .iter()
            .enumerate()
            .filter(|(i, q)| matches!(self.warmup.demo_choices[*i], Some(c) if c != q.answer))
            .map(|(i, _)| i)
            .collect()
    }

    /// 在线真实分支：把一道错题加入回响（`POST /echo/items`，幂等；成功后 `Echo` 事件刷新）。
    pub fn warmup_add_echo(&mut self, question_id: String) {
        if !self.remote.is_ready() {
            self.warmup.echo_error = Some("未连接服务端 · 不会写入回响".to_owned());
            return;
        }
        if self.warmup_in_echo(&question_id) {
            return;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::AddEcho {
                question_id: question_id.clone(),
                reason: Some("练习错题 · 加入回响从第 1 阶重做".to_owned()),
            })
        });
        if sent {
            self.warmup.echo_added.push(question_id);
            self.warmup.echo_error = None;
            self.echo_saved = true;
            self.toast.show("正在把错题存入回响…");
        } else {
            self.remote_handle = None;
            self.warmup.echo_error = Some("后台连接线程不可用".to_owned());
            self.toast.show("未连接服务端");
        }
    }

    /// 某题是否已在回响（本地已发记录，或服务端 `echo_items` 里已有未丢弃条目）。
    pub fn warmup_in_echo(&self, question_id: &str) -> bool {
        if self.warmup.echo_added.iter().any(|q| q == question_id) {
            return true;
        }
        self.remote.data.as_ref().is_some_and(|d| {
            d.echo_items.iter().any(|it| {
                it.get("question_id").and_then(Value::as_str) == Some(question_id)
                    && it.get("status").and_then(Value::as_str) != Some("dropped")
            })
        })
    }

    // ------------------------------------------------------------------
    // M-12 万卷库 · 题型卡（真实列表 / 详情请求；离线走演示数据）
    // ------------------------------------------------------------------

    /// 进入万卷库时调用：在线且列表尚未成功拉取 → 发起 `LoadQuestionTypes`。
    pub fn library_ensure_loaded(&mut self) {
        if !self.remote.is_ready() {
            return;
        }
        let loaded = self
            .remote
            .data
            .as_ref()
            .is_some_and(|d| d.question_types_loaded);
        if loaded || self.library.list_loading {
            return;
        }
        self.library_reload();
    }

    /// 重新拉取已通过审核的题型卡列表（重试 / 刷新）。
    pub fn library_reload(&mut self) {
        if !self.remote.is_ready() {
            // 离线：演示数据，无网络请求、无错误。
            self.library.list_loading = false;
            self.library.list_error = None;
            return;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::LoadQuestionTypes));
        if sent {
            self.library.list_loading = true;
            self.library.list_error = None;
        } else {
            self.remote_handle = None;
            self.library.list_loading = false;
            self.library.list_error = Some("后台连接线程不可用".to_owned());
        }
    }

    /// 打开题型卡详情：离线演示直接展示演示卡；在线发 `LoadQuestionType`。
    pub fn library_open(&mut self, id: String) {
        self.library.open_id = Some(id.clone());
        self.library.detail = None;
        self.library.detail_error = None;
        self.library.detail_scroll = 0.0;
        if !self.remote.is_ready() {
            self.library.detail_loading = false;
            return;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::LoadQuestionType { id }));
        if sent {
            self.library.detail_loading = true;
        } else {
            self.remote_handle = None;
            self.library.detail_loading = false;
            self.library.detail_error = Some("后台连接线程不可用".to_owned());
        }
    }

    /// 重试详情请求（沿用当前 `open_id`）。
    pub fn library_retry_detail(&mut self) {
        if let Some(id) = self.library.open_id.clone() {
            self.library_open(id);
        }
    }

    /// 关闭详情，回到列表（保留索引方式、筛选与搜索词）。
    pub fn library_close(&mut self) {
        self.library.close_detail();
    }

    /// M-12 万卷库：「加入选题单」把题型卡的典型题加入本人的选题单（优先当前打开的那张，否则取列表第一张）。
    ///
    /// - 在线且已就绪：发 `AddSheetItem`（`POST /selection-sheets/{sheet_id}/items`，幂等）；
    ///   成功后由 `SheetItemAdded` 刷新详情 / 条目数并 toast，失败由 `SheetItemError` 提示。
    /// - 离线 / 没有选题单 / 题型卡无典型题：只轻提示，不假装写入。
    pub fn library_add_to_sheet(&mut self, typical_ids: &[String], name: &str) {
        let Some(question_id) = typical_ids
            .iter()
            .find(|id| remote::safe_path_id(id))
            .cloned()
        else {
            self.toast.show("这张题型卡还没有典型题，暂不能加入选题单");
            return;
        };
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端 · 加入选题单需要先连接");
            return;
        }
        let sheet_id = self
            .sheet
            .open_id
            .clone()
            .filter(|id| self.sheet_list_ids().iter().any(|x| x == id))
            .or_else(|| self.sheet_list_ids().into_iter().next());
        let Some(sheet_id) = sheet_id else {
            self.toast.show("还没有选题单 · 请先在电脑端新建一张选题单");
            return;
        };
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::AddSheetItem {
                sheet_id,
                question_id,
            })
        });
        if sent {
            self.toast.show(format!(
                "正在把「{}」的典型题加入选题单…",
                clip_chars(name, 12)
            ));
        } else {
            self.remote_handle = None;
            self.toast.show("加入选题单失败：后台连接线程不可用");
        }
    }

    // ------------------------------------------------------------------
    // M-14 回响 · 四阶链
    // ------------------------------------------------------------------

    /// 条目数：在线真实为解析后的 `echo_items` 条数；离线演示固定 1 条。
    pub fn echo_entry_count(&self) -> usize {
        if !self.remote.is_ready() {
            return 1;
        }
        self.remote
            .data
            .as_ref()
            .map(|d| remote::parse_echo_items(&d.echo_items).len())
            .unwrap_or(0)
    }

    /// 切换选中的在线条目（clamp 到合法范围）。
    pub fn echo_select(&mut self, index: usize) {
        let n = self.echo_entry_count();
        if n == 0 {
            self.echo.selected = 0;
            return;
        }
        self.echo.selected = index.min(n - 1);
    }

    /// 切换候选演示卡（第一张，5/5 通过）的勾选（概念扩展 · 本地演示）。
    pub fn echo_toggle_candidate(&mut self) {
        self.echo.candidate_checked = !self.echo.candidate_checked;
    }

    /// 「加入本阶回响」：在线真实 → `advance(passed=true)` 推进选中条目一阶；
    /// 离线演示 → 本地推进（第 4 阶通过后进入「已移入我的行囊」完成态）。
    pub fn echo_advance(&mut self) {
        if self.remote.is_ready() {
            let entries = self
                .remote
                .data
                .as_ref()
                .map(|d| remote::parse_echo_items(&d.echo_items))
                .unwrap_or_default();
            let Some(it) = entries.get(self.echo.selected) else {
                return;
            };
            if matches!(it.status.as_str(), "mastered" | "dropped") {
                return;
            }
            self.advance_echo_item(it.id.clone());
        } else if !self.echo.demo_mastered {
            if self.echo.demo_stage < 4 {
                self.echo.demo_stage += 1;
                self.toast
                    .show(format!("已推进到第 {} 阶", self.echo.demo_stage));
            } else {
                self.echo.demo_mastered = true;
                self.toast.show("四阶全部通过 · 已移入我的行囊");
            }
        }
    }

    // ------------------------------------------------------------------
    // P2：M-13 卷轴工坊 · 选题单只读（在线真实 / 离线演示）
    // ------------------------------------------------------------------

    /// 在线选题单列表的 ID 序列（`RemoteData.sheets`；空串与坏条目跳过）。
    fn sheet_list_ids(&self) -> Vec<String> {
        self.remote
            .data
            .as_ref()
            .map(|d| {
                d.sheets
                    .iter()
                    .filter_map(|s| s.get("id").and_then(Value::as_str))
                    .filter(|id| !id.is_empty())
                    .map(str::to_owned)
                    .collect()
            })
            .unwrap_or_default()
    }

    /// 在线选题单张数（离线演示固定 1 张）。
    pub fn sheet_count(&self) -> usize {
        if self.remote.is_ready() {
            self.sheet_list_ids().len()
        } else {
            1
        }
    }

    /// 进入 M-13：在线时确保列表已拉取，再加载选中选题单的详情；离线 / 未就绪不联网。
    pub fn sheet_enter(&mut self) {
        self.sheet.error = None;
        self.sheet.list_error = None;
        if !self.remote.is_ready() {
            self.sheet.loading = false;
            self.sheet.list_loading = false;
            return;
        }
        let loaded = self.remote.data.as_ref().is_some_and(|d| d.sheets_loaded);
        if loaded {
            self.sheet_open_selected();
        } else if !self.sheet.list_loading {
            self.sheet_reload();
        }
    }

    /// 重新拉取选题单列表（`LoadSelectionSheets`；离线无请求）。
    pub fn sheet_reload(&mut self) {
        if !self.remote.is_ready() {
            self.sheet.list_loading = false;
            self.sheet.list_error = None;
            return;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::LoadSelectionSheets));
        if sent {
            self.sheet.list_loading = true;
            self.sheet.list_error = None;
        } else {
            self.remote_handle = None;
            self.sheet.list_loading = false;
            self.sheet.list_error = Some("后台连接线程不可用".to_owned());
        }
    }

    /// 打开当前选中的选题单详情（在线）。
    fn sheet_open_selected(&mut self) {
        if !self.remote.is_ready() {
            return;
        }
        let ids = self.sheet_list_ids();
        if ids.is_empty() {
            self.sheet.open_id = None;
            self.sheet.detail = None;
            self.sheet.loading = false;
            return;
        }
        let idx = self.sheet.selected.min(ids.len() - 1);
        self.sheet.selected = idx;
        let id = ids[idx].clone();
        self.sheet_open(&id);
    }

    /// 打开指定选题单详情（`LoadSelectionSheet { id }`；离线无请求）。
    pub fn sheet_open(&mut self, id: &str) {
        self.sheet.open_id = Some(id.to_owned());
        self.sheet.detail = None;
        self.sheet.error = None;
        self.sheet.scroll = 0.0;
        if !self.remote.is_ready() {
            self.sheet.loading = false;
            return;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::LoadSelectionSheet { id: id.to_owned() })
        });
        if sent {
            self.sheet.loading = true;
        } else {
            self.remote_handle = None;
            self.sheet.loading = false;
            self.sheet.error = Some("后台连接线程不可用".to_owned());
        }
    }

    /// 在线切换选题单（多张时的切换态；离线演示只有一张，无动作）。
    pub fn sheet_select(&mut self, idx: usize) {
        if !self.remote.is_ready() {
            return;
        }
        let ids = self.sheet_list_ids();
        if ids.is_empty() {
            return;
        }
        let idx = idx.min(ids.len() - 1);
        if idx == self.sheet.selected && self.sheet.open_id.as_deref() == Some(ids[idx].as_str()) {
            return;
        }
        self.sheet.selected = idx;
        let id = ids[idx].clone();
        self.sheet_open(&id);
    }

    /// 重试当前选题单详情（失败后重试；没有 open_id 时重新进入）。
    pub fn sheet_retry_detail(&mut self) {
        if let Some(id) = self.sheet.open_id.clone() {
            self.sheet_open(&id);
        } else if self.remote.is_ready() {
            self.sheet_enter();
        }
    }

    /// 首屏 / 刷新数据到达后的同步（在线）：列表未拉取 → 请求列表；已拉取且当前打开项失效 → 重开。
    fn sheet_sync_list(&mut self) {
        if !self.remote.is_ready() {
            return;
        }
        let loaded = self.remote.data.as_ref().is_some_and(|d| d.sheets_loaded);
        if !loaded {
            if !self.sheet.list_loading {
                self.sheet_reload();
            }
            return;
        }
        let ids = self.sheet_list_ids();
        let still = self
            .sheet
            .open_id
            .as_ref()
            .is_some_and(|id| ids.iter().any(|x| x == id));
        if !still {
            self.sheet_open_selected();
        }
    }

    // ------------------------------------------------------------------
    // P2：M-15 我的行囊（本地入口面板 / 取出复测；统计由页面按真实 / 演示分流）
    // ------------------------------------------------------------------

    /// 进入 M-15：在线且尚未请求过 → 只读拉取练习 / 批阅会话列表（用于「已练 / 已批阅」统计）。
    pub fn bag_enter(&mut self) {
        if !self.remote.is_ready() || self.bag.activity_loaded {
            return;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::LoadBagActivity));
        if sent {
            self.bag.activity_loaded = true;
        }
    }

    /// 「更多入口」面板开 / 关（保留星卡翻卡、热身小练、刷题模式与 P2 各页入口）。
    pub fn bag_toggle_entries(&mut self) {
        self.bag.entries_open = !self.bag.entries_open;
        self.persist_bag();
    }

    /// 「取出复测」（本地动作，仅内存）：第一次点击取出该行，再点同一行放回。
    pub fn bag_take_retest(&mut self, idx: usize) {
        if self.bag.retest == Some(idx) {
            self.bag.retest = None;
            self.persist_bag();
            self.toast.show("已放回行囊");
            return;
        }
        self.bag.retest = Some(idx);
        self.persist_bag();
        self.toast.show("已取出复测 · 复测错了自动回「回响」");
    }

    // ------------------------------------------------------------------
    // P2：M-16 拍试卷 → 新星点候选（自编演示 · 概念扩展；不接真实识别）
    // ------------------------------------------------------------------

    /// 切换某题勾选（越界忽略）。
    pub fn extract_toggle(&mut self, idx: usize) {
        if idx < self.extract.checked.len() {
            self.extract.checked[idx] = !self.extract.checked[idx];
        }
    }

    /// 「只留第 N 题」：只勾选指定题。
    pub fn extract_keep_only(&mut self, idx: usize) {
        if idx >= self.extract.checked.len() {
            return;
        }
        self.extract.checked = [false, false, false];
        self.extract.checked[idx] = true;
    }

    /// 「丢弃本页」：清空勾选并在本机提示（不写任何内容），回到入口宿主「我的行囊」。
    pub fn extract_discard(&mut self) {
        self.extract.checked = [false, false, false];
        self.extract.scroll = 0.0;
        self.toast.show("已丢弃本页（未写任何内容）");
        self.goto(Screen::Bag);
    }

    /// 「改归属」：在演示归属建议里循环切换（`assign_pick` 即选中下标；本地演示，不调接口）。
    pub fn extract_next_assign(&mut self, idx: usize) {
        let Some(card) = demo::EXTRACT_CARDS.get(idx) else {
            return;
        };
        let n = card.assigns.len();
        if n == 0 {
            self.toast.show("归属不确定 · 待人工指定");
            return;
        }
        let slot = &mut self.extract.assign_pick[idx];
        *slot = (*slot + 1) % n;
        self.toast.show(format!(
            "第 {} 题归属改为「{}」（仅本机）",
            idx + 1,
            card.assigns[*slot].name
        ));
    }

    /// 勾选题里的主归属建议（演示高亮用：`assign_pick` 指向的建议名）。
    pub fn extract_picked_assign(&self, idx: usize) -> Option<&'static str> {
        let card = demo::EXTRACT_CARDS.get(idx)?;
        if card.assigns.is_empty() {
            return None;
        }
        let pick = self.extract.assign_pick.get(idx).copied().unwrap_or(0);
        let k = pick.min(card.assigns.len() - 1);
        Some(card.assigns[k].name)
    }

    /// 「留用 N 题并落图」：至少勾选 1 题 → 进入新星点候选落图（第 2 步）；否则提示。
    pub fn extract_use_to_map(&mut self) {
        if self.extract.checked_count() == 0 {
            self.toast.show("至少勾选 1 题再落图");
            return;
        }
        self.extract.step = ExtractStep::Map;
        self.extract.scroll = 0.0;
    }

    /// 从落图返回切题结果（第 1 步）。
    pub fn extract_back_to_result(&mut self) {
        self.extract.step = ExtractStep::Result;
        self.extract.scroll = 0.0;
    }

    /// 候选动作：`0` 忽略 / `1` 先放个人库 / `2` 确认加入个人星图（本地演示，不写总库）。
    pub fn extract_candidate_action(&mut self, idx: usize, action: u8) {
        let Some(cand) = demo::EXTRACT_CANDIDATES.get(idx) else {
            return;
        };
        if !self.extract.candidate_visible(idx) {
            return;
        }
        let status = match action {
            0 => CandidateStatus::Ignored,
            1 => CandidateStatus::Staged,
            2 => CandidateStatus::Confirmed,
            _ => return,
        };
        self.extract.candidates[idx] = status;
        let msg = match status {
            CandidateStatus::Ignored => format!("已忽略「{}」（不落图）", cand.name),
            CandidateStatus::Staged => {
                format!("已放个人库「{}」（未加入星图）", cand.name)
            }
            CandidateStatus::Confirmed => {
                format!("已加入个人星图「{}」（仅本机）", cand.name)
            }
            CandidateStatus::New => String::new(),
        };
        if !msg.is_empty() {
            self.toast.show(msg);
        }
    }

    // ------------------------------------------------------------------
    // P2：M-17 手机拍照录入（弱化入口；只读最近批次 / 演示样例）
    // ------------------------------------------------------------------

    /// 进入 M-17：在线且未取过批次 → 只读拉取最近批次；离线不动作（演示样例）。
    pub fn ingest_enter(&mut self) {
        self.ingest.error = None;
        if !self.remote.is_ready() {
            self.ingest.loading = false;
            return;
        }
        if !self.ingest.loaded && !self.ingest.loading {
            self.ingest_reload();
        }
    }

    /// 重新读取最近批次（只读；不创建批次、不上传、不触发识别）。
    pub fn ingest_reload(&mut self) {
        if !self.remote.is_ready() {
            self.ingest.loading = false;
            self.ingest.error = None;
            return;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::LoadIngest));
        if sent {
            self.ingest.loading = true;
            self.ingest.error = None;
        } else {
            self.remote_handle = None;
            self.ingest.loading = false;
            self.ingest.error = Some("后台连接线程不可用".to_owned());
        }
    }

    /// 「重试识别」：对真实批次的指定页发 `POST /ingest/pages/{page_id}/recognize`（同步识别）。
    ///
    /// - 在线且已就绪：发 `RecognizePage`；成功由 `PageRecognized` + 刷新后的 `IngestBatch` 更新页面
    ///   状态（recognized / failed 与条目数），失败由 `PageRecognizeError` 提示。
    /// - 非真实批次（离线示例）：转交 [`AppState::ingest_retry_failed`]。
    pub fn ingest_retry_page(&mut self, page_id: &str) {
        if self.ingest.real.is_none() {
            self.ingest_retry_failed();
            return;
        }
        if self.ingest.recognizing.is_some() {
            self.toast.show("正在识别该页…");
            return;
        }
        if !self.remote.is_ready() {
            self.toast.show("未连接服务端 · 无法重试识别");
            return;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::RecognizePage {
                page_id: page_id.to_owned(),
            })
        });
        if sent {
            self.ingest.recognizing = Some(page_id.to_owned());
            self.toast.show("正在重新识别该页…");
        } else {
            self.remote_handle = None;
            self.toast.show("重试识别失败：后台连接线程不可用");
        }
    }

    /// 「重试识别」入口（页面按钮）：真实批次 → 对第一张失败 / 已上传待识别的页面重试识别；
    /// 离线示例 → 第 3 页模拟变为已识别（仅本机，不写任何数据）。
    pub fn ingest_retry_failed(&mut self) {
        if let Some(batch) = self.ingest.real.as_ref() {
            let target = batch
                .pages
                .iter()
                .find(|p| p.status == "failed" || p.status == "uploaded")
                .map(|p| p.id.clone());
            match target {
                Some(page_id) => self.ingest_retry_page(&page_id),
                None => self.toast.show("本批没有需要重试识别的页面"),
            }
            return;
        }
        if self.ingest.shows_fail() {
            self.ingest.demo_retried = true;
            self.toast.show("已重试该页 · 识别完成");
        }
    }

    // ------------------------------------------------------------------
    // P2：M-18 待审精简决定卡（在线真实 / 离线演示）
    // ------------------------------------------------------------------

    /// 在线身份（已连接且拿到首屏数据时）：(用户名, 角色)。
    fn connected_identity(&self) -> Option<(String, String)> {
        if !self.remote.is_ready() {
            return None;
        }
        match &self.remote.status {
            RemoteStatus::Connected { username, role } => Some((username.clone(), role.clone())),
            _ => None,
        }
    }

    /// 当前待审列表（在线真实 / 离线演示）。
    pub fn review_list(&self) -> &[remote::RemotePendingReview] {
        if self.remote.is_ready() {
            &self.review.items
        } else {
            &self.review.demo
        }
    }

    /// 当前卡片（下标越界回退最后一条；空列表为 None）。
    pub fn review_current(&self) -> Option<&remote::RemotePendingReview> {
        self.review.current(self.remote.is_ready())
    }

    /// 目标键：`type:id`（自审置灰名单用）。
    pub fn review_key(item: &remote::RemotePendingReview) -> String {
        format!("{}:{}", item.target_type, item.target_id)
    }

    /// 进入 M-18：在线且尚未加载 → 拉取待审列表；离线展示演示卡（视角由 `Q1_REVIEW_PRESET` 决定）。
    pub fn review_enter(&mut self) {
        self.review.error = None;
        self.review.detail_open = false;
        if !self.remote.is_ready() {
            self.review.loading = false;
            return;
        }
        if !self.review.loaded && !self.review.loading {
            self.review_reload();
        }
    }

    /// 重新拉取待审列表（`LoadPendingReviews`；离线无请求）。
    pub fn review_reload(&mut self) {
        if !self.remote.is_ready() {
            self.review.loading = false;
            self.review.error = None;
            return;
        }
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::LoadPendingReviews));
        if sent {
            self.review.loading = true;
            self.review.error = None;
        } else {
            self.remote_handle = None;
            self.review.loading = false;
            self.review.error = Some("后台连接线程不可用".to_owned());
        }
    }

    /// 当前视角：(是否管理员, 角色, 用户名, 是否自审)。
    ///
    /// - 在线：角色来自服务端 `Connected`；自审由服务端 `SELF_REVIEW_FORBIDDEN` 反馈置灰，
    ///   或条目自带 `submitted_by`/`created_by`/`submitter` 且等于当前用户名时判定。
    /// - 离线演示：`Q1_REVIEW_PRESET`（默认 admin 阿星；`self` = 提交人小光；`member` = 普通成员）。
    pub fn review_identity(&self) -> (bool, String, String, bool) {
        if let Some((username, role)) = self.connected_identity() {
            let uid = self.remote.user_id.clone();
            let is_self = self.review_current().is_some_and(|it| {
                let key = Self::review_key(it);
                self.review.self_blocked.contains(&key)
                    || it
                        .submitter
                        .as_deref()
                        .is_some_and(|s| s == username || (!uid.is_empty() && s == uid))
            });
            return (role == "admin", role, username, is_self);
        }
        match self.review.demo_mode {
            ReviewDemo::Admin => (true, "admin".to_owned(), "阿星".to_owned(), false),
            ReviewDemo::SelfReview => (false, "member".to_owned(), "小光".to_owned(), true),
            ReviewDemo::Member => (false, "member".to_owned(), "小光".to_owned(), false),
        }
    }

    /// 当前卡片是否可决定（通过 / 驳回可点）：仅管理员、非自审、条目仍待审、无在途决定。
    pub fn review_can_decide(&self) -> bool {
        let Some(item) = self.review_current() else {
            return false;
        };
        if self.review.deciding || item.status != "pending_review" {
            return false;
        }
        let (is_admin, _, _, is_self) = self.review_identity();
        is_admin && !is_self
    }

    /// 上一条 / 下一条；返回是否移动。
    pub fn review_step(&mut self, delta: i32) -> bool {
        let n = self.review_list().len();
        if n == 0 {
            return false;
        }
        let cur = self.review.selected.min(n - 1) as i32;
        let next = (cur + delta).clamp(0, n as i32 - 1);
        if next == cur {
            return false;
        }
        self.review.selected = next as usize;
        self.review.detail_open = false;
        true
    }

    /// 打开只读「看详情」浮层（无条目时不打开）。
    pub fn review_open_detail(&mut self) {
        if self.review_current().is_some() {
            self.review.detail_open = true;
        }
    }

    /// 关闭「看详情」浮层。
    pub fn review_close_detail(&mut self) {
        self.review.detail_open = false;
    }

    /// 提交审核决定：`approved`（通过）/ `rejected`（驳回）。
    ///
    /// - 在线：发 `DecideReview`，成功后由 `ReviewDecided` 移除本地条目并刷新列表；
    ///   失败（403 / 409）由 `ReviewDecideError` 脱敏 toast、自审置灰、刷新列表。
    /// - 离线演示：仅从本机演示列表移除（admin 视角），不联网、不写任何审计。
    pub fn review_decide(&mut self, decision: &str) {
        if !matches!(decision, "approved" | "rejected") {
            return;
        }
        if self.review.deciding {
            return;
        }
        let Some(item) = self.review_current().cloned() else {
            return;
        };
        let (is_admin, _, _, is_self) = self.review_identity();
        if is_self {
            self.toast
                .show("审核：SELF_REVIEW_FORBIDDEN · 不能审核自己提交的内容，请由另一位管理员审核");
            return;
        }
        if !is_admin {
            self.toast
                .show("审核：FORBIDDEN · 只有管理员可以审核（403）");
            return;
        }
        if item.status != "pending_review" {
            self.toast
                .show("只有待审条目可以决定（409 INVALID_STATUS_TRANSITION）");
            return;
        }
        let label = if decision == "approved" {
            "通过"
        } else {
            "驳回"
        };
        if !self.remote.is_ready() {
            self.review.demo.retain(|it| {
                !(it.target_type == item.target_type && it.target_id == item.target_id)
            });
            let n = self.review.demo.len();
            self.review.selected = if n == 0 {
                0
            } else {
                self.review.selected.min(n - 1)
            };
            self.review.detail_open = false;
            self.toast
                .show(format!("已{label}（仅本机 · 不写服务端审计）"));
            return;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::DecideReview {
                target_type: item.target_type.clone(),
                target_id: item.target_id.clone(),
                decision: decision.to_owned(),
            })
        });
        if sent {
            self.review.deciding = true;
            self.review.last_error = None;
            self.toast.show(format!("正在提交审核决定：{label}…"));
        } else {
            self.remote_handle = None;
            self.review.deciding = false;
            self.toast.show("审核：后台连接线程不可用");
        }
    }

    // ------------------------------------------------------------------
    // 真实批阅（M-05～M-07）：grading 接口状态机
    // ------------------------------------------------------------------

    /// 题目 ID → 短标题（来自已拉取的 `questions`；找不到时退化为题号前 12 字）。
    fn lookup_question_title(&self, question_id: &str) -> String {
        self.remote
            .data
            .as_ref()
            .and_then(|d| {
                d.questions
                    .iter()
                    .find(|q| q.get("id").and_then(Value::as_str) == Some(question_id))
            })
            .map(remote::question_title)
            .unwrap_or_else(|| question_id.chars().take(12).collect())
    }

    /// 应用一份服务端批阅会话详情（创建 / 读取 / PATCH 后 GET / 定稿共用）。
    fn apply_grading_session(&mut self, gs: RemoteGradingSession) {
        let prev_question = self.grading.question_id.clone();
        let prev_title = self.grading.question_title.clone();
        if !gs.question_id.is_empty() {
            self.grading.question_id = Some(gs.question_id.clone());
        }
        if prev_question.as_deref() != Some(gs.question_id.as_str()) || prev_title.is_empty() {
            let title = self.lookup_question_title(&gs.question_id);
            self.grading.question_title = title;
        }
        self.grading.real = true;
        self.grading.session_id = Some(gs.id);
        self.grading.status = gs.status;
        self.grading.has_rubric = gs.has_rubric;
        self.grading.points = gs.points;
        self.grading.score = gs.score;
        self.grading.full_score = gs.full_score;
        if !gs.recognized_text.is_empty() {
            self.grading.recognized_text = gs.recognized_text;
        }
        // 服务端返回了错因归类才覆盖本地勾选；返回空时保留用户当前勾选（避免 PATCH 回读/刷新
        // 时把刚选的标签冲掉；定稿前的 PATCH 会带上本地勾选）。
        if !gs.error_categories.is_empty() {
            self.grading.summary_tags = gs.error_categories;
        }
        self.grading.nonstandard_points = gs.nonstandard_points;
        self.grading.suggested_solution = gs.suggested_solution;
        self.grading.comment = gs.comment;
        if self.grading.echo_item_id.is_none() {
            self.grading.echo_item_id = gs.echo_item_id;
        }
        self.grading.creating = false;
        self.grading.error = None;
        self.has_rubric = gs.has_rubric;
        let n = self.grading.points.len();
        if n == 0 {
            self.point_index = 0;
        } else {
            self.point_index = self.point_index.min(n - 1);
        }
    }

    /// 真实批阅：以文本录入的自编答卷创建 grading 会话（后台线程；M-05 识别结束或重试时调用）。
    pub fn start_real_grading(&mut self) {
        let qid = self
            .remote
            .data
            .as_ref()
            .filter(|_| self.remote.is_connected())
            .and_then(|d| remote::pick_question_id(&d.questions));
        self.begin_grading_create(qid);
    }

    /// 真实批阅：创建失败后的重试（优先复用上次题目，否则重新挑题）。
    pub fn retry_real_grading(&mut self) {
        let qid = self.grading.create_question_id.clone().or_else(|| {
            self.remote
                .data
                .as_ref()
                .filter(|_| self.remote.is_connected())
                .and_then(|d| remote::pick_question_id(&d.questions))
        });
        self.begin_grading_create(qid);
    }

    fn begin_grading_create(&mut self, qid: Option<String>) {
        let remember_question = self.grading.create_question_id.clone();
        self.grading.reset();
        self.grading.creating = true;
        self.echo_saved = false;
        let Some(qid) = qid.or(remember_question) else {
            self.grading.creating = false;
            self.grading.error = Some("服务端暂无可批阅的题目".to_owned());
            self.toast.show("服务端暂无可批阅的题目 · 继续示例数据");
            return;
        };
        self.grading.create_question_id = Some(qid.clone());
        self.grading.question_id = Some(qid.clone());
        self.grading.question_title = self.lookup_question_title(&qid);
        self.grading.recognized_text = GRADING_SAMPLE_ANSWER.to_owned();
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::GradingCreate {
                question_id: qid,
                recognized_text: Some(GRADING_SAMPLE_ANSWER.to_owned()),
            })
        });
        if !sent {
            self.grading.creating = false;
            self.grading.error = Some("后台连接线程不可用".to_owned());
            self.toast.show("批阅：后台连接线程不可用");
        }
    }

    /// 真实批阅：逐采分点人工定分（命中 / 部分 / 未命中 → `grading_judge_point`）。
    ///
    /// `awarded`：0 → `miss`（未命中）；`> 0` → `hit`（等于满分即「命中」，其间为「部分」）。
    /// 先乐观更新本地采分点，服务端响应（`GradingPointUpdated`）到达后覆盖。
    pub fn judge_grading_point(&mut self, idx: usize, awarded: f64, note: Option<String>) {
        if !self.grading.is_real() {
            return;
        }
        let Some(pt) = self.grading.points.get(idx).cloned() else {
            return;
        };
        if self.grading.is_finalized() {
            self.toast.show("阅笺已定稿 · 只读");
            return;
        }
        let max = pt.max_score.max(0.0);
        let awarded = if awarded.is_finite() {
            awarded.clamp(0.0, max)
        } else {
            0.0
        };
        let status = if awarded <= 0.0 { "miss" } else { "hit" };
        let note_clean = note.map(|n| n.trim().to_owned()).filter(|n| !n.is_empty());
        if let Some(slot) = self.grading.points.get_mut(idx) {
            slot.awarded_score = Some(awarded);
            slot.status = status.to_owned();
            if let Some(n) = &note_clean {
                slot.note = n.clone();
            }
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::GradingJudge {
                point_id: grading_judge_id(&pt),
                status: Some(status.to_owned()),
                awarded_score: if status == "hit" { Some(awarded) } else { None },
                note: note_clean,
            })
        });
        if sent {
            let label = if status == "miss" {
                "已人工定分 · 未命中（0 分）".to_owned()
            } else if (awarded - max).abs() < 1e-9 {
                format!("已人工定分 · 满分（{} 分）", remote::fmt_score(awarded))
            } else {
                format!("已人工定分 · {} 分", remote::fmt_score(awarded))
            };
            self.toast.show(label);
        } else {
            self.grading.error = Some("后台连接线程不可用".to_owned());
            self.toast.show("批阅：后台连接线程不可用");
        }
    }

    /// 真实批阅：M-07「存这一处」——保存当前采分点的批注；若尚未定分只存批注不改状态。
    pub fn save_grading_note(&mut self, idx: usize) {
        if !self.grading.is_real() {
            return;
        }
        let Some(pt) = self.grading.points.get(idx).cloned() else {
            return;
        };
        if self.grading.is_finalized() {
            self.toast.show("阅笺已定稿 · 只读");
            return;
        }
        let note = self.point_note.trim().to_owned();
        let note_opt = if note.is_empty() { None } else { Some(note) };
        if pt.status == "pending" || pt.awarded_score.is_none() {
            match note_opt {
                Some(n) => {
                    if let Some(slot) = self.grading.points.get_mut(idx) {
                        slot.note = n.clone();
                    }
                    let sent = self.remote_handle.as_ref().is_some_and(|h| {
                        h.send(remote::RemoteCommand::GradingJudge {
                            point_id: grading_judge_id(&pt),
                            status: None,
                            awarded_score: None,
                            note: Some(n),
                        })
                    });
                    if sent {
                        self.toast
                            .show("批注已保存 · 仍为存疑待定，定稿前必须人工定夺");
                    } else {
                        self.grading.error = Some("后台连接线程不可用".to_owned());
                        self.toast.show("批阅：后台连接线程不可用");
                    }
                }
                None => self.toast.show("仍为存疑待定 · 定稿前必须人工定夺"),
            }
            return;
        }
        // 已定分：带当前分值重新提交（并附上批注）。
        let awarded = pt.awarded_score.unwrap_or(0.0);
        let had_note = note_opt.is_some();
        self.judge_grading_point(idx, awarded, note_opt);
        if had_note {
            self.toast.show("已存这一处 · 批注与分数记入批阅笺");
        }
    }

    /// 真实批阅：切换错因归类选中态（定稿前写入阅笺摘要 `error_categories`）。
    pub fn toggle_grading_tag(&mut self, tag: &str) {
        if let Some(pos) = self.grading.summary_tags.iter().position(|t| t == tag) {
            self.grading.summary_tags.remove(pos);
        } else {
            self.grading.summary_tags.push(tag.to_owned());
        }
    }

    /// 真实批阅：全部采分点已定夺后定稿（若勾了错因/摘要，先 PATCH 摘要再 finalize）。
    pub fn finalize_grading(&mut self) {
        if !self.grading.is_real() {
            self.toast.show("尚未创建批阅会话");
            return;
        }
        if self.grading.is_finalized() {
            self.toast.show("阅笺已定稿");
            return;
        }
        if self.grading.finalizing || self.grading.pending_finalize {
            return;
        }
        if !self.all_resolved() {
            self.toast.show("还有存疑待定的采分点 · 定稿前必须人工定夺");
            return;
        }
        let has_summary = !self.grading.summary_tags.is_empty()
            || !self.grading.nonstandard_points.is_empty()
            || !self.grading.suggested_solution.is_empty()
            || !self.grading.comment.is_empty();
        if !has_summary {
            self.send_grading_finalize();
            return;
        }
        let mut summary = serde_json::Map::new();
        summary.insert(
            "error_categories".to_owned(),
            json!(self.grading.summary_tags),
        );
        if !self.grading.nonstandard_points.is_empty() {
            summary.insert(
                "nonstandard_points".to_owned(),
                json!(self.grading.nonstandard_points),
            );
        }
        if !self.grading.suggested_solution.is_empty() {
            summary.insert(
                "suggested_solution".to_owned(),
                json!(self.grading.suggested_solution),
            );
        }
        if !self.grading.comment.is_empty() {
            summary.insert("comment".to_owned(), json!(self.grading.comment));
        }
        self.grading.finalizing = true;
        self.grading.pending_finalize = true;
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::GradingUpdate {
                recognized_text: None,
                summary: Some(Value::Object(summary)),
            })
        });
        if !sent {
            self.grading.finalizing = false;
            self.grading.pending_finalize = false;
            self.toast.show("批阅：后台连接线程不可用");
        }
    }

    fn send_grading_finalize(&mut self) {
        self.grading.finalizing = true;
        self.grading.pending_finalize = false;
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::GradingFinalize));
        if !sent {
            self.grading.finalizing = false;
            self.toast.show("批阅：后台连接线程不可用");
        }
    }

    /// 真实批阅：把已定稿的会话写回回响（`grading_writeback`，服务端幂等）。
    pub fn writeback_grading(&mut self) {
        if !self.grading.is_real() {
            return;
        }
        if self.grading.writeback_pending {
            return;
        }
        if !self.grading.is_finalized() {
            self.toast.show("先完成逐点定稿再写回回响");
            return;
        }
        if self.grading.echo_item_id.is_some() {
            self.toast.show("已在回响 · 四阶重做");
            return;
        }
        let tags: Vec<String> = self
            .grading
            .summary_tags
            .iter()
            .filter(|t| !t.trim().is_empty())
            .cloned()
            .collect();
        let reason = if tags.is_empty() {
            None
        } else {
            Some(tags.join("、"))
        };
        self.grading.writeback_pending = true;
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::GradingWriteback { reason }));
        if !sent {
            self.grading.writeback_pending = false;
            self.toast.show("批阅：后台连接线程不可用");
        }
    }

    /// M-06「存入回响」：真实批阅已定稿 → `grading_writeback`；未定稿 → `AddEcho`（手动加入回响）；
    /// 演示模式 → 本地标记 `echo_saved`。
    pub fn save_grading_to_echo(&mut self) {
        if self.grading.is_real() {
            if self.grading.echo_item_id.is_some() {
                self.toast.show("已在回响 · 四阶重做");
            } else if self.grading.is_finalized() {
                self.writeback_grading();
            } else if self.grading.writeback_pending {
                self.toast.show("正在写回回响…");
            } else if let Some(qid) = self.grading.question_id.clone() {
                let tags: Vec<String> = self
                    .grading
                    .summary_tags
                    .iter()
                    .filter(|t| !t.trim().is_empty())
                    .cloned()
                    .collect();
                let reason = if tags.is_empty() {
                    None
                } else {
                    Some(tags.join("、"))
                };
                self.add_remote_echo(qid, reason);
            } else {
                self.toast.show("尚未创建批阅会话");
            }
            return;
        }
        if self.echo_saved {
            self.toast.show("已在回响 · 四阶重做");
        } else {
            self.echo_saved = true;
            self.toast.show("已存入回响 · 四阶重做");
        }
    }

    // ------------------------------------------------------------------
    // 真实练习（M-08 刷题 / M-09 沙漏关联）：practice 接口状态机
    // ------------------------------------------------------------------

    /// 进入刷题页时调用：已连接且有真实数据 → 创建/恢复真实练习；否则演示题。
    pub fn enter_focus(&mut self) {
        if !self.remote.is_ready() {
            self.practice.reset();
            return;
        }
        if self.practice.loading {
            return;
        }
        if self.practice.finished.is_some() {
            // 上一轮已交卷：再进入视为新一轮热身小练。
            self.practice_start();
            return;
        }
        if self.practice.is_real() {
            // 进行中的会话：继续。
            return;
        }
        self.practice_start();
    }

    /// 创建热身小练（真实模式；后台线程执行）。
    pub fn practice_start(&mut self) {
        self.practice.reset();
        self.practice.loading = true;
        self.quiz_choice = None;
        self.quiz_draft.clear();
        self.quiz_marked = false;
        self.quiz_elapsed = 0.0;
        self.quiz_confirm = false;
        self.quiz_exit_confirm = false;
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::PracticeCreate {
                mode: "warmup".to_owned(),
                count: PRACTICE_WARMUP_COUNT,
            })
        });
        if !sent {
            self.practice.loading = false;
            self.practice.real = false;
            self.practice.error = Some("后台连接线程不可用".to_owned());
            self.toast.show("练习：后台连接线程不可用 · 已用示例题");
        }
    }

    /// 提交当前题作答（真实模式；未作答/答案未变则跳过）。
    fn practice_submit_current(&mut self) {
        if !self.practice.is_real() {
            return;
        }
        let Some(q) = self.practice.current().cloned() else {
            return;
        };
        let answer: Option<Value> = if !q.options.is_empty() {
            self.quiz_choice
                .and_then(|i| q.options.get(i).map(|(k, _)| Value::String(k.clone())))
        } else {
            let text = self.quiz_draft.trim();
            if text.is_empty() {
                None
            } else {
                Some(Value::String(text.to_owned()))
            }
        };
        let Some(answer) = answer else {
            return;
        };
        if let Some(prev) = self.practice.answer_of(&q.id)
            && prev.answer == answer
        {
            // 同一题相同作答已提交过：不重复发。
            return;
        }
        // 乐观记录（避免重复提交）；服务端响应到达后以服务端判分为准。
        self.practice_upsert_answer(RemotePracticeAnswer {
            question_id: q.id.clone(),
            answer: answer.clone(),
            is_correct: None,
        });
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::PracticeSubmit {
                question_id: q.id.clone(),
                answer,
            })
        });
        if !sent {
            self.practice.error = Some("后台连接线程不可用".to_owned());
        }
    }

    fn practice_upsert_answer(&mut self, ans: RemotePracticeAnswer) {
        if let Some(slot) = self
            .practice
            .answers
            .iter_mut()
            .find(|a| a.question_id == ans.question_id)
        {
            *slot = ans;
        } else {
            self.practice.answers.push(ans);
        }
    }

    /// 切题后恢复当前题的作答输入（选项选择 / 草稿文本）。
    fn restore_practice_input(&mut self) {
        self.quiz_choice = None;
        self.quiz_marked = false;
        self.quiz_draft.clear();
        let Some(q) = self.practice.current().cloned() else {
            return;
        };
        let Some(ans) = self.practice.answer_of(&q.id).cloned() else {
            return;
        };
        if !q.options.is_empty() {
            if let Some(key) = ans.answer.as_str() {
                self.quiz_choice = q.options.iter().position(|(k, _)| k == key);
            }
        } else if let Some(text) = ans.answer.as_str() {
            self.quiz_draft = text.to_owned();
        }
    }

    /// 真实模式：下一题（先提交当前题；最后一题弹交卷确认）。
    pub fn practice_next(&mut self) {
        if !self.practice.is_real() {
            return;
        }
        self.practice_submit_current();
        if self.practice.index + 1 < self.practice.total() {
            self.practice.index += 1;
            self.restore_practice_input();
        } else {
            self.quiz_confirm = true;
        }
    }

    /// 真实模式：上一题（先提交当前题）。
    pub fn practice_prev(&mut self) {
        if !self.practice.is_real() || self.practice.index == 0 {
            return;
        }
        self.practice_submit_current();
        self.practice.index -= 1;
        self.restore_practice_input();
    }

    /// 真实模式：确认交卷（后台线程；不自动把错题写入回响）。
    pub fn practice_finish(&mut self) {
        if !self.practice.is_real() || self.practice.finishing {
            return;
        }
        self.practice.finishing = true;
        self.quiz_confirm = false;
        let sent = self
            .remote_handle
            .as_ref()
            .is_some_and(|h| h.send(remote::RemoteCommand::PracticeFinish { echo_wrong: false }));
        if !sent {
            self.practice.finishing = false;
            self.practice.error = Some("后台连接线程不可用".to_owned());
            self.toast.show("练习：后台连接线程不可用");
        }
    }

    /// 本轮练习关联行（M-08 交卷确认 / M-09 沙漏反馈共用）。
    pub fn practice_result_line(&self) -> Option<String> {
        if let Some(s) = &self.practice.finished {
            return Some(format!("本轮练习完成 · 正确 {}/{}", s.correct, s.total));
        }
        if self.practice.is_real() {
            let total = self.practice.total();
            let answered = self.practice.answers.len().min(total);
            return Some(format!("练习进行中 · 已答 {answered}/{total}"));
        }
        None
    }

    // ------------------------------------------------------------------
    // 冒险沙漏（M-09）
    // ------------------------------------------------------------------

    /// 沙漏结束：落状态，并把本轮练习完成情况写入空小结。
    pub fn finish_hourglass(&mut self) {
        self.hg_finished = true;
        self.hg_running = false;
        if self.hg_summary.trim().is_empty()
            && let Some(s) = &self.practice.finished
        {
            self.hg_summary = format!(
                "本轮练习完成 · 正确 {}/{} · 用时 {} 秒",
                s.correct, s.total, s.duration_seconds
            );
        }
    }

    /// 沙漏页当前任务文案：真实服务端下按实际练习状态显示（不冒充演示任务）。
    pub fn hourglass_task(&self) -> String {
        let mins = (self.hg_total / 60.0).round().max(0.0) as u32;
        if self.remote.is_ready() {
            if let Some(s) = &self.practice.finished {
                return format!(
                    "本轮练习完成 · 正确 {}/{} · 本轮 {mins} 分钟",
                    s.correct, s.total
                );
            }
            if self.practice.is_real() {
                let total = self.practice.total();
                let answered = self.practice.answers.len().min(total);
                return format!(
                    "真实练习 · 已答 {answered}/{total} · 本轮 {mins} 分钟 · 可回去继续刷题"
                );
            }
            return format!("本地专注计时 · 本轮 {mins} 分钟 · 未关联练习（去刷题可关联热身小练）");
        }
        demo::HOURGLASS_TASK.to_owned()
    }

    // ------------------------------------------------------------------
    // 问派蒙本地 AI（M-04）：仅内存配置 + 后台 AI 线程
    // ------------------------------------------------------------------

    /// 配置面板「保存并启用」：校验 → 仅内存保存 → 同步给 AI 线程。
    pub fn configure_ai(&mut self) -> bool {
        let cfg = match AiConfig::new(
            self.ai.base_url.clone(),
            self.ai.model.clone(),
            self.ai.api_key.clone(),
        ) {
            Ok(c) => c,
            Err(e) => {
                let msg = scrub_secret(&e.to_string(), &self.ai.api_key);
                self.toast.show(msg);
                return false;
            }
        };
        if !self.ensure_worker() {
            self.toast.show("AI 后台线程不可用");
            return false;
        }
        let sent = self.remote_handle.as_ref().is_some_and(|h| {
            h.send(remote::RemoteCommand::ConfigureAi {
                config: Some(cfg.clone()),
            })
        });
        if !sent {
            self.toast.show("AI 后台线程不可用");
            return false;
        }
        let changed = self.ai.notice_url.trim() != cfg.base_url();
        self.ai.base_url = cfg.base_url().to_owned();
        self.ai.model = cfg.model().to_owned();
        self.ai.configured = true;
        self.ai.busy = false;
        self.ai.last_error = None;
        self.ai.demo_fallback = false;
        self.ai.config_open = false;
        if changed {
            self.ai.notice_url = cfg.base_url().to_owned();
            self.ai.last_reply.clear();
            self.ai.reply_model.clear();
            self.toast.show(format!(
                "已启用 AI 接口 · 将向所填地址发送必要上下文（{}）",
                crate::ai::host_of(cfg.base_url())
            ));
        } else {
            self.toast.show("已保存 AI 配置（仅本次运行内存）");
        }
        true
    }

    /// 清空 AI 配置（仅内存 + AI 线程）→ 回到演示/降级态。
    pub fn clear_ai_config(&mut self) {
        self.ai.clear_config();
        if let Some(h) = self.remote_handle.as_ref() {
            let _ = h.send(remote::RemoteCommand::ConfigureAi { config: None });
        }
        self.toast.show("已清空 AI 配置 · 回到示例回答");
    }

    /// 构造随问题发送的上下文：已连接时只用真实节点/真实笔记（不把演示内容发给真实 AI）。
    pub fn ai_context(&self) -> (Option<String>, Option<String>) {
        let mut node_ctx = None;
        let mut note_ctx = None;
        if self.ai.ctx_node {
            if self.remote.is_ready() {
                if let Some(n) = self
                    .remote_nodes
                    .get(self.selected_star)
                    .or_else(|| self.remote_nodes.first())
                {
                    let mut parts = vec![format!("知识节点「{}」", n.name)];
                    if !n.concept.is_empty() {
                        parts.push(format!("概念：{}", n.concept));
                    }
                    if !n.formula.is_empty() {
                        parts.push(format!("公式：{}", n.formula));
                    }
                    if !n.applicable_conditions.is_empty() {
                        parts.push(format!("适用条件：{}", n.applicable_conditions));
                    }
                    node_ctx = Some(parts.join("\n"));
                }
            } else {
                let d = &demo::MOMENTUM_DETAIL;
                node_ctx = Some(format!(
                    "知识节点「{}」\n概念：{}\n公式：{}\n适用条件：{}",
                    d.title, d.concept, d.formula, d.conditions
                ));
            }
        }
        if self.ai.ctx_note {
            if self.remote.is_ready() {
                let node_id = self.current_remote_node_id();
                let notes: Vec<String> = self
                    .remote
                    .data
                    .as_ref()
                    .map(|d| {
                        d.notes
                            .iter()
                            .filter(|n| {
                                node_id.is_some()
                                    && n.get("node_id").and_then(Value::as_str)
                                        == node_id.as_deref()
                            })
                            .filter_map(|n| n.get("content").and_then(Value::as_str))
                            .map(|s| clip_chars(s.trim(), 160))
                            .filter(|s| !s.is_empty())
                            .take(2)
                            .collect()
                    })
                    .unwrap_or_default();
                if !notes.is_empty() {
                    note_ctx = Some(notes.join("\n---\n"));
                }
            } else {
                note_ctx = Some(clip_chars(demo::NOTE_1_BODY, 160));
            }
        }
        (node_ctx, note_ctx)
    }

    /// M-04 发送：已配置 → 真实 AI（后台线程，不阻塞 UI）；未配置 → 演示回答 + 引导配置。
    pub fn send_paimon(&mut self) {
        let q = self.paimon_input.trim().to_owned();
        if q.is_empty() {
            self.toast.show("先输入问题或选中一段文字");
            return;
        }
        if self.ai.busy {
            self.toast.show("正在等待回复…");
            return;
        }
        if !self.ai.configured {
            if !self.ai_connected {
                self.ai.config_open = true;
                self.toast
                    .show("未连接 AI · 先配置本地/云端 OpenAI 兼容接口");
            } else {
                self.paimon_input.clear();
                self.paimon_failed = false;
                self.ai.last_error = None;
                self.ai.demo_fallback = false;
                self.ai.last_question = q;
                self.ai.last_reply.clear();
                self.answer_anim.snap(0.0);
                self.answer_anim.set_target(1.0);
                self.toast.show("已发送（示例回答 · 未配置 AI 接口）");
            }
            return;
        }
        self.send_ai_question(&q);
    }

    fn send_ai_question(&mut self, question: &str) {
        let (node_ctx, note_ctx) = self.ai_context();
        let messages: Vec<AiMessage> =
            build_ai_messages(question, node_ctx.as_deref(), note_ctx.as_deref());
        self.paimon_input.clear();
        self.ai.busy = true;
        self.ai.last_question = question.to_owned();
        self.ai.last_reply.clear();
        self.ai.reply_model.clear();
        self.ai.last_error = None;
        self.ai.demo_fallback = false;
        self.paimon_failed = false;
        if !self.ensure_worker()
            || !self
                .remote_handle
                .as_ref()
                .is_some_and(|h| h.send(remote::RemoteCommand::AskAi { messages }))
        {
            self.ai.busy = false;
            self.ai.last_error = Some("AI 后台线程不可用".to_owned());
            self.toast.show("问派蒙：AI 后台线程不可用");
        }
    }

    /// 重试上一次失败的真实提问。
    pub fn retry_ai_question(&mut self) {
        let q = self.ai.last_question.trim().to_owned();
        if q.is_empty() {
            self.toast.show("还没有可重试的问题");
            return;
        }
        if self.ai.busy {
            return;
        }
        if !self.ai.configured {
            self.ai.config_open = true;
            self.toast.show("请先配置 AI 接口");
            return;
        }
        self.send_ai_question(&q);
    }

    /// 失败后改用演示回答（保留问题气泡，清掉错误提示）。
    pub fn use_demo_answer(&mut self) {
        if !self.ai_connected {
            self.ai.config_open = true;
            self.toast
                .show("未连接 AI · 先配置本地/云端 OpenAI 兼容接口");
            return;
        }
        self.ai.demo_fallback = true;
        self.ai.last_error = None;
        self.ai.last_reply.clear();
        self.answer_anim.snap(0.0);
        self.answer_anim.set_target(1.0);
        self.toast.show("已改用示例回答（示例数据）");
    }
}

#[cfg(test)]
mod tests {
    use std::thread;
    use std::time::{Duration, Instant};

    use super::*;
    use crate::test_support::{MockReply, MockServer, RecordedRequest};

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
        // 离线：不创建真实批阅会话，页面用演示数据。
        assert!(!st.grading.creating);
        assert!(!st.grading.is_real());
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
            sheets_loaded: false,
            practice_sessions: vec![],
            grading_sessions: vec![],
            questions: vec![serde_json::json!({
                "id": "q_1", "status": "approved",
                "stem": {"text": "示例题干：光滑水平面上 A 撞 B", "latex": [], "figure_refs": []}
            })],
            question_types: vec![],
            question_types_loaded: false,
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
        st.grading.real = true;
        st.grading.session_id = Some("gs_1".to_owned());
        st.practice.real = true;
        st.practice.session_id = Some("ps_1".to_owned());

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
        // 断开后真实批阅/练习运行态清零（页面回到演示数据）；AI 配置（默认未配置）不受影响。
        assert!(!st.grading.is_real());
        assert!(!st.practice.is_real());
        assert!(st.practice.finished.is_none());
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

    // ---- S3-V 遗留：空 nodes 时「最新为准」（与桌面端一致）----

    #[test]
    fn apply_remote_data_with_empty_nodes_drops_stale_real_nodes() {
        let mut st = connected_state(Some(sample_data()));
        assert_eq!(st.remote_nodes.len(), 1);
        assert_eq!(st.star_map.nodes.len(), 1);
        let demo_nodes = demo::star_map().nodes.len();

        let empty = RemoteData {
            nodes: vec![],
            edges: vec![],
            ..Default::default()
        };
        st.handle_remote_event(RemoteEvent::Data(empty));
        assert!(st.remote.is_ready());
        assert!(st.remote_nodes.is_empty(), "旧真实节点必须清掉");
        assert_eq!(st.star_map.nodes.len(), demo_nodes, "星图回到演示布局");
        assert_eq!(st.selected_star, 0);
        assert!(st.current_remote_node_id().is_none());
        assert!(st.remote.data.as_ref().is_some_and(|d| d.nodes.is_empty()));
        assert!(st.toast.text().contains("0 个知识节点"));
    }

    // ---- 真实批阅事件状态机 ----

    fn grading_detail(status: &str, score: Option<f64>, full: Option<f64>, judged: bool) -> Value {
        let (a1, a2, st) = if judged {
            (json!(2.0), json!(1.0), "hit")
        } else {
            (Value::Null, Value::Null, "pending")
        };
        json!({
            "id": "gs_1",
            "question_id": "q_1",
            "rubric_id": null,
            "asset_id": null,
            "recognized_text": "自编答卷文本",
            "status": status,
            "has_rubric": true,
            "score": score,
            "full_score": full,
            "summary": {"error_categories": [], "nonstandard_points": [], "suggested_solution": null, "comment": null},
            "echo_item_id": null,
            "writeback_at": null,
            "created_at": "2027-01-01T00:00:00Z",
            "updated_at": "2027-01-01T00:00:00Z",
            "finalized_at": null,
            "points": [
                {"id": "gp_1", "session_id": "gs_1", "point_id": "sp_1", "order": 1, "name": "写出动量守恒式",
                 "max_score": 2.0, "awarded_score": a1, "status": st,
                 "note": null, "basis": null, "updated_at": ""},
                {"id": "gp_2", "session_id": "gs_1", "point_id": "sp_2", "order": 2, "name": "标明正方向",
                 "max_score": 1.0, "awarded_score": a2, "status": st,
                 "note": null, "basis": null, "updated_at": ""}
            ]
        })
    }

    #[test]
    fn grading_session_events_drive_state_machine() {
        let mut st = connected_state(Some(sample_data()));
        assert!(!st.grading.is_real());
        st.grading.creating = true;
        st.handle_remote_event(RemoteEvent::GradingSession {
            detail: grading_detail("draft", None, Some(3.0), false),
        });
        assert!(st.grading.is_real());
        assert!(!st.grading.creating);
        assert!(st.grading.error.is_none());
        assert!(st.grading.has_rubric && st.has_rubric);
        assert_eq!(st.grading.session_id.as_deref(), Some("gs_1"));
        assert_eq!(st.grading.question_title, "示例题干：光滑水平面上 A 撞 B");
        assert_eq!(st.grading.points.len(), 2);
        assert_eq!(st.point_count(), 2);
        assert!(!st.all_resolved());
        assert_eq!(st.real_pending_count(), 2);
        assert_eq!(st.real_full(), 3.0);
        assert!(st.toast.text().contains("2 个采分点"));

        // 第 1 点：服务端判分结果（命中 2 分）。
        st.handle_remote_event(RemoteEvent::GradingPointUpdated {
            point: json!({"id": "gp_1", "point_id": "sp_1", "order": 1, "name": "写出动量守恒式",
                "max_score": 2.0, "awarded_score": 2.0, "status": "hit", "note": "满分", "basis": null, "updated_at": ""}),
        });
        assert_eq!(st.grading.points[0].status, "hit");
        assert_eq!(st.grading.points[0].awarded_score, Some(2.0));
        assert_eq!(st.grading.points[0].note, "满分");
        assert_eq!(st.real_earned(), 2.0);
        assert_eq!(st.real_pending(), 1.0);
        assert_eq!(st.real_hit_count(), 1);
        assert_eq!(st.real_pending_count(), 1);
        assert_eq!(st.real_miss_count(), 0);
        assert!(!st.all_resolved());

        // 第 2 点：未命中（0 分）。
        st.handle_remote_event(RemoteEvent::GradingPointUpdated {
            point: json!({"id": "gp_2", "point_id": "sp_2", "order": 2, "name": "标明正方向",
                "max_score": 1.0, "awarded_score": 0.0, "status": "miss", "note": null, "basis": null, "updated_at": ""}),
        });
        assert!(st.all_resolved());
        assert_eq!(st.real_miss_count(), 1);
        assert_eq!(st.real_earned(), 2.0);

        // 定稿（修复第 2 点后 mock 返回满分汇总）。
        st.goto(Screen::PointDetail);
        st.handle_remote_event(RemoteEvent::GradingFinalized {
            detail: grading_detail("finalized", Some(3.0), Some(3.0), true),
        });
        assert!(st.grading.is_finalized());
        assert!(!st.grading.finalizing);
        assert_eq!(st.grading.score, Some(3.0));
        assert!(st.toast.text().contains("阅笺已定稿 · 得分 3/3"));
        assert_eq!(st.screen, Screen::Overview);

        // 写回回响。
        st.handle_remote_event(RemoteEvent::GradingWriteback {
            result: json!({"session_id": "gs_1", "echo_item_id": "ei_2", "created": true,
                "already_written": false, "echo_item": {"id": "ei_2"}}),
        });
        assert!(!st.grading.writeback_pending);
        assert_eq!(st.grading.echo_item_id.as_deref(), Some("ei_2"));
        assert!(st.echo_saved);
        assert!(st.toast.text().contains("已写回回响"));

        // 写回幂等命中：文案为「已在回响」。
        st.handle_remote_event(RemoteEvent::GradingWriteback {
            result: json!({"session_id": "gs_1", "echo_item_id": "ei_2", "created": false,
                "already_written": true, "echo_item": {"id": "ei_2"}}),
        });
        assert!(st.toast.text().contains("已在回响"));
    }

    #[test]
    fn grading_errors_do_not_break_connection_or_demo_fallback() {
        let mut st = connected_state(Some(sample_data()));
        st.grading.creating = true;
        st.handle_remote_event(RemoteEvent::GradingError(
            "服务端错误 HTTP 409 [GRADING_FINALIZED]: x".to_owned(),
        ));
        assert!(st.remote.is_ready(), "单次批阅失败不能断开连接状态");
        assert!(!st.grading.creating);
        assert!(!st.grading.is_real());
        assert_eq!(
            st.grading.error.as_deref(),
            Some("服务端错误 HTTP 409 [GRADING_FINALIZED]: x")
        );
        assert!(st.toast.text().contains("批阅："));
        // 演示数据照常可用（不依赖真实批阅）。
        assert_eq!(st.earned_score(), 4);
        assert_eq!(st.point_count(), demo::GRADING_POINTS.len());

        // 未连接时收到的批阅事件被忽略（不会凭空造出真实数据）。
        let mut offline = AppState::new();
        offline.handle_remote_event(RemoteEvent::GradingSession {
            detail: grading_detail("draft", None, Some(3.0), false),
        });
        assert!(!offline.grading.is_real());
        offline.handle_remote_event(RemoteEvent::GradingError("x".to_owned()));
        assert!(offline.grading.error.is_none());
    }

    // ---- 真实练习事件状态机 ----

    fn practice_detail_json() -> Value {
        json!({
            "id": "ps_1",
            "mode": "warmup",
            "title": "热身小练",
            "question_ids": ["q_1", "q_2"],
            "status": "active",
            "created_at": "2027-01-01T00:00:00Z",
            "finished_at": null,
            "questions": [
                {"id": "q_1", "subject": "physics", "question_form": "choice",
                 "stem": {"text": "自编题干一", "latex": [], "figure_refs": []},
                 "options": [{"key": "A", "content": "选项甲"}, {"key": "B", "content": "选项乙"}],
                 "difficulty": "easy", "knowledge_points": [], "question_types": [], "status": "approved"},
                {"id": "q_2", "subject": "physics", "question_form": "solution",
                 "stem": {"text": "自编题干二", "latex": [], "figure_refs": []},
                 "options": [], "difficulty": "medium", "knowledge_points": [], "question_types": [], "status": "approved"}
            ],
            "answers": []
        })
    }

    #[test]
    fn practice_session_events_drive_state_machine() {
        let mut st = connected_state(Some(sample_data()));
        st.practice.loading = true;
        st.handle_remote_event(RemoteEvent::PracticeSession {
            detail: practice_detail_json(),
        });
        assert!(st.practice.is_real());
        assert!(!st.practice.loading);
        assert_eq!(st.practice.title, "热身小练");
        assert_eq!(st.practice.total(), 2);
        assert_eq!(st.practice.index, 0);
        assert!(st.toast.text().contains("已载入练习 · 2 题"));

        // 第 1 题（选择题）：选 A → 下一题时提交（乐观记录）并切到第 2 题。
        st.quiz_choice = Some(0);
        st.practice_next();
        assert_eq!(st.practice.index, 1);
        assert_eq!(
            st.practice.answer_of("q_1").map(|a| a.answer.clone()),
            Some(json!("A"))
        );
        assert_eq!(
            st.practice.answer_of("q_1").and_then(|a| a.is_correct),
            None
        );
        assert!(!st.quiz_confirm);
        // 服务端自动判分回来：覆盖 is_correct。
        st.handle_remote_event(RemoteEvent::PracticeAnswer {
            result: json!({"id": "pa_1", "session_id": "ps_1", "question_id": "q_1", "answer": "A",
                "is_correct": true, "submitted_at": "", "order": 1}),
        });
        assert_eq!(
            st.practice.answer_of("q_1").and_then(|a| a.is_correct),
            Some(true)
        );

        // 回上一题：恢复选择态；再下一题回到第 2 题（答案未变，不产生新记录）。
        st.practice_prev();
        assert_eq!(st.practice.index, 0);
        assert_eq!(st.quiz_choice, Some(0));
        st.quiz_choice = Some(0);
        st.practice_next();
        assert_eq!(st.practice.index, 1);
        assert!(st.quiz_choice.is_none());
        assert_eq!(st.practice.answers.len(), 1);

        // 第 2 题（主观题）：写草稿 → 下一题（最后一题）→ 弹交卷确认并提交草稿。
        st.quiz_draft = "自编作答：先写动量守恒式".to_owned();
        st.practice_next();
        assert!(st.quiz_confirm);
        assert_eq!(
            st.practice.answer_of("q_2").map(|a| a.answer.clone()),
            Some(json!("自编作答：先写动量守恒式"))
        );

        // 交卷汇总到达。
        st.handle_remote_event(RemoteEvent::PracticeFinished {
            summary: json!({"session_id": "ps_1", "status": "finished", "total": 2, "answered": 2,
                "correct": 1, "wrong": 0, "pending": 1, "unanswered": 0, "score": 1.0,
                "max_score": 2.0, "accuracy": 0.5, "started_at": "", "finished_at": "",
                "duration_seconds": 30}),
            session: json!({"id": "ps_1", "questions": [], "answers": []}),
        });
        assert!(!st.practice.finishing);
        let s = st.practice.finished.clone().expect("finished summary");
        assert_eq!(s.total, 2);
        assert_eq!(s.correct, 1);
        assert_eq!(s.pending, 1);
        assert_eq!(s.score, 1.0);
        assert!(st.practice.session_id.is_none());
        assert!(!st.practice.is_real());
        assert_eq!(st.practice.total(), 2, "题目保留用于结果页");
        assert!(st.toast.text().contains("已交卷 · 正确 1/2"));
        assert!(st.practice_result_line().unwrap().contains("本轮练习完成"));
    }

    #[test]
    fn practice_error_degrades_to_demo_without_breaking_connection() {
        let mut st = connected_state(Some(sample_data()));
        st.practice.loading = true;
        st.handle_remote_event(RemoteEvent::PracticeError(
            "服务端错误 HTTP 409 [PRACTICE_INSUFFICIENT_QUESTIONS]: Not enough approved questions"
                .to_owned(),
        ));
        assert!(st.remote.is_ready());
        assert!(!st.practice.loading);
        assert!(!st.practice.is_real());
        assert!(st.practice.questions.is_empty());
        assert!(
            st.practice
                .error
                .as_deref()
                .is_some_and(|e| e.contains("PRACTICE_INSUFFICIENT_QUESTIONS"))
        );
        assert!(st.toast.text().contains("已用示例题"));
        // 演示题仍可用（默认题库/选择项未被清掉）。
        assert_eq!(st.quiz_index, 3);
        assert_eq!(st.point_count(), demo::GRADING_POINTS.len());
    }

    #[test]
    fn enter_focus_offline_keeps_demo_quiz() {
        let mut st = AppState::new();
        st.goto(Screen::Focus);
        assert!(!st.practice.loading);
        assert!(!st.practice.is_real());
        assert!(st.practice.error.is_none());
        assert_eq!(st.quiz_index, 3);
        assert_eq!(st.quiz_choice, Some(1));
    }

    #[test]
    fn hourglass_feedback_links_practice_result() {
        let st = AppState::new();
        // 离线：沿用演示任务文案。
        assert_eq!(st.hourglass_task(), demo::HOURGLASS_TASK);
        assert!(st.practice_result_line().is_none());

        let mut st = connected_state(Some(sample_data()));
        st.practice.finished = Some(RemotePracticeSummary {
            status: "finished".to_owned(),
            total: 5,
            answered: 5,
            correct: 4,
            wrong: 1,
            pending: 0,
            unanswered: 0,
            score: 4.0,
            max_score: 5.0,
            accuracy: Some(0.8),
            duration_seconds: 95,
        });
        assert!(st.hourglass_task().contains("本轮练习完成 · 正确 4/5"));
        assert!(st.hourglass_task().contains("本轮 25 分钟"));
        assert!(st.practice_result_line().unwrap().contains("正确 4/5"));
        st.goto(Screen::Hourglass);
        st.hg_left = 0.0;
        st.finish_hourglass();
        assert!(st.hg_finished && !st.hg_running);
        assert!(
            st.hg_summary
                .contains("本轮练习完成 · 正确 4/5 · 用时 95 秒")
        );
        // 用户已经写了小结时不覆盖。
        let mut st2 = connected_state(Some(sample_data()));
        st2.practice.finished = st.practice.finished.clone();
        st2.hg_summary = "自己写的小结".to_owned();
        st2.finish_hourglass();
        assert_eq!(st2.hg_summary, "自己写的小结");
    }

    // ---- 问派蒙本地 AI 状态机 ----

    #[test]
    fn paimon_unconfigured_uses_demo_and_guides_config() {
        let mut st = AppState::new();
        // 默认不预置 provider/密钥/地址。
        assert!(!st.ai.configured);
        assert!(st.ai.base_url.is_empty());
        assert!(st.ai.model.is_empty());
        assert!(st.ai.api_key.is_empty());

        st.paimon_input = "问题一".to_owned();
        st.send_paimon();
        assert!(st.paimon_input.is_empty(), "演示发送后清空输入");
        assert_eq!(st.ai.last_question, "问题一");
        assert!(st.ai.last_reply.is_empty());
        assert!(!st.ai.busy);
        assert!(st.toast.text().contains("示例回答"));

        // 设置页关闭「演示回答」且未配置 → 不假装发送，直接打开配置面板并提示。
        st.ai_connected = false;
        st.paimon_input = "问题二".to_owned();
        st.send_paimon();
        assert!(st.ai.config_open);
        assert_eq!(st.ai.last_question, "问题一");
        assert!(st.toast.text().contains("未连接 AI"));
    }

    #[test]
    fn ai_config_validation_notice_and_clear() {
        let mut st = AppState::new();
        // 空地址 → 校验失败，不开启配置。
        assert!(!st.configure_ai());
        assert!(!st.ai.configured);
        assert!(st.remote_handle.is_none());
        // 非 http(s) → 失败。
        st.ai.base_url = "ftp://bad".to_owned();
        st.ai.model = "demo-model".to_owned();
        assert!(!st.configure_ai());
        assert!(!st.ai.configured);
        // 缺模型 → 失败。
        st.ai.base_url = "http://127.0.0.1:9/v1".to_owned();
        st.ai.model = "   ".to_owned();
        assert!(!st.configure_ai());
        assert!(!st.ai.configured);
        // 合法配置 → 只发给内存里的 AI 线程（不联网）。
        st.ai.model = "demo-model".to_owned();
        st.ai.api_key = "sk-test-secret-key-0001".to_owned();
        assert!(st.configure_ai());
        assert!(st.ai.configured);
        assert!(!st.ai.config_open);
        assert!(st.ai.notice_url.contains("127.0.0.1:9"));
        assert!(
            st.toast.text().contains("将向所填地址发送必要上下文"),
            "{}",
            st.toast.text()
        );
        // 首次/切换地址时提示出网；同地址再次保存不重复提示。
        assert!(st.ai.notice_text().contains("将向所填地址发送必要上下文"));
        assert!(st.ai.short_notice().unwrap().contains("127.0.0.1:9"));
        assert!(st.configure_ai());
        assert!(st.toast.text().contains("仅本次运行内存"));
        // Debug 不泄露密钥。
        let shown = format!("{:?}", st.ai);
        assert!(!shown.contains("sk-test-secret-key-0001"), "{shown}");
        assert!(shown.contains("<redacted>"), "{shown}");
        // 清空 → 未配置、字段清空，但 AI 线程仍在（离线也可重新配置）。
        st.clear_ai_config();
        assert!(!st.ai.configured);
        assert!(st.ai.base_url.is_empty());
        assert!(st.ai.api_key.is_empty());
        assert!(st.remote_handle.is_some());

        // 边界：保存有效配置后把输入框改成非法值（未保存），再断开连接重建 AI 线程 →
        // 不重放非法配置，界面回到未配置并提示重新保存。
        st.ai.base_url = "http://127.0.0.1:9/v1".to_owned();
        st.ai.model = "demo-model".to_owned();
        st.ai.api_key = "sk-test-secret-key-0001".to_owned();
        assert!(st.configure_ai());
        st.ai.base_url = "ftp://changed-but-not-saved".to_owned();
        st.disconnect_remote();
        assert!(!st.ai.configured);
        assert!(
            st.ai
                .last_error
                .as_deref()
                .is_some_and(|e| e.contains("AI 配置无效"))
        );
    }

    #[test]
    fn ai_events_update_reply_and_scrub_secret() {
        let mut st = AppState::new();
        let secret = "sk-super-secret-key-abcdef123456";
        st.ai.api_key = secret.to_owned();
        st.ai.configured = true;
        st.ai.busy = true;
        // AI 错误不依赖服务端连接，且会把回显的密钥原文擦掉。
        st.handle_remote_event(RemoteEvent::AiError(format!(
            "服务端错误 HTTP 401 [invalid_api_key]: Incorrect API key provided: {secret}"
        )));
        assert!(!st.ai.busy);
        assert!(!st.ai.demo_fallback);
        let err = st.ai.last_error.clone().expect("ai error");
        assert!(!err.contains(secret), "{err}");
        assert!(err.contains("<redacted>"), "{err}");
        assert!(err.contains("HTTP 401"), "{err}");
        assert!(!st.toast.text().contains(secret));
        // 失败后可选演示降级。
        st.use_demo_answer();
        assert!(st.ai.demo_fallback);
        assert!(st.ai.last_error.is_none());

        // 重试成功。
        st.ai.busy = true;
        st.handle_remote_event(RemoteEvent::AiReply {
            text: "先写动量守恒式，再代入数值。".to_owned(),
            model: "demo-model".to_owned(),
        });
        assert!(!st.ai.busy);
        assert_eq!(st.ai.last_reply, "先写动量守恒式，再代入数值。");
        assert_eq!(st.ai.reply_model, "demo-model");
        assert!(st.ai.last_error.is_none());
        assert!(!st.ai.demo_fallback);
        assert!(st.answer_anim.is_animating());
    }

    #[test]
    fn ai_context_uses_only_real_data_when_connected() {
        // 离线：上下文来自自编演示数据。
        let st = AppState::new();
        let (node, note) = st.ai_context();
        assert!(node.unwrap().contains("动量守恒"));
        assert!(note.unwrap().contains("先选系统"));

        // 已连接：上下文只用真实节点 / 真实笔记；不混入演示文本。
        let mut st = connected_state(Some(sample_data()));
        st.remote_nodes[0].concept = "真实概念".to_owned();
        st.remote_nodes[0].formula = "p1+p2=p1'+p2'".to_owned();
        let (node, note) = st.ai_context();
        let node = node.expect("real node context");
        assert!(node.contains("动量守恒定律"));
        assert!(node.contains("真实概念"));
        assert!(!node.contains("先选系统"));
        assert!(note.is_none(), "真实节点下没有笔记 → 不带演示笔记");

        // 关联到当前节点的真实笔记会进入上下文；其他节点的不会。
        if let Some(d) = st.remote.data.as_mut() {
            d.notes = vec![
                json!({"id": "ns_1", "node_id": "kn_a", "content": "真实笔记甲"}),
                json!({"id": "ns_2", "node_id": "kn_other", "content": "别的节点笔记"}),
            ];
        }
        let (_, note) = st.ai_context();
        let note = note.expect("real note context");
        assert!(note.contains("真实笔记甲"));
        assert!(!note.contains("别的节点笔记"));

        // 关闭上下文开关后不发送上下文。
        st.ai.ctx_node = false;
        st.ai.ctx_note = false;
        let (node, note) = st.ai_context();
        assert!(node.is_none() && note.is_none());
    }

    // ---- 端到端：本地 mock 服务器 + 真实后台线程 + AppState ----

    fn api_error(status: u16, code: &str) -> MockReply {
        MockReply::json(
            status,
            json!({"error": {"code": code, "message": "mock error", "details": {}}}),
        )
    }

    fn mock_api(req: &RecordedRequest) -> MockReply {
        let path = req.path.as_str();
        let method = req.method.as_str();
        match (method, path) {
            ("POST", "/api/v1/auth/login") => MockReply::json(
                200,
                json!({
                    "token": "tok-e2e-secret",
                    "token_type": "bearer",
                    "expires_at": "2027-12-31T00:00:00Z",
                    "user": {"id": "usr_1", "username": "demo_user", "role": "admin",
                             "display_name": null, "created_at": "2027-01-01T00:00:00Z"}
                }),
            ),
            ("POST", "/api/v1/auth/logout") => MockReply::empty(204),
            ("GET", "/api/v1/knowledge-nodes") | ("GET", "/api/v1/knowledge-edges") => {
                MockReply::json(200, json!({"items": [], "next_cursor": null}))
            }
            ("GET", "/api/v1/notes") => MockReply::json(
                200,
                json!({"items": [{"id": "ns_1", "node_id": null, "title": null, "content": "旧内容",
                    "source": "manual", "status": "draft", "version": 1,
                    "created_at": "2027-01-01T00:00:00Z", "updated_at": "2027-01-01T00:00:00Z"}],
                    "next_cursor": null}),
            ),
            ("PATCH", "/api/v1/notes/ns_1") => MockReply::json(
                200,
                json!({"id": "ns_1", "node_id": null, "title": null, "content": "新内容",
                    "source": "manual", "status": "draft", "version": 2,
                    "created_at": "2027-01-01T00:00:00Z", "updated_at": "2027-01-01T00:01:00Z"}),
            ),
            ("DELETE", "/api/v1/notes/ns_1") => MockReply::empty(204),
            ("GET", "/api/v1/echo/summary") => MockReply::json(
                200,
                json!({"total": 1, "active": 1, "to_redo": 1, "pending": 1, "doing": 0,
                    "mastered": 0, "dropped": 0, "by_stage": {"1": 1}, "by_status": {"pending": 1}}),
            ),
            ("GET", "/api/v1/echo/items") => MockReply::json(
                200,
                json!({"items": [{"id": "ei_1", "question_id": "q_1", "source": "manual", "stage": 1,
                    "status": "pending", "reason": null, "created_at": "", "updated_at": ""}],
                    "next_cursor": null}),
            ),
            ("GET", "/api/v1/new-question-types") | ("GET", "/api/v1/selection-sheets") => {
                MockReply::json(200, json!({"items": [], "next_cursor": null}))
            }
            ("GET", "/api/v1/questions") => MockReply::json(
                200,
                json!({"items": [{"id": "q_1", "subject": "physics", "question_form": "choice",
                    "status": "approved", "stem": {"text": "示例题干：光滑水平面上 A 撞 B", "latex": [], "figure_refs": []}}],
                    "next_cursor": null}),
            ),
            ("POST", "/api/v1/practice/sessions") => MockReply::json(
                201,
                json!({"id": "ps_1", "mode": "warmup", "title": "热身小练", "question_ids": ["q_1"],
                    "status": "active", "created_at": "", "finished_at": null}),
            ),
            ("GET", "/api/v1/practice/sessions/ps_1") => MockReply::json(
                200,
                json!({"id": "ps_1", "mode": "warmup", "title": "热身小练", "question_ids": ["q_1"],
                    "status": "active", "created_at": "", "finished_at": null,
                    "questions": [{"id": "q_1", "subject": "physics", "question_form": "choice",
                        "stem": {"text": "示例题干一", "latex": [], "figure_refs": []},
                        "options": [{"key": "A", "content": "选项甲"}, {"key": "B", "content": "选项乙"}],
                        "difficulty": "easy", "knowledge_points": [], "question_types": [], "status": "approved"}],
                    "answers": []}),
            ),
            ("POST", "/api/v1/practice/sessions/ps_1/answers") => MockReply::json(
                200,
                json!({"id": "pa_1", "session_id": "ps_1", "question_id": "q_1", "answer": "A",
                    "is_correct": true, "submitted_at": "", "order": 1}),
            ),
            ("POST", "/api/v1/practice/sessions/ps_1/finish") => MockReply::json(
                200,
                json!({
                    "summary": {"session_id": "ps_1", "status": "finished", "total": 1,
                        "answered": 1, "correct": 1, "wrong": 0, "pending": 0, "unanswered": 0,
                        "score": 1.0, "max_score": 1.0, "accuracy": 1.0,
                        "started_at": "", "finished_at": "", "duration_seconds": 12},
                    "session": {"id": "ps_1", "mode": "warmup", "title": "热身小练",
                        "question_ids": ["q_1"], "status": "finished",
                        "created_at": "", "finished_at": "",
                        "questions": [], "answers": []}
                }),
            ),
            ("POST", "/api/v1/grading/sessions") => {
                MockReply::json(201, grading_detail("draft", None, Some(3.0), false))
            }
            ("GET", "/api/v1/grading/sessions/gs_1") => {
                MockReply::json(200, grading_detail("draft", None, Some(3.0), true))
            }
            ("POST", "/api/v1/grading/sessions/gs_1/points/sp_1") => MockReply::json(
                200,
                json!({"id": "gp_1", "session_id": "gs_1", "point_id": "sp_1", "order": 1,
                    "name": "写出动量守恒式", "max_score": 2.0, "awarded_score": 2.0,
                    "status": "hit", "note": "满分", "basis": null, "updated_at": ""}),
            ),
            ("POST", "/api/v1/grading/sessions/gs_1/points/sp_2") => MockReply::json(
                200,
                json!({"id": "gp_2", "session_id": "gs_1", "point_id": "sp_2", "order": 2,
                    "name": "标明正方向", "max_score": 1.0, "awarded_score": 1.0,
                    "status": "hit", "note": null, "basis": null, "updated_at": ""}),
            ),
            ("PATCH", "/api/v1/grading/sessions/gs_1") => MockReply::json(
                200,
                json!({"id": "gs_1", "question_id": "q_1", "rubric_id": null, "asset_id": null,
                    "recognized_text": "自编答卷文本", "status": "draft", "has_rubric": true,
                    "score": null, "full_score": 3.0,
                    "summary": {"error_categories": ["概念不清"], "nonstandard_points": [],
                        "suggested_solution": null, "comment": null},
                    "echo_item_id": null, "writeback_at": null,
                    "created_at": "", "updated_at": "", "finalized_at": null}),
            ),
            ("POST", "/api/v1/grading/sessions/gs_1/finalize") => {
                MockReply::json(200, grading_detail("finalized", Some(3.0), Some(3.0), true))
            }
            ("POST", "/api/v1/grading/sessions/gs_1/writeback") => MockReply::json(
                200,
                json!({"session_id": "gs_1", "echo_item_id": "ei_2", "created": true,
                    "already_written": false, "echo_item": {"id": "ei_2", "question_id": "q_1"}}),
            ),
            ("POST", "/api/v1/echo/items/ei_1/advance") => MockReply::json(
                200,
                json!({"id": "ei_1", "question_id": "q_1", "source": "manual", "stage": 2,
                    "status": "doing", "reason": null, "created_at": "", "updated_at": ""}),
            ),
            ("POST", "/v1/chat/completions") => MockReply::json(
                200,
                json!({"model": "demo-model",
                    "choices": [{"message": {"role": "assistant", "content": "先写动量守恒式，再代入数值。"}}]}),
            ),
            ("POST", "/v1/error/chat/completions") => api_error(401, "invalid_api_key"),
            _ => api_error(404, "NOT_FOUND"),
        }
    }

    fn wait_state<F: Fn(&AppState) -> bool>(st: &mut AppState, pred: F) -> bool {
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            st.poll_remote();
            if pred(st) {
                return true;
            }
            if Instant::now() >= deadline {
                return false;
            }
            thread::sleep(Duration::from_millis(5));
        }
    }

    /// 轮询直到 mock 服务器记录到指定请求（同时消费 state 事件）。
    fn wait_request(server: &MockServer, st: &mut AppState, method: &str, path: &str) -> bool {
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            st.poll_remote();
            if server
                .requests()
                .iter()
                .any(|r| r.method == method && r.path == path)
            {
                return true;
            }
            if Instant::now() >= deadline {
                return false;
            }
            thread::sleep(Duration::from_millis(5));
        }
    }

    #[test]
    fn end_to_end_with_mock_server_covers_connect_practice_grading_and_ai() {
        let server = MockServer::start(mock_api);
        let mut st = AppState::new();
        st.remote.base_url = server.base_url.clone();
        st.remote.username = "demo_user".to_owned();
        st.remote.password = "demo-pass-123".to_owned();
        st.connect_remote();
        assert!(st.remote.is_connecting());
        assert!(
            wait_state(&mut st, |s| s.remote.is_ready()),
            "connect + fetch_all 应完成"
        );
        let data = st.remote.data.clone().expect("data");
        assert_eq!(data.questions.len(), 1);
        assert_eq!(data.notes.len(), 1);
        assert!(data.nodes.is_empty());
        assert_eq!(st.remote_nodes.len(), 0);
        assert_eq!(st.star_map.nodes.len(), demo::star_map().nodes.len());
        assert!(st.remote.password.is_empty(), "连接成功后内存口令清空");

        // ---- M-08 真实刷题：创建 → 作答 → 交卷 ----
        st.goto(Screen::Focus);
        assert!(st.practice.loading);
        assert!(
            wait_state(&mut st, |s| s.practice.is_real() && !s.practice.loading),
            "practice 会话应载入"
        );
        assert_eq!(st.practice.total(), 1);
        st.quiz_choice = Some(0);
        st.practice_next();
        assert!(st.quiz_confirm, "最后一题后弹交卷确认");
        assert!(
            wait_state(&mut st, |s| {
                s.practice.answer_of("q_1").and_then(|a| a.is_correct) == Some(true)
            }),
            "服务端自动判分应回来"
        );
        st.practice_finish();
        assert!(st.practice.finishing);
        assert!(
            wait_state(&mut st, |s| s.practice.finished.is_some()),
            "交卷汇总应到达"
        );
        let sum = st.practice.finished.clone().expect("summary");
        assert_eq!(sum.total, 1);
        assert_eq!(sum.correct, 1);
        assert_eq!(sum.duration_seconds, 12);

        // ---- M-09 沙漏关联本轮练习完成 ----
        st.goto(Screen::Hourglass);
        assert!(st.hourglass_task().contains("本轮练习完成 · 正确 1/1"));
        st.hg_left = 0.0;
        st.tick(0.016);
        assert!(st.hg_finished);
        assert!(st.hg_summary.contains("本轮练习完成 · 正确 1/1"));

        // ---- M-05～M-07 真实批阅：创建 → 判点 → 勾错因 → 定稿 → 写回 ----
        st.start_real_grading();
        assert!(st.grading.creating);
        assert!(
            wait_state(&mut st, |s| s.grading.is_real() && !s.grading.creating),
            "grading 会话应创建"
        );
        assert!(st.has_rubric);
        assert_eq!(st.grading.points.len(), 2);
        assert_eq!(st.grading.question_id.as_deref(), Some("q_1"));
        assert_eq!(st.grading.question_title, "示例题干：光滑水平面上 A 撞 B");
        assert!(!st.all_resolved());

        st.goto(Screen::PointDetail);
        st.judge_grading_point(0, 2.0, Some("满分".to_owned()));
        assert_eq!(st.grading.points[0].status, "hit", "乐观更新");
        assert!(
            wait_state(&mut st, |s| {
                s.grading.points[0].note == "满分" && s.grading.error.is_none()
            }),
            "判点响应应回来并覆盖本地"
        );
        st.judge_grading_point(1, 1.0, None);
        assert!(wait_state(&mut st, |s| s.all_resolved() && s.grading.error.is_none()));
        assert_eq!(st.real_earned(), 3.0);
        assert_eq!(st.real_hit_count(), 2);
        st.toggle_grading_tag("概念不清");
        st.finalize_grading();
        assert!(st.grading.finalizing);
        assert!(
            wait_state(&mut st, |s| s.grading.is_finalized()
                && !s.grading.finalizing),
            "定稿应完成（先 PATCH 摘要再 finalize）"
        );
        assert_eq!(st.grading.score, Some(3.0));
        assert_eq!(st.grading.full_score, Some(3.0));
        assert_eq!(st.screen, Screen::Overview, "定稿后回总览");
        // 写回回响（已定稿 → grading_writeback）。
        st.save_grading_to_echo();
        assert!(st.grading.writeback_pending);
        assert!(
            wait_state(&mut st, |s| {
                s.grading.echo_item_id.as_deref() == Some("ei_2") && s.echo_saved
            }),
            "写回应成功"
        );
        // 已写回后再点不会重复发命令。
        st.save_grading_to_echo();
        assert!(st.toast.text().contains("已在回响"));

        // ---- 回响推进一阶 ----
        st.advance_echo_item("ei_1".to_owned());
        assert!(
            wait_request(&server, &mut st, "POST", "/api/v1/echo/items/ei_1/advance"),
            "EchoAdvance 应成功"
        );
        // 让后续的 Echo 刷新事件到达并被处理（toast 可能被「回响已刷新」覆盖）。
        thread::sleep(Duration::from_millis(80));
        st.poll_remote();

        // ---- 笔记更新 / 删除 ----
        assert!(st.update_remote_note("ns_1".to_owned(), "新内容".to_owned()));
        assert!(
            wait_request(&server, &mut st, "PATCH", "/api/v1/notes/ns_1"),
            "UpdateNote 应成功"
        );
        thread::sleep(Duration::from_millis(80));
        st.poll_remote();
        st.delete_remote_note("ns_1".to_owned());
        assert!(
            wait_request(&server, &mut st, "DELETE", "/api/v1/notes/ns_1"),
            "DeleteNote 应成功"
        );
        thread::sleep(Duration::from_millis(80));
        st.poll_remote();

        // ---- M-04 问派蒙：内存配置 → 真实本地 AI 调用 → 回复 ----
        st.ai.base_url = format!("{}/v1", server.base_url);
        st.ai.model = "demo-model".to_owned();
        st.ai.api_key = "sk-test-secret-key-0001".to_owned();
        assert!(st.configure_ai());
        assert!(st.ai.configured);
        st.paimon_input = "这里为什么不能直接用动能定理？".to_owned();
        st.send_paimon();
        assert!(st.ai.busy, "发送后进入等待（后台线程，不阻塞 UI）");
        assert!(
            wait_state(&mut st, |s| !s.ai.busy && !s.ai.last_reply.is_empty()),
            "AI 回复应到达"
        );
        assert!(st.ai.last_reply.contains("先写动量守恒式"));
        assert_eq!(st.ai.reply_model, "demo-model");
        assert!(st.ai.last_error.is_none());
        assert_eq!(st.ai.last_question, "这里为什么不能直接用动能定理？");
        assert!(!st.ai.busy);

        // ---- 请求记录断言（脱敏：不打印密钥原文）----
        let reqs = server.requests();
        let has =
            |method: &str, path: &str| reqs.iter().any(|r| r.method == method && r.path == path);
        assert!(has("POST", "/api/v1/practice/sessions"));
        assert!(has("GET", "/api/v1/practice/sessions/ps_1"));
        assert!(has("POST", "/api/v1/practice/sessions/ps_1/answers"));
        assert!(has("POST", "/api/v1/practice/sessions/ps_1/finish"));
        assert!(has("POST", "/api/v1/grading/sessions"));
        assert!(has("POST", "/api/v1/grading/sessions/gs_1/points/sp_1"));
        assert!(has("PATCH", "/api/v1/grading/sessions/gs_1"));
        assert!(has("POST", "/api/v1/grading/sessions/gs_1/finalize"));
        assert!(has("POST", "/api/v1/grading/sessions/gs_1/writeback"));
        assert!(has("POST", "/api/v1/echo/items/ei_1/advance"));
        assert!(has("PATCH", "/api/v1/notes/ns_1"));
        assert!(has("DELETE", "/api/v1/notes/ns_1"));
        assert!(has("POST", "/v1/chat/completions"));

        // 业务请求都带 Bearer 会话令牌；登录请求不带。
        for r in reqs.iter().filter(|r| r.path.starts_with("/api/v1/")) {
            if r.path == "/api/v1/auth/login" {
                assert!(r.header("authorization").is_none());
            } else {
                assert_eq!(
                    r.header("authorization"),
                    Some("Bearer tok-e2e-secret"),
                    "{}",
                    r.path
                );
            }
        }
        // 练习/批阅请求体符合服务端 schema。
        let create_practice = reqs
            .iter()
            .find(|r| r.path == "/api/v1/practice/sessions")
            .expect("practice create");
        assert_eq!(
            create_practice.json_body(),
            json!({"mode": "warmup", "count": 5})
        );
        let answer_req = reqs
            .iter()
            .find(|r| r.path == "/api/v1/practice/sessions/ps_1/answers")
            .expect("answer");
        assert_eq!(
            answer_req.json_body(),
            json!({"question_id": "q_1", "answer": "A"})
        );
        let finish_req = reqs
            .iter()
            .find(|r| r.path == "/api/v1/practice/sessions/ps_1/finish")
            .expect("finish");
        assert_eq!(finish_req.json_body(), json!({"echo_wrong": false}));
        let create_grading = reqs
            .iter()
            .find(|r| r.path == "/api/v1/grading/sessions")
            .expect("grading create");
        let gbody = create_grading.json_body();
        assert_eq!(gbody["question_id"], "q_1");
        assert!(
            gbody["recognized_text"]
                .as_str()
                .is_some_and(|s| !s.is_empty())
        );
        let judge_1 = reqs
            .iter()
            .find(|r| r.path == "/api/v1/grading/sessions/gs_1/points/sp_1")
            .expect("judge gp_1");
        assert_eq!(
            judge_1.json_body(),
            json!({"status": "hit", "awarded_score": 2.0, "note": "满分"})
        );
        let judge_2 = reqs
            .iter()
            .find(|r| r.path == "/api/v1/grading/sessions/gs_1/points/sp_2")
            .expect("judge gp_2");
        assert_eq!(
            judge_2.json_body(),
            json!({"status": "hit", "awarded_score": 1.0})
        );
        let patch_grading = reqs
            .iter()
            .find(|r| r.method == "PATCH" && r.path == "/api/v1/grading/sessions/gs_1")
            .expect("summary patch");
        assert_eq!(
            patch_grading.json_body()["summary"]["error_categories"],
            json!(["概念不清"])
        );
        let writeback = reqs
            .iter()
            .find(|r| r.path == "/api/v1/grading/sessions/gs_1/writeback")
            .expect("writeback");
        assert_eq!(writeback.json_body(), json!({"reason": "概念不清"}));
        let patch_note = reqs
            .iter()
            .find(|r| r.method == "PATCH" && r.path == "/api/v1/notes/ns_1")
            .expect("note patch");
        assert_eq!(patch_note.json_body(), json!({"content": "新内容"}));

        // AI 请求：OpenAI 兼容地址、Bearer 密钥头、消息分区（system 不含用户问题）。
        let chat = reqs
            .iter()
            .find(|r| r.path == "/v1/chat/completions")
            .expect("chat request");
        assert!(
            chat.header("authorization")
                .is_some_and(|h| h.starts_with("Bearer ")),
            "应携带 Bearer 密钥头"
        );
        let cbody = chat.json_body();
        assert_eq!(cbody["model"], "demo-model");
        assert_eq!(cbody["stream"], false);
        let msgs = cbody["messages"].as_array().expect("messages array");
        assert_eq!(msgs.len(), 2, "无真实节点/笔记上下文时：system + 问题");
        assert_eq!(msgs[0]["role"], "system");
        assert!(
            !msgs[0]["content"]
                .as_str()
                .unwrap_or("")
                .contains("动能定理")
        );
        assert_eq!(msgs[1]["role"], "user");
        assert_eq!(msgs[1]["content"], "这里为什么不能直接用动能定理？");
        assert!(
            !chat.body.contains("sk-test-secret-key-0001"),
            "请求体不能夹带密钥"
        );

        // ---- 断开：服务端数据清回演示；AI 配置保留并重放到新的 AI 线程 ----
        st.disconnect_remote();
        assert_eq!(st.remote.status, RemoteStatus::Offline);
        assert!(st.remote.data.is_none());
        assert!(!st.grading.is_real());
        assert!(!st.practice.is_real());
        assert!(st.ai.configured, "断开服务端不丢内存里的 AI 配置");
        assert!(st.remote_handle.is_some(), "为 AI 重建了后台线程");
        st.ai.last_reply.clear();
        st.paimon_input = "断线后再问一次".to_owned();
        st.send_paimon();
        assert!(
            wait_state(&mut st, |s| !s.ai.busy && !s.ai.last_reply.is_empty()),
            "断开服务端后本地 AI 仍可用"
        );
        assert!(st.ai.last_reply.contains("先写动量守恒式"));
    }

    #[test]
    fn ai_error_from_mock_401_is_scrubbed_and_retryable() {
        // 用带错误网关的本地 mock 验证：401 错误文本里的密钥被擦除，仍可重试。
        let server = MockServer::start(mock_api);
        let mut st = AppState::new();
        let secret = "sk-test-secret-key-0001";
        st.ai.base_url = format!("{}/v1/error", server.base_url);
        st.ai.model = "demo-model".to_owned();
        st.ai.api_key = secret.to_owned();
        assert!(st.configure_ai());
        st.paimon_input = "会失败的问题".to_owned();
        st.send_paimon();
        assert!(
            wait_state(&mut st, |s| !s.ai.busy && s.ai.last_error.is_some()),
            "应收到 401 错误"
        );
        let err = st.ai.last_error.clone().expect("error");
        assert!(err.contains("HTTP 401"), "{err}");
        assert!(err.contains("invalid_api_key"), "{err}");
        // 上游错误 message 原文不回显（只显示状态码与错误码）。
        assert!(!err.contains("mock error"), "{err}");
        assert!(!err.contains(secret), "{err}");
        assert!(!st.toast.text().contains(secret));
        // 重试仍走真实接口（仍失败），不会悄悄变成演示回答。
        st.retry_ai_question();
        assert!(st.ai.busy);
        assert!(
            wait_state(&mut st, |s| !s.ai.busy && s.ai.last_error.is_some()),
            "重试应再次失败并保留错误"
        );
        assert_eq!(st.ai.last_question, "会失败的问题");
        // 失败后演示降级。
        st.use_demo_answer();
        assert!(st.ai.demo_fallback);
        assert!(st.ai.last_error.is_none());
    }

    // ---- P1：M-10 / M-11 / M-12 / M-14 状态机（不联网）----

    fn qt_event_value(id: &str) -> Value {
        json!({
            "id": id,
            "name": "碰撞中的动量守恒",
            "subject": "physics",
            "applicable_forms": ["choice", "solution"],
            "knowledge_points": ["动量守恒"],
            "thinking_methods": ["守恒思想", "模型建构"],
            "question_signals": ["作用时间极短"],
            "similarity_points": {
                "stem_structure": "s", "known_asked": "k", "key_conditions": "c",
                "asking_style": "a", "common_traps": []
            },
            "solution_flow": [{"step": 1, "action": "选系统", "basis": "内力成对", "pitfall": null}],
            "pitfalls_and_norms": {"common_mistakes": ["漏判摩擦"], "normative_requirements": ["写正方向"]},
            "difficulty_range": {"min": "basic", "max": "medium"},
            "exam_frequency": "high",
            "typical_question_ids": ["q_1"],
            "status": "approved",
            "version": 2,
            "sources": ["A 级"],
            "ai_info": {
                "generated": true, "model": null, "prompt_version": "demo-v1",
                "generated_at": null, "validated": true, "notes": null
            },
            "created_at": "2027-01-01T00:00:00Z",
            "updated_at": "2027-01-01T00:00:00Z"
        })
    }

    fn echo_event_value(id: &str, qid: &str, stage: u32, status: &str) -> Value {
        json!({
            "id": id, "question_id": qid, "source": "practice", "stage": stage,
            "status": status, "reason": "漏判地面摩擦", "created_at": "",
            "updated_at": "2026-12-30T22:00:00Z"
        })
    }

    #[test]
    fn star_card_state_machine_flips_marks_and_completes() {
        let mut st = AppState::new();
        st.goto(Screen::StarCard);
        assert_eq!(st.screen, Screen::StarCard);
        assert_eq!(st.star.index, 0);
        assert_eq!(st.star.remembered(), 0);
        assert_eq!(st.star.pending(), 8);
        assert!(!st.star.flipped);
        // 翻到背面 · 再翻回正面（默认动效：动画量从目标收敛）。
        st.star_flip();
        assert!(st.star.flipped);
        assert!(st.star.flip_anim.is_animating());
        st.star_flip_back();
        assert!(!st.star.flipped);
        // 翻到背面 → 记住了：标记后进入第 2 张并回到正面。
        st.star_flip();
        st.star_mark(true);
        assert_eq!(st.star.index, 1);
        assert_eq!(st.star.remembered(), 1);
        assert_eq!(st.star.pending(), 7);
        assert!(!st.star.flipped);
        assert_eq!(st.star.flip_anim.value(), 0.0);
        // 第 2 张先跳过 → 记为待记。
        st.star_mark(false);
        assert_eq!(st.star.index, 2);
        assert_eq!(st.star.remembered(), 1);
        assert_eq!(st.star.pending(), 7);
        // 剩下 6 张全部记住 → 完成态。
        for _ in 2..8 {
            st.star_mark(true);
        }
        assert!(st.star.done);
        assert_eq!(st.star.remembered(), 7);
        assert_eq!(st.star.pending(), 1);
        // 完成后不再变化。
        st.star_mark(true);
        st.star_flip();
        assert_eq!(st.star.remembered(), 7);
        assert!(!st.star.flipped);
        // 再来一组：重置。
        st.star_restart();
        assert!(!st.star.done);
        assert_eq!(st.star.index, 0);
        assert_eq!(st.star.remembered(), 0);
        assert_eq!(st.star.pending(), 8);
        assert_eq!(st.star.elapsed, 0.0);
        // reduce motion：翻面直接到位。
        st.reduce_motion = true;
        st.star_flip();
        assert_eq!(st.star.flip_anim.value(), 1.0);
        st.star_flip_back();
        assert_eq!(st.star.flip_anim.value(), 0.0);
    }

    #[test]
    fn star_and_warmup_presets_match_effect_diagrams() {
        let mut st = AppState::new();
        st.star.preset_mid();
        assert_eq!(st.star.index, 2);
        assert_eq!(st.star.remembered(), 2);
        assert_eq!(st.star.pending(), 6);
        assert_eq!(st.star.elapsed, 138.0);
        assert!(!st.star.flipped);
        st.star.preset_back();
        assert!(st.star.flipped);
        assert_eq!(st.star.flip_anim.value(), 1.0);
        assert_eq!(st.star.elapsed, 154.0);

        st.warmup.preset_mid();
        assert_eq!(st.warmup.demo_index, 1);
        assert_eq!(st.warmup.demo_choices[1], Some(0));
        assert_eq!(st.warmup.demo_elapsed, 66.0);
        assert!(!st.warmup.demo_finished);

        st.warmup.preset_summary();
        assert!(st.warmup.demo_finished);
        assert_eq!(st.warmup.demo_elapsed, 192.0);
        let (c, w, u) = st.warmup_demo_grade();
        assert_eq!((c, w, u), (4, 1, 0));
        assert_eq!(st.warmup_demo_wrong_indexes(), vec![3]);
    }

    #[test]
    fn warmup_demo_state_machine_flow_and_local_echo() {
        let mut st = AppState::new();
        st.goto(Screen::Warmup);
        assert_eq!(st.screen, Screen::Warmup);
        // 离线：不创建真实会话、无 loading、无错误 → 走自编演示题。
        assert!(!st.practice.loading);
        assert!(!st.practice.is_real());
        assert!(st.practice.error.is_none());
        assert_eq!(st.warmup.demo_index, 0);

        // 第 1 题选 C（正确 = 2）。
        st.warmup_demo_select(2);
        assert_eq!(st.warmup.demo_choices[0], Some(2));
        st.warmup_demo_next();
        assert_eq!(st.warmup.demo_index, 1);
        st.warmup_demo_prev();
        assert_eq!(st.warmup.demo_index, 0);
        st.warmup_demo_next();
        // 第 2 题错选 B（正确 = 0）；第 3 题选 B（正确 = 1）；
        // 第 4 题错选 A（正确 = 2）；第 5 题选 C（正确 = 2）。
        st.warmup_demo_select(1);
        st.warmup_demo_next();
        st.warmup_demo_select(1);
        st.warmup_demo_next();
        st.warmup_demo_select(0);
        st.warmup_demo_next();
        st.warmup_demo_select(2);
        st.warmup_demo_next();
        // 最后一题：不下发交卷，先弹本地确认。
        assert_eq!(st.warmup.demo_index, 4);
        assert!(st.quiz_confirm);
        assert!(!st.warmup.demo_finished);
        st.warmup_demo_finish();
        assert!(st.warmup.demo_finished);
        assert!(!st.quiz_confirm);
        let (c, w, u) = st.warmup_demo_grade();
        // 对：第 1、3、5 题；错：第 2、4 题。
        assert_eq!((c, w, u), (3, 2, 0));
        assert_eq!(st.warmup_demo_wrong_indexes(), vec![1, 3]);
        // 本地「加入回响」只记内存，不联网。
        st.warmup_demo_add_echo(3);
        assert!(st.warmup.demo_echo_added[3]);
        assert!(!st.warmup.demo_echo_added[1]);
        // 再来一组：全部重置。
        st.warmup_demo_restart();
        assert!(!st.warmup.demo_finished);
        assert_eq!(st.warmup.demo_index, 0);
        assert_eq!(st.warmup.demo_choices[0], None);
        assert_eq!(st.warmup.demo_elapsed, 0.0);
        assert!(!st.warmup.demo_echo_added[3]);
    }

    #[test]
    fn warmup_offline_add_echo_never_claims_success() {
        let mut st = AppState::new();
        st.warmup_add_echo("q_1".to_owned());
        assert!(st.warmup.echo_error.is_some());
        assert!(!st.warmup_in_echo("q_1"));
        assert!(st.warmup.echo_added.is_empty());
    }

    #[test]
    fn practice_error_degrades_warmup_to_fresh_demo_and_keeps_connection() {
        let mut st = connected_state(Some(sample_data()));
        // 模拟此前残留的演示进度（上一轮演示小结）。
        st.warmup.demo_index = 3;
        st.warmup.demo_choices[3] = Some(0);
        st.warmup.demo_finished = true;
        st.practice.loading = true;
        st.handle_remote_event(RemoteEvent::PracticeError(
            "服务端错误 HTTP 409 [PRACTICE_INSUFFICIENT_QUESTIONS]: Not enough approved questions"
                .to_owned(),
        ));
        assert!(st.remote.is_ready(), "降级不能断开连接");
        assert!(!st.practice.is_real());
        assert!(
            st.practice
                .error
                .as_deref()
                .is_some_and(|e| e.contains("PRACTICE_INSUFFICIENT_QUESTIONS"))
        );
        // 降级后演示从第 1 题重新开始。
        assert_eq!(st.warmup.demo_index, 0);
        assert!(!st.warmup.demo_finished);
        assert_eq!(st.warmup.demo_choices[0], None);
    }

    #[test]
    fn library_events_update_list_detail_and_errors_without_disconnect() {
        let mut st = connected_state(Some(sample_data()));
        assert!(st.remote.is_ready());
        // 进入万卷库：sample_data 未 loaded → 尝试拉取；测试态无后台线程 → 脱敏错误（不断连接）。
        st.goto(Screen::Library);
        assert_eq!(st.screen, Screen::Library);
        assert!(st.remote.is_ready());
        assert!(
            st.library
                .list_error
                .as_deref()
                .is_some_and(|e| e.contains("后台连接线程"))
        );

        // 列表事件到达：错误清除、数据更新并标记 loaded。
        st.handle_remote_event(RemoteEvent::QuestionTypes {
            items: vec![qt_event_value("qt_1")],
        });
        assert!(st.library.list_error.is_none());
        assert!(!st.library.list_loading);
        let d = st.remote.data.as_ref().expect("data");
        assert!(d.question_types_loaded);
        assert_eq!(d.question_types.len(), 1);
        // 再进入页面不会重复请求（loaded）。
        st.library_ensure_loaded();
        assert!(st.library.list_error.is_none());

        // 列表失败：错误保留在列表状态，数据与连接都在。
        st.handle_remote_event(RemoteEvent::QuestionTypesError(
            "服务端错误 HTTP 503 [X]: busy".to_owned(),
        ));
        assert_eq!(
            st.library.list_error.as_deref(),
            Some("服务端错误 HTTP 503 [X]: busy")
        );
        assert!(st.remote.is_ready());
        assert_eq!(
            st.remote.data.as_ref().expect("data").question_types.len(),
            1
        );

        // 打开详情（无后台线程 → detail_error），再手动喂事件模拟在途响应。
        st.library_open("qt_1".to_owned());
        assert_eq!(st.library.open_id.as_deref(), Some("qt_1"));
        assert!(!st.library.detail_loading);
        assert!(st.library.detail_error.is_some());
        st.library.detail_error = None;
        st.library.detail_loading = true;
        st.handle_remote_event(RemoteEvent::QuestionType {
            detail: qt_event_value("qt_1"),
        });
        let qt = st.library.detail.clone().expect("detail");
        assert_eq!(qt.id, "qt_1");
        assert_eq!(qt.version, 2);
        assert_eq!(qt.solution_flow.len(), 1);
        assert!(!st.library.detail_loading);
        assert!(st.library.detail_error.is_none());

        // 打开另一张卡时，旧卡的迟到响应被忽略（不覆盖、不清 loading）。
        st.library.open_id = Some("qt_2".to_owned());
        st.library.detail = None;
        st.library.detail_loading = true;
        st.handle_remote_event(RemoteEvent::QuestionType {
            detail: qt_event_value("qt_1"),
        });
        assert!(st.library.detail.is_none());
        assert!(st.library.detail_loading);
        // 详情失败：脱敏错误 + 连接保持。
        st.handle_remote_event(RemoteEvent::QuestionTypeError(
            "服务端错误 HTTP 404 [QUESTION_TYPE_NOT_FOUND]: not found".to_owned(),
        ));
        assert!(!st.library.detail_loading);
        assert!(
            st.library
                .detail_error
                .as_deref()
                .is_some_and(|e| e.contains("QUESTION_TYPE_NOT_FOUND"))
        );
        assert!(st.remote.is_ready());
        st.library_close();
        assert!(st.library.open_id.is_none());
        assert!(st.library.detail.is_none());
        assert!(st.library.detail_error.is_none());
        assert!(st.library.detail_scroll == 0.0);

        // 未连接时收到题型卡事件被忽略（不会凭空造出真实数据）。
        let mut off = AppState::new();
        off.handle_remote_event(RemoteEvent::QuestionTypes {
            items: vec![qt_event_value("qt_1")],
        });
        assert!(off.remote.data.is_none());
        assert!(off.library.list_error.is_none());
        off.handle_remote_event(RemoteEvent::QuestionType {
            detail: qt_event_value("qt_1"),
        });
        assert!(off.library.detail.is_none());
        off.handle_remote_event(RemoteEvent::QuestionTypeError("x".to_owned()));
        assert!(off.library.detail_error.is_none());
    }

    #[test]
    fn echo_chain_offline_demo_advance_and_candidate_toggle() {
        let mut st = AppState::new();
        assert_eq!(st.echo_entry_count(), 1);
        assert_eq!(st.echo.demo_stage, 3);
        assert!(st.echo.candidate_checked);
        st.echo_toggle_candidate();
        assert!(!st.echo.candidate_checked);
        st.echo_toggle_candidate();
        assert!(st.echo.candidate_checked);
        // 演示推进：3 → 4 → 完成态（mastered）；之后不再变化。
        st.echo_advance();
        assert_eq!(st.echo.demo_stage, 4);
        assert!(!st.echo.demo_mastered);
        st.echo_advance();
        assert!(st.echo.demo_mastered);
        assert_eq!(st.echo.demo_stage, 4);
        st.echo_advance();
        assert_eq!(st.echo.demo_stage, 4);
        // 断开 / 重连清真实数据时，回响演示状态回到默认（第 3 阶、未完成）。
        st.disconnect_remote();
        assert_eq!(st.echo.demo_stage, 3);
        assert!(!st.echo.demo_mastered);
    }

    #[test]
    fn echo_chain_online_selection_clamps_and_advance_uses_selected_item() {
        let mut st = connected_state(Some(sample_data()));
        // sample_data：echo_items 为空 → 0 条；选择被 clamp 到 0。
        assert_eq!(st.echo_entry_count(), 0);
        st.echo_select(5);
        assert_eq!(st.echo.selected, 0);
        // Echo 事件带来两条：可选第 2 条。
        st.handle_remote_event(RemoteEvent::Echo {
            summary: Some(json!({"to_redo": 1, "total": 2})),
            items: vec![
                echo_event_value("ei_1", "q_1", 1, "pending"),
                echo_event_value("ei_2", "q_2", 3, "doing"),
            ],
        });
        assert_eq!(st.echo_entry_count(), 2);
        st.echo_select(1);
        assert_eq!(st.echo.selected, 1);
        // 在线「加入本阶回响」：测试态无后台线程 → 不假装推进（条目 stage 不变），给出未连接提示。
        st.echo_advance();
        assert!(
            st.toast.text().contains("未连接服务端"),
            "无后台线程时不能假装推进：{}",
            st.toast.text()
        );
        let items = remote::parse_echo_items(&st.remote.data.as_ref().expect("data").echo_items);
        assert_eq!(items[1].stage, 3);
        // 条数变少：选中下标被 clamp。
        st.handle_remote_event(RemoteEvent::Echo {
            summary: None,
            items: vec![echo_event_value("ei_1", "q_1", 1, "pending")],
        });
        assert_eq!(st.echo.selected, 0);
        // 断开：回响状态回到离线演示默认（第 3 阶、未完成）。
        st.echo.demo_stage = 4;
        st.echo.demo_mastered = true;
        st.disconnect_remote();
        assert_eq!(st.echo.demo_stage, 3);
        assert!(!st.echo.demo_mastered);
        assert_eq!(st.echo_entry_count(), 1);
        assert!(!st.remote.is_ready());
    }

    fn mock_api_p1(req: &RecordedRequest) -> MockReply {
        match (req.method.as_str(), req.path.as_str()) {
            ("GET", "/api/v1/question-types") => MockReply::json(
                200,
                json!({"items": [qt_event_value("qt_1")], "next_cursor": null}),
            ),
            ("GET", "/api/v1/question-types/qt_1") => MockReply::json(200, qt_event_value("qt_1")),
            ("GET", "/api/v1/question-types/qt_missing") => {
                api_error(404, "QUESTION_TYPE_NOT_FOUND")
            }
            ("GET", "/api/v1/echo/items") => {
                MockReply::json(200, json!({"items": [], "next_cursor": null, "total": 0}))
            }
            ("GET", "/api/v1/echo/summary") => MockReply::json(
                200,
                json!({"total": 0, "active": 0, "to_redo": 0, "pending": 0, "doing": 0,
                    "mastered": 0, "dropped": 0, "by_stage": {}, "by_status": {}}),
            ),
            ("POST", "/api/v1/echo/items") => MockReply::json(
                201,
                json!({"created": true, "item": {"id": "ei_9", "question_id": "q_1",
                    "source": "manual", "stage": 1, "status": "pending",
                    "reason": "练习错题 · 加入回响从第 1 阶重做", "created_at": "", "updated_at": ""}}),
            ),
            _ => mock_api(req),
        }
    }

    #[test]
    fn end_to_end_p1_library_and_warmup_echo_with_mock_server() {
        let server = MockServer::start(mock_api_p1);
        let mut st = AppState::new();
        st.remote.base_url = server.base_url.clone();
        st.remote.username = "demo_user".to_owned();
        st.remote.password = "demo-pass-123".to_owned();
        st.connect_remote();
        assert!(
            wait_state(&mut st, |s| s.remote.is_ready()),
            "connect + fetch_all 应完成"
        );
        // 首屏 fetch_all 已拉取已通过题型卡（status=approved&limit=50）。
        let data = st.remote.data.clone().expect("data");
        assert!(data.question_types_loaded);
        assert_eq!(data.question_types.len(), 1);
        let list_req = server
            .requests()
            .into_iter()
            .find(|r| r.method == "GET" && r.path == "/api/v1/question-types")
            .expect("question-types list 请求");
        assert!(
            list_req.query.contains("status=approved"),
            "{}",
            list_req.query
        );
        assert!(list_req.query.contains("limit=50"), "{}", list_req.query);

        // ---- M-12：进入万卷库（已 loaded → 不再发列表请求）；打开详情走 GET /question-types/qt_1 ----
        st.goto(Screen::Library);
        assert!(!st.library.list_loading);
        assert!(st.library.list_error.is_none());
        st.library_open("qt_1".to_owned());
        assert!(st.library.detail_loading);
        assert!(
            wait_state(&mut st, |s| s.library.detail.is_some()
                && !s.library.detail_loading),
            "题型卡详情应到达"
        );
        let qt = st.library.detail.clone().expect("detail");
        assert_eq!(qt.name, "碰撞中的动量守恒");
        assert_eq!(qt.version, 2);
        assert!(qt.ai_generated);
        assert_eq!(qt.solution_flow.len(), 1);
        st.library_close();
        assert!(st.library.open_id.is_none());
        assert!(st.library.detail.is_none());

        // 详情 404：脱敏错误 + 连接保持（不破坏连接状态）。
        st.library_open("qt_missing".to_owned());
        assert!(
            wait_state(&mut st, |s| s.library.detail_error.is_some()),
            "应收到详情错误"
        );
        assert!(st.remote.is_ready(), "详情失败不能断开连接");
        let err = st.library.detail_error.clone().expect("detail error");
        assert!(err.contains("404"), "{err}");
        st.library_close();
        assert!(st.library.detail_error.is_none());

        // 列表重试：LoadQuestionTypes 命令成功回填（loaded 保持）。
        st.library_reload();
        assert!(st.library.list_loading);
        assert!(
            wait_state(&mut st, |s| !s.library.list_loading
                && s.library.list_error.is_none()),
            "列表重试应完成"
        );

        // ---- M-11：进入热身小练 → 真实 practice（mock 返回 1 题）----
        st.goto(Screen::Warmup);
        assert!(st.practice.loading, "在线进入热身小练应发起真实练习");
        assert!(
            wait_state(&mut st, |s| s.practice.is_real() && !s.practice.loading),
            "练习会话应载入"
        );
        assert_eq!(st.practice.total(), 1);
        st.quiz_choice = Some(0);
        st.practice_next();
        assert!(st.quiz_confirm);
        assert!(
            wait_state(&mut st, |s| {
                s.practice.answer_of("q_1").and_then(|a| a.is_correct) == Some(true)
            }),
            "服务端自动判分应回来"
        );
        st.practice_finish();
        assert!(
            wait_state(&mut st, |s| s.practice.finished.is_some()),
            "交卷汇总应到达"
        );
        let sum = st.practice.finished.clone().expect("summary");
        assert_eq!(sum.total, 1);
        assert_eq!(sum.correct, 1);
        assert!(st.warmup.echo_added.is_empty());
        // 错题加入回响：q_1 不在 echo_items 中 → 发 POST /echo/items（真实请求）。
        st.warmup_add_echo("q_1".to_owned());
        assert!(st.warmup_in_echo("q_1"));
        assert!(
            wait_request(&server, &mut st, "POST", "/api/v1/echo/items"),
            "加入回响应请求成功"
        );
        let reqs = server.requests();
        let add = reqs
            .iter()
            .find(|r| r.method == "POST" && r.path == "/api/v1/echo/items")
            .expect("add echo req");
        assert_eq!(add.json_body()["question_id"], "q_1");
        assert!(
            add.json_body()["reason"]
                .as_str()
                .is_some_and(|r| r.contains("练习错题"))
        );
        // 同一题再次点击不重复发送。
        let before = reqs
            .iter()
            .filter(|r| r.method == "POST" && r.path == "/api/v1/echo/items")
            .count();
        st.warmup_add_echo("q_1".to_owned());
        thread::sleep(Duration::from_millis(80));
        st.poll_remote();
        let after = server
            .requests()
            .into_iter()
            .filter(|r| r.method == "POST" && r.path == "/api/v1/echo/items")
            .count();
        assert_eq!(before, after, "同一题不重复加入回响");

        // ---- M-14：连接仍在；mock 回响为空 → 空态计数 0，无动作、不 panic ----
        st.goto(Screen::Echo);
        assert!(wait_state(&mut st, |s| s.echo_entry_count() == 0));
        st.echo_select(3);
        assert_eq!(st.echo.selected, 0);
        st.echo_advance();
        assert!(st.remote.is_ready());
        assert!(!st.toast.text().contains("未连接服务端"));
    }

    // ---- P2：M-13 / M-15 / M-16 / M-17 / M-18 状态机 + mock e2e ----

    fn pending_item(tid: &str, v: u32) -> Value {
        json!({
            "target_type": "question",
            "target_id": tid,
            "status": "pending_review",
            "version": v,
            "updated_at": "2026-12-31T22:10:00Z",
            "title": "自编标题",
            "summary": null
        })
    }

    #[test]
    fn p2_screens_are_not_focus_do_not_show_tabbar_and_back_to_bag() {
        let mut st = AppState::new();
        for target in [
            Screen::Sheet,
            Screen::Extract,
            Screen::Ingest,
            Screen::Review,
        ] {
            assert!(!target.is_focus(), "{target:?} 不应是专注态");
            assert!(
                !target.shows_tabbar(),
                "{target:?} 页内自绘，不靠 shows_tabbar"
            );
        }
        assert!(!Screen::Bag.is_focus());
        assert!(Screen::Bag.shows_tabbar(), "我的行囊是 tabbar 一级页");
        // P2 四页的返回目标是入口宿主「我的行囊」；行囊再返回首页。
        for target in [
            Screen::Sheet,
            Screen::Extract,
            Screen::Ingest,
            Screen::Review,
        ] {
            st.goto(target);
            assert_eq!(st.screen, target);
            st.back();
            assert_eq!(st.screen, Screen::Bag, "{target:?} 应回到我的行囊");
        }
        st.back();
        assert_eq!(st.screen, Screen::Home);
        // 离线进入各页：不发请求、不进入加载态、无错误。
        for target in [
            Screen::Sheet,
            Screen::Bag,
            Screen::Extract,
            Screen::Ingest,
            Screen::Review,
        ] {
            st.goto(target);
            assert!(!st.sheet.loading && !st.sheet.list_loading);
            assert!(st.sheet.error.is_none() && st.sheet.list_error.is_none());
            assert!(!st.ingest.loading && st.ingest.error.is_none());
            assert!(!st.review.loading && !st.review.deciding && st.review.error.is_none());
        }
    }

    #[test]
    fn sheet_online_events_and_stale_detail_is_ignored() {
        let mut st = connected_state(Some(sample_data()));
        {
            let d = st.remote.data.as_mut().expect("data");
            d.sheets_loaded = true;
            d.sheets = vec![
                json!({"id": "sheet_1", "title": "第一张", "status": "draft", "item_count": 1}),
                json!({"id": "sheet_2", "title": "第二张", "status": "assembled", "item_count": 0}),
            ];
        }
        assert_eq!(st.sheet_count(), 2);
        // 测试态无后台线程：进入后尝试发 LoadSelectionSheet，失败只记脱敏错误（不断连接）。
        st.goto(Screen::Sheet);
        assert_eq!(st.screen, Screen::Sheet);
        assert_eq!(st.sheet.open_id.as_deref(), Some("sheet_1"));
        assert!(
            st.sheet
                .error
                .as_deref()
                .is_some_and(|e| e.contains("后台连接线程")),
            "{:?}",
            st.sheet.error
        );
        assert!(st.remote.is_ready(), "选题单失败不能断开连接");

        // 正常详情响应到达：清错并回填；总分 / 行数来自真实字段。
        st.handle_remote_event(RemoteEvent::SelectionSheet {
            detail: json!({
                "id": "sheet_1", "title": "第一张", "status": "draft", "item_count": 2,
                "updated_at": "2026-12-31T22:00:00Z",
                "items": [
                    {"question_id": "q_1", "order": 1, "added_at": "",
                     "question": {"id": "q_1", "subject": "physics", "question_form": "choice",
                                  "difficulty": "basic", "status": "approved",
                                  "stem": {"text": "自编题干甲"}, "estimated_score": 3.0}},
                    {"question_id": "q_2", "order": 2, "added_at": "",
                     "question": {"id": "q_2", "subject": "physics", "question_form": "solution",
                                  "difficulty": "medium", "status": "approved",
                                  "stem": {"text": "自编题干乙"}, "estimated_score": 8.0}}
                ]
            }),
        });
        assert!(st.sheet.error.is_none());
        assert!(!st.sheet.loading);
        let d = st.sheet.detail.clone().expect("detail");
        assert_eq!(d.id, "sheet_1");
        assert_eq!(d.items.len(), 2);
        assert_eq!(d.total_score(), 11.0);
        assert_eq!(d.difficulty_counts().len(), 2);

        // 过期响应：别的选题单 ID（或返回列表后的迟到详情）一律丢弃，不覆盖当前详情。
        st.handle_remote_event(RemoteEvent::SelectionSheet {
            detail: json!({"id": "sheet_2", "title": "第二张", "status": "assembled", "items": []}),
        });
        assert_eq!(
            st.sheet.detail.as_ref().map(|d| d.id.as_str()),
            Some("sheet_1")
        );
        assert!(st.sheet.error.is_none());

        // 损坏的详情：解析失败 → 详情清空 + 脱敏错误。
        st.handle_remote_event(RemoteEvent::SelectionSheet {
            detail: json!({"id": "sheet_1", "items": "not-an-array"}),
        });
        // items 非数组按空处理，不算解析失败；id 仍在 → 详情为空条目。
        assert!(st.sheet.detail.is_some());
        assert_eq!(st.sheet.detail.as_ref().map(|d| d.items.len()), Some(0));
        // 缺 id 的详情：与 open_id 不符 → 丢弃。
        st.handle_remote_event(RemoteEvent::SelectionSheet {
            detail: json!({"title": "无 id"}),
        });
        assert!(st.sheet.detail.is_some());

        // 详情错误：只记错误 + toast，连接仍就绪。
        st.handle_remote_event(RemoteEvent::SelectionSheetError(
            "服务端错误 HTTP 404 [SELECTION_SHEET_NOT_FOUND]: nope".to_owned(),
        ));
        assert!(st.sheet.error.as_deref().is_some_and(|e| e.contains("404")));
        assert!(st.remote.is_ready());

        // 列表事件：列表刷新 → 仍保留同一张（重新拉详情；测试态无 handle → 清空 detail / 记错误）。
        st.handle_remote_event(RemoteEvent::SelectionSheets {
            items: vec![
                json!({"id": "sheet_1", "title": "第一张"}),
                json!({"id": "sheet_2", "title": "第二张"}),
                json!({"id": "sheet_3", "title": "第三张"}),
            ],
        });
        assert_eq!(st.sheet_count(), 3);
        assert_eq!(st.sheet.open_id.as_deref(), Some("sheet_1"));
        st.handle_remote_event(RemoteEvent::SelectionSheets {
            items: vec![json!({"id": "sheet_9", "title": "只剩一张"})],
        });
        // 原选中的 sheet_1 已不在列表 → 打开第一张（sheet_9）。
        assert_eq!(st.sheet.open_id.as_deref(), Some("sheet_9"));
        // 列表清空 → 空态（open_id / detail 清空、无错误）。
        st.handle_remote_event(RemoteEvent::SelectionSheets { items: vec![] });
        assert_eq!(st.sheet_count(), 0);
        assert!(st.sheet.open_id.is_none());
        assert!(st.sheet.detail.is_none());
        assert!(st.remote.is_ready());

        // 列表事件错误：保留错误文案 + toast。
        st.handle_remote_event(RemoteEvent::SelectionSheetsError(
            "服务端错误 HTTP 503 [X]: busy".to_owned(),
        ));
        assert!(st.sheet.list_error.is_some());
        assert!(st.toast.text().contains("选题单列表"));

        // 离线：demo_empty 预设 + sheet_select 无动作。
        let mut off = AppState::new();
        off.goto(Screen::Sheet);
        assert_eq!(off.sheet_count(), 1);
        off.sheet_select(5);
        assert_eq!(off.sheet.selected, 0);
        off.sheet.demo_empty = true;
        assert!(off.sheet.demo_empty);
        // 断开清掉在线状态。
        let mut on = connected_state(Some(sample_data()));
        on.sheet.detail = Some(remote::RemoteSheetDetail::default());
        on.sheet.list_error = Some("e".to_owned());
        on.disconnect_remote();
        assert!(on.sheet.detail.is_none());
        assert!(on.sheet.list_error.is_none());
    }

    #[test]
    fn extract_state_machine_and_local_candidate_actions() {
        let mut st = AppState::new();
        st.goto(Screen::Extract);
        assert_eq!(st.extract.step, ExtractStep::Result);
        assert_eq!(st.extract.checked, [true, true, false]);
        assert_eq!(st.extract.checked_count(), 2);
        assert_eq!(st.extract.candidates_live(), 2);

        // 勾选切换：第 3 题勾上 / 取消。
        st.extract_toggle(2);
        assert_eq!(st.extract.checked_count(), 3);
        st.extract_toggle(2);
        assert_eq!(st.extract.checked_count(), 2);
        st.extract_toggle(99); // 越界忽略
        assert_eq!(st.extract.checked_count(), 2);

        // 「只留第 2 题」→ 只勾第 2 题：候选只剩「弹簧—滑块模型」。
        st.extract_keep_only(1);
        assert_eq!(st.extract.checked, [false, true, false]);
        assert_eq!(st.extract.candidates_live(), 1);
        assert!(st.extract.candidate_visible(0));
        assert!(!st.extract.candidate_visible(1));

        // 「改归属」：循环切换（0 默认 → 1 → 2 → 0）。
        assert_eq!(st.extract_picked_assign(0), Some("动量守恒"));
        st.extract_next_assign(0);
        assert_eq!(st.extract_picked_assign(0), Some("碰撞"));
        st.extract_next_assign(0);
        assert_eq!(st.extract_picked_assign(0), Some("机械能守恒"));
        st.extract_next_assign(0);
        assert_eq!(st.extract_picked_assign(0), Some("动量守恒"));
        // 第 3 题归属不确定：无选中建议，改归属只提示。
        assert_eq!(st.extract_picked_assign(2), None);
        st.extract_next_assign(2);
        assert!(st.toast.text().contains("归属不确定"));
        // 第 2 题两个建议。
        st.extract_next_assign(1);
        assert_eq!(st.extract_picked_assign(1), Some("反冲"));
        st.extract_next_assign(1);
        assert_eq!(st.extract_picked_assign(1), Some("动量守恒"));
        st.extract_next_assign(9); // 越界

        // 全不勾选时不能留用。
        st.extract.checked = [false, false, false];
        st.extract_use_to_map();
        assert_eq!(st.extract.step, ExtractStep::Result);
        assert!(st.toast.text().contains("至少勾选 1 题"));

        // 只勾第 2 题 → 「留用」进入落图（第 2 步）：只有 1 个候选可落图。
        st.extract.checked = [false, true, false];
        st.extract_use_to_map();
        assert_eq!(st.extract.step, ExtractStep::Map);
        assert_eq!(st.extract.candidates_live(), 1);
        // 被隐藏的候选（来源题未勾选）动作无效。
        st.extract_candidate_action(1, 2); // 第 1 题未勾选 → 无效
        assert_eq!(st.extract.candidates[1], CandidateStatus::New);
        // 再勾上第 1 题：两候选都可操作。
        st.extract.checked[0] = true;
        assert_eq!(st.extract.candidates_live(), 2);
        // 忽略 / 先放个人库 / 确认加入（只改本机，不写总库）。
        st.extract_candidate_action(0, 0);
        assert_eq!(st.extract.candidates[0], CandidateStatus::Ignored);
        assert!(st.toast.text().contains("已忽略"));
        st.extract_candidate_action(1, 1);
        assert_eq!(st.extract.candidates[1], CandidateStatus::Staged);
        assert!(st.toast.text().contains("已放个人库"));
        st.extract_candidate_action(1, 2);
        assert_eq!(st.extract.candidates[1], CandidateStatus::Confirmed);
        assert!(st.toast.text().contains("已加入个人星图"));
        // 未知动作 / 越界候选：无变化。
        st.extract_candidate_action(1, 9);
        assert_eq!(st.extract.candidates[1], CandidateStatus::Confirmed);
        st.extract_candidate_action(5, 2);

        // 返回切题结果。
        st.extract_back_to_result();
        assert_eq!(st.extract.step, ExtractStep::Result);

        // 「丢弃本页」：清空勾选 + 回入口宿主（我的行囊）+ 本机提示。
        st.extract_discard();
        assert_eq!(st.extract.checked, [false, false, false]);
        assert_eq!(st.screen, Screen::Bag);
        assert!(st.toast.text().contains("已丢弃本页"));
    }

    #[test]
    fn ingest_events_select_real_batch_or_fallback_to_demo() {
        // 离线：失败预设与演示重试。
        let mut st = AppState::new();
        st.goto(Screen::Ingest);
        assert!(!st.ingest.shows_fail());
        st.ingest.preset_fail = true;
        assert!(st.ingest.shows_fail());
        st.ingest_retry_failed();
        assert!(st.ingest.demo_retried);
        assert!(!st.ingest.shows_fail());
        assert!(st.toast.text().contains("已重试该页"));
        assert!(st.remote.data.is_none());

        // 在线：进入即发起 LoadIngest（测试态无后台线程 → 脱敏错误，不断连接）。
        let mut st = connected_state(Some(sample_data()));
        st.goto(Screen::Ingest);
        assert!(
            st.ingest
                .error
                .as_deref()
                .is_some_and(|e| e.contains("后台连接线程")),
            "{:?}",
            st.ingest.error
        );
        assert!(st.remote.is_ready());
        assert!(st.ingest.real.is_none());

        // 真实批次（含 2 页 + 1 条挂第 1 页）：取真实数据。
        st.handle_remote_event(RemoteEvent::IngestBatch {
            detail: Some(json!({
                "id": "batch_1", "title": "真实批次", "subject": "physics", "status": "open",
                "updated_at": "2026-12-31T10:00:00Z", "created_at": "", "version": 1,
                "pages": [
                    {"id": "pg_2", "batch_id": "batch_1", "asset_id": "asset_2", "page_no": 2,
                     "status": "failed", "recognizer": "mock", "job_id": null,
                     "error": "RECOGNITION_FAILED", "version": 1},
                    {"id": "pg_1", "batch_id": "batch_1", "asset_id": "asset_1", "page_no": 1,
                     "status": "recognized", "recognizer": "mock", "job_id": null,
                     "error": null, "version": 1}
                ],
                "items": [{"id": "it_1", "batch_id": "batch_1", "page_id": "pg_1"}]
            })),
        });
        assert!(!st.ingest.loading);
        assert!(st.ingest.loaded);
        assert!(st.ingest.error.is_none());
        let real = st.ingest.real.clone().expect("real batch");
        assert_eq!(real.title, "真实批次");
        assert_eq!(real.pages.len(), 2);
        assert_eq!(real.pages[0].page_no, 1, "页按 page_no 升序");
        assert_eq!(real.pages[0].status, "recognized");
        assert_eq!(real.pages[0].item_count, 1);
        assert_eq!(real.pages[1].status, "failed");
        assert_eq!(real.pages[1].error.as_deref(), Some("RECOGNITION_FAILED"));
        // 真实批次存在时，示例失败预设不生效；「重试识别」对真实失败页发 RecognizePage
        // （测试态没有后台线程 → 只提示连接线程不可用，不改页面状态、不进入识别中）。
        st.ingest.preset_fail = true;
        assert!(!st.ingest.shows_fail());
        st.ingest_retry_failed();
        assert!(!st.ingest.demo_retried);
        assert!(
            st.toast.text().contains("后台连接线程"),
            "{}",
            st.toast.text()
        );
        assert!(st.ingest.recognizing.is_none());

        // 解析失败 / 空批次 / 无页面 → 回退演示样例。
        st.handle_remote_event(RemoteEvent::IngestBatch { detail: None });
        assert!(st.ingest.real.is_none());
        st.handle_remote_event(RemoteEvent::IngestBatch {
            detail: Some(json!({"id": "batch_2", "title": "空批次", "pages": [], "items": []})),
        });
        assert!(st.ingest.real.is_none(), "真实批次无页面 → 演示样例");
        st.handle_remote_event(RemoteEvent::IngestBatch {
            detail: Some(json!({"title": "无 id"})),
        });
        assert!(st.ingest.real.is_none());

        // 错误事件：清真实批次 + 保留脱敏错误 + toast。
        st.handle_remote_event(RemoteEvent::IngestError(
            "服务端错误 HTTP 500 [X]:boom".to_owned(),
        ));
        assert!(st.ingest.real.is_none());
        assert!(
            st.ingest
                .error
                .as_deref()
                .is_some_and(|e| e.contains("500"))
        );
        assert!(st.toast.text().contains("录入批次"));
        assert!(st.remote.is_ready());

        // 断开：清掉在线批次状态。
        st.handle_remote_event(RemoteEvent::IngestBatch {
            detail: Some(json!({"id": "batch_3", "title": "t", "pages": [{"id": "pg", "page_no": 1, "status": "recognized"}], "items": []})),
        });
        assert!(st.ingest.real.is_some());
        st.disconnect_remote();
        assert!(st.ingest.real.is_none());
        assert!(!st.ingest.loaded);
        assert!(!st.ingest.shows_fail(), "断开后预设仍需重新进入");
    }

    #[test]
    fn review_offline_demo_admin_self_member() {
        // 默认 admin：可决定，演示决定只改本机列表并进入空态。
        let mut st = AppState::new();
        st.goto(Screen::Review);
        assert_eq!(st.review_list().len(), 1);
        let (is_admin, role, who, is_self) = st.review_identity();
        assert!(is_admin);
        assert_eq!(
            (role.as_str(), who.as_str(), is_self),
            ("admin", "阿星", false)
        );
        assert!(st.review_can_decide());
        assert_eq!(
            st.review_current()
                .map(|i| (i.target_id.as_str(), i.version)),
            Some(("q_2b7e_demo_c09f", 2))
        );
        // 非法决定值 / 上一条下一条边界。
        st.review_decide("archived");
        assert_eq!(st.review_list().len(), 1);
        assert!(!st.review_step(-1));
        assert!(!st.review_step(1));
        // 看详情浮层开 / 关。
        st.review_open_detail();
        assert!(st.review.detail_open);
        st.review_close_detail();
        assert!(!st.review.detail_open);
        // 演示通过 → 从本机演示列表移除 → 空态；不联网（无 remote 数据）、toast 标明演示。
        st.review_decide("approved");
        assert!(st.review_list().is_empty());
        assert!(!st.review_can_decide());
        assert!(st.toast.text().contains("仅本机"));
        assert!(st.toast.text().contains("通过"));
        assert!(st.remote.data.is_none());
        assert!(st.review.items.is_empty(), "演示决定不写入真实列表");
        st.review_decide("approved"); // 空列表：无动作
        assert!(st.review.demo.is_empty());

        // 自审预设：通过 / 驳回置灰；强行调用只提示 SELF_REVIEW_FORBIDDEN，列表不变。
        let mut st = AppState::new();
        st.review.demo_mode = ReviewDemo::SelfReview;
        st.goto(Screen::Review);
        assert!(!st.review_can_decide());
        let (_, _, who, is_self) = st.review_identity();
        assert_eq!((who.as_str(), is_self), ("小光", true));
        st.review_decide("approved");
        assert_eq!(st.review.demo.len(), 1);
        assert!(st.toast.text().contains("SELF_REVIEW_FORBIDDEN"));
        // 看详情在自审下保持可点（状态允许打开）。
        st.review_open_detail();
        assert!(st.review.detail_open);

        // 普通 member：403 FORBIDDEN 提示。
        let mut st = AppState::new();
        st.review.demo_mode = ReviewDemo::Member;
        st.goto(Screen::Review);
        assert!(!st.review_can_decide());
        st.review_decide("rejected");
        assert_eq!(st.review.demo.len(), 1);
        assert!(st.toast.text().contains("FORBIDDEN"));
    }

    #[test]
    fn review_online_events_decide_and_self_review_feedback() {
        let mut st = connected_state(Some(sample_data()));
        st.goto(Screen::Review);
        assert!(
            st.review
                .error
                .as_deref()
                .is_some_and(|e| e.contains("后台连接线程")),
            "{:?}",
            st.review.error
        );
        assert!(st.remote.is_ready());
        // 列表事件到达：两条待审。
        st.handle_remote_event(RemoteEvent::PendingReviews {
            items: vec![pending_item("q_1", 2), pending_item("q_2", 1)],
        });
        assert!(!st.review.loading);
        assert!(st.review.loaded);
        assert!(st.review.error.is_none());
        assert_eq!(st.review.items.len(), 2);
        assert_eq!(st.review.selected, 0);
        let (is_admin, role, who, is_self) = st.review_identity();
        assert!(is_admin);
        assert_eq!(
            (role.as_str(), who.as_str(), is_self),
            ("admin", "wire_admin", false)
        );
        assert!(st.review_can_decide());
        let cur = st.review_current().cloned().expect("current");
        assert_eq!(cur.title.as_deref(), Some("自编标题"));
        assert!(cur.summary.is_none());
        assert_eq!(cur.updated_at, "2026-12-31T22:10:00Z");

        // 上一条 / 下一条：切换并关闭详情浮层。
        st.review_open_detail();
        assert!(st.review_step(1));
        assert_eq!(st.review.selected, 1);
        assert!(!st.review.detail_open);
        assert!(!st.review_step(1), "已到末尾");
        assert!(st.review_step(-1));
        assert_eq!(st.review.selected, 0);

        // 测试态无后台线程：决定请求发不出去 → 不假装成功（deciding=false + 错误提示）。
        st.review_decide("approved");
        assert!(!st.review.deciding);
        assert_eq!(st.review.items.len(), 2);
        assert!(st.toast.text().contains("后台连接线程"));

        // 模拟决定在途 → 成功事件：从列表移除该条、选中下标 clamp、toast 已通过。
        st.review.deciding = true;
        st.handle_remote_event(RemoteEvent::ReviewDecided {
            result: json!({"target_type": "question", "target_id": "q_1", "status": "approved", "version": 3}),
            target_type: "question".to_owned(),
            target_id: "q_1".to_owned(),
            decision: "approved".to_owned(),
        });
        assert!(!st.review.deciding);
        assert_eq!(st.review.items.len(), 1);
        assert_eq!(st.review.items[0].target_id, "q_2");
        assert_eq!(st.review.selected, 0);
        assert!(st.toast.text().contains("已通过"));
        assert!(st.toast.text().contains("已写审计"));
        // 成功后会重新拉取（测试态无后台线程 → 记录脱敏错误，不影响已更新的本地列表）。
        assert!(st.remote.is_ready());
        assert_eq!(st.review.items.len(), 1);

        // 自审被拒：403 SELF_REVIEW_FORBIDDEN → 该目标准入置灰名单；当前卡片不可决定。
        st.review.deciding = true;
        st.review.last_error = None;
        st.review.error = None;
        st.handle_remote_event(RemoteEvent::ReviewDecideError {
            message: "服务端错误 HTTP 403 [SELF_REVIEW_FORBIDDEN]: mock error".to_owned(),
            code: Some("SELF_REVIEW_FORBIDDEN".to_owned()),
            status: Some(403),
            target_type: "question".to_owned(),
            target_id: "q_2".to_owned(),
        });
        assert!(!st.review.deciding);
        assert!(st.review.self_blocked.iter().any(|k| k == "question:q_2"));
        assert!(!st.review_can_decide(), "自审置灰");
        let (_, _, _, is_self) = st.review_identity();
        assert!(is_self);
        assert!(
            st.review
                .last_error
                .as_deref()
                .is_some_and(|e| e.starts_with("SELF_REVIEW_FORBIDDEN")),
            "{:?}",
            st.review.last_error
        );
        assert!(st.toast.text().contains("SELF_REVIEW_FORBIDDEN"));
        assert_eq!(st.review.items.len(), 1, "失败不假装成功（条目仍在列表）");
        // 置灰后强行调用：直接提示，不进入 deciding。
        st.review_decide("rejected");
        assert!(!st.review.deciding);
        assert!(st.toast.text().contains("SELF_REVIEW_FORBIDDEN"));
        assert!(st.remote.is_ready(), "决定失败不断连接");

        // 409 状态已变化：脱敏 toast 提示已刷新。
        st.review.deciding = true;
        st.handle_remote_event(RemoteEvent::ReviewDecideError {
            message: "服务端错误 HTTP 409 [INVALID_STATUS_TRANSITION]: mock error".to_owned(),
            code: Some("INVALID_STATUS_TRANSITION".to_owned()),
            status: Some(409),
            target_type: "question".to_owned(),
            target_id: "q_2".to_owned(),
        });
        assert!(!st.review.deciding);
        assert!(
            st.review
                .last_error
                .as_deref()
                .is_some_and(|e| e.contains("INVALID_STATUS_TRANSITION") && e.contains("已刷新")),
            "{:?}",
            st.review.last_error
        );
        // 非统一错误码 / 网络错误：按脱敏消息提示。
        st.review.deciding = true;
        st.handle_remote_event(RemoteEvent::ReviewDecideError {
            message: "请求超时: slow".to_owned(),
            code: None,
            status: None,
            target_type: "question".to_owned(),
            target_id: "q_2".to_owned(),
        });
        assert!(!st.review.deciding);
        assert!(
            st.review
                .last_error
                .as_deref()
                .is_some_and(|e| e.contains("请求超时"))
        );

        // 非管理员（member）在线：不可决定；强行调用只提示 403。
        let mut st = AppState::new();
        st.remote.status = RemoteStatus::Connected {
            username: "plain_user".to_owned(),
            role: "member".to_owned(),
        };
        st.remote.data = Some(sample_data());
        st.handle_remote_event(RemoteEvent::PendingReviews {
            items: vec![pending_item("q_1", 1)],
        });
        let (is_admin, role, who, _) = st.review_identity();
        assert!(!is_admin);
        assert_eq!((role.as_str(), who.as_str()), ("member", "plain_user"));
        assert!(!st.review_can_decide());
        st.review_decide("approved");
        assert_eq!(st.review.items.len(), 1);
        assert!(st.toast.text().contains("FORBIDDEN"));

        // 列表事件：空列表 → 空态；selected 收敛；详情浮层关闭。
        st.review_open_detail();
        st.handle_remote_event(RemoteEvent::PendingReviews { items: vec![] });
        assert!(st.review.items.is_empty());
        assert_eq!(st.review.selected, 0);
        assert!(!st.review.detail_open);
        // 列表错误事件：保留脱敏错误 + toast，不断连接。
        st.handle_remote_event(RemoteEvent::PendingReviewsError(
            "服务端错误 HTTP 503 [X]: busy".to_owned(),
        ));
        assert!(st.review.error.is_some());
        assert!(st.toast.text().contains("待审列表"));
        assert!(st.remote.is_ready());

        // 断开：真实待审状态清空，回到演示卡。
        st.disconnect_remote();
        assert!(st.review.items.is_empty());
        assert!(!st.review.loaded);
        assert!(st.review.self_blocked.is_empty());
        assert_eq!(st.review.demo.len(), 1, "演示列表回到默认 1 张");
        // 条目自带提交人字段且等于当前账号：直接判自审（无需等 403）。
        let mut st = connected_state(Some(sample_data()));
        st.handle_remote_event(RemoteEvent::PendingReviews {
            items: vec![json!({
                "target_type": "rubric", "target_id": "rb_1", "status": "pending_review",
                "version": 1, "updated_at": "", "submitted_by": "wire_admin"
            })],
        });
        let (_, _, who, is_self) = st.review_identity();
        assert_eq!(who, "wire_admin");
        assert!(is_self, "submitted_by == 当前用户名 → 自审");
        assert!(!st.review_can_decide());
    }

    /// mock_api 的 P2 扩展：选题单 / 录入批次 / 待审与 decide。
    fn mock_api_p2(req: &RecordedRequest) -> MockReply {
        match (req.method.as_str(), req.path.as_str()) {
            ("GET", "/api/v1/selection-sheets") => MockReply::json(
                200,
                json!({
                    "items": [{"id": "sheet_1", "title": "真实选题单", "status": "draft",
                               "created_at": "2026-12-31T00:00:00Z", "updated_at": "2026-12-31T00:00:00Z",
                               "item_count": 2}],
                    "next_cursor": null, "total": 1
                }),
            ),
            ("GET", "/api/v1/selection-sheets/sheet_1") => MockReply::json(
                200,
                json!({
                    "id": "sheet_1", "title": "真实选题单", "status": "draft",
                    "created_at": "2026-12-31T00:00:00Z", "updated_at": "2026-12-31T00:00:00Z",
                    "item_count": 2,
                    "items": [
                        {"question_id": "q_1", "order": 1, "added_at": "",
                         "question": {"id": "q_1", "subject": "physics", "question_form": "choice",
                                      "difficulty": "basic", "status": "approved",
                                      "stem": {"text": "自编题干一", "latex": [], "figure_refs": []},
                                      "knowledge_points": [], "question_types": [], "estimated_score": 3.0}},
                        {"question_id": "q_2", "order": 2, "added_at": "",
                         "question": {"id": "q_2", "subject": "physics", "question_form": "solution",
                                      "difficulty": "medium", "status": "approved",
                                      "stem": {"text": "自编题干二", "latex": [], "figure_refs": []},
                                      "knowledge_points": [], "question_types": [], "estimated_score": 8.0}}
                    ]
                }),
            ),
            ("GET", "/api/v1/ingest/batches") => MockReply::json(
                200,
                json!({
                    "items": [
                        {"id": "batch_old", "title": "旧批次", "subject": "physics", "status": "closed",
                         "created_at": "", "updated_at": "2026-12-28T10:00:00Z", "version": 1},
                        {"id": "batch_1", "title": "真实批次", "subject": "physics", "status": "open",
                         "created_at": "", "updated_at": "2026-12-31T10:00:00Z", "version": 1}
                    ],
                    "next_cursor": null
                }),
            ),
            ("GET", "/api/v1/ingest/batches/batch_1") => MockReply::json(
                200,
                json!({
                    "id": "batch_1", "title": "真实批次", "subject": "physics", "source_id": null,
                    "note": null, "status": "open", "created_by": null, "created_at": "",
                    "updated_at": "2026-12-31T10:00:00Z", "version": 1,
                    "pages": [{"id": "pg_1", "batch_id": "batch_1", "asset_id": "asset_1",
                               "page_no": 1, "status": "recognized", "recognizer": "mock",
                               "job_id": null, "error": null, "created_at": "", "updated_at": "", "version": 1}],
                    "items": [{"id": "it_1", "batch_id": "batch_1", "page_id": "pg_1", "item_no": 1,
                               "origin": "recognized", "status": "recognized", "payload": {},
                               "bbox": null, "confidence": 0.0, "question_id": null,
                               "created_at": "", "updated_at": "", "version": 1}]
                }),
            ),
            ("GET", "/api/v1/practice/sessions") => MockReply::json(
                200,
                json!({"items": [
                    {"id": "ps_1", "mode": "warmup", "status": "finished"},
                    {"id": "ps_2", "mode": "focus", "status": "active"}
                ], "next_cursor": null}),
            ),
            ("GET", "/api/v1/grading/sessions") => MockReply::json(
                200,
                json!({"items": [{"id": "gs_1", "status": "finalized"}], "next_cursor": null}),
            ),
            _ => mock_api(req),
        }
    }

    #[test]
    fn end_to_end_p2_sheet_ingest_review_with_mock_server() {
        use std::sync::atomic::{AtomicUsize, Ordering};
        let decided = std::sync::Arc::new(AtomicUsize::new(0));
        let decided_for_handler = std::sync::Arc::clone(&decided);
        let server = MockServer::start(move |req| match (req.method.as_str(), req.path.as_str()) {
            ("GET", "/api/v1/reviews/pending") => {
                if decided_for_handler.load(Ordering::SeqCst) > 0 {
                    MockReply::json(200, json!({"items": [], "next_cursor": null}))
                } else {
                    MockReply::json(
                        200,
                        json!({
                            "items": [{"target_type": "question", "target_id": "q_2b7e_c09f",
                                       "status": "pending_review", "version": 2,
                                       "updated_at": "2026-12-31T22:10:00Z",
                                       "title": "自编标题", "summary": null}],
                            "next_cursor": null
                        }),
                    )
                }
            }
            ("POST", "/api/v1/reviews/question/q_2b7e_c09f/decide") => {
                decided_for_handler.fetch_add(1, Ordering::SeqCst);
                MockReply::json(
                    200,
                    json!({
                        "target_type": "question", "target_id": "q_2b7e_c09f", "status": "approved",
                        "version": 3,
                        "audit_log": {"id": "al_1", "target_type": "question", "target_id": "q_2b7e_c09f",
                                      "action": "decide", "submitted_by": "usr_1", "reviewed_by": "usr_2",
                                      "decision": "approved", "comment": null, "details": {},
                                      "target_version": 3, "created_at": "2027-01-01T00:00:00Z"}
                    }),
                )
            }
            _ => mock_api_p2(req),
        });

        let mut st = AppState::new();
        st.remote.base_url = server.base_url.clone();
        st.remote.username = "demo_user".to_owned();
        st.remote.password = "demo-pass-123".to_owned();
        st.connect_remote();
        assert!(
            wait_state(&mut st, |s| s.remote.is_ready()),
            "connect + fetch_all 应完成"
        );
        let data = st.remote.data.clone().expect("data");
        // 首屏 fetch_all 已拉取选题单列表（并标记 loaded）与练习 / 批阅会话列表。
        assert!(data.sheets_loaded);
        assert_eq!(data.sheets.len(), 1);
        assert!(data.practice_sessions.is_empty());
        assert!(data.grading_sessions.is_empty());

        // ---- M-13：进入选题单 → 自动加载第一张详情 → 题量 / 总分来自真实字段 ----
        st.goto(Screen::Sheet);
        assert_eq!(st.screen, Screen::Sheet);
        assert!(st.sheet.loading, "在线进入选题单应发起详情请求");
        assert!(
            wait_state(&mut st, |s| s.sheet.detail.is_some() && !s.sheet.loading),
            "选题单详情应到达"
        );
        let d = st.sheet.detail.clone().expect("sheet detail");
        assert_eq!(d.id, "sheet_1");
        assert_eq!(d.title, "真实选题单");
        assert_eq!(d.items.len(), 2);
        assert_eq!(d.total_score(), 11.0);
        assert!(st.sheet.error.is_none());
        assert_eq!(st.sheet_count(), 1);
        let detail_req = server
            .requests()
            .into_iter()
            .find(|r| r.method == "GET" && r.path == "/api/v1/selection-sheets/sheet_1")
            .expect("选题单详情请求");
        assert_eq!(
            detail_req.header("authorization"),
            Some("Bearer tok-e2e-secret")
        );
        // 刷新到列表：多张时切换会重新拉详情。
        st.sheet_select(0);
        assert!(wait_state(&mut st, |s| s.sheet.detail.is_some() && !s.sheet.loading));

        // ---- M-17：进入拍照录入 → 只读最近批次（updated_at 最新）→ 真实页 ----
        st.goto(Screen::Ingest);
        assert!(st.ingest.loading, "在线进入录入应只读拉取最近批次");
        assert!(
            wait_state(&mut st, |s| s.ingest.real.is_some() && !s.ingest.loading),
            "最近录入批次应到达"
        );
        let b = st.ingest.real.clone().expect("real batch");
        assert_eq!(b.id, "batch_1", "应取 updated_at 最新的批次");
        assert_eq!(b.title, "真实批次");
        assert_eq!(b.pages.len(), 1);
        assert_eq!(b.pages[0].status, "recognized");
        assert_eq!(b.pages[0].item_count, 1);
        assert!(st.ingest.error.is_none());
        assert!(
            server
                .requests()
                .iter()
                .any(|r| r.method == "GET" && r.path == "/api/v1/ingest/batches/batch_1"),
            "应读取最新批次详情"
        );
        assert!(
            !server
                .requests()
                .iter()
                .any(|r| r.method == "GET" && r.path == "/api/v1/ingest/batches/batch_old"),
            "不应读取旧批次详情"
        );

        // ---- M-18：进入待审 → include_meta=true 列表 → 通过 → POST decide → 刷新为空 ----
        st.goto(Screen::Review);
        assert!(st.review.loading, "在线进入待审应拉取列表");
        assert!(
            wait_state(&mut st, |s| s.review.loaded
                && !s.review.loading
                && s.review.items.len() == 1),
            "待审列表应到达"
        );
        let it = st.review_current().cloned().expect("pending item");
        assert_eq!(it.target_type, "question");
        assert_eq!(it.target_id, "q_2b7e_c09f");
        assert_eq!(it.status, "pending_review");
        assert_eq!(it.version, 2);
        assert_eq!(it.title.as_deref(), Some("自编标题"));
        assert!(it.summary.is_none());
        assert!(st.review.error.is_none());
        let pending_req = server
            .requests()
            .into_iter()
            .find(|r| r.method == "GET" && r.path == "/api/v1/reviews/pending")
            .expect("待审列表请求");
        assert!(
            pending_req.query.contains("include_meta=true"),
            "{}",
            pending_req.query
        );
        assert!(
            pending_req.query.contains("limit=50"),
            "{}",
            pending_req.query
        );
        let (is_admin, _, who, is_self) = st.review_identity();
        assert!(is_admin && who == "demo_user" && !is_self);
        assert!(st.review_can_decide());

        st.review_decide("approved");
        assert!(st.review.deciding);
        assert!(
            wait_state(&mut st, |s| !s.review.deciding && s.review.items.is_empty()),
            "决定成功后应移除本地条目"
        );
        // 成功后自动重新拉取待审列表：等刷新完成（mock 返回空 → 保持空态）。
        assert!(
            wait_state(&mut st, |s| s.review.loaded
                && !s.review.loading
                && s.review.items.is_empty()),
            "成功决定后应重新拉取待审列表"
        );
        assert!(st.toast.text().contains("已通过"), "{}", st.toast.text());
        assert!(st.remote.is_ready(), "审核决定流程不能断开连接");
        let reqs = server.requests();
        let post = reqs
            .iter()
            .find(|r| r.method == "POST" && r.path == "/api/v1/reviews/question/q_2b7e_c09f/decide")
            .expect("POST decide 请求");
        assert_eq!(post.json_body(), json!({"decision": "approved"}));
        assert_eq!(post.header("authorization"), Some("Bearer tok-e2e-secret"));
        // 成功后重新拉取列表（再次 GET pending）：mock 返回空 → 空态保持。
        let pending_gets = reqs
            .iter()
            .filter(|r| r.method == "GET" && r.path == "/api/v1/reviews/pending")
            .count();
        assert!(
            pending_gets >= 2,
            "成功决定后应重新拉取待审列表（实际 {pending_gets} 次）"
        );
        assert!(st.review.loaded && !st.review.loading);
        assert!(st.review.items.is_empty());
        assert!(!st.review_can_decide());

        // ---- M-15：进入我的行囊 → 只读拉取练习 / 批阅会话列表 → 真实统计 ----
        st.goto(Screen::Bag);
        assert!(st.bag.activity_loaded, "在线进入行囊应发起 LoadBagActivity");
        assert!(
            wait_state(&mut st, |s| {
                s.remote.data.as_ref().is_some_and(|d| {
                    !d.practice_sessions.is_empty() && !d.grading_sessions.is_empty()
                })
            }),
            "会话列表应到达"
        );
        let view = crate::pages::bag::build_view(&st);
        assert!(view.is_real);
        assert_eq!(view.practice_done, 1, "只计 finished 的练习会话");
        assert_eq!(view.grading_done, 1, "只计 finalized 的批阅会话");
        // 只拉一次：再次进入不重复请求（activity_loaded）。
        let before = server
            .requests()
            .iter()
            .filter(|r| r.path == "/api/v1/practice/sessions")
            .count();
        st.goto(Screen::Home);
        st.goto(Screen::Bag);
        thread::sleep(Duration::from_millis(60));
        st.poll_remote();
        let after = server
            .requests()
            .iter()
            .filter(|r| r.path == "/api/v1/practice/sessions")
            .count();
        assert_eq!(before, after, "同一连接内只读拉一次会话列表");
        assert!(st.remote.is_ready());
    }
    // ---- 2027-01-01 自检自修：系统返回键 / 本机持久化 / 真实写接口（M-12 / M-17 / M-18）----

    #[test]
    fn system_back_closes_overlay_then_walks_history_then_exits() {
        let mut st = AppState::new();
        // 顶层首页无浮层 → Exit（界面层收到后发 ViewportCommand::Close）。
        assert_eq!(st.screen, Screen::Home);
        assert_eq!(st.system_back(), BackAction::Exit);
        // 首页抽屉优先关闭（不切屏）。
        st.open_star(0);
        assert!(st.drawer_open);
        assert_eq!(st.system_back(), BackAction::Overlay);
        assert!(!st.drawer_open);
        assert_eq!(st.screen, Screen::Home);
        assert_eq!(st.system_back(), BackAction::Exit);

        // 多级历史：Home → Notes → Paimon；返回键逐级回退。
        st.goto(Screen::Notes);
        st.goto(Screen::Paimon);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Notes);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Home);
        assert_eq!(st.system_back(), BackAction::Exit);

        // 页内子视图：万卷库 → 题型卡详情 → 系统返回先回列表，再回上一页。
        st.goto(Screen::Library);
        st.library_open("qt_x".to_owned());
        assert_eq!(st.system_back(), BackAction::Overlay);
        assert!(st.library.open_id.is_none());
        assert_eq!(st.screen, Screen::Library);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Home);

        // 确认弹窗优先于页面返回。
        st.goto(Screen::Focus);
        st.quiz_exit_confirm = true;
        assert_eq!(st.system_back(), BackAction::Overlay);
        assert!(!st.quiz_exit_confirm);
        assert_eq!(st.screen, Screen::Focus);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Home);

        // 离线示例的三枚浮层也优先关闭：行囊「更多入口」面板 / 待审「看详情」浮层 / 切题落图第二步。
        st.goto(Screen::Bag);
        st.bag.entries_open = true;
        assert_eq!(st.system_back(), BackAction::Overlay);
        assert!(!st.bag.entries_open);
        st.goto(Screen::Review);
        st.review_open_detail();
        assert!(st.review.detail_open);
        assert_eq!(st.system_back(), BackAction::Overlay);
        assert!(!st.review.detail_open);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Bag);
        st.goto(Screen::Extract);
        st.extract.step = ExtractStep::Map;
        assert_eq!(st.system_back(), BackAction::Overlay);
        assert_eq!(st.extract.step, ExtractStep::Result);
        assert_eq!(st.screen, Screen::Extract);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Bag);

        // 兜底：没有历史时按静态层级返回（直接进 P2 页 → 回行囊）。
        let mut bare = AppState::new();
        bare.screen = Screen::Review;
        assert_eq!(bare.system_back(), BackAction::Page);
        assert_eq!(bare.screen, Screen::Bag);

        // 顶栏返回按钮与历史栈同步：按钮回退后，系统返回不会退回已离开的页面。
        let mut st = AppState::new();
        st.goto(Screen::Sheet);
        st.back();
        assert_eq!(st.screen, Screen::Bag);
        assert_eq!(st.history_len(), 0);
        assert_eq!(st.system_back(), BackAction::Page);
        assert_eq!(st.screen, Screen::Home);
        assert_eq!(st.system_back(), BackAction::Exit);
    }

    fn temp_data_dir(tag: &str) -> PathBuf {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        std::env::temp_dir().join(format!("q1app-state-{tag}-{}-{nanos}", std::process::id()))
    }

    #[test]
    fn starcard_progress_persists_and_restores_from_data_dir() {
        let dir = temp_data_dir("star");
        // 无数据目录：只在内存，不落盘。
        let mut mem = AppState::new_with_data_dir(None);
        mem.star_mark(true);
        assert_eq!(mem.star.index, 1);
        assert!(!dir.exists(), "无数据目录不创建任何文件");

        // 带数据目录：记住 / 跳过 / 当前位置都落盘。
        let mut st = AppState::new_with_data_dir(Some(dir.clone()));
        st.star_mark(true); // 第 1 张记住 → 第 2 张
        st.star_mark(false); // 第 2 张跳过（待记）→ 第 3 张
        st.star_mark(true); // 第 3 张记住 → 第 4 张
        assert_eq!(st.star.index, 3);
        assert_eq!(st.star.remembered(), 2);
        let file = dir.join(crate::storage::STAR_FILE);
        assert!(file.exists(), "starcard_progress.json 应写入");

        // 模拟应用重启：重新构造后恢复进度。
        let mut restored = AppState::new_with_data_dir(Some(dir.clone()));
        assert_eq!(restored.star.index, 3);
        assert_eq!(restored.star.marks[0], StarMark::Remembered);
        assert_eq!(restored.star.marks[1], StarMark::Pending);
        assert_eq!(restored.star.marks[2], StarMark::Remembered);
        assert_eq!(restored.star.remembered(), 2);
        assert_eq!(restored.star.pending(), 6);
        // 进入 M-10 不再重置进度（goto(StarCard) 保留恢复的进度）。
        restored.goto(Screen::StarCard);
        assert_eq!(restored.star.index, 3);
        // 「再来一组」：重置并写盘。
        restored.star_restart();
        assert_eq!(restored.star.index, 0);
        assert_eq!(restored.star.remembered(), 0);
        let again = AppState::new_with_data_dir(Some(dir.clone()));
        assert_eq!(again.star.index, 0);
        assert_eq!(again.star.remembered(), 0);

        // 全部翻完：done 也持久化。
        let mut st = AppState::new_with_data_dir(Some(dir.clone()));
        for _ in 0..8 {
            st.star_mark(true);
        }
        assert!(st.star.done);
        let done = AppState::new_with_data_dir(Some(dir.clone()));
        assert!(done.star.done);
        assert_eq!(done.star.remembered(), 8);

        // 损坏文件 / 结构非法：静默忽略、保持默认（不 panic）。
        std::fs::write(dir.join(crate::storage::STAR_FILE), "{broken").expect("write");
        let fallback = AppState::new_with_data_dir(Some(dir.clone()));
        assert_eq!(fallback.star.index, 0);
        assert_eq!(fallback.star.remembered(), 0);
        assert!(!fallback.star.done);
        std::fs::write(
            dir.join(crate::storage::STAR_FILE),
            r#"{"marks":["remembered"],"index":99}"#,
        )
        .expect("write");
        let bad_shape = AppState::new_with_data_dir(Some(dir.clone()));
        assert_eq!(bad_shape.star.index, 0, "marks 长度不对 → 整份进度忽略");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn bag_state_persists_retest_and_entries_panel() {
        let dir = temp_data_dir("bag");
        let mut st = AppState::new_with_data_dir(Some(dir.clone()));
        st.bag_toggle_entries();
        st.bag_take_retest(2);
        assert_eq!(st.bag.retest, Some(2));
        assert!(st.bag.entries_open);
        assert!(
            dir.join(crate::storage::BAG_FILE).exists(),
            "bag_state.json 应写入"
        );
        let restored = AppState::new_with_data_dir(Some(dir.clone()));
        assert_eq!(restored.bag.retest, Some(2));
        assert!(restored.bag.entries_open);
        // 再点同一行 → 放回（持久化 None）。
        let mut st = AppState::new_with_data_dir(Some(dir.clone()));
        st.bag_take_retest(2);
        assert_eq!(st.bag.retest, None);
        let back = AppState::new_with_data_dir(Some(dir.clone()));
        assert_eq!(back.bag.retest, None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn review_pending_submitter_id_blocks_self_before_any_request() {
        let mut st = connected_state(Some(sample_data()));
        st.remote.user_id = "usr_self".to_owned();
        st.handle_remote_event(RemoteEvent::PendingReviews {
            items: vec![
                json!({"target_type": "question", "target_id": "q_mine", "status": "pending_review",
                       "version": 1, "updated_at": "2027-01-01T10:00:00Z",
                       "title": "我提交的题", "summary": "摘要",
                       "submitted_by": "usr_self", "submitted_by_name": "阿星"}),
                json!({"target_type": "question", "target_id": "q_other", "status": "pending_review",
                       "version": 1, "updated_at": "2027-01-01T10:00:00Z",
                       "title": "别人提交的题", "summary": "摘要",
                       "submitted_by": "usr_other", "submitted_by_name": "小光"}),
            ],
        });
        assert_eq!(st.review.items.len(), 2);
        assert_eq!(st.review.items[0].submitter_name.as_deref(), Some("阿星"));
        // 第 1 条：submitted_by == 当前登录用户 id → 提前判自审、按钮置灰（不必等 403）。
        let (is_admin, _, _, is_self) = st.review_identity();
        assert!(is_admin);
        assert!(is_self, "submitted_by == 当前用户 id → 自审");
        assert!(!st.review_can_decide());
        let before = st.review.items.len();
        st.review_decide("approved");
        assert_eq!(st.review.items.len(), before, "自审不发请求、不移除条目");
        assert!(!st.review.deciding);
        assert!(st.toast.text().contains("不能审核自己提交的内容"));
        // 第 2 条：非本人提交 → 可决定。
        assert!(st.review_step(1));
        let (_, _, _, is_self) = st.review_identity();
        assert!(!is_self);
        assert!(st.review_can_decide());
    }

    #[test]
    fn library_add_to_sheet_writes_item_over_real_api() {
        let server = MockServer::start(|req| match (req.method.as_str(), req.path.as_str()) {
            ("GET", "/api/v1/selection-sheets") => MockReply::json(
                200,
                json!({"items": [{"id": "sh_1", "title": "动量守恒 · 周末小卷", "status": "draft",
                        "item_count": 1, "updated_at": "2027-01-01T10:00:00Z"}],
                    "next_cursor": null, "total": 1}),
            ),
            ("GET", "/api/v1/selection-sheets/sh_1") => MockReply::json(
                200,
                json!({"id": "sh_1", "title": "动量守恒 · 周末小卷", "status": "draft",
                    "item_count": 1, "updated_at": "2027-01-01T10:00:00Z",
                    "items": [{"question_id": "q_1", "order": 1, "added_at": "",
                        "question": {"id": "q_1", "subject": "physics", "question_form": "choice",
                            "difficulty": "basic", "stem": {"text": "题干一"}, "estimated_score": 3.0}}]}),
            ),
            ("POST", "/api/v1/selection-sheets/sh_1/items") => MockReply::json(
                200,
                json!({"id": "sh_1", "title": "动量守恒 · 周末小卷", "status": "draft",
                    "item_count": 2, "updated_at": "2027-01-01T10:05:00Z",
                    "items": [
                        {"question_id": "q_1", "order": 1, "added_at": "",
                         "question": {"id": "q_1", "subject": "physics", "question_form": "choice",
                            "difficulty": "basic", "stem": {"text": "题干一"}, "estimated_score": 3.0}},
                        {"question_id": "q_2", "order": 2, "added_at": "",
                         "question": {"id": "q_2", "subject": "physics", "question_form": "solution",
                            "difficulty": "medium", "stem": {"text": "题干二"}, "estimated_score": 8.0}}]}),
            ),
            _ => mock_api(req),
        });
        let mut st = AppState::new();
        st.remote.base_url = server.base_url.clone();
        st.remote.username = "demo_user".to_owned();
        st.remote.password = "demo-pass-123".to_owned();
        st.connect_remote();
        assert!(wait_state(&mut st, |s| s.remote.is_ready()));
        // 首屏已拉取到本人选题单列表。
        assert_eq!(st.sheet_list_ids(), vec!["sh_1".to_owned()]);

        // 离线（未连接）时：不假装写入，只提示先连接。
        let mut offline = AppState::new();
        offline.library_add_to_sheet(&["q_1".to_owned()], "碰撞中的动量守恒");
        assert!(offline.toast.text().contains("未连接服务端"));
        // 没有典型题：只提示。
        st.library_add_to_sheet(&[], "空题型卡");
        assert!(st.toast.text().contains("还没有典型题"));

        // 真实写：题型卡的第一道典型题 → POST /selection-sheets/sh_1/items（Bearer）。
        st.library_add_to_sheet(&["q_1".to_owned(), "q_2".to_owned()], "碰撞中的动量守恒");
        assert!(
            wait_request(
                &server,
                &mut st,
                "POST",
                "/api/v1/selection-sheets/sh_1/items"
            ),
            "应发出加入选题单请求"
        );
        let add_req = server
            .requests()
            .into_iter()
            .find(|r| r.method == "POST" && r.path == "/api/v1/selection-sheets/sh_1/items")
            .expect("add req");
        assert_eq!(add_req.json_body()["question_id"], "q_1");
        assert!(
            add_req
                .header("authorization")
                .is_some_and(|h| h.starts_with("Bearer ")),
            "应带 Bearer 会话"
        );
        // 服务端返回最新详情 → toast + 列表 item_count 更新。
        assert!(
            wait_state(&mut st, |s| s.toast.text().contains("已加入选题单")),
            "成功提示应到达"
        );
        let listed = st
            .remote
            .data
            .as_ref()
            .and_then(|d| d.sheets.first())
            .and_then(|s| s.get("item_count"))
            .and_then(Value::as_u64);
        assert_eq!(listed, Some(2), "列表 item_count 随返回详情更新");

        // 打开该选题单详情（M-13）；再点加入 → 当前打开的详情随之刷新为 2 条。
        st.sheet_open("sh_1");
        assert!(wait_state(&mut st, |s| {
            s.sheet.detail.as_ref().is_some_and(|d| d.id == "sh_1")
        }));
        assert_eq!(st.sheet.detail.as_ref().map(|d| d.items.len()), Some(1));
        st.library_add_to_sheet(&["q_2".to_owned()], "碰撞中的动量守恒");
        assert!(wait_state(&mut st, |s| {
            s.sheet
                .detail
                .as_ref()
                .is_some_and(|d| d.items.len() == 2 && d.item_count == 2)
        }));

        // 失败路径：错误事件只提示，不假装已写入、不影响连接。
        st.handle_remote_event(RemoteEvent::SheetItemError(
            "服务端错误 HTTP 404 [QUESTION_NOT_FOUND]: not found".to_owned(),
        ));
        assert!(st.toast.text().contains("加入选题单失败"));
        assert!(st.remote.is_ready());
    }

    #[test]
    fn ingest_retry_posts_recognize_and_refreshes_page_status() {
        use std::sync::Arc;
        use std::sync::atomic::{AtomicBool, Ordering};
        let recognized = Arc::new(AtomicBool::new(false));
        let flag = recognized.clone();
        let server = MockServer::start(move |req| match (req.method.as_str(), req.path.as_str()) {
            ("GET", "/api/v1/ingest/batches") => MockReply::json(
                200,
                json!({"items": [{"id": "b_1", "title": "周末错题整理", "subject": "physics",
                        "status": "open", "updated_at": "2027-01-01T10:00:00Z"}],
                    "next_cursor": null}),
            ),
            ("GET", "/api/v1/ingest/batches/b_1") => {
                let done = flag.load(Ordering::SeqCst);
                MockReply::json(
                    200,
                    json!({
                        "id": "b_1", "title": "周末错题整理", "subject": "physics", "status": "open",
                        "updated_at": "2027-01-01T10:00:00Z",
                        "pages": [{"id": "pg_fail", "batch_id": "b_1", "asset_id": "asset_1",
                            "page_no": 1, "status": if done { "recognized" } else { "failed" },
                            "recognizer": "mock", "job_id": null,
                            "error": if done { Value::Null } else { json!("RECOGNITION_FAILED") },
                            "version": 1}],
                        "items": [{"id": "it_1", "page_id": "pg_fail"}]
                    }),
                )
            }
            ("POST", "/api/v1/ingest/pages/pg_fail/recognize") => {
                flag.store(true, Ordering::SeqCst);
                MockReply::json(
                    200,
                    json!({"page": {"id": "pg_fail", "status": "recognized"},
                        "job_id": "job_1", "items": []}),
                )
            }
            _ => mock_api(req),
        });
        let mut st = AppState::new();
        st.remote.base_url = server.base_url.clone();
        st.remote.username = "demo_user".to_owned();
        st.remote.password = "demo-pass-123".to_owned();
        st.connect_remote();
        assert!(wait_state(&mut st, |s| s.remote.is_ready()));
        st.goto(Screen::Ingest);
        assert!(
            wait_state(&mut st, |s| s.ingest.real.is_some() && !s.ingest.loading),
            "最近批次应载入"
        );
        let real = st.ingest.real.clone().expect("real batch");
        assert!(
            real.pages
                .iter()
                .any(|p| p.id == "pg_fail" && p.status == "failed"),
            "应看到失败页"
        );

        // 重试识别：真实失败页 → POST /ingest/pages/pg_fail/recognize。
        st.ingest_retry_failed();
        assert_eq!(st.ingest.recognizing.as_deref(), Some("pg_fail"));
        assert!(
            wait_state(&mut st, |s| {
                s.ingest.recognizing.is_none()
                    && s.ingest.real.as_ref().is_some_and(|b| {
                        b.pages
                            .iter()
                            .any(|p| p.id == "pg_fail" && p.status == "recognized")
                    })
            }),
            "识别后批次详情应刷新为 recognized"
        );
        assert!(
            server
                .requests()
                .iter()
                .any(|r| r.method == "POST" && r.path == "/api/v1/ingest/pages/pg_fail/recognize")
        );
        // 失败路径：PageRecognizeError → 清在途、toast 提示、连接仍在。
        st.ingest.recognizing = Some("pg_fail".to_owned());
        st.handle_remote_event(RemoteEvent::PageRecognizeError {
            page_id: "pg_fail".to_owned(),
            message: "服务端错误 HTTP 500 [RECOGNITION_FAILED]: boom".to_owned(),
        });
        assert!(st.ingest.recognizing.is_none());
        assert!(st.toast.text().contains("重试识别失败"));
        assert!(st.remote.is_ready());
    }
}
