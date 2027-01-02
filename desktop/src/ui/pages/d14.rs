//! D-14 账户与角色：账号列表（演示）/ 当前登录身份 / 权限表 + 口径提示。
//!
//! - 真实：`GET /auth/me`（当前登录）、`POST /auth/logout`（退出登录走 `disconnect_remote`）。
//! - 服务端没有「账号列表 / 改角色 / 删账号 / 其它会话列表」接口 → 按钮可见但置灰并写明「接口未开放」。
//! - 角色口径按服务端实现：首个注册账号 admin、其余 member（与设计方案 v0.5「全员管理员」不一致，待口径裁决）。

use egui::{Align2, Color32, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo_p12;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote::RemoteStatus;
use crate::ui::state::{DesktopState, INNER_X0};

const LEFT_X: f32 = INNER_X0;
const LEFT_W: f32 = 392.0;
const MID_X: f32 = LEFT_X + LEFT_W + 12.0;
const MID_W: f32 = 300.0;
const RIGHT_X: f32 = MID_X + MID_W + 12.0;
const TOP_Y: f32 = 118.0;

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 468）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 高屏时的额外高度（1440×900 时 0）。
fn extra_h(c: &Canvas) -> f32 {
    (c.vh - crate::ui::state::LOGICAL_H).max(0.0)
}

/// 绘制 D-14。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| draw_top(ui, c, st, real));
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_accounts(ui, c, st, real, reduce)
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_current(ui, c, st, real, reduce)
    });
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| draw_perms(ui, c, real));
}

fn draw_top(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, real: bool) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0,
        y,
        "自建实例 · 本地账号",
        SKY,
        with_alpha(SKY, 14),
        Some(with_alpha(SKY, 80)),
        10.0,
    );
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0 + 150.0,
        y,
        "首个 admin · 其后 member",
        GOLD,
        with_alpha(GOLD, 16),
        Some(with_alpha(GOLD, 90)),
        10.0,
    );
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0 + 330.0,
        y,
        if real {
            "真实 · GET /admin/users"
        } else {
            "离线示例数据"
        },
        if real { OK } else { MUTED },
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 170)),
        9.5,
    );
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 96.0,
        y - 15.0,
        96.0,
        30.0,
        "退出登录",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        if real {
            st.disconnect_remote();
        } else {
            st.toast.show("未连接服务端，没有可退出的会话");
        }
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 96.0 - 8.0 - 106.0,
        y - 15.0,
        106.0,
        30.0,
        "注册新账号",
        ButtonKind::Primary,
        reduce,
        true,
    ) {
        st.toast.show(if real {
            "注册新账号：请在「设置」页填写新的用户名 / 口令并勾选「先注册再登录」"
        } else {
            "注册走 POST /auth/register（首个 admin，其后 member）：请在设置页登录表单里勾选「先注册再登录」"
        });
    }
    text(
        &p,
        c.pt(INNER_X0, 104.0),
        Align2::LEFT_CENTER,
        "POST /auth/register · POST /auth/login · POST /auth/logout · GET /auth/me · GET/PATCH /admin/users（管理员）　｜　删除账号 / 会话列表暂不支持",
        c.px(9.5),
        DIM,
    );
}

fn role_pill(p: &egui::Painter, c: &Canvas, x: f32, y: f32, role: &str) -> f32 {
    let (fg, bg, bd) = if role == "admin" {
        (GOLD, with_alpha(GOLD, 22), Some(with_alpha(GOLD, 110)))
    } else {
        (SKY, with_alpha(SKY, 14), Some(with_alpha(SKY, 80)))
    };
    kit::pill_at(p, c, x, y, role, fg, bg, bd, 9.5)
}

fn avatar(p: &egui::Painter, c: &Canvas, cx: f32, cy: f32, glyph: &str, color: Color32) {
    p.circle_filled(c.pt(cx, cy), c.px(15.0), with_alpha(color, 46));
    p.circle_stroke(
        c.pt(cx, cy),
        c.px(15.0),
        egui::Stroke::new(1.0, with_alpha(color, 160)),
    );
    text(
        p,
        c.pt(cx, cy),
        Align2::CENTER_CENTER,
        glyph,
        c.px(13.0),
        color,
    );
}

