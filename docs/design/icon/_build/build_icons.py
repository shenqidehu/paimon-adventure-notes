"""生成「派蒙的冒险笔记」应用图标设计稿（SVG 源 + 效果图板 HTML）。

用法（仓库根目录）：
    .\\.venv\\Scripts\\python.exe docs/design/icon/_build/build_icons.py

产出：
    docs/design/icon/svg/*.svg          每方案 4 变体 + 共用自适应背景层
    docs/design/icon/icon-board.html    效果图板（内联 SVG，无脚本、无外链、无图片文件）

约束（规范 07 §1/§6、UI 总体方案 §6.4、design-tokens v0.1）：
    - 只用原创几何与贝塞尔路径，不出现任何角色形象，不使用官方素材、图标库、字体、CDN。
    - 用色只取设计 token，不新增主色。
    - 关键图形落在 Android 自适应图标安全区（108dp 画布中心 66dp 直径圆）内。
本脚本只读 website/index.html（提取现有品牌图形做对照），不改任何其它文件。
"""

from __future__ import annotations

import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
SVG_DIR = OUT / "svg"
REPO = OUT.parents[2]

# ---- 设计 token（design-tokens v0.1 §1） ----
GOLD = "#ffd98a"
GOLD_DEEP = "#ffb85c"
GOLD_HI = "#ffe9b8"
SKY = "#7cc4ff"
SKY_HI = "#bfe1ff"
VIOLET = "#b79cff"
INK = "#eef3ff"
BG0 = "#050817"
BG1 = "#081129"
BG2 = "#0a1634"
PAGE_TOP = "#2a458c"
PAGE_BOT = "#101d45"

CANVAS = 512
ADAPTIVE = 108
SAFE_R = 33.0  # 66dp 安全区半径（留 1px 余量取 32 用于缩放）
# 前景层外接圆缩到 30dp（安全区半径 33dp），四周留 3dp 余量给系统视差位移。
FIT_R = 30.0
GLOBAL = "q1g"  # 效果图板里整页共用的一份渐变定义


def f(value: float) -> str:
    """坐标格式：保留 1 位小数，去掉多余的 .0。"""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def sparkle(cx: float, cy: float, r: float, k: float = 0.16) -> str:
    """四尖星芒：四个尖在上下左右，k 为收腰比例（越小越细）。"""
    tips = [(0, -r), (r, 0), (0, r), (-r, 0)]
    ctrl = [(r * k, -r * k), (r * k, r * k), (-r * k, r * k), (-r * k, -r * k)]
    parts = [f"M{f(cx + tips[0][0])} {f(cy + tips[0][1])}"]
    for i in range(4):
        c = ctrl[i]
        p = tips[(i + 1) % 4]
        parts.append(f"Q{f(cx + c[0])} {f(cy + c[1])} {f(cx + p[0])} {f(cy + p[1])}")
    return "".join(parts) + "Z"


def star5(cx: float, cy: float, r: float, inner: float = 0.44, rot: float = -90.0) -> str:
    """五角星：比例与介绍网页导航栏那颗（外 10.2 / 内 4.6）一致。"""
    pts = []
    for i in range(10):
        ang = math.radians(rot + i * 36)
        rad = r if i % 2 == 0 else r * inner
        pts.append(f"{f(cx + rad * math.cos(ang))} {f(cy + rad * math.sin(ang))}")
    return "M" + " L".join(pts) + "Z"


def feather(p0: tuple[float, float], p1: tuple[float, float], t0: float, t1: float,
            width: float, low: float = 0.7, high: float = 0.32, n: int = 24) -> tuple[str, str, str]:
    """羽毛：沿轴线 p0→p1 取 t∈[t0,t1] 的叶形羽片。

    返回 (羽片轮廓, 羽轴线段, 笔杆线段)。low/high 为两端收口指数（<1 偏钝，=1 偏尖）。
    """
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux

    def axis(t: float) -> tuple[float, float]:
        return p0[0] + dx * t, p0[1] + dy * t

    peak = low / (low + high)
    norm = (peak ** low) * ((1 - peak) ** high)
    left: list[str] = []
    right: list[str] = []
    for i in range(n + 1):
        s = i / n
        w = width * (s ** low) * ((1 - s) ** high) / norm
        a = axis(t0 + (t1 - t0) * s)
        left.append(f"{f(a[0] + nx * w)} {f(a[1] + ny * w)}")
        right.append(f"{f(a[0] - nx * w)} {f(a[1] - ny * w)}")
    outline = "M" + " L".join(left + right[::-1]) + "Z"
    a0, a1 = axis(t0 + 0.01), axis(t1 - 0.01)
    quill = (a0, a1)
    b0, b1 = axis(0.0), axis(t0 + 0.06)
    barrel = (b0, b1)
    return outline, f"M{f(quill[0][0])} {f(quill[0][1])} L{f(quill[1][0])} {f(quill[1][1])}", \
        f"M{f(barrel[0][0])} {f(barrel[0][1])} L{f(barrel[1][0])} {f(barrel[1][1])}"


def defs(prefix: str) -> str:
    """共用渐变定义；prefix 保证同一页内联多个 SVG 时 id 不冲突。"""
    return (
        "<defs>"
        f'<linearGradient id="{prefix}-bg" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{BG2}"/><stop offset="1" stop-color="{BG0}"/></linearGradient>'
        f'<radialGradient id="{prefix}-ga" cx=".18" cy=".08" r=".85">'
        '<stop offset="0" stop-color="#3054be" stop-opacity=".72"/>'
        '<stop offset="1" stop-color="#3054be" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="{prefix}-gb" cx=".92" cy=".96" r=".75">'
        '<stop offset="0" stop-color="#6742be" stop-opacity=".58"/>'
        '<stop offset="1" stop-color="#6742be" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="{prefix}-gold" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{GOLD_HI}"/><stop offset=".5" stop-color="{GOLD}"/>'
        f'<stop offset="1" stop-color="{GOLD_DEEP}"/></linearGradient>'
        f'<linearGradient id="{prefix}-page" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{PAGE_TOP}"/><stop offset="1" stop-color="{PAGE_BOT}"/></linearGradient>'
        f'<linearGradient id="{prefix}-sky" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{SKY_HI}"/><stop offset="1" stop-color="{SKY}"/></linearGradient>'
        "</defs>"
    )


