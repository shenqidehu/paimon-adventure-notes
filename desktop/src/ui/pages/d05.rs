//! D-05 数据上传 / 导入：三栏（拖拽区 + 文件队列 / 导入包 / 批次·三层结构）。
//!
//! 状态：拖拽悬停（真实拖拽悬停或 `Q1_DRAG=1`）、导入失败回滚（`Q1_IMPORT_FAIL=1`）、
//! 第 3 页 failed 重试、--rehash 重算、正式导入（演示）。

use egui::{Align2, Color32, Sense, Ui};
use q1_ui::theme::{self, DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo::{self, QueueKind};
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote;
use crate::ui::state::{DesktopState, INNER_X0, Page, TOPBAR_H};

const COL_Y: f32 = 70.0;
/// 三列（上传区 / 批次·条目 / 识别·结果）宽度比例：1440 宽时为 415 / 370 / 371。
const COL_RATIOS: [f32; 3] = [415.0 / 1156.0, 370.0 / 1156.0, 371.0 / 1156.0];

/// 响应式三列：按可用宽等比例分配，列间隔 14；1440 宽时还原 236/415、665/370、1049/371。
fn cols(c: &Canvas) -> (f32, f32, f32, f32, f32, f32) {
    let avail = (c.inner_w() - 28.0).max(700.0);
    let w1 = avail * COL_RATIOS[0];
    let w2 = avail * COL_RATIOS[1];
    let w3 = avail - w1 - w2;
    let x1 = INNER_X0;
    let x2 = x1 + w1 + 14.0;
    let x3 = x2 + w2 + 14.0;
    (x1, w1, x2, w2, x3, w3)
}

/// 三列面板高度：到主内容底部（1440×900 时 782）。
fn col_h(c: &Canvas) -> f32 {
    (c.bottom() - COL_Y).max(360.0)
}

/// 绘制 D-05。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    // 已连接服务端：显示真实录入批次 / 详情（离线时保持原演示态）。
    if st.remote.is_ready() {
        draw_real(ui, c, st);
        return;
    }
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let _ = TOPBAR_H;
    let (col1_x, col1_w, col2_x, col2_w, col3_x, col3_w) = cols(c);
    let col_h = col_h(c);

    // ---------- 左栏：上传区 + 文件队列 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col1_x, COL_Y, col1_w, col_h), 15.0);
        let ix = col1_x + 14.0;
        let iw = col1_w - 28.0;
        kit::section(&p, c, ix, COL_Y + 24.0, iw, "上传区", "拖拽或选文件");
        // 拖拽区（空闲 / 悬停态）
        let dz = c.rect(ix, COL_Y + 42.0, iw, 98.0);
        let real_hover = ui.input(|i| !i.raw.hovered_files.is_empty());
        let hover = st.drag_hover || real_hover;
        let dz_resp = ui.interact(dz, ui.scope_id().with("d05-drop"), Sense::click());
        if hover {
            p.rect_filled(dz, theme::cr(12.0), with_alpha(SKY, 22));
            kit::dashed_rect(&p, dz, SKY, c.px(1.4), c.px(6.0), c.px(4.0));
            text(
                &p,
                c.pt(ix + iw * 0.5, COL_Y + 72.0),
                Align2::CENTER_CENTER,
                "松开即可上传",
                c.px(13.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + iw * 0.5, COL_Y + 96.0),
                Align2::CENTER_CENTER,
                "jpeg · png · webp · pdf　单文件 ≤ 20 MiB",
                c.px(11.0),
                INK2,
            );
        } else {
            p.rect_filled(dz, theme::cr(12.0), with_alpha(PANEL2, 120));
            kit::dashed_rect(
                &p,
                dz,
                with_alpha(LINE, 230),
                c.px(1.0),
                c.px(6.0),
                c.px(4.0),
            );
            text(
                &p,
                c.pt(ix + iw * 0.5, COL_Y + 64.0),
                Align2::CENTER_CENTER,
                "把答卷照片或 PDF 拖到这里",
                c.px(13.0),
                INK2,
            );
            text(
                &p,
                c.pt(ix + iw * 0.5, COL_Y + 86.0),
                Align2::CENTER_CENTER,
                "jpeg · png · webp · pdf　单文件 ≤ 20 MiB",
                c.px(11.0),
                DIM,
            );
            if kit::btn(
                ui,
                c,
                ix + iw * 0.5 - 36.0,
                COL_Y + 102.0,
                72.0,
                26.0,
                "选文件",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.pick_files();
            }
        }
        if dz_resp.clicked() && !hover {
            st.pick_files();
        }
        // 文件队列
        let mut y = COL_Y + 158.0;
        kit::klabel(&p, c, ix, y, "文件队列");
        y += 12.0;
        for (i, (name, desc, tag, kind)) in demo::UPLOAD_QUEUE.iter().enumerate() {
            let ry = y + i as f32 * 56.0;
            let dotc = match kind {
                QueueKind::Archived | QueueKind::Reused => OK,
                QueueKind::Uploading => SKY,
                QueueKind::Rejected | QueueKind::TooLarge => DANGER,
            };
            widgets::dot_label(&p, c.pt(ix + 4.0, ry + 12.0), dotc, "", c.px(11.0), dotc);
            text(
                &p,
                c.pt(ix + 16.0, ry + 12.0),
                Align2::LEFT_CENTER,
                *name,
                c.px(12.5),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, ry + 29.0),
                Align2::LEFT_CENTER,
                *desc,
                c.px(11.0),
                MUTED,
            );
            let (fg, bg) = match kind {
                QueueKind::Archived => (OK, with_alpha(OK, 22)),
                QueueKind::Reused => (MUTED, with_alpha(PANEL2, 200)),
                QueueKind::Uploading => (SKY, with_alpha(SKY, 22)),
                QueueKind::Rejected | QueueKind::TooLarge => (DANGER, with_alpha(DANGER, 22)),
            };
            let pw = kit::pill_w(tag, 10.5);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 2.0, pw, 21.0),
                tag,
                fg,
                bg,
                Some(with_alpha(fg, 110)),
                c.px(10.5),
            );
            if *kind == QueueKind::Uploading {
                let frac = st.upload_progress.value().clamp(0.0, 1.0);
                kit::bar(&p, c, ix + 16.0, ry + 40.0, 140.0, 6.0, frac, SKY);
            }
            if i + 1 < demo::UPLOAD_QUEUE.len() {
                kit::hline(&p, c, ix, ix + iw, ry + 50.0, with_alpha(LINE, 130));
            }
        }
        let mut y2 = y + 5.0 * 56.0 + 8.0;
        let note = "内容寻址：同 sha256 已存在返回 200 并复用同一资产，不重复存盘。";
        let nh = kit::note_h(&p, c, note, iw, 11.0).max(30.0);
        kit::note_line(&p, c, ix, y2, iw, nh, note, NoteKind::Info, 11.0);
        y2 += nh + 12.0;
        kit::klabel(&p, c, ix, y2 + 4.0, "上传口径");
        y2 += 16.0;
        let why = "白名单 jpeg / png / webp / pdf；单文件 ≤ 20 MiB（Q1_MAX_UPLOAD_BYTES 可配）；空文件 422 EMPTY_UPLOAD；资产损坏 500 ASSET_CORRUPTED；批内页面重复 409 INGEST_PAGE_DUPLICATE。选文件时就拦下，未上传。";
        kit::para(&p, c, ix, y2, iw, why, 10.5, DIM, 16.5);
    });

    // ---------- 中栏：导入包 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col2_x, COL_Y, col2_w, col_h), 15.0);
        let ix = col2_x + 14.0;
        let iw = col2_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            COL_Y + 24.0,
            iw,
            "导入包",
            "manifest 校验 → dry-run → 正式导入",
        );
        let rows: [(&str, &str, &str, u8); 3] = [
            (
                "manifest.schema.json 校验",
                "通过 · 12 个字段齐全 · 自建导入包",
                "通过",
                0,
            ),
            (
                "dry-run 预演",
                "将新增 2 题 · 更新 1 题 · 冲突 0",
                "已完成",
                0,
            ),
            if st.rehash_done {
                (
                    "旧口径内容哈希",
                    "已 --rehash 重算 · 去重口径一致",
                    "已重算",
                    0,
                )
            } else {
                (
                    "旧口径内容哈希",
                    "需 --rehash 重算，否则去重口径不一致",
                    "待处理",
                    1,
                )
            },
        ];
        let mut y = COL_Y + 46.0;
        for (i, (title, desc, tag, kind)) in rows.iter().enumerate() {
            let ry = y + i as f32 * 52.0;
            let (dotc, fg, bg) = if *kind == 0 {
                (OK, OK, with_alpha(OK, 22))
            } else {
                (WARN, WARN, with_alpha(WARN, 22))
            };
            widgets::dot_label(&p, c.pt(ix + 4.0, ry + 12.0), dotc, "", c.px(11.0), dotc);
            text(
                &p,
                c.pt(ix + 16.0, ry + 12.0),
                Align2::LEFT_CENTER,
                *title,
                c.px(12.5),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, ry + 29.0),
                Align2::LEFT_CENTER,
                *desc,
                c.px(11.0),
                MUTED,
            );
            let pw = kit::pill_w(tag, 10.5);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 2.0, pw, 21.0),
                tag,
                fg,
                bg,
                Some(with_alpha(fg, 110)),
                c.px(10.5),
            );
            if i + 1 < rows.len() {
                kit::hline(&p, c, ix, ix + iw, ry + 47.0, with_alpha(LINE, 130));
            }
        }
        y += 3.0 * 52.0 + 6.0;
        // 按钮行
        if kit::btn(
            ui,
            c,
            ix,
            y,
            88.0,
            32.0,
            "正式导入",
            ButtonKind::Primary,
            reduce,
            true,
        ) {
            st.import_formal();
        }
        if kit::btn(
            ui,
            c,
            ix + 94.0,
            y,
            88.0,
            32.0,
            "重跑 dry-run",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.rerun_dry_run();
        }
        if kit::btn(
            ui,
            c,
            ix + 188.0,
            y,
            76.0,
            32.0,
            "--rehash",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.rehash();
        }
        y += 40.0;
        let why = "「正式导入」需先过 manifest 校验与 dry-run，未过时置灰。导入包走 tools/import_template/ CLI，无 HTTP API。";
        y += kit::para(&p, c, ix, y, iw, why, 10.5, DIM, 16.5) + 6.0;
        if st.import_done && !st.import_rollback {
            let msg = "已正式导入：新增 2 题 · 更新 1 题 · 冲突 0。";
            let nh = kit::note_h(&p, c, msg, iw, 11.0).max(30.0);
            kit::note_line(&p, c, ix, y, iw, nh, msg, NoteKind::Ok, 11.0);
            y += nh + 6.0;
        }
        // 导入失败回滚态：错误条 + 回滚说明
        if st.import_rollback {
            let nh = kit::note_h(&p, c, demo::IMPORT_FAIL_TEXT, iw, 11.0).max(42.0);
            kit::note_line(
                &p,
                c,
                ix,
                y,
                iw,
                nh,
                demo::IMPORT_FAIL_TEXT,
                NoteKind::Danger,
                11.0,
            );
            y += nh + 4.0;
            y += kit::para(
                &p,
                c,
                ix,
                y,
                iw,
                demo::IMPORT_ROLLBACK_NOTE,
                10.5,
                WARN,
                16.5,
            ) + 6.0;
        }
        kit::hline(&p, c, ix, ix + iw, y, LINE);
        y += 14.0;
        kit::klabel(&p, c, ix, y, "会拦下来的前置校验");
        y += 14.0;
        for (code, title, desc, danger) in demo::IMPORT_CHECKS {
            let (fg, bg) = if danger {
                (DANGER, with_alpha(DANGER, 22))
            } else {
                (WARN, with_alpha(WARN, 22))
            };
            let pw = kit::pill_w(code, 10.5).max(40.0);
            widgets::pill(
                &p,
                c.rect(ix, y + 3.0, pw, 21.0),
                code,
                fg,
                bg,
                Some(with_alpha(fg, 110)),
                c.px(10.5),
            );
            text(
                &p,
                c.pt(ix + pw + 10.0, y + 8.0),
                Align2::LEFT_CENTER,
                title,
                c.px(12.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + pw + 10.0, y + 24.0),
                Align2::LEFT_CENTER,
                desc,
                c.px(10.5),
                MUTED,
            );
            if y + 42.0 > COL_Y + col_h - 12.0 {
                break;
            }
            y += 42.0;
        }
    });

    // ---------- 右栏：批次 · 三层结构 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col3_x, COL_Y, col3_w, col_h), 15.0);
        let ix = col3_x + 14.0;
        let iw = col3_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            COL_Y + 24.0,
            iw,
            "批次 · 三层结构",
            "bat_1a2b · GET /api/v1/ingest/batches/{id}",
        );
        let mut y = COL_Y + 46.0;
        // 批次行
        {
            let ry = y;
            widgets::dot_label(&p, c.pt(ix + 4.0, ry + 12.0), SKY, "", c.px(11.0), SKY);
            text(
                &p,
                c.pt(ix + 16.0, ry + 12.0),
                Align2::LEFT_CENTER,
                "第 1 章答卷",
                c.px(12.5),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, ry + 29.0),
                Align2::LEFT_CENTER,
                "open → processing · 物理 · 3 页 · 5 条目",
                c.px(11.0),
                MUTED,
            );
            let pw = kit::pill_w("处理中", 10.5);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 2.0, pw, 21.0),
                "处理中",
                SKY,
                with_alpha(SKY, 22),
                Some(with_alpha(SKY, 110)),
                c.px(10.5),
            );
            kit::hline(&p, c, ix, ix + iw, ry + 46.0, with_alpha(LINE, 130));
            y += 50.0;
        }
        // 3 页（缩进 16）
        let page_rows: [(&str, &str, &str, u8); 2] = [
            (
                "第 1 页 · uploaded → recognized",
                "2 条目 · 识别器 mock",
                "已识别",
                0,
            ),
            ("第 2 页 · recognized", "2 条目 · 待校对", "待校对", 1),
        ];
        for (title, desc, tag, kind) in page_rows {
            let ry = y;
            widgets::dot_label(&p, c.pt(ix + 20.0, ry + 12.0), OK, "", c.px(11.0), OK);
            text(
                &p,
                c.pt(ix + 32.0, ry + 12.0),
                Align2::LEFT_CENTER,
                title,
                c.px(12.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + 32.0, ry + 29.0),
                Align2::LEFT_CENTER,
                desc,
                c.px(11.0),
                MUTED,
            );
            let (fg, bg) = if kind == 0 {
                (MUTED, with_alpha(PANEL2, 200))
            } else {
                (GOLD, with_alpha(GOLD, 22))
            };
            let pw = kit::pill_w(tag, 10.5);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 2.0, pw, 21.0),
                tag,
                fg,
                bg,
                Some(with_alpha(fg, 110)),
                c.px(10.5),
            );
            kit::hline(&p, c, ix + 16.0, ix + iw, ry + 46.0, with_alpha(LINE, 120));
            y += 50.0;
        }
        // 第 3 页：failed → 重试
        {
            let ry = y;
            if !st.batch_retried {
                widgets::dot_label(&p, c.pt(ix + 20.0, ry + 12.0), WARN, "", c.px(11.0), WARN);
                text(
                    &p,
                    c.pt(ix + 32.0, ry + 12.0),
                    Align2::LEFT_CENTER,
                    "第 3 页 · failed",
                    c.px(12.0),
                    INK,
                );
                text(
                    &p,
                    c.pt(ix + 32.0, ry + 29.0),
                    Align2::LEFT_CENTER,
                    "RECOGNITION_FAILED · 页面与任务已落库",
                    c.px(11.0),
                    MUTED,
                );
                if kit::btn(
                    ui,
                    c,
                    ix + iw - 50.0,
                    ry + 2.0,
                    50.0,
                    24.0,
                    "重试",
                    ButtonKind::Ghost,
                    reduce,
                    true,
                ) {
                    st.retry_page();
                }
            } else {
                let a = st.retry_anim.value();
                widgets::dot_label(&p, c.pt(ix + 20.0, ry + 12.0), OK, "", c.px(11.0), OK);
                text(
                    &p,
                    c.pt(ix + 32.0, ry + 12.0),
                    Align2::LEFT_CENTER,
                    "第 3 页 · recognized（重试成功）",
                    c.px(12.0),
                    INK,
                );
                text(
                    &p,
                    c.pt(ix + 32.0, ry + 29.0),
                    Align2::LEFT_CENTER,
                    "RECOGNITION_FAILED → recognized",
                    c.px(11.0),
                    MUTED,
                );
                let pw = kit::pill_w("已识别", 10.5);
                widgets::pill(
                    &p,
                    c.rect(ix + iw - pw, ry + 2.0, pw, 21.0),
                    "已识别",
                    OK,
                    with_alpha(OK, 22),
                    Some(with_alpha(OK, 110)),
                    c.px(10.5),
                );
                if a < 0.999 {
                    kit::bar(&p, c, ix + 32.0, ry + 40.0, iw - 32.0, 4.0, a, SKY);
                }
            }
            kit::hline(&p, c, ix + 16.0, ix + iw, ry + 46.0, with_alpha(LINE, 120));
            y += 50.0;
        }
        // 条目（缩进 32）
        {
            let ry = y;
            widgets::dot_label(&p, c.pt(ix + 36.0, ry + 12.0), GOLD, "", c.px(11.0), GOLD);
            text(
                &p,
                c.pt(ix + 48.0, ry + 12.0),
                Align2::LEFT_CENTER,
                "条目 2 · edited",
                c.px(12.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + 48.0, ry + 29.0),
                Align2::LEFT_CENTER,
                "已校对 · version 2",
                c.px(11.0),
                MUTED,
            );
            if kit::btn(
                ui,
                c,
                ix + iw - 58.0,
                ry + 2.0,
                58.0,
                24.0,
                "进工位",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.goto(Page::Proofread);
            }
            kit::hline(&p, c, ix + 32.0, ix + iw, ry + 46.0, with_alpha(LINE, 120));
            y += 50.0;
        }
        {
            let ry = y;
            widgets::dot_label(&p, c.pt(ix + 36.0, ry + 12.0), OK, "", c.px(11.0), OK);
            text(
                &p,
                c.pt(ix + 48.0, ry + 12.0),
                Align2::LEFT_CENTER,
                "条目 1 · submitted",
                c.px(12.0),
                INK,
            );
            text(
                &p,
                c.pt(ix + 48.0, ry + 29.0),
                Align2::LEFT_CENTER,
                "已锁定 · 只读 + 锁标",
                c.px(11.0),
                MUTED,
            );
            let pw = kit::pill_w("锁定", 10.5);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 2.0, pw, 21.0),
                "锁定",
                MUTED,
                with_alpha(PANEL2, 200),
                Some(LINE),
                c.px(10.5),
            );
            y += 52.0;
        }
        // note-line
        let note = "页面 queued / recognizing 两态在当前同步识别路径下不会停留。";
        let nh = kit::note_h(&p, c, note, iw, 11.0).max(30.0);
        kit::note_line(&p, c, ix, y, iw, nh, note, NoteKind::Warn, 11.0);
        y += nh + 14.0;
        // 三统计小卡
        let sw = (iw - 16.0) / 3.0;
        let recognized = if st.batch_retried { 2 } else { 1 };
        let stats: [(&str, String, &str); 3] = [
            (
                "页",
                "3".to_string(),
                if st.batch_retried {
                    "已识别 2"
                } else {
                    "已识别 1"
                },
            ),
            ("条目", "5".to_string(), "待校对 2"),
            ("已锁定", "1".to_string(), "submitted"),
        ];
        for (i, (k, v, sub_t)) in stats.iter().enumerate() {
            let sx = ix + i as f32 * (sw + 8.0);
            kit::sub_card(&p, c.rect(sx, y, sw, 70.0), 10.0);
            text(
                &p,
                c.pt(sx + 10.0, y + 16.0),
                Align2::LEFT_CENTER,
                *k,
                c.px(10.5),
                DIM,
            );
            widgets::text_mono(
                &p,
                c.pt(sx + 10.0, y + 36.0),
                Align2::LEFT_CENTER,
                v,
                c.px(16.0),
                INK,
            );
            text(
                &p,
                c.pt(sx + 10.0, y + 56.0),
                Align2::LEFT_CENTER,
                *sub_t,
                c.px(10.5),
                MUTED,
            );
        }
        let _ = (recognized, Color32::TRANSPARENT, INK2, with_alpha(WARN, 10));
    });
}

