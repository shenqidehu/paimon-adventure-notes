//! 平台钩子：Android 壳（`q1-android`）在启动时注册每帧 IME 泵；桌面与测试为空操作。
//!
//! 背景：winit 0.30 Android 后端不产生 `WindowEvent::Ime`，系统输入法提交的文本进不了 egui。
//! Android 壳用 JNI `EditText` 输入代理（`android/src/ime_bridge.rs`）捕获文本，并在 Q1App 每帧
//! 开头把增量注入 egui。q1-app 不依赖 android 容器，只暴露一个函数指针槽位。

use std::sync::OnceLock;

type ImePump = Box<dyn Fn(&egui::Context) + Send + Sync>;

static IME_PUMP: OnceLock<ImePump> = OnceLock::new();

/// 注册每帧 IME 泵（仅 Android 壳调用；进程内只生效一次，重复注册忽略）。
pub fn set_ime_pump(pump: impl Fn(&egui::Context) + Send + Sync + 'static) {
    let _ = IME_PUMP.set(Box::new(pump));
}

/// 每帧在 `Q1App::ui` 开头调用：若已注册则执行（Android 上把系统 IME 的文本增量注入 egui）。
pub fn pump_ime(ctx: &egui::Context) {
    if let Some(pump) = IME_PUMP.get() {
        pump(ctx);
    }
}

/// 是否已注册 IME 泵（测试 / 诊断用）。
pub fn has_ime_pump() -> bool {
    IME_PUMP.get().is_some()
}

/// 把输入代理的文本变化（`old` → `new`）转成 egui 事件序列（Android 中文输入桥的核心算法）。
///
/// - 先求公共前缀（按 Unicode 标量）；旧文本前缀之后的部分用 `Key::Backspace` 逐字删除；
/// - 新文本前缀之后的部分作为 `Event::Text` 插入；其中的 `\n` 转成 `Key::Enter`
///   （单行输入框会提交 / 失焦，多行输入框插入换行），`\r` 忽略。
///
/// 该算法同时覆盖：追加、退格、输入法组词（拼音串 → 汉字替换）、全选替换等「末尾差异」场景。
pub fn text_delta_events(old: &str, new: &str) -> Vec<egui::Event> {
    let old_chars: Vec<char> = old.chars().collect();
    let new_chars: Vec<char> = new.chars().collect();
    let mut prefix = 0usize;
    while prefix < old_chars.len()
        && prefix < new_chars.len()
        && old_chars[prefix] == new_chars[prefix]
    {
        prefix += 1;
    }
    let mut events = Vec::new();
    for _ in prefix..old_chars.len() {
        events.push(egui::Event::Key {
            key: egui::Key::Backspace,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers: egui::Modifiers::NONE,
        });
    }
    let mut buf = String::new();
    for ch in &new_chars[prefix..] {
        match ch {
            '\n' => {
                if !buf.is_empty() {
                    events.push(egui::Event::Text(std::mem::take(&mut buf)));
                }
                events.push(egui::Event::Key {
                    key: egui::Key::Enter,
                    physical_key: None,
                    pressed: true,
                    repeat: false,
                    modifiers: egui::Modifiers::NONE,
                });
            }
            '\r' => {}
            c => buf.push(*c),
        }
    }
    if !buf.is_empty() {
        events.push(egui::Event::Text(buf));
    }
    events
}

#[cfg(test)]
mod tests {
    use super::*;

    fn texts(events: &[egui::Event]) -> Vec<&str> {
        events
            .iter()
            .filter_map(|e| match e {
                egui::Event::Text(t) => Some(t.as_str()),
                _ => None,
            })
            .collect()
    }

