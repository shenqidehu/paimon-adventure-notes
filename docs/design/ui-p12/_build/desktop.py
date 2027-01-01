# -*- coding: utf-8 -*-
"""电脑端 P1 效果图（D-09～D-12、D-14～D-16、D-18）与 3 个关键状态。全部演示内容自编虚构。"""
from ui import (d_win, d_head, d_toolbar, d_pad, tag, pill, btn, checks5, STAR4, SPARK_SVG, col)


def _kv(k, v, minw=58, mono=False):
    cls = ' class="mono"' if mono else ""
    return f'<div class="kv tight"><span class="k2" style="min-width:{minw}px">{k}</span><span class="v2"{cls}>{v}</span></div>'


def _meta(inner, pad="6px 0"):
    return f'<div class="row2" style="padding:{pad}">{inner}</div>'


# ================================================================== D-09 出处簿 / 出处签（P1）
def d09():
    head = d_head(
        "数据处理 / 出处簿 /", "出处簿 · 出处签",
        tools=('<span class="inp sm" style="width:178px;color:var(--dim)">搜索名称 / ID / 定位</span>'
               '<span class="pill plain">12 条 · 自编示例</span>'
               '<span class="btn sm btn-ghost">＋ 新建出处</span>'),
    )
    tb = d_toolbar(
        '<span class="k">等级</span><span class="pill gold">全部 12</span><span class="pill plain">A · 4</span><span class="pill plain">B · 5</span><span class="pill plain">C · 3</span>'
        '<span style="width:8px"></span><span class="k">来源类型</span>'
        '<span class="pill plain">课标</span><span class="pill plain">教材</span><span class="pill plain">教辅</span><span class="pill plain">高考真题</span>'
        '<span class="pill plain">用户上传</span><span class="pill plain">网络</span><span class="pill plain">自建</span><span class="pill plain">AI 生成</span>'
        '<span class="dim t12" style="margin-left:auto">8 类来源 · 等级 A / B / C · 定位六子字段</span>'
    )
    list_rows = [
        ("ok", "A", "自编课程标准摘录（虚构）", "curriculum_standard · 课标 · 页码 18", "已通过", "个人库"),
        ("warn", "B", "自编教材 · 物理 选择性必修第一册", "textbook · 教材 · 章节 第一章 / 第 3 节", "待审", "个人库"),
        ("ok", "B", "自编教辅 · 动量专题", "study_guide · 教辅 · 页码 36 / 题号 例 4", "已通过", "总库 · 可公开"),
        ("dim", "C", "自编科普页「动量守恒」", "web · 网络 · 章节 三、碰撞 / 备注 仅作线索", "草稿", "仅本地"),
        ("ok", "A", "自编模拟卷 · 第 4 题", "gaokao_real · 高考真题（自编）· 题号 4", "已通过", "总库 · 可公开"),
        ("ok", "—", "动量守恒推导手记（阿星）", "self_authored · 自建 · 备注 个人推导", "已通过", "个人库"),
        ("dim", "—", "问派蒙变式草稿（自编示例）", "ai_generated · AI 生成 · 备注 待人工核验", "草稿", "仅本地"),
    ]
    rows_html = ""
    for i, (dot, lvl, name, meta, st, scope) in enumerate(list_rows):
        selected = i == 1
        sel_style = ("padding:5px 8px;margin:0 -8px;border-radius:8px;background:rgba(255,217,138,.06);"
                     "box-shadow:inset 0 0 0 1px rgba(255,217,138,.45);") if selected else "padding:5px 0;"
        lvl_cls = "ok" if lvl == "A" else ("sky" if lvl == "B" else "plain")
        rows_html += (
            f'<div class="row2" style="{sel_style}"><span class="tag {lvl_cls}" style="min-width:30px;justify-content:center">{lvl} 级</span>'
            f'<div class="tx"><div class="t1" style="font-size:12.5px">{name}</div><div class="t2" style="font-size:11px">{meta}</div>'
            f'<div class="row wrap" style="gap:4px;margin-top:2px"><span class="pill {st if st != "待审" else "plain"}" style="font-size:9.5px;padding:0 6px">{st}</span><span class="sub" style="font-size:10.5px">{scope}</span></div></div>'
            f'</div>'
        )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>出处列表</h4><span class="more">按更新时间 · 12 条</span></div>
  <div class="lst">{rows_html}</div>
</div>
<div class="panel m" style="padding:10px 12px;margin-top:10px">
  <div class="section-h"><h4>等级与使用范围</h4><span class="more">许可规则</span></div>
  <div class="row wrap" style="gap:5px;margin-bottom:6px"><span class="pill ok">A 级 · 权威来源</span><span class="pill sky">B 级 · 正规教育 / 出版资源</span><span class="pill plain">C 级 · 一般网络内容</span></div>
  <div class="sub" style="line-height:1.6">A / B 级逐条验算；C 级仅作线索，须交叉验证或独立验算。用户上传 / 网络来源只留个人库或仅本地，不进总库。</div>
  <div class="why">global 仅接受 A / B 级、非用户上传 / 网络、状态已通过；否则 422 USAGE_SCOPE_NOT_ALLOWED。核验记录只追加，不提供编辑 / 删除。</div>
</div>'''
    loc = [
        ("页码", "42"), ("题号", "—"), ("章节", "第一章 动量"),
        ("小节", "第 3 节"), ("条款", "—"), ("备注", "自编示例"),
    ]
    loc_html = "".join(
        f'<div class="card s" style="padding:5px 7px;border-radius:8px"><div class="k" style="font-size:10px;letter-spacing:.04em">{k}</div>'
        f'<div style="font-size:12px;line-height:1.4;color:var(--ink-2);margin-top:2px">{v}</div></div>'
        for k, v in loc
    )
    mid = f'''
<div class="panel m" style="padding:10px 14px">
  <div class="row between" style="align-items:flex-start">
    <div class="row wrap" style="gap:6px"><span class="tag sky" style="font-size:11px">B 级</span><h4 class="serif" style="font-size:17px">自编教材 · 物理 选择性必修第一册</h4><span class="pill plain">待审 · pending_review</span><span class="pill plain">src_demo02</span></div>
    <div class="row" style="gap:6px;flex:0 0 auto"><span class="btn xs btn-ghost">编辑</span><span class="btn xs btn-ghost">删除</span><span class="btn xs btn-goldline">＋ 追加核验记录</span></div>
  </div>
  <div class="row wrap" style="gap:5px;margin-top:6px"><span class="pill plain">source_type textbook（教材）</span><span class="pill plain">版本 自编示例 · 2026 版</span><span class="pill plain">使用范围 personal（个人库）</span><span class="pill plain">录入人 阿星（虚构）</span><span class="pill plain">审核人 —</span></div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="row between"><span class="k">定位 locator · 六个子字段一起画，空值写「—」</span><span class="sub">不允许只画一半</span></div>
  <div style="display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px;margin-top:6px">{loc_html}</div>
  <div class="hr" style="margin:8px 0"></div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:3px 16px">
    {_kv("来源名称", "自编教材 · 物理 选择性必修第一册（虚构）", 58)}
    {_kv("来源类型", "textbook · 教材", 58)}
    {_kv("URL", "—（纸质来源，无 URL）", 58)}
    {_kv("retrieved_at", "—（非网络获取）", 58)}
    {_kv("entered_by", "阿星（虚构）· usr_demo01", 58)}
    {_kv("reviewed_by", "—（未审核）", 58)}
    {_kv("license_note", "自编示例，仅用于版式演示", 58)}
    {_kv("status", "待审 pending_review（只读）", 58)}
  </div>
  <div class="card s" style="margin-top:7px;padding:7px 10px">
    <div class="row between"><span class="k">使用范围 usage_scope</span><span class="sub">按服务端许可规则校验</span></div>
    <div class="row wrap" style="gap:6px;margin-top:5px">
      <span class="pill plain">仅本地 local_only</span><span class="pill gold">个人库 personal · 当前</span>
      <span class="pill plain" style="opacity:.5;border-style:dashed">总库（可公开）global · 置灰</span>
    </div>
    <div class="why" style="margin-top:4px">「总库（可公开）」置灰：当前状态「待审」，不满足「已通过」→ <b style="color:var(--warn)">USAGE_SCOPE_NOT_ALLOWED（422）</b>。global 仅接受 A / B 级、非用户上传 / 网络、状态已通过的来源。</div>
  </div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="row between"><span class="k">核验记录 · 只读（只能追加）</span><span class="sub">2 条 · 写错追加一条更正记录</span></div>
  <div class="tl" style="margin-top:4px">
    <div class="ev cur" style="padding:3px 0"><div class="t">独立验算 · 小光（虚构）· 结果：通过</div><div class="m">2026-12-30 21:14 · 独立推导 m₁v₁+m₂v₂=m₁v₁′+m₂v₂′，与摘录一致</div></div>
    <div class="ev" style="padding:3px 0"><div class="t">教材对照 · 阿星（虚构）· 结果：通过</div><div class="m">2026-12-30 21:20 · 章节 / 小节定位与摘录一致（自编示例）</div></div>
  </div>
  <div class="card s" style="margin-top:6px;padding:7px 10px">
    <div class="row" style="gap:6px"><span class="tag sky" style="flex:0 0 auto">追加核验记录</span><span class="inp sm" style="width:118px;white-space:nowrap;display:inline-block">方式 独立验算 ▾</span><span class="inp sm" style="width:92px;white-space:nowrap;display:inline-block">结果 通过 ▾</span><span class="inp sm grow" style="color:var(--dim)">备注：写清依据与范围</span><span class="btn xs btn-primary">追加</span></div>
    <div class="why">POST /sources/{{source_id}}/verifications · 追加方式 / 结果 / 备注 / 核验人 / 时间；不提供核验记录的编辑、删除。SOURCE_NOT_FOUND 404 · EMPTY_UPDATE 400 · USAGE_SCOPE_NOT_ALLOWED 422。</div>
  </div>
