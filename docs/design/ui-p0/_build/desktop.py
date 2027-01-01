# -*- coding: utf-8 -*-
"""电脑端 P0 效果图（D-01～D-08）的页面片段。全部演示内容自编虚构。"""
from ui import d_win

MIC_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
           '<path d="M12 4v10M8 11a4 4 0 0 0 8 0M6 20h12"/></svg>')
SEND_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
            '<path d="M4 12l16-8-6 16-2-6z"/></svg>')
CHEV_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
            '<path d="M15 6l-6 6 6 6"/></svg>')


# ------------------------------------------------------------------ D-01 控制中心总览
def d01():
    head = '''
<div class="main-head"><span class="crumb">后台 /</span><h3>控制中心</h3>
  <span class="tools"><span class="pill plain">GET /api/v1/health</span><span class="pill plain">GET /api/v1/capabilities</span><span class="btn sm btn-ghost">刷新</span></span></div>
<div class="toolbar"><span class="k">待办摘要</span><span class="pill warn">待审 3</span><span class="pill danger">失败任务 1</span><span class="pill plain">上次备份 昨天 03:12 · 校验通过</span><span class="pill plain">自编示例库 · 12 题 · 18 节点</span><span class="dim t12" style="margin-left:auto">本地档案 · 已连接服务端</span></div>'''
    stats = '''
<div class="d-pad" style="padding-bottom:0"><div class="d-grid" style="grid-template-columns:1fr 1fr 1fr">
  <div class="panel m"><div class="row between"><span class="k">待审</span><span class="btn xs btn-ghost">去把关台</span></div>
    <div class="row" style="align-items:baseline;gap:8px;margin-top:2px"><b class="serif" style="font-size:30px">3</b><span class="sub">条 · 需要另一位管理员决定</span></div>
    <div class="sub" style="margin-top:2px">question 2 · knowledge_node 1 · 自审禁止</div></div>
  <div class="panel m"><div class="row between"><span class="k">失败任务</span><span class="btn xs btn-ghost">去任务队列</span></div>
    <div class="row" style="align-items:baseline;gap:8px;margin-top:2px"><b class="serif" style="font-size:30px">1</b><span class="sub">条 · 最近失败 ingest.recognize</span></div>
    <div class="sub" style="margin-top:2px">重试仅 failed 可点；取消仅 queued / running 可点</div></div>
  <div class="panel m"><div class="row between"><span class="k">上次备份</span><span class="pill ok">校验通过</span></div>
    <div class="row" style="align-items:baseline;gap:8px;margin-top:2px"><b class="serif" style="font-size:24px">昨天 03:12</b><span class="sub">q1-backup-20261230.zip</span></div>
    <div class="sub" style="margin-top:2px">12.4 MiB · drill 只读源通过 · 恢复前先写 .pre-restore-&lt;ts&gt;</div></div>
</div></div>'''
    left_pending = '''
<div class="panel m">
  <div class="section-h"><h4>待审摘要</h4><span class="more">GET /api/v1/reviews/pending · 待审 3</span></div>
  <div class="lst">
    <div class="row2"><span class="pill gold">question</span><div class="tx"><div class="t1">q_2b7e…c09f <span class="dim">· 审核版本 v2</span></div><div class="t2">更新 12-29 21:40 · 提交人 小光（虚构）· <span style="color:var(--dim)">摘要待补</span></div></div><span class="btn xs btn-ghost">去决定</span></div>
    <div class="row2"><span class="pill plain">question</span><div class="tx"><div class="t1">q_7d1a…e52b <span class="dim">· 审核版本 v2</span></div><div class="t2">更新 12-29 21:12 · 提交人 小光（虚构）· <span style="color:var(--dim)">摘要待补</span></div></div><span class="btn xs btn-ghost">去决定</span></div>
    <div class="row2"><span class="pill plain">knowledge_node</span><div class="tx"><div class="t1">kn_5e6f <span class="dim">· 审核版本 v4</span></div><div class="t2">更新 12-29 18:03 · 提交人 小光（虚构）· <span style="color:var(--dim)">摘要待补</span></div></div><span class="btn xs btn-ghost">去决定</span></div>
  </div>
  <div class="why">现状待审列表只回 target_type / target_id / status / version / updated_at；标题摘要待 S3-A 补字段，未就绪时显示「摘要待补」。决定 / 下架仅管理员（403 FORBIDDEN），自审被拒（403 SELF_REVIEW_FORBIDDEN）。</div>
</div>'''
    left_jobs = '''
<div class="panel m">
  <div class="section-h"><h4>任务与备份</h4><span class="more">GET /api/v1/jobs · q1-backup-v1（本机 CLI）</span></div>
  <div class="d-grid" style="grid-template-columns:1fr 1fr">
    <div class="card s">
      <div class="row between"><span class="k">任务队列 · 失败 1</span><span class="dim" style="font-size:10.5px">jobs</span></div>
      <div class="row2" style="display:flex;align-items:flex-start;gap:8px;padding:6px 0;border-bottom:1px solid var(--line)"><span class="dot danger" style="margin-top:6px"></span><div class="tx" style="flex:1;min-width:0"><div class="t1 mono" style="font-size:12px">ingest.recognize · failed</div><div class="t2">失败原因（脱敏，500 字上限）：识别超时，已重试 2 / 3 次</div></div><span class="btn xs btn-ghost">重试</span></div>
      <div class="why">取消仅 queued / running 可点（409 JOB_NOT_CANCELLABLE）；重试仅 failed 可点（409 JOB_NOT_RETRYABLE）。失败原因不显示堆栈。</div>
    </div>
    <div class="card s">
      <div class="row between"><span class="k">上次备份</span><span class="pill ok">drill 通过</span></div>
      <div class="t1" style="font-size:13px;margin-top:6px">q1-backup-20261230.zip</div>
      <div class="sub">昨天 03:12 · 12.4 MiB · 校验通过 · 只读源演练通过</div>
      <div class="row mt2" style="gap:6px"><span class="btn xs btn-ghost">校验</span><span class="btn xs btn-ghost">演练</span><span class="btn xs btn-danger">恢复</span></div>
      <div class="why">恢复时目标已存在会先写 <b>.pre-restore-&lt;ts&gt;</b>，失败自动回滚；现状无 HTTP API，界面走本机 CLI（tools/backup_restore.py）。</div>
    </div>
  </div>
</div>'''
    caps = [
        ("知识库 · 节点 / 关系 / 环检测 / 级联", "知识星图工作台"),
        ("题库 · 5 路由 / 内容哈希去重 / 变式", "题库管理"),
        ("出处簿 · 6 路由 / 核验只追加", "出处簿"),
        ("把关台 · 7 路由 / 状态机 / 每步审计", "把关台"),
        ("录入管线 · 资产 4 + 录入 10", "上传 / 校对工位"),
        ("教学路径 · 6 路由 / apply 幂等", "教学路径配置"),
        ("账户 / 会话 · 首个 admin，其后 member", "账户与角色"),
        ("任务队列 · 5 路由 / JobWorker 退避", "任务队列"),
        ("备份 / 恢复 · q1-backup-v1", "备份与恢复（本机 CLI）"),
        ("AI · 8 张表骨架（无 provider）", "问派蒙（本地 API）"),
    ]
    rows = []
    for name, where in caps:
        rows.append(f'<div class="row" style="gap:7px;padding:4px 0;border-bottom:1px solid var(--line)"><span class="dot ok" style="width:6px;height:6px"></span><span style="font-size:12px;color:var(--ink-2);flex:1 1 auto;min-width:0">{name}</span><span class="dim" style="font-size:10.5px;white-space:nowrap">{where}</span></div>')
    right_caps = '''
<div class="panel m">
  <div class="section-h"><h4>能力清单</h4><span class="more">GET /api/v1/capabilities · 只列真实已实现</span></div>
  <div class="row wrap" style="gap:6px;margin-bottom:8px"><span class="pill plain">instance_role <b class="mono">self_hosted</b></span><span class="pill plain">upstream_publish <b class="mono">false</b></span><span class="pill plain">features · 实有能力见下</span></div>
  <div style="display:flex;flex-direction:column">''' + "".join(rows) + '''</div>
  <div class="note-line mt3">以下能力服务端未实现，界面置灰并写明原因：知识总结卡正文、个人笔记与版本、AI 配置中心 / 记忆、教学路径 apply 预览、备份 / 恢复 HTTP、评分细则 / 题型卡 CRUD、真实 OCR 与 bbox。</div>
  <div class="why">能力清单来自 GET /capabilities，只列已实现能力，不声称未实现能力；自建实例不推送主库（upstream_publish=false）。</div>
</div>'''
    content = head + stats + '''
<div class="d-pad" style="padding-top:12px;display:grid;grid-template-columns:1.12fr 1fr;gap:14px;align-items:start">
  <div style="display:flex;flex-direction:column;gap:14px">''' + left_pending + left_jobs + '''</div>
  ''' + right_caps + '''
</div>'''
    return d_win("控制中心", "控制中心", content,
                 ["本地档案 · 已连接服务端", "问派蒙 · 本地 API 已配置", "AI 修改只存本地，不自动上传", "队列 1 失败 · 待审 3"])


