//! D-15 任务队列：状态 / 类型筛选 + 任务表（5 状态）+ 失败详情与取消 / 重试。
//!
//! - 真实：列表来自 `RemoteData.jobs` / `GET /jobs`，取消 `POST /jobs/{id}/cancel`（仅 queued / running），
//!   重试 `POST /jobs/{id}/retry`（仅 failed）；离线用 `demo_p12::jobs()`。
//! - 进度百分比、并发上限可视化 = 概念扩展（服务端未实现）：本页只画状态 + 尝试次数。

use egui::{Align2, Color32, Sense, Ui};
use q1_ui::theme::{DANGER, DIM, GOLD, INK2, LINE, MUTED, OK, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, Page};
use crate::ui::views;

const LEFT_W: f32 = 742.0;
const RIGHT_X: f32 = INNER_X0 + LEFT_W + 14.0;
const TOP_Y: f32 = 118.0;
const LIST_H: f32 = 520.0;
const ROW_H: f32 = 39.0;
const STATUSES: [&str; 5] = ["queued", "running", "done", "failed", "cancelled"];

/// 右侧栏宽度：随画布宽吸收额外宽度（1440 宽时 428）。
fn right_w(c: &Canvas) -> f32 {
    c.inner_x1() - RIGHT_X
}

/// 主内容底部（1440×900 时 806，状态行上沿再留 46）。
fn content_bottom(c: &Canvas) -> f32 {
    c.bottom() - 46.0
}

/// 列表高度：随画布高延伸（1440×900 时 520）。
fn list_h(c: &Canvas) -> f32 {
    LIST_H + (c.vh - crate::ui::state::LOGICAL_H).max(0.0)
}

fn status_color(s: &str) -> Color32 {
    match s {
        "queued" => Color32::from_rgb(150, 160, 190),
        "running" => SKY,
        "done" => OK,
        "failed" => DANGER,
        "cancelled" => MUTED,
        _ => MUTED,
    }
}

fn hhmm(ts: &str) -> String {
    let s = ts.trim();
    if s.len() >= 16 && s.is_ascii() {
        s[11..16].to_owned()
    } else if s.is_empty() {
        "—".to_owned()
    } else {
        s.to_owned()
    }
}

/// 绘制 D-15。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let real = st.real_mode();
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let all = st.jobs_view();
    let mut types: Vec<String> = Vec::new();
    for j in &all {
        if !j.job_type.is_empty() && !types.contains(&j.job_type) {
            types.push(j.job_type.clone());
        }
    }
    let filtered: Vec<(usize, views::JobView)> = all
        .iter()
        .enumerate()
        .filter(|(_, j)| {
            let sf = match st.jobs_admin.status_filter {
                Some(i) => j.status == STATUSES[i.min(STATUSES.len() - 1)],
                None => true,
            };
            let tf = match &st.jobs_admin.type_filter {
                Some(t) => &j.job_type == t,
                None => true,
            };
            sf && tf
        })
        .map(|(i, v)| (i, v.clone()))
        .collect();
    let sel = if all.is_empty() {
        0
    } else {
        st.jobs_admin.list.selected.min(all.len() - 1)
    };
    let cur = all.get(sel).cloned();

    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        draw_filter(ui, c, st, &all, &types, real);
    });
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        draw_table(ui, c, st, &filtered, sel, all.len(), real);
        draw_legend(ui, c);
    });
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        draw_detail(ui, c, st, cur.as_ref(), real);
    });
    if st.jobs_admin.new_open {
        draw_new_job_modal(ui, c, st);
    }
}

