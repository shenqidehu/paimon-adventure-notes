//! D-08 批阅台：三栏（答卷照片 + 识别文本 / 评分细则 + 5 采分点 + 存疑「我来定」 / 批阅笺 + 回写）。
//!
//! - 代表态：命中 3 · 存疑 1（2 分待定）· 未命中 1，合计 4/8。
//! - 「我来定」给 2 / 1 / 0 分或标存疑：人工点一次即覆盖 AI 判定并留痕，得分环/进度条平滑。
//! - 无评分细则降级（`Q1_NO_RUBRIC=1`）：整栏「参考解析，非高考评分口径」，不给分、不显示总分。

use egui::{Align2, Color32, Sense, Ui};
use q1_ui::copy;
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::remote;
use crate::ui::state::{DesktopState, INNER_X0, score_fraction};

const BODY_Y: f32 = 142.0;
/// 三栏（答卷照片 / 评分细则 / 批阅笺）宽度比例：1440 宽时为 326 / 474 / 356。
const COL_RATIOS: [f32; 3] = [326.0 / 1156.0, 474.0 / 1156.0, 356.0 / 1156.0];

/// 响应式三栏：按可用宽等比例分配，列间隔 14。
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

/// 三栏面板高度：到主内容底部（1440×900 时 710）。
fn body_h(c: &Canvas) -> f32 {
    (c.bottom() - BODY_Y).max(360.0)
}