# ------------------------------------------------------------------ D-02 知识星图工作台
def d02():
    head = '''
<div class="main-head"><span class="crumb">学习 /</span><h3>知识星图</h3>
  <span class="tools"><div class="seg"><span class="on">星图</span><span>知识树</span><span style="color:var(--dim);opacity:.55">课标</span><span style="color:var(--dim);opacity:.55">题型</span><span style="color:var(--dim);opacity:.55">思考方式</span></div>
  <span class="inp sm" style="width:150px;color:var(--dim);display:inline-block">搜索定位星点</span>
  <span class="btn sm btn-ghost">导出</span></span></div>
<div class="toolbar"><span class="k">学科</span><span class="pill gold">物理</span><span class="pill plain">数学</span>
  <span class="k" style="margin-left:8px">已选 1 个星点 · 动量守恒</span>
  <span class="btn xs btn-off">批量加入选题单 · 概念扩展</span><span class="btn xs btn-off">批量组卷 · 概念扩展</span>
  <span class="dim t12" style="margin-left:auto">课标 / 题型 / 思考方式三视图：接口未开放</span></div>'''
    svg = '''
<svg viewBox="0 0 820 560" preserveAspectRatio="xMidYMid meet" style="width:100%;height:100%;display:block" role="img" aria-label="知识星图示意：物理·动量守恒及其前后继、易混、跨章与教学路径关系">
  <defs><radialGradient id="mistd" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#0a1634" stop-opacity=".9"/><stop offset="1" stop-color="#0a1634" stop-opacity="0"/></radialGradient></defs>
  <circle cx="180" cy="400" r="110" fill="url(#mistd)"/><circle cx="560" cy="240" r="90" fill="url(#mistd)"/><circle cx="640" cy="280" r="70" fill="url(#mistd)"/>
  <path class="e trail" d="M180 160 L330 300"/>
  <path class="e" d="M330 300 L430 130"/><path class="e" d="M330 300 L520 200"/><path class="e" d="M520 200 L640 280"/>
  <path class="e cross" d="M520 200 L660 400"/><path class="e" d="M330 300 L420 360"/>
  <path class="e skip" d="M330 300 L390 470"/><path class="e" d="M420 360 L540 430"/><path class="e" d="M540 430 L660 400"/>
  <path class="e" d="M420 360 L520 200"/>
  <text x="560" y="96" font-size="12" fill="#aebbe0" text-anchor="middle">迷雾区 · 3 个薄弱星点</text>
  <g class="nd lit"><circle class="c" cx="180" cy="160" r="7"/><text x="180" y="140" text-anchor="middle">牛顿运动定律</text></g>
  <g class="nd lit"><circle class="c" cx="430" cy="130" r="6"/><text x="430" y="110" text-anchor="middle">动能定理</text></g>
  <g class="nd learn"><circle class="c" cx="520" cy="200" r="6"/><text x="520" y="180" text-anchor="middle">机械能守恒</text></g>
  <g class="nd weak"><circle class="c" cx="640" cy="280" r="5"/><circle class="r" cx="640" cy="280" r="11"/><text x="640" y="310" text-anchor="middle">矢量运算</text></g>
  <g class="nd learn"><circle class="c" cx="420" cy="360" r="6"/><text x="420" y="340" text-anchor="middle">碰撞</text></g>
  <g class="nd sel"><circle class="halo" cx="330" cy="300" r="20"/><circle class="r" cx="330" cy="300" r="13"/><circle class="c" cx="330" cy="300" r="8"/><text x="330" y="336" text-anchor="middle">动量守恒</text></g>
  <g class="nd weak"><circle class="c" cx="390" cy="470" r="5"/><circle class="r" cx="390" cy="470" r="11"/><text x="390" y="500" text-anchor="middle">必修三</text></g>
  <g class="nd weak"><circle class="c" cx="540" cy="430" r="5"/><circle class="r" cx="540" cy="430" r="11"/><text x="540" y="462" text-anchor="middle">简谐运动图像</text></g>
  <g class="nd learn"><circle class="c" cx="660" cy="400" r="6"/><text x="660" y="382" text-anchor="middle">反冲</text></g>
  <g class="nd weak"><circle class="c" cx="180" cy="400" r="5"/><circle class="r" cx="180" cy="400" r="11"/><text x="180" y="432" text-anchor="middle">单摆</text></g>
  <g class="nd"><circle class="c" cx="100" cy="500" r="5"/><text x="100" y="526" text-anchor="middle">待补 · 需先补修必修三</text></g>
  <g class="nd"><circle cx="736" cy="472" r="6" fill="none" stroke="#ffd98a" stroke-width="1.3" stroke-dasharray="3 3"/><text x="736" y="498" text-anchor="middle" fill="#ffd98a">新 · 传送带问题</text></g>
</svg>
<div class="legend" style="left:14px;bottom:14px;right:auto">
  <span><i></i>前置 / 后继</span><span><i class="c"></i>跨章同源 / 方法关联</span><span><i class="s"></i>教学路径 · 跳过</span><span><i class="d"></i>薄弱 · 迷雾区</span><span><i class="g"></i>走过的余晖</span>
</div>'''
    detail = '''
<div class="paimon" style="width:auto;border-left:1px solid var(--line)">
  <div class="paimon-head" style="flex-direction:column;align-items:stretch;gap:6px">
    <div class="row between"><span class="ttl">动量守恒</span><span class="row" style="gap:6px"><span class="pill gold">在学</span><span class="iconbtn sm" title="收起详情栏">›</span></span></div>
    <div class="row wrap" style="gap:6px"><span class="btn xs btn-ghost">顺着连线走一遍</span><span class="btn xs btn-ghost">看题型卡</span><span class="btn xs btn-violet">就这个问</span></div>
  </div>
  <div class="paimon-body">
    <div class="row wrap" style="gap:5px"><span class="pill plain">选必一 · 第一章</span><span class="pill plain">kn_1a2b</span><span class="pill plain">考频 高</span><span class="pill plain">难度 中</span><span class="pill ok">v3 · 已通过</span></div>
    <div class="row" style="gap:6px">
      <div class="card s grow"><span class="k">我的掌握度</span><b class="mono t16" style="display:block;margin-top:1px">42%</b><div class="meter mt2"><i style="width:42%"></i></div></div>
      <div class="card s grow"><span class="k">题量</span><b class="mono t16" style="display:block;margin-top:1px">9</b></div>
      <div class="card s grow"><span class="k">回响错题</span><b class="mono t16" style="display:block;margin-top:1px">3</b></div>
      <div class="card s grow"><span class="k">我的笔记</span><b class="mono t16" style="display:block;margin-top:1px">2</b></div>
    </div>
    <span class="k">知识总结 · 总库只读</span>
    <div class="card s">
      <p class="t135" style="margin:0"><b>概念</b>　系统不受外力或所受外力之和为零时，总动量保持不变。先选系统，再判受力。</p>
      <p class="mono" style="margin:4px 0 0;font-size:11.5px;color:var(--ink-2)">m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′　（ΣF外 = 0）</p>
      <p class="t135" style="margin:4px 0 0"><b>适用条件</b>　内力远大于外力时可近似成立；碰撞、爆炸、反冲。</p>
      <p class="t135" style="margin:4px 0 0"><b>常见误区</b>　把「内力远大于外力」当成「合外力为零」；漏判地面摩擦；不规定正方向。</p>
    </div>
    <span class="k">关联星点</span>
    <div style="display:flex;flex-direction:column;gap:5px">
      <div class="row wrap" style="gap:4px 5px"><span class="sub" style="width:56px">前置</span><span class="chip">牛顿运动定律</span><span class="chip">动能定理</span></div>
      <div class="row wrap" style="gap:4px 5px"><span class="sub" style="width:56px">后继</span><span class="chip">碰撞</span><span class="chip">反冲</span><span class="chip">易混 · 机械能守恒</span></div>
      <div class="row wrap" style="gap:4px 5px"><span class="sub" style="width:68px">跨章·方法</span><span class="chip" style="border-color:rgba(183,156,255,.45);color:var(--violet)">矢量运算</span><span class="chip" style="border-color:rgba(183,156,255,.45);color:var(--violet)">守恒思想 · 连接体</span></div>
    </div>
    <span class="k">出处与状态</span>
    <div class="kv"><span class="k2">出处签</span><span class="v2">A 级 · 自编示例 · 已核验</span></div>
    <div class="kv"><span class="k2">状态</span><span class="v2">通过 · 版本 v3（只读，只能经把关台流转）</span></div>
    <div class="kv"><span class="k2">个人记录</span><span class="v2">2 条笔记 · 1 条 AI 草稿待确认</span></div>
    <div class="row wrap" style="gap:6px"><span class="btn xs btn-off">加入选题单 · 概念扩展</span><span class="btn xs btn-ghost">记一笔</span><span class="btn xs btn-violet">问派蒙</span></div>
  </div>
</div>'''
    content = head + '''
<div style="flex:1 1 auto;display:grid;grid-template-columns:1fr 384px;min-height:0">
  <div style="position:relative;min-height:0">''' + svg + '''</div>''' + detail + '''
</div>'''
    return d_win("知识星图", "知识星图", content,
                 ["本地档案 · 已连接服务端", "已选 1 个星点 · 动量守恒", "空白处拖拽框选为批量态（批量操作按概念扩展置灰）"])


