//! 知识星图画布（Painter 自绘）：节点 / 连线 / 选中星环 / 呼吸 / 缩放平移 / 24px 命中。
//!
//! 手机 M-01 / M-02 与电脑 D-02 共用本组件；节点与连线数据由调用方（演示数据或服务端）提供。

use egui::{Color32, Painter, Pos2, Rect, Stroke, pos2, vec2};

use crate::motion::{Animated01, twinkle};
use crate::starfield::{paint_constellation, paint_star_halo};
use crate::theme::{DIM, GOLD, GOLD_DEEP, LINE, MUTED, SKY, VIOLET};
use crate::widgets::{self, with_alpha};

/// 节点类型（决定颜色与形状）。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum NodeKind {
    /// 常规星点（已学）。
    Normal,
    /// 正在学（天蓝）。
    Learning,
    /// 教学路径跳过（暗色虚线圈）。
    Skip,
    /// 待补（暗色）。
    Pending,
    /// 薄弱 / 迷雾区（暗、大光晕）。
    Mist,
    /// 跨章 / 方法关联（紫）。
    Cross,
}

/// 星图节点。
#[derive(Clone, Debug)]
pub struct StarNode {
    /// 归一化坐标 0..1。
    pub x: f32,
    /// 归一化坐标 0..1。
    pub y: f32,
    /// 主标签。
    pub label: String,
    /// 副标签（可选，小字）。
    pub sub: Option<String>,
    /// 类型。
    pub kind: NodeKind,
    /// 是否高亮标签（重点节点）。
    pub major: bool,
}

/// 连线类型。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum EdgeKind {
    /// 前置 / 后继。
    Prereq,
    /// 跨章同源 / 方法关联（紫）。
    Cross,
    /// 教学路径跳过（暗虚线）。
    Skip,
}

/// 连线。
#[derive(Clone, Copy, Debug)]
pub struct StarEdge {
    /// 起点节点下标。
    pub a: usize,
    /// 终点节点下标。
    pub b: usize,
    /// 类型。
    pub kind: EdgeKind,
}

/// 星图数据。
#[derive(Clone, Debug, Default)]
pub struct StarMap {
    /// 节点。
    pub nodes: Vec<StarNode>,
    /// 连线。
    pub edges: Vec<StarEdge>,
}

/// 星图视图状态（缩放 / 平移 / 选中）。缩放范围 0.8..1.8（不套用 0..1 的 `Animated01`）。
#[derive(Clone, Debug)]
pub struct StarMapView {
    /// 缩放（1.0 为适配画布）。
    pub zoom: f32,
    /// 缩放目标（1.0 基准，范围 0.8..1.8）。
    pub zoom_target: f32,
    /// 平移（逻辑像素）。
    pub pan: egui::Vec2,
    /// 画布缩放（逻辑像素 → egui points；1.0 为基准）。
    ///
    /// 手机端画布在真机小屏/横屏时会等比缩小（约 0.43～0.76），此时节点半径、标签字号、
    /// 平移偏移都要按它等比缩小，否则节点和文字相对星图会显得过大、互相挤压。
    /// 由调用方每帧写入（`Canvas::scale`）；默认 1.0（预览窗口 / 桌面端不变）。
    pub scale: f32,
    /// 选中节点下标。
    pub selected: Option<usize>,
    /// 选中弹出动画。
    pub select_anim: Animated01,
}

impl Default for StarMapView {
    fn default() -> Self {
        Self {
            zoom: 1.0,
            zoom_target: 1.0,
            pan: vec2(0.0, 0.0),
            scale: 1.0,
            selected: None,
            select_anim: Animated01::new(0.0),
        }
    }
}

impl StarMapView {
    /// 选中某节点（或取消）。
    pub fn select(&mut self, index: Option<usize>) {
        if self.selected != index {
            self.selected = index;
            self.select_anim.snap(0.0);
            self.select_anim
                .set_target(if index.is_some() { 1.0 } else { 0.0 });
        }
    }

    /// 推进动画；返回是否仍在动画中。
    pub fn update(&mut self, dt: f32, reduce_motion: bool) -> bool {
        if reduce_motion {
            self.zoom = self.zoom_target;
        } else if dt > 0.0 {
            let k = 1.0 - (-9.0 * dt).exp();
            self.zoom += (self.zoom_target - self.zoom) * k;
            if (self.zoom_target - self.zoom).abs() < 0.001 {
                self.zoom = self.zoom_target;
            }
        }
        self.select_anim.update_or_snap(dt, reduce_motion);
        self.is_animating()
    }