</div>'''
    right = '''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>出处签小组件</h4><span class="more">三处复用 · 同一份数据</span></div>
  <div class="k" style="margin-top:2px">① 列表项右侧（紧凑）</div>
  <div class="card s" style="padding:6px 8px;margin-top:4px"><div class="row" style="gap:5px"><span class="tag ok">A 级</span><span style="font-size:12px;color:var(--ink-2);flex:1 1 auto;min-width:0">课标摘录 · 页码 18 / 一</span><span class="dim" style="font-size:10.5px">已核验</span></div></div>
  <div class="k" style="margin-top:8px">② 决定面板顶部</div>
  <div class="card s" style="padding:6px 8px;margin-top:4px"><div class="row wrap" style="gap:4px 8px"><span class="tag ok">A 级</span><span style="font-size:11.5px;color:var(--ink-2)">自编示例 · 已核验</span><span class="dim" style="font-size:10.5px">locator：页码 18 / 章节 一 / 备注 自编摘录</span></div></div>
  <div class="k" style="margin-top:8px">③ 录入工位中栏</div>
  <div class="card s" style="padding:6px 8px;margin-top:4px"><div class="row between"><span class="row" style="gap:5px"><span class="tag ok">A 级</span><span style="font-size:11.5px;color:var(--ink-2)">自编示例 · 定位 6 项</span></span><span class="btn xs btn-ghost">查看详情</span></div></div>
  <div class="hr" style="margin:9px 0"></div>
  <div class="k">AI 生成内容固定标注</div>
  <div class="row wrap" style="gap:5px;margin-top:4px"><span class="pill violet">AI 生成</span><span class="sub">依据：出处签 A 级 · 自编示例 / 或写「推断」</span></div>
  <p class="sub" style="margin:5px 0 0;line-height:1.6">AI 生成题、AI 归纳的题型卡条目、AI 起草的解析都必须带此标；人工复核后仍保留标。</p>
  <div class="hr" style="margin:9px 0"></div>
  <div class="k">用户上传素材（个人信息打码）</div>
  <div class="photo" style="height:46px;margin-top:5px;background:#dfe6f5">
    <div class="ink" style="left:10px;top:10px;width:96px;height:6px;opacity:.55"></div>
    <div class="ink" style="left:10px;top:24px;width:140px;height:6px;opacity:.45"></div>
    <span class="mask" style="position:absolute;left:118px;top:7px;background:rgba(9,17,42,.72);color:#dbe6ff">姓名 ［已打码］</span>
    <span class="mask" style="position:absolute;left:118px;top:23px;background:rgba(9,17,42,.72);color:#dbe6ff">班级 ［已打码］</span>
  </div>
  <div class="why" style="margin-top:5px">用户上传素材：打码块 +「录入时已切掉」；不提供「显示原文」开关（固定文案，不随权限放开）。</div>
  <div class="hr" style="margin:9px 0"></div>
  <div class="row wrap" style="gap:5px"><span class="pill plain">source_type 8 类</span><span class="pill plain">level A / B / C</span><span class="pill plain">verification 5 法</span><span class="pill plain">scope 3 值</span></div>
</div>'''
    content = d_pad(
        f'<div style="display:grid;grid-template-columns:318px minmax(0,1fr) 284px;gap:12px;align-items:start">{col(left)}{col(mid)}{col(right)}</div>',
        "padding-top:6px",
    )
    return d_win("出处簿", "出处簿", head + tb + content,
                 ["本地档案 · 已连接服务端", "当前出处 src_demo02 · 待审", "使用范围 个人库 · 总库置灰（状态非通过）", "核验记录只追加，不提供编辑 / 删除"])


# ================================================================== D-10 教学路径配置（P1）
def _seg3(table, active):
    cells = "".join(
        f'<span class="{"on" if a == active else ""}" style="padding:2px 7px;font-size:11px">{t}</span>' for a, t in (("normal", "normal 在学"), ("skip", "skip 跳过"), ("pending", "pending 待补"))
    )
    return f'<span class="seg" style="padding:2px">{cells}</span>'


def _rule_row(rid, scope, active, note="", warn=""):
    warn_html = f'<div class="why" style="padding:0 0 5px 48px;margin-top:0">⚠ 与上一条同册次，后者生效：<b style="color:var(--warn)">{warn}</b></div>' if warn else ""
    note_html = f'<div class="why" style="padding:0 0 4px 48px;margin-top:0">{note}</div>' if note else ""
    return (
        f'<div class="row" style="gap:6px;padding:6px 0 2px;border-bottom:1px solid var(--line)">'
        f'<span class="dim mono" style="width:14px;font-size:11px">⋮⋮</span><span class="sub mono" style="width:20px">{rid}</span>'
        f'<span class="inp sm" style="width:176px;white-space:nowrap;display:inline-flex;justify-content:space-between;align-items:center">{scope}<span class="dim">▾</span></span>'
        f'{_seg3("rule", active)}<span class="grow"></span>'
        f'<span class="btn xs btn-ghost">移除</span></div>' + note_html + warn_html
    )


def _node_row(nid, name, active, note):
    return (
        f'<div style="padding:6px 0 0;border-bottom:1px solid var(--line)">'
        f'<div class="row" style="gap:6px"><span class="dim mono" style="width:14px;font-size:11px">⋮⋮</span><span class="sub mono" style="width:20px">{nid}</span>'
        f'<span class="inp sm" style="width:176px;white-space:nowrap;display:inline-flex;justify-content:space-between;align-items:center">{name}<span class="dim">▾</span></span>'
        f'{_seg3("node", active)}<span class="pill sky">优先</span><span class="grow"></span><span class="btn xs btn-ghost">移除</span></div>'
        f'<div class="why" style="padding:0 0 4px 48px;margin-top:0">{note}</div></div>'
    )


def d10():
    head = d_head(
        "数据处理 / 教学路径配置 /", "教学路径配置",
        extra='<span class="pill plain">物理 · 一阶段样板</span>',
        tools=('<span class="pill ok">草稿已保存 · v3</span><span class="btn sm btn-ghost">新建配置</span><span class="btn sm btn-ghost">删除配置</span>'),
    )
    tb = d_toolbar(
        '<span class="k">配置</span><span class="pill gold">物理 · 必修三 / 选必一 · v3</span><span class="pill plain">数学 · 平面向量 · v1</span>'
        '<span class="dim t12" style="margin-left:auto">顺序：先册次规则（后出现覆盖先出现）→ 节点覆盖（优先）</span>'
    )
    rules = (
        _rule_row("R1", "选必一 · 一阶段样板", "normal", "一阶段：已学 + 在学")
        + _rule_row("R2", "必修三", "skip", "学校跳过；前置待补")
        + _rule_row("R3", "必修三", "skip", "重复规则", warn="本条覆盖 R2（同为 skip，结果不变）")
        + _rule_row("R4", "选必二", "pending", "需先补修必修三")
    )
    nodes = (
        _node_row("N1", "带电粒子电场加速", "normal", "覆盖 必修三 skip → normal（先补）")
        + _node_row("N2", "反冲", "pending", "覆盖 选必一 normal → pending（拓展）")
        + _node_row("N3", "单摆", "skip", "覆盖 选必一 normal → skip（实验不作要求）")
    )
    left = f'''
<div class="panel m" style="padding:10px 14px">
  <div class="section-h"><h4>册次规则 · book rule</h4><span class="more">4 条 · 后出现覆盖先出现</span></div>
  {rules}
  <div class="row" style="gap:6px;margin-top:7px"><span class="btn xs btn-ghost">＋ 添加册次规则</span><span class="sub" style="font-size:11px">同 subject + stage 范围内比对；行内警告即时提示</span></div>
</div>
<div class="panel m" style="padding:10px 14px;margin-top:10px">
  <div class="section-h"><h4>节点覆盖 · node override</h4><span class="more">3 条 · 优先于册次规则</span></div>
  {nodes}
  <div class="row" style="gap:6px;margin-top:7px"><span class="btn xs btn-ghost">＋ 添加节点覆盖</span><span class="pill sky">优先</span><span class="sub" style="font-size:11px">先算册次规则，再用节点覆盖改写单个节点</span></div>
</div>'''
    prev_rows = [
        ("动量定理", "pending", "normal", True, "册次规则 R1"),
        ("碰撞", "normal", "normal", False, "册次规则 R1"),
        ("反冲", "normal", "pending", True, "节点覆盖 N2（优先）"),
        ("带电粒子在电场中的加速", "skip", "normal", True, "节点覆盖 N1（优先）"),
        ("单摆", "skip", "skip", False, "节点覆盖 N3（优先）"),
        ("弹簧振子", "normal", "normal", False, "册次规则 R1"),
    ]

    def path_chip(state):
        if state == "normal":
            return '<span class="st" style="font-size:11.5px"><span class="dot sky"></span>normal 在学</span>'
        if state == "skip":
            return '<span class="st" style="font-size:11.5px"><span class="dot warn"></span>skip 跳过</span>'
        return '<span class="st" style="font-size:11.5px;opacity:.78"><span class="dot ring"></span>pending 待补</span>'

    trs = "".join(
        f'<tr><td style="font-size:12px">{n}</td><td>{path_chip(a)}</td><td>{path_chip(b)} <span class="tag {"gold" if ch else "plain"}" style="margin-left:4px">{("变更" if ch else "不变")}</span></td><td class="dim" style="font-size:11px">{why}</td></tr>'
        for n, a, b, ch, why in prev_rows
    )
    right = f'''
<div class="panel m" style="padding:10px 14px">
  <div class="section-h"><h4>本地预览</h4><span class="more">POST /teaching-paths/{{id}}/apply-preview · 只读</span></div>
  <div class="note-line info" style="font-size:11.5px;line-height:1.55;padding:5px 9px">本地计算，以应用结果为准。先在本地按同样口径推演，再点「应用（写库）」。</div>
  <div class="row wrap" style="gap:6px;margin-top:7px">
    <span class="pill gold">将变更 3 个节点</span><span class="pill plain">不变 3 个</span><span class="pill plain">skip 跳过</span><span class="pill plain">pending 待补</span>
    <span class="sub" style="margin-left:auto;font-size:11px">预览 6 个节点 · 自编示例</span>
  </div>
  <div class="tbl-wrap" style="margin-top:6px">
    <table class="tbl">
      <thead><tr><th style="width:31%">节点</th><th style="width:17%">现路径</th><th style="width:29%">预览结果</th><th>依据</th></tr></thead>
      <tbody>{trs}</tbody>
    </table>
  </div>
  <div class="row wrap" style="gap:5px 14px;margin-top:6px;font-size:11px;color:var(--muted)">
    <span class="st" style="font-size:11px"><span class="dot sky"></span>normal · 实线星点</span>
    <span class="st" style="font-size:11px"><span class="dot warn"></span>skip · 断续线 + 标记</span>
    <span class="st" style="font-size:11px"><span class="dot ring"></span>pending · 半透明 +「需先补修」</span>
    <span style="margin-left:auto">应用后以服务端返回的 nodes[] 重画差异</span>
  </div>
</div>
<div class="panel m" style="padding:10px 14px;margin-top:10px">
  <div class="section-h"><h4>apply 结果</h4><span class="more">POST /teaching-paths/{{id}}/apply · 单事务 · 写审计</span></div>
  <div class="row wrap" style="gap:6px;margin-bottom:5px">
    <span class="pill ok">applied 3</span><span class="pill plain">unchanged 3</span>
    <span class="sub" style="margin-left:auto;font-size:11px">最近一次：2026-12-30 21:40 · 小光（虚构）</span>
  </div>
  <div class="lst">
    <div class="row2" style="padding:4px 0"><span class="mono dim" style="width:120px;font-size:11px">kn_demo02</span><div class="tx"><div class="t1" style="font-size:12.5px">动量定理　<span class="sub" style="font-size:11.5px">pending → normal</span></div></div><span class="tag ok">applied</span></div>
    <div class="row2" style="padding:4px 0"><span class="mono dim" style="width:120px;font-size:11px">kn_demo05</span><div class="tx"><div class="t1" style="font-size:12.5px">反冲　<span class="sub" style="font-size:11.5px">normal → pending</span></div></div><span class="tag ok">applied</span></div>
    <div class="row2" style="padding:4px 0"><span class="mono dim" style="width:120px;font-size:11px">kn_demo06</span><div class="tx"><div class="t1" style="font-size:12.5px">带电粒子在电场中的加速　<span class="sub" style="font-size:11.5px">skip → normal</span></div></div><span class="tag ok">applied</span></div>
  </div>
  <div class="note-line ok" style="margin-top:6px;font-size:11.5px;line-height:1.55;padding:5px 9px">第二次点「应用」：无需变更（幂等）· <b class="mono">applied=0</b> · 不报失败；只更新有变化的节点，审计 action=apply_teaching_path。</div>
  <div class="row" style="gap:6px;margin-top:8px"><span class="sub grow" style="font-size:11px">实际应用后，再用服务端返回的 nodes[] 重画一遍，让差异可见。</span><span class="btn sm btn-ghost">重新本地预览</span><span class="btn sm btn-primary">应用（写库）</span></div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:minmax(0,1.04fr) minmax(0,.96fr);gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")
    return d_win("教学路径配置", "教学路径配置", head + tb + content,
                 ["本地档案 · 已连接服务端", "配置 物理 · v3（草稿）", "本地预览：将变更 3 / 不变 3 · 上次 applied 3 · 幂等 applied=0", "预览接口 apply-preview 已实现"])


