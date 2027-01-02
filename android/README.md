# android/ — Android 客户端（Rust 原生 + egui/eframe，无 Java / 无 Web）

- **状态（2027-01-01 晚，v0.1 发布）**：用户批准 P1/P2 效果图 → 手机端 **P1/P2 九页全部实现**：M-10 星卡翻卡、M-11 热身小练、M-12 万卷库题型卡、M-13 卷轴工坊选题单只读、M-14 回响四阶链、M-15 我的行囊、M-16 拍试卷→新星点候选、M-17 手机拍照录入、M-18 待审精简决定卡（新 `pages/{starcard,warmup,library,echo_chain,sheet,bag,extract,ingest,review}.rs`；真实接口优先 + 离线演示/概念扩展口径见 RELEASE-NOTES §5.9；`Q1_SCREEN` 新值与预设见 `docs/releases/RELEASE-NOTES-v0.1-preview.md` §3.2）。`q1-app` 测试 49→**95 passed**、`q1-core` 75→**76**；`mobile_preview` 逐页截图目视（本地临时）。**v0.1 预览版 APK**：`q1-android-0.1.0-preview.20270101-release.apk` **14,598,972 B**（SHA-256 `a3ba5bb3a60ee3bb1931edc4cf6ff747380c0d24334e1c24c825b6a55feb36ab`；Verifies v2/v3、`APK contents OK: 11 entries, no classes.dex`、zipalign OK）；已作为 `dist/paimon-adventure-notes-0.1.0-preview.20270101-android-arm64.apk` 发布附件。真机仍未验证（无设备）。
- **状态（2027-01-01 S3 收口）**：M-04～M-09 真实接口闭环完成（`s3-mobile-wire`）：M-04 问派蒙接本地 OpenAI 兼容接口（浮层内配置地址/模型/Key，仅内存、Key 掩码、Debug 脱敏、清空=未配置；出网提示；上下文独立 user 消息；真实回复打字机/失败脱敏+重试/演示降级；`Q1_AI_BASE_URL/Q1_AI_MODEL/Q1_AI_KEY` 验收变量）；M-05～M-07 真实批阅（文本录入自编答卷 → `POST /grading/sessions` → 逐点判分 `point_id` → finalize → 写回回响；无 rubric 降级）；M-08 真实练习（warmup 5 题，不足自动降级演示并提示）；M-09 沙漏小结关联练习；笔记改/删；回响占位页「推进一阶」；`apply_remote_data` 空 nodes 清回演示；抽屉回响数用 `summary.total`；新 `pages/paimon.rs`、`ai.rs`、`test_support.rs`；q1-app **49 tests**、q1-core **75 tests**。**v0.1 预览候选 APK**：`android/build/q1-android-0.1.0-preview.20270101-release.apk` **14,078,780 B**（SHA-256 `c02cfb1b9451855514b57fee7aee1441080193f5d656e17dbc2366e00beaaef3`；`Verifies` v2/v3、`APK contents OK: 11 entries, no classes.dex`、zipalign OK；badging versionName `0.1.0-preview.20270101` / versionCode `20270101` / 5 个 `application-icon-*` → mipmap / native-code arm64-v8a）；已复制到 `dist/paimon-adventure-notes-0.1.0-preview.20270101-android-arm64.apk`（gitignored）。**真机安装/启动/GLES/真机字体仍未验证**（`adb devices` 无设备）；P1/P2 生产 UI 按 UI gate 待用户审批 `docs/design/ui-p12/` 后实现（当前占位页 + 真实列表）。
- **状态（2027-01-01，S3-B 进展：P0 生产 UI + 真实服务端 API 接线 + 启动图标）**：`q1-ui`（设计系统/动效/组件/星图/星空）+ `q1-app`（M-01～M-09 P0 生产 UI、Q6 未出图状态、设置页「服务端连接/演示开关」）已完成；`remote.rs` 后台线程接真实服务端 API（登录/注册/刷新/断开、真实星图、知识总结卡、笔记按节点过滤与写入、回响待重做、新题型摘要；离线回演示数据）；`AndroidManifest.xml` 的 `<application>` 增 `android:icon`/`android:roundIcon="@mipmap/ic_launcher"`，`android/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png`（48/72/96/144/192；主图标 cel-shading-curious，见 `assets/icons/README.md`），`build.py` 有 `res/` 时先 `aapt2 compile --dir res -o build/res-<profile>.zip` 再随 `aapt2 link` 带入，APK 白名单允许 `res/`。最新 release APK **13,710,140 B**（SHA-256 `e1361144…`，`APK contents OK: 11 entries, no classes.dex`、`Verifies`、zipalign OK；`aapt2 dump badging` 五个 `application-icon-*` 指向 `res/mipmap-*-v4/ic_launcher.png`）。**真机安装/启动/GLES 仍未验证**（本机 `adb devices` 无设备）；M-05～M-09 批阅/练习仍为演示数据（M-04 问派蒙未接本地 API）。以下为 2026-12-31 首轮基座记录（APK 条目数已由 6 增为 11）。
- **技术栈（2026-12-31 用户指示）**：客户端改 **Rust 自研**——不用 Java 环境（无 Kotlin / Jetpack Compose / XML 布局 / Gradle / JDK / Android Studio），前端不用 Web（无 WebView / HTML / CSS / JS）。绘制底层 `eframe`/`egui` 0.38（`glow` = OpenGL ES，`android-native-activity`）；共享层 `clients/crates/q1-core`、`q1-ui`、`q1-app`。
- **UI 审批 gate（规范 07）**：P0 效果图 2026-12-31 已获用户批准；本目录与 `q1-app` 已落地 P0 生产 UI（M-01～M-09、Q6 未出图状态与设置页），P1/P2（M-10 起）仍按 gate 先出效果图后实现。