fn draw_filter(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    all: &[views::JobView],
    types: &[String],
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let y = 84.0;
    kit::klabel(&p, c, INNER_X0, y, "状态");
    let mut x = INNER_X0 + 34.0;
    let all_label = format!("全部 {}", all.len());
    let w = kit::pill_w(&all_label, 10.0).max(44.0);
    if kit::chip_btn(
        ui,
        c,
        x,
        y - 12.0,
        w,
        24.0,
        &all_label,
        st.jobs_admin.status_filter.is_none(),
        reduce,
    ) {
        st.jobs_admin.status_filter = None;
    }
    x += w + 5.0;
    for (i, status) in STATUSES.iter().enumerate() {
        let n = all.iter().filter(|j| j.status == *status).count();
        let label = format!("{} {n}", status);
        let w = kit::pill_w(&label, 10.0).max(44.0);
        if kit::chip_btn(
            ui,
            c,
            x,
            y - 12.0,
            w,
            24.0,
            &label,
            st.jobs_admin.status_filter == Some(i),
            reduce,
        ) {
            st.jobs_admin.status_filter = if st.jobs_admin.status_filter == Some(i) {
                None
            } else {
                Some(i)
            };
        }
        x += w + 5.0;
    }
    x += 8.0;
    kit::klabel(&p, c, x, y, "类型");
    x += 30.0;
    let all_t = "全部";
    let tw = kit::pill_w(all_t, 10.0).max(38.0);
    if kit::chip_btn(
        ui,
        c,
        x,
        y - 12.0,
        tw,
        24.0,
        all_t,
        st.jobs_admin.type_filter.is_none(),
        reduce,
    ) {
        st.jobs_admin.type_filter = None;
    }
    x += tw + 5.0;
    for t in types.iter().take(3) {
        let w = kit::pill_w(t, 10.0).max(44.0);
        let active = st.jobs_admin.type_filter.as_deref() == Some(t.as_str());
        if kit::chip_btn(ui, c, x, y - 12.0, w, 24.0, t, active, reduce) {
            st.jobs_admin.type_filter = if active { None } else { Some(t.clone()) };
        }
        x += w + 5.0;
    }
    // 右上：刷新 + 置灰的新建任务 + 真实 / 演示标
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 84.0,
        y - 14.0,
        84.0,
        28.0,
        "刷新",
        ButtonKind::Ghost,
        reduce,
        !st.jobs_admin.list.loading,
    ) {
        st.refresh_page(Page::Jobs);
    }
    if kit::btn(
        ui,
        c,
        c.inner_x1() - 84.0 - 8.0 - 100.0,
        y - 14.0,
        100.0,
        28.0,
        "＋ 新建任务",
        ButtonKind::Primary,
        reduce,
        !st.jobs_admin.list.busy,
    ) {
        st.open_new_job();
    }
    text(
        &p,
        c.pt(c.inner_x1() - 84.0 - 8.0 - 100.0 - 12.0, y),
        Align2::RIGHT_CENTER,
        if real {
            "真实 · GET /jobs · 指数退避 · max_attempts=3"
        } else {
            "离线示例 · 指数退避 · max_attempts=3"
        },
        c.px(9.5),
        if real { SKY } else { MUTED },
    );
    text(
        &p,
        c.pt(INNER_X0, 104.0),
        Align2::LEFT_CENTER,
        "新建任务（POST /jobs，支持幂等键）：noop 为联调任务类型，不产生实际数据变更；其它类型由对应 JobWorker 处理。同一幂等键重复提交返回既有任务，不重复执行。",
        c.px(9.5),
        DIM,
    );
}

