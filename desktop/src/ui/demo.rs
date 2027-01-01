//! 桌面端演示数据（全部自编虚构，与已批准 P0 效果图 D-01～D-08 一致；不含真实教辅、题库或用户数据）。

use q1_ui::starmap::{EdgeKind, NodeKind, StarEdge, StarMap, StarNode};

use crate::ui::state::Page;

/// 导航项。
pub struct NavItem {
    /// 目标页。
    pub page: Page,
    /// 显示名。
    pub label: &'static str,
    /// 右侧计数徽标（可选）。
    pub badge: Option<&'static str>,
}

/// 左侧导航（4 组 20 项：学习 / 个人 / 数据处理 / 后台；按批准效果图 D-09 分组与顺序）。
///
/// P0 的 8 个生产页 + 问派蒙、设置全部保留可达；P1/P2 的 10 个电脑页（D-09～D-18，D-18 全屏无侧栏）中
/// 9 个进导航（D-18 全屏做题区从批阅台进入，不占侧栏）。`Echo` / `Bag` 为手机端对应页的桌面占位。
pub const NAV_GROUPS: [(&str, &[NavItem]); 4] = [
    (
        "学习",
        &[
            NavItem {
                page: Page::StarMap,
                label: "知识星图",
                badge: Some("18"),
            },
            NavItem {
                page: Page::Library,
                label: "万卷库",
                badge: Some("6"),
            },
            NavItem {
                page: Page::Workshop,
                label: "卷轴工坊",
                badge: Some("1"),
            },
            NavItem {
                page: Page::Notes,
                label: "电脑端笔记页",
                badge: None,
            },
            NavItem {
                page: Page::Grading,
                label: "批阅台",
                badge: Some("2"),
            },
        ],
    ),
    (
        "个人",
        &[
            NavItem {
                page: Page::Echo,
                label: "回响",
                badge: Some("4"),
            },
            NavItem {
                page: Page::Bag,
                label: "我的行囊",
                badge: Some("3"),
            },
            NavItem {
                page: Page::Paimon,
                label: "问派蒙",
                badge: None,
            },
        ],
    ),
    (
        "数据处理",
        &[
            NavItem {
                page: Page::Upload,
                label: "数据上传 / 导入",
                badge: None,
            },
            NavItem {
                page: Page::Proofread,
                label: "录入校对工位",
                badge: None,
            },
            NavItem {
                page: Page::Review,
                label: "把关台",
                badge: Some("3"),
            },
            NavItem {
                page: Page::Sources,
                label: "出处簿",
                badge: Some("12"),
            },
            NavItem {
                page: Page::TeachingPaths,
                label: "教学路径配置",
                badge: None,
            },
        ],
    ),
    (
        "后台",
        &[
            NavItem {
                page: Page::Control,
                label: "控制中心",
                badge: None,
            },
            NavItem {
                page: Page::KnowledgeAdmin,
                label: "知识库管理",
                badge: None,
            },
            NavItem {
                page: Page::QuestionsAdmin,
                label: "题库管理",
                badge: None,
            },
            NavItem {
                page: Page::Accounts,
                label: "账户与角色",
                badge: None,
            },
            NavItem {
                page: Page::Jobs,
                label: "任务队列",
                badge: Some("1"),
            },
            NavItem {
                page: Page::Backups,
                label: "备份与恢复",
                badge: None,
            },
            NavItem {
                page: Page::Settings,
                label: "设置",
                badge: None,
            },
        ],
    ),
];

/// 账号显示名（虚构）。
pub const ACCOUNT: &str = "admin · 阿星（虚构）";

/// D-01 待审摘要（已按 S3-A 补标题摘要，不再「摘要待补」）。
pub struct PendingSummary {
    /// 对象类型。
    pub kind: &'static str,
    /// 对象 ID（虚构短串）。
    pub id: &'static str,
    /// 审核版本。
    pub version: &'static str,
    /// 更新时间与提交人。
    pub meta: &'static str,
    /// 标题摘要。
    pub summary: &'static str,
}