## 1. 当前实现（基座，文件清单）

| 文件 | 内容 |
| --- | --- |
| `src/lib.rs` | `android_main(app: AndroidApp)` 入口（由 android-activity 的 NativeActivity 胶水调用）。初始化 `android_logger`（tag `q1-android`；debug 构建 `Debug`、release 构建 `Info`）；安装 panic 日志钩子（panic 文案 `q1-android: panic: ...` 进 logcat 后仍链式调用默认 hook）；以 `NativeOptions { android_app: Some(app), renderer: Renderer::Glow, .. }` 调用 `eframe::run_native(q1_app::app_title(), options, Q1App::new)`；成功退出 `info!`，启动失败 `error!`。host 目标下可编译/测试的只有 `LOG_TAG` 与 `max_log_level(bool)` 两个小项 + 2 个单测；**不写 UI**。 |
| `Cargo.toml` | `q1-android`，`crate-type = ["cdylib"]`，产物 `libq1_android.so`（`lib` 名 = 包名 `q1_android`，对应 Manifest `android.app.lib_name=q1_android`）。`log` 为普通依赖；`q1-app`、`eframe`、`winit`、`android_logger` 放在 `[target.'cfg(target_os = "android")'.dependencies]`（host 上不把整棵 eframe/q1-app 依赖树带进来）。eframe/winit 的 features 由根 `Cargo.toml` 的 `workspace.dependencies` 统一给出：`eframe` = `default-features=false` + `["default_fonts", "glow", "android-native-activity"]`，`winit` = `["android-native-activity", "rwh_06"]`；**不启用 `accesskit`**（eframe 0.38.1 在 `android-native-activity` 下对 accesskit 直接 `compile_error!`，它只兼容 `android-game-activity` 后端）。已对照 egui 0.38 官方 `hello_android` 示例核对，无需追加依赖。 |
| `AndroidManifest.xml` | `package="com.q1.app"`；`versionCode="1"` / `versionName="0.1.0-dev"`（可被 `build.py --version-code/--version` 覆盖）；`minSdkVersion=26`、`targetSdkVersion=36`；`INTERNET` 权限；`<application>`：`android:icon="@mipmap/ic_launcher"`、`android:roundIcon="@mipmap/ic_launcher"`、`hasCode="false"`、`hardwareAccelerated="true"`、`allowBackup="false"`、`supportsRtl="true"`、`label="派蒙的冒险笔记"`；`<activity android:name="android.app.NativeActivity">`：`exported="true"`、`label="派蒙的冒险笔记"`、`configChanges` = orientation / keyboardHidden / screenSize / screenLayout / uiMode / density / keyboard / navigation / smallestScreenSize（竖线分隔的完整值见清单文件）、`theme="@android:style/Theme.Material.NoActionBar.Fullscreen"`，`<meta-data android:name="android.app.lib_name" android:value="q1_android"/>`，`MAIN`/`LAUNCHER` intent-filter。注释里说明了 `hasCode=false` 与 `lib_name` 的对应关系，以及 Rust reqwest/rustls 走原生 socket、不需要 Java 层的 `usesCleartextTraffic`。 |
| `build.py` | 全链路（无 Java）：`cargo ndk` 编译 →（存在 `android/res/` 时）`aapt2 compile --dir res -o build/res-<profile>.zip` → `aapt2 link`（`--version-name/--version-code/--replace-version`，并带入编译后的资源 zip）→ Python `zipfile` 以 STORED 方式写入 `lib/<abi>/libq1_android.so` → `zipalign -f -P 16 4` → 纯 Rust `apksigner sign --ks`（PKCS#12）→ `apksigner verify --verbose --print-certs` → **APK 内容白名单自检**（只允许 `AndroidManifest.xml`、`resources.arsc`、`res/*`（图标等编译资源）、`META-INF/*`、`lib/<abi>/libq1_android.so`；禁止任何 `.dex`）→ `zipalign -c -P 16 4` → 打印 APK 路径/大小与 SHA-256。`jniLibs/native-profile.json` 记录每个 ABI 的 `.so` 是 debug 还是 release，`--skip-build` 时比对，不一致直接报错退出。默认对 Rust 编译加 `--remap-path-prefix`（`~/.cargo/registry/src` → `cargo-registry`；仓库根 → `q1-workspace`），避免 `.so` 里泄露本机用户名/目录。 |
| `keystore/`（本地、gitignored） | 首次构建自动生成：`q1-preview.key` / `q1-preview.crt`（RSA 2048 自签名，codeSigning）、PKCS#12 `q1-preview.p12`（alias `q1-preview`）、随机密码 `keystore-pass.txt`。**仅本地预览签名，绝不入库**（见 §4）。 |
| 共享层（不在本目录，只读依赖） | `clients/crates/q1-core`（核心/网络/存储；含 S3-D API 方法）、`q1-ui`（设计系统/动效/组件/星图/星空，已实现）、`q1-app`（应用装配；已实现手机端 P0 生产 UI 与真实服务端 API 接线，`APP_TITLE = "Paimon's Adventure Notes"`）。 |

