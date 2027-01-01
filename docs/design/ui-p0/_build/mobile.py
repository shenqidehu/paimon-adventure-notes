# -*- coding: utf-8 -*-
"""手机端 P0 效果图（M-01～M-09）的页面片段。全部演示内容自编虚构。"""
from ui import m_phone, SEARCH_SVG

EDIT_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
            '<path d="M4 20l4-1 10-10-3-3L5 16z"/></svg>')
MIC_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
           '<path d="M12 4v10M8 11a4 4 0 0 0 8 0M6 20h12"/></svg>')
SEND_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
            '<path d="M4 12l16-8-6 16-2-6z"/></svg>')


# ------------------------------------------------------------------ M-01 星图首页
def m01():
    svg = '''
<svg viewBox="0 0 390 360" preserveAspectRatio="xMidYMid meet" role="img" aria-label="知识星图示意：物理·动量守恒相关星点与连线">
  <defs><radialGradient id="mistr" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#0a1634" stop-opacity=".92"/><stop offset="1" stop-color="#0a1634" stop-opacity="0"/></radialGradient></defs>
  <circle cx="70" cy="268" r="64" fill="url(#mistr)"/>
  <circle cx="262" cy="300" r="58" fill="url(#mistr)"/>
  <circle cx="332" cy="128" r="50" fill="url(#mistr)"/>
  <text x="318" y="36" font-size="10.5" fill="#aebbe0" text-anchor="middle">迷雾区 · 3 个薄弱星点</text>
  <path class="e trail" d="M58 50 L118 118"/>
  <path class="e" d="M118 118 L190 34"/>
  <path class="e" d="M118 118 L156 196"/>
  <path class="e" d="M266 80 L156 196"/>
  <path class="e" d="M156 196 L250 190"/>
  <path class="e" d="M250 190 L332 240"/>
  <path class="e" d="M266 80 L246 296"/>
  <path class="e skip" d="M156 196 L196 296"/>
  <path class="e cross" d="M266 80 L332 128"/>
  <path class="e" d="M196 296 L70 262"/>
  <path class="e skip" d="M70 262 L82 330"/>
  <path class="e" d="M196 296 L246 296"/>
  <g class="nd lit"><circle class="c" cx="58" cy="50" r="6"/><text x="58" y="36" text-anchor="middle">牛顿运动定律</text></g>
  <g class="nd lit"><circle class="c" cx="190" cy="34" r="5"/><text x="190" y="20" text-anchor="middle">动能定理</text></g>
  <g class="nd learn"><circle class="c" cx="118" cy="118" r="5"/><text x="118" y="104" text-anchor="middle">动量定理</text></g>
  <g class="nd learn"><circle class="c" cx="266" cy="80" r="5"/><text x="266" y="66" text-anchor="middle">机械能守恒</text></g>
  <g class="nd weak"><circle class="c" cx="332" cy="128" r="4"/><circle class="r" cx="332" cy="128" r="9"/><text x="332" y="154" text-anchor="middle">矢量运算</text></g>
  <g class="nd learn"><circle class="c" cx="250" cy="190" r="5"/><text x="250" y="176" text-anchor="middle">碰撞</text></g>
  <g class="nd sel"><circle class="halo" cx="156" cy="196" r="16"/><circle class="r" cx="156" cy="196" r="11"/><circle class="c" cx="156" cy="196" r="7"/><text x="156" y="228" text-anchor="middle">动量守恒</text></g>
  <g class="nd learn"><circle class="c" cx="332" cy="240" r="5"/><text x="332" y="226" text-anchor="middle">反冲</text></g>
  <g class="nd weak"><circle class="c" cx="196" cy="296" r="4"/><circle class="r" cx="196" cy="296" r="9"/><text x="188" y="322" text-anchor="end">必修三</text></g>
  <g class="nd weak"><circle class="c" cx="246" cy="296" r="4"/><circle class="r" cx="246" cy="296" r="9"/><text x="246" y="322" text-anchor="middle">简谐运动图像</text></g>
  <g class="nd weak"><circle class="c" cx="70" cy="262" r="4"/><circle class="r" cx="70" cy="262" r="9"/><text x="70" y="288" text-anchor="middle">单摆</text></g>
  <g class="nd"><circle class="c" cx="82" cy="330" r="4"/><text x="82" y="352" text-anchor="middle">待补 · 需先补修必修三</text></g>
  <g class="nd"><circle cx="336" cy="318" r="5.5" fill="none" stroke="#ffd98a" stroke-width="1.2" stroke-dasharray="3 3"/><text x="336" y="342" text-anchor="middle" fill="#ffd98a">新 · 传送带问题</text></g>
</svg>'''
    body = f'''
<div class="m-pad" style="padding-top:8px">
  <div class="row between"><h3 class="serif t20">晚上好，阿星</h3><span class="pill gold">今日 3/5</span></div>
  <p class="sub" style="margin:2px 0 8px">今天点了 3 颗星 · 还差 2 件</p>
  <div class="meter"><i style="width:60%"></i></div>
</div>
<div class="appbar" style="margin-top:8px;padding-top:0">
  <div class="seg"><span class="on">物理</span><span>数学</span></div>
  <div class="row" style="margin-left:auto">
    <div class="seg"><span class="on">星图</span><span>知识树</span></div>
    <span class="iconbtn">{SEARCH_SVG}</span>
  </div>
</div>
<div class="legend" style="left:14px;right:14px;top:128px">
  <span><i></i>前置 / 后继</span><span><i class="c"></i>跨章同源 / 方法关联</span><span><i class="s"></i>教学路径 · 跳过</span><span><i class="d"></i>薄弱 · 迷雾区</span><span><i class="g"></i>走过的余晖</span>
</div>
<div class="map" style="top:180px;bottom:186px">{svg}</div>
<div class="float m" style="position:absolute;left:14px;right:14px;bottom:10px">
  <div class="row between"><span class="k">今日任务</span><span class="sub dim" style="font-size:11px">可收成徽标</span></div>
  <div class="row between mt2"><b class="t16 serif">回响待重做 <span class="mono">2</span> 题</b><span class="btn xs btn-goldline">继续</span></div>
  <div class="row wrap mt2" style="gap:6px"><span class="chip">热身小练 · 5 题</span><span class="chip">冒险沙漏 · 25 分钟</span></div>
</div>'''
    return m_phone(body, status_time="22:41", active="星图")


