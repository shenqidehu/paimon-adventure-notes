//! 桌面端页面分发、页面元信息与底部状态行文案。

pub mod d01;
pub mod d02;
pub mod d03;
pub mod d05;
pub mod d06;
pub mod d07;
pub mod d08;
pub mod d09;
pub mod d10;
pub mod d11;
pub mod d12;
pub mod d13;
pub mod d14;
pub mod d15;
pub mod d16;
pub mod d17;
pub mod d18;
pub mod misc;

use egui::{Align2, Color32, Response, Ui};
use q1_ui::widgets;

use crate::ui::Canvas;
use crate::ui::kit;
use crate::ui::state::{DesktopState, Page};

/// 模态遮罩 + 面板 + 标题；返回面板内容起点 `(x, y)`（面板整体居中于当前响应式画布 `vw×vh`）。
pub fn modal_panel(ui: &mut Ui, c: &Canvas, w: f32, h: f32, title: &str, hint: &str) -> (f32, f32) {
    let p = ui.painter().clone();
    p.rect_filled(
        c.bounds(),
        0.0,
        Color32::from_rgba_unmultiplied(2, 6, 20, 188),
    );
    let x = (c.vw - w) * 0.5;
    let y = (c.vh - h) * 0.5;
    widgets::card(
        &p,
        c.rect(x, y, w, h),
        16.0,
        Color32::from_rgb(13, 24, 56),
        Some(q1_ui::widgets::with_alpha(q1_ui::theme::GOLD, 110)),
    );
    kit::text_bold(
        &p,
        c.pt(x + 22.0, y + 30.0),
        Align2::LEFT_CENTER,
        title,
        c.px(15.5),
        q1_ui::theme::INK,
    );
    if !hint.is_empty() {
        widgets::text(
            &p,
            c.pt(x + 22.0, y + 52.0),
            Align2::LEFT_CENTER,
            hint,
            c.px(9.5),
            q1_ui::theme::DIM,
        );
    }
    (x, y)
}

/// 模态内一行：左侧标签 + 单行输入框（`y` 为输入框顶边）。返回输入框响应。
#[allow(clippy::too_many_arguments)]
pub fn modal_input(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    w: f32,
    label: &str,
    text: &mut String,
    hint: &str,
) -> Response {
    let p = ui.painter().clone();
    kit::klabel(&p, c, x, y + 15.0, label);
    kit::text_field(ui, c, x + 88.0, y, w - 88.0, 30.0, text, hint, 11.0, true)
}

/// 模态内一行：左侧标签 + 一组互斥 chip（`y` 为 chip 顶边）；返回被点选的 key。
#[allow(clippy::too_many_arguments)]
pub fn modal_chips(
    ui: &mut Ui,
    c: &Canvas,
    x: f32,
    y: f32,
    label: &str,
    items: &[(&str, &str)],
    selected: &str,
    reduce: bool,
) -> Option<String> {
    let p = ui.painter().clone();
    kit::klabel(&p, c, x, y + 13.0, label);
    let mut cx = x + 88.0;
    let mut picked = None;
    for (key, lab) in items {
        let w = kit::pill_w(lab, 9.5).max(40.0);
        if kit::chip_btn(ui, c, cx, y, w, 26.0, lab, selected == *key, reduce) {
            picked = Some((*key).to_owned());
        }
        cx += w + 5.0;
    }
    picked
}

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

