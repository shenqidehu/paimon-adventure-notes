# -*- coding: utf-8 -*-
"""生成 P1/P2 效果图的全部独立 HTML、index.html，并同步 assets/design-system.css。

用法（仓库根目录，Git Bash / PowerShell 均可）：
    ./.venv/Scripts/python.exe docs/design/ui-p12/_build/build_pages.py
    ./.venv/Scripts/python.exe docs/design/ui-p12/_build/build_pages.py --mobile-only
生成结果全部写在 docs/design/ui-p12/ 下；不触碰其它目录。
"""
import sys
import json
from pathlib import Path
from html import escape

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ui  # noqa: E402
import mobile  # noqa: E402

try:
    import desktop  # noqa: E402
    DESKTOP_PAGES = desktop.PAGES
except ImportError:  # 桌面页尚未生成时允许只构建手机端
    DESKTOP_PAGES = []

OUT = ui.OUT
ROOT = ui.ROOT

MOBILE_W, MOBILE_H = 390, 844
DESKTOP_W, DESKTOP_H = 1440, 900


def build_pages(only=None):
    written = []
    (OUT / "assets").mkdir(parents=True, exist_ok=True)
    # 设计 token 的唯一来源是 ui-overall/design-system.css；这里原样复制一份供留档对照。
    (OUT / "assets" / "design-system.css").write_text(ui.DS_CSS, encoding="utf-8")

    for prefix, pages, cls, pending in (
        ("mobile", mobile.PAGES, "p12-m", "P1/P2 效果图 · 待审批"),
        ("desktop", DESKTOP_PAGES, "p12-d", "P1/P2 效果图 · 待审批"),
    ):
        for p in pages:
            if only and not any(p["key"] == o or p["key"].startswith(o) for o in only):
                continue
            html = ui.page_html(f"{p['num']} {p['title']} · {p['sub']}", cls, p["fn"](), pending=pending)
            path = OUT / f"{prefix}-{p['key']}.html"
            path.write_text(html, encoding="utf-8")
            written.append(path.name)
    return written