# ------------------------------------------------------------------ M-02 星点详情抽屉
def m02():
    svg = '''
<svg viewBox="0 0 390 168" preserveAspectRatio="xMidYMid meet" role="img" aria-label="星图局部：选中动量守恒及其连线">
  <path class="e trail" d="M64 46 L156 104"/>
  <path class="e" d="M156 104 L182 28"/>
  <path class="e" d="M272 58 L156 104"/>
  <path class="e" d="M156 104 L262 110"/>
  <path class="e" d="M262 110 L336 96"/>
  <path class="e" d="M272 58 L262 110"/>
  <g class="nd lit"><circle class="c" cx="64" cy="46" r="6"/><text x="64" y="32" text-anchor="middle">牛顿运动定律</text></g>
  <g class="nd lit"><circle class="c" cx="182" cy="28" r="5"/><text x="182" y="14" text-anchor="middle">动能定理</text></g>
  <g class="nd learn"><circle class="c" cx="272" cy="58" r="5"/><text x="272" y="44" text-anchor="middle">机械能守恒</text></g>
  <g class="nd sel"><circle class="halo" cx="156" cy="104" r="16"/><circle class="r" cx="156" cy="104" r="11"/><circle class="c" cx="156" cy="104" r="7"/><text x="156" y="138" text-anchor="middle">动量守恒</text></g>
  <g class="nd learn"><circle class="c" cx="262" cy="110" r="5"/><text x="262" y="97" text-anchor="middle">碰撞</text></g>
  <g class="nd learn"><circle class="c" cx="336" cy="96" r="5"/><text x="336" y="82" text-anchor="middle">反冲</text></g>
</svg>'''
    body = f'''
<div class="appbar" style="padding:8px 16px 0">
  <div class="seg"><span class="on">物理</span><span>数学</span></div>
  <div class="row" style="margin-left:auto"><div class="seg"><span class="on">星图</span><span>知识树</span></div><span class="iconbtn">{SEARCH_SVG}</span></div>
</div>
<div class="map" style="top:44px;bottom:600px">{svg}</div>
<div class="drawer" style="height:600px">
  <div class="grab"></div>
  <div style="flex:1 1 auto;min-height:0;padding:2px 16px 0;display:flex;flex-direction:column;gap:9px;overflow:hidden">
    <div class="row between" style="align-items:flex-start">
      <div><h3 class="serif t20">动量守恒</h3><div class="sub" style="margin-top:2px">选必一 · 第一章 · 考频 高 · 难度 中 · 上次练习 3 天前</div></div>
      <span class="pill gold">在学</span>
    </div>
    <div class="row wrap" style="gap:4px 12px">
      <span class="st"><span class="dot ok"></span>已学 · 前两章</span>
      <span class="st" style="color:var(--gold)"><span class="dot gold"></span>在学 · 当前</span>
      <span class="st"><span class="dot ring"></span>跳过 · 必修三</span>
      <span class="st"><span class="dot warn"></span>待补 · 先补必修三</span>
    </div>
    <div class="card s" style="padding:10px 12px">
      <div class="row between"><span class="k">知识总结卡 · 总库只读</span><span class="pill plain">v3 · 已通过</span></div>
      <p class="t135 mt2" style="margin-bottom:3px"><b>概念</b>　系统不受外力或所受外力之和为零时，总动量保持不变。</p>
      <p class="mono" style="margin-bottom:3px;font-size:12px;color:var(--ink-2)">m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′　（ΣF外 = 0）</p>
      <p class="t135" style="margin-bottom:0"><b>适用条件</b>　内力远大于外力时近似成立；碰撞、爆炸、反冲。</p>
      <div class="row between mt2"><span class="sub">出处签 A 级 · 已核验 · 自编示例</span><span class="btn xs btn-ghost">提交把关台</span></div>
    </div>
    <div>
      <div class="row between"><span class="k">关联星点</span><span class="btn xs btn-ghost">顺着连线走一遍</span></div>
      <div style="display:flex;flex-direction:column;gap:5px;margin-top:6px">
        <div class="row wrap" style="gap:5px"><span class="sub" style="width:42px">前置</span><span class="chip">牛顿运动定律</span><span class="chip">动能定理</span></div>
        <div class="row wrap" style="gap:5px"><span class="sub" style="width:42px">后继</span><span class="chip">碰撞</span><span class="chip">反冲</span><span class="sub" style="margin-left:6px">易混</span><span class="chip">机械能守恒</span></div>
        <div class="row wrap" style="gap:5px"><span class="sub" style="width:42px">跨章</span><span class="chip" style="border-color:rgba(183,156,255,.45);color:var(--violet)">矢量运算</span><span class="sub" style="margin-left:6px">方法</span><span class="chip" style="border-color:rgba(183,156,255,.45);color:var(--violet)">守恒思想 · 连接体</span></div>
      </div>
    </div>
    <div class="row" style="gap:8px">
      <div class="card s grow"><span class="k">我的掌握度</span><b class="mono t16" style="display:block;margin-top:1px">42%</b><div class="meter mt2"><i style="width:42%"></i></div></div>
      <div class="card s grow"><span class="k">回响错题</span><b class="mono t16" style="display:block;margin-top:1px">3</b></div>
      <div class="card s grow"><span class="k">我的笔记</span><b class="mono t16" style="display:block;margin-top:1px">2</b></div>
    </div>
  </div>
  <div class="inputbar" style="gap:8px">
    <span class="btn btn-ghost grow" style="padding:9px 6px">记一笔</span>
    <span class="btn btn-primary grow" style="padding:9px 6px">去练</span>
    <span class="btn btn-violet grow" style="padding:9px 6px">问派蒙</span>
  </div>
</div>'''
    return m_phone(body, status_time="22:43", tab=False, shot=False, full=True)


