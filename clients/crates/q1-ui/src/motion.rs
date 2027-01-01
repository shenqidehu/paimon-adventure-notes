//! 动效基础：缓动、收敛动画、呼吸、Toast 生命周期（全部时间驱动、可单测）。
//!
//! 设计原则（handoff §3 第 10 条）：动效克制、低频呼吸；`reduce_motion` 下全关；
//! 专注态只保留计时类动效。所有动画在未收敛时由页面层 `ctx.request_repaint()`。

use std::f32::consts::TAU;

/// 夹到 [0, 1]。
#[inline]
pub fn clamp01(v: f32) -> f32 {
    if v.is_nan() { 0.0 } else { v.clamp(0.0, 1.0) }
}

/// 缓出三次。
pub fn ease_out_cubic(t: f32) -> f32 {
    let t = clamp01(t);
    1.0 - (1.0 - t).powi(3)
}

/// 缓入缓出三次。
pub fn ease_in_out_cubic(t: f32) -> f32 {
    let t = clamp01(t);
    if t < 0.5 {
        4.0 * t * t * t
    } else {
        1.0 - (-2.0 * t + 2.0).powi(3) / 2.0
    }
}

/// 带回弹的缓出（用于星点选中、徽标弹出等小面积元素）。
pub fn ease_out_back(t: f32) -> f32 {
    let t = clamp01(t);
    const C1: f32 = 1.70158;
    const C3: f32 = C1 + 1.0;
    1.0 + C3 * (t - 1.0).powi(3) + C1 * (t - 1.0).powi(2)
}

/// 线性插值。
#[inline]
pub fn lerp(a: f32, b: f32, t: f32) -> f32 {
    a + (b - a) * t
}

/// 0..1 的平滑呼吸（周期 `period` 秒）；`period <= 0` 时恒为 0。
pub fn breathe(t: f32, period: f32) -> f32 {
    if period <= 0.0 {
        return 0.0;
    }
    0.5 - 0.5 * (TAU * (t / period)).cos()
}

/// 星点闪烁亮度系数（0.35..1.0）。
pub fn twinkle(t: f32, phase: f32, period: f32) -> f32 {
    if period <= 0.0 {
        return 1.0;
    }
    let w = 0.5 + 0.5 * (TAU * (t / period) + phase).sin();
    0.35 + 0.65 * w
}

/// 向目标值指数收敛的 0..1 动画量。
///
/// `update(dt)` 推进一帧；`speed` 越大越快。`reduce_motion` 时由调用方直接 `snap`。
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Animated01 {
    value: f32,
    target: f32,
    speed: f32,
}

impl Animated01 {
    /// 以初始值创建（值即目标，不处于动画中）。
    pub fn new(value: f32) -> Self {
        let v = clamp01(value);
        Self {
            value: v,
            target: v,
            speed: 6.0,
        }
    }

    /// 设置收敛速度（每秒的指数速率，默认 6.0）。
    pub fn with_speed(mut self, speed: f32) -> Self {
        self.speed = if speed.is_finite() && speed > 0.0 {
            speed
        } else {
            6.0
        };
        self
    }

    /// 设置目标值。
    pub fn set_target(&mut self, target: f32) {
        self.target = clamp01(target);
    }

    /// 直接跳到某个值（同时作为目标）。
    pub fn snap(&mut self, value: f32) {
        self.value = clamp01(value);
        self.target = self.value;
    }

    /// 当前值。
    pub fn value(&self) -> f32 {
        self.value
    }

    /// 目标值。
    pub fn target(&self) -> f32 {
        self.target
    }

    /// 是否仍在收敛（差值 > 0.001）。
    pub fn is_animating(&self) -> bool {
        (self.target - self.value).abs() > 0.001
    }

    /// 推进 `dt` 秒并返回当前值。`dt <= 0` 时不推进。
    pub fn update(&mut self, dt: f32) -> f32 {
        if dt > 0.0 && dt.is_finite() && self.is_animating() {
            let k = 1.0 - (-self.speed * dt).exp();
            self.value += (self.target - self.value) * k;
            if (self.target - self.value).abs() < 0.001 {
                self.value = self.target;
            }
            self.value = clamp01(self.value);
        }
        self.value
    }

    /// `reduce_motion` 场景：一步到位（直接取目标）。
    pub fn update_or_snap(&mut self, dt: f32, reduce_motion: bool) -> f32 {
        if reduce_motion {
            self.value = self.target;
        } else {
            self.update(dt);
        }
        self.value
    }
}

