//! D-16 备份与恢复：备份列表 + 校验 / 只读演练 + HTTP 受控恢复（仅 admin，confirm=RESTORE）+ 本机 CLI 口径。
//!
//! - 真实：`GET /backups`、`POST /backups`、`POST /backups/verify`、`POST /backups/restore`（仅 admin）。
//! - 校验损坏仍 200 + `valid=false`：界面按 `valid` 显示成功 / 失败，失败行「恢复」置灰并写明原因。
//! - HTTP 受控恢复只写 `<db_path.parent>/restore/<target_name>`，绝不覆盖运行库；离线用 `demo_p12::backups()`。

use egui::{Align2, Sense, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_W: f32 = 560.0;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const TOP_Y: f32 = 138.0;
const LIST_H: f32 = 372.0;
const ROW_H: f32 = 46.0;

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 610）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 主内容底部（1440×900 时 806，状态行上沿再留 46）。
fn content_bottom(c: &Canvas) -> f32 {
    c.bottom() - 46.0
}

/// 列表高度：随画布高延伸（1440×900 时 372）。
fn list_h(c: &Canvas) -> f32 {
    LIST_H + (c.vh - crate::ui::state::LOGICAL_H).max(0.0)
}

/// 绘制 D-16。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let items = st.backups_view();
    let sel = if items.is_empty() {
        0
    } else {
        st.backups_admin.list.selected.min(items.len() - 1)
    };
    let cur = items.get(sel).cloned();

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_top(ui, c, st, &items, real)
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_list(ui, c, st, &items, sel, real);
        draw_counts(ui, c, real);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_restore(ui, c, st, cur.as_ref(), real);
    });
}

fn draw_top(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    items: &[views::BackupView],
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0,
        y,
        "仅 admin",
        GOLD,
        with_alpha(GOLD, 16),
        Some(with_alpha(GOLD, 90)),
        9.5,
    );
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0 + 70.0,
        y,
        "q1-backup-v1",
        SKY,
        with_alpha(SKY, 12),
        Some(with_alpha(SKY, 80)),
        9.5,
    );
    let _ = kit::pill_at(
        &p,
        c,
        INNER_X0 + 164.0,
        y,
        if real {
            "真实 · GET /backups"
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
        "立即备份",
        ButtonKind::Primary,
        reduce,
        !st.backups_admin.list.busy,
    ) {
        st.create_backup();
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 96.0 - 8.0 - 76.0,
        y - 15.0,
        76.0,
        30.0,
        "刷新",
        ButtonKind::Ghost,
        reduce,
        !st.backups_admin.list.loading,
    ) {
        st.refresh_page(Page::Backups);
    }
    text(
        &p,
        c.pt(c.inner_x1() - 96.0 - 8.0 - 76.0 - 12.0, y),
        Align2::RIGHT_CENTER,
        format!("共 {} 个备份 · 仅 admin", items.len()),
        c.px(9.5),
        DIM,
    );
    text(
        &p,
        c.pt(INNER_X0, 112.0),
        Align2::LEFT_CENTER,
        "HTTP: GET / POST /backups · POST /backups/verify · POST /backups/restore（仅 admin；confirm 固定 RESTORE，只写 restore/<target_name>，不覆盖运行库）。",
        c.px(9.5),
        DIM,
    );
    if let Some((ok, msg)) = st.backups_admin.last_action.clone() {
        text(
            &p,
            c.pt(INNER_X0, 128.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&format!("最近操作：{msg}"), 120),
            c.px(9.0),
            if ok { OK } else { DANGER },
        );
    }
}