    /// 是否仍在动画中（缩放或选中）。
    pub fn is_animating(&self) -> bool {
        (self.zoom_target - self.zoom).abs() > 0.001 || self.select_anim.is_animating()
    }

    /// 缩放到目标值（夹在 0.8..1.8）。
    pub fn set_zoom_target(&mut self, z: f32) {
        self.zoom_target = z.clamp(0.8, 1.8);
    }

    /// 复位视图。
    pub fn reset(&mut self) {
        self.set_zoom_target(1.0);
        self.pan = vec2(0.0, 0.0);
    }
}

/// 节点在画布中的屏幕坐标。
pub fn node_positions(rect: Rect, map: &StarMap, view: &StarMapView) -> Vec<Pos2> {
    let zoom = view.zoom.max(0.5);
    let s = view.scale.max(0.1);
    let center = rect.center();
    let base = rect.size().min_elem() * 0.86;
    map.nodes
        .iter()
        .map(|n| {
            let dx = (n.x - 0.5) * base * zoom;
            let dy = (n.y - 0.5) * base * zoom;
            // pan 以逻辑像素存储（拖拽时按画布 scale 折算），这里换回 points。
            pos2(
                center.x + dx + view.pan.x * s,
                center.y + dy + view.pan.y * s,
            )
        })
        .collect()
}

/// 命中测试：返回距离 `pos` 最近且在 `radius` 内的节点下标。
pub fn hit_test(positions: &[Pos2], pos: Pos2, radius: f32) -> Option<usize> {
    let mut best: Option<(usize, f32)> = None;
    for (i, p) in positions.iter().enumerate() {
        let d = p.distance(pos);
        if d <= radius && best.is_none_or(|(_, bd)| d < bd) {
            best = Some((i, d));
        }
    }
    best.map(|(i, _)| i)
}

/// 节点基础半径。
fn node_radius(kind: NodeKind, major: bool, zoom: f32) -> f32 {
    let base = match kind {
        NodeKind::Mist => 9.0,
        NodeKind::Skip | NodeKind::Pending => 5.5,
        NodeKind::Cross => 6.5,
        NodeKind::Learning => 7.5,
        NodeKind::Normal => 6.0,
    };
    let z = 0.85 + 0.15 * zoom;
    if major { base * 1.15 * z } else { base * z }
}

/// 节点主色。
fn node_color(kind: NodeKind) -> Color32 {
    match kind {
        NodeKind::Normal => GOLD,
        NodeKind::Learning => SKY,
        NodeKind::Skip | NodeKind::Pending => DIM,
        NodeKind::Mist => with_alpha(DIM, 140),
        NodeKind::Cross => VIOLET,
    }
}

