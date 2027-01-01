//! 桌面端页面分发、页面元信息与底部状态行文案。

pub mod d01;
pub mod d02;
pub mod d03;
pub mod d05;
pub mod d06;
pub mod d07;
pub mod d08;
pub mod misc;

use egui::Ui;

use crate::ui::Canvas;
use crate::ui::state::{DesktopState, Page};

/// 顶栏显示的页面元信息（面包屑 / 标题 / 副标题）。
#[derive(Clone, Copy, Debug)]
pub struct PageMeta {
    /// 面包屑（如「学习 /」）。
    pub crumb: &'static str,
    /// 当前页标题。
    pub title: &'static str,
    /// 副标题。
    pub subtitle: &'static str,
}

/// 每个页面的顶栏元信息。
pub fn page_meta(page: Page) -> PageMeta {
    match page {
        Page::Control => PageMeta {
            crumb: "后台 /",
            title: "控制中心",
            subtitle: "总览 · 待办摘要 · 能力清单",
        },
        Page::StarMap => PageMeta {
            crumb: "学习 /",
            title: "知识星图",
            subtitle: "星图 / 知识树 · 节点详情",
        },
        Page::Notes => PageMeta {
            crumb: "学习 /",
            title: "电脑端笔记页",
            subtitle: "左页总库只读 · 右页个人笔记可写",
        },
        Page::Paimon => PageMeta {
            crumb: "学习 /",
            title: "电脑端笔记页 · 问派蒙",
            subtitle: "右侧常驻栏 380px · 可收成 44px 窄条",
        },
        Page::Upload => PageMeta {
            crumb: "数据处理 /",
            title: "数据上传 / 导入",
            subtitle: "上传区 · 导入包 · 批次三层",
        },
        Page::Proofread => PageMeta {
            crumb: "数据处理 /",
            title: "录入校对工位",
            subtitle: "bat_1a2b · 第 2 页 · 条目 2",
        },
        Page::Review => PageMeta {
            crumb: "数据处理 /",
            title: "把关台审核",
            subtitle: "待审列表 + 决定面板",
        },
        Page::Grading => PageMeta {
            crumb: "学习 /",
            title: "批阅台",
            subtitle: "答卷 · 自编第 1 章 · 第 2 题",
        },
        Page::Settings => PageMeta {
            crumb: "后台 /",
            title: "设置",
            subtitle: "验收用演示开关 · 不写盘、不上传",
        },
        _ => {
            debug_assert!(!page.is_p0());
            let (title, subtitle) = page.placeholder_copy().unwrap_or(("页面", ""));
            PageMeta {
                crumb: "P1 / P2 /",
                title,
                subtitle,
            }
        }
    }
}

/// 底部状态行左侧各段（右侧固定为方案标注）。
pub fn status_segments(page: Page, st: &DesktopState) -> Vec<String> {
    let conn = if st.server_connected {
        "本地档案 · 已连接服务端"
    } else {
        "本地档案 · 未连接服务端"
    };
    let ai = if st.ai_connected {
        "问派蒙 · 本地 API 已配置"
    } else {
        "问派蒙 · 未连接 AI"
    };
    match page {
        Page::Control => {
            let mut v = vec![
                conn.to_string(),
                ai.to_string(),
                "AI 修改只存本地，不自动上传".to_string(),
            ];
            if !st.server_connected {
                v.push("未连接服务端 · 当前为本地演示数据".to_string());
            } else if st.todos_empty {
                v.push("待办为空 · 没有需要决定的对象".to_string());
            } else {
                v.push("队列 1 失败 · 待审 3".to_string());
            }
            v
        }
        Page::StarMap => {
            let mut v = vec![conn.to_string()];
            if st.batch_mode() {
                v.push(format!("批量框选态 · 已选 {} 个星点", st.batch.len()));
                v.push("批量操作按「概念扩展」置灰".to_string());
            } else {
                let name = st
                    .star_map
                    .nodes
                    .get(st.selected_star)
                    .map(|n| n.label.as_str())
                    .unwrap_or("—");
                v.push(format!("已选 1 个星点 · {name}"));
                v.push("空白处拖拽框选 / shift 点击为批量态（批量操作按概念扩展置灰）".to_string());
            }
            v
        }
        Page::Notes => vec![
            conn.to_string(),
            ai.to_string(),
            "AI 修改只存本地，可手动上传".to_string(),
            "左页只读 · 右页可写".to_string(),
        ],
        Page::Paimon => vec![
            conn.to_string(),
            ai.to_string(),
            "AI 修改只存本地，可手动上传".to_string(),
            "未连接 AI 时入口不隐藏".to_string(),
        ],
        Page::Upload => vec![
            conn.to_string(),
            "当前批次 bat_1a2b · 3 页 · 5 条目".to_string(),
            "内容寻址资产 · 同内容复用".to_string(),
            "白名单 jpeg / png / webp / pdf · ≤ 20 MiB".to_string(),
        ],
        Page::Proofread => vec![
            conn.to_string(),
            "识别器 mock · 置信度 0.00 · bbox=null".to_string(),
            format!(
                "条目 {}/3 · {} · version 2",
                st.current_item + 1,
                st.item_state().label()
            ),
            "流程条是位置指示，不能跳站改状态".to_string(),
        ],
        Page::Review => vec![
            conn.to_string(),
            format!("当前账号 {}", st.account_label()),
            "决定 / 下架仅 admin；自审 403 SELF_REVIEW_FORBIDDEN".to_string(),
            "每步写审计".to_string(),
        ],
        Page::Grading => {
            let mut v = vec![conn.to_string(), "识别器 mock · 置信度 0.00".to_string()];
            if st.has_rubric {
                if st.pending_count() > 0 {
                    v.push(format!(
                        "存疑 {} 点待定（{} 分），人工定夺后定稿",
                        st.pending_count(),
                        st.pending_score()
                    ));
                } else {
                    v.push("存疑已人工定夺 · 可改判留痕".to_string());
                }
            } else {
                v.push("无评分细则 · 只给参考解析，不给分".to_string());
            }
            v.push("批阅结果与回写为个人数据".to_string());
            v
        }
        Page::Settings => vec![
            conn.to_string(),
            "验收用演示开关 · 不写盘、不上传".to_string(),
            "Q1_DESKTOP_SCREEN=d01..d08 直接进入指定页".to_string(),
        ],
        _ => vec![
            conn.to_string(),
            "P1/P2 页面 · 待出图审批后实现".to_string(),
        ],
    }
}

/// 绘制当前页（调用方已应用页面切换淡入 / 位移）。
pub fn draw_page(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    match st.page {
        Page::Control => d01::draw(ui, c, st),
        Page::StarMap => d02::draw(ui, c, st),
        Page::Notes | Page::Paimon => d03::draw(ui, c, st),
        Page::Upload => d05::draw(ui, c, st),
        Page::Proofread => d06::draw(ui, c, st),
        Page::Review => d07::draw(ui, c, st),
        Page::Grading => d08::draw(ui, c, st),
        Page::Settings => misc::draw_settings(ui, c, st),
        other => {
            debug_assert!(other.is_placeholder());
            misc::draw_placeholder(ui, c, st, other);
        }
    }
}
