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
const RIGHT_W: f32 = 1420.0 - RIGHT_X;
const TOP_Y: f32 = 118.0;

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
            "真实 · GET /auth/me"
        } else {
            "演示数据 · 自编账号"
        },
        if real { OK } else { MUTED },
        with_alpha(PANEL2, 180),
        Some(with_alpha(LINE, 170)),
        9.5,
    );
    if kit::btn(
        ui,
        c,
        1420.0 - 96.0,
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
            st.toast.show("演示态：未连接服务端，没有可退出的会话");
        }
    }
    if kit::btn(
        ui,
        c,
        1420.0 - 96.0 - 8.0 - 106.0,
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
        "POST /auth/register · POST /auth/login · POST /auth/logout · GET /auth/me　｜　会话列表 / 改角色 / 删账号：服务端无接口",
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
    let h = 462.0;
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
        "GET /auth/me · 仅当前账号；账号列表来自本地实例",
    );
    kit::hline(&p, c, x, x + w, TOP_Y + 42.0, with_alpha(LINE, 170));
    let mut y = TOP_Y + 58.0;
    if real {
        let (username, role) = match &st.remote.status {
            RemoteStatus::Connected { username, role } => (username.clone(), role.clone()),
            _ => ("—".to_owned(), "—".to_owned()),
        };
        avatar(
            &p,
            c,
            x + 18.0,
            y + 20.0,
            &username
                .chars()
                .next()
                .unwrap_or('?')
                .to_uppercase()
                .to_string(),
            GOLD,
        );
        text(
            &p,
            c.pt(x + 42.0, y + 14.0),
            Align2::LEFT_CENTER,
            &username,
            c.px(12.5),
            INK,
        );
        let rw = role_pill(
            &p,
            c,
            x + 46.0 + kit::est_w(&username, 12.5),
            y + 14.0,
            &role,
        );
        let _ = rw;
        widgets::dot_label(
            &p,
            c.pt(x + w - 86.0, y + 14.0),
            OK,
            "当前账号 · 在线",
            c.px(9.5),
            OK,
        );
        text(
            &p,
            c.pt(x + 42.0, y + 34.0),
            Align2::LEFT_CENTER,
            "本机已登录 · 当前账号（/auth/me）",
            c.px(9.5),
            DIM,
        );
        y += 60.0;
        widgets::paragraph(
            &p,
            c.rect(x, y, w, 56.0),
            "服务端未提供账号列表接口：此处只显示当前登录身份（用户名 · 角色）。其余账号请各自用用户名 / 口令登录。",
            c.px(10.5),
            INK2,
            c.px(16.0),
        );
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
    // 置灰按钮：调整角色 / 删除账号
    let by = TOP_Y + h - 150.0;
    if kit::btn(
        ui,
        c,
        x,
        by,
        118.0,
        28.0,
        "调整角色 · 接口未开放",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 置灰
    }
    if kit::btn(
        ui,
        c,
        x + 126.0,
        by,
        128.0,
        28.0,
        "删除账号 · 接口未开放",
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
        "角色由注册顺序决定",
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
        "首个注册账号为 admin，其后均为 member；服务端未提供修改角色 / 删除账号接口 → 按钮可见但置灰并写明原因，不隐藏。",
        NoteKind::Warn,
        9.5,
    );
    let _ = real;
}

fn draw_current(ui: &mut Ui, c: &Canvas, st: &mut DesktopState, real: bool, reduce: bool) {
    let p = ui.painter().clone();
    let h = 350.0;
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
            "阿星（虚构）".to_owned(),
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
                "—（/auth/me 未返回用户 ID）".to_owned()
            } else {
                "usr_demo01".to_owned()
            },
            INK2,
        ),
        (
            "角色",
            if role == "admin" {
                "admin（首个注册账号）".to_owned()
            } else {
                format!("{role}（注册顺序决定）")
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
                "有效 · 本机在线（自编示例）".to_owned()
            },
            OK,
        ),
        (
            "签发时间",
            if real {
                "—".to_owned()
            } else {
                "2027-01-01 22:06（示意）".to_owned()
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
            st.toast.show("演示：GET /auth/me（连接后可用）");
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
            st.toast.show("演示态：未连接服务端，没有可退出的会话");
        }
    }
    if kit::btn(
        ui,
        c,
        x,
        by + 36.0,
        120.0,
        28.0,
        "其它会话列表 · 接口未开放",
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
        TOP_Y + 394.0,
        w,
        "登录成功签发 Bearer 会话；退出登录（POST /auth/logout）撤销当前会话。未登录或会话失效 → 401 UNAUTHENTICATED；登录失败 → 401 INVALID_CREDENTIALS。现状只提供当前会话（/auth/me），没有「其它设备会话」列表接口。",
        9.0,
        DIM,
        14.5,
    );
}

fn draw_perms(ui: &mut Ui, c: &Canvas, real: bool) {
    let p = ui.painter().clone();
    let h = 462.0;
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, RIGHT_W, h), 15.0);
    let x = RIGHT_X + 14.0;
    let w = RIGHT_W - 28.0;
    kit::section(&p, c, x, TOP_Y + 24.0, w, "权限说明", "按服务端实现设计");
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
        "admin（当前）",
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
        "口径提示：与设计方案 v0.5「全员管理员」不一致——界面按服务端实现（首个 admin、其后 member）设计；待口径裁决（总体方案 §9 开放问题 1）。本页不画「全员管理员」。",
        NoteKind::Warn,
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
        "错误码先翻译成中文再展示；密码只走 HTTPS / 本机回环，不回显、不写日志、不进截图。演示账号与时间均为自编示例。",
        9.5,
        DIM,
        15.0,
    );
    let _ = real;
}
