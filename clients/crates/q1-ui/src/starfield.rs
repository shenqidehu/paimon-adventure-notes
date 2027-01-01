//! 星空背景：垂直渐变 + 光晕 + 闪烁星点（确定性伪随机，全部 Painter 自绘）。

use egui::epaint::Mesh;
use egui::{Color32, Painter, Pos2, Rect, Shape, pos2};

use crate::motion::twinkle;
use crate::theme::{BG0, BG1, BG2, SKY, VIOLET};

/// 一颗星（归一化坐标 0..1，随窗口尺寸缩放）。
#[derive(Clone, Copy, Debug)]
pub struct Star {
    /// 归一化 x（0..1）。
    pub x: f32,
    /// 归一化 y（0..1）。
    pub y: f32,
    /// 半径（逻辑像素）。
    pub r: f32,
    /// 闪烁相位。
    pub phase: f32,
    /// 闪烁周期（秒）；0 表示不闪。
    pub period: f32,
    /// 基础亮度（0..1）。
    pub alpha: f32,
    /// 是否暖色（金）星。
    pub warm: bool,
}

/// 确定性伪随机数发生器（xorshift64*），用于生成可复现的星点。
pub struct Rng(u64);

impl Rng {
    /// 以非零种子创建。
    pub fn new(seed: u64) -> Self {
        Self(if seed == 0 {
            0x9E37_79B9_7F4A_7C15
        } else {
            seed
        })
    }

    /// 下一个 u64。
    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// 下一个 [0, 1) 浮点。
    pub fn next_f32(&mut self) -> f32 {
        ((self.next_u64() >> 40) as f32) / (1u64 << 24) as f32
    }
}

/// 生成 `count` 颗星。
pub fn generate_stars(seed: u64, count: usize) -> Vec<Star> {
    let mut rng = Rng::new(seed);
    let mut out = Vec::with_capacity(count);
    for _ in 0..count {
        let x = rng.next_f32();
        let y = rng.next_f32();
        let big = rng.next_f32();
        let r = if big > 0.92 {
            1.7
        } else {
            0.5 + rng.next_f32() * 0.9
        };
        let phase = rng.next_f32() * std::f32::consts::TAU;
        let period = if rng.next_f32() > 0.35 {
            5.0 + rng.next_f32() * 4.0
        } else {
            0.0
        };
        let alpha = 0.25 + rng.next_f32() * 0.6;
        let warm = rng.next_f32() > 0.78;
        out.push(Star {
            x,
            y,
            r,
            phase,
            period,
            alpha,
            warm,
        });
    }
    out
}

/// 绘制整块背景：垂直渐变（BG0 → BG1 → BG2）+ 两团低透明光晕 + 星点。
pub fn paint_background(p: &Painter, rect: Rect, time: f32, reduce_motion: bool, stars: &[Star]) {
    paint_gradient(p, rect);

    // 左上冷蓝光晕 + 右下紫色光晕（同心圆叠加近似径向渐变）。
    let glow_a = pos2(
        rect.left() + rect.width() * 0.18,
        rect.top() + rect.height() * 0.12,
    );
    paint_glow(
        p,
        glow_a,
        rect.width() * 0.55,
        Color32::from_rgba_unmultiplied(48, 84, 190, 26),
    );
    let glow_b = pos2(
        rect.left() + rect.width() * 0.86,
        rect.top() + rect.height() * 0.78,
    );
    paint_glow(
        p,
        glow_b,
        rect.width() * 0.5,
        Color32::from_rgba_unmultiplied(103, 66, 190, 22),
    );

    for star in stars {
        let center = pos2(
            rect.left() + rect.width() * star.x,
            rect.top() + rect.height() * star.y,
        );
        let tw = if reduce_motion || star.period <= 0.0 {
            1.0
        } else {
            twinkle(time, star.phase, star.period)
        };
        let a = (star.alpha * tw * 255.0).clamp(0.0, 255.0) as u8;
        let color = if star.warm {
            Color32::from_rgba_unmultiplied(255, 217, 138, a)
        } else {
            Color32::from_rgba_unmultiplied(190, 220, 255, a)
        };
        p.circle_filled(center, star.r, color);
        if star.r > 1.4 {
            // 亮星的小十字光芒
            let arm = star.r * 3.2;
            let c = Color32::from_rgba_unmultiplied(220, 235, 255, a / 2);
            p.line_segment(
                [
                    pos2(center.x - arm, center.y),
                    pos2(center.x + arm, center.y),
                ],
                (0.7, c),
            );
            p.line_segment(
                [
                    pos2(center.x, center.y - arm),
                    pos2(center.x, center.y + arm),
                ],
                (0.7, c),
            );
        }
    }
}

