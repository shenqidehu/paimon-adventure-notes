//! Android 中文输入桥（JNI `EditText` 输入代理）。
//!
//! 背景：winit 0.30.13 的 Android 后端不产生 `WindowEvent::Ime`（NativeActivity 下系统输入法
//! 提交的文本没有进入 winit / egui 的链路），导致软键盘弹出的文字（中文、英文、数字）都进不了
//! `egui::TextEdit`。这里在 Android 壳内用 JNI 建一个**不可见、可获焦**的 `android.widget.EditText`
//! 作为输入代理：
//!
//! 1. `install(app)`：保存 `AndroidApp`；在 Java 主线程（`AndroidApp::run_on_java_main_thread`）
//!    创建 `EditText`（1×1 px、`setAlpha(0.0)`、可获焦），`Activity.addContentView` 挂到内容视图顶层；
//!    把每帧回调 [`pump`] 注册进 `q1_app::platform::set_ime_pump`。
//! 2. `pump(ctx)`（由 `Q1App` 每帧开头调用）：
//!    - `ctx.output(|o| o.ime.is_some())` 为真（有 `TextEdit` 聚焦）时：首次聚焦或用户点击输入框时
//!      `requestFocus()` + `InputMethodManager.showSoftInput(editText, 0)` 弹出软键盘；每帧读取
//!      `EditText.getText().toString()`，与上次文本比较得到增量，转成 `egui::Event::Text` /
//!      `Key::Backspace` / `Key::Enter` 注入本帧 `Context::input_mut(|i| i.events.extend(...))`。
//!    - 失去焦点（`ime` 变回 None）时：主线程清空 `EditText` 并 `hide_soft_input`。
//! 3. 增量算法在 `q1_app::platform::text_delta_events`（纯函数，host 单测）。
//!
//! 已知边界（最小可用闭环）：
//! - 采用「逐段增量」映射：输入法组词过程中的预编辑文本（拼音串）也会先注入 egui 并在选词后
//!   以退格 + 新文本替换（egui 无预编辑下划线，短暂可见拼音属于可接受现象）。
//! - `EditText` 与 egui 字段不做全文双向同步：它只是追加 / 退格的增量源；程序改动 egui 字段内容
//!   （清空、预填）不回写 `EditText`，但增量以「EditText 自身前后差异」计算，因此仍自洽。
//! - 长度按 Unicode 标量（char）计算退格次数；emoji 组合序列等极端输入可能与 egui 的按字素删除
//!   略有偏差。
//! - 真机验证步骤见 `android/README.md` 的「中文输入（IME 桥）」一节。

#[cfg(not(target_os = "android"))]
mod unavailable {
    /// 非 Android 目标：无操作（真正的桥只在 Android 壳里编译）。
    pub fn install() {}
}

#[cfg(not(target_os = "android"))]
pub use unavailable::install;

#[cfg(target_os = "android")]
mod bridge_impl {
    use std::sync::{Mutex, OnceLock};

    use jni::objects::{JObject, JString};
    use jni::sys::jobject;
    use jni::{Env, JValue, JavaVM, jni_sig, jni_str};
    use winit::platform::android::activity::AndroidApp;

    /// 进程内的 `AndroidApp` 句柄（`install` 时保存；供每帧 `pump` 使用）。
    static APP: OnceLock<AndroidApp> = OnceLock::new();

    /// 输入桥状态（只在 UI 线程读写；加锁保护 AndroidApp 回调线程的首次赋值）。
    #[derive(Default)]
    struct Bridge {
        /// `EditText` 的 JNI **全局引用**（裸指针以 `usize` 保存；进程生命周期内不删除）。
        edit: Option<usize>,
        /// 上次从 `EditText` 读到的文本（用于计算增量）。
        last_text: String,
        /// 上一帧 egui 是否在请求 IME（`output.ime.is_some()`）。
        was_wanted: bool,
        /// 初始化失败只记一次日志。
        warned: bool,
    }

    static BRIDGE: OnceLock<Mutex<Bridge>> = OnceLock::new();