fn draw_table(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    filtered: &[(usize, views::JobView)],
    sel: usize,
    total: usize,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    kit::panel_dense(&p, c.rect(INNER_X0, TOP_Y, LEFT_W, list_h(c)), 15.0);
    let x = INNER_X0 + 12.0;
    kit::section(
        &p,
        c,
        x,
        TOP_Y + 22.0,
        LEFT_W - 24.0,
        "任务列表",
        &format!(
            "GET /jobs · 状态 / 类型过滤 · {}",
            if real { "真实" } else { "离线示例" }
        ),
    );
    let ty = TOP_Y + 46.0;
    for (label, off) in [
        ("状态", 6.0),
        ("任务 ID", 86.0),
        ("类型", 170.0),
        ("幂等键", 300.0),
        ("尝试", 470.0),
        ("更新时间", 550.0),
        ("操作", 640.0),
    ] {
        text(
            &p,
            c.pt(INNER_X0 + off, ty),
            Align2::LEFT_CENTER,
            label,
            c.px(9.0),
            DIM,
        );
    }
    kit::hline(
        &p,
        c,
        INNER_X0 + 8.0,
        INNER_X0 + LEFT_W - 8.0,
        ty + 10.0,
        with_alpha(LINE, 170),
    );
    let y0 = ty + 16.0;
    let max_rows = ((list_h(c) - 64.0) / ROW_H).floor() as usize;
    if filtered.is_empty() {
        widgets::paragraph(
            &p,
            c.rect(x + 2.0, y0 + 20.0, LEFT_W - 28.0, 50.0),
            if total == 0 {
                "任务队列为空：没有 queued / running / failed 任务。"
            } else {
                "没有符合筛选条件的任务。把状态 / 类型切回「全部」。"
            },
            c.px(11.0),
            MUTED,
            c.px(18.0),
        );
    }
    for (row, (orig, j)) in filtered.iter().take(max_rows).enumerate() {
        let top = y0 + row as f32 * ROW_H;
        let r = c.rect(INNER_X0 + 5.0, top + 1.0, LEFT_W - 10.0, ROW_H - 3.0);
        let resp = ui.interact(r, ui.scope_id().with(("job-row", row)), Sense::click());
        let active = *orig == sel;
        if active {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(GOLD, 14));
            kit::outline(&p, r, 7.0, with_alpha(GOLD, 130));
        } else if resp.hovered() {
            p.rect_filled(r, q1_ui::theme::cr(7.0), with_alpha(SKY, 12));
        }
        let sc = status_color(&j.status);
        p.circle_filled(c.pt(INNER_X0 + 13.0, top + 19.0), c.px(2.5), sc);
        text(
            &p,
            c.pt(INNER_X0 + 20.0, top + 19.0),
            Align2::LEFT_CENTER,
            &j.status,
            c.px(10.0),
            sc,
        );
        widgets::text_mono(
            &p,
            c.pt(INNER_X0 + 90.0, top + 19.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&j.id, 12),
            c.px(9.5),
            INK2,
        );
        text(
            &p,
            c.pt(INNER_X0 + 174.0, top + 19.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&j.job_type, 19),
            c.px(9.5),
            INK2,
        );
        widgets::text_mono(
            &p,
            c.pt(INNER_X0 + 304.0, top + 19.0),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&j.idempotency_key, 24),
            c.px(9.0),
            MUTED,
        );
        text(
            &p,
            c.pt(INNER_X0 + 476.0, top + 19.0),
            Align2::LEFT_CENTER,
            format!("{} / 3", j.attempts),
            c.px(9.5),
            if j.attempts >= 3 { WARN } else { INK2 },
        );
        text(
            &p,
            c.pt(INNER_X0 + 552.0, top + 19.0),
            Align2::LEFT_CENTER,
            hhmm(&j.updated_at),
            c.px(9.5),
            DIM,
        );
        // 行内操作：queued/running → 取消；failed → 重试；其它 —（服务端 409）
        let act_x = INNER_X0 + 638.0;
        match j.status.as_str() {
            "queued" | "running" => {
                if kit::btn(
                    ui,
                    c,
                    act_x,
                    top + 7.0,
                    46.0,
                    24.0,
                    "取消",
                    ButtonKind::Ghost,
                    reduce,
                    !st.jobs_admin.list.busy,
                ) {
                    st.cancel_job(&j.id, &j.status);
                }
            }
            "failed" => {
                if kit::btn(
                    ui,
                    c,
                    act_x,
                    top + 7.0,
                    46.0,
                    24.0,
                    "重试",
                    ButtonKind::GoldOutline,
                    reduce,
                    !st.jobs_admin.list.busy,
                ) {
                    st.retry_job(&j.id, &j.status);
                }
            }
            _ => {
                text(
                    &p,
                    c.pt(act_x + 14.0, top + 19.0),
                    Align2::LEFT_CENTER,
                    "—",
                    c.px(10.0),
                    DIM,
                );
            }
        }
        if resp.clicked() {
            st.jobs_admin.list.selected = *orig;
        }
    }
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 40.0),
        Align2::LEFT_CENTER,
        format!(
            "共 {total} 条 · 第 1 页 · 显示 {}/{} · 任务类型见筛选行",
            filtered.len().min(max_rows),
            total
        ),
        c.px(9.0),
        DIM,
    );
    text(
        &p,
        c.pt(x, TOP_Y + list_h(c) - 24.0),
        Align2::LEFT_CENTER,
        "取消仅 queued / running 可点（终态 409 JOB_NOT_CANCELLABLE）；重试仅 failed 可点（409 JOB_NOT_RETRYABLE）。失败重试按指数退避（第 1 次 base，第 2 次 2×base）；达到 max_attempts=3 置 failed。",
        c.px(8.5),
        DIM,
    );
}