fn draw_list(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    items: &[views::BackupView],
    sel: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(INNER_X0, TOP_Y, LEFT_W, list_h(c)), 15.0);
    let x = INNER_X0 + 14.0;
    let w = LEFT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        w,
        "本地备份列表",
        "GET /backups · 时间 / 大小 / 校验",
    );
    let ty = TOP_Y + 46.0;
    text(
        &p,
        c.pt(INNER_X0 + 14.0, ty),
        Align2::LEFT_CENTER,
        "备份文件（q1-backup-v1 · 时间 · 大小）",
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(INNER_X0 + 300.0, ty),
        Align2::LEFT_CENTER,
        "校验",
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(INNER_X0 + 402.0, ty),
        Align2::LEFT_CENTER,
        "操作",
        c.px(9.0),
        DIM,
    );
    kit::hline(
        &p,
        c,
        INNER_X0 + 8.0,
        INNER_X0 + LEFT_W - 8.0,
        ty + 10.0,
        with_alpha(LINE, 170),
    );
    let y0 = ty + 16.0;
    let max_rows = ((list_h(c) - 66.0) / ROW_H).floor() as usize;
    if real && st.backups_admin.forbidden {
        widgets::paragraph(
            &p,
            c.rect(x, y0 + 16.0, w, 60.0),
            "当前账号不是 admin：GET /backups → 403 FORBIDDEN。备份 / 校验 / 恢复仅管理员可用（本页只读显示无权限，不隐藏）。",
            c.px(11.0),
            WARN,
            c.px(18.0),
        );
        return;
    }
    if items.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(x, y0 + 16.0, w, 50.0),
            if real {
                "还没有备份：点右上「立即备份」创建（POST /backups，创建后立即校验）。"
            } else {
                "没有备份。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
    }
    for (i, b) in items.iter().take(max_rows).enumerate() {
        let top = y0 + i as f32 * ROW_H;
        let r = c.rect(INNER_X0 + 6.0, top + 1.0, LEFT_W - 12.0, ROW_H - 3.0);
        let resp = ui.interact(r, ui.scope_id().with(("bk-row", i)), Sense::click());
        if i == sel {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(GOLD, 14));
            kit::outline(&p, r, 7.0, with_alpha(GOLD, 130));
        } else if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(SKY, 12));
        }
        text(
            &p,
            c.pt(INNER_X0 + 16.0, top + 15.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&b.filename, 30),
            c.px(10.5),
            INK,
        );
        text(
            &p,
            c.pt(INNER_X0 + 16.0, top + 32.0),
            Align2::LEFT_CENTER,
            format!(
                "q1-backup-v1 · {} · {}",
                fmt_day(&b.created_at),
                views::size_label(b.size_bytes)
            ),
            c.px(9.0),
            DIM,
        );
        // 校验状态：圆点 + 文字
        let (col, label) = match b.valid {
            Some(true) => (OK, "校验通过"),
            Some(false) => (DANGER, "校验失败"),
            None => (MUTED, "未校验"),
        };
        p.circle_filled(c.pt(INNER_X0 + 304.0, top + 23.0), c.px(2.5), col);
        text(
            &p,
            c.pt(INNER_X0 + 312.0, top + 23.0),
            Align2::LEFT_CENTER,
            label,
            c.px(9.5),
            col,
        );
        // 操作：校验 / 恢复
        if kit::btn(
            ui,
            c,
            INNER_X0 + 392.0,
            top + 10.0,
            46.0,
            26.0,
            "校验",
            ButtonKind::Ghost,
            reduce,
            !st.backups_admin.list.busy,
        ) {
            st.backups_admin.list.selected = i;
            st.verify_backup(&b.id);
        }
        let can_restore = b.valid == Some(true) && !st.backups_admin.list.busy;
        if kit::btn(
            ui,
            c,
            INNER_X0 + 442.0,
            top + 10.0,
            46.0,
            26.0,
            "恢复",
            ButtonKind::Ghost,
            reduce,
            can_restore,
        ) {
            st.backups_admin.list.selected = i;
            st.restore_backup();
        }
        if resp.clicked() {
            st.backups_admin.list.selected = i;
        }
    }
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 38.0),
        Align2::LEFT_CENTER,
        format!(
            "共 {} 个 · 显示最近 {} 个 · 仅 admin",
            items.len(),
            items.len().min(max_rows)
        ),
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 22.0),
        Align2::LEFT_CENTER,
        "POST /backups/verify：备份损坏仍回 200 + valid=false，界面按 valid 显示成功 / 失败；校验失败的行「恢复」置灰并写明原因（先校验，valid=true 才可恢复）。",
        c.px(8.5),
        DIM,
    );
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 8.0),
        Align2::LEFT_CENTER,
        "校验结果为本会话内 POST /backups/verify 的返回（GET /backups 不含 valid 字段）；重新登录后需重新校验。",
        c.px(8.5),
        DIM,
    );
}