/// 待审摘要 3 条。
pub const PENDING_SUMMARY: [PendingSummary; 3] = [
    PendingSummary {
        kind: "question",
        id: "q_2b7e…c09f",
        version: "审核版本 v2",
        meta: "更新 12-29 21:40 · 提交人 小光（虚构）",
        summary: "动量守恒 · 碰撞后共速（第 2 题）",
    },
    PendingSummary {
        kind: "question",
        id: "q_7d1a…e52b",
        version: "审核版本 v2",
        meta: "更新 12-29 21:12 · 提交人 小光（虚构）",
        summary: "机械能守恒 · 单摆周期计算",
    },
    PendingSummary {
        kind: "knowledge_node",
        id: "kn_5e6f",
        version: "审核版本 v4",
        meta: "更新 12-29 18:03 · 提交人 小光（虚构）",
        summary: "动量守恒定律 · 知识总结卡",
    },
];

/// D-01 能力清单（只列真实已落地能力：(能力, 对应页面)）。
pub const CAPABILITIES: [(&str, &str); 14] = [
    ("知识库 · 节点 / 关系 / 环检测 / 级联", "知识星图工作台"),
    ("题库 · 5 路由 / 内容哈希去重 / 变式", "题库管理"),
    ("出处簿 · 6 路由 / 核验只追加", "出处簿"),
    ("把关台 · 7 路由 / 状态机 / 每步审计", "把关台"),
    ("录入管线 · 资产 4 + 录入 10", "上传 / 校对工位"),
    ("教学路径 · 6 路由 / apply 预览 + 幂等", "教学路径配置"),
    (
        "知识总结卡 · 概念 / 公式 / 适用条件 / 常见误区",
        "星图 / 笔记",
    ),
    ("个人笔记与版本 · 30 天历史", "笔记 / 问派蒙"),
    ("待审摘要 · 标题摘要字段", "控制中心 / 把关台"),
    ("评分细则 / 题型卡写接口 · CRUD", "批阅台 / 万卷库"),
    (
        "备份 / 恢复 · HTTP + CLI · q1-backup-v1",
        "控制中心 / 备份恢复",
    ),
    ("打印基础 · 打印任务 / 模板", "卷轴工坊"),
    ("AI 配置 / 记忆 / 基线 · 本地 API", "问派蒙 / 设置"),
    (
        "回响四阶 · 练习会话 · 批阅台 · 选题单组卷 · 新题型落库",
        "回响 / 批阅台 / 工坊",
    ),
];

/// D-01 未实现项集中置灰说明。
pub const UNIMPLEMENTED: &str = "以下能力服务端尚未实现，界面置灰并写明原因：真实 OCR 与 bbox、存疑状态与存疑下架、向量检索、AI 用量 / tool-policy / eval。";

/// D-01 任务与备份说明。
pub const JOB_FAIL_REASON: &str = "识别超时，已重试 2 / 3 次";
/// D-01 备份文件名。
pub const BACKUP_FILE: &str = "q1-backup-20261230.zip";
/// D-01 备份说明。
pub const BACKUP_META: &str = "昨天 03:12 · 12.4 MiB · 校验通过 · 只读源演练通过";
/// D-01 恢复说明。
pub const RESTORE_NOTE: &str = "恢复时目标已存在会先写 .pre-restore-<ts>，失败自动回滚；HTTP 接口与 CLI（tools/backup_restore.py）均已落地。";

// ---------------- D-02 知识星图 ----------------

