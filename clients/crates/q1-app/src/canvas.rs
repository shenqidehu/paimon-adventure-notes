//! 逻辑坐标系（手机 390×844）到窗口像素的映射。

use egui::{Pos2, Rect, pos2, vec2};

/// 设计画布：固定逻辑尺寸 390×844，等比缩放并在窗口内居中。
#[derive(Clone, Copy, Debug)]
pub struct Canvas {
    /// 逻辑 (0,0) 在窗口中的位置。
    pub origin: Pos2,
    /// 逻辑 1 像素对应的窗口像素。
    pub scale: f32,
}

/// 手机逻辑宽度。
pub const LOGICAL_W: f32 = 390.0;
/// 手机逻辑高度。
pub const LOGICAL_H: f32 = 844.0;

impl Canvas {
    /// 由窗口可用矩形创建（等比缩放，居中）。
    pub fn new(full: Rect) -> Self {
        let scale = (full.width() / LOGICAL_W)
            .min(full.height() / LOGICAL_H)
            .clamp(0.3, 3.0);
        let size = vec2(LOGICAL_W * scale, LOGICAL_H * scale);
        let origin = full.center() - size * 0.5;
        Self { origin, scale }
    }

    /// 逻辑点 → 窗口坐标。
    pub fn pt(&self, x: f32, y: f32) -> Pos2 {
        pos2(
            self.origin.x + x * self.scale,
            self.origin.y + y * self.scale,
        )
    }

    /// 逻辑矩形 → 窗口矩形。
    pub fn rect(&self, x: f32, y: f32, w: f32, h: f32) -> Rect {
        Rect::from_min_size(self.pt(x, y), vec2(w * self.scale, h * self.scale))
    }

    /// 逻辑尺寸 → 窗口尺寸。
    pub fn px(&self, v: f32) -> f32 {
        v * self.scale
    }

    /// 整块画布区域。
    pub fn bounds(&self) -> Rect {
        self.rect(0.0, 0.0, LOGICAL_W, LOGICAL_H)
    }

    /// 竖直平移（屏幕切换入场动效用）。
    pub fn shifted_y(&self, dy: f32) -> Self {
        Self {
            origin: pos2(self.origin.x, self.origin.y + dy),
            scale: self.scale,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn canvas_fits_and_centers() {
        let full = Rect::from_min_size(pos2(0.0, 0.0), vec2(390.0, 844.0));
        let c = Canvas::new(full);
        assert!((c.scale - 1.0).abs() < 1e-6);
        assert_eq!(c.pt(0.0, 0.0), pos2(0.0, 0.0));
        assert_eq!(c.rect(0.0, 0.0, 390.0, 844.0), full);

        // 宽屏窗口：按高度适配，左右居中
        let wide = Rect::from_min_size(pos2(0.0, 0.0), vec2(1200.0, 844.0));
        let c2 = Canvas::new(wide);
        assert!((c2.scale - 1.0).abs() < 1e-6);
        assert!((c2.origin.x - 405.0).abs() < 1e-3);
    }

    #[test]
    fn canvas_scale_is_clamped_for_tiny_windows() {
        let tiny = Rect::from_min_size(pos2(0.0, 0.0), vec2(60.0, 100.0));
        let c = Canvas::new(tiny);
        assert_eq!(c.scale, 0.3);
    }
}