fn draw_legend(_ui: &mut Ui, c: &Canvas) {
    let p = _ui.painter().clone();
    let y = TOP_Y + list_h(c) + 12.0;
    let h = content_bottom(c) - y;
    kit::panel_dense(&p, c.rect(INNER_X0, y, LEFT_W, h), 15.0);
    let x = INNER_X0 + 14.0;
    kit::section(
        &p,
        c,
        x,
        y + 22.0,
        LEFT_W - 28.0,
        "状态与进度口径",
        "界面只画服务端真实字段",
    );
    let mut px = x;
    for s in STATUSES {
        let label = format!("● {} {}", s, views::job_status_zh(s));
        let pw = kit::pill_at(
            &p,
            c,
            px,
            y + 50.0,
            &label,
            status_color(s),
            with_alpha(status_color(s), 16),
            Some(with_alpha(status_color(s), 90)),
            9.5,
        ) + 6.0;
        px += pw;
    }
    kit::para(
        &p,
        c,
        x,
        y + 76.0,
        LEFT_W - 28.0,
        "失败原因：显示脱敏后截断 500 字以内的文本，不显示堆栈；下方「任务详情」给出字数。任务只按服务端真实字段展示：5 种状态与尝试次数 n / 3。",
        10.0,
        INK2,
        17.0,
    );
}

