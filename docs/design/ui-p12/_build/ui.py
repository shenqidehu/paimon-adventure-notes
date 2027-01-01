# -*- coding: utf-8 -*-
"""P1/P2 效果图公共片段（docs/design/ui-p12/_build）。

只被 build_pages.py 调用；生成结果是静态、自包含的 HTML（内联 design-system.css + p12.css）。
所有演示数据均为自编虚构：知识点用通用物理名词，题目、采分点、账号、ID、哈希均为占位示例。
本文件不含任何生产 UI 代码；样式 token 来自 ../ui-overall/design-system.css（只读、不改值）。
"""
from pathlib import Path
from html import escape

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
ROOT = OUT.parents[2]  # Q1
DS_CSS = (ROOT / "docs" / "design" / "ui-overall" / "design-system.css").read_text(encoding="utf-8")
P12_CSS = (OUT / "assets" / "p12.css").read_text(encoding="utf-8")

PLAN_LINE = "总体方案 · 2026-12-30 审核通过"


def page_html(title, body_class, body, extra_style="", pending="P1/P2 效果图 · 待审批"):
    css = DS_CSS + "\n/* ===== P1/P2 适配层 ===== */\n" + P12_CSS
    if extra_style:
        css += "\n/* ===== 本页专属 ===== */\n" + extra_style
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)} · 派蒙的冒险笔记 P1/P2 效果图（待审批）</title>\n"
        "<style>\n" + css + "\n</style>\n</head>\n"
        f'<body class="{body_class}">\n' + body + "\n</body>\n</html>\n"
    )


# ------------------------------------------------------------------ 公共内联 SVG（原创几何）
STAR4 = ('<svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor" aria-hidden="true">'
         '<path d="M12 1.5c.7 6.1 4.4 9.8 10.5 10.5-6.1.7-9.8 4.4-10.5 10.5C11.3 16.4 7.6 12.7 1.5 12 7.6 11.3 11.3 7.6 12 1.5z"/></svg>')
SEARCH_SVG = ('<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">'
              '<circle cx="11" cy="11" r="6"/><path d="M16 16l4.5 4.5"/></svg>')
EDIT_SVG = ('<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">'
            '<path d="M4 20l4-1 10-10-3-3L5 16z"/></svg>')
CHECK_SVG = ('<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
             '<path d="M5 12.5l4.5 4.5L19 6.5"/></svg>')
SPARK_SVG = ('<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" aria-hidden="true">'
             '<path d="M12 3l1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7z"/><path d="M18.5 15.5l.7 2.3 2.3.7-2.3.7-.7 2.3-.7-2.3-2.3-.7 2.3-.7z"/></svg>')


# ------------------------------------------------------------------ 手机公共件
def m_status(time="22:41", who="本地档案 · 未登录"):
    return (
        f'<div class="statusbar"><span>{time}</span>'
        f'<span class="plan">{PLAN_LINE}</span>'
        f'<span class="who">{who}</span></div>'
    )


_TAB_SVGS = {
    "星图": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="6" cy="8" r="1.6"/><circle cx="18" cy="6" r="1.6"/><circle cx="12" cy="16" r="1.6"/><path d="M6 8l12-2M6 8l6 8M18 6l-6 10"/></svg>',
    "万卷库": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M5 5h10a3 3 0 0 1 3 3v11H8a3 3 0 0 1-3-3z"/><path d="M18 8h2v11H10"/></svg>',
    "回响": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M4 12a8 8 0 0 1 14-5"/><path d="M20 12a8 6 0 0 1-14 5"/><path d="M18 3v4h-4M6 21v-4h4"/></svg>',
    "我的行囊": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M6 8h12l-1 12H7z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/></svg>',
}
_TAB_LABELS = {"星图": "知识星图", "万卷库": "万卷库", "回响": "回响", "我的行囊": "我的行囊"}


def m_tabbar(active="星图"):
    """底部 5 项：知识星图 / 万卷库 / [中央「拍」占位] / 回响 / 我的行囊。"""
    def tab(key):
        return f'<div class="tab{" on" if key == active else ""}">{_TAB_SVGS[key]}{_TAB_LABELS[key]}</div>'
    return (
        '<div class="tabbar">' + tab("星图") + tab("万卷库")
        + '<div class="tab" style="width:74px"></div>' + tab("回响") + tab("我的行囊") + "</div>"
    )


def m_shot():
    return (
        '<div class="shot"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
        'stroke-linecap="round"><path d="M4 8h3l1.5-2h7L17 8h3v10H4z"/><circle cx="12" cy="13" r="3.2"/></svg>拍</div>'
    )