# ------------------------------------------------------------------ D-03 电脑端笔记页（无仿书页特效）
def d03():
    head = '''
<div class="main-head"><span class="crumb">学习 / 电脑端笔记页 /</span><h3>动量守恒</h3><span class="pill gold">在学</span><span class="pill plain">个人版本 v3</span>
  <span class="tools"><span class="btn sm btn-off">加入选题单 · 概念扩展</span><span class="btn sm btn-off">去组卷 · 概念扩展</span><span class="btn sm btn-ghost">导出小抄</span></span></div>
<div class="toolbar"><span class="k">教学路径筛选</span><span class="pill gold">全部</span><span class="pill plain">已学</span><span class="pill plain">在学</span><span class="pill plain">跳过</span><span class="pill plain">待补</span>
  <span class="dim t12" style="margin-left:auto">左页总库只读 · 右页个人笔记可写</span></div>'''
    left = '''
<div style="padding:16px 22px;min-height:0;overflow:hidden;display:flex;flex-direction:column;gap:12px">
  <div class="row between"><span class="k">总库只读 · 知识总结卡</span><span class="row" style="gap:6px"><span class="pill plain">v3</span><span class="pill ok">已通过</span></span></div>
  <div class="card">
    <div class="kv"><span class="k2">出处签</span><span class="v2">A 级 · 自编示例 · 已核验 · 哈希 9f2c…a41d（示意）</span></div>
    <div class="hr"></div>
    <p class="t135"><b>概念定义</b>　系统不受外力或所受外力之和为零时，总动量保持不变。先选系统，再判受力。</p>
    <p class="mono" style="font-size:12.5px;color:var(--ink-2);margin-bottom:8px">m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′　·　ΣF外 = 0</p>
    <p class="t135"><b>适用条件</b>　内力远大于外力时可近似成立；碰撞、爆炸、反冲。碰撞后粘在一起时机械能不守恒。</p>
    <p class="t135" style="margin-bottom:0"><b>常见误区</b>　把「内力远大于外力」当成「系统合外力为零」；漏判地面摩擦；不规定正方向。</p>
  </div>
  <div class="card">
    <div class="row between"><span class="k">典型例题 · 自编示例</span><span class="pill plain">q_9f3c</span></div>
    <p class="t135 mt2">光滑水平面上，2 kg 的 A 以 3 m/s 撞上静止的 1 kg 的 B，碰后两物共速。求共速大小。</p>
    <span class="note-line info" style="display:block;padding:5px 9px;font-size:11px">参考解析，非高考评分口径（本题无评分细则，不给分）</span>
    <div class="lst mt2">
      <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">取 A、B 为系统，水平方向合外力为零</div><div class="t2">先选系统，再判受力</div></div></div>
      <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">碰后共速，列动量守恒式：2×3 = (2+1)v</div><div class="t2">规定向右为正</div></div></div>
      <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">解得 v = 2 m/s</div><div class="t2">结果与单位齐全</div></div></div>
    </div>
    <div class="row wrap mt2" style="gap:6px"><span class="btn xs btn-off">加入选题单 · 概念扩展</span><span class="btn xs btn-off">提交把关台</span><span class="sub" style="font-size:11px">未连接服务端，暂不能提交总库改动；只读</span></div>
  </div>
</div>'''
    right = '''
<div style="padding:13px 22px;min-height:0;overflow:hidden;display:flex;flex-direction:column;gap:9px">
  <div class="row between"><span class="k">个人笔记 · 可写</span><span class="row" style="gap:6px"><span class="pill plain">只存本地</span><span class="dim t12">30 天历史版本</span></span></div>
  <div class="card m">
    <div class="row between"><span class="sub">笔记 1 · 今天 22:12</span><span class="pill plain">草稿</span></div>
    <p class="note-body">做题前先写出系统，再判受力。系统选错，后面全错。</p>
  </div>
  <div class="card m">
    <div class="row between"><span class="sub">笔记 2 · 昨天 21:14</span><span class="pill plain">个人</span></div>
    <p class="note-body">碰撞后粘在一起动能转内能，机械能不守恒，不能直接套机械能守恒式。</p>
  </div>
  <div class="row" style="gap:10px;align-items:stretch">
    <div class="card m grow" style="flex:1 1 0;min-width:0"><span class="k">附件 · 受力示意（自绘 SVG）</span>
      <svg viewBox="0 0 200 58" style="width:100%;height:46px;margin-top:4px" fill="none" stroke="#c8d5f4" stroke-width="1.5" stroke-linecap="round">
        <path d="M8 48h184"/><rect x="46" y="24" width="44" height="24"/><rect x="112" y="24" width="44" height="24"/>
        <path d="M92 36h18M110 36l-6-4M110 36l-6 4"/><path d="M68 24V10M68 10l-4 6M68 10l4 6"/>
      </svg>
      <span class="sub">fig-01.svg · 本地附件</span></div>
    <div class="card m grow" style="flex:1 1 0;min-width:0"><span class="k">附件 · 采分点对照表</span>
      <div class="tbl-wrap mt2"><table class="tbl"><thead><tr><th style="white-space:nowrap">采分点</th><th style="white-space:nowrap">分值</th></tr></thead><tbody><tr><td style="white-space:nowrap">判定合外力</td><td class="num">2</td></tr><tr><td style="white-space:nowrap">列守恒式</td><td class="num">2</td></tr><tr><td style="white-space:nowrap">结果与单位</td><td class="num">1</td></tr></tbody></table></div></div>
  </div>
  <div class="card m" style="border-color:rgba(183,156,255,.35)">
    <div class="row between"><span class="pill violet">AI 生成</span><span class="sub">问派蒙 · 改这段 · diff 预览 · 草稿 · 未应用</span></div>
    <div class="diff mt2">
      <div class="ln del"><span class="sg">−</span><span class="tx">做题时先想公式，再判断能不能用。</span></div>
      <div class="ln add"><span class="sg">＋</span><span class="tx">做题时先选系统、再判受力。系统选错，后面全错。</span></div>
      <div class="ln add"><span class="sg">＋</span><span class="tx">写「系统」时把研究对象写全：两个木块看成一个系统，地面摩擦是外力。</span></div>
    </div>
    <p class="sub" style="margin:5px 0 0">依据：知识总结 · 适用条件一条；Q-0107（自编示例）出处签</p>
    <div class="btn-row fill mt2" style="gap:6px"><span class="btn sm btn-ghost">只留草稿</span><span class="btn sm btn-ghost">撤销</span><span class="btn sm btn-primary">确认应用</span></div>
  </div>
  <div class="card m" style="border-style:dashed;padding:8px 12px"><div class="row between"><span class="sub">写点什么，或选中一段让问派蒙改</span><span class="dim t12">个人笔记</span></div></div>
</div>'''
    content = head + '''
<div style="flex:1 1 auto;min-height:0;display:grid;grid-template-columns:1fr 1px 1fr">
''' + left + '''
  <div style="background:var(--line);position:relative"><span style="position:absolute;left:-1px;top:46%;width:3px;height:3px;border-radius:50%;background:var(--gold)" title="当前对象"></span></div>
''' + right + '''
</div>'''
    return d_win("电脑端笔记页", "电脑端笔记页", content,
                 ["本地档案 · 未连接服务端", "问派蒙 · 本地 API 已配置", "AI 修改只存本地，可手动上传", "左页只读 · 右页可写"],
                 conn="未连接服务端")


