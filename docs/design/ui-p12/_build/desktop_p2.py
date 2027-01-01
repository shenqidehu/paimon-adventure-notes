# -*- coding: utf-8 -*-
"""电脑端 P2 效果图：D-13 万卷库 · 题型卡（P2）、D-17 卷轴工坊 · 选题单与四阶矩阵（P2）与 1 个关键状态。"""
from ui import d_win, d_head, d_toolbar, d_pad, tag, pill, btn, checks5, col


# ================================================================== D-13 万卷库 · 题型卡（P2）
def d13():
    head = d_head(
        "学习 / 万卷库 /", "题型卡",
        extra='<span class="pill gold">万卷库</span>',
        tools=('<div class="seg"><span class="on">按知识点</span><span>按思考方式</span></div>'
               '<span class="inp sm" style="width:176px;color:var(--dim)">搜索题型 / 知识点 / 思考方式</span>'
               '<span class="btn sm btn-ghost">＋ 新建题型卡</span>'),
    )
    tb = d_toolbar(
        '<span class="k">学科</span><span class="pill gold">物理</span><span class="pill plain">数学</span>'
        '<span class="k" style="margin-left:8px">状态</span><span class="pill plain">全部</span><span class="pill plain">已通过</span><span class="pill plain">待审</span><span class="pill plain">草稿</span>'
        '<span class="k" style="margin-left:8px">难度</span><span class="pill plain">全部</span><span class="pill plain">基础</span><span class="pill plain">中档</span><span class="pill plain">压轴</span>'
        '<span class="dim t12" style="margin-left:auto">结果数实时：6 张 · 已通过 4</span>'
    )
    rows = [
        ("碰撞中的动量守恒", "动量守恒", "守恒思想 · 模型建构", "中", "高", 62, "已通过", "ok"),
        ("爆炸与反冲模型", "动量守恒", "守恒思想", "中", "中", 35, "已通过", "ok"),
        ("轻绳连接体的机械能守恒", "机械能守恒", "模型建构", "中", "高", 48, "已通过", "ok"),
        ("单摆周期与图像", "简谐运动", "图像法", "基础", "中", 71, "已通过", "ok"),
        ("碰撞后共速的动能损失", "动量守恒", "能量观点", "中", "低", None, "草稿", "dim"),
        ("弹簧振子的能量", "简谐运动", "能量观点", "中", "低", None, "待审", "warn"),
    ]
    trs = ""
    for i, (name, kp, think, diff, freq, mast, st, dotc) in enumerate(rows):
        on = i == 0
        mast_html = ('<span class="dim" style="font-size:11px">—</span>' if mast is None else
                     f'<div class="row" style="gap:6px;flex-wrap:nowrap"><div class="meter" style="width:44px;margin:0"><i style="width:{mast}%"></i></div><span class="mono" style="font-size:11px">{mast}%</span></div>')
        ai = '<span class="pill violet" style="font-size:9.5px;padding:0 6px;margin-left:4px">AI 归纳</span>' if i in (0, 1) else ""
        trs += (
            f'<tr class="{"on" if on else ""}"><td><div style="font-size:12.5px;line-height:1.45;color:var(--ink)">{name}{ai}</div>'
            f'<div class="dim" style="font-size:10.5px;margin-top:1px">知识点：{kp}</div></td>'
            f'<td style="font-size:11.5px;color:var(--ink-2)">{think}</td>'
            f'<td><span style="font-size:11.5px;color:var(--ink-2)">{diff}</span><div class="dim" style="font-size:10.5px">考频 {freq}</div></td>'
            f'<td>{mast_html}</td>'
            f'<td><span class="st" style="font-size:11px"><span class="dot {dotc}"></span>{st}</span></td></tr>'
        )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>题型卡列表</h4><span class="more">GET /question-types · 共 6 张</span></div>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th style="width:31%">题型名 / 知识点</th><th style="width:22%">思考方式</th><th style="width:13%">难度 / 考频</th><th style="width:17%">掌握度</th><th>状态</th></tr></thead>
    <tbody>{trs}</tbody>
  </table></div>
  <div class="row between" style="margin-top:6px"><span class="sub" style="font-size:11px">共 6 张 · 每页 20 · 游标 c_demo_2</span><span class="sub" style="font-size:11px">状态只能经把关台流转</span></div>
  <div class="why">「新建题型卡」：S3 已补 POST /question-types（创建草稿）与 PATCH；列表 / 详情为总库只读内容。AI 归纳条目带「AI 生成」标与依据题号；人工审核后发布版本 v1 / v2。</div>