## 2. 工具链（2026-12-31，全部本机已有，无 JDK/Gradle/Kotlin/Node）

- Rust 1.101.0 stable，host `x86_64-pc-windows-gnu`；`aarch64-linux-android` target（`armv7-linux-androideabi`、`x86_64-linux-android`、`i686-linux-android` 也已安装，未在 build.py 默认流程验证）。
- `cargo-ndk` 4.1.2（`~/.cargo/bin`）；winlibs MinGW-w64 gcc/as/dlltool（`~/.local/mingw64/bin`，供 host 构建脚本/链接）；纯 Rust `apksigner` 1.0.2（`~/.cargo/bin`）。
- Android SDK（`ANDROID_HOME` = `C:\Users\kangq\AppData\Local\Android\Sdk`）：build-tools `36.1.0`（`aapt2.exe`、`zipalign.exe`）、platforms `android-36`（`android.jar`）、platform-tools `37.0.4`（`adb`，只用于真机安装/日志）、NDK `28.2.13676358`（r28c）。
- `openssl`（Git for Windows 自带）只在首次生成预览 keystore 时调用。
- `build.py` 的 `cargo_env` 会自己把 `~/.cargo/bin`、`~/.local/mingw64/bin` 前置到 PATH，并设置 `ANDROID_HOME/ANDROID_SDK_ROOT/ANDROID_NDK_HOME/ANDROID_NDK_ROOT`（均为 **Windows 路径**：cargo-ndk / aapt2 不接受 MSYS 的 `/c/...` 形式）。
- **不参与构建**：JDK 17（本机已有，未调用）、Gradle、Kotlin、Android Studio、cmdline-tools、apksigner.jar、Node。

## 3. 构建命令

仓库根，Git Bash：

```bash
export PATH="$HOME/.cargo/bin:$HOME/.local/mingw64/bin:$PATH"

# 1) debug（dev profile，未优化+debuginfo；首次含 Android 依赖编译约 1.5–2.5 分钟，增量约 10–20 秒）
./.venv/Scripts/python.exe android/build.py
#    → android/build/q1-android-0.1.0-dev-debug.apk

# 2) release（optimized；首次约 2–4 分钟，增量约 20 秒–2 分钟）
./.venv/Scripts/python.exe android/build.py --release
#    → android/build/q1-android-0.1.0-dev-release.apk

# 3) 复用已有 .so（不调用 cargo，只做 aapt2/签名/校验；profile 必须与记录一致）
./.venv/Scripts/python.exe android/build.py --skip-build --release

# 4) 预览版命名示例（不覆盖 dev 产物名；versionName/versionCode 实测会被覆盖）
./.venv/Scripts/python.exe android/build.py --release --version 0.1.0-preview --version-code 2
#    → android/build/q1-android-0.1.0-preview-release.apk
```

选项（`python android/build.py --help`）：

| 选项 | 说明 |
| --- | --- |
| `--release` | Rust 使用 release profile（`--release` 传给 cargo）。与 `--skip-build` 一起用时校验记录。 |
| `--abi <abi>` | 可重复；默认 `arm64-v8a`；可选 `arm64-v8a` / `x86_64` / `armeabi-v7a`（后两个本轮未验证）。 |
| `--skip-build` | 复用 `android/build/jniLibs/<abi>/libq1_android.so`；脚本比对 `jniLibs/native-profile.json`，请求的 profile 与已编 `.so` 不一致时报错退出（退出码 1），无记录时仅警告后复用。 |
| `--version <name>` | 覆盖 Manifest 的 `versionName`（默认 `0.1.0-dev`；aapt2 link `--replace-version`）。 |
| `--version-code <n>` | 覆盖 `versionCode`（默认 1；aapt2 link `--replace-version`）。 |
| `--sdk <path>` | 指定 Android SDK 根（默认读 `ANDROID_HOME`/`ANDROID_SDK_ROOT`/`%LOCALAPPDATA%\Android\Sdk`）。 |
| `--keystore <p12>` / `--ks-pass <pw>` / `--key-alias <alias>` | 指定已有 PKCS#12 keystore、密码、alias；密码建议用环境变量而不是命令行。 |