# ------------------------------------------------------------------ D-04 问派蒙侧栏
def d04():
    head = '''
<div class="main-head"><span class="crumb">学习 / 电脑端笔记页 /</span><h3>动量守恒</h3><span class="pill gold">在学</span>
  <span class="tools"><span class="btn sm btn-off">加入选题单 · 概念扩展</span><span class="btn sm btn-off">去组卷 · 概念扩展</span><span class="pill violet">问派蒙 · 已展开</span></span></div>'''
    left = '''
<div style="padding:16px 22px;min-height:0;overflow:hidden;display:flex;flex-direction:column;gap:10px">
  <div class="row between"><span class="k">被问页面 · 个人笔记（选中内容高亮）</span><span class="btn xs btn-violet">就这个问</span></div>
  <div class="card">
    <div class="row between"><span class="k">笔记 2 · 昨天 21:14 · 个人</span><span class="pill plain">个人</span></div>
    <p class="note-body">碰撞后粘在一起动能转内能，<span style="background:rgba(183,156,255,.18);border-bottom:1px solid var(--violet);padding:1px 3px">机械能不守恒，不能直接套机械能守恒式</span>。</p>
  </div>
  <div class="card">
    <div class="row between"><span class="k">笔记 1 · 今天 22:12 · 草稿</span><span class="pill plain">草稿</span></div>
    <p class="note-body">做题前先写出系统，再判受力。系统选错，后面全错。</p>
  </div>
  <div class="card m" style="border-style:dashed"><span class="sub">写点什么，或选中一段让问派蒙改</span><span class="inp sm mt2" style="color:var(--dim);display:block">在这里写个人笔记…</span></div>
  <div class="card m">
    <span class="k">这条侧栏怎么用</span>
    <div class="row wrap mt2" style="gap:6px"><span class="pill plain">右侧常驻栏 380px</span><span class="pill plain">可收成 44px 窄条</span><span class="pill plain">快捷键呼出</span><span class="pill plain">右键选中内容 → 就这个问</span></div>
    <p class="sub" style="margin:8px 0 0">未连接 AI 时：侧栏顶部固定一条降级提示「未连接 AI · 可在设置里配置本地 API」，入口不隐藏、个人笔记仍可写；AI 只改个人数据，总库改动走「提交把关台」。</p>
  </div>
</div>'''
    paimon = '''
<div class="paimon" style="width:auto;border-left:1px solid var(--line)">
  <div class="paimon-head"><span class="ttl">问派蒙</span><span class="pill violet">AI 已配置 · 本地 API</span><span class="row" style="margin-left:auto;gap:6px"><span class="iconbtn sm" title="收成 44px 窄条">›</span></span></div>
  <div class="paimon-body">
    <div class="row wrap" style="gap:6px"><span class="chip">动量守恒 · 知识总结第 2 段 <span class="x">×</span></span><span class="chip">我的笔记 · 笔记 2 <span class="x">×</span></span><span class="chip" style="border-style:dashed">＋ 加上下文</span></div>
    <div class="note-line info" style="font-size:11px">仅发送所选上下文；云端接口首次 / 切换时提示出网；AI 只改个人数据，总库改动走「提交把关台」。</div>
    <div class="bubble me">
      <div class="meta">「机械能不守恒，不能直接套机械能守恒式」</div>
      这句话对不对？为什么动能定理还能用？
    </div>
    <div class="bubble ai">
      <div class="meta"><span class="pill violet">AI 生成</span><span>参考解析，非高考评分口径</span></div>
      动能定理的量是<b>单个物体</b>的动能变化，外力远大于内力时可用；动量守恒看的是<b>系统总动量</b>，内力在系统里互相抵消。粘在一起时动能转内能，机械能不守恒，但动量仍然守恒。
      <div class="basis">依据：星点「动量守恒」知识总结 · 适用条件一条；出处签 自编示例 · 标注：推断</div>
    </div>
    <div class="btn-row" style="gap:6px"><span class="btn xs btn-violet">＋ 增补知识</span><span class="btn xs btn-violet">拆题</span><span class="btn xs btn-violet">改笔记</span><span class="btn xs btn-violet">出变式</span></div>
    <div class="btn-row" style="gap:6px"><span class="btn xs btn-ghost">写入个人笔记</span><span class="btn xs btn-off">提交把关台 · 未连接服务端</span></div>
  </div>
  <div class="paimon-foot"><div class="inputbar" style="border-top:0;padding:8px 12px"><span class="iconbtn">''' + MIC_SVG + '''</span><span class="inp" style="color:var(--dim);flex:1 1 auto;padding:7px 10px">问派蒙，或先选一段文字</span><span class="iconbtn">''' + SEND_SVG + '''</span></div></div>
</div>'''
    content = head + '''
<div style="flex:1 1 auto;min-height:0;display:grid;grid-template-columns:1fr 380px">
''' + left + paimon + '''
</div>'''
    return d_win("电脑端笔记页 · 问派蒙侧栏", "电脑端笔记页", content,
                 ["本地档案 · 未连接服务端", "问派蒙 · 本地 API 已配置", "AI 修改只存本地，可手动上传", "未连接 AI 时入口不隐藏"],
                 conn="未连接服务端")


