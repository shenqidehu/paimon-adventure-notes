//! M-17 手机拍照录入（P2 · 弱化入口）。
//!
//! 对照已批准效果图 `docs/design/ui-p12/mobile-m17.png`（批次 + 3 页五值状态）与
//! `mobile-m17-fail.png`（`RECOGNITION_FAILED（500）` + 单页重试）：
//! 顶栏「拍照录入」+「弱化入口」/「识别失败」胶囊；批次行（批次框 + 新建批次）；mock 识别器提示条；
//! 「本批页面 · 3 页（示例）」+ 页卡（第 1 页 recognized 100% · 3 条；第 2 页 200 内容相同已复用；
//! 第 3 页 recognizing 64%）；「页面识别状态（五值）」胶囊与口径说明；底部「从相册选 / 继续拍下一张」。
//! 失败态：第 3 页 failed 大卡（上传已完成 · 原始资产仍保留 · 错误码原样）+「重新拍摄 / 去校对第 1 页 /
//! 重试识别」+「重试说明」+「其它页面不受影响」。
//!
//! **数据口径（本轮不接真实上传 / 识别）**：
//! - 手机端没有相机 / 相册 / 字节上传能力（本轮不做），页面按钮只做本机提示，不假装成功。
//! - 在线：只读最近一个录入批次 `GET /ingest/batches` → `GET /ingest/batches/{id}`（含 `pages` +
//!   `items`）；有页面时按真实 `PageOut.status` 渲染（recognized / uploaded / queued / recognizing /
//!   failed），`BatchDetailOut` 不返回资产大小与 sha256，只显示 `asset_id` 短串；服务端暂无批次 /
//!   批次无页面 / 读取失败 → 回退演示样例并在标题行标注。
//! - 离线 / 演示：自编演示批次「周末错题整理（12-31）」3 页（自编示例，非真实识别）。
//!   `Q1_INGEST_PRESET=fail` → 第 3 页 failed（`RECOGNITION_FAILED（500）` 演示文案）；「重试识别」
//!   在演示里只把本机状态改回 recognized（概念扩展），不调用任何服务端写接口。
//! - `queued` / `recognizing` 在同步识别下不会停留：五值按目标态画全并标「概念扩展」。

use egui::{Align2, Color32, Painter, Stroke, Ui};

use crate::ai::clip_chars;
use crate::canvas::Canvas;
use crate::pages;
use crate::remote::{RemoteIngestBatch, RemoteIngestPage};
use crate::state::AppState;
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL, PANEL2, SKY};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

/// 演示批次名（自编）。
const DEMO_BATCH: &str = "周末错题整理（12-31）";

/// 底栏 top y。
const BAR_Y: f32 = 800.0;

/// 状态胶囊配色。
#[derive(Clone, Copy, PartialEq, Eq)]
enum PillKind {
    Ok,
    Sky,
    Plain,
    Danger,
}

/// 返回 (fg, bg, border)。
fn pill_colors(k: PillKind) -> (Color32, Color32, Color32) {
    match k {
        PillKind::Ok => (OK, with_alpha(OK, 24), with_alpha(OK, 115)),
        PillKind::Sky => (SKY, with_alpha(SKY, 26), with_alpha(SKY, 110)),
        PillKind::Plain => (INK2, PANEL2, LINE),
        PillKind::Danger => (DANGER, with_alpha(DANGER, 26), with_alpha(DANGER, 120)),
    }
}