fn draw_detail(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut DesktopState,
    cur: Option<&views::JobView>,
    real: bool,
) {
    let p = ui.painter().clone();
    let reduce = st.reduce_motion;
    let h = content_bottom(c) - TOP_Y;
    kit::panel_dense(&p, c.rect(RIGHT_X, TOP_Y, right_w(c), h), 15.0);
    let Some(j) = cur else {
        text(
            &p,
            c.pt(RIGHT_X + 14.0, TOP_Y + 34.0),
            Align2::LEFT_CENTER,
            "没有选中的任务。",
            c.px(12.0),
            MUTED,
        );
        return;
    };
    let x = RIGHT_X + 14.0;
    let w = right_w(c) - 28.0;
    kit::section(&p, c, x, TOP_Y + 22.0, w, "任务详情", "GET /jobs/{id}");
    let sc = status_color(&j.status);
    let mut px = x;
    px += kit::pill_at(
        &p,
        c,
        px,
        TOP_Y + 52.0,
        &j.status,
        sc,
        with_alpha(sc, 18),
        Some(with_alpha(sc, 100)),
        9.5,
    ) + 5.0;
    px += kit::pill_at(
        &p,
        c,
        px,
        TOP_Y + 52.0,
        &j.job_type,
        SKY,
        with_alpha(SKY, 12),
        Some(with_alpha(SKY, 80)),
        9.5,
    ) + 5.0;
    widgets::text_mono(
        &p,
        c.pt(px, TOP_Y + 52.0),
        Align2::LEFT_CENTER,
        crate::ui::remote::clip_chars(&j.id, 18),
        c.px(9.5),
        DIM,
    );
    kit::hline(&p, c, x, x + w, TOP_Y + 68.0, with_alpha(LINE, 170));
    let rows: [(&str, String); 6] = [
        (
            "幂等键",
            if j.idempotency_key.is_empty() {
                "—".to_owned()
            } else {
                j.idempotency_key.clone()
            },
        ),
        (
            "尝试次数",
            format!(
                "{} / 3（max_attempts=3{}）",
                j.attempts,
                if j.attempts >= 3 {
                    "，已达上限"
                } else {
                    ""
                }
            ),
        ),
        (
            "创建时间",
            if j.created_at.is_empty() {
                "—".to_owned()
            } else {
                crate::ui::remote::short_time(&j.created_at)
            },
        ),
        (
            "更新时间",
            if j.updated_at.is_empty() {
                "—".to_owned()
            } else {
                crate::ui::remote::short_time(&j.updated_at)
            },
        ),
        (
            "开始时间",
            if j.started_at.is_empty() {
                "—".to_owned()
            } else {
                crate::ui::remote::short_time(&j.started_at)
            },
        ),
        (
            "结束时间",
            if j.finished_at.is_empty() {
                "—（尚无）".to_owned()
            } else {
                crate::ui::remote::short_time(&j.finished_at)
            },
        ),
    ];
    let mut y = TOP_Y + 90.0;
    for (k, v) in rows {
        text(&p, c.pt(x, y), Align2::LEFT_CENTER, k, c.px(9.5), DIM);
        text(
            &p,
            c.pt(x + 70.0, y),
            Align2::LEFT_CENTER,
            crate::ui::remote::clip_chars(&v, 38),
            c.px(10.0),
            INK2,
        );
        y += 23.0;
    }
    // 失败原因
    y += 6.0;
    kit::hline(&p, c, x, x + w, y - 10.0, with_alpha(LINE, 160));
    let err = if j.error.is_empty() {
        "—（没有失败原因）".to_owned()
    } else {
        j.error.clone()
    };
    text(
        &p,
        c.pt(x, y),
        Align2::LEFT_CENTER,
        "失败原因（脱敏，截断 500 字，不显示堆栈）",
        c.px(9.5),
        DIM,
    );
    y += 12.0;
    let shown = crate::ui::remote::clip_chars(&err, 170);
    let hh = kit::para_h(&p, c, &shown, w - 20.0, 10.0, 16.0).min(150.0) + 16.0;
    let boxr = c.rect(x, y, w, hh);
    p.rect(
        boxr,
        q1_ui::theme::cr(9.0),
        with_alpha(DANGER, if j.error.is_empty() { 8 } else { 16 }),
        egui::Stroke::new(
            1.0,
            with_alpha(DANGER, if j.error.is_empty() { 50 } else { 110 }),
        ),
        egui::StrokeKind::Inside,
    );
    widgets::paragraph(
        &p,
        c.rect(x + 10.0, y + 7.0, w - 20.0, hh - 10.0),
        &shown,
        c.px(10.0),
        if j.error.is_empty() {
            MUTED
        } else {
            Color32::from_rgb(248, 170, 160)
        },
        c.px(16.0),
    );
    y += hh + 8.0;
    let chars = err.chars().count();
    text(
        &p,
        c.pt(x, y + 4.0),
        Align2::LEFT_CENTER,
        format!("{chars} / 500 字 · 已脱敏 · 未包含堆栈与请求头"),
        c.px(9.0),
        DIM,
    );
    y += 24.0;
    // 操作按钮
    let retry_on = j.status == "failed" && !st.jobs_admin.list.busy;
    let cancel_on = matches!(j.status.as_str(), "queued" | "running") && !st.jobs_admin.list.busy;
    if kit::btn(
        ui,
        c,
        x,
        y,
        150.0,
        32.0,
        "重试任务（重新入队）",
        ButtonKind::Primary,
        reduce,
        retry_on,
    ) {
        st.retry_job(&j.id, &j.status);
    }
    if kit::btn(
        ui,
        c,
        x + 160.0,
        y,
        96.0,
        32.0,
        "取消任务",
        ButtonKind::Ghost,
        reduce,
        cancel_on,
    ) {
        st.cancel_job(&j.id, &j.status);
    }
    y += 42.0;
    kit::para(
        &p,
        c,
        x,
        y,
        w,
        "重试仅 failed 可点（POST /jobs/{id}/retry）；取消仅 queued / running 可点；终态任务取消 → 409 JOB_NOT_CANCELLABLE。失败任务达到 max_attempts=3 后由 JobWorker 置 failed：先修复原因再重试。",
        9.5,
        DIM,
        15.0,
    );
    let note_y = y + 50.0;
    kit::note_line(
        &p,
        c,
        x,
        note_y,
        w,
        44.0,
        "任务状态由服务端 JobWorker 维护：queued → running → done / failed / cancelled；重试后重新入队，尝试次数从 1 重新计数。",
        NoteKind::Info,
        9.5,
    );
    let _ = real;
}