    fn keys(events: &[egui::Event]) -> Vec<egui::Key> {
        events
            .iter()
            .filter_map(|e| match e {
                egui::Event::Key {
                    key, pressed: true, ..
                } => Some(*key),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn delta_appends_plain_text() {
        let ev = text_delta_events("", "你好 world");
        assert_eq!(texts(&ev), vec!["你好 world"]);
        assert!(keys(&ev).is_empty());
        // 追加：只发新增部分。
        let ev = text_delta_events("你好", "你好 world");
        assert_eq!(texts(&ev), vec![" world"]);
        assert!(keys(&ev).is_empty());
    }

    #[test]
    fn delta_backspace_deletes_suffix() {
        let ev = text_delta_events("你好 world", "你好");
        assert!(texts(&ev).is_empty());
        assert_eq!(keys(&ev), vec![egui::Key::Backspace; 6]);
        // 删一个字。
        let ev = text_delta_events("你好", "你");
        assert_eq!(keys(&ev), vec![egui::Key::Backspace]);
    }

    #[test]
    fn delta_ime_composition_replaces_pinyin_with_hanzi() {
        // 输入法组词：拼音串 "ni'hao"（6 字）→ 选词后 "你好"（2 字）。
        let ev = text_delta_events("ni'hao", "你好");
        assert_eq!(keys(&ev), vec![egui::Key::Backspace; 6]);
        assert_eq!(texts(&ev), vec!["你好"]);
        // 组词过程中逐字增加拼音：纯追加，无退格。
        let ev = text_delta_events("ni", "ni'h");
        assert!(keys(&ev).is_empty());
        assert_eq!(texts(&ev), vec!["'h"]);
        // 取消组词（清空）：全部退格。
        let ev = text_delta_events("ni'hao", "");
        assert_eq!(keys(&ev), vec![egui::Key::Backspace; 6]);
        assert!(texts(&ev).is_empty());
    }

    #[test]
    fn delta_newline_becomes_enter_key() {
        let ev = text_delta_events("", "第一行\n第二行\n");
        assert_eq!(texts(&ev), vec!["第一行", "第二行"]);
        assert_eq!(keys(&ev), vec![egui::Key::Enter, egui::Key::Enter]);
        // \r\n 只算一次回车。
        let ev = text_delta_events("", "a\r\nb");
        assert_eq!(texts(&ev), vec!["a", "b"]);
        assert_eq!(keys(&ev), vec![egui::Key::Enter]);
    }

    #[test]
    fn delta_changing_prefix_rewrites_from_first_difference() {
        // 公共前缀 "ab"，其后 "X" → "Y"：退格 1 次再插入 "Y"。
        let ev = text_delta_events("abX", "abY");
        assert_eq!(keys(&ev), vec![egui::Key::Backspace]);
        assert_eq!(texts(&ev), vec!["Y"]);
        // 无公共前缀：整段替换。
        let ev = text_delta_events("abc", "xyz");
        assert_eq!(keys(&ev), vec![egui::Key::Backspace; 3]);
        assert_eq!(texts(&ev), vec!["xyz"]);
        // 相同文本：无事件。
        assert!(text_delta_events("same", "same").is_empty());
    }

    #[test]
    fn delta_events_actually_edit_an_egui_text_edit() {
        // 用 egui 真实跑两帧：第一帧让 TextEdit 获得焦点，第二帧注入增量事件，验证文本变成中文。
        let ctx = egui::Context::default();
        let mut text = String::new();
        let raw = egui::RawInput {
            screen_rect: Some(egui::Rect::from_min_size(
                egui::Pos2::ZERO,
                egui::vec2(390.0, 300.0),
            )),
            ..Default::default()
        };
        // 第 1 帧：聚焦。
        let mut out = ctx.run_ui(raw.clone(), |ui| {
            let resp = ui.add(egui::TextEdit::singleline(&mut text));
            resp.request_focus();
        });
        out.textures_delta.clear();
        // 第 2 帧：把「注入的增量事件」作为输入，TextEdit 应写入中文。
        let events = text_delta_events("", "动量守恒");
        let mut raw2 = raw.clone();
        raw2.events = events.clone();
        let mut out = ctx.run_ui(raw2, |ui| {
            ui.add(egui::TextEdit::singleline(&mut text));
        });
        out.textures_delta.clear();
        assert_eq!(text, "动量守恒", "注入的 Event::Text 应写入聚焦的 TextEdit");

        // 第 3 帧：再追加英文 + 退格：先注入 " abc"，验证追加；再注入两次退格。
        let mut raw3 = raw.clone();
        raw3.events = text_delta_events("动量守恒", "动量守恒 abc");
        let mut out = ctx.run_ui(raw3, |ui| {
            ui.add(egui::TextEdit::singleline(&mut text));
        });
        out.textures_delta.clear();
        assert_eq!(text, "动量守恒 abc");
        let mut raw4 = raw.clone();
        raw4.events = text_delta_events("动量守恒 abc", "动量守恒 a");
        let mut out = ctx.run_ui(raw4, |ui| {
            ui.add(egui::TextEdit::singleline(&mut text));
        });
        out.textures_delta.clear();
        assert_eq!(text, "动量守恒 a", "退格事件应删掉末尾字符");
    }
}