</div>
<div class="panel m" style="padding:10px 12px;margin-top:10px">
  <div class="section-h"><h4>按思考方式看同一批题型卡</h4><span class="more">双索引 · 另一维</span></div>
  <div class="row wrap" style="gap:6px">
    <span class="chip" style="border-color:rgba(255,217,138,.45);color:var(--gold)">守恒思想 · 3 张</span>
    <span class="chip">模型建构 · 2 张</span><span class="chip">图像法 · 1 张</span><span class="chip">能量观点 · 2 张</span><span class="chip">等效替代 · 0 张</span>
  </div>
  <div class="sub" style="margin-top:6px;font-size:11.5px;line-height:1.65">同一张题型卡可挂多个思考方式：按知识点看「这类题长什么样」，按思考方式看「这种思路用在哪些题上」。0 张的标签保留，不隐藏。</div>
</div>
<div class="panel m" style="padding:10px 12px;margin-top:10px">
  <div class="section-h"><h4>空结果口径</h4><span class="more">筛选无命中时</span></div>
  <div class="empty" style="padding:8px 10px;font-size:11.5px;line-height:1.6">没有符合筛选的题型卡。<span class="dim">试着放宽状态 / 难度，或换一个知识点。</span></div>
</div>'''
    right = '''
<div class="panel m" style="padding:10px 14px">
  <div class="row between" style="align-items:flex-start">
    <div class="row wrap" style="gap:6px"><h4 class="serif" style="font-size:18px">碰撞中的动量守恒</h4><span class="pill violet">AI 归纳 · 依据 3 题</span><span class="pill ok">已通过 · v2</span><span class="pill gold">在学</span></div>
    <div class="row" style="gap:6px;flex:0 0 auto"><span class="btn xs btn-ghost">编辑题型卡</span><span class="btn xs btn-ghost">看把关记录</span><span class="btn xs btn-primary">加入选题单</span></div>
  </div>
  <div class="row wrap" style="gap:5px;margin-top:6px">
    <span class="pill plain">qt_demo01</span><span class="pill plain">别名 碰撞模型</span><span class="pill plain">学科 物理</span><span class="pill plain">知识点 动量守恒</span>
    <span class="pill plain">思考方式 守恒思想 / 模型建构</span><span class="pill plain">适用题型 选择 / 解答</span><span class="pill plain">难度区间 中</span><span class="pill plain">考频 高</span>
    <span class="pill plain">来源 自编示例 · A 级已核验</span><span class="pill plain">状态 已通过（只读）</span>
  </div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="row top" style="gap:6px"><span class="k" style="width:96px;flex:0 0 96px;padding-top:3px">① 题眼信号</span>
    <div class="grow"><span class="t135" style="font-size:12.5px">两物体作用时间极短；只给初末速度、求共同速度；出现「碰撞」「爆炸」「反冲」「恰好不相撞」。</span></div></div>
  <div class="row top" style="gap:6px;margin-top:6px"><span class="k" style="width:96px;flex:0 0 96px;padding-top:3px">② 相似点</span>
    <div class="grow"><span class="t135" style="font-size:12.5px">系统合外力为零（或内力远大于外力）；只比较初、末两个状态；先选系统，再列守恒式；已知量与所求都围绕速度。</span></div></div>
  <div class="row top" style="gap:6px;margin-top:6px"><span class="k" style="width:96px;flex:0 0 96px;padding-top:3px">③ 做题流程</span>
    <div class="grow" style="display:flex;flex-direction:column;gap:4px">
      <div class="row top" style="gap:6px"><span class="tag sky" style="flex:0 0 auto">1</span><span class="t135" style="font-size:12.5px"><b>选系统</b>　把发生作用的物体看成一个系统。<span class="dim">依据：内力成对出现，不改变系统总动量</span></span></div>
      <div class="row top" style="gap:6px"><span class="tag sky" style="flex:0 0 auto">2</span><span class="t135" style="font-size:12.5px"><b>判外力、定正向</b>　检查合外力是否为零（或内力远大于外力），规定正方向。<span class="dim">易错：漏判地面摩擦</span></span></div>
      <div class="row top" style="gap:6px"><span class="tag sky" style="flex:0 0 auto">3</span><span class="t135" style="font-size:12.5px"><b>列式代入</b>　m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′，速度带符号，结果回到实际方向。</span></div>
    </div></div>
  <div class="row top" style="gap:6px;margin-top:6px"><span class="k" style="width:96px;flex:0 0 96px;padding-top:3px">④ 易错与规范</span>
    <div class="grow"><span class="t135" style="font-size:12.5px">把「内力远大于外力」当成「合外力为零」；不规定正方向；只写数值不写单位与方向；不说明「碰撞时间极短」的近似条件；结果不检验合理性（如碰后总动能增加）。</span></div></div>
  <div class="row top" style="gap:6px;margin-top:6px"><span class="k" style="width:96px;flex:0 0 96px;padding-top:3px">⑤ 典型例题与变式</span>
    <div class="grow" style="display:flex;flex-direction:column;gap:3px">
      <div class="row" style="gap:6px"><span class="tag plain" style="font-family:var(--mono);font-size:10.5px">q_demo01</span><span class="t135" style="font-size:12.5px">例 1 · 基础 · 3 分 · 碰撞后共速求质量范围</span><span class="pill ok" style="margin-left:auto">自编示例 · 已核验</span></div>
      <div class="row" style="gap:6px"><span class="tag plain" style="font-family:var(--mono);font-size:10.5px">q_demo03</span><span class="t135" style="font-size:12.5px">例 2 · 中档 · 8 分 · 滑块—弹簧：求共同速度与最大弹性势能</span><span class="pill ok" style="margin-left:auto">自编示例 · 已核验</span></div>
      <div class="row" style="gap:6px"><span class="tag plain" style="font-family:var(--mono);font-size:10.5px">q_demo05</span><span class="t135" style="font-size:12.5px">变式 · 改题 · 中档 · m₂ 改为 2 kg 后求最大弹性势能</span><span class="pill violet" style="margin-left:auto">AI 生成 · 已复核</span></div>
    </div></div>
  <div class="row top" style="gap:6px;margin-top:6px"><span class="k" style="width:96px;flex:0 0 96px;padding-top:3px">⑥ 我的关联</span>
    <div class="grow row wrap" style="gap:6px"><span class="pill plain">回响中 2 题</span><span class="pill plain">掌握度 62%</span><span class="pill plain">我的笔记 1 条</span><span class="btn xs btn-ghost">看我的笔记</span><span class="btn xs btn-violet">就这个问</span><span class="btn xs btn-off" style="margin-left:auto">组卷 · 概念扩展</span></div></div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="row wrap" style="gap:6px;align-items:center"><span class="k">AI 归纳依据</span><span class="sub" style="font-size:11.5px">相似点 / 做题流程 / 易错点由 AI 对比 3 道已审题归纳（q_demo01、q_demo03、q_demo04），每条结论带题号；人工审核后发布 v2。</span></div>
  <div class="why">七段：① 基本信息（标题区）② 题眼信号 ③ 相似点 ④ 做题流程 ⑤ 易错与规范 ⑥ 典型例题与变式 ⑦ 我的关联。字段口径见 question_type.schema.json。</div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:536px minmax(0,1fr);gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")
    return d_win("万卷库", "万卷库", head + tb + content,
                 ["本地档案 · 已连接服务端", "已选「碰撞中的动量守恒」qt_demo01 · 已通过 v2", "AI 归纳 · 依据 3 题 · 人工审核后发布", "新建 / 编辑题型卡：POST / PATCH /question-types 已实现"])