fn fmt_day(ts: &str) -> String {
    let s = ts.trim();
    if s.len() >= 16 && s.is_ascii() {
        format!("{} {}", &s[5..10], &s[11..16])
    } else if s.is_empty() {
        "—".to_owned()
    } else {
        s.to_owned()
    }
}

fn draw_counts(ui: &mut Ui, c: &Canvas, real: bool) {
    let p = ui.painter().clone();
    let y = TOP_Y + list_h(c) + 12.0;
    let h = content_bottom(c) - y;
    kit::panel_dense(&p, c.rect(INNER_X0, y, LEFT_W, h), 15.0);
    let x = INNER_X0 + 14.0;
    let w = LEFT_W - 28.0;
    kit::section(
        &p,
        c,
        x,
        y + 22.0,
        w,
        "备份内容与只读演练",
        "drill · 只读源",
    );
    if real {
        text(
            &p,
            c.pt(x, y + 48.0),
            Align2::LEFT_CENTER,
            "counts 只在 POST /backups 创建响应（manifest.counts）里返回；GET /backups 只回文件名 / 大小 / 时间。界面不展示整库内容。",
            c.px(9.5),
            DIM,
        );
    } else {
        let counts = [
            ("questions", 12u32),
            ("knowledge_nodes", 18),
            ("sources", 12),
            ("notes", 4),
            ("rubrics", 5),
            ("question_types", 6),
        ];
        let mut px = x;
        for (k, v) in counts {
            let label = format!("{k} {v}");
            let pw = kit::pill_w(&label, 9.0) + 4.0;
            if px + pw > x + w {
                px = x;
            }
            let _ = kit::pill_at(
                &p,
                c,
                px,
                y + 48.0,
                &label,
                SKY,
                with_alpha(SKY, 12),
                Some(with_alpha(SKY, 80)),
                9.0,
            );
            px += pw + 4.0;
        }
        text(
            &p,
            c.pt(x + w, y + 48.0),
            Align2::RIGHT_CENTER,
            "…共 12 张表",
            c.px(9.0),
            DIM,
        );
    }
    let mut yy = y + 74.0;
    if !real {
        p.circle_filled(c.pt(x + 4.0, yy), c.px(2.5), OK);
        text(
            &p,
            c.pt(x + 14.0, yy),
            Align2::LEFT_CENTER,
            "只读演练（drill）· 通过　今天 03:14 · 2.1s · 源库只读，不写回",
            c.px(9.5),
            INK2,
        );
        let _ = kit::pill_at(
            &p,
            c,
            x + w - 56.0,
            yy,
            "drill 通过",
            OK,
            with_alpha(OK, 16),
            Some(with_alpha(OK, 90)),
            8.5,
        );
        yy += 22.0;
        p.circle_filled(c.pt(x + 4.0, yy), c.px(2.5), OK);
        text(
            &p,
            c.pt(x + 14.0, yy),
            Align2::LEFT_CENTER,
            "q1-backup-20261230-214005.zip · 校验通过后 drill 通过　12-30 21:41 · 小光",
            c.px(9.5),
            INK2,
        );
        let _ = kit::pill_at(
            &p,
            c,
            x + w - 44.0,
            yy,
            "通过",
            OK,
            with_alpha(OK, 16),
            Some(with_alpha(OK, 90)),
            8.5,
        );
        yy += 26.0;
    }
    kit::note_line(
        &p,
        c,
        x,
        yy,
        w,
        (y + h - yy - 10.0).max(40.0),
        "备份 / 恢复为本地数据安全功能：不把整库内容、绝对路径或密钥写进界面；备份文件只保存在本机数据目录，不自动上传。只读演练（drill）请在本机运行 CLI 工具（tools/backup_restore.py）；HTTP 提供备份 / 校验 / 恢复。",
        NoteKind::Info,
        9.0,
    );
}