def strip_defs(body: str, prefix: str) -> str:
    """去掉 scheme 函数自带的 <defs> 前缀：独立 SVG 文件自带定义，效果图板里引用整页那一份。"""
    head = defs(prefix)
    return body[len(head):] if body.startswith(head) else body


def plate(prefix: str, dust: bool = True) -> str:
    """深蓝星空底板：圆角方形 + 左上/右下星云光晕 + 少量星尘。"""
    parts = [
        f'<rect width="{CANVAS}" height="{CANVAS}" rx="116" fill="url(#{prefix}-bg)"/>',
        f'<rect width="{CANVAS}" height="{CANVAS}" rx="116" fill="url(#{prefix}-ga)"/>',
        f'<rect width="{CANVAS}" height="{CANVAS}" rx="116" fill="url(#{prefix}-gb)"/>',
    ]
    if dust:
        for x, y, r, color, op in [
            (86, 96, 4.5, "#ffffff", 0.85), (428, 84, 3.5, GOLD_HI, 0.8), (446, 300, 3.5, SKY_HI, 0.7),
            (70, 330, 3.5, SKY_HI, 0.7), (112, 452, 4, "#ffffff", 0.7), (410, 448, 3.5, GOLD_HI, 0.75),
            (300, 60, 3, SKY_HI, 0.6), (196, 66, 3, "#ffffff", 0.6),
        ]:
            parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" opacity="{op}"/>')
    return "".join(parts)


# =====================================================================
# 方案 A · 星图笔记：打开的书 + 星芒 + 星座连线
# =====================================================================
A_BOOK_L = "M256 262C216 240 164 236 118 250L118 392C164 378 216 382 256 404Z"
A_BOOK_R = "M256 262C296 240 348 236 394 250L394 392C348 378 296 382 256 404Z"
# 自适应前景层的外接圆（中心 x, 中心 y, 半径），按 fg 变体的实际几何计算：
# A-fg 书页 x 111.5..400.5（含 13 描边）、y 229.5..410.5，星芒 y 64..240
#   → 中心 (256, 237)，半宽 144.5、半高 173.25 → 半径 225.6
A_BBOX = (256.0, 237.0, 226.0)


def scheme_a(variant: str, prefix: str) -> str:
    d = defs(prefix)
    if variant == "full":
        return d + plate(prefix) + (
            f'<path d="{A_BOOK_L}" fill="url(#{prefix}-page)" stroke="{GOLD}" stroke-width="8" stroke-linejoin="round"/>'
            f'<path d="{A_BOOK_R}" fill="url(#{prefix}-page)" stroke="{SKY}" stroke-width="8" stroke-linejoin="round"/>'
            f'<path d="M256 264V402" stroke="{GOLD}" stroke-opacity=".55" stroke-width="6" stroke-linecap="round"/>'
            # 左页：星座
            '<path d="M162 298L198 332L168 360" fill="none" stroke="rgba(124,196,255,.6)" stroke-width="6" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="162" cy="298" r="10" fill="{GOLD}"/><circle cx="198" cy="332" r="8" fill="{SKY}"/>'
            f'<circle cx="168" cy="360" r="7" fill="{VIOLET}"/>'
            # 右页：笔记横线
            '<path d="M298 300H362M298 330H350M298 360H338" fill="none" stroke="rgba(191,225,255,.55)" '
            'stroke-width="9" stroke-linecap="round"/>'
            # 星芒 + 柔光
            f'<path d="{sparkle(256, 152, 96, 0.2)}" fill="{GOLD}" opacity=".2"/>'
            f'<path d="{sparkle(256, 152, 74, 0.15)}" fill="url(#{prefix}-gold)"/>'
            f'<path d="{sparkle(376, 122, 26, 0.16)}" fill="{GOLD}"/><path d="{sparkle(146, 112, 18, 0.16)}" fill="{SKY_HI}"/>'
        )
    if variant == "small":
        return d + plate(prefix, dust=False) + (
            f'<path d="{A_BOOK_L}" fill="url(#{prefix}-page)" stroke="{GOLD}" stroke-width="16" stroke-linejoin="round"/>'
            f'<path d="{A_BOOK_R}" fill="url(#{prefix}-page)" stroke="{SKY}" stroke-width="16" stroke-linejoin="round"/>'
            f'<path d="{sparkle(256, 148, 104, 0.24)}" fill="url(#{prefix}-gold)"/>'
        )
    if variant == "fg":
        return d + (
            f'<path d="{A_BOOK_L}" fill="url(#{prefix}-page)" stroke="{GOLD}" stroke-width="13" stroke-linejoin="round"/>'
            f'<path d="{A_BOOK_R}" fill="url(#{prefix}-page)" stroke="{SKY}" stroke-width="13" stroke-linejoin="round"/>'
            f'<path d="{sparkle(256, 152, 88, 0.2)}" fill="url(#{prefix}-gold)"/>'
        )
    # mono：单色剪影（currentColor），书两页之间留缝
    return (
        '<path fill="currentColor" fill-rule="evenodd" d="'
        "M248 262C212 242 164 238 118 250L118 392C164 380 212 384 248 404Z"
        "M264 262C300 242 348 238 394 250L394 392C348 380 300 384 264 404Z"
        f'"/>'
        f'<path d="{sparkle(256, 152, 80, 0.17)}" fill="currentColor"/>'
    )