环境变量：`Q1_ANDROID_KEYSTORE`、`Q1_ANDROID_KEYSTORE_PASS`、`Q1_ANDROID_KEY_ALIAS`、`Q1_ANDROID_NO_REMAP=1`（关闭路径重映射，保留原始路径，便于调试）。

说明：

- **同一时间只有一个 `jniLibs/<abi>/libq1_android.so`**：最近一次完整构建的 profile 覆盖上一个（debug/release 共用该路径）。`--skip-build` 靠记录文件防呆；要切回另一个 profile 必须去掉 `--skip-build` 重新编。
- 中间文件 `android/build/unsigned-<profile>.apk`、`aligned-<profile>.apk`、`jniLibs/`、`logs/` 全在 gitignored 的 `android/build/` 下；`android/keystore/` 也被 `.gitignore` 忽略（`.gitignore` 第 31、39 行，`git check-ignore -v` 已核对）。
- 路径重映射默认开启：`release .so` 中 `kangq` / `deepseekproject` 字符串由 remap 前的 250+1 处降为 **0** 处（`cargo-registry` 250 处、`q1-workspace` 1 处）。代价：带 `RUSTFLAGS` 的编译缓存与不带的不同，首次全量重编约 1.5–2 分钟；`Q1_ANDROID_NO_REMAP=1` 可关闭。
- 并发构建注意：`build.py` 使用 workspace 共享的 `target/`，与其它 `cargo` 进程会互相等锁；`unsigned-<profile>`/`aligned-<profile>` 已按 profile 分名，避免 debug 与 release 互相覆盖。

## 4. 产物与校验（2026-12-31 实测快照）

构建时间 12:18（+08:00）；共享层 `q1-core`/`q1-app` 仍在由其它 Agent 扩充，数值会随后续代码变化，以下为当时的真实输出。

| 产物 | 路径 | 大小 | SHA-256 |
| --- | --- | --- | --- |
| debug APK | `android/build/q1-android-0.1.0-dev-debug.apk` | 167,580,070 字节（≈159.8 MiB） | `0317122bf3c60b21619da11a49311fb97cfa7129e59f6881a639b2638a661b5a` |
| release APK | `android/build/q1-android-0.1.0-dev-release.apk` | 8,442,278 字节（≈8.05 MiB） | `767033673514a75980c4b1aacf59d3b16c7f356f7a35a2fa80dc866ba52b79a5` |
| debug `.so`（打包时） | `android/build/jniLibs/arm64-v8a/libq1_android.so`（当前已是 release 版） | 167,554,488 字节 | — |
| release `.so`（打包时，当前在 `jniLibs/`） | 同上 | 8,416,744 字节 | — |

> debug APK 比 release 大约 **159.1 MB（约 19.8 倍）**：debug 未优化且带调试信息；release 约 8.4 MB。debug 仅用于本地调试/排障，预览候选应使用 release APK。

校验命令与实测结果：

```bash
APK=android/build/q1-android-0.1.0-dev-release.apk
BT="$HOME/AppData/Local/Android/Sdk/build-tools/36.1.0"
apksigner verify --verbose --print-certs "$APK"
"$BT/aapt2.exe" dump badging "$APK"
"$BT/aapt2.exe" dump xmltree --file AndroidManifest.xml "$APK"
unzip -l "$APK"
"$BT/zipalign.exe" -c -P 16 4 "$APK"; echo "zipalign_rc=$?"
sha256sum "$APK"
```