/// 绘制 D-08。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    // 已连接服务端：显示真实批阅台（离线时保持原演示态）。
    if st.remote.is_ready() {
        draw_real(ui, c, st);
        return;
    }
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let inner_x1 = c.inner_x1();
    let (col1_x, col1_w, col2_x, col2_w, col3_x, col3_w) = cols(c);
    let body_h = body_h(c);

    // ---------- 工具行 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let y = 84.0;
        let _ = kit::pill_at(
            &p,
            c,
            INNER_X0,
            y,
            "待审",
            GOLD,
            with_alpha(GOLD, 22),
            Some(with_alpha(GOLD, 110)),
            11.0,
        );
        // 右侧按钮：数据来源 pill + 下一题 / 生成批阅笺 / 逐点核对 / 重新切题
        let pw = kit::pill_w("本地数据", 11.0);
        widgets::pill(
            &p,
            c.rect(inner_x1 - pw, y - 11.0, pw, 22.0),
            "本地数据",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(11.0),
        );
        let mut rx = inner_x1 - pw - 8.0;
        // D-18 入口：进入全屏做题区（无侧栏 / 顶栏 / 状态行；Esc 返回批阅台）。
        rx -= 100.0;
        if kit::btn(
            ui,
            c,
            rx,
            y - 15.0,
            100.0,
            30.0,
            "全屏做题",
            ButtonKind::Primary,
            reduce,
            true,
        ) {
            st.enter_exam();
        }
        rx -= 6.0;
        let btns: [(&str, f32, &str); 4] = [
            ("下一题", 66.0, "已切到下一题：第 1 章 · 第 3 题"),
            (
                "生成批阅笺",
                88.0,
                "已生成批阅笺：命中 3 · 存疑 1 · 未命中 1",
            ),
            (
                "逐点核对",
                76.0,
                "逐点核对：采分点 3「列出动量守恒式」待人工定夺",
            ),
            ("重新切题", 76.0, "重新切题：人工框选第 2 题区域"),
        ];
        for (label, w, msg) in btns {
            rx -= w;
            if kit::btn(
                ui,
                c,
                rx,
                y - 15.0,
                w,
                30.0,
                label,
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.toast.show(msg);
            }
            rx -= 6.0;
        }
    });

    // ---------- 流程条 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        kit::flow_bar(
            &p,
            c,
            INNER_X0,
            120.0,
            c.inner_w(),
            &demo::GRADING_FLOW,
            st.time,
            reduce,
        );
    });

    // ---------- 左栏：答卷照片 + 识别文本 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col1_x, BODY_Y, col1_w, body_h), 15.0);
        let ix = col1_x + 14.0;
        let iw = col1_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "答卷照片 + 识别文本",
            "可校对",
        );
        kit::paper(
            &p,
            c,
            ix,
            BODY_Y + 42.0,
            iw,
            176.0,
            "第 2 题",
            "署名 · 录入时已切掉",
            64.0,
            70.0,
        );
        let mut y = BODY_Y + 42.0 + 176.0 + 12.0;
        kit::klabel(&p, c, ix, y, "识别文本 · 逐行可编辑");
        y += 12.0;
        for (i, line) in st.ocr_lines.iter_mut().enumerate() {
            let ry = y + i as f32 * 48.0;
            let doubt = i == demo::OCR_DOUBT_ROW;
            if doubt {
                p.rect_filled(
                    c.rect(ix - 4.0, ry - 2.0, iw + 8.0, 44.0),
                    q1_ui::theme::cr(8.0),
                    with_alpha(WARN, 16),
                );
            }
            let dotc = if doubt { WARN } else { OK };
            widgets::dot_label(&p, c.pt(ix + 4.0, ry + 11.0), dotc, "", c.px(10.5), dotc);
            let tw = iw - 18.0 - 56.0;
            let _ = kit::text_field(ui, c, ix + 16.0, ry, tw, 24.0, line, "识别文本", 11.5, true);
            if doubt {
                kit::dashed_rect(
                    &p,
                    c.rect(ix + 16.0, ry + 23.0, tw, 1.0),
                    WARN,
                    c.px(1.2),
                    c.px(4.0),
                    c.px(3.0),
                );
            }
            let (tag, fg, bg) = if doubt {
                ("存疑", WARN, with_alpha(WARN, 22))
            } else {
                ("已校对", OK, with_alpha(OK, 22))
            };
            let pw = kit::pill_w(tag, 10.0);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, ry + 1.0, pw, 20.0),
                tag,
                fg,
                bg,
                Some(with_alpha(fg, 110)),
                c.px(10.0),
            );
            text(
                &p,
                c.pt(ix + 16.0, ry + 34.0),
                Align2::LEFT_CENTER,
                demo::OCR_NOTES[i],
                c.px(10.0),
                MUTED,
            );
            if i + 1 < 4 {
                kit::hline(&p, c, ix, ix + iw, ry + 45.0, with_alpha(LINE, 110));
            }
        }
        y += 4.0 * 48.0 + 6.0;
        let why = "识别不确定处用 warn 虚线下划线标出并高亮到照片对应位置；不自动定稿。";
        kit::para(&p, c, ix, y, iw, why, 10.5, DIM, 16.5);
        let note = "识别器：mock · 置信度 0.00 · bbox=null；识别文本可逐行校对，存疑行不自动定稿。";
        let nh = kit::note_h(&p, c, note, iw, 10.5).max(34.0);
        kit::note_line(&p, c, ix, y + 44.0, iw, nh, note, NoteKind::Warn, 10.5);
    });

    // ---------- 中栏：评分细则 ----------
    let has_rubric = st.has_rubric;
    let shows_total = st.shows_total();
    let pending_idx = st.pending_index();
    let earned = st.earned_score();
    let pending_score = st.pending_score();
    let full = st.full_score();
    let hit = st.hit_count();
    let miss = st.miss_count();
    let partial = st.partial_count();
    let pending_n = st.pending_count();
    let score_anim = st.score_anim.value();
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col2_x, BODY_Y, col2_w, body_h), 15.0);
        let ix = col2_x + 14.0;
        let iw = col2_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "评分细则 · 逐采分点",
            "绑定版本 v2",
        );
        if !has_rubric {
            // 无评分细则降级：整栏参考解析，不给分、不显示总分
            let mut y = BODY_Y + 48.0;
            let msg = format!("{}（本题无评分细则，不给分、不显示总分）", copy::NO_RUBRIC);
            let nh = kit::note_h(&p, c, &msg, iw, 12.0).max(40.0);
            kit::note_line(&p, c, ix, y, iw, nh, &msg, NoteKind::Info, 12.0);
            y += nh + 14.0;
            kit::klabel(&p, c, ix, y, "参考解析 · 自建内容");
            y += 16.0;
            for step in demo::NO_RUBRIC_STEPS {
                y += kit::para(&p, c, ix, y, iw, step, 12.5, INK2, 20.0) + 8.0;
            }
            y += 8.0;
            let why = "无评分细则的题：整栏降级为「参考解析，非高考评分口径」，不给分、不显示总分，也不生成得分回写。可点下方「新建评分细则」补齐后再按采分点批阅。";
            kit::para(&p, c, ix, y, iw, why, 11.0, DIM, 17.5);
            let by = BODY_Y + body_h - 50.0;
            if kit::btn(
                ui,
                c,
                ix,
                by,
                110.0,
                30.0,
                "新建评分细则",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.new_rubric_form = !st.new_rubric_form;
            }
            if st.new_rubric_form {
                let _ = kit::text_field(
                    ui,
                    c,
                    ix + 120.0,
                    by - 2.0,
                    220.0,
                    30.0,
                    &mut st.new_rubric_name,
                    "评分细则名称",
                    12.0,
                    true,
                );
                if kit::btn(
                    ui,
                    c,
                    ix + 348.0,
                    by,
                    56.0,
                    30.0,
                    "保存",
                    ButtonKind::Primary,
                    reduce,
                    true,
                ) {
                    st.save_new_rubric();
                }
            }
            return;
        }
        // chips
        let cy = BODY_Y + 48.0;
        let mut cx = ix;
        cx += kit::pill_at(
            &p,
            c,
            cx,
            cy,
            "来源：推导 · 自建内容",
            SKY,
            with_alpha(SKY, 20),
            Some(with_alpha(SKY, 100)),
            10.5,
        ) + 6.0;
        cx += kit::pill_at(
            &p,
            c,
            cx,
            cy,
            "细则 v2 · 已人工审核",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            10.5,
        ) + 6.0;
        let _ = kit::pill_at(
            &p,
            c,
            cx,
            cy,
            &format!("总分 {full}"),
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            10.5,
        );

        // 采分点表
        let ty = BODY_Y + 66.0;
        let cols = [ix + 8.0, ix + 214.0, ix + 258.0, ix + 372.0];
        p.rect_filled(
            c.rect(ix, ty, iw, 26.0),
            q1_ui::theme::cr(6.0),
            with_alpha(PANEL2, 190),
        );
        for (i, title) in ["采分点", "分值", "状态", "得分"].iter().enumerate() {
            text(
                &p,
                c.pt(cols[i], ty + 13.0),
                Align2::LEFT_CENTER,
                *title,
                c.px(10.5),
                DIM,
            );
        }
        let mut ry = ty + 28.0;
        for (i, gp) in demo::GRADING_POINTS.iter().enumerate() {
            let rr = c.rect(ix, ry, iw, 32.0);
            let score = st.point_scores[i];
            let active = pending_idx == Some(i);
            if active {
                p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(GOLD, 16));
                kit::outline(&p, rr, 6.0, with_alpha(GOLD, 110));
                p.rect_filled(c.rect(ix, ry + 3.0, 2.0, 26.0), q1_ui::theme::cr(1.0), GOLD);
            }
            text(
                &p,
                c.pt(cols[0], ry + 16.0),
                Align2::LEFT_CENTER,
                gp.name,
                c.px(12.0),
                if active { INK } else { INK2 },
            );
            widgets::text_mono(
                &p,
                c.pt(cols[1], ry + 16.0),
                Align2::LEFT_CENTER,
                gp.max.to_string(),
                c.px(11.5),
                MUTED,
            );
            let (dc, st_label, score_txt) = match score {
                None => (WARN, "存疑", "—".to_string()),
                Some(v) if v == gp.max && v > 0 => (OK, "命中", v.to_string()),
                Some(0) => (DANGER, "未命中", "0".to_string()),
                Some(v) => (SKY, "部分", v.to_string()),
            };
            widgets::dot_label(&p, c.pt(cols[2], ry + 16.0), dc, "", c.px(11.0), dc);
            text(
                &p,
                c.pt(cols[2] + 12.0, ry + 16.0),
                Align2::LEFT_CENTER,
                st_label,
                c.px(11.5),
                INK2,
            );
            widgets::text_mono(
                &p,
                c.pt(cols[3], ry + 16.0),
                Align2::LEFT_CENTER,
                score_txt,
                c.px(11.5),
                if active { WARN } else { MUTED },
            );
            kit::hline(&p, c, ix, ix + iw, ry + 32.0, with_alpha(LINE, 110));
            ry += 34.0;
        }
        // 汇总行
        let mut summary = format!(
            "合计 {earned}/{full} · 命中 {hit} · 存疑 {pending_n}（{pending_score} 分待定）· 未命中 {miss}"
        );
        if partial > 0 {
            summary.push_str(&format!(" · 部分 {partial}"));
        }
        text(
            &p,
            c.pt(ix + 4.0, ry + 14.0),
            Align2::LEFT_CENTER,
            &summary,
            c.px(12.0),
            INK2,
        );
        ry += 26.0;
        // 提示条
        let (note, kind) = if pending_n > 0 {
            (
                "存疑行必须人工定夺才能定稿，AI 不硬判；无评分细则的题：整栏降级为「参考解析，非高考评分口径」，不给分、不显示总分。",
                NoteKind::Warn,
            )
        } else {
            (
                "存疑已人工定夺 · 已留痕；可改判，改判会再次留痕。",
                NoteKind::Ok,
            )
        };
        let nh = kit::note_h(&p, c, note, iw, 10.5).max(32.0);
        kit::note_line(&p, c, ix, ry, iw, nh, note, kind, 10.5);
        ry += nh + 8.0;
        // 存疑行「我来定」
        kit::klabel(&p, c, ix, ry + 4.0, "存疑行 · 我来定");
        ry += 14.0;
        let doubt_name = demo::GRADING_POINTS[2].name;
        let doubt_max = demo::GRADING_POINTS[2].max;
        let card_h = 142.0;
        kit::sub_card(&p, c.rect(ix, ry, iw, card_h), 10.0);
        let tx = ix + 12.0;
        text(
            &p,
            c.pt(tx, ry + 20.0),
            Align2::LEFT_CENTER,
            format!("{doubt_name} · {doubt_max} 分"),
            c.px(12.5),
            INK,
        );
        let (tag, tfg, tbg) = if st.point_decided {
            ("已人工定分 · 可改判", OK, with_alpha(OK, 22))
        } else {
            ("AI 生成 · 待复核", VIOLET, with_alpha(VIOLET, 24))
        };
        let pw = kit::pill_w(tag, 10.0);
        widgets::pill(
            &p,
            c.rect(ix + iw - 12.0 - pw, ry + 10.0, pw, 20.0),
            tag,
            tfg,
            tbg,
            Some(with_alpha(tfg, 120)),
            c.px(10.0),
        );
        kit::para(
            &p,
            c,
            tx,
            ry + 32.0,
            iw - 24.0,
            demo::DOUBT_EXPLAIN,
            12.0,
            INK2,
            18.0,
        );
        // 给 2 / 1 / 0 分 · 标存疑
        let bw = (iw - 24.0 - 18.0) / 4.0;
        let by = ry + 76.0;
        let cur = st.point_scores[2];
        if kit::btn(
            ui,
            c,
            tx,
            by,
            bw,
            26.0,
            "给 2 分",
            ButtonKind::GoldOutline,
            reduce,
            cur != Some(2),
        ) {
            st.award_point(2, Some(2));
        }
        if kit::btn(
            ui,
            c,
            tx + bw + 6.0,
            by,
            bw,
            26.0,
            "给 1 分",
            ButtonKind::Ghost,
            reduce,
            cur != Some(1),
        ) {
            st.award_point(2, Some(1));
        }
        if kit::btn(
            ui,
            c,
            tx + (bw + 6.0) * 2.0,
            by,
            bw,
            26.0,
            "给 0 分",
            ButtonKind::Ghost,
            reduce,
            cur != Some(0),
        ) {
            st.award_point(2, Some(0));
        }
        if kit::btn(
            ui,
            c,
            tx + (bw + 6.0) * 3.0,
            by,
            bw,
            26.0,
            "标存疑",
            ButtonKind::Ghost,
            reduce,
            cur.is_some(),
        ) {
            st.award_point(2, None);
        }
        let why = if st.point_decided {
            format!(
                "已人工定分 · 12-31 00:05 留痕；当前 {}/{} 分，可改判（改判再次留痕）。",
                cur.unwrap_or(0),
                doubt_max
            )
        } else {
            "人工点一次即覆盖 AI 判定并留痕；细则与分值可改，修改留痕。".to_string()
        };
        text(
            &p,
            c.pt(tx, ry + 116.0),
            Align2::LEFT_CENTER,
            &why,
            c.px(10.0),
            DIM,
        );
        ry += card_h + 8.0;
        // 新建评分细则（已落地，可点 → 内联表单）/ 改这一条
        if kit::btn(
            ui,
            c,
            ix,
            ry,
            104.0,
            28.0,
            "新建评分细则",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.new_rubric_form = !st.new_rubric_form;
        }
        if kit::btn(
            ui,
            c,
            ix + 112.0,
            ry,
            76.0,
            28.0,
            "改这一条",
            ButtonKind::Ghost,
            reduce,
            true,
        ) {
            st.toast
                .show("已进入「改这一条」：细则 v2 第 3 点「列出动量守恒式」· 修改留痕");
        }
        ry += 34.0;
        if st.new_rubric_form {
            let _ = kit::text_field(
                ui,
                c,
                ix,
                ry,
                250.0,
                28.0,
                &mut st.new_rubric_name,
                "评分细则名称（如：动量守恒 · 8 分细则）",
                11.5,
                true,
            );
            if kit::btn(
                ui,
                c,
                ix + 256.0,
                ry,
                56.0,
                28.0,
                "保存",
                ButtonKind::Primary,
                reduce,
                true,
            ) {
                st.save_new_rubric();
            }
            if kit::btn(
                ui,
                c,
                ix + 318.0,
                ry,
                56.0,
                28.0,
                "取消",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.new_rubric_form = false;
            }
        }
        let _ = (score_anim, SKY, with_alpha(GOLD, 10));
    });

    // ---------- 右栏：批阅笺 ----------
    let hide_total = st.hide_total;
    let echo_written = st.echo_written;
    kit::staggered(ui, c, elapsed, reduce, 4, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(col3_x, BODY_Y, col3_w, body_h), 15.0);
        let ix = col3_x + 14.0;
        let iw = col3_w - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "批阅笺",
            "可隐藏总分 · 自建内容",
        );
        let mut y = BODY_Y + 46.0;
        if shows_total {
            // 得分卡
            let sc = c.rect(ix, y, iw, 86.0);
            kit::sub_card(&p, sc, 10.0);
            kit::klabel(&p, c, ix + 12.0, y + 18.0, "本题得分");
            let btn_label = if hide_total {
                "显示总分"
            } else {
                "可隐藏"
            };
            if kit::btn(
                ui,
                c,
                ix + iw - 12.0 - 62.0,
                y + 6.0,
                62.0,
                22.0,
                btn_label,
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.hide_total = !st.hide_total;
            }
            if hide_total {
                text(
                    &p,
                    c.pt(ix + 12.0, y + 48.0),
                    Align2::LEFT_CENTER,
                    "总分已隐藏 · 只看采分点与错因",
                    c.px(12.0),
                    MUTED,
                );
                kit::bar(&p, c, ix + 12.0, y + 68.0, iw - 24.0, 6.0, 0.0, OK);
            } else {
                let shown = (earned as f32 * score_anim.clamp(0.0, 1.0)).round() as u32;
                let r = widgets::text_mono(
                    &p,
                    c.pt(ix + 12.0, y + 50.0),
                    Align2::LEFT_CENTER,
                    format!("{shown}"),
                    c.px(24.0),
                    INK,
                );
                let bw = (r.right() - c.origin.x) / c.scale - (ix + 12.0);
                let tail = if pending_n > 0 {
                    format!("/ {full} 分（存疑 {pending_n} 点待定，{pending_score} 分）")
                } else {
                    format!("/ {full} 分（存疑已定夺）")
                };
                text(
                    &p,
                    c.pt(ix + 12.0 + bw + 6.0, y + 54.0),
                    Align2::LEFT_CENTER,
                    &tail,
                    c.px(10.5),
                    DIM,
                );
                let frac = score_fraction(earned, full) * score_anim.clamp(0.0, 1.0);
                kit::bar(&p, c, ix + 12.0, y + 68.0, iw - 24.0, 6.0, frac, OK);
            }
            y += 86.0 + 14.0;
        } else {
            let msg = "参考解析，非高考评分口径 · 不给分、不显示总分";
            let nh = kit::note_h(&p, c, msg, iw, 11.5).max(36.0);
            kit::note_line(&p, c, ix, y, iw, nh, msg, NoteKind::Info, 11.5);
            y += nh + 12.0;
        }
        // 错因归类（7 个胶囊，两行）
        kit::klabel(&p, c, ix, y, "错因归类");
        y += 14.0;
        let mut cx = ix;
        let mut row_y = y;
        for (i, tag) in demo::ERROR_TAGS.iter().enumerate() {
            let w = kit::pill_w(tag, 10.5) + 6.0;
            if cx + w > ix + iw {
                cx = ix;
                row_y += 28.0;
            }
            let active = st.error_tag == Some(i);
            if kit::chip_btn(ui, c, cx, row_y, w, 24.0, tag, active, reduce) {
                st.error_tag = if active { None } else { Some(i) };
            }
            cx += w + 5.0;
        }
        y = row_y + 32.0;
        // 不规范处清单
        kit::klabel(&p, c, ix, y, "不规范处清单");
        y += 14.0;
        for (title, desc) in demo::IRREGULAR {
            widgets::dot_label(&p, c.pt(ix + 4.0, y + 8.0), WARN, "", c.px(10.5), WARN);
            text(
                &p,
                c.pt(ix + 16.0, y + 8.0),
                Align2::LEFT_CENTER,
                title,
                c.px(12.0),
                INK2,
            );
            text(
                &p,
                c.pt(ix + 16.0, y + 24.0),
                Align2::LEFT_CENTER,
                desc,
                c.px(10.5),
                MUTED,
            );
            y += 38.0;
        }
        // 建议写法
        y += 2.0;
        kit::klabel(&p, c, ix, y, "建议写法");
        y += 12.0;
        y += kit::para(&p, c, ix, y, iw, demo::SUGGESTED_ANSWER, 12.0, INK2, 18.5) + 8.0;
        if has_rubric {
            // 回写区
            kit::klabel(&p, c, ix, y, "回写区");
            y += 16.0;
            for (k, v) in demo::WRITE_BACK {
                kit::kv(&p, c, ix, y, k, v);
                y += 22.0;
            }
            y += 6.0;
            if kit::btn(
                ui,
                c,
                ix,
                y,
                104.0,
                32.0,
                "回写回响",
                ButtonKind::Primary,
                reduce,
                !echo_written,
            ) {
                st.write_back();
            }
            if kit::btn(
                ui,
                c,
                ix + 112.0,
                y,
                86.0,
                32.0,
                "申诉修改",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.appeal();
            }
            y += 40.0;
            if echo_written {
                let aw = kit::pill_w("已回写回响 · 第 1 阶「原题」", 10.5);
                widgets::pill(
                    &p,
                    c.rect(ix, y, aw, 22.0),
                    "已回写回响 · 第 1 阶「原题」",
                    OK,
                    with_alpha(OK, 22),
                    Some(with_alpha(OK, 110)),
                    c.px(10.5),
                );
                y += 28.0;
            }
            let why = "申诉修改改判留痕；无评分细则的题整栏降级为参考解析，不给分、不显示总分。";
            kit::para(&p, c, ix, y, iw, why, 10.5, DIM, 16.5);
        } else {
            // 无细则：不生成得分回写；申诉入口保留
            kit::klabel(&p, c, ix, y, "回写区 · 无评分细则");
            y += 16.0;
            kit::para(
                &p,
                c,
                ix,
                y,
                iw,
                "不给分、不显示总分，也不生成掌握度 / 回响四阶回写；可申诉补充评分细则。",
                11.0,
                MUTED,
                17.5,
            );
            y += 42.0;
            let _ = kit::btn(
                ui,
                c,
                ix,
                y,
                104.0,
                32.0,
                "回写回响",
                ButtonKind::Primary,
                reduce,
                false,
            );
            if kit::btn(
                ui,
                c,
                ix + 112.0,
                y,
                86.0,
                32.0,
                "申诉修改",
                ButtonKind::Ghost,
                reduce,
                true,
            ) {
                st.appeal();
            }
            y += 40.0;
            let why = "无评分细则的题整栏降级为参考解析，不给分、不显示总分。";
            kit::para(&p, c, ix, y, iw, why, 10.5, DIM, 16.5);
        }
        let _ = (GOLD, LINE, Color32::TRANSPARENT, with_alpha(OK, 10));
    });
}