/// 星图节点（18 个，自编示例；坐标归一化 0..1）。
pub fn star_map() -> StarMap {
    let node = |x: f32, y: f32, label: &str, kind: NodeKind, major: bool| StarNode {
        x,
        y,
        label: label.to_owned(),
        sub: None,
        kind,
        major,
    };
    let nodes = vec![
        node(0.50, 0.46, "动量守恒", NodeKind::Learning, true),
        node(0.17, 0.20, "牛顿运动定律", NodeKind::Normal, true),
        node(0.22, 0.62, "动能定理", NodeKind::Normal, false),
        node(0.72, 0.24, "碰撞", NodeKind::Normal, false),
        node(0.88, 0.40, "反冲", NodeKind::Normal, false),
        node(0.76, 0.66, "机械能守恒", NodeKind::Cross, true),
        node(0.10, 0.44, "矢量运算", NodeKind::Cross, false),
        node(0.40, 0.80, "守恒思想", NodeKind::Normal, false),
        node(0.62, 0.86, "连接体", NodeKind::Cross, false),
        node(0.86, 0.10, "动量定理", NodeKind::Normal, false),
        node(0.30, 0.36, "冲量", NodeKind::Normal, false),
        node(0.92, 0.88, "必修三", NodeKind::Mist, false),
        node(0.08, 0.86, "简谐运动图像", NodeKind::Mist, false),
        node(0.62, 0.10, "弹性碰撞", NodeKind::Skip, false),
        node(0.13, 0.74, "单摆", NodeKind::Mist, false),
        node(0.90, 0.62, "传送带问题", NodeKind::Pending, false),
        node(0.84, 0.76, "圆周运动", NodeKind::Normal, false),
        node(0.36, 0.92, "机械波", NodeKind::Pending, false),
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
        StarEdge {
            a: 14,
            b: 12,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 15,
            b: 16,
            kind: EdgeKind::Prereq,
        },
        StarEdge {
            a: 16,
            b: 5,
            kind: EdgeKind::Cross,
        },
        StarEdge {
            a: 17,
            b: 14,
            kind: EdgeKind::Prereq,
        },
    ];
    StarMap { nodes, edges }
}

/// 各星点掌握度（演示值，0..1）。
pub const STAR_MASTERY: [f32; 18] = [
    0.42, 0.86, 0.71, 0.64, 0.55, 0.68, 0.40, 0.58, 0.47, 0.62, 0.50, 0.12, 0.15, 0.0, 0.18, 0.0,
    0.33, 0.08,
];

/// 星点掌握度（夹在 0..1）。
pub fn star_mastery(idx: usize) -> f32 {
    STAR_MASTERY
        .get(idx)
        .copied()
        .unwrap_or(0.0)
        .clamp(0.0, 1.0)
}

/// 星点题量（演示值）。
pub fn star_questions(idx: usize) -> u32 {
    match idx {
        0 => 9,
        1 => 14,
        2 => 11,
        3 => 8,
        4 => 6,
        5 => 10,
        _ => (idx as u32 * 3 + 2) % 9,
    }
}

/// 星点回响错题（演示值）。
pub fn star_echo(idx: usize) -> u32 {
    match idx {
        0 => 3,
        1 => 1,
        2 => 2,
        5 => 2,
        _ => idx as u32 % 3,
    }
}

/// 星点笔记数（演示值）。
pub fn star_notes(idx: usize) -> u32 {
    match idx {
        0 => 2,
        2 => 1,
        _ => idx as u32 % 2,
    }
}

/// 星点类型标签。
pub fn star_kind_label(kind: NodeKind) -> &'static str {
    match kind {
        NodeKind::Normal => "已学",
        NodeKind::Learning => "在学",
        NodeKind::Skip => "跳过",
        NodeKind::Pending => "待补",
        NodeKind::Mist => "薄弱",
        NodeKind::Cross => "跨章 · 方法",
    }
}

/// 动量守恒知识总结（总库只读；演示自编）。
pub const STAR_CONCEPT: &str =
    "系统不受外力或所受外力之和为零时，总动量保持不变。先选系统，再判受力。";