- **`apksigner verify --verbose --print-certs`**：`Verifies`；`Verified using v1 scheme (JAR signing): false`（minSdk 26 不需要 v1，apksigner 默认按 minSdk 不签 v1）、`v2: true`、`v3: true`、`v3.1: false`、`v4: false`；`Number of signers: 1`；`Signer #1 certificate DN: C=CN, O=Q1, CN=Q1 Preview (q1-preview)`；`key algorithm: RSA`，`key size: 2048`；证书 SHA-256 `09944a79b488b61145b55de8e04f8a2c9c3b3fd5cb614ef9573ecbf262654671`，公钥 SHA-256 `8ff68f9672b263b34d545fa28f4a643f9b00ef1f85b6b07e84c5c938807a8781`（debug 与 release 同一把 key）。
- **`aapt2 dump badging`**（debug 与 release 一致）：`package: name='com.q1.app' versionCode='1' versionName='0.1.0-dev' platformBuildVersionName='16' platformBuildVersionCode='36' compileSdkVersion='36' compileSdkVersionCodename='16'`；`minSdkVersion:'26'`；`targetSdkVersion:'36'`；`uses-permission: name='android.permission.INTERNET'`；`application: label='派蒙的冒险笔记' icon=''`（尚未配图标）；`launchable-activity: name='android.app.NativeActivity' label='派蒙的冒险笔记'`；`native-code: 'arm64-v8a'`。
- **`aapt2 dump xmltree --file AndroidManifest.xml`**：`versionCode=1`、`versionName="0.1.0-dev"`、`minSdkVersion=26`、`targetSdkVersion=36`、`uses-permission="android.permission.INTERNET"`、`application label="派蒙的冒险笔记"`、`hasCode=false`、`allowBackup=false`、`hardwareAccelerated=true`、activity `android.app.NativeActivity`、`exported=true`、`meta-data android.app.lib_name="q1_android"`、`action MAIN` + `category LAUNCHER`、theme `@android:style/Theme.Material.NoActionBar.Fullscreen`。版本覆盖实测：`--skip-build --version 0.1.0-preview --version-code 7` 后 badging 显示 `versionCode='7' versionName='0.1.0-preview'`（之后已删除该测试产物）。
- **`unzip -l`**（release；debug 仅 `.so` 长度不同）：共 6 个条目——`AndroidManifest.xml`(2576)、`resources.arsc`(40)、`lib/arm64-v8a/libq1_android.so`(8,416,744)、`META-INF/Q1-PREVI.SF`(431)、`META-INF/Q1-PREVI.RSA`(1342)、`META-INF/MANIFEST.MF`(304)；**无 `classes.dex`**（`unzip -l | grep -c '\.dex'` = 0），无其它 `.so`/资源/Java 类。`resources.arsc` 是 aapt2 生成的 40 字节空资源表（无自定义资源）。
- **`zipalign -c -P 16 4`**：退出码 0（16 KB 页对齐，满足 Android 15+ 对 16 KB page size 的要求）。
- **ELF / 符号**（`android/build/jniLibs/arm64-v8a/libq1_android.so`，release 版）：`ELF64`、`DYN (Shared object file)`、`Machine: AArch64`；动态符号表导出 `ANativeActivity_onCreate`（`T`）与 `android_main`（`T`）；`DT_NEEDED`：`libdl.so`、`liblog.so`、`libandroid.so`、`libm.so`、`libc.so`（EGL/GLES 由 winit/glutin 运行期加载）。
- **`--skip-build` 防呆**（脚本自动比对）：jniLibs 为 debug 时 `--skip-build --release` → 退出码 1，提示 `was built as 'debug', but this invocation targets 'release'`；jniLibs 为 release 时 `--skip-build --release` → 退出码 0，SHA-256 与完整构建相同（`76703367…`）；jniLibs 为 release 时 `--skip-build`（debug）→ 退出码 1，提示 `was built as 'release', but this invocation targets 'debug'`。
- **测试/静态检查**（host，Windows）：`cargo test -p q1-android` → `2 passed; 0 failed`（`log_level_debug_and_release`、`log_tag_is_stable`）；`cargo fmt --check -p q1-android` → 通过；`cargo clippy -p q1-android --all-targets --no-deps -- -D warnings` → 通过。注意：`cargo clippy --workspace -- -D warnings` 目前会被 `q1-app` 的 `clippy::assertions_on_constants` 阻断（`q1-app` 不在本目录写范围，已作为建议反馈 Lead）。
- **`build.py` 内建自检输出**（每次构建尾部）：`APK contents OK: 6 entries, no classes.dex (...)`、`zipalign check (-c -P 16 4): OK`、`APK: ... (N bytes)`、`SHA-256: ...`。

### 签名材料与发布边界

- 预览签名用本地自签名 key：`android/keystore/q1-preview.p12`（PKCS#12，alias `q1-preview`，RSA 2048，有效期 3650 天，`CN=Q1 Preview (q1-preview), O=Q1, C=CN`），随机密码写在同目录 `keystore-pass.txt`。`android/keystore/` 已 gitignore（`git check-ignore -v` 命中 `.gitignore:39:android/keystore/`），**绝不入库、不进截图、不写进文档**。
- 已知工具限制：`apksigner` 1.0.2 的 `--key/--cert` PEM 模式对本机 OpenSSL 3.5 生成的 PKCS#8/PKCS#1/EC 私钥都报 `Not an RSA, EC, or DSA private key`，所以脚本用 `--ks` PKCS#12。`build.py` 打印签名命令时把 `pass:***` 脱敏。
- 该签名是**非正式预览签名**，APK 只适合侧载/内测；V1 预览发布说明须注明“非正式签名/侧载”。正式发布如需正式 keystore，用 `Q1_ANDROID_KEYSTORE` / `--keystore` 指向仓库外的 PKCS#12 即可，脚本无需改。