fn draw_new_job_modal(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let (x, y) = crate::ui::pages::modal_panel(
        ui,
        c,
        600.0,
        470.0,
        "新建任务",
        "POST /jobs · type 必填；幂等键一致时返回既有任务，不重复执行",
    );
    let p = ui.painter().clone();
    let ix = x + 22.0;
    let iw = 600.0 - 44.0;
    let mut yy = y + 76.0;
    if let Some(v) = crate::ui::pages::modal_chips(
        ui,
        c,
        ix,
        yy,
        "任务类型",
        &[
            ("noop", "noop · 联调任务"),
            ("ingest.recognize", "ingest.recognize"),
            ("print.render", "print.render"),
            ("grading.finalize", "grading.finalize"),
        ],
        &st.jobs_admin.new_type,
        reduce,
    ) {
        st.jobs_admin.new_type = v;
    }
    yy += 44.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "幂等键",
        &mut st.jobs_admin.new_idempotency,
        "可选，如：manual-check-001",
    );
    yy += 42.0;
    let _ = crate::ui::pages::modal_input(
        ui,
        c,
        ix,
        yy,
        iw,
        "载荷引用",
        &mut st.jobs_admin.new_payload_ref,
        "payload_ref（可选，业务引用串）",
    );
    yy += 46.0;
    widgets::paragraph(
        &p,
        c.rect(ix, yy, iw, 52.0),
        "noop 是服务端内置联调任务：只回写 noop:ok，不修改任何业务数据。其它类型需要对应 JobWorker 处理，未注册的类型会失败并记入失败原因。",
        c.px(9.0),
        DIM,
        c.px(15.0),
    );
    let by = y + 470.0 - 48.0;
    if kit::btn(
        ui,
        c,
        ix,
        by,
        120.0,
        32.0,
        "创建任务",
        ButtonKind::Primary,
        reduce,
        !st.jobs_admin.list.busy,
    ) {
        st.create_job();
    }
    if kit::btn(
        ui,
        c,
        ix + 130.0,
        by,
        80.0,
        32.0,
        "取消",
        ButtonKind::Ghost,
        reduce,
        true,
    ) {
        st.jobs_admin.new_open = false;
    }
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
        assert!((right_w(&base) - 428.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&base) - base.inner_x1()).abs() < 1e-3);

        let wide = cv(1600.0, 900.0);
        assert!((right_w(&wide) - 588.0).abs() < 1e-3);
        assert!((RIGHT_X + right_w(&wide) - wide.inner_x1()).abs() < 1e-3);
    }

    #[test]
    fn list_and_detail_extend_on_tall_canvas() {
        let base = cv(1440.0, 900.0);
        assert!((list_h(&base) - 520.0).abs() < 1e-3);
        assert!((content_bottom(&base) - 806.0).abs() < 1e-3);

        let tall = cv(1440.0, 1080.0);
        assert!((list_h(&tall) - 700.0).abs() < 1e-3);
        assert!((content_bottom(&tall) - 986.0).abs() < 1e-3);
    }
}