/// 画星图：先连线后节点，最后标签。返回节点屏幕坐标（供点击命中）。
#[allow(clippy::too_many_arguments)]
pub fn draw(
    p: &Painter,
    rect: Rect,
    map: &StarMap,
    view: &StarMapView,
    time: f32,
    reduce_motion: bool,
    show_all_labels: bool,
) -> Vec<Pos2> {
    let positions = node_positions(rect, map, view);
    let zoom = view.zoom.max(0.5);
    let s = view.scale.max(0.1);
    let clip = p.with_clip_rect(rect);

    // 迷雾区：几个大而暗的光晕（节点类型 Mist 时额外画）。
    for (i, n) in map.nodes.iter().enumerate() {
        if n.kind == NodeKind::Mist {
            let c = positions[i];
            let r = 44.0 * zoom * s;
            clip.circle_filled(c, r, Color32::from_rgba_unmultiplied(10, 22, 52, 120));
            clip.circle_stroke(c, r, Stroke::new(1.0, with_alpha(LINE, 60)));
        }
    }

    // 连线。
    for e in &map.edges {
        let (Some(&a), Some(&b)) = (positions.get(e.a), positions.get(e.b)) else {
            continue;
        };
        match e.kind {
            EdgeKind::Prereq => {
                paint_constellation(&clip, &[a, b], 0.42);
            }
            EdgeKind::Cross => {
                let col = with_alpha(VIOLET, 90);
                dashed_line(&clip, a, b, 5.0, 4.0, Stroke::new(1.0, col));
            }
            EdgeKind::Skip => {
                let col = with_alpha(DIM, 70);
                dashed_line(&clip, a, b, 3.0, 4.0, Stroke::new(1.0, col));
            }
        }
    }

    // 选中节点的连线高亮（金色细线到直接邻居）。
    if let Some(sel) = view.selected {
        let sel_t = view.select_anim.value();
        if sel_t > 0.01
            && let Some(&center) = positions.get(sel)
        {
            for e in &map.edges {
                let other = if e.a == sel {
                    e.b
                } else if e.b == sel {
                    e.a
                } else {
                    continue;
                };
                if let Some(&o) = positions.get(other) {
                    clip.line_segment(
                        [center, o],
                        Stroke::new(1.0, with_alpha(GOLD, (sel_t * 110.0) as u8)),
                    );
                }
            }
        }
    }

    // 节点。
    for (i, n) in map.nodes.iter().enumerate() {
        let c = positions[i];
        let r = node_radius(n.kind, n.major, zoom) * s;
        let color = node_color(n.kind);
        let selected = view.selected == Some(i);

        // 呼吸（常规星点 7s；专注态 / reduce_motion 关闭）
        let tw = if reduce_motion || n.kind == NodeKind::Mist || n.kind == NodeKind::Skip {
            1.0
        } else {
            twinkle(time, i as f32 * 0.9, 7.0)
        };

        match n.kind {
            NodeKind::Skip => {
                // 虚线圈（用 8 段短弧近似）
                for k in 0..8 {
                    let a0 = k as f32 * std::f32::consts::TAU / 8.0;
                    let a1 = a0 + std::f32::consts::TAU / 16.0;
                    let p0 = pos2(c.x + r * a0.cos(), c.y + r * a0.sin());
                    let p1 = pos2(c.x + r * a1.cos(), c.y + r * a1.sin());
                    clip.line_segment([p0, p1], Stroke::new(1.2, color));
                }
            }
            NodeKind::Mist => {
                clip.circle_filled(c, r, with_alpha(Color32::from_rgb(12, 24, 56), 220));
                clip.circle_stroke(c, r, Stroke::new(1.0, with_alpha(DIM, 120)));
            }
            _ => {
                // 已点亮星点的小余晖
                clip.circle_filled(c, r * 2.4, with_alpha(color, (16.0 * tw) as u8));
                clip.circle_filled(
                    c,
                    r,
                    with_alpha(color, (190.0 + 60.0 * tw).min(255.0) as u8),
                );
                if n.major {
                    clip.circle_stroke(c, r + 2.5, Stroke::new(1.0, with_alpha(color, 110)));
                }
            }
        }

        if selected {
            let t = view.select_anim.value();
            // 金色选中星环（1px 描边，面积小，不计入金色预算）
            let ring_r = r + (6.0 + (1.0 - t) * 4.0) * s;
            paint_star_halo(&clip, c, r * 2.2 * t.max(0.3), with_alpha(GOLD_DEEP, 40));
            clip.circle_stroke(
                c,
                ring_r,
                Stroke::new(1.2, with_alpha(GOLD, (t * 230.0) as u8)),
            );
            clip.circle_filled(c, 2.0 * s, GOLD);
        }

        // 标签：缩放足够大，或选中、或 major 时显示；否则只显示点。
        let show = show_all_labels || selected || n.major || zoom >= 1.05;
        if show {
            let size = (10.5 * (0.9 + 0.1 * zoom)).clamp(9.0, 13.0) * s;
            let label_color = if selected {
                GOLD
            } else if n.kind == NodeKind::Mist {
                with_alpha(MUTED, 150)
            } else {
                MUTED
            };
            let label = if selected && n.sub.is_some() {
                format!("{} · {}", n.label, n.sub.as_deref().unwrap_or(""))
            } else {
                n.label.clone()
            };
            // 标签放在点下方；靠边的点向内侧对齐
            let below = c.y + r + 4.0 * s;
            let anchor_x = if c.x < rect.left() + rect.width() * 0.2 {
                egui::Align2::LEFT_TOP
            } else if c.x > rect.right() - rect.width() * 0.2 {
                egui::Align2::RIGHT_TOP
            } else {
                egui::Align2::CENTER_TOP
            };
            let pos = pos2(c.x, below);
            // 半透明底衬，保证在连线/星点上可读
            let est_w = widgets::estimate_text_width(&label, size) + 8.0;
            let bg =
                Rect::from_center_size(pos2(pos.x, pos.y + size * 0.5), vec2(est_w, size + 5.0));
            clip.rect_filled(bg, 4.0, Color32::from_rgba_unmultiplied(5, 10, 28, 150));
            clip.text(pos, anchor_x, label, crate::theme::font(size), label_color);
        }
    }

    positions
}