/// 公式。
pub const STAR_FORMULA: &str = "m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′　（ΣF外 = 0）";
/// 适用条件。
pub const STAR_CONDITIONS: &str = "内力远大于外力时可近似成立；碰撞、爆炸、反冲。";
/// 常见误区。
pub const STAR_MISTAKES: &str =
    "把「内力远大于外力」当成「合外力为零」；漏判地面摩擦；不规定正方向。";
/// 出处签。
pub const STAR_SOURCE: &str = "A 级 · 自编示例 · 已核验";
/// 状态。
pub const STAR_STATUS: &str = "通过 · 版本 v3（只读，只能经把关台流转）";
/// 个人记录。
pub const STAR_PERSONAL: &str = "2 条笔记 · 1 条 AI 草稿待确认";

/// 关联星点 3 行（标签, 若干名称, 是否紫色）。
pub const STAR_RELATED: [(&str, &[&str], bool); 3] = [
    ("前置", &["牛顿运动定律", "动能定理"], false),
    ("后继", &["碰撞", "反冲", "易混 · 机械能守恒"], false),
    ("跨章·方法", &["矢量运算", "守恒思想 · 连接体"], true),
];

/// 知识树（缩进级别, 名称, 对应星图节点下标）。
pub const STAR_TREE: [(u8, &str, usize); 12] = [
    (0, "动量守恒", 0),
    (1, "前置 · 牛顿运动定律", 1),
    (1, "前置 · 动能定理", 2),
    (1, "后继 · 碰撞", 3),
    (1, "后继 · 反冲", 4),
    (1, "易混 · 机械能守恒", 5),
    (1, "跨章 · 矢量运算", 6),
    (1, "方法 · 守恒思想", 7),
    (1, "方法 · 连接体", 8),
    (1, "薄弱 · 必修三", 11),
    (1, "薄弱 · 简谐运动图像", 12),
    (1, "跳过 · 弹性碰撞", 13),
];

// ---------------- D-03 笔记页 ----------------

/// 笔记 1 原文（AI 改写前）。
pub const NOTE1_ORIGINAL: &str = "做题前先写出系统，再判受力。系统选错，后面全错。";
/// 笔记 1 应用 AI diff 后的正文。
pub const NOTE1_APPLIED: &str = "做题前先选系统、再判受力。系统选错，后面全错。写「系统」时把研究对象写全：两个木块看成一个系统，地面摩擦是外力。";
/// 笔记 2 正文（D-03）。
pub const NOTE2_BODY: &str = "碰撞后粘在一起动能转内能，机械能不守恒，不能直接套机械能守恒式。";
/// 笔记 2 选中句（D-04 紫色高亮）。
pub const NOTE2_HIGHLIGHT: &str = "机械能不守恒，不能直接套机械能守恒式";
/// 笔记 2 选中句前的文字。
pub const NOTE2_PREFIX: &str = "碰撞后粘在一起动能转内能，";
/// 笔记 2 选中句后的文字。
pub const NOTE2_SUFFIX: &str = "。";

/// D-03 diff 删除行。
pub const DIFF_MINUS: &str = "做题时先想公式，再判断能不能用。";
/// D-03 diff 新增行 1。
pub const DIFF_PLUS_1: &str = "做题时先选系统、再判受力。系统选错，后面全错。";
/// D-03 diff 新增行 2。
pub const DIFF_PLUS_2: &str = "写「系统」时把研究对象写全：两个木块看成一个系统，地面摩擦是外力。";
/// D-03 diff 依据行。
pub const DIFF_BASIS: &str = "依据：知识总结 · 适用条件一条；Q-0107（自编示例）出处签";

/// 知识总结卡（概念定义 / 公式 / 适用条件 / 常见误区）。
pub const NOTE_CARD_CONCEPT: &str =
    "系统不受外力或所受外力之和为零时，总动量保持不变。先选系统，再判受力。";