# ------------------------------------------------------------------ M-03 手机笔记页
def m03():
    body = f'''
<div class="appbar">
  <span class="back">‹</span>
  <h3 class="serif t20">动量守恒 · 我的笔记</h3>
  <span class="pill gold">在学</span>
  <span class="iconbtn">{EDIT_SVG}</span>
</div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:8px">
  <div class="row between"><span class="sub">2 条笔记 · 1 条改写待确认</span><span class="pill plain">只存本地</span></div>
  <div class="card m">
    <div class="row between"><span class="sub">今天 22:12 · 手写</span><span class="pill plain">个人批注</span></div>
    <p class="note-body">先选系统，再判受力。把两个木块看成一个系统，摩擦是内力，方向别错，整题就成。上次就是漏了地面摩擦。</p>
    <div class="photo" style="height:48px;background:#e4eaf7;margin-top:8px">
      <svg viewBox="0 0 320 48" style="position:absolute;inset:0;width:100%;height:100%" fill="none" stroke="#1b2440" stroke-width="1.6" stroke-linecap="round">
        <path d="M18 32c14-22 26-22 40 0s26 22 40 0"/><path d="M122 30h46"/><path d="M186 22l24 18M210 22l-24 18"/>
      </svg>
      <span class="mask" style="position:absolute;right:6px;bottom:4px">手写附件 · 1 页</span>
    </div>
  </div>
  <div class="card s">
    <div class="row between"><span class="sub"><b style="font-weight:600;color:var(--ink-2)">错题记录</b> · 昨天 21:05 · 拍错题</span><span class="pill gold">回响 · 原题</span></div>
    <p class="t135" style="margin:3px 0 0">自编示例：光滑水平面上，A 以 3 m/s 撞上静止的 B，碰后两物共速。求 B 的质量范围。</p>
  </div>
  <div class="card m" style="border-color:rgba(183,156,255,.35)">
    <div class="row between"><span class="pill violet">AI 生成</span><span class="sub">问派蒙 · 增补知识 · 草稿未写入</span></div>
    <p class="t135 mt2" style="margin-bottom:6px">系统动量守恒只说明「总动量不变」。碰撞中若两物粘在一起，动能会转成内能，这时机械能不守恒，不能直接套机械能守恒式。</p>
    <div class="diff">
      <div class="ln ctx"><span class="sg">·</span><span class="tx">系统动量守恒只说明「总动量不变」。</span></div>
      <div class="ln del"><span class="sg">−</span><span class="tx">碰撞过程中动能一定守恒。</span></div>
      <div class="ln add"><span class="sg">＋</span><span class="tx">碰后粘在一起时，动能转成内能，机械能不守恒。</span></div>
    </div>
    <p class="sub" style="margin:6px 0 0">依据：星点「动量守恒」知识总结 · 适用条件；出处签 自编示例。<br>只写入个人笔记；总库改动走「提交把关台」。</p>
    <div class="btn-row fill" style="gap:6px;margin-top:6px"><span class="btn sm btn-ghost">再改一版</span><span class="btn sm btn-ghost">撤销</span><span class="btn sm btn-primary">写入笔记</span></div>
  </div>
</div>
<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0">
  <span class="iconbtn">{MIC_SVG}</span>
  <span class="inp" style="color:var(--dim);flex:1 1 auto">写点什么，或长按正文选一段问派蒙</span>
  <span class="iconbtn">{SEND_SVG}</span>
</div>'''
    return m_phone(body, status_time="22:44", active="星图")