# ------------------------------------------------------------------ D-05 数据上传 / 导入
def d05():
    head = '''
<div class="main-head"><span class="crumb">数据处理 /</span><h3>数据上传 / 导入</h3>
  <span class="tools"><span class="pill plain">POST /api/v1/assets</span><span class="pill plain">POST /api/v1/ingest/batches</span><span class="pill plain">POST …/batches/{id}/pages</span></span></div>'''
    col1 = '''
<div class="panel m">
  <div class="section-h"><h4>上传区</h4><span class="more">拖拽或选文件</span></div>
  <div class="empty" style="padding:12px 12px">把答卷照片或 PDF 拖到这里
    <div class="sub mt2">jpeg · png · webp · pdf　单文件 ≤ 20 MiB</div>
    <div class="nx"><span class="btn sm btn-ghost">选文件</span></div>
  </div>
  <span class="k mt3" style="display:block">文件队列</span>
  <div class="lst mt2">
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">自编第 1 页.jpg</div><div class="t2">已归档 · sha256 9f2c…a41d · 1.4 MiB</div></div><span class="pill ok">201</span></div>
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">自编第 2 页.jpg</div><div class="t2">内容相同，已复用 · 不重复存盘</div></div><span class="pill plain">200</span></div>
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">自编第 3 页.jpg</div><div class="t2">上传中 62%</div><div class="bar mt2" style="width:140px"><i style="width:62%"></i></div></div><span class="pill sky">上传中</span></div>
    <div class="row2"><span class="dot danger" style="margin-top:6px"></span><div class="tx"><div class="t1">自编第 4 页.bmp</div><div class="t2">类型不在白名单，选文件时就拦下，未上传</div></div><span class="pill danger">415</span></div>
    <div class="row2"><span class="dot danger" style="margin-top:6px"></span><div class="tx"><div class="t1">自编整卷.pdf</div><div class="t2">超过 20 MiB 上限</div></div><span class="pill danger">413</span></div>
  </div>
  <div class="note-line info mt2">内容寻址：同 sha256 已存在返回 200 并复用同一资产，不重复存盘。</div>
</div>'''
    col2 = '''
<div class="panel m">
  <div class="section-h"><h4>导入包</h4><span class="more">manifest 校验 → dry-run → 正式导入</span></div>
  <div class="lst">
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">manifest.schema.json 校验</div><div class="t2">通过 · 12 个字段齐全 · 自编示例包</div></div><span class="pill ok">通过</span></div>
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">dry-run 预演</div><div class="t2">将新增 2 题 · 更新 1 题 · 冲突 0</div></div><span class="pill ok">已完成</span></div>
    <div class="row2"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">旧口径内容哈希</div><div class="t2">需 --rehash 重算，否则去重口径不一致</div></div><span class="pill warn">待处理</span></div>
  </div>
  <div class="btn-row mt2" style="gap:6px"><span class="btn sm btn-primary">正式导入</span><span class="btn sm btn-ghost">重跑 dry-run</span><span class="btn sm btn-ghost">--rehash</span></div>
  <div class="why">「正式导入」需先过 manifest 校验与 dry-run，未过时置灰。导入包走 tools/import_template/ CLI，无 HTTP API。</div>
  <div class="hr"></div>
  <span class="k">会拦下来的前置校验</span>
  <div class="lst mt2">
    <div class="row2"><span class="pill danger">415</span><div class="tx"><div class="t1">类型不在白名单</div><div class="t2">UNSUPPORTED_MEDIA_TYPE · 选文件时就拦</div></div></div>
    <div class="row2"><span class="pill danger">413</span><div class="tx"><div class="t1">单文件超过 20 MiB</div><div class="t2">PAYLOAD_TOO_LARGE · Q1_MAX_UPLOAD_BYTES 可配</div></div></div>
    <div class="row2"><span class="pill warn">422</span><div class="tx"><div class="t1">空文件</div><div class="t2">EMPTY_UPLOAD</div></div></div>
    <div class="row2"><span class="pill danger">500</span><div class="tx"><div class="t1">资产损坏</div><div class="t2">ASSET_CORRUPTED</div></div></div>
    <div class="row2"><span class="pill warn">409</span><div class="tx"><div class="t1">批内页面重复</div><div class="t2">INGEST_PAGE_DUPLICATE</div></div></div>
  </div>
</div>'''
    col3 = '''
<div class="panel m">
  <div class="section-h"><h4>批次 · 三层结构</h4><span class="more">bat_1a2b · GET /api/v1/ingest/batches/{id}</span></div>
  <div class="lst">
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">自编第 1 章答卷</div><div class="t2">open → processing · 物理 · 3 页 · 5 条目</div></div><span class="pill sky">处理中</span></div>
    <div class="row2" style="padding-left:16px"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">第 1 页 · uploaded → recognized</div><div class="t2">2 条目 · 识别器 mock</div></div><span class="pill plain">已识别</span></div>
    <div class="row2" style="padding-left:16px"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">第 2 页 · recognized</div><div class="t2">2 条目 · 待校对</div></div><span class="pill gold">待校对</span></div>
    <div class="row2" style="padding-left:16px"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">第 3 页 · failed</div><div class="t2">RECOGNITION_FAILED · 页面与任务已落库</div></div><span class="btn xs btn-ghost">重试</span></div>
    <div class="row2" style="padding-left:32px"><span class="dot gold" style="margin-top:6px"></span><div class="tx"><div class="t1">条目 2 · edited</div><div class="t2">已校对 · version 2</div></div><span class="btn xs btn-ghost">进工位</span></div>
    <div class="row2" style="padding-left:32px"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">条目 1 · submitted</div><div class="t2">已锁定 · 只读 + 锁标</div></div><span class="pill plain">锁定</span></div>
  </div>
  <div class="note-line mt2">页面 queued / recognizing 两态在当前同步识别路径下不会停留（概念扩展）。</div>
  <div class="d-grid mt2" style="grid-template-columns:1fr 1fr 1fr;gap:8px">
    <div class="card s"><span class="k">页</span><b class="mono t16" style="display:block">3</b><span class="sub">已识别 1</span></div>
    <div class="card s"><span class="k">条目</span><b class="mono t16" style="display:block">5</b><span class="sub">待校对 2</span></div>
    <div class="card s"><span class="k">已锁定</span><b class="mono t16" style="display:block">1</b><span class="sub">submitted</span></div>
  </div>
</div>'''
    content = head + '''
<div class="d-pad" style="display:grid;grid-template-columns:1.12fr 1fr 1fr;gap:14px;align-items:start">
''' + col1 + col2 + col3 + '''
</div>'''
    return d_win("数据上传 / 导入", "数据上传 / 导入", content,
                 ["本地档案 · 已连接服务端", "当前批次 bat_1a2b · 3 页 · 5 条目", "内容寻址资产 · 同内容复用", "白名单 jpeg / png / webp / pdf · ≤ 20 MiB"])