## 5. 真机验证（待用户设备；本轮未做）

2026-12-31 只读执行 `adb devices`（Windows 本机 adb，未指向远程手机）：

```
List of devices attached
（空）
```

→ 本机没有连接 Android 设备，**本轮未执行 `adb install` / 启动 / logcat**，界面与运行期行为均未真机验证。有设备后按下面步骤做（仓库根，Git Bash）：

```bash
adb devices                                              # 确认设备已授权
adb install -r android/build/q1-android-0.1.0-dev-release.apk
adb shell am start -n com.q1.app/android.app.NativeActivity
adb logcat -d -t 200 | grep -i q1                        # 或：adb logcat -s q1-android
adb shell pidof com.q1.app                               # 进程存活检查
```

预期 logcat（tag `q1-android`，由 `src/lib.rs` 输出）：

- release：`q1-android: android_main entered (Paimon's Adventure Notes; profile=release; log=Info)`
- debug：`q1-android: android_main entered (Paimon's Adventure Notes; profile=debug; log=Debug)`
- 启动失败：`q1-android: failed to start eframe (glow): <err>`（`log::error!`）
- panic：`q1-android: panic: <info>`，随后仍输出默认 panic 信息

真机冒烟清单（待做）：安装/启动后能看到 `Paimon's Adventure Notes` 深蓝占位窗口与版本占位文字（具体文案以当前 `q1-app` 为准）；横竖屏旋转（`configChanges` 不重建 Activity，egui 应收到 resize）；前后台切换（eframe 0.38 内建 suspend/resume 重建 GL surface）；返回键默认行为；状态栏/导航栏遮挡（Android 15+ 强制 edge-to-edge，见 §6）；触摸/软键盘；GLES 渲染是否正常（检查 logcat 有无 `failed to start eframe (glow)`）。

## 6. 已知限制与 TODO（本轮均未实现；UI 相关项须等审批）

- **UI 审批 gate（规范 07，硬规则）**：生产 UI 必须等 `docs/design/ui-p0/` 经用户明确批准后才可在 `q1-ui`/`q1-app` 实现；当前 `q1-app::Q1App` 是开发占位窗口（深蓝底 + 英文占位文字），本目录无任何页面/样式/设计 token。
- **中文字体**：egui 默认字体不含中文字形，占位窗口只用英文；正式 UI 需内置开源中文字体（如 Noto Sans SC / 思源黑体子集）并评估 APK 体积增量。
- **safe-area / edge-to-edge**：targetSdk 36（Android 15+ 强制 edge-to-edge）；NativeActivity 窗口会延伸到状态栏/导航栏下，需要读取 WindowInsets 并设置 egui 安全区（或先手动 padding）；占位窗口未处理。
- **返回键 / 生命周期**：未拦截返回键（默认由 android-activity/系统处理，预计直接退出 Activity）；前后台 suspend/resume 由 eframe 0.38 内建处理但未真机验证；未启用 eframe persistence（状态保存）；Activity 重建后 `android_main` 会再次进入（logger 用 `init_once`、panic hook 用 `Once` 防重复）。
- **图标/启动图**：Manifest 未设 `android:icon`（badging `icon=''`，系统默认图标）；正式预览前补自适应图标。
- **相机/相册**：未实现系统相机 Intent / 相册选择（后续需 JNI + Activity result 桥接或 Camera2 NDK；先在任务卡中取舍）。
- **软键盘/IME**：未适配/未真机测试 egui 与 Android IME 的交互（winit 0.30 有 IME 支持）。
- **本地存储/凭据**：未接 Android Keystore 加密；后续先按任务卡用应用私有目录 0600 文件方案（`q1-core` 的 `FileTokenStore`/`FileLocalStore`），Keystore 加密经 JNI 另行验证。
- **网络**：`INTERNET` 权限已声明；Rust reqwest/rustls 走原生 socket，不受 Android Java 层 cleartext 政策限制；未在真机测试局域网 HTTP 连接与 TLS。
- **ABI**：默认只构建 `arm64-v8a`；`--abi x86_64` / `--abi armeabi-v7a` 未验证（模拟器/旧机）。
- **无障碍**：不启用 accesskit（与 android-native-activity 不兼容）；无屏幕阅读器支持。
- **体积**：debug APK ≈160 MiB（未优化 + 调试信息），仅本地调试；release ≈8 MiB。Cargo profile 的 strip/LTO 由根 `Cargo.toml` 管理，本目录无权改。
- **签名**：自签名预览 key 仅在本地；非正式发布签名。
- **真机验证**：见 §5，全部待用户真机确认。
- **clippy 全 workspace**：`q1-app` 目前有 1 个 `clippy::assertions_on_constants` 警告（不在本目录写范围，已建议 Lead/负责人处理）。