# ================================================================== D-11 知识库管理（P1）
_NODES = [
    ("kn_demo01", "第一章 动量守恒定律", "章", "normal", "已通过", "v2"),
    ("kn_demo02", "动量定理", "节", "normal", "已通过", "v3"),
    ("kn_demo03", "动量守恒", "知识点", "normal", "已通过", "v3"),
    ("kn_demo04", "碰撞", "知识点", "normal", "已通过", "v2"),
    ("kn_demo05", "反冲", "知识点", "normal", "已通过", "v1"),
    ("kn_demo06", "带电粒子在电场中的加速", "知识点", "skip", "已通过", "v2"),
    ("kn_demo07", "单摆", "知识点", "skip", "已通过", "v1"),
    ("kn_demo08", "机械能守恒", "知识点", "normal", "修改后通过", "v4"),
    ("kn_demo09", "弹簧振子", "知识点", "pending", "待审", "v1"),
]

_NODE_DETAIL = {
    "动量守恒": dict(
        id="kn_demo03", status="已通过", ver="v3", node_type="知识点", subject="物理", stage="高中",
        path="normal", parent="第一章 动量守恒定律", intro="系统不受外力或所受外力之和为零时，总动量保持不变。先选系统，再判受力。",
        relations=[
            ("prerequisite", "动量定理", "动量守恒", "from 是 to 的前置"),
            ("prerequisite", "动量守恒", "碰撞", "from 是 to 的前置"),
            ("prerequisite", "动量守恒", "反冲", "from 是 to 的前置"),
            ("contains", "第一章 动量守恒定律", "动量守恒", "from 包含 to"),
            ("method_related", "动量守恒", "机械能守恒", "方法关联（跨章）"),
        ],
    ),
    "反冲": dict(
        id="kn_demo05", status="已通过", ver="v1", node_type="知识点", subject="物理", stage="高中",
        path="normal", parent="第一章 动量守恒定律", intro="静止的物体在内力作用下分成两部分，两部分运动方向相反。",
        relations=[
            ("prerequisite", "动量守恒", "反冲", "from 是 to 的前置"),
            ("method_related", "反冲", "动量守恒", "方法关联"),
            ("related", "反冲", "火箭反冲模型", "相关（自编示例）"),
        ],
    ),
}


def _d11_page(sel_name, overlay=""):
    sel = _NODE_DETAIL[sel_name]
    head = d_head(
        "后台 / 知识库管理 /", "知识库管理",
        tools=('<span class="pill plain">物理 · 18 节点 · 22 关系</span><span class="btn sm btn-ghost">＋ 新建节点</span><span class="btn sm btn-ghost">＋ 新建关系</span>'),
    )
    tb = d_toolbar(
        '<span class="k">筛选</span><span class="inp sm" style="width:92px;white-space:nowrap">学科 物理 ▾</span><span class="inp sm" style="width:92px;white-space:nowrap">学段 高中 ▾</span>'
        '<span class="inp sm" style="width:108px;white-space:nowrap">类型 全部 ▾</span><span class="inp sm" style="width:128px;white-space:nowrap">教学路径 全部 ▾</span>'
        '<span class="inp sm" style="width:92px;white-space:nowrap">状态 全部 ▾</span><span class="inp sm" style="width:130px;white-space:nowrap">父节点 全部 ▾</span>'
        '<span class="pill plain">☐ 仅根节点</span><span class="dim t12" style="margin-left:auto">游标分页 · 20 / 页</span>'
    )
    path_word = {"normal": ("sky", "在学"), "skip": ("warn", "跳过"), "pending": ("ring", "待补")}
    rows = ""
    for nid, name, typ, path, status, ver in _NODES:
        on = name == sel_name
        tone, word = path_word[path]
        dot_cls = "ring" if tone == "ring" else tone
        rows += (
            f'<tr class="{"on" if on else ""}"><td><div style="font-size:12.5px;line-height:1.45">{name}</div>'
            f'<div class="id" style="font-size:10.5px">{nid} · {typ} · {ver}</div></td>'
            f'<td><span class="st" style="font-size:11px"><span class="dot {dot_cls}"></span>{word}</span></td>'
            f'<td><span class="st" style="font-size:11px"><span class="dot {"ok" if status in ("已通过", "修改后通过") else "warn"}"></span>{status}</span></td></tr>'
        )
    rel_rows = "".join(
        f'<div class="row" style="gap:7px;padding:4px 0;border-bottom:1px solid var(--line)"><span class="tag sky" style="min-width:104px;justify-content:center;font-family:var(--mono);font-size:10px">{t}</span>'
        f'<span style="font-size:12px;color:var(--ink-2);flex:1 1 auto;min-width:0">{a} <span class="dim">→</span> {b}</span>'
        f'<span class="dim" style="font-size:10.5px;white-space:nowrap">{m}</span><span class="btn xs btn-ghost">删除</span></div>'
        for t, a, b, m in sel["relations"]
    )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>节点列表</h4><span class="more">GET /knowledge-nodes · 共 18 条</span></div>
  <div class="tbl-wrap"><table class="tbl xs">
    <thead><tr><th style="width:56%">节点（名称 · ID · 类型 · 版本）</th><th style="width:22%">教学路径</th><th>状态</th></tr></thead>
    <tbody>{rows}</tbody>
  </table></div>
  <div class="row between" style="margin-top:5px"><span class="sub" style="font-size:11px">第 1 页 · 按 updated_at 倒序 · 游标 c_demo_01</span><span class="sub" style="font-size:11px">筛选：物理 / 高中 / 全部</span></div>
  <div class="why">INVALID_FILTER 422（非法枚举 / 仅根与父节点互斥）· KNOWLEDGE_NODE_NOT_FOUND 404。编辑表单不画状态字段；状态只能经把关台流转（PATCH 带 status → 422）。</div>
</div>
<div class="panel m" style="padding:9px 12px;margin-top:9px">
  <div class="section-h"><h4>环检测与级联口径</h4><span class="more">服务端校验</span></div>
  <div class="row wrap" style="gap:4px;margin-bottom:4px"><span class="pill plain" style="font-size:10px;padding:1px 8px">SELF_LOOP_EDGE 422</span><span class="pill plain" style="font-size:10px;padding:1px 8px">SELF_PARENT 422</span><span class="pill plain" style="font-size:10px;padding:1px 8px">PARENT_CYCLE 422</span><span class="pill plain" style="font-size:10px;padding:1px 8px">KNOWLEDGE_EDGE_EXISTS 409</span><span class="pill plain" style="font-size:10px;padding:1px 8px">KNOWLEDGE_NODE_HAS_CHILDREN 409</span></div>
  <div class="sub" style="line-height:1.6">关系 6 类：contains / prerequisite / successor / easily_confused / cross_chapter_same_origin / method_related。<b style="font-weight:600">prerequisite 的 from 是 to 的前置</b>；成环（含自指）整笔回滚。</div>
  <div class="sub" style="line-height:1.6;margin-top:2px">删除：有子节点 → 409，节点、子节点、关系边都保留；无子节点 → 删除成功，相关关系边外键级联删除（确认弹窗先列出）。</div>
</div>'''
    seg = "".join(
        f'<span class="{"on" if a == sel["path"] else ""}" style="padding:2px 10px;font-size:11.5px">{t}</span>'
        for a, t in (("normal", "normal 在学"), ("skip", "skip 跳过"), ("pending", "pending 待补"))
    )
    right = f'''
<div class="panel m" style="padding:10px 14px">
  <div class="row between" style="align-items:flex-start">
    <div class="row wrap" style="gap:6px"><h4 class="serif" style="font-size:18px">{sel_name}</h4><span class="pill ok">{sel["status"]}</span><span class="pill plain">版本 {sel["ver"]}</span><span class="pill plain" style="border-style:dashed">状态只读 · 只能经把关台流转</span></div>
    <div class="row" style="gap:6px;flex:0 0 auto"><span class="btn xs btn-ghost">查看审计</span><span class="btn xs btn-danger">删除节点…</span><span class="btn xs btn-primary">保存修改</span></div>
  </div>
  <div class="why" style="margin-top:3px">编辑表单<b>不画状态字段</b>；PATCH 带 status 一律 422。状态是只读徽标（当前 {sel["status"]}）；修改后需经把关台 submit → decide。</div>
  <div class="hr" style="margin:6px 0"></div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:7px 14px">
    <div class="field"><span class="lb">名称 <span class="need">*</span></span><div class="inp sm">{sel_name}</div></div>
    <div class="field"><span class="lb">节点类型 <span class="need">*</span></span><div class="inp sm" style="display:flex;justify-content:space-between"><span>{sel["node_type"]}</span><span class="dim">▾</span></div></div>
    <div class="field"><span class="lb">学科 / 学段</span><div class="row" style="gap:6px"><div class="inp sm grow" style="display:flex;justify-content:space-between"><span>{sel["subject"]}</span><span class="dim">▾</span></div><div class="inp sm grow" style="display:flex;justify-content:space-between"><span>{sel["stage"]}</span><span class="dim">▾</span></div></div></div>
    <div class="field"><span class="lb">教学路径 <span class="dim">normal / skip / pending</span></span><div><span class="seg" style="padding:2px">{seg}</span></div></div>
    <div class="field" style="grid-column:1 / span 2"><span class="lb">父节点 <span class="dim">（可空；只能选 next 章节 / 知识点）</span></span><div class="inp sm" style="display:flex;justify-content:space-between"><span>{sel["parent"]}</span><span class="dim">▾</span></div></div>
    <div class="field" style="grid-column:1 / span 2"><span class="lb">简介 / 备注 <span class="dim">（description 结构，非总结卡正文）</span></span><div class="inp sm" style="white-space:normal;line-height:1.55;color:var(--ink-2)">{sel["intro"]}</div></div>
  </div>
  <div class="why">知识总结卡正文走 GET /knowledge-nodes/{{id}}/summary-card（已实现）；本页只编辑节点字段。</div>
</div>
<div class="panel m" style="padding:9px 14px;margin-top:9px">
  <div class="section-h" style="margin-bottom:4px"><h4>关系列表 · {len(sel["relations"])} 条</h4><span class="more">GET /knowledge-edges?from_node_id=&amp;to_node_id=</span></div>
  <div>{rel_rows}</div>
  <div class="row" style="gap:6px;margin-top:7px">
    <span class="inp sm" style="width:130px;display:inline-flex;justify-content:space-between"><span>{sel_name}</span><span class="dim">▾</span></span>
    <span class="inp sm" style="width:180px;display:inline-flex;justify-content:space-between"><span>prerequisite 前置</span><span class="dim">▾</span></span>
    <span class="inp sm" style="width:150px;display:inline-flex;justify-content:space-between"><span class="dim">选择目标节点 ▾</span><span class="dim">▾</span></span>
    <span class="btn sm btn-ghost">添加关系</span>
    <span class="sub" style="margin-left:auto;font-size:11px">校验：自指 / 成环 / 重复 / 6 类枚举</span>
  </div>
  <div class="why">prerequisite：from 是 to 的前置；successor 为反向；跨章同源 / 方法关联用淡紫虚线（与星图图例一致）。</div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:438px minmax(0,1fr);gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")
    return head + tb + content, overlay