/// 每个页面的顶栏元信息（21 页全覆盖；标题 / 副标题取 `Page::page_copy`）。
pub fn page_meta(page: Page) -> PageMeta {
    let crumb = match page {
        Page::Control
        | Page::Settings
        | Page::KnowledgeAdmin
        | Page::QuestionsAdmin
        | Page::Accounts
        | Page::Jobs
        | Page::Backups => "后台 /",
        Page::StarMap
        | Page::Notes
        | Page::Paimon
        | Page::Grading
        | Page::Library
        | Page::Workshop => "学习 /",
        Page::Upload | Page::Proofread | Page::Review | Page::Sources | Page::TeachingPaths => {
            "数据处理 /"
        }
        Page::Echo | Page::Bag => "个人 /",
        Page::Exam => "学习 / 批阅台 /",
    };
    let (title, subtitle) = page.page_copy();
    PageMeta {
        crumb,
        title,
        subtitle,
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
                v.push("未连接服务端 · 当前为离线示例数据".to_string());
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
                v.push("批量操作暂不支持（按钮置灰）".to_string());
            } else {
                let name = st
                    .star_map
                    .nodes
                    .get(st.selected_star)
                    .map(|n| n.label.as_str())
                    .unwrap_or("—");
                v.push(format!("已选 1 个星点 · {name}"));
                v.push("空白处拖拽框选 / shift 点击为批量态".to_string());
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
            "未连接 AI 时仍可查看配置入口".to_string(),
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
            "流程条表示当前处理阶段".to_string(),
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
            "界面偏好与诊断 · 不写盘、不上传".to_string(),
            "当前版本 0.1 预览".to_string(),
        ],
        Page::Sources => vec![
            conn.to_string(),
            "出处簿 · 列表 / 详情 / 核验记录只追加".to_string(),
            "总库使用范围仅接受已通过来源（否则 422 USAGE_SCOPE_NOT_ALLOWED）".to_string(),
            "用户上传打码：录入时已切掉，不提供显示原文".to_string(),
        ],
        Page::TeachingPaths => vec![
            conn.to_string(),
            "教学路径配置 · 本地预览只读，apply 写节点并写审计".to_string(),
            "节点覆盖优先于册次规则；重复 apply 幂等（applied=0）".to_string(),
        ],
        Page::KnowledgeAdmin => vec![
            conn.to_string(),
            "知识库管理 · 节点 / 关系编辑".to_string(),
            "编辑表单不含状态字段（状态经把关台流转，PATCH 带 status → 422）".to_string(),
            "有子节点删除 → 409 KNOWLEDGE_NODE_HAS_CHILDREN，全部保留".to_string(),
        ],
        Page::QuestionsAdmin => vec![
            conn.to_string(),
            "题库管理 · 列表 / 详情 / 删除".to_string(),
            "content_hash 由服务端计算，客户端只读".to_string(),
            "支持新建 / 编辑 / 删除；有变式子题删除 409 QUESTION_HAS_VARIANTS".to_string(),
        ],
        Page::Library => vec![
            conn.to_string(),
            "万卷库 · 题型卡（七段详情）".to_string(),
            "学科 / 难度筛选与按思考方式聚类为客户端本地聚合".to_string(),
            "支持新建草稿 / 编辑草稿 / 加入选题单".to_string(),
        ],
        Page::Accounts => vec![
            conn.to_string(),
            format!("当前登录 {}", st.account_label()),
            "首个注册账号为 admin，其余为 member".to_string(),
            "仅管理员可查看与调整角色；不能移除最后一个管理员".to_string(),
        ],
        Page::Jobs => vec![
            conn.to_string(),
            "任务队列 · 5 状态 · 取消仅 queued / running，重试仅 failed".to_string(),
            "失败原因脱敏截断 500 字，不含堆栈与请求头".to_string(),
            "支持新建任务与幂等键（POST /jobs）".to_string(),
        ],
        Page::Backups => vec![
            conn.to_string(),
            "备份与恢复 · 仅 admin".to_string(),
            "HTTP 受控恢复只写 restore/<target_name>，不覆盖运行库（confirm=RESTORE）".to_string(),
            "本机 CLI：目标已存在先写 .pre-restore-<ts>，失败自动回滚".to_string(),
        ],
        Page::Workshop => vec![
            conn.to_string(),
            "卷轴工坊 · 选题单 + 四阶重做矩阵".to_string(),
            "四阶重做矩阵与五项校验：本地预检".to_string(),
            "assemble 只读；支持加入 / 移除条目与 A4 预览".to_string(),
        ],
        Page::Exam => vec![conn.to_string(), "全屏做题区 · 无侧栏 / 顶栏".to_string()],
        Page::Echo | Page::Bag => vec![
            conn.to_string(),
            "桌面端暂未提供此页 · 请在手机端查看".to_string(),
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
        Page::Sources => d09::draw(ui, c, st),
        Page::TeachingPaths => d10::draw(ui, c, st),
        Page::KnowledgeAdmin => d11::draw(ui, c, st),
        Page::QuestionsAdmin => d12::draw(ui, c, st),
        Page::Library => d13::draw(ui, c, st),
        Page::Accounts => d14::draw(ui, c, st),
        Page::Jobs => d15::draw(ui, c, st),
        Page::Backups => d16::draw(ui, c, st),
        Page::Workshop => d17::draw(ui, c, st),
        Page::Exam => d18::draw(ui, c, st),
        other => {
            debug_assert!(other.is_placeholder());
            misc::draw_placeholder(ui, c, st, other);
        }
    }
}