## 7. 边界与相关文档

- 写范围仅 `android/**`；不改根 `Cargo.toml`、`clients/**`、`desktop/**`、`docs/**`、`server/**`、`shared/**`；不 commit / 不 push；APK 与 `.so` 不入库（gitignore）；APK 内无真实教辅数据/密钥/私有素材（当前只有占位窗口）。
- 相关：[AGENTS.md](../AGENTS.md)、[TASK-S3-01](../docs/plans/TASK-S3-01.md)（S3-01-B）、[STATUS](../docs/plans/STATUS.md)、[规范 07 品牌与发布](../docs/standards/07-brand-and-release.md)、[技术路线图 v1.2](../docs/architecture/tech-roadmap-v1.2.md)。

## 8. 2027-01-01 自检自修：系统返回键 / 中文输入桥 / 本机数据目录

> 以下为 v0.1 预览版实测问题（系统返回无效、无法输入中文）的修复记录；仍**无真机**（`adb devices` 空），真机步骤见 8.4。

### 8.1 系统返回键（q1-app 状态机 + egui 键）

- 根因：winit 0.30.13 `platform_impl/android/keycodes.rs` 把 `Keycode::Back` 映射为 `NamedKey::BrowserBack`；egui-winit 转成 `egui::Key::BrowserBack` 的 `Event::Key`，而 `q1-app` 未处理。
- 修复：`clients/crates/q1-app/src/state.rs`
  - `AppState::system_back() -> BackAction { Overlay, Page, Exit }`：先按顺序关闭浮层/面板/页内子视图（确认弹窗 → 首页星点抽屉 → 待审「看详情」浮层 → 行囊「更多入口」面板 → 题型卡详情 → 切题落图第 2 步 → 题型卡搜索栏），再按 `history: Vec<Screen>`（`goto` 入栈，上限 32）返回上一页；无历史时退回静态上级；首页时返回 `Exit`。
  - `AppState::back()`（页面顶栏「‹」按钮）保持静态层级并同步裁剪历史栈。
  - `clients/crates/q1-app/src/lib.rs` 的 `Q1App::ui`：`ctx.input(|i| i.key_pressed(Key::BrowserBack))` → 若 `ctx.egui_wants_keyboard_input()` 先 `surrender_focus` 收输入焦点（收键盘）；否则 `system_back()`，`Exit` 时 `ctx.send_viewport_cmd(egui::ViewportCommand::Close)`（egui-winit → `ViewportEvent::Close` → eframe 结束事件循环）。
  - logcat（`log` facade 写入 `q1-android`）：`q1-app: back key → Page (screen=Library, history=1)`、`q1-app: back key → Exit (...)`。
- 单测：`state::tests::system_back_closes_overlay_then_walks_history_then_exits`（浮层优先 / 历史栈 / 确认弹窗 / 抽屉 / 子视图 / 静态兜底 / Exit / 按钮与历史同步）。

### 8.2 中文输入（JNI `EditText` 输入代理）

- 根因：winit 0.30.13 Android 后端无 `WindowEvent::Ime`；NativeActivity 下输入法 `InputConnection.commitText` 没有进入 Rust/egui 的链路（android-activity 0.6.2 的 `text_input_state`/`set_text_input_state` 在 NativeActivity 是空实现，只有 GameActivity 才有）。
- 修复：新增 `android/src/ime_bridge.rs`（Android 目标用 `jni` 0.22，与 android-activity 0.6.2 同一版本）：
  - `install(app)`：`OnceLock<AndroidApp>`；`q1_app::platform::set_ime_pump(pump)`；`app.run_on_java_main_thread` 内 `attach_current_thread` 创建 `android.widget.EditText`（`setAlpha(0.0)`、`setBackgroundColor(0)`、`setFocusable(true)`、`setFocusableInTouchMode(true)`），`ViewGroup.LayoutParams(1, 1)` + `activity.addContentView(...)`，`new_global_ref(...).into_raw()` 保存全局引用。
  - `pump(ctx)`（`Q1App::ui` 开头经 `q1_app::platform::pump_ime(ctx)` 每帧调用）：
    - `ctx.output(|o| o.ime.is_some())` 为真（TextEdit 聚焦）时：首次聚焦或本帧有 `PointerButton(pressed)/Touch(Start)` → `run_on_java_main_thread` 里 `edit.requestFocus()` + `activity.getSystemService("input_method")` → `InputMethodManager.showSoftInput(edit, 0)`；
    - 每帧 `attach_current_thread` 读 `edit.getText().toString()`，与上次文本比较（`q1_app::platform::text_delta_events`：公共前缀 → 旧后缀逐字 `Key::Backspace`、新后缀 `Event::Text`，`\n` → `Key::Enter`），`ctx.input_mut(|i| i.events.extend(events))` 注入本帧；
    - 失焦（`ime` 变 None）：`run_on_java_main_thread` 里 `edit.setText("")` + `app.hide_soft_input(false)`，清空基线。
  - 输入期间 `Q1App::ui` 末尾 `ctx.request_repaint_after(50ms)`（系统 IME 提交不会触发 winit 重绘，需要轮询）。
  - 单测（host）：`q1_app::platform::tests`（追加 / 退格 / 输入法组词 "ni'hao"→"你好" / 换行→Enter / 前缀替换），以及 `delta_events_actually_edit_an_egui_text_edit`（用 `egui::Context::run_ui` 两帧：第一帧 `request_focus`，第二帧注入 `text_delta_events("", "动量守恒")`，断言 `TextEdit` 文本变为「动量守恒」；再追加 / 退格）。