# ================================================================== D-17 卷轴工坊 · 选题单与四阶矩阵（P2）
def _c5(items):
    return checks5(items).replace('class="checks5"', 'class="checks5 mini"')


_ALL_OK = [("验算", "ok"), ("唯一", "ok"), ("LaTeX", "ok"), ("去重", "ok"), ("超纲", "ok")]


def _cell(tone, title, desc, checks="", footer="", dot="ok"):
    return (
        f'<div class="cell {tone}"><div class="ct"><span class="dot {dot}"></span>{title}</div>'
        f'<div class="cd">{desc}</div>{checks}<div class="cf">{footer}</div></div>'
    )


def _d17_inner():
    head = d_head(
        "学习 / 卷轴工坊 /", "卷轴工坊 · 选题单与四阶矩阵",
        tools='<span class="pill plain">自编示例 · 1 张选题单</span><span class="pill plain">selection-sheets · assemble 只读</span><span class="btn sm btn-ghost">＋ 新建选题单</span>',
    )
    tb = d_toolbar(
        '<span class="k">当前选题单</span><span class="pill gold">动量守恒 · 周末小卷</span><span class="pill plain">draft</span><span class="pill plain">8 题 · 46 分 · 35 分钟</span>'
        '<span class="k" style="margin-left:10px">错题本</span><span class="pill plain">物理 · 3 道错题待排</span>'
        '<span class="dim t12" style="margin-left:auto">组卷（assemble）只读 · 四阶生成与校验五项：概念扩展</span>'
    )
    sheet = [
        ("01", "选择题", "动量变化量（矢量方向）", "3 分 · 基础 · 易"),
        ("02", "选择题", "碰撞中的动量守恒", "3 分 · 基础 · 易"),
        ("03", "实验题", "验证动量守恒（气垫导轨）", "6 分 · 中档"),
        ("04", "解答题", "滑块与弹簧（原错题）", "8 分 · 中档"),
        ("05", "解答题", "碰撞与能量损失", "8 分 · 中档"),
        ("06", "解答题", "板块模型中的相对位移", "6 分 · 中档"),
        ("07", "解答题", "反冲：火箭的速度", "6 分 · 中档"),
        ("08", "解答题", "压轴选做：多次碰撞", "6 分 · 拓展"),
    ]
    sheet_rows = "".join(
        f'<div class="row" style="gap:6px;padding:3px 5px;border-bottom:1px solid var(--line);{"border-radius:7px;background:rgba(255,217,138,.07);box-shadow:inset 0 0 0 1px rgba(255,217,138,.45)" if n == "04" else ""}">'
        f'<span class="dim mono" style="width:11px;font-size:11px">⋮⋮</span><span class="mono dim" style="width:15px;font-size:10.5px">{n}</span>'
        f'<span class="tag plain" style="flex:0 0 auto;font-size:9.5px">{typ}</span>'
        f'<span style="flex:1 1 auto;min-width:0;font-size:12px;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{title}</span>'
        f'<span class="dim" style="font-size:10.5px;white-space:nowrap">{meta}</span><span class="dim" style="font-size:11px">✕</span></div>'
        for n, typ, title, meta in sheet
    )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>选题单清单</h4><span class="more">拖拽调序 · 顺序即卷面顺序</span></div>
  <div class="row wrap" style="gap:5px;margin-bottom:5px"><span class="mono" style="font-size:11.5px;color:var(--ink)">sheet_demo01</span><span class="pill gold">动量守恒 · 周末小卷</span><span class="pill plain">8 题 · 46 分 · 35 分钟</span></div>
  <div style="border:1px solid var(--line);border-radius:8px;padding:2px 3px">{sheet_rows}</div>
  <div class="row between" style="margin-top:6px"><span class="sub" style="font-size:11px">拖拽调序 · <b style="color:var(--warn);font-weight:600">概念扩展</b>（现状：加入时指定 order 插入；移除后顺序自动压缩）</span><span class="btn xs btn-ghost">＋ 从题库加入</span></div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="row between"><span class="k">版式参数</span><span class="sub" style="font-size:11px">占位 · 随打印模板</span></div>
  <div class="row wrap" style="gap:5px;margin-top:5px"><span class="pill plain">纸型 A4</span><span class="pill plain">双栏</span><span class="pill plain">留白 标准</span><span class="pill plain">空白版</span><span class="pill plain">答案另附页</span><span class="pill plain">限时 35 分钟</span><span class="pill plain">难度 2 / 5 / 1</span></div>
  <div class="empty" style="margin-top:8px;padding:9px 10px;text-align:left;display:flex;gap:10px;align-items:center">
    <svg viewBox="0 0 46 60" style="width:36px;height:48px;flex:0 0 auto" aria-hidden="true"><rect x="3" y="3" width="40" height="54" rx="3" fill="rgba(124,196,255,.06)" stroke="rgba(124,196,255,.4)" stroke-dasharray="4 3"/><path d="M11 16h24M11 23h24M11 30h16M11 40h24M11 47h20" stroke="rgba(174,187,224,.5)" stroke-width="1.6" stroke-linecap="round"/><line x1="23" y1="6" x2="23" y2="54" stroke="rgba(255,217,138,.45)" stroke-width="1"/></svg>
    <div><div style="font-size:12.5px;color:var(--ink-2)">A4 预览与打印模板 · 占位</div><div class="sub" style="font-size:11px;margin-top:2px;line-height:1.55">本轮不画假预览；打印机硬件 2027-01-25 后开工。服务端 print/preview 已有，客户端打印页待接。</div></div>
  </div>