# ------------------------------------------------------------------ M-04 问派蒙浮层
def m04():
    body = f'''
<div class="appbar">
  <span class="back">‹</span><h3 class="serif t20">动量守恒 · 我的笔记</h3><span class="pill gold">在学</span>
</div>
<div class="m-pad" style="opacity:.42;padding-top:8px">
  <div class="card m"><p class="t135" style="margin:0">先选系统，再判受力。把两个木块看成一个系统，摩擦是内力，方向别错，整题就成。</p></div>
  <div class="card m mt2"><p class="t135" style="margin:0">系统动量守恒只说明「总动量不变」。</p></div>
</div>
<div class="scrim"></div>
<div class="drawer" style="height:540px">
  <div class="grab"></div>
  <div style="flex:1 1 auto;min-height:0;padding:2px 16px 0;display:flex;flex-direction:column;gap:9px;overflow:hidden">
    <div class="row between">
      <h3 class="serif t16" style="font-size:18px">问派蒙</h3>
      <span class="row" style="gap:6px"><span class="pill violet">AI 已配置 · 本地 API</span><span class="iconbtn sm">⌄</span></span>
    </div>
    <div class="row wrap" style="gap:6px">
      <span class="chip">动量守恒 · 知识总结第 2 段 <span class="x">×</span></span>
      <span class="chip">我的笔记 · 手写一条 <span class="x">×</span></span>
      <span class="chip" style="border-style:dashed">＋ 加上下文</span>
    </div>
    <div class="bubble me">
      <div class="meta">「内力远大于外力时可近似守恒」</div>
      就这个问：这里为什么不能直接用动能定理？
    </div>
    <div class="bubble ai">
      <div class="meta"><span class="pill violet">AI 生成</span><span>参考解析，非高考评分口径</span></div>
      动能定理的量是<b>单个物体</b>的动能变化；动量守恒看的是<b>系统总动量</b>，内力在系统里互相抵消。连接体里内力做功不为零，所以两条式子不能互换。
      <div class="basis">依据：星点「动量守恒」知识总结 · 适用条件一条；出处签 自编示例</div>
    </div>
    <div class="btn-row" style="gap:6px"><span class="btn xs btn-violet">＋ 增补知识</span><span class="btn xs btn-violet">拆题</span><span class="btn xs btn-violet">改笔记</span><span class="btn xs btn-violet">出变式</span></div>
  </div>
  <div class="inputbar">
    <span class="iconbtn">{MIC_SVG}</span>
    <span class="inp" style="color:var(--dim);flex:1 1 auto">问派蒙，或先选一段文字</span>
    <span class="iconbtn">{SEND_SVG}</span>
  </div>
</div>
<div class="orb" style="position:absolute;right:16px;bottom:556px;z-index:5"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/></svg></div>'''
    return m_phone(body, status_time="22:46", tab=False, shot=False, full=True)