/// 公式行。
pub const NOTE_CARD_FORMULA: &str = "m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′　·　ΣF外 = 0";
/// 适用条件。
pub const NOTE_CARD_CONDITIONS: &str =
    "内力远大于外力时可近似成立；碰撞、爆炸、反冲。碰撞后粘在一起时机械能不守恒。";
/// 常见误区。
pub const NOTE_CARD_MISTAKES: &str =
    "把「内力远大于外力」当成「系统合外力为零」；漏判地面摩擦；不规定正方向。";

/// 典型例题题干（自编）。
pub const EXAMPLE_STEM: &str =
    "光滑水平面上，2 kg 的 A 以 3 m/s 撞上静止的 1 kg 的 B，碰后两物共速。求共速大小。";
/// 典型例题采分点解析 3 条：(正文, 说明)。
pub const EXAMPLE_STEPS: [(&str, &str); 3] = [
    ("取 A、B 为系统，水平方向合外力为零", "先选系统，再判受力"),
    ("碰后共速，列动量守恒式：2×3 = (2+1)v", "规定向右为正"),
    ("解得 v = 2 m/s", "结果与单位齐全"),
];

/// 附件 · 采分点对照表。
pub const ATTACH_TABLE: [(&str, &str); 3] =
    [("判定合外力", "2"), ("列守恒式", "2"), ("结果与单位", "1")];

// ---------------- D-04 问派蒙 ----------------

/// 上下文 chips。
pub const PAIMON_CHIPS: [&str; 2] = ["动量守恒 · 知识总结第 2 段", "我的笔记 · 笔记 2"];
/// 用户气泡引用的选中句。
pub const PAIMON_QUOTE: &str = "「机械能不守恒，不能直接套机械能守恒式」";
/// 用户提问。
pub const PAIMON_QUESTION: &str = "这句话对不对？为什么动能定理还能用？";
/// AI 回答（打字机逐字显现）。
pub const PAIMON_ANSWER: &str = "动能定理的量是单个物体的动能变化，外力远大于内力时可用；动量守恒看的是系统总动量，内力在系统里互相抵消。粘在一起时动能转内能，机械能不守恒，但动量仍然守恒。";
/// AI 依据行。
pub const PAIMON_BASIS: &str =
    "依据：星点「动量守恒」知识总结 · 适用条件一条；出处签 自编示例 · 标注：推断";
/// 建议动作 4 枚。
pub const PAIMON_ACTIONS: [&str; 4] = ["＋ 增补知识", "拆题", "改笔记", "出变式"];
/// 侧栏提示条。
pub const PAIMON_TIP: &str =
    "仅发送所选上下文；云端接口首次 / 切换时提示出网；AI 只改个人数据，总库改动走「提交把关台」。";
/// 未连接 AI 时的说明。
pub const PAIMON_DEGRADE_BODY: &str = "未连接 AI，暂时无法生成回答。可到设置里配置本地 API；知识总结卡与个人笔记仍可正常使用，离线内容不受影响。";
/// 侧栏用法说明。
pub const PAIMON_HOWTO: &str = "未连接 AI 时：侧栏顶部固定一条降级提示「未连接 AI · 可在设置里配置本地 API」，入口不隐藏、个人笔记仍可写；AI 只改个人数据，总库改动走「提交把关台」。";

// ---------------- D-05 数据上传 / 导入 ----------------

/// 文件队列状态类别。
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum QueueKind {
    /// 201 已归档。
    Archived,
    /// 200 已复用。
    Reused,
    /// 上传中。
    Uploading,
    /// 415 白名单拦截。
    Rejected,
    /// 413 超限。
    TooLarge,
}

