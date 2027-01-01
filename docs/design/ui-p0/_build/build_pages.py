# -*- coding: utf-8 -*-
"""生成 P0 效果图的 17 个独立 HTML 与 gallery.html。

用法（仓库根目录）：
    ./.venv/Scripts/python.exe docs/design/ui-p0/_build/build_pages.py
生成结果全部写在 docs/design/ui-p0/ 下；不触碰其它目录。
"""
import sys
from pathlib import Path
from html import escape

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ui  # noqa: E402
import mobile  # noqa: E402
import desktop  # noqa: E402

OUT = ui.OUT

MOBILE_META = {
    "m01": ("星图首页", "常规态：星图 + 今日任务浮卡（回响待重做 2 题 · 热身小练 5 题 · 冒险沙漏 25 分钟）"),
    "m02": ("星点详情抽屉", "常规态：选中「动量守恒」，底部抽屉展开（星图让位并保留选中星点与连线）"),
    "m03": ("手机笔记", "笔记流：个人批注 + 错题记录 + AI 增补草稿 diff 预览（待确认）"),
    "m04": ("问派蒙浮层", "对话中（AI 已配置 · 本地 API）：上下文 chip + AI 生成标与依据 + 建议动作四枚"),
    "m05": ("拍照批改 · 取景与提交", "多页连拍：第 2 页取景中，识别器 mock · 置信度 0.00 原样标注"),
    "m06": ("批改结果总览", "有评分细则（给分）含 1 项存疑：4 / 8 分 · 存疑 2 分待定；「存入回响」按概念扩展置灰"),
    "m07": ("逐采分点批阅", "存疑待定：「碰后共速的说明」· 我来定（步进 1 分 / 给 2·1·0 分）"),
    "m08": ("刷题模式（专注态）", "做题中：3 / 10 · 04:12 · 已选 B；星点归零、导航收起、全屏唯一金色 = 进度线金点"),
    "m09": ("冒险沙漏 · 计时器（专注态）", "计时中：剩余 18:20 / 本轮 25:00 · 已专注 6:40；暂停 / 结束；全屏唯一金色 = 环上 3px 当前点"),
}
DESKTOP_META = {
    "d01": ("控制中心总览", "已连接服务端 · 有待办：待审 3 / 失败任务 1 / 上次备份 昨天 03:12；能力清单只列已实现能力"),
    "d02": ("知识星图工作台", "星图视图 · 选中「动量守恒」；批量加入选题单 / 批量组卷按概念扩展置灰；三视图接口未开放"),
    "d03": ("电脑端笔记页（无仿书页特效）", "左页总库只读 / 右页个人笔记可写 + AI 改写 diff 预览待确认；中缝 1px 竖线 + 3px 金点；未连接服务端"),
    "d04": ("问派蒙侧栏", "常驻 380px 右侧栏 · 对话中（本地 API 已配置）· 个人笔记选中高亮 +「就这个问」；未连接服务端"),
    "d05": ("数据上传 / 导入", "拖拽区空闲 + 文件队列（201 / 200 复用 / 上传中 / 415 / 413）+ 导入包 dry-run 通过 + 批次树（含 failed 页）"),
    "d06": ("录入校对工位", "条目 2 / 3 · 已校对（edited）：字段圆点部分已灭、部分仍亮；题号框「人工框选」；状态只读"),
    "d07": ("把关台审核", "待审列表（摘要待补）+ 决定面板（admin 阿星、非提交人 → 通过 / 修改后通过 / 驳回可用；存疑下架置灰）"),
    "d08": ("批阅台", "逐采分点工作区：含 1 项存疑待人工定夺（AI 生成 · 待复核）+ 批阅笺与回写区"),
}


def build_pages():
    written = []
    for key, title, fn in mobile.PAGES:
        html = ui.page_html(title, "p0-m", fn())
        path = OUT / f"mobile-{key}.html"
        path.write_text(html, encoding="utf-8")
        written.append(path.name)
    for key, title, fn in desktop.PAGES:
        html = ui.page_html(title, "p0-d", fn())
        path = OUT / f"desktop-{key}.html"
        path.write_text(html, encoding="utf-8")
        written.append(path.name)
    return written


def board_card(key, prefix, title, state, scale, w, h, kind):
    label = title.split(" ", 1)[-1]
    num = title.split(" ", 1)[0]
    cw, ch = int(round(w * scale)), int(round(h * scale))
    return (
        f'<div class="card">'
        f'<a href="{prefix}-{key}.png" title="打开 {escape(title)} 的 PNG 原图"><img class="shot" src="{prefix}-{key}.png" '
        f'width="{cw}" height="{ch}" alt="{escape(title)} 效果图"></a>'
        f'<div class="cap"><div class="id">{escape(num)} <span>{escape(label)}</span></div>'
        f'<div class="st">{escape(state)}</div>'
        f'<div class="links"><a href="{prefix}-{key}.png">PNG</a><a href="{prefix}-{key}.html">HTML</a></div></div></div>'
    )


