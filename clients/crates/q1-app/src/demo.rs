//! 自编演示数据（与已批准 P0 效果图一致的虚构内容；不含真实教辅、真实题库或用户数据）。
//!
//! 全部题目、知识点描述、采分点、分数、账号、ID 均为自编示例。

use q1_ui::starmap::{EdgeKind, NodeKind, StarEdge, StarMap, StarNode};

use crate::remote::{RemoteEchoItem, RemoteFlowStep, RemotePendingReview, RemoteQuestionType};

/// 一个星点详情（演示）。
pub struct StarDetail {
    /// 标题。
    pub title: &'static str,
    /// 副标题（选必一 · 第一章 · 考频 高 · 难度 中 · 上次练习 3 天前）。
    pub meta: &'static str,
    /// 教学路径四态：(标签, 是否当前)。
    pub path: [(&'static str, bool); 4],
    /// 概念。
    pub concept: &'static str,
    /// 公式。
    pub formula: &'static str,
    /// 适用条件。
    pub conditions: &'static str,
    /// 常见误区。
    pub mistakes: &'static str,
    /// 出处签。
    pub source_tag: &'static str,
    /// 关联星点：(分组, 若干名称)。
    pub related: [(&'static str, &'static [&'static str]); 6],
    /// 掌握度百分比。
    pub mastery: u32,
    /// 回响错题数。
    pub echo_count: u32,
    /// 我的笔记数。
    pub note_count: u32,
}

/// 动量守恒星点详情（演示）。
pub const MOMENTUM_DETAIL: StarDetail = StarDetail {
    title: "动量守恒",
    meta: "选必一 · 第一章 · 考频 高 · 难度 中 · 上次练习 3 天前",
    path: [
        ("已学", false),
        ("在学", true),
        ("跳过", false),
        ("待补", false),
    ],
    concept: "系统不受外力或所受外力之和为零时，总动量保持不变。",
    formula: "m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′（ΣF外 = 0）",
    conditions: "内力远大于外力时近似成立；碰撞、爆炸、反冲。",
    mistakes: "碰撞过程中动能一定守恒（错误：碰后粘在一起时动能转成内能，机械能不守恒）。",
    source_tag: "A 级 · 已核验 · 自编示例",
    related: [
        ("前置", &["牛顿运动定律", "动能定理"]),
        ("后继", &["碰撞", "反冲"]),
        ("易混", &["机械能守恒"]),
        ("跨章", &["矢量运算"]),
        ("方法", &["守恒思想", "连接体"]),
        ("", &[]),
    ],
    mastery: 42,
    echo_count: 3,
    note_count: 2,
};

/// 手机星图演示数据（归一化坐标 0..1）。
pub fn star_map() -> StarMap {
    let node =
        |x: f32, y: f32, label: &str, sub: Option<&str>, kind: NodeKind, major: bool| StarNode {
            x,
            y,
            label: label.to_owned(),
            sub: sub.map(str::to_owned),
            kind,
            major,
        };
    let nodes = vec![
        node(0.50, 0.46, "动量守恒", None, NodeKind::Learning, true),
        node(0.17, 0.20, "牛顿运动定律", None, NodeKind::Normal, true),
        node(0.22, 0.62, "动能定理", None, NodeKind::Normal, false),
        node(0.72, 0.24, "碰撞", None, NodeKind::Normal, false),
        node(0.88, 0.40, "反冲", None, NodeKind::Normal, false),
        node(0.76, 0.66, "机械能守恒", None, NodeKind::Cross, true),
        node(0.10, 0.44, "矢量运算", None, NodeKind::Cross, false),
        node(0.40, 0.80, "守恒思想", None, NodeKind::Normal, false),
        node(0.62, 0.86, "连接体", None, NodeKind::Cross, false),
        node(0.86, 0.10, "动量定理", None, NodeKind::Normal, false),
        node(0.30, 0.36, "冲量", None, NodeKind::Normal, false),
        node(0.92, 0.88, "必修三", None, NodeKind::Mist, false),
        node(0.08, 0.86, "简谐运动图像", None, NodeKind::Mist, false),
        node(0.62, 0.10, "弹性碰撞", None, NodeKind::Skip, false),
    ];
    let edges = vec![
        StarEdge {
            a: 0,
            b: 1,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 0,
            b: 2,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 0,
            b: 3,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 0,
            b: 6,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 0,
            b: 7,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 0,
            b: 8,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 0,
            b: 5,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 0,
            b: 10,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 1,
            b: 10,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 1,
            b: 6,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 2,
            b: 5,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 3,
            b: 4,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 3,
            b: 9,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 3,
            b: 13,
            kind: EdgeKind::Skip,
        },
        StarEdge {
            a: 4,
            b: 9,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 5,
            b: 11,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 7,
            b: 8,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 2,
            b: 12,
            kind: EdgeKind::Skip,
        },
        StarEdge {
            a: 3,
            b: 5,
            kind: EdgeKind::Cross,
        },
    ];
    StarMap { nodes, edges }
}

/// 笔记页：一条个人批注。
pub const NOTE_1_TIME: &str = "今天 22:12 · 手写 · 个人批注";
/// 笔记 1 正文。
pub const NOTE_1_BODY: &str = "先选系统，再判受力。把两个木块看成一个系统，摩擦是内力，方向别错，整题就成。上次就是漏了地面摩擦。";
/// 笔记 1 附件。
pub const NOTE_1_ATTACH: &str = "手写附件 · 1 页";

/// 笔记页：错题记录。
pub const NOTE_2_TIME: &str = "昨天 21:05 · 拍错题 · 回响 · 原题";
/// 错题记录正文。
pub const NOTE_2_BODY: &str =
    "自编示例：光滑水平面上，A 以 3 m/s 撞上静止的 B，碰后两物共速。求 B 的质量范围。";

/// AI 增补草稿正文。
pub const AI_DRAFT_BODY: &str = "系统动量守恒只说明「总动量不变」。碰撞中若两物粘在一起，动能会转成内能，这时机械能不守恒，不能直接套机械能守恒式。";
/// diff 删除行（−）。
pub const AI_DIFF_MINUS: &str = "碰撞过程中动能一定守恒。";
/// diff 新增行（＋）。
pub const AI_DIFF_PLUS: &str = "碰后粘在一起时，动能转成内能，机械能不守恒。";
/// AI 草稿依据行。
pub const AI_DRAFT_BASIS: &str = "依据：星点「动量守恒」知识总结 · 适用条件；出处签 自编示例。";

/// 问派蒙：上下文 chip。
pub const PAIMON_CHIPS: [&str; 2] = ["动量守恒 · 知识总结第 2 段", "我的笔记 · 手写一条"];
/// 问派蒙：用户提问。
pub const PAIMON_QUESTION: &str = "就这个问：这里为什么不能直接用动能定理？";
/// 问派蒙：AI 回答。
pub const PAIMON_ANSWER: &str = "动能定理的量是单个物体的动能变化；动量守恒看的是系统总动量，内力在系统里互相抵消。连接体里内力做功不为零，所以两条式子不能互换。";
/// 问派蒙：依据行。
pub const PAIMON_BASIS: &str = "依据：星点「动量守恒」知识总结 · 适用条件一条；出处签 自编示例";
/// 问派蒙：建议动作。
pub const PAIMON_ACTIONS: [&str; 4] = ["＋ 增补知识", "拆题", "改笔记", "出变式"];

/// 批改结果：一道采分点。
#[derive(Clone, Copy)]
pub struct GradingPointDemo {
    /// 采分点名称。
    pub name: &'static str,
    /// 作答摘要。
    pub summary: &'static str,
    /// 状态文字（命中 / 漏点 / 我来定）。
    pub status: &'static str,
    /// 得分文字（如 "2/2"）。
    pub score: &'static str,
    /// 状态类别：0=命中 1=漏点 2=存疑。
    pub kind: u8,
    /// 满分。
    pub max: u8,
}

/// 批改结果：5 个采分点（演示）。
pub const GRADING_POINTS: [GradingPointDemo; 5] = [
    GradingPointDemo {
        name: "判定系统合外力为零",
        summary: "写出了系统与合外力判断",
        status: "命中",
        score: "2/2",
        kind: 0,
        max: 2,
    },
    GradingPointDemo {
        name: "标明正方向",
        summary: "规定向右为正",
        status: "命中",
        score: "1/1",
        kind: 0,
        max: 1,
    },
    GradingPointDemo {
        name: "列出动量守恒式",
        summary: "缺 m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′",
        status: "漏点",
        score: "0/2",
        kind: 1,
        max: 2,
    },
    GradingPointDemo {
        name: "碰后共速的说明",
        summary: "只写了数值，未说明「碰后两物共速」",
        status: "我来定",
        score: "存疑 · 2 分待定",
        kind: 2,
        max: 2,
    },
    GradingPointDemo {
        name: "结果与单位",
        summary: "v = 2 m/s，数值与单位齐全",
        status: "命中",
        score: "1/1",
        kind: 0,
        max: 1,
    },
];

/// 批阅笺：错因归类。
pub const ERROR_TAGS: [&str; 4] = ["概念不清", "表达不规范", "公式记错", "审题失误"];
/// 批阅笺：建议写法。
pub const SUGGESTED_ANSWER: &str = "取 A、B 为系统，水平方向合外力为零，规定向右为正。碰后两物共速 v：2×3 + 1×0 = (2+1)v，解得 v = 2 m/s。";

/// 逐点批阅（第 4 采分点）：说明。
pub const POINT4_DESC: &str = "写明碰后两物粘在一起、具有共同速度 v；只写数值不给分。";
/// 逐点批阅：作答片段。
pub const POINT4_SNIPPET: &str = "2×3 = (2+1)v，碰后共速";
/// 逐点批阅：AI 依据。
pub const POINT4_BASIS: &str = "依据：细则第 4 点 · 人工复核后留痕";

/// 刷题（M-08）：学科与知识点。
pub const QUIZ_SUBJECT: &str = "物理 · 机械能守恒";
/// 刷题（M-08）：题干。
pub const QUIZ_STEM: &str = "质量 2 kg 的物块从高 1.8 m 的光滑斜面顶端由静止下滑，到达水平面后继续运动。求物块到达斜面底端时的速度大小，并说明下滑过程中机械能是否守恒。（g 取 10 m/s²）";
/// 刷题（M-08）：四个选项。
pub const QUIZ_OPTIONS: [&str; 4] = [
    "A　4 m/s，机械能守恒",
    "B　6 m/s，机械能守恒",
    "C　4 m/s，机械能不守恒",
    "D　6 m/s，机械能不守恒",
];

/// 沙漏（M-09）：当前任务。
pub const HOURGLASS_TASK: &str = "物理 · 回响原题 · 10 题 · 在学 · 本轮 25:00 · 已专注 6:40";
/// 沙漏：结束以后小结提示。
pub const HOURGLASS_SUMMARY_HINT: &str =
    "写一句小结：做了几题、卡在哪；可关联到某题或某星点，计入今日专注时长。";

/// 今日任务浮卡数据：(标题, 副标题)。
pub const TODAY_TASKS: [(&str, &str); 3] = [
    ("回响待重做", "2 题"),
    ("热身小练", "5 题"),
    ("冒险沙漏", "25 分钟"),
];

// ============================================================================
// P1 演示数据（M-10 星卡 / M-11 热身小练 / M-12 题型卡 / M-14 回响）
// 全部自编、仅本地演示；不含真实教辅、题库或用户数据，不写入服务端。
// ============================================================================

/// 星卡组名（M-10）。
pub const STAR_GROUP: &str = "动量守恒 · 星卡组";

/// 一张星卡演示数据（来源标签 + 自编问答 + 易错 + 依据）。
pub struct StarCardDemo {
    /// 来源标签（题型卡名，自编演示）。
    pub source: &'static str,
    /// 问题（卡正面）。
    pub question: &'static str,
    /// 答案要点（卡背面）。
    pub answer: &'static str,
    /// 易错提示。
    pub pitfall: &'static str,
    /// 依据行。
    pub basis: &'static str,
}

/// M-10 星卡演示卡组：8 张，围绕物理动量 / 机械能 / 振动自编（问题与答案均为演示内容）。
pub const STAR_CARDS: [StarCardDemo; 8] = [
    StarCardDemo {
        source: "碰撞中的动量守恒",
        question: "“碰撞”类题目，\n第一步该先看什么？",
        answer: "先看动量：选系统 → 判外力 → 定正方向。",
        pitfall: "把「内力远大于外力」当成「合外力为零」；漏判地面摩擦；不先规定正方向。",
        basis: "题型卡 v2 · 自编示例 · 归纳依据 3 题",
    },
    StarCardDemo {
        source: "动量定理的矢量性",
        question: "冲量的方向一定和\n动量变化的方向相同吗？",
        answer: "相同。由 Δp = FΔt，冲量方向与动量变化量方向一致，与动量本身的方向不一定相同。",
        pitfall: "把冲量方向当成末动量方向；忽略矢量的正负号。",
        basis: "题型卡 v1 · 自编示例 · 归纳依据 2 题",
    },
    StarCardDemo {
        source: "爆炸与反冲",
        question: "原来静止的物体爆炸成两块，\n为什么两块一定反向运动？",
        answer: "初动量为零，爆炸时内力远大于外力，动量守恒：0 = m₁v₁ + m₂v₂，所以两块速度反向、大小与质量成反比。",
        pitfall: "漏掉「原来静止」的条件；忘记速度要带方向。",
        basis: "题型卡 v1 · 自编示例 · 归纳依据 2 题",
    },
    StarCardDemo {
        source: "碰撞中的动能损失",
        question: "两物体碰后粘在一起，\n为什么机械能不守恒？",
        answer: "完全非弹性碰撞中系统动量守恒，但部分动能转化为内能，机械能减少，不能再用机械能守恒。",
        pitfall: "以为动量守恒就一定有机械能守恒；忘记碰后共速这个条件。",
        basis: "题型卡 v2 · 自编示例 · 归纳依据 3 题",
    },
    StarCardDemo {
        source: "简谐运动的回复力",
        question: "简谐运动中，物体在平衡位置时\n合力为零吗？",
        answer: "为零。平衡位置处位移为零、回复力为零、加速度为零，速度达到最大。",
        pitfall: "把「位移为零」和「速度为零」搞混：速度为零是在最大位移处。",
        basis: "题型卡 v1 · 自编示例 · 归纳依据 2 题",
    },
    StarCardDemo {
        source: "单摆的周期",
        question: "单摆的周期与摆球质量、\n振幅有关吗？",
        answer: "无关。T = 2π√(L/g)，在小角度条件下只与摆长和重力加速度有关。",
        pitfall: "把摆长当成绳长，漏加摆球半径；忽视小角度（约 5° 以内）条件。",
        basis: "题型卡 v1 · 自编示例 · 归纳依据 2 题",
    },
    StarCardDemo {
        source: "弹簧振子的能量",
        question: "弹簧振子经过平衡位置时，\n弹性势能最大吗？",
        answer: "不是。平衡位置处形变量为零，弹性势能最小，动能最大；最大位移处势能最大、动能为零。",
        pitfall: "把平衡位置当成势能最大处；忽略动能与势能的相互转化。",
        basis: "题型卡 v1 · 自编示例 · 归纳依据 2 题",
    },
    StarCardDemo {
        source: "动量守恒的条件",
        question: "系统动量守恒的条件\n是什么？",
        answer: "系统所受合外力为零；或内力远大于外力时近似守恒；或某一方向合外力为零，则该方向动量守恒。",
        pitfall: "只看单个物体受力，不判断系统；漏掉分方向守恒的情形。",
        basis: "题型卡 v2 · 自编示例 · 归纳依据 3 题",
    },
];

/// M-11 限时（秒）：效果图「限时 8:00」。
pub const WARMUP_LIMIT_SECS: f32 = 8.0 * 60.0;
/// M-11 演示选项字母。
pub const WARMUP_KEYS: [&str; 4] = ["A", "B", "C", "D"];

/// 一道热身小练演示题（自编基础题；全部为四选一，答案与解析在本地）。
pub struct WarmupDemoQuestion {
    /// 逐题列表短名。
    pub title: &'static str,
    /// 学科 · 知识点标签。
    pub subject: &'static str,
    /// 题干。
    pub stem: &'static str,
    /// 四个选项（不含字母，字母由 UI 加）。
    pub options: [&'static str; 4],
    /// 正确选项下标（0..=3）。
    pub answer: usize,
    /// 解析（本地自编）。
    pub analysis: &'static str,
    /// 常见错因（本地自编）。
    pub error_hint: &'static str,
    /// 草稿卡已选后的简短推导行（本地自编，效果图同款「本题草稿 · 已存本机」）。
    pub draft: &'static str,
}

/// M-11 热身小练演示题组：5 道自编基础题（第 2 题对应效果图主图，第 4 题为效果图错题）。
pub const WARMUP_QUESTIONS: [WarmupDemoQuestion; 5] = [
    WarmupDemoQuestion {
        title: "碰撞中的动量守恒",
        subject: "物理 · 动量",
        stem: "光滑水平面上，质量 2 kg 的 A 球以 3 m/s 向右运动，与静止的 1 kg B 球发生正碰并粘在一起。碰后两球的共同速度为（　　）",
        options: ["1 m/s", "1.5 m/s", "2 m/s", "3 m/s"],
        answer: 2,
        analysis: "取向右为正，系统动量守恒：2×3 + 1×0 = (2+1)v，解得 v = 2 m/s。",
        error_hint: "忘记用总质量 (m₁+m₂) 作除数，把 6 直接除以 2。",
        draft: "2×3 = (2+1)v → v = 2 m/s",
    },
    WarmupDemoQuestion {
        title: "动量变化量 · 矢量方向",
        subject: "物理 · 动量",
        stem: "质量为 1 kg 的小球以 4 m/s 的速度水平撞上竖直墙壁，反弹后速度大小为 3 m/s。取水平向右为正，碰撞过程中小球的动量变化量为（　　）",
        options: ["−7 kg·m/s", "−1 kg·m/s", "1 kg·m/s", "7 kg·m/s"],
        answer: 0,
        analysis: "取向右为正：初动量 p₀ = +4 kg·m/s，末动量 p = −3 kg·m/s，Δp = p − p₀ = −7 kg·m/s。",
        error_hint: "反弹后速度反向，要先带负号；漏了方向会把变化量算成 −1 或 +1。",
        draft: "取向右为正：p₀ = +4，p = −3 → Δp = −7 kg·m/s",
    },
    WarmupDemoQuestion {
        title: "反冲的速度比",
        subject: "物理 · 动量",
        stem: "静止的火箭模型总质量 3 kg，喷出质量 1 kg 的气体后，气体相对地面的速度大小为 6 m/s、方向向后。火箭模型剩余部分的速度大小为（　　）",
        options: ["2 m/s", "3 m/s", "6 m/s", "9 m/s"],
        answer: 1,
        analysis: "反冲过程动量守恒：0 = 1×(−6) + (3−1)×v，解得 v = 3 m/s。",
        error_hint: "剩余部分的质量是 3−1 = 2 kg，不能直接用总质量 3 kg 去除。",
        draft: "0 = 1×(−6) + (3−1)×v → v = 3 m/s",
    },
    WarmupDemoQuestion {
        title: "碰撞中的动能损失",
        subject: "物理 · 动量",
        stem: "质量为 2 kg 的物块以 3 m/s 向右运动，撞墙后以 2 m/s 向左弹回。取向右为正，碰撞前后动能减少了多少？",
        options: ["0 J", "1 J", "5 J", "9 J"],
        answer: 2,
        analysis: "初动能 ½×2×3² = 9 J，末动能 ½×2×2² = 4 J，减少 9 − 4 = 5 J；动能是标量，只看速度大小。",
        error_hint: "动能是标量，只看速度大小：初速度大小 3 m/s、末速度大小 2 m/s；误把末速度当成 3 m/s 才会算出 0 J。",
        draft: "½×2×3² − ½×2×2² = 9 − 4 = 5 J",
    },
    WarmupDemoQuestion {
        title: "碰后共速的动量",
        subject: "物理 · 动量",
        stem: "质量 1 kg 的小球以 6 m/s 向右运动，与静止的 2 kg 小球发生正碰后粘在一起。碰后系统的总动量为（　　）",
        options: ["2 kg·m/s", "3 kg·m/s", "6 kg·m/s", "18 kg·m/s"],
        answer: 2,
        analysis: "系统所受合外力为零，总动量守恒：碰后总动量 = 碰前总动量 = 1×6 = 6 kg·m/s。",
        error_hint: "动量是守恒量，不需要先求共同速度再乘质量；碰到「粘在一起」也别把总动量重算一遍。",
        draft: "系统动量守恒：p = 1×6 = 6 kg·m/s",
    },
];

fn sv(items: &[&str]) -> Vec<String> {
    items.iter().map(|s| (*s).to_owned()).collect()
}

fn flow_step(step: u32, action: &str, basis: &str, pitfall: Option<&str>) -> RemoteFlowStep {
    RemoteFlowStep {
        step,
        action: action.to_owned(),
        basis: basis.to_owned(),
        pitfall: pitfall.map(str::to_owned),
    }
}

/// M-12 万卷库 · 题型卡演示数据（3 张自编卡；未连接 / 演示模式使用，不冒充服务端数据）。
pub fn question_types() -> Vec<RemoteQuestionType> {
    vec![
        RemoteQuestionType {
            id: "qt_demo01".to_owned(),
            name: "碰撞中的动量守恒".to_owned(),
            subject: "physics".to_owned(),
            applicable_forms: sv(&["choice", "solution"]),
            knowledge_points: sv(&["动量守恒"]),
            thinking_methods: sv(&["守恒思想", "模型建构"]),
            question_signals: sv(&[
                "两物体作用时间极短",
                "只给初末速度或求共同速度",
                "出现「碰撞」「爆炸」「反冲」「恰好不相撞」",
            ]),
            stem_structure: "两物体相互作用，给出碰前速度（或一静一动）".to_owned(),
            known_asked: "已知初速度求共同速度，或求某物体速度 / 方向".to_owned(),
            key_conditions: "系统合外力为零（或内力远大于外力）".to_owned(),
            asking_style: "求速度、判断方向或判断动量是否守恒".to_owned(),
            common_traps: sv(&["漏判地面摩擦", "不规定正方向", "把动能守恒也一起用上"]),
            solution_flow: vec![
                flow_step(
                    1,
                    "选系统",
                    "内力成对出现，系统合外力才决定动量是否守恒",
                    None,
                ),
                flow_step(
                    2,
                    "判外力、定正向",
                    "检查合外力是否为零，规定正方向",
                    Some("漏判地面摩擦"),
                ),
                flow_step(
                    3,
                    "列式代入",
                    "m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′，速度带符号",
                    None,
                ),
            ],
            common_mistakes: sv(&[
                "把「内力远大于外力」当成「合外力为零」",
                "不规定正方向",
                "只写数值不写单位与方向",
                "不说明「碰撞时间极短」的近似条件",
            ]),
            normative_requirements: sv(&["先写明正方向", "速度代入要带符号，结果写清单位与方向"]),
            difficulty_min: "basic".to_owned(),
            difficulty_max: "medium".to_owned(),
            exam_frequency: "high".to_owned(),
            typical_question_ids: sv(&["q_demo01", "q_demo03", "q_demo05"]),
            status: "approved".to_owned(),
            version: 2,
            sources: sv(&["自编示例 · A 级 · 已核验"]),
            ai_generated: true,
            ai_model: String::new(),
            ai_prompt_version: "demo-v1".to_owned(),
            ai_validated: Some(true),
            ai_notes: "演示样例：内容自编，非真实 AI 生成".to_owned(),
            created_at: "2027-01-01T00:00:00Z".to_owned(),
            updated_at: "2027-01-01T00:00:00Z".to_owned(),
        },
        RemoteQuestionType {
            id: "qt_demo02".to_owned(),
            name: "机械能守恒的判断".to_owned(),
            subject: "physics".to_owned(),
            applicable_forms: sv(&["choice", "solution"]),
            knowledge_points: sv(&["机械能守恒"]),
            thinking_methods: sv(&["能量守恒", "条件判断"]),
            question_signals: sv(&["只有重力或弹力做功", "有摩擦或外力做功时需比较能量转化"]),
            stem_structure: "单个物体或系统沿轨道、连接体运动".to_owned(),
            known_asked: "已知初末状态求速度或高度".to_owned(),
            key_conditions: "只有重力或弹力做功，其他力不做功或做功为零".to_owned(),
            asking_style: "判断机械能是否守恒并求速度".to_owned(),
            common_traps: sv(&["把有摩擦当成守恒", "漏算弹簧的弹性势能"]),
            solution_flow: vec![
                flow_step(
                    1,
                    "选研究对象",
                    "明确重力、弹力、摩擦力各自的做功情况",
                    Some("漏掉弹簧的弹力做功"),
                ),
                flow_step(
                    2,
                    "判断是否只有重力或弹力做功",
                    "有摩擦力或其他外力做功时机械能不守恒",
                    Some("把「合外力为零」当成机械能守恒的条件"),
                ),
                flow_step(
                    3,
                    "列机械能守恒式或改用能量守恒",
                    "Eₖ₁ + Eₚ₁ = Eₖ₂ + Eₚ₂，先选零势能面",
                    None,
                ),
            ],
            common_mistakes: sv(&[
                "有摩擦时仍用机械能守恒",
                "漏计弹簧的弹性势能",
                "把动能定理与机械能守恒混用",
            ]),
            normative_requirements: sv(&["先写明守恒条件", "选定零势能面再列式"]),
            difficulty_min: "basic".to_owned(),
            difficulty_max: "medium".to_owned(),
            exam_frequency: "medium".to_owned(),
            typical_question_ids: sv(&["q_demo11", "q_demo12"]),
            status: "approved".to_owned(),
            version: 1,
            sources: sv(&["自编示例 · B 级 · 已核验"]),
            ai_generated: false,
            ai_model: String::new(),
            ai_prompt_version: String::new(),
            ai_validated: None,
            ai_notes: String::new(),
            created_at: "2027-01-01T00:00:00Z".to_owned(),
            updated_at: "2027-01-01T00:00:00Z".to_owned(),
        },
        RemoteQuestionType {
            id: "qt_demo03".to_owned(),
            name: "简谐运动的图像与周期".to_owned(),
            subject: "physics".to_owned(),
            applicable_forms: sv(&["choice", "fill_blank"]),
            knowledge_points: sv(&["简谐运动"]),
            thinking_methods: sv(&["图像法", "模型建构"]),
            question_signals: sv(&["给出振动图像 x–t", "求周期、振幅或某时刻速度方向"]),
            stem_structure: "质点的位移—时间图像（部分或完整波形）".to_owned(),
            known_asked: "已知图像求周期与振幅".to_owned(),
            key_conditions: "横轴为时间、纵轴为位移，图像对应简谐运动".to_owned(),
            asking_style: "读出周期、振幅，判断某时刻速度方向".to_owned(),
            common_traps: sv(&["把相邻零点间距当成一个周期", "把位移为零当成速度为零"]),
            solution_flow: vec![
                flow_step(1, "读坐标轴与单位", "横轴时间、纵轴位移，先统一单位", None),
                flow_step(
                    2,
                    "读振幅与周期",
                    "一个完整波形对应一个周期",
                    Some("把两个相邻零点间距当成一个周期"),
                ),
                flow_step(
                    3,
                    "判断速度方向",
                    "x–t 图像的斜率表示速度",
                    Some("把斜率的正负看反"),
                ),
            ],
            common_mistakes: sv(&[
                "把相邻零点间距当成周期",
                "把最大位移处速度当成最大",
                "忽略单位换算",
            ]),
            normative_requirements: sv(&["先写公式再代入数据", "周期与振幅都带单位"]),
            difficulty_min: "basic".to_owned(),
            difficulty_max: "medium".to_owned(),
            exam_frequency: "low".to_owned(),
            typical_question_ids: sv(&["q_demo21"]),
            status: "draft".to_owned(),
            version: 1,
            sources: sv(&["自编示例 · C 级 · 待核验"]),
            ai_generated: false,
            ai_model: String::new(),
            ai_prompt_version: String::new(),
            ai_validated: None,
            ai_notes: String::new(),
            created_at: "2027-01-01T00:00:00Z".to_owned(),
            updated_at: "2027-01-01T00:00:00Z".to_owned(),
        },
    ]
}

/// M-14 离线演示回响条目（对应效果图 echo_demo03）。
pub fn echo_item() -> RemoteEchoItem {
    RemoteEchoItem {
        id: "echo_demo03".to_owned(),
        question_id: "q_demo03".to_owned(),
        source: "practice".to_owned(),
        stage: 3,
        status: "doing".to_owned(),
        reason: "漏判地面摩擦".to_owned(),
        updated_at: "2026-12-30T22:00:00Z".to_owned(),
    }
}

/// M-14 演示条目标题（自编）。
pub const ECHO_DEMO_TITLE: &str = "碰撞中的动量守恒";
/// M-14 演示条目学科。
pub const ECHO_DEMO_SUBJECT: &str = "物理";

// ============================================================================
// P2 演示数据（M-15 我的行囊 / M-16 拍试卷 → 新星点候选 / M-18 待审演示卡）
// 全部自编虚构，与真实服务端数据脱钩；仅在离线 / 演示分支使用。
// ============================================================================

/// M-15 演示：已解决错题（标题, 副说明）。
pub const BAG_DEMO_SOLVED: [(&str, &str); 3] = [
    (
        "碰撞中的动量守恒",
        "原错题 q_demo03 · 四阶通关\n12-31 22:10",
    ),
    ("滑块—弹簧的最大弹性势能", "四阶通关后复测通过 · 12-30"),
    ("板块模型中的相对位移", "复测通过 · 12-29"),
];

/// M-15 演示：已攻克题型（题型卡名）。
pub const BAG_DEMO_TOPICS: [&str; 4] = [
    "碰撞中的动量守恒",
    "爆炸与反冲模型",
    "单摆周期与图像",
    "轻绳连接体的机械能守恒",
];

/// M-15 演示：里程碑（标题, 时间与方法）。
pub const BAG_DEMO_MILESTONES: [(&str, &str); 3] = [
    ("「动量守恒」四阶通关 · 收进行囊", "12-31 22:10 · 错题 1 道"),
    ("连续 7 天完成今日任务", "12-30 · 里程碑 · 星点 ×3"),
    ("首次点亮「动量守恒」星点", "12-27 · 星点 1 枚"),
];

/// M-15 演示：行囊总览件数（效果图 17 件）。
pub const BAG_DEMO_TOTAL: u32 = 17;
/// M-15 演示：本周新增件数（效果图「本周 +4」）。
pub const BAG_DEMO_WEEK_DELTA: u32 = 4;
/// M-15 本地里程碑「收满 20 件 → 「动量手账 · 银」」的阈值（本地规则，真实 / 演示通用）。
pub const BAG_MILESTONE_GOAL: u32 = 20;

/// M-16 演示：一条知识点归属建议。
pub struct ExtractAssign {
    /// 知识点名。
    pub name: &'static str,
    /// 置信度显示串（如 `0.62`）。
    pub score: &'static str,
}

/// M-16 演示：一道切题结果（自编示例，非真实识别）。
pub struct ExtractCardDemo {
    /// 题号 · 题型（如「第 1 题 · 选择题」）。
    pub heading: &'static str,
    /// 分值显示（如「3 分」）。
    pub score_label: &'static str,
    /// 题干（自编示例）。
    pub stem: &'static str,
    /// 知识点归属建议（置信度从高到低）。
    pub assigns: &'static [ExtractAssign],
    /// 新星点候选标签（仅第 2 题有；空串表示无）。
    pub candidate_label: &'static str,
    /// 归属不确定（第 3 题：待人工指定）。
    pub uncertain: bool,
}

/// 第 1 题（选择题）归属建议。
pub const EXTRACT_ASSIGNS_1: [ExtractAssign; 3] = [
    ExtractAssign {
        name: "动量守恒",
        score: "0.62",
    },
    ExtractAssign {
        name: "碰撞",
        score: "0.55",
    },
    ExtractAssign {
        name: "机械能守恒",
        score: "0.21",
    },
];

/// 第 2 题（解答题）归属建议。
pub const EXTRACT_ASSIGNS_2: [ExtractAssign; 2] = [
    ExtractAssign {
        name: "动量守恒",
        score: "0.58",
    },
    ExtractAssign {
        name: "反冲",
        score: "0.33",
    },
];

/// 第 3 题（填空题）归属建议为空（归属不确定）。
pub const EXTRACT_ASSIGNS_3: [ExtractAssign; 0] = [];

/// M-16 演示：拍试卷切题结果 3 题（自编示例页；初始 2 勾选 1 未勾选见 `ExtractState::default`）。
pub const EXTRACT_CARDS: [ExtractCardDemo; 3] = [
    ExtractCardDemo {
        heading: "第 1 题 · 选择题",
        score_label: "3 分",
        stem: "光滑水平面上，A 球以 4 m/s 与静止 B 球正碰后共速。求 B 的质量范围。",
        assigns: &EXTRACT_ASSIGNS_1,
        candidate_label: "",
        uncertain: false,
    },
    ExtractCardDemo {
        heading: "第 2 题 · 解答题",
        score_label: "8 分",
        stem: "滑块 A 压缩轻弹簧后释放，与静止滑块 B 作用后分离。求 B 的最大速度与弹簧最大弹性势能。",
        assigns: &EXTRACT_ASSIGNS_2,
        candidate_label: "新星点候选 · 弹簧—滑块模型",
        uncertain: false,
    },
    ExtractCardDemo {
        heading: "第 3 题 · 填空题",
        score_label: "4 分",
        stem: "反冲运动中，火箭喷气速度与箭体速度的关系（识别文本置信 0.00，待人工校对）。",
        assigns: &EXTRACT_ASSIGNS_3,
        candidate_label: "",
        uncertain: true,
    },
];

/// M-16 演示：新星点候选（名称, 来源与归属说明）。
pub struct ExtractCandidateDemo {
    /// 候选星点名。
    pub name: &'static str,
    /// 来源与归属建议说明。
    pub source: &'static str,
}

/// M-16 演示：2 个新星点候选（0 来自第 2 题、1 来自第 1 题；未勾选来源题则不落图）。
pub const EXTRACT_CANDIDATES: [ExtractCandidateDemo; 2] = [
    ExtractCandidateDemo {
        name: "弹簧—滑块模型",
        source: "来源：第 2 题「滑块—弹簧」· 归属建议 动量守恒 0.58 / 反冲 0.33",
    },
    ExtractCandidateDemo {
        name: "碰撞中的能量损失",
        source: "来源：第 1 题「碰撞共速」· 归属建议 动量守恒 0.62 / 机械能守恒 0.21",
    },
];

/// M-18 离线演示待审卡（1 张；对应效果图 `q_2b7e…c09f` · question · v2 · 12-31 22:10）。
///
/// `GET /reviews/pending` 只回 `target_type` / `target_id` / `status` / `version` /
/// `updated_at`（`include_meta=true` 时可选 `title` / `summary`，可为 null），不回提交人；
/// 因此演示卡 `title`/`summary`/`submitter` 均为 None，界面显示「摘要待补」。
pub fn review_pending() -> Vec<RemotePendingReview> {
    vec![RemotePendingReview {
        target_type: "question".to_owned(),
        target_id: "q_2b7e_demo_c09f".to_owned(),
        status: "pending_review".to_owned(),
        version: 2,
        updated_at: "2026-12-31T22:10:00Z".to_owned(),
        title: None,
        summary: None,
        submitter: None,
    }]
}