def m_phone(body, status_time="22:41", who="本地档案 · 未登录", tab=True, shot=True, focus=False, active="星图", full=False):
    cls = "phone focus" if focus else "phone"
    if full:
        cls += " full"
    inner = m_status(status_time, who) + '<div class="phone-body">' + body + "</div>"
    if tab and not focus:
        inner += m_tabbar(active)
    if shot and not focus:
        inner += m_shot()
    return f'<div class="{cls}">' + inner + "</div>"


def m_backbar(title, right="", back="‹"):
    """手机二级页顶栏：返回 / 标题 / 右侧小件。"""
    return (
        f'<div class="appbar"><span class="back">{back}</span>'
        f'<h3 class="serif t20">{title}</h3>{right}</div>'
    )


def m_bottom_action(inner):
    """手机页面底部固定动作条（phone-body 内绝对定位）。"""
    return f'<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;gap:8px">{inner}</div>'


def checks5(items):
    """校验五项小标：items = [(短名, 状态)]，状态 ok / bad / na。"""
    return '<span class="checks5">' + "".join(
        f'<span class="{s}">{n}{" ✓" if s == "ok" else (" ✕" if s == "bad" else " —")}</span>' for n, s in items
    ) + "</span>"


# ------------------------------------------------------------------ 电脑公共件
NAV = [
    ("学习", [("知识星图", "18"), ("万卷库", "6"), ("卷轴工坊", "1"), ("电脑端笔记页", None), ("批阅台", "2")]),
    ("个人", [("回响", "4"), ("我的行囊", "3")]),
    ("数据处理", [("数据上传 / 导入", None), ("录入校对工位", None), ("把关台", "3"), ("出处簿", "12"), ("教学路径配置", None)]),
    ("后台", [("控制中心", None), ("知识库管理", None), ("题库管理", None), ("账户与角色", None), ("任务队列", "1"), ("备份与恢复", None)]),
]


def d_sidebar(active="控制中心"):
    parts = ['<div class="sidebar">']
    for grp, items in NAV:
        parts.append(f'<div class="grp">{grp}</div>')
        for name, count in items:
            on = " on" if name == active else ""
            n = f'<span class="n">{count}</span>' if count else ""
            parts.append(f'<div class="it{on}">{name}{n}</div>')
    parts.append('<div class="foot">本地档案 · 已连接服务端<br>问派蒙 · 本地 API 已配置<br>自建实例 · 不推送主库</div>')
    parts.append("</div>")
    return "".join(parts)


D_NAV = {name for _, items in NAV for name, _ in items}


def d_titlebar(section, conn="已连接服务端", tag="P1 效果图 · 待审批"):
    return (
        '<div class="win-titlebar"><span class="dots"><i></i><i></i><i></i></span>'
        f"<span>派蒙的冒险笔记 · 控制中心 · {section}</span>"
        f'<span class="right"><span class="pill gold">{tag}</span>'
        f'<span class="pill plain">1440×900</span><span class="dim">{conn}</span></span></div>'
    )


def d_status(items, plan=True):
    s = "".join(f"<span>{x}</span>" for x in items)
    if plan:
        s += f'<span class="plan">{PLAN_LINE}</span>'
    return f'<div class="statusline">{s}</div>'


def d_win(section, active, main_inner, items, conn="已连接服务端", plan=True, body_class="", tag="P1 效果图 · 待审批", overlay=""):
    """main_inner 为 .main 内部的全部内容（main-head + … + toolbar + 内容）。overlay 位于 .win 内、win-body 之后。"""
    assert active is None or active in D_NAV, active
    body = "" if active is None else d_sidebar(active)
    return (
        f'<div class="win {body_class}">' + d_titlebar(section, conn, tag)
        + '<div class="win-body">' + body
        + '<div class="main dense">' + main_inner + d_status(items, plan) + "</div></div>" + overlay + "</div>"
    )


def d_head(crumb, title, tools="", extra=""):
    return (
        f'<div class="main-head"><span class="crumb">{crumb}</span><h3>{title}</h3>{extra}'
        f'<span class="tools">{tools}</span></div>'
    )


def d_toolbar(inner):
    return f'<div class="toolbar">{inner}</div>'


def d_pad(inner, style=""):
    return f'<div class="d-pad" style="{style}">{inner}</div>'


def tag(text, tone=""):
    return f'<span class="tag {tone}">{text}</span>'


def pill(text, tone=""):
    return f'<span class="pill {tone}">{text}</span>'


def btn(text, tone="btn-ghost", size="sm", style=""):
    cls = f"btn {size} {tone}".strip()
    st = f' style="{style}"' if style else ""
    return f'<span class="{cls}"{st}>{text}</span>'


def col(inner):
    """把一列里的多个面板包成一个 grid 子项（否则每个面板都会各占一个格子）。"""
    return f'<div style="min-width:0">{inner}</div>'