</div>'''
    f_on = '<span class="c-check on">✓</span><span class="cd">已选</span>'
    f_off_bad = '<span class="c-check off">×</span><span class="cd" style="color:var(--danger)">不可勾选</span>'
    f_opt = '<span class="c-check"></span><span class="cd">可选</span>'
    cells = {
        "A1": _cell("", "沿用原题 · 5/5", "一阶原题，不改数据", _c5(_ALL_OK), f_on),
        "A2": _cell("sel", "已生成 · 5/5", "m₂ 1→2 kg；设问改求 E_p,max", _c5(_ALL_OK), f_on),
        "A3": _cell("bad", "校验未过 · 4/5", "唯一性：选项 B 与 C 等价", _c5([("验算", "ok"), ("唯一", "bad"), ("LaTeX", "ok"), ("去重", "ok"), ("超纲", "ok")]), f_off_bad, "danger"),
        "A4": _cell("sel", "已生成 · 5/5", "AI 生成·强基难度参考；不冒充真题", _c5(_ALL_OK), f_on),
        "B1": _cell("", "沿用原题 · 5/5", "一阶原题，不改数据", _c5(_ALL_OK), f_on),
        "B2": _cell("bad", "生成失败 · 重试", "本地生成超时；可单格重试", "", '<span class="c-check off">×</span><span class="c-re">重试</span>', "danger"),
        "B3": _cell("sel", "已生成 · 5/5", "改设问为求动能损失；数据不变", _c5(_ALL_OK), f_on),
        "B4": _cell("", "未生成", "四阶难题需先通过三阶", "", '<span class="c-check off">—</span><span class="cd">未生成</span>', "ring"),
        "C1": _cell("", "沿用原题 · 5/5", "一阶原题，可选", _c5(_ALL_OK), f_opt),
        "C2": _cell("", "已生成 · 5/5", "改设问为求相对位移 x_rel", _c5(_ALL_OK), f_opt),
        "C3": _cell("run", "生成中 · 本地", "二阶改题：生成中（不画百分比）", _c5([("验算", "na"), ("唯一", "na"), ("LaTeX", "na"), ("去重", "na"), ("超纲", "na")]), '<span class="c-check off">—</span><span class="cd">生成中</span>', "sky"),
        "C4": _cell("bad", "校验未过 · 3/5", "LaTeX 编译 ✕；超纲 ✕（不在本章路径）", _c5([("验算", "ok"), ("唯一", "ok"), ("LaTeX", "bad"), ("去重", "ok"), ("超纲", "bad")]), f_off_bad, "danger"),
    }
    rows_def = [
        ("A", "滑块—弹簧模型", "q_demo03 · 错因 漏判摩擦"),
        ("B", "碰撞后共速的动能损失", "q_demo08 · 错因 动能方向"),
        ("C", "板块模型中的相对位移", "q_demo09 · 错因 相对位移"),
    ]
    mx = (
        '<div class="mh"></div>'
        '<div class="mh"><b>一阶</b>原题重现</div><div class="mh"><b>二阶</b>改题试炼</div>'
        '<div class="mh"><b>三阶</b>同类挑战</div><div class="mh"><b>四阶</b>强基·清北参考</div>'
    )
    for key, name, sub in rows_def:
        mx += f'<div class="rh"><b>{name}</b><span>{sub}</span></div>' + "".join(cells[f"{key}{i}"] for i in (1, 2, 3, 4))
    right = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>四阶重做矩阵 · 3 道错题 × 4 阶</h4><span class="more">单格展开抽屉 · 单击任意格</span></div>
  <div class="note-line info" style="font-size:11px;line-height:1.55;padding:5px 9px">四阶生成与五项校验（答案验算 / 唯一性 / LaTeX 编译 / 去重 / 超纲）在客户端本地生成与预检 · <b>概念扩展</b>（服务端未实现）；矩阵为自编演示数据，勾选只表示「排入本卷」，不改变题目审核状态。</div>
  <div class="mx" style="margin-top:8px">{mx}</div>
  <div class="row between" style="gap:8px;margin-top:8px;padding:6px 10px;border:1px solid var(--line);border-radius:10px;background:rgba(9,17,42,.5)">
    <span class="row" style="gap:7px"><span class="pill gold">已选 5 格</span><span class="sub" style="font-size:11.5px">覆盖 2 道错题 · 预计 31 分 · 每格 1 题</span></span>
    <span class="row" style="gap:6px"><span class="btn xs btn-ghost">清空选择</span><span class="btn xs btn-ghost">批量重试失败格</span><span class="btn xs btn-off">生成所选 · 概念扩展</span><span class="btn xs btn-off">加入本卷 · 需先入库</span></span>
  </div>
  <div class="why">勾选框：<span class="tag gold" style="font-size:9.5px">✓ 已选</span> 可选且已选；<span class="tag plain" style="font-size:9.5px">□ 可选</span> 可选未选；<span class="tag bad" style="font-size:9.5px">× 不可勾选</span> 校验未过（写明哪一项未过）；生成中 / 未生成不可选。失败格给单格「重试」，不提供整格假进度。</div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:382px minmax(0,1fr);gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")
    return head + tb + content


def d17():
    return d_win("卷轴工坊", "卷轴工坊", _d17_inner(),
                 ["本地档案 · 已连接服务端", "选题单 sheet_demo01 · 8 题 · 46 分 · 35 分钟（draft）", "矩阵 3 栈 × 4 阶 · 已选 5 格 · 校验未过 2 格 · 失败 1 格", "四阶生成与校验五项：概念扩展（本地生成 / 预检）"])


def d17_drawer():
    overlay = '''