fn draw_restore(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::BackupView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let h = content_bottom(c) - TOP_Y;
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, right_w(c), h), 15.0);
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        w,
        "恢复所选备份",
        "POST /backups/restore · 仅 admin",
    );
    let Some(b) = cur else {
        widgets::paragraph(
            &p,
            c.rect(x, TOP_Y + 54.0, w, 60.0),
            if real && st.backups_admin.forbidden {
                "当前账号无备份权限（403 FORBIDDEN）：备份 / 校验 / 恢复仅 admin 可用。"
            } else {
                "没有选中的备份：先在左栏选择，或点「立即备份」创建一个。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
        return;
    };
    // 选中摘要框
    let top = TOP_Y + 44.0;
    kit::outline(&p, c.rect(x, top, w, 58.0), 10.0, with_alpha(GOLD, 70));
    text(
        &p,
        c.pt(x + 12.0, top + 18.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&b.filename, 40),
        c.px(11.0),
        INK,
    );
    text(
        &p,
        c.pt(x + 12.0, top + 40.0),
        Align2::LEFT_CENTER,
        format!(
            "{} · {} · {}",
            fmt_day(&b.created_at),
            views::size_label(b.size_bytes),
            crate::ui::remote::clip_chars(&b.id, 18)
        ),
        c.px(9.5),
        DIM,
    );
    let (col, label) = match b.valid {
        Some(true) => (OK, "校验通过"),
        Some(false) => (DANGER, "校验失败"),
        None => (MUTED, "未校验"),
    };
    let _ = kit::pill_at(
        &p,
        c,
        x + w - 78.0,
        top + 18.0,
        label,
        col,
        with_alpha(col, 16),
        Some(with_alpha(col, 90)),
        9.0,
    );

    // 两个 tab 胶囊 + 说明
    let ty = top + 84.0;
    let _ = kit::pill_at(
        &p,
        c,
        x,
        ty,
        "HTTP 受控恢复",
        GOLD,
        with_alpha(GOLD, 20),
        Some(with_alpha(GOLD, 110)),
        9.5,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + 118.0,
        ty,
        "本机 CLI（tools/backup_restore.py）",
        MUTED,
        with_alpha(PANEL2, 170),
        Some(with_alpha(LINE, 170)),
        9.5,
    );
    text(
        &p,
        c.pt(x + w, ty),
        Align2::RIGHT_CENTER,
        "目标：恢复目录，不覆盖运行库",
        c.px(9.0),
        DIM,
    );

    kit::note_line(
        &p,
        c,
        x,
        ty + 18.0,
        w,
        36.0,
        "HTTP 受控恢复：校验后只写入 <db_path.parent>/restore/<target_name>，绝不覆盖正在运行的主库；响应不回绝对路径、整库内容或密钥。",
        NoteKind::Info,
        9.5,
    );
    // 表单：目标名称 target_name（留空 = 服务端默认名）
    let fy = ty + 74.0;
    text(
        &p,
        c.pt(x, fy),
        Align2::LEFT_CENTER,
        "目标名称 target_name",
        c.px(9.5),
        DIM,
    );
    let _ = kit::text_field(
        ui,
        c,
        x,
        fy + 12.0,
        w - 200.0,
        32.0,
        &mut st.backups_admin.target_name,
        "留空 = 服务端默认名",
        11.0,
        true,
    );
    text(
        &p,
        c.pt(x + w - 190.0, fy),
        Align2::LEFT_CENTER,
        "确认短语 confirm *",
        c.px(9.5),
        DIM,
    );
    let _ = kit::pill_at(
        &p,
        c,
        x + w - 190.0,
        fy + 28.0,
        "RESTORE（固定传入）",
        OK,
        with_alpha(OK, 14),
        Some(with_alpha(OK, 80)),
        9.5,
    );
    text(
        &p,
        c.pt(x, fy + 52.0),
        Align2::LEFT_CENTER,
        "只写文件名，不含路径分隔符；未输入或与 RESTORE 不等 → 422（界面固定传 RESTORE，不要求手输）。",
        c.px(8.5),
        DIM,
    );

    // 按钮行
    let by = fy + 72.0;
    if kit::btn(
        ui,
        c,
        x,
        by,
        92.0,
        32.0,
        "校验备份",
        ButtonKind::Ghost,
        reduce,
        !st.backups_admin.list.busy,
    ) {
        st.verify_backup(&b.id);
    }
    if kit::btn(
        ui,
        c,
        x + 100.0,
        by,
        118.0,
        32.0,
        "drill 走本机 CLI",
        ButtonKind::Ghost,
        reduce,
        false,
    ) {
        // 只读演练仅本机 CLI（tools/backup_restore.py）；HTTP 不提供 drill 接口。
    }
    let can_restore = b.valid == Some(true)
        && !st.backups_admin.list.busy
        && !(real && st.backups_admin.forbidden);
    if kit::btn(
        ui,
        c,
        x + w - 122.0,
        by,
        122.0,
        32.0,
        "执行受控恢复",
        ButtonKind::Primary,
        reduce,
        can_restore,
    ) {
        st.restore_backup();
    }
    text(
        &p,
        c.pt(x + w, by + 24.0),
        Align2::RIGHT_CENTER,
        "恢复完成后由管理员手动切换实例指向",
        c.px(8.5),
        DIM,
    );

    // 本机 CLI 口径
    let wy = by + 52.0;
    kit::note_line(
        &p,
        c,
        x,
        wy,
        w,
        42.0,
        "本机 CLI 恢复（目标已存在时）：先写 .pre-restore-<ts>，失败自动回滚。演练（drill）只读源，不写目标；写错或损坏的备份在写入前就被拦下。",
        NoteKind::Warn,
        9.0,
    );
    let ey = wy + 54.0;
    text(
        &p,
        c.pt(x, ey),
        Align2::LEFT_CENTER,
        "失败与回滚口径",
        c.px(9.5),
        INK2,
    );
    kit::para(
        &p,
        c,
        x,
        ey + 12.0,
        w,
        "HTTP 受控恢复失败：不产生目标文件（或清理半成品），运行库不受影响；本机 CLI 恢复失败：从 .pre-restore-<ts> 自动回滚到恢复前状态。校验失败（valid=false）不进入恢复；非 admin → 403 FORBIDDEN。",
        9.0,
        MUTED,
        14.5,
    );
    // 最近记录
    let ry = ey + 64.0;
    kit::hline(&p, c, x, x + w, ry - 8.0, with_alpha(LINE, 160));
    text(
        &p,
        c.pt(x, ry + 8.0),
        Align2::LEFT_CENTER,
        "最近记录",
        c.px(9.5),
        INK2,
    );
    let mut yy = ry + 28.0;
    if let Some((ok, msg)) = st.backups_admin.last_action.clone() {
        text(
            &p,
            c.pt(x, yy),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&msg, 56),
            c.px(9.0),
            if ok { OK } else { DANGER },
        );
        yy += 20.0;
    }
    if let Some(restored) = st.backups_admin.restored.clone() {
        text(
            &p,
            c.pt(x, yy),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&restored, 60),
            c.px(9.0),
            OK,
        );
        yy += 20.0;
    }
    for (mark, label, tag, col) in [
        (
            "今天 03:12",
            "自动备份（q1-backup-v1）",
            "成功 · 校验通过",
            OK,
        ),
        ("今天 03:14", "只读演练 drill", "通过 · 2.1s", OK),
        ("12-30 21:40", "人工备份 · 小光", "成功", OK),
    ] {
        text(
            &p,
            c.pt(x, yy),
            Align2::LEFT_CENTER,
            format!("{mark} · {label}"),
            c.px(9.0),
            DIM,
        );
        let _ = kit::pill_at(
            &p,
            c,
            x + w - 96.0,
            yy,
            tag,
            col,
            with_alpha(col, 14),
            Some(with_alpha(col, 80)),
            8.5,
        );
        yy += 20.0;
    }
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
        assert!((right_w(&base) - 610.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&base) - base.inner_x1()).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((right_w(&wide) - 770.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&wide) - wide.inner_x1()).abs() < 1e-3);
    }

    #[test]
    fn list_extends_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((list_h(&base) - 372.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((list_h(&tall) - 552.0).abs() < 1e-3);
        assert!((content_bottom(&tall) - 986.0).abs() < 1e-3);
    }
}