def d11():
    inner, _ = _d11_page("动量守恒")
    return d_win("知识库管理", "知识库管理", inner,
                 ["本地档案 · 已连接服务端", "已选「动量守恒」kn_demo03 · 已通过 v3", "编辑不含状态字段 · 状态经把关台流转", "关系 5 条 · 子节点 2 个"])


def d11_cascade():
    inner, _ = _d11_page("反冲")
    overlay = '''
<div class="scrimd"></div>
<div class="modal-scrim"><div class="modal">
  <div class="row between"><h4>删除节点「反冲」？</h4><span class="pill danger">不可恢复</span></div>
  <div class="m-sub">DELETE /api/v1/knowledge-nodes/kn_demo05 · 反冲 · 知识点 · 已通过 v1</div>
  <div class="hr" style="margin:9px 0"></div>
  <div class="row wrap" style="gap:6px;align-items:flex-start"><span class="tag ok">可删除</span><span class="t135" style="font-size:12.5px">该节点<b>没有子节点</b>，服务端允许删除；删除时相关关系边由外键 <b class="mono" style="font-size:11.5px">ON DELETE CASCADE</b> 自动删除（不可恢复）。</span></div>
  <div class="card s" style="margin-top:8px;padding:7px 10px">
    <div class="k">将被级联删除的关系边 · 3 条</div>
    <div class="row" style="gap:6px;margin-top:4px;font-size:12px;color:var(--ink-2)"><span class="tag sky" style="font-family:var(--mono);font-size:10px">prerequisite</span>动量守恒 <span class="dim">→</span> 反冲 <span class="dim" style="margin-left:auto">前置</span></div>
    <div class="row" style="gap:6px;margin-top:4px;font-size:12px;color:var(--ink-2)"><span class="tag sky" style="font-family:var(--mono);font-size:10px">method_related</span>反冲 <span class="dim">↔</span> 动量守恒 <span class="dim" style="margin-left:auto">方法关联</span></div>
    <div class="row" style="gap:6px;margin-top:4px;font-size:12px;color:var(--ink-2)"><span class="tag sky" style="font-family:var(--mono);font-size:10px">related</span>反冲 <span class="dim">↔</span> 火箭反冲模型 <span class="dim" style="margin-left:auto">相关</span></div>
  </div>
  <div class="note-line" style="margin-top:8px;font-size:11.5px;line-height:1.6">若节点<b>有子节点</b>：服务端返回 <b class="mono" style="color:var(--warn)">409 KNOWLEDGE_NODE_HAS_CHILDREN</b>，节点与子节点、关系边<b>都不删除</b>；需先迁移或删除子节点（有子节点时删除按钮置灰并写明该原因）。</div>
  <div class="inp sm" style="margin-top:9px;color:var(--dim);display:flex;justify-content:space-between"><span>输入节点名称「反冲」以确认</span><span class="dim">必填</span></div>
  <div class="m-foot"><span class="btn sm btn-ghost">取消</span><span class="btn sm btn-danger">确认删除（级联 3 条关系）</span></div>
</div></div>'''
    return d_win("知识库管理", "知识库管理", inner,
                 ["本地档案 · 已连接服务端", "删除确认：反冲 kn_demo05 · 无子节点 → 可删除", "级联 3 条关系边（外键 ON DELETE CASCADE）", "有子节点时 409 KNOWLEDGE_NODE_HAS_CHILDREN，全部保留"],
                 overlay=overlay)


# ================================================================== D-12 题库管理（P1）
def _d12_inner():
    head = d_head(
        "后台 / 题库管理 /", "题库管理",
        tools='<span class="pill plain">物理 · 12 题 · 自编示例</span><span class="btn sm btn-ghost">导入题目</span><span class="btn sm btn-ghost">＋ 新建题目</span>',
    )
    tb = d_toolbar(
        '<span class="k">筛选</span><span class="inp sm" style="width:86px">学科 物理 ▾</span><span class="inp sm" style="width:92px">题型 全部 ▾</span>'
        '<span class="inp sm" style="width:92px">难度 全部 ▾</span><span class="inp sm" style="width:92px">状态 全部 ▾</span><span class="inp sm" style="width:92px">归属 全部 ▾</span>'
        '<span class="inp sm" style="width:106px">知识点 全部 ▾</span><span class="inp sm" style="width:116px">变式类型 全部 ▾</span>'
        '<span class="dim t12" style="margin-left:auto">游标分页 · 20 / 页</span>'
    )
    rows = [
        ("q_demo01", "光滑水平面上，A 球以 4 m/s 与静止 B 球正碰后共速。求 B 的质量范围。", "选择", "易", "已通过", "—"),
        ("q_demo02", "质量为 1 kg 的小球以 4 m/s 撞墙，反弹 3 m/s。求动量变化量。", "选择", "易", "已通过", "—"),
        ("q_demo03", "滑块 A 与弹簧相连，B 静止。求共同速度与最大弹性势能。", "解答", "中", "已通过", "父题 · 3 子题"),
        ("q_demo04", "两滑块夹弹簧，求弹簧最短时的共同速度与最大弹性势能。", "解答", "中", "已通过", "子 · 同类型题"),
        ("q_demo05", "m₂ 由 1 kg 改为 2 kg，其余不变。求最大弹性势能。", "解答", "中", "已通过", "子 · 改题"),
        ("q_demo06", "反冲：火箭喷气后箭体速度。", "填空", "易", "草稿", "—"),
        ("q_demo07", "变式：弹簧最大弹性势能（拓展设问）。", "解答", "难", "待审", "子 · 拓展"),
    ]
    trs = ""
    for qid, stem, typ, diff, status, var in rows:
        on = qid == "q_demo05"
        var_pill = '<span class="pill plain" style="font-size:9.5px;padding:0 6px">—</span>' if var == "—" else (
            '<span class="pill violet" style="font-size:9.5px;padding:0 6px">AI 生成</span>' if qid == "q_demo05" else f'<span class="pill plain" style="font-size:9.5px;padding:0 6px">{var}</span>')
        status_tone = "ok" if status == "已通过" else ("warn" if status == "待审" else "plain")
        trs += (
            f'<tr class="{"on" if on else ""}"><td><div class="row" style="gap:5px;flex-wrap:nowrap"><span class="id" style="font-size:11px;white-space:nowrap">{qid}</span>{var_pill}</div>'
            f'<div style="font-size:12px;line-height:1.5;color:var(--ink-2);margin-top:2px">{stem}</div></td>'
            f'<td><span class="tag plain" style="font-size:10px">{typ}</span></td><td><span class="tag {"gold" if diff == "中" else ("plain" if diff == "易" else "warn")}" style="font-size:10px">{diff}</span></td>'
            f'<td><span class="st" style="font-size:11px"><span class="dot {status_tone}"></span>{status}</span></td><td class="dim" style="font-size:10.5px;white-space:nowrap">{var}</td></tr>'
        )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>题目列表</h4><span class="more">GET /questions · 筛选 7 个维度</span></div>
  <div class="tbl-wrap"><table class="tbl xs">
    <thead><tr><th style="width:46%">题目（ID + 题干摘要）</th><th style="width:9%">形式</th><th style="width:8%">难度</th><th style="width:14%">状态</th><th>变式 / 归属</th></tr></thead>
    <tbody>{trs}</tbody>
  </table></div>
  <div class="row between" style="margin-top:6px"><span class="sub" style="font-size:11px">共 12 题 · 第 1 页 7 条 · 游标 q_demo07</span><span class="sub" style="font-size:11px">content_hash 由服务端计算 · 客户端只读</span></div>
</div>
<div class="panel m" style="padding:10px 12px;margin-top:10px">
  <div class="section-h"><h4>严格子模型与错误码</h4><span class="more">界面把错误码翻成中文</span></div>
  <div class="row wrap" style="gap:5px;margin-bottom:5px"><span class="pill plain">QUESTION_NOT_FOUND 404</span><span class="pill plain">QUESTION_DUPLICATE 409</span><span class="pill plain">QUESTION_HAS_VARIANTS 409</span><span class="pill plain">SELF_VARIATION 422</span><span class="pill plain">VARIATION_CYCLE 422</span><span class="pill plain">INVALID_VARIATION 422</span><span class="pill plain">EMPTY_UPDATE 400</span></div>
  <div class="sub" style="line-height:1.6"><b style="font-weight:600">严格子模型</b>：显式提供 stem / analysis / rubric / variation / ai_info 时，required 子字段必须齐全（缺一 422）；<b style="font-weight:600">省略整个对象</b>才用默认工厂。</div>
  <div class="sub" style="line-height:1.6;margin-top:2px"><b style="font-weight:600">变式约束</b>：SELF_VARIATION 422（以自己为父题）；VARIATION_CYCLE 422（多级成环）；QUESTION_HAS_VARIANTS 409（有子题不可删）。</div>
</div>'''
    right = f'''