# ------------------------------------------------------------------ D-06 录入校对工位
def d06():
    head = '''
<div class="main-head"><span class="crumb">数据处理 / 录入校对工位 /</span><h3>bat_1a2b · 第 2 页 · 条目 2</h3>
  <span class="tools"><span class="pill gold">已校对</span><span class="pill plain">version 2</span><span class="btn sm btn-ghost">上一条</span><span class="btn sm btn-ghost">下一条</span></span></div>
<div class="flowbar">
  <span class="st2 done"><i></i>批次</span><span class="ln2"></span>
  <span class="st2 done"><i></i>页面</span><span class="ln2"></span>
  <span class="st2 done"><i></i>识别</span><span class="ln2"></span>
  <span class="st2 cur"><i></i>条目</span><span class="ln2"></span>
  <span class="st2"><i></i>待审</span><span class="ln2"></span>
  <span class="st2"><i></i>决定</span><span class="ln2"></span>
  <span class="st2"><i></i>审计</span>
</div>'''
    left = '''
<div class="panel m">
  <div class="section-h"><h4>原图对照</h4><span class="more">第 2 页 / 共 3 页</span></div>
  <div class="paper" style="height:208px">
    <span class="ln3" style="top:34px;width:42%"></span><span class="ln3" style="top:58px;width:56%"></span><span class="ln3" style="top:82px;width:38%"></span>
    <span class="hand" style="left:14%;top:112px;width:46%"></span><span class="hand" style="left:14%;top:132px;width:58%"></span>
    <span class="ln3" style="top:166px;width:50%"></span><span class="ln3" style="top:188px;width:34%"></span>
    <span class="box" style="position:absolute;left:8%;top:100px;right:8%;height:56px;border:1.5px solid var(--gold);border-radius:4px"></span>
    <span class="tagbox" style="position:absolute;left:8%;top:82px;padding:1px 6px;border-radius:4px;background:var(--gold);color:#1a1408;font-size:10px;font-weight:700">题 2 · 人工框选</span>
    <span class="mask" style="position:absolute;left:50%;top:8px;transform:translateX(-50%);white-space:nowrap">姓名班级 · 录入时已切掉</span>
  </div>
  <div class="note-line mt2" style="font-size:11px">识别器：mock · 置信度 0.00 · bbox=null<br>题号框没有服务端坐标，由人工拖出并如实标注「人工框选」；姓名班级位置固定打码，不提供「显示原文」。</div>
  <div class="lst mt2">
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1">题 1</div><div class="t2">已提交 · 锁定</div></div><span class="pill plain">锁定</span></div>
    <div class="row2" style="background:rgba(255,217,138,.06);border-radius:8px;padding-left:6px;padding-right:6px"><span class="dot gold" style="margin-top:6px"></span><div class="tx"><div class="t1">题 2</div><div class="t2">已校对 · 当前</div></div><span class="pill gold">当前</span></div>
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">题 3</div><div class="t2">待校对 · 字段圆点全亮</div></div><span class="pill sky">待校对</span></div>
  </div>
</div>'''
    mid = '''
<div class="panel m">
  <div class="section-h"><h4>结构化字段</h4><span class="more">PATCH /api/v1/ingest/items/{id} · 按 payload 真实字段顺序</span></div>
  <div class="field"><span class="lb">题干 stem.text<span class="need">必填</span><span class="need-dot done"></span></span>
    <span class="inp sm">自编示例：光滑水平面上，质量 2 kg 的 A 以 3 m/s 撞上静止的 1 kg 的 B，碰后两物共速。求共速大小。</span></div>
  <div class="row" style="gap:10px;align-items:flex-start;margin-top:7px">
    <div class="field grow"><span class="lb">公式 stem.latex<span class="need-dot done"></span></span><span class="inp sm mono">m_1 v_1 = (m_1 + m_2) v</span></div>
    <div class="field" style="flex:0 0 120px"><span class="lb">图 stem.figure_refs<span class="need-dot done"></span></span><span class="inp sm mono">fig_7c1e</span></div>
  </div>
  <div class="row" style="gap:10px;align-items:flex-start;margin-top:7px">
    <div class="field grow"><span class="lb">选项 options<span class="need-dot done"></span></span><span class="inp sm">A 1 m/s　B 2 m/s　C 3 m/s　D 4 m/s</span></div>
    <div class="field" style="flex:0 0 118px"><span class="lb">答案 answer<span class="need">必填</span><span class="need-dot done"></span></span><span class="inp sm">B</span></div>
  </div>
  <div class="field" style="margin-top:7px"><span class="lb">解析 analysis.steps<span class="need-dot done"></span></span><span class="inp sm">1 选系统与正方向；2 列出动量守恒式；3 代入求 v</span></div>
  <div class="field" style="margin-top:7px"><span class="lb">评分细则 rubric.scoring_points<span class="need-dot"></span></span><span class="inp sm" style="color:var(--warn)">未填 · 提交时会拦（服务端必填口径）</span></div>
  <div class="field" style="margin-top:7px"><span class="lb">知识点 / 题型 / 思考方式 / 素养<span class="need-dot done"></span></span>
    <div class="row wrap" style="gap:5px"><span class="pill gold">动量守恒</span><span class="pill gold">碰撞</span><span class="pill plain">计算</span><span class="pill plain">守恒思想</span><span class="pill plain">模型建构</span><span class="pill plain">＋</span></div></div>
  <div class="row" style="gap:10px;align-items:flex-start;margin-top:7px">
    <div class="field grow"><span class="lb">难度 difficulty<span class="need-dot done"></span></span><span class="inp sm">basic · 基础</span></div>
    <div class="field grow"><span class="lb">归属 ownership<span class="need-dot done"></span></span><span class="inp sm">local · 本地</span></div>
  </div>
  <div class="field" style="margin-top:7px"><span class="lb">出处签 sources<span class="need-dot done"></span></span>
    <div class="row wrap" style="gap:5px"><span class="pill">A 级 · 自编示例 · 定位：第 2 页 / 题 2</span><span class="pill plain">＋</span></div></div>
  <div class="field locked" style="margin-top:7px"><span class="lb">状态 status<span class="hint">只读 · 状态只能经把关台流转（PATCH 传 status 一律 422）</span></span>
    <span class="inp sm">edited · 已校对</span></div>
</div>'''
    right = '''
<div class="panel m tight" style="padding:10px 12px">
  <div class="section-h"><h4>校验提示</h4><span class="more">两组分开</span></div>
  <span class="k">服务端会拦（现状已有）</span>
  <div class="lst mt2">
    <div class="row2"><span class="dot danger" style="margin-top:6px"></span><div class="tx"><div class="t1">缺必填字段</div><div class="t2">422 INGEST_PAYLOAD_INCOMPLETE · 只回字段名</div></div></div>
    <div class="row2"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">内容重复</div><div class="t2">409 QUESTION_DUPLICATE · 条目不变，给 existing_id</div></div></div>
    <div class="row2"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">条目已锁定</div><div class="t2">409 INGEST_ITEM_LOCKED · submitted 后只读</div></div></div>
    <div class="row2"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">条目已丢弃</div><div class="t2">409 INGEST_ITEM_DISCARDED · 不可改不可提交</div></div></div>
  </div>
  <span class="k mt2" style="display:block">本地预检（概念扩展，服务端尚无）</span>
  <div class="lst mt2">
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">LaTeX 渲染失败</div><div class="t2">m_1 v_1 未闭合</div></div></div>
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">超纲检查</div><div class="t2">知识点不在本册教学路径内</div></div></div>
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">AI 生成标注缺失</div><div class="t2">ai_info.generated=true 但无依据</div></div></div>
    <div class="row2"><span class="dot sky" style="margin-top:6px"></span><div class="tx"><div class="t1">采分点分值与总分不符</div><div class="t2">2 + 1 ≠ 4</div></div></div>
  </div>
  <div class="note-line mt2">提交前不完整字段：<b style="font-family:var(--mono);font-weight:400">rubric.scoring_points</b></div>
  <div class="btn-row fill mt2" style="gap:6px"><span class="btn sm btn-ghost">保存校对</span><span class="btn sm btn-danger">丢弃条目</span></div>
  <span class="btn btn-primary block mt2" style="padding:8px 14px;font-size:13px">提交审核</span>
  <div class="why">提交后单事务建草稿题 → pending_review（version=2）→ 写审计 → 条目锁定。需另一位管理员审核。</div>
</div>'''
    content = head + '''
<div class="d-pad" style="padding-top:8px;display:grid;grid-template-columns:318px 1fr 300px;gap:14px;align-items:start">
''' + left + mid + right + '''
</div>'''
    return d_win("录入校对工位", "录入校对工位", content,
                 ["本地档案 · 已连接服务端", "识别器 mock · 置信度 0.00 · bbox=null", "条目 2/3 · 已校对 · version 2", "流程条是位置指示，不能跳站改状态"])


