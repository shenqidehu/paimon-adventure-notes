//! 自编演示数据（与已批准 P0 效果图一致的虚构内容；不含真实教辅、真实题库或用户数据）。
//!
//! 全部题目、知识点描述、采分点、分数、账号、ID 均为自编示例。

use q1_ui::starmap::{EdgeKind, NodeKind, StarEdge, StarMap, StarNode};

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