/// 文件队列行：(文件名, 说明, 右侧胶囊, 类别)。
pub const UPLOAD_QUEUE: [(&str, &str, &str, QueueKind); 5] = [
    (
        "自编第 1 页.jpg",
        "已归档 · sha256 9f2c…a41d · 1.4 MiB",
        "201",
        QueueKind::Archived,
    ),
    (
        "自编第 2 页.jpg",
        "内容相同，已复用 · 不重复存盘",
        "200",
        QueueKind::Reused,
    ),
    (
        "自编第 3 页.jpg",
        "上传中 62%",
        "上传中",
        QueueKind::Uploading,
    ),
    (
        "自编第 4 页.bmp",
        "类型不在白名单，选文件时就拦下，未上传",
        "415",
        QueueKind::Rejected,
    ),
    (
        "自编整卷.pdf",
        "超过 20 MiB 上限",
        "413",
        QueueKind::TooLarge,
    ),
];

/// 导入包前置校验 5 条：(状态码, 标题, 说明, 是否危险)。
pub const IMPORT_CHECKS: [(&str, &str, &str, bool); 5] = [
    (
        "415",
        "类型不在白名单",
        "UNSUPPORTED_MEDIA_TYPE · 选文件时就拦",
        true,
    ),
    (
        "413",
        "单文件超过 20 MiB",
        "PAYLOAD_TOO_LARGE · Q1_MAX_UPLOAD_BYTES 可配",
        true,
    ),
    ("422", "空文件", "EMPTY_UPLOAD", false),
    ("500", "资产损坏", "ASSET_CORRUPTED", true),
    ("409", "批内页面重复", "INGEST_PAGE_DUPLICATE", false),
];

/// 导入失败回滚错误条。
pub const IMPORT_FAIL_TEXT: &str =
    "导入失败 · 事务已回滚（500 IMPORT_FAILED）：第 3 条 question 写入失败，未产生半成品数据。";
/// 导入失败回滚说明。
pub const IMPORT_ROLLBACK_NOTE: &str =
    "整包单事务：失败自动回滚；已存在的资产与旧版本保留，修复后先重跑 dry-run 再正式导入。";

// ---------------- D-06 录入校对 ----------------

/// 题干。
pub const PROOF_STEM: &str = "自编示例：光滑水平面上，质量 2 kg 的 A 以 3 m/s 撞上静止的 1 kg 的 B，碰后两物共速。求共速大小。";
/// 公式。
pub const PROOF_FORMULA: &str = "m_1 v_1 = (m_1 + m_2) v";
/// 图引用。
pub const PROOF_FIGURE: &str = "fig_7c1e";
/// 选项。
pub const PROOF_OPTIONS: &str = "A 1 m/s　B 2 m/s　C 3 m/s　D 4 m/s";
/// 答案。
pub const PROOF_ANSWER: &str = "B";
/// 解析。
pub const PROOF_ANALYSIS: &str = "1 选系统与正方向；2 列出动量守恒式；3 代入求 v";
/// 知识点胶囊。
pub const PROOF_TAGS: [&str; 5] = ["动量守恒", "碰撞", "计算", "守恒思想", "模型建构"];

/// 服务端会拦的 4 条：(标题, 说明, 是否危险)。
pub const PROOF_SERVER_CHECKS: [(&str, &str, bool); 4] = [
    (
        "缺必填字段",
        "422 INGEST_PAYLOAD_INCOMPLETE · 只回字段名",
        true,
    ),
    (
        "内容重复",
        "409 QUESTION_DUPLICATE · 条目不变，给 existing_id",
        false,
    ),
    (
        "条目已锁定",
        "409 INGEST_ITEM_LOCKED · submitted 后只读",
        false,
    ),
    (
        "条目已丢弃",
        "409 INGEST_ITEM_DISCARDED · 不可改不可提交",
        false,
    ),
];

/// 本地预检 4 条（概念扩展）。
pub const PROOF_LOCAL_CHECKS: [(&str, &str); 4] = [
    ("LaTeX 渲染失败", "m_1 v_1 未闭合"),
    ("超纲检查", "知识点不在本册教学路径内"),
    ("AI 生成标注缺失", "ai_info.generated=true 但无依据"),
    ("采分点分值与总分不符", "2 + 1 ≠ 4"),
];