/// 顶栏右侧胶囊（正常 = 弱化入口 plain；失败 = 识别失败 danger）。
fn top_pill(p: &Painter, c: &Canvas, label: &str, kind: PillKind) {
    let w = pages::pill_w(label, 10.0, 22.0);
    let (fg, bg, bd) = pill_colors(kind);
    widgets::pill(
        p,
        c.rect(376.0 - w, 43.0, w, 20.0),
        label,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
}

/// 批次行（批次框 + 新建批次按钮）与 mock 识别器提示条。
fn draw_batch_and_mock(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter, batch_label: &str) {
    let box_rect = c.rect(16.0, 72.0, 274.0, 36.0);
    let hit = ui.interact(
        box_rect,
        ui.scope_id().with("ingest-batch-box"),
        egui::Sense::click(),
    );
    widgets::card(p, box_rect, 10.0, with_alpha(PANEL2, 225), Some(LINE));
    text(
        p,
        c.pt(28.0, 90.0),
        Align2::LEFT_CENTER,
        clip_chars(batch_label, 22),
        c.px(12.0),
        INK2,
    );
    // 下拉小三角（自绘，避免字体缺字形）。
    p.add(egui::Shape::convex_polygon(
        vec![c.pt(268.0, 88.0), c.pt(278.0, 88.0), c.pt(273.0, 94.0)],
        with_alpha(INK2, 220),
        Stroke::NONE,
    ));
    if hit.clicked() {
        if st.ingest.real.is_some() {
            st.toast.show("真实批次：最近一个录入批次（只读）");
        } else {
            st.toast.show("演示批次：仅 1 个（真实批次连接后只读显示）");
        }
    }
    let new_btn = widgets::button(
        ui,
        c.rect(298.0, 72.0, 76.0, 36.0),
        "新建批次",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if new_btn.clicked() {
        st.toast
            .show("手机端本轮不接真实上传 / 识别：新建批次请在电脑端录入页");
    }

    // mock 识别器提示条（info）。
    let mock = c.rect(16.0, 114.0, 358.0, 46.0);
    widgets::card(
        p,
        mock,
        12.0,
        with_alpha(SKY, 16),
        Some(with_alpha(SKY, 80)),
    );
    pages::para(
        p,
        c,
        26.0,
        120.0,
        338.0,
        "识别器：mock · 置信度 0.00　当前为占位识别器，文本需人工校对。",
        11.0,
        with_alpha(SKY, 235),
        15.5,
    );
}

/// 绘制 M-17。
pub fn draw_ingest(ui: &mut Ui, c: &Canvas, st: &mut AppState) {
    let p = ui.painter().with_clip_rect(c.bounds());
    pages::status_bar(&p, c);
    if pages::top_bar(ui, c, &p, "拍照录入", None, false) {
        st.back();
        return;
    }

    if st.ingest.shows_fail() {
        top_pill(&p, c, "识别失败", PillKind::Danger);
        draw_fail(ui, c, st, &p);
        return;
    }
    top_pill(&p, c, "弱化入口", PillKind::Plain);

    let real = st.ingest.real.clone();
    let batch_label = match &real {
        Some(b) => format!("批次：{}", batch_label_of(&b.title)),
        None => format!("批次：{DEMO_BATCH}"),
    };
    draw_batch_and_mock(ui, c, st, &p, &batch_label);

    match real {
        Some(b) => draw_real_pages(ui, c, st, &p, &b),
        None => draw_demo_pages(ui, c, st, &p),
    }
}

/// 批次标题的显示串（过长截断）。
fn batch_label_of(title: &str) -> String {
    if title.trim().is_empty() {
        "未命名批次".to_owned()
    } else {
        clip_chars(title.trim(), 20)
    }
}

/// 底栏（正常 / 失败两种；`fail=true` 时为「返回批次 + 置灰的继续拍下一张」）。
fn bottom_bar(ui: &mut Ui, c: &Canvas, p: &Painter, st: &mut AppState, fail: bool) {
    let bar = c.rect(0.0, BAR_Y, 390.0, 44.0);
    p.rect_filled(bar, 0.0, Color32::from_rgb(7, 14, 34));
    p.line_segment(
        [c.pt(0.0, BAR_Y), c.pt(390.0, BAR_Y)],
        Stroke::new(1.0, LINE),
    );
    if fail {
        let back = widgets::button(
            ui,
            c.rect(16.0, 804.0, 96.0, 34.0),
            "返回批次",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if back.clicked() {
            st.back();
        }
        let _ = widgets::button(
            ui,
            c.rect(120.0, 804.0, 254.0, 34.0),
            "继续拍下一张 · 先处理失败页",
            ButtonKind::Ghost,
            st.reduce_motion,
            false,
        );
    } else {
        let album = widgets::button(
            ui,
            c.rect(16.0, 804.0, 88.0, 34.0),
            "从相册选",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        let next = widgets::button(
            ui,
            c.rect(112.0, 804.0, 262.0, 34.0),
            "继续拍下一张",
            ButtonKind::Primary,
            st.reduce_motion,
            true,
        );
        if album.clicked() || next.clicked() {
            st.toast
                .show("演示样例 · 手机端本轮不接真实相机与上传（不假装识别）");
        }
    }
}

/// 演示正常态：3 页（第 3 页在重试成功后变为 recognized）+ 五值说明 + 底部条。
fn draw_demo_pages(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter) {
    let retried = st.ingest.demo_retried;
    text(
        p,
        c.pt(18.0, 177.0),
        Align2::LEFT_CENTER,
        "本批页面 · 3 页（演示样例 · 自编示例）",
        c.px(10.5),
        MUTED,
    );
    text(
        p,
        c.pt(374.0, 177.0),
        Align2::RIGHT_CENTER,
        "上传进度与识别状态",
        c.px(11.0),
        INK2,
    );

    let mut y = 190.0;
    // 第 1 页：recognized 100%。
    y = draw_recognized_card(
        ui,
        c,
        st,
        p,
        y,
        "第 1 页 · 物理练习（自编示例）",
        "1.2 MiB",
        "sha256 7f3a…9c21",
    );
    y += 8.0;
    // 第 2 页：200 内容相同已复用。
    y = draw_reused_card(ui, c, st, p, y);
    y += 8.0;
    // 第 3 页：recognizing（或重试后 recognized）。
    if retried {
        y = draw_recognized_card(
            ui,
            c,
            st,
            p,
            y,
            "第 3 页 · 答题卡背面（重试后）",
            "1.4 MiB",
            "sha256 2b9c…41d7",
        );
    } else {
        y = draw_recognizing_card(c, p, y);
    }
    y += 10.0;

    // ---- 五值状态说明卡 ----
    let card = c.rect(16.0, y, 358.0, 148.0);
    widgets::card(p, card, 12.0, with_alpha(PANEL2, 218), Some(LINE));
    text(
        p,
        c.pt(28.0, y + 18.0),
        Align2::LEFT_CENTER,
        "页面识别状态（五值）",
        c.px(10.5),
        MUTED,
    );
    text(
        p,
        c.pt(362.0, y + 18.0),
        Align2::RIGHT_CENTER,
        "queued / recognizing 为概念扩展",
        c.px(10.5),
        MUTED,
    );
    // 行 1：uploaded / queued / recognizing / recognized；行 2：failed。
    let row1: [(&str, PillKind, u8); 4] = [
        ("uploaded", PillKind::Plain, 255),
        ("queued", PillKind::Plain, 190),
        ("recognizing", PillKind::Sky, 255),
        ("recognized", PillKind::Ok, 255),
    ];
    let mut x = 28.0;
    for (label, kind, alpha) in row1 {
        let w = pages::pill_w(label, 10.0, 18.0);
        let (fg, bg, bd) = pill_colors(kind);
        widgets::pill(
            p,
            c.rect(x, y + 30.0, w, 22.0),
            label,
            with_alpha(fg, alpha),
            bg,
            Some(bd),
            c.px(10.0),
        );
        x += w + 5.0;
    }
    let fw = pages::pill_w("failed", 10.0, 18.0);
    let (fg, bg, bd) = pill_colors(PillKind::Danger);
    widgets::pill(
        p,
        c.rect(28.0, y + 58.0, fw, 22.0),
        "failed",
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    pages::para(
        p,
        c,
        28.0,
        y + 88.0,
        318.0,
        "当前同步识别：uploaded 后直接 recognized，\n不会停留 queued / recognizing\n（按五值画全，仅作概念扩展）。",
        11.0,
        MUTED,
        16.0,
    );
    y += 148.0 + 12.0;

    pages::para(
        p,
        c,
        18.0,
        y,
        354.0,
        "失败页会显示错误原因与「重试」；已上传的原始资产保留，不必重拍。",
        10.5,
        DIM,
        15.0,
    );

    bottom_bar(ui, c, p, st, false);
}

/// 顶部进度条（圆角底轨 + 填充）。`danger=true` 用警示色。
fn progress_bar(p: &Painter, c: &Canvas, x: f32, y: f32, w: f32, frac: f32, danger: bool) {
    let base = if danger {
        with_alpha(DANGER, 40)
    } else {
        with_alpha(SKY, 40)
    };
    let fill = if danger { DANGER } else { SKY };
    p.rect_filled(c.rect(x, y, w, 6.0), egui::CornerRadius::same(3), base);
    let fw = (w * frac.clamp(0.0, 1.0)).max(3.0);
    p.rect_filled(c.rect(x, y, fw, 6.0), egui::CornerRadius::same(3), fill);
}

/// 一张 recognized 页卡（演示第 1 页 / 重试后的第 3 页）。返回卡片底部 y。
#[allow(clippy::too_many_arguments)]
fn draw_recognized_card(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    p: &Painter,
    y: f32,
    title: &str,
    size_label: &str,
    sha: &str,
) -> f32 {
    let h = 80.0;
    widgets::card(
        p,
        c.rect(16.0, y, 358.0, h),
        14.0,
        with_alpha(PANEL, 232),
        Some(LINE),
    );
    text(
        p,
        c.pt(28.0, y + 17.0),
        Align2::LEFT_CENTER,
        title,
        c.px(13.0),
        INK,
    );
    let pl = "recognized 已识别";
    let pw = pages::pill_w(pl, 10.0, 18.0);
    let (fg, bg, bd) = pill_colors(PillKind::Ok);
    widgets::pill(
        p,
        c.rect(362.0 - pw, y + 7.0, pw, 22.0),
        pl,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    progress_bar(p, c, 28.0, y + 30.0, 334.0, 1.0, false);
    text(
        p,
        c.pt(28.0, y + 48.0),
        Align2::LEFT_CENTER,
        format!("上传 100% · {size_label}"),
        c.px(10.5),
        MUTED,
    );
    widgets::text_mono(
        p,
        c.pt(362.0, y + 48.0),
        Align2::RIGHT_CENTER,
        sha,
        c.px(10.0),
        MUTED,
    );
    text(
        p,
        c.pt(28.0, y + 66.0),
        Align2::LEFT_CENTER,
        "识别条目 3 条 · 待校对",
        c.px(10.5),
        MUTED,
    );
    let btn = widgets::button(
        ui,
        c.rect(304.0, y + 54.0, 58.0, 24.0),
        "去校对",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if btn.clicked() {
        st.toast
            .show("演示：去校对为电脑端录入校对页 · 手机端弱化入口不接真实上传 / 识别");
    }
    y + h
}

/// 第 2 页：`200 内容相同已复用` 卡。返回卡片底部 y。
fn draw_reused_card(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter, y: f32) -> f32 {
    let h = 96.0;
    widgets::card(
        p,
        c.rect(16.0, y, 358.0, h),
        14.0,
        with_alpha(PANEL, 232),
        Some(with_alpha(SKY, 90)),
    );
    text(
        p,
        c.pt(28.0, y + 17.0),
        Align2::LEFT_CENTER,
        "第 2 页 · 与第 1 页内容相同",
        c.px(13.0),
        INK,
    );
    let pl = "200 · 内容相同已复用";
    let pw = pages::pill_w(pl, 10.0, 18.0);
    let (fg, bg, bd) = pill_colors(PillKind::Sky);
    widgets::pill(
        p,
        c.rect(362.0 - pw, y + 7.0, pw, 22.0),
        pl,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    pages::para(
        p,
        c,
        28.0,
        y + 34.0,
        318.0,
        "同 sha256 7f3a…9c21 · 不重复存盘 · 直接复用识别结果（3 条）",
        11.0,
        MUTED,
        16.0,
    );
    text(
        p,
        c.pt(28.0, y + 82.0),
        Align2::LEFT_CENTER,
        "uploaded → recognized",
        c.px(10.5),
        MUTED,
    );
    let btn = widgets::button(
        ui,
        c.rect(304.0, y + 69.0, 58.0, 24.0),
        "去校对",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if btn.clicked() {
        st.toast
            .show("演示：去校对为电脑端录入校对页 · 手机端弱化入口不接真实上传 / 识别");
    }
    y + h
}

/// 第 3 页：`recognizing 识别中`（64%）卡。返回卡片底部 y。
fn draw_recognizing_card(c: &Canvas, p: &Painter, y: f32) -> f32 {
    let h = 84.0;
    widgets::card(
        p,
        c.rect(16.0, y, 358.0, h),
        14.0,
        with_alpha(PANEL, 232),
        Some(with_alpha(SKY, 115)),
    );
    text(
        p,
        c.pt(28.0, y + 17.0),
        Align2::LEFT_CENTER,
        "第 3 页 · 答题卡背面",
        c.px(13.0),
        INK,
    );
    let pl = "recognizing 识别中";
    let pw = pages::pill_w(pl, 10.0, 18.0);
    let (fg, bg, bd) = pill_colors(PillKind::Sky);
    widgets::pill(
        p,
        c.rect(362.0 - pw, y + 7.0, pw, 22.0),
        pl,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    progress_bar(p, c, 28.0, y + 30.0, 334.0, 0.64, false);
    text(
        p,
        c.pt(28.0, y + 48.0),
        Align2::LEFT_CENTER,
        "上传 100% · 识别中（同步识别）",
        c.px(10.5),
        MUTED,
    );
    widgets::text_mono(
        p,
        c.pt(362.0, y + 48.0),
        Align2::RIGHT_CENTER,
        "64%",
        c.px(10.0),
        MUTED,
    );
    text(
        p,
        c.pt(28.0, y + 67.0),
        Align2::LEFT_CENTER,
        "识别器：mock · 置信度 0.00",
        c.px(10.5),
        MUTED,
    );
    y + h
}

/// 真实批次：按 `PageOut.status` 渲染前 3 页（只读；不接真实上传 / 识别）。
fn draw_real_pages(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    p: &Painter,
    batch: &RemoteIngestBatch,
) {
    let n = batch.pages.len();
    let shown = n.min(3);
    let left = if n > 3 {
        format!("本批页面 · {n} 页（真实批次 · 只读 · 仅示前 {shown} 页）")
    } else {
        format!("本批页面 · {n} 页（真实批次 · 只读）")
    };
    text(
        p,
        c.pt(18.0, 177.0),
        Align2::LEFT_CENTER,
        clip_chars(&left, 30),
        c.px(10.5),
        MUTED,
    );
    text(
        p,
        c.pt(374.0, 177.0),
        Align2::RIGHT_CENTER,
        "上传进度与识别状态",
        c.px(11.0),
        INK2,
    );
    let mut y = 190.0;
    for page in batch.pages.iter().take(shown) {
        y = draw_real_page_card(ui, c, st, p, y, page);
        y += 8.0;
    }
    y += 2.0;

    // 五值说明（与演示态同口径）。
    let card = c.rect(16.0, y, 358.0, 112.0);
    widgets::card(p, card, 12.0, with_alpha(PANEL2, 218), Some(LINE));
    text(
        p,
        c.pt(28.0, y + 18.0),
        Align2::LEFT_CENTER,
        "页面识别状态（五值）",
        c.px(10.5),
        MUTED,
    );
    text(
        p,
        c.pt(362.0, y + 18.0),
        Align2::RIGHT_CENTER,
        "真实页面状态来自 GET /ingest/batches/{id}",
        c.px(10.0),
        MUTED,
    );
    let mut x = 28.0;
    for (label, kind) in [
        ("uploaded", PillKind::Plain),
        ("queued", PillKind::Plain),
        ("recognizing", PillKind::Sky),
        ("recognized", PillKind::Ok),
    ] {
        let w = pages::pill_w(label, 10.0, 18.0);
        let (fg, bg, bd) = pill_colors(kind);
        widgets::pill(
            p,
            c.rect(x, y + 32.0, w, 22.0),
            label,
            fg,
            bg,
            Some(bd),
            c.px(10.0),
        );
        x += w + 5.0;
    }
    let (fg, bg, bd) = pill_colors(PillKind::Danger);
    let fw = pages::pill_w("failed", 10.0, 18.0);
    widgets::pill(
        p,
        c.rect(28.0, y + 60.0, fw, 22.0),
        "failed",
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    pages::para(
        p,
        c,
        28.0,
        y + 88.0,
        318.0,
        "手机端只读：本轮不接真实上传与识别；失败页的重试识别请在电脑端录入页操作。",
        10.5,
        MUTED,
        15.0,
    );
    y += 112.0 + 10.0;

    pages::para(
        p,
        c,
        18.0,
        y,
        354.0,
        "批次详情不返回资产大小与 sha256（只给 asset_id）；识别器仍为 mock 时置信度 0.00。",
        10.5,
        DIM,
        15.0,
    );

    bottom_bar(ui, c, p, st, false);
}

/// 一张真实页卡（按状态着色 + 错误原样显示）。返回卡片底部 y。
fn draw_real_page_card(
    ui: &mut Ui,
    c: &Canvas,
    st: &mut AppState,
    p: &Painter,
    y: f32,
    page: &RemoteIngestPage,
) -> f32 {
    let h = 86.0;
    let (pl, kind) = match page.status.as_str() {
        "recognized" => ("recognized 已识别".to_owned(), PillKind::Ok),
        "failed" => ("failed 识别失败".to_owned(), PillKind::Danger),
        "uploaded" => ("uploaded 已上传".to_owned(), PillKind::Plain),
        "queued" => ("queued 排队中".to_owned(), PillKind::Sky),
        "recognizing" => ("recognizing 识别中".to_owned(), PillKind::Sky),
        other => (format!("状态 {other}"), PillKind::Plain),
    };
    let danger = page.status == "failed";
    let border = if danger {
        with_alpha(DANGER, 115)
    } else if page.status == "recognized" {
        LINE
    } else {
        with_alpha(SKY, 100)
    };
    widgets::card(
        p,
        c.rect(16.0, y, 358.0, h),
        14.0,
        with_alpha(PANEL, 232),
        Some(border),
    );
    text(
        p,
        c.pt(28.0, y + 17.0),
        Align2::LEFT_CENTER,
        format!("第 {} 页 · 真实录入页", page.page_no),
        c.px(13.0),
        INK,
    );
    let pw = pages::pill_w(&pl, 10.0, 18.0);
    let (fg, bg, bd) = pill_colors(kind);
    widgets::pill(
        p,
        c.rect(362.0 - pw, y + 7.0, pw, 22.0),
        &pl,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    let frac = match page.status.as_str() {
        "recognized" | "failed" | "uploaded" => 1.0,
        "recognizing" => 0.64,
        "queued" => 0.2,
        _ => 0.5,
    };
    progress_bar(p, c, 28.0, y + 30.0, 334.0, frac, danger);
    let recog = if page.recognizer.trim().is_empty() {
        "—".to_owned()
    } else {
        clip_chars(page.recognizer.trim(), 12)
    };
    text(
        p,
        c.pt(28.0, y + 48.0),
        Align2::LEFT_CENTER,
        format!("识别器：{recog} · 识别条目 {} 条", page.item_count),
        c.px(10.5),
        MUTED,
    );
    widgets::text_mono(
        p,
        c.pt(362.0, y + 48.0),
        Align2::RIGHT_CENTER,
        format!("资产 {}", clip_chars(&page.asset_id, 12)),
        c.px(9.5),
        MUTED,
    );
    if danger {
        let err = page
            .error
            .as_deref()
            .map(|e| clip_chars(e, 26))
            .unwrap_or_else(|| "服务端未返回失败原因".to_owned());
        text(
            p,
            c.pt(28.0, y + 68.0),
            Align2::LEFT_CENTER,
            format!("原因：{err}"),
            c.px(10.5),
            DANGER,
        );
        let retry = widgets::button(
            ui,
            c.rect(288.0, y + 56.0, 74.0, 24.0),
            "重试识别",
            ButtonKind::Ghost,
            st.reduce_motion,
            true,
        );
        if retry.clicked() {
            st.ingest_retry_failed();
        }
    } else {
        text(
            p,
            c.pt(28.0, y + 68.0),
            Align2::LEFT_CENTER,
            if page.status == "recognized" {
                "已识别 · 校对请在电脑端录入页"
            } else {
                "同步识别直接 recognized；queued / recognizing 为概念扩展"
            },
            c.px(10.5),
            MUTED,
        );
    }
    y + h
}

/// 失败态（`mobile-m17-fail.png`）：第 3 页 failed 大卡 + 重试说明 + 其它页面不受影响 + 底栏。
fn draw_fail(ui: &mut Ui, c: &Canvas, st: &mut AppState, p: &Painter) {
    let batch_label = format!("批次：{DEMO_BATCH}");
    draw_batch_and_mock(ui, c, st, p, &batch_label);

    // ---- 失败大卡 ----
    let y = 172.0;
    let h = 204.0;
    widgets::card(
        p,
        c.rect(16.0, y, 358.0, h),
        16.0,
        with_alpha(PANEL, 234),
        Some(with_alpha(DANGER, 120)),
    );
    text(
        p,
        c.pt(28.0, y + 20.0),
        Align2::LEFT_CENTER,
        "第 3 页 · 答题卡背面",
        c.px(13.5),
        INK,
    );
    let pl = "failed 识别失败";
    let pw = pages::pill_w(pl, 10.0, 18.0);
    let (fg, bg, bd) = pill_colors(PillKind::Danger);
    widgets::pill(
        p,
        c.rect(362.0 - pw, y + 9.0, pw, 22.0),
        pl,
        fg,
        bg,
        Some(bd),
        c.px(10.0),
    );
    progress_bar(p, c, 28.0, y + 34.0, 334.0, 1.0, true);
    pages::para(
        p,
        c,
        28.0,
        y + 48.0,
        318.0,
        "上传已完成：1.4 MiB · sha256 2b9c…41d7 · 原始资产仍保留",
        11.0,
        MUTED,
        16.0,
    );
    // 错误框（错误码原样 + 中文说明；不显示堆栈）。
    let err_box = c.rect(28.0, y + 90.0, 334.0, 64.0);
    widgets::card(
        p,
        err_box,
        10.0,
        with_alpha(DANGER, 12),
        Some(with_alpha(DANGER, 95)),
    );
    widgets::text_mono(
        p,
        c.pt(38.0, y + 104.0),
        Align2::LEFT_CENTER,
        "RECOGNITION_FAILED（500）",
        c.px(11.5),
        DANGER,
    );
    pages::para(
        p,
        c,
        38.0,
        y + 114.0,
        314.0,
        "识别服务返回空结果，本页未生成条目；已识别出的草稿仍在本机。",
        11.5,
        GOLD,
        16.0,
    );
    // 三按钮。
    let reshoot = widgets::button(
        ui,
        c.rect(28.0, y + 162.0, 78.0, 34.0),
        "重新拍摄",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if reshoot.clicked() {
        st.toast
            .show("演示：重新拍摄不接真实相机（本轮不做真实上传）");
    }
    let proof = widgets::button(
        ui,
        c.rect(112.0, y + 162.0, 110.0, 34.0),
        "去校对第 1 页",
        ButtonKind::Ghost,
        st.reduce_motion,
        true,
    );
    if proof.clicked() {
        st.toast
            .show("演示：去校对为电脑端录入校对页 · 第 1 页已识别 3 条");
    }
    let retry = widgets::button(
        ui,
        c.rect(286.0, y + 162.0, 76.0, 34.0),
        "重试识别",
        ButtonKind::Primary,
        st.reduce_motion,
        true,
    );
    if retry.clicked() {
        st.ingest_retry_failed();
    }
    let mut ny = y + h + 10.0;

    // ---- 重试说明卡 ----
    let rcard = c.rect(16.0, ny, 358.0, 76.0);
    widgets::card(p, rcard, 12.0, with_alpha(PANEL2, 218), Some(LINE));
    text(
        p,
        c.pt(28.0, ny + 17.0),
        Align2::LEFT_CENTER,
        "重试说明",
        c.px(10.5),
        MUTED,
    );
    let api = "POST /ingest/pages/{page_id}/recognize";
    let aw = widgets::estimate_text_width(api, 9.5) + 18.0;
    widgets::pill(
        p,
        c.rect(362.0 - aw, ny + 7.0, aw, 21.0),
        api,
        INK2,
        PANEL2,
        Some(LINE),
        c.px(9.5),
    );
    pages::para(
        p,
        c,
        28.0,
        ny + 32.0,
        318.0,
        "只对当前失败页重试，不重复上传资产；\n成功后本页变为 recognized，可继续「去校对」。",
        11.0,
        INK2,
        16.0,
    );
    ny += 76.0 + 10.0;

    // ---- 其它页面不受影响 ----
    let ocard = c.rect(16.0, ny, 358.0, 68.0);
    widgets::card(p, ocard, 12.0, with_alpha(PANEL2, 200), Some(LINE));
    text(
        p,
        c.pt(28.0, ny + 17.0),
        Align2::LEFT_CENTER,
        "其它页面不受影响",
        c.px(10.5),
        MUTED,
    );
    let ol = "已识别 2 页";
    let ow = pages::pill_w(ol, 10.0, 18.0);
    let (ofg, obg, obd) = pill_colors(PillKind::Ok);
    widgets::pill(
        p,
        c.rect(362.0 - ow, ny + 7.0, ow, 21.0),
        ol,
        ofg,
        obg,
        Some(obd),
        c.px(10.0),
    );
    pages::para(
        p,
        c,
        28.0,
        ny + 31.0,
        318.0,
        "第 1 页 recognized（3 条）；\n第 2 页 200 内容相同已复用（3 条）。",
        11.0,
        MUTED,
        16.0,
    );
    ny += 68.0 + 12.0;

    pages::para(
        p,
        c,
        18.0,
        ny,
        354.0,
        "失败原因原样显示错误码；不显示堆栈、不假装成功。识别器仍为 mock，置信度 0.00。",
        10.5,
        DIM,
        15.5,
    );

    bottom_bar(ui, c, p, st, true);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demo_batch_constants_are_self_describing_examples() {
        assert_eq!(DEMO_BATCH, "周末错题整理（12-31）");
        assert_eq!(batch_label_of(""), "未命名批次");
        assert_eq!(
            batch_label_of("  周末错题整理（12-31） "),
            "周末错题整理（12-31）"
        );
        // 超长批次标题被截断（不溢出批次框）。
        let long = "很长的批次标题".repeat(10);
        assert!(batch_label_of(&long).chars().count() <= 21);
    }

    #[test]
    fn pill_colors_differ_for_status_kinds() {
        let ok = pill_colors(PillKind::Ok);
        let danger = pill_colors(PillKind::Danger);
        let sky = pill_colors(PillKind::Sky);
        assert_ne!(ok.0, danger.0);
        assert_ne!(ok.0, sky.0);
        assert_eq!(danger.0, DANGER);
    }

    #[test]
    fn fail_preset_toggles_only_in_demo_branch() {
        let mut st = AppState::new();
        st.ingest.preset_fail = true;
        assert!(st.ingest.shows_fail());
        // 真实批次存在时演示失败预设不生效（真实数据优先）。
        st.ingest.real = Some(RemoteIngestBatch {
            id: "b_1".to_owned(),
            title: "真实批次".to_owned(),
            pages: vec![RemoteIngestPage {
                id: "p_1".to_owned(),
                page_no: 1,
                status: "recognized".to_owned(),
                ..Default::default()
            }],
            ..Default::default()
        });
        assert!(!st.ingest.shows_fail());
        st.ingest.real = None;
        assert!(st.ingest.shows_fail());
        // 演示「重试识别」→ 只改本机状态（第 3 页模拟已识别），不写任何服务端数据。
        st.ingest_retry_failed();
        assert!(st.ingest.demo_retried);
        assert!(!st.ingest.shows_fail());
        assert!(st.toast.text().contains("演示"));
        assert!(st.remote.data.is_none(), "离线演示不产生任何网络数据");
    }
}