    fn bridge() -> &'static Mutex<Bridge> {
        BRIDGE.get_or_init(|| Mutex::new(Bridge::default()))
    }

    fn lock_bridge() -> std::sync::MutexGuard<'static, Bridge> {
        match bridge().lock() {
            Ok(g) => g,
            Err(poisoned) => poisoned.into_inner(),
        }
    }

    /// 安装 Android 输入桥：保存 `AndroidApp`、注册每帧泵、在 Java 主线程创建 `EditText`。
    pub fn install(app: AndroidApp) {
        let _ = APP.set(app.clone());
        q1_app::platform::set_ime_pump(pump);
        let app_main = app.clone();
        app.run_on_java_main_thread(Box::new(move || {
            let vm = unsafe { JavaVM::from_raw(app_main.vm_as_ptr() as *mut jni::sys::JavaVM) };
            let res = vm.attach_current_thread(|env| -> jni::errors::Result<()> {
                // SAFETY: 在 Java 主线程；activity 指针在 app 存活期内有效。
                let raw = unsafe { create_edit_text(env, &app_main)? };
                lock_bridge().edit = Some(raw);
                Ok(())
            });
            match res {
                Ok(()) => log::info!("q1-android: IME bridge ready (JNI EditText proxy created)"),
                Err(err) => log::error!("q1-android: IME bridge init failed: {err:?}"),
            }
        }));
    }

    /// 在 Java 主线程创建透明 `EditText` 并 `addContentView` 挂到 Activity 顶层。
    ///
    /// 返回 `EditText` 的 JNI 全局引用（`jobject` 以 `usize` 形式返回）。
    ///
    /// # Safety
    /// 调用方需在 Java 主线程且 `app` 仍有效。
    unsafe fn create_edit_text(env: &mut Env<'_>, app: &AndroidApp) -> jni::errors::Result<usize> {
        // Activity 本身即 Context（NativeActivity extends Activity）。
        let activity = unsafe { JObject::from_raw(env, app.activity_as_ptr() as jobject) };
        // EditText edit = new EditText(activity);
        let edit = env.new_object(
            jni_str!("android/widget/EditText"),
            jni_sig!("(Landroid/content/Context;)V"),
            &[JValue::Object(&activity)],
        )?;
        // 透明但保持 VISIBLE（可获焦、可接收输入法提交）；文本由 egui 自绘。
        env.call_method(
            &edit,
            jni_str!("setAlpha"),
            jni_sig!("(F)V"),
            &[JValue::Float(0.0)],
        )?;
        env.call_method(
            &edit,
            jni_str!("setBackgroundColor"),
            jni_sig!("(I)V"),
            &[JValue::Int(0)],
        )?;
        env.call_method(
            &edit,
            jni_str!("setFocusable"),
            jni_sig!("(Z)V"),
            &[JValue::Bool(jni::sys::JNI_TRUE)],
        )?;
        env.call_method(
            &edit,
            jni_str!("setFocusableInTouchMode"),
            jni_sig!("(Z)V"),
            &[JValue::Bool(jni::sys::JNI_TRUE)],
        )?;
        // 1×1 px 的 LayoutParams：加到内容视图顶层，位于左上角，不影响 egui 的绘制与触摸。
        let lp = env.new_object(
            jni_str!("android/view/ViewGroup$LayoutParams"),
            jni_sig!("(II)V"),
            &[JValue::Int(1), JValue::Int(1)],
        )?;
        env.call_method(
            &activity,
            jni_str!("addContentView"),
            jni_sig!("(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V"),
            &[JValue::Object(&edit), JValue::Object(&lp)],
        )?;
        // 全局引用：跨线程 / 跨帧长期持有（进程内不释放；避免 Drop 删除后悬空）。
        let global = env.new_global_ref(&edit)?;
        Ok(global.into_raw() as usize)
    }

    /// 读取 `EditText` 当前文本（只读 getter；在 Rust UI 线程 attach 后读取，不修改 View 状态）。
    fn read_text(app: &AndroidApp, edit_raw: usize) -> Option<String> {
        let vm = unsafe { JavaVM::from_raw(app.vm_as_ptr() as *mut jni::sys::JavaVM) };
        vm.attach_current_thread(|env| -> jni::errors::Result<Option<String>> {
            // SAFETY: edit_raw 是本桥持有的 JNI 全局引用（进程内有效）。
            let edit = unsafe { JObject::from_raw(env, edit_raw as jobject) };
            let editable = env.call_method(
                &edit,
                jni_str!("getText"),
                jni_sig!("()Landroid/text/Editable;"),
                &[],
            )?;
            let jni::JValueOwned::Object(editable) = editable else {
                return Ok(None);
            };
            let s = env.call_method(
                &editable,
                jni_str!("toString"),
                jni_sig!("()Ljava/lang/String;"),
                &[],
            )?;
            let jni::JValueOwned::Object(s) = s else {
                return Ok(None);
            };
            // SAFETY: s 是 java.lang.String 的本地引用，借用至多到本闭包结束。
            let jstr = unsafe { JString::from_raw(env, s.as_raw()) };
            Ok(Some(jstr.try_to_string(env)?))
        })
        .ok()
        .flatten()
    }

    /// 请求软键盘并让代理 `EditText` 获焦（Java 主线程）。
    fn request_show(app: &AndroidApp, edit_raw: usize) {
        let app2 = app.clone();
        app.run_on_java_main_thread(Box::new(move || {
            let vm = unsafe { JavaVM::from_raw(app2.vm_as_ptr() as *mut jni::sys::JavaVM) };
            let res = vm.attach_current_thread(|env| -> jni::errors::Result<()> {
                let activity = unsafe { JObject::from_raw(env, app2.activity_as_ptr() as jobject) };
                let edit = unsafe { JObject::from_raw(env, edit_raw as jobject) };
                let _ = env.call_method(&edit, jni_str!("requestFocus"), jni_sig!("()Z"), &[])?;
                // InputMethodManager imm = (InputMethodManager) activity.getSystemService("input_method");
                let ims = env.new_string("input_method")?;
                let imm = env.call_method(
                    &activity,
                    jni_str!("getSystemService"),
                    jni_sig!("(Ljava/lang/String;)Ljava/lang/Object;"),
                    &[JValue::Object(ims.as_ref())],
                )?;
                if let jni::JValueOwned::Object(imm) = imm {
                    // imm.showSoftInput(edit, 0);
                    let _ = env.call_method(
                        &imm,
                        jni_str!("showSoftInput"),
                        jni_sig!("(Landroid/view/View;I)Z"),
                        &[JValue::Object(&edit), JValue::Int(0)],
                    )?;
                }
                Ok(())
            });
            if let Err(err) = res {
                log::warn!("q1-android: showSoftInput failed: {err:?}");
            }
        }));
    }

    /// 失焦：清空代理 `EditText` 的文本并收起软键盘（Java 主线程）。
    fn clear_and_hide(app: &AndroidApp, edit_raw: usize) {
        let app2 = app.clone();
        app.run_on_java_main_thread(Box::new(move || {
            let vm = unsafe { JavaVM::from_raw(app2.vm_as_ptr() as *mut jni::sys::JavaVM) };
            let res = vm.attach_current_thread(|env| -> jni::errors::Result<()> {
                let edit = unsafe { JObject::from_raw(env, edit_raw as jobject) };
                let empty = env.new_string("")?;
                let _ = env.call_method(
                    &edit,
                    jni_str!("setText"),
                    jni_sig!("(Ljava/lang/CharSequence;)V"),
                    &[JValue::Object(empty.as_ref())],
                )?;
                Ok(())
            });
            if let Err(err) = res {
                log::warn!("q1-android: clear EditText failed: {err:?}");
            }
            // HIDE_IMPLICIT_ONLY = 0 的完全收起由 NativeActivity 侧处理（hide_soft_input(false)）。
            app2.hide_soft_input(false);
        }));
    }

    /// 每帧调用（由 `q1_app::Q1App::ui` 开头的 IME 泵触发）。
    ///
    /// - `TextEdit` 聚焦（`egui::PlatformOutput::ime` 为 Some）：弹键盘（首次聚焦 / 再点击输入框时），
    ///   读取 `EditText` 文本并把增量转成 egui 事件注入本帧。
    /// - 失焦：清空 `EditText`、收键盘。
    pub fn pump(ctx: &egui::Context) {
        let Some(app) = APP.get() else {
            return;
        };
        let wanted = ctx.output(|o| o.ime.is_some());
        let edit_raw = {
            let mut b = lock_bridge();
            let Some(edit_raw) = b.edit else {
                if !b.warned {
                    b.warned = true;
                    log::info!("q1-android: IME pump waiting for EditText proxy init");
                }
                return;
            };
            if !wanted {
                if b.was_wanted {
                    b.was_wanted = false;
                    b.last_text.clear();
                    drop(b);
                    clear_and_hide(app, edit_raw);
                }
                return;
            }
            let first = !b.was_wanted;
            b.was_wanted = true;
            if first {
                // 新一次输入会话：代理 EditText 在失焦时已清空，以空串为增量基线。
                b.last_text.clear();
            }
            // 用户点击（含软键盘收起后再次点输入框）：重新请求焦点并弹键盘。
            let tapped = ctx.input(|i| {
                i.events.iter().any(|e| {
                    matches!(
                        e,
                        egui::Event::PointerButton { pressed: true, .. }
                            | egui::Event::Touch {
                                phase: egui::TouchPhase::Start,
                                ..
                            }
                    )
                })
            });
            if first || tapped {
                drop(b);
                request_show(app, edit_raw);
                // 本帧只负责弹键盘；下一帧开始读取文本增量。
                return;
            }
            edit_raw
        };
        let Some(text) = read_text(app, edit_raw) else {
            return;
        };
        let mut b = lock_bridge();
        if text == b.last_text {
            return;
        }
        let events = q1_app::platform::text_delta_events(&b.last_text, &text);
        b.last_text = text;
        drop(b);
        if !events.is_empty() {
            ctx.input_mut(|i| i.events.extend(events));
        }
    }
}

#[cfg(target_os = "android")]
pub use bridge_impl::{install, pump};