<div class="panel m" style="padding:10px 14px">
  <div class="row between" style="align-items:flex-start">
    <div class="row wrap" style="gap:6px"><h4 class="serif" style="font-size:18px">q_demo05</h4><span class="pill violet">AI 生成</span><span class="pill ok">已通过</span><span class="pill plain">变式子题 · 改题</span><span class="pill plain">归属 personal · 阿星（虚构）</span></div>
    <div class="row" style="gap:6px;flex:0 0 auto"><span class="btn xs btn-ghost">查看审计</span><span class="btn xs btn-ghost">删除</span><span class="btn xs btn-primary">保存修改</span></div>
  </div>
  <div class="hr" style="margin:6px 0"></div>
  <div style="display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,.9fr);gap:12px">
    <div style="display:flex;flex-direction:column;gap:5px">
      <div class="field"><span class="lb">题干 stem.text <span class="need">*</span><span class="dim">（严格子模型：显式给 stem 时 text / latex / figure_refs 必填）</span></span><div class="inp sm" style="white-space:normal;line-height:1.6;color:var(--ink-2)">滑块 A（m₁ = 2 kg）以 v₀ = 3 m/s 向右运动，与静止的滑块 B（m₂ = 2 kg）通过轻弹簧相连。求弹簧压缩到最短时两滑块的共同速度大小与弹簧的最大弹性势能。（自编示例）</div></div>
      <div class="row wrap" style="gap:5px"><span class="chip" style="font-size:10.5px;padding:1px 8px">stem.latex: m₁ = 2 kg, v₀ = 3 m/s</span><span class="chip" style="font-size:10.5px;padding:1px 8px">figure_refs: —</span><span class="chip" style="font-size:10.5px;padding:1px 8px">题型：解答题</span><span class="chip" style="font-size:10.5px;padding:1px 8px">难度：中</span></div>
      <div class="field"><span class="lb">答案 answer <span class="need">*</span></span><div class="inp sm" style="color:var(--ink)">（1）v = 1.5 m/s　（2）E_p = 4.5 J</div></div>
      <div class="field"><span class="lb">解析 analysis.steps <span class="dim">（可选；显式给出时步骤子字段齐全）</span></span><div class="inp sm" style="white-space:normal;line-height:1.6;color:var(--ink-2)">水平方向系统不受外力，动量守恒：m₁v₀ = (m₁+m₂)v → v = 1.5 m/s；弹簧最短时两滑块共速。由能量守恒：E_p = ½m₁v₀² − ½(m₁+m₂)v² = 9 − 4.5 = 4.5 J。</div></div>
      <div class="row wrap" style="gap:5px"><span class="chip" style="font-size:10.5px;padding:1px 8px">知识点：动量守恒</span><span class="chip" style="font-size:10.5px;padding:1px 8px">机械能守恒</span><span class="chip" style="font-size:10.5px;padding:1px 8px">思考方式：守恒思想</span><span class="chip" style="font-size:10.5px;padding:1px 8px">出处签：自编示例 A 级</span></div>
      <div class="row wrap" style="gap:5px"><span class="chip" style="font-size:10.5px;padding:1px 8px">content_hash sha256:9f3a…c21e</span><span class="chip" style="font-size:10.5px;padding:1px 8px">版本 v1</span><span class="chip" style="font-size:10.5px;padding:1px 8px">AI 信息：generated=true · human_reviewed=true</span></div>
      <div class="note-line info" style="font-size:11px;line-height:1.55;padding:5px 8px">AI 生成题显著标注「AI 生成」并展示依据（父题 q_demo03）；人工复核后方可进入「已通过」。AI 只写个人库，不自动进入总库或主库。</div>
    </div>
    <div style="display:flex;flex-direction:column;gap:5px">
      <div class="card s" style="padding:6px 9px">
        <div class="row between"><span class="k">变式 variation</span><span class="pill violet">改题 · 子题</span></div>
        <div class="row wrap" style="gap:4px;align-items:center;margin-top:4px;font-size:12px;color:var(--ink-2)">
          <span class="tag sky" style="font-family:var(--mono);font-size:10.5px">q_demo03</span><span class="dim">原题 · 父题 ──改题──▶</span><span class="tag gold" style="font-family:var(--mono);font-size:10.5px">q_demo05</span><span class="sub" style="font-size:10.5px">本页</span>
        </div>
        <div class="sub" style="font-size:11px;margin-top:3px;line-height:1.5">parent_id: q_demo03 · variation_type: modified（改题）· 改动说明：m₂ 由 1 kg 改为 2 kg，设问改为求最大弹性势能。父题链深度 1 层。</div>
        <div class="row" style="gap:5px;margin-top:4px"><span class="btn xs btn-ghost">查看父题</span><span class="btn xs btn-ghost">查看子题（0）</span><span class="sub" style="font-size:10.5px;margin-left:auto">无子题 · 可删除</span></div>
      </div>
      <div class="card s" style="padding:6px 9px">
        <div class="row between"><span class="k">评分细则 rubric</span><span class="pill plain">rb_demo02</span></div>
        <div class="sub" style="font-size:11px;margin-top:3px;line-height:1.5">8 分 · 5 采分点 · 来源「推导 · 自编示例」· 已人工审核 · 绑定版本 v2。批改时按细则逐采分点给分。</div>
        <div class="row" style="gap:5px;margin-top:4px"><span class="btn xs btn-ghost">查看细则</span><span class="btn xs btn-ghost">编辑细则</span></div>
      </div>
      <div class="card s" style="padding:6px 9px">
        <div class="row between"><span class="k">AI 信息 ai_info</span><span class="pill violet">AI 生成</span></div>
        <div class="sub" style="font-size:11px;margin-top:3px;line-height:1.5">generated=true · 依据：父题 q_demo03（变式）· 本地 API（演示）· 提示词模板 variant-v1 · 人工复核：已通过（小光 · 12-31 21:18）。</div>
      </div>
      <div class="card s" style="padding:6px 9px">
        <div class="row between"><span class="k">状态与留痕</span><span class="pill ok">已通过</span></div>
        <div class="sub" style="font-size:11px;margin-top:3px;line-height:1.5">状态只读，只能经把关台流转；编辑表单不画状态字段。PATCH 带 status → 422。</div>
      </div>
    </div>
  </div>
</div>'''
    return head + tb + d_pad(f'<div style="display:grid;grid-template-columns:520px minmax(0,1fr);gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")


def d12():
    return d_win("题库管理", "题库管理", _d12_inner(),
                 ["本地档案 · 已连接服务端", "已选 q_demo05 · AI 生成 · 变式子题（改题）", "父题 q_demo03 · 子题 0 · 删除不受限", "strict 子模型：显式对象必须字段齐全（缺一 422）"])


def d12_duplicate():
    overlay = '''
<div class="modal-scrim"><div class="modal wide">
  <div class="row between"><h4>保存被拒 · 内容重复</h4><span class="pill danger">409 QUESTION_DUPLICATE</span></div>
  <div class="m-sub">POST /api/v1/questions（新建）或 PATCH /api/v1/questions/{id}（改题）</div>
  <p class="t135" style="margin-top:8px">本次提交的题目与已有题目 <b class="mono" style="font-size:12px">q_demo01</b> 内容重复，未写入。</p>
  <div class="card s" style="margin-top:8px;padding:8px 10px;display:grid;grid-template-columns:1fr 1fr;gap:5px 14px">
    <div class="kv tight"><span class="k2">existing_id</span><span class="v2 mono" style="font-size:11.5px">q_demo01</span></div>
    <div class="kv tight"><span class="k2">已有题目</span><span class="v2">已通过 · 选择 · 易 · 3 分</span></div>
    <div class="kv tight"><span class="k2">本次内容哈希</span><span class="v2 mono" style="font-size:11.5px">sha256:7f3a…c12e</span></div>
    <div class="kv tight"><span class="k2">已有内容哈希</span><span class="v2 mono" style="font-size:11.5px">sha256:7f3a…c12e</span></div>
    <div class="kv tight"><span class="k2">重复字段</span><span class="v2">stem.text · options · answer</span></div>
    <div class="kv tight"><span class="k2">口径</span><span class="v2">服务端规范化后计算，客户端不算哈希</span></div>
  </div>
  <div class="note-line" style="margin-top:9px;font-size:11.5px;line-height:1.6">去重依据：content_hash 相同（前 8 位 7f3a 相同，完整哈希 64 位小写十六进制）。请改题干 / 选项 / 答案使内容不同；或打开已有题目查看、加入选题单。</div>
  <div class="m-foot"><span class="btn sm btn-ghost">返回修改</span><span class="btn sm btn-ghost">并排对比差异</span><span class="btn sm btn-primary">查看已有题目 q_demo01</span></div>