/// Toast 生命周期（淡入 0.18s、停留、淡出 0.35s）。
#[derive(Clone, Debug, Default)]
pub struct Toast {
    text: String,
    age: f32,
    life: f32,
    active: bool,
}

impl Toast {
    /// 展示一条 Toast（覆盖上一条）。
    pub fn show(&mut self, text: impl Into<String>) {
        self.text = text.into();
        self.age = 0.0;
        self.life = 2.2;
        self.active = true;
    }

    /// 推进生命周期；返回是否仍可见。
    pub fn update(&mut self, dt: f32) -> bool {
        if self.active {
            self.age += dt.max(0.0);
            if self.age >= self.life {
                self.active = false;
            }
        }
        self.active
    }

    /// 当前是否可见。
    pub fn is_active(&self) -> bool {
        self.active
    }

    /// 当前透明度（0..1）：淡入 + 淡出。
    pub fn alpha(&self) -> f32 {
        if !self.active {
            return 0.0;
        }
        let fade_in = (self.age / 0.18).clamp(0.0, 1.0);
        let fade_out = ((self.life - self.age) / 0.35).clamp(0.0, 1.0);
        ease_out_cubic(fade_in.min(fade_out))
    }

    /// 文本。
    pub fn text(&self) -> &str {
        &self.text
    }

    /// 关闭。
    pub fn dismiss(&mut self) {
        self.active = false;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn easings_stay_in_range() {
        for i in 0..=100 {
            let t = i as f32 / 100.0;
            for v in [ease_out_cubic(t), ease_in_out_cubic(t)] {
                assert!((0.0..=1.0).contains(&v), "t={t} v={v}");
            }
        }
        assert_eq!(ease_out_cubic(0.0), 0.0);
        assert!((ease_out_cubic(1.0) - 1.0).abs() < 1e-6);
        assert!((ease_in_out_cubic(0.5) - 0.5).abs() < 1e-6);
        assert_eq!(ease_out_cubic(-1.0), 0.0);
        assert_eq!(ease_out_cubic(2.0), 1.0);
    }

    #[test]
    fn ease_out_back_overshoots_then_lands() {
        assert_eq!(ease_out_back(0.0), 0.0);
        assert!((ease_out_back(1.0) - 1.0).abs() < 1e-5);
        assert!(ease_out_back(0.6) > 1.0);
    }

    #[test]
    fn animated01_converges_to_target() {
        let mut a = Animated01::new(0.0);
        a.set_target(1.0);
        assert!(a.is_animating());
        let mut t = 0.0;
        while a.is_animating() && t < 5.0 {
            a.update(0.016);
            t += 0.016;
        }
        assert!(!a.is_animating());
        assert_eq!(a.value(), 1.0);
        assert!(t < 3.0, "took {t}s");
    }

    #[test]
    fn animated01_snap_and_reduce_motion() {
        let mut a = Animated01::new(0.0).with_speed(4.0);
        a.set_target(0.7);
        assert_eq!(a.update_or_snap(0.016, true), 0.7);
        assert!(!a.is_animating());
        a.snap(0.2);
        assert_eq!(a.value(), 0.2);
        assert_eq!(a.target(), 0.2);
    }

    #[test]
    fn breathe_and_twinkle_ranges() {
        for i in 0..200 {
            let t = i as f32 * 0.11;
            let b = breathe(t, 7.0);
            assert!((0.0..=1.0).contains(&b));
            let w = twinkle(t, 1.3, 7.0);
            assert!((0.35..=1.0).contains(&w));
        }
        assert_eq!(breathe(1.0, 0.0), 0.0);
        assert_eq!(twinkle(1.0, 0.0, 0.0), 1.0);
    }

    #[test]
    fn toast_fades_in_and_out() {
        let mut toast = Toast::default();
        assert!(!toast.is_active());
        toast.show("已写入笔记");
        assert_eq!(toast.alpha(), 0.0);
        toast.update(0.2);
        assert!(toast.alpha() > 0.9);
        toast.update(1.0);
        assert!(toast.alpha() > 0.9);
        toast.update(1.3);
        assert!(!toast.is_active());
        assert_eq!(toast.alpha(), 0.0);
        assert_eq!(toast.text(), "已写入笔记");
    }
}