# ------------------------------------------------------------------ D-07 把关台审核
def d07():
    head = '''
<div class="main-head"><span class="crumb">数据处理 /</span><h3>把关台 · 待审列表 + 决定面板</h3>
  <span class="tools"><span class="pill plain">当前账号 admin · 阿星（虚构）</span><span class="btn sm btn-ghost">刷新</span></span></div>
<div class="toolbar">
  <span class="k">对象类型</span><span class="pill gold">全部 3</span><span class="pill plain">source</span><span class="pill plain">knowledge_node</span><span class="pill plain">question</span><span class="pill plain">question_type</span><span class="pill plain">rubric</span>
  <span class="k" style="margin-left:10px">状态</span><span class="pill gold">待审</span><span class="pill plain">草稿</span><span class="pill plain">通过</span><span class="pill plain">修改后通过</span><span class="pill plain">驳回</span><span class="pill plain">下架</span><span class="pill plain" style="opacity:.55">存疑（只读占位）</span>
</div>'''
    left = '''
<div style="display:flex;flex-direction:column;gap:14px">
  <div class="panel m">
    <div class="section-h"><h4>待审列表</h4><span class="more">GET /api/v1/reviews/pending · 只回 5 个字段</span></div>
    <div class="note-line">「存疑」筛选为只读占位：服务端尚无存疑状态，选中后列表为空；存疑点先记在审核意见里。</div>
    <div class="tbl-wrap mt2"><table class="tbl"><thead><tr><th>类型</th><th>ID</th><th>版本</th><th>更新时间</th><th>摘要</th></tr></thead><tbody>
      <tr class="on"><td><span class="pill gold">question</span></td><td class="id">q_2b7e…c09f</td><td class="num">2</td><td class="num">12-29 21:40</td><td><span style="color:var(--dim);border-bottom:1px dashed var(--dim)">摘要待补</span></td></tr>
      <tr><td><span class="pill">question</span></td><td class="id">q_7d1a…e52b</td><td class="num">2</td><td class="num">12-29 21:12</td><td><span style="color:var(--dim);border-bottom:1px dashed var(--dim)">摘要待补</span></td></tr>
      <tr><td><span class="pill">knowledge_node</span></td><td class="id">kn_5e6f</td><td class="num">4</td><td class="num">12-29 18:03</td><td><span style="color:var(--dim);border-bottom:1px dashed var(--dim)">摘要待补</span></td></tr>
    </tbody></table></div>
    <div class="why">现状 GET /reviews/pending 只回 target_type / target_id / status / version / updated_at；标题摘要待 S3-A 补字段（未就绪显示「摘要待补」）。</div>
    <div class="hr"></div>
    <span class="k">对象详情（另取一次）</span>
    <div class="kv mt2"><span class="k2">审核版本</span><span class="v2 mono">v2（由审计链维护）</span></div>
    <div class="kv"><span class="k2">版次</span><span class="v2">自编示例 · 第 2 版（TEXT 版次串）</span></div>
    <div class="kv"><span class="k2">提交人</span><span class="v2">小光（虚构）· member</span></div>
    <div class="kv"><span class="k2">出处签</span><span class="v2">A 级 · 自编示例 · local_only</span></div>
  </div>
  <div class="panel m">
    <div class="section-h"><h4>置灰口径 · 点击之前就说明</h4><span class="more">非 admin / 自审 / 非法流转</span></div>
    <div class="lst">
      <div class="row2"><span class="pill plain">非 admin</span><div class="tx"><div class="t1">仅管理员可决定（403 <span class="mono">FORBIDDEN</span>）</div><div class="t2">通过 / 修改后通过 / 驳回 / 下架全部置灰；撤回本人提交保持可点</div></div></div>
      <div class="row2"><span class="pill warn">自审</span><div class="tx"><div class="t1">你是这条的提交人。自审被拒（<span class="mono">SELF_REVIEW_FORBIDDEN</span>）</div><div class="t2">请换一位管理员，或先撤回；取不到提交人时不猜，按钮保持可点并接受 403 后翻成中文</div></div></div>
      <div class="row2"><span class="pill plain">非法流转</span><div class="tx"><div class="t1">从「通过」到「驳回」不允许（409 <span class="mono">INVALID_STATUS_TRANSITION</span>）</div><div class="t2">不改状态、不写审计；刷新后重试</div></div></div>
    </div>
  </div>
</div>'''
    right = '''
<div class="panel m">
  <div class="section-h"><h4>决定面板</h4><span class="more">按钮可用性 = 角色 + 是否提交人 + 当前状态</span></div>
  <div class="rulebar"><b>①</b>审核人不能是提交人<b>②</b>只有待审可决定<b>③</b>每步写审计<b>④</b>只有管理员可决定 / 下架</div>
  <div class="wf mt2">
    <span class="s3 cur"><i></i>待审</span><span class="l3"></span>
    <span class="s3"><i></i>通过 / 修改后通过 / 驳回</span><span class="l3"></span>
    <span class="s3"><i></i>下架（仅对已通过内容）</span>
  </div>
  <div class="btn-row fill mt2" style="gap:6px"><span class="btn btn-primary grow">通过</span><span class="btn btn-ghost grow">修改后通过</span><span class="btn btn-danger grow">驳回</span><span class="btn btn-off grow">存疑下架</span></div>
  <div class="why">「存疑下架（概念扩展）」置灰：现状仅支持对已通过内容下架（archive：approved / approved_with_changes → archived）；存疑点写进审核意见。当前视角：admin 阿星，不是提交人，状态 = 待审 → 通过 / 修改后通过 / 驳回可用。</div>
  <div class="field mt3"><span class="lb">审核意见<span class="hint">2000 字符上限</span></span>
    <span class="inp" style="min-height:54px;display:block;white-space:pre-wrap">第 3 步解析缺「为什么碰后共速」一句，补上再发；彩分点 4 的分值说明与总分口径请核对。</span></div>
  <div class="row wrap mt2" style="gap:6px"><span class="pill plain">＋ 插入存疑点模板</span><span class="pill plain">＋ 插入补依据模板</span><span class="dim t12" style="margin-left:auto">0 / 2000</span></div>
  <div class="hr"></div>
  <span class="k">审计时间线 · GET /api/v1/reviews/audit-logs</span>
  <div class="tl mt2">
    <div class="ev cur"><div class="t">submit_review · pending</div><div class="m">提交人 小光 · 12-29 21:40 · v1 → v2 · target_version 2</div></div>
    <div class="ev"><div class="t">approve · approved</div><div class="m">审核人 阿星 · 12-28 10:02 · v1 → v2 · target_version 2</div></div>
    <div class="ev"><div class="t">withdraw · not_applicable</div><div class="m">提交人 小光 · 12-27 19:20 · pending_review → draft</div></div>
  </div>
</div>'''
    content = head + '''
<div class="d-pad" style="display:grid;grid-template-columns:1.08fr 1fr;gap:14px;align-items:start">
''' + left + right + '''
</div>'''
    return d_win("把关台", "把关台", content,
                 ["本地档案 · 已连接服务端", "当前账号 admin · 阿星（虚构）", "决定 / 下架仅 admin；自审 403 SELF_REVIEW_FORBIDDEN", "每步写审计"])