# =====================================================================
# 方案 B · 星芒罗盘：四角星 + 星轨环（与现有托盘图标同一套语言）
# =====================================================================
# B-fg 星轨环 r=168 + 16 描边 → 外半径 176；星芒 160 在其内
B_BBOX = (256.0, 256.0, 176.0)


def scheme_b(variant: str, prefix: str) -> str:
    d = defs(prefix)
    if variant == "full":
        return d + plate(prefix) + (
            '<circle cx="256" cy="256" r="206" fill="none" stroke="rgba(255,217,138,.5)" stroke-width="6" '
            'stroke-dasharray="2 26" stroke-linecap="round"/>'
            f'<circle cx="256" cy="256" r="168" fill="none" stroke="{SKY}" stroke-opacity=".42" stroke-width="10"/>'
            f'<path d="M256 70V98M256 414V442M70 256H98M414 256H442" stroke="{GOLD}" stroke-opacity=".65" '
            'stroke-width="10" stroke-linecap="round"/>'
            f'<path d="{sparkle(256, 256, 178, 0.2)}" fill="{GOLD}" opacity=".18"/>'
            f'<path d="{sparkle(256, 256, 150, 0.16)}" fill="url(#{prefix}-gold)"/>'
            '<circle cx="256" cy="256" r="18" fill="#fff8e0"/>'
            f'<circle cx="{f(256 + 168 * math.cos(math.radians(-35)))}" cy="{f(256 + 168 * math.sin(math.radians(-35)))}" '
            f'r="14" fill="{GOLD}"/>'
            f'<circle cx="{f(256 + 168 * math.cos(math.radians(145)))}" cy="{f(256 + 168 * math.sin(math.radians(145)))}" '
            f'r="11" fill="{SKY_HI}"/>'
        )
    if variant == "small":
        return d + plate(prefix, dust=False) + (
            f'<circle cx="256" cy="256" r="184" fill="none" stroke="{SKY}" stroke-opacity=".5" stroke-width="18"/>'
            f'<path d="{sparkle(256, 256, 190, 0.24)}" fill="url(#{prefix}-gold)"/>'
        )
    if variant == "fg":
        return d + (
            f'<circle cx="256" cy="256" r="168" fill="none" stroke="{SKY}" stroke-opacity=".55" stroke-width="16"/>'
            f'<path d="{sparkle(256, 256, 160, 0.2)}" fill="url(#{prefix}-gold)"/>'
        )
    return f'<path d="{sparkle(256, 256, 170, 0.18)}" fill="currentColor"/>'


# =====================================================================
# 方案 C · 星辰笔记：合上的笔记 + 五角星 + 书签
# =====================================================================
# C-fg 封面 x 113.5..398.5、y 85.5..426.5（含 13 描边），五角星在封面内
#   → 中心 (256, 256)，半宽 142.5、半高 170.5 → 半径 222.2
C_BBOX = (256.0, 256.0, 223.0)


def scheme_c(variant: str, prefix: str) -> str:
    d = defs(prefix)
    cover = "M120 118a26 26 0 0 1 26-26h220a26 26 0 0 1 26 26v276a26 26 0 0 1-26 26H146a26 26 0 0 1-26-26Z"
    if variant == "full":
        return d + plate(prefix) + (
            f'<path d="{cover}" fill="url(#{prefix}-page)" stroke="{GOLD}" stroke-width="8"/>'
            '<path d="M120 118a26 26 0 0 1 26-26h22v328h-22a26 26 0 0 1-26-26Z" fill="#0b1638" opacity=".62"/>'
            f'<path d="M168 96V420" stroke="{GOLD}" stroke-opacity=".45" stroke-width="6"/>'
            f'<path d="{star5(268, 232, 72)}" fill="url(#{prefix}-gold)"/>'
            '<circle cx="268" cy="232" r="13" fill="#fff8e0"/>'
            '<path d="M204 356H340M204 388H300" fill="none" stroke="rgba(191,225,255,.5)" stroke-width="10" '
            'stroke-linecap="round"/>'
            f'<path d="M346 92H376V178L361 162L346 178Z" fill="{GOLD_DEEP}"/>'
        )
    if variant == "small":
        return d + plate(prefix, dust=False) + (
            f'<path d="{cover}" fill="url(#{prefix}-page)" stroke="{GOLD}" stroke-width="16"/>'
            f'<path d="{star5(256, 240, 104)}" fill="url(#{prefix}-gold)"/>'
        )
    if variant == "fg":
        return d + (
            f'<path d="{cover}" fill="url(#{prefix}-page)" stroke="{GOLD}" stroke-width="13"/>'
            f'<path d="{star5(256, 250, 92)}" fill="url(#{prefix}-gold)"/>'
        )
    return (
        '<path fill="currentColor" fill-rule="evenodd" d="'
        "M120 118a26 26 0 0 1 26-26h220a26 26 0 0 1 26 26v276a26 26 0 0 1-26 26H146a26 26 0 0 1-26-26Z"
        f'{star5(256, 256, 92)}"/>'
    )


# =====================================================================
# 方案 D · 羽笔星尘：羽毛笔 + 星芒 + 星座
# =====================================================================
D_TIP = (146.0, 396.0)
D_END = (384.0, 110.0)
# D-fg 羽毛 x 136..394、y 100..406（含 20 笔杆圆头），星芒 x 116..220、y 118..222
#   → 中心 (255, 253)，半宽 139、半高 153 → 半径 206.7
D_BBOX = (255.0, 253.0, 207.0)