# ------------------------------------------------------------------ M-05 拍照批改 · 取景与提交
def m05():
    body = f'''
<div class="appbar"><span class="back">‹</span><h3 class="serif t20">拍答卷</h3><span class="pill gold">草稿</span></div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px">
  <div class="wf">
    <span class="s3 cur"><i></i>拍答卷</span><span class="l3"></span>
    <span class="s3"><i></i>切题</span><span class="l3"></span>
    <span class="s3"><i></i>逐点批阅</span><span class="l3"></span>
    <span class="s3"><i></i>批阅笺</span>
  </div>
  <div class="paper" style="height:318px">
    <span class="corner tl"></span><span class="corner tr"></span><span class="corner bl"></span><span class="corner br"></span>
    <span class="ln3" style="top:54px;width:38%"></span><span class="ln3" style="top:82px;width:52%"></span><span class="ln3" style="top:110px;width:44%"></span>
    <span class="hand" style="left:14%;top:146px;width:40%"></span><span class="hand" style="left:14%;top:170px;width:56%"></span><span class="hand" style="left:14%;top:194px;width:34%"></span>
    <span class="ln3" style="top:236px;width:48%"></span><span class="ln3" style="top:262px;width:36%"></span>
    <span class="hand" style="left:14%;top:286px;width:50%"></span>
    <span class="tagbox" style="position:absolute;left:10%;top:134px;padding:1px 6px;border-radius:4px;background:var(--gold);color:#1a1408;font-size:10px;font-weight:700">题 1</span>
    <span class="mask" style="position:absolute;left:50%;top:10px;transform:translateX(-50%)">署名 · 录入时已切掉</span>
  </div>
  <p class="sub center" style="margin:0">对齐答题页，四角入框</p>
  <div class="note-line">识别器：mock · 置信度 0.00<br>当前为占位识别器，文本需人工校对；切题与框选先人工确认，不自动定稿。</div>
  <div class="row" style="gap:8px">
    <div class="card s grow" style="border-color:rgba(124,196,255,.3)"><span class="k">第 1 页 · 已拍</span><div class="photo mt2" style="height:34px"><span class="ink" style="left:6px;top:8px;width:60%"></span><span class="ink" style="left:6px;top:18px;width:44%"></span></div></div>
    <div class="card s grow" style="border-color:rgba(255,217,138,.55)"><span class="k" style="color:var(--gold)">第 2 页 · 当前取景</span><div class="photo mt2" style="height:34px"><span class="ink" style="left:6px;top:8px;width:52%"></span><span class="ink" style="left:6px;top:18px;width:66%"></span></div></div>
    <div class="card s grow" style="border-style:dashed"><span class="k">第 3 页 · 待拍</span><div class="mt2" style="height:34px;border:1px dashed var(--line);border-radius:6px"></div></div>
  </div>
  <p class="sub center" style="margin:0">可提交：jpeg · png · webp · pdf　单页 ≤ 20 MiB；超限在选文件时拦下</p>
</div>
<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;flex-direction:column;align-items:stretch;gap:7px;padding:10px 16px">
  <span class="btn btn-primary block" style="padding:11px 18px">拍这张</span>
  <div class="btn-row fill"><span class="btn sm btn-ghost">重拍</span><span class="btn sm btn-ghost">从相册选</span></div>
</div>'''
    return m_phone(body, status_time="22:50", tab=False, shot=False, full=True)