- 已知边界：输入法组词中的拼音串会先以普通文本注入 egui（无预编辑下划线），选词后以退格 + 新文本替换；不做 egui 字段 → EditText 的全文回写（纯增量）；退格按 Unicode 标量计（emoji 组合序列可能有偏差）；单行输入框回车以 `Key::Enter` 提交 / 失焦，多行输入框插入换行。
- logcat：`q1-android: IME bridge ready (JNI EditText proxy created)`；失败：`q1-android: IME bridge init failed: ...` / `q1-android: showSoftInput failed: ...`。

### 8.3 本机数据目录（星卡进度 / 行囊状态）

- `android_main`：`app.internal_data_path().map(|p| p.join("q1"))` → `std::env::set_var("Q1_DATA_DIR", dir)`（eframe 启动前，启动期单线程）；logcat `q1-android: data dir = /data/user/0/com.q1.app/files/q1`。
- `q1-app`：`AppState::new()` 从 `Q1_DATA_DIR`（其次 `Q1_HOME`）读写 `starcard_progress.json`（`index`/`marks[8]`/`done`/`elapsed`）与 `bag_state.json`（`retest`/`entries_open`）；原子写（临时文件 + rename），任何 IO / 解析失败静默降级为内存态；`goto(StarCard)` 不再重置进度（「再来一组」才重置并写盘）；`bag_take_retest` / `bag_toggle_entries` 写盘。单测：`starcard_progress_persists_and_restores_from_data_dir`、`bag_state_persists_retest_and_entries_panel`。

### 8.4 真机验证步骤（待有设备时执行；本轮 `adb devices` 为空，未实测）

```bash
adb install -r android/build/q1-android-0.1.0-preview.20270101-release.apk
adb logcat -c
adb logcat -s q1-android
adb shell am start -n com.q1.app/android.app.NativeActivity
```

1. 启动后 logcat 应出现 `q1-android: data dir = .../files/q1` 与 `q1-android: IME bridge ready (JNI EditText proxy created)`；无 `IME bridge init failed`。
2. 返回键（手势返回 / 三键导航返回）：
   - 首页点星点打开抽屉 → 返回：先关抽屉；再返回：退出应用（`q1-app: back key → Exit`）。
   - 底部导航进「万卷库」→ 打开一张题型卡详情 → 返回：回列表（`Overlay`）；再返回：回首页（`Page`）；再返回：退出（`Exit`）。
   - 在输入框正在输入时按返回：先收键盘（`q1-app: back key → 收起输入焦点`），页面不跳转。
3. 中文输入：设置 → 「服务端连接」→ 点「服务端地址」输入框 → 系统软键盘弹出 → 切换到系统中文输入法输入「动量守恒」→ egui 输入框应实时显示「动量守恒」；退格删除；换行 / 完成键；点其它区域：键盘收起、EditText 清空。同样验证「用户名」「密码」（密码框输入为掩码）与问派蒙输入条。
4. 星卡进度：行囊 → 星卡翻卡 → 记住 / 跳过几张 → 系统杀掉进程重开 → 再进星卡翻卡：停在上次那张，已记住 / 待记计数一致；「再来一组」清空。
5. 行囊：取出一行复测、展开「更多入口」→ 杀进程重开 → 状态保持。
6. 若软键盘不弹：先看 `showSoftInput failed` 日志；确认系统输入法已启用；记录机型 / Android 版本 / 输入法；必要时把 `ime_bridge.rs` 的 `showSoftInput(edit, 0)` 改为 `showSoftInput(edit, SHOW_IMPLICIT=1)` 或先 `edit.requestFocus()` 后再延迟 100ms 调用（`Handler.postDelayed`）。