fn draw_accounts(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, real: bool, reduce: bool) {
    let p = ui.painter().clone();
    let h = 462.0 + extra_h(c);
    kit::panel_dense(&p, c.rect(LEFT_X, TOP_Y, LEFT_W, h), 15.0);
    let x = LEFT_X + 14.0;
    let w = LEFT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 24.0,
        w,
        "账号列表",
        "GET /admin/users · 仅管理员（离线为示例账号）",
    );
    kit::hline(&p, c, x, x + w, TOP_Y + 42.0, with_alpha(LINE, 170));
    let mut y = TOP_Y + 58.0;
    if real {
        let my_role = st.remote_role().to_owned();
        let me = st.remote.status_username().unwrap_or_default();
        if st.accounts.forbidden || my_role != "admin" {
            widgets::paragraph(
                &p,
                c.rect(x, y, w, 60.0),
                "仅管理员可查看账号列表与管理角色（403 FORBIDDEN）。当前账号无权限；请用管理员账号登录后重试。",
                c.px(10.5),
                INK2,
                c.px(16.5),
            );
        } else {
            let users = st.admin_users_view();
            if users.is_empty() {
                widgets::paragraph(
                    &p,
                    c.rect(x, y, w, 56.0),
                    if st.accounts.list.loading {
                        "正在读取账号列表…"
                    } else {
                        "暂无账号数据：点右上「刷新」重新读取。"
                    },
                    c.px(10.5),
                    MUTED,
                    c.px(16.5),
                );
            } else {
                for u in users.iter().take(5) {
                    let is_self = !me.is_empty() && u.username == me;
                    let r = c.rect(LEFT_X + 6.0, y - 4.0, LEFT_W - 12.0, 56.0);
                    if is_self {
                        p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(GOLD, 12));
                        kit::outline(&p, r, 8.0, with_alpha(GOLD, 110));
                    }
                    let glyph = u
                        .label()
                        .chars()
                        .next()
                        .map(|ch| ch.to_string())
                        .unwrap_or_default();
                    let col = if u.role == "admin" { GOLD } else { MUTED };
                    avatar(&p, c, x + 18.0, y + 20.0, &glyph, col);
                    let shown = crate::ui::remote::clip_chars(&u.label(), 10);
                    text(
                        &p,
                        c.pt(x + 42.0, y + 12.0),
                        Align2::LEFT_CENTER,
                        &shown,
                        c.px(12.0),
                        INK,
                    );
                    let pu = x + 46.0 + kit::est_w(&shown, 12.0);
                    let nw = role_pill(&p, c, pu, y + 12.0, &u.role);
                    if is_self {
                        let _ = kit::pill_at(
                            &p,
                            c,
                            pu + nw + 4.0,
                            y + 12.0,
                            "当前",
                            GOLD,
                            with_alpha(GOLD, 20),
                            Some(with_alpha(GOLD, 100)),
                            8.5,
                        );
                    }
                    let created = if u.created_at.is_empty() {
                        "—".to_owned()
                    } else {
                        crate::ui::remote::short_time(&u.created_at)
                    };
                    text(
                        &p,
                        c.pt(x + 42.0, y + 32.0),
                        Align2::LEFT_CENTER,
                        crate::ui::remote::clip_chars(
                            &format!("@{} · 创建 {}", u.username, created),
                            36,
                        ),
                        c.px(9.5),
                        DIM,
                    );
                    let (label, target_role) = if u.role == "admin" {
                        ("设为成员", "member")
                    } else {
                        ("设为管理员", "admin")
                    };
                    let can = my_role == "admin" && !is_self && !st.accounts.list.busy;
                    if kit::btn(
                        ui,
                        c,
                        x + w - 82.0,
                        y + 8.0,
                        82.0,
                        24.0,
                        label,
                        ButtonKind::Ghost,
                        reduce,
                        can,
                    ) {
                        st.set_user_role(&u.id, target_role);
                    }
                    if is_self {
                        text(
                            &p,
                            c.pt(x + w - 44.0, y + 34.0),
                            Align2::RIGHT_CENTER,
                            "当前账号不可改角色",
                            c.px(8.5),
                            DIM,
                        );
                    }
                    y += 60.0;
                }
                text(
                    &p,
                    c.pt(x, y + 2.0),
                    Align2::LEFT_CENTER,
                    format!(
                        "显示 {} 个账号 · 服务端共 {} 个",
                        users.len().min(5),
                        st.accounts.total
                    ),
                    c.px(9.0),
                    DIM,
                );
            }
        }
        if let Some(e) = st.accounts.list.error.clone() {
            text(
                &p,
                c.pt(x, TOP_Y + h - 172.0),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(&format!("读取失败：{e}"), 48),
                c.px(9.0),
                DANGER,
            );
        }
    } else {
        for (i, (name, role, handle, meta, status, online)) in demo_p12::ACCOUNTS.iter().enumerate()
        {
            let r = c.rect(LEFT_X + 6.0, y - 4.0, LEFT_W - 12.0, 56.0);
            if i == 0 {
                p.rect_filled(r, q1_ui::theme::cr(8.0), with_alpha(GOLD, 12));
                kit::outline(&p, r, 8.0, with_alpha(GOLD, 110));
            }
            let glyph = if i == 0 {
                "星".to_owned()
            } else {
                name.chars()
                    .next()
                    .map(|c| c.to_string())
                    .unwrap_or_default()
            };
            let col = if i == 0 { GOLD } else { MUTED };
            avatar(&p, c, x + 18.0, y + 20.0, &glyph, col);
            text(
                &p,
                c.pt(x + 42.0, y + 12.0),
                Align2::LEFT_CENTER,
                *name,
                c.px(12.5),
                INK,
            );
            let nw = role_pill(&p, c, x + 46.0 + kit::est_w(name, 12.5), y + 12.0, role);
            if i == 0 {
                let _ = kit::pill_at(
                    &p,
                    c,
                    x + 50.0 + kit::est_w(name, 12.5) + nw,
                    y + 12.0,
                    "当前",
                    GOLD,
                    with_alpha(GOLD, 20),
                    Some(with_alpha(GOLD, 100)),
                    8.5,
                );
            }
            let (dotc, fg) = if *online { (OK, OK) } else { (MUTED, MUTED) };
            widgets::dot_label(
                &p,
                c.pt(x + w - 78.0, y + 12.0),
                dotc,
                status,
                c.px(9.0),
                fg,
            );
            text(
                &p,
                c.pt(x + 42.0, y + 32.0),
                Align2::LEFT_CENTER,
                crate::ui::remote::clip_chars(&format!("{handle} · {meta}"), 40),
                c.px(9.5),
                DIM,
            );
            y += 60.0;
        }
    }
    // 置灰按钮：删除账号（暂不支持）；改角色在真实账号行内操作
    let by = TOP_Y + h - 150.0;
    if kit::btn(
        ui,
        c,
        x,
        by,
        150.0,
        28.0,
        "删除账号 · 暂不支持",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰
    }
    text(
        &p,
        c.pt(x + w, by),
        Align2::RIGHT_CENTER,
        "角色调整在账号行内完成",
        c.px(9.0),
        DIM,
    );
    kit::note_line(
        &p,
        c,
        x,
        by + 40.0,
        w,
        56.0,
        "账号列表与改角色仅管理员可用；服务端禁止移除最后一个管理员（失败时显示服务端错误码）。删除账号与其它设备会话列表暂不支持。",
        NoteKind::Info,
        9.5,
    );
    let _ = real;
}