# ------------------------------------------------------------------ M-06 批改结果总览
def m06():
    body = '''
<div class="appbar"><span class="back">‹</span><h3 class="serif t20">批阅笺 · 第 2 题</h3><span class="pill plain">自编示例 · Q-0107</span></div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px;padding-bottom:104px">
  <div class="card m">
    <div class="row" style="gap:14px">
      <svg class="ring" width="78" height="78" viewBox="0 0 78 78" role="img" aria-label="得分 4 分，满分 8 分">
        <circle class="trk" cx="39" cy="39" r="33"/>
        <circle class="val" cx="39" cy="39" r="33" stroke-dasharray="104 207" transform="rotate(-90 39 39)"/>
        <text x="39" y="38" text-anchor="middle" font-size="20">4</text>
        <text x="39" y="53" text-anchor="middle" font-size="10" fill="#aebbe0">/ 8 分</text>
      </svg>
      <div class="grow">
        <h4 class="sans t16">碰撞与动量守恒</h4>
        <span class="sub">评分细则 v2 · 推导 · 自编示例</span>
        <div class="row wrap mt2" style="gap:4px 10px">
          <span class="st"><span class="dot ok"></span>命中 3</span>
          <span class="st"><span class="dot danger"></span>漏点 1</span>
          <span class="st"><span class="dot warn"></span>存疑 1 · 2 分待定</span>
        </div>
        <div class="bar mt2"><i style="width:50%"></i></div>
        <span class="sub" style="display:block;margin-top:3px">已得 4 分 · 存疑 2 分待定（最高 6 分）</span>
      </div>
    </div>
  </div>
  <div class="row wrap" style="gap:6px">
    <span class="k">错因归类</span><span class="pill gold">概念不清</span><span class="pill plain">表达不规范</span><span class="pill plain">公式记错</span><span class="pill plain">审题失误</span>
  </div>
  <div>
    <div class="row between"><span class="k">逐采分点</span><span class="sub">点一项看解析 · 存疑项点「我来定」</span></div>
    <div class="lst" style="margin-top:2px">
      <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">判定系统合外力为零</div><div class="t2">写出了系统与合外力判断</div></div><span class="mono t12 right" style="color:var(--ink-2)">命中 2/2</span></div>
      <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">标明正方向</div><div class="t2">规定向右为正</div></div><span class="mono t12 right" style="color:var(--ink-2)">命中 1/1</span></div>
      <div class="row2"><span class="dot danger" style="margin-top:6px"></span><div class="tx"><div class="t1">列出动量守恒式</div><div class="t2">缺 m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′</div></div><span class="mono t12 right" style="color:var(--ink-2)">漏点 0/2</span></div>
      <div class="row2" style="background:rgba(255,184,92,.06);border-radius:8px;padding-left:6px;padding-right:4px"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">碰后共速的说明</div><div class="t2">只写了数值，未说明「碰后两物共速」</div></div><span class="btn xs btn-goldline">我来定</span></div>
      <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">结果与单位</div><div class="t2">v = 2 m/s，数值与单位齐全</div></div><span class="mono t12 right" style="color:var(--ink-2)">命中 1/1</span></div>
    </div>
  </div>
  <div class="card s">
    <div class="row between"><span class="k">建议写法</span><span class="sub">依据错因与采分点 · 自编示例</span></div>
    <p class="t135" style="margin:4px 0 0">取 A、B 为系统，水平方向合外力为零，规定向右为正。碰后两物共速 v：2×3 + 1×0 = (2+1)v，解得 v = 2 m/s。</p>
  </div>
</div>
<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;flex-direction:column;align-items:stretch;gap:5px;padding:9px 14px">
  <div class="btn-row" style="gap:8px;flex-wrap:nowrap"><span class="btn btn-primary grow" style="padding:9px 12px">逐点看</span><span class="btn btn-violet grow" style="padding:9px 12px">问派蒙</span><span class="btn btn-off" style="padding:9px 12px;font-size:12px">存入回响 · 概念扩展</span></div>
  <span class="why" style="margin:0">存入回响为概念扩展（四阶链路未实现前先存本机）；有评分细则才给分，无细则整页只出「参考解析，非高考评分口径」。</span>
</div>'''
    return m_phone(body, status_time="22:52", tab=False, shot=False, full=True)