/// 流程条 7 站：(名称, 状态：0=未到 1=已完成 2=当前)。
pub const PROOF_FLOW: [(&str, u8); 7] = [
    ("批次", 1),
    ("页面", 1),
    ("识别", 1),
    ("条目", 2),
    ("待审", 0),
    ("决定", 0),
    ("审计", 0),
];

// ---------------- D-07 把关台 ----------------

/// 待审行。
pub struct ReviewRow {
    /// 对象类型。
    pub kind: &'static str,
    /// 对象 ID。
    pub id: &'static str,
    /// 版本号。
    pub version: &'static str,
    /// 更新时间。
    pub updated: &'static str,
    /// 标题摘要。
    pub summary: &'static str,
    /// 版次串。
    pub edition: &'static str,
    /// 提交人。
    pub submitter: &'static str,
    /// 出处签。
    pub source: &'static str,
}

/// 对象类型筛选（与 `REVIEW_ROWS[*].kind` 对应；末项 `new_question_type` 为 S3 新题型）。
pub const REVIEW_KINDS: [&str; 6] = [
    "source",
    "knowledge_node",
    "question",
    "question_type",
    "rubric",
    "new_question_type",
];

/// 状态筛选（存疑为只读占位）。
pub const REVIEW_STATUSES: [&str; 7] = [
    "待审",
    "草稿",
    "通过",
    "修改后通过",
    "驳回",
    "下架",
    "存疑（只读占位）",
];

/// 待审列表 3 行。
pub const REVIEW_ROWS: [ReviewRow; 3] = [
    ReviewRow {
        kind: "question",
        id: "q_2b7e…c09f",
        version: "2",
        updated: "12-29 21:40",
        summary: "动量守恒 · 碰撞后共速（第 2 题）",
        edition: "自编示例 · 第 2 版（TEXT 版次串）",
        submitter: "小光（虚构）· member",
        source: "A 级 · 自编示例 · local_only",
    },
    ReviewRow {
        kind: "question",
        id: "q_7d1a…e52b",
        version: "2",
        updated: "12-29 21:12",
        summary: "机械能守恒 · 单摆周期计算",
        edition: "自编示例 · 第 2 版（TEXT 版次串）",
        submitter: "小光（虚构）· member",
        source: "A 级 · 自编示例 · local_only",
    },
    ReviewRow {
        kind: "knowledge_node",
        id: "kn_5e6f",
        version: "4",
        updated: "12-29 18:03",
        summary: "动量守恒定律 · 知识总结卡",
        edition: "自编示例 · 第 4 版（TEXT 版次串）",
        submitter: "小光（虚构）· member",
        source: "A 级 · 自编示例 · local_only",
    },
];

/// 默认审核意见（自编示例）。
pub const REVIEW_COMMENT: &str =
    "第 3 步解析缺「为什么碰后共速」一句，补上再发；采分点 4 的分值说明与总分口径请核对。";

/// 置灰口径 3 视角：(标签, 标题, 说明)。
pub const REVIEW_GREY_RULES: [(&str, &str, &str); 3] = [
    (
        "非 admin",
        "仅管理员可决定（403 FORBIDDEN）",
        "通过 / 修改后通过 / 驳回 / 下架全部置灰；撤回本人提交保持可点",
    ),
    (
        "自审",
        "你是这条的提交人。自审被拒（SELF_REVIEW_FORBIDDEN）",
        "请换一位管理员，或先撤回；取不到提交人时不猜，按钮保持可点并接受 403 后翻成中文",
    ),
    (
        "非法流转",
        "从「通过」到「驳回」不允许（409 INVALID_STATUS_TRANSITION）",
        "不改状态、不写审计；刷新后重试",
    ),
];

/// 规则条 4 条。
pub const REVIEW_RULES: [&str; 4] = [
    "审核人不能是提交人",
    "只有待审可决定",
    "每步写审计",
    "只有管理员可决定 / 下架",
];