def scheme_d(variant: str, prefix: str) -> str:
    d = defs(prefix)
    if variant == "full":
        vane, quill, barrel = feather(D_TIP, D_END, 0.30, 1.0, 50)
        return d + plate(prefix) + (
            f'<path d="{barrel}" stroke="{GOLD_DEEP}" stroke-width="15" stroke-linecap="round"/>'
            f'<path d="{vane}" fill="url(#{prefix}-gold)"/>'
            f'<path d="{quill}" stroke="#0b1638" stroke-opacity=".6" stroke-width="6" stroke-linecap="round"/>'
            f'<circle cx="146" cy="396" r="9" fill="{GOLD_HI}"/>'
            f'<path d="{sparkle(170, 170, 56, 0.2)}" fill="{GOLD}" opacity=".2"/>'
            f'<path d="{sparkle(170, 170, 42, 0.15)}" fill="url(#{prefix}-gold)"/>'
            '<path d="M330 336L374 372L322 402" fill="none" stroke="rgba(124,196,255,.6)" stroke-width="6" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="330" cy="336" r="9" fill="{GOLD}"/><circle cx="374" cy="372" r="7" fill="{SKY}"/>'
            f'<circle cx="322" cy="402" r="6" fill="{VIOLET}"/>'
        )
    if variant == "small":
        vane, _quill, barrel = feather(D_TIP, D_END, 0.24, 1.0, 72)
        return d + plate(prefix, dust=False) + (
            f'<path d="{barrel}" stroke="{GOLD_DEEP}" stroke-width="24" stroke-linecap="round"/>'
            f'<path d="{vane}" fill="url(#{prefix}-gold)"/>'
            f'<path d="{sparkle(166, 168, 62, 0.22)}" fill="url(#{prefix}-gold)"/>'
        )
    if variant == "fg":
        vane, _quill, barrel = feather(D_TIP, D_END, 0.26, 1.0, 62)
        return d + (
            f'<path d="{barrel}" stroke="{GOLD_DEEP}" stroke-width="20" stroke-linecap="round"/>'
            f'<path d="{vane}" fill="url(#{prefix}-gold)"/>'
            f'<path d="{sparkle(168, 170, 52, 0.2)}" fill="url(#{prefix}-gold)"/>'
        )
    vane, _quill, barrel = feather(D_TIP, D_END, 0.26, 1.0, 60)
    return (
        f'<path d="{barrel}" stroke="currentColor" stroke-width="20" stroke-linecap="round"/>'
        f'<path d="{vane}" fill="currentColor"/>'
        f'<path d="{sparkle(168, 170, 50, 0.18)}" fill="currentColor"/>'
    )


SCHEMES = [
    {
        "id": "a",
        "name": "A · 星图笔记",
        "tag": "打开的书 + 星芒 + 星座连线",
        "note": "最贴一句话定位「把每一道错题，变成冒险笔记里的星图」。书左页是知识星图，右页是笔记横线，"
                "上方一颗星芒。信息量最大，32px 以下靠简化版。",
        "fn": scheme_a,
        "bbox": A_BBOX,
    },
    {
        "id": "b",
        "name": "B · 星芒罗盘",
        "tag": "四角星 + 星轨环",
        "note": "与现有托盘图标（深蓝圆盘 + 四角星）同一套语言，两端最统一。图形最简，16px 仍清晰，"
                "但「笔记」这层意思只能靠品牌名补。",
        "fn": scheme_b,
        "bbox": B_BBOX,
    },
    {
        "id": "c",
        "name": "C · 星辰笔记",
        "tag": "合上的笔记 + 五角星 + 书签",
        "note": "呼应介绍网页导航栏那颗金色五角星。合上的笔记比打开的书更像「图标」，剪影方正好裁切，"
                "书签是唯一的暖色小件。",
        "fn": scheme_c,
        "bbox": C_BBOX,
    },
    {
        "id": "d",
        "name": "D · 羽笔星尘",
        "tag": "羽毛笔 + 星芒 + 星座",
        "note": "呼应介绍网页插画里的羽毛笔。斜向构图在圆角方形里最不呆板，但羽毛轮廓在 16px 下最先糊，"
                "需要靠简化版加粗。",
        "fn": scheme_d,
        "bbox": D_BBOX,
    },
]

VARIANTS = ["full", "small", "fg", "mono"]


def svg_doc(body: str, view: int, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}" width="{view}" height="{view}" '
        f'role="img" aria-label="{title}">{body}</svg>\n'
    )


def fg_transform(bbox: tuple[float, float, float]) -> str:
    cx, cy, radius = bbox
    scale = FIT_R / radius
    return f"translate(54 54) scale({scale:.4f}) translate({f(-cx)} {f(-cy)})"


def build_svg_files() -> list[str]:
    SVG_DIR.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for scheme in SCHEMES:
        sid = scheme["id"]
        for variant in VARIANTS:
            prefix = f"q1-{sid}-{variant}"
            if variant == "fg":
                body = defs(prefix) + (
                    f'<g transform="{fg_transform(scheme["bbox"])}">'
                    f'{scheme["fn"]("fg", prefix).split("</defs>", 1)[1]}</g>'
                )
                doc = svg_doc(body, ADAPTIVE, f"{scheme['name']} 自适应前景层")
                name = f"{sid}-adaptive-fg.svg"
            else:
                doc = svg_doc(scheme["fn"](variant, prefix), CANVAS, f"{scheme['name']} {variant}")
                name = f"{sid}-{variant}.svg"
            (SVG_DIR / name).write_text(doc, encoding="utf-8", newline="\n")
            written.append(name)
    # 共用自适应背景层：铺满 108dp（系统会裁切并做视差位移，不留圆角）
    bg = (
        f'<rect width="{ADAPTIVE}" height="{ADAPTIVE}" fill="url(#q1-bg-bg)"/>'
        '<rect width="108" height="108" fill="url(#q1-bg-ga)"/>'
        '<rect width="108" height="108" fill="url(#q1-bg-gb)"/>'
        '<circle cx="22" cy="20" r="1.1" fill="#fff" opacity=".8"/><circle cx="88" cy="18" r=".9" fill="#ffe9b8" opacity=".8"/>'
        '<circle cx="92" cy="64" r=".9" fill="#bfe1ff" opacity=".7"/><circle cx="16" cy="70" r=".9" fill="#bfe1ff" opacity=".7"/>'
        '<circle cx="26" cy="94" r="1" fill="#fff" opacity=".7"/><circle cx="84" cy="94" r="1" fill="#ffe9b8" opacity=".75"/>'
    )
    bg_defs = (
        "<defs>"
        '<linearGradient id="q1-bg-bg" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{BG2}"/><stop offset="1" stop-color="{BG0}"/></linearGradient>'
        '<radialGradient id="q1-bg-ga" cx=".18" cy=".08" r=".85">'
        '<stop offset="0" stop-color="#3054be" stop-opacity=".72"/><stop offset="1" stop-color="#3054be" stop-opacity="0"/>'
        "</radialGradient>"
        '<radialGradient id="q1-bg-gb" cx=".92" cy=".96" r=".75">'
        '<stop offset="0" stop-color="#6742be" stop-opacity=".58"/><stop offset="1" stop-color="#6742be" stop-opacity="0"/>'
        "</radialGradient></defs>"
    )
    (SVG_DIR / "adaptive-bg.svg").write_text(
        svg_doc(bg_defs + bg, ADAPTIVE, "共用自适应背景层"), encoding="utf-8", newline="\n"
    )
    written.append("adaptive-bg.svg")
    return written


