//! D-08 批阅台：三栏（答卷照片 + 识别文本 / 评分细则 + 5 采分点 + 存疑「我来定」 / 批阅笺 + 回写）。
//!
//! - 代表态：命中 3 · 存疑 1（2 分待定）· 未命中 1，合计 4/8。
//! - 「我来定」给 2 / 1 / 0 分或标存疑：人工点一次即覆盖 AI 判定并留痕，得分环/进度条平滑。
//! - 无评分细则降级（`Q1_NO_RUBRIC=1`）：整栏「参考解析，非高考评分口径」，不给分、不显示总分。

use egui::{Align2, Color32, Ui};
use q1_ui::copy;
use q1_ui::theme::{DANGER, DIM, GOLD, INK, INK2, LINE, MUTED, OK, PANEL2, SKY, VIOLET, WARN};
use q1_ui::widgets::{self, ButtonKind, text, with_alpha};

use crate::ui::Canvas;
use crate::ui::demo;
use crate::ui::kit::{self, NoteKind};
use crate::ui::state::{DesktopState, INNER_X0, score_fraction};

const BODY_Y: f32 = 142.0;
const BODY_H: f32 = 730.0;
const COL1_X: f32 = INNER_X0;
const COL1_W: f32 = 326.0;
const COL2_X: f32 = COL1_X + COL1_W + 14.0;
const COL2_W: f32 = 474.0;
const COL3_X: f32 = COL2_X + COL2_W + 14.0;
const COL3_W: f32 = 356.0;

/// 绘制 D-08。
pub fn draw(ui: &mut Ui, c: &Canvas, st: &mut DesktopState) {
    let reduce = st.reduce_motion;
    let elapsed = st.screen_elapsed;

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
        // 右侧按钮：自编示例 pill + 下一题 / 生成批阅笺 / 逐点核对 / 重新切题
        let pw = kit::pill_w("自编示例", 11.0);
        widgets::pill(
            &p,
            c.rect(1420.0 - pw, y - 11.0, pw, 22.0),
            "自编示例",
            MUTED,
            with_alpha(PANEL2, 200),
            Some(LINE),
            c.px(11.0),
        );
        let mut rx = 1420.0 - pw - 8.0;
        let btns: [(&str, f32, &str); 4] = [
            (
                "下一题",
                66.0,
                "已切到下一题：自编第 1 章 · 第 3 题（演示）",
            ),
            (
                "生成批阅笺",
                88.0,
                "已生成批阅笺：命中 3 · 存疑 1 · 未命中 1（演示）",
            ),
            (
                "逐点核对",
                76.0,
                "逐点核对：采分点 3「列出动量守恒式」待人工定夺（演示）",
            ),
            ("重新切题", 76.0, "重新切题：人工框选第 2 题区域（演示）"),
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
            1184.0,
            &demo::GRADING_FLOW,
            st.time,
            reduce,
        );
    });

    // ---------- 左栏：答卷照片 + 识别文本 ----------
    kit::staggered(ui, c, elapsed, reduce, 2, |ui, c| {
        let p = ui.painter().clone();
        kit::panel_dense(&p, c.rect(COL1_X, BODY_Y, COL1_W, BODY_H), 15.0);
        let ix = COL1_X + 14.0;
        let iw = COL1_W - 28.0;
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
        kit::panel_dense(&p, c.rect(COL2_X, BODY_Y, COL2_W, BODY_H), 15.0);
        let ix = COL2_X + 14.0;
        let iw = COL2_W - 28.0;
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
            kit::klabel(&p, c, ix, y, "参考解析 · 自编示例");
            y += 16.0;
            for step in demo::NO_RUBRIC_STEPS {
                y += kit::para(&p, c, ix, y, iw, step, 12.5, INK2, 20.0) + 8.0;
            }
            y += 8.0;
            let why = "无评分细则的题：整栏降级为「参考解析，非高考评分口径」，不给分、不显示总分，也不生成得分回写。可点下方「新建评分细则」补齐后再按采分点批阅。";
            kit::para(&p, c, ix, y, iw, why, 11.0, DIM, 17.5);
            let by = BODY_Y + BODY_H - 50.0;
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
            "来源：推导 · 自编示例",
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
                .show("已进入「改这一条」：细则 v2 第 3 点「列出动量守恒式」· 修改留痕（演示）");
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
        kit::panel_dense(&p, c.rect(COL3_X, BODY_Y, COL3_W, BODY_H), 15.0);
        let ix = COL3_X + 14.0;
        let iw = COL3_W - 28.0;
        kit::section(
            &p,
            c,
            ix,
            BODY_Y + 24.0,
            iw,
            "批阅笺",
            "可隐藏总分 · 自编示例",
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