# ------------------------------------------------------------------ D-08 批阅台
def d08():
    head = '''
<div class="main-head"><span class="crumb">学习 / 批阅台 /</span><h3>答卷 · 自编第 1 章 · 第 2 题</h3><span class="pill gold">待审</span>
  <span class="tools"><span class="btn sm btn-ghost">重新切题</span><span class="btn sm btn-ghost">逐点核对</span><span class="btn sm btn-ghost">生成批阅笺</span><span class="btn sm btn-ghost">下一题</span><span class="pill plain">自编示例</span></span></div>
<div class="flowbar">
  <span class="st2 done"><i></i>拍答卷</span><span class="ln2"></span><span class="st2 done"><i></i>切题</span><span class="ln2"></span>
  <span class="st2 done"><i></i>识别校对</span><span class="ln2"></span><span class="st2 cur"><i></i>逐采分点</span><span class="ln2"></span>
  <span class="st2"><i></i>批阅笺</span><span class="ln2"></span><span class="st2"><i></i>回写回响</span>
</div>'''
    left = '''
<div class="panel m">
  <div class="section-h"><h4>答卷照片 + 识别文本</h4><span class="more">可校对</span></div>
  <div class="paper" style="height:176px">
    <span class="ln3" style="top:28px;width:44%"></span><span class="ln3" style="top:50px;width:58%"></span>
    <span class="hand" style="left:14%;top:76px;width:48%"></span><span class="hand" style="left:14%;top:96px;width:60%"></span><span class="hand" style="left:14%;top:116px;width:36%"></span>
    <span class="hand" style="left:14%;top:142px;width:52%"></span><span class="hand" style="left:14%;top:160px;width:40%"></span>
    <span class="box" style="position:absolute;left:8%;top:64px;right:8%;height:70px;border:1.5px solid var(--gold);border-radius:4px"></span>
    <span class="tagbox" style="position:absolute;left:8%;top:46px;padding:1px 6px;border-radius:4px;background:var(--gold);color:#1a1408;font-size:10px;font-weight:700">第 2 题</span>
    <span class="mask" style="position:absolute;left:50%;top:6px;transform:translateX(-50%)">署名 · 录入时已切掉</span>
  </div>
  <span class="k mt2" style="display:block">识别文本 · 逐行可编辑</span>
  <div class="lst mt2">
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1 mono" style="font-size:12px">解：取两物为系统，水平方向不受外力</div><div class="t2">已校对</div></div><span class="pill ok">已校对</span></div>
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1 mono" style="font-size:12px">规定向右为正</div><div class="t2">已校对</div></div><span class="pill ok">已校对</span></div>
    <div class="row2" style="background:rgba(255,184,92,.06);border-radius:8px;padding-left:6px;padding-right:6px"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1 mono" style="font-size:12px;border-bottom:1px dashed var(--warn)">2 × 3 = (2 + 1) v</div><div class="t2">识别不确定 · 存疑 · 已高亮到照片位置</div></div><span class="pill warn">存疑</span></div>
    <div class="row2"><span class="dot ok" style="margin-top:6px"></span><div class="tx"><div class="t1 mono" style="font-size:12px">v = 2 m/s</div><div class="t2">已校对 · 单位齐全</div></div><span class="pill ok">已校对</span></div>
  </div>
  <div class="why">识别不确定处用 warn 虚线下划线标出并高亮到照片对应位置；不自动定稿。</div>
</div>'''
    mid = '''
<div class="panel m">
  <div class="section-h"><h4>评分细则 · 逐采分点</h4><span class="more">绑定版本 v2</span></div>
  <div class="row wrap" style="gap:6px"><span class="pill">来源：推导 · 自编示例</span><span class="pill plain">细则 v2 · 已人工审核</span><span class="pill plain">总分 8</span></div>
  <div class="tbl-wrap mt2"><table class="tbl"><thead><tr><th>采分点</th><th>分值</th><th>状态</th><th>得分</th></tr></thead><tbody>
    <tr><td>判定系统合外力为零</td><td class="num">2</td><td><span class="st"><span class="dot ok"></span>命中</span></td><td class="num">2</td></tr>
    <tr><td>标明正方向</td><td class="num">1</td><td><span class="st"><span class="dot ok"></span>命中</span></td><td class="num">1</td></tr>
    <tr class="on"><td>列出动量守恒式</td><td class="num">2</td><td><span class="st"><span class="dot warn"></span>存疑</span></td><td class="num">—</td></tr>
    <tr><td>碰后共速的说明</td><td class="num">2</td><td><span class="st"><span class="dot danger"></span>未命中</span></td><td class="num">0</td></tr>
    <tr><td>结果与单位</td><td class="num">1</td><td><span class="st"><span class="dot ok"></span>命中</span></td><td class="num">1</td></tr>
  </tbody></table></div>
  <div class="note-line mt2">存疑行必须人工定夺才能定稿，AI 不硬判；无评分细则的题：整栏降级为「参考解析，非高考评分口径」，不给分、不显示总分。</div>
  <span class="k mt2" style="display:block">存疑行 · 我来定</span>
  <div class="card s mt2">
    <div class="row between"><span class="t135">列出动量守恒式 · 2 分</span><span class="pill violet">AI 生成 · 待复核</span></div>
    <p class="t135" style="margin:4px 0 6px">我的作答写的是 2×3 = (2+1)v，形式上是守恒式，但漏了「碰后共速」的说明。给满分还是部分分？</p>
    <div class="btn-row fill" style="gap:6px"><span class="btn xs btn-goldline">给 2 分</span><span class="btn xs btn-ghost">给 1 分</span><span class="btn xs btn-ghost">给 0 分</span><span class="btn xs btn-ghost">标存疑</span></div>
    <div class="why">人工点一次即覆盖 AI 判定并留痕；细则与分值可改，修改留痕。</div>
  </div>
  <div class="btn-row mt2" style="gap:6px"><span class="btn xs btn-off">新建评分细则 · 接口未开放</span><span class="btn xs btn-ghost">改这一条</span></div>
</div>'''
    right = '''
<div class="panel m">
  <div class="section-h"><h4>批阅笺</h4><span class="more">可隐藏总分 · 自编示例</span></div>
  <div class="card s">
    <div class="row between"><span class="k">本题得分</span><span class="pill plain">可隐藏</span></div>
    <div class="row mt2" style="gap:8px;align-items:baseline"><b class="mono t24">4</b><span class="mono dim">/ 8 分（存疑 1 点待定，2 分）</span></div>
    <div class="bar ok mt2"><i style="width:50%"></i></div>
  </div>
  <span class="k mt2" style="display:block">错因归类</span>
  <div class="row wrap mt2" style="gap:5px"><span class="pill gold">概念不清</span><span class="pill plain">公式记错</span><span class="pill plain">审题失误</span><span class="pill plain">方法不当</span><span class="pill plain">计算错误</span><span class="pill plain">表达不规范</span><span class="pill plain">其他</span></div>
  <span class="k mt2" style="display:block">不规范处清单</span>
  <div class="lst mt2">
    <div class="row2"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">没写「碰后两物共速」</div><div class="t2">采分点 4 的说明缺失</div></div></div>
    <div class="row2"><span class="dot warn" style="margin-top:6px"></span><div class="tx"><div class="t1">正方向只写「向右」没写在哪一句</div><div class="t2">表达不规范</div></div></div>
  </div>
  <span class="k mt2" style="display:block">建议写法</span>
  <p class="t135" style="margin:4px 0 0">解：取 A、B 两物为系统，水平方向不受外力，系统动量守恒。规定向右为正。碰后两物共速，设共速为 v，则 2×3 + 1×0 = (2+1)v，解得 v = 2 m/s。</p>
  <span class="k mt2" style="display:block">回写区</span>
  <div class="kv mt2"><span class="k2">掌握度</span><span class="v2">42% → 55%</span></div>
  <div class="kv"><span class="k2">回响四阶</span><span class="v2">加入第 1 阶「原题」</span></div>
  <div class="kv"><span class="k2">复习排期</span><span class="v2">3 天后</span></div>
  <div class="btn-row mt2" style="gap:6px"><span class="btn sm btn-primary">回写回响</span><span class="btn sm btn-ghost">申诉修改</span></div>
  <div class="why">申诉修改改判留痕；无评分细则的题整栏降级为参考解析，不给分、不显示总分。</div>
</div>'''
    content = head + '''
<div class="d-pad" style="padding-top:10px;display:grid;grid-template-columns:326px 1fr 356px;gap:14px;align-items:start">
''' + left + mid + right + '''
</div>'''
    return d_win("批阅台", "批阅台", content,
                 ["本地档案 · 已连接服务端", "识别器 mock · 置信度 0.00", "存疑 1 点待定，人工定夺后定稿", "批阅结果与回写为个人数据"])


PAGES = [
    ("d01", "D-01 控制中心总览", d01),
    ("d02", "D-02 知识星图工作台", d02),
    ("d03", "D-03 电脑端笔记页（无仿书页特效）", d03),
    ("d04", "D-04 问派蒙侧栏", d04),
    ("d05", "D-05 数据上传 / 导入", d05),
    ("d06", "D-06 录入校对工位", d06),
    ("d07", "D-07 把关台审核", d07),
    ("d08", "D-08 批阅台", d08),
]