# ------------------------------------------------------------------ M-07 逐采分点批阅
def m07():
    body = '''
<div class="appbar"><span class="back">‹</span><h3 class="serif t20">逐点批阅</h3><span class="pill plain">采分点 4 / 5</span><span class="pill warn">存疑待定</span></div>
<div class="m-pad" style="display:flex;flex-direction:column;gap:8px;padding-top:6px;padding-bottom:72px">
  <div class="row" style="gap:10px;align-items:stretch">
    <div class="card s" style="flex:0 0 140px;display:flex;flex-direction:column">
      <span class="k">作答局部 · 示意</span>
      <div class="photo mt2" style="height:132px;background:#dfe6f5">
        <span class="ink" style="left:8px;top:12px;width:70%"></span><span class="ink" style="left:8px;top:26px;width:56%"></span>
        <span class="ink" style="left:8px;top:40px;width:78%"></span><span class="ink" style="left:8px;top:54px;width:60%"></span>
        <span class="ink" style="left:8px;top:98px;width:52%"></span><span class="ink" style="left:8px;top:112px;width:40%"></span>
        <span class="box" style="left:4px;top:80px;right:4px;height:46px"></span>
        <span class="tagbox" style="left:4px;top:80px">框选 · 人工</span>
      </div>
      <div class="row between mt2"><span class="sub">整页位置</span><span class="pill plain">第 2 题</span></div>
      <div class="photo mt2" style="height:24px"><span class="box" style="left:24%;top:3px;width:46%;height:18px"></span></div>
    </div>
    <div class="card s grow">
      <span class="k">采分点 · 第 4 点</span>
      <h4 class="sans t16 mt2">碰后共速的说明</h4>
      <span class="sub">2 分 · 评分细则 v2 · 推导</span>
      <p class="t135 mt2" style="margin-bottom:5px">写明碰后两物粘在一起、具有共同速度 v；只写数值不给分。</p>
      <div class="card s" style="background:rgba(9,17,42,.5)">
        <span class="k">我的作答片段（识别自写）</span>
        <p class="mono" style="font-size:12px;margin:3px 0 0;color:var(--ink-2)">2×3 = (2+1)v，碰后共速</p>
      </div>
      <div class="row wrap mt2" style="gap:4px 6px"><span class="pill violet">AI 生成 · 待复核</span><span class="sub" style="font-size:11px">依据：细则第 4 点 · 人工复核后留痕</span></div>
    </div>
  </div>
  <div class="note-line">存疑项必须人工定夺才能定稿，AI 不硬判；人工点一次即覆盖并留痕。</div>
  <div class="card s">
    <div class="row between"><span class="k">本点得分 · 我来定</span><span class="sub">步进 1 分 · 满分 2 分</span></div>
    <div class="row mt2" style="gap:8px"><span class="iconbtn sm">−</span><b class="mono t16">1</b><span class="iconbtn sm">＋</span><span class="mono t12 dim">/ 2 分</span><span class="pill warn" style="margin-left:auto">存疑待定</span></div>
  </div>
  <div class="btn-row fill" style="gap:6px"><span class="btn sm btn-goldline">给 2 分</span><span class="btn sm btn-ghost">给 1 分</span><span class="btn sm btn-ghost">给 0 分</span></div>
  <div class="btn-row fill" style="gap:6px"><span class="btn sm btn-ghost">‹ 上一处</span><span class="btn sm btn-ghost">下一处 ›</span></div>
  <div class="card s">
    <span class="k">批注</span>
    <span class="inp sm mt2" style="color:var(--dim);display:block">写一句：错在哪、怎么改</span>
    <div class="row wrap mt2" style="gap:5px"><span class="pill plain">表达不规范</span><span class="pill plain">概念不清</span><span class="pill plain">公式记错</span><span class="pill plain">审题失误</span></div>
  </div>
</div>
<div class="inputbar" style="position:absolute;left:0;right:0;bottom:0;gap:8px"><span class="btn btn-ghost grow">跳过这一处</span><span class="btn btn-primary grow">存这一处</span></div>'''
    return m_phone(body, status_time="22:54", tab=False, shot=False, full=True)


