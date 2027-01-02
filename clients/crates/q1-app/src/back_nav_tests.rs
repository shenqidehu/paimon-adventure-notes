//! 回归测试：模拟「首页 → 点万卷库 → 系统返回 → 首页」，检查星图视图状态不被导航改动。

use eframe::egui::{self, Event, Modifiers, PointerButton, pos2, vec2};

use crate::canvas::Canvas;
use crate::pages;
use crate::state::{AppState, Screen};

fn frame(ctx: &egui::Context, st: &mut AppState, events: Vec<Event>) {
    let screen = egui::Rect::from_min_size(pos2(0.0, 0.0), vec2(390.0, 844.0));
    let raw = egui::RawInput {
        screen_rect: Some(screen),
        events,
        ..Default::default()
    };
    let mut out = ctx.run_ui(raw, |ui| {
        let c = Canvas::new(ui.max_rect());
        pages::draw(ui, &c, st);
    });
    out.textures_delta.clear();
}

#[test]
fn probe_back_to_home_keeps_starmap_view() {
    let ctx = egui::Context::default();
    let mut st = AppState::new();
    assert_eq!(st.screen, Screen::Home);
    frame(&ctx, &mut st, vec![]);
    frame(&ctx, &mut st, vec![]);
    let pan0 = st.map_view.pan;
    let zoom0 = st.map_view.zoom;
    let sel0 = st.map_view.selected;
    eprintln!("PROBE home: pan={pan0:?} zoom={zoom0} sel={sel0:?}");

    // 点击「万卷库」tab：逻辑 (117, 813) → 窗口 (117, 813)（390×844 窗口 scale=1）。
    let pos = pos2(117.0, 813.0);
    frame(&ctx, &mut st, vec![Event::PointerMoved(pos)]);
    frame(
        &ctx,
        &mut st,
        vec![
            Event::PointerMoved(pos),
            Event::PointerButton {
                pos,
                button: PointerButton::Primary,
                pressed: true,
                modifiers: Modifiers::NONE,
            },
        ],
    );
    frame(
        &ctx,
        &mut st,
        vec![
            Event::PointerMoved(pos),
            Event::PointerButton {
                pos,
                button: PointerButton::Primary,
                pressed: false,
                modifiers: Modifiers::NONE,
            },
        ],
    );
    eprintln!(
        "PROBE after tap: screen={:?} pan={:?} zoom={} sel={:?}",
        st.screen, st.map_view.pan, st.map_view.zoom, st.map_view.selected
    );
    assert_eq!(st.screen, Screen::Library, "点击万卷库 tab 应进入 Library");

    // 系统返回键（真机路径：Q1App::ui 检测 BrowserBack 后调用 state.system_back()）。
    let act = st.system_back();
    eprintln!("PROBE system_back -> {act:?}");
    frame(&ctx, &mut st, vec![]);
    eprintln!(
        "PROBE after back: screen={:?} pan={:?} zoom={} sel={:?} history={}",
        st.screen,
        st.map_view.pan,
        st.map_view.zoom,
        st.map_view.selected,
        st.history_len()
    );
    assert_eq!(st.screen, Screen::Home);
    assert_eq!(st.map_view.pan, pan0, "返回后 pan 不应改变");
    assert!(
        (st.map_view.zoom - zoom0).abs() < 1e-6,
        "返回后 zoom 不应改变"
    );
    assert_eq!(st.map_view.selected, sel0, "返回后选中不应改变");
}
