# -*- coding: utf-8 -*-
"""手机端 P1/P2 效果图（M-10～M-18）的页面片段。全部演示内容自编虚构。

每个页面函数返回 .phone 外壳 HTML；PAGES 列出 9 个代表态 + 7 个关键状态（共 16 张 PNG）。
所有样式类来自 ui-overall/design-system.css 与 assets/p12.css；内联 SVG 均为原创几何。
"""
from ui import (m_phone, m_backbar, m_bottom_action, checks5, SEARCH_SVG, EDIT_SVG,
                CHECK_SVG, SPARK_SVG, STAR4)


# ================================================================== M-10 星卡翻卡（P1）
def m10():
    body = f'''
<div class="focusbar"><span class="exit">退出</span><span class="mid">星卡 · 3 / 8</span><span class="tm">02:18</span></div>
<div style="padding:0 16px"><div class="pline2"><i class="cur" style="left:29%"></i></div></div>
<div style="padding:10px 16px 0;display:flex;flex-direction:column;height:calc(100% - 50px)">
  <div class="row between" style="padding:0 2px">
    <span class="sub">动量守恒 · 星卡组</span>
    <span class="pill gold">正面 · 问题</span>
  </div>
  <div class="starcard big" style="margin-top:10px;flex:1 1 auto;display:flex;flex-direction:column;justify-content:center;min-height:0">
    <div class="k" style="text-align:left">题型卡 · 碰撞中的动量守恒</div>
    <div class="q" style="text-align:center;margin-top:16px">“碰撞”类题目，<br>第一步该先看什么？</div>
    <p class="sub" style="margin:20px 0 0;text-align:center">先在心里答一遍，再翻面核对</p>
    <span class="sp"></span>
  </div>
  <div class="row between" style="margin:12px 2px 0">
    <span class="sub">本组 8 张 · 已记住 2 · 待记 6</span>
    <span class="sub mono">第 3 张</span>
  </div>
  <div class="btn-row fill" style="gap:8px;margin:12px 0 20px">
    <span class="btn btn-ghost">先跳过 · 记为待记</span>
    <span class="btn btn-primary">翻面看答案</span>
  </div>
</div>'''
    return m_phone(body, status_time="22:50", who="专注态 · 屏幕常亮", focus=True, full=True)


def m10_back():
    body = f'''
<div class="focusbar"><span class="exit">退出</span><span class="mid">星卡 · 3 / 8</span><span class="tm">02:34</span></div>
<div style="padding:0 16px"><div class="pline2"><i class="cur" style="left:29%"></i></div></div>
<div style="padding:10px 16px 0;display:flex;flex-direction:column;height:calc(100% - 50px)">
  <div class="row between" style="padding:0 2px">
    <span class="sub">动量守恒 · 星卡组</span>
    <span class="pill plain">背面 · 答案</span>
  </div>
  <div class="starcard big" style="margin-top:10px;flex:1 1 auto;display:flex;flex-direction:column;justify-content:center;min-height:0">
    <div class="k" style="text-align:left">背面 · 题型卡「碰撞中的动量守恒」</div>
    <div class="t135" style="color:var(--muted);margin-top:12px">问：“碰撞”类题目，第一步该先看什么？</div>
    <div class="a" style="margin-top:8px">先看动量：选系统 → 判外力 → 定正方向。</div>
    <div class="hr2" style="margin:14px 0"></div>
    <div class="row" style="gap:6px;align-items:flex-start;font-size:12.5px;line-height:1.65;color:var(--muted)">
      <span class="pill plain" style="flex:0 0 auto">易错</span>
      <span>把「内力远大于外力」当成「合外力为零」；漏判地面摩擦；不先规定正方向。</span>
    </div>
    <div class="row" style="gap:6px;align-items:flex-start;font-size:12.5px;line-height:1.65;color:var(--muted);margin-top:8px">
      <span class="pill plain" style="flex:0 0 auto">依据</span>
      <span>题型卡 v2 · 自编示例 · 归纳依据 3 题</span>
    </div>
    <span class="sp"></span>
  </div>
  <div class="row between" style="margin:12px 2px 0">
    <span class="sub">本组 8 张 · 已记住 2 · 待记 6</span>
    <span class="sub mono">02:34</span>
  </div>
  <div class="btn-row fill" style="gap:8px;margin:12px 0 20px">
    <span class="btn btn-ghost">再翻一次</span>
    <span class="btn btn-primary">记住了</span>
  </div>
</div>'''
    return m_phone(body, status_time="22:50", who="专注态 · 屏幕常亮", focus=True, full=True)


# ================================================================== M-11 热身小练（P1）
def m11():
    body = '''
<div class="focusbar"><span class="exit">退出</span><span class="mid">热身小练 · 2 / 5</span><span class="tm">01:06</span></div>
<div style="padding:0 16px"><div class="pline2"><i class="cur" style="left:38%"></i></div></div>
<div style="padding:10px 16px 0;display:flex;flex-direction:column;height:calc(100% - 50px)">
  <div class="row wrap" style="gap:6px">
    <span class="pill sky">基础题</span><span class="pill plain">物理 · 动量</span><span class="pill plain">限时 8:00</span>
    <span class="pill plain" style="margin-left:auto">不计入掌握度</span>
  </div>
  <div class="stem" style="font-size:18.5px;line-height:1.82;margin-top:12px">质量为 1 kg 的小球以 4 m/s 的速度水平撞上竖直墙壁，反弹后速度大小为 3 m/s。取水平向右为正，碰撞过程中小球的动量变化量为（　　）</div>
  <div class="col" style="gap:8px;margin-top:14px">
    <div class="opt on"><span class="k2">A</span>−7 kg·m/s</div>
    <div class="opt"><span class="k2">B</span>−1 kg·m/s</div>
    <div class="opt"><span class="k2">C</span>1 kg·m/s</div>
    <div class="opt"><span class="k2">D</span>7 kg·m/s</div>
  </div>
  <div class="card s" style="margin-top:12px;border-style:dashed">
    <div class="row between"><span class="k">本题草稿 · 已存本机（选 A）</span><span class="sub mono">01:06</span></div>
    <div class="sub" style="margin-top:2px">取向右为正：p₀ = +4，p = −3 → Δp = −7 kg·m/s</div>
  </div>
  <div class="smallnote" style="margin:10px 0 0;text-align:center">热身小练 · 从基础题里随机抽 5 题 · 交卷后给一行小结</div>
  <div style="margin-top:auto">
    <div class="focus-actions" style="padding-left:0;padding-right:0"><span>‹ 上一题</span><span class="mid2">标记存疑</span><span>下一题 ›</span></div>
  </div>
</div>'''
    return m_phone(body, status_time="22:54", who="专注态 · 屏幕常亮", focus=True, full=True)