def build_gallery():
    m_cards = "".join(
        board_card(k, "mobile", title, MOBILE_META[k][1], 0.56, 390, 844, "m")
        for k, title, _ in mobile.PAGES
    )
    d_cards = "".join(
        board_card(k, "desktop", title, DESKTOP_META[k][1], 0.42, 1440, 900, "d")
        for k, title, _ in desktop.PAGES
    )
    css = """
*{box-sizing:border-box}
body{margin:0;padding:30px 36px 70px;color:#eef3ff;background:
 radial-gradient(900px 620px at 8% -6%,rgba(48,84,190,.5),transparent 62%),
 radial-gradient(820px 560px at 96% 2%,rgba(103,66,190,.36),transparent 58%),
 radial-gradient(900px 700px at 50% 108%,rgba(26,92,160,.32),transparent 60%),
 linear-gradient(180deg,#050817,#081129 46%,#0a1634);
 font-family:"Noto Sans SC","Microsoft YaHei",system-ui,sans-serif;font-size:14.5px;line-height:1.75;min-height:100vh}
h1,h2{font-family:"Noto Serif SC","Songti SC","STSong",Georgia,SimSun,serif;line-height:1.25;margin:0}
h1{font-size:30px}h2{font-size:21px;margin:34px 0 4px}
.lede{color:#c8d5f4;max-width:1100px;margin:8px 0 0}
.pending{display:inline-block;margin-top:14px;padding:5px 13px;border-radius:999px;border:1px solid rgba(255,217,138,.55);color:#ffd98a;background:rgba(255,217,138,.1);font-size:12px}
h2 small{font-size:12px;color:#7f8fbd;font-weight:400;margin-left:10px}
.wrap{display:flex;flex-wrap:wrap;gap:20px;margin-top:14px}
.card{display:block;width:fit-content;color:inherit;background:rgba(15,27,62,.5);border:1px solid rgba(124,196,255,.16);border-radius:18px;padding:12px;transition:.2s}
.card:hover{border-color:rgba(255,217,138,.4);background:rgba(20,36,78,.6)}
.shot{display:block;border-radius:10px;background:#050817;border:1px solid rgba(124,196,255,.35);height:auto;max-width:none}
.cap{padding:9px 4px 2px;max-width:600px}
.cap .id{font-family:"Noto Serif SC","Songti SC",SimSun,serif;font-size:15px;font-weight:700;color:#ffd98a}
.cap .id span{font-weight:600;color:#eef3ff}
.cap .st{font-size:12px;line-height:1.6;color:#aebbe0;margin-top:3px}
.cap .links{margin-top:5px;display:flex;gap:12px}
.cap .links a{font-size:11.5px;color:#7cc4ff;text-decoration:none;border-bottom:1px solid rgba(124,196,255,.4)}
.foot{margin-top:30px;color:#7f8fbd;font-size:12px;line-height:1.7}
"""
    body = (
        '<h1>派蒙的冒险笔记 · P0 效果图（待审批）</h1>'
        '<p class="lede">手机端 M-01～M-09（9 张）与电脑端 D-01～D-08（8 张）。本页是可点击总览：'
        '每张缩略图是该页 PNG 的等比缩放；点缩略图看原图，点「HTML」打开可复现的单页原型。'
        '全部图形为 CSS 几何与内联 SVG 原创绘制，示例数据自编虚构，不含真实教辅内容、真实用户数据或官方素材。</p>'
        '<div class="pending">本目录为待审 P0 效果图，审批前不用于生产 UI 实现 · 总体方案 · 2026-12-30 审核通过</div>'
        f'<h2>手机端 M-01 ～ M-09 <small>390×844 逻辑像素，PNG 为 @2x：780×1688 · {len(mobile.PAGES)} 张</small></h2>'
        f'<div class="wrap">{m_cards}</div>'
        f'<h2>电脑端 D-01 ～ D-08 <small>1440×900 逻辑像素，PNG 为 @2x：2880×1800 · {len(desktop.PAGES)} 张</small></h2>'
        f'<div class="wrap">{d_cards}</div>'
        '<p class="foot">「派蒙的冒险笔记（Paimon\'s Adventure Notes）」为个人非商业开源项目（发布者：提瓦特闪光，MIT），'
        '与原神、米哈游及其关联公司无关；不使用官方图片、Logo、角色立绘、音乐或其他官方素材。'
        '索引、偏差与待确认点见同目录 README.md。</p>'
    )
    html = (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<title>派蒙的冒险笔记 · P0 效果图总览（待审批）</title>\n<style>' + css + '</style>\n</head>\n<body>\n'
        + body + '\n</body>\n</html>\n'
    )
    (OUT / "gallery.html").write_text(html, encoding="utf-8")
    return "gallery.html"


if __name__ == "__main__":
    names = build_pages()
    g = build_gallery()
    print("generated:", len(names), "pages +", g)
    for n in names:
        print(" -", n)