fn paint_gradient(p: &Painter, rect: Rect) {
    let mut mesh = Mesh::default();
    let stops = [(0.0, BG0), (0.45, BG1), (0.8, BG2), (1.0, BG1)];
    for (t, color) in stops {
        let y = rect.top() + rect.height() * t;
        mesh.colored_vertex(pos2(rect.left(), y), color);
        mesh.colored_vertex(pos2(rect.right(), y), color);
    }
    let n = stops.len() as u32;
    for i in 0..n - 1 {
        let a = i * 2;
        mesh.add_triangle(a, a + 1, a + 2);
        mesh.add_triangle(a + 1, a + 3, a + 2);
    }
    p.add(Shape::mesh(mesh));
}

fn paint_glow(p: &Painter, center: Pos2, radius: f32, color: Color32) {
    // 从外到内 6 层同心圆，透明度线性叠加。
    let layers = 6;
    for i in (0..layers).rev() {
        let f = (i as f32 + 1.0) / layers as f32;
        let c = Color32::from_rgba_unmultiplied(
            color.r(),
            color.g(),
            color.b(),
            (color.a() as f32 * 0.42) as u8,
        );
        p.circle_filled(center, radius * f, c);
    }
}

/// 画一条星座连线（低透明天蓝）。
pub fn paint_constellation(p: &Painter, points: &[Pos2], alpha: f32) {
    if points.len() < 2 {
        return;
    }
    let a = (alpha.clamp(0.0, 1.0) * 255.0) as u8;
    let color = Color32::from_rgba_unmultiplied(SKY.r(), SKY.g(), SKY.b(), a);
    for w in points.windows(2) {
        p.line_segment([w[0], w[1]], (1.0, color));
    }
}

/// 画一个星点光晕（选中或高亮）。
pub fn paint_star_halo(p: &Painter, center: Pos2, radius: f32, color: Color32) {
    for i in (1..=4).rev() {
        let f = i as f32 / 4.0;
        let c = Color32::from_rgba_unmultiplied(
            color.r(),
            color.g(),
            color.b(),
            (color.a() as f32 * f) as u8,
        );
        p.circle_filled(center, radius * (0.6 + f * 0.9), c);
    }
    let _ = VIOLET;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rng_is_deterministic_and_in_range() {
        let mut a = Rng::new(42);
        let mut b = Rng::new(42);
        for _ in 0..10 {
            let x = a.next_f32();
            assert_eq!(x, b.next_f32());
            assert!((0.0..1.0).contains(&x));
        }
        let mut c = Rng::new(43);
        assert_ne!(a.next_u64(), c.next_u64());
    }

    #[test]
    fn stars_are_reproducible_and_normalized() {
        let s1 = generate_stars(7, 60);
        let s2 = generate_stars(7, 60);
        assert_eq!(s1.len(), 60);
        for (a, b) in s1.iter().zip(s2.iter()) {
            assert_eq!(a.x, b.x);
            assert_eq!(a.y, b.y);
            assert!((0.0..1.0).contains(&a.x));
            assert!((0.0..1.0).contains(&a.y));
            assert!(a.r > 0.0);
        }
    }
}