</div></div>'''
    return d_win("题库管理", "题库管理", _d12_inner(),
                 ["本地档案 · 已连接服务端", "保存被拒：409 QUESTION_DUPLICATE", "details.existing_id = q_demo01 · 内容哈希相同", "本次未写入；题目保持原样"],
                 overlay=overlay)


# ================================================================== D-14 账户与角色（P1）
def d14():
    head = d_head(
        "后台 / 账户与角色 /", "账户与角色",
        tools='<span class="pill plain">自建实例 · 本地账号</span><span class="pill plain">首个 admin · 其后 member</span><span class="btn sm btn-ghost">退出登录</span><span class="btn sm btn-primary">＋ 注册新账号</span>',
    )
    tb = d_toolbar(
        '<span class="k">账号</span><span class="pill gold">全部 4</span><span class="pill plain">admin 1</span><span class="pill plain">member 3</span>'
        '<span style="width:8px"></span><span class="k">会话</span><span class="pill plain">在线 1</span><span class="pill plain">离线 3</span>'
        '<span class="dim t12" style="margin-left:auto">POST /auth/register · POST /auth/login · POST /auth/logout · GET /auth/me</span>'
    )
    accounts = [
        ("星", "阿星（虚构）", "axing", "admin", True, "当前账号 · 在线", "上次活动 12-31 23:18"),
        ("光", "小光（虚构）", "xiaoguang", "member", False, "离线", "上次活动 12-31 21:40 · 提交了审核"),
        ("澈", "阿澈（虚构）", "ache", "member", False, "离线", "上次活动 12-30 20:02"),
        ("周", "老周（虚构）", "laozhou", "member", False, "离线", "上次活动 12-29 19:26"),
    ]
    acc_rows = ""
    for ch, name, uname, role, online, st, last in accounts:
        acc_rows += (
            f'<div class="row2" style="padding:7px 0"><span style="width:30px;height:30px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;'
            f'background:{"rgba(255,217,138,.14)" if role == "admin" else "rgba(124,196,255,.12)"};border:1px solid {"rgba(255,217,138,.5)" if role == "admin" else "var(--line)"};'
            f'font-family:var(--serif);font-size:13px;color:{"var(--gold)" if role == "admin" else "var(--ink-2)"};flex:0 0 auto">{ch}</span>'
            f'<div class="tx"><div class="t1" style="font-size:13px">{name} <span class="pill {"gold" if role == "admin" else "plain"}" style="font-size:9.5px;padding:0 6px;margin-left:3px">{role}</span>'
            f'{"<span class=\"tag gold\" style=\"font-size:9.5px;margin-left:4px\">当前</span>" if online else ""}</div>'
            f'<div class="t2" style="font-size:11px">@{uname} · {last}</div></div>'
            f'<span class="st" style="font-size:11px;flex:0 0 auto"><span class="dot {"ok" if online else "ring"}"></span>{st}</span></div>'
        )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>账号列表</h4><span class="more">GET /auth/me · 仅当前账号；账号列表来自本地实例</span></div>
  <div class="lst">{acc_rows}</div>
  <div class="row" style="gap:6px;margin-top:8px"><span class="btn xs btn-off">调整角色 · 接口未开放</span><span class="btn xs btn-off">删除账号 · 接口未开放</span><span class="sub" style="font-size:11px;margin-left:auto">角色由注册顺序决定</span></div>
  <div class="note-line" style="margin-top:7px;font-size:11px;line-height:1.55;padding:5px 8px">首个注册账号为 admin，其后均为 member；服务端未提供修改角色 / 删除账号接口 → 按钮可见但置灰并写明原因，不隐藏。</div>
</div>'''
    mid = '''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>当前登录身份</h4><span class="more">GET /auth/me</span></div>
  <div class="row" style="gap:10px;margin-top:4px">
    <span style="width:46px;height:46px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;background:rgba(255,217,138,.14);border:1px solid rgba(255,217,138,.5);font-family:var(--serif);font-size:19px;color:var(--gold);flex:0 0 auto">星</span>
    <div class="grow"><div class="row wrap" style="gap:5px"><b class="serif" style="font-size:16px">阿星（虚构）</b><span class="pill gold">admin</span><span class="pill ok">在线</span></div><div class="sub mono" style="font-size:11.5px">@axing · usr_demo01</div></div>
  </div>
  <div class="hr" style="margin:8px 0"></div>
  <div style="display:flex;flex-direction:column;gap:2px">
    <div class="kv tight"><span class="k2">账号 ID</span><span class="v2 mono" style="font-size:11.5px">usr_demo01</span></div>
    <div class="kv tight"><span class="k2">角色</span><span class="v2">admin（首个注册账号）</span></div>
    <div class="kv tight"><span class="k2">登录方式</span><span class="v2">本地密码 · scrypt 校验 · Bearer 会话</span></div>
    <div class="kv tight"><span class="k2">会话状态</span><span class="v2"><span class="dot ok" style="margin-right:4px"></span>有效 · 本机在线（自编示例）</span></div>
    <div class="kv tight"><span class="k2">签发时间</span><span class="v2 mono" style="font-size:11.5px">2027-01-01 22:06（示意）</span></div>
    <div class="kv tight"><span class="k2">有效至</span><span class="v2 mono" style="font-size:11.5px">2027-01-08 22:40（示意）</span></div>
    <div class="kv tight"><span class="k2">上次登录</span><span class="v2">12-31 22:06 · 本机</span></div>
  </div>
  <div class="row" style="gap:6px;margin-top:8px"><span class="btn xs btn-ghost">刷新 /auth/me</span><span class="btn xs btn-ghost">退出当前会话</span><span class="btn xs btn-off">其它会话列表 · 接口未开放</span></div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="k">会话状态说明</div>
  <div class="sub" style="font-size:11.5px;line-height:1.65;margin-top:3px">登录成功签发 Bearer 会话；退出登录（POST /auth/logout）撤销当前会话。未登录或会话失效 → 401 UNAUTHENTICATED；登录失败 → 401 INVALID_CREDENTIALS。现状只提供当前会话（/auth/me），没有「其它设备会话」列表接口。</div>
</div>'''
    right = '''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>权限说明</h4><span class="more">按服务端实现设计</span></div>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th style="width:44%">操作</th><th style="width:28%">admin（阿星）</th><th>member（小光）</th></tr></thead>
    <tbody>
      <tr><td style="font-size:12px">提交审核 submit</td><td><span class="tag ok">✓ 可</span></td><td><span class="tag ok">✓ 可</span></td></tr>
      <tr><td style="font-size:12px">撤回自己的提交 withdraw</td><td><span class="tag ok">✓ 可</span></td><td><span class="tag ok">✓ 可</span></td></tr>
      <tr><td style="font-size:12px">审核决定 decide（通过 / 修改后通过 / 驳回）</td><td><span class="tag ok">✓ 可</span></td><td><span class="tag bad">✕ 403 FORBIDDEN</span></td></tr>
      <tr><td style="font-size:12px">下架已通过内容 archive</td><td><span class="tag ok">✓ 可</span></td><td><span class="tag bad">✕ 403 FORBIDDEN</span></td></tr>
      <tr><td style="font-size:12px">审核自己的提交</td><td><span class="tag bad">✕ SELF_REVIEW_FORBIDDEN</span></td><td><span class="tag bad">✕ 同左</span></td></tr>
      <tr><td style="font-size:12px">备份 / 校验 / 恢复</td><td><span class="tag ok">✓ 仅 admin</span></td><td><span class="tag bad">✕ 403</span></td></tr>
      <tr><td style="font-size:12px">注册新账号</td><td colspan="2"><span class="sub" style="font-size:11.5px">本地注册接口；首个 admin，其后 member</span></td></tr>
    </tbody>
  </table></div>
  <div class="note-line" style="margin-top:8px;font-size:11px;line-height:1.6;padding:6px 9px"><b>口径提示</b>：与设计方案 v0.5「全员管理员」不一致——界面按服务端实现（首个 admin、其后 member）设计；待口径裁决（总体方案 §9 开放问题 1）。本页不画「全员管理员」。</div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="row wrap" style="gap:5px"><span class="pill plain">UNAUTHENTICATED 401</span><span class="pill plain">INVALID_CREDENTIALS 401</span><span class="pill plain">USERNAME_TAKEN 409</span><span class="pill plain">首个 admin · 其后 member</span></div>
  <div class="why">错误码先翻译成中文再展示；密码只走 HTTPS/本机回环，不回显、不写日志、不进截图。演示账号与时间均为自编示例。</div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.92fr) minmax(0,1.03fr);gap:12px;align-items:start">{col(left)}{col(mid)}{col(right)}</div>', "padding-top:10px")
    return d_win("账户与角色", "账户与角色", head + tb + content,
                 ["本地档案 · 已连接服务端", "当前登录：阿星（虚构）· admin · 在线", "首个注册账号为 admin，其后 member", "待口径裁决：设计方案 v0.5「全员管理员」vs 服务端实现"])


# ================================================================== D-15 任务队列（P1）
def d15():
    head = d_head(
        "后台 / 任务队列 /", "任务队列",
        tools='<span class="pill ok">JobWorker · 运行中</span><span class="pill plain">指数退避 · max_attempts=3</span><span class="btn sm btn-ghost">刷新</span><span class="btn sm btn-primary">＋ 新建任务</span>',
    )
    tb = d_toolbar(
        '<span class="k">状态</span><span class="pill gold">全部 7</span><span class="pill plain">queued 1</span><span class="pill plain">running 1</span><span class="pill plain">done 2</span><span class="pill plain">failed 2</span><span class="pill plain">cancelled 1</span>'
        '<span style="width:8px"></span><span class="k">类型</span><span class="pill plain">全部</span><span class="pill plain">ingest.recognize</span><span class="pill plain">print.render</span><span class="pill plain">grading.finalize</span>'
        '<span class="dim t12" style="margin-left:auto">游标分页 · 按 created_at 倒序</span>'
    )
    jobs = [
        ("job_demo01", "queued", "ingest.recognize", "batch_demo01:page_03", "0 / 3", "22:51:02", "取消"),
        ("job_demo02", "running", "ingest.recognize", "batch_demo01:page_04", "1 / 3", "22:50:41", "取消"),
        ("job_demo03", "print.render", "print.render", "sheet_demo01:v1", "1 / 3", "22:47:10", "—"),
        ("job_demo04", "failed", "ingest.recognize", "batch_demo01:page_02", "3 / 3", "22:44:36", "重试"),
        ("job_demo05", "failed", "grading.finalize", "grade_demo02", "3 / 3", "22:41:05", "重试"),
        ("job_demo06", "cancelled", "print.render", "sheet_demo02:v1", "1 / 3", "22:39:22", "—"),
        ("job_demo07", "done", "grading.finalize", "grade_demo01", "1 / 3", "22:35:50", "—"),
    ]
    # 修正第 3 行类型
    jobs[2] = ("job_demo03", "done", "print.render", "sheet_demo01:v1", "1 / 3", "22:47:10", "—")
    tone = {"queued": "dim", "running": "sky", "done": "ok", "failed": "danger", "cancelled": "ring"}
    trs = ""
    for jid, st, typ, idem, tries, t, act in jobs:
        on = jid == "job_demo04"
        if act == "—":
            act_html = '<span class="dim" style="font-size:11px">—</span>'
        elif act == "重试":
            act_html = '<span class="btn xs btn-ghost">重试</span>'
        else:
            act_html = '<span class="btn xs btn-ghost">取消</span>'
        trs += (
            f'<tr class="{"on" if on else ""}"><td><span class="st" style="font-size:11.5px"><span class="dot {tone[st]}"></span>{st}</span></td>'
            f'<td class="mono" style="font-size:11px;white-space:nowrap">{jid}</td><td class="mono" style="font-size:11.5px;color:var(--ink-2)">{typ}</td>'
            f'<td class="mono" style="font-size:10.5px;color:var(--dim)">{idem}</td><td class="num">{tries}</td><td class="num">{t}</td><td>{act_html}</td></tr>'
        )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>任务列表</h4><span class="more">GET /jobs · 状态 / 类型过滤</span></div>
  <div class="tbl-wrap"><table class="tbl">
    <thead><tr><th style="width:11%">状态</th><th style="width:14%">任务 ID</th><th style="width:20%">类型</th><th style="width:24%">幂等键</th><th style="width:9%">尝试</th><th style="width:11%">更新时间</th><th>操作</th></tr></thead>
    <tbody>{trs}</tbody>
  </table></div>
  <div class="row between" style="margin-top:6px"><span class="sub" style="font-size:11px">共 7 条 · 第 1 页 · 游标 c_demo_jobs_1</span><span class="sub" style="font-size:11px">共 4 种任务类型 · 自编示例</span></div>
  <div class="why" style="margin-top:5px">取消仅 <b style="color:var(--sky)">queued / running</b> 可点（终态 409 JOB_NOT_CANCELLABLE）；重试仅 <b style="color:var(--sky)">failed</b> 可点（其它 409 JOB_NOT_RETRYABLE）。失败重试按指数退避（第 1 次失败等 base，第 2 次等 2×base）；达到 max_attempts=3 置 failed。创建任务支持幂等键：同一幂等键重复 POST 返回既有任务，不重复执行。</div>
</div>
<div class="panel m" style="padding:10px 12px;margin-top:10px">
  <div class="section-h"><h4>状态与进度口径</h4><span class="more">界面只画服务端真实字段</span></div>
  <div class="row wrap" style="gap:6px"><span class="pill plain">queued 排队</span><span class="pill sky">running 执行中</span><span class="pill ok">done 完成</span><span class="pill danger">failed 失败</span><span class="pill plain" style="opacity:.75">cancelled 已取消</span></div>
  <div class="sub" style="margin-top:6px;line-height:1.65">失败原因：显示脱敏后截断 500 字的文本，不显示堆栈；下方「任务详情」给出字数（86 / 500）。<b style="font-weight:600">进度百分比、并发上限可视化：概念扩展</b>（服务端未实现）——本页不画虚假进度环或并发槽，只画状态与尝试次数。</div>
</div>'''
    right = '''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>任务详情</h4><span class="more">GET /jobs/job_demo04</span></div>
  <div class="row" style="gap:6px;margin-bottom:6px"><span class="pill danger">failed</span><span class="pill plain" style="font-family:var(--mono);font-size:10.5px">ingest.recognize</span><span class="pill plain" style="font-family:var(--mono);font-size:10.5px">job_demo04</span></div>
  <div style="display:flex;flex-direction:column;gap:2px">
    <div class="kv tight"><span class="k2">幂等键</span><span class="v2 mono" style="font-size:11px">batch_demo01:page_02</span></div>
    <div class="kv tight"><span class="k2">尝试次数</span><span class="v2">3 / 3（max_attempts=3，已达上限）</span></div>
    <div class="kv tight"><span class="k2">创建时间</span><span class="v2 mono" style="font-size:11px">2027-01-01 22:42:10（示意）</span></div>
    <div class="kv tight"><span class="k2">更新时间</span><span class="v2 mono" style="font-size:11px">2027-01-01 22:44:36（示意）</span></div>
    <div class="kv tight"><span class="k2">结果引用</span><span class="v2">—（失败无结果）</span></div>
  </div>
  <div class="hr" style="margin:8px 0"></div>
  <div class="k">失败原因（脱敏，截断 500 字，不显示堆栈）</div>
  <div class="note-line" style="margin-top:5px;padding:7px 9px;font-size:11.5px;line-height:1.65;border-color:rgba(255,143,143,.45);background:rgba(255,143,143,.07);color:var(--danger)">
    识别服务返回 504：页面批处理超时；第 3 次尝试仍失败，任务置 failed。已自动重试 2 次（退避 2s → 4s）。
    <div class="dim" style="margin-top:4px;font-size:10.5px">86 / 500 字 · 已脱敏 · 未包含堆栈与请求头</div>
  </div>
  <div class="row" style="gap:6px;margin-top:8px"><span class="btn sm btn-primary">重试任务（重新入队）</span><span class="btn sm btn-off">取消任务</span></div>
  <div class="why">重试仅 failed 可点（POST /jobs/{id}/retry）；取消仅 queued / running 可点；终态任务取消 → 409 JOB_NOT_CANCELLABLE。</div>
  <div class="note-line info" style="margin-top:8px;font-size:11px;line-height:1.55;padding:5px 8px">进度百分比、并发上限可视化：概念扩展（服务端未实现）。任务行只显示状态 + 尝试次数 n / 3。</div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")
    return d_win("任务队列", "任务队列", head + tb + content,
                 ["本地档案 · 已连接服务端", "任务 7 条：queued 1 / running 1 / done 2 / failed 2 / cancelled 1", "已选 job_demo04 · failed · 3 / 3 次", "取消仅 queued / running · 重试仅 failed"])


# ================================================================== D-16 备份与恢复（P1）
def d16():
    head = d_head(
        "后台 / 备份与恢复 /", "备份与恢复",
        tools='<span class="pill plain">仅 admin</span><span class="pill plain">q1-backup-v1</span><span class="btn sm btn-ghost">刷新</span><span class="btn sm btn-primary">立即备份</span>',
    )
    tb = d_toolbar(
        '<span class="k">存储</span><span class="pill plain">server/data/backups（示意）</span><span class="pill plain">12 个备份 · 约 148 MiB</span><span class="pill plain">上次自动备份 今天 03:12</span>'
        '<span class="dim t12" style="margin-left:auto">HTTP：GET / POST /backups · POST /backups/verify · POST /backups/restore（仅 admin）</span>'
    )
    backups = [
        ("q1-backup-20270101-031200.zip", "今天 03:12", "12.6 MiB", "ok", "校验通过", True),
        ("q1-backup-20261231-031200.zip", "昨天 03:12", "12.4 MiB", "ok", "校验通过", False),
        ("q1-backup-20261230-214005.zip", "12-30 21:40", "11.9 MiB", "plain", "未校验", False),
        ("q1-backup-20261230-031200.zip", "12-30 03:12", "11.8 MiB", "ok", "校验通过", False),
        ("q1-backup-20261229-031200.zip", "12-29 03:12", "11.5 MiB", "danger", "校验失败", False),
    ]
    trs = ""
    for i, (name, t, size, tone, word, sel) in enumerate(backups):
        ops = '<span class="btn xs btn-ghost">校验</span><span class="btn xs btn-ghost">恢复</span>'
        if tone == "danger":
            ops = '<span class="btn xs btn-ghost">校验</span><span class="btn xs btn-off">恢复</span>'
        trs += (
            f'<tr class="{"on" if sel else ""}"><td><div class="mono" style="font-size:11.5px;white-space:nowrap;color:{"var(--ink)" if sel else "var(--ink-2)"}">{name}</div>'
            f'<div class="dim" style="font-size:10.5px;margin-top:1px;white-space:nowrap">q1-backup-v1 · {t} · {size} · sha256 {"3c91a2f0…" if sel else "e7b4d1c9…"}</div></td>'
            f'<td><span class="st" style="font-size:11px"><span class="dot {tone}"></span>{word}</span></td><td><span class="row" style="gap:4px">{ops}</span></td></tr>'
        )
    left = f'''