def write_manifest():
    """供 capture.mjs 读取的页面清单（逻辑尺寸与文件命名）。"""
    rows = []
    for prefix, pages, w, h, kind in (
        ("mobile", mobile.PAGES, MOBILE_W, MOBILE_H, "m"),
        ("desktop", DESKTOP_PAGES, DESKTOP_W, DESKTOP_H, "d"),
    ):
        for p in pages:
            rows.append({
                "id": f"{prefix}-{p['key']}", "key": p["key"], "num": p["num"], "title": p["title"],
                "sub": p["sub"], "level": p["level"], "primary": p["primary"],
                "file": f"{prefix}-{p['key']}.html", "png": f"{prefix}-{p['key']}.png",
                "w": w, "h": h, "kind": kind,
            })
    (HERE / "pages.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def card(p, prefix):
    if prefix == "mobile":
        scale, w, h = 0.56, MOBILE_W, MOBILE_H
    else:
        scale, w, h = 0.42, DESKTOP_W, DESKTOP_H
    cw, ch = int(round(w * scale)), int(round(h * scale))
    k = p["key"]
    tone = "p1" if p["level"] == "P1" else "p2"
    primary = "" if p["primary"] else '<span class="alt">关键状态</span>'
    return (
        f'<div class="card">'
        f'<a href="{prefix}-{k}.png" title="打开 {escape(p["num"])} {escape(p["title"])}（{escape(p["sub"])}）的 PNG 原图">'
        f'<img class="shot" src="{prefix}-{k}.png" width="{cw}" height="{ch}" alt="{escape(p["num"])} {escape(p["title"])} · {escape(p["sub"])} 效果图" loading="lazy"></a>'
        f'<div class="cap">'
        f'<div class="id"><span class="num">{escape(p["num"])}</span> {escape(p["title"])}'
        f'<span class="lvl {tone}">{p["level"]}</span>{primary}</div>'
        f'<div class="st">{escape(p["sub"])}</div>'
        f'<div class="ds">{escape(p["desc"])}</div>'
        f'<div class="links"><a href="{prefix}-{k}.png">PNG</a><a href="{prefix}-{k}.html">HTML</a></div>'
        f'</div></div>'
    )


INDEX_CSS = """
*{box-sizing:border-box}
body{margin:0;padding:30px 36px 70px;color:#eef3ff;background:
 radial-gradient(900px 620px at 8% -6%,rgba(48,84,190,.5),transparent 62%),
 radial-gradient(820px 560px at 96% 2%,rgba(103,66,190,.36),transparent 58%),
 radial-gradient(900px 700px at 50% 108%,rgba(26,92,160,.32),transparent 60%),
 linear-gradient(180deg,#050817,#081129 46%,#0a1634);
 font-family:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;font-size:14.5px;line-height:1.75;min-height:100vh}
h1,h2,h3{font-family:"Noto Serif SC","Songti SC","STSong",Georgia,SimSun,serif;line-height:1.25;margin:0}
h1{font-size:30px;display:flex;align-items:center;gap:10px}
h1 svg{flex:0 0 auto}
h2{font-size:21px;margin:36px 0 4px;display:flex;align-items:baseline;flex-wrap:wrap;gap:8px}
h2 small{font-size:12px;color:#7f8fbd;font-weight:400}
.lede{color:#c8d5f4;max-width:1180px;margin:8px 0 0}
.notice{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.pending,.meta{display:inline-block;padding:5px 13px;border-radius:999px;font-size:12px;line-height:1.6}
.pending{border:1px solid rgba(255,217,138,.55);color:#ffd98a;background:rgba(255,217,138,.10)}
.meta{border:1px solid rgba(124,196,255,.22);color:#aebbe0;background:rgba(124,196,255,.06)}
.toc{display:flex;flex-wrap:wrap;gap:8px 14px;margin-top:14px;font-size:12.5px;color:#aebbe0}
.toc a{color:#7cc4ff;text-decoration:none;border-bottom:1px solid rgba(124,196,255,.35)}
.wrap{display:flex;flex-wrap:wrap;gap:20px;margin-top:14px;align-items:flex-start}
.card{display:block;width:fit-content;color:inherit;background:rgba(15,27,62,.5);border:1px solid rgba(124,196,255,.16);border-radius:18px;padding:12px;transition:.2s}
.card:hover{border-color:rgba(255,217,138,.4);background:rgba(20,36,78,.6)}
.shot{display:block;border-radius:10px;background:#050817;border:1px solid rgba(124,196,255,.35);height:auto;max-width:none}
.cap{padding:9px 4px 2px;max-width:610px}
.cap .id{font-family:"Noto Serif SC","Songti SC",SimSun,serif;font-size:15.5px;font-weight:700;color:#eef3ff;display:flex;align-items:center;flex-wrap:wrap;gap:7px}
.cap .id .num{color:#ffd98a}
.lvl{font-family:"Noto Sans SC","Microsoft YaHei",sans-serif;font-size:10.5px;font-weight:600;padding:1px 8px;border-radius:999px;border:1px solid rgba(124,196,255,.35);color:#7cc4ff}
.lvl.p2{border-color:rgba(183,156,255,.45);color:#b79cff}
.alt{font-family:"Noto Sans SC","Microsoft YaHei",sans-serif;font-size:10.5px;font-weight:400;padding:1px 8px;border-radius:999px;border:1px dashed rgba(255,217,138,.45);color:#ffd98a;opacity:.9}
.cap .st{font-size:12.5px;line-height:1.6;color:#c8d5f4;margin-top:4px}
.cap .ds{font-size:11.5px;line-height:1.65;color:#8f9ec8;margin-top:3px}
.cap .links{margin-top:6px;display:flex;gap:12px}
.cap .links a{font-size:11.5px;color:#7cc4ff;text-decoration:none;border-bottom:1px solid rgba(124,196,255,.4)}
.legend{margin-top:12px;font-size:12px;color:#8f9ec8;line-height:1.8}
.foot{margin-top:34px;padding-top:14px;border-top:1px solid rgba(124,196,255,.16);color:#7f8fbd;font-size:12px;line-height:1.75}
"""


def build_index():
    m_main = [p for p in mobile.PAGES if p["primary"]]
    m_alt = [p for p in mobile.PAGES if not p["primary"]]
    d_main = [p for p in DESKTOP_PAGES if p["primary"]]
    d_alt = [p for p in DESKTOP_PAGES if not p["primary"]]
    star = ('<svg viewBox="0 0 24 24" width="26" height="26" fill="#ffd98a" aria-hidden="true">'
            '<path d="M12 1.5c.7 6.1 4.4 9.8 10.5 10.5-6.1.7-9.8 4.4-10.5 10.5C11.3 16.4 7.6 12.7 1.5 12 7.6 11.3 11.3 7.6 12 1.5z"/></svg>')
    total = len(mobile.PAGES) + len(DESKTOP_PAGES)
    body = (
        f'<h1>{star}派蒙的冒险笔记 · P1 / P2 效果图（待审批）</h1>'
        '<p class="lede">本页是 P1（第二批）与 P2（第三批）全部页面的可点击总览：每张缩略图是该页 PNG 的等比缩放，'
        '点缩略图看原图，点「HTML」打开可复现的单页原型。手机端与电脑端分别沿用 P0 已获批的视觉语言与截图流水线：'
        '深蓝星空、星图连线、四角星芒、金 / 天蓝 / 淡紫 / 奶白 token；两端不做页面同构，电脑端笔记类页面不含仿书页特效。'
        '全部图形为 CSS 几何与内联 SVG 原创绘制，示例数据（人名、题目、分数、ID、哈希、统计）自编虚构，不含真实教辅内容、真实用户数据或官方素材。</p>'
        '<div class="notice">'
        '<span class="pending">状态：review · 待用户审批；未获批前不写任何生产 UI 代码</span>'
        '<span class="meta">手机 390×844 逻辑 / PNG @2x 780×1688</span>'
        '<span class="meta">电脑 1440×900 逻辑 / PNG @2x 2880×1800</span>'
        f'<span class="meta">共 {total} 张 PNG（代表态 {len(m_main) + len(d_main)} + 关键状态 {len(m_alt) + len(d_alt)}）</span>'
        '<span class="meta">依据：screens.md 页面定义 · 总体方案 2026-12-30 审核通过</span>'
        '</div>'
        '<div class="toc">'
        '<a href="#m-main">手机端代表态</a><a href="#m-alt">手机端关键状态</a>'
        '<a href="#d-main">电脑端代表态</a><a href="#d-alt">电脑端关键状态</a>'
        '<a href="README.md">README 审批材料</a>'
        '</div>'
        f'<h2 id="m-main">手机端 · 代表态 <small>P1：M-10 / M-11 / M-12 / M-14；P2：M-13 / M-15 / M-16 / M-17 / M-18 · {len(m_main)} 张</small></h2>'
        f'<div class="wrap">{"".join(card(p, "mobile") for p in m_main)}</div>'
        f'<h2 id="m-alt">手机端 · 关键状态 <small>背面 / 小结 / 详情七段 / 空选题单 / 候选落图 / 识别失败 / 自审置灰 · {len(m_alt)} 张</small></h2>'
        f'<div class="wrap">{"".join(card(p, "mobile") for p in m_alt)}</div>'
        f'<h2 id="d-main">电脑端 · 代表态 <small>P1：D-09 / D-10 / D-11 / D-12 / D-14 / D-15 / D-16 / D-18；P2：D-13 / D-17 · {len(d_main)} 张</small></h2>'
        f'<div class="wrap">{"".join(card(p, "desktop") for p in d_main)}</div>'
        f'<h2 id="d-alt">电脑端 · 关键状态 <small>级联删除确认 / 内容重复 409 / 矩阵单格抽屉 / 交卷确认 · {len(d_alt)} 张</small></h2>'
        f'<div class="wrap">{"".join(card(p, "desktop") for p in d_alt)}</div>'
        '<p class="legend">读图提示：金色小标 P1 / P2 = 所属批次；标题后虚线小标「关键状态」= 该页的代表态之外另出的关键状态图。'
        '每页完整说明、偏差、置灰口径、服务端接口对照与未出图状态见同目录 <a href="README.md" style="color:#7cc4ff">README.md</a>。</p>'
        '<p class="foot">「派蒙的冒险笔记（Paimon\'s Adventure Notes）」为个人非商业开源项目（发布者：提瓦特闪光，MIT），'
        '与原神、米哈游及其关联公司无关；不使用官方图片、Logo、角色立绘、音乐或其他官方素材。'
        '本目录只放设计效果图与静态原型，不含生产代码；未 commit / push。</p>'
    )
    html = (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<title>派蒙的冒险笔记 · P1 / P2 效果图总览（待审批）</title>\n<style>' + INDEX_CSS + '</style>\n</head>\n<body>\n'
        + body + '\n</body>\n</html>\n'
    )
    (OUT / "index.html").write_text(html, encoding="utf-8")
    return "index.html"


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    names = build_pages(args or None)
    rows = write_manifest()
    if "--mobile-only" not in sys.argv:
        g = build_index()
        print("generated:", len(names), "pages +", g, "| manifest:", len(rows))
    else:
        print("generated:", len(names), "pages (mobile only) | manifest:", len(rows))
    for n in names:
        print(" -", n)