/// 已连接服务端：D-08 真实批阅台（会话列表 / 新建 / 采分点人工定夺 / 定稿 / 写回回响）。
fn draw_real(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;
    let inner_x1 = c.inner_x1();
    let (sessions, questions) = match st.remote.data.as_ref() {
        Some(d) => (d.grading_sessions.clone(), d.questions.clone()),
        None => return,
    };
    let busy = st.grading_busy;
    let g = st.real_grading_view();
    let current_id = g.as_ref().map(|x| x.id.clone()).unwrap_or_default();
    let q_sel = if questions.is_empty() {
        0
    } else {
        st.grading_question_idx.min(questions.len() - 1)
    };
    let body_y = 112.0;
    let body_h = 764.0;
    let lx = INNER_X0;
    let lw = 330.0;
    let mx = lx + lw + 14.0;
    let mw = 470.0;
    let rx = mx + mw + 14.0;
    let rw = inner_x1 - rx;

    // ---------- 顶部工具行 ----------
    kit::staggered(ui, c, elapsed, reduce, 0, |ui, c| {
        let p = ui.painter().clone();
        let _ = kit::pill_at(
            &p,
            c,
            INNER_X0,
            84.0,
            "真实",
            VIOLET,
            with_alpha(VIOLET, 22),
            Some(with_alpha(VIOLET, 110)),
            11.0,
        );
        text(
            &p,
            c.pt(INNER_X0 + 52.0, 84.0),
            Align2::LEFT_CENTER,
            "批阅台 · 真实接口（/api/v1/grading/…）",
            c.px(11.5),
            MUTED,
        );
        // D-18 入口：全屏做题区（真实热身小练会话；不足 5 题回演示题并提示）。
        if kit::btn(
            ui,
            c,
            inner_x1 - 96.0 - 112.0,
            70.0,
            106.0,
            28.0,
            "全屏做题",
            ButtonKind::Primary,
            reduce,
            !busy,
        ) {
            st.enter_exam();
        }
        if kit::btn(
            ui,
            c,
            inner_x1 - 96.0,
            70.0,
            96.0,
            28.0,
            "刷新数据",
            ButtonKind::Ghost,
            reduce,
            !busy,
        ) {
            st.refresh_remote();
        }
    });

    // ---------- 左栏：我的批阅会话 ----------
    kit::staggered(ui, c, elapsed, reduce, 1, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(lx, body_y, lw, body_h), 15.0);
        let ix = lx + 14.0;
        let iw = lw - 28.0;
        kit::section(
            &p,
            c,
            ix,
            body_y + 24.0,
            iw,
            "我的批阅会话",
            "GET /api/v1/grading/sessions",
        );
        let mut y = body_y + 46.0;
        if sessions.is_empty() {
            widgets::paragraph(
                &p,
                c.rect(ix, y, iw, 70.0),
                "暂无批阅会话。在中栏选择题目、粘贴答卷文本后点「开始批阅」。",
                c.px(11.5),
                DIM,
                c.px(17.0),
            );
            y += 76.0;
        }
        for (i, s) in sessions.iter().enumerate() {
            if y + 48.0 > body_y + body_h - 60.0 {
                break;
            }
            let sid = s.get("id").and_then(|v| v.as_str()).unwrap_or("");
            let status = s.get("status").and_then(|v| v.as_str()).unwrap_or("");
            let has_rubric = s
                .get("has_rubric")
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            let score = s.get("score").and_then(|v| v.as_f64());
            let full = s.get("full_score").and_then(|v| v.as_f64());
            let rr = c.rect(ix, y, iw, 44.0);
            let resp = ui.interact(
                rr,
                ui.scope_id().with(("d08-real-session", i)),
                Sense::click(),
            );
            let active = sid == current_id;
            if active {
                p.rect_filled(rr, q1_ui::theme::cr(8.0), with_alpha(GOLD, 18));
                kit::outline(&p, rr, 8.0, with_alpha(GOLD, 130));
            } else if resp.hovered() {
                p.rect_filled(rr, q1_ui::theme::cr(8.0), with_alpha(SKY, 12));
            }
            text(
                &p,
                c.pt(ix + 8.0, y + 14.0),
                Align2::LEFT_CENTER,
                remote::clip_chars(sid, 22),
                c.px(12.0),
                if active { INK } else { INK2 },
            );
            let score_txt = match (score, full) {
                (Some(a), Some(b)) => format!("{} / {}", remote::fmt_num(a), remote::fmt_num(b)),
                _ => "未定稿".to_owned(),
            };
            let meta = format!(
                "{status} · {} · {score_txt}",
                if has_rubric { "有细则" } else { "无细则" }
            );
            text(
                &p,
                c.pt(ix + 8.0, y + 30.0),
                Align2::LEFT_CENTER,
                meta,
                c.px(10.5),
                MUTED,
            );
            if resp.clicked() && !busy {
                st.load_real_grading(sid);
            }
            y += 48.0;
        }
        kit::para(
            &p,
            c,
            ix,
            body_y + body_h - 46.0,
            iw,
            "会话按账号隔离（仅本人）；点击行读取详情（含采分点）。",
            10.0,
            DIM,
            15.0,
        );
    });

    // ---------- 中栏：新建批阅会话 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(mx, body_y, mw, body_h), 15.0);
        let ix = mx + 14.0;
        let iw = mw - 28.0;
        kit::section(
            &p,
            c,
            ix,
            body_y + 24.0,
            iw,
            "新建批阅会话",
            "POST /api/v1/grading/sessions",
        );
        let mut y = body_y + 46.0;
        kit::klabel(
            &p,
            c,
            ix,
            y,
            &format!(
                "选题（GET /questions · 共 {} 条，前 4 条可选）",
                questions.len()
            ),
        );
        y += 12.0;
        if questions.is_empty() {
            widgets::paragraph(
                &p,
                c.rect(ix, y, iw, 44.0),
                "服务端题库为空：无法创建批阅会话（需要先有题目）。",
                c.px(11.0),
                WARN,
                c.px(17.0),
            );
            y += 48.0;
        }
        for (i, q) in questions.iter().take(4).enumerate() {
            let qid = q.get("id").and_then(|v| v.as_str()).unwrap_or("");
            let stem_text = q
                .get("stem")
                .and_then(|s| s.get("text"))
                .and_then(|t| t.as_str())
                .unwrap_or("");
            let rr = c.rect(ix, y, iw, 34.0);
            let resp = ui.interact(rr, ui.scope_id().with(("d08-real-q", i)), Sense::click());
            let active = i == q_sel;
            if active {
                p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(VIOLET, 22));
                kit::outline(&p, rr, 6.0, with_alpha(VIOLET, 120));
            } else if resp.hovered() {
                p.rect_filled(rr, q1_ui::theme::cr(6.0), with_alpha(SKY, 10));
            }
            text(
                &p,
                c.pt(ix + 8.0, y + 17.0),
                Align2::LEFT_CENTER,
                format!(
                    "{} · {}",
                    remote::clip_chars(qid, 14),
                    remote::clip_chars(stem_text, 30)
                ),
                c.px(11.0),
                if active { INK } else { INK2 },
            );
            if resp.clicked() {
                st.grading_question_idx = i;
            }
            y += 36.0;
        }
        y += 6.0;
        kit::klabel(&p, c, ix, y, "答卷文本（识别后，recognized_text）");
        y += 12.0;
        let _ = kit::text_area(
            ui,
            c,
            ix,
            y,
            iw,
            150.0,
            &mut st.grading_text,
            "粘贴或输入作答文本",
            12.0,
            !busy,
            4000,
        );
        y += 160.0;
        let can_create = !busy && !questions.is_empty();
        if kit::btn(
            ui,
            c,
            ix,
            y,
            150.0,
            34.0,
            "开始批阅",
            ButtonKind::Primary,
            reduce,
            can_create,
        ) {
            st.create_real_grading();
        }
        y += 44.0;
        let note = "不显式传 rubric_id：服务端用题目内联评分细则；内联采分点为空 → has_rubric=false（降级：不给分、不显示总分，仍可定稿并写回回响）。";
        let nh = kit::note_h(&p, c, note, iw, 10.5).max(44.0);
        kit::note_line(&p, c, ix, y, iw, nh, note, NoteKind::Info, 10.5);
    });

    // ---------- 右栏：当前批阅会话 ----------
    kit::staggered(ui, c, elapsed, reduce, 3, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(rx, body_y, rw, body_h), 15.0);
        let ix = rx + 14.0;
        let iw = rw - 28.0;
        kit::section(
            &p,
            c,
            ix,
            body_y + 24.0,
            iw,
            "当前批阅会话",
            "GET /grading/sessions/{id} · 含采分点",
        );
        let mut y = body_y + 46.0;
        let Some(g) = &g else {
            widgets::paragraph(
                &p,
                c.rect(ix, y, iw, 80.0),
                "没有选中的批阅会话：先在左栏点一个会话，或在中栏创建。",
                c.px(11.5),
                DIM,
                c.px(17.0),
            );
            return;
        };
        kit::kv(&p, c, ix, y, "会话", &remote::clip_chars(&g.id, 24));
        y += 22.0;
        kit::kv(
            &p,
            c,
            ix,
            y,
            "状态",
            &format!(
                "{} · {}",
                g.status,
                if g.status == "finalized" {
                    "已定稿（只读）"
                } else {
                    "草稿"
                }
            ),
        );
        y += 22.0;
        kit::kv(
            &p,
            c,
            ix,
            y,
            "细则",
            if g.has_rubric {
                "有（按采分点给分）"
            } else {
                "无（降级，不给分）"
            },
        );
        y += 22.0;
        if g.has_rubric {
            let earned: f64 = g.points.iter().filter_map(|p| p.awarded_score).sum();
            let full: f64 = g.points.iter().map(|p| p.max_score).sum();
            let txt = if g.status == "finalized" {
                format!(
                    "{} / {}",
                    g.score
                        .map(remote::fmt_num)
                        .unwrap_or_else(|| "—".to_owned()),
                    g.full_score
                        .map(remote::fmt_num)
                        .unwrap_or_else(|| "—".to_owned())
                )
            } else {
                format!(
                    "已给 {} / 满分 {}（定稿后结算）",
                    remote::fmt_num(earned),
                    remote::fmt_num(full)
                )
            };
            kit::kv(&p, c, ix, y, "得分", &txt);
            y += 22.0;
        } else {
            kit::note_line(
                &p,
                c,
                ix,
                y,
                iw,
                34.0,
                "无评分细则：不给分、不显示总分（Q1 降级为参考）；仍可定稿并写回回响。",
                NoteKind::Warn,
                10.5,
            );
            y += 40.0;
        }
        let can_judge = g.status == "draft" && g.has_rubric && !busy;
        for pt in g.points.iter().take(6) {
            if y + 52.0 > body_y + body_h - 96.0 {
                break;
            }
            let (st_fg, st_bg, st_txt) = match pt.status.as_str() {
                "hit" => (OK, with_alpha(OK, 22), "得分"),
                "miss" => (DANGER, with_alpha(DANGER, 22), "0 分"),
                _ => (WARN, with_alpha(WARN, 22), "存疑"),
            };
            let names = format!(
                "{}（满分 {}）",
                remote::clip_chars(&pt.name, 16),
                remote::fmt_num(pt.max_score)
            );
            text(
                &p,
                c.pt(ix, y + 10.0),
                Align2::LEFT_CENTER,
                &names,
                c.px(11.5),
                INK,
            );
            let pw = kit::pill_w(st_txt, 10.0);
            widgets::pill(
                &p,
                c.rect(ix + iw - pw, y, pw, 20.0),
                st_txt,
                st_fg,
                st_bg,
                Some(with_alpha(st_fg, 110)),
                c.px(10.0),
            );
            y += 22.0;
            let bw = (iw - 8.0) / 3.0;
            if kit::btn(
                ui,
                c,
                ix,
                y,
                bw,
                24.0,
                "得分",
                ButtonKind::Ghost,
                reduce,
                can_judge,
            ) {
                st.judge_real_point(&pt.id, 1);
            }
            if kit::btn(
                ui,
                c,
                ix + bw + 4.0,
                y,
                bw,
                24.0,
                "0 分",
                ButtonKind::Ghost,
                reduce,
                can_judge,
            ) {
                st.judge_real_point(&pt.id, 0);
            }
            if kit::btn(
                ui,
                c,
                ix + (bw + 4.0) * 2.0,
                y,
                bw,
                24.0,
                "存疑",
                ButtonKind::Ghost,
                reduce,
                can_judge,
            ) {
                st.judge_real_point(&pt.id, -1);
            }
            y += 30.0;
        }
        if g.has_rubric && g.points.is_empty() {
            widgets::paragraph(
                &p,
                c.rect(ix, y, iw, 30.0),
                "has_rubric=true 但采分点为空（异常响应）",
                c.px(10.5),
                WARN,
                c.px(16.0),
            );
        }
        let can_finalize = g.status == "draft" && !busy;
        let can_writeback = g.status == "finalized" && !busy;
        let bw = (iw - 8.0) / 2.0;
        let by = body_y + body_h - 82.0;
        if kit::btn(
            ui,
            c,
            ix,
            by,
            bw,
            32.0,
            "定稿阅笺",
            ButtonKind::Primary,
            reduce,
            can_finalize,
        ) {
            st.finalize_real_grading();
        }
        if kit::btn(
            ui,
            c,
            ix + bw + 8.0,
            by,
            bw,
            32.0,
            "写回回响",
            ButtonKind::Soft,
            reduce,
            can_writeback,
        ) {
            st.writeback_real_grading();
        }
        let foot = if !g.echo_item_id.is_empty() {
            format!(
                "已写回回响：{}（幂等）",
                remote::clip_chars(&g.echo_item_id, 24)
            )
        } else if g.status == "finalized" {
            "已定稿：可写回回响；写回后加入第 1 阶「原题」（幂等）。".to_owned()
        } else {
            "逐点定夺后才能定稿（仍有存疑 → 409 GRADING_PENDING_UNRESOLVED）；定稿后只读。"
                .to_owned()
        };
        kit::para(&p, c, ix, by + 40.0, iw, &foot, 10.0, DIM, 15.0);
        let _ = (Color32::TRANSPARENT, VIOLET, OK, WARN, DANGER);
    });
}