# =====================================================================
# 现有品牌资产（只读提取，用于对照）
# =====================================================================
def existing_assets() -> dict[str, str]:
    html = (REPO / "website" / "index.html").read_text(encoding="utf-8")
    brand = re.search(r'<a class="brand".*?(<svg.*?</svg>)', html, re.S)
    hero = re.search(r'<svg class="starmap".*?</svg>', html, re.S)
    return {
        "brand": brand.group(1) if brand else "",
        "hero": hero.group(0) if hero else "",
    }


def tray_icon_svg(size: int = 32) -> str:
    """按 desktop/src/icon.rs 的算法重绘托盘图标（不改源码，仅作对照）。"""
    radius = size * 0.46
    arm = size * 0.34
    rects: list[str] = []
    for y in range(size):
        for x in range(size):
            fx = x + 0.5 - size / 2
            fy = y + 0.5 - size / 2
            dist = math.hypot(fx, fy)
            if dist > radius:
                continue
            t = min(max(dist / radius, 0.0), 1.0)
            r = 34 + (10 - 34) * t
            g = 74 + (22 - 74) * t
            b = 150 + (56 - 150) * t
            star = (abs(fx) / arm) ** 0.55 + (abs(fy) / arm) ** 0.55
            if star <= 1.0:
                k = min(max(1.0 - star, 0.0), 1.0)
                w = 0.55 + 0.45 * k
                r += (250 - r) * w
                g += (236 - g) * w
                b += (190 - b) * w
            alpha = min(max(radius - dist, 0.0), 1.0)
            rects.append(
                f'<rect x="{x}" y="{y}" width="1" height="1" fill="#{round(r):02x}{round(g):02x}{round(b):02x}" '
                f'fill-opacity="{alpha:.2f}"/>'
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
        f'shape-rendering="crispEdges" role="img" aria-label="现有托盘图标（按 icon.rs 算法重绘）">'
        + "".join(rects)
        + "</svg>"
    )


# =====================================================================
# 效果图板
# =====================================================================
BOARD_CSS = """
:root{--ink:#eef3ff;--ink-2:#c8d5f4;--muted:#aebbe0;--dim:#7f8fbd;--gold:#ffd98a;--gold-deep:#ffb85c;
--sky:#7cc4ff;--violet:#b79cff;--line:rgba(124,196,255,.16);--panel:rgba(15,27,62,.72);--panel-2:rgba(9,17,42,.82);
--serif:"Noto Serif SC","Songti SC","STSong",Georgia,"Times New Roman",serif;
--sans:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,-apple-system,"Segoe UI",sans-serif;
--mono:"Cascadia Mono","Consolas","SFMono-Regular",monospace}
*{box-sizing:border-box}
body{margin:0;padding:0 0 64px;color:var(--ink);font-family:var(--sans);font-size:14.5px;line-height:1.75;
background:radial-gradient(1100px 700px at 12% -8%,rgba(48,84,190,.55),transparent 62%),
radial-gradient(900px 620px at 92% 2%,rgba(103,66,190,.42),transparent 60%),
radial-gradient(800px 600px at 50% 108%,rgba(26,92,160,.35),transparent 62%),
linear-gradient(180deg,#050817 0%,#081129 42%,#0a1634 100%)}
.wrap{width:min(1480px,calc(100% - 64px));margin:0 auto}
header.top{padding:40px 0 24px}
.eyebrow{font-size:12px;letter-spacing:.26em;text-transform:uppercase;color:var(--gold);margin:0 0 10px}
h1{font-family:var(--serif);font-size:34px;line-height:1.25;margin:0 0 12px;font-weight:600}
h2{font-family:var(--serif);font-size:22px;margin:44px 0 6px;font-weight:600}
h3{font-size:15px;margin:0 0 4px;color:var(--gold);font-weight:600}
p{margin:0 0 10px;color:var(--ink-2)}
.lead{color:var(--muted);max-width:980px}
.pill{display:inline-block;padding:3px 12px;border-radius:999px;border:1px solid rgba(255,217,138,.45);color:var(--gold);font-size:12px}
.note{border:1px solid var(--line);background:var(--panel);border-radius:22px;padding:18px 22px;margin:14px 0}
.note b{color:var(--ink)}
.card{border:1px solid var(--line);background:linear-gradient(165deg,rgba(22,38,84,.78),rgba(9,18,44,.8));border-radius:22px;padding:22px}
.grid4{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.scheme .big{display:flex;justify-content:center;align-items:center;padding:10px 0 14px}
.scheme .tag{color:var(--sky);font-size:12.5px;margin:0 0 8px}
.scheme .txt{color:var(--muted);font-size:13px;line-height:1.7;margin:0}
.row{display:flex;align-items:flex-end;gap:22px;flex-wrap:wrap}
.row .cell{display:flex;flex-direction:column;align-items:center;gap:6px}
.row .cap{font-family:var(--mono);font-size:11px;color:var(--dim)}
.stage{border:1px solid var(--line);border-radius:22px;padding:20px 24px;margin:10px 0}
.stage.dark{background:rgba(5,8,23,.72)}
.stage.light{background:#e9edf6}
.stage.light .cap{color:#5a6787}
.stage.light .h3{color:#1b2545}
.stage h3{color:var(--ink)}
.stage.light h3{color:#1b2545}
.scheme-row{display:grid;grid-template-columns:150px 1fr;gap:16px;align-items:center;padding:8px 0}
.scheme-row .lbl{font-size:13px;color:var(--gold)}
.stage.light .scheme-row .lbl{color:#1b2545}
.masks{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.masks .m{display:flex;flex-direction:column;align-items:center;gap:8px}
.masks .cap{font-size:12px;color:var(--muted)}
.tokens{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.tok{display:flex;align-items:center;gap:10px;border:1px solid var(--line);border-radius:15px;padding:8px 12px;background:rgba(9,17,42,.6)}
.tok i{width:22px;height:22px;border-radius:6px;flex:0 0 auto;border:1px solid rgba(255,255,255,.18)}
.tok code{font-family:var(--mono);font-size:11.5px;color:var(--ink)}
.tok span{font-size:11.5px;color:var(--dim);margin-left:auto}
table{width:100%;border-collapse:collapse;margin:8px 0}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);font-size:13px;vertical-align:top}
th{color:var(--muted);font-weight:500;font-size:12px}
td:first-child{white-space:nowrap}
td.mono{font-family:var(--mono);font-size:12px}
ol.q{margin:0;padding-left:22px}
ol.q li{margin:6px 0;color:var(--ink-2)}
.existing{display:flex;align-items:center;gap:26px;flex-wrap:wrap}
.existing .it{display:flex;flex-direction:column;align-items:center;gap:8px}
.existing .cap{font-size:11.5px;color:var(--muted);text-align:center;max-width:220px}
footer{margin-top:40px;color:var(--dim);font-size:12px}
"""