fn s_at<'a>(v: &'a serde_json::Value, key: &str) -> &'a str {
    v.get(key).and_then(|x| x.as_str()).unwrap_or("")
}

/// 已连接服务端：D-05 真实录入批次（列表 / 新建 / 批次详情与条目）。
fn draw_real(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let (col1_x, col1_w, col2_x, col2_w, col3_x, col3_w) = cols(c);
    let col_h = col_h(c);
    let Some(data) = st.remote.data.as_ref() else {
        return;
    };
    let batches = data.ingest_batches.clone();
    let detail = data.ingest_detail.clone();
    let items = st.real_ingest_items();
    let page_count = st.real_ingest_page_count();
    let selected = st.batch_selected;
    let upload_busy = st.upload_busy;
    let has_batch = !batches.is_empty();

    // ---------- 左栏：真实批次列表 + 新建批次 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col1_x, COL_Y, col1_w, col_h), 15.0);
        let ix = col1_x + 14.0;
        let iw = col1_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            COL_Y + 24.0,
            iw,
            "录入批次（真实）",
            "GET /api/v1/ingest/batches",
        );
        let mut y = COL_Y + 44.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw - 84.0,
            30.0,
            &mut st.batch_title_input,
            "新批次标题（物理）",
            12.0,
            true,
        );
        if kit::btn(
            ui,
            c,
            ix + iw - 78.0,
            y,
            78.0,
            30.0,
            "新建批次",
            ButtonKind::Primary,
            reduce,
            true,
        ) {
            st.create_batch();
        }
        y += 42.0;
        // ---- 上传本地图片 → 资产（raw body）→ 建页 → 识别（mock）----
        kit::klabel(
            &p,
            c,
            ix,
            y + 4.0,
            "上传并识别（图片 → 资产 → 页面 → mock 识别）",
        );
        y += 14.0;
        let _ = kit::text_field(
            ui,
            c,
            ix,
            y,
            iw - 124.0,
            30.0,
            &mut st.upload_path,
            "本地图片路径（png/jpg/webp/pdf）",
            11.0,
            true,
        );
        if kit::btn(
            ui,
            c,
            ix + iw - 118.0,
            y,
            58.0,
            30.0,
            "内置图",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.use_sample_image();
        }
        if kit::btn(
            ui,
            c,
            ix + iw - 56.0,
            y,
            56.0,
            30.0,
            "上传",
            ButtonKind::Primary,
            reduce,
            has_batch && !upload_busy,
        ) {
            st.upload_and_recognize();
        }
        y += 34.0;
        let up_tip = if upload_busy {
            "正在上传资产 → 创建页面 → 同步识别（mock）…".to_owned()
        } else if has_batch {
            "POST /assets（raw body）→ /ingest/batches/{id}/pages → /ingest/pages/{id}/recognize"
                .to_owned()
        } else {
            "先新建或选择一个批次，再上传图片并识别。".to_owned()
        };
        text(
            &p,
            c.pt(ix, y + 4.0),
            Align2::LEFT_CENTER,
            remote::clip_chars(&up_tip, 58),
            c.px(9.5),
            DIM,
        );
        y += 16.0;
        if batches.is_empty() {
            widgets::paragraph(
                &p,
                c.rect(ix, y, iw, 56.0),
                "服务端暂无录入批次（GET /ingest/batches 返回 0 条）。填写标题后点「新建批次」发起 POST /ingest/batches（subject=physics）。",
                c.px(11.5),
                DIM,
                c.px(17.0),
            );
        }
        for (i, b) in batches.iter().enumerate() {
            if y + 44.0 > COL_Y + col_h - 96.0 {
                break;
            }
            let rr = c.rect(ix, y, iw, 42.0);
            let resp = ui.interact(
                rr,
                ui.scope_id().with(("d05-real-batch", i)),
                Sense::click(),
            );
            if i == selected {
                p.rect_filled(rr, theme::cr(8.0), with_alpha(GOLD, 18));
                kit::outline(&p, rr, 8.0, with_alpha(GOLD, 130));
            } else if resp.hovered() {
                p.rect_filled(rr, theme::cr(8.0), with_alpha(SKY, 12));
            }
            let title = s_at(b, "title");
            text(
                &p,
                c.pt(ix + 8.0, y + 13.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(
                    if title.is_empty() {
                        "（无标题）"
                    } else {
                        title
                    },
                    26,
                ),
                c.px(12.5),
                if i == selected { INK } else { INK2 },
            );
            let meta = format!(
                "{} · {} · {} · {}",
                s_at(b, "subject"),
                s_at(b, "status"),
                remote::clip_chars(s_at(b, "id"), 18),
                remote::short_time(s_at(b, "updated_at"))
            );
            text(
                &p,
                c.pt(ix + 8.0, y + 30.0),
                Align2::LEFT_CENTER,
                meta,
                c.px(10.5),
                MUTED,
            );
            if resp.clicked() {
                st.select_batch(i);
            }
            y += 44.0;
        }
        widgets::paragraph(
            &p,
            c.rect(ix, COL_Y + col_h - 86.0, iw, 76.0),
            "点批次读取批次详情（页面 + 条目）。上传：本地图片或「内置图」经 POST /assets → 建页 → 识别；识别得到 1 条识别结果条目，可到「录入校对」保存校对并提交审核。",
            c.px(10.5),
            DIM,
            c.px(16.0),
        );
    });

    // ---------- 中栏：批次详情（页面 / 条目） ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col2_x, COL_Y, col2_w, col_h), 15.0);
        let ix = col2_x + 14.0;
        let iw = col2_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            COL_Y + 24.0,
            iw,
            "批次详情（真实）",
            "GET /api/v1/ingest/batches/{id}",
        );
        let Some(d) = &detail else {
            widgets::paragraph(
                &p,
                c.rect(ix, COL_Y + 48.0, iw, 80.0),
                "未选择批次或正在读取批次详情…（先在左栏点一个批次）",
                c.px(11.5),
                DIM,
                c.px(17.0),
            );
            return;
        };
        let mut y = COL_Y + 46.0;
        text(
            &p,
            c.pt(ix, y),
            Align2::LEFT_CENTER,
            remote::clip_chars(s_at(d, "title"), 30),
            c.px(13.0),
            INK,
        );
        y += 18.0;
        text(
            &p,
            c.pt(ix, y),
            Align2::LEFT_CENTER,
            format!(
                "{} · {} · {} 页 · {} 条目 · {}",
                s_at(d, "id"),
                s_at(d, "status"),
                page_count,
                items.len(),
                remote::short_time(s_at(d, "updated_at"))
            ),
            c.px(10.5),
            MUTED,
        );
        y += 18.0;
        kit::hline(&p, c, ix, ix + iw, y, LINE);
        y += 12.0;
        kit::klabel(&p, c, ix, y, &format!("页面（{page_count}）"));
        y += 12.0;
        let pages = d
            .get("pages")
            .and_then(|v| v.as_array())
            .cloned()
            .unwrap_or_default();
        if pages.is_empty() {
            text(
                &p,
                c.pt(ix + 2.0, y + 8.0),
                Align2::LEFT_CENTER,
                "批次内没有页面",
                c.px(11.0),
                DIM,
            );
            y += 24.0;
        }
        for pg in pages.iter().take(4) {
            let line = format!(
                "第 {} 页 · {} · {} · {}",
                pg.get("page_no").map(|v| v.to_string()).unwrap_or_default(),
                s_at(pg, "status"),
                if s_at(pg, "recognizer").is_empty() {
                    "—"
                } else {
                    s_at(pg, "recognizer")
                },
                remote::clip_chars(s_at(pg, "id"), 16)
            );
            widgets::dot_label(&p, c.pt(ix + 4.0, y + 8.0), SKY, "", c.px(11.0), SKY);
            widgets::text_mono(
                &p,
                c.pt(ix + 16.0, y + 8.0),
                Align2::LEFT_CENTER,
                &line,
                c.px(11.0),
                INK2,
            );
            y += 20.0;
        }
        y += 6.0;
        kit::hline(&p, c, ix, ix + iw, y, with_alpha(LINE, 150));
        y += 12.0;
        kit::klabel(&p, c, ix, y, &format!("条目（{}）", items.len()));
        y += 14.0;
        if items.is_empty() {
            text(
                &p,
                c.pt(ix + 2.0, y + 8.0),
                Align2::LEFT_CENTER,
                "批次内没有条目",
                c.px(11.0),
                DIM,
            );
        }
        for (i, item) in items.iter().enumerate() {
            if y + 40.0 > COL_Y + col_h - 66.0 {
                break;
            }
            let line = format!(
                "条目 {} · {} · v{}",
                item.item_no, item.status, item.version
            );
            widgets::dot_label(&p, c.pt(ix + 4.0, y + 10.0), GOLD, "", c.px(11.0), GOLD);
            text(
                &p,
                c.pt(ix + 16.0, y + 10.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(&line, 28),
                c.px(11.5),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, y + 26.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(
                    &format!("{} · {}", item.id, remote::clip_chars(&item.stem_text, 22)),
                    46,
                ),
                c.px(10.5),
                MUTED,
            );
            if kit::btn(
                ui,
                c,
                ix + iw - 58.0,
                y + 4.0,
                58.0,
                24.0,
                "去校对",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.real_item_idx = i;
                st.select_real_item(i);
                st.goto(Page::Proofread);
            }
            kit::hline(&p, c, ix, ix + iw, y + 38.0, with_alpha(LINE, 120));
            y += 40.0;
        }
    });

    // ---------- 右栏：真实接口与未接项说明 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col3_x, COL_Y, col3_w, col_h), 15.0);
        let ix = col3_x + 14.0;
        let iw = col3_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            COL_Y + 24.0,
            iw,
            "已接真实接口",
            "与本页当前可用操作",
        );
        let mut y = COL_Y + 48.0;
        let rows = [
            ("GET /ingest/batches", "批次列表（本页左栏）"),
            ("POST /ingest/batches", "新建批次：title + subject=physics"),
            ("GET /ingest/batches/{id}", "批次详情：页面 + 条目（中栏）"),
            (
                "POST /assets",
                "raw body 上传资产（image/png|jpeg|webp|application/pdf）",
            ),
            (
                "POST /ingest/batches/{id}/pages",
                "在批次内建页（asset_id；页码省略 = max+1）",
            ),
            (
                "POST /ingest/pages/{id}/recognize",
                "同步识别（mock：固定返回 1 条）",
            ),
            (
                "PATCH /ingest/items/{id}",
                "D-06 保存校对（只更新 stem.text + answer）",
            ),
            (
                "POST /ingest/items/{id}/submit",
                "D-06 提交审核（建题并置 pending_review）",
            ),
        ];
        for (api, desc) in rows {
            widgets::dot_label(&p, c.pt(ix + 4.0, y + 8.0), OK, "", c.px(10.5), OK);
            widgets::text_mono(
                &p,
                c.pt(ix + 16.0, y + 8.0),
                Align2::LEFT_CENTER,
                api,
                c.px(10.5),
                INK,
            );
            text(
                &p,
                c.pt(ix + 16.0, y + 23.0),
                Align2::LEFT_CENTER,
                desc,
                c.px(10.5),
                MUTED,
            );
            y += 38.0;
        }
        y += 4.0;
        kit::hline(&p, c, ix, ix + iw, y, LINE);
        y += 14.0;
        kit::klabel(&p, c, ix, y, "接口与边界说明");
        y += 12.0;
        let gaps = [
            "当前内置识别器固定返回 1 条待校对条目；真实 OCR 与版面分析尚未接入。",
            "手动建条目（POST /ingest/batches/{id}/items）与导入包（tools/import_template 本地 CLI，无 HTTP API）本页未做 UI。",
        ];
        for g in gaps {
            let gh = kit::note_h(&p, c, g, iw, 10.5).max(36.0);
            if y + gh > COL_Y + col_h - 40.0 {
                break;
            }
            kit::note_line(&p, c, ix, y, iw, gh, g, NoteKind::Warn, 10.5);
            y += gh + 8.0;
        }
        kit::note_line(
            &p,
            c,
            ix,
            y,
            iw,
            kit::note_h(&p, c, "导入包（tools/import_template）走本地 CLI（无 HTTP API），导入请使用本地命令行工具。", iw, 10.5).max(36.0),
            "导入包（tools/import_template）走本地 CLI（无 HTTP API），导入请使用本地命令行工具。",
            NoteKind::Info,
            10.5,
        );
        let _ = (col_h, Color32::TRANSPARENT);
    });
}