def m11_summary():
    ring = ('<svg class="ring" width="92" height="92" viewBox="0 0 92 92" aria-hidden="true">'
            '<circle class="trk" cx="46" cy="46" r="38"/>'
            '<circle class="val" cx="46" cy="46" r="38" stroke-dasharray="191 239" transform="rotate(-90 46 46)"/>'
            '<text x="46" y="51" text-anchor="middle" font-size="19" font-weight="700">4 / 5</text></svg>')
    rows = [
        ("1", "动量变化量 · 矢量方向", "ok", "对", ""),
        ("2", "碰撞中的动量守恒", "ok", "对", ""),
        ("3", "反冲的速度比", "ok", "对", ""),
        ("4", "碰撞中的动能损失", "danger", "错", '<span class="btn xs btn-ghost">加入回响</span>'),
        ("5", "碰后共速的动量", "ok", "对", ""),
    ]
    row_html = "".join(
        f'<div class="row2" style="padding:5px 0"><span class="mono dim" style="width:14px">{n}</span>'
        f'<div class="tx"><div class="t1">{t}</div></div>'
        f'<span class="pill {tone}">{word}</span>{act}</div>'
        for n, t, tone, word, act in rows
    )
    body = f'''
{m_backbar("热身小练 · 小结", '<span class="pill ok">已完成</span>')}
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:8px">
  <div class="card m" style="padding:12px;display:flex;align-items:center;gap:14px">
    {ring}
    <div class="grow">
      <div class="k">本次正确率</div>
      <div class="row" style="align-items:baseline;gap:4px"><b class="serif" style="font-size:28px">4</b><span class="sub">/ 5 题 · 基础题</span></div>
      <div class="sub">用时 03:12 · 平均 38 秒 / 题</div>
      <div class="row wrap" style="gap:5px;margin-top:4px"><span class="pill ok">对 4</span><span class="pill danger">错 1</span><span class="pill plain">限时 8:00</span></div>
    </div>
  </div>
  <div class="card m" style="padding:8px 12px 4px">
    <div class="section-h"><h4>逐题</h4><span class="more">自编示例 · 5 题</span></div>
    <div class="lst">{row_html}</div>
  </div>
  <div class="card m" style="border-color:rgba(255,184,92,.4);padding:10px 12px">
    <div class="row between"><span class="pill warn">错题 · 第 4 题</span><span class="sub">碰撞中的动能损失</span></div>
    <p class="t135" style="margin:6px 0 4px;font-size:13px">质量为 2 kg 的物块以 3 m/s 向右运动，撞墙后以 2 m/s 向左弹回。取向右为正，碰撞前后动能减少了多少？</p>
    <p class="sub" style="margin:0">你答：0 J　正确：5 J（ΔEₖ = ½×2×(3²−2²)）</p>
    <div class="note-line" style="margin-top:8px;padding:6px 9px;font-size:11.5px">错因：动能是标量，但速度反向要先带符号——漏了方向，把末速度直接当 +2 m/s。</div>
    <div class="btn-row fill" style="gap:8px;margin-top:8px"><span class="btn sm btn-ghost">看解析</span><span class="btn sm btn-primary">加入回响</span></div>
  </div>
  <div class="btn-row fill" style="gap:8px">
    <span class="btn btn-ghost">再来一组</span>
    <span class="btn btn-ghost">回到今日任务</span>
  </div>
  <p class="smallnote" style="text-align:center;margin:0">热身小练不计入掌握度；错题可加入回响从第 1 阶重做。</p>
</div>'''
    return m_phone(body, status_time="22:58", who="本地档案 · 阿星（虚构）", tab=False, shot=False, full=True)


# ================================================================== M-12 万卷库 · 题型卡（P1）
def m12():
    rows = [
        ("gold", "碰撞中的动量守恒", "考频 高 · 掌握 62% · v2", '<span class="btn xs btn-ghost">收起</span>'),
        ("sky", "爆炸与反冲模型", "考频 中 · 掌握 35% · v1", '<span class="pill plain">已通过</span>'),
    ]
    rows2 = [
        ("sky", "轻绳连接体的机械能守恒", "考频 高 · 掌握 48% · v1", '<span class="pill plain">已通过</span>'),
        ("sky", "传送带中的功能关系", "考频 中 · 掌握 21% · v1", '<span class="pill plain">已通过</span>'),
    ]
    rows3 = [
        ("sky", "单摆周期与图像", "考频 中 · 掌握 71% · v2", '<span class="pill plain">已通过</span>'),
        ("dim", "弹簧振子的能量", "考频 低 · 草稿未发布 · v1", '<span class="pill plain">草稿</span>'),
    ]

    def lst(rs):
        return "".join(
            f'<div class="row2" style="padding:5px 0"><span class="dot {c}" style="margin-top:6px"></span>'
            f'<div class="tx"><div class="t1">{t}</div><div class="t2">{s}</div></div>{r}</div>'
            for c, t, s, r in rs
        )
    body = f'''
<div class="appbar"><h3 class="serif t20">万卷库 · 题型卡</h3><span class="iconbtn sm">{SEARCH_SVG}</span></div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px">
  <div class="row between">
    <div class="seg"><span class="on">按知识点</span><span>按思考方式</span></div>
    <span class="sub">物理 · 6 张</span>
  </div>
  <div class="row wrap" style="gap:5px">
    <span class="chip" style="border-color:rgba(255,217,138,.5);color:var(--gold)">动量守恒 ×</span>
    <span class="chip">机械能守恒</span><span class="chip">简谐运动</span><span class="chip">数学</span>
  </div>
  <div class="card m" style="border-color:rgba(255,217,138,.35);padding:11px 12px">
    <div class="row between"><span class="row" style="gap:5px"><span class="pill gold">在学</span><span class="pill ok">已通过</span></span><span class="sub">考频 高 · 难度 中</span></div>
    <h4 class="serif" style="font-size:17px;margin-top:5px">碰撞中的动量守恒</h4>
    <p class="sub" style="margin:2px 0 0">题眼：作用时间极短；只给初末速度或求共同速度。</p>
    <div class="row wrap" style="gap:4px;margin-top:6px"><span class="chip">守恒思想</span><span class="chip">模型建构</span><span class="chip">适用：选择 · 解答</span></div>
    <div class="row between" style="margin-top:8px">
      <span class="row" style="gap:5px"><span class="pill violet">AI 生成</span><span class="sub">归纳 · 依据 3 题</span></span>
      <span class="row" style="gap:6px"><span class="btn xs btn-ghost">七段详情</span><span class="btn xs btn-goldline">加入选题单</span></span>
    </div>
  </div>
  <div class="card m" style="padding:2px 12px 6px">
    <div class="k" style="padding-top:7px">动量守恒 · 2 张</div>
    <div class="lst">{lst(rows)}</div>
    <div class="k" style="padding-top:4px">机械能守恒 · 2 张</div>
    <div class="lst">{lst(rows2)}</div>
    <div class="k" style="padding-top:4px">简谐运动 · 2 张</div>
    <div class="lst">{lst(rows3)}</div>
  </div>
  <div class="row between" style="padding:0 2px">
    <span class="sub">共 6 张 · 总库题型卡只读 · 新建与编辑在电脑端</span>
    <span class="sub" style="color:var(--sky)">按思考方式 →</span>
  </div>
</div>'''
    return m_phone(body, status_time="23:02", who="本地档案 · 已连接服务端", active="万卷库")