<div class="panel m" style="padding:10px 12px">
  <div class="section-h"><h4>本地备份列表</h4><span class="more">GET /backups · 时间 / 大小 / 校验</span></div>
  <div class="tbl-wrap"><table class="tbl" style="table-layout:fixed">
    <thead><tr><th style="width:58%">备份文件（q1-backup-v1 · 时间 · 大小 · sha256）</th><th style="width:16%">校验</th><th>操作</th></tr></thead>
    <tbody>{trs}</tbody>
  </table></div>
  <div class="row between" style="margin-top:6px"><span class="sub" style="font-size:11px">共 12 个 · 显示最近 5 个 · 仅 admin</span><span class="sub" style="font-size:11px">校验失败（valid=false）的备份不可恢复</span></div>
  <div class="why">POST /backups/verify：备份损坏仍回 200 + valid=false，界面按 valid 显示成功 / 失败；校验失败的行「恢复」置灰并写明原因。</div>
</div>
<div class="panel m" style="padding:10px 12px;margin-top:10px">
  <div class="section-h"><h4>备份内容与只读演练</h4><span class="more">drill · 只读源</span></div>
  <div class="row wrap" style="gap:5px;margin-bottom:6px"><span class="pill plain">questions 12</span><span class="pill plain">knowledge_nodes 18</span><span class="pill plain">sources 12</span><span class="pill plain">notes 4</span><span class="pill plain">rubrics 5</span><span class="pill plain">question_types 6</span><span class="pill plain">echo_items 4</span><span class="pill plain">…共 12 张表</span></div>
  <div class="row between" style="padding:5px 0;border-bottom:1px solid var(--line)"><span class="row" style="gap:6px"><span class="dot ok"></span><span style="font-size:12.5px">只读演练（drill）· 通过</span><span class="sub" style="font-size:11px">今天 03:14 · 2.1s · 源库只读，不写回</span></span><span class="tag ok">drill 通过</span></div>
  <div class="row between" style="padding:5px 0"><span class="row" style="gap:6px"><span class="dot ok"></span><span style="font-size:12.5px">q1-backup-20261230-214005.zip · 校验通过后 drill 通过</span><span class="sub" style="font-size:11px">12-30 21:41 · 小光（虚构）</span></span><span class="tag ok">通过</span></div>
  <div class="why">备份/恢复为本地数据安全功能：不把整库内容、绝对路径或密钥写进界面；备份文件仅保存在本机数据目录（示意），不自动上传。</div>
</div>'''
    right = '''
<div class="panel m" style="padding:10px 14px">
  <div class="section-h"><h4>恢复所选备份</h4><span class="more">POST /backups/restore · 仅 admin</span></div>
  <div class="card s" style="padding:7px 10px;margin-bottom:7px">
    <div class="row between"><span class="mono" style="font-size:11.5px;color:var(--ink)">q1-backup-20270101-031200.zip</span><span class="pill ok">校验通过</span></div>
    <div class="sub" style="font-size:11.5px;margin-top:2px">今天 03:12 · 12.6 MiB · 12 张表</div>
  </div>
  <div class="row" style="gap:6px;margin-bottom:7px"><span class="seg" style="padding:2px"><span class="on" style="padding:2px 10px;font-size:11.5px">HTTP 受控恢复</span><span style="padding:2px 10px;font-size:11.5px">本机 CLI（tools/backup_restore.py）</span></span><span class="sub" style="font-size:11px;margin-left:auto">目标：恢复目录，不覆盖运行库</span></div>
  <div class="note-line info" style="font-size:11.5px;line-height:1.6;padding:6px 9px"><b>HTTP 受控恢复</b>：校验后只写入 <b class="mono" style="font-size:11px">&lt;db_path.parent&gt;/restore/&lt;target_name&gt;</b>，<b>绝不覆盖正在运行的主库</b>；响应不回绝对路径、整库内容或密钥。</div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px 12px;margin-top:9px">
    <div class="field"><span class="lb">目标名称 target_name <span class="need">*</span></span><div class="inp sm">q1-restored-20270101.db</div><div class="hint">只写文件名，不含路径分隔符</div></div>
    <div class="field"><span class="lb">确认短语 confirm <span class="need">*</span></span><div class="inp sm" style="display:flex;justify-content:space-between"><span class="mono" style="color:var(--dim)">输入 RESTORE</span><span class="dim">区分大小写</span></div><div class="hint">未输入或不等于 RESTORE → 422</div></div>
  </div>
  <div class="row wrap" style="gap:6px;margin-top:9px"><span class="btn sm btn-ghost">校验备份</span><span class="btn sm btn-ghost">只读演练（drill）</span><span class="btn sm btn-primary">执行受控恢复</span><span class="sub" style="font-size:11px;margin-left:auto">恢复完成后由管理员手动切换实例指向</span></div>
  <div class="hr" style="margin:6px 0"></div>
  <div class="k">本机 CLI 恢复（目标已存在时）</div>
  <div class="note-line" style="margin-top:5px;font-size:11.5px;line-height:1.6;padding:6px 9px">恢复时目标已存在 → <b>会先写 <span class="mono" style="font-size:11px">.pre-restore-&lt;ts&gt;</span>，失败自动回滚</b>。演练（drill）只读源，不写目标；写错或损坏的备份在写入前就被拦下。</div>
  <div class="hr" style="margin:6px 0"></div>
  <div class="k">失败与回滚口径</div>
  <div class="sub" style="font-size:11.5px;line-height:1.65;margin-top:3px">HTTP 受控恢复失败：不产生目标文件（或清理半成品），运行库不受影响；本机 CLI 恢复失败：从 <span class="mono" style="font-size:11px">.pre-restore-&lt;ts&gt;</span> 自动回滚到恢复前状态。校验失败（valid=false）不进入恢复；非 admin → 403 FORBIDDEN。</div>
  <div class="hr" style="margin:6px 0"></div>
  <div class="k">最近记录</div>
  <div class="row between" style="padding:3px 0;font-size:11.5px;color:var(--ink-2)"><span>今天 03:12 · 自动备份（q1-backup-v1）</span><span class="tag ok">成功 · 校验通过</span></div>
  <div class="row between" style="padding:3px 0;font-size:11.5px;color:var(--ink-2)"><span>今天 03:14 · 只读演练 drill</span><span class="tag ok">通过 · 2.1s</span></div>
  <div class="row between" style="padding:3px 0;font-size:11.5px;color:var(--ink-2)"><span>12-30 21:40 · 人工备份 · 小光（虚构）</span><span class="tag ok">成功</span></div>
</div>'''
    content = d_pad(f'<div style="display:grid;grid-template-columns:588px minmax(0,1fr);gap:12px;align-items:start">{col(left)}{col(right)}</div>', "padding-top:10px")
    return d_win("备份与恢复", "备份与恢复", head + tb + content,
                 ["本地档案 · 已连接服务端", "已选 q1-backup-20270101-031200.zip · 校验通过 · drill 通过", "HTTP 受控恢复写 restore/&lt;target_name&gt;，不覆盖运行库 · confirm=RESTORE", "本机 CLI：目标已存在先写 .pre-restore-&lt;ts&gt;，失败自动回滚"])


# ================================================================== D-18 全屏做题区（P1）
def _d18_wrap(overlay=""):
    qnav = "".join(
        f'<span class="qn {"cur doubt" if i == 5 else ("done" if i in (1, 2, 3, 4, 6, 7) else "blank")}">{i}</span>'
        for i in range(1, 11)
    )
    body = f'''