fn draw_current(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, real: bool, reduce: bool) {
    let p = ui.painter().clone();
    let h = 350.0 + extra_h(c);
    kit::panel_dense(&p, c.rect(MID_X, TOP_Y, MID_W, h), 15.0);
    let x = MID_X + 14.0;
    let w = MID_W - 28.0;
    kit::section(&p, c, x, TOP_Y + 24.0, w, "当前登录身份", "GET /auth/me");
    kit::hline(&p, c, x, x + w, TOP_Y + 42.0, with_alpha(LINE, 170));
    let (name, role, handle) = if real {
        match &st.remote.status {
            RemoteStatus::Connected { username, role } => {
                (username.clone(), role.clone(), username.clone())
            }
            _ => ("未登录".to_owned(), "—".to_owned(), "—".to_owned()),
        }
    } else {
        (
            "阿星".to_owned(),
            "admin".to_owned(),
            "@axing · usr_demo01".to_owned(),
        )
    };
    let glyph: String = name
        .chars()
        .next()
        .map(|ch| ch.to_string())
        .unwrap_or_default();
    avatar(&p, c, x + 18.0, TOP_Y + 70.0, &glyph, GOLD);
    text(
        &p,
        c.pt(x + 42.0, TOP_Y + 62.0),
        Align2::LEFT_CENTER,
        &name,
        c.px(13.0),
        INK,
    );
    let rw = role_pill(
        &p,
        c,
        x + 46.0 + kit::est_w(&name, 13.0),
        TOP_Y + 62.0,
        &role,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + 52.0 + kit::est_w(&name, 13.0) + rw,
        TOP_Y + 62.0,
        "在线",
        OK,
        with_alpha(OK, 18),
        Some(with_alpha(OK, 100)),
        8.5,
    );
    text(
        &p,
        c.pt(x + 42.0, TOP_Y + 82.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&handle, 30),
        c.px(9.5),
        DIM,
    );
    kit::hline(&p, c, x, x + w, TOP_Y + 104.0, with_alpha(LINE, 170));
    let rows: [(&str, String, Color32); 6] = [
        (
            "账号 ID",
            if real {
                "—（账号列表可查看 ID）".to_owned()
            } else {
                "usr_demo01".to_owned()
            },
            INK2,
        ),
        (
            "角色",
            if role == "admin" {
                "admin（管理员）".to_owned()
            } else {
                format!("{role}（成员）")
            },
            INK2,
        ),
        (
            "登录方式",
            "本地密码 · scrypt 校验 · Bearer 会话".to_owned(),
            INK2,
        ),
        (
            "会话状态",
            if real {
                "有效 · 本机已连接".to_owned()
            } else {
                "有效 · 本机在线".to_owned()
            },
            OK,
        ),
        (
            "签发时间",
            if real {
                "—".to_owned()
            } else {
                "2027-01-01 22:06".to_owned()
            },
            DIM,
        ),
        (
            "有效期 / 上次登录",
            if real {
                "—".to_owned()
            } else {
                "2027-01-08 22:40 · 12-31 22:06 · 本机".to_owned()
            },
            DIM,
        ),
    ];
    let mut y = TOP_Y + 124.0;
    for (k, v, col) in rows {
        text(&p, c.pt(x, y), Align2::LEFT_CENTER, k, c.px(9.5), DIM);
        text(
            &p,
            c.pt(x + 86.0, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&v, 30),
            c.px(10.0),
            col,
        );
        y += 22.0;
    }
    // 按钮行
    let by = TOP_Y + 274.0;
    if kit::btn(
        ui,
        c,
        x,
        by,
        84.0,
        28.0,
        "刷新 /auth/me",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        if real {
            st.whoami();
        } else {
            st.toast.show("未连接服务端：连接后可读取 /auth/me");
        }
    }
    if kit::btn(
        ui,
        c,
        x + 92.0,
        by - 12.0,
        92.0,
        28.0,
        "退出当前会话",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        if real {
            st.disconnect_remote();
        } else {
            st.toast.show("未连接服务端，没有可退出的会话");
        }
    }
    if kit::btn(
        ui,
        c,
        x,
        by + 36.0,
        120.0,
        28.0,
        "其它会话列表 · 暂不支持",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰
    }
    let _ = w;
    kit::para(
        &p,
        c,
        x,
        TOP_Y + h + 44.0,
        w,
        "登录成功签发 Bearer 会话；退出登录（POST /auth/logout）撤销当前会话。未登录或会话失效 → 401 UNAUTHENTICATED；登录失败 → 401 INVALID_CREDENTIALS。当前只提供当前会话（/auth/me），其它设备会话列表暂不支持。",
        9.0,
        DIM,
        14.5,
    );
}