<div class="scrimd"></div>
<div class="drawer-d">
  <div class="dh">
    <div class="row between"><span class="k">单格展开 · 二阶 改题试炼</span><span class="btn xs btn-ghost">关闭 · Esc</span></div>
    <h4 class="serif" style="font-size:17px;margin-top:5px">滑块—弹簧模型 <span class="dim" style="font-size:11.5px;font-family:var(--mono);font-weight:400">q_demo03 → 改题</span></h4>
    <div class="row wrap" style="gap:5px;margin-top:6px"><span class="pill ok">已生成</span><span class="pill violet">AI 生成</span><span class="pill plain">难度 中档</span><span class="pill plain">本地生成 12-31 22:36</span><span class="pill gold">已选入本卷</span></div>
  </div>
  <div class="db">
    <div class="card s" style="padding:8px 10px">
      <div class="row between"><span class="k">校验五项 · 本地预检（概念扩展）</span><span class="pill ok">5 / 5 通过</span></div>
      <div class="row wrap" style="gap:5px;margin-top:5px"><span class="tag ok">答案验算 ✓</span><span class="tag ok">唯一性 ✓</span><span class="tag ok">LaTeX 编译 ✓</span><span class="tag ok">去重 ✓</span><span class="tag ok">超纲检查 ✓</span></div>
      <div class="sub" style="margin-top:6px;font-size:11.5px;line-height:1.65">答案验算：独立数值复核 v = 1.5 m/s、E_p = 4.5 J；唯一性：四个选项互不等价；LaTeX 编译通过；去重：内容哈希前 8 位 3c91b7d2 未撞库；超纲：动量守恒 / 机械能守恒均在本章教学路径内。</div>
    </div>
    <div class="card s" style="padding:8px 10px">
      <span class="k">改动说明</span>
      <p class="t135" style="margin:3px 0 0;font-size:12.5px;line-height:1.65">在原题「滑块 A 与弹簧相连、B 静止」的基础上，将 B 的质量由 1 kg 改为 2 kg；设问由「求最大弹性势能」改为「求共同速度与最大弹性势能」。情境、图示类型与设问方式均在原题范围内，属「改题」档。</p>
    </div>
    <div class="card s" style="padding:8px 10px">
      <span class="k">题目草案（AI 生成 · 未经审核）</span>
      <p class="t135" style="margin:3px 0 0;font-size:12.5px;line-height:1.65">滑块 A（m₁ = 2 kg）以 v₀ = 3 m/s 向右运动，与静止的滑块 B（m₂ = 2 kg）通过轻弹簧相连。求弹簧压缩到最短时两滑块的共同速度大小与弹簧的最大弹性势能。（自编示例）</p>
      <p class="mono" style="margin:5px 0 0;font-size:11.5px;color:var(--ink-2)">答案：v = 1.5 m/s；E_p = 4.5 J　·　来源：q_demo03 · variation_type = modified</p>
    </div>
    <div class="card s" style="padding:8px 10px">
      <div class="row between"><span class="k">来源与留痕</span><span class="sub" style="font-size:11px">本地生成 · 未入库</span></div>
      <div class="kv tight" style="margin-top:3px"><span class="k2">父题</span><span class="v2">q_demo03 · 滑块—弹簧模型（一阶原题重现）</span></div>
      <div class="kv tight"><span class="k2">生成方式</span><span class="v2">本地 AI 草稿 → 五项预检；通过后由人工勾选才排入本卷</span></div>
      <div class="kv tight"><span class="k2">审核状态</span><span class="v2">未入库 · 未进入把关台；勾选不等于发布，AI 生成题入总库须人工审核</span></div>
      <div class="kv tight"><span class="k2">失败重试</span><span class="v2">单格「重试」只重跑本格；不重跑整行 / 整表</span></div>
    </div>
    <div class="note-line info" style="font-size:11px;line-height:1.6;padding:6px 9px">四阶生成与校验五项为概念扩展（服务端未实现）；接入后此处显示服务端返回的真实校验记录与题号引用。</div>
  </div>
  <div class="df">
    <span class="btn sm btn-ghost">重试本格 · 概念扩展</span>
    <span class="btn sm btn-ghost">丢弃本格</span>
    <span class="btn sm btn-primary" style="margin-left:auto">已勾选 · 取消选择</span>
  </div>
