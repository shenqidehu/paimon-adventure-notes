# 应用图标资源（assets/icons）

> 来源：用户 2027-01-01 提供的 `派蒙的冒险笔记-图标-赛璐璐与铜版俏皮.zip`（放在仓库根；已解包落库，zip 原件保留）。
> 本目录只放从该图标包派生的图标与说明，不含生成脚本；派生脚本为本地一次性脚本（`.tools/apply_icons.py`，不入库）。

## 1. 两版图标

| 目录 | 风格 | 表情 | 用途 |
| --- | --- | --- | --- |
| `cel-shading-curious/` | 日系赛璐璐动画风（平涂二分阴影、条状发丝高光） | 好奇惊讶：睁大眼、小嘴微张、抬手指向新星 | **主图标（已接入）** |
| `engraving-wink/` | 复古星图铜版画（金色线刻排线、古典刻度环） | 得意俏皮：眨眼、狡黠一笑 | 备选（仓库内留存，未接入；换用时可整目录替换并重跑派生脚本） |

每个目录的 PNG 均为 RGBA 正方形满幅；`square-rounded-*.png` 四角透明（约 22% 圆角）。
不含 2048×2048 母版 `src-2048.png`（留在用户 zip 中）。

## 2. 各端接入位置（主图标 cel-shading-curious）

| 端 | 资源 | 说明 |
| --- | --- | --- |
| Android 启动图标 | `android/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png`（48/72/96/144/192） | `AndroidManifest.xml` 的 `android:icon` / `android:roundIcon` 指向 `@mipmap/ic_launcher`；144 由 `icon-192.png` 缩放派生 |
| Windows 程序图标（exe 资源） | `desktop/icons/app.ico` + `desktop/icons/app.rc`（由 `desktop/build.rs` 用 `windres` 编入） | 多尺寸 ICO：16/24/32/48/64/128/256 |
| Windows 窗口/任务栏图标 | `desktop/src/icon_data.rs` 的 `APP_ICON_64_RGBA`（64×64 RGBA） | `desktop/src/main.rs` 的 `ViewportBuilder::with_icon` |
| Windows 系统托盘图标 | `desktop/src/icon_data.rs` 的 `TRAY_ICON_32_RGBA`（32×32 RGBA） | `desktop/src/icon.rs` 的 `tray_icon_rgba()` 返回它 |
| 介绍网页 favicon | 根 `favicon.ico`、`website/favicon.ico`、`website/icon-192.png` | 根 `index.html` 与 `website/index.html` 的 `<head>` 已加 `<link rel="icon">` / `apple-touch-icon` |
| README | `assets/icons/cel-shading-curious/icon-128.png` | 仓库 README 顶部图标 |

## 3. 声明

本项目「派蒙的冒险笔记（Paimon's Adventure Notes）」为个人非商业开源项目（发布者：提瓦特闪光，MIT），**与原神、米哈游及其关联公司无关**；不使用官方图片、Logo、官方立绘、音乐或其他官方素材，也不冒充官方。图标为项目方提供的原创同人风格图（由生图模型生成），与本项目品牌声明一并使用。