def m12_detail():
    body = f'''
{m_backbar("题型卡 · 详情", '<span class="pill ok">已通过 · v2</span>')}
<div class="m-pad compact" style="display:flex;flex-direction:column;gap:4px;padding-top:4px">
  <div class="card m" style="padding:8px 10px">
    <div class="row between"><h4 class="serif" style="font-size:18px">碰撞中的动量守恒</h4><span class="sub mono">qt_demo01</span></div>
    <div class="row wrap" style="gap:4px;margin-top:5px"><span class="chip">物理</span><span class="chip">动量守恒</span><span class="chip">守恒思想</span><span class="chip">模型建构</span></div>
    <div class="row between" style="margin-top:5px"><span class="sub">难度 中 · 考频 高 · 适用 选择 / 解答</span><span class="pill violet">AI 生成 · 依据 3 题</span></div>
  </div>
  <div class="card s">
    <div class="row between"><span class="k">① 基本信息</span><span class="sub">自编示例 · 版本 v2</span></div>
    <p class="t135" style="margin:2px 0 0;font-size:12.5px">别名「碰撞模型」· 来源：自编示例（出处签 A 级 · 已核验）· 状态 已通过（只读）· 跨章：动量 / 能量综合。</p>
  </div>
  <div class="card s">
    <div class="k">② 题眼信号</div>
    <p class="t135" style="margin:2px 0 0;font-size:12.5px">两物体作用时间极短；只给初末速度、求共同速度；出现「碰撞」「爆炸」「反冲」「恰好不相撞」。</p>
  </div>
  <div class="card s">
    <div class="k">③ 相似点</div>
    <p class="t135" style="margin:2px 0 0;font-size:12.5px">系统合外力为零（或内力远大于外力）；只比较初、末两个状态；先选系统，再列守恒式。</p>
  </div>
  <div class="card s">
    <div class="k">④ 做题流程</div>
    <div class="row top" style="gap:6px;margin-top:3px"><span class="tag sky">1</span><span class="t135" style="font-size:12.5px"><b>选系统</b>　把发生作用的物体看成一个系统。<span class="dim">依据：内力成对出现</span></span></div>
    <div class="row top" style="gap:6px;margin-top:3px"><span class="tag sky">2</span><span class="t135" style="font-size:12.5px"><b>判外力、定正向</b>　检查合外力是否为零，规定正方向。<span class="dim">易错：漏判地面摩擦</span></span></div>
    <div class="row top" style="gap:6px;margin-top:3px"><span class="tag sky">3</span><span class="t135" style="font-size:12.5px"><b>列式代入</b>　m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′，速度带符号。</span></div>
  </div>
  <div class="card s">
    <div class="k">⑤ 易错与规范</div>
    <p class="t135" style="margin:2px 0 0;font-size:12.5px">把「内力远大于外力」当成「合外力为零」；不规定正方向；只写数值不写单位与方向；不说明「碰撞时间极短」的近似条件。</p>
  </div>
  <div class="card s">
    <div class="k">⑥ 典型例题与变式</div>
    <div class="row between" style="margin-top:3px"><span class="t135" style="font-size:12.5px">例 1 · 基础 · 3 分 <span class="dim">q_demo01</span></span><span class="pill ok">自编示例 · 已核验</span></div>
    <div class="row between" style="margin-top:3px"><span class="t135" style="font-size:12.5px">例 2 · 中档 · 8 分 <span class="dim">q_demo03</span></span><span class="pill ok">自编示例 · 已核验</span></div>
    <div class="row between" style="margin-top:3px"><span class="t135" style="font-size:12.5px">变式 · 改题 · 中档 <span class="dim">q_demo05</span></span><span class="pill violet">AI 生成</span></div>
  </div>
  <div class="card s">
    <div class="k">⑦ 我的关联</div>
    <div class="row between" style="margin-top:3px"><span class="sub">回响中 2 题 · 掌握度 62% · 我的笔记 1 条</span><span class="pill plain">个人数据</span></div>
    <div class="row between" style="gap:6px;margin-top:6px">
      <span class="row" style="gap:6px"><span class="btn xs btn-ghost">加入选题单</span><span class="btn xs btn-ghost">看我的笔记</span><span class="btn xs btn-violet">就这个问</span></span>
      <span class="smallnote">组卷 · 概念扩展</span>
    </div>
  </div>
</div>'''
    return m_phone(body, status_time="23:04", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


# ================================================================== M-14 回响 · 四阶链（P1）
def m14():
    c1 = checks5([("答案验算", "ok"), ("唯一性", "ok"), ("LaTeX", "ok"), ("去重", "ok"), ("超纲", "ok")])
    c2 = checks5([("答案验算", "ok"), ("唯一性", "bad"), ("LaTeX", "ok"), ("去重", "ok"), ("超纲", "ok")])
    body = f'''
<div class="appbar"><h3 class="serif t20">回响 · 四阶链</h3><span class="pill gold">第 3 阶 / 4</span></div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px">
  <div class="card m" style="padding:10px 12px">
    <div class="row between"><span class="row" style="gap:6px"><span class="pill plain">错题</span><b style="font-size:13.5px">碰撞中的动量守恒</b></span><span class="sub mono">echo_demo03</span></div>
    <div class="sub" style="margin-top:2px">原题 q_demo03 · 物理 · 错因「漏判地面摩擦」· 上次 12-30</div>
    <div class="steps4">
      <div class="s4 done"><i></i>原题重现</div><div class="l4"></div>
      <div class="s4 done"><i></i>改题试炼</div><div class="l4"></div>
      <div class="s4 cur"><i></i>同类挑战</div><div class="l4"></div>
      <div class="s4"><i></i>同方法难题</div>
    </div>
    <div class="row wrap" style="gap:4px 10px;margin-top:6px"><span class="st"><span class="dot ok"></span>已过阶</span><span class="st" style="color:var(--gold)"><span class="dot gold"></span>当前阶</span><span class="st"><span class="dot ring"></span>未到阶</span><span class="sub" style="margin-left:auto">难度 中档 → 拓展</span></div>
  </div>
  <div class="row between"><span class="k">第 3 阶 · 同类挑战 · 候选题目（2）</span><span class="sub">勾选后加入回响</span></div>
  <div class="card m" style="padding:10px 12px;border-color:rgba(255,217,138,.35)">
    <div class="row top" style="gap:8px">
      <span class="chk on" style="margin-top:2px">✓</span>
      <div class="grow">
        <b style="font-size:13.5px;font-weight:600">滑块—弹簧：动量与机械能同时守恒吗？</b>
        <div class="row wrap" style="gap:4px;margin-top:4px"><span class="pill sky">难度 中档</span><span class="pill violet">AI 生成</span><span class="pill ok">校验 5 / 5 通过</span></div>
        <p class="sub" style="margin:5px 0 0"><b style="color:var(--ink-2);font-weight:600">改动说明</b>　由原题改为两滑块夹弹簧；设问改为判断动量 / 机械能是否守恒，并求最大弹性势能。</p>
        <div style="margin-top:5px">{c1}</div>
        <div class="sub" style="margin-top:4px">依据：变式父题 q_demo03 · variation = same_type</div>
      </div>
    </div>
  </div>
  <div class="card m" style="padding:10px 12px;opacity:.94">
    <div class="row top" style="gap:8px">
      <span class="chk off" style="margin-top:2px">×</span>
      <div class="grow">
        <div class="row between"><b style="font-size:13.5px;font-weight:600;color:var(--ink-2)">碰撞后共速的动能损失</b><span class="pill plain">拓展</span></div>
        <div class="row wrap" style="gap:4px;margin-top:4px"><span class="pill violet">AI 生成</span><span class="pill danger">校验 4 / 5 未过</span></div>
        <p class="sub" style="margin:5px 0 0"><b style="color:var(--danger);font-weight:600">唯一性未过：选项 B 与 C 等价。校验未过，不可勾选。</b></p>
        <div style="margin-top:5px">{c2}</div>
        <div class="sub" style="margin-top:4px">依据：变式父题 q_demo03 · variation = extended</div>
      </div>
    </div>
  </div>
  <div class="note-line info" style="font-size:11px;line-height:1.55;padding:6px 9px">第 4 阶标「强基·清北参考」；AI 生成的写「AI 生成·强基难度参考」，不冒充强基真题。四阶全部通过后，提示移入「我的行囊」。</div>
  <div class="row" style="gap:6px;margin-top:2px">
    <span class="sub grow">已选 1 / 2 张</span>
    <span class="btn sm btn-off">再出 1 张 · 概念扩展</span>
    <span class="btn sm btn-primary">加入本阶回响</span>
  </div>
</div>'''
    return m_phone(body, status_time="23:06", who="本地档案 · 已连接服务端", active="回响")


# ================================================================== M-13 卷轴工坊 · 选题单只读（P2）
def _m13_bottom():
    return ('<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;gap:8px">'
            '<span class="sub grow">调整顺序与版式请在电脑端</span>'
            '<span class="btn sm btn-off">打印 · 概念扩展</span></div>')


def m13():
    items = [
        ("01", "选择题", "动量变化量（矢量方向）", "3 分 · 基础", ""),
        ("02", "选择题", "碰撞中的动量守恒", "3 分 · 基础", ""),
        ("03", "实验题", "验证动量守恒（气垫导轨）", "6 分 · 中档", ""),
        ("04", "解答题", "滑块与弹簧（原错题）", "8 分 · 中档", "原错题"),
        ("05", "解答题", "碰撞与能量损失", "8 分 · 中档", ""),
        ("06", "解答题", "板块模型中的相对位移", "6 分 · 中档", ""),
        ("07", "解答题", "反冲：火箭的速度", "6 分 · 中档", ""),
        ("08", "解答题", "压轴选做：多次碰撞", "6 分 · 拓展", "拓展"),
    ]
    rows = "".join(
        f'<div class="row" style="gap:8px;padding:5px 0;border-bottom:1px solid var(--line)">'
        f'<span class="mono dim" style="width:18px;font-size:11px">{n}</span>'
        f'<span class="pill plain" style="flex:0 0 auto">{t}</span>'
        f'<div class="grow"><div class="t1" style="font-size:13px;line-height:1.5">{title}</div>'
        f'<div class="t2" style="font-size:11px;color:var(--muted)">{meta}</div></div>'
        f'<span class="pill {"warn" if tag_ == "原错题" else "plain"}" style="flex:0 0 auto">{tag_ or "—"}</span></div>'
        for n, t, title, meta, tag_ in items
    )
    body = f'''
{m_backbar("卷轴工坊 · 选题单", '<span class="pill plain">只读</span>')}
<div class="m-pad" style="display:flex;flex-direction:column;gap:7px;padding-top:6px;padding-bottom:50px">
  <div class="card m" style="padding:10px 12px">
    <div class="row between"><span class="pill gold">草稿</span><span class="sub mono">sheet_demo01</span></div>
    <h4 class="serif" style="font-size:17px;margin-top:4px">动量守恒 · 周末小卷</h4>
    <p class="sub" style="margin:2px 0 0">物理 · 选必一 第一章 · 自编示例 · 组卷只读</p>
    <div class="row" style="gap:6px;margin-top:7px">
      <div class="card s grow" style="text-align:center"><span class="k">题量</span><b class="mono" style="display:block;font-size:16px">8</b></div>
      <div class="card s grow" style="text-align:center"><span class="k">总分</span><b class="mono" style="display:block;font-size:16px">46</b></div>
      <div class="card s grow" style="text-align:center"><span class="k">限时</span><b class="mono" style="display:block;font-size:16px">35′</b></div>
    </div>
    <div class="row wrap" style="gap:5px;margin-top:7px"><span class="pill plain">A4 · 双栏</span><span class="pill plain">空白版</span><span class="pill plain">答案另附</span><span class="pill plain">难度 基础 2 / 中档 5 / 拓展 1</span></div>
  </div>
  <div class="row between"><span class="k">只读清单 · 8 题（顺序即卷面顺序）</span><span class="sub">分值合计 46</span></div>
  <div class="card m" style="padding:4px 12px 6px"><div class="lst">{rows}</div></div>
  <div class="note-line info" style="font-size:11px;line-height:1.55;padding:6px 9px">组卷（assemble）只读：分组 / 题量 / 总分估计；打印链路本轮占位（打印机硬件 2027-01-25 后开工）。</div>
</div>
{_m13_bottom()}'''
    return m_phone(body, status_time="23:08", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


def m13_empty():
    svg = '''
<svg viewBox="0 0 260 118" style="width:230px;height:104px;display:block;margin:0 auto" aria-hidden="true">
  <path class="e" d="M48 84 L104 46 L158 68 L212 34" style="opacity:.55"/>
  <path class="e trail" d="M104 46 L158 68" style="opacity:.6"/>
  <circle cx="48" cy="84" r="4" fill="#7cc4ff"/><circle cx="104" cy="46" r="4" fill="#ffd98a"/><circle cx="158" cy="68" r="4" fill="#7cc4ff"/>
  <circle cx="212" cy="34" r="7" fill="none" stroke="#ffd98a" stroke-width="1.2" stroke-dasharray="3 3"/>
  <text x="212" y="62" text-anchor="middle" font-size="10" fill="#aebbe0">下一张卷子</text>
  <text x="130" y="108" text-anchor="middle" font-size="10" fill="#7f8fbd">还没有选题单 · 从一道题开始</text>
</svg>'''
    body = f'''
{m_backbar("卷轴工坊 · 选题单", '<span class="pill plain">只读</span>')}
<div class="m-pad" style="display:flex;flex-direction:column;gap:10px;padding-top:10px;padding-bottom:58px">
  {svg}
  <div class="empty" style="padding:16px 14px">
    <div class="serif" style="font-size:16px;color:var(--ink)">这张选题单还是空的</div>
    <p class="sub" style="margin:6px 0 0">在万卷库或题库里点「加入选题单」，或到电脑端卷轴工坊拖拽调序、设版式。</p>
    <div class="nx" style="margin-top:10px"><span class="btn sm btn-goldline">去万卷库挑题</span><span class="btn sm btn-ghost">回今日任务</span></div>
  </div>
  <div class="card m" style="padding:10px 12px">
    <div class="row between"><span class="k">空选题单时仍可做的事</span><span class="pill plain">只读</span></div>
    <div class="row between" style="margin-top:6px"><span class="sub">在电脑端新建选题单 / 调整顺序与版式</span><span class="btn xs btn-off">新建 · 请在电脑端</span></div>
    <div class="row between" style="margin-top:6px"><span class="sub">打印入口本轮不做（打印机 2027-01-25 后开工）</span><span class="btn xs btn-off">打印 · 概念扩展</span></div>
  </div>
  <p class="smallnote" style="margin:0">空态不写「敬请期待」；没有的东西就写现状与下一步去哪做。</p>
</div>
{_m13_bottom()}'''
    return m_phone(body, status_time="23:08", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


# ================================================================== M-15 我的行囊（P2）
def m15():
    solved = [
        ("碰撞中的动量守恒", "原错题 q_demo03 · 四阶通关 12-31 22:10", "已解决"),
        ("滑块—弹簧的最大弹性势能", "四阶通关后复测通过 · 12-30", "已解决"),
        ("板块模型中的相对位移", "复测通过 · 12-29", "已解决"),
    ]
    rows = "".join(
        f'<div class="row2" style="padding:6px 0"><span class="dot ok" style="margin-top:6px"></span>'
        f'<div class="tx"><div class="t1">{t}</div><div class="t2">{s}</div></div>'
        f'<span class="row" style="gap:5px;flex:0 0 auto"><span class="pill ok">{w}</span><span class="btn xs btn-ghost">取出复测</span></span></div>'
        for t, s, w in solved
    )
    constel = '''
<svg viewBox="0 0 120 70" style="position:absolute;right:10px;top:12px;width:110px;height:64px;opacity:.8" aria-hidden="true">
  <path class="e" d="M12 52 L38 26 L66 40 L96 18" style="opacity:.7"/>
  <path class="e trail" d="M38 26 L66 40" style="opacity:.6"/>
  <circle cx="12" cy="52" r="2.5" fill="#7cc4ff"/><circle cx="38" cy="26" r="3" fill="#ffd98a"/><circle cx="66" cy="40" r="2.5" fill="#7cc4ff"/><circle cx="96" cy="18" r="2.5" fill="#ffd98a"/>
  <path d="M38 14 c.5 4 2.6 6.1 6.6 6.6 -4 .5-6.1 2.6-6.6 6.6 -.5-4-2.6-6.1-6.6-6.6 4-.5 6.1-2.6 6.6-6.6z" fill="#ffd98a" opacity=".7"/>
</svg>'''
    body = f'''
<div class="appbar"><h3 class="serif t20">我的行囊</h3><span class="pill plain">自编示例 · 阿星</span></div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:7px;padding-top:6px">
  <div class="card m" style="position:relative;overflow:hidden;padding:11px 12px">
    {constel}
    <div class="k">行囊里的星光</div>
    <div class="row" style="align-items:baseline;gap:6px"><b class="serif" style="font-size:26px">17</b><span class="sub">件已收进 · 本周 +4</span></div>
    <div class="meter" style="margin-top:5px;width:62%"><i style="width:64%"></i></div>
    <div class="sub" style="margin-top:4px">下一个里程碑：收满 20 件 → 「动量手账 · 银」</div>
  </div>
  <div class="row" style="gap:6px">
    <div class="card s grow" style="text-align:center"><span class="k">已解决错题</span><b class="mono" style="display:block;font-size:17px">9</b></div>
    <div class="card s grow" style="text-align:center"><span class="k">已攻克题型</span><b class="mono" style="display:block;font-size:17px">4</b></div>
    <div class="card s grow" style="text-align:center"><span class="k">点亮星点</span><b class="mono" style="display:block;font-size:17px">12</b></div>
  </div>
  <div class="row between"><span class="k">已解决错题 · 可取出复测</span><span class="sub">复测错了自动回「回响」</span></div>
  <div class="card m" style="padding:2px 12px 2px"><div class="lst">{rows}</div></div>
  <div class="row between"><span class="k">已攻克题型</span><span class="sub">4 张题型卡</span></div>
  <div class="row wrap" style="gap:5px"><span class="chip">碰撞中的动量守恒</span><span class="chip">爆炸与反冲模型</span><span class="chip">单摆周期与图像</span><span class="chip">轻绳连接体的机械能守恒</span></div>
  <div class="row between"><span class="k">里程碑</span><span class="sub">近 30 天 · 3 条</span></div>
  <div class="card s" style="padding:6px 10px">
    <div class="tl">
      <div class="ev cur" style="padding:3px 0"><div class="t">「动量守恒」四阶通关 · 收进行囊</div><div class="m">12-31 22:10 · 错题 1 道</div></div>
      <div class="ev" style="padding:3px 0"><div class="t">连续 7 天完成今日任务</div><div class="m">12-30 · 里程碑 · 星点 ×3</div></div>
      <div class="ev" style="padding:3px 0"><div class="t">首次点亮「动量守恒」星点</div><div class="m">12-27 · 星点 1 枚</div></div>
    </div>
  </div>
</div>'''
    return m_phone(body, status_time="23:10", who="本地档案 · 已连接服务端", active="我的行囊")


# ================================================================== M-16 拍试卷 → 新星点候选（P2）
def m16():
    body = f'''
{m_backbar("拍试卷 · 切题结果", '<span class="pill plain">第 1 / 2 页</span>')}
<div class="m-pad" style="display:flex;flex-direction:column;gap:7px;padding-top:6px">
  <div class="banner">{SPARK_SVG}<span>识别器：mock · 置信度 0.00　<span class="dim">当前为占位识别器，切题与归属建议先人工确认</span></span></div>
  <div class="row between"><span class="k">切题结果 · 3 题（自编示例页）</span><span class="sub">已勾选 2 / 3</span></div>
  <div class="card m" style="padding:9px 11px;border-color:rgba(255,217,138,.35)">
    <div class="row top" style="gap:8px">
      <span class="chk on" style="margin-top:2px">✓</span>
      <div class="grow">
        <div class="row between"><b style="font-size:13px">第 1 题 · 选择题</b><span class="pill sky">3 分</span></div>
        <p class="sub" style="margin:3px 0 0">光滑水平面上，A 球以 4 m/s 与静止 B 球正碰后共速。求 B 的质量范围。</p>
        <div class="row between" style="margin-top:6px"><span class="k">知识点归属建议</span><span class="btn xs btn-ghost">改归属</span></div>
        <div class="row wrap" style="gap:4px;margin-top:3px"><span class="chip" style="border-color:rgba(124,196,255,.45)">动量守恒 · 0.62</span><span class="chip">碰撞 · 0.55</span><span class="chip" style="opacity:.7">机械能守恒 · 0.21</span></div>
      </div>
    </div>
  </div>
  <div class="card m" style="padding:9px 11px;border-color:rgba(255,217,138,.35)">
    <div class="row top" style="gap:8px">
      <span class="chk on" style="margin-top:2px">✓</span>
      <div class="grow">
        <div class="row between"><b style="font-size:13px">第 2 题 · 解答题</b><span class="pill sky">8 分</span></div>
        <p class="sub" style="margin:3px 0 0">滑块 A 压缩轻弹簧后释放，与静止滑块 B 作用后分离。求 B 的最大速度与弹簧最大弹性势能。</p>
        <div class="row between" style="margin-top:6px"><span class="k">知识点归属建议</span><span class="btn xs btn-ghost">改归属</span></div>
        <div class="row wrap" style="gap:4px;margin-top:3px"><span class="chip" style="border-color:rgba(124,196,255,.45)">动量守恒 · 0.58</span><span class="chip">反冲 · 0.33</span><span class="chip" style="border-color:rgba(255,217,138,.45);color:var(--gold)">新星点候选 · 弹簧—滑块模型</span></div>
      </div>
    </div>
  </div>
  <div class="card m" style="padding:9px 11px;opacity:.92">
    <div class="row top" style="gap:8px">
      <span class="chk off" style="margin-top:2px">·</span>
      <div class="grow">
        <div class="row between"><b style="font-size:13px;color:var(--ink-2)">第 3 题 · 填空题</b><span class="pill plain">4 分 · 未勾选</span></div>
        <p class="sub" style="margin:3px 0 0">反冲运动中，火箭喷气速度与箭体速度的关系（识别文本置信 0.00，待人工校对）。</p>
        <div class="row wrap" style="gap:4px;margin-top:5px"><span class="chip" style="border-color:rgba(255,184,92,.45);color:var(--warn)">归属不确定 · 待人工指定</span><span class="sub">不勾选则不落图</span></div>
      </div>
    </div>
  </div>
  <div class="note-line" style="font-size:11px;line-height:1.55;padding:6px 9px">候选只写进个人库：确认前不写入总库，总库改动走「提交把关台」；姓名、班级等个人信息在录入时打码。</div>
  <div class="row" style="gap:8px;margin-top:2px">
    <span class="btn sm btn-ghost">丢弃本页</span>
    <span class="btn sm btn-ghost grow" style="text-align:center">只留第 2 题</span>
    <span class="btn sm btn-primary">留用 2 题并落图</span>
  </div>
  <p class="smallnote" style="margin:0;text-align:center">留用后：第 1 题归入「动量守恒」；第 2 题生成 1 个新星点候选（虚线金圈 + 「新」）。</p>
</div>'''
    return m_phone(body, status_time="23:12", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


def m16_map():
    svg = '''
<svg viewBox="0 0 390 300" style="width:100%;height:100%;display:block" role="img" aria-label="星图局部：新星点候选以虚线金圈和「新」标出">
  <defs><radialGradient id="mist16" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#0a1634" stop-opacity=".9"/><stop offset="1" stop-color="#0a1634" stop-opacity="0"/></radialGradient></defs>
  <circle cx="70" cy="230" r="56" fill="url(#mist16)"/><circle cx="330" cy="70" r="40" fill="url(#mist16)"/>
  <path class="e" d="M60 70 L170 110"/><path class="e" d="M170 110 L290 66"/><path class="e" d="M170 110 L100 200"/>
  <path class="e" d="M170 110 L300 180"/><path class="e" d="M290 66 L300 180"/>
  <path class="e" d="M170 110 L232 142" style="stroke:#ffd98a;stroke-dasharray:3 4;opacity:.75"/>
  <path class="e" d="M300 180 L322 248" style="stroke:#ffd98a;stroke-dasharray:3 4;opacity:.75"/>
  <g class="nd learn"><circle class="c" cx="60" cy="70" r="5"/><text x="60" y="54" text-anchor="middle">动量定理</text></g>
  <g class="nd sel"><circle class="halo" cx="170" cy="110" r="17"/><circle class="r" cx="170" cy="110" r="12"/><circle class="c" cx="170" cy="110" r="7"/><text x="170" y="140" text-anchor="middle">动量守恒</text></g>
  <g class="nd learn"><circle class="c" cx="290" cy="66" r="5"/><text x="290" y="50" text-anchor="middle">碰撞</text></g>
  <g class="nd learn"><circle class="c" cx="100" cy="200" r="5"/><text x="100" y="218" text-anchor="middle">反冲</text></g>
  <g class="nd learn"><circle class="c" cx="300" cy="180" r="5"/><text x="300" y="198" text-anchor="middle">机械能守恒</text></g>
  <g>
    <circle cx="232" cy="142" r="14" fill="rgba(255,217,138,.08)" stroke="#ffd98a" stroke-width="1.4" stroke-dasharray="4 3"/>
    <text x="232" y="146" text-anchor="middle" font-size="10.5" font-weight="700" fill="#ffd98a">新</text>
    <text x="232" y="174" text-anchor="middle" font-size="11" fill="#ffd98a">弹簧—滑块模型</text>
  </g>
  <g>
    <circle cx="322" cy="248" r="14" fill="rgba(255,217,138,.08)" stroke="#ffd98a" stroke-width="1.4" stroke-dasharray="4 3"/>
    <text x="322" y="252" text-anchor="middle" font-size="10.5" font-weight="700" fill="#ffd98a">新</text>
    <text x="296" y="280" text-anchor="middle" font-size="11" fill="#ffd98a">碰撞中的能量损失</text>
  </g>
  <text x="14" y="288" font-size="10" fill="#7f8fbd">虚线金圈 = 新星点候选（仅个人库）</text>
</svg>'''
    body = f'''
<div class="appbar"><span class="back">‹</span><h3 class="serif t20">星图 · 新星点候选</h3><span class="pill gold">2 个候选</span></div>
<p class="smallnote" style="margin:4px 16px 0">候选只在个人库：虚线金圈 +「新」。确认前不写入总库；总库改动走「提交把关台」。</p>
<div style="position:relative;height:300px;margin-top:4px">{svg}</div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:7px;padding-top:2px">
  <div class="card m" style="padding:9px 11px;border-color:rgba(255,217,138,.35)">
    <div class="row between"><b style="font-size:13.5px">弹簧—滑块模型</b><span class="pill gold">候选 · 新</span></div>
    <div class="sub" style="margin-top:2px">来源：第 2 题「滑块—弹簧」· 归属建议 动量守恒 0.58 / 反冲 0.33</div>
    <div class="row" style="gap:6px;margin-top:6px"><span class="btn xs btn-ghost">忽略</span><span class="btn xs btn-ghost">先放个人库</span><span class="btn xs btn-primary" style="margin-left:auto">确认加入个人星图</span></div>
  </div>
  <div class="card m" style="padding:9px 11px">
    <div class="row between"><b style="font-size:13.5px">碰撞中的能量损失</b><span class="pill gold">候选 · 新</span></div>
    <div class="sub" style="margin-top:2px">来源：第 1 题「碰撞共速」· 归属建议 动量守恒 0.62 / 机械能守恒 0.21</div>
    <div class="row" style="gap:6px;margin-top:6px"><span class="btn xs btn-ghost">忽略</span><span class="btn xs btn-ghost">先放个人库</span><span class="btn xs btn-ghost" style="margin-left:auto">确认加入个人星图</span></div>
  </div>
  <p class="smallnote" style="margin:0;text-align:center">新星点先在个人星图点亮；想进总库 → 在电脑端把关台提交审核。</p>
</div>'''
    return m_phone(body, status_time="23:14", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


# ================================================================== M-17 手机拍照录入（P2 · 弱化）
def _m17_mock():
    return '<div class="note-line info" style="font-size:11px;line-height:1.55;padding:6px 9px">识别器：mock · 置信度 0.00　当前为占位识别器，文本需人工校对。</div>'


def m17():
    body = f'''
{m_backbar("拍照录入", '<span class="pill plain">弱化入口</span>')}
<div class="m-pad" style="display:flex;flex-direction:column;gap:7px;padding-top:6px;padding-bottom:60px">
  <div class="row" style="gap:6px">
    <div class="inp sm grow" style="display:flex;align-items:center;justify-content:space-between"><span>批次：周末错题整理（12-31）</span><span class="dim">▾</span></div>
    <span class="btn sm btn-ghost">新建批次</span>
  </div>
  {_m17_mock()}
  <div class="row between"><span class="k">本批页面 · 3 页（示例）</span><span class="sub">上传进度与识别状态</span></div>
  <div class="card m" style="padding:9px 11px">
    <div class="row between"><b style="font-size:13px">第 1 页 · 物理练习（自编示例）</b><span class="pill ok">recognized 已识别</span></div>
    <div class="bar" style="margin-top:6px"><i style="width:100%"></i></div>
    <div class="row between" style="margin-top:4px"><span class="sub">上传 100% · 1.2 MiB</span><span class="sub mono">sha256 7f3a…9c21</span></div>
    <div class="row between" style="margin-top:5px"><span class="sub">识别条目 3 条 · 待校对</span><span class="btn xs btn-ghost">去校对</span></div>
  </div>
  <div class="card m" style="padding:9px 11px;border-color:rgba(124,196,255,.35)">
    <div class="row between"><b style="font-size:13px">第 2 页 · 与第 1 页内容相同</b><span class="pill sky">200 · 内容相同已复用</span></div>
    <div class="sub" style="margin-top:5px">同 sha256 7f3a…9c21 · 不重复存盘 · 直接复用识别结果（3 条）</div>
    <div class="row between" style="margin-top:5px"><span class="sub">uploaded → recognized</span><span class="btn xs btn-ghost">去校对</span></div>
  </div>
  <div class="card m" style="padding:9px 11px;border-color:rgba(124,196,255,.45)">
    <div class="row between"><b style="font-size:13px">第 3 页 · 答题卡背面</b><span class="pill sky">recognizing 识别中</span></div>
    <div class="bar" style="margin-top:6px"><i style="width:64%"></i></div>
    <div class="row between" style="margin-top:4px"><span class="sub">上传 100% · 识别中（同步识别）</span><span class="sub mono">64%</span></div>
    <div class="sub" style="margin-top:3px">识别器：mock · 置信度 0.00</div>
  </div>
  <div class="card s" style="padding:8px 10px">
    <div class="row between"><span class="k">页面识别状态（五值）</span><span class="sub">queued / recognizing 为概念扩展</span></div>
    <div class="row wrap" style="gap:4px;margin-top:5px"><span class="pill plain">uploaded</span><span class="pill plain" style="opacity:.75">queued</span><span class="pill sky">recognizing</span><span class="pill ok">recognized</span><span class="pill danger">failed</span></div>
    <p class="sub" style="margin:5px 0 0">当前同步识别：uploaded 后直接 recognized，不会停留 queued / recognizing（按五值画全，仅作概念扩展）。</p>
  </div>
  <p class="smallnote" style="margin:0">失败页会显示错误原因与「重试」；已上传的原始资产保留，不必重拍。</p>
</div>
<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;gap:8px">
  <span class="btn sm btn-ghost">从相册选</span>
  <span class="btn sm btn-primary grow" style="text-align:center">继续拍下一张</span>
</div>'''
    return m_phone(body, status_time="23:16", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


def m17_fail():
    body = f'''
{m_backbar("拍照录入", '<span class="pill danger">识别失败</span>')}
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px;padding-bottom:60px">
  <div class="row" style="gap:6px">
    <div class="inp sm grow" style="display:flex;align-items:center;justify-content:space-between"><span>批次：周末错题整理（12-31）</span><span class="dim">▾</span></div>
    <span class="btn sm btn-ghost">新建批次</span>
  </div>
  {_m17_mock()}
  <div class="card m" style="padding:11px 12px;border-color:rgba(255,143,143,.45)">
    <div class="row between"><b style="font-size:13.5px">第 3 页 · 答题卡背面</b><span class="pill danger">failed 识别失败</span></div>
    <div class="bar danger" style="margin-top:6px"><i style="width:100%"></i></div>
    <div class="sub" style="margin-top:5px">上传已完成：1.4 MiB · <span class="mono">sha256 2b9c…41d7</span> · 原始资产仍保留</div>
    <div class="note-line" style="margin-top:8px;font-size:11.5px;line-height:1.6"><b class="mono" style="color:var(--danger)">RECOGNITION_FAILED（500）</b><br>识别服务返回空结果，本页未生成条目；已识别出的草稿仍在本机。</div>
    <div class="row" style="gap:6px;margin-top:8px"><span class="btn sm btn-ghost">重新拍摄</span><span class="btn sm btn-ghost">去校对第 1 页</span><span class="btn sm btn-primary" style="margin-left:auto">重试识别</span></div>
  </div>
  <div class="card s" style="padding:8px 10px">
    <div class="row between"><span class="k">重试说明</span><span class="pill plain">POST /ingest/pages/{{page_id}}/recognize</span></div>
    <p class="sub" style="margin:4px 0 0">只对当前失败页重试，不重复上传资产；成功后本页变为 recognized，可继续「去校对」。</p>
  </div>
  <div class="card s" style="padding:8px 10px;opacity:.86">
    <div class="row between"><span class="k">其它页面不受影响</span><span class="pill ok">已识别 2 页</span></div>
    <p class="sub" style="margin:4px 0 0">第 1 页 recognized（3 条）；第 2 页 200 内容相同已复用（3 条）。</p>
  </div>
  <p class="smallnote" style="margin:0">失败原因原样显示错误码；不显示堆栈、不假装成功。识别器仍为 mock，置信度 0.00。</p>
</div>
<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;gap:8px">
  <span class="btn sm btn-ghost">返回批次</span>
  <span class="btn sm btn-off grow" style="text-align:center">继续拍下一张 · 先处理失败页</span>
</div>'''
    return m_phone(body, status_time="23:18", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


# ================================================================== M-18 手机待审精简决定卡（P2 · 弱化）
def _m18_body(role_pill, submitter, self_review):
    if self_review:
        head_pill = '<span class="pill gold">提交人 · 小光（当前账号）</span>'
        card_meta = '<span class="sub">提交人 小光（当前账号）· member</span>'
        a_btn = '<span class="btn sm btn-off" style="flex:1 1 0">通过</span>'
        b_btn = '<span class="btn sm btn-off" style="flex:1 1 0">驳回</span>'
        c_btn = '<span class="btn sm btn-ghost" style="flex:1 1 0">看详情</span>'
        status_note = ('<div class="note-line" style="font-size:11.5px;line-height:1.6">'
                       '你是这条的提交人。自审被拒（<b class="mono" style="color:var(--warn)">SELF_REVIEW_FORBIDDEN</b>），'
                       '需另一位管理员审核。通过 / 驳回置灰；看详情为只读入口，保持可点。</div>')
    else:
        head_pill = '<span class="pill ok">admin · 阿星（当前账号）</span>'
        card_meta = '<span class="sub">提交人 小光（member）· 非当前账号</span>'
        a_btn = '<span class="btn sm btn-primary" style="flex:1 1 0">通过</span>'
        b_btn = '<span class="btn sm btn-danger" style="flex:1 1 0">驳回</span>'
        c_btn = '<span class="btn sm btn-ghost" style="flex:1 1 0">看详情</span>'
        status_note = ('<div class="note-line info" style="font-size:11.5px;line-height:1.6">'
                       '当前身份 admin（阿星）且不是提交人、状态为待审 → 通过 / 驳回可点。'
                       '若你是提交人：两个决定按钮置灰并提示 SELF_REVIEW_FORBIDDEN；member 打开则提示 403 FORBIDDEN。</div>')
    return f'''
<div class="appbar"><span class="back">‹</span><h3 class="serif t20">待审 · 精简决定</h3>{head_pill}</div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px">
  <div class="row between"><span class="row" style="gap:5px"><span class="pill gold">question</span><span class="pill plain">待审</span></span><span class="sub mono">v2 · 12-31 22:10</span></div>
  <div class="card m" style="padding:11px 12px">
    <div class="row between"><b class="mono" style="font-size:13px">q_2b7e…c09f</b>{card_meta}</div>
    <div class="hr2"></div>
    <p class="sub" style="margin:0"><b style="color:var(--ink-2);font-weight:600">摘要待补</b><br><span class="dim">GET /reviews/pending 只回 target_type / target_id / status / version / updated_at，不回标题。</span></p>
    <div class="row between" style="margin-top:8px"><span class="k">出处签</span><span class="st"><span class="dot ok"></span>A 级 · 自编示例 · 已核验</span></div>
    <div class="row between" style="margin-top:5px"><span class="k">审核版本</span><span class="sub">v2（审计链维护）</span></div>
    <div class="row between" style="margin-top:4px"><span class="k">版次</span><span class="sub">自编示例 · 第 2 版（TEXT 版次串）</span></div>
  </div>
  <div class="card s" style="padding:9px 10px">
    <div class="row between"><span class="k">决定 · 手机端只保留三枚按钮</span><span class="sub">通过 / 驳回 / 看详情</span></div>
    <div class="row" style="gap:6px;margin-top:6px">{a_btn}{b_btn}{c_btn}</div>
    <p class="sub" style="margin:6px 0 0">「修改后通过」「存疑下架」不在手机端：修改需要编辑能力，存疑需要写清存疑点，都留给电脑端把关台。</p>
  </div>
  {status_note}
  <div class="smallnote">常驻规则：① 审核人不能是提交人　② 只有待审可决定　③ 每步写审计　④ 只有管理员可决定 / 下架。</div>
  <div class="row" style="margin-top:2px;gap:8px"><span class="btn sm btn-ghost grow" style="text-align:center">上一条</span><span class="btn sm btn-ghost grow" style="text-align:center">下一条</span></div>
  <p class="smallnote" style="margin:0">「存疑下架（概念扩展）」+「现状仅支持对已通过内容下架」只在电脑端显示；存疑点先写进审核意见。</p>
</div>'''


def m18():
    body = _m18_body("ok", "小光", False)
    return m_phone(body, status_time="23:20", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


def m18_selfreview():
    body = _m18_body("gold", "小光", True)
    return m_phone(body, status_time="23:20", who="本地档案 · 已连接服务端", tab=False, shot=False, full=True)


# ================================================================== 页面清单（9 代表态 + 7 关键状态）
PAGES = [
    dict(key="m10", num="M-10", title="星卡翻卡", sub="正面（问题）", level="P1", primary=True,
         fn=m10, desc="整屏一张星卡：顶栏题号 / 计时、1px 进度线 + 3px 金点；卡面「正面 · 问题」+ 翻面主操作；卡背 3px 星点；专注态无导航、无星点、无动效。"),
    dict(key="m10-back", num="M-10", title="星卡翻卡 · 背面", sub="背面（答案 + 记住了 / 再翻一次）", level="P1", primary=False,
         fn=m10_back, desc="翻面后：答案 + 易错提示 + 依据行；底部「再翻一次」/「记住了」。"),
    dict(key="m11", num="M-11", title="热身小练", sub="做题中（复用 M-08 专注外壳）", level="P1", primary=True,
         fn=m11, desc="专注态第 2 / 5 题：基础题标签、限时、题干与四选项（A 已选）、本题草稿已存本机、上一题 / 标记存疑 / 下一题；不计入掌握度。"),
    dict(key="m11-summary", num="M-11", title="热身小练 · 小结", sub="小结（4 / 5 对 · 错题可加入回响）", level="P1", primary=False,
         fn=m11_summary, desc="正确率环 4 / 5、用时、逐题对错、错题卡（错因 + 看解析 / 加入回响）、再来一组。"),
    dict(key="m12", num="M-12", title="万卷库 · 题型卡", sub="列表（按知识点 / 按思考方式双索引）", level="P1", primary=True,
         fn=m12, desc="双索引分段 + 知识点筛选 chips；首张题型卡展开（题眼 / 思考方式 / AI 生成标 + 依据 / 七段详情 / 加入选题单）；其余 5 张按知识点分组。"),
    dict(key="m12-detail", num="M-12", title="万卷库 · 题型卡", sub="详情七段", level="P1", primary=False,
         fn=m12_detail, desc="七段：基本信息 / 题眼信号 / 相似点 / 做题流程 / 易错与规范 / 典型例题与变式 / 我的关联；AI 生成标 + 依据题号；加入选题单。"),
    dict(key="m14", num="M-14", title="回响 · 四阶链", sub="四阶进度链 + 候选题目卡（含校验未过）", level="P1", primary=True,
         fn=m14, desc="四阶进度链（当前阶金 / 已过阶绿点 / 未到阶灰）；2 张候选题：可勾选（校验 5/5）与校验未过（唯一性未过，不可勾选并写原因）；第 4 阶难度口径；加入本阶回响。"),
    dict(key="m13", num="M-13", title="卷轴工坊 · 选题单", sub="只读清单（8 题 · 46 分 · 35 分钟）", level="P2", primary=True,
         fn=m13, desc="选题单名 / 题量 / 总分 / 限时 / 版式 capsules；只读清单 8 行（含原错题 / 拓展标记）；底部「调整顺序与版式请在电脑端」+ 打印占位。"),
    dict(key="m13-empty", num="M-13", title="卷轴工坊 · 选题单", sub="空选题单", level="P2", primary=False,
         fn=m13_empty, desc="空态：星座线稿 + 「这张选题单还是空的」+ 去万卷库挑题 / 回今日任务；只读与打印占位说明。"),
    dict(key="m15", num="M-15", title="我的行囊", sub="已解决错题 / 已攻克题型 / 点亮星点 / 里程碑 / 取出复测", level="P2", primary=True,
         fn=m15, desc="行囊总览（17 件 · 进度）+ 三统计（错题 9 / 题型 4 / 星点 12）+ 已解决错题 3 行（取出复测）+ 已攻克题型 chips + 里程碑时间线；复测错了自动回回响。"),
    dict(key="m16", num="M-16", title="拍试卷 → 新星点候选", sub="切题结果 + 勾选留用 + 归属建议", level="P2", primary=True,
         fn=m16, desc="mock 标注；3 题切题结果：2 题已勾选、1 题未勾选；每题给知识点归属建议 chips（含 1 个新星点候选）；候选只写个人库、总库走把关台。"),
    dict(key="m16-map", num="M-16", title="拍试卷 → 新星点候选", sub="新星点候选落图（虚线金圈 + 「新」）", level="P2", primary=False,
         fn=m16_map, desc="星图局部：2 个候选以虚线金圈 + 「新」标出，虚线金边连到相邻星点；下方候选卡可忽略 / 先放个人库 / 确认加入个人星图。"),
    dict(key="m17", num="M-17", title="手机拍照录入（弱化）", sub="批次 + 上传进度 + 识别状态（五值）", level="P2", primary=True,
         fn=m17, desc="批次选择 / 新建；mock 标注；3 页：recognized（100%）、200 内容相同已复用、recognizing（同步识别中）；五值状态说明（queued / recognizing 为概念扩展）；拍下一张。"),
    dict(key="m17-fail", num="M-17", title="手机拍照录入（弱化）", sub="识别失败（failed）+ 重试", level="P2", primary=False,
         fn=m17_fail, desc="第 3 页 failed：RECOGNITION_FAILED（500）原因、原始资产仍保留、重试识别（只重试该页）/ 重新拍摄；其它页面不受影响。"),
    dict(key="m18", num="M-18", title="手机待审精简决定卡（弱化）", sub="常规（admin · 阿星，非提交人）", level="P2", primary=True,
         fn=m18, desc="一条一卡：question 徽标 + 摘要待补 + 审核版本 v2 / 版次分开；出处签；三按钮 通过（主）/ 驳回 / 看详情；修改后通过与存疑下架留给电脑端。"),
    dict(key="m18-selfreview", num="M-18", title="手机待审精简决定卡（弱化）", sub="自审（通过 / 驳回置灰 + 原因）", level="P2", primary=False,
         fn=m18_selfreview, desc="当前账号是提交人：通过 / 驳回置灰，写明 SELF_REVIEW_FORBIDDEN 与「需另一位管理员审核」；看详情保持可点。"),
]