</div>'''
    return d_win("卷轴工坊", "卷轴工坊", _d17_inner(),
                 ["本地档案 · 已连接服务端", "单格抽屉：滑块—弹簧模型 · 二阶改题试炼 · 已生成 5/5", "本地预检结果：v=1.5 m/s、E_p=4.5 J；父题 q_demo03", "AI 生成 · 未入库 · 勾选仅排入本卷"],
                 overlay=overlay)


# ================================================================== 页面清单（P2：2 代表态 + 1 关键状态）
PAGES = [
    dict(key="d13", num="D-13", title="万卷库 · 题型卡", sub="表格（6 张 · 掌握度 / 状态点）+ 详情七段 + 加入选题单", level="P2", primary=True,
         fn=d13, desc="左：题型卡表格（题型名 / 知识点 / 思考方式 / 难度 / 考频 / 掌握度 / 状态点；6 张含草稿 1、待审 1）+ 按思考方式聚类（双索引另一维）+ 空结果口径；右：详情七段（基本信息 / 题眼信号 / 相似点 / 做题流程 / 易错与规范 / 典型例题与变式 / 我的关联）+ AI 归纳依据 + 新建 / 编辑 / 加入选题单。"),
    dict(key="d17", num="D-17", title="卷轴工坊 · 选题单与四阶矩阵", sub="选题单清单（8 题 · 46 分 · 版式参数）+ 四阶矩阵（3 错题 × 4 阶）+ 批量条 + A4 占位", level="P2", primary=True,
         fn=d17, desc="左：选题单 8 行（拖拽手柄 / 题型 / 分值 / 难度，选中第 4 题原错题）+ 版式参数占位 + A4 预览占位；右：四阶矩阵 12 格（沿用原题 / 已生成 / 校验未过 2 格 / 生成失败可单格重试 / 生成中 / 未生成），每格含状态、改动说明、五项校验 mini 标与勾选框（校验未过禁用并写原因）+ 批量条（已选 5 格）。"),
    dict(key="d17-drawer", num="D-17", title="卷轴工坊 · 选题单与四阶矩阵", sub="单格展开抽屉（二阶改题 · 五项校验 5/5 · 题目草案与留痕）", level="P2", primary=False,
         fn=d17_drawer, desc="关键状态：右侧 470px 抽屉展开「滑块—弹簧模型 · 二阶改题」——生成状态、五项校验逐条结果、改动说明、AI 生成题目草案与答案、来源与留痕（未入库、勾选只排入本卷）、重试本格 / 丢弃 / 取消选择。"),
]