/// 虚线线段。
fn dashed_line(p: &Painter, a: Pos2, b: Pos2, dash: f32, gap: f32, stroke: Stroke) {
    let len = a.distance(b);
    if len <= 0.5 {
        return;
    }
    let dir = (b - a) / len;
    let mut t = 0.0;
    while t < len {
        let t1 = (t + dash).min(len);
        p.line_segment([a + dir * t, a + dir * t1], stroke);
        t += dash + gap;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_map() -> StarMap {
        StarMap {
            nodes: vec![
                StarNode {
                    x: 0.5,
                    y: 0.5,
                    label: "动量守恒".into(),
                    sub: None,
                    kind: NodeKind::Learning,
                    major: true,
                },
                StarNode {
                    x: 0.2,
                    y: 0.3,
                    label: "动能定理".into(),
                    sub: None,
                    kind: NodeKind::Normal,
                    major: false,
                },
                StarNode {
                    x: 0.8,
                    y: 0.7,
                    label: "机械能守恒".into(),
                    sub: None,
                    kind: NodeKind::Cross,
                    major: false,
                },
            ],
            edges: vec![
                StarEdge {
                    a: 0,
                    b: 1,
                    kind: EdgeKind::Prereq,
                },
                StarEdge {
                    a: 0,
                    b: 2,
                    kind: EdgeKind::Cross,
                },
            ],
        }
    }

    #[test]
    fn hit_test_finds_nearest_within_radius() {
        let positions = vec![pos2(10.0, 10.0), pos2(40.0, 10.0)];
        assert_eq!(hit_test(&positions, pos2(11.0, 11.0), 24.0), Some(0));
        assert_eq!(hit_test(&positions, pos2(39.0, 12.0), 24.0), Some(1));
        assert_eq!(hit_test(&positions, pos2(25.0, 30.0), 24.0), None);
    }

    #[test]
    fn positions_scale_with_zoom_and_pan() {
        let map = sample_map();
        let rect = Rect::from_min_size(pos2(0.0, 0.0), vec2(390.0, 360.0));
        let mut view = StarMapView::default();
        let p1 = node_positions(rect, &map, &view);
        view.set_zoom_target(1.5);
        view.zoom = 1.5;
        view.pan = vec2(12.0, -6.0);
        let p2 = node_positions(rect, &map, &view);
        assert!((p2[0].x - (p1[0].x + 12.0)).abs() < 1e-3);
        assert!((p2[0].y - (p1[0].y - 6.0)).abs() < 1e-3);
        // 偏离中心的点在放大后更远
        assert!((p2[1].x - rect.center().x).abs() > (p1[1].x - rect.center().x).abs());
    }

    #[test]
    fn zoom_target_is_clamped() {
        let mut view = StarMapView::default();
        view.set_zoom_target(9.0);
        assert_eq!(view.zoom_target, 1.8);
        view.set_zoom_target(0.1);
        assert_eq!(view.zoom_target, 0.8);
        view.reset();
        assert_eq!(view.zoom_target, 1.0);
        assert_eq!(view.pan, vec2(0.0, 0.0));
    }

    #[test]
    fn zoom_converges_and_can_be_reduced() {
        let mut view = StarMapView::default();
        view.set_zoom_target(1.6);
        for _ in 0..300 {
            view.update(0.016, false);
        }
        assert!((view.zoom - 1.6).abs() < 0.01);
        assert!(!view.is_animating());
        view.set_zoom_target(0.8);
        view.update(0.016, true);
        assert_eq!(view.zoom, 0.8);
        assert!(!view.is_animating());
    }

    #[test]
    fn select_triggers_animation() {
        let mut view = StarMapView::default();
        view.select(Some(0));
        assert!(view.select_anim.is_animating());
        for _ in 0..200 {
            view.update(0.016, false);
        }
        assert!((view.select_anim.value() - 1.0).abs() < 0.01);
        view.select(None);
        assert_eq!(view.selected, None);
    }
}