fn draw_perms(ui: &mut Ui, c: &Canvas, real: bool) {
    let p = ui.painter().clone();
    let h = 462.0 + extra_h(c);
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, right_w(c), h), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    kit::section(&p, c, x, TOP_Y + 24.0, w, "权限说明", "管理员与成员");
    kit::hline(&p, c, x, x + w, TOP_Y + 42.0, with_alpha(LINE, 170));
    let col1 = x;
    let col2 = x + w - 300.0;
    let col3 = x + w - 130.0;
    let hy = TOP_Y + 58.0;
    text(
        &p,
        c.pt(col1, hy),
        Align2::LEFT_CENTER,
        "操作",
        c.px(9.5),
        DIM,
    );
    text(
        &p,
        c.pt(col2, hy),
        Align2::LEFT_CENTER,
        "admin",
        c.px(9.5),
        DIM,
    );
    text(
        &p,
        c.pt(col3, hy),
        Align2::LEFT_CENTER,
        "member",
        c.px(9.5),
        DIM,
    );
    kit::hline(&p, c, x, x + w, hy + 10.0, with_alpha(LINE, 170));
    let rows: [(&str, &str, &str, Option<&str>); 7] = [
        ("提交审核 submit", "✓ 可", "✓ 可", None),
        ("撤回自己的提交 withdraw", "✓ 可", "✓ 可", None),
        (
            "审核决定 decide（通过 / 修改后通过 / 驳回）",
            "✓ 可",
            "✕ 403 FORBIDDEN",
            Some("X403"),
        ),
        (
            "下架已通过内容 archive",
            "✓ 可",
            "✕ 403 FORBIDDEN",
            Some("X403"),
        ),
        (
            "审核自己的提交",
            "✕ SELF_REVIEW_FORBIDDEN",
            "✕ 同左",
            Some("X403"),
        ),
        ("备份 / 校验 / 恢复", "✓ 仅 admin", "✕ 403", Some("X403")),
        (
            "注册新账号",
            "本地注册接口：首个 admin，其后 member",
            "",
            None,
        ),
    ];
    let mut y = hy + 28.0;
    for (op, a, b, kind) in rows {
        text(&p, c.pt(col1, y), Align2::LEFT_CENTER, op, c.px(10.0), INK2);
        let ac = if a.starts_with('✓') { OK } else { DANGER };
        text(&p, c.pt(col2, y), Align2::LEFT_CENTER, a, c.px(9.5), ac);
        if !b.is_empty() {
            let bc = if b.starts_with('✓') { OK } else { DANGER };
            text(&p, c.pt(col3, y), Align2::LEFT_CENTER, b, c.px(9.5), bc);
        }
        let _ = kind;
        y += 26.0;
    }
    kit::note_line(
        &p,
        c,
        x,
        TOP_Y + 280.0,
        w,
        62.0,
        "角色规则：首个注册账号为 admin，其余为 member；管理员可在账号列表调整角色，但不能移除最后一个管理员。",
        NoteKind::Info,
        9.5,
    );
    let mut px = x;
    let mut py = TOP_Y + 356.0;
    for label in [
        "UNAUTHENTICATED 401",
        "INVALID_CREDENTIALS 401",
        "USERNAME_TAKEN 409",
        "首个 admin · 其后 member",
    ] {
        let pw = kit::pill_w(label, 9.0) + 4.0;
        if px + pw > x + w {
            px = x;
            py += 24.0;
        }
        let _ = kit::pill_at(
            &p,
            c,
            px,
            py,
            label,
            SKY,
            with_alpha(SKY, 12),
            Some(with_alpha(SKY, 80)),
            9.0,
        );
        px += pw + 4.0;
    }
    kit::para(
        &p,
        c,
        x,
        py + 22.0,
        w,
        "错误码先翻译成中文再展示；密码只走 HTTPS / 本机回环，不回显、不写日志、不进截图。离线示例账号与时间仅用于界面展示。",
        9.5,
        DIM,
        15.0,
    );
    let _ = real;
}

#[cfg(test)]
mod layout_tests {
    use super::*;
    use egui::pos2;

    fn cv(vw: f32, vh: f32) -> Canvas {
        Canvas {
            origin: pos2(0.0, 0.0),
            scale: 1.0,
            vw,
            vh,
        }
    }

    #[test]
    fn right_panel_tracks_canvas_width() {
        let base = cv(1440.0, 900.0);
        assert!((right_w(&base) - 468.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&base) - base.inner_x1()).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((right_w(&wide) - 628.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&wide) - wide.inner_x1()).abs() < 1e-3);
    }

    #[test]
    fn panels_extend_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((extra_h(&base) - 0.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((extra_h(&tall) - 180.0).abs() < 1e-3);
    }
}