# ------------------------------------------------------------------ M-08 刷题模式（专注态）
def m08():
    body = '''
<div class="focusbar"><span class="exit">退出</span><span class="mid">3 / 10</span><span class="tm">04:12</span></div>
<div class="pline2"><span class="cur" style="left:30%"></span></div>
<div style="padding:16px 18px 68px;display:flex;flex-direction:column;gap:14px">
  <div class="row wrap" style="gap:6px"><span class="pill plain">物理 · 机械能守恒</span><span class="sub">在学</span></div>
  <p class="stem" style="margin:0">质量 2 kg 的物块从高 1.8 m 的光滑斜面顶端由静止下滑，到达水平面后继续运动。求物块到达斜面底端时的速度大小，并说明下滑过程中机械能是否守恒。（g 取 10 m/s²）</p>
  <div class="col g3">
    <div class="opt"><span class="k2">A</span>4 m/s，机械能守恒</div>
    <div class="opt on"><span class="k2">B</span>6 m/s，机械能守恒</div>
    <div class="opt"><span class="k2">C</span>4 m/s，机械能不守恒</div>
    <div class="opt"><span class="k2">D</span>6 m/s，机械能不守恒</div>
  </div>
  <div class="card m" style="border-style:dashed;padding:10px 12px">
    <div class="row between"><span class="sub">本题草稿 · 已存本机（选 B）</span><span class="mono t12 dim">04:12</span></div>
    <div class="inp sm mt2" style="color:var(--dim)">选填：补一句推导（不会就标存疑）</div>
  </div>
  <div class="sub center" style="font-size:11px;color:var(--dim)">导航已收起 · 星点归零 · 无动效 · 屏幕常亮</div>
</div>
<div class="focus-actions" style="position:absolute;left:0;right:0;bottom:0;background:rgba(7,14,34,.72)"><span>‹ 上一题</span><span class="mid2">标记存疑</span><span>下一题 ›</span></div>'''
    return m_phone(body, status_time="23:02", who="屏幕常亮", tab=False, shot=False, focus=True)


# ------------------------------------------------------------------ M-09 冒险沙漏 · 计时器（专注态）
def m09():
    body = '''
<div class="focusbar"><span class="exit">退出</span><span class="mid" style="font-family:var(--sans)">冒险沙漏</span><span class="q">第 3 轮</span></div>
<div style="position:absolute;left:0;right:0;top:40px;bottom:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:0 24px 28px">
  <svg class="hourglass" width="80" height="116" viewBox="0 0 64 96" aria-hidden="true">
    <path d="M12 6h40M12 90h40"/><path d="M14 6c0 22 18 26 18 42s-18 20-18 42"/><path d="M50 6c0 22-18 26-18 42s18 20 18 42"/>
    <path class="sand" d="M22 14h20c0 14-10 18-10 26s10 12 10 26H22c0-14 10-18 10-26S22 28 22 14z"/>
  </svg>
  <svg width="164" height="164" viewBox="0 0 164 164" role="img" aria-label="倒计时环：剩余 18 分 20 秒">
    <circle cx="82" cy="82" r="70" fill="none" stroke="rgba(124,196,255,.16)" stroke-width="1.5"/>
    <circle cx="82" cy="82" r="70" fill="none" stroke="#7cc4ff" stroke-width="1.6" stroke-linecap="round" stroke-dasharray="117 440" transform="rotate(-90 82 82)"/>
    <circle cx="82" cy="12" r="3" fill="#ffd98a"/>
    <text x="82" y="84" text-anchor="middle" font-size="30" fill="#eef3ff" font-family="Cascadia Mono,Consolas,monospace">18:20</text>
    <text x="82" y="104" text-anchor="middle" font-size="11" fill="#aebbe0">剩余</text>
  </svg>
  <div class="center">
    <h3 class="serif" style="font-size:18px;font-weight:600">物理 · 回响原题</h3>
    <div class="sub" style="margin-top:3px">10 题 · 在学 · 本轮 25:00 · 已专注 6:40</div>
  </div>
  <div class="btn-row fill" style="width:100%;gap:10px"><span class="btn btn-ghost grow">暂停</span><span class="btn btn-ghost grow">结束</span></div>
  <div class="card m" style="width:100%">
    <div class="row between"><span class="k">结束以后</span><span class="pill plain">草稿自动保存</span></div>
    <p class="t135" style="margin:4px 0 0">写一句小结：做了几题、卡在哪；可关联到某题或某星点，计入今日专注时长。</p>
  </div>
  <span class="sub center" style="font-size:11px;color:var(--dim)">中途退出会先问：保存草稿并退出？ · 屏幕常亮 · 无动效</span>
</div>'''
    return m_phone(body, status_time="23:10", who="屏幕常亮", tab=False, shot=False, focus=True)


PAGES = [
    ("m01", "M-01 星图首页", m01),
    ("m02", "M-02 星点详情抽屉", m02),
    ("m03", "M-03 手机笔记", m03),
    ("m04", "M-04 问派蒙浮层", m04),
    ("m05", "M-05 拍照批改 · 取景与提交", m05),
    ("m06", "M-06 批改结果总览", m06),
    ("m07", "M-07 逐采分点批阅", m07),
    ("m08", "M-08 刷题模式（专注态）", m08),
    ("m09", "M-09 冒险沙漏 · 计时器（专注态）", m09),
]
