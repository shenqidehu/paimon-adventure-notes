//! q1-ui —— 自研设计系统 / 组件 / 动效层（纯 Rust，egui 0.38 之上；不使用 Web/HTML/CSS/JS）。
//!
//! UI 审批 gate（规范 07）：P0 效果图 `docs/design/ui-p0/` 已于 2026-12-31 经用户明确批准
//! （Q1 可以；Q2/Q3/Q4 由 Lead 自定；Q5 符合逻辑即可；Q6 未出图状态在实现 UI 时补上并加动画；
//! Q7 命名无所谓）。自本日起在本 crate 实现生产设计系统、组件与动画，并在 q1-app /
//! desktop / android 落地生产页面（先 P0：手机 M-01～M-09、电脑 D-01～D-08）。
//!
//! 设计 token 基线（只读参考）：`docs/design/ui-overall/design-system.css` 与 README §6。
//!
//! 模块：
//! - [`theme`]：颜色 / 圆角 / 间距 token，系统中文字体安装，暗色全局样式。
//! - [`motion`]：缓动、收敛动画、呼吸、Toast 生命周期（时间驱动、可单测）。
//! - [`widgets`]：Painter 自绘组件（按钮、卡片、胶囊、进度线、得分环、计时环、沙漏、Toast…）。
//! - [`starfield`]：星空背景（垂直渐变 + 光晕 + 确定性星点）。

pub mod motion;
pub mod starfield;
pub mod starmap;
pub mod theme;
pub mod widgets;

/// P0 效果图已经用户批准：为 `true` 时允许在 q1-ui / q1-app / desktop / android 写生产 UI。
pub const UI_IMPLEMENTATION_APPROVED: bool = true;

/// 产品显示名（中文，界面标题）。
pub const PRODUCT_NAME_ZH: &str = "派蒙的冒险笔记";

/// 界面固定文案（正式产品口径；不出现设计稿 / 概念稿标注）。
pub mod copy {
    /// 未连接 AI 时的降级提示。
    pub const AI_DISCONNECTED: &str = "未连接 AI · 可在设置里配置本地 API";
    /// 无评分细则时的降级口径。
    pub const NO_RUBRIC: &str = "参考解析，非高考评分口径";
    /// 状态只能经把关台流转的只读说明。
    pub const STATUS_READONLY: &str = "状态只能经把关台流转";
    /// 姓名班级打码块说明。
    pub const REDACTED: &str = "录入时已切掉";
    /// mock 识别器提示（第一行）。
    pub const MOCK_RECOGNIZER_LINE1: &str = "识别器：mock · 置信度 0.00";
    /// 内置 mock 识别器提示（第二行）。
    pub const MOCK_RECOGNIZER_LINE2: &str =
        "当前为内置识别器，文本需人工校对；切题与框选先人工确认，不自动定稿";
    /// AI 只写个人数据的说明。
    pub const AI_PERSONAL_ONLY: &str = "AI 只改个人数据 · 总库改动走「提交把关台」";
    /// 功能暂未开放时的置灰说明（常量名保留以兼容既有调用方）。
    pub const CONCEPT_EXTENSION: &str = "暂未开放";
    /// 接口未开放置灰说明（常量名保留以兼容既有调用方）。
    pub const API_NOT_OPEN: &str = "暂未开放";
    /// 状态行右下角产品标语（常量名 `DESIGN_APPROVED` 保留以兼容调用方；值自 v0.1 反馈后
    /// 由原「总体方案 · 审核通过」标注改为正式产品文案）。
    pub const DESIGN_APPROVED: &str = "本地优先 · 自建实例";
    /// 离线/未连接服务端提示。
    pub const OFFLINE: &str = "未连接服务端 · 当前为本地数据";
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ui_gate_is_open_after_p0_approval() {
        let open = UI_IMPLEMENTATION_APPROVED;
        assert!(open);
    }

    #[test]
    fn product_and_copy_are_stable() {
        assert_eq!(PRODUCT_NAME_ZH, "派蒙的冒险笔记");
        assert_eq!(copy::AI_DISCONNECTED, "未连接 AI · 可在设置里配置本地 API");
        assert_eq!(copy::NO_RUBRIC, "参考解析，非高考评分口径");
        // 面向用户的固定文案不得再出现设计稿 / 概念稿 / 审核标注字眼。
        for text in [
            copy::AI_DISCONNECTED,
            copy::NO_RUBRIC,
            copy::STATUS_READONLY,
            copy::REDACTED,
            copy::MOCK_RECOGNIZER_LINE1,
            copy::MOCK_RECOGNIZER_LINE2,
            copy::AI_PERSONAL_ONLY,
            copy::CONCEPT_EXTENSION,
            copy::API_NOT_OPEN,
            copy::DESIGN_APPROVED,
            copy::OFFLINE,
        ] {
            for banned in [
                "演示",
                "占位",
                "概念扩展",
                "审核通过",
                "总体方案",
                "设计稿",
                "验收",
            ] {
                assert!(!text.contains(banned), "{text} 含设计稿字眼 {banned}");
            }
        }
        assert_eq!(copy::DESIGN_APPROVED, "本地优先 · 自建实例");
    }
}