/// 审计时间线 3 条：(动作 · 结果, 元信息)。
pub const REVIEW_AUDIT: [(&str, &str); 3] = [
    (
        "submit_review · pending",
        "提交人 小光 · 12-29 21:40 · v1 → v2 · target_version 2",
    ),
    (
        "approve · approved",
        "审核人 阿星 · 12-28 10:02 · v1 → v2 · target_version 2",
    ),
    (
        "withdraw · not_applicable",
        "提交人 小光 · 12-27 19:20 · pending_review → draft",
    ),
];

// ---------------- D-08 批阅台 ----------------

/// 5 个采分点（名称 + 满分）。
pub const GRADING_POINTS: [crate::ui::state::GradingPoint; 5] = [
    crate::ui::state::GradingPoint {
        name: "判定系统合外力为零",
        max: 2,
    },
    crate::ui::state::GradingPoint {
        name: "标明正方向",
        max: 1,
    },
    crate::ui::state::GradingPoint {
        name: "列出动量守恒式",
        max: 2,
    },
    crate::ui::state::GradingPoint {
        name: "碰后共速的说明",
        max: 2,
    },
    crate::ui::state::GradingPoint {
        name: "结果与单位",
        max: 1,
    },
];

/// 识别文本 4 行（第 3 行存疑）。
pub const OCR_LINES: [&str; 4] = [
    "解：取两物为系统，水平方向不受外力",
    "规定向右为正",
    "2 × 3 = (2 + 1) v",
    "v = 2 m/s",
];
/// 识别文本每行状态说明。
pub const OCR_NOTES: [&str; 4] = [
    "已校对",
    "已校对",
    "识别不确定 · 存疑 · 已高亮到照片位置",
    "已校对 · 单位齐全",
];
/// 存疑识别行下标。
pub const OCR_DOUBT_ROW: usize = 2;

/// 存疑行「我来定」说明。
pub const DOUBT_EXPLAIN: &str =
    "我的作答写的是 2×3 = (2+1)v，形式上是守恒式，但漏了「碰后共速」的说明。给满分还是部分分？";
/// 错因归类 7 个胶囊。
pub const ERROR_TAGS: [&str; 7] = [
    "概念不清",
    "公式记错",
    "审题失误",
    "方法不当",
    "计算错误",
    "表达不规范",
    "其他",
];
/// 不规范处清单 2 条。
pub const IRREGULAR: [(&str, &str); 2] = [
    ("没写「碰后两物共速」", "采分点 4 的说明缺失"),
    ("正方向只写「向右」没写在哪一句", "表达不规范"),
];
/// 建议写法。
pub const SUGGESTED_ANSWER: &str = "解：取 A、B 两物为系统，水平方向不受外力，系统动量守恒。规定向右为正。碰后两物共速，设共速为 v，则 2×3 + 1×0 = (2+1)v，解得 v = 2 m/s。";
/// 回写区 3 行。
pub const WRITE_BACK: [(&str, &str); 3] = [
    ("掌握度", "42% → 55%"),
    ("回响四阶", "加入第 1 阶「原题」"),
    ("复习排期", "3 天后"),
];
/// 无评分细则时的参考解析 3 步。
pub const NO_RUBRIC_STEPS: [&str; 3] = [
    "1　取 A、B 为系统，水平方向合外力为零，系统动量守恒。",
    "2　规定向右为正，碰后两物共速 v：2×3 + 1×0 = (2+1)v。",
    "3　解得 v = 2 m/s；单位齐全。",
];
/// 批阅台流程条 6 站：(名称, 状态：0=未到 1=已完成 2=当前)。
pub const GRADING_FLOW: [(&str, u8); 6] = [
    ("拍答卷", 1),
    ("切题", 1),
    ("识别校对", 1),
    ("逐采分点", 2),
    ("批阅笺", 0),
    ("回写回响", 0),
];