def sized(body: str, px: int, view: int, label: str) -> str:
    """把同一份 SVG 内容按实际像素尺寸内联。"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}" width="{px}" height="{px}" '
        f'role="img" aria-label="{label}">{body}</svg>'
    )


def squircle_path(cx: float, cy: float, r: float, n: float = 4.2, steps: int = 72) -> str:
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        x = cx + r * math.copysign(abs(c) ** (2 / n), c)
        y = cy + r * math.copysign(abs(s) ** (2 / n), s)
        pts.append(f"{f(x)} {f(y)}")
    return "M" + " L".join(pts) + "Z"


def adaptive_demo(scheme: dict, mask: str, uid: str) -> str:
    """背景层 + 前景层叠加，套系统裁切，并画出 72dp 可见圆与 66dp 安全圆。"""
    sid = scheme["id"]
    fg_body = (
        f'<g transform="{fg_transform(scheme["bbox"])}">'
        f'{strip_defs(scheme["fn"]("fg", GLOBAL), GLOBAL)}</g>'
    )
    bg = (
        f'<rect width="108" height="108" fill="url(#{GLOBAL}-bg)"/>'
        f'<rect width="108" height="108" fill="url(#{GLOBAL}-ga)"/>'
        f'<rect width="108" height="108" fill="url(#{GLOBAL}-gb)"/>'
        '<circle cx="22" cy="20" r="1.1" fill="#fff" opacity=".8"/><circle cx="88" cy="18" r=".9" fill="#ffe9b8" opacity=".8"/>'
        '<circle cx="92" cy="64" r=".9" fill="#bfe1ff" opacity=".7"/><circle cx="16" cy="70" r=".9" fill="#bfe1ff" opacity=".7"/>'
    )
    if mask == "circle":
        clip = '<circle cx="54" cy="54" r="36"/>'
    elif mask == "squircle":
        clip = f'<path d="{squircle_path(54, 54, 38)}"/>'
    else:
        clip = '<rect x="6" y="6" width="96" height="96" rx="22"/>'
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 108" width="216" height="216" role="img" '
        f'aria-label="{scheme["name"]} 自适应图标 · {mask} 裁切">'
        f'<clipPath id="{uid}-clip">{clip}</clipPath>'
        f'<g clip-path="url(#{uid}-clip)">{bg}{fg_body}</g>'
        '<circle cx="54" cy="54" r="36" fill="none" stroke="#ffffff" stroke-opacity=".28" stroke-width=".4" '
        'stroke-dasharray="1.2 1.6"/>'
        '<circle cx="54" cy="54" r="33" fill="none" stroke="#8fe08a" stroke-opacity=".75" stroke-width=".5" '
        'stroke-dasharray="2 1.6"/>'
        "</svg>"
    )


def build_board() -> None:
    assets = existing_assets()
    out: list[str] = []
    a = out.append
    a("<!doctype html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n")
    a("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n")
    a("<title>派蒙的冒险笔记 · 应用图标设计稿（待审批）</title>\n")
    a(f"<style>{BOARD_CSS}</style>\n</head>\n<body>\n<div class=\"wrap\">\n")
    # 整页一份渐变定义；所有内联 SVG 引用它，避免重复 id
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" data-defs="1" aria-hidden="true" '
      f'style="position:absolute">{defs(GLOBAL)}</svg>\n')

    a('<header class="top">\n<p class="eyebrow">Paimon\'s Adventure Notes · App Icon</p>\n')
    a("<h1>应用图标设计稿 · 四个方案</h1>\n")
    a('<p><span class="pill">待用户审批</span>　<span class="pill">2027-01-01</span>　'
      '<span class="pill">TASK-ICON-01</span></p>\n')
    a('<p class="lead">全部为原创几何与贝塞尔路径，用色只取设计 token；不含任何角色形象、官方素材、图标库、字体或网络资源。'
      "本轮只出设计稿与效果图，不改生产代码、介绍网页与现有托盘图标。审批通过后另立任务导出各尺寸 PNG / ICO / "
      "自适应图标资源并接入 Android、Windows、网页与 GitHub。</p>\n")
    a('<div class="note">声明：本项目「派蒙的冒险笔记」为个人非商业开源项目（发布者：提瓦特闪光，MIT），'
      "<b>与原神、米哈游及其关联公司无关</b>；不使用官方图片、Logo、角色立绘、音乐或其他官方素材，也不冒充官方。"
      "图标里不出现任何角色形象。</div>\n</header>\n")

    # 1. 四个方案大图
    a("<h2>1 · 四个方案（256px）</h2>\n")
    a('<p class="lead">方案名只是代号，评审看图形本身。每个方案都有四种变体：完整版、32px 以下小尺寸简化版、'
      "Android 自适应前景层、单色版。</p>\n")
    a('<div class="grid4">\n')
    for scheme in SCHEMES:
        body = strip_defs(scheme["fn"]("full", GLOBAL), GLOBAL)
        a(f'<div class="card scheme"><div class="big">{sized(body, 256, CANVAS, scheme["name"] + " 完整版")}</div>'
          f'<h3>{scheme["name"]}</h3><p class="tag">{scheme["tag"]}</p><p class="txt">{scheme["note"]}</p></div>\n')
    a("</div>\n")

    # 2/3. 尺寸阶梯
    for title, cls, desc in [
        ("2 · 实际尺寸阶梯 · 深色底", "dark", "完整版在 256 / 128 / 64 / 48 / 32 / 24 / 16 实际像素下的样子。"
                                                    "这档最容易暴露问题：线条太细、细节太碎，缩到 32px 以下就会糊。"),
        ("3 · 实际尺寸阶梯 · 浅色底", "light", "同一组图标放在浅色背景上，检查圆角边缘与深色底板是否干净。"),
    ]:
        a(f"<h2>{title}</h2>\n<p class=\"lead\">{desc}</p>\n")
        a(f'<div class="stage {cls}">\n')
        for scheme in SCHEMES:
            body = strip_defs(scheme["fn"]("full", GLOBAL), GLOBAL)
            cells = "".join(
                f'<div class="cell">{sized(body, px, CANVAS, f"{scheme["name"]} {px}px")}'
                f'<span class="cap">{px}</span></div>'
                for px in (256, 128, 64, 48, 32, 24, 16)
            )
            a(f'<div class="scheme-row"><div class="lbl">{scheme["name"]}</div><div class="row">{cells}</div></div>\n')
        a("</div>\n")

    # 4. 小尺寸简化版
    a("<h2>4 · 小尺寸简化版（small）</h2>\n")
    a('<p class="lead">给 32px 以下用的版本：去掉星尘、星座连线、笔记横线、书签这类细节，线条加粗，星芒放大。'
      "托盘、任务栏、favicon 用这一版。</p>\n")
    a('<div class="grid2">\n')
    for cls, label in (("dark", "深色底"), ("light", "浅色底")):
        a(f'<div class="stage {cls}"><h3>{label}</h3>\n')
        for scheme in SCHEMES:
            body = strip_defs(scheme["fn"]("small", GLOBAL), GLOBAL)
            cells = "".join(
                f'<div class="cell">{sized(body, px, CANVAS, f"{scheme["name"]} 简化版 {px}px")}'
                f'<span class="cap">{px}</span></div>'
                for px in (64, 48, 32, 24, 16)
            )
            a(f'<div class="scheme-row"><div class="lbl">{scheme["name"]}</div><div class="row">{cells}</div></div>\n')
        a("</div>\n")
    a("</div>\n")

    # 5. Android 自适应
    a("<h2>5 · Android 自适应图标（108dp 画布）</h2>\n")
    a('<p class="lead">背景层铺满 108dp 且共用一份；前景层按各方案外接圆缩到安全区内。'
      "白虚线是 72dp 可见圆，绿虚线是 66dp 安全区——前景的关键图形都在绿圈内，系统做圆形 / 超椭圆 / 圆角方形裁切和视差位移时不会被切到。</p>\n")
    for scheme in SCHEMES:
        a(f'<div class="stage dark"><h3>{scheme["name"]}</h3><div class="masks">\n')
        for mask, cap in (("circle", "圆形裁切"), ("squircle", "超椭圆裁切"), ("rounded", "圆角方形裁切")):
            uid = f"q1-{scheme['id']}-{mask}"
            a(f'<div class="m">{adaptive_demo(scheme, mask, uid)}<span class="cap">{cap}</span></div>\n')
        a("</div></div>\n")

    # 6. 单色版
    a("<h2>6 · 单色版（mono）</h2>\n")
    a('<p class="lead">单色版用 currentColor，透明底：系统托盘、任务栏、着色图标、打印都能用。'
      "这里在深底上取 --ink，浅底上取深蓝，检查剪影是否仍然认得出。</p>\n")
    a('<div class="grid2">\n')
    for cls, label, color in (("dark", "深色底 · #eef3ff", "#eef3ff"), ("light", "浅色底 · #0a1634", "#0a1634")):
        a(f'<div class="stage {cls}"><h3>{label}</h3>\n')
        for scheme in SCHEMES:
            body = scheme["fn"]("mono", GLOBAL)
            cells = "".join(
                f'<div class="cell"><span style="color:{color}">{sized(body, px, CANVAS, f"{scheme["name"]} 单色 {px}px")}</span>'
                f'<span class="cap">{px}</span></div>'
                for px in (64, 32, 24, 16)
            )
            a(f'<div class="scheme-row"><div class="lbl">{scheme["name"]}</div><div class="row">{cells}</div></div>\n')
        a("</div>\n")
    a("</div>\n")

    # 7. 现有资产对照
    a("<h2>7 · 与现有品牌资产的关系</h2>\n")
    a('<p class="lead">左边是现在已经在用的三件图形（只读提取，未改动）：介绍网页导航栏的金色五角星描边、'
      "网页首屏的星图插画、桌面托盘的程序化图标（按 <code>desktop/src/icon.rs</code> 的算法重绘）。"
      "右边是各方案与它们的衔接。</p>\n")
    a('<div class="grid2">\n<div class="stage dark"><h3>现有资产（未改动）</h3><div class="existing">\n')
    if assets["brand"]:
        a(f'<div class="it">{assets["brand"]}<span class="cap">网页导航栏 · 金色五角星描边 26px</span></div>\n')
    if assets["hero"]:
        hero = assets["hero"].replace('class="starmap"', "").replace('width="520"', "").replace('height="520"', "")
        hero = re.sub(r"<svg ", '<svg width="200" height="200" ', hero, count=1)
        a(f'<div class="it">{hero}<span class="cap">网页首屏 · 星图与冒险笔记插画</span></div>\n')
    tray32 = tray_icon_svg(32)
    a(f'<div class="it">{tray32}<span class="cap">桌面托盘 · 深蓝圆盘 + 四角星 32px</span></div>\n')
    tray16 = tray32.replace('width="32" height="32"', 'width="16" height="16"')
    a(f'<div class="it">{tray16}<span class="cap">同上 16px</span></div>\n')
    a("</div></div>\n")
    a('<div class="stage dark"><h3>衔接说明</h3>\n<table>\n'
      "<tr><th>方案</th><th>接的是哪一件</th><th>怎么接</th></tr>\n"
      "<tr><td>A 星图笔记</td><td>网页首屏插画</td><td>沿用「打开的书 + 星点连线 + 星芒」的组合，把插画里最核心的两个意象压进一个图标</td></tr>\n"
      "<tr><td>B 星芒罗盘</td><td>桌面托盘图标</td><td>同一颗四角星，加一圈星轨；托盘图标可以平滑换成这一版，桌面与手机观感一致</td></tr>\n"
      "<tr><td>C 星辰笔记</td><td>网页导航栏五角星</td><td>五角星比例与导航栏那颗一致（外 / 内 = 1 : 0.44），从描边改填充</td></tr>\n"
      "<tr><td>D 羽笔星尘</td><td>网页首屏插画</td><td>沿用插画里的羽毛笔方向（右上到左下），换成填充剪影并加粗</td></tr>\n"
      "</table>\n"
      '<p class="lead">四套都没有引入新图形语言，可以单独用，也可以挑一个做主图标、另一个做托盘 / favicon 的配套。</p>\n'
      "</div>\n</div>\n")

    # 8. 用色与约束
    a("<h2>8 · 用色与约束</h2>\n")
    a('<div class="tokens">\n')
    for name, value, use in [
        ("--gold", GOLD, "星芒 / 五角星 / 书页描边"), ("--gold-deep", GOLD_DEEP, "书签 / 笔杆"),
        ("--sky", SKY, "右页描边 / 星轨 / 星座线"), ("--violet", VIOLET, "星座第三颗星点"),
        ("--ink", INK, "单色版（深底）"), ("--bg-0", BG0, "底板渐变下端"),
        ("--bg-2", BG2, "底板渐变上端"), ("--page", PAGE_TOP, "书页 / 封面渐变"),
    ]:
        a(f'<div class="tok"><i style="background:{value}"></i><code>{name}</code><span>{use}</span></div>\n')
    a("</div>\n")
    a('<div class="note"><b>检查项</b>：① 原创几何与贝塞尔路径，无角色形象、无官方素材、无图标库 / 字体 / CDN；'
      "② 用色只取设计 token，未新增主色；③ 前景层关键图形落在 66dp 安全区内；"
      "④ 完整版 / 小尺寸版 / 自适应前景层 / 单色版四变体齐全；⑤ 16px 与 32px 下主体可辨认（见第 2、4、6 节）。</div>\n")

    # 9. 待审批
    a("<h2>9 · 待审批问题</h2>\n<ol class=\"q\">\n")
    for q in [
        "选哪个方案做主图标？A 最贴定位，B 最稳最统一，C 最像「图标」，D 最有辨识度但小尺寸最吃力。",
        "主图标之外要不要留一套配套？比如主图标用 A，托盘与 favicon 用 B（两者共用四角星与深蓝底）。",
        "完整版要不要再收一点？A 的完整版在 64px 以上才好看；如果桌面与手机都以大图标为主，完整版可以保留全部细节。",
        "Android 传统图标（mipmap PNG，API 25 及以下）用完整版还是简化版？默认用完整版 512 缩到 48 / 72 / 96 / 144。",
        "单色版是否够用？托盘在 Windows 上是 16 / 20 / 24 / 32px，任务栏是 16 / 24 / 32px，现状托盘用四角星圆盘（方案 B 的单色剪影可直接接）。",
    ]:
        a(f"<li>{q}</li>\n")
    a("</ol>\n")

    a('<footer>派蒙的冒险笔记 · 应用图标设计稿 v0.1 · 2027-01-01 · 待用户审批 · '
      "本项目与原神、米哈游及其关联公司无关，不使用官方素材 · 图形全部原创</footer>\n")
    a("</div>\n</body>\n</html>\n")
    (OUT / "icon-board.html").write_text("".join(out), encoding="utf-8", newline="\n")


def main() -> None:
    names = build_svg_files()
    build_board()
    print(f"svg: {len(names)} 个 -> {SVG_DIR}")
    for name in names:
        print(f"  {name}  {(SVG_DIR / name).stat().st_size} B")
    board = OUT / "icon-board.html"
    print(f"board: {board}  {board.stat().st_size} B")


if __name__ == "__main__":
    main()