<div class="exam-wrap">
  <div class="exam-top">
    <span style="color:var(--muted)">退出全屏 · <b class="mono" style="color:var(--ink-2);font-weight:500">F11</b></span>
    <span class="qnav" style="margin-left:12px">{qnav}</span>
    <span class="mono" style="margin-left:auto;color:var(--ink-2)">08:42 / 45:00</span>
    <span class="pill plain">Tab 折叠计时侧栏</span>
  </div>
  <div class="exam-main">
    <div class="exam-col">
      <div class="row wrap" style="gap:6px;margin-bottom:8px">
        <span class="pill plain">物理 · 动量守恒</span><span class="pill plain">第 5 / 10 题</span><span class="pill sky">解答题 · 12 分</span><span class="pill warn">已标记存疑 · M</span>
        <span class="dim" style="margin-left:auto;font-size:11.5px">无侧栏导航 · 无标题栏 · 做题列最大宽 760</span>
      </div>
      <div class="stem" style="font-size:20px;line-height:1.9">质量 M = 2 kg 的小车静止在光滑水平面上，质量 m = 1 kg 的物块以 v₀ = 6 m/s 的水平速度滑上小车。物块与小车间的动摩擦因数 μ = 0.2，小车足够长，g 取 10 m/s²。求：<br>（1）物块与小车最终的共同速度大小；<br>（2）物块在小车上滑行的距离。</div>
      <div class="card m" style="margin-top:12px;border-style:dashed;background:rgba(9,17,42,.45)">
        <div class="row between"><span class="k">作答草稿 · 已存本机</span><span class="sub mono">本题 05:18</span></div>
        <div class="t135" style="margin-top:5px;line-height:1.85;color:var(--ink-2)">（1）水平方向动量守恒：m v₀ = (M + m) v → v = 6 / 3 = 2 m/s。<br>（2）由能量守恒：μ m g d = ½ m v₀² − ½ (M + m) v² = 18 − 6 = 12 J → d = 12 / 2 = 6 m。</div>
        <div class="sub" style="margin-top:6px;color:var(--dim);font-size:11px">草稿自动保存在本机；交卷前不判对错。</div>
      </div>
      <div class="row" style="margin-top:auto;justify-content:space-between;padding-top:8px">
        <span class="btn sm btn-ghost">‹ 上一题</span>
        <span class="row" style="gap:8px"><span class="btn sm btn-ghost">标记 / 取消存疑 · M</span><span class="btn sm btn-ghost">交卷 · Enter</span></span>
        <span class="btn sm btn-ghost">下一题 ›</span>
      </div>
    </div>
    <aside class="exam-side">
      <div class="card m" style="padding:11px 12px">
        <div class="row between"><span class="k">本轮计时</span><span class="btn xs btn-ghost">折叠 · Tab</span></div>
        <div class="mono" style="font-size:30px;line-height:1.2;color:var(--ink);margin-top:3px">08:42</div>
        <div class="sub" style="font-size:11.5px">已用 08:42 / 45:00 · 本题 05:18</div>
        <div class="meter" style="margin-top:7px"><i style="width:19%"></i></div>
      </div>
      <div class="card m" style="padding:11px 12px">
        <div class="k">题号 · 10 题</div>
        <div class="qnav" style="margin-top:6px">{qnav}</div>
        <div class="row wrap" style="gap:4px 10px;margin-top:7px">
          <span class="st" style="font-size:11px"><span class="dot ok"></span>已答</span><span class="st" style="font-size:11px"><span class="dot warn"></span>存疑</span>
          <span class="st" style="font-size:11px"><span class="dot ring"></span>未答</span><span class="st" style="font-size:11px"><span class="dot sky"></span>当前</span>
        </div>
      </div>
      <div class="card m" style="padding:11px 12px">
        <div class="k">快捷键</div>
        <div class="sub" style="line-height:1.95;margin-top:3px;font-size:11.5px"><b class="mono" style="color:var(--ink-2)">← / →</b> 上一题 / 下一题<br><b class="mono" style="color:var(--ink-2)">M</b> 标记存疑　<b class="mono" style="color:var(--ink-2)">Enter</b> 交卷<br><b class="mono" style="color:var(--ink-2)">Tab</b> 折叠计时侧栏　<b class="mono" style="color:var(--ink-2)">F11</b> 退出全屏</div>
      </div>
    </aside>
  </div>
  <div class="exam-foot"><span><b>← / →</b> 上一题 / 下一题</span><span><b>M</b> 标记存疑</span><span><b>Enter</b> 交卷</span><span><b>Tab</b> 折叠计时侧栏</span><span><b>F11</b> 退出全屏</span></div>
</div>'''
    return f'<div class="win exam">{body}{overlay}</div>'


def d18():
    return _d18_wrap()


def d18_confirm():
    overlay = '''
<div class="modal-scrim"><div class="modal narrow">
  <h4>交卷确认</h4>
  <div class="m-sub">第 5 / 10 题 · 已用 08:42 / 45:00</div>
  <p class="t135" style="margin-top:8px">还有 <b>1 题存疑</b>（第 5 题）、<b>2 题未作答</b>（第 9、10 题）。仍交卷？</p>
  <div class="row wrap" style="gap:6px;margin-top:6px"><span class="pill warn">存疑 · 第 5 题</span><span class="pill plain">未答 · 第 9、10 题</span><span class="pill ok">已答 · 7 题</span><span class="pill plain">已标记存疑 1 题</span></div>
  <div class="note-line info" style="margin-top:9px;font-size:11.5px;line-height:1.6">交卷后按作答汇总对错 / 得分 / 用时（POST /practice/sessions/{id}/finish，幂等），并生成批阅笺；作答与计时已存本机草稿。</div>
  <div class="m-foot"><span class="btn sm btn-ghost">继续作答</span><span class="btn sm btn-primary">仍要交卷</span></div>
</div></div>'''
    return _d18_wrap(overlay)


# ================================================================== 页面清单（P1：8 代表态 + 3 关键状态；P2 来自 desktop_p2）
PAGES = [
    dict(key="d09", num="D-09", title="出处簿 / 出处签", sub="出处列表 + 详情 + 追加核验记录（定位六格 · 总库选项置灰）", level="P1", primary=True,
         fn=d09, desc="三栏：出处列表（8 类来源 / A·B·C 等级 / 个人库与总库 scope）+ 详情（locator 六子字段一起画、空值写 —；状态待审 → 总库选项置灰并写 422 原因；核验记录只追加）+ 出处签小组件三处复用 / AI 标注 / 用户上传打码。"),
    dict(key="d10", num="D-10", title="教学路径配置", sub="规则编辑（册次规则 / 节点覆盖）+ 本地预览 + apply 结果（幂等）", level="P1", primary=True,
         fn=d10, desc="左：4 条册次规则（含同册次行内警告「后者生效」）+ 3 条节点覆盖（标「优先」）；右：本地预览（「本地计算，以应用结果为准」；3 变更 / 3 不变；normal / skip / pending 三态）+ apply 结果（applied 3 / unchanged 3；再次 apply「无需变更（幂等）applied=0」）。"),
    dict(key="d11", num="D-11", title="知识库管理", sub="节点列表（筛选 / 游标）+ 详情编辑（无状态字段）+ 关系列表与环检测", level="P1", primary=True,
         fn=d11, desc="左：节点表 9 行（选中「动量守恒」）7 个筛选条件 + 环检测 / 级联口径；右：详情与编辑（不含状态字段；只读徽标「已通过 v3」+ 状态只能经把关台流转）+ 关系列表 5 条（6 类关系，prerequisite 语义）+ 添加关系行。"),
    dict(key="d11-cascade", num="D-11", title="知识库管理", sub="删除确认（无子节点 → 级联 3 条关系边）", level="P1", primary=False,
         fn=d11_cascade, desc="关键状态：选中「反冲」→ 删除确认弹窗列出 3 条将被外键级联删除的关系边；并写明有子节点时 409 KNOWLEDGE_NODE_HAS_CHILDREN、节点与子节点都保留。"),
    dict(key="d12", num="D-12", title="题库管理", sub="列表（7 维筛选）+ 详情编辑（严格子模型）+ 变式父题链", level="P1", primary=True,
         fn=d12, desc="左：题目表 7 行（选中 q_demo05 · AI 生成 · 变式子题 · 改题）+ 严格子模型与 7 个错误码；右：题干 / 答案 / 解析 / 标签 / 哈希 + 变式父题链 q_demo03 → q_demo05 + 评分细则 + AI 信息（generated=true · 已人工复核）+ 状态留痕。"),
    dict(key="d12-duplicate", num="D-12", title="题库管理", sub="内容重复提示（409 QUESTION_DUPLICATE · existing_id）", level="P1", primary=False,
         fn=d12_duplicate, desc="关键状态：保存被拒弹窗——与已有题目 q_demo01 内容重复，给出 existing_id、双方 content_hash、重复字段与处理动作（返回修改 / 对比差异 / 查看已有题目）。"),
    dict(key="d14", num="D-14", title="账户与角色", sub="账号列表（角色徽标）+ 当前登录身份 + 会话状态 + 权限说明", level="P1", primary=True,
         fn=d14, desc="三栏：4 个账号（admin 1 / member 3，角色由注册顺序决定，改角色 / 删账号接口未开放置灰）+ 当前登录阿星（admin · 在线 · Bearer 会话有效至，示意时间）+ 权限表（decide / archive 仅 admin；自审 SELF_REVIEW_FORBIDDEN；备份仅 admin）；注明与方案 v0.5「全员管理员」口径不一致，待裁决。"),
    dict(key="d15", num="D-15", title="任务队列", sub="状态过滤 + 5 种状态任务行 + 失败详情（脱敏 500 字）+ 行内操作", level="P1", primary=True,
         fn=d15, desc="左：7 条任务覆盖 queued / running / done / failed / cancelled，取消仅 queued·running 可点、重试仅 failed 可点；右：job_demo04 失败详情（尝试 3/3、失败原因 86/500 字已脱敏、重试主按钮 + 取消置灰）；进度百分比 / 并发上限标概念扩展。"),
    dict(key="d16", num="D-16", title="备份与恢复", sub="备份列表 + 校验 / 演练 + HTTP 受控恢复（confirm=RESTORE）+ 失败回滚口径", level="P1", primary=True,
         fn=d16, desc="左：5 个备份（时间 / 大小 / 校验；校验失败行恢复置灰）+ 备份内容 counts + drill 只读演练；右：HTTP 受控恢复（只写 restore/<target_name>，不覆盖运行库；confirm=RESTORE）+ 本机 CLI 固定文案「目标已存在先写 .pre-restore-<ts>，失败自动回滚」+ 失败回滚口径 + 最近记录。"),
    dict(key="d18", num="D-18", title="全屏做题区", sub="做题中（答题卡 + 可折叠计时侧栏 + 第 5 题存疑）", level="P1", primary=True,
         fn=d18, desc="无侧栏导航、无标题栏：顶栏 F11 退出 + 题号条（已答 / 当前存疑 / 未答）+ 计时；760px 做题列（标签、20px/1.9 自编题干、作答草稿已存本机、底部动作）；右侧可折叠计时侧栏（Tab）+ 题号状态 + 快捷键；底部快捷键提示条。"),
    dict(key="d18-confirm", num="D-18", title="全屏做题区", sub="交卷确认（1 题存疑 · 2 题未作答）", level="P1", primary=False,
         fn=d18_confirm, desc="关键状态：交卷确认弹窗——列出 1 题存疑（第 5 题）、2 题未作答（第 9、10 题）、已答 7 题；说明交卷后汇总对错 / 得分 / 用时并生成批阅笺；继续作答 / 仍要交卷。"),
]

try:
    import desktop_p2  # noqa: E402
    PAGES = PAGES + desktop_p2.PAGES
except ImportError:
    pass
